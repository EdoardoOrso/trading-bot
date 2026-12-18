"""Azioni dell'app desktop (bot/actions.py): nessun ordine senza conferma e porta paper,
niente holdout, KILL che non si sovrascrive. Niente Qt: si testa solo la logica."""
from datetime import datetime

import pytest

import bot.live as live
from bot import actions
from tests.test_live_safety import _cfg, env  # noqa: F401  (fixture con finto ib_async)


def test_comandi_senza_flag_pericolosi():
    for a in actions.ACTIONS:
        argv = actions.command(a, "config.yaml", python="py")
        assert argv[0] == "py" and argv[1].startswith("run_")
        assert not actions.FORBIDDEN_ARGS.intersection(argv)
    assert actions.command("dryrun", "config.yaml", "py") == ["py", "run_live.py", "--config", "config.yaml"]
    with pytest.raises(ValueError):
        actions.command("holdout", "config.yaml")


def test_report_per_scenario():
    assert actions.report_dir("config.yaml") == "report"
    assert actions.report_dir("config_100k.yaml") == "report_100k"
    assert actions.command("backtest", "config_100k.yaml", "py")[-2:] == ["--out", "report_100k"]


def test_configs_ordine(tmp_path):
    for n in ("config_100k.yaml", "config.yaml", "altro.yaml"):
        (tmp_path / n).write_text("")
    assert actions.configs(tmp_path) == ["config.yaml", "config_100k.yaml"]


def test_execute_richiede_conferma_e_porta_paper():
    cfg = _cfg()
    for bad in (False, None, "si", 1):
        with pytest.raises(PermissionError):
            actions.execute_command("config.yaml", cfg, confirmed=bad)
    argv = actions.execute_command("config.yaml", cfg, confirmed=True, python="py")
    assert argv == ["py", "run_live.py", "--config", "config.yaml", "--execute"]
    for port in (7496, 4001, None):
        with pytest.raises(PermissionError):           # anche con allow_live=true
            actions.execute_command("c.yaml", _cfg(broker={"port": port, "allow_live": True}), True)


def test_piano_letto_dal_vero_output_del_dry_run(env, capsys):  # noqa: F811
    """Il parser è legato al formato reale di live.py: se cambia, questo test se ne accorge."""
    live.run(_cfg(), execute=False)
    out = capsys.readouterr().out
    plan = actions.parse_plan(out)
    assert plan and all(r.startswith("PIANO ") for r in plan)
    assert len(plan) == out.count(" PIANO ")
    assert actions.dryrun_ready(out, 0)
    assert not actions.dryrun_ready(out, 1)                          # script finito male
    assert not actions.dryrun_ready(out.replace("DRY-RUN", "x"), 0)  # non era un dry-run


def test_dry_run_senza_piano_non_abilita():
    out = ("2026-12-18T10:00:00 Portafoglio già allineato.\n"
           "2026-12-18T10:00:00 DRY-RUN: nessun ordine inviato (usa --execute).\n")
    assert actions.parse_plan(out) == []
    assert not actions.dryrun_ready(out, 0)


def test_kill_manuale(tmp_path):
    t = datetime(2026, 12, 18, 16, 30)
    assert actions.activate_kill(tmp_path, "prova", now=t)
    assert (tmp_path / "KILL").read_text().startswith("2026-12-18T16:30:00 manuale")
    assert "KILL attivato a mano" in (tmp_path / "logs" / "bot.log").read_text()
    (tmp_path / "KILL").write_text("automatico equity=650")
    assert not actions.activate_kill(tmp_path, "di nuovo")
    assert (tmp_path / "KILL").read_text() == "automatico equity=650"   # mai sovrascritto


def test_kill_manuale_ferma_live(env):  # noqa: F811
    actions.activate_kill(env.path)
    live.run(_cfg(), execute=True)
    from tests.test_live_safety import FakeIB
    assert FakeIB.instances == []                       # non si collega nemmeno
