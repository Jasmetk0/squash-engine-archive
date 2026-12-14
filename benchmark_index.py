"""Read-only, bounded public projection of observed Git history, never a benchmark runner.

Count each changed path vs first parent (root vs empty), including merges.
Unique report blobs use the earliest (committer timestamp, commit SHA)
observed introduction as a locator, not the revision under test. JSON
documents use line 1 and a measurement ordinal. JSONL and Markdown use
physical line + ordinal. Zero players/week means explicitly unknown.
"""
import hashlib
import json
import os
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
import subprocess
import tempfile
import threading

HEADER = "commit_sha committer_unix blob_sha line ordinal operation metric value unit players week"
CATEGORIES = ("docs", "architecture", "data", "tests", "workflows", "benchmark")
LIMIT = 2 * 1024**2
BUDGET = 96 * 1024**2
MAX_ROWS = 120000
OID = rb"[0-9a-f]{40}"
KNOWN = (b"docs/diagnostics/cold_context_acceleration_20261210/full_pass/",
         b"docs/diagnostics/semantic_replay_acceleration_20261209/full_pass/")
FIELDS = {
    "wall_s": ("wall","s"), "cpu_s": ("cpu","s"), "thread_cpu_seconds": ("thread_cpu","s"),
    "build_wall_s": ("build_wall","s"), "request_wall_s":("request_wall","s"),
    "request_cpu_s": ("request_cpu","s"), "get_wall_s":("get_wall","s"),
    "save_wall_s": ("save_wall","s"), "build_peak_rss_kib":("build_peak_rss","KiB"),
    "final_sqlite_bytes": ("final_sqlite","bytes"), "final_wal_bytes":("final_wal","bytes"),
    "wal_bytes": ("wal","bytes"), "saved_payload_bytes": ("saved_payload","bytes"),
    "largest_saved_payload_bytes": ("largest_payload","bytes"),
    "stored_payload_column_bytes":("payload_column","bytes"), "node_body_bytes":("node_body","bytes"),
    "statement_bytes":("statements","bytes"), "parameter_bytes":("parameters","bytes"),
    "wall_seconds": ("wall", "s"), "elapsed_seconds": ("elapsed", "s"),
    "cpu_seconds": ("cpu", "s"), "duration_seconds": ("duration", "s"),
    "duration_ms": ("duration", "ms"), "wall_ms": ("wall", "ms"),
    "peak_rss_mib": ("peak_rss", "MiB"), "peak_rss_kib": ("peak_rss", "KiB"),
    "rss_kib": ("rss", "KiB"), "rss_mib": ("rss", "MiB"),
    "sqlite_bytes": ("sqlite", "bytes"), "native_context_seconds": ("context", "s"),
    "total_seconds_including_fixture": ("total_with_fixture", "s"),
    "execution_seconds_after_review": ("after_review", "s"),
    "inclusive_s": ("inclusive", "s"), "own_s": ("own", "s"),
    "first_quarter_mean_s": ("first_quarter_mean", "s"),
    "last_quarter_mean_s": ("last_quarter_mean", "s"),
    "season_s": ("season", "s"), "end_to_end_s": ("end_to_end", "s"),
    "reopen_s": ("reopen", "s"), "replay_seconds": ("replay", "s"),
    "restore_s": ("restore", "s"),
    "wall_ns": ("wall", "ns"), "cpu_ns": ("cpu", "ns"),
    "rss_mb": ("rss", "MB"), "peak_rss_mb": ("peak_rss", "MB"),
    "max_rss_mb": ("max_rss", "MB"), "final_rss_mb": ("final_rss", "MB"),
    "bytes_read": ("read", "bytes"), "bytes_written": ("written", "bytes"),
    "bytes_hashed": ("hashed", "bytes"), "db_bytes": ("db", "bytes"),
    "peak_db_wal_bytes": ("peak_db_wal", "bytes"),
    "input_bytes": ("input", "bytes"), "output_bytes": ("output", "bytes"),
    "store_bytes": ("store", "bytes"), "result_bytes": ("result", "bytes"),
    "ranking_bytes": ("ranking", "bytes"), "transient_bytes": ("transient", "bytes"),
    "transfer_bytes": ("transfer", "bytes"), "input_transfer_bytes": ("input_transfer", "bytes"),
    "generator_retained_bytes": ("generator_retained", "bytes"),
}
TABLE = {
    "wall (s)": "wall_seconds", "wall s": "wall_seconds", "wall seconds": "wall_seconds",
    "cpu (s)": "cpu_seconds", "cpu s": "cpu_seconds", "duration (ms)": "duration_ms",
    "rss mib": "rss_mib", "peak rss mib": "peak_rss_mib", "peak rss (mib)": "peak_rss_mib",
    "duration (s)": "duration_seconds", "wall (ms)": "wall_ms",
}
OPS = frozenset(("whole", "review", "save", "execute", "inspect", "preview", "transition",
                 "restart-inspect", "final-inspect", "transition-save", "restart-task-read",
                 "start-and-slot-1", "result-review-checkpoint", "pause", "target-reached",
                 "slot-1-save", "slot-2", "slot-2-save", "slot-2-inspect", "slot-3",
                 "slot-3-save", "slot-3-inspect", "confirm-1", "confirm-1-save",
                 "confirm-1-inspect", "confirm-2", "confirm-2-save", "confirm-2-inspect"))
HARNESS_OPS = OPS
OPS |= frozenset(("entry", "confirm-result", "create-edition", "next-slot", "start",
                  "open", "warmup", "next-match", "import", "migrate", "bootstrap",
                  "adopt", "draw", "prepare", "audit", "play", "publish", "recover"))


def require(ok):
    if not ok:
        raise ValueError("invalid Git history or report")


def git(repo, *args, data=b"", cap=128 * 1024**2):
    # No checkout, filters, repository-supplied scripts, user configuration or transport.
    env = dict(PATH=os.environ["PATH"], LC_ALL="C", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_NO_REPLACE_OBJECTS="1",
               GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_OPTIONAL_LOCKS="0")
    cmd = ["git", "--git-dir=" + str(repo), "-c", "core.hooksPath=" + os.devnull, *args]
    with tempfile.TemporaryFile() as request:
        request.write(data)
        request.seek(0)
        with subprocess.Popen(cmd, stdin=request, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, env=env) as proc:
            timer = threading.Timer(90, proc.kill)
            timer.start()
            try:
                out = proc.stdout.read(cap + 1)
                if len(out) > cap:
                    proc.kill()
                require(proc.wait() == 0 and len(out) <= cap)
                return out
            finally:
                timer.cancel()


def categories(path):
    name = path.split(b"/")[-1]
    docs = path.startswith(b"docs/") or name.endswith((b".md", b".rst"))
    if docs:
        yield "docs"
        if re.search(rb"architectur|decision|constitution|master_vision|(^|/)adr[s/_-]", path):
            yield "architecture"
    if path.startswith((b"config/", b"data/", b"research/")):
        yield "data"
    if path.startswith((b"tests/", b"test/")) or b"/tests/" in path or b".test." in name:
        yield "tests"
    if path.startswith(b".github/workflows/"):
        yield "workflows"
    if name.endswith((b".json", b".jsonl", b".md")) and (
            path.startswith((b"docs/diagnostics/", b"docs/evidence/", b"benchmarks/",
                             b"benchmark/", b"diagnostics/", b"performance/"))
            or (docs and re.search(rb"benchmark|performance|profil[e_]|scalability|_w16_|_w52_", name))):
        yield "benchmark"


def history(repo, stats, locate=None):
    raw = git(repo, "log", "--all", "--root", "--diff-merges=first-parent", "--no-renames",
              "--no-textconv", "--no-ext-diff", "--no-abbrev", "--raw", "-z",
              "--format=%x00C%H:%ct")
    fields = iter(raw.split(b"\0"))
    candidates = {}
    seen = set()
    commit = None
    for field in fields:
        field = field.lstrip(b"\n")
        if not field:
            continue
        if field.startswith(b"C"):
            require(re.fullmatch(rb"C" + OID + rb":[0-9]{1,12}", field))
            commit, stamp = field[1:].decode("ascii").split(":")
            seen.clear()
            stats["history_commits"] += 1
            continue
        require(commit is not None)
        match = re.fullmatch(rb":[0-7]{6} ([0-7]{6}) " + OID + rb" (" + OID + rb") [ADMT]", field)
        require(match)
        original = next(fields, b"")
        path = original.lower()
        require(path)
        if locate is not None and match[1] in (b"100644", b"100755"):
            locate(match[2], int(stamp), commit, original)
        for group in categories(path):
            stats[group + "_changes"] += 1
            if group not in seen:
                stats[group + "_commits"] += 1
                seen.add(group)
            if group == "benchmark" and match[1] in (b"100644", b"100755"):
                oid = match[2]
                locator = (int(stamp), commit, path)
                if oid not in candidates or locator < candidates[oid]:
                    candidates[oid] = locator
    return candidates


def batches(repo, candidates, stats, *, documents=False):
    ids = sorted(candidates)
    if not ids:
        return
    info = git(repo, "cat-file", "--batch-check", data=b"\n".join(ids) + b"\n")
    lines = info.splitlines()
    require(len(lines) == len(ids))
    batch, total, remaining = [], 0, BUDGET
    for oid, line in zip(ids, lines):
        key, kind, amount = line.split()
        require(key == oid and kind == b"blob" and amount.isdigit())
        size = int(amount)
        if size > (32 * 1024**2 if documents else LIMIT):
            stats["skipped_oversize"] += 1
        elif not documents and size > remaining:
            stats["skipped_budget"] += 1
        else:
            remaining -= size
            total += size
            batch.append((oid, size))
            if total >= 6 * 1024**2 or len(batch) == 1024:
                yield batch
                batch, total = [], 0
    if batch:
        yield batch


def blobs(repo, candidates, stats, *, documents=False):
    for batch in batches(repo, candidates, stats, documents=documents):
        data = b"".join(oid + b"\n" for oid, size in batch)
        raw = git(repo, "cat-file", "--batch", data=data, cap=(40 if documents else 9) * 1024**2)
        pos = 0
        for oid, size in batch:
            header = oid + b" blob " + str(size).encode() + b"\n"
            require(raw.startswith(header, pos))
            pos += len(header)
            body = raw[pos:pos+size]
            pos += size
            require(raw[pos:pos+1] == b"\n")
            pos += 1
            # Match the source repository's Git object format only.
            # Public manifests and stored originals are verified with SHA-256.
            check = hashlib.sha1(b"blob " + str(size).encode() + b"\0" + body,
                                 usedforsecurity=False).hexdigest()
            require(check.encode() == oid)
            yield oid, body
        require(pos == len(raw))


def numeric(value):
    if type(value) not in (int, Decimal):
        return None
    n = Decimal(value)
    if not n.is_finite() or n.is_signed() or n > 2**50 or abs(n.as_tuple().exponent) > 24:
        return None
    return format(n, "f")


def scenario(value, limit):
    return value if type(value) is int and 0 < value <= limit else 0


def record(obj, known=False):
    if not isinstance(obj, dict):
        return
    label = obj.get("operation", obj.get("label", obj.get("op", obj.get("action"))))
    op = label.lower() if isinstance(label, str) and label.lower() in OPS else "unspecified"
    players = scenario(obj.get("players", obj.get("player_count")), 1000000)
    week = scenario(obj.get("week"), 10000)
    fields = FIELDS
    # The two documented full-pass harnesses define bare wall and cpu as seconds.
    if known and op in HARNESS_OPS and {"wall", "cpu", "rss_kib"} <= obj.keys():
        fields = dict(FIELDS, wall=("wall", "s"), cpu=("cpu", "s"))
    for key, (metric, unit) in fields.items():
        value = numeric(obj.get(key))
        if value is not None:
            yield op, metric, value, unit, players, week


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def nested(obj, known, reads, details=False):
    # Visit a numeric field once. Only use the context of its own record.
    if isinstance(obj, list):
        for entry in obj:
            yield from nested(entry, known, reads, details)
    elif isinstance(obj, dict):
        for metric in record(obj, known):
            yield (metric, obj) if details else metric
        if reads and {"phase","read","status","bytes","seconds"} <= obj.keys():
            for key,metric,unit in (("seconds","request","s"),("bytes","response","bytes")):
                n=numeric(obj[key])
                if n is not None:
                    measurement = ("read", metric, n, unit, 0, 0)
                    yield (measurement, obj) if details else measurement
        for key,value in obj.items():
            if key=="last5_save_wall_s" and isinstance(value,list) and len(value)<=5:
                for sample in value:
                    n=numeric(sample)
                    if n is not None:
                        measurement = ("save", "last5_wall", n, "s", 0, 0)
                        yield (measurement, obj) if details else measurement
            elif isinstance(value,(list,dict)):
                yield from nested(value,known,reads,details)


def json_metrics(line, known, reads=False, details=False):
    obj = json.loads(line, parse_float=Decimal, object_pairs_hook=unique,
                     parse_constant=lambda _: require(False))
    yield from nested(obj,known,reads,details)


# Explicit source conventions only. No ranges, estimates, unlabeled values or speedup claims.
PAIR = {"before":"before","after":"after","baseline":"baseline","candidate":"candidate",
        "original full copy":"original","reduced copy":"reduced","buuk":"baseline",
        "g (before)":"before","gb (after)":"after","before cold":"before_cold",
        "after cold":"after_cold","before warm":"before_warm","after warm":"after_warm"}
UNITS={"s":"s","ms":"ms","kib":"KiB","mib":"MiB","gib":"GiB","bytes":"bytes"}
NUM=r"[0-9]{1,14}(?:\.[0-9]{1,16})?"


# Compound headers found in the repository. Never infer units from column position.
EXTRA_TABLE = {
    "inclusive cpu ms": ("inclusive_cpu", "ms"), "repeat cpu ms": ("repeat_cpu", "ms"),
    "ranking wall ms": ("ranking_wall", "ms"), "output hash ms": ("output_hash", "ms"),
    "total wall ms": ("total_wall", "ms"), "total cpu ms": ("total_cpu", "ms"),
    "work wall median ms": ("work_wall_median", "ms"),
    "work cpu median ms": ("work_cpu_median", "ms"),
    "total wall median ms": ("total_wall_median", "ms"),
    "peak rss kib": ("peak_rss", "KiB"),
}
for _arm in ("a", "b"):
    for _metric in ("wall", "cpu"):
        for _unit in ("s", "ms"):
            for _suffix in (_unit, "(" + _unit + ")"):
                EXTRA_TABLE[f"{_metric} {_arm} {_suffix}"] = (_arm + "_" + _metric, _unit)


def table_context(columns, cells, field, maximum):
    if columns.count(field) == 1:
        value = cells[columns.index(field)]
        if re.fullmatch(r"[0-9]{1,7}", value):
            return scenario(int(value), maximum)
    return 0


def paired(columns,cells):
    if not columns or len(columns)!=len(cells) or not cells[0]:
        return
    op=cells[0] if cells[0] in OPS else "unspecified"
    known_week=re.fullmatch(r"w([0-9]{1,3})",cells[0])
    week=int(known_week[1]) if known_week else table_context(columns, cells, "week", 10000)
    players=table_context(columns, cells, "players", 1000000)
    for key,value in zip(columns[1:],cells[1:]):
        if columns.count(key)!=1:
            continue
        key=key.strip(chr(96))
        if key in EXTRA_TABLE:
            if re.fullmatch(NUM,value):
                metric,unit=EXTRA_TABLE[key]
                yield op,metric,value,unit,players,week
        elif key in PAIR:
            match=re.fullmatch("("+NUM+r")\s+(s|ms|kib|mib|gib|bytes)",value)
            if match:
                name="duration" if match[2] in ("s","ms") else "size"
                yield op,PAIR[key]+"_"+name,match[1],UNITS[match[2]],players,week
        elif header:=re.fullmatch(r"([ab]) (wall|cpu) (s|ms)",key):
            if re.fullmatch(NUM,value):
                yield op,header[1]+"_"+header[2],value,header[3],players,week
        elif header:=re.fullmatch(r"w([0-9]{1,3}) a→b wall \(s\)",key):
            match=re.fullmatch("("+NUM+")→("+NUM+")",value)
            if match:
                yield op,"a_wall",match[1],"s",players,int(header[1])
                yield op,"b_wall",match[2],"s",players,int(header[1])
        elif key=="instrumented cumulative seconds" and re.fullmatch(NUM,value):
            yield op,"instrumented_cumulative",value,"s",players,week


def measures(text, path, stats, details=False):
    known = path.startswith(KNOWN)
    if path.endswith(b".md"):
        columns = None
        for i, line in enumerate(text.split("\n"), 1):
            line = line.strip()
            if not line.startswith("|") or not line.endswith("|") or len(line) > 2048:
                columns = None
                continue
            cells = [c.strip().lower() for c in line[1:-1].split("|")]
            if columns is None:
                columns=cells
                continue
            j=0
            if len(cells)==len(columns) and cells[0] in OPS:
                row = {"operation": cells[0]}
                for key, value in zip(columns, cells):
                    if columns.count(key) != 1 or not re.fullmatch(r"[0-9]{1,16}(\.[0-9]{1,24})?", value):
                        continue
                    if key in TABLE:
                        row[TABLE[key]] = Decimal(value)
                    elif key in ("players", "week") and value.isdigit():
                        row[key] = int(value)
                for j, measurement in enumerate(record(row), 1):
                    yield i, j, ((measurement, {}) if details else measurement)
            for measurement in paired(columns,cells):
                j+=1
                yield i,j,((measurement, {}) if details else measurement)
        return
    lines = text.split("\n") if path.endswith(b".jsonl") else (text,)
    for i, line in enumerate(lines, 1):
        if line.strip():
            try:
                for j, measurement in enumerate(json_metrics(line, known, path.startswith(b"docs/evidence/native-long-run-reads-"), details), 1):
                    yield i, j, measurement
            except (ValueError, RecursionError, InvalidOperation):
                stats["invalid_records"] += 1


def export(bare_repo: Path, output: Path, catalog=None):
    require(git(bare_repo, "rev-parse", "--is-bare-repository") == b"true\n")
    stats = {c + "_" + suffix: 0 for c in CATEGORIES for suffix in ("commits", "changes")}
    stats.update(history_commits=0, scanned_blobs=0, scanned_bytes=0, skipped_oversize=0,
                 skipped_budget=0, skipped_binary=0, invalid_records=0, blobs_with_metrics=0,
                 measurements=0, skipped_rows=0)
    candidates = history(bare_repo, stats)
    stats["candidate_blobs"] = len(candidates)
    observed = {}
    with output.open("x", encoding="ascii", newline="\n") as stream:
        stream.write(HEADER.replace(" ", "\t") + "\n")
        for oid, body in blobs(bare_repo, candidates, stats):
            stamp, commit, path = candidates[oid]
            stats["scanned_bytes"] += len(body)
            try:
                text = body.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = None
            if text is None or "\0" in text:
                stats["skipped_binary"] += 1
                observed[oid] = ("binary",len(body),0,0)
                continue
            stats["scanned_blobs"] += 1
            found = False
            prior,invalid=stats["measurements"],stats["invalid_records"]
            for line, ordinal, measurement in measures(text, path, stats):
                if stats["measurements"] >= MAX_ROWS:
                    stats["skipped_rows"] += 1
                    continue
                found = True
                row = (commit, stamp, oid.decode(), line, ordinal, *measurement)
                stream.write("\t".join(map(str, row)) + "\n")
                stats["measurements"] += 1
            stats["blobs_with_metrics"] += int(found)
            observed[oid] = ("indexed" if found else "unparsed",len(body),
                             stats["measurements"]-prior,stats["invalid_records"]-invalid)
    if catalog is not None:
        with catalog.open("x", encoding="ascii", newline="\n") as out:
            out.write("commit_sha\tcommitter_unix\tblob_sha\tformat\tstatus\tbytes\tmeasurements\tinvalid\n")
            for oid in sorted(candidates):
                stamp, commit, path = candidates[oid]
                fmt=path.rsplit(b".",1)[-1].decode("ascii")
                require(fmt in ("json","jsonl","md"))
                fields=observed.get(oid,("over_limit",0,0,0))
                out.write("\t".join(map(str,(commit,stamp,oid.decode("ascii"),fmt,*fields)))+"\n")
    return stats
