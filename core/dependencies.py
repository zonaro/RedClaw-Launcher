# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Dependency catalog, probes and package-manager hints."""

from __future__ import annotations

import importlib.util
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import ManifestError

PACKAGE_MANAGERS = ("apt", "dnf", "pacman", "zypper", "apk", "xbps", "eopkg")


@dataclass(frozen=True)
class DependencySpec:
    id: str
    kind: str
    probes: tuple[str, ...]
    packages: dict[str, tuple[str, ...]]
    hint: dict[str, str]
    version: str | None = None

    @classmethod
    def from_dict(cls, dependency_id: str, raw: dict[str, Any]) -> "DependencySpec":
        kind = str(raw.get("kind", ""))
        if kind not in ("executable", "python", "gi"):
            raise ManifestError(f"dependency {dependency_id}: invalid kind {kind!r}")
        probes = raw.get("probes") or [raw.get("probe") or dependency_id]
        packages = {
            manager: tuple(str(item) for item in values)
            for manager, values in raw.get("packages", {}).items()
        }
        return cls(
            id=dependency_id,
            kind=kind,
            probes=tuple(str(item) for item in probes),
            packages=packages,
            hint=dict(raw.get("hint", {})),
            version=raw.get("version"),
        )


@dataclass(frozen=True)
class DependencyStatus:
    id: str
    kind: str
    required: bool
    available: bool
    detail: str
    packages: tuple[str, ...] = ()
    hint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "required": self.required,
            "available": self.available,
            "detail": self.detail,
            "packages": list(self.packages),
            "hint": self.hint,
        }


def detect_package_manager() -> str | None:
    for manager, binary in (
        ("apt", "apt-get"),
        ("dnf", "dnf"),
        ("pacman", "pacman"),
        ("zypper", "zypper"),
        ("apk", "apk"),
        ("xbps", "xbps-install"),
        ("eopkg", "eopkg"),
    ):
        if shutil.which(binary):
            return manager
    return None


class DependencyCatalog:
    def __init__(self, specs: dict[str, DependencySpec]) -> None:
        self._specs = specs

    @classmethod
    def load(cls, path: Path | None = None) -> "DependencyCatalog":
        path = path or Path(__file__).resolve().parent.parent / "catalog" / "dependencies.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ManifestError(f"cannot read dependency catalog: {exc}") from exc
        dependencies = raw.get("dependencies")
        if not isinstance(dependencies, dict):
            raise ManifestError("dependency catalog needs a 'dependencies' object")
        specs = {
            key: DependencySpec.from_dict(key, value)
            for key, value in dependencies.items()
        }
        return cls(specs)

    def get(self, dependency_id: str) -> DependencySpec:
        try:
            return self._specs[dependency_id]
        except KeyError as exc:
            raise ManifestError(f"unknown dependency: {dependency_id}") from exc

    def __contains__(self, dependency_id: str) -> bool:
        return dependency_id in self._specs

    def probe(self, dependency_id: str, *, manager: str | None = None) -> DependencyStatus:
        spec = self.get(dependency_id)
        available, detail = _probe_spec(spec)
        chosen = spec.packages.get(manager or "", ())
        if not chosen:
            chosen = next(iter(spec.packages.values()), ())
        return DependencyStatus(
            id=spec.id,
            kind=spec.kind,
            required=True,
            available=available,
            detail=detail,
            packages=chosen,
            hint=spec.hint.get("en", ""),
        )

    def doctor(
        self,
        required: tuple[str, ...],
        optional: tuple[str, ...] = (),
        *,
        manager: str | None = None,
    ) -> list[DependencyStatus]:
        statuses = [self.probe(item, manager=manager) for item in required]
        for item in optional:
            status = self.probe(item, manager=manager)
            statuses.append(
                DependencyStatus(
                    id=status.id,
                    kind=status.kind,
                    required=False,
                    available=status.available,
                    detail=status.detail,
                    packages=status.packages,
                    hint=status.hint,
                )
            )
        return statuses


def _probe_spec(spec: DependencySpec) -> tuple[bool, str]:
    if spec.kind == "executable":
        for probe in spec.probes:
            found = shutil.which(probe)
            if found:
                return True, found
        return False, "not found in PATH: " + ", ".join(spec.probes)
    if spec.kind == "python":
        for probe in spec.probes:
            try:
                found = importlib.util.find_spec(probe)
            except (ImportError, ValueError, ModuleNotFoundError):
                found = None
            if found is not None:
                return True, f"python module {probe}"
        return False, "python module not found: " + ", ".join(spec.probes)
    if spec.kind == "gi":
        try:
            import gi

            namespace = spec.probes[0]
            if spec.version:
                gi.require_version(namespace, spec.version)
            importlib.import_module(f"gi.repository.{namespace}")
            return True, f"GObject introspection {namespace} {spec.version or ''}".strip()
        except Exception as exc:  # noqa: BLE001 - report the real reason
            return False, f"GI typelib unavailable: {exc}"
    return False, f"unsupported dependency kind: {spec.kind}"


def missing_required(statuses: list[DependencyStatus]) -> list[DependencyStatus]:
    return [item for item in statuses if item.required and not item.available]
