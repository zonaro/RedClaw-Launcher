"""Local Nautilus import does not execute untrusted scripts."""
from __future__ import annotations
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import custom_nautilus


class CustomNautilusTests(unittest.TestCase):
    def test_filename_validation(self):
        for name in ("../evil.py", "nested/plugin.py", ".hidden.py", "hello.txt",
                     "extensions-manager.py/extra", "x..py"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                custom_nautilus._filename(name)
        self.assertEqual(custom_nautilus._filename("good-plugin.py"), "good-plugin.py")

    def test_no_execution_and_no_overwrite_of_unmanaged_files(self):
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(custom_nautilus, "STATE", Path(directory) / "state.json"), \
             mock.patch.object(custom_nautilus, "DEST", Path(directory) / "extensions"):
            src = Path(directory) / "good-plugin.py"
            src.write_text("raise RuntimeError('should never be executed')\n", encoding="utf-8")
            preview = custom_nautilus.plan(str(src))
            digest = hashlib.sha256(src.read_bytes()).hexdigest()
            self.assertEqual(preview["sha256"], digest)
            with self.assertRaises(ValueError):
                custom_nautilus.install(str(src), sha256=digest, confirmed=True, approve_code=False)
            target = custom_nautilus.DEST / "good-plugin.py"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"existing extension")
            with self.assertRaisesRegex(RuntimeError, "Unmanaged"):
                custom_nautilus.install(str(src), sha256=digest, confirmed=True, approve_code=True)
            target.unlink()
            result = custom_nautilus.install(str(src), sha256=digest, confirmed=True, approve_code=True)
            self.assertTrue(result["ok"])
            self.assertEqual(target.read_bytes(), src.read_bytes())
            self.assertEqual(custom_nautilus.inventory()["items"][0]["status"], "installed")
            target.write_bytes(b"modified by user")
            with self.assertRaisesRegex(RuntimeError, "modified"):
                custom_nautilus.uninstall("good-plugin.py", confirmed=True)
            self.assertEqual(custom_nautilus.inventory()["items"][0]["status"], "modified")

    def test_syntax_validation_and_sha_change(self):
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(custom_nautilus, "STATE", Path(directory) / "state.json"), \
             mock.patch.object(custom_nautilus, "DEST", Path(directory) / "extensions"):
            src = Path(directory) / "valid.py"
            src.write_text("def broken(:\n")
            with self.assertRaises(ValueError):
                custom_nautilus.plan(str(src))
            src.write_text("VALUE = 1\n")
            preview = custom_nautilus.plan(str(src))
            src.write_text("VALUE = 2\n")
            with self.assertRaisesRegex(RuntimeError, "changed"):
                custom_nautilus.install(str(src),sha256=preview["sha256"],
                    confirmed=True,approve_code=True)


if __name__ == "__main__":
    unittest.main()
