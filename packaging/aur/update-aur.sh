#!/usr/bin/env bash
# Render packaging/aur/f2pe-options-bin/{PKGBUILD,.SRCINFO} for a release.
#
# Usage: packaging/aur/update-aur.sh <github-owner/repo> [version] [tarball-or-sha256]
#
# version defaults to f2pe.__version__; tarball-or-sha256 defaults to the
# local dist-standalone asset and its sha256 (the release workflow passes the
# freshly built tarball). Pass a literal sha256 as the third argument when the
# asset is not available locally.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
REPO="${1:?usage: update-aur.sh <github-owner/repo> [version] [tarball-or-sha256]}"
VERSION="${2:-$(sed -n "s/^__version__ = '\(.*\)'$/\1/p" "$ROOT/f2pe/__init__.py")}"
SRC="${3:-$ROOT/dist-standalone/f2pe-options-${VERSION}-linux-x86_64.tar.gz}"

if [ -z "$VERSION" ]; then
    echo "could not determine version" >&2
    exit 1
fi

if [ -f "$SRC" ]; then
    SHA="$(sha256sum "$SRC" | cut -d' ' -f1)"
elif [[ "$SRC" =~ ^[0-9a-fA-F]{64}$ ]]; then
    SHA="${SRC,,}"
else
    echo "asset not found: $SRC" >&2
    echo "build it with packaging/build_in_docker.sh --all first, or pass a sha256" >&2
    exit 1
fi

OUT="$ROOT/packaging/aur/f2pe-options-bin"
mkdir -p "$OUT"

render() {
    sed -e "s|@PKGVER@|$VERSION|g" \
        -e "s|@GITHUB_REPO@|$REPO|g" \
        -e "s|@SHA256@|$SHA|g" "$1"
}

render "$ROOT/packaging/aur/PKGBUILD.in" > "$OUT/PKGBUILD"
render "$ROOT/packaging/aur/.SRCINFO.in" > "$OUT/.SRCINFO"

echo ">> wrote $OUT/PKGBUILD and $OUT/.SRCINFO (version $VERSION, repo $REPO)"
echo ">> sha256 $SHA"
