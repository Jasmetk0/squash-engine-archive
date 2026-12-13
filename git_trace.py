"""Private, read-only queries from a restored bare archive. Never run on a live checkout."""
import argparse
import json
from pathlib import Path
import re
import sys

from vaultgit import _check, _git


def trace(repo, path, *, revision=None, function=None, lines=None, evidence=False, limit=10):
    _check(isinstance(path, str) and 0 < len(path) <= 1024 and 1 <= limit <= 100)
    _check(not path.startswith(("/", "-")) and not any(x in path for x in ("\\", ":", "\0", "\n", "\r")))
    _check(not set(path.split("/")) & {"", ".", ".."})
    _check(not (function and lines))
    if revision is not None:
        _check(re.fullmatch("[a-f0-9]{40}", revision))
    _check(_git(repo, "rev-parse", "--is-bare-repository").strip() == b"true")
    args = ["--literal-pathspecs", "log", "--no-show-signature", "--no-ext-diff",
            "--no-textconv", "--no-patch", "--format=%H%x09%ct", "-n", str(limit)]
    result = {}
    if evidence:
        import benchmark_index
        _check(revision is not None)
        key = revision + ":" + path
        _check(_git(repo, "cat-file", "-t", key).strip() == b"blob")
        _check(int(_git(repo, "cat-file", "-s", key)) <= benchmark_index.LIMIT)
        blob = _git(repo, "rev-parse", "--verify", key).strip().decode("ascii")
        text = _git(repo, "cat-file", "blob", blob).decode("utf-8-sig")
        _check("\0" not in text)
        name = path.encode().lower()
        hints = list(benchmark_index.categories(name))
        proof = dict(commit=revision, blob=blob, path_hints=hints,
                     measures=[], markers=[], invalid_records=0)
        if "benchmark" in hints:
            for line, ordinal, measurement in benchmark_index.measures(text, name, proof):
                if len(proof["measures"]) >= limit:
                    proof["more_measures"] = True
                    break
                proof["measures"].append([line, ordinal, *map(str, measurement)])
        if "docs" in hints:
            for n, line in enumerate(text.splitlines(), 1):
                match = re.search(r"\b(DECIDED|OPEN|PROVISIONAL|DEFERRED|TARGET|LATER)\b", line)
                if match:
                    if len(proof["markers"]) >= limit:
                        proof["more_markers"] = True
                        break
                    proof["markers"].append([n, match[1]])
        result["evidence"] = proof
    if lines is not None:
        _check(re.fullmatch("[1-9][0-9]{0,7},[1-9][0-9]{0,7}", lines))
        start, end = map(int, lines.split(","))
        _check(0 <= end - start < 100)
        tip = revision or "HEAD"
        key = tip + ":" + path
        _check(_git(repo, "cat-file", "-t", key).strip() == b"blob")
        _check(int(_git(repo, "cat-file", "-s", key)) <= 8 * 1024**2)
        data = _git(repo, "cat-file", "blob", key)
        _check(b"\0" not in data)
        source = data.split(b"\n")
        _check(end <= len(source) - int(data.endswith(b"\n")))
        result["lines"] = [s[:400].decode("utf-8", "replace") for s in source[start - 1:end]]
        result["clipped"] = any(len(s) > 400 for s in source[start - 1:end])
        args.extend(["-L", lines + ":" + path, tip])
    else:
        if function is not None:
            _check(re.fullmatch("[A-Za-z_][A-Za-z0-9_]{0,127}", function))
            args.append("-G(^|[^[:alnum:]_])" + function + "([^[:alnum:]_]|$)")
        if revision is None:
            args.extend(["--all", "--full-history"])
        else:
            args.extend(["--follow", revision])
        args.extend(["--", path])
    commits = []
    for row in _git(repo, *args, timeout=120).splitlines():
        _check(re.fullmatch(rb"[0-9a-f]{40}\t-?[0-9]+", row))
        sha, timestamp = row.split()
        commits.append([sha.decode("ascii"), int(timestamp)])
    result["commits"] = commits
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path")
    parser.add_argument("--revision")
    parser.add_argument("--function")
    parser.add_argument("--lines")
    parser.add_argument("--evidence", action="store_true")
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    print(json.dumps(trace(Path.cwd(), **vars(args)), ensure_ascii=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit("Trace unavailable: " + type(exc).__name__)
