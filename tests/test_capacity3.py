"""Synthetic only. No credentials, source requests or large allocations."""
from contextlib import closing
import hashlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import ledger
import rescue


def item(key, value=b"ok", date="2027-01-01T10:00:00Z", expired=False):
    return dict(id=key, size_in_bytes=len(value), expired=expired, expires_at=date,
                digest="sha256:" + hashlib.sha256(value).hexdigest())


class Offline:
    def __init__(self):
        self.items = []
        self.calls = []
        self.values = {}

    def pages(self, route, **kwargs):
        return iter(self.items if route == "actions/artifacts" else [])

    def open_binary(self, route):
        self.calls.append(route)
        value = self.values[route]
        if isinstance(value, int):
            raise HTTPError("synthetic", value, "synthetic", {}, None)
        return io.BytesIO(value)


class Capacity(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.api = Offline()
        self.disk = self.enterContext(patch("rescue.shutil.disk_usage"))
        self.disk.return_value = SimpleNamespace(free=100 * 1024**3)

    def test_ceiling_and_reserve(self):
        self.assertEqual(rescue.capacity_mib(self.root), 65536)
        self.assertEqual(rescue.capacity_mib(self.root, 0), 0)
        self.assertEqual(rescue.capacity_mib(self.root, 1024), 1024)
        self.disk.return_value.free = 40 * 1024**3
        self.assertEqual(rescue.capacity_mib(self.root), 36 * 1024)
        self.disk.return_value.free = 1 * 1024**3
        self.assertEqual(rescue.capacity_mib(self.root), 0)
        with self.assertRaises(ValueError):
            rescue.capacity_mib(self.root, -1)

    def test_fit_and_resume_without_large_allocation(self):
        self.api.items = [dict(item(1), size_in_bytes=1172608814),
                          item(2, b"x", "2027-01-02T00:00:00Z")]
        self.api.values["actions/artifacts/2/zip"] = b"x"
        result = rescue.run(self.root, self.api, 1024**3)
        self.assertEqual((result["above_allowance"], result["largest_open_bytes"]), (1, 1172608814))
        self.assertEqual(result["next_expiry"], "2027-01-01T10:00:00Z")
        self.assertEqual(self.api.calls, ["actions/artifacts/2/zip"])
        self.api.values["actions/artifacts/1/zip"] = 404
        result = rescue.run(self.root, self.api, rescue.capacity_mib(self.root)*rescue.MIB)
        self.assertEqual(self.api.calls[-1], "actions/artifacts/1/zip")
        self.assertEqual((result["above_allowance"], result["artifacts_unavailable"]), (0, 1))
        self.assertEqual(result["artifacts_with_remote_digest"], 1)

    def test_disk_changes_between_discovery_and_transfer(self):
        self.api.items = [item(1)]
        self.disk.side_effect = lambda _: SimpleNamespace(free=(
            10 * 1024**3 if self.disk.call_count == 1 else 1024**3))
        result = rescue.run(self.root, self.api, 100)
        self.assertEqual((result["space_deferred"], self.api.calls), (1, []))
        self.disk.side_effect = None
        self.api.values["actions/artifacts/1/zip"] = b"ok"
        self.assertEqual(rescue.run(self.root, self.api, 100)["artifacts_saved"], 1)

    def test_cached_pages_and_prior_attempts_survive_restart(self):
        self.api.store = self.enterContext(closing(ledger.Ledger(self.root)))
        db = self.api.store
        for family, rows in (("runs", [dict(id=11, status="in_progress", run_attempt=2)]),
                             ("artifacts", [item(1), item(3, expired=True)])):
            db.record(uri=family, family=family, task=family, route=family,
                      data=json.dumps(rows).encode())
        self.api.values["actions/artifacts/1/zip"] = b"ok"
        self.api.values["actions/runs/11/attempts/1/logs"] = 410
        result = rescue.run(self.root, self.api, 100)
        self.assertEqual((result["artifacts_saved"], result["logs_seen"]), (1, 1))
        self.assertEqual((result["logs_unavailable"], result["expired"]), (1, 1))
        self.assertEqual(result["artifacts_expired_bytes"], 2)
        self.assertEqual(rescue._Store(self.root).receipt, db.seq)
        self.assertEqual(rescue.run(self.root, self.api, 100)["transferred_bytes"], 0)
        self.assertEqual(len(self.api.calls), 2)
        self.assertEqual(rescue.verify(self.root)["objects"], 1)

    def test_due_retry_beats_newer_artifact_and_checks_size(self):
        self.api.items = [item(1)]
        self.api.values["actions/artifacts/1/zip"] = 404
        with patch("rescue.time.time", return_value=100):
            rescue.run(self.root, self.api, 100)
        self.api.items += [dict(item(2, b"new", "2027-01-03T00:00:00Z"), size_in_bytes=2)]
        self.api.values.update({"actions/artifacts/1/zip": b"ok", "actions/artifacts/2/zip": b"new"})
        with patch("rescue.time.time", return_value=500):
            result = rescue.run(self.root, self.api, 100)
        self.assertEqual(self.api.calls[1], "actions/artifacts/1/zip")
        self.assertEqual((result["failures"], result["artifacts_saved"]), (1, 1))
        self.assertEqual(result["artifacts_unavailable"], 0)
