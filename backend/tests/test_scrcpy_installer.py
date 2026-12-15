"""scrcpy integration safety: user-local only, explicit consent, no remote shell."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import scrcpy_installer as scrcpy


class ScrcpyIntegrationTests(unittest.TestCase):
    def test_unapproved_install_never_runs(self):
        with self.assertRaises(ValueError):
            scrcpy.install("v5.1", confirmed=False, approve_download=True)
        with self.assertRaises(ValueError):
            scrcpy.install("v5.1", confirmed=True, approve_download=False)
        with self.assertRaises(ValueError):
            scrcpy.install("bad;command", confirmed=True, approve_download=True)

    def test_plan_requires_official_asset_and_checksum(self):
        release = {"tag_name": "v5.1", "assets": [
            {"name": "scrcpy-linux-x86_64-v5.1.tar.gz"},
            {"name": "SHA256SUMS.txt"}]}
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(release).encode()
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(scrcpy, "_prefix", return_value=Path(directory) / ".local"), \
             patch.object(scrcpy, "_script", return_value=Path(__file__)), \
             patch.object(scrcpy.platform, "system", return_value="Linux"), \
             patch.object(scrcpy.platform, "machine", return_value="x86_64"), \
             patch.object(scrcpy.urllib.request, "urlopen", return_value=response), \
             patch.object(scrcpy.os, "geteuid", return_value=1000):
            plan = scrcpy.plan()
            self.assertEqual(plan["tag"], "v5.1")
            self.assertFalse(plan["installed"])
            release["assets"].pop()
            response.__enter__.return_value.read.return_value = json.dumps(release).encode()
            with self.assertRaisesRegex(RuntimeError, "SHA256SUMS"):
                scrcpy.plan()

    def test_protects_existing_local_executables(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(scrcpy, "_prefix", return_value=Path(directory) / ".local"), \
             patch.object(scrcpy.os, "geteuid", return_value=1000):
            p = scrcpy._prefix()
            (p / "bin").mkdir(parents=True)
            (p / "bin/scrcpy").write_bytes(b"unmanaged")
            with self.assertRaisesRegex(RuntimeError, "não gerenciado"):
                scrcpy._safe_targets()
            (p / "bin/scrcpy").unlink()
            (p / "bin/adb").write_bytes(b"custom adb")
            with self.assertRaisesRegex(RuntimeError, "adb local"):
                scrcpy._safe_targets()

    def test_invocation_never_uses_sudo_or_disables_checksum(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(scrcpy, "_prefix", return_value=Path(directory) / ".local"), \
             patch.object(scrcpy, "_script", return_value=Path(__file__)), \
             patch.object(scrcpy.os, "geteuid", return_value=1000), \
             patch.object(scrcpy.subprocess, "run") as mocked:
            mocked.return_value.returncode = 0
            mocked.return_value.stdout = "done"
            mocked.return_value.stderr = ""
            result = scrcpy._run("--version", "v5.1", "--force")
            self.assertTrue(result["ok"])
            command = mocked.call_args.args[0]
            self.assertEqual(command[:2], ["bash", str(Path(__file__))])
            self.assertIn("--no-deps", command)
            self.assertIn("--prefix", command)
            self.assertNotIn("--no-checksum", command)
            self.assertNotIn("--system", command)
            self.assertNotIn("sudo", command)

    def test_uninstall_requires_managed_install(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(scrcpy, "_prefix", return_value=Path(directory) / ".local"):
            with self.assertRaises(ValueError):
                scrcpy.uninstall(confirmed=False)
            with self.assertRaisesRegex(RuntimeError, "não está instalado"):
                scrcpy.uninstall(confirmed=True)


if __name__ == "__main__":
    unittest.main()
