"""Build the public branch exclusively from fresh, fixed-source, typed projections."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import re
import sys
import tempfile
import time

import census
import dashboard
import timeline
import topology
import runindex
import vaultgit

FILES = {"runs.tsv","refs.tsv","expiry.tsv","timeline.tsv","commits.tsv","census.json",
         "metrics.json","index.html","README.md"}


def manifest(out):
    if set(x.name for x in out.iterdir()) != FILES:
        raise ValueError("unexpected file set")
    lines = []
    size = 0
    for name in sorted(FILES):
        item=out/name
        if not item.is_file() or item.is_symlink() or item.stat().st_size>40*1024**2:
            raise ValueError("invalid output")
        data=item.read_bytes()
        size+=len(data)
        lines.append(hashlib.sha256(data).hexdigest()+"  "+name+"\n")
    (out/"SHA256SUMS").write_bytes("".join(lines).encode())
    return size + (out/"SHA256SUMS").stat().st_size


def html(data, counts, graph, deadlines=(), runstats=None):
    body=dashboard._public(data)
    ordered=sorted(counts["months"].items())
    if not all(re.fullmatch(r"[0-9]{4}-[0-9]{2}", month) for month,_ in ordered):
        raise ValueError("month")
    plots=dashboard._chart("Projekt po měsících", [
        (label, [(m,dashboard._count(row.get(key))) for m,row in ordered])
        for key,label in (("pulls","Otevření PR"),("merged","Sloučení PR"),("issues","Nové Issues"))
    ], "Čas se řídí UTC. Sloučení patří do měsíce, ve kterém se skutečně uskutečnilo.")
    graph_panel=dashboard._fields("Všechny dostupné Git reference",graph,[
        ("commit_count","Unikátní commity"),("root_count","Kořeny historie"),
        ("merge_count","Commity s více rodiči"),("objects","Git objekty"),
        ("bundle_bytes","Velikost zkušební zálohy")])
    stats=dashboard._fields("Časová osa",counts["totals"],[
        ("issues","Issues"),("pulls","PR"),("merged","Sloučené PR"),("drafts","Koncepty"),("missing_merge_sha","Sloučení s neznámým SHA"),
        ("number_holes","Neobsazená čísla")])
    upcoming=dashboard._table("Nejbližší expirace v UTC",["Datum a čas","ID artefaktu","Bajty","ID běhu"],
        [(census.utc(census.timestamp(date)),census.number(ident),census.number(size),census.number(run))
         for date,ident,size,run in sorted(deadlines)[:30]])
    progress=dashboard._fields("Archivace stavů Actions",runstats or {},[
        ("row_count","Zachycená ID běhů"),("observed","Pozorováno nyní"),("changed","Změněné běhy"),
        ("unknown_min","Nejméně chybějících ID"),("failures","Chyby čtení")])
    return dashboard._page(body + plots + progress + upcoming + '<div class="grid">' + graph_panel+stats+'</div>', True)


def collect_runs(client, previous, output):
    # One identity read inside collect(), one final public-source attestation
    # after Git restore. Keep the existing hard ceiling and stop conditions.
    pages = min(48, client.limit - client.requests - 2)
    census.check(pages >= 2 and not client.stop, 3)
    return runindex.collect(client, previous, output, pages=pages)


def build(out):
    client=census.Client(os.environ.get("GITHUB_TOKEN"))
    index=census.PublicIndex()
    data=census.census(client,index=index)
    print(json.dumps(data,sort_keys=True),flush=True)
    if not index.ready(data) or client.stop:
        raise ValueError("cannot attest inventory")
    print(index.expiry_tsv(limit=8),flush=True)
    index.write(out)
    (out/"census.json").write_text(json.dumps(data,sort_keys=True)+"\n", encoding="ascii")
    client.limit=min(client.limit+115,275) if client.token else client.limit
    client.deadline=time.monotonic()+240
    counts=timeline.export(client,out/"timeline.tsv")
    if timeline.aggregate(out/"timeline.tsv")!=counts:
        raise ValueError("timeline round trip")
    print(json.dumps(counts["totals"]),flush=True)
    client.deadline=time.monotonic()+320
    previous=out.parent/"previous.tsv"
    if not previous.exists():
        previous=None
    runstats=collect_runs(client,previous,out/"runs.tsv")
    print(json.dumps(runstats),flush=True)
    with tempfile.TemporaryDirectory() as work:
        root=Path(work)
        info=vaultgit.capture(root)
        bare=root/"restore.git"
        if info!=vaultgit.restore(root,bare):
            raise ValueError("Git restore mismatch")
        graph=topology.export(bare,out/"commits.tsv")
        if graph["commit_count"]!=info["commits"]:
            raise ValueError("commit count mismatch")
        graph.update({k:info[k] for k in ("objects","refs","bundle_bytes")})
    client.deadline=time.monotonic()+30
    timeline.verify_source(client)
    metrics=dict(graph=graph, timeline=counts, runs=runstats,
                 merge_requests=getattr(client,"merge_requests",0),merge_matches=getattr(client,"merge_matches",0),
                 lifecycle_differences=getattr(client,"lifecycle_differences",0), requests=client.requests, response_bytes=client.response_bytes,
                 finished_at=census.utc(datetime.now(timezone.utc)))
    (out/"metrics.json").write_text(json.dumps(metrics,sort_keys=True)+"\n",encoding="ascii")
    (out/"index.html").write_text(html(data,counts,graph,index.deadlines,runstats),encoding="utf-8")
    (out/"README.md").write_text(
        "# Squash Engine · Veřejná historie\n\n"
        f"Pozorování začalo {data['at']}. Každý commit této větve je samostatný snímek.\n\n"
        f"- [Graf historie](commits.tsv) zahrnuje {graph['commit_count']} commitů včetně vedlejších větví.\n"
        f"- [Časová osa](timeline.tsv) zahrnuje {counts['totals']['pulls']} PR a {counts['totals']['issues']} Issues.\n"
        f"- [Běhy Actions](runs.tsv) zahrnují {runstats['row_count']} dosud zachycených identit. Historie se průběžně doplňuje.\n"
        f"- [Reference](refs.tsv) obsahují {data['refs']} pozorování. Názvy běžných větví nahrazuje SHA-256.\n"
        f"- [Expirace v UTC](expiry.tsv) obsahují {len(index.deadlines)} ověřených aktivních položek. "
        + ("Během čtení se seznam měnil nebo byl průchod přerušen. Pokrytí je částečné.\n"
           if not data['artifacts_complete'] else "Počty v průchodu souhlasily.\n")
        + "\nStáhni [dashboard](index.html) a otevři ho lokálně. [Inventura](census.json) a [statistiky](metrics.json) "
        "vznikají v různých okamžicích. Indexy nenahrazují zálohu originálů. Integritu ověří příkaz "
        + chr(96)+"sha256sum -c SHA256SUMS"+chr(96)+".\n",encoding="utf-8")
    size=manifest(out)
    print(json.dumps(dict(metrics,public_bytes=size),sort_keys=True))


if __name__=="__main__":
    try:
        if len(sys.argv)!=2 or Path(sys.argv[1]).exists():
            raise ValueError()
        build(Path(sys.argv[1]))
    except Exception as error:
        import traceback
        # Numeric locations only, never raw values, signed URLs or exception text.
        print(json.dumps(dict(failure=[x.lineno for x in traceback.extract_tb(error.__traceback__)])))
        sys.exit(1)
