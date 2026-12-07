import copy

import pandas as pd

from bot.backtest import Costs, run_backtest
from bot.paper import new_state, step
from bot.strategy import buy_and_hold, dual_momentum
from tests.test_backtest import BASE, synthetic

COSTS = Costs(commission_pct=0.001, min_commission=4.0, slippage_bps=10, min_trade_value=50)
PARAMS = {**BASE, "lookback_months": 6, "top_n": 1}


def _setup(k=600):
    o, c = synthetic()
    s0, s1 = c.index[k], c.index[k + 1]
    return o, c, s0, s1


def test_paper_equivale_al_backtest():
    """Stesse regole del backtest: segnale a fine mese, esecuzione all'open successivo."""
    o, c, s0, s1 = _setup()
    bt = run_backtest(o, c, dual_momentum, PARAMS, 100_000, COSTS, start=s0)
    bh = run_backtest(o, c, buy_and_hold, {"ticker": "A"}, 100_000, COSTS, start=s0, once=True)
    st = new_state(100_000, s1, PARAMS, "A")
    step(st, o, c, COSTS)
    h = pd.DataFrame(st["history"], columns=["d", "s", "b"]).set_index("d")
    h.index = pd.to_datetime(h.index)
    pd.testing.assert_series_equal(h["s"], bt.equity.loc[s1:].round(2), check_names=False, check_freq=False)
    pd.testing.assert_series_equal(h["b"], bh.equity.loc[s1:].round(2), check_names=False, check_freq=False)
    assert abs(st["accounts"]["strategia"]["fees"] - bt.total_fees) < 1e-6


def test_incrementale_uguale_a_unica_passata():
    """Lanciarlo ogni giorno o una volta sola deve dare lo stesso risultato (niente lookahead)."""
    o, c, _, s1 = _setup()
    tutto = new_state(100_000, s1, PARAMS, "A")
    step(tutto, o, c, COSTS)
    pezzi = new_state(100_000, s1, PARAMS, "A")
    for cut in (650, 700, 701, 900, len(c)):
        step(pezzi, o.iloc[:cut], c.iloc[:cut], COSTS)
    assert pezzi["history"] == tutto["history"]
    assert pezzi["trades"] == tutto["trades"]


def test_rilancio_non_duplica_ordini():
    o, c, _, s1 = _setup()
    st = new_state(100_000, s1, PARAMS, "A")
    step(st, o, c, COSTS)
    prima = copy.deepcopy(st)
    assert step(st, o, c, COSTS) == 0
    assert st == prima
    assert all(a["cash"] >= 0 for a in st["accounts"].values())


def test_non_parte_prima_dello_start():
    o, c, _, s1 = _setup()
    st = new_state(100_000, s1, PARAMS, "A")
    step(st, o, c, COSTS)
    assert min(t["data"] for t in st["trades"]) >= str(s1.date())
    assert st["history"][0][0] == str(s1.date())
