"""Replay all four analytical evidence branches from their known anchors, offline."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import tempfile
import time

import archive_health as health
import attempt_index
import benchmark_index as batch
import evidence
import project_memory
import report_sha_audit as objects
import verify_evidence

ANCHORS = {
    "statistics": ("d8648b4db7090b65d0946eb6c14f9244d73eff49", None),
    "conversations": ("6f1dc391ceac108e86bd85901aeadcb0b024f011", None),
    "events": ("91fd53c1cc88a438ae50d4a1542197797070b604", None),
    "attempts": ("c93837e663d42583b6ed48844f201ca9d5e8252b", "9df7b9448f8dbb9d2c419f453b154fb0c266b276"),
    "history": ("d4f26db92863b5d5ddf42db4d9e2d41a0d337c73", None),
}
DATASETS = ("statistics", "conversations", "events", "attempts")
MAX_IDENTITIES = 500000


def require(ok, message):
    if not ok:
        raise ValueError(message)


def chain(repo, tip, anchor, parent, limit):
    require(objects.oid(tip) and objects.oid(anchor) and (parent is None or objects.oid(parent)),
            "invalid anchor identity")
    require(type(limit) is int and 1 <= limit <= 2048, "invalid chain bound")
    raw = batch.git(repo, "rev-list", "--first-parent", "--max-count=" + str(limit+1),
                    tip, cap=42*(limit+1))
    shas = raw.decode("ascii").splitlines()
    require(bool(shas) and shas[0] == tip and anchor in shas, "anchor unavailable")
    index = shas.index(anchor)
    require(index < limit, "snapshot bound exceeded")
    shas = list(reversed(shas[:index+1]))
    require(len(shas) == len(set(shas)) and all(map(objects.oid, shas)), "invalid ancestry")
    for i, cut in enumerate(shas):
        header = batch.git(repo, "cat-file", "commit", cut, cap=16384).split(b"\n\n", 1)[0]
        parents = [line[7:].decode("ascii") for line in header.splitlines()
                   if line.startswith(b"parent ")]
        expected = [shas[i-1]] if i else ([parent] if parent else [])
        require(parents == expected, "nonlinear or truncated ancestry")
    return shas


class Reader:
    def __init__(self, repo, budget):
        self.repo = repo
        self.budget = budget
        self.bytes = 0

    def snapshot(self, dataset, sha, *, legacy=False):
        require(objects.oid(sha), "invalid snapshot identity")
        expected = health.names(dataset) | {"SHA256SUMS"}
        if legacy:
            require(dataset == "statistics" and sha == ANCHORS["statistics"][0],
                    "legacy schema limited to pinned genesis")
            expected.remove("reports.tsv")
        raw = batch.git(self.repo, "ls-tree", "-z", sha, cap=8192)
        entries = {}
        for entry in raw.decode("ascii").split("\0"):
            if not entry:
                continue
            meta, name = entry.split("\t")
            mode, kind, oid = meta.split()
            require(name in expected and name not in entries and mode == "100644"
                    and kind == "blob" and objects.oid(oid), "invalid evidence tree")
            entries[name] = oid
        require(set(entries) == expected, "unexpected file set")
        data = {}
        for name in sorted(entries):
            value = objects.read_blob(self.repo, entries[name], min(health.LIMIT-1, self.budget-self.bytes))
            require(value is not None, "missing evidence blob")
            self.bytes += len(value)
            require(self.bytes <= self.budget, "read budget exceeded")
            data[name] = value
        verify_manifest(data, expected)
        return data


def verify_manifest(data, expected):
    require(set(data) == expected and "SHA256SUMS" in data, "invalid evidence file set")
    manifest = "".join(hashlib.sha256(data[name]).hexdigest() + "  " + name + "\n"
                       for name in sorted(expected-{"SHA256SUMS"})).encode("ascii")
    require(data["SHA256SUMS"] == manifest, "manifest mismatch")


def table(files, name):
    fields = project_memory.TABLES[name][1].split()
    stream = io.StringIO(files[name+".tsv"].decode("ascii"), newline="")
    reader = csv.DictReader(stream, delimiter="\t")
    require(reader.fieldnames == fields, "table header mismatch")
    for row in reader:
        require(None not in row and all(v is not None for v in row.values()), "invalid table row")
        yield row


def keys(rows, *columns):
    result = set()
    for row in rows:
        key = tuple(row[k] for k in columns)
        require(key not in result and len(result) < MAX_IDENTITIES, "duplicate or excessive identity")
        result.add(key)
    return result


def identities(dataset, files):
    if dataset == "statistics":
        out = {"days": keys(table(files, "daily"), "date"),
               "roots": keys(table(files, "timeline"), "number", "kind"),
               "measurement_locators": keys(table(files, "benchmarks"), "blob_sha", "line", "ordinal"),
               "measured_blobs": {(r["blob_sha"],) for r in table(files, "benchmarks")}}
        if "reports.tsv" in files:
            out["reports"] = keys(table(files, "reports"), "blob_sha")
        return out
    if dataset == "conversations":
        return {"roots": keys((r for r in table(files, "conversations") if r["kind"] in ("pr", "issue")),
                              "number", "kind"),
                "identified": keys((r for r in table(files, "conversations")
                                    if r["kind"] not in ("pr", "issue") and r["id"] != "0"),
                                   "number", "kind", "id")}
    if dataset == "events":
        return {group: keys((r for r in table(files, "events") if r["group"] == group), "id")
                for group in ("activity", "issues", "feed")}
    require(dataset == "attempts", "unknown dataset")
    return {"attempts": keys(table(files, "attempts"), "id", "run_attempt")}


class Visibility:
    """Track only comparable observed identities, not deletion or semantic equality."""
    def __init__(self):
        self.seen = {}
        self.last = {}
        self.gone = {}
        self.returned = {}
        self.observations = {}

    def add(self, current, *, union_only=False):
        for kind, values in current.items():
            previous = self.last.get(kind, set())
            seen = self.seen.setdefault(kind, set())
            gone = self.gone.setdefault(kind, set())
            returned = self.returned.setdefault(kind, set())
            missing = previous-values
            require(not (union_only and missing), "union index identity loss")
            gone.update(missing)
            returned.update((values-previous)&gone)
            seen.update(values)
            require(len(seen) <= MAX_IDENTITIES, "historical identity bound exceeded")
            self.last[kind] = values
            self.observations[kind] = self.observations.get(kind, 0)+1

    def summary(self):
        return {kind: dict(ever_observed=len(values), latest=len(self.last[kind]),
                           not_in_latest=len(values-self.last[kind]),
                           ever_disappeared=len(self.gone[kind]), reappeared=len(self.returned[kind]),
                           snapshots_observed=self.observations[kind])
                for kind, values in self.seen.items()}


def validate(dataset, files, legacy):
    """Existing semantic checks, with the old incomplete observation explicitly preserved."""
    meta = json.loads(files["metrics.json"])
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for name, value in files.items():
            (root/name).write_bytes(value)
        if dataset == "statistics":
            result = verify_evidence.statistics(root, meta, legacy_catalog=legacy)
            gaps = {"catalog_unavailable": int(legacy),
                    "skipped_budget": meta["benchmark"]["skipped_budget"]}
            return result, gaps
        if dataset == "conversations":
            counts = evidence.conversation_check(root/"conversations.tsv", meta["observed"])
            require(counts == meta["states"], "conversation counts mismatch")
            observed = meta["observed"]
            # Older partial observations remain valid historical evidence.
            gaps = {k: observed.get(k, 0) for k in ("gaps", "stopped", "denied", "errors", "unvisited")}
            gaps["expected_count_mismatch_categories"] = sum(
                observed[k] != observed[k+"_expected"] for k in evidence.discussions.KINDS.values())
            anonymous = sum(r["id"] == "0" and r["kind"] not in ("pr", "issue")
                            for r in table(files, "conversations"))
            return {"anonymous_rows": anonymous}, gaps
        if dataset == "events":
            counts = verify_evidence.check(root, "events")
            gaps = {group+"_"+k: record[k] for group, record in meta["sources"].items()
                    for k in ("gaps", "more")}
            return counts, gaps
        require(dataset == "attempts", "unknown dataset")
        records = attempt_index.decode(files["attempts.tsv"].decode("ascii").splitlines()[1:])
        require(len(records) == meta["records"], "attempt count mismatch")
        return {"records": len(records)}, {"unresolved": meta["unresolved"]}


def tip(repo, dataset):
    require(dataset in ANCHORS, "unknown branch")
    return batch.git(repo, "rev-parse", "--verify", "refs/remotes/origin/"+dataset+"^{commit}",
                     cap=64).decode("ascii").strip()


def audit(archive, *, max_snapshots=128, max_bytes=512*1024**2):
    require(type(max_bytes) is int and 0 < max_bytes <= 2048*1024**2, "invalid read budget")
    repo = objects.git_dir(archive)
    reader = Reader(repo, max_bytes)
    started = time.monotonic()
    # Resolve each tip once so the report is reproducible even if local refs move.
    tips = {name: tip(repo, name) for name in ANCHORS}
    history = chain(repo, tips["history"], *ANCHORS["history"], max_snapshots)
    history_order = {sha: i for i, sha in enumerate(history)}
    latest_history = reader.snapshot("history", history[-1])
    links_bytes = sum(map(len, latest_history.values()))
    report = {}
    for dataset in DATASETS:
        cuts = chain(repo, tips[dataset], *ANCHORS[dataset], max_snapshots)
        tracker = Visibility()
        details = []
        last_pin = -1
        for i, cut in enumerate(cuts):
            legacy = dataset == "statistics" and i == 0
            files = reader.snapshot(dataset, cut, legacy=legacy)
            result, gaps = validate(dataset, files, legacy)
            require(all(type(v) is int and v >= 0 for v in gaps.values()), "invalid gap counts")
            current = identities(dataset, files)
            tracker.add(current, union_only=dataset == "attempts")
            if dataset == "attempts":
                meta = health.checked("attempts", files)
                pin = meta["history"]
                require(pin in history_order and history_order[pin] >= last_pin, "invalid or regressed history link")
                if i == 0:
                    require(pin == ANCHORS["attempts"][1], "invalid bootstrap history link")
                last_pin = history_order[pin]
                linked = latest_history if pin == history[-1] else reader.snapshot("history", pin)
                if pin != history[-1]:
                    links_bytes += sum(map(len, linked.values()))
                link = health.attempt_contract(files, linked, latest_history)
                require(not any(k.endswith("_identity_loss") for k in link["issues"]),
                        "historical attempt linkage loss")
                result = link["observations"]
                del linked
            details.append(dict(snapshot=cut, checksums=len(files)-1,
                                logical_bytes=sum(map(len, files.values())), counts=result,
                                observed_gaps={k:v for k,v in gaps.items() if v}))
        report[dataset] = dict(anchor=cuts[0], tip=cuts[-1], snapshots=len(cuts),
                               checksums=sum(d["checksums"] for d in details),
                               logical_bytes=sum(d["logical_bytes"] for d in details),
                               identities=tracker.summary(), observations=details,
                               snapshots_with_gaps=sum(bool(d["observed_gaps"]) for d in details))
    return dict(anchored_chains_complete=True, datasets=report, history_tip=history[-1],
                snapshots=sum(d["snapshots"] for d in report.values()),
                verified_checksums=sum(d["checksums"] for d in report.values()),
                logical_snapshot_bytes=sum(d["logical_bytes"] for d in report.values()),
                linked_history_bytes_read=links_bytes, total_logical_bytes_read=reader.bytes,
                network_requests=0, elapsed_s=round(time.monotonic()-started, 3))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=Path("."))
    parser.add_argument("--max-snapshots", type=int, default=128)
    parser.add_argument("--max-mib", type=int, default=512)
    args = parser.parse_args()
    try:
        result = audit(args.archive, max_snapshots=args.max_snapshots, max_bytes=args.max_mib*1024**2)
        print(json.dumps(result, sort_keys=True))
    except Exception as exc:
        parser.exit(2, "Evidence chain audit failed (" + type(exc).__name__ + "); no complete claim.\n")


if __name__ == "__main__":
    main()
