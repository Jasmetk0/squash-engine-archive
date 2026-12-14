"""Offline Git fixtures only. No project data, remote tokens or source Actions."""
import gzip
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import vaultgit as git
import history_targets
import git_trace


class GitVaultTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        self.root = base / "private storage"
        self.root.mkdir(mode=0o700)
        self.origin = base / "fixture.git"
        self.destination = base / "recreated.git"
        self.origin.mkdir()
        self.run_git("init", "--bare", "--template=", "--initial-branch=buuk")
        self.one = self.commit("line one")
        self.update("refs/heads/buuk", self.one)
        git_command = git._git

        def local(repo, *args, data=b"", protocol="", timeout=60):
            if protocol:
                self.assertEqual(protocol, "https")
                self.assertIn(self.origin.as_uri(), args)
                self.assertIn(args[0], ("ls-remote", "fetch"))
            return git_command(repo, *args, data=data,
                               protocol="file" if protocol else "", timeout=timeout)

        self.enterContext(patch.object(git, "URL", self.origin.as_uri()))
        self.enterContext(patch.object(git, "_git", local))

    def run_git(self, *args, data=b""):
        return git._git(self.origin, "-c", "user.name=Fixture",
                        "-c", "user.email=ci@example.invalid", *args,
                        data=data).strip().decode("ascii")

    def commit(self, contents, parent=None):
        blob = self.run_git("hash-object", "-w", "--stdin", data=contents.encode())
        tree = self.run_git("mktree", data=f"100644 blob {blob}\tfile\n".encode())
        parents = ("-p", parent) if parent else ()
        return self.run_git("commit-tree", tree, *parents, "-m", "fixture")

    def update(self, name, oid):
        self.run_git("update-ref", name, oid)

    def test_detached_history_and_query_after_offline_recovery(self):
        # No advertised branch contains either orphan.
        git.capture(self.root)
        old = self.commit("def speed():\n    return 17\n", self.one)
        tip = self.commit("def speed():\n    return 42\n", old)
        recovered = git.capture(self.root, candidates=[tip, old, self.one, old])
        self.assertEqual((recovered["candidates"], recovered["recovered_now"],
                          recovered["missing"], recovered["fetch_requests"]), (3, 2, 0, 1))
        self.assertEqual(recovered["refs"], 1)
        with patch.object(git, "_fetch", side_effect=AssertionError):
            again = git.capture(self.root, candidates=[old, tip, self.one])
        self.assertEqual(again["fetch_requests"], 0)
        self.assertEqual(again["snapshot"], recovered["snapshot"])
        self.origin.rename(self.root.parent / "offline")
        git.restore(self.root, self.destination)
        self.assertEqual(git._refs(self.destination)[git.PIN + tip], tip)
        self.assertEqual(git._git(self.destination, "cat-file", "blob", old + ":file"),
                         b"def speed():\n    return 17\n")
        results = git_trace.trace(self.destination, "file", function="speed")
        self.assertIn(old, [entry[0] for entry in results["commits"]])
        view = git_trace.trace(self.destination, "file", revision=tip, lines="2,2")
        self.assertEqual(view["lines"], ["    return 42"])
        self.assertEqual(view["commits"][0][0], tip)
        self.assertEqual(len(git_trace.trace(self.destination, "file", limit=1)["commits"]), 1)
        for args in ({"function": "a*"}, {"revision": "--all"}, {"lines": "1,999"}):
            with self.assertRaises(git.VaultError):
                git_trace.trace(self.destination, "file", **args)
        with self.assertRaises(git.VaultError):
            git_trace.trace(self.destination, "../file")

    def test_link_evidence_to_exact_blob_and_revision(self):
        doc = b"# DECIDED\n| Operation | Wall (s) |\n| --- | --- |\n| save | 4.2 |\n"
        oid = self.run_git("hash-object", "-w", "--stdin", data=doc)
        name = "ARCHITECTURE_BENCHMARK.md"
        tree = self.run_git("mktree", data=f"100644 blob {oid}\t{name}\n".encode())
        commit = self.run_git("commit-tree", tree, "-m", "proof")
        proof = git_trace.trace(self.origin, name, revision=commit, evidence=True)["evidence"]
        self.assertEqual(proof["blob"], oid)
        self.assertEqual(proof["markers"], [[1, "DECIDED"]])
        self.assertIn("architecture", proof["path_hints"])
        self.assertEqual(proof["measures"][0][:3], [4, 1, "save"])
        with self.assertRaises(git.VaultError):
            git_trace.trace(self.origin, name, evidence=True)

    def test_standalone_portable_backup_deleted_primary_and_restored(self):
        import archive
        import shutil
        detached = self.commit("historical", self.one)
        with patch("history_targets.baseline", return_value=[self.one]), \
             patch("history_targets.OLDER", [detached]), patch("history_targets.LATER", []):
            result = archive.git_only(self.root)
            self.assertTrue(result["verified"])
            self.assertFalse(result["failures"])
            self.assertEqual(archive.git_only(self.root)["git"]["snapshots"], 1)
        if os.name=="nt":
            self.enterContext(patch.object(archive,"secure",side_effect=lambda p:p))
        disk=self.root.parent/"second"
        disk.mkdir(mode=0o700)
        a=archive.duplicate(self.root,disk/"copy")
        shutil.rmtree(self.root)
        b=archive.duplicate(disk/"copy",disk/"restored",restore=True)
        self.assertEqual(a["manifest_sha256"],b["manifest_sha256"])
        git.restore(disk/"restored",self.destination)
        self.assertEqual(git._git(self.destination,"cat-file","blob",detached+":file"),b"historical")

    def test_portable_baseline_is_backed_up_and_coverage_rechecked_offline(self):
        import archive
        import hashlib
        import shutil
        detached = self.commit("historical", self.one)
        missing = "a" * 40
        raw = ("sha\n" + self.one + "\n").encode("ascii")
        cache = self.root / "baseline-20652.tsv"
        cache.write_bytes(raw)
        if os.name != "nt":
            cache.chmod(0o600)
        else:
            self.enterContext(patch.object(archive, "secure", side_effect=lambda p:p))
        self.enterContext(patch.object(history_targets, "BASELINE_BYTES", len(raw)))
        self.enterContext(patch.object(history_targets, "BASELINE_COUNT", 1))
        self.enterContext(patch.object(history_targets, "SHA256", hashlib.sha256(raw).hexdigest()))
        self.enterContext(patch.object(history_targets, "OLDER", [detached]))
        self.enterContext(patch.object(history_targets, "LATER", []))
        git.capture(self.root, candidates=[detached, self.one])
        self.origin.rename(self.root.parent / "offline-source")
        full = archive.verify(self.root)
        self.assertTrue(full["verified"])
        self.assertTrue(full["coverage_complete"])
        self.assertEqual((full["baseline_ids"], full["git"]["missing"]), (1, 0))

        # A newly known but unavailable revision does not invalidate intact
        # bytes, nor should it prevent making a backup of partial progress.
        with patch.object(history_targets, "LATER", [missing]):
            partial = archive.verify(self.root)
            self.assertTrue(partial["verified"])
            self.assertFalse(partial["coverage_complete"])
            self.assertEqual(partial["git"]["missing"], 1)
            disk = self.root.parent / "second"
            disk.mkdir(mode=0o700)
            a = archive.duplicate(self.root, disk / "copy")
            self.assertIn(cache.name, json.loads((disk / "copy" / "CHECKSUMS.json").read_bytes()))
            shutil.rmtree(self.root)
            restored = disk / "restored"
            b = archive.duplicate(disk / "copy", restored, restore=True)
            self.assertEqual(a["manifest_sha256"], b["manifest_sha256"])
            self.assertEqual((restored / cache.name).read_bytes(), raw)
            self.assertEqual((b["baseline_ids"], b["git"]["missing"]), (1, 1))
            self.assertFalse(b["coverage_complete"])
            git.restore(restored, self.destination)
            self.assertEqual(git._git(self.destination, "cat-file", "blob",
                                      detached + ":file"), b"historical")
            # Legacy copies without this cache are still readable, but
            # cannot claim baseline coverage. No network recovery is attempted.
            (restored / cache.name).unlink()
            legacy = archive.verify(restored)
            self.assertEqual(legacy["baseline_ids"], 0)
            self.assertFalse(legacy["coverage_complete"])
            with self.assertRaises(git.VaultError):
                history_targets.baseline(restored, offline=True)
            (disk / "copy" / cache.name).unlink()
            with self.assertRaises(ValueError):
                archive.duplicate(disk / "copy", disk / "tampered", restore=True)

    def test_baseline_corruption_does_not_block_current_refs(self):
        cache = self.root / "metadata"
        cache.mkdir()
        (cache / "baseline-20652.tsv").write_bytes(b"bad")
        with self.assertRaises(git.VaultError):
            history_targets.baseline(cache)
        fallback = git.capture(self.root, candidates=[self.one], include_baseline=True)
        self.assertEqual((fallback["baseline_ids"], fallback["commits"]), (0, 1))
        with patch.object(history_targets, "baseline", return_value=[self.one]):
            summary = git.capture(self.root, include_baseline=True)
        self.assertEqual((summary["baseline_ids"], summary["fetch_requests"]), (1, 0))

    def test_missing_retry_rotation(self):
        self.assertEqual(git._retry_order(["a","b","c","d"], ["a","b","c"], 1),
                         ["d","b","c","a"])
        self.assertEqual(git._retry_order(["d"], ["b"], 4), ["d"])

    def test_unknown_object_isolated_and_retry_bounded(self):
        old = self.commit("discarded", self.one)
        missing = "a" * 40
        result = git.capture(self.root, candidates=[missing, old], limit=3)
        self.assertEqual((result["missing"], result["recovered_now"]), (1, 1))
        self.assertLessEqual(result["fetch_requests"], 3)
        retry = git.capture(self.root, candidates=[missing, old], limit=0)
        self.assertEqual(retry["missing"], 1)
        self.assertEqual(retry["snapshot"], result["snapshot"])
        self.assertEqual(git.verify(self.root)["commits"], 2)
        with self.assertRaises(git.VaultError):
            git.capture(self.root, candidates=["--upload-pack"])

    def test_known_priorities_plus_observed_versions(self):
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("create table version(id integer primary key, family text, doc text)")
            db.executemany("insert into version(family,doc) values(?,?)", [
                ("activity", json.dumps({"before": self.one, "after": "0"*40})),
                ("runs", json.dumps({"head_sha": "a"*40})),
                ("files", json.dumps({"sha": "b"*40})),
                ("events", json.dumps({"payload": {"head":"--flags"}}))])
            targets = history_targets.candidates(db)
        self.assertEqual((len(history_targets.TIPS), len(history_targets.OLDER),
                          len(history_targets.LATER), len(targets)), (23, 382, 50, 434))
        self.assertEqual(targets[:23], history_targets.TIPS)
        self.assertEqual(set(targets[-2:]), {self.one, "a"*40})

    def test_roundtrip_pr_tag_rewrite_deletion_and_rewind(self):
        old = self.commit("unmerged", self.one)
        self.update("refs/heads/experiment", old)
        self.update("refs/pull/42/head", old)
        self.update("refs/pull/42/merge", self.one)
        self.run_git("tag", "-a", "v1", "-m", "release", old)
        tag = self.run_git("rev-parse", "refs/tags/v1")
        before = git._refs(self.origin)
        first = git.capture(self.root)
        self.assertEqual(git._refs(self.origin), before)
        self.assertEqual((first["refs"], first["pull_refs"], first["tags"],
                          first["branches"]), (5, 2, 1, 2))
        self.assertEqual(first["commits"], 2)
        self.assertEqual(first["objects"], 7)
        self.assertEqual(first, git.capture(self.root))

        for ref in before:
            if ref != "refs/heads/buuk":
                self.run_git("update-ref", "-d", ref)
        other = self.commit("independent history")
        self.update("refs/heads/buuk", other)
        second = git.capture(self.root)
        self.assertEqual((second["refs"], second["commits"], second["bundles"]), (1, 3, 2))
        self.update("refs/heads/buuk", self.one)
        third = git.capture(self.root)
        self.assertEqual(third["snapshots"], 3)
        self.assertEqual(third["bundle_bytes"], second["bundle_bytes"])
        self.assertEqual(third["bundles"], 2)
        self.assertEqual(third["commits"], 3)

        records = [json.loads(gzip.decompress(p.read_bytes())) for p in
                   sorted((self.root / "git").glob("*/manifest.json.gz"))]
        self.assertEqual(records[0]["refs"], before)
        self.assertEqual(records[1]["previous"], first["snapshot"])
        self.origin.rename(self.origin.with_name("disconnected.git"))  # all remaining operations must work offline
        self.assertEqual(third, git.verify(self.root))
        self.assertEqual(third, git.restore(self.root, self.destination))
        actual = git._refs(self.destination)
        self.assertEqual(actual["refs/heads/buuk"], self.one)
        self.assertNotIn("refs/heads/experiment", actual)
        for oid in (old, tag, other, self.one):
            self.assertEqual(actual[git.PIN + oid], oid)
        self.assertEqual(git._git(self.destination, "show", old + ":file"), b"unmerged")
        self.assertEqual(git._git(self.destination, "symbolic-ref", "HEAD"),
                         b"refs/heads/buuk\n")
        self.assertFalse((self.destination / "file").exists())
        self.assertEqual(git._git(self.destination, "remote"), b"")
        with self.assertRaises(git.VaultError):
            git.restore(self.root, self.destination)

    def test_incremental_bundle_prerequisites_and_missing_tail(self):
        git.capture(self.root)
        oid = self.one
        for line in ("two", "three"):
            oid = self.commit(line, oid)
            self.update("refs/heads/buuk", oid)
            self.update("refs/pull/8/head", oid)
            git.capture(self.root)
        result = git.verify(self.root)
        self.assertEqual((result["commits"], result["bundles"]), (3, 3))
        directory = self.root / "git"
        (directory / (directory / "TIP").read_text()).rename(self.root / "missing")
        with self.assertRaises(git.VaultError):
            git.verify(self.root)
        with self.assertRaises(git.VaultError):
            git.capture(self.root)

    def test_corruption_rejected_even_on_noop(self):
        git.capture(self.root)
        bundle = next((self.root / "git").glob("*/objects.bundle"))
        bundle.write_bytes(bundle.read_bytes()[:-10])
        for operation in (git.capture, git.verify):
            with self.assertRaises(git.VaultError):
                operation(self.root)
        with self.assertRaises(git.VaultError):
            git.restore(self.root, self.destination)
        self.assertFalse(self.destination.exists())

    def test_failure_retains_last_verified_snapshot(self):
        first = git.capture(self.root)
        self.update("refs/heads/buuk", self.commit("next", self.one))
        with patch.object(git, "_fetch", side_effect=git.VaultError):
            with self.assertRaises(git.VaultError):
                git.capture(self.root)
        self.assertEqual(git.verify(self.root), first)
        with patch.object(git, "_bundle", return_value=None):
            with self.assertRaises(git.VaultError):
                git.capture(self.root)
        self.assertEqual(git.verify(self.root), first)
        self.assertEqual(git.capture(self.root)["snapshots"], 2)

    def test_privacy_and_lock(self):
        with git._locked(self.root, create=True):
            with self.assertRaises(git.VaultError):
                git.capture(self.root)
        if os.name != "nt":
            self.assertEqual((self.root / "git").stat().st_mode & 0o077, 0)
        (self.root / ".git").mkdir()
        with self.assertRaises(git.VaultError):
            git.capture(self.root)
        (self.root / ".git").rmdir()
        if os.name != "nt":
            (self.root / "git").chmod(0o755)
            with self.assertRaises(git.VaultError):
                git.capture(self.root)

    def test_windows_ref_collisions_fail_closed(self):
        for pair in (("Main", "main"), ("Main", "main/child"), ("A/Tree", "a/tree")):
            with self.assertRaises(git.VaultError):
                git._windows_refs({"refs/heads/" + item for item in pair})
        git._windows_refs({"refs/pull/42/head", "refs/pull/42/merge"})

    def test_malformed_advertisement_and_sensitive_git_error(self):
        with self.assertRaises(git.VaultError):
            git._line_refs(b"bad\trefs/heads/buuk\n")
        with self.assertRaises(git.VaultError) as cm:
            git._git(self.origin, "show", "fictional-sensitive-ref")
        self.assertNotIn("fictional-sensitive-ref", str(cm.exception))


    def recovery_receipt(self, targets, cuts=("b"*40,)):
        import hashlib
        ids = sorted(set(targets))
        return dict(schema=1, history_root=cuts[0], history_tip=cuts[-1],
                    history_snapshots=list(cuts), baseline_ids=1, baseline_sha256="f"*64,
                    target_digest=hashlib.sha256("".join(ids).encode("ascii")).hexdigest(),
                    targets=ids)

    def test_expanded_plan_survives_legacy_retry_with_unresolved_target(self):
        missing = "a"*40
        receipt = self.recovery_receipt([self.one, missing])
        captured = git.capture(self.root, candidates=[self.one, missing], limit=0,
                               recovery_plan=receipt)
        self.assertEqual((captured["candidates"], captured["missing"]), (2,1))
        legacy = git.capture(self.root, candidates=[self.one], limit=0)
        self.assertEqual((legacy["candidates"], legacy["missing"]), (2,1))
        self.assertEqual(captured["snapshot"], legacy["snapshot"])
        self.origin.rename(self.root.parent/"offline-origin")
        with patch.object(git, "_advertised", side_effect=AssertionError("network not allowed")):
            saved = git.verify(self.root, candidates=[self.one])
        self.assertEqual(saved["missing"], 0)
        self.assertEqual(saved["recovery_plan"]["candidates"], 2)
        self.assertEqual(saved["recovery_plan"]["missing"], 1)
        self.assertFalse(saved["recovery_plan"]["coverage_complete"])
        self.assertNotIn("targets", saved["recovery_plan"])

    def test_plan_provenance_advances_even_if_target_digest_is_unchanged(self):
        detached = self.commit("historical", self.one)
        targets = [self.one, detached]
        original = self.recovery_receipt(targets)
        first = git.capture(self.root, candidates=targets, recovery_plan=original)
        repeated = git.capture(self.root, candidates=targets, recovery_plan=original)
        self.assertEqual(first["snapshot"], repeated["snapshot"])
        successor = self.recovery_receipt(targets, ("b"*40, "c"*40))
        advanced = git.capture(self.root, candidates=targets, recovery_plan=successor)
        self.assertEqual(advanced["snapshots"], first["snapshots"]+1)
        self.assertEqual(advanced["bundles"], first["bundles"])
        self.assertEqual(git.verify(self.root)["recovery_plan"]["history_tip"], "c"*40)
        # Reject rollback, fork, shrinking the targets and inconsistent digest
        # before any new transfer, even if the source refs are unchanged.
        with patch.object(git, "_advertised", side_effect=AssertionError("network not allowed")):
            for bad in (original, self.recovery_receipt(targets, ("b"*40, "d"*40)),
                        self.recovery_receipt([self.one], ("b"*40, "c"*40, "d"*40)),
                        dict(successor, target_digest="0"*64)):
                with self.assertRaises(git.VaultError):
                    git.capture(self.root, candidates=bad["targets"], recovery_plan=bad)
        self.assertEqual(git.verify(self.root)["snapshot"], advanced["snapshot"])

    def test_plan_manifest_consistency_is_checked_offline(self):
        receipt = self.recovery_receipt([self.one])
        git.capture(self.root, candidates=[self.one], recovery_plan=receipt)
        directory = self.root/"git"
        tip = directory/"TIP"
        folder = directory/tip.read_text("ascii")
        manifest = folder/"manifest.json.gz"
        record = json.loads(gzip.decompress(manifest.read_bytes()))
        record["recovery_plan"]["target_digest"] = "0"*64
        manifest.write_bytes(gzip.compress(json.dumps(record).encode("ascii"), mtime=0))
        changed = directory/("000000000001-"+git._sha(manifest))
        folder.rename(changed)
        tip.write_text(changed.name, encoding="ascii")
        with self.assertRaises(git.VaultError):
            git.verify(self.root)

    def test_explicit_full_history_backup_retains_plan_without_original_checkout(self):
        import archive
        import hashlib
        import history_chain
        import recovery_plan
        import shutil
        detached = self.commit("legacy historical", self.one)
        extra = self.commit("expanded historical", self.one)
        raw = ("sha\n"+self.one+"\n").encode("ascii")
        cache = self.root/"baseline-20652.tsv"
        cache.write_bytes(raw)
        if os.name != "nt":
            cache.chmod(0o600)
        else:
            self.enterContext(patch.object(archive, "secure", side_effect=lambda p:p))
        self.enterContext(patch.object(history_targets,"BASELINE_BYTES",len(raw)))
        self.enterContext(patch.object(history_targets,"BASELINE_COUNT",1))
        self.enterContext(patch.object(history_targets,"SHA256",hashlib.sha256(raw).hexdigest()))
        self.enterContext(patch.object(history_targets,"OLDER",[detached]))
        self.enterContext(patch.object(history_targets,"LATER",[]))
        tip = "b"*40
        plan = recovery_plan.from_replay(
            dict(anchored_chain_complete=True, root=history_chain.ROOT, tip=tip,
                 graph_union_plus_pinned_candidates=3),
            dict(observed={self.one,extra}, latest={self.one}, pinned=[detached],
                 baseline={self.one}, snapshots=(history_chain.ROOT,tip)))
        with patch.object(recovery_plan,"make_plan",return_value=plan):
            result = archive.git_only(self.root,history_archive=Path("fixture-archive"))
        self.assertFalse(result["failures"])
        evidence = result["git"]["recovery_plan"]
        self.assertEqual((evidence["candidates"], evidence["missing"]), (3,0))
        self.assertTrue(evidence["coverage_complete"])
        self.origin.rename(self.root.parent/"offline-origin")
        # No source or public history checkout is needed to verify the sealed set.
        with patch.object(recovery_plan,"make_plan",side_effect=AssertionError("no plan rebuild")):
            self.assertTrue(archive.verify(self.root)["coverage_complete"])
            disk = self.root.parent/"second"
            disk.mkdir(mode=0o700)
            first = archive.duplicate(self.root,disk/"copy")
            shutil.rmtree(self.root)
            second = archive.duplicate(disk/"copy",disk/"restored",restore=True)
            self.assertEqual(first["manifest_sha256"],second["manifest_sha256"])
            self.assertEqual(second["git"]["recovery_plan"],evidence)
            restored = git.restore(disk/"restored",self.destination)
            self.assertEqual(restored["recovery_plan"],evidence)
            self.assertEqual(git._git(self.destination,"cat-file","blob",extra+":file"),
                             b"expanded historical")


if __name__ == "__main__":
    unittest.main()
