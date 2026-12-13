import json
from unittest import TestCase
from unittest.mock import patch

import census
import merges
from timeline import Row

STAMP="2026-10-12T10:00:00Z"


class Merges(TestCase):
    def setUp(self):
        self.rows={5:Row(5,"pr","merged",0,STAMP,STAMP,STAMP,"-","a"*40,0)}
        self.client=census.Client("synthetic")
        self.repo=dict(databaseId=1195215286,nameWithOwner=census.REPO,isPrivate=False,
            pullRequests=dict(nodes=[dict(number=5,mergedAt=STAMP,mergeCommit=dict(oid="c"*40))],
                              pageInfo=dict(hasNextPage=False)))
        self.get=self.enterContext(patch("merges.request"))

    def collect(self):
        self.get.return_value=(200,{},json.dumps(dict(data=dict(repository=self.repo))).encode())
        merges.complete(self.client,self.rows)

    def test_only_match_same_number_and_merge_instant(self):
        self.repo["pullRequests"]["nodes"][0]["mergedAt"]="2026-11-12T10:00:00Z"
        self.collect()
        self.assertEqual(self.rows[5].merge_sha,"-")
        self.repo["pullRequests"]["nodes"][0]["mergedAt"]=STAMP
        self.collect()
        self.assertEqual(self.rows[5].merge_sha,"c"*40)
        self.assertNotIn("mutation",merges.QUERY)

    def test_private_or_malformed_never_enters_projection(self):
        self.repo["isPrivate"]=True
        with self.assertRaises(census.Gap):
            self.collect()
        self.repo["isPrivate"]=False
        self.repo["pullRequests"]["nodes"][0]["mergeCommit"]["oid"]="untrusted"
        with self.assertRaises(census.Gap):
            self.collect()
        self.assertEqual(self.rows[5].merge_sha,"-")

    def test_no_access_keeps_missing_marker(self):
        self.get.return_value=(403,{},b"")
        merges.complete(self.client,self.rows)
        self.assertEqual(self.rows[5].merge_sha,"-")
