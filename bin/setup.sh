#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OS="$(uname -s)"
MACHINE="$(uname -m)"
if [ "$OS" = "Darwin" ]; then DATA_DIR="$HOME/Library/Application Support/Thoth"; else DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/thoth"; fi
RUNTIME_DIR="$DATA_DIR/runtime"
RUNTIME_PY="$RUNTIME_DIR/python/bin/python3"
BUNDLED_PY="$ROOT/runtime/python/bin/python3"
PY=""
if [ -x "$BUNDLED_PY" ] && "$BUNDLED_PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)' 2>/dev/null; then
  PY="$BUNDLED_PY"
elif [ -x "$RUNTIME_PY" ] && "$RUNTIME_PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)' 2>/dev/null; then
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
  TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
  curl -fsSL -H 'User-Agent: ThothWorkbench' "$API" -o "$TMP/release.json"
  ASSET="$(awk -v pat="$PAT" '
    /^[[:space:]]*\{[[:space:]]*$/ { digest="" }
    /"digest":[[:space:]]*"sha256:/ {
      line=$0; sub(/.*"sha256:/, "", line); sub(/".*/, "", line); digest=line
    }
    /"browser_download_url":[[:space:]]*"/ {
      if (index($0, pat) > 0) {
        line=$0
        sub(/.*"browser_download_url":[[:space:]]*"/, "", line)
        sub(/".*/, "", line)
        if (digest != "") { print digest "\t" line; exit }
      }
    }
  ' "$TMP/release.json")"
  DIGEST="${ASSET%%$'\t'*}"
  URL="${ASSET#*$'\t'}"
  if [ -z "$URL" ] || [ -z "$DIGEST" ]; then
    echo "Could not find a checksum-protected portable Python release asset ($PAT). Install Python 3.11+ manually and re-run." >&2
    exit 1
  fi
  echo "Downloading $URL"
  curl -fL --retry 3 -o "$TMP/python.tar.gz" "$URL"
  if command -v sha256sum >/dev/null 2>&1; then
    ACTUAL="$(sha256sum "$TMP/python.tar.gz" | awk '{print $1}')"
  elif command -v shasum >/dev/null 2>&1; then
    ACTUAL="$(shasum -a 256 "$TMP/python.tar.gz" | awk '{print $1}')"
  elif command -v openssl >/dev/null 2>&1; then
    ACTUAL="$(openssl dgst -sha256 "$TMP/python.tar.gz" | awk '{print $NF}')"
  else
    echo "A SHA-256 tool (sha256sum, shasum, or openssl) is required to verify the Python download." >&2
    exit 1
  fi
  if [ "$(printf '%s' "$ACTUAL" | tr 'A-F' 'a-f')" != "$(printf '%s' "$DIGEST" | tr 'A-F' 'a-f')" ]; then
    echo "Portable Python checksum mismatch for $PAT" >&2
    exit 1
  fi
  mkdir -p "$RUNTIME_DIR"
  tar -xzf "$TMP/python.tar.gz" -C "$RUNTIME_DIR"
  if [ ! -x "$RUNTIME_PY" ]; then echo "Portable Python unpack failed; expected $RUNTIME_PY" >&2; exit 1; fi
  PY="$RUNTIME_PY"
fi
exec "$PY" "$ROOT/thoth/cli.py" setup "$@"
