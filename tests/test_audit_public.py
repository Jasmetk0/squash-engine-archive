from pathlib import Path
import tempfile
import unittest
import audit_public as a
import public


class Audit(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file=self.root/"data.tsv"

    def test_graph_merge_counts_once_and_fails_on_cycle_or_hole(self):
        x,y,z="a"*40,"b"*40,"c"*40
        header="commit_sha\tparent_shas\tcommitter_unix\n"
        self.file.write_text(header+f"{x}\t{y} {z}\t1\n{y}\t{z}\t2\n{z}\t\t3\n")
        self.assertEqual(a.reachable(a.graph(self.file),x),3)
        for tail in ("",f"{y}\t{x}\t2\n"):
            self.file.write_text(header+f"{x}\t{y}\t1\n"+tail)
            with self.assertRaises(ValueError):
                a.graph(self.file)

    def test_verify_manifest_after_transfer(self):
        for name in public.FILES:
            (self.root/name).write_bytes(b"fixture")
        self.assertEqual(public.manifest(self.root),a.checksums(self.root))
        (self.root/"runs.tsv").write_bytes(b"truncated")
        with self.assertRaises(ValueError):
            a.checksums(self.root)

    def test_expiry_counts_cannot_double_count_ids(self):
        header="expires_at\tid\tsize_in_bytes\trun_id\n"
        row="2026-01-02T00:00:00Z\t45\t65536\t456\n"
        report=dict(at="2026-01-01T00:00:00Z",artifacts_complete=0,artifacts_observed_live=1,
                    artifacts_observed_live_bytes=65536,artifacts_observed_expiring_24h=1,
                    artifacts_observed_expiring_7d=1)
        self.file.write_text(header+row)
        self.assertEqual(a.deadlines(self.file,report)[24],[1,65536])
        self.file.write_text(header+row*2)
        with self.assertRaises(ValueError):
            a.deadlines(self.file,report)
