"""Offline Phase 8 checks on public local refs. Only allowlisted aggregates leave the process."""
import json
import sys
import time

import context8
import engineering_periods
import experiment_catalog
import project_memory as m
from ledger import require


def measure():
    cases = (
        ("context_pr", context8.query, context8.TABLES, dict(number=2169)),
        ("context_issue", context8.query, context8.TABLES, dict(number=2488)),
        ("context_replay", context8.query, context8.selected(subsystem="replay"), dict(subsystem="replay")),
        ("save", experiment_catalog.query, ("benchmarks", "reports"), dict(field="operation=save")),
        ("period", engineering_periods.query, ("daily", "benchmarks", "reports"),
         dict(group="interval", since="2026-12-01", until="2026-12-30", subsystem="replay")),
    )
    for name, query, tables, arguments in cases:
        start = time.perf_counter_ns()
        snap = m.Snapshot(tables)
        loaded = time.perf_counter_ns()
        answer = query(snapshot=snap, **arguments)
        encoded = m.encode(answer)
        done = time.perf_counter_ns()
        require(0 < len(encoded) <= 4096)
        require(m.encode(query(snapshot=snap, **arguments)) == encoded)
        result = dict(case=name, input_tsv=snap.size, output_json=len(encoded),
                      first_page=len(answer["items"]), more=answer["next"] is not None,
                      load_us=(loaded-start)//1000, query_us=(done-loaded)//1000,
                      network_requests=0, repeat_equal=True)
        if name == "period" and answer["items"]:
            period = answer["items"][0]
            result.update(period["project"], measurements=period["report_evidence"]["measurements"],
                          blobs=period["report_evidence"]["distinct_blobs"])
        else:
            result["tables"] = [r["table"] for r in answer["items"]]
        result["snapshots"] = sorted({s["snapshot"] for s in snap.sources.values()})
        print(json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        measure()
    except Exception as exc:
        sys.exit("Measurement unavailable: " + type(exc).__name__)
