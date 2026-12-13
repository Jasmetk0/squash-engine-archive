"""Reconcile the current unfiltered Actions population independently of the durable union."""
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
import projection_paths as paths
import sys
import time

import audit_public
import census
import public
import runindex
import timeline

def now():
    return census.utc(datetime.now(timezone.utc))


def snapshot(client, previous, destination):
    before, _, _ = runindex._load(previous)
    union = before.copy()
    seen = {}
    totals = []
    collisions = 0
    repairs = 0

    def page(i):
        nonlocal collisions
        for attempt in range(5):
            try:
                payload, _ = client.get(census.BASE+"/actions/runs", page=i, per_page=100,
                                        exclude_pull_requests="true")
                break
            except census.Gap as error:
                if client.stop or attempt==4 or not (error.code==1 or 500<=error.code<600):
                    raise
                time.sleep(2**attempt)
        total = census.number(payload["total_count"])
        totals.append(total)
        data = payload["workflow_runs"]
        census.check(isinstance(data,list) and len(data)<=100)
        fresh = 0
        for record in data:
            row = runindex._project(record)
            ident = row[0]
            if ident in seen:
                collisions += 1
            else:
                fresh += 1
            seen[ident] = row
            if ident not in union or runindex._version(row)>=runindex._version(union[ident]):
                union[ident] = row
        return total, fresh

    timeline.verify_source(client)
    total, _ = page(1)
    i = 2
    while i <= (total+99)//100:
        total, _ = page(i)
        if i%25==0:
            print(json.dumps(dict(page=i,observed=len(seen),reported=total)),flush=True)
        i += 1
    # Active repositories add rows to the front of the list during the walk.
    # Head overlaps recover new rows. Do not equate old retained IDs with observed ones.
    for _ in range(5):
        total, added = page(1)
        if len(seen)==total and not added:
            break
        for j in range(2,min((total+99)//100,2+abs(total-len(seen))//100)+1):
            page(j)
            repairs+=1
        if not added and len(seen)!=total:
            break
    timeline.verify_source(client)
    missing=max(0,total-len(seen))
    changed=sum(union[k]!=v for k,v in before.items())
    with destination.open("x",encoding="ascii",newline="\n") as f:
        f.write(f"#runs-v1\t0\t{total}\n{runindex.HEADER}\n")
        for key in sorted(union,key=int):
            f.write("\t".join(union[key])+"\n")
    stats=dict(total=total, observed=len(seen), row_count=len(union),
               new=len(union)-len(before),changed=changed,previously_seen=len(before),
               prior_only=len(union)-len(seen), pages=len(totals), next_page=0,
               min_total=min(totals),max_total=max(totals),drift=int(min(totals)!=max(totals)),
               duplicate_observations=collisions,repair_pages=repairs,
               count_reconciled=int(total==len(seen)),unknown_min=max(0,total-len(union)),
               unobserved=missing,excess_observed=max(0,len(seen)-total),
               failures=0, error_code=0, stale=sum(v!=union[k] for k,v in seen.items()),
               unknown_enums=sum("unknown" in r[5:7] for r in union.values()),
               requests=client.requests,response_bytes=client.response_bytes)
    audit_public.continuity(before,runindex._load(destination)[0],stats)
    return stats


def publish(root):
    audit_public.audit(root)
    c=json.loads((root/"census.json").read_bytes())
    m=json.loads((root/"metrics.json").read_bytes())
    client=census.Client(os.environ["GITHUB_TOKEN"])
    client.limit=525
    client.deadline=time.monotonic()+3600
    start=now()
    prev=root.parent/"previous.tsv"
    # Reserve the previous snapshot exclusively, even if another job raced us.
    os.link(root/"runs.tsv", prev)
    (root/"runs.tsv").unlink()
    stats=snapshot(client,prev,root/"runs.tsv")
    print(json.dumps(stats),flush=True)
    m["runs"]=stats
    m["runs_started_at"]=start
    m["runs_finished_at"]=now()
    (root/"metrics.json").write_text(json.dumps(m,sort_keys=True)+"\n",encoding="ascii")
    deadlines=[]
    with (root/"expiry.tsv").open(encoding="ascii") as f:
        for x in csv.DictReader(f,delimiter="\t"):
            deadlines.append((x["expires_at"],int(x["id"]),int(x["size_in_bytes"]),int(x["run_id"])))
    (root/"index.html").write_text(public.html(c,m["timeline"],m["graph"],deadlines,stats),encoding="utf-8")
    (root/"README.md").write_text(
        "# Squash Engine · Veřejná historie\n\n"
        f"Celý seznam Actions byl procházen od {start} do {m['runs_finished_at']}. "
        f"Pozorováno {stats['observed']} různých ID, API při závěrečné kontrole hlásilo {stats['total']}. "
        f"Zachováno {stats['row_count']} ID včetně dřívějších záznamů. Seznam se může během čtení měnit.\n\n"
        f"Ostatní kategorie patří k inventuře z {c['at']}. "
        "Časy a rozsah uvádějí [metriky](metrics.json) a [inventurní záznam](census.json).\n\n"
        "[Běhy](runs.tsv) · [Expirace v UTC](expiry.tsv) · [Časová osa](timeline.tsv) · "
        "[Graf commitů](commits.tsv) · [Reference](refs.tsv) · [Dashboard](index.html)\n\n"
        "Jde o veřejné indexy. Binární originály ani osobní údaje nejsou součástí tohoto snímku.\n",
        encoding="utf-8")
    (root/"SHA256SUMS").unlink()
    public.manifest(root)
    print(json.dumps(audit_public.audit(root,prev)))


if __name__=="__main__":
    try:
        publish(paths.reconciliation(sys.argv[1]))
    except Exception as e:
        import traceback
        print(json.dumps(dict(gap=e.code if isinstance(e,census.Gap) else 0,
                              lines=[x.lineno for x in traceback.extract_tb(e.__traceback__)])))
        sys.exit(1)
