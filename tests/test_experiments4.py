"""Synthetic reports and locally constructed Git objects only."""
from collections import Counter
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import benchmark_index as bench
import experiments4 as experiments
import vaultgit as git
import verify_evidence as verify


class ExperimentEvidence(unittest.TestCase):
    def test_strict_scope_and_public_types(self):
        obj = {"players": 1040, "wall": 3, "cpu": 4, "VmRSS": 2, "nested": [
            {"op": "create-edition", "week": 10, "wall_ns": 200, "peak_rss_mb": 12,
             "own_s": 0.125, "bytes_written": 12, "flags": "PRIVATE"},
            {"op": "PRIVATE", "restore_s": 3, "bytes_read": False, "transfer_bytes": -4}]}
        rows = list(bench.json_metrics(json.dumps(obj), False))
        self.assertEqual(len(rows), 5)
        self.assertEqual({r[3] for r in rows}, {"MB", "ns", "s", "bytes"})
        self.assertTrue(all(verify.valid_measurement_unit(r[1], r[3]) for r in rows))
        self.assertFalse(verify.valid_measurement_unit("rss", "ns"))
        self.assertFalse(verify.valid_measurement_unit("wall", "MB"))
        self.assertFalse(verify.valid_measurement_unit("rss", "unknown"))
        self.assertEqual(rows[-1], ("unspecified", "restore", "3", "s", 0, 0))
        self.assertTrue(all(r[0]=="create-edition" and r[-2:]==(0,10) for r in rows[:-1]))
        self.assertNotIn("PRIVATE", str(rows))

    def test_compound_columns_and_unknown_units(self):
        doc = ("| Operation | Wall A (s) | Wall B ms | Inclusive CPU ms | "
               "Peak RSS KiB | Week | Players | Wall reduction | CPU |\n"
               "| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
               "| Inspect | 1.3 | 700 | ~1 | 512 | 16 | 256 | -46% | 6 |\n")
        rows = list(bench.measures(doc, b"report.md", Counter()))
        self.assertEqual(rows, [(3,1,("inspect","a_wall","1.3","s",256,16)),
                                (3,2,("inspect","b_wall","700","ms",256,16)),
                                (3,3,("inspect","peak_rss","512","KiB",256,16))])
        detailed = list(bench.measures(doc, b"report.md", Counter(), details=True))
        self.assertEqual([r[2][0] for r in detailed], [r[2] for r in rows])

    def test_declaration_is_not_the_publishing_commit(self):
        row = dict(platform="Linux", tested_commit_sha="b"*40,
                   configuration={"options": [0, "PRIVATE"]})
        metric = ("save","wall","1.3","s",1040,16)
        info = experiments.context(metric, row)
        self.assertEqual(info[:2], ("linux", "b"*40))
        self.assertTrue(info[3])
        self.assertNotIn("PRIVATE", str(info))
        self.assertNotEqual(info[3], experiments.context(metric, dict(row,platform="windows"))[3])
        self.assertIsNone(experiments.context(metric, dict(row, measured_sha="c"*40))[3])
        self.assertIsNone(experiments.context(metric, {"sha":"a"*40})[1])
        self.assertIsNone(experiments.context(metric[:-1]+(0,), row)[3])

    def test_document_pass_does_not_drop_later_batches(self):
        bare = Path(self.enterContext(tempfile.TemporaryDirectory()))
        git._git(bare, "init", "--bare", "--template=")
        blobs = {}
        for data in (b"OPEN", b"OPEN\nDECIDED"):
            oid = git._git(bare, "hash-object", "-w", "--stdin", data=data).strip()
            blobs[oid] = data
        stats = {"skipped_budget":0,"skipped_oversize":0}
        with patch.object(bench, "BUDGET", 4), patch.object(bench, "LIMIT", 4):
            self.assertEqual(len(list(bench.blobs(bare, blobs, stats))),1)
            self.assertEqual(dict(bench.blobs(bare, blobs, stats, documents=True)), blobs)
        self.assertEqual(list(experiments.markers("OPEN\nOPEN")),[(1,"OPEN"),(2,"OPEN")])

    def test_history_evidence_and_rollback(self):
        bare = Path(self.enterContext(tempfile.TemporaryDirectory()))
        git._git(bare, "init", "--bare", "--template=", "--initial-branch=buuk")
        content = b"DECIDED Gen II optimization\n| event | Wall A ms |\n| --- | --- |\n| save | 38 |\n"
        blob = git._git(bare, "hash-object", "-w", "--stdin", data=content).strip()
        tree = git._git(bare, "mktree",
                        data=b"100644 blob "+blob+b"\tArchitecture_Benchmark.md\n").strip()
        rev = git._git(bare, "-c", "user.name=fixture", "-c", "user.email=ci@example.invalid",
                       "commit-tree", tree.decode(), "-m", "observation").strip().decode()
        git._git(bare, "update-ref", "refs/heads/buuk", rev)
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        stats = experiments.build(bare, db)
        self.assertEqual(stats["measurements"], 1)
        self.assertEqual(stats["marker_generation_ii"], 1)
        self.assertEqual(stats["marker_decided"], 1)
        self.assertEqual(stats, experiments.measure(bare))
        self.assertEqual(db.execute("SELECT blob,line,value,declared_revision FROM experiment_metrics").fetchone(),
                         (blob.decode(),4,"38",None))
        self.assertEqual(db.execute("SELECT publisher,path FROM experiment_sources LIMIT 1").fetchone(),
                         (rev,b"Architecture_Benchmark.md"))
        with patch.object(bench,"history",side_effect=ValueError), self.assertRaises(ValueError):
            experiments.build(bare, db)
        self.assertEqual(db.execute("SELECT count(*) FROM experiment_metrics").fetchone(), (1,))
