"""Conservative extraction of untrusted Debian payloads into an empty directory."""

import os
from pathlib import PurePosixPath
import platform
import posixpath

from deb_package import MAX_CONTENT, _check_cancel, _copy, package_tar


def _path(name):
    if name.startswith("/") or ".." in PurePosixPath(name).parts or "\0" in name:
        raise ValueError(f"Unsafe package path: {name!r}")
    path = str(PurePosixPath(name))
    return "" if path == "." else path


def _link(path, target, hard=False):
    if "\0" in target:
        raise ValueError("Invalid package link.")
    base = "" if hard or target.startswith("/") else posixpath.dirname(path)
    normalized = posixpath.normpath(posixpath.join(base, target.lstrip("/")))
    if normalized == ".." or normalized.startswith("../"):
        raise ValueError(f"Package link escapes its prefix: {path!r}")
    return "" if normalized == "." else normalized


def _architecture(architecture):
    machine = platform.machine().lower()
    aliases = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64",
               "arm64": "arm64", "i386": "i386", "i686": "i386",
               "armv7l": "armhf", "armv6l": "armhf", "ppc64le": "ppc64el",
               "riscv64": "riscv64", "s390x": "s390x"}
    if architecture != "all" and architecture != aliases.get(machine, machine):
        raise ValueError(f"Package architecture {architecture!r} does not match host {machine!r}.")


def _inspect(archive, cancelled):
    entries = {}
    total = 0
    for entry in archive:
        _check_cancel(cancelled)
        name = _path(entry.name)
        if not name:
            if not entry.isdir():
                raise ValueError("Invalid archive root entry.")
            continue
        if name == ".redclaw" or name.startswith(".redclaw/"):
            raise ValueError("Package uses the installer's reserved directory.")
        if name in entries:
            raise ValueError(f"Duplicate package path: {name!r}")
        if not (entry.isfile() or entry.isdir() or entry.issym() or entry.islnk()):
            raise ValueError(f"Unsupported special package file: {name!r}")
        total += max(0, entry.size)
        if len(entries) >= 100000 or total > MAX_CONTENT:
            raise ValueError("Package payload exceeds extraction limits.")
        entries[name] = entry
    known = {""}
    for name in entries:
        known.add(name)
        known.update(str(parent) for parent in PurePosixPath(name).parents if str(parent) != ".")
    links = {name: _link(name, entry.linkname, entry.islnk())
             for name, entry in entries.items() if entry.issym() or entry.islnk()}
    for name, entry in entries.items():
        for parent in PurePosixPath(name).parents:
            ancestor = entries.get(str(parent))
            if ancestor is not None and not ancestor.isdir():
                raise ValueError(f"Package file has a non-directory parent: {name!r}")
        if name in links:
            target = links[name]
            visited = {name}
            while target in links:
                if target in visited or len(visited) > 40:
                    raise ValueError("Cyclic package link.")
                visited.add(target)
                target = links[target]
            if target not in known:
                raise ValueError(f"Package link has no internal target: {name!r}")
            for parent in PurePosixPath(target).parents:
                if str(parent) in links:
                    raise ValueError("Package link target traverses another link.")
            if entry.islnk() and (target not in entries or not entries[target].isfile()):
                raise ValueError("Package hardlink does not target a regular file.")
    return entries, links


def extract_payload(path, destination, architecture, cancelled):
    _architecture(architecture)
    if destination.is_symlink() or (destination.exists() and any(destination.iterdir())):
        raise ValueError("Extraction requires an empty, non-symlink directory.")
    destination.mkdir(parents=True, exist_ok=True)
    with package_tar(path, "data.tar", cancelled) as archive:
        entries, links = _inspect(archive, cancelled)
        for name, entry in entries.items():
            _check_cancel(cancelled)
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if entry.isdir():
                target.mkdir(exist_ok=True)
            elif entry.isfile():
                with archive.extractfile(entry) as source, target.open("xb") as output:
                    _copy(source, output, MAX_CONTENT, cancelled)
                target.chmod((entry.mode & 0o755) | 0o400)
        for name, entry in entries.items():
            _check_cancel(cancelled)
            target = destination / name
            if entry.issym():
                relative = posixpath.relpath(links[name] or ".", posixpath.dirname(name) or ".")
                target.symlink_to(relative)
            elif entry.islnk():
                source = links[name]
                while source in links:
                    source = links[source]
                os.link(destination / source, target)
