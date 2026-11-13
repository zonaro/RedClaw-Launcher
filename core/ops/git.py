# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Git operations using argv vectors and no shell."""

from __future__ import annotations

import os
import re
from pathlib import Path

from ..errors import InvalidArgument, OperationFailed
from ..models import ActionResult
from ..process import require_success, run
from ..runner import ActionContext
from .common import folders_only, ok

_URL_RE = re.compile(r"^(?:https?|ssh|git|file)://", re.IGNORECASE)
_SCP_RE = re.compile(r"^[^@\s]+@[^:\s]+:.+$")
_SHORTHAND_RE = re.compile(r"^[\w.-]+/[\w.-]+$")


def _validate_url(value: str) -> str:
    url = value.strip()
    if not url:
        raise InvalidArgument("repository URL is required")
    if any(char.isspace() or ord(char) < 32 for char in url):
        raise InvalidArgument("repository URL contains whitespace or control characters")
    if url.startswith("-"):
        raise InvalidArgument("repository URL cannot start with '-'")
    if _URL_RE.match(url) or _SCP_RE.match(url) or _SHORTHAND_RE.match(url):
        return url
    candidate = Path(url).expanduser()
    if candidate.exists() and candidate.is_dir():
        return str(candidate.resolve())
    raise InvalidArgument("repository URL must be http(s), ssh, git, scp-like, owner/repo or a local folder")


def _destination(value: str | None, context: ActionContext) -> Path | None:
    if not value:
        return None
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = context.selection.cwd / path
    return Path(os.path.normpath(str(path)))


def clone(context: ActionContext) -> ActionResult:
    git = context.require("git", hint="install git")
    url = _validate_url(str(context.args["url"]))
    branch = context.args.get("branch")
    destination = _destination(context.args.get("destination"), context)
    folders = folders_only(context)
    if destination is None and len(folders) == 1:
        cwd = folders[0].path
    else:
        cwd = context.selection.cwd
    if destination is not None and not destination.parent.is_dir():
        raise OperationFailed(
            "destination parent does not exist", details={"path": str(destination.parent)}
        )
    argv = [git, "clone", "--progress"]
    if branch:
        argv.extend(["--branch", str(branch)])
    argv.extend(["--", url])
    if destination is not None:
        argv.append(str(destination))
    if context.dry_run:
        return ok(context, changed=[str(destination)] if destination else [], output=" ".join(argv))
    result = require_success(run(argv, cwd=cwd, timeout=3600, token=context.token), "git clone")
    output = (result.stderr or result.stdout or "").strip()
    return ok(context, changed=[str(destination)] if destination else [], output=output)


def _repo_paths(context: ActionContext) -> list[Path]:
    folders = folders_only(context)
    if not folders:
        raise InvalidArgument("select a repository folder")
    return [item.path for item in folders]


def _git(context: ActionContext, repo: Path, arguments: list[str]) -> str:
    git = context.require("git", hint="install git")
    result = require_success(
        run([git, "-C", str(repo), *arguments], timeout=3600, token=context.token),
        f"git {arguments[0] if arguments else ''}".strip(),
    )
    return (result.stdout or result.stderr or "").strip()


def status(context: ActionContext) -> ActionResult:
    chunks: list[str] = []
    for repo in _repo_paths(context):
        context.check_cancel()
        if context.dry_run:
            chunks.append(f"{repo}: git status --porcelain=v1 --branch")
            continue
        chunks.append(f"{repo}:\n{_git(context, repo, ['status', '--porcelain=v1', '--branch'])}")
    return ok(context, changed=[], output="\n".join(chunks))


def fetch(context: ActionContext) -> ActionResult:
    chunks: list[str] = []
    for repo in _repo_paths(context):
        context.check_cancel()
        if context.dry_run:
            chunks.append(f"{repo}: git fetch --prune")
            continue
        chunks.append(f"{repo}:\n{_git(context, repo, ['fetch', '--prune'])}")
    return ok(context, changed=[], output="\n".join(chunks))


def pull(context: ActionContext) -> ActionResult:
    chunks: list[str] = []
    for repo in _repo_paths(context):
        context.check_cancel()
        if context.dry_run:
            chunks.append(f"{repo}: git pull --ff-only")
            continue
        chunks.append(f"{repo}:\n{_git(context, repo, ['pull', '--ff-only'])}")
    return ok(context, changed=[], output="\n".join(chunks))
