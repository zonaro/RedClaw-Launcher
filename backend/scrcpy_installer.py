"""Native RedClaw adapter for the user's scrcpy-installer (Linux only).

The original installer is bundled at a reviewed revision. It is NOT fetched as
a shell script at runtime. All operations are explicitly approved and run under
the current unprivileged user, without installing system dependencies.
"""
from __future__ import annotations

import json
import os
import platform
from pathlib import Path
import re
import shutil
import subprocess
import urllib.request

SOURCE = "https://github.com/zonaro/scrcpy-installer"
RELEASE = "https://api.github.com/repos/Genymobile/scrcpy/releases/latest"
REVISION = "32dec830696722af415f266546a86213b920527e"
TAG = re.compile(r"^v[0-9]+(?:\.[0-9]+){1,3}$")
TIMEOUT = 600


def _prefix() -> Path:
    return Path.home() / ".local"


def _script() -> Path:
    path = Path(os.environ.get("REDCLAW_SCRCPY_SCRIPT",
            str(Path(__file__).resolve().parent.parent / "integrations/scrcpy-installer/install.sh")))
    if not path.is_file():
        raise RuntimeError("Instalador scrcpy empacotado não encontrado.")
    return path


def _version() -> str | None:
    version = _prefix() / "lib/scrcpy/VERSION"
    if not version.is_file() or version.is_symlink():
        return None
    result = version.read_text(encoding="utf-8").strip()
    return result if TAG.fullmatch(result) else None


def _safe_targets() -> None:
    prefix = _prefix()
    if os.geteuid() == 0:
        raise RuntimeError("Execute RedClaw como usuário comum, nunca com sudo.")
    if not prefix.parent.is_dir() or not os.access(prefix.parent, os.W_OK):
        raise RuntimeError("Pasta do usuário não está gravável, sem escalonamento de privilégios.")
    root = prefix / "lib/scrcpy"
    if root.is_symlink():
        raise RuntimeError("Diretório scrcpy é um link externo; operação bloqueada.")
    installed = _version()
    binary = prefix / "bin/scrcpy"
    if binary.exists() or binary.is_symlink():
        if not installed:
            raise RuntimeError("Existe scrcpy não gerenciado em ~/.local/bin; não sobrescrever.")
        if not binary.is_symlink():
            raise RuntimeError("Executável scrcpy local não é link gerenciado.")
        destination = (root / installed / "scrcpy").resolve()
        if binary.resolve() != destination:
            raise RuntimeError("Link scrcpy pertence a outra instalação.")
    adb = prefix / "bin/adb"
    if adb.is_symlink():
        # The original installer may replace this link when system adb is absent.
        if root not in adb.resolve().parents:
            raise RuntimeError("Link adb pertence a outra instalação.")
    if adb.exists() and not adb.is_symlink():
        # The original installer's removal would delete a non-managed adb.
        raise RuntimeError("Há adb local não gerenciado; operação bloqueada.")


def status() -> dict:
    installed = _version()
    conflict = None
    try:
        _safe_targets()
    except RuntimeError as exc:
        conflict = str(exc)
    return {
        "ok": True, "installed": bool(installed), "version": installed,
        "external": shutil.which("scrcpy"),
        "supported": platform.system() == "Linux" and platform.machine() == "x86_64",
        "conflict": conflict, "source": SOURCE, "revision": REVISION,
        "local_prefix": str(_prefix()), "dependency_policy": "no-deps",
    }


def plan() -> dict:
    current = status()
    if not current["supported"]:
        raise RuntimeError("O instalador embutido suporta apenas Linux x86_64 glibc. Use o gerenciador da distro nas outras plataformas.")
    if current["conflict"]:
        raise RuntimeError(current["conflict"])
    if Path("/lib/ld-musl-x86_64.so.1").exists():
        raise RuntimeError("Linux musl não tem pacote oficial compatível; use o gerenciador da distro.")
    _script()
    req = urllib.request.Request(RELEASE, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "RedClaw-Launcher/1.0"})
    with urllib.request.urlopen(req, timeout=20) as response:
        blob = response.read(2 * 1024 * 1024)
    reply = json.loads(blob.decode("utf-8"))
    tag = reply.get("tag_name", "")
    if not TAG.fullmatch(tag) or reply.get("draft") or reply.get("prerelease"):
        raise RuntimeError("Release oficial incompatível.")
    assets = [a.get("name", "") for a in reply.get("assets", [])]
    if f"scrcpy-linux-x86_64-{tag}.tar.gz" not in assets or "SHA256SUMS.txt" not in assets:
        raise RuntimeError("Release oficial não contém pacote Linux e arquivo SHA256SUMS.")
    return {
        **current, "tag": tag,
        "requires_confirmation": True,
        "requires_download": True,
        "download_origin": "Genymobile/scrcpy releases (SHA-256 obrigatório)",
        "action": "Atualizar" if current["installed"] else "Instalar",
        "warning": "Instala em ~/.local, sem sudo, sem instalar dependências de sistema. scrcpy requer libudev e adb compatíveis.",
    }


def _run(*args: str) -> dict:
    _safe_targets()
    command = ["bash", str(_script()), "--prefix", str(_prefix()), "--no-deps", *args]
    env = os.environ.copy()
    for key in ("LD_LIBRARY_PATH", "GI_TYPELIB_PATH", "PYTHONPATH"):
        env.pop(key, None)
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=TIMEOUT, check=False,
                                env=env, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Tempo limite atingido; verifique a instalação manualmente.") from exc
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout)[-3000:] or f"Instalador retornou {result.returncode}")
    return {"ok": True, "output": (result.stdout + "\n" + result.stderr)[-3000:], "version": _version()}


def install(tag: str, *, confirmed: bool, approve_download: bool) -> dict:
    if not confirmed or not approve_download:
        raise ValueError("Instalação exige --yes e --approve-download.")
    if not TAG.fullmatch(tag):
        raise ValueError("Versão inválida.")
    current = plan()
    if current["tag"] != tag:
        raise RuntimeError("A release mudou desde a confirmação; revise o plano.")
    return _run("--version", tag, "--force")


def uninstall(*, confirmed: bool) -> dict:
    if not confirmed:
        raise ValueError("Remoção exige --yes.")
    if not _version():
        raise RuntimeError("scrcpy não está instalado pelo script local.")
    return _run("--uninstall")
