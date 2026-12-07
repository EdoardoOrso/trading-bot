"""Paper trading SIMULATO in locale: nessun broker, nessun ordine vero.

Ogni esecuzione rilegge i prezzi e "rigioca" i giorni di borsa completi non ancora
elaborati, con le stesse regole del backtest:
  - segnale alla chiusura dell'ultimo giorno di borsa del mese (solo dati fino a lì);
  - esecuzione all'apertura del giorno di borsa successivo;
  - stesse quote intere, commissioni, slippage e ordine minimo (backtest._execute).
In parallelo tiene un conto buy & hold sul benchmark con lo stesso capitale.

La simulazione parte dal giorno dopo il primo avvio e non può partire prima: i risultati
sono out-of-sample per davvero, e l'holdout storico resta intatto.
"""
from __future__ import annotations

import pandas as pd

from .backtest import Costs, _execute
from .strategy import buy_and_hold, dual_momentum

ACCOUNTS = ("strategia", "buyhold")


def new_state(capital: float, start: pd.Timestamp, params: dict, bench: str) -> dict:
    acc = {"cash": float(capital), "shares": {}, "fees": 0.0}
    return {"start": str(pd.Timestamp(start).date()), "capital": float(capital),
            "params": params, "bench": bench, "last_date": None,
            "accounts": {a: dict(acc, shares={}) for a in ACCOUNTS},
            "history": [], "trades": []}


def _rebalance(state: dict, name: str, d: pd.Timestamp, weights: pd.Series,
               opens: pd.DataFrame, closes_ff: pd.DataFrame, costs: Costs) -> None:
    acc = state["accounts"][name]
    shares = pd.Series(0, index=closes_ff.columns, dtype="int64")
    for t, q in acc["shares"].items():
        shares[t] = q
    fills: list = []
    acc["cash"], acc["fees"] = _execute(d, weights, opens.loc[d], closes_ff.loc[d], shares,
                                        acc["cash"], acc["fees"], costs, fills)
    acc["shares"] = {t: int(q) for t, q in shares.items() if q != 0}
    for dd, t, q, p, f in fills:
        state["trades"].append({"conto": name, "data": str(dd.date()), "ticker": t,
                                "qty": int(q), "prezzo": round(float(p), 4), "fee": round(float(f), 2)})


def equity(acc: dict, px: pd.Series) -> float:
    return acc["cash"] + sum(q * float(px[t]) for t, q in acc["shares"].items())


def step(state: dict, opens: pd.DataFrame, closes: pd.DataFrame, costs: Costs) -> int:
    """Elabora i giorni completi successivi a `last_date`. Ritorna quanti ne ha elaborati.

    `closes` deve contenere solo giorni COMPLETI (usa data.drop_incomplete_today).
    """
    start = pd.Timestamp(state["start"])
    closes_ff = closes.ffill()
    days = closes.index[closes.index >= start]
    if state["last_date"] is not None:
        days = days[days > pd.Timestamp(state["last_date"])]
    n = 0
    for d in days:
        i = closes.index.get_loc(d)
        if i == 0:
            continue  # serve almeno un giorno precedente per calcolare il segnale
        prev = closes.index[i - 1]
        first = state["last_date"] is None
        if first or d.to_period("M") != prev.to_period("M"):
            hist = closes.loc[:prev]  # solo dati fino alla chiusura precedente
            _rebalance(state, "strategia", d, dual_momentum(hist, **state["params"]),
                       opens, closes_ff, costs)
            if first:
                _rebalance(state, "buyhold", d, buy_and_hold(hist, ticker=state["bench"]),
                           opens, closes_ff, costs)
        px = closes_ff.loc[d]
        state["history"].append([str(d.date()),
                                 round(equity(state["accounts"]["strategia"], px), 2),
                                 round(equity(state["accounts"]["buyhold"], px), 2)])
        state["last_date"] = str(d.date())
        held = {t for acc in state["accounts"].values() for t in acc["shares"]}
        state["last_px"] = {t: round(float(px[t]), 4) for t in sorted(held)}
        n += 1
    return n
