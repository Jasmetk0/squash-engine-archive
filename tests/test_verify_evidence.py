from pathlib import Path
import tempfile
from unittest import TestCase
import json

import evidence
import verify_evidence as verify


class Audit(TestCase):
    def test_hash_and_resealed_duplicate_are_both_rejected(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root/"README.md").touch()
        path=root/"events.tsv"
        row="feed\t7\t2026-03-29T11:41:36Z\tPushEvent\t0\t-\t-\t-\n"
        header=evidence.activity.HEADER
        path.write_text(header+row)
        (root/"metrics.json").write_text(json.dumps({"sources":{"feed":{"rows":1}}}))
        evidence.manifest(root,"events")
        self.assertEqual(verify.check(root,"events"),{"feed":1})
        path.write_text(header+row+row)
        with self.assertRaises(ValueError):
            verify.check(root,"events")
        (root/"SHA256SUMS").unlink()
        evidence.manifest(root,"events")
        with self.assertRaises(ValueError):
            verify.check(root,"events")

    def test_resealed_untyped_values_are_rejected(self):
        for label in ("private text", "closed", "PushEvent\textra"):
            root=Path(self.enterContext(tempfile.TemporaryDirectory()))
            (root/"README.md").touch()
            row=f"feed\t7\t2026-03-29T11:41:36Z\t{label}\t0\t-\t-\t-\n"
            (root/"events.tsv").write_text(evidence.activity.HEADER+row)
            (root/"metrics.json").write_text(json.dumps({"sources":{"feed":{"rows":1}}}))
            evidence.manifest(root,"events")
            with self.assertRaises(ValueError):
                verify.check(root,"events")
