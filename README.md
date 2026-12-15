# 🦀 RedClaw Launcher

**RedClaw Launcher** is an evolving collection of Linux file-manager extensions managed by a native **Rust / GTK4 / libadwaita AppImage**. It preserves the original Nautilus Python extensions while introducing independent installation for other file managers.

> **Current status:** the universal manager and build workflow are the initial implementation. Nautilus retains the original plugins; Dolphin, Nemo, Caja, Thunar and (experimental) PCManFM-Qt currently support only selected portable actions. See [universal architecture and limitations](docs/universal/architecture.md). Do not interpret compatibility as full feature parity.

## Project integrations

- **Android / scrcpy:** built-in GTK4 installation and update panel backed by
  the reviewed `zonaro/scrcpy-installer` Linux script, with mandatory upstream
  checksums, explicit confirmation, and user-local installation only.
- **Mopivo:** future standalone wallpaper manager. Its separate development
  project currently has no Linux release to install; RedClaw displays a
  non-interactive upcoming-project entry rather than pretending to manage it.

- **GNOME add-ons:** Markdown Sticky Notes and GNOME Web Search Provider are
  already supported; native **Configurar** actions open their independent
  preferences.
- **Browser integrations / AppImage Grab:** install or update the browser's
  Native Messaging bridge from an explicitly approved Git commit and then
  manually enable the extension using the generated local guide.
- **AI watermark tools:** already present in the file-manager extension catalog,
  with no duplicate installer.

The RedClaw desktop manager is written in **Rust**, with no Flutter sources.
Its Python Nautilus extensions and supporting Python installation backend
remain unchanged. See [integration design](docs/integrations.md).

## AppImage manager

GitHub Releases: [Download RedClaw Launcher](https://github.com/zonaro/RedClaw-Launcher/releases).

The manager detects **all installed supported file managers**, lets you choose one, recommends extensions based on each manager's capabilities, previews missing host dependencies and installs, updates or removes **each extension independently for each manager**. It supports **Portuguese (BR), English, Spanish, French and German**.

The AppImage may be closed after installation; menus run from user-local files. On Linux, system dependencies are installed through apt, dnf, pacman or zypper after confirmation (using PolicyKit for privileges). Other package managers require manual handling for now. Unmanaged legacy installations are protected from overwrites.

### Development

Work tracking: [GitHub Project](https://github.com/users/zonaro/projects/6).

```bash
python3 backend/redclaw.py --json inventory
python3 -m unittest discover -s backend/tests -p 'test_*.py' -v
cd manager
cargo run
```

### Build and versioning

```bash
bash scripts/build-appimage.sh
```

The native manager is in `manager/src/main.rs`; the original Python backend and Nautilus extension scripts remain intact. The Projects tab discovers public `zonaro` repositories tagged `redclaw-hub` or registered manually. It installs only AppImage releases that publish a SHA-256 checksum, with explicit approval; it never runs remote installation scripts. Other package formats still need dedicated adapters.\n\nBuilds are named `YY.DDD.HHMM` using the **America/Sao_Paulo** date and time at compilation. CI runs [the AppImage release workflow](.github/workflows/appimage-release.yml), publishes `RedClaw_File_Tools-<version>-x86_64.AppImage`, and creates **English-language GitHub Releases** with SHA-256 checksums.

**Optional AI watermark integration:** tracked in [#72](https://github.com/zonaro/RedClaw-File-Tools/issues/72); it is not installed with the default extensions.

---

## Existing Nautilus extensions (legacy documentation)


> A collection of productivity-focused Python extensions for **Nautilus (GNOME Files)**, adding powerful tools directly into the right-click context menu.

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white)
![GTK](https://img.shields.io/badge/GTK-4.0-4A86CF?style=flat-square&logo=gtk&logoColor=white)
![Libadwaita](https://img.shields.io/badge/Libadwaita-1.x-78ACD8?style=flat-square)
![GNOME](https://img.shields.io/badge/Nautilus-46+-4A86CF?style=flat-square&logo=gnome&logoColor=white)
![License](https://img.shields.io/badge/License-GPL--3.0-green?style=flat-square)
![PPA](https://img.shields.io/badge/PPA-launchpad-E95420?style=flat-square&logo=ubuntu&logoColor=white)

---
[Visit Online Nautilus Extensions](https://tofmicro.pages-perso.free.fr/)  

<img width="1153" height="781" alt="website" src="https://github.com/ToFpon/Nautilus-Extensions/blob/main/website.png" />

## 🚀 Quick install via PPA (Ubuntu / Zorin OS / Mint)

The easiest way — packages are signed, auto-updated through `apt`, and properly handle dependencies.

```bash
sudo add-apt-repository ppa:nourpon/nautilus-extensions
sudo apt update

# Install everything at once
sudo apt install \
  nautilus-dual-panel \
  nautilus-column-browser \
  nautilus-archive-browser \
  nautilus-extract-here \
  nautilus-compress-pdf \
  nautilus-merge-pdf \
  nautilus-watermark-pdf \
  nautilus-preview-panel \
  nautilus-deb-installer \
  nautilus-search-content \
  nautilus-video-to-audio \
  nautilus-duration-column \
  nautilus-cut-dim \
  nautilus-progress-mirror \
  nautilus-edit-gedit \
  nautilus-folder-color-revival \
  nautilus-hidden-dim-icon
  # (or nautilus-hidden-dim-all instead of -icon)

# Extensions activate at next login — or run this now to enable them immediately:
nautilus-extensions-tof-link

# Restart Nautilus
nautilus -q
```

> 💡 You can also install individual packages — `apt` will pull only what each one needs.

> ℹ️ Above is the **upstream** PPA (`ppa:nourpon/nautilus-extensions`, packages `nautilus-*`,
> paths under `/usr/share/nautilus-extensions-tof/`). This fork keeps full compatibility with
> those extensions, but also ships its **own namespaced packaging** (no file conflicts with
> upstream) plus a selective manual installer. Pick **one** method per machine.

---

## 🚀 PPA próprio (fork zonaro — Ubuntu / Zorin OS / Mint)

Build a partir de `debian/` neste repo (ver `debian/README.launchpad.md`). Nomes e caminhos usam
o prefixo `zonaro-` para não conflitar com o PPA upstream.

```bash
sudo add-apt-repository ppa:zonaro/nautilus-extensions
sudo apt update

# Tudo de uma vez
sudo apt install zonaro-nautilus-all

# Ou extensões individuais — o apt puxa só as dependências de cada uma
sudo apt install zonaro-nautilus-dual-panel zonaro-nautilus-image-tools
sudo apt install zonaro-nautilus-archive-browser zonaro-nautilus-extract-here
# (instale hidden-dim-all OU hidden-dim-icon — eles conflitam entre si)

# Ativa na hora (ou no próximo login via autostart):
zonaro-nautilus-link
nautilus -q
```

Correspondência de nomes: `nautilus-<slug>` (upstream) → `zonaro-nautilus-<slug>` (este fork),
ex.: `nautilus-dual-panel` → `zonaro-nautilus-dual-panel`, `nautilus-edit-gedit` → `zonaro-nautilus-edit-with`.
Este fork ainda empacota as extensões novas que no upstream são só manuais:
`paste-into-file`, `file-tools`, `image-tools`, `dev-tools-minify`, `clone-repository`,
`media-converter` (+ `media_core/`).

---

## 🐧 install.sh (manual, multi-distro, seletivo)

Funciona em **apt / dnf / pacman / zypper**, instala só as dependências do que você escolher e
coexiste com o PPA (avisa se `/usr/share/zonaro-nautilus-extensions` existir).

```bash
# Tudo (one-liner, mesmo comportamento de antes no Fedora):
curl -fsSL https://raw.githubusercontent.com/zonaro/RedClaw-File-Tools/main/install.sh | bash

# Local:
./install.sh --list                              # lista os 28 slugs
./install.sh --only dual-panel,edit-with         # só essas
./install.sh --exclude hidden-dim-all            # tudo menos essas
./install.sh --all --yes --no-optional           # não-interativo
```

Compatibilidade: o `install.sh` antigo era Fedora/dnf-only e copiava tudo para
`~/.local/share/nautilus-python/extensions/` — o novo mantém esse default (`--all`),
então **não quebrou nada do PPA**: o PPA instala em `/usr/share/...` + symlinks por usuário,
o `install.sh` copia arquivos reais para o mesmo destino por usuário. Não use os dois
ao mesmo tempo na mesma máquina.

---

## 📦 Extensions

| Extension | Package | Description |
|---|---|---|
| 🗂️ **Dual Panel** | `nautilus-dual-panel` | Double-pane file manager inside Nautilus |
| 🧭 **Column Browser** | `nautilus-column-browser` | Miller-columns (macOS Finder style) folder browser |
| 🎨 **Comic Tools** | `zonaro-nautilus-comic-tools` | Open CBZ/CBR/CB7/CBT comics page by page, in natural order, with a page cache |
| 🧷 **Move and Symlink** | `zonaro-nautilus-move-and-symlink` | Move files/folders to another folder and leave a symlink at the original spot |
| 🗜️ **Archive Browser** | `nautilus-archive-browser` | Browse, extract and **create** archives |
| 📦 **Extract Here** | `nautilus-extract-here` | Fast extraction (7z, rar, zip…) with multi-volume & password |
| 🗜️ **Compress PDF** | `nautilus-compress-pdf` | PDF compression via Ghostscript |
| 🔗 **Merge PDF** | `nautilus-merge-pdf` | Merge multiple PDFs into one |
| 🔏 **Watermark PDF** | `nautilus-watermark-pdf` | Secure watermarking with flattening |
| 🔍 **Preview Panel** | `nautilus-preview-panel` | Dynamic file preview panel |
| 📦 **Deb Installer** | `nautilus-deb-installer` | APT installation or isolated per-user applications, with automatic launchers and icons |
| 🔎 **Search & Replace** | `nautilus-search-content` | Real text search & replace using grep/ripgrep |
| 🎵 **Video to Audio** | `nautilus-video-to-audio` | Extract audio from videos (MP3, M4A, OGG, OPUS, FLAC, WAV) |
| 🎬 **Video Tools** | `zonaro-nautilus-video-tools` | Convert videos + extract audio (MP3, M4A, Opus, FLAC, WAV) with batch progress |
| 🎵 **Audio Tools** | `zonaro-nautilus-audio-tools` | Convert audio files (MP3, M4A, Opus, OGG, FLAC, WAV) with batch progress |
| 🎬 **Media Converter** | `zonaro-nautilus-media-converter` | Shared FFmpeg/Pillow conversion core + dialogs used by the Video/Audio/Image tools |
| ⏱️ **Duration Column** | `nautilus-duration-column` | Duration column for audio/video files |
| ✂️ **Cut Item Dimmer** | `nautilus-cut-dim` | Visual dimming of cut (Ctrl+X) files |
| 📊 **Progress Mirror** | `nautilus-progress-mirror` | Pop-up window mirroring long copy/move progress |
| ✏️ **Edit With** | `nautilus-edit-gedit` | Open text files with any installed editor (alphabetical submenu) |
| 📁 **Folder Color Revival** | `nautilus-folder-color-revival` | Color & emblem tagging + layered icon editor with icon auto-detect + Dolphin (KDE) color import |
| 👁️ **Hidden Dim (icon)** | `nautilus-hidden-dim-icon` | Dim only the icon of hidden files |
| 👁️ **Hidden Dim (all)** | `nautilus-hidden-dim-all` | Dim icon + label of hidden files |
| 📋 **Paste Into File** | — (manual install) | Save clipboard as .txt/.png/.jpg/.zip with preview |
| 🗂️ **File Tools** | — (manual install) | Friendly-name, copy-path, enum-rename, clean-empty, timestamp-folder, symlinks, base64, copy-content |
| 🖼️ **Image Tools** | — (manual install) | Grayscale, invert, crop, circle, resize, watermark, optimize-web (Pillow) + **Annotate** editor (rectangle/ellipse/arrow/text, undo-redo, zoom) and nested **Convert Image** (PNG/JPEG/WebP/ICO/256px square) submenu |
| 🔧 **Dev Minify** | — (manual install) | Minify JS/CSS files (regex-based, `.min.ext`) |
| 📥 **Clone Repository** | — (manual install) | Clone any git repo into the current folder (URL paste + `gh` autocomplete); inside repos a Git submenu offers Pull/Push/Fetch/Status/History/Commit/Branch/Stash |
| 🖥️ **Terminal Tools** | `zonaro-nautilus-terminal-tools` | Run scripts in the default terminal (with or without sudo), open a terminal in any folder, and open a synced terminal that follows the window as you navigate |
| 🔧 **Common** | `nautilus-extensions-tof-common` | Shared linker script (installed automatically) |

> 🌍 All extensions support **French 🇫🇷 · English 🇬🇧 · German 🇩🇪 · Spanish 🇪🇸 · Portuguese (BR) 🇧🇷**.

### Installing `.deb` applications on other distributions

The Deb Installer detects `apt`/`apt-get`, not a distribution name. With APT it
keeps the native authenticated installation. Without APT it installs relocatable
applications under `$XDG_DATA_HOME/redclaw-file-tools/deb/<package>` (default:
`~/.local/share/redclaw-file-tools/deb/<package>`) and registers their `.desktop`
entries in the current user's applications menu. Packaged launchers, executable
paths and icons are detected automatically, including multiple applications.

This fallback needs neither root nor `dpkg`. It does **not** run Debian scripts,
install system dependencies or guarantee compatibility with every Debian binary.
See [installation behavior, safety and limitations](docs/deb-installer.md).

---

## ⚙️ Manual installation (advanced)

If you prefer not to use the PPA, you can install extensions manually:

### Prerequisites

```bash
sudo apt install \
  python3-nautilus \
  python3-gi \
  gir1.2-gtk-4.0 \
  gir1.2-adw-1 \
  gir1.2-nautilus-4.0 \
  ghostscript \
  ffmpeg \
  python3-pypdf \
  python3-cairo \
  python3-pil \
  p7zip-full \
  unrar \
  poppler-utils
```

### Install

```bash
git clone https://github.com/ToFpon/Nautilus-Extensions.git
cd Nautilus-Extensions

mkdir -p ~/.local/share/nautilus-python/extensions/
cp *.py ~/.local/share/nautilus-python/extensions/
rm -rf ~/.local/share/nautilus-python/extensions/__pycache__

nautilus -q
```

---

## 🏗️ Architecture (PPA version)

All packages install scripts into a dedicated namespace:

```
/usr/share/nautilus-extensions-tof/          ← system install (PPA)
├── dual-panel.py
├── column-browser.py
├── archive-browser.py
├── extract-here.py
└── ...

~/.local/share/nautilus-python/extensions/   ← per-user (auto symlinks)
├── dual-panel.py → /usr/share/nautilus-extensions-tof/dual-panel.py
└── ...
```

The shared **`nautilus-extensions-tof-common`** package handles symlink creation for every user at session start via `xdg-autostart`. The **RedClaw Launcher native Rust manager** now manages extension activation per file manager, while preserving the existing shared-package workflow.

If an extension is disabled (moved to `~/.local/share/nautilus-python/extensions/disabled/` by the manager), the link will **not** be recreated at next login — your preference is respected.

---

## 🌟 Featured: Dual Panel

A complete dual-pane file manager living inside Nautilus, launched with **F3** or via the right-click context menu.

**Views (independent per panel):**
- 📋 List view — Name · Size · Modified columns with sortable header
- ⊞ Grid view — Large icons (48px) with filename, toggle button in toolbar

**Smart integrations (auto-detected):**
- 📦 **Extract Here** button + context menu — appears only if `nautilus-extract-here` is installed AND all selected files are archives
- 🎵 **Video to Audio** button + context menu — appears only if `nautilus-video-to-audio` is installed AND all selected files are videos
- 👻 **Hidden file dimming** — auto-applied if `nautilus-hidden-dim-icon` or `nautilus-hidden-dim-all` is installed
- Buttons appear in the bottom bar (after Move →) to avoid layout shifts in the toolbar

**File operations:**
- Copy/Move between panels with **rsync progress bar**
- Drag & Drop support (intra and inter-panel)
- Native context menu (open, cut, copy, paste, rename, trash, delete, properties)
- F3 toggle to open/close the dual-panel window
- F7 to launch Archive Browser on selection

**Navigation:**
- Nautilus-style sidebar (favorites, bookmarks, mounted volumes)
- Native view mode sync with Nautilus preferences
- Cross-extension awareness (live re-detection of installed extensions)

---

## 🧭 Featured: Column Browser

A fast, standalone Miller-columns (macOS Finder style) folder browser — for when you just need to *find something*, not manage files. Launched with **F9** or via the right-click context menu.

- Chained, horizontally-scrolling folder columns — drill down without losing your place
- Drag-to-resize columns
- Asynchronous per-column loading through GIO (the same mechanism Nautilus uses) — large folders open instantly
- Deliberately single-pane and read-focused; for copy/move between locations, use **Dual Panel**

---

## 🔍 Featured: Search & Replace

A reliable text content search **and replace** — much more dependable than Nautilus' built-in search which relies on Tracker3 indexing. Two native tabs:

**🔎 Search tab**
- Uses **grep** (always available) or **ripgrep** for speed (if installed)
- Filterable by file extensions (`py,txt,md`, etc.)
- Recursive or current folder only
- Case sensitive / regex options
- Skips binary files and heavy folders (`.git`, `node_modules`, `__pycache__`)
- Threaded search — UI stays responsive
- Double-click to open file, right-click for context menu

**🔁 Search & Replace tab**
- **Live preview** of every change: old text struck through in red → new text in green
- **Per-line checkboxes** — select exactly which occurrences to replace (master check-all in header)
- **Confirmation dialog** before writing, showing the number of affected files
- **Automatic `.bak` backup** of each modified file
- Line-precise replacement (only checked lines are touched)
- Native toast confirmation after applying
- Current folder shown in both tabs
- Launchable anywhere with **F8**

```bash
# Optional: faster search with ripgrep
sudo apt install ripgrep
```

---

## 🎵 Featured: Video to Audio

Batch audio extraction from video files with ffmpeg.

- **6 output formats**: MP3, M4A, OGG, OPUS, FLAC, WAV
- **4 quality levels**: 320 / 192 / 128 kbps, or stream copy (no re-encoding)
- **Real-time progress bar** with percentage (parsed from ffmpeg output)
- **Per-file status indicator** ✓ / ✗
- **Destination folder selector**
- Cancel button kills the ffmpeg process group cleanly

---

## 📦 Featured: Deb Installer

Visual installer for `.deb` packages — perfect for users migrating from Windows.

- Right-click any `.deb` file → **Install package**
- Displays name, version, description
- **Automatic dependency check** — lists missing packages before install
- Real-time scrollable terminal output, color-coded
- Authentication via `pkexec` (graphical password prompt)

---

## 🗜️ Featured: Archive Browser

A complete archive manager replacing **file-roller** entirely.

- Supports ZIP, 7z, RAR, TAR, GZ, BZ2, XZ, CAB, ISO, and many more
- **Multi-volume 7z** (`.001`, `.002`...) and **multi-volume RAR**
- Password-protected archives with prompt
- Collapsible tree view, smart cache, selective extraction
- Native GTK4 drag & drop
- Create new archives from selected files

---

## 📦 Featured: Extract Here

Streamlined archive extraction without opening file-roller.

- Right-click any archive → **Extract here**
- Supports ZIP, 7z, RAR, TAR, GZ, BZ2, XZ, CAB, ISO and many more
- **Multi-volume 7z** (`.001`, `.002`...) and **multi-volume RAR**
- Password-protected archive detection with prompt
- Real-time extraction progress dialog
- Auto-detection of single-file vs folder archives

---

## 📄 PDF tools

Three complementary tools for everyday PDF tasks, all powered by Ghostscript or pypdf.

### 🗜️ Compress PDF
- 4 quality presets (screen, ebook, printer, prepress)
- Real-time size comparison (before/after)
- Batch compression
- OCR preprocessing with deskew + erosion/dilation (via ImageMagick + Tesseract)

### 🔗 Merge PDF
- Multi-file selection from Nautilus
- Drag-and-drop reordering
- Per-file page selection
- Output filename customization

### 🔏 Watermark PDF
- Text watermark with custom font, size, color and opacity
- Image watermark from file
- Position options (center, corners, tiled)
- Rotation angle adjustment
- Per-page or all-pages application
- Output flattening for security

---

## 🔍 Featured: Preview Panel

A dynamic side preview for selected files — see before you open.

- Image previews (PNG, JPG, WEBP, AVIF, etc.)
- Video thumbnails via `ffmpegthumbnailer`
- PDF first page preview
- Text file content preview
- Toggle via context menu

---

## 🎨 Featured: Comic Tools

Read comic archives without unpacking anything by hand: right-click a `.cbz`, `.cbr`, `.cb7` or `.cbt` and the pages open in your image viewer.

- Double-click also works — `install.sh` registers **Comic Reader** as the default handler for the comicbook MIME types (`xdg-mime`), so the archive opens as pages instead of an archive browser
- Natural page order (`page-2` before `page-10`), nested folders flattened
- Pages extracted once to `~/.cache/nautilus-comics/` (keyed by path + mtime + size), so reopening the same issue is instant
- Uses the viewer you already have (`loupe`, then `eog`, then `gwenview`)
- No dedicated comic reader required

> **Space-bar preview** is already handled by GNOME: Sushi routes the comicbook MIME types to the Evince comics backend shipped with `evince-libs`. This extension therefore ships no previewer plugin — it only adds the context-menu action, plus the cover in the Preview Panel.

---

## 🎨 Featured: Folder Color Revival — layered icon editor

Right-click a folder → **Personalizar…** (*Customize…*) opens a layered editor for the folder icon. The icon is a stack of independent layers, composited live while you edit.

See the [editor guide, portable SVG format and acceptance checklist](docs/folder-icon-editor.md).
Development and acceptance are tracked in the existing [GitHub Project](https://github.com/users/zonaro/projects/6)
and [correction milestone #42](https://github.com/zonaro/RedClaw-File-Tools/issues/42).

- **Image layers** — any PNG/JPEG/WebP/SVG you pick from disk, or drag from Nautilus / a browser onto the preview; **Ctrl+V** pastes an image from the clipboard (a copied file or a copied picture). The **Add image…** menu offers three explicit targets so nothing is silently overwritten: *Add as layer* (new image layer on top), *Replace selected layer* (overwrites the current image layer) and *Use as base image* (custom background in place of the themed folder icon — also available via right-click on any image layer row)
- **Detect icon…** — a menu item under *Personalizar…* and a *Detect icon…* button inside the editor scan the folder (two levels down, hidden and build folders skipped) for image files whose names look like icons in seven languages (favicon, logo, brasão, escudo, …); one match goes straight onto the stack, several open a chooser with previews, none report "No icon found" — the chosen file lands as a badge-sized image layer (scale 70), ready to adjust
- **Text layers** — any font installed on the machine, rendered to an image (size, bold, italic and text colour included)
- **Symbol layers** — search the bundled open-source monochrome symbol catalogue offline and insert a recolourable layer; this is separate from saved folder compositions
- **Emblem layers** — emblems from the current icon theme (the *Add emblem…* button is disabled when the theme has none)
- **Drag & drop** to reorder the stack — the list is top-first, so the first row is what you see on top. Dropping an image file *on a row* replaces that picture instead of adding a layer
- **Per-layer controls** — hue, saturation and opacity work on image, text and emblem layers alike, plus scale, rotation and X/Y offset
- **Live preview** — every change is rendered immediately; the composed icon is cached on disk and re-rendered only when the layers change
- **Base colours** — the folder's base colours (one row per shape of the theme's folder icon) are edited in the same dialog
- **Quick colours** — each swatch has its own colour; a swatch or the custom-colour chooser updates every base-colour row in the active scope
- **Custom base image** — replace the themed folder icon with any image of your choice as the composition base; persists with the folder's custom icon state
- **Folder theme** — apply another installed icon theme's folder shape to the selected folders only (materialised as a cached `metadata::custom-icon`, so the rest of the system keeps its theme)

### Folder and Global tabs

The dialog opens on the **Folder** tab, which customises the selected folders exactly as before. The **Global** tab customises the *default* folder icon — every folder without its own customization:

- The result is installed as a **derived icon theme** in `~/.local/share/icons/zonaro-folder-<digest>` that overrides only `folder` and inherits the rest from the base theme, then activated through `org.gnome.desktop.interface icon-theme`. Nautilus picks it up on reload (log out and back in, or restart Nautilus).
- Its **theme selector** chooses which installed theme the derived icon inherits — that is, the system icon theme for everything else.
- **Use the accent colour** tints the global icon with the GNOME accent colour and keeps following later accent changes (`accent-color` is watched through `Gio.Settings`; disable the toggle to stop following).
- **Restore the default folder icon** removes every derived theme and switches back to the theme that was active before.

Only one derived theme is kept at a time: applying the global icon again prunes the previous one. Changing the icon theme outside this extension is not re-derived — the global icon simply stops applying (documented simplification, tracked in issue #21).

Inside the editor:

| Gesture | Action |
|---|---|
| Drag on the preview | Move the selected layer |
| Scroll on the preview | Scale the selected layer |
| Shift + Scroll | Rotate the selected layer |
| Alt + Scroll | Opacity of the selected layer |
| Ctrl + Scroll | Hue of the selected layer |
| Ctrl + V | Paste an image from the clipboard |
| Ctrl + O | Open an SVG project (or a legacy project PNG) |
| Ctrl + S | Save an editable SVG project |
| Ctrl + Shift + S | Export the rendered icon as PNG |
| Ctrl + Shift + A | Toggle advanced mode (persisted across sessions) |
| Ctrl + A | Select all in text inputs; toggle advanced mode outside text inputs |
| Drop on the preview | Add the dropped images as layers |
| Drop on a layer row | Replace that image layer |
| Right-click a layer row | Use as base image / Remove layer |

### Symbols, projects and saved compositions

The **symbol gallery** contains monochrome artwork to add as new layers, not
already composed folder icons. Symbols retain their own colour and transforms.

**Save project…** writes a self-contained SVG which is also a displayable final
icon. Editable metadata, original images/masks/emblems and rendered layer
snapshots travel inside the file. Reopening does not require the original image
paths or theme; editing text on another machine may still require its font.
**Export PNG…** remains a separate bitmap export operation. Neither operation
applies the project to a folder.

**Saved compositions** is the separate history of previously generated icons
(stored under XDG cache, deduplicated by content hash). Each entry has:

- **Apply** — reapplies the icon to the current folder and restores the
  editor state so you can keep editing
- **Remove** — deletes the entry (blocked when a folder still uses it)

Icons are saved to the gallery automatically whenever you apply one, and
each entry remembers which folders use it.

Keep exported SVG projects outside the cache as backups. Removing cached files
that an applied icon references can break that icon; folder metadata does not
necessarily survive a copy to another filesystem or machine.

### Accent colour following (#35)

With **Use the accent colour** on, every shape takes the GNOME accent
hue and the icon keeps tracking `org.gnome.desktop.interface accent-color`
as it changes. The watcher re-applies every folder that follows the accent
automatically. Advanced mode (Ctrl+A) persists your preference across
sessions.

### Multi-selection (#37)

When several folders are selected, **Personalizar…**, **Detectar ícone…**,
**Reaplicar o último ícone** and **Restaurar** ask whether to apply to
*all folders* or *only the first* — nothing is applied silently to the
whole selection. Restore only clears customisation this extension owns
(GIO metadata, overlay state, gallery markers) and leaves Dolphin's
`.directory` and other extensions untouched.

The extension ships translations for Portuguese (default), English, French, German and Spanish, and degrades gracefully: without the optional editor module the menu entry is simply not shown, without `folder_icon_theme.py` the Global tab is simply absent, and missing fonts or emblems never break the rest of the extension.

---

## 👁️ Featured: Hidden File Dimming

Two complementary extensions (install only **one**) to reduce visual clutter when "Show hidden files" is enabled in Nautilus.

| Variant | Effect |
|---|---|
| `nautilus-hidden-dim-icon` | Dim only the icon |
| `nautilus-hidden-dim-all` | Dim both icon and label |

Both share the same engine:
- Event-driven via `GFileMonitor` for instant updates
- Lightweight — minimal CPU usage
- Smart guard against redundant opacity changes
- Auto-detected by Dual Panel for consistent display

---

## 🖥️ Featured: Terminal Tools

Run scripts straight from the Nautilus context menu and drop into a terminal in any folder.

- **Run in terminal** — right-click a script (`.sh`, `.py`, `.pl`, `.rb`, `.php`, `.lua`) → opens the default terminal emulator and runs it
- **Run with sudo** — same script, executed as root: the `sudo` password prompt shows up right in the terminal
- **Open Terminal Here** — available in the folder context menu *and* in the folder background menu (right-click on empty space)
- The terminal opens **in the selected folder** and **clean** — no leftover commands on the screen
- Uses the desktop's default terminal emulator (`xdg-terminal-exec`, GNOME's default terminal setting, or a known emulator), each one driven the way it expects (`--working-directory`, `--`, `-e`, …)
- **Open Synced Terminal Here** — the terminal follows the window it was opened from: navigate in Nautilus and the shell inside it `cd`s to the active folder. The `cd` is written by the shell itself, so it works with any terminal emulator — no emulator-specific API is used
- **Run in Synced Terminal** — "Run in Terminal" and "Run with sudo" reuse that synced terminal when it is reachable, so the script runs in the same session; otherwise they behave exactly as before
- **Supported shells** — bash, zsh and fish report their prompt and get live following; any other shell opens a normal terminal, with no following
- **Honest limitation** — following relies on private Nautilus internals, so a Nautilus upgrade can disable it. The extension degrades to a normal terminal instead of breaking
- Ships translations for **French 🇫🇷 · English 🇬🇧 · German 🇩🇪 · Spanish 🇪🇸 · Portuguese (BR) 🇧🇷**

```bash
./install.sh --only terminal-tools
```

---

## ⚙️ Managing extensions with the native GTK4 app

The legacy Nautilus context-menu Extensions Manager has been retired.
**RedClaw Launcher** now provides independent installation, update,
enable/disable and removal per file manager, with a safety check before
changing user files. Older Nautilus installations can be imported explicitly;
shared helpers and preferences are preserved. The retired legacy manager can
be detached from the Nautilus menu with a reversible backup.

See [universal architecture](docs/universal/architecture.md) for limitations
and migration details.

---

## 🛠️ Hidden gems

- **`nautilus-cut-dim`** — visually dims items cut with `Ctrl+X` so you don't forget what's in the clipboard
- **`nautilus-duration-column`** — adds a sortable Duration column (HH:MM:SS) for audio/video files via `ffprobe`
- **`nautilus-folder-color-revival`** — revive the classic folder colorizer; imports Dolphin (KDE) folder colors automatically; includes a layered icon editor (images, text and emblems, reordered by drag & drop, plus icon auto-detect); works on modern Nautilus 46+
- **`nautilus-edit-gedit`** — open text files with any installed editor via an alphabetical "Edit With" submenu (filtered by extension to avoid clutter)
- **`nautilus-progress-mirror`** — a small window appears over Nautilus during long copies/moves, mirroring the native progress (bar, details, cancel button); short operations stay silent and the native progress circle is left untouched

---

## 🧬 Contextrion ports

Ideas ported from [Contextrion](https://github.com/zonaro/Contextrion) (Windows Explorer tools) to Nautilus:

- **`paste-into-file.py`** — right-click folder background → **Paste Into File**: saves clipboard text (`.txt`), image (`.png`/`.jpg`) or copied files (`.zip`, structure preserved) with a preview dialog and `Clipboard_YYYYMMDD_HHMMSS` default name.
- **`file-tools.py`** — **File Tools** (root context menu): friendly URL rename, copy path, enum bulk rename (`file (#).ext`), clean empty folders & `YYYY/MM/DD` timestamp folder (folders only — also from the folder background menu), symlinks (destination folder + name prompt), copy as Base64 Data URL (files only), copy `.txt`/image content (text/image files only).
- **`image-tools.py`** — **Image Tools** submenu (Pillow, always saves a new copy): grayscale, invert, center crop, circle crop, resize, vertical/horizontal combine, text/image watermark (50% alpha, centered), optimize for web, colorize (target color + strength, preserving luminance and alpha — port of `IconColorizer`). Also hosts **Annotate**, a full-screen single-image editor (rectangle / ellipse / arrow / text, color picker, stroke width, opacity, undo-redo via Ctrl+Z / Ctrl+Y or the header buttons, zoom buttons + Ctrl+wheel + fit / actual size, save in place or as new file). Includes a nested **Convert Image** submenu (to PNG / JPEG (q92) / WebP / multi-size ICO (favicon) + square 256×256 PNG).
- **`dev-tools-minify.py`** — **Minify** on `.js`/`.css` (regex-based, stdlib only), side-by-side `name.min.ext` with savings report. Skips already-minified files.
- Copy Content (`file-tools.py`) also combines selected images straight to the clipboard.

> The Image Tools → **Convert Image** submenu is a port of `IconImportService`. DLL icon extraction was intentionally **not** ported (Windows-only).

## ⌨️ Keyboard shortcuts

When the corresponding extension is installed, these shortcuts are available globally from Nautilus:

| Shortcut | Action | Extension |
|---|---|---|
| **F3** | Open Dual Panel | `nautilus-dual-panel` |
| **F4** | Toggle Preview Panel | `nautilus-preview-panel` |
| **F7** | Open Archive Browser on selection | `nautilus-archive-browser` |
| **F8** | Open Search Content in the current directory | `nautilus-search-content` |
| **F9** | Open Column Browser | `nautilus-column-browser` |

---

## 🐛 Reporting issues

Issues and PRs welcome on [GitHub](https://github.com/ToFpon/Nautilus-Extensions/issues).

Tested on **Zorin OS 18** (Ubuntu 24.04 Noble base, GNOME 46, X11 session). Should work on any GNOME 46+ desktop.

---

## 📜 License

All extensions are distributed under the **GNU General Public License v3.0** (GPL-3.0).

See [LICENSE](LICENSE) or [https://www.gnu.org/licenses/](https://www.gnu.org/licenses/).

---

## 👤 Author

**Tof** ([@ToFpon](https://github.com/ToFpon)) — sysadmin with ~40 years of IT experience.

> 💝 *In memory of Lola — some scripts in this collection bear her name in tribute to a dear sysadmin friend.*

> A big thank to ([@Ponce-De-Leon](https://forum.zorin.com/u/Ponce-De-Leon)) for testing
---

<p align="center">
  <sub>Made with ❤️ on Zorin OS · X11 forever · No telemetry, no spyware, no nonsense</sub>
</p>
