"""Synthetic fixtures only. No calls to GitHub."""
import gzip
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import zipfile

import rescue


def archive(data=b"ok"):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        z.writestr("../never-extract.txt", data)
    return stream.getvalue()


def artifact(i, value, expires="2027-01-01", expired=False):
    return {"id": i, "digest": "sha256:" + hashlib.sha256(value).hexdigest(),
            "expires_at": expires, "expired": expired, "size_in_bytes": len(value),
            "archive_download_url": "private-signed-url", "name": "../../never-use"}


def workflow(i, n=1, status="completed"):
    return {"id": i, "status": status, "run_attempt": n}


class Budget(Exception):
    pass


class Fake:
    def __init__(self):
        self.items = {"artifacts": [], "workflow_runs": []}
        self.calls = []
        self.data = {}
        self.cut_short = False

    def pages(self, route, *, key, resume, max_pages):
        if route != {"artifacts": "actions/artifacts", "workflow_runs": "actions/runs"}[key]:
            raise AssertionError
        if not resume or max_pages != 5:
            raise AssertionError
        yield from self.items[key]
        if self.cut_short:
            raise Budget

    def open_binary(self, route):
        self.calls.append(route)
        value = self.data[route]
        if isinstance(value, Exception):
            raise value
        if not isinstance(value, bytes):
            return value
        stream = io.BytesIO(value)
        stream.headers = {"Content-Length": str(len(value))}
        return stream


class RescueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.api = Fake()

    def run_once(self, cap=100_000):
        return rescue.run(self.root, self.api, cap)

    def test_expiry_order_dedup_attempts_and_private_bytes(self):
        raw = b"raw-v7-artifact"
        bundle = archive()
        self.api.items["artifacts"] = [
            artifact(1, raw), artifact(2, bundle, "2026-10-10"),
            artifact(3, raw, expired=True), artifact(4, raw)]
        self.api.items["workflow_runs"] = [workflow(6, 3, "in_progress"), workflow(7)]
        self.api.data = {
            "actions/artifacts/1/zip": raw, "actions/artifacts/2/zip": bundle,
            "actions/runs/6/attempts/1/logs": bundle, "actions/runs/6/attempts/2/logs": bundle,
            "actions/runs/7/attempts/1/logs": bundle}
        first = self.run_once()
        self.assertEqual(self.api.calls[:2], ["actions/artifacts/2/zip", "actions/artifacts/1/zip"])
        self.assertEqual(first["transferred_bytes"], len(raw) + 4 * len(bundle))
        self.assertEqual(first["artifacts_saved"], 3)
        self.assertEqual(first["logs_saved"], 3)
        self.assertEqual(first["expired"], 1)
        self.assertEqual(first["objects"], 2)
        self.assertEqual(first["bytes"], len(raw) + len(bundle))
        self.assertEqual(self.run_once()["transferred_bytes"], 0)
        self.assertEqual(rescue.verify(self.root)["orphans"], 0)
        self.assertFalse(any(self.root.rglob("never-extract.txt")))
        self.api.items["artifacts"] = []
        self.assertEqual(self.run_once()["artifacts_saved"], 3)

    def test_digest_mismatch_and_unavailable_records_retry_without_signed_url(self):
        good = b"verified"
        self.api.items["artifacts"] = [artifact(3, good)]
        self.api.items["workflow_runs"] = [workflow(4)]
        self.api.data["actions/artifacts/3/zip"] = b"wrong"
        self.api.data["actions/runs/4/attempts/1/logs"] = HTTPError(
            "private-signed-url", 404, "private-secret", {}, None)
        with patch("rescue.time.time", return_value=100):
            first = self.run_once()
            self.assertEqual(first["failures"], 2)
            self.assertEqual(first["objects"], 0)
            self.assertEqual(self.run_once()["transferred_bytes"], 0)
        for path in self.root.rglob("*.gz"):
            payload = gzip.decompress(path.read_bytes())
            self.assertNotIn(b"private-", payload)
            self.assertNotIn(b"never-use", payload)
        self.api.data["actions/artifacts/3/zip"] = good
        self.api.data["actions/runs/4/attempts/1/logs"] = archive()
        with patch("rescue.time.time", return_value=300):
            self.assertEqual(self.run_once()["failures"], 0)
        self.assertEqual(rescue.verify(self.root)["objects"], 2)

    def test_partial_discovery_and_download_resume_even_when_listing_moves(self):
        self.api.items["artifacts"] = [artifact(15, b"x")]
        self.api.cut_short = True
        with self.assertRaises(Budget):
            self.run_once()
        self.assertEqual(rescue.verify(self.root)["pending"], 1)
        self.api.items["artifacts"] = []
        self.api.cut_short = False
        self.api.data["actions/artifacts/15/zip"] = Budget()
        with self.assertRaises(Budget):
            self.run_once()
        self.api.data["actions/artifacts/15/zip"] = b"x"
        self.assertEqual(self.run_once()["artifacts_saved"], 1)

    def test_over_budget_does_not_block_smaller_items(self):
        self.api.items["artifacts"] = [artifact(1, b"big"), artifact(2, b"x")]
        self.api.data["actions/artifacts/2/zip"] = b"x"
        result = self.run_once(1)
        self.assertEqual(result["deferred"], 1)
        self.assertEqual(result["artifacts_saved"], 1)
        self.assertEqual(result["transferred_bytes"], 1)
        self.api.data["actions/artifacts/1/zip"] = b"big"
        self.assertEqual(self.run_once(3)["artifacts_saved"], 2)

    def test_unknown_length_log_cannot_exceed_budget(self):
        payload = archive()
        self.api.items["workflow_runs"] = [workflow(91)]
        self.api.data["actions/runs/91/attempts/1/logs"] = io.BytesIO(payload)
        first = self.run_once(32)
        self.assertEqual(first["transferred_bytes"], 32)
        self.assertEqual(first["deferred"], 1)
        self.assertEqual(first["objects"], 0)
        self.assertEqual(self.run_once(32)["transferred_bytes"], 0)
        self.api.data["actions/runs/91/attempts/1/logs"] = io.BytesIO(payload)
        self.assertEqual(self.run_once()["logs_saved"], 1)

    def test_bad_zip_and_truncated_body(self):
        self.api.items["workflow_runs"] = [workflow(2, 2)]
        stream = io.BytesIO(archive())
        stream.headers = {"Content-Length": "999"}
        self.api.data["actions/runs/2/attempts/1/logs"] = stream
        self.api.data["actions/runs/2/attempts/2/logs"] = b"html error"
        result = self.run_once()
        self.assertEqual(result["failures"], 2)
        self.assertEqual(result["bytes"], 0)

    def test_tampering_and_missing_final_batch(self):
        self.api.items["artifacts"] = [artifact(1, b"first")]
        self.api.data["actions/artifacts/1/zip"] = b"first"
        self.run_once()
        obj = next((self.root / "rescue" / "objects").iterdir())
        obj.write_bytes(b"other")
        with self.assertRaises(ValueError):
            rescue.verify(self.root)
        obj.write_bytes(b"first")
        self.assertEqual(rescue.verify(self.root)["objects"], 1)
        sorted(self.root.rglob("*.jsonl.gz"))[-1].unlink()
        with self.assertRaises(ValueError):
            rescue.verify(self.root)

    def test_invalid_budget_rejected_before_io(self):
        self.assertEqual(rescue.verify(self.root), {})
        with self.assertRaises(ValueError):
            self.run_once(-1)
        self.assertFalse((self.root / "rescue").exists())
