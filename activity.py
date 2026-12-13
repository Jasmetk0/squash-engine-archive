"""Archive public event IDs and timestamps without actors, labels, URLs or messages."""
from collections import Counter
import hashlib
import json
import re
import time
from urllib.parse import urlsplit, parse_qsl

import census
import timeline

FEED={"PushEvent","IssuesEvent","IssueCommentEvent","PullRequestEvent","PullRequestReviewEvent",
      "PullRequestReviewCommentEvent","ReleaseEvent","CreateEvent","DeleteEvent","WatchEvent",
      "ForkEvent","CommitCommentEvent","PublicEvent","DiscussionEvent","GollumEvent","MemberEvent"}
TYPES={"normal","push","force_push","forced","branch_creation","branch_deletion",
       "pr_merge","merge_queue_merge","created","deleted","merge"}
ISSUE={"assigned","unassigned","closed","commented","merged","referenced","renamed","reopened",
       "review_requested","review_request_removed","review_dismissed","reviewed","labeled","unlabeled",
       "locked","unlocked","milestoned","demilestoned","converted_to_draft","ready_for_review",
       "connected","disconnected","head_ref_deleted","head_ref_restored","head_ref_force_pushed",
       "base_ref_changed","pinned","unpinned","marked_as_duplicate","unmarked_as_duplicate",
       "cross-referenced","added_to_project","removed_from_project","mentioned","subscribed","unsubscribed",
       "deployed","deployment_environment_changed","automatic_base_change_succeeded","auto_merge_enabled",
       "auto_merge_disabled","committed","closed_as_not_planned","closed_as_completed"}
CONFIG={"feed":("/events",3),"activity":("/activity",470),"issues":("/issues/events",100)}
HEADER="group\tid\tat\ttype\tnumber\tbefore\tafter\tref_sha256\n"


def oid(value):
    if not value:
        return "-"
    census.check(isinstance(value,str) and re.fullmatch("[a-f0-9]{40}",value))
    return value


def project(family, record):
    ident=record["id"]
    if isinstance(ident,str):
        census.check(re.fullmatch("[1-9][0-9]{0,18}",ident))
        ident=int(ident)
    census.check(census.number(ident)>0)
    when=census.timestamp((record.get("timestamp") or record["pushed_at"])
                          if family=="activity" else record["created_at"])
    number=0
    before=after=ref="-"
    if family=="feed":
        census.check(record["repo"]["id"]==1195215286 and record["public"] is True)
        label=record["type"] if record["type"] in FEED else "other"
    elif family=="activity":
        label=record.get("activity_type") or record.get("push_type")
        label=label if label in TYPES else "other"
        before=oid(record.get("before"))
        after=oid(record.get("after"))
        if record.get("ref"):
            ref=hashlib.sha256(record["ref"].encode()).hexdigest()
    else:
        census.check(family=="issues")
        label=record["event"] if record["event"] in ISSUE else "other"
        number=census.number((record.get("issue") or {}).get("number",0))
    return (family,str(ident),census.utc(when),label,str(number),before,after,ref)


def following(path,links):
    matches=re.findall(r'<([^>]+)>;\s*rel="next"',links)
    if not matches:
        census.check('rel="next"' not in links)
        return None
    census.check(len(matches)==1)
    u=urlsplit(matches[0])
    census.check(u.scheme=="https" and u.netloc=="api.github.com" and not u.fragment)
    census.check(u.path in (census.BASE+path,"/repositories/1195215286"+path))
    pairs=parse_qsl(u.query,keep_blank_values=True,strict_parsing=True,max_num_fields=10)
    q=dict(pairs)
    census.check(len(q)==len(pairs) and q.keys()<={"per_page","page","after","before","direction"})
    census.check(q.get("per_page","100")=="100" and any(k in q for k in ("page","after","before")))
    census.check(all(re.fullmatch("[A-Za-z0-9_+./:=~-]{1,2048}",x) for x in q.values()))
    q["per_page"]=100
    return q


def collect(client,output):
    timeline.verify_source(client)
    overall={}
    with output.open("x",encoding="ascii",newline="\n") as f:
        f.write(HEADER)
        for family,(path,limit) in CONFIG.items():
            pos={"per_page":100}
            cursors=set()
            rows={}
            types=Counter()
            gaps=duplicates=pages=0
            while (pos and pages<limit and client.requests<client.limit-1 and not client.stop
                   and getattr(client,"remaining",9999)>25):
                key=tuple(sorted(pos.items()))
                if key in cursors:
                    gaps+=1
                    break
                cursors.add(key)
                try:
                    page,links=client.get(census.BASE+path,**pos)
                    census.check(isinstance(page,list) and len(page)<=100)
                    pages+=1
                    for record in page:
                        try:
                            row=project(family,record)
                        except (census.Gap,ValueError,TypeError,KeyError,AttributeError):
                            gaps+=1
                            continue
                        if row[1] in rows:
                            duplicates+=1
                            if rows[row[1]]!=row:
                                gaps+=1
                        else:
                            rows[row[1]]=row
                            types[row[3]]+=1
                    pos=following(path,links)
                    if page and not rows and gaps>=len(page):
                        raise RuntimeError("unrecognized activity schema")
                except (census.Gap,ValueError,KeyError,TypeError):
                    gaps+=1
                    break
            for row in sorted(rows.values(),key=lambda x:(x[2],int(x[1]))):
                f.write("\t".join(row)+"\n")
            overall[family]=dict(rows=len(rows),pages=pages,gaps=gaps,duplicates=duplicates,
                                 more=int(bool(pos)),types=dict(types))
            print(json.dumps(overall[family]),flush=True)
    client.deadline=time.monotonic()+35
    timeline.verify_source(client)
    return overall
