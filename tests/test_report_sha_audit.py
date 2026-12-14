import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock
import report_sha_audit as a

A='a'*40
B='b'*40


def raw(obj): return json.dumps(obj).encode()


def init(repo, bare=True):
    subprocess.run(['git','init',*(['--bare'] if bare else []),str(repo)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


def blob(repo,body):
    return subprocess.run(['git','-C',str(repo),'hash-object','-w','--stdin'],input=body,stdout=subprocess.PIPE,check=True).stdout.decode().strip()


class AuditTests(unittest.TestCase):
    def test_explicit_and_neutral(self):
        found,stats=a.inspect(raw({'measured_sha':A,'metadata':{'git_sha':B},'source_head':A,'sha256':A,'text':A}),'json')
        self.assertEqual({(x[0],x[2]) for x in found},{(A,'explicit_measured'),(A,'source_or_fixture'),(B,'git_metadata')})
        self.assertEqual(stats['parsed_records'],1)

    def test_zero_short_and_case(self):
        f,s=a.inspect(raw({'git_sha':'0'*40,'revision':'abcdef0','commit':A.upper()}),'json')
        self.assertFalse(f);self.assertEqual(s['abbreviated_declarations'],1);self.assertEqual(s['invalid_or_nonscalar_declarations'],2)

    def test_locators_distinct_and_no_private_key_output(self):
        f,_=a.inspect(raw({'private-key-path':[{'git_sha':A},{'git_sha':A}]}),'json')
        self.assertEqual(len(f),2);self.assertNotEqual(f[0][-1],f[1][-1]);self.assertNotIn('private-key-path',str(f))

    def test_jsonl_invalid_isolation(self):
        f,s=a.inspect(b'{"git_sha":"'+A.encode()+b'"}\n{bad}\n\n'+raw({'tested_commit':B})+b'\n','jsonl')
        self.assertEqual([x[3] for x in f],[1,4]);self.assertEqual(s['invalid_records'],1);self.assertEqual(s['blank_records'],1)

    def test_duplicate_and_nonfinite_rejected(self):
        for data in [b'{"git_sha":"'+A.encode()+b'","git_sha":"'+B.encode()+b'"}',b'{"x":NaN}']:
            f,s=a.inspect(data,'json');self.assertFalse(f);self.assertEqual(s['invalid_records'],1)

    def test_unicode_rejected(self):
        with self.assertRaises(UnicodeError):a.inspect(b'\xff','json')

    def test_header_and_invalid_tsv(self):
        self.assertEqual(list(a.tsv(b'#runs-v1\t0\t1\nhead_sha\n'+A.encode()+b'\n',['head_sha']))[0]['head_sha'],A)
        for r in [b'x\n1\n',b'head_sha\thead_sha\n1\t2\n',b'head_sha\n1\t2\n']:
            with self.assertRaises(ValueError):list(a.tsv(r,['head_sha']))

    def test_end_to_end_and_missing(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'source.git';arc=Path(d)/'archive.git';init(src);init(arc)
            b=raw({'git_sha':A,'metadata':{'measured_sha':B}});bid=blob(src,b)
            ix=blob(arc,b'commit_sha\n'+A.encode()+b'\n')
            catalog=blob(arc,('blob_sha\tcommit_sha\tformat\tbytes\n'+f'{bid}\t{A}\tjson\t{len(b)}\n'+f'{"c"*40}\t{A}\tjsonl\t20\n'+f'{"d"*40}\t{A}\tmd\t10\n').encode())
            counts,rows=a.audit(src,arc,catalog,[(ix,('commit_sha',))])
            self.assertEqual(counts['scanned_reports'],1);self.assertEqual(counts['missing_reports'],1)
            self.assertEqual(counts['unsupported_format'],1);self.assertEqual(counts['outside_public_indexes'],1)
            self.assertEqual(counts['outside_not_locally_available'],1);self.assertEqual(counts['all_structured_scanned'],0)
            self.assertEqual(len(rows),2);self.assertEqual(sum(r['in_public_baseline'] for r in rows),1)
            out=Path(d)/'local.jsonl';a.write_evidence(out,rows,src,arc);self.assertEqual(len(out.read_text().splitlines()),2)
            with self.assertRaises(FileExistsError):a.write_evidence(out,rows,src,arc)
            with self.assertRaises(ValueError):a.write_evidence(src/'out',rows,src,arc)

    def test_blob_type_not_commit(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'source.git';init(src);b=blob(src,b'synthetic')
            self.assertEqual(a.commit_types(src,[b,A]),set())
            with self.assertRaises(OverflowError):a.read_blob(src,b,1)

    def test_actual_commit_type(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'source.git';init(src)
            tree=subprocess.run(['git','-C',str(src),'mktree'],input=b'',stdout=subprocess.PIPE,check=True).stdout.decode().strip()
            commit=subprocess.run(['git','-C',str(src),'-c','user.name=Synthetic','-c','user.email=test@example.invalid','commit-tree',tree,'-m','synthetic'],stdout=subprocess.PIPE,check=True).stdout.decode().strip()
            self.assertEqual(a.commit_types(src,[commit,A]),{commit})
            with self.assertRaises(ValueError): a.read_blob(src,commit,4096)
            self.assertIsNone(a.read_blob(src,A,4096))

    def test_blob_reader_uses_bounded_git_identity_without_writing(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'source.git';init(src)
            payload=b'\x00\xff\nsynthetic'
            bid=blob(src,payload)
            objects=src/'objects'
            before={p.relative_to(objects) for p in objects.rglob('*') if p.is_file()}
            original=a.batch.git
            with mock.patch.object(a.batch,'git',wraps=original) as reader:
                self.assertEqual(a.read_blob(src,bid,len(payload)),payload)
                self.assertEqual([call.kwargs['cap'] for call in reader.call_args_list],[128,len(payload),64])
                hash_call=reader.call_args_list[-1]
                self.assertIn('--no-filters',hash_call.args)
                self.assertNotIn('-w',hash_call.args)
            after={p.relative_to(objects) for p in objects.rglob('*') if p.is_file()}
            self.assertEqual(before,after)
            def wrong_identity(repo,*args,**kwargs):
                if args[0]=='hash-object': return A.encode()+b'\n'
                return original(repo,*args,**kwargs)
            with mock.patch.object(a.batch,'git',side_effect=wrong_identity):
                with self.assertRaises(ValueError): a.read_blob(src,bid,len(payload))

    def test_ordinary_archive_checkout_and_inherited_git_environment(self):
        with tempfile.TemporaryDirectory() as d:
            arc=Path(d)/'archive';foreign=Path(d)/'foreign.git';init(arc,bare=False);init(foreign)
            body=b'archive-only synthetic bytes'
            bid=blob(arc,body)
            with mock.patch.dict(os.environ,{'GIT_DIR':str(foreign),'GIT_OBJECT_DIRECTORY':str(foreign/'objects')}):
                self.assertEqual(a.read_blob(arc,bid,len(body)),body)
            self.assertEqual(a.git_dir(arc),arc.absolute()/'.git')
            self.assertIsNone(a.read_blob(foreign,bid,len(body)))


if __name__=='__main__':unittest.main(verbosity=2)
