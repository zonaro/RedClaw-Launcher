"""Regression tests for the actual GNOME Search Provider + Notes integrations."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import gnome


class GnomeIntegrationTests(unittest.TestCase):
    def test_network_install_requires_explicit_download_approval(self):
        with self.assertRaisesRegex(ValueError, "approve-download"):
            gnome.install("web-search-provider", confirmed=True,
                          approve_download=False, allow_privileged=False)

    def test_catalog_paths_match_upstream_layout(self):
        catalog = gnome.read_catalog()
        notes = gnome.get_addon(catalog, "markdown-sticky-notes")
        search = gnome.get_addon(catalog, "web-search-provider")
        self.assertEqual(notes["uuid"], "notes@redclaw.com.br")
        self.assertEqual(search["wrappers"]["bin_dir"], "{data_home}/../bin")
        self.assertIn("data/org.gnome.WebSearch.SearchProvider.gschema.xml",
                      search["payload_patterns"]["data_files"])

    def fixture(self, root: Path):
        project = root / "project"
        pkg = project / "src/gnome_web_search_provider"
        pkg.mkdir(parents=True)
        for name in ("__init__.py", "config_app.py", "cli.py"):
            (pkg / name).write_text("if __name__ == '__main__':\n    pass\n")
        data = project / "data"
        data.mkdir(parents=True)
        for name, content in {
            "org.gnome.WebSearch.SearchProvider.gschema.xml": "<schemalist/>\n",
            "org.gnome.WebSearch.SearchProviderConfig.desktop":
                "[Desktop Entry]\nExec=/usr/local/bin/gnome-web-search-provider-config\n",
            "org.gnome.WebSearch.SearchProvider.service":
                "[D-BUS Service]\nExec=/usr/local/bin/gnome-web-search-provider\n",
            "org.gnome.WebSearch.SearchProvider.ini": "[Shell Search Provider]\n",
        }.items():
            (data / name).write_text(content)
        addon = dict(gnome.get_addon(gnome.read_catalog(), "web-search-provider"))
        addon["privileged_destination"] = str(root / "system/search-provider.ini")
        def resolver(template, addon, **extra):
            return Path(template.replace("{data_home}", str(root / "home/.local/share"))
                        .replace("{user_site}", str(root / "home/site"))).resolve()
        return project, addon, resolver

    def test_search_provider_wrappers_schema_and_desktop_entries(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project, addon, resolver = self.fixture(root)
            with mock.patch.object(gnome, "_resolve_path", side_effect=resolver), \
                 mock.patch.object(gnome.subprocess, "run", return_value=subprocess.CompletedProcess([],0)):
                record, pending = gnome._install_search_provider(addon, project, False)
                self.assertTrue(pending)
                self.assertEqual(record["privileged_files"], [])
                bin_dir = resolver(addon["wrappers"]["bin_dir"], addon)
                for binary, module in (
                    ("gnome-web-search-provider", "gnome_web_search_provider"),
                    ("gnome-web-search-provider-config", "gnome_web_search_provider.config_app"),
                    ("gnome-web-search-provider-cli", "gnome_web_search_provider.cli"),
                ):
                    wrapper = (bin_dir / binary).read_text()
                    self.assertIn(f"-m {module} ", wrapper)
                    self.assertNotIn(f"-m {module}.main ", wrapper)
                schema = root / "home/.local/share/glib-2.0/schemas/org.gnome.WebSearch.SearchProvider.gschema.xml"
                self.assertTrue(schema.is_file())
                self.assertIn(
                    str(bin_dir / "gnome-web-search-provider"),
                    (root / "home/.local/share/dbus-1/services/org.gnome.WebSearch.SearchProvider.service").read_text()
                )
                gnome._uninstall_search_provider(addon, record, False)
                self.assertFalse(schema.exists())

    def test_system_manifest_requires_approval_and_verified_ownership(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project, addon, resolver = self.fixture(root)
            def fake_command(args, **kwargs):
                if args[:2] == ["pkexec", "install"]:
                    target = Path(args[-1])
                    target.parent.mkdir(parents=True)
                    shutil.copy2(args[-2],target)
                elif args[:2] == ["pkexec", "rm"]:
                    Path(args[-1]).unlink()
                return subprocess.CompletedProcess(args,0)
            with mock.patch.object(gnome, "_resolve_path", side_effect=resolver), \
                 mock.patch.object(gnome.subprocess, "run", side_effect=fake_command):
                record, pending = gnome._install_search_provider(addon, project, True)
                self.assertFalse(pending)
                self.assertEqual(record["privileged_files"], [addon["privileged_destination"]])
                self.assertIn(addon["privileged_destination"], record["privileged_hashes"])
                with self.assertRaisesRegex(RuntimeError, "approval"):
                    gnome._uninstall_search_provider(addon, record, False)
                self.assertTrue(Path(addon["privileged_destination"]).exists())
                gnome._uninstall_search_provider(addon, record, True)
                self.assertFalse(Path(addon["privileged_destination"]).exists())


if __name__ == "__main__":
    unittest.main()
