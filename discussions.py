"""Read-only public conversation graph. No free text, URLs, actor IDs or opaque IDs.

row/parent are file-local ordinals. id is a numeric content ID where available.
at is createdAt, editedAt for edits and '-' for threads. -1 = edit count unknown.
Private mode additionally requests bodies/diffs and journals exact scoped responses.
Counts cover visible connections of discovered parents. A missing parent makes
its children's denominator unknown. A gap must not be interpreted as zero.
"""
from collections import deque
import http.client
import json
import os
from pathlib import Path
import re
import tempfile
import time

from census import timestamp
from edits import LIMIT, opaque, source
from ledger import encode, require, sha

HEADER = "number\tkind\trow\tparent\tid\tstate\tat\tedits\n"
ROOT = 'repository(owner:"Jasmetk0",name:"squash-tour-beta")'
PIN = "databaseId isPrivate nameWithOwner"
KINDS = {"pr": "pulls", "issue": "issues", "comment": "comments", "review": "reviews",
         "thread": "threads", "inline": "inline", "edit": "edits"}
TYPES = {"pr":"PullRequest", "issue":"Issue", "thread":"PullRequestReviewThread",
         "inline":"PullRequestReviewComment", "comment":"IssueComment", "review":"PullRequestReview"}
FIELDS = {"pr":"pullRequests", "issue":"issues", "thread":"reviewThreads",
          "inline":"comments", "comment":"comments", "review":"reviews", "edit":"userContentEdits"}
NEST = {"pr":("edit","comment","review","thread"), "issue":("edit","comment"),
        "comment":("edit",), "thread":("inline",), "review":("edit",), "inline":("edit",)}
SIZE = {"edit":18, "comment":6, "thread":3, "review":4, "inline":2}
STATES = {"pr":{"OPEN","CLOSED","MERGED"}, "issue":{"OPEN","CLOSED"},
          "review":{"APPROVED","CHANGES_REQUESTED","COMMENTED","DISMISSED"},
          "inline":{"SUBMITTED"}}
BAD = (TypeError, KeyError, ValueError, AttributeError, IndexError, OverflowError)


def connection(kind, top=False):
    """Templates use only local enumerations. All remote values are variables."""
    root = kind in ("pr", "issue")
    if root:
        args = "first:$size,after:$after,orderBy:{field:CREATED_AT,direction:ASC}"
    elif top:
        args = "first:80,after:$after"
    else:
        args = "first:" + str(SIZE[kind])
    if kind == "edit":
        fields = "id editedAt deletedAt diff @include(if:$private)"
    elif kind == "thread":
        fields = "id isResolved"
    else:
        fields = "id createdAt lastEditedAt body @include(if:$private) "
        fields += "number " if root else "fullDatabaseId "
        if kind in STATES:
            fields += "state"
    children = " ".join(connection(k) for k in NEST.get(kind, ()))
    return (FIELDS[kind] + "(" + args + "){totalCount pageInfo{hasNextPage endCursor}"
            " nodes{" + fields + " " + children + "}}")


def query(kind, parent):
    fields = connection(kind, True)
    if parent:
        params = "$id:ID!"
        selection = ("node(id:$id){id ... on " + TYPES[parent] + "{repository{" + PIN + "} "
                     + fields + "}}")
    else:
        params = "$size:Int!"
        selection = ROOT + "{" + PIN + " " + fields + "}"
    return "query ReadConversations($after:String,$private:Boolean!," + params + "){rateLimit{cost remaining} " + selection + "}"


def request(token, kind, parent, variables):
    return send(token, query(kind,parent), variables)


def send(token,selection,variables):
    require(selection.startswith("query ") and "mutation" not in selection)
    payload = encode(dict(query=selection, variables=variables)).encode()
    conn = http.client.HTTPSConnection("api.github.com", timeout=25)
    try:
        conn.request("POST", "/graphql", body=payload, headers={
            "Content-Type":"application/json", "User-Agent":"squash-engine-archive/1",
            "Authorization":"Bearer " + token})
        res = conn.getresponse()
        return res.status, res.headers, res.read(LIMIT+1)
    finally:
        conn.close()


def integer(n):
    require(type(n) is int and 0 <= n < 2**63)
    return n


def content_id(value):
    if value is None:
        return 0
    if isinstance(value, str):
        require(re.fullmatch("[0-9]{1,19}", value))
        value = int(value)
    return integer(value)


def describe(kind, node):
    if kind == "thread":
        require(type(node["isResolved"]) is bool)
        return ("RESOLVED" if node["isResolved"] else "UNRESOLVED"), "-", 0
    if kind == "edit":
        state = "REDACTED" if node["deletedAt"] else "RECORDED"
        at = node["editedAt"]
        count = 0
    else:
        state = "RECORDED"
        if kind in STATES:
            state = node["state"]
            require(state in STATES[kind])
        at = node["createdAt"]
        edits = node.get("userContentEdits")
        count = -1 if edits is None else integer(edits["totalCount"])
    timestamp(at)
    return state, at, count


class Projection:
    def __init__(self):
        self.batch = 40
        self.lines = []
        self.pending = deque()
        self.seen = set()
        self.visited = set()
        self.stats = dict(requests=0, bytes=0, gaps=0, stopped=0, denied=0,
                          redacted=0, cost=0, remaining=-1, tails=0, unknown_edits=0,errors=0,invalid=0,unvisited=0,unreadable=0)
        for key in KINDS.values():
            self.stats[key] = self.stats[key+"_expected"] = 0

    def append(self, kind, node, number, parent):
        ident = node["id"]
        require(opaque(ident) and (kind, ident) not in self.seen)
        if not parent:
            number = integer(node["number"])
            require(number > 0)
        state, at, count = describe(kind, node)
        key = content_id(node.get("fullDatabaseId"))
        idx = len(self.lines)+1
        self.lines.append(f"{number}\t{kind}\t{idx}\t{parent}\t{key}\t{state}\t{at}\t{count}\n")
        self.seen.add((kind, ident))
        self.stats[KINDS[kind]] += 1
        self.stats["redacted"] += int(state == "REDACTED")
        self.stats["unknown_edits"] += int(count < 0)
        for child in NEST.get(kind, ()):
            try:
                self.page(child, node[FIELDS[child]], (kind, ident, number, idx))
            except BAD:
                self.stats["gaps"] += 1
                self.stats["unreadable"] += 1

    def page(self, kind, obj, parent=None, prior=0, expected=None):
        total = integer(obj["totalCount"])
        name = KINDS[kind]
        if expected is None:
            self.stats[name+"_expected"] += total
        elif total != expected:
            self.stats["gaps"] += 1
        nodes = obj["nodes"]
        require(isinstance(nodes, list))
        before = self.stats[name]
        for node in nodes:
            try:
                self.append(kind, node, *(parent[2:] if parent else (0,0)))
            except BAD:
                self.stats["gaps"] += 1
                self.stats["invalid"] += 1
        covered = prior + self.stats[name] - before
        info = obj["pageInfo"]
        require(type(info["hasNextPage"]) is bool)
        if info["hasNextPage"]:
            cursor = info["endCursor"]
            require(opaque(cursor) and nodes and (kind,parent,cursor) not in self.visited)
            self.visited.add((kind,parent,cursor))
            put = self.pending.append if parent else self.pending.appendleft
            put((kind, parent, cursor, covered, total, self.batch))
        elif covered != total:
            self.stats["gaps"] += 1


def publish(output, lines):
    with tempfile.NamedTemporaryFile(mode="w", dir=output.parent, delete=False,
                                     encoding="ascii", newline="") as stream:
        temp = Path(stream.name)
        try:
            stream.write(HEADER)
            stream.writelines(lines)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.link(temp, output)
        finally:
            temp.unlink(missing_ok=True)


def collect(token, output, store=None):
    """Bounded crawl. Returned counters are required context for partial TSVs."""
    require(isinstance(token, str) and re.fullmatch("[!-~]+", token))
    output = Path(output)
    require(not os.path.lexists(output))
    graph = Projection()
    stats = graph.stats
    for root in ("issue", "pr"):
        graph.pending.append((root, None, None, 0, None, 40))
    start = time.monotonic()
    last = 0.0
    while graph.pending and stats["requests"] < 350 and time.monotonic()-start < 900:
        kind, parent, after, prior, expected, size = graph.pending.popleft()
        variables = dict(after=after, private=store is not None)
        if parent:
            variables["id"] = parent[1]
            stats["tails"] += 1
        else:
            variables["size"] = size
        time.sleep(max(0, last + 1 - time.monotonic()))
        last = time.monotonic()
        stats["requests"] += 1
        try:
            code, headers, raw = request(token, kind, parent[0] if parent else None, variables)
            stats["bytes"] += len(raw)
            stats["remaining"] = int(headers.get("X-RateLimit-Remaining","-1"))
            if code in (401,403,429) or headers.get("Retry-After"):
                stats["denied"] += 1
                stats["stopped"] = 1
                break
            require(code == 200 and len(raw) <= LIMIT)
            result = json.loads(raw)
            errors = result.get("errors", [])
            if any(e.get("type") == "RATE_LIMITED" for e in errors):
                stats["stopped"] = 1
                break
            rate = result["data"].get("rateLimit")
            if rate:
                stats["cost"] += integer(rate["cost"])
                if stats["remaining"]<0:
                    stats["remaining"] = integer(rate["remaining"])
            data = result["data"]["node" if parent else "repository"]
            if parent:
                require(data["id"] == parent[1])
                source(data["repository"])
            else:
                source(data)
        except BAD + (OSError, http.client.HTTPException, RecursionError):
            if 0 <= stats["remaining"] <= 25:
                stats["stopped"] = 1
                break
            if not parent and size > 10:
                graph.batch = size//2
                graph.pending.appendleft((kind,parent,after,prior,expected,graph.batch))
            else:
                stats["gaps"] += 1
            continue
        if store is not None:
            route = "conversations:" + kind + ":" + sha(encode(variables).encode())
            store.record(uri=route, family="conversation_pages", route=route, task=route, data=raw)
        stats["errors"] += len(errors)
        stats["gaps"] += len(errors)
        try:
            graph.page(kind, data[FIELDS[kind]], parent, prior, expected)
        except BAD:
            stats["gaps"] += 1
        if 0 <= stats["remaining"] <= 25 and graph.pending:
            break
    stats["unvisited"] = len(graph.pending)
    if graph.pending or stats["stopped"]:
        stats["stopped"] = 1
        stats["gaps"] += max(1, len(graph.pending))
    if graph.lines or not stats["gaps"]:
        publish(output, graph.lines)
    return stats
