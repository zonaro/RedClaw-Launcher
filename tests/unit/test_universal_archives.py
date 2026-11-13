"""Archive listing and safe extraction tests."""

from __future__ import annotations

import shutil
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

from universal_support import run

from core.errors import InvalidArgument, OperationFailed
from core.ops.archives import _safe_target


def _zip(path: Path, entries: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, payload in entries.items():
            archive.writestr(name, payload)
    return path


def _tar(path: Path, entries: list[tuple[str, bytes | None, str]], mode="w:gz") -> Path:
    with tarfile.open(path, mode) as archive:
        for name, payload, kind in entries:
            info = tarfile.TarInfo(name)
            if kind == "symlink":
                info.type = tarfile.SYMTYPE
                info.linkname = payload.decode() if payload else ""
                archive.addfile(info)
            elif kind == "dir":
                info.type = tarfile.DIRTYPE
                archive.addfile(info)
            else:
                import io

                data = payload or b""
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
    return path


class ArchiveSafetyTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_safe_target_accepts_relative_entries(self):
        target = _safe_target(self.root, "folder/file.txt")
        self.assertEqual(self.root / "folder" / "file.txt", target)

    def test_safe_target_rejects_absolute_paths(self):
        for name in ("/etc/passwd", "\\windows\\system32"):
            with self.subTest(name=name):
                with self.assertRaises(OperationFailed):
                    _safe_target(self.root, name)

    def test_safe_target_rejects_traversal(self):
        for name in ("../evil.txt", "folder/../../evil.txt", "folder/../evil.txt"):
            with self.subTest(name=name):
                with self.assertRaises(OperationFailed):
                    _safe_target(self.root, name)

    def test_zip_slip_is_rejected(self):
        archive = _zip(self.root / "evil.zip", {"../evil.txt": b"owned"})
        with self.assertRaises(OperationFailed):
            run("extract-here", "extract", [archive])
        self.assertFalse((self.root / "evil.txt").exists())
        self.assertFalse((self.root.parent / "evil.txt").exists())

    def test_zip_absolute_entry_is_rejected(self):
        archive = _zip(self.root / "evil.zip", {"/tmp/evil.txt": b"owned"})
        with self.assertRaises(OperationFailed):
            run("extract-here", "extract", [archive])

    def test_tar_traversal_is_rejected(self):
        archive = _tar(self.root / "evil.tar.gz", [("../evil.txt", b"owned", "file")])
        with self.assertRaises(OperationFailed):
            run("extract-here", "extract", [archive])
        self.assertFalse((self.root / "evil.txt").exists())

    def test_tar_symlink_escape_is_rejected(self):
        archive = _tar(
            self.root / "evil.tar.gz",
            [("link", b"../../etc/passwd", "symlink")],
        )
        with self.assertRaises(OperationFailed):
            run("extract-here", "extract", [archive])

    def test_unknown_archive_format_is_rejected(self):
        source = self.root / "file.unknown"
        source.write_bytes(b"x")
        with self.assertRaises(InvalidArgument):
            run("extract-here", "extract", [source])


class ArchiveOperationsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_list_zip(self):
        archive = _zip(
            self.root / "bundle.zip",
            {"a.txt": b"a", "folder/b.txt": b"b"},
        )
        result = run("archive-browser", "list", [archive])
        self.assertIn("a.txt", result.output)
        self.assertIn("folder/b.txt", result.output)

    def test_extract_zip_to_default_folder(self):
        archive = _zip(self.root / "bundle.zip", {"a.txt": b"alpha", "folder/b.txt": b"beta"})
        result = run("extract-here", "extract", [archive])
        destination = self.root / "bundle"
        self.assertEqual([str(destination)], result.changed)
        self.assertEqual(b"alpha", (destination / "a.txt").read_bytes())
        self.assertEqual(b"beta", (destination / "folder" / "b.txt").read_bytes())

    def test_extract_zip_to_custom_destination(self):
        archive = _zip(self.root / "bundle.zip", {"a.txt": b"alpha"})
        destination = self.root / "custom"
        run("extract-here", "extract", [archive], {"destination": str(destination)})
        self.assertEqual(b"alpha", (destination / "a.txt").read_bytes())

    def test_existing_destination_gets_unique_suffix(self):
        archive = _zip(self.root / "bundle.zip", {"a.txt": b"alpha"})
        occupied = self.root / "bundle"
        occupied.mkdir()
        (occupied / "keep.txt").write_text("keep", encoding="utf-8")
        result = run("extract-here", "extract", [archive])
        self.assertEqual([str(self.root / "bundle-1")], result.changed)
        self.assertEqual("keep", (occupied / "keep.txt").read_text(encoding="utf-8"))

    def test_overwrite_merges_into_existing_folder(self):
        archive = _zip(self.root / "bundle.zip", {"a.txt": b"new"})
        destination = self.root / "bundle"
        destination.mkdir()
        (destination / "a.txt").write_text("old", encoding="utf-8")
        run(
            "extract-here",
            "extract",
            [archive],
            {"destination": str(destination), "overwrite": True},
        )
        self.assertEqual(b"new", (destination / "a.txt").read_bytes())

    def test_without_overwrite_existing_file_is_kept(self):
        archive = _zip(self.root / "bundle.zip", {"a.txt": b"new"})
        destination = self.root / "bundle"
        destination.mkdir()
        (destination / "a.txt").write_text("old", encoding="utf-8")
        run("extract-here", "extract", [archive], {"destination": str(destination)})
        self.assertEqual("old", (destination / "a.txt").read_text(encoding="utf-8"))

    def test_extract_tar_gz(self):
        archive = _tar(
            self.root / "bundle.tar.gz",
            [("a.txt", b"alpha", "file"), ("folder", None, "dir"), ("folder/b.txt", b"beta", "file")],
        )
        result = run("extract-here", "extract", [archive])
        destination = self.root / "bundle"
        self.assertEqual([str(destination)], result.changed)
        self.assertEqual(b"beta", (destination / "folder" / "b.txt").read_bytes())

    def test_dry_run_does_not_extract(self):
        archive = _zip(self.root / "bundle.zip", {"a.txt": b"alpha"})
        result = run("extract-here", "extract", [archive], dry_run=True)
        self.assertFalse((self.root / "bundle").exists())
        self.assertEqual([str(self.root / "bundle")], result.changed)

    @unittest.skipUnless(shutil.which("7z"), "7z is not installed")
    def test_list_and_extract_7z(self):
        payload = self.root / "payload"
        payload.mkdir()
        (payload / "a.txt").write_text("alpha", encoding="utf-8")
        archive = self.root / "bundle.7z"
        subprocess.run(
            [shutil.which("7z"), "a", str(archive), "a.txt"],
            cwd=payload,
            check=True,
            capture_output=True,
        )
        listed = run("archive-browser", "list", [archive])
        self.assertIn("a.txt", listed.output)
        result = run("extract-here", "extract", [archive])
        self.assertTrue((self.root / "bundle" / "a.txt").exists())
        self.assertEqual([str(self.root / "bundle")], result.changed)


if __name__ == "__main__":
    unittest.main()
