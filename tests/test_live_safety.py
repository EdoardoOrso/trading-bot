"""Le sicurezze di bot/live.py, verificate con un finto ib_async (niente TWS, niente rete).

Questi test esistono per accorgersi subito se una modifica futura indebolisce
dry-run, blocco della porta live, kill-switch o limite di ordini.
"""
import json
import sys
import types
from types import SimpleNamespace

import pytest

import bot.live as live
from tests.test_backtest import synthetic


class FakeIB:
    instances: list = []

    def __init__(self, equity=100_000.0, status="Submitted", fail=False):
        self.equity, self.status, self.fail = equity, status, fail
        self.orders, self.connected = [], None
        FakeIB.instances.append(self)

    def connect(self, host, port, clientId, readonly):
        self.connected = {"port": port, "readonly": readonly}

    def accountSummary(self):
        return [SimpleNamespace(tag="NetLiquidation", value=str(self.equity), currency="EUR")]

    def positions(self):
        return []

    def qualifyContracts(self, c):
        pass

    def placeOrder(self, c, o):
        if self.fail:
            raise ConnectionError("TWS disconnessa")
        self.orders.append((c.symbol, o.action, o.totalQuantity))
        return SimpleNamespace(orderStatus=SimpleNamespace(status=self.status))

    def sleep(self, s):
        pass

    def disconnect(self):
        pass


def _cfg(**over):
    cfg = {"universe": {"risky": ["A", "B"], "defensive": "BOND", "cash": "CASH"},
           "data": {"start": "2012-01-01", "cache_dir": "data"},
           "strategy": {"lookback_months": 6, "top_n": 2},
           "costs": {"min_trade_value": 50},
           "broker": {"host": "127.0.0.1", "port": 7497, "client_id": 1, "allow_live": False,
                      "exchange": "BVME", "currency": "EUR", "limit_buffer": 0.005},
           "risk": {"max_drawdown": 0.20, "min_equity": 70_000, "max_orders_per_run": 6}}
    for k, v in over.items():
        cfg[k] = {**cfg[k], **v}
    return cfg


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _, closes = synthetic()
    monkeypatch.setattr(live, "load_prices", lambda *a, **k: (closes, closes))
    alerts = []
    monkeypatch.setattr(live, "notify", lambda s, b="": alerts.append((s, b)) or {"test": "ok"})
    opts = {"equity": 100_000.0, "status": "Submitted", "fail": False}
    FakeIB.instances = []
    mod = types.ModuleType("ib_async")
    mod.IB = lambda: FakeIB(**opts)
    mod.Stock = lambda sym, ex, cur, primaryExchange: SimpleNamespace(symbol=sym)
    mod.LimitOrder = lambda action, qty, lim, tif: SimpleNamespace(action=action, totalQuantity=qty)
    monkeypatch.setitem(sys.modules, "ib_async", mod)
    return SimpleNamespace(alerts=alerts, opts=opts, path=tmp_path)


def _ib():
    return FakeIB.instances[-1]


def test_porta_live_rifiutata(env):
    with pytest.raises(SystemExit):
        live.run(_cfg(broker={"port": 7496}), execute=True)
    assert FakeIB.instances == []                       # non si è nemmeno collegato


def test_dry_run_non_invia_ordini(env):
    live.run(_cfg(), execute=False)
    assert _ib().connected == {"port": 7497, "readonly": True}
    assert _ib().orders == []
    st = env.path / "state.json"
    assert not st.exists() or "last_rebalance" not in json.loads(st.read_text())


def test_execute_invia_e_segna_il_mese(env):
    live.run(_cfg(), execute=True)
    assert _ib().orders and _ib().connected["readonly"] is False
    assert "last_rebalance" in json.loads((env.path / "state.json").read_text())
    assert env.alerts == []                             # tutto regolare: nessun avviso


def test_file_kill_blocca_tutto(env):
    (env.path / "KILL").write_text("x")
    live.run(_cfg(), execute=True)
    assert FakeIB.instances == []


@pytest.mark.parametrize("equity,peak", [(75_000, 100_000), (60_000, 60_000)])
def test_kill_switch_scatta_e_avvisa(env, equity, peak):
    (env.path / "state.json").write_text(json.dumps({"peak_equity": peak}))
    env.opts["equity"] = equity
    live.run(_cfg(), execute=True)
    assert (env.path / "KILL").exists()
    assert _ib().orders == []
    assert [s for s, _ in env.alerts] == ["KILL-SWITCH attivato"]


def test_kill_switch_funziona_anche_se_l_avviso_esplode(env, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("notify rotto")
    monkeypatch.setattr(live, "notify", boom)
    (env.path / "state.json").write_text(json.dumps({"peak_equity": 200_000}))
    live.run(_cfg(), execute=True)
    assert (env.path / "KILL").exists() and _ib().orders == []
    assert "notify rotto" in (env.path / "logs" / "bot.log").read_text()


def test_limite_ordini(env):
    live.run(_cfg(risk={"max_orders_per_run": 0}), execute=True)  # il piano ha almeno 1 ordine
    assert _ib().orders == []
    assert [s for s, _ in env.alerts] == ["limite ordini superato"]


def test_ordine_rifiutato_avvisa(env):
    env.opts["status"] = "Inactive"
    live.run(_cfg(), execute=True)
    assert env.alerts and all(s == "ordine fallito" for s, _ in env.alerts)
    assert len(env.alerts) == len(_ib().orders)


def test_eccezione_su_ordine_avvisa_e_si_propaga(env):
    env.opts["fail"] = True
    with pytest.raises(ConnectionError):
        live.run(_cfg(), execute=True)
    assert [s for s, _ in env.alerts] == ["ordine fallito"]
    st = env.path / "state.json"
    assert not st.exists() or "last_rebalance" not in json.loads(st.read_text())
