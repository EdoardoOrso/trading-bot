"""Temi dell'app desktop: scuro e chiaro, palette calda (terracotta su grigi caldi).

Un solo foglio di stile (QSS) con i colori come variabili: per cambiare un colore si
tocca solo PALETTES. Niente Qt qui, così si può importare anche senza PySide6.
"""
from __future__ import annotations

from string import Template

PALETTES = {
    "scuro": {
        "bg": "#1f1e1d", "side": "#262624", "card": "#30302e", "card2": "#393835",
        "border": "#43423e", "text": "#f5f4ef", "text2": "#c2c0b6", "muted": "#8d8b82",
        "accent": "#d97757", "accent_hover": "#e3896b", "accent_press": "#c4643f",
        "on_accent": "#ffffff", "good": "#8cbf7a", "warn": "#e3a948", "bad": "#ec6a5a",
        "series2": "#8fa9cc", "select": "#4a3a33",
    },
    "chiaro": {
        "bg": "#faf9f5", "side": "#f0eee6", "card": "#ffffff", "card2": "#f4f2eb",
        "border": "#e2dfd4", "text": "#1f1e1d", "text2": "#55534d", "muted": "#8a8880",
        "accent": "#c96442", "accent_hover": "#b85a3b", "accent_press": "#a14d31",
        "on_accent": "#ffffff", "good": "#3f7f35", "warn": "#a46a00", "bad": "#b8392b",
        "series2": "#5b7ba8", "select": "#f3ddd2",
    },
}
DEFAULT = "scuro"

SERIF = '"Tiempos Text", "Source Serif 4", "Noto Serif", "DejaVu Serif", Georgia, serif'

QSS = Template("""
* { font-size: 10.5pt; }
QMainWindow, QWidget#page, QStackedWidget { background: $bg; color: $text; }
QWidget { color: $text; }
QToolTip { background: $card2; color: $text; border: 1px solid $border; padding: 6px; }

QFrame#sidebar { background: $side; border-right: 1px solid $border; }
QLabel#brand { font-family: $serif; font-size: 17pt; color: $text; }
QLabel#brandSub { color: $muted; font-size: 9pt; }
QLabel#sideLabel { color: $muted; font-size: 8.5pt; text-transform: uppercase;
                   letter-spacing: 1px; margin-top: 8px; }
QListWidget#nav { background: transparent; border: none; outline: 0; }
QListWidget#nav::item { padding: 9px 12px; border-radius: 8px; margin: 1px 0; color: $text2; }
QListWidget#nav::item:hover { background: $card; color: $text; }
QListWidget#nav::item:selected { background: $select; color: $text; font-weight: 600; }

QLabel#title { font-family: $serif; font-size: 20pt; color: $text; }
QLabel#subtitle { color: $text2; }
QLabel#section { font-family: $serif; font-size: 13pt; color: $text; margin-top: 6px; }
QLabel#hint { color: $muted; }
QLabel#empty { color: $muted; padding: 24px; font-style: italic; }

QFrame#card { background: $card; border: 1px solid $border; border-radius: 12px; }
QFrame#card[tone="good"] { border-left: 4px solid $good; }
QFrame#card[tone="warn"] { border-left: 4px solid $warn; }
QFrame#card[tone="bad"]  { border-left: 4px solid $bad; }
QFrame#card[tone="accent"] { border-left: 4px solid $accent; }
QLabel#kpiLabel { color: $muted; font-size: 9pt; }
QLabel#kpiValue { font-family: $serif; font-size: 17pt; color: $text; }
QLabel#kpiNote { color: $text2; font-size: 9pt; }
QLabel#cardTitle { font-weight: 600; font-size: 11pt; }
QLabel#cardText { color: $text2; }
QLabel#banner { font-weight: 600; font-size: 11.5pt; }
QLabel[tone="good"] { color: $good; }
QLabel[tone="warn"] { color: $warn; }
QLabel[tone="bad"]  { color: $bad; }
QLabel#step { background: $card2; color: $text2; border-radius: 11px; min-width: 22px;
              max-width: 22px; min-height: 22px; max-height: 22px; font-weight: 600; }

QPushButton { background: $card2; color: $text; border: 1px solid $border; border-radius: 8px;
              padding: 7px 14px; }
QPushButton:hover { border-color: $accent; }
QPushButton:pressed { background: $border; }
QPushButton:disabled { color: $muted; background: transparent; border-color: $border; }
QPushButton#primary { background: $accent; color: $on_accent; border: 1px solid $accent;
                      font-weight: 600; }
QPushButton#primary:hover { background: $accent_hover; border-color: $accent_hover; }
QPushButton#primary:pressed { background: $accent_press; }
QPushButton#primary:disabled { background: $card2; color: $muted; border-color: $border; }
QPushButton#danger { background: transparent; color: $bad; border: 1px solid $bad; font-weight: 600; }
QPushButton#danger:hover { background: $bad; color: $on_accent; }
QPushButton#ghost { background: transparent; border: none; color: $text2; text-align: left;
                    padding: 6px 4px; }
QPushButton#ghost:hover { color: $accent; }

QComboBox { background: $card; border: 1px solid $border; border-radius: 8px; padding: 5px 10px; }
QComboBox:hover { border-color: $accent; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox::down-arrow { image: url("$arrow"); width: 10px; height: 10px; }
QComboBox QAbstractItemView { background: $card; border: 1px solid $border;
                              selection-background-color: $select; selection-color: $text; }

QTableWidget { background: $card; alternate-background-color: $card2; border: 1px solid $border;
               border-radius: 10px; gridline-color: transparent;
               selection-background-color: $select; selection-color: $text; }
QTableWidget::item { padding: 4px 8px; }
QHeaderView::section { background: $card; color: $muted; border: none;
                       border-bottom: 1px solid $border; padding: 6px 8px; font-weight: 600; }
QTableCornerButton::section { background: $card; border: none; }

QPlainTextEdit { background: $card; border: 1px solid $border; border-radius: 10px; padding: 8px;
                 font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace; font-size: 9.5pt;
                 selection-background-color: $select; selection-color: $text; }

QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $border; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: $muted; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $border; border-radius: 4px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }

QStatusBar { background: $side; color: $muted; border-top: 1px solid $border; }
QProgressBar { background: $card2; border: none; border-radius: 3px; max-height: 6px; }
QProgressBar::chunk { background: $accent; border-radius: 3px; }
QMessageBox, QInputDialog { background: $card; }
QLineEdit { background: $bg; border: 1px solid $border; border-radius: 6px; padding: 5px; }
QLineEdit:focus { border-color: $accent; }
""")


def palette(name: str) -> dict:
    return PALETTES.get(name, PALETTES[DEFAULT])


ARROW_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10" viewBox="0 0 10 10">'
             '<path d="M1 3 L5 7 L9 3" fill="none" stroke="{color}" stroke-width="1.6" '
             'stroke-linecap="round" stroke-linejoin="round"/></svg>')


def arrow_svg(name: str) -> str:
    """Freccia del menu a tendina nel colore del tema (QSS accetta immagini solo da file)."""
    return ARROW_SVG.format(color=palette(name)["text2"])


def stylesheet(name: str, arrow: str = "") -> str:
    """arrow: percorso del file SVG della freccia (vedi arrow_svg); vuoto = freccia di Qt."""
    css = QSS.substitute(palette(name), serif=SERIF, arrow=arrow.replace("\\", "/"))
    return css if arrow else css.replace('QComboBox::down-arrow { image: url(""); width: 10px; height: 10px; }', "")
