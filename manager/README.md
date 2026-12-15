# RedClaw Launcher — GTK4 / libadwaita

The desktop UI is written in Rust, using GTK4 and libadwaita.
The Python JSON backend and Nautilus extensions remain unchanged.

## Run locally

Requirements: Rust/Cargo, GTK4 development libraries, libadwaita development
libraries, pkg-config and Python 3.

```bash
cd manager
cargo run
```

The UI resolves `../backend/redclaw.py` relative to `manager/`. For a
different working directory, set `REDCLAW_BACKEND` to the absolute path.

```bash
cargo test
cargo build --release
```

## Capabilities

- Detects local file managers and their installed RedClaw integrations.
- Installs, updates, enables, disables and removes supported integrations using
  the existing backend, with explicit confirmation and preflight checks.
- Manages GNOME Shell extensions from the existing GNOME catalog.
- Discovers repositories from the `redclaw-hub` GitHub Repository Topic,
  restricted to the `zonaro` account.
- Does not automatically execute scripts in discovered repositories.
- GitHub-discovered projects not yet registered in the trusted backend are
  displayed with install/update/remove controls when their latest release supplies an architecture-compatible AppImage and SHA-256 checksum.

For another owned project, add the GitHub repository topic `redclaw-hub`, **or register its public `zonaro/<name>` URL in the app's GitHub tab**, and publish
an x86_64 or aarch64 AppImage plus `<asset-name>.sha256` (or SHA256SUMS).
The native GitHub tab discovers tagged and explicitly registered repositories; it never executes remote
installation scripts or replaces untracked local files. Every download requires
a read-only preview and explicit confirmation. A checksum checks transport
integrity, not publisher trust; users must still trust the project.

The UI never needs root itself; existing backend privileges/PolicyKit rules
are unchanged. On the installed AppImage, the launch script sets
`REDCLAW_BACKEND` and `REDCLAW_PAYLOAD`.

## Importing other Nautilus extensions

The **Arquivos > Importar extensão .py local** action accepts any single,
valid UTF-8 Python 3 module (up to 4 MiB). Its syntax and checksum are checked
without executing it. After a second explicit confirmation, the file is copied
to the per-user Nautilus Python extension folder. Dependencies and support
files must be provided separately by the publisher; generic installation
cannot guarantee that every third-party module is compatible with the host
version of Nautilus. Imported files appear in the UI and may be safely
removed as long as they remain unchanged.

**Security warning:** Nautilus executes imported Python plugins as the current
user at its next start. Only import source you have inspected and trust.
This feature does not install arbitrary shell scripts or system packages.


## Android / scrcpy integration

The **Android** section uses an embedded, reviewed copy of
[zonaro/scrcpy-installer](https://github.com/zonaro/scrcpy-installer) to manage
scrcpy for the current Linux user. It never executes scripts downloaded at
runtime, never invokes sudo, never installs distribution packages, and fails if
the official release SHA256SUMS cannot be verified. Runtime prerequisites
(libudev and a compatible adb) remain the user's responsibility.

The Python adapter is `backend/scrcpy_installer.py`; the reviewed script is in
`integrations/scrcpy-installer/install.sh`. The script is packaged by
`scripts/build-appimage.sh` and located through `REDCLAW_SCRCPY_SCRIPT`.

## Mopivo (future integration)

Mopivo is an **independent wallpaper manager**, not another RedClaw settings
screen. Its private repository currently contains planning materials only, with
no executable release. The RedClaw Projects catalog shows an honest
"planning" placeholder. When the project publishes an AppImage and checksum,
register the public `zonaro/mopivo` repository (or add the `redclaw-hub`
topic) and install it through the normal project flow. Wallpapers, editor and
provider settings belong in Mopivo's own window and process.

## Architecture rule

RedClaw's desktop manager is **Rust-only**. Its existing Nautilus plugins and
catalog/install backend intentionally remain Python. There is no Flutter
runtime or Flutter source in the manager.


## Additional repository integrations

- **GNOME**: the catalog already includes Markdown Sticky Notes (GNOME Shell)
  and GNOME Web Search Provider (D-Bus provider). Installed add-ons display a
  **Configurar** button opening their own preferences windows.
- **Projetos → Navegadores → AppImage Grab**: install/update/remove a
  commit-pinned browser integration from \`zonaro/AppImage-Grab\`. Requires
  Git, Python 3 and Linux. Downloads the user's approved Git revision, checks
  the resulting commit **before executing its installer**, and records owned
  files. Does not inject browser extensions or automatically enable downloads.
  Follow the local guide in your browser after installing the host.
- **Remove AI Watermarks** is already listed in the file manager catalog.
  Do not separately execute the legacy multi-file-manager installer.
- **Mopivo** remains an independent standalone wallpaper app, currently in
  planning and without an installable Linux release.

The AppImage Grab integration runs a reviewed **GitHub commit**, not an
officially signed package. Treat this as execution of user-approved source
code: commit hashes pin identity, but are not a publisher signature.

For design rationale, safety and ownership rules see
\`docs/integrations.md\`.
