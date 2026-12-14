#!/usr/bin/env python3
"""Offline audit of declared Git revisions in historical report blobs.

Read trusted local Git stores only. Default stdout is aggregate JSON. No raw
report contents, source paths, execution, network, or automatic publication.
The baseline uses the immutable Phase 2/4 public archive blob identities.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

import benchmark_index as batch
from vaultgit import _link

CATALOG = 'b2a7ed44ac1a38e10a29626b74cccf9b5f3a1cf9'
INDEXES = (
    ('0c53aa96f118832eab4e8264b14a09da7c25f4a0', ('commit_sha',)),
    ('c76f5a54ce478e27e0e2417b6682b6b057e0290e', ('sha',)),
    ('6af2e13cf4ea40120a19739db613bdd50b086e51', ('head_sha',)),
    ('a59b67be2469d3d4063aa011540b4c48132e1c4c', ('before','after')),
    ('1cb672269e9f889983b515ccc81d9a2dfcadbc6c', ('head_sha','merge_sha')),
    ('24a100e4713351f2cb31926facd56927d572bc94', ('head_sha',)),
)
FIELDS = {}
for category, names in (
    ('explicit_measured', 'tested_commit_sha measured_sha measured_revision tested_sha tested_commit'),
    ('git_metadata', 'commit commit_sha git_sha git_commit git_commit_sha revision head_sha engine_commit engine_sha git_head'),
    ('comparison_arm', 'baseline_sha candidate_sha base_sha baseline_commit candidate_commit'),
    ('source_or_fixture', 'source_sha source_head source_commit source_commit_sha'),
):
    FIELDS.update({name: category for name in names.split()})
REPORT_LIMIT = 2 * 1024**2
INDEX_LIMIT = 8 * 1024**2
TOTAL_LIMIT = 96 * 1024**2
MAX_REPORTS = 10000
MAX_OCCURRENCES = 100000


def require(ok, message):
    if not ok:
        raise ValueError(message)


def oid(value):
    return type(value) is str and re.fullmatch(r'[0-9a-f]{40}', value) is not None and value != '0'*40


def git_dir(repo):
    """Use a trusted local bare repository or ordinary checkout, never a linked worktree."""
    path = Path(repo).absolute()
    require('..' not in path.parts and path.is_dir() and
            not any(_link(p) for p in (path, *path.parents)), 'invalid repository path')
    dotgit = path / '.git'
    if os.path.lexists(dotgit):
        require(dotgit.is_dir() and not _link(dotgit), 'linked Git directory is not supported')
        path = dotgit
    require((path / 'HEAD').is_file() and (path / 'objects').is_dir() and
            not any(_link(p) for p in (path / 'HEAD', path / 'objects')),
            'invalid local Git directory')
    return path


def read_blob(repo, sha, limit):
    require(oid(sha),'invalid blob ID')
    repo = git_dir(repo)
    # Exact object type, identity and size before reading; the shared Git reader
    # disables inherited Git configuration and transports and caps every output.
    metadata = batch.git(repo, 'cat-file', '--batch-check=%(objectname) %(objecttype) %(objectsize)',
                         data=(sha + '\n').encode('ascii'), cap=128)
    parts = metadata.decode('ascii').split()
    if parts == [sha, 'missing']:
        return None
    require(len(parts) == 3 and parts[0] == sha and parts[1] == 'blob',
            'unexpected blob metadata')
    n = int(parts[2])
    if not 0 <= n <= limit:
        raise OverflowError('blob limit')
    raw = batch.git(repo, 'cat-file', 'blob', sha, cap=n)
    require(len(raw) == n, 'blob size mismatch')
    # Git's object-format implementation verifies the original object ID.
    # No -w, no filters, no application-level SHA-1 integrity primitive.
    actual = batch.git(repo, 'hash-object', '-t', 'blob', '--stdin', '--no-filters',
                       data=raw, cap=64)
    require(actual.strip() == sha.encode('ascii'), 'blob verification failed')
    return raw


def tsv(raw, columns):
    require(raw is not None,'missing public index')
    lines=raw.decode('ascii').splitlines()
    if lines and lines[0].startswith('#runs-v1\t'):
        lines=lines[1:]
    reader=csv.DictReader(lines,delimiter='\t')
    require(reader.fieldnames and len(set(reader.fieldnames))==len(reader.fieldnames) and
            set(columns)<=set(reader.fieldnames),'index header mismatch')
    for row in reader:
        require(None not in row and all(v is not None for v in row.values()),'malformed TSV row')
        yield row


def known_ids(archive, indexes=INDEXES):
    known=set()
    for blob, columns in indexes:
        for row in tsv(read_blob(archive,blob,INDEX_LIMIT),columns):
            for k in columns:
                x=row[k]
                require(x in ('','-','0'*40) or oid(x),'invalid public revision')
                if oid(x): known.add(x)
    return known


def unique_pairs(pairs):
    d=dict(pairs)
    require(len(d)==len(pairs),'duplicate JSON key')
    return d


def invalid_number(_):
    raise ValueError('nonfinite JSON value')


def inspect(raw, fmt):
    """Strict structured declarations only, with a reproducible locator digest.

    Field labels are evidence of declarations, not proof of actual measured code.
    Bad JSONL records are counted and isolated; markdown/prose is not guessed.
    """
    require(fmt in ('json','jsonl'),'unsupported report format')
    text=raw.decode('utf-8-sig')
    lines=[(1,text)] if fmt=='json' else enumerate(text.splitlines(),1)
    found=[]; stats=Counter()
    for line,body in lines:
        if fmt=='jsonl' and not body.strip():
            stats['blank_records']+=1
            continue
        try:
            obj=json.loads(body,parse_float=Decimal,object_pairs_hook=unique_pairs,
                           parse_constant=invalid_number)
        except (ValueError,RecursionError,ArithmeticError):
            stats['invalid_records']+=1
            continue
        stats['parsed_records']+=1
        stack=[((),obj)]
        while stack:
            path,v=stack.pop()
            if isinstance(v,dict):
                for key,val in reversed(list(v.items())):
                    p=path+(key,)
                    if key in FIELDS:
                        if oid(val):
                            loc=hashlib.sha256(json.dumps(p,ensure_ascii=True,separators=(',',':')).encode('ascii')).hexdigest()
                            found.append((val,key,FIELDS[key],line,loc))
                            require(len(found)<=MAX_OCCURRENCES,'occurrence limit')
                        elif isinstance(val,str) and re.fullmatch('[0-9a-f]{7,39}',val):
                            stats['abbreviated_declarations']+=1
                        else:
                            stats['invalid_or_nonscalar_declarations']+=1
                    if isinstance(val,(dict,list)):
                        stack.append((p,val))
            elif isinstance(v,list):
                stack.extend((path+(i,),v[i]) for i in range(len(v)-1,-1,-1))
    return found,stats


def commit_types(repo, shas):
    if not shas:
        return set()
    shas=sorted(set(shas))
    require(all(map(oid,shas)),'invalid candidate ID')
    result=batch.git(git_dir(repo), 'cat-file', '--batch-check=%(objectname) %(objecttype)',
                     data=('\n'.join(shas)+'\n').encode('ascii'), cap=60 * len(shas))
    rows=result.decode('ascii').splitlines()
    require(len(rows)==len(shas),'incomplete object verification')
    available=set()
    for sha,line in zip(shas,rows):
        parts=line.split()
        require(len(parts)==2 and parts[0]==sha and parts[1] in ('commit','blob','tree','tag','missing'),
                'unexpected object verification')
        if parts[1]=='commit': available.add(sha)
    return available


def audit(source,archive,catalog=CATALOG,indexes=INDEXES):
    require(batch.git(git_dir(source), 'rev-parse', '--is-bare-repository', cap=32).strip()==b'true','source must be bare')
    known=known_ids(archive,indexes)
    rows=list(tsv(read_blob(archive,catalog,INDEX_LIMIT),('blob_sha','commit_sha','format','bytes')))
    require(len(rows)<=MAX_REPORTS and len({r['blob_sha'] for r in rows})==len(rows),'invalid catalog identity')
    counts=Counter(catalog_reports=len(rows),known_public_ids=len(known))
    evidence=[]
    for r in rows:
        blob,publisher,fmt=r['blob_sha'],r['commit_sha'],r['format']
        require(oid(blob) and oid(publisher),'invalid report identity')
        n=int(r['bytes']);require(n>=0,'invalid report size')
        if fmt not in ('json','jsonl'):
            counts['unsupported_format']+=1;continue
        counts['structured_reports']+=1
        if n>REPORT_LIMIT:
            counts['oversize_reports']+=1;continue
        if counts['examined_bytes']+n>TOTAL_LIMIT:
            counts['budget_skipped_reports']+=1;continue
        try:
            raw=read_blob(source,blob,min(REPORT_LIMIT,n))
        except OverflowError:
            counts['size_mismatch_reports']+=1;continue
        if raw is None:
            counts['missing_reports']+=1;continue
        counts['examined_bytes']+=len(raw)
        require(len(raw)==n,'catalog size mismatch')
        try:
            found,stats=inspect(raw,fmt)
        except UnicodeError:
            counts['unreadable_reports']+=1;continue
        counts.update(stats);counts['scanned_reports']+=1
        if stats['invalid_records']: counts['partially_parsed_reports']+=1
        if found: counts['reports_with_declarations']+=1
        for sha,field,category,line,locator in found:
            evidence.append(dict(sha=sha,blob=blob,publisher=publisher,format=fmt,field=field,
                                 category=category,line=line,locator_sha256=locator))
            require(len(evidence)<=MAX_OCCURRENCES,'total occurrence limit')
    ids={x['sha'] for x in evidence};outside=ids-known
    available=commit_types(source,ids)
    counts.update(declarations=len(evidence),distinct_declared_ids=len(ids),
                  outside_public_indexes=len(outside),outside_locally_available=len(outside&available),
                  outside_not_locally_available=len(outside-available),locally_available_ids=len(available))
    counts['all_structured_scanned']=int(counts['scanned_reports']==counts['structured_reports'] and not counts['invalid_records'])
    for x in evidence:
        x.update(in_public_baseline=x['sha'] in known,local_commit_available=x['sha'] in available)
    return dict(counts),evidence


def write_evidence(path, evidence, source, archive):
    path=path.resolve()
    require(all(not path.is_relative_to(r.resolve()) for r in (source,archive)), 'evidence must be outside repos')
    # Explicit local-only destination; never overwrite. Trust the parent's OS ACL.
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w',encoding='ascii',newline='\n') as out:
        for row in evidence:
            out.write(json.dumps(row,sort_keys=True,separators=(',',':'))+'\n')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',required=True,type=Path)
    parser.add_argument('--archive',required=True,type=Path)
    parser.add_argument('--catalog-blob',default=CATALOG,help='verified reports.tsv blob; baseline indexes remain pinned')
    parser.add_argument('--evidence',type=Path,help='optional NEW file on a trusted private disk outside both repos')
    args=parser.parse_args()
    try:
        counts,evidence=audit(args.source,args.archive,args.catalog_blob)
        if args.evidence: write_evidence(args.evidence,evidence,args.source,args.archive)
        print(json.dumps(counts,sort_keys=True))
    except (ValueError,TypeError,KeyError,ArithmeticError,UnicodeError,RecursionError,subprocess.SubprocessError,OSError):
        parser.exit(2,'Audit failed; no aggregate claim. Check trusted local Git stores and bounds.\n')


if __name__=='__main__':
    main()
