"""Offline line coverage from the Python standard library. Run from archive root.

Counts distinct positive source lines associated with bytecode instructions in
top-level Python modules, excluding this measuring script. The numerator is
the subset observed in line events in this interpreter (including new Python
threads). No child process, PowerShell, branch, or native coverage is implied.
"""
import dis
import json
import os
from pathlib import Path
import sys
import threading
import types
import unittest


ROOT = Path(__file__).resolve().parent


def lines(code):
    # A RESUME at function entry can use the declaration's source coordinate
    # without itself generating a line event. The outer definition still counts.
    result = {i.positions.lineno for i in dis.get_instructions(code)
              if i.opname not in ("RESUME", "RETURN_GENERATOR", "CACHE")
              and i.positions.lineno and i.positions.lineno > 0}
    for child in code.co_consts:
        if isinstance(child, types.CodeType):
            result.update(lines(child))
    return result


def offline(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
        raise RuntimeError("coverage run is offline")


def measure():
    if Path.cwd().resolve() != ROOT or not (ROOT / "tests").is_dir():
        raise ValueError("archive root required")
    modules = {}
    for path in sorted(ROOT.glob("*.py")):
        if path.name == "measure_coverage.py":
            continue
        if not path.is_file() or path.is_symlink() or not path.stem.isidentifier():
            raise ValueError("expected ordinary project modules")
        modules[str(path)] = lines(compile(path.read_bytes(), str(path), "exec"))
    hits = {name: set() for name in modules}

    def watch(frame, event, arg):
        key = frame.f_code.co_filename
        if key not in hits:
            return None
        if event == "line":
            hits[key].add(frame.f_lineno)
        return watch

    sys.path.insert(0, str(ROOT))
    sys.addaudithook(offline)
    threading.settrace(watch)
    sys.settrace(watch)
    try:
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
        result = unittest.TextTestRunner(verbosity=0).run(suite)
    finally:
        sys.settrace(None)
        threading.settrace(None)

    observed = [len(hits[k] & modules[k]) for k in modules]
    total = sum(len(v) for v in modules.values())
    covered = sum(observed)
    return dict(modules=len(modules), modules_hit=sum(n > 0 for n in observed),
                executable_lines=total, covered_lines=covered,
                line_percent=round(100 * covered / total, 2),
                tests=result.testsRun, skipped=len(result.skipped),
                failures=len(result.failures), errors=len(result.errors),
                unexpected_successes=len(result.unexpectedSuccesses),
                ok=int(bool(result.testsRun) and result.wasSuccessful()))


if __name__ == "__main__":
    # Drop inherited credentials and silence both Python and native test output.
    for key in list(os.environ):
        if key not in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "TMP", "TEMP",
                       "SystemRoot", "SYSTEMROOT", "WINDIR", "PATHEXT", "COMSPEC"):
            os.environ.pop(key)
    summary = {"ok": 0}
    output = os.dup(1)
    with open(os.devnull, "wb") as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
        try:
            summary = measure()
        except BaseException:
            pass
    os.write(output, (json.dumps(summary, sort_keys=True) + "\n").encode("ascii"))
    os.close(output)
    sys.exit(0 if summary["ok"] else 1)
