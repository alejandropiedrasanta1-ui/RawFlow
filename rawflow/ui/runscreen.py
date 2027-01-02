"""Pantalla de proceso de RawFlow: ocupa TODA la pantalla mientras trabaja (por encima de la barra de menús
y del Dock), tapa DxO, Imagen, Bridge y Retouch4me y enseña en grande qué paso va, cuánto falta y qué hace.

Diseño «número gigante» (4.55, 4-dic-2026: la propuesta 2 de 5 en video, elegida por el usuario): para leerse desde
el otro lado del salón. Arriba a la izquierda el paso («PASO 5 DE 7» y su nombre en grande), debajo el número de
fotos ENORME («601 / 838», sacado de lo que ya cuentan los pasos: «601 de 838 retocadas»…), y abajo 7 barras, una por
paso, con su tiempo. A la derecha, lo que trabaja ahora (con sus curvas de CPU, GPU y memoria) y «PROBLEMAS». Al acabar, el número de fotos finales en verde.

No recibe clics ni el foco (RawFlow maneja las apps de debajo). El ratón y el teclado ya NO se bloquean (23-nov-2026);
inputlock.py solo escucha «Esc tres veces» para cancelar. Todo se dibuja a mano a ~60 fps con animaciones suaves.
"""
from __future__ import annotations

import math
import os
import re
import sys
import threading
import time
from pathlib import Path
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QFont, QFontMetrics, QGuiApplication, QIcon, QImage,
                           QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient, QRegion,
                           QTransform)
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from rawflow import theme as T
from rawflow.overlays import LEVEL_COVER, set_level
from rawflow.widgets import font, lector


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
# (8-dic-2026, mejora 93) RAWFLOW_FPS=1: en la esquina de abajo a la izquierda, los fps de verdad y lo que cuesta pintar
FPS_HUD = os.environ.get("RAWFLOW_FPS") == "1"
# (8-dic-2026, mejora 77) en pantallas muy anchas (3440×1440) el contenido va en un bloque centrado, como mucho tan ancho
# como una pantalla 16:9 de su mismo alto (y nunca menos de 1800 px): a 1920×1080, 1440×900 o 4K no cambia nada
MAX_ASPECT, MIN_MAXW = 16 / 9, 1800.0


def _inset(g) -> int:
    """(8-dic-2026) Cuánto se mete el bloque centrado de RunScreen en una pantalla muy ancha: «Parar», «Ver carpeta» y
    «Apagar monitores» van en sus esquinas (antes, en las de la pantalla, lejos de todo lo demás a 3440×1440)."""
    return RunScreen._content(g.width(), g.height())[0]
# (8-dic-2026, mejora 31) nombres cortos para las barras de abajo cuando el entero no cabe (pantallas de 1366 o 1440 px)
SHORT = {"Selección IA": "Selección", "Imagen AI": "Imagen", "Retouch4me": "Retouch", "Nivelar · RawFlow": "Nivelar"}
# (8-dic-2026, mejora 35) cada paso tiñe el fondo con su color, muy tenue (va en el fondo pequeño: no cuesta nada)
TINT = {"Mover": "#8DA2C0", "DxO": "#2EC4B6", "Selección IA": "#A585FF", "Imagen AI": T.ACCENT,
        "Nivelar · RawFlow": T.ACCENT, "Retouch4me": "#FF5FC8", "Luminar": T.WARN, "CineSlide": "#4FD8FF",
        "JPEGmini": T.OK}
TINT_S = 0.8                          # s que tarda el color de un paso en dejar paso al del siguiente
# (8-dic-2026, mejora 33) la última foto terminada: dónde se busca (en este orden), cada cuánto y a qué tamaño
THUMB_DIRS = ("Fotos finales", "Original/Retouch4me", "Original/Imagen AI", "Original/JPEG sin Imagen")   # (sin número: 14-dic-2026)
THUMB_EVERY, THUMB_FADE, THUMB_SIDE = 4.0, 0.4, 360
# (8-dic-2026, mejora 56) la franja de avisos bajo la cabecera: su color según el tono
BANNER_TONES = {"warn": T.WARN, "error": T.DANGER, "info": T.ACCENT}
BANNER_S = 0.35
SKIP_COL = T.MUTED                    # (20-dic-2026, nº 37) paso «ya estaba hecho»: gris, no el verde de lo hecho ahora


_CV: list = []


def _live_frame():
    """(16-dic-2026) Lo que se ve ahora en el monitor de trabajo, si una app del evento (Imagen, Bridge, Luminar…)
    trabaja en él: (cuándo, JPEG, nombre de la app) o None (ver envivo.py)."""
    try:
        from rawflow import envivo
        return envivo.live()
    except Exception:  # noqa: BLE001
        return None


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


def _px(v: float, dpr: float) -> int:
    """Píxeles de verdad que ocupa `v`, hacia arriba. (24-dic-2026) Un monitor de 3440 al 150 % mide 2293 × 1,5 = 3439,5: con int() faltaba la última
    columna, y ahí se quedaba, todo el evento, lo último que se hubiera pintado (el lima de la mancha)."""
    return math.ceil(v * dpr - 1e-6)


def _col(hex_: str, a: float = 1.0) -> QColor:
    c = QColor(hex_)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def _vaiven(x: float) -> float:
    """0→1 que arranca y frena (cúbica): para lo que cruza la pantalla."""
    x = max(0.0, min(1.0, x))
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def _back(x: float) -> float:
    """«Ease out back» (0→1): crece, se pasa un poco y se asienta."""
    x = max(0.0, min(1.0, x))
    c1 = 1.70158
    return 1 + (c1 + 1) * (x - 1) ** 3 + c1 * (x - 1) ** 2


def _mix(a: str, b: str, k: float, alpha: float = 1.0) -> QColor:
    """El color de `a` a `b` (k de 0 a 1)."""
    ca, cb = QColor(a), QColor(b)
    k = max(0.0, min(1.0, k))
    return QColor.fromRgbF(ca.redF() + (cb.redF() - ca.redF()) * k, ca.greenF() + (cb.greenF() - ca.greenF()) * k,
                           ca.blueF() + (cb.blueF() - ca.blueF()) * k, max(0.0, min(1.0, alpha)))


def _dec(v: float, d: int = 1) -> str:
    """Un decimal como los demás de la pantalla. (22-dic-2026, boda real: «3.1 s por foto» y, al lado, «3,3 s/foto», con
    «1,044 / 1,044» encima.) Miles con coma y decimales con punto, como los escribe Windows en Guatemala."""
    return f"{v:.{d}f}"


def _newest_jpeg(ev: str):
    """(ruta, fecha, tamaño) del JPEG más nuevo YA ESCRITO (lleva ≥ 1,5 s sin cambiar) de la primera carpeta de
    THUMB_DIRS que tenga alguno, o None. Se llama en otro hilo, nunca en el de la pantalla."""
    limit = time.time() - 1.5
    for sub in THUMB_DIRS:
        best = None
        try:
            with os.scandir(os.path.join(ev, *sub.split("/"))) as it:
                for d in it:
                    n = d.name
                    if n.startswith(".") or not n.lower().endswith((".jpg", ".jpeg")):
                        continue
                    try:
                        if not d.is_file():
                            continue
                        st = d.stat()
                    except OSError:
                        continue
                    if st.st_mtime <= limit and (best is None or st.st_mtime > best[1]):
                        best = (d.path, st.st_mtime, st.st_size)
        except OSError:
            continue
        if best is not None:
            return best
    return None


def _decode_thumb(path: str, side: int) -> QImage | None:
    """La foto en pequeño (lado largo ≈ `side`). Con OpenCV (Windows) se lee y se decodifica ya reducida a 1/2, 1/4 u
    1/8 SOLTANDO el intérprete (no frena la pantalla); sin él (Mac), QImageReader ya escalado. Con su giro (EXIF)."""
    try:
        r, vivo = lector(path)                           # (31-dic-2026: leída de una vez y soltada; abierta, no se dejaba borrar ni sustituir)
    except OSError:
        return None
    sz = r.size()                                        # (solo lee la cabecera)
    long_ = max(sz.width(), sz.height()) if sz.isValid() else 0
    cv = _cv_resize()
    if cv is not None and long_ > 0:
        try:
            import cv2
            np = cv[0]
            red = next((f for f in (8, 4, 2) if long_ / f >= side), 1)
            flag = {8: cv2.IMREAD_REDUCED_COLOR_8, 4: cv2.IMREAD_REDUCED_COLOR_4, 2: cv2.IMREAD_REDUCED_COLOR_2,
                    1: cv2.IMREAD_COLOR}[red]
            a = cv2.imdecode(np.frombuffer(vivo[0], dtype=np.uint8), flag)
            if a is not None and a.size:
                h, w = a.shape[:2]
                s = side / max(w, h)
                if s < 1:
                    a = cv2.resize(a, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA)
                a = np.ascontiguousarray(a)
                h, w = a.shape[:2]
                return QImage(a.data, w, h, w * 3, QImage.Format.Format_BGR888).copy()
        except Exception:  # noqa: BLE001  (con Qt, abajo)
            pass
    r.setAutoTransform(True)
    if long_ > side:
        r.setScaledSize(sz.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio))
    img = r.read()
    return None if img.isNull() else img


def _clock_min(txt: str) -> int:
    """(nº 20) Minutos desde las 0:00 de la primera hora «7:49 PM» de un texto (-9999 si no hay)."""
    m = re.search(r"(\d{1,2}):(\d{2})\s*([AP]M)?", txt or "")
    if not m:
        return -9999
    h, mi = int(m.group(1)), int(m.group(2))
    if m.group(3):
        h = h % 12 + (12 if m.group(3) == "PM" else 0)
    return h * 60 + mi


def _shape(txt) -> str:
    """El texto sin sus cifras: «102 / 249 DNG · quedan 6:25» y «103 / 249 DNG · quedan 6:22» tienen la misma forma."""
    import re
    return re.sub(r"\d+", "#", txt or "")


class RunScreen(QWidget):
    def __init__(self, steps: list[tuple]):
        flags = (Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.WindowTransparentForInput)
        super().__init__(None, flags)
        self._ola, self._ola_t, self._prints, self._prints_t, self._prints_n = None, 0.0, [], 0.0, 0      # (24-dic-2026) la mancha y las fotos
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)       # pintamos todo: Qt no borra antes
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.steps = steps
        n = len(steps)
        self.state = ["wait"] * n
        self.changed = [0.0] * n          # cuándo cambió cada paso (para animar)
        self._ran = [False] * n           # (22-dic-2026) el que ACABA de dejar de estar en marcha: su barra se encoge
        self._left_at = [0.0] * n         # …y por dónde iba su barra al acabar: el verde sigue desde ahí, no desde 0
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
        self.fin: tuple | None = None   # (ok, título, texto, momento)
        self.on_done: Callable | None = None
        self._bg, self._bg_t, self._op, self._fonts = None, -1.0, -1.0, {}
        self._bg_next, self._bg_busy = None, False    # el fondo siguiente, hecho en otro hilo (ver _render_base)
        self._base, self._base_key, self._base_t = None, None, 0.0
        self._in_base, self._num_job = False, None    # el número gigante que rueda: se pinta fuera de la capa
        self.timer = QTimer(self, interval=FRAME_MS)    # 30 fps (4.24; antes 15: el anillo y las ondas daban saltitos)
        if sys.platform == "win32":                     # (temporizador de precisión: ver ECO_MS)
            self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._boost = 0.0                 # hasta cuándo va fluida aunque esté en ahorro (al cambiar de paso)
        self._last_paint = 0.0
        self._cost, self._fast = 0.0, False     # lo que cuesta pintar (media) y si va a 60 fps (solo Windows)
        from rawflow.anim import FrameBudget
        self._budget = FrameBudget(12.0)        # (4.65) Mac: fps según lo que cuesta pintar la pantalla entera
        self.timer.timeout.connect(self._frame)
        self._full_t = 0.0
        # 30-nov-2026 (a petición): los problemas de ESTE evento, en vivo, en la pantalla grande (bajo «EN MARCHA»)
        self.problems_path = None          # problemas.log (lo pone la ventana principal)
        self.problems: list[dict] = []
        self._prob_since, self._prob_t, self._prob_size = "", 0.0, -1
        # (8-dic-2026) mejoras 33-38, 56, 64 y 93 (ver set_late, set_banner, set_event_dir, finish…)
        self._late, self._late_t = [False] * n, [0.0] * n      # (38) paso que va tarde: su barra en ámbar
        self._hdr_anim: dict = {}          # (37) {"left"/"end": (texto anterior, cuándo cambió)}
        self._banner_txt, self._banner_tone, self._banner_on, self._banner_t = "", "warn", False, 0.0    # (56)
        self._speed: list = []             # (34) [(momento, fotos)] del paso en marcha
        self._speed_key, self._speed_t, self._speed_rate, self._speed_txt = None, 0.0, 0.0, ""
        self._bg_key, self._bg_old, self._bg_xt = None, None, 0.0    # (35) el fondo con el color del paso, y el de antes
        self._bg_mix = None                # (35) la mezcla de los dos mientras cambia: (escalón, imagen)
        self._ev_dir: Path | None = None                    # (33) la carpeta del evento (la última foto terminada)
        self._thumb = self._thumb_old = self._thumb_next = None
        self._thumb_t0 = self._thumb_poll = 0.0
        self._thumb_busy, self._thumb_area, self._thumb_cache = False, None, {}
        self._last_big = ("", "")          # (64) el último número gigante (y su «/ total»): al acabar cuenta desde ahí
        self._fin_total, self._fin_from = 0, 0
        self._hud = [0.0, 0.0]             # (93) [último pintado, intervalo medio entre pintados]
        # (20-dic-2026, MEJORAS-400 nº 1 y 2) el renglón de estado se funde al cambiar («Imagen AI…» → «Bridge
        # exportando…») y el nombre grande se desliza («Imagen AI» → «Adobe Bridge»): antes saltaban
        self._old_status, self._status_ct = "", 0.0
        self._name_anim = ("", "", 0.0)    # (nombre anterior, el de ahora, cuándo cambió dentro del MISMO paso)
        # (nº 9 y 10) la pastilla de ritmo: el último ritmo enseñado, cuándo latió, si va lento y desde cuándo
        self._speed_seen, self._speed_pulse_t, self._speed_slow, self._speed_slow_t = 0.0, -9.0, False, -9.0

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
        op = _ease((now - self.t0) / 0.30)          # (8-dic-2026, mejora 63) entra en 0,3 s (antes 0,45)
        if self._ola is not None:                    # (24-dic-2026) la mancha ya la trae: no se funde además. Hasta su primer fotograma no se
            op = 1.0 if self._ola_t else 0.0         # enseña (si no, un instante en negro)
        wk = getattr(self, "_wake_t", 0.0)           # (20-dic-2026, nº 35) al encenderse los monitores, 250 ms
        if wk and not self._rm:
            op = min(op, _ease((now - wk) / self.WAKE_S))
        if self.fin and len(self.fin) == 5:
            f = (now - self.fin[4]) / 0.45
            if f >= 1 and not self._closing:
                self._closing = True
                QTimer.singleShot(0, self._close_now)
            op = min(op, 1 - _ease(f))
        if abs(op - self._op) > 0.004:
            self._op = op
            self.setWindowOpacity(op)
        if op >= 1.0 and self.tapado is not None:
            self.tapa()

    tapado: Callable | None = None        # (24-dic-2026) a quién avisar, una vez, cuando la mancha ya cubre el monitor (la ventana de RawFlow, que se esconde)

    def tapa(self) -> None:
        cb, self.tapado = self.tapado, None
        if cb is not None:
            cb()

    WAKE_S = 0.25

    def wake_fade(self):
        """(20-dic-2026, MEJORAS-400 nº 35) Los monitores se acaban de encender: la pantalla entra fundida (250 ms) en vez
        de aparecer de golpe."""
        if self.isVisible() and not self._rm:
            self._wake_t = time.monotonic()
            self._boost = self._wake_t + 0.5

    def _frame(self):
        """Cada fotograma repinta solo lo que se mueve; la pantalla entera, 1 vez por segundo o en fundidos."""
        now = time.monotonic()
        self._fade(now)
        if self._ola is not None:                    # la mancha, a 60 por segundo y la pantalla entera
            if self.timer.interval() != FAST_MS:
                self.timer.setInterval(FAST_MS)
            self.update(self._ola_region(now))
            return
        self._poll_problems(now)
        self._speed_tick(now)
        self._thumb_tick(now)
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
        from rawflow import live
        t = now - self.t0
        # (7-dic-2026) mientras ruedan las cifras del número gigante, la capa NO se rehace en cada fotograma: el número
        # se pinta encima, solo en su recuadro (ver _big_number y paintEvent). Antes: ~24 capas enteras por cada foto.
        # (24-dic-2026: al acabar, a los 2 s ya está todo quieto en la capa; lo que sigue —confeti, fotos— va encima)
        animating = ((self.fin is not None and now - self.fin[3] < 2.0) or t < 0.6 or any(c and now - c < 0.8 for c in self.changed)
                     or (not self._rm and any(c and s == "done" and now - c < self.TICK_S + 0.05
                                              for c, s in zip(self.changed, self.state)))
                     # (nº 31) el paso que falló late 3 veces (1,8 s)
                     or any(c and s == "error" and now - c < 1.9 for c, s in zip(self.changed, self.state))
                     # (8-dic-2026) lo que se anima un momento DENTRO de la capa: el texto de la cabecera que cambia (37),
                     # la barra que pasa a ámbar (38), el color del paso en el fondo (35) y la franja de avisos (56)
                     or any(now - a[1] < 0.3 for a in self._hdr_anim.values())
                     or any(c and now - c < 0.6 for c in self._late_t)
                     or self._bg_old is not None or (self._banner_t and now - self._banner_t < BANNER_S)
                     # (20-dic-2026, nº 1 y 2) el estado que se funde y el nombre que se desliza
                     or self._status_k(now) < 1.0 or self._name_k(now) < 1.0
                     # (nº 9 y 10) la pastilla de ritmo que late o cambia de color
                     or now - getattr(self, "_speed_pulse_t", -9.0) < 0.6
                     or now - getattr(self, "_speed_slow_t", -9.0) < 0.6
                     or 0 < now - getattr(self, "_end_hl", 0.0) < self.END_HL_S + 0.35)   # (nº 20)
        th = self._thumb
        key = (self.width(), self.height(), tuple(self.state), tuple(self.times), self.left, self.elapsed, self.end,
               self.status, self.detail, self.ev_name, self.subtitle, self.esc, int(t),
               round(self.step_frac, 2), self.power, now - self.detail_t < 0.45, live.version(),
               len(self.problems), self._prob_size, bool(self.problems_path), self._rolling(now),
               self._speed_txt, tuple(self._late), self._banner_txt, self._banner_tone, self._banner_on,
               th[0] if th else None, self._thumb_fading(now), self._tint_for())
        return animating, key

    def _rolling(self, now: float) -> bool:
        """¿Están rodando las cifras del número gigante?"""
        return bool(self._num[2]) and now - self._num[2] < self.NUM_ANIM + 0.05

    STATUS_FADE = 0.30                    # (nº 1) s del fundido del renglón de estado
    NAME_SLIDE = 0.40                     # (nº 2) s del deslizamiento del nombre grande

    def _status_k(self, now: float) -> float:
        """(20-dic-2026, nº 1) Avance (0→1) del fundido del renglón de estado; 1 = quieto."""
        if self._rm or not self._status_ct or not self._old_status:
            return 1.0
        return min(1.0, (now - self._status_ct) / self.STATUS_FADE)

    def _name_k(self, now: float) -> float:
        """(20-dic-2026, nº 2) Avance (0→1) del deslizamiento del nombre grande; 1 = quieto."""
        t = self._name_anim[2]
        if self._rm or not t:
            return 1.0
        return min(1.0, (now - t) / self.NAME_SLIDE)

    def _moving(self, now: float) -> QRegion:
        """Lo que se mueve en cada fotograma (fuera de la capa guardada): el punto del logo, el brillo que recorre la
        barra del paso en marcha y, mientras cambia, el renglón de detalle."""
        W0, H = self.width(), self.height()
        x0, W = self._content(W0, H)                       # (mejora 77: el bloque centrado; aquí, en sus coordenadas)
        u = self._u(H)
        reg = QRegion(QRect(int(28 * u), int(32 * u), int(36 * u) + 2, int(36 * u) + 2))
        for i, r in enumerate(self._seg_rects(W, H)):
            if self.state[i] == "run":
                m = r.height() * 1.3                       # (el halo de la punta y el «41 %» de encima)
                reg += r.adjusted(-m, -(self._pct_h(H) + m * 0.7), m, m).toAlignedRect()
                reg += self._seg_icon_rect(W, H, i).adjusted(-3, -3, 3, 3).toAlignedRect()
        er = self._emblem_rect(W, H)
        if er is not None:
            reg += er
        if now - self.detail_t < 0.5:
            y, h = self._detail_y(H)
            reg += QRect(0, int(y) - 14, W, int(h) + 28)
        if self._num_job is not None and self._rolling(now):
            reg += self._num_job[-1]
        if self._thumb_area is not None and self._thumb_fading(now):      # (33) la foto nueva entra fundida
            reg += self._thumb_region()
        dot = getattr(self, "_live_dot", None)
        if dot and self._thumb_area is not None:          # (nº 14) el punto de «EN VIVO»
            reg += QRectF(dot[0] - dot[2] - 2, dot[1] - dot[2] - 2, 2 * dot[2] + 4, 2 * dot[2] + 4).toAlignedRect()
        if self.power and not self.fin:                    # (55) la pila del aviso de batería late
            reg += self._power_icon_rect(W, H).toAlignedRect().adjusted(-3, -3, 3, 3)
        if x0:
            reg.translate(x0, 0)
        if FPS_HUD:
            reg += QRect(0, H - 30, 300, 30)
        return reg

    # ------------------------------------------------------------- control
    OLA_S, OLA_TRAS = 0.66, 0.17          # s que tarda la mancha en llenar la pantalla; y cuánto la sigue la pantalla de proceso

    def _prepara_ola(self, scr, desde: QPointF):
        """(24-dic-2026, como el instalador nuevo) «Empezar» se vuelve una mancha lima que se abre desde donde lo pulsaste y deja detrás la
        pantalla de proceso. (foto de lo que hay ahora en ese monitor, centro, radio hasta la esquina más lejana); None = entra con el
        fundido de siempre (con «Reducir movimiento», o si Windows no deja fotografiar la pantalla; y en el Mac, donde esta pantalla no se
        puede repintar a trozos, ver _frame, y entera a 5K no da para ir fluida)."""
        if not T.decorative() or sys.platform != "win32":
            return None
        try:
            foto = scr.grabWindow(0)
            g = scr.geometry()
            if foto.isNull() or not g.width():
                return None
            if abs(foto.width() - g.width() * scr.devicePixelRatio()) < 2:
                foto.setDevicePixelRatio(scr.devicePixelRatio())     # (justo la de la pantalla: se copia tal cual, sin escalar por medio píxel)
        except Exception:  # noqa: BLE001
            return None
        c = QPointF(desde) - QPointF(g.topLeft()) if g.contains(QPointF(desde).toPoint()) else QPointF(g.width() / 2, g.height() / 2)
        lejos = max(math.hypot(c.x() - x, c.y() - y) for x in (0, g.width()) for y in (0, g.height())) + 4
        return foto, c, lejos

    def ola_ms(self) -> int:
        """Lo que le queda a la mancha (0 = no hay): lo que flota encima espera a que pase."""
        if self._ola is None:
            return 0
        ya = time.monotonic() - self._ola_t if self._ola_t else 0.0
        return max(1, int((self.OLA_S - ya) * 1000))

    def _ola_ahora(self, now: float) -> tuple[float, float]:
        """Radios de la mancha y de lo que abre dentro, en este instante; (-1, -1) = terminó."""
        lejos = self._ola[2]
        s = (now - self._ola_t) / (self.OLA_S * (0.7 if T.motion_level() == "suaves" else 1.0)) if self._ola_t else 0.0
        if s >= 1:
            return -1.0, -1.0
        return lejos * _vaiven(s / (1 - self.OLA_TRAS)), lejos * _vaiven((s - self.OLA_TRAS) / (1 - self.OLA_TRAS))

    def _ola_region(self, now: float) -> QRegion:
        """Lo que cambia de un fotograma al siguiente: la corona entre lo que ya quedó abierto y el borde de fuera (a 4K, la mitad de trabajo)."""
        todo = QRegion(self.rect())
        fuera, _ = self._ola_ahora(now + 0.03)             # (un pelo por delante: entre pedir el pintado y pintar, avanza)
        if fuera < 0 or not self._ola_t:
            return todo
        c, dentro = self._ola[1], self._ola_visto * 0.70   # (el cuadrado que cabe dentro del círculo ya abierto)
        reg = QRegion(QRectF(c.x() - fuera, c.y() - fuera, 2 * fuera, 2 * fuera).toAlignedRect()) & todo
        if dentro > 8:
            reg -= QRegion(QRectF(c.x() - dentro + 2, c.y() - dentro + 2, 2 * dentro - 4, 2 * dentro - 4).toRect())
        return reg

    def _pinta_ola(self, now: float) -> bool:
        """Un fotograma de la mancha: fuera, lo que había; el aro lima; y dentro, la pantalla de proceso ya andando. False = terminó."""
        foto, c, _lejos = self._ola
        if not self._ola_t:
            # cuenta desde AHORA, con la capa ya montada, no desde que empezó este pintado: con el PC ocupado, el primero se la comía entera
            self._ola_t = now = time.monotonic()
        fuera, dentro = self._ola_ahora(now)
        if fuera < 0 or self._base is None:
            self._ola = self._ola_capa = None
            return False
        self._ola_visto = dentro
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if abs(foto.devicePixelRatio() - self.devicePixelRatioF()) < 1e-6:
            p.drawPixmap(0, 0, foto)
        else:
            p.drawPixmap(self.rect(), foto)
        aro = QPainterPath()
        aro.addEllipse(c, fuera, fuera)
        if dentro > 0.5:
            aro.addEllipse(c, dentro, dentro)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.ACCENT))
        p.drawPath(aro)
        if dentro > 0.5:
            # la pantalla, montada aparte (lo que se mueve pone sus propios recortes y se salía del círculo); en cada fotograma se rehace solo lo
            # que se mueve: copiarla entera eran 20 MB por fotograma a 3440×1440
            if self._ola_capa is None:
                self._ola_capa = QPixmap(self._base)
                q = QPainter(self._ola_capa)
            else:
                q = QPainter(self._ola_capa)
                q.setClipRegion(self._moving(now))
                q.drawPixmap(0, 0, self._base)
                q.setClipping(False)
            self._encima(q, now)
            q.end()
            clip = QPainterPath()
            clip.addEllipse(c, dentro, dentro)
            p.setClipPath(clip)
            p.drawPixmap(0, 0, self._ola_capa)
        p.end()
        return True

    def open(self, event: str, subtitle: str, start_at: int = 0, desde: QPointF | None = None):
        self.ev_name, self.subtitle = event, subtitle
        self._ola, self._ola_t, self._ola_visto, self._ola_capa = None, 0.0, 0.0, None
        self._prints, self._prints_t, self._prints_n = [], 0.0, getattr(self, "_prints_n", 0) + 1
        self.state = ["done" if i < start_at else "wait" for i in range(len(self.steps))]
        self.changed = [0.0] * len(self.steps)
        self._ran, self._left_at = [False] * len(self.steps), [0.0] * len(self.steps)
        self.times = [""] * len(self.steps)
        self.status = self.detail = self.old_detail = ""
        self._old_status, self._status_ct, self._name_anim = "", 0.0, ("", "", 0.0)
        self._speed_seen, self._speed_pulse_t, self._speed_slow, self._speed_slow_t = 0.0, -9.0, False, -9.0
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
        n = len(self.steps)                                # (8-dic-2026) lo nuevo, a cero en cada evento
        self._late, self._late_t, self._hdr_anim = [False] * n, [0.0] * n, {}
        self._banner_txt, self._banner_on, self._banner_t = "", False, 0.0
        self._speed, self._speed_key, self._speed_rate, self._speed_txt = [], None, 0.0, ""
        self._bg_old, self._last_big, self._fin_total, self._fin_from = None, ("", ""), 0, 0
        self._thumb = self._thumb_old = self._thumb_next = None
        self._thumb_poll, self._thumb_area, self._thumb_cache = 0.0, None, {}
        scr = getattr(self, "target", None) or QGuiApplication.primaryScreen()     # la pantalla de la ventana de RawFlow
        self.setGeometry(scr.geometry())
        if desde is not None:
            self._ola = self._prepara_ola(scr, desde)
        self._op = 0.0 if self._ola else -1.0
        self.setWindowOpacity(0.0)                       # (con la mancha, hasta que su primer fotograma esté pintado: ver _fade)
        # (8-dic-2026, mejora 63) entra con un fundido de 0,3 s (OutCubic, ver _fade). La primera capa (fondo, letras)
        # se prepara ANTES de enseñarla: así el fundido no empieza con un fotograma lento que se come medio fundido.
        # (Con la mancha, no: la monta su primer fotograma, ya con lo que diga el paso 1; aquí se hacía dos veces.)
        try:
            self._base = None if self._ola else self._render_base(self.width(), self.height(), 0.0, time.monotonic())
        except Exception:  # noqa: BLE001  (se hará en el primer pintado)
            self._base = None
        self._base_key = None
        self.t0 = time.monotonic()
        self.show()
        set_level(self, LEVEL_COVER)
        self.timer.start(FAST_MS if self._ola else self.timer.interval())

    def set_step(self, i: int, state: str):
        if 0 <= i < len(self.state) and self.state[i] != state:
            self._ran[i] = self.state[i] == "run"
            self._left_at[i] = self._frac if self._ran[i] and 0 < self._frac <= 1 else 0.0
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
                    from rawflow import live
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
            now = time.monotonic()
            if status != self.status:              # (nº 1) el anterior se funde mientras entra el nuevo
                self._old_status, self._status_ct = self.status, now
            self.status, self.status_t = status, now
        if detail is not None and detail != self.detail:
            self.old_detail, self.detail, self.detail_t = self.detail, detail, time.monotonic()

    def set_times(self, times: list[str], elapsed: str, left: str, end: str, overall: float):
        # (8-dic-2026, mejora 37) «faltan 18 min» y «termina a las 14:05», al cambiar: el anterior sube y se va mientras
        # el nuevo entra desde abajo (0,3 s). «llevas …» cambia cada segundo: ese no se anima.
        now = time.monotonic()
        for k, new in (("left", left), ("end", end)):
            old = getattr(self, k)
            # (20-dic-2026, nº 21) la cuenta atrás de los últimos 10 min cambia cada segundo («faltan 8 min 42 s»):
            # si solo cambian las cifras no se anima (subiría y bajaría cada segundo)
            if old and new and new != old and not self._rm and not (k == "left" and new.endswith(" s") and _shape(old) == _shape(new)):
                self._hdr_anim[k] = (old, now)
                if k == "end" and abs(_clock_min(new) - _clock_min(old)) >= 2:
                    self._end_hl = now          # (20-dic-2026, nº 20) la hora de fin cambió 2 min o más: resalta 1 s
        self.times, self.elapsed, self.left, self.end = times, elapsed, left, end
        self.overall = max(self.overall, min(1.0, overall)) if overall >= 0 else self.overall

    def set_late(self, i: int, late: bool):
        """(8-dic-2026, mejora 38) El paso i va tarde (bastante más de lo estimado): su barra (y el anillo grande) pasa
        de lima a ámbar (theme.WARN) en 0,6 s; con False vuelve a lima."""
        late = bool(late)
        if 0 <= i < len(self._late) and late != self._late[i]:
            self._late[i], self._late_t[i] = late, time.monotonic()
            self.update()

    def set_banner(self, text: str = "", tone: str = "warn"):
        """(8-dic-2026, mejora 56) Franja fina bajo la cabecera («Sin internet · Imagen AI lo reintenta en 0:25»): ámbar
        con «warn», roja con «error», lima con «info». Entra deslizándose y fundida al llegar un texto y se va igual con
        uno vacío; si solo cambia el texto (una cuenta atrás, cada segundo) se cambia sin animar."""
        text = (text or "").strip()
        now = time.monotonic()
        if text:
            if not self._banner_on:
                self._banner_on, self._banner_t = True, now
            self._banner_txt, self._banner_tone = text, tone if tone in BANNER_TONES else "warn"
        elif self._banner_on:
            self._banner_on, self._banner_t = False, now        # (el texto se queda mientras se va)
        self.update()

    def set_event_dir(self, path: Path | None):
        """(8-dic-2026, mejora 33) La carpeta del evento: mientras la pantalla está abierta, cada ~4 s se busca EN OTRO
        HILO la última foto terminada («2 Fotos finales», luego «1 Original/Retouch4me», «…/Imagen AI», «…/JPEG sin
        Imagen») y se enseña en pequeño a la derecha, entrando fundida. None (o ninguna foto aún): nada."""
        self._ev_dir = Path(path) if path else None
        self._thumb = self._thumb_old = self._thumb_next = None
        self._thumb_poll, self._thumb_area, self._thumb_cache = 0.0, None, {}
        self.update()

    PRINTS = ((-0.21, 0.015, -9.0), (0.19, -0.02, 7.5), (0.0, 0.05, -1.5))       # dónde queda cada una: x (del ancho de la columna), y (del alto) y giro
    PRINT_S = 0.13                        # s entre una y la siguiente

    def _lee_prints(self, rutas, n: int, W: int, H: int, dpr: float) -> None:
        """(en otro hilo) Hasta tres fotos finales, como copias en papel: borde blanco y su sombra. Se guardan todas de una vez."""
        from rawflow.ux_dialogos import load_scaled
        L = self._lay(self._content(W, H)[1], H)
        if not L["pw"]:
            return                                         # (pantalla estrecha: no hay columna donde ponerlas)
        out = []
        for r in rutas:
            im = load_scaled(Path(r), int(min(L["pw"] * 0.68, H * 0.44) * dpr))
            if im is None:
                continue
            if im.height() > im.width():                   # (las verticales, algo más pequeñas: que el abanico quede parejo)
                im = im.scaledToHeight(int(im.height() * 0.92), Qt.TransformationMode.SmoothTransformation)
            b, s = max(6, int(0.026 * max(im.width(), im.height()))), int(18 * dpr)
            hoja = QImage(im.width() + 2 * (b + s), im.height() + 2 * (b + s), QImage.Format.Format_ARGB32_Premultiplied)
            hoja.fill(0)
            q = QPainter(hoja)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            q.setPen(Qt.PenStyle.NoPen)
            for k in range(s, 0, -2):
                q.setBrush(QColor(0, 0, 0, 9))
                q.drawRoundedRect(QRectF(s - k, s - k + s * 0.35, im.width() + 2 * b + 2 * k, im.height() + 2 * b + 2 * k - s * 0.35), k + 4, k + 4)
            q.setBrush(QColor("#FBFBF8"))
            q.drawRoundedRect(QRectF(s, s, im.width() + 2 * b, im.height() + 2 * b), 4 * dpr, 4 * dpr)
            q.drawImage(s + b, s + b, im)
            q.end()
            hoja.setDevicePixelRatio(dpr)
            out.append(hoja)
        if out and n == self._prints_n:                    # (si entre medias empezó otro evento, no son las suyas)
            self._prints_t, self._prints = time.monotonic(), out

    def _fin_prints(self, p: QPainter, W, H, now: float) -> None:
        """(24-dic-2026) Al acabar, las fotos salen de abajo una tras otra, como copias recién impresas, y quedan en abanico a la derecha."""
        L = self._lay(W, H)
        t0 = max(self.fin[3] + 0.25, self._prints_t)
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for i, (im, (dx, dy, giro)) in enumerate(zip(self._prints, self.PRINTS[-len(self._prints):])):
            s = 9.0 if self._rm else now - t0 - i * self.PRINT_S
            if s <= 0:
                continue
            g = 1.0 if s > 1.6 else 1.0 - math.exp(-6.2 * s) * math.cos(7.0 * s)                    # un muelle: llega, se pasa un pelo y vuelve
            w, h = im.width() / im.devicePixelRatio(), im.height() / im.devicePixelRatio()
            p.save()
            p.translate(L["px"] + L["pw"] * (0.5 + dx), H * (0.42 + dy) + H * 0.75 * (1.0 - g))
            p.rotate(giro * (3.2 - 2.2 * g))
            p.drawImage(QPointF(-w / 2, -h / 2), im)
            p.restore()
        p.restore()

    def finish(self, ok: bool, title: str, text: str, done: Callable, hold: float = 2.6, total: int = 0, fotos=()):
        """`total` (8-dic-2026, mejora 64): las fotos finales; si es > 0 y terminó bien, el número gigante cuenta hasta
        él (desde la cuenta que enseñaba, si era de fotos) con «fotos» al lado, y luego sale el mensaje final."""
        self.set_eco(False)
        self.tapa()                                        # (si acabó antes de pintar nada, la ventana aún no se había escondido)
        self.fin = (ok, title, text, time.monotonic())
        self.on_done = done
        self._fin_total = int(total) if ok and total and total > 0 else 0
        n, of = self._last_big
        v = self._int(n) if of.startswith("/ ") and re.fullmatch(r"\d[\d.,]*", n or "") else 0
        self._fin_from = int(v) if 0 < v <= self._fin_total else 0
        self.times = list(self.times or [])
        for i, s in enumerate(self.state):                 # (8-dic-2026) al terminar o parar, el paso que iba ya no
            if s == "run" and i < len(self.times) and self.times[i]:        # «faltan 6 min»: queda solo su reloj
                self.times[i] = re.sub(r"\s*·?\s*faltan?\b[^·]*", "", self.times[i]).strip(" ·")
        if ok:
            self.overall = 1.0
        self._ola = self._ola_capa = None                  # (acabó nada más empezar: sin mancha a medias)
        if ok and fotos and self.isVisible():
            threading.Thread(target=self._lee_prints, args=(list(fotos)[:len(self.PRINTS)], self._prints_n, self.width(), self.height(),
                                                            self.devicePixelRatioF()), daemon=True, name="fotos-del-final").start()
        QTimer.singleShot(int(hold * 1000), self._fade_out)

    def _fade_out(self):
        self.fin = (*self.fin[:3], self.fin[3], time.monotonic()) if self.fin else None

    def _close_now(self):
        self.tapa()
        self.timer.stop()
        self.hide()
        cb, self.on_done = self.on_done, None
        if cb:
            cb()

    # ---- (8-dic-2026, mejora 34) ritmo en vivo
    def _speed_tick(self, now: float):
        """Cada 0,5 s: de las cuentas de fotos «N / M» que va enseñando el paso, cuántas por segundo (o por minuto si va
        a menos de 1/s) en los últimos ~60 s, suavizado. Sin cuenta de fotos, o parado un buen rato: no se enseña."""
        if now - self._speed_t < 0.5:
            return
        self._speed_t = now
        cur = self._cur()
        txt = ""
        if cur >= 0 and self.fin is None:
            key = (cur, self.changed[cur])
            if key != self._speed_key:
                self._speed_key, self._speed, self._speed_rate = key, [], 0.0
                self._speed_first = None           # (nº 126) la primera cuenta del paso: para la media
            c = self._count(cur)
            n = self._int(c[0]) if c and c[1].startswith("/ ") else -1.0
            s = self._speed
            if n >= 0:
                if s and n < s[-1][1]:                     # (volvió a empezar: otra tanda, un reintento)
                    s.clear()
                    self._speed_rate = 0.0
                if not s or n != s[-1][1]:
                    s.append((now, n))
                    if self._speed_first is None or n < self._speed_first[1]:
                        self._speed_first = (now, n)
                # (20-dic-2026, MEJORAS-400 nº 126) el ritmo de los ÚLTIMOS 30 s (antes 60): se nota antes si se frena
                while len(s) > 2 and now - s[1][0] > 30:
                    s.pop(0)
            if len(s) >= 2:
                span, dn = s[-1][0] - s[0][0], s[-1][1] - s[0][1]
                if span >= 3.0 and dn >= 2:
                    each = span / dn                       # s por foto; si lleva más que eso sin contar, el ritmo baja
                    idle = now - s[-1][0]
                    raw = dn / (span + max(0.0, idle - each))
                    self._speed_rate = raw if self._speed_rate <= 0 else self._speed_rate + (raw - self._speed_rate) * 0.35
                    if idle > max(30.0, 3 * each):
                        self._speed_rate = 0.0
            r = self._speed_rate
            avg = self._speed_avg(s)
            txt = self.speed_text(r, avg)
            # (20-dic-2026, MEJORAS-400 nº 9 y 10) late una vez si el ritmo cambia más de un 10 % y pasa a ámbar (con
            # transición) si cae por debajo de la mitad de lo normal del paso
            seen = getattr(self, "_speed_seen", 0.0)
            if r > 0 and seen > 0 and abs(r - seen) / seen > 0.10:
                self._speed_pulse_t, self._speed_seen = now, r
            elif r > 0 and seen <= 0:
                self._speed_seen = r
            slow = bool(r > 0 and avg > 0 and r < 0.5 * avg)
            if slow != getattr(self, "_speed_slow", False):
                self._speed_slow, self._speed_slow_t = slow, now
        else:
            self._speed_seen = 0.0
        self._speed_txt = txt

    def _speed_look(self, now: float):
        """(nº 9 y 10) (color de la pastilla, escala del latido)."""
        k = 1.0 if self._rm else _ease((now - getattr(self, "_speed_slow_t", 0.0)) / 0.6)
        slow = getattr(self, "_speed_slow", False)
        col = _mix(T.ACCENT, T.WARN, k if slow else 1 - k)
        dt = now - getattr(self, "_speed_pulse_t", -9.0)
        pulse = 0.0 if self._rm or dt >= 0.6 else math.sin(dt / 0.6 * math.pi) * 0.06
        return col, 1.0 + pulse

    def _speed_avg(self, s) -> float:
        """(nº 126) Fotos por segundo de media en TODO el paso (desde su primera cuenta), 0 si aún no hay 30 s."""
        f = getattr(self, "_speed_first", None)
        if not f or not s:
            return 0.0
        span, dn = s[-1][0] - f[0], s[-1][1] - f[1]
        return dn / span if span >= 30.0 and dn >= 2 else 0.0

    @staticmethod
    def speed_text(r: float, avg: float = 0.0) -> str:
        """(20-dic-2026, MEJORAS-400 nº 126) El ritmo de los últimos 30 s y, a su lado, la media del paso: «14 s/foto ·
        media 15 s» (lento: segundos por foto, como lo dice el registro) o «2.3 fotos/s · media 2.1» (rápido)."""
        if r <= 0:
            return ""
        if r >= 1:
            txt = f"{r:.0f} fotos/s" if r >= 10 else f"{_dec(r)} fotos/s"
            if avg > 0 and abs(avg - r) / r >= 0.05:
                txt += f"  ·  media {avg:.0f}" if avg >= 10 else f"  ·  media {_dec(avg)}"
            return txt
        per = 1.0 / r
        if per > 600:
            return ""
        txt = f"{_dec(per)} s/foto" if per < 10 else f"{per:.0f} s/foto"
        if avg > 0 and abs(1.0 / avg - per) / per >= 0.05:
            pa = 1.0 / avg
            txt += f"  ·  media {_dec(pa)} s" if pa < 10 else f"  ·  media {pa:.0f} s"
        return txt

    # ---- (8-dic-2026, mejora 33) la última foto terminada, en pequeño
    def _thumb_fading(self, now: float) -> bool:
        return self._thumb is not None and self._thumb_t0 > 0 and now - self._thumb_t0 < THUMB_FADE

    def _thumb_tick(self, now: float):
        """Recoge la miniatura que dejó el hilo y, cada THUMB_EVERY s, lanza otro que busca la foto más nueva (solo se
        decodifica si cambió). Nada de esto toca el disco en el hilo de la pantalla."""
        nxt = self._thumb_next
        if nxt is not None:
            self._thumb_next = None
            if nxt[0] == self._ev_dir:                      # (de esta carpeta, no de la de antes)
                self._thumb_old = self._thumb if not self._thumb_fading(now) else self._thumb_old
                self._thumb = nxt[1:]
                self._thumb_t0 = 0.0 if self._rm else now
                if self._thumb_old is self._thumb:
                    self._thumb_old = None
        if not self._thumb_fading(now):
            self._thumb_old = None
        if (self._ev_dir is None or self.fin is not None or self._thumb_busy or not self.isVisible()
                or now - self._thumb_poll < THUMB_EVERY):
            return
        self._thumb_poll, self._thumb_busy = now, True
        ev, last = self._ev_dir, (self._thumb[0] if self._thumb else None)
        side = int(THUMB_SIDE * max(1.0, min(2.0, self._u(self.height()) * self.devicePixelRatioF())))

        def job():
            try:
                lv = _live_frame()                          # (16-dic-2026) una app del evento trabajando: EN VIVO
                if lv is not None:
                    t, jpg, app = lv
                    img = QImage.fromData(jpg)
                    if not img.isNull():
                        if img.width() > side:
                            img = img.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation)
                        self._thumb_next = (ev, ("live", t), app, img)
                        return
                f = _newest_jpeg(str(ev))
                if f is not None and f != last:
                    img = _decode_thumb(f[0], side)
                    if img is not None and not img.isNull():
                        self._thumb_next = (ev, f, os.path.basename(f[0]), img)
            except Exception:  # noqa: BLE001  (sin miniatura nueva: se queda la de antes)
                pass
            finally:
                self._thumb_busy = False
        threading.Thread(target=job, daemon=True, name="rawflow-miniatura").start()

    def _thumb_layout(self, y: float, pw: float, bmax: float):
        """Dónde va la miniatura en la columna de la derecha (en unidades de los paneles): abajo del todo, sobre las
        barras, sin tapar «EN MARCHA» y dejando sitio a 2 filas de PROBLEMAS. (x, abajo de la foto, ancho y alto
        máximos, alto del pie) o None si no cabe."""
        cap = 26.0
        wmax = min(300.0, pw)
        img = self._thumb[2]
        ar = img.width() / max(1, img.height())
        # (los dos últimos, enteros: un tercero no cabe ahí; con dos programas EN MARCHA ni así: 23-dic-2026, revisión)
        for extra in (2 * self.PROB_LINE, 0.0):
            room = self._problems_h(2) + extra
            reserve = (self._prob_h(self._prob_fit(pw, room)) + 16) if self.problems_path else 0.0
            hmax = min(210.0, bmax - cap - reserve - y)
            h = min(hmax, wmax / ar)
            if h >= 90:
                return 0.0, bmax - cap, wmax, hmax, cap, h
        return None

    def _thumb_rect(self, img: QImage) -> QRectF:
        x, ybot, wmax, hmax, cap, sc, colw = self._thumb_area
        ar = img.width() / max(1, img.height())
        h = min(hmax, wmax / ar)
        return QRectF(x, ybot - h, h * ar, h)

    def _thumb_region(self) -> QRect:
        x, ybot, wmax, hmax, cap, sc, colw = self._thumb_area
        return QRectF(x - 4, ybot - hmax - 4, colw + 8, hmax + cap + 8).toAlignedRect()

    def _thumb_paint(self, p: QPainter, now: float):
        """La miniatura (esquinas redondeadas de 14 px, borde fino) y su pie «ÚLTIMA FOTO · nombre»; mientras entra
        una nueva, la anterior se funde con ella (0,4 s)."""
        x, ybot, wmax, hmax, cap, sc, colw = self._thumb_area
        k = _ease((now - self._thumb_t0) / THUMB_FADE) if self._thumb_fading(now) else 1.0
        dpr = self.devicePixelRatioF()
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        fl, fn = self._f(10.5 * sc, QFont.Weight.Bold, spacing=1.6), self._f(12 * sc)
        for th, a in ((self._thumb_old, 1 - k), (self._thumb, k)):
            if th is None or a <= 0.01:
                continue
            sig, name, img = th
            r = self._thumb_rect(img)
            w, h = max(1, round(r.width() * dpr)), max(1, round(r.height() * dpr))
            ck = (sig, w, h)
            im = self._thumb_cache.get(ck)
            if im is None:                                  # (escalada una vez a su tamaño: luego se copia tal cual)
                if len(self._thumb_cache) > 4:
                    self._thumb_cache.clear()
                im = img.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                                Qt.TransformationMode.SmoothTransformation).convertToFormat(
                    QImage.Format.Format_ARGB32_Premultiplied)
                self._thumb_cache[ck] = im
            br = QBrush(im)
            tr = QTransform()
            tr.translate(r.x(), r.y())
            tr.scale(1 / dpr, 1 / dpr)
            br.setTransform(tr)
            p.setOpacity(a)
            p.setPen(QPen(_col(T.BORDER_HI, 0.9), 1))
            p.setBrush(br)
            rad = 14 * self._u(self.height())
            p.drawRoundedRect(r, rad, rad)
            live = isinstance(sig, tuple) and sig[:1] == ("live",)
            lab = "EN VIVO" if live else "ÚLTIMA FOTO"
            lw = QFontMetrics(fl).horizontalAdvance(lab)
            cy = ybot + 6 * sc
            # (20-dic-2026, MEJORAS-400 nº 14) «EN VIVO» lleva un punto rojo que parpadea suave a 1 Hz (se pinta en
            # cada fotograma, fuera de la capa: ver paintEvent); el texto se corre para dejarle sitio
            dx = 12 * sc if live else 0.0
            self._live_dot = (x + 4 * sc, cy + 9 * sc, 3.5 * sc) if live else None
            p.setFont(fl)
            p.setPen(QColor(T.FAINT))
            p.drawText(QRectF(x + dx, cy, lw + 4, 18 * sc), Qt.AlignmentFlag.AlignVCenter, lab)
            p.setFont(fn)
            p.setPen(QColor(T.MUTED))
            nw = int(colw - lw - 12 * sc - dx)
            p.drawText(QRectF(x + dx + lw + 10 * sc, cy, nw, 18 * sc), Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(fn).elidedText(name, Qt.TextElideMode.ElideMiddle, nw))
        p.restore()

    # ---- (8-dic-2026, mejora 77) bloque centrado en pantallas muy anchas
    @staticmethod
    def _content(W, H):
        """(x0, ancho) del bloque de contenido: la pantalla entera, salvo en las muy anchas (3440×1440), donde va
        centrado y como mucho tan ancho como una 16:9 de su alto (nunca menos de MIN_MAXW)."""
        cw = min(float(W), max(MIN_MAXW, H * MAX_ASPECT))
        x0 = int((W - cw) / 2)
        return x0, W - 2 * x0

    def _tint_for(self) -> str | None:
        """(mejora 35) El color del paso en marcha para el fondo (al terminar bien, verde); sin paso, el de siempre."""
        if self.fin:
            return T.OK if self.fin[0] else None
        cur = self._cur()
        return TINT.get(self.steps[cur][0]) if cur >= 0 else None

    def _bar_col(self, i: int, now: float, alpha: float = 1.0) -> QColor:
        """(mejora 38) El color de la barra del paso i: lima, o ámbar si va tarde (cambia suave, 0,6 s)."""
        t = self._late_t[i] if i < len(self._late_t) else 0.0
        k = 1.0 if not t or self._rm else _ease((now - t) / 0.6)
        late = i < len(self._late) and self._late[i]
        return _mix(T.ACCENT, T.WARN, k if late else 1 - k, alpha)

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

        W0, H = self.width(), self.height()
        x0, W = self._content(W0, H)                       # (mejora 77) lo de encima va en el bloque centrado
        # capa base (todo lo que no se mueve a cada fotograma): se rehace solo si algo cambió. El renglón de detalle,
        # mientras cambia (0,45 s), se pinta aparte (abajo): antes cada cambio de texto rehacía la capa entera en cada
        # fotograma durante ese rato, y con un paso que cuenta fotos («266 de 838…») era casi todo el tiempo.
        animating, key = self._snapshot(now)
        if self._ola is not None:                          # (mientras se abre, la capa se rehace solo si cambia lo que dice, y ya con todo en
            if self._base is None or key != self._base_key:                 # su sitio: el título entraba de golpe al acabar la mancha)
                self._base, self._base_key = self._render_base(W0, H, 2.0, max(now, self.t0 + 0.95)), key
                self._ola_capa = None
            if self._pinta_ola(now):
                return
            self.update()                                  # (terminó: el siguiente, la pantalla entera)
        # (24-dic-2026) al acabar, la capa (el número que cuenta, el título) se rehace 30 veces por segundo, y lo de encima (confeti, fotos) va a 60
        if (animating and not (self.fin and now - self._base_t < 0.03)) or self._base is None or key != self._base_key:
            self._base, self._base_key, self._base_t = self._render_base(W0, H, t, now), key, now
            if PARTIAL and not (e.region().rectCount() == 1 and e.rect().contains(self.rect())):
                self.update()             # la capa cambió justo en un pintado parcial: el siguiente, la pantalla entera
        p = QPainter(self)
        p.drawPixmap(0, 0, self._base)
        self._encima(p, now)
        p.end()
        c = time.perf_counter() - t_paint                  # lo que costó pintar (media móvil): decide 60 o 30 fps
        self._cost = c if self._cost <= 0.0 else self._cost + (c - self._cost) * 0.08
        if not PARTIAL and not self.fin:
            self._budget.add(c * 1000)

    def _encima(self, p: QPainter, now: float) -> None:
        """Lo que va encima de la capa guardada: lo que se mueve en cada fotograma."""
        t, W0, H = now - self.t0, self.width(), self.height()
        x0, W = self._content(W0, H)
        if x0:
            p.translate(x0, 0)
        if self._num_job is not None and self._rolling(now):
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            self._big_number(p, *self._num_job[:-1])
        if not self.fin and now - self.detail_t < 0.45:
            self._detail_lines(p, W, H, now)
        if self._thumb_area is not None and self._thumb_fading(now) and not self.fin:
            self._thumb_paint(p, now)                      # (33) la foto nueva entra fundida (fuera de la capa)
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
        if self.power and not self.fin:                    # (55) la pila del aviso de batería, latiendo
            self._power_icon(p, W, H, t, still)
        if not self.fin:                                   # el icono del paso en marcha, grande y pequeño (7-dic-2026)
            self._emblem(p, W, H, now, still)
        dot = getattr(self, "_live_dot", None)
        if dot and not self.fin and self._thumb_area is not None:   # (nº 14) el punto rojo de «EN VIVO», a 1 Hz
            a = 1.0 if (still or self._rm) else 0.35 + 0.65 * (0.5 + 0.5 * math.cos(2 * math.pi * t))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_col(T.DANGER, a))
            p.drawEllipse(QPointF(dot[0], dot[1]), dot[2], dot[2])
        if not self.fin:
            # (22-dic-2026) el icono pequeño del paso en marcha se había quedado DENTRO del «if» del punto de «EN VIVO»:
            # sin foto en vivo no se dibujaba y el nombre del paso salía con un hueco delante
            from rawflow import stepicons
            for i, s in enumerate(self.state):
                if s == "run":
                    ir = self._seg_icon_rect(W, H, i)
                    stepicons.paint(p, i, ir.center().x(), ir.center().y(), ir.width() * 0.86, self._bar_col(i, now), t,
                                    anim=not still)
            self._run_fill(p, W, H, now)
        if not self.fin and not still:
            self._glint(p, W, H, t, now)                   # el brillo que recorre la barra del paso en marcha
        if self.fin:
            self._fin_emblem(p, W, H, now)
        if self.fin and self.fin[0]:
            L = self._lay(W, H)
            self._confetti(p, W, H, L["gx"] + L["avail"] * 0.3, H * 0.47, now - self.fin[3])
        if self.fin and self._prints:
            self._fin_prints(p, W, H, now)
        if FPS_HUD:                                        # (93) fps de verdad y lo que cuesta pintar (media)
            self._fps_hud(p, H, now)

    def _fps_hud(self, p: QPainter, H, now: float):
        """(8-dic-2026, mejora 93) Con RAWFLOW_FPS=1: «58 fps · 0,92 ms» abajo a la izquierda (debajo de «Parar»)."""
        last, dt = self._hud
        if last and now > last:
            d = now - last
            self._hud[1] = d if dt <= 0 else dt + (d - dt) * 0.1
        self._hud[0] = now
        p.resetTransform()
        f = self._f(11.5, QFont.Weight.DemiBold, tnum=True)
        txt = (f"{1 / self._hud[1]:.0f} fps  ·  {_dec(self._cost * 1000, 2)} ms" if self._hud[1] > 0 else "… fps") \
            + ("  ·  ahorro" if self.eco else "")
        w = QFontMetrics(f).horizontalAdvance(txt) + 14
        r = QRectF(6, H - 26, min(288.0, w), 20)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_col("#000000", 0.6))
        p.drawRoundedRect(r, 6, 6)
        p.setFont(f)
        p.setPen(QColor(T.ACCENT))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, txt)

    def _render_base(self, W, H, t, now) -> QPixmap:
        dpr = self.devicePixelRatioF()
        pm = self._base                   # se reutiliza: a pantalla completa (3440×1440 al 150 %) son ~45 MB, y crearla
        Wd, Hd = _px(W, dpr), _px(H, dpr)
        if pm is None or pm.width() != Wd or pm.height() != Hd or pm.devicePixelRatio() != dpr:
            pm = QPixmap(Wd, Hd)                          # de nuevo en cada fotograma gastaba memoria y CPU
            pm.setDevicePixelRatio(dpr)
        # (7-dic-2026) el fondo (brillos que se mueven despacio) se rehacía cada segundo DENTRO de un fotograma: 5 ms a
        # 1080 p y 12,5 a 3440×1440 → un salto cada segundo a 60 fps. Ahora se prepara en otro hilo y aquí solo se cambia
        # por el nuevo cuando ya está hecho (en Windows lo escala OpenCV, que suelta el intérprete mientras trabaja; el
        # escalado de Qt no lo suelta y frenaba igual al hilo de la pantalla). Sin OpenCV (Mac), como antes: aquí mismo.
        # La primera vez (o al cambiar de tamaño), aquí mismo.
        # (8-dic-2026, mejora 35) el fondo lleva el color del paso en marcha (`tint`, en la imagen pequeña: gratis). Al
        # cambiar de paso, el fondo con el color nuevo se prepara igual que el de cada segundo (en otro hilo con OpenCV;
        # sin él, aquí mismo) y, al llegar, se funde sobre el de antes en TINT_S s.
        tint = self._tint_for()
        size = (Wd, Hd, dpr)
        bkey = (*size, tint)
        if self._bg is None or self._bg_key is None or self._bg_key[:3] != size:
            self._bg, self._bg_t, self._bg_next, self._bg_key, self._bg_old =                 self._render_bg(W, H, t, dpr, tint), t, None, bkey, None
        elif self._bg_key != bkey or self._bg_due(t):
            nxt = self._bg_next
            if nxt is not None and nxt[0] == bkey:   # (entra en SU momento: dos pintados del mismo instante, iguales)
                if nxt[2] <= t:
                    self._new_bg(nxt[1], nxt[2], bkey, now)
            elif _cv_resize() is None:
                self._new_bg(self._render_bg(W, H, t, dpr, tint), t, bkey, now)
            elif not self._bg_busy:
                self._bg_busy = True
                t_next = t + 0.25                        # (lo que tarda en llegar: así el brillo no va con retraso)

                def job(W=W, H=H, t=t_next, dpr=dpr, bkey=bkey, tint=tint):
                    try:
                        self._bg_next = (bkey, self._render_bg(W, H, t, dpr, tint), t)
                    except Exception:  # noqa: BLE001  (sin fondo nuevo: se queda el de antes)
                        pass
                    finally:
                        self._bg_busy = False
                threading.Thread(target=job, daemon=True, name="rawflow-fondo").start()
        p = QPainter(pm)
        self._in_base, self._num_job = True, None
        p.drawImage(0, 0, self._bg_shown(now))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        x0, W = self._content(W, H)                        # (mejora 77) desde aquí, el bloque centrado
        if x0:
            p.translate(x0, 0)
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
        self._header(p, W / u, H / u, now)
        if not self.fin:
            self._banner(p, W / u, now)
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
            # (las ventanitas de abajo van en px de pantalla: «Parar» + «Ver carpeta» a la izquierda, ≈380 px; «Apagar
            # monitores» y «Apagar la PC» a la derecha, ROW_W)
            lo = (28 + StopButton.WIDTH + 12 + 150 + 16) / u      # (8-dic-2026: los botones van dentro del bloque)
            hi = (W - 28 - MonitorsButton.ROW_W - 16) / u
            self._esc_hint(p, W / u, H / u, lo, hi)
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
            bmax = (bottom - top) / sc
            self._thumb_area = None
            if self._thumb is not None and not self.fin:  # (33) la última foto, abajo de la columna; PROBLEMAS encima
                g = self._thumb_layout(y, pw, bmax)
                if g is not None:
                    gx_, gb, gw, gh, gc, h_img = g
                    self._thumb_area = (px + gx_ * sc, top + gb * sc, gw * sc, gh * sc, gc * sc, sc, pw * sc)
                    bmax = gb - h_img - 16
            self._right_problems(p, 0.0, pw, y, bmax)
            p.restore()
            if self._thumb_area is not None and not self._thumb_fading(now):
                self._thumb_paint(p, now)                  # (quieta: en la capa; entrando, encima en cada fotograma)
        else:
            self._thumb_area = None
        p.end()
        self._in_base = False
        return pm

    def _new_bg(self, img: QImage, t: float, bkey: tuple, now: float):
        """Pone el fondo nuevo; si trae otro color (otro paso), el de antes se funde con él (mejora 35)."""
        if bkey != self._bg_key and self._bg is not None and not self._rm:
            self._bg_old, self._bg_xt, self._bg_mix = self._bg, now, None
        self._bg, self._bg_t, self._bg_next, self._bg_key = img, t, None, bkey

    def _bg_shown(self, now: float) -> QImage:
        """El fondo que se ve: el de ahora o, durante el cambio de color, la mezcla con el de antes. La mezcla va a
        8 escalones (el color es tan tenue que no se notan) y cada uno se hace UNA vez: no dos fondos enteros en cada
        fotograma (a 3440×1440 eran +3 ms por fotograma durante el cambio)."""
        old = self._bg_old
        if old is None:
            return self._bg
        k = _ease((now - self._bg_xt) / TINT_S)
        q = round(k * 8) / 8
        if q >= 1.0 or old.size() != self._bg.size() or old.format() != self._bg.format():
            self._bg_old = self._bg_mix = None
            return self._bg
        mix = getattr(self, "_bg_mix", None)
        if mix is None or mix[0] != q:
            img = mix[1] if mix is not None and mix[1].size() == old.size() else QImage(old.size(), old.format())
            img.setDevicePixelRatio(old.devicePixelRatio())
            m = QPainter(img)
            m.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            m.drawImage(0, 0, old)
            m.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            m.setOpacity(q)
            m.drawImage(0, 0, self._bg)
            m.end()
            self._bg_mix = mix = (q, img)
        return mix[1]

    def _f(self, size, weight=QFont.Weight.Normal, mono=False, spacing=0.0, tnum=False) -> QFont:
        k = (round(size), weight, mono, spacing, tnum)
        f = self._fonts.get(k)
        if f is None:
            f = font(size, weight, mono, tnum=tnum)
            if spacing:
                f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
            self._fonts[k] = f
        return f

    ECO_BG_S = 4.0                        # (nº 24) en ahorro, el fondo se mueve cada 4 s (antes, congelado)

    def _bg_due(self, t: float) -> bool:
        """¿Toca rehacer el fondo (sus brillos se mueven despacio)? Cada segundo; (20-dic-2026, MEJORAS-400 nº 24) en
        modo ahorro, cada ECO_BG_S s en vez de nunca. Con «Reducir movimiento», nunca."""
        if self._rm:
            return False
        return t - self._bg_t > (self.ECO_BG_S if self.eco else 1.0)

    def _render_bg(self, W, H, t, dpr: float = 1.0, tint: str | None = None) -> QImage:
        """Fondo con brillos que se mueven despacio: se pinta pequeño (1/8) y se escala suavizado. QImage (no QPixmap):
        se puede hacer en otro hilo. `tint`: el color del paso en marcha (mejora 35), muy tenue."""
        w, h = max(8, W // 8), max(8, H // 8)
        img = QImage(w, h, QImage.Format.Format_RGB32)
        img.fill(QColor(T.BG))
        q = QPainter(img)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._glow(q, w, h, t, tint)
        q.end()
        Wd, Hd = _px(W, dpr), _px(H, dpr)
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

    def _glow(self, p: QPainter, W, H, t, tint: str | None = None):
        if tint:                                           # (35) un velo amplio del color del paso, oscuro y tenue
            g = QRadialGradient(QPointF(W * 0.30, H * 0.34), max(W, H) * 0.9)
            g.setColorAt(0, _col(tint, 0.085))
            g.setColorAt(0.5, _col(tint, 0.035))
            g.setColorAt(1, _col(tint, 0.0))
            p.fillRect(QRectF(0, 0, W, H), g)
        for k, (ax, ay, sp, a) in enumerate(((0.28, 0.32, 0.21, 0.16), (0.74, 0.62, 0.17, 0.11),
                                                (0.52, 0.95, 0.13, 0.08))):
            x = W * (ax + 0.06 * math.sin(t * sp + k * 2.1))
            y = H * (ay + 0.05 * math.cos(t * sp * 1.3 + k))
            r = max(W, H) * 0.42
            g = QRadialGradient(QPointF(x, y), r)
            g.setColorAt(0, _col((tint or T.ACCENT) if k != 1 else T.OK, a * 0.32))
            g.setColorAt(1, _col(T.BG, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(QPointF(x, y), r, r)

    def _esc_hint(self, p: QPainter, W, H, lo: float = 0.0, hi: float = 0.0):
        """«Para cancelar, pulsa [esc] [esc] [esc]» con teclas dibujadas: se entiende de un vistazo. (8-dic-2026) Entre
        `lo` y `hi` (sin pisar «Parar» y «Ver carpeta» a la izquierda ni «Apagar monitores» a la derecha): centrado si
        cabe; si no, se corre y, en pantallas estrechas, el final se acorta."""
        f, fk = self._f(14, QFont.Weight.DemiBold), self._f(12, QFont.Weight.Bold)
        pre = "Para cancelar, pulsa"
        fm, fmk = QFontMetrics(f), QFontMetrics(fk)
        kw, gap = fmk.horizontalAdvance("esc") + 18, 6
        hi = hi if hi > lo else W
        for post in ("o el botón «Parar» (abajo a la izquierda)", "o mantén «Parar»", ""):
            total = fm.horizontalAdvance(pre) + 14 + 3 * kw + 2 * gap + (14 + fm.horizontalAdvance(post) if post else 0)
            if total <= hi - lo:
                break
        x, y = min(max((W - total) / 2, lo), max(lo, hi - total)), H - 50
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

    def _power_rect(self, W) -> QRectF:
        """El aviso de batería (en unidades de la cabecera: px a 1080 p)."""
        f = self._f(14, QFont.Weight.Bold)
        w = min(W - 80, QFontMetrics(f).horizontalAdvance(self.power) + 72)
        return QRectF((W - w) / 2, 30, w, 40)

    def _power_banner(self, p: QPainter, W):
        """Sin cargador: aviso rojo arriba, en el centro (macOS dormirá el Mac al quedarse sin batería). La pila que va
        delante late (mejora 55): se pinta encima en cada fotograma (_power_icon)."""
        f = self._f(14, QFont.Weight.Bold)
        r = self._power_rect(W)
        p.setPen(QPen(_col(T.DANGER, 0.9), 1.5))
        p.setBrush(_col(T.DANGER, 0.16))
        p.drawRoundedRect(r, 20, 20)
        p.setPen(QColor(T.TEXT))
        p.setFont(f)
        p.drawText(QRectF(r.left() + 50, r.top(), r.width() - 62, r.height()), Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(f).elidedText(self.power, Qt.TextElideMode.ElideRight, int(r.width() - 62)))

    def _power_icon_rect(self, W, H) -> QRectF:
        """Dónde va la pila (en px de pantalla, dentro del bloque de contenido)."""
        u = self._u(H)
        r = self._power_rect(W / u)
        return QRectF((r.left() + 14) * u, (r.center().y() - 11) * u, 30 * u, 22 * u)

    def _power_icon(self, p: QPainter, W, H, t: float, still: bool):
        """(8-dic-2026, mejora 55) Pila casi vacía delante del aviso de batería: late suave (opacidad y tamaño, ciclo de
        1,2 s); quieta con «Reducir movimiento» o en ahorro en el Mac."""
        u = self._u(H)
        box = self._power_icon_rect(W, H)
        k = 1.0 if still else 0.5 + 0.5 * math.cos(t * 2 * math.pi / 1.2)
        sc = 0.92 + 0.08 * k
        p.save()
        p.translate(box.center())
        p.scale(u * sc, u * sc)
        p.setOpacity(0.55 + 0.45 * k)
        body = QRectF(-11, -6.5, 20, 13)
        p.setPen(QPen(QColor(T.DANGER), 1.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(body, 3, 3)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.DANGER))
        p.drawRoundedRect(QRectF(9.6, -3, 2.6, 6), 1, 1)          # el borne
        p.drawRoundedRect(QRectF(-8.6, -4, 5, 8), 1.2, 1.2)        # lo que queda de carga
        p.restore()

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
            from rawflow.problemas import parse, read_lines
            self.problems = [d for d in (parse(x) for x in read_lines(self.problems_path) if x[:19] >= self._prob_since)
                             if d["kind"] != "shot"]
        except Exception:  # noqa: BLE001
            self.problems = []

    PROB_ROW = 46
    PROB_LINE = 18                                # lo que añade el segundo renglón de un aviso largo

    def _problems_h(self, rows: int) -> float:
        return 48 + rows * self.PROB_ROW + 12 if rows else 46         # (25-dic-2026: sin problemas, un renglón: «ninguno ✓»)

    def _prob_h(self, filas: list) -> float:
        return self._problems_h(len(filas)) + sum(self.PROB_LINE * (len(ls) - 1) for _, ls in filas)

    @staticmethod
    def _two_lines(text: str, w: int, fm: QFontMetrics) -> list[str]:
        """`text` en un renglón de `w` px o, si no cabe, en dos (partido entre palabras; el segundo acaba en «…» si
        ni así cabe entero)."""
        if fm.horizontalAdvance(text) <= w:
            return [text]
        words, k = text.split(" "), 1
        while k < len(words) and fm.horizontalAdvance(" ".join(words[:k + 1])) <= w:
            k += 1
        rest = " ".join(words[k:])
        if not rest:                               # una sola palabra larguísima (una ruta): cortada, como antes
            return [fm.elidedText(text, Qt.TextElideMode.ElideRight, w)]
        return [fm.elidedText(" ".join(words[:k]), Qt.TextElideMode.ElideRight, w),
                fm.elidedText(rest, Qt.TextElideMode.ElideRight, w)]

    def _prob_fit(self, w: float, room: float) -> list:
        """(22-dic-2026, boda real: «DaVinci Resolve está abierto y usa la tarjeta gráfica: Retou…», cortado y con sitio de
        sobra debajo) Lo que enseña PROBLEMAS en `room` de alto: [(problema, renglones)], lo más nuevo primero. Los
        largos, en dos renglones: mejor dos avisos enteros que tres a medias (con la miniatura de la última foto hay
        sitio justo para eso; arriba ya se dice cuántos son). El último que entra, en uno si no cabe en dos."""
        fm, mw = QFontMetrics(self._f(13)), int(w - 60)
        filas = []
        for d in list(reversed(self.problems))[:7]:
            uno = (d, [fm.elidedText(d["msg"], Qt.TextElideMode.ElideRight, mw)])
            for fila in ((d, self._two_lines(d["msg"], mw, fm)), uno):
                if self._prob_h(filas + [fila]) <= room:
                    filas.append(fila)
                    break
            else:
                return filas or [uno]
        return filas

    def _problems_panel(self, p: QPainter, x0: float, y: float, w: float, filas: list):
        """PROBLEMAS: los últimos de este evento (lo más nuevo arriba), con su hora, paso y tipo en color."""
        from rawflow.problemas import KINDS
        ps = self.problems
        n = {k: sum(1 for d in ps if d["kind"] == k) for k in ("error", "retry", "warn")}
        r = QRectF(x0, y, w, self._prob_h(filas))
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
            return
        f_t, f_s, f_m = self._f(13, QFont.Weight.DemiBold, tnum=True), self._f(12), self._f(13)
        for d, renglones in filas:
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
            for j, ren in enumerate(renglones):
                p.drawText(QRectF(tx, yy + 21 + j * self.PROB_LINE, mw, 20), Qt.AlignmentFlag.AlignVCenter, ren)
            yy += self.PROB_ROW + self.PROB_LINE * (len(renglones) - 1)

    def _right_problems(self, p: QPainter, x0: float, w: float, top: float, bottom_max: float):
        """PROBLEMAS a la derecha, debajo de «EN MARCHA» (si no caben, se enseñan menos filas)."""
        if not self.problems_path:
            return
        filas = self._prob_fit(w, bottom_max - top + 1)
        if self._prob_h(filas) > bottom_max - top + 1:
            return
        self._problems_panel(p, x0, top, w, filas)

    def _live_panel(self, p: QPainter, x0: float, w: float, top: float) -> float:
        """Qué programa trabaja y a qué ritmo, y cuánto se usa del equipo. Devuelve dónde acaba (o `top` si no hay nada que enseñar).
        (25-dic-2026, «menos texto y más motions») CPU, GPU y memoria, cada una con su curva de los últimos momentos (avanza con cada
        medición, sin pintar de más); antes eran cinco renglones de texto."""
        from rawflow import live
        from rawflow.live import NAMES
        lanes = live.lanes()[:4]
        m = live.metrics()
        if not lanes and not m:
            return top - 16
        dentro = w - 40
        fn, ft = self._f(14, QFont.Weight.DemiBold), self._f(13, tnum=True)
        filas = []                                               # (nombre, lo que lleva, ¿caben en un renglón?)
        for k, txt in lanes:
            nom = NAMES.get(k, k)
            filas.append((nom, txt, 16 + QFontMetrics(fn).horizontalAdvance(nom) + 18 + QFontMetrics(ft).horizontalAdvance(txt) <= dentro))
        medidas = []
        if m:
            hist = live.history()
            ncpu = max(1, m.get("ncpu", 1))
            quien = next((f"{k} {v / ncpu:.0f} %" for k, v in m.get("procs", [])[:1] if v / ncpu >= 1), "")
            medidas.append(("CPU", m.get("cpu", 0), 0, quien))
            if m.get("gpu") is not None:                         # None: no se puede leer (sin NVIDIA): no «GPU — %»
                medidas.append(("GPU", m["gpu"], 1, " · ".join(
                    ([f"{_dec(m.get('vram_used') or 0)} GB"] if m.get("vram_total") else [])
                    + ([f"{m['gpu_temp']} °C"] if m.get("gpu_temp") is not None else []))))
            medidas.append(("RAM", m.get("mem_pct"), 2, f"{_dec(m.get('mem_used', 0))} GB"))
        h = 14 + sum(26 if una else 44 for _, _, una in filas) + (8 if filas and medidas else 0) + 28 * len(medidas) + (24 if m else 0) + 14
        r = QRectF(x0, top, w, h)
        p.setPen(QPen(_col(T.BORDER_HI, 0.8), 1))
        p.setBrush(_col(T.SURFACE, 0.78))
        p.drawRoundedRect(r, 18, 18)
        izq, y = r.left() + 20, r.top() + 14
        centro, der = Qt.AlignmentFlag.AlignVCenter, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight
        for nom, txt, una in filas:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(T.ACCENT))
            p.drawEllipse(QPointF(izq + 4, y + 12), 4, 4)
            p.setPen(QColor(T.TEXT))
            p.setFont(fn)
            p.drawText(QRectF(izq + 16, y, dentro - 16, 24), centro, nom)
            p.setPen(QColor(T.MUTED))
            p.setFont(ft)
            if una:
                p.drawText(QRectF(izq, y, dentro, 24), der, txt)
            else:
                p.drawText(QRectF(izq + 16, y + 21, dentro - 16, 20), centro,
                           QFontMetrics(ft).elidedText(txt, Qt.TextElideMode.ElideRight, int(dentro - 16)))
            y += 26 if una else 44
        y += 8 if filas and medidas else 0
        # (14-dic-2026) cifras de igual ancho: cambian cada segundo y bailaban
        f_n, f_v, f_q = self._f(11.5, QFont.Weight.Bold), self._f(14, QFont.Weight.Bold, tnum=True), self._f(12, tnum=True)
        cola = min(118.0, dentro * 0.3)
        for nom, v, j, que in medidas:
            tope = (v or 0) >= 90                                # a tope: en lima
            p.setPen(QColor(T.FAINT))
            p.setFont(f_n)
            p.drawText(QRectF(izq, y, 40, 24), centro, nom)
            p.setPen(QColor(T.ACCENT if tope else T.TEXT))
            p.setFont(f_v)
            p.drawText(QRectF(izq + 36, y, 52, 24), der, f"{v:.0f} %" if v is not None else "—")
            self._curva(p, QRectF(izq + 102, y + 3, dentro - 102 - cola - 10, 18), [x[j] for x in hist], tope)
            p.setPen(QColor(T.MUTED))
            p.setFont(f_q)
            p.drawText(QRectF(r.right() - 20 - cola, y, cola, 24), der, QFontMetrics(f_q).elidedText(que, Qt.TextElideMode.ElideRight, int(cola)))
            y += 28
        if m:                                                    # (va SIEMPRE: el panel no cambia de alto mientras trabaja)
            p.setPen(QColor(T.FAINT))
            p.setFont(f_n)
            p.drawText(QRectF(izq, y, 40, 22), centro, "Red")
            p.setPen(QColor(T.MUTED))
            p.setFont(self._f(13, tnum=True))
            p.drawText(QRectF(izq + 48, y, dentro - 48, 22), centro, f"↑ {_dec(m.get('up', 0))}    ↓ {_dec(m.get('down', 0))}  MB/s")
        return r.bottom()

    @staticmethod
    def _curva(p: QPainter, r: QRectF, vals: list, tope: bool) -> None:
        """Las últimas mediciones (0-100) como una curva rellena; la de ahora, a la derecha, con su punto."""
        vals = [max(0.0, min(100.0, float(v))) for v in vals if v is not None]
        if r.width() < 24 or not vals:
            return
        paso = r.width() / 47
        pts = [QPointF(r.right() - paso * (len(vals) - 1 - i), r.bottom() - r.height() * v / 100) for i, v in enumerate(vals)]
        c = QColor(T.ACCENT if tope else "#9AA0AD")
        p.setPen(QPen(_col(T.BORDER_HI, 0.55), 1))
        p.drawLine(QPointF(r.left(), r.bottom() + 0.5), QPointF(r.right(), r.bottom() + 0.5))
        if len(pts) > 1:
            linea = QPainterPath(pts[0])
            for q in pts[1:]:
                linea.lineTo(q)
            bajo = QPainterPath(linea)
            bajo.lineTo(pts[-1].x(), r.bottom())
            bajo.lineTo(pts[0].x(), r.bottom())
            bajo.closeSubpath()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_col(c.name(), 0.16))
            p.drawPath(bajo)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(c, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(linea)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawEllipse(pts[-1], 2.6, 2.6)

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

    SEG_RUN, SEG_GROW_S = 0.9, 0.6        # (22-dic-2026) la barra en marcha mide 1,9 veces las demás; s que tarda en crecer
    TICK_S = 1.5                          # s desde que un paso acaba: se dibuja una ✓ y luego vuelve su icono

    def _seg_k(self, i: int, now: float) -> float:
        """0..1: cuánto ha crecido la barra del paso i (la de en marcha crece; la que acaba de terminar se encoge)."""
        run, ran = self.state[i] == "run", self._ran[i]
        if not run and not ran:
            return 0.0
        k = 1.0 if self._rm or not self.changed[i] else _ease((now - self.changed[i]) / self.SEG_GROW_S)
        return k if run else 1.0 - k

    def _seg_rects(self, W, H) -> list[QRectF]:
        """Las 8 barras de abajo, una por paso. (22-dic-2026) La del paso en marcha mide casi el doble: su avance se ve
        mejor (cada foto mueve más la barra) y «6:20 · faltan 9 min» cabe entero debajo."""
        n = len(self.steps)
        gx = max(40.0, W * 0.078)
        gap = max(8.0, W * 0.0094)
        now = time.monotonic()
        ws = [1.0 + self.SEG_RUN * self._seg_k(i, now) for i in range(n)]
        u = (W - 2 * gx - gap * (n - 1)) / sum(ws)
        h = max(8.0, H * 0.0135)
        y, x, out = H * 0.80, gx, []
        for k in ws:
            out.append(QRectF(x, y, u * k, h))
            x += u * k + gap
        return out

    def _run_rect(self, i: int, r: QRectF, now: float) -> QRectF:
        """La barra en marcha, un poco más alta que las demás (crece hacia arriba: los textos de debajo no se mueven)."""
        return r.adjusted(0, -r.height() * 0.45 * self._seg_k(i, now), 0, 0)

    def _pct_font(self, H) -> QFont:
        return self._f(max(12.0, H * 0.0185), QFont.Weight.Bold, tnum=True)

    def _pct_h(self, H) -> float:
        return QFontMetrics(self._pct_font(H)).height() + 6.0

    def _photo_beat(self, now: float) -> float:
        """1 → 0 en 0,9 s cada vez que sube la cuenta de fotos: el anillo suelta una onda y la punta de la barra late."""
        t = self._num[2]
        return 0.0 if self._rm or not t or now < t else max(0.0, 1.0 - (now - t) / 0.9)

    def _cur(self) -> int:
        return next((i for i, s in enumerate(self.state) if s == "run"), -1)

    # Qué carril de «EN MARCHA» cuenta las fotos de cada paso (live.set en cada motor)
    LANES = {"Mover": ("mover",), "Selección IA": ("ia",), "DxO": ("dxo",), "Imagen AI": ("bridge", "subida", "imagen"),
             "Retouch4me": ("ret",), "Luminar": ("lum",), "CineSlide": ("pres",), "JPEGmini": ("mini",)}
    _COUNT = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)*)(\s?[KMGT]?B)? de (\d+(?:[.,]\d+)*)(\s?[KMGT]?B)?")
    _NOT_COUNT = ("intento", "paso", "evento")
    _FRAC_NOT_PHOTOS = ("Imagen AI",)    # pasos cuyo % no es «fotos hechas / total» (ver _count_now)
    _BATCH = ("tanda", "tandas", "lote", "lotes", "grupo", "bloque")      # (mejora 32) cuentas de tandas: lo último
    _PHOTOS = re.compile(r"\s*(?:\w+\s+)?fotos?\b", re.IGNORECASE)          # «… de 1.240 fotos», «… de 838 JPEG fotos»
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
        real del 30-nov: entre «661 ya estaban hechas» y la foto 662 pasaron 36 s de mensajes del motor).
        15-dic-2026 (boda de 282 fotos): un aviso («DaVinci Resolve se abrió…») tapó la cuenta real y la pantalla
        pasó de «176 / 282» a una cuenta SACADA DE LA BARRA («20 / 282»). Una cuenta real vista en este paso gana
        siempre a la que se deduce del %; esa solo vale si el paso aún no contó nada."""
        key = (cur, self.changed[cur])
        c = self._count_now(cur, guess=False)
        if c is not None and c[1] != "%":
            self._last_count = (key, c)
            return c
        if self._last_count[0] == key:
            return self._last_count[1]
        return self._count_now(cur)

    def _count_now(self, cur: int, guess: bool = True):
        """(número, «/ total» o «de 45 GB» o «%») del paso en marcha, de lo que ya cuenta ese paso: su carril de
        «EN MARCHA» («601 de 838 fotos»), el detalle o el estado (solo si llegaron en ESTE paso); si no, su %."""
        from rawflow import live
        lanes = dict(live.lanes())
        srcs = [lanes[k] for k in self.LANES.get(self.steps[cur][0], ()) if lanes.get(k)]
        since = self.changed[cur]
        if self.detail and self.detail_t >= since:
            srcs.append(self.detail)
        if self.status and self.status_t >= since:
            srcs.append(self.status)
        srcs = [s for s in srcs if "comprobado" not in s      # «✓ comprobado · 838 de 838…» es un resumen, no avance
                and not s.lstrip().startswith("Diagnóstico")]  # (ni «Diagnóstico: … tarjeta 2.0 de 15.9 GB», 15-dic)
        for s in srcs:                                   # «661 ya estaban hechas; sigo con las 177 que faltan» (Retouch4me)
            m = re.search(r"(\d[\d,]*) ya (?:estaban hechas|estaba hecha); sigo con las? (\d[\d,]*)", s)
            if m:
                a, b = int(m.group(1).replace(",", "")), int(m.group(2).replace(",", ""))
                return f"{a:,}", f"/ {a + b:,}"
        # (8-dic-2026, mejora 32) si hay varias cuentas, manda la de FOTOS («520 de 1.240 fotos») sobre la de tandas
        # («Subiendo tanda 3 de 5»): antes ganaba la primera que apareciera (el detalle va antes que el estado)
        cands = []                                       # (rango: 0 fotos, 1 otras, 2 tandas; orden; resultado)
        for s in srcs:
            for m in self._COUNT.finditer(s):
                before = s[:m.start()].split()
                word = before[-1].lower().strip("(«") if before else ""
                if word in self._NOT_COUNT:
                    continue
                n, u1, tot, u2 = m.groups()
                if u1 and not u2:
                    continue
                if u2:                                       # «12,3 GB de 45,1 GB», «120 de 980 MB» → 12,3  de 45,1 GB
                    res = (n, f"de {tot}{u2}")
                elif 0 <= self._int(n) <= self._int(tot) and self._int(tot) > 1:
                    res = (n, f"/ {tot}")
                else:
                    continue
                rank = 0 if self._PHOTOS.match(s, m.end()) else 2 if word in self._BATCH else 1
                cands.append((rank, len(cands), res))
        if cands:
            return min(cands)[2]
        if not guess:
            return None
        if self.steps[cur][0] in self._FRAC_NOT_PHOTOS:
            # 9-dic-2026 (evento real «XV años»): en Imagen el % NO sale de contar fotos (subida, nube, espera): salía
            # «145 / 233» con 0 fotos editadas. Sin su cuenta real (el carril «imagen» al descargar), el reloj del paso
            # y lo que falta (_big), como Luminar. Subiendo, su % sí es real (lo lee de Imagen).
            up = lanes.get("subida") or ""
            m = re.search(r"(\d{1,3}) %", up)
            return (m.group(1), "%") if m else None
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
        if self.fin:                                         # (22-dic-2026) en el final, con sitio para su emblema detrás
            avail -= H * (0.035 + 2 * 0.066) + 2
        size = H * 0.095
        while size > H * 0.05 and QFontMetrics(self._f(size, QFont.Weight.Bold)).horizontalAdvance(name) > avail:
            size *= 0.94
        return self._f(size, QFont.Weight.Bold)

    def _big_texts(self, p: QPainter, L: dict, label: str, lcol: str, name: str, k: float, ncol: str = None,
                   old_name: str = "", slide: float = 1.0):
        gx, H, avail = L["gx"], L["H"], L["avail"]
        p.setPen(_col(lcol, k))
        p.setFont(self._f(max(13.0, H * 0.024), QFont.Weight.ExtraBold, spacing=2))
        p.drawText(QRectF(gx, H * 0.14, avail, H * 0.045), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   label)
        # (20-dic-2026, nº 2) al cambiar el nombre dentro del paso («Imagen AI» → «Adobe Bridge»): el anterior sube y se
        # va en la primera mitad y el nuevo entra desde abajo en la segunda (no se pisan)
        d = H * 0.03
        partes = [(name, k if not old_name else max(0.0, (slide - 0.4) / 0.6), 18 * (1 - k) + (d * (1 - slide)
                                                                                         if old_name else 0.0))]
        if old_name:
            partes.append((old_name, max(0.0, 1 - 2.2 * slide), -d * slide))
        for txt, a, dy in partes:
            if a <= 0.01:
                continue
            f = self._name_font(L, txt)
            p.setFont(f)
            p.setPen(_col(ncol or T.TEXT, a))
            p.drawText(QRectF(gx, H * 0.185 + dy, avail, H * 0.13),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(f).elidedText(txt, Qt.TextElideMode.ElideRight, int(avail)))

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
        return self._ring_after(W, H, self._big_name(cur))    # («Adobe Bridge» mientras exporta: tras ESE nombre)

    def _ring_after(self, W, H, name: str):
        """(cx, cy, radio) del anillo a la derecha del título `name`, o None si no cabe."""
        L = self._lay(W, H)
        f = self._name_font(L, name)
        wn = QFontMetrics(f).horizontalAdvance(name)
        for q in (0.066, 0.058):                   # (22-dic-2026: más grande, si cabe tras el nombre)
            R = H * q
            cx = L["gx"] + wn + H * 0.035 + R
            if cx + R <= L["gx"] + L["avail"]:
                return cx, H * 0.25, R
        return None

    def _emblem_rect(self, W, H) -> QRect | None:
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
        from rawflow import stepicons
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
        bc = self._bar_col(cur, now)                       # (lima; ámbar si el paso va tarde, mejora 38)
        beat = 0.0 if still else self._photo_beat(now)
        if beat > 0:                                       # (22-dic-2026) una foto más: el anillo suelta una onda
            p.setPen(QPen(_col(bc.name(), 0.42 * beat), pw * (0.4 + 0.6 * beat)))
            rr = r * (1.0 + 0.17 * (1 - beat ** 2))
            p.drawEllipse(QPointF(cx, cy), rr, rr)
        if 0 < self._frac <= 1:                            # el anillo se llena con el avance del paso (suave)
            # (22-dic-2026) de tenue (donde empezó) a brillante, con la cabeza encendida: se ve hacia dónde va
            head = 90.0 - 360.0 * self._frac
            g = QConicalGradient(QPointF(cx, cy), head)
            g.setColorAt(0.0, _col(bc.name(), 1.0))
            g.setColorAt(min(0.999, self._frac), _col(bc.name(), 0.38))
            g.setColorAt(1.0, _col(bc.name(), 0.38))
            p.setPen(QPen(QBrush(g), pw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            p.drawArc(box, int(head * 16), int(360 * 16 * self._frac))
            ah = math.radians(head)
            self._spark(p, cx + r * math.cos(ah), cy - r * math.sin(ah), pw * 0.8, bc, breathe, beat)
        else:
            # (8-dic-2026, mejora 69) sin avance: un arco que gira (sentido del reloj) con una estela que se desvanece:
            # un solo trazo con degradado cónico (antes 10 tramos). Quieto con «Reducir movimiento» o el ahorro del
            # Mac: el mismo arco, parado (se ve que es «sin %», no un anillo vacío).
            head = 90.0 if still else 90.0 - (t * 0.6 % 1.0) * 360.0
            span = 230.0
            g = QConicalGradient(QPointF(cx, cy), head)
            g.setColorAt(0.0, _col(bc.name(), 1.0))
            g.setColorAt(span / 360 * 0.35, _col(bc.name(), 0.55))
            g.setColorAt(span / 360, _col(bc.name(), 0.0))
            g.setColorAt(1.0, _col(bc.name(), 0.0))
            p.setPen(QPen(QBrush(g), pw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            p.drawArc(box, int(head * 16), int(span * 16))
            a = math.radians(head)                         # la cabeza, redonda y brillante
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bc)
            p.drawEllipse(QPointF(cx + r * math.cos(a), cy - r * math.sin(a)), pw * 0.62, pw * 0.62)
        # (20-dic-2026, nº 3) mientras exporta Bridge, su icono (hoja con flecha), no la varita de Imagen
        ico = stepicons.BRIDGE if self._big_name(cur) == "Adobe Bridge" else cur
        # (22-dic-2026) la escena del paso (lo que hace, en bucle) en dos tonos: el lima y el color de ese paso
        tono = TINT.get(self.steps[cur][0], T.TEXT)
        stepicons.scene(p, ico, cx, cy, r * 1.2, QColor(T.ACCENT), QColor(T.TEXT if tono == T.ACCENT else tono),
                        now - (self.changed[cur] or self.t0), anim=not still)
        p.restore()

    def _fin_title(self) -> str:
        """El título grande del final: «Fotos finales» o «Se detuvo en Luminar»."""
        ok, title, text = self.fin[:3]
        return "Fotos finales" if ok and (self._fin_total or re.match(r"\s*\d[\d.,]* fotos finales", text)) else title

    def _fin_emblem(self, p: QPainter, W, H, now: float):
        """(22-dic-2026, «sigue puliendo») El emblema del final, donde iba el del paso. Bien: el anillo verde se cierra
        (0,7 s), se dibuja la ✓ y saltan unas chispas. Con error: el anillo rojo y dentro el icono del paso que falló,
        quieto. Con «Reducir movimiento», ya terminado."""
        g = self._ring_after(W, H, self._fin_title())
        if g is None:
            return
        cx, cy, R = g
        ok, age = self.fin[0], (9.0 if self._rm else now - self.fin[3])
        col = QColor(T.OK if ok else T.DANGER)
        k = _ease((age - 0.15) / 0.7)
        if k <= 0:
            return
        from rawflow import stepicons
        pw = max(2.0, R * 0.075)
        p.save()
        p.translate(self._shake(ok, now - self.fin[3]), 0)
        glow = QRadialGradient(QPointF(cx, cy), R * 1.2)
        glow.setColorAt(0.0, _col(col.name(), 0.20 * k))
        glow.setColorAt(1.0, _col(col.name(), 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(cx, cy), R * 1.2, R * 1.2)
        box = QRectF(cx - R, cy - R, 2 * R, 2 * R)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_col(T.TEXT, 0.10), pw))
        p.drawEllipse(box)
        p.setPen(QPen(col, pw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(box, 90 * 16, -int(360 * 16 * k))
        if ok:
            f = _ease((age - 0.6) / 0.45)
            if f > 0:
                self._check(p, cx - R * 0.02, cy + R * 0.04, R * 0.46, f, col, pw * 1.7)
            b = (age - 0.8) / 0.8                             # ocho chispas que salen del anillo y se apagan
            if 0 < b < 1:
                p.setPen(Qt.PenStyle.NoPen)
                for n in range(8):
                    a = math.radians(22.5 + 45 * n)
                    d = R * (1.02 + 0.34 * _ease(b))
                    p.setBrush(_col(T.ACCENT if n % 2 else col.name(), 1 - b))
                    p.drawPath(stepicons._star(cx + d * math.cos(a), cy + d * math.sin(a), R * 0.13 * (1 - b * 0.6)))
        else:
            mal = next((i for i, s in enumerate(self.state) if s == "error"), -1)
            p.setOpacity(k)
            if 0 <= mal < 8:
                stepicons.scene(p, mal, cx, cy, R * 1.2, col, col, 0.0, anim=False)
        p.restore()

    def _spark(self, p: QPainter, x: float, y: float, r: float, col: QColor, breathe: float, beat: float):
        """La punta encendida del anillo y de la barra: un punto claro con halo, que respira y late con cada foto."""
        R = r * (2.3 + 0.35 * breathe + 1.1 * beat)
        g = QRadialGradient(QPointF(x, y), R)
        g.setColorAt(0.0, _col(col.name(), 0.55 + 0.25 * beat))
        g.setColorAt(1.0, _col(col.name(), 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawEllipse(QPointF(x, y), R, R)
        p.setBrush(_mix(col.name(), "#FFFFFF", 0.55 + 0.45 * beat))
        p.drawEllipse(QPointF(x, y), r, r)

    SHAKE_S = 0.5                         # (nº 30) s que dura la vibración del título de error
    CASCADE_STEP, CASCADE_S = 0.08, 0.35  # (nº 27) retardo entre barras y lo que dura cada destello

    def _shake(self, ok: bool, age: float) -> float:
        """(20-dic-2026, MEJORAS-400 nº 30) Desplazamiento (px) del título «SE DETUVO»: una vibración corta (6 vaivenes
        que se apagan en 0,5 s), una sola vez. Al terminar bien o con «Reducir movimiento», 0."""
        if ok or self._rm or not 0 <= age < self.SHAKE_S:
            return 0.0
        return 10.0 * math.sin(age * 2 * math.pi * 6) * (1 - age / self.SHAKE_S)

    def _cascade(self, i: int, now: float) -> float:
        """(20-dic-2026, MEJORAS-400 nº 27) 0..1: el destello de la barra i al terminar BIEN, de izquierda a derecha
        (cada una 80 ms después de la anterior)."""
        if not self.fin or not self.fin[0] or self._rm:
            return 0.0
        a = now - self.fin[3] - 0.15 - self.CASCADE_STEP * i
        return math.sin(math.pi * a / self.CASCADE_S) if 0 < a < self.CASCADE_S else 0.0

    ERROR_BEATS = 3                       # (nº 31) latidos del paso que falló
    ERROR_BEAT_S = 0.6                    # s cada uno

    def _error_beat(self, st: str, age: float) -> float:
        """(20-dic-2026, MEJORAS-400 nº 31) Intensidad (0..1) del latido rojo del paso que falló: 3 latidos de 0,6 s
        y luego nada (la barra se queda roja fija). Sin latidos con «Reducir movimiento»."""
        if st != "error" or self._rm or age < 0 or age >= self.ERROR_BEATS * self.ERROR_BEAT_S:
            return 0.0
        return math.sin(math.pi * (age % self.ERROR_BEAT_S) / self.ERROR_BEAT_S) ** 2

    def _seg_icon_rect(self, W, H, i: int) -> QRectF:
        """Icono pequeño del paso i, debajo de su barra y a la izquierda del nombre."""
        r = self._seg_rects(W, H)[i]
        s = QFontMetrics(self._f(max(12.0, H * 0.0185), QFont.Weight.DemiBold)).height() * 0.95
        return QRectF(r.left(), r.bottom() + 10, s, s)

    def _big_name(self, cur: int) -> str:
        """El nombre grande del paso en marcha. (20-dic-2026, el usuario: «ya empezó a exportar de Bridge y todavía
        decía que estaba en Imagen») El paso 4 son dos programas: mientras exporta Bridge, dice «Adobe Bridge»."""
        name = self.steps[cur][0]
        if name == "Imagen AI" and self.status_t >= self.changed[cur] and "Bridge exportando" in (self.status or ""):
            return "Adobe Bridge"
        return name

    def _big(self, p: QPainter, L: dict, now: float):
        cur = self._cur()
        if cur < 0:
            self._big_texts(p, L, "EMPEZANDO", T.ACCENT, "Preparando…", 1.0)
            return
        age = now - self.changed[cur] if self.changed[cur] else 9.0
        k = _ease(age / 0.5)
        name = self._big_name(cur)
        old, was, t_n = self._name_anim
        if name != was:                                   # (nº 2) dentro del mismo paso: se desliza; al cambiar de
            same = bool(was) and age > 0.5                # paso ya entra con su propio fundido
            self._name_anim = (was if same else "", name, now if same else 0.0)
            old, t_n = self._name_anim[0], self._name_anim[2]
        self._big_texts(p, L, f"PASO {cur + 1} DE {len(self.steps)}", T.ACCENT, name, k,
                        old_name=old if t_n and self._name_k(now) < 1.0 else "", slide=_ease(self._name_k(now)))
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
        self._last_big = (c[0], c[1])                      # (mejora 64: al acabar, la cuenta sigue desde aquí)
        self._big_number(p, L, c[0], c[1], T.TEXT, k, roll)

    def _banner(self, p: QPainter, W, now: float):
        """(8-dic-2026, mejora 56) La franja de avisos bajo la cabecera (ver set_banner): una pastilla centrada con un
        punto del color del tono; entra bajando y fundida (BANNER_S s) y se va igual."""
        if not self._banner_txt:
            return
        k = 1.0 if self._rm else _ease((now - self._banner_t) / BANNER_S)
        a = k if self._banner_on else 1 - k
        if a <= 0.01:
            return
        col = BANNER_TONES.get(self._banner_tone, T.WARN)
        f = self._f(14, QFont.Weight.DemiBold, tnum=True)          # (cifras de igual ancho: la cuenta atrás no baila)
        fm = QFontMetrics(f)
        txt = fm.elidedText(self._banner_txt, Qt.TextElideMode.ElideRight, int(max(120, W - 260)))
        w = fm.horizontalAdvance(txt) + 60
        r = QRectF((W - w) / 2, 76 - 10 * (1 - a), w, 32)
        p.save()
        p.setOpacity(a)
        p.setPen(QPen(_col(col, 0.65), 1))
        p.setBrush(_col(col, 0.13))
        p.drawRoundedRect(r, 16, 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(col))
        p.drawEllipse(QPointF(r.left() + 20, r.center().y()), 4.5, 4.5)
        p.setFont(f)
        p.setPen(QColor(T.TEXT))
        p.drawText(QRectF(r.left() + 34, r.top(), r.width() - 44, r.height()), Qt.AlignmentFlag.AlignVCenter, txt)
        p.restore()

    def _header(self, p: QPainter, W, H, now: float = 0.0):
        """Arriba: el evento al lado del logo y, a la derecha, cuánto falta y a qué hora termina."""
        x = 68 + QFontMetrics(self._f(24, QFont.Weight.ExtraBold, spacing=4)).horizontalAdvance("RAWFLOW") + 28
        # (14-dic-2026, «hay cosas que tiemblan») cifras de igual ancho: este grupo va pegado a la derecha y cambia
        # cada segundo; con cifras normales «llevas 11:07» → «11:14» medía hasta 8 px distinto y TODO el grupo (y el
        # recorte del nombre del evento) se movía de lado sin parar
        right = [] if self.power or self.fin else [
            (f"llevas {self.elapsed}" if self.elapsed else "", T.MUTED, self._f(15, tnum=True), ""),
            (self.left, T.ACCENT, self._f(15, QFont.Weight.Bold, tnum=True), "left"),
            (self.end, T.MUTED, self._f(15, tnum=True), "end")]
        right = [r for r in right if r[0]]
        sep = "   ·   "
        fsep = self._f(15, tnum=True)
        wr = sum(QFontMetrics(fn).horizontalAdvance(t) for t, _, fn, _ in right) \
            + QFontMetrics(fsep).horizontalAdvance(sep) * max(0, len(right) - 1)
        xr = W - 40 - wr
        for k, (t, col, fn, anim) in enumerate(right):
            if k:
                p.setFont(fsep)
                p.setPen(QColor(T.FAINT))
                p.drawText(QRectF(xr, 32, 200, 36), Qt.AlignmentFlag.AlignVCenter, sep)
                xr += QFontMetrics(fsep).horizontalAdvance(sep)
            p.setFont(fn)
            ch = self._hdr_anim.get(anim) if anim else None       # (37) el anterior sube y se va; el nuevo entra
            ka = _ease((now - ch[1]) / 0.3) if ch else 1.0
            if ch and ka < 1.0:
                p.setPen(_col(col, 1 - ka))
                p.drawText(QRectF(xr, 32 - 14 * ka, wr + 10, 36), Qt.AlignmentFlag.AlignVCenter, ch[0])
                p.setPen(_col(col, ka))
                p.drawText(QRectF(xr, 32 + 14 * (1 - ka), wr + 10, 36), Qt.AlignmentFlag.AlignVCenter, t)
            else:
                hl = self._end_glow(now) if anim == "end" else 0.0
                p.setPen(_mix(col, T.ACCENT, hl) if hl else QColor(col))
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

    END_HL_S = 1.0                        # (nº 20) s que dura el resalte de «termina ≈ …»

    def _end_glow(self, now: float) -> float:
        """(20-dic-2026, MEJORAS-400 nº 20) 0..1: cuánto resalta «termina ≈ 7:49 PM» (en lima) tras cambiar 2 min o más;
        sube rápido y se apaga en END_HL_S."""
        t = getattr(self, "_end_hl", 0.0)
        if self._rm or not t or now - t >= self.END_HL_S + 0.3:
            return 0.0
        dt = now - t - 0.3                                   # (primero entra el texto nuevo: 0,3 s)
        return 0.0 if dt < 0 else math.sin(math.pi * min(1.0, dt / self.END_HL_S)) ** 0.5

    def _seg_time(self, i: int, tm: str, fm: QFontMetrics, w: float):
        """(8-dic-2026) El tiempo bajo la barra i: «8:20 · faltan 6 min» no cabía en su columna a 1920 (salía «8:20 ·
        faltan 6 …»). Si el renglón de la columna siguiente está libre (sin tiempo), se alarga hasta ella; si aun así no
        cabe, queda solo el reloj (lo que falta ya está arriba a la derecha). → (ancho, texto)."""
        if fm.horizontalAdvance(tm) <= w:
            return w, tm
        rs = getattr(self, "_seg_rs", None) or []
        nxt = i + 1
        if nxt < len(rs) and not (nxt < len(self.times) and self.times[nxt]) and self.state[nxt] != "off":
            w2 = w + rs[nxt].right() - rs[i].right() - 8
            if fm.horizontalAdvance(tm) <= w2:
                return w2, tm
        short = tm.split("·")[0].strip()
        return w, fm.elidedText(short, Qt.TextElideMode.ElideRight, int(w))

    def _segments(self, p: QPainter, W, H, now):
        """Una barra por paso: verde lo hecho, lima el de ahora (con su avance), gris lo que falta, a rayas lo
        desactivado y roja la que falló. Debajo, su nombre y su tiempo."""
        fn, ft = self._f(max(12.0, H * 0.0185), QFont.Weight.DemiBold), self._f(max(11.0, H * 0.016), QFont.Weight.Medium,
                                                                                  tnum=True)
        fmn = QFontMetrics(fn)
        self._seg_rs = rs = self._seg_rects(W, H)
        for i, r in enumerate(rs):
            st = self.state[i]
            rad = r.height() / 2
            age = now - self.changed[i] if self.changed[i] else 9.0
            # (8-dic-2026, mejora 36) paso recién hecho: cuando su barra verde acaba de llenarse, un destello corto
            # (≈0,35 s) con un halo, y su icono entra creciendo (0,6 → 1, con un pequeño rebote)
            flash = 0.0
            if st == "done" and not self._rm and 0.3 < age < 0.65:
                flash = math.sin(math.pi * (age - 0.3) / 0.35)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(_col(T.OK, 0.30 * flash))
                p.drawRoundedRect(r.adjusted(-5, -5, 5, 5), rad + 5, rad + 5)
            if st == "off":
                p.setPen(QPen(QColor(T.BORDER_HI), 1.5, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
            else:
                p.setPen(Qt.PenStyle.NoPen)
                # (22-dic-2026) las que faltan casi no se veían sobre el fondo; la de en marcha, un punto más clara
                p.setBrush(_mix(T.SURFACE_2, T.BORDER_HI, 0.45 + 0.4 * self._seg_k(i, now)))
                if st == "run":
                    r = self._run_rect(i, r, now)
                    rad = r.height() / 2
            p.drawRoundedRect(r, rad, rad)
            r = rs[i]
            fill, col = 0.0, None
            if st in ("done", "skip"):
                # (20-dic-2026, MEJORAS-400 nº 37) «ya estaba hecho» en gris (no verde): se ve qué hizo ESTE evento
                k0 = self._left_at[i]                # (22-dic-2026) desde donde iba, y de lima a verde (antes, desde 0)
                fill, col = k0 + (1 - k0) * _ease(age / 0.5), (T.OK if st == "done" else SKIP_COL)
                if self._ran[i] and age < 0.45 and not self._rm:
                    col = _mix(T.ACCENT, col, age / 0.45)
            elif st == "error":
                fill, col = 1.0, T.DANGER
            elif st == "run":
                if 0 < self.step_frac <= 1:
                    pass                                     # (su relleno se pinta encima, suave: ver _run_fill)
                else:                                        # sin «% del paso»: la barra entera, tenue (encima corren
                    quieta = self.eco and not (ECO_ANIM and not self._rm)     # los tramos de _glint; quieta, más clara)
                    p.setBrush(self._bar_col(i, now, 0.30 if quieta else 0.13))   # (lima; ámbar si va tarde, mejora 38)
                    p.drawRoundedRect(self._run_rect(i, r, now), rad, rad)
            if fill > 0 and col:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(col))
                p.drawRoundedRect(QRectF(r.left(), r.top(), max(r.height(), r.width() * fill), r.height()), rad, rad)
            if flash > 0:
                p.setBrush(_col("#FFFFFF", 0.7 * flash))
                p.drawRoundedRect(r, rad, rad)
            casc = self._cascade(i, now)                  # (nº 27) al terminar bien, las barras se iluminan en cascada
            if casc > 0:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(_col("#FFFFFF", 0.55 * casc))
                p.drawRoundedRect(r, rad, rad)
            beat = self._error_beat(st, age)              # (nº 31) el paso que falló late 3 veces y se queda fijo
            if beat > 0:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(_col(T.DANGER, 0.45 * beat))
                p.drawRoundedRect(r.adjusted(-6 * beat, -6 * beat, 6 * beat, 6 * beat), rad + 6, rad + 6)
            ncol = {"run": T.TEXT, "done": T.MUTED, "skip": T.MUTED, "error": T.DANGER}.get(st, T.FAINT)
            ir = self._seg_icon_rect(W, H, i)                # 7-dic-2026: el icono del paso (el que trabaja se mueve:
            if st != "run":                                  # ese se pinta en cada fotograma, ver paintEvent)
                from rawflow import stepicons
                s = ir.width() * 0.86
                # (22-dic-2026) recién terminado: se dibuja una ✓ (0,2-0,6 s) y a 1,1 s le deja el sitio a su icono
                tick = st == "done" and not self._rm and age < self.TICK_S
                if tick:
                    ka = min(1.0, max(0.0, (1.15 - age) / 0.15))
                    if ka > 0:
                        self._check(p, ir.center().x(), ir.center().y(), s * 0.42, _ease((age - 0.2) / 0.4),
                                    _col(T.OK, ka), max(2.0, s * 0.13))
                    s *= 0.6 + 0.4 * _back((age - 1.1) / 0.4)
                if not tick or age > 1.1:
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    stepicons.paint(p, i, ir.center().x(), ir.center().y(), s,
                                    QColor({"done": T.OK, "skip": SKIP_COL}.get(st, ncol)))
            off = ir.width() + 8
            p.setFont(fn)
            p.setPen(QColor(ncol))
            lh = fmn.height()
            p.drawText(QRectF(r.left() + off, r.bottom() + 10, r.width() - off, lh), Qt.AlignmentFlag.AlignLeft,
                       self._seg_name(i, fmn, int(r.width() - off)))
            tm = self.times[i] if i < len(self.times) and self.times[i] else ""
            if st == "off" and not tm:
                tm = "Desactivado"
            if tm:
                p.setFont(ft)
                p.setPen(self._bar_col(i, now) if st == "run" else
                         QColor({"done": T.OK, "skip": SKIP_COL, "error": T.DANGER}.get(st, T.FAINT)))
                fmt_ = QFontMetrics(ft)
                tw, txt = self._seg_time(i, tm, fmt_, r.width() - off)
                p.drawText(QRectF(r.left() + off, r.bottom() + 12 + lh, tw, fmt_.height()),
                           Qt.AlignmentFlag.AlignLeft, txt)
                if st == "run" and txt != tm and "·" in tm:
                    # (20-dic-2026, «tiempos reales») «11:27 · faltan 5 min» no cabía en la columna y se quedaba en
                    # «11:27»: lo que le falta AL PASO (medido a su ritmo real) no se veía en ningún sitio. Va debajo.
                    rest = tm.split("·", 1)[1].strip()
                    c2 = self._bar_col(i, now)
                    c2.setAlphaF(0.72)
                    p.setPen(c2)
                    p.drawText(QRectF(r.left() + off, r.bottom() + 14 + lh + fmt_.height(), r.width() - off,
                                      fmt_.height()), Qt.AlignmentFlag.AlignLeft,
                               fmt_.elidedText(rest, Qt.TextElideMode.ElideRight, int(r.width() - off)))

    def _seg_name(self, i: int, fm: QFontMetrics, w: int) -> str:
        """(8-dic-2026, mejora 31) El nombre bajo la barra: entero si cabe; si no, el corto («Selección IA» →
        «Selección», «Retouch4me» → «Retouch», «Nivelar · RawFlow» → «Nivelar»); con «…» solo si ni ese cabe."""
        name = self.steps[i][0]
        if fm.horizontalAdvance(name) <= w:
            return name
        short = SHORT.get(name) or name.split(" · ")[0]
        return fm.elidedText(short, Qt.TextElideMode.ElideRight, w)

    def _run_fill(self, p: QPainter, W, H, now: float = 0.0):
        """El relleno del paso en marcha (lima; ámbar si va tarde), con el avance suave (fuera de la capa guardada).
        (22-dic-2026) De tenue a brillante hacia la punta, la punta encendida (late con cada foto) y su % encima."""
        if not 0 < self._frac <= 1:
            return
        still = getattr(self, "_still", False)
        for i, r in enumerate(self._seg_rects(W, H)):
            if self.state[i] != "run":
                continue
            r = self._run_rect(i, r, now)
            rad = r.height() / 2
            bc = self._bar_col(i, now)
            fr = QRectF(r.left(), r.top(), max(r.height(), r.width() * self._frac), r.height())
            g = QLinearGradient(fr.left(), 0, fr.right(), 0)
            g.setColorAt(0.0, _mix(bc.name(), T.BG, 0.42))
            g.setColorAt(1.0, bc)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawRoundedRect(fr, rad, rad)
            breathe = 0.0 if still else 0.5 + 0.5 * math.sin((now - self.t0) * 2.2)
            self._spark(p, fr.right() - rad, fr.center().y(), rad * 0.62, bc, breathe, 0.0 if still else self._photo_beat(now))
            if self._last_big[1] == "%":            # el número gigante ya es el %: no se repite
                continue
            f = self._pct_font(H)
            txt = f"{int(self._frac * 100 + 1e-6)} %"
            tw = QFontMetrics(f).horizontalAdvance(txt)
            x = max(r.left(), min(r.right() - tw, fr.right() - rad - tw / 2))
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            p.setFont(f)
            p.setPen(_col(bc.name(), self._seg_k(i, now)))
            hp = self._pct_h(H)
            p.drawText(QRectF(x, r.top() - hp - 1, tw + 4, hp - 4), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, txt)

    GLINT_S, INDET_S = 2.6, 1.8           # (22-dic-2026) s de cada vuelta: el brillo (con %) y el tramo que corre (sin %)

    def _glint(self, p: QPainter, W, H, t, now: float = 0.0):
        """Lo que se ve de reojo que sigue trabajando, en la barra del paso en marcha. Con %: un brillo que recorre lo
        avanzado, acelera, frena y descansa. Sin %: un tramo lima que cruza la barra estirándose y encogiéndose, nunca
        más de media barra (que no parezca un avance). (22-dic-2026; antes, una franja a velocidad fija en los dos casos)"""
        for i, r in enumerate(self._seg_rects(W, H)):
            if self.state[i] != "run":
                continue
            r = self._run_rect(i, r, now)
            rad = r.height() / 2
            path = QPainterPath()
            if 0 < self._frac <= 1:
                area = QRectF(r.left(), r.top(), max(r.height(), r.width() * self._frac), r.height())
                ph = min(1.0, (t / self.GLINT_S % 1.0) / 0.62)
                ph = ph * ph * (3 - 2 * ph)
                if ph >= 1.0:
                    continue
                bw = max(40.0, min(r.width() * 0.3, area.width()))
                x = area.left() - bw + (area.width() + bw) * ph
                g = QLinearGradient(x, 0, x + bw, 0)
                g.setColorAt(0, _col("#FFFFFF", 0))
                g.setColorAt(0.5, _col("#FFFFFF", 0.5))
                g.setColorAt(1, _col("#FFFFFF", 0))
                path.addRoundedRect(area, rad, rad)
                p.save()
                p.setClipPath(path)
                p.fillRect(QRectF(x, area.top(), bw, area.height()), g)
                p.restore()
                continue
            path.addRoundedRect(r, rad, rad)
            p.save()
            p.setClipPath(path)
            p.setPen(Qt.PenStyle.NoPen)
            u = t / self.INDET_S % 1.0
            a, b = 1.0 - (1.0 - u) ** 1.9, u ** 1.9               # la cabeza sale rápido y frena; la cola la alcanza
            x0, x1 = r.left() + r.width() * (1.1 * b - 0.05), r.left() + r.width() * (1.1 * a - 0.02)
            g = QLinearGradient(x0, 0, max(x0 + 1, x1), 0)
            bc = self._bar_col(i, now)
            g.setColorAt(0, _col(bc.name(), 0.2))
            g.setColorAt(1, _col(bc.name(), 1.0))
            p.setBrush(g)
            p.drawRoundedRect(QRectF(x0, r.top(), max(r.height(), x1 - x0), r.height()), rad, rad)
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
        f = self._f(max(15.0, H * 0.026), QFont.Weight.DemiBold, tnum=True)   # (los números del estado no bailan)
        p.setPen(QColor(T.TEXT))
        p.setFont(f)
        cur = self._cur()
        sw = self._speed_pill(p, L, H) if self._speed_txt else 0.0     # (mejora 34) el ritmo, a la derecha del estado
        p.setPen(QColor(T.TEXT))
        p.setFont(f)
        if not (cur >= 0 and self.changed[cur] and self.status_t < self.changed[cur]):   # (no el del paso anterior)
            w = int(L["avail"] - (sw + 20 if sw else 0))
            ks = self._status_k(now)               # (20-dic-2026, nº 1) el anterior se va, el nuevo entra (sin pisarse)
            pares = [(self.status, 1.0 if ks >= 1 else max(0.0, (ks - 0.4) / 0.6))]
            if ks < 1:
                pares.append((self._old_status, max(0.0, 1 - 2.2 * ks)))
            for txt, a in pares:
                if txt and a > 0.01:
                    p.setPen(_col(T.TEXT, a))
                    p.drawText(QRectF(L["gx"], H * 0.665, w, QFontMetrics(f).height() + 4), Qt.AlignmentFlag.AlignLeft,
                               QFontMetrics(f).elidedText(txt, Qt.TextElideMode.ElideRight, w))
        if cur >= 0 and self.changed[cur] and self.detail_t < self.changed[cur]:
            return                                         # el detalle es del paso anterior: no se enseña
        if now - self.detail_t >= 0.45:                    # quieto: va en la capa guardada; cambiando, se pinta aparte
            self._detail_lines(p, W, H, now)

    def _speed_pill(self, p: QPainter, L: dict, H) -> float:
        """(8-dic-2026, mejora 34) «2,3 fotos/s» en una pastilla lima tenue, alineada a la derecha del renglón de
        estado. Devuelve su ancho."""
        f = self._f(max(12.0, H * 0.0175), QFont.Weight.DemiBold, tnum=True)
        fm = QFontMetrics(f)
        txt = self._speed_txt
        hgt = fm.height() + 10
        ic = hgt * 0.36                                       # «»» (avance rápido) delante de la cifra
        pad = hgt * 0.45
        w = pad + ic + hgt * 0.28 + fm.horizontalAdvance(txt) + pad
        fh = QFontMetrics(self._f(max(15.0, H * 0.026), QFont.Weight.DemiBold, tnum=True)).height()
        r = QRectF(L["gx"] + L["avail"] - w, H * 0.665 + (fh + 4 - hgt) / 2, w, hgt)
        col, sc = self._speed_look(time.monotonic())       # (nº 9 y 10) ámbar si va lento; late al cambiar
        acc = col.name()
        if sc != 1.0:
            c0 = r.center()
            r = QRectF(c0.x() - r.width() * sc / 2, c0.y() - r.height() * sc / 2, r.width() * sc, r.height() * sc)
        p.setPen(QPen(_col(acc, 0.32), 1))
        p.setBrush(_col(acc, 0.08))
        p.drawRoundedRect(r, hgt / 2, hgt / 2)
        x, cy, s = r.left() + pad, r.center().y(), ic * 0.5
        p.setPen(QPen(_col(acc, 0.9), max(1.5, hgt * 0.06), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for dx in (0.0, ic * 0.5):
            chev = QPainterPath()
            chev.moveTo(x + dx, cy - s)
            chev.lineTo(x + dx + s, cy)
            chev.lineTo(x + dx, cy + s)
            p.drawPath(chev)
        p.setFont(f)
        p.setPen(QColor(acc))
        tx = x + ic + hgt * 0.28
        p.drawText(QRectF(tx, r.top(), r.right() - tx, r.height()), Qt.AlignmentFlag.AlignVCenter, txt)
        return w

    def _detail_lines(self, p: QPainter, W, H, now):
        """El renglón de detalle: el texto anterior sube y se va mientras el nuevo entra (0,35 s)."""
        L = self._lay(W, H)
        y, h = self._detail_y(H)
        f = _ease((now - self.detail_t) / 0.35)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        fn = self._f(max(13.0, H * 0.019), tnum=True)       # («102 / 249 DNG · quedan 6:25»: cifras de igual ancho)
        p.setFont(fn)
        # (14-dic-2026) si solo cambian las cifras («102 / 249 DNG» → «103 / 249 DNG», cada 2-3 s en DxO) no sube y
        # baja todo el renglón: las cifras se funden en su sitio. Subir y entrar, solo cuando cambia el mensaje.
        mueve = 0.0 if _shape(self.old_detail) == _shape(self.detail) else 10.0
        # (20-dic-2026) Al cambiar el MENSAJE, los dos renglones se pisaban a media transición (se leían uno encima
        # del otro): ahora el anterior se va en la primera mitad y el nuevo entra en la segunda. Las cifras que solo
        # cambian de valor siguen fundiéndose en su sitio.
        a_old, a_new = (1 - f, f) if not mueve else (max(0.0, 1 - 2.2 * f), max(0.0, (f - 0.45) / 0.55))
        for txt, a, dy in ((self.old_detail, a_old, -mueve * f), (self.detail, a_new, mueve * (1 - f))):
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
        tot = self._fin_total if ok else 0
        label = title.strip("¡! ").upper() if ok else "SE DETUVO"
        dx = self._shake(ok, now - t0)                    # (20-dic-2026, nº 30) el título de error vibra una vez
        if dx:
            p.save()
            p.translate(dx, 0)
        self._big_texts(p, L, label, col, self._fin_title(), f)
        if dx:
            p.restore()
        rest = text
        fr = f
        if tot:
            # (8-dic-2026, mejora 64) el número gigante cuenta hasta las fotos finales (desde la cuenta que enseñaba, si
            # era de fotos) con «fotos» al lado; el mensaje final entra cuando acaba de contar
            kc = 1.0 if self._rm else _ease((now - t0) / 1.1)
            v = round(self._fin_from + (tot - self._fin_from) * kc)
            dot = "." in ((m.group(1) if m else "") or self._last_big[0])   # (miles como venían: «1.180» o «1,180»)
            s = f"{v:,}".replace(",", ".") if dot else f"{v:,}"
            self._big_number(p, L, s, "fotos", col, 1.0 if self._fin_from else f, roll=False)
            fr = 1.0 if self._rm else _ease((now - t0 - 0.9) / 0.5)
        elif m:
            self._big_number(p, L, m.group(1), "", col, f)
        if m:
            rest = text[m.end():].lstrip(" ,·")
            rest = rest[:1].upper() + rest[1:]
        big = bool(m or tot)
        fs = self._f(max(15.0, H * 0.026) if big else max(16.0, H * 0.034), QFont.Weight.Medium)
        p.setFont(fs)
        p.setPen(_col(T.MUTED if big else T.TEXT, fr))
        y = H * 0.665 if big else H * 0.36
        p.drawText(QRectF(gx, y, avail, H * 0.12 if big else H * 0.40),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap), rest)


class MonitorsButton(QWidget):
    """«Apagar monitores», abajo a la DERECHA de la pantalla de proceso (el «Parar» va a la izquierda). Ventanita aparte
    (la pantalla de proceso no recibe clics), sin coger el foco; los clics de RawFlow que caigan aquí van a la app de
    debajo (winscreen.AVOID)."""

    def __init__(self):
        flags = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)      # (26-dic-2026) sin esto macOS la esconde en cuanto otra app pasa delante
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.btn = QPushButton("⏻  Apagar monitores")
        self.btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setMinimumSize(210, 48)
        self.btn.setToolTip("Apaga los monitores (ahorra luz) mientras RawFlow sigue trabajando. Siguen apagados hasta "
                            "el final, aunque haya un error.\nSe encienden al tocar cualquier tecla o hacer clic (o mover el ratón).\n"
                            "No uses Win+L: con Windows bloqueado RawFlow no puede manejar Imagen, Bridge ni Luminar.")
        self.btn.setStyleSheet(                            # fondo SÓLIDO: lo transparente de una ventana así no recibe clics
            f"QPushButton {{ background: {T.SURFACE}; border: 1px solid {T.BORDER_HI}; color: {T.TEXT}; "
            f"border-radius: {24 if T.NUEVA else 12}px; font-weight: 600; font-size: 15px; padding: 0 18px; }}"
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
            f"border-radius: {24 if T.NUEVA else 12}px; font-weight: 600; font-size: 14px; padding: 0 18px; }}"
            f"QPushButton:hover {{ background: {T.SURFACE_2}; }}"
            f"QPushButton:checked {{ color: {T.ACCENT_INK}; background: {T.ACCENT}; border-color: {T.ACCENT}; }}")
        self.pc.toggled.connect(self._pc_text)
        self._pc_text(False)
        # (8-dic-2026) uno AL LADO del otro, en la línea de «Parar» (antes uno encima del otro: 106 px de alto, y a
        # 1280×720 o 1366×768 tapaban el nombre del último paso, «JPEGmini»)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(self.pc)
        lay.addWidget(self.btn)
        # (4-dic-2026) En el Mac no hay «Apagar monitores»: ahí RawFlow lee la pantalla con rfui y, con los monitores
        # dormidos, Imagen y Retouch4me fallarían (en Windows la captura sale bien con ellos apagados). Antes el botón salía en el
        # Mac y no hacía nada.
        self.btn.setVisible(sys.platform == "win32")

    PC = "el Mac" if sys.platform == "darwin" else "la PC"
    ROW_W = 470 if sys.platform == "win32" else 240      # lo que ocupa a lo ancho (para el aviso de Esc, en medio)

    def _pc_text(self, on: bool):
        self.pc.setText(f"{'✓' if on else '○'}  Apagar {self.PC} al terminar")

    def shutdown_after(self) -> bool:
        return self.pc.isChecked()

    def open(self, screen=None, keep: bool = False):
        """Abajo a la derecha de `screen` (la pantalla de proceso). keep: lo pediste en el evento anterior y este va detrás
        (la cola, o varios eventos de una memoria): sale encendido. (23-dic-2026: salía apagado, y no había cómo quitarlo)"""
        self.pc.setChecked(bool(keep))                     # si no, cada evento empieza sin apagar la PC
        self.adjustSize()
        MonitorsButton.ROW_W = self.width()                # (el aviso de Esc, en medio, se aparta lo justo)
        g = (screen or QGuiApplication.primaryScreen()).geometry()
        self.move(g.right() - _inset(g) - self.width() - 28, g.bottom() - self.height() - 28)
        self.show()
        self.raise_()
        set_level(self, LEVEL_COVER + 1)
        import sys
        if sys.platform == "win32":
            try:
                from rawflow import winscreen
                hwnd = int(self.winId())
                if hwnd not in winscreen.AVOID:
                    winscreen.AVOID.append(hwnd)
            except Exception:  # noqa: BLE001
                pass

    LABEL = "⏻  Apagar monitores"
    COUNT = 3                             # (nº 34) s de aviso antes de apagar

    def _off(self):
        """(20-dic-2026, MEJORAS-400 nº 33 y 34) Primero avisa 3-2-1 en el propio botón («Se apagan en 3…»; otro clic
        lo cancela); luego el botón se atenúa y se apagan de verdad
        (winscreen.monitors_off): siguen apagados aunque RawFlow mire la pantalla, haga clics o el evento acabe; se
        encienden (y se quedan así) cuando la persona toca una tecla o el ratón."""
        import sys
        if sys.platform != "win32":
            return
        if getattr(self, "_count", 0):                    # otro clic durante la cuenta: se cancela
            self._count = 0
            self._cd.stop()
            self.btn.setText(self.LABEL)
            return
        if not hasattr(self, "_cd"):
            self._cd = QTimer(self, interval=1000)
            self._cd.timeout.connect(self._cd_tick)
        self._count = self.COUNT
        self._cd_text()
        self._cd.start()

    def _cd_text(self):
        # (corto: el botón no cambia de tamaño ni de sitio; que una tecla los enciende ya lo dice su ayuda)
        self.btn.setText(f"⏻  Se apagan en {self._count}…")

    def _cd_tick(self):
        self._count -= 1
        if self._count > 0:
            self._cd_text()
            return
        self._cd.stop()
        self.btn.setText(self.LABEL)
        self.setWindowOpacity(0.45)                       # (nº 33) el botón se atenúa al apagarse
        QTimer.singleShot(400, self, self._power_down)

    def _power_down(self):
        import threading
        from rawflow import winscreen
        self.setWindowOpacity(1.0)
        threading.Thread(target=winscreen.monitors_off, daemon=True, name="apagar-monitores").start()

    def close_all(self):
        # 9-dic-2026 (el usuario: «si sale un error, notifica, pero no enciende el monitor; solo con Enter»): al acabar
        # el evento, bien o con error, los monitores apagados SIGUEN apagados. Antes aquí se encendían.
        # (21-dic-2026, revisión) …pero una cuenta 3-2-1 a medias se cancela: antes seguía y apagaba los monitores con
        # el evento ya terminado (el botón ya no se veía)
        cd = getattr(self, "_cd", None)
        if cd is not None and cd.isActive():
            cd.stop()
            self._count = 0
            self.btn.setText(self.LABEL)
        self.hide()


def _float_on_top(w: QWidget):
    """Enseña una de las ventanitas (Parar, Ver carpeta) encima de la pantalla de proceso, sin coger el foco; en Windows,
    los clics de RawFlow que caigan encima van a la app de debajo (winscreen.AVOID)."""
    w.show()
    w.raise_()
    set_level(w, LEVEL_COVER + 1)
    if sys.platform == "win32":
        try:
            from rawflow import winscreen
            hwnd = int(w.winId())
            if hwnd not in winscreen.AVOID:
                winscreen.AVOID.append(hwnd)
        except Exception:  # noqa: BLE001
            pass


class _HoldButton(QPushButton):
    """(8-dic-2026, mejora 58) El «Parar» que hay que MANTENER pulsado HOLD_S s: mientras se mantiene, un anillo
    alrededor del ■ y un relleno rojo avanzan; si se suelta antes, vuelven atrás deprisa y no pasa nada; al completarse,
    `held`. Al pasar el ratón, en vez de «Parar» dice «Mantén pulsado / para parar». También con Espacio o Intro
    mantenidos (si alguna vez tiene el foco). Dibujado a mano (mismo aspecto que antes: fondo sólido, borde rojo)."""
    held = Signal()
    HOLD_S = 1.0
    BACK_S = 0.22                         # lo que tarda en volver si se suelta antes

    def __init__(self):
        super().__init__("Parar")
        self._k, self._dir, self._hov, self._hov_to, self._last, self._done = 0.0, 0, 0.0, 0.0, 0.0, False
        from rawflow.anim import frame_timer
        self._tm = frame_timer(self, 16, self._tick)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setToolTip("Mantén pulsado para parar (1 s)")
        self.setAccessibleDescription("Mantén pulsado un segundo (o Espacio / Intro) para parar el evento")

    # -- estado
    def reset(self):
        self._k, self._dir, self._done = 0.0, 0, False
        self.setEnabled(True)
        self.update()

    def _kick(self):
        if not self._tm.isActive():
            self._last = 0.0
            self._tm.start()

    def _press(self):
        if self.isEnabled() and not self._done:
            self._dir = 1
            self._kick()

    def _release(self):
        if not self._done and self._dir > 0:
            self._dir = -1
            self._kick()

    def _tick(self):
        now = time.monotonic()
        dt = min(0.05, now - self._last) if self._last else 0.016     # (con el reloj; un tirón nunca lo ACORTA)
        self._last = now
        if self._dir > 0:
            self._k = min(1.0, self._k + dt / self.HOLD_S)
            if self._k >= 1.0 and not self._done:
                self._done, self._dir = True, 0
                self.update()
                self.held.emit()
        elif self._dir < 0:
            self._k = max(0.0, self._k - dt / self.BACK_S)
            if self._k <= 0.0:
                self._dir = 0
        target = 1.0 if (self._hov_to or self._dir > 0) and not self._done else 0.0
        if T.reduce_motion():
            self._hov = target
        else:
            self._hov += (target - self._hov) * (1 - math.exp(-14.0 * dt))
        if self._dir == 0 and abs(self._hov - target) < 0.01:
            self._hov = target
            self._tm.stop()
        self.update()

    # -- ratón y teclado
    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._press()
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):  # noqa: N802  (el segundo clic de un doble clic también cuenta como pulsar)
        self.mousePressEvent(e)

    def mouseReleaseEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._release()
            e.accept()
        else:
            super().mouseReleaseEvent(e)

    _KEYS = (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Select)

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() in self._KEYS:
            if not e.isAutoRepeat():
                self._press()
            e.accept()
            return
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e):  # noqa: N802
        if e.key() in self._KEYS:
            if not e.isAutoRepeat():
                self._release()
            e.accept()
            return
        super().keyReleaseEvent(e)

    def enterEvent(self, e):  # noqa: N802
        self._hov_to = 1.0
        self._kick()
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        self._hov_to = 0.0
        self._kick()
        super().leaveEvent(e)

    def focusOutEvent(self, e):  # noqa: N802  (sin foco no llega el «soltar» de la tecla: se cancela)
        self._release()
        super().focusOutEvent(e)

    # -- dibujo
    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        on = self.isEnabled() and not self._done
        red = T.DANGER if on else T.MUTED
        p.setPen(QPen(QColor(T.DANGER if on else T.BORDER_HI), 1))
        p.setBrush(_mix(T.SURFACE, T.SURFACE_2, max(self._hov * 0.8, self._k)))
        p.drawRoundedRect(r, *((r.height() / 2,) * 2 if T.NUEVA else (12, 12)))
        k = self._k
        if k > 0 and on:                                   # el relleno que avanza mientras se mantiene
            path = QPainterPath()
            path.addRoundedRect(r, 12, 12)
            p.save()
            p.setClipPath(path)
            p.fillRect(QRectF(r.left(), r.top(), r.width() * k, r.height()), _col(T.DANGER, 0.20))
            p.restore()
        cx, cy, R = r.left() + 30, r.center().y(), 11.5
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_col(red, 0.30), 2.2))
        p.drawEllipse(QPointF(cx, cy), R, R)
        if k > 0 and on:                                   # el anillo que se cierra
            p.setPen(QPen(QColor(T.DANGER), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(QRectF(cx - R, cy - R, 2 * R, 2 * R), 90 * 16, -int(360 * 16 * k))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(red))
        s = 7.5 + 1.5 * k
        p.drawRoundedRect(QRectF(cx - s / 2, cy - s / 2, s, s), 1.6, 1.6)
        tx = cx + R + 13
        tw = r.right() - 12 - tx
        if not on:
            p.setFont(font(15, QFont.Weight.DemiBold))
            p.setPen(QColor(T.MUTED))
            p.drawText(QRectF(tx, r.top(), tw, r.height()), Qt.AlignmentFlag.AlignVCenter,
                       "Parando…" if self._done else "Parar")
            return
        a = self._hov
        if a < 0.99:
            p.setFont(font(15, QFont.Weight.DemiBold))
            p.setPen(_col(T.DANGER, 1 - a))
            p.drawText(QRectF(tx, r.top() - 8 * a, tw, r.height()), Qt.AlignmentFlag.AlignVCenter, "Parar")
        if a > 0.01:
            dy = 8 * (1 - a)
            p.setFont(font(13, QFont.Weight.DemiBold))
            p.setPen(_col(T.TEXT, a))
            p.drawText(QRectF(tx, r.top() + 6 + dy, tw, 19), Qt.AlignmentFlag.AlignVCenter, "Mantén pulsado")
            p.setFont(font(12))
            p.setPen(_col(T.MUTED, a))
            p.drawText(QRectF(tx, r.top() + 24 + dy, tw, 17), Qt.AlignmentFlag.AlignVCenter, "para parar")


class StopButton(QWidget):
    """Botón «Parar» SIEMPRE a mano durante el evento (25-nov-2026, pedido del usuario: Esc ×3 no le respondía y no
    había otra forma de parar). Es una ventanita aparte, encima de la pantalla de proceso (que no recibe clics), abajo
    a la izquierda. (8-dic-2026, mejora 58) Para que un clic suelto no pare un evento de horas, hay que MANTENERLO
    pulsado 1 s (antes: dos clics, «¿Parar? Pulsa otra vez»): un anillo se cierra mientras tanto y, si se suelta antes,
    vuelve atrás y no pasa nada. No coge el foco (no estorba a las apps que RawFlow maneja) ni sale en las capturas que
    RawFlow lee."""
    stop = Signal()
    WIDTH = 190

    def __init__(self):
        flags = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)      # (26-dic-2026) sin esto macOS la esconde en cuanto otra app pasa delante
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.btn = _HoldButton()
        self.btn.setObjectName("danger")
        self.btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)   # (un clic no le da el foco: no se lo quita a nadie)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setMinimumSize(self.WIDTH, 48)
        self.btn.held.connect(self._held)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.btn)

    def _reset(self):
        self.btn.reset()

    def _held(self):
        self.btn.setEnabled(False)                         # «Parando…»
        self.stop.emit()

    def open(self, screen=None):
        """Abajo a la izquierda de `screen` (la pantalla de proceso)."""
        self._reset()
        self.adjustSize()
        g = (screen or QGuiApplication.primaryScreen()).geometry()
        self.move(g.left() + _inset(g) + 28, g.bottom() - self.height() - 28)
        _float_on_top(self)


def _folder_icon(color: str = T.TEXT) -> QIcon:
    """Carpeta dibujada a mano (mismo trazo que los iconos de los pasos)."""
    pm = QPixmap(40, 40)
    pm.setDevicePixelRatio(2.0)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(color), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(2.5, 6.5)
    path.lineTo(2.5, 15.5)
    path.quadTo(2.5, 17, 4, 17)
    path.lineTo(16, 17)
    path.quadTo(17.5, 17, 17.5, 15.5)
    path.lineTo(17.5, 7.5)
    path.quadTo(17.5, 6, 16, 6)
    path.lineTo(9.5, 6)
    path.lineTo(8, 4)
    path.lineTo(4, 4)
    path.quadTo(2.5, 4, 2.5, 5.5)
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(2.5, 8.5), QPointF(17.5, 8.5))
    p.end()
    return QIcon(pm)


class FolderButton(QWidget):
    """(8-dic-2026, mejora 39) «Ver carpeta» durante el evento (la ventana principal lo conecta a abrir la carpeta del
    evento). Como «Parar» y «Apagar monitores»: ventanita aparte, sin coger el foco y con el mismo aspecto; va abajo a
    la izquierda, justo a la DERECHA de «Parar» (no tapa a ninguno de los dos ni a las barras de los pasos)."""
    clicked = Signal()

    def __init__(self):
        flags = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)      # (26-dic-2026) sin esto macOS la esconde en cuanto otra app pasa delante
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.btn = QPushButton("Ver carpeta")
        self.btn.setIcon(_folder_icon())
        self.btn.setIconSize(QSize(20, 20))
        self.btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setMinimumSize(0, 48)
        self.btn.setToolTip("Abre la carpeta del evento (RawFlow sigue trabajando)")
        self.btn.setStyleSheet(                            # (igual que «Apagar monitores»: fondo SÓLIDO, que reciba clics)
            f"QPushButton {{ background: {T.SURFACE}; border: 1px solid {T.BORDER_HI}; color: {T.TEXT}; "
            f"border-radius: {24 if T.NUEVA else 12}px; font-weight: 600; font-size: 15px; padding: 0 18px 0 14px; }}"
            f"QPushButton:hover {{ background: {T.SURFACE_2}; border-color: {T.ACCENT}; }}")
        self.btn.clicked.connect(lambda *_: self.clicked.emit())
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.btn)

    def open(self, screen=None):
        """Abajo a la izquierda de `screen`, a la derecha de «Parar» (mismo alto y misma línea)."""
        self.adjustSize()
        g = (screen or QGuiApplication.primaryScreen()).geometry()
        self.move(g.left() + _inset(g) + 28 + StopButton.WIDTH + 12, g.bottom() - self.height() - 28)
        _float_on_top(self)
