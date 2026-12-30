#!/usr/bin/env bash
# Build a Debian/Ubuntu .deb from the assembled standalone stage directory.
# Needs dpkg-deb (present on Debian/Ubuntu; use packaging/build_in_docker.sh).
# Usage: packaging/build_deb.sh <stage-dir> <out-dir> <version>
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STAGE="${1:?usage: build_deb.sh <stage-dir> <out-dir> <version>}"
OUT="${2:?usage: build_deb.sh <stage-dir> <out-dir> <version>}"
VERSION="${3:?usage: build_deb.sh <stage-dir> <out-dir> <version>}"
STAGE="$(cd "$STAGE" && pwd)"

if ! command -v dpkg-deb >/dev/null 2>&1; then
    echo "dpkg-deb not found; run this via packaging/build_in_docker.sh" >&2
    exit 1
fi

PKG="$ROOT/build-standalone/deb-root"
rm -rf "$PKG"
mkdir -p "$PKG/DEBIAN" \
    "$PKG/usr/bin" \
    "$PKG/usr/lib/f2pe-options" \
    "$PKG/usr/lib/udev/rules.d" \
    "$PKG/usr/share/applications" \
    "$PKG/usr/share/icons/hicolor/512x512/apps" \
    "$PKG/usr/share/icons/hicolor/256x256/apps" \
    "$PKG/usr/share/icons/hicolor/scalable/apps" \
    "$PKG/usr/share/doc/f2pe-options"

install -m755 "$STAGE/bin/f2pe" "$PKG/usr/lib/f2pe-options/f2pe"
cp -a "$STAGE/lib/f2pe-gui" "$PKG/usr/lib/f2pe-options/f2pe-gui"
ln -s ../lib/f2pe-options/f2pe "$PKG/usr/bin/f2pe"
ln -s ../lib/f2pe-options/f2pe-gui/f2pe-gui "$PKG/usr/bin/f2pe-gui"

install -m644 "$STAGE/share/udev/99-f2pe.rules" "$PKG/usr/lib/udev/rules.d/99-f2pe.rules"
install -m644 "$STAGE/share/applications/f2pe-gui.desktop" \
    "$PKG/usr/share/applications/f2pe-gui.desktop"
install -m644 "$STAGE/share/icons/hicolor/512x512/apps/f2pe-options.png" \
    "$PKG/usr/share/icons/hicolor/512x512/apps/f2pe-options.png"
install -m644 "$STAGE/share/icons/hicolor/256x256/apps/f2pe-options.png" \
    "$PKG/usr/share/icons/hicolor/256x256/apps/f2pe-options.png"
install -m644 "$STAGE/share/icons/hicolor/scalable/apps/f2pe-options.svg" \
    "$PKG/usr/share/icons/hicolor/scalable/apps/f2pe-options.svg"
install -m644 "$ROOT/README.md" "$PKG/usr/share/doc/f2pe-options/README.md"

SIZE="$(du -sk "$PKG" | cut -f1)"
cat > "$PKG/DEBIAN/control" <<EOF
Package: f2pe-options
Version: $VERSION
Section: utils
Priority: optional
Architecture: amd64
Maintainer: DankoFox <timzek7@gmail.com>
Installed-Size: $SIZE
Depends: libc6, libgcc-s1, libstdc++6, libgl1, libegl1, libx11-6, libxkbcommon0, libxkbcommon-x11-0, libxcb1, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-randr0, libxcb-render-util0, libxcb-shape0, libxcb-xinerama0, libxcb-xkb1, libdbus-1-3, libfontconfig1, libfreetype6
Description: Native Linux config, lighting and firmware tool for the Gamo2 FAUCETWO Portable controller
 Standalone (Python-free) build of f2pe-options: CLI (f2pe) and Qt6 GUI
 (f2pe-gui) talking directly to the controller's vendor HID channel over
 hidraw. Includes the 99-f2pe.rules udev rule for non-root access.
EOF

cat > "$PKG/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = configure ] && [ -x /usr/bin/udevadm ]; then
    udevadm control --reload >/dev/null 2>&1 || true
    udevadm trigger --subsystem-match=hidraw >/dev/null 2>&1 || true
fi
exit 0
EOF
cat > "$PKG/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = remove ] && [ -x /usr/bin/udevadm ]; then
    udevadm control --reload >/dev/null 2>&1 || true
fi
exit 0
EOF
chmod 755 "$PKG/DEBIAN/postinst" "$PKG/DEBIAN/postrm"

mkdir -p "$OUT"
DEB="$OUT/f2pe-options_${VERSION}_amd64.deb"
rm -f "$DEB"
dpkg-deb --root-owner-group --build "$PKG" "$DEB"
echo ">> wrote $DEB"
