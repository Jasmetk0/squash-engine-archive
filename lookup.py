"""Tiny, offline, fixed-shape answers from a public history checkout."""
import argparse
from collections import Counter
from datetime import date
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


def lookup(root, *, number=None, commit=None, due=None, day=None, discussion=None, run=None):
    if day is not None:
        if date.fromisoformat(day).isoformat()!=day:
            raise ValueError("use YYYY-MM-DD")
        rows=csv.DictReader(read_checked(root,"daily.tsv"),delimiter="\t")
        return [{k:int(v) for k,v in row.items() if k!="date"} for row in rows if row["date"]==day]
    if discussion is not None:
        rows=csv.DictReader(read_checked(root,"conversations.tsv"),delimiter="\t")
        result=Counter()
        for row in rows:
            if row["number"]==str(discussion):
                key=row["kind"]+"_"+row["state"]
                if not re.fullmatch("[a-z]{2,12}_[A-Z_]{1,20}",key):
                    raise ValueError()
                result[key]+=1
        return [dict(result)] if result else []
    if run is not None:
        rows=csv.DictReader(read_checked(root,"runs.tsv")[1:],delimiter="\t")
        return [row for row in rows if row["id"]==str(run)]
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
    g.add_argument("--day")
    g.add_argument("--discussion",type=int)
    g.add_argument("--run",type=int)
    g.add_argument("--commit")
    g.add_argument("--due",type=int)
    try:
        print(json.dumps(lookup(**vars(p.parse_args())),separators=(",",":")))
    except (ValueError,OSError,KeyError):
        sys.exit("Cannot resolve selection. Check the snapshot or refine the identifier.")
