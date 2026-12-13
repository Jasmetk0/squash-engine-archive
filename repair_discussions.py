"""Replay a pinned, public, first-pass graph and expand only potentially truncated roots."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
import projection_paths as paths
import sys
import time

import census
import discussions as d
import evidence
from ledger import require

BASELINE="6f1dc391ceac108e86bd85901aeadcb0b024f011"
DIGEST="26e323a2c4723995c54aaf1e7707d4784fdb80dc0e55c870367a9b079ecb0f3a"
FIRST={"comment":6,"thread":3,"review":4,"inline":2}
ROOT_FIELDS=("id number state createdAt lastEditedAt body @include(if:$private) ")


def incomplete(rows):
    children=defaultdict(Counter)
    for n,kind,idx,parent,*_ in rows:
        children[parent][kind]+=1
    selected=set()
    for n,kind,idx,parent,ident,state,stamp,edits in rows:
        counts=children[idx]
        # Very first projection used 50-row tails. A full page may be the last,
        # so verify it too. Empty pages were never silently dropped.
        if int(edits)!=counts["edit"] or any(
                counts[k]>=width and (counts[k]-width)%50==0 for k,width in FIRST.items()):
            selected.add(int(n))
    return selected


def root_query(kind):
    require(kind in ("pr","issue"))
    field="pullRequest" if kind=="pr" else "issue"
    children=" ".join(d.connection(child) for child in d.NEST[kind])
    return ("query Restore($n:Int!,$private:Boolean!){rateLimit{cost remaining} "+
            d.ROOT+"{"+d.PIN+" target:"+field+"(number:$n){"+ROOT_FIELDS+children+"}}}")


def request_root(token,kind,variables):
    return d.send(token,root_query(kind),variables)


def obtain(call, args, stats):
    for attempt in range(3):
        time.sleep(1)
        require(stats["requests"]<175)
        stats["requests"]+=1
        status,headers,raw=call(*args)
        stats["bytes"]+=len(raw)
        require(len(raw)<=d.LIMIT)
        remaining=int(headers.get("X-RateLimit-Remaining","-1"))
        print(json.dumps(dict(request=stats["requests"],code=status,remaining=remaining))
              if stats["requests"]==1 or status!=200 else "",end="",flush=True)
        if status in (429,403,502,503,504) or headers.get("Retry-After") or remaining==0:
            wait=max(65*2**attempt,int(headers.get("Retry-After",0)))
            if remaining==0:
                wait=max(wait,int(headers.get("X-RateLimit-Reset",0))-int(time.time())+3)
            require(wait<=3650 and attempt<2)
            time.sleep(wait)
            continue
        require(status==200)
        result=json.loads(raw)
        require(not result.get("errors"))
        rate=result["data"]["rateLimit"]
        stats["cost"]+=d.integer(rate["cost"])
        stats["remaining"]=remaining if remaining>=0 else d.integer(rate["remaining"])
        return result["data"]
    raise ValueError()


def refresh(token, roots):
    graph=d.Projection()
    for num,kind in sorted(roots.items()):
        data=obtain(request_root,(token,kind,dict(n=num,private=False)),graph.stats)["repository"]
        d.source(data)
        node=data["target"]
        require(node["number"]==num)
        graph.append(kind,node,0,0)
    while graph.pending:
        kind,parent,after,prior,expected,_=graph.pending.popleft()
        require(parent)
        graph.stats["tails"]+=1
        variables=dict(id=parent[1],after=after,private=False)
        node=obtain(d.request,(token,kind,parent[0],variables),graph.stats)["node"]
        require(node["id"]==parent[1])
        d.source(node["repository"])
        graph.page(kind,node[d.FIELDS[kind]],parent,prior,expected)
    print(json.dumps(graph.stats),flush=True)
    require(not graph.stats["gaps"])
    return graph


def combine(rows, chosen, fresh):
    lines=[]
    for group,skip in ((rows,chosen),(fresh,set())):
        numbering={}
        for n,kind,idx,parent,ident,state,stamp,edits in group:
            if int(n) in skip:
                continue
            new=len(lines)+1
            require(idx not in numbering)
            owner=numbering[parent] if parent!="0" else 0
            numbering[idx]=new
            lines.append("\t".join((n,kind,str(new),str(owner),ident,state,stamp,edits))+"\n")
    return lines


def run(prior,out):
    stamp=census.utc(datetime.now(timezone.utc))
    raw=(prior/"conversations.tsv").read_bytes()
    require(hashlib.sha256(raw).hexdigest()==DIGEST)
    old=json.loads((prior/"metrics.json").read_bytes())
    baseline=old["observed"]
    evidence.conversation_check(prior/"conversations.tsv",baseline)
    rows=[s.split("\t") for s in raw.decode("ascii").splitlines()[1:]]
    chosen=incomplete(rows)
    roots={int(row[0]):row[1] for row in rows if int(row[0]) in chosen and row[3]=="0"}
    require(chosen and len(roots)==len(chosen))
    fresh=refresh(os.environ.pop("GITHUB_TOKEN"),roots)
    lines=combine(rows,chosen,[s.rstrip("\n").split("\t") for s in fresh.lines])
    out.mkdir()
    dest=out/"conversations.tsv"
    d.publish(dest,lines)
    stats=fresh.stats.copy()
    allrows=[s.rstrip("\n").split("\t") for s in lines]
    totals=Counter(d.KINDS[row[1]] for row in allrows)
    known=sum(int(row[7]) for row in allrows if row[7]!="-1")
    before=Counter(d.KINDS[row[1]] for row in rows if int(row[0]) not in chosen)
    for key in d.KINDS.values():
        stats[key]=totals[key]
        if key in ("pulls","issues","threads","reviews","comments"):
            stats[key+"_expected"]=baseline[key+"_expected"]
        elif key=="edits":
            stats["edits_expected"]=known
        else:
            stats[key+"_expected"]=before[key]+fresh.stats[key+"_expected"]
        require(stats[key]>=baseline[key] and stats[key]==stats[key+"_expected"])
    require(all(int(r[7])>=0 for r in allrows))
    require(all(int(r[7])==0 for r in allrows if r[1]=="edit"))
    occurrences=Counter(row[3] for row in allrows if row[1]=="edit")
    require(all(int(r[7])==occurrences[r[2]] for r in allrows))
    stats["redacted"]=sum(r[5]=="REDACTED" for r in allrows)
    metrics=dict(start=stamp,finish=census.utc(datetime.now(timezone.utc)),
                 previous=BASELINE,previous_start=old["start"],verified_roots=len(roots),
                 states=evidence.conversation_check(dest,stats),observed=stats)
    (out/"metrics.json").write_text(json.dumps(metrics,sort_keys=True)+"\n",encoding="ascii")
    (out/"README.md").write_text(
        "# Diskuse, recenze a dostupné úpravy\n\n"
        f"Základ tvoří pozorování z {old['start']}. Další průchod z {stamp} znovu načetl "
        f"{len(roots)} položek s možným pokračováním včetně všech jejich podřízených stránek. "
        f"Celkem {stats['pulls']} PR, {stats['issues']} Issues, {stats['comments']} komentářů, "
        f"{stats['reviews']} recenzí, {stats['threads']} vláken, {stats['inline']} řádkových komentářů "
        f"a {stats['edits']} dostupných záznamů historie úprav.\n\n"
        "[Strom diskusí](conversations.tsv) · [Metriky](metrics.json) · [Kontrola](SHA256SUMS)\n\n"
        "Parent je číslo řádku row v této verzi. ID 0 značí nedostupné číselné ID. "
        "Časy jsou v UTC. Index neobsahuje autory ani původní znění. Úpravy mohou zahrnovat vznik obsahu, "
        "starší a skryté revize mohou chybět.\n",encoding="utf-8")
    print(json.dumps(dict(metrics,public_bytes=evidence.manifest(out,"conversations"))))


if __name__=="__main__":
    try:
        run(paths.prior_projection(sys.argv[1]), paths.new_projection(sys.argv[2]))
    except Exception as e:
        import traceback
        print(json.dumps(dict(lines=[x.lineno for x in traceback.extract_tb(e.__traceback__)])))
        sys.exit(1)
