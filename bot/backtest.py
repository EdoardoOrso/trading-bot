"""Backtest giornaliero con quote INTERE, commissioni minime e slippage.

Convenzione temporale (niente lookahead):
  - il segnale si calcola alla chiusura dell'ultimo giorno di borsa del mese
    usando solo i dati fino a quel giorno;
  - gli ordini si eseguono all'APERTURA del giorno di borsa successivo.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

import pandas as pd


@dataclass
class Costs:
    commission_pct: float = 0.0005
    min_commission: float = 3.0
    slippage_bps: float = 10.0
    min_trade_value: float = 50.0

    def fee(self, value: float) -> float:
        return max(self.min_commission, self.commission_pct * abs(value))

    @property
    def slip(self) -> float:
        return self.slippage_bps / 10_000


@dataclass
class Result:
    equity: pd.Series
    trades: pd.DataFrame
    total_fees: float
    params: dict = field(default_factory=dict)


def month_end_dates(index: pd.DatetimeIndex) -> set[pd.Timestamp]:
    s = index.to_series()
    return set(s.groupby(index.to_period("M")).max())


def run_backtest(opens: pd.DataFrame, closes: pd.DataFrame,
                 weight_fn: Callable[..., pd.Series], params: dict | None = None,
                 initial_cash: float = 1000.0, costs: Costs | None = None,
                 start=None, end=None, once: bool = False) -> Result:
    params = params or {}
    costs = costs or Costs()
    idx = closes.loc[start:end].index
    if len(idx) < 2:
        raise ValueError("Periodo di backtest troppo corto")
    signal_dates = {idx[0]} if once else (month_end_dates(idx) | {idx[0]})
    closes_ff = closes.ffill()

    cash = float(initial_cash)
    shares = pd.Series(0, index=closes.columns, dtype="int64")
    pending: pd.Series | None = None
    equity, trades, fees = [], [], 0.0

    for i, d in enumerate(idx):
        if pending is not None:
            cash, fees = _execute(d, pending, opens.loc[d], closes_ff.loc[d], shares,
                                  cash, fees, costs, trades)
            pending = None

        px = closes_ff.loc[d]
        held = shares[shares != 0]
        equity.append(cash + float((held * px[held.index]).sum()))

        if d in signal_dates and i < len(idx) - 1:
            pending = weight_fn(closes.loc[:d], **params)

    eq = pd.Series(equity, index=idx, name="equity")
    tr = pd.DataFrame(trades, columns=["date", "ticker", "qty", "price", "fee"])
    return Result(eq, tr, fees, dict(params))


def _execute(d, target_w, open_px, close_px, shares, cash, fees, costs, trades):
    px = open_px.fillna(close_px)  # se manca l'open usa l'ultimo close noto
    held = shares[shares != 0]
    value = cash + float((held * px[held.index]).sum())

    target = pd.Series(0, index=shares.index, dtype="int64")
    for t, w in target_w.items():
        if w > 0 and not pd.isna(px[t]) and px[t] > 0:
            target[t] = math.floor(w * value / (px[t] * (1 + costs.slip)))

    delta = target - shares
    # 1) vendite (liberano liquidità)
    for t in delta[delta < 0].index:
        qty = int(-delta[t])
        full_exit = target[t] == 0
        trade_val = qty * px[t]
        if trade_val < costs.min_trade_value and not full_exit:
            continue
        p = px[t] * (1 - costs.slip)
        f = costs.fee(qty * p)
        cash += qty * p - f
        fees += f
        shares[t] -= qty
        trades.append((d, t, -qty, p, f))
    # 2) acquisti, ridotti se la liquidità non basta
    for t in delta[delta > 0].index:
        qty = int(delta[t])
        p = px[t] * (1 + costs.slip)
        while qty > 0 and qty * p + costs.fee(qty * p) > cash:
            qty -= 1
        if qty == 0 or qty * p < costs.min_trade_value:
            continue
        f = costs.fee(qty * p)
        cash -= qty * p + f
        fees += f
        shares[t] += qty
        trades.append((d, t, qty, p, f))
    assert cash >= -1e-9, "liquidità negativa: bug"
    return cash, fees
