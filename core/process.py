# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Subprocess helper that never invokes a shell."""

from __future__ import annotations

import os
import signal
import subprocess
import time
from collections.abc import Sequence
from dataclasses import dataclass

from .cancellation import CancellationToken
from .errors import Cancelled, InvalidArgument, OperationFailed


@dataclass(frozen=True)
class ProcessResult:
    argv: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def _validate_argv(argv: Sequence[str]) -> list[str]:
    if isinstance(argv, (str, bytes)):
        raise InvalidArgument("argv must be a list of arguments, never a shell string")
    args = list(argv)
    if not args or not all(isinstance(item, str) and item for item in args):
        raise InvalidArgument("argv must contain non-empty strings")
    return args


def _terminate(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    try:
        if os.name != "nt":
            os.killpg(os.getpgid(process.pid), signal.SIGTERM)
        else:
            process.terminate()
    except (ProcessLookupError, PermissionError, OSError):
        try:
            process.kill()
        except OSError:
            pass


def run(
    argv: Sequence[str],
    *,
    cwd: str | os.PathLike[str] | None = None,
    timeout: float | None = None,
    token: CancellationToken | None = None,
    env: dict[str, str] | None = None,
) -> ProcessResult:
    """Run an argv vector with ``shell=False`` and cooperative cancel."""
    args = _validate_argv(argv)
    process = subprocess.Popen(
        args,
        cwd=os.fspath(cwd) if cwd is not None else None,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        shell=False,
        start_new_session=(os.name != "nt"),
    )
    stopped = False

    def _cancel() -> None:
        nonlocal stopped
        stopped = True
        _terminate(process)

    if token is not None:
        token.on_cancel(_cancel)

    deadline = time.monotonic() + timeout if timeout is not None else None
    stdout = ""
    stderr = ""
    try:
        while True:
            if token is not None:
                token.check()
            if deadline is not None and time.monotonic() >= deadline:
                stopped = True
                _terminate(process)
                raise OperationFailed(
                    "process timed out",
                    details={"argv": args, "timeout_seconds": timeout},
                )
            try:
                stdout, stderr = process.communicate(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                continue
    finally:
        if process.poll() is None:
            _terminate(process)
        try:
            tail_out, tail_err = process.communicate(timeout=5)
            if not stdout:
                stdout = tail_out or ""
            if not stderr:
                stderr = tail_err or ""
        except Exception:  # noqa: BLE001 - keep the original failure
            pass

    if stopped or (token is not None and token.cancelled):
        raise Cancelled("operation cancelled")
    return ProcessResult(
        argv=tuple(args),
        returncode=process.returncode if process.returncode is not None else -1,
        stdout=stdout or "",
        stderr=stderr or "",
    )


def require_success(result: ProcessResult, what: str) -> ProcessResult:
    if not result.ok:
        detail = (result.stderr or result.stdout or "").strip()
        raise OperationFailed(
            f"{what} failed with exit code {result.returncode}",
            details={"argv": list(result.argv), "output": detail[-4000:]},
        )
    return result
