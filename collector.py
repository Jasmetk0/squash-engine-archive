"""Read-only, bounded synchronization of the single pinned public project."""
import http.client
import json
import os
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit, parse_qsl, urlencode
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request

import ledger
import origins3

REPO = "Jasmetk0/squash-tour-beta"
BASE = "https://api.github.com/repos/" + REPO
RID = 1195215286
ROOTS = [
    ("events","events",""),("activity","activity",""),
    ("actions/artifacts","artifacts","artifacts"),("actions/runs","runs","workflow_runs"),
    ("actions/workflows","workflows","workflows"),
    ("issues?state=all&sort=updated&direction=desc","issues",""),
    ("pulls?state=all&sort=updated&direction=desc","pulls",""),
    ("issues/comments?sort=updated&direction=desc","comments",""),
    ("pulls/comments?sort=updated&direction=desc","review_comments",""),
    ("issues/events","issue_events",""),("comments","commit_comments",""),
    ("commits?sha=buuk","commits",""), ("branches","branches",""), ("tags","tags",""),
    ("releases","releases",""), ("milestones?state=all","milestones",""),
    ("labels","labels",""),("rulesets","rulesets",""),("forks","forks",""),
    ("languages","languages",""), ("topics","topics",""), ("community/profile","community",""),
    ("deployments","deployments",""),("environments","environments","environments"),
    ("actions/permissions/artifact-and-log-retention","retention",""),
]
SINGLES = {"repository","retention","attempts","pull_details","languages","topics","community","run_approvals"}


class Budget(Exception):
    """Stop safely. The next invocation resumes at the last confirmed cursor."""


class RefuseRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def api_uri(url, expected=None):
    parts = urlsplit(url)
    ledger.require(parts.scheme == "https" and parts.netloc == "api.github.com" and not parts.fragment)
    for prefix in ("/repos/"+REPO,"/repositories/"+str(RID)):
        if parts.path == prefix or parts.path.startswith(prefix + "/"):
            path = parts.path[len(prefix):]
            break
    else:
        raise ValueError("unapproved repository")
    ledger.require(re.fullmatch(r"[/A-Za-z0-9_-]*",path) and "//" not in path)
    if expected is not None:
        ledger.require(path == urlsplit(expected).path[len("/repos/"+REPO):])
    params = parse_qsl(parts.query, keep_blank_values=True, max_num_fields=24)
    ledger.require(all(k in {"page","per_page","since","before","after","cursor","direction","sort",
                              "sha","state","filter","first","last","time_period"} for k,v in params))
    options = dict(params)
    ledger.require(len(options) == len(params))
    if expected is not None:
        query = dict(parse_qsl(urlsplit(expected).query, keep_blank_values=True, max_num_fields=24))
        for key in ("sha", "state", "sort", "direction", "filter", "per_page"):
            if key in query and key in options:
                ledger.require(query[key] == options[key])
    return BASE + path + (("?" + urlencode(params)) if params else "")


def next_page(headers, uri):
    link = headers.get("Link","")
    found = re.findall(r'<([^>]+)>;\s*rel="next"',link)
    if not found:
        ledger.require('rel="next"' not in link)
        return ""
    ledger.require(len(found)==1)
    nxt = api_uri(found[0],uri)
    ledger.require(nxt != uri)
    return nxt


def signed_host(url):
    p = urlsplit(url)
    return (p.scheme=="https" and not p.username and not p.password and not p.fragment
            and p.port in (None,443) and bool(re.fullmatch(
                r"(?:[a-z0-9-]+\.blob\.core\.windows\.net|[a-z0-9-]+\.actions\.githubusercontent\.com|"
                r"objects\.githubusercontent\.com|release-assets\.githubusercontent\.com|"
                r"github-production-[a-z0-9-]+\.s3(?:\.[a-z0-9-]+)?\.amazonaws\.com)", p.hostname or "")))


class Client:
    def __init__(self, store, requests, token=None):
        self.store = store
        self.limit = requests if token else min(48,requests)
        self.token = token
        self.used = self.received = 0
        self.deadline = time.monotonic()+2700
        self.net = build_opener(ProxyHandler({}),RefuseRedirect())
        self.hold = store.home / "retry-after"
        self.last = 0.0
        self.authorized = False
        self.hot = {}
        self.reused = 0

    def stop(self, headers, minimum):
        retry = max(int(time.time())+minimum, int(time.time())+int(headers.get("Retry-After","0")))
        if int(headers.get("X-RateLimit-Remaining","50")) <= 5:
            retry = max(retry, int(headers.get("X-RateLimit-Reset","0"))+2)
        ledger.atomic(self.hold,str(retry).encode())

    def request(self, uri, etag="", binary=False, offset=0):
        ledger.require(type(offset) is int and offset >= 0 and (binary or offset == 0))
        if self.used>=self.limit or time.monotonic()>=self.deadline or (
                self.hold.exists() and int(self.hold.read_bytes()) > time.time()):
            raise Budget()
        headers={"User-Agent":"squash-engine-archive/1","Accept":"application/vnd.github+json",
                 "X-GitHub-Api-Version":"2026-03-10"}
        if self.token:
            headers["Authorization"]="Bearer "+self.token
        if etag:
            headers["If-None-Match"]=etag
        request=Request(api_uri(uri),headers=headers,method="GET")
        self.used += 1
        time.sleep(max(0,0.18-(time.monotonic()-self.last)))
        self.last=time.monotonic()
        try:
            res=self.net.open(request,timeout=45)
        except HTTPError as exc:
            h=exc.headers
            if exc.code==429 or h.get("Retry-After") or (
                exc.code==403 and (int(h.get("X-RateLimit-Remaining","100"))<=5 or
                                   b"Resource not accessible" not in exc.read(4096))):
                self.stop(h,90)
                exc.close()
                raise Budget() from None
            if int(h.get("X-RateLimit-Remaining","100")) <= 5:
                self.stop(h,60)
            if exc.code in (301,302,303,307,308) and binary:
                dest=h.get("Location","")
                exc.close()
                ledger.require(signed_host(dest))
                # Build a fresh request, no Authorization, referer or cookies.
                download = {"User-Agent":"squash-engine-archive/1", "Accept-Encoding":"identity"}
                if offset:
                    download["Range"] = f"bytes={offset}-"
                return self.net.open(Request(dest,headers=download,method="GET"),timeout=90)
            if exc.code in (500,502,503,504):
                self.stop(h,60)
            raise
        if int(res.headers.get("X-RateLimit-Remaining","100"))<=5:
            self.stop(res.headers,60)
        return res

    def open_binary(self, route):
        return self._binary(route, 0)

    def open_binary_range(self, route, offset):
        ledger.require(type(offset) is int and offset > 0)
        return self._binary(route, offset)

    def _binary(self, route, offset):
        ledger.require(self.authorized and re.fullmatch(
            r"actions/(artifacts/[0-9]+/zip|runs/[0-9]+/attempts/[0-9]+/logs)",route))
        if not offset:
            return self.request(BASE+"/"+route,binary=True)
        return self.request(BASE+"/"+route,binary=True,offset=offset)

    def page(self, uri, family, route, task, key):
        uri=api_uri(uri,BASE+("/"+route if route else ""))
        old=self.store.previous(uri)
        if old and old[3] > time.time() and family!="repository":
            if task.startswith("work:"):
                with self.store.db:
                    self.store.db.execute("UPDATE queue SET due=? WHERE route=?", (old[3],route))
            return None
        if task.startswith(("work:", "rescue:")) and old and self.hot.get(uri) == old:
            # One request may serve all three lanes in one sync. The local
            # receipt copies the cursor, never pretending a new network read.
            data = self.store.read(old[0])
            batch = ledger.rows(data, key)
            count = json.loads(data).get("total_count") if key else None
            self.store.record(uri=uri,family=family,task=task,route=route,key=key,
                              status="cached",data=data,next_uri=old[2],etag=old[1],
                              until=old[3],population=count)
            self.reused += 1
            return batch, old[2]
        status=200
        population = task.startswith(("work:", "rescue:")) and family in {"artifacts", "runs", "jobs", "suites", "checks"}
        # A newly appended page may leave the old last page's bytes and ETag
        # unchanged, while a 304 can omit Link. Refresh a full terminal page.
        tag = old[1] if old else ""
        if tag and not old[2] and family not in SINGLES:
            if len(ledger.rows(self.store.read(old[0]), key)) >= 100:
                tag = ""
        try:
            with self.request(uri,tag) as response:
                headers=response.headers
                data=response.read(32*1024*1024+1)
                self.received+=len(data)
                ledger.require(len(data)<=32*1024*1024)
                nxt=next_page(headers,uri)
                etag=headers.get("ETag","")
        except HTTPError as exc:
            status=exc.code
            headers=exc.headers
            exc.close()
            if status==304 and old:
                data=self.store.read(old[0])
                etag=headers.get("ETag",old[1])
                nxt=next_page(headers,uri) if headers.get("Link") else old[2]
            else:
                self.store.record(uri=uri,family=family,task=task,route=route,key=key,status=status)
                if status==401:
                    raise Budget() from None
                return None
        except (OSError,http.client.HTTPException):
            self.store.record(uri=uri,family=family,task=task,route=route,key=key,status=0)
            self.stop({},60)
            raise Budget() from None
        batch=ledger.rows(data,key)
        if family=="repository":
            ledger.require(len(batch)==1 and batch[0].get("id")==RID and batch[0].get("private") is False
                           and batch[0].get("full_name")==REPO and batch[0].get("visibility")=="public")
        count = None
        if population and key:
            count = json.loads(data).get("total_count")
            ledger.require(count is None or (type(count) is int and 0 <= count < 2**63))
        until=int(time.time())+int(headers.get("X-Poll-Interval","0"))
        self.store.record(uri=uri,family=family,task=task,route=route,key=key,status=status,
                          data=data,next_uri=nxt,etag=etag,until=until,population=count)
        if task.startswith("hot:"):
            self.hot[uri] = self.store.previous(uri)
        return batch,nxt

    def identify(self):
        self.authorized=bool(self.page(BASE,"repository","","identity",""))
        ledger.require(self.authorized)

    def pages(self, route, key="", resume=False, max_pages=None, family=None, lane="rescue"):
        ledger.require(self.authorized)
        family=family or {"actions/artifacts":"artifacts","actions/runs":"runs"}[route]
        start=BASE+"/"+route
        if family not in SINGLES:
            start+=("&" if "?" in route else "?")+"per_page=100"
        task=lane+":"+route
        cursor=self.store.db.execute("SELECT next FROM cursor WHERE task=?",(task,)).fetchone()
        uri=cursor[0] if resume and cursor and cursor[0] else start
        if family=="artifacts" and lane=="rescue" and self.token:
            max_pages=min(120,max(5,(self.limit-self.used)//2))
        seen=set()
        while uri and (max_pages is None or len(seen)<max_pages):
            ledger.require(uri not in seen)
            seen.add(uri)
            result=self.page(uri,family,route,task,key)
            if result is None:
                return
            batch,uri=result
            yield from batch

    def scan(self, route, family, key, lane):
        for _ in self.pages(route,key,True,1,family,lane):
            pass

    def refresh(self):
        # Keep hot pages current even during a multi-week backfill.
        # Reserve a slot for a queued detail even with a small request cap.
        recent = dict(self.store.db.execute("SELECT task,seen FROM cursor WHERE task LIKE 'hot:%'"))
        for route,family,key in sorted(ROOTS[:8], key=lambda x: recent.get("hot:"+x[0], "")):
            if self.limit - self.used <= 1:
                return
            for _ in self.pages(route,key,False,1,family,"hot"):
                pass

    def work(self):
        db=self.store.db
        with db:
            db.executemany("INSERT OR IGNORE INTO queue VALUES(?,?,?,0,0)",ROOTS)
        origins3.schedule(db)
        # Repeated revalidation of a single route also advances this rotation.
        turn=db.execute("SELECT coalesce(sum(turns),0) FROM work_turn").fetchone()[0]
        # Revisit base lists independently of the growing per-item job queue.
        # Rotate by last durable page. A failed page keeps its cursor.
        roots={r[0] for r in ROOTS}
        while self.used < self.limit:
            now=int(time.time())
            slots=",".join("?"*len(roots))
            row=db.execute(f"""SELECT route,family,subkey FROM queue WHERE due<=?
                 AND route IN ({slots}) ORDER BY last,route LIMIT 1""",(now,*roots)).fetchone()
            postpone = bool(row and self.limit - self.used == 1 and turn % 2)
            if row and not postpone:
                self.scan(*row,"work")
            if self.used >= self.limit:
                break
            child=origins3.next_child(db,now,turn)
            turn+=1
            if not child:
                child=db.execute(f"""SELECT route,family,subkey FROM queue WHERE due<=?
                 AND route NOT IN ({slots}) ORDER BY last, rowid LIMIT 1""",(now,*roots)).fetchone()
            if child:
                self.scan(*child,"work")
            elif postpone:
                self.scan(*row,"work")
            if not row and not child:
                return
