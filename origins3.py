"""Private, replayable joins over the original GitHub pages. Never publish these rows."""
import json
import re
from urllib.parse import urlsplit

import ledger


def schedule(db):
    """Retry multi-attempt jobs separately. A single attempt already has filter=all."""
    def tasks():
        for ident, attempts in db.execute("""SELECT ident,max(json_extract(doc,'$.run_attempt'))
                FROM version WHERE family='runs' GROUP BY ident HAVING max(json_extract(doc,'$.run_attempt'))>1"""):
            for n in range(1, int(attempts)+1):
                yield f"actions/runs/{int(ident)}/attempts/{n}/jobs", "jobs", "jobs"
        for (number,) in db.execute("""SELECT c.ident FROM current c
                JOIN version v ON c.version=v.id WHERE c.family IN ('issues','issue_links','pulls')
                AND json_extract(doc,'$.comments')>0"""):
            yield f"issues/{int(number)}/comments", "comments", ""
        for (number,) in db.execute("""SELECT json_extract(doc,'$.number')
                FROM current c JOIN version v ON c.version=v.id
                WHERE c.family='pull_details' AND json_extract(doc,'$.review_comments')>0"""):
            yield f"pulls/{int(number)}/comments", "review_comments", ""
        # Review-specific pages supplement the PR and repository-wide lists.
        # Only positive numeric identifiers construct request paths.
        for review, uri in db.execute("""SELECT DISTINCT v.ident,r.uri FROM version v
                JOIN observation o ON v.id=o.version JOIN receipt r ON o.n=r.n
                WHERE v.family='reviews'"""):
            number = _number(uri)
            if number and review.isdecimal():
                yield f"pulls/{number}/reviews/{int(review)}/comments", "review_comments", ""
        # Bootstrap previously indexed ledgers after upgrading the collector.
        for family, route, kind in (
                ("runs","actions/runs/{}/approvals","run_approvals"),
                ("releases","releases/{}/reactions","reactions"),
                ("deployments","deployments/{}/statuses","deployment_statuses")):
            start, end = route.split("{}")
            for (ident,) in db.execute("""SELECT ident FROM current WHERE family=?
                    AND NOT EXISTS (SELECT 1 FROM queue q WHERE q.route=? || ident || ?)""",
                    (family, start, end)):
                if ident.isdecimal():
                    yield route.format(int(ident)), kind, ""

    with db:
        db.execute("CREATE INDEX IF NOT EXISTS observation_version ON observation(version,n)")
        db.executemany("INSERT OR IGNORE INTO queue VALUES(?,?,?,0,0)", tasks())
        db.execute("CREATE INDEX IF NOT EXISTS origin_priority ON queue(family,last)")
        db.execute("CREATE INDEX IF NOT EXISTS open_cursor ON cursor(task) WHERE next!=''")


def next_child(db, now, turn):
    # A long backfill of check suites must not crowd out job / review details.
    # Prioritize the next page of an interrupted listing, then rotate categories.
    part = db.execute("""SELECT q.route,q.family,q.subkey FROM cursor c
        JOIN queue q ON q.route=substr(c.task,6)
        WHERE c.task LIKE 'work:%' AND c.next!='' AND q.due<=?
        AND (q.route LIKE 'actions/runs/%' OR q.route LIKE 'pulls/%'
             OR q.route LIKE 'issues/%') ORDER BY q.last LIMIT 1""", (now,)).fetchone()
    if part and turn % 3 != 1:
        return part
    lanes = ("attempts", "jobs", "reviews", None, "files", "jobs",
             "pull_commits", None, "pull_details", "attempts", "timeline", None,
             "annotations", "checks", "suites", "statuses", "reactions",
             "review_comments", "run_approvals", "jobs", "attempts", None, "deployment_statuses")
    lane = lanes[turn % len(lanes)]
    if lane:
        return db.execute("""SELECT route,family,subkey FROM queue
            WHERE family=? AND due<=? ORDER BY last,rowid LIMIT 1""", (lane,now)).fetchone()
    return None


def _number(uri):
    match = re.search(r"/(?:pulls|issues)/([0-9]+)(?:/|$)", urlsplit(uri).path)
    return int(match[1]) if match else None


def links(family, ident, row, uri):
    """Only explicit links. Never infer test success or approval from a mention."""
    if family == "jobs":
        job = int(row["id"])
        match = re.search(r"/runs/(\d+)/attempts/(\d+)/jobs$", urlsplit(uri).path)
        run = row.get("run_id") or (int(match[1]) if match else None)
        attempt = row.get("run_attempt") or (int(match[2]) if match else None)
        for pos, step in enumerate(row.get("steps") or [], 1):
            number = step.get("number", pos)
            yield dict(id=f"step:{job}:{number}", kind="step", job_id=job, run_id=run,
                       attempt=attempt, number=number, name=step.get("name"),
                       status=step.get("status"), conclusion=step.get("conclusion"),
                       started=step.get("started_at"), finished=step.get("completed_at"),
                       title=f"run {run} job {job} step {number}")
        return
    if family in ("pull_commits", "reviews", "files", "comments", "review_comments"):
        number = _number(uri) or _number(row.get("issue_url") or row.get("pull_request_url") or "")
        if number:
            sha = row.get("commit_id") or (row.get("sha") if family=="pull_commits" else None)
            yield dict(id=f"{family}:{number}:{ident}", kind=family, root=number,
                       title=f"item {number} {family} {ident}", commit=sha,
                       blob=row.get("sha") if family=="files" else None,
                       path=row.get("filename") or row.get("path"), line=row.get("line"),
                       review=row.get("pull_request_review_id"), state=row.get("state"))
    elif family == "pull_details":
        number = row.get("number") or _number(uri)
        if number:
            for role, sha in (("head", (row.get("head") or {}).get("sha")),
                              ("base", (row.get("base") or {}).get("sha")),
                              ("merge_field", row.get("merge_commit_sha"))):
                if sha:
                    yield dict(id=f"pull:{number}:{role}", kind="pull_pointers", root=number, role=role,
                               title=f"item {number} {role}", commit=sha, merged=row.get("merged"))
    elif family in ("runs","artifacts"):
        ref = row if family == "runs" else row.get("workflow_run") or {}
        yield dict(id=f"{family}:{ident}", kind=family, run_id=ref.get("id"),
                   title=f"run {ref.get('id')} {family} {ident}",
                   commit=ref.get("head_sha"), attempt=ref.get("run_attempt"),
                   pulls=[p["number"] for p in ref.get("pull_requests") or [] if "number" in p])


def materialize(store):
    """One idempotent derived receipt per relevant source page, in observation order."""
    db = store.db
    mark = db.execute("""SELECT coalesce(max(cast(substr(task,14) AS INTEGER)),0)
        FROM cursor WHERE task GLOB 'origin-links:*'""").fetchone()[0]
    pending = db.execute("""SELECT DISTINCT r.n,r.uri,r.seen FROM receipt r
        JOIN observation o ON o.n=r.n JOIN version v ON v.id=o.version
        WHERE r.n>? AND v.family IN ('jobs','pull_commits','reviews','files','comments',
                           'review_comments','runs','artifacts','pull_details')
        ORDER BY r.n""", (mark,)).fetchall()
    for seq, uri, seen in pending:
        source = db.execute("""SELECT v.family,v.ident,v.doc FROM observation o
                    JOIN version v ON v.id=o.version WHERE o.n=? ORDER BY o.pos""",(seq,))
        rows = [item for f,i,d in source for item in links(f,i,json.loads(d),uri)]
        marker = "origin-links:" + str(seq)
        store.record(uri=marker,task=marker,route=marker,family="origin_links",
                     data=ledger.encode(rows).encode(),seen=seen)
    return dict(summary(store), indexed_pages=len(pending))


def summary(store):
    db = store.db
    counts = dict(db.execute("""SELECT json_extract(v.doc,'$.kind'),count(*)
        FROM current c JOIN version v ON c.version=v.id WHERE c.family='origin_links'
        GROUP BY 1"""))
    counts["expected_attempts"] = db.execute("""SELECT coalesce(sum(n),0) FROM (
        SELECT max(coalesce(json_extract(doc,'$.run_attempt'),1)) AS n
        FROM version WHERE family='runs' GROUP BY ident)""").fetchone()[0]
    for family in ("attempts","jobs"):
        counts[family] = db.execute("SELECT count(*) FROM current WHERE family=?", (family,)).fetchone()[0]
    counts["missing_attempt_records"] = max(0, counts["expected_attempts"] - counts["attempts"])
    counts["jobs_without_step_list"] = db.execute("""SELECT count(*) FROM current c
        JOIN version v ON v.id=c.version WHERE c.family='jobs'
        AND coalesce(json_type(doc,'$.steps'),'missing')!='array'""").fetchone()[0]
    counts["unread_details"] = db.execute("""SELECT count(*) FROM queue
        WHERE family IN ('jobs','attempts','reviews','files','pull_commits') AND last=0""").fetchone()[0]
    return counts


def related(store, number, limit=10):
    """Bounded private lookup. A shared hash is evidence of a link, not causation."""
    from benchmark_index import categories
    ledger.require(type(number) is int and number > 0 and 1 <= limit <= 100)
    db = store.db
    # Retain version-specific references for superseded PR heads as well.
    db.execute("""CREATE INDEX IF NOT EXISTS origin_root ON version(json_extract(doc,'$.root'))
                  WHERE family='origin_links'""")
    db.execute("""CREATE INDEX IF NOT EXISTS origin_commit ON version(json_extract(doc,'$.commit'))
                  WHERE family='origin_links'""")
    db.execute("""CREATE INDEX IF NOT EXISTS origin_run ON version(json_extract(doc,'$.run_id'))
                  WHERE family='origin_links'""")
    db.commit()
    sql = """
    WITH roots AS (
        SELECT id,doc FROM version WHERE family='origin_links' AND json_extract(doc,'$.root')=?
    ), pointers AS (
        SELECT DISTINCT json_extract(doc,'$.commit') AS oid FROM roots
        WHERE json_extract(doc,'$.kind')!='pull_pointers' OR json_extract(doc,'$.role')!='base'
    ), matches AS (
        SELECT id,doc FROM version WHERE family='origin_links'
        AND json_extract(doc,'$.kind') IN ('runs','artifacts')
        AND (json_extract(doc,'$.commit') IN (SELECT oid FROM pointers WHERE oid IS NOT NULL)
             OR EXISTS (SELECT 1 FROM json_each(doc,'$.pulls') WHERE value=?))
    ), allrows AS (
        SELECT * FROM roots UNION SELECT * FROM matches
        UNION SELECT id,doc FROM version WHERE family='origin_links'
        AND json_extract(doc,'$.kind')='step' AND json_extract(doc,'$.run_id') IN
            (SELECT json_extract(doc,'$.run_id') FROM matches)
    )
    SELECT id,doc FROM allrows ORDER BY id DESC
    """
    result = {}
    for version, doc in db.execute(sql, (number, number)):
        row = json.loads(doc)
        kind = row["kind"]
        group = result.setdefault(kind, dict(versions=0, items=[]))
        group["versions"] += 1
        if len(group["items"]) >= limit:
            continue
        row["version_id"] = version
        if row.get("path"):
            row["path_hints"] = list(categories(row["path"].encode().lower()))
        group["items"].append(row)
    return dict(number=number, groups=result)
