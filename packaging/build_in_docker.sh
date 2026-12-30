#!/usr/bin/env bash
# Build portable Linux x86_64 release artifacts inside an Ubuntu 22.04
# container (glibc 2.35 baseline). Requires Docker.
#
# Usage: packaging/build_in_docker.sh [--appimage] [--deb] [--all]
# Outputs: dist-standalone/ (tar.gz, optionally AppImage and .deb)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${BUILD_IMAGE:-f2pe-builder:ubuntu22.04}"

echo ">> building builder image $IMAGE"
docker build -q -t "$IMAGE" -f "$ROOT/packaging/Dockerfile.ubuntu22.04" "$ROOT/packaging" >/dev/null

exec docker run --rm \
    --user "$(id -u):$(id -g)" \
    -e HOME=/tmp \
    -e PYTHONDONTWRITEBYTECODE=1 \
    -v "$ROOT":/src \
    -w /src \
    "$IMAGE" \
    ./packaging/build_standalone.sh "$@"
