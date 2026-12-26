#!/usr/bin/env bash
# Build the Debian artifact without privilege or host installation.
set -euo pipefail
if [ "$#" -ne 2 ] || ! [[ "$2" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
    echo 'Usage: build-deb.sh OUTPUT_DIRECTORY TAG' >&2
    exit 2
fi
OUT=$1
TAG=$2
if [ "$TAG" = dev ]; then
    VER=0.0.0-dev
else
    VER=$(printf '%s\n' "$TAG" | sed -E 's/^[^0-9]*//')
    if [ -z "$VER" ]; then
        echo "Release tag must contain a Debian-compatible version: $TAG" >&2
        exit 2
    fi
fi
dpkg --validate-version "$VER"
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
STAGE=$(mktemp -d)
trap 'rm -rf -- "$STAGE"' EXIT
BUILD="$STAGE/package"
mkdir -p -- "$BUILD/DEBIAN" "$OUT"
# /usr/local belongs to the machine administrator. Never overwrite or migrate
# a manually installed copy; a packaged command belongs in /usr/bin.
install -D -m 0755 -- "$ROOT/batman" "$BUILD/usr/bin/batman"
cat > "$BUILD/DEBIAN/control" <<EOF
Package: batman
Version: $VER
Section: utils
Priority: optional
Architecture: all
Depends: bash
Maintainer: ziuus <>
Description: Simple battery manager CLI
 A tiny CLI to toggle conservation mode and show battery status.
EOF
# Rootless runner ownership is not appropriate for a system executable.
dpkg-deb --root-owner-group --build "$BUILD" "$OUT/batman-${TAG}.deb"
