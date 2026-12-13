"""Immutable bytes and page receipts. The entire SQLite file is disposable."""
import datetime as dt
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile

ZERO = "0" * 64
SCHEMA = """
CREATE TABLE IF NOT EXISTS receipt(n INTEGER PRIMARY KEY, digest TEXT, uri TEXT, raw TEXT, seen TEXT);
CREATE TABLE IF NOT EXISTS cache(uri TEXT PRIMARY KEY, raw TEXT, etag TEXT, next TEXT, until INTEGER);
CREATE TABLE IF NOT EXISTS cursor(task TEXT PRIMARY KEY, next TEXT, seen TEXT);
CREATE TABLE IF NOT EXISTS gap(uri TEXT PRIMARY KEY, status INTEGER, seen TEXT);
CREATE TABLE IF NOT EXISTS version(id INTEGER PRIMARY KEY, family TEXT, ident TEXT, digest TEXT,
 first_seen TEXT, doc TEXT, UNIQUE(family,ident,digest));
CREATE TABLE IF NOT EXISTS current(family TEXT, ident TEXT, version INTEGER, PRIMARY KEY(family,ident));
CREATE TABLE IF NOT EXISTS observation(n INTEGER, pos INTEGER, version INTEGER, PRIMARY KEY(n,pos));
CREATE TABLE IF NOT EXISTS work_turn(id INTEGER PRIMARY KEY, turns INTEGER);
CREATE TABLE IF NOT EXISTS walk(task TEXT PRIMARY KEY, pages INTEGER, observed INTEGER,
 first_count INTEGER, final_count INTEGER, changed INTEGER, incomplete INTEGER, finished INTEGER);
CREATE TABLE IF NOT EXISTS walk_id(task TEXT, ident TEXT, PRIMARY KEY(task,ident)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS queue(route TEXT PRIMARY KEY, family TEXT, subkey TEXT, due INTEGER, last INTEGER);
CREATE INDEX IF NOT EXISTS job_age ON queue(last,due);
CREATE INDEX IF NOT EXISTS due_order ON queue(due, last);
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(body, tokenize='unicode61 remove_diacritics 2');
"""


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="microseconds")


def require(ok):
    if not ok:
        raise ValueError("archive integrity check failed")


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            Path(f.name).unlink(missing_ok=True)
            raise
    try:
        os.replace(f.name, path)
        if os.name == "posix":
            fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    finally:
        Path(f.name).unlink(missing_ok=True)


def rows(data, key):
    value = json.loads(data)
    if key:
        value = value[key]
        require(isinstance(value, list))
    if isinstance(value, dict):
        value = [value]
    require(isinstance(value, list) and all(isinstance(item, dict) for item in value))
    return value


def identity(family, row, route):
    if family == "issues" and "pull_request" in row:
        family = "issue_links"
    if family in ("pulls", "issues", "issue_links"):
        return family, str(int(row["number"]))
    if family in ("tags", "branches"):
        return family, row["name"]
    if family == "files":
        return family, route + ":" + row["filename"]
    if family == "pull_commits":
        return family, route + ":" + row["sha"]
    if family in ("attempts", "repository", "retention", "community", "topics", "languages"):
        return family, route
    known = row.get("id", row.get("sha", row.get("node_id")))
    if known is None:
        known = sha(encode(row).encode())
    if family in ("timeline", "annotations", "reactions", "run_approvals", "deployment_statuses"):
        known = route + ":" + str(known)
    return family, str(known)


def children(family, row):
    """IDs from API payloads never become URLs except via integer / hex parsing."""
    if family in ("pulls", "issues"):
        n = int(row["number"])
        yield f"issues/{n}/timeline", "timeline", ""
        yield f"issues/{n}/reactions", "reactions", ""
        if family == "pulls":
            for endpoint, name in (("reviews", "reviews"), ("commits", "pull_commits"), ("files", "files")):
                yield f"pulls/{n}/{endpoint}", name, ""
            yield f"pulls/{n}", "pull_details", ""
    if family in ("comments", "review_comments", "commit_comments"):
        base = {"comments":"issues/comments", "review_comments":"pulls/comments",
                "commit_comments":"comments"}[family]
        yield f"{base}/{int(row['id'])}/reactions", "reactions", ""
    if family == "runs":
        n = int(row["id"])
        yield f"actions/runs/{n}/jobs?filter=all", "jobs", "jobs"
        yield f"actions/runs/{n}/approvals", "run_approvals", ""
        for attempt in range(1, int(row.get("run_attempt", 1)) + 1):
            yield f"actions/runs/{n}/attempts/{attempt}", "attempts", ""
    if family in ("commits", "pull_commits", "runs"):
        oid = row.get("sha") or row.get("head_sha")
        if oid and re.fullmatch("[0-9a-f]{40}", oid):
            yield f"commits/{oid}/statuses", "statuses", ""
            yield f"commits/{oid}/check-suites", "suites", "check_suites"
    if family == "suites":
        yield f"check-suites/{int(row['id'])}/check-runs?filter=all", "checks", "check_runs"
    if family == "checks" and (row.get("output") or {}).get("annotations_count"):
        yield f"check-runs/{int(row['id'])}/annotations", "annotations", ""
    if family == "releases":
        yield f"releases/{int(row['id'])}/assets", "assets", ""
        yield f"releases/{int(row['id'])}/reactions", "reactions", ""
    if family == "deployments":
        yield f"deployments/{int(row['id'])}/statuses", "deployment_statuses", ""


class Ledger:
    def __init__(self, root, filename="index.sqlite"):
        self.home = Path(root) / "metadata"
        self.path = self.home / filename
        self.journal = self.home / "journal"
        self.journal.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA temp_store=MEMORY")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(SCHEMA)
        try:
            self.seq, self.tip = self.db.execute(
                "SELECT n,digest FROM receipt ORDER BY n DESC LIMIT 1").fetchone() or (0, ZERO)
            self.recover()
        except BaseException:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    def blob(self, digest):
        require(re.fullmatch("[0-9a-f]{64}", digest))
        return self.home / "objects" / digest[:2] / (digest + ".gz")

    def read(self, digest):
        data = gzip.decompress(self.blob(digest).read_bytes())
        require(sha(data) == digest)
        return data

    def previous(self, uri):
        return self.db.execute("SELECT raw,etag,next,until FROM cache WHERE uri=?", (uri,)).fetchone()

    def recover(self):
        # Reapply any durable receipt committed before an interruption in SQLite.
        pointer = self.home / "HEAD"
        if pointer.exists():
            anchor = json.loads(pointer.read_bytes())
            require(anchor["n"] >= self.seq)
            if anchor["n"] == self.seq:
                require(anchor["tip"] == self.tip)
        else:
            require(self.seq == 0)
            anchor = {"n": 0}
        files = sorted(self.journal.glob("*.jsonl.gz"))
        require(len(files) >= anchor["n"])
        if self.seq:
            require(files[self.seq-1].name == self.name(self.seq, self.tip))
        for f in files[self.seq:]:
            payload = gzip.decompress(f.read_bytes())
            event = json.loads(payload)
            digest = sha(payload)
            require(f.name == self.name(self.seq+1, digest))
            if event["n"] == anchor["n"]:
                require(anchor["tip"] == digest)
            self.apply(event, digest, publish=event["n"] > anchor["n"])

    @staticmethod
    def name(n, digest):
        return f"{n:012d}-{digest}.jsonl.gz"

    def record(self, *, uri, family, task, route, key="", data=None, next_uri="", etag="",
               status=200, until=0, seen=None, population=None):
        digest = ""
        if status in (200, 304, "cached"):
            # Validate deterministic row projections before publishing a receipt.
            # Otherwise a malformed ID could prevent every later journal replay.
            for row in rows(data, key):
                actual, _ = identity(family, row, route)
                encode(row).encode()
                for _ in children(actual, row):
                    pass
            digest = sha(data)
            dest = self.blob(digest)
            if dest.exists():
                require(self.read(digest) == data)
            else:
                atomic(dest, gzip.compress(data, mtime=0))
        if status == "cached":
            require(self.previous(uri) == (digest,etag,next_uri,until))
        event = dict(n=self.seq+1, prior=self.tip, uri=uri, family=family, task=task,
                     route=route, key=key, raw=digest, next=next_uri, etag=etag,
                     status=status, until=until, seen=seen or utc(), schema=1)
        if population is not None:
            require(type(population) is int and 0 <= population < 2**63)
            event["population"] = population
        if task.startswith("work:"):
            event["tick"] = 1
        payload = (encode(event)+"\n").encode()
        receipt = sha(payload)
        atomic(self.journal / self.name(event["n"], receipt), gzip.compress(payload, mtime=0))
        self.apply(event, receipt, publish=True)

    def _walk(self, event, ids):
        """Detect drift across multiple invocations. Persist inputs in the journal."""
        task, count = event["task"], event["population"]
        db = self.db
        state = db.execute("""SELECT pages,observed,first_count,changed,finished
                              FROM walk WHERE task=?""", (task,)).fetchone()
        prev = db.execute("SELECT next FROM cursor WHERE task=?", (task,)).fetchone()
        if state and not state[4] and prev and prev[0] == event["uri"]:
            pages, observed, initial, changed, _ = state
        else:
            db.execute("DELETE FROM walk_id WHERE task=?", (task,))
            pages, observed, initial, changed = 0, 0, count, 0
        db.executemany("INSERT OR IGNORE INTO walk_id VALUES(?,?)", ((task,i) for i in ids))
        pages += 1
        observed += len(ids)
        changed = int(changed or initial != count)
        finished = int(not event["next"])
        incomplete = 0
        if finished:
            unique = db.execute("SELECT count(*) FROM walk_id WHERE task=?", (task,)).fetchone()[0]
            incomplete = int(changed or unique != count or observed != unique)
        db.execute("INSERT OR REPLACE INTO walk VALUES(?,?,?,?,?,?,?,?)",
                   (task,pages,observed,initial,count,changed,incomplete,finished))
        return incomplete

    def apply(self, e, digest, publish):
        require(e["schema"] == 1 and e["prior"] == self.tip and e["n"] == self.seq+1)
        db, n, uri, seen = self.db, e["n"], e["uri"], e["seen"]
        if publish:
            atomic(self.home / "HEAD", encode(dict(n=n, tip=digest)).encode())
        drift = 0
        with db:
            db.execute("INSERT INTO receipt VALUES(?,?,?,?,?)", (n,digest,uri,e["raw"],seen))
            if e["status"] == "cached":
                require(self.previous(uri) == (e["raw"],e["etag"],e["next"],e["until"]))
            if e["status"] in (200, 304, "cached"):
                data = self.read(e["raw"])
                db.execute("DELETE FROM gap WHERE uri=?", (uri,))
                db.execute("INSERT OR REPLACE INTO cache VALUES(?,?,?,?,?)",
                           (uri,e["raw"],e["etag"],e["next"],e["until"]))
                ids = []
                for pos, row in enumerate(rows(data, e["key"])):
                    family, ident = identity(e["family"], row, e["route"])
                    if "population" in e:
                        ids.append(ident)
                    doc = encode(row)
                    h = sha(doc.encode())
                    prev = db.execute("SELECT id FROM version WHERE family=? AND ident=? AND digest=?",
                                      (family,ident,h)).fetchone()
                    if prev:
                        vid = prev[0]
                    else:
                        vid = db.execute("INSERT INTO version(family,ident,digest,first_seen,doc) VALUES(?,?,?,?,?)",
                                         (family,ident,h,seen,doc)).lastrowid
                        body = " ".join(str(row[k]) for k in (
                            "title","body","name","message","display_title","path","filename",
                            "event","state","conclusion","patch","commit","output","steps") if row.get(k))
                        db.execute("INSERT INTO search(rowid,body) VALUES(?,?)", (vid,body))
                        for route, group, key in children(family, row):
                            db.execute("""INSERT INTO queue VALUES(?,?,?,0,0)
                             ON CONFLICT(route) DO UPDATE SET due=0""", (route,group,key))
                    db.execute("INSERT OR REPLACE INTO current VALUES(?,?,?)", (family,ident,vid))
                    db.execute("INSERT INTO observation VALUES(?,?,?)", (n,pos,vid))
                if "population" in e:
                    drift = self._walk(e, ids)
                db.execute("INSERT OR REPLACE INTO cursor VALUES(?,?,?)", (e["task"],e["next"],seen))
            else:
                db.execute("INSERT OR REPLACE INTO gap VALUES(?,?,?)", (uri,e["status"],seen))
            if e["task"].startswith("work:"):
                if e.get("tick"):
                    db.execute("""INSERT INTO work_turn VALUES(1,1)
                                  ON CONFLICT(id) DO UPDATE SET turns=turns+1""")
                now = int(dt.datetime.fromisoformat(seen).timestamp())
                db.execute("INSERT OR IGNORE INTO queue VALUES(?,?,?,0,0)",(e["route"],e["family"],e["key"]))
                delay = (21600 if not e["raw"] else (0 if e["next"] else
                         (86400 if e["family"] in ("runs","jobs","checks","statuses","artifacts","activity","events","issues","pulls","comments","issue_events","review_comments","commits") else 604800)))
                if drift:
                    delay = 600
                db.execute("UPDATE queue SET due=?, last=? WHERE route=?",
                           (now+delay if delay else 0,n,e["route"]))
        self.seq, self.tip = n, digest

    def search(self, phrase, limit=5, history=False):
        if not phrase.strip() or len(phrase) > 256 or not 1 <= limit <= 25:
            raise ValueError("invalid query size")
        literal = '"' + phrase.replace('"','""') + '"'
        query = """SELECT family,ident,substr(digest,1,16),snippet(search,0,'[',']','…',14)
          FROM search JOIN version v ON v.id=search.rowid WHERE search MATCH ?
          AND (? OR EXISTS(SELECT 1 FROM current c WHERE c.family=v.family AND c.ident=v.ident
          AND c.version=v.id)) ORDER BY rank,v.id DESC LIMIT ?"""
        return [dict(family=f, id=i[:100], version=h, snippet=s[:240])
                for f,i,h,s in self.db.execute(query,(literal,history,limit))]

    def report(self):
        families = {f:dict(records=r,versions=v) for f,r,v in self.db.execute(
            "SELECT family,count(distinct ident),count(*) FROM version GROUP BY family")}
        months = {}
        for f,created,merged in self.db.execute("""SELECT v.family,json_extract(doc,'$.created_at'),
         json_extract(doc,'$.merged_at') FROM current c JOIN version v ON c.version=v.id
         WHERE v.family IN ('issues','pulls','runs')"""):
            for name, date in ((f,created),("merged",merged if f=="pulls" else None)):
                if date:
                    item = months.setdefault(date[:7],dict(issues=0,pulls=0,runs=0,merged=0))
                    item[name] += 1
        stats = dict(records=sum(x["records"] for x in families.values()),
                     versions=sum(x["versions"] for x in families.values()), pages=self.seq,
                     bytes=sum(f.stat().st_size for f in self.home.rglob("*.gz")))
        tracked, closed, drift, moved = self.db.execute("""SELECT count(*),
            coalesce(sum(finished),0),coalesce(sum(incomplete),0),coalesce(sum(changed),0)
            FROM walk""").fetchone()
        pagination = dict(tracked=tracked, finished=closed, drift=drift, total_changed=moved)
        return dict(families=families, months=months, metadata=stats, tip=self.tip, pagination=pagination,
                    gaps=self.db.execute("SELECT count(*) FROM gap").fetchone()[0],
                    backlog=self.db.execute("SELECT count(*) FROM queue WHERE due=0").fetchone()[0],
                    partial=self.db.execute("SELECT count(*) FROM cursor WHERE next!=''").fetchone()[0])


def rebuild(root, replace=False):
    """Replay from zero and independently exercise both SQLite and the FTS index."""
    home = Path(root) / "metadata"
    require((home / "journal").is_dir())
    temp = home / "replay.tmp"
    temp.unlink(missing_ok=True)
    replay = Ledger(root, temp.name)
    try:
        require(replay.db.execute("PRAGMA integrity_check").fetchone() == ("ok",))
        replay.db.execute("INSERT INTO search(search) VALUES('integrity-check')")
        replay.db.commit()
        result = replay.report()
        if not replace:
            original = sqlite3.connect((home/"index.sqlite").as_uri()+"?mode=ro", uri=True)
            try:
                require(original.execute("PRAGMA integrity_check").fetchone() == ("ok",))
                for table in ("receipt","version","current","observation","cursor","gap","cache","search","walk","work_turn","walk_id"):
                    if table in ("walk","work_turn","walk_id") and not original.execute(
                            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                        # An unupgraded v1 database has no counters. Never accept
                        # a missing table once the journal carries such events.
                        require(not replay.db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone())
                        continue
                    def content(db):
                        h = hashlib.sha256()
                        query = ("SELECT task,ident FROM walk_id ORDER BY task,ident"
                                 if table == "walk_id" else f"SELECT rowid,* FROM {table} ORDER BY rowid")
                        for row in db.execute(query):
                            h.update((encode(row)+"\n").encode())
                        return h.digest()
                    require(content(original) == content(replay.db))
            finally:
                original.close()
    finally:
        replay.close()
    if replace:
        os.replace(temp, home / "index.sqlite")
    else:
        temp.unlink()
    return result
