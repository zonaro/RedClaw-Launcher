"""Shared helpers for the universal core tests.

The suite intentionally uses only the standard library ``unittest`` module so
it can run in minimal environments where ``pytest`` is not installed.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.catalog import Catalog  # noqa: E402
from core.models import ActionResult  # noqa: E402
from core.runner import run_action  # noqa: E402
from core.selection import selection_from_inputs  # noqa: E402


def load_catalog() -> Catalog:
    return Catalog.load()


def run(
    slug: str,
    action: str,
    paths: tuple[str | Path, ...] = (),
    args: dict[str, Any] | None = None,
    *,
    dry_run: bool = False,
    confirmed: bool = False,
) -> ActionResult:
    manifest = load_catalog().get(slug)
    selection = selection_from_inputs([str(item) for item in paths])
    return run_action(
        manifest,
        action,
        selection,
        args or {},
        dry_run=dry_run,
        confirmed=confirmed,
    )
