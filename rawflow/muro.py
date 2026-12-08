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
    movimiento»."""
from __future__ import annotations

import math
import sys
import time
from pathlib import Path
from typing import Callable, List, Optional

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QRadialGradient, QRegion, QTransform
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


def photo_dir() -> Optional[Path]:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    for d in (base / "rawflow" / "fondo", Path(__file__).resolve().with_name("fondo")):
        if d.is_dir() and any(d.glob("*.jpg")):
            return d
    return None


_PICS: List[QImage] = []


def pictures() -> List[QImage]:
    if not _PICS:
        d = photo_dir()
        for f in sorted(d.glob("*.jpg")) if d else []:
            img = QImage(str(f))
            if not img.isNull():
                _PICS.append(img.convertToFormat(QImage.Format.Format_RGB32))
    return _PICS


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


class Column:
    """Una columna del muro: sus fotos ya inclinadas y oscurecidas (una vez), y dónde va cada una en el muro."""

    def __init__(self, tiles, period: float, direction: int, x: float):
        self.tiles = tiles                  # [(imagen girada, esquina de la foto dentro de ella, y en la columna, alto)]
        self.period, self.dir, self.x = period, direction, x


class Muro(QWidget):
    """Va detrás de todo en la ventana principal (hijo del central, abajo del todo). `content` da el rectángulo del
    contenido del lobby (para el cristal); `busy` dice si hay un evento en marcha (entonces se queda quieto)."""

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
        self.moved = 0.0                  # segundos que lleva moviéndose (quieto no cuenta)
        self._last = 0.0
        self.scale = 1.0
        self.ratio = 1.0
        self.cover = 0.0
        self.shown_at = 0.0
        self.last_ms = 0.0                # lo que costó el último fotograma (para medir)
        self._dirty = True
        self.budget = anim.FrameBudget(9.0)   # (4.65) si pintar sale caro (Mac Retina) o va con batería: menos fps
        self.timer = anim.frame_timer(self, FRAME_MS, self._tick)
        self._rebuild = QTimer(self, singleShot=True, interval=120, timeout=self._build)
        self.lower()

    # ------------------------------------------------------------ construir (una vez por tamaño)
    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        if not self.cols:
            self._build()
        else:
            self._rebuild.start()         # mientras se arrastra el borde no se rehace a cada píxel

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        self.shown_at = time.monotonic()
        if not self.cols:
            self._build()
        self.timer.start()

    def hideEvent(self, e):  # noqa: N802
        super().hideEvent(e)
        self.timer.stop()

    def _build(self) -> None:
        pics = pictures()
        w, h = max(1, self.width()), max(1, self.height())
        self.cols = []
        if not pics:
            self._dirty = True
            self.update()
            return
        try:
            dpr = self.devicePixelRatioF()
        except RuntimeError:
            dpr = 1.0
        self.ratio = r = max(1.0, min(dpr, 1.5))       # nitidez de sobra en el fondo, sin el coste de 2× en Retina
        self.scale = s = max(0.75, h / 720)
        cw, gap = COL_W * s, GAP * s
        a = math.radians(TILT)
        ca, sa = math.cos(a), math.sin(a)
        wb, hb = w * abs(ca) + h * abs(sa), w * abs(sa) + h * abs(ca)     # lo que hay que cubrir, sin inclinar
        n = int(math.ceil((wb + cw) / (cw + gap))) + 1
        rot = QTransform().rotate(TILT)
        self.cover = hb / 2 + gap
        for c in range(n):
            # cada FOTO se gira una vez (no la columna entera: una tira larga girada ocupa mucho y casi todo
            # transparente, y cada fotograma pasaría por todo eso)
            tiles, y = [], 0.0
            for k in range(len(PATTERN)):
                hh = PATTERN[(c + k) % len(PATTERN)] * s
                one = QImage(int(math.ceil(cw * r)), int(math.ceil(hh * r)), QImage.Format.Format_ARGB32_Premultiplied)
                one.fill(Qt.GlobalColor.transparent)
                p = QPainter(one)
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                p.scale(r, r)
                _cover(p, pics[(c * 11 + k * 3 + 5) % len(pics)], QRectF(0, 0, cw, hh))
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
                p.fillRect(QRectF(0, 0, cw, hh), QColor(13, 14, 17, int(255 * DIM)))     # oscurecida una sola vez
                p.end()
                img = one.transformed(rot, Qt.TransformationMode.SmoothTransformation)
                origin = QImage.trueMatrix(rot, one.width(), one.height()).map(QPointF(0, 0)) / r
                small = img.scaled(max(1, round(img.width() / SMALL)), max(1, round(img.height() / SMALL)),
                                   Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                img.setDevicePixelRatio(r)
                small.setDevicePixelRatio(r * small.width() / img.width())    # mismo tamaño lógico que la grande
                tiles.append((img, origin, y, hh, small))
                y += hh + gap
            x = -wb / 2 - cw / 2 + c * (cw + gap)
            self.cols.append(Column(tiles, y, 1 if c % 2 else -1, x))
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
        self._dirty = True
        self.update()

    # ------------------------------------------------------------ cada fotograma
    def moving(self) -> bool:
        win = self.window()
        return (self.isVisible() and bool(self.cols) and not T.reduce_motion() and not self.busy()
                and win is not None and win.isActiveWindow() and not win.isMinimized())

    def _tick(self) -> None:
        go = self.moving()
        now = time.monotonic()
        fading = now - self.shown_at < 0.8
        want = self.budget.interval(FRAME_MS) if go or fading else 400   # quieto: solo mira si vuelve a moverse
        if self.timer.interval() != want:
            self.timer.setInterval(want)
        if go:
            if self._last:
                self.moved += min(0.1, now - self._last)     # con el reloj: un fotograma tarde no frena el muro
            self._dirty = True
        self._last = now if go else 0.0
        if self._dirty:
            self.update()

    def _render(self) -> None:
        t0 = time.perf_counter()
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
        cx, cy = w / 2, h / 2
        a = math.radians(TILT)
        ca, sa = math.cos(a), math.sin(a)
        lim = self.cover
        for col in self.cols:
            off = (self.moved * SPEED * self.scale * col.dir) % col.period
            base = -lim - col.period + off            # baja (o sube) a lo largo de su eje y vuelve a empezar
            while base < lim:
                for img, o, y, hh, small in col.tiles:
                    ty = base + y
                    if ty + hh < -lim or ty > lim:
                        continue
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
        if self.vig is not None:
            if hidden is not None:                    # (bajo el cristal no se ve: no se oscurece lo que no se ve)
                p.setClipRegion(QRegion(0, 0, w, h) - QRegion(hidden.toAlignedRect().adjusted(1, 1, -1, -1)))
            p.drawImage(QPointF(0, 0), self.vig)
            p.setClipping(False)
        if q is not None:
            q.resetTransform()
            q.drawImage(QPointF(0, 0), self.svig)
            q.end()
            self._glass(p, glass)
        p.end()
        self._dirty = False
        self.last_ms = (time.perf_counter() - t0) * 1000
        if self._last:                              # solo lo que cuesta moviéndose (no el primero al abrir)
            self.budget.add(self.last_ms)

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
        if self.buf is None or not self.cols:
            p.fillRect(self.rect(), QColor(T.BG))
            return
        if self._dirty:
            self._render()
        p.drawImage(QPointF(0, 0), self.buf)
        k = 1.0 if T.reduce_motion() else min(1.0, (time.monotonic() - self.shown_at) / 0.7)
        if k < 1.0:                                   # al abrir, el muro aparece con un fundido
            p.fillRect(self.rect(), QColor(13, 14, 17, int(255 * (1 - anim.smooth(k)))))
            self._dirty = True
