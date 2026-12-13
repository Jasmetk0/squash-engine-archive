import csv
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import benchmark_index as b


class Reports(unittest.TestCase):
    def collect(self, text, path=b"docs/diagnostics/results.jsonl"):
        stats = {"invalid_records": 0}
        rows = list(b.measures(text, path, stats))
        return rows, stats["invalid_records"]

    def test_nested_metrics_recognize_only_explicit_units(self):
        data = '{"compare":{"cases":[{"build_wall_s":1.1,"restart":{"wall_s":2},"last5_save_wall_s":[3,4]}]},"seconds":50}'
        rows, invalid = self.collect(data,b"docs/evidence/run.json")
        self.assertEqual(invalid,0)
        self.assertEqual([x[2][1] for x in rows],["build_wall","wall","last5_wall","last5_wall"])
        data = '{"phase":"secret","read":1,"status":200,"bytes":32,"seconds":7}'
        self.assertEqual(len(self.collect(data)[0]),0)
        self.assertEqual(len(self.collect(data,b"docs/evidence/native-long-run-reads-sample.json")[0]),2)

    def test_typed_paired_reports_without_free_text(self):
        text = ("| Scenario | Before | After | change |\n"
                "| --- | --- | --- | --- |\n"
                "| W4 | 5.96 s | 2.41 s | -59% |\n"
                "| X | ~1 s | 1-3 s | 20 ms |\n\n"
                "| operation | W09 A→B wall (s) | A CPU s | B CPU s |\n"
                "| --- | --- | --- | --- |\n"
                "| cold setup | 60.006→60.833 | 15.4 | 14.5 |")
        rows,bad=self.collect(text,b"report.md")
        self.assertEqual(len(rows),6)
        self.assertEqual(rows[1],(3,2,("unspecified","after_duration","2.41","s",0,4)))
        self.assertEqual(rows[2][2][5],9)
        self.assertNotIn("cold setup",str(rows))
        self.assertEqual(rows[-1][2][1],"b_cpu")

    def test_strict_keys_and_limits(self):
        rows, invalid = self.collect(
            '{"players":1040,"week":16,"wall_seconds":1.2345,"label":"save",'
            '"latency":8800,"token":"SECRET","rss_mib":true,"cpu_seconds":-1}\n'
            '{"wall_seconds":4,"wall_seconds":1}\n{"wall":42,"cpu":8}\n'
            '{"duration_ms":"999","elapsed_seconds":2e999}\n{"duration_ms":NaN}\n'
            '{"label":"SECRET","peak_rss_mib":7,"week":true}\n')
        self.assertEqual(invalid, 2)
        self.assertEqual(rows, [(1, 1, ("save", "wall", "1.2345", "s", 1040, 16)),
                                (6, 1, ("unspecified", "peak_rss", "7", "MiB", 0, 0))])

    def test_known_harness_only(self):
        data = '{"label":"whole","wall":54.32,"cpu":42,"rss_kib":50000}'
        rows, _ = self.collect(data, b.KNOWN[0] + b"pair.jsonl")
        self.assertEqual([r[2][1] for r in rows], ["rss", "wall", "cpu"])
        self.assertEqual(len(self.collect(data)[0]), 1)

    def test_table_requires_explicit_units_and_known_operation(self):
        text = ("| Operation | Wall (s) | RSS MiB | Players | Week | Other |\n"
                "| --- | --- | --- | --- | --- | --- |\n"
                "| Unknown | 23 | 99 | 44 | 3 | 2 |\n"
                "| Inspect | 1.56 | =1 | 256 | 12 | 987 |\n"
                "| Save | >7 | 4700 | 256 | 12 | 900 |\n")
        rows, invalid = self.collect(text, b"docs/performance.md")
        self.assertEqual(invalid, 0)
        self.assertEqual(rows, [(4, 1, ("inspect", "wall", "1.56", "s", 256, 12)),
                                (5, 1, ("save", "rss", "4700", "MiB", 256, 12))])

    def test_real_bare_history_and_dedup(self):
        with tempfile.TemporaryDirectory() as root:
            work, bare, out = (Path(root, item) for item in ("work", "repo.git", "result.tsv"))

            def git(*args):
                return subprocess.check_output(["git", "-c", "user.name=fixture",
                                                "-c", "user.email=fixture@example.invalid", *args],
                                               cwd=root, stderr=subprocess.DEVNULL).strip().decode()

            git("init", "-b", "buuk", "work")
            payload = json.dumps({"report": {"rss_kib": 1000, "native_context_seconds": 2.7}})
            for name, body in (("docs/evidence/SECRET.json", payload.encode()),
                               ("docs/architecture.md", b"do not print"),
                               ("config/data.json", b'{"elapsed_seconds":9}'),
                               ("tests/t.py", b"raise AssertionError"),
                               (".github/workflows/test.yml", b"fixture"),
                               ("docs/diagnostics/binary.md", b"\x00\xff")):
                path = work / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
            git("-C", "work", "add", ".")
            with patch.dict(os.environ, GIT_COMMITTER_DATE="2001-02-01T00:00:00Z"):
                git("-C", "work", "commit", "-m", "SECRET")
            origin = git("-C", "work", "rev-parse", "HEAD")
            blob = git("-C", "work", "rev-parse", "HEAD:docs/evidence/SECRET.json")
            git("-C", "work", "switch", "-c", "experiment")
            (work / "docs/evidence/copy.json").write_text(payload)
            (work / "docs/evidence/one.jsonl").write_text('{"wall_seconds":38}\n')
            git("-C", "work", "add", ".")
            git("-C", "work", "commit", "-m", "copied")
            git("-C", "work", "switch", "buuk")
            git("-C", "work", "rm", "docs/evidence/SECRET.json")
            git("-C", "work", "commit", "-m", "deleted")
            git("-C", "work", "merge", "--no-ff", "experiment", "-m", "merge")
            git("clone", "--bare", "work", "repo.git")
            catalog=Path(root,"catalog.tsv")
            stats = b.export(bare, out, catalog)
            self.assertNotIn("SECRET",catalog.read_text())
            self.assertEqual(len(catalog.read_text().splitlines()),4)
            self.assertTrue(all(type(v) is int for v in stats.values()))
            self.assertEqual(stats["history_commits"], 4)
            self.assertEqual(stats["candidate_blobs"], 3)
            self.assertEqual(stats["skipped_binary"], 1)
            self.assertEqual(stats["scanned_blobs"], 2)
            self.assertEqual(stats["measurements"], 3)
            self.assertEqual(stats["docs_commits"], 4)
            for category in ("workflows", "data", "tests", "architecture"):
                self.assertEqual(stats[category + "_changes"], 1)
            self.assertNotIn("SECRET", out.read_text())
            rows = list(csv.DictReader(out.read_text().splitlines(), delimiter="\t"))
            self.assertEqual(len(rows), 3)
            self.assertEqual([r["commit_sha"] for r in rows if r["blob_sha"] == blob], [origin] * 2)
            with self.assertRaises(FileExistsError):
                b.export(bare, out)
            with patch.object(b, "LIMIT", 10):
                small = b.export(bare, Path(root, "small.tsv"))
            self.assertEqual(small["skipped_oversize"], 2)
            with patch.object(b, "BUDGET", 0):
                self.assertEqual(b.export(bare, Path(root, "none.tsv"))["skipped_budget"], 3)
            with patch.object(b, "MAX_ROWS", 1):
                self.assertEqual(b.export(bare, Path(root, "few.tsv"))["skipped_rows"], 2)
