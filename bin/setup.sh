#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OS="$(uname -s)"
MACHINE="$(uname -m)"
if [ "$OS" = "Darwin" ]; then DATA_DIR="$HOME/Library/Application Support/Thoth"; else DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/thoth"; fi
RUNTIME_DIR="$DATA_DIR/runtime"
RUNTIME_PY="$RUNTIME_DIR/python/bin/python3"
PY=""
if [ -x "$RUNTIME_PY" ] && "$RUNTIME_PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)' 2>/dev/null; then
  PY="$RUNTIME_PY"
elif command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)' 2>/dev/null; then
  PY="$(command -v python3)"
else
  echo "Python 3.11+ not found; bootstrapping portable Python into $RUNTIME_DIR ..."
  command -v curl >/dev/null 2>&1 || { echo "curl is required to download Python. Install curl or Python 3.11+ first." >&2; exit 1; }
  command -v tar >/dev/null 2>&1 || { echo "tar is required to unpack Python." >&2; exit 1; }
  if [ "$OS" = "Darwin" ]; then
    if [ "$MACHINE" = "arm64" ]; then PAT="aarch64-apple-darwin-install_only.tar.gz"; else PAT="x86_64-apple-darwin-install_only.tar.gz"; fi
  else
    if [ "$MACHINE" = "aarch64" ] || [ "$MACHINE" = "arm64" ]; then PAT="aarch64-unknown-linux-gnu-install_only.tar.gz"; else PAT="x86_64-unknown-linux-gnu-install_only.tar.gz"; fi
  fi
  API="https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest"
  URL="$(curl -fsSL -H 'User-Agent: ThothWorkbench' "$API" | grep -o '"browser_download_url"[[:space:]]*:[[:space:]]*"[^"]*"' | cut -d'"' -f4 | grep -E "$PAT" | grep -v sha256 | head -1 || true)"
  if [ -z "$URL" ]; then echo "Could not find a portable Python release asset ($PAT). Install Python 3.11+ manually and re-run." >&2; exit 1; fi
  TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
  echo "Downloading $URL"
  curl -fL --retry 3 -o "$TMP/python.tar.gz" "$URL"
  mkdir -p "$RUNTIME_DIR"
  tar -xzf "$TMP/python.tar.gz" -C "$RUNTIME_DIR"
  if [ ! -x "$RUNTIME_PY" ]; then echo "Portable Python unpack failed; expected $RUNTIME_PY" >&2; exit 1; fi
  PY="$RUNTIME_PY"
fi
exec "$PY" "$ROOT/thoth/cli.py" setup "$@"
