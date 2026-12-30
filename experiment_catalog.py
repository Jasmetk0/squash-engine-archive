"""Reviewed public experiment observations and unclassified measurements. Offline only."""
import hashlib
import re
from itertools import islice

import benchmark_index
import benchmark_readiness as readiness
import project_memory as memory
from ledger import require


SUBSYSTEMS = frozenset("replay storage rng simulation scheduling ranking draw admin history "
                       "portable population atp fax readers performance".split())
ENUMS = {
    "kind": {"issue", "pr"},
    "subsystem": SUBSYSTEMS,
    "variant": {"control", "candidate", "alternative", "replay_12", "replay_123", "replay_i"},
    "test": {"compact_validation", "numeric_type_injection", "set_count_injection",
             "both_injections", "performance", "regression", "unknown"},
    "outcome": {"passed", "failed", "cancelled", "timeout", "unavailable", "unknown"},
    "decision": {"unknown", "hold", "recommend_against", "rejected", "accepted",
                 "DECIDED", "PROVISIONAL", "TARGET", "OPEN", "DEFERRED", "LATER"},
    "quality": {"reported", "verified", "replicated"},
}
FIELDS = set(ENUMS) | set("id number comment updated_at observed_at engine_sha alternative_to benchmark".split())
ORIGIN = "https://github.com/Jasmetk0/squash-tour-beta/"
ARCHIVE = "https://github.com/Jasmetk0/squash-engine-archive/blob/"
UNKNOWN = "reported_scope_only_no_merge_or_speedup_inferred"


# One public assertion per observation. Never import source prose, paths or private object IDs.
_REPLAY = dict(kind="issue", number=2488, subsystem="replay", engine_sha=None,
               quality="reported", benchmark=None, observed_at="2026-12-30T22:26:19Z",
               comment=8234386942, updated_at="2026-12-30T20:54:55Z")
REVIEWED = (
    dict(id=1, kind="issue", number=2488, comment=8232536303, updated_at="2026-12-30T19:42:15Z",
         observed_at="2026-12-30T22:26:27Z", subsystem="portable", variant="control",
         alternative_to=None, engine_sha="ecdf78ffa25f32352c27218dd91f1fd3f3369db0",
         test="compact_validation", outcome="failed", decision="unknown", quality="reported",
         benchmark=None),
    dict(_REPLAY, id=2, variant="replay_12", alternative_to=None, test="numeric_type_injection",
         outcome="failed", decision="hold"),
    dict(_REPLAY, id=3, variant="replay_123", alternative_to=None, test="set_count_injection",
         outcome="failed", decision="recommend_against"),
    dict(_REPLAY, id=4, variant="replay_i", alternative_to=2, test="both_injections",
         outcome="passed", decision="unknown", comment=8234277679,
         updated_at="2026-12-30T20:50:39Z", observed_at="2026-12-30T22:26:27Z"),
)


def positive(value):
    require(type(value) is int and 0 < value < 2**63)


def object_id(value):
    require(type(value) is str and memory.SHA.fullmatch(value) and value != "0"*40)


# Closed benchmark schema. IDs below are reviewed digests of public test descriptors,
# never usernames, machine serials, secrets, file paths or hashes of private data.
HASHES = ("hardware", "configuration", "scenario", "harness", "seed_set")
COUNTS = ("players", "season_from", "season_to", "week_from", "week_to", "samples")
CHOICES = {
    "operation": memory.WORDS["operation"] - {"unspecified"},
    "metric": memory.WORDS["metric"],
    "unit": memory.WORDS["unit"],
    "platform": {"linux", "windows", "macos"},
    "statistic": {"single", "median", "mean", "p95", "total"},
    "warmup": {"cold", "warm"},
}
CONTEXT = (*HASHES, *COUNTS, *CHOICES)


def check_measurement(m):
    require(type(m) is dict and set(m) == {*CONTEXT, "value"})
    for key in HASHES:
        require(type(m[key]) is str and memory.HEX.fullmatch(m[key]) and m[key] != "0"*64)
    for key in COUNTS:
        positive(m[key])
    for key, choices in CHOICES.items():
        require(type(m[key]) is str and m[key] in choices)
    require((m["metric"], m["unit"]) in benchmark_index.FIELDS.values())
    require((m["season_from"], m["week_from"]) <= (m["season_to"], m["week_to"]))
    require((m["statistic"] == "single") == (m["samples"] == 1))
    require(type(m["value"]) is str and m["value"].isascii())
    require(re.fullmatch(r"[0-9]{1,24}(?:\.[0-9]{1,32})?(?:E[+-]?[0-9]{1,3})?", m["value"]))


def check_fields(row):
    require(type(row) is dict and set(row) == FIELDS)
    for key in ("id", "number", "comment"):
        positive(row[key])
    for key, values in ENUMS.items():
        require(type(row[key]) is str and row[key] in values)
    for key in ("updated_at", "observed_at"):
        require(type(row[key]) is str and row[key].isascii())
        memory.utc(row[key])
    require(row["updated_at"] <= row["observed_at"])
    if row["engine_sha"] is not None:
        object_id(row["engine_sha"])


def validated():
    require(len(REVIEWED) <= 10000)
    records = {}
    identities = set()
    for row in REVIEWED:
        check_fields(row)
        require(row["id"] not in records)
        ref = row["alternative_to"]
        if ref is not None:
            positive(ref)
            require(ref in records and records[ref]["subsystem"] == row["subsystem"])
        if row["benchmark"] is not None:
            require(row["test"] == "performance" and row["outcome"] == "passed")
            check_measurement(row["benchmark"])
        key = tuple(row[k] for k in ("comment", "observed_at", "variant", "test", "engine_sha"))
        require(key not in identities)
        identities.add(key)
        path = "issues" if row["kind"] == "issue" else "pull"
        link = f"{ORIGIN}{path}/{row['number']}#issuecomment-{row['comment']}"
        records[row["id"]] = dict(row, source_url=link, limitation=UNKNOWN)
        if row["benchmark"] is not None:
            records[row["id"]]["benchmark"] = row["benchmark"].copy()
    return records


def digest():
    return hashlib.sha256(memory.encode(list(validated().values()))).hexdigest()


def related(number=None, sha=None, subsystem=None):
    if number is not None:
        positive(number)
    if sha is not None:
        object_id(sha)
    if subsystem is not None:
        require(subsystem in SUBSYSTEMS)
    filters = {"number": number, "engine_sha": sha, "subsystem": subsystem}
    return (row for row in validated().values()
            if all(v is None or row[k] == v for k, v in filters.items()))


def eligible(row):
    return (row["quality"] in {"verified", "replicated"} and row["engine_sha"] is not None
            and row["benchmark"] is not None)


def compatible(a, b):
    # Different observations of one source, even after editing, are not independent.
    return (eligible(a) and eligible(b) and a["subsystem"] == b["subsystem"]
            and a["comment"] != b["comment"] and a["engine_sha"] != b["engine_sha"]
            and all(a["benchmark"][k] == b["benchmark"][k] for k in CONTEXT))


def check_index(snap):
    a, b = (snap.sources[k] for k in ("reports", "benchmarks"))
    require(memory.SHA.fullmatch(a["snapshot"]) and a["snapshot"] == b["snapshot"])
    require(memory.utc(a["observed_at"]) == b["observed_at"])
    readiness.summarize((r for _, r in snap.rows("reports")),
                        (r for _, r in snap.rows("benchmarks")))


def observations(snap):
    check_index(snap)
    source = snap.sources["benchmarks"]
    for line, row in snap.rows("benchmarks"):
        yield dict(table="benchmarks", line=line, record=row, quality="index_only",
                   source_url=f"{ARCHIVE}{source['snapshot']}/benchmarks.tsv#L{line}",
                   observed_at=source["observed_at"], public_gaps=readiness.gaps(row),
                   engine_sha=None, outcome="unknown", decision="unknown",
                   limitation="publisher_not_tested_revision_no_comparison")


def filter_pair(field):
    if field is None:
        return None, None
    key, value = field.split("=", 1)
    if key == "players":
        require(value.isascii() and value.isdecimal() and len(value) <= 12)
        require(str(int(value)) == value)
    elif key in ("operation", "metric", "unit"):
        require(value in memory.WORDS[key])
    else:
        require(key in ("decision", "outcome") and value in ENUMS[key])
    return key, value


def topics(number, subsystem):
    # Discovery hints only. These are not new observations or proof of a link.
    by_number = {2476: ("masters", "decisions", "portable", "five"), 2466: ("masters",),
                 2188: ("masters",), 2492: ("workers",), 2489: ("storage",), 2493: ("five",),
                 2412: ("five",), 2480: ("replay",), 2488: ("replay",)}
    by_scope = {"storage": ("storage",), "scheduling": ("workers",), "replay": ("replay",),
                "performance": ("five", "workers", "storage"), "fax": ("five", "decisions"),
                "portable": ("portable",)}
    return by_scope.get(subsystem, by_number.get(number, ()))


def query(*, number=None, sha=None, subsystem=None, comparable=None, field=None, limit=5,
          budget=4096, cursor=None, snapshot=None, age_at=None):
    key, value = filter_pair(field)
    selected = related(number, sha, subsystem)
    evidence = dict(task_topics=topics(number, subsystem), ledger_sha256=digest(), network_requests=0,
                    originals="not_assessed", comparison="context_match_only")
    extra = ()
    if comparable is not None:
        positive(comparable)
        anchor = validated().get(comparable)
        require(anchor is not None)
        evidence["anchor_eligible"] = eligible(anchor)
        selected = (r for r in selected if compatible(anchor, r))
    elif number is None and sha is None and subsystem is None and key not in ENUMS:
        snap = snapshot or memory.Snapshot(("reports", "benchmarks"))
        evidence.update({k: snap.sources[k] for k in ("reports", "benchmarks")})
        extra = observations(snap)

    def items():
        for record in selected:
            fields = record if key in ENUMS else (record["benchmark"] or {})
            if key is None or str(fields.get(key)) == value:
                yield dict(table="reviewed", record=record)
        for item in extra:
            if key is None or item["record"][key] == value:
                yield item

    filters = [number, sha, subsystem, comparable, field]
    return memory.page("experiments", evidence, filters, lambda n: islice(items(), n, None),
                       limit, budget, cursor, age_at)
