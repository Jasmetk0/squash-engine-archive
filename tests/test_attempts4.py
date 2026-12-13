import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import attempt_index as attempts
import census
import runindex

STAMP="2026-03-29T11:41:36Z"


def record(n, rid=17):
    return dict(id=rid,workflow_id=3,run_attempt=n,created_at=STAMP,updated_at=STAMP,
                status="completed",conclusion="failure",head_sha="b"*40,
                name="do not publish",actor={"login":"not public here"})


class PriorAttempts(unittest.TestCase):
    def setUp(self):
        self.current = {17:runindex._project(record(4))}

    def test_skip_existing_and_replay_missing(self):
        client=Mock()
        client.get.side_effect=[(record(1),None),census.Gap(404),(record(3),None)]
        rows,metrics=attempts.reconcile(self.current,{},client,STAMP)
        self.assertEqual((len(rows),metrics["unresolved"]),(2,1))
        client.get.side_effect=[(record(2),None)]
        complete,state=attempts.reconcile(self.current,rows,client,STAMP)
        self.assertEqual((state["expected"],state["unresolved"]),(3,0))
        result,_=attempts.reconcile(self.current,complete,client,STAMP)
        self.assertEqual(client.get.call_count,4)
        self.assertEqual(result,complete)
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))/"new"
        attempts.export(root,complete,state)
        text=(root/"attempts.tsv").read_text()
        self.assertNotIn("do not publish",text)
        self.assertNotIn("not public",text)
        self.assertEqual(attempts.decode(text.splitlines()[1:]),complete)

    def test_budget_and_previous_only(self):
        client=Mock()
        client.get.side_effect=[census.Gap(429),(record(2),None)]
        rows,m=attempts.reconcile(self.current,{},client,STAMP)
        self.assertFalse(rows)
        rows,m=attempts.reconcile(self.current,rows,client,STAMP,budget=1,cursor=m["cursor"])
        self.assertIn((17,2),rows)
        older,stats=attempts.reconcile({},rows,client,STAMP)
        self.assertEqual((older,stats["prior_only"]),(rows,1))

    def test_reject_foreign_id_and_arbitrary_fields(self):
        client=Mock()
        client.get.return_value=(record(1,18),None)
        with self.assertRaises(ValueError):
            attempts.reconcile(self.current,{},client,STAMP)
        raw="\t".join((*self.current[17],STAMP))
        with self.assertRaises(ValueError):
            attempts.decode([raw,raw])
        with self.assertRaises(census.Gap):
            attempts.decode([raw.replace("failure","not-a-status")])
