import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import conversation_store as cs
import ledger

class VaultConversations(unittest.TestCase):
    def setUp(self):
        self.home=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store=ledger.Ledger(self.home)
        self.addCleanup(self.store.close)

    def put(self,kind,data):
        key="conversations:"+kind+":test"
        self.store.record(uri=key,route=key,task=key,family="conversation_pages",
                          data=json.dumps(dict(data=data)).encode())

    def test_tail_and_deleted_edit_are_safe_to_search(self):
        self.put("pr",dict(repository=dict(pullRequests=dict(nodes=[
            dict(id="PR1",number=123,body="old text",reviewThreads=dict(nodes=[dict(id="T1")]))]))))
        self.put("inline",dict(node=dict(id="T1",comments=dict(nodes=[
            dict(id="C1",body="restart",userContentEdits=dict(nodes=[
                dict(id="E1",deletedAt="known",diff="redacted")]))]))))
        self.assertEqual(cs.index_saved(self.store),2)
        self.assertEqual(cs.index_saved(self.store),0)
        self.assertEqual(self.store.search("restart")[0]["id"],"C1")
        self.assertFalse(self.store.search("redacted"))
        doc=self.store.db.execute("SELECT doc FROM version WHERE ident='C1'").fetchone()[0]
        self.assertEqual(json.loads(doc)["root_number"],123)
        self.assertEqual(ledger.rebuild(self.home)["families"]["conversation_text"]["records"],4)

    def test_versions_and_success_marker(self):
        for body in ["original","revision"]:
            self.put("issue",dict(repository=dict(issues=dict(nodes=[dict(id="I1",number=7,body=body)]))))
        self.assertTrue(cs.due(self.store))
        with patch("discussions.collect",return_value=dict(stopped=0,denied=0,gaps=0)):
            cs.sweep(self.store,"test")
        self.assertFalse(cs.due(self.store))
        self.assertFalse(self.store.search("original"))
        self.assertEqual(len(self.store.search("original",history=True)),1)

    def test_incomplete_is_not_a_daily_success(self):
        with patch("discussions.collect",return_value=dict(stopped=1,denied=0,gaps=3)):
            cs.sweep(self.store,"test")
        self.assertTrue(cs.due(self.store))
        self.assertEqual(self.store.report()["gaps"],1)
