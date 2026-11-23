"""Real, isolated per-user transactions and mocked native APT routing."""

import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from deb_install import data_home, install_user, native_apt, native_install_command
from deb_fixtures import file, make_deb


class DebInstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.home = self.base / "home"
        self.home.mkdir()
        self.data = self.base / 'data space %f "quotes" \\ $cash `tick`'
        self.env = mock.patch.dict(os.environ, {"HOME": str(self.home), "XDG_DATA_HOME": str(self.data)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.deb = self.base / "renamed package.deb"
        self.logs = []

    def package(self, count=1, script=b"#!/bin/sh\nprintf '%s\\n' \"$@\"\n"):
        entries = []
        for index in range(count):
            name = "example" + str(index)
            entries += [file(f"opt/{name}/main", script, 0o755),
                        file(f"usr/share/applications/{name}.desktop",
                             ("[Desktop Entry]\nType=Application\nName=" + name + "\n"
                              f"Exec=/opt/{name}/main --menu %U\nIcon={name}\n"
                              "Terminal=false\nCategories=Utility;\nDBusActivatable=true\n").encode()),
                        file(f"usr/share/pixmaps/{name}.svg", b"<svg/>")]
        return make_deb(self.deb, entries, extra_control="Depends: libc6\n")

    def test_apt_capability_and_native_argv_are_not_distro_based(self):
        for available, expected in (({"apt": "/native/apt"}, "/native/apt"),
                                    ({"apt-get": "/native/apt-get"}, "/native/apt-get"), ({}, None)):
            with self.subTest(available=available), mock.patch("deb_install.shutil.which", side_effect=available.get):
                self.assertEqual(native_apt(), expected)
                command = native_install_command("evil name;echo.deb")
                if expected:
                    self.assertEqual(command[:4], ["pkexec", expected, "install", "-y"])
                    self.assertEqual(command[4], str(Path("evil name;echo.deb").resolve()))
                else:
                    self.assertIsNone(command)

    def test_xdg_defaults_relative_and_empty_values(self):
        self.assertEqual(data_home(), self.data)
        for value in ("", "relative/data", "~/data"):
            with mock.patch.dict(os.environ, {"XDG_DATA_HOME": value}):
                self.assertEqual(data_home(), self.home / ".local/share")

    def test_real_fallback_emits_all_apps_icons_and_runnable_wrappers(self):
        self.package(count=2)
        with mock.patch("deb_install.shutil.which", return_value=None):
            final = install_user(self.deb, log=self.logs.append)
        self.assertEqual(final, self.data / "redclaw-file-tools/deb/example-app")
        desktops = list((self.data / "applications").glob("*.desktop"))
        self.assertEqual(len(desktops), 2)
        wrappers = list((final / ".redclaw/bin").iterdir())
        self.assertEqual(len(wrappers), 2)
        for wrapper in wrappers:
            result = subprocess.run([str(wrapper), "hello world"], capture_output=True, text=True)
            self.assertEqual((result.returncode, result.stdout), (0, "hello world\n"), result.stderr)
        self.assertIn("not resolved", "".join(self.logs))
        self.assertFalse(list(final.parent.glob(".install-*")))

    def test_gio_launches_emitted_desktop_with_special_prefix_and_correct_arguments(self):
        try:
            import gi
            from gi.repository import Gio
            getattr(Gio, "DesktopAppInfo")
        except (ImportError, AttributeError):
            self.skipTest("Gio.DesktopAppInfo is unavailable")
        marker = self.base / "menu launch result"
        script = ("#!/bin/sh\nprintf '%s\\n' \"$@\" > " + shlex.quote(str(marker)) + "\n").encode()
        self.package(script=script)
        install_user(self.deb, log=self.logs.append)
        desktop = next((self.data / "applications").glob("*.desktop"))
        # New process avoids GLib's cached XDG paths; never registers in the real user menu.
        code = ("from gi.repository import Gio; import sys; "
                "app=Gio.DesktopAppInfo.new_from_filename(sys.argv[1]); "
                "assert app is not None, 'invalid desktop'; "
                "assert app.launch([], None), 'launch failed'")
        result = subprocess.run([sys.executable, "-c", code, str(desktop)],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        deadline = time.monotonic() + 3
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(marker.exists(), result.stderr)
        self.assertEqual(marker.read_text(), "--menu\n")

    def test_collision_and_symlink_are_not_overwritten(self):
        self.package()
        final = install_user(self.deb, log=self.logs.append)
        sentinel = final / "user-data"
        sentinel.write_text("preserve me")
        with self.assertRaises(FileExistsError):
            install_user(self.deb, log=self.logs.append)
        self.assertEqual(sentinel.read_text(), "preserve me")

    def test_existing_desktop_rolls_back_new_payload(self):
        self.package()
        from deb_launchers import prepare_launchers
        # Discover deterministic names without publishing them.
        from deb_package import extract_package
        stage = self.base / "inspect"
        extract_package(self.deb, stage)
        final = self.data / "redclaw-file-tools/deb/example-app"
        name = next(iter(prepare_launchers(stage, final, "example-app")))
        applications = self.data / "applications"
        applications.mkdir(parents=True)
        existing = applications / name
        existing.symlink_to(self.base / "nonexistent-user-file")
        with self.assertRaises(FileExistsError):
            install_user(self.deb, log=self.logs.append)
        self.assertTrue(existing.is_symlink())
        self.assertFalse(final.exists())
        self.assertFalse(list(final.parent.glob(".install-*")))

    def test_cancellation_after_publication_rolls_back_everything(self):
        self.package(count=2)
        cancelled = False

        def log(text):
            nonlocal cancelled
            if text.startswith("Registered application:"):
                cancelled = True

        with self.assertRaises(InterruptedError):
            install_user(self.deb, log=log, cancelled=lambda: cancelled)
        self.assertFalse((self.data / "redclaw-file-tools/deb/example-app").exists())
        self.assertFalse(list((self.data / "applications").glob("*.desktop")))

    def test_failed_second_desktop_write_rolls_back(self):
        self.package(count=2)
        original = Path.open
        writes = 0

        def fail_second(path, mode="r", *args, **kwargs):
            nonlocal writes
            if mode == "x" and path.suffix == ".desktop":
                writes += 1
                if writes == 2:
                    raise OSError("Simulated full disk")
            return original(path, mode, *args, **kwargs)

        with mock.patch.object(Path, "open", fail_second):
            with self.assertRaisesRegex(OSError, "full disk"):
                install_user(self.deb, log=self.logs.append)
        self.assertFalse((self.data / "redclaw-file-tools/deb/example-app").exists())
        self.assertFalse(list((self.data / "applications").glob("*.desktop")))

    def test_no_application_fails_without_leaving_an_installation(self):
        make_deb(self.deb, [file("usr/share/doc/example/readme")])
        with self.assertRaisesRegex(ValueError, "No safe application"):
            install_user(self.deb, log=self.logs.append)
        parent = self.data / "redclaw-file-tools/deb"
        self.assertEqual(list(parent.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
