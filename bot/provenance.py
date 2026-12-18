"""Impronta di un'esecuzione: quali dati, quale config e quale codice l'hanno prodotta.

Serve a riprodurre un risultato. Yahoo può correggere i prezzi storici, quindi due run con
lo stesso codice possono dare numeri diversi: confrontando gli hash si capisce subito se
sono cambiati i dati (sha256 diversi) o il codice (commit diverso o modifiche locali).

L'hash è calcolato su un CSV canonico (colonne in ordine alfabetico, 10 cifre significative,
date ISO): non dipende dall'ordine dei ticker nel config né dal formato del file di cache.
"""
from __future__ import annotations

import hashlib
import platform
import subprocess
from datetime import datetime
from pathlib import Path

import pandas as pd


def frame_sha256(df: pd.DataFrame) -> str:
    txt = df.sort_index(axis=1).to_csv(float_format="%.10g", date_format="%Y-%m-%d",
                                       lineterminator="\n")
    return hashlib.sha256(txt.encode("utf-8")).hexdigest()


def file_sha256(path: str | Path) -> str | None:
    p = Path(path)
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


def data_fingerprint(opens: pd.DataFrame, closes: pd.DataFrame) -> dict:
    return {"sha256_open": frame_sha256(opens), "sha256_close": frame_sha256(closes),
            "righe": int(len(closes)), "tickers": sorted(map(str, closes.columns)),
            "dal": str(closes.index[0].date()) if len(closes) else None,
            "al": str(closes.index[-1].date()) if len(closes) else None}


def git_info(cwd: str | Path = ".") -> dict:
    """Commit corrente e se ci sono modifiche non committate ai file tracciati."""
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                              timeout=10, check=True).stdout.strip()
    try:
        return {"commit": git("rev-parse", "HEAD"),
                "modifiche_locali": bool(git("status", "--porcelain", "--untracked-files=no"))}
    except (OSError, subprocess.SubprocessError):
        return {"commit": None, "modifiche_locali": None}


def run_info(opens: pd.DataFrame, closes: pd.DataFrame, config_path: str | Path) -> dict:
    return {"quando": datetime.now().isoformat(timespec="seconds"),
            "dati": data_fingerprint(opens, closes),
            "config": str(config_path), "config_sha256": file_sha256(config_path),
            "git": git_info(), "python": platform.python_version(),
            "pandas": pd.__version__}
