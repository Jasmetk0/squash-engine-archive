import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest

import evidence_chain as a
import daily
import timeline
import verify_evidence

A, B = ("a",), ("b",)


class ChainTests(unittest.TestCase):
    def setUp(self):
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory())) / "repo"
        self.repo.mkdir()
        self.git("init")
        self.git("config", "core.autocrlf", "false")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=Fixture",
                               "-c", "user.email=fixture@example.invalid", "-c",
                               "commit.gpgsign=false", *args], check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode().strip()

    def commit(self, label):
        (self.repo/"fixture").write_text(label, encoding="ascii")
        self.git("add", "fixture")
        self.git("commit", "-m", "synthetic observation")
        return self.git("rev-parse", "HEAD")

    def test_exact_anchor_and_bootstrap_parent(self):
        root = self.commit("first")
        second = self.commit("second")
        third = self.commit("third")
        repo = self.repo/".git"
        self.assertEqual(a.chain(repo, third, root, None, 3), [root,second,third])
        self.assertEqual(a.chain(repo, third, second, root, 2), [second,third])
        with self.assertRaises(ValueError):
            a.chain(repo, third, second, None, 2)
        with self.assertRaises(ValueError):
            a.chain(repo, third, root, None, 2)
        with self.assertRaises(ValueError):
            a.chain(repo, third, second, third, 2)

    def test_visibility_and_reappearance_are_distinct(self):
        v = a.Visibility()
        v.add({"identified": {A}})
        v.add({"identified": {B}})
        v.add({"identified": {A,B}})
        self.assertEqual(v.summary()["identified"], dict(ever_observed=2,latest=2,
                         not_in_latest=0,ever_disappeared=1,reappeared=1,snapshots_observed=3))

    def test_union_loss_is_fatal(self):
        v = a.Visibility()
        v.add({"attempts": {A}}, union_only=True)
        with self.assertRaises(ValueError):
            v.add({"attempts": {B}}, union_only=True)

    def test_absent_legacy_category_is_not_an_empty_observation(self):
        v = a.Visibility()
        v.add({"days": {A}})
        v.add({"days": {A}, "reports": {B}})
        self.assertEqual(v.summary()["reports"]["snapshots_observed"],1)

    def test_manifest_rejects_tampering_and_unexpected_file(self):
        data = {"metrics.json": b"{}", "README.md": b"fixture"}
        data["SHA256SUMS"] = "".join(hashlib.sha256(data[k]).hexdigest()+"  "+k+"\n"
                                    for k in sorted(data)).encode()
        expected = set(data)
        a.verify_manifest(data, expected)
        with self.assertRaises(ValueError):
            a.verify_manifest(dict(data,extra=b"fixture"), expected)
        with self.assertRaises(ValueError):
            a.verify_manifest(dict(data,**{"metrics.json":b"changed"}), expected)

    def test_conversation_anonymous_rows_are_not_stable_ids(self):
        files = {"conversations.tsv": (
            "number\tkind\trow\tparent\tid\tstate\tat\tedits\n"
            "1\tpr\t1\t0\t0\tOPEN\t2026-01-01T00:00:00Z\t0\n"
            "1\tthread\t2\t1\t0\tRESOLVED\t-\t0\n"
            "1\tthread\t3\t1\t0\tUNRESOLVED\t-\t0\n"
            "1\tinline\t4\t3\t17\tSUBMITTED\t2026-01-01T00:00:00Z\t0\n").encode()}
        result = a.identities("conversations", files)
        self.assertEqual(result["roots"], {("1","pr")})
        self.assertEqual(result["identified"], {("1","inline","17")})

    def test_duplicate_identity_rejected(self):
        with self.assertRaises(ValueError):
            a.keys([{"id":"7"},{"id":"7"}],"id")

    def test_legacy_statistics_is_explicit_and_never_claims_catalog(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            fields = tuple(daily.FIELDS)
            (root/"daily.tsv").write_bytes(("date\t"+"\t".join(fields)+"\n2026-01-01\t"+
                                           "\t".join("0" for _ in fields)+"\n").encode())
            (root/"timeline.tsv").write_bytes(timeline.HEADER.encode())
            (root/"benchmarks.tsv").write_bytes((
                "commit_sha\tcommitter_unix\tblob_sha\tline\tordinal\toperation\tmetric\tvalue\tunit\tplayers\tweek\n"
                +"a"*40+"\t1\t"+"b"*40+"\t1\t1\tunspecified\twall\t1\ts\t0\t0\n").encode())
            stats = dict(first="2026-01-01", daily=dict(days=1,**dict.fromkeys(fields,0)),
                         timeline=timeline.aggregate(root/"timeline.tsv")["totals"],
                         benchmark=dict(measurements=1,blobs_with_metrics=1,candidate_blobs=3))
            result = verify_evidence.statistics(root, stats, legacy_catalog=True)
            self.assertIsNone(result["reports"])
            self.assertEqual(result["measurements"],1)
            with self.assertRaises(OSError):
                verify_evidence.statistics(root,stats)
            (root/"reports.tsv").write_bytes(b"fixture")
            with self.assertRaises(ValueError):
                verify_evidence.statistics(root,stats,legacy_catalog=True)
