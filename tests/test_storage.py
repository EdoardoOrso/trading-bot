import json
import tarfile
from datetime import datetime, timedelta

import pytest

from bot.storage import atomic_write_text, backup_dir


def test_backup_e_ripristino(tmp_path):
    src = tmp_path / "paper"
    src.mkdir()
    (src / "state.json").write_text(json.dumps({"x": 1}))
    out = backup_dir(src, tmp_path / "backups")
    assert out is not None and out.exists()
    (src / "state.json").write_text("rovinato")
    with tarfile.open(out) as tar:
        tar.extractall(tmp_path / "ripristino", filter="data")
    assert json.loads((tmp_path / "ripristino" / "paper" / "state.json").read_text()) == {"x": 1}


def test_backup_rotazione(tmp_path):
    src = tmp_path / "paper"
    src.mkdir()
    (src / "state.json").write_text("{}")
    t0 = datetime(2026, 12, 18, 18, 0, 0)
    made = [backup_dir(src, tmp_path / "b", keep=3, now=t0 + timedelta(days=i)) for i in range(5)]
    left = sorted((tmp_path / "b").glob("paper-*.tar.gz"))
    assert left == made[-3:]                                     # tiene i 3 più recenti
    assert not list((tmp_path / "b").glob("*.tmp"))


def test_backup_niente_da_salvare(tmp_path):
    assert backup_dir(tmp_path / "non_esiste", tmp_path / "b") is None
    (tmp_path / "vuota").mkdir()
    assert backup_dir(tmp_path / "vuota", tmp_path / "b") is None
    with pytest.raises(ValueError):
        backup_dir(tmp_path / "vuota", tmp_path / "b", keep=0)


def test_scrittura_atomica(tmp_path):
    f = tmp_path / "state.json"
    atomic_write_text(f, "uno")
    atomic_write_text(f, "due")
    assert f.read_text() == "due"
    assert [p.name for p in tmp_path.iterdir()] == ["state.json"]
