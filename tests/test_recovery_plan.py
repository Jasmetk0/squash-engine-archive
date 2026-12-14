import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import recovery_plan as p

A,B,C,D,E = (letter*40 for letter in "abcde")


def plan(observed,latest,pinned,baseline=None):
    return p.from_replay(dict(anchored_chain_complete=True,root=A,tip=B,
                         graph_union_plus_pinned_candidates=len(set(observed)|set(pinned))),
                         dict(observed=observed,latest=latest,pinned=pinned,baseline=baseline))


class RecoveryTests(unittest.TestCase):
    def test_exact_union_and_recovery_priority(self):
        result = plan({A,B,C}, {A,C}, [D,B,D], {A,B})
        self.assertEqual(result.targets,(D,B,A,C))
        info = p.summary(result)
        self.assertEqual(info["counts"]["all_candidates"],4)
        self.assertEqual(info["counts"]["displaced_graph"],1)
        self.assertEqual(info["legacy_candidate_count"],3)
        self.assertEqual(info["additional_vs_legacy"],1)
        self.assertEqual(info["baseline_ids"],2)

    def test_unknown_baseline_and_local_availability_not_claimed(self):
        result = p.summary(plan({A},{A},[B]))
        self.assertFalse(result["baseline_verified"])
        self.assertIsNone(result["legacy_candidate_count"])
        self.assertFalse(result["local_coverage_checked"])
        self.assertNotIn("complete_candidate_coverage",result)

    def test_digest_deterministic_without_requiring_same_priority_order(self):
        one = plan({A,B},{A},[D,C])
        two = plan({B,A},{A},[C,D])
        self.assertNotEqual(one.targets,two.targets)
        self.assertEqual(p.summary(one)["target_digest"],p.summary(two)["target_digest"])

    def test_invalid_inventory_rejected(self):
        for observed,latest,pinned,baseline in (
                ({A},{B},[],None), ({A},{A},["0"*40],None),
                ({A},{A},[],{B}), (set(),set(),[],None)):
            with self.subTest(observed=observed,pinned=pinned), self.assertRaises(ValueError):
                plan(observed,latest,pinned,baseline)

    def test_group_coverage_never_counts_unrelated_object(self):
        target = plan({A,B,C},{A,C},[D,B],{A,B})
        info = p.summary(target,{A,D})
        self.assertEqual(info["local_commit_objects"]["all_candidates"],2)
        self.assertEqual(info["without_local_commit_object"]["displaced_graph"],1)
        self.assertFalse(info["complete_candidate_coverage"])
        with self.assertRaises(ValueError):
            p.summary(target,{A,E})
        self.assertTrue(p.summary(target,set(target.targets))["complete_candidate_coverage"])

    def test_real_bare_compare_excludes_blob_and_missing_id(self):
        with tempfile.TemporaryDirectory() as work:
            repo = Path(work)/"source.git"
            def git(*args,data=None):
                return subprocess.run(["git","-C",str(repo),"-c","user.name=Fixture",
                        "-c","user.email=fixture@example.invalid",*args],input=data,check=True,
                        stdout=subprocess.PIPE,stderr=subprocess.PIPE).stdout.decode().strip()
            repo.mkdir()
            git("init","--bare")
            blob = git("hash-object","-w","--stdin",data=b"synthetic")
            tree = git("mktree",data=b"")
            revision = git("commit-tree",tree,"-m","fixture")
            target = plan({revision,A},{revision},[blob])
            before = git("cat-file","--batch-all-objects","--batch-check=%(objectname) %(objecttype)")
            result = p.compare(repo,target)
            self.assertEqual(result["local_commit_objects"]["all_candidates"],1)
            self.assertEqual(result["without_local_commit_object"]["all_candidates"],2)
            self.assertEqual(before,git("cat-file","--batch-all-objects","--batch-check=%(objectname) %(objecttype)"))
            self.assertEqual(git("for-each-ref"),"")

    def test_bounded_chunking_and_foreign_response(self):
        target_ids = {f"{i:040x}" for i in range(1,2051)}
        target = plan(target_ids,{min(target_ids)},[])
        with mock.patch.object(p.objects,"git_dir",return_value=Path(".")), \
             mock.patch.object(p.batch,"git",return_value=b"true\n"), \
             mock.patch.object(p.objects,"commit_types",side_effect=lambda repo,ids:set(ids)) as reader:
            self.assertTrue(p.compare(Path("."),target)["complete_candidate_coverage"])
            self.assertEqual([len(c.args[1]) for c in reader.call_args_list],[2048,2])
        with mock.patch.object(p.objects,"git_dir",return_value=Path(".")), \
             mock.patch.object(p.batch,"git",return_value=b"true\n"), \
             mock.patch.object(p.objects,"commit_types",return_value={E}):
            with self.assertRaises(ValueError):
                p.compare(Path("."),target)

    def test_receipt_requires_verified_baseline_and_exact_snapshot_chain(self):
        self.assertRaises(ValueError, p.sealed_receipt, plan({A,B},{A},[C],{A}))
        target = p.from_replay(dict(anchored_chain_complete=True,root=A,tip=B,
                                    graph_union_plus_pinned_candidates=3),
                               dict(observed={A,B},latest={A},pinned=[C],
                                    baseline={A},snapshots=(A,B)))
        with mock.patch.object(p.history_chain,"ROOT",A), \
             mock.patch.object(p.history_targets,"BASELINE_COUNT",1):
            receipt = p.sealed_receipt(target)
        self.assertEqual(receipt["history_snapshots"],[A,B])
        self.assertEqual(receipt["targets"],[A,B,C])
        self.assertEqual(receipt["target_digest"],p.summary(target)["target_digest"])
        with self.assertRaises(ValueError):
            p.from_replay(dict(anchored_chain_complete=True,root=A,tip=B,
                               graph_union_plus_pinned_candidates=2),
                          dict(observed={A,B},latest={A},pinned=[],baseline={A},snapshots=(B,A)))
