import unittest

import pr_history as history
import project_memory as memory


EARLY = "2026-12-13T20:00:00Z"
LATE = "2026-12-14T20:00:00Z"
HEAD = "a"*40
REVISED = "b"*40
TEST = "c"*40
MERGE = "d"*40
OTHER = "e"*40


def tsv(name, records):
    header = "\t".join(memory.TABLES[name][1].split())
    prefix = "#runs-v1\t0\t"+str(len(records))+"\n" if name == "runs" else ""
    return (prefix+header+"\n"+"".join("\t".join(r)+"\n" for r in records)).encode("ascii")


def root(head=HEAD, merge="-", *, number="123", state="open", kind="pr"):
    end = LATE if state != "open" else "-"
    merged = LATE if state == "merged" else "-"
    return (number, kind, state, "0", EARLY, end, merged, merge, head, "0")


def run(sha, rid="456", conclusion="failure"):
    return (rid, "789", "1", EARLY, LATE, "completed", conclusion, sha)


def cut(branch="history", *, sha="1"*40, stamp=EARLY, **tables):
    return history.Cut(branch, sha, stamp, {k+".tsv": tsv(k, v) for k,v in tables.items()})


def history_cut(*, root_rows=(), refs=(), runs=(), commits=(), **kw):
    return cut(timeline=root_rows, refs=refs, runs=runs, commits=commits, **kw)


class PRHistoryTests(unittest.TestCase):
    def test_old_head_keeps_old_run_even_in_later_snapshot(self):
        old = history_cut(root_rows=[root()])
        new = history_cut(sha="2"*40, stamp=LATE, root_rows=[root(REVISED)],
                          runs=[run(HEAD), run(REVISED, "457", "success"), run(OTHER, "458")])
        summary, rows = history.assemble([new, old], "123")
        self.assertEqual(summary["revision_identities"], 2)
        self.assertEqual(summary["table_observations"]["runs"], 2)
        self.assertEqual([r["record"]["id"] for r in rows if r["table"]=="runs"], ["456","457"])
        self.assertEqual(rows[0]["snapshot"], old.sha)

    def test_test_merge_not_claimed_actual_merge(self):
        c = history_cut(root_rows=[root()], refs=[("pull_merge","123",TEST)],
                        runs=[run(TEST)])
        summary, rows = history.assemble([c], "123")
        self.assertEqual(summary["role_counts"]["observed_actual_merge"], 0)
        self.assertEqual(summary["role_counts"]["observed_test_merge_ref"], 1)
        self.assertEqual([r["links"] for r in rows if r["table"]=="runs"],
                         [["head_sha_equals_observed_test_merge_ref"]])

    def test_actual_merge_has_own_role(self):
        c = history_cut(root_rows=[root(HEAD,MERGE,state="merged")], runs=[run(MERGE)])
        summary, rows = history.assemble([c], "123")
        self.assertEqual(summary["role_counts"]["observed_actual_merge"], 1)
        self.assertIn("head_sha_equals_observed_actual_merge", rows[0]["links"])

    def test_same_run_in_two_cuts_remains_two_observations(self):
        cuts = [history_cut(root_rows=[root()], runs=[run(HEAD)]),
                history_cut(sha="2"*40,stamp=LATE,root_rows=[root()],runs=[run(HEAD)])]
        summary, _ = history.assemble(cuts, "123")
        self.assertEqual(summary["table_observations"]["runs"], 2)
        self.assertEqual(summary["revision_identities"], 1)

    def test_exact_number_not_prefix_or_other_ref(self):
        c = history_cut(root_rows=[root(number="1234")], refs=[("pull_head","1234",HEAD)],
                        runs=[run(HEAD)])
        summary, rows = history.assemble([c], "123")
        self.assertFalse(summary["root_observed"])
        self.assertEqual(rows, [])

    def test_duplicate_roots_and_issue_are_rejected(self):
        for records in ([root(),root()], [root("-",kind="issue")]):
            with self.subTest(records=records), self.assertRaises(ValueError):
                history.assemble([history_cut(root_rows=records)], "123")

    def test_only_exact_report_revision_not_blob_identity(self):
        c = history_cut(root_rows=[root()])
        report = cut("statistics",sha="2"*40,timeline=[root()],
                     reports=[(HEAD,"1797087991",OTHER,"json","unparsed","5","0","0"),
                              (OTHER,"1797087991",HEAD,"json","unparsed","5","0","0")],
                     benchmarks=[])
        summary, rows = history.assemble([c,report], "123")
        self.assertEqual(summary["table_observations"]["reports"], 1)
        self.assertEqual([r["links"] for r in rows if r["table"]=="reports"],
                         [["commit_sha_equals_observed_pr_head"]])

    def test_event_has_both_exact_sha_and_number_evidence(self):
        links = history.related("events", {"number":"123","before":HEAD,"after":OTHER},
                                "123", {HEAD:{"observed_pr_head"}})
        self.assertEqual(links, {"exact_pr_number","before_equals_observed_pr_head"})

    def test_cursor_preserves_observations_and_bounds(self):
        summary, rows = history.assemble([history_cut(root_rows=[root()],runs=[run(HEAD)])],"123")
        def page(cursor=None, meta=summary):
            return memory.page("pr_history",meta,["123"],lambda offset:iter(rows[offset:]),
                               1,4096,cursor)
        first = page()
        second = page(first["next"])
        self.assertEqual(first["items"]+second["items"],rows)
        self.assertIsNone(second["next"])
        self.assertLessEqual(len(memory.encode(first)),4096)
        with self.assertRaises(ValueError):
            page(first["next"],dict(summary,root_observations=99))

    def test_malformed_selected_record_fails_closed(self):
        c = history_cut(root_rows=[root()],runs=[run(HEAD,conclusion="arbitrary raw text")])
        with self.assertRaises(ValueError):
            history.assemble([c],"123")


if __name__ == "__main__":
    unittest.main()
