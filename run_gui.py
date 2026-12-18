"""App desktop del bot (richiede PySide6: pip install -r requirements-gui.txt).

  python run_gui.py
  tools/install_desktop.sh     # aggiunge "trading-bot" al menu delle applicazioni
"""
import sys

try:
    from bot.gui import main
except ImportError as e:
    sys.exit(f"Manca PySide6 ({e}). Installa con: pip install -r requirements-gui.txt")

sys.exit(main())
