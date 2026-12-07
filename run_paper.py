"""Paper trading SIMULATO in locale: nessun broker, nessun ordine vero.

  python run_paper.py --config config_100k.yaml           # aggiorna la simulazione e mostra lo stato
  python run_paper.py --config config_100k.yaml --reset   # cancella lo stato e riparte da domani

Si può lanciare quando si vuole: recupera da solo tutti i giorni mancanti.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
import yaml

from bot.backtest import Costs
from bot.dashboard import build_all
from bot.data import drop_incomplete_today, load_prices
from bot.metrics import metrics
from bot.paper import new_state, step


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--dir", default="paper")
    ap.add_argument("--reset", action="store_true")
    a = ap.parse_args()

    cfg = yaml.safe_load(open(a.config))
    u = cfg["universe"]
    out = Path(a.dir)
    out.mkdir(exist_ok=True)
    f_state = out / "state.json"

    if a.reset or not f_state.exists():
        start = pd.Timestamp.today().normalize() + pd.Timedelta(days=1)
        params = {"risky": u["risky"], "defensive": u["defensive"], "cash": u["cash"],
                  **cfg["strategy"]}
        state = new_state(cfg["capital"], start, params, u["benchmark"])
        state["config"] = a.config
        print(f"Nuova simulazione: {cfg['capital']:,.0f} EUR, parte dal {state['start']}, "
              f"parametri {cfg['strategy']}")
    else:
        state = json.loads(f_state.read_text())

    tickers = list(dict.fromkeys(u["risky"] + [u["defensive"], u["cash"], u["benchmark"]]))
    opens, closes = load_prices(tickers, cfg["data"]["start"], cfg["data"]["cache_dir"], refresh=True)
    closes = drop_incomplete_today(closes)
    opens = opens.loc[closes.index]
    n = step(state, opens, closes, Costs(**cfg["costs"]))
    f_state.write_text(json.dumps(state, indent=1))

    h = pd.DataFrame(state["history"], columns=["data", "strategia", "buyhold"])
    h.to_csv(out / "equity.csv", index=False)
    pd.DataFrame(state["trades"]).to_csv(out / "trades.csv", index=False)

    print(f"Giorni elaborati ora: {n}   ultimo giorno: {state['last_date'] or '-'}")
    print(f"Dashboard aggiornata: {build_all(paper_dir=a.dir)}")
    if h.empty:
        print(f"Nessun giorno di borsa completo dal {state['start']}: rilancia domani sera.")
        return
    h.index = pd.to_datetime(h["data"])
    cap = state["capital"]
    for name in ("strategia", "buyhold"):
        acc, eq = state["accounts"][name], h[name]
        dd = metrics(pd.concat([pd.Series([cap], index=[h.index[0] - pd.Timedelta(days=1)]), eq]))
        print(f"\n{name:10} equity {eq.iloc[-1]:>12,.2f} EUR  ({(eq.iloc[-1] / cap - 1) * 100:+.2f}%)"
              f"  max drawdown {dd['max_drawdown']:.2f}%  commissioni {acc['fees']:.2f} EUR")
        print(f"{'':10} liquidità {acc['cash']:,.2f}  posizioni {acc['shares']}")
    if state["trades"]:
        print("\nUltime operazioni:")
        print(pd.DataFrame(state["trades"]).tail(6).to_string(index=False))
    mesi = len({d[:7] for d in h["data"]})
    print(f"\nMesi simulati: {mesi}. Con un ribilanciamento al mese servono ANNI prima che "
          "il confronto dica qualcosa: non trarre conclusioni dalle prime settimane.")


if __name__ == "__main__":
    main()
