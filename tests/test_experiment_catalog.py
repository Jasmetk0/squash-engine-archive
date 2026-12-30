import unittest
from unittest.mock import patch

import experiment_catalog as catalog
import project_memory as memory


def measurement(**overrides):
    values = {k: "3"*64 for k in catalog.HASHES}
    values.update(platform="linux", statistic="median", warmup="cold", samples=3,
                  operation="save", metric="wall", unit="s", players=1040,
                  season_from=1, season_to=1, week_from=1, week_to=52, value="19.50")
    return dict(values, **overrides)


def trial(i, **overrides):
    row = dict(id=i, number=100, kind="issue", comment=1000+i, subsystem="simulation",
               observed_at="2026-12-30T00:00:00Z", updated_at="2026-12-29T00:00:00Z",
               test="performance", outcome="passed", variant="candidate",
               quality="verified", engine_sha=str(i)*40, alternative_to=None,
               decision="unknown", benchmark=measurement())
    return dict(row, **overrides)


class Synthetic:
    def __init__(self):
        self.sources = {name: dict(snapshot="a"*40, file=name+".tsv",
                                   observed_at="2026-12-30T00:00:00Z")
                        for name in ("reports", "benchmarks")}
        shared = dict(commit_sha="b"*40, committer_unix="1234", blob_sha="c"*40)
        self.reports = [dict(shared, format="md", status="indexed", bytes="10",
                             measurements="1", invalid="0")]
        self.benchmarks = [dict(shared, line="5", ordinal="1", operation="save",
                                metric="wall", unit="s", players="0", week="1", value="10")]

    def rows(self, name):
        return enumerate(getattr(self, name), 2)


class CatalogTests(unittest.TestCase):
    def test_public_scoped_observations(self):
        rows = {r["id"]: r for r in catalog.related(number=2488, subsystem="replay")}
        self.assertEqual(rows[2]["decision"], "hold")
        self.assertEqual(rows[3]["decision"], "recommend_against")
        self.assertEqual(rows[4]["alternative_to"], 2)
        self.assertEqual((rows[4]["outcome"], rows[4]["decision"]), ("passed", "unknown"))
        self.assertTrue(rows[3]["source_url"].endswith("/issues/2488#issuecomment-8234386942"))
        self.assertIsNone(rows[4]["engine_sha"])
        self.assertFalse(catalog.query(comparable=2)["evidence"]["anchor_eligible"])

    def test_missing_is_not_a_failed_test(self):
        with patch.object(catalog, "REVIEWED", [trial(1, outcome="unavailable", benchmark=None)]):
            self.assertEqual(catalog.query(field="outcome=failed")["items"], [])
            self.assertEqual(len(catalog.query(field="outcome=unavailable")["items"]), 1)

    def test_catalog_link_preserves_publisher_only(self):
        snap = Synthetic()
        result = catalog.query(snapshot=snap, field="operation=save")
        item = result["items"][0]
        self.assertEqual(item["record"]["commit_sha"], "b"*40)
        self.assertIsNone(item["engine_sha"])
        self.assertEqual(item["public_gaps"], ("players",))
        self.assertTrue(item["source_url"].endswith("/benchmarks.tsv#L2"))
        self.assertEqual(catalog.query(sha="b"*40, snapshot=snap)["items"], [])

    def test_catalog_integrity_before_emission(self):
        snap = Synthetic()
        snap.benchmarks.append(snap.benchmarks[0])
        with self.assertRaises(ValueError):
            catalog.query(snapshot=snap, field="metric=wall")

    def test_closed_schema(self):
        for row in (trial(1, email="hidden"), trial(1, number=True), trial(1, engine_sha="0"*40),
                    trial(1, decision="published"), trial(1, comment=0), trial(1, alternative_to=1),
                    trial(1, updated_at="2027-01-01T00:00:00Z"), trial(1, outcome="failed"),
                    trial(1, benchmark=measurement(extra="hidden")),
                    trial(1, benchmark=measurement(metric="wall", unit="MiB")),
                    trial(1, benchmark=measurement(week_from=53)),
                    trial(1, benchmark=measurement(value="NaN")),
                    trial(1, benchmark=measurement(players=False)),
                    trial(1, benchmark=measurement(hardware=None))):
            with patch.object(catalog, "REVIEWED", [row]), self.assertRaises(ValueError):
                catalog.validated()

    def test_distinct_observations_only(self):
        for rows in ([trial(1), trial(1)], [trial(1), trial(1, id=2)]):
            with patch.object(catalog, "REVIEWED", rows), self.assertRaises(ValueError):
                catalog.validated()

    def test_compatible_without_inferring_gain(self):
        with patch.object(catalog, "REVIEWED", [trial(1), trial(2, benchmark=measurement(value="9"))]):
            result = catalog.query(comparable=1, sha="2"*40, field="players=1040")
            self.assertEqual([x["record"]["id"] for x in result["items"]], [2])
            self.assertEqual(result["evidence"]["comparison"], "context_match_only")
            self.assertEqual(catalog.query(comparable=1, field="players=256")["items"], [])

    def test_context_must_match_exactly(self):
        changes = dict.fromkeys(catalog.HASHES, "f"*64)
        changes.update(players=500, season_from=1, season_to=2, week_from=2, week_to=40,
                       samples=4, platform="windows", operation="whole", statistic="mean",
                       warmup="warm", metric="cpu", unit="ms")
        self.assertEqual(set(changes), set(catalog.CONTEXT))
        for key, value in changes.items():
            first = measurement(season_to=3) if key == "season_from" else measurement()
            other = dict(first, **{key: 2 if key == "season_from" else value})
            pair = [trial(1, benchmark=first), trial(2, benchmark=other)]
            with self.subTest(key=key), patch.object(catalog, "REVIEWED", pair):
                self.assertEqual(catalog.query(comparable=1)["items"], [])

    def test_unverified_or_same_source(self):
        for other in (trial(2, engine_sha=None), trial(2, engine_sha="1"*40),
                      trial(2, quality="reported"), trial(2, subsystem="rng"),
                      trial(2, comment=1001)):
            with patch.object(catalog, "REVIEWED", [trial(1), other]):
                self.assertEqual(catalog.query(comparable=1)["items"], [])

    def test_bound_pagination_and_arguments(self):
        with patch.object(catalog, "REVIEWED", [trial(1), trial(2)]):
            page = catalog.query(number=100, limit=1)
            self.assertLessEqual(len(memory.encode(page)), 4096)
            follow = catalog.query(number=100, cursor=page["next"])
            self.assertEqual(follow["items"][0]["record"]["id"], 2)
            for args in (dict(number=101, cursor=page["next"]), dict(number=100, budget=512),
                         dict(comparable=0), dict(comparable=3), dict(field="players=-1"),
                         dict(field="path=raw"), dict(subsystem="unreviewed")):
                with self.assertRaises(ValueError):
                    catalog.query(**args)
        with patch.object(catalog, "REVIEWED", [trial(1)]), self.assertRaises(ValueError):
            catalog.query(number=100, cursor=page["next"])
