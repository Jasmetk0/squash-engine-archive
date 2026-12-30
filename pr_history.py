"""Offline PR observation history from anchored public snapshots, not a causal attribution."""
import json
from pathlib import Path
import re
import sys
from dataclasses import dataclass

import evidence_chain as chain
import project_memory as memory
import report_sha_audit as objects
import timeline
from ledger import require


TABLES = {
    "history": ("timeline", "refs", "commits", "runs"),
    "statistics": ("timeline", "reports", "benchmarks"),
    "conversations": ("conversations",),
    "events": ("events",),
}
MAX_OBSERVATIONS = 50000
MAX_REVISIONS = 10000


@dataclass(frozen=True)
class Cut:
    branch: str
    sha: str
    observed_at: str
    files: dict
    runs_observed_at: str | None = None


def rows(cut, name):
    """Preserve physical row locators; never output a non-allowlisted field."""
    raw = cut.files[name + ".tsv"].decode("ascii").splitlines()
    start = 1 if name == "runs" else 0
    if start:
        require(re.fullmatch(r"#runs-v1\t\d+\t\d+", raw[0]))
    fields = memory.TABLES[name][1].split()
    require(raw[start].split("\t") == fields)
    for line, text in enumerate(raw[start+1:], start+2):
        values = text.split("\t")
        require(len(values) == len(fields))
        yield line, dict(zip(fields, values))


def evidence(cut, name, line, record, links):
    memory.validate(name, record)
    require(objects.oid(cut.sha))
    stamp = cut.runs_observed_at if name == "runs" and cut.runs_observed_at else cut.observed_at
    return dict(branch=cut.branch, snapshot=cut.sha, observed_at=memory.utc(stamp),
                table=name, line=line, links=sorted(links), record=record)


def add_role(revisions, value, role):
    if value == "-":
        return
    require(objects.oid(value) and value != "0"*40)
    revisions.setdefault(value, set()).add(role)
    require(len(revisions) <= MAX_REVISIONS)


def roots(cuts, number):
    revisions = {}
    observations = []
    root_count = 0
    for cut in cuts:
        if cut.branch not in ("history", "statistics"):
            continue
        found = False
        for line, record in rows(cut, "timeline"):
            if record["number"] != number:
                continue
            require(not found and record["kind"] == "pr")
            found = True
            root_count += 1
            timeline.Row.parse("\t".join(record.values())+"\n")
            add_role(revisions, record["head_sha"], "observed_pr_head")
            add_role(revisions, record["merge_sha"], "observed_actual_merge")
            observations.append(evidence(cut, "timeline", line, record, ["exact_pr_number"]))
        if cut.branch != "history":
            continue
        for line, record in rows(cut, "refs"):
            if record["id"] != number or record["kind"] not in ("pull_head", "pull_merge"):
                continue
            role = ("observed_pr_head" if record["kind"] == "pull_head"
                    else "observed_test_merge_ref")
            add_role(revisions, record["sha"], role)
            observations.append(evidence(cut, "refs", line, record, ["exact_pr_ref", role]))
    return revisions, observations, root_count


def related(name, row, number, revisions):
    """Only direct identities and exact SHA equality; never infer ancestry membership."""
    links = set()
    if name in ("conversations", "events") and row["number"] == number:
        if name == "conversations":
            require(row["kind"] != "issue")
        links.add("exact_pr_number")
    if name == "events":
        fields = ("before", "after")
    elif name == "runs":
        fields = ("head_sha",)
    elif name in ("commits", "reports", "benchmarks"):
        fields = ("commit_sha",)
    else:
        fields = ()
    for field in fields:
        for role in revisions.get(row[field], ()):
            links.add(field + "_equals_" + role)
    return links


def assemble(cuts, number):
    """Return observation counts, not unique runs, metrics or implementation claims."""
    require(re.fullmatch(r"[1-9][0-9]{0,18}", number))
    revisions, items, root_count = roots(cuts, number)
    require(len(items) <= MAX_OBSERVATIONS)
    for cut in cuts:
        for name in TABLES[cut.branch]:
            if name in ("timeline", "refs") or name+".tsv" not in cut.files:
                continue
            for line, record in rows(cut, name):
                links = related(name, record, number, revisions)
                if links:
                    require(len(items) < MAX_OBSERVATIONS)
                    items.append(evidence(cut, name, line, record, links))
    items.sort(key=lambda row: (row["observed_at"], row["branch"], row["snapshot"],
                               row["table"], row["line"]))
    counts = {}
    for item in items:
        name = item["table"]
        counts[name] = counts.get(name, 0) + 1
    summary = dict(pr=int(number), root_observed=bool(root_count),
                   root_observations=root_count, revision_identities=len(revisions),
                   role_counts={role: sum(role in values for values in revisions.values())
                                for role in ("observed_pr_head", "observed_actual_merge",
                                             "observed_test_merge_ref")},
                   table_observations=counts, observations=len(items),
                   originals="not_assessed", implementation_membership="not_assessed",
                   source_completeness="not_assessed")
    return summary, items


def load(archive, max_snapshots, max_bytes):
    require(type(max_bytes) is int and 0 < max_bytes <= 512*1024**2)
    repo = objects.git_dir(archive)
    reader = chain.Reader(repo, max_bytes)
    cuts = []
    tips = {branch: chain.tip(repo, branch) for branch in TABLES}
    for branch, names in TABLES.items():
        shas = chain.chain(repo, tips[branch], *chain.ANCHORS[branch], max_snapshots)
        for index, sha in enumerate(shas):
            legacy = branch == "statistics" and index == 0
            files = reader.snapshot(branch, sha, legacy=legacy)
            meta = json.loads(files["metrics.json"])
            stamp = memory.utc(meta.get("finish") or meta.get("finished_at"))
            tables = {name+".tsv": files[name+".tsv"] for name in names
                      if name+".tsv" in files}
            clock = memory.utc(meta["runs_finished_at"]) if "runs_finished_at" in meta else None
            cuts.append(Cut(branch, sha, stamp, tables, clock))
    return cuts, tips, reader.bytes


def query(archive, number, *, limit=5, budget=8192, cursor=None,
          max_snapshots=128, max_bytes=512*1024**2):
    require(type(number) is int and 0 < number < 10**19)
    cuts, tips, size = load(archive, max_snapshots, max_bytes)
    summary, items = assemble(cuts, str(number))
    sources = dict(tips=tips, snapshot_count=len(cuts), coverage=summary,
                   logical_bytes_read=size, network_requests=0,
                   ordering="snapshot_observation_time")
    return memory.page("pr_history", sources, [number], lambda offset: iter(items[offset:]),
                       limit, budget, cursor)


def main():
    parser = memory.Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--archive", type=Path, default=Path("."))
    parser.add_argument("--number", type=int, required=True)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--budget", type=int, default=8192)
    parser.add_argument("--cursor")
    parser.add_argument("--max-snapshots", type=int, default=128)
    parser.add_argument("--max-mib", type=int, default=512)
    args = parser.parse_args()
    result = query(args.archive, args.number, limit=args.limit, budget=args.budget,
                   cursor=args.cursor, max_snapshots=args.max_snapshots,
                   max_bytes=args.max_mib*1024**2)
    sys.stdout.buffer.write(memory.encode(result))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("PR history unavailable. Check anchored snapshots and query bounds.")
