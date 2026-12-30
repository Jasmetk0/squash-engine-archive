"""Cross-index checks using synthetic public rows only."""
from unittest.mock import patch
import unittest

import attempt_index
import census
import pr_history
import project_memory as m

A = "1" * 40
B = "2" * 40
STAMP = "2026-03-01T00:00:00Z"
LATER = "2026-03-02T00:00:00Z"
RUN = ("7", "4", "3", STAMP, STAMP, "completed", "success", A)


class CrossIndex(unittest.TestCase):
    def test_limit_before_blob_read_and_size_check(self):
        for responses in ([b"41943040"], [b"3", b"xx"]):
            with patch.object(m, "_git", side_effect=responses) as read:
                with self.assertRaises(ValueError):
                    m.Snapshot.blob(A, "runs.tsv")
                self.assertEqual(read.call_count, len(responses))

    def test_attempt_missing_unfinished_and_outside(self):
        old = {(7, 1): ("7", "4", "1", STAMP, STAMP, "queued", "", A, STAMP),
               (8, 1): ("8", "4", "1", STAMP, STAMP, "completed", "failure", A, STAMP)}
        self.assertEqual(attempt_index.coverage({7: RUN}, old),
                         dict(runs=1, prior=2, linked=1, missing=1, outside_expected=1, unfinished=1))
        for changed in (RUN[:-1] + (B,), ("7", "3") + RUN[2:]):
            with self.assertRaises(ValueError):
                attempt_index.coverage({7: changed}, old)

    def test_old_graph_new_runs(self):
        cut = pr_history.Cut("history", B, STAMP, {}, LATER)
        row = dict(zip(m.runindex.HEADER.split(), RUN))
        self.assertEqual(pr_history.evidence(cut, "runs", 3, row, [])["observed_at"], LATER)
        self.assertEqual(pr_history.evidence(cut, "refs", 2, {"sha": A}, [])["observed_at"], STAMP)

    def test_packet_rejects_bad_link_even_on_later_page(self):
        root = f"1\tpr\tclosed\t0\t{STAMP}\t{STAMP}\t-\t-\t{A}\t0"
        snap = m.Snapshot.__new__(m.Snapshot)
        snap.sources = {}
        for lines in ([root, root], [root.replace("pr", "issue")],
                      [root.replace("-\t-", "-\t" + B)], [root.replace(A, "0"*40)]):
            snap.data = dict.fromkeys(m.ISSUE_TABLES, [])
            snap.data["timeline"] = lines
            with self.assertRaises((ValueError, census.Gap)):
                m.query("packet", number=1, snapshot=snap)

    def test_age_is_presentation_only(self):
        sources = {"runs": dict(observed_at=STAMP)}
        def rows(offset):
            yield from [{"table": "runs"}] * (2-offset)
        first = m.page("runs", sources, [], rows, limit=1, age_at=STAMP)
        last = m.page("runs", sources, [], rows, limit=1, cursor=first["next"], age_at=LATER)
        self.assertEqual(last["evidence"]["runs"]["age_s"], 86400)
        self.assertNotIn("age_s", sources["runs"])
        with self.assertRaises(ValueError):
            m.age_seconds(STAMP, LATER)
