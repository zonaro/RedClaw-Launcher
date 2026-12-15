"""Opt-in local Nautilus Python extension import with ownership checks.

Only an explicitly selected .py file is copied. This never imports, executes,
pip-installs, updates, or runs the selected Python code on behalf of the manager.
Nautilus will execute such an extension at its next load, after user consent.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
from pathlib import Path

import adapters
import engine

STATE = engine._home("XDG_STATE_HOME", ".local/state") / "redclaw-file-tools/custom-nautilus.json"
DEST = adapters.data_home() / "nautilus-python/extensions"
NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,79}\.py$")
MAX_FILE = 4 * 1024 * 1024


def _filename(value: str) -> str:
    if not NAME.fullmatch(value) or value.startswith(".") or ".." in value:
        raise ValueError("Invalid Python extension filename.")
    return value


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load() -> dict:
    if not STATE.is_file():
        return {"items": {}}
    data = json.loads(STATE.read_text(encoding="utf-8"))
    if not isinstance(data.get("items"), dict):
        raise RuntimeError("Invalid custom extension state.")
    return data


def _save(data: dict) -> None:
    engine._atomic_write(STATE, (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode())


def inventory() -> dict:
    entries = []
    for name, item in _load()["items"].items():
        file = DEST / _filename(name)
        status = "installed" if file.is_file() and not file.is_symlink() and _digest(file.read_bytes()) == item["sha256"] else "modified"
        entries.append({"name": name, "sha256": item["sha256"], "status": status})
    return {"items": entries}


def plan(source: str) -> dict:
    path = Path(source).expanduser().resolve(strict=True)
    name = _filename(path.name)
    if not path.is_file() or path.stat().st_size > MAX_FILE:
        raise RuntimeError("Expected a Python file under the 4 MiB limit.")
    data = path.read_bytes()
    try:
        ast.parse(data.decode("utf-8-sig"), filename=name)
    except (SyntaxError, UnicodeError) as exc:
        raise ValueError(f"Invalid Python 3 source: {exc}") from exc
    dest = DEST / name
    existing = _load()["items"].get(name)
    if dest.exists() or dest.is_symlink():
        if not existing or dest.is_symlink() or _digest(dest.read_bytes()) != existing["sha256"]:
            raise RuntimeError("Unmanaged or modified extension exists at the target path.")
    return {
        "ok": True, "source": str(path), "name": name, "destination": str(dest),
        "sha256": _digest(data), "status": "installed" if existing else "not_installed",
        "requires_code_approval": True,
        "warning": "Nautilus will execute this third-party Python code as your user. Review the source before importing.",
    }


def install(source: str, *, sha256: str, confirmed: bool, approve_code: bool) -> dict:
    if not (confirmed and approve_code):
        raise ValueError("Import requires --yes and --approve-code.")
    preview = plan(source)
    if preview["sha256"] != sha256.lower():
        raise RuntimeError("Selected file changed after the installation preview.")
    dest = DEST / preview["name"]
    # Freeze exactly the bytes reviewed by the plan, to avoid a second read race.
    payload = Path(preview["source"]).read_bytes()
    if _digest(payload) != sha256.lower():
        raise RuntimeError("Selected file changed after the installation preview.")
    old = dest.read_bytes() if dest.is_file() else None
    state = _load()
    try:
        engine._atomic_write(dest, payload)
        state["items"][preview["name"]] = {"sha256": sha256.lower(), "source": preview["source"]}
        _save(state)
    except Exception:
        if old is None:
            dest.unlink(missing_ok=True)
        else:
            engine._atomic_write(dest, old)
        raise
    return {"ok": True, "name": preview["name"], "status": "installed"}


def uninstall(name: str, *, confirmed: bool) -> dict:
    if not confirmed:
        raise ValueError("Removal requires explicit --yes.")
    name = _filename(name)
    state = _load()
    item = state["items"].get(name)
    if not item:
        raise RuntimeError("This extension was not imported by RedClaw.")
    dest = DEST / name
    if not dest.is_file() or dest.is_symlink() or _digest(dest.read_bytes()) != item["sha256"]:
        raise RuntimeError("Installed extension was modified; refusing removal.")
    dest.unlink()
    del state["items"][name]
    _save(state)
    return {"ok": True, "name": name, "status": "not_installed"}
