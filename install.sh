#!/usr/bin/env bash
# install.sh - simple, idempotent installer for batman
# Usage: ./install.sh [--prefix PATH] [--no-sudo]

set -euo pipefail

PREFIX="/usr/local"
NO_SUDO=0

usage() {
  cat <<EOF
Usage: $0 [--prefix PATH] [--no-sudo]

  --prefix PATH   Install into PATH (defaults to /usr/local)
  --no-sudo       Do not use sudo; useful for installing into a user prefix
  -h, --help      Show this help
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --prefix)
      if [ "$#" -lt 2 ] || [ -z "$2" ] || [[ "$2" == --* ]]; then
        echo "Error: --prefix requires a path." >&2; usage; exit 2
      fi
      PREFIX="$2"; shift 2;;
    --prefix=*)
      PREFIX="${1#--prefix=}"
      if [ -z "$PREFIX" ]; then
        echo "Error: --prefix requires a path." >&2; usage; exit 2
      fi
      shift 1;;
    --no-sudo)
      NO_SUDO=1; shift 1;;
    -h|--help)
      usage; exit 0;;
    *)
      echo "Unknown argument: $1" >&2; usage; exit 2;;
  esac
done

# Use the directory containing this script, not the caller's working directory.
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
SRC_BIN="$SCRIPT_DIR/batman"
if [ ! -f "$SRC_BIN" ]; then
  echo "Error: batman executable not found next to install.sh." >&2
  exit 1
fi

BIN_DIR="$PREFIX/bin"
TARGET="$BIN_DIR/batman"

# Skip sudo for root or a user who explicitly chose --no-sudo.
# All privileged writes, including directory creation, use the same mode.
privileged() {
  if [ "$NO_SUDO" -eq 1 ] || [ "$(id -u)" -eq 0 ]; then
    "$@"
  else
    if ! command -v sudo >/dev/null 2>&1; then
      echo 'Error: sudo is unavailable. Use --no-sudo --prefix="$HOME/.local" for a user install.' >&2
      return 1
    fi
    sudo "$@"
  fi
}

# If target exists and is identical + executable, skip.
if [ -f "$TARGET" ] && [ -x "$TARGET" ] && cmp -s "$SRC_BIN" "$TARGET"; then
  echo "batman already installed at $TARGET and is identical. Nothing to do."
  exit 0
fi

privileged mkdir -p -- "$BIN_DIR"

if [ -f "$TARGET" ] && ! cmp -s "$SRC_BIN" "$TARGET"; then
  BACKUP="$TARGET.$(date +%Y%m%d%H%M%S).bak"
  echo "Backing up existing $TARGET to $BACKUP"
  privileged mv -- "$TARGET" "$BACKUP"
fi

privileged install -m 0755 -- "$SRC_BIN" "$TARGET"

echo "Installed batman -> $TARGET"
echo "Run: batman help"
