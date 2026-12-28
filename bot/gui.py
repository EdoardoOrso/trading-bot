"""App desktop del bot (PySide6 / Qt). Dipendenza opzionale: pip install -r requirements-gui.txt

  python run_gui.py                 # oppure dal menu, dopo tools/install_desktop.sh

Mostra lo stato letto da bot/status.py, con grafici, e lancia le azioni di bot/actions.py come
processi separati (QProcess): l'interfaccia non si blocca, l'output compare in "Attività" e
un solo script alla volta può girare. Niente qui parla con IBKR: anche "Esegui ordini"
lancia run_live.py --execute, con tutti i controlli di bot/live.py, e in più l'app lo permette
solo dopo un dry-run riuscito, con conferma e su porta paper.

Temi scuro/chiaro in bot/theme.py; la scelta resta salvata (QSettings).
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import yaml
from PySide6.QtCore import QProcess, QProcessEnvironment, QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QListWidget, QMainWindow,
                               QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
                               QScrollArea, QStackedWidget, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from . import actions, theme
from .charts import LineChart
from .status import drawdown, snapshot

ROOT = Path(__file__).resolve().parent.parent
ICON = Path(__file__).resolve().parent / "assets" / "trading-bot.svg"
REFRESH_MS = 30_000
PAGES = ("Panoramica", "Paper simulato", "Conto IBKR", "Backtest", "Log", "Attività")
RUNNING = {"paper": "Aggiornamento del paper simulato", "backtest": "Backtest in corso",
           "dryrun": "Dry-run IBKR in corso", "execute": "Invio ordini al conto paper"}


# ---------------------------------------------------------------------- formati
def _eur(v, dec: int = 2) -> str:
    if v is None:
        return "-"
    return f"{v:,.{dec}f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def _eur0(v) -> str:
    return _eur(v, 0)


def _pct(v, sign: bool = True) -> str:
    return "-" if v is None else (f"{v:+.2f}%" if sign else f"{v:.2f}%").replace(".", ",")


def _err(sec) -> str | None:
    return sec.get("errore") if isinstance(sec, dict) else None


# ---------------------------------------------------------------------- mattoncini
def _label(text: str = "", name: str | None = None, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    lb.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lb


def _tone(w: QWidget, tone: str | None) -> None:
    """Colore semantico (good/warn/bad/accent) applicato dal foglio di stile."""
    w.setProperty("tone", tone or "")
    w.style().unpolish(w)
    w.style().polish(w)


def _card(tone: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("card")
    _tone(f, tone)
    lay = QVBoxLayout(f)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(4)
    return f, lay


class Kpi(QFrame):
    """Riquadro con etichetta, valore grande e una nota."""

    def __init__(self, label: str):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(2)
        self.lbl, self.val, self.note = (_label(label, "kpiLabel"), _label("-", "kpiValue"),
                                         _label("", "kpiNote", wrap=True))
        for w in (self.lbl, self.val, self.note):
            lay.addWidget(w)

    def set(self, value: str, note: str = "", tone: str | None = None) -> None:
        self.val.setText(value)
        self.note.setText(note)
        _tone(self.val, tone)


def _table(headers: list[str]) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    t.setAlternatingRowColors(True)
    t.setShowGrid(False)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    t.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft)
    t.setMinimumHeight(170)
    return t


def _fill(t: QTableWidget, rows: list[list], tones: dict | None = None,
          pal: dict | None = None) -> None:
    t.setRowCount(len(rows))
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            it = QTableWidgetItem("-" if v is None else str(v))
            if isinstance(v, (int, float)):
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if tones and pal and (i, j) in tones:
                it.setForeground(QColor(pal[tones[(i, j)]]))
            t.setItem(i, j, it)


def _page(title: str, subtitle: str) -> tuple[QWidget, QVBoxLayout, QHBoxLayout]:
    """Pagina scorrevole con titolo, sottotitolo e spazio per pulsanti a destra del titolo."""
    inner = QWidget()
    inner.setObjectName("page")
    lay = QVBoxLayout(inner)
    lay.setContentsMargins(28, 22, 28, 22)
    lay.setSpacing(12)
    head = QHBoxLayout()
    txt = QVBoxLayout()
    txt.setSpacing(2)
    txt.addWidget(_label(title, "title"))
    txt.addWidget(_label(subtitle, "subtitle", wrap=True))
    head.addLayout(txt, 1)
    lay.addLayout(head)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(inner)
    return scroll, lay, head


def _chart_card(title: str, chart: LineChart) -> QFrame:
    c, cl = _card()
    cl.addWidget(_label(title, "section"))
    cl.addWidget(chart)
    return c


# ---------------------------------------------------------------------- finestra
class Window(QMainWindow):
    def __init__(self, root: Path = ROOT):
        super().__init__()
        self.root = root
        self.settings = QSettings("trading-bot", "app")
        self.theme = str(self.settings.value("tema", theme.DEFAULT))
        self.pal = theme.palette(self.theme)
        self.proc: QProcess | None = None
        self.buf = ""                       # output dello script in corso
        self.plan: dict | None = None       # ultimo dry-run riuscito: {"config", "righe"}
        self.cfg_paper = False              # il config scelto ha una porta paper?
        self.kill_on = False
        self.charts: list[LineChart] = []
        self.reports_data: list[dict] = []
        self.snap: dict | None = None
        self.setWindowTitle("trading-bot")
        self.resize(1260, 840)

        body = QWidget()
        h = QHBoxLayout(body)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._sidebar())
        self.stack = QStackedWidget()
        for build in (self._overview, self._paper_page, self._ibkr_page, self._backtest_page,
                      self._log_page, self._activity_page):
            self.stack.addWidget(build())
        h.addWidget(self.stack, 1)
        self.setCentralWidget(body)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedWidth(160)
        self.progress.setTextVisible(False)
        self.progress.hide()
        self.run_lbl = QLabel()
        self.statusBar().addPermanentWidget(self.run_lbl)
        self.statusBar().addPermanentWidget(self.progress)

        self.apply_theme(self.theme)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(REFRESH_MS)
        self.refresh()

    # ------------------------------------------------------------------ struttura
    def _sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(230)
        v = QVBoxLayout(side)
        v.setContentsMargins(16, 20, 16, 16)
        v.setSpacing(6)
        v.addWidget(_label("trading-bot", "brand"))
        v.addWidget(_label("dual momentum · ETF UCITS", "brandSub"))
        v.addSpacing(14)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.addItems(PAGES)
        self.nav.setFixedHeight(len(PAGES) * 42)
        v.addWidget(self.nav)
        v.addStretch(1)
        v.addWidget(_label("Configurazione", "sideLabel"))
        self.cfg = QComboBox()
        self.cfg.addItems(actions.configs(self.root) or ["config.yaml"])
        self.cfg.setToolTip("Il file di configurazione usato da tutte le azioni")
        self.cfg.currentTextChanged.connect(self._config_changed)
        v.addWidget(self.cfg)
        v.addWidget(_label("Aspetto", "sideLabel"))
        self.theme_btn = QPushButton()
        self.theme_btn.setObjectName("ghost")
        self.theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_btn.clicked.connect(lambda: self.apply_theme(
            "chiaro" if self.theme == "scuro" else "scuro"))
        v.addWidget(self.theme_btn)
        ref = QPushButton("Aggiorna ora")
        ref.setObjectName("ghost")
        ref.setCursor(Qt.CursorShape.PointingHandCursor)
        ref.setToolTip("Rilegge i file del bot (lo fa da solo ogni 30 secondi)")
        ref.clicked.connect(self.refresh)
        v.addWidget(ref)
        return side

    def _action_card(self, title: str, text: str, btn_text: str, kind: str, slot,
                     step: str | None = None) -> tuple[QFrame, QPushButton, QLabel]:
        card, lay = _card()
        top = QHBoxLayout()
        if step:
            s = QLabel(step)
            s.setObjectName("step")
            s.setAlignment(Qt.AlignmentFlag.AlignCenter)
            top.addWidget(s)
        top.addWidget(_label(title, "cardTitle"), 1)
        lay.addLayout(top)
        desc = _label(text, "cardText", wrap=True)
        lay.addWidget(desc, 1)
        lay.addSpacing(6)
        b = QPushButton(btn_text)
        b.setObjectName(kind)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(slot)
        lay.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
        return card, b, desc

    def _overview(self) -> QWidget:
        page, lay, _ = _page("Panoramica", "Lo stato del bot in un colpo d'occhio e le azioni che "
                                           "puoi lanciare. Passa il mouse sui pulsanti e sui grafici "
                                           "per i dettagli.")
        self.banner_card, bl = _card("good")
        self.banner = _label("", "banner", wrap=True)
        self.banner_note = _label("", "cardText", wrap=True)
        bl.addWidget(self.banner)
        bl.addWidget(self.banner_note)
        lay.addWidget(self.banner_card)

        g = QGridLayout()
        g.setSpacing(12)
        self.k_paper, self.k_vs, self.k_equity, self.k_signal = (
            Kpi("Paper simulato · strategia"), Kpi("Contro buy & hold"),
            Kpi("Conto IBKR · ultima equity"), Kpi("Ultimo segnale"))
        for i, k in enumerate((self.k_paper, self.k_vs, self.k_equity, self.k_signal)):
            g.addWidget(k, 0, i)
        lay.addLayout(g)

        lay.addWidget(_label("Simulazione, senza broker", "section"))
        g1 = QGridLayout()
        g1.setSpacing(12)
        c, self.b_paper, _ = self._action_card(
            "Aggiorna paper simulato", "Scarica i prezzi e simula i giorni mancanti con le stesse "
            "regole del backtest. Non tocca il conto IBKR.", "Aggiorna paper", "primary",
            lambda: self.run_action("paper"))
        g1.addWidget(c, 0, 0)
        c, self.b_backtest, _ = self._action_card(
            "Backtest e walk-forward", "Rifà il test storico fino al 2023. L'holdout dal 2024 "
            "resta escluso.", "Lancia backtest", "secondary", lambda: self.run_action("backtest"))
        g1.addWidget(c, 0, 1)
        lay.addLayout(g1)

        lay.addWidget(_label("Conto IBKR paper · serve TWS o IB Gateway aperto", "section"))
        g2 = QGridLayout()
        g2.setSpacing(12)
        c, self.b_dry, _ = self._action_card(
            "Calcola il piano", "Dry-run: legge equity e posizioni e mostra gli ordini che "
            "farebbe. Non invia nulla.", "Dry-run", "primary", lambda: self.run_action("dryrun"),
            step="1")
        g2.addWidget(c, 0, 0)
        c, self.exec_btn, self.exec_desc = self._action_card(
            "Esegui gli ordini", "", "Esegui ordini (paper)", "secondary", self.execute, step="2")
        g2.addWidget(c, 0, 1)
        c, self.kill_btn, self.kill_desc = self._action_card(
            "Emergenza", "", "Attiva KILL", "danger", self.kill)
        g2.addWidget(c, 0, 2)
        lay.addLayout(g2)

        self.ov_chart = LineChart(fmt=_eur0, empty="Nessuna simulazione: premi 'Aggiorna paper' qui sopra.")
        self.charts.append(self.ov_chart)
        lay.addWidget(_chart_card("Andamento del paper simulato", self.ov_chart))
        lay.addStretch(1)
        self.buttons = {"paper": self.b_paper, "backtest": self.b_backtest, "dryrun": self.b_dry}
        for k, b in self.buttons.items():
            b.setToolTip(actions.ACTIONS[k])
        self.exec_btn.setToolTip("run_live.py --execute: solo porta paper, dopo il dry-run e una conferma")
        self.kill_btn.setToolTip("Crea il file KILL: run_live.py non invia più ordini")
        return page

    def _paper_page(self) -> QWidget:
        page, lay, _ = _page("Paper simulato", "Conto simulato in locale dal primo avvio in avanti, "
                                               "confrontato con il buy & hold sullo stesso periodo.")
        self.paper_lbl = _label("", "hint", wrap=True)
        lay.addWidget(self.paper_lbl)
        g = QGridLayout()
        g.setSpacing(12)
        self.pk = {k: Kpi(t) for k, t in (("s_eq", "Strategia"), ("b_eq", "Buy & hold"),
                                          ("s_dd", "Max drawdown strategia"), ("fees", "Commissioni strategia"))}
        for i, k in enumerate(self.pk.values()):
            g.addWidget(k, 0, i)
        lay.addLayout(g)
        self.paper_chart = LineChart(fmt=_eur0, empty="Nessuna simulazione ancora.")
        self.paper_dd = LineChart(fmt=lambda v: f"{v:.0f}%", empty="Nessuna simulazione ancora.")
        self.charts += [self.paper_chart, self.paper_dd]
        lay.addWidget(_chart_card("Equity", self.paper_chart))
        lay.addWidget(_chart_card("Drawdown dal massimo", self.paper_dd))
        lay.addWidget(_label("Posizioni", "section"))
        self.paper_pos = _table(["Conto", "Ticker", "Quote", "Prezzo", "Valore €", "Peso %"])
        lay.addWidget(self.paper_pos)
        lay.addWidget(_label("Ultime operazioni", "section"))
        self.paper_ops = _table(["Conto", "Data", "Ticker", "Quote", "Prezzo", "Commissione €"])
        lay.addWidget(self.paper_ops)
        lay.addWidget(_label("Con un ribilanciamento al mese servono anni prima che il confronto "
                             "dica qualcosa: non trarre conclusioni dalle prime settimane.", "hint", wrap=True))
        return page

    def _ibkr_page(self) -> QWidget:
        page, lay, _ = _page("Conto IBKR", "Quello che bot/live.py ha registrato: equity letta dal "
                                           "broker a ogni esecuzione, ordini inviati e limiti di rischio.")
        g = QGridLayout()
        g.setSpacing(12)
        self.ik = {k: Kpi(t) for k, t in (("eq", "Ultima equity"), ("peak", "Massimo"),
                                          ("reb", "Ultimo ribilanciamento"), ("risk", "Kill-switch"))}
        for i, k in enumerate(self.ik.values()):
            g.addWidget(k, 0, i)
        lay.addLayout(g)
        self.ibkr_chart = LineChart(fmt=_eur0, empty="Nessuna equity nel log: run_live.py non ha ancora girato.")
        self.charts.append(self.ibkr_chart)
        lay.addWidget(_chart_card("Equity letta dal broker (una per esecuzione)", self.ibkr_chart))
        lay.addWidget(_label("Ordini inviati (logs/orders.csv)", "section"))
        self.orders = _table(["Quando", "Simbolo", "Lato", "Quote", "Limite", "Stato", "Eseguite"])
        lay.addWidget(self.orders)
        lay.addWidget(_label("Le posizioni reali su IBKR non sono salvate su file: le mostra il "
                             "dry-run nella pagina Attività.", "hint", wrap=True))
        return page

    def _backtest_page(self) -> QWidget:
        page, lay, head = _page("Backtest", "Walk-forward out-of-sample contro il buy & hold, al netto "
                                            "dei costi. Il criterio di successo è quello del README.")
        dash = QPushButton("Apri dashboard HTML")
        dash.setCursor(Qt.CursorShape.PointingHandCursor)
        dash.clicked.connect(self.open_dashboard)
        head.addWidget(dash, 0, Qt.AlignmentFlag.AlignTop)
        row = QHBoxLayout()
        row.addWidget(_label("Scenario:", "hint"))
        self.rep_sel = QComboBox()
        self.rep_sel.currentIndexChanged.connect(lambda _: self._show_report())
        row.addWidget(self.rep_sel)
        row.addStretch(1)
        lay.addLayout(row)
        self.rep_verdict_card, vl = _card()
        self.rep_verdict = _label("", "banner", wrap=True)
        self.rep_crit = _label("", "cardText", wrap=True)
        vl.addWidget(self.rep_verdict)
        vl.addWidget(self.rep_crit)
        lay.addWidget(self.rep_verdict_card)
        g = QGridLayout()
        g.setSpacing(12)
        self.rk = {k: Kpi(t) for k, t in (("cagr", "CAGR strategia"), ("cagr_b", "CAGR buy & hold"),
                                          ("dd", "Max drawdown strategia"), ("fees", "Commissioni"))}
        for i, k in enumerate(self.rk.values()):
            g.addWidget(k, 0, i)
        lay.addLayout(g)
        self.rep_chart = LineChart(fmt=_eur0, empty="Nessun backtest: lancialo dalla Panoramica.")
        self.rep_dd = LineChart(fmt=lambda v: f"{v:.0f}%", empty="Nessun backtest.")
        self.charts += [self.rep_chart, self.rep_dd]
        lay.addWidget(_chart_card("Equity walk-forward", self.rep_chart))
        lay.addWidget(_chart_card("Drawdown dal massimo", self.rep_dd))
        self.rep_meta = _label("", "hint", wrap=True)
        lay.addWidget(self.rep_meta)
        return page

    def _log_page(self) -> QWidget:
        page, lay, _ = _page("Log", "Ultime 200 righe di logs/bot.log, scritte da run_live.py.")
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setMinimumHeight(520)
        lay.addWidget(self.log, 1)
        return page

    def _activity_page(self) -> QWidget:
        page, lay, head = _page("Attività", "L'output degli script lanciati dall'app, in tempo reale.")
        clear = QPushButton("Pulisci")
        clear.clicked.connect(lambda: self.output.clear())
        head.addWidget(clear, 0, Qt.AlignmentFlag.AlignTop)
        self.output = QPlainTextEdit(readOnly=True)
        self.output.setMinimumHeight(520)
        self.output.setPlaceholderText("Ancora niente: lancia un'azione dalla Panoramica.")
        lay.addWidget(self.output, 1)
        return page

    # ------------------------------------------------------------------ tema
    def apply_theme(self, name: str) -> None:
        self.theme = name if name in theme.PALETTES else theme.DEFAULT
        self.settings.setValue("tema", self.theme)
        arrow = Path(tempfile.gettempdir()) / "trading-bot-gui" / f"freccia-{self.theme}.svg"
        try:
            arrow.parent.mkdir(exist_ok=True)
            arrow.write_text(theme.arrow_svg(self.theme))
        except OSError:
            arrow = None
        QApplication.instance().setStyleSheet(theme.stylesheet(self.theme, str(arrow or "")))
        self.pal = theme.palette(self.theme)
        self.theme_btn.setText("Passa al tema chiaro" if self.theme == "scuro" else "Passa al tema scuro")
        for ch in self.charts:
            ch.set_colors(self.pal["muted"], self.pal["border"], self.pal["card2"])
        if self.snap:
            self._render(self.snap)          # i colori delle serie dipendono dal tema

    # ------------------------------------------------------------------ lettura
    def refresh(self) -> None:
        self.snap = snapshot(self.root, self.cfg.currentText())
        self._render(self.snap)

    def _render(self, s: dict) -> None:
        b, lv = s["broker"], s["live"]
        self.cfg_paper = bool(b) and not _err(b) and b["paper"]
        self.kill_on = _err(lv) is None and lv["kill"]
        self._banner(s)
        self._paper(s["paper"])
        self._ibkr(s)
        self._reports(s["report"])
        self.log.setPlainText("\n".join(s["log"]) or "logs/bot.log non esiste ancora.")
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())
        self._busy(self.proc is not None)
        self.statusBar().showMessage(f"Dati letti alle {s['letto'][11:16]}  ·  {s['root']}")

    def _banner(self, s: dict) -> None:
        lv, b = s["live"], s["broker"]
        if self.kill_on:
            txt, note, tone = ("Bot fermo: KILL attivo",
                               f"Dal {lv['kill_dal'].replace('T', ' ')}: {lv['kill_testo']}. Analizza cosa "
                               "è successo, poi cancella il file KILL a mano.", "bad")
        elif b is None or _err(b):
            txt, note, tone = (f"Configurazione {s['config']} non leggibile", _err(b) or "file mancante", "warn")
        elif not b["paper"]:
            txt = f"Porta {b['porta']}: conto REALE"
            note = ("allow_live è false: run_live.py si rifiuta di partire."
                    if b["live_bloccato"] else "allow_live è true: run_live.py --execute invierebbe "
                                              "ordini veri. Dall'app gli ordini restano bloccati.")
            tone = "warn" if b["live_bloccato"] else "bad"
        else:
            txt, note, tone = (f"Pronto · conto paper (porta {b['porta']})",
                               "Nessun KILL. Il dry-run non invia nulla, gli ordini partono solo "
                               "dopo una tua conferma.", "good")
        self.banner.setText(txt)
        self.banner_note.setText(note)
        _tone(self.banner_card, tone)
        _tone(self.banner, tone)

    def _paper(self, p) -> None:
        pal = self.pal
        if p is None or _err(p):
            msg = (f"paper/state.json non leggibile: {_err(p)}" if p else
                   "Nessuna simulazione: premi 'Aggiorna paper' nella Panoramica per crearla.")
            self.paper_lbl.setText(msg)
            for ch in (self.ov_chart, self.paper_chart, self.paper_dd):
                ch.set_data([], [])
            _fill(self.paper_pos, [])
            _fill(self.paper_ops, [])
            self.k_paper.set("-", "nessuna simulazione")
            self.k_vs.set("-", "")
            for k in self.pk.values():
                k.set("-")
            return
        rs, rb = p["r_strategia"], p["r_buyhold"]
        gap = rs["rend"] - rb["rend"]
        self.paper_lbl.setText(f"Dal {p['start']} · ultimo giorno {p['last_date'] or '-'} · "
                               f"{p['mesi']} mesi · capitale {_eur(p['capitale'], 0)} · "
                               f"config {p.get('config')} · benchmark {p['bench']}")
        up = lambda v: "good" if v >= 0 else "bad"  # noqa: E731
        self.k_paper.set(_eur(rs["equity"]), f"{_pct(rs['rend'])} dall'inizio, {p['mesi']} mesi", up(rs["rend"]))
        self.k_vs.set(f"{gap:+.2f} punti".replace(".", ","), f"buy & hold {_pct(rb['rend'])}", up(gap))
        self.pk["s_eq"].set(_eur(rs["equity"]), _pct(rs["rend"]), up(rs["rend"]))
        self.pk["b_eq"].set(_eur(rb["equity"]), _pct(rb["rend"]), up(rb["rend"]))
        self.pk["s_dd"].set(_pct(rs["max_dd"], False), f"buy & hold {_pct(rb['max_dd'], False)}")
        self.pk["fees"].set(_eur(rs["fees"]), f"buy & hold {_eur(rb['fees'])}")
        series = [("Strategia", p["strategia"], pal["accent"]), ("Buy & hold", p["buyhold"], pal["series2"])]
        self.ov_chart.set_data(p["date"], series)
        self.paper_chart.set_data(p["date"], series)
        self.paper_dd.set_data(p["date"], [("Strategia", drawdown(p["strategia"]), pal["accent"]),
                                           ("Buy & hold", drawdown(p["buyhold"]), pal["series2"])],
                               fill_zero=True)
        _fill(self.paper_pos, [[x["conto"], x["ticker"], x["qty"], x["prezzo"], x["valore"], x["peso"]]
                               for x in p["posizioni"]])
        _fill(self.paper_ops, [[x["conto"], x["data"], x["ticker"], x["qty"], x["prezzo"], x["fee"]]
                               for x in p["operazioni"]])

    def _ibkr(self, s: dict) -> None:
        pal, b, lv, eq, sig = self.pal, s["broker"], s["live"], s["equity"], s["segnale"]
        if eq:
            self.k_equity.set(_eur(eq["equity"]), f"drawdown {eq['drawdown_pct']:.1f}% · {eq['scritto'][:10]}",
                              "bad" if eq["drawdown_pct"] >= 15 else None)
            self.ik["eq"].set(_eur(eq["equity"]), f"drawdown {eq['drawdown_pct']:.1f}%, letta il "
                                                  f"{eq['scritto'].replace('T', ' ')}")
        else:
            self.k_equity.set("-", "run_live.py non ha ancora girato")
            self.ik["eq"].set("-", "nessuna esecuzione nel log")
        self.k_signal.set(sig["data"] if sig else "-",
                          ", ".join(f"{t} {w:.0%}" for t, w in sig["pesi"].items()) if sig
                          else "nessun segnale nel log")
        st = (lv.get("state") if not _err(lv) else None) or {}
        self.ik["peak"].set(_eur(st.get("peak_equity")), "base per il drawdown del kill-switch")
        self.ik["reb"].set(st.get("last_rebalance", "mai"), "al massimo uno al mese")
        if b and not _err(b):
            r = b["rischio"]
            self.ik["risk"].set(f"DD {r.get('max_drawdown', 0):.0%}",
                                f"oppure equity sotto {_eur(r.get('min_equity'), 0)}; "
                                f"max {r.get('max_orders_per_run')} ordini per esecuzione")
        h = s["storico_equity"] if isinstance(s["storico_equity"], list) else []
        self.ibkr_chart.set_data([x["quando"][:10] for x in h],
                                 [("Equity", [x["equity"] for x in h], pal["accent"])])
        o = s["ordini"]
        rows = [] if _err(o) else [[r["quando"][:16].replace("T", " "), r["simbolo"], r["lato"], r["qty"],
                                    r["limite"], r["stato"], r["eseguite"]] for r in o]
        tones = {(i, 5): ("good" if r[5] == "Filled" else "bad") for i, r in enumerate(rows)}
        _fill(self.orders, rows, tones, pal)

    def _reports(self, rep) -> None:
        self.reports_data = rep if isinstance(rep, list) else []
        cur = self.rep_sel.currentText()
        self.rep_sel.blockSignals(True)
        self.rep_sel.clear()
        for r in self.reports_data:
            cap = r.get("capitale")
            self.rep_sel.addItem(f"{r['id']} · {_eur(cap, 0) if cap else '?'}")
        if cur and self.rep_sel.findText(cur) >= 0:
            self.rep_sel.setCurrentText(cur)
        self.rep_sel.blockSignals(False)
        self._show_report(_err(rep))

    def _show_report(self, error: str | None = None) -> None:
        pal = self.pal
        i = self.rep_sel.currentIndex()
        r = self.reports_data[i] if 0 <= i < len(self.reports_data) else None
        if not r or "serie" not in r:
            self.rep_verdict.setText(f"Report non leggibili: {error}" if error else
                                     (r.get("errore") or "Report incompleto") if r else
                                     "Nessun backtest: lancialo dalla Panoramica.")
            self.rep_crit.setText("")
            _tone(self.rep_verdict_card, None)
            _tone(self.rep_verdict, None)
            for ch in (self.rep_chart, self.rep_dd):
                ch.set_data([], [])
            for k in self.rk.values():
                k.set("-")
            self.rep_meta.setText("")
            return
        ok = r["superato"]
        self.rep_verdict.setText("Criterio superato" if ok else
                                 "Criterio NON superato: la strategia non batte il buy & hold")
        self.rep_crit.setText(f"Criterio fissato prima dei risultati: {r['criterio']}.")
        _tone(self.rep_verdict_card, "good" if ok else "bad")
        _tone(self.rep_verdict, "good" if ok else "bad")
        gap = (r["cagr_strategia"] or 0) - (r["cagr_buyhold"] or 0)
        self.rk["cagr"].set(_pct(r["cagr_strategia"], False),
                            f"{gap:+.2f} punti sul buy & hold".replace(".", ","),
                            "good" if gap >= 0 else "bad")
        self.rk["cagr_b"].set(_pct(r["cagr_buyhold"], False), "stesso periodo")
        self.rk["dd"].set(_pct(r["dd_strategia"], False), f"buy & hold {_pct(r['dd_buyhold'], False)}")
        self.rk["fees"].set(_eur(r["commissioni"]), "pagate nel walk-forward")
        sv = r["serie"]
        self.rep_chart.set_data(sv["date"], [("Strategia", sv["strategia"], pal["accent"]),
                                             ("Buy & hold", sv["buyhold"], pal["series2"])])
        self.rep_dd.set_data(sv["date"], [("Strategia", sv["dd_strategia"], pal["accent"]),
                                          ("Buy & hold", sv["dd_buyhold"], pal["series2"])], fill_zero=True)
        self.rep_meta.setText(f"Generato {str(r.get('quando') or '-').replace('T', ' ')} · config "
                              f"{r.get('config')} · commit {(r.get('commit') or '-')[:7]}"
                              f"{' + modifiche locali' if r.get('modifiche_locali') else ''} · "
                              f"sha256 prezzi {(r.get('sha256_close') or '-')[:12]}")

    # ------------------------------------------------------------------ azioni
    def _config_changed(self, _name: str) -> None:
        self.plan = None                     # un piano vale solo per il config con cui è nato
        self.refresh()

    def _busy(self, busy: bool) -> None:
        for b in self.buttons.values():
            b.setEnabled(not busy)
        self.cfg.setEnabled(not busy)
        ready = self.plan is not None and self.plan["config"] == self.cfg.currentText()
        self.exec_btn.setEnabled(not busy and self.cfg_paper and ready and not self.kill_on)
        self.exec_btn.setObjectName("primary" if self.exec_btn.isEnabled() else "secondary")
        self.exec_btn.style().unpolish(self.exec_btn)
        self.exec_btn.style().polish(self.exec_btn)
        if self.kill_on:
            txt = "Bloccato: KILL attivo."
        elif not self.cfg_paper:
            txt = "Disattivato: la porta di questo config non è paper."
        elif not ready:
            txt = "Prima calcola il piano con il dry-run (passo 1)."
        else:
            n = len(self.plan["righe"])
            txt = f"Piano pronto: {n} ordin{'e' if n == 1 else 'i'}. Ti chiede conferma prima di inviare."
        self.exec_desc.setText(txt)
        self.kill_btn.setEnabled(not self.kill_on)
        self.kill_desc.setText("KILL già attivo: il bot live è fermo." if self.kill_on else
                               "Ferma il bot live creando il file KILL. Si toglie solo a mano.")

    def run_action(self, key: str) -> None:
        self._start(key, actions.command(key, self.cfg.currentText()))

    def execute(self) -> None:
        config = self.cfg.currentText()
        if self.proc is not None or not self.plan or self.plan["config"] != config:
            return
        try:
            cfg = yaml.safe_load((self.root / config).read_text()) or {}   # riletto ora dal disco
        except (OSError, yaml.YAMLError) as e:
            QMessageBox.warning(self, "Config", f"{config} non leggibile: {e}")
            return
        port = (cfg.get("broker") or {}).get("port")
        if port not in actions.PAPER_PORTS:
            QMessageBox.warning(self, "Esecuzione bloccata",
                                f"Porta {port} non paper: dall'app si eseguono ordini solo su paper.")
            return
        if (self.root / "KILL").exists():
            QMessageBox.warning(self, "Esecuzione bloccata", "KILL presente: il bot è fermo.")
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Eseguire gli ordini sul conto paper?")
        box.setText(f"Config {config}, porta {port} (paper). Piano dell'ultimo dry-run:\n\n"
                    + "\n".join(self.plan["righe"]))
        box.setInformativeText("run_live.py --execute ricalcola il piano con prezzi e posizioni di "
                               "adesso, quindi può differire da quello sopra. Tutti i controlli di "
                               "live.py (kill-switch, limite ordini, un ribilanciamento al mese) "
                               "restano attivi. La borsa deve essere aperta (BVME 9:00-17:30).")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        confirmed = box.exec() == QMessageBox.StandardButton.Yes
        if not confirmed:
            return
        self.plan = None                     # ogni esecuzione richiede un nuovo dry-run
        self._start("execute", actions.execute_command(config, cfg, confirmed=confirmed))

    def _start(self, key: str, argv: list[str]) -> None:
        if self.proc is not None:
            return
        self.buf = ""
        self.run_config = self.cfg.currentText()
        self.output.appendPlainText(f"\n$ {' '.join(argv[1:])}   ({self.root})\n")
        self.nav.setCurrentRow(PAGES.index("Attività"))
        p = QProcess(self)
        p.setWorkingDirectory(str(self.root))
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")          # output riga per riga, non a fine processo
        p.setProcessEnvironment(env)
        p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        p.readyReadStandardOutput.connect(lambda: self._read(p))
        p.finished.connect(lambda code, _st: self._done(key, code))
        p.errorOccurred.connect(lambda e: self.output.appendPlainText(f"[errore avvio: {e}]"))
        self.proc = p
        self.run_lbl.setText(RUNNING.get(key, key) + "...")
        self.progress.show()
        self._busy(True)
        p.start(argv[0], argv[1:])

    def _read(self, p: QProcess) -> None:
        txt = bytes(p.readAllStandardOutput()).decode("utf-8", errors="replace")
        self.buf += txt
        self.output.moveCursor(self.output.textCursor().MoveOperation.End)
        self.output.insertPlainText(txt)

    def _done(self, key: str, code: int) -> None:
        self.output.appendPlainText(f"\n[{key} terminato, codice {code}]")
        if key == "dryrun":
            self.plan = ({"config": self.run_config, "righe": actions.parse_plan(self.buf)}
                         if actions.dryrun_ready(self.buf, code) else None)
            self.output.appendPlainText(
                "[piano pronto: torna alla Panoramica per eseguirlo (passo 2)]" if self.plan else
                "[nessun piano da eseguire: 'Esegui ordini' resta disattivato]")
        self.proc = None
        self.progress.hide()
        self.run_lbl.setText("Ultima azione riuscita" if code == 0 else
                             f"Ultima azione fallita (codice {code}): vedi Attività")
        self.refresh()

    def kill(self) -> None:
        reason, ok = QInputDialog.getText(
            self, "Attiva KILL",
            "Il bot live non invierà più ordini finché non cancelli a mano il file KILL.\n"
            "Motivo (facoltativo):")
        if not ok:
            return
        if actions.activate_kill(self.root, reason.strip()):
            QMessageBox.information(self, "KILL", "File KILL creato.")
        else:
            QMessageBox.information(self, "KILL", "KILL era già presente: non l'ho modificato.")
        self.refresh()

    def open_dashboard(self) -> None:
        f = self.root / "dashboard.html"
        if not f.exists():
            QMessageBox.information(self, "Dashboard", "dashboard.html non esiste: lancia prima il backtest.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(f)))

    def closeEvent(self, ev) -> None:
        if self.proc is not None:
            if QMessageBox.question(self, "Script in corso",
                                    "Uno script sta ancora girando. Chiudere e interromperlo?") \
                    != QMessageBox.StandardButton.Yes:
                ev.ignore()
                return
            self.proc.kill()
            self.proc.waitForFinished(3000)
        ev.accept()


def main(argv: list[str] | None = None) -> int:
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("trading-bot")
    app.setDesktopFileName("trading-bot")
    app.setStyle("Fusion")                  # stesso aspetto su KDE, GNOME e window manager
    app.setWindowIcon(QIcon.fromTheme("trading-bot", QIcon(str(ICON))))
    w = Window()
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
