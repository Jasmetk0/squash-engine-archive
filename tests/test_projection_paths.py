import os
from contextlib import chdir
from pathlib import Path
import tempfile
import unittest

import projection_paths as paths


class ProjectionPaths(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        work = tmp / "work"
        work.mkdir()
        self.enterContext(chdir(work))
        self.base = Path.cwd()

    def test_exact_slots_only(self):
        for slot in ("", ".", "../other", "x/../projection", "projection/sub",
                     str(self.base / "projection"), "C:\\projection", "prior"):
            with self.subTest(slot=slot), self.assertRaises(ValueError):
                paths.new_projection(slot)
        with self.assertRaises(ValueError):
            paths.prior_projection("projection")
        with self.assertRaises(ValueError):
            paths.verification("statistics", "events")
        with self.assertRaises(ValueError):
            paths.verification("projection", "unknown")

    def test_fixed_directories_and_detached_inputs(self):
        root = paths.new_projection("projection")
        self.assertEqual(root, self.base / "projection")
        root.mkdir()
        (root / "runs.tsv").write_bytes(b"test")
        self.assertEqual(paths.reconciliation("projection"), root)
        with self.assertRaises(ValueError):
            paths.new_projection("projection")
        (self.base / "prior").mkdir()
        self.assertEqual(paths.prior_projection("prior"), self.base / "prior")
        for slot, mode in (("../sea-stats", "statistics"), ("../sea-talk", "conversations"),
                           ("statistics", "statistics"), ("events", "events"),
                           ("conversations", "conversations")):
            folder = (self.base / slot).resolve()
            folder.mkdir()
            # Windows may return an 8.3 alias for the temporary directory.
            self.assertTrue(paths.verification(slot, mode).samefile(folder))
            self.assertEqual(paths.verification("projection", mode), root)

    def test_previous_and_linked_inputs_are_not_reused(self):
        root = paths.new_projection("projection")
        root.mkdir()
        prev = self.base / "previous.tsv"
        prev.write_bytes(b"preserve")
        with self.assertRaises(ValueError):
            paths.reconciliation("projection")
        os.link(prev, root / "metrics.json")
        with self.assertRaises(ValueError):
            paths.verification("projection", "events")
        self.assertEqual(prev.read_bytes(), b"preserve")

    def test_links_at_root_and_inside(self):
        root = self.base / "projection"
        if os.name == "nt":
            (self.base / "prior").mkdir()
            (self.base / "prior" / "nested").mkdir()
            with self.assertRaises(ValueError):
                paths.prior_projection("prior")
            return
        root.symlink_to(self.base)
        with self.assertRaises(ValueError):
            paths.reconciliation("projection")
        root.unlink()
        root.mkdir()
        (root / "metrics.json").symlink_to(self.base / "missing")
        with self.assertRaises(ValueError):
            paths.reconciliation("projection")
