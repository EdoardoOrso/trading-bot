from __future__ import annotations

import math

import pandas as pd


def metrics(equity: pd.Series) -> dict:
    eq = equity.dropna()
    rets = eq.pct_change().dropna()
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = (eq.iloc[-1] / eq.iloc[0]) ** (1 / years) - 1 if years > 0 else float("nan")
    vol = rets.std() * math.sqrt(252)
    sharpe = (rets.mean() * 252) / vol if vol > 0 else float("nan")
    dd = eq / eq.cummax() - 1
    max_dd = dd.min()
    return {
        "inizio": eq.index[0].date(), "fine": eq.index[-1].date(),
        "finale_eur": round(float(eq.iloc[-1]), 2),
        "CAGR": round(cagr * 100, 2), "volatilita": round(vol * 100, 2),
        "sharpe": round(sharpe, 2), "max_drawdown": round(max_dd * 100, 2),
        "calmar": round(cagr / abs(max_dd), 2) if max_dd < 0 else float("nan"),
    }


def compare(results: dict[str, pd.Series]) -> pd.DataFrame:
    return pd.DataFrame({k: metrics(v) for k, v in results.items()}).T
