# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Action validation, argument parsing and handler execution."""

from __future__ import annotations

import importlib
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .cancellation import CancellationToken
from .errors import (
    ConfirmationRequired,
    CoreError,
    DependencyMissing,
    InvalidArgument,
    OperationFailed,
    UnsupportedAction,
)
from .models import ActionSpec, ActionResult, Manifest, SelectionContext


@dataclass
class ActionContext:
    manifest: Manifest
    action: ActionSpec
    selection: SelectionContext
    args: dict[str, Any]
    token: CancellationToken = field(default_factory=CancellationToken)
    dry_run: bool = False
    confirmed: bool = False
    strict_missing: bool = True
    messages: list[str] = field(default_factory=list)

    def report(self, message: str) -> None:
        self.messages.append(message)

    def require(self, tool: str, *, hint: str | None = None) -> str:
        found = shutil.which(tool)
        if not found:
            raise DependencyMissing(tool, hint=hint)
        return found

    def check_cancel(self) -> None:
        self.token.check()


def resolve_handler(path: str) -> Callable[[ActionContext], Any]:
    if not path.startswith("core.ops."):
        raise UnsupportedAction(f"handler outside core.ops is not allowed: {path}")
    module_name, separator, attribute = path.partition(":")
    if not separator or not module_name or not attribute:
        raise UnsupportedAction(f"invalid handler reference: {path}")
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise DependencyMissing(module_name, hint=str(exc)) from exc
    handler = getattr(module, attribute, None)
    if handler is None or not callable(handler):
        raise UnsupportedAction(f"handler not found: {path}")
    return handler


def run_action(
    manifest: Manifest,
    action_id: str,
    selection: SelectionContext,
    args: dict[str, Any] | None = None,
    *,
    token: CancellationToken | None = None,
    dry_run: bool = False,
    confirmed: bool = False,
    strict_missing: bool = True,
) -> ActionResult:
    action = manifest.action(action_id)
    if action is None:
        raise UnsupportedAction(
            f"{manifest.id} has no action {action_id}",
            details={"available": [item.id for item in manifest.actions]},
        )
    if not action.headless:
        raise UnsupportedAction(f"{manifest.id}:{action_id} is not available headlessly")
    selection.validate(action.selection, strict_missing=strict_missing)
    parsed = action.parse_args(args or {})
    if action.destructive and not dry_run and not confirmed:
        raise ConfirmationRequired(
            f"{manifest.id}:{action_id} is destructive; pass --yes to confirm",
            details={"changed": [str(path) for path in selection.paths]},
        )
    handler = resolve_handler(action.handler)
    context = ActionContext(
        manifest=manifest,
        action=action,
        selection=selection,
        args=parsed,
        token=token or CancellationToken(),
        dry_run=dry_run,
        confirmed=confirmed,
        strict_missing=strict_missing,
    )
    started = time.perf_counter()
    try:
        raw = handler(context)
        result = _normalise(raw, manifest, action, dry_run)
    except CoreError:
        raise
    except Exception as exc:  # noqa: BLE001 - translate into a stable error
        raise OperationFailed(
            f"{manifest.id}:{action_id} failed: {exc}",
            details={"exception": type(exc).__name__},
        ) from exc
    result.duration_ms = int((time.perf_counter() - started) * 1000)
    result.warnings = list(dict.fromkeys(context.messages + result.warnings))
    return result


def _normalise(
    raw: Any, manifest: Manifest, action: ActionSpec, dry_run: bool
) -> ActionResult:
    if isinstance(raw, ActionResult):
        result = raw
        result.slug = manifest.id
        result.action = action.id
        result.dry_run = dry_run
        return result
    result = ActionResult(
        ok=True,
        slug=manifest.id,
        action=action.id,
        dry_run=dry_run,
    )
    if raw is None:
        return result
    if isinstance(raw, str):
        result.output = raw
        return result
    if isinstance(raw, dict):
        result.changed = [str(item) for item in raw.get("changed", ())]
        result.output = str(raw.get("output", ""))
        result.warnings = [str(item) for item in raw.get("warnings", ())]
        return result
    if isinstance(raw, (list, tuple, set)):
        result.changed = [str(item) for item in raw]
        return result
    raise OperationFailed(f"unsupported handler return type: {type(raw).__name__}")
