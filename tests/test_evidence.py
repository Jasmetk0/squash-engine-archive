from collections import Counter
import tempfile
from pathlib import Path
import unittest

import discussions
from evidence import conversation_check, manifest


class Publication(unittest.TestCase):
    def setUp(self):
        self.home=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path=self.home/"conversations.tsv"

    def test_graph_cross_reference_and_public_bounds(self):
        first="22\tpr\t1\t0\t0\tOPEN\t2026-03-29T11:41:36Z\t0\n"
        second="22\tthread\t2\t1\t0\tRESOLVED\t-\t0\n"
        stats=Counter(pulls=1,threads=1)
        self.path.write_bytes((discussions.HEADER+first+second).encode())
        self.assertEqual(conversation_check(self.path,stats)["thread_resolved"],1)
        for bad in (second.replace("22","23"),second.replace("RESOLVED","free-text")):
            self.path.write_bytes((discussions.HEADER+first+bad).encode())
            with self.assertRaises(ValueError):
                conversation_check(self.path,stats)

    def test_no_extra_files(self):
        for p in (self.path,self.home/"metrics.json",self.home/"README.md",self.home/"unexpected"):
            p.touch()
        with self.assertRaises(ValueError):
            manifest(self.home,"conversations")
        (self.home/"unexpected").unlink()
        self.assertGreater(manifest(self.home,"conversations"),0)
