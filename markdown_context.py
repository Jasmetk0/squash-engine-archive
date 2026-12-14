"""Offline audit of explicit Markdown measurement cells; no raw output or inferred speedups."""
import argparse
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
import re
import sys

import benchmark_index as bench
import report_sha_audit as objects
from ledger import require


UNITS = {"s":"s", "ms":"ms", "kib":"KiB", "mib":"MiB", "gib":"GiB", "bytes":"bytes"}
TIME = {"s", "ms"}
SIZE = {"KiB", "MiB", "GiB", "bytes"}
METRIC = r"(?:wall|cpu|duration|elapsed|peak rss|rss)"
ARM = r"[abgh]"
UNIT = r"(?:s|ms|kib|mib|gib|bytes)"
HEADER = re.compile(rf"(?:(?P<prefix>{ARM}) )?(?P<metric>{METRIC})(?: (?P<suffix>{ARM}))? (?:\((?P<paren>{UNIT})\)|(?P<bare>{UNIT}))")
PLAIN = re.compile(r"[0-9]{1,14}(?:\.[0-9]{1,16})?")
COMMA = re.compile(r"[0-9]{1,14},(?:[0-9]{1,2}|[0-9]{4,16})")
GROUPED = re.compile(r"[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+(?:[.,][0-9]{1,16})?")
SEPARATOR = re.compile(r":?-{3,}:?")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
MAX_ROWS = bench.MAX_ROWS


def unwrap(value):
    value = value.strip()
    for marker in ("`", "**"):
        if len(value) > 2*len(marker) and value.startswith(marker) and value.endswith(marker):
            value = value[len(marker):-len(marker)].strip()
            break
    return value


def scalar(value):
    """No ranges, estimates, ratios, signs, mixed separators or ambiguous comma-3."""
    value = unwrap(value)
    if PLAIN.fullmatch(value):
        mode = "plain"
    elif COMMA.fullmatch(value):
        mode = "decimal_comma"
    elif GROUPED.fullmatch(value):
        mode = "grouped"
    else:
        return None
    clean = value.replace(" ", "").replace("\u00a0", "").replace("\u202f", "").replace(",", ".")
    result = Decimal(clean)
    return (result, mode) if result <= 2**50 else None


def metric_header(header):
    header = unwrap(header).lower()
    match = HEADER.fullmatch(header)
    if not match:
        return None
    left, right = match["prefix"], match["suffix"]
    if left and right:
        return None
    unit = UNITS[match["paren"] or match["bare"]]
    name = match["metric"].replace(" ", "_")
    if (name in ("wall", "cpu", "duration", "elapsed") and unit not in TIME or
            name in ("rss", "peak_rss") and unit not in SIZE):
        return None
    arm = left or right
    return ((arm+"_" if arm else "")+name, unit)


def cells(line):
    line = line.strip()
    if not (line.startswith("|") and line.endswith("|")) or len(line) > 2048 or "\\|" in line:
        return None
    return [unwrap(x) for x in line[1:-1].split("|")]


def tables(text):
    """Only explicit header+separator tables, outside fenced blocks."""
    columns = pending = fence = None
    for line_no, line in enumerate(text.split("\n"), 1):
        marker = FENCE.match(line)
        if marker:
            token = marker[1]
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence) and not line.strip()[len(token):].strip():
                fence = None
            columns = pending = None
            continue
        if fence is not None or line.startswith(("    ", "\t")):
            columns = pending = None
            continue
        row = cells(line)
        if row is None:
            columns = pending = None
            continue
        if all(SEPARATOR.fullmatch(x) for x in row):
            columns = pending if pending and len(row) == len(pending) else None
            pending = None
            continue
        if columns is not None and len(row) == len(columns):
            yield line_no, columns, row
        else:
            columns = None
        pending = [x.lower() for x in row]


def explicit_integer(columns, row, labels, maximum, week=False):
    selected = [value for key, value in zip(columns,row) if key in labels]
    if not selected:
        return 0
    valid = []
    for value in selected:
        if week and re.fullmatch(r"[wW][0-9]{1,4}",value):
            value = value[1:]
        if not re.fullmatch(r"[0-9]{1,7}",value) or not 1 <= int(value) <= maximum:
            return 0
        valid.append(int(value))
    return valid[0] if len(set(valid))==1 else 0


def context(columns,row):
    op = [v.lower() for k,v in zip(columns,row) if k in ("operation","op","operace")]
    operation = op[0] if op and len(set(op))==1 and op[0] in bench.OPS | {"read"} else "unspecified"
    players = explicit_integer(columns,row,("players","player count","počet hráčů"),1000000)
    week = explicit_integer(columns,row,("week","week number","týden"),10000,week=True)
    return operation,players,week


def extract(text, stats):
    for line, columns, row in tables(text):
        stats["table_rows"] += 1
        op, players, week = context(columns,row)
        headers = [metric_header(h) for h in columns]
        counts = Counter(h for h in headers if h is not None)
        for column, (head,value) in enumerate(zip(headers,row),1):
            if head is None:
                continue
            if counts[head] != 1:
                stats["ambiguous_columns"] += 1
                continue
            parsed = scalar(value)
            if parsed is None:
                stats["rejected_values"] += 1
                continue
            metric,unit = head
            number,mode = parsed
            yield line,column,metric,unit,number,mode,op,players,week


def inspect(text, path):
    """Compare exact line+metric+unit+value multisets on the same document."""
    stats = Counter()
    legacy = Counter((line,m[1],m[3],Decimal(m[2]))
                     for line,_,m in bench.measures(text,path,Counter()))
    require(sum(legacy.values()) <= MAX_ROWS)
    stats["legacy_measurements"] = sum(legacy.values())
    for line,_,metric,unit,value,mode,op,players,week in extract(text,stats):
        require(stats["explicit_cells"] < MAX_ROWS)
        stats["explicit_cells"] += 1
        stats["number_"+mode] += 1
        stats["with_players"] += int(bool(players))
        stats["with_week"] += int(bool(week))
        stats["with_operation"] += int(op != "unspecified")
        stats["complete_public_scenario"] += int(bool(players and week and op != "unspecified"))
        key = line,metric,unit,value
        if legacy[key]:
            legacy[key] -= 1
            stats["matched_legacy"] += 1
        else:
            stats["additional_explicit_cells"] += 1
            stats["additional_"+mode] += 1
    stats["legacy_not_matched"] = sum(legacy.values())
    require(stats["explicit_cells"] == stats["matched_legacy"]+stats["additional_explicit_cells"])
    require(stats["legacy_measurements"] == stats["matched_legacy"]+stats["legacy_not_matched"])
    return stats


def audit(source):
    repo = objects.git_dir(source)
    require(bench.git(repo,"rev-parse","--is-bare-repository",cap=32)==b"true\n")
    stats = Counter()
    candidates = bench.history(repo,stats)
    require(len(candidates)<=10000)
    markdown = {oid:item for oid,item in candidates.items() if item[2].endswith(b".md")}
    totals = Counter()
    for oid,raw in bench.blobs(repo,markdown,stats):
        totals["read_blobs"] += 1
        totals["read_bytes"] += len(raw)
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            totals["unreadable_blobs"] += 1
            continue
        if "\x00" in text:
            totals["unreadable_blobs"] += 1
            continue
        report = inspect(text,markdown[oid][2])
        require(totals["explicit_cells"]+report["explicit_cells"]<=MAX_ROWS)
        require(totals["legacy_measurements"]+report["legacy_measurements"]<=MAX_ROWS)
        totals["reports_with_explicit_cells"] += int(report["explicit_cells"]>0)
        totals["reports_with_legacy_measurements"] += int(report["legacy_measurements"]>0)
        totals["reports_with_additional_cells"] += int(report["additional_explicit_cells"]>0)
        totals.update(report)
    require(totals["read_blobs"]+stats["skipped_oversize"]+stats["skipped_budget"]==len(markdown))
    return dict(totals, history_commits=stats["history_commits"], report_candidates=len(candidates),
                markdown_candidates=len(markdown), other_formats_not_examined=len(candidates)-len(markdown),
                skipped_oversize=stats["skipped_oversize"], skipped_budget=stats["skipped_budget"],
                network_requests=0, automatically_comparable_measurements=0,
                durable_originals="not_assessed", source_completeness="not_assessed")


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("--source",type=Path,required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.source),sort_keys=True))
    except Exception:
        sys.exit("Markdown audit unavailable. Check trusted bare source and bounds.")


if __name__=="__main__":
    main()
