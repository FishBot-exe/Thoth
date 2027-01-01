#!/usr/bin/env bash
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${THOTH_INSTALL_DIR:-$HOME/.local/share/thoth-workbench}"
BIN_DIR="${HOME}/.local/bin"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$PREFIX" "$BIN_DIR" "$APPS_DIR"
EXISTING=0
if [ -d "$PREFIX/thoth" ]; then
  EXISTING=1
  echo "Existing Thoth Workbench installation found at: $PREFIX"
  read -r -p "Upgrade/reinstall program files in place? Your vault, config, models, tools and data are preserved. [Y/n] " ANSWER || ANSWER=""
  case "$ANSWER" in n|N|no|NO) echo "Cancelled."; exit 1 ;; esac
fi
cp -a "$SRC/." "$PREFIX/"
rm -f "$PREFIX/install.sh"

if [ "$EXISTING" = "1" ]; then
  read -r -p "Back up existing vault profiles (if configured)? [Y/n] " BACKUP_ANSWER || BACKUP_ANSWER=""
  case "$BACKUP_ANSWER" in n|N|no|NO) ;; *)
    "$PREFIX/runtime/python/bin/python3" "$PREFIX/thoth/cli.py" profiles backup || true
    ;;
  esac
  read -r -p "Update bundled starter profiles to this version? Custom profiles are untouched and a backup is created first. [y/N] " UPDATE_ANSWER || UPDATE_ANSWER=""
  case "$UPDATE_ANSWER" in y|Y|yes|YES)
    "$PREFIX/runtime/python/bin/python3" "$PREFIX/thoth/cli.py" profiles sync --update-defaults || true
    ;;
  esac
fi
cat > "$BIN_DIR/thoth-workbench" <<EOF
#!/usr/bin/env sh
exec "$PREFIX/bin/thoth" "\$@"
EOF
chmod +x "$BIN_DIR/thoth-workbench"

cat > "$APPS_DIR/thoth-workbench.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Thoth Workbench
Comment=Offline local AI writing and research workstation
Exec="$PREFIX/bin/thoth" run
Icon=$PREFIX/thoth/web/icon.svg
Terminal=true
Categories=Office;Utility;
EOF
chmod +x "$APPS_DIR/thoth-workbench.desktop"

cat > "$APPS_DIR/thoth-workbench-setup.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Thoth Workbench Setup
Comment=Configure vault, models, and optional PDF/voice tools
Exec="$PREFIX/bin/setup.sh"
Icon=$PREFIX/thoth/web/icon.svg
Terminal=true
Categories=Office;Utility;
EOF
chmod +x "$APPS_DIR/thoth-workbench-setup.desktop"

echo "Installed Thoth Workbench to: $PREFIX"
echo "Command: $BIN_DIR/thoth-workbench"
echo "Setup:   $PREFIX/bin/setup.sh"
echo "Application menu entries added under 'Thoth Workbench' / 'Thoth Workbench Setup'."
