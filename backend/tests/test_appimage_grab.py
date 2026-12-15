"""AppImage Grab source pinning and per-user ownership tests."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import appimage_grab as grab


class AppImageGrabTests(unittest.TestCase):
    def test_requires_explicit_source_execution_approval(self):
        with self.assertRaises(ValueError):
            grab.install("a" * 40, confirmed=True, approve_code=False)
        with self.assertRaises(ValueError):
            grab.install("a" * 40, confirmed=False, approve_code=True)
        with self.assertRaises(ValueError):
            grab.install("main; malicious", confirmed=True, approve_code=True)

    def test_latest_revision_comes_from_validated_github_api(self):
        response = MagicMock()
        response.headers = {}
        response.__enter__.return_value = response
        response.read.return_value = json.dumps({"sha": "b" * 40}).encode()
        with patch.object(grab.urllib.request, "urlopen", return_value=response):
            self.assertEqual(grab._latest_sha(), "b" * 40)
        response.read.return_value = json.dumps({"sha": "../branch"}).encode()
        with patch.object(grab.urllib.request, "urlopen", return_value=response):
            with self.assertRaises(RuntimeError):
                grab._latest_sha()

    def test_unmanaged_destination_is_never_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dest = root / "data/appimage-grab"
            host = root / "bin/appimage-grab-host"
            dest.mkdir(parents=True)
            (dest / "my-personal-file").write_text("don't delete")
            with patch.object(grab, "paths", return_value=(dest,host,dest / "guide.html")), \
                 patch.object(grab, "STATE", root / "state.json"), \
                 patch.object(grab, "_manifests", return_value=[]):
                with self.assertRaisesRegex(RuntimeError, "fora do controle"):
                    grab._validate(None)
                with self.assertRaises(RuntimeError):
                    grab.uninstall(confirmed=True)
                self.assertTrue((dest / "my-personal-file").exists())

    def test_modified_tracked_files_are_protected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dest = root / "data/appimage-grab"
            host = root / "bin/appimage-grab-host"
            dest.mkdir(parents=True)
            host.parent.mkdir(parents=True)
            file = dest / "bridge.py"
            file.write_bytes(b"original")
            host.write_bytes(b"launcher")
            state = {
                "project": grab.REPO, "revision": "c" * 40,
                "destination": str(dest), "host": str(host),
                "files": {"bridge.py": hashlib.sha256(b"original").hexdigest()},
                "host_sha": hashlib.sha256(b"launcher").hexdigest(),
                "manifests": {},
            }
            with patch.object(grab, "paths", return_value=(dest,host,dest / "guide.html")), \
                 patch.object(grab, "STATE", root / "state.json"), \
                 patch.object(grab, "_manifests", return_value=[]):
                grab._validate(state)
                file.write_bytes(b"user modified")
                with self.assertRaisesRegex(RuntimeError, "modificados"):
                    grab._validate(state)
                file.write_bytes(b"original")
                with patch.object(grab, "_state", return_value=state):
                    result = grab.uninstall(confirmed=True)
                self.assertTrue(result["ok"])
                self.assertFalse(dest.exists())
                self.assertFalse(host.exists())

    def test_selected_commit_must_still_match_plan(self):
        with patch.object(grab, "plan", return_value={"latest_revision": "d" * 40}):
            with self.assertRaisesRegex(RuntimeError, "main mudou"):
                grab.install("a" * 40, confirmed=True, approve_code=True)

    def test_unsupported_platform_fails_before_github_fetch(self):
        with patch.object(grab, "status", return_value={"supported": False, "conflict": None}):
            with self.assertRaises(RuntimeError):
                grab.plan()

    def test_no_silent_browser_activation(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(grab, "paths", return_value=(
                 Path(directory) / "data", Path(directory) / "bin",
                 Path(directory) / "guide.html")), \
             patch.object(grab, "STATE", Path(directory) / "state.json"), \
             patch.object(grab, "_manifests", return_value=[]), \
             patch.object(grab.platform, "system", return_value="Linux"), \
             patch.object(grab.os, "geteuid", return_value=1000):
            state = grab.status()
            self.assertTrue(state["manual_browser_activation"])
            self.assertFalse(state["installed"])


if __name__ == "__main__":
    unittest.main()
