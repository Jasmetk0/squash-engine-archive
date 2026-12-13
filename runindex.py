"""Bounded public projection of Actions runs. No URLs, names or titles.

A TSV holds the latest observed version per ID. Commit successive TSVs to retain
older versions. The first line holds the next historical page and the previous
total. An exhausted cursor starts a reconciliation pass at the oldest page.
Unseen IDs are never removed. Neither total nor cursor proves completeness.
"""
import json
import os
from pathlib import Path
import re
import sys

from census import BASE, REPO, Client, Gap, check, number, timestamp, utc

HEADER = "id\tworkflow_id\trun_attempt\tcreated_at\tupdated_at\tstatus\tconclusion\thead_sha"
STATUS = {"completed", "action_required", "in_progress", "pending", "queued",
          "requested", "waiting", "unknown"}
CONCLUSION = {"success", "failure", "neutral", "cancelled", "skipped", "timed_out",
              "action_required", "stale", "startup_failure", "unknown", ""}


def _decimal(value):
    check(re.fullmatch(r"0|[1-9][0-9]{0,18}", value))
    return number(int(value))


def _validate(row):
    check(len(row) == 8 and all(type(v) is str for v in row))
    check(all(_decimal(v) > 0 for v in row[:3]))
    check(utc(timestamp(row[3])) == row[3] and utc(timestamp(row[4])) == row[4])
    check(row[5] in STATUS and row[6] in CONCLUSION)
    check(re.fullmatch(r"[a-f0-9]{40}", row[7]))
    return row


def _project(record):
    # The scoped list endpoint can omit nested repository objects.
    if "repository" in record:
        repo = record["repository"]
        check(number(repo["id"]) == 1195215286 and repo["private"] is False
              and repo["full_name"] == REPO, 5)
    if "repository_id" in record:
        check(number(record["repository_id"]) == 1195215286,5)
    status = record["status"]
    conclusion = record["conclusion"] if record["conclusion"] is not None else ""
    return _validate((
        str(number(record["id"])), str(number(record["workflow_id"])),
        str(number(record["run_attempt"])), record["created_at"], record["updated_at"],
        status if status in STATUS else "unknown",
        conclusion if conclusion in CONCLUSION else "unknown", record["head_sha"]))


def _load(previous):
    if previous is None:
        return {}, 0, 0
    check(not previous.is_symlink() and previous.is_file())
    rows = {}
    with previous.open(encoding="ascii", newline="") as stream:
        marker = stream.readline().rstrip("\n").split("\t")
        check(len(marker) == 3 and marker[0] == "#runs-v1")
        cursor, total = map(_decimal, marker[1:])
        check(cursor <= (total + 99) // 100 and stream.readline() == HEADER + "\n")
        for line in stream:
            check(line.endswith("\n"))
            row = _validate(tuple(line[:-1].split("\t")))
            check(row[0] not in rows)
            rows[row[0]] = row
    return rows, cursor, total


def collect(client, previous: Path | None, output: Path, pages: int = 28) -> dict:
    """Publish to a new path only. First-page or validation errors fail closed."""
    check(number(pages) >= 2)
    start, size = client.requests, client.response_bytes
    rows, cursor, prior_total = _load(previous)
    prior = len(rows)
    info, _ = client.get(BASE)
    check(info["id"] == 1195215286 and info["full_name"] == REPO
          and info["private"] is False and info["visibility"] == "public", 5)
    seen = {}
    total = last = fresh = code = drift = read = 0
    page = 1
    while page and read < pages:
        try:
            obj, _ = client.get(BASE + "/actions/runs", per_page=100, page=page)
        except Gap as error:
            if read == 0 or not (error.code in (1, 3, 429) or 500 <= error.code < 600):
                raise
            code = error.code
            break
        count = number(obj["total_count"])
        if not read:
            total = count
            last = (total + 99) // 100
            fresh = min(last, max(1, min(3, pages // 6)))
            # Insertions/deletions can move the page boundary. Overlap one
            # page if the count changed, but keep progress for tiny budgets.
            overlap = int(total != prior_total and pages - fresh >= 3)
            added = (max(0, total - prior_total) + 99) // 100
            cursor = min(last, cursor + max(added, overlap)) if cursor else last
            if cursor <= fresh:
                cursor = 0
        data = obj["workflow_runs"]
        check(isinstance(data, list) and len(data) <= 100)
        expected = min(100, max(0, count - 100 * (page - 1)))
        drift |= int(count != total or len(data) != expected)
        for record in data:
            row = _project(record)
            key = row[0]
            drift |= int(key in seen)
            if key not in seen or _version(row) >= _version(seen[key]):
                seen[key] = row
        read += 1
        if page < fresh:
            page += 1
        else:
            if page > fresh:
                cursor = page - 1 if page > fresh + 1 else 0
            page = cursor

    changed = stale = 0
    for key, row in seen.items():
        old = rows.get(key)
        if old is not None and _version(row) < _version(old):
            stale += 1
            continue
        changed += int(old is not None and row != old)
        rows[key] = row

    with output.open("x", encoding="ascii", newline="\n") as stream:
        stream.write(f"#runs-v1\t{cursor}\t{total}\n{HEADER}\n")
        for key in sorted(rows, key=int):
            stream.write("\t".join(rows[key]) + "\n")

    # Deleted runs may still be in the union, hiding gaps. Report only
    # a lower bound and the count unobserved during this invocation.
    return dict(total=total, row_count=len(rows), previously_seen=prior,
                observed=len(seen), new=len(rows) - prior, changed=changed,
                failures=int(code != 0), error_code=code, drift=drift, stale=stale,
                unknown_min=max(0, total - len(rows)), unobserved=max(0, total - len(seen)),
                unknown_enums=sum("unknown" in row[5:7] for row in rows.values()),
                pages=read, next_page=cursor, requests=client.requests - start,
                response_bytes=client.response_bytes - size)


def _version(row):
    return int(row[2]), row[4]


if __name__ == "__main__":
    # Standalone form: python runindex.py NEW.tsv [PREVIOUS.tsv]
    if len(sys.argv) not in (2, 3):
        raise SystemExit(2)
    try:
        stats = collect(Client(os.environ.get("GITHUB_TOKEN")),
                        Path(sys.argv[2]) if len(sys.argv) == 3 else None, Path(sys.argv[1]))
    except (Gap, ValueError, KeyError, TypeError, OSError):
        raise SystemExit(1) from None
    print(json.dumps(stats, sort_keys=True))
