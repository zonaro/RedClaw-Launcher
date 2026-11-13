# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shared helpers for headless operations."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from ..errors import OperationFailed, UnsupportedSelection
from ..models import ActionResult, LocalItem
from ..runner import ActionContext


def ok(
    context: ActionContext,
    *,
    changed: list[str] | tuple[str, ...] = (),
    output: str = "",
    warnings: list[str] | tuple[str, ...] = (),
) -> ActionResult:
    return ActionResult(
        ok=True,
        slug=context.manifest.id,
        action=context.action.id,
        changed=[str(item) for item in changed],
        output=output,
        warnings=[str(item) for item in warnings],
        dry_run=context.dry_run,
    )


def selected_items(context: ActionContext) -> list[LocalItem]:
    if context.selection.background:
        return []
    missing = [
        str(item.path)
        for item in context.selection.items
        if not item.exists and context.strict_missing
    ]
    if missing:
        raise UnsupportedSelection(
            "selected path does not exist", details={"missing": missing}
        )
    return list(context.selection.items)


def files_only(context: ActionContext) -> list[LocalItem]:
    return [item for item in selected_items(context) if not item.is_dir]


def folders_only(context: ActionContext) -> list[LocalItem]:
    return [item for item in selected_items(context) if item.is_dir]


def unique_path(path: Path) -> Path:
    if not os.path.lexists(str(path)):
        return path
    suffix = "".join(path.suffixes)
    stem = path.name[: -len(suffix)] if suffix else path.name
    index = 1
    while True:
        candidate = path.with_name(f"{stem}-{index}{suffix}")
        if not os.path.lexists(str(candidate)):
            return candidate
        index += 1


def destination_dir(value: str | None, context: ActionContext) -> Path:
    path = Path(value).expanduser() if value else context.selection.cwd
    if not path.is_absolute():
        path = context.selection.cwd / path
    path = Path(os.path.normpath(str(path)))
    if not path.is_dir():
        raise OperationFailed(
            "destination is not an existing folder", details={"path": str(path)}
        )
    return path


def require_file(item: LocalItem) -> Path:
    if item.is_dir:
        raise UnsupportedSelection(
            "expected a file but got a folder", details={"path": str(item.path)}
        )
    return item.path


def describe(path: Path) -> str:
    return str(path)


def move_without_overwrite(source: Path, target: Path) -> None:
    if os.path.lexists(str(target)):
        raise OperationFailed(
            "refusing to overwrite an existing path", details={"target": str(target)}
        )
    try:
        shutil.move(str(source), str(target))
    except OSError as exc:
        raise OperationFailed(
            f"move failed: {exc}",
            details={"source": str(source), "target": str(target)},
        ) from exc
