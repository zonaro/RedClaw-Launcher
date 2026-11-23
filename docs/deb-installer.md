# Distro-independent Debian application installation

The Nautilus **Install package** action has two capability-based paths:

- **APT available:** use `apt`, or `apt-get` when only that command is present,
  through the existing PolicyKit confirmation flow. APT manages the system
  package, dependencies and scripts. Dependency simulation failures are reported,
  not displayed as an empty dependency list.
- **No APT:** extract and register applications for the current user only. No
  root authentication, `dpkg`, package conversion or native dependency transaction
  is needed. The confirmation window explains the compatibility limitations.

## Per-user locations

An absolute, nonempty `XDG_DATA_HOME` is honored. An unset, empty or relative value
uses `$HOME/.local/share`, following the XDG Base Directory specification.

| Artifact | Location relative to the data directory |
| --- | --- |
| Package filesystem, preserving `usr/`, `opt/`, etc. | `redclaw-file-tools/deb/<Package>/` |
| Generated executable wrappers | `redclaw-file-tools/deb/<Package>/.redclaw/bin/` |
| Namespaced application entries | `applications/redclaw-deb-<Package>-*.desktop` |
| Application icons | Original paths inside the isolated package filesystem |

There is no system-path extraction and no distro-specific guess such as putting
foreign files directly into `/usr` or `/opt`. Shared user binaries, themes and
unrelated application entries are not overwritten. The wrapper's environment
points at packaged commands, application resources and private library folders;
it does not modify the user's login configuration or system linker settings.

`update-desktop-database` runs when available. Its absence or failure does not
invalidate an otherwise installed application. Desktop shells may refresh their
menus asynchronously.

## Application and icon detection

1. Prefer desktop entries from `usr/share/applications` or
   `usr/local/share/applications`. If neither contains entries, inspect bundled
   `opt` desktop files. Keep distinct applications, translations, MIME types,
   terminal settings, visibility flags and desktop actions.
2. Resolve each declared executable against the package, including internal
   symlinks, `/opt` bundles, named public commands and `env NAME=value` prefixes.
   Relocate executable, working-directory, argument paths and icons. Keep desktop
   field codes such as `%U` and `%f`; use generated wrappers rather than shell
   command concatenation. Disable D-Bus activation so a relocated application
   actually uses its rewritten launch command.
3. With no packaged desktop metadata, register each distinct public executable
   found in standard bin folders or obvious application bundle locations.
   Deduplicate symlink aliases and exclude recognizable internal helpers,
   daemons, uninstallers and shared libraries. These inferred entries use a
   terminal because GUI-versus-CLI behavior cannot reliably be inferred from an
   arbitrary executable. Ambiguous named commands fail rather than selecting the
   first match. Invalid supplied desktop metadata is not silently ignored.
4. Prefer the declared packaged icon, then executable/application/package name
   matches in packaged icon themes, pixmaps and application bundles. Use an
   application's own generic `icon`/`logo` when identifiable, not an unrelated
   application's image. Retain an available declared theme name, or use
   `application-x-executable` when no suitable packaged icon is found. Icons use
   absolute installed paths, without overwriting global icon themes.

Desktop Entry strings and Exec arguments have separate escaping layers. Generated
Exec uses a stable `/bin/sh` interpreter and passes the trusted generated wrapper
as an argument (never `sh -c`). This also avoids GIO checking a literal-percent
executable path before expanding `%%`. Paths containing spaces, quotes,
backslashes, dollar signs, backticks and percent signs are regression-tested.

## Safety and lifecycle

The fallback accepts Debian ar format 2.0 with uncompressed, gzip, xz, bzip2 or
zstd control/data archives. Standard Python handles the first four. zstd uses
Python 3.14's `compression.zstd` or the host `zstd` executable; if neither is
available the installer reports the missing decompressor without publishing an
installation.

Extraction rejects traversal, duplicate archive paths, special devices/FIFOs,
links outside the package, cyclic/dangling links and file paths through link
parents. Internal absolute symlinks are rebased into the installed prefix.
Privileged permission bits are stripped. Control data, payload size, entry count
and desktop-file size have defensive limits. Common host architectures are
checked against the package control metadata; `Architecture: all` is accepted.

Files are staged before publication. Cancellation and publication failures remove
the new package and application entries; pre-existing files and symlinks are
preserved. Existing installations are deliberately refused: automatic upgrades
and an application-uninstall interface are not implemented. Removing the RedClaw
extension does not remove third-party applications installed with it.

Only install packages from trusted sources. This extraction is not a sandbox:
launching an installed executable still runs third-party code as your user.

## Compatibility limits

Extracting a `.deb` does not make every Debian application portable. In particular:

- Debian dependencies, services, MIME database changes and maintainer scripts are
  not installed or executed by the fallback.
- Missing/incompatible glibc, musl, loaders or shared libraries can still prevent
  execution. There is no `ldd` invocation, library download, `patchelf` rewriting
  or modification of system library configuration.
- Paths embedded inside binaries/scripts, shell-based launch commands and complex
  `env` options cannot generally be relocated. Desktop field codes inside quoted
  arguments have undefined specification behavior and are rejected.
- Library-only, service-only and packages without an identifiable application
  fail clearly rather than claiming a working application installation.
- Distribution-independent installation logic is not certification of arbitrary
  applications on every distro, desktop or architecture.

## Development checks

```bash
python3 -m unittest discover -s tests/unit -p 'test_deb_*.py' -v
python3 -m unittest discover -s backend/tests -p 'test_*.py' -v
bash -n install.sh
git diff --check
```

Fixtures build real `.deb` archives without Debian tools, use temporary HOME/XDG
directories, mock native APT/privilege commands and exercise actual generated
wrappers. When available, `desktop-file-validate` checks entries and GIO launches
a harmless fixture through the emitted desktop file, including a special-character
prefix. Selective installation and Debian/manager payload completeness are also
checked. These checks do not substitute for interactive GTK/menu acceptance on
target desktops; they never install packages into the host system.

Tracking: [parent issue #80](https://github.com/zonaro/RedClaw-File-Tools/issues/80),
[Project](https://github.com/users/zonaro/projects/6).
Specifications: [XDG Base Directory](https://specifications.freedesktop.org/basedir/latest/),
[Desktop Entry](https://specifications.freedesktop.org/desktop-entry/latest/),
[Icon Theme](https://specifications.freedesktop.org/icon-theme-spec/latest/).
