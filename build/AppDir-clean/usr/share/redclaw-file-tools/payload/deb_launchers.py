"""Discover packaged applications and prepare relocated per-user desktop entries."""

import configparser
import hashlib
import io
from pathlib import Path
import re

from deb_desktop import decode, encode, exec_arg, internal_file, rewrite_exec, write_wrapper
from deb_icons import discover_icon


_HELPERS = re.compile(r"(?:^|[-_])(chrome-sandbox|crashpad.*|uninstall.*|postinst|preinst|"
                      r"postrm|prerm|update.*|.*helper|.*daemon)(?:$|[-_])", re.I)


def _identifier(value):
    slug = re.sub(r"[^a-zA-Z0-9_.-]+", "-", value).strip(".-") or "application"
    digest = hashlib.sha256(value.encode()).hexdigest()[:10]
    return slug[:80] + "-" + digest


def _desktop_files(root):
    files = set()
    for base in ("usr/share/applications", "usr/local/share/applications"):
        if (root / base).is_dir():
            files.update((root / base).rglob("*.desktop"))
    if not files and (root / "opt").is_dir():
        files.update((root / "opt").rglob("*.desktop"))
    # DEBs often duplicate an /opt launcher in /usr/share/applications.
    seen = set()
    result = []
    for path in sorted(files, key=lambda value: ("opt" == value.relative_to(root).parts[0], str(value))):
        if not internal_file(root, path):
            continue
        identity = path.resolve()
        if identity not in seen:
            seen.add(identity)
            result.append(path)
    return result


def _load(path):
    if path.stat().st_size > 1024 * 1024:
        raise ValueError(f"Desktop entry is too large: {path.name}")
    parser = configparser.ConfigParser(interpolation=None, delimiters=("=",),
                                       comment_prefixes=("#",), strict=True)
    parser.optionxform = str
    try:
        parser.read_string(path.read_text(encoding="utf-8"))
    except (UnicodeError, configparser.Error) as exc:
        raise ValueError(f"Invalid desktop entry: {path.name}") from exc
    if "Desktop Entry" not in parser:
        raise ValueError(f"Missing Desktop Entry group: {path.name}")
    return parser


def _from_desktop(root, final, package_name, path):
    parser = _load(path)
    entry = parser["Desktop Entry"]
    if entry.get("Type") != "Application":
        return None
    if not entry.get("Name") or not entry.get("Exec"):
        raise ValueError(f"Application is missing Name or Exec: {path.name}")
    for section in parser.sections():
        if section != "Desktop Entry" and not section.startswith("Desktop Action "):
            continue
        group = parser[section]
        command = None
        if group.get("Exec"):
            rewritten, wrapper, command = rewrite_exec(root, final, group["Exec"])
            group["Exec"] = rewritten
            if section == "Desktop Entry":
                group["TryExec"] = encode(wrapper)
                group["DBusActivatable"] = "false"
        if group.get("Path"):
            candidate = root / decode(group["Path"]).lstrip("/")
            try:
                candidate.resolve().relative_to(root.resolve())
                valid = candidate.is_dir()
            except (ValueError, OSError, RuntimeError):
                valid = False
            if valid:
                group["Path"] = encode(final / candidate.relative_to(root))
            else:
                del group["Path"]
        if command:
            group["Icon"] = encode(discover_icon(root, final, group.get("Icon", ""),
                                                 command, package_name, path.stem))
    output = io.StringIO()
    parser.write(output, space_around_delimiters=False)
    identity = _identifier(path.relative_to(root).as_posix())
    return f"redclaw-deb-{package_name}-{identity}.desktop", output.getvalue()


def _public_commands(root, package_name):
    candidates = []
    for base in ("usr/bin", "bin", "usr/local/bin"):
        directory = root / base
        if directory.is_dir():
            candidates.extend(directory.iterdir())
    if (root / "opt").is_dir():
        for directory in (root / "opt").iterdir():
            if directory.is_dir():
                candidates.extend(directory.iterdir())
                if (directory / "bin").is_dir():
                    candidates.extend((directory / "bin").iterdir())
            elif directory.is_file():
                candidates.append(directory)
    for base in ("usr/share", "usr/lib"):
        directory = root / base / package_name
        if directory.is_dir():
            candidates.extend(directory.iterdir())
    seen = set()
    result = []
    for path in sorted(candidates, key=lambda path: (path.is_symlink(), str(path))):
        if not internal_file(root, path, executable=True) or _HELPERS.search(path.name):
            continue
        # Never expose shared libraries as application launchers.
        if ".so" in path.name or path.name.endswith((".desktop", ".pyc")):
            continue
        identity = path.resolve()
        if identity not in seen:
            seen.add(identity)
            result.append(path)
    return result


def _inferred(root, final, package_name, command):
    wrapper = write_wrapper(root, final, command)
    name = command.name
    icon = discover_icon(root, final, "", command, package_name, name)
    contents = ("[Desktop Entry]\nType=Application\n"
                f"Name={encode(name)}\nExec=/bin/sh {exec_arg(str(wrapper), literal=True)}\n"
                f"TryExec={encode(wrapper)}\nIcon={encode(icon)}\n"
                "Terminal=true\nCategories=Utility;\nDBusActivatable=false\n")
    identity = _identifier(command.relative_to(root).as_posix())
    return f"redclaw-deb-{package_name}-{identity}.desktop", contents


def prepare_launchers(payload_root, final_root, package_name):
    root, final = Path(payload_root), Path(final_root)
    if not final.is_absolute():
        raise ValueError("An absolute application installation prefix is required.")
    launchers = {}
    files = _desktop_files(root)
    for path in files:
        result = _from_desktop(root, final, package_name, path)
        if result:
            name, contents = result
            launchers[name] = contents
    if not files:
        for command in _public_commands(root, package_name):
            name, contents = _inferred(root, final, package_name, command)
            launchers[name] = contents
    if not launchers:
        raise ValueError("No safe application executable or usable desktop entry found in this package.")
    return launchers
