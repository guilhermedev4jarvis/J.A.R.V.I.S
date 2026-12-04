# Autor: GDEV4Jarvis
# Projeto: JARVIS Clean Slate Protocol
# Auditoria: GDEV4Jarvis`r`n# Protege os filtros de eventos contra widgets Qt já destruídos.

from __future__ import annotations

import math
import random
import re
import time

from PyQt6 import sip
from PyQt6.QtCore import (
    QElapsedTimer, QEasingCurve, QEvent, QObject, QPoint, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer,
    QVariantAnimation,
)
from PyQt6.QtGui import QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QKeySequence, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QAbstractButton, QAbstractSpinBox, QApplication, QComboBox, QLineEdit, QPlainTextEdit, QProxyStyle, QScrollBar,
    QSlider, QStyle, QStyleFactory, QStyleOptionSlider, QTextEdit, QWidget,
)

from ui import theme
from ui.theme import C, T, qcol, read_cfg

_ET = QEvent.Type
_SHOW, _HIDE, _TIP = _ET.Show, _ET.Hide, _ET.ToolTip
_FIN, _FOUT = _ET.FocusIn, _ET.FocusOut
_DISMISS = frozenset((_ET.MouseButtonPress, _ET.KeyPress, _ET.Wheel, _ET.WindowDeactivate))
_WATCH = frozenset((_SHOW, _HIDE, _TIP, _FIN, _FOUT, _ET.Leave)) | _DISMISS

_KEY = re.compile(
    r"^(.*?)(?:\s*[\[(]|\s{2,})((?:Ctrl|Alt|Shift|Win|Cmd|Meta)(?:\+[^\s+\])]+)+|F\d{1,2}|Esc|Space|Tab|Enter|Del)[\])]?\s*$")
_FLAG = {"t": 0.0, "lite": False}
_STATE: dict = {}


def is_lite() -> bool:
    now = time.monotonic()
    if now - _FLAG["t"] > 2.0:
        _FLAG["t"] = now
        _FLAG["lite"] = str(read_cfg().get("quality") or "auto") == "lite"
    return _FLAG["lite"]


def _main_window():
    for w in QApplication.topLevelWidgets():
        if w.isVisible() and hasattr(w, "backdrop") and hasattr(w, "celebration"):
            return w
    return None


class _Glass(QWidget):
    M = 8

    def __init__(self, bubble: bool = False):
        super().__init__(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.bubble = bubble
        self.text = ""
        self.keys: list[str] = []
        self.caps: list[int] = []
        self.f = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
        self.kf = QFont("Segoe UI", 8, QFont.Weight.DemiBold)
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade.setDuration(110)
        self.life = QTimer(self)
        self.life.setSingleShot(True)
        self.life.timeout.connect(self.hide)
        self.owner = None

    def set_content(self, text: str, keys: list[str]):
        self.text, self.keys = text, keys
        tw = QFontMetrics(self.f).horizontalAdvance(text)
        kfm = QFontMetrics(self.kf)
        self.caps = [kfm.horizontalAdvance(k) + 12 for k in keys]
        pad = 24 if self.bubble else 22
        w = pad + tw
        if self.caps:
            w += 10 + sum(self.caps) + 4 * (len(self.caps) - 1)
        h = 26 if self.bubble else 30
        self.body = (max(34, w), h)
        extra = 7 if self.bubble else 0
        self.setFixedSize(self.body[0] + 2 * self.M, self.body[1] + 2 * self.M + extra)

    def show_at(self, pos: QPoint, ms: int = 7000):
        self.move(pos)
        self.life.start(ms)
        if not self.isVisible():
            self.setWindowOpacity(0.0)
            self.show()
            self.fade.stop()
            self.fade.setStartValue(0.0)
            self.fade.setEndValue(1.0)
            self.fade.start()
        else:
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        w, h = self.body
        r = QRectF(self.M, self.M, w, h)
        rad = h / 2 if self.bubble else T.R_SM
        p.setPen(Qt.PenStyle.NoPen)
        for i, a in enumerate((10, 16, 24)):
            g = 6 - i * 2
            p.setBrush(QColor(0, 0, 0, a))
            p.drawRoundedRect(r.adjusted(-g, -g + 3, g, g + 3), rad + g, rad + g)
        if self.bubble:
            p.setBrush(qcol(C.PRI, 245))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(r, rad, rad)
            tail = QPainterPath()
            cx = r.center().x()
            tail.moveTo(cx - 5, r.bottom() - 0.5)
            tail.lineTo(cx + 5, r.bottom() - 0.5)
            tail.lineTo(cx, r.bottom() + 6)
            tail.closeSubpath()
            p.drawPath(tail)
            p.setFont(self.f)
            p.setPen(qcol("#07080f"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.text)
            return
        p.setBrush(qcol(C.PANEL2, 238))
        p.setPen(QPen(QColor(255, 255, 255, 46), 1))
        p.drawRoundedRect(r, rad, rad)
        p.setPen(QPen(QColor(255, 255, 255, 28), 1))
        p.drawLine(QPointF(r.left() + rad, r.top() + 0.5), QPointF(r.right() - rad, r.top() + 0.5))
        fm = QFontMetrics(self.f)
        p.setFont(self.f)
        p.setPen(qcol(C.TEXT))
        x = r.left() + 11
        p.drawText(QRectF(x, r.top(), fm.horizontalAdvance(self.text) + 2, h), Qt.AlignmentFlag.AlignVCenter, self.text)
        x += fm.horizontalAdvance(self.text) + 10
        p.setFont(self.kf)
        for k, cw in zip(self.keys, self.caps):
            kr = QRectF(x, r.top() + (h - 18) / 2, cw, 18)
            p.setBrush(QColor(255, 255, 255, 22))
            p.setPen(QPen(QColor(255, 255, 255, 60), 1))
            p.drawRoundedRect(kr, T.nest(rad, 6, 4), T.nest(rad, 6, 4))
            p.setPen(qcol(C.TEXT_MED))
            p.drawText(kr, Qt.AlignmentFlag.AlignCenter, k)
            x += cw + 4


class _Style(QProxyStyle):
    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.StyleHint.SH_ToolTip_WakeUpDelay:
            return 400
        return super().styleHint(hint, option, widget, returnData)


class _Fade(QObject):
    def __init__(self, sb: QScrollBar):
        super().__init__(sb)
        self.sb = sb
        self.lv = 0
        self.hover = False
        self.tm = QTimer(self)
        self.tm.setSingleShot(True)
        self.tm.timeout.connect(self._step)
        sb.valueChanged.connect(self.poke)
        sb.rangeChanged.connect(self._range)
        sb.installEventFilter(self)

    def _apply(self, lv: int):
        if lv == self.lv:
            return
        self.lv = lv
        sb = self.sb
        sb.setProperty("lv", lv)
        st = sb.style()
        st.unpolish(sb)
        st.polish(sb)
        sb.update()

    def poke(self, *_):
        self._apply(3)
        if not self.hover:
            self.tm.start(850)

    def _range(self, lo, hi):
        if hi > lo and self.lv == 0 and self.sb.isVisible():
            self.poke()

    def _step(self):
        if self.hover or self.sb.isSliderDown():
            self.tm.start(400)
            return
        if self.lv > 0:
            self._apply(self.lv - 1)
            if self.lv > 0:
                self.tm.start(70)

    def eventFilter(self, o, ev):
        t = ev.type()
        if t == _ET.Enter:
            self.hover = True
            self.tm.stop()
            self._apply(3)
        elif t == _ET.Leave:
            self.hover = False
            self.tm.start(500)
        return False


class _SliderWatch(QObject):
    def __init__(self, s: QSlider):
        super().__init__(s)
        self.s = s
        s.setMouseTracking(True)
        s.installEventFilter(self)
        s.valueChanged.connect(self._val)
        self.down = False

    def _handle(self) -> QRect:
        s = self.s
        try:
            o = QStyleOptionSlider()
            s.initStyleOption(o)
            return s.style().subControlRect(QStyle.ComplexControl.CC_Slider, o, QStyle.SubControl.SC_SliderHandle, s)
        except Exception:
            span = max(1, s.maximum() - s.minimum())
            hw = 16
            x = int((s.value() - s.minimum()) / span * max(1, s.width() - hw))
            return QRect(x, 0, hw, s.height())

    def _text(self) -> str:
        unit = self.s.property("unit")
        return f"{self.s.value()}{unit if isinstance(unit, str) else ''}"

    def _show(self, ms: int = 6000):
        if is_lite():
            return
        b = _bubble()
        b.set_content(self._text(), [])
        hr = self._handle()
        g = self.s.mapToGlobal(QPoint(hr.center().x(), hr.top()))
        b.owner = self.s
        b.show_at(QPoint(g.x() - b.width() // 2, g.y() - b.height() + 2), ms)

    def _val(self, *_):
        b = _STATE.get("bubble")
        if b is not None and b.isVisible() and b.owner is self.s:
            self._show()
        elif self.s.isVisible() and self.s.underMouse():
            self._show(900)

    def eventFilter(self, o, ev):
        t = ev.type()
        if t == _ET.MouseMove:
            if not self.down:
                if self._handle().adjusted(-4, -4, 4, 4).contains(ev.position().toPoint()):
                    self._show()
                else:
                    self._hide()
        elif t == _ET.MouseButtonPress:
            self.down = True
            self._show()
        elif t == _ET.MouseButtonRelease:
            self.down = False
            if not self.s.underMouse():
                self._hide()
        elif t in (_ET.Leave, _ET.Hide):
            if not self.down:
                self._hide()
        return False

    def _hide(self):
        b = _STATE.get("bubble")
        if b is not None and b.owner is self.s:
            b.hide()


class _Ring(QWidget):
    def __init__(self):
        super().__init__(None)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.rad = 12.0
        self.cur = None
        self.an = QPropertyAnimation(self, b"geometry", self)
        self.an.setDuration(130)
        self.an.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.hide()

    def place(self, target: QWidget):
        win = target.window()
        if win is None:
            return
        if self.parentWidget() is not win:
            self.setParent(win)
        self.cur = target
        tl = target.mapTo(win, QPoint(0, 0))
        g = QRect(tl, target.size()).adjusted(-4, -4, 4, 4)
        if getattr(target, "pill", False):
            self.rad = target.height() / 2 + 4
        elif isinstance(target, QAbstractButton):
            self.rad = min(target.height() * 0.34, 14) + 4
        else:
            self.rad = float(T.R_SM + 4)
        if self.isVisible():
            self.an.stop()
            self.an.setStartValue(self.geometry())
            self.an.setEndValue(g)
            self.an.start()
        else:
            self.setGeometry(g)
            self.show()
        self.raise_()

    def drop(self):
        self.cur = None
        self.an.stop()
        self.hide()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for w, a in ((7.0, 22), (4.5, 50), (2.0, 215)):
            p.setPen(QPen(qcol(C.PRI, a), w))
            p.drawRoundedRect(r, self.rad, self.rad)


class _Veil(QWidget):
    def __init__(self, win: QWidget, pm):
        super().__init__(win)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.pm = pm
        self.v = 1.0
        self.setGeometry(0, 0, win.width(), win.height())
        self.an = QVariantAnimation(self)
        self.an.setStartValue(1.0)
        self.an.setEndValue(0.0)
        self.an.setDuration(300)
        self.an.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.an.valueChanged.connect(self._tick)
        self.an.finished.connect(self._done)
        self.show()
        self.raise_()
        QTimer.singleShot(30, self.an.start)

    def _tick(self, v):
        self.v = float(v)
        self.update()

    def _done(self):
        if _STATE.get("veil") is self:
            _STATE["veil"] = None
        self.hide()
        self.deleteLater()

    def paintEvent(self, _):
        if self.v <= 0.01:
            return
        p = QPainter(self)
        p.setOpacity(self.v)
        p.drawPixmap(self.rect(), self.pm)


class _Stars(QWidget):
    N = 64
    DUR = 6200
    COLS = ((255, 236, 170), (255, 255, 255), (170, 214, 255))

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        rnd = random.Random(int(time.time()) & 0xFFFF)
        self.p = [(rnd.random(), rnd.random() * 0.45, 0.5 + rnd.random() * 0.8, 2.0 + rnd.random() * 3.2,
                   rnd.random() * 6.28, rnd.randrange(3)) for _ in range(self.N)]
        self.t = 0.0
        self.clock = QElapsedTimer()
        self.tm = QTimer(self)
        self.tm.setInterval(33)
        self.tm.timeout.connect(self._tick)

    def start(self):
        pr = self.parentWidget()
        self.setGeometry(0, 0, pr.width(), pr.height())
        self.show()
        self.raise_()
        self.clock.start()
        self.tm.start()

    def _tick(self):
        self.t = self.clock.elapsed() / self.DUR
        if self.t >= 1.0:
            self.tm.stop()
            self.hide()
            if _STATE.get("stars") is self:
                _STATE["stars"] = None
            self.deleteLater()
            return
        self.update()

    def paintEvent(self, _):
        t = self.t
        if t >= 1.0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = self.width(), self.height()
        fade = min(1.0, t / 0.08) * (1.0 if t < 0.85 else max(0.0, (1.0 - t) / 0.15))
        for x0, d, sp, sz, ph, ci in self.p:
            tt = (t - d * 0.5) / 0.8
            if tt <= 0 or tt >= 1:
                continue
            x = (x0 * 1.15 - tt * 0.18) * W
            y = (-0.05 + tt * sp * 1.1) * H
            if y > H + 20:
                continue
            tw = 0.55 + 0.45 * math.sin(ph + t * 38)
            a = fade * tw * min(1.0, tt * 6) * min(1.0, (1 - tt) * 5)
            r, g, b = self.COLS[ci]
            vx, vy = 0.18 * W, -sp * 1.1 * H
            n = math.hypot(vx, vy) or 1.0
            ux, uy = vx / n, vy / n
            for i in range(3):
                p.setPen(QPen(QColor(r, g, b, int(a * 80 / (i + 1))), max(1.0, sz * 0.45)))
                p.drawLine(QPointF(x + ux * i * sz * 4, y + uy * i * sz * 4),
                           QPointF(x + ux * (i + 1) * sz * 4, y + uy * (i + 1) * sz * 4))
            p.setPen(QPen(QColor(r, g, b, int(a * 255)), 1.3))
            s = sz * 1.7
            p.drawLine(QPointF(x - s, y), QPointF(x + s, y))
            p.drawLine(QPointF(x, y - s), QPointF(x, y + s))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, int(a * 255)))
            p.drawEllipse(QPointF(x, y), sz * 0.45, sz * 0.45)


def _bubble() -> _Glass:
    b = _STATE.get("bubble")
    if b is None:
        b = _STATE["bubble"] = _Glass(True)
    return b


def _tip() -> _Glass:
    t = _STATE.get("tip")
    if t is None:
        t = _STATE["tip"] = _Glass(False)
    return t


def _qt_valido(obj) -> bool:
    """Retorna se a referência Python ainda aponta para um objeto Qt válido."""
    if obj is None:
        return False
    try:
        return not sip.isdeleted(obj)
    except (RuntimeError, AttributeError, TypeError):
        return False


def _ring() -> _Ring:
    r = _STATE.get("ring")
    if not _qt_valido(r):
        r = _STATE["ring"] = _Ring()
    return r


def stars() -> None:
    if is_lite():
        return
    win = _main_window()
    if win is None or _STATE.get("stars") is not None:
        return
    s = _Stars(win.backdrop)
    _STATE["stars"] = s
    s.start()


def _midnight():
    lt = time.localtime()
    if lt.tm_hour == 0 and lt.tm_min == 0 and _STATE.get("day") != lt.tm_yday:
        _STATE["day"] = lt.tm_yday
        stars()


def _snapshot():
    if is_lite():
        return
    win = _main_window()
    if win is None:
        return
    old = _STATE.get("veil")
    if old is not None:
        old.hide()
        old.deleteLater()
    try:
        pm = win.grab()
    except Exception:
        return
    _STATE["veil"] = _Veil(win, pm)


def _keys_for(o: QWidget, text: str):
    m = _KEY.match(text)
    if m and m.group(1).strip():
        return m.group(1).strip(), m.group(2).split("+")
    extra = o.property("tipKey")
    if isinstance(extra, str) and extra:
        return text, extra.split("+")
    if isinstance(o, QAbstractButton) and not o.shortcut().isEmpty():
        return text, o.shortcut().toString(QKeySequence.SequenceFormat.NativeText).split("+")
    return text, []


class _Hub(QObject):
    def eventFilter(self, o, ev):
        try:
            return self._processar_evento(o, ev)
        except (RuntimeError, AttributeError):
            # O widget ou evento Qt pode ser destruído antes da referência Python.
            return False

    def _processar_evento(self, o, ev):
        t = ev.type()
        if t not in _WATCH:
            return False
        if t == _SHOW:
            if isinstance(o, QScrollBar):
                if o.property("_pf") is None:
                    o.setProperty("_pf", 1)
                    _Fade(o)
            elif isinstance(o, QSlider):
                if o.property("_pf") is None and o.orientation() == Qt.Orientation.Horizontal \
                        and type(o).__name__ != "SeekSlider" and not o.property("noBubble"):
                    o.setProperty("_pf", 1)
                    _SliderWatch(o)
            return False
        if t == _TIP:
            return self._tip(o, ev)
        if t == _FIN:
            self._focus_in(o, ev)
            return False
        if t == _FOUT:
            r = _STATE.get("ring")
            if _qt_valido(r) and r.cur is o:
                r.drop()
            return False
        if t == _HIDE:
            r = _STATE.get("ring")
            if _qt_valido(r) and r.cur is o:
                r.drop()
            return False
        tp = _STATE.get("tip")
        if _qt_valido(tp) and tp.isVisible():
            if t != _ET.Leave or o is tp.owner:
                tp.hide()
        return False

    def _tip(self, o, ev):
        if not isinstance(o, QWidget) or is_lite():
            return False
        text = o.toolTip()
        if not text or text.startswith("<") or "\n" in text or len(text) > 110:
            return False
        label, keys = _keys_for(o, text)
        tp = _tip()
        tp.set_content(label, keys)
        tp.owner = o
        g = ev.globalPos() + QPoint(14, 22)
        sc = QGuiApplication.screenAt(g) or QGuiApplication.primaryScreen()
        if sc is not None:
            a = sc.availableGeometry()
            x = min(max(a.left() + 4, g.x()), a.right() - tp.width() - 4)
            y = g.y() if g.y() + tp.height() < a.bottom() else ev.globalPos().y() - tp.height() - 8
            g = QPoint(x, y)
        tp.show_at(g)
        return True

    def _focus_in(self, o, ev):
        if not _qt_valido(o) or not _qt_valido(ev):
            return
        if ev.reason() not in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
            r = _STATE.get("ring")
            if _qt_valido(r) and r.isVisible():
                r.drop()
            return
        if not isinstance(o, QWidget) or isinstance(o, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QComboBox)):
            return
        if is_lite():
            return
        _ring().place(o)


def install(app: QApplication) -> None:
    if _STATE.get("hub") is not None:
        return
    base = QStyleFactory.create(app.style().objectName())
    _STATE["style"] = _Style(base) if base is not None else _Style()
    app.setStyle(_STATE["style"])
    hub = _Hub(app)
    _STATE["hub"] = hub
    app.installEventFilter(hub)
    theme.THEME_HOOKS.append(_snapshot)
    clock = QTimer(app)
    clock.setInterval(20000)
    clock.timeout.connect(_midnight)
    clock.start()
    _STATE["clock"] = clock

# Autor: GDEV4Jarvis

