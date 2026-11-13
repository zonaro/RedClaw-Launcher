# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Regex-based JS/CSS minification extracted from ``dev-tools-minify``."""

from __future__ import annotations

import re
from pathlib import Path

from ..errors import OperationFailed
from ..models import ActionResult
from ..runner import ActionContext
from .common import files_only, ok, unique_path

MINIFIABLE_EXTS = (".js", ".css", ".mjs", ".cjs")
_ZERO_UNIT_RE = re.compile(
    r"(?<![\w.])0(?:px|rem|em|ex|ch|vw|vh|vmin|vmax|cm|mm|in|pt|pc|fr|%)"
)


def minify_js(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"(?<!:)//[^\n]*", "", text)
    return re.sub(r"\s+", " ", text).strip()


def minify_css(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s*([:;{},])\s*", r"\1", text)
    text = re.sub(r";\}", "}", text)
    text = _ZERO_UNIT_RE.sub("0", text)
    return text.strip()


def minify_text(name: str, text: str) -> str:
    if Path(name).suffix.lower() in (".js", ".mjs", ".cjs"):
        return minify_js(text)
    return minify_css(text)


def suggested_output(path: Path) -> Path:
    return path.with_name(f"{path.stem}.min{path.suffix}")


def minify(context: ActionContext) -> ActionResult:
    changed: list[str] = []
    warnings: list[str] = []
    for item in files_only(context):
        if item.path.suffix.lower() not in MINIFIABLE_EXTS:
            warnings.append(f"skipped non-minifiable file: {item.path}")
            continue
        try:
            raw = item.path.read_bytes()
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
        except OSError as exc:
            raise OperationFailed(
                f"could not read {item.path}: {exc}", details={"path": str(item.path)}
            ) from exc
        output_text = minify_text(item.path.name, text)
        target = unique_path(suggested_output(item.path))
        changed.append(str(target))
        if context.dry_run:
            continue
        try:
            target.write_text(output_text, encoding="utf-8")
        except OSError as exc:
            raise OperationFailed(
                f"could not write {target}: {exc}", details={"path": str(target)}
            ) from exc
        context.check_cancel()
    return ok(context, changed=changed, warnings=warnings)
