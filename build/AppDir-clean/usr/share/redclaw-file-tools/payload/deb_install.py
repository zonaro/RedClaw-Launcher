"""APT capability routing and transactional, per-user application installation."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from deb_package import _check_cancel, extract_package, package_info


def native_apt():
    return shutil.which("apt") or shutil.which("apt-get")


def native_install_command(path):
    command = native_apt()
    return ["pkexec", command, "install", "-y", str(Path(path).resolve())] if command else None


def data_home():
    value = os.environ.get("XDG_DATA_HOME", "")
    return Path(value) if os.path.isabs(value) else Path.home() / ".local/share"


def _refresh(applications, log):
    command = shutil.which("update-desktop-database")
    if command:
        try:
            result = subprocess.run([command, str(applications)], capture_output=True,
                                    text=True, timeout=30, check=False)
            if result.returncode:
                log("Desktop database refresh failed; entries are installed but the menu may need refreshing.\n")
        except (OSError, subprocess.TimeoutExpired):
            log("Desktop database refresh unavailable; entries are installed.\n")


def install_user(path, *, log=print, cancelled=lambda: False):
    """Install a relocatable application without root or package maintainer scripts.

    Existing installs are deliberately refused; this is not a foreign system
    package manager and cannot guarantee Debian ABI or service compatibility.
    """
    from deb_launchers import prepare_launchers

    _check_cancel(cancelled)
    info = package_info(path)
    parent = data_home() / "redclaw-file-tools/deb"
    final = parent / info["Package"]
    applications = data_home() / "applications"
    if os.path.lexists(final):
        raise FileExistsError(f"Installation already exists; refusing to overwrite: {final}")
    parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".install-", dir=parent))
    published = []
    owned_final = False
    try:
        log(f"Installing for this user only: {final}\n")
        log("Debian dependencies, services and maintainer scripts are not installed. "
            "Runtime compatibility with this distribution is not guaranteed.\n")
        if info.get("Depends"):
            log(f"Declared dependencies (not resolved): {info['Depends']}\n")
        extracted_info = extract_package(path, stage, cancelled)
        if extracted_info != info:
            raise ValueError("Package metadata changed during installation.")
        launchers = prepare_launchers(stage, final, info["Package"])
        if not launchers:
            raise ValueError("No launchable application found in this package.")
        applications.mkdir(parents=True, exist_ok=True)
        for name in launchers:
            if (Path(name).name != name or not name.startswith("redclaw-deb-")
                    or not name.endswith(".desktop") or any(c in name for c in "\n\r\0")):
                raise ValueError("Invalid generated desktop filename.")
            if os.path.lexists(applications / name):
                raise FileExistsError(f"Application entry already exists: {applications / name}")
        _check_cancel(cancelled)
        # Reserve the destination exclusively; never replace an unrelated empty directory.
        final.mkdir()
        owned_final = True
        os.replace(stage, final)
        for name, contents in launchers.items():
            _check_cancel(cancelled)
            target = applications / name
            with target.open("x", encoding="utf-8") as stream:
                published.append(target)
                stream.write(contents)
            target.chmod(0o644)
            log(f"Registered application: {target}\n")
        _check_cancel(cancelled)
    except BaseException:
        for target in published:
            target.unlink(missing_ok=True)
        if owned_final:
            shutil.rmtree(final)
        raise
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    _refresh(applications, log)
    log(f"Installed {len(launchers)} application entry/entries in {applications}\n")
    return final
