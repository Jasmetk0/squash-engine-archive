"""Synthetic public projections, no Git or network."""
from datetime import date
import unittest

import engineering_periods as periods
import project_memory as memory


def daily(stamp, **changes):
    values = dict.fromkeys(memory.TABLES["daily"][1].split(), "0")
    values.update(date=stamp, **changes)
    return "\t".join(map(str, values.values()))


def report(stamp, ordinal, operation="save", metric="wall"):
    seconds = (date.fromisoformat(stamp) - date(1970, 1, 1)).days * 86400
    return "\t".join(["a" * 40, str(seconds), "b" * 40, "1", str(ordinal),
                      operation, metric, "1.5", "s", "0", "0"])


class Example:
    rows = memory.Snapshot.rows

    def __init__(self):
        self.sources = {name: dict(snapshot="c" * 40, observed_at="2025-01-02T03:04:05Z",
                                   file=name + ".tsv") for name in ("daily", "benchmarks", "reports")}
        self.data = {
            "daily": [daily("2024-12-29", commits=3, merges=1, prs_merged=2),
                      daily("2024-12-30", commits=2, buuk_commits=1, code_additions=6),
                      daily("2024-12-31", commits=1, merges=1, buuk_commits=1, buuk_merges=1),
                      daily("2025-01-01", commits=4, prs_merged=3)],
            "reports": ["\t".join(["a"*40, "1735516800", "b"*40, "md", "indexed", "80", "3", "0"])],
            "benchmarks": [report("2024-12-30", 1), report("2024-12-30", 2),
                           report("2024-12-30", 3, "unspecified", "replay")],
        }


class PeriodTests(unittest.TestCase):
    def setUp(self):
        self.snap = Example()

    def query(self, **args):
        return periods.query(snapshot=self.snap, **args)

    def test_calendar_and_iso_year(self):
        months = self.query()["items"]
        self.assertEqual([x["period"] for x in months], ["2024-12", "2025-01"])
        weeks = self.query(group="week")["items"]
        self.assertEqual([x["period"] for x in weeks], ["2024-W52", "2025-W01"])
        self.assertEqual(weeks[1]["end"], "2025-01-01")
        self.assertEqual(weeks[1]["project"]["non_merge_commits"], 6)
        self.assertEqual(weeks[1]["project"]["formal_pr_merges"], 3)
        self.assertEqual(weeks[1]["project"]["reachable_from_buuk_at_capture"], 2)

    def test_inclusive_interval_keeps_distinct_clocks(self):
        item, = self.query(group="interval", since="2024-12-29", until="2024-12-30")["items"]
        totals = item["project"]
        self.assertEqual(totals["non_merge_commits"], 4)
        self.assertEqual(totals["git_merges"], 1)
        self.assertEqual(totals["formal_pr_merges"], 2)
        self.assertEqual(totals["reachable_from_buuk_at_capture"], 1)
        self.assertEqual(totals["code_added"], 6)
        self.assertTrue(item["daily_url"].endswith("/daily.tsv#L2-L3"))
        self.assertEqual(item["verified_benefit"], "not_assessed")
        self.assertEqual(item["importance"], "not_rated")

    def test_metric_scope_is_not_a_project_filter(self):
        saved, empty = self.query(subsystem="save")["items"]
        replay = self.query(subsystem="replay")["items"][0]
        self.assertEqual(saved["project"], replay["project"])
        self.assertEqual(saved["report_evidence"]["measurements"], 2)
        self.assertEqual(saved["report_evidence"]["distinct_blobs"], 1)
        self.assertEqual(replay["report_evidence"]["measurements"], 1)
        self.assertTrue(replay["report_evidence"]["example"]["url"].endswith("#L4"))
        self.assertIsNone(empty["report_evidence"]["example"])

    def test_clipping_is_explicit(self):
        result = self.query(until="2024-01-01")
        self.assertTrue(result["evidence"]["coverage"]["clipped"])
        self.assertEqual(result["items"], [])
        self.assertTrue(self.query(since="2024-01-01")["evidence"]["coverage"]["clipped"])

    def test_cursor_binds_scope_and_output_budget(self):
        first = self.query(limit=1, budget=2048)
        self.assertLessEqual(len(memory.encode(first)), 2048)
        self.assertTrue(first["next"])
        self.assertEqual(self.query(cursor=first["next"])["items"], self.query()["items"][1:])
        with self.assertRaises(ValueError):
            self.query(cursor=first["next"], subsystem="save")
        with self.assertRaises(ValueError):
            self.query(budget=512)

    def test_reject_invalid_filters(self):
        for args in (dict(group="hour"), dict(subsystem="arbitrary"),
                     dict(since="2025-01-01", until="2024-12-30"), dict(since="2025-02-29")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.query(**args)

    def test_reject_gaps_duplicates_and_invalid_rows(self):
        self.snap.data["daily"].pop(1)
        with self.assertRaises(ValueError):
            self.query()
        self.snap = Example()
        self.snap.data["benchmarks"].append(self.snap.data["benchmarks"][0])
        with self.assertRaises(ValueError):
            self.query()
        self.snap.data["benchmarks"][-1] = report("2024-12-30", 4, "untrusted")
        with self.assertRaises(ValueError):
            self.query(subsystem="save")

    def test_reject_impossible_subset_or_mixed_revision(self):
        self.snap.data["daily"][0] = daily("2024-12-29", commits=2, merges=2, buuk_commits=1)
        with self.assertRaises(ValueError):
            self.query()
        self.snap = Example()
        self.snap.sources["daily"]["snapshot"] = "d" * 40
        with self.assertRaises(ValueError):
            self.query()
