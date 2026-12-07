"""Walk-forward: ottimizza i parametri su una finestra passata, li applica alla
finestra successiva (mai vista) e concatena solo i risultati out-of-sample.
Ogni finestra di test riparte con un acquisto iniziale: i costi risultano
leggermente sovrastimati (scelta prudente)."""
from __future__ import annotations

import itertools

import pandas as pd

from .backtest import Costs, run_backtest
from .metrics import metrics


def param_grid(grid: dict) -> list[dict]:
    keys = list(grid)
    return [dict(zip(keys, vals)) for vals in itertools.product(*grid.values())]


def walk_forward(opens, closes, weight_fn, base_params: dict, grid: dict,
                 start, end, train_years: int = 5, test_years: int = 1,
                 initial_cash: float = 1000.0, costs: Costs | None = None):
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    test_start = start + pd.DateOffset(years=train_years)
    oos_rets, choices = [], []

    while test_start < end:
        test_end = min(test_start + pd.DateOffset(years=test_years), end)
        train_start = test_start - pd.DateOffset(years=train_years)
        best, best_score = None, -float("inf")
        for p in param_grid(grid):
            r = run_backtest(opens, closes, weight_fn, {**base_params, **p},
                             initial_cash, costs, train_start,
                             test_start - pd.Timedelta(days=1))
            score = metrics(r.equity)["sharpe"]
            if pd.notna(score) and score > best_score:
                best, best_score = p, score
        r = run_backtest(opens, closes, weight_fn, {**base_params, **best},
                         initial_cash, costs, test_start,
                         test_end - pd.Timedelta(days=1))
        oos_rets.append(r.equity.pct_change().fillna(0.0))
        choices.append({"test_da": test_start.date(), "test_a": test_end.date(),
                        **best, "sharpe_train": best_score,
                        "commissioni_test": round(r.total_fees, 2)})
        test_start = test_end

    rets = pd.concat(oos_rets)
    rets = rets[~rets.index.duplicated()]
    equity = initial_cash * (1 + rets).cumprod()
    return equity, pd.DataFrame(choices)
