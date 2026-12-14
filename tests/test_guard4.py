"""Offline safety and failure contracts. Never read project credentials or remote data."""
import errno
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import archive
import ledger
import vaultgit


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.home / "vault"
        self.root.mkdir(mode=0o700)

    @unittest.skipIf(os.name == "nt", "POSIX mode checks and FIFO")
    def test_permissions_aliases_and_file_kinds(self):
        p = self.root / "private"
        p.touch(mode=0o600)
        self.assertEqual(archive.secure(self.root), self.root)
        p.chmod(0o640)
        with self.assertRaises(ValueError):
            archive.secure(self.root)
        p.chmod(0o600)
        alias = self.home / "second"
        os.link(p, alias)
        with self.assertRaises(ValueError):
            archive.secure(self.root)
        alias.unlink()
        p.unlink()
        os.mkfifo(p, mode=0o600)
        with self.assertRaises(ValueError):
            archive.secure(self.root)

    @unittest.skipIf(os.name == "nt", "Windows reparse attributes are checked in Test-Setup")
    def test_parent_symlink_before_resolving_destination(self):
        alias = self.home / "shortcut"
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(vaultgit.VaultError):
            vaultgit._private(alias / "not-created")
        self.assertFalse((self.root / "not-created").exists())

    def test_git_is_not_given_credentials_or_untrusted_config(self):
        inherited = dict(SEA_TOKEN="synthetic", GITHUB_TOKEN="synthetic",
                         SSH_AUTH_SOCK="synthetic", HTTPS_PROXY="synthetic",
                         GIT_CONFIG_COUNT="1", GIT_DIR="synthetic")
        response = SimpleNamespace(returncode=0, stdout=b"ok")
        with patch.dict(os.environ, inherited), patch.object(
                vaultgit.subprocess, "run", return_value=response) as invoke:
            self.assertEqual(vaultgit._git(self.root, "version"), b"ok")
        command = invoke.call_args.args[0]
        env = invoke.call_args.kwargs["env"]
        self.assertTrue(set(env).isdisjoint(inherited))
        self.assertEqual(env["GIT_ALLOW_PROTOCOL"], "")
        self.assertEqual(env["GIT_TERMINAL_PROMPT"], "0")
        self.assertIn("credential.helper=", command)
        self.assertIn("http.followRedirects=false", command)
        self.assertIn("fetch.fsckObjects=true", command)

    def test_archive_lock_excludes_a_competing_writer_and_releases(self):
        with archive.lock(self.root):
            with self.assertRaises((OSError, vaultgit.VaultError)):
                with archive.lock(self.root):
                    self.fail("overlapping lock acquired")
        with archive.lock(self.root):
            self.assertTrue(self.root.is_dir())

    def test_full_disk_during_backup_never_exposes_unverified_target(self):
        if os.name == "nt":
            # Never inspect the runner's actual volume or Windows credentials.
            self.enterContext(patch.object(archive, "secure", side_effect=lambda p: p))
        parent = self.home / "private-backups"
        parent.mkdir(mode=0o700)
        target = parent / "copy"
        store = ledger.Ledger(self.root)
        try:
            store.record(uri="events", task="events", family="events", route="events",
                         data=b'[{"id": 14, "title": "local fixture"}]')
        finally:
            store.close()
        before = archive.inventory(self.root)

        def no_space(source, dest, length):
            dest.write(source.read(3))
            raise OSError(errno.ENOSPC, "simulated full volume")

        with patch.object(archive.shutil, "copyfileobj", side_effect=no_space):
            with self.assertRaises(OSError) as exc:
                archive.duplicate(self.root, target)
        self.assertEqual(exc.exception.errno, errno.ENOSPC)
        self.assertEqual(list(parent.iterdir()), [])
        self.assertEqual(before, archive.inventory(self.root))
        self.assertEqual(archive.verify(self.root)["metadata"]["records"], 1)
