import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import ledger


class Pages(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.a = ledger.Ledger(self.root)
        self.addCleanup(self.a.close)

    def put(self, text="Říjen", **kw):
        raw = json.dumps([dict(id=4,number=7,title=text,created_at="2026-10-15T00:00:00Z")],
                         ensure_ascii=False, indent=4).encode()
        self.a.record(uri="/issues",route="issues",family="issues",task="work:issues",data=raw,**kw)
        return raw

    def test_exact_bytes_reversion_fts_and_full_rebuild(self):
        raw = self.put()
        self.put("change")
        self.assertEqual(self.a.search("říjen"), [])
        self.assertEqual(len(self.a.search("říjen",history=True)),1)
        self.put()
        self.put(status=304)
        self.assertEqual(self.a.read(self.a.previous("/issues")[0]),raw)
        self.assertEqual(self.a.report()["families"]["issues"],dict(records=1,versions=2))
        self.assertEqual(self.a.report()["months"]["2026-10"]["issues"],1)
        self.assertEqual(self.a.search("rijen")[0]["id"],"7")
        self.assertEqual(ledger.rebuild(self.root),self.a.report())
        result = self.a.report()
        self.a.close()
        self.a.path.unlink()
        self.assertEqual(ledger.rebuild(self.root,True),result)

    def test_kill_after_receipt(self):
        with patch.object(self.a,"apply",side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                self.put()
        self.a.close()
        other = ledger.Ledger(self.root)
        self.addCleanup(other.close)
        self.assertEqual(other.seq,1)
        self.assertEqual(len(other.search("Říjen")),1)

    def test_corruption_and_deleted_tail(self):
        self.put()
        path = self.a.blob(self.a.previous("/issues")[0])
        old = path.read_bytes()
        path.write_bytes(b"bad")
        with self.assertRaises(OSError):
            ledger.rebuild(self.root)
        path.write_bytes(old)
        next(self.a.journal.iterdir()).unlink()
        with self.assertRaises(ValueError):
            ledger.rebuild(self.root)

    def test_error_does_not_advance_cursor_or_delete(self):
        self.put(next_uri="p2")
        self.a.record(uri="p2",route="issues",family="issues",task="work:issues",status=403)
        self.assertEqual(self.a.report()["gaps"],1)
        self.assertEqual(self.a.report()["partial"],1)
        self.assertEqual(len(self.a.search("Říjen")),1)

    def test_pr_link_not_double_counted(self):
        for family, data in [("issues",b'[{"id":2,"number":1,"pull_request":{}}]'),
                             ("pulls",b'[{"id":3,"number":1,"title":"Speed"}]')]:
            self.a.record(uri=family,route=family,family=family,task=family,data=data)
        self.assertNotIn("issues",self.a.report()["families"])
        self.assertEqual(self.a.report()["backlog"],6)
        self.assertEqual(len(self.a.search("speed")),1)
