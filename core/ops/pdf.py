# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""PDF operations extracted from ``compress-pdf`` and ``merge-pdf``."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from ..errors import DependencyMissing, InvalidArgument, OperationFailed
from ..models import ActionResult
from ..process import require_success, run
from ..runner import ActionContext
from .common import files_only, ok, unique_path

LEVELS = ("/screen", "/ebook", "/printer", "/prepress", "/default")


def _require_pypdf():
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError:
        try:
            from PyPDF2 import PdfReader, PdfWriter  # type: ignore[no-redef]
        except ImportError as exc:
            raise DependencyMissing("pypdf", hint="install python3-pypdf") from exc
    return PdfReader, PdfWriter


def compress(context: ActionContext) -> ActionResult:
    gs = context.require("gs", hint="install ghostscript")
    level = str(context.args.get("level", "/ebook"))
    if level not in LEVELS:
        raise InvalidArgument(f"level must be one of: {', '.join(LEVELS)}")
    output = context.args.get("output")
    items = files_only(context)
    if output and len(items) != 1:
        raise InvalidArgument("--output is only valid when compressing one file")

    changed: list[str] = []
    for item in items:
        context.check_cancel()
        target = Path(str(output)).expanduser() if output else unique_path(
            item.path.with_name(f"{item.path.stem}-compressed.pdf")
        )
        if not target.is_absolute():
            target = context.selection.cwd / target
        target = Path(os.path.normpath(str(target)))
        if os.path.lexists(str(target)) and str(target) != str(item.path):
            raise OperationFailed(
                "refusing to overwrite an existing file", details={"target": str(target)}
            )
        changed.append(str(target))
        if context.dry_run:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(
            prefix=f".{target.stem}.", suffix=".pdf", dir=str(target.parent)
        )
        os.close(descriptor)
        try:
            result = run(
                [
                    gs,
                    "-sDEVICE=pdfwrite",
                    "-dCompatibilityLevel=1.4",
                    f"-dPDFSETTINGS={level}",
                    "-dNOPAUSE",
                    "-dBATCH",
                    "-dQUIET",
                    f"-sOutputFile={temporary}",
                    str(item.path),
                ],
                timeout=1800,
                token=context.token,
            )
            require_success(result, "ghostscript")
            if not os.path.getsize(temporary):
                raise OperationFailed("ghostscript produced an empty file")
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    return ok(context, changed=changed)


def merge(context: ActionContext) -> ActionResult:
    items = files_only(context)
    if len(items) < 2:
        raise InvalidArgument("merge needs at least two PDF files")
    PdfReader, PdfWriter = _require_pypdf()
    output = Path(str(context.args["output"])).expanduser()
    if not output.is_absolute():
        output = context.selection.cwd / output
    output = Path(os.path.normpath(str(output)))
    if os.path.lexists(str(output)):
        raise OperationFailed(
            "refusing to overwrite an existing file", details={"target": str(output)}
        )
    if context.dry_run:
        return ok(context, changed=[str(output)])
    writer = PdfWriter()
    for item in items:
        context.check_cancel()
        try:
            reader = PdfReader(str(item.path))
            if reader.is_encrypted:
                try:
                    reader.decrypt("")
                except Exception as exc:  # noqa: BLE001
                    raise OperationFailed(
                        "encrypted PDF requires a password", details={"path": str(item.path)}
                    ) from exc
            for page in reader.pages:
                writer.add_page(page)
                context.check_cancel()
        except OperationFailed:
            raise
        except Exception as exc:  # noqa: BLE001
            raise OperationFailed(
                f"could not read PDF: {exc}", details={"path": str(item.path)}
            ) from exc
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("wb") as handle:
            writer.write(handle)
    except OSError as exc:
        raise OperationFailed(
            f"could not write merged PDF: {exc}", details={"target": str(output)}
        ) from exc
    return ok(context, changed=[str(output)])
