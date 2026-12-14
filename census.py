"""Public inventory only. All endpoints are fixed GETs, no bodies go to disk.

Counts describe a short observation window, not a transactional snapshot.
Error codes: HTTP status, 1 transport, 2 malformed/inconclusive, 3 budget,
4 changing page set, 5 repository identity/public visibility mismatch.
Keep the JSON with the two TSVs. When artifacts_complete=0, deadline rows
are observations only. Never infer absence or deletion from a partial scan.
"""
import argparse
import datetime as dt
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import parse_qs, urlencode, urlsplit

REPO = "Jasmetk0/squash-tour-beta"
BASE = "/repos/" + REPO
ADVERTISEMENT = "/" + REPO + ".git/info/refs?service=git-upload-pack"
MAX_RESPONSE = 8 * 1024 * 1024
UTC = dt.timezone.utc


class Gap(Exception):
    def __init__(self, code=2):
        self.code = code


def check(ok, code=2):
    if not ok:
        raise Gap(code)


def number(n):
    check(type(n) is int and 0 <= n < 2**63)
    return n


def timestamp(value):
    check(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value))
    return dt.datetime.fromisoformat(value)


def utc(t):
    return t.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


class Client:
    """Bounded sequential reads. Never follow redirects, Link URLs, or asset URLs."""

    def __init__(self, token=None):
        self.token = token
        self.limit = 160 if token else 48
        self.requests = self.response_bytes = 0
        self.deadline = time.monotonic() + 240
        self.stop = False

    def get(self, path, **params):
        git = path == ADVERTISEMENT
        check(git or path == BASE or path.startswith(BASE + "/") or path == "/search/issues")
        check(not self.stop and self.requests < self.limit and time.monotonic() < self.deadline, 3)
        headers = {"User-Agent": "squash-engine-archive-census/1"}
        if not git:
            headers.update({"Accept": "application/vnd.github+json",
                            "X-GitHub-Api-Version": "2026-03-10"})
            if self.token:
                headers["Authorization"] = "Bearer " + self.token
            if params:
                path += "?" + urlencode(params)
        self.requests += 1
        conn = http.client.HTTPSConnection("github.com" if git else "api.github.com", timeout=10)
        try:
            conn.request("GET", path, headers=headers)
            res = conn.getresponse()
            remaining = res.getheader("X-RateLimit-Remaining")
            if not git and remaining is not None:
                self.remaining=int(remaining)
            if res.status == 429 or res.getheader("Retry-After") or (
                remaining is not None and int(remaining) <= 3
            ):
                self.stop = True
            if res.status != 200:
                if res.status == 403:
                    # Only continue on explicit integration permission failures.
                    payload = res.read(4096)
                    self.response_bytes += len(payload)
                    if b"Resource not accessible by integration" not in payload:
                        self.stop = True
                raise Gap(res.status)
            data = res.read(MAX_RESPONSE + 1)
            self.response_bytes += len(data)
            check(len(data) <= MAX_RESPONSE, 3)
            return (data if git else json.loads(data)), res.getheader("Link", "")
        except (OSError, http.client.HTTPException):
            raise Gap(1) from None
        finally:
            conn.close()


class PublicIndex:
    """Optional safe projections. Unrecognized names are hashed as bytes, never copied."""
    expiry_header = "expires_at\tid\tsize_in_bytes\trun_id\n"

    def __init__(self):
        self.ref_rows = []
        self.deadlines = []

    def add_ref(self, name, sha):
        match = re.fullmatch(rb"refs/pull/([1-9][0-9]*)/(head|merge)", name)
        if name == b"refs/heads/buuk":
            kind, key = "buuk", "buuk"
        elif match:
            kind = "pull_head" if match[2] == b"head" else "pull_merge"
            key = number(int(match[1]))
        else:
            kind = "other"
            if name.startswith(b"refs/heads/"):
                kind = "branch"
            elif name.startswith(b"refs/tags/"):
                kind = "tag"
            key = hashlib.sha256(name).hexdigest()
        self.ref_rows.append((kind, key, sha.decode("ascii")))

    def ready(self, result):
        if {"source", "refs"}.intersection(result["errors"]):
            return False
        if result.get("refs") != len(self.ref_rows):
            return False
        if result.get("artifacts_complete") == 1:
            return ("artifact_pages" not in result["errors"]
                    and result["artifacts_seen"] == result["artifacts"]
                    and result["artifacts_live"] == len(self.deadlines))
        return (result.get("artifacts_complete") == 0
                and "artifact_pages" in result["errors"]
                and result.get("artifacts_observed_live") == len(self.deadlines))

    def expiry_tsv(self, limit=None):
        return self.expiry_header + "".join(
            f"{expiry}\t{key}\t{size}\t{run}\n"
            for expiry, key, size, run in sorted(self.deadlines)[:limit])

    def write(self, dest):
        # Stage both validated projections together on the destination filesystem.
        with tempfile.TemporaryDirectory(dir=dest.parent) as stage:
            pair = Path(stage, "pair")
            pair.mkdir()
            rows = "".join(f"{kind}\t{key}\t{sha}\n"
                           for kind, key, sha in sorted(self.ref_rows))
            (pair / "refs.tsv").write_text("kind\tid\tsha\n" + rows, encoding="ascii", newline="\n")
            (pair / "expiry.tsv").write_text(self.expiry_tsv(), encoding="ascii", newline="\n")
            if os.path.lexists(dest):
                raise FileExistsError
            pair.rename(dest)


def refs(data, index=None):
    """Parse Git's public v0 advertisement. Ignore HEAD and peeled-tag aliases."""
    header = b"001e# service=git-upload-pack\n0000"
    check(data.startswith(header))
    pos = len(header)
    names = set()
    tip = None
    while True:
        check(re.fullmatch(b"[0-9a-fA-F]{4}", data[pos:pos+4]))
        size = int(data[pos:pos+4], 16)
        if not size:
            check(pos + 4 == len(data) and tip is not None)
            break
        check(size > 4 and pos + size <= len(data))
        line = data[pos+4:pos+size].partition(b"\0")[0].rstrip(b"\n")
        pos += size
        sha, _, name = line.partition(b" ")
        check(re.fullmatch(b"[0-9a-f]{40}", sha))
        if name == b"HEAD" or name.endswith(b"^{}"):
            continue
        check(name.startswith(b"refs/") and name not in names)
        names.add(name)
        if index is not None:
            index.add_ref(name, sha)
        if name == b"refs/heads/buuk":
            tip = sha.decode("ascii")
    return dict(buuk_sha=tip, refs=len(names),
                branches=sum(n.startswith(b"refs/heads/") for n in names),
                tags=sum(n.startswith(b"refs/tags/") for n in names),
                pull_heads=sum(bool(re.fullmatch(rb"refs/pull/[0-9]+/head", n)) for n in names),
                pull_merges=sum(bool(re.fullmatch(rb"refs/pull/[0-9]+/merge", n)) for n in names))


def count(client, path, **params):
    rows, link = client.get(BASE + path, per_page=1, **params)
    check(isinstance(rows, list) and len(rows) <= 1)
    if not link:
        return len(rows)
    # per_page=1 makes the final page number the count. No last -> unknown.
    match = re.search(r'<([^>]+)>;\s*rel="last"', link)
    check(match and rows)
    query = parse_qs(urlsplit(match.group(1)).query)
    check(query.get("per_page") == ["1"] and len(query["page"]) == 1)
    result = number(int(query["page"][0]))
    check(result >= 2)
    return result


def artifacts(client, out, now, index=None):
    """Observe first and then oldest pages first. A moving list is not a snapshot."""
    observed = {}  # artifact ID -> latest validated live details, or None if expired
    totals = []
    drift = False
    interrupted = None
    retried = set()
    page = 1
    while True:
        try:
            obj, _ = client.get(BASE + "/actions/artifacts", per_page=100, page=page)
        except Gap as error:
            # Keep validated pages on transport/budget/server interruption only.
            # Permissions, identity and malformed data still block publication.
            transient = error.code == 1 or 500 <= error.code < 600
            if transient and page not in retried and not getattr(client, "stop", False):
                retried.add(page)
                time.sleep(1)
                continue
            if not totals or not (error.code in (3, 429) or transient):
                raise
            interrupted = error.code
            break
        total = number(obj["total_count"])
        totals.append(total)
        rows = obj["artifacts"]
        check(isinstance(rows, list) and len(rows) <= 100)
        expected = max(0, min(100, total - (page - 1) * 100))
        drift |= total != totals[0] or len(rows) != expected
        for row in rows:
            key = number(row["id"])
            check(key > 0 and type(row["expired"]) is bool)
            drift |= key in observed
            details = None
            if not row["expired"]:
                expiry = timestamp(row["expires_at"])
                amount = number(row["size_in_bytes"])
                run_id = None
                if index is not None:
                    run = row["workflow_run"]
                    check(number(run["repository_id"]) == 1195215286, 5)
                    run_id = number(run["id"])
                    check(run_id > 0)
                details = (expiry, amount, run_id)
            observed[key] = details
        if len(totals) == 1:
            page = (total + 99) // 100
            if page < 2:
                break
        elif page == 1:
            break
        else:
            page -= 1
            if page == 1 and not drift and len(observed) == totals[0]:
                break
            # One bounded refresh of the head catches new arrivals during drift.

    live = size = day = week = 0
    earliest = None
    for key, details in observed.items():
        if details is None:
            continue
        expiry, amount, run_id = details
        live += 1
        size += amount
        if index is not None:
            index.deadlines.append((utc(expiry), key, amount, run_id))
        earliest = expiry if earliest is None else min(earliest, expiry)
        day += expiry <= now + dt.timedelta(days=1)
        week += expiry <= now + dt.timedelta(days=7)
    size = number(size)
    complete = not drift and interrupted is None and len(observed) == totals[0]
    out.update(artifacts_total_min=min(totals), artifacts_total_max=max(totals),
               artifacts_seen=len(observed), artifacts_complete=int(complete))
    if complete:
        out.update(artifacts=totals[0], artifacts_live=live, artifacts_expired=totals[0]-live,
                   artifacts_live_bytes=size, artifacts_expiring_24h=day,
                   artifacts_expiring_7d=week)
        if earliest is not None:
            out["earliest_expiry"] = utc(earliest)
    else:
        out["errors"]["artifact_pages"] = interrupted or 4
        out.update(artifacts_observed_live=live, artifacts_observed_live_bytes=size,
                   artifacts_observed_expired=len(observed)-live,
                   artifacts_observed_expiring_24h=day, artifacts_observed_expiring_7d=week)
        if earliest is not None:
            out["earliest_observed_expiry"] = utc(earliest)


def census(client, now=None, *, index=None):
    now = now or dt.datetime.now(UTC)
    out = {"at": utc(now), "errors": {}}

    def probe(key, operation):
        try:
            value = operation()
            if value is not None:
                out[key] = value
        except Gap as error:
            out["errors"][key] = error.code
        except (ValueError, KeyError, TypeError, IndexError, OverflowError, RecursionError):
            out["errors"][key] = 2

    def source():
        info, _ = client.get(BASE)
        check(info["id"] == 1195215286 and info["full_name"] == REPO
              and info["private"] is False and info["visibility"] == "public", 5)
        out.update(created_at=utc(timestamp(info["created_at"])), size_kib=number(info["size"]))
        for key in ("has_wiki","has_projects","has_discussions","has_issues","has_pages","has_downloads"):
            if type(info.get(key)) is bool:
                out[key]=int(info[key])
        for key in ("forks_count","network_count","open_issues_count"):
            if key in info:
                out[key]=number(info[key])

    def indexed(query):
        data, _ = client.get("/search/issues", q=f"repo:{REPO} {query}", per_page=1)
        check(data["incomplete_results"] is False)
        return number(data["total_count"])

    probe("source", source)
    if "source" not in out["errors"]:
        probe("refs", lambda: out.update(refs(client.get(ADVERTISEMENT)[0], index)))
        probe("commits_buuk", lambda: count(client, "/commits", sha=out.get("buuk_sha", "buuk")))
        for key, path in (("runs", "runs"), ("workflows", "workflows")):
            probe(key, lambda: number(client.get(BASE + "/actions/" + path,
                                                 per_page=1)[0]["total_count"]))
        for key, path, params in (
            ("pulls", "/pulls", {"state": "all"}),
            ("pulls_open", "/pulls", {"state": "open"}),
            ("issues_and_pulls", "/issues", {"state": "all"}),
            ("issue_comments", "/issues/comments", {}),
            ("review_comments", "/pulls/comments", {}),
            ("commit_comments", "/comments", {}),
            ("milestones", "/milestones", {"state": "all"}),
            ("labels", "/labels", {}),
            ("releases", "/releases", {}),
        ):
            probe(key, lambda: count(client, path, **params))
        if "pulls" in out and "pulls_open" in out:
            probe("pulls_closed", lambda: number(out["pulls"] - out["pulls_open"]))
        if "pulls" in out and "issues_and_pulls" in out:
            probe("issues", lambda: number(out["issues_and_pulls"] - out["pulls"]))
        # Search can lag behind REST. Keep its results separate and explicitly named.
        probe("issues_indexed", lambda: indexed("is:issue"))
        probe("pulls_merged_indexed", lambda: indexed("is:pr is:merged"))
        probe("artifact_pages", lambda: artifacts(client, out, now, index))
    out.update(requests=client.requests, response_bytes=client.response_bytes)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", help="also save the single JSON line to a NEW file")
    parser.add_argument("--index", type=Path, help="write refs.tsv and expiry.tsv into a NEW directory")
    parser.add_argument("--urgent", action="store_true", help="append up to eight live deadlines as TSV")
    args = parser.parse_args()
    index = PublicIndex() if args.index or args.urgent else None
    result = census(Client(os.environ.get("GITHUB_TOKEN")), index=index)
    line = json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False)
    print(line)
    if args.output:
        try:
            with open(args.output, "x", encoding="utf-8") as file:
                file.write(line + "\n")
        except OSError:
            return 2
    if index is not None:
        if not index.ready(result):
            return 1
        if args.index:
            try:
                index.write(args.index)
            except OSError:
                return 2
        if args.urgent:
            print(index.expiry_tsv(limit=8), end="")
    return int("source" in result["errors"])


if __name__ == "__main__":
    raise SystemExit(main())
