"""Synthetic only. No credentials, real payloads or remote requests."""
from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import history_targets
import ledger
import rescue
import urgent


def row(i=1, body=b"abcdefgh", day=2, historical=False):
    return dict(id=i, size_in_bytes=len(body), expired=False,
                digest="sha256:" + hashlib.sha256(body).hexdigest(),
                expires_at=f"2027-01-{day:02d}T00:00:00Z",
                workflow_run=dict(id=42, head_sha=history_targets.TIPS[0] if historical else "0"*40))


class Client:
    def __init__(self):
        self.body = b"abcdefgh"
        self.rows = [row()]
        self.calls = []
        self.mode = "normal"

    def pages(self, route, **kwargs):
        return iter(self.rows if route == "actions/artifacts" else ())

    def open_binary(self, route):
        self.calls.append((route,0))
        data = self.body if self.mode != "short" else self.body[:3]
        response = io.BytesIO(data)
        response.status = 200
        response.headers = {"Content-Length":str(len(self.body))}
        return response

    def open_binary_range(self, route, offset):
        self.calls.append((route,offset))
        if self.mode == "ignore":
            return io.BytesIO(self.body)
        response = io.BytesIO(self.body[offset:])
        response.status = 206
        response.headers = {"Content-Range": f"bytes {offset}-7/8" if self.mode != "bad" else "bytes 0-7/8"}
        return response


class Recovery(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.base / "private"
        self.root.mkdir()
        self.api = Client()
        self.enterContext(patch("rescue._available", return_value=2**34))

    def record(self, root, rows):
        with closing(ledger.Ledger(root)) as db:
            db.record(uri="synthetic", family="artifacts", task="fixture",
                      route="actions/artifacts", data=json.dumps(rows).encode())

    def test_partial_never_counted_and_restarts_from_disk(self):
        first = rescue.run(self.root,self.api,4)
        self.assertEqual((first["bytes"],first["unverified_partial_bytes"]), (0,3))
        self.assertEqual(rescue.verify(self.root)["objects"],0)
        second = rescue.run(self.root,self.api,5)
        self.assertEqual((second["transferred_bytes"],second["bytes"]), (5,8))
        self.assertEqual([offset for route,offset in self.api.calls],[0,3])
        self.assertEqual(rescue.verify(self.root)["unverified_partial_bytes"],0)
        self.assertEqual(rescue.run(self.root,self.api,50)["transferred_bytes"],0)

    def test_interrupted_stream_bad_range_and_ignored_range(self):
        self.api.mode = "short"
        with patch("rescue.time.time",return_value=0):
            self.assertEqual(rescue.run(self.root,self.api,10)["failures"],1)
        self.api.mode = "bad"
        with patch("rescue.time.time",return_value=500):
            bad = rescue.run(self.root,self.api,10)
            self.assertEqual((bad["bytes"],bad["unverified_partial_bytes"]), (0,3))
        self.api.mode = "ignore"
        ignored = rescue.run(self.root,self.api,5)
        self.assertEqual((ignored["range_unsupported"],ignored["bytes"]), (1,0))
        final = rescue.run(self.root,self.api,8)
        self.assertEqual((final["bytes"],final["transferred_bytes"]),(8,8))

    def test_prefix_corruption_is_never_promoted(self):
        rescue.run(self.root,self.api,4)
        staged = next((self.root/"rescue"/".pending-transfers").iterdir())
        staged.write_bytes(b"bad")
        failed = rescue.run(self.root,self.api,10)
        self.assertEqual((failed["failures"],failed["objects"]), (1,0))
        self.assertFalse(staged.exists())

    def test_priority_and_deferred_reservation(self):
        self.api.rows = [row(3), row(2,historical=True)]
        rescue.run(self.root,self.api,4)
        self.assertEqual(self.api.calls[0][0],"actions/artifacts/2/zip")
        self.api.rows.append(row(4,day=1))
        rescue.run(self.root,self.api,5)
        self.assertEqual(self.api.calls[1], ("actions/artifacts/2/zip",3))

    def test_offline_intake_expired_and_untrusted_inputs(self):
        self.record(self.root,[dict(row(), expired=True)])
        folder = self.base/"in"
        folder.mkdir()
        (folder/"unexpected.zip").write_bytes(b"12345678")
        real = folder/"wrong-name.bin"
        real.write_bytes(self.api.body)
        alias = self.base/"alias"
        os.link(real,alias)
        self.assertEqual(urgent.intake(self.root,folder,20)["imported"],0)
        alias.unlink()
        outcome = urgent.intake(self.root,folder,20)
        self.assertEqual((outcome["imported"],outcome["copied_bytes"],outcome["requests"]), (1,8,0))
        self.assertEqual(urgent.intake(self.root,folder,20)["copied_bytes"],0)
        self.assertEqual(rescue._Store(self.root).tasks["artifacts/1/zip"]["origin"],"manual")
        self.assertTrue(real.is_file())
        with self.assertRaises(ValueError):
            urgent.intake(self.root,self.root/"rescue",20)

    def test_transfer_separate_emergency_set_and_idempotence(self):
        self.record(self.root,[])
        src = self.base/"emergency"
        src.mkdir()
        self.record(src,self.api.rows)
        rescue.run(src,self.api,10)
        result = urgent.intake(self.root,src,10,emergency=True)
        self.assertEqual((result["objects"],result["copied_bytes"]), (1,8))
        self.assertEqual(urgent.intake(self.root,src,10,emergency=True)["imported"],0)
        task = rescue._Store(self.root).tasks["artifacts/1/zip"]
        self.assertEqual((task["origin"],task["run_id"]),("emergency",42))
        next((src/"rescue"/"objects").iterdir()).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            urgent.intake(self.root,src,10,emergency=True)
        self.assertEqual(rescue.verify(self.root)["bytes"],8)
