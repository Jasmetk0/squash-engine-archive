"""Read the actual merge OID when REST list responses omit it."""
from dataclasses import replace
import http.client
import json
import re
import time

from census import REPO, Gap, check, number, timestamp

QUERY = """query PublicMerges($after: String) {
  repository(owner:"Jasmetk0",name:"squash-tour-beta") {
    databaseId isPrivate nameWithOwner
    pullRequests(states:[MERGED],first:100,after:$after,orderBy:{field:CREATED_AT,direction:ASC}) {
      nodes { number mergedAt mergeCommit { oid } }
      pageInfo { hasNextPage endCursor }
    }
  }
}"""


def request(token, after):
    conn=http.client.HTTPSConnection("api.github.com",timeout=20)
    try:
        body=json.dumps({"query":QUERY,"variables":{"after":after}})
        conn.request("POST","/graphql",body=body,headers={"Authorization":"Bearer "+token,
                     "Content-Type":"application/json","User-Agent":"squash-engine-archive/1"})
        response=conn.getresponse()
        return response.status,response.headers,response.read(2*1024*1024+1)
    finally:
        conn.close()


def complete(client, rows):
    pending={k for k,r in rows.items() if r.state=="merged" and r.merge_sha=="-"}
    if not pending or not getattr(client,"token",None):
        return
    after=None
    seen=set()
    client.merge_requests=0
    client.merge_matches=0
    while pending and client.merge_requests<40 and client.requests<client.limit and not client.stop:
        if client.merge_requests:
            time.sleep(1)
        client.merge_requests+=1
        client.requests+=1
        try:
            status,h,raw=request(client.token,after)
            client.response_bytes+=len(raw)
            if status==429 or h.get("Retry-After") or int(h.get("X-RateLimit-Remaining",100))<5:
                client.stop=True
                return
            if status!=200 or len(raw)>2*1024*1024:
                return
            result=json.loads(raw)
        except (ValueError,http.client.HTTPException,OSError):
            return
        if result.get("errors"):
            return
        repo=result["data"]["repository"]
        check(repo["databaseId"]==1195215286 and repo["isPrivate"] is False
              and repo["nameWithOwner"]==REPO,5)
        page=repo["pullRequests"]
        for item in page["nodes"]:
            n=number(item["number"])
            if n not in pending or not item.get("mergeCommit"):
                continue
            oid=item["mergeCommit"]["oid"]
            check(re.fullmatch(r"[a-f0-9]{40}",oid))
            if timestamp(item["mergedAt"])==timestamp(rows[n].merged):
                rows[n]=replace(rows[n],merge_sha=oid)
                pending.remove(n)
                client.merge_matches+=1
        info=page["pageInfo"]
        if not info["hasNextPage"]:
            return
        after=info["endCursor"]
        check(isinstance(after,str) and 0<len(after)<2048 and after not in seen)
        seen.add(after)
