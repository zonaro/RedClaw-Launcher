# -*- coding: utf-8 -*-
#
# RedClaw File Tools - shared core
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""File-manager independent contracts and operations.

The legacy Nautilus extensions keep working unchanged. New front-ends
(Nautilus, Nemo, Caja, Dolphin service menus, Thunar actions, the Flutter
manager and the CLI) consume this package instead of re-implementing file
operations or guessing dependency state.
"""

__version__ = "0.1.0"
CATALOG_SCHEMA_VERSION = 1
