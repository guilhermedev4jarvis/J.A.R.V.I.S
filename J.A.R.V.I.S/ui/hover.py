TILT = [0.0]


class HoverAnimationMixin:
    def __init_subclass__(cls, **kw):
        super().__init_subclass__(**kw)
        pe = cls.__dict__.get("paintEvent")
        if pe is not None and not getattr(pe, "_tilted", False):
            def paint(self, ev, _pe=pe):
                prev = TILT[0]
                TILT[0] = 2.0 * getattr(self, "_h", 0.0)
                try:
                    return _pe(self, ev)
                finally:
                    TILT[0] = prev
            paint._tilted = True
            cls.paintEvent = paint

    def _set_h(self, value):
        self._h = float(value)
        self.update()

    def _go(self, target):
        self._an.stop()
        self._an.setStartValue(self._h)
        self._an.setEndValue(target)
        self._an.start()

    def enterEvent(self, event):
        self._go(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._go(0.0)
        super().leaveEvent(event)

#by GDEV4Jarvis
