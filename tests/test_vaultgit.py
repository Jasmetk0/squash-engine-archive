"""Offline Git fixtures only. No project data, remote tokens or source Actions."""
import gzip
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import vaultgit as git


class GitVaultTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        self.root = base / "private storage"
        self.root.mkdir(mode=0o700)
        self.origin = base / "fixture.git"
        self.destination = base / "recreated.git"
        self.origin.mkdir()
        self.run_git("init", "--bare", "--template=", "--initial-branch=buuk")
        self.one = self.commit("line one")
        self.update("refs/heads/buuk", self.one)
        git_command = git._git

        def local(repo, *args, data=b"", protocol="", timeout=60):
            if protocol:
                self.assertEqual(protocol, "https")
                self.assertIn(self.origin.as_uri(), args)
                self.assertIn(args[0], ("ls-remote", "fetch"))
            return git_command(repo, *args, data=data,
                               protocol="file" if protocol else "", timeout=timeout)

        self.enterContext(patch.object(git, "URL", self.origin.as_uri()))
        self.enterContext(patch.object(git, "_git", local))

    def run_git(self, *args, data=b""):
        return git._git(self.origin, "-c", "user.name=Fixture",
                        "-c", "user.email=ci@example.invalid", *args,
                        data=data).strip().decode("ascii")

    def commit(self, contents, parent=None):
        blob = self.run_git("hash-object", "-w", "--stdin", data=contents.encode())
        tree = self.run_git("mktree", data=f"100644 blob {blob}\tfile\n".encode())
        parents = ("-p", parent) if parent else ()
        return self.run_git("commit-tree", tree, *parents, "-m", "fixture")

    def update(self, name, oid):
        self.run_git("update-ref", name, oid)

    def test_roundtrip_pr_tag_rewrite_deletion_and_rewind(self):
        old = self.commit("unmerged", self.one)
        self.update("refs/heads/experiment", old)
        self.update("refs/pull/42/head", old)
        self.update("refs/pull/42/merge", self.one)
        self.run_git("tag", "-a", "v1", "-m", "release", old)
        tag = self.run_git("rev-parse", "refs/tags/v1")
        before = git._refs(self.origin)
        first = git.capture(self.root)
        self.assertEqual(git._refs(self.origin), before)
        self.assertEqual((first["refs"], first["pull_refs"], first["tags"],
                          first["branches"]), (5, 2, 1, 2))
        self.assertEqual(first["commits"], 2)
        self.assertEqual(first["objects"], 7)
        self.assertEqual(first, git.capture(self.root))

        for ref in before:
            if ref != "refs/heads/buuk":
                self.run_git("update-ref", "-d", ref)
        other = self.commit("independent history")
        self.update("refs/heads/buuk", other)
        second = git.capture(self.root)
        self.assertEqual((second["refs"], second["commits"], second["bundles"]), (1, 3, 2))
        self.update("refs/heads/buuk", self.one)
        third = git.capture(self.root)
        self.assertEqual(third["snapshots"], 3)
        self.assertEqual(third["bundle_bytes"], second["bundle_bytes"])
        self.assertEqual(third["bundles"], 2)
        self.assertEqual(third["commits"], 3)

        records = [json.loads(gzip.decompress(p.read_bytes())) for p in
                   sorted((self.root / "git").glob("*/manifest.json.gz"))]
        self.assertEqual(records[0]["refs"], before)
        self.assertEqual(records[1]["previous"], first["snapshot"])
        self.origin.rename(self.origin.with_name("disconnected.git"))  # all remaining operations must work offline
        self.assertEqual(third, git.verify(self.root))
        self.assertEqual(third, git.restore(self.root, self.destination))
        actual = git._refs(self.destination)
        self.assertEqual(actual["refs/heads/buuk"], self.one)
        self.assertNotIn("refs/heads/experiment", actual)
        for oid in (old, tag, other, self.one):
            self.assertEqual(actual[git.PIN + oid], oid)
        self.assertEqual(git._git(self.destination, "show", old + ":file"), b"unmerged")
        self.assertEqual(git._git(self.destination, "symbolic-ref", "HEAD"),
                         b"refs/heads/buuk\n")
        self.assertFalse((self.destination / "file").exists())
        self.assertEqual(git._git(self.destination, "remote"), b"")
        with self.assertRaises(git.VaultError):
            git.restore(self.root, self.destination)

    def test_incremental_bundle_prerequisites_and_missing_tail(self):
        git.capture(self.root)
        oid = self.one
        for line in ("two", "three"):
            oid = self.commit(line, oid)
            self.update("refs/heads/buuk", oid)
            self.update("refs/pull/8/head", oid)
            git.capture(self.root)
        result = git.verify(self.root)
        self.assertEqual((result["commits"], result["bundles"]), (3, 3))
        directory = self.root / "git"
        (directory / (directory / "TIP").read_text()).rename(self.root / "missing")
        with self.assertRaises(git.VaultError):
            git.verify(self.root)
        with self.assertRaises(git.VaultError):
            git.capture(self.root)

    def test_corruption_rejected_even_on_noop(self):
        git.capture(self.root)
        bundle = next((self.root / "git").glob("*/objects.bundle"))
        bundle.write_bytes(bundle.read_bytes()[:-10])
        for operation in (git.capture, git.verify):
            with self.assertRaises(git.VaultError):
                operation(self.root)
        with self.assertRaises(git.VaultError):
            git.restore(self.root, self.destination)
        self.assertFalse(self.destination.exists())

    def test_failure_retains_last_verified_snapshot(self):
        first = git.capture(self.root)
        self.update("refs/heads/buuk", self.commit("next", self.one))
        with patch.object(git, "_fetch", side_effect=git.VaultError):
            with self.assertRaises(git.VaultError):
                git.capture(self.root)
        self.assertEqual(git.verify(self.root), first)
        with patch.object(git, "_bundle", return_value=None):
            with self.assertRaises(git.VaultError):
                git.capture(self.root)
        self.assertEqual(git.verify(self.root), first)
        self.assertEqual(git.capture(self.root)["snapshots"], 2)

    def test_privacy_and_lock(self):
        with git._locked(self.root, create=True):
            with self.assertRaises(git.VaultError):
                git.capture(self.root)
        if os.name != "nt":
            self.assertEqual((self.root / "git").stat().st_mode & 0o077, 0)
        (self.root / ".git").mkdir()
        with self.assertRaises(git.VaultError):
            git.capture(self.root)
        (self.root / ".git").rmdir()
        if os.name != "nt":
            (self.root / "git").chmod(0o755)
            with self.assertRaises(git.VaultError):
                git.capture(self.root)

    def test_windows_ref_collisions_fail_closed(self):
        for pair in (("Main", "main"), ("Main", "main/child"), ("A/Tree", "a/tree")):
            with self.assertRaises(git.VaultError):
                git._windows_refs({"refs/heads/" + item for item in pair})
        git._windows_refs({"refs/pull/42/head", "refs/pull/42/merge"})

    def test_malformed_advertisement_and_sensitive_git_error(self):
        with self.assertRaises(git.VaultError):
            git._line_refs(b"bad\trefs/heads/buuk\n")
        with self.assertRaises(git.VaultError) as cm:
            git._git(self.origin, "show", "fictional-sensitive-ref")
        self.assertNotIn("fictional-sensitive-ref", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
