"""Tests for opt-in, verified AppImage project installation."""
from __future__ import annotations
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import projects


class ProjectTests(unittest.TestCase):
    def test_names_never_escape_project_namespace(self):
        for bad in ("", "../other", "some/path", "some\\path", ".", "..", "https://evil.example"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                projects._repo_name(bad)
        self.assertEqual(projects._repo_name("zonaro/example"), "example")

    def test_discontinued_jolven_projects_excluded_from_catalog(self):
        items = [
            {"name": name, "owner": {"login": "zonaro"},
             "description": "", "topics": ["redclaw-hub"], "archived": False}
            for name in ("jolven", "jolven-iso", "valid-linux-tool")
        ]
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(projects, "STATE", Path(directory) / "projects.json"), \
             mock.patch.object(projects, "_json", return_value={"items": items}):
            listing = projects.discover()
            self.assertEqual([p["id"] for p in listing["projects"]], ["valid-linux-tool"])
            for name in ("jolven", "jolven-iso"):
                with self.assertRaisesRegex(ValueError, "descontinuado"):
                    projects.register(name, confirmed=True)

    def test_only_owner_and_topic_are_accepted(self):
        valid = {"owner": {"login": "zonaro"}, "name": "example",
                 "topics": ["redclaw-hub"], "private": False, "archived": False}
        with mock.patch.object(projects, "_json", return_value=valid):
            self.assertEqual(projects._repository("example")["name"], "example")
        for patch in ({"owner": {"login": "untrusted"}}, {"topics": []},
                      {"private": True}, {"archived": True}):
            with mock.patch.object(projects, "_json", return_value={**valid, **patch}):
                with self.assertRaises(RuntimeError):
                    projects._repository("example")

    def test_release_checksum_is_required(self):
        release = {"tag_name": "v1.0", "assets": [
            {"name": "Example-x86_64.AppImage", "size": 32,
             "browser_download_url": "https://github.com/zonaro/example/releases/download/v1.0/Example-x86_64.AppImage"},
            {"name": "Example-x86_64.AppImage.sha256",
             "browser_download_url": "https://github.com/zonaro/example/releases/download/v1.0/Example-x86_64.AppImage.sha256"},
        ]}
        with mock.patch.object(projects.platform, "machine", return_value="x86_64"), \
             mock.patch.object(projects, "_json", return_value=release), \
             mock.patch.object(projects, "_get", return_value=("f" * 64 + "  Example-x86_64.AppImage\n").encode()):
            self.assertEqual(projects._artifact("example")[3], "f" * 64)
        with mock.patch.object(projects.platform, "machine", return_value="x86_64"), \
             mock.patch.object(projects, "_json", return_value={**release, "assets": release["assets"][:1]}):
            self.assertIsNone(projects._artifact("example"))

    def test_manual_registration_is_local_only(self):
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(projects, "STATE", Path(directory) / "state.json"), \
             mock.patch.object(projects, "_repository", return_value={"name": "manual"}):
            with self.assertRaises(ValueError):
                projects.register("manual", confirmed=False)
            self.assertTrue(projects.register("manual", confirmed=True)["ok"])
            self.assertEqual(projects._state()["pinned"], ["manual"])
            self.assertTrue(projects.unregister("manual", confirmed=True)["ok"])
            self.assertEqual(projects._state()["pinned"], [])

    def test_never_write_before_confirmed_checksum(self):
        payload = b"test appimage content, never executed"
        digest = hashlib.sha256(payload).hexdigest()
        preview = {"id": "example", "tag": "v1.0", "sha256": digest,
                   "asset": "Example-x86_64.AppImage", "url":
                   "https://github.com/zonaro/example/releases/download/v1.0/Example-x86_64.AppImage"}
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(projects, "STATE", Path(directory) / "installed.json"), \
             mock.patch.object(projects, "DEST", Path(directory) / "projects"), \
             mock.patch.object(projects, "APPLICATIONS", Path(directory) / "applications"), \
             mock.patch.object(projects, "plan", return_value=preview):
            binary = projects.DEST / "example" / "Example-x86_64.AppImage"
            with self.assertRaises(ValueError):
                projects.install("example", tag="v1.0", sha256=digest,
                    confirmed=True, approve_download=False)
            with self.assertRaises(RuntimeError):
                projects.install("example", tag="v1.1", sha256=digest,
                    confirmed=True, approve_download=True)
            with mock.patch.object(projects, "_get", return_value=b"malicious modification"):
                with self.assertRaisesRegex(RuntimeError, "SHA256 mismatch"):
                    projects.install("example", tag="v1.0", sha256=digest,
                        confirmed=True, approve_download=True)
            self.assertFalse(binary.exists())
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"unmanaged")
            with mock.patch.object(projects, "_get", return_value=payload):
                with self.assertRaisesRegex(RuntimeError, "Unmanaged installation"):
                    projects.install("example", tag="v1.0", sha256=digest,
                        confirmed=True, approve_download=True)
            self.assertEqual(binary.read_bytes(), b"unmanaged")
            binary.unlink()
            with mock.patch.object(projects, "_get", return_value=payload):
                result = projects.install("example", tag="v1.0", sha256=digest,
                    confirmed=True, approve_download=True)
            self.assertTrue(result["ok"])
            self.assertEqual(binary.read_bytes(), payload)
            binary.write_bytes(b"modified")
            with self.assertRaisesRegex(RuntimeError, "modified"):
                projects.uninstall("example", confirmed=True)
            self.assertTrue(binary.exists())


if __name__ == "__main__":
    unittest.main()
