"""Squash archive private CLI. Never publish output from this module."""
import argparse
from contextlib import contextmanager, closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

import collector
import conversation_store
import time
import dashboard
import edits
import ledger
import rescue
import vaultgit
import history_targets
import origins3


def secure(directory):
    p=Path(directory).absolute()
    for part in (p,*p.parents):
        ledger.require(not rescue._linked(part) and not (part/".git").exists()
                       and not ((part/"objects").exists() and (part/"HEAD").exists()))
    p=p.resolve(strict=True)
    ledger.require(p.is_dir())
    if os.name=="nt":
        common=Path(__file__).with_name("Common.ps1")
        if not common.is_file():
            common=Path(__file__).parent/"windows"/"Common.ps1"
        command=r"""
$ErrorActionPreference='Stop'
. $env:SEA_COMMON
$p=$env:SEA_TARGET
Assert-ArchiveTree $p
$mount=[IO.Path]::GetPathRoot($p)
$drive=[IO.DriveInfo]::new($mount)
$shell=New-Object -ComObject Shell.Application
$state=$shell.NameSpace(17).ParseName($mount).ExtendedProperty('System.Volume.BitLockerProtection')
Assert-ArchiveVolume $drive.DriveType $drive.DriveFormat $state
"""
        exe=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
        subprocess.run([str(exe),"-NoProfile","-NonInteractive","-ExecutionPolicy","RemoteSigned",
                        "-Command",command],check=True,capture_output=True,timeout=300,
                       env={**os.environ,"SEA_TARGET":str(p),"SEA_COMMON":str(common.resolve())})
    else:
        ledger.require(p.stat().st_uid==os.getuid() and not p.stat().st_mode & 0o077)
    def failed(error):
        raise ValueError("unreadable private tree") from None
    for folder,dirs,files in os.walk(p,onerror=failed,followlinks=False):
        for name in dirs+files:
            item=Path(folder)/name
            info=item.lstat()
            ledger.require(not rescue._linked(item) and
                           (stat.S_ISDIR(info.st_mode) or
                            (stat.S_ISREG(info.st_mode) and info.st_nlink==1)))
            if os.name!="nt":
                ledger.require(info.st_uid==os.getuid() and not info.st_mode&0o077)
    return p


@contextmanager
def lock(root):
    if os.name=="nt":
        with vaultgit._windows_lock(root):
            yield
    else:
        import fcntl
        with (root/".vault.lock").open("a+b") as f:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            yield


def check_components(root):
    # A missing entire store must not be silently initialized as a fresh archive.
    latest=root/"latest.json"
    if not latest.is_file():
        return
    report=json.loads(latest.read_bytes())
    for name in ("git","metadata","rescue"):
        if name in report:
            ledger.require((root/name).is_dir())
    if report.get("metadata",{}).get("pages",0):
        ledger.require((root/"metadata"/"HEAD").is_file())
    if "git" in report:
        ledger.require((root/"git"/"TIP").is_file())
    if "rescue" in report:
        ledger.require((root/"rescue"/"HEAD").is_file())


def sync(root, token, requests, max_mib):
    check_components(root)
    ledger.require(1<=requests<=4000 and 0<=max_mib<=65536)
    ledger.require(shutil.disk_usage(root).free > 2048*1024**2)
    max_mib = rescue.capacity_mib(root, max_mib)
    result={"paused":False,"failures":[]}
    with closing(ledger.Ledger(root)) as store:
        api=collector.Client(store,requests,token)
        edit_budget=min(30,api.limit//15) if token else 0
        graph_budget=350 if token and requests>=500 and conversation_store.due(store) else 0
        api.limit-=edit_budget+graph_budget
        cap=api.limit
        try:
            api.identify()
            api.refresh()
            if token and max_mib:
                api.limit=max(api.used,cap*2//3)
                try:
                    result["rescue"]=rescue.run(root,api,max_mib*1024**2)
                except collector.Budget:
                    result["paused"]=True
                except RuntimeError:
                    result["failures"].append("binary")
                finally:
                    api.limit=cap
            api.work()
        except collector.Budget:
            result["paused"]=True
        except (ValueError,TypeError,KeyError):
            result["failures"].append("metadata")
        if edit_budget and api.authorized:
            try:
                result["edits"]=edits.collect(store,token,edit_budget)
            except (ValueError,TypeError,KeyError):
                result["failures"].append("edit_history")
        if (graph_budget and api.authorized and
                (not api.hold.exists() or int(api.hold.read_bytes())<=time.time())):
            try:
                result["conversations"]=conversation_store.sweep(store,token)
            except (ValueError,TypeError,KeyError):
                result["failures"].append("conversations")
        sweep=result.get("conversations",{})
        result["origins"]=origins3.materialize(store)
        targets=history_targets.candidates(store.db)
        result.update(store.report(),requests=api.used+result.get("edits",{}).get("requests",0)
                      +sweep.get("requests",0),response_bytes=api.received
                      +result.get("edits",{}).get("response_bytes",0)+sweep.get("bytes",0))
    # Anonymous Git capture never inherits the REST credential.
    try:
        result["git"]=vaultgit.capture(root,candidates=targets,include_baseline=True)
        if result["git"].get("baseline_ids",20652) != 20652:
            result["failures"].append("git_baseline")
    except vaultgit.VaultError:
        result["failures"].append("git")
    if "rescue" not in result and (root/"rescue"/"HEAD").exists():
        result["rescue"]=rescue._Store(root).summary()
    result["finished"]=ledger.utc()
    ledger.atomic(root/"latest.json",ledger.encode(result).encode())
    dashboard.render(result,root/"dashboard.html")
    return result


def verify(root, replace=False):
    check_components(root)
    data={}
    if (root/"metadata").is_dir():
        data.update(ledger.rebuild(root,replace))
    if (root/"git").is_dir():
        if not (root/"metadata").is_dir() and not (root/"rescue").is_dir():
            # Portable verification must prove coverage offline, not merely
            # integrity of the bundles that happened to be saved.
            cache=root/"baseline-20652.tsv"
            baseline=history_targets.baseline(root,offline=True) if os.path.lexists(cache) else []
            ids=history_targets.OLDER+history_targets.LATER+baseline
            data["git"]=vaultgit.verify(root,candidates=ids)
            data["baseline_ids"]=len(baseline)
            data["verified"]=True
            data["coverage_complete"]=(bool(baseline) and data["git"]["missing"]==0
                                       and data["git"].get("recovery_plan", {}).get("missing", 0)==0)
        else:
            data["git"]=vaultgit.verify(root)
    if (root/"rescue").is_dir():
        data["rescue"]=rescue.verify(root)
    ledger.require(bool(data))
    return data


def checksum(p):
    with p.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def inventory(root):
    entries={}
    # The standalone collector puts the pinned historical census at the
    # vault root, unlike the regular collector's metadata directory.
    baseline=root/"baseline-20652.tsv"
    if os.path.lexists(baseline):
        info=baseline.lstat()
        ledger.require(not rescue._linked(baseline) and
                       stat.S_ISREG(info.st_mode) and info.st_nlink==1)
        entries[baseline.name]=checksum(baseline)
    for name in ("metadata","git","rescue"):
        for p in (root/name).rglob("*"):
            ledger.require(not rescue._linked(p))
            if p.is_dir():
                continue
            ledger.require(stat.S_ISREG(p.lstat().st_mode) and p.lstat().st_nlink==1)
            rel=p.relative_to(root)
            if (p.name in (".vault.lock","retry-after","replay.tmp") or
                    p.name.startswith("index.sqlite") or any(t.startswith(".pending-") for t in rel.parts)):
                continue
            entries[rel.as_posix()]=checksum(p)
    return entries


def duplicate(root,destination,restore=False):
    """Cold copy to a new directory inside a pre-secured, encrypted parent."""
    destination=Path(destination).absolute()
    parent=secure(destination.parent)
    target=parent/destination.name
    ledger.require(not target.is_relative_to(root) and not root.is_relative_to(target) and not os.path.lexists(target))
    entries=inventory(root)
    ledger.require(bool(entries))
    if restore:
        ledger.require(json.loads((root/"CHECKSUMS.json").read_bytes())==entries)
    else:
        verify(root)
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        stage=Path(tmp)/"copy"
        stage.mkdir(mode=0o700)
        for rel in entries:
            dst=stage/rel
            dst.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            with (root/rel).open("rb") as src, dst.open("xb") as out:
                shutil.copyfileobj(src,out,1024*1024)
                out.flush()
                os.fsync(out.fileno())
        ledger.require(inventory(stage)==entries)
        result=verify(stage,True)
        if not restore:
            ledger.atomic(stage/"CHECKSUMS.json",ledger.encode(entries).encode())
        # Direct library callers need the same private modes as CLI users,
        # independent of their umask and intermediate mkdir parents.
        if os.name!="nt":
            for folder,dirs,files in os.walk(stage):
                for name in dirs:
                    (Path(folder)/name).chmod(0o700)
                for name in files:
                    (Path(folder)/name).chmod(0o600)
        if os.name=="nt":
            # Use explicit ACLs even after a same-volume directory rename.
            common=Path(__file__).with_name("Common.ps1")
            if not common.exists():
                common=Path(__file__).parent/"windows"/"Common.ps1"
            exe=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
            subprocess.run([str(exe),"-NoProfile","-NonInteractive","-ExecutionPolicy","RemoteSigned",
                "-Command","$ErrorActionPreference='Stop'; . $env:SEA_COMMON; "
                "[IO.Directory]::SetAccessControl($env:SEA_TARGET,(New-ArchiveAcl))"],
                env={**os.environ,"SEA_TARGET":str(stage),"SEA_COMMON":str(common.resolve())},
                check=True,capture_output=True)
        ledger.require(not os.path.lexists(target))
        stage.rename(target)
    return dict(result, files=len(entries),manifest_sha256=ledger.sha(ledger.encode(entries).encode()))


def git_only(root, *, history_archive=None):
    """Preserve anonymous Git in a dedicated vault; expanded plan is explicit."""
    ledger.require(not (root/"metadata").exists() and not (root/"rescue").exists())
    plan = receipt = None
    if history_archive is not None:
        import recovery_plan
        plan = recovery_plan.make_plan(history_archive)
        receipt = recovery_plan.sealed_receipt(plan)
    try:
        baseline = history_targets.baseline(root)
    except (vaultgit.VaultError, OSError):
        baseline = []
    ids = history_targets.OLDER + history_targets.LATER + baseline
    options = {}
    if plan is not None:
        ledger.require(not baseline or set(baseline) == plan.baseline)
        ids = list(plan.targets)
        options["recovery_plan"] = receipt
    stats = vaultgit.capture(root, candidates=ids, **options)
    checked = vaultgit.verify(root, candidates=ids)
    ledger.require(checked["snapshot"] == stats["snapshot"])
    if "recovery_plan" in checked:
        stats["recovery_plan"] = checked["recovery_plan"]
    failures = []
    if not baseline:
        failures.append("baseline")
    if stats["missing"] or checked["missing"] or stats.get("recovery_plan", {}).get("missing", 0):
        failures.append("unresolved")
    return dict(git=stats, verified=True, baseline_ids=len(baseline), failures=failures)


def main():
    os.umask(0o077)
    token=os.environ.pop("SEA_TOKEN",None)
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="action",required=True)
    for name in ("git-only","sync","verify","rebuild","search","backup","restore","restore-git","report","related"):
        p=commands.add_parser(name)
        p.add_argument("--root",type=Path,required=True)
        if name=="git-only":
            p.add_argument("--history-archive",type=Path,
                           help="trusted local archive checkout with the complete public history ref")
        if name=="sync":
            p.add_argument("--requests",type=int,default=750)
            p.add_argument("--max-mib",type=int,default=65536)
        if name=="related":
            p.add_argument("number",type=int)
            p.add_argument("--limit",type=int,default=5)
        if name=="search":
            p.add_argument("phrase")
            p.add_argument("--limit",type=int,default=5)
            p.add_argument("--history",action="store_true")
        if name in ("backup","restore","restore-git"):
            p.add_argument("--destination",type=Path,required=True)
    args=parser.parse_args()
    root=secure(args.root)
    with lock(root):
        if args.action=="git-only":
            result=git_only(root,history_archive=args.history_archive)
        elif args.action=="sync":
            result=sync(root,token,args.requests,args.max_mib)
        elif args.action in ("verify","rebuild"):
            result=verify(root,args.action=="rebuild")
        elif args.action in ("backup","restore"):
            result=duplicate(root,args.destination,args.action=="restore")
        elif args.action=="restore-git":
            secure(args.destination.absolute().parent)
            result=vaultgit.restore(root,args.destination)
        elif args.action=="report":
            result=json.loads((root/"latest.json").read_bytes())
        else:
            with closing(ledger.Ledger(root)) as store:
                if args.action=="related":
                    result=origins3.related(store,args.number,args.limit)
                else:
                    result=store.search(args.phrase,args.limit,args.history)
    print(json.dumps(result,sort_keys=True,separators=(",",":")))
    return int(isinstance(result,dict) and bool(result.get("failures")))


if __name__=="__main__":
    try:
        sys.exit(main())
    except Exception as error:
        # No credential-bearing exception bodies or untrusted payloads in logs.
        sys.exit("Archive stopped safely: "+type(error).__name__)
