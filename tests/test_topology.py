"""Offline topology, publication boundary and graph coverage checks."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import topology
import vaultgit


class TopologyTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory()))
        self.repo = base / "mirror.git"
        self.repo.mkdir()
        self.out = base / "commits.tsv"
        self.git("init", "--bare", "--template=", "--initial-branch=buuk")
        self.tree = self.git("mktree")
        self.root = self.commit("private fixture")
        self.git("update-ref", "refs/heads/buuk", self.root)

    def git(self, *args):
        return vaultgit._git(self.repo, "-c", "user.name=Private",
                             "-c", "user.email=fixture@example.invalid",
                             *args).strip().decode("ascii")

    def commit(self, message, *parents):
        args = [arg for oid in parents for arg in ("-p", oid)]
        return self.git("commit-tree", self.tree, *args, "-m", message)

    def test_graph_order_pr_roots_and_no_clobber(self):
        side = self.commit("second root")
        merge = self.commit("private merge", side, self.root)
        orphan = self.commit("PR only", self.root)
        self.git("update-ref", "refs/heads/buuk", merge)
        self.git("update-ref", "refs/pull/42/head", orphan)
        self.git("update-ref", vaultgit.PIN + side, side)
        self.assertEqual(topology.export(self.repo, self.out),
                         {"commit_count": 4, "root_count": 2, "merge_count": 1})
        expected = self.out.read_bytes()
        header, *lines = expected.decode("ascii").splitlines()
        self.assertEqual(header, "commit_sha\tparent_shas\tcommitter_unix")
        self.assertEqual(lines, sorted(lines))
        parents = {}
        for line in lines:
            sha, prior, epoch = line.split("\t")
            self.assertTrue(epoch.isdigit())
            parents[sha] = prior.split()
        self.assertEqual(parents, {side: [], self.root: [], merge: [side, self.root],
                                   orphan: [self.root]})
        with self.assertRaises(FileExistsError):
            topology.export(self.repo, self.out)
        copy = self.out.with_suffix(".copy")
        topology.export(self.repo, copy)
        self.assertEqual(copy.read_bytes(), expected)

    def test_history_only_pins_rejected(self):
        removed = self.commit("withdrawn")
        self.git("update-ref", vaultgit.PIN + removed, removed)
        with self.assertRaises(topology.TopologyError):
            topology.export(self.repo, self.out)
        self.assertFalse(self.out.exists())

    def test_parse_rejects_missing_parent_duplicate_and_text(self):
        oid = self.root.encode()
        root = b"1 " + oid
        for data in (root + b" " + b"a" * 40, root + b"\n" + root,
                     root + b"\tmessage", b"private " + oid, b""):
            with self.assertRaises(topology.TopologyError):
                topology._rows(data)

    def test_rejects_repository_config_before_git(self):
        with (self.repo / "config").open("ab") as file:
            file.write(b"[include]\npath = private\n")
        with patch.object(topology, "_git") as command:
            with self.assertRaises(topology.TopologyError):
                topology.export(self.repo, self.out)
            command.assert_not_called()
        self.assertFalse(self.out.exists())
