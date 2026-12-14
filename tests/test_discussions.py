import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import discussions as d
import ledger

REPO = dict(databaseId=1195215286, nameWithOwner="Jasmetk0/squash-tour-beta", isPrivate=False)
AT = "2026-02-01T10:00:00Z"


def conn(*rows, cursor=None, total=None):
    return dict(totalCount=len(rows) if total is None else total, nodes=list(rows),
                pageInfo=dict(hasNextPage=bool(cursor), endCursor=cursor))


def item(ident, **kw):
    return dict(id=ident, createdAt=AT, body="PRIVATE", userContentEdits=conn(), **kw)


def response(data, node=False, remaining=500):
    raw = json.dumps({"data": {"rateLimit": {"cost": 2, "remaining": remaining},
                              "node" if node else "repository": data}}, indent=1).encode()
    return 200, {}, raw


class ConversationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "index.tsv"
        self.issue = item("I_1", number=1, state="CLOSED", comments=conn())
        inline = item("C_1", state="SUBMITTED", fullDatabaseId="4100000000")
        thread = dict(id="T_1", isResolved=True, comments=conn(inline))
        self.pr = item("P_1", number=2, state="MERGED", comments=conn(item("A_1")),
                       reviews=conn(item("R_1", state="APPROVED")), reviewThreads=conn(thread))
        self.pr["userContentEdits"] = conn(dict(id="E_1", editedAt=AT, deletedAt=None, diff="PRIVATE"))
        sleep = patch("discussions.time.sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def visit(self, *extra, store=None):
        with patch("discussions.request", side_effect=[
                response(dict(REPO, issues=conn(self.issue))),
                response(dict(REPO, pullRequests=conn(self.pr))), *extra]) as fetch:
            result = d.collect("synthetic", self.path, store)
            return result, fetch

    def test_projection(self):
        result, fetch = self.visit()
        self.assertEqual(result["gaps"], 0)
        self.assertEqual(result["cost"], 4)
        for key in d.KINDS.values():
            self.assertEqual(result[key], 1)
            self.assertEqual(result[key+"_expected"], 1)
        data = self.path.read_text()
        self.assertNotIn("PRIVATE", data)
        self.assertNotIn("P_1", data)
        self.assertIn("4100000000", data)
        self.assertIn("APPROVED", data)
        self.assertFalse(fetch.call_args.args[-1]["private"])
        with self.assertRaises(ValueError):
            d.collect("synthetic", self.path)

    def test_nested_tails_and_private_replay(self):
        self.pr["comments"] = conn(item("A_1"), cursor="opaque", total=2)
        tail = response(dict(id="P_1", repository=REPO, comments=conn(item("A_2"), total=2)), True)
        with_store = ledger.Ledger(self.path.parent)
        try:
            stats, fetch = self.visit(tail, store=with_store)
            self.assertEqual(stats["gaps"], 0)
            self.assertEqual(stats["comments"], 2)
            self.assertEqual(fetch.call_args.args[-1], dict(id="P_1", after="opaque", private=True))
            self.assertEqual(with_store.read(ledger.sha(tail[2])), tail[2])
            self.assertEqual(ledger.rebuild(self.path.parent)["metadata"]["pages"], 3)
        finally:
            with_store.close()

    def test_reject_unsafe_and_unpublished_fields(self):
        self.issue["state"] = "OPEN\tPRIVATE"
        self.pr["reviews"] = conn(item("R_2", state="PENDING"))
        self.pr["comments"] = conn(item("A_4", fullDatabaseId="=PRIVATE"))
        self.pr["userContentEdits"] = None
        stats, _ = self.visit()
        self.assertGreater(stats["gaps"], 0)
        self.assertEqual(stats["unknown_edits"], 1)
        self.assertNotIn("PRIVATE", self.path.read_text())
        self.assertNotIn("PENDING", self.path.read_text())

    def test_stops_on_points(self):
        with patch("discussions.request", return_value=response(dict(REPO, issues=conn(self.issue)),
                                                                  remaining=1)):
            stats = d.collect("synthetic", self.path)
        self.assertEqual(stats["requests"], 1)
        self.assertEqual(stats["stopped"], 1)
        self.assertGreater(stats["gaps"], 0)

    def test_wrong_repository_writes_nothing(self):
        with patch("discussions.request", return_value=response(dict(REPO, databaseId=1))):
            self.assertGreater(d.collect("synthetic", self.path)["gaps"], 0)
        self.assertFalse(self.path.exists())

    def test_query_is_bounded_and_read_only(self):
        for kind, parent in [("pr", None), ("issue", None), ("edit","review"), ("inline","thread")]:
            query = d.query(kind, parent)
            self.assertTrue(query.startswith("query "))
            self.assertNotIn("mutation", query)
            self.assertEqual(query.count("{"), query.count("}"))
            self.assertIn("after:$after", query)
            self.assertIn("databaseId", query)


if __name__ == "__main__":
    unittest.main()
