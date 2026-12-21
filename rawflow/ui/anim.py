"""Pequeñas animaciones de la interfaz principal (entradas suaves, brillo del botón Empezar)."""
from __future__ import annotations

import math
import sys
import time
from typing import Optional

from PySide6.QtCore import (QEasingCurve, QEvent, QObject, QPropertyAnimation, QRectF, Qt, QTimer,
                            QVariantAnimation)
from PySide6.QtGui import QIcon, QColor, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import QBoxLayout, QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QWidget

from rawflow import theme as T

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


class _FirstPaint(QObject):
    """Avisa (una vez) cuando la ventana ya pintó su primer fotograma."""

    def __init__(self, w: QWidget, then):
        super().__init__(w)
        self.then = then
        w.installEventFilter(self)

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() == QEvent.Type.Paint:
            obj.removeEventFilter(self)
            QTimer.singleShot(0, self.then)       # (después de ESE pintado)
        return False


def fade_in_window(w: QWidget, ms: int = 380):
    """La ventana aparece con un fundido. (14-dic-2026) Empieza cuando ya pintó su primer fotograma: antes empezaba al
    enseñarla y, como ese primer pintado tarda (la ventana principal ≈50 ms, un diálogo ≈20 ms), se veía por primera
    vez ya al 30-40 % y de golpe."""
    if T.reduce_motion():
        return
    w.setWindowOpacity(0.0)
    a = QPropertyAnimation(w, b"windowOpacity")
    a.setDuration(dur(ms))
    a.setStartValue(0.0)
    a.setEndValue(1.0)
    a.setEasingCurve(QEasingCurve.Type.OutCubic)
    started = [False]

    def go():
        if not started[0]:
            started[0] = True
            _hold(a)
    _FirstPaint(w, go)
    QTimer.singleShot(250, go)                    # (por si no llega ningún pintado: nunca se queda invisible)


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


def _in_column(w: QWidget) -> bool:
    """¿`w` va directamente en una columna (QVBoxLayout) de su padre? Ahí, al aparecer o irse, lo de debajo se mueve."""
    try:
        par = w.parentWidget()
        lay = par.layout() if par is not None else None
    except RuntimeError:
        return False
    if lay is None:
        return False
    stack = [lay]
    while stack:                      # (también en una columna metida dentro de otra)
        l = stack.pop()
        if l.indexOf(w) >= 0:
            return isinstance(l, QBoxLayout) and l.direction() in (QBoxLayout.Direction.TopToBottom,
                                                                    QBoxLayout.Direction.BottomToTop)
        for i in range(l.count()):
            sub = l.itemAt(i).layout()
            if sub is not None:
                stack.append(sub)
    return False


def _natural_h(w: QWidget) -> int:
    """El alto que el widget quiere (con texto que se parte en renglones, el de su ancho de ahora)."""
    try:
        if w.hasHeightForWidth() and w.width() > 0:
            h = w.heightForWidth(w.width())
            if h > 0:
                return h
        return max(w.sizeHint().height(), w.minimumSizeHint().height(), 0)
    except RuntimeError:
        return 0


def _stop_height(w: QWidget) -> None:
    """Para la animación de alto que lleve `w` (crecer o encoger) y le devuelve sus límites de siempre."""
    a = getattr(w, "_rf_height", None)
    if a is None:
        return
    w._rf_height = None
    try:
        a.stop()
    except RuntimeError:
        pass
    _drop(a)
    lim = getattr(a, "_rf_lim", None)
    if lim is not None:
        try:
            w.setMinimumHeight(lim[0])
            w.setMaximumHeight(lim[1])
        except RuntimeError:
            pass


def _grow(w: QWidget, ms: int, start: Optional[int] = None) -> None:
    """(14-dic-2026) El widget crece desde `start` (0) hasta su alto mientras aparece: lo de debajo baja suave en
    vez de saltar. Al acabar recupera sus límites (y el alto lo vuelve a decidir su columna)."""
    lim = getattr(getattr(w, "_rf_height", None), "_rf_lim", None) or (w.minimumHeight(), w.maximumHeight())
    _stop_height(w)
    h0 = 0 if start is None else start
    # alto EXACTO en cada fotograma (mínimo = máximo): con solo el máximo, un widget centrado en su fila (el chip
    # «2 eventos») se quedaba en su alto «ideal» (17 px) y al acabar saltaba a 30
    w.setFixedHeight(h0)
    # (OutQuad y no OutCubic: el alto frena igual al llegar, pero arranca sin el tirón del primer fotograma, 42 px al
    # desplegar una sección del menú)
    a = QVariantAnimation(w, startValue=0.0, endValue=1.0, duration=dur(ms), easingCurve=QEasingCurve.Type.OutQuad)
    a._rf_lim = lim

    def step(v):
        try:
            target = min(max(_natural_h(w), lim[0]), lim[1])
            w.setFixedHeight(int(round(h0 + (target - h0) * float(v))))
        except RuntimeError:
            a.stop()

    def done():
        if getattr(w, "_rf_height", None) is a:
            _stop_height(w)
    a.valueChanged.connect(step)
    a.finished.connect(done)
    w._rf_height = a
    _hold(a)


def reveal(w: QWidget, ms: int = ENTER_MS + 20) -> None:
    """Muestra `w`; si estaba oculto (y la ventana ya se ve), aparece con un fundido en vez de saltar (5-dic-2026:
    «Reintentar», «Abrir carpeta», «Varios eventos» salían de golpe). En una columna, además crece desde 0 de alto
    (14-dic-2026: al soltar una carpeta, el nombre subía 20 px y «Empezar» bajaba 10 de golpe). Si se estaba yendo
    (`conceal`), vuelve desde donde iba. Un widget con otro efecto (el brillo de Empezar) solo se muestra: el
    fundido le quitaría el suyo."""
    try:
        leaving = getattr(w, "_rf_leaving", None)
        was = w.isVisibleTo(w.parentWidget()) if w.parentWidget() else w.isVisible()
        if leaving is not None:           # se estaba encogiendo para irse: se queda, y vuelve a crecer desde ahí
            w._rf_leaving = None
            h = w.height()
            _stop_height(w)
            w.show()
            if not T.reduce_motion() and w.window() is not None and w.window().isVisible():
                if _in_column(w):
                    _grow(w, ms, start=h)
                fade_in(w, ms, start=_opacity(w))
            else:
                _clear_effect(w)
            return
        win = w.window()
        animate = (not was and w.graphicsEffect() is None and win is not None and win.isVisible()
                   and not T.reduce_motion())
        if animate and _in_column(w):
            # el alto a 0 ANTES de enseñarlo: al enseñar un hijo, Qt recoloca la columna en ese mismo momento con su
            # alto entero, y hasta el siguiente pintado todo quedaba 7 px movido (un temblor al soltar una carpeta)
            _grow(w, ms)
        w.show()
        if animate:
            fade_in(w, ms)
    except RuntimeError:              # (el widget ya no existe)
        pass


def _opacity(w: QWidget) -> float:
    try:
        e = w.graphicsEffect()
        return e.opacity() if isinstance(e, QGraphicsOpacityEffect) else 1.0
    except RuntimeError:
        return 1.0


def _clear_effect(w: QWidget) -> None:
    try:
        if isinstance(w.graphicsEffect(), QGraphicsOpacityEffect):
            w.setGraphicsEffect(None)
    except RuntimeError:
        pass


def conceal(w: QWidget, ms: int = EXIT_MS + 60) -> None:
    """(14-dic-2026) Lo contrario de `reveal`: se desvanece (y en una columna se encoge hasta 0) y entonces se oculta,
    sin que lo de alrededor salte. Si ya estaba oculto, o la ventana no se ve, se oculta sin más. Un `reveal`
    a medias lo cancela. Mientras se va, `isVisible()` sigue diciendo True: `leaving(w)` dice si se está yendo."""
    try:
        if not w.isVisible() or getattr(w, "_rf_leaving", None) is not None:
            if not w.isVisible():
                w.hide()
            return
        win = w.window()
        if T.reduce_motion() or win is None or not win.isVisible() or (
                w.graphicsEffect() is not None and not isinstance(w.graphicsEffect(), QGraphicsOpacityEffect)):
            _stop_height(w)
            w.hide()
            return
        old = getattr(w, "_rf_fade", None)
        if old is not None:               # aún entrando: sale desde donde iba
            try:
                old.stop()
            except RuntimeError:
                pass
            _drop(old)
            w._rf_fade = None
        col = _in_column(w)
        lim = getattr(getattr(w, "_rf_height", None), "_rf_lim", None) or (w.minimumHeight(), w.maximumHeight())
        _stop_height(w)
        h0 = max(1, w.height())
        op0 = _opacity(w)
        eff = QGraphicsOpacityEffect(w)
        eff.setOpacity(op0)
        w.setGraphicsEffect(eff)
        if col:
            w.setFixedHeight(h0)
        a = QVariantAnimation(w, startValue=0.0, endValue=1.0, duration=dur(ms))   # (lineal: cada curva, abajo)
        a._rf_lim = lim
    except RuntimeError:
        return
    # el fundido acelera (se va); el alto, en cambio, arranca y frena suave: con la misma curva que el fundido lo de
    # debajo se quedaba quieto y al final subía de un tirón (53 px en un fotograma al plegar una sección del menú)
    op_c, h_c = QEasingCurve(EASE_EXIT), QEasingCurve(QEasingCurve.Type.InOutQuad)

    def step(v):
        v = float(v)
        try:
            eff.setOpacity(op0 * (1.0 - op_c.valueForProgress(v)))
            if col:
                w.setFixedHeight(int(round(h0 * (1.0 - h_c.valueForProgress(v)))))
        except RuntimeError:
            a.stop()

    def done():
        try:
            if getattr(w, "_rf_leaving", None) is not a:
                return                    # (un reveal lo canceló)
            w._rf_leaving = None
            w.hide()
            if getattr(w, "_rf_height", None) is a:
                _stop_height(w)
            if w.graphicsEffect() is eff:
                w.setGraphicsEffect(None)
        except RuntimeError:
            pass
    a.valueChanged.connect(step)
    a.finished.connect(done)
    w._rf_leaving = a
    w._rf_height = a
    _hold(a)


def leaving(w: QWidget) -> bool:
    """¿Se está yendo (`conceal` a medias)?"""
    return getattr(w, "_rf_leaving", None) is not None


class _Snapshot(QWidget):
    """Una foto de cómo estaba esa parte de la ventana, encima de todo, que se desvanece (ver `crossfade`)."""

    def __init__(self, host: QWidget, pm, rect, ms: int):
        super().__init__(host)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.pm, self.op = pm, 1.0
        self.setGeometry(rect)
        self.a = QVariantAnimation(self, startValue=1.0, endValue=0.0, duration=dur(ms),
                                   easingCurve=QEasingCurve.Type.InOutQuad)
        self.a.valueChanged.connect(self._step)
        self.a.finished.connect(self.deleteLater)
        self.show()
        self.raise_()
        _hold(self.a)

    def _step(self, v):
        self.op = float(v)
        self.update()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setOpacity(self.op)
        p.drawPixmap(0, 0, self.pm)


def crossfade(host: QWidget, rect=None, ms: int = ENTER_MS + 40) -> None:
    """(14-dic-2026) Fundido entre la escena de antes y la de después en `rect` de `host` (todo `host` si no se da).
    Se llama JUSTO ANTES de un cambio grande (Modo selección, «Empezar» que pasa a «Reintentar»…): lo de antes queda
    en una foto encima que se desvanece en ≈0,26 s mientras debajo ya está lo nuevo. Antes todo saltaba de sitio en
    un fotograma. Si ya hay uno en marcha no se apila otro (el primero ya tapa el cambio)."""
    try:
        if T.reduce_motion() or not host.isVisible() or host.window() is None or host.window().isMinimized():
            return
        old = getattr(host, "_rf_xfade", None)
        if old is not None:
            try:
                if old.isVisible() and old.op > 0.5:
                    return
            except RuntimeError:
                pass
        r = (rect if rect is not None else host.rect()).intersected(host.rect())
        if r.isEmpty():
            return
        if old is not None:               # (un fundido viejo ya casi acabado: fuera, que no salga en la foto)
            try:
                old.hide()
            except RuntimeError:
                pass
        host._rf_xfade = _Snapshot(host, host.grab(r), r, ms)
    except RuntimeError:
        pass

def tint(lbl: QWidget, color: str, ms: int = 260, extra: str = "") -> None:
    """(14-dic-2026, «sigue puliendo») El color del texto pasa al nuevo con un fundido (antes el QSS saltaba: un paso
    que empieza, de gris a lima de golpe). `extra`: más QSS que se mantiene (p. ej. «font-weight:600;»). Sin ver la
    ventana o con «Reducir movimiento», se pone ya."""
    new = QColor(color)
    old = getattr(lbl, "_rf_tint", None)
    a0 = getattr(lbl, "_rf_tint_a", None)
    if a0 is not None:
        try:
            a0.stop()
        except RuntimeError:
            pass
        _drop(a0)
        lbl._rf_tint_a = None

    def put(c: QColor):
        lbl._rf_tint = QColor(c)
        try:
            lbl.setStyleSheet(f"color:{c.name(QColor.NameFormat.HexArgb)};{extra}")
        except RuntimeError:
            pass
    if old is None or T.reduce_motion() or not lbl.isVisible() or old.rgba() == new.rgba():
        put(new)
        return
    a = QVariantAnimation(lbl, startValue=0.0, endValue=1.0, duration=dur(ms), easingCurve=EASE_MOVE)

    def step(v):
        v = float(v)
        put(QColor.fromRgbF(old.redF() + (new.redF() - old.redF()) * v, old.greenF() + (new.greenF() - old.greenF()) * v,
                            old.blueF() + (new.blueF() - old.blueF()) * v, old.alphaF() + (new.alphaF() - old.alphaF()) * v))
    a.valueChanged.connect(step)
    a.finished.connect(lambda: put(new))
    lbl._rf_tint_a = a
    _hold(a)


class _Check(QWidget):
    """La palomita que se dibuja (nº 50): trazo de 0 a 1 en `ms`."""

    def __init__(self, parent, color: str, animate: bool, ms: int = 380):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.color, self.k = color, 0.0 if animate else 1.0
        self.resize(14, 14)
        if animate:
            a = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=dur(ms))
            a.setEasingCurve(EASE_ENTER)
            a.valueChanged.connect(self._step)
            self._a = a
            a.start()

    def _step(self, v):
        self.k = float(v)
        self.update()

    def paintEvent(self, _e):  # noqa: N802
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QPen
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(self.color), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        pts = [QPointF(2.5, 7.5), QPointF(5.8, 10.8), QPointF(11.5, 3.5)]
        l1 = 4.7
        l2 = 9.2
        d = self.k * (l1 + l2)
        path = QPainterPath(pts[0])
        if d <= l1:
            t = d / l1
            path.lineTo(pts[0] + (pts[1] - pts[0]) * t)
        else:
            path.lineTo(pts[1])
            t = (d - l1) / l2
            path.lineTo(pts[1] + (pts[2] - pts[1]) * t)
        p.drawPath(path)
        p.end()


def draw_check(label: QWidget, color: Optional[str], animate: bool = True) -> None:
    """(20-dic-2026, MEJORAS-400 nº 50) Una palomita que se dibuja sobre `label` (a la izquierda, donde iba el «●»).
    color None la quita. Si ya hay una, no se vuelve a dibujar."""
    old = getattr(label, "_rf_check", None)
    if color is None:
        if old is not None:
            old.deleteLater()
            label._rf_check = None
        return
    if old is not None:
        return
    c = _Check(label, color, animate)
    c.move(10, max(0, (label.height() - 14) // 2))
    c.show()
    label._rf_check = c


def spin_icon(b, to_deg: float, ms: int = 260) -> None:
    """(20-dic-2026, MEJORAS-400 nº 52) El icono de un botón gira hasta `to_deg` grados (el engranaje: 60° al abrir
    el menú y vuelta a 0° al cerrarlo). Se gira el dibujo, no el botón: nada se mueve alrededor. Sin animaciones
    («Reducir movimiento» o «Animaciones: no»), se queda quieto."""
    if not T.decorative():
        return
    info = getattr(b, "_rf_icon", None)
    if not info:
        return
    from PySide6.QtGui import QPixmap, QTransform
    from rawflow.widgets import icon_pixmap_named
    name, color, size, _box = info
    base = icon_pixmap_named(name, color, size)
    if base is None:
        return
    old = getattr(b, "_rf_spin_a", None)
    if old is not None:
        try:
            old.stop()
        except RuntimeError:
            pass
    a = QVariantAnimation(b, duration=dur(ms))
    a.setStartValue(float(getattr(b, "_rf_spin", 0.0)))
    a.setEndValue(float(to_deg))
    a.setEasingCurve(EASE_ENTER if to_deg else EASE_EXIT)
    b._rf_spin_a = a

    def step(v):
        try:
            b._rf_spin = float(v)
            r = base.transformed(QTransform().rotate(float(v)), Qt.TransformationMode.SmoothTransformation)
            pm = QPixmap(base.size())                    # recortado al centro: el icono no cambia de tamaño
            pm.setDevicePixelRatio(base.devicePixelRatio())
            pm.fill(Qt.GlobalColor.transparent)
            q = QPainter(pm)
            q.drawPixmap(int((base.width() - r.width()) / 2), int((base.height() - r.height()) / 2), r)
            q.end()
            b.setIcon(QIcon(pm))
        except RuntimeError:
            a.stop()
    a.valueChanged.connect(step)
    _hold(a)


class _OnHide(QObject):
    def __init__(self, w, fn):
        super().__init__(w)
        self.fn = fn
        w.installEventFilter(self)

    def eventFilter(self, o, e):  # noqa: N802
        if e.type() == QEvent.Type.Hide:
            self.fn()
        return False


def on_hide(w: QWidget, fn) -> None:
    """Llama a `fn` cada vez que `w` se oculta (una vez instalado)."""
    if not getattr(w, "_rf_onhide", None):
        w._rf_onhide = _OnHide(w, fn)


def bounce_icon(b, base: int = 16, peak: int = 21, ms: int = 320) -> None:
    """(4.81, mejora 6) El icono de un botón da un saltito (crece y vuelve) al elegirlo.
    (14-dic-2026, «hay botones que tiemblan») Antes cambiaba el tamaño del icono del BOTÓN (setIconSize 16→21→16):
    el botón pedía otro tamaño y el texto de al lado se corría 2-3 px y volvía (y el icono, ampliado de 16 px, se veía
    borroso). Ahora el botón reserva un hueco fijo (`set_button_icon(..., box=peak)`) y lo que crece es el dibujo
    dentro, nítido a cada tamaño: el botón y su texto no se mueven."""
    if not T.decorative():
        return
    info = getattr(b, "_rf_icon", None)
    if not info or info[3] < peak:
        return                                    # sin hueco fijo: mejor sin saltito que con temblor
    from rawflow.widgets import boxed_icon
    old = getattr(b, "_rf_bounce", None)
    if old is not None:
        try:
            old.stop()
        except RuntimeError:
            pass
    a = QVariantAnimation(b, duration=dur(ms))
    a.setStartValue(float(base))
    a.setKeyValueAt(0.45, float(peak))
    a.setEndValue(float(base))
    a.setEasingCurve(QEasingCurve.Type.OutQuad)
    b._rf_bounce = a

    def step(v):
        try:
            name, color, size, box = b._rf_icon   # el color del momento (al pulsar, la tecla se pone lima)
            s = round(float(v) * 2) / 2           # en medios píxeles: nítido y sin rehacer el mismo dibujo
            pm = boxed_icon(name, color, size if s <= size else min(s, box), box)
            if pm is not None:
                b.setIcon(QIcon(pm))
        except RuntimeError:
            a.stop()
    a.valueChanged.connect(step)
    a.finished.connect(lambda: step(float(base)))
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

    RADIUS = 32

    def __init__(self, button: QWidget):
        self.b = button
        self.eff = QGraphicsDropShadowEffect(button)
        self.eff.setOffset(0, 0)
        c = QColor(T.ACCENT)
        c.setAlpha(0)
        self.eff.setColor(c)
        # (14-dic-2026, «hay botones que tiemblan… el botón de Empezar») El radio va FIJO. Antes respiraba de 14 a 36:
        # cada cambio de radio cambia el tamaño de lo que el efecto pinta y, con el escalado de Windows (125 %, 150 %,
        # 175 %), Qt redondea el botón a otro píxel: el texto saltaba 1 px arriba-abajo 30 veces por segundo (medido
        # fotograma a fotograma; a 100 % y 200 % no se movía). Ahora respira solo la intensidad: el botón no se mueve.
        self.eff.setBlurRadius(self.RADIUS)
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
            if self.eff.color().alpha():
                c = QColor(T.ACCENT)
                c.setAlpha(0)
                self.eff.setColor(c)
            if self.timer.interval() != 300:      # apagado (ventana al fondo, botón oculto durante el evento): solo
                self.timer.setInterval(300)       # mira de vez en cuando, no 30 veces por segundo durante horas
            return
        if self.timer.interval() != 33:
            self.timer.setInterval(33)
        self.level = min(1.0, self.level + dt / 0.28) if on else max(0.0, self.level - dt / 0.28)
        self.t += dt
        k = 0.5 + 0.5 * math.sin(self.t * 2.4)
        c = QColor(T.ACCENT)
        c.setAlphaF((0.28 + 0.5 * k) * self.level)      # (radio fijo: respira la intensidad, el botón no se mueve)
        if c != self.eff.color():
            self.eff.setColor(c)
