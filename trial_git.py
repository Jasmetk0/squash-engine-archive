"""Ephemeral proof. Emit only counts. Never export data or checkout source."""
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import tempfile

import history_targets as targets
import vaultgit as git


def trial():
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as work:
        home = Path(work)
        root = home / "primary"
        root.mkdir(mode=0o700)
        selected = targets.OLDER + targets.LATER
        stats = git.capture(root, candidates=selected)
        print(json.dumps({k: v for k, v in stats.items() if type(v) is int}), flush=True)
        copy = home / "copy"
        shutil.copytree(root, copy)
        shutil.rmtree(root)
        bare = home / "offline.git"
        restored = git.restore(copy, bare)
        git._check(restored["snapshot"] == stats["snapshot"])
        objects = git._inventory(bare)
        counts = Counter(objects.values())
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
        print(json.dumps(dict(older=len(older), later=len(later), root_trees=len(trees),
                              versions_read=checked, distinct_sample_blobs=len(blobs),
                              temporary_copy_verified=1, **counts)), flush=True)
        git._check(len(older) == len(targets.OLDER))


if __name__ == "__main__":
    try:
        trial()
    except Exception as error:
        raise SystemExit("Stopped at " + type(error).__name__) from None
