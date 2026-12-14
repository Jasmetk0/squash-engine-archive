"""Synthetic repository only. No network, payloads, user data or checkout."""
import csv
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import daily
import timeline
import vaultgit


class DailyTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory()))
        self.repo = base / "mirror.git"
        self.repo.mkdir()
        self.timeline = base / "timeline.tsv"
        self.output = base / "daily.tsv"
        self.git("init", "--bare", "--template=", "--initial-branch=buuk")
        self.timeline.write_bytes(timeline.HEADER.encode())

    def git(self, *args, data=b""):
        return vaultgit._git(self.repo, *args, data=data).strip().decode("ascii")

    def commit(self, files, *parents):
        entries = []
        for name, body in sorted(files.items()):
            oid = self.git("hash-object", "-w", "--stdin", data=body)
            entries.append(b"100644 blob " + oid.encode() + b"\t" + name + b"\0")
        tree = self.git("mktree", "-z", data=b"".join(entries))
        raw = ("tree " + tree + "\n" + "".join("parent " + p + "\n" for p in parents)
               + "author Fixture <example@example.invalid> 1703980800 +0000\n"
               + "committer Fixture <example@example.invalid> 1704067200 -0500\n"
               + "\nprivate fixture\n")
        return self.git("hash-object", "-t", "commit", "-w", "--stdin", data=raw.encode())

    def run_export(self, start="2024-01-01", end="2024-01-03"):
        return daily.export(self.repo, self.timeline, self.output, start, end)

    def test_graph_churn_binary_empty_pr_and_zero_days(self):
        code = b"private\tfile\nname.py"
        files = {code: b"a\nb\n", b"secret.md": b"hi\n", b"data.bin": b"\x00blob"}
        root = self.commit(files)
        main = self.commit({**files, code: b"a\nc\nd\n"}, root)
        side = self.commit({**files, b"secret.md": b"bye\n"}, root)
        merge = self.commit({b"merge-only.ts": b"unmeasured\n"}, main, side)
        empty = self.commit({b"merge-only.ts": b"unmeasured\n"}, merge)
        pr = self.commit({**files, b"input.ts": b"new\n"}, root)
        self.git("update-ref", "refs/heads/buuk", empty)
        self.git("update-ref", "refs/heads/duplicate", main)
        self.git("update-ref", "refs/pull/42/head", pr)
        t1, t2 = "2024-01-01T22:00:00Z", "2024-01-02T10:00:00Z"
        rows = [timeline.Row(1, "pr", "merged", 0, t1, t2, t2, merge, pr, 1),
                timeline.Row(2, "issue", "closed", 0, t1, t2, "-", "-", "-", 0)]
        self.timeline.write_bytes((timeline.HEADER + "".join(r.line() for r in rows)).encode())
        counts = self.run_export()
        self.assertEqual((counts["commits"], counts["buuk_commits"], counts["merges"]),
                         (6, 5, 1))
        self.assertEqual((counts["file_touches"], counts["distinct_paths"],
                          counts["binary_touches"], counts["skipped_merges"],
                          counts["empty_commits"]), (6, 4, 1, 1, 1))
        self.assertEqual((counts["additions"], counts["deletions"],
                          counts["code_additions"], counts["code_deletions"]), (7, 2, 5, 1))
        self.assertEqual((counts["buuk_additions"], counts["buuk_distinct_paths"]), (6, 3))
        first, second, last = csv.DictReader(self.output.read_text().splitlines(), delimiter="\t")
        self.assertEqual((first["date"], first["commits"], first["prs_created"],
                          first["issues_created"]), ("2024-01-01", "6", "1", "1"))
        self.assertEqual((second["prs_closed"], second["prs_merged"],
                          second["issues_closed"]), ("1", "1", "1"))
        self.assertTrue(all(last[k] == "0" for k in daily.FIELDS))
        with self.assertRaises(FileExistsError):
            self.run_export()
        self.assertNotIn("private", self.output.read_text())

    def test_ranges_and_incomplete_diff(self):
        self.git("update-ref", "refs/heads/buuk", self.commit({b"a": b"1"}))
        with self.assertRaises(daily.DailyError):
            self.run_export("2024-01-04")
        with patch.object(daily, "_diffs", return_value=[]):
            with self.assertRaises(daily.DailyError):
                self.run_export()
        self.assertFalse(self.output.exists())
        result = self.run_export("2024-01-03")
        self.assertEqual((result["days"], result["commits"], result["outside_range_commits"]),
                         (1, 0, 1))

    def test_framing_keeps_control_bytes_and_detects_truncation(self):
        record = b"2\t1\t" + b"\xff" * 70000 + b"\n\t@"
        self.assertEqual(list(daily._records(BytesIO(b"\n" + record + b"\0"))), [record])
        with self.assertRaises(daily.DailyError):
            list(daily._records(BytesIO(record)))

    def test_reject_duplicate_lifecycle_before_git(self):
        row = timeline.Row(1, "issue", "open", 0, "2024-01-01T01:00:00Z",
                           "-", "-", "-", "-", 0)
        self.timeline.write_bytes((timeline.HEADER + row.line() * 2).encode())
        with patch.object(daily, "_activity") as activity:
            with self.assertRaises(daily.DailyError):
                self.run_export()
            activity.assert_not_called()
        self.assertFalse(self.output.exists())
