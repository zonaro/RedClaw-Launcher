"""Install explicitly approved AppImage releases from zonaro/redclaw-hub repositories.

No remote install scripts, package-manager hooks or root operations are run.
Discovery is metadata-only; downloads require a preview, confirmation and SHA256.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import platform
import re
import urllib.parse
import urllib.request

import engine

OWNER = "zonaro"
TOPIC = "redclaw-hub"
DISCONTINUED = {"jolven", "jolven-iso"}
MAX_BYTES = 512 * 1024 * 1024
REPO_PATTERN = re.compile(r"^[a-zA-Z0-9_.-]{1,100}$")
HEX_PATTERN = re.compile(r"^[0-9a-fA-F]{64}$")
STATE = engine._home("XDG_STATE_HOME", ".local/state") / "redclaw-file-tools/projects.json"
DEST = engine._home("XDG_DATA_HOME", ".local/share") / "redclaw-file-tools/projects"
APPLICATIONS = engine._home("XDG_DATA_HOME", ".local/share") / "applications"


def _get(url: str, limit: int = 2 * 1024 * 1024) -> bytes:
    req = urllib.request.Request(url, headers={
        "User-Agent": "RedClaw-Launcher/1.0",
        "Accept": "application/vnd.github+json" if url.startswith("https://api.github.com/") else "application/octet-stream",
    })
    with urllib.request.urlopen(req, timeout=25) as response:
        size = response.headers.get("Content-Length")
        if size and int(size) > limit:
            raise RuntimeError("Download is larger than the allowed size.")
        data = response.read(limit + 1)
    if len(data) > limit:
        raise RuntimeError("Download is larger than the allowed size.")
    return data


def _json(url: str) -> dict:
    return json.loads(_get(url).decode("utf-8"))


def _repo_name(name: str) -> str:
    if name.startswith(OWNER + "/"):
        name = name[len(OWNER) + 1:]
    if not REPO_PATTERN.fullmatch(name) or name in (".", ".."):
        raise ValueError("Invalid repository name.")
    return name


def _repository(name: str, *, require_listed: bool = True) -> dict:
    name = _repo_name(name)
    if name.lower() in DISCONTINUED:
        raise ValueError("Este projeto foi descontinuado e não é distribuído pelo RedClaw.")
    repo = _json(f"https://api.github.com/repos/{OWNER}/{name}")
    if (repo.get("owner", {}).get("login", "").lower() != OWNER
            or repo.get("name", "").lower() != name.lower()
            or repo.get("private") or repo.get("archived")):
        raise RuntimeError("Repository is not a public zonaro project.")
    if require_listed and TOPIC not in repo.get("topics", []) and name not in _state()["pinned"]:
        raise RuntimeError("Add this repository to your RedClaw list before installing it.")
    return repo


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _state() -> dict:
    if not STATE.is_file():
        return {"installed": {}, "pinned": []}
    data = json.loads(STATE.read_text(encoding="utf-8"))
    if not isinstance(data.get("installed"), dict):
        raise RuntimeError("Invalid project installation state.")
    if not isinstance(data.get("pinned", []), list):
        raise RuntimeError("Invalid pinned-project state.")
    data.setdefault("pinned", [])
    return data


def _save(state: dict) -> None:
    engine._atomic_write(STATE, (json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode())


def _artifact(name: str) -> tuple[str, str, str, str] | None:
    release = _json(f"https://api.github.com/repos/{OWNER}/{name}/releases/latest")
    if release.get("draft") or release.get("prerelease"):
        raise RuntimeError("Latest release is not stable.")
    tag = release.get("tag_name", "")
    machine = platform.machine().lower()
    acceptable = ("aarch64", "arm64") if machine in ("aarch64", "arm64") else ("x86_64", "amd64") if machine in ("x86_64", "amd64") else ()
    assets = release.get("assets", [])
    binaries = [a for a in assets if a.get("name", "").lower().endswith(".appimage") and
                any(arch in a.get("name", "").lower() for arch in acceptable)]
    if len(binaries) != 1:
        return None
    binary = binaries[0]
    asset_name = binary["name"]
    if "/" in asset_name or "\\\\" in asset_name or asset_name in (".", ".."):
        raise RuntimeError("Invalid release asset name.")
    checksum_assets = [a for a in assets if a.get("name") in (asset_name + ".sha256", "SHA256SUMS", "sha256sums.txt")]
    if not checksum_assets:
        return None
    checksum_text = _get(checksum_assets[0]["browser_download_url"], 512 * 1024).decode("utf-8")
    checksum = None
    for line in checksum_text.splitlines():
        fields = line.strip().split()
        if fields and HEX_PATTERN.fullmatch(fields[0]) and (len(fields) == 1 or fields[-1].lstrip("*") == asset_name):
            checksum = fields[0].lower()
            break
    if not checksum:
        return None
    url = binary["browser_download_url"]
    prefix = f"https://github.com/{OWNER}/{name}/releases/download/"
    if not url.startswith(prefix) or "/" not in url[len(prefix):]:
        raise RuntimeError("Release download is not hosted under the expected repository.")
    if binary.get("size", 0) > MAX_BYTES:
        raise RuntimeError("AppImage exceeds size limit.")
    return (tag, url, asset_name, checksum)


def register(name: str, *, confirmed: bool) -> dict:
    """Opt into an untagged public zonaro repo locally; never change GitHub topics."""
    if not confirmed:
        raise ValueError("Registration requires --yes.")
    repo = _repository(name, require_listed=False)
    name = _repo_name(repo["name"])
    state = _state()
    if name not in state["pinned"]:
        state["pinned"].append(name)
        _save(state)
    return {"ok": True, "id": name, "status": "registered"}


def unregister(name: str, *, confirmed: bool) -> dict:
    if not confirmed:
        raise ValueError("Unregistration requires --yes.")
    name = _repo_name(name)
    state = _state()
    if name in state["installed"]:
        raise RuntimeError("Uninstall the managed AppImage before removing this project from the list.")
    state["pinned"] = [value for value in state["pinned"] if value != name]
    _save(state)
    return {"ok": True, "id": name, "status": "unregistered"}


def discover() -> dict:
    """List topic-matched and explicitly registered repositories. Metadata only."""
    query = urllib.parse.quote(f"user:{OWNER} topic:{TOPIC} archived:false")
    response = _json(f"https://api.github.com/search/repositories?q={query}&per_page=100")
    state = _state()
    sources = {repo["name"]: repo for repo in response.get("items", [])
               if repo.get("owner",{}).get("login","").lower() == OWNER
               and repo.get("name", "").lower() not in DISCONTINUED}
    for name in state["pinned"]:
        if name.lower() in DISCONTINUED:
            continue
        if name not in sources:
            sources[name] = _repository(name, require_listed=False)
    installed = state["installed"]
    projects = []
    for repo in sources.values():
        if repo.get("owner", {}).get("login", "").lower() != OWNER or repo.get("archived"):
            continue
        name = _repo_name(repo["name"])
        owned = installed.get(name)
        status = "not_installed"
        if owned:
            executable = Path(owned["path"])
            desktop = Path(owned["desktop"])
            status = "installed" if (executable.is_file() and desktop.is_file() and
                      _digest(executable) == owned["digest"] and
                      _digest(desktop) == owned["desktop_digest"]) else "modified"
        projects.append({
            "id": name, "name": repo["name"], "description": repo.get("description") or "",
            "url": repo.get("html_url", ""), "status": status,
            "installed_tag": owned.get("tag") if owned else None,
            "pinned": name in state["pinned"],
            "type": "AppImage (quando houver release e checksum)",
        })
    return {"ok": True, "projects": projects, "topic": TOPIC}


def plan(name: str) -> dict:
    repo = _repository(name)
    name = _repo_name(name)
    artifact = _artifact(name)
    if not artifact:
        raise RuntimeError("No AppImage release with SHA256 for this CPU architecture.")
    tag, url, filename, checksum = artifact
    state = _state()["installed"]
    existing = state.get(name)
    if existing:
        for path, sha in ((existing["path"], existing["digest"]),
                          (existing["desktop"], existing["desktop_digest"])):
            file = Path(path)
            if not file.is_file() or _digest(file) != sha:
                raise RuntimeError("Installed project was modified; refusing overwrite.")
    return {
        "ok": True, "id": name, "name": repo["name"], "repo": f"{OWNER}/{name}",
        "tag": tag, "asset": filename, "url": url, "sha256": checksum,
        "status": "installed" if existing else "not_installed",
        "requires_download_approval": True,
        "warning": "Checksum verifies integrity, not publisher trust; review the project before executing.",
    }


def install(name: str, *, tag: str, sha256: str, confirmed: bool, approve_download: bool) -> dict:
    if not (confirmed and approve_download):
        raise ValueError("Installation requires explicit --yes and --approve-download.")
    preview = plan(name)
    name = preview["id"]
    if tag != preview["tag"] or sha256.lower() != preview["sha256"]:
        raise RuntimeError("Release changed since confirmation. Review a new plan.")
    target = DEST / name / preview["asset"]
    launcher = APPLICATIONS / f"br.com.redclaw.project.{name}.desktop"
    state = _state()
    existing = state["installed"].get(name)
    if not existing and (target.exists() or launcher.exists()):
        raise RuntimeError("Unmanaged installation already occupies the target path.")
    blob = _get(preview["url"], MAX_BYTES)
    if hashlib.sha256(blob).hexdigest() != sha256.lower():
        raise RuntimeError("SHA256 mismatch: download discarded.")
    # Avoid using the release filename in the Exec command; only trusted local paths.
    target.parent.mkdir(parents=True, exist_ok=True)
    old_blob = target.read_bytes() if target.exists() else None
    old_desktop = launcher.read_bytes() if launcher.exists() else None
    desktop = ("[Desktop Entry]\nType=Application\n"
               f"Name={name}\nComment=Installed by RedClaw Launcher\n"
               f'Exec="{target}"\nTerminal=false\nCategories=Utility;\n').encode()
    try:
        engine._atomic_write(target, blob, 0o755)
        engine._atomic_write(launcher, desktop)
        state["installed"][name] = {
            "path": str(target), "desktop": str(launcher),
            "digest": sha256.lower(),
            "desktop_digest": hashlib.sha256(desktop).hexdigest(), "tag": tag,
        }
        _save(state)
        if existing and existing["path"] != str(target):
            old_path = Path(existing["path"])
            if old_path.exists() and _digest(old_path) == existing["digest"]:
                old_path.unlink()
    except Exception:
        if old_blob is None:
            target.unlink(missing_ok=True)
        else:
            engine._atomic_write(target, old_blob, 0o755)
        if old_desktop is None:
            launcher.unlink(missing_ok=True)
        else:
            engine._atomic_write(launcher, old_desktop)
        raise
    return {"ok": True, "id": name, "status": "installed", "tag": tag}


def uninstall(name: str, *, confirmed: bool) -> dict:
    if not confirmed:
        raise ValueError("Removal requires explicit --yes.")
    name = _repo_name(name)
    state = _state()
    record = state["installed"].get(name)
    if record is None:
        raise ValueError("Project is not managed by RedClaw.")
    for p, sha in ((record["path"], record["digest"]), (record["desktop"], record["desktop_digest"])):
        file = Path(p)
        if not file.is_file() or _digest(file) != sha:
            raise RuntimeError("Managed files were modified; refusing removal.")
    Path(record["path"]).unlink()
    Path(record["desktop"]).unlink()
    del state["installed"][name]
    _save(state)
    return {"ok": True, "id": name, "status": "not_installed"}
