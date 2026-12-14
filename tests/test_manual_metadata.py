"""Offline contract for metadata + Git capture without a binary download."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import archive
import collector
import ledger


class ManualMetadataTests(unittest.TestCase):
    def test_authenticated_zero_budget_never_calls_binary_rescue(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve() / "vault"
            root.mkdir(mode=0o700)

            def refresh(client):
                client.store.record(uri="events", task="events", route="events",
                                    family="events", data=b'[{"id":1,"type":"fixture"}]')

            with patch.object(collector.Client, "identify"), \
                 patch.object(collector.Client, "refresh", autospec=True, side_effect=refresh), \
                 patch.object(collector.Client, "work"), \
                 patch("archive.rescue.run", side_effect=AssertionError("binary download")) as binary, \
                 patch("archive.shutil.disk_usage", return_value=type("Space", (), {"free": 8 * 1024**3})()), \
                 patch("archive.rescue.capacity_mib", return_value=0) as capacity, \
                 patch("archive.vaultgit.capture", return_value={"refs": 1, "baseline_ids": 20652}) as capture:
                result = archive.sync(root, "synthetic-token", 750, 0)
            binary.assert_not_called()
            capacity.assert_called_once_with(root, 0)
            capture.assert_called_once()
            self.assertFalse(result["failures"])
            self.assertFalse((root / "rescue").exists())
            self.assertGreater(result["metadata"]["records"], 0)
            self.assertGreater(ledger.rebuild(root)["metadata"]["records"], 0)


if __name__ == "__main__":
    unittest.main()
