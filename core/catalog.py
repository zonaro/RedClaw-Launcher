# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Declarative extension catalog and schema validation."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from . import CATALOG_SCHEMA_VERSION
from .dependencies import DependencyCatalog
from .errors import InvalidArgument, ManifestError, UnknownExtension
from .models import (
    ADAPTER_IDS,
    RELEVANCE_LEVELS,
    SELECTION_KEYS,
    ActionSpec,
    AdapterInfo,
    Manifest,
    Recommendation,
)

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
HANDLER_RE = re.compile(r"^core\.ops\.[a-z_]+:[a-z_][a-z0-9_]*$")


class Catalog:
    def __init__(self, manifests: list[Manifest], *, revision: str, source: Path) -> None:
        self._manifests = tuple(manifests)
        self._by_id = {item.id: item for item in manifests}
        self.revision = revision
        self.source = source

    @classmethod
    def load(cls, path: Path | str | None = None) -> "Catalog":
        selected = Path(
            path
            or os.environ.get("REDCLAW_CATALOG")
            or Path(__file__).resolve().parent.parent / "catalog" / "extensions.json"
        )
        try:
            payload = selected.read_bytes()
        except OSError as exc:
            raise ManifestError(f"cannot read catalog: {exc}") from exc
        try:
            raw = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ManifestError(f"catalog is not valid JSON: {exc}") from exc
        revision = hashlib.sha256(payload).hexdigest()[:16]
        return cls.from_dict(raw, revision=revision, source=selected)

    @classmethod
    def from_dict(cls, raw: dict[str, Any], *, revision: str = "test", source: Path | None = None) -> "Catalog":
        if raw.get("schema_version") != CATALOG_SCHEMA_VERSION:
            raise ManifestError(
                "unsupported catalog schema version",
                details={"expected": CATALOG_SCHEMA_VERSION, "found": raw.get("schema_version")},
            )
        entries = raw.get("extensions")
        if not isinstance(entries, list) or not entries:
            raise ManifestError("catalog needs a non-empty 'extensions' array")
        dependencies = DependencyCatalog.load()
        manifests: list[Manifest] = []
        seen: set[str] = set()
        for entry in entries:
            manifest = _parse_manifest(entry, dependencies)
            if manifest.id in seen:
                raise ManifestError(f"duplicate extension id: {manifest.id}")
            seen.add(manifest.id)
            manifests.append(manifest)
        for manifest in manifests:
            for conflict in manifest.conflicts:
                if conflict not in seen:
                    raise ManifestError(
                        f"{manifest.id}: conflict references unknown extension {conflict}"
                    )
        return cls(manifests, revision=revision, source=source or Path("<memory>"))

    def __iter__(self):
        return iter(self._manifests)

    def __len__(self) -> int:
        return len(self._manifests)

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(item.id for item in self._manifests)

    def get(self, slug: str) -> Manifest:
        try:
            return self._by_id[slug]
        except KeyError as exc:
            raise UnknownExtension(f"unknown extension: {slug}") from exc

    def all(self) -> tuple[Manifest, ...]:
        return self._manifests

    def headless(self) -> tuple[Manifest, ...]:
        return tuple(item for item in self._manifests if item.headless_actions())

    def for_adapter(self, adapter_id: str, *, include_none: bool = False) -> tuple[Manifest, ...]:
        if adapter_id not in ADAPTER_IDS:
            raise ManifestError(f"unknown adapter: {adapter_id}")
        if include_none:
            return self._manifests
        return tuple(item for item in self._manifests if item.supports(adapter_id))

    def find_action(self, action_id: str) -> tuple[Manifest, ActionSpec] | None:
        for manifest in self._manifests:
            action = manifest.action(action_id)
            if action is not None:
                return manifest, action
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": CATALOG_SCHEMA_VERSION,
            "revision": self.revision,
            "extensions": [item.to_dict() for item in self._manifests],
        }


def _parse_manifest(raw: Any, dependencies: DependencyCatalog) -> Manifest:
    if not isinstance(raw, dict):
        raise ManifestError("each extension entry must be an object")
    slug = str(raw.get("id", ""))
    if not SLUG_RE.match(slug):
        raise ManifestError(f"invalid extension id: {slug!r}")

    names = _i18n(raw.get("name"), slug, "name")
    descriptions = _i18n(raw.get("description"), slug, "description")
    selection = dict(raw.get("selection", {}))
    unknown_selection = set(selection) - set(SELECTION_KEYS)
    if unknown_selection:
        raise ManifestError(f"{slug}: unknown selection keys {sorted(unknown_selection)}")
    for key in SELECTION_KEYS:
        selection.setdefault(key, False)
    for key, value in selection.items():
        if not isinstance(value, bool):
            raise ManifestError(f"{slug}: selection.{key} must be boolean")

    required = tuple(_strings(raw.get("dependencies", ()), slug, "dependencies"))
    optional = tuple(_strings(raw.get("optional_dependencies", ()), slug, "optional_dependencies"))
    for dependency in required + optional:
        if dependency not in dependencies:
            raise ManifestError(f"{slug}: unknown dependency {dependency}")

    adapters_raw = raw.get("adapters", {})
    if not isinstance(adapters_raw, dict):
        raise ManifestError(f"{slug}: adapters must be an object")
    adapters: dict[str, AdapterInfo] = {}
    for adapter_id, value in adapters_raw.items():
        if adapter_id not in ADAPTER_IDS:
            raise ManifestError(f"{slug}: unknown adapter {adapter_id}")
        try:
            adapters[adapter_id] = AdapterInfo.from_dict(adapter_id, value)
        except InvalidArgument as exc:
            raise ManifestError(f"{slug}: {exc.message}", details=exc.details) from exc

    adapter_deps_raw = raw.get("adapter_dependencies", {})
    if not isinstance(adapter_deps_raw, dict):
        raise ManifestError(f"{slug}: adapter_dependencies must be an object")
    adapter_dependencies: dict[str, tuple[str, ...]] = {}
    for adapter_id, values in adapter_deps_raw.items():
        if adapter_id not in ADAPTER_IDS:
            raise ManifestError(f"{slug}: adapter_dependencies has unknown adapter {adapter_id}")
        deps = tuple(_strings(values, slug, f"adapter_dependencies.{adapter_id}"))
        for dependency in deps:
            if dependency not in dependencies:
                raise ManifestError(f"{slug}: unknown adapter dependency {dependency}")
        adapter_dependencies[adapter_id] = deps
    if "nautilus" in adapters and "nautilus" not in adapter_dependencies:
        adapter_dependencies["nautilus"] = (
            "nautilus-python",
            "gobject",
            "gtk4",
            "libadwaita",
            "nautilus-extensions",
        )

    actions_raw = raw.get("actions", [])
    if not isinstance(actions_raw, list):
        raise ManifestError(f"{slug}: actions must be an array")
    try:
        actions = tuple(ActionSpec.from_dict(item) for item in actions_raw)
    except InvalidArgument as exc:
        raise ManifestError(f"{slug}: {exc.message}", details=exc.details) from exc
    action_ids = [item.id for item in actions]
    if len(action_ids) != len(set(action_ids)):
        raise ManifestError(f"{slug}: duplicate action id")
    for action in actions:
        if not HANDLER_RE.match(action.handler):
            raise ManifestError(f"{slug}:{action.id}: invalid handler {action.handler!r}")
        if not action.label.get("en"):
            raise ManifestError(f"{slug}:{action.id}: an English label is required")

    recommendations_raw = raw.get("recommendation", {})
    if not isinstance(recommendations_raw, dict):
        raise ManifestError(f"{slug}: recommendation must be an object")
    recommendations: dict[str, Recommendation] = {}
    for adapter_id, value in recommendations_raw.items():
        if adapter_id not in ADAPTER_IDS:
            raise ManifestError(f"{slug}: recommendation has unknown adapter {adapter_id}")
        try:
            recommendation = Recommendation.from_dict(value)
        except InvalidArgument as exc:
            raise ManifestError(f"{slug}: {exc.message}", details=exc.details) from exc
        if recommendation.relevance not in RELEVANCE_LEVELS:
            raise ManifestError(f"{slug}: invalid relevance {recommendation.relevance}")
        adapter = adapters.get(adapter_id)
        if recommendation.relevance == "recommended" and (adapter is None or adapter.support == "none"):
            raise ManifestError(
                f"{slug}: cannot recommend unsupported adapter {adapter_id}"
            )
        recommendations[adapter_id] = recommendation

    version = str(raw.get("version", "")).strip()
    if not version:
        raise ManifestError(f"{slug}: version is required")

    return Manifest(
        id=slug,
        version=version,
        icon=str(raw.get("icon", "application-x-executable")),
        name=names,
        description=descriptions,
        selection=selection,
        mime=tuple(_strings(raw.get("mime", ["*/*"]), slug, "mime")),
        dependencies=required,
        optional_dependencies=optional,
        adapter_dependencies=adapter_dependencies,
        capabilities=tuple(_strings(raw.get("capabilities", ["context-menu"]), slug, "capabilities")),
        adapters=adapters,
        actions=actions,
        conflicts=tuple(_strings(raw.get("conflicts", ()), slug, "conflicts")),
        recommendation=recommendations,
        capability_requirements=tuple(
            _strings(raw.get("capability_requirements", ()), slug, "capability_requirements")
        ),
        dependency_policy=str(raw.get("dependency_policy", "shared")),
        migration=dict(raw.get("migration", {})),
    )


def _i18n(value: Any, slug: str, field: str) -> dict[str, str]:
    if isinstance(value, str):
        value = {"en": value}
    if not isinstance(value, dict) or not value:
        raise ManifestError(f"{slug}: {field} must be a non-empty translation object")
    if not isinstance(value.get("en"), str) or not value["en"].strip():
        raise ManifestError(f"{slug}: {field} needs an English value")
    return {str(key): str(text) for key, text in value.items()}


def _strings(value: Any, slug: str, field: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if not isinstance(value, (list, tuple)):
        raise ManifestError(f"{slug}: {field} must be a string or array")
    if not all(isinstance(item, str) and item for item in value):
        raise ManifestError(f"{slug}: {field} must contain non-empty strings")
    return list(value)
