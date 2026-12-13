from email.message import Message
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

class Response(io.BytesIO):
    def __init__(self, value, **headers):
        super().__init__(json.dumps(value).encode())
        self.headers=headers


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.home=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.a=ledger.Ledger(self.home)
        self.addCleanup(self.a.close)
        self.api=c.Client(self.a,30)
        self.api.net=Mock()
        self.api.authorized=True
        self.enterContext(patch("collector.time.sleep"))

    def test_strict_read_only_identity_and_routes(self):
        for url in (c.BASE+"/../settings",c.BASE+".evil",c.BASE+"%2fother",c.BASE+"/x?access_token=X",
                    "https://api.github.com@host/repositories/1195215286/runs"):
            with self.assertRaises(ValueError):
                c.api_uri(url)
        self.api.net.open.return_value=Response(dict(id=3,private=False,visibility="public"))
        with self.assertRaises(ValueError):
            self.api.identify()
        self.assertEqual(self.a.seq,0)
        self.assertEqual(self.api.net.open.call_args.args[0].method,"GET")

    def test_resumption_and_link_validation(self):
        url=c.BASE+"/actions/artifacts?per_page=100&page=2"
        self.api.net.open.side_effect=[
            Response({"artifacts":[dict(id=10)]}, Link='<'+url+'>; rel="next"'),
            Response({"artifacts":[dict(id=11)]})]
        def page():
            return list(self.api.pages("actions/artifacts",key="artifacts",resume=True,max_pages=1))
        self.assertEqual(page(),[dict(id=10)])
        self.assertEqual(self.a.report()["partial"],1)
        self.assertEqual(page(),[dict(id=11)])
        self.assertEqual(self.api.net.open.call_args.args[0].full_url,url)
        self.assertEqual(self.a.report()["partial"],0)
        for link in (c.BASE+"/pulls","https://elsewhere.invalid/data"):
            with self.assertRaises(ValueError):
                c.next_page({"Link":'<'+link+'>; rel="next"'},url)

    def test_conditional_replay(self):
        self.api.net.open.side_effect=[
            Response({"workflow_runs":[dict(id=3)]},ETag='"abc"'),
            HTTPError("x",304,"cached",Message(),io.BytesIO())]
        for _ in range(2):
            self.assertEqual(list(self.api.pages("actions/runs","workflow_runs")),[dict(id=3)])
        self.assertEqual(self.api.net.open.call_args.args[0].get_header("If-none-match"),'"abc"')
        self.assertEqual(self.a.report()["metadata"]["versions"],1)

    def test_signed_redirect_is_single_use_and_token_free(self):
        self.api.token="fixture"
        dest="https://unit.blob.core.windows.net/test?sig=example"
        self.api.net.open.side_effect=[HTTPError("x",302,"",{"Location":dest},io.BytesIO()),Response({})]
        with self.api.open_binary("actions/artifacts/3/zip"):
            pass
        first,second=self.api.net.open.call_args_list
        self.assertTrue(first.args[0].has_header("Authorization"))
        self.assertEqual(second.args[0].full_url,dest)
        self.assertFalse(second.args[0].has_header("Authorization"))
        self.assertEqual(self.a.seq,0)
        for url in ("http://unit.blob.core.windows.net/data",dest.replace(".net/",".net.evil/"),
                    "https://a@unit.blob.core.windows.net/"):
            self.assertFalse(c.signed_host(url))

    def test_secondary_limit_persists(self):
        self.api.net.open.side_effect=HTTPError("x",429,"",{"Retry-After":"120"},io.BytesIO())
        with self.assertRaises(c.Budget):
            self.api.request(c.BASE)
        self.assertGreater(int(self.api.hold.read_text()),time.time()+100)
        with self.assertRaises(c.Budget):
            c.Client(self.a,30).request(c.BASE)
        self.assertEqual(self.api.net.open.call_count,1)

    def test_bounded_work_and_gaps(self):
        self.api.limit=2
        self.api.net.open.side_effect=[Response({"artifacts":[]}),HTTPError("x",404,"",{},io.BytesIO())]
        self.api.work()
        self.assertEqual(self.api.used,2)
        self.assertEqual(self.a.report()["gaps"],1)
        self.assertGreater(self.a.report()["backlog"],0)
