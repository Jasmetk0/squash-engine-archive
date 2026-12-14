import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import census
import full_runs
import runindex


class Fixture:
    stop=False
    def __init__(self):
        self.requests=self.response_bytes=0

    def get(self,path,**query):
        self.requests+=1
        source=dict(id=1195215286,private=False,visibility="public",full_name=census.REPO)
        if path==census.BASE:
            return source,""
        assert path==census.BASE+"/actions/runs"
        n=203 if self.requests>=3 else 201
        low=(query["page"]-1)*100
        return dict(total_count=n,workflow_runs=[dict(id=n-i,workflow_id=1,run_attempt=1,
            created_at="2026-03-29T11:41:36Z",updated_at="2026-03-29T12:15:00Z",
            status="completed",conclusion="success",head_sha="1"*40,
            title="private data",repository=source) for i in range(low,min(low+100,n))]),""


class FullRuns(unittest.TestCase):
    def test_moving_head_prior_only_and_no_content(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        old=root/"prior"
        old.write_bytes(("#runs-v1\t0\t1\n"+runindex.HEADER+"\n"+
           "400\t1\t1\t2026-03-01T10:00:00Z\t2026-03-01T11:00:00Z\tcompleted\tsuccess\t"+"2"*40+"\n").encode())
        stats=full_runs.snapshot(Fixture(),old,root/"new")
        self.assertEqual(stats["observed"],203)
        self.assertEqual(stats["prior_only"],1)
        self.assertEqual(stats["count_reconciled"],1)
        self.assertEqual(stats["row_count"],204)
        self.assertNotIn("private",(root/"new").read_text())

    def test_limit_fails_before_publication(self):
        f=Fixture()
        f.stop=True
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        with patch.object(f,"get",side_effect=census.Gap(429)):
            with self.assertRaises(census.Gap):
                full_runs.snapshot(f,None,root/"no")
        self.assertFalse((root/"no").exists())
