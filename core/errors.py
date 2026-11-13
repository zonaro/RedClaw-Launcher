# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Predictable errors and process exit codes shared by CLI and adapters."""

from __future__ import annotations

from typing import Any

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_USAGE = 2
EXIT_DEPENDENCY = 3
EXIT_UNSUPPORTED = 4
EXIT_OPERATION = 5
EXIT_CANCELLED = 130


class CoreError(Exception):
    """Base error carrying a stable machine code and an exit status."""

    code = "core-error"
    exit_code = EXIT_OPERATION

    def __init__(self, message: str, *, details: Any | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details is not None:
            payload["details"] = self.details
        return payload


class UsageError(CoreError):
    code = "usage-error"
    exit_code = EXIT_USAGE


class ManifestError(CoreError):
    code = "invalid-manifest"
    exit_code = EXIT_OPERATION


class UnknownExtension(CoreError):
    code = "unknown-extension"
    exit_code = EXIT_USAGE


class UnknownAction(CoreError):
    code = "unknown-action"
    exit_code = EXIT_USAGE


class UnsupportedSelection(CoreError):
    code = "unsupported-selection"
    exit_code = EXIT_UNSUPPORTED


class UnsupportedURI(UnsupportedSelection):
    """Unsupported URI input, reported as an unsupported selection."""


class UnsupportedAction(CoreError):
    code = "unsupported-action"
    exit_code = EXIT_UNSUPPORTED


class DependencyMissing(CoreError):
    code = "dependency-missing"
    exit_code = EXIT_DEPENDENCY

    def __init__(self, dependency: str, *, hint: str | None = None) -> None:
        message = f"missing required dependency: {dependency}"
        super().__init__(message, details={"dependency": dependency, "hint": hint})


class ConfirmationRequired(CoreError):
    code = "confirmation-required"
    exit_code = EXIT_USAGE


class Cancelled(CoreError):
    code = "cancelled"
    exit_code = EXIT_CANCELLED


class InvalidArgument(CoreError):
    code = "invalid-argument"
    exit_code = EXIT_USAGE


class OperationFailed(CoreError):
    code = "operation-failed"
    exit_code = EXIT_OPERATION
