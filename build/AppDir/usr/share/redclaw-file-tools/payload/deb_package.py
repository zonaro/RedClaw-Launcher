"""Read Debian package metadata without APT, dpkg or executing package code."""

from contextlib import contextmanager
import io
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile


MAX_CONTENT = 8 * 1024**3
MAX_CONTROL = 16 * 1024**2
PACKAGE_NAME = re.compile(r"[a-z0-9][a-z0-9+.-]*\Z")


def _check_cancel(cancelled):
    if cancelled():
        raise InterruptedError("Installation cancelled.")


def _members(path):
    members = {}
    with open(path, "rb") as source:
        size = source.seek(0, 2)
        source.seek(0)
        if source.read(8) != b"!<arch>\n":
            raise ValueError("Not a Debian ar archive.")
        while source.tell() < size:
            header = source.read(60)
            if len(header) != 60 or header[58:] != b"`\n":
                raise ValueError("Truncated or invalid Debian archive header.")
            try:
                name = header[:16].decode("ascii").strip().rstrip("/")
                length = int(header[48:58].decode("ascii").strip())
            except (UnicodeError, ValueError) as exc:
                raise ValueError("Invalid Debian archive member.") from exc
            offset = source.tell()
            if not name or name in members or length < 0 or offset + length + length % 2 > size:
                raise ValueError("Duplicate or truncated Debian archive member.")
            members[name] = (offset, length)
            if len(members) > 128:
                raise ValueError("Too many Debian archive members.")
            source.seek(length + length % 2, 1)
        version = members.get("debian-binary")
        if not version or version[1] != 4:
            raise ValueError("Missing Debian archive version.")
        source.seek(version[0])
        if source.read(4) != b"2.0\n":
            raise ValueError("Unsupported Debian archive version.")
    return members


def _member(path, prefix):
    members = _members(path)
    supported = ("", ".gz", ".xz", ".bz2", ".zst")
    candidates = [name for name in members if name == prefix or name.startswith(prefix + ".")]
    if len(candidates) != 1 or candidates[0][len(prefix):] not in supported:
        raise ValueError(f"Missing, ambiguous or unsupported {prefix} member.")
    name = candidates[0]
    return name, members[name]


def _copy(source, target, limit, cancelled):
    total = 0
    while True:
        _check_cancel(cancelled)
        chunk = source.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise ValueError("Debian archive exceeds the extraction size limit.")
        target.write(chunk)


def _unzstd(source, target, limit, cancelled):
    try:
        from compression.zstd import ZstdFile
    except ImportError:
        command = shutil.which("zstd")
        if not command:
            raise ValueError("This package uses zstd; install zstd or use Python 3.14+.")
        with tempfile.TemporaryFile() as errors:
            process = subprocess.Popen([command, "-d", "-q", "-c"], stdin=source,
                                       stdout=target, stderr=errors)
            try:
                while True:
                    _check_cancel(cancelled)
                    if os.fstat(target.fileno()).st_size > limit:
                        raise ValueError("Debian archive exceeds the extraction size limit.")
                    try:
                        rc = process.wait(timeout=0.1)
                        break
                    except subprocess.TimeoutExpired:
                        continue
                if rc:
                    raise ValueError("Could not decompress the package's zstd member.")
                if os.fstat(target.fileno()).st_size > limit:
                    raise ValueError("Debian archive exceeds the extraction size limit.")
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait()
    else:
        with ZstdFile(source, "rb") as stream:
            _copy(stream, target, limit, cancelled)


@contextmanager
def package_tar(path, prefix, cancelled=lambda: False):
    name, (offset, length) = _member(path, prefix)
    limit = MAX_CONTROL if prefix == "control.tar" else MAX_CONTENT
    if length > limit:
        raise ValueError("Debian archive member is too large.")
    with tempfile.TemporaryFile() as compressed:
        with open(path, "rb") as source:
            source.seek(offset)
            remaining = length
            while remaining:
                _check_cancel(cancelled)
                data = source.read(min(remaining, 1024 * 1024))
                if not data:
                    raise ValueError("Truncated Debian archive member.")
                compressed.write(data)
                remaining -= len(data)
        compressed.seek(0)
        try:
            if name.endswith(".zst"):
                with tempfile.TemporaryFile() as uncompressed:
                    _unzstd(compressed, uncompressed, limit, cancelled)
                    uncompressed.seek(0)
                    with tarfile.open(fileobj=uncompressed, mode="r:") as archive:
                        yield archive
            else:
                with tarfile.open(fileobj=compressed, mode="r:*") as archive:
                    yield archive
        except (tarfile.TarError, EOFError) as exc:
            raise ValueError("Invalid compressed Debian archive.") from exc


def package_info(path):
    """Return control fields, without consulting a host package database."""
    with package_tar(path, "control.tar") as archive:
        control = None
        total = 0
        for index, entry in enumerate(archive):
            total += max(0, entry.size)
            if index > 4096 or total > MAX_CONTROL:
                raise ValueError("Package control archive is too large.")
            if entry.name.removeprefix("./") == "control":
                if control is not None or not entry.isfile() or entry.size > MAX_CONTROL:
                    raise ValueError("Invalid package control file.")
                control = archive.extractfile(entry).read().decode("utf-8", errors="replace")
        if control is None:
            raise ValueError("Missing package control file.")
    fields = {}
    key = None
    for line in io.StringIO(control):
        line = line.rstrip("\r\n")
        if line.startswith((" ", "\t")) and key:
            fields[key] += "\n" + line[1:]
        elif ":" in line:
            key, value = line.split(":", 1)
            if key in fields:
                raise ValueError("Duplicate package control field.")
            fields[key] = value.strip()
        elif not line:
            key = None
        else:
            raise ValueError("Malformed package control file.")
    if not PACKAGE_NAME.fullmatch(fields.get("Package", "")):
        raise ValueError("Missing or unsafe Debian package name.")
    if not fields.get("Architecture"):
        raise ValueError("Missing package architecture.")
    return fields


def extract_package(path, destination, cancelled=lambda: False):
    from deb_extract import extract_payload
    info = package_info(path)
    extract_payload(path, Path(destination), info["Architecture"], cancelled)
    return info
