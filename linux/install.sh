#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PATH="$PATH:$HOME/.local/bin"
/usr/bin/python3 -c 'import sys, PyQt6.QtWidgets, PyQt6.QtNetwork; assert sys.version_info >= (3, 11)' ||
    { echo "Install python3-pyqt6 and Python 3.11 or later first." >&2; exit 1; }
codex=$(command -v codex) || { echo "Install Codex CLI first." >&2; exit 1; }
data=${XDG_DATA_HOME:-$HOME/.local/share}
config=${XDG_CONFIG_HOME:-$HOME/.config}
app="$HOME/.local/lib/codex-switcher"
first_install=true
if [ -e "$app/app.py" ]; then first_install=false; fi
mkdir -p "$app" "$data/applications" "$config/autostart" "$HOME/.local/bin"
install -m 644 app.py core.py preferences.py settings_ui.py switcher.svg "$app/"
launcher="$HOME/.local/bin/codex-switcher"
cat > "$launcher" <<EOF
#!/bin/sh
export PATH="$(dirname "$codex"):\$PATH"
exec /usr/bin/python3 "$app/app.py" "\$@"
EOF
chmod 755 "$launcher"
desktop="$data/applications/codex-switcher.desktop"
cat > "$desktop" <<EOF
[Desktop Entry]
Name=Codex Account Switcher
Type=Application
Exec="$launcher"
Icon=$app/switcher.svg
Categories=Development;
Terminal=false
EOF
if "$first_install"; then
sed '/^Exec=/s/$/ --tray/' "$desktop" > "$config/autostart/codex-switcher.desktop"
fi
echo "Installed. Open Codex Account Switcher from the application menu."
