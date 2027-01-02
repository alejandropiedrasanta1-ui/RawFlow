"""Las piezas de la interfaz nueva (25-dic-2026, el usuario: «me gusta la 1 y la 8, combínalas» → «Constrúyela», «pero deja en
ajustes para escoger la antigua»). Fondo claro y liso; una foto suelta y grande; y una pieza negra que lleva el nombre y el
botón y cambia de forma. Aquí, lo común a rawflow/ui/isla.py (inicio, Pasos y Programas) y rawflow/ui/isla_proceso.py.

Todo se mide en un lienzo de 1600 × 900 que se escala a la ventana. Un valor que se mueve (`V`) sabe de dónde viene, adónde va
y desde cuándo: si a medio camino cambia el destino, sigue desde donde iba. Sin nada moviéndose no corre ningún reloj.
"""
from __future__ import annotations

import math
import re
import threading
import time
from collections import OrderedDict

from PySide6.QtCore import QDate, QPointF, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QTransform)
from PySide6.QtWidgets import QCalendarWidget, QWidget

from rawflow import theme as T

ANCHO, ALTO = 1600.0, 900.0
FONDO_A, FONDO_B = "#F6F6F8", "#E4E4E9"          # el fondo, de arriba abajo
NEGRO, BLANCO = "#000000", "#FFFFFF"
G1, G2, G3 = "#9A9AA1", "#3A3A3F", "#2A2A2E"      # sobre la pieza: texto apagado, pistas, botones redondos
TINTA, TINTA_2 = "#111113", "#5E5E66"            # sobre el fondo claro
PASO_CORTO = ("Mover", "DxO", "Selección", "Imagen", "Retouch4me", "Luminar", "CineSlide", "JPEGmini")
PASO_IC = ("mover", "dxo", "sel", "ima", "ret", "lum", "cin", "jpg")


# ------------------------------------------------------------------ el movimiento
def _bezier(x1: float, y1: float, x2: float, y2: float):
    """La curva de CSS, en tabla de 257 puntos (se consulta decenas de veces por fotograma)."""
    tabla = []
    for i in range(257):
        x, a, b = i / 256, 0.0, 1.0
        for _ in range(24):
            u = (a + b) / 2
            if 3 * (1 - u) ** 2 * u * x1 + 3 * (1 - u) * u * u * x2 + u ** 3 < x:
                a = u
            else:
                b = u
        u = (a + b) / 2
        tabla.append(3 * (1 - u) ** 2 * u * y1 + 3 * (1 - u) * u * u * y2 + u ** 3)
    tabla[0], tabla[-1] = 0.0, 1.0

    def f(x: float) -> float:
        if x <= 0:
            return 0.0
        if x >= 1:
            return 1.0
        i = int(x * 256)
        return tabla[i] + (tabla[i + 1] - tabla[i]) * (x * 256 - i)
    return f


SUAVE = _bezier(.2, .9, .24, 1)                   # la de Isla: sale rápido y se posa
REBOTE = _bezier(.3, 1.28, .4, 1)                 # …con un pelo de más al llegar
IGUAL = _bezier(.65, 0, .35, 1)                   # entra y sale igual


def recta(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


DUR = 0.86                                        # lo que tarda la pieza en cambiar de forma


def tope(x: float, a: float = 0.0, b: float = 1.0) -> float:
    return a if x < a else b if x > b else x


def mezcla(a, b, k: float):
    """De `a` a `b`: números o ternas (rectángulos)."""
    if isinstance(a, tuple):
        return tuple(x + (y - x) * k for x, y in zip(a, b))
    return a + (b - a) * k


def color(a: str, b: str, k: float) -> QColor:
    x, y, k = QColor(a), QColor(b), tope(k)
    return QColor(round(x.red() + (y.red() - x.red()) * k), round(x.green() + (y.green() - x.green()) * k),
                  round(x.blue() + (y.blue() - x.blue()) * k))


class V:
    """Un valor que se mueve. `ir(destino)` desde donde esté ahora; `en(ahora)` cuánto vale."""
    __slots__ = ("a", "b", "t0", "d", "c")

    def __init__(self, v):
        self.a = self.b = v
        self.t0, self.d, self.c = 0.0, 0.0, SUAVE

    def ir(self, v, d: float = DUR, c=SUAVE, espera: float = 0.0, ahora: float | None = None) -> None:
        if v == self.b:
            return
        ahora = time.monotonic() if ahora is None else ahora
        self.a, self.b = self.en(ahora), v
        self.t0, self.c = ahora + espera, c
        self.d = 0.0 if T.reduce_motion() else d
        if not self.d:
            self.a = v

    def pon(self, v) -> None:
        self.a = self.b = v
        self.d = 0.0

    def en(self, ahora: float):
        if not self.d:
            return self.b
        k = (ahora - self.t0) / self.d
        if k >= 1:
            self.d, self.a = 0.0, self.b
            return self.b
        return self.a if k <= 0 else mezcla(self.a, self.b, self.c(k))

    def vivo(self, ahora: float) -> bool:
        return self.d > 0 and ahora < self.t0 + self.d


def tramo(ahora: float, desde: float, dura: float, c=SUAVE) -> float:
    """0 → 1 entre `desde` y `desde + dura` (con «Reducir movimiento», ya está en 1)."""
    if T.reduce_motion():
        return 1.0
    return c((ahora - desde) / dura) if dura else 1.0


# ------------------------------------------------------------------ formas
def cont(x: float, y: float, w: float, h: float, r: float) -> QPainterPath:
    """Un rectángulo de esquinas continuas (no de compás); con el radio al máximo, una pastilla de verdad."""
    p = QPainterPath()
    if w <= 0 or h <= 0:
        return p
    r = max(0.0, min(r, w / 2, h / 2))
    u = tope((min(w, h) / 2 - r) / (r * .32 + .001))
    ll, q = r * (1 + .32 * u), r * (.4477 + (.34 - .4477) * u)
    p.moveTo(x + ll, y)
    p.lineTo(x + w - ll, y)
    p.cubicTo(x + w - q, y, x + w, y + q, x + w, y + ll)
    p.lineTo(x + w, y + h - ll)
    p.cubicTo(x + w, y + h - q, x + w - q, y + h, x + w - ll, y + h)
    p.lineTo(x + ll, y + h)
    p.cubicTo(x + q, y + h, x, y + h - q, x, y + h - ll)
    p.lineTo(x, y + ll)
    p.cubicTo(x, y + q, x + q, y, x + ll, y)
    p.closeSubpath()
    return p


def esquinas(x: float, y: float, w: float, h: float, izq: float, der: float) -> QPainterPath:
    """Un rectángulo con un radio a la izquierda y otro a la derecha (las tiras, pegadas unas a otras, son la foto)."""
    p = QPainterPath()
    if w <= 0 or h <= 0:
        return p
    a, b = min(izq, w / 2, h / 2), min(der, w / 2, h / 2)
    p.moveTo(x + a, y)
    p.lineTo(x + w - b, y)
    if b > 0:
        p.arcTo(x + w - 2 * b, y, 2 * b, 2 * b, 90, -90)
    p.lineTo(x + w, y + h - b)
    if b > 0:
        p.arcTo(x + w - 2 * b, y + h - 2 * b, 2 * b, 2 * b, 0, -90)
    p.lineTo(x + a, y + h)
    if a > 0:
        p.arcTo(x, y + h - 2 * a, 2 * a, 2 * a, 270, -90)
    p.lineTo(x, y + a)
    if a > 0:
        p.arcTo(x, y, 2 * a, 2 * a, 180, -90)
    p.closeSubpath()
    return p


_SOMBRAS: OrderedDict = OrderedDict()


def _mancha(w: int, h: int, r: float, m: int) -> QImage:
    """La sombra, a 1/8 de su tamaño: capas que crecen, cada una un poco más tenue (ampliada queda como desenfocada)."""
    im = QImage(w + 2 * m, h + 2 * m, QImage.Format.Format_ARGB32_Premultiplied)
    im.fill(0)
    q = QPainter(im)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    q.setPen(Qt.PenStyle.NoPen)
    n = 13
    for i in range(n):
        s = m * (0.96 - i * 1.7 / (n - 1))                  # de por fuera del borde a por dentro
        q.setBrush(QColor(20, 20, 30, max(1, round(255 * .26 * math.exp(-(s / (m * .40)) ** 2 / 2)))))
        q.drawRoundedRect(QRectF(m - s, m - s, w + 2 * s, h + 2 * s), max(1.0, r + s), max(1.0, r + s))
    q.end()
    return im


def sombra(p: QPainter, x: float, y: float, w: float, h: float, r: float, fuerza: float = .36, ancho: float = 62.0, baja: float = 26.0) -> None:
    """La sombra blanda bajo una pieza (se pinta antes que ella)."""
    if fuerza <= 0 or w < 8 or h < 8:
        return
    e = 8.0
    k = (max(1, round(w / e)), max(1, round(h / e)), round(r / e, 1), max(2, round(ancho / e)))
    im = _SOMBRAS.get(k)
    if im is None:
        im = _SOMBRAS[k] = _mancha(k[0], k[1], k[2], k[3])
        while len(_SOMBRAS) > 64:
            _SOMBRAS.popitem(last=False)
    else:
        _SOMBRAS.move_to_end(k)
    m = k[3] * e
    p.save()
    p.setOpacity(p.opacity() * min(1.0, fuerza))
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.drawImage(QRectF(x - m, y - m + baja, w + 2 * m, h + 2 * m), im)
    p.restore()


def pieza(p: QPainter, x: float, y: float, w: float, h: float, r: float, fuerza: float = .5) -> None:
    """Una pieza negra con su sombra."""
    if w <= 1 or h <= 1:
        return
    me = min(16.0, h * .12)
    sombra(p, x + me, y + me * .6, w - 2 * me, h - 2.1 * me, r, fuerza)
    p.fillPath(cont(x, y, w, h, r), QColor(NEGRO))


# ------------------------------------------------------------------ iconos de trazo (24 × 24)
IC = {
    "casa": "M4 11 L12 4 L20 11 M6 9.6 V19 Q6 20 7 20 H17 Q18 20 18 19 V9.6",
    "pasos": "M4 7 H12 M16 7 H20 M4 12 H8 M12 12 H20 M4 17 H13 M17 17 H20 M14 5 A2 2 0 1 0 14 9 A2 2 0 1 0 14 5 "
             "M10 10 A2 2 0 1 0 10 14 A2 2 0 1 0 10 10 M15 15 A2 2 0 1 0 15 19 A2 2 0 1 0 15 15",
    "prog": "M5 4 H9 Q10 4 10 5 V9 Q10 10 9 10 H5 Q4 10 4 9 V5 Q4 4 5 4 M15 4 H19 Q20 4 20 5 V9 Q20 10 19 10 H15 Q14 10 14 9 V5 Q14 4 15 4 "
            "M5 14 H9 Q10 14 10 15 V19 Q10 20 9 20 H5 Q4 20 4 19 V15 Q4 14 5 14 M15 14 H19 Q20 14 20 15 V19 Q20 20 19 20 H15 Q14 20 14 19 V15 Q14 14 15 14",
    # (1-ene-2027) un engranaje, como el de su título: el de antes, un círculo con rayitas, parecía un sol
    "ajustes": "M12 8.9 A3.1 3.1 0 1 0 12 15.1 A3.1 3.1 0 1 0 12 8.9 "
               "M10.34 5.05 L10.60 2.75 L13.40 2.75 L13.66 5.05 L15.74 5.91 L17.55 4.47 L19.53 6.45 L18.09 8.26 L18.95 10.34 L21.25 10.60 L21.25 1"
               "3.40 L18.95 13.66 L18.09 15.74 L19.53 17.55 L17.55 19.53 L15.74 18.09 L13.66 18.95 L13.40 21.25 L10.60 21.25 L10.34 18.95 L8.26 18"
               ".09 L6.45 19.53 L4.47 17.55 L5.91 15.74 L5.05 13.66 L2.75 13.40 L2.75 10.60 L5.05 10.34 L5.91 8.26 L4.47 6.45 L6.45 4.47 L8.26 5.9"
               "1 L10.34 5.05",
    "foto": "M5 5 H19 Q20 5 20 6 V18 Q20 19 19 19 H5 Q4 19 4 18 V6 Q4 5 5 5 M4.5 16 L9 11.5 L13 15.5 L15.5 13 L19.5 17 M15 8 A1.4 1.4 0 1 0 15 10.8 A1.4 1.4 0 1 0 15 8",
    "cor": "M12 19.5 C5 15 3.8 11 4.2 8.8 C4.8 5.4 9.6 4.4 12 8.2 C14.4 4.4 19.2 5.4 19.8 8.8 C20.2 11 19 15 12 19.5 Z",
    "coro": "M4 8 L8.2 12 L12 5.5 L15.8 12 L20 8 L18.4 18 H5.6 Z",
    "mover": "M12 4 V14 M7.8 10 L12 14.2 L16.2 10 M4.5 15 V18 Q4.5 19.5 6 19.5 H18 Q19.5 19.5 19.5 18 V15",
    "dxo": "M12 4 A8 8 0 1 0 12 20 A8 8 0 1 0 12 4 M12 4 L16 11 M18.9 8 H11 M18.9 16 L15 9 M12 20 L8 13 M5.1 16 H13 M5.1 8 L9 15",
    "sel": "M4.5 12.5 L9.5 17.5 L19.5 6.8",
    "ima": "M5 19 L15 9 M13.2 7.2 L16.8 10.8 M17 4 V7 M15.5 5.5 H18.5 M19.5 12 V14 M18.5 13 H20.5 M8.5 4.5 V6.5 M7.5 5.5 H9.5",
    "ret": "M4 8 V5.5 Q4 4 5.5 4 H8 M16 4 H18.5 Q20 4 20 5.5 V8 M20 16 V18.5 Q20 20 18.5 20 H16 M8 20 H5.5 Q4 20 4 18.5 V16 M9 10 V10.6 M15 10 V10.6 M8.8 14 Q12 17 15.2 14",
    "lum": "M4 17.5 H20 M7 17.5 A5 5 0 0 1 17 17.5 M12 6 V9 M5.2 9.6 L7.2 11.6 M18.8 9.6 L16.8 11.6",
    "cin": "M5 5 H19 Q20 5 20 6 V16 Q20 17 19 17 H5 Q4 17 4 16 V6 Q4 5 5 5 M10.4 8.4 L14.6 11 L10.4 13.6 Z M9 20 H15",
    "jpg": "M9.5 4 V9.5 H4 M14.5 20 V14.5 H20 M4 4 L9.5 9.5 M20 20 L14.5 14.5",
    "puente": "M3.5 16 H20.5 M3.5 16 V12.5 M20.5 16 V12.5 M3.5 12.5 Q12 3.5 20.5 12.5 M8 16 V9.4 M12 16 V8 M16 16 V9.4",
    "carp": "M4 18 V6.5 Q4 5.5 5 5.5 H9.5 L11.5 8 H19 Q20 8 20 9 V18 Q20 19 19 19 H5 Q4 19 4 18",
    "mas": "M12 5 V19 M5 12 H19", "equis": "M6 6 L18 18 M18 6 L6 18", "aviso": "M12 5 L20 18.6 H4 Z M12 10 V13.6 M12 16 V16.1",
    "cola": "M4 6.5 H20 M4 12 H12 M4 17.5 H12 M17.5 11.5 V18.5 M14 15 H21", "dos": "M5 8 H14 Q15 8 15 9 V19 Q15 20 14 20 H5 Q4 20 4 19 V9 Q4 8 5 8 M9 5 V4.5 Q9 4 9.5 4 H19 Q20 4 20 5 V14.5 Q20 15 19.5 15 H18.5",
    "partida": "M12 4 V20 M5 5 H19 Q20 5 20 6 V18 Q20 19 19 19 H5 Q4 19 4 18 V6 Q4 5 5 5", "copia": "M8 8 H18 Q19 8 19 9 V19 Q19 20 18 20 H8 Q7 20 7 19 V9 Q7 8 8 8 M16 5 Q16 4 15 4 H5 Q4 4 4 5 V15 Q4 16 5 16",
    "otra": "M19 12 A7 7 0 1 1 16.8 6.9 M17 3.6 V7.2 H13.4", "sube": "M12 19 V6 M6.6 11 L12 5.6 L17.4 11",
    "marca": "M5 6 H14.5 Q19 6 19 9.2 Q19 12 14.5 12 H9.5 Q5 12 5 14.8 Q5 18 9.5 18 H19",       # la S del logo
}
_TRAZOS: dict[str, QPainterPath] = {}


def _arco(p: QPainterPath, x0: float, y0: float, r: float, grande: bool, giro: bool, x: float, y: float) -> None:
    """El arco «A» de SVG (circular): de (x0, y0) a (x, y)."""
    dx, dy = (x0 - x) / 2, (y0 - y) / 2
    d2 = dx * dx + dy * dy
    if d2 == 0:
        return
    r = max(r, math.sqrt(d2))
    s = math.sqrt(max(0.0, (r * r - d2) / d2)) * (-1 if grande == giro else 1)
    cx, cy = s * dy + (x0 + x) / 2, -s * dx + (y0 + y) / 2
    a0, a1 = math.degrees(math.atan2(-(y0 - cy), x0 - cx)), math.degrees(math.atan2(-(y - cy), x - cx))
    barre = a1 - a0
    if giro and barre > 0:
        barre -= 360
    elif not giro and barre < 0:
        barre += 360
    p.arcTo(QRectF(cx - r, cy - r, 2 * r, 2 * r), a0, barre)


def trazo(nombre: str) -> QPainterPath:
    p = _TRAZOS.get(nombre)
    if p is not None:
        return p
    p = QPainterPath()
    x = y = 0.0
    for letra, resto in re.findall(r"([MLHVQCAZ])([^MLHVQCAZ]*)", IC[nombre]):
        n = [float(v) for v in re.findall(r"-?[\d.]+", resto)]
        if letra == "M":
            x, y = n
            p.moveTo(x, y)
        elif letra == "L":
            x, y = n
            p.lineTo(x, y)
        elif letra == "H":
            x = n[0]
            p.lineTo(x, y)
        elif letra == "V":
            y = n[0]
            p.lineTo(x, y)
        elif letra == "Q":
            p.quadTo(*n)
            x, y = n[2], n[3]
        elif letra == "C":
            p.cubicTo(*n)
            x, y = n[4], n[5]
        elif letra == "A":
            _arco(p, x, y, n[0], bool(n[3]), bool(n[4]), n[5], n[6])
            x, y = n[5], n[6]
        else:
            p.closeSubpath()
    _TRAZOS[nombre] = p
    return p


_LARGOS: dict[str, float] = {}


def largo(nombre: str) -> float:
    """Lo que mide su trazo más largo (para dibujarlo poco a poco)."""
    if nombre not in _LARGOS:
        m = 0.0
        for pol in trazo(nombre).toSubpathPolygons():
            ps = [pol.at(i) for i in range(pol.count())]
            m = max(m, sum(math.hypot(b.x() - a.x(), b.y() - a.y()) for a, b in zip(ps, ps[1:])))
        _LARGOS[nombre] = m
    return _LARGOS[nombre]


def icono(p: QPainter, nombre: str, x: float, y: float, z: float, col, grueso: float = 1.55, hasta: float = 1.0, giro: float = 0.0) -> None:
    """El icono centrado en (x, y), de `z` de lado. `hasta`: por dónde va, si se está dibujando solo. `giro`, en grados."""
    if hasta <= 0:
        return
    p.save()
    p.translate(x, y)
    if giro:
        p.rotate(giro)
    p.scale(z / 24, z / 24)
    p.translate(-12, -12)
    p.setBrush(Qt.BrushStyle.NoBrush)
    pluma = QPen(QColor(col), grueso, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    if hasta < 1:
        pluma.setDashPattern([max(.01, largo(nombre) * hasta / grueso), 9999.0])
    p.setPen(pluma)
    p.drawPath(trazo(nombre))
    p.restore()


def latido(t: float) -> float:
    """Cuánto crece algo que se acaba de pulsar, `t` segundos después: dos latidos que se apagan."""
    return 1.0 if t < 0 or t > .9 else 1 + .24 * math.exp(-4.6 * t) * abs(math.sin(math.tau * 1.7 * t))


def salto(t: float) -> float:
    """Lo que sube (0..1) algo que da un brinco y otro más corto."""
    return 0.0 if t < 0 or t > .62 else math.sin(math.pi * t / .36) if t < .36 else .36 * math.sin(math.pi * (t - .36) / .26)


# ------------------------------------------------------------------ letra
_FAMILIA: list[str] = []
_LETRAS: dict = {}


def familia() -> str:
    """La del video si está en el equipo; si no, la que lleva RawFlow (Inter)."""
    if not _FAMILIA:
        hay = set(QFontDatabase.families())
        _FAMILIA.append(next((f for f in ("Helvetica Neue", "Inter 18pt", "Inter", "SF Pro Display", "Segoe UI") if f in hay), ""))
    return _FAMILIA[0]


def letra(px: float, peso=QFont.Weight.Medium, junta: float = -.025) -> QFont:
    k = (round(px * 4), int(peso), junta)
    f = _LETRAS.get(k)
    if f is None:
        from rawflow.widgets import font
        f = font(max(1, round(px)), peso)
        if familia():
            f.setFamily(familia())
        f.setPixelSize(max(1, round(px)))
        f.setWeight(peso)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, junta * px)
        f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        try:                                      # cifras igual de anchas: al contar, el número no baila
            f.setFeature(QFont.Tag("tnum"), 1)
        except Exception:  # noqa: BLE001
            pass
        _LETRAS[k] = f
    return f


def ancho(s: str, px: float, peso=QFont.Weight.Medium) -> float:
    return QFontMetricsF(letra(px, peso)).horizontalAdvance(s)


def corta(s: str, px: float, w: float, peso=QFont.Weight.Medium) -> str:
    return QFontMetricsF(letra(px, peso)).elidedText(s, Qt.TextElideMode.ElideRight, w)


def tx(p: QPainter, s: str, x: float, y: float, px: float, col=BLANCO, al: str = "izq", peso=QFont.Weight.Medium, w: float = 0.0) -> float:
    """Texto con su línea de base en `y`. → lo que ocupa. `w`: como mucho eso (con «…»)."""
    if not s:
        return 0.0
    f = letra(px, peso)
    m = QFontMetricsF(f)
    if w and m.horizontalAdvance(s) > w:
        s = m.elidedText(s, Qt.TextElideMode.ElideRight, w)
    a = m.horizontalAdvance(s)
    p.setFont(f)
    p.setPen(QColor(col))
    p.drawText(QPointF(x - (a if al == "der" else a / 2 if al == "cen" else 0), y), s)
    return a


class Rueda:
    """Un número (o una hora) cuyas cifras ruedan al cambiar: la que se va sube y la nueva entra desde abajo. Si cambia muy seguido, solo cambia."""
    DURA = .42

    def __init__(self):
        self.txt, self.ant, self.t = "", "", -9.0

    def pon(self, txt: str, ahora: float, sin: bool = False) -> None:
        if txt == self.txt:
            return
        rapido = sin or not self.txt or ahora - self.t < .34 or T.reduce_motion()
        self.ant, self.txt, self.t = "" if rapido else self.txt, txt, ahora

    def vivo(self, ahora: float) -> bool:
        return bool(self.ant) and ahora - self.t < self.DURA + .12

    def pinta(self, p: QPainter, x: float, y: float, px: float, col=BLANCO, al: str = "izq", peso=QFont.Weight.Medium) -> float:
        ahora = time.monotonic()
        if not self.vivo(ahora):
            return tx(p, self.txt, x, y, px, col, al, peso)
        f = letra(px, peso)
        m = QFontMetricsF(f)
        a = m.horizontalAdvance(self.txt)
        x -= a if al == "der" else a / 2 if al == "cen" else 0
        n, o = self.txt, self.ant.rjust(len(self.txt))[-len(self.txt):]       # (se casan por la derecha: unidades con unidades)
        p.save()
        p.setClipRect(QRectF(x - 4, y - px * .84, a + 8, px * 1.1), Qt.ClipOperation.IntersectClip)
        p.setFont(f)
        p.setPen(QColor(col))
        op = p.opacity()
        for i, c in enumerate(n):
            xi = x + m.horizontalAdvance(n[:i])
            if c == o[i]:
                p.drawText(QPointF(xi, y), c)
                continue
            k = SUAVE((ahora - self.t - .025 * (len(n) - 1 - i)) / self.DURA)
            p.setOpacity(op * k)
            p.drawText(QPointF(xi, y + px * .8 * (1 - k)), c)
            p.setOpacity(op * (1 - k))
            p.drawText(QPointF(xi, y - px * .8 * k), o[i])
            p.setOpacity(op)
        p.restore()
        return a


class Aparte:
    """`with Aparte(p, alfa):` lo de dentro, con esa opacidad (y con el pincel como estaba al salir)."""

    def __init__(self, p: QPainter, a: float):
        self.p, self.a = p, tope(a)

    def __enter__(self):
        self.p.save()
        self.p.setOpacity(self.p.opacity() * self.a)
        return self

    def __exit__(self, *_):
        self.p.restore()


def reloj(seg: float) -> str:
    """«47 min», «7 h 18 min»."""
    m = max(0, round((seg or 0) / 60))
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


# ------------------------------------------------------------------ fotos
# lo que le ha pasado ya a la foto tras cada paso: (gris, contraste, luz, color)
ESTADOS = ((1, .62, .84, 1), (1, .76, .92, 1), (1, .92, .96, 1), (0, .94, 1, .8), (0, .97, 1.02, .96), (0, 1.06, 1.05, 1.2),
           (0, 1.06, 1.05, 1.2), (0, 1.06, 1.05, 1.2))
GRIS = (1, 1, 1, 1)
TAL_CUAL = (0, 1, 1, 1)
_GRANO: list[QImage] = []


def grano(i: int = 0) -> QImage:
    """El ruido de un RAW sin revelar (cuatro, para que baile)."""
    if not _GRANO:
        import random
        for s in range(4):
            r = random.Random(s + 1)
            n = 256 * 256
            a, b = r.randbytes(n), r.randbytes(n)
            datos = bytes((x + y) >> 1 for x, y in zip(a, b))
            _GRANO.append(QImage(datos, 256, 256, 256, QImage.Format.Format_Grayscale8).convertToFormat(QImage.Format.Format_RGB32))
    return _GRANO[i % 4]


def revela(im: QImage, e, con_grano: float = 0.0, i: int = 0) -> QImage:
    """La foto en uno de sus estados. Solo mezclas de Qt: unos milisegundos por foto, sin nada más instalado."""
    gris, contraste, luz, col = e
    if (gris, contraste, luz, col) == TAL_CUAL and not con_grano:
        return im
    f = QImage.Format.Format_RGB32
    d = im.devicePixelRatio()
    out = im.convertToFormat(QImage.Format.Format_Grayscale8).convertToFormat(f) if gris >= 1 else im.convertToFormat(f)
    out.setDevicePixelRatio(1)
    r = out.rect()
    p = QPainter(out)
    if gris < 1 and col < 1:                              # menos color: algo de gris por encima
        p.setOpacity(1 - col)
        g = im.convertToFormat(QImage.Format.Format_Grayscale8)
        g.setDevicePixelRatio(1)
        p.drawImage(0, 0, g)
        p.setOpacity(1)
    elif gris < 1 and col > 1:                            # más: la foto sobre sí misma, en luz suave
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SoftLight)
        p.setOpacity(min(1.0, (col - 1) * 1.7))
        s = QImage(im)
        s.setDevicePixelRatio(1)
        p.drawImage(0, 0, s)
        p.setOpacity(1)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    if contraste < 1:
        p.fillRect(r, QColor(128, 128, 128, round(255 * (1 - contraste))))
    if luz < 1:
        p.fillRect(r, QColor(0, 0, 0, round(255 * (1 - luz))))
    elif luz > 1:
        p.fillRect(r, QColor(255, 255, 255, round(255 * (luz - 1) * .6)))
    if con_grano:
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Overlay)
        p.setOpacity(con_grano)
        p.fillRect(r, QBrush(grano(i)))
    p.end()
    out.setDevicePixelRatio(d)
    return out


_DETECTOR: list = []
_TURNO = threading.Lock()


def busca_cara(im: QImage, todas: list | None = None) -> tuple | None:
    """(x, y, ancho, x de la mayor) del centro de las caras que importan, de 0 a 1; None si no hay o si este equipo no trae OpenCV. Unos 10 ms, en
    procesador; se llama desde el hilo que lee las fotos. `todas`: ahí deja cada una (x, y, ancho, alto)."""
    try:
        import cv2
        import numpy as np
        q = im.scaled(480, 480, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_BGR888)
        w, h = q.width(), q.height()
        a = np.frombuffer(q.constBits(), np.uint8).reshape(h, q.bytesPerLine())[:, :w * 3].reshape(h, w, 3)
        with _TURNO:                              # (el suyo, no el de Boda o XV: puede estar mirando la memoria a la vez)
            if not _DETECTOR:
                from rawflow.seleccion_win import YUNET, _models_dir
                modelo = np.frombuffer((_models_dir() / YUNET).read_bytes(), dtype=np.uint8)
                _DETECTOR.append(cv2.FaceDetectorYN.create("onnx", modelo, np.empty(0, np.uint8), (320, 320), .7, .3, 5000))
            _DETECTOR[0].setInputSize((w, h))
            _, caras = _DETECTOR[0].detect(np.ascontiguousarray(a))
        if caras is None or not len(caras):
            return None
        tam = max(float(c[2]) for c in caras)
        ls = [c for c in caras if c[2] >= tam * .5]
        x0, x1 = min(float(c[0]) for c in ls), max(float(c[0] + c[2]) for c in ls)
        y0, y1 = min(float(c[1]) for c in ls), max(float(c[1] + c[3]) for c in ls)
        may = max(ls, key=lambda c: float(c[2]))
        if todas is not None:
            todas += [(float(c[0]) / w, float(c[1]) / h, float(c[2]) / w, float(c[3]) / h) for c in ls]
        return tope((x0 + x1) / 2 / w), tope((y0 + y1) / 2 / h), tope((x1 - x0) / w), tope(float(may[0] + may[2] / 2) / w)
    except Exception:  # noqa: BLE001  (sin OpenCV o sin su modelo: por el centro, como siempre)
        return None


class Cara:
    """Una foto y sus recortes ya hechos (cada tamaño y cada estado, una vez). `cara`: dónde están las caras (busca_cara)."""

    def __init__(self, im: QImage, clave=None, cara: tuple | None = None, caras=()):
        self.im, self.clave, self.cara, self.caras = im, clave, cara, tuple(caras)
        self._pix: OrderedDict = OrderedDict()
        self._hechas: dict = {}                    # (prepara) ya recortadas y reveladas, a falta de pasarlas a la pantalla

    previa = None                                  # la misma foto antes del paso que la hizo (Retouch4me, Luminar)
    cerca = None                                   # un trozo con todo su detalle (QImage), leído en el hilo de las fotos

    def de_cerca(self) -> QPixmap | None:
        if isinstance(self.cerca, QImage):
            self.cerca = None if self.cerca.isNull() else QPixmap.fromImage(self.cerca)
        return self.cerca


    def recorte(self, w: float, h: float) -> tuple[float, float, float, float]:
        """El trozo de la foto (x, y, ancho, alto) que llena w × h: con las caras dentro y algo por encima del centro."""
        iw, ih = self.im.width(), self.im.height()
        z = max(w / iw, h / ih)
        sw, sh = w / z, h / z
        if self.cara is None:
            return (iw - sw) / 2, (ih - sh) * .38, sw, sh
        return tope(self.cara[0] * iw - sw / 2, 0, iw - sw), tope(self.cara[1] * ih - sh * .4, 0, ih - sh), sw, sh

    def donde(self, w: float, h: float, tira: float = 1.0) -> tuple[float, float]:
        """Dónde caen las caras dentro de ese recorte, de 0 a 1 (sin caras: algo por encima del centro). `tira`: qué parte de su ancho se va a
        ver; si no caben todas, la mayor (y no el hueco entre las dos)."""
        if self.cara is None:
            return .5, .4
        x, y, sw, sh = self.recorte(w, h)
        fx = self.cara[0] if len(self.cara) < 4 or self.cara[2] * self.im.width() <= tira * sw * .9 else self.cara[3]
        return tope((fx * self.im.width() - x) / sw), tope((self.cara[1] * self.im.height() - y) / sh)

    @property
    def tumbada(self) -> bool:
        return self.im.width() >= self.im.height()

    @staticmethod
    def _de(w, h, e, dpr, con_grano, i) -> tuple:
        return max(2, round(w * dpr)), max(2, round(h * dpr)), e, round(con_grano, 2), i

    def _revelada(self, k: tuple) -> QImage:
        an, al, e, con_grano, i = k
        x, y, sw, sh = self.recorte(an, al)
        tr = self.im.copy(round(x), round(y), max(1, round(sw)), max(1, round(sh)))
        tr = tr.scaled(an, al, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        return revela(tr, e, con_grano, i)

    def prepara(self, w: float, h: float, e=TAL_CUAL, dpr: float = 1.0, con_grano: float = 0.0, i: int = 0) -> None:
        """(en el hilo que la lee) Lo que cuesta de `pix`, por adelantado: hacerlo al pintarla paraba la animación 188 ms (medido, 26-dic-2026)."""
        k = self._de(w, h, e, dpr, con_grano, i)
        if k not in self._pix and k not in self._hechas:
            self._hechas[k] = self._revelada(k)

    def pix(self, w: float, h: float, e=TAL_CUAL, dpr: float = 1.0, con_grano: float = 0.0, i: int = 0) -> QPixmap:
        """Llena w × h (en píxeles de pantalla), recortando; algo por encima del centro, donde suelen estar las caras."""
        k = self._de(w, h, e, dpr, con_grano, i)
        pm = self._pix.get(k)
        if pm is None:
            hecha = self._hechas.pop(k, None)
            pm = QPixmap.fromImage(hecha if hecha is not None else self._revelada(k))
            self._pix[k] = pm
            while len(self._pix) > 26:
                self._pix.popitem(last=False)
        else:
            self._pix.move_to_end(k)
        return pm


HILOS = ("isla-", "foto", "rawflow-foto", "rawflow-miniatura", "rawflow-fondo", "miniaturas-memoria", "mosaico-final")      # los que leen y recortan fotos para enseñarlas


def leyendo() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name.startswith(HILOS) and t is not threading.current_thread()]


def espera_a_los_hilos(s: float = 4.0) -> bool:
    """Al salir: que acaben la foto que tienen entre manos. (1-ene-2027: cerrando RawFlow justo al acabar la Selección suelta, el suyo seguía leyendo mientras Qt se
    desmontaba, y se caía.) ¿Acabaron todos?"""
    fin = time.monotonic() + s
    for t in leyendo():
        t.join(max(0.0, fin - time.monotonic()))
    return not leyendo()


def misma_foto(a: Cara, b: Cara) -> bool:
    """¿Son la misma foto, con otro nombre o un paso más hecha? (se parecen las dos en pequeño y en gris, sin contar la luz)"""
    if a.tumbada != b.tumbada:
        return False

    def huella(c: Cara) -> list:
        h = getattr(c, "_huella", None)
        if h is None:
            q = c.im.scaled(24, 16, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_Grayscale8)
            v = [bytes(q.constScanLine(y))[x] for y in range(16) for x in range(24)]
            m = sum(v) / len(v)
            d = math.sqrt(sum((x - m) ** 2 for x in v)) or 1.0
            h = c._huella = [(x - m) / d for x in v]
        return h
    return sum(x * y for x, y in zip(huella(a), huella(b))) > .6           # (medido con una boda: la misma, .75 a .97; otra, .15)


def pinta(p: QPainter, forma: QPainterPath, pm: QPixmap, x: float, y: float, w: float, h: float) -> None:
    """`pm`, estirada a ese rectángulo, dentro de `forma` (como relleno: así sus bordes salen lisos, no a escalones)."""
    if pm.isNull() or w <= 0 or h <= 0:
        return
    b = QBrush(pm)
    d = pm.devicePixelRatio()
    b.setTransform(QTransform().translate(x, y).scale(w / (pm.width() / d), h / (pm.height() / d)))
    p.fillPath(forma, b)


def giro_exif(cabeza: bytes) -> int:
    """La orientación (1-8) que dice la cabecera de un RAW o un JPEG: 1 = tal cual."""
    for firma, orden in ((b"II*\x00", "little"), (b"MM\x00*", "big")):
        i = cabeza.find(firma)
        while 0 <= i < len(cabeza) - 16:
            dir0 = i + int.from_bytes(cabeza[i + 4:i + 8], orden)
            n = int.from_bytes(cabeza[dir0:dir0 + 2], orden)
            if 0 < n < 200:
                for k in range(n):
                    e = dir0 + 2 + 12 * k
                    if int.from_bytes(cabeza[e:e + 2], orden) == 0x0112:
                        v = int.from_bytes(cabeza[e + 8:e + 10], orden)
                        return v if 1 <= v <= 8 else 1
                return 1
            i = cabeza.find(firma, i + 4)
    return 1


def cara_de(ruta, lado: int = 1500) -> Cara | None:
    """La foto, lista para enseñarla: derecha, en pequeño y sabiendo dónde están las caras. (En otro hilo.)"""
    im = abre(ruta, lado)
    if im is None:
        return None
    todas: list = []
    cara = busca_cara(im, todas)
    return Cara(im, str(ruta), cara, todas)


def reducida(datos: bytes, lado: int) -> QImage | None:
    """Un JPEG en memoria, decodificado ya en pequeño y sin su giro. (26-dic-2026) La vista previa de un DNG de DxO son 24 megapíxeles: abrirla
    entera tenía el programa parado 204 ms —medido— y la animación daba un salto con cada foto."""
    from PySide6.QtCore import QBuffer, QByteArray
    from PySide6.QtGui import QImageReader
    ba = QByteArray(datos)
    buf = QBuffer(ba)
    buf.open(QBuffer.OpenModeFlag.ReadOnly)
    r = QImageReader(buf)
    sz = r.size()                                  # (solo lee la cabecera)
    largo = max(sz.width(), sz.height()) if sz.isValid() else 0
    if largo <= 0:
        return None
    try:
        import cv2
        import numpy as np
        f = next((q for q in (8, 4, 2) if largo / q >= lado), 1)
        como = {8: cv2.IMREAD_REDUCED_COLOR_8, 4: cv2.IMREAD_REDUCED_COLOR_4, 2: cv2.IMREAD_REDUCED_COLOR_2, 1: cv2.IMREAD_COLOR}[f]
        a = cv2.imdecode(np.frombuffer(datos, np.uint8), como | cv2.IMREAD_IGNORE_ORIENTATION)
        h, w = a.shape[:2]
        s = lado / max(w, h)
        if s < 1:
            a = cv2.resize(a, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA)
        a = np.ascontiguousarray(a)
        h, w = a.shape[:2]
        return QImage(a.data, w, h, w * 3, QImage.Format.Format_BGR888).copy()
    except Exception:  # noqa: BLE001  (sin OpenCV, el Mac: Qt también sabe leerla ya reducida)
        pass
    if largo > lado:
        r.setScaledSize(sz.scaled(lado, lado, Qt.AspectRatioMode.KeepAspectRatio))
    im = r.read()
    return None if im.isNull() else im


def trozo(ruta, x: float, y: float, w: float, h: float, ancho: int) -> QImage | None:
    """El trozo (x, y, w, h; de 0 a 1) de un JPEG, a unos `ancho` píxeles, sin abrir la foto entera en grande. (En otro hilo.)"""
    from PySide6.QtCore import QRect, QSize
    from rawflow.widgets import lector
    try:
        r, vivo = lector(ruta)
    except OSError:
        return None
    r.setAutoTransform(True)
    sz = r.size()
    if not sz.isValid():
        return None
    if r.transformation().value & 4:                          # (girada 90°: el tamaño de la cabecera va sin girar)
        sz = QSize(sz.height(), sz.width())
    try:
        import cv2
        import numpy as np
        f = next((q for q in (8, 4, 2) if sz.width() * w / q >= ancho), 1)
        como = {8: cv2.IMREAD_REDUCED_COLOR_8, 4: cv2.IMREAD_REDUCED_COLOR_4, 2: cv2.IMREAD_REDUCED_COLOR_2, 1: cv2.IMREAD_COLOR}[f]
        a = cv2.imdecode(np.frombuffer(vivo[0], dtype=np.uint8), como)
        H, W = a.shape[:2]
        a = np.ascontiguousarray(a[round(y * H):max(round(y * H) + 1, round((y + h) * H)), round(x * W):max(round(x * W) + 1, round((x + w) * W))])
        im = QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 3, QImage.Format.Format_BGR888).copy()
    except Exception:  # noqa: BLE001  (sin OpenCV, el Mac)
        im = abre(ruta, round(min(max(sz.width(), sz.height()), max(sz.width(), sz.height()) * ancho / max(1.0, sz.width() * w))))
        if im is None:
            return None
        im = im.copy(QRect(round(x * im.width()), round(y * im.height()), max(1, round(w * im.width())), max(1, round(h * im.height()))))
    return im if im.width() <= ancho else im.scaledToWidth(ancho, Qt.TransformationMode.SmoothTransformation)


def abre(ruta, lado: int = 1500) -> QImage | None:
    """Una foto del evento, derecha y en pequeño: un RAW por su vista previa; un JPEG, tal cual. (En otro hilo.)"""
    from pathlib import Path
    ruta = Path(ruta)
    try:
        if ruta.suffix.lower() in (".jpg", ".jpeg", ".png", ".tif", ".tiff"):
            from rawflow.ux_dialogos import load_scaled
            return load_scaled(ruta, lado)
        im = None
        if ruta.suffix.lower() == ".dng":
            from rawflow import nivelar
            datos = nivelar._preview_bytes(ruta)
            im = reducida(datos, lado) if datos else None
        if im is None:
            from rawflow.ux import raw_thumb
            im = raw_thumb(str(ruta), lado)
        if im is None or im.isNull():
            return None
        from rawflow import core
        with open(ruta, "rb", opener=core.sin_estorbar) as f:
            g = giro_exif(f.read(96 * 1024))
        if g in (3, 6, 8):
            im = im.transformed(QTransform().rotate({3: 180, 6: 90, 8: 270}[g]))
        return im
    except Exception:  # noqa: BLE001  (una foto que no se deja leer: la siguiente)
        return None


def de_muestra(n: int = 8) -> list[Cara]:
    """Sin fotos tuyas a mano (Pasos y Programas, sin memoria): las bodas del muro, que ya vienen con RawFlow."""
    from pathlib import Path
    out, d = [], Path(__file__).resolve().parents[1] / "fondo"
    for k in ("37", "38", "30", "20", "25", "40", "32", "03")[:n]:
        im = QImage(str(d / f"{k}.jpg"))
        if not im.isNull():
            out.append(Cara(im, str(d / f"{k}.jpg")))
    return out


def fondo(w: int, h: int) -> QPixmap:
    pm = QPixmap(max(1, w), max(1, h))
    q = QPainter(pm)
    g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0, QColor(FONDO_A))
    g.setColorAt(1, QColor(FONDO_B))
    q.fillRect(0, 0, w, h, g)
    q.end()
    return pm


def llave(p: QPainter, x: float, y: float, k: float, z: float = 1.0) -> None:
    """El interruptor: 0 apagado, 1 encendido."""
    w, h = 62 * z, 36 * z
    b = QPainterPath()
    b.addRoundedRect(QRectF(x, y, w, h), h / 2, h / 2)
    p.fillPath(b, color(G2, BLANCO, k))
    c = QPainterPath()
    r = h / 2 - 5 * z
    c.addEllipse(QPointF(x + h / 2 + (w - h) * k, y + h / 2), r, r)
    p.fillPath(c, color(G1, NEGRO, k))


def redondo(p: QPainter, x: float, y: float, r: float, col) -> None:
    c = QPainterPath()
    c.addEllipse(QPointF(x, y), r, r)
    p.fillPath(c, QColor(col))


def barra(p: QPainter, x: float, y: float, w: float, h: float, col) -> None:
    if w <= 0 or h <= 0:
        return
    b = QPainterPath()
    b.addRoundedRect(QRectF(x, y, w, h), min(w, h) / 2, min(w, h) / 2)
    p.fillPath(b, QColor(col))


def a_los_lados(finales) -> list:
    """Las que acompañan a la grande al terminar: tantas a un lado como al otro (con 2 finales, una sola a la izquierda quedaba coja)."""
    n = min(6, len(finales) - 1) // 2 * 2
    return list(finales[1:1 + n]) if n > 0 else []


# ------------------------------------------------------------------ el icono de un aviso corto, que se dibuja solo
class Firma(QWidget):
    """El icono de un aviso: el aro da la vuelta y dentro se firma el ✓ (o la !). `tono`: ok, warn, error, info."""
    DURA = 720

    def __init__(self, tono: str, col, lado: int = 20, padre: QWidget | None = None):
        super().__init__(padre)
        self.tono, self.col, self.u = tono, QColor(col), 0.0
        self.setFixedSize(lado, lado)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.a = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=self.DURA)
        self.a.valueChanged.connect(self._va)
        if T.reduce_motion():
            self.u = 1.0
        else:
            self.a.start()

    def _va(self, v) -> None:
        self.u = float(v)
        self.update()

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.width() / 24, self.height() / 24)
        aro, dentro = IGUAL(tope(self.u / .6)), IGUAL(tope((self.u - .4) / .6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(self.col, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if aro > 0:
            p.drawArc(QRectF(2, 2, 20, 20), 90 * 16, -round(360 * 16 * aro))
        if dentro > 0:
            if self.tono == "ok":
                c = QPainterPath(QPointF(7.6, 12.4))
                c.lineTo(10.8, 15.6)
                c.lineTo(16.6, 8.9)
                pen = p.pen()
                pen.setDashPattern([max(.01, 13.4 * dentro / 2), 99.0])
                p.setPen(pen)
                p.drawPath(c)
            else:                                  # (la «i» es la «!» del revés)
                if self.tono == "info":
                    p.translate(12, 12)
                    p.rotate(180)
                    p.translate(-12, -12)
                p.drawLine(QPointF(12, 6.9), QPointF(12, 6.9 + 5.9 * dentro))
                if dentro > .8:
                    p.drawPoint(QPointF(12, 16.6))
        p.end()


# ------------------------------------------------------------------ el calendario de la fecha
class Mes(QCalendarWidget):
    """El de Qt, con el día elegido en un círculo blanco, hoy con un punto, y los que no se pueden, apagados."""

    def paintCell(self, p: QPainter, r, fecha) -> None:  # noqa: N802
        p.save()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        p.fillRect(r.adjusted(-1, -1, 1, 1), QColor(NEGRO))        # (un pelo más: al 150 % asomaba la raya blanca del elegido)
        c = QPointF(r.center().x() + .5, r.center().y() + .5)
        elegido = fecha == self.selectedDate()
        fuera = fecha.month() != self.monthShown() or fecha > self.maximumDate()
        if elegido:
            redondo(p, c.x(), c.y(), min(r.width(), r.height()) / 2 - 1, BLANCO)
        tx(p, str(fecha.day()), c.x(), c.y() + 5, 14, NEGRO if elegido else "#4C4C52" if fuera else BLANCO, al="cen")
        if fecha == QDate.currentDate() and not elegido:
            redondo(p, c.x(), c.y() + 13, 1.8, BLANCO)
        p.restore()


# ------------------------------------------------------------------ elegir la interfaz (⚙ › General)
class DosInterfaces(QWidget):
    """Las dos, cada una con su dibujo y su nombre: se pulsa la que se quiere y la marca se desliza hasta ella."""
    elegida = Signal(str)
    CUALES = (("nueva", "Nueva"), ("antigua", "Antigua"))
    A = 92.0                                      # lo que mide cada una

    def __init__(self, ahora: str, parent=None):
        super().__init__(parent)
        self.cual, self.sobre = ahora, ""
        self.setFixedSize(round(2 * self.A) + 6, 38)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName("Interfaz")
        self.setAccessibleDescription(ahora)
        self.marca = V(0.0 if ahora == "nueva" else 1.0)
        self._t = QTimer(self, interval=16, timeout=self._tic)

    def _tic(self) -> None:
        if not self.marca.vivo(time.monotonic()):
            self._t.stop()
        self.update()

    def pon(self, cual: str) -> None:
        self.cual = cual
        self.setAccessibleDescription(cual)
        self.marca.ir(0.0 if cual == "nueva" else 1.0, .4)
        self._t.start()

    def _en(self, pos) -> str:
        return self.CUALES[0 if pos.x() < self.width() / 2 else 1][0] if self.rect().contains(pos.toPoint()) else ""

    def mouseMoveEvent(self, e):  # noqa: N802
        c = self._en(e.position())
        if c != self.sobre:
            self.sobre = c
            self.update()

    def leaveEvent(self, e):  # noqa: N802
        self.sobre = ""
        self.update()
        super().leaveEvent(e)

    def _elige(self, c: str) -> None:
        if c and c != self.cual:
            self.pon(c)
            self.elegida.emit(c)

    def mousePressEvent(self, e):  # noqa: N802
        e.accept()                                 # (si no, el «soltar» se lo lleva la fila)

    def mouseReleaseEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._elige(self._en(e.position()))

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._elige("antigua" if self.cual == "nueva" else "nueva")
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        w, h = float(self.width()), float(self.height())
        p.fillPath(cont(0, 0, w, h, h / 2), QColor(T.SURFACE_2))
        k = self.marca.en(time.monotonic())
        p.fillPath(cont(3 + k * self.A, 3, self.A, h - 6, (h - 6) / 2), QColor(T.ACCENT))
        if self.hasFocus():
            p.setPen(QPen(QColor(T.MUTED), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(cont(1, 1, w - 2, h - 2, h / 2))
        for i, (c, nombre) in enumerate(self.CUALES):
            x, y, cerca = 3 + i * self.A + 13, h / 2 - 8, tope(1 - abs(k - i))
            f = cont(x, y, 21, 16, 4.5)
            p.fillPath(f, QColor("#E9E9ED" if c == "nueva" else "#15171C"))
            if c == "nueva":                       # (sobre la marca blanca, un filo para que se distinga)
                p.setPen(QPen(color(T.SURFACE_2, "#8E8E96", cerca), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(f)
                p.fillPath(cont(x + 6, y + 2.5, 9, 6, 1.5), QColor("#9C9CA6"))
            p.fillPath(cont(x + 4.5, y + 9.5, 12, 4, 2), QColor(NEGRO if c == "nueva" else "#D7FF4F"))
            tx(p, nombre, x + 28, h / 2 + 4.6, 12.6, color(T.TEXT if c == self.sobre else T.MUTED, T.ACCENT_INK, cerca), peso=QFont.Weight.DemiBold)
        p.end()
