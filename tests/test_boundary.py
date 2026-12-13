import sqlite3
import os
import subprocess
import re
import textwrap
import unittest
from pathlib import Path


class Boundary(unittest.TestCase):
    def test_archive_has_fts5(self):
        with sqlite3.connect(":memory:") as db:
            db.execute("create virtual table docs using fts5(body)")
            db.execute("insert into docs values ('žebříček')")
            self.assertEqual(db.execute("select count(*) from docs where docs match 'zebricek'").fetchone()[0], 1)

    def test_ci_is_archive_only(self):
        workflow = Path(".github/workflows/verify.yml").read_text()
        self.assertIn("github.repository == 'Jasmetk0/squash-engine-archive'", workflow)
        for forbidden in ("pull_request_target", "contents: write", "upload-artifact", "self-hosted", "secrets."):
            self.assertNotIn(forbidden, workflow)

    def test_only_default_branch_can_publish_to_archive_history(self):
        workflow=Path(".github/workflows/history.yml").read_text()
        self.assertIn("github.ref == 'refs/heads/buuk'",workflow)
        self.assertIn("github.repository == 'Jasmetk0/squash-engine-archive'",workflow)
        self.assertIn('git push "$url" "$next:refs/heads/history"',workflow)
        self.assertIn('python3 audit_public.py',workflow)
        for forbidden in ("pull_request", "  push:", "squash-tour-beta", "upload-artifact",
                          "self-hosted", "secrets.", "git push --force", "git push -f"):
            self.assertNotIn(forbidden,workflow)
        urls=[line.strip() for line in workflow.splitlines() if line.strip().startswith("url=")]
        self.assertEqual(urls,["url=https://github.com/Jasmetk0/squash-engine-archive.git"]*2)

    def test_scheduled_writers_never_run_pr_code(self):
        for name in ("reconcile","history","evidence"):
            workflow=Path(f".github/workflows/{name}.yml").read_text()
            self.assertIn("github.ref == 'refs/heads/buuk'",workflow)
            self.assertIn("github.event.repository.private == false",workflow)
            self.assertIn("github.repository == 'Jasmetk0/squash-engine-archive'",workflow)
            self.assertIn("persist-credentials: false",workflow)
            for pattern in ("pull_request","  push:","squash-tour-beta","upload-artifact","self-hosted",
                            "secrets.","--force","SEA_TOKEN"):
                self.assertNotIn(pattern,workflow)
            for line in workflow.splitlines():
                if "https://" in line:
                    self.assertIn("https://github.com/Jasmetk0/squash-engine-archive.git",line)

    def test_schedule_and_publishing_contracts(self):
        for workflow, cron, target in (
            ("history", "17 */6 * * *", "history"),
            ("reconcile", "23 2 * * 1", "history"),
            ("evidence", "49 3 * * *", "$DATASET"),
        ):
            data = Path(f".github/workflows/{workflow}.yml").read_text(encoding="utf-8")
            self.assertIn("schedule:\n    - cron: '" + cron + "'", data)
            self.assertIn('git push "$url" "$next:refs/heads/' + target + '"', data)
            self.assertEqual(data.count("git push "), 1)
            self.assertIn("sha256sum --strict -c SHA256SUMS", data)
            if target == "history":
                self.assertIn("group: archive-history", data)
                self.assertIn("base-sha", data)
            else:
                self.assertIn("dataset: [statistics, conversations, events, attempts]", data)
            blocks = re.findall(r"^        run: \|\n((?:          .*\n?)+)", data, re.M)
            self.assertGreaterEqual(len(blocks), 2)
            if os.name == "posix":
                for block in blocks:
                    # Only parse shell syntax, never execute a publishing step.
                    result = subprocess.run(["bash", "--noprofile", "--norc", "-n"],
                                            input=textwrap.dedent(block).encode(),
                                            capture_output=True, timeout=5,
                                            env={"PATH": os.environ["PATH"]})
                    self.assertEqual(result.returncode, 0)
