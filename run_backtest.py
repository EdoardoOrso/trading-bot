"""Backtest + walk-forward contro il buy & hold.

  python run_backtest.py              # backtest e walk-forward fino a holdout_start
  python run_backtest.py --refresh    # riscarica i dati
  python run_backtest.py --holdout    # test finale sul periodo tenuto da parte (USALO UNA VOLTA)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
import yaml

from bot.backtest import Costs, run_backtest
from bot.data import load_prices
from bot.metrics import compare
from bot.provenance import run_info
from bot.strategy import buy_and_hold, dual_momentum
from bot.walkforward import walk_forward


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--holdout", action="store_true")
    ap.add_argument("--out", default="report", help="cartella dei risultati")
    a = ap.parse_args()

    cfg = yaml.safe_load(open(a.config))
    u = cfg["universe"]
    tickers = list(dict.fromkeys(u["risky"] + [u["defensive"], u["cash"], u["benchmark"]]))
    opens, closes = load_prices(tickers, cfg["data"]["start"], cfg["data"]["cache_dir"], a.refresh)
    info = run_info(opens, closes, a.config)
    costs = Costs(**cfg["costs"])
    cash = cfg["capital"]
    base = {"risky": u["risky"], "defensive": u["defensive"], "cash": u["cash"]}
    bench = {"ticker": u["benchmark"]}
    holdout = pd.Timestamp(cfg["holdout_start"])
    out = Path(a.out)
    out.mkdir(exist_ok=True)

    # Il primo anno con tutti gli ETF disponibili + 12 mesi di storico per il segnale
    first_full = closes.dropna().index[0] + pd.DateOffset(months=13)

    if a.holdout:
        print("ATTENZIONE: il test sul holdout vale solo se lo guardi UNA volta, "
              "a strategia già decisa. Se poi modifichi la strategia, non è più out-of-sample.")
        _, ch = walk_forward(opens, closes, dual_momentum, base, cfg["walk_forward"]["grid"],
                             first_full, holdout, cfg["walk_forward"]["train_years"],
                             cfg["walk_forward"]["test_years"], cash, costs)
        last = {k: ch.iloc[-1][k] for k in cfg["walk_forward"]["grid"]}
        last = {k: int(v) for k, v in last.items()}
        s = run_backtest(opens, closes, dual_momentum, {**base, **last}, cash, costs, holdout)
        b = run_backtest(opens, closes, buy_and_hold, bench, cash, costs, holdout, once=True)
        tab = compare({f"strategia {last}": s.equity, "buy&hold": b.equity})
        print(tab.to_string())
        return

    # 1) Parametri fissi (attenzione: scelti "a occhio", quindi ottimisti)
    s = run_backtest(opens, closes, dual_momentum, {**base, **cfg["strategy"]},
                     cash, costs, first_full, holdout - pd.Timedelta(days=1))
    b = run_backtest(opens, closes, buy_and_hold, bench, cash, costs,
                     first_full, holdout - pd.Timedelta(days=1), once=True)

    # 2) Walk-forward (stima più onesta)
    wf_eq, wf_ch = walk_forward(opens, closes, dual_momentum, base, cfg["walk_forward"]["grid"],
                                first_full, holdout, cfg["walk_forward"]["train_years"],
                                cfg["walk_forward"]["test_years"], cash, costs)
    b_wf = run_backtest(opens, closes, buy_and_hold, bench, cash, costs,
                        wf_eq.index[0], wf_eq.index[-1], once=True)

    t1 = compare({"strategia (param. fissi)": s.equity, "buy&hold": b.equity})
    t2 = compare({"strategia walk-forward": wf_eq, "buy&hold stesso periodo": b_wf.equity})
    print("\n== Parametri fissi ==\n", t1.to_string())
    print(f"Operazioni: {len(s.trades)}  Commissioni totali: {s.total_fees:.2f} EUR")
    print("\n== Walk-forward (out-of-sample) ==\n", t2.to_string())
    print("\nParametri scelti per finestra:\n", wf_ch.to_string(index=False))

    s.trades.to_csv(out / "trades.csv", index=False)
    pd.DataFrame({"strategia_wf": wf_eq, "buyhold_wf": b_wf.equity}).to_csv(out / "equity_wf.csv")
    pd.DataFrame({"strategia_fissi": s.equity, "buyhold_fissi": b.equity}).to_csv(out / "equity_fissi.csv")
    wf_ch.to_csv(out / "wf_params.csv", index=False)
    (out / "meta.json").write_text(json.dumps({"capitale": cash, "costi": cfg["costs"],
                                               "config": a.config, "esecuzione": info}, indent=1))
    with open(out / "report.md", "w") as f:
        f.write("# Report backtest\n\n## Parametri fissi\n\n" + t1.to_markdown() +
                f"\n\nOperazioni: {len(s.trades)} — commissioni: {s.total_fees:.2f} EUR\n\n"
                "## Walk-forward\n\n" + t2.to_markdown() + "\n\n" + wf_ch.to_markdown(index=False) + "\n"
                "\n## Riproducibilità\n\n"
                f"- dati: {info['dati']['dal']} → {info['dati']['al']}, {info['dati']['righe']} giorni\n"
                f"- sha256 close: `{info['dati']['sha256_close']}`\n"
                f"- sha256 open: `{info['dati']['sha256_open']}`\n"
                f"- config: `{a.config}` sha256 `{info['config_sha256']}`\n"
                f"- commit: `{info['git']['commit']}` modifiche locali: {info['git']['modifiche_locali']}\n"
                f"- Python {info['python']}, pandas {info['pandas']}\n")

    try:
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(10, 5))
        wf_eq.plot(ax=ax, label="strategia walk-forward")
        b_wf.equity.plot(ax=ax, label="buy & hold")
        ax.set_ylabel("EUR")
        ax.set_title("Out-of-sample: strategia vs buy & hold (al netto dei costi)")
        ax.legend()
        fig.tight_layout()
        fig.savefig(out / "equity.png", dpi=120)
    except ImportError:
        pass
    from bot.dashboard import build_all
    print(f"\nDati: sha256 close {info['dati']['sha256_close'][:12]}  "
          f"commit {(info['git']['commit'] or '-')[:7]}"
          f"{' + modifiche locali' if info['git']['modifiche_locali'] else ''}")
    print(f"Report salvato in {out}/  (dashboard: {build_all()})")


if __name__ == "__main__":
    main()
