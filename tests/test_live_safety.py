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


def _trade(sym, action, qty, status="PendingSubmit", filled=0):
    return SimpleNamespace(contract=SimpleNamespace(symbol=sym),
                           order=SimpleNamespace(action=action, totalQuantity=qty),
                           orderStatus=SimpleNamespace(status=status, filled=filled))


class FakeIB:
    """status: stato a cui arriva ogni ordine dopo il primo sleep ("Submitted" = resta
    appeso); partial: quote eseguite prima della cancellazione; open: ordini già aperti;
    held: posizioni già in portafoglio {simbolo: quote}."""
    instances: list = []

    def __init__(self, equity=100_000.0, status="Filled", fail=False, partial=0, open=(), held=None):
        self.equity, self.status, self.fail, self.partial = equity, status, fail, partial
        self.open, self.held = list(open), dict(held or {})
        self.orders, self.trades, self.cancelled, self.sleeps = [], [], [], 0
        self.connected = None
        FakeIB.instances.append(self)

    def connect(self, host, port, clientId, readonly):
        self.connected = {"port": port, "readonly": readonly}

    def accountSummary(self):
        return [SimpleNamespace(tag="NetLiquidation", value=str(self.equity), currency="EUR")]

    def positions(self):
        return [SimpleNamespace(contract=SimpleNamespace(symbol=k), position=v)
                for k, v in self.held.items()]

    def reqAllOpenOrders(self):
        return self.open

    def qualifyContracts(self, c):
        pass

    def placeOrder(self, c, o):
        if self.fail:
            raise ConnectionError("TWS disconnessa")
        self.orders.append((c.symbol, o.action, o.totalQuantity))
        tr = _trade(c.symbol, o.action, o.totalQuantity)
        self.trades.append(tr)
        return tr

    def sleep(self, s):
        self.sleeps += 1
        for tr in self.trades:
            st = tr.orderStatus
            if st.status == "PendingSubmit":
                st.status = self.status
                st.filled = tr.order.totalQuantity if self.status == "Filled" else self.partial

    def cancelOrder(self, order):
        self.cancelled.append(order)
        for tr in self.trades:
            if tr.order is order and tr.orderStatus.status not in live.DONE_STATUSES:
                tr.orderStatus.status = "Cancelled"

    def disconnect(self):
        pass


def _cfg(**over):
    cfg = {"universe": {"risky": ["A", "B"], "defensive": "BOND", "cash": "CASH"},
           "data": {"start": "2012-01-01", "cache_dir": "data"},
           "strategy": {"lookback_months": 6, "top_n": 2},
           "costs": {"min_trade_value": 50},
           "broker": {"host": "127.0.0.1", "port": 7497, "client_id": 1, "allow_live": False,
                      "exchange": "BVME", "currency": "EUR", "limit_buffer": 0.005,
                      "order_timeout_s": 5},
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
    opts = {"equity": 100_000.0, "status": "Filled", "fail": False, "partial": 0, "open": (), "held": None}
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


def _state(env):
    st = env.path / "state.json"
    return json.loads(st.read_text()) if st.exists() else {}


def _n_piano(env):
    return (env.path / "logs" / "bot.log").read_text().count(" PIANO ")


HELD_A = {"A": 1000}  # in portafoglio c'è A, il segnale vuole altro: piano = vendita + acquisto


def test_premessa_vendita_prima_degli_acquisti(env):
    env.opts["held"] = HELD_A
    live.run(_cfg(), execute=False)
    log = (env.path / "logs" / "bot.log").read_text()
    assert _n_piano(env) >= 2 and log.index("PIANO SELL") < log.index("PIANO BUY")


def test_vendita_rifiutata_non_fa_partire_gli_acquisti(env):
    env.opts.update(status="Inactive", held=HELD_A)
    live.run(_cfg(), execute=True)
    assert [o[:2] for o in _ib().orders] == [("A", "SELL")]   # nessun BUY senza liquidità
    assert "last_rebalance" not in _state(env)


@pytest.mark.parametrize("partial", [0, 3])
def test_ordine_appeso_viene_cancellato_e_il_mese_non_e_segnato(env, partial):
    env.opts.update(status="Submitted", partial=partial)  # mai eseguito per intero
    live.run(_cfg(), execute=True)
    ib = _ib()
    assert len(ib.orders) == 1                          # si ferma al primo
    assert ib.cancelled == [ib.trades[0].order]
    assert ib.sleeps <= 5 + 10                          # attesa limitata dal timeout
    assert "last_rebalance" not in _state(env)
    assert [s for s, _ in env.alerts] == ["ordine fallito"]
    assert f"eseguite {partial}/" in env.alerts[0][1]
    row = (env.path / "logs" / "orders.csv").read_text().splitlines()[0].split(",")
    assert row[-2:] == ["Cancelled", str(float(partial))]


def test_tutti_eseguiti_segna_il_mese(env):
    live.run(_cfg(), execute=True)
    ib = _ib()
    assert len(ib.orders) == _n_piano(env) and ib.cancelled == []
    assert all(t.orderStatus.status == "Filled" for t in ib.trades)
    assert "last_rebalance" in _state(env)


@pytest.mark.parametrize("execute", [False, True])
def test_ordini_aperti_bloccano_il_piano(env, execute):
    env.opts["open"] = [_trade("A", "BUY", 10, status="Submitted")]
    live.run(_cfg(), execute=execute, force=True)
    assert _ib().orders == []
    assert "last_rebalance" not in _state(env)
    assert [s for s, _ in env.alerts] == (["ordini aperti"] if execute else [])


def test_ordini_gia_chiusi_non_bloccano(env):
    env.opts["open"] = [_trade("A", "BUY", 10, status="Filled", filled=10)]
    live.run(_cfg(), execute=True)
    assert _ib().orders and "last_rebalance" in _state(env)
