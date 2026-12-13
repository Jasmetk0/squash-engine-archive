from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import os

import archive
import collector
import ledger

class Local(unittest.TestCase):
    def setUp(self):
        self.base=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root=self.base/"vault"
        self.root.mkdir(mode=0o700)

    def test_git_gate_and_nonmutation(self):
        (self.base/".git").touch()
        with self.assertRaises(ValueError):
            archive.secure(self.root)
        self.assertEqual(list(self.root.iterdir()),[])

    def test_resumable_budget_and_independent_git(self):
        with patch.object(collector.Client,"identify",side_effect=collector.Budget()), \
             patch("archive.vaultgit.capture",return_value=dict(refs=1)):
            data=archive.sync(self.root,None,30,0)
        self.assertTrue(data["paused"])
        self.assertEqual(data["git"]["refs"],1)
        self.assertTrue((self.root/"dashboard.html").exists())

    def test_cold_backup_restore_and_tamper(self):
        if os.name=="nt":
            # Use an isolated disposable parent, exercise copying + DACL with no live drive check.
            self.enterContext(patch("archive.secure",side_effect=lambda path:path))
        mask=os.umask(0o077)
        self.addCleanup(os.umask,mask)
        store=ledger.Ledger(self.root)
        store.record(uri="events",family="events",route="events",task="e",
                     data=b'[{"id":12,"title":"Speedup"}]')
        store.close()
        target=self.base/"backups"
        target.mkdir(mode=0o700)
        backup=target/"first"
        restored=target/"restored"
        result=archive.duplicate(self.root,backup)
        self.assertEqual(result["metadata"]["records"],1)
        self.assertEqual(archive.duplicate(backup,restored,True)["tip"],result["tip"])
        db=ledger.Ledger(restored)
        self.addCleanup(db.close)
        self.assertEqual(len(db.search("speedup")),1)
        with self.assertRaises(ValueError):
            archive.duplicate(self.root,backup)
        (backup/"CHECKSUMS.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            archive.duplicate(backup,target/"bad",True)
        self.assertFalse((target/"bad").exists())

    def test_private_cli_rejects_empty_restore(self):
        with self.assertRaises(ValueError):
            archive.verify(self.root)

    def test_missing_component_rejected_before_refresh(self):
        (self.root/"latest.json").write_text('{"metadata":{"pages":5}}')
        with self.assertRaises(ValueError):
            archive.sync(self.root,None,30,0)
        self.assertFalse((self.root/"metadata").exists())
