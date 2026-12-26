#!/usr/bin/env bash
# Assemble/verify portable SHA-256 entries for the exact public release filenames.
set -euo pipefail
if [ "$#" -ne 2 ] || ! [[ "$2" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
  echo 'Usage: release-checksums.sh RELEASE_DIRECTORY TAG' >&2
  exit 2
fi
cd -- "$1"
TAG="$2"
TARBALL="batman-${TAG}.tar.gz"
DEB="batman-${TAG}.deb"
MANIFEST="checksums-${TAG}.sha256"
for asset in "$TARBALL" "$DEB"; do
  if [ ! -f "$asset" ] || [ ! -s "$asset" ] || [ -L "$asset" ]; then
    echo "Missing/invalid release artifact: $asset" >&2
    exit 1
  fi
done
sha256sum -- "$TARBALL" "$DEB" > "$MANIFEST"
sha256sum -c -- "$MANIFEST"
