"""Offline recovery plan from the verified public history chain; no capture by default."""
import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

import benchmark_index as batch
import history_chain
import history_targets
import report_sha_audit as objects

CHUNK = 2048


@dataclass(frozen=True)
class Plan:
    root: str
    tip: str
    observed: frozenset
    latest: frozenset
    pinned: tuple
    baseline: frozenset | None
    targets: tuple
    snapshots: tuple = ()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def from_replay(report, inventory):
    observed = frozenset(inventory["observed"])
    latest = frozenset(inventory["latest"])
    pinned = tuple(dict.fromkeys(inventory["pinned"]))
    baseline = inventory["baseline"]
    if baseline is not None:
        baseline = frozenset(baseline)
    require(report["anchored_chain_complete"] is True, "unverified history chain")
    require(objects.oid(report["root"]) and objects.oid(report["tip"]), "invalid archive cut")
    require(bool(observed) and bool(latest) and latest <= observed, "invalid graph inventory")
    require(baseline is None or (bool(baseline) and baseline <= observed), "invalid baseline inventory")
    union = observed | set(pinned)
    require(len(union) <= history_chain.MAX_IDENTITIES and all(map(objects.oid, union)),
            "invalid candidate inventory")
    require(len(union) == report["graph_union_plus_pinned_candidates"], "candidate count mismatch")
    # Keep the existing pre-rewrite tips first, then other historically displaced
    # identities, before the current graph. The vault filters already present IDs.
    targets = tuple(dict.fromkeys((*pinned, *sorted(observed-latest), *sorted(latest))))
    require(set(targets) == union and len(targets) == len(union), "target union mismatch")
    snapshots = tuple(inventory.get("snapshots", ()))
    if snapshots:
        require(len(snapshots) <= 2048 and len(snapshots) == len(set(snapshots))
                and all(map(objects.oid, snapshots)) and snapshots[0] == report["root"]
                and snapshots[-1] == report["tip"], "invalid snapshot evidence")
    return Plan(report["root"], report["tip"], observed, latest, pinned, baseline, targets, snapshots)


def make_plan(archive, **options):
    report, inventory = history_chain.replay(archive, **options)
    return from_replay(report, inventory)


def groups(plan):
    pinned = set(plan.pinned)
    return dict(observed_graph=set(plan.observed), latest_graph=set(plan.latest),
                displaced_graph=set(plan.observed-plan.latest),
                pinned_candidates=pinned, pinned_only=pinned-plan.observed,
                all_candidates=set(plan.targets))


def summary(plan, available=None):
    subsets = groups(plan)
    counts = {name: len(ids) for name, ids in subsets.items()}
    old = None if plan.baseline is None else plan.baseline | set(plan.pinned)
    result = dict(root=plan.root, history_tip=plan.tip, counts=counts,
                  target_digest=hashlib.sha256("".join(sorted(plan.targets)).encode("ascii")).hexdigest(),
                  baseline_verified=plan.baseline is not None,
                  baseline_ids=None if plan.baseline is None else len(plan.baseline),
                  legacy_candidate_count=None if old is None else len(old),
                  additional_vs_legacy=None if old is None else len(subsets["all_candidates"]-old),
                  local_coverage_checked=available is not None)
    if available is not None:
        require(set(available) <= subsets["all_candidates"], "unexpected local candidate")
        result["local_commit_objects"] = {name: len(ids & available) for name, ids in subsets.items()}
        result["without_local_commit_object"] = {name: len(ids-available) for name, ids in subsets.items()}
        result["complete_candidate_coverage"] = available == subsets["all_candidates"]
        if old is not None:
            result["additional_vs_legacy_available"] = len((subsets["all_candidates"]-old)&available)
    return result


def sealed_receipt(plan):
    """Retain the exact verified candidate set, not just its aggregate digest."""
    require(plan.root == history_chain.ROOT and bool(plan.snapshots)
            and plan.snapshots[0] == plan.root and plan.snapshots[-1] == plan.tip
            and plan.baseline is not None and len(plan.baseline) == history_targets.BASELINE_COUNT
            and plan.baseline <= set(plan.targets), "verified full baseline required")
    info = summary(plan)
    return dict(schema=1, history_root=plan.root, history_tip=plan.tip,
                history_snapshots=list(plan.snapshots),
                baseline_ids=len(plan.baseline), baseline_sha256=history_targets.SHA256,
                target_digest=info["target_digest"], targets=sorted(plan.targets))


def compare(source, plan):
    repo = objects.git_dir(source)
    require(batch.git(repo, "rev-parse", "--is-bare-repository", cap=32).strip() == b"true",
            "source must be a trusted bare restore")
    available = set()
    for start in range(0, len(plan.targets), CHUNK):
        part = plan.targets[start:start+CHUNK]
        found = objects.commit_types(repo, part)
        require(found <= set(part), "unexpected commit response")
        available.update(found)
    return summary(plan, available)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=Path("."))
    parser.add_argument("--source", type=Path, help="optional trusted local bare source restore")
    parser.add_argument("--tip", help="exact history snapshot SHA")
    parser.add_argument("--max-snapshots", type=int, default=128)
    parser.add_argument("--max-mib", type=int, default=512)
    args = parser.parse_args()
    try:
        plan = make_plan(args.archive, tip=args.tip, max_snapshots=args.max_snapshots,
                         max_bytes=args.max_mib*1024**2)
        result = compare(args.source, plan) if args.source else summary(plan)
        print(json.dumps(result, sort_keys=True))
    except Exception as exc:
        parser.exit(2, "Recovery plan failed (" + type(exc).__name__ + "); no complete claim.\n")


if __name__ == "__main__":
    main()
