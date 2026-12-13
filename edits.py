"""Private, read-only capture of the available edit summaries of REST-discovered nodes.

GitHub may redact diffs and drop intermediate revisions. A successful visit
only describes the returned connection, never the entire history of a body.
Call under the same exclusive vault lock as REST sync.
"""
import http.client
import json
import re
import time

import ledger


QUERY = """query EngineEdits($id: ID!, $after: String) {
  repository(owner:"Jasmetk0", name:"squash-tour-beta") { databaseId isPrivate nameWithOwner }
  node(id:$id) {
    id __typename
    ... on RepositoryNode { repository { databaseId isPrivate nameWithOwner } }
    ... on Comment {
      includesCreatedEdit lastEditedAt
      userContentEdits(first:50, after:$after) {
        totalCount pageInfo { hasNextPage endCursor }
        nodes { id createdAt editedAt updatedAt deletedAt diff editor { login } deletedBy { login } }
      }
    }
  }
}"""
TYPES = {"issues": "Issue", "pulls": "PullRequest", "comments": "IssueComment",
         "reviews": "PullRequestReview", "review_comments": "PullRequestReviewComment",
         "commit_comments": "CommitComment"}
LIMIT = 16 * 1024 * 1024


def opaque(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[a-zA-Z0-9._+/=-]{1,2048}", value))


def request(token, ident, after):
    payload = ledger.encode({"query": QUERY, "variables": {"id": ident, "after": after}})
    conn = http.client.HTTPSConnection("api.github.com", timeout=30)
    try:
        conn.request("POST", "/graphql", body=payload.encode(), headers={
            "Content-Type": "application/json", "User-Agent": "squash-engine-archive/1",
            "Authorization": "Bearer " + token})
        response = conn.getresponse()
        return response.status, response.headers, response.read(LIMIT+1)
    finally:
        conn.close()


def source(repo):
    ledger.require(repo["databaseId"] == 1195215286 and type(repo["databaseId"]) is int
                   and repo["nameWithOwner"] == "Jasmetk0/squash-tour-beta"
                   and repo["isPrivate"] is False)


def jobs(store, stats):
    tasks = dict((k, (n, t)) for k, n, t in store.db.execute(
        "SELECT task,next,seen FROM cursor WHERE task LIKE 'edit:%'"))
    records = store.db.execute("""SELECT v.family, json_extract(v.doc,'$.node_id')
        FROM current c JOIN version v ON c.version=v.id
        WHERE v.family IN ('issues','pulls','comments','reviews','review_comments','commit_comments')""")
    pending = []
    for family, ident in records:
        if not opaque(ident):
            stats["missing"] += 1
            continue
        marker, last = tasks.get("edit:" + ident, ("", ""))
        pending.append((not bool(marker), last, ident, family, marker))
    stats["eligible"] = len(pending)
    return sorted(pending)


def project(node, marker, errors):
    """Return records and a resumable state. Strictly reject cycles, repeats and drift."""
    state = json.loads(marker) if marker else {"ids": [], "cursors": [], "missing": 0}
    history = node and node.get("userContentEdits")
    if not history:
        return [], "", state["missing"] + 1
    total, parts, page = history["totalCount"], history["nodes"], history["pageInfo"]
    ledger.require(type(total) is int and total == state.setdefault("total", total) and total >= 0)
    ledger.require(isinstance(parts, list) and len(parts) <= 50)
    records = []
    state["missing"] += int(bool(errors))
    if node.get("lastEditedAt") and total == 0:
        state["missing"] += 1
    for part in parts:
        if part is None:
            state["missing"] += 1
            state["ids"].append(None)
            continue
        key = part["id"]
        ledger.require(opaque(key) and key not in state["ids"])
        state["ids"].append(key)
        diff = part.get("diff")
        if not isinstance(diff, str) or part.get("deletedAt"):
            state["missing"] += 1
            diff = None
        records.append(dict(id=key, parent=node["id"], kind=node["__typename"],
                            body=diff, revision=part))
    more = page["hasNextPage"]
    ledger.require(type(more) is bool and len(state["ids"]) <= total)
    if more:
        cursor = page["endCursor"]
        ledger.require(parts and len(state["ids"]) < total and opaque(cursor)
                       and cursor not in state["cursors"])
        state["cursors"].append(cursor)
        return records, ledger.encode(state), state["missing"]
    ledger.require(len(state["ids"]) == total)
    return records, "", state["missing"]


def process(store, family, ident, marker, raw, stats):
    response = json.loads(raw)
    data = response["data"]
    source(data["repository"])
    node = data.get("node")
    if node is not None:
        source(node["repository"])
        ledger.require(node["id"] == ident and node["__typename"] == TYPES[family])
    task = "edit:" + ident
    route = task + "/page/" + ledger.sha(marker.encode())
    # Store byte-for-byte response BEFORE advancing the projection cursor.
    store.record(uri=route, family="edit_responses", route=task, task="raw:" + task, data=raw)
    stats["pages"] += 1
    try:
        rows, next_state, missing = project(node, marker, response.get("errors"))
    except (ValueError, KeyError, TypeError, AttributeError):
        # A stale cursor, shape change or changing page set gets a fresh pass
        # on the next rotation. The exact old response remains recoverable.
        rows, next_state, missing = [], "", 1
    uri = task + "/summary"
    if missing:
        store.record(uri=uri, family="edits", route=task, task=task, status=206)
    # A partial page cannot clear a previous gap; only a complete clean pass can.
    store.record(uri=route+"/rows" if missing or next_state else uri, family="edits",
                 route=task, task=task, data=ledger.encode(rows).encode(), next_uri=next_state)
    stats["edits"] += len(rows)
    if not next_state:
        stats["completed"] += 1
        stats["missing"] += missing
    return next_state


def collect(store, token, budget):
    """One bounded round, prioritizing interrupted nodes, unvisited nodes, then oldest visits."""
    ledger.require(type(budget) is int and budget >= 0 and isinstance(token, str)
                   and bool(re.fullmatch("[!-~]+", token)))
    stats = dict(eligible=0, requests=0, response_bytes=0, pages=0, completed=0,
                 edits=0, missing=0, stopped=0)
    hold = store.home / "retry-after"
    deadline = time.monotonic()+2700
    last = 0.0
    for _, _, ident, family, marker in jobs(store, stats):
        while True:
            if stats["requests"] >= budget or time.monotonic() >= deadline or (
                    hold.exists() and int(hold.read_bytes()) > time.time()):
                stats["stopped"] = 1
                break
            after = json.loads(marker)["cursors"][-1] if marker else None
            ledger.require(after is None or opaque(after))
            time.sleep(max(0, last + 1.0 - time.monotonic()))
            last = time.monotonic()
            stats["requests"] += 1
            try:
                status, headers, raw = request(token, ident, after)
                stats["response_bytes"] += len(raw)
                exhausted = int(headers.get("X-RateLimit-Remaining", "100")) <= 5
                retry = int(headers.get("Retry-After", "0"))
                if status in (403, 429) or exhausted or retry:
                    until = int(time.time()) + max(60, retry)
                    if exhausted:
                        until = max(until, int(headers.get("X-RateLimit-Reset", "0"))+2)
                    ledger.atomic(hold, str(until).encode())
                if status != 200 or len(raw) > LIMIT:
                    stats["stopped"] = 1
                    break
                body = json.loads(raw)
                if any(e.get("type") == "RATE_LIMITED" for e in body.get("errors", [])):
                    if not hold.exists() or int(hold.read_bytes()) < time.time()+60:
                        ledger.atomic(hold, str(int(time.time())+61).encode())
                    stats["stopped"] = 1
                    break
                if not (body.get("data") or {}).get("repository"):
                    stats["missing"] += 1
                    stats["stopped"] = 1
                    break
            except (http.client.HTTPException, OSError, ValueError, AttributeError, TypeError):
                stats["stopped"] = 1
                break
            marker = process(store, family, ident, marker, raw, stats)
            if not marker:
                break
        if stats["stopped"]:
            break
    stats["gaps"] = store.db.execute("SELECT COUNT(*) FROM gap WHERE uri LIKE 'edit:%'").fetchone()[0]
    return stats
