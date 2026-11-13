# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Convert CLI/adapters inputs into a strict, local-only selection context."""

from __future__ import annotations

import mimetypes
import os
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .errors import UnsupportedURI
from .models import LocalItem, SelectionContext

LOCAL_URI_SCHEMES = ("file",)
REMOTE_SCHEMES = (
    "http",
    "https",
    "ftp",
    "ftps",
    "sftp",
    "smb",
    "nfs",
    "dav",
    "davs",
    "trash",
    "recent",
    "network",
    "mtp",
    "gphoto2",
    "afc",
    "archive",
    "burn",
    "computer",
    "locate",
    "search",
    "star",
    "x-nautilus-desktop",
)


def _path_from_uri(value: str) -> Path:
    parts = urlsplit(value)
    if parts.scheme not in LOCAL_URI_SCHEMES:
        raise UnsupportedURI(
            f"remote or unsupported URI scheme: {parts.scheme or '(none)'}",
            details={"uri": value, "supported": ["file"]},
        )
    if parts.netloc not in ("", "localhost"):
        raise UnsupportedURI(
            "file URI with a remote host is not supported",
            details={"uri": value, "host": parts.netloc},
        )
    path = unquote(parts.path)
    if not path:
        raise UnsupportedURI("file URI has no path", details={"uri": value})
    if os.name == "nt" and path.startswith("/") and len(path) > 2 and path[2] == ":":
        path = path[1:]
    return Path(path)


def _normalise_path(value: str | os.PathLike[str], cwd: Path) -> Path:
    raw = os.fspath(value)
    if not raw:
        raise UnsupportedURI("empty path is not a valid selection")
    if raw.lower().startswith("file:"):
        path = _path_from_uri(raw)
    else:
        scheme = urlsplit(raw).scheme
        if "://" in raw and scheme and scheme not in LOCAL_URI_SCHEMES:
            raise UnsupportedURI(
                f"remote or unsupported URI scheme: {scheme}",
                details={"uri": raw, "supported": ["file"]},
            )
        path = Path(raw)
    if not path.is_absolute():
        path = cwd / path
    return Path(os.path.normpath(str(path)))


def item_from_input(value: str | os.PathLike[str], cwd: Path | None = None) -> LocalItem:
    cwd = cwd or Path.cwd()
    path = _normalise_path(value, cwd)
    exists = os.path.lexists(str(path))
    is_symlink = path.is_symlink()
    is_dir = path.is_dir() if exists else False
    mime = None
    if exists and not is_dir:
        mime, _encoding = mimetypes.guess_type(str(path))
    return LocalItem(
        path=path,
        uri=path.as_uri(),
        is_dir=is_dir,
        exists=exists,
        is_symlink=is_symlink,
        mime=mime,
    )


def selection_from_inputs(
    values: list[str] | tuple[str, ...] | None,
    *,
    cwd: Path | None = None,
) -> SelectionContext:
    """Build a selection from paths/URIs without shell expansion."""
    cwd = (cwd or Path.cwd()).absolute()
    items: list[LocalItem] = []
    seen: set[str] = set()
    for value in values or ():
        item = item_from_input(value, cwd)
        key = str(item.path)
        if key in seen:
            continue
        seen.add(key)
        items.append(item)
    return SelectionContext(items=tuple(items), cwd=cwd)


def mimetype_matches(mime: str | None, patterns: tuple[str, ...]) -> bool:
    """Match a MIME type against exact, ``type/*`` and ``*/*`` patterns."""
    if not patterns or "*/*" in patterns:
        return True
    if not mime:
        return False
    for pattern in patterns:
        if pattern == mime:
            return True
        if pattern.endswith("/*") and mime.startswith(pattern[:-1]):
            return True
    return False
