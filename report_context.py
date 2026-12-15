"""Offline census of explicit context in original structured benchmark reports.

Only local record fields and named child containers are considered. No
ancestor/sibling inheritance, raw data output, speedups or source mutations.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import benchmark_index as bench
import report_sha_audit as objects
from ledger import require


SCENARIO = ("scenario", "context", "parameters", "configuration", "config")
ENVIRONMENT = ("environment", "machine", "metadata", "context")
FIELDS = {
    "players": (("players", "player_count", "n_players", "num_players"), SCENARIO),
    "week": (("week", "week_number", "week_no"), SCENARIO),
    "platform": (("platform", "os"), ENVIRONMENT),
    "declared_revision": (("tested_commit_sha", "measured_sha", "measured_revision",
                           "tested_sha", "tested_commit"), SCENARIO),
    "seed": (("seed", "random_seed"), SCENARIO),
    "sample_count": (("sample_count", "repetitions"), SCENARIO),
    "warmup_state": (("warmup_state",), SCENARIO),
}
STATES = ("direct", "nested_candidate", "conflict", "invalid", "absent")
MAX_REPORTS = 10000


def integer(value, low, high):
    return value if type(value) is int and low <= value <= high else None


def normalize(name, value):
    if name == "players":
        return integer(value, 1, 1000000)
    if name == "week":
        return integer(value, 1, 10000)
    if name == "seed":
        return integer(value, 0, 2**64-1)
    if name == "sample_count":
        return integer(value, 1, 1000000)
    if name == "declared_revision":
        return value if objects.oid(value) else None
    if not isinstance(value, str):
        return None
    value = value.lower()
    if name == "platform":
        return value if value in ("linux", "windows", "darwin", "macos") else None
    require(name == "warmup_state")
    return value if value in ("cold", "warm") else None


def field(record, name):
    """Return a state and value internally; invalid aliases cannot hide conflicts."""
    names, containers = FIELDS[name]
    declarations = [(True, normalize(name, record[key]))
                    for key in names if key in record]
    for container in containers:
        child = record.get(container)
        if isinstance(child, dict):
            declarations.extend((False, normalize(name, child[key]))
                                for key in names if key in child)
    values = {v for _, v in declarations if v is not None}
    if len(values) > 1:
        return "conflict", None
    if not declarations:
        return "absent", None
    if any(v is None for _, v in declarations):
        return "invalid", None
    return ("direct" if any(direct for direct, _ in declarations)
            else "nested_candidate"), next(iter(values))


def configuration(record):
    # Presence only: a dictionary is not proof of complete matched configuration.
    values = [record[k] for k in ("configuration", "config") if k in record]
    if not values:
        return "absent"
    if any(not isinstance(v, dict) or not v for v in values):
        return "invalid"
    if any(v != values[0] for v in values[1:]):
        return "conflict"
    return "direct"


def evidence(measurement, record):
    require(isinstance(record, dict))
    states = {name: field(record, name)[0] for name in FIELDS}
    states["configuration"] = configuration(record)
    states["operation"] = "direct" if measurement[0] != "unspecified" else "absent"
    return states


class Census:
    def __init__(self):
        self.total = 0
        self.fields = {key: Counter() for key in (*FIELDS, "configuration", "operation")}
        self.parser = Counter()
        self.recovered = Counter()
        self.scenarios = 0
        self.direct_scenarios = 0

    def add(self, measurement, record):
        require(self.total < bench.MAX_ROWS)
        states = evidence(measurement, record)
        self.total += 1
        for key, state in states.items():
            self.fields[key][state] += 1
        for name, value in (("players", measurement[4]), ("week", measurement[5])):
            self.parser[name] += int(value > 0)
            if value == 0 and states[name] in ("direct", "nested_candidate"):
                self.recovered[name+"_"+states[name]] += 1
        relevant = [states[k] for k in ("operation", "players", "week")]
        self.scenarios += int(all(x in ("direct", "nested_candidate") for x in relevant))
        self.direct_scenarios += int(all(x == "direct" for x in relevant))

    def result(self):
        require(all(sum(c.values()) == self.total for c in self.fields.values()))
        return dict(measurements=self.total,
                    field_states={name: {s: c[s] for s in STATES}
                                  for name, c in self.fields.items()},
                    original_parser_fields=dict(self.parser),
                    additional_explicit_candidates=dict(self.recovered),
                    scenario_candidates=self.scenarios,
                    direct_scenario_candidates=self.direct_scenarios,
                    automatically_comparable_measurements=0)


def audit(source):
    """Inspect original, verified blobs in a trusted bare local store."""
    repo = objects.git_dir(source)
    require(bench.git(repo, "rev-parse", "--is-bare-repository", cap=32) == b"true\n")
    stats = Counter()
    candidates = bench.history(repo, stats)
    require(len(candidates) <= MAX_REPORTS)
    structured = {oid: item for oid, item in candidates.items()
                  if item[2].endswith((b".json", b".jsonl"))}
    census = Census()
    per_format = {name: Counter() for name in ("json", "jsonl")}
    for _, _, path in structured.values():
        per_format[path.rsplit(b".", 1)[-1].decode("ascii")]["candidates"] += 1
    for oid, raw in bench.blobs(repo, structured, stats):
        path = structured[oid][2]
        fmt = path.rsplit(b".", 1)[-1].decode("ascii")
        counts = per_format[fmt]
        counts["read_blobs"] += 1
        counts["read_bytes"] += len(raw)
        try:
            content = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            counts["unreadable_blobs"] += 1
            continue
        if "\x00" in content:
            counts["unreadable_blobs"] += 1
            continue
        prior = census.total
        for _, _, (measurement, record) in bench.measures(content, path, stats, details=True):
            if census.total >= bench.MAX_ROWS:
                stats["skipped_rows"] += 1
                continue
            census.add(measurement, record)
        counts["measurements"] += census.total-prior
        counts["reports_with_measurements"] += int(census.total > prior)
    result = census.result()
    result.update(history_commits=stats["history_commits"],
                  report_candidates=len(candidates), structured_candidates=len(structured),
                  markdown_not_examined=len(candidates)-len(structured),
                  formats={k: dict(v) for k,v in per_format.items()},
                  skipped_oversize=stats["skipped_oversize"],
                  skipped_budget=stats["skipped_budget"],
                  skipped_rows=stats["skipped_rows"],
                  invalid_records=stats["invalid_records"],
                  logical_report_bytes=sum(v["read_bytes"] for v in per_format.values()),
                  network_requests=0, source_completeness="not_assessed",
                  durable_originals="not_assessed")
    require(sum(v["measurements"] for v in per_format.values()) == census.total)
    require(sum(v["read_blobs"] for v in per_format.values()) +
            result["skipped_oversize"] + result["skipped_budget"] == len(structured))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.source), sort_keys=True))
    except Exception:
        sys.exit("Context census unavailable. Check trusted bare source and bounds.")


if __name__ == "__main__":
    main()
