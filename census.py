"""Public inventory only. All endpoints are fixed GETs, no bodies go to disk.

Counts describe a short observation window, not a transactional snapshot.
Error codes: HTTP status, 1 transport, 2 malformed/inconclusive, 3 budget,
4 changing page set, 5 repository identity/public visibility mismatch.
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
        self.limit = 85 if token else 48
        self.requests = self.response_bytes = 0
        self.deadline = time.monotonic() + 95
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

    def add_artifact(self, key, expiry, size, row):
        run = row["workflow_run"]
        check(number(run["repository_id"]) == 1195215286, 5)
        run_id = number(run["id"])
        check(key > 0 and run_id > 0)
        self.deadlines.append((utc(expiry), key, size, run_id))

    def ready(self, result):
        return (not {"source", "refs", "artifact_pages"}.intersection(result["errors"])
                and result.get("refs") == len(self.ref_rows)
                and result.get("artifacts_seen") == result.get("artifacts")
                and result.get("artifacts_live") == len(self.deadlines))

    def expiry_tsv(self, limit=None):
        return self.expiry_header + "".join(
            f"{expiry}\t{key}\t{size}\t{run}\n"
            for expiry, key, size, run in sorted(self.deadlines)[:limit])

    def write(self, dest):
        # Stage both complete projections together on the destination filesystem.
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
    """Visit first, then oldest pages first. Publish totals only after reconciliation."""
    seen = set()
    live = size = day = week = 0
    earliest = None
    page = 1
    while True:
        obj, _ = client.get(BASE + "/actions/artifacts", per_page=100, page=page)
        total = number(obj["total_count"])
        if page == 1:
            out["artifacts"] = total
            out["artifacts_seen"] = 0
        check(total == out["artifacts"], 4)
        rows = obj["artifacts"]
        check(isinstance(rows, list) and len(rows) == min(100, total - (page - 1) * 100), 4)
        for row in rows:
            key = number(row["id"])
            check(key not in seen, 4)
            seen.add(key)
            check(type(row["expired"]) is bool)
            if not row["expired"]:
                expiry = timestamp(row["expires_at"])
                live += 1
                amount = number(row["size_in_bytes"])
                if index is not None:
                    index.add_artifact(key, expiry, amount, row)
                size += amount
                earliest = expiry if earliest is None else min(earliest, expiry)
                day += expiry <= now + dt.timedelta(days=1)
                week += expiry <= now + dt.timedelta(days=7)
            out["artifacts_seen"] += 1
        if len(seen) == total:
            break
        page = (total + 99) // 100 if page == 1 else page - 1
        check(page > 1, 4)
    out.update(artifacts_live=live, artifacts_expired=total-live,
               artifacts_live_bytes=number(size), artifacts_expiring_24h=day,
               artifacts_expiring_7d=week)
    if earliest is not None:
        out["earliest_expiry"] = utc(earliest)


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

    def merged_index():
        data, _ = client.get("/search/issues", q=f"repo:{REPO} is:pr is:merged", per_page=1)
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
        probe("artifact_pages", lambda: artifacts(client, out, now, index))
        # Search can lag behind REST. Keep its result separate and explicitly named.
        probe("pulls_merged_indexed", merged_index)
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
