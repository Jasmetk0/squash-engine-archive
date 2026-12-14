from decimal import Decimal
import unittest
from unittest.mock import patch

import benchmark_index as bench
import markdown_context as md


def table(head, *rows):
    return "\n".join(["| "+" | ".join(head)+" |",
                       "| "+" | ".join("---" for _ in head)+" |",
                       *["| "+" | ".join(row)+" |" for row in rows]])


class MarkdownTests(unittest.TestCase):
    def test_numeric_formats(self):
        for value, expected, mode in (("2.50","2.50","plain"),("2,50","2.50","decimal_comma"),
                                      ("12 345","12345","grouped"),("1\u202f234\u202f567,5","1234567.5","grouped"),
                                      ("`2,5`","2.5","decimal_comma")):
            self.assertEqual(md.scalar(value),(Decimal(expected),mode))

    def test_ambiguous_values_rejected(self):
        for value in ("1,234","1,234,567","1 23","1.234,56","~3","1-2","3 / 4","-1","4 s","1e3","NaN",""):
            with self.subTest(value=value):
                self.assertIsNone(md.scalar(value))

    def test_explicit_header_units_and_arms(self):
        self.assertEqual(md.metric_header("CPU A (s)"),("a_cpu","s"))
        self.assertEqual(md.metric_header("g peak rss mib"),("g_peak_rss","MiB"))
        self.assertEqual(md.metric_header("rss b (kib)"),("b_rss","KiB"))
        for header in ("cpu","rss","cpu mib","rss s","a cpu b s","rss MB"):
            self.assertIsNone(md.metric_header(header))

    def test_table_requires_separator(self):
        text = "| cpu s |\n| 2 |"
        self.assertEqual(list(md.tables(text)),[])

    def test_fenced_and_escaped_tables_excluded(self):
        text = table(["cpu s"],["2"])
        self.assertEqual(list(md.tables("```md\n"+text+"\n```")),[])
        self.assertIsNone(md.cells("| a \\| b | 2 |"))

    def test_explicit_context(self):
        text = table(["počet hráčů","týden","operace","cpu a (s)"],["1040","W16","save","2,50"])
        rows = list(md.extract(text,md.Counter()))
        self.assertEqual(rows[0][2:],("a_cpu","s",Decimal("2.50"),"decimal_comma","save",1040,16))

    def test_no_context_from_prose_or_ambiguous_aliases(self):
        text = "256 players W16\n"+table(["players","player count","week","cpu s"],["256","1040","16","2"])
        rows = list(md.extract(text,md.Counter()))
        self.assertEqual(rows[0][-3:],("unspecified",0,16))

    def test_duplicate_normalized_columns_excluded(self):
        text = table(["a cpu s","cpu a (s)"],["1","2"])
        stats = md.Counter()
        self.assertEqual(list(md.extract(text,stats)),[])
        self.assertEqual(stats["ambiguous_columns"],2)

    def test_column_and_line_locators(self):
        text = "intro\n"+table(["operation","a wall s","b wall s"],["save","1","2"])
        rows = list(md.extract(text,md.Counter()))
        self.assertEqual([r[:2] for r in rows],[(4,2),(4,3)])

    def test_legacy_overlap_counted_not_added(self):
        text = table(["operation","a wall s","b wall s"],["save","1","2"])
        stats = md.inspect(text,b"report.md")
        self.assertEqual(stats["explicit_cells"],2)
        self.assertEqual(stats["matched_legacy"],2)
        self.assertEqual(stats["additional_explicit_cells"],0)

    def test_localized_additional_measurements(self):
        text = table(["operation","cpu a (s)","rss b (kib)"],["save","1,50","12 345"])
        stats = md.inspect(text,b"report.md")
        self.assertEqual(stats["additional_explicit_cells"],2)
        self.assertEqual(stats["additional_decimal_comma"],1)
        self.assertEqual(stats["additional_grouped"],1)

    def test_legacy_not_matched_remains_separate(self):
        text = table(["operation","before","after"],["save","2 s","1 s"])
        stats = md.inspect(text,b"report.md")
        self.assertEqual(stats["legacy_measurements"],2)
        self.assertEqual(stats["legacy_not_matched"],2)
        self.assertEqual(stats["explicit_cells"],0)

    def test_audit_aggregate_only(self):
        oid = b"a"*40
        catalog = {oid:(1,"b"*40,b"docs/diagnostics/test.md")}
        raw = table(["operation","cpu s"],["save","1,5"]).encode()
        with patch.object(md.objects,"git_dir",return_value="repo"), \
             patch.object(bench,"git",return_value=b"true\n"), \
             patch.object(bench,"history",return_value=catalog), \
             patch.object(bench,"blobs",return_value=iter([(oid,raw)])):
            result = md.audit("repo")
        self.assertEqual(result["read_blobs"],1)
        self.assertEqual(result["additional_explicit_cells"],1)
        self.assertEqual(result["automatically_comparable_measurements"],0)
        self.assertNotIn("docs/diagnostics",str(result))


if __name__=="__main__":
    unittest.main()
