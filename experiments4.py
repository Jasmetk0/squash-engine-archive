"""Derived private locators. No checkout, report execution, prose or configuration payloads."""
from collections import Counter
import hashlib
from functools import lru_cache
import json
from pathlib import Path
import re
import sqlite3

import benchmark_index as bench

SCHEMA = """
CREATE TABLE IF NOT EXISTS experiment_sources(
    blob TEXT, publisher TEXT, at_unix INTEGER, path BLOB, category TEXT,
    PRIMARY KEY(blob,publisher,path,category));
CREATE INDEX IF NOT EXISTS experiment_revision ON experiment_sources(publisher);
CREATE TABLE IF NOT EXISTS experiment_metrics(
    blob TEXT, line INTEGER, ordinal INTEGER, op TEXT, metric TEXT,
    value TEXT, unit TEXT, players INTEGER, week INTEGER, platform TEXT,
    declared_revision TEXT, configuration TEXT, comparison_group TEXT,
    PRIMARY KEY(blob,line,ordinal));
CREATE INDEX IF NOT EXISTS experiment_groups ON experiment_metrics(comparison_group);
CREATE TABLE IF NOT EXISTS experiment_markers(
    blob TEXT, line INTEGER, marker TEXT, PRIMARY KEY(blob,line,marker));
CREATE INDEX IF NOT EXISTS experiment_tag ON experiment_markers(marker);
"""

# A mention is evidence of terminology only, never automatic approval or a measured speedup.
MARKERS = {
    "generation_i": r"\bgen(?:eration)?[ _-]+(?:i|1)\b",
    "generation_ii": r"\bgen(?:eration)?[ _-]+(?:ii|2)\b",
    "generation_iii": r"\bgen(?:eration)?[ _-]+(?:iii|3)\b",
    "optimization": r"\b(?:optimi[sz](?:ation|ed|ing)|optimalizace)\b",
    "regression": r"\b(?:regression|regrese)\b",
    "experiment": r"\b(?:experiment|experimental|prototype|prototyp)\b",
    "feature": r"\b(?:feature|functionality|funkcionalita)\b",
}
TOPICS = [(label, re.compile(pattern, re.I)) for label, pattern in MARKERS.items()]
DECISION = re.compile(r"\b(?:DECIDED|OPEN|DEFERRED|TARGET|LATER|PROVISIONAL)\b")
def _line(value):
    return tuple(sorted(set(DECISION.findall(value)))) + tuple(
        label for label, pattern in TOPICS if pattern.search(value))


def markers(text, lookup=_line):
    for line, value in enumerate(text.split("\n"), 1):
        for tag in (lookup(value) if len(value) <= 512 else _line(value)):
            yield line, tag


def _digest(obj):
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def context(measurement, row):
    """Exact local fields only. An explicit revision is still a report's assertion."""
    platform = row.get("platform") or row.get("os")
    if not isinstance(platform, str) or platform.lower() not in ("linux", "windows", "darwin", "macos"):
        platform = None
    else:
        platform = platform.lower()
    refs = {row[k] for k in ("tested_commit_sha", "measured_sha", "measured_revision")
            if isinstance(row.get(k), str) and re.fullmatch("[a-f0-9]{40}", row[k])}
    revision = next(iter(refs)) if len(refs) == 1 else None
    config = row.get("configuration", row.get("config"))
    fingerprint = None
    if isinstance(config, dict) and config:
        try:
            fingerprint = _digest(config)
        except (TypeError, RecursionError):
            # Decimal numbers are deliberately not coerced to imprecise binary floats.
            pass
    op, metric, _, unit, players, week = measurement
    group = None
    # Candidate pair only. Do not equate two runs just because labels agree.
    if fingerprint and platform and revision and players and week and op != "unspecified":
        group = _digest((op, metric, unit, players, week, platform, fingerprint))
    return platform, revision, fingerprint, group


def _records(db, report, path, oid, stats):
    for line, ordinal, pair in bench.measures(report, path, stats, details=True):
        if stats["measurements"] >= bench.MAX_ROWS:
            stats["skipped_rows"] += 1
            continue
        measurement, source = pair
        extra = context(measurement, source)
        db.execute("INSERT INTO experiment_metrics VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (oid, line, ordinal, *measurement, *extra))
        stats["measurements"] += 1
        stats["with_platform"] += int(bool(extra[0]))
        stats["with_declared_revision"] += int(bool(extra[1]))
        stats["with_configuration"] += int(bool(extra[2]))
        stats["with_group"] += int(bool(extra[3]))
        stats["with_operation"] += int(measurement[0] != "unspecified")
        stats["with_players"] += int(measurement[4] > 0)
        stats["with_week"] += int(measurement[5] > 0)


def build(repo, db):
    """Replace only the three derived tables, atomically, on a dedicated private DB."""
    bench.require(bench.git(repo, "rev-parse", "--is-bare-repository") == b"true\n")
    db.execute("PRAGMA temp_store=MEMORY")
    db.executescript(SCHEMA)
    stats = Counter()
    docs = set()
    lookup = lru_cache(maxsize=16384)(_line)

    def locate(oid, at, commit, path):
        groups = set(bench.categories(path.lower()))
        if "docs" in groups and path.lower().endswith((b".md", b".rst")):
            docs.add(oid)
            kind = "architecture" if "architecture" in groups else "documentation"
            db.execute("INSERT OR IGNORE INTO experiment_sources VALUES(?,?,?,?,?)",
                       (oid.decode(), commit, at, path, kind))
        if "benchmark" in groups:
            db.execute("INSERT OR IGNORE INTO experiment_sources VALUES(?,?,?,?,?)",
                       (oid.decode(), commit, at, path, "benchmark"))

    with db:
        db.execute("DELETE FROM experiment_metrics")
        db.execute("DELETE FROM experiment_markers")
        db.execute("DELETE FROM experiment_sources")
        candidates = bench.history(repo, stats, locate)
        stats["report_candidates"] = len(candidates)
        stats["doc_candidates"] = len(docs)
        # Keep the report budget independent of additional documentation.
        for family in (candidates, docs.difference(candidates)):
            for key, raw in bench.blobs(repo, family, stats, documents=family is not candidates):
                oid = key.decode()
                try:
                    text = raw.decode("utf-8-sig")
                except UnicodeDecodeError:
                    stats["unreadable"] += 1
                    continue
                if "\x00" in text:
                    stats["unreadable"] += 1
                    continue
                stats["examined_bytes"] += len(raw)
                if key in candidates:
                    stats["examined_reports"] += 1
                    before = stats["measurements"]
                    _records(db, text, candidates[key][2], oid, stats)
                    stats["reports_with_metrics"] += int(stats["measurements"] > before)
                if key in docs:
                    stats["examined_docs"] += 1
                    for line, tag in markers(text, lookup):
                        db.execute("INSERT INTO experiment_markers VALUES(?,?,?)", (oid, line, tag))
                        stats["markers"] += 1
                        stats["marker_" + tag.lower()] += 1
    return dict(stats)


def measure(repo: Path):
    """Safe release surface, count values only. Keep the actual index private."""
    db = sqlite3.connect(":memory:")
    try:
        counts = build(repo, db)
        bench.require(all(type(v) is int and v >= 0 for v in counts.values()))
        return counts
    finally:
        db.close()
