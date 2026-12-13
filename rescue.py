"""Private, single-writer rescue queue for GitHub Actions. Never unpack payloads.

The caller supplies an exclusive, private local vault and an HTTP client bound to
the source repository. No API responses, exceptions or signed URLs are printed.
Discovery is bounded per invocation. Absence from a page never implies deletion.
"""
from __future__ import annotations

import errno
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time
from http.client import HTTPException
from urllib.error import HTTPError
from zipfile import is_zipfile


def _check(condition):
    if not condition:
        raise ValueError("invalid private rescue store")


def _linked(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return bool(stat.S_ISLNK(info.st_mode) or
                getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _sync(directory):
    if os.name == "posix":
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        out.write(data)
        out.flush()
        os.fsync(out)
    os.replace(out.name, path)
    _sync(path.parent)


def _check_blob(path, size, digest):
    _check(not _linked(path) and path.is_file() and path.stat().st_size == size)
    with path.open("rb") as stream:
        _check(hashlib.file_digest(stream, "sha256").hexdigest() == digest)


class _Store:
    """Immutable compressed batches. HEAD detects even a missing final batch."""

    def __init__(self, root, *, write=False):
        self.home = Path(root) / "rescue"
        self.objects = self.home / "objects"
        self.journal = self.home / "journal"
        self.head = self.home / "HEAD"
        self.tasks = {}
        self.phase = 0
        self.seq = 0
        self.previous = ""
        for folder in (self.home, self.objects, self.journal):
            _check(not _linked(folder))
            if write:
                folder.mkdir(mode=0o700, exist_ok=True)
            _check(folder.is_dir())
        _check(not _linked(self.head))
        anchor = self.head.read_text("ascii") if self.head.exists() else ""
        parent = ""
        for batch in sorted(self.journal.glob("*.jsonl.gz")):
            _check(not _linked(batch))
            data = batch.read_bytes()
            self.seq += 1
            _check(batch.name == f"{self.seq:012}-{_hash(data)}.jsonl.gz")
            lines = gzip.decompress(data).splitlines()
            meta = json.loads(lines[0])
            _check(meta["parent"] == self.previous and meta["phase"] in range(4))
            self.phase = meta["phase"]
            for line in lines[1:]:
                item = json.loads(line)
                self.tasks[item["key"]] = item
            parent, self.previous = self.previous, _hash(data)
        if anchor != self.previous:
            # One fully synced batch can be ahead of HEAD after a power loss.
            _check(write and anchor == parent)
            _write(self.head, self.previous.encode("ascii"))

    def commit(self, rows=()):
        meta = {"parent": self.previous, "phase": self.phase, "time_ns": time.time_ns()}
        lines = (json.dumps(row, sort_keys=True) + "\n" for row in (meta, *rows))
        data = gzip.compress("".join(lines).encode(), mtime=0)
        digest = _hash(data)
        self.seq += 1
        path = self.journal / f"{self.seq:012}-{digest}.jsonl.gz"
        _check(not path.exists())
        _write(path, data)
        _write(self.head, digest.encode("ascii"))
        self.previous = digest
        for row in rows:
            self.tasks[row["key"]] = row

    def summary(self, *, check=False):
        counts = dict(artifacts_seen=0, logs_seen=0, artifacts_saved=0, logs_saved=0,
                      expired=0, pending=0, deferred=0, failures=0)
        sizes = {}
        for task in self.tasks.values():
            kind = "logs" if task["attempt"] else "artifacts"
            counts[kind + "_seen"] += 1
            state = task["state"]
            if state == "saved":
                counts[kind + "_saved"] += 1
                digest, size = task["sha256"], task["size"]
                _check(re.fullmatch("[0-9a-f]{64}", digest))
                _check(not task["claim"] or digest == task["claim"])
                _check(sizes.setdefault(digest, size) == size)
            elif state == "expired":
                counts["expired"] += 1
            elif state == "failed":
                counts["failures"] += 1
            else:
                _check(state in {"queued", "deferred"})
                counts["pending"] += 1
                counts["deferred"] += int(state == "deferred")
        if check:
            for digest, size in sizes.items():
                _check_blob(self.objects / digest, size, digest)
            # A crash between publishing a blob and committing its reference
            # can leave an orphan. Report it, never count it as rescued.
            counts["orphans"] = 0
            for obj in self.objects.iterdir():
                if obj.name not in sizes:
                    _check(re.fullmatch("[0-9a-f]{64}", obj.name))
                    _check_blob(obj, obj.stat().st_size, obj.name)
                    counts["orphans"] += 1
            _check(self.seq > 0 or not counts["orphans"])
        return dict(counts, objects=len(sizes), bytes=sum(sizes.values()))


def _candidates(data, logs):
    ident = int(data["id"])
    _check(ident > 0)
    if logs:
        # Earlier attempts are final even while a rerun is in flight.
        last = int(data.get("run_attempt") or 1)
        if data.get("status") != "completed":
            last -= 1
        for attempt in range(1, last + 1):
            yield dict(key=f"runs/{ident}/attempts/{attempt}/logs", attempt=attempt,
                       state="queued", order=data.get("created_at") or "",
                       claim="", estimate=0, tries=0)
    else:
        match = re.fullmatch(r"sha256:([a-fA-F0-9]{64})", data.get("digest") or "")
        yield dict(key=f"artifacts/{ident}/zip", attempt=0,
                   state="expired" if data.get("expired") else "queued",
                   order=data.get("expires_at") or "9999",
                   claim=match[1].lower() if match else "",
                   estimate=max(0, int(data.get("size_in_bytes") or 0)), tries=0)


def _discover(store, api, logs):
    route, key = ("actions/runs", "workflow_runs") if logs else ("actions/artifacts", "artifacts")
    batch = {}
    try:
        for record in api.pages(route, key=key, resume=True, max_pages=5):
            for task in _candidates(record, logs):
                name = task["key"]
                old = batch.get(name, store.tasks.get(name))
                if old is None:
                    batch[name] = task
                elif not logs and old["state"] != "saved":
                    if (old["state"] == "expired") != (task["state"] == "expired"):
                        batch[name] = task
                    elif (old["order"], old["claim"]) != (task["order"], task["claim"]):
                        batch[name] = dict(old, order=task["order"], claim=task["claim"])
            if len(batch) >= 100:
                store.commit(list(batch.values()))
                batch.clear()
    finally:
        if batch:
            store.commit(list(batch.values()))


class _Gap(Exception):
    pass


class _TooLarge(Exception):
    pass


def _download(store, api, task, transfer):
    """Charge all reads, including rejected payloads, to the invocation."""
    path = None
    try:
        with tempfile.NamedTemporaryFile(dir=store.home, delete=False) as out:
            path = Path(out.name)
            digest = hashlib.sha256()
            size = 0
            with api.open_binary("actions/" + task["key"]) as stream:
                raw = getattr(stream, "headers", {}).get("Content-Length")
                if raw is not None and not str(raw).isdecimal():
                    raise _Gap("invalid_length")
                expected = None if raw is None else int(raw)
                if expected is not None and expected > transfer["left"]:
                    raise _TooLarge(expected)
                while expected is None or size < expected:
                    if not transfer["left"]:
                        if task["claim"] == digest.hexdigest():
                            break
                        # Without a trusted length or digest, EOF still needs
                        # confirmation. Never read a byte past the budget.
                        raise _TooLarge(size + 1)
                    amount = min(1024 * 1024, transfer["left"])
                    if expected is not None:
                        amount = min(amount, expected - size)
                    chunk = stream.read(amount)
                    if not chunk:
                        break
                    transfer["left"] -= len(chunk)
                    size += len(chunk)
                    digest.update(chunk)
                    out.write(chunk)
            if expected is not None and size != expected:
                raise _Gap("truncated")
            sha = digest.hexdigest()
            if task["claim"] and task["claim"] != sha:
                raise _Gap("digest")
            out.flush()
            os.fsync(out)
        # Raw artifacts are supported by upload-artifact v7. A valid GitHub
        # digest authenticates those bytes even without a ZIP envelope.
        if not task["claim"] and not is_zipfile(path):
            raise _Gap("invalid_archive")
        obj = store.objects / sha
        if obj.exists() or _linked(obj):
            _check_blob(obj, size, sha)
        else:
            os.replace(path, obj)
            _sync(store.objects)
        return dict(task, state="saved", sha256=sha, size=size, error="", retry=0)
    finally:
        if path is not None:
            path.unlink(missing_ok=True)


def _try_one(store, api, task, transfer):
    if task["claim"]:
        obj = store.objects / task["claim"]
        if obj.exists() and not _linked(obj):
            size = obj.stat().st_size
            _check_blob(obj, size, task["claim"])
            store.commit([dict(task, state="saved", sha256=task["claim"], size=size, error="", retry=0)])
            return True
    if task["estimate"] > transfer["left"]:
        if task["state"] == "queued":
            store.commit([dict(task, state="deferred")])
        return False
    try:
        row = _download(store, api, task, transfer)
    except _TooLarge as exc:
        row = dict(task, state="deferred", estimate=exc.args[0])
    except (OSError, HTTPException, _Gap) as exc:
        if isinstance(exc, OSError) and exc.errno in (
                errno.EPERM, errno.EACCES, errno.ENOSPC, errno.EROFS, getattr(errno, "EDQUOT", -1)):
            raise RuntimeError("private rescue storage unavailable") from None
        tries = task["tries"] + 1
        if isinstance(exc, HTTPError):
            reason = f"http_{int(exc.code)}"
            exc.close()
        else:
            reason = exc.args[0] if isinstance(exc, _Gap) else "transport"
        delay = min(86400, 60 * 2 ** min(tries, 11))
        row = dict(task, state="failed", tries=tries, error=reason, retry=int(time.time()) + delay)
    store.commit([row])
    if row.get("error") in {"http_401", "http_403", "http_429"}:
        raise RuntimeError("rescue access or rate limit")
    return True


def _drain(store, api, transfer, first):
    now = time.time()
    ready = sorted((t for t in store.tasks.values()
                    if t["state"] in {"queued", "deferred", "failed"} and t.get("retry", 0) <= now),
                   key=lambda t: (t["tries"], t["order"], t["key"]))
    artifacts = iter(t for t in ready if not t["attempt"])
    logs = iter(t for t in ready if t["attempt"])
    if first:
        # Quick rescue before a potentially expensive second listing.
        for task in artifacts:
            if not transfer["left"] or _try_one(store, api, task, transfer):
                return
        return
    # Reserve opportunities for logs even under a steady flow of artifacts.
    while transfer["left"]:
        any_work = False
        for queue in (artifacts, artifacts, artifacts, artifacts, logs):
            for task in queue:
                any_work = True
                if _try_one(store, api, task, transfer):
                    break
            if not transfer["left"]:
                return
        if not any_work:
            return


def run(root: Path, api, limit_bytes: int) -> dict:
    """Four resumable phases. Caller budget exceptions always propagate."""
    if type(limit_bytes) is not int or limit_bytes < 0:
        raise ValueError("invalid transfer budget")
    store = _Store(root, write=True)
    transfer = {"left": limit_bytes}
    for _ in range(4):
        phase = store.phase
        store.phase = (phase + 1) % 4
        # Rotate on interruption, even with a budget of one API page.
        store.commit()
        if phase in (0, 2):
            _discover(store, api, logs=phase == 2)
        else:
            _drain(store, api, transfer, first=phase == 1)
    return dict(store.summary(), transferred_bytes=limit_bytes - transfer["left"])


def verify(root: Path) -> dict:
    """Rebuild the queue from the journal and hash each retained object."""
    _check(not _linked(Path(root) / "rescue"))
    if not (Path(root) / "rescue").exists():
        return {}
    return _Store(root).summary(check=True)
