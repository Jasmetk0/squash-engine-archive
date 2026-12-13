from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import census
import timeline

CREATED = "2026-10-28T15:15:00Z"
CLOSED = "2026-11-03T14:30:45Z"
PRIVATE = "never print!\nhttps://invalid.invalid/?token=test"


def issue(n):
    return dict(number=n, created_at=CREATED, closed_at=None, comments=3,
                state="open", body=PRIVATE, title=PRIVATE, user={"login": PRIVATE})


class Fake:
    def __init__(self):
        self.info = dict(id=1195215286, full_name=census.REPO, private=False,
                         visibility="public", extra=PRIVATE)
        self.issues = [dict(issue(3), pull_request={}), issue(1),
                       dict(issue(2), pull_request={}, state="closed", closed_at=CLOSED)]
        self.pulls = [dict(issue(2), state="closed", closed_at=CLOSED, merged_at=CLOSED,
                           merge_commit_sha="b"*40, head={"sha": "a"*40, "repo": None}, draft=False),
                      dict(issue(3), merged_at=None, merge_commit_sha="c"*40,
                           head={"sha": "d"*40, "repo": {"private": False}}, draft=True)]
        self.requests = self.response_bytes = 0
        self.limit, self.stop = 85, False
        self.drift = 0
        self.truncate = False

    def get(self, path, **params):
        self.requests += 1
        if path == census.BASE:
            return self.info, ""
        if path == "/search/issues":
            return {"incomplete_results": False, "total_count": 15}, ""
        items = {census.BASE+"/issues": self.issues, census.BASE+"/pulls": self.pulls}[path]
        assert params["state"] == "all"
        if params["per_page"] == 1:
            if items is self.issues:
                return items[-1:], ""
            n = len(items) + self.drift
            return items[:1], (f'<https://invalid.invalid/?page={n}&per_page=1>; rel="last"'
                               if n > 1 else "")
        assert params["per_page"] == 100
        start = 100 if "after" in params else (int(params.get("page", 1)) - 1) * 100
        more = start + 100 < len(items) and not self.truncate
        url = f'https://api.github.com/repositories/1195215286/issues?state=all&after=cursor%3D'
        return items[start:start+100], (f'<{url}>; rel="next"' if more else "")


class TimelineTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "index.tsv"
        self.client = Fake()

    def test_only_safe_fields_and_actual_merges(self):
        result = timeline.export(self.client, self.path)
        self.assertEqual(self.path.read_bytes().decode("ascii"),
            timeline.HEADER
            + f"1\tissue\topen\t0\t{CREATED}\t-\t-\t-\t-\t3\n"
            + f"2\tpr\tmerged\t0\t{CREATED}\t{CLOSED}\t{CLOSED}\t{'b'*40}\t{'a'*40}\t3\n"
            + f"3\tpr\topen\t1\t{CREATED}\t-\t-\t-\t{'d'*40}\t3\n")
        self.assertEqual(result, timeline.aggregate(self.path))
        self.assertEqual(result["months"], {
            "2026-10": {"issues": 1, "pulls": 2, "merged": 0},
            "2026-11": {"issues": 0, "pulls": 0, "merged": 1}})
        self.assertEqual(result["totals"], dict(issues=1, pulls=2, merged=1, comments=9,
                         open_issues=1, open_pulls=1, drafts=1, number_holes=0))

    def test_missing_merge_sha_is_unknown_not_invented(self):
        del self.client.pulls[0]["merge_commit_sha"]
        result = timeline.export(self.client,self.path)
        self.assertEqual(result["totals"]["missing_merge_sha"],1)
        self.assertEqual(result["totals"]["merged"],1)
        self.assertIn(CLOSED+"\t-\t",self.path.read_text())

    def test_independent_lifecycle_dates_keep_pr_source(self):
        value="2026-10-28T15:15:01Z"
        self.client.pulls[0]["created_at"]=value
        timeline.export(self.client,self.path)
        self.assertIn(value,self.path.read_text())
        self.assertEqual(self.client.lifecycle_differences,1)

    def test_closed_without_merge(self):
        self.client.pulls[0]["merged_at"] = None
        result = timeline.export(self.client, self.path)
        self.assertEqual(result["totals"]["merged"], 0)
        self.assertIn("2\tpr\tclosed", self.path.read_text())
        self.assertNotIn("b"*40, self.path.read_text())

    def test_multiple_pages_and_truncated_links(self):
        self.client.issues.extend(issue(i) for i in range(4, 201))
        self.client.truncate = True
        self.blocked()
        self.client.truncate = False
        self.assertEqual(timeline.export(self.client, self.path)["totals"]["issues"], 198)

    def test_links_are_positions_only(self):
        base = "https://api.github.com" + census.BASE + "/pulls"
        def position(url):
            return timeline.continuation("/pulls", f'<{url}>; rel="next"', 1)
        self.assertEqual(position(base+"?page=2&per_page=100"), {"page":"2"})
        self.assertEqual(position(base+"?after=abc%3D"), {"after":"abc="})
        for url in (base+"?page=3", base+"?after=a&before=b", base+"?page=2&state=open",
                    base+"?page=2&page=2", base+"?after=%0A", base+"?token=abc",
                    base.replace("api.github.com","bad.invalid")+"?page=2",
                    base.replace("/pulls", "/issues")+"?after=abcd"):
            with self.assertRaises(census.Gap):
                position(url)

    def test_non_contiguous_numbering(self):
        self.client.issues[1]["number"] = 6
        self.assertEqual(timeline.export(self.client, self.path)["totals"]["number_holes"], 3)

    def blocked(self):
        with self.assertRaises((census.Gap, ValueError, TypeError, KeyError)):
            timeline.export(self.client, self.path)
        self.assertFalse(any(self.path.parent.iterdir()))

    def test_mismatch_and_duplicates(self):
        self.client.drift = 1
        self.blocked()
        self.client = Fake()
        self.client.pulls.pop()
        self.blocked()
        self.client = Fake()
        self.client.issues.append(issue(1))
        self.blocked()
        self.client = Fake()
        self.client.pulls[1]["state"] = "closed"
        self.blocked()

    def test_reject_wrong_repository_or_private_data(self):
        for key, bad in [("private", True), ("visibility", "private"),
                         ("id", 1), ("full_name", PRIVATE)]:
            self.client = Fake()
            self.client.info[key] = bad
            self.blocked()
            self.assertEqual(self.client.requests, 1)
        self.client = Fake()
        self.client.pulls[1]["head"]["repo"]["private"] = True
        self.blocked()

    def test_strict_types_and_closed_output(self):
        for key, bad in [("comments", True), ("number", False), ("created_at", PRIVATE),
                         ("state", "open\n"), ("comments", -1), ("comments", "=cmd")]:
            self.client = Fake()
            self.client.issues[1][key] = bad
            self.blocked()
        for key, bad in [("head", {"sha": "a"*40+"\n"}), ("draft", 0),
                         ("merge_commit_sha", "A"*40), ("merged_at", "2026-11-31T12:00:00Z")]:
            self.client = Fake()
            self.client.pulls[0][key] = bad
            self.blocked()

    def test_cli_no_raw_errors_or_overwrite(self):
        out, err = io.StringIO(), io.StringIO()
        with patch("timeline.Client", return_value=self.client), redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(timeline.main(["--output", str(self.path)]), 0)
            before = self.path.read_bytes()
            self.assertEqual(timeline.main(["--output", str(self.path)]), 1)
            self.assertEqual(before, self.path.read_bytes())
            self.client.get = lambda *_: (_ for _ in ()).throw(RuntimeError(PRIVATE))
            self.assertEqual(timeline.main(["--output", str(self.path)+"2"]), 1)
        self.assertEqual(json.loads(out.getvalue())["comments"], 9)
        self.assertEqual(json.loads(out.getvalue())["issues_indexed"], 15)
        self.assertNotIn(PRIVATE, out.getvalue() + err.getvalue())
        self.assertNotIn(str(self.path), err.getvalue())

    def test_offline_tsv_revalidated(self):
        timeline.export(self.client, self.path)
        before = self.path.read_bytes()
        for data in [before[:-1], before+before, before.replace(b"open", b"OPEN"),
                     before.replace(b"\n1\t", b"\n01\t"), before.replace(b"b"*40, b"secret")]:
            self.path.write_bytes(data)
            with self.assertRaises((ValueError, census.Gap)):
                timeline.aggregate(self.path)

    def test_empty_repository(self):
        self.client.issues = []
        self.client.pulls = []
        self.assertEqual(timeline.export(self.client, self.path)["months"], {})


if __name__ == "__main__":
    unittest.main()
