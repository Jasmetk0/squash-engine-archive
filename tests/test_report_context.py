import unittest
from unittest.mock import patch

import benchmark_index as bench
import report_context as context


MEASUREMENT = ("save", "wall", "10", "s", 0, 0)


class ContextTests(unittest.TestCase):
    def test_exact_local_aliases(self):
        row = dict(n_players=1040, week_number=16, seed=0, repetitions=3)
        for key, value in (("players",1040),("week",16),("seed",0),("sample_count",3)):
            self.assertEqual(context.field(row,key),("direct",value))

    def test_explicit_child_context_is_candidate(self):
        row = {"scenario":{"players":256,"week":16},
               "environment":{"platform":"Linux"}}
        self.assertEqual(context.field(row,"players"),("nested_candidate",256))
        self.assertEqual(context.field(row,"platform"),("nested_candidate","linux"))

    def test_conflict_never_overridden(self):
        row = {"players":256,"scenario":{"players":1040}}
        self.assertEqual(context.field(row,"players"),("conflict",None))
        self.assertEqual(context.field({"players":256,"player_count":1040},"players"),
                         ("conflict",None))

    def test_agreeing_aliases(self):
        self.assertEqual(context.field({"players":256,"scenario":{"player_count":256}},
                                       "players"),("direct",256))

    def test_invalid_is_not_ignored(self):
        for value in (True, "256", 0, -1, 1000001, [256], None):
            with self.subTest(value=value):
                self.assertEqual(context.field({"players":value},"players"),("invalid",None))
        self.assertEqual(context.field({"players":256,"player_count":"256"},"players"),
                         ("invalid",None))

    def test_no_prose_or_ancestor_inheritance(self):
        row = {"case":"1040 players week 16","other":{"players":1040},
               "scenario":{"inner":{"week":16}},"target_week":16}
        self.assertEqual(context.field(row,"players"),("absent",None))
        self.assertEqual(context.field(row,"week"),("absent",None))
        pairs = list(bench.json_metrics('{"players":256,"steps":[{"wall_s":1}]}',
                                        False, details=True))
        self.assertEqual(context.field(pairs[0][1],"players"),("absent",None))

    def test_revision_requires_explicit_full_nonzero_sha(self):
        sha = "a"*40
        self.assertEqual(context.field({"git_sha":sha},"declared_revision"),("absent",None))
        self.assertEqual(context.field({"measured_sha":sha},"declared_revision"),("direct",sha))
        self.assertEqual(context.field({"tested_sha":"0"*40},"declared_revision"),("invalid",None))

    def test_configuration_presence_not_comparability(self):
        self.assertEqual(context.configuration({"config":{"x":1}}),"direct")
        self.assertEqual(context.configuration({"config":{}}),"invalid")
        self.assertEqual(context.configuration({"config":{"x":1},"configuration":{"x":2}}),
                         "conflict")

    def test_warmup_and_platform_not_inferred(self):
        self.assertEqual(context.field({"warmup":True},"warmup_state"),("absent",None))
        self.assertEqual(context.field({"warmup_state":"cold"},"warmup_state"),("direct","cold"))
        self.assertEqual(context.field({"platform":"Linux-hostname"},"platform"),("invalid",None))

    def test_census_counts_recovery_and_scenario(self):
        census = context.Census()
        census.add(MEASUREMENT, {"scenario":{"players":256,"week":16}})
        census.add(MEASUREMENT, {"players":1040,"week":16,"config":{"x":1}})
        result = census.result()
        self.assertEqual(result["measurements"],2)
        self.assertEqual(result["scenario_candidates"],2)
        self.assertEqual(result["direct_scenario_candidates"],1)
        self.assertEqual(result["additional_explicit_candidates"],
                         {"players_direct":1,"players_nested_candidate":1,
                          "week_direct":1,"week_nested_candidate":1})
        self.assertEqual(result["automatically_comparable_measurements"],0)

    def test_no_false_recovery_of_existing_field(self):
        census = context.Census()
        census.add(("save","wall","10","s",256,16),{"players":256,"week":16})
        result = census.result()
        self.assertEqual(result["original_parser_fields"],{"players":1,"week":1})
        self.assertEqual(result["additional_explicit_candidates"],{})

    def test_audit_uses_actual_measurement_objects_and_aggregate_only(self):
        oid = b"a"*40
        catalog = {oid:(1,"b"*40,b"docs/diagnostics/test.json")}
        raw = b'{"steps":[{"wall_s":1,"players":256,"week":16,"operation":"save","secret":"not returned"}]}'
        with patch.object(context.objects,"git_dir",return_value="repo"), \
             patch.object(bench,"git",return_value=b"true\n"), \
             patch.object(bench,"history",return_value=catalog), \
             patch.object(bench,"blobs",return_value=iter([(oid,raw)])):
            result = context.audit("repo")
        self.assertEqual(result["measurements"],1)
        self.assertEqual(result["direct_scenario_candidates"],1)
        self.assertEqual(result["formats"]["json"]["read_blobs"],1)
        self.assertNotIn("not returned",str(result))


if __name__ == "__main__":
    unittest.main()
