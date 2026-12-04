from __future__ import annotations

from PyQt6.QtCore import QAbstractAnimation, QEasingCurve, QObject, QPoint, QPropertyAnimation, QRect, QRectF, Qt, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from ui.theme import C, T, qcol
from ui.widgets import font

MAX_VISIBLE = 4
GAP = 8
BOTTOM_MARGIN = 92
RIGHT_MARGIN = 22
MAX_W = 520
LINE_H = 2.5

_OK = ("✅", "📸", "🔓", "👋", "✔", "✓", "🎉", "🏆")
_WARN = ("⚠", "❌", "✖", "Couldn't", "Could not", "failed", "Failed", "error", "Error")
_INFO = ("⬆", "ℹ", "🔄", "Checking")


def kind_of(text: str) -> str:
    t = str(text)
    if any(t.startswith(p) for p in _OK):
        return "ok"
    if any(t.startswith(p) or p in t[:40] for p in _WARN):
        return "warn"
    if any(t.startswith(p) for p in _INFO):
        return "info"
    return "plain"


def _accent(kind: str) -> str:
    return {"ok": C.GREEN, "warn": C.AMBER, "error": C.RED, "info": C.ACC}.get(kind, C.PRI)


class _Toast(QWidget):
    expired = pyqtSignal()
    clicked = pyqtSignal()

    def __init__(self, parent, text: str, kind: str):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.text, self.kind = text, kind
        self._a = 0.0
        self._p = 1.0
        self._f = font(T.F_LABEL, QFont.Weight.DemiBold)
        self._pulse = 0.0
        self._measure()
        self.anim = QVariantAnimation(self)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.valueChanged.connect(self._on_a)
        self.pulse_anim = QVariantAnimation(self)
        self.pulse_anim.setStartValue(1.0)
        self.pulse_anim.setEndValue(0.0)
        self.pulse_anim.setDuration(420)
        self.pulse_anim.valueChanged.connect(self._on_pulse)
        self.life = QVariantAnimation(self)
        self.life.setStartValue(1.0)
        self.life.setEndValue(0.0)
        self.life.setEasingCurve(QEasingCurve.Type.Linear)
        self.life.valueChanged.connect(self._on_life)
        self.life.finished.connect(self.expired.emit)
        self.leaving = False
        self.hide()

    def _measure(self):
        fm = QFontMetrics(self._f)
        inner = MAX_W - 2 * T.S4 - 10
        r = fm.boundingRect(QRect(0, 0, inner, 400), int(Qt.TextFlag.TextWordWrap), self.text)
        w = min(MAX_W, r.width() + 2 * T.S4 + 10 + 4)
        h = max(38, r.height() + 2 * T.S3 + 2)
        self.setFixedSize(w, h)

    def start(self, ms: int):
        self.life.stop()
        self.life.setDuration(max(300, int(ms)))
        self._p = 1.0
        self.life.start()
        if self.underMouse():
            self.life.pause()

    def stop(self):
        self.life.stop()

    def _on_life(self, v):
        self._p = float(v)
        self.update(QRect(0, self.height() - 6, self.width(), 6))

    def _on_a(self, v):
        self._a = float(v)
        self.update()

    def _on_pulse(self, v):
        self._pulse = float(v)
        self.update()

    def flash(self):
        self.pulse_anim.stop()
        self.pulse_anim.start()

    def fade(self, to: float, ms: int, done=None):
        self.anim.stop()
        self.anim.setStartValue(self._a)
        self.anim.setEndValue(to)
        self.anim.setDuration(ms)
        try:
            self.anim.finished.disconnect()
        except TypeError:
            pass
        if done is not None:
            self.anim.finished.connect(done)
        self.anim.start()

    def enterEvent(self, e):
        if self.life.state() == QAbstractAnimation.State.Running:
            self.life.pause()
        super().enterEvent(e)

    def leaveEvent(self, e):
        if self.life.state() == QAbstractAnimation.State.Paused:
            self.life.resume()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        else:
            super().mousePressEvent(e)

    def paintEvent(self, _):
        if self._a <= 0.01:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setOpacity(min(1.0, self._a))
        W, H = self.width(), self.height()
        col = qcol(_accent(self.kind))
        body = QRectF(0.6, 0.6, W - 1.2, H - 1.2)
        path = QPainterPath()
        path.addRoundedRect(body, T.R_MD, T.R_MD)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(10, 14, 26, 232))
        p.drawPath(path)
        if self._p > 0.0:
            p.save()
            p.setClipPath(path)
            p.setBrush(QColor(col.red(), col.green(), col.blue(), 210))
            p.drawRect(QRectF(0, H - LINE_H, W * self._p, LINE_H))
            p.restore()
        p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), int(90 + 110 * self._pulse)), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        rb = min(float(T.nest(T.R_MD, T.S3, 2)), 1.75)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawRoundedRect(QRectF(T.S3, T.S3, 3.5, H - 2 * T.S3 - LINE_H), rb, rb)
        p.setFont(self._f)
        p.setPen(qcol(C.TEXT))
        p.drawText(QRectF(T.S3 + 12, 0, W - 2 * T.S4 - 8, H - LINE_H), int(Qt.AlignmentFlag.AlignVCenter.value) | int(Qt.AlignmentFlag.AlignLeft.value) | int(Qt.TextFlag.TextWordWrap.value), self.text)


class ToastCenter(QObject):
    def __init__(self, parent_widget: QWidget, area_fn, raise_fn=None):
        super().__init__(parent_widget)
        self._parent = parent_widget
        self._area = area_fn
        self._raise = raise_fn
        self._items: list[_Toast] = []

    def push(self, text: str, kind: str | None = None, ms: int | None = None):
        text = " ".join(str(text).split())
        if not text:
            return
        for t in self._items:
            if t.text == text and not t.leaving:
                t.start(self._life(text, ms))
                t.flash()
                return
        t = _Toast(self._parent, text, kind or kind_of(text))
        t.expired.connect(lambda tt=t: self._dismiss(tt))
        t.clicked.connect(lambda tt=t: self._dismiss(tt))
        self._items.append(t)
        live = [x for x in self._items if not x.leaving]
        while len(live) > MAX_VISIBLE:
            self._dismiss(live.pop(0), fast=True)
        t.show()
        self._lift(t)
        self.relayout(new=t)
        t.fade(1.0, T.D_BASE)
        t.start(self._life(text, ms))

    def relayout(self, new: _Toast | None = None):
        a = self._area()
        if a is None:
            return
        live = [x for x in self._items if not x.leaving]
        y = a.y() + a.height() - BOTTOM_MARGIN
        for t in reversed(live):
            y -= t.height()
            target = QPoint(a.x() + a.width() - RIGHT_MARGIN - t.width(), y)
            if t is new:
                t.move(a.x() + a.width() + 12, target.y())
            self._glide(t, target)
            y -= GAP

    @staticmethod
    def _life(text: str, ms: int | None) -> int:
        return ms if ms else min(6500, 2800 + 40 * len(text))

    def _lift(self, t: _Toast):
        if self._raise is not None:
            self._raise(t)
        else:
            t.raise_()

    @staticmethod
    def _glide(t: _Toast, target: QPoint, ms: int = 260):
        if t.pos() == target:
            return
        a = QPropertyAnimation(t, b"pos", t)
        a.setDuration(ms)
        a.setEndValue(target)
        a.setEasingCurve(QEasingCurve.Type.OutCubic)
        a.start()
        t._glide_anim = a

    def _dismiss(self, t: _Toast, fast: bool = False):
        if t.leaving:
            return
        t.leaving = True
        t.stop()

        def gone():
            t.hide()
            t.deleteLater()
            if t in self._items:
                self._items.remove(t)
            self.relayout()

        self._glide(t, QPoint(t.x() + 70, t.y()), 90 if fast else T.D_FAST + 60)
        t.fade(0.0, 90 if fast else T.D_FAST + 60, gone)
        self.relayout()

#by GDEV4Jarvis
