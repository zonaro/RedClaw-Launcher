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
