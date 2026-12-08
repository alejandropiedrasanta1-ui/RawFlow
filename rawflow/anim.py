"""Pequeñas animaciones de la interfaz principal (entradas suaves, brillo del botón Empezar)."""
from __future__ import annotations

import math
import sys
import time

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QWidget

from . import theme as T

_keep = []          # mantener vivas las animaciones en curso

# (4.81, mejora 61) UNA tabla de tiempos y curvas para toda la app: entrar 220 ms, salir 160 ms, moverse 360 ms
ENTER_MS, EXIT_MS, MOVE_MS = 220, 160, 360
EASE_ENTER = QEasingCurve.Type.OutCubic
EASE_EXIT = QEasingCurve.Type.InCubic
EASE_MOVE = QEasingCurve.Type.InOutCubic


def dur(ms: int) -> int:
    """Duración según ⚙ › Animaciones: con «suaves», un 70 % (más cortas)."""
    return int(ms * 0.7) if T.motion_level() == "suaves" else int(ms)


def frame_timer(parent, ms: int, slot) -> QTimer:
    """Temporizador para las animaciones dibujadas a mano (30-nov-2026). En Windows, de PRECISIÓN: el normal va a pasos
    de 15,6 ms, así que uno de 33 ms salía a 31 o a 47 ms según le tocara y el movimiento daba tironcitos. (Los de 20 ms
    o menos ya los hace precisos Qt.) Quien anima con él calcula su avance con el RELOJ, no contando vueltas: aunque un
    fotograma llegue tarde, el movimiento va a la misma velocidad."""
    t = QTimer(parent)
    t.setInterval(ms)
    if sys.platform == "win32":
        t.setTimerType(Qt.TimerType.PreciseTimer)
    t.timeout.connect(slot)
    return t


_BATT = [0.0, False]


def on_battery() -> bool:
    """(4.65) ¿Va con batería, sin cargador? Mirado como mucho cada 15 s (psutil). Sin batería (PC de mesa): False."""
    now = time.monotonic()
    if now - _BATT[0] > 15:
        _BATT[0] = now
        try:
            import psutil
            b = psutil.sensors_battery()
            _BATT[1] = bool(b is not None and b.power_plugged is False)
        except Exception:  # noqa: BLE001
            _BATT[1] = False
    return _BATT[1]


class FrameBudget:
    """(4.65, mejoras 13 y 14) Cuántos fotogramas por segundo según lo que CUESTA pintar en este equipo: se mide cada
    fotograma (media móvil) y, si pasa del presupuesto, se baja de 30 a 20 y a 15 fps (y se vuelve a subir cuando
    sale barato). Con batería, como mucho 20. Pensado para el Mac (pantalla Retina, sin ventilador, la pantalla de
    proceso pintada entera): allí no se había podido medir; así se ajusta solo, sin tirones."""
    STEPS = (33, 50, 66)

    def __init__(self, budget_ms: float = 9.0):
        self.budget = budget_ms
        self.cost = 0.0                     # ms, media móvil
        self.level = 0

    def add(self, ms: float) -> None:
        self.cost = ms if self.cost <= 0 else self.cost + (ms - self.cost) * 0.1
        if self.cost > self.budget * (1.0 + 0.6 * self.level) and self.level < len(self.STEPS) - 1:
            self.level += 1
            self.cost = self.budget * (1.0 + 0.6 * (self.level - 1))   # (que no baje dos niveles seguidos)
        elif self.level and self.cost < self.budget * 0.5:
            self.level -= 1

    def interval(self, base: int = 33) -> int:
        ms = max(base, self.STEPS[self.level])
        return max(ms, 50) if on_battery() else ms


def smooth(x: float) -> float:
    """0..1 que arranca y frena suave (para barridos que van y vuelven a empezar)."""
    x = 0.0 if x < 0 else 1.0 if x > 1 else x
    return x * x * (3.0 - 2.0 * x)


def _drop(a):
    _keep[:] = [x for x in _keep if x is not a]


def _hold(a):
    """Arranca la animación y la mantiene viva hasta que acabe (o hasta que su widget desaparezca)."""
    try:
        _keep.append(a)
        a.finished.connect(lambda: _drop(a))
        a.destroyed.connect(lambda *_: _drop(a))      # el widget se quitó a media animación: no se queda guardada
        a.start()
    except RuntimeError:          # el widget ya no existe (se quitó antes de empezar): no hay nada que animar
        _drop(a)


def fade_in_window(w: QWidget, ms: int = 380):
    if T.reduce_motion():
        return
    w.setWindowOpacity(0.0)
    a = QPropertyAnimation(w, b"windowOpacity")
    a.setDuration(dur(ms))
    a.setStartValue(0.0)
    a.setEndValue(1.0)
    a.setEasingCurve(QEasingCurve.Type.OutCubic)
    _hold(a)


def slide_in(w: QWidget, ms: int = MOVE_MS):
    """La tarjeta crece desde 0 de alto y aparece (sin descolocar el resto de la columna)."""
    if T.reduce_motion():             # «Reducir movimiento»: aparece ya en su sitio
        return
    lo, hi = w.minimumHeight(), w.maximumHeight()
    fixed = lo == hi                  # alto fijo (las tarjetas de memoria): con solo bajar el máximo no encogía,
    #                                   el mínimo mandaba y la tarjeta salía de golpe; y al acabar perdía su alto fijo
    target = lo if fixed else max(w.sizeHint().height(), 60)
    eff = QGraphicsOpacityEffect(w)
    eff.setOpacity(0.0)
    w.setGraphicsEffect(eff)
    w.setFixedHeight(0) if fixed else w.setMaximumHeight(0)
    a = QVariantAnimation(w, startValue=0.0, endValue=1.0, duration=dur(ms), easingCurve=EASE_ENTER)

    def step(v):
        v = float(v)
        try:
            h = int(target * v)
            w.setFixedHeight(h) if fixed else w.setMaximumHeight(h)
            eff.setOpacity(v)
        except RuntimeError:          # la tarjeta ya no existe
            a.stop()

    def done():
        try:
            if fixed:
                w.setFixedHeight(target)
            else:
                w.setMaximumHeight(hi)
            if w.graphicsEffect() is eff:
                w.setGraphicsEffect(None)
        except RuntimeError:
            pass

    a.valueChanged.connect(step)
    a.finished.connect(done)
    w._rf_slide = a
    _hold(a)


def slide_out(w: QWidget, then=None, ms: int = EXIT_MS + 80):
    """La tarjeta se encoge hasta 0 de alto mientras se desvanece, y entonces se quita (`then`)."""
    old = getattr(w, "_rf_slide", None)
    if old is not None:               # aún entrando (memoria quitada al momento): se para y sale desde donde estaba
        try:
            old.stop()
        except RuntimeError:
            pass
        _drop(old)
    try:
        quiet = T.reduce_motion() or not w.isVisible()
        if not quiet:
            eff = QGraphicsOpacityEffect(w)
            old_eff = w.graphicsEffect()
            start_op = old_eff.opacity() if isinstance(old_eff, QGraphicsOpacityEffect) else 1.0
            w.setGraphicsEffect(eff)
            eff.setOpacity(start_op)
            h0 = max(1, w.height())
    except (RuntimeError, TypeError):     # la tarjeta ya no existe (o no es un widget): se quita sin animación. Antes
        quiet = True                      # el fallo dejaba sin llamar a `then` y la lista no volvía a «Conecta una memoria»
    if quiet:
        if then:
            try:
                then()
            except RuntimeError:          # (la tarjeta ya la borró Qt: no queda nada que quitar)
                pass
        return
    a = QVariantAnimation(w, startValue=0.0, endValue=1.0, duration=dur(ms), easingCurve=EASE_MOVE)

    def step(v):
        v = float(v)
        try:
            w.setFixedHeight(int(h0 * (1.0 - v)))     # alto exacto en cada fotograma (la tarjeta no tiene «tamaño ideal»)
            eff.setOpacity(start_op * (1.0 - v))
        except RuntimeError:          # ya no existe
            a.stop()

    def done():
        if then:
            try:
                then()
            except RuntimeError:
                pass

    a.valueChanged.connect(step)
    a.finished.connect(done)
    _hold(a)


def fade_in(w: QWidget, ms: int = ENTER_MS, start: float = 0.0, delay: int = 0):
    """El widget aparece con un fundido (desde `start` de opacidad). Al terminar se quita el efecto: no cuesta nada."""
    if T.reduce_motion() or not w.isVisible():
        return
    old = getattr(w, "_rf_fade", None)
    if old is not None:
        try:
            old.stop()
            old.deleteLater()
        except RuntimeError:
            pass
        _drop(old)                    # (parada a mano no avisa de que «terminó»: se quedaba guardada para siempre)
    eff = QGraphicsOpacityEffect(w)
    eff.setOpacity(start)
    w.setGraphicsEffect(eff)
    a = QVariantAnimation(w, startValue=float(start), endValue=1.0, duration=dur(ms), easingCurve=EASE_ENTER)

    def step(v):
        try:
            eff.setOpacity(float(v))
        except RuntimeError:
            a.stop()

    def done():
        try:
            if w.graphicsEffect() is eff:
                w.setGraphicsEffect(None)
        except RuntimeError:
            pass

    a.valueChanged.connect(step)
    a.finished.connect(done)
    w._rf_fade = a
    if delay:
        QTimer.singleShot(delay, lambda: _hold(a))
    else:
        _hold(a)


def reveal(w: QWidget, ms: int = ENTER_MS + 20) -> None:
    """Muestra `w`; si estaba oculto (y la ventana ya se ve), aparece con un fundido en vez de saltar (5-dic-2026:
    «Reintentar», «Abrir carpeta», «Varios eventos» salían de golpe). Un widget con otro efecto (el brillo de
    Empezar) solo se muestra: el fundido le quitaría el suyo."""
    try:
        was = w.isVisibleTo(w.parentWidget()) if w.parentWidget() else w.isVisible()
        w.show()
        if was or w.graphicsEffect() is not None:
            return
        win = w.window()
        if win is not None and win.isVisible():
            fade_in(w, ms)
    except RuntimeError:              # (el widget ya no existe)
        pass

def bounce_icon(b, base: int = 16, peak: int = 21, ms: int = 320) -> None:
    """(4.81, mejora 6) El icono de un botón da un saltito (crece y vuelve) al elegirlo."""
    if not T.decorative():
        return
    a = QVariantAnimation(b, duration=dur(ms))
    a.setStartValue(float(base))
    a.setKeyValueAt(0.45, float(peak))
    a.setEndValue(float(base))
    a.setEasingCurve(QEasingCurve.Type.OutQuad)

    def step(v):
        try:
            b.setIconSize(QSize(int(round(float(v))), int(round(float(v)))))
        except RuntimeError:
            a.stop()
    a.valueChanged.connect(step)
    _hold(a)


class _Sheen(QWidget):
    """Brillo diagonal que cruza un botón UNA vez (no recibe el ratón)."""

    def __init__(self, host: QWidget, radius: float, ms: int):
        super().__init__(host)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setGeometry(host.rect())
        self.r, self.k = radius, -0.3
        self.a = QVariantAnimation(self, startValue=-0.3, endValue=1.3, duration=dur(ms), easingCurve=EASE_MOVE)
        self.a.valueChanged.connect(self._step)
        self.a.finished.connect(self.deleteLater)
        self.show()
        self.raise_()
        _hold(self.a)

    def _step(self, v):
        self.k = float(v)
        self.update()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        x = self.k * (w + h) - h
        g = QLinearGradient(x, 0, x + h * 1.2, h)
        c0, c1 = QColor(255, 255, 255, 0), QColor(255, 255, 255, 110)
        g.setColorAt(0.0, c0)
        g.setColorAt(0.5, c1)
        g.setColorAt(1.0, c0)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), self.r, self.r)
        p.fillPath(path, g)


def sheen(w: QWidget, radius: float = 14.0, ms: int = 760) -> None:
    """(4.81, mejora 3) Un barrido de luz cruza el botón (p. ej. Empezar al quedar listo)."""
    if not T.decorative() or not w.isVisible() or w.width() < 8:
        return
    _Sheen(w, radius, ms)


class Glow:
    """Brillo lima que «respira» alrededor de un botón mientras está activo (llama a pulsar Empezar)."""

    def __init__(self, button: QWidget):
        self.b = button
        self.eff = QGraphicsDropShadowEffect(button)
        self.eff.setOffset(0, 0)
        self.eff.setColor(QColor(T.ACCENT))
        self.eff.setBlurRadius(0)
        button.setGraphicsEffect(self.eff)
        self.t = 0.0
        self.level = 0.0                                 # 0 = apagado, 1 = brillo entero (sube y baja suave)
        self._last = 0.0
        self.timer = frame_timer(button, 33, self._tick)   # 30 fps: respira suave (≈2,5 ms por fotograma)
        self.timer.start()

    def _tick(self):
        # solo con RawFlow delante: al fondo (o tapada) no se anima, así no gasta CPU ni calienta el Mac.
        # (4.26) al perder o recuperar el foco el brillo se apagaba/encendía de golpe: ahora se desvanece (≈0,3 s)
        w = self.b.window()
        on = self.b.isVisible() and self.b.isEnabled() and bool(w and w.isActiveWindow())
        now = time.monotonic()
        dt = min(0.1, now - self._last) if self._last else 0.033     # con el reloj: respira al mismo ritmo aunque un
        self._last = now                                             # fotograma llegue tarde (antes contaba vueltas)
        if not on and self.level <= 0.0:
            if self.eff.blurRadius():
                self.eff.setBlurRadius(0)
            if self.timer.interval() != 300:      # apagado (ventana al fondo, botón oculto durante el evento): solo
                self.timer.setInterval(300)       # mira de vez en cuando, no 30 veces por segundo durante horas
            return
        if self.timer.interval() != 33:
            self.timer.setInterval(33)
        self.level = min(1.0, self.level + dt / 0.28) if on else max(0.0, self.level - dt / 0.28)
        self.t += dt
        k = 0.5 + 0.5 * math.sin(self.t * 2.4)
        c = QColor(T.ACCENT)
        c.setAlphaF((0.35 + 0.35 * k) * self.level)
        self.eff.setColor(c)
        self.eff.setBlurRadius((14 + 22 * k) * self.level)
