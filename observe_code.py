"""Read-only, temporary analysis. No checkout, bundle, cache, artifact or user content output."""
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import warnings

import vaultgit as g
import history_targets as targets
import experiments4
import git_index

def emit(**metrics):
    g._check(all(type(v) is int and v>=0 and re.fullmatch("[a-z_0-9]+",k) for k,v in metrics.items()))
    print(json.dumps(metrics),flush=True)

def survey(repo):
    raw=g._git(repo, "log","--all","--root","--raw","--no-abbrev","--no-renames",
               "--diff-merges=first-parent","--no-ext-diff","--no-textconv","-z","--format=")
    counts=dict(gitlinks=0,submodule_files=0,workflows=0,dependencies=0,documentation=0)
    paths={key:set() for key in counts}
    fields=iter(raw.split(b"\0"))
    for field in fields:
        if not field.strip():
            continue
        path=next(fields).lower()
        for key,matched in (("gitlinks",b"160000" in field.split()[:2] or field.startswith(b":160000")),
            ("submodule_files",path.endswith(b".gitmodules")),
            ("workflows",path.startswith(b".github/workflows/")),
            ("dependencies",re.search(rb"(^|/)(package(-lock)?\.json|requirements[^/]*\.txt|pyproject\.toml|cargo\.(lock|toml)|uv\.lock|poetry\.lock|yarn\.lock|pnpm-lock\.yaml|pipfile(\.lock)?|go\.(sum|mod)|cmakelists\.txt)$",path)),
            ("documentation",path.startswith(b"docs/") or path.endswith(b".md"))):
            if matched:
                counts[key]+=1
                paths[key].add(path)
    emit(**counts,**{k+"_paths":len(v) for k,v in paths.items()})
    rows=g._git(repo,"cat-file","--batch-all-objects","--batch-check=%(objectname) %(objecttype) %(objectsize)")
    small=[line.split()[0] for line in rows.splitlines() if line.split()[1]==b"blob" and int(line.split()[2])<=1024]
    lfs=0
    for start in range(0,len(small),1000):
        chunk=small[start:start+1000]
        body=g._git(repo,"cat-file","--batch",data=b"\n".join(chunk)+b"\n")
        pos=0
        for oid in chunk:
            end=body.index(b"\n",pos)
            key,kind,size=body[pos:end].split()
            g._check(key==oid and kind==b"blob")
            content=body[end+1:end+1+int(size)]
            if content.startswith(b"version https://git-lfs.github.com/spec/v1") and re.search(rb"(?m)^oid sha256:[a-f0-9]{64}$",content):
                lfs+=1
            pos=end+2+int(size)
    emit(small_blobs=len(small),lfs_pointers=lfs)

def main():
    os.umask(0o077)
    warnings.simplefilter("ignore")
    start=time.monotonic()
    with tempfile.TemporaryDirectory() as work:
        home=Path(work)
        baseline=targets.baseline(home)
        g._check(targets.baseline(home)==baseline)
        repo=home/"query.git"
        repo.mkdir(mode=0o700)
        g._git(repo,"init","--bare","--template=")
        g._fetch(repo)
        refs=g._refs(repo,g.LIVE)
        all_ids=targets.OLDER+targets.LATER+baseline
        got,gaps,requests=g._recover(repo,all_ids,32)
        g._install(repo,{g.PIN+oid:oid for oid in got})
        g._git(repo,"fsck","--strict","--full","--no-dangling")
        emit(refs=len(refs),tags=sum(k.startswith(g.LIVE+"tags/") for k in refs),
             pull_refs=sum(k.startswith(g.LIVE+"pull/") for k in refs),
             recovered=len(got),missing=len(gaps),targets=len(all_ids),requests=requests,
             git_ms=int((time.monotonic()-start)*1000),
             git_bytes=sum(p.stat().st_size for p in repo.rglob("*") if p.is_file()))
        start=time.monotonic()
        emit(**experiments4.measure(repo),bench_ms=int((time.monotonic()-start)*1000))
        import csv
        import benchmark_index
        import project_memory
        output=home/"measured.tsv"
        stats=benchmark_index.export(repo, output)
        count=0
        with output.open(encoding="ascii") as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                project_memory.validate("benchmarks",row)
                count+=1
        g._check(count == stats["measurements"])
        emit(verified_measurements=count)
if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        import traceback
        print(json.dumps(dict(lines=[f.lineno for f in traceback.extract_tb(exc.__traceback__)])))
        sys.exit("Aggregate check stopped: "+type(exc).__name__)
