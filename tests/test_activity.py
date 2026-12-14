from unittest import TestCase
import tempfile
from pathlib import Path
import census
import activity as a


class EventTests(TestCase):
    def test_current_api_timestamp(self):
        row=a.project("activity",dict(id=4,ref="private",timestamp="2026-01-01T01:00:00Z",
                    activity_type="push",after="b"*40))
        self.assertEqual(row[2:4],("2026-01-01T01:00:00Z","push"))

    def test_strict_scope_and_cursor(self):
        for target in ("https://bad.example/repositories/1195215286/activity?after=c",
                       "https://api.github.com/repositories/1195215286/issues?after=c",
                       "https://api.github.com/repositories/1195215286/activity?token=c"):
            with self.assertRaises(census.Gap):
                a.following("/activity",'<'+target+'>; rel="next"')
        self.assertEqual(a.following("/activity",'<https://api.github.com/repositories/1195215286/activity?after=abc>; rel="next"')["after"],"abc")

    def test_privacy_and_dates(self):
        row=a.project("activity",dict(id=4,ref="private",pushed_at="2026-01-01T01:00:00Z",
                    activity_type="private",after="a"*40,actor={"login":"private"}))
        self.assertEqual(row[3],"other")
        self.assertNotIn("private","\t".join(row))
        with self.assertRaises(census.Gap):
            a.project("feed",dict(id=3,created_at=row[2],type="PushEvent",public=False,repo={"id":1195215286}))

    def test_deduplicate_and_count_unparsed(self):
        class Fake:
            limit=30
            requests=0
            stop=False
            def get(self,path,**options):
                if path==census.BASE:
                    return dict(id=1195215286,private=False,visibility="public",full_name=census.REPO),""
                if path.endswith("issues/events"):
                    item=dict(id=7,created_at="2026-12-01T03:00:01Z",event="closed",issue={"number":22})
                    return [item,item,{}],""
                return [],""
        with tempfile.TemporaryDirectory() as d:
            output=Path(d)/"events.tsv"
            result=a.collect(Fake(),output)
            self.assertEqual(result["issues"]["rows"],1)
            self.assertEqual(result["issues"]["duplicates"],1)
            self.assertEqual(result["issues"]["gaps"],1)
