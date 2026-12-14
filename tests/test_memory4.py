"""Synthetic fixtures only. No live Git, network, private payloads or credentials."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
import sys
from contextlib import chdir

import project_memory as m


STAMP = "2026-04-04T00:00:00Z"
A = "1" * 40
B = "2" * 40


def snap(**payloads):
    obj = m.Snapshot.__new__(m.Snapshot)
    obj.data = payloads
    obj.sources = {name: dict(snapshot=A, observed_at=STAMP, file=name + ".tsv") for name in payloads}
    return obj


def timeline(n, state="closed"):
    return f"{n}\tpr\t{state}\t0\t{STAMP}\t{STAMP}\t-\t-\t{A}\t0"


class Memory(unittest.TestCase):
    def test_new_public_measurement_vocabulary(self):
        for metric, unit in list(m.bench.EXTRA_TABLE.values()) + list(m.bench.FIELDS.values()):
            m.validate("benchmarks", {"metric":metric, "unit":unit})
        with self.assertRaises(ValueError):
            m.validate("benchmarks", {"unit":"unreviewed"})
        with self.assertRaises(ValueError):
            m.validate("benchmarks", {"metric":"unreviewed"})

    def test_pagination_bound_to_filters_and_snapshot(self):
        data = snap(timeline=[timeline(i) for i in range(1, 21)])
        rows, cursor = [], None
        for _ in range(21):
            response = m.query("unmerged", snapshot=data, budget=1024, cursor=cursor, limit=7)
            self.assertLessEqual(len(m.encode(response)), 1024)
            rows.extend(r["record"]["number"] for r in response["items"])
            cursor = response["next"]
            if not cursor:
                break
        self.assertEqual(rows, list(map(str, range(1,21))))
        self.assertIsNone(cursor)
        mark = m.query("timeline", snapshot=data, limit=1)["next"]
        with self.assertRaises(ValueError):
            m.query("timeline", snapshot=data, number=1, cursor=mark)
        data.sources["timeline"]["snapshot"] = B
        with self.assertRaises(ValueError):
            m.query("timeline", snapshot=data, cursor=mark)

    def test_packet_links_are_typed_and_exact(self):
        data = snap(timeline=[timeline(7)],
                    conversations=[f"7\treview\t2\t1\t42\tAPPROVED\t{STAMP}\t1"],
                    events=[f"issues\t12\t{STAMP}\tclosed\t7\t-\t-\t-"],
                    runs=[f"{n}\t89\t1\t{STAMP}\t{STAMP}\tcompleted\tsuccess\t{sha}"
                          for n,sha in enumerate((A,B),1)],
                    benchmarks=[f"{A}\t1775001000\t{B}\t3\t1\tsave\twall\t17.1\ts\t1024\t13"])
        answer = m.query("packet", number=7, snapshot=data)
        self.assertEqual([x["link"] for x in answer["items"]], ["same_number"]*3+["same_sha"]*2)
        self.assertEqual(answer["items"][3]["record"]["id"],"1")
        self.assertEqual(answer["items"][3]["line"],3)
        self.assertEqual(answer["evidence"]["runs"]["observed_at"], STAMP)
        self.assertEqual(m.query("packet", number=8, snapshot=data)["items"], [])
        with self.assertRaises(ValueError):
            m.query("packet", number=7, snapshot=data, budget=512)

    def test_intervals_and_no_untrusted_strings(self):
        data = snap(events=[f"activity\t1\t{STAMP}\tpush\t0\t{A}\t{B}\t-"])
        self.assertEqual(m.query("events", since="2026-04-05", snapshot=data)["items"],[])
        ok = m.query("events", snapshot=data, field="type=push", until="2026-04-04", sha=B)
        self.assertEqual(len(ok["items"]),1)
        for kwargs in ({"budget":511},{"limit":101},{"sha":"--bad"},{"run":2},
                       {"since":"2026-02-29"},{"field":"text=abc"}):
            with self.assertRaises(ValueError):
                m.query("events", snapshot=data, **kwargs)
        data.data["events"][0] = data.data["events"][0].replace("push","UNREVIEWED")
        with self.assertRaises(ValueError):
            m.query("events", snapshot=data)

    def test_git_manifest_integrity_and_run_clock(self):
        raw = ("#runs-v1\t0\t1\n" + m.runindex.HEADER +
               f"\n19\t7\t3\t{STAMP}\t{STAMP}\tcompleted\tsuccess\t{A}\n").encode()
        files = {"metrics.json": json.dumps({"runs_finished_at":STAMP}).encode(), "runs.tsv": raw}
        manifest = "".join(hashlib.sha256(v).hexdigest()+"  "+k+"\n" for k,v in files.items()).encode()
        files["SHA256SUMS"] = manifest
        with patch.object(m,"_git",return_value=A.encode()), \
             patch.object(m.Snapshot,"blob",side_effect=lambda sha,name:files[name]):
            answer = m.query("runs",run=19)
            self.assertEqual(answer["evidence"]["runs"]["observed_at"],STAMP)
            self.assertEqual(answer["items"][0]["record"]["run_attempt"],"3")
            files["runs.tsv"] = raw+b"tampered"
            with self.assertRaises(ValueError):
                m.query("runs",run=19)
            files["runs.tsv"] = raw
            files["SHA256SUMS"] += manifest
            with self.assertRaises(ValueError):
                m.query("runs")

    def test_private_explicit_paging_and_generation_guard(self):
        private = Mock()
        items = [dict(sha=A, path="test.py", observed_at=STAMP),dict(sha=B, path="test.py", observed_at=STAMP)]
        def query(repo, offset=0, limit=1, **filters):
            return dict(source="sea-code.sqlite", observed_at=STAMP, complete=True,
                        rows=items[offset:offset+limit],more=offset+limit<len(items))
        private.query.side_effect=query
        with tempfile.TemporaryDirectory() as work, chdir(work), patch.dict(sys.modules,git_index=private):
            path = Path("sea-code.sqlite")
            path.write_bytes(b"fixture")
            first = m.code(symbol="score",limit=1)
            second = m.code(symbol="score",limit=1,cursor=first["next"])
            self.assertEqual(second["items"][0]["sha"], B)
            self.assertIsNone(second["next"])
            path.write_bytes(b"another generation")
            with self.assertRaises(ValueError):
                m.code(symbol="score",limit=1,cursor=first["next"])
