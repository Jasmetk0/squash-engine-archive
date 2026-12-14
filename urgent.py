"""One-shot private artifact rescue. No Git, logs, tasks or installation.

Online mode requires SEA_TOKEN with Actions read access. Offline --import-dir
only accepts exact SHA-256 matches against previously inventoried artifacts.
No unpacking, filename-based matching, URL parameters or response text in output.
"""
import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import time

import archive
import collector
import ledger
import rescue

MIB = 1024**2
ROUTE = "actions/artifacts"


def _when(value):
    ledger.require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value))
    return datetime.fromisoformat(value)


def _inventory(api, store, cutoff, selected, report):
    api.identify()
    page, total, seen, stable = 1, None, set(), True
    while page and report["pages"] < 120:
        uri = collector.BASE + "/" + ROUTE + "?per_page=100"
        if page != 1:
            uri += "&page=" + str(page)
        result = api.page(uri, "artifacts", ROUTE, "urgent:" + ROUTE, "artifacts")
        if result is None:
            report["inventory_errors"] += 1
            return
        batch, _ = result
        data = json.loads(api.store.read(api.store.previous(uri)[0]))
        count = data["total_count"]
        ledger.require(type(count) is int and count >= 0 and len(batch) <= 100)
        report["pages"] += 1
        if total is None:
            total = report["total"] = count
        stable &= count == total and len(batch) == max(0, min(100, count - (page - 1) * 100))
        changes = {}
        for record in batch:
            ident = record["id"]
            ledger.require(type(ident) is int and ident > 0 and type(record["expired"]) is bool)
            ledger.require(type(record["size_in_bytes"]) is int and record["size_in_bytes"] >= 0)
            stable &= ident not in seen
            seen.add(ident)
            if record["expired"] or _when(record["expires_at"]) > cutoff:
                selected.discard(f"artifacts/{ident}/zip")
                continue
            task = next(rescue._candidates(record, False))
            ledger.require(not record.get("digest") or task["claim"])
            key = task["key"]
            selected.add(key)
            old = store.tasks.get(key)
            if old and old["claim"]:
                ledger.require(not task["claim"] or old["claim"] == task["claim"])
                task["claim"] = old["claim"]
            if not old or old["state"] == "expired":
                changes[key] = task
            elif old["state"] == "saved":
                ledger.require(not task["claim"] or old["sha256"] == task["claim"])
            elif old["order"] != task["order"] or old["claim"] != task["claim"]:
                changes[key] = dict(old, order=task["order"], claim=task["claim"])
        if changes:
            store.commit(list(changes.values()))
        report["seen"] = len(seen)
        # One head request followed by the oldest pages, which may vanish first.
        page = (total + 99) // 100 if page == 1 else page - 1
        if page <= 1:
            page = 0
    report["inventory_complete"] = int(stable and not page and len(seen) == total)


def _regular(path):
    info = path.lstat()
    return not rescue._linked(path) and stat.S_ISREG(info.st_mode) and info.st_nlink == 1


class _Local:
    def __init__(self, path, source="manual"):
        self.origin_kind = source
        self.path = path

    def open_binary(self, route):
        ledger.require(_regular(self.path))
        fd = os.open(self.path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
        try:
            info = os.fstat(fd)
            ledger.require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                           and os.path.samestat(info, self.path.lstat()) and _regular(self.path))
        except BaseException:
            os.close(fd)
            raise
        return os.fdopen(fd, "rb")


def _imports(root, directory, store, selected, transfer, source="manual"):
    directory = Path(directory).absolute()
    ledger.require(all(not rescue._linked(p) for p in (directory, *directory.parents)))
    directory = directory.resolve(strict=True)
    ledger.require(directory.is_dir() and not directory.is_relative_to(root)
                   and not root.is_relative_to(directory))
    by_size = {}
    for key in selected:
        task = store.tasks[key]
        if task["claim"] and task["state"] != "saved":
            by_size.setdefault(task["estimate"], {}).setdefault(task["claim"], []).append(key)
    matched = 0
    for path in directory.iterdir():
        if not _regular(path):
            continue
        size = path.stat().st_size
        if size not in by_size or size > transfer["left"]:
            continue
        with _Local(path).open_binary(None) as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        for key in by_size[size].pop(digest, ()):
            # _try_one verifies the bytes again before committing to the vault.
            rescue._try_one(store, _Local(path, source), store.tasks[key], transfer)
            matched += int(store.tasks[key]["state"] == "saved")
    return matched


def collect(root, api, hours, limit_bytes, *, imports=None, now=None):
    """Caller owns the private directory and exclusive lock."""
    ledger.require(1 <= hours <= 2160 and limit_bytes > 0 and (api is None) == (imports is not None))
    cutoff = (now or datetime.now(timezone.utc)) + timedelta(hours=hours)
    report = dict(pages=0, total=-1, seen=0, inventory_complete=0, inventory_errors=0,
                  budget_hit=0, imported=0, offline=int(imports is not None))
    selected = set()
    # A one-off emergency window promises not to start oversized artifacts.
    # The scheduled sampler can split them across multiple cycles.
    transfer = {"left": limit_bytes, "whole_only": True}
    if imports is not None:
        ledger.require((root / "rescue" / "HEAD").is_file())
    store = rescue._Store(root, write=True)
    if store.seq == 0:
        store.commit()
    if imports is not None:
        selected.update(k for k, t in store.tasks.items()
                        if not t["attempt"] and t["order"] != "9999" and _when(t["order"]) <= cutoff)
        report["imported"] = _imports(root, imports, store, selected, transfer)
    else:
        try:
            _inventory(api, store, cutoff, selected, report)
            for key in sorted(selected, key=lambda k: rescue._priority(store.tasks[k], limit_bytes)):
                task = store.tasks[key]
                if task["state"] == "saved" or task.get("retry", 0) > time.time():
                    continue
                if not transfer["left"]:
                    report["budget_hit"] = 1
                    break
                rescue._try_one(store, api, task, transfer)
        except collector.Budget:
            report["budget_hit"] = 1
    verified = rescue.verify(root)
    tasks = [store.tasks[k] for k in selected]
    saved = sum(t["state"] == "saved" for t in tasks)
    failures = sum(t["state"] == "failed" for t in tasks)
    deferred = sum(t["state"] == "deferred" for t in tasks)
    report.update(eligible=len(tasks), eligible_bytes=sum(t["estimate"] for t in tasks),
                  saved=saved, failures=failures, pending=len(tasks)-saved-failures,
                  deferred=deferred, verified=int(not verified.get("orphans", 0)),
                  saved_bytes=sum(t["size"] for t in tasks if t["state"] == "saved"),
                  transferred_bytes=limit_bytes - transfer["left"], requests=api.used if api else 0)
    report["budget_hit"] |= int(bool(deferred))
    # Offline verification says nothing about current server inventory.
    report["complete"] = int(report["inventory_complete"] and report["verified"] and saved == len(tasks))
    return report


def _emergency_inventory(directory, store):
    """Use only IDs corroborated by original API pages and verified saved objects."""
    archive.check_components(directory)
    source = rescue._Store(directory)
    source.summary(check=True)
    ledger.require((directory / "metadata" / "HEAD").is_file())
    ledger.rebuild(directory)
    with closing(ledger.Ledger(directory)) as db:
        records = db.db.execute("""SELECT doc FROM version WHERE family='artifacts'""")
        imported = {}
        for (doc,) in records:
            row = json.loads(doc)
            task = next(rescue._candidates(row, False))
            saved = source.tasks.get(task["key"])
            if not saved or saved["state"] != "saved" or not task["claim"]:
                continue
            ledger.require(saved["sha256"] == task["claim"] and task["estimate"] == saved["size"])
            if task["order"] != "9999":
                _when(task["order"])
            existing = store.tasks.get(task["key"])
            if existing and existing["state"] == "saved":
                ledger.require(existing["sha256"] == task["claim"])
                continue
            if existing and existing["claim"]:
                ledger.require(existing["claim"] == task["claim"])
            # This is an offline recovery, never resurrect a download from a stale listing.
            task["source_tip"] = source.previous
            imported[task["key"]] = task
    return imported


def intake(root, directory, limit_bytes, *, emergency=False):
    """Offline only. Caller secures and locks the destination and any rescue vault."""
    ledger.require(0 < limit_bytes <= rescue.MAX_MIB * MIB)
    directory = Path(directory).absolute()
    ledger.require(not any(rescue._linked(p) for p in (directory, *directory.parents)))
    directory = directory.resolve(strict=True)
    ledger.require(directory.is_dir() and not directory.is_relative_to(root)
                   and not root.is_relative_to(directory))
    archive.check_components(root)
    ledger.require((root / "metadata" / "HEAD").is_file())
    store = rescue._Store(root, write=True)
    with closing(ledger.Ledger(root)) as db:
        rescue._cached(store, db)
    if not store.seq:
        store.commit()
    transfer = {"left": min(rescue._available(root), limit_bytes)}
    allowance = transfer["left"]
    if emergency:
        tasks = _emergency_inventory(directory, store)
        matched = 0
        for key, task in tasks.items():
            obj = directory / "rescue" / "objects" / task["claim"]
            if task["estimate"] > transfer["left"]:
                continue
            # Copy only trusted saved records. Never insert an obsolete pending task.
            if not _regular(obj):
                raise ValueError("invalid emergency object")
            if task["estimate"] > rescue._available(root):
                continue
            duplicate = store.objects / task["claim"]
            if duplicate.exists():
                rescue._check_blob(duplicate, task["estimate"], task["claim"])
                result = dict(task, state="saved", size=task["estimate"], sha256=task["claim"])
            else:
                result = rescue._download(store, _Local(obj), task, transfer)
            store.commit([dict(result, saved_ns=time.time_ns(), origin="emergency")])
            matched += 1
        pending = len(tasks) - matched
    else:
        selected = {key for key, t in store.tasks.items()
                    if not t["attempt"] and t["claim"] and t["state"] != "saved"}
        matched = _imports(root, directory, store, selected, transfer)
        pending = len(selected) - matched
    verified = rescue.verify(root)
    return dict(imported=matched, remaining_known=pending, requests=0,
                copied_bytes=allowance-transfer["left"], objects=verified["objects"],
                stored_bytes=verified["bytes"], orphans=verified["orphans"])


def main():
    os.umask(0o077)
    token = os.environ.pop("SEA_TOKEN", "").strip()
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument("--max-mib", type=int, default=5120)
    parser.add_argument("--import-dir", type=Path)
    parser.add_argument("--into-vault", action="store_true")
    parser.add_argument("--from-rescue", action="store_true")
    args = parser.parse_args()
    ledger.require(not args.from_rescue or args.into_vault)
    ledger.require(not args.into_vault or args.import_dir is not None)
    ledger.require(1 <= args.hours <= 2160 and 1 <= args.max_mib <= 65536)
    ledger.require(args.import_dir is not None or bool(token))
    root = archive.secure(args.root)
    with archive.lock(root):
        archive.check_components(root)
        if args.into_vault:
            if args.from_rescue:
                directory = archive.secure(args.import_dir)
                ledger.require(not directory.is_relative_to(root) and not root.is_relative_to(directory))
                with archive.lock(directory):
                    result = intake(root, directory, args.max_mib * MIB, emergency=True)
            else:
                result = intake(root, args.import_dir, args.max_mib * MIB)
            print(json.dumps(result, sort_keys=True, separators=(",", ":")))
            return 2 if result["orphans"] else 0
        ledger.require(shutil.disk_usage(root).free > (args.max_mib + 2048) * MIB)
        if args.import_dir is not None:
            result = collect(root, None, args.hours, args.max_mib * MIB, imports=args.import_dir)
        else:
            with closing(ledger.Ledger(root)) as db:
                api = collector.Client(db, 750, token)
                result = collect(root, api, args.hours, args.max_mib * MIB)
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0 if result["complete"] else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print('{"complete":0,"error":1,"verified":0}')
        raise SystemExit(1) from None
