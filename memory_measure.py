"""Public benchmark only. No raw records, source code, task text or private data."""
import json
import sys
import time

import project_memory as memory
from ledger import require


def measure():
    cases = (
        ("timeline", {"number": 2169}),
        ("packet", {"number": 2169}),
        ("daily", {"since": "2026-10-05", "until": "2026-10-05"}),
        ("runs", {"run": 23940300387}),
        ("events", {"field": "type=force_push"}),
        ("benchmarks", {"field": "operation=save"}),
        ("unmerged", {}),
        ("coverage", {"limit": 10, "budget": 8192}),
    )
    for index, (topic, params) in enumerate(cases, 1):
        start = time.perf_counter_ns()
        snapshot = memory.Snapshot(memory.selected(topic))
        ready = time.perf_counter_ns()
        result = memory.query(topic, **params, snapshot=snapshot)
        output = memory.encode(result)
        elapsed = time.perf_counter_ns()
        require(bool(result["items"]))
        print(json.dumps(dict(case=index, rows=len(result["items"]),
                              more=int(result["next"] is not None), input_bytes=snapshot.size,
                              output_bytes=len(output), load_us=(ready-start)//1000,
                              query_us=(elapsed-ready)//1000)), flush=True)
    total = 0
    for name in memory.TABLES:
        for _, row in snapshot.rows(name):
            memory.validate(name, row)
            total += 1
    print(json.dumps(dict(checked_public_rows=total)))


if __name__ == "__main__":
    try:
        measure()
    except Exception:
        sys.exit("Public query measurement failed safely.")
