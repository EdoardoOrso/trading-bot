"""Lettura dello stato per l'app desktop (bot/status.py): file mancanti, rovinati e formati
reali scritti da live.py e run_paper.py."""
import json

import yaml

import bot.live as live
from bot import status
from bot.backtest import Costs
from bot.paper import new_state, step
from tests.test_backtest import BASE, synthetic
from tests.test_live_safety import _cfg, env  # noqa: F401


def test_progetto_vuoto(tmp_path):
    s = status.snapshot(tmp_path)
    assert s["broker"] is None and s["segnale"] is None and s["equity"] is None
    assert s["live"]["kill"] is False and s["live"]["state"] is None
    assert s["log"] == [] and s["ordini"] == [] and s["storico_equity"] == [] and s["paper"] is None and s["report"] == []
    assert sorted(p.name for p in tmp_path.iterdir()) == []          # non scrive niente


def test_file_rovinati_non_bloccano_il_resto(tmp_path):
    (tmp_path / "state.json").write_text("{tronca")
    (tmp_path / "paper").mkdir()
    (tmp_path / "paper" / "state.json").write_text("[]")
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({"broker": {"port": 7497}}))
    s = status.snapshot(tmp_path)
    assert "errore" in s["live"] and "errore" in s["paper"]
    assert s["broker"]["paper"] is True


def test_modalita_broker():
    assert status.broker_mode(_cfg())["live_bloccato"] is False
    m = status.broker_mode(_cfg(broker={"port": 7496}))
    assert m["paper"] is False and m["live_bloccato"] is True
    assert status.broker_mode(_cfg(broker={"port": 7496, "allow_live": True}))["live_bloccato"] is False


def test_log_reale_di_live(env):  # noqa: F811
    """Segnale ed equity letti dal log che live.run scrive davvero."""
    live.run(_cfg(), execute=True)
    (env.path / "config.yaml").write_text(yaml.safe_dump(_cfg()))
    s = status.snapshot(env.path)
    assert s["segnale"]["pesi"] and abs(sum(s["segnale"]["pesi"].values()) - 1) < 0.01
    assert s["equity"]["equity"] == 100_000.0 and s["equity"]["drawdown_pct"] == 0.0
    assert s["live"]["state"]["last_rebalance"]
    assert s["ordini"] and {o["stato"] for o in s["ordini"]} == {"Filled"}
    assert isinstance(s["ordini"][0]["qty"], int)
    live.run(_cfg(), execute=False, force=True)
    h = status.snapshot(env.path)["storico_equity"]
    assert [x["equity"] for x in h] == [100_000.0, 100_000.0]


def test_drawdown():
    assert status.drawdown([100, 110, 99, 121]) == [0.0, 0.0, -10.0, 0.0]
    assert status.drawdown([]) == []


def test_pesi_con_repr_numpy():
    line = "2026-12-01T10:00:00 Segnale al 2026-11-28: {'A.MI': np.float64(0.5), 'B.MI': np.float64(0.5)}"
    assert status.last_signal([line])["pesi"] == {"A.MI": 0.5, "B.MI": 0.5}


def test_kill_visibile(tmp_path):
    (tmp_path / "KILL").write_text("2026-12-18 equity=650 dd=0.35\n")
    lv = status.snapshot(tmp_path)["live"]
    assert lv["kill"] and "equity=650" in lv["kill_testo"] and lv["kill_dal"]


def test_tail_lungo(tmp_path):
    f = tmp_path / "bot.log"
    f.write_text("".join(f"riga {i}\n" for i in range(50_000)))
    assert status.tail_lines(f, 3) == ["riga 49997", "riga 49998", "riga 49999"]
    assert status.tail_lines(tmp_path / "manca", 3) == []


def test_ordini_riga_anomala(tmp_path):
    (tmp_path / "o.csv").write_text("2026-12-01T10:00:00,SWDA,BUY,3,100.5,Filled,3.0\nrotta\n"
                                    "2026-12-01T10:01:00,XEON,SELL,x,1,Cancelled,0\n")
    o = status.read_orders(tmp_path / "o.csv")
    assert [r["simbolo"] for r in o] == ["XEON", "SWDA"]               # dal più recente
    assert o[1]["qty"] == 3 and o[0]["qty"] == "x"


def test_paper_reale(tmp_path):
    o, c = synthetic()
    st = new_state(10_000, c.index[600], {**BASE, "lookback_months": 6, "top_n": 1}, "A")
    step(st, o, c, Costs(commission_pct=0.001, min_commission=4, slippage_bps=10, min_trade_value=50))
    (tmp_path / "paper").mkdir()
    (tmp_path / "paper" / "state.json").write_text(json.dumps(st))
    p = status.snapshot(tmp_path)["paper"]
    assert p["last_date"] == st["last_date"] and p["posizioni"]
