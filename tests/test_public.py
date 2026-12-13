from pathlib import Path
import tempfile
import unittest

import public


class Projection(unittest.TestCase):
    def test_strict_file_list(self):
        out=Path(self.enterContext(tempfile.TemporaryDirectory()))
        for f in public.FILES:
            (out/f).write_bytes(b"fixture")
        (out/"other").touch()
        with self.assertRaises(ValueError):
            public.manifest(out)
        (out/"other").unlink()
        n=public.manifest(out)
        self.assertEqual(n,sum(p.stat().st_size for p in out.iterdir()))
        self.assertEqual(len((out/"SHA256SUMS").read_text().splitlines()),9)

    def test_partial_warning_and_data_minimization(self):
        counts=dict(months={"2026-01":{"pulls":2}},totals={"body":"forbidden"})
        html=public.html(dict(artifacts_complete=0,private="forbidden"),counts,{})
        self.assertIn("Neúplný",html)
        self.assertIn("2026-01",html)
        self.assertNotIn("forbidden",html)
        with self.assertRaises(ValueError):
            public.html({},dict(months={"<bad>":{}},totals={}),{})

    def test_expiry_fields_are_typed(self):
        import census
        counts=dict(months={"2026-01":{"pulls":2}},totals={})
        html=public.html(dict(),counts,{},[("2026-12-13T23:59:00Z",5,1024,314)])
        self.assertIn("2026-12-13T23:59:00Z",html)
        with self.assertRaises(census.Gap):
            public.html({},counts,{},[("<untrusted>",1,2,3)])

    def test_compact_answers_and_damaged_snapshot(self):
        import lookup
        out=Path(self.enterContext(tempfile.TemporaryDirectory()))
        for f in public.FILES:
            (out/f).touch()
        (out/"expiry.tsv").write_text("expires_at\tid\n2026-12-13T23:59:00Z\t4\n")
        public.manifest(out)
        self.assertEqual(lookup.lookup(out,due=1)[0]["id"],"4")
        (out/"expiry.tsv").write_text("broken")
        with self.assertRaises(ValueError):
            lookup.lookup(out,due=1)
