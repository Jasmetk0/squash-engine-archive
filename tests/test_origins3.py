"""Private original and derived records use synthetic fixtures only."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import collector
import ledger
import origins3


class Response(io.BytesIO):
    def __init__(self, value, **headers):
        super().__init__(json.dumps(value).encode())
        self.headers = headers


class OriginalEvidence(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.store = ledger.Ledger(self.home)
        self.addCleanup(self.store.close)
        self.api = collector.Client(self.store, 20)
        self.api.net = Mock()
        self.api.authorized = True
        self.enterContext(patch("collector.time.sleep"))

    def put(self, route, family, rows):
        uri = collector.BASE + "/" + route
        raw = json.dumps(rows, indent=1).encode()
        self.store.record(uri=uri, task="fixture:"+route, family=family, route=route, data=raw)
        self.assertEqual(self.store.read(self.store.previous(uri)[0]), raw)

    def test_schedule_is_idempotent_and_attempt_lists_are_targeted(self):
        self.put("actions/runs", "runs", [dict(id=1,run_attempt=1),dict(id=2,run_attempt=3)])
        self.put("issues", "issues", [dict(number=5,comments=1)])
        self.put("pulls/7", "pull_details", [dict(number=7,id=33,review_comments=2)])
        db = self.store.db
        for _ in range(2):
            origins3.schedule(db)
        routes = set(r[0] for r in db.execute("SELECT route FROM queue"))
        self.assertNotIn("actions/runs/1/attempts/1/jobs", routes)
        self.assertIn("actions/runs/1/jobs?filter=all", routes)
        for n in range(1,4):
            self.assertIn(f"actions/runs/2/attempts/{n}/jobs", routes)
        self.assertIn("issues/5/comments", routes)
        self.assertIn("pulls/7/comments", routes)
        self.assertNotIn("pulls/33/comments", routes)
        self.assertEqual(origins3.summary(self.store)["expected_attempts"], 4)
        self.assertEqual(origins3.next_child(db, 1, 0)[1], "attempts")

    def test_unmerged_pointer_does_not_infer_merge(self):
        self.put("pulls/17","pull_details",[dict(id=53,number=17,merged=False,
                 head=dict(sha="c"*40),merge_commit_sha="d"*40)])
        self.put("actions/runs/7/jobs", "jobs", [dict(id=3)])
        info = origins3.materialize(self.store)
        self.assertEqual(info["pull_pointers"],2)
        self.assertEqual(info["jobs_without_step_list"],1)
        merge = self.store.db.execute("""SELECT doc FROM version
            WHERE family='origin_links' AND ident='pull:17:merge_field'""").fetchone()[0]
        self.assertIs(json.loads(merge)["merged"], False)

    def test_interrupted_attempt_jobs_and_missing_attempt_field(self):
        route = "actions/runs/9/attempts/2/jobs"
        second = collector.BASE+"/"+route+"?per_page=100&page=2"
        self.api.net.open.side_effect = [
            Response(dict(jobs=[dict(id=41, steps=[dict(name="prepare", number=1)])]),
                     Link='<'+second+'>; rel="next"'),
            Response(dict(jobs=[dict(id=42, steps=[dict(name="execute", number=1)])]))]
        self.api.scan(route, "jobs", "jobs", "work")
        self.assertEqual(origins3.next_child(self.store.db,1,2), (route,"jobs","jobs"))
        self.api.scan(route, "jobs", "jobs", "work")
        self.assertEqual(self.api.net.open.call_args.args[0].full_url, second)
        self.assertEqual(self.api.net.open.call_args.args[0].method, "GET")
        info = origins3.materialize(self.store)
        self.assertEqual((info["step"], info["jobs"], info["indexed_pages"]), (2,2,2))
        docs = [json.loads(row[0]) for row in self.store.db.execute(
            "SELECT doc FROM version WHERE family='origin_links'")]
        self.assertTrue(all(x["run_id"] == 9 and x["attempt"] == 2 for x in docs))
        self.assertEqual(origins3.materialize(self.store)["indexed_pages"],0)
        self.assertEqual(len(self.store.search("execute")),2)

    def test_versions_preserve_reversion_and_rebuild_from_receipts(self):
        for state in ("success","failure","success"):
            self.put("actions/runs/7/jobs", "jobs", [
                dict(id=14,run_id=7,run_attempt=1,steps=[dict(number=2,name="smoke",conclusion=state)])])
        self.assertEqual(origins3.materialize(self.store)["indexed_pages"],3)
        self.assertEqual(self.store.report()["families"]["origin_links"],
                         dict(records=1,versions=2))
        expected = self.store.report()
        self.assertEqual(ledger.rebuild(self.home), expected)
        self.assertEqual(origins3.materialize(self.store)["indexed_pages"],0)

    def test_derived_page_replay_after_interruption(self):
        self.put("pulls/6/reviews", "reviews", [dict(id=7,state="APPROVED",commit_id="a"*40)])
        self.put("pulls/6/files", "files", [dict(filename="report.csv",sha="b"*40)])
        self.put("issues/comments", "comments", [
            dict(id=4,body="private example",issue_url=collector.BASE+"/issues/6")])
        original = self.store.record
        def fail_second(**event):
            if event["task"] == "origin-links:2":
                raise InterruptedError()
            original(**event)
        with patch.object(self.store,"record",side_effect=fail_second), self.assertRaises(InterruptedError):
            origins3.materialize(self.store)
        result = origins3.materialize(self.store)
        self.assertEqual(result["indexed_pages"],2)
        self.assertNotIn("private", json.dumps(result))
        self.assertEqual(len(self.store.search("item 6")),3)
        self.assertEqual(len(self.store.search("private example")),1)
        self.assertEqual(self.store.seq,6)
        self.assertEqual(ledger.rebuild(self.home),self.store.report())

    def test_actions_and_artifacts_share_only_observed_head(self):
        run = dict(id=12,head_sha="b"*40,run_attempt=2,pull_requests=[dict(number=5)])
        self.put("actions/runs", "runs", [run])
        self.put("actions/artifacts", "artifacts", [dict(id=9,workflow_run=run)])
        self.assertEqual(origins3.materialize(self.store)["artifacts"],1)
        self.assertEqual(len(self.store.search("run 12")),2)
        self.assertEqual(len(self.store.search("b"*40)),2)

    def test_related_across_runs_steps_history_and_paths(self):
        self.put("pulls/5", "pull_details", dict(number=5, id=85, head={"sha":"a"*40},
                                               base={"sha":"b"*40}))
        self.put("pulls/5/files", "files", [
            dict(filename="docs/ARCHITECTURE.md",sha="f"*40),
            dict(filename="benchmarks/w1.json",sha="d"*40),
            dict(filename="tests/test_replay.py",sha="e"*40)])
        self.put("actions/runs", "runs", [dict(id=11,head_sha="a"*40),dict(id=12,head_sha="b"*40)])
        self.put("actions/runs/11/jobs", "jobs", [
            dict(id=14,run_id=11,steps=[dict(number=1,name="check")])])
        origins3.materialize(self.store)
        groups=origins3.related(self.store,5)["groups"]
        self.assertEqual(groups["runs"]["versions"],1)
        self.assertEqual(groups["step"]["items"][0]["job_id"],14)
        hints={tag for row in groups["files"]["items"] for tag in row["path_hints"]}
        self.assertTrue({"architecture","benchmark","tests"} <= hints)
        self.assertEqual(len(origins3.related(self.store,5,1)["groups"]["files"]["items"]),1)
        self.assertEqual(origins3.related(self.store,6)["groups"],{})
