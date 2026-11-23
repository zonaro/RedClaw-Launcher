"""Deterministic icon discovery without writing to shared icon themes."""

from pathlib import Path
import re

from deb_desktop import decode, internal_file


def discover_icon(root, final, declared, command, package_name, entry_name):
    declared = decode(declared)
    if declared.startswith("/"):
        candidate = root / declared.lstrip("/")
        if internal_file(root, candidate):
            return str(final / candidate.relative_to(root))
    names = [Path(declared).stem] if declared else []
    names += [command.stem, command.resolve().stem, entry_name, package_name]
    names = list(dict.fromkeys(name.lower() for name in names if name))
    app_dir = command.resolve().parent
    roots = [root / "usr/share/icons", root / "usr/share/pixmaps", root / "opt",
             root / "usr/local/share/icons", root / "usr/share" / package_name]
    candidates = set()
    for base in roots:
        if base.is_dir():
            candidates.update(path for path in base.rglob("*")
                              if path.suffix.lower() in (".svg", ".png", ".xpm", ".ico"))
    if app_dir.is_dir():
        candidates.update(path for path in app_dir.iterdir()
                          if path.suffix.lower() in (".svg", ".png", ".xpm", ".ico"))
    ranked = []
    for path in candidates:
        if not internal_file(root, path):
            continue
        stem = path.stem.lower()
        if stem in names:
            rank = names.index(stem)
        elif stem in ("icon", "logo", "app") and (path.parent == app_dir
                or app_dir in path.parents and "icons" in path.parts):
            rank = len(names)
        else:
            continue
        sizes = re.findall(r"/(\d+)x\d+/", path.as_posix())
        size = int(sizes[-1]) if sizes else 0
        ranked.append(((rank, 0 if path.suffix.lower() == ".svg" else 1, -size, str(path)), path))
    if ranked:
        selected = min(ranked, key=lambda item: item[0])[1]
        return str(final / selected.relative_to(root))
    if declared and "/" not in declared and "\\" not in declared:
        return declared
    return "application-x-executable"
