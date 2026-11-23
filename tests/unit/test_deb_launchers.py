"""Application, icon and Desktop Entry relocation fixtures."""

import configparser
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from deb_desktop import decode, exec_arg, exec_tokens, resolve_command
from deb_launchers import prepare_launchers


class DebLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "payload"
        self.root.mkdir()
        self.final = self.base / 'installed space %f "quote" \\ $cash `tick` apostrophe\''

    def put(self, name, text="#!/bin/sh\nprintf '%s\\n' \"$@\"\n", executable=True):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755 if executable else 0o644)
        return path

    def desktop(self, name="example", executable="/opt/My App/main", extra=""):
        return self.put(f"usr/share/applications/{name}.desktop",
                        "[Desktop Entry]\nType=Application\nName=Example\nName[pt_BR]=Exemplo\n"
                        f"Exec={exec_arg(executable, literal=True)} --open %U\n"
                        "Icon=example\nTerminal=false\nCategories=Utility;\n"
                        "DBusActivatable=true\n" + extra, executable=False)

    def parse(self, contents):
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str
        parser.read_string(contents)
        return parser

    def validate(self, launchers):
        if not shutil.which("desktop-file-validate"):
            return
        for name, contents in launchers.items():
            path = self.base / name
            path.write_text(contents)
            result = subprocess.run(["desktop-file-validate", str(path)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_authoritative_metadata_actions_icon_and_working_directory(self):
        self.put("opt/My App/main")
        self.put("opt/My App/helper")
        self.put("usr/share/icons/hicolor/scalable/apps/example.svg", "<svg/>", False)
        self.desktop(extra="Path=/opt/My App\nActions=Edit;\nMimeType=text/plain;\n"
                           "[Desktop Action Edit]\nName=Edit\nExec=\"/opt/My App/main\" --edit %f\n")
        launchers = prepare_launchers(self.root, self.final, "example-app")
        self.assertEqual(len(launchers), 1)
        parser = self.parse(next(iter(launchers.values())))
        entry = parser["Desktop Entry"]
        self.assertEqual(entry["Name[pt_BR]"], "Exemplo")
        self.assertEqual(entry["DBusActivatable"], "false")
        self.assertEqual(decode(entry["Path"]), str(self.final / "opt/My App"))
        self.assertEqual(decode(entry["Icon"]), str(self.final / "usr/share/icons/hicolor/scalable/apps/example.svg"))
        self.assertTrue(entry["Exec"].endswith("--open %U"))
        self.assertTrue(parser["Desktop Action Edit"]["Exec"].endswith("--edit %f"))
        self.validate(launchers)
        self.root.rename(self.final)
        wrapper = Path(decode(entry["TryExec"]))
        result = subprocess.run([str(wrapper), "argument with spaces", "$(not-a-command)", "%f"],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["argument with spaces", "$(not-a-command)", "%f"])

    def test_all_public_executables_and_internal_helper_filter(self):
        first = self.put("usr/bin/alpha")
        self.put("usr/bin/beta")
        self.put("opt/app/chrome-sandbox")
        self.put("opt/app/chrome_crashpad_handler")
        self.put("opt/app/uninstall.sh")
        self.put("usr/lib/example-app/libwidget.so")
        (first.parent / "alias").symlink_to("alpha")
        self.put("usr/share/pixmaps/alpha.png", "png", False)
        self.put("usr/share/pixmaps/unrelated.png", "png", False)
        launchers = prepare_launchers(self.root, self.final, "example-app")
        self.assertEqual(len(launchers), 2)
        entries = [self.parse(text)["Desktop Entry"] for text in launchers.values()]
        self.assertTrue(all(entry["Terminal"] == "true" for entry in entries))
        beta = next(entry for entry in entries if entry["Name"] == "beta")
        self.assertEqual(beta["Icon"], "application-x-executable")
        alpha = next(entry for entry in entries if entry["Name"] == "alpha")
        self.assertTrue(decode(alpha["Icon"]).endswith("/usr/share/pixmaps/alpha.png"))
        self.validate(launchers)

    def test_multiple_packaged_apps_env_and_absolute_icon(self):
        self.put("usr/bin/alpha")
        self.put("usr/bin/beta")
        self.put("opt/beta/beta.png", "png", False)
        self.desktop("alpha", "alpha")
        path = self.desktop("beta", "beta")
        path.write_text(path.read_text().replace("Exec=beta", "Exec=env MODE=safe beta")
                        .replace("Icon=example", "Icon=/opt/beta/beta.png"))
        launchers = prepare_launchers(self.root, self.final, "example-app")
        self.assertEqual(len(launchers), 2)
        entries = [self.parse(text)["Desktop Entry"] for text in launchers.values()]
        self.assertTrue(any(entry["Exec"].startswith("/usr/bin/env MODE=safe ") for entry in entries))
        self.assertTrue(any(decode(entry["Icon"]).endswith("/opt/beta/beta.png") for entry in entries))
        self.validate(launchers)

    def test_standard_desktop_metadata_takes_precedence_over_opt_copy(self):
        self.put("usr/bin/example")
        path = self.desktop("example", "example")
        self.put("opt/example/example.desktop", path.read_text(), False)
        self.assertEqual(len(prepare_launchers(self.root, self.final, "example-app")), 1)

    def test_no_candidate_missing_executable_and_ambiguous_command(self):
        with self.assertRaisesRegex(ValueError, "No safe application"):
            prepare_launchers(self.root, self.final, "example-app")
        path = self.desktop(executable="missing")
        with self.assertRaisesRegex(ValueError, "No packaged executable"):
            prepare_launchers(self.root, self.final, "example-app")
        path.unlink()
        self.put("usr/bin/example")
        self.put("opt/example/example")
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            resolve_command(self.root, "example")

    def test_exec_double_escaping_and_field_codes_round_trip(self):
        values = ["normal", "a space", 'a"quote', "back\\slash", "$cash", "`tick`", "a'b", "100%file"]
        for value in values:
            with self.subTest(value=value):
                encoded = exec_arg(value, literal=True)
                self.assertEqual(exec_tokens(encoded), [value.replace("%", "%%")])
        self.assertEqual(exec_tokens("app %f %F %u %U %i %c %k %%")[-1], "%%")
        with self.assertRaises(ValueError):
            exec_tokens('"not closed')
        with self.assertRaises(ValueError):
            exec_arg("bad space %U")


if __name__ == "__main__":
    unittest.main()
