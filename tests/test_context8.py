import unittest

import context8
import project_memory as m

A = "1" * 40
B = "2" * 40
T = "2026-03-01T00:00:00Z"


def snapshot():
    snap = m.Snapshot.__new__(m.Snapshot)
    snap.sources = {name: dict(snapshot=A, file=name + ".tsv", observed_at=T)
                    for name in context8.TABLES}
    snap.data = dict(
        timeline=[f"7\tpr\tmerged\t0\t{T}\t{T}\t{T}\t{B}\t{A}\t0"],
        runs=[f"3\t42\t3\t{T}\t{T}\tcompleted\tsuccess\t{A}"],
        attempts=[f"3\t42\t1\t{T}\t{T}\tcompleted\tfailure\t{A}\t{T}"],
        commits=[f"{A}\t\t10", f"{B}\t{A}\t20"],
        reports=[f"{B}\t20\t{A}\tmd\tindexed\t20\t1\t0"],
        benchmarks=[f"{B}\t20\t{A}\t1\t1\tsave\twall\t20\ts\t1040\t0"],
        conversations=[f"7\tedit\t1\t1\t42\tREDACTED\t{T}\t1"],
        events=[f"issues\t1\t{T}\tclosed\t7\t-\t-\t-"])
    return snap


class Context(unittest.TestCase):
    def test_exact_roles_and_prior_attempt(self):
        items = context8.query(number=7, snapshot=snapshot(), limit=20, budget=8192)["items"]
        self.assertEqual(len(items), 8)
        tables = {item["table"]: item for item in items}
        self.assertEqual(tables["runs"]["missing_prior_count"], 1)
        self.assertEqual(tables["attempts"]["record"]["conclusion"], "failure")
        self.assertEqual(tables["benchmarks"]["links"], ["actual_merge"])
        self.assertIn("not_measured", tables["benchmarks"]["limitation"])
        self.assertTrue(tables["runs"]["source_url"].endswith(A + "/runs.tsv#L3"))

    def test_sha_does_not_expand_to_sibling_or_blob(self):
        rows = context8.query(sha=A, snapshot=snapshot(), budget=8192)["items"]
        self.assertEqual([r["table"] for r in rows], ["timeline", "commits", "runs", "attempts"])

    def test_subsystem_can_postdate_snapshots(self):
        result = context8.query(subsystem="replay", snapshot=snapshot(), budget=8192)
        self.assertTrue(result["items"])
        for item in result["items"]:
            self.assertEqual(item["table"], "reviewed")
            self.assertEqual(item["record"]["subsystem"], "replay")

    def test_no_invented_results(self):
        self.assertEqual(context8.query(number=900, snapshot=snapshot())["items"], [])
        for kw in ({}, dict(number=7, sha=A), dict(sha="0"*40), dict(subsystem="private")):
            with self.assertRaises(ValueError):
                context8.query(snapshot=snapshot(), **kw)

    def test_conflict_or_duplicate(self):
        for change in (lambda s: s.replace(A, B), lambda s: s.replace("42", "41"), lambda s: s):
            snap = snapshot()
            snap.data["attempts"].append(change(snap.data["attempts"][0]))
            with self.assertRaises(ValueError):
                context8.query(number=7, snapshot=snap)
        snap = snapshot()
        snap.data["attempts"][0] = snap.data["attempts"][0].replace(A, B)
        with self.assertRaises(ValueError):
            context8.query(number=7, snapshot=snap)

    def test_cursor_bound_to_catalog_and_snapshots(self):
        snap = snapshot()
        opts = dict(number=7, snapshot=snap, limit=1)
        first = context8.query(**opts)
        self.assertLessEqual(len(m.encode(first)), 4096)
        second = context8.query(cursor=first["next"], **opts)
        self.assertNotEqual(first["items"], second["items"])
        snap.sources["runs"]["snapshot"] = B
        with self.assertRaises(ValueError):
            context8.query(cursor=first["next"], **opts)

    def test_conflicts_fail_before_pagination(self):
        for case in ("workflow", "report", "discussion"):
            snap = snapshot()
            if case == "workflow":
                snap.data["attempts"] = []
                snap.data["runs"].append(snap.data["runs"][0].replace(A, "e"*40))
            elif case == "report":
                snap.data["reports"][0] = snap.data["reports"][0].replace(B, A)
            else:
                snap.data["conversations"].append(f"7\tissue\t1\t0\t42\tOPEN\t{T}\t0")
            with self.subTest(case=case), self.assertRaises(ValueError):
                context8.query(number=7, snapshot=snap, limit=1)

    def test_age_and_topic_pointer(self):
        result = context8.query(number=7, snapshot=snapshot(), age_at="2026-03-02T00:00:00Z",
                                budget=8192, limit=20)
        self.assertEqual(result["evidence"]["runs"]["age_s"], 86400)
        prior, = [x for x in result["items"] if x["table"] == "attempts"]
        self.assertEqual(prior["age_s"], 86400)
        empty = context8.query(number=2493, snapshot=snapshot())
        self.assertEqual(empty["evidence"]["task_topics"], ("five",))
