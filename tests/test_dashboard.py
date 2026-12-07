import json

import pandas as pd

from bot.backtest import run_backtest
from bot.dashboard import build, verdict
from bot.strategy import buy_and_hold, dual_momentum
from bot.walkforward import walk_forward
from tests.test_backtest import BASE, synthetic


def test_verdict_criterio():
    bh = {"CAGR": 10.0, "max_drawdown": -33.0}
    assert verdict({"CAGR": 10.5, "max_drawdown": -40.0}, bh)["passed"]       # batte il CAGR
    assert verdict({"CAGR": 9.2, "max_drawdown": -22.0}, bh)["passed"]        # -0.8 punti, DD +11
    assert not verdict({"CAGR": 9.2, "max_drawdown": -25.0}, bh)["passed"]    # DD solo +8
    assert not verdict({"CAGR": 1.9, "max_drawdown": -22.6}, bh)["passed"]    # caso reale: -8.1 punti


def test_build_dashboard(tmp_path):
    o, c = synthetic()
    grid = {"lookback_months": [3, 6], "top_n": [1]}
    s = run_backtest(o, c, dual_momentum, {**BASE, "lookback_months": 6})
    b = run_backtest(o, c, buy_and_hold, {"ticker": "A"}, once=True)
    wf_eq, wf_ch = walk_forward(o, c, dual_momentum, BASE, grid, c.index[0], c.index[-1], 3, 1)
    b_wf = run_backtest(o, c, buy_and_hold, {"ticker": "A"}, start=wf_eq.index[0],
                        end=wf_eq.index[-1], once=True)
    s.trades.to_csv(tmp_path / "trades.csv", index=False)
    pd.DataFrame({"strategia_wf": wf_eq, "buyhold_wf": b_wf.equity}).to_csv(tmp_path / "equity_wf.csv")
    pd.DataFrame({"strategia_fissi": s.equity, "buyhold_fissi": b.equity}).to_csv(tmp_path / "equity_fissi.csv")
    wf_ch.to_csv(tmp_path / "wf_params.csv", index=False)

    out = build(tmp_path)
    html = out.read_text(encoding="utf-8")
    payload = json.loads(html.split("const D = ", 1)[1].split(";\n", 1)[0].replace("<\\/", "</"))
    assert payload["wf"]["date"][0] == wf_eq.index[0].strftime("%Y-%m-%d")
    assert len(payload["wf"]["strategia"]) == len(wf_eq)
    assert abs(payload["fissi"]["commissioni"] - s.total_fees) < 0.01
    assert "CRITERIO" in html
