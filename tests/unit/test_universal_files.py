"""Headless file operations: rename, folders, symlinks and Base64."""

from __future__ import annotations

import base64
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path

from universal_support import run

from core.errors import (
    ConfirmationRequired,
    UnsupportedSelection,
)
from core.ops.files import friendly_name


class FriendlyNameTest(unittest.TestCase):
    def test_accents_spaces_and_symbols(self):
        self.assertEqual("acao-teste-1.txt", friendly_name("Ação (Teste) #1.TXT"))

    def test_already_friendly_is_unchanged(self):
        self.assertEqual("simple-file.txt", friendly_name("simple-file.txt"))

    def test_combining_marks_are_removed(self):
        self.assertEqual("e-a-u.txt", friendly_name("E\u0301 A\u0300 U\u0302.txt"))


class FileActionsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_friendly_rename(self):
        source = self.root / "Ação (Teste) #1.TXT"
        source.write_text("x", encoding="utf-8")
        result = run("file-tools", "friendly-rename", [source])
        target = self.root / "acao-teste-1.txt"
        self.assertTrue(target.exists())
        self.assertFalse(source.exists())
        self.assertIn(f"{source} -> {target}", result.changed)

    def test_friendly_rename_never_overwrites(self):
        source = self.root / "Ação.txt"
        source.write_text("source", encoding="utf-8")
        occupied = self.root / "acao.txt"
        occupied.write_text("keep", encoding="utf-8")
        result = run("file-tools", "friendly-rename", [source])
        self.assertEqual("keep", occupied.read_text(encoding="utf-8"))
        renamed = self.root / "acao-1.txt"
        self.assertTrue(renamed.exists())
        self.assertIn(f"{source} -> {renamed}", result.changed)

    def test_friendly_rename_dry_run_changes_nothing(self):
        source = self.root / "Ação.txt"
        source.write_text("x", encoding="utf-8")
        result = run("file-tools", "friendly-rename", [source], dry_run=True)
        self.assertTrue(source.exists())
        self.assertFalse((self.root / "acao.txt").exists())
        self.assertTrue(result.dry_run)

    def test_enumerate_rename_uses_start_offset(self):
        first = self.root / "a.txt"
        second = self.root / "b.txt"
        first.write_text("a", encoding="utf-8")
        second.write_text("b", encoding="utf-8")
        result = run(
            "file-tools",
            "enumerate-rename",
            [first, second],
            {"pattern": "item (#).txt", "start": 7},
        )
        self.assertTrue((self.root / "item (7).txt").exists())
        self.assertTrue((self.root / "item (8).txt").exists())
        self.assertEqual(2, len(result.changed))

    def test_enumerate_rename_requires_hash(self):
        source = self.root / "a.txt"
        source.write_text("a", encoding="utf-8")
        with self.assertRaises(UnsupportedSelection):
            run("file-tools", "enumerate-rename", [source], {"pattern": "fixed.txt"})

    def test_timestamp_folder(self):
        result = run("file-tools", "timestamp-folder", [self.root])
        expected = self.root / date.today().strftime("%Y/%m/%d")
        self.assertTrue(expected.is_dir())
        self.assertEqual([str(expected)], result.changed)

    def test_symlink_creates_relative_target(self):
        source = self.root / "source.txt"
        source.write_text("x", encoding="utf-8")
        destination = self.root / "links"
        destination.mkdir()
        result = run(
            "file-tools",
            "symlink",
            [source],
            {"destination": str(destination), "name": "shortcut.txt"},
        )
        link = destination / "shortcut.txt"
        self.assertTrue(link.is_symlink())
        self.assertEqual(source, link.resolve())
        self.assertEqual([f"{link} -> {source}"], result.changed)

    def test_symlink_rejects_path_traversal_in_name(self):
        source = self.root / "source.txt"
        source.write_text("x", encoding="utf-8")
        with self.assertRaises(UnsupportedSelection):
            run(
                "file-tools",
                "symlink",
                [source],
                {"destination": str(self.root), "name": "../escape.txt"},
            )

    def test_base64_outputs_data_uri(self):
        source = self.root / "hello.txt"
        source.write_bytes(b"hello")
        result = run("file-tools", "base64", [source])
        encoded = base64.b64encode(b"hello").decode("ascii")
        self.assertEqual(f"data:text/plain;base64,{encoded}", result.output)

    def test_base64_ignores_folders(self):
        source = self.root / "hello.txt"
        source.write_bytes(b"hello")
        result = run("file-tools", "base64", [self.root, source])
        self.assertNotIn(str(self.root), result.changed)
        self.assertEqual([str(source)], result.changed)


class CleanEmptyTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_requires_confirmation(self):
        with self.assertRaises(ConfirmationRequired):
            run("file-tools", "clean-empty", [self.root])

    def test_dry_run_reports_without_deleting(self):
        nested = self.root / "a" / "b" / "c"
        nested.mkdir(parents=True)
        result = run("file-tools", "clean-empty", [self.root], dry_run=True)
        self.assertTrue(nested.is_dir())
        self.assertIn(str(nested), result.changed)
        self.assertIn(str(self.root / "a" / "b"), result.changed)

    def test_deletes_nested_empty_directories_only(self):
        empty = self.root / "empty"
        empty.mkdir()
        nested = self.root / "outer" / "inner"
        nested.mkdir(parents=True)
        kept = self.root / "kept"
        kept.mkdir()
        (kept / "file.txt").write_text("x", encoding="utf-8")
        result = run("file-tools", "clean-empty", [self.root], confirmed=True)
        self.assertFalse(empty.exists())
        self.assertFalse((self.root / "outer").exists())
        self.assertTrue(kept.exists())
        self.assertTrue((kept / "file.txt").exists())
        self.assertTrue(self.root.exists())
        self.assertGreaterEqual(len(result.changed), 3)


class MoveAndSymlinkTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.source_dir = self.root / "source"
        self.source_dir.mkdir()
        self.destination = self.root / "destination"
        self.destination.mkdir()

    def test_requires_confirmation(self):
        source = self.source_dir / "a.txt"
        source.write_text("x", encoding="utf-8")
        with self.assertRaises(ConfirmationRequired):
            run(
                "move-and-symlink",
                "move-and-symlink",
                [source],
                {"destination": str(self.destination)},
            )
        self.assertTrue(source.exists())

    def test_moves_and_leaves_symlink(self):
        source = self.source_dir / "a.txt"
        source.write_text("payload", encoding="utf-8")
        run(
            "move-and-symlink",
            "move-and-symlink",
            [source],
            {"destination": str(self.destination)},
            confirmed=True,
        )
        moved = self.destination / "a.txt"
        self.assertTrue(moved.exists())
        self.assertEqual("payload", moved.read_text(encoding="utf-8"))
        self.assertTrue(source.is_symlink())
        self.assertEqual(moved.resolve(), source.resolve())

    def test_dry_run_plans_without_touching_files(self):
        source = self.source_dir / "a.txt"
        source.write_text("payload", encoding="utf-8")
        result = run(
            "move-and-symlink",
            "move-and-symlink",
            [source],
            {"destination": str(self.destination)},
            dry_run=True,
        )
        self.assertTrue(source.is_file())
        self.assertFalse(source.is_symlink())
        self.assertFalse((self.destination / "a.txt").exists())
        self.assertTrue(result.changed)

    def test_rejects_destination_inside_source_folder(self):
        folder = self.source_dir / "folder"
        folder.mkdir()
        inside = folder / "inside"
        inside.mkdir()
        with self.assertRaises(UnsupportedSelection):
            run(
                "move-and-symlink",
                "move-and-symlink",
                [folder],
                {"destination": str(inside)},
                confirmed=True,
            )

    def test_rejects_destination_equal_to_source_parent(self):
        source = self.source_dir / "a.txt"
        source.write_text("x", encoding="utf-8")
        with self.assertRaises(UnsupportedSelection):
            run(
                "move-and-symlink",
                "move-and-symlink",
                [source],
                {"destination": str(self.source_dir)},
                confirmed=True,
            )

    def test_relative_link_option(self):
        source = self.source_dir / "a.txt"
        source.write_text("x", encoding="utf-8")
        run(
            "move-and-symlink",
            "move-and-symlink",
            [source],
            {"destination": str(self.destination), "relative": True},
            confirmed=True,
        )
        self.assertTrue(source.is_symlink())
        self.assertFalse(os.path.isabs(os.readlink(source)))


if __name__ == "__main__":
    unittest.main()
