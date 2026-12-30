"""Offline Project Memory v1. Use only a trusted archive checkout or a protected bare restore."""
import argparse
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

import activity
import benchmark_index as bench
import daily
import discussions
from ledger import require
import runindex
import timeline
from vaultgit import _git


# Branch, exact schema, field defining the UTC interval.
TABLES = {
    "timeline": ("statistics", timeline.HEADER, "created_at"),
    "daily": ("statistics", daily.HEADER, "date"),
    "benchmarks": ("statistics", bench.HEADER, "committer_unix"),
    "reports": ("statistics", "commit_sha committer_unix blob_sha format status bytes measurements invalid", "committer_unix"),
    "conversations": ("conversations", discussions.HEADER, "at"),
    "events": ("events", activity.HEADER, "at"),
    "runs": ("history", runindex.HEADER, "created_at"),
    "attempts": ("attempts", runindex.HEADER+"\tobserved_at", "created_at"),
    "commits": ("history", "commit_sha parent_shas committer_unix", "committer_unix"),
    "expiry": ("history", "expires_at id size_in_bytes run_id", "expires_at"),
    "refs": ("history", "kind id sha", None),
}
ISSUE_TABLES = ("timeline", "conversations", "events", "runs", "benchmarks")
SHA = re.compile("[a-f0-9]{40}")
HEX = re.compile("[a-f0-9]{64}")
METRICS = ({value[0] for value in bench.FIELDS.values()}
           | {value[0] for value in bench.EXTRA_TABLE.values()}
           | {v + "_" + suffix for v in bench.PAIR.values() for suffix in ("size", "duration")}
           | {"request", "response", "last5_wall", "a_wall", "b_wall", "a_cpu",
              "b_cpu", "instrumented_cumulative"})
WORDS = {
    "kind": {"pr", "issue", "branch", "buuk", "pull_head", "pull_merge", "tag", "other"} | set(discussions.KINDS),
    "state": {"open", "closed", "merged", "RESOLVED", "UNRESOLVED", "RECORDED", "REDACTED"}
             | set().union(*discussions.STATES.values()),
    "group": set(activity.CONFIG),
    "type": activity.FEED | activity.TYPES | activity.ISSUE | {"other"},
    "status": set(runindex.STATUS) | {"indexed", "unparsed", "binary", "over_limit"},
    "conclusion": set(runindex.CONCLUSION), "operation": bench.OPS | {"unspecified", "read"},
    "metric": METRICS, "unit": set(bench.UNITS.values()) | {v[1] for v in bench.FIELDS.values()}, "format": {"md", "json", "jsonl"},
}


def encode(record):
    return (json.dumps(record, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
            + "\n").encode("ascii")


def day(value):
    require(date.fromisoformat(value).isoformat() == value)
    return value


def utc(value):
    require(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value))
    datetime.fromisoformat(value)
    return value


def validate(name, row):
    # Never echo arbitrary payload fields, even if a manifest is recomputed.
    for key, value in row.items():
        if key in WORDS:
            require(value in WORDS[key])
        elif key == "date":
            day(value)
        elif key in ("at", "closed_at", "merged_at") and value == "-":
            continue
        elif key.endswith("_at") or key == "at":
            utc(value)
        elif key in ("before", "after", "head_sha", "merge_sha"):
            require(value == "-" or SHA.fullmatch(value))
        elif key in ("commit_sha", "sha", "blob_sha"):
            require(SHA.fullmatch(value))
        elif key == "ref_sha256":
            require(value == "-" or HEX.fullmatch(value))
        elif key == "parent_shas":
            require(all(SHA.fullmatch(h) for h in value.split()))
        elif key == "id" and name == "refs":
            require(value == "buuk" or HEX.fullmatch(value) or value.isdecimal())
        elif key == "value":
            require(re.fullmatch(r"[0-9]{1,24}(?:\.[0-9]{1,32})?(?:E[+-]?\d{1,3})?", value))
        else:
            require((value.isdecimal() and len(value) <= 24) or (key == "edits" and value == "-1"))


class Snapshot:
    """Read immutable blobs via local Git only. Never check out a data branch."""
    def __init__(self, names):
        self.data = {}
        self.sources = {}
        self.size = 0
        for branch in sorted({TABLES[name][0] for name in names}):
            ref = "refs/remotes/origin/" + branch
            sha = _git(Path.cwd(), "rev-parse", "--verify", ref + "^{commit}").strip().decode("ascii")
            require(SHA.fullmatch(sha))
            manifest = self.blob(sha, "SHA256SUMS").decode("ascii").splitlines()
            metrics = json.loads(self.checked(sha, manifest, "metrics.json"))
            for name in names:
                if TABLES[name][0] != branch:
                    continue
                filename = name + ".tsv"
                raw = self.checked(sha, manifest, filename)
                self.size += len(raw)
                lines = raw.decode("ascii").splitlines()
                if name == "runs":
                    require(re.fullmatch(r"#runs-v1\t\d+\t\d+", lines.pop(0)))
                require(lines.pop(0).split("\t") == TABLES[name][1].split())
                self.data[name] = lines
                stamp = metrics.get("finish") or metrics.get("finished_at")
                if name == "runs":
                    stamp = metrics.get("runs_finished_at") or stamp
                self.sources[name] = dict(snapshot=sha, observed_at=utc(stamp), file=filename)

    @staticmethod
    def blob(sha, name):
        spec = sha + ":" + name
        size = int(_git(Path.cwd(), "cat-file", "-s", spec))
        require(0 <= size < 40 * 1024**2)
        raw = _git(Path.cwd(), "cat-file", "blob", spec)
        require(len(raw) == size)
        return raw

    def checked(self, sha, manifest, name):
        raw = self.blob(sha, name)
        require([line for line in manifest if line[64:] == "  " + name] ==
                [hashlib.sha256(raw).hexdigest() + "  " + name])
        return raw

    def rows(self, name):
        fields = TABLES[name][1].split()
        for i, line in enumerate(self.data[name], 3 if name == "runs" else 2):
            cols = line.split("\t")
            require(len(fields) == len(cols))
            yield i, dict(zip(fields, cols))


def root_revisions(row):
    """Reject malformed lifecycle data before using SHA as a join key."""
    validate("timeline", row)
    parsed = timeline.Row.parse("\t".join(row.values()) + "\n")
    result = {}
    for value, role in ((parsed.head_sha, "pr_head"), (parsed.merge_sha, "actual_merge")):
        if value != "-":
            require(value != "0" * 40 and parsed.kind == "pr")
            result.setdefault(value, set()).add(role)
    return result


def selected(topic):
    if topic == "packet":
        return ISSUE_TABLES
    if topic == "coverage":
        return tuple(TABLES)
    if topic == "unmerged":
        return ("timeline",)
    require(topic in TABLES)
    return (topic,)


def age_seconds(age_at, observed_at):
    seconds = (datetime.fromisoformat(utc(age_at)) - datetime.fromisoformat(utc(observed_at))).total_seconds()
    require(seconds >= 0)
    return int(seconds)


def page(topic, sources, filters, rows, limit=5, budget=4096, cursor=None, age_at=None):
    """Opaque change detector binds pagination to the snapshot and selection."""
    require(1 <= limit <= 100 and 512 <= budget <= 65536)
    context = dict(schema=1, source="Jasmetk0/squash-engine-archive", topic=topic, evidence=sources)
    digest = hashlib.sha256(encode([context, filters])).hexdigest()[:24]
    if age_at is not None:
        context["age_at"] = utc(age_at)
        # Presentation clock may advance between pages without changing the selection.
        context["evidence"] = {
            k: dict(v, age_s=age_seconds(age_at, v["observed_at"]))
            if isinstance(v, dict) and "observed_at" in v else v
            for k, v in sources.items()
        }
    offset = 0
    if cursor:
        require(re.fullmatch(digest + r"\.[0-9]{1,12}", cursor))
        offset = int(cursor.split(".")[1])
    items = []
    packet = dict(context, items=items, next=None)
    for row in rows(offset):
        if len(items) == limit:
            packet["next"] = f"{digest}.{offset + len(items)}"
            break
        if age_at and row.get("table") in ("reviewed", "attempts"):
            row = dict(row, age_s=age_seconds(age_at, row["record"]["observed_at"]))
        items.append(row)
        packet["next"] = f"{digest}.{offset + len(items)}"
        if len(encode(packet)) > budget:
            items.pop()
            require(items)
            packet["next"] = f"{digest}.{offset + len(items)}"
            break
    else:
        packet["next"] = None
    require(len(encode(packet)) <= budget)
    return packet


def query(topic, *, number=None, sha=None, run=None, since=None, until=None, field=None,
          limit=5, budget=4096, cursor=None, snapshot=None, age_at=None):
    names = selected(topic)
    if topic == "packet":
        require(number is not None)
    if number is not None:
        require(number > 0 and topic in ("packet", "timeline", "unmerged", "events", "conversations"))
    if run is not None:
        require(run > 0 and topic in ("runs", "attempts", "expiry"))
    if sha is not None:
        require(SHA.fullmatch(sha) and topic in ("commits", "runs", "attempts", "timeline", "events",
                                                 "benchmarks", "reports", "refs", "unmerged"))
    if since or until:
        require(topic not in ("coverage", "refs"))
        require(day(since or "0001-01-01") <= day(until or "9999-12-31"))
    if field:
        key, value = field.split("=", 1)
        require(len(names) == 1 and key in TABLES[names[0]][1].split())
    snap = snapshot or Snapshot(names)
    filters = [number, sha, run, since, until, field]

    def rows(offset):
        linked = set()
        found = False
        for name in names:
            if topic == "coverage":
                if offset:
                    offset -= 1
                else:
                    yield dict(table=name, indexed_rows=len(snap.data[name]), originals="not_assessed")
                continue
            for line, row in snap.rows(name):
                if topic == "unmerged" and (row["kind"] != "pr" or row["state"] != "closed"):
                    continue
                if number is not None and name in ("timeline", "events", "conversations"):
                    if row["number"] != str(number):
                        continue
                    if topic == "packet" and name == "timeline":
                        require(not found)
                        found = True
                        linked = set(root_revisions(row))
                if topic == "packet" and name in ("runs", "benchmarks"):
                    if row.get("head_sha", row.get("commit_sha")) not in linked:
                        continue
                if run is not None and row.get("run_id", row["id"]) != str(run):
                    continue
                if sha is not None and not any(row.get(k) == sha for k in (
                        "commit_sha", "merge_sha", "head_sha", "sha", "before", "after", "blob_sha")):
                    continue
                if field and row[key] != value:
                    continue
                if since or until:
                    clock = TABLES[name][2]
                    moment = row[clock]
                    if moment == "-":
                        continue
                    stamp = (datetime.fromtimestamp(int(moment), timezone.utc).date().isoformat()
                             if clock == "committer_unix" else moment[:10])
                    if (since and stamp < since) or (until and stamp > until):
                        continue
                if offset:
                    offset -= 1
                    continue
                validate(name, row)
                result = dict(table=name, line=line, record=row)
                if topic == "packet":
                    result["link"] = "same_sha" if name in ("runs", "benchmarks") else "same_number"
                yield result
    return page(topic, snap.sources, filters, rows, limit, budget, cursor, age_at)


def code(*, path=None, sha=None, symbol=None, since=None, until=None, limit=5,
         budget=4096, cursor=None):
    """Private results are never automatically included in public packets."""
    import git_index
    repo = Path.cwd()
    db = repo / "sea-code.sqlite"
    def marker():
        info = db.lstat()
        return [info.st_size, info.st_mtime_ns, info.st_ino]
    before = marker()
    params = dict(path=path, revision=sha, symbol=symbol, since=since, until=until)
    probe = git_index.query(repo, **params, limit=1)
    source = dict(scope="private", index=probe["source"], observed_at=probe["observed_at"],
                  complete=probe["complete"], revision=hashlib.sha256(encode(before)).hexdigest())

    def rows(offset):
        result = git_index.query(repo, **params, offset=offset, limit=limit)
        yield from result["rows"]
        if result["more"]:
            # The encoder asks for exactly one lookahead item after a full page.
            require(len(result["rows"]) == limit)
            yield None
    data = page("code", source, params, rows, limit, budget, cursor)
    require(before == marker())
    return data


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("invalid options")


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("topic", choices=[*TABLES, "packet", "coverage", "unmerged", "code",
                                          "context", "periods", "experiments", "task", "refresh-packet"])
    for key in ("number", "run", "limit", "budget", "comparable"):
        parser.add_argument("--" + key, type=int, default={"limit":5, "budget":4096}.get(key))
    for key in ("sha", "field", "since", "until", "path", "symbol", "cursor", "group", "subsystem"):
        parser.add_argument("--" + key)
    parser.add_argument("--topic", dest="task_topic")
    for option in ("age-at", "as-of", "known-by", "target-sha", "focus", "previous"):
        parser.add_argument("--" + option)
    params = {k:v for k,v in vars(parser.parse_args()).items() if v is not None}
    topic = params.pop("topic")
    if topic in ("context", "periods", "experiments"):
        params.setdefault("age_at", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    if topic in ("task", "refresh-packet") or (topic == "packet" and "task_topic" in params):
        import task_packets
        require(topic != "refresh-packet" or "previous" in params)
        result = task_packets.query(topic=params.pop("task_topic"), **params)
    elif topic == "context":
        import context8
        result = context8.query(**params)
    elif topic == "periods":
        import engineering_periods
        result = engineering_periods.query(**params)
    elif topic == "experiments":
        import experiment_catalog
        result = experiment_catalog.query(**params)
    else:
        result = code(**params) if topic == "code" else query(topic, **params)
    sys.stdout.buffer.write(encode(result))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("Memory unavailable. Check snapshots, arguments, cursor and byte budget.")
