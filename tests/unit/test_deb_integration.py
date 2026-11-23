"""Mechanical GUI routing, selective payload and manager-catalog coverage."""

import ast
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from deb_install import install_user
from deb_package import package_info
from deb_fixtures import file, make_deb

HELPERS = {"deb_package.py", "deb_extract.py", "deb_install.py", "deb_desktop.py",
           "deb_icons.py", "deb_launchers.py"}


def gui_namespace():
    """Load business methods without constructing a GTK window or faking GUI QA."""
    tree = ast.parse((ROOT / "deb-installer.py").read_text())
    nodes = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef))
             and node.name in ("_check_deps", "_pkg_info", "DebInstallerWindow")]
    namespace = {"os": os, "subprocess": subprocess, "package_info": package_info,
                 "install_user": install_user, "Adw": SimpleNamespace(Window=object),
                 "GLib": SimpleNamespace(idle_add=lambda fn, *args: fn(*args)),
                 "T": {"portable_info": "User-local install; no Debian dependency resolution."}}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "deb-installer.py", "exec"), namespace)
    return namespace


class DebIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)

    def test_gui_uses_fallback_without_starting_pkexec(self):
        namespace = gui_namespace()
        window = namespace["DebInstallerWindow"].__new__(namespace["DebInstallerWindow"])
        window._native_command = None
        window._deb_path = "example.deb"
        window._cancelled = False
        window._append_text = mock.Mock()
        window._on_done = mock.Mock()
        with mock.patch.dict(namespace, {"install_user": mock.Mock(return_value=self.base)}), \
                mock.patch.object(subprocess, "Popen") as popen:
            window._run_install()
            popen.assert_not_called()
            namespace["install_user"].assert_called_once()
            window._on_done.assert_called_once_with(True, False)

    def test_gui_cancellation_waits_for_worker_rollback(self):
        namespace = gui_namespace()
        window = namespace["DebInstallerWindow"].__new__(namespace["DebInstallerWindow"])
        window._cancelled = False
        window._done = False
        window._running = True
        window._process = None
        window._on_done = mock.Mock()
        window._on_cancel(None)
        self.assertTrue(window._cancelled)
        window._on_done.assert_not_called()
        window._native_command = None
        window._deb_path = "example.deb"
        window._append_text = mock.Mock()
        with mock.patch.dict(namespace, {"install_user": mock.Mock(side_effect=InterruptedError)}):
            window._run_install()
        window._on_done.assert_called_once_with(False, True)

    def test_gui_native_route_preserves_argument_vector(self):
        namespace = gui_namespace()
        window = namespace["DebInstallerWindow"].__new__(namespace["DebInstallerWindow"])
        window._native_command = ["pkexec", "/usr/bin/apt", "install", "-y", "/space name/pkg.deb"]
        window._cancelled = False
        window._append_text = mock.Mock()
        window._on_done = mock.Mock()
        process = mock.MagicMock()
        process.__enter__.return_value = process
        process.stdout = ["native log\n"]
        process.wait.return_value = 0
        with mock.patch.object(subprocess, "Popen", return_value=process) as popen:
            window._run_install()
        self.assertEqual(popen.call_args.args[0], window._native_command)
        self.assertNotIn("shell", popen.call_args.kwargs)
        window._on_done.assert_called_once_with(True, False)

    def test_dependency_simulation_excludes_control_package_not_filename(self):
        deb = make_deb(self.base / "renamed.deb", [file("usr/bin/app")])
        namespace = gui_namespace()
        output = b"Inst example-app (1.2.3 local)\nInst dependency (2.0 repo)\n"
        with mock.patch.object(subprocess, "check_output", return_value=output) as check:
            self.assertEqual(namespace["_check_deps"](str(deb), "/native/apt-get"), ["dependency (2.0"])
        self.assertEqual(check.call_args.args[0][0], "/native/apt-get")
        error = subprocess.CalledProcessError(1, "apt", output=b"invalid package")
        with mock.patch.object(subprocess, "check_output", side_effect=error):
            self.assertIsNone(namespace["_check_deps"](str(deb), "/native/apt-get"))

    def test_selective_install_contains_importable_helpers(self):
        home, binaries = self.base / "home", self.base / "bin"
        home.mkdir()
        binaries.mkdir()
        for name in ("sudo", "nautilus"):
            stub = binaries / name
            stub.write_text("#!/bin/sh\nexit 0\n")
            stub.chmod(0o755)
        for name in ("git", "curl", "wget"):
            stub = binaries / name
            stub.write_text("#!/bin/sh\nexit 98\n")
            stub.chmod(0o755)
        env = {**os.environ, "HOME": str(home), "PATH": f"{binaries}:{os.environ['PATH']}",
               "XDG_DATA_HOME": str(home / ".local/share"), "XDG_CONFIG_HOME": str(home / ".config"),
               "XDG_CACHE_HOME": str(home / ".cache"), "OPENCODE_NO_SESSION_ENV": "1"}
        result = subprocess.run(["bash", str(ROOT / "install.sh"), "--only", "deb-installer",
                                 "--yes", "--no-optional"], env=env, cwd=self.base,
                                text=True, capture_output=True, timeout=40)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        destination = home / ".local/share/nautilus-python/extensions"
        self.assertTrue(HELPERS <= {path.name for path in destination.iterdir()})
        check = subprocess.run([sys.executable, "-c", "import deb_install, deb_package, deb_launchers"],
                               env={**env, "PYTHONPATH": str(destination)}, cwd=self.base,
                               text=True, capture_output=True, timeout=10)
        self.assertEqual(check.returncode, 0, check.stderr)

    def test_catalog_and_debian_payload_are_complete_and_not_distro_restricted(self):
        catalog = json.loads((ROOT / "backend/catalog.json").read_text())
        entry = next(item for item in catalog["extensions"] if item["id"] == "deb-installer")
        self.assertTrue(HELPERS <= set(entry["files"]))
        self.assertEqual(entry["compatibility"]["nautilus"]["recommendation"], "recommended")
        manifest = ROOT / "debian/zonaro-nautilus-deb-installer.install"
        sources = {line.split()[0] for line in manifest.read_text().splitlines() if line.strip()}
        self.assertTrue(HELPERS <= sources)
        self.assertTrue(all((ROOT / source).is_file() for source in sources))
        sys.path.insert(0, str(ROOT / "backend"))
        import engine
        with mock.patch.object(engine, "_load_state", return_value={"installed": {}}), \
                mock.patch.object(engine, "detect_file_managers", return_value=[{"id": "nautilus"}]), \
                mock.patch.object(engine, "installed_status", return_value="not_installed"):
            result = next(item for item in engine.inventory()["extensions"] if item["id"] == "deb-installer")
        self.assertEqual(result["compatibility"]["nautilus"]["recommendation"], "recommended")


if __name__ == "__main__":
    unittest.main()
