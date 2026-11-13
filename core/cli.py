# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Command-line runner: list, capabilities, run and doctor."""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .cancellation import CancellationToken
from .catalog import Catalog
from .dependencies import DependencyCatalog, detect_package_manager, missing_required
from .errors import (
    EXIT_CANCELLED,
    EXIT_DEPENDENCY,
    EXIT_OK,
    CoreError,
    InvalidArgument,
    UsageError,
)
from .i18n import resolve_locale, translate
from .models import Manifest
from .runner import run_action
from .selection import selection_from_inputs

PROGRAM = "redclaw-file-tools"
SCHEMA_VERSION = 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROGRAM,
        description="File-manager independent runner for RedClaw File Tools extensions.",
    )
    parser.add_argument("--version", action="version", version=f"{PROGRAM} {__version__}")
    parser.add_argument("--catalog", help="path to an alternative catalog JSON")
    parser.add_argument("--lang", help="output language (en, pt-BR, es, fr, de)")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    subparsers = parser.add_subparsers(dest="command", required=True)

    listing = subparsers.add_parser("list", help="list catalog extensions")
    listing.add_argument("--adapter", choices=("nautilus", "nemo", "caja", "dolphin", "thunar", "pcmanfm-qt"))
    listing.add_argument("--headless", action="store_true", help="only extensions with headless actions")

    capabilities = subparsers.add_parser("capabilities", help="show adapters, actions and dependencies")
    capabilities.add_argument("slug", nargs="?")
    capabilities.add_argument("--adapter", choices=("nautilus", "nemo", "caja", "dolphin", "thunar", "pcmanfm-qt"))

    runner = subparsers.add_parser("run", help="run one action outside the file manager")
    runner.add_argument("slug")
    runner.add_argument("action")
    runner.add_argument("--path", action="append", default=[], help="local path or file:// URI (repeatable)")
    runner.add_argument("--stdin", action="store_true", help="read paths and args as JSON from stdin")
    runner.add_argument("--arg", action="append", default=[], metavar="KEY=VALUE")
    runner.add_argument("--dry-run", action="store_true", help="show the plan without changing files")
    runner.add_argument("--yes", action="store_true", help="confirm destructive actions")
    runner.add_argument("--no-strict", action="store_true", help="warn instead of failing on missing paths")

    doctor = subparsers.add_parser("doctor", help="probe dependencies")
    doctor.add_argument("--slug")
    doctor.add_argument("--adapter", choices=("nautilus", "nemo", "caja", "dolphin", "thunar", "pcmanfm-qt"))
    doctor.add_argument("--manager", choices=("apt", "dnf", "pacman", "zypper", "apk", "xbps", "eopkg"))

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    locale = resolve_locale(args.lang)
    try:
        catalog = Catalog.load(args.catalog)
    except CoreError as exc:
        _emit_error(args, exc)
        return exc.exit_code

    try:
        if args.command == "list":
            return _cmd_list(args, catalog, locale)
        if args.command == "capabilities":
            return _cmd_capabilities(args, catalog, locale)
        if args.command == "run":
            return _cmd_run(args, catalog, locale)
        if args.command == "doctor":
            return _cmd_doctor(args, catalog, locale)
    except KeyboardInterrupt:
        _emit_error(args, CoreError("interrupted"), exit_code=EXIT_CANCELLED)
        return EXIT_CANCELLED
    except CoreError as exc:
        _emit_error(args, exc)
        return exc.exit_code
    parser.error(f"unknown command: {args.command}")
    return EXIT_OK


def _cmd_list(args: argparse.Namespace, catalog: Catalog, locale: str) -> int:
    manifests = list(catalog.all())
    if args.adapter:
        manifests = [item for item in manifests if item.supports(args.adapter)]
    if args.headless:
        manifests = [item for item in manifests if item.headless_actions()]
    manifests.sort(key=lambda item: item.id)
    if args.json:
        _print_json(
            {
                "schema_version": SCHEMA_VERSION,
                "ok": True,
                "command": "list",
                "catalog_revision": catalog.revision,
                "extensions": [_summary(item, locale) for item in manifests],
            }
        )
        return EXIT_OK
    print(f"{'SLUG':24} {'VERSION':8} {'ACTIONS':7} {'ADAPTERS':28} NAME")
    for item in manifests:
        adapters = ",".join(
            f"{adapter.id}:{adapter.support}"
            for adapter in item.adapters.values()
            if adapter.support != "none"
        ) or "-"
        print(
            f"{item.id:24} {item.version:8} {len(item.headless_actions()):<7} "
            f"{adapters:28} {translate(item.name, locale)}"
        )
    print(f"\n{len(manifests)} extension(s), catalog revision {catalog.revision}")
    return EXIT_OK


def _cmd_capabilities(args: argparse.Namespace, catalog: Catalog, locale: str) -> int:
    manifests = [catalog.get(args.slug)] if args.slug else list(catalog.all())
    if args.json:
        _print_json(
            {
                "schema_version": SCHEMA_VERSION,
                "ok": True,
                "command": "capabilities",
                "catalog_revision": catalog.revision,
                "extensions": [
                    _capability_dict(item, locale, args.adapter) for item in manifests
                ],
            }
        )
        return EXIT_OK
    for item in manifests:
        print(f"{item.id} {item.version} — {translate(item.name, locale)}")
        for adapter_id in ("nautilus", "nemo", "caja", "dolphin", "thunar", "pcmanfm-qt"):
            adapter = item.adapters.get(adapter_id)
            support = adapter.support if adapter else "none"
            if args.adapter and adapter_id != args.adapter:
                continue
            print(f"  adapter {adapter_id:10} {support}")
        for action in item.actions:
            print(f"  action  {action.id:20} {translate(action.label, locale)}")
        if item.conflicts:
            print(f"  conflicts: {', '.join(item.conflicts)}")
    return EXIT_OK


def _cmd_run(args: argparse.Namespace, catalog: Catalog, locale: str) -> int:
    manifest = catalog.get(args.slug)
    paths, values = list(args.path), _parse_assignments(args.arg)
    if args.stdin:
        payload = _read_stdin()
        paths.extend(str(item) for item in payload.get("paths", ()))
        values.update({str(key): value for key, value in payload.get("args", {}).items()})
    selection = selection_from_inputs(paths)
    token = CancellationToken()
    previous = None
    try:
        previous = signal.signal(signal.SIGINT, lambda *_args: token.cancel())
    except ValueError:  # not in the main thread (tests)
        previous = None
    try:
        result = run_action(
            manifest,
            args.action,
            selection,
            values,
            token=token,
            dry_run=args.dry_run,
            confirmed=args.yes,
            strict_missing=not args.no_strict,
        )
    finally:
        if previous is not None:
            try:
                signal.signal(signal.SIGINT, previous)
            except ValueError:
                pass
    if args.json:
        _print_json(
            {
                "schema_version": SCHEMA_VERSION,
                "ok": True,
                "command": "run",
                "result": result.to_dict(),
            }
        )
    else:
        if result.output:
            print(result.output)
        for path in result.changed:
            print(path)
        for warning in result.warnings:
            print(f"warning: {warning}", file=sys.stderr)
    return EXIT_OK


def _cmd_doctor(args: argparse.Namespace, catalog: Catalog, locale: str) -> int:
    manifests = [catalog.get(args.slug)] if args.slug else list(catalog.all())
    dependencies = DependencyCatalog.load()
    manager = args.manager or detect_package_manager()
    payloads: list[dict[str, Any]] = []
    missing_total = 0
    for manifest in manifests:
        required = list(manifest.dependencies)
        if args.adapter:
            required.extend(manifest.adapter_dependencies.get(args.adapter, ()))
        statuses = dependencies.doctor(
            tuple(dict.fromkeys(required)),
            manifest.optional_dependencies,
            manager=manager,
        )
        missing = missing_required(statuses)
        missing_total += len(missing)
        payloads.append(
            {
                "slug": manifest.id,
                "name": manifest.name,
                "manager": manager,
                "dependencies": [status.to_dict() for status in statuses],
                "missing_required": [status.id for status in missing],
            }
        )
        if not args.json:
            print(f"{manifest.id} — {translate(manifest.name, locale)}")
            for status in statuses:
                mark = "ok" if status.available else ("MISSING" if status.required else "optional")
                detail = status.detail
                packages = f" [{', '.join(status.packages)}]" if status.packages else ""
                print(f"  [{mark:8}] {status.id:20} {detail}{packages}")
    if args.json:
        _print_json(
            {
                "schema_version": SCHEMA_VERSION,
                "ok": missing_total == 0,
                "command": "doctor",
                "catalog_revision": catalog.revision,
                "manager": manager,
                "extensions": payloads,
            }
        )
    return EXIT_DEPENDENCY if missing_total else EXIT_OK


def _summary(manifest: Manifest, locale: str) -> dict[str, Any]:
    return {
        "id": manifest.id,
        "name": translate(manifest.name, locale),
        "description": translate(manifest.description, locale),
        "version": manifest.version,
        "icon": manifest.icon,
        "adapters": {
            adapter_id: {
                "support": adapter.support,
                "entrypoint": adapter.entrypoint,
            }
            for adapter_id, adapter in manifest.adapters.items()
        },
        "recommendation": {
            key: value.to_dict() for key, value in manifest.recommendation.items()
        },
        "actions": [action.id for action in manifest.headless_actions()],
        "conflicts": list(manifest.conflicts),
    }


def _capability_dict(manifest: Manifest, locale: str, adapter_id: str | None) -> dict[str, Any]:
    adapters = {}
    for candidate in ("nautilus", "nemo", "caja", "dolphin", "thunar", "pcmanfm-qt"):
        if adapter_id and candidate != adapter_id:
            continue
        adapter = manifest.adapters.get(candidate)
        recommendation = manifest.recommendation.get(candidate)
        adapters[candidate] = {
            "support": adapter.support if adapter else "none",
            "entrypoint": adapter.entrypoint if adapter else None,
            "reason": adapter.reason if adapter else {},
            "recommendation": recommendation.to_dict() if recommendation else None,
        }
    return {
        "id": manifest.id,
        "name": translate(manifest.name, locale),
        "description": translate(manifest.description, locale),
        "version": manifest.version,
        "selection": manifest.selection,
        "mime": list(manifest.mime),
        "dependencies": list(manifest.dependencies),
        "optional_dependencies": list(manifest.optional_dependencies),
        "capabilities": list(manifest.capabilities),
        "adapters": adapters,
        "actions": [
            {
                "id": action.id,
                "label": translate(action.label, locale),
                "selection": action.selection,
                "args": [
                    {
                        "name": argument.name,
                        "type": argument.type,
                        "required": argument.required,
                        "default": argument.default,
                        "choices": list(argument.choices),
                    }
                    for argument in action.args
                ],
                "destructive": action.destructive,
            }
            for action in manifest.actions
        ],
        "conflicts": list(manifest.conflicts),
    }


def _parse_assignments(values: list[str]) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for item in values:
        key, separator, value = item.partition("=")
        if not separator or not key:
            raise InvalidArgument(f"--arg expects KEY=VALUE, got {item!r}")
        parsed[key] = value
    return parsed


def _read_stdin() -> dict[str, Any]:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError as exc:
        raise UsageError(f"stdin is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise UsageError("stdin JSON must be an object with 'paths' and optional 'args'")
    return payload


def _print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def _emit_error(args: argparse.Namespace, exc: CoreError, *, exit_code: int | None = None) -> None:
    code = exit_code if exit_code is not None else exc.exit_code
    if getattr(args, "json", False):
        _print_json(
            {
                "schema_version": SCHEMA_VERSION,
                "ok": False,
                "command": getattr(args, "command", None),
                "error": exc.to_dict(),
            }
        )
    else:
        print(f"error: {exc.message}", file=sys.stderr)
        if exc.details:
            print(json.dumps(exc.details, ensure_ascii=False, sort_keys=True), file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
