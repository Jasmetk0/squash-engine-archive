"""Read-only public projection of issues and PRs. Python 3.11+.

Conversation comment counts come from /issues, excluding inline review
comments. An unmerged PR's merge_commit_sha may be a temporary test merge.
Only record actual merges. Timestamps are UTC. This is a reconciled crawl,
not a transactional GitHub snapshot or a substitute for private originals.
"""
from collections import Counter
from dataclasses import dataclass
import itertools
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.parse import parse_qs, urlsplit

import merges
from census import BASE, REPO, Client, Gap, check, count, number, timestamp

HEADER = "number\tkind\tstate\tdraft\tcreated_at\tclosed_at\tmerged_at\tmerge_sha\thead_sha\tcomments\n"
MISSING = "-"


def instant(value):
    return MISSING if value is None else timestamp(value).strftime("%Y-%m-%dT%H:%M:%SZ")


def digest(value):
    if value is None:
        return MISSING
    check(type(value) is str and re.fullmatch("[0-9a-f]{40}", value))
    return value


@dataclass(frozen=True)
class Row:
    num: int
    kind: str
    state: str
    draft: int
    created: str
    closed: str
    merged: str
    merge_sha: str
    head_sha: str
    comments: int

    def line(self):
        check(number(self.num) > 0 and number(self.draft) <= 1)
        number(self.comments)
        check(self.kind in ("issue", "pr") and self.state in ("open", "closed", "merged"))
        check((self.closed == MISSING) == (self.state == "open"))
        check((self.merged != MISSING) == (self.state == "merged"))
        check(self.state == "merged" or self.merge_sha == MISSING)
        if self.kind == "issue":
            check(not self.draft and self.head_sha == self.merged == MISSING)
        timestamp(self.created)
        for value in (self.closed, self.merged):
            if value != MISSING:
                timestamp(value)
                check(self.created <= value)
        for value in (self.merge_sha, self.head_sha):
            if value != MISSING:
                digest(value)
        fields = (self.num, self.kind, self.state, self.draft, self.created, self.closed,
                  self.merged, self.merge_sha, self.head_sha, self.comments)
        return "\t".join(map(str, fields)) + "\n"

    @classmethod
    def parse(cls, line):
        num, kind, state, draft, created, closed, merged, merge_sha, head_sha, comments = (
            line.removesuffix("\n").split("\t"))
        row = cls(int(num), kind, state, int(draft), created, closed, merged,
                  merge_sha, head_sha, int(comments))
        check(row.line() == line)
        return row


def verify_source(client):
    info, _ = client.get(BASE)
    check(number(info["id"]) == 1195215286 and info["full_name"] == REPO
          and info["private"] is False and info["visibility"] == "public", 5)


QUERY = {"state": "all", "sort": "created", "direction": "asc", "per_page": 100}


def continuation(path, links, page):
    """Treat Link as untrusted. Extract only a position and reconstruct the request."""
    targets = re.findall(r'<([^<>]+)>;\s*rel="next"', links)
    if not targets:
        check("next" not in links and 'rel="last"' not in links, 4)
        return None
    check(len(targets) == 1, 4)
    url = urlsplit(targets[0])
    check(url.scheme == "https" and url.netloc == "api.github.com" and not url.fragment)
    check(url.path in (BASE + path, "/repositories/1195215286" + path))
    query = parse_qs(url.query, keep_blank_values=True, strict_parsing=True, max_num_fields=8)
    for key, value in QUERY.items():
        check(query.pop(key, [str(value)]) == [str(value)])
    check(query and query.keys() <= {"after", "before", "page"})
    check(not ("after" in query and "before" in query))
    if "page" in query:
        check(query["page"] == [str(page + 1)])
    for key in ("after", "before"):
        if key in query:
            check(len(query[key]) == 1 and re.fullmatch(r"[a-zA-Z0-9._~+/:=-]{1,2048}", query[key][0]))
    return {k: v[0] for k, v in query.items()}


def pages(client, path):
    seen, cursors = set(), set()
    position = {}
    for page in itertools.count(1):
        batch, links = client.get(BASE + path, **QUERY, **position)
        check(isinstance(batch, list) and len(batch) <= 100, 4)
        position = continuation(path, links, page)
        check(position is None or len(batch) == 100, 4)
        for item in batch:
            key = number(item["number"])
            check(key > 0 and key not in seen, 4)
            seen.add(key)
            yield key, item
        if position is None:
            return
        cursor = tuple(sorted(position.items()))
        check(cursor not in cursors, 4)
        cursors.add(cursor)


def collect(client):
    verify_source(client)
    # /issues can be cursor-only, with no last page. Verify its prior newest
    # item was reached even if a final Link was lost. Deleted numbers may leave holes.
    latest, _ = client.get(BASE + "/issues", state="all", sort="created",
                           direction="desc", per_page=1)
    check(isinstance(latest, list) and len(latest) <= 1)
    expected_pulls = count(client, "/pulls", state="all")
    rows = {}
    pending = set()
    for key, issue in pages(client, "/issues"):
        pr = "pull_request" in issue
        check(issue["state"] in ("closed", "open"))
        if pr:
            check(isinstance(issue["pull_request"], dict))
            pending.add(key)
        rows[key] = Row(key, "pr" if pr else "issue", issue["state"], 0,
                        instant(issue["created_at"]), instant(issue["closed_at"]),
                        MISSING, MISSING, MISSING, number(issue["comments"]))
    check(not latest or number(latest[0]["number"]) in rows, 4)
    check(len(pending) >= expected_pulls, 4)
    highest = max(rows, default=0)
    for key, pull in pages(client, "/pulls"):
        if key > highest:
            # PR opened after our /issues pass. The next crawl will capture it.
            continue
        check(key in pending, 4)
        pending.remove(key)
        issue = rows[key]
        # GitHub assigns PRs a separate Issue object. Timestamps can differ.
        # Require identity overlap. Use lifecycle dates from the PR endpoint
        # and only the discussion count from Issues, never mix the dates.
        created, closed = instant(pull["created_at"]), instant(pull["closed_at"])
        check(pull["state"] in ("closed","open"))
        check((pull["state"] == "open") == (closed == MISSING))
        if (issue.state,issue.created,issue.closed)!=(pull["state"],created,closed):
            client.lifecycle_differences = getattr(client,"lifecycle_differences",0)+1
        check(type(pull["draft"]) is bool)
        merged = instant(pull["merged_at"])
        head = pull["head"]
        check(head.get("repo") is None or head["repo"]["private"] is False, 5)
        rows[key] = Row(key, "pr", "merged" if merged != MISSING else pull["state"],
                        int(pull["draft"]), created, closed, merged,
                        digest(pull.get("merge_commit_sha")) if merged != MISSING else MISSING,
                        digest(head["sha"]), issue.comments)
    check(not pending, 4)
    merges.complete(client,rows)
    verify_source(client)
    return [rows[key] for key in sorted(rows)]


def summarize(rows):
    months = {}
    totals = Counter(issues=0, pulls=0, merged=0, comments=0, open_pulls=0,
                     open_issues=0, drafts=0, number_holes=0)
    previous = 0

    def increment(date, field):
        months.setdefault(date[:7], {"issues": 0, "pulls": 0, "merged": 0})[field] += 1
        totals[field] += 1

    for row in rows:
        row.line()
        check(row.num > previous)
        totals["number_holes"] += row.num - previous - 1
        previous = row.num
        field = "pulls" if row.kind == "pr" else "issues"
        increment(row.created, field)
        if row.state == "merged":
            increment(row.merged, "merged")
            if row.merge_sha==MISSING:
                totals["missing_merge_sha"]+=1
        if row.state == "open":
            totals["open_" + field] += 1
        totals["drafts"] += row.draft
        totals["comments"] += row.comments
    return {"months": dict(sorted(months.items())), "totals": dict(totals)}


def aggregate(path):
    """Validate a saved TSV, count creation and merge months independently."""
    with Path(path).open("r", encoding="ascii", newline="") as stream:
        check(stream.readline() == HEADER)
        return summarize(Row.parse(line) for line in stream)


def export(client, path):
    """Atomic no-clobber publication only after a fully validated crawl."""
    path = Path(path)
    check(not os.path.lexists(path))
    rows = collect(client)
    result = summarize(rows)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="ascii",
                                     newline="", delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(HEADER)
            stream.writelines(row.line() for row in rows)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.link(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    return result


def main(args=None):
    args = sys.argv[1:] if args is None else args
    if len(args) != 2 or args[0] != "--output":
        print("usage: python timeline.py --output NEWFILE", file=sys.stderr)
        return 2
    client = None
    try:
        client = Client(os.environ.get("GITHUB_TOKEN"))
        client.deadline = time.monotonic() + 220
        result = export(client, args[1])
        summary = result["totals"]
        # Search is eventually consistent. Never use it to govern inclusion.
        try:
            if client.requests < client.limit and not client.stop:
                data, _ = client.get("/search/issues", q=f"repo:{REPO} is:issue", per_page=1)
                if data["incomplete_results"] is False:
                    summary["issues_indexed"] = number(data["total_count"])
        except (Gap, TypeError, KeyError, ValueError, OverflowError, RecursionError):
            pass
        print(json.dumps(dict(summary, requests=client.requests,
                              response_bytes=client.response_bytes), sort_keys=True))
    except Exception as error:
        # Never pass remote payloads, local paths or credential-bearing errors to CI.
        status = error.code if isinstance(error, Gap) else 2
        print(json.dumps({"gap": status, "requests": client.requests if client else 0,
                          "response_bytes": client.response_bytes if client else 0}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
