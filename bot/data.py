"""Download e cache dei prezzi giornalieri (adjusted) da Yahoo Finance."""
from __future__ import annotations

from pathlib import Path

import pandas as pd


def load_prices(tickers: list[str], start: str, cache_dir: str = "data",
                refresh: bool = False) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Ritorna (opens, closes) con index = date di borsa, colonne = ticker."""
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    f_open, f_close = cache / "open.csv", cache / "close.csv"

    if not refresh and f_open.exists() and f_close.exists():
        opens = pd.read_csv(f_open, index_col=0, parse_dates=True)
        closes = pd.read_csv(f_close, index_col=0, parse_dates=True)
        if set(tickers) <= set(closes.columns):
            return opens[tickers], closes[tickers]

    import yfinance as yf  # import qui: i test non ne hanno bisogno

    raw = yf.download(tickers, start=start, auto_adjust=True,
                      progress=False, group_by="column")
    if raw.empty:
        raise RuntimeError("Nessun dato scaricato: controlla ticker e connessione.")
    opens = raw["Open"].reindex(columns=tickers)
    closes = raw["Close"].reindex(columns=tickers)
    keep = closes.notna().any(axis=1)
    opens, closes = opens[keep], closes[keep]
    opens.index = pd.to_datetime(opens.index).tz_localize(None)
    closes.index = pd.to_datetime(closes.index).tz_localize(None)

    missing = [t for t in tickers if closes[t].isna().all()]
    if missing:
        raise RuntimeError(f"Ticker senza dati: {missing}")

    opens.to_csv(f_open)
    closes.to_csv(f_close)
    return opens, closes


def drop_incomplete_today(df: pd.DataFrame) -> pd.DataFrame:
    """Rimuove la barra di oggi (incompleta) prima di calcolare un segnale live."""
    today = pd.Timestamp.today().normalize()
    return df[df.index < today]
