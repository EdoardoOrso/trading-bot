"""Grafico a linee leggero disegnato con QPainter (nessuna dipendenza oltre a PySide6).

Asse x = indice dei punti con le date come etichette, asse y con 4 righe di griglia.
Passando il mouse sopra compare una linea verticale con data e valori di ogni serie.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget


def _nice_step(span: float, n: int = 4) -> float:
    """Passo "tondo" (1, 2, 2.5, 5 x 10^k) per avere circa n righe di griglia."""
    if span <= 0:
        return 1.0
    raw = span / n
    mag = 10 ** math.floor(math.log10(raw))
    return min((m * mag for m in (1, 2, 2.5, 5, 10)), key=lambda st: abs(math.log(st / raw)))


class LineChart(QWidget):
    def __init__(self, fmt=lambda v: f"{v:,.0f}", empty: str = "Nessun dato", parent=None):
        super().__init__(parent)
        self.fmt = fmt
        self.empty = empty
        self.labels: list[str] = []
        self.series: list[tuple[str, list[float], str]] = []
        self.fill_zero = False
        self.colors = {"text": "#888", "grid": "#444", "bg": "#000", "tip": "#333"}
        self.hover: int | None = None
        self.setMouseTracking(True)
        self.setMinimumHeight(220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_colors(self, text: str, grid: str, tip: str) -> None:
        self.colors.update(text=text, grid=grid, tip=tip)
        self.update()

    def set_data(self, labels: list[str], series: list[tuple[str, list[float], str]],
                 fill_zero: bool = False) -> None:
        """series: [(nome, valori, colore)]; fill_zero colora l'area tra la linea e lo zero."""
        self.labels = list(labels)
        self.series = [(n, [float(v) for v in vals], c) for n, vals, c in series
                       if len(vals) == len(labels)]
        self.fill_zero = fill_zero
        self.hover = None
        self.update()

    # -------------------------------------------------------------- geometria
    def _plot_rect(self, fm: QFontMetrics) -> QRectF:
        left = max(fm.horizontalAdvance(self.fmt(v)) for v in self._ticks()) + 14 if self.series else 40
        return QRectF(left, 28, max(10, self.width() - left - 12), max(10, self.height() - 28 - 26))

    def _range(self) -> tuple[float, float]:
        vals = [v for _, vs, _ in self.series for v in vs]
        lo, hi = min(vals), max(vals)
        if self.fill_zero:
            hi = max(hi, 0.0)
        if hi == lo:
            hi, lo = hi + 1, lo - 1
        pad = (hi - lo) * 0.06
        return lo - (0 if self.fill_zero and lo == 0 else pad), hi + (0 if self.fill_zero and hi == 0 else pad)

    def _ticks(self) -> list[float]:
        lo, hi = self._range()
        step = _nice_step(hi - lo)
        t = math.ceil(lo / step - 1e-9) * step
        out = []
        while t <= hi + step * 1e-9:
            out.append(round(t, 10))
            t += step
        return out or [lo, hi]

    def _xy(self, r: QRectF, i: int, v: float, lo: float, hi: float) -> QPointF:
        n = max(1, len(self.labels) - 1)
        return QPointF(r.left() + r.width() * i / n, r.bottom() - r.height() * (v - lo) / (hi - lo))

    # -------------------------------------------------------------- disegno
    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = QFont(self.font())
        f.setPointSizeF(max(7.5, f.pointSizeF() - 1.5))
        p.setFont(f)
        fm = QFontMetrics(f)
        text, grid = QColor(self.colors["text"]), QColor(self.colors["grid"])
        if not self.series or len(self.labels) < 2:
            p.setPen(text)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.empty)
            return
        r = self._plot_rect(fm)
        lo, hi = self._range()

        # griglia ed etichette y
        for t in self._ticks():
            y = self._xy(r, 0, t, lo, hi).y()
            p.setPen(QPen(grid, 1, Qt.PenStyle.DashLine if t else Qt.PenStyle.SolidLine))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(text)
            p.drawText(QRectF(0, y - 8, r.left() - 8, 16),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self.fmt(t))
        # etichette x: prima, metà, ultima
        for i, al in ((0, Qt.AlignmentFlag.AlignLeft), (len(self.labels) // 2, Qt.AlignmentFlag.AlignHCenter),
                      (len(self.labels) - 1, Qt.AlignmentFlag.AlignRight)):
            x = self._xy(r, i, lo, lo, hi).x()
            w = fm.horizontalAdvance(self.labels[i]) + 4
            x0 = x if al == Qt.AlignmentFlag.AlignLeft else x - w if al == Qt.AlignmentFlag.AlignRight else x - w / 2
            p.drawText(QRectF(x0, r.bottom() + 6, w, 16), al, self.labels[i])

        # serie
        for _name, vals, col in self.series:
            c = QColor(col)
            path = QPainterPath(self._xy(r, 0, vals[0], lo, hi))
            for i, v in enumerate(vals[1:], 1):
                path.lineTo(self._xy(r, i, v, lo, hi))
            if self.fill_zero:
                area = QPainterPath(path)
                zero = min(max(0.0, lo), hi)
                area.lineTo(self._xy(r, len(vals) - 1, zero, lo, hi))
                area.lineTo(self._xy(r, 0, zero, lo, hi))
                area.closeSubpath()
                fc = QColor(c)
                fc.setAlpha(40)
                p.fillPath(area, fc)
            p.setPen(QPen(c, 2))
            p.drawPath(path)

        # legenda
        x = r.left()
        for name, _vals, col in self.series:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(col))
            p.drawRoundedRect(QRectF(x, 9, 10, 10), 3, 3)
            p.setPen(text)
            p.drawText(QPointF(x + 15, 18), name)
            x += 15 + fm.horizontalAdvance(name) + 18

        # tooltip al passaggio del mouse
        if self.hover is not None:
            i = self.hover
            hx = self._xy(r, i, lo, lo, hi).x()
            p.setPen(QPen(grid, 1))
            p.drawLine(QPointF(hx, r.top()), QPointF(hx, r.bottom()))
            lines = [self.labels[i]] + [f"{n}: {self.fmt(v[i])}" for n, v, _ in self.series]
            w = max(fm.horizontalAdvance(s) for s in lines) + 30
            h = fm.height() * len(lines) + 12
            bx = hx + 10 if hx + 10 + w < r.right() else hx - 10 - w
            box = QRectF(bx, r.top() + 4, w, h)
            p.setPen(QPen(grid, 1))
            p.setBrush(QColor(self.colors["tip"]))
            p.drawRoundedRect(box, 6, 6)
            for k, s in enumerate(lines):
                y = box.top() + 6 + fm.ascent() + k * fm.height()
                if k:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(self.series[k - 1][2]))
                    p.drawEllipse(QPointF(box.left() + 12, y - fm.ascent() / 2 + 1), 4, 4)
                    p.drawEllipse(self._xy(r, i, self.series[k - 1][1][i], lo, hi), 4, 4)
                p.setPen(text if not k else QColor(self.colors["text"]).lighter(140))
                p.drawText(QPointF(box.left() + (22 if k else 10), y), s)
        p.end()

    def mouseMoveEvent(self, ev) -> None:
        if not self.series or len(self.labels) < 2:
            return
        r = self._plot_rect(QFontMetrics(self.font()))
        x = ev.position().x()
        if r.left() <= x <= r.right():
            self.hover = round((x - r.left()) / r.width() * (len(self.labels) - 1))
        else:
            self.hover = None
        self.update()

    def leaveEvent(self, _ev) -> None:
        self.hover = None
        self.update()
