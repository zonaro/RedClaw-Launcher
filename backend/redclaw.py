#!/usr/bin/env python3
"""RedClaw Launcher JSON CLI. Host Python; independent from any AppImage lifetime."""
from __future__ import annotations

import argparse
import json
import os
import sys

import engine
import gnome
import portable
import projects
import custom_nautilus
import scrcpy_installer
import appimage_grab


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="redclaw-file-tools",
        description="Manage RedClaw Launcher extensions per file manager")
    parser.add_argument("--json", action="store_true", help="Machine-readable output")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("inventory")
    sub.add_parser("list")
    sub.add_parser("doctor")
    sub.add_parser("version")
    language_command = sub.add_parser("language")
    language_command.add_argument("--set", default=None)
    legacy_remove = sub.add_parser("retire-legacy-manager")
    legacy_remove.add_argument("--yes", action="store_true")
    for cmd in ("plan", "install", "uninstall", "enable", "disable", "adopt"):
        command = sub.add_parser(cmd)
        command.add_argument("--fm", required=True, choices=engine.SUPPORTED)
        command.add_argument("--slug", required=True)
        if cmd != "plan":
            command.add_argument("--yes", action="store_true")
        if cmd == "install":
            command.add_argument("--install-deps", action="store_true")
    operation = sub.add_parser("run")
    operation.add_argument("slug")
    operation.add_argument("action")
    operation.add_argument("paths", nargs="*")
    for cmd in ("gnome-install", "gnome-uninstall"):
        command = sub.add_parser(cmd)
        command.add_argument("--slug", required=True)
        command.add_argument("--yes", action="store_true")
        command.add_argument("--approve-download", action="store_true")
        command.add_argument("--allow-privileged", action="store_true")
    for cmd in ("gnome-enable", "gnome-disable"):
        command = sub.add_parser(cmd)
        command.add_argument("--slug", required=True)
        command.add_argument("--yes", action="store_true")
    sub.add_parser("gnome-inventory")
    gnome_plan = sub.add_parser("gnome-plan")
    gnome_plan.add_argument("--slug", required=True)
    sub.add_parser("projects-discover")
    projects_plan = sub.add_parser("projects-plan")
    projects_plan.add_argument("--repo", required=True)
    projects_install = sub.add_parser("projects-install")
    projects_install.add_argument("--repo", required=True)
    projects_install.add_argument("--tag", required=True)
    projects_install.add_argument("--sha256", required=True)
    projects_install.add_argument("--yes", action="store_true")
    projects_install.add_argument("--approve-download", action="store_true")
    projects_uninstall = sub.add_parser("projects-uninstall")
    projects_uninstall.add_argument("--repo", required=True)
    projects_uninstall.add_argument("--yes", action="store_true")
    for command_name in ("projects-register", "projects-unregister"):
        command = sub.add_parser(command_name)
        command.add_argument("--repo", required=True)
        command.add_argument("--yes", action="store_true")
    custom_plan = sub.add_parser("custom-nautilus-plan")
    custom_plan.add_argument("--source", required=True)
    custom_install = sub.add_parser("custom-nautilus-install")
    custom_install.add_argument("--source", required=True)
    custom_install.add_argument("--sha256", required=True)
    custom_install.add_argument("--yes", action="store_true")
    custom_install.add_argument("--approve-code", action="store_true")
    custom_remove = sub.add_parser("custom-nautilus-uninstall")
    custom_remove.add_argument("--name", required=True)
    custom_remove.add_argument("--yes", action="store_true")
    sub.add_parser("scrcpy-status")
    sub.add_parser("scrcpy-plan")
    scrcpy_install = sub.add_parser("scrcpy-install")
    scrcpy_install.add_argument("--tag", required=True)
    scrcpy_install.add_argument("--yes", action="store_true")
    scrcpy_install.add_argument("--approve-download", action="store_true")
    scrcpy_uninstall = sub.add_parser("scrcpy-uninstall")
    scrcpy_uninstall.add_argument("--yes", action="store_true")
    sub.add_parser("appimage-grab-status")
    sub.add_parser("appimage-grab-plan")
    grab_install = sub.add_parser("appimage-grab-install")
    grab_install.add_argument("--revision", required=True)
    grab_install.add_argument("--yes", action="store_true")
    grab_install.add_argument("--approve-code", action="store_true")
    grab_uninstall = sub.add_parser("appimage-grab-uninstall")
    grab_uninstall.add_argument("--yes", action="store_true")
    args = parser.parse_args(argv)
    as_json = args.json
    try:
        if args.command == "inventory":
            data = engine.inventory()
        elif args.command == "list":
            catalog = engine.read_catalog()
            data = {"extensions": catalog["extensions"],
                    "file_managers": catalog["file_managers"]}
        elif args.command == "doctor":
            catalog = engine.read_catalog()
            fms = engine.detect_file_managers(catalog)
            data = {"file_managers": fms, "environment": {
                "python3": sys.version.split()[0],
                "state_path": str(engine.STATE),
                "payload_exists": engine.payload_dir().is_dir(),
            }}
        elif args.command == "version":
            data = {"product": "RedClaw Launcher",
                    "version": os.environ.get("REDCLAW_VERSION", "development")}
        elif args.command == "language":
            data = engine.set_extension_language(args.set) if args.set is not None else {
                "language": engine.extension_language()
            }
        elif args.command == "plan":
            data = engine.plan(args.fm, args.slug)
        elif args.command == "install":
            data = engine.install(args.fm, args.slug, install_deps=args.install_deps,
                                  confirmed=args.yes)
        elif args.command == "uninstall":
            data = engine.uninstall(args.fm, args.slug, confirmed=args.yes)
        elif args.command in ("enable", "disable"):
            data = engine.set_enabled(args.fm, args.slug,
                                      enabled=args.command == "enable",
                                      confirmed=args.yes)
        elif args.command == "adopt":
            data = engine.adopt_legacy(args.fm, args.slug, confirmed=args.yes)
        elif args.command == "retire-legacy-manager":
            data = engine.retire_legacy_manager(confirmed=args.yes)
        elif args.command == "gnome-inventory":
            data = gnome.inventory()
        elif args.command == "gnome-plan":
            data = gnome.plan(args.slug)
        elif args.command == "gnome-install":
            data = gnome.install(args.slug, confirmed=args.yes,
                                 approve_download=args.approve_download,
                                 allow_privileged=args.allow_privileged)
        elif args.command == "gnome-uninstall":
            data = gnome.uninstall(args.slug, confirmed=args.yes,
                                   allow_privileged=args.allow_privileged)
        elif args.command == "gnome-enable":
            data = gnome.set_enabled(args.slug, enabled=True, confirmed=args.yes)
        elif args.command == "gnome-disable":
            data = gnome.set_enabled(args.slug, enabled=False, confirmed=args.yes)
        elif args.command == "appimage-grab-status":
            data = appimage_grab.status()
        elif args.command == "appimage-grab-plan":
            data = appimage_grab.plan()
        elif args.command == "appimage-grab-install":
            data = appimage_grab.install(args.revision, confirmed=args.yes,
                                         approve_code=args.approve_code)
        elif args.command == "appimage-grab-uninstall":
            data = appimage_grab.uninstall(confirmed=args.yes)
        elif args.command == "scrcpy-status":
            data = scrcpy_installer.status()
        elif args.command == "scrcpy-plan":
            data = scrcpy_installer.plan()
        elif args.command == "scrcpy-install":
            data = scrcpy_installer.install(args.tag, confirmed=args.yes,
                                            approve_download=args.approve_download)
        elif args.command == "scrcpy-uninstall":
            data = scrcpy_installer.uninstall(confirmed=args.yes)
        elif args.command == "projects-discover":
            data = projects.discover()
        elif args.command == "projects-register":
            data = projects.register(args.repo, confirmed=args.yes)
        elif args.command == "projects-unregister":
            data = projects.unregister(args.repo, confirmed=args.yes)
        elif args.command == "projects-plan":
            data = projects.plan(args.repo)
        elif args.command == "projects-install":
            data = projects.install(args.repo, tag=args.tag, sha256=args.sha256,
                                    confirmed=args.yes, approve_download=args.approve_download)
        elif args.command == "projects-uninstall":
            data = projects.uninstall(args.repo, confirmed=args.yes)
        elif args.command == "custom-nautilus-plan":
            data = custom_nautilus.plan(args.source)
        elif args.command == "custom-nautilus-install":
            data = custom_nautilus.install(args.source, sha256=args.sha256,
                 confirmed=args.yes, approve_code=args.approve_code)
        elif args.command == "custom-nautilus-uninstall":
            data = custom_nautilus.uninstall(args.name, confirmed=args.yes)
        else:
            data = {"ok": True, "outputs": portable.run(args.slug, args.action, args.paths)}
        if as_json:
            print(json.dumps(data, ensure_ascii=False))
        else:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError, KeyError, portable.ActionError) as exc:
        if as_json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        else:
            print(f"RedClaw Launcher: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
