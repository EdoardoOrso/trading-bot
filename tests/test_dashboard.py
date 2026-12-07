import json

import pandas as pd

from bot.backtest import Costs, run_backtest
from bot.paper import new_state, step
from bot.dashboard import build_all, verdict
from bot.strategy import buy_and_hold, dual_momentum
from bot.walkforward import walk_forward
from tests.test_backtest import BASE, synthetic


def test_verdict_criterio():
    bh = {"CAGR": 10.0, "max_drawdown": -33.0}
    assert verdict({"CAGR": 10.5, "max_drawdown": -40.0}, bh)["passed"]       # batte il CAGR
    assert verdict({"CAGR": 9.2, "max_drawdown": -22.0}, bh)["passed"]        # -0.8 punti, DD +11
    assert not verdict({"CAGR": 9.2, "max_drawdown": -25.0}, bh)["passed"]    # DD solo +8
    assert not verdict({"CAGR": 1.9, "max_drawdown": -22.6}, bh)["passed"]    # caso reale: -8.1 punti


def _scenario(dirpath, capital=1000):
    o, c = synthetic()
    grid = {"lookback_months": [3, 6], "top_n": [1]}
    s = run_backtest(o, c, dual_momentum, {**BASE, "lookback_months": 6}, capital)
    b = run_backtest(o, c, buy_and_hold, {"ticker": "A"}, capital, once=True)
    wf_eq, wf_ch = walk_forward(o, c, dual_momentum, BASE, grid, c.index[0], c.index[-1], 3, 1, capital)
    b_wf = run_backtest(o, c, buy_and_hold, {"ticker": "A"}, capital, start=wf_eq.index[0],
                        end=wf_eq.index[-1], once=True)
    dirpath.mkdir()
    s.trades.to_csv(dirpath / "trades.csv", index=False)
    pd.DataFrame({"strategia_wf": wf_eq, "buyhold_wf": b_wf.equity}).to_csv(dirpath / "equity_wf.csv")
    pd.DataFrame({"strategia_fissi": s.equity, "buyhold_fissi": b.equity}).to_csv(dirpath / "equity_fissi.csv")
    wf_ch.to_csv(dirpath / "wf_params.csv", index=False)
    return s, wf_eq


def _payload(html):
    return json.loads(html.split("const ALL = ", 1)[1].split(";\n", 1)[0].replace("<\\/", "</"))


def test_build_dashboard_scenari_e_paper(tmp_path):
    s1, wf1 = _scenario(tmp_path / "report")
    _scenario(tmp_path / "report_100k", 100_000)
    o, c = synthetic()
    st = new_state(100_000, c.index[1500], {**BASE, "lookback_months": 6, "top_n": 1}, "A")
    step(st, o, c, Costs())
    (tmp_path / "paper").mkdir()
    (tmp_path / "paper" / "state.json").write_text(json.dumps(st))

    html = build_all(tmp_path).read_text(encoding="utf-8")
    p = _payload(html)
    assert [x["capitale"] for x in p["scenari"]] == [1000, 100_000]
    assert p["scenari"][0]["wf"]["date"][0] == wf1.index[0].strftime("%Y-%m-%d")
    assert abs(p["scenari"][0]["fissi"]["commissioni"] - s1.total_fees) < 0.01
    pp = p["paper"]
    assert len(pp["date"]) == len(st["history"])
    assert pp["r_strategia"]["equity"] == st["history"][-1][1]
    assert all(r["valore"] is not None for r in pp["posizioni"])
    assert "CRITERIO" in html


def test_dashboard_paper_vuoto(tmp_path):
    st = new_state(1000, pd.Timestamp("2030-01-01"), {**BASE}, "A")
    (tmp_path / "paper").mkdir()
    (tmp_path / "paper" / "state.json").write_text(json.dumps(st))
    p = _payload(build_all(tmp_path).read_text(encoding="utf-8"))
    assert p["scenari"] == [] and p["paper"]["date"] == []
