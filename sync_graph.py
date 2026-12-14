"""Reconcile root membership and fetch changed subtrees from an audited complete graph."""
from collections import Counter
import json
import os
import projection_paths as paths
import sys
import time

import census
import discussions as d
import evidence
from ledger import require
import repair_discussions as repair


def roots_query(kind):
    require(kind in ("pr","issue"))
    field=d.FIELDS[kind]
    extra="reviews(first:1){totalCount} reviewThreads(first:1){totalCount}" if kind=="pr" else ""
    return ("query Account($after:String){rateLimit{cost remaining} "+d.ROOT+"{"+d.PIN+" "+
            field+"(first:100,after:$after,orderBy:{field:CREATED_AT,direction:ASC}){"
            "totalCount pageInfo{endCursor hasNextPage} nodes{number createdAt updatedAt state "
            "comments(first:1){totalCount} userContentEdits(first:1){totalCount} "+extra+"}}}}")


def population(token,stats):
    out={}
    for kind in ("issue","pr"):
        cursor=None
        visited=set()
        total=None
        for _ in range(60):
            data=repair.obtain(d.send,(token,roots_query(kind),{"after":cursor}),stats)["repository"]
            d.source(data)
            conn=data[d.FIELDS[kind]]
            if total is None:
                total=d.integer(conn["totalCount"])
            require(conn["totalCount"]==total)
            for item in conn["nodes"]:
                number=d.integer(item["number"])
                require(number>0 and number not in out and item["state"] in d.STATES[kind])
                census.timestamp(item["createdAt"])
                census.timestamp(item["updatedAt"])
                out[number]=(kind,item)
            if not conn["pageInfo"]["hasNextPage"]:
                break
            cursor=conn["pageInfo"]["endCursor"]
            require(d.opaque(cursor) and cursor not in visited)
            visited.add(cursor)
        require(not conn["pageInfo"]["hasNextPage"] and
                sum(k==kind for k,x in out.values())==total)
    return out


def root_counts(rows):
    roots={}
    child=Counter()
    for n,kind,idx,parent,ident,state,stamp,edits in rows:
        number=int(n)
        if parent=="0":
            require(number not in roots)
            roots[number]=(kind,state,stamp,int(edits))
        else:
            child[number,kind]+=1
    return roots,child


def impacted(rows,pop,since=None):
    roots,child=root_counts(rows)
    require(roots.keys()<=pop.keys())
    changed={}
    for n,(kind,item) in pop.items():
        expected=(kind,item["state"],item["createdAt"],d.integer(item["userContentEdits"]["totalCount"]))
        if (roots.get(n)!=expected or (since and census.timestamp(item["updatedAt"])>=since)
            or any(child[n,k]!=d.integer(item[d.FIELDS[k]]["totalCount"])
                   for k in d.NEST[kind] if k!="edit")):
            changed[n]=kind
    return changed


def run(prior,out):
    stamp=census.utc(census.dt.datetime.now(census.UTC))
    token=os.environ.pop("GITHUB_TOKEN")
    old=json.loads((prior/"metrics.json").read_bytes())
    require(old["observed"]["gaps"]==0 and old["observed"]["stopped"]==0)
    oldpath=prior/"conversations.tsv"
    evidence.conversation_check(oldpath,old["observed"])
    rows=[s.split("\t") for s in oldpath.read_text(encoding="ascii").splitlines()[1:]]
    scan=d.Projection().stats
    pop=population(token,scan)
    since=census.timestamp(old.get("previous_start",old["start"]))
    chosen=impacted(rows,pop,since)
    print(json.dumps(dict(roots=len(pop),changed=len(chosen),requests=scan["requests"])),flush=True)
    require(len(chosen)<=100)
    fresh=repair.refresh(token,chosen)
    lines=repair.combine(rows,chosen,[s.rstrip("\n").split("\t") for s in fresh.lines])
    combined=[s.rstrip("\n").split("\t") for s in lines]
    require(not impacted(combined,pop))
    counts=Counter(d.KINDS[x[1]] for x in combined)
    edits=Counter(x[3] for x in combined if x[1]=="edit")
    require(all(int(r[7])==edits[r[2]] for r in combined))
    stats=fresh.stats.copy()
    for field in ("cost","requests","bytes"):
        stats[field]+=scan[field]
    for k in d.KINDS.values():
        stats[k]=stats[k+"_expected"]=counts[k]
    stats["redacted"]=sum(x[5]=="REDACTED" for x in combined)
    out.mkdir()
    dest=out/"conversations.tsv"
    d.publish(dest,lines)
    metrics=dict(start=stamp,finish=census.utc(census.dt.datetime.now(census.UTC)),
                 previous_start=census.utc(since),verified_roots=len(chosen),population=len(pop),
                 states=evidence.conversation_check(dest,stats),observed=stats)
    (out/"metrics.json").write_text(json.dumps(metrics,sort_keys=True)+"\n",encoding="ascii")
    (out/"README.md").write_text(
        "# Diskuse, recenze a dostupné úpravy\n\n"
        f"Od {metrics['previous_start']} proběhl postupný sběr vláken. Kontrola od {stamp} prošla "
        f"{len(pop)} kořenových záznamů a znovu načetla {len(chosen)} změněných nebo nových podstromů. "
        f"Celkem {stats['pulls']} PR, {stats['issues']} Issues, {stats['comments']} komentářů, "
        f"{stats['reviews']} recenzí, {stats['threads']} vláken, {stats['inline']} řádkových komentářů "
        f"a {stats['edits']} dostupných záznamů historie úprav.\n\n"
        "[Strom diskusí](conversations.tsv) · [Metriky](metrics.json) · [Kontrola](SHA256SUMS)\n\n"
        "Parent odkazuje na row v témže souboru. ID 0 značí nedostupné číselné ID. "
        "Časy jsou v UTC. U počtů podřízených položek jsou jmenovatele odvozené z posledního úplného "
        "průchodu příslušného vlákna. Změny skryté před API nebo bez změny času a počtu mohou chybět. "
        "Obsah, identity a původní znění editací se nezveřejňují.\n",encoding="utf-8")
    print(json.dumps(dict(metrics,public_bytes=evidence.manifest(out,"conversations"))))


if __name__=="__main__":
    try:
        run(paths.prior_projection(sys.argv[1]), paths.new_projection(sys.argv[2]))
    except Exception as e:
        import traceback
        print(json.dumps(dict(lines=[x.lineno for x in traceback.extract_tb(e.__traceback__)])))
        sys.exit(1)
