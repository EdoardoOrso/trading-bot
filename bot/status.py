"""Stato del bot in SOLA LETTURA, per l'app desktop (bot/gui.py) o per il terminale.

Legge i file che il bot scrive già e non ne modifica nessuno:
  - config.yaml           porta, allow_live, limiti di rischio
  - state.json, KILL      stato di bot/live.py (ultimo ribilanciamento, massimo equity, kill-switch)
  - logs/bot.log          ultimo segnale, ultima equity letta dal broker, ultime righe
  - logs/orders.csv       ordini inviati (solo con --execute)
  - paper/state.json      paper trading simulato (riusa dashboard.paper_payload)
  - report*/meta.json     backtest per scenario (riusa dashboard.scenario_payload)

Niente qui usa ib_async o Qt e niente si collega al broker: le posizioni reali su IBKR
non sono salvate su file da live.py, quindi qui non ci sono.

Ogni sezione è letta per conto suo: un file mancante dà None, un file rovinato dà
{"errore": ...} solo per quella sezione, senza bloccare il resto.

  python -m bot.status            # riepilogo a terminale
"""
from __future__ import annotations

import ast
import csv
import json
import re
from datetime import datetime
from pathlib import Path

import yaml

from .live import PAPER_PORTS  # stessa definizione di porta paper del bot


ORDER_FIELDS = ("quando", "simbolo", "lato", "qty", "limite", "stato", "eseguite")
_TS = r"^(?P<ts>\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d) "
RE_SIGNAL = re.compile(_TS + r"Segnale al (?P<date>\d{4}-\d\d-\d\d): (?P<w>\{.*\})\s*$")
RE_EQUITY = re.compile(_TS + r"Equity (?P<eq>[\d.]+) (?P<cur>\w+) \| massimo (?P<peak>[\d.]+)"
                             r" \| drawdown (?P<dd>-?[\d.]+)%")
RE_WEIGHT = re.compile(r"'([^']+)':\s*(?:np\.float64\()?(-?[\d.eE+-]+)")


def tail_lines(path: str | Path, n: int = 200, block: int = 8192) -> list[str]:
    """Ultime n righe di un file di testo, leggendo dalla fine (il log può crescere molto)."""
    p = Path(path)
    if not p.exists() or n <= 0:
        return []
    with open(p, "rb") as f:
        f.seek(0, 2)
        pos, data = f.tell(), b""
        while pos > 0 and data.count(b"\n") <= n:
            step = min(block, pos)
            pos -= step
            f.seek(pos)
            data = f.read(step) + data
    lines = data.decode("utf-8", errors="replace").splitlines()
    return lines[-n:]


def _weights(txt: str) -> dict[str, float]:
    try:
        w = ast.literal_eval(txt)            # literal_eval: valuta solo letterali, mai codice
        return {str(k): float(v) for k, v in w.items()}
    except (ValueError, SyntaxError, AttributeError, TypeError):
        return {t: float(v) for t, v in RE_WEIGHT.findall(txt)}


def last_signal(lines: list[str]) -> dict | None:
    """Ultimo 'Segnale al ...' scritto da live.py nel log."""
    for line in reversed(lines):
        m = RE_SIGNAL.match(line)
        if m:
            return {"scritto": m["ts"], "data": m["date"], "pesi": _weights(m["w"])}
    return None


def last_equity(lines: list[str]) -> dict | None:
    """Ultima equity letta dal broker ('Equity ... | massimo ... | drawdown ...%')."""
    for line in reversed(lines):
        m = RE_EQUITY.match(line)
        if m:
            return {"scritto": m["ts"], "equity": float(m["eq"]), "valuta": m["cur"],
                    "massimo": float(m["peak"]), "drawdown_pct": float(m["dd"])}
    return None


def equity_history(path: str | Path) -> list[dict]:
    """Tutte le equity lette dal broker nel log, in ordine: una riga per esecuzione di live.py."""
    p = Path(path)
    if not p.exists():
        return []
    out = []
    with open(p, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = RE_EQUITY.match(line)
            if m:
                out.append({"quando": m["ts"], "equity": float(m["eq"]),
                            "drawdown_pct": float(m["dd"])})
    return out


def drawdown(values: list[float]) -> list[float]:
    """Drawdown in % dal massimo precedente (0 = sul massimo, -10 = 10% sotto)."""
    out, peak = [], None
    for v in values:
        peak = v if peak is None else max(peak, v)
        out.append(round((v / peak - 1) * 100, 2) if peak else 0.0)
    return out


def read_orders(path: str | Path, n: int = 50) -> list[dict]:
    """Ultimi n ordini di logs/orders.csv (senza intestazione, scritto da live.py), dal più recente."""
    rows = []
    for r in csv.reader(tail_lines(path, n)):
        if len(r) != len(ORDER_FIELDS):
            continue
        d = dict(zip(ORDER_FIELDS, r))
        try:
            d["qty"], d["limite"], d["eseguite"] = int(d["qty"]), float(d["limite"]), float(d["eseguite"])
        except ValueError:
            pass                                  # riga anomala: la mostro com'è
        rows.append(d)
    return rows[::-1]


def broker_mode(cfg: dict) -> dict:
    b = cfg.get("broker", {})
    port = b.get("port")
    paper = port in PAPER_PORTS
    allow = bool(b.get("allow_live", False))
    return {"porta": port, "paper": paper, "allow_live": allow,
            # stessa regola di live.run: porta non paper e allow_live=false -> il bot si rifiuta
            "live_bloccato": (not paper) and not allow,
            "rischio": cfg.get("risk", {})}


def live_state(root: Path) -> dict:
    f, k = root / "state.json", root / "KILL"
    st = json.loads(f.read_text()) if f.exists() else None
    return {"state": st,
            "kill": k.exists(),
            "kill_testo": k.read_text(errors="replace").strip() if k.exists() else None,
            "kill_dal": (datetime.fromtimestamp(k.stat().st_mtime).isoformat(timespec="seconds")
                         if k.exists() else None)}


def reports(root: Path) -> list[dict]:
    from .dashboard import scenario_payload   # import qui: pandas serve solo per questa sezione

    out = []
    for d in sorted(p for p in root.glob("report*") if p.is_dir()):
        meta_f = d / "meta.json"
        meta = json.loads(meta_f.read_text()) if meta_f.exists() else {}
        ese = meta.get("esecuzione", {})
        r = {"id": d.name, "config": meta.get("config"), "capitale": meta.get("capitale"),
             "quando": ese.get("quando"), "commit": (ese.get("git") or {}).get("commit"),
             "modifiche_locali": (ese.get("git") or {}).get("modifiche_locali"),
             "sha256_close": (ese.get("dati") or {}).get("sha256_close")}
        if (d / "equity_wf.csv").exists():
            try:
                p = scenario_payload(d)
                r.update(cagr_strategia=p["wf"]["m_strategia"].get("CAGR"),
                         cagr_buyhold=p["wf"]["m_buyhold"].get("CAGR"),
                         dd_strategia=p["wf"]["m_strategia"].get("max_drawdown"),
                         dd_buyhold=p["wf"]["m_buyhold"].get("max_drawdown"),
                         commissioni=p["wf"]["commissioni"],
                         superato=p["verdetto"]["passed"],
                         criterio=p["verdetto"]["criterio"],
                         serie={k: p["wf"][k] for k in ("date", "strategia", "buyhold",
                                                        "dd_strategia", "dd_buyhold")})
            except Exception as e:  # noqa: BLE001
                r["errore"] = f"{type(e).__name__}: {e}"
        out.append(r)
    return out


def paper(root: Path, paper_dir: str = "paper") -> dict | None:
    from .dashboard import paper_payload

    return paper_payload(root / paper_dir)


def _section(fn, *args):
    try:
        return fn(*args)
    except Exception as e:  # noqa: BLE001
        return {"errore": f"{type(e).__name__}: {e}"}


def snapshot(root: str | Path = ".", config: str = "config.yaml", log_lines: int = 200) -> dict:
    """Tutto lo stato leggibile in un dict. Non scrive nulla su disco."""
    root = Path(root)
    log = tail_lines(root / "logs" / "bot.log", max(log_lines, 2000))
    cfg_f = root / config

    def _mode():
        return broker_mode(yaml.safe_load(cfg_f.read_text()) or {}) if cfg_f.exists() else None

    return {"letto": datetime.now().isoformat(timespec="seconds"), "root": str(root.resolve()),
            "config": config,
            "broker": _section(_mode),
            "live": _section(live_state, root),
            "segnale": last_signal(log),
            "equity": last_equity(log),
            "storico_equity": _section(equity_history, root / "logs" / "bot.log"),
            "log": log[-log_lines:],
            "ordini": _section(read_orders, root / "logs" / "orders.csv"),
            "paper": _section(paper, root),
            "report": _section(reports, root)}


def _print(s: dict) -> None:
    b, lv = s["broker"], s["live"]
    if b and "errore" not in b:
        print(f"Broker: porta {b['porta']} ({'paper' if b['paper'] else 'LIVE'}), "
              f"allow_live={b['allow_live']}")
    if lv and "errore" not in lv:
        print("KILL: " + (f"PRESENTE dal {lv['kill_dal']} ({lv['kill_testo']})" if lv["kill"] else "no"))
        print(f"state.json: {lv['state']}")
    print(f"Ultimo segnale: {s['segnale']}")
    print(f"Ultima equity: {s['equity']}")
    o = s["ordini"]
    print(f"Ordini registrati (ultimi): {len(o) if isinstance(o, list) else o}")
    p = s["paper"]
    if p and "errore" not in p:
        print(f"Paper: dal {p['start']}, ultimo giorno {p['last_date']}, "
              f"strategia {p['r_strategia']['equity']} vs buy&hold {p['r_buyhold']['equity']}")
    else:
        print(f"Paper: {p}")
    for r in s["report"] if isinstance(s["report"], list) else []:
        print(f"Report {r['id']}: {r}")


if __name__ == "__main__":
    _print(snapshot())
