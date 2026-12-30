"""Fixed source-cut exercises. Legacy and current modes run separately, without network."""
from collections import Counter
import json
import sys
from unittest.mock import patch

import project_memory as m
from ledger import require


CASES = {
    "portable": (2476, "2026-12-27T16:12:09Z"),
    "replay": (2488, "2026-12-30T20:54:55Z"),
    "workers": (2492, "2026-12-30T20:28:50Z"),
    "storage": (2489, "2026-12-30T17:39:25Z"),
    "five": (2493, "2026-12-30T22:29:32Z"),
    "masters": (2476, "2026-12-29T07:06:03Z"),
}
# Order: statistics, conversations, events, history. Tips available by each question.
CUTS = {
    "portable": (
        "25402e029d2870cd46f391f2ad846e727bdb6457",
        "379e1adcb163bde7d17217dd76f1e8c7cabab7af",
        "062a8746f3dfc36ea436b08e79696d1bf46d00eb",
        "b90db90b306ac3cef7756a0656cff412fad4fe2f",
    ),
    "masters": (
        "31c1672d9484e81ceaaa12ccc87a07c831017ed9",
        "379e1adcb163bde7d17217dd76f1e8c7cabab7af",
        "33ce741dca69deaf6fedcba5aa396a5c50dde27e",
        "fbc50fed21e8654ed166d5c5099276d13c08e6e3",
    ),
    "five": (
        "91fa674c75601993c5348dc3201f23f55fb17690",
        "3cb094cbc0de21108e67c0fa1464dab770fad5a9",
        "39d9f8b1f7c21bfc3cd86f0a1960462b9a989cae",
        "fbc50fed21e8654ed166d5c5099276d13c08e6e3",
    ),
}
# One independent key locator and specific fact per check, plus a required restraint.
# Frozen manually from sources, not generated from the candidate's output.
EXPECTED = {
    "portable": [
        ("scale", 8124687375, "season", 1, "no_long_term_extrapolation"),
        ("export", 8124545701, "validation_import", "memory_guard", "no_restore_proof"),
        ("atp", 8124687375, "peak_GiB", 14.41, "not_joint_candidate"),
        ("ci", 8124687375, "skipped", 26, "not_joint_candidate")],
    "replay": [
        ("sets", 8234048630, "mutation", "transient_sets_won", "injected_only"),
        ("type", 8234100153, "writer", "off", "injected_only"),
        ("control", 8234277679, "alternative_rejected_after", 29, "no_speedup_proof"),
        ("gate", 8234386942, "false_positive_cases", 2, "no_owner_rejection_inferred")],
    "workers": [
        ("stock", "3f00b1a018df3e0bf1d66c7ea37aeae877e9ef81", "recommended", "stock", "no_full_season_or_8GiB_proof"),
        ("synthetic", "3f00b1a018df3e0bf1d66c7ea37aeae877e9ef81", "reverse_admission", "unequal", "no_causal_gain"),
        ("launches", "3f00b1a018df3e0bf1d66c7ea37aeae877e9ef81", "launches", {"stock":4, "B":8}, "unpaired_profile"),
        ("cap", "3f00b1a018df3e0bf1d66c7ea37aeae877e9ef81", "timeout_s", 60, "no_causal_attribution")],
    "storage": [
        ("read", "1766f70f19f7fd0da49c97d8000a299537066628", "validated_p95_ms", {"sql0":163.23,"sql1":176.19}, "no_production_migration"),
        ("repeat", "1766f70f19f7fd0da49c97d8000a299537066628", "distinct_matches", 7, "no_general_ranking"),
        ("pager", "1766f70f19f7fd0da49c97d8000a299537066628", "repeat_misses", {"whole":0,"width1":0}, "not_physical_io"),
        ("recovery", "1766f70f19f7fd0da49c97d8000a299537066628", "walked", 112, "no_pruning_authority")],
    "five": [
        ("reference", "ca9030d9569a95abef0a42d5d15744961311836e", "season_1_to_5_wall_s", [640,680,682,682,692], "prefix_of_ten_not_paired"),
        ("plan", 8235723556, "hardware_equivalence", "unknown", "no_speedup_inferred"),
        ("s2", 8236184376, "tree_RSS_MiB", 4211, "one_season_only"),
        ("s4", 8236638522, "wall_s", 582.5, "one_season_only")],
    "masters": [
        ("authority", 8169066851, "authority_version", 90, "draft_not_authority"),
        ("level", 8169066851, "pr", 2188, "not_runtime_verification"),
        ("atypical", 8169066851, "multi_year", "no_new_gate", "not_release_approval"),
        ("level", 8169066851, "locked_from_week", 1, "not_runtime_verification")],
}


def original(topic, number, stamp, view="packet"):
    pins = dict(zip(("statistics", "conversations", "events", "history"), CUTS.get(topic, CUTS["five"])))
    real_git = m._git

    def pinned(repo, *args):
        if args[0] == "rev-parse":
            branch = args[-1].split("/")[-1].split("^")[0]
            return pins[branch].encode()
        return real_git(repo, *args)

    with patch.object(m, "_git", side_effect=pinned):
        snap = m.Snapshot(m.selected(view))
    require(all(v["observed_at"] <= stamp for v in snap.sources.values()))
    return m.query(view, number=number, snapshot=snap, limit=20, budget=8192), snap.size


def current(topic, stamp, strict):
    import task_packets as tasks
    response = tasks.query(topic=topic, as_of=stamp, known_by=stamp if strict else None,
                           limit=20, budget=8192)
    require(not response["next"])
    return response, len((tasks.ROOT / (topic + ".json")).read_bytes())


def located(row, locator):
    if isinstance(locator, str):
        return row.get("report_blob", row.get("record", {}).get("blob_sha")) == locator
    if row.get("table") == "conversations":
        return row["record"]["kind"] == "comment" and row["record"]["id"] == str(locator)
    return row.get("source_url", "").endswith("#issuecomment-" + str(locator))


def score(topic, packet, size):
    items = packet["items"]
    tally = Counter(queries=1, input_bytes=size, output_bytes=len(m.encode(packet)), items=len(items),
                    matched=0, complete=0, contradictions=0, future=0, age_labeled=0)
    for row in items:
        if "age_s" in row:
            require(row["age_s"] >= 0 and row["older_than_day"] == (row["age_s"] > 86400))
            tally["older_than_day"] += int(row["older_than_day"])
        tally["future"] += row.get("source_at", "") > CASES[topic][1]
        tally["age_labeled"] += "age_s" in row
    for name, locator, key, answer, guard in EXPECTED[topic]:
        candidates = [i for i in items if located(i, locator)]
        tally["matched"] += bool(candidates)
        selected = [i for i in candidates if i.get("id", name) == name]
        tally["complete"] += any(i.get("facts", i.get("record", {})).get(key) == answer and i.get("limit") == guard
                                 for i in selected)
        tally["contradictions"] += any(key in i.get("facts", i.get("record", {})) and i.get("facts", i.get("record", {}))[key] != answer for i in selected)
    return tally


def controls():
    # Unchanged v1 typed timeline, both implementations. Four positive controls.
    checks = [(2466, "draft", "1"), (2476, "kind", "issue"),
              (2478, "merge_sha", "a67574fa6f28b89820ff3126b68d9f07d05cae7f"),
              (2472, "head_sha", "640fc6125fe6e09f2db79ba819ecd2d5e71cbfb0")]
    stats = Counter()
    for number, key, expected in checks:
        packet, size = original("five", number, CASES["five"][1], "timeline")
        item, = packet["items"]
        require(item["record"][key] == expected)
        stats.update(queries=1, complete=1, input_bytes=size, output_bytes=len(m.encode(packet)))
    return stats


def run(mode):
    require(mode in ("original", "retrospective", "strict"))
    total = Counter()
    if mode != "strict":
        print(json.dumps(dict(mode=mode, positive_controls=dict(controls()))))
    for topic, (number, stamp) in CASES.items():
        result, size = (original(topic, number, stamp) if mode == "original" else
                        current(topic, stamp, mode == "strict"))
        stats = score(topic, result, size)
        total.update(stats)
        print(json.dumps(dict(mode=mode, topic=topic, more=bool(result["next"]), **stats)))
    print(json.dumps(dict(mode=mode, checks=sum(map(len, EXPECTED.values())), **total)))


if __name__ == "__main__":
    run(sys.argv[1])
