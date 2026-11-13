"""Selection normalisation and URI safety tests."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from universal_support import REPO_ROOT  # noqa: F401 - ensures the repo is importable

from core.errors import UnsupportedSelection, UnsupportedURI
from core.models import SelectionContext
from core.selection import (
    item_from_input,
    mimetype_matches,
    selection_from_inputs,
)


class SelectionInputTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_relative_path_is_resolved_against_cwd(self):
        context = selection_from_inputs(["sub/file.txt"], cwd=self.root)
        self.assertEqual(self.root / "sub" / "file.txt", context.paths[0])
        self.assertEqual(self.root.absolute(), context.cwd)

    def test_file_uri_with_unicode_and_spaces(self):
        target = self.root / "ação final.txt"
        target.write_text("x", encoding="utf-8")
        context = selection_from_inputs([target.as_uri()], cwd=self.root)
        self.assertEqual(target, context.paths[0])
        self.assertTrue(context.items[0].exists)

    def test_file_uri_localhost_is_accepted(self):
        target = self.root / "a.txt"
        target.write_text("x", encoding="utf-8")
        context = selection_from_inputs([f"file://localhost{target}"], cwd=self.root)
        self.assertEqual(target, context.paths[0])

    def test_file_uri_with_remote_host_is_rejected(self):
        with self.assertRaises(UnsupportedURI) as caught:
            selection_from_inputs(["file://server/share/a.txt"], cwd=self.root)
        self.assertEqual("unsupported-selection", caught.exception.code)
        self.assertIn("remote host", caught.exception.message)

    def test_remote_schemes_are_rejected(self):
        for value in (
            "https://example.com/a.txt",
            "sftp://example.com/a.txt",
            "smb://server/share/a.txt",
            "trash:///a.txt",
            "mtp://device/a.jpg",
        ):
            with self.subTest(value=value):
                with self.assertRaises(UnsupportedURI):
                    selection_from_inputs([value], cwd=self.root)

    def test_empty_input_is_rejected(self):
        with self.assertRaises(UnsupportedURI):
            selection_from_inputs([""], cwd=self.root)

    def test_duplicate_paths_are_collapsed(self):
        target = self.root / "a.txt"
        target.write_text("x", encoding="utf-8")
        context = selection_from_inputs(
            [str(target), str(target), target.as_uri()], cwd=self.root
        )
        self.assertEqual(1, len(context.items))

    def test_background_selection(self):
        context = selection_from_inputs([], cwd=self.root)
        self.assertTrue(context.background)
        self.assertEqual("background", context.kind)
        self.assertEqual((), context.paths)

    def test_missing_path_is_not_a_folder(self):
        item = item_from_input(self.root / "missing", cwd=self.root)
        self.assertFalse(item.exists)
        self.assertFalse(item.is_dir)
        self.assertIsNone(item.mime)

    def test_mime_and_kind_detection(self):
        folder = self.root / "folder"
        folder.mkdir()
        image = self.root / "photo.png"
        image.write_bytes(b"not really a png")
        context = selection_from_inputs([str(folder), str(image)], cwd=self.root)
        self.assertEqual("mixed", context.kind)
        self.assertEqual(1, len(context.files))
        self.assertEqual(1, len(context.folders))
        self.assertEqual("image/png", context.files[0].mime)

    def test_symlink_is_reported(self):
        target = self.root / "target.txt"
        target.write_text("x", encoding="utf-8")
        link = self.root / "link.txt"
        os.symlink(target, link)
        item = item_from_input(link, cwd=self.root)
        self.assertTrue(item.is_symlink)
        self.assertTrue(item.exists)


class SelectionValidationTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.file = self.root / "a.txt"
        self.file.write_text("x", encoding="utf-8")
        self.folder = self.root / "folder"
        self.folder.mkdir()
        self.context = selection_from_inputs([str(self.file), str(self.folder)], cwd=self.root)

    def test_multiple_false_rejects_two_items(self):
        with self.assertRaises(UnsupportedSelection):
            self.context.validate(
                {"files": True, "folders": True, "multiple": False, "background": False}
            )

    def test_files_only_action_rejects_folder(self):
        with self.assertRaises(UnsupportedSelection) as caught:
            self.context.validate(
                {"files": True, "folders": False, "multiple": True, "background": False}
            )
        self.assertEqual("mixed", caught.exception.details["selection"])

    def test_folders_only_action_rejects_file(self):
        with self.assertRaises(UnsupportedSelection):
            self.context.validate(
                {"files": False, "folders": True, "multiple": True, "background": False}
            )

    def test_background_action_needs_background_permission(self):
        empty = selection_from_inputs([], cwd=self.root)
        with self.assertRaises(UnsupportedSelection):
            empty.validate(
                {"files": True, "folders": True, "multiple": True, "background": False}
            )
        empty.validate({"files": False, "folders": False, "multiple": False, "background": True})

    def test_missing_paths_fail_by_default_and_can_be_tolerated(self):
        missing = selection_from_inputs([str(self.root / "gone")], cwd=self.root)
        rules = {"files": True, "folders": True, "multiple": True, "background": False}
        with self.assertRaises(UnsupportedSelection):
            missing.validate(rules)
        missing.validate(rules, strict_missing=False)

    def test_selection_to_dict(self):
        payload = self.context.to_dict()
        self.assertEqual("mixed", payload["kind"])
        self.assertFalse(payload["background"])
        self.assertEqual(2, len(payload["items"]))
        self.assertEqual(str(self.root), payload["cwd"])


class MimeMatchingTest(unittest.TestCase):
    def test_patterns(self):
        self.assertTrue(mimetype_matches("image/png", ()))
        self.assertTrue(mimetype_matches("image/png", ("*/*",)))
        self.assertTrue(mimetype_matches("image/png", ("image/*",)))
        self.assertTrue(mimetype_matches("image/png", ("image/png",)))
        self.assertFalse(mimetype_matches("image/png", ("video/*",)))
        self.assertFalse(mimetype_matches(None, ("image/*",)))

    def test_background_context_validates_with_background_rule(self):
        context = SelectionContext()
        context.validate({"background": True})


if __name__ == "__main__":
    unittest.main()
