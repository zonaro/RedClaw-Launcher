# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Typed contracts shared by catalog, CLI and file-manager adapters."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import InvalidArgument, UnsupportedSelection

SUPPORT_LEVELS = ("full", "partial", "experimental", "none")
RELEVANCE_LEVELS = ("recommended", "optional", "redundant", "incompatible")
SELECTION_KEYS = ("files", "folders", "multiple", "background")
ADAPTER_IDS = ("nautilus", "nemo", "caja", "dolphin", "thunar", "pcmanfm-qt")
ARG_TYPES = ("string", "path", "integer", "number", "boolean", "choice")


@dataclass(frozen=True)
class LocalItem:
    """One selected item, already normalised to a local path."""

    path: Path
    uri: str
    is_dir: bool
    exists: bool
    is_symlink: bool
    mime: str | None = None

    @property
    def name(self) -> str:
        return self.path.name or os.path.basename(str(self.path))

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "uri": self.uri,
            "name": self.name,
            "is_dir": self.is_dir,
            "exists": self.exists,
            "is_symlink": self.is_symlink,
            "mime": self.mime,
        }


@dataclass(frozen=True)
class SelectionContext:
    """Normalised selection, including the empty/background case."""

    items: tuple[LocalItem, ...] = ()
    cwd: Path = field(default_factory=Path.cwd)

    @property
    def background(self) -> bool:
        return not self.items

    @property
    def paths(self) -> tuple[Path, ...]:
        return tuple(item.path for item in self.items)

    @property
    def files(self) -> tuple[LocalItem, ...]:
        return tuple(item for item in self.items if not item.is_dir)

    @property
    def folders(self) -> tuple[LocalItem, ...]:
        return tuple(item for item in self.items if item.is_dir)

    @property
    def kind(self) -> str:
        if self.background:
            return "background"
        if all(item.is_dir for item in self.items):
            return "folders"
        if all(not item.is_dir for item in self.items):
            return "files"
        return "mixed"

    def validate(self, rules: dict[str, Any], *, strict_missing: bool = True) -> None:
        """Raise ``UnsupportedSelection`` when the selection cannot be used."""
        if self.background:
            if not rules.get("background", False):
                raise UnsupportedSelection(
                    "this action needs a file or folder selection",
                    details={"selection": self.kind},
                )
            return
        if rules.get("multiple", True) is False and len(self.items) > 1:
            raise UnsupportedSelection(
                "this action accepts only one selected item",
                details={"count": len(self.items)},
            )
        has_files = bool(self.files)
        has_folders = bool(self.folders)
        if has_files and not rules.get("files", False):
            raise UnsupportedSelection(
                "this action does not accept files",
                details={"selection": self.kind},
            )
        if has_folders and not rules.get("folders", False):
            raise UnsupportedSelection(
                "this action does not accept folders",
                details={"selection": self.kind},
            )
        if strict_missing:
            missing = [str(item.path) for item in self.items if not item.exists]
            if missing:
                raise UnsupportedSelection(
                    "selected path does not exist",
                    details={"missing": missing},
                )

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "background": self.background,
            "cwd": str(self.cwd),
            "items": [item.to_dict() for item in self.items],
        }


@dataclass(frozen=True)
class ActionArg:
    name: str
    type: str = "string"
    required: bool = False
    default: Any = None
    choices: tuple[str, ...] = ()
    help: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ActionArg":
        arg = cls(
            name=str(raw["name"]),
            type=str(raw.get("type", "string")),
            required=bool(raw.get("required", False)),
            default=raw.get("default"),
            choices=tuple(str(item) for item in raw.get("choices", ())),
            help=str(raw.get("help", "")),
        )
        if arg.type not in ARG_TYPES:
            raise InvalidArgument(f"unsupported argument type: {arg.type}")
        if arg.type == "choice" and not arg.choices:
            raise InvalidArgument(f"argument {arg.name} is a choice without options")
        return arg

    def coerce(self, value: Any) -> Any:
        if value is None:
            return None
        if self.type in ("string", "path"):
            return str(value)
        if self.type == "integer":
            try:
                return int(value)
            except (TypeError, ValueError) as exc:
                raise InvalidArgument(f"{self.name} must be an integer") from exc
        if self.type == "number":
            try:
                return float(value)
            except (TypeError, ValueError) as exc:
                raise InvalidArgument(f"{self.name} must be a number") from exc
        if self.type == "boolean":
            if isinstance(value, bool):
                return value
            lowered = str(value).strip().lower()
            if lowered in ("1", "true", "yes", "on"):
                return True
            if lowered in ("0", "false", "no", "off"):
                return False
            raise InvalidArgument(f"{self.name} must be a boolean")
        if self.type == "choice":
            text = str(value)
            if text not in self.choices:
                raise InvalidArgument(
                    f"{self.name} must be one of: {', '.join(self.choices)}"
                )
            return text
        raise InvalidArgument(f"unsupported argument type: {self.type}")


@dataclass(frozen=True)
class ActionSpec:
    id: str
    handler: str
    label: dict[str, str]
    description: dict[str, str] = field(default_factory=dict)
    selection: dict[str, bool] = field(
        default_factory=lambda: {
            "files": True,
            "folders": True,
            "multiple": True,
            "background": False,
        }
    )
    args: tuple[ActionArg, ...] = ()
    destructive: bool = False
    headless: bool = True

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ActionSpec":
        selection = dict(raw.get("selection", {}))
        unknown = set(selection) - set(SELECTION_KEYS)
        if unknown:
            raise InvalidArgument(f"unknown selection keys: {sorted(unknown)}")
        return cls(
            id=str(raw["id"]),
            handler=str(raw["handler"]),
            label=dict(raw.get("label", {})),
            description=dict(raw.get("description", {})),
            selection={key: bool(selection.get(key, False)) for key in SELECTION_KEYS},
            args=tuple(ActionArg.from_dict(item) for item in raw.get("args", ())),
            destructive=bool(raw.get("destructive", False)),
            headless=bool(raw.get("headless", True)),
        )

    def parse_args(self, values: dict[str, Any]) -> dict[str, Any]:
        allowed = {arg.name for arg in self.args}
        unknown = set(values) - allowed
        if unknown:
            raise InvalidArgument(f"unknown argument(s): {', '.join(sorted(unknown))}")
        parsed: dict[str, Any] = {}
        for arg in self.args:
            if arg.name in values:
                parsed[arg.name] = arg.coerce(values[arg.name])
            elif arg.required:
                raise InvalidArgument(f"missing required argument: {arg.name}")
            elif arg.default is not None:
                parsed[arg.name] = arg.default
        return parsed


@dataclass(frozen=True)
class AdapterInfo:
    id: str
    support: str = "none"
    entrypoint: str | None = None
    reason: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, adapter_id: str, raw: Any) -> "AdapterInfo":
        if isinstance(raw, str):
            raw = {"support": raw}
        if not isinstance(raw, dict):
            raise InvalidArgument(f"adapter {adapter_id} must be a string or object")
        support = str(raw.get("support", "none"))
        if support not in SUPPORT_LEVELS:
            raise InvalidArgument(f"adapter {adapter_id}: invalid support level {support}")
        return cls(
            id=adapter_id,
            support=support,
            entrypoint=raw.get("entrypoint"),
            reason=dict(raw.get("reason", {})),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "support": self.support,
            "entrypoint": self.entrypoint,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class Recommendation:
    relevance: str = "optional"
    reason: dict[str, str] = field(default_factory=dict)
    native_equivalents: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Recommendation":
        relevance = str(raw.get("relevance", "optional"))
        if relevance not in RELEVANCE_LEVELS:
            raise InvalidArgument(f"invalid relevance: {relevance}")
        return cls(
            relevance=relevance,
            reason=dict(raw.get("reason", {})),
            native_equivalents=tuple(str(x) for x in raw.get("native_equivalents", ())),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "relevance": self.relevance,
            "reason": self.reason,
            "native_equivalents": list(self.native_equivalents),
        }


@dataclass(frozen=True)
class Manifest:
    id: str
    version: str
    icon: str
    name: dict[str, str]
    description: dict[str, str]
    selection: dict[str, bool]
    mime: tuple[str, ...]
    dependencies: tuple[str, ...]
    optional_dependencies: tuple[str, ...]
    adapter_dependencies: dict[str, tuple[str, ...]]
    capabilities: tuple[str, ...]
    adapters: dict[str, AdapterInfo]
    actions: tuple[ActionSpec, ...]
    conflicts: tuple[str, ...]
    recommendation: dict[str, Recommendation]
    capability_requirements: tuple[str, ...] = ()
    dependency_policy: str = "shared"
    migration: dict[str, Any] = field(default_factory=dict)

    def action(self, action_id: str) -> ActionSpec | None:
        return next((item for item in self.actions if item.id == action_id), None)

    def headless_actions(self) -> tuple[ActionSpec, ...]:
        return tuple(item for item in self.actions if item.headless)

    def supports(self, adapter_id: str) -> bool:
        adapter = self.adapters.get(adapter_id)
        return bool(adapter and adapter.support != "none")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "version": self.version,
            "icon": self.icon,
            "name": self.name,
            "description": self.description,
            "selection": self.selection,
            "mime": list(self.mime),
            "dependencies": list(self.dependencies),
            "optional_dependencies": list(self.optional_dependencies),
            "adapter_dependencies": {
                key: list(value) for key, value in self.adapter_dependencies.items()
            },
            "capabilities": list(self.capabilities),
            "adapters": {key: value.to_dict() for key, value in self.adapters.items()},
            "actions": [
                {
                    "id": action.id,
                    "handler": action.handler,
                    "label": action.label,
                    "description": action.description,
                    "selection": action.selection,
                    "args": [
                        {
                            "name": arg.name,
                            "type": arg.type,
                            "required": arg.required,
                            "default": arg.default,
                            "choices": list(arg.choices),
                            "help": arg.help,
                        }
                        for arg in action.args
                    ],
                    "destructive": action.destructive,
                    "headless": action.headless,
                }
                for action in self.actions
            ],
            "conflicts": list(self.conflicts),
            "recommendation": {
                key: value.to_dict() for key, value in self.recommendation.items()
            },
            "capability_requirements": list(self.capability_requirements),
            "dependency_policy": self.dependency_policy,
            "migration": self.migration,
        }


@dataclass
class ActionResult:
    ok: bool
    slug: str
    action: str
    changed: list[str] = field(default_factory=list)
    output: str = ""
    warnings: list[str] = field(default_factory=list)
    dry_run: bool = False
    cancelled: bool = False
    duration_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "slug": self.slug,
            "action": self.action,
            "changed": self.changed,
            "output": self.output,
            "warnings": self.warnings,
            "dry_run": self.dry_run,
            "cancelled": self.cancelled,
            "duration_ms": self.duration_ms,
        }
