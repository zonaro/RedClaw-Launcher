# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Media conversion bridge over the existing ``media_core`` package."""

from __future__ import annotations

import os
from pathlib import Path

from ..errors import DependencyMissing, InvalidArgument, OperationFailed
from ..models import ActionResult
from ..process import require_success, run
from ..runner import ActionContext
from .common import files_only, ok

try:
    from media_core.backends.ffmpeg import FFmpegBackend
    from media_core.backends.pillow import PillowBackend
    from media_core.detection import detect_category
    from media_core.formats import OUTPUT_AUDIO, OUTPUT_IMAGE, OUTPUT_VIDEO, format_output_extension
    from media_core.models import MediaCategory, MediaItem
except ImportError as exc:  # pragma: no cover - repository always ships media_core
    raise ImportError(f"media_core is required: {exc}") from exc

AUDIO_FORMATS = frozenset(OUTPUT_AUDIO)
VIDEO_FORMATS = frozenset(OUTPUT_VIDEO)
IMAGE_FORMATS = frozenset(OUTPUT_IMAGE)
PILLOW_FORMATS = frozenset({"jpg", "jpeg", "png", "webp", "bmp", "tif", "tiff", "gif", "ico"})


def _normalise_format(value: str) -> str:
    fmt = value.strip().lower().lstrip(".")
    if fmt in ("jpeg", "jpg"):
        return "jpg"
    return fmt


def _output_dir(context: ActionContext, value: str | None, source: Path) -> Path:
    if not value:
        return source.parent
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = context.selection.cwd / path
    path = Path(os.path.normpath(str(path)))
    if not path.is_dir():
        raise OperationFailed("output directory does not exist", details={"path": str(path)})
    return path


def _validate_target(category: MediaCategory, target: str) -> None:
    if target in AUDIO_FORMATS:
        if category not in (MediaCategory.AUDIO, MediaCategory.VIDEO):
            raise InvalidArgument("audio output requires an audio or video source")
        return
    if target in VIDEO_FORMATS:
        if category != MediaCategory.VIDEO:
            raise InvalidArgument("video output requires a video source")
        return
    if target in IMAGE_FORMATS:
        if category != MediaCategory.IMAGE:
            raise InvalidArgument("image output requires an image source")
        return
    raise InvalidArgument(f"unsupported target format: {target}")


def _convert_ffmpeg(
    context: ActionContext,
    source: Path,
    target_format: str,
    output_dir: Path,
    *,
    overwrite: bool,
) -> Path:
    category = detect_category(source)
    item = MediaItem(path=source, category=category, target_format=target_format)
    backend = FFmpegBackend()
    if not backend.binary:
        raise DependencyMissing("ffmpeg", hint="install ffmpeg")
    output = backend.build_output_path(item, output_dir, overwrite=overwrite)
    if context.dry_run:
        return output
    command = backend.build_command(item, output)
    result = run(
        command,
        timeout=7200,
        token=context.token,
    )
    require_success(result, "ffmpeg")
    if not output.exists():
        raise OperationFailed("ffmpeg did not create the output file", details={"path": str(output)})
    return output


def _convert_image(
    context: ActionContext,
    source: Path,
    target_format: str,
    output_dir: Path,
    *,
    quality: int,
    max_side: int | None,
    overwrite: bool,
) -> Path:
    backend = PillowBackend()
    output = backend.build_output_path(source, output_dir, format_output_extension(target_format), overwrite=overwrite)
    if context.dry_run:
        return output
    try:
        return backend.convert_image(
            source,
            output_dir,
            target_format,
            quality=quality,
            overwrite=overwrite,
            max_side=max_side,
        )
    except Exception as exc:  # noqa: BLE001 - Pillow raises many types
        raise OperationFailed(
            f"image conversion failed: {exc}", details={"path": str(source)}
        ) from exc


def _convert_one(
    context: ActionContext,
    source: Path,
    target_format: str,
    output_dir: Path,
    *,
    quality: int,
    max_side: int | None,
    overwrite: bool,
) -> Path:
    category = detect_category(source)
    if category == MediaCategory.UNKNOWN:
        raise InvalidArgument(f"unknown media type: {source.name}")
    _validate_target(category, target_format)
    if category == MediaCategory.IMAGE and target_format in PILLOW_FORMATS:
        return _convert_image(
            context,
            source,
            target_format,
            output_dir,
            quality=quality,
            max_side=max_side,
            overwrite=overwrite,
        )
    return _convert_ffmpeg(context, source, target_format, output_dir, overwrite=overwrite)


def _convert(context: ActionContext, *, audio_only: bool) -> ActionResult:
    target_format = _normalise_format(str(context.args["format"]))
    quality = max(1, min(100, int(context.args.get("quality", 92))))
    max_side = context.args.get("max_side")
    overwrite = bool(context.args.get("overwrite", False))
    output_value = context.args.get("output_dir")
    changed: list[str] = []
    for item in files_only(context):
        context.check_cancel()
        category = detect_category(item.path)
        if audio_only and category != MediaCategory.VIDEO:
            if category == MediaCategory.AUDIO:
                context.report(f"skipped non-video file: {item.path}")
                continue
            raise InvalidArgument(f"not a video: {item.path.name}")
        if audio_only and target_format not in AUDIO_FORMATS:
            raise InvalidArgument(f"unsupported audio format: {target_format}")
        target = _convert_one(
            context,
            item.path,
            target_format,
            _output_dir(context, output_value, item.path),
            quality=quality,
            max_side=int(max_side) if max_side else None,
            overwrite=overwrite,
        )
        changed.append(str(target))
    return ok(context, changed=changed)


def convert(context: ActionContext) -> ActionResult:
    return _convert(context, audio_only=False)


def extract_audio(context: ActionContext) -> ActionResult:
    context.args.setdefault("format", "mp3")
    return _convert(context, audio_only=True)
