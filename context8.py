"""Small offline evidence packets. No prose or private source data."""
from itertools import islice

import experiment_catalog as catalog
import project_memory as memory
from ledger import require


TABLES = ("timeline", "commits", "runs", "attempts", "reports", "benchmarks", "conversations", "events")
LIMITS = {
    "timeline": "formal_status_only",
    "commits": "graph_presence_not_integration",
    "runs": "latest_observed_workflow_not_test_verdict",
    "attempts": "prior_workflow_not_log_availability",
    "benchmarks": "report_commit_not_measured_revision",
    "conversations": "metadata_not_decision",
    "events": "recorded_event_not_causality",
}


def entry(snap, name, line, row, links):
    memory.validate(name, row)
    source = snap.sources[name]
    return dict(table=name, line=line, record=row, links=sorted(links), limitation=LIMITS[name],
                source_url=catalog.ARCHIVE + source["snapshot"] + f"/{name}.tsv#L{line}")


def roots(snap, numbers, sha):
    seen = set()
    for line, row in snap.rows("timeline"):
        direct = row["number"] in numbers
        if not direct and (sha is None or sha not in (row["head_sha"], row["merge_sha"])):
            continue
        roles = memory.root_revisions(row)
        require(row["number"] not in seen)
        seen.add(row["number"])
        if direct:
            require(numbers[row["number"]] in (None, row["kind"]))
        links = {"exact_number"} if direct else set()
        links.update(roles.get(sha, ()))
        yield entry(snap, "timeline", line, row, links), roles


def matching(snap, name, field, keys):
    if not keys:
        return
    for line, row in snap.rows(name):
        links = keys.get(row[field])
        if links:
            yield entry(snap, name, line, row, links)


def discussions(snap, numbers):
    roots_seen = set()
    for line, row in snap.rows("conversations"):
        key = row["number"]
        if key not in numbers:
            continue
        kind = row["kind"]
        require(kind in memory.discussions.KINDS)
        if kind in ("pr", "issue"):
            require(key not in roots_seen and numbers[key] in (None, kind))
            roots_seen.add(key)
        yield entry(snap, "conversations", line, row, {"exact_number"})


def workflows(snap, revisions):
    """Match both id and immutable metadata, count only known prior positions."""
    if not revisions:
        return
    prior = {}
    for line, row in snap.rows("attempts"):
        memory.runindex._validate(tuple(row.values())[:8])
        memory.validate("attempts", row)
        n = int(row["run_attempt"])
        group = prior.setdefault(row["id"], {})
        require(n <= 10000 and n not in group)
        group[n] = (line, row)
    seen = set()
    for line, row in snap.rows("runs"):
        rid = row["id"]
        require(rid not in seen)
        seen.add(rid)
        links = revisions.get(row["head_sha"])
        if not links and rid not in prior:
            continue
        memory.runindex._validate(tuple(row.values()))
        n = int(row["run_attempt"])
        require(n <= 10000)
        siblings = prior.get(rid, {})
        for _, other in siblings.values():
            require(all(row[k] == other[k] for k in ("head_sha", "workflow_id")))
        if not links:
            continue
        item = entry(snap, "runs", line, row, links)
        item["missing_prior_count"] = n - 1 - sum(k < n for k in siblings)
        item["outside_prior_range"] = sum(k >= n for k in siblings)
        yield item
        for k in sorted(siblings):
            if k < n:
                pos, previous = siblings[k]
                yield entry(snap, "attempts", pos, previous, {"run_id_workflow_and_head"} | links)


def interleave(*groups):
    # Avoid spending the first page on an entire discussion thread.
    active = list(map(iter, groups))
    while active:
        remaining = []
        for group in active:
            item = next(group, None)
            if item is not None:
                yield item
                remaining.append(group)
        active = remaining


def selected(number=None, sha=None, subsystem=None):
    if subsystem is not None:
        records = list(catalog.related(subsystem=subsystem))
        if not any(r["engine_sha"] for r in records):
            return ("timeline", "conversations", "events")
    return TABLES


def query(*, number=None, sha=None, subsystem=None, limit=5, budget=4096,
          cursor=None, snapshot=None, age_at=None):
    require(sum(v is not None for v in (number, sha, subsystem)) == 1)
    records = list(catalog.related(number, sha, subsystem))
    numbers = {str(number): None} if number is not None else {}
    revisions = {sha: {"requested_revision"}} if sha else {}
    for record in records:
        key = str(record["number"])
        require(numbers.get(key) in (None, record["kind"]))
        numbers[key] = record["kind"]
        if record["engine_sha"]:
            revisions.setdefault(record["engine_sha"], set()).add("reviewed_revision")

    names = selected(number, sha, subsystem)
    snap = snapshot or memory.Snapshot(names)
    sources = {k: snap.sources[k] for k in names}
    for name, source in sources.items():
        require(memory.SHA.fullmatch(source["snapshot"]) and source["file"] == name + ".tsv")
        memory.utc(source["observed_at"])
    sources.update(task_topics=catalog.topics(number, subsystem), catalog_sha256=catalog.digest(), completeness="unknown",
                   private_originals="not_accessed", network_requests=0)
    primary = []
    for item, roles in roots(snap, numbers, sha):
        primary.append(item)
        if number is not None:
            numbers[str(number)] = item["record"]["kind"]
            for oid, role in roles.items():
                revisions.setdefault(oid, set()).update(role)
    if revisions:
        catalog.check_index(snap)
    actions = list(workflows(snap, revisions))
    discussion = list(discussions(snap, numbers)) if numbers else []
    identities = {n: {"exact_number"} for n in numbers}

    def rows(offset):
        groups = interleave(
            (dict(table="reviewed", record=r) for r in records),
            primary, matching(snap, "commits", "commit_sha", revisions),
            actions,
            matching(snap, "benchmarks", "commit_sha", revisions),
            discussion,
            matching(snap, "events", "number", identities))
        return islice(groups, offset, None)

    return memory.page("context", sources, [number, sha, subsystem], rows, limit, budget, cursor, age_at)
