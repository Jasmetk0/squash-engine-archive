"""Read reviewed public packets only. No generator, remote fetch or user-supplied path."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

import project_memory as m
from ledger import require


# Approval is by exact Git blob identity in this trusted code revision.
# Data files are manually authored. There is deliberately no auto-publish path.
PINS = {
    "decisions": "66bbe670399ab9a7755063061660bace091ec45c",
    "five": "dbc735eb5d7e49a0b558e48f5d588ed6a838f606",
    "masters": "e84486d2a1b2911daf07d9bd80ffadbf96560d7d",
    "portable": "4078429bcfb87e028f43e418fdbe2d2800f8f5d8",
    "replay": "9e9353e52e4d25aaf79d4129da9167e28b40501e",
    "storage": "33c37c43c3ba4f7c60cc74899a1855f4f7ccba60",
    "workers": "0953493eb491f68cc8c8933f36fe4776532ce8d5",
}
ROOT = Path(__file__).resolve().parent / "packets"
BASE = "https://github.com/Jasmetk0/squash-tour-beta/"
SOURCE = re.compile(re.escape(BASE) + r"(?:issues/[1-9][0-9]*#issuecomment-[1-9][0-9]*|commit/[a-f0-9]{40}|actions/runs/[1-9][0-9]*/(?:job|artifacts)/[1-9][0-9]*)")


def seconds(end, start):
    return int((datetime.fromisoformat(m.utc(end)) - datetime.fromisoformat(m.utc(start))).total_seconds())


def read(topic):
    require(topic in PINS)
    path = ROOT / (topic + ".json")
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 65536)
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    identity = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
    require(identity == PINS[topic])
    packet = json.loads(raw.decode("ascii"))
    require(packet["topic"] == topic and packet["schema"] == 1)
    ids = set()
    for item in packet["records"]:
        key = item["id"]
        require(re.fullmatch("[a-z][a-z0-9_]{0,31}", key) and key not in ids)
        ids.add(key)
        require(SOURCE.fullmatch(item["source_url"]))
        require(seconds(item["reviewed_at"], item["source_at"]) >= 0)
        require(seconds(packet["source_cut_utc"], item["source_at"]) == item["age_s_at_cut"] >= 0)
        for k, v in item.items():
            if k.endswith("_sha") or k == "report_blob":
                require((k == "engine_sha" and v is None) or (m.SHA.fullmatch(v) and v != "0"*40))
    return packet


def marker(scope, items):
    digest = hashlib.sha256(m.encode([scope, items])).hexdigest()
    return f"{len(items)}.{digest}"


def delta(previous, scope, items):
    if previous is None:
        return 0
    require(re.fullmatch(r"[0-9]{1,6}\.[0-9a-f]{64}", previous))
    count = int(previous.split(".")[0])
    require(count <= len(items) and previous == marker(scope, items[:count]))
    return count


def query(*, topic, as_of=None, known_by=None, target_sha=None, focus=None, previous=None,
          limit=5, budget=4096, cursor=None):
    """as_of limits evidence version time. known_by additionally limits archive review time."""
    packet = read(topic)
    cutoff = m.utc(as_of) if as_of is not None else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if known_by is not None:
        m.utc(known_by)
    if target_sha is not None:
        require(m.SHA.fullmatch(target_sha) and target_sha != "0"*40)
    if focus is not None:
        require(re.fullmatch("[a-z][a-z0-9_]{0,31}", focus))
    # Force stable time across pages while still reporting wall-clock age on first use.
    if cursor:
        stamp, cursor = cursor[:20], cursor[20:]
        require(m.utc(stamp) == (as_of or stamp) and cursor)
        cutoff = stamp
    visible = []
    for record in packet["records"]:
        if record["source_at"] > cutoff or (known_by and record["reviewed_at"] > known_by):
            continue
        if focus is not None and record["id"] != focus:
            continue
        # A report or wrapper commit never satisfies a measured-engine filter.
        if target_sha is not None and record["engine_sha"] != target_sha:
            continue
        visible.append({k: v for k, v in record.items() if k != "age_s_at_cut"})

    scope = ["task-v1", topic, focus, target_sha]
    start = delta(previous, scope, visible)
    evidence = dict(topic=topic, as_of=cutoff, known_by=known_by, quality="reported",
                    mode="review_cut" if known_by else "retrospective_source_cut",
                    live_state="unknown", network_requests=0, prefix_count=start,
                    packet_id=marker(scope, visible), empty_means="no_eligible_evidence")
    # A short first page must not hide a later negative gate in this same cut.
    evidence["limits"] = sorted({item["limit"] for item in visible})
    evidence["failed_gates"] = [item["id"] for item in visible
                                if item["facts"].get("gate") == "failed"
                                or item["facts"].get("status") == "failure"]

    def rows(offset):
        for row in visible[start + offset:]:
            age = seconds(cutoff, row["source_at"])
            yield dict(row, age_s=age, older_than_day=age > 86400,
                       reviewed_later=row["reviewed_at"] > cutoff)

    require(512 <= budget <= 65536)
    # Bound cursor overhead before serialization. A delta token applies only after the final page.
    result = m.page("task", evidence, scope, rows, limit, max(512, budget-20), cursor)
    if result["next"]:
        result["next"] = cutoff + result["next"]
        evidence.pop("packet_id")
    require(len(m.encode(result)) <= budget)
    return result
