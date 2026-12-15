# RedClaw Launcher: project integration design

## Separation of responsibilities

RedClaw is the **GNOME-focused hub**. Existing tabs manage file-manager
extensions and GNOME Shell add-ons. The Projects tab manages standalone
AppImage releases, each from its own repository. Desktop applications remain
independent, with their own windows and settings; do not embed a second
application's entire UI in RedClaw.

## scrcpy-installer: Android tab

`zonaro/scrcpy-installer` already provides a tested Linux shell installer for
the official Genymobile/scrcpy releases. RedClaw adds a native GTK4 section
to show local status and perform install, update and remove actions. The
backend calls the reviewed **bundled** shell file; it does not fetch and
execute shell code from the internet.

- Supported in this integration: Linux x86_64/glibc, **~/.local** only.
- No sudo, system-wide installation, or implicit dependency installation.
- Version checked using the official GitHub API; user approval before changes.
- Official scrcpy tarball must pass SHA-256 from `SHA256SUMS.txt`, or
  installation aborts (fail-closed adaptation to the source script).
- Existing unmanaged binaries or links are protected from overwrites/removal.
- Other arches and Linux musl use the original project's documented package
  manager instructions; RedClaw doesn't silently elevate privileges.
- Per-device shortcut customization stays in the dedicated installer project.
  A later native settings window is appropriate if user demand warrants it.

**Source revision:** `zonaro/scrcpy-installer@32dec830696722af415f266546a86213b920527e`.
License: MIT per upstream README. See the bundled integration notice.
Update the copy deliberately and re-run checksum, ownership and GUI tests.

## Mopivo: Projects catalog now, separate window later

The current private `zonaro/mopivo` repository contains a product plan but
no executable application. RedClaw shows the name and planned status only.
There is no fake Install/Open action. The wallpaper library, media sources,
editor, multi-monitor rules and background processes belong in Mopivo itself.

Future integration: publish a Linux AppImage + SHA256SUMS in Mopivo's own
repository, decide whether it becomes public, then add the `redclaw-hub`
topic or register the repository explicitly. This uses the existing safe
Projects installer and avoids building a second wallpaper manager in RedClaw.
A user-requested dedicated window can be added only once Mopivo ships.

## Removing Flutter

All `manager/lib`, `manager/test`, `manager/linux`, pubspec and Dart
configuration files are obsolete after Rust migration and are removed.
`manager/i18n.json` remains because the Rust UI uses its translations.
The old Flutter-runner patch and associated tests are replaced with native
GTK4/AppImage validation. The Python Nautilus extensions remain intact.
