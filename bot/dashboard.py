"""Dashboard HTML statica: backtest (uno per scenario) e paper trading simulato.

Legge le cartelle report*/ scritte da run_backtest.py e paper/state.json scritto da
run_paper.py, e genera dashboard.html nella cartella del progetto: un solo file,
nessuna dipendenza esterna, si apre col browser anche offline. Si rigenera da sola
alla fine di run_backtest.py e di run_paper.py.

  python -m bot.dashboard            # rigenera dashboard.html a mano

Mostra solo dati reali. Il verdetto usa il criterio scritto nel README PRIMA di
vedere i risultati: se lo cambi, cambialo anche qui e annotalo.
"""
from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

import pandas as pd

from .metrics import metrics

# Criterio di successo (README, fissato il 2026-12-07 prima del primo backtest)
MAX_CAGR_GAP = 1.0      # punti di CAGR che si accettano in meno...
MIN_DD_BETTER = 10.0    # ...solo se il max drawdown è migliore di almeno tanti punti


def verdict(m_strat: dict, m_bh: dict) -> dict:
    gap = m_bh["CAGR"] - m_strat["CAGR"]
    dd_better = m_strat["max_drawdown"] - m_bh["max_drawdown"]  # valori negativi in %
    passed = gap <= 0 or (gap <= MAX_CAGR_GAP and dd_better >= MIN_DD_BETTER)
    return {"passed": bool(passed), "cagr_gap": round(gap, 2), "dd_better": round(dd_better, 2),
            "criterio": (f"CAGR >= buy&hold, oppure al massimo {MAX_CAGR_GAP:g} punto sotto "
                         f"con max drawdown migliore di almeno {MIN_DD_BETTER:g} punti")}


def _clean(v):
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if hasattr(v, "item"):          # numpy scalari
        return _clean(v.item())
    if hasattr(v, "isoformat"):
        return v.isoformat()[:10]
    return v


def _m(eq: pd.Series) -> dict:
    return {k: _clean(v) for k, v in metrics(eq).items()}


def _annual(eq: pd.DataFrame) -> list[dict]:
    """Rendimento per anno solare (il primo e l'ultimo anno sono parziali)."""
    last = eq.groupby(eq.index.year).last()
    first = eq.iloc[0]
    prev = pd.concat([first.to_frame().T, last.iloc[:-1]])
    prev.index = last.index
    r = (last / prev.values - 1) * 100
    return [{"anno": int(y), **{c: round(float(r.loc[y, c]), 2) for c in r.columns}}
            for y in r.index]


def build_payload(report: Path, costs: dict | None = None) -> dict:
    wf = pd.read_csv(report / "equity_wf.csv", index_col=0, parse_dates=True).dropna()
    fx = pd.read_csv(report / "equity_fissi.csv", index_col=0, parse_dates=True).dropna()
    params = pd.read_csv(report / "wf_params.csv")
    trades = pd.read_csv(report / "trades.csv", parse_dates=["date"])

    s, b = wf["strategia_wf"], wf["buyhold_wf"]
    m_s, m_b = _m(s), _m(b)
    dd = (wf / wf.cummax() - 1) * 100

    years = range(fx.index[0].year, fx.index[-1].year + 1)  # anche gli anni senza operazioni
    fees_year = (trades.groupby(trades["date"].dt.year)["fee"].sum().round(2)
                 .reindex(years, fill_value=0.0))
    tail = trades.tail(40).iloc[::-1]

    return {
        "generato": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "capitale": round(float(wf["strategia_wf"].iloc[0]), 2),
        "costi": costs,
        "verdetto": verdict(m_s, m_b),
        "wf": {
            "date": [d.strftime("%Y-%m-%d") for d in wf.index],
            "strategia": s.round(2).tolist(), "buyhold": b.round(2).tolist(),
            "dd_strategia": dd["strategia_wf"].round(2).tolist(),
            "dd_buyhold": dd["buyhold_wf"].round(2).tolist(),
            "m_strategia": m_s, "m_buyhold": m_b,
            "commissioni": round(float(params["commissioni_test"].sum()), 2),
            "annuale": _annual(wf.rename(columns={"strategia_wf": "strategia",
                                                  "buyhold_wf": "buyhold"})),
        },
        "fissi": {
            "m_strategia": _m(fx["strategia_fissi"]), "m_buyhold": _m(fx["buyhold_fissi"]),
            "operazioni": int(len(trades)), "commissioni": round(float(trades["fee"].sum()), 2),
            "commissioni_anno": [{"anno": int(y), "eur": float(v)} for y, v in fees_year.items()],
        },
        "finestre": [{k: _clean(v) for k, v in r.items()} for r in params.to_dict("records")],
        "operazioni": [{"data": r.date.strftime("%Y-%m-%d"), "ticker": r.ticker, "qty": int(r.qty),
                        "prezzo": round(float(r.price), 3), "fee": round(float(r.fee), 2)}
                       for r in tail.itertuples()],
    }


def _eur(v: float) -> str:
    return f"{v:,.0f}".replace(",", ".") + " €"


def scenario_payload(report: Path) -> dict:
    meta_f = report / "meta.json"
    meta = json.loads(meta_f.read_text()) if meta_f.exists() else {}
    p = build_payload(report, meta.get("costi"))
    p["config"] = meta.get("config")
    p["id"] = report.name
    p["nome"] = "Backtest " + _eur(p["capitale"])
    return p


def paper_payload(paper_dir: Path) -> dict | None:
    f = paper_dir / "state.json"
    if not f.exists():
        return None
    st = json.loads(f.read_text())
    h = pd.DataFrame(st["history"], columns=["data", "strategia", "buyhold"])
    cap = st["capital"]
    px = st.get("last_px", {})
    out = {"start": st["start"], "last_date": st["last_date"], "capitale": cap,
           "config": st.get("config"), "bench": st["bench"],
           "params": {k: st["params"][k] for k in ("lookback_months", "top_n") if k in st["params"]},
           "date": h["data"].tolist(), "strategia": h["strategia"].tolist(),
           "buyhold": h["buyhold"].tolist(), "mesi": len({d[:7] for d in h["data"]}),
           "operazioni": st["trades"][-40:][::-1], "posizioni": []}
    for name in ("strategia", "buyhold"):
        acc = st["accounts"][name]
        eq = pd.concat([pd.Series([cap]), h[name]]) if len(h) else pd.Series([cap])
        last = float(eq.iloc[-1])
        out["r_" + name] = {"equity": round(last, 2), "rend": round((last / cap - 1) * 100, 2),
                            "max_dd": round(float((eq / eq.cummax() - 1).min() * 100), 2),
                            "fees": round(acc["fees"], 2), "cash": round(acc["cash"], 2)}
        for t, q in sorted(acc["shares"].items()):
            p = float(px.get(t, float("nan")))
            out["posizioni"].append({"conto": name, "ticker": t, "qty": q, "prezzo": _clean(p),
                                     "valore": _clean(round(q * p, 2)),
                                     "peso": _clean(round(q * p / last * 100, 1))})
    return out


def build_all(root: str | Path = ".", paper_dir: str = "paper",
              out_name: str = "dashboard.html") -> Path:
    root = Path(root)
    dirs = sorted(d for d in root.glob("report*") if (d / "equity_wf.csv").exists())
    scen = sorted((scenario_payload(d) for d in dirs), key=lambda x: x["capitale"])
    payload = {"generato": datetime.now().strftime("%Y-%m-%d %H:%M"), "scenari": scen,
               "paper": paper_payload(root / paper_dir)}
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    html = TEMPLATE.replace("__DATA__", data.replace("</", "<\\/"))
    out = root / out_name
    out.write_text(html, encoding="utf-8")
    return out


TEMPLATE = r"""<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>trading-bot · dashboard backtest</title>
<style>
.viz-root{
  color-scheme:dark;
  --bg:#0f0f0f; --surface-1:#191919; --surface-2:#222; --line:#2e2e2e; --grid:#2a2a2a;
  --text-primary:#efefef; --text-secondary:#9c9c9c; --text-muted:#6f6f6f;
  --series-1:#338ced; --series-2:#e76624;
  --good:#0aac23; --critical:#dc3c3d;
}
@media (prefers-color-scheme: light){
  .viz-root{
    color-scheme:light;
    --bg:#f4f4f4; --surface-1:#ffffff; --surface-2:#f7f7f7; --line:#e2e2e2; --grid:#ececec;
    --text-primary:#191919; --text-secondary:#666; --text-muted:#8a8a8a;
    --series-1:#257de0; --series-2:#f47230;
  }
}
*{box-sizing:border-box}
body{margin:0}
.viz-root{background:var(--bg);color:var(--text-primary);min-height:100vh;
  font:13px/1.45 ui-monospace,"JetBrains Mono","Fira Code",Menlo,Consolas,monospace;padding:16px}
.wrap{max-width:1320px;margin:0 auto;display:grid;gap:12px}
header{display:flex;flex-wrap:wrap;align-items:center;gap:12px 24px;justify-content:space-between}
h1{font-size:15px;margin:0;letter-spacing:.04em;text-transform:uppercase}
h1 small{color:var(--text-secondary);font-weight:400;text-transform:none;letter-spacing:0;margin-left:8px}
h2{font-size:11px;margin:0 0 10px;color:var(--text-secondary);text-transform:uppercase;letter-spacing:.08em;font-weight:600}
.meta{color:var(--text-secondary);font-size:12px}
.panel{background:var(--surface-1);border:1px solid var(--line);border-radius:6px;padding:14px}
.verdict{display:flex;gap:14px;align-items:center;border-left:4px solid var(--c)}
.verdict .badge{font-weight:700;font-size:14px;color:var(--c);white-space:nowrap}
.verdict p{margin:0;color:var(--text-secondary)}
.verdict b{color:var(--text-primary)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.kpi .label{color:var(--text-secondary);font-size:11px;text-transform:uppercase;letter-spacing:.06em}
.kpi .row{display:flex;justify-content:space-between;align-items:baseline;margin-top:6px}
.kpi .v{font-size:20px;font-variant-numeric:tabular-nums}
.kpi .v.small{font-size:14px;color:var(--text-secondary)}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:baseline}
.grid2{display:grid;grid-template-columns:2fr 1fr;gap:12px}
.grid2b{display:grid;grid-template-columns:1fr 1fr;gap:12px}
@media (max-width:900px){.grid2,.grid2b{grid-template-columns:1fr}}
.legend{display:flex;gap:16px;color:var(--text-secondary);font-size:12px;margin-bottom:6px}
.chart{position:relative;width:100%}
.chart svg{display:block;width:100%;overflow:visible}
.tip{position:absolute;pointer-events:none;background:var(--surface-2);border:1px solid var(--line);
  border-radius:4px;padding:6px 8px;font-size:12px;white-space:nowrap;display:none;z-index:2;
  box-shadow:0 2px 8px rgba(0,0,0,.35)}
.tip .d{color:var(--text-secondary);margin-bottom:2px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{padding:5px 8px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}
th{color:var(--text-secondary);font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.05em}
th:first-child,td:first-child{text-align:left}
.scroll{max-height:320px;overflow:auto}
.buy{color:var(--text-primary)} .sell{color:var(--text-secondary)}
.note{color:var(--text-secondary);font-size:12px;margin:0;padding-left:18px}
.note li{margin:3px 0}
details summary{cursor:pointer;color:var(--text-secondary);font-size:12px;margin-top:8px}
.tabs{display:flex;gap:4px;flex-wrap:wrap;border-bottom:1px solid var(--line)}
.tabs button{font:inherit;font-size:12px;color:var(--text-secondary);background:none;border:1px solid transparent;
  border-bottom:none;border-radius:6px 6px 0 0;padding:8px 14px;cursor:pointer;margin-bottom:-1px}
.tabs button[aria-selected="true"]{color:var(--text-primary);background:var(--surface-1);border-color:var(--line)}
.tabs button:hover{color:var(--text-primary)}
.meta.sub{padding:2px 0}
code{background:var(--surface-2);padding:1px 4px;border-radius:3px}
</style>
</head>
<body>
<div class="viz-root">
<div class="wrap" id="app"></div>
</div>
<script>
const ALL = __DATA__;
const $ = (h) => { const t = document.createElement('template'); t.innerHTML = h.trim(); return t.content.firstChild; };
const nf = (v, d=2) => v == null ? '–' : v.toLocaleString('it-IT', {minimumFractionDigits:d, maximumFractionDigits:d});
const pct = (v, d=2) => v == null ? '–' : (v > 0 ? '+' : '') + nf(v, d) + '%';
const eur = (v, d=0) => v == null ? '–' : nf(v, d) + ' €';
const S1 = 'var(--series-1)', S2 = 'var(--series-2)';
function lineChart(el, dates, series, opt) {
  const H = opt.height || 280, M = {t: 10, r: 86, b: 24, l: 56};
  const tip = $(`<div class="tip"></div>`); el.append(tip);
  const xs = dates.map(d => new Date(d).getTime());
  function draw() {
    if (!el.isConnected || el.clientWidth < 50) return;
    el.querySelector('svg')?.remove();
    const Wd = el.clientWidth, iw = Wd - M.l - M.r, ih = H - M.t - M.b;
    let lo = Math.min(...series.flatMap(s => s.v)), hi = Math.max(...series.flatMap(s => s.v));
    if (opt.zeroTop) hi = 0;
    const pad = (hi - lo) * 0.06 || 1; lo -= pad; if (!opt.zeroTop) hi += pad;
    const x0 = xs[0], x1 = xs[xs.length - 1];
    const X = t => M.l + (t - x0) / (x1 - x0) * iw, Y = v => M.t + (hi - v) / (hi - lo) * ih;
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', `0 0 ${Wd} ${H}`); svg.setAttribute('height', H);
    svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', opt.label);
    let g = '';
    const step = niceStep((hi - lo) / 4);
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) {
      g += `<line x1="${M.l}" x2="${M.l + iw}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--grid)" stroke-width="1"/>
            <text x="${M.l - 8}" y="${Y(v) + 4}" text-anchor="end" fill="var(--text-muted)" font-size="11">${opt.fmt(v)}</text>`;
    }
    const y0 = new Date(dates[0]).getFullYear(), y1 = new Date(dates[dates.length - 1]).getFullYear();
    for (let y = y0 + 1; y <= y1; y++) {
      const t = new Date(`${y}-01-01`).getTime(); if (t < x0 || t > x1) continue;
      g += `<text x="${X(t)}" y="${H - 6}" text-anchor="middle" fill="var(--text-muted)" font-size="11">${y}</text>`;
    }
    if (opt.ref != null) g += `<line x1="${M.l}" x2="${M.l + iw}" y1="${Y(opt.ref)}" y2="${Y(opt.ref)}" stroke="var(--text-muted)" stroke-dasharray="3 3"/>`;
    series.forEach(s => {
      const d = s.v.map((v, i) => `${i ? 'L' : 'M'}${X(xs[i]).toFixed(1)},${Y(v).toFixed(1)}`).join('');
      g += `<path d="${d}" fill="none" stroke="${s.c}" stroke-width="2" stroke-linejoin="round"/>`;
    });
    // etichette dirette a fine linea, separate se troppo vicine
    const ends = series.map(s => ({s, y: Y(s.v[s.v.length - 1])})).sort((a, b) => a.y - b.y);
    for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 14) ends[i].y = ends[i - 1].y + 14;
    ends.forEach(e => g += `<text x="${M.l + iw + 8}" y="${e.y + 4}" fill="var(--text-primary)" font-size="11">${e.s.short} ${opt.fmt(e.s.v[e.s.v.length - 1])}</text>`);
    g += `<line class="xh" y1="${M.t}" y2="${M.t + ih}" stroke="var(--text-secondary)" stroke-width="1" visibility="hidden"/>`;
    series.forEach((s, j) => g += `<circle class="dot${j}" r="4" fill="${s.c}" stroke="var(--surface-1)" stroke-width="2" visibility="hidden"/>`);
    g += `<rect x="${M.l}" y="${M.t}" width="${iw}" height="${ih}" fill="transparent"/>`;
    svg.innerHTML = g; el.prepend(svg);
    const xh = svg.querySelector('.xh');
    svg.addEventListener('mousemove', ev => {
      const r = svg.getBoundingClientRect(), px = (ev.clientX - r.left) * Wd / r.width;
      const t = x0 + (px - M.l) / iw * (x1 - x0);
      let i = bisect(xs, t); if (i < 0 || i >= xs.length) return;
      const cx = X(xs[i]);
      xh.setAttribute('x1', cx); xh.setAttribute('x2', cx); xh.setAttribute('visibility', 'visible');
      series.forEach((s, j) => { const c = svg.querySelector('.dot' + j);
        c.setAttribute('cx', cx); c.setAttribute('cy', Y(s.v[i])); c.setAttribute('visibility', 'visible'); });
      tip.innerHTML = `<div class="d">${dates[i]}</div>` + series.map(s =>
        `<div><span class="sw" style="background:${s.c}"></span>${s.name}: <b>${opt.fmt(s.v[i], true)}</b></div>`).join('');
      tip.style.display = 'block';
      const left = cx * r.width / Wd; tip.style.left = Math.min(left + 12, r.width - tip.offsetWidth - 4) + 'px'; tip.style.top = '8px';
    });
    svg.addEventListener('mouseleave', () => { tip.style.display = 'none'; xh.setAttribute('visibility', 'hidden');
      series.forEach((s, j) => svg.querySelector('.dot' + j).setAttribute('visibility', 'hidden')); });
  }
  draw(); new ResizeObserver(() => draw()).observe(el);
}
function niceStep(raw) { const p = Math.pow(10, Math.floor(Math.log10(raw))), n = raw / p;
  return (n < 1.5 ? 1 : n < 3 ? 2 : n < 7 ? 5 : 10) * p; }
function bisect(a, t) { let lo = 0, hi = a.length - 1;
  while (lo < hi) { const m = (lo + hi) >> 1; if (a[m] < t) lo = m + 1; else hi = m; }
  return lo > 0 && t - a[lo - 1] < a[lo] - t ? lo - 1 : lo; }

function barChart(el, cats, vals, opt) {
  const H = opt.height || 200, M = {t: 12, r: 8, b: 24, l: 44};
  const tip = $(`<div class="tip"></div>`); el.append(tip);
  function draw() {
    if (!el.isConnected || el.clientWidth < 50) return;
    el.querySelector('svg')?.remove();
    const Wd = el.clientWidth, iw = Wd - M.l - M.r, ih = H - M.t - M.b;
    const hi = Math.max(...vals, 1) * 1.1, bw = iw / cats.length, w = Math.max(2, bw - 2);
    const Y = v => M.t + (hi - v) / hi * ih;
    const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', `0 0 ${Wd} ${H}`); svg.setAttribute('height', H);
    svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', opt.label);
    let g = ''; const step = niceStep(hi / 4);
    for (let v = 0; v <= hi; v += step) g += `<line x1="${M.l}" x2="${M.l + iw}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--grid)"/>
      <text x="${M.l - 8}" y="${Y(v) + 4}" text-anchor="end" fill="var(--text-muted)" font-size="11">${nf(v, 0)}</text>`;
    vals.forEach((v, i) => {
      const x = M.l + i * bw + 1, y = Y(v), h = M.t + ih - y, r = Math.min(4, w / 2, h);
      g += `<path data-i="${i}" d="M${x},${M.t + ih}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${M.t + ih}Z" fill="${opt.color}"/>`;
      if (cats.length <= 16 || i % 2 === 0) g += `<text x="${x + w / 2}" y="${H - 6}" text-anchor="middle" fill="var(--text-muted)" font-size="11">${bw >= 34 ? cats[i] : String(cats[i]).slice(-2)}</text>`;
      g += `<rect data-i="${i}" x="${M.l + i * bw}" y="${M.t}" width="${bw}" height="${ih}" fill="transparent"/>`;
    });
    svg.innerHTML = g; el.prepend(svg);
    svg.addEventListener('mousemove', ev => { const i = ev.target.dataset?.i; if (i == null) return;
      const r = svg.getBoundingClientRect();
      tip.innerHTML = `<div class="d">${cats[i]}</div><b>${eur(vals[i], 2)}</b>`; tip.style.display = 'block';
      tip.style.left = Math.min(ev.clientX - r.left + 12, r.width - tip.offsetWidth - 4) + 'px'; tip.style.top = '8px'; });
    svg.addEventListener('mouseleave', () => tip.style.display = 'none');
  }
  draw(); new ResizeObserver(() => draw()).observe(el);
}

function renderScenario(app, D) {
  const W = D.wf, ms = W.m_strategia, mb = W.m_buyhold, V = D.verdetto;
  app.append($(`<div class="meta sub">${D.nome} · config <b>${D.config || '–'}</b> · walk-forward ${ms.inizio} → ${ms.fine} · parametri fissi ${D.fissi.m_strategia.inizio} → ${D.fissi.m_strategia.fine}</div>`));

  const vc = V.passed ? 'var(--good)' : 'var(--critical)';
  app.append($(`<div class="panel verdict" style="--c:${vc}">
    <div class="badge">${V.passed ? '✓ CRITERIO SUPERATO' : '✕ CRITERIO NON SUPERATO'}</div>
    <p>Criterio fissato prima del test: <b>${V.criterio}</b>. Risultato: CAGR ${nf(Math.abs(V.cagr_gap))} punti
    ${V.cagr_gap > 0 ? 'sotto' : 'sopra'} il buy &amp; hold, max drawdown ${nf(Math.abs(V.dd_better))} punti
    ${V.dd_better >= 0 ? 'migliore' : 'peggiore'}.
    ${V.passed ? '' : ' <b>Decisione: SWDA comprato e tenuto, il bot non va usato con soldi veri.</b>'}</p>
  </div>`));

  const kpi = (label, a, b, fmt) => `<div class="panel kpi"><div class="label">${label}</div>
    <div class="row"><span class="v"><span class="sw" style="background:${S1}"></span>${fmt(a)}</span></div>
    <div class="row"><span class="v small"><span class="sw" style="background:${S2}"></span>${fmt(b)}</span></div></div>`;
  const k = $(`<div class="kpis"></div>`);
  [
    kpi(eur(D.capitale) + ' diventano', ms.finale_eur, mb.finale_eur, v => eur(v)),
    kpi('CAGR', ms.CAGR, mb.CAGR, v => pct(v)),
    kpi('Max drawdown', ms.max_drawdown, mb.max_drawdown, v => pct(v)),
    kpi('Sharpe', ms.sharpe, mb.sharpe, v => nf(v)),
    kpi('Volatilità annua', ms.volatilita, mb.volatilita, v => nf(v) + '%'),
    `<div class="panel kpi"><div class="label">Commissioni walk-forward</div>
     <div class="row"><span class="v">${eur(W.commissioni)}</span></div>
     <div class="row"><span class="v small">circa ${eur(W.commissioni / ((new Date(ms.fine) - new Date(ms.inizio)) / 3.15576e10))} l'anno</span></div></div>`,
  ].forEach(h => k.append($(h)));
  app.append(k);

  const legend = `<div class="legend"><span><span class="sw" style="background:${S1}"></span>strategia walk-forward</span>
    <span><span class="sw" style="background:${S2}"></span>buy &amp; hold SWDA</span></div>`;
  // --- equity + drawdown
  const g1 = $(`<div class="grid2"></div>`);
  const pEq = $(`<div class="panel"><h2>Equity out-of-sample (walk-forward), ${eur(D.capitale)} iniziali</h2>${legend}<div class="chart"></div></div>`);
  const pAn = $(`<div class="panel"><h2>Rendimento per anno</h2><div class="scroll"><table>
    <thead><tr><th>anno</th><th><span class="sw" style="background:${S1}"></span>strat.</th><th><span class="sw" style="background:${S2}"></span>B&amp;H</th><th>diff.</th></tr></thead>
    <tbody>${W.annuale.map(r => `<tr><td>${r.anno}</td><td>${pct(r.strategia, 1)}</td><td>${pct(r.buyhold, 1)}</td><td>${pct(r.strategia - r.buyhold, 1)}</td></tr>`).join('')}</tbody>
    </table></div><p class="note" style="padding:8px 0 0">Primo e ultimo anno parziali.</p></div>`);
  g1.append(pEq, pAn); app.append(g1);
  lineChart(pEq.querySelector('.chart'), W.date,
    [{name: 'strategia', short: 'strat.', c: S1, v: W.strategia}, {name: 'buy & hold', short: 'B&H', c: S2, v: W.buyhold}],
    {height: 300, ref: D.capitale, label: 'Equity walk-forward contro buy and hold', fmt: (v, full) => full ? eur(v, 2) : nf(v, 0)});

  const pDD = $(`<div class="panel"><h2>Drawdown dal massimo precedente</h2>${legend}<div class="chart"></div></div>`);
  app.append(pDD);
  lineChart(pDD.querySelector('.chart'), W.date,
    [{name: 'strategia', short: 'strat.', c: S1, v: W.dd_strategia}, {name: 'buy & hold', short: 'B&H', c: S2, v: W.dd_buyhold}],
    {height: 200, zeroTop: true, label: 'Drawdown walk-forward', fmt: (v) => nf(v, 0) + '%'});

  // --- finestre walk-forward + commissioni
  const g2 = $(`<div class="grid2b"></div>`);
  const cols = Object.keys(D.finestre[0] || {});
  const pWin = $(`<div class="panel"><h2>Parametri scelti per finestra (walk-forward)</h2><div class="scroll"><table>
    <thead><tr>${cols.map(c => `<th>${c.replace(/_/g, ' ')}</th>`).join('')}</tr></thead>
    <tbody>${D.finestre.map(r => `<tr>${cols.map(c => `<td>${typeof r[c] === 'number' && !Number.isInteger(r[c]) ? nf(r[c]) : r[c]}</td>`).join('')}</tr>`).join('')}</tbody>
    </table></div><p class="note" style="padding:8px 0 0">Se i parametri cambiano quasi ogni anno, l'ottimizzazione sta inseguendo il rumore.</p></div>`);
  const F = D.fissi;
  const pFee = $(`<div class="panel"><h2>Commissioni per anno, backtest a parametri fissi (${F.operazioni} operazioni, ${eur(F.commissioni, 2)})</h2><div class="chart"></div></div>`);
  g2.append(pWin, pFee); app.append(g2);
  barChart(pFee.querySelector('.chart'), F.commissioni_anno.map(r => r.anno), F.commissioni_anno.map(r => r.eur),
    {color: S1, label: 'Commissioni pagate per anno'});

  // --- operazioni + parametri fissi
  const g3 = $(`<div class="grid2b"></div>`);
  g3.append($(`<div class="panel"><h2>Ultime operazioni (parametri fissi)</h2><div class="scroll"><table>
    <thead><tr><th>data</th><th>ticker</th><th>quantità</th><th>prezzo</th><th>commissione</th></tr></thead>
    <tbody>${D.operazioni.map(o => `<tr class="${o.qty > 0 ? 'buy' : 'sell'}"><td>${o.data}</td><td>${o.ticker}</td><td>${o.qty > 0 ? '+' : ''}${o.qty}</td><td>${nf(o.prezzo, 3)}</td><td>${eur(o.fee, 2)}</td></tr>`).join('')}</tbody>
    </table></div></div>`));
  const fs = F.m_strategia, fb = F.m_buyhold;
  g3.append($(`<div class="panel"><h2>Parametri fissi ${fs.inizio} → ${fs.fine} (ottimistico: parametri scelti guardando i dati)</h2><table>
    <thead><tr><th></th><th><span class="sw" style="background:${S1}"></span>strategia</th><th><span class="sw" style="background:${S2}"></span>buy &amp; hold</th></tr></thead>
    <tbody>
    <tr><td>${eur(D.capitale)} diventano</td><td>${eur(fs.finale_eur)}</td><td>${eur(fb.finale_eur)}</td></tr>
    <tr><td>CAGR</td><td>${pct(fs.CAGR)}</td><td>${pct(fb.CAGR)}</td></tr>
    <tr><td>Max drawdown</td><td>${pct(fs.max_drawdown)}</td><td>${pct(fb.max_drawdown)}</td></tr>
    <tr><td>Sharpe</td><td>${nf(fs.sharpe)}</td><td>${nf(fb.sharpe)}</td></tr>
    <tr><td>Calmar</td><td>${nf(fs.calmar)}</td><td>${nf(fb.calmar)}</td></tr>
    </tbody></table>
    <h2 style="margin-top:16px">Limiti di questo test</h2>
    <ul class="note">
      ${D.costi ? `<li>Commissioni ${nf(D.costi.commission_pct * 100)}% con minimo ${eur(D.costi.min_commission)} per ordine, slippage ${nf(D.costi.slippage_bps / 100)}% per lato.</li>` : ''}
      <li>Prezzi Yahoo: nei primi anni alcuni ETF hanno giorni senza scambi (prezzi fermi).</li>
      <li>Un solo periodo storico, in gran parte rialzista: non dice nulla sul futuro.</li>
      <li>Holdout dal 2024 non ancora usato.</li>
    </ul></div>`));
  app.append(g3);
}

function renderPaper(app, P) {
  const months = P.mesi;
  app.append($(`<div class="meta sub">Paper trading SIMULATO in locale, nessun ordine vero · ${eur(P.capitale)} dal ${P.start}
    · parametri ${Object.entries(P.params).map(([k, v]) => k + ' ' + v).join(', ')} · benchmark ${P.bench}
    · ultimo giorno elaborato ${P.last_date || '–'}</div>`));
  const warn = months < 36;
  app.append($(`<div class="panel verdict" style="--c:${warn ? 'var(--text-muted)' : 'var(--series-1)'}">
    <div class="badge">${months} ${months === 1 ? 'MESE' : 'MESI'} SIMULATI</div>
    <p>${warn ? '<b>Troppo pochi per trarre conclusioni.</b> Con un ribilanciamento al mese servono anni prima che il confronto con il buy &amp; hold significhi qualcosa. ' : ''}
    Il paper usa le stesse regole e gli stessi costi del backtest: misura come si comporta la strategia su dati futuri, non l'esecuzione reale.</p>
  </div>`));
  if (!P.date.length) {
    app.append($(`<div class="panel"><p class="note" style="padding:0">Nessun giorno di borsa elaborato ancora. Lancia <code>python run_paper.py --config ${P.config || 'config.yaml'}</code> dopo la chiusura di borsa del ${P.start}.</p></div>`));
    return;
  }
  const ps = P.r_strategia, pb = P.r_buyhold;
  const k = $(`<div class="kpis"></div>`);
  [
    kpiP('Equity', ps.equity, pb.equity, v => eur(v)),
    kpiP('Rendimento dall\'inizio', ps.rend, pb.rend, v => pct(v)),
    kpiP('Max drawdown', ps.max_dd, pb.max_dd, v => pct(v)),
    kpiP('Commissioni', ps.fees, pb.fees, v => eur(v, 2)),
    kpiP('Liquidità', ps.cash, pb.cash, v => eur(v, 2)),
  ].forEach(h => k.append($(h)));
  app.append(k);
  const lg = `<div class="legend"><span><span class="sw" style="background:${S1}"></span>strategia</span>
    <span><span class="sw" style="background:${S2}"></span>buy &amp; hold ${P.bench}</span></div>`;
  const pEq = $(`<div class="panel"><h2>Equity simulata</h2>${lg}<div class="chart"></div></div>`);
  app.append(pEq);
  if (P.date.length >= 2) {
    lineChart(pEq.querySelector('.chart'), P.date,
      [{name: 'strategia', short: 'strat.', c: S1, v: P.strategia}, {name: 'buy & hold', short: 'B&H', c: S2, v: P.buyhold}],
      {height: 260, ref: P.capitale, label: 'Equity paper simulato', fmt: (v, full) => full ? eur(v, 2) : nf(v, 0)});
  } else {
    pEq.querySelector('.chart').append($(`<p class="note" style="padding:0">Serve almeno un secondo giorno per il grafico.</p>`));
  }
  const g = $(`<div class="grid2b"></div>`);
  g.append($(`<div class="panel"><h2>Posizioni attuali</h2><table>
    <thead><tr><th>conto</th><th>ticker</th><th>quote</th><th>prezzo</th><th>valore</th><th>peso</th></tr></thead>
    <tbody>${P.posizioni.map(r => `<tr><td>${r.conto}</td><td>${r.ticker}</td><td>${r.qty}</td><td>${nf(r.prezzo, 3)}</td><td>${eur(r.valore)}</td><td>${nf(r.peso, 1)}%</td></tr>`).join('') || '<tr><td colspan="6">nessuna</td></tr>'}</tbody>
    </table></div>`));
  g.append($(`<div class="panel"><h2>Operazioni simulate</h2><div class="scroll"><table>
    <thead><tr><th>data</th><th>conto</th><th>ticker</th><th>quantità</th><th>prezzo</th><th>commissione</th></tr></thead>
    <tbody>${P.operazioni.map(o => `<tr class="${o.qty > 0 ? 'buy' : 'sell'}"><td>${o.data}</td><td>${o.conto}</td><td>${o.ticker}</td><td>${o.qty > 0 ? '+' : ''}${o.qty}</td><td>${nf(o.prezzo, 3)}</td><td>${eur(o.fee, 2)}</td></tr>`).join('') || '<tr><td colspan="6">nessuna</td></tr>'}</tbody>
    </table></div></div>`));
  app.append(g);
}
function kpiP(label, a, b, fmt) {
  return `<div class="panel kpi"><div class="label">${label}</div>
  <div class="row"><span class="v"><span class="sw" style="background:${S1}"></span>${fmt(a)}</span></div>
  <div class="row"><span class="v small"><span class="sw" style="background:${S2}"></span>${fmt(b)}</span></div></div>`;
}

// --- intestazione e schede
const root = document.getElementById('app');
root.append($(`<header>
  <h1>trading-bot <small>dual momentum · ETF Borsa Italiana · al netto dei costi</small></h1>
  <div class="meta">generato ${ALL.generato} · holdout dal 2024 non usato</div>
</header>`));
const tabs = ALL.scenari.map(s => ({id: s.id, label: s.nome, render: el => renderScenario(el, s)}));
if (ALL.paper) tabs.push({id: 'paper', label: 'Paper simulato', render: el => renderPaper(el, ALL.paper)});
const bar = $(`<nav class="tabs" role="tablist"></nav>`);
const main = $(`<div class="wrap"></div>`);
function show(id) {
  const t = tabs.find(x => x.id === id) || tabs[0];
  bar.querySelectorAll('button').forEach(b => b.setAttribute('aria-selected', b.dataset.id === t.id));
  main.replaceChildren(); t.render(main); history.replaceState(null, '', '#' + t.id);
}
tabs.forEach(t => { const b = $(`<button role="tab" data-id="${t.id}">${t.label}</button>`);
  b.addEventListener('click', () => show(t.id)); bar.append(b); });
root.append(bar, main);
if (!tabs.length) main.append($(`<div class="panel">Nessun risultato: lancia run_backtest.py o run_paper.py.</div>`));
else show(location.hash.slice(1));

</script>
</body>
</html>
"""


if __name__ == "__main__":
    print(f"Dashboard scritta in {build_all()}")
