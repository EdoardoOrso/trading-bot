#!/bin/sh
# Aggiunge l'app desktop al menu delle applicazioni, con la sua icona (solo per l'utente corrente).
# Dopo l'installazione si apre dal menu come le altre app, senza terminale.
# Uso, dalla cartella del progetto:   sh tools/install_desktop.sh
# Rimozione:  rm ~/.local/share/applications/trading-bot.desktop \
#                ~/.local/share/icons/hicolor/scalable/apps/trading-bot.svg
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PY="$ROOT/.venv/bin/python"
[ -x "$PY" ] || { echo "Non trovo $PY: crea prima il venv (python -m venv .venv)"; exit 1; }
"$PY" -c "import PySide6" 2>/dev/null || { echo "PySide6 manca: pip install -r requirements-gui.txt"; exit 1; }
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
DEST="$DATA/applications"
ICONS="$DATA/icons/hicolor/scalable/apps"
mkdir -p "$DEST" "$ICONS"
cp "$ROOT/bot/assets/trading-bot.svg" "$ICONS/trading-bot.svg"
cat > "$DEST/trading-bot.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=trading-bot
GenericName=Monitor del bot di trading
Comment=Stato del bot dual momentum, paper simulato, backtest e dry-run IBKR
Exec="$PY" "$ROOT/run_gui.py"
Path=$ROOT
Icon=trading-bot
Terminal=false
Categories=Office;Finance;
Keywords=trading;bot;ETF;IBKR;backtest;
StartupNotify=true
StartupWMClass=trading-bot
DESKTOP
command -v desktop-file-validate >/dev/null && desktop-file-validate "$DEST/trading-bot.desktop" || true
command -v update-desktop-database >/dev/null && update-desktop-database "$DEST" 2>/dev/null || true
echo "Installato: $DEST/trading-bot.desktop"
echo "Cerca 'trading-bot' nel menu delle applicazioni (al primo giro può servire rifare il login)."
