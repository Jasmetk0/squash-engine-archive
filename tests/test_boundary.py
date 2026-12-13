import sqlite3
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
