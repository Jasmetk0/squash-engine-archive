"""Synthetic metadata and bodies, with the real ledger and queue."""
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit

import collector
import ledger
import rescue
import urgent

NOW = datetime(2026, 12, 12, tzinfo=timezone.utc)


def item(key, data=b"x", hour=7, expired=False):
    return dict(id=key, size_in_bytes=len(data), digest="sha256:" + hashlib.sha256(data).hexdigest(),
                expired=expired, expires_at=f"2026-12-12T{hour:02d}:00:00Z",
                name="PRIVATE", archive_download_url="SECRET")


class Client(collector.Client):
    def __init__(self, db):
        super().__init__(db, 750, "synthetic")
        self.records = []
        self.downloads = []
        self.payload = {}
        self.pages = []
        self.skip = False

    def request(self, uri, etag="", binary=False):
        if self.used >= self.limit:
            raise collector.Budget()
        self.used += 1
        if uri == collector.BASE:
            body = json.dumps(dict(id=collector.RID, full_name=collector.REPO,
                                   private=False, visibility="public")).encode()
        elif binary:
            key = int(uri.split("/")[-2])
            if uri != collector.BASE + f"/actions/artifacts/{key}/zip":
                raise AssertionError
            self.downloads.append(key)
            body = self.payload[key]
        else:
            if not uri.startswith(collector.BASE + "/actions/artifacts?"):
                raise AssertionError
            page = int(parse_qs(urlsplit(uri).query).get("page", ["1"])[0])
            self.pages.append(page)
            batch = self.records[(page-1)*100:page*100]
            body = json.dumps(dict(total_count=len(self.records) + int(self.skip), artifacts=batch)).encode()
        stream = io.BytesIO(body)
        stream.headers = {"Content-Length": str(len(body))}
        return stream


class UrgentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "vault"
        self.root.mkdir()
        self.db = ledger.Ledger(self.root)
        self.addCleanup(self.db.close)
        self.api = Client(self.db)

    def collect(self, cap=1000):
        return urgent.collect(self.root, self.api, 12, cap, now=NOW)

    def test_deadlines_retries_and_no_logs(self):
        self.api.records = ([item(1, b"a"), item(2, b"b", 1), item(3, b"c", 2, True)] +
                            [item(n, hour=22) for n in range(4, 205)])
        self.api.payload = {1: b"a", 2: b"b"}
        summary = self.collect()
        self.assertEqual(self.api.pages, [1, 3, 2])
        self.assertEqual(self.api.downloads, [2, 1])
        self.assertEqual((summary["eligible"], summary["saved"], summary["complete"]), (2, 2, 1))
        self.assertTrue(all(type(v) is int for v in summary.values()))
        self.assertEqual(self.collect()["transferred_bytes"], 0)
        self.assertEqual(rescue.verify(self.root)["objects"], 2)

    def test_wrong_digest_excluded_and_incomplete_list(self):
        self.api.records = [item(1)]
        self.api.payload = {1: b"y"}
        self.api.skip = True
        result = self.collect()
        self.assertEqual((result["failures"], result["saved"], result["complete"]), (1, 0, 0))
        self.assertEqual(result["inventory_complete"], 0)

    def test_resume_after_budget(self):
        self.api.records = [item(1), item(2, b"z")]
        self.api.payload = {1: b"x", 2: b"z"}
        self.api.limit = 3
        first = self.collect()
        self.assertEqual((first["budget_hit"], first["saved"], first["complete"]), (1, 1, 0))
        self.api.limit = 20
        self.assertEqual(self.collect()["complete"], 1)
        self.assertEqual(self.api.downloads, [1, 2])

    def test_offline_import_requires_matching_bytes(self):
        self.api.records = [item(1, b"abc")]
        self.assertEqual(self.collect(2)["deferred"], 1)
        folder = self.root.parent / "downloads"
        folder.mkdir()
        (folder / "1.zip").write_bytes(b"bad")
        (folder / "other.bin").write_bytes(b"abc")
        data = urgent.collect(self.root, None, 12, 10, imports=folder, now=NOW)
        self.assertEqual((data["imported"], data["requests"], data["verified"]), (1, 0, 1))
        self.assertEqual(data["complete"], 0)
        self.assertEqual(self.collect()["complete"], 1)
        self.assertFalse(self.api.downloads)

    def test_no_inventory_never_trusts_local_files(self):
        with self.assertRaises(ValueError):
            urgent.collect(self.root, None, 12, 100, imports=self.root.parent, now=NOW)
