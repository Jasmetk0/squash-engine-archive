"""Synthetic only. Verify durable cursors, byte reuse, retry and isolation."""
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import collector as c
import ledger
import origins3


class Response(io.BytesIO):
    def __init__(self, value, **headers):
        super().__init__(json.dumps(value).encode())
        self.headers = headers


class Metadata4(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch("collector.time.sleep"))
        self.restart()

    def restart(self):
        self.store = ledger.Ledger(self.home)
        self.addCleanup(self.store.close)
        self.api = c.Client(self.store, 20, "synthetic")
        self.api.net = Mock()
        self.api.authorized = True

    def send(self, *responses):
        self.api.net.open.side_effect = list(responses)

    def test_signed_range_keeps_authorization_separate(self):
        asset = "https://unit.blob.core.windows.net/test?sig=example"
        self.send(HTTPError("x",302,"",{"Location":asset},io.BytesIO()), Response({}))
        with self.api.open_binary_range("actions/artifacts/3/zip", 4096):
            pass
        origin, redirected = [a.args[0] for a in self.api.net.open.call_args_list]
        self.assertTrue(origin.has_header("Authorization"))
        self.assertFalse(origin.has_header("Range"))
        self.assertFalse(redirected.has_header("Authorization"))
        self.assertEqual(redirected.get_header("Range"), "bytes=4096-")
        self.assertEqual(redirected.get_header("Accept-encoding"), "identity")
        self.assertEqual(self.store.seq, 0)
        for offset in (True, -7, 0, "4"):
            with self.assertRaises(ValueError):
                self.api.open_binary_range("actions/artifacts/3/zip", offset)
        with self.assertRaises(ValueError):
            self.api.open_binary_range("unknown/3", 3)
        self.assertEqual(self.api.net.open.call_count, 2)

    def test_shifted_page_across_restart_repairs_without_deleting_old_ids(self):
        route = "actions/artifacts"
        second = c.BASE + "/" + route + "?per_page=100&page=2"
        head = Response(dict(artifacts=[dict(id=11), dict(id=10)], total_count=3),
                        Link=f'<{second}>; rel="next"')
        self.send(head)
        self.api.scan(route, "artifacts", "artifacts", "work")
        self.store.close()
        self.restart()
        self.send(Response(dict(artifacts=[dict(id=10), dict(id=9)], total_count=4)))
        self.api.scan(route, "artifacts", "artifacts", "work")
        self.assertEqual(self.api.net.open.call_args.args[0].full_url, second)
        self.assertEqual(self.store.report()["pagination"],
                         dict(tracked=1, finished=1, drift=1, total_changed=1))
        due, = self.store.db.execute("SELECT due FROM queue WHERE route=?", (route,)).fetchone()
        self.assertTrue(time.time()+500 < due < time.time()+700)
        self.assertEqual(ledger.rebuild(self.home)["pagination"], self.store.report()["pagination"])
        self.send(Response(dict(artifacts=[dict(id=12), dict(id=11)], total_count=2)))
        self.api.scan(route, "artifacts", "artifacts", "work")
        self.assertEqual(self.store.report()["pagination"]["drift"], 0)
        self.assertEqual(self.store.report()["families"]["artifacts"]["records"], 4)

    def test_duplicate_with_unchanged_total_detected(self):
        self.send(Response(dict(workflow_runs=[dict(id=2),dict(id=2)],total_count=2)))
        self.api.scan("actions/runs","runs","workflow_runs","work")
        self.assertEqual(self.store.report()["pagination"]["drift"],1)
        self.assertEqual(self.store.report()["pagination"]["total_changed"],0)
        self.assertEqual(self.store.report()["families"]["runs"]["versions"],1)

    def test_full_terminal_page_rechecks_link_even_with_cached_etag(self):
        rows = [dict(id=i) for i in range(1,101)]
        nxt = c.BASE+"/actions/artifacts?per_page=100&page=2"
        self.send(Response(dict(artifacts=rows,total_count=100), ETag='"old"'),
                  Response(dict(artifacts=rows,total_count=101), ETag='"old"', Link=f'<{nxt}>; rel="next"'))
        for _ in range(2):
            self.api.scan("actions/artifacts","artifacts","artifacts","work")
        self.assertFalse(self.api.net.open.call_args.args[0].has_header("If-none-match"))
        self.assertEqual(self.store.report()["partial"],1)

    def test_retry_after_disconnect_and_conditional_replay(self):
        nxt = c.BASE+"/actions/artifacts?per_page=100&page=2"
        route = "actions/artifacts"
        body = dict(artifacts=[dict(id=1)], total_count=2)
        self.send(Response(body, ETag='"first"', Link=f'<{nxt}>; rel="next"'),
                  ConnectionResetError(), Response(dict(artifacts=[dict(id=2)], total_count=2)),
                  HTTPError("x",304,"cached",{"ETag":'"updated"'},io.BytesIO()))
        self.api.scan(route,"artifacts","artifacts","work")
        with self.assertRaises(c.Budget):
            self.api.scan(route,"artifacts","artifacts","work")
        self.assertEqual(self.store.report()["gaps"],1)
        self.assertTrue(self.api.hold.exists())
        self.api.hold.unlink()
        self.api.scan(route,"artifacts","artifacts","work")
        self.assertEqual(self.api.net.open.call_args.args[0].full_url, nxt)
        self.assertEqual(self.store.report()["gaps"],0)
        used = self.api.received
        self.api.scan(route,"artifacts","artifacts","work")
        self.assertEqual(self.api.received,used)
        self.assertEqual(self.api.net.open.call_args.args[0].get_header("If-none-match"),'"first"')
        self.assertEqual(self.store.previous(c.BASE+"/"+route+"?per_page=100")[1], '"updated"')
        self.assertEqual(self.store.report()["partial"],1)
        self.assertEqual(ledger.rebuild(self.home)["pagination"],self.store.report()["pagination"])

    def test_single_slot_does_not_starve_detail_work(self):
        self.api.limit=1
        self.send(Response(dict(artifacts=[])))
        self.api.refresh()
        self.assertEqual(self.api.used,0)
        self.api.work()
        self.store.record(uri="events",route="events",family="runs",task="synthetic",data=b'[{"id":7}]')
        self.store.close()
        self.restart()
        self.api.limit=1
        self.send(Response(dict(jobs=[],total_count=0)))
        self.api.work()
        self.assertIn("/actions/runs/7/jobs",self.api.net.open.call_args.args[0].full_url)
        self.assertEqual(self.api.used,1)

    def test_new_routes_and_singleton_versions(self):
        kinds = {"run_approvals","deployment_statuses","reactions","review_comments"}
        for family, route in (("deployments","deployments"),("releases","releases"),
                              ("reviews","pulls/8/reviews"),("runs","actions/runs")):
            self.store.record(uri=c.BASE+"/"+route,family=family,task="x",route=route,
                              data=b'[{"id":3}]')
        origins3.schedule(self.store.db)
        routes = dict(self.store.db.execute("SELECT family,route FROM queue"))
        self.assertTrue(kinds <= routes.keys())
        self.assertEqual(routes["review_comments"],"pulls/8/reviews/3/comments")
        self.assertEqual(routes["run_approvals"],"actions/runs/3/approvals")
        self.send(Response({"Python":1}),Response({"Python":2}))
        for _ in range(2):
            self.api.scan("languages","languages","","work")
        self.assertEqual(self.api.net.open.call_args.args[0].full_url,c.BASE+"/languages")
        self.assertEqual(self.store.report()["families"]["languages"],dict(records=1,versions=2))

    def test_hot_page_reused_across_work_and_rescue_lanes(self):
        route = "actions/artifacts"
        nxt = c.BASE + "/actions/artifacts?per_page=100&page=2"
        self.send(Response(dict(artifacts=[dict(id=11)], total_count=2),
                           Link=f'<{nxt}>; rel="next"', ETag='"cached"'))
        for lane in ("hot", "rescue", "work"):
            # No token-based override for this single-page fixture.
            self.api.token = None
            self.api.scan(route, "artifacts", "artifacts", lane)
        self.assertEqual((self.api.used, self.api.reused), (1, 2))
        self.assertEqual(self.store.report()["families"]["artifacts"]["versions"],1)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM cursor WHERE next=?",(nxt,)).fetchone()[0],3)
        self.assertEqual(ledger.rebuild(self.home)["pagination"],self.store.report()["pagination"])

    def test_pagination_rejects_changed_filter_or_duplicate_controls(self):
        origin = c.BASE + "/actions/runs/4/jobs?filter=all&per_page=100"
        for query in ("filter=latest", "filter=all&page=2&page=4", "per_page=5"):
            with self.assertRaises(ValueError):
                c.next_page({"Link":'<'+origin.split("?")[0]+"?"+query+'>; rel="next"'}, origin)

    def test_bad_payload_cannot_poison_next_replay(self):
        for body in (b'[{"id":"bad"}]', b'[{"id":7,"run_attempt":"invalid"}]', b'[{"id":7,"x":NaN}]'):
            with self.assertRaises(ValueError):
                self.store.record(uri="runs", family="runs", route="runs", task="x", data=body)
        self.assertEqual(list(self.store.journal.iterdir()), [])
        self.store.record(uri="runs", family="runs", route="runs", task="x", data=b'[{"id":1}]')
        self.assertEqual(ledger.rebuild(self.home)["metadata"]["records"],1)
