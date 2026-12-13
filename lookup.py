"""Tiny, offline, fixed-shape answers from a public history checkout."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

import timeline


def read_checked(root, name):
    lines=(root/"SHA256SUMS").read_text(encoding="ascii").splitlines()
    matching=[line[:64] for line in lines if line[64:]=="  "+name]
    data=(root/name).read_bytes()
    if matching!=[hashlib.sha256(data).hexdigest()]:
        raise ValueError("unverified file")
    return data.decode("ascii").splitlines(keepends=True)


def lookup(root, *, number=None, commit=None, due=None):
    if number is not None:
        lines=read_checked(root,"timeline.tsv")
        if lines[0]!=timeline.HEADER:
            raise ValueError("unexpected header")
        return [vars(timeline.Row.parse(line)) for line in lines[1:] if line.startswith(str(number)+"\t")]
    if commit is not None:
        if not re.fullmatch(r"[a-f0-9]{7,40}",commit):
            raise ValueError("expect a 7-40 character SHA")
        rows=[row for row in csv.DictReader(read_checked(root,"commits.tsv"),delimiter="\t")
              if row["commit_sha"].startswith(commit)]
        if len(rows)>1:
            raise ValueError("ambiguous prefix")
        return rows
    if not due or not 1<=due<=25:
        raise ValueError("use a limit of 1 to 25")
    return list(csv.DictReader(read_checked(root,"expiry.tsv"),delimiter="\t"))[:due]


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument("--number",type=int)
    g.add_argument("--commit")
    g.add_argument("--due",type=int)
    try:
        print(json.dumps(lookup(**vars(p.parse_args())),separators=(",",":")))
    except (ValueError,OSError,KeyError):
        sys.exit("Cannot resolve selection. Check the snapshot or refine the identifier.")
