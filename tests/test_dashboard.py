import base64
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import dashboard


class OfflinePage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.resources = []
        self.policy = ""

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        for key in ("src", "href", "srcset", "action", "poster", "xlink:href"):
            if key in values:
                self.resources.append((tag, key))
        if values.get("http-equiv") == "Content-Security-Policy":
            self.policy = values["content"]


class DashboardTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output = Path(directory.name) / "dashboard.html"

    def read(self):
        return self.output.read_text(encoding="utf-8")

    def test_archive_counts_are_separate_and_missing_is_unknown(self):
        dashboard.render({
            "git": {"commits": 1240, "bundle_bytes": 2048}, "gaps": 0,
            "metadata": {"records": 47, "versions": 53},
            "months": {"2026-03": {"merged": 0}, "2026-01": {"pulls": 4}},
            "families": {"pulls": {"records": 45, "versions": 50}},
            "rescue": {"logs_saved": 238},
        }, self.output)
        page = self.read()
        self.assertIn("Soukromý archiv", page)
        self.assertIn("1\u202f240", page)
        self.assertIn("2,00 KiB", page)
        self.assertIn("Pull requesty</th><td>45</td><td>50</td>", page)
        self.assertIn("2026-03</th><td>—</td><td>0</td>", page)
        self.assertIn("2026-01</th><td>4</td><td>—</td>", page)
        self.assertLess(page.index("2026-01"), page.index("2026-03"))
        self.assertNotIn("2026-02", page)
        self.assertIn("Uložené logy pokusů</dt><dd>238", page)
        self.assertIn('type="search"', page)
        self.assertEqual(page.count("<figure>"), 4)
        self.assertNotIn("Inventura zdroje", page)

    def test_census_command_only_outputs_public_fields(self):
        census = self.output.with_name("inventory.json")
        census.write_text(json.dumps({
            "commits_buuk": 321, "artifacts_live_bytes": 0, "runs": 886,
            "errors": {"not-for-display": 403}, "at": "2026-12-13T21:59:59Z",
            "earliest_expiry": "2026-02-31T12:00:00Z", "buuk_sha": "a" * 40,
        }), encoding="utf-8")
        subprocess.run(
            [sys.executable, dashboard.__file__, "--census", str(census), "--output", str(self.output)],
            check=True,
        )
        page = self.read()
        self.assertIn("Inventura zdroje", page)
        self.assertIn("13. 12. 2026 · 21:59:59 UTC", page)
        self.assertNotIn("31. 02.", page)
        self.assertIn("a" * 40, page)
        self.assertIn("0 B", page)
        self.assertIn("<strong>321</strong>", page)
        self.assertIn("Hlášené chyby inventury</dt><dd>1", page)
        self.assertNotIn("not-for-display", page)
        self.assertNotIn("Soukromý archiv", page)

    def test_private_input_refused_in_public_mode_without_overwriting(self):
        dashboard.render_census({}, self.output)
        before = self.read()
        with self.assertRaises(ValueError):
            dashboard.render_census({"metadata": {"records": 2}}, self.output)
        self.assertEqual(self.read(), before)

    def test_raw_text_and_invalid_counts_never_enter_html(self):
        payload = '</script><img src="exfil" onerror="LEAK()">'
        dashboard.render({
            "families": {payload: {"records": payload, "versions": True}},
            "months": {payload: {}, "2026-20": {}, "2026-09": {"runs": -19}},
            "git": {"refs": payload}, "metadata": {"bytes": 2**64},
        }, self.output)
        page = self.read()
        self.assertNotIn("LEAK", page)
        self.assertNotIn("2026-20", page)
        self.assertNotIn("-19</", page)
        self.assertIn("Další kategorie 1</th><td>—</td><td>—</td>", page)
        dashboard.render_census({k: payload for k in ("at", "buuk_sha", "runs", "errors")}, self.output)
        self.assertNotIn("LEAK", self.read())

    def test_no_external_resources_and_csp_matches_actual_blocks(self):
        for render in (dashboard.render, dashboard.render_census):
            render({}, self.output)
            page = self.read()
            parser = OfflinePage()
            parser.feed(page)
            self.assertEqual(parser.resources, [])
            self.assertIn("default-src 'none'", parser.policy)
            self.assertNotIn("unsafe-inline", parser.policy)
            for tag in ("style", "script"):
                blocks = re.findall(f"<{tag}>(.*?)</{tag}>", page, flags=re.DOTALL)
                self.assertEqual(len(blocks), 1)
                digest = base64.b64encode(hashlib.sha256(blocks[0].encode()).digest()).decode()
                self.assertIn(f"{tag}-src 'sha256-{digest}'", parser.policy)

    def test_failed_replace_preserves_previous_dashboard(self):
        dashboard.render({}, self.output)
        before = self.read()
        with patch("dashboard.os.replace", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                dashboard.render({"gaps": 2}, self.output)
        self.assertEqual(self.read(), before)
        self.assertEqual(list(self.output.parent.iterdir()), [self.output])


if __name__ == "__main__":
    unittest.main()
