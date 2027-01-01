#!/usr/bin/env bash
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${THOTH_INSTALL_DIR:-$HOME/.local/share/thoth-workbench}"
BIN_DIR="${HOME}/.local/bin"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$PREFIX" "$BIN_DIR" "$APPS_DIR"
cp -a "$SRC/." "$PREFIX/"
rm -f "$PREFIX/install.sh"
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
