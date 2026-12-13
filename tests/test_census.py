import contextlib
import datetime as dt
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import census as c


SECRET = "not-for-publication"
NOW = dt.datetime(2026, 12, 13, tzinfo=c.UTC)
SHA = "b" * 40


def advertisement():
    result = b"001e# service=git-upload-pack\n0000"
    for name in ("HEAD\0symref=HEAD:refs/heads/buuk", "refs/heads/buuk",
                 "refs/heads/" + SECRET, "refs/tags/v1", "refs/tags/v1^{}",
                 "refs/pull/42/head", "refs/pull/42/merge", "refs/notes/custom"):
        line = f"{SHA} {name}\n".encode()
        result += f"{len(line) + 4:04x}".encode() + line
    return result + b"0000"


class Fake:
    requests = response_bytes = 0
    private = False
    drift = False
    missing_last = False
    incomplete = False

    def get(self, path, **params):
        self.requests += 1
        if path == c.BASE:
            return dict(id=1195215286, full_name=c.REPO, visibility="public", private=self.private,
                        size=1234, created_at=c.utc(NOW), description=SECRET), ""
        if path == c.ADVERTISEMENT:
            return advertisement(), ""
        if path.endswith("/artifacts"):
            page = params["page"]
            rows = []
            for n in range(100 * (page-1), min(page*100, 203)):
                expiry = NOW + dt.timedelta(days=n+1)
                rows.append(dict(id=n, expired=n == 2, size_in_bytes=10, name=SECRET,
                                 expires_at=c.utc(expiry)))
            if page == 3 and self.drift:
                rows[0]["id"] = 1
            return dict(artifacts=rows, total_count=203), ""
        if "/actions/" in path:
            return {"total_count": 15432, "extra": SECRET}, ""
        if path == "/search/issues":
            return {"incomplete_results": self.incomplete, "total_count": 13}, ""
        if path == c.BASE + "/commits" and params["sha"] != SHA:
            raise AssertionError("commit count must use advertised tip")
        n = {"/issues": 42, "/pulls": 7 if params.get("state") == "open" else 30,
             "/releases": 0, "/labels": 1}.get(path[len(c.BASE):], 12000)
        if n < 2:
            return [SECRET] * n, ""
        rel = "next" if self.missing_last else "last"
        return [SECRET], f'<https://example.invalid/{SECRET}?page={n}&per_page=1>; rel="{rel}"'


class TestInventory(unittest.TestCase):
    def test_in_memory_only_public_summary(self):
        result = c.census(Fake(), NOW)
        self.assertEqual(result["errors"], {})
        self.assertNotIn(SECRET, json.dumps(result))
        self.assertLess(len(json.dumps(result)), 5000)
        expected = dict(buuk_sha=SHA, branches=2, tags=1, pull_heads=1, pull_merges=1,
                        refs=6, commits_buuk=12000, pulls=30, pulls_open=7, pulls_closed=23,
                        issues=12, pulls_merged_indexed=13, labels=1, releases=0, runs=15432,
                        artifacts=203, artifacts_seen=203, artifacts_live=202,
                        artifacts_live_bytes=2020, artifacts_expired=1, artifacts_expiring_24h=1,
                        artifacts_expiring_7d=6, earliest_expiry="2026-12-14T00:00:00Z")
        for key, value in expected.items():
            self.assertEqual(result[key], value, key)

    def test_page_drift_suppresses_totals(self):
        fake = Fake()
        fake.drift = True
        result = c.census(fake, NOW)
        self.assertEqual(result["errors"]["artifact_pages"], 4)
        self.assertEqual(result["artifacts_seen"], 100)
        self.assertNotIn("artifacts_live_bytes", result)
        self.assertNotIn("earliest_expiry", result)

    def test_no_false_zero_on_incomplete_pagination_or_search(self):
        fake = Fake()
        fake.missing_last = fake.incomplete = True
        result = c.census(fake, NOW)
        for key in ("issue_comments", "pulls", "pulls_merged_indexed"):
            self.assertNotIn(key, result)
            self.assertEqual(result["errors"][key], 2)
        self.assertNotIn("issues", result)

    def test_visibility_gate_stops_all_other_calls(self):
        fake = Fake()
        fake.private = True
        result = c.census(fake)
        self.assertEqual(result["errors"], {"source": 5})
        self.assertEqual(fake.requests, 1)
        self.assertNotIn("size_kib", result)

    def test_no_truncated_advertisement_or_timestamp_injection(self):
        with self.assertRaises(c.Gap):
            c.refs(advertisement()[:-1])
        with self.assertRaises(c.Gap):
            c.timestamp("2026-12-14T00:00:00Z\n" + SECRET)

    def test_file_matches_stdout_and_existing_file_is_safe(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "out.json")
            with patch("sys.argv", ["census.py", "--output", str(path)]), \
                    patch.object(c, "Client", return_value=Fake()), \
                    contextlib.redirect_stdout(io.StringIO()) as capture:
                self.assertEqual(c.main(), 0)
                data = capture.getvalue()
                self.assertEqual(data, path.read_text())
                self.assertNotIn(SECRET, data)
                self.assertEqual(c.main(), 2)
                self.assertEqual(path.read_text(), data)


class TestTransport(unittest.TestCase):
    @patch("http.client.HTTPSConnection")
    def test_get_only_auth_and_no_redirects(self, conn):
        response = conn.return_value.getresponse.return_value
        response.getheader.side_effect = lambda name, default=None: default
        response.read.return_value = b"{}"
        response.status = 200
        client = c.Client(SECRET)
        client.get(c.BASE)
        args, kwargs = conn.return_value.request.call_args
        self.assertEqual(conn.call_args.args[0], "api.github.com")
        self.assertEqual(args, ("GET", c.BASE))
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer " + SECRET)
        client.get(c.ADVERTISEMENT)
        self.assertEqual(conn.call_args.args[0], "github.com")
        self.assertNotIn("Authorization", conn.return_value.request.call_args.kwargs["headers"])
        response.status = 302
        with self.assertRaises(c.Gap):
            client.get(c.BASE)
        self.assertEqual(conn.call_count, 3)

    @patch("http.client.HTTPSConnection")
    def test_budget_and_rate_limit_stop_before_new_request(self, conn):
        response = conn.return_value.getresponse.return_value
        response.getheader.return_value = "0"
        response.status = 429
        result = c.census(c.Client())
        self.assertEqual(result["errors"], {"source": 429})
        client = c.Client()
        client.requests = client.limit
        self.assertEqual(c.census(client)["errors"], {"source": 3})
        self.assertEqual(conn.call_count, 1)
