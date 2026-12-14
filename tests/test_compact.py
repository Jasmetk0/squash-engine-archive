from unittest import TestCase
from unittest.mock import patch
import lookup

class Compact(TestCase):
    def test_project_specific_lookups(self):
        tables={"daily.tsv":["date\tcommits","2026-03-29\t5","2026-03-30\t92"],
                "conversations.tsv":["number\tkind\tstate","8\tpr\tMERGED","8\treview\tAPPROVED",
                                     "8\treview\tAPPROVED","9\tissue\tOPEN"],
                "runs.tsv":["#runs-v1\t0\t1","id\tstatus","8\tcompleted"]}
        with patch("lookup.read_checked",side_effect=lambda root,p:tables[p]):
            self.assertEqual(lookup.lookup(None,day="2026-03-30"),[{"commits":92}])
            self.assertEqual(lookup.lookup(None,discussion=8),[{"pr_MERGED":1,"review_APPROVED":2}])
            self.assertEqual(lookup.lookup(None,run=8),[{"id":"8","status":"completed"}])
            self.assertEqual(lookup.lookup(None,discussion=10),[])
            with self.assertRaises(ValueError):
                lookup.lookup(None,day="not-a-date")
