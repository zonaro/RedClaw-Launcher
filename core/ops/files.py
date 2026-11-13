# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""File operations extracted from the legacy ``file-tools`` extension."""

from __future__ import annotations

import base64 as base64_module
import mimetypes
import os
import shutil
import unicodedata
from datetime import date
from pathlib import Path

from ..errors import OperationFailed, UnsupportedSelection
from ..models import ActionResult
from ..runner import ActionContext
from .common import destination_dir, files_only, folders_only, ok, selected_items, unique_path


def friendly_name(name: str) -> str:
    value = unicodedata.normalize("NFKD", name)
    value = "".join(char for char in value if not unicodedata.combining(char))
    value = value.lower().replace(" ", "-")
    return value.translate(str.maketrans("", "", "()#:,"))


def friendly_rename(context: ActionContext) -> ActionResult:
    items = selected_items(context)
    changed: list[str] = []
    for item in items:
        target_name = friendly_name(item.path.name)
        if not target_name or target_name == item.path.name:
            continue
        target = unique_path(item.path.with_name(target_name))
        changed.append(f"{item.path} -> {target}")
        if context.dry_run:
            continue
        try:
            os.rename(item.path, target)
        except OSError as exc:
            raise OperationFailed(
                f"rename failed: {exc}", details={"path": str(item.path)}
            ) from exc
    return ok(context, changed=changed)


def enumerate_rename(context: ActionContext) -> ActionResult:
    pattern = str(context.args["pattern"])
    start = int(context.args.get("start", 1))
    if "#" not in pattern:
        raise UnsupportedSelection("the name pattern must contain '#'")
    changed: list[str] = []
    for offset, item in enumerate(selected_items(context)):
        name = pattern.replace("#", str(start + offset))
        target = unique_path(item.path.with_name(name))
        changed.append(f"{item.path} -> {target}")
        if context.dry_run:
            continue
        try:
            os.rename(item.path, target)
        except OSError as exc:
            raise OperationFailed(
                f"rename failed: {exc}", details={"path": str(item.path)}
            ) from exc
    return ok(context, changed=changed)


def _empty_dirs(root: Path, planned: set[Path] | None = None) -> list[Path]:
    """Return empty directories below *root*, deepest first.

    ``planned`` carries simulated removals so dry-run reports nested folders
    exactly like a real run would remove them.
    """
    planned = planned if planned is not None else set()
    result: list[Path] = []
    try:
        children = sorted(root.iterdir())
    except OSError:
        return result
    for child in children:
        if child.is_symlink() or not child.is_dir():
            continue
        result.extend(_empty_dirs(child, planned))
        try:
            remaining = [entry for entry in child.iterdir() if entry not in planned]
        except OSError:
            continue
        if not remaining:
            result.append(child)
            planned.add(child)
    return result


def clean_empty(context: ActionContext) -> ActionResult:
    changed: list[str] = []
    for item in folders_only(context):
        planned: set[Path] = set()
        for path in _empty_dirs(item.path, planned):
            changed.append(str(path))
            if context.dry_run:
                continue
            try:
                path.rmdir()
            except OSError:
                continue
    return ok(context, changed=changed)


def timestamp_folder(context: ActionContext) -> ActionResult:
    relative = date.today().strftime("%Y/%m/%d")
    changed: list[str] = []
    for item in folders_only(context):
        target = item.path / relative
        changed.append(str(target))
        if context.dry_run:
            continue
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise OperationFailed(
                f"could not create date folder: {exc}",
                details={"path": str(target)},
            ) from exc
    return ok(context, changed=changed)


def symlink(context: ActionContext) -> ActionResult:
    destination = destination_dir(context.args["destination"], context)
    name = str(context.args["name"]).strip()
    if not name or os.sep in name or name in (".", ".."):
        raise UnsupportedSelection("invalid symlink name", details={"name": name})
    changed: list[str] = []
    for item in selected_items(context):
        target = unique_path(destination / name)
        changed.append(f"{target} -> {item.path}")
        if context.dry_run:
            continue
        try:
            os.symlink(str(item.path), str(target))
        except OSError as exc:
            raise OperationFailed(
                f"symlink failed: {exc}",
                details={"source": str(item.path), "target": str(target)},
            ) from exc
    return ok(context, changed=changed)


def base64(context: ActionContext) -> ActionResult:
    lines: list[str] = []
    for item in files_only(context):
        try:
            payload = base64_module.b64encode(item.path.read_bytes()).decode("ascii")
        except OSError as exc:
            raise OperationFailed(
                f"could not read file: {exc}", details={"path": str(item.path)}
            ) from exc
        mime, _encoding = mimetypes.guess_type(str(item.path))
        lines.append(f"data:{mime or 'application/octet-stream'};base64,{payload}")
        context.check_cancel()
    return ok(context, changed=[str(item.path) for item in files_only(context)], output="\n".join(lines))


def _same_or_inside(path: Path, parent: Path) -> bool:
    path_real = Path(os.path.realpath(path))
    parent_real = Path(os.path.realpath(parent))
    if path_real == parent_real:
        return True
    return parent_real in path_real.parents


def _plan_move(source: Path, destination: Path, relative: bool) -> tuple[Path, str]:
    if source.is_symlink():
        raise UnsupportedSelection("source is already a symlink", details={"path": str(source)})
    if not os.path.lexists(str(source)):
        raise UnsupportedSelection("source does not exist", details={"path": str(source)})
    if not destination.is_dir():
        raise OperationFailed("destination is not a folder", details={"path": str(destination)})
    if source.parent.resolve() == destination.resolve():
        raise UnsupportedSelection("source is already in this folder", details={"path": str(source)})
    if source.is_dir() and _same_or_inside(destination, source):
        raise UnsupportedSelection(
            "destination is inside the source folder", details={"path": str(source)}
        )
    target = unique_path(destination / source.name)
    link_target = os.path.relpath(target, source.parent) if relative else str(target)
    return target, link_target


def move_and_symlink(context: ActionContext) -> ActionResult:
    destination = destination_dir(context.args["destination"], context)
    relative = bool(context.args.get("relative", False))
    changed: list[str] = []
    for item in selected_items(context):
        target, link_target = _plan_move(item.path, destination, relative)
        changed.append(f"{item.path} -> {target}; symlink {item.path} -> {link_target}")
        if context.dry_run:
            continue
        try:
            shutil.move(str(item.path), str(target))
        except OSError as exc:
            raise OperationFailed(
                f"move failed: {exc}", details={"path": str(item.path)}
            ) from exc
        try:
            os.symlink(link_target, str(item.path))
        except OSError as exc:
            try:
                shutil.move(str(target), str(item.path))
            except OSError:
                pass
            raise OperationFailed(
                f"symlink failed: {exc}", details={"path": str(item.path)}
            ) from exc
    return ok(context, changed=changed)
