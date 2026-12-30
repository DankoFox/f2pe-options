#!/usr/bin/env bash
# Build an AppImage from the assembled standalone stage directory.
# Usage: packaging/build_appimage.sh <stage-dir> <output.AppImage>
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STAGE="${1:?usage: build_appimage.sh <stage-dir> <output.AppImage>}"
OUTPUT="${2:?usage: build_appimage.sh <stage-dir> <output.AppImage>}"
STAGE="$(cd "$STAGE" && pwd)"

CACHE="${APPIMAGE_TOOL_CACHE:-$ROOT/build-standalone/tools}"
TOOL="$CACHE/appimagetool-x86_64.AppImage"
if [ ! -x "$TOOL" ]; then
    echo ">> downloading appimagetool"
    mkdir -p "$CACHE"
    curl -fsSL --retry 3 -o "$TOOL" \
        "https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-x86_64.AppImage"
    chmod +x "$TOOL"
fi

APPDIR="$ROOT/build-standalone/AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/lib"
cp -a "$STAGE/lib/f2pe-gui" "$APPDIR/usr/lib/f2pe-gui"
install -m755 "$STAGE/bin/f2pe" "$APPDIR/usr/bin/f2pe"
ln -s ../lib/f2pe-gui/f2pe-gui "$APPDIR/usr/bin/f2pe-gui"
cp -a "$STAGE/share" "$APPDIR/usr/share"

ICON="$STAGE/share/icons/hicolor/512x512/apps/f2pe-options.png"
cp "$ICON" "$APPDIR/f2pe-options.png"
cp "$ICON" "$APPDIR/.DirIcon"
cp "$STAGE/share/applications/f2pe-gui.desktop" "$APPDIR/f2pe-gui.desktop"

cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/f2pe-gui/f2pe-gui" "$@"
EOF
chmod +x "$APPDIR/AppRun"

mkdir -p "$(dirname "$OUTPUT")"
echo ">> building AppImage $OUTPUT"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream "$APPDIR" "$OUTPUT"
chmod +x "$OUTPUT"
echo ">> wrote $OUTPUT"
