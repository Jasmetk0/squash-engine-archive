"""Fixed locations for CLI jobs processing public archive snapshots.

Run writers in an isolated working directory, never in the private vault.
No user-supplied path components are appended to a filesystem path.
"""
from pathlib import Path
import os
import stat


def _safe_info(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError("linked projection entry")
    return info


def _flat(root):
    if not stat.S_ISDIR(_safe_info(root).st_mode):
        raise ValueError("projection directory required")
    for child in root.iterdir():
        info = _safe_info(child)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("expected independent regular files")
    return root


def new_projection(slot):
    root = Path.cwd() / "projection"
    if slot != "projection" or os.path.lexists(root):
        raise ValueError("expected an unused projection directory")
    return root


def reconciliation(slot):
    if slot != "projection" or os.path.lexists(Path.cwd() / "previous.tsv"):
        raise ValueError("unsafe reconciliation location")
    return _flat(Path.cwd() / "projection")


def prior_projection(slot):
    if slot != "prior":
        raise ValueError("expected prior")
    return _flat(Path.cwd() / "prior")


def verification(slot, dataset):
    base = Path.cwd()
    if dataset not in ("statistics", "conversations", "events"):
        raise ValueError("unknown dataset")
    if slot == "projection":
        return _flat(base / "projection")
    # Keep the two documented detached worktrees read-only.
    roots = {
        ("statistics", "statistics"): base / "statistics",
        ("conversations", "conversations"): base / "conversations",
        ("events", "events"): base / "events",
        ("../sea-stats", "statistics"): base.parent / "sea-stats",
        ("../sea-talk", "conversations"): base.parent / "sea-talk",
    }
    if (slot, dataset) not in roots:
        raise ValueError("unexpected verification location")
    return _flat(roots[slot, dataset])
