# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Small locale helper with the project fallback order."""

from __future__ import annotations

import os

SUPPORTED_LANGUAGES = ("en", "pt-BR", "es", "fr", "de")


def resolve_locale(explicit: str | None = None) -> str:
    raw = explicit or os.environ.get("LANGUAGE") or os.environ.get("LC_ALL") or os.environ.get("LANG") or "en"
    raw = raw.split(":", 1)[0].strip()
    if not raw or raw in ("C", "POSIX"):
        return "en"
    raw = raw.replace("_", "-")
    lowered = raw.lower()
    if lowered.startswith("pt"):
        return "pt-BR"
    for code in ("es", "fr", "de", "en"):
        if lowered == code or lowered.startswith(code + "-"):
            return code
    return "en"


def translate(values: dict[str, str] | str | None, locale: str, fallback: str = "en") -> str:
    """Return the best translation: exact locale, base language, fallback, any."""
    if not values:
        return ""
    if isinstance(values, str):
        return values
    if locale in values:
        return values[locale]
    base = locale.split("-", 1)[0]
    for key, value in values.items():
        if key.split("-", 1)[0] == base:
            return value
    if fallback in values:
        return values[fallback]
    return next(iter(values.values()))
