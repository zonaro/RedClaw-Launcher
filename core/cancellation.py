# -*- coding: utf-8 -*-
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Cooperative cancellation for long-running headless operations."""

from __future__ import annotations

import threading
from collections.abc import Callable

from .errors import Cancelled


class CancellationToken:
    def __init__(self) -> None:
        self._event = threading.Event()
        self._callbacks: list[Callable[[], None]] = []

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        if self._event.is_set():
            return
        self._event.set()
        for callback in list(self._callbacks):
            try:
                callback()
            except Exception:  # noqa: BLE001 - cancellation must not fail
                pass

    def check(self) -> None:
        if self.cancelled:
            raise Cancelled("operation cancelled")

    def on_cancel(self, callback: Callable[[], None]) -> None:
        if self.cancelled:
            callback()
            return
        self._callbacks.append(callback)
