"""Synthetic pages only. No credentials or live requests."""
from pathlib import Path
import tempfile
import unittest

from census import BASE, REPO, Gap
from runindex import collect


class Pages:
    def __init__(self, total=510):
        self.total = total
        self.requests = 7
        self.response_bytes = 99
        self.calls = []
        self.overrides = {}
        self.failure = None
        self.source = dict(id=1195215286, full_name=REPO, private=False, visibility="public")

    def get(self, route, **params):
        self.requests += 1
        self.response_bytes += 50
        if route == BASE:
            return self.source, ""
        if route != BASE + "/actions/runs" or params != {"page": params["page"], "per_page": 100}:
            raise AssertionError
        page = params["page"]
        self.calls.append(page)
        if page == self.failure:
            raise Gap(503)
        rows = []
        first = self.total - (page - 1) * 100
        for key in range(first, max(0, first - 100), -1):
            row = dict(id=key, workflow_id=88, run_attempt=1,
                       created_at="2026-01-01T10:00:00Z", updated_at="2026-01-01T11:00:00Z",
                       head_sha="f" * 40, status="completed", conclusion="success",
                       title="SECRET", actor={"name": "SECRET"}, repository=self.source)
            row.update(self.overrides.get(key, {}))
            rows.append(row)
        return {"total_count": self.total, "workflow_runs": rows}, ""


class IndexTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a, self.b, self.c = (Path(tmp.name, key) for key in "abc")

    def test_head_then_oldest_and_resumption(self):
        client = Pages()
        first = collect(client, None, self.a, 3)
        self.assertEqual(client.calls, [1, 6, 5])
        self.assertEqual((first["total"], first["row_count"], first["next_page"]), (510, 210, 4))
        self.assertEqual((first["requests"], first["response_bytes"]), (4, 200))
        self.assertTrue(all(type(v) is int for v in first.values()))
        client.calls.clear()
        second = collect(client, self.a, self.b, 4)
        self.assertEqual(client.calls, [1, 4, 3, 2])
        self.assertEqual((second["row_count"], second["previously_seen"]), (510, 210))
        self.assertEqual((second["unknown_min"], second["next_page"]), (0, 0))
        client.calls.clear()
        collect(client, self.b, self.c, 2)
        self.assertEqual(client.calls, [1, 6])

    def test_change_and_deletion_do_not_drop_history(self):
        client = Pages(4)
        client.overrides[2] = {"status": "in_progress", "conclusion": None}
        collect(client, None, self.a)
        client.overrides[2] = {"run_attempt": 2, "conclusion": "cancelled"}
        client.total = 3
        stats = collect(client, self.a, self.b)
        self.assertEqual((stats["changed"], stats["row_count"], stats["observed"]), (1, 4, 3))
        self.assertIn("in_progress", self.a.read_text())
        self.assertIn("cancelled", self.b.read_text())
        client.overrides.clear()
        self.assertEqual(collect(client, self.b, self.c)["stale"], 1)
        self.assertIn("cancelled", self.c.read_text())

    def test_failed_page_retried(self):
        client = Pages()
        client.failure = 5
        result = collect(client, None, self.a, 4)
        self.assertEqual((result["failures"], result["error_code"], result["next_page"]), (1, 503, 5))
        client.failure = None
        client.calls.clear()
        collect(client, self.a, self.b, 4)
        self.assertEqual(client.calls, [1, 5, 4, 3])

    def test_never_copy_free_text_or_untrusted_previous_rows(self):
        client = Pages(2)
        client.overrides[1] = {"status": "SECRET\nprivate", "conclusion": "=SECRET()"}
        stats = collect(client, None, self.a)
        self.assertEqual(stats["unknown_enums"], 1)
        self.assertNotIn("SECRET", self.a.read_text())
        self.a.write_text(self.a.read_text().replace("unknown", "SECRET"), newline="\n")
        with self.assertRaises(Gap):
            collect(client, self.a, self.b)
        self.assertFalse(self.b.exists())

    def test_visibility_sha_and_numeric_guards(self):
        for change in ({"repository": {"id": 0}}, {"head_sha": "f" * 40 + "\n"},
                       {"id": True}, {"created_at": "2026-01-01T00:00:00Z\tSECRET"}):
            client = Pages(1)
            client.overrides[1] = change
            with self.assertRaises(Gap):
                collect(client, None, self.a)
            self.assertFalse(self.a.exists())
        client.source["private"] = True
        with self.assertRaises(Gap):
            collect(client, None, self.a)

    def test_empty_and_no_overwrite(self):
        client = Pages(0)
        self.assertEqual(collect(client, None, self.a)["row_count"], 0)
        with self.assertRaises(FileExistsError):
            collect(client, None, self.a)
