"""Esecuzione su IBKR.

  python run_live.py            # DRY-RUN: mostra cosa farebbe, nessun ordine
  python run_live.py --execute  # invia gli ordini (solo paper finché allow_live=false)
  python run_live.py --force    # ignora il controllo "già ribilanciato questo mese"
"""
import argparse

import yaml

from bot.live import run

ap = argparse.ArgumentParser()
ap.add_argument("--config", default="config.yaml")
ap.add_argument("--execute", action="store_true")
ap.add_argument("--force", action="store_true")
a = ap.parse_args()
run(yaml.safe_load(open(a.config)), execute=a.execute, force=a.force)
