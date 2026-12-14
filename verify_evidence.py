"""Offline reconciliation of published analytical snapshots. Fail on gaps in the daily series."""
import csv
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import json
import projection_paths as paths
import re
import sys

import benchmark_index as b
import daily
import evidence
from ledger import require
import timeline


def tab(root,name):
    with (root/name).open(encoding="ascii",newline="") as stream:
        yield from csv.DictReader(stream,delimiter="\t")


def valid_measurement_unit(metric, unit):
    if unit == "ns":
        return metric in ("wall", "cpu")
    if unit == "MB":
        return metric in ("rss", "peak_rss", "max_rss", "final_rss")
    return unit in ("s","ms","bytes","KiB","MiB","GiB")


def statistics(root,stats,*,legacy_catalog=False):
    start=date.fromisoformat(stats["first"])
    counts=Counter()
    active=0
    days=0
    for i,row in enumerate(tab(root,"daily.tsv")):
        require(row.pop("date")==str(start+timedelta(days=i)))
        require(tuple(row)==daily.FIELDS and all(v.isdecimal() for v in row.values()))
        numbers={k:int(v) for k,v in row.items()}
        for name,value in numbers.items():
            if name.startswith("buuk_"):
                require(value<=numbers[name[5:]])
        for prefix in ("","buuk_"):
            require(numbers[prefix+"file_touches"]>=numbers[prefix+"distinct_paths"])
            require(numbers[prefix+"skipped_merges"]==numbers[prefix+"merges"])
        counts.update(numbers)
        days+=1
        active+=int(numbers["commits"]>0)
    require(days==stats["daily"]["days"] and days>0)
    require(all(stats["daily"][k]==counts[k] for k in daily.FIELDS))
    require(timeline.aggregate(root/"timeline.tsv")["totals"]==stats["timeline"])
    require(counts["prs_created"]==stats["timeline"]["pulls"])
    require(counts["issues_created"]==stats["timeline"]["issues"])
    require(counts["prs_merged"]==stats["timeline"]["merged"])
    catalog={}
    if legacy_catalog:
        require(not (root/"reports.tsv").exists())
    else:
        for row in tab(root,"reports.tsv"):
            key=row["blob_sha"]
            require(key not in catalog and re.fullmatch("[0-9a-f]{40}",key))
            require(re.fullmatch("[0-9a-f]{40}",row["commit_sha"]))
            require(row["status"] in ("binary","indexed","unparsed","over_limit"))
            require(row["format"] in ("json","md","jsonl"))
            require(all(row[k].isdecimal() for k in ("bytes","measurements","invalid","committer_unix")))
            catalog[key]=row
        require(len(catalog)==stats["benchmark"]["candidate_blobs"])
    used=Counter()
    location=set()
    for row in tab(root,"benchmarks.tsv"):
        blob=row["blob_sha"]
        require(re.fullmatch("[0-9a-f]{40}",blob) and re.fullmatch("[0-9a-f]{40}",row["commit_sha"]))
        require(row["committer_unix"].isdecimal())
        if not legacy_catalog:
            item=catalog[blob]
            require(item["commit_sha"]==row["commit_sha"] and row["committer_unix"]==item["committer_unix"])
        require(row["operation"] in b.OPS or row["operation"] in ("read","unspecified"))
        require(valid_measurement_unit(row["metric"], row["unit"]))
        require(re.fullmatch("[a-z0-9_]{1,48}",row["metric"]))
        require(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",row["value"]))
        require(Decimal(row["value"])>=0 and all(row[k].isdecimal() for k in ("line","ordinal","players","week")))
        key=blob,int(row["line"]),int(row["ordinal"])
        require(key not in location and min(key[1:])>0)
        location.add(key)
        used[blob]+=1
    if not legacy_catalog:
        require(all(used[k]==int(item["measurements"]) for k,item in catalog.items()))
    require(len(location)==stats["benchmark"]["measurements"] and len(used)==stats["benchmark"]["blobs_with_metrics"])
    return dict(days=days,active_days=active,measurements=len(location),reports=None if legacy_catalog else len(catalog))


def check(root,mode):
    names=evidence.FILES[mode]|{"metrics.json","README.md"}
    require(not (root/"SHA256SUMS").is_symlink())
    lines=(root/"SHA256SUMS").read_text(encoding="ascii").splitlines()
    require(len(names)==len(lines))
    for name,line in zip(sorted(names),lines):
        p=root/name
        require(not p.is_symlink() and p.is_file())
        with p.open("rb") as f:
            require(line==hashlib.file_digest(f,"sha256").hexdigest()+"  "+name)
    stats=json.loads((root/"metrics.json").read_bytes())
    if mode=="statistics":
        return statistics(root,stats)
    if mode=="conversations":
        observed=stats["observed"]
        states=evidence.conversation_check(root/"conversations.tsv",observed)
        require(states==stats["states"])
        require(observed["gaps"]==observed["stopped"]==0)
        require(all(observed[k]==observed[k+"_expected"] for k in evidence.discussions.KINDS.values()))
        return states
    counts=Counter()
    seen=set()
    labels = {"feed": evidence.activity.FEED, "issues": evidence.activity.ISSUE,
              "activity": evidence.activity.TYPES}
    require(set(stats["sources"]) <= set(labels))
    with (root/"events.tsv").open(encoding="ascii") as stream:
        require(stream.readline() == evidence.activity.HEADER)
    for row in tab(root,"events.tsv"):
        require(None not in row and None not in row.values())
        require(row["group"] in labels and row["type"] in labels[row["group"]] | {"other"})
        require(row["number"].isdecimal())
        for key in ("before","after"):
            require(row[key]=="-" or re.fullmatch("[0-9a-f]{40}",row[key]))
        require(row["ref_sha256"]=="-" or re.fullmatch("[0-9a-f]{64}",row["ref_sha256"]))
        name=row["group"]
        require(name in stats["sources"] and row["id"].isdecimal())
        evidence.census.timestamp(row["at"])
        key=(name,row["id"])
        require(key not in seen)
        seen.add(key)
        counts[name]+=1
    require(all(counts[k]==v["rows"] for k,v in stats["sources"].items()))
    return dict(counts)


if __name__=="__main__":
    try:
        print(json.dumps(check(paths.verification(sys.argv[1], sys.argv[2]), sys.argv[2])))
    except Exception as e:
        import traceback
        print(json.dumps(dict(lines=[x.lineno for x in traceback.extract_tb(e.__traceback__)])))
        sys.exit(1)
