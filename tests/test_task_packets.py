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
