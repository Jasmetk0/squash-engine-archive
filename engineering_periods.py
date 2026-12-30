"""UTC activity and report evidence from one public statistics revision."""
from collections import Counter
from datetime import date, timedelta

from ledger import require
import project_memory as memory


# Public report labels, never guesses based on paths, PR text or nearby dates.
METRIC_SCOPES = {
    "replay": {"replay"},
    "restore": {"restore"},
    "ranking": {"ranking", "ranking_wall"},
    "storage": {"sqlite", "final_sqlite", "db", "peak_db_wal", "wal", "final_wal",
                "saved_payload", "largest_payload", "payload_column", "store"},
}
COUNTERS = ("commits", "merges", "buuk_commits", "buuk_merges", "prs_created",
            "prs_merged", "issues_created", "code_additions", "code_deletions")
BASE = "https://github.com/Jasmetk0/squash-engine-archive/blob/"


def _period(stamp, group):
    if group == "month":
        return stamp[:7]
    if group == "week":
        year, week, _ = date.fromisoformat(stamp).isocalendar()
        return f"{year:04d}-W{week:02d}"
    return "interval"


def _days(snap):
    result = {}
    previous = None
    for line, row in snap.rows("daily"):
        memory.validate("daily", row)
        stamp = row["date"]
        current = date.fromisoformat(stamp)
        require(previous is None or (current - previous).days == 1)
        previous = current
        counts = {key: int(row[key]) for key in COUNTERS}
        for key in ("commits", "merges"):
            require(counts["buuk_" + key] <= counts[key])
        require(counts["buuk_merges"] <= counts["buuk_commits"])
        require(counts["buuk_commits"] - counts["buuk_merges"]
                <= counts["commits"] - counts["merges"])
        result[stamp] = (line, counts)
    require(result)
    return result


def _matches(scope, row):
    if scope in METRIC_SCOPES:
        return row["metric"] in METRIC_SCOPES[scope]
    return scope is None or row["operation"] == scope


def _reports(snap, scope, selected):
    seen = set()
    for line, row in snap.rows("benchmarks"):
        memory.validate("benchmarks", row)
        identity = (row["blob_sha"], int(row["line"]), int(row["ordinal"]))
        require(identity not in seen and min(identity[1:]) > 0)
        seen.add(identity)
        stamp = (date(1970, 1, 1) + timedelta(days=int(row["committer_unix"]) // 86400))
        key = selected.get(stamp.isoformat())
        if key and _matches(scope, row):
            yield key, line, row


def _groups(days, group, first, last):
    selected, groups = {}, {}
    for stamp, (line, counts) in days.items():
        if first <= stamp <= last:
            key = selected[stamp] = _period(stamp, group)
            if key not in groups:
                groups[key] = dict(start=stamp, first_line=line, totals=Counter(),
                                   blobs=set(), measurements=0, example=None)
            data = groups[key]
            data.update(end=stamp, last_line=line)
            data["totals"].update(counts)
    return selected, groups


def _result(key, data, subsystem, revision):
    link = BASE + revision + "/daily.tsv"
    totals = data["totals"]
    return dict(period=key, start=data["start"], end=data["end"],
                daily_url=f"{link}#L{data['first_line']}-L{data['last_line']}",
                project=dict(non_merge_commits=totals["commits"] - totals["merges"],
                             git_merges=totals["merges"], prs_created=totals["prs_created"],
                             formal_pr_merges=totals["prs_merged"],
                             issues_created=totals["issues_created"],
                             code_added=totals["code_additions"], code_removed=totals["code_deletions"],
                             reachable_from_buuk_at_capture=totals["buuk_commits"],
                             reachable_git_merges=totals["buuk_merges"]),
                report_evidence=dict(scope=subsystem or "all", measurements=data["measurements"],
                                     distinct_blobs=len(data["blobs"]), example=data["example"],
                                     clock="report_commit_not_run"),
                verified_benefit="not_assessed", importance="not_rated")


def query(*, since=None, until=None, group="month", subsystem=None,
          limit=5, budget=4096, cursor=None, snapshot=None):
    """Report only the observed intersection. All project counters remain global."""
    require(group in ("month", "week", "interval"))
    scopes = set(METRIC_SCOPES) | (memory.WORDS["operation"] - {"unspecified"})
    require(subsystem is None or subsystem in scopes)
    names = ("daily", "benchmarks")
    snap = snapshot or memory.Snapshot(names)
    sources = {name: snap.sources[name] for name in names}
    revision = sources["daily"]["snapshot"]
    require(memory.SHA.fullmatch(revision) and revision == sources["benchmarks"]["snapshot"])
    observed = memory.utc(sources["daily"]["observed_at"])
    require(observed == sources["benchmarks"]["observed_at"])
    days = _days(snap)
    start, end = next(iter(days)), next(reversed(days))
    first = start if since is None else memory.day(since)
    last = end if until is None else memory.day(until)
    if since is not None and until is not None:
        require(first <= last)
    sources["coverage"] = dict(first_day=start, last_day=end, last_day_may_be_partial=True,
                               requested_since=since, requested_until=until,
                               clipped=first < start or last > end or first > last)
    selected, groups = _groups(days, group, first, last)
    for key, line, row in _reports(snap, subsystem, selected):
        data = groups[key]
        data["measurements"] += 1
        data["blobs"].add(row["blob_sha"])
        if data["example"] is None:
            data["example"] = dict(report_commit=row["commit_sha"], blob=row["blob_sha"],
                                   url=BASE + revision + f"/benchmarks.tsv#L{line}")

    def rows(offset):
        for key in list(groups)[offset:]:
            yield _result(key, groups[key], subsystem, revision)

    return memory.page("periods", sources, [since, until, group, subsystem],
                       rows, limit, budget, cursor)
