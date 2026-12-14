"""Ephemeral public-source recovery proof. No source writes or retained private copies."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import time

import recovery_plan
import vaultgit


def run(archive):
    os.umask(0o077)
    started = time.monotonic()
    plan = recovery_plan.make_plan(archive)
    with tempfile.TemporaryDirectory() as work:
        home = Path(work)
        primary = home/"primary"
        primary.mkdir(mode=0o700)
        receipt = recovery_plan.sealed_receipt(plan)
        captured = vaultgit.capture(primary, candidates=plan.targets, limit=32,
                                    recovery_plan=receipt)
        restored_path = home/"restored.git"
        restored = vaultgit.restore(primary, restored_path)
        result = recovery_plan.compare(restored_path, plan)
        missing = result["without_local_commit_object"]["all_candidates"]
        sealed = restored["recovery_plan"]
        recovery_plan.require(sealed["history_tip"] == plan.tip
                              and sealed["target_digest"] == receipt["target_digest"]
                              and sealed["candidates"] == len(plan.targets)
                              and sealed["missing"] == missing
                              and sealed["coverage_complete"] == (missing == 0),
                              "sealed plan does not match independently restored objects")
        recovery_plan.require(captured["candidates"] == len(plan.targets)
                              and captured["missing"] == missing
                              and captured["snapshot"] == restored["snapshot"]
                              and captured["commits"] == restored["commits"],
                              "capture and restore coverage mismatch")
        result.update(capture_commits=restored["commits"], capture_objects=restored["objects"],
                      bundle_bytes=restored["bundle_bytes"], targeted_fetch_requests=captured["fetch_requests"],
                      recovered_now=captured["recovered_now"], independent_replay_verified=True,
                      sealed_plan_verified=True)
    # The temporary capture and restored mirror have been removed before reporting.
    result.update(temporary_copy_removed=True, permanent_private_bytes=0,
                  elapsed_s=round(time.monotonic()-started, 3))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=Path("."))
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.archive), sort_keys=True))
    except Exception as exc:
        parser.exit(2, "Recovery rehearsal stopped (" + type(exc).__name__ + ").\n")


if __name__ == "__main__":
    main()
