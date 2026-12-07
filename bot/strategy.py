"""Strategie: ricevono SOLO lo storico fino alla data di decisione (niente lookahead)
e restituiscono i pesi target (pd.Series, somma <= 1)."""
from __future__ import annotations

import pandas as pd

TRADING_DAYS_PER_MONTH = 21


def dual_momentum(close_hist: pd.DataFrame, *, risky: list[str], defensive: str,
                  cash: str, lookback_months: int = 12, top_n: int = 1) -> pd.Series:
    """Dual momentum (Antonacci-like):
    - ordina gli asset rischiosi per rendimento sugli ultimi `lookback_months`;
    - prende i migliori `top_n`;
    - ogni slot va all'asset scelto SOLO se ha battuto la liquidità,
      altrimenti va all'obbligazionario difensivo (se a sua volta batte la
      liquidità) o alla liquidità.
    """
    lb = lookback_months * TRADING_DAYS_PER_MONTH
    weights = pd.Series(0.0, index=close_hist.columns)

    def ret(t: str) -> float:
        s = close_hist[t].dropna()
        if len(s) <= lb:
            return float("nan")
        return s.iloc[-1] / s.iloc[-1 - lb] - 1.0

    cash_ret = ret(cash)
    cash_ret = 0.0 if pd.isna(cash_ret) else cash_ret
    rets = pd.Series({t: ret(t) for t in risky}).dropna().sort_values(ascending=False)
    if rets.empty:  # storico insufficiente: resta liquido
        weights[cash] = 1.0
        return weights

    def_ret = ret(defensive)
    fallback = defensive if (not pd.isna(def_ret) and def_ret > cash_ret) else cash

    slot = 1.0 / top_n
    picks = list(rets.index[:top_n])
    for i in range(top_n):
        if i < len(picks) and rets[picks[i]] > cash_ret:
            weights[picks[i]] += slot
        else:
            weights[fallback] += slot
    return weights


def buy_and_hold(close_hist: pd.DataFrame, *, ticker: str) -> pd.Series:
    w = pd.Series(0.0, index=close_hist.columns)
    w[ticker] = 1.0
    return w
