"""Synthetic bare objects only. Never fetch, checkout or run a fixture."""
import base64
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import git_index as idx
import vaultgit as git


class CodeIndex(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.repo = folder / "bare index.git"
        self.repo.mkdir(mode=0o700)
        self.run_local("init", "--bare", "--template=", "--initial-branch=buuk")

    def run_local(self, *args, data=b""):
        return git._git(self.repo, "-c", "user.name=fixture",
                        "-c", "user.email=synthetic@example.invalid", *args,
                        data=data).strip().decode("ascii")

    def commit(self, files, *parents):
        entries = []
        for name, body in sorted(files.items()):
            oid = self.run_local("hash-object", "-w", "--stdin", data=body)
            entries.append(b"100644 blob " + oid.encode() + b"\t" + name.encode() + b"\0")
        tree = self.run_local("mktree", "-z", data=b"".join(entries))
        refs = [part for oid in parents for part in ("-p", oid)]
        sha = self.run_local("commit-tree", tree, *refs, "-m", "synthetic")
        self.run_local("update-ref", "refs/heads/buuk", sha)
        return sha

    def test_merge_rename_incremental_ast_and_removed_method(self):
        body = b"class Engine:\n    async def save(self):\n        return 2\n"
        start = self.commit({"past.py": body})
        moved = self.commit({"next.py": body}, start)
        branch = self.commit({"past.py": body, "evidence.bin": b"\x00\x01"}, start)
        merge = self.commit({"next.py": body, "evidence.bin": b"\x00\x01"}, moved, branch)
        self.run_local("update-ref", "refs/sea-objects/" + moved, moved)
        initial = idx.build(self.repo, max_commits=1)
        self.assertEqual((initial["new_commits"], initial["remaining"]), (1, 3))
        self.assertFalse(idx.query(self.repo)["complete"])
        final = idx.build(self.repo)
        self.assertEqual((final["commits"], final["parsed"], final["defs"]), (4, 1, 2))
        merged = idx.query(self.repo, revision=merge)["rows"]
        self.assertEqual([x["path"] for x in merged], ["evidence.bin"])
        self.assertEqual(merged[0]["parents"], [moved, branch])
        self.assertIsNone(merged[0]["added"])
        move = idx.query(self.repo, revision=moved, path="past.py", symbol="Engine.save")["rows"][0]
        self.assertEqual((move["path"], move["old_path"], move["status"]), ("next.py", "past.py", "R100"))
        self.assertEqual((move["start"], move["end"], move["kind"], move["side"]), (2, 3, "method", "both"))
        self.assertEqual(idx.build(self.repo)["new_commits"], 0)
        removed = self.commit({"next.py": b"class Engine:\n    pass\n"}, merge)
        self.assertEqual(idx.build(self.repo)["new_commits"], 1)
        record = idx.query(self.repo, revision=removed, symbol="save")["rows"][0]
        self.assertEqual((record["side"], record["added"], record["removed"]), ("before", 1, 2))
        first = idx.query(self.repo, limit=1)
        rest = idx.query(self.repo, offset=first["next_offset"])
        self.assertEqual(first["rows"] + rest["rows"], idx.query(self.repo)["rows"])
        self.assertFalse(idx.query(self.repo, until="2000-01-01")["rows"])

    def test_line_provenance_exact_pages_diff_and_exclusive_cache(self):
        first = self.commit({"a file.py": b"one\ntwo\n"})
        second = self.commit({"a file.py": b"one\nTWO\n"}, first)
        page = idx.version(self.repo, first, "a file.py", size=3)
        tail = idx.version(self.repo, first, "a file.py", offset=page["next_offset"])
        self.assertEqual(base64.b64decode(page["base64"]) + base64.b64decode(tail["base64"]), b"one\ntwo\n")
        change = idx.compare(self.repo, first, "a file.py", second)
        self.assertIn("-two\n+TWO\n", change["patch"])
        line = idx.blame(self.repo, second, "a file.py", 1)
        self.assertEqual((line["origin_sha"], line["origin_line"]), (first, 1))
        self.assertNotIn("synthetic", str(line))
        with self.assertRaises(git.VaultError):
            idx.version(self.repo, "--help", "a file.py")
        with self.assertRaises(git.VaultError):
            idx.version(self.repo, second, "../a file.py")
        with self.assertRaises(git.VaultError):
            idx.query(self.repo, symbol="a*b")
        (self.repo / idx.NAME).write_bytes(b"untouched")
        import os
        os.link(self.repo / idx.NAME, self.repo.parent / "linked")
        with self.assertRaises(git.VaultError):
            idx.build(self.repo)

    def test_rollback_on_failure_invalid_python_and_unusual_filename(self):
        path = "line\nbreak\ttab.py"
        self.commit({path: b"def invalid("})
        with patch.object(idx, "_symbols", side_effect=InterruptedError), self.assertRaises(InterruptedError):
            idx.build(self.repo)
        self.assertEqual(idx.query(self.repo)["rows"], [])
        self.assertEqual(idx.build(self.repo)["unparsed"], 1)
        self.assertEqual(idx.query(self.repo, path=path)["rows"][0]["path"], path)
