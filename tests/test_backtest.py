import numpy as np
import pandas as pd

from bot.backtest import Costs, run_backtest
from bot.strategy import buy_and_hold, dual_momentum
from bot.walkforward import walk_forward

T = ["A", "B", "BOND", "CASH"]


def synthetic(seed=0, years=8):
    idx = pd.bdate_range("2012-01-02", periods=252 * years)
    rng = np.random.default_rng(seed)
    drift = {"A": 0.0004, "B": 0.0002, "BOND": 0.0001, "CASH": 0.00005}
    vol = {"A": 0.012, "B": 0.015, "BOND": 0.003, "CASH": 0.0002}
    closes = pd.DataFrame({t: 50 * np.exp(np.cumsum(rng.normal(drift[t], vol[t], len(idx))))
                           for t in T}, index=idx)
    opens = closes.shift(1).fillna(closes) * (1 + rng.normal(0, 0.001, closes.shape))
    return opens, closes


BASE = dict(risky=["A", "B"], defensive="BOND", cash="CASH")


def test_no_lookahead():
    """Cambiare i prezzi FUTURI non deve cambiare le decisioni passate."""
    o, c = synthetic()
    cut = c.index[1000]
    r1 = run_backtest(o, c, dual_momentum, {**BASE, "lookback_months": 6})
    c2, o2 = c.copy(), o.copy()
    c2.loc[c2.index > cut] *= 3.0
    o2.loc[o2.index > cut] *= 3.0
    r2 = run_backtest(o2, c2, dual_momentum, {**BASE, "lookback_months": 6})
    pd.testing.assert_series_equal(r1.equity.loc[:cut], r2.equity.loc[:cut])


def test_buy_and_hold_one_trade_min_fee():
    o, c = synthetic()
    costs = Costs(commission_pct=0.0005, min_commission=3.0, slippage_bps=10)
    r = run_backtest(o, c, buy_and_hold, {"ticker": "A"}, 1000, costs, once=True)
    assert len(r.trades) == 1
    assert r.total_fees == 3.0  # 0.05% di ~1000 < 3 -> si paga il minimo


def test_cash_never_negative_and_integer_shares():
    o, c = synthetic(seed=3)
    r = run_backtest(o, c, dual_momentum, {**BASE, "top_n": 2, "lookback_months": 3}, 1000)
    assert (r.equity > 0).all()
    assert (r.trades["qty"] == r.trades["qty"].round()).all()


def test_costs_reduce_returns():
    o, c = synthetic(seed=5)
    p = {**BASE, "lookback_months": 3}
    free = run_backtest(o, c, dual_momentum, p, 1000, Costs(0, 0, 0, 0))
    paid = run_backtest(o, c, dual_momentum, p, 1000, Costs())
    assert paid.equity.iloc[-1] < free.equity.iloc[-1]


def test_walk_forward_runs():
    o, c = synthetic()
    eq, ch = walk_forward(o, c, dual_momentum, BASE,
                          {"lookback_months": [3, 12], "top_n": [1]},
                          c.index[0], c.index[-1], train_years=3, test_years=1)
    assert len(ch) >= 4 and eq.index.is_monotonic_increasing
