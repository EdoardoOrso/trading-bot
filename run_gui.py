"""App desktop del bot (richiede PySide6: pip install -r requirements-gui.txt).

  python run_gui.py
  sh tools/install_desktop.sh  # la aggiunge al menu: poi si apre come le altre app, senza terminale
"""
import shutil
import subprocess
import sys

try:
    from bot.gui import main
except ImportError as e:
    msg = f"Manca PySide6 ({e}). Installa con: pip install -r requirements-gui.txt"
    if not sys.stderr.isatty() and shutil.which("notify-send"):   # aperta dal menu: niente terminale
        subprocess.run(["notify-send", "trading-bot non si avvia", msg], check=False)
    sys.exit(msg)

sys.exit(main())
