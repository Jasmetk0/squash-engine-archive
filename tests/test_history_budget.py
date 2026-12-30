"""Offline regression for archived runs 51681424628 and 52823642306."""
from pathlib import Path
import tempfile
import unittest

import census
import public
import timeline


class BudgetClient:
    limit = 275
    response_bytes = 0
    stop = False

    def __init__(self, used):
        self.requests = used

    def get(self, path, **params):
        census.check(self.requests < self.limit and not self.stop, 3)
        self.requests += 1
        if path == census.BASE:
            return dict(id=1195215286, full_name=census.REPO, private=False, visibility="public"), ""
        census.check(path == census.BASE + "/actions/runs")
        return dict(total_count=40000, workflow_runs=[]), ""


class HistoryBudget(unittest.TestCase):
    def test_collection_keeps_final_check_inside_limit(self):
        for used, pages in ((232, 41), (233, 40), (271, 2), (200, 48)):
            with self.subTest(used=used), tempfile.TemporaryDirectory() as work:
                client = BudgetClient(used)
                result = public.collect_runs(client, None, Path(work) / "runs.tsv")
                self.assertEqual(result["pages"], pages)
                self.assertEqual(result["failures"], 0)
                self.assertTrue(result["drift"])  # deliberately sparse pages
                self.assertGreater(result["next_page"], 0)
                timeline.verify_source(client)
                self.assertEqual(client.requests, used + pages + 2)
                self.assertLessEqual(client.requests, 275)

    def test_too_little_budget_or_stopped_fails_closed(self):
        for used, stopped in ((272, False), (200, True)):
            client = BudgetClient(used)
            client.stop = stopped
            with self.assertRaises(census.Gap):
                public.collect_runs(client, None, None)
            self.assertEqual(client.requests, used)
