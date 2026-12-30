from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import project_memory as m
import task_packets as tasks


CUT = "2026-12-30T22:29:32Z"
EARLY = "2026-12-30T22:10:00Z"


class TaskPackets(unittest.TestCase):
    def test_exact_pins_and_traversal(self):
        for topic in tasks.PINS:
            packet = tasks.read(topic)
            self.assertTrue(packet["records"])
        with self.assertRaises(ValueError):
            tasks.read("../private")
        with tempfile.TemporaryDirectory() as work, patch.object(tasks, "ROOT", Path(work)):
            path = Path(work) / "five.json"
            path.write_bytes(b'{"unreviewed":"sensitive"}')
            with self.assertRaises(ValueError):
                tasks.query(topic="five")

    def test_two_clocks(self):
        source = tasks.query(topic="masters", as_of="2026-12-29T07:06:03Z")
        self.assertEqual([x["id"] for x in source["items"]], ["authority", "level", "atypical"])
        self.assertTrue(all(x["reviewed_later"] for x in source["items"]))
        self.assertFalse(tasks.query(topic="masters", known_by=CUT)["items"])
        self.assertFalse(tasks.query(topic="portable", focus="scale",
                                     as_of="2026-12-27T16:12:08Z")["items"])

    def test_incremental_and_stale(self):
        start = tasks.query(topic="five", as_of=EARLY, budget=8192, limit=20)
        self.assertEqual([x["id"] for x in start["items"]], ["reference", "plan", "s1", "s2"])
        self.assertTrue(start["items"][0]["older_than_day"])
        self.assertFalse(start["items"][1]["older_than_day"])
        after = tasks.query(topic="five", as_of=CUT, previous=start["evidence"]["packet_id"])
        self.assertEqual([x["id"] for x in after["items"]], ["s3", "s4"])
        mark = after["evidence"]["packet_id"]
        self.assertEqual(tasks.query(topic="five", as_of=CUT, previous=mark)["items"], [])
        for kw in (dict(topic="storage"), dict(topic="five", focus="s2"),
                   dict(topic="five", as_of=EARLY)):
            with self.assertRaises(ValueError):
                tasks.query(previous=mark, **kw)

    def test_correction_forces_refresh(self):
        old = tasks.query(topic="replay", as_of=CUT)["evidence"]["packet_id"]
        packet = tasks.read("replay")
        packet["records"][0]["facts"]["step"] = 31
        with patch.object(tasks, "read", return_value=packet), self.assertRaises(ValueError):
            tasks.query(topic="replay", previous=old)

    def test_budget_and_paging(self):
        page = tasks.query(topic="five", limit=1, as_of=CUT)
        self.assertNotIn("packet_id", page["evidence"])
        self.assertLessEqual(len(m.encode(page)), 4096)
        next_page = tasks.query(topic="five", cursor=page["next"])
        self.assertEqual(next_page["items"][0]["id"], "plan")
        self.assertEqual(next_page["evidence"]["as_of"], CUT)
        with self.assertRaises(ValueError):
            tasks.query(topic="workers", cursor=page["next"])
        with self.assertRaises(ValueError):
            tasks.query(topic="five", budget=512)

    def test_publisher_is_not_engine(self):
        sample = tasks.read("storage")["records"][0]
        self.assertFalse(tasks.query(topic="storage", target_sha=sample["lab_sha"])["items"])
        self.assertFalse(tasks.query(topic="storage",
                                     target_sha=sample["source_url"].split("/")[-1])["items"])

    def test_reference_controls(self):
        import acceptance8
        for topic, (_, stamp) in acceptance8.CASES.items():
            packet, n = acceptance8.current(topic, stamp, False)
            stats = acceptance8.score(topic, packet, n)
            self.assertEqual(stats["complete"], 4)
            self.assertEqual(stats["contradictions"], 0)
            self.assertEqual(stats["future"], 0)
            self.assertFalse(acceptance8.current(topic, stamp, True)[0]["items"])
        self.assertFalse(tasks.query(topic="decisions", as_of="2026-12-29T07:06:03Z")["items"])
        self.assertFalse(tasks.query(topic="five", focus="s5", as_of=CUT)["items"])

    def test_cli_and_previous_scope(self):
        from contextlib import redirect_stdout
        import io
        import json
        import sys
        stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        args = ["project_memory.py", "packet", "--topic", "five", "--as-of", EARLY]
        with patch.object(sys, "argv", args), redirect_stdout(stream):
            m.main()
        token = json.loads(stream.buffer.getvalue())["evidence"]["packet_id"]
        args = ["project_memory.py", "refresh-packet", "--topic", "five",
                "--as-of", CUT, "--previous", token]
        stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with patch.object(sys, "argv", args), redirect_stdout(stream):
            m.main()
        self.assertEqual([x["id"] for x in json.loads(stream.buffer.getvalue())["items"]], ["s3", "s4"])

    def test_late_fifth_season_and_job_are_separate(self):
        old = tasks.query(topic="five", as_of=CUT, budget=8192, limit=20)
        self.assertEqual(len(old["items"]), 6)
        delta = tasks.query(topic="five", as_of="2026-12-30T22:39:15Z",
                            previous=old["evidence"]["packet_id"])
        self.assertEqual([x["id"] for x in delta["items"]], ["s5", "totals", "job"])
        self.assertEqual(delta["items"][0]["facts"]["wall_s"], 610.2)
        self.assertEqual(delta["items"][2]["facts"]["status"], "failure")
        self.assertIsNone(delta["items"][2]["facts"]["cause"])
        self.assertEqual(tasks.query(topic="five", as_of=CUT, focus="job")["items"], [])

    def test_short_first_page_does_not_hide_gate(self):
        page = tasks.query(topic="five", limit=1, as_of="2026-12-30T22:39:15Z")
        self.assertEqual(page["evidence"]["failed_gates"], ["totals", "job"])
        self.assertTrue(page["next"])
        self.assertFalse(tasks.query(topic="five", as_of=CUT)["evidence"]["failed_gates"])

    def test_second_delta_does_not_promote_hypothesis(self):
        middle = tasks.query(topic="five", as_of="2026-12-30T22:39:15Z", budget=8192, limit=20)
        late = tasks.query(topic="five", as_of="2026-12-30T22:45:15Z",
                           previous=middle["evidence"]["packet_id"])
        self.assertEqual([x["id"] for x in late["items"]], ["review", "expiry"])
        self.assertIsNone(late["items"][0]["facts"]["s0_complete"])
        self.assertEqual(late["items"][1]["facts"]["retained_bytes"], 0)

    def test_latest_cut_on_short_pages(self):
        opts = dict(topic="five", limit=1, as_of="2026-12-30T22:45:15Z")
        page = tasks.query(**opts)
        expected = ["totals", "job", "review"]
        for index in range(11):
            self.assertEqual(page["evidence"]["failed_gates"], expected)
            self.assertEqual(len(page["items"]), 1)
            if index < 10:
                self.assertIsNotNone(page["next"])
                page = tasks.query(cursor=page["next"], **opts)
        self.assertIsNone(page["next"])
        self.assertIn("packet_id", page["evidence"])
