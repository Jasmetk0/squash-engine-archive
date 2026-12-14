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
    def __init__(self, path):
        self.path = path

    def open_binary(self, route):
        ledger.require(_regular(self.path))
        return self.path.open("rb")


def _imports(root, directory, store, selected, transfer):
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
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        for key in by_size[size].pop(digest, ()):
            # _try_one verifies the bytes again before committing to the vault.
            rescue._try_one(store, _Local(path), store.tasks[key], transfer)
            matched += int(store.tasks[key]["state"] == "saved")
    return matched


def collect(root, api, hours, limit_bytes, *, imports=None, now=None):
    """Caller owns the private directory and exclusive lock."""
    ledger.require(1 <= hours <= 2160 and limit_bytes > 0 and (api is None) == (imports is not None))
    cutoff = (now or datetime.now(timezone.utc)) + timedelta(hours=hours)
    report = dict(pages=0, total=-1, seen=0, inventory_complete=0, inventory_errors=0,
                  budget_hit=0, imported=0, offline=int(imports is not None))
    selected = set()
    transfer = {"left": limit_bytes}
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
            for key in sorted(selected, key=lambda k: (store.tasks[k]["order"], k)):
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


def main():
    os.umask(0o077)
    token = os.environ.pop("SEA_TOKEN", "").strip()
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument("--max-mib", type=int, default=5120)
    parser.add_argument("--import-dir", type=Path)
    args = parser.parse_args()
    ledger.require(1 <= args.hours <= 2160 and 1 <= args.max_mib <= 65536)
    ledger.require(args.import_dir is not None or bool(token))
    root = archive.secure(args.root)
    with archive.lock(root):
        archive.check_components(root)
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
