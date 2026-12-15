"""GNOME add-on catalog, detection, and installation engine.

All logic is self-contained and uses only the Python standard library.
Network downloads are explicit and never piped to shells.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import site
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

import adapters
import engine


# ----------------------------------------------------------------------
# Catalog loading
# ----------------------------------------------------------------------


def read_catalog() -> dict:
    """Load the GNOME add-on catalog from gnome_catalog.json."""
    path = Path(__file__).with_name("gnome_catalog.json")
    return json.loads(path.read_text(encoding="utf-8"))


def get_addon(catalog: dict, slug: str) -> dict | None:
    """Find an addon by its id."""
    return next((a for a in catalog["addons"] if a["id"] == slug), None)


# ----------------------------------------------------------------------
# GNOME environment detection
# ----------------------------------------------------------------------


def gnome_environment() -> dict:
    """Detect whether a valid GNOME environment is present.

    Returns a dict with keys:
      - detected: bool
      - missing: list[str]  (subset of: gnome-shell, gnome-extensions, gnome-desktop, session-bus)
      - reason: str (human-readable English, empty when detected)
      - shell_version: str | None
    """
    missing: list[str] = []

    # Check required binaries
    if shutil.which("gnome-shell") is None:
        missing.append("gnome-shell")
    if shutil.which("gnome-extensions") is None:
        missing.append("gnome-extensions")

    # Check desktop environment (case-insensitive)
    desktop = (
        os.environ.get("XDG_CURRENT_DESKTOP", "")
        or os.environ.get("XDG_SESSION_DESKTOP", "")
    ).lower()
    if "gnome" not in desktop:
        missing.append("gnome-desktop")

    # Check D-Bus session bus
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        missing.append("session-bus")

    detected = len(missing) == 0
    reason = ""
    if not detected:
        reason = "GNOME environment not detected: " + ", ".join(missing)

    # Best-effort shell version
    shell_version = None
    if shutil.which("gnome-shell"):
        try:
            out = subprocess.run(
                ["gnome-shell", "--version"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if out.returncode == 0:
                # Output like "GNOME Shell 51.1"
                parts = out.stdout.strip().split()
                if len(parts) >= 3:
                    shell_version = parts[2]
        except Exception:
            pass

    return {
        "detected": detected,
        "missing": missing,
        "reason": reason,
        "shell_version": shell_version,
    }


# ----------------------------------------------------------------------
# Source fetching (download or offline)
# ----------------------------------------------------------------------


def _fetch_source(addon: dict, source_dir: Path | None = None) -> tuple[Path, str | None]:
    """Return (extracted_root, archive_sha256).

    If source_dir is provided, use it as the already-extracted archive root.
    Otherwise download from GitHub, verify, extract to a temp dir, and return it.
    The caller is responsible for cleaning up the temp dir when using download mode.
    """
    if source_dir is not None:
        # Offline mode: source_dir is the extracted archive root
        if not source_dir.is_dir():
            raise RuntimeError(f"Source directory does not exist: {source_dir}")
        return source_dir, None

    # Download mode
    url = addon["archive_url"].format(repo=addon["repo"], ref=addon["ref"])
    try:
        with urllib.request.urlopen(url, timeout=60) as resp:
            data = resp.read()
    except Exception as exc:
        raise RuntimeError(f"Failed to download {url}: {exc}")

    archive_sha256 = hashlib.sha256(data).hexdigest()

    # Extract to a temporary directory
    tmpdir = Path(tempfile.mkdtemp(prefix="redclaw-gnome-"))
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            # Validate members: no absolute paths, no .., no symlinks/hardlinks outside root
            members = archive.getmembers()
            for member in members:
                if member.name.startswith("/") or ".." in member.name:
                    raise RuntimeError(f"Unsafe archive member: {member.name}")
                if member.issym() or member.islnk():
                    # Check if link target escapes
                    link_target = member.linkname
                    if link_target.startswith("/") or ".." in link_target:
                        raise RuntimeError(f"Archive link escapes: {member.name} -> {link_target}")

            # Extract all
            archive.extractall(tmpdir)

        # Find the single top-level directory (repo-ref/)
        entries = list(tmpdir.iterdir())
        if len(entries) != 1 or not entries[0].is_dir():
            raise RuntimeError("Archive does not contain a single top-level directory")
        extracted_root = entries[0]
        return extracted_root, archive_sha256
    except Exception:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise


# Need to import io for BytesIO
import io


# ----------------------------------------------------------------------
# Path resolution helpers
# ----------------------------------------------------------------------


def _resolve_path(template: str, addon: dict, **extra: Any) -> Path:
    """Resolve a path template with XDG variables and addon-specific values."""
    data_home = adapters.data_home()
    config_home = adapters.config_home()
    cache_home = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    user_site = Path(site.getusersitepackages())

    replacements = {
        "{data_home}": str(data_home),
        "{config_home}": str(config_home),
        "{cache_home}": str(cache_home),
        "{user_site}": str(user_site),
        "{uuid}": addon.get("uuid") or "",
    }
    replacements.update(extra)

    result = template
    for key, value in replacements.items():
        result = result.replace(key, value)
    return Path(result).expanduser()


# ----------------------------------------------------------------------
# File operations (atomic write, sha256)
# ----------------------------------------------------------------------


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _atomic_write(path: Path, contents: bytes, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".rft-gnome-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(contents)
        os.chmod(temp, mode)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


# ----------------------------------------------------------------------
# State management (reuses engine.STATE file, adds "gnome" key)
# ----------------------------------------------------------------------


def _load_gnome_state() -> dict:
    state = engine._load_state()
    if "gnome" not in state:
        state["gnome"] = {}
    return state


def _save_gnome_state(state: dict) -> None:
    engine._save_state(state)


def _gnome_record_key(slug: str) -> str:
    return slug


# ----------------------------------------------------------------------
# Installation logic per addon kind
# ----------------------------------------------------------------------


def _install_shell_extension(
    addon: dict, source_root: Path, allow_privileged: bool
) -> dict:
    """Install a shell-extension addon. Returns record dict for state."""
    uuid = addon["uuid"]
    if not uuid:
        raise RuntimeError("Shell extension requires a uuid")

    dest_base = _resolve_path(addon["destination"], addon)
    patterns = addon["payload_patterns"]
    ext_root = source_root / patterns["extension_root"]

    if not ext_root.is_dir():
        raise RuntimeError(f"Extension root not found in archive: {ext_root}")

    files_copied: dict[str, str] = {}  # dest -> sha256
    dirs_created: list[str] = []

    # Copy files matching patterns
    for pattern in patterns["copy"]:
        # Handle glob patterns
        if "**" in pattern:
            # Recursive glob
            base_pattern = pattern.replace("/**", "")
            base_dir = ext_root / base_pattern
            if base_dir.is_dir():
                for src_file in base_dir.rglob("*"):
                    if src_file.is_file():
                        rel = src_file.relative_to(ext_root)
                        dest = dest_base / rel
                        _atomic_write(dest, src_file.read_bytes())
                        files_copied[str(dest)] = _sha(dest)
                        # Track parent dirs
                        for parent in dest.parents:
                            if parent >= dest_base:
                                pstr = str(parent)
                                if pstr not in dirs_created:
                                    dirs_created.append(pstr)
        elif "*" in pattern:
            # Simple glob in a directory
            parent_dir = ext_root / pattern.rsplit("/", 1)[0] if "/" in pattern else ext_root
            glob_pat = pattern.split("/")[-1]
            for src_file in parent_dir.glob(glob_pat):
                if src_file.is_file():
                    rel = src_file.relative_to(ext_root)
                    dest = dest_base / rel
                    _atomic_write(dest, src_file.read_bytes())
                    files_copied[str(dest)] = _sha(dest)
                    for parent in dest.parents:
                        if parent >= dest_base:
                            pstr = str(parent)
                            if pstr not in dirs_created:
                                dirs_created.append(pstr)
        else:
            # Exact file
            src_file = ext_root / pattern
            if src_file.is_file():
                rel = src_file.relative_to(ext_root)
                dest = dest_base / rel
                _atomic_write(dest, src_file.read_bytes())
                files_copied[str(dest)] = _sha(dest)
                for parent in dest.parents:
                    if parent >= dest_base:
                        pstr = str(parent)
                        if pstr not in dirs_created:
                            dirs_created.append(pstr)

    # Copy from archive root (e.g., LICENSE)
    for rel_path in patterns.get("from_archive_root", []):
        src_file = source_root / rel_path
        if src_file.is_file():
            dest = dest_base / rel_path
            _atomic_write(dest, src_file.read_bytes())
            files_copied[str(dest)] = _sha(dest)
            for parent in dest.parents:
                if parent >= dest_base:
                    pstr = str(parent)
                    if pstr not in dirs_created:
                        dirs_created.append(pstr)

    # Post-install steps
    schemas_dir = dest_base / "schemas"
    if schemas_dir.is_dir():
        subprocess.run(["glib-compile-schemas", str(schemas_dir)], check=False, timeout=30)

    # Enable extension
    subprocess.run(["gnome-extensions", "enable", uuid], check=False, timeout=30)

    return {
        "kind": "shell-extension",
        "repo": addon["repo"],
        "ref": addon["ref"],
        "archive_sha256": None,  # filled by caller
        "source": "download",  # filled by caller
        "installed_at": "",  # filled by caller
        "files": files_copied,
        "dirs": dirs_created,
        "privileged_files": [],
    }


def _install_search_provider(
    addon: dict, source_root: Path, allow_privileged: bool
) -> tuple[dict, bool]:
    """Install the web-search-provider addon.

    Returns (record_dict, privileged_pending).
    """
    patterns = addon["payload_patterns"]
    pkg_root = source_root / patterns["python_package_root"]

    if not pkg_root.is_dir():
        raise RuntimeError(f"Python package root not found: {pkg_root}")

    files_copied: dict[str, str] = {}
    dirs_created: list[str] = []
    privileged_files: list[str] = []
    privileged_hashes: dict[str, str] = {}
    privileged_pending = False

    # 1. Copy Python package to user site-packages
    dest_pkg = _resolve_path(addon["destination"], addon)
    for src_file in pkg_root.rglob("*"):
        if src_file.is_file() and "__pycache__" not in src_file.parts:
            rel = src_file.relative_to(pkg_root)
            dest = dest_pkg / rel
            _atomic_write(dest, src_file.read_bytes())
            files_copied[str(dest)] = _sha(dest)
            for parent in dest.parents:
                if parent >= dest_pkg:
                    pstr = str(parent)
                    if pstr not in dirs_created:
                        dirs_created.append(pstr)

    # 2. Create wrapper scripts in ~/.local/bin
    bin_dir = _resolve_path(addon["wrappers"]["bin_dir"], addon)
    bin_dir.mkdir(parents=True, exist_ok=True)
    python3 = sys.executable or "python3"

    for wrapper in addon["wrappers"]["scripts"]:
        name = wrapper["name"]
        module = wrapper["module"]
        func = wrapper.get("function")
        if func not in (None, "main"):
            raise RuntimeError(f"Unsupported Python entrypoint: {func}")
        # Python -m executes the module's __main__ guard. A callable name is
        # not a submodule (config_app.main would be an invalid module path).
        content = f'#!/bin/sh\nexec "{python3}" -m {module} "$@"\n'
        dest = bin_dir / name
        _atomic_write(dest, content.encode(), 0o755)
        files_copied[str(dest)] = _sha(dest)
        if str(bin_dir) not in dirs_created:
            dirs_created.append(str(bin_dir))

    # 3. Install data files
    data_files = patterns["data_files"]
    for src_rel, dest_template in data_files.items():
        src_file = source_root / src_rel
        if not src_file.is_file():
            raise RuntimeError(f"Data file not found in archive: {src_file}")
        dest_dir = _resolve_path(dest_template, addon)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_file = dest_dir / Path(src_rel).name

        # Special handling for desktop file: substitute wrapper path
        if src_rel.endswith(".desktop"):
            content = src_file.read_text(encoding="utf-8")
            config_wrapper = bin_dir / "gnome-web-search-provider-config"
            content = content.replace(
                "/usr/local/bin/gnome-web-search-provider-config", str(config_wrapper)
            )
            _atomic_write(dest_file, content.encode())
        elif src_rel.endswith(".service"):
            content = src_file.read_text(encoding="utf-8")
            main_wrapper = bin_dir / "gnome-web-search-provider"
            content = content.replace(
                "/usr/local/bin/gnome-web-search-provider", str(main_wrapper)
            )
            _atomic_write(dest_file, content.encode())
        else:
            _atomic_write(dest_file, src_file.read_bytes())

        files_copied[str(dest_file)] = _sha(dest_file)
        for parent in dest_file.parents:
            if parent >= dest_dir:
                pstr = str(parent)
                if pstr not in dirs_created:
                    dirs_created.append(pstr)

    # 4. Compile schemas
    schemas_dir = _resolve_path("{data_home}/glib-2.0/schemas/", addon)
    if schemas_dir.is_dir():
        subprocess.run(["glib-compile-schemas", str(schemas_dir)], check=False, timeout=30)

    # 5. Update desktop database
    apps_dir = _resolve_path("{data_home}/applications/", addon)
    if apps_dir.is_dir() and shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(apps_dir)], check=False, timeout=30)

    # 6. Privileged step: copy .ini to system directory
    ini_source = _resolve_path("{data_home}/gnome-shell/search-providers/org.gnome.WebSearch.SearchProvider.ini", addon)
    privileged_dest = Path(addon["privileged_destination"])
    if allow_privileged:
        try:
            subprocess.run(
                ["pkexec", "install", "-D", "-m", "644", str(ini_source), str(privileged_dest)],
                check=True,
                timeout=30,
            )
            privileged_files.append(str(privileged_dest))
            privileged_hashes[str(privileged_dest)] = _sha(privileged_dest)
        except (OSError, subprocess.CalledProcessError) as exc:
            # A rejected PolicyKit dialog must not leave an unowned partial
            # installation in ~/.local that would block every retry.
            for name in files_copied:
                Path(name).unlink(missing_ok=True)
            for name in sorted(dirs_created, key=len, reverse=True):
                try:
                    Path(name).rmdir()
                except OSError:
                    pass
            raise RuntimeError(f"Privileged registration failed (pkexec): {exc}") from exc
    else:
        privileged_pending = True

    record = {
        "kind": "search-provider",
        "repo": addon["repo"],
        "ref": addon["ref"],
        "archive_sha256": None,  # filled by caller
        "source": "download",  # filled by caller
        "installed_at": "",  # filled by caller
        "files": files_copied,
        "dirs": dirs_created,
        "privileged_files": privileged_files,
        "privileged_hashes": privileged_hashes,
        "privileged_pending": privileged_pending,
    }
    return record, privileged_pending


def _uninstall_shell_extension(addon: dict, record: dict, allow_privileged: bool) -> None:
    """Uninstall a shell-extension addon."""
    uuid = addon["uuid"]
    # Disable first
    subprocess.run(["gnome-extensions", "disable", uuid], check=False, timeout=30)

    # Remove tracked files
    for file_path in record.get("files", {}):
        Path(file_path).unlink(missing_ok=True)

    # Remove tracked directories (deepest first)
    for dir_path in sorted(record.get("dirs", []), key=len, reverse=True):
        try:
            Path(dir_path).rmdir()
        except OSError:
            pass  # Not empty or doesn't exist


def _uninstall_search_provider(addon: dict, record: dict, allow_privileged: bool) -> None:
    """Uninstall the web-search-provider addon."""
    privileged = record.get("privileged_files", [])
    if privileged:
        if not allow_privileged:
            raise RuntimeError("System registration removal requires explicit approval.")
        for name in privileged:
            expected = record.get("privileged_hashes", {}).get(name)
            file = Path(name)
            if not expected or file.is_symlink() or not file.is_file() or _sha(file) != expected:
                raise RuntimeError("System registration was changed or not checksum-tracked; remove it manually.")
        for name in privileged:
            try:
                subprocess.run(["pkexec", "rm", "--", name], check=True, timeout=30)
            except (OSError, subprocess.CalledProcessError) as exc:
                raise RuntimeError(f"Could not remove system search provider registration: {exc}") from exc
    # Remove tracked files
    for file_path in record.get("files", {}):
        Path(file_path).unlink(missing_ok=True)

    # Remove tracked directories (deepest first)
    for dir_path in sorted(record.get("dirs", []), key=len, reverse=True):
        try:
            Path(dir_path).rmdir()
        except OSError:
            pass

    # Recompile schemas
    schemas_dir = _resolve_path("{data_home}/glib-2.0/schemas/", addon)
    if schemas_dir.is_dir():
        subprocess.run(["glib-compile-schemas", str(schemas_dir)], check=False, timeout=30)

    # Update desktop database
    apps_dir = _resolve_path("{data_home}/applications/", addon)
    if apps_dir.is_dir() and shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(apps_dir)], check=False, timeout=30)

    # User settings and saved search preferences are intentionally preserved.


# ----------------------------------------------------------------------
# Public API
# ----------------------------------------------------------------------


def inventory() -> dict:
    """Return the GNOME add-on inventory for the CLI/UI."""
    env = gnome_environment()
    catalog = read_catalog()
    state = _load_gnome_state()

    addons_list = []
    for addon in catalog["addons"]:
        slug = addon["id"]
        record = state["gnome"].get(slug)
        status = "not_installed"
        enabled = None

        if record:
            # Check if files still match
            modified = False
            for dest, expected_sha in record.get("files", {}).items():
                path = Path(dest)
                if not path.is_file() or _sha(path) != expected_sha:
                    modified = True
                    break
            if not modified:
                for dest, expected_sha in record.get("privileged_hashes", {}).items():
                    path = Path(dest)
                    if path.is_symlink() or not path.is_file() or _sha(path) != expected_sha:
                        modified = True
                        break
            if modified:
                status = "modified"
            elif record.get("enabled", True) is False:
                status = "disabled"
            else:
                status = "installed"
            enabled = record.get("enabled", True)
        else:
            # Check for external installation
            if addon["kind"] == "shell-extension":
                uuid = addon["uuid"]
                ext_path = adapters.data_home() / "gnome-shell/extensions" / uuid
                if ext_path.is_dir():
                    # Check if managed by gnome-extensions
                    try:
                        out = subprocess.run(
                            ["gnome-extensions", "list", "--enabled"],
                            capture_output=True,
                            text=True,
                            timeout=10,
                        )
                        enabled_ext = out.stdout.strip().split()
                        is_enabled = uuid in enabled_ext
                        status = "external"
                        enabled = is_enabled
                    except Exception:
                        status = "external"
                        enabled = None
            elif addon["kind"] == "search-provider":
                ini_path = _resolve_path(
                    "{data_home}/gnome-shell/search-providers/org.gnome.WebSearch.SearchProvider.ini",
                    addon,
                )
                system_ini = Path(addon["privileged_destination"])
                if ini_path.is_file() or system_ini.is_file():
                    status = "external"
                    enabled = True

        # Localized name/description
        lang = engine.extension_language()
        name = addon["name"].get(lang, addon["name"].get("en", slug))
        description = addon["description"].get(lang, addon["description"].get("en", ""))

        addons_list.append({
            "id": slug,
            "name": name,
            "description": description,
            "category": addon["category"],
            "kind": addon["kind"],
            "repo": addon["repo"],
            "ref": addon["ref"],
            "uuid": addon.get("uuid"),
            "status": status,
            "enabled": enabled,
            "requires_network": addon.get("requires_network", False),
            "privileged_step": addon.get("privileged_step", False),
            "restart_hint": addon.get("restart_hint", "none"),
            "privileged_pending": record.get("privileged_pending", False) if record else False,
        })

    return {
        "detected": env["detected"],
        "missing": env["missing"],
        "reason": env["reason"],
        "shell_version": env["shell_version"],
        "addons": addons_list,
    }


def plan(slug: str, source_dir: Path | None = None) -> dict:
    """Return an installation plan for the given addon."""
    env = gnome_environment()
    if not env["detected"]:
        raise RuntimeError(f"GNOME environment not detected: {', '.join(env['missing'])}")

    catalog = read_catalog()
    addon = get_addon(catalog, slug)
    if addon is None:
        raise ValueError(f"Unknown addon: {slug}")

    state = _load_gnome_state()
    record = state["gnome"].get(slug)

    # Determine current status
    status = "not_installed"
    if record:
        modified = False
        for dest, expected_sha in record.get("files", {}).items():
            path = Path(dest)
            if not path.is_file() or _sha(path) != expected_sha:
                modified = True
                break
        if not modified:
            for dest, expected_sha in record.get("privileged_hashes", {}).items():
                path = Path(dest)
                if path.is_symlink() or not path.is_file() or _sha(path) != expected_sha:
                    modified = True
                    break
        if modified:
            status = "modified"
        elif record.get("enabled", True) is False:
            status = "disabled"
        else:
            status = "installed"
    else:
        # Check external
        if addon["kind"] == "shell-extension":
            uuid = addon["uuid"]
            ext_path = adapters.data_home() / "gnome-shell/extensions" / uuid
            if ext_path.is_dir():
                status = "external"
        elif addon["kind"] == "search-provider":
            ini_path = _resolve_path(
                "{data_home}/gnome-shell/search-providers/org.gnome.WebSearch.SearchProvider.ini",
                addon,
            )
            if ini_path.is_file() or Path(addon["privileged_destination"]).is_file():
                status = "external"

    if status in ("external", "modified"):
        raise RuntimeError(f"Cannot plan: addon status is {status}")

    # Build download info
    download_url = addon["archive_url"].format(repo=addon["repo"], ref=addon["ref"])

    # Build steps
    steps = []
    for step in addon.get("install_steps", []):
        steps.append({
            "id": step["id"],
            "label": step["label"],
            "privileged": step["privileged"],
        })

    privileged_required = any(s["privileged"] for s in steps)

    return {
        "ok": True,
        "detected": True,
        "addon": {
            "id": addon["id"],
            "name": addon["name"],
            "description": addon["description"],
            "category": addon["category"],
            "kind": addon["kind"],
            "repo": addon["repo"],
            "ref": addon["ref"],
            "uuid": addon.get("uuid"),
        },
        "download": {
            "repo": addon["repo"],
            "ref": addon["ref"],
            "url": download_url,
        },
        "steps": steps,
        "privileged_required": privileged_required,
        "status": status,
    }


def install(slug: str, *, confirmed: bool, approve_download: bool, allow_privileged: bool, source_dir: Path | None = None) -> dict:
    """Install a GNOME addon."""
    if not confirmed:
        raise ValueError("Installation requires explicit --yes confirmation.")
    if source_dir is None and not approve_download:
        raise ValueError("GitHub source download requires explicit --approve-download.")

    env = gnome_environment()
    if not env["detected"]:
        raise RuntimeError(f"GNOME environment not detected: {', '.join(env['missing'])}")

    catalog = read_catalog()
    addon = get_addon(catalog, slug)
    if addon is None:
        raise ValueError(f"Unknown addon: {slug}")

    state = _load_gnome_state()
    if slug in state["gnome"]:
        raise RuntimeError("Addon already installed. Uninstall first or use enable/disable.")

    # Check for external installation
    if addon["kind"] == "shell-extension":
        uuid = addon["uuid"]
        ext_path = adapters.data_home() / "gnome-shell/extensions" / uuid
        if ext_path.is_dir():
            raise RuntimeError("An unmanaged GNOME Shell extension already exists at " + str(ext_path) + ". Refusing to overwrite it.")
    elif addon["kind"] == "search-provider":
        ini_path = _resolve_path(
            "{data_home}/gnome-shell/search-providers/org.gnome.WebSearch.SearchProvider.ini",
            addon,
        )
        system_ini = Path(addon["privileged_destination"])
        if ini_path.is_file() or system_ini.is_file():
            raise RuntimeError("An unmanaged GNOME search provider exists; refusing to overwrite it.")

    # Fetch source
    extracted_root, archive_sha256 = _fetch_source(addon, source_dir)
    source_type = "local" if source_dir else "download"

    # Track changes for rollback
    changed_files: list[Path] = []
    created_dirs: list[Path] = []

    def track_write(path: Path):
        if path not in changed_files:
            changed_files.append(path)
        for parent in path.parents:
            if parent not in created_dirs:
                created_dirs.append(parent)

    # Monkey-patch _atomic_write to track
    original_atomic_write = _atomic_write

    def tracking_atomic_write(path: Path, contents: bytes, mode: int = 0o644) -> None:
        original_atomic_write(path, contents, mode)
        track_write(path)

    # We'll use the original but manually track in the install functions

    try:
        from datetime import datetime
        installed_at = datetime.now().isoformat()

        if addon["kind"] == "shell-extension":
            record = _install_shell_extension(addon, extracted_root, allow_privileged)
        elif addon["kind"] == "search-provider":
            record, privileged_pending = _install_search_provider(addon, extracted_root, allow_privileged)
        else:
            raise RuntimeError(f"Unknown addon kind: {addon['kind']}")

        record["archive_sha256"] = archive_sha256
        record["source"] = source_type
        record["installed_at"] = installed_at
        record["enabled"] = True

        state["gnome"][slug] = record
        _save_gnome_state(state)

        result = {"ok": True, "slug": slug, "status": "installed", "record": record}
        if addon["kind"] == "search-provider" and privileged_pending:
            result["privileged_pending"] = True
            result["manual_command"] = f"pkexec install -D -m 644 {_resolve_path('{data_home}/gnome-shell/search-providers/org.gnome.WebSearch.SearchProvider.ini', addon)} {addon['privileged_destination']}"
        return result

    except Exception:
        # Rollback: remove created files
        for path in reversed(changed_files):
            path.unlink(missing_ok=True)
        for path in sorted(created_dirs, key=lambda p: len(p.parts), reverse=True):
            try:
                path.rmdir()
            except OSError:
                pass
        raise
    finally:
        # Clean up temp dir if we downloaded
        if source_dir is None and extracted_root.parent.name.startswith("redclaw-gnome-"):
            shutil.rmtree(extracted_root.parent, ignore_errors=True)


def uninstall(slug: str, *, confirmed: bool, allow_privileged: bool, source_dir: Path | None = None) -> dict:
    """Uninstall a GNOME addon."""
    if not confirmed:
        raise ValueError("Uninstallation requires explicit --yes confirmation.")

    env = gnome_environment()
    if not env["detected"]:
        raise RuntimeError(f"GNOME environment not detected: {', '.join(env['missing'])}")

    catalog = read_catalog()
    addon = get_addon(catalog, slug)
    if addon is None:
        raise ValueError(f"Unknown addon: {slug}")

    state = _load_gnome_state()
    record = state["gnome"].get(slug)
    if record is None:
        raise ValueError(f"No managed installation found for {slug}")

    # Check for modifications
    modified = False
    for dest, expected_sha in record.get("files", {}).items():
        path = Path(dest)
        if not path.is_file() or _sha(path) != expected_sha:
            modified = True
            break
    if not modified:
        for dest, expected_sha in record.get("privileged_hashes", {}).items():
            path = Path(dest)
            if path.is_symlink() or not path.is_file() or _sha(path) != expected_sha:
                modified = True
                break
    if modified:
        raise RuntimeError("Installed addon was modified; refusing to remove it.")

    try:
        if addon["kind"] == "shell-extension":
            _uninstall_shell_extension(addon, record, allow_privileged)
        elif addon["kind"] == "search-provider":
            _uninstall_search_provider(addon, record, allow_privileged)
        else:
            raise RuntimeError(f"Unknown addon kind: {addon['kind']}")

        del state["gnome"][slug]
        _save_gnome_state(state)

        return {"ok": True, "slug": slug, "status": "not_installed"}

    except Exception:
        # On uninstall failure, we don't rollback (state is already inconsistent)
        # But we don't delete the state record either
        raise


def set_enabled(slug: str, *, enabled: bool, confirmed: bool) -> dict:
    """Enable or disable a GNOME addon."""
    if not confirmed:
        raise ValueError("Changing addon state requires explicit --yes confirmation.")

    env = gnome_environment()
    if not env["detected"]:
        raise RuntimeError(f"GNOME environment not detected: {', '.join(env['missing'])}")

    catalog = read_catalog()
    addon = get_addon(catalog, slug)
    if addon is None:
        raise ValueError(f"Unknown addon: {slug}")

    state = _load_gnome_state()
    record = state["gnome"].get(slug)
    if record is None:
        raise ValueError(f"No managed installation found for {slug}")

    current_enabled = record.get("enabled", True)
    if current_enabled == enabled:
        return {"ok": True, "slug": slug, "status": "installed" if enabled else "disabled"}

    if addon["kind"] == "shell-extension":
        uuid = addon["uuid"]
        if enabled:
            subprocess.run(["gnome-extensions", "enable", uuid], check=True, timeout=30)
        else:
            subprocess.run(["gnome-extensions", "disable", uuid], check=True, timeout=30)
        record["enabled"] = enabled
        _save_gnome_state(state)
        return {"ok": True, "slug": slug, "status": "installed" if enabled else "disabled"}
    elif addon["kind"] == "search-provider":
        # Search providers don't have enable/disable in the same sense
        # They are either installed (available) or not
        return {"ok": True, "slug": slug, "status": "installed"}
    else:
        raise RuntimeError(f"Unknown addon kind: {addon['kind']}")