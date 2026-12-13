"""Materialize searchable private versions from read-only GraphQL pages, including tails."""
import json
from pathlib import Path
import tempfile
import time

import discussions
from ledger import encode, require, sha


def flatten(node, kind, parent="", number=0):
    """IDs remain private. Capture the relationship even on separately fetched pages."""
    identity=node["id"]
    require(discussions.opaque(identity))
    if kind in ("pr","issue"):
        number=discussions.integer(node["number"])
    row={k:node[k] for k in ("id","number","createdAt","editedAt","deletedAt",
                              "lastEditedAt","isResolved","state","body","fullDatabaseId")
         if k in node}
    row.update(parent_node=parent,kind=kind,root_number=number)
    if kind=="edit":
        row["body"]=None if node.get("deletedAt") else node.get("diff")
    yield row
    for category in discussions.NEST.get(kind,()):
        nested=node.get(discussions.FIELDS[category]) or {}
        for child in nested.get("nodes",[]) or []:
            if child is not None:
                yield from flatten(child,category,identity,number)


def due(store):
    row=store.db.execute("SELECT seen FROM cursor WHERE task='conversation-sweep'").fetchone()
    if not row:
        return True
    from datetime import datetime
    return time.time()-datetime.fromisoformat(row[0]).timestamp()>=86400


def index_saved(store):
    # The exact page is durable before cursor projection. Re-index missing pages
    # after interruption in their original order, without another network read.
    db=store.db
    pages=db.execute("""SELECT n,raw,uri,seen FROM receipt
        WHERE uri LIKE 'conversations:%' AND raw!='' AND NOT EXISTS
        (SELECT 1 FROM cursor WHERE task='discussion-text:' || receipt.n) ORDER BY n""").fetchall()
    for seq,digest,uri,seen in pages:
        kind=uri.split(":")[1]
        data=json.loads(store.read(digest))["data"]
        node=data.get("node") or data["repository"]
        parent=node.get("id","")
        number=0
        if parent:
            found=db.execute("""SELECT v.doc FROM version v JOIN current c ON c.version=v.id
                                WHERE c.family='conversation_text' AND c.ident=?""",(parent,)).fetchone()
            if found:
                number=json.loads(found[0])["root_number"]
        values=[]
        part=node.get(discussions.FIELDS[kind]) or {}
        for child in part.get("nodes",[]) or []:
            if child is not None:
                values.extend(flatten(child,kind,parent,number))
        key="discussion-text:"+str(seq)
        store.record(uri=key,route=key,task=key,family="conversation_text",
                     data=encode(values).encode(),seen=seen)
    return len(pages)


def sweep(store,token):
    require(due(store))
    with tempfile.TemporaryDirectory(dir=store.home) as tmp:
        report=discussions.collect(token,Path(tmp)/"counts.tsv",store)
    report["indexed_pages"]=index_saved(store)
    if report["stopped"] or report["denied"] or report["gaps"]:
        status=206
    else:
        status=200
    key="conversation-sweep"
    store.record(uri=key,route=key,task=key,family="conversation_sweeps",status=status,
                 data=encode(dict(report,id="latest")).encode())
    return report
