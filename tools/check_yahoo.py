import sys, pandas as pd, yaml, yfinance as yf
cfg = yaml.safe_load(open("config.yaml"))
u = cfg["universe"]
tickers = sys.argv[1:] or list(dict.fromkeys(u["risky"] + [u["defensive"], u["cash"], u["benchmark"]]))
raw = yf.download(tickers, start=cfg["data"]["start"], auto_adjust=True, progress=False, group_by="column")
c = raw["Close"].reindex(columns=tickers)
rows = []
for t in tickers:
    s = c[t].dropna()
    if s.empty:
        rows.append((t, "NESSUN DATO", "", 0, "", "")); continue
    r = s.pct_change().abs()
    rows.append((t, s.index[0].date(), s.index[-1].date(), len(s),
                 int(c[t].loc[s.index[0]:].isna().sum()), f"{r.max():.1%} il {r.idxmax().date()}"))
print(pd.DataFrame(rows, columns=["ticker", "primo", "ultimo", "giorni", "buchi", "max_var_giorn"]).to_string(index=False))
common = c.dropna().index
if len(common):
    ff = common[0] + pd.DateOffset(months=13)
    ts = ff + pd.DateOffset(years=cfg["walk_forward"]["train_years"])
    print(f"\nPrima data con TUTTI i ticker: {common[0].date()}")
    print(f"Inizio backtest (+13 mesi):    {ff.date()}")
    print(f"Inizio primo test walk-forward: {ts.date()}   holdout da: {cfg['holdout_start']}")
