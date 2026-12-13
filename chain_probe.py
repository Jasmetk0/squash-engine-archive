import json
from pathlib import Path
import tempfile
import audit_public
import public
import vaultgit as git

def chain():
    with tempfile.TemporaryDirectory() as work:
        repo=Path(work)
        git._git(repo, "init","--bare","--template=")
        tip="9df7b9448f8dbb9d2c419f453b154fb0c266b276"
        git._git(repo,"fetch","--no-tags","--quiet","--no-recurse-submodules",
                "https://github.com/Jasmetk0/squash-engine-archive.git",tip,protocol="https")
        commits=git._git(repo,"rev-list","--reverse","--first-parent",tip).decode().splitlines()
        previous=None
        for seq, oid in enumerate(commits):
            root=repo/str(seq)
            root.mkdir()
            for name in sorted(public.FILES|{"SHA256SUMS"}):
                (root/name).write_bytes(git._git(repo,"cat-file","blob",oid+":"+name))
            report=audit_public.audit(root,previous)
            print(json.dumps(dict(snapshot=seq+1,rows=report["runs"],size=report["public_bytes"],
                                  continuity=report["continuity"])),flush=True)
            previous=root/"runs.tsv"

if __name__=="__main__":
    try:
        chain()
    except Exception as exc:
        raise SystemExit("Check failed: "+type(exc).__name__) from None
