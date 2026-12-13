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
