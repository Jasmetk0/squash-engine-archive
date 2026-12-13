"""Private, offline code index in a trusted, restored, bare archive only."""
import argparse
import ast
import base64
from contextlib import closing
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import warnings

import benchmark_index as batch
from vaultgit import _check, _link

NAME = "sea-code.sqlite"
ZERO = "0" * 40
CHUNK = 96
SCHEMA = """
CREATE TABLE IF NOT EXISTS commits(
 sha TEXT PRIMARY KEY, ts INTEGER NOT NULL, parents TEXT NOT NULL, seen TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS dates ON commits(ts DESC,sha);
CREATE TABLE IF NOT EXISTS changes(
 sha TEXT NOT NULL REFERENCES commits(sha), path BLOB NOT NULL, previous BLOB NOT NULL,
 status TEXT NOT NULL, prior TEXT, blob TEXT, added INTEGER, removed INTEGER,
 oldmode TEXT, newmode TEXT, PRIMARY KEY(sha,path));
CREATE INDEX IF NOT EXISTS paths ON changes(path);
CREATE INDEX IF NOT EXISTS oldpaths ON changes(previous);
CREATE INDEX IF NOT EXISTS versions ON changes(blob);
CREATE INDEX IF NOT EXISTS past ON changes(prior);
CREATE TABLE IF NOT EXISTS parsed(blob TEXT PRIMARY KEY, status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS defs(
 id INTEGER PRIMARY KEY, blob TEXT NOT NULL, name TEXT, qualified TEXT, kind TEXT,
 first INTEGER,last INTEGER,fingerprint TEXT);
CREATE INDEX IF NOT EXISTS definitions ON defs(blob);
CREATE VIRTUAL TABLE IF NOT EXISTS terms USING fts5(qualified,content='', tokenize='unicode61');
CREATE TABLE IF NOT EXISTS progress(targets INTEGER,complete INTEGER,at TEXT);
PRAGMA user_version=1;
"""


def _now():
    return datetime.now(timezone.utc).isoformat()


def _repo(repo):
    repo = Path(repo).absolute()
    _check(repo.is_dir() and not any(_link(p) for p in (repo, *repo.parents)))
    if os.name == "posix":
        info = repo.stat()
        _check(info.st_uid == os.getuid() and not info.st_mode & 0o077)
    _check(batch.git(repo, "rev-parse", "--is-bare-repository").strip() == b"true")
    return repo


def _db(repo, write=False):
    target = repo / NAME
    for suffix in ("", "-journal", "-wal", "-shm"):
        entry = repo / (NAME + suffix)
        _check(not _link(entry))
        if entry.exists():
            info = entry.stat()
            _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    if write and not target.exists():
        os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    db = sqlite3.connect(target.as_uri() + ("?mode=rw" if write else "?mode=ro"), uri=True)
    try:
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if write and version == 0:
            db.executescript(SCHEMA)
        else:
            _check(version == 1)
        return db
    except Exception:
        db.close()
        raise


def _sha(value):
    _check(isinstance(value, str) and re.fullmatch("[0-9a-f]{40}", value) and value != ZERO)
    return value


def _changes(repo, ids):
    # NUL framing keeps tabs, newlines and non-UTF8 file names intact.
    raw = batch.git(repo, "log", "--no-walk=unsorted", "--root", "--diff-merges=first-parent",
                    "--find-renames=50%", "-l500", "--no-ext-diff", "--no-textconv",
                    "--no-show-signature", "--no-abbrev", "--raw", "--numstat", "-z",
                    "--format=%x00@%H", *ids, "--")
    fields = iter(raw.split(b"\0"))
    result, totals = {}, {}
    current = None
    for field in fields:
        field = field.lstrip(b"\n")
        if not field:
            continue
        if field.startswith(b"@"):
            current = field[1:].decode("ascii")
            _check(current in ids)
            continue
        _check(current)
        if field.startswith(b":"):
            oldmode, newmode, prior, blob, flag = field[1:].decode("ascii").split()
            _check(re.fullmatch(r"[ADMT]|R[0-9]{1,3}", flag))
            previous = next(fields)
            path = next(fields) if flag.startswith("R") else previous
            key = current, path
            _check(path and previous and key not in result)
            result[key] = (previous, flag, None if prior == ZERO else _sha(prior),
                           None if blob == ZERO else _sha(blob), oldmode, newmode)
        else:
            plus, minus, path = field.split(b"\t", 2)
            if not path:
                next(fields)  # previous path of a rename
                path = next(fields)
            key = current, path
            _check(key not in totals)
            totals[key] = (None, None) if plus == minus == b"-" else (int(plus), int(minus))
    _check(result.keys() == totals.keys())
    for key, (previous, flag, prior, blob, oldmode, newmode) in result.items():
        yield (*key, previous, flag, prior, blob, *totals[key], oldmode, newmode)


def _definitions(body):
    # Decode explicitly. No source-directed codec, import or execution.
    source = body.decode("utf-8-sig")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tree = ast.parse(source, filename="<archived>")
    lines = source.split("\n")
    output = []

    class Visit(ast.NodeVisitor):
        def __init__(self):
            self.stack = []

        def definition(self, node):
            first = min([node.lineno] + [n.lineno for n in node.decorator_list])
            last = node.end_lineno
            kind = "class" if isinstance(node, ast.ClassDef) else (
                "method" if self.stack and self.stack[-1][1] == "class" else "function")
            self.stack.append((node.name, kind))
            qualified = ".".join(name for name, _ in self.stack)
            fingerprint = hashlib.sha256("\n".join(lines[first - 1:last]).encode()).hexdigest()
            output.append((node.name, qualified, kind, first, last, fingerprint))
            self.generic_visit(node)
            self.stack.pop()

        visit_ClassDef = definition
        visit_FunctionDef = definition
        visit_AsyncFunctionDef = definition

    Visit().visit(tree)
    return output


def _symbols(repo, db, rows):
    py = set()
    for _, path, old, _, prior, blob, _, _, before, after in rows:
        for name, oid, mode in ((path, blob, after), (old, prior, before)):
            if oid and mode in ("100644", "100755") and name.lower().endswith((b".py", b".pyi")):
                py.add(oid)
    pending = [oid.encode() for oid in sorted(py)
               if not db.execute("SELECT 1 FROM parsed WHERE blob=?", (oid,)).fetchone()]
    # Each batch stays below the existing reader's budget.
    for start in range(0, len(pending), 32):
        missing = set(pending[start:start+32])
        stats = {"skipped_oversize": 0, "skipped_budget": 0}
        for oid, body in batch.blobs(repo, sorted(missing), stats):
            missing.remove(oid)
            try:
                definitions = _definitions(body)
            except (UnicodeError, ValueError, SyntaxError, RecursionError, OverflowError):
                status = "unparsed"
            else:
                status = "ok"
                for record in definitions:
                    cursor = db.execute("INSERT INTO defs VALUES(NULL,?,?,?,?,?,?,?)", (oid.decode(), *record))
                    db.execute("INSERT INTO terms(rowid,qualified) VALUES(?,?)", (cursor.lastrowid, record[1]))
            db.execute("INSERT INTO parsed VALUES(?,?)", (oid.decode(), status))
        _check(not stats["skipped_budget"] and len(missing) == stats["skipped_oversize"])
        db.executemany("INSERT INTO parsed VALUES(?,'oversize')", ((oid.decode(),) for oid in missing))


def build(repo, *, max_commits=None):
    """Atomic batches. Revisit only unknown commits and unparsed object IDs."""
    repo = _repo(repo)
    _check(max_commits is None or type(max_commits) is int and max_commits > 0)
    listing = batch.git(repo, "rev-list", "--all", "--parents", "--timestamp", "--topo-order", "--reverse")
    graph = {}
    for line in listing.decode("ascii").splitlines():
        ts, oid, *parents = line.split()
        graph[_sha(oid)] = int(ts), " ".join(_sha(p) for p in parents)
    with closing(_db(repo, True)) as db:
        known = {row[0] for row in db.execute("SELECT sha FROM commits")}
        _check(known <= graph.keys())
        remaining = [oid for oid in graph if oid not in known]
        pending = remaining[:max_commits]
        observed = _now()
        with db:
            db.execute("DELETE FROM progress")
            db.execute("INSERT INTO progress VALUES(?,0,?)", (len(graph), observed))
        for start in range(0, len(pending), CHUNK):
            ids = pending[start:start + CHUNK]
            rows = list(_changes(repo, ids))
            with db:
                db.executemany("INSERT INTO commits VALUES(?,?,?,?)",
                               [(oid, *graph[oid], observed) for oid in ids])
                db.executemany("INSERT INTO changes VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
                _symbols(repo, db, rows)
        with db:
            db.execute("UPDATE progress SET complete=?", (int(len(remaining) == len(pending)),))
        _check(db.execute("PRAGMA quick_check").fetchone() == ("ok",))
        result = {name: db.execute("SELECT count(*) FROM " + name).fetchone()[0]
                  for name in ("commits", "changes", "parsed", "defs")}
        result.update(new_commits=len(pending), remaining=len(remaining)-len(pending),
                      unparsed=db.execute("SELECT count(*) FROM parsed WHERE status!='ok'").fetchone()[0])
    result["bytes"] = (repo / NAME).stat().st_size
    return result


def _day(value):
    day = date.fromisoformat(value)
    _check(day.isoformat() == value)
    return (day - date(1970, 1, 1)).days * 86400


def query(repo, *, revision=None, path=None, symbol=None, since=None, until=None, offset=0, limit=20):
    """UTC dates inclusive. Symbol evidence covers either side of each change."""
    repo = _repo(repo)
    _check(type(offset) is int and offset >= 0 and type(limit) is int and 1 <= limit <= 100)
    clauses, values = [], []
    if revision is not None:
        clauses.append("c.sha=?")
        values.append(_sha(revision))
    if path is not None:
        _check(isinstance(path, str) and 0 < len(path) <= 4096)
        name = path.encode("utf-8", "surrogateescape")
        clauses.append("(e.path=? OR e.previous=?)")
        values.extend([name, name])
    if since is not None:
        clauses.append("c.ts>=?")
        values.append(_day(since))
    if until is not None:
        clauses.append("c.ts<?")
        values.append(_day(until) + 86400)
    sql = """SELECT c.sha,c.ts,c.parents,c.seen,e.path,e.previous,e.status,
             e.blob,e.prior,e.added,e.removed,e.oldmode,e.newmode"""
    if symbol is not None:
        _check(len(symbol) <= 256 and all(part.isidentifier() for part in symbol.split(".")))
        sql += ",d.qualified,d.first,d.last,d.kind,d.fingerprint,d.blob"
    sql += " FROM changes e JOIN commits c ON c.sha=e.sha"
    if symbol is not None:
        sql += " JOIN defs d ON d.blob IN (e.blob,e.prior)"
        clauses.append("d.id IN (SELECT rowid FROM terms WHERE terms MATCH ?) AND (d.qualified=? OR d.name=?)")
        values.extend(['"' + symbol + '"', symbol, symbol])
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY c.ts DESC,c.sha,e.path" + (",d.id" if symbol is not None else "")
    sql += " LIMIT ? OFFSET ?"
    with closing(_db(repo)) as db:
        targets, done, observed = db.execute("SELECT targets,complete,at FROM progress").fetchone()
        rows = []
        for record in db.execute(sql, [*values, limit + 1, offset]):
            sha, ts, parents, seen, name, old, flag, blob, prior, plus, minus, before, after = record[:13]
            entry = dict(sha=sha, timestamp=ts, observed_at=seen, parents=parents.split(),
                         path=name.decode("utf-8", "surrogateescape"),
                         old_path=old.decode("utf-8", "surrogateescape"), status=flag,
                         blob=blob, prior_blob=prior, added=plus, removed=minus,
                         old_mode=before, new_mode=after)
            if symbol is not None:
                qual, first, last, kind, fingerprint, oid = record[13:]
                entry.update(symbol=qual, start=first, end=last, kind=kind,
                             fingerprint=fingerprint, definition_blob=oid,
                             side="both" if prior == blob else ("after" if blob == oid else "before"))
            rows.append(entry)
    more = len(rows) > limit
    return dict(source=NAME, observed_at=observed, targets=targets, complete=bool(done), rows=rows[:limit],
                more=more, next_offset=offset + limit if more else None)


def _blob(repo, revision, path):
    _sha(revision)
    _check(isinstance(path, str) and 0 < len(path) <= 4096 and "\0" not in path)
    _check(not set(path.split("/")) & {"", ".", ".."})
    data = batch.git(repo, "--literal-pathspecs", "ls-tree", "-z", revision, "--", path)
    _check(data.endswith(b"\0"))
    info, name = data[:-1].split(b"\t", 1)
    _check(name == path.encode("utf-8", "surrogateescape"))
    mode, kind, oid = info.split()
    _check(kind == b"blob" and mode in (b"100644", b"100755", b"120000"))
    return _sha(oid.decode("ascii"))


def version(repo, revision, path, *, offset=0, size=8192):
    """A byte-exact page of the original blob. No smudge filters."""
    repo = _repo(repo)
    oid = _blob(repo, revision, path)
    _check(0 <= offset and 1 <= size <= 65536)
    length = int(batch.git(repo, "cat-file", "-s", oid))
    _check(offset <= length <= 16 * 1024**2)
    raw = batch.git(repo, "cat-file", "blob", oid, cap=length)
    _check(len(raw) == length)
    return dict(sha=revision, blob=oid, path=path, observed_at=_now(), bytes=length,
                base64=base64.b64encode(raw[offset:offset+size]).decode("ascii"),
                offset=offset, next_offset=offset+size if offset+size < length else None)


def compare(repo, revision, path, other, other_path=None, *, offset=0, size=8192):
    """Unfiltered two-blob diff. Inline text is display-only, exact bytes via version()."""
    repo = _repo(repo)
    first, second = _blob(repo, revision, path), _blob(repo, other, other_path or path)
    _check(offset >= 0 and 1 <= size <= 65536)
    patch = batch.git(repo, "diff", "--no-color", "--no-ext-diff", "--no-textconv",
                      "--unified=3", first, second, "--", cap=32 * 1024**2).decode("utf-8", "replace")
    return dict(sha=revision, other_sha=other, blob=first, other_blob=second, observed_at=_now(),
                patch=patch[offset:offset+size], offset=offset,
                next_offset=offset+size if offset+size < len(patch) else None)


def blame(repo, revision, path, line):
    """One-line Git attribution. Author name and email never enter the result."""
    repo = _repo(repo)
    oid = _blob(repo, revision, path)
    _check(type(line) is int and 1 <= line <= 100000000)
    out = batch.git(repo, "--literal-pathspecs", "blame", "--no-textconv", "--porcelain",
                    "-L", f"{line},{line}", revision, "--", path, cap=2 * 1024**2)
    sha, original, current, *_ = out.split(b"\n", 1)[0].split()
    _check(int(current) == line)
    return dict(sha=revision, blob=oid, path=path, line=line, observed_at=_now(),
                origin_sha=_sha(sha.decode("ascii")), origin_line=int(original))


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("build").add_argument("--max-commits", type=int)
    lookup = commands.add_parser("query")
    for option in ("revision", "path", "symbol", "since", "until"):
        lookup.add_argument("--" + option)
    lookup.add_argument("--limit", type=int, default=20)
    lookup.add_argument("--offset", type=int, default=0)
    for name in ("version", "compare", "blame"):
        command = commands.add_parser(name)
        command.add_argument("revision")
        command.add_argument("path")
        if name == "blame":
            command.add_argument("line", type=int)
            continue
        command.add_argument("--offset", type=int, default=0)
        command.add_argument("--size", type=int, default=8192)
        if name == "compare":
            command.add_argument("other")
            command.add_argument("--other-path")
    args = vars(cli.parse_args())
    operation = {"build": build, "query": query, "version": version,
                 "compare": compare, "blame": blame}[args.pop("action")]
    print(json.dumps(operation(Path.cwd(), **args), ensure_ascii=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit("Private query failed: " + type(error).__name__)
