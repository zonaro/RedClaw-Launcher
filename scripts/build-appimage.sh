#!/usr/bin/env bash
# Build RedClaw's native Rust/GTK4/libadwaita manager as a Linux AppImage.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="${APP_VERSION:-$(TZ=America/Sao_Paulo date +'%y.%j.%H%M')}"
[[ "$VERSION" =~ ^[0-9]{2}\.[0-9]{3}\.[0-9]{4}$ ]] || { echo "Invalid YY.DDD.HHMM version" >&2; exit 2; }
command -v cargo >/dev/null || { echo "Rust Cargo missing" >&2; exit 1; }
command -v curl >/dev/null || { echo "curl missing" >&2; exit 1; }
cargo test --manifest-path "$ROOT/manager/Cargo.toml"
cargo build --release --manifest-path "$ROOT/manager/Cargo.toml"
BIN="$ROOT/manager/target/release/redclaw_file_tools"
[[ -x "$BIN" ]] || { echo "Rust binary missing" >&2; exit 1; }
APPDIR="$ROOT/build/AppDir"
OUTDIR="$ROOT/dist"
rm -rf -- "$APPDIR"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/redclaw-file-tools/backend" \
  "$APPDIR/usr/share/redclaw-file-tools/payload" \
  "$APPDIR/usr/share/redclaw-file-tools/integrations/scrcpy-installer" "$OUTDIR"
install -m 0755 "$BIN" "$APPDIR/usr/bin/redclaw_file_tools"

# Preserve the Python payload and existing installation backend verbatim.
cp "$ROOT/integrations/scrcpy-installer/install.sh" "$APPDIR/usr/share/redclaw-file-tools/integrations/scrcpy-installer/install.sh"
for file in "$ROOT"/backend/*.py "$ROOT"/backend/*.json; do
  cp "$file" "$APPDIR/usr/share/redclaw-file-tools/backend/"
done
find "$ROOT" -maxdepth 1 -type f -name '*.py' -exec cp -t "$APPDIR/usr/share/redclaw-file-tools/payload/" {} +
for folder in media_core assets; do
  cp -a "$ROOT/$folder" "$APPDIR/usr/share/redclaw-file-tools/payload/"
done
for file in color_database.json comic-reader comic-reader.desktop nautilus-follow-run nautilus-follow-run.desktop; do
  if [[ -f "$ROOT/$file" ]]; then cp "$ROOT/$file" "$APPDIR/usr/share/redclaw-file-tools/payload/"; fi
done
cp "$ROOT/scripts/redclaw-file-tools.desktop" "$APPDIR/redclaw-file-tools.desktop"
cp "$ROOT/assets/redclaw-file-tools.svg" "$APPDIR/redclaw-file-tools.svg"
command -v rsvg-convert >/dev/null || { echo "rsvg-convert missing" >&2; exit 1; }
rsvg-convert -w 256 -h 256 "$ROOT/assets/redclaw-file-tools.svg" -o "$APPDIR/redclaw-file-tools.png"
ln -s redclaw-file-tools.png "$APPDIR/.DirIcon"
cp "$ROOT/scripts/AppRun" "$APPDIR/AppRun"
chmod +x "$APPDIR/AppRun"

TOOLS="$ROOT/build/appimage-tools"
mkdir -p "$TOOLS"
fetch_tool() {
  local path="$1" url="$2"
  if [[ ! -f "$path" ]]; then curl --fail --location --retry 3 "$url" -o "$path"; fi
  chmod +x "$path"
}
fetch_tool "$TOOLS/linuxdeploy" \
  "https://github.com/linuxdeploy/linuxdeploy/releases/download/continuous/linuxdeploy-x86_64.AppImage"
fetch_tool "$TOOLS/appimagetool" \
  "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"

APPIMAGE_EXTRACT_AND_RUN=1 "$TOOLS/linuxdeploy" --appdir "$APPDIR" \
  --executable "$APPDIR/usr/bin/redclaw_file_tools" \
  --desktop-file "$ROOT/scripts/redclaw-file-tools.desktop" \
  --icon-file "$ROOT/assets/redclaw-file-tools.svg"
bash "$ROOT/scripts/strip_host_graphics_libs.sh" "$APPDIR"
rm -f "$APPDIR/.DirIcon"
ln -s redclaw-file-tools.png "$APPDIR/.DirIcon"
cp "$ROOT/scripts/AppRun" "$APPDIR/AppRun"
chmod +x "$APPDIR/AppRun"

OUTPUT="$OUTDIR/RedClaw_File_Tools-${VERSION}-x86_64.AppImage"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 VERSION="$VERSION" "$TOOLS/appimagetool" "$APPDIR" "$OUTPUT"
chmod +x "$OUTPUT"
(cd "$OUTDIR" && sha256sum "$(basename "$OUTPUT")" > "$(basename "$OUTPUT").sha256")
echo "AppImage created: $OUTPUT"
