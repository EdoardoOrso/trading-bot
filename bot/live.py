"""Esecuzione su Interactive Brokers (TWS / IB Gateway) tramite ib_async.

Sicurezze:
  - di default è DRY-RUN: stampa il piano, non invia ordini;
  - rifiuta porte non-paper finché `broker.allow_live` è false;
  - kill-switch su drawdown massimo e equity minima (crea il file KILL);
  - al massimo un ribilanciamento al mese e `max_orders_per_run` ordini;
  - ordini LIMIT (non market) a ±limit_buffer dall'ultimo prezzo;
  - log di tutto in logs/.
"""
from __future__ import annotations

import csv
import json
import math
from datetime import datetime
from pathlib import Path

import pandas as pd

from .data import drop_incomplete_today, load_prices
from .strategy import dual_momentum

PAPER_PORTS = {7497, 4002}
STATE = Path("state.json")
KILL = Path("KILL")
LOGS = Path("logs")


def _symbol(yahoo_ticker: str) -> str:
    return yahoo_ticker.split(".")[0]


def _contract(sym: str, broker: dict):
    """Contratto con SmartRouting e borsa primaria BVME.

    Stock(sym, "BVME", ...) sarebbe un ordine DIRETTO: con il piano IBKR Fixed costa
    0,10% con minimo 4 EUR invece di 0,05% con minimo 3 EUR. primaryExchange serve
    a identificare lo strumento quotato su Borsa Italiana senza forzarne l'instradamento.
    """
    from ib_async import Stock  # import qui: i test girano anche senza TWS

    return Stock(sym, "SMART", broker["currency"], primaryExchange=broker["exchange"])


def _load_state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def _save_state(s: dict) -> None:
    STATE.write_text(json.dumps(s, indent=2))


def _log(msg: str) -> None:
    LOGS.mkdir(exist_ok=True)
    line = f"{datetime.now().isoformat(timespec='seconds')} {msg}"
    print(line)
    with open(LOGS / "bot.log", "a") as f:
        f.write(line + "\n")


def run(cfg: dict, execute: bool = False, force: bool = False) -> None:
    if KILL.exists():
        _log("KILL presente: il bot è fermo. Analizza cosa è successo e cancella il file a mano.")
        return

    b, risk, u = cfg["broker"], cfg["risk"], cfg["universe"]
    if b["port"] not in PAPER_PORTS and not b.get("allow_live", False):
        raise SystemExit(f"Porta {b['port']} non è paper e allow_live=false: mi fermo.")

    state = _load_state()
    month = datetime.now().strftime("%Y-%m")
    if state.get("last_rebalance") == month and not force:
        _log(f"Già ribilanciato in {month}: niente da fare.")
        return

    # --- segnale (solo dati fino a ieri, come nel backtest) ---
    tickers = list(dict.fromkeys(u["risky"] + [u["defensive"], u["cash"]]))
    _, closes = load_prices(tickers, cfg["data"]["start"], cfg["data"]["cache_dir"], refresh=True)
    closes = drop_incomplete_today(closes)
    w = dual_momentum(closes, risky=u["risky"], defensive=u["defensive"], cash=u["cash"],
                      **cfg["strategy"])
    last_px = closes.ffill().iloc[-1]
    _log(f"Segnale al {closes.index[-1].date()}: {w[w > 0].round(3).to_dict()}")

    # --- broker ---
    from ib_async import IB, LimitOrder  # import qui: i test non ne hanno bisogno

    ib = IB()
    ib.connect(b["host"], b["port"], clientId=b["client_id"], readonly=not execute)
    try:
        summary = {v.tag: v for v in ib.accountSummary() if v.currency == b["currency"]}
        equity = float(summary["NetLiquidation"].value)
        peak = max(state.get("peak_equity", equity), equity)
        dd = 1 - equity / peak
        _log(f"Equity {equity:.2f} {b['currency']} | massimo {peak:.2f} | drawdown {dd:.1%}")
        state["peak_equity"] = peak

        if dd > risk["max_drawdown"] or equity < risk["min_equity"]:
            KILL.write_text(f"{datetime.now()} equity={equity} dd={dd:.3f}\n")
            _save_state(state)
            _log("KILL-SWITCH attivato: nessun ordine. Il bot non ripartirà finché non cancelli KILL.")
            return

        held = {p.contract.symbol: int(p.position) for p in ib.positions()}
        plan = []
        for t in tickers:
            sym, px = _symbol(t), float(last_px[t])
            target = math.floor(w.get(t, 0.0) * equity * 0.995 / px)  # 0.5% di margine per costi
            delta = target - held.get(sym, 0)
            if delta == 0:
                continue
            if abs(delta) * px < cfg["costs"]["min_trade_value"] and target != 0:
                continue
            plan.append((t, sym, delta, px))
        plan.sort(key=lambda x: x[2])  # prima le vendite

        if len(plan) > risk["max_orders_per_run"]:
            _log(f"{len(plan)} ordini > limite {risk['max_orders_per_run']}: mi fermo per sicurezza.")
            return
        for t, sym, delta, px in plan:
            _log(f"PIANO {'BUY' if delta > 0 else 'SELL'} {abs(delta)} {sym} ~{px:.2f}")
        if not plan:
            _log("Portafoglio già allineato.")
        if not execute:
            _log("DRY-RUN: nessun ordine inviato (usa --execute).")
            return

        LOGS.mkdir(exist_ok=True)
        with open(LOGS / "orders.csv", "a", newline="") as f:
            wr = csv.writer(f)
            for t, sym, delta, px in plan:
                c = _contract(sym, b)
                ib.qualifyContracts(c)
                side = "BUY" if delta > 0 else "SELL"
                lim = px * (1 + b["limit_buffer"]) if delta > 0 else px * (1 - b["limit_buffer"])
                trade = ib.placeOrder(c, LimitOrder(side, abs(delta), round(lim, 2), tif="DAY"))
                ib.sleep(5)
                _log(f"ORDINE {side} {abs(delta)} {sym} lim {lim:.2f} -> {trade.orderStatus.status}")
                wr.writerow([datetime.now().isoformat(), sym, side, abs(delta),
                             round(lim, 2), trade.orderStatus.status])
        state["last_rebalance"] = month
        _save_state(state)
    finally:
        ib.disconnect()
