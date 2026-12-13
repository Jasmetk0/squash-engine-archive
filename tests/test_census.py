import contextlib
import datetime as dt
import hashlib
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
                rows.append(dict(id=1000+n, expired=n == 2, size_in_bytes=10, name=SECRET,
                                 workflow_run=dict(id=2000+n, repository_id=1195215286),
                                 url=SECRET, digest=SECRET,
                                 expires_at=c.utc(expiry)))
            if page == 3 and self.drift:
                rows[0]["id"] = 1001
            return dict(artifacts=rows, total_count=203), ""
        if "/actions/" in path:
            return {"total_count": 15432, "extra": SECRET}, ""
        if path == "/search/issues":
            count = 11 if params["q"] == f"repo:{c.REPO} is:issue" else 13
            return {"incomplete_results": self.incomplete, "total_count": count}, ""
        if path == c.BASE + "/commits" and params["sha"] not in (SHA, "buuk"):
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
                        issues=12, issues_indexed=11, pulls_merged_indexed=13, labels=1, releases=0, runs=15432,
                        artifacts=203, artifacts_seen=203, artifacts_live=202, artifacts_complete=1,
                        artifacts_live_bytes=2020, artifacts_expired=1, artifacts_expiring_24h=1,
                        artifacts_expiring_7d=6, earliest_expiry="2026-12-14T00:00:00Z")
        for key, value in expected.items():
            self.assertEqual(result[key], value, key)

    def test_page_drift_suppresses_totals(self):
        fake = Fake()
        fake.drift = True
        result = c.census(fake, NOW)
        self.assertEqual(result["errors"]["artifact_pages"], 4)
        self.assertEqual(result["artifacts_seen"], 202)
        self.assertEqual(result["artifacts_complete"], 0)
        self.assertEqual(result["artifacts_observed_live"], 201)
        self.assertEqual(result["artifacts_observed_live_bytes"], 2010)
        self.assertEqual(result["earliest_observed_expiry"], "2026-12-14T00:00:00Z")
        self.assertNotIn("artifacts", result)
        self.assertNotIn("artifacts_live_bytes", result)
        self.assertNotIn("earliest_expiry", result)

    def test_indexed_count_is_separate_when_issue_pagination_has_no_last(self):
        fake = Fake()
        fake.missing_last = True
        result = c.census(fake, NOW)
        self.assertNotIn("issues", result)
        self.assertEqual(result["issues_indexed"], 11)
        self.assertIn("issues_and_pulls", result["errors"])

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


class TestPublicIndex(unittest.TestCase):
    def invoke(self, fake, *args):
        with patch("sys.argv", ["census.py", *map(str, args)]), \
                patch.object(c, "Client", return_value=fake), \
                contextlib.redirect_stdout(io.StringIO()) as capture:
            code = c.main()
        lines = capture.getvalue().splitlines()
        self.assertNotIn(SECRET, capture.getvalue())
        return code, json.loads(lines[0]), lines[1:]

    def test_exact_allowlists_and_urgent_deadlines(self):
        with tempfile.TemporaryDirectory() as temp:
            path, summary = Path(temp, "idx"), Path(temp, "summary.json")
            code, data, urgent = self.invoke(Fake(), "--index", path, "--urgent", "--output", summary)
            self.assertEqual(code, 0)
            self.assertEqual(data, json.loads(summary.read_text()))
            self.assertEqual(sorted(p.name for p in path.iterdir()), ["expiry.tsv", "refs.tsv"])
            refs = (path / "refs.tsv").read_text().splitlines()
            self.assertEqual(refs[0], "kind\tid\tsha")
            self.assertEqual(len(refs), data["refs"] + 1)
            self.assertIn(f"pull_head\t42\t{SHA}", refs)
            self.assertIn(f"pull_merge\t42\t{SHA}", refs)
            self.assertIn(f"buuk\tbuuk\t{SHA}", refs)
            for kind, raw in (("branch", "refs/heads/" + SECRET), ("tag", "refs/tags/v1"),
                              ("other", "refs/notes/custom")):
                digest = hashlib.sha256(raw.encode()).hexdigest()
                self.assertIn(f"{kind}\t{digest}\t{SHA}", refs)
            expiry = (path / "expiry.tsv").read_text().splitlines()
            self.assertEqual(expiry[0], "expires_at\tid\tsize_in_bytes\trun_id")
            self.assertEqual(len(expiry), data["artifacts_live"] + 1)
            self.assertEqual(expiry[1], "2026-12-14T00:00:00Z\t1000\t10\t2000")
            self.assertEqual(expiry[1:], sorted(expiry[1:]))
            self.assertNotIn("\t1002\t", "\n".join(expiry))
            self.assertNotIn(SECRET, "\n".join(refs + expiry))
            self.assertEqual(urgent, expiry[:9])
            self.assertEqual(self.invoke(Fake(), "--index", path)[0], 2)
            self.assertEqual((path / "expiry.tsv").read_text().splitlines(), expiry)

    def test_ref_or_artifact_gaps_withhold_both_files_and_urgent_rows(self):
        class Broken(Fake):
            def get(self, path, **params):
                obj, link = super().get(path, **params)
                if path == c.ADVERTISEMENT and self.failure == "refs":
                    obj = obj[:-1]
                if path.endswith("/artifacts") and self.failure == "run":
                    obj["artifacts"][0]["workflow_run"]["id"] = SECRET
                return obj, link

        with tempfile.TemporaryDirectory() as temp:
            for failure in ("run", "refs", "visibility"):
                fake = Broken()
                fake.failure = failure
                fake.private = failure == "visibility"
                path = Path(temp, failure)
                code, data, urgent = self.invoke(fake, "--index", path, "--urgent")
                self.assertEqual(code, 1)
                self.assertTrue(data["errors"])
                self.assertFalse(path.exists())
                self.assertEqual(urgent, [])

    def test_changing_totals_refresh_and_deduplicate_the_head(self):
        class Moving(Fake):
            drift = True
            first_reads = 0

            def get(self, path, **params):
                obj, link = super().get(path, **params)
                if path.endswith("/artifacts"):
                    if params["page"] == 1:
                        self.first_reads += 1
                        if self.first_reads == 2:
                            obj["artifacts"][0]["id"] = 9999
                            obj["artifacts"][0]["expires_at"] = c.utc(NOW)
                    if params["page"] == 2:
                        obj["total_count"] = 204
                return obj, link

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "idx")
            fake = Moving()
            code, data, urgent = self.invoke(fake, "--index", path, "--urgent")
            self.assertEqual(code, 0)
            self.assertEqual(fake.first_reads, 2)
            self.assertEqual(data["errors"]["artifact_pages"], 4)
            self.assertEqual(data["artifacts_total_min"], 203)
            self.assertEqual(data["artifacts_total_max"], 204)
            self.assertEqual(data["artifacts_seen"], 203)
            self.assertEqual(data["artifacts_observed_live"], 202)
            self.assertEqual(data["artifacts_observed_live_bytes"], 2020)
            self.assertEqual(data["artifacts_complete"], 0)
            self.assertNotIn("artifacts", data)
            self.assertIn("\t9999\t", urgent[1])
            rows = (path / "expiry.tsv").read_text().splitlines()[1:]
            self.assertEqual(len(rows), 202)
            self.assertEqual(len({line.split("\t")[1] for line in rows}), 202)

    @patch("census.time.sleep")
    def test_one_transient_server_error_retried_within_budget(self, delay):
        class Transient(Fake):
            first = True

            def get(self, path, **params):
                if path.endswith("/artifacts") and params["page"] == 2 and self.first:
                    self.first = False
                    raise c.Gap(502)
                return super().get(path, **params)

        code, data, urgent = self.invoke(Transient(), "--urgent")
        delay.assert_called_once_with(1)
        self.assertEqual(code, 0)
        self.assertEqual(data["artifacts_complete"], 1)
        self.assertEqual(len(urgent), 9)

    def test_only_interrupted_safe_pages_can_be_published(self):
        class Interrupted(Fake):
            def get(self, path, **params):
                if path.endswith("/artifacts") and params["page"] == 2:
                    raise c.Gap(self.error)
                return super().get(path, **params)

        with tempfile.TemporaryDirectory() as temp:
            for error in (3, 429, 403, 404, 5):
                fake = Interrupted()
                fake.error = error
                path = Path(temp, str(error))
                code, data, urgent = self.invoke(fake, "--index", path, "--urgent")
                self.assertEqual(data["errors"]["artifact_pages"], error)
                if error in (3, 429):
                    self.assertEqual(code, 0)
                    self.assertEqual(data["artifacts_seen"], 103)
                    self.assertEqual(data["artifacts_observed_live"], 102)
                    self.assertEqual(len(urgent), 9)
                    self.assertTrue(path.is_dir())
                else:
                    self.assertEqual(code, 1)
                    self.assertEqual(urgent, [])
                    self.assertFalse(path.exists())

    def test_empty_live_set_and_urgent_without_files(self):
        class Empty(Fake):
            def get(self, path, **params):
                if path.endswith("/artifacts"):
                    return {"artifacts": [], "total_count": 0}, ""
                return super().get(path, **params)

        code, data, urgent = self.invoke(Empty(), "--urgent")
        self.assertEqual(code, 0)
        self.assertEqual(data["artifacts_live"], 0)
        self.assertEqual(urgent, ["expires_at\tid\tsize_in_bytes\trun_id"])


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
