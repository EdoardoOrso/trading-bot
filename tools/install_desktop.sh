#!/bin/sh
# Aggiunge l'app desktop al menu delle applicazioni (solo per l'utente corrente).
# Uso, dalla cartella del progetto:   sh tools/install_desktop.sh
# Rimozione:                          rm ~/.local/share/applications/trading-bot.desktop
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PY="$ROOT/.venv/bin/python"
[ -x "$PY" ] || { echo "Non trovo $PY: crea prima il venv (python -m venv .venv)"; exit 1; }
"$PY" -c "import PySide6" 2>/dev/null || { echo "PySide6 manca: pip install -r requirements-gui.txt"; exit 1; }
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$DEST"
cat > "$DEST/trading-bot.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=trading-bot
Comment=Stato del bot dual momentum, paper simulato, backtest e dry-run IBKR
Exec="$PY" "$ROOT/run_gui.py"
Path=$ROOT
Icon=utilities-system-monitor
Terminal=false
Categories=Office;Finance;
StartupWMClass=trading-bot
DESKTOP
command -v desktop-file-validate >/dev/null && desktop-file-validate "$DEST/trading-bot.desktop" || true
command -v update-desktop-database >/dev/null && update-desktop-database "$DEST" 2>/dev/null || true
echo "Installato: $DEST/trading-bot.desktop"
