# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pillow image operations extracted from ``image-tools``."""

from __future__ import annotations

import os
from pathlib import Path

from ..errors import InvalidArgument, OperationFailed
from ..models import ActionResult
from ..runner import ActionContext
from .common import files_only, ok, unique_path

try:
    from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps
except ImportError:  # reported by the runner as a missing dependency
    Image = None  # type: ignore[assignment]
    ImageColor = ImageDraw = ImageFont = ImageOps = None  # type: ignore[assignment]

_FORMATS = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
    ".bmp": "BMP",
    ".tif": "TIFF",
    ".tiff": "TIFF",
    ".gif": "GIF",
    ".ico": "ICO",
}
_ALPHA_FORMATS = ("PNG", "WEBP", "ICO")
_DPI_FORMATS = ("PNG", "JPEG", "BMP", "TIFF")
_MAX_DIM = 100000
_RESAMPLE = getattr(getattr(Image, "Resampling", None), "LANCZOS", None)


def _require_pillow() -> None:
    if Image is None:
        raise OperationFailed("Pillow (PIL) is required for image operations")


def _suffix(source: Path, suffix: str, force_ext: str | None = None) -> Path:
    extension = force_ext or source.suffix
    if extension and not extension.startswith("."):
        extension = "." + extension
    stem = source.name[: -len(source.suffix)] if source.suffix else source.name
    return source.with_name(f"{stem}{suffix}{extension}")


def _save(image, target: Path, params: dict | None = None, dpi: int | None = None) -> None:
    fmt = _FORMATS.get(target.suffix.lower(), "PNG")
    mode = image.mode
    if mode in ("RGBA", "LA", "PA") and fmt not in _ALPHA_FORMATS:
        flat = Image.new("RGB", image.size, (255, 255, 255))
        flat.paste(image, mask=image.split()[-1])
        image = flat
    elif mode == "P":
        image = image.convert("RGB" if fmt not in _ALPHA_FORMATS else "RGBA")
    options = dict(params or {})
    if dpi and fmt in _DPI_FORMATS:
        options["dpi"] = (dpi, dpi)
    image.save(target, fmt, **options)


def _each(context: ActionContext, operation) -> ActionResult:
    changed: list[str] = []
    for item in files_only(context):
        context.check_cancel()
        target = operation(item.path)
        if target is not None:
            changed.append(str(target))
    return ok(context, changed=changed)


def grayscale(context: ActionContext) -> ActionResult:
    _require_pillow()

    def run(source: Path) -> Path:
        target = unique_path(_suffix(source, "-grayscale"))
        with Image.open(source) as image:
            if context.dry_run:
                return target
            _save(image.convert("L"), target)
        return target

    return _each(context, run)


def invert(context: ActionContext) -> ActionResult:
    _require_pillow()

    def run(source: Path) -> Path:
        target = unique_path(_suffix(source, "-inverted"))
        with Image.open(source) as image:
            rgba = image.convert("RGBA")
            rgb = ImageOps.invert(rgba.convert("RGB"))
            rgb.putalpha(rgba.split()[3])
            if context.dry_run:
                return target
            _save(rgb, target)
        return target

    return _each(context, run)


def crop(context: ActionContext) -> ActionResult:
    _require_pillow()
    width, height = int(context.args["width"]), int(context.args["height"])
    if width <= 0 or height <= 0:
        raise InvalidArgument("crop dimensions must be positive")

    def run(source: Path) -> Path:
        target = unique_path(_suffix(source, "-cropped"))
        with Image.open(source) as image:
            image_width, image_height = image.size
            crop_w, crop_h = min(width, image_width), min(height, image_height)
            left, top = (image_width - crop_w) // 2, (image_height - crop_h) // 2
            if context.dry_run:
                return target
            _save(image.crop((left, top, left + crop_w, top + crop_h)), target)
        return target

    return _each(context, run)


def circle(context: ActionContext) -> ActionResult:
    _require_pillow()

    def run(source: Path) -> Path:
        target = unique_path(_suffix(source, "-circle"))
        with Image.open(source) as image:
            rgba = image.convert("RGBA")
            width, height = rgba.size
            side = min(width, height)
            left, top = (width - side) // 2, (height - side) // 2
            square = rgba.crop((left, top, left + side, top + side))
            mask = Image.new("L", (side, side), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, side, side), fill=255)
            square.putalpha(mask)
            if context.dry_run:
                return target
            _save(square, target)
        return target

    return _each(context, run)


def resize(context: ActionContext) -> ActionResult:
    _require_pillow()
    width, height = int(context.args["width"]), int(context.args["height"])
    keep_ratio = bool(context.args.get("keep_ratio", False))
    mode = str(context.args.get("mode", "inside"))
    axis = str(context.args.get("axis", "w"))
    dpi = context.args.get("dpi")
    if width <= 0 or height <= 0:
        raise InvalidArgument("resize dimensions must be positive")
    resample = _RESAMPLE or 1

    def run(source: Path) -> Path:
        target = unique_path(_suffix(source, "-resized"))
        with Image.open(source) as image:
            image.load()
            work = image.copy()
            if keep_ratio:
                image_width, image_height = work.size
                if axis == "w":
                    height_value = min(_MAX_DIM, max(1, round(width * image_height / image_width)))
                    work = work.resize((min(width, _MAX_DIM), height_value), resample)
                else:
                    width_value = min(_MAX_DIM, max(1, round(height * image_width / image_height)))
                    work = work.resize((width_value, min(height, _MAX_DIM)), resample)
            elif mode == "stretch":
                work = work.resize((min(width, _MAX_DIM), min(height, _MAX_DIM)), resample)
            elif mode == "fill":
                work = ImageOps.fit(work, (min(width, _MAX_DIM), min(height, _MAX_DIM)), resample)
            else:
                work.thumbnail((width, height), resample)
            if context.dry_run:
                return target
            _save(work, target, dpi=int(dpi) if dpi else None)
        return target

    return _each(context, run)


def combine(context: ActionContext) -> ActionResult:
    _require_pillow()
    items = files_only(context)
    if len(items) < 2:
        raise InvalidArgument("combine needs at least two images")
    vertical = bool(context.args.get("vertical", False))
    output = unique_path(items[0].path.with_name("combined_images.png"))
    images = []
    try:
        for item in items:
            context.check_cancel()
            images.append(Image.open(item.path).convert("RGBA"))
        if vertical:
            width = max(image.width for image in images)
            height = sum(image.height for image in images)
        else:
            width = sum(image.width for image in images)
            height = max(image.height for image in images)
        canvas = Image.new("RGBA", (width, height), (255, 255, 255, 255))
        offset = 0
        for image in images:
            if vertical:
                position = ((width - image.width) // 2, offset)
                offset += image.height
            else:
                position = (offset, (height - image.height) // 2)
                offset += image.width
            canvas.paste(image, position, image)
        if context.dry_run:
            return ok(context, changed=[str(output)])
        canvas.save(output, "PNG")
    finally:
        for image in images:
            image.close()
    return ok(context, changed=[str(output)])


def optimize(context: ActionContext) -> ActionResult:
    _require_pillow()
    max_dim = int(context.args.get("max_dim", 2560))
    quality = int(context.args.get("quality", 85))
    if not 1 <= quality <= 100:
        raise InvalidArgument("quality must be between 1 and 100")

    def run(source: Path) -> Path:
        target = unique_path(_suffix(source, "-optimized", force_ext=".jpg"))
        with Image.open(source) as image:
            rgba = image.convert("RGBA")
            rgba.thumbnail((max_dim, max_dim), _RESAMPLE or 1)
            flat = Image.new("RGB", rgba.size, (255, 255, 255))
            flat.paste(rgba, mask=rgba.split()[3])
            if context.dry_run:
                return target
            flat.save(target, "JPEG", quality=quality, optimize=True, progressive=True)
        return target

    return _each(context, run)


def colorize(context: ActionContext) -> ActionResult:
    _require_pillow()
    try:
        red, green, blue = ImageColor.getrgb(str(context.args["color"]))[:3]
    except (ValueError, TypeError) as exc:
        raise InvalidArgument("color must be #rrggbb or a known color name") from exc
    strength = max(0, min(100, int(context.args.get("strength", 100))))

    def run(source: Path) -> Path:
        target = unique_path(_suffix(source, "-colorized"))
        with Image.open(source) as image:
            rgba = image.convert("RGBA")
            luminance = rgba.convert("L")
            colored = Image.merge(
                "RGB",
                (
                    luminance.point(lambda value: int(value * red / 255)),
                    luminance.point(lambda value: int(value * green / 255)),
                    luminance.point(lambda value: int(value * blue / 255)),
                ),
            ).convert("RGBA")
            colored.putalpha(rgba.split()[3])
            result = rgba if strength == 0 else colored if strength == 100 else Image.blend(rgba, colored, strength / 100)
            if context.dry_run:
                return target
            _save(result, target)
        return target

    return _each(context, run)


def watermark(context: ActionContext) -> ActionResult:
    _require_pillow()
    text = str(context.args.get("text", ""))
    image_path = context.args.get("image")
    opacity = max(0, min(255, int(context.args.get("opacity", 128))))
    if bool(text) == bool(image_path):
        raise InvalidArgument("provide exactly one of --text or --image")

    def run(source: Path) -> Path:
        target = unique_path(_suffix(source, "-watermark"))
        with Image.open(source) as image:
            base = image.convert("RGBA")
            width, height = base.size
            if image_path:
                with Image.open(str(image_path)) as mark:
                    watermark_image = mark.convert("RGBA")
                    scale = min(0.5 * width / watermark_image.width, 0.5 * height / watermark_image.height)
                    if 0 < scale < 1:
                        watermark_image = watermark_image.resize(
                            (max(1, int(watermark_image.width * scale)), max(1, int(watermark_image.height * scale))),
                            _RESAMPLE or 1,
                        )
                    alpha = watermark_image.split()[3].point(lambda value: value * opacity // 255)
                    watermark_image.putalpha(alpha)
                    position = ((width - watermark_image.width) // 2, (height - watermark_image.height) // 2)
                    base.paste(watermark_image, position, watermark_image)
            else:
                size = 64
                while size > 8:
                    try:
                        font = ImageFont.load_default(size=size)
                    except TypeError:
                        font = ImageFont.load_default()
                    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
                    box = probe.textbbox((0, 0), text, font=font)
                    if box[2] - box[0] <= width * 0.9 and box[3] - box[1] <= height * 0.9:
                        break
                    size //= 2
                draw = ImageDraw.Draw(base)
                box = draw.textbbox((0, 0), text, font=font)
                draw.text(
                    ((width - (box[2] - box[0])) // 2 - box[0], (height - (box[3] - box[1])) // 2 - box[1]),
                    text,
                    font=font,
                    fill=(0, 0, 0, opacity),
                )
            if context.dry_run:
                return target
            _save(base, target)
        return target

    return _each(context, run)


def _convert(context: ActionContext, extension: str, params: dict | None = None) -> ActionResult:
    _require_pillow()

    def run(source: Path) -> Path | None:
        target = _suffix(source, "", force_ext=extension)
        if os.path.abspath(str(target)) == os.path.abspath(str(source)):
            context.report(f"skipped already converted file: {source}")
            return None
        target = unique_path(target)
        with Image.open(source) as image:
            if context.dry_run:
                return target
            _save(image.convert("RGBA"), target, params)
        return target

    return _each(context, run)


def to_png(context: ActionContext) -> ActionResult:
    return _convert(context, ".png")


def to_jpeg(context: ActionContext) -> ActionResult:
    return _convert(context, ".jpg", {"quality": 92, "optimize": True, "progressive": True})


def to_webp(context: ActionContext) -> ActionResult:
    return _convert(context, ".webp")


def to_ico(context: ActionContext) -> ActionResult:
    _require_pillow()

    def run(source: Path) -> Path | None:
        target = unique_path(_suffix(source, "", force_ext=".ico"))
        with Image.open(source) as image:
            if context.dry_run:
                return target
            image.convert("RGBA").save(target, "ICO", sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])
        return target

    return _each(context, run)


def to_square(context: ActionContext) -> ActionResult:
    _require_pillow()

    def run(source: Path) -> Path:
        target = unique_path(_suffix(source, "-square", force_ext=".png"))
        with Image.open(source) as image:
            rgba = image.convert("RGBA")
            width, height = rgba.size
            side = min(width, height)
            left, top = (width - side) // 2, (height - side) // 2
            if context.dry_run:
                return target
            rgba.crop((left, top, left + side, top + side)).save(target, "PNG")
        return target

    return _each(context, run)
