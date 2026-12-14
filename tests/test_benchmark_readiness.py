import unittest

import benchmark_readiness as readiness


BLOB = "a"*40
COMMIT = "b"*40


def report(n, *, blob=BLOB, fmt="md", status=None):
    return dict(commit_sha=COMMIT, committer_unix="1234", blob_sha=blob, format=fmt,
                status=status or ("indexed" if n else "unparsed"),
                bytes="200", measurements=str(n), invalid="0")


def metric(name="wall", ordinal=1, **overrides):
    row = dict(commit_sha=COMMIT, committer_unix="1234", blob_sha=BLOB, line="5",
               ordinal=str(ordinal), operation="save", metric=name, value="10",
               unit="s", players="256", week="16")
    return dict(row, **overrides)


def audit(*rows, fmt="md"):
    return readiness.summarize([report(len(rows), fmt=fmt)], rows)


class BenchmarkReadinessTests(unittest.TestCase):
    def test_complete_context_does_not_prove_comparability(self):
        result = audit(metric())
        self.assertEqual(result["complete_public_scenario"], 1)
        self.assertEqual(result["automatically_comparable_measurements"], 0)

    def test_overlapping_missing_context_counts(self):
        result = audit(metric(players="0", week="0"), metric(ordinal=2, operation="unspecified", week="0"))
        self.assertEqual(result["missing_public_context"], {"operation":1,"players":1,"week":2})
        self.assertEqual(result["public_context_patterns"], {"operation+week":1,"players+week":1})

    def test_same_markdown_row_is_candidate_only(self):
        result = audit(metric("before_duration"),metric("after_duration",2))
        self.assertEqual(result["markdown_arm_group_states"], {"same_public_scenario":1})
        self.assertEqual(result["automatically_comparable_measurements"], 0)

    def test_no_pair_across_rows_or_cold_warm(self):
        for other in (metric("after_duration",2,line="6"),metric("after_warm_duration",2)):
            result = audit(metric("before_duration"),other)
            self.assertEqual(result["markdown_arm_group_states"], {"missing_arm":2})

    def test_no_pair_on_json_document(self):
        result = audit(metric("a_wall"),metric("b_wall",2),fmt="json")
        self.assertEqual(result["markdown_explicit_arm_groups"],0)
        self.assertEqual(result["non_markdown_arm_measurements"],2)

    def test_mismatch_and_ambiguity_classified(self):
        first = metric("before_duration")
        for extra, label in (([metric("after_duration",2,unit="ms")],"different_unit"),
                             ([metric("after_duration",2,players="1040")],"different_scenario"),
                             ([metric("after_duration",2),metric("after_duration",3)],"ambiguous_arm")):
            with self.subTest(label=label):
                self.assertEqual(audit(first,*extra)["markdown_arm_group_states"],{label:1})

    def test_unknown_scenario_not_ready(self):
        result = audit(metric("baseline_duration",week="0"),
                       metric("candidate_duration",2,week="0"))
        self.assertEqual(result["markdown_arm_group_states"],{"incomplete_scenario":1})

    def test_catalog_formats_and_unparsed_retained(self):
        result = readiness.summarize([report(1),report(0,blob="c"*40,fmt="jsonl")],[metric()])
        self.assertEqual(result["catalog_reports"],2)
        self.assertEqual(result["reports_with_measurements"],1)
        self.assertEqual(result["formats"]["jsonl"]["status_unparsed"],1)

    def test_reject_duplicate_and_unlinked_locators(self):
        for rows in ([metric(),metric()], [metric(blob_sha="d"*40)], [metric(commit_sha="e"*40)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                audit(*rows)

    def test_reject_catalog_count_or_status_mismatch(self):
        for cat in ([report(2)],[report(1,status="unparsed")],[report(1),report(1)]):
            with self.subTest(cat=cat), self.assertRaises(ValueError):
                readiness.summarize(cat,[metric()])

    def test_unsafe_metric_not_echoed(self):
        with self.assertRaises(ValueError):
            audit(metric("raw arbitrary text"))

    def test_empty_population(self):
        result = readiness.summarize([],[])
        self.assertEqual(result["measurements"],0)
        self.assertEqual(result["markdown_arm_group_states"],{})


if __name__ == "__main__":
    unittest.main()
