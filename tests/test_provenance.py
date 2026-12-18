import json

from bot.provenance import data_fingerprint, file_sha256, frame_sha256, run_info
from tests.test_backtest import synthetic


def test_hash_stabile_e_sensibile():
    o, c = synthetic()
    h = frame_sha256(c)
    assert h == frame_sha256(c.copy())
    assert h == frame_sha256(c[list(reversed(c.columns))])      # ordine dei ticker irrilevante
    c2 = c.copy()
    c2.iloc[500, 0] *= 1.0001                                    # una correzione di Yahoo
    assert frame_sha256(c2) != h
    assert frame_sha256(c.iloc[:-1]) != h                        # un giorno in meno


def test_hash_sopravvive_al_giro_su_csv(tmp_path):
    """La cache data/*.csv riletta deve dare lo stesso hash dei dati appena scaricati."""
    import pandas as pd
    _, c = synthetic()
    c.to_csv(tmp_path / "close.csv")
    back = pd.read_csv(tmp_path / "close.csv", index_col=0, parse_dates=True)
    assert frame_sha256(back) == frame_sha256(c)


def test_run_info(tmp_path):
    o, c = synthetic()
    cfg = tmp_path / "config.yaml"
    cfg.write_text("capital: 1000\n")
    info = run_info(o, c, cfg)
    json.dumps(info)                                             # deve essere serializzabile
    assert info["dati"] == data_fingerprint(o, c)
    assert info["dati"]["righe"] == len(c) and info["dati"]["dal"] == str(c.index[0].date())
    assert info["config_sha256"] == file_sha256(cfg)
    assert set(info["git"]) == {"commit", "modifiche_locali"}
    assert file_sha256(tmp_path / "manca.yaml") is None
