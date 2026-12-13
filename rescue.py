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
import shutil
import tempfile
import time
from http.client import HTTPException
from urllib.error import HTTPError
from zipfile import is_zipfile

import history_targets

HISTORICAL = frozenset(history_targets.OLDER + history_targets.LATER)


MIB = 1024 ** 2
MAX_MIB = 65536


def _available(root):
    free = shutil.disk_usage(root).free
    reserve = max(2048 * MIB, min(8192 * MIB, free // 10))
    return max(0, free - reserve)


def capacity_mib(root, ceiling=MAX_MIB):
    """Effective binary allowance. The caller budgets metadata and Git separately."""
    if type(ceiling) is not int or not 0 <= ceiling <= MAX_MIB:
        raise ValueError("invalid ceiling")
    return min(ceiling, _available(root) // MIB)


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
    _check(not _linked(path) and path.is_file() and path.stat().st_nlink == 1 and path.stat().st_size == size)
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
        self.receipt = 0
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
            self.receipt = meta.get("receipt", 0)
            _check(type(self.receipt) is int and self.receipt >= 0)
            for line in lines[1:]:
                item = json.loads(line)
                self.tasks[item["key"]] = item
            parent, self.previous = self.previous, _hash(data)
        if anchor != self.previous:
            # One fully synced batch can be ahead of HEAD after a power loss.
            _check(write and anchor == parent)
            _write(self.head, self.previous.encode("ascii"))

    def commit(self, rows=()):
        meta = {"parent": self.previous, "phase": self.phase, "time_ns": time.time_ns(),
                "receipt": self.receipt}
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
                      expired=0, pending=0, deferred=0, failures=0,
                      artifacts_unavailable=0, logs_unavailable=0,
                      artifacts_open_bytes=0, artifacts_expired_bytes=0,
                      artifacts_saved_bytes=0, logs_saved_bytes=0,
                      artifacts_with_remote_digest=0, largest_open_bytes=0)
        earliest = None
        sizes = {}
        for task in self.tasks.values():
            kind = "logs" if task["attempt"] else "artifacts"
            counts[kind + "_seen"] += 1
            state = task["state"]
            if not task["attempt"] and state not in {"saved", "expired"}:
                counts["artifacts_open_bytes"] += task["estimate"]
                counts["largest_open_bytes"] = max(counts["largest_open_bytes"], task["estimate"])
                if (re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", task["order"])
                        and (earliest is None or task["order"] < earliest)):
                    earliest = task["order"]
            if state == "saved":
                counts[kind + "_saved"] += 1
                digest, size = task["sha256"], task["size"]
                counts[kind + "_saved_bytes"] += size
                if not task["attempt"] and task["claim"]:
                    counts["artifacts_with_remote_digest"] += 1
                _check(re.fullmatch("[0-9a-f]{64}", digest))
                _check(not task["claim"] or digest == task["claim"])
                _check(sizes.setdefault(digest, size) == size)
            elif state == "expired":
                counts["expired"] += 1
                counts["artifacts_expired_bytes"] += task["estimate"]
            elif state == "failed":
                counts["failures"] += 1
                if task.get("error") in {"http_404", "http_410"}:
                    counts[kind + "_unavailable"] += 1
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
        partials = self.home / ".pending-transfers"
        _check(not _linked(partials))
        staged = 0
        if partials.is_dir():
            for path in partials.iterdir():
                _check(re.fullmatch("[0-9a-f]{64}", path.name) and not _linked(path)
                       and path.is_file() and path.stat().st_nlink == 1)
                staged += path.stat().st_size
        return dict(counts, objects=len(sizes), bytes=sum(sizes.values()), next_expiry=earliest,
                    unverified_partial_bytes=staged,
                    range_unsupported=sum(t.get("error") == "range_unavailable"
                                          for t in self.tasks.values()))


def _candidates(data, logs):
    ident = int(data["id"])
    _check(ident > 0)
    ref = data if logs else (data.get("workflow_run") or {})
    run_id = int(ref.get("id") or 0)
    _check(run_id >= 0)
    historical = ref.get("head_sha") in HISTORICAL
    if logs:
        # Earlier attempts are final even while a rerun is in flight.
        last = int(data.get("run_attempt") or 1)
        if data.get("status") != "completed":
            last -= 1
        for attempt in range(1, last + 1):
            yield dict(key=f"runs/{ident}/attempts/{attempt}/logs", attempt=attempt,
                       run_id=ident, historical=historical, state="queued", order=data.get("created_at") or "",
                       claim="", estimate=0, tries=0)
    else:
        match = re.fullmatch(r"sha256:([a-fA-F0-9]{64})", data.get("digest") or "")
        _check(not data.get("digest") or match)
        yield dict(key=f"artifacts/{ident}/zip", attempt=0,
                   run_id=run_id, historical=historical, state="expired" if data.get("expired") else "queued",
                   order=data.get("expires_at") or "9999",
                   claim=match[1].lower() if match else "",
                   estimate=max(0, int(data.get("size_in_bytes") or 0)), tries=0)


def _discover(store, api, logs):
    route, key = ("actions/runs", "workflow_runs") if logs else ("actions/artifacts", "artifacts")
    records = api.pages(route, key=key, resume=True, max_pages=5)
    _enqueue(store, ((logs, row) for row in records))


def _cached(store, ledger):
    """Reuse newly recorded pages, including interrupted requests and other lanes."""
    target = ledger.seq
    if store.receipt == target:
        return
    _check(store.receipt < target)
    rows = ledger.db.execute("""
        SELECT v.family, v.doc FROM observation o JOIN version v ON v.id=o.version
         WHERE o.n>? AND o.n<=? AND v.family IN ('runs','artifacts')
         ORDER BY o.n,o.pos""", (store.receipt, target))
    _enqueue(store, ((family == "runs", json.loads(doc)) for family, doc in rows))
    # Advance only after the corresponding immutable queue updates are durable.
    store.receipt = target
    store.commit()


def _enqueue(store, records):
    batch = {}
    try:
        for logs, record in records:
            for task in _candidates(record, logs):
                name = task["key"]
                old = batch.get(name, store.tasks.get(name))
                if old and not logs:
                    # An incomplete later page must not downgrade an earlier trusted digest.
                    if old["claim"]:
                        _check(not task["claim"] or old["claim"] == task["claim"])
                        task["claim"] = old["claim"]
                    task["run_id"] = task["run_id"] or old.get("run_id", 0)
                    task["historical"] |= old.get("historical", False)
                if old is None:
                    batch[name] = task
                elif not logs and old["state"] != "saved":
                    if (old["state"] == "expired") != (task["state"] == "expired"):
                        batch[name] = task
                    elif any(old.get(field) != task[field] for field in
                             ("order", "claim", "estimate", "historical", "run_id")):
                        batch[name] = dict(old, order=task["order"], claim=task["claim"],
                                           estimate=task["estimate"], run_id=task["run_id"],
                                           historical=task["historical"])
                elif not logs and task["claim"]:
                    _check(task["claim"] == old["sha256"])
                    if not old["claim"] or not old.get("run_id") and task["run_id"]:
                        batch[name] = dict(old, claim=task["claim"], run_id=task["run_id"],
                                           historical=task["historical"])
            if len(batch) >= 100:
                store.commit(list(batch.values()))
                batch.clear()
    finally:
        if batch:
            store.commit(list(batch.values()))


class _Gap(Exception):
    pass


class _NoSpace(Exception):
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
            next_check = 0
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
                    if size >= next_check:
                        if _available(store.home) < min(64 * MIB, transfer["left"],
                                                         expected - size if expected else 64 * MIB):
                            raise _NoSpace()
                        next_check = size + 64 * MIB
                    chunk = stream.read(amount)
                    if not chunk:
                        break
                    transfer["left"] -= len(chunk)
                    size += len(chunk)
                    digest.update(chunk)
                    out.write(chunk)
            if expected is not None and size != expected:
                raise _Gap("truncated")
            if not task["attempt"] and task["estimate"] and size != task["estimate"]:
                raise _Gap("size")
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


def _segment(store, api, task, transfer):
    """Resume only artifacts whose entire payload has a known SHA-256 and length."""
    digest = task["claim"]
    total = task["estimate"]
    _check(re.fullmatch("[0-9a-f]{64}", digest) and total > 0)
    folder = store.home / ".pending-transfers"
    _check(not _linked(folder))
    folder.mkdir(mode=0o700, exist_ok=True)
    path = folder / digest
    _check(not _linked(path))
    if path.exists():
        info = path.stat()
        _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
        if info.st_size > total:
            path.unlink()
    offset = path.stat().st_size if path.exists() else 0
    route = "actions/" + task["key"]
    if offset < total:
        if _available(folder) < total - offset:
            raise _NoSpace()
        with (api.open_binary_range(route, offset) if offset else api.open_binary(route)) as response:
            headers = getattr(response, "headers", {})
            code = getattr(response, "status", 200)
            if code == 206:
                expected = f"bytes {offset}-{total - 1}/{total}"
                if headers.get("Content-Range") != expected:
                    raise _Gap("range")
            elif code == 200 and not headers.get("Content-Range"):
                # If the CDN ignored Range, never append the new body to the prefix.
                if offset and total > transfer["left"]:
                    return dict(task, state="deferred", error="range_unavailable")
                offset = 0
            else:
                raise _Gap("status")
            if headers.get("Content-Encoding", "identity") != "identity":
                raise _Gap("encoding")
            if headers.get("Content-Length", str(total - offset)) != str(total - offset):
                raise _Gap("size")
            flags = os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
            with os.fdopen(os.open(path, flags, 0o600), "wb") as out:
                info = os.fstat(out.fileno())
                _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not _linked(path))
                if offset:
                    _check(info.st_size == offset)
                    out.seek(offset)
                else:
                    out.truncate(0)
                allowance = transfer["left"]
                if total - offset > allowance:
                    # Reserve capacity for small files and logs in the same pass.
                    allowance = max(1, allowance * 3 // 4)
                written = 0
                next_check = 0
                while offset < total and allowance:
                    if written >= next_check:
                        next_check = written + 64 * MIB
                        if _available(folder) < min(64 * MIB, total - offset, allowance):
                            raise _NoSpace()
                    chunk = response.read(min(MIB, total - offset, allowance))
                    if not chunk:
                        raise _Gap("truncated")
                    transfer["left"] -= len(chunk)
                    allowance -= len(chunk)
                    offset += len(chunk)
                    written += len(chunk)
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
        if offset < total:
            return dict(task, state="deferred", error="partial", deferred_ns=time.time_ns())
    # Also covers a process killed after closing a complete staging file.
    try:
        _check_blob(path, total, digest)
    except ValueError:
        path.unlink(missing_ok=True)
        raise _Gap("digest") from None
    target = store.objects / digest
    _check(not os.path.lexists(target))
    os.replace(path, target)
    _sync(store.objects)
    return dict(task, state="saved", size=total, sha256=digest, error="", retry=0)


def _priority(task, budget):
    # Oldest deferred object gets a reserved turn at the start of the next cycle.
    estimate = task["estimate"]
    return (task["tries"] if task["attempt"] else 0, task["order"],
            not task.get("historical", False), task["state"] != "deferred",
            estimate if estimate <= budget else 0, task["key"])


def _try_one(store, api, task, transfer):
    attempted = transfer.setdefault("attempted", set())
    if task["key"] in attempted:
        return False
    attempted.add(task["key"])
    ranged = (task["claim"] and task["estimate"] > 0 and not task["attempt"]
              and hasattr(api, "open_binary_range"))
    source = getattr(api, "origin_kind", "github")
    if task["claim"]:
        _check(re.fullmatch("[0-9a-f]{64}", task["claim"]))
        obj = store.objects / task["claim"]
        if obj.exists() and not _linked(obj):
            size = obj.stat().st_size
            _check_blob(obj, size, task["claim"])
            _check(task["attempt"] or not task["estimate"] or task["estimate"] == size)
            store.commit([dict(task, state="saved", sha256=task["claim"], size=size,
                               origin="object", saved_ns=time.time_ns(), error="", retry=0)])
            return True
    if ranged:
        # Distinct artifact IDs can name the same bytes. Advance their shared
        # prefix only once per cycle, but reuse a committed blob immediately.
        touched = transfer.setdefault("ranges", set())
        if task["claim"] in touched:
            return False
        touched.add(task["claim"])
    if (not ranged or transfer.get("whole_only")) and task["estimate"] > transfer["left"]:
        if task["state"] == "queued":
            store.commit([dict(task, state="deferred", deferred_ns=time.time_ns())])
        return False
    if not ranged and max(task["estimate"], 1) > _available(store.home):
        if task.get("error") != "space":
            store.commit([dict(task, state="deferred", error="space")])
        return False
    try:
        row = (_segment if ranged else _download)(store, api, task, transfer)
    except _NoSpace:
        row = dict(task, state="deferred", error="space")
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
        # A missing log is not proof of expiration. Keep it retryable without
        # repeatedly spending the request budget on the same long-gone data.
        if tries >= 3 and reason in {"http_404", "http_410"}:
            delay = 7 * 86400
        row = dict(task, state="failed", tries=tries, error=reason, retry=int(time.time()) + delay)
    if row["state"] == "saved":
        row.update(origin=source, saved_ns=time.time_ns())
        if task["claim"] and not ranged:
            folder = store.home / ".pending-transfers"
            if folder.exists() and not _linked(folder):
                (folder / task["claim"]).unlink(missing_ok=True)
    elif row["state"] == "deferred":
        row.setdefault("deferred_ns", time.time_ns())
    store.commit([row])
    if row.get("error") in {"http_401", "http_403", "http_429"}:
        raise RuntimeError("rescue access or rate limit")
    return True


def _drain(store, api, transfer, first):
    now = time.time()
    ready = sorted((t for t in store.tasks.values()
                    if t["state"] in {"queued", "deferred", "failed"} and t.get("retry", 0) <= now),
                   key=lambda t: _priority(t, transfer["left"]))
    if first:
        deferred = [t for t in ready if not t["attempt"] and t["state"] == "deferred"
                    and t.get("error") != "space"
                    and (t.get("error") != "range_unavailable" or t["estimate"] <= transfer["left"])]
        if deferred:
            oldest = min(deferred, key=lambda t: t.get("deferred_ns", 0))
            ready.remove(oldest)
            ready.insert(0, oldest)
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
    ledger = getattr(api, "store", None)
    if ledger is not None and hasattr(ledger, "db") and hasattr(ledger, "seq"):
        _cached(store, ledger)
    allowance = min(limit_bytes, MAX_MIB * MIB, _available(root))
    transfer = {"left": allowance}
    for _ in range(4):
        phase = store.phase
        store.phase = (phase + 1) % 4
        # Rotate on interruption, even with a budget of one API page.
        store.commit()
        if phase in (0, 2):
            _discover(store, api, logs=phase == 2)
        else:
            _drain(store, api, transfer, first=phase == 1)
    blocked = [t for t in store.tasks.values() if t["state"] not in {"saved", "expired"}
               and t["estimate"] > allowance]
    return dict(store.summary(), transferred_bytes=allowance - transfer["left"],
                allowance_bytes=allowance, above_allowance=len(blocked),
                space_deferred=sum(t["state"] == "deferred" and t.get("error") == "space"
                                   for t in store.tasks.values()))


def verify(root: Path) -> dict:
    """Rebuild the queue from the journal and hash each retained object."""
    _check(not _linked(Path(root) / "rescue"))
    if not (Path(root) / "rescue").exists():
        return {}
    return _Store(root).summary(check=True)
