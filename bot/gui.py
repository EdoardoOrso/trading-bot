"""App desktop del bot (PySide6 / Qt). Dipendenza opzionale: pip install -r requirements-gui.txt

  python run_gui.py                 # oppure dal menu, dopo tools/install_desktop.sh

Mostra lo stato letto da bot/status.py e lancia le azioni di bot/actions.py come processi
separati (QProcess): l'interfaccia non si blocca, l'output dello script compare nella scheda
"Output" e un solo script alla volta può girare. Niente qui parla con IBKR: anche
"Esegui ordini (paper)" lancia run_live.py --execute, con tutti i controlli di bot/live.py,
e in più l'app lo permette solo dopo un dry-run riuscito, con conferma e su porta paper.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont
import yaml
from PySide6.QtWidgets import (QApplication, QComboBox, QFormLayout, QHBoxLayout, QHeaderView,
                               QInputDialog, QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
                               QPushButton, QTableWidget, QTableWidgetItem, QTabWidget,
                               QVBoxLayout, QWidget)

from . import actions
from .status import snapshot

ROOT = Path(__file__).resolve().parent.parent
REFRESH_MS = 30_000
RED, GREEN, AMBER = "#dc3c3d", "#0aac23", "#d9a400"


def _eur(v) -> str:
    return "-" if v is None else f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def _pct(v) -> str:
    return "-" if v is None else f"{v:+.2f}%".replace(".", ",")


def _table(headers: list[str]) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(False)
    return t


def _fill(t: QTableWidget, rows: list[list]) -> None:
    t.setRowCount(len(rows))
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            it = QTableWidgetItem("-" if v is None else str(v))
            if isinstance(v, (int, float)):
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            t.setItem(i, j, it)


def _err(sec) -> str | None:
    return sec.get("errore") if isinstance(sec, dict) else None


class Window(QMainWindow):
    def __init__(self, root: Path = ROOT):
        super().__init__()
        self.root = root
        self.proc: QProcess | None = None
        self.buf = ""                       # output dello script in corso
        self.plan: dict | None = None       # ultimo dry-run riuscito: {"config", "righe"}
        self.cfg_paper = False              # il config scelto ha una porta paper?
        self.setWindowTitle("trading-bot")
        self.resize(1100, 720)

        # --- barra comandi ---
        self.cfg = QComboBox()
        self.cfg.addItems(actions.configs(root) or ["config.yaml"])
        self.cfg.currentTextChanged.connect(self._config_changed)
        self.buttons: dict[str, QPushButton] = {}
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Config:"))
        bar.addWidget(self.cfg)
        for key, label in (("paper", "Aggiorna paper"), ("backtest", "Backtest"),
                           ("dryrun", "Dry-run IBKR")):
            b = QPushButton(label)
            b.setToolTip(actions.ACTIONS[key])
            b.clicked.connect(lambda _=False, k=key: self.run_action(k))
            bar.addWidget(b)
            self.buttons[key] = b
        self.exec_btn = QPushButton("Esegui ordini (paper)")
        self.exec_btn.setToolTip("run_live.py --execute: solo porta paper, dopo un dry-run e una conferma")
        self.exec_btn.clicked.connect(self.execute)
        self.exec_btn.setEnabled(False)
        bar.addWidget(self.exec_btn)
        self.kill_btn = QPushButton("Attiva KILL")
        self.kill_btn.setToolTip("Ferma il bot live: crea il file KILL (si toglie a mano)")
        self.kill_btn.clicked.connect(self.kill)
        bar.addWidget(self.kill_btn)
        bar.addStretch(1)
        dash = QPushButton("Apri dashboard")
        dash.clicked.connect(self.open_dashboard)
        bar.addWidget(dash)
        ref = QPushButton("Aggiorna")
        ref.clicked.connect(self.refresh)
        bar.addWidget(ref)

        self.banner = QLabel()
        self.banner.setWordWrap(True)
        self.banner.setMargin(8)

        # --- schede ---
        self.tabs = QTabWidget()
        self.state_form = QFormLayout()
        w = QWidget()
        w.setLayout(self.state_form)
        self.tabs.addTab(w, "Stato")

        pw = QWidget()
        pl = QVBoxLayout(pw)
        self.paper_lbl = QLabel()
        self.paper_lbl.setWordWrap(True)
        self.paper_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.paper_pos = _table(["conto", "ticker", "quote", "prezzo", "valore €", "peso %"])
        self.paper_ops = _table(["conto", "data", "ticker", "quote", "prezzo", "commissione €"])
        pl.addWidget(self.paper_lbl)
        pl.addWidget(QLabel("Posizioni"))
        pl.addWidget(self.paper_pos)
        pl.addWidget(QLabel("Ultime operazioni"))
        pl.addWidget(self.paper_ops)
        self.tabs.addTab(pw, "Paper simulato")

        self.orders = _table(["quando", "simbolo", "lato", "quote", "limite", "stato", "eseguite"])
        self.tabs.addTab(self.orders, "Ordini IBKR")

        self.reports = _table(["report", "config", "CAGR strategia", "CAGR B&H", "max DD strategia",
                               "max DD B&H", "commissioni €", "criterio", "quando", "commit"])
        self.tabs.addTab(self.reports, "Backtest")

        mono = QFont("monospace")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setFont(mono)
        self.tabs.addTab(self.log, "Log")
        self.output = QPlainTextEdit(readOnly=True)
        self.output.setFont(mono)
        self.tabs.addTab(self.output, "Output")

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.addLayout(bar)
        lay.addWidget(self.banner)
        lay.addWidget(self.tabs, 1)
        self.setCentralWidget(central)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(REFRESH_MS)
        self.refresh()

    # ------------------------------------------------------------------ lettura
    def refresh(self) -> None:
        s = snapshot(self.root, self.cfg.currentText())
        b = s["broker"]
        self.cfg_paper = bool(b) and not _err(b) and b["paper"]
        self._busy(self.proc is not None)
        self._banner(s)
        self._state(s)
        self._paper(s["paper"])
        o = s["ordini"]
        _fill(self.orders, [] if _err(o) else
              [[r["quando"][:19], r["simbolo"], r["lato"], r["qty"], r["limite"], r["stato"],
                r["eseguite"]] for r in o])
        self._reports(s["report"])
        self.log.setPlainText("\n".join(s["log"]) or "logs/bot.log non esiste ancora.")
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())
        self.statusBar().showMessage(f"Letto alle {s['letto'][11:]}  ·  {s['root']}")

    def _banner(self, s: dict) -> None:
        lv, b = s["live"], s["broker"]
        if _err(lv) is None and lv["kill"]:
            txt, col = f"KILL ATTIVO dal {lv['kill_dal']}: {lv['kill_testo']}", RED
        elif b is None or _err(b):
            txt, col = f"Config {s['config']} non leggibile: {_err(b) or 'manca'}", AMBER
        elif not b["paper"]:
            txt = (f"Porta {b['porta']} = conto REALE, allow_live={b['allow_live']}. "
                   + ("run_live.py si rifiuta di partire." if b["live_bloccato"] else
                      "ATTENZIONE: con --execute invierebbe ordini veri."))
            col = AMBER if b["live_bloccato"] else RED
        else:
            txt, col = f"Porta {b['porta']} (paper), allow_live={b['allow_live']}. Nessun KILL.", GREEN
        self.banner.setText(txt)
        self.banner.setStyleSheet(f"background:{col};color:white;font-weight:bold;border-radius:4px")

    def _state(self, s: dict) -> None:
        f = self.state_form
        while f.rowCount():
            f.removeRow(0)
        b, lv, sig, eq = s["broker"], s["live"], s["segnale"], s["equity"]
        if b and not _err(b):
            r = b["rischio"]
            f.addRow("Limiti di rischio:", QLabel(
                f"drawdown max {r.get('max_drawdown', 0):.0%}, equity minima {r.get('min_equity')} €, "
                f"max {r.get('max_orders_per_run')} ordini per esecuzione"))
        if _err(lv):
            f.addRow("state.json:", QLabel(_err(lv)))
        else:
            st = lv["state"] or {}
            f.addRow("Ultimo ribilanciamento:", QLabel(st.get("last_rebalance", "mai")))
            f.addRow("Massimo equity:", QLabel(_eur(st.get("peak_equity"))))
        f.addRow("Ultima equity dal broker:", QLabel(
            f"{_eur(eq['equity'])}, drawdown {eq['drawdown_pct']:.1f}% (letta il {eq['scritto']})"
            if eq else "nessuna (run_live.py non ha ancora girato)"))
        f.addRow("Ultimo segnale:", QLabel(
            f"al {sig['data']}: " + ", ".join(f"{t} {w:.0%}" for t, w in sig["pesi"].items())
            if sig else "nessuno nel log"))
        f.addRow("", QLabel("Le posizioni reali su IBKR non sono salvate su file: "
                            "le mostra il dry-run nella scheda Output."))

    def _paper(self, p) -> None:
        if p is None:
            self.paper_lbl.setText("Nessuna simulazione: premi 'Aggiorna paper' per crearla.")
            _fill(self.paper_pos, [])
            _fill(self.paper_ops, [])
            return
        if _err(p):
            self.paper_lbl.setText(f"paper/state.json non leggibile: {_err(p)}")
            return
        rs, rb = p["r_strategia"], p["r_buyhold"]
        self.paper_lbl.setText(
            f"Dal {p['start']} all'ultimo giorno {p['last_date'] or '-'} ({p['mesi']} mesi), "
            f"capitale {_eur(p['capitale'])}, config {p.get('config')}\n"
            f"Strategia: {_eur(rs['equity'])} ({_pct(rs['rend'])}), max DD {_pct(rs['max_dd'])}, "
            f"commissioni {_eur(rs['fees'])}\n"
            f"Buy & hold {p['bench']}: {_eur(rb['equity'])} ({_pct(rb['rend'])}), "
            f"max DD {_pct(rb['max_dd'])}, commissioni {_eur(rb['fees'])}\n"
            "Con un ribilanciamento al mese servono anni prima che il confronto dica qualcosa.")
        _fill(self.paper_pos, [[x["conto"], x["ticker"], x["qty"], x["prezzo"], x["valore"], x["peso"]]
                               for x in p["posizioni"]])
        _fill(self.paper_ops, [[x["conto"], x["data"], x["ticker"], x["qty"], x["prezzo"], x["fee"]]
                               for x in p["operazioni"]])

    def _reports(self, rep) -> None:
        if _err(rep):
            _fill(self.reports, [[f"errore: {_err(rep)}"]])
            return
        _fill(self.reports, [[r["id"], r.get("config"), r.get("cagr_strategia"), r.get("cagr_buyhold"),
                              r.get("dd_strategia"), r.get("dd_buyhold"), r.get("commissioni"),
                              {True: "superato", False: "NON superato"}.get(r.get("superato"),
                                                                          r.get("errore")),
                              r.get("quando"), (r.get("commit") or "")[:7]] for r in rep])

    # ------------------------------------------------------------------ azioni
    def _config_changed(self, _name: str) -> None:
        self.plan = None                     # un piano vale solo per il config con cui è nato
        self._busy(False)
        self.refresh()

    def _busy(self, busy: bool) -> None:
        for b in self.buttons.values():
            b.setEnabled(not busy)
        self.cfg.setEnabled(not busy)
        self.exec_btn.setEnabled(not busy and self.cfg_paper and self.plan is not None
                                 and self.plan["config"] == self.cfg.currentText())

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
        self.tabs.setCurrentWidget(self.output)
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
            if self.plan is None:
                self.output.appendPlainText("[nessun piano da eseguire: 'Esegui ordini' resta disattivato]")
        self.proc = None
        self._busy(False)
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
    w = Window()
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
