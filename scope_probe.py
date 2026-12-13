"""Read-only, public aggregate inventory. No log downloads, names, text or URLs."""
import collections
import http.client
import json
import os
from pathlib import Path
import tempfile
import time

import census
import vaultgit


def graph(token):
    query = """query { repository(owner:"Jasmetk0", name:"squash-tour-beta") {
          databaseId isPrivate projectsV2(first:1) { totalCount }
          discussions(first:1) { totalCount }
          pullRequests(first:5,orderBy:{field:CREATED_AT,direction:DESC}){
            nodes { reactions(first:1){totalCount} reviews(first:1){totalCount}
              reviewThreads(first:1){totalCount} userContentEdits(first:1){totalCount} }
          } } }"""
    conn = http.client.HTTPSConnection("api.github.com", timeout=15)
    try:
        conn.request("POST","/graphql",json.dumps(dict(query=query)), {
            "Authorization":"Bearer "+token, "User-Agent":"archive-coverage",
            "Content-Type":"application/json"})
        response = conn.getresponse()
        data = response.read(1024**2)
        out = dict(graph_status=response.status, graph_bytes=len(data))
        obj = json.loads(data)
        out["graph_errors"] = len(obj.get("errors", []))
        repo = (obj.get("data") or {}).get("repository")
        if not repo:
            return out
        census.check(repo["databaseId"] == 1195215286 and repo["isPrivate"] is False)
        for key in ("projectsV2", "discussions"):
            if repo.get(key):
                out[key] = census.number(repo[key]["totalCount"])
        rows = (repo.get("pullRequests") or {}).get("nodes") or []
        out["sample_prs"] = len(rows)
        for key in ("reactions","reviews","reviewThreads","userContentEdits"):
            if rows and all(row and row.get(key) for row in rows):
                out["sample_"+key] = sum(census.number(row[key]["totalCount"]) for row in rows)
        return out
    finally:
        conn.close()


def probe(client):
    index=census.PublicIndex()
    result=census.census(client,index=index)
    census.check("source" not in result["errors"])
    result.pop("buuk_sha",None)
    print(json.dumps(result),flush=True)
    extra={}
    errors={}
    def observe(label, method):
        try:
            extra[label]=census.number(method())
        except census.Gap as exc:
            errors[label]=exc.code
        except (ValueError,TypeError,KeyError,IndexError):
            errors[label]=2

    for key in ("deployments","rulesets","forks","contributors","issues/events","events"):
        observe(key, lambda: census.count(client,"/"+key))
    for key in ("actions/caches","environments","actions/artifacts"):
        observe(key,lambda: client.get(census.BASE+"/"+key,per_page=1)[0]["total_count"])
    base=census.BASE + "/commits/buuk"
    for endpoint in ("check-runs","check-suites","status"):
        observe(endpoint,lambda: client.get(base+"/"+endpoint,per_page=1)[0]["total_count"])
    checks,_=client.get(base+"/check-runs",per_page=100)
    items=checks.get("check_runs",[])
    extra["checks_examined"]=len(items)
    extra["annotation_count"]=sum(census.number(t["output"]["annotations_count"]) for t in items)
    if index.deadlines:
        live=sorted(index.deadlines)
        extra["largest_bytes"]=max(x[2] for x in live)
        extra["over_gib"]=sum(x[2]>2**30 for x in live)
        for h in (6,24,168):
            rows=[row for row in live if census.timestamp(row[0])<=census.timestamp(result["at"])+census.dt.timedelta(hours=h)]
            extra["items_"+str(h)]=len(rows)
            extra["bytes_"+str(h)]=sum(row[2] for row in rows)
    # A small deterministic sample of latest and repeated attempts.
    feed,_=client.get(census.BASE+"/actions/runs",per_page=100)
    sample=[r for r in feed["workflow_runs"] if r["status"]=="completed" and r["conclusion"]!="skipped"][:4]
    seen=set()
    for r in sample:
        rid=census.number(r["id"])
        for n in {1,census.number(r["run_attempt"])}:
            prefix=census.BASE+f"/actions/runs/{rid}/attempts/{n}"
            try:
                meta,_=client.get(prefix)
                census.check(meta["id"]==rid and meta["run_attempt"]==n)
                jobs,_=client.get(prefix+"/jobs",per_page=100)
                seen.add((rid,n))
                for job in jobs["jobs"]:
                    extra["jobs"]=extra.get("jobs",0)+1
                    extra["steps"]=extra.get("steps",0)+len(job.get("steps",[]))
            except census.Gap as exc:
                errors["sample_jobs"]=exc.code
    extra["attempts"]=len(seen)
    extra["requests"]=client.requests
    extra["response_bytes"]=client.response_bytes
    print(json.dumps(dict(metadata=extra,errors=errors)),flush=True)
    if not client.stop:
        print(json.dumps(graph(client.token)),flush=True)
    with tempfile.TemporaryDirectory() as work:
        try:
            result=vaultgit._git(Path(work),"ls-remote","--exit-code",
               "https://github.com/Jasmetk0/squash-tour-beta.wiki.git",protocol="https",timeout=60)
            print(json.dumps(dict(wiki_readable=1,wiki_refs=len(result.splitlines()))))
        except vaultgit.VaultError:
            print(json.dumps(dict(wiki_readable=0)))


if __name__=="__main__":
    try:
        client=census.Client(os.environ.pop("GITHUB_TOKEN"))
        client.limit=200
        client.deadline=time.monotonic()+500
        probe(client)
    except Exception as exc:
        raise SystemExit("Survey incomplete: "+type(exc).__name__) from None
