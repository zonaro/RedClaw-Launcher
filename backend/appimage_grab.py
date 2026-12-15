"""Opt-in AppImage Grab installer using a reviewed, commit-pinned GitHub checkout.

AppImage Grab is a browser WebExtension + local Native Messaging bridge, NOT
an AppImage. The user must enable it in their own browser after installation.
No root privileges, extension force-install or piping remote scripts to bash.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
import urllib.request

import adapters
import engine

REPO = "zonaro/AppImage-Grab"
SOURCE = "https://github.com/zonaro/AppImage-Grab.git"
API = "https://api.github.com/repos/zonaro/AppImage-Grab/commits/main"
SHA = re.compile(r"^[0-9a-f]{40}$")
STATE = engine._home("XDG_STATE_HOME", ".local/state") / "redclaw-file-tools/appimage-grab.json"
HOST_LOCATIONS = (
    ".config/google-chrome/NativeMessagingHosts",
    ".config/chromium/NativeMessagingHosts",
    ".config/BraveSoftware/Brave-Browser/NativeMessagingHosts",
    ".config/vivaldi/NativeMessagingHosts",
    ".config/microsoft-edge/NativeMessagingHosts",
    ".config/opera/NativeMessagingHosts",
    ".config/thorium/NativeMessagingHosts",
    ".mozilla/native-messaging-hosts",
    ".floorp/native-messaging-hosts",
    ".waterfox/native-messaging-hosts",
)
HOST_NAME = "br.com.redclaw.appimage_grab.json"


def paths() -> tuple[Path, Path, Path]:
    data = adapters.data_home() / "appimage-grab"
    host = Path.home() / ".local/bin/appimage-grab-host"
    guide = data / "install-guide.html"
    return data, host, guide


def _manifests() -> list[Path]:
    return [Path.home() / folder / HOST_NAME for folder in HOST_LOCATIONS]


def _state() -> dict | None:
    if not STATE.is_file() or STATE.is_symlink():
        return None
    result = json.loads(STATE.read_text(encoding="utf-8"))
    if result.get("project") != REPO or not SHA.fullmatch(result.get("revision", "")):
        raise RuntimeError("Estado da instalação AppImage Grab inválido.")
    return result


def _checksum(file: Path) -> str:
    sha = hashlib.sha256()
    with file.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def _snapshot(root: Path) -> dict[str, str]:
    if root.is_symlink():
        raise RuntimeError("AppImage Grab é um diretório simbólico não gerenciado.")
    if not root.exists():
        return {}
    if not root.is_dir():
        raise RuntimeError("Diretório AppImage Grab inválido.")
    results = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise RuntimeError("Arquivos simbólicos não são gerenciados pelo RedClaw.")
        if path.is_dir():
            continue
        if not path.is_file() or len(results) >= 900:
            raise RuntimeError("Instalação AppImage Grab contém conteúdo inesperado.")
        results[str(path.relative_to(root))] = _checksum(path)
    return results


def _host_checksums() -> dict[str, str]:
    return {str(p): _checksum(p) for p in _manifests() if p.is_file() and not p.is_symlink()}


def _validate(state: dict | None) -> None:
    dest, host, _ = paths()
    if state is None:
        if dest.exists() or dest.is_symlink() or host.exists() or host.is_symlink():
            raise RuntimeError("AppImage Grab já existe fora do controle do RedClaw; não sobrescrever.")
        for manifest in _manifests():
            if manifest.exists() or manifest.is_symlink():
                raise RuntimeError("Native Messaging do AppImage Grab já existe; não sobrescrever.")
        return
    if str(dest) != state.get("destination") or str(host) != state.get("host"):
        raise RuntimeError("Caminhos alterados desde a instalação; operação bloqueada.")
    if _snapshot(dest) != state.get("files", {}):
        raise RuntimeError("Arquivos do AppImage Grab foram modificados; não sobrescrever ou remover.")
    if not host.is_file() or host.is_symlink() or _checksum(host) != state.get("host_sha"):
        raise RuntimeError("O executável Native Messaging foi modificado.")
    for location, sha in state.get("manifests", {}).items():
        file = Path(location)
        if file.is_symlink() or not file.is_file() or _checksum(file) != sha:
            raise RuntimeError("O manifesto Native Messaging foi modificado.")
    current = _host_checksums()
    for file, sha in current.items():
        if file not in state.get("manifests", {}) or state["manifests"][file] != sha:
            raise RuntimeError("Manifesto Native Messaging não gerenciado detectado.")


def _latest_sha() -> str:
    request = urllib.request.Request(API, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "RedClaw-Launcher"})
    with urllib.request.urlopen(request, timeout=20) as response:
        if response.headers.get("Content-Length") and int(response.headers["Content-Length"]) > 1024 * 1024:
            raise RuntimeError("Resposta da API GitHub muito grande.")
        payload = response.read(1024 * 1024 + 1)
    if len(payload) > 1024 * 1024:
        raise RuntimeError("Resposta da API GitHub muito grande.")
    sha = json.loads(payload.decode("utf-8")).get("sha", "")
    if not SHA.fullmatch(sha):
        raise RuntimeError("O GitHub não retornou uma revisão válida.")
    return sha


def status() -> dict:
    dest, host, guide = paths()
    record = _state()
    conflict = None
    try:
        _validate(record)
    except (OSError, RuntimeError) as exc:
        conflict = str(exc)
    found = dest.exists() or host.exists()
    managers = {
        "gearlever": bool(shutil.which("gearlever")),
        "shelly": bool(shutil.which("shelly")),
        "flatpak": bool(shutil.which("flatpak")),
    }
    browsers = [p.parts[-2] for p in _manifests() if p.exists()]
    return {
        "ok": True, "installed": record is not None and not conflict,
        "external": found and record is None,
        "modified": bool(conflict), "conflict": conflict,
        "revision": record["revision"] if record else None,
        "source": REPO, "destination": str(dest),
        "guide": str(guide) if guide.is_file() else "",
        "chrome_extension": str(dest / "dist/chromium"),
        "firefox_manifest": str(dest / "dist/firefox/manifest.json"),
        "supported": platform.system() == "Linux" and os.geteuid() != 0,
        "managers": managers, "browser_manifests": browsers,
        "manual_browser_activation": True,
    }


def plan() -> dict:
    current = status()
    if not current["supported"]:
        raise RuntimeError("AppImage Grab é suportado somente no Linux sem sudo.")
    if current["conflict"]:
        raise RuntimeError(current["conflict"])
    if not shutil.which("git") or not shutil.which("python3"):
        raise RuntimeError("AppImage Grab requer git e Python 3 instalados.")
    revision = _latest_sha()
    return {
        **current, "latest_revision": revision,
        "action": "update" if current["installed"] else "install",
        "requires_code_approval": True, "requires_download_approval": True,
        "warning": "O instalador e o bridge Python desta revisão serão executados com seus privilégios de usuário. O browser requer ativação manual.",
    }


def install(revision: str, *, confirmed: bool, approve_code: bool) -> dict:
    if not confirmed or not approve_code:
        raise ValueError("A instalação exige --yes e --approve-code.")
    if not SHA.fullmatch(revision):
        raise ValueError("Revisão Git inválida.")
    preview = plan()
    if revision != preview["latest_revision"]:
        raise RuntimeError("O branch main mudou; revise a nova revisão antes de instalar.")
    dest, host, guide = paths()
    state_before = _state()
    _validate(state_before)
    with tempfile.TemporaryDirectory(prefix="redclaw-aig-") as tmp:
        repo = Path(tmp) / "repo"
        env = os.environ.copy()
        for key in ("LD_LIBRARY_PATH", "PYTHONPATH", "GI_TYPELIB_PATH"):
            env.pop(key, None)
        env.update({"GIT_TERMINAL_PROMPT": "0", "AIG_FROM_MAIN": "1", "AIG_OPEN_BROWSER": "0"})
        clone = subprocess.run(
            ["git", "-c", "protocol.file.allow=never", "clone", "--depth", "1",
             "--branch", "main", SOURCE, str(repo)],
            capture_output=True, text=True, check=False, timeout=120, env=env,
            stdin=subprocess.DEVNULL,
        )
        if clone.returncode:
            raise RuntimeError(f"Falha ao obter código do AppImage Grab: {clone.stderr[-1200:]}")
        verify = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True, timeout=20, env=env)
        if verify.stdout.strip() != revision:
            raise RuntimeError("Repositório mudou durante o download; nenhuma instalação foi executada.")
        installer = repo / "install.sh"
        if not installer.is_file() or installer.is_symlink():
            raise RuntimeError("Instalador da revisão selecionada não encontrado.")
        run = subprocess.run(["bash", str(installer)],
            capture_output=True, text=True, check=False, timeout=240, env=env,
            stdin=subprocess.DEVNULL)
        if run.returncode:
            raise RuntimeError(f"Instalação AppImage Grab incompleta: {(run.stderr or run.stdout)[-2000:]}")
    version_file = dest / "version.json"
    if not version_file.is_file() or json.loads(version_file.read_text()).get("commit") != revision:
        raise RuntimeError("AppImage Grab não confirmou a revisão instalada.")
    if not host.is_file() or host.is_symlink():
        raise RuntimeError("Instalação sem Native Messaging host; verifique os arquivos.")
    snapshot = {
        "project": REPO, "revision": revision,
        "destination": str(dest), "host": str(host),
        "files": _snapshot(dest), "host_sha": _checksum(host),
        "manifests": _host_checksums(),
    }
    engine._atomic_write(STATE, (json.dumps(snapshot, sort_keys=True, indent=2) + "\n").encode())
    return {"ok": True, "revision": revision, "guide": str(guide),
            "message": "Host instalado. Habilite a extensão manualmente no navegador."}


def uninstall(*, confirmed: bool) -> dict:
    if not confirmed:
        raise ValueError("A remoção exige --yes.")
    state = _state()
    if state is None:
        raise RuntimeError("AppImage Grab não foi instalado pelo RedClaw.")
    _validate(state)
    dest, host, _ = paths()
    for location in state["manifests"]:
        Path(location).unlink()
    host.unlink()
    shutil.rmtree(dest)
    STATE.unlink(missing_ok=True)
    return {"ok": True, "status": "not_installed",
            "message": "Host removido; remova também a extensão no navegador. Apps instalados via Gear Lever/Shelly permanecem."}
