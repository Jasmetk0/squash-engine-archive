"""Private Git history for Squash Engine (Python 3.11+, current Git).

Use a private disk outside all worktrees. On Windows, provision the root
and restore parent with private inheritable NTFS ACLs before invocation.
Never commit root/git or a restored mirror. Snapshots retain observed
advertised refs and original Git objects.
The SHA-256 chain detects corruption, not an attacker controlling all copies.
Keep the latest digest independently with the off-host backup. Each new Git
bundle can require its predecessors. Verify and restore never use a network.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from tempfile import TemporaryDirectory

URL = "https://github.com/Jasmetk0/squash-tour-beta.git"
PIN = "refs/sea-objects/"
LIVE = "refs/incoming/"
FORMAT = "sea-git-1"


class VaultError(RuntimeError):
    """Sanitized failure. Never print raw Git output on a shared runner."""


def _check(ok):
    if not ok:
        raise VaultError("Git history consistency check failed")


def _git(repo, *args, data=b"", protocol="", timeout=1800):
    # No inherited GIT_DIR, SSH, auth, proxy, global config or hook environment.
    env = {
        "PATH": os.environ["PATH"], "LC_ALL": "C", "HOME": str(repo),
        "GIT_CONFIG_GLOBAL": str(repo / "disabled-global-config"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_ALLOW_PROTOCOL": protocol, "GIT_TERMINAL_PROMPT": "0",
        "GIT_NO_REPLACE_OBJECTS": "1",
    }
    platform_flags = []
    if os.name == "nt":
        for key in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT"):
            if key in os.environ:
                env[key] = os.environ[key]
        env.update(TEMP=str(repo), TMP=str(repo))
        platform_flags = ["-c", "core.longpaths=true", "-c", "http.sslBackend=schannel"]
    try:
        p = subprocess.run(
            ["git", *platform_flags, "-c", "core.hooksPath=" + str(repo / "disabled-hooks"),
             "-c", "credential.helper=", "-c", "http.sslVerify=true",
             "-c", "http.followRedirects=false", "-c", "gc.auto=0",
             "-c", "maintenance.auto=false", "-c", "fetch.fsckObjects=true",
             "-c", "protocol.allow=never", *args],
            cwd=repo, input=data, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=env, timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise VaultError("Git could not finish") from None
    if p.returncode:
        raise VaultError(f"Git {args[0]} failed ({p.returncode})")
    return p.stdout


def _link(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return (stat.S_ISLNK(info.st_mode) or
            bool(getattr(info, "st_file_attributes", 0) & 0x400))  # FILE_ATTRIBUTE_REPARSE_POINT


def _private(path):
    path = Path(path).absolute()
    _check(".." not in path.parts and not any(_link(p) for p in (path, *path.parents)))
    path = path.resolve()
    _check(not any(os.path.lexists(p / ".git") or ((p / "HEAD").exists() and (p / "objects").exists())
                   for p in (path, *path.parents)))
    return path


def _sync(directory):
    if os.name == "nt":
        # Windows has no equivalent Python directory fsync. File contents
        # are flushed separately before the same-volume rename.
        return
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def _windows_lock(path):
    import msvcrt

    lock = path / ".vault.lock"
    _check(not _link(lock))
    with lock.open("a+b") as handle:
        handle.seek(0)
        try:
            # Win32 permits byte-range locks extending past EOF.
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise VaultError("Git archive already in use") from None
        try:
            yield path
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


@contextmanager
def _locked(root, *, create=False):
    base = _private(root)
    if os.name == "nt":
        _check(base.is_dir())  # pre-provisioned NTFS ACL, inherited by children
    path = _private(base / "git")
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    _check(path.is_dir())
    if os.name == "nt":
        with _windows_lock(path):
            yield path
        return

    import fcntl

    _check(path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077)
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise VaultError("Git archive already in use") from None
        yield path
    finally:
        os.close(fd)


def _windows_refs(refs):
    # Reject aliases and file-vs-directory conflicts before Git writes loose
    # refs. Exact comparison after fetch and restore guards further NTFS rules.
    normalized = {unicodedata.normalize("NFC", k).casefold() for k in refs}
    if len(normalized) != len(refs):
        raise VaultError("Case-colliding Git refs require case-sensitive storage")
    for key in normalized:
        parts = key.split("/")
        if any("/".join(parts[:i]) in normalized for i in range(1, len(parts))):
            raise VaultError("Git ref path collision on case-insensitive storage")


def _line_refs(output):
    refs, head = {}, None
    for line in output.splitlines():
        if not line:
            continue
        value, name = line.split(b"\t", 1)
        if name == b"HEAD":
            if value.startswith(b"ref: "):
                head = os.fsdecode(value[5:])
            continue
        if name.endswith(b"^{}"):  # peeled tag, its named ref is preserved
            continue
        key = os.fsdecode(name)
        _check(key not in refs and key.startswith("refs/"))
        _check(re.fullmatch(rb"[0-9a-f]{40}", value))
        refs[key] = value.decode("ascii")
    return refs, head


def _advertised(repo):
    refs, head = _line_refs(_git(repo, "ls-remote", "--symref", "--exit-code",
                                 URL, protocol="https", timeout=180))
    _check(head in refs and head.startswith("refs/heads/"))
    _check(not any(k.startswith(PIN) or k == PIN[:-1] for k in refs))
    if os.name == "nt":
        _windows_refs(refs)
    return refs, head


def _fetch(repo):
    # Explicit refs/* includes advertised PR heads, merge tips, tags and notes.
    _git(repo, "fetch", "--quiet", "--atomic", "--no-tags",
         "--no-recurse-submodules", "--no-write-fetch-head",
         URL, "+refs/*:" + LIVE + "*", protocol="https")


def _refs(repo, prefix="refs/"):
    rows = _git(repo, "for-each-ref", "--format=%(objectname)%09%(refname)", prefix)
    return _line_refs(rows)[0]


def _install(repo, refs):
    if refs:
        commands = b"".join(
            b"create " + os.fsencode(name) + b"\0" + oid.encode("ascii") + b"\0"
            for name, oid in refs.items()
        )
        _git(repo, "update-ref", "--stdin", "-z", data=commands)


def _sha(path):
    _check(path.is_file() and not _link(path))
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _write(path, content):
    with path.open("xb") as file:
        file.write(content)
        file.flush()
        os.fsync(file.fileno())


def _target_digest(targets):
    return hashlib.sha256("".join(sorted(targets)).encode("ascii")).hexdigest()


def _validate_recovery_plan(plan):
    # This is stored inside the existing hash-chained manifest. It is not a
    # signature or an independent claim about unobserved source history.
    _check(isinstance(plan, dict) and set(plan) == {
        "schema", "history_root", "history_tip", "history_snapshots",
        "baseline_ids", "baseline_sha256", "target_digest", "targets"})
    _check(type(plan["schema"]) is int and plan["schema"] == 1)
    cuts, ids = plan["history_snapshots"], plan["targets"]
    _check(isinstance(cuts, list) and 1 <= len(cuts) <= 2048
           and isinstance(ids, list) and 1 <= len(ids) <= 500000)
    _check(all(isinstance(oid, str) and re.fullmatch(r"[a-f0-9]{40}", oid)
               and oid != "0"*40 for oid in (*cuts, *ids)))
    _check(len(cuts) == len(set(cuts)) and ids == sorted(set(ids)))
    _check(cuts[0] == plan["history_root"] and cuts[-1] == plan["history_tip"])
    _check(type(plan["baseline_ids"]) is int and 0 < plan["baseline_ids"] <= len(ids)
           and isinstance(plan["baseline_sha256"], str)
           and re.fullmatch(r"[a-f0-9]{64}", plan["baseline_sha256"]))
    _check(plan["target_digest"] == _target_digest(ids))


def _plan_successor(old, new):
    _check(old["history_root"] == new["history_root"]
           and old["baseline_ids"] == new["baseline_ids"]
           and old["baseline_sha256"] == new["baseline_sha256"]
           and new["history_snapshots"][:len(old["history_snapshots"])] == old["history_snapshots"]
           and set(old["targets"]) <= set(new["targets"]))


def _saved_plan(entries):
    return next((record["recovery_plan"] for _, record in reversed(entries)
                 if "recovery_plan" in record), None)


def _plan_coverage(entries, objects):
    plan = _saved_plan(entries)
    if plan is None:
        return {}
    missing = sum(objects.get(oid) != "commit" for oid in plan["targets"])
    # Do not echo the full candidate inventory in command output.
    return dict(recovery_plan=dict(history_root=plan["history_root"], history_tip=plan["history_tip"],
                target_digest=plan["target_digest"], baseline_ids=plan["baseline_ids"],
                candidates=len(plan["targets"]), missing=missing, coverage_complete=missing == 0))


def _history(path):
    # Only an atomic directory rename commits a snapshot. Ignore abandoned
    # temporary directories after a power loss, never silently skip a record.
    entries = []
    previous = None
    previous_plan = None
    anchor = path / "TIP"
    _check(not _link(anchor))
    tip = anchor.read_text("ascii") if anchor.exists() else None
    seen = False
    for folder in sorted(path.iterdir()):
        if folder == anchor or folder.name == ".vault.lock" or folder.name.startswith(".pending-"):
            continue
        _check(folder.is_dir() and not _link(folder))
        index = len(entries) + 1
        manifest = folder / "manifest.json.gz"
        digest = _sha(manifest)
        _check(folder.name == f"{index:012d}-{digest}")
        record = json.loads(gzip.decompress(manifest.read_bytes()))
        _check(record["format"] == FORMAT and record["source"] == URL
               and record["previous"] == previous and record["sequence"] == index
               and record["head"] in record["refs"])
        if "recovery_plan" in record:
            plan = record["recovery_plan"]
            _validate_recovery_plan(plan)
            _check(record.get("target_digest") == plan["target_digest"]
                   and set(record.get("unresolved", [])) <= set(plan["targets"]))
            if previous_plan is not None:
                _plan_successor(previous_plan, plan)
            previous_plan = plan
        bundle = folder / "objects.bundle"
        if record["bundle"] is None:
            _check(not bundle.exists() and not _link(bundle))
        else:
            _check(_sha(bundle) == record["bundle"])
        entries.append((folder, record))
        previous = digest
        seen |= tip == folder.name
    # Stale ancestor allowed if interrupted after rename but before TIP update.
    _check(tip is None or seen)
    return entries


def _inventory(repo):
    rows = _git(repo, "cat-file", "--batch-all-objects",
                "--batch-check=%(objectname) %(objecttype)")
    return dict(binary.decode("ascii").split(" ") for binary in rows.splitlines())


def _metrics(objects):
    return {"objects": len(objects),
            "commits": sum(kind == "commit" for kind in objects.values())}


def _replay(repo, entries, *, restore=False):
    _git(repo, "init", "--bare", "--template=", "--initial-branch=buuk")
    pins = set()
    for folder, record in entries:
        if record["bundle"] is not None:
            bundle = str(folder / "objects.bundle")
            _git(repo, "bundle", "verify", bundle)
            _git(repo, "bundle", "unbundle", bundle)
        recovered = record.get("recovered", [])
        _check(all(re.fullmatch(r"[a-f0-9]{40}", oid) for oid in recovered))
        added = (set(record["refs"].values()) | set(recovered)) - pins
        _install(repo, {PIN + oid: oid for oid in added})
        pins.update(added)
    if restore:
        current = entries[-1][1]
        if os.name == "nt":
            _windows_refs(current["refs"])
        _install(repo, current["refs"])
        _git(repo, "symbolic-ref", "HEAD", current["head"])
        expected = current["refs"] | {PIN + oid: oid for oid in pins}
        _check(_refs(repo) == expected)
    _git(repo, "fsck", "--full", "--strict", "--no-dangling")
    inventory = _inventory(repo)
    if entries and "counts" in entries[-1][1]:
        _check(_metrics(inventory) == entries[-1][1]["counts"])
    return inventory


def _summary(entries):
    _check(entries)
    folder, latest = entries[-1]
    refs = latest["refs"]
    bundles = [base / "objects.bundle" for base, row in entries if row["bundle"]]
    return {
        "snapshot": folder.name.split("-", 1)[1], "snapshots": len(entries),
        "refs": len(refs), "branches": sum(k.startswith("refs/heads/") for k in refs),
        "tags": sum(k.startswith("refs/tags/") for k in refs),
        "pull_refs": sum(k.startswith("refs/pull/") for k in refs),
        "bundles": len(bundles), "bundle_bytes": sum(b.stat().st_size for b in bundles),
        **latest["counts"],
    }


def _bundle(repo, path, refs, known, pins):
    # A branch deletion, alias, or rewind can be recorded entirely as metadata.
    positive = {LIVE + key[5:] for key, oid in refs.items() if oid not in known}
    if not positive:
        return None
    negative = {"^" + PIN + oid for oid in pins if known[oid] == "commit"}
    revisions = b"".join(os.fsencode(r) + b"\n" for r in sorted(positive | negative))
    _git(repo, "bundle", "create", str(path), "--stdin", data=revisions)
    with path.open("r+b") as stream:
        os.fsync(stream.fileno())
    return _sha(path)


def _present(repo, candidates):
    if not candidates:
        return set()
    raw = _git(repo, "cat-file", "--batch-check=%(objectname) %(objecttype)",
               data="".join(oid + "\n" for oid in candidates).encode("ascii"))
    lines = raw.decode("ascii").splitlines()
    _check(len(lines) == len(candidates))
    return {oid for oid, row in zip(candidates, lines) if row == oid + " commit"}


def _retry_order(targets, unresolved, cycle):
    # New evidence first. Share a bounded fallback among gaps across 6h cycles.
    old = set(unresolved)
    fresh = [x for x in targets if x not in old]
    retry = [x for x in targets if x in old]
    if not retry:
        return fresh
    offset = cycle % len(retry)
    return fresh + retry[offset:] + retry[:offset]


def _recover(repo, targets, limit):
    # Fetch only public, already observed commit IDs. No source refs are modified.
    initial = _present(repo, targets)
    found = initial.copy()
    requests = 0

    def attempt(batch):
        nonlocal requests
        batch = [oid for oid in batch if oid not in found]
        if not batch or requests >= limit:
            return
        requests += 1
        try:
            _git(repo, "fetch", "--quiet", "--atomic", "--no-tags",
                 "--no-recurse-submodules", "--no-write-fetch-head",
                 URL, *batch, protocol="https", timeout=180)
        except VaultError:
            # One missing SHA can reject the entire batch. Isolate that case.
            if len(batch) > 1:
                mid = len(batch) // 2
                attempt(batch[:mid])
                attempt(batch[mid:])
        found.update(_present(repo, targets))

    pending = [oid for oid in targets if oid not in found]
    for start in range(0, len(pending), 24):
        attempt(pending[start:start+24])
        if requests >= limit or len(found) == len(targets):
            break
    return sorted(found - initial), sorted(set(targets) - found), requests


def capture(root: Path, *, candidates=(), limit=32, include_baseline=False, recovery_plan=None) -> dict:
    """Refresh anonymous public refs. Never push, checkout, or execute source."""
    if include_baseline:
        _check(recovery_plan is None)
        from history_targets import baseline
        try:
            census = baseline(_private(Path(root) / "metadata"))
        except (VaultError, OSError):
            # Keep current refs and later candidates recoverable on a cache miss.
            census = []
        result = capture(root, candidates=[*candidates, *census], limit=limit)
        return dict(result, baseline_ids=len(census))
    targets = list(dict.fromkeys(candidates))
    _check(0 <= limit <= 100 and all(re.fullmatch(r"[0-9a-f]{40}", oid)
                                   and oid != "0"*40 for oid in targets))
    if recovery_plan is not None:
        _validate_recovery_plan(recovery_plan)
        _check(set(targets) == set(recovery_plan["targets"]))
    with _locked(root, create=True) as path, TemporaryDirectory(
            dir=path, prefix=".pending-") as work:
        entries = _history(path)
        saved = _saved_plan(entries)
        if saved is not None:
            if recovery_plan is not None:
                _plan_successor(saved, recovery_plan)
            else:
                # A subsequent legacy invocation must not discard known gaps
                # or silently narrow the already sealed recovery target set.
                targets = list(dict.fromkeys([*targets, *saved["targets"]]))
        fingerprint = _target_digest(targets)
        same_plan = recovery_plan is None or recovery_plan == saved
        repo = Path(work) / "fetch.git"
        repo.mkdir()
        refs, head = _advertised(repo)
        if entries:
            previous = entries[-1][1]
            if same_plan and (refs, head) == (previous["refs"], previous["head"]):
                if not targets:
                    return _summary(entries)
                if (previous.get("target_digest") == fingerprint
                        and not previous.get("unresolved")):
                    return dict(_summary(entries), candidates=len(targets),
                                recovered_now=0, missing=0, fetch_requests=0)
        known = _replay(repo, entries)
        _fetch(repo)
        fetched = {"refs/" + k[len(LIVE):]: v for k, v in _refs(repo, LIVE).items()}
        if fetched != refs:
            # One more read to allow a branch to advance during a long fetch.
            refs, head = _advertised(repo)
            _check(fetched == refs)
        if entries and previous.get("unresolved"):
            targets = _retry_order(targets, previous["unresolved"],
                                   int(datetime.now(timezone.utc).timestamp()) // 21600)
        recovered, missing, requests = _recover(repo, targets, limit)
        coverage = dict(candidates=len(targets), recovered_now=len(recovered),
                        missing=len(missing), fetch_requests=requests) if targets else {}
        if (entries and same_plan and not recovered and previous.get("target_digest") == fingerprint
                and previous.get("unresolved") == missing
                and (refs, head) == (previous["refs"], previous["head"])):
            return dict(_summary(entries), **coverage)
        # Keep synthetic roots out of the original ref inventory. Replay pins
        # them independently so incidental dangling objects cannot be pruned.
        historical = {"refs/sea-recovery/" + oid: oid for oid in recovered}
        _check(not any(k.startswith("refs/sea-recovery/") for k in refs))
        _install(repo, {LIVE + key[5:]: oid for key, oid in historical.items()})
        stage = Path(work) / "snapshot"
        stage.mkdir(mode=0o700)
        pins = set(_refs(repo, PIN).values())
        record = {
            "format": FORMAT, "source": URL, "sequence": len(entries) + 1,
            "previous": _summary(entries)["snapshot"] if entries else None,
            "observed_utc": datetime.now(timezone.utc).isoformat(),
            "refs": refs, "head": head,
            "bundle": _bundle(repo, stage / "objects.bundle", refs | historical, known, pins),
            "target_digest": fingerprint,
            "recovered": recovered, "unresolved": missing,
        }
        if recovery_plan is not None:
            record["recovery_plan"] = recovery_plan
        # The candidate must work on its own with earlier sealed bundles.
        trial = Path(work) / "trial.git"
        trial.mkdir()
        verified = _replay(trial, entries + [(stage, record)], restore=True)
        _check(all(verified.get(oid) == "commit" for oid in set(targets) - set(missing)))
        record["counts"] = _metrics(verified)
        manifest = stage / "manifest.json.gz"
        raw = json.dumps(record, sort_keys=True, separators=(",", ":")).encode("ascii")
        _write(manifest, gzip.compress(raw, mtime=0))
        _sync(stage)
        folder = path / f"{len(entries) + 1:012d}-{_sha(manifest)}"
        stage.rename(folder)
        _sync(path)
        tip = Path(work) / "TIP"
        _write(tip, folder.name.encode("ascii"))
        tip.replace(path / "TIP")
        _sync(path)
        return dict(_summary(entries + [(folder, record)]), **coverage)


def verify(root: Path, *, candidates=None) -> dict:
    """Check checksums, replay independently, and optionally prove commit coverage."""
    with _locked(root) as path, TemporaryDirectory(dir=path, prefix=".pending-") as work:
        entries = _history(path)
        _check(entries)
        objects = _replay(Path(work), entries, restore=True)
        result = _summary(entries)
        result.update(_plan_coverage(entries, objects))
        if candidates is not None:
            targets = set(candidates)
            result.update(candidates=len(targets),
                          missing=sum(objects.get(oid) != "commit" for oid in targets))
        return result


def restore(root: Path, destination: Path) -> dict:
    """Rebuild the bare mirror, current refs, and every retained historical tip."""
    destination = _private(destination)
    with _locked(root) as path:
        _check(not destination.is_relative_to(path) and not destination.exists())
        entries = _history(path)
        _check(entries)
        with TemporaryDirectory(dir=destination.parent) as work:
            repo = Path(work) / "mirror.git"
            repo.mkdir(mode=0o700)
            objects = _replay(repo, entries, restore=True)
            _check(not destination.exists() and not _link(destination))
            repo.rename(destination)
            _sync(destination.parent)
        return dict(_summary(entries), **_plan_coverage(entries, objects))
