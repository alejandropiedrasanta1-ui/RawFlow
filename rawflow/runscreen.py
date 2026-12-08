"""Pantalla de proceso de RawFlow: ocupa TODA la pantalla mientras trabaja (por encima de la barra de menús
y del Dock), tapa DxO, Imagen, Bridge y Retouch4me y enseña en grande qué paso va, cuánto falta y qué hace.

Diseño «número gigante» (4.55, 4-dic-2026: la propuesta 2 de 5 en video, elegida por el usuario): para leerse desde
el otro lado del salón. Arriba a la izquierda el paso («PASO 5 DE 7» y su nombre en grande), debajo el número de
fotos ENORME («601 / 838», sacado de lo que ya cuentan los pasos: «601 de 838 retocadas»…), y abajo 7 barras, una por
paso, con su tiempo. A la derecha, «EN MARCHA» y «PROBLEMAS». Al acabar, el número de fotos finales en verde.

No recibe clics ni el foco (RawFlow maneja las apps de debajo). El ratón y el teclado ya NO se bloquean (23-nov-2026);
inputlock.py solo escucha «Esc tres veces» para cancelar. Todo se dibuja a mano a ~60 fps con animaciones suaves.
"""
from __future__ import annotations

import math
import os
import re
import sys
import time
from typing import Callable, List, Optional

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer, Signal, Slot
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QRadialGradient, QRegion)
from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

from . import theme as T
from .overlays import LEVEL_MAIN, set_level
from .widgets import font


FRAME_MS = 33                         # 30 fps con animación
ECO_MS = 1000                         # 1 fps en ahorro (mientras DxO, Retouch4me… usan la tarjeta)
if sys.platform == "win32":
    # 26-nov-2026, el usuario: «que lo que muestra en tiempo real sea más fluido, sin tantos trabones». En Windows la
    # pantalla se pinta con el procesador (no con la tarjeta: no le quita nada a DxO ni a Retouch4me) y medido cuesta
    # 17 ms por fotograma a 1920×1080: a 15 fps es ~¼ de UN núcleo. Con 1 fps las cifras y la barra iban a saltos.
    # Medido en la pantalla de verdad (26-nov-2026): pintar cuesta 5 ms y, con el temporizador de PRECISIÓN, 30 fps
    # salen constantes (hueco máximo 34 ms) gastando ~0,2 núcleos de 12; con el normal (pasos de 15,6 ms de Windows)
    # se pedían 15 y salían 13 a tirones de 90 ms. Ahora: 30 fps estables todo el evento.
    ECO_MS = 33
# En ahorro, ¿siguen el cometa, las ondas y el giro? En Windows sí (procesador, no tarjeta); en el Mac no.
ECO_ANIM = sys.platform == "win32"
# 30-nov-2026 («que no tenga nada lagueado»): en Windows cada fotograma repinta SOLO lo que se mueve (el punto del logo,
# el anillo, el paso en marcha y el texto que cambia: ≈9 % de la pantalla) y los paneles «EN MARCHA» y «PROBLEMAS» van
# en la capa guardada (antes se volvían a escribir enteros 30 veces por segundo). La pantalla entera se repinta cuando
# algo cambia de verdad (un texto, un paso, el segundero). Medido a 1920×1080: de ≈6,7 ms a ≈1,5 ms por fotograma.
# En el Mac se sigue pintando entera (allí las regiones parciales cerraban RawFlow: ver _frame).
# RAWFLOW_PINTAR_TODO=1 vuelve a pintar la pantalla entera en cada fotograma.
PARTIAL = sys.platform == "win32" and os.environ.get("RAWFLOW_PINTAR_TODO") != "1"
# Con el fotograma así de barato, en Windows va a 60 fps gastando MENOS que antes a 30 (el cometa y las ondas dejan de
# dar saltitos). Si el equipo va muy cargado y pintar pasa de SLOW s, vuelve a 30 fps; al aliviarse (FAST s), a 60.
FAST_MS = 16 if PARTIAL else FRAME_MS
FAST, SLOW = 0.0030, 0.0055


_CV: list = []


def _cv_resize():
    """(numpy, escalar) con OpenCV si está (Windows), o None. Se mira una sola vez."""
    if not _CV:
        try:
            import cv2
            import numpy as np
            _CV.append((np, lambda a, size: cv2.resize(a, size, interpolation=cv2.INTER_LINEAR)))
        except Exception:  # noqa: BLE001
            _CV.append(None)
    return _CV[0]


def _ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def _col(hex_: str, a: float = 1.0) -> QColor:
    c = QColor(hex_)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


class RunScreen(QWidget):
    def __init__(self, steps: List[tuple]):
        flags = (Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.WindowTransparentForInput)
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)       # pintamos todo: Qt no borra antes
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.steps = steps
        n = len(steps)
        self.state = ["wait"] * n
        self.changed = [0.0] * n          # cuándo cambió cada paso (para animar)
        self.times = [""] * n
        self.ev_name, self.subtitle = "", ""
        self.status, self.detail, self.old_detail, self.detail_t = "", "", "", 0.0
        self.status_t = 0.0               # cuándo llegó el estado (el número gigante no usa uno de un paso anterior)
        self._num = ("", "", 0.0)         # (número anterior, el de ahora, cuándo cambió): las cifras ruedan al cambiar
        self._last_count = (None, None)   # ((paso, cuándo empezó), última cuenta vista en ese paso)
        self.elapsed, self.left, self.end = "", "", ""
        self.overall, self.shown = 0.0, 0.0
        self.step_frac = -1.0
        self._frac = -1.0                 # (7-dic-2026) el avance que se ENSEÑA: va hacia step_frac suave (no a saltos)
        self.esc = False                  # True: se está escuchando «Esc ×3» (se enseña cómo cancelar)
        self.eco = self._rm = False       # _rm: «Reducir movimiento» del sistema (nada se anima)
        self.power = ""                   # aviso de batería («Conecta el cargador…»), vacío si va con cargador
        self._closing = False
        self.t0 = time.monotonic()
        self.fin: Optional[tuple] = None   # (ok, título, texto, momento)
        self.on_done: Optional[Callable] = None
        self._bg, self._bg_t, self._op, self._fonts = None, -1.0, -1.0, {}
        self._bg_next, self._bg_busy = None, False    # el fondo siguiente, hecho en otro hilo (ver _render_base)
        self._base, self._base_key = None, None
        self._in_base, self._num_job = False, None    # el número gigante que rueda: se pinta fuera de la capa
        self.timer = QTimer(self, interval=FRAME_MS)    # 30 fps (4.24; antes 15: el anillo y las ondas daban saltitos)
        if sys.platform == "win32":                     # (temporizador de precisión: ver ECO_MS)
            self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._boost = 0.0                 # hasta cuándo va fluida aunque esté en ahorro (al cambiar de paso)
        self._last_paint = 0.0
        self._cost, self._fast = 0.0, False     # lo que cuesta pintar (media) y si va a 60 fps (solo Windows)
        from .anim import FrameBudget
        self._budget = FrameBudget(12.0)        # (4.65) Mac: fps según lo que cuesta pintar la pantalla entera
        self.timer.timeout.connect(self._frame)
        self._full_t = 0.0
        # 30-nov-2026 (a petición): los problemas de ESTE evento, en vivo, en la pantalla grande (bajo «EN MARCHA»)
        self.problems_path = None          # problemas.log (lo pone la ventana principal)
        self.problems: List[dict] = []
        self._prob_since, self._prob_t, self._prob_size = "", 0.0, -1

    def set_eco(self, on: bool):
        """Modo ahorro: mientras Retouch4me/DxO/CineSlide usan la tarjeta gráfica al 100 %, la pantalla de RawFlow
        se queda quieta y solo se actualiza 1 vez por segundo (no les quita GPU ni calienta el Mac).
        Con «Reducir movimiento» de macOS activado, siempre quieta."""
        on = on or T.reduce_motion()
        if on == self.eco:
            return
        self.eco = on
        self.timer.setInterval(ECO_MS if on else FRAME_MS)
        self.update()

    def _fade(self, now: float):
        """Fundido de entrada/salida. Se cambia la opacidad AQUÍ (fuera del pintado): cambiarla dentro de
        paintEvent hace que macOS rehaga la ventana a mitad de pintar y Qt se cierra."""
        op = _ease((now - self.t0) / 0.45)
        if self.fin and len(self.fin) == 5:
            f = (now - self.fin[4]) / 0.45
            if f >= 1 and not self._closing:
                self._closing = True
                QTimer.singleShot(0, self._close_now)
            op = min(op, 1 - _ease(f))
        if abs(op - self._op) > 0.004:
            self._op = op
            self.setWindowOpacity(op)

    def _frame(self):
        """Cada fotograma repinta solo lo que se mueve; la pantalla entera, 1 vez por segundo o en fundidos."""
        now = time.monotonic()
        self._fade(now)
        self._poll_problems(now)
        fading = now - self.t0 < 0.5 or (self.fin is not None)
        if FAST_MS != FRAME_MS:           # Windows: 60 fps mientras pintar sea barato; 30 si el equipo va muy cargado
            if self._fast and self._cost > SLOW:
                self._fast = False
            elif not self._fast and 0.0 < self._cost < FAST:
                self._fast = True
        normal = FAST_MS if self._fast else FRAME_MS
        if not PARTIAL:                   # (4.65, mejora 14) Mac: se pinta ENTERA; si eso sale caro (Retina, sin
            normal = self._budget.interval(FRAME_MS)   # ventilador) o va con batería, 20 o 15 fps en vez de 30
        if self.eco and not (fading or now < self._boost):   # en ahorro, 1 fps en el Mac; el cambio de paso (✓ que se
            want = normal if ECO_ANIM else ECO_MS            # dibuja, tramo que avanza) se ve fluido ~1 s y vuelve
        else:
            want = normal
        if self.timer.interval() != want:
            self.timer.setInterval(want)
        if PARTIAL and self.fin is None and self._base is not None:
            animating, key = self._snapshot(now)
            if not animating and key == self._base_key:      # nada cambió en la capa guardada: solo lo que se mueve
                self.update(self._moving(now))
                return
        # pantalla entera (la base va en caché). En el Mac SIEMPRE entera: repintar solo regiones parciales hacía que
        # macOS cerrara RawFlow al alternar ahorro/normal (QBackingStore::flush con una región a medias).
        self.update()

    def _snapshot(self, now: float):
        """(¿se anima algo de la capa guardada?, clave de lo que enseña). Mientras la clave no cambie y nada de la capa
        se anime, la capa guardada sirve tal cual."""
        from . import live
        t = now - self.t0
        # (7-dic-2026) mientras ruedan las cifras del número gigante, la capa NO se rehace en cada fotograma: el número
        # se pinta encima, solo en su recuadro (ver _big_number y paintEvent). Antes: ~24 capas enteras por cada foto.
        animating = (self.fin is not None or t < 0.6 or any(c and now - c < 0.8 for c in self.changed))
        key = (self.width(), self.height(), tuple(self.state), tuple(self.times), self.left, self.elapsed, self.end,
               self.status, self.detail, self.ev_name, self.subtitle, self.esc, int(t),
               round(self.step_frac, 2), self.power, now - self.detail_t < 0.45, live.version(),
               len(self.problems), self._prob_size, bool(self.problems_path), self._rolling(now))
        return animating, key

    def _rolling(self, now: float) -> bool:
        """¿Están rodando las cifras del número gigante?"""
        return bool(self._num[2]) and now - self._num[2] < self.NUM_ANIM + 0.05

    def _moving(self, now: float) -> QRegion:
        """Lo que se mueve en cada fotograma (fuera de la capa guardada): el punto del logo, el brillo que recorre la
        barra del paso en marcha y, mientras cambia, el renglón de detalle."""
        W, H = self.width(), self.height()
        u = self._u(H)
        reg = QRegion(QRect(int(28 * u), int(32 * u), int(36 * u) + 2, int(36 * u) + 2))
        for i, r in enumerate(self._seg_rects(W, H)):
            if self.state[i] == "run":
                reg += r.adjusted(-3, -3, 3, 3).toAlignedRect()
                reg += self._seg_icon_rect(W, H, i).adjusted(-3, -3, 3, 3).toAlignedRect()
        er = self._emblem_rect(W, H)
        if er is not None:
            reg += er
        if now - self.detail_t < 0.5:
            y, h = self._detail_y(H)
            reg += QRect(0, int(y) - 14, W, int(h) + 28)
        if self._num_job is not None and self._rolling(now):
            reg += self._num_job[-1]
        return reg

    # ------------------------------------------------------------- control
    def open(self, event: str, subtitle: str, start_at: int = 0):
        self.ev_name, self.subtitle = event, subtitle
        self.state = ["done" if i < start_at else "wait" for i in range(len(self.steps))]
        self.changed = [0.0] * len(self.steps)
        self.times = [""] * len(self.steps)
        self.status = self.detail = self.old_detail = ""
        self.overall = self.shown = 0.0
        self._num = ("", "", 0.0)
        self.fin, self.on_done = None, None
        self.step_frac, self._base, self._frac = -1.0, None, -1.0
        self.eco = self._rm = T.reduce_motion()          # «Reducir movimiento» de macOS: sin animaciones
        self._closing, self._op = False, -1.0
        self._cost, self._fast = 0.0, False
        self.timer.setInterval(ECO_MS if self.eco else FRAME_MS)
        self.t0 = time.monotonic()
        self.problems, self._prob_size, self._prob_t = [], -1, 0.0
        self._prob_since = time.strftime("%Y-%m-%d %H:%M:%S")     # solo los de este evento
        scr = getattr(self, "target", None) or QGuiApplication.primaryScreen()     # la pantalla de la ventana de RawFlow
        self.setGeometry(scr.geometry())
        self.setWindowOpacity(0.0)
        self.show()
        set_level(self, LEVEL_MAIN)
        self.timer.start()

    def set_step(self, i: int, state: str):
        if 0 <= i < len(self.state) and self.state[i] != state:
            self.state[i] = state
            self.changed[i] = time.monotonic()
            if self.eco and self.isVisible():
                self._boost = self.changed[i] + 1.0
                self.timer.setInterval(FRAME_MS)
            if state == "run":
                self.step_frac = self._frac = -1.0
            elif state in ("done", "skip", "error", "off"):
                # 4-dic-2026 (evento real del 30-nov): «Retouch4me · 838 de 838» seguía en «EN MARCHA» hasta 3 min
                # metido en Luminar. Al acabar un paso, sus carriles se quitan.
                lanes = self.LANES.get(self.steps[i][0], ())
                if lanes:
                    from . import live
                    live.clear(*lanes)

    @Slot(str)
    def set_status(self, t: str):
        self.set_texts(status=t)

    @Slot(str)
    def set_detail(self, t: str):
        self.set_texts(detail=t)

    @Slot(float)
    def set_step_frac(self, f: float):
        self.step_frac = f

    def set_power(self, txt: str):
        if txt != self.power:
            self.power = txt
            self.update()

    def set_texts(self, status: str = None, detail: str = None):
        if status is not None:                     # (aunque repita el texto: llegó ahora, en este paso)
            self.status, self.status_t = status, time.monotonic()
        if detail is not None and detail != self.detail:
            self.old_detail, self.detail, self.detail_t = self.detail, detail, time.monotonic()

    def set_times(self, times: List[str], elapsed: str, left: str, end: str, overall: float):
        self.times, self.elapsed, self.left, self.end = times, elapsed, left, end
        self.overall = max(self.overall, min(1.0, overall)) if overall >= 0 else self.overall

    def finish(self, ok: bool, title: str, text: str, done: Callable, hold: float = 2.6):
        self.set_eco(False)
        self.fin = (ok, title, text, time.monotonic())
        self.on_done = done
        if ok:
            self.overall = 1.0
        QTimer.singleShot(int(hold * 1000), self._fade_out)

    def _fade_out(self):
        self.fin = (*self.fin[:3], self.fin[3], time.monotonic()) if self.fin else None

    def _close_now(self):
        self.timer.stop()
        self.hide()
        cb, self.on_done = self.on_done, None
        if cb:
            cb()

    # ------------------------------------------------------------- dibujo
    def paintEvent(self, e):  # noqa: N802
        t_paint = time.perf_counter()
        now = time.monotonic()
        t = now - self.t0
        dt = min(0.5, now - self._last_paint) if self._last_paint else 0.0
        self._last_paint = now
        # (7-dic-2026) la barra del paso y su anillo avanzan suaves hacia el avance real (≈0,3 s), no a saltos de 1 %
        if not 0 < self.step_frac <= 1 or self._frac <= 0 or self.step_frac < self._frac or self._rm:
            self._frac = self.step_frac
        else:
            self._frac += (self.step_frac - self._frac) * (1 - math.exp(-9.0 * dt))

        W, H = self.width(), self.height()
        # capa base (todo lo que no se mueve a cada fotograma): se rehace solo si algo cambió. El renglón de detalle,
        # mientras cambia (0,45 s), se pinta aparte (abajo): antes cada cambio de texto rehacía la capa entera en cada
        # fotograma durante ese rato, y con un paso que cuenta fotos («266 de 838…») era casi todo el tiempo.
        animating, key = self._snapshot(now)
        if animating or self._base is None or key != self._base_key:
            self._base, self._base_key = self._render_base(W, H, t, now), key
            if PARTIAL and not (e.region().rectCount() == 1 and e.rect().contains(self.rect())):
                self.update()             # la capa cambió justo en un pintado parcial: el siguiente, la pantalla entera
        p = QPainter(self)
        p.drawPixmap(0, 0, self._base)
        if self._num_job is not None and self._rolling(now):
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            self._big_number(p, *self._num_job[:-1])
        if not self.fin and now - self.detail_t < 0.45:
            self._detail_lines(p, W, H, now)
        # lo que se mueve: el punto del logo y el brillo de la barra del paso en marcha
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        still = self.eco and not (ECO_ANIM and not self._rm)    # en Windows el ahorro no para las animaciones
        pulse = 0.6 if still else 0.55 + 0.45 * math.sin(t * 3)
        u = self._u(H)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_col(T.ACCENT, 0.18 * pulse))
        p.drawEllipse(QPointF(46 * u, 50 * u), 13 * u, 13 * u)
        p.setBrush(QColor(T.ACCENT))
        p.drawEllipse(QPointF(46 * u, 50 * u), 7 * u, 7 * u)
        self._still = still
        if not self.fin:                                   # el icono del paso en marcha, grande y pequeño (7-dic-2026)
            self._emblem(p, W, H, now, still)
            from . import stepicons
            for i, s in enumerate(self.state):
                if s == "run":
                    ir = self._seg_icon_rect(W, H, i)
                    stepicons.paint(p, i, ir.center().x(), ir.center().y(), ir.width() * 0.86, QColor(T.ACCENT), t,
                                    anim=not still)
        if not self.fin:
            self._run_fill(p, W, H)
        if not self.fin and not still:
            self._glint(p, W, H, t)                        # el brillo que recorre la barra del paso en marcha
        elif self.fin and self.fin[0]:
            L = self._lay(W, H)
            self._confetti(p, W, H, L["gx"] + L["avail"] * 0.3, H * 0.47, now - self.fin[3])
        p.end()
        c = time.perf_counter() - t_paint                  # lo que costó pintar (media móvil): decide 60 o 30 fps
        self._cost = c if self._cost <= 0.0 else self._cost + (c - self._cost) * 0.08
        if not PARTIAL and not self.fin:
            self._budget.add(c * 1000)

    def _render_base(self, W, H, t, now) -> QPixmap:
        dpr = self.devicePixelRatioF()
        pm = self._base                   # se reutiliza: a pantalla completa (3440×1440 al 150 %) son ~45 MB, y crearla
        if pm is None or pm.width() != int(W * dpr) or pm.height() != int(H * dpr) or pm.devicePixelRatio() != dpr:
            pm = QPixmap(int(W * dpr), int(H * dpr))      # de nuevo en cada fotograma gastaba memoria y CPU
            pm.setDevicePixelRatio(dpr)
        # (7-dic-2026) el fondo (brillos que se mueven despacio) se rehacía cada segundo DENTRO de un fotograma: 5 ms a
        # 1080 p y 12,5 a 3440×1440 → un salto cada segundo a 60 fps. Ahora se prepara en otro hilo y aquí solo se cambia
        # por el nuevo cuando ya está hecho (en Windows lo escala OpenCV, que suelta el intérprete mientras trabaja; el
        # escalado de Qt no lo suelta y frenaba igual al hilo de la pantalla). Sin OpenCV (Mac), como antes: aquí mismo.
        # La primera vez (o al cambiar de tamaño), aquí mismo.
        size = (int(W * dpr), int(H * dpr), dpr)
        if self._bg is None or (self._bg.width(), self._bg.height(), self._bg.devicePixelRatio()) != size:
            self._bg, self._bg_t, self._bg_next = self._render_bg(W, H, t, dpr), t, None
        elif t - self._bg_t > 1.0 and not self.eco:
            nxt = self._bg_next
            if nxt is not None and nxt[0] == size:   # (entra en SU momento: dos pintados del mismo instante, iguales)
                if nxt[2] <= t:
                    self._bg, self._bg_t, self._bg_next = nxt[1], nxt[2], None
            elif _cv_resize() is None:
                self._bg, self._bg_t = self._render_bg(W, H, t, dpr), t
            elif not self._bg_busy:
                self._bg_busy = True
                t_next = t + 0.25                        # (lo que tarda en llegar: así el brillo no va con retraso)

                def job(W=W, H=H, t=t_next, dpr=dpr, size=size):
                    try:
                        self._bg_next = (size, self._render_bg(W, H, t, dpr), t)
                    except Exception:  # noqa: BLE001  (sin fondo nuevo: se queda el de antes)
                        pass
                    finally:
                        self._bg_busy = False
                import threading
                threading.Thread(target=job, daemon=True, name="rawflow-fondo").start()
        p = QPainter(pm)
        self._in_base, self._num_job = True, None
        p.drawImage(0, 0, self._bg)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        # arriba (logo, evento, «faltan…», sin cargador) y «pulsa esc» van a escala de la pantalla: a 4K, ×2
        # (4-dic-2026: a 3840×2160 se veían diminutos al lado del número gigante)
        u = self._u(H)
        p.save()
        p.scale(u, u)
        p.setPen(QColor(T.TEXT))
        p.setFont(self._f(24, QFont.Weight.ExtraBold, spacing=4))
        p.drawText(QRectF(68, 32, 400, 36), Qt.AlignmentFlag.AlignVCenter, "RAWFLOW")
        if self.power and not self.fin:
            self._power_banner(p, W / u)
        self._header(p, W / u, H / u)
        p.restore()

        L = self._lay(W, H)
        if self.fin:
            self._final(p, L, now)
        else:
            self._big(p, L, now)
            self._detail(p, W, H, now)
        self._segments(p, W, H, now)
        if self.esc and not self.fin:                      # cómo cancelar, siempre legible
            p.save()
            p.scale(u, u)
            self._esc_hint(p, W / u, H / u)
            p.restore()
        # los paneles, en la capa guardada: solo cambian cuando llega una medición o un problema nuevo (la clave de la
        # capa lleva live.version() y cuántos problemas hay), no 30 veces por segundo
        if L["pw"]:
            # 4-dic-2026: a 1080 p o más, los paneles se dibujan más grandes (a la par del número gigante): escalados
            # enteros, con sus letras y márgenes, sin pasarse de su columna
            sc = L["ps"]
            px, top, pw = L["px"], H * 0.15, L["pw"] / sc
            bottom = self._seg_rects(W, H)[0].top() - 34
            p.save()
            p.translate(px, top)
            p.scale(sc, sc)
            y = 0.0
            if not self.fin:
                y = self._live_panel(p, 0.0, pw, 0.0) + 16
            self._right_problems(p, 0.0, pw, y, (bottom - top) / sc)
            p.restore()
        p.end()
        self._in_base = False
        return pm

    def _f(self, size, weight=QFont.Weight.Normal, mono=False, spacing=0.0, tnum=False) -> QFont:
        k = (round(size), weight, mono, spacing, tnum)
        f = self._fonts.get(k)
        if f is None:
            f = font(size, weight, mono, tnum=tnum)
            if spacing:
                f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
            self._fonts[k] = f
        return f

    def _render_bg(self, W, H, t, dpr: float = 1.0) -> QImage:
        """Fondo con brillos que se mueven despacio: se pinta pequeño (1/8) y se escala suavizado. QImage (no QPixmap):
        se puede hacer en otro hilo."""
        w, h = max(8, W // 8), max(8, H // 8)
        img = QImage(w, h, QImage.Format.Format_RGB32)
        img.fill(QColor(T.BG))
        q = QPainter(img)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._glow(q, w, h, t)
        q.end()
        Wd, Hd = int(W * dpr), int(H * dpr)
        cv = _cv_resize()
        if cv is not None:                              # OpenCV: suelta el intérprete (no frena la pantalla)
            np, resize = cv
            small = np.frombuffer(img.constBits(), np.uint8).reshape(h, img.bytesPerLine() // 4, 4)[:, :w]
            arr = np.ascontiguousarray(resize(small, (Wd, Hd)))
            big = QImage(arr.data, Wd, Hd, Wd * 4, QImage.Format.Format_RGB32)
            big._keep = arr                             # (la imagen usa la memoria de arr: que no se libere)
        else:
            big = img.scaled(Wd, Hd, Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)     # una vez; luego se copia tal cual
        big.setDevicePixelRatio(dpr)
        return big

    def _glow(self, p: QPainter, W, H, t):
        for k, (ax, ay, sp, a) in enumerate(((0.28, 0.32, 0.21, 0.16), (0.74, 0.62, 0.17, 0.11),
                                                (0.52, 0.95, 0.13, 0.08))):
            x = W * (ax + 0.06 * math.sin(t * sp + k * 2.1))
            y = H * (ay + 0.05 * math.cos(t * sp * 1.3 + k))
            r = max(W, H) * 0.42
            g = QRadialGradient(QPointF(x, y), r)
            g.setColorAt(0, _col(T.ACCENT if k != 1 else T.OK, a * 0.32))
            g.setColorAt(1, _col(T.BG, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(QPointF(x, y), r, r)

    def _esc_hint(self, p: QPainter, W, H):
        """«Para cancelar, pulsa [esc] [esc] [esc]» con teclas dibujadas: se entiende de un vistazo."""
        f, fk = self._f(14, QFont.Weight.DemiBold), self._f(12, QFont.Weight.Bold)
        pre, post = "Para cancelar, pulsa", "o el botón «Parar» (abajo a la izquierda)"
        fm, fmk = QFontMetrics(f), QFontMetrics(fk)
        kw, gap = fmk.horizontalAdvance("esc") + 18, 6
        total = fm.horizontalAdvance(pre) + 14 + 3 * kw + 2 * gap + 14 + fm.horizontalAdvance(post)
        x, y = (W - total) / 2, H - 50
        p.setFont(f)
        p.setPen(QColor(T.MUTED))
        p.drawText(QRectF(x, y, fm.horizontalAdvance(pre) + 2, 26), Qt.AlignmentFlag.AlignVCenter, pre)
        x += fm.horizontalAdvance(pre) + 14
        for _ in range(3):
            r = QRectF(x, y + 1, kw, 24)
            p.setPen(QPen(QColor(T.BORDER_HI), 1))
            p.setBrush(QColor(T.SURFACE_2))
            p.drawRoundedRect(r, 6, 6)
            p.setPen(QColor(T.TEXT))
            p.setFont(fk)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, "esc")
            x += kw + gap
        x += 14 - gap
        p.setFont(f)
        p.setPen(QColor(T.MUTED))
        p.drawText(QRectF(x, y, fm.horizontalAdvance(post) + 2, 26), Qt.AlignmentFlag.AlignVCenter, post)

    def _power_banner(self, p: QPainter, W):
        """Sin cargador: aviso rojo arriba, en el centro (macOS dormirá el Mac al quedarse sin batería)."""
        f = self._f(14, QFont.Weight.Bold)
        w = min(W - 80, QFontMetrics(f).horizontalAdvance(self.power) + 64)
        r = QRectF((W - w) / 2, 30, w, 40)
        p.setPen(QPen(_col(T.DANGER, 0.9), 1.5))
        p.setBrush(_col(T.DANGER, 0.16))
        p.drawRoundedRect(r, 20, 20)
        x, y = r.left() + 24, r.center().y()                    # rayo
        bolt = QPainterPath()
        for k, (dx, dy) in enumerate(((2, -9), (-4, 1), (0, 1), (-2, 9), (4, -1), (0, -1))):
            (bolt.moveTo if k == 0 else bolt.lineTo)(x + dx, y + dy)
        bolt.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.DANGER))
        p.drawPath(bolt)
        p.setPen(QColor(T.TEXT))
        p.setFont(f)
        p.drawText(QRectF(r.left() + 42, r.top(), r.width() - 54, r.height()), Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(f).elidedText(self.power, Qt.TextElideMode.ElideRight, int(r.width() - 54)))

    # ---- problemas de este evento (30-nov-2026)
    def _poll_problems(self, now: float) -> None:
        """Cada 2 s, si problemas.log cambió, se releen los de este evento (sin las capturas: solo ruido aquí)."""
        if not self.problems_path or now - self._prob_t < 2.0:
            return
        self._prob_t = now
        try:
            size = self.problems_path.stat().st_size if self.problems_path.exists() else 0
        except OSError:
            size = 0
        if size == self._prob_size:
            return
        self._prob_size = size
        try:
            from .problemas import parse, read_lines
            self.problems = [d for d in (parse(x) for x in read_lines(self.problems_path) if x[:19] >= self._prob_since)
                             if d["kind"] != "shot"]
        except Exception:  # noqa: BLE001
            self.problems = []

    PROB_ROW = 46

    def _problems_h(self, rows: int) -> float:
        return 48 + (rows * self.PROB_ROW if rows else 34) + 12

    def _problems_panel(self, p: QPainter, x0: float, y: float, w: float, rows: int):
        """PROBLEMAS: los últimos de este evento (lo más nuevo arriba), con su hora, paso y tipo en color."""
        from .problemas import KINDS
        ps = self.problems
        n = {k: sum(1 for d in ps if d["kind"] == k) for k in ("error", "retry", "warn")}
        r = QRectF(x0, y, w, self._problems_h(rows))
        p.setPen(QPen(_col(T.DANGER, 0.55) if n["error"] else _col(T.BORDER_HI, 0.8), 1))
        p.setBrush(_col(T.SURFACE, 0.78))
        p.drawRoundedRect(r, 18, 18)
        p.setPen(QColor(T.FAINT))
        p.setFont(self._f(11.5, QFont.Weight.Bold, spacing=2))
        p.drawText(QRectF(r.left() + 20, r.top() + 14, w - 40, 18), Qt.AlignmentFlag.AlignLeft, "PROBLEMAS")
        parts = [(f"{n['error']} error{'es' if n['error'] != 1 else ''}", T.DANGER) if n["error"] else None,
                 (f"{n['retry']} reintento{'s' if n['retry'] != 1 else ''}", KINDS["retry"][1]) if n["retry"] else None,
                 (f"{n['warn']} aviso{'s' if n['warn'] != 1 else ''}", KINDS["warn"][1]) if n["warn"] else None]
        parts = [x for x in parts if x] or [("ninguno  ✓", T.OK)]
        fs = self._f(12.5, QFont.Weight.DemiBold)
        fm = QFontMetrics(fs)
        p.setFont(fs)
        xr = r.right() - 20
        for k, (txt, col) in enumerate(reversed(parts)):        # contadores a la derecha, cada uno en su color
            tw = fm.horizontalAdvance(txt)
            p.setPen(QColor(col))
            p.drawText(QRectF(xr - tw, r.top() + 12, tw + 2, 20), Qt.AlignmentFlag.AlignVCenter, txt)
            xr -= tw
            if k < len(parts) - 1:
                p.setPen(QColor(T.FAINT))
                xr -= fm.horizontalAdvance("  ·  ")
                p.drawText(QRectF(xr, r.top() + 12, fm.horizontalAdvance("  ·  ") + 2, 20),
                           Qt.AlignmentFlag.AlignVCenter, "  ·  ")
        yy = r.top() + 46
        if not ps:
            p.setFont(self._f(13))
            p.setPen(QColor(T.MUTED))
            p.drawText(QRectF(r.left() + 20, yy, w - 40, 26), Qt.AlignmentFlag.AlignVCenter,
                       "Todo va bien en este evento")
            return
        f_t, f_s, f_m = self._f(13, QFont.Weight.DemiBold, tnum=True), self._f(12), self._f(13)
        for d in list(reversed(ps))[:rows]:
            label, col = KINDS.get(d["kind"], KINDS["warn"])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(col))
            p.drawEllipse(QPointF(r.left() + 26, yy + 10), 4, 4)
            tx = r.left() + 40
            p.setFont(f_t)
            p.setPen(QColor(T.TEXT))
            hm = d["time"][:5]
            p.drawText(QRectF(tx, yy, 60, 20), Qt.AlignmentFlag.AlignVCenter, hm)
            sx = tx + QFontMetrics(f_t).horizontalAdvance(hm) + 12
            p.setFont(self._f(10.5, QFont.Weight.Bold, spacing=0.8))
            lab = label.upper()
            lw = QFontMetrics(self._f(10.5, QFont.Weight.Bold, spacing=0.8)).horizontalAdvance(lab) + 14
            badge = QRectF(sx, yy + 2, lw, 17)
            p.setPen(QPen(_col(col, 0.45), 1))
            p.setBrush(_col(col, 0.12))
            p.drawRoundedRect(badge, 8.5, 8.5)
            p.setPen(QColor(col))
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, lab)
            meta = " · ".join(x for x in (d["step"], d["extra"]) if x)
            if meta:
                mx = badge.right() + 10
                mw = int(r.right() - 20 - mx)
                p.setFont(f_s)
                p.setPen(QColor(T.FAINT))
                p.drawText(QRectF(mx, yy, mw, 20), Qt.AlignmentFlag.AlignVCenter,
                           QFontMetrics(f_s).elidedText(meta, Qt.TextElideMode.ElideRight, mw))
            p.setFont(f_m)
            p.setPen(QColor(T.MUTED if d["kind"] != "error" else T.TEXT))
            mw = int(r.right() - 20 - tx)
            p.drawText(QRectF(tx, yy + 21, mw, 20), Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(f_m).elidedText(d["msg"], Qt.TextElideMode.ElideRight, mw))
            yy += self.PROB_ROW

    def _right_problems(self, p: QPainter, x0: float, w: float, top: float, bottom_max: float):
        """PROBLEMAS a la derecha, debajo de «EN MARCHA» (si no caben, se enseñan menos filas)."""
        if not self.problems_path:
            return
        rows = min(7, len(self.problems))
        while rows > 1 and self._problems_h(rows) > bottom_max - top:
            rows -= 1
        if self._problems_h(rows) > bottom_max - top + 1:
            return
        self._problems_panel(p, x0, top, w, rows)

    def _live_panel(self, p: QPainter, x0: float, w: float, top: float) -> float:
        """EN MARCHA: qué programa trabaja y a qué ritmo (subida en MB/s…), y cuánto se usa del equipo.
        Devuelve dónde acaba (o `top` si no hay nada que enseñar)."""
        from . import live
        from .live import NAMES
        lanes = live.lanes()[:4]
        m = live.metrics()
        if not lanes and not m:
            return top - 16
        dec = lambda v, d=1: f"{v:.{d}f}".replace(".", ",")     # noqa: E731
        lines = []                                               # (texto, color, fuente)
        for k, txt in lanes:
            lines.append(("● " + NAMES.get(k, k), T.TEXT, self._f(14, QFont.Weight.DemiBold)))
            lines.append(("    " + txt, T.MUTED, self._f(13)))
        if m:
            if lines:
                lines.append(("", T.FAINT, self._f(6)))
            bold = self._f(13, QFont.Weight.DemiBold)
            hot = lambda v: T.ACCENT if (v or 0) >= 90 else T.TEXT        # noqa: E731  (a tope: en lima)
            cpu = m.get("cpu", 0)
            lines.append((f"CPU  {cpu:.0f} %   ·   {m.get('ncpu', 1)} hilos", hot(cpu), bold))
            gpu = m.get("gpu")                                   # None: no se puede leer (sin NVIDIA): no «GPU — %»
            if gpu is not None:
                txt = f"GPU  {gpu} %"
                if m.get("vram_total"):
                    txt += f"   ·   memoria {dec(m.get('vram_used') or 0)} de {m['vram_total']:.0f} GB"
                if m.get("gpu_temp") is not None:
                    txt += f"   ·   {m['gpu_temp']} °C"
                lines.append((txt, hot(gpu), bold))
            ram = f"RAM  {dec(m.get('mem_used', 0))} de {m.get('mem_total', 0):.0f} GB"
            if m.get("mem_pct") is not None:
                ram += f"   ·   {m['mem_pct']:.0f} %"
            lines.append((ram, T.TEXT, bold))
            lines.append((f"Red  ↑ {dec(m.get('up', 0))} MB/s    ↓ {dec(m.get('down', 0))} MB/s",
                          T.MUTED, self._f(13)))
            ncpu = max(1, m.get("ncpu", 1))
            progs = [f"{k} {v / ncpu:.0f} %" for k, v in m.get("procs", [])[:3] if v / ncpu >= 1]
            if progs:
                lines.append((("Usan el Mac:  " if sys.platform == "darwin" else "Usan el equipo:  ")
                              + "  ·  ".join(progs), T.MUTED, self._f(13)))
        heights = [max(8.0, QFontMetrics(fn).height() + 4) for _, _, fn in lines]
        h = 44 + sum(heights) + 14
        r = QRectF(x0, top, w, h)
        p.setPen(QPen(_col(T.BORDER_HI, 0.8), 1))
        p.setBrush(_col(T.SURFACE, 0.78))
        p.drawRoundedRect(r, 18, 18)
        p.setPen(QColor(T.FAINT))
        p.setFont(self._f(11.5, QFont.Weight.Bold, spacing=2))
        p.drawText(QRectF(r.left() + 20, r.top() + 14, w - 40, 18), Qt.AlignmentFlag.AlignLeft, "EN MARCHA")
        y = r.top() + 40
        for (txt, col, fn), lh in zip(lines, heights):
            if txt:
                p.setFont(fn)
                xx = r.left() + 20
                if txt.startswith("● "):                       # programa trabajando: punto lima (no blanco)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(T.ACCENT))
                    p.drawEllipse(QPointF(xx + 4, y + lh / 2), 4, 4)
                    txt, xx = txt[2:], xx + 16
                p.setPen(QColor(col))
                p.drawText(QRectF(xx, y, r.right() - 20 - xx, lh), Qt.AlignmentFlag.AlignVCenter,
                           QFontMetrics(fn).elidedText(txt, Qt.TextElideMode.ElideRight, int(r.right() - 20 - xx)))
            y += lh
        return r.bottom()

    def _confetti(self, p: QPainter, W, H, cx, cy, age):
        """Confeti con los colores de RawFlow al terminar bien (2,5 s)."""
        if age > 2.6:
            return
        import random
        rnd = random.Random(7)
        cols = (T.ACCENT, T.OK, "#FFFFFF", "#9DE1FF", "#FFC56B")
        for _ in range(90):
            ang = rnd.uniform(0, 2 * math.pi)
            sp = rnd.uniform(220, 620)
            x = cx + math.cos(ang) * sp * age
            y = cy + math.sin(ang) * sp * age * 0.8 + 380 * age * age      # gravedad
            a = max(0.0, 1 - age / 2.6)
            p.save()
            p.translate(x, y)
            p.rotate(rnd.uniform(0, 360) + age * rnd.uniform(-400, 400))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_col(rnd.choice(cols), a))
            w = rnd.uniform(5, 10)
            p.drawRect(QRectF(-w / 2, -w / 4, w, w / 2))
            p.restore()

    # ---- número gigante (4-dic-2026)
    @staticmethod
    def _u(H) -> float:
        """Escala de lo pequeño (logo, cabecera, «pulsa esc»): 1 hasta 1080 p, 2 a 4K."""
        return max(1.0, min(2.0, H / 1080))

    def _lay(self, W, H) -> dict:
        """Dónde va cada cosa: margen izquierdo, columna de paneles a la derecha (si cabe) y el ancho del número."""
        gx = max(40.0, W * 0.078)
        px = W * 0.64
        pw = min(540.0, W - 40 - px)
        if pw < 300:
            pw = 0.0
        avail = (px - gx - 48) if pw else (W - 2 * gx)
        ps = 1.0
        if pw:                                               # paneles a escala (≤ 1,4) en pantallas de 1080 p o más
            top = 1.4 * self._u(H)                           # (≤ ×1,4 a 1080 p; a 4K, hasta ×2,8 si cabe)
            pw = min(W - 40 - px, 540 * max(1.0, min(top, H / 900)))
            ps = max(1.0, min(top, H / 900, pw / 400))
        return {"gx": gx, "px": px, "pw": pw, "ps": ps, "avail": avail, "H": H, "W": W}

    def _seg_rects(self, W, H) -> List[QRectF]:
        """Las 7 barras de abajo, una por paso."""
        n = len(self.steps)
        gx = max(40.0, W * 0.078)
        gap = max(8.0, W * 0.0094)
        sw = (W - 2 * gx - gap * (n - 1)) / n
        h = max(8.0, H * 0.0135)
        y = H * 0.80
        return [QRectF(gx + i * (sw + gap), y, sw, h) for i in range(n)]

    def _cur(self) -> int:
        return next((i for i, s in enumerate(self.state) if s == "run"), -1)

    # Qué carril de «EN MARCHA» cuenta las fotos de cada paso (live.set en cada motor)
    LANES = {"Mover": ("mover",), "Selección IA": ("ia",), "DxO": ("dxo",), "Imagen AI": ("bridge", "subida", "imagen"),
             "Retouch4me": ("ret",), "Luminar": ("lum",), "CineSlide": ("pres",), "JPEGmini": ("mini",)}
    _COUNT = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)*)(\s?[KMGT]?B)? de (\d+(?:[.,]\d+)*)(\s?[KMGT]?B)?")
    _NOT_COUNT = ("intento", "paso", "evento")
    NUM_ANIM = 0.35                       # s que tardan en rodar las cifras del número gigante

    @staticmethod
    def _int(s: str) -> float:
        try:
            return float(s.replace(".", "").replace(",", "")) if re.fullmatch(r"\d{1,3}([.,]\d{3})+", s) \
                else float(s.replace(",", "."))
        except ValueError:
            return -1.0

    def _count(self, cur: int):
        """La cuenta del paso; si ahora no hay ninguna pero ya hubo una EN ESTE paso, se queda esa (prueba con el evento
        real del 30-nov: entre «661 ya estaban hechas» y la foto 662 pasaron 36 s de mensajes del motor)."""
        c = self._count_now(cur)
        key = (cur, self.changed[cur])
        if c is not None and c[1] != "%":
            self._last_count = (key, c)
        elif c is None and self._last_count[0] == key:
            c = self._last_count[1]
        return c

    def _count_now(self, cur: int):
        """(número, «/ total» o «de 45 GB» o «%») del paso en marcha, de lo que ya cuenta ese paso: su carril de
        «EN MARCHA» («601 de 838 fotos»), el detalle o el estado (solo si llegaron en ESTE paso); si no, su %."""
        from . import live
        lanes = dict(live.lanes())
        srcs = [lanes[k] for k in self.LANES.get(self.steps[cur][0], ()) if lanes.get(k)]
        since = self.changed[cur]
        if self.detail and self.detail_t >= since:
            srcs.append(self.detail)
        if self.status and self.status_t >= since:
            srcs.append(self.status)
        srcs = [s for s in srcs if "comprobado" not in s]      # «✓ comprobado · 838 de 838…» es un resumen, no avance
        for s in srcs:                                   # «661 ya estaban hechas; sigo con las 177 que faltan» (Retouch4me)
            m = re.search(r"(\d[\d,]*) ya estaban hechas; sigo con las (\d[\d,]*)", s)
            if m:
                a, b = int(m.group(1).replace(",", "")), int(m.group(2).replace(",", ""))
                return f"{a:,}", f"/ {a + b:,}"
        for s in srcs:
            for m in self._COUNT.finditer(s):
                before = s[:m.start()].split()
                if before and before[-1].lower().strip("(«") in self._NOT_COUNT:
                    continue
                n, u1, tot, u2 = m.groups()
                if u1 and not u2:
                    continue
                if u2:                                       # «12,3 GB de 45,1 GB», «120 de 980 MB» → 12,3  de 45,1 GB
                    return n, f"de {tot}{u2}"
                if 0 <= self._int(n) <= self._int(tot) and self._int(tot) > 1:
                    return n, f"/ {tot}"
        if 0 < self.step_frac <= 1:
            # 4-dic-2026: un paso que solo da su % pero dice cuántas fotos son («Selección IA: separando 917 fotos…»)
            # enseña cuántas lleva: 412 / 917 (el % sale de contar fotos: es la misma cuenta)
            for s in srcs:
                m = re.search(r"(?<![\w.,])(\d{1,3}(?:,\d{3})+|\d+) fotos", s)
                if m and self._int(m.group(1)) > 1:
                    tot = self._int(m.group(1))
                    return f"{round(self.step_frac * tot):,}", f"/ {m.group(1)}"
            return f"{int(self.step_frac * 100)}", "%"
        return None

    def _name_font(self, L: dict, name: str) -> QFont:
        """Letra del nombre grande: un nombre largo («Se detuvo en Luminar») se achica hasta caber."""
        H, avail = L["H"], L["avail"]
        size = H * 0.095
        while size > H * 0.05 and QFontMetrics(self._f(size, QFont.Weight.Bold)).horizontalAdvance(name) > avail:
            size *= 0.94
        return self._f(size, QFont.Weight.Bold)

    def _big_texts(self, p: QPainter, L: dict, label: str, lcol: str, name: str, k: float, ncol: str = None):
        gx, H, avail = L["gx"], L["H"], L["avail"]
        p.setPen(_col(lcol, k))
        p.setFont(self._f(max(13.0, H * 0.024), QFont.Weight.ExtraBold, spacing=2))
        p.drawText(QRectF(gx, H * 0.14, avail, H * 0.045), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   label)
        f = self._name_font(L, name)
        p.setFont(f)
        p.setPen(_col(ncol or T.TEXT, k))
        p.drawText(QRectF(gx, H * 0.185 + 18 * (1 - k), avail, H * 0.13),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(f).elidedText(name, Qt.TextElideMode.ElideRight, int(avail)))

    def _big_number(self, p: QPainter, L: dict, n: str, of: str, col: str, a: float, roll: bool = True):
        """El número ENORME y, a su lado, el total en gris. Se achica si no cabe."""
        gx, H, avail = L["gx"], L["H"], L["avail"]
        size = H * 0.28
        while True:
            fb, fs = self._f(size, QFont.Weight.ExtraBold, tnum=True), self._f(size * 0.36, QFont.Weight.Bold, tnum=True)
            wn = QFontMetrics(fb).horizontalAdvance(n)
            wo = QFontMetrics(fs).horizontalAdvance(of) if of else 0
            if wn + (size * 0.07 + wo if of else 0) <= avail or size < H * 0.08:
                break
            size *= 0.93
        base = H * 0.315 + QFontMetrics(fb).ascent() * 0.86       # (las cifras no llegan a lo alto de la letra)
        x0 = gx - size * 0.035
        p.setFont(fb)
        now = time.monotonic()
        if n != self._num[1]:                                # cambió: el anterior se va hacia arriba (0,35 s)
            both = all(re.fullmatch(r"[\d.,]+", x) for x in (self._num[1], n))   # solo de cuenta a cuenta (no del reloj)
            self._num = (self._num[1], n, now if roll and both and a >= 1.0 and not self._rm else 0.0)
        old, _, t_num = self._num
        k = _ease((now - t_num) / self.NUM_ANIM) if t_num else 1.0
        if self._in_base and t_num and k < 1.0:             # rueda: fuera de la capa guardada (se pinta en cada fotograma)
            fm = QFontMetrics(fb)
            top = base - fm.ascent() * 0.86 - size * 0.32
            box = QRectF(x0 - size * 0.12, top, avail + size * 0.24, base + fm.descent() + size * 0.30 - top)
            self._num_job = (L, n, of, col, a, roll, box.toAlignedRect().adjusted(-2, -2, 2, 2))
            return
        if k >= 1.0 or len(old) != len(n):
            if k < 1.0:                                      # (de 99 a 100: cambia el ancho, fundido simple)
                p.setPen(_col(col, a * (1 - k)))
                p.drawText(QPointF(x0, base - size * 0.25 * k), old)
            p.setPen(_col(col, a * k))
            p.drawText(QPointF(x0, base + size * 0.25 * (1 - k)), n)
        else:                                                # solo ruedan las cifras que cambian
            fm = QFontMetrics(fb)
            top = base - fm.ascent() * 0.86 - size * 0.04
            p.save()
            p.setClipRect(QRectF(x0 - size * 0.1, top, wn + size * 0.2, base + fm.descent() * 0.5 - top))
            x = x0
            d = size * 0.8
            for co, cn in zip(old, n):
                if co == cn:
                    p.setPen(_col(col, a))
                    p.drawText(QPointF(x, base), cn)
                else:
                    p.setPen(_col(col, a * (1 - k)))
                    p.drawText(QPointF(x, base - d * k), co)
                    p.setPen(_col(col, a * k))
                    p.drawText(QPointF(x, base + d * (1 - k)), cn)
                x += fm.horizontalAdvance(cn)
            p.restore()
        if of:
            p.setPen(_col(T.FAINT, a))
            p.setFont(fs)
            p.drawText(QPointF(gx - size * 0.035 + wn + size * 0.07, base), of)

    # ---- 7-dic-2026 (el usuario: «cada proceso una animación a la hora de cada paso»): al lado del nombre del paso, su
    # icono (stepicons) moviéndose dentro de un anillo que se llena con el avance del paso (sin %: un cometa que gira).
    # Va FUERA de la capa guardada (se pinta en cada fotograma) y su recuadro entra en _moving().
    EMBLEM_IN = 0.55                      # s que tarda en entrar el icono al cambiar de paso (con un pequeño rebote)

    def _emblem_geom(self, W, H):
        """(cx, cy, radio) del anillo del paso en marcha, o None (sin paso, al acabar o si no cabe)."""
        cur = self._cur()
        if cur < 0 or self.fin:
            return None
        L = self._lay(W, H)
        f = self._name_font(L, self.steps[cur][0])
        wn = QFontMetrics(f).horizontalAdvance(self.steps[cur][0])
        R = H * 0.058
        cx = L["gx"] + wn + H * 0.035 + R
        if cx + R > L["gx"] + L["avail"]:
            return None
        return cx, H * 0.25, R

    def _emblem_rect(self, W, H) -> Optional[QRect]:
        g = self._emblem_geom(W, H)
        if g is None:
            return None
        cx, cy, R = g
        m = R * 1.25                                       # (el rebote lo agranda un poco)
        return QRectF(cx - m, cy - m, 2 * m, 2 * m).toAlignedRect().adjusted(-3, -3, 3, 3)

    def _emblem(self, p: QPainter, W, H, now: float, still: bool):
        g = self._emblem_geom(W, H)
        if g is None:
            return
        from . import stepicons
        cx, cy, R = g
        cur = self._cur()
        t = now - self.t0
        age = now - self.changed[cur] if self.changed[cur] else 9.0
        k = min(1.0, max(0.0, age / self.EMBLEM_IN)) if not self._rm else 1.0
        c1, c3 = 1.70158, 2.70158                          # «ease out back»: crece, se pasa un poco y se asienta
        sc = 0.55 + 0.45 * (1 + c3 * (k - 1) ** 3 + c1 * (k - 1) ** 2)
        a = _ease(k * 1.6)
        r = R * sc
        p.save()
        p.setOpacity(a)
        breathe = 0.0 if still else 0.5 + 0.5 * math.sin(t * 2.2)
        p.setPen(Qt.PenStyle.NoPen)
        glow = QRadialGradient(QPointF(cx, cy), r * 1.2)
        glow.setColorAt(0.0, _col(T.ACCENT, 0.13 + 0.06 * breathe))
        glow.setColorAt(1.0, _col(T.ACCENT, 0.0))
        p.setBrush(glow)
        p.drawEllipse(QPointF(cx, cy), r * 1.2, r * 1.2)
        pw = max(2.0, r * 0.075)
        box = QRectF(cx - r, cy - r, 2 * r, 2 * r)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_col(T.TEXT, 0.10), pw))
        p.drawEllipse(box)
        pen = QPen(QColor(T.ACCENT), pw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        if 0 < self._frac <= 1:                            # el anillo se llena con el avance del paso (suave)
            p.setPen(pen)
            p.drawArc(box, 90 * 16, -int(360 * 16 * self._frac))
        elif not still:                                    # sin %: un cometa que da vueltas (se ve que trabaja)
            head = (t * 0.55 % 1.0) * 360
            for j in range(10):
                pen.setColor(_col(T.ACCENT, (1 - j / 10) ** 1.6))
                p.setPen(pen)
                p.drawArc(box, int((90 - head + j * 9) * 16), -int(9 * 16))
        stepicons.paint(p, cur, cx, cy, r * 1.05, QColor(T.ACCENT), t, anim=not still)
        p.restore()

    def _seg_icon_rect(self, W, H, i: int) -> QRectF:
        """Icono pequeño del paso i, debajo de su barra y a la izquierda del nombre."""
        r = self._seg_rects(W, H)[i]
        s = QFontMetrics(self._f(max(12.0, H * 0.0185), QFont.Weight.DemiBold)).height() * 0.95
        return QRectF(r.left(), r.bottom() + 10, s, s)

    def _big(self, p: QPainter, L: dict, now: float):
        cur = self._cur()
        if cur < 0:
            self._big_texts(p, L, "EMPEZANDO", T.ACCENT, "Preparando…", 1.0)
            return
        age = now - self.changed[cur] if self.changed[cur] else 9.0
        k = _ease(age / 0.5)
        self._big_texts(p, L, f"PASO {cur + 1} DE {len(self.steps)}", T.ACCENT, self.steps[cur][0], k)
        c = self._count(cur)
        roll = True
        if c is None:
            # 4-dic-2026, prueba con el evento real del 30-nov: Luminar pasa 2,4 min abriendo, creando el catálogo y
            # aplicando CINEMA sin contar fotos (antes salía «71 % del evento», que no se entendía). Ahora: el reloj del
            # paso, que avanza cada segundo (se ve que sigue vivo), y lo que falta según la estimación.
            el = max(0, int(now - self.t0) - int(self.changed[cur] - self.t0)) if self.changed[cur] else 0
            h, rest = divmod(el, 3600)
            clock = f"{h}:{rest // 60:02d}:{rest % 60:02d}" if h else f"{rest // 60}:{rest % 60:02d}"
            tm = self.times[cur] if cur < len(self.times) else ""
            left = re.search(r"faltan? [^·]+", tm or "")
            c, roll = (clock, left.group(0).strip() if left else ""), False
        self._big_number(p, L, c[0], c[1], T.TEXT, k, roll)

    def _header(self, p: QPainter, W, H):
        """Arriba: el evento al lado del logo y, a la derecha, cuánto falta y a qué hora termina."""
        x = 68 + QFontMetrics(self._f(24, QFont.Weight.ExtraBold, spacing=4)).horizontalAdvance("RAWFLOW") + 28
        right = [] if self.power or self.fin else [
            (f"llevas {self.elapsed}" if self.elapsed else "", T.MUTED, self._f(15)),
            (self.left, T.ACCENT, self._f(15, QFont.Weight.Bold)),
            (self.end, T.MUTED, self._f(15))]
        right = [r for r in right if r[0]]
        sep = "   ·   "
        fsep = self._f(15)
        wr = sum(QFontMetrics(fn).horizontalAdvance(t) for t, _, fn in right) \
            + QFontMetrics(fsep).horizontalAdvance(sep) * max(0, len(right) - 1)
        xr = W - 40 - wr
        for k, (t, col, fn) in enumerate(right):
            if k:
                p.setFont(fsep)
                p.setPen(QColor(T.FAINT))
                p.drawText(QRectF(xr, 32, 200, 36), Qt.AlignmentFlag.AlignVCenter, sep)
                xr += QFontMetrics(fsep).horizontalAdvance(sep)
            p.setFont(fn)
            p.setPen(QColor(col))
            p.drawText(QRectF(xr, 32, wr + 10, 36), Qt.AlignmentFlag.AlignVCenter, t)
            xr += QFontMetrics(fn).horizontalAdvance(t)
        limit = (W - QFontMetrics(self._f(14, QFont.Weight.Bold)).horizontalAdvance(self.power) - 64) / 2 - 24 \
            if self.power else W - 40 - wr - 40
        fe, fsub = self._f(18, QFont.Weight.Bold), self._f(15)
        ne = QFontMetrics(fe).elidedText(self.ev_name, Qt.TextElideMode.ElideRight, int(max(60, limit - x)))
        p.setFont(fe)
        p.setPen(QColor(T.TEXT))
        p.drawText(QRectF(x, 32, limit - x, 36), Qt.AlignmentFlag.AlignVCenter, ne)
        xs = x + QFontMetrics(fe).horizontalAdvance(ne) + 16
        if self.subtitle and limit - xs > 80:
            p.setFont(fsub)
            p.setPen(QColor(T.MUTED))
            p.drawText(QRectF(xs, 32, limit - xs, 36), Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(fsub).elidedText(self.subtitle, Qt.TextElideMode.ElideMiddle, int(limit - xs)))

    def _segments(self, p: QPainter, W, H, now):
        """Una barra por paso: verde lo hecho, lima el de ahora (con su avance), gris lo que falta, a rayas lo
        desactivado y roja la que falló. Debajo, su nombre y su tiempo."""
        fn, ft = self._f(max(12.0, H * 0.0185), QFont.Weight.DemiBold), self._f(max(11.0, H * 0.016), QFont.Weight.Medium,
                                                                                  tnum=True)
        for i, r in enumerate(self._seg_rects(W, H)):
            st = self.state[i]
            rad = r.height() / 2
            age = now - self.changed[i] if self.changed[i] else 9.0
            if st == "off":
                p.setPen(QPen(QColor(T.BORDER_HI), 1.5, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
            else:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(T.SURFACE_2))
            p.drawRoundedRect(r, rad, rad)
            fill, col = 0.0, None
            if st in ("done", "skip"):
                fill, col = _ease(age / 0.5), T.OK
            elif st == "error":
                fill, col = 1.0, T.DANGER
            elif st == "run":
                if 0 < self.step_frac <= 1:
                    pass                                     # (su relleno se pinta encima, suave: ver _run_fill)
                else:                                        # sin «% del paso»: la barra entera, tenue
                    p.setBrush(_col(T.ACCENT, 0.28))
                    p.drawRoundedRect(r, rad, rad)
            if fill > 0 and col:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(col))
                p.drawRoundedRect(QRectF(r.left(), r.top(), max(r.height(), r.width() * fill), r.height()), rad, rad)
            ncol = {"run": T.TEXT, "done": T.MUTED, "skip": T.MUTED, "error": T.DANGER}.get(st, T.FAINT)
            ir = self._seg_icon_rect(W, H, i)                # 7-dic-2026: el icono del paso (el que trabaja se mueve:
            if st != "run":                                  # ese se pinta en cada fotograma, ver paintEvent)
                from . import stepicons
                stepicons.paint(p, i, ir.center().x(), ir.center().y(), ir.width() * 0.86,
                                QColor({"done": T.OK, "skip": T.OK}.get(st, ncol)))
            off = ir.width() + 8
            p.setFont(fn)
            p.setPen(QColor(ncol))
            lh = QFontMetrics(fn).height()
            p.drawText(QRectF(r.left() + off, r.bottom() + 10, r.width() - off, lh), Qt.AlignmentFlag.AlignLeft,
                       QFontMetrics(fn).elidedText(self.steps[i][0], Qt.TextElideMode.ElideRight, int(r.width() - off)))
            tm = self.times[i] if i < len(self.times) and self.times[i] else ""
            if st == "off" and not tm:
                tm = "Desactivado"
            if tm:
                p.setFont(ft)
                p.setPen(QColor({"run": T.ACCENT, "done": T.OK, "skip": T.OK, "error": T.DANGER}.get(st, T.FAINT)))
                p.drawText(QRectF(r.left() + off, r.bottom() + 12 + lh, r.width() - off, QFontMetrics(ft).height()),
                           Qt.AlignmentFlag.AlignLeft,
                           QFontMetrics(ft).elidedText(tm, Qt.TextElideMode.ElideRight, int(r.width() - off)))

    def _run_fill(self, p: QPainter, W, H):
        """El relleno lima del paso en marcha, con el avance suave (fuera de la capa guardada)."""
        if not 0 < self._frac <= 1:
            return
        for i, r in enumerate(self._seg_rects(W, H)):
            if self.state[i] == "run":
                rad = r.height() / 2
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(T.ACCENT))
                p.drawRoundedRect(QRectF(r.left(), r.top(), max(r.height(), r.width() * self._frac), r.height()), rad, rad)

    def _glint(self, p: QPainter, W, H, t):
        """Un brillo que recorre la barra del paso en marcha (dentro de lo avanzado; sin %, una franja lima que va y
        viene): se ve de reojo que sigue trabajando."""
        for i, r in enumerate(self._seg_rects(W, H)):
            if self.state[i] != "run":
                continue
            known = 0 < self._frac <= 1
            area = QRectF(r.left(), r.top(), max(r.height(), r.width() * self._frac), r.height()) if known else r
            bw = max(40.0, r.width() * 0.35)
            ph = (t * 0.6) % 1.0
            x = area.left() - bw + (area.width() + bw) * ph
            g = QLinearGradient(x, 0, x + bw, 0)
            c = "#FFFFFF" if known else T.ACCENT
            g.setColorAt(0, _col(c, 0))
            g.setColorAt(0.5, _col(c, 0.55 if known else 0.95))
            g.setColorAt(1, _col(c, 0))
            path = QPainterPath()
            path.addRoundedRect(area, r.height() / 2, r.height() / 2)
            p.save()
            p.setClipPath(path)
            p.fillRect(QRectF(x, area.top(), bw, area.height()), g)
            p.restore()

    def _check(self, p: QPainter, x, y, s, f, color, w):
        path = QPainterPath()
        pts = [QPointF(x - s * 0.9, y + 0.05 * s), QPointF(x - s * 0.25, y + s * 0.65), QPointF(x + s, y - s * 0.6)]
        seg1 = math.dist((pts[0].x(), pts[0].y()), (pts[1].x(), pts[1].y()))
        seg2 = math.dist((pts[1].x(), pts[1].y()), (pts[2].x(), pts[2].y()))
        L = (seg1 + seg2) * f
        path.moveTo(pts[0])
        if L <= seg1:
            k = L / seg1
            path.lineTo(pts[0] + (pts[1] - pts[0]) * k)
        else:
            path.lineTo(pts[1])
            k = (L - seg1) / seg2
            path.lineTo(pts[1] + (pts[2] - pts[1]) * k)
        p.setPen(QPen(QColor(color), w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

    def _detail_y(self, H):
        """(y, alto) del renglón de detalle, debajo del estado."""
        return H * 0.665 + max(15.0, H * 0.026) * 1.5, max(13.0, H * 0.019) * 1.6

    def _detail(self, p: QPainter, W, H, now):
        L = self._lay(W, H)
        f = self._f(max(15.0, H * 0.026), QFont.Weight.DemiBold)
        p.setPen(QColor(T.TEXT))
        p.setFont(f)
        cur = self._cur()
        if not (cur >= 0 and self.changed[cur] and self.status_t < self.changed[cur]):   # (no el del paso anterior)
            p.drawText(QRectF(L["gx"], H * 0.665, L["avail"], QFontMetrics(f).height() + 4), Qt.AlignmentFlag.AlignLeft,
                       QFontMetrics(f).elidedText(self.status, Qt.TextElideMode.ElideRight, int(L["avail"])))
        if cur >= 0 and self.changed[cur] and self.detail_t < self.changed[cur]:
            return                                         # el detalle es del paso anterior: no se enseña
        if now - self.detail_t >= 0.45:                    # quieto: va en la capa guardada; cambiando, se pinta aparte
            self._detail_lines(p, W, H, now)

    def _detail_lines(self, p: QPainter, W, H, now):
        """El renglón de detalle: el texto anterior sube y se va mientras el nuevo entra (0,35 s)."""
        L = self._lay(W, H)
        y, h = self._detail_y(H)
        f = _ease((now - self.detail_t) / 0.35)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        fn = self._f(max(13.0, H * 0.019))
        p.setFont(fn)
        for txt, a, dy in ((self.old_detail, 1 - f, -10 * f), (self.detail, f, 10 * (1 - f))):
            if txt and a > 0.01:
                p.setPen(_col(T.MUTED, a))
                p.drawText(QRectF(L["gx"], y + dy, L["avail"], h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           QFontMetrics(fn).elidedText(txt, Qt.TextElideMode.ElideMiddle, int(L["avail"])))

    def _final(self, p: QPainter, L: dict, now):
        """Al acabar: «¡LISTO!» y el número de fotos finales ENORME en verde (o, si se detuvo, el motivo)."""
        ok, title, text, t0 = self.fin[:4]
        f = _ease((now - t0) / 0.6)
        col = T.OK if ok else T.DANGER
        H, gx, avail = L["H"], L["gx"], L["avail"]
        m = re.match(r"\s*(\d[\d.,]*) fotos finales", text) if ok else None
        label = title.strip("¡! ").upper() if ok else "SE DETUVO"
        self._big_texts(p, L, label, col, "Fotos finales" if m else title, f)
        rest = text
        if m:
            self._big_number(p, L, m.group(1), "", col, f)
            rest = text[m.end():].lstrip(" ,·")
            rest = rest[:1].upper() + rest[1:]
        fs = self._f(max(15.0, H * 0.026) if m else max(16.0, H * 0.034), QFont.Weight.Medium)
        p.setFont(fs)
        p.setPen(_col(T.MUTED if m else T.TEXT, f))
        y = H * 0.665 if m else H * 0.36
        p.drawText(QRectF(gx, y, avail, H * 0.12 if m else H * 0.40),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap), rest)


class MonitorsButton(QWidget):
    """«Apagar monitores», abajo a la DERECHA de la pantalla de proceso (el «Parar» va a la izquierda). Ventanita aparte
    (la pantalla de proceso no recibe clics), sin coger el foco; los clics de RawFlow que caigan aquí van a la app de
    debajo (winscreen.AVOID)."""

    def __init__(self):
        flags = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.btn = QPushButton("⏻  Apagar monitores")
        self.btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setMinimumSize(210, 48)
        self.btn.setToolTip("Apaga los monitores (ahorra luz) mientras RawFlow sigue trabajando; se encienden solos un "
                            "momento cuando RawFlow tiene que mirar Imagen, Bridge o Luminar.\nPulsa ENTER para "
                            "encenderlos.\n"
                            "No uses Win+L: con Windows bloqueado RawFlow no puede manejar Imagen, Bridge ni Luminar.")
        self.btn.setStyleSheet(                            # fondo SÓLIDO: lo transparente de una ventana así no recibe clics
            f"QPushButton {{ background: {T.SURFACE}; border: 1px solid {T.BORDER_HI}; color: {T.TEXT}; "
            f"border-radius: 12px; font-weight: 600; font-size: 15px; padding: 0 18px; }}"
            f"QPushButton:hover {{ background: {T.SURFACE_2}; border-color: {T.ACCENT}; }}")
        self.btn.clicked.connect(self._off)
        # 30-nov-2026 (el usuario: «un botón de apagar la PC por completo cuando termine el proceso»): interruptor;
        # empieza APAGADO en cada evento. Solo apaga si el evento termina BIEN (y tras la copia de seguridad).
        self.pc = QPushButton()
        self.pc.setCheckable(True)
        self.pc.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.pc.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pc.setMinimumSize(210, 48)
        self.pc.setToolTip(f"Encendido: cuando el evento termine BIEN (y acabe la copia de seguridad), {self.PC} se "
                           "apaga sola con 60 s de aviso que puedes cancelar.\nSi el evento se para con un error, NO se "
                           "apaga (para que puedas reintentar).")
        self.pc.setStyleSheet(
            f"QPushButton {{ background: {T.SURFACE}; border: 1px solid {T.BORDER_HI}; color: {T.MUTED}; "
            f"border-radius: 12px; font-weight: 600; font-size: 14px; padding: 0 18px; }}"
            f"QPushButton:hover {{ background: {T.SURFACE_2}; }}"
            f"QPushButton:checked {{ color: {T.ACCENT_INK}; background: {T.ACCENT}; border-color: {T.ACCENT}; }}")
        self.pc.toggled.connect(self._pc_text)
        self._pc_text(False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self.pc)
        lay.addWidget(self.btn)
        # (4-dic-2026) En el Mac no hay «Apagar monitores»: ahí RawFlow lee la pantalla con rfui y, con los monitores
        # dormidos, Imagen y Retouch4me fallarían (en Windows se encienden solos al mirar). Antes el botón salía en el
        # Mac y no hacía nada.
        self.btn.setVisible(sys.platform == "win32")

    PC = "el Mac" if sys.platform == "darwin" else "la PC"

    def _pc_text(self, on: bool):
        self.pc.setText(f"{'✓' if on else '○'}  Apagar {self.PC} al terminar")

    def shutdown_after(self) -> bool:
        return self.pc.isChecked()

    def open(self, screen=None):
        """Abajo a la derecha de `screen` (la pantalla de proceso)."""
        self.pc.setChecked(False)                          # cada evento empieza sin apagar la PC
        self.adjustSize()
        g = (screen or QGuiApplication.primaryScreen()).geometry()
        self.move(g.right() - self.width() - 28, g.bottom() - self.height() - 28)
        self.show()
        self.raise_()
        set_level(self, LEVEL_MAIN + 1)
        import sys
        if sys.platform == "win32":
            try:
                from . import winscreen
                hwnd = int(self.winId())
                if hwnd not in winscreen.AVOID:
                    winscreen.AVOID.append(hwnd)
            except Exception:  # noqa: BLE001
                pass

    def _off(self):
        """Apaga los monitores de verdad (winscreen.monitors_off: se encienden solos cuando RawFlow tiene que mirar la
        pantalla, y con ENTER se encienden y se quedan así)."""
        import sys
        import threading
        if sys.platform != "win32":
            return
        from . import winscreen
        threading.Thread(target=winscreen.monitors_off, daemon=True, name="apagar-monitores").start()

    def close_all(self):
        import sys
        if sys.platform == "win32":
            try:
                from . import winscreen
                winscreen.monitors_on()
            except Exception:  # noqa: BLE001
                pass
        self.hide()


class StopButton(QWidget):
    """Botón «Parar» SIEMPRE a mano durante el evento (25-nov-2026, pedido del usuario: Esc ×3 no le respondía y no
    había otra forma de parar). Es una ventanita aparte, encima de la pantalla de proceso (que no recibe clics), abajo
    a la izquierda. Dos clics para que uno suelto no pare un evento de horas: el primero pregunta («¿Parar? Pulsa otra
    vez») y a los 4 s vuelve a su sitio. No coge el foco (no estorba a las apps que RawFlow maneja) ni sale en las
    capturas que RawFlow lee."""
    stop = Signal()

    def __init__(self):
        flags = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.btn = QPushButton("■  Parar", objectName="danger")
        self.btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setMinimumSize(190, 48)
        self.btn.setStyleSheet(                            # fondo SÓLIDO: lo transparente de una ventana así no recibe clics
            f"QPushButton {{ background: {T.SURFACE}; border: 1px solid {T.DANGER}; color: {T.DANGER}; "
            f"border-radius: 12px; font-weight: 600; font-size: 15px; padding: 0 18px; }}"
            f"QPushButton:hover {{ background: {T.SURFACE_2}; }}"
            f"QPushButton:disabled {{ color: {T.MUTED}; border-color: {T.BORDER_HI}; }}")
        self.btn.clicked.connect(self._clicked)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.btn)
        self._armed = False
        self._back = QTimer(self, interval=4000, singleShot=True)
        self._back.timeout.connect(self._reset)

    def _reset(self):
        self._armed = False
        self.btn.setEnabled(True)
        self.btn.setText("■  Parar")

    def _clicked(self):
        if not self._armed:
            self._armed = True
            self.btn.setText("¿Parar? Pulsa otra vez")
            self._back.start()
            return
        self._back.stop()
        self.btn.setText("Parando…")
        self.btn.setEnabled(False)
        self.stop.emit()

    def open(self, screen=None):
        """Abajo a la izquierda de `screen` (la pantalla de proceso)."""
        self._back.stop()
        self._reset()
        self.adjustSize()
        g = (screen or QGuiApplication.primaryScreen()).geometry()
        self.move(g.left() + 28, g.bottom() - self.height() - 28)
        self.show()
        self.raise_()
        set_level(self, LEVEL_MAIN + 1)
        import sys
        if sys.platform == "win32":                       # los clics de RawFlow que caigan aquí van a la app de debajo
            try:
                from . import winscreen
                hwnd = int(self.winId())
                if hwnd not in winscreen.AVOID:
                    winscreen.AVOID.append(hwnd)
            except Exception:  # noqa: BLE001
                pass
