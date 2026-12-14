"""Offline readiness audit of a verified public benchmark catalog, not a speedup estimator."""
from collections import Counter, defaultdict
from pathlib import Path
import json
import sys

import evidence_chain as chain
import project_memory as memory
import report_sha_audit as objects
from ledger import require


# Match explicit arm vocabulary only. Never combine cold and warm or units.
FAMILIES = (
    ("before", "after", ("duration", "size")),
    ("baseline", "candidate", ("duration", "size")),
    ("original", "reduced", ("duration", "size")),
    ("before_cold", "after_cold", ("duration", "size")),
    ("before_warm", "after_warm", ("duration", "size")),
    ("a", "b", ("wall", "cpu")),
)
ARM = {arm+"_"+metric: (left+"__"+right+"_"+metric, side)
       for left, right, metrics in FAMILIES for metric in metrics
       for side, arm in enumerate((left, right))}
MAX_ROWS = 120000
MAX_REPORTS = 10000


def counts(values):
    return dict(sorted(Counter(values).items()))


def scenario(row):
    return row["operation"], int(row["players"]), int(row["week"])


def gaps(row):
    op, players, week = scenario(row)
    return tuple(name for name, absent in (
        ("operation", op == "unspecified"), ("players", players == 0),
        ("week", week == 0)) if absent)


def pair_state(arms):
    """Only structural readiness, even when both explicit arms agree."""
    left, right = arms[0], arms[1]
    if len(left) > 1 or len(right) > 1:
        return "ambiguous_arm"
    if not left or not right:
        return "missing_arm"
    a, b = left[0], right[0]
    if a["unit"] != b["unit"]:
        return "different_unit"
    if scenario(a) != scenario(b):
        return "different_scenario"
    if gaps(a) or gaps(b):
        return "incomplete_scenario"
    return "same_public_scenario"


def summarize(catalog, measurements):
    """Validate identities and count observed rows, never independent experiments."""
    reports = {}
    formats = defaultdict(Counter)
    for row in catalog:
        memory.validate("reports", row)
        blob = row["blob_sha"]
        require(objects.oid(blob) and objects.oid(row["commit_sha"]))
        require(blob not in reports and len(reports) < MAX_REPORTS)
        reports[blob] = row
        fmt = formats[row["format"]]
        fmt["reports"] += 1
        fmt["status_"+row["status"]] += 1
        fmt["catalog_bytes"] += int(row["bytes"])
        fmt["invalid_records"] += int(row["invalid"])
    seen = set()
    used = Counter()
    missing = Counter()
    patterns = Counter()
    units = Counter()
    ops = Counter()
    paired = defaultdict(lambda: ([], []))
    non_markdown_arms = 0
    complete = 0
    for row in measurements:
        memory.validate("benchmarks", row)
        blob = row["blob_sha"]
        report = reports.get(blob)
        require(report is not None and report["status"] == "indexed")
        require((row["commit_sha"], row["committer_unix"]) ==
                (report["commit_sha"], report["committer_unix"]))
        key = blob, int(row["line"]), int(row["ordinal"])
        require(min(key[1:]) > 0 and key not in seen and len(seen) < MAX_ROWS)
        seen.add(key)
        used[blob] += 1
        fmt = formats[report["format"]]
        fmt["measurements"] += 1
        absent = gaps(row)
        missing.update(absent)
        patterns["+".join(absent) or "none"] += 1
        complete += int(not absent)
        fmt["complete_public_scenario"] += int(not absent)
        units[row["unit"]] += 1
        ops[row["operation"]] += 1
        arm = ARM.get(row["metric"])
        if arm is not None:
            if report["format"] == "md":
                family, side = arm
                paired[(blob, key[1], family)][side].append(row)
            else:
                non_markdown_arms += 1
    for blob, row in reports.items():
        n = used[blob]
        require(n == int(row["measurements"]) and bool(n) == (row["status"] == "indexed"))
        formats[row["format"]]["reports_with_measurements"] += int(bool(n))
    pair_states = counts(pair_state(arms) for arms in paired.values())
    return dict(
        catalog_reports=len(reports), reports_with_measurements=len(used),
        measurements=len(seen), complete_public_scenario=complete,
        missing_public_context=dict(sorted(missing.items())),
        public_context_patterns=dict(sorted(patterns.items())),
        formats={k: dict(sorted(v.items())) for k, v in sorted(formats.items())},
        operations=dict(sorted(ops.items())), units=dict(sorted(units.items())),
        markdown_explicit_arm_groups=len(paired), markdown_arm_group_states=pair_states,
        non_markdown_arm_measurements=non_markdown_arms,
        automatically_comparable_measurements=0,
        comparison_blockers=["measured_revision", "platform", "configuration",
                             "hardware", "sample_and_seed", "warmup_state"],
        source_completeness="not_assessed", originals="not_assessed",
        counts_are_observations_not_experiments=True)


def audit(archive, *, max_snapshots=128, max_bytes=128*1024**2):
    require(type(max_bytes) is int and 0 < max_bytes <= 512*1024**2)
    repo = objects.git_dir(archive)
    tip = chain.tip(repo, "statistics")
    cuts = chain.chain(repo, tip, *chain.ANCHORS["statistics"], max_snapshots)
    reader = chain.Reader(repo, max_bytes)
    files = reader.snapshot("statistics", tip, legacy=len(cuts)==1)
    result, _ = chain.validate("statistics", files, len(cuts)==1)
    require(result["reports"] is not None)
    report = summarize(chain.table(files, "reports"), chain.table(files, "benchmarks"))
    require(report["catalog_reports"] == result["reports"] and
            report["measurements"] == result["measurements"])
    meta = json.loads(files["metrics.json"])
    return dict(snapshot=tip, observed_at=memory.utc(meta["finish"]),
                ancestry_snapshots=len(cuts), verified_checksums=len(files)-1,
                logical_bytes_read=reader.bytes, network_requests=0, **report)


def main():
    parser = memory.Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--archive", type=Path, default=Path("."))
    parser.add_argument("--max-snapshots", type=int, default=128)
    parser.add_argument("--max-mib", type=int, default=128)
    args = parser.parse_args()
    result = audit(args.archive, max_snapshots=args.max_snapshots,
                   max_bytes=args.max_mib*1024**2)
    sys.stdout.buffer.write(memory.encode(result))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("Benchmark readiness unavailable. Check catalog, snapshot and bounds.")
