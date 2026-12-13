"""Allowlisted public Git topology from a fresh, anonymous vaultgit restore.

Only point this at a new disposable restore of the public source. A historic
private mirror may contain withdrawn commits and must never be published.
"""
from pathlib import Path
import re

from vaultgit import PIN, _git


class TopologyError(ValueError):
    """No untrusted ref, commit content or subprocess output in errors."""


def _require(ok):
    if not ok:
        raise TopologyError("Unsafe or incomplete Git topology")


def _check_bare(repo):
    # Accept only Git init's minimal standalone bare-repository configuration.
    # Reject includes, helpers, promisor remotes, hooks and history overrides
    # before starting Git. vaultgit isolates environment, protocols and stderr.
    _require(repo.is_dir() and not repo.is_symlink())
    for name in ("config", "HEAD", "objects", "refs"):
        item = repo / name
        _require(item.exists() and not item.is_symlink())
    for name in ("commondir", "shallow", "info/grafts", "config.worktree",
                 "objects/info/alternates", "objects/info/http-alternates", ".git"):
        item = repo / name
        _require(not item.exists() and not item.is_symlink())
    bare = False
    for raw in (repo / "config").read_bytes().split(b"\n"):
        line = raw.strip(b" \r\t").lower()
        if not line or line == b"[core]":
            continue
        if re.fullmatch(rb"bare\s*=\s*true", line):
            bare = True
            continue
        _require(re.fullmatch(
            rb"(repositoryformatversion\s*=\s*0|"
            rb"(filemode|ignorecase|precomposeunicode|symlinks)\s*=\s*(true|false))",
            line,
        ))
    _require(bare)
    _require(_git(repo, "rev-parse", "--is-bare-repository").strip() == b"true")


def _rows(data):
    rows = {}
    for line in data.splitlines():
        fields = line.split(b" ")
        _require(len(fields) >= 2 and re.fullmatch(rb"[0-9]{1,20}", fields[0]))
        _require(all(re.fullmatch(rb"[0-9a-f]{40}", oid) for oid in fields[1:]))
        timestamp, oid, *parents = fields
        _require(oid not in rows and oid not in parents)
        rows[oid] = (parents, timestamp)
    _require(rows and all(p in rows for parents, _ in rows.values() for p in parents))
    _require(any(not parents for parents, _ in rows.values()))
    return rows


def export(bare_repo: Path, output: Path) -> dict[str, int]:
    """Write a new TSV, sorted by SHA, preserving the original parent order."""
    repo, destination = Path(bare_repo), Path(output)
    _require(not destination.resolve().is_relative_to(repo.resolve()))
    _check_bare(repo)
    options = ("-c", "core.commitGraph=false", "rev-list", "--timestamp", "--parents")
    rows = _rows(_git(repo, *options, "--all"))
    # Refuse to expose even hashes if historical pins extend the public graph.
    current = _rows(_git(repo, *options, "--exclude=" + PIN + "*", "--all"))
    _require(rows == current)
    with destination.open("xb") as file:
        file.write(b"commit_sha\tparent_shas\tcommitter_unix\n")
        for oid in sorted(rows):
            parents, timestamp = rows[oid]
            file.write(oid + b"\t" + b" ".join(parents) + b"\t" + timestamp + b"\n")
    return {
        "commit_count": len(rows),
        "root_count": sum(not parents for parents, _ in rows.values()),
        "merge_count": sum(len(parents) > 1 for parents, _ in rows.values()),
    }
