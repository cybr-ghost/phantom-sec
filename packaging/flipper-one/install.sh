#!/bin/sh
set -eu

ARCH="$(uname -m)"
case "$ARCH" in
  aarch64|arm64) ;;
  *)
    printf 'Phantom Sec Flipper One build requires 64-bit ARM (aarch64). Detected: %s\n' "$ARCH" >&2
    exit 1
    ;;
esac

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SOURCE="$SCRIPT_DIR/phantom-sec"
DEST_DIR="${HOME}/.local/bin"
DEST="$DEST_DIR/phantom-sec"

if [ ! -f "$SOURCE" ]; then
  printf 'Could not find the bundled phantom-sec executable next to install.sh.\n' >&2
  exit 1
fi

mkdir -p "$DEST_DIR"
install -m 755 "$SOURCE" "$DEST"

printf 'Installed Phantom Sec to: %s\n' "$DEST"
case ":$PATH:" in
  *":$DEST_DIR:"*) printf 'Start it with: phantom-sec\n' ;;
  *) printf 'Start it with: %s\n' "$DEST"
     printf 'Add ~/.local/bin to PATH if you want to use the short command.\n' ;;
esac
