"""Supplement the latest run observations with prior attempts only."""
from collections import Counter
from contextlib import chdir
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import census
from ledger import require
import project_memory
import projection_paths
import runindex
import vaultgit


URL = "https://github.com/Jasmetk0/squash-engine-archive.git"
HEADER = runindex.HEADER + "\tobserved_at"
README = ("# Earlier Actions attempts\n\n"
          "Join attempts.tsv to history/runs.tsv using the history snapshot in metrics.json. "
          "Each (id, run_attempt) pair identifies an observation. The batch timestamp is UTC. "
          "No logs, names or artifact payloads are stored here.\n")


def decode(lines):
    rows = {}
    for line in lines:
        fields = line.split("\t")
        require(len(fields)==9)
        runindex._validate(fields[:8])
        project_memory.utc(fields[8])
        key = (int(fields[0]), int(fields[2]))
        require(key not in rows)
        rows[key] = tuple(fields)
    return rows


def expected(current):
    pairs = set()
    for rid,row in current.items():
        n = int(row[2])
        require(0 < n <= 10000 and len(pairs) + n <= 1000000)
        pairs.update((rid,k) for k in range(1,n))
    return pairs


def coverage(current, old):
    needed = expected(current)
    for (rid, _), row in old.items():
        if rid in current:
            require((row[1], row[7]) == (current[rid][1], current[rid][7]))
    linked = needed & old.keys()
    return dict(runs=len(current), prior=len(old), linked=len(linked),
                missing=len(needed - old.keys()), outside_expected=len(old.keys() - needed),
                unfinished=sum(old[k][5] != "completed" for k in linked))


def reconcile(current, old, client, stamp, *, budget=120, cursor=0):
    project_memory.utc(stamp)
    needed = expected(current)
    rows = dict(old)
    # Completed observations remain immutable. A new attempt or a formerly
    # unfinished observation is the only reason to read another attempt page.
    pending = sorted(k for k in needed if k not in old or old[k][5]!="completed")
    start = cursor % max(1,len(pending))
    errors = Counter()
    read = 0
    for rid,n in (pending[start:]+pending[:start])[:budget]:
        read += 1
        try:
            raw,_ = client.get(census.BASE+f"/actions/runs/{rid}/attempts/{n}")
        except census.Gap as gap:
            errors[str(gap.code)] += 1
            if gap.code not in (404,410,422):
                break
            continue
        row = runindex._project(raw)
        require(int(row[0])==rid and int(row[2])==n)
        require((row[1],row[7])==(current[rid][1],current[rid][7]))
        prior = old.get((rid,n))
        if not prior or (row[4]>=prior[4] and row!=prior[:8]):
            rows[rid,n] = row + (stamp,)
    require(set(old)<=rows.keys())
    return rows, dict(latest=len(current),expected=len(needed),records=len(rows),
                      unresolved=len(needed-rows.keys()),prior_only=len(rows.keys()-needed),
                      unfinished=sum(row[5]!="completed" for row in rows.values()),
                      cursor=cursor+read,errors=dict(errors))


def export(root,rows,metrics):
    root.mkdir()
    raw = HEADER+"\n"+"".join("\t".join(rows[key])+"\n" for key in sorted(rows))
    require(decode(raw.splitlines()[1:])==rows)
    content={"README.md":README, "attempts.tsv":raw,
             "metrics.json":json.dumps(metrics,sort_keys=True)+"\n"}
    hashes=[]
    for name,value in sorted(content.items()):
        data=value.encode("ascii")
        require(len(data)<40*1024**2)
        (root/name).write_bytes(data)
        hashes.append(hashlib.sha256(data).hexdigest()+"  "+name+"\n")
    (root/"SHA256SUMS").write_bytes("".join(hashes).encode("ascii"))


def snapshot():
    with tempfile.TemporaryDirectory() as work, chdir(work):
        repo=Path.cwd()
        vaultgit._git(repo,"init","--bare","--template=")
        vaultgit._git(repo,"fetch","--quiet","--depth=1","--no-tags","--no-recurse-submodules",URL,
                      "refs/heads/attempts:refs/remotes/origin/attempts",
                      "refs/heads/history:refs/remotes/origin/history",protocol="https")
        data=project_memory.Snapshot(("runs","attempts"))
        ref=data.sources["attempts"]["snapshot"]
        manifest=data.blob(ref,"SHA256SUMS").decode("ascii").splitlines()
        previous=json.loads(data.checked(ref,manifest,"metrics.json"))
        require(data.checked(ref,manifest,"README.md")==README.encode("ascii"))
        current={}
        for line in data.data["runs"]:
            fields=runindex._validate(tuple(line.split("\t")))
            rid=int(fields[0])
            require(rid not in current)
            current[rid]=fields
        past=decode(data.data["attempts"])
        require(len(past)==previous["records"])
        return current,past,previous,ref,data.sources["runs"]["snapshot"]


def main():
    current,old,prior,ref,history=snapshot()
    observed = coverage(current, old)
    if sys.argv[1:]==["verify"]:
        print(json.dumps(observed))
        return
    require(sys.argv[1:]==["refresh"])
    client=census.Client(os.environ.pop("GITHUB_TOKEN"))
    info,_=client.get(census.BASE)
    require(info["id"]==1195215286 and not info["private"] and info["full_name"]==census.REPO)
    stamp=census.utc(datetime.now(timezone.utc))
    rows,metrics=reconcile(current,old,client,stamp,cursor=prior.get("cursor",0))
    metrics.update(history=history,finish=census.utc(datetime.now(timezone.utc)),
                   requests=client.requests,response_bytes=client.response_bytes)
    export(projection_paths.new_projection("projection"),rows,metrics)
    with Path("attempt-parent").open("x", encoding="ascii") as output:
        output.write(ref)
    print(json.dumps({key:v for key,v in metrics.items() if type(v) is int}))


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        sys.exit("Attempt check failed: "+type(exc).__name__)
