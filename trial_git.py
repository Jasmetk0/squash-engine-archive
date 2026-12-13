"""Ephemeral proof. Emit only counts. Never export data or checkout source."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

import archive
import history_targets as targets
import vaultgit as git


def trial():
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as work:
        home = Path(work)
        root = home / "primary"
        root.mkdir(mode=0o700)
        # Reconcile the entire independently recorded baseline without
        # trusting a mutable branch name, checking out files or running code.
        index = home / "index.git"
        index.mkdir()
        git._git(index, "init", "--bare", "--template=")
        snap = "49c0954d7801f53fa2b9f410601c28a0d39c3c23"
        git._git(index, "fetch", "--quiet", "--no-tags", "--depth=1",
                 "--no-recurse-submodules", "https://github.com/Jasmetk0/squash-engine-archive.git",
                 snap, protocol="https")
        data = git._git(index, "cat-file", "blob", snap + ":commits.tsv")
        git._check(hashlib.sha256(data).hexdigest() ==
                   "a49fc827598a5fe4c49c21c2a2a15a0cfd720476d49405ac4e2441e390ba1f4b")
        baseline = [row.split("\t")[0] for row in data.decode("ascii").splitlines()[1:]]
        git._check(len(set(baseline)) == 20652)
        selected = targets.OLDER + targets.LATER + baseline
        stats = git.capture(root, candidates=selected)
        print(json.dumps({k: v for k, v in stats.items() if type(v) is int}), flush=True)
        copy = home / "copy"
        first = archive.duplicate(root, copy)
        shutil.rmtree(root)
        replay = home / "replay"
        second = archive.duplicate(copy, replay, restore=True)
        git._check(first["manifest_sha256"] == second["manifest_sha256"])
        bare = home / "offline.git"
        restored = git.restore(replay, bare)
        git._check(restored["snapshot"] == stats["snapshot"])
        objects = git._inventory(bare)
        counts = Counter(objects.values())
        original = git._present(bare, baseline)
        older = git._present(bare, targets.OLDER)
        later = git._present(bare, targets.LATER)
        # Re-read the complete root tree of every historical commit and
        # verify a file in each recovered version using Git's object codec.
        blobs = set()
        trees = set()
        checked = 0
        for oid in sorted(older | later):
            tree = git._git(bare, "rev-parse", oid + "^{tree}").strip().decode("ascii")
            git._check(objects[tree] == "tree")
            trees.add(tree)
            rows = git._git(bare, "ls-tree", "-z", tree).split(b"\0")
            for row in rows:
                fields = row.partition(b"\t")[0].split()
                if len(fields) == 3 and fields[1] == b"blob":
                    blob = fields[2].decode("ascii")
                    if blob not in blobs:
                        data = git._git(bare, "cat-file", "blob", blob)
                        git._check(git._git(bare, "hash-object", "--stdin", data=data).strip() == fields[2])
                        blobs.add(blob)
                    checked += 1
                    break
        print(json.dumps(dict(baseline=len(original), backup_files=first["files"], older=len(older), later=len(later), root_trees=len(trees),
                              versions_read=checked, distinct_sample_blobs=len(blobs),
                              temporary_copy_verified=1, **counts)), flush=True)
        git._check(len(older) == len(targets.OLDER) and len(later) == len(targets.LATER)
                   and len(original) == len(baseline))


if __name__ == "__main__":
    try:
        trial()
    except Exception as error:
        raise SystemExit("Stopped at " + type(error).__name__) from None
