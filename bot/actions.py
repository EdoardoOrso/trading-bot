"""Azioni che l'app desktop (bot/gui.py) può lanciare. Logica senza Qt, coperta da test.

Regole:
  - ogni azione lancia uno script che esiste già (run_paper.py, run_backtest.py, run_live.py)
    come processo separato: l'app non importa ib_async e non invia mai ordini da sola, quindi
    dry-run di default, blocco della porta live, kill-switch e limite ordini restano quelli di
    bot/live.py;
  - nessuna azione usa --holdout (si usa una volta sola, a mano) né --force;
  - run_live.py è lanciato SENZA --execute per il dry-run, che mostra il piano e non invia nulla;
  - --execute solo con execute_command(): serve la conferma esplicita e una porta PAPER nel
    config (7497/4002), anche se allow_live è true. È una restrizione in più dell'app:
    live.py resta invariato e ripete comunque tutti i suoi controlli;
  - l'unica scrittura fatta direttamente dall'app è attivare il kill-switch (file KILL), che
    rende il bot più fermo, mai meno. Il file KILL si cancella a mano, come prima.
"""
from __future__ import annotations

import re
import sys
from datetime import datetime
from pathlib import Path

from .live import PAPER_PORTS  # stessa definizione di porta paper del bot

ACTIONS = {
    "paper": "Aggiorna il paper simulato (run_paper.py)",
    "backtest": "Backtest e walk-forward, senza holdout (run_backtest.py)",
    "dryrun": "Dry-run IBKR: mostra il piano, nessun ordine (run_live.py)",
}
FORBIDDEN_ARGS = {"--holdout", "--execute", "--force", "--reset"}
RE_PLAN = re.compile(r"PIANO (BUY|SELL) \d+ \S+ ~[\d.]+")


def configs(root: str | Path) -> list[str]:
    """I config del progetto: config.yaml per primo, poi config_*.yaml."""
    names = sorted(p.name for p in Path(root).glob("config*.yaml"))
    return sorted(names, key=lambda n: n != "config.yaml")


def report_dir(config: str) -> str:
    """config.yaml -> report, config_100k.yaml -> report_100k (un report per scenario)."""
    stem = Path(config).stem
    return "report" if stem == "config" else "report_" + stem.removeprefix("config_")


def command(action: str, config: str, python: str | None = None) -> list[str]:
    """Riga di comando per un'azione, da eseguire nella cartella del progetto."""
    py = python or sys.executable
    if action == "paper":
        argv = [py, "run_paper.py", "--config", config]
    elif action == "backtest":
        argv = [py, "run_backtest.py", "--config", config, "--out", report_dir(config)]
    elif action == "dryrun":
        argv = [py, "run_live.py", "--config", config]
    else:
        raise ValueError(f"azione sconosciuta: {action}")
    bad = FORBIDDEN_ARGS.intersection(argv)
    if bad:                                     # difesa in profondità: non deve mai succedere
        raise RuntimeError(f"argomenti non permessi dall'app: {sorted(bad)}")
    return argv


def parse_plan(output: str) -> list[str]:
    """Le righe PIANO stampate da un dry-run di run_live.py, senza il timestamp."""
    return [m.group(0) for m in RE_PLAN.finditer(output)]


def dryrun_ready(output: str, exit_code: int) -> bool:
    """Un dry-run è utilizzabile per abilitare l'esecuzione solo se è finito bene e ha un piano."""
    return exit_code == 0 and "DRY-RUN" in output and bool(parse_plan(output))


def execute_command(config: str, cfg: dict, confirmed: bool, python: str | None = None) -> list[str]:
    """Riga di comando con --execute. Solleva PermissionError se manca la conferma o se la
    porta del config non è paper. `cfg` va riletto dal disco subito prima di chiamarla."""
    if confirmed is not True:
        raise PermissionError("esecuzione senza conferma esplicita")
    port = (cfg.get("broker") or {}).get("port")
    if port not in PAPER_PORTS:
        raise PermissionError(f"porta {port} non è paper: dall'app si eseguono ordini solo su "
                              f"{sorted(PAPER_PORTS)}")
    return [python or sys.executable, "run_live.py", "--config", config, "--execute"]


def activate_kill(root: str | Path, reason: str = "", now: datetime | None = None) -> bool:
    """Crea KILL (stesso effetto del kill-switch automatico). False se c'era già.

    Non lo sovrascrive mai: il testo del KILL automatico (equity, drawdown) serve per capire
    cosa è successo.
    """
    root = Path(root)
    kill = root / "KILL"
    ts = (now or datetime.now()).isoformat(timespec="seconds")
    msg = f"{ts} manuale dall'app desktop" + (f": {reason}" if reason else "")
    try:
        with open(kill, "x", encoding="utf-8") as f:   # "x": fallisce se esiste già
            f.write(msg + "\n")
    except FileExistsError:
        return False
    logs = root / "logs"
    logs.mkdir(exist_ok=True)
    with open(logs / "bot.log", "a", encoding="utf-8") as f:
        f.write(f"{ts} KILL attivato a mano dall'app desktop"
                + (f": {reason}" if reason else "") + "\n")
    return True
