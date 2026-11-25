"""Desktop Entry command encoding and isolated executable wrappers."""

import hashlib
from pathlib import Path
import re
import shlex


_ESCAPES = {"s": " ", "n": "\n", "r": "\r", "t": "\t", "\\": "\\"}
_RESERVED = set(" \t\n\r\"'\\><~|&;$*?#()`")
_FIELD = re.compile(r"%(?:[fFuUick]|%)")


def decode(value):
    return re.sub(r"\\([snrt\\])", lambda match: _ESCAPES[match[1]], value)


def encode(value):
    return (str(value).replace("\\", "\\\\").replace("\n", "\\n")
            .replace("\r", "\\r").replace("\t", "\\t"))


def exec_tokens(value):
    """Parse Desktop Entry quoting, not a shell command language."""
    value = decode(value)
    tokens, word = [], []
    quoted = started = False
    index = 0
    while index < len(value):
        char = value[index]
        if char == '"':
            quoted = not quoted
            started = True
        elif char == "\\":
            index += 1
            if index >= len(value):
                raise ValueError("Trailing escape in desktop Exec.")
            word.append(value[index])
            started = True
        elif char.isspace() and not quoted:
            if started:
                tokens.append("".join(word))
                word, started = [], False
        else:
            word.append(char)
            started = True
        index += 1
    if quoted:
        raise ValueError("Unclosed quote in desktop Exec.")
    if started:
        tokens.append("".join(word))
    if not tokens:
        raise ValueError("Empty desktop Exec.")
    return tokens


def exec_arg(value, literal=False):
    """Encode one Exec argument through both string and command quoting layers."""
    if literal:
        value = value.replace("%", "%%")
    if not value:
        return '""'
    if not any(char in _RESERVED for char in value):
        return encode(value)
    # Non-literal expansion codes inside quoted arguments have undefined semantics.
    if _FIELD.search(value.replace("%%", "")):
        raise ValueError("A desktop field code cannot be embedded in a quoted argument.")
    escaped = "".join("\\" + char if char in '\\"`$' else char for char in value)
    return encode('"' + escaped + '"')


def internal_file(root, candidate, executable=False):
    try:
        candidate.resolve().relative_to(root.resolve())
        return candidate.is_file() and (not executable or bool(candidate.stat().st_mode & 0o111))
    except (OSError, ValueError, RuntimeError):
        return False


def resolve_command(root, command):
    if _FIELD.search(command.replace("%%", "")):
        raise ValueError("Expansion codes are not allowed in the executable name.")
    command = command.replace("%%", "%")
    if command.startswith("/"):
        candidate = root / command.lstrip("/")
        if internal_file(root, candidate, executable=True):
            return candidate
    else:
        candidates = [root / base / command for base in ("usr/bin", "bin", "usr/local/bin")]
        if "/" not in command and (root / "opt").is_dir():
            for directory in (root / "opt").iterdir():
                candidates.extend((directory / command, directory / "bin" / command))
        candidates = [path for path in candidates if internal_file(root, path, executable=True)]
        unique = {path.resolve(): path for path in candidates}
        if len(unique) == 1:
            return next(iter(unique.values()))
        if len(unique) > 1:
            raise ValueError(f"Ambiguous packaged executable: {command!r}")
    raise ValueError(f"No packaged executable for desktop command: {command!r}")


def relocated_argument(root, final, value):
    left, separator, right = value.partition("=")
    candidate = right if separator and right.startswith("/") else value
    if candidate.startswith("/"):
        path = root / candidate.lstrip("/")
        try:
            path.resolve().relative_to(root.resolve())
        except (OSError, ValueError, RuntimeError):
            return exec_arg(value)
        if path.exists():
            mapped = str(final / path.relative_to(root))
            return exec_arg((left + "=" if candidate == right and separator else "") + mapped,
                            literal=True)
    return exec_arg(value)


def write_wrapper(root, final, command):
    relative = command.relative_to(root)
    identity = hashlib.sha256(str(relative).encode()).hexdigest()[:16]
    wrapper_rel = Path(".redclaw/bin") / ("run-" + identity)
    wrapper = root / wrapper_rel
    wrapper.parent.mkdir(parents=True, exist_ok=True)
    if wrapper.exists():
        return final / wrapper_rel
    real_parent = command.resolve().parent
    bins = [root / base for base in ("usr/bin", "bin", "usr/local/bin")]
    bins += [command.parent, real_parent]
    libraries = [root / "lib", root / "usr/lib", root / "usr/local/lib"]
    libraries += [path for base in libraries[:2] if base.is_dir()
                  for path in base.iterdir() if path.is_dir() and "-linux-" in path.name]
    libraries += [real_parent / "lib", real_parent / "lib64"]
    if list(real_parent.glob("*.so*")):
        libraries.append(real_parent)

    def search_path(paths):
        paths = list(dict.fromkeys(path for path in paths if path.is_dir()))
        return ":".join(str(final / path.relative_to(root)) for path in paths)

    lines = ["#!/bin/sh", "# Generated by RedClaw File Tools; no package scripts are run."]
    lines.append("export PATH=" + shlex.quote(search_path(bins)) + ':"$PATH"')
    libs = search_path(libraries)
    if libs:
        lines.append("export LD_LIBRARY_PATH=" + shlex.quote(libs)
                     + '"${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"')
    share = search_path([root / "usr/share", root / "usr/local/share"])
    if share:
        lines.append("export XDG_DATA_DIRS=" + shlex.quote(share)
                     + ':"${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"')
    lines.append("exec " + shlex.quote(str(final / relative)) + ' "$@"')
    wrapper.write_text("\n".join(lines) + "\n", encoding="utf-8")
    wrapper.chmod(0o755)
    return final / wrapper_rel


def rewrite_exec(root, final, value):
    tokens = exec_tokens(value)
    environment = []
    if tokens[0] in ("env", "/usr/bin/env", "/bin/env"):
        environment.append("/usr/bin/env")
        tokens = tokens[1:]
        while tokens and re.match(r"[A-Za-z_][A-Za-z0-9_]*=", tokens[0]):
            environment.append(tokens.pop(0))
        if tokens and tokens[0] == "--":
            tokens.pop(0)
        if not tokens or tokens[0].startswith("-"):
            raise ValueError("Unsupported env options in desktop Exec.")
    command = resolve_command(root, tokens[0])
    wrapper = write_wrapper(root, final, command)
    parts = [relocated_argument(root, final, value) for value in environment]
    # GIO checks argv[0] before expanding %% in paths. Keep it a stable host
    # interpreter; the trusted wrapper path is an argument, never shell -c code.
    parts.append("/bin/sh")
    parts.append(exec_arg(str(wrapper), literal=True))
    parts.extend(relocated_argument(root, final, value) for value in tokens[1:])
    return " ".join(parts), wrapper, command
