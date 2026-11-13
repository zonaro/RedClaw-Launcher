# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Archive listing and safe extraction extracted from the archive extensions."""

from __future__ import annotations

import os
import shutil
import tarfile
import zipfile
from pathlib import Path

from ..errors import DependencyMissing, InvalidArgument, OperationFailed
from ..models import ActionResult
from ..process import require_success, run
from ..runner import ActionContext
from .common import files_only, ok, unique_path

ZIP_SUFFIXES = (".zip", ".cbz", ".jar", ".whl", ".apk")
TAR_SUFFIXES = (".tar", ".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz2", ".tar.zst")
SEVEN_SUFFIXES = (".7z", ".cb7")
RAR_SUFFIXES = (".rar", ".cbr", ".r00", ".r01", ".r02")


def _kind(path: Path) -> str:
    name = path.name.lower()
    if name.endswith(TAR_SUFFIXES):
        return "tar"
    if name.endswith(ZIP_SUFFIXES):
        return "zip"
    if name.endswith(SEVEN_SUFFIXES):
        return "7z"
    if name.endswith(RAR_SUFFIXES) or ".part" in name and name.endswith(".rar"):
        return "rar"
    raise InvalidArgument(f"unsupported archive format: {path.name}")


def _seven_zip() -> str | None:
    for candidate in ("7z", "7zz", "7za"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def _safe_target(destination: Path, name: str) -> Path:
    if not name or name.startswith(("/", "\\")):
        raise OperationFailed("archive contains an absolute path", details={"entry": name})
    parts = Path(name).parts
    if any(part in ("..", "") for part in parts):
        raise OperationFailed("archive entry escapes the destination", details={"entry": name})
    root = destination.resolve()
    target = (destination / name).resolve()
    if target != root and root not in target.parents:
        raise OperationFailed("archive entry escapes the destination", details={"entry": name})
    return target


def _zip_entries(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as archive:
        return archive.namelist()


def _tar_entries(path: Path) -> list[str]:
    with tarfile.open(path, "r:*") as archive:
        return archive.getnames()


def list_archive(context: ActionContext) -> ActionResult:
    lines: list[str] = []
    for item in files_only(context):
        context.check_cancel()
        kind = _kind(item.path)
        try:
            if kind == "zip":
                entries = _zip_entries(item.path)
            elif kind == "tar":
                entries = _tar_entries(item.path)
            else:
                seven = _seven_zip()
                if not seven:
                    raise DependencyMissing("7z", hint="install 7zip")
                result = require_success(
                    run([seven, "l", "-ba", "--", str(item.path)], timeout=120, token=context.token),
                    "7z list",
                )
                entries = [line for line in result.stdout.splitlines() if line.strip()]
        except (zipfile.BadZipFile, tarfile.TarError) as exc:
            raise OperationFailed(
                f"could not read archive: {exc}", details={"path": str(item.path)}
            ) from exc
        lines.append(f"{item.path}:")
        lines.extend(f"  {entry}" for entry in entries)
    return ok(context, changed=[str(item.path) for item in files_only(context)], output="\n".join(lines))


def _destination_for(
    archive: Path, requested: str | None, context: ActionContext, overwrite: bool
) -> Path:
    if requested:
        base = Path(requested).expanduser()
        if not base.is_absolute():
            base = context.selection.cwd / base
        base = Path(os.path.normpath(str(base)))
        if base.exists() and not overwrite:
            base = unique_path(base)
        return base
    stem = archive.name
    for suffix in (".tar.gz", ".tar.xz", ".tar.bz2", ".tar.zst", ".tgz", ".txz", ".tbz2"):
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    else:
        stem = archive.stem
    target = archive.parent / stem
    if os.path.lexists(str(target)) and not overwrite:
        target = unique_path(target)
    return target


def _extract_zip(archive: Path, destination: Path, context: ActionContext, overwrite: bool) -> None:
    with zipfile.ZipFile(archive) as bundle:
        for info in bundle.infolist():
            context.check_cancel()
            target = _safe_target(destination, info.filename)
            if target.exists() and not overwrite:
                continue
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(info) as source, target.open("wb") as handle:
                shutil.copyfileobj(source, handle)
            mode = (info.external_attr >> 16) & 0o777
            if mode:
                try:
                    os.chmod(target, mode)
                except OSError:
                    pass


def _extract_tar(archive: Path, destination: Path, context: ActionContext, overwrite: bool) -> None:
    with tarfile.open(archive, "r:*") as bundle:
        for member in bundle.getmembers():
            context.check_cancel()
            target = _safe_target(destination, member.name)
            if target.exists() and not overwrite:
                continue
            if member.isdev() or member.isfifo():
                continue
            if member.issym() or member.islnk():
                link_target = _safe_target(destination, member.linkname)
                if destination.resolve() not in (link_target, *link_target.parents):
                    raise OperationFailed(
                        "archive link escapes the destination",
                        details={"entry": member.name, "link": member.linkname},
                    )
            target.parent.mkdir(parents=True, exist_ok=True)
            bundle.extract(member, destination, set_attrs=True, filter="data" if hasattr(tarfile, "data_filter") else None)  # type: ignore[arg-type]
            if member.isfile() and member.mode:
                try:
                    os.chmod(target, member.mode)
                except OSError:
                    pass


def _extract_external(
    archive: Path, destination: Path, context: ActionContext, password: str | None
) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    kind = _kind(archive)
    if kind == "rar" and shutil.which("unrar"):
        argv = ["unrar", "x", "-o+", "-y", archive.name, str(destination) + os.sep]
        if password:
            argv.insert(1, f"-p{password}")
        result = run(argv, cwd=archive.parent, timeout=3600, token=context.token)
        require_success(result, "unrar")
        return
    seven = _seven_zip()
    if not seven:
        raise DependencyMissing("7z", hint="install 7zip")
    argv = [seven, "x", "-y", "-bsp0", "-bso0", f"-o{destination}"]
    if password:
        argv.append(f"-p{password}")
    argv.extend(["--", str(archive)])
    result = run(argv, timeout=3600, token=context.token)
    require_success(result, "7z")


def extract(context: ActionContext) -> ActionResult:
    archive_items = files_only(context)
    requested = context.args.get("destination")
    password = context.args.get("password") or None
    overwrite = bool(context.args.get("overwrite", False))
    if requested and len(archive_items) > 1:
        raise InvalidArgument("--destination accepts one archive at a time; omit it for batches")
    changed: list[str] = []
    for item in archive_items:
        context.check_cancel()
        destination = _destination_for(item.path, requested, context, overwrite)
        changed.append(str(destination))
        if context.dry_run:
            continue
        destination.mkdir(parents=True, exist_ok=True)
        kind = _kind(item.path)
        try:
            if kind == "zip":
                _extract_zip(item.path, destination, context, overwrite)
            elif kind == "tar":
                _extract_tar(item.path, destination, context, overwrite)
            else:
                _extract_external(item.path, destination, context, password)
        except OperationFailed:
            raise
        except (zipfile.BadZipFile, tarfile.TarError) as exc:
            raise OperationFailed(
                f"could not extract archive: {exc}", details={"path": str(item.path)}
            ) from exc
    return ok(context, changed=changed)
