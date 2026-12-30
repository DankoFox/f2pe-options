#!/usr/bin/env bash
# Build standalone, Python-free f2pe binaries for Linux x86_64.
#
# Outputs (under dist-standalone/ by default):
#   f2pe-options-<ver>-linux-x86_64.tar.gz  portable prefix (bin/f2pe, lib/f2pe-gui, ...)
#   f2pe-options-<ver>-x86_64.AppImage      single-file GUI (with --appimage/--all)
#   f2pe-options_<ver>_amd64.deb            Debian/Ubuntu package (with --deb/--all)
#
# Requires a Python >= 3.10 with venv + pip. For a portable glibc 2.35 build use
# packaging/build_in_docker.sh (Ubuntu 22.04 container), which is what the
# release workflow does.
#
# Usage: packaging/build_standalone.sh [--appimage] [--deb] [--all]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${OUT:-$ROOT/dist-standalone}"
WORK="${WORK:-$ROOT/build-standalone}"
PYTHON="${PYTHON:-python3}"
BUILD_APPIMAGE=0
BUILD_DEB=0

for arg in "$@"; do
    case "$arg" in
        --appimage) BUILD_APPIMAGE=1 ;;
        --deb) BUILD_DEB=1 ;;
        --all) BUILD_APPIMAGE=1; BUILD_DEB=1 ;;
        -h|--help)
            sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'
            exit 0 ;;
        *) echo "unknown argument: $arg" >&2; exit 2 ;;
    esac
done

VERSION="$(sed -n "s/^__version__ = '\(.*\)'$/\1/p" "$ROOT/f2pe/__init__.py")"
if [ -z "$VERSION" ]; then
    echo "could not read __version__ from f2pe/__init__.py" >&2
    exit 1
fi
echo ">> building f2pe-options $VERSION (standalone)"

mkdir -p "$OUT" "$WORK"
VENV="${BUILD_VENV:-$WORK/venv}"
if [ ! -x "$VENV/bin/python" ]; then
    echo ">> creating build venv in $VENV"
    "$PYTHON" -m venv "$VENV"
fi
PY="$VENV/bin/python"
echo ">> ensuring PyInstaller + PySide6 in build venv"
"$PY" -m pip install --quiet --disable-pip-version-check \
    pyinstaller "PySide6>=6.4"

echo ">> building CLI binary"
rm -rf "$WORK/pyi-cli" "$WORK/pyi-gui" "$WORK/build-cli" "$WORK/build-gui"
"$VENV/bin/pyinstaller" --noconfirm --clean --log-level WARN \
    --distpath "$WORK/pyi-cli" --workpath "$WORK/build-cli" \
    "$ROOT/packaging/f2pe-cli.spec"

echo ">> building GUI bundle"
"$VENV/bin/pyinstaller" --noconfirm --clean --log-level WARN \
    --distpath "$WORK/pyi-gui" --workpath "$WORK/build-gui" \
    "$ROOT/packaging/f2pe-gui.spec"

NAME="f2pe-options-${VERSION}-linux-x86_64"
STAGE="$OUT/$NAME"
echo ">> assembling $STAGE"
rm -rf "$STAGE" "$OUT/$NAME.tar.gz"
mkdir -p "$STAGE/bin" "$STAGE/lib" \
    "$STAGE/share/udev" "$STAGE/share/applications" \
    "$STAGE/share/icons/hicolor/512x512/apps" \
    "$STAGE/share/icons/hicolor/256x256/apps" \
    "$STAGE/share/icons/hicolor/scalable/apps"

install -m755 "$WORK/pyi-cli/f2pe" "$STAGE/bin/f2pe"
cp -a "$WORK/pyi-gui/f2pe-gui" "$STAGE/lib/f2pe-gui"
ln -s ../lib/f2pe-gui/f2pe-gui "$STAGE/bin/f2pe-gui"
install -m644 "$ROOT/udev/99-f2pe.rules" "$STAGE/share/udev/99-f2pe.rules"
install -m644 "$ROOT/packaging/f2pe-gui.desktop" "$STAGE/share/applications/f2pe-gui.desktop"
install -m644 "$ROOT/packaging/icons/f2pe-options.png" \
    "$STAGE/share/icons/hicolor/512x512/apps/f2pe-options.png"
install -m644 "$ROOT/packaging/icons/f2pe-options-256.png" \
    "$STAGE/share/icons/hicolor/256x256/apps/f2pe-options.png"
install -m644 "$ROOT/packaging/icons/f2pe-options.svg" \
    "$STAGE/share/icons/hicolor/scalable/apps/f2pe-options.svg"
install -m644 "$ROOT/README.md" "$STAGE/README.md"

tar -C "$OUT" -czf "$OUT/$NAME.tar.gz" "$NAME"
echo ">> wrote $OUT/$NAME.tar.gz"

if [ "$BUILD_APPIMAGE" = 1 ]; then
    "$ROOT/packaging/build_appimage.sh" "$STAGE" "$OUT/f2pe-options-${VERSION}-x86_64.AppImage"
fi
if [ "$BUILD_DEB" = 1 ]; then
    "$ROOT/packaging/build_deb.sh" "$STAGE" "$OUT" "$VERSION"
fi
