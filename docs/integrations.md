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


## GNOME Notes and Web Search Provider

These two projects are **already** managed by the existing GNOME add-on
catalog; no duplicate installation code is needed:

- [Markdown Sticky Notes](https://github.com/zonaro/markdown-sticky-notes):
  GNOME Shell extension \`notes@redclaw.com.br\`; enable/disable/remove through
  the existing GNOME catalog; "Configurar" opens \`gnome-extensions prefs\`.
  The app stores its real note data as Markdown files, so settings and user
  notes are intentionally not removed when the extension is uninstalled.
- [GNOME Web Search Provider](https://github.com/zonaro/gnome-web-search-provider):
  a D-Bus/GNOME SearchProvider2 application, **not** a Shell extension. It
  installs into GNOME's search provider registration directories; configuring
  opens the installed \`gnome-web-search-provider-config\` GTK4 application.
  Where GNOME requires privileged manifest registration, ask explicitly rather
  than pretending a user-local .ini alone makes the provider active.

Both retain their separate upstream repositories. Install, remove and settings
launch happen through the existing backend/GTK4 UI. The installation state
never implies a search provider is active until GNOME sees its registration.

## AppImage Grab: Browser integration within Projects

[AppImage Grab](https://github.com/zonaro/AppImage-Grab) is **not** an AppImage.
It is a WebExtension for Chromium-family browsers and Firefox plus a
user-local Python Native Messaging host. Its Chrome/Firefox extension UI
belongs in the browser, and the Gear Lever/Shelly-specific AppImage operations
remain the responsibilities of those managers.

RedClaw has a dedicated **Browser integrations** section within Projects,
rather than adding an unrelated top-level application tab.

Installation workflow:

1. Check Linux/current-user and existing installation ownership, plus Git/Python.
2. Query \`zonaro/AppImage-Grab\` main's exact Git commit SHA for the preview.
3. Obtain separate, explicit approval to download **and execute** code from the
   displayed revision as the current user. No root privileges are requested.
4. Clone the repository over HTTPS into an isolated temporary directory,
   verify the exact downloaded commit matches the approved preview, then run
   its own \`install.sh\` with \`AIG_FROM_MAIN=1\` and \`AIG_OPEN_BROWSER=0\`.
   Do not pipe a remote HTTP response into a shell.
5. Check the recorded revision, Native Messaging launcher and managed files,
   saving checksums for protection against later unrelated edits.
6. Show/open the generated local browser installation guide. The browser
   extension **must still be enabled manually**. No CRX/XPI injection or
   browser policy changes take place.
7. On removal, refuse if tracked files or host manifests changed. Remove only
   the owned user-local host, browser Native Messaging registrations and
   unpacked extension files. Do not touch downloaded AppImages, Gear Lever,
   Shelly, or the browser's own extension settings.

There is intentionally no implication that the browser extension is already
enabled merely because its Native Messaging bridge was installed.

## Other repositories assessed

- [remove-ai-watermarks-contextmenu](https://github.com/zonaro/remove-ai-watermarks-contextmenu):
  functionality already exposed in the RedClaw file manager catalog as
  \`ai-watermarks\`. Maintain one installation authority; do not register a
  second competing native menu.
- [screenrecorder](https://github.com/zonaro/screenrecorder): browser-only
  screen recorder. Keep it separate for now; consider a browser integration
  after it has a supported signed distribution channel.
- [vscode-installer](https://github.com/zonaro/vscode-installer): writes to
  \`/opt\` and \`/usr\` with sudo and terminates VS Code processes. Deliberately
  not executable through the RedClaw generic installer.
- [linuxtoys](https://github.com/zonaro/linuxtoys): a complete general Linux
  software distribution platform, not a RedClaw-specific extension. Keep it
  independent rather than duplicating its capabilities.
- KDE-only/Windows/Android-only/web-only services are outside the GNOME hub
  unless a future signed and independently launchable Linux artifact exists.
- **Jolven:** discontinued, intentionally excluded. Do not discover,
  advertise, restore or install it.
