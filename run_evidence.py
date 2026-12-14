"""Offline, bounded Actions attempt evidence for one exact public run ID."""
import argparse
import re
import sys
from pathlib import Path

import archive_health as health
import attempt_index
import evidence_chain as chain
import project_memory as memory
import report_sha_audit as objects
import runindex
from ledger import require


def history_row(files, run_id):
    lines = files["runs.tsv"].decode("ascii").splitlines()
    require(re.fullmatch(r"#runs-v1\t\d+\t\d+", lines[0]))
    require(lines[1] == runindex.HEADER)
    matches = [(i, runindex._validate(tuple(line.split("\t"))))
               for i, line in enumerate(lines[2:], 3)
               if line.split("\t", 1)[0] == run_id]
    require(len(matches) <= 1)
    return matches[0] if matches else None


def prior_rows(files, run_id):
    lines = files["attempts.tsv"].decode("ascii").splitlines()
    require(lines[0] == attempt_index.HEADER)
    attempt_index.decode(lines[1:])
    return [(i, tuple(line.split("\t"))) for i, line in enumerate(lines[1:], 2)
            if line.split("\t", 1)[0] == run_id]


def combine(run_id, latest, linked, earlier, *, same_cut=False):
    """Keep distinct observations of a pair; count its identity only once."""
    require(re.fullmatch(r"[1-9][0-9]{0,18}", run_id))
    observations = {}
    identity = None
    latest_n = int(latest[1][2]) if latest else None
    linked_n = int(linked[1][2]) if linked else None
    require(linked_n is None or (latest_n is not None and linked_n <= latest_n))
    if same_cut:
        require(latest == linked)
    inputs = []
    if latest:
        inputs.append(("history", latest))
    if linked and not same_cut:
        inputs.append(("linked_history", linked))
    inputs.extend(("attempts", item) for item in earlier)
    seen = set()
    for origin, (line, fields) in inputs:
        row = runindex._validate(tuple(fields[:8]))
        require(row[0] == run_id and type(line) is int and line >= 2)
        n = int(row[2])
        require(1 <= n <= 10000 and (origin, n) not in seen)
        seen.add((origin, n))
        current_identity = (row[1], row[7])
        require(identity is None or identity == current_identity)
        identity = current_identity
        record = dict(zip(runindex.HEADER.split("\t"), row))
        if origin == "attempts":
            require(len(fields) == 9)
            record["observed_at"] = memory.utc(fields[8])
        else:
            require(len(fields) == 8)
        observations.setdefault(n, []).append(dict(source=origin, line=line, record=record))

    expected = set(range(1, latest_n + 1)) if latest_n is not None else set()
    observed = set(observations)
    summary = dict(latest_attempt=latest_n, linked_latest_attempt=linked_n,
                   observed_within_latest=len(observed & expected) if latest_n else None,
                   not_observed_within_latest=len(expected - observed) if latest_n else None,
                   outside_latest_count=len(observed - expected),
                   originals="not_assessed",
                   source_completeness="not_assessed")
    result = []
    for n in sorted(expected | observed):
        values = observations.get(n, [])
        if n not in expected:
            scope = "outside_latest_observation"
        elif linked_n is not None and n < linked_n:
            scope = "prior_at_linked_cut"
        else:
            scope = "not_prior_at_linked_cut"
        result.append(dict(run_attempt=n, scope=scope,
                           evidence_status="observed" if values else "not_observed",
                           observations=values))
    return summary, result


def query(archive, run_id, *, limit=5, budget=4096, cursor=None,
          max_snapshots=128, max_bytes=128*1024**2):
    require(type(max_bytes) is int and 0 < max_bytes <= 512*1024**2)
    require(type(run_id) is int and 0 < run_id < 10**19)
    repo = objects.git_dir(archive)
    history_tip = chain.tip(repo, "history")
    attempts_tip = chain.tip(repo, "attempts")
    history = chain.chain(repo, history_tip, *chain.ANCHORS["history"], max_snapshots)
    chain.chain(repo, attempts_tip, *chain.ANCHORS["attempts"], max_snapshots)
    reader = chain.Reader(repo, max_bytes)
    attempts = reader.snapshot("attempts", attempts_tip)
    meta = health.checked("attempts", attempts)
    pin = meta["history"]
    require(pin in history)
    latest = reader.snapshot("history", history_tip)
    linked = latest if pin == history_tip else reader.snapshot("history", pin)
    contract = health.attempt_contract(attempts, linked, latest)
    require(not any(k.endswith("_identity_loss") for k in contract["issues"]))
    rid = str(run_id)
    summary, items = combine(rid, history_row(latest, rid), history_row(linked, rid),
                             prior_rows(attempts, rid), same_cut=pin == history_tip)

    def receipt(files, snapshot):
        metrics = health.checked("history", files)
        stamp = metrics.get("runs_finished_at") or metrics.get("finish") or metrics.get("finished_at")
        return dict(snapshot=snapshot, file="runs.tsv", observed_at=memory.utc(stamp))

    evidence = dict(history=receipt(latest, history_tip), linked_history=receipt(linked, pin),
                    attempts=dict(snapshot=attempts_tip, file="attempts.tsv",
                                  observed_at=memory.utc(meta["finish"])),
                    coverage=summary, logical_bytes_read=reader.bytes, network_requests=0)
    return memory.page("run_evidence", evidence, [rid], lambda offset: iter(items[offset:]),
                       limit, budget, cursor)


def main():
    parser = memory.Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--archive", type=Path, default=Path("."))
    parser.add_argument("--run", type=int, required=True)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--budget", type=int, default=4096)
    parser.add_argument("--cursor")
    parser.add_argument("--max-snapshots", type=int, default=128)
    parser.add_argument("--max-mib", type=int, default=128)
    args = parser.parse_args()
    result = query(args.archive, args.run, limit=args.limit, budget=args.budget,
                   cursor=args.cursor, max_snapshots=args.max_snapshots,
                   max_bytes=args.max_mib*1024**2)
    sys.stdout.buffer.write(memory.encode(result))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("Run evidence unavailable. Check archive ancestry, snapshots and bounds.")
