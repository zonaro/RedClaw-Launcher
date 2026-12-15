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
  informational only; independent signed-package installers are future work.

The UI never needs root itself; existing backend privileges/PolicyKit rules
are unchanged. On the installed AppImage, the launch script sets
`REDCLAW_BACKEND` and `REDCLAW_PAYLOAD`.
