"""Daily UTC activity from a fresh public bare restore and timeline.tsv.

Every reachable commit is counted once by committer date. The buuk subset
includes all ancestors of that branch at capture time. Git numstat churn is
per non-merge commit against its sole parent or an empty root. This omits
merge resolutions and can include equivalent changes in separate rebases.
No rename inference: a move touches the old path and the new path. Binary
touches have no line counts. Text includes documentation, data and generated
files. The code subset is a filename heuristic, including tests and comments.
These are changed lines, never repository size, net LOC or productivity.
Distinct paths are byte-exact per day. Their sum counts path-days.
PR closures include merged PRs with a closed_at timestamp. Timeline rows
describe observed lifecycle dates and cannot recover earlier reopen cycles.
"""
from collections import Counter, defaultdict
from datetime import date, timedelta
import os
from pathlib import Path
import re
import subprocess
from threading import Timer

import timeline as lifecycle
import topology
import vaultgit


CODE = frozenset(b"""py pyi pyx js ts jsx tsx mjs cjs mts cts vue svelte html htm css
scss sass less c h cc cpp cxx hpp cs fs fsx java kt kts scala go rs swift m mm php rb
pl lua r jl dart sql sh bash zsh fish ps1 psm1 bat cmd ex exs erl hs clj groovy
asm s wasm wat sol zig""".split())
CHURN = ("file_touches", "distinct_paths", "additions", "deletions",
         "code_additions", "code_deletions", "binary_touches",
         "skipped_merges", "empty_commits")
FIELDS = ("commits", "buuk_commits", "merges", "buuk_merges",
          "prs_created", "prs_closed", "prs_merged", "issues_created",
          "issues_closed", *CHURN, *("buuk_" + k for k in CHURN))
HEADER = "\t".join(("date", *FIELDS)) + "\n"
EPOCH = date(1970, 1, 1)


class DailyError(ValueError):
    """Stop instead of publishing incomplete or unvalidated daily activity."""


def _check(ok):
    if not ok:
        raise DailyError("Invalid daily activity or incomplete Git traversal")


def _records(pipe):
    # NUL framing keeps tabs, newlines and non-UTF8 names inside their records.
    tail = b""
    while chunk := pipe.read(65536):
        parts = (tail + chunk).split(b"\0")
        tail = parts.pop()
        for part in parts:
            if value := part.lstrip(b"\r\n"):
                yield value
    _check(not tail.strip(b"\r\n"))


def _diffs(repo):
    # The read-only graph calls use vaultgit._git. Stream this larger output
    # directly with equivalent environment isolation. No checkout or config
    # inheritance, external diff, submodule traversal, credential or transport.
    env = {
        "PATH": os.environ["PATH"], "LC_ALL": "C", "HOME": str(repo),
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_ATTR_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
        "GIT_ALLOW_PROTOCOL": "", "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_OPTIONAL_LOCKS": "0", "GIT_PAGER": "cat",
    }
    if os.name == "nt":
        for key in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT"):
            if key in os.environ:
                env[key] = os.environ[key]
    command = [
        "git", "--no-pager", "-c", "core.hooksPath=" + str(repo / "disabled-hooks"),
        "-c", "protocol.allow=never", "-c", "core.commitGraph=false",
        "log", "--all", "--root", "--no-merges", "--no-renames", "--no-notes",
        "--no-color", "--no-ext-diff", "--no-textconv", "--diff-algorithm=myers",
        "--ignore-submodules=none", "--numstat", "-z", "--format=%x00@%H%x00", "--",
    ]
    with subprocess.Popen(command, cwd=repo, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as git:
        timer = Timer(1800, git.kill)
        timer.start()
        try:
            yield from _records(git.stdout)
            _check(git.wait() == 0)
        finally:
            timer.cancel()
            if git.poll() is None:
                git.kill()


def _events(path, days):
    seen = set()
    try:
        with path.open(encoding="ascii", newline="") as stream:
            _check(stream.readline() == lifecycle.HEADER)
            for raw in stream:
                row = lifecycle.Row.parse(raw)
                _check(row.num not in seen)
                seen.add(row.num)
                for key in ("created", "closed", "merged"):
                    day = getattr(row, key)[:10]
                    if day in days:
                        days[day][row.kind + "s_" + key] += 1
    except Exception:
        raise DailyError("Invalid lifecycle data") from None


def _touch(record, counts, paths, prefixes):
    fields = record.split(b"\t", 2)
    _check(len(fields) == 3 and fields[2])
    plus, minus, path = fields
    binary = plus == minus == b"-"
    _check(binary or (plus.isdigit() and minus.isdigit()
                      and len(plus) <= 20 and len(minus) <= 20))
    name = path.rsplit(b"/", 1)[-1].lower()
    code = (name.rpartition(b".")[2] in CODE and b"." in name
            or name in (b"makefile", b"dockerfile", b"cmakelists.txt"))
    for prefix in prefixes:
        paths[prefix].add(path)
        counts[prefix + "file_touches"] += 1
        if binary:
            counts[prefix + "binary_touches"] += 1
            continue
        counts[prefix + "additions"] += int(plus)
        counts[prefix + "deletions"] += int(minus)
        if code:
            counts[prefix + "code_additions"] += int(plus)
            counts[prefix + "code_deletions"] += int(minus)


def _activity(repo, days):
    topology._check_bare(repo)
    options = ("-c", "core.commitGraph=false", "rev-list", "--timestamp", "--parents")
    graph = topology._rows(vaultgit._git(repo, *options, "--all"))
    visible = vaultgit._git(repo, *options, "--exclude=" + vaultgit.PIN + "*", "--all")
    _check(graph == topology._rows(visible))
    buuk = set(vaultgit._git(repo, "rev-list", "refs/heads/buuk", "--").splitlines())
    _check(buuk and buuk <= graph.keys())
    remaining = {}
    paths = defaultdict(lambda: defaultdict(set))
    for sha, (parents, stamp) in graph.items():
        try:
            day = (EPOCH + timedelta(days=int(stamp) // 86400)).isoformat()
        except OverflowError:
            raise DailyError("Invalid commit date") from None
        prefixes = ("", "buuk_") if sha in buuk else ("",)
        if len(parents) < 2:
            remaining[sha] = (day, prefixes)
        if day in days:
            for prefix in prefixes:
                days[day][prefix + "commits"] += 1
                if len(parents) > 1:
                    days[day][prefix + "merges"] += 1
                    days[day][prefix + "skipped_merges"] += 1

    day, prefixes, touched = None, (), False
    for record in _diffs(repo):
        if record.startswith(b"@"):
            _check(record[1:] in remaining)
            day, prefixes = remaining.pop(record[1:])
            touched = False
            if day in days:
                for prefix in prefixes:
                    days[day][prefix + "empty_commits"] += 1
            continue
        _check(day is not None)
        if day in days:
            if not touched:
                for prefix in prefixes:
                    days[day][prefix + "empty_commits"] -= 1
                touched = True
            _touch(record, days[day], paths[day], prefixes)
    _check(not remaining)
    for day, pathsets in paths.items():
        for prefix, unique in pathsets.items():
            days[day][prefix + "distinct_paths"] = len(unique)
    return len(graph), len(buuk)


def export(bare_repo: Path, timeline: Path, output: Path, start: str, end: str) -> dict[str, int]:
    """Write a NEW TSV for an inclusive UTC date range. No paths leave memory."""
    repo, destination = Path(bare_repo).absolute(), Path(output)
    _check(not destination.resolve().is_relative_to(repo.resolve()))
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    _check(first <= last and first.isoformat() == start and last.isoformat() == end)
    days = {(first + timedelta(days=i)).isoformat(): Counter()
            for i in range((last - first).days + 1)}
    _events(Path(timeline), days)
    all_count, main_count = _activity(repo, days)
    totals = {key: sum(row[key] for row in days.values()) for key in FIELDS}
    with destination.open("x", encoding="ascii", newline="") as stream:
        stream.write(HEADER)
        for day, row in days.items():
            stream.write(day + "\t" + "\t".join(str(row[k]) for k in FIELDS) + "\n")
    return dict(totals, days=len(days), outside_range_commits=all_count - totals["commits"],
                outside_range_buuk_commits=main_count - totals["buuk_commits"])
