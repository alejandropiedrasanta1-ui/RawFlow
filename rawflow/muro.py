"""Fondo del lobby: un MURO DE FOTOS INCLINADO que sube y baja despacio (5-dic-2026, propuesta 1 «Muro inclinado»
elegida por el usuario; fotos de internet con licencia libre en rawflow/fondo, ver CREDITOS.txt). El contenido del
lobby va encima, sobre un panel de cristal (el muro desenfocado y oscurecido detrás) para que se lea bien.

Ligero a propósito (en este PC la CPU va limitada a 65 W):
  · cada columna se dibuja UNA vez ya inclinada y oscurecida (al abrir o al cambiar el tamaño); en cada fotograma
    solo se desplaza (copias, sin girar ni escalar nada), y el cristal se hace con una copia pequeña de esa zona;
  · 30 fotogramas por segundo, cada foto en su posición EXACTA (con decimales: Qt la interpola) y calculada con el
    reloj. (4.64) Antes iba a píxeles enteros y a 20 fps: cada foto bajaba a saltos desiguales (1, 1, 2 px…) y
    cada pocos fotogramas saltaba 1 px de lado, cada columna en un momento distinto: «el fondo tambalea mucho»;
  · se para (se queda quieto, sin gastar) con RawFlow al fondo o minimizada, durante un evento y con «Reducir
    movimiento».

(8-dic-2026, mejoras 10, 65, 66, 91 y 92)
  · las fotos (leer el JPEG, recortarla, oscurecerla, girarla) las prepara OTRO HILO y cada una entra con un
    fundido según llega (92). Antes, al abrir, la pantalla se quedaba parada ≈60 ms leyendo las fotos y ≈25-35 ms
    girándolas, antes del primer fotograma;
  · al abrir, el muro sale YA y quieto; empieza a moverse a los 1,2 s, cogiendo velocidad poco a poco (91);
  · al volver a RawFlow (o al acabar un evento) arranca suave, y al irse frena suave; minimizada, se para en seco.
    La posición sale de un reloj que no cuenta el tiempo parado: nunca salta (66);
  · `calm(True)` mientras se escribe el nombre del evento: más despacio (35 %) y un poco más oscuro (10);
  · se desplaza un poco (10 px como mucho) al revés que el ratón, con RawFlow delante y el ratón dentro (65)."""
from __future__ import annotations

import collections
import math
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QImage, QPainter, QPainterPath, QPen, QRadialGradient, QRegion, QTransform
from PySide6.QtWidgets import QWidget

from . import anim
from . import theme as T

TILT = -9.0                       # grados
FRAME_MS = 33                     # 30 fotogramas por segundo
SPEED = 18.0                      # px por segundo (×escala), a lo largo de las columnas
DIM = 0.50                        # cuánto se oscurecen las fotos
PATTERN = (150, 230, 180, 260, 200)   # altos de las fotos de cada columna (a 720 px de alto)
COL_W, GAP, RADIUS = 214, 14, 12
# (7-dic-2026) Debajo del cristal el muro solo se ve DESENFOCADO (a 1/16): allí no se dibuja a tamaño real, sino en una
# copia pequeña del muro (1/SMALL) de la que sale el cristal. Las fotos que el cristal tapa enteras no se dibujan
# grandes. Medido a 1920×1080: el cristal pasa de 4,2 a ≈1,9 ms y el muro entero cuesta bastante menos por fotograma.
SMALL = 8
GLASS_R = 28                      # radio de las esquinas del cristal
# (8-dic-2026)
START_DELAY = 1.2                 # (mejora 91) al abrir, quieto este rato…
RAMP = 0.6                        # …y luego coge velocidad en 0,6 s (igual al volver a RawFlow o al acabar un evento)
CALM_SPEED = 0.35                 # (mejora 10) mientras se escribe el nombre del evento: a esta velocidad…
CALM_DIM = 0.15                   # …y un 15 % más oscuro,
CALM_S = 0.4                      # entrando y saliendo en 0,4 s
PARALLAX = 10.0                   # (mejora 65) px como mucho que se desplaza el muro, al revés que el ratón
PARALLAX_S = 0.35                 # lo que tarda en llegar (muelle sin rebote)
TILE_FADE = 0.35                  # (mejora 92) fundido de cada foto al llegar del otro hilo


def photo_dir() -> Optional[Path]:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    for d in (base / "rawflow" / "fondo", Path(__file__).resolve().with_name("fondo")):
        if d.is_dir() and any(d.glob("*.jpg")):
            return d
    return None


def _files() -> List[Path]:
    d = photo_dir()
    return sorted(d.glob("*.jpg")) if d else []


_CACHE: Dict[Path, QImage] = {}
_LOCK = threading.Lock()          # (las lee el hilo de las fotos y, en las pruebas, también el de la pantalla)


def _load(f: Path) -> QImage:
    """La foto, leída una sola vez (se guarda). Se puede llamar desde otro hilo."""
    with _LOCK:
        img = _CACHE.get(f)
        if img is None:
            img = QImage(str(f))
            if not img.isNull():
                img = img.convertToFormat(QImage.Format.Format_RGB32)
            _CACHE[f] = img
        return img


def _picture(files: List[Path], i: int) -> Optional[QImage]:
    """La foto número i (si esa no se puede leer, la siguiente que sí)."""
    for j in range(len(files)):
        img = _load(files[(i + j) % len(files)])
        if not img.isNull():
            return img
    return None


def pictures() -> List[QImage]:
    return [img for img in (_load(f) for f in _files()) if not img.isNull()]


def _cover(p: QPainter, img: QImage, r: QRectF) -> None:
    """La foto recortada para llenar `r`, con las esquinas redondas."""
    sw, sh = img.width(), img.height()
    k = max(r.width() / sw, r.height() / sh)
    cw, ch = r.width() / k, r.height() / k
    path = QPainterPath()
    path.addRoundedRect(r, RADIUS, RADIUS)
    p.save()
    p.setClipPath(path)
    p.drawImage(r, img, QRectF((sw - cw) / 2, (sh - ch) / 2, cw, ch))
    p.restore()


def _tile(pic: QImage, cw: float, hh: float, r: float, rot: QTransform):
    """Una foto del muro ya recortada, oscurecida e inclinada, dónde queda su esquina dentro de la imagen girada y su
    copia a 1/SMALL (para el cristal). Solo QImage y QPainter sobre QImage: vale en otro hilo (mejora 92)."""
    one = QImage(int(math.ceil(cw * r)), int(math.ceil(hh * r)), QImage.Format.Format_ARGB32_Premultiplied)
    one.fill(Qt.GlobalColor.transparent)
    p = QPainter(one)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.scale(r, r)
    _cover(p, pic, QRectF(0, 0, cw, hh))
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
    p.fillRect(QRectF(0, 0, cw, hh), QColor(13, 14, 17, int(255 * DIM)))     # oscurecida una sola vez
    p.end()
    img = one.transformed(rot, Qt.TransformationMode.SmoothTransformation)
    origin = QImage.trueMatrix(rot, one.width(), one.height()).map(QPointF(0, 0)) / r
    small = img.scaled(max(1, round(img.width() / SMALL)), max(1, round(img.height() / SMALL)),
                       Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    img.setDevicePixelRatio(r)
    small.setDevicePixelRatio(r * small.width() / img.width())    # mismo tamaño lógico que la grande
    return img, origin, small


def _worker(files, todo, r, gen, mine, inbox) -> None:
    """(8-dic-2026, mejora 92) Hace las fotos del muro en otro hilo y las deja en `inbox` (las recoge el temporizador
    del muro). No toca el widget. Qt no suelta el intérprete mientras lee o gira una foto: tras cada foto descansa
    lo mismo que tardó (la mitad del tiempo para la pantalla). Medido al abrir: peor parón de la pantalla mientras
    llegan las fotos 18-46 → ≤19 ms (lo de un fotograma normal); todas listas en ≈0,45 s, antes de que el muro se
    mueva. Si llega otro tamaño (`gen` cambia), lo deja."""
    rot = QTransform().rotate(TILT)
    for c, k, i, cw, hh in todo:
        if gen[0] != mine:
            return
        t0 = time.perf_counter()
        try:
            pic = _picture(files, i)
            tile = _tile(pic, cw, hh, r, rot) if pic is not None else None
        except Exception:  # noqa: BLE001  (una foto que falla deja su hueco; el resto sigue)
            tile = None
        inbox.append((mine, c, k, tile))
        time.sleep(min(0.02, max(0.001, time.perf_counter() - t0)))


def _adornos() -> bool:
    """¿Paralaje? Es un adorno: solo con ⚙ › Animaciones «completas» y sin «Reducir movimiento»
    (theme.decorative)."""
    f = getattr(T, "decorative", None)
    return f() if f is not None else not T.reduce_motion()


def _damp(x: float, v: float, to: float, dt: float, t: float):
    """Muelle sin rebote (amortiguado crítico) de x hacia `to` en ≈t s; con el reloj (vale a cualquier fps)."""
    w = 2.0 / t
    e = w * dt
    d = 1.0 / (1.0 + e + 0.48 * e * e + 0.235 * e * e * e)
    c = x - to
    tmp = (v + w * c) * dt
    return to + (c + tmp) * d, (v - w * tmp) * d


class Column:
    """Una columna del muro: sus fotos ya inclinadas y oscurecidas (una vez), y dónde va cada una en el muro."""

    def __init__(self, tiles, period: float, direction: int, x: float):
        # [(imagen girada, esquina de la foto dentro de ella, y en la columna, alto, copia pequeña, cuándo llegó)];
        # (92) la imagen es None hasta que la trae el otro hilo
        self.tiles = tiles
        self.period, self.dir, self.x = period, direction, x


class Muro(QWidget):
    """Va detrás de todo en la ventana principal (hijo del central, abajo del todo). `content` da el rectángulo del
    contenido del lobby (para el cristal); `busy` dice si hay un evento en marcha (entonces se queda quieto).
    `calm(True/False)`: más despacio y más oscuro mientras se escribe el nombre del evento."""

    def __init__(self, parent: QWidget, content: Callable[[], Optional[QRect]] = lambda: None,
                 busy: Callable[[], bool] = lambda: False):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.content, self.busy = content, busy
        self.cols: List[Column] = []
        self.vig: Optional[QImage] = None
        self.buf: Optional[QImage] = None
        self.sbuf: Optional[QImage] = None    # el muro en pequeño (1/SMALL), para el cristal
        self.svig: Optional[QImage] = None
        self._vigc = None                 # (10) las dos viñetas «en calma» (ver _calm_vig)
        self.moved = 0.0                 # segundos que lleva moviéndose a velocidad entera (quieto no cuenta)
        self._last = 0.0
        self.scale = 1.0
        self.ratio = 1.0
        self.cover = 0.0
        self.shown_at = 0.0
        self.last_ms = 0.0                # lo que costó el último fotograma (para medir)
        self._dirty = True
        self._live = False                # este fotograma se mueve (solo esos cuentan para el presupuesto)
        self.run = 0.0                    # (66, 91) 0 = quieto … 1 = a velocidad entera (sube y baja suave)
        self._calm_on = False
        self.calm_k = 0.0                 # (10) 0 = normal … 1 = en calma
        self.par = [0.0, 0.0]             # (65) desplazamiento del paralaje, px
        self._pv = [0.0, 0.0]             # su velocidad (el muelle)
        # (92) las fotos llegan de otro hilo
        self._gen = [0]                   # cada tamaño nuevo deja sin valor lo que traiga el hilo de antes
        self._inbox: collections.deque = collections.deque()
        self._job = None                  # (archivos, lo que falta, escala, gen, número, buzón): sale al próximo tick
        self._todo = 0                    # fotos del muro de ahora que aún no han llegado
        self._next = None                 # [columnas, cover, escala, ratio, faltan]: muro nuevo (otro tamaño) a medias
        self._fade_end = 0.0
        gen = self._gen
        self.destroyed.connect(lambda *_: gen.__setitem__(0, gen[0] + 1))     # (el hilo lo deja si se cierra)
        self.budget = anim.FrameBudget(9.0)   # (4.65) si pintar sale caro (Mac Retina) o va con batería: menos fps
        self.timer = anim.frame_timer(self, FRAME_MS, self._tick)
        self._rebuild = QTimer(self, singleShot=True, interval=120, timeout=self._build_bg)
        self.lower()

    # ------------------------------------------------------------ lo que llama app.py
    def calm(self, on: bool) -> None:
        """(8-dic-2026, mejora 10) Mientras se escribe el nombre del evento: el muro va al 35 % de velocidad y un 15 %
        más oscuro, para que no distraiga; entra y sale suave (0,4 s). Llamarlo a cada tecla no cuesta nada."""
        on = bool(on)
        if on == self._calm_on:
            return
        self._calm_on = on
        if T.reduce_motion() or not self.isVisible():     # sin transición (nadie la vería, o «Reducir movimiento»)
            self.calm_k = 1.0 if on else 0.0
            self._dirty = True
            self.update()
        self._wake()

    # ------------------------------------------------------------ construir (una vez por tamaño)
    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        if not self.cols or self._todo:   # (92) aún llegando las primeras fotos (al abrir): ya, sin esperar
            self._build(background=True)
        else:
            self._rebuild.start()         # mientras se arrastra el borde no se rehace a cada píxel

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        self.shown_at = time.monotonic()
        self.run, self._last = 0.0, 0.0   # (91) sale quieto y arranca suave a los START_DELAY s
        if not self.cols:
            self._build(background=True)
        self.timer.setInterval(FRAME_MS)
        self.timer.start()

    def hideEvent(self, e):  # noqa: N802
        super().hideEvent(e)
        self.timer.stop()
        self.run, self._last = 0.0, 0.0

    def _build_bg(self) -> None:
        self._build(background=True)

    def _build(self, background: bool = False) -> None:
        """Prepara el muro para el tamaño de ahora. Aquí, rápido (≈3-5 ms): dónde va cada foto, la viñeta y los
        lienzos. Las fotos (leerlas, recortarlas, oscurecerlas, girarlas): con `background`, otro hilo (mejora 92) y
        cada una entra con un fundido; al cambiar de tamaño, el muro de antes sigue hasta que el nuevo está entero
        (sin parpadeo). Sin `background` (las pruebas), todas aquí mismo, como antes."""
        self._gen[0] += 1                 # lo que aún traiga el hilo de antes ya no vale
        self._job = None
        files = _files()
        w, h = max(1, self.width()), max(1, self.height())
        if not files:
            self.cols, self._todo, self._next = [], 0, None
            self._dirty = True
            self.update()
            return
        try:
            dpr = self.devicePixelRatioF()
        except RuntimeError:
            dpr = 1.0
        r = max(1.0, min(dpr, 1.5))       # nitidez de sobra en el fondo, sin el coste de 2× en Retina
        s = max(0.75, h / 720)
        cw, gap = COL_W * s, GAP * s
        a = math.radians(TILT)
        ca, sa = math.cos(a), math.sin(a)
        wb, hb = w * abs(ca) + h * abs(sa), w * abs(sa) + h * abs(ca)     # lo que hay que cubrir, sin inclinar
        n = int(math.ceil((wb + cw) / (cw + gap))) + 1
        cover = hb / 2 + gap
        cols, todo = [], []
        for c in range(n):
            # cada FOTO se gira una vez (no la columna entera: una tira larga girada ocupa mucho y casi todo
            # transparente, y cada fotograma pasaría por todo eso)
            tiles, y = [], 0.0
            for k in range(len(PATTERN)):
                hh = PATTERN[(c + k) % len(PATTERN)] * s
                tiles.append((None, None, y, hh, None, 0.0))
                todo.append((c, k, (c * 11 + k * 3 + 5) % len(files), cw, hh))
                y += hh + gap
            x = -wb / 2 - cw / 2 + c * (cw + gap)
            cols.append(Column(tiles, y, 1 if c % 2 else -1, x))
        # viñeta: más oscuro en los bordes y arriba (donde van la marca y los botones)
        self.vig = QImage(int(w * r), int(h * r), QImage.Format.Format_ARGB32_Premultiplied)
        self.vig.setDevicePixelRatio(r)
        self.vig.fill(Qt.GlobalColor.transparent)
        p = QPainter(self.vig)
        g = QRadialGradient(QPointF(w / 2, h / 2), math.hypot(w, h) * 0.55)
        g.setColorAt(0.0, QColor(13, 14, 17, 70))
        g.setColorAt(0.6, QColor(13, 14, 17, 150))
        g.setColorAt(1.0, QColor(13, 14, 17, 235))
        p.fillRect(QRectF(0, 0, w, h), g)
        p.end()
        self.buf = QImage(int(w * r), int(h * r), QImage.Format.Format_RGB32)
        self.buf.setDevicePixelRatio(r)
        sw, sh = max(1, round(w * r / SMALL)), max(1, round(h * r / SMALL))
        self.sbuf = QImage(sw, sh, QImage.Format.Format_RGB32)
        self.sbuf.setDevicePixelRatio(sw / w)
        self.svig = self.vig.scaled(sw, sh, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.svig.setDevicePixelRatio(sw / w)
        self._vigc = None                 # (10) la viñeta «en calma» se hace cuando haga falta
        if not background:
            rot = QTransform().rotate(TILT)
            for c, k, i, cw_, hh in todo:
                pic = _picture(files, i)
                if pic is not None:
                    img, o, small = _tile(pic, cw_, hh, r, rot)
                    t = cols[c].tiles[k]
                    cols[c].tiles[k] = (img, o, t[2], t[3], small, 0.0)
            self.cols, self.cover, self.scale, self.ratio, self._todo, self._next = cols, cover, s, r, 0, None
        else:
            self._inbox.clear()
            if self.cols and not self._todo:      # el de ahora está entero: se queda hasta que el nuevo lo esté
                self._next = [cols, cover, s, r, len(todo)]
            else:
                self.cols, self.cover, self.scale, self.ratio = cols, cover, s, r
                self._todo, self._next = len(todo), None
            self._job = (files, todo, r, self._gen, self._gen[0], self._inbox)
            self._wake()
        self._dirty = True
        self.update()

    def _kick(self) -> None:
        """Pone a trabajar al otro hilo (desde el tick: después del primer fotograma, que sale ya)."""
        job, self._job = self._job, None
        if job is None:
            return
        try:
            threading.Thread(target=_worker, args=job, daemon=True, name="rawflow-muro").start()
        except RuntimeError:              # (sin hilos: aquí mismo)
            _worker(*job)

    def _take(self) -> None:
        """Recoge las fotos que ya hizo el otro hilo (mejora 92)."""
        if not self._inbox:
            return
        now = time.monotonic()
        while self._inbox:
            mine, c, k, tile = self._inbox.popleft()
            if mine != self._gen[0]:
                continue
            nxt = self._next
            cols = nxt[0] if nxt is not None else self.cols
            if tile is not None and c < len(cols):
                img, o, small = tile
                t = cols[c].tiles[k]
                born = 0.0 if nxt is not None else now         # al muro que se ve, con un fundido
                cols[c].tiles[k] = (img, o, t[2], t[3], small, born)
                if born:
                    self._fade_end = now + TILE_FADE
            if nxt is not None:
                nxt[4] -= 1
                if nxt[4] <= 0:                                 # el muro nuevo, entero: cambia de golpe
                    self.cols, self.cover, self.scale, self.ratio = nxt[:4]
                    self._next, self._todo = None, 0
            else:
                self._todo = max(0, self._todo - 1)
        self._dirty = True                # (lo pinta el tick, o el pintado que lo llamó)

    def _wake(self) -> None:
        """Que el próximo tick llegue ya (el temporizador puede estar mirando cada 400 ms)."""
        if self.timer.isActive() and self.timer.interval() > FRAME_MS:
            self.timer.setInterval(FRAME_MS)

    # ------------------------------------------------------------ cada fotograma
    def moving(self) -> bool:
        win = self.window()
        return (self.isVisible() and bool(self.cols) and not T.reduce_motion() and not self.busy()
                and win is not None and win.isActiveWindow() and not win.isMinimized())

    def _tick(self) -> None:
        now = time.monotonic()
        dt = min(0.1, now - self._last) if self._last else 0.0   # con el reloj: un fotograma tarde no frena el muro
        self._last = now
        self._kick()
        self._take()
        win = self.window()
        shown = self.isVisible() and win is not None and not win.isMinimized()
        active = shown and win.isActiveWindow()
        still = T.reduce_motion()
        busy = self.busy()
        # (66 y 91) se mueve con RawFlow delante, sin evento y pasado el arranque; arranca y frena suave (RAMP).
        # Minimizada (o «Reducir movimiento»): quieto en seco. El tiempo parado no cuenta: no salta al volver
        go = active and bool(self.cols) and not still and not busy and now - self.shown_at >= START_DELAY
        if not shown or still:
            self.run = 0.0
        elif go:
            self.run = min(1.0, self.run + dt / RAMP)
        else:
            self.run = max(0.0, self.run - dt / RAMP)
        # (10) en calma: más despacio y más oscuro, con transición
        to = 1.0 if self._calm_on else 0.0
        if self.calm_k != to:
            if still or not shown:
                self.calm_k = to
            elif to > self.calm_k:
                self.calm_k = min(to, self.calm_k + dt / CALM_S)
            else:
                self.calm_k = max(to, self.calm_k - dt / CALM_S)
            self._dirty = True
        speed = anim.smooth(self.run) * (1.0 - (1.0 - CALM_SPEED) * anim.smooth(self.calm_k))
        self._live = speed > 0.0
        if self._live:
            self.moved += dt * speed
            self._dirty = True
        drift = self._parallax(dt, shown, active and not busy, still or not _adornos())
        fading = now < self._fade_end
        if fading:
            self._dirty = True
        loading = self._todo > 0 or self._next is not None or self._job is not None
        soon = active and not still and not busy and now - self.shown_at < START_DELAY + 0.1
        fast = shown and (self._live or go or drift or fading or loading or soon or 0.0 < self.calm_k < 1.0)
        want = self.budget.interval(FRAME_MS) if fast else 400   # quieto: solo mira si vuelve a moverse
        if self.timer.interval() != want:
            self.timer.setInterval(want)
        if self._dirty:
            self.update()

    def _parallax(self, dt: float, shown: bool, on: bool, flat: bool) -> bool:
        """(8-dic-2026, mejora 65) El muro entero se desplaza un poco (PARALLAX px como mucho) al revés que el ratón,
        respecto al centro, con un muelle suave. Solo con RawFlow delante y el ratón dentro; si sale, vuelve al
        centro. Al fondo, minimizada o durante un evento se queda donde estaba (sin gastar); sin adornos
        (`flat`: «Reducir movimiento» o Animaciones «suaves»/«ninguna»): nada. Lee la posición del ratón en cada
        tick (no hace falta seguir el ratón). Devuelve si aún se mueve."""
        if flat:
            if self.par != [0.0, 0.0]:
                self.par, self._pv = [0.0, 0.0], [0.0, 0.0]
                self._dirty = True
            return False
        if not (shown and on):            # al fondo, minimizada o durante un evento: se queda donde estaba
            self._pv = [0.0, 0.0]
            return False
        if dt <= 0.0:
            return False
        tx = ty = 0.0
        w, h = self.width(), self.height()
        pos = self.mapFromGlobal(QCursor.pos())
        if w > 1 and h > 1 and self.rect().contains(pos):
            tx = -PARALLAX * max(-1.0, min(1.0, (pos.x() - w / 2) / (w / 2)))
            ty = -PARALLAX * max(-1.0, min(1.0, (pos.y() - h / 2) / (h / 2)))
        moving = False
        for i, to in ((0, tx), (1, ty)):
            x, v = self.par[i], self._pv[i]
            if x == to and v == 0.0:
                continue
            x, v = _damp(x, v, to, dt, PARALLAX_S)
            if abs(x - to) < 0.02 and abs(v) < 0.05:
                x, v = to, 0.0
            else:
                moving = True
            self.par[i], self._pv[i] = x, v
            self._dirty = True
        return moving

    def _render(self) -> None:
        t0 = time.perf_counter()
        now = time.monotonic()
        w, h = self.width(), self.height()
        g = self.content()
        glass = QRectF(g) if g is not None and g.isValid() and g.width() > 40 and self.sbuf is not None else None
        # lo que el cristal tapa ENTERO (sin sus esquinas redondas): ahí el muro grande no hace falta
        hidden = glass.adjusted(GLASS_R, GLASS_R, -GLASS_R, -GLASS_R) if glass is not None else None
        p = QPainter(self.buf)
        p.fillRect(QRectF(0, 0, w, h), QColor(T.BG))
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)    # posiciones con decimales, interpoladas
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        q = None
        if glass is not None:
            q = QPainter(self.sbuf)
            q.fillRect(QRectF(0, 0, w, h), QColor(T.BG))
            q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        cx, cy = w / 2 + self.par[0], h / 2 + self.par[1]      # (65) el paralaje desplaza el muro entero
        a = math.radians(TILT)
        ca, sa = math.cos(a), math.sin(a)
        lim = self.cover
        pad = PARALLAX * 1.5 if self.par != [0.0, 0.0] else 0.0     # (65) con paralaje, un poco más allá del borde
        # (10) en calma, las fotos un 15 % más oscuras: mientras cambia, cada foto con algo de transparencia sobre el
        # fondo (≈+0,4 ms por fotograma); ya en calma, gratis: la viñeta es del MISMO color que ese oscurecido, así
        # que va todo en una viñeta más oscura hecha una vez (mismo resultado, sin transparencias en cada foto)
        ck = anim.smooth(self.calm_k)
        vig, svig = self.vig, self.svig
        if ck >= 1.0 and vig is not None:
            vig, svig = self._calm_vig()
            ck = 0.0
        base_op = 1.0 - CALM_DIM * ck
        op = base_op
        if op < 1.0:
            p.setOpacity(op)
            if q is not None:
                q.setOpacity(op)
        fading = now < self._fade_end                          # (92) alguna foto acaba de llegar: entra con fundido
        for col in self.cols:
            off = (self.moved * SPEED * self.scale * col.dir) % col.period
            base = -lim - col.period + off            # baja (o sube) a lo largo de su eje y vuelve a empezar
            while base < lim + pad:
                for img, o, y, hh, small, born in col.tiles:
                    if img is None:
                        continue
                    ty = base + y
                    if ty + hh < -lim - pad or ty > lim + pad:
                        continue
                    if fading:
                        k = base_op * anim.smooth((now - born) / TILE_FADE) if now - born < TILE_FADE else base_op
                        if k <= 0.0:
                            continue
                        if k != op:
                            op = k
                            p.setOpacity(op)
                            if q is not None:
                                q.setOpacity(op)
                    sx = cx + col.x * ca - ty * sa        # la esquina de arriba de la foto, ya inclinada
                    sy = cy + col.x * sa + ty * ca
                    # (una escala de 1,00001: así Qt interpola la posición con decimales; con una traslación sola
                    # la redondea al píxel y la foto baja a saltos)
                    tr = QTransform(1.00001, 0, 0, 1.00001, sx - o.x(), sy - o.y())
                    box = QRectF(sx - o.x(), sy - o.y(), img.width() / self.ratio, img.height() / self.ratio)
                    if q is not None and box.intersects(glass):
                        q.setTransform(tr)
                        q.drawImage(QPointF(0, 0), small)
                    if hidden is None or not hidden.contains(box):
                        p.setTransform(tr)
                        p.drawImage(QPointF(0, 0), img)
                base += col.period
        p.resetTransform()
        if op != 1.0:
            p.setOpacity(1.0)
        if vig is not None:
            if hidden is not None:                    # (bajo el cristal no se ve: no se oscurece lo que no se ve)
                p.setClipRegion(QRegion(0, 0, w, h) - QRegion(hidden.toAlignedRect().adjusted(1, 1, -1, -1)))
            p.drawImage(QPointF(0, 0), vig)
            p.setClipping(False)
        if q is not None:
            q.resetTransform()
            if op != 1.0:
                q.setOpacity(1.0)
            q.drawImage(QPointF(0, 0), svig)
            q.end()
            self._glass(p, glass)
        p.end()
        self._dirty = False
        self.last_ms = (time.perf_counter() - t0) * 1000
        if self._live:                              # solo lo que cuesta moviéndose (no el primero al abrir)
            self.budget.add(self.last_ms)

    def _calm_vig(self):
        """(10) La viñeta (grande y pequeña) con el 15 % de más de la calma ya dentro: un velo del color del fondo y
        la viñeta encima (mismo color: queda igual que oscurecer las fotos). Una vez por tamaño (≈3 ms)."""
        if self._vigc is None:
            out = []
            for v in (self.vig, self.svig):
                c = QImage(v.size(), QImage.Format.Format_ARGB32_Premultiplied)
                c.setDevicePixelRatio(v.devicePixelRatio())
                c.fill(QColor(13, 14, 17, round(255 * CALM_DIM)))
                p = QPainter(c)
                p.drawImage(QPointF(0, 0), v)
                p.end()
                out.append(c)
            self._vigc = tuple(out)
        return self._vigc

    def _glass(self, p: QPainter, rect: QRectF) -> None:
        """Cristal detrás del contenido: lo de detrás, desenfocado (en muy pequeño y otra vez grande) y oscurecido.
        (7-dic-2026) Sale del muro en pequeño (1/SMALL, ver _render), a la mitad otra vez (≈1/16, como antes), y el
        pintor lo agranda al dibujarlo: sin copiar ni crear una imagen del tamaño del cristal en cada fotograma."""
        k = self.sbuf.width() / max(1, self.width())
        src = self.sbuf.copy(QRect(int(rect.x() * k), int(rect.y() * k), max(1, int(rect.width() * k)),
                                   max(1, int(rect.height() * k))))
        small = src.scaled(max(1, src.width() // 2), max(1, src.height() // 2),
                           Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        path = QPainterPath()
        path.addRoundedRect(rect, GLASS_R, GLASS_R)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setClipPath(path)
        p.drawImage(rect, small)
        p.fillRect(rect, QColor(13, 14, 17, 165))
        p.restore()
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 22), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 28, 28)
        p.restore()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        if self.buf is None:
            p.fillRect(self.rect(), QColor(T.BG))
            return
        self._take()
        if self._dirty:
            self._render()
        p.drawImage(QPointF(0, 0), self.buf)
