import unittest

import project_memory as memory
import run_evidence as evidence
import runindex


STAMP = "2026-12-13T20:00:00Z"


def record(n, *, conclusion="success", rid="123", sha="a"*40, prior=False):
    fields = (rid, "456", str(n), STAMP, STAMP, "completed", conclusion, sha)
    return (3, fields + ((STAMP,) if prior else ()))


class RunEvidenceTests(unittest.TestCase):
    def test_exact_pair_union_and_source_observations(self):
        summary, rows = evidence.combine("123", record(3), record(2),
                                         [record(1, prior=True), record(2, prior=True)])
        self.assertEqual(summary["observed_within_latest"], 3)
        self.assertEqual(summary["not_observed_within_latest"], 0)
        self.assertEqual([x["run_attempt"] for x in rows], [1, 2, 3])
        self.assertEqual([x["source"] for x in rows[1]["observations"]],
                         ["linked_history", "attempts"])

    def test_missing_and_new_scope_are_distinct(self):
        summary, rows = evidence.combine("123", record(5), record(3), [])
        self.assertEqual(summary["not_observed_within_latest"], 3)
        self.assertEqual(rows[0]["scope"], "prior_at_linked_cut")
        self.assertEqual(rows[3]["scope"], "not_prior_at_linked_cut")
        self.assertEqual(rows[3]["evidence_status"], "not_observed")

    def test_no_current_run_is_unknown_not_zero(self):
        summary, rows = evidence.combine("123", None, None, [record(1, prior=True)])
        self.assertIsNone(summary["latest_attempt"])
        self.assertIsNone(summary["not_observed_within_latest"])
        self.assertEqual(summary["outside_latest_count"], 1)
        self.assertEqual(rows[0]["scope"], "outside_latest_observation")

    def test_same_history_cut_not_duplicated(self):
        summary, rows = evidence.combine("123", record(1), record(1), [], same_cut=True)
        self.assertEqual(summary["observed_within_latest"], 1)
        self.assertEqual(len(rows[0]["observations"]), 1)

    def test_conflicting_identity_rejected(self):
        for other in (record(1, rid="999", prior=True), record(1, sha="b"*40, prior=True)):
            with self.subTest(other=other), self.assertRaises(ValueError):
                evidence.combine("123", record(2), None, [other])

    def test_duplicate_and_regression_rejected(self):
        with self.assertRaises(ValueError):
            evidence.combine("123", record(2), None, [record(1, prior=True)]*2)
        with self.assertRaises(ValueError):
            evidence.combine("123", record(1), record(2), [])
        with self.assertRaises(ValueError):
            evidence.combine("123", record(1), None, [], same_cut=True)

    def test_two_different_conclusions_preserved(self):
        _, rows = evidence.combine("123", record(2), record(1, conclusion="failure"),
                                   [record(1, prior=True)])
        self.assertEqual([r["record"]["conclusion"] for r in rows[0]["observations"]],
                         ["failure", "success"])

    def test_physical_line_and_exact_run(self):
        first = "\t".join(record(1, rid="1234")[1])
        second = "\t".join(record(2)[1])
        data = {"runs.tsv": ("#runs-v1\t0\t2\n" + runindex.HEADER +
                              "\n" + first + "\n" + second + "\n").encode("ascii")}
        self.assertEqual(evidence.history_row(data, "123"), (4, record(2)[1]))
        self.assertIsNone(evidence.history_row(data, "12"))

    def test_pagination_bound_and_cursor(self):
        summary, rows = evidence.combine("123", record(4), None, [])
        def page(cursor=None, meta=summary):
            return memory.page("run_evidence", meta, ["123"], lambda offset: iter(rows[offset:]),
                               2, 4096, cursor)
        first = page()
        second = page(first["next"])
        self.assertEqual([x["run_attempt"] for x in second["items"]], [3, 4])
        self.assertIsNone(second["next"])
        self.assertLessEqual(len(memory.encode(first)), 4096)
        with self.assertRaises(ValueError):
            page(first["next"], dict(summary, latest_attempt=5))


if __name__ == "__main__":
    unittest.main()
