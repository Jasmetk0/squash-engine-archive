"""Independent, public, typed observations. The private collector is never called."""
import csv
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import projection_paths as paths
import re
import sys
import tempfile
import time

import activity
import benchmark_index
import census
import daily
import discussions
from ledger import require
import timeline
import vaultgit

FILES={"events":{"events.tsv"},"statistics":{"daily.tsv","benchmarks.tsv","timeline.tsv","reports.tsv"},
       "conversations":{"conversations.tsv"}}


def conversation_check(path, stats):
    totals=Counter()
    states=Counter()
    nodes={}
    links={"review":{"pr"},"comment":{"pr","issue"},"thread":{"pr"},"inline":{"thread"},
           "edit":{"pr","issue","review","inline","comment"}}
    with path.open(encoding="ascii",newline="") as stream:
        require(stream.readline()==discussions.HEADER)
        for i,line in enumerate(stream,1):
            n,kind,row,parent,ident,state,stamp,edit_count=line.rstrip("\n").split("\t")
            require(n.isdecimal() and int(n)>0 and kind in discussions.KINDS and row==str(i))
            require(ident.isdecimal() and parent.isdecimal() and (edit_count=="-1" or edit_count.isdecimal()))
            if kind in links:
                require(int(parent) in nodes and nodes[int(parent)][0]==n
                        and nodes[int(parent)][1] in links[kind])
            else:
                require(parent=="0")
            if kind=="thread":
                require(stamp=="-" and state in ("RESOLVED","UNRESOLVED"))
            else:
                census.timestamp(stamp)
                require(state in discussions.STATES.get(kind,{"RECORDED","REDACTED"}))
            nodes[i]=(n,kind)
            totals[discussions.KINDS[kind]]+=1
            states[kind+"_"+state.lower()]+=1
    require(all(totals[key]==stats[key] for key in discussions.KINDS.values()))
    return dict(states)


def manifest(root,mode):
    names=FILES[mode]|{"metrics.json","README.md"}
    require({x.name for x in root.iterdir()}==names)
    lines=[]
    size=0
    for name in sorted(names):
        item=root/name
        require(item.is_file() and not item.is_symlink() and item.stat().st_size<40*1024**2)
        with item.open("rb") as f:
            lines.append(hashlib.file_digest(f,"sha256").hexdigest()+"  "+name+"\n")
        size+=item.stat().st_size
    data="".join(lines).encode()
    (root/"SHA256SUMS").write_bytes(data)
    return size+len(data)


def statistics(token, root, start):
    client=census.Client(token)
    client.deadline=time.monotonic()+360
    info,_=client.get(census.BASE)
    first=census.utc(census.timestamp(info["created_at"]))[:10]
    totals=timeline.export(client,root/"timeline.tsv")["totals"]
    print(json.dumps(totals),flush=True)
    with tempfile.TemporaryDirectory() as work:
        home=Path(work)
        snap=vaultgit.capture(home)
        bare=home/"trial.git"
        require(vaultgit.restore(home,bare)==snap)
        head=vaultgit._git(bare,"rev-parse","refs/heads/buuk").decode().strip()
        require(re.fullmatch("[0-9a-f]{40}",head))
        print(json.dumps({k:v for k,v in snap.items() if type(v) is int}),flush=True)
        counts=daily.export(bare,root/"timeline.tsv",root/"daily.tsv",first,start[:10])
        require(counts["commits"]+counts["outside_range_commits"]==snap["commits"])
        require(counts["prs_created"]==totals["pulls"] and counts["issues_created"]==totals["issues"])
        require(counts["prs_merged"]==totals["merged"])
        print(json.dumps(counts),flush=True)
        perf=benchmark_index.export(bare,root/"benchmarks.tsv",root/"reports.tsv")
        require(perf["history_commits"]==snap["commits"])
    client.deadline=time.monotonic()+60
    timeline.verify_source(client)
    metrics=dict(buuk=head,first=first,daily=counts,benchmark=perf,requests=client.requests,
                 response_bytes=client.response_bytes,timeline=totals,objects=snap["objects"])
    text=(f"# Vývoj projektu od {first} do {start[:10]} v UTC\n\n"
          f"[Denní tabulka](daily.tsv) pokrývá {counts['days']} dní včetně dní bez aktivity. "
          f"Zachycuje {counts['commits']} commitů napříč větvemi a {counts['buuk_commits']} v historii buuk. "
          "Poslední den nemusí být uzavřený. Commity řadíme podle data committera. "
          "Objem změn počítáme u commitů s nejvýše jedním rodičem. Přesun je smazání a přidání, "
          "binární soubory mají jen počty změn. Sloupce code vycházejí z přípony včetně testů. "
          "Počet změněných řádků neměří velikost aplikace ani produktivitu.\n\n"
          f"[Časová osa](timeline.tsv) zahrnuje {totals['pulls']} PR a {totals['issues']} Issues. "
          "Uzavřená PR zahrnují i sloučená. Dřívější znovuotevření mohou chybět.\n\n"
          f"[Katalog](reports.tsv) rozlišuje {perf['candidate_blobs']} unikátních verzí možných reportů. "
          f"[Měření](benchmarks.tsv) obsahují {perf['measurements']} přesně rozpoznaných hodnot. "
          "SHA odkazuje na commit s reportem. Měřená revize může být jiná. "
          "Nulový týden nebo počet hráčů znamená neznámou hodnotu. Neznámé formáty se nedopočítávají.\n")
    return metrics,text


def build(mode, root):
    root.mkdir()
    start=census.utc(census.dt.datetime.now(census.UTC))
    token=os.environ.pop("GITHUB_TOKEN")
    if mode=="statistics":
        metrics,description=statistics(token,root,start)
    elif mode=="events":
        client=census.Client(token)
        client.limit=580
        client.deadline=time.monotonic()+1200
        result=activity.collect(client,root/"events.tsv")
        require(any(item["rows"] for item in result.values()))
        metrics=dict(sources=result,requests=client.requests,response_bytes=client.response_bytes,
                     remaining=getattr(client,"remaining",-1))
        description=("# Veřejné události a pohyby větví\n\n"
             f"[Pozorované události](events.tsv) ze tří rozhraní. "
             f"Aktivita repozitáře {result['activity']['rows']}, historie Issues a PR {result['issues']['rows']}, "
             f"omezený proud veřejných událostí {result['feed']['rows']}.\n\n"
             "Zdroje se mohou překrývat. Číslo 0 značí nedostupné číslo položky. "
             "Typ other zahrnuje nerozpoznané typy. Příznak more v metrikách značí nedočtené pokračování. "
             "Jména větví jsou nahrazena SHA-256. Časy jsou v UTC. Historie GitHubu je omezená.\n")
    elif mode=="conversations":
        path=root/"conversations.tsv"
        stats=discussions.collect(token,path)
        print(json.dumps(stats),flush=True)
        require(stats["pulls"]>0 and stats["issues"]>0 and not stats["denied"])
        states=conversation_check(path,stats)
        metrics=dict(observed=stats,states=states)
        description=("# PR a Issues · struktura diskusí\n\n"
             f"[Index](conversations.tsv) obsahuje {stats['pulls']} PR a {stats['issues']} Issues. "
             f"Zahrnuje {stats['comments']} diskusních komentářů, {stats['reviews']} recenzí, "
             f"{stats['threads']} vláken, {stats['inline']} řádkových komentářů a {stats['edits']} událostí úprav. "
             f"Počet hlášených mezer je {stats['gaps']}. Omezení u nadřazené položky ovlivňuje i známé počty podřízených položek.\n\n"
             "Sloupec parent odkazuje na číslo row v témže souboru. ID 0 označuje chybějící veřejný číselný identifikátor. "
             "Čas je UTC, pomlčka značí neznámou hodnotu. Počet editací −1 znamená nedostupnou historii. "
             "Viditelné události neprokazují úplnou historii původního znění. Veřejný index neobsahuje autory ani text.\n")
    else:
        raise ValueError()
    metrics.update(start=start,finish=census.utc(census.dt.datetime.now(census.UTC)))
    (root/"metrics.json").write_text(json.dumps(metrics,sort_keys=True)+"\n",encoding="ascii")
    (root/"README.md").write_text(description+"\n[Stav sběru](metrics.json) · [SHA-256](SHA256SUMS)\n",encoding="utf-8")
    print(json.dumps(dict(metrics,public_bytes=manifest(root,mode))),flush=True)


if __name__=="__main__":
    try:
        build(sys.argv[1], paths.new_projection(sys.argv[2]))
    except Exception as e:
        import traceback
        print(json.dumps(dict(gap=e.code if isinstance(e,census.Gap) else 0,
                              lines=[x.lineno for x in traceback.extract_tb(e.__traceback__)])))
        sys.exit(1)
