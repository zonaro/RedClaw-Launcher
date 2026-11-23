"""Offline package parsing, extraction and malicious archive regression tests."""

from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import deb_package
from deb_package import extract_package, package_info
from deb_fixtures import ar_bytes, file, link, make_deb, tar_bytes


class DebPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.deb = self.root / "renamed package.deb"
        self.destination = self.root / "destination"

    def test_metadata_and_payload_without_debian_tools(self):
        for compression in ("", "gz", "xz", "bz2", "zst"):
            with self.subTest(compression=compression):
                make_deb(self.deb, [file("./usr/bin/example", b"#!/bin/sh\nexit 0\n", 0o6755)],
                         compression=compression)
                info = package_info(self.deb)
                self.assertEqual(info["Version"], "1.2.3")
                self.assertEqual(info["Description"], "Example application\nextended description")
                destination = self.root / (compression or "plain")
                extract_package(self.deb, destination)
                self.assertEqual((destination / "usr/bin/example").read_bytes(), b"#!/bin/sh\nexit 0\n")
                self.assertEqual((destination / "usr/bin/example").stat().st_mode & 0o7777, 0o755)

    @unittest.skipUnless(shutil.which("zstd"), "zstd executable unavailable")
    def test_zstd_external_fallback_on_older_python(self):
        make_deb(self.deb, [file("usr/bin/example")], compression="zst")
        with mock.patch.dict(sys.modules, {"compression.zstd": None}):
            extract_package(self.deb, self.destination)
        self.assertTrue((self.destination / "usr/bin/example").is_file())

    def test_internal_absolute_symlink_and_forward_hardlink(self):
        make_deb(self.deb, [link("usr/bin/alias", "/opt/app/main"),
                            link("opt/app/hard", "./opt/app/main", hard=True),
                            file("opt/app/main", b"main", 0o755)])
        extract_package(self.deb, self.destination)
        alias = self.destination / "usr/bin/alias"
        self.assertEqual(alias.read_bytes(), b"main")
        self.assertFalse(alias.readlink().is_absolute())
        self.assertEqual((self.destination / "opt/app/main").stat().st_ino,
                         (self.destination / "opt/app/hard").stat().st_ino)

    def test_invalid_ar_and_control_are_rejected(self):
        bad = [b"not a deb", ar_bytes([("debian-binary", b"1.0\n")]),
               ar_bytes([("debian-binary", b"2.0\n"), ("debian-binary", b"2.0\n")])]
        make_deb(self.deb)
        bad.append(self.deb.read_bytes()[:-8])
        bad.append(ar_bytes([("debian-binary", b"2.0\n"),
                             ("control.tar.lz", b"unsupported")]))
        for data in bad:
            with self.subTest(data=data[:30]):
                self.deb.write_bytes(data)
                with self.assertRaises(ValueError):
                    package_info(self.deb)
        for name in ("../escape", "/absolute", "UPPERCASE", ""):
            with self.subTest(package=name):
                make_deb(self.deb, package=name)
                with self.assertRaises(ValueError):
                    package_info(self.deb)

    def test_no_maintainer_scripts_are_executed(self):
        marker = self.root / "executed"
        control = b"Package: example-app\nArchitecture: all\n"
        script = f"#!/bin/sh\ntouch '{marker}'\n".encode()
        self.deb.write_bytes(ar_bytes([
            ("debian-binary", b"2.0\n"),
            ("control.tar.gz", tar_bytes([file("control", control), file("postinst", script, 0o755)], "gz")),
            ("data.tar.gz", tar_bytes([file("usr/bin/app", b"app", 0o755)], "gz")),
        ]))
        extract_package(self.deb, self.destination)
        self.assertFalse(marker.exists())
        self.assertFalse((self.destination / "postinst").exists())

    def test_unsafe_payloads_are_rejected_before_writing(self):
        cases = [
            [file("../escape")], [file("/absolute")],
            [link("usr/bin/app", "../../../../escape")],
            [link("usr/bin/app", "/missing/system/file")],
            [link("a", "b"), link("b", "a")],
            [link("directory", "/usr"), file("usr/file"), file("directory/escape")],
            [link("hard", "../escape", hard=True)],
            [file("duplicate"), file("duplicate")],
            [file("parent"), file("parent/child")],
            [{"name": "fifo", "type": tarfile.FIFOTYPE}],
            [{"name": "device", "type": tarfile.CHRTYPE}],
            [file(".redclaw/bin/run")],
            [link("alias", "a/child"), link("a", "real"), file("real/child")],
        ]
        for index, entries in enumerate(cases):
            with self.subTest(index=index):
                make_deb(self.deb, entries)
                destination = self.root / f"unsafe-{index}"
                with self.assertRaises(ValueError):
                    extract_package(self.deb, destination)
                self.assertFalse(any(destination.iterdir()) if destination.exists() else False)
        self.assertFalse((self.root / "escape").exists())

    def test_architecture_cancellation_and_size_limits(self):
        make_deb(self.deb, [file("usr/bin/app")], architecture="arm64")
        with mock.patch("deb_extract.platform.machine", return_value="x86_64"):
            with self.assertRaisesRegex(ValueError, "architecture"):
                extract_package(self.deb, self.destination)
        make_deb(self.deb, [file("usr/bin/app", b"larger")])
        with self.assertRaises(InterruptedError):
            extract_package(self.deb, self.destination, cancelled=lambda: True)
        with mock.patch("deb_extract.MAX_CONTENT", 1):
            with self.assertRaisesRegex(ValueError, "limits"):
                extract_package(self.deb, self.destination)

    def test_nonempty_destination_is_preserved(self):
        make_deb(self.deb, [file("usr/bin/app")])
        self.destination.mkdir()
        sentinel = self.destination / "keep"
        sentinel.write_text("user data")
        with self.assertRaises(ValueError):
            extract_package(self.deb, self.destination)
        self.assertEqual(sentinel.read_text(), "user data")


if __name__ == "__main__":
    unittest.main()
