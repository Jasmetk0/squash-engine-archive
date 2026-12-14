"""Bounded, offline replay of the public history branch from its known root."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import time

import audit_public
import benchmark_index as batch
import history_targets
import public
import report_sha_audit as objects
import runindex

ROOT = "d4f26db92863b5d5ddf42db4d9e2d41a0d337c73"
REF = "refs/remotes/origin/history"
FILES = public.FILES | {"SHA256SUMS"}
FILE_LIMIT = 40 * 1024**2
MAX_IDENTITIES = 500000


def require(ok, message):
    if not ok:
        raise ValueError(message)


def chain(repo, tip, root, limit):
    require(objects.oid(tip) and objects.oid(root), "invalid snapshot identity")
    require(type(limit) is int and 1 <= limit <= 2048, "invalid snapshot limit")
    raw = batch.git(repo, "rev-list", "--first-parent", "--max-count=" + str(limit + 1),
                    tip, cap=42 * (limit + 1))
    shas = raw.decode("ascii").splitlines()
    require(bool(shas) and shas[0] == tip and shas[-1] == root and len(shas) <= limit,
            "known root not reached within bound")
    require(len(shas) == len(set(shas)) and all(map(objects.oid, shas)),
            "invalid snapshot chain")
    shas.reverse()
    # Read actual parent headers: rev-list can hide parents at shallow boundaries.
    for i, sha in enumerate(shas):
        header = batch.git(repo, "cat-file", "commit", sha, cap=16384).split(b"\n\n", 1)[0]
        parents = [line[7:].decode("ascii") for line in header.splitlines()
                   if line.startswith(b"parent ")]
        require(parents == ([shas[i - 1]] if i else []), "nonlinear or truncated snapshot chain")
    return shas


def snapshot_files(repo, sha, directory, remaining):
    raw = batch.git(repo, "ls-tree", "-z", sha, cap=8192)
    entries = {}
    for entry in raw.decode("ascii").split("\0"):
        if not entry:
            continue
        meta, name = entry.split("\t")
        mode, kind, oid = meta.split()
        require(name in FILES and name not in entries and mode == "100644"
                and kind == "blob" and objects.oid(oid), "invalid public tree")
        entries[name] = oid
    require(set(entries) == FILES, "unexpected public file set")
    size = 0
    for name in sorted(FILES):
        data = objects.read_blob(repo, entries[name], min(FILE_LIMIT, remaining - size))
        require(data is not None, "missing snapshot file")
        size += len(data)
        require(size <= remaining, "total read budget exceeded")
        (directory / name).write_bytes(data)
    return size


def replay(archive, *, tip=None, root=ROOT, max_snapshots=128, max_bytes=512 * 1024**2,
          missing_limit=0, sha=None):
    """Return a verified public report and the exact recovery inventory for local use."""
    require(type(max_bytes) is int and 0 < max_bytes <= 2048 * 1024**2, "invalid byte budget")
    require(type(missing_limit) is int and 0 <= missing_limit <= 50, "invalid output limit")
    require(sha is None or objects.oid(sha), "invalid lookup identity")
    repo = objects.git_dir(archive)
    if tip is None:
        tip = batch.git(repo, "rev-parse", "--verify", REF + "^{commit}", cap=64).decode("ascii").strip()
    shas = chain(repo, tip, root, max_snapshots)
    started = time.monotonic()
    seen = {}
    disappeared = set()
    reappeared = set()
    previous_graph = set()
    baseline = None
    total_bytes = 0
    first_runs = last_runs = versions = 0
    with tempfile.TemporaryDirectory() as work:
        directory = Path(work) / "snapshot"
        directory.mkdir()
        previous = Path(work) / "previous-runs.tsv"
        for index, cut in enumerate(shas):
            total_bytes += snapshot_files(repo, cut, directory, max_bytes - total_bytes)
            result = audit_public.audit(directory, previous if index else None)
            meta = json.loads((directory / "metrics.json").read_bytes())
            runs, _, _ = runindex._load(directory / "runs.tsv")
            if index:
                versions += result["continuity"]["versions_changed"]
            else:
                first_runs = len(runs)
                audit_public.continuity({}, runs, meta["runs"])
            last_runs = len(runs)
            # Each immutable Git identity must have the same parents and timestamp
            # wherever it appears. Only a visibility change can remove it.
            current = set()
            for oid, parents, stamp in audit_public.tsv(
                    directory / "commits.tsv", "commit_sha parent_shas committer_unix"):
                require(objects.oid(oid), "invalid historical commit identity")
                value = (parents, stamp)
                old = seen.get(oid)
                if old is not None:
                    require(old[:2] == value, "conflicting immutable commit metadata")
                    seen[oid] = (*value, old[2], cut)
                else:
                    require(len(seen) < MAX_IDENTITIES, "identity budget exceeded")
                    seen[oid] = (*value, cut, cut)
                current.add(oid)
            require(len(current) == result["commits"], "graph count mismatch")
            if cut == history_targets.BASELINE:
                with (directory / "commits.tsv").open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                require(digest == history_targets.SHA256 and len(current) == history_targets.BASELINE_COUNT,
                        "pinned baseline mismatch")
                baseline = frozenset(current)
            disappeared.update(previous_graph - current)
            reappeared.update((current - previous_graph) & disappeared)
            previous_graph = current
            previous.write_bytes((directory / "runs.tsv").read_bytes())
    missing = set(seen) - previous_graph
    pinned = tuple(dict.fromkeys(history_targets.OLDER + history_targets.LATER))
    legacy = set(pinned)
    require(all(map(objects.oid, legacy)), "invalid pinned recovery targets")
    report = dict(root=root, tip=tip, snapshots=len(shas), verified_checksums=len(shas)*len(public.FILES),
                  logical_snapshot_bytes=total_bytes, graph_union=len(seen), latest_graph=len(previous_graph),
                  previously_observed_not_in_latest=len(missing), ever_disappeared=len(disappeared),
                  reappeared=len(reappeared), pinned_recovery_candidates=len(legacy),
                  graph_union_plus_pinned_candidates=len(set(seen) | legacy),
                  pinned_candidates_outside_graph_union=len(legacy - seen.keys()),
                  first_runs=first_runs, latest_runs=last_runs, runs_added=last_runs-first_runs,
                  run_identity_losses=0, run_versions_changed=versions,
                  anchored_chain_complete=True, network_requests=0,
                  elapsed_s=round(time.monotonic()-started, 3))
    def record(oid):
        entry = seen.get(oid)
        return dict(sha=oid, first_snapshot=entry[2] if entry else None,
                    last_snapshot=entry[3] if entry else None, in_latest_graph=oid in previous_graph,
                    pinned_candidate=oid in legacy, observed_in_graph=entry is not None)
    if missing_limit:
        report["missing_sample"] = [record(oid) for oid in sorted(missing)[:missing_limit]]
    if sha is not None:
        report["lookup"] = record(sha)
    inventory = dict(observed=frozenset(seen), latest=frozenset(previous_graph),
                     pinned=pinned, baseline=baseline, snapshots=tuple(shas))
    return report, inventory


def audit(archive, **options):
    """Audit the archived chain, not the completeness or availability of source objects."""
    return replay(archive, **options)[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=Path("."))
    parser.add_argument("--tip", help="exact public history snapshot SHA; defaults to local origin/history")
    parser.add_argument("--max-snapshots", type=int, default=128)
    parser.add_argument("--max-mib", type=int, default=512)
    parser.add_argument("--missing-limit", type=int, default=0)
    parser.add_argument("--sha", help="one exact source commit SHA to locate")
    args = parser.parse_args()
    try:
        result = audit(args.archive, tip=args.tip, max_snapshots=args.max_snapshots,
                       max_bytes=args.max_mib*1024**2, missing_limit=args.missing_limit, sha=args.sha)
        print(json.dumps(result, sort_keys=True))
    except Exception as exc:
        # Do not publish raw Git output, paths, or partial completeness claims.
        parser.exit(2, "History chain audit failed (" + type(exc).__name__ + "); no complete claim.\n")


if __name__ == "__main__":
    main()
