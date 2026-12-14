import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import history_chain as h
import public
import runindex
import timeline

A, B, C = "a"*40, "b"*40, "c"*40
STAMP = "2026-12-13T20:00:00Z"


class ChainAudit(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.repo = root / "repo"
        self.repo.mkdir()
        self.projection = root / "projection"
        self.projection.mkdir()
        self.git("init")
        self.git("config", "core.autocrlf", "false")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=Fixture",
                               "-c", "user.email=fixture@example.invalid", "-c",
                               "commit.gpgsign=false", *args], check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode().strip()

    def snapshot(self, graph, ids, before, *, corrupt=False, bad_stats=False):
        for name in public.FILES | {"SHA256SUMS"}:
            (self.projection / name).unlink(missing_ok=True)
        for name in public.FILES:
            (self.projection / name).write_bytes(b"fixture\n")
        (self.projection / "commits.tsv").write_bytes(
            ("commit_sha\tparent_shas\tcommitter_unix\n" + "".join(
                f"{oid}\t{parents}\t{stamp}\n" for oid, parents, stamp in graph)).encode("ascii"))
        (self.projection / "refs.tsv").write_bytes(f"kind\tid\tsha\nbuuk\tbuuk\t{A}\n".encode())
        (self.projection / "runs.tsv").write_bytes(
            (f"#runs-v1\t0\t{len(ids)}\n" + runindex.HEADER + "\n" +
             "".join(f"{rid}\t10\t1\t{STAMP}\t{STAMP}\tcompleted\tsuccess\t{A}\n"
                     for rid in ids)).encode())
        (self.projection / "expiry.tsv").write_bytes(b"expires_at\tid\tsize_in_bytes\trun_id\n")
        (self.projection / "timeline.tsv").write_bytes(timeline.HEADER.encode("ascii"))
        (self.projection / "census.json").write_bytes(json.dumps(dict(
            refs=1, buuk_sha=A, at=STAMP, artifacts_complete=1, artifacts_live=0,
            artifacts_live_bytes=0, artifacts_expiring_24h=0, artifacts_expiring_7d=0)).encode())
        (self.projection / "metrics.json").write_bytes(json.dumps(dict(
            graph={"commit_count": len(graph)}, timeline=timeline.aggregate(self.projection / "timeline.tsv"),
            runs=dict(row_count=len(ids), previously_seen=len(before), changed=0,
                      new=len(ids)-len(before)+(1 if bad_stats else 0)))).encode())
        public.manifest(self.projection)
        if corrupt:
            (self.projection / "commits.tsv").write_bytes(b"changed after manifest\n")
        for name in public.FILES | {"SHA256SUMS"}:
            (self.repo / name).write_bytes((self.projection / name).read_bytes())
        self.git("add", "--all")
        self.git("commit", "-m", "synthetic history snapshot")
        return self.git("rev-parse", "HEAD")

    def audit(self, root, tip, **kwargs):
        return h.audit(self.repo, root=root, tip=tip, **kwargs)

    def test_complete_chain_retains_displaced_commit_and_run_identities(self):
        root = self.snapshot([(A, "", 1), (B, A, 2)], [1], [])
        tip = self.snapshot([(A, "", 1), (C, A, 3)], [1,2], [1])
        result = self.audit(root, tip, missing_limit=5, sha=B)
        self.assertTrue(result["anchored_chain_complete"])
        self.assertEqual((result["snapshots"], result["verified_checksums"]), (2,18))
        self.assertEqual((result["graph_union"], result["latest_graph"],
                          result["previously_observed_not_in_latest"]), (3,2,1))
        self.assertEqual((result["first_runs"], result["latest_runs"],
                          result["run_identity_losses"], result["runs_added"]), (1,2,0,1))
        self.assertEqual(result["lookup"]["last_snapshot"], root)
        self.assertFalse(result["lookup"]["in_latest_graph"])
        self.assertEqual([x["sha"] for x in result["missing_sample"]], [B])
        self.assertEqual(result["network_requests"], 0)

    def test_reappearing_identity_is_distinguished_from_latest_missing(self):
        root = self.snapshot([(A, "", 1), (B, A, 2)], [1], [])
        self.snapshot([(A, "", 1)], [1], [1])
        tip = self.snapshot([(A, "", 1), (B, A, 2)], [1], [1])
        result = self.audit(root, tip, sha=B)
        self.assertEqual((result["ever_disappeared"], result["reappeared"],
                          result["previously_observed_not_in_latest"]), (1,1,0))
        self.assertEqual(result["lookup"]["last_snapshot"], tip)

    def test_lost_run_and_bad_continuity_are_rejected(self):
        root = self.snapshot([(A, "", 1)], [1], [])
        tip = self.snapshot([(A, "", 1)], [2], [1])
        with self.assertRaises(ValueError):
            self.audit(root, tip)

    def test_bad_first_run_totals_rejected(self):
        root = self.snapshot([(A, "", 1)], [1], [], bad_stats=True)
        with self.assertRaises(ValueError):
            self.audit(root, root)

    def test_corruption_rejected(self):
        root = self.snapshot([(A, "", 1)], [1], [], corrupt=True)
        with self.assertRaises(ValueError):
            self.audit(root, root)

    def test_same_commit_cannot_change_immutable_metadata(self):
        root = self.snapshot([(A, "", 1)], [1], [])
        tip = self.snapshot([(A, "", 2)], [1], [1])
        with self.assertRaises(ValueError):
            self.audit(root, tip)

    def test_anchor_and_budgets_fail_closed(self):
        root = self.snapshot([(A, "", 1)], [1], [])
        tip = self.snapshot([(A, "", 1)], [1,2], [1])
        with self.assertRaises(ValueError):
            self.audit(root, tip, max_snapshots=1)
        with self.assertRaises((ValueError, OverflowError)):
            self.audit(root, tip, max_bytes=1)
        with self.assertRaises(ValueError):
            self.audit(tip, tip)
        with self.assertRaises(ValueError):
            self.audit(root, tip, missing_limit=51)

    def test_lookup_unknown_does_not_claim_missing_source_object(self):
        root = self.snapshot([(A, "", 1)], [1], [])
        result = self.audit(root, root, sha=C)
        self.assertFalse(result["lookup"]["observed_in_graph"])
        self.assertIsNone(result["lookup"]["first_snapshot"])
        self.assertNotIn("missing_sample", result)

    def test_exact_recovery_inventory_is_not_in_default_report(self):
        root = self.snapshot([(A, "", 1), (B, A, 2)], [1], [])
        tip = self.snapshot([(A, "", 1), (C, A, 3)], [1,2], [1])
        report, inventory = h.replay(self.repo, root=root, tip=tip)
        self.assertEqual(inventory["observed"], frozenset((A,B,C)))
        self.assertEqual(inventory["latest"], frozenset((A,C)))
        self.assertEqual(inventory["snapshots"], (root,tip))
        self.assertIsNone(inventory["baseline"])
        self.assertEqual(len(inventory["observed"] | set(inventory["pinned"])),
                         report["graph_union_plus_pinned_candidates"])
        self.assertNotIn("inventory", report)
