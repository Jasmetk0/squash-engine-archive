"""Independent offline replay checks of the allowlisted public directory."""
import csv
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import re
import sys

import census
import public
import runindex
import timeline
from ledger import require


def counts(rows):
    return sum(1 for _ in rows)


def tsv(path, fields):
    with path.open(encoding="ascii",newline="") as f:
        reader=csv.reader(f,delimiter="\t")
        require(next(reader)==fields.split())
        for row in reader:
            require(len(row)==len(fields.split()))
            yield row


def checksums(root):
    path=root/"SHA256SUMS"
    require(path.is_file() and not path.is_symlink())
    lines=path.read_text(encoding="ascii").splitlines()
    require(len(lines)==len(public.FILES))
    total=path.stat().st_size
    for filename,line in zip(sorted(public.FILES),lines):
        p=root/filename
        require(not p.is_symlink() and p.is_file())
        with p.open("rb") as f:
            require(line==hashlib.file_digest(f,"sha256").hexdigest()+"  "+filename)
        total+=p.stat().st_size
    return total


def graph(path):
    parents={}
    for oid,links,stamp in tsv(path,"commit_sha parent_shas committer_unix"):
        require(oid not in parents and re.fullmatch("[a-f0-9]{40}",oid) and stamp.isdecimal())
        parents[oid]=links.split()
    require(parents)
    # A parent can appear later in an SHA-sorted file. Reject loops and holes.
    degree={oid:0 for oid in parents}
    for links in parents.values():
        for parent in links:
            require(parent in parents)
            degree[parent]+=1
    stack=[k for k,v in degree.items() if not v]
    n=0
    while stack:
        n+=1
        for parent in parents[stack.pop()]:
            degree[parent]-=1
            if degree[parent]==0:
                stack.append(parent)
    require(n==len(parents))
    return parents


def reachable(parents,tip):
    seen=set()
    todo=[tip]
    while todo:
        here=todo.pop()
        if here not in seen:
            require(here in parents)
            seen.add(here)
            todo.extend(parents[here])
    return len(seen)


def deadlines(path, report):
    seen=set()
    size=0
    base=census.timestamp(report["at"])
    periods={h:[0,0] for h in (6,12,24,48,168)}
    last=None
    for stamp,ident,amount,run in tsv(path,"expires_at id size_in_bytes run_id"):
        stamp=census.timestamp(stamp)
        require(ident.isdecimal() and run.isdecimal() and amount.isdecimal())
        require(int(ident) not in seen and (last is None or stamp>=last))
        last=stamp
        seen.add(int(ident))
        size+=int(amount)
        for hours,summary in periods.items():
            if stamp<=base+timedelta(hours=hours):
                summary[0]+=1
                summary[1]+=int(amount)
    prefix="artifacts_" if report["artifacts_complete"] else "artifacts_observed_"
    require(len(seen)==report[prefix+"live"] and size==report[prefix+"live_bytes"])
    require(periods[24][0]==report[prefix+"expiring_24h"])
    require(periods[168][0]==report[prefix+"expiring_7d"])
    return periods


def continuity(before, after, stats):
    require(set(before)<=set(after))
    require(stats["row_count"]==len(after) and stats["previously_seen"]==len(before))
    require(stats["new"]==len(after)-len(before))
    require(stats["changed"]==counts(row for key,row in before.items() if row!=after[key]))
    return dict(preserved=len(before),added=stats["new"],versions_changed=stats["changed"],
                states_changed=counts(row for key,row in before.items() if row[5:7]!=after[key][5:7]))


def audit(root, previous_runs=None):
    size=checksums(root)
    c=json.loads((root/"census.json").read_bytes())
    m=json.loads((root/"metrics.json").read_bytes())
    parents=graph(root/"commits.tsv")
    require(len(parents)==m["graph"]["commit_count"])
    require(timeline.aggregate(root/"timeline.tsv")==m["timeline"])
    rows,_,_=runindex._load(root/"runs.tsv")
    require(len(rows)==m["runs"]["row_count"])
    continuity_stats=None
    if previous_runs is not None:
        previous,_,_=runindex._load(previous_runs)
        continuity_stats=continuity(previous,rows,m["runs"])
    refs={}
    for kind,ident,oid in tsv(root/"refs.tsv","kind id sha"):
        require((kind,ident) not in refs and re.fullmatch("[a-f0-9]{40}",oid))
        refs[kind,ident]=oid
    require(len(refs)==c["refs"] and refs["buuk","buuk"]==c["buuk_sha"])
    # The Git capture follows the API scan. Heads may move between the two.
    # Record mismatches separately from corruption of an individual file.
    depth=reachable(parents,c["buuk_sha"]) if c["buuk_sha"] in parents else None
    with (root/"timeline.tsv").open(encoding="ascii",newline="") as f:
        next(f)
        timeline_rows=[timeline.Row.parse(line) for line in f]
    return dict(continuity=continuity_stats,public_bytes=size,commits=len(parents),buuk_reachable=depth,
                buuk_count_matches=depth==c.get("commits_buuk") if "commits_buuk" in c else None,
                refs_missing_from_graph=counts(oid for oid in refs.values() if oid not in parents),
                head_differences=counts(r for r in timeline_rows if r.kind=="pr" and
                                        refs.get(("pull_head",str(r.num)))!=r.head_sha),
                missing_merge_objects=counts(r for r in timeline_rows if
                                             r.merge_sha!="-" and r.merge_sha not in parents),
                timeline_rows=len(timeline_rows),runs=len(rows),
                expiry_count_bytes_by_hours=deadlines(root/"expiry.tsv",c))


if __name__=="__main__":
    try:
        require(len(sys.argv) in (2,3))
        previous=Path(sys.argv[2]) if len(sys.argv)==3 else None
        print(json.dumps(audit(Path(sys.argv[1]),previous),sort_keys=True))
    except Exception:
        sys.exit("Public snapshot integrity check failed")
