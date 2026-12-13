import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import edits
import ledger


REPO = dict(databaseId=1195215286, nameWithOwner="Jasmetk0/squash-tour-beta", isPrivate=False)


def page(items, total=1, cursor=None, **extra):
    node = {"id": "I_1", "__typename": "Issue", "repository": REPO, "userContentEdits": {
        "totalCount": total, "nodes": items, "pageInfo": {
            "hasNextPage": bool(cursor), "endCursor": cursor}}}
    node.update(extra)
    return json.dumps(dict(data=dict(repository=REPO, node=node)), indent=2).encode()+b"\n"


def entry(key, diff):
    return {"id": key, "diff": diff, "deletedAt": None}


class EditTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = ledger.Ledger(self.root)
        self.addCleanup(lambda: self.store.close())
        self.store.record(uri="seed", route="issues", task="seed", family="issues",
                          data=b'[{"number":1,"node_id":"I_1"}]')

    def visit(self, raw):
        with patch("edits.request", return_value=(200, {}, raw)) as fetch:
            result = edits.collect(self.store, "local-test", 1)
        return result, fetch.call_args.args[-1]

    def test_fixed_read_and_no_redirect(self):
        with patch("edits.http.client.HTTPSConnection") as conn:
            conn.return_value.getresponse.return_value.status = 302
            edits.request("local-test", "I_1", None)
            conn.assert_called_once_with("api.github.com", timeout=30)
            call = conn.return_value.request.call_args
            self.assertEqual(call.args, ("POST", "/graphql"))
            data = json.loads(call.kwargs["body"])
            self.assertEqual(data["query"], edits.QUERY)
            self.assertNotIn("mutation", edits.QUERY.lower())
            self.assertEqual(data["variables"], {"id": "I_1", "after": None})
            self.assertNotIn("local-test", data["query"])

    def test_resume_replay_original_and_versions(self):
        raw = page([entry("E1", "first summary")], 2, "c1")
        stats, cursor = self.visit(raw)
        self.assertIsNone(cursor)
        self.assertEqual(stats["stopped"], 1)
        self.assertEqual(stats["completed"], 0)
        self.assertEqual(self.store.read(ledger.sha(raw)), raw)
        self.store.close()
        ledger.rebuild(self.root, replace=True)
        self.store = ledger.Ledger(self.root)
        stats, cursor = self.visit(page([entry("E2", "second summary")], 2))
        self.assertEqual(cursor, "c1")
        self.assertEqual(stats["completed"], 1)
        self.assertEqual(self.store.report()["families"]["edits"]["records"], 2)
        self.visit(page([entry("E1", "changed summary"), entry("E2", "second summary")], 2))
        self.assertEqual(len(self.store.search("first summary", history=True)), 1)
        self.assertEqual(self.store.search("first summary"), [])
        self.assertEqual(ledger.rebuild(self.root)["families"]["edits"]["versions"], 3)

    def test_redacted_or_forbidden_not_complete(self):
        for raw in [page([entry("E1", None)]), page([None]),
                    page([], userContentEdits=None), page([], 2)]:
            stats, _ = self.visit(raw)
            self.assertEqual(stats["gaps"], 1)
            self.assertGreater(stats["missing"], 0)
        self.assertEqual(self.visit(page([], 0))[0]["gaps"], 0)

    def test_partial_gap_survives_restart(self):
        self.visit(page([None], 2, "first"))
        stats, _ = self.visit(page([entry("E2", "available")], 2))
        self.assertEqual(stats["gaps"], 1)
        self.assertEqual(stats["missing"], 1)

    def test_wrong_target_never_written(self):
        for values in [dict(repository=dict(REPO, databaseId=1)), dict(id="I_OTHER"),
                       dict(repository=dict(REPO, isPrivate=True))]:
            with self.assertRaises(ValueError):
                self.visit(page([], 0, **values))
            self.assertEqual(self.store.seq, 1)

    def test_limits_and_budget(self):
        with patch("edits.request", return_value=(429, {"Retry-After": "100"}, b"")) as fetch:
            self.assertEqual(edits.collect(self.store, "local-test", 0)["requests"], 0)
            self.assertEqual(edits.collect(self.store, "local-test", 2)["stopped"], 1)
            self.assertEqual(edits.collect(self.store, "local-test", 2)["requests"], 0)
            fetch.assert_called_once()
            self.assertEqual(self.store.seq, 1)


if __name__ == "__main__":
    unittest.main()
