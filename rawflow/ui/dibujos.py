"""(25-dic-2026, el usuario: «sigue puliendo más y mejora todas secciones y pestañas, menos texto y más motions») Lo que en Ajustes se
explicaba con un párrafo, dicho con un dibujo que se mueve.

  · DIBUJOS     un dibujo por opción (28 px a 96 px, solo QPainter). Empieza y acaba en la misma postura, así que se puede tocar una vez,
                repetir mientras el ratón está encima y parar sin que nada salte.
  · Dibujo      el dibujo en su recuadro: gris si la opción está apagada, con lima si está encendida
  · Fila        una fila de Ajustes: al pasar el ratón (o al llegar con el tabulador) su dibujo se mueve y `Explica` cuenta qué hace
  · Explica     el rincón de la barra de pestañas: la escena en grande y una frase, solo de lo que se está mirando
  · Camino      la línea que une los 8 pasos; un paso apagado se rodea y la luz pasa de largo
  · Tiempo      lo que tarda un paso, como una barra en su sitio de la noche: las ocho bajan en escalera
  · Rodillo     una cifra que cambia rodando, carácter a carácter · Descifra: la huella del equipo, que se resuelve de izquierda a derecha
  · Loseta      un botón grande con su dibujo (Soporte) · BotonAbre: solo su dibujo, y su nombre al acercarse (Programas)
  · Engrane     el de la cabecera, que gira hacia donde va la pestaña · Tecla: un atajo, que se hunde al mirarlo
  · Insignia    cómo está un programa, en la esquina de su icono
  · Columnas    dos columnas de tarjetas, o una si no caben
  · Escenario   una escena grande que se repite (el recorrido), con sus Puntos · Teclas: una fila de atajos en vez de instrucciones
  · Entrada     la página que llega: sus piezas suben (o bajan) una tras otra, según hacia dónde fue la pestaña
  · Disco       el disco de destino: lo ocupado, lo que ocupará el evento y lo que queda

Todo va con el reloj, se queda quieto si no se ve y, con «Reducir movimiento», llega de golpe a su sitio.
"""
from __future__ import annotations

import hashlib
import math
import random
import time

from PySide6.QtCore import QCoreApplication, QEvent, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from rawflow import anim
from rawflow import theme as T
from rawflow.piezas import _sale, _Vivo
from rawflow.widgets import font, mix

TAU = math.tau


def _tramo(t: float, a: float, b: float) -> float:
    """0→1 entre `a` y `b`, arrancando y frenando suave."""
    return anim.smooth((t - a) / (b - a))


def _va_y_viene(t: float) -> float:
    """0 → 1 → 0 en una vuelta, sin esquinas: la postura de reposo es la de los dos extremos."""
    return 0.5 - 0.5 * math.cos(TAU * t)


def _otra_vez(t: float, a: float, b: float) -> float:
    """Lo que en reposo está lleno: se vacía deprisa (sin saltar) y vuelve a llenarse entre `a` y `b`."""
    return 1 - anim.smooth(t / 0.16) if t < 0.16 else _tramo(t, max(a, 0.16), b)


# ------------------------------------------------------------------------------------------------------------------ el lápiz
class _Lapiz:
    """Dibuja de -1 a 1 alrededor de (cx, cy). `c`: el trazo; `d`: el acento."""

    def __init__(self, p: QPainter, cx: float, cy: float, lado: float, c: QColor, d: QColor):
        self.p, self.cx, self.cy, self.s, self.c, self.d = p, cx, cy, lado / 2, QColor(c), QColor(d)
        self.w = max(1.25, min(lado * 0.062, 2.2 + lado * 0.018))      # (en grande, el trazo no engorda igual)

    def pt(self, x: float, y: float) -> QPointF:
        return QPointF(self.cx + x * self.s, self.cy + y * self.s)

    def _usa(self, col, relleno, a: float, w: float) -> None:
        q = QColor(col if col is not None else self.c)
        q.setAlphaF(max(0.0, min(1.0, q.alphaF() * a)))
        self.p.setPen(Qt.PenStyle.NoPen if w == 0 else QPen(q, self.w * w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                                                          Qt.PenJoinStyle.RoundJoin))
        if relleno is None:
            self.p.setBrush(Qt.BrushStyle.NoBrush)
        else:
            f = QColor(q)
            f.setAlphaF(max(0.0, min(1.0, relleno * a)))
            self.p.setBrush(f)

    def lin(self, x0, y0, x1, y1, col=None, a=1.0, w=1.0) -> None:
        self._usa(col, None, a, w)
        self.p.drawLine(self.pt(x0, y0), self.pt(x1, y1))

    def rec(self, x, y, an, al, r=0.14, col=None, relleno=None, a=1.0, w=1.0) -> None:
        """(x, y) = su centro."""
        self._usa(col, relleno, a, w)
        q = self.pt(x - an / 2, y - al / 2)
        self.p.drawRoundedRect(QRectF(q.x(), q.y(), an * self.s, al * self.s), r * self.s, r * self.s)

    def cir(self, x, y, r, col=None, relleno=None, a=1.0, w=1.0) -> None:
        self._usa(col, relleno, a, w)
        self.p.drawEllipse(self.pt(x, y), r * self.s, r * self.s)

    def pun(self, x, y, r, col=None, a=1.0) -> None:
        """Un punto lleno, sin borde."""
        self.cir(x, y, r, col, 1.0, a, 0)

    def arc(self, x, y, r, de, cuanto, col=None, a=1.0, w=1.0) -> None:
        self._usa(col, None, a, w)
        q = self.pt(x - r, y - r)
        self.p.drawArc(QRectF(q.x(), q.y(), 2 * r * self.s, 2 * r * self.s), round(de * 16), round(cuanto * 16))

    def pol(self, puntos, cerrado=False, col=None, relleno=None, a=1.0, w=1.0) -> None:
        self._usa(col, relleno, a, w)
        c = QPainterPath(self.pt(*puntos[0]))
        for q in puntos[1:]:
            c.lineTo(self.pt(*q))
        if cerrado:
            c.closeSubpath()
        self.p.drawPath(c)

    def est(self, x, y, r, col=None, a=1.0) -> None:
        """Un destello de cuatro puntas."""
        if r <= 0.02:
            return
        self._usa(col if col is not None else self.d, 1.0, a, 0)
        c = QPainterPath(self.pt(x, y - r))
        for ax, ay in ((r, 0), (0, r), (-r, 0), (0, -r)):
            c.quadTo(self.pt(x, y), self.pt(x + ax, y + ay))
        self.p.drawPath(c)

    def visto(self, x, y, r, k=1.0, col=None, w=1.0) -> None:
        """Un ✓ que se escribe (k de 0 a 1)."""
        a, b, c = (x - r, y + 0.05 * r), (x - 0.25 * r, y + 0.72 * r), (x + r, y - 0.68 * r)
        if k <= 0.01:
            return
        u = min(1.0, k / 0.38)
        pts = [a, (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u)]
        if k > 0.38:
            v = (k - 0.38) / 0.62
            pts.append((b[0] + (c[0] - b[0]) * v, b[1] + (c[1] - b[1]) * v))
        self.pol(pts, col=col if col is not None else self.d, w=w)

    def giro(self, x, y, grados, k=1.0):
        """Con `with`: lo que se dibuja dentro gira (y crece) alrededor de (x, y)."""
        return _Giro(self, x, y, grados, k)


class _Giro:
    def __init__(self, L: _Lapiz, x, y, grados, k):
        self.L, self.a = L, (x, y, grados, k)

    def __enter__(self):
        x, y, g, k = self.a
        q = self.L.pt(x, y)
        self.L.p.save()
        self.L.p.translate(q)
        self.L.p.rotate(g)
        self.L.p.scale(k, k)
        self.L.p.translate(-q)

    def __exit__(self, *_):
        self.L.p.restore()


# ------------------------------------------------------------------------------------------------------------------ los dibujos
# Cada uno: f(L, t, v). `t` va de 0 a 1 y vuelve a empezar; en 0 (y en 1) está la postura de reposo. `v`: el valor de su opción, si importa.
def _editor(L, t, v):
    x = 0.62 * math.sin(TAU * t)
    L.rec(-0.86 + (x + 0.86) / 2, 0, x + 0.86, 1.3, 0.06, L.d, 0.34, w=0)
    L.rec(0, 0, 1.72, 1.3, 0.2)
    L.lin(x, -0.86, x, 0.86, L.d)
    L.pun(x, 0, 0.15, L.d)


def _ajustar(L, t, v):
    for y, x0, f in ((-0.56, -0.3, 0.0), (0.0, 0.34, 0.33), (0.56, -0.06, 0.66)):
        x = x0 + 0.36 * (math.sin(TAU * (t + f)) - math.sin(TAU * f))
        L.lin(-0.82, y, 0.82, y, a=0.55)
        L.lin(-0.82, y, x, y, L.d)
        L.pun(x, y, 0.17, L.d)


def _solo(L, t, v):
    L.arc(0, 0, 0.82, 90, 360, a=0.35)
    L.arc(0, 0, 0.82, 90, -360 * _otra_vez(t, 0.16, 0.8), L.d)
    k = 1 + 0.16 * math.sin(math.pi * _tramo(t, 0.76, 1.0))
    L.pol([(-0.2 * k, -0.34 * k), (0.4 * k, 0), (-0.2 * k, 0.34 * k)], True, L.d, 1.0)


def _carpeta_(L, x, y, k=1.0, col=None, relleno=None):
    L.pol([(x - 0.42 * k, y + 0.34 * k), (x - 0.42 * k, y - 0.34 * k), (x - 0.12 * k, y - 0.34 * k), (x, y - 0.18 * k),
           (x + 0.42 * k, y - 0.18 * k), (x + 0.42 * k, y + 0.34 * k)], True, col, relleno)


def _tarjeta_(L, x, y, k=1.0, col=None):
    L.pol([(x - 0.3 * k, y + 0.42 * k), (x - 0.3 * k, y - 0.42 * k), (x + 0.12 * k, y - 0.42 * k), (x + 0.3 * k, y - 0.22 * k),
           (x + 0.3 * k, y + 0.42 * k)], True, col)


def _copiar(L, t, v):
    _tarjeta_(L, -0.66, 0, 0.84)
    _carpeta_(L, 0.56, 0.02, 0.86)
    for i in range(3):
        u = (t + i / 3) % 1.0
        L.pun(-0.34 + 0.48 * u, 0.02 - 0.16 * math.sin(math.pi * u), 0.09, L.d, min(1.0, 4 * u, 4 * (1 - u)))


def _mirar(L, t, v):
    L.rec(0, 0, 1.6, 1.24, 0.2)
    L.pol([(-0.62, 0.42), (-0.2, -0.06), (0.1, 0.24), (0.34, 0.02), (0.62, 0.42)], a=0.55)
    y = 0.5 * math.sin(TAU * t)
    L.rec(0, y - 0.1 * math.copysign(1, math.cos(TAU * t)), 1.5, 0.2, 0.02, L.d, 0.16, w=0)
    L.lin(-0.98, y, 0.98, y, L.d)


def _separar(L, t, v):
    izq = t < 0.5
    u = anim.smooth((t % 0.5) / 0.4)
    L.rec(-0.52, 0.5, 0.66, 0.5, 0.12, a=0.6)
    L.rec(0.52, 0.5, 0.66, 0.5, 0.12, L.d, 0.16)
    L.visto(0.52, 0.5, 0.17, 1.0)
    L.lin(-0.62, 0.4, -0.42, 0.6, a=0.7)
    L.lin(-0.42, 0.4, -0.62, 0.6, a=0.7)
    if t > 0 and u < 1:
        L.rec((-0.52 if izq else 0.52) * u, -0.5 + 0.98 * u * u, 0.62, 0.46, 0.1, L.c if izq else mix(L.c, L.d, min(1.0, 2 * u)), 0.12, 1 - max(0.0, u - 0.7) / 0.3)
    L.rec(0, -0.5, 0.62, 0.46, 0.1, None, 0.12, a=1.0 if t == 0 else _tramo(t % 0.5, 0.18, 0.46))


def _lupa(L, t, v):
    L.rec(-0.08, -0.04, 1.5, 1.14, 0.18, a=0.6)
    x, y = 0.2 - 0.34 + 0.34 * math.cos(TAU * t), 0.14 + 0.24 * math.sin(TAU * t)
    L.cir(x, y, 0.36, L.d, 0.16)
    L.lin(x + 0.27, y + 0.27, x + 0.56, y + 0.56, L.d, w=1.25)


def _igualar(L, t, v):
    e = _va_y_viene(t)
    for i, (x, luz) in enumerate(((-0.66, 0.06), (0.0, 1.0), (0.66, 0.24))):
        L.rec(x, -0.12 * e * (1 if i == 1 else -0.6), 0.5, 0.8, 0.14, L.d, 0.45 + (luz - 0.45) * e)
    L.lin(-0.9, 0.74, 0.9, 0.74, a=0.5)


def _nivelar(L, t, v):
    e = _va_y_viene(t)
    for i, (a, b) in enumerate(zip((0.42, 0.86, 1.2, 0.86, 0.42), (1.3, 1.0, 0.5, 0.26, 0.14))):
        h = a + (b - a) * e
        L.rec(-0.68 + 0.34 * i, 0.66 - h / 2, 0.2, h, 0.08, L.d if i == 2 else L.c, 1.0, 1.0 if i == 2 else 0.8, 0)
    L.lin(-0.88, 0.82, 0.88, 0.82, a=0.5)


def _calentar(L, t, v):
    L.arc(0, 0.28, 0.82, 0, 180, a=0.45)
    k = 1 - _va_y_viene(t)
    L.arc(0, 0.28, 0.82, 180, -(24 + 118 * k), L.d)
    g = math.radians(156 - 118 * k)
    L.lin(0, 0.28, 0.56 * math.cos(g), 0.28 - 0.56 * math.sin(g))
    L.pun(0, 0.28, 0.13)


def _barra_(L, y, a, b, col=None):
    L.lin(-0.84, y, 0.84, y, a=0.3, w=2.0)
    if b - a > 0.01:
        L.lin(-0.84 + 1.68 * a, y, -0.84 + 1.68 * b, y, col, w=2.0)


def _adelantar(L, t, v):
    L.lin(-0.26, -0.72, -0.26, 0.72, a=0.35)
    _barra_(L, -0.36, 0, _otra_vez(t, 0.16, 0.74))
    _barra_(L, 0.36, 0.345, 0.345 + 0.4 * _otra_vez(t, 0.36, 0.98), L.d)


def _varias(L, t, v):
    n = max(1, min(4, int(v) if str(v or "").isdigit() else 3))
    an = {1: 0.8, 2: 0.7, 3: 0.52, 4: 0.4}[n]
    for i in range(n):
        x = (i - (n - 1) / 2) * (an + 0.12)
        k = _otra_vez(t, 0.16 + 0.03 * i, 0.9)
        L.rec(x, -0.12, an, 0.9, 0.12, mix(L.c, L.d, k), 0.2 * k)
        L.lin(x - an / 2 + 0.06, 0.62, x - an / 2 + 0.06 + (an - 0.12) * k, 0.62, L.d)


def _a_la_vez(L, t, v):
    k = 0.78 * _otra_vez(t, 0.16, 0.95)
    _barra_(L, -0.3, 0, k)
    _barra_(L, 0.3, 0, k, L.d)


def _etiqueta_(L, col=None, relleno=None):
    L.pol([(-0.72, -0.62), (0.02, -0.62), (0.74, 0.1), (0.1, 0.74), (-0.72, -0.06)], True, col, relleno)
    L.cir(-0.36, -0.28, 0.1)


def _etiqueta(L, t, v):
    with L.giro(-0.36, -0.28, 15 * math.sin(TAU * 2 * t) * (1 - t)):
        _etiqueta_(L)
        L.lin(0.02, 0.0, 0.3, 0.28, L.d)
        L.lin(-0.16, 0.16, 0.08, 0.4, L.d)


def _momentos(L, t, v):
    _etiqueta_(L)
    k = 1 + 0.35 * math.sin(TAU * t)
    L.est(0.08, 0.1, 0.32 * k)
    L.est(0.72, -0.6, 0.2 * (1 + 0.6 * math.sin(TAU * (t + 0.5))), a=0.9)


def _partes(L, t, v):
    k = 1 - _va_y_viene(t)
    for i, y in enumerate((-0.6, 0.0, 0.6)):
        yy = y * (0.62 + 0.38 * k)
        x = 0.16 * (i - 1) * (1 - k)
        L.rec(x, yy, 1.6, 0.36, 0.1, L.d if i == 1 else None, 0.18 if i == 1 else None)
        for j in range(i + 1):
            L.pun(x - 0.58 + 0.24 * j, yy, 0.07, L.d, k)


def _proteger(L, t, v):
    x = 0.12 * math.sin(TAU * 3 * t) * (1 - t)
    L.rec(x, 0, 1.6, 1.24, 0.2)
    L.lin(x - 0.8, -0.26, x + 0.8, -0.26, a=0.6)
    L.pun(x - 0.56, -0.44, 0.07, a=0.7)
    L.visto(x, 0.18, 0.27, _otra_vez(t, 0.4, 0.85))


def _buscar(L, t, v):
    with L.giro(0, 0, 360 * anim.smooth(t)):
        for de in (30, 210):
            L.arc(0, 0, 0.7, de, 128, L.d if de == 30 else None)
            g = math.radians(de)
            x, y = 0.7 * math.cos(g), -0.7 * math.sin(g)
            with L.giro(x, y, -de):
                L.pol([(x - 0.22, y - 0.2), (x, y + 0.02), (x + 0.24, y - 0.16)], col=L.d if de == 30 else None)


def _reporte(L, t, v):
    L.rec(0, 0.08, 1.24, 1.56, 0.18)
    L.rec(0, -0.7, 0.56, 0.26, 0.1, L.d, 0.9)
    for i, (y, an) in enumerate(((-0.2, 0.72), (0.14, 0.72), (0.48, 0.42))):
        k = _otra_vez(t, 0.18 + 0.24 * i, 0.42 + 0.24 * i)
        if k > 0.02:
            L.lin(-0.36, y, -0.36 + an * k, y, L.d if i == 2 else None)


def _paquete(L, t, v):
    u = _tramo(t, 0.05, 0.55)
    ab = 1 - _tramo(t, 0.0, 0.14) if t < 0.5 else _tramo(t, 0.62, 0.9)            # la tapa: cerrada, abierta, cerrada
    if 0 < t < 0.6:
        L.rec(0, -0.86 + 1.0 * u, 0.44, 0.36, 0.08, L.d, 0.3, min(1.0, 8 * t) * (1 - _tramo(t, 0.46, 0.58)))
    L.pol([(-0.7, -0.16), (-0.7, 0.76), (0.7, 0.76), (0.7, -0.16)])
    with L.giro(-0.8, -0.2, -34 * (1 - ab)):
        L.rec(0, -0.3, 1.64, 0.3, 0.08)
    for i in range(3):
        L.lin(-0.09, 0.12 + 0.2 * i, 0.09, 0.12 + 0.2 * i, L.d, ab)


def _registro(L, t, v):
    L.rec(0, 0, 1.5, 1.6, 0.18)
    L.p.save()
    q = L.pt(-0.7, -0.68)
    L.p.setClipRect(QRectF(q.x(), q.y(), 1.4 * L.s, 1.36 * L.s), Qt.ClipOperation.IntersectClip)
    sube = 0.72 * anim.smooth(t)                                                     # dos renglones: el dibujo se repite cada dos
    for i in range(6):
        y = -0.46 + 0.36 * i - sube
        L.pun(-0.42, y, 0.07, L.d)
        L.lin(-0.2, y, 0.46 if i % 2 == 0 else 0.2, y)
    L.p.restore()


def _historial(L, t, v):
    L.arc(0, 0, 0.78, 120, 300)
    L.pol([(-0.66, -0.9), (-0.42, -0.68), (-0.68, -0.44)], col=L.d)
    g = math.radians(90 + 360 * anim.smooth(t))
    L.lin(0, 0, 0.46 * math.cos(g), -0.46 * math.sin(g), L.d)
    L.lin(0, 0, 0.3, 0.16)


def _problemas(L, t, v):
    with L.giro(0, 0.2, 7 * math.sin(TAU * 3 * t) * (1 - t), 1 + 0.08 * _va_y_viene(t)):
        L.pol([(0, -0.74), (0.86, 0.68), (-0.86, 0.68)], True)
        L.lin(0, -0.18, 0, 0.2, L.d, w=1.2)
        L.pun(0, 0.44, 0.09, L.d)


def _captura(L, t, v):
    e = _va_y_viene(min(1.0, t * 1.8)) if t < 0.56 else 0.0
    m = 0.8 - 0.14 * e
    for sx in (-1, 1):
        for sy in (-1, 1):
            L.pol([(sx * m, sy * (m - 0.34)), (sx * m, sy * m), (sx * (m - 0.34), sy * m)])
    L.cir(0, 0, 0.3, L.d, 0.16 + 0.84 * e)


def _carpeta(L, t, v):
    k = _va_y_viene(t)
    L.pol([(-0.82, 0.6), (-0.82, -0.62), (-0.26, -0.62), (-0.04, -0.36), (0.72, -0.36), (0.72, -0.14)])
    if k > 0.02:
        L.rec(0.0, -0.02 - 0.5 * k, 0.86, 0.66, 0.08, L.d, 0.2, k)
    L.pol([(-0.82, 0.6), (-0.82 + 0.3 * k, -0.14 + 0.16 * k), (0.72 + 0.26 * k, -0.14 + 0.16 * k), (0.72, 0.6)], True, None, 0.10 + 0.05 * k)


def _brujula(L, t, v):
    L.cir(0, 0, 0.82)
    g = 42 + 150 * math.sin(TAU * 1.5 * t) * (1 - t) ** 2
    with L.giro(0, 0, g):
        L.pol([(0, -0.56), (0.18, 0), (-0.18, 0)], True, L.d, 1.0, w=0)
        L.pol([(0, 0.56), (0.18, 0), (-0.18, 0)], True, None, 0.8, 0.6, w=0)


def _mundo(L, t, v):
    L.cir(0, 0, 0.8)
    L.lin(-0.78, 0, 0.78, 0, a=0.6)
    for i in range(3):
        x = math.cos(math.pi * ((t + i / 3) % 1.0))
        L._usa(L.d if i == 1 else None, None, (0.9 if i == 1 else 0.6) * (1 - abs(x) ** 7), 1.0)      # (en el borde se apaga: pasa por detrás)
        camino = QPainterPath(L.pt(0, -0.8))
        camino.cubicTo(L.pt(1.066 * x, -0.8), L.pt(1.066 * x, 0.8), L.pt(0, 0.8))
        L.p.drawPath(camino)


def _version(L, t, v):
    L.cir(0, 0, 0.82, a=0.6)
    L.p.save()
    aro = QPainterPath()
    aro.addEllipse(L.pt(0, 0), 0.74 * L.s, 0.74 * L.s)
    L.p.setClipPath(aro, Qt.ClipOperation.IntersectClip)
    y = -1.7 * _tramo(t, 0.0, 0.42) if t < 0.5 else 1.7 * (1 - _tramo(t, 0.5, 1.0))
    L.lin(0, 0.4 + y, 0, -0.38 + y, L.d, w=1.15)
    L.pol([(-0.3, -0.08 + y), (0, -0.4 + y), (0.3, -0.08 + y)], col=L.d, w=1.15)
    L.p.restore()


def _permiso(L, t, v):
    k = _va_y_viene(t)
    L.rec(0, 0.3, 1.2, 0.9, 0.16, L.d, 0.14)
    L.pol([(-0.36, -0.16), (-0.36, -0.4 - 0.16 * k)])
    L.arc(0, -0.4 - 0.16 * k, 0.36, 0, 180)
    if k < 0.98:
        L.lin(0.36, -0.4 - 0.16 * k, 0.36, -0.16 - 0.3 * k)
    L.pun(0, 0.3, 0.11, L.d)


def _interfaz(L, t, v):
    """La foto y la pieza de abajo, que se estira y vuelve."""
    k = _va_y_viene(t)
    L.rec(0, -0.2, 1.3 - 0.2 * k, 0.94, 0.14, a=0.6)
    L.rec(0, 0.5, 1.06 + 0.5 * k, 0.32, 0.16, L.d, 0.9)


def _maquina(L, t, v):
    L.rec(0, -0.14, 1.7, 1.16, 0.16)
    L.lin(-0.36, 0.74, 0.36, 0.74)
    k = 1 + 0.18 * math.sin(TAU * t)
    L.rec(0, -0.14, 0.84 * k, 0.56 * k, 0.1, L.d, 0.2)


def _papelera(L, t, v):
    k = _va_y_viene(t)
    with L.giro(0.62, -0.5, 24 * k):
        L.lin(-0.7, -0.5 - 0.06 * k, 0.7, -0.5 - 0.06 * k)
        L.pol([(-0.26, -0.5), (-0.2, -0.76), (0.2, -0.76), (0.26, -0.5)])
    L.pol([(-0.52, -0.42), (-0.42, 0.78), (0.42, 0.78), (0.52, -0.42)])
    L.lin(-0.14, -0.08, -0.12, 0.44)
    L.lin(0.14, -0.08, 0.12, 0.44)


def _bajar(L, t, v):
    y = 1.5 * _tramo(t, 0.0, 0.42) if t < 0.5 else -1.5 * (1 - _tramo(t, 0.5, 1.0))
    a = 1 - abs(y) / 1.5
    L.lin(0, -0.76 + 0.5 * y, 0, 0.24 + 0.5 * y, L.d, a, 1.15)
    L.pol([(-0.32, -0.08 + 0.5 * y), (0, 0.26 + 0.5 * y), (0.32, -0.08 + 0.5 * y)], col=L.d, a=a, w=1.15)
    L.pol([(-0.76, 0.34), (-0.76, 0.76), (0.76, 0.76), (0.76, 0.34)])


def _luna(L, t, v):
    with L.giro(0, 0, 12 * math.sin(TAU * t)):
        c = QPainterPath()
        c.addEllipse(L.pt(-0.06, 0.04), 0.74 * L.s, 0.74 * L.s)
        m = QPainterPath()
        m.addEllipse(L.pt(0.3, -0.2), 0.62 * L.s, 0.62 * L.s)
        L._usa(L.d, 1.0, 1.0, 0)
        L.p.drawPath(c.subtracted(m))
    L.est(0.46, -0.42, 0.26 * (1 + 0.4 * math.sin(TAU * t)))
    L.est(0.72, 0.14, 0.15 * (1 - 0.6 * math.sin(TAU * t)))


def _pregunta(L, t, v):
    L.cir(0, 0, 0.82, L.d)
    with L.giro(0, 0.1, 16 * math.sin(TAU * 2 * t) * (1 - t)):
        L.arc(0, -0.2, 0.25, 180, -220, L.d)
        L.pol([(0.16, -0.01), (0.02, 0.1), (0.0, 0.22)], col=L.d)
        L.pun(0, 0.46, 0.08, L.d)


def _bien(L, t, v):
    L.arc(0, 0, 0.82, 90, -360 * _otra_vez(t, 0.16, 0.62), L.d)
    L.visto(0, 0, 0.4, _otra_vez(t, 0.5, 0.95), L.d)


def _informa(L, t, v):
    L.cir(0, 0, 0.82, L.d)
    y = 0.24 * abs(math.sin(TAU * t)) * (1 - t)
    L.pun(0, -0.36 - y, 0.09, L.d)
    L.lin(0, -0.06, 0, 0.42, L.d)


def _rf(L, t, v):
    """La marca de RawFlow: la línea que corre."""
    puntos = [(-0.6, -0.5), (0.3, -0.5), (0.6, -0.2), (0.3, 0.05), (-0.3, 0.05), (-0.6, 0.3), (-0.3, 0.55), (0.6, 0.55)]
    L.pol(puntos, a=0.5)
    a, b = (anim.smooth(t / 0.16), 1.0) if t < 0.16 else (0.0, _tramo(t, 0.16, 0.96))      # se va por el final y vuelve a entrar por el principio
    n = len(puntos) - 1

    def en(u):
        k = min(n - 1, int(u * n))
        f = u * n - k
        return tuple(puntos[k][m] + (puntos[k + 1][m] - puntos[k][m]) * f for m in (0, 1))
    if b - a > 0.004:
        L.pol([en(a), *(puntos[k] for k in range(1, n) if a * n < k < b * n), en(b)], col=L.d)
    L.pun(*en(b), 0.15, L.d, 1.0 if t >= 0.16 or t == 0 else 1 - a)


DIBUJOS = {"interfaz": (_interfaz, 1.8), "editor": (_editor, 1.7), "ajustar": (_ajustar, 1.9), "solo": (_solo, 1.4), "copiar": (_copiar, 1.3), "mirar": (_mirar, 1.6),
           "separar": (_separar, 1.7), "lupa": (_lupa, 1.7), "igualar": (_igualar, 1.7), "nivelar": (_nivelar, 1.7),
           "calentar": (_calentar, 1.5), "adelantar": (_adelantar, 1.6), "varias": (_varias, 1.4), "a_la_vez": (_a_la_vez, 1.4),
           "etiqueta": (_etiqueta, 1.3), "momentos": (_momentos, 1.6), "partes": (_partes, 1.6), "proteger": (_proteger, 1.1),
           "buscar": (_buscar, 1.2), "reporte": (_reporte, 1.3), "paquete": (_paquete, 1.5), "registro": (_registro, 1.2),
           "historial": (_historial, 1.3), "problemas": (_problemas, 1.0), "captura": (_captura, 1.2), "carpeta": (_carpeta, 1.3),
           "brujula": (_brujula, 1.6), "mundo": (_mundo, 1.8), "version": (_version, 1.0), "permiso": (_permiso, 1.4),
           "maquina": (_maquina, 1.5), "papelera": (_papelera, 0.8), "bajar": (_bajar, 1.0), "luna": (_luna, 3.2), "rf": (_rf, 1.4),
           "pregunta": (_pregunta, 1.0), "bien": (_bien, 0.9), "informa": (_informa, 1.0)}


def pinta(p: QPainter, nombre: str, cx: float, cy: float, lado: float, c, d, t: float = 0.0, v="") -> None:
    """El dibujo `nombre` centrado en (cx, cy), de `lado` px, en el momento `t` (0 = en reposo)."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    DIBUJOS[nombre][0](_Lapiz(p, cx, cy, lado, QColor(c), QColor(d)), t if 0 < t < 1 else 0.0, v)      # (acabada la vuelta, en reposo)
    p.restore()


class _Vueltas:
    """El reloj de un dibujo: da una vuelta, o las que haga falta mientras alguien mira, y siempre acaba en reposo."""

    def __init__(self, w: QWidget, dura: float):
        self.w, self.dura = w, dura
        self.t0, self.sigue, self.quedan = 0.0, False, 0
        self.reloj = anim.frame_timer(w, 16, self._tic)

    def toca(self, veces: int = 1) -> None:
        if T.reduce_motion() or not self.w.isVisible():
            return
        self.quedan = max(self.quedan, veces)
        if not self.reloj.isActive():
            self.t0 = time.monotonic()
            self.reloj.start()

    def mira(self, on: bool) -> None:
        self.sigue = bool(on)
        if on:
            self.toca()

    def para(self) -> None:
        self.reloj.stop()
        self.sigue, self.quedan, self.t0 = False, 0, 0.0

    def t(self) -> float:
        return min(1.0, (time.monotonic() - self.t0) / self.dura) if self.t0 else 0.0

    def _tic(self) -> None:
        if not self.w.isVisible():
            self.para()
            return
        if time.monotonic() - self.t0 >= self.dura:
            self.quedan = max(0, self.quedan - 1)
            if self.sigue or self.quedan:
                self.t0 = time.monotonic()
            else:
                self.para()
        self.w.update()


class _Corrido(_Vueltas):
    """Como `_Vueltas`, para los iconos de los pasos, que no tienen principio ni fin: al parar, el que se mueve se funde con el quieto."""

    def __init__(self, w: QWidget):
        super().__init__(w, 1.7)
        self.fin = 0.0

    def toca(self, veces: int = 1) -> None:
        if T.reduce_motion() or not self.w.isVisible():
            return
        now = time.monotonic()
        if not self.reloj.isActive():
            self.t0 = now
            self.reloj.start()
        self.fin = max(self.fin, now + self.dura)

    def mira(self, on: bool) -> None:
        self.sigue = bool(on)
        if on:
            self.toca()
        elif self.t0:
            self.fin = min(self.fin, time.monotonic() + 0.4)

    def t(self) -> float:
        return time.monotonic() - self.t0 if self.t0 else 0.0

    def fuerza(self) -> float:
        """0 = quieto, 1 = moviéndose."""
        if not self.t0:
            return 0.0
        now = time.monotonic()
        return max(0.0, min(1.0, (now - self.t0) / 0.18, 1.0 if self.sigue else (self.fin - now) / 0.3))

    def _tic(self) -> None:
        if not self.w.isVisible() or not self.sigue and time.monotonic() >= self.fin:
            self.para()
        self.w.update()


# ------------------------------------------------------------------------------------------------------------------ el dibujo de una fila
class Dibujo(_Vivo, QWidget):
    """Un dibujo en su recuadro. Apagado, en gris; al encender la opción toma el lima y da una vuelta."""

    def __init__(self, nombre: str, lado: int = 36, parent=None, caja: bool = True, color: str = ""):
        """`color`: el acento en vez del lima (un aviso, en ámbar)."""
        super().__init__(parent)
        self.nombre, self.caja, self.valor, self.color = nombre, caja, "", color or T.ACCENT
        self.setFixedSize(lado, lado)
        self._on = 1.0
        self.vueltas = _Vueltas(self, DIBUJOS[nombre][1])
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def enciende(self, on: bool, toca: bool = True) -> None:
        self._va("_on", 1.0 if on else 0.0, 260)
        if on and toca:
            self.vueltas.toca()

    def pon(self, valor) -> None:
        """El valor de su opción (cuántas a la vez…): el dibujo lo enseña."""
        if str(valor) != str(self.valor):
            self.valor = valor
            self.vueltas.toca()
            self.update()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        k = max(0.0, min(1.0, self._on))
        if self.caja:
            p.setPen(QPen(QColor(T.BORDER), 1))
            p.setBrush(QColor(T.BG))
            p.drawRoundedRect(r, 10, 10)
        lado = r.width() * (0.56 if self.caja else 0.9)
        pinta(p, self.nombre, r.center().x(), r.center().y(), lado,
              mix(QColor(T.FAINT), QColor("#C6CAD3" if self.color == T.ACCENT else self.color), k),
              mix(QColor(T.FAINT), QColor(self.color), k), self.vueltas.t(), self.valor)


class DibujoPaso(Dibujo):
    """El icono de un paso (stepicons), con el mismo trato que los demás dibujos."""

    def __init__(self, paso: int, lado: int = 38, parent=None):
        super().__init__("rf", lado, parent)
        self.paso, self.vueltas = paso, _Corrido(self)

    def paintEvent(self, _):  # noqa: N802
        from rawflow import stepicons
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(T.BORDER), 1))
        p.setBrush(QColor(T.BG))
        p.drawRoundedRect(r, 10, 10)
        k, on = self.vueltas.fuerza(), max(0.0, min(1.0, self._on))
        c = mix(mix(QColor("#5B606B"), QColor("#C6CAD3"), on), QColor(T.ACCENT), k * on)
        for se_mueve, a in ((False, 1 - k), (True, k)):
            if a > 0.02:
                p.setOpacity(a)
                stepicons.paint(p, self.paso, r.center().x(), r.center().y(), 21, c, self.vueltas.t(), se_mueve)


class Fila(QWidget):
    """Una fila de Ajustes. Al mirarla (ratón o tabulador), su dibujo se mueve y el rincón de la barra dice qué hace."""

    def __init__(self, titulo: str, que: str, explica: Explica | None, dibujo=None, escena=None, parent=None):
        super().__init__(parent)
        self.titulo, self.que, self.explica, self.dibujo, self.escena = titulo, que, explica, dibujo, escena
        self.video, self.cine = "", None               # (2-ene-2027) ⚙ › General: su video (ui/videos.py) y quién lo saca al mirarla
        self.setObjectName("setRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

    def vigila(self, control: QWidget) -> None:
        """Llegar a su interruptor con el tabulador también la explica."""
        control.installEventFilter(self)
        control.setAccessibleDescription(self.que)

    def eventFilter(self, o, e):  # noqa: N802
        if e.type() == e.Type.FocusIn:
            self.mira(True)
        elif e.type() == e.Type.FocusOut and not self.underMouse():
            self.mira(False)
        return False

    def mira(self, on: bool) -> None:
        if self.dibujo is not None:
            self.dibujo.vueltas.mira(on)
        if self.cine is not None and T.NUEVA:
            self.cine(self, on)
        elif self.explica is not None and not T.NUEVA:
            if on:
                self.setToolTip("" if self.explica.muestra(self) else self.que)
            else:
                self.explica.calla(self)

    def mousePressEvent(self, e):  # noqa: N802
        if T.NUEVA and self.explica is not None and self.cine is None and e.button() == Qt.MouseButton.LeftButton:       # otra vez en la misma: se va
            self.explica.calla(self) if self.explica.fila is self and self.explica._ve > .05 else self.explica.muestra(self)
        super().mousePressEvent(e)

    def enterEvent(self, e):  # noqa: N802
        self.mira(True)
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        self.mira(False)
        super().leaveEvent(e)


class Explica(_Vivo, QWidget):
    """El rincón de la barra de pestañas: la escena en grande y una frase, de la fila que se está mirando. Nada si no se mira ninguna.
    Si la ventana es tan baja que no cabe, la frase sale en el globo de ayuda de la fila."""

    ALTO, ESCENA = 214, 104

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(self.ALTO)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.fila = None
        self._ve, self._llega, self._t0 = 0.0, 1.0, 0.0
        self._reloj = anim.frame_timer(self, 16, self._tic)
        self._adios = QTimer(self, singleShot=True, interval=140, timeout=lambda: self._va("_ve", 0.0, 180))

    def cabe(self) -> bool:
        return self.isVisible() and self.height() >= self.ALTO and not self.visibleRegion().isEmpty()

    def muestra(self, fila) -> bool:
        """`fila`: con su `titulo`, su `que` y su `escena` o su `dibujo`. → False si aquí no cabe (que lo diga su globo de ayuda)."""
        if not self.cabe():
            return False
        self._adios.stop()
        if fila is not self.fila or self._ve < 0.05:
            self.fila = fila
            self._t0 = time.monotonic()
            self._llega = 0.0
            self._va("_llega", 1.0, 240)
        self._va("_ve", 1.0, 160)
        if not T.reduce_motion():
            self._reloj.start()
        return True

    def calla(self, fila) -> None:
        if fila is self.fila:
            self._adios.start()

    def _tic(self) -> None:
        if not self.isVisible() or self._ve <= 0.01 and not self._adios.isActive():
            self._reloj.stop()
        self.update()

    def hideEvent(self, e):  # noqa: N802
        self._reloj.stop()
        self._adios.stop()
        self._ve = 0.0
        super().hideEvent(e)

    def paintEvent(self, _):  # noqa: N802
        f = self.fila
        if f is None or self._ve <= 0.01:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self._ve)
        r = QRectF(0.5, 0.5, self.width() - 1, self.ESCENA)
        p.setPen(QPen(QColor(T.BORDER), 1))
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(r, 14, 14)
        t = time.monotonic() - self._t0 if not T.reduce_motion() else 0.0
        k = self._llega
        p.setOpacity(self._ve * k)
        p.save()
        p.translate(0, 10 * (1 - k))
        if f.escena is not None:
            f.escena(p, r, t)
        elif f.dibujo is not None:
            dura = f.dibujo.vueltas.dura * 1.25
            pinta(p, f.dibujo.nombre, r.center().x(), r.center().y(), 62, QColor("#C6CAD3"), QColor(T.ACCENT),
                  (t % dura) / dura if t else 0.0, f.dibujo.valor)
        ft = font(13, QFont.Weight.Bold)
        p.setFont(ft)
        p.setPen(QColor(T.TEXT))
        ancho = self.width() - 4
        flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap)
        caja = QRectF(2, r.bottom() + 12, ancho, 40)
        alto = QFontMetricsF(ft).boundingRect(caja, flags, f.titulo).height()
        p.drawText(caja, flags, f.titulo)
        p.setFont(font(12))
        p.setPen(QColor(T.MUTED))
        y = r.bottom() + 12 + alto + 4
        p.drawText(QRectF(2, y, ancho, self.height() - y), flags, f.que)
        p.restore()


# ------------------------------------------------------------------------------------------------------------------ los pasos
class Camino(QWidget):
    """La línea que une los números de los 8 pasos. Va detrás de las filas. Un paso apagado se rodea: el evento pasa de largo y los demás
    siguen en su sitio. Al abrir y al cambiar uno, una luz lo recorre de arriba abajo."""

    DUR = 1.5

    def __init__(self, card: QWidget, nodos: list[QWidget]):
        super().__init__(card)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.nodos = nodos
        self.rodeo = [0.0] * len(nodos)                  # 0 = la línea lo cruza; 1 = lo rodea
        self._de, self._a = list(self.rodeo), list(self.rodeo)
        self._t0 = self._luz0 = 0.0
        self._reloj = anim.frame_timer(self, 16, self._tic)
        self.al_pasar = None                             # al_pasar(i): la luz acaba de llegar al paso i
        self._pasado = -1
        self.setGeometry(card.rect())
        card.installEventFilter(self)
        self.lower()

    def eventFilter(self, o, e):  # noqa: N802
        if e.type() == e.Type.Resize:
            self.setGeometry(o.rect())
        return False

    def pon(self, apagados, animado: bool = True) -> None:
        a = [1.0 if i in apagados else 0.0 for i in range(len(self.nodos))]
        if a == self._a:
            return
        self._de, self._a = list(self.rodeo), a
        if animado and self.isVisible() and not T.reduce_motion():
            self._t0 = time.monotonic()
            self.luz()
        else:
            self.rodeo = list(a)
        self.update()

    def luz(self) -> None:
        if T.reduce_motion() or not self.isVisible():
            return
        self._luz0, self._pasado = time.monotonic(), -1
        self._reloj.start()

    def hideEvent(self, e):  # noqa: N802
        self._reloj.stop()
        self._luz0, self.rodeo = 0.0, list(self._a)
        super().hideEvent(e)

    def _y(self, i: int) -> float:
        n = self.nodos[i]
        return n.mapTo(self.parentWidget(), n.rect().center()).y() + 0.5

    def _u(self) -> float:
        """Por dónde va la luz (0 = arriba, 1 = al final de la línea)."""
        return anim.smooth((time.monotonic() - self._luz0) / self.DUR)

    def _tic(self) -> None:
        now = time.monotonic()
        if self._t0:
            k = _sale((now - self._t0) / 0.4)
            self.rodeo = [d + (a - d) * k for d, a in zip(self._de, self._a)]
            if k >= 1:
                self._t0 = 0.0
        if self._luz0:
            y = self._trazo().pointAtPercent(self._u()).y()
            while self._pasado < len(self.nodos) - 1 and y >= self._y(self._pasado + 1) - 6:
                self._pasado += 1
                if self.al_pasar is not None and self._a[self._pasado] < 0.5:
                    self.al_pasar(self._pasado)
            if now - self._luz0 > self.DUR + 0.4:
                self._luz0 = 0.0
        if not self._t0 and not self._luz0:
            self._reloj.stop()
        self.update()

    def _trazo(self) -> QPainterPath:
        x = self.nodos[0].mapTo(self.parentWidget(), self.nodos[0].rect().center()).x() + 0.5
        c = QPainterPath(QPointF(x, self._y(0)))
        fin = max([i for i, a in enumerate(self._a) if a < 0.5] or [0])
        for i in range(1, len(self.nodos)):
            y, b = self._y(i), self.rodeo[i]
            if i > fin:                                  # detrás ya no hay ninguno encendido: la línea se recoge
                y0 = self._y(i - 1)
                c.lineTo(x, y0 + (y - y0) * (1 - b))
                if b > 0.01:
                    break
            elif b > 0.01:                                 # por la derecha del número, con una curva
                w = 21.0 * b
                c.lineTo(x, y - 27)
                c.cubicTo(x, y - 14, x + w, y - 18 * b, x + w, y)
                c.cubicTo(x + w, y + 18 * b, x, y + 14, x, y + 27)
            else:
                c.lineTo(x, y)
        return c

    def paintEvent(self, _):  # noqa: N802
        if len(self.nodos) < 2 or not self.nodos[0].isVisible():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self._trazo()
        p.setBrush(Qt.BrushStyle.NoBrush)
        base = QColor(T.ACCENT)
        base.setAlpha(46)
        p.setPen(QPen(base, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(c)
        if not self._luz0:
            return
        k = self._u()
        se_va = 1 - max(0.0, min(1.0, (time.monotonic() - self._luz0 - self.DUR) / 0.4))
        p.setPen(Qt.PenStyle.NoPen)
        for j in range(14):                              # la luz y su cola
            q = c.pointAtPercent(max(0.0, k - 0.011 * j))
            z = QColor(T.ACCENT)
            z.setAlphaF(se_va * (1 - j / 14) ** 1.6)
            p.setBrush(z)
            p.drawEllipse(q, 3.4 - 0.17 * j, 3.4 - 0.17 * j)


class Tiempo(_Vivo, QWidget):
    """Lo que tarda un paso, en su sitio de la noche: empieza donde acabó el anterior, así que las ocho filas juntas bajan en escalera y se ve
    de un vistazo quién se la lleva (en lima). Sin memoria puesta, nada."""
    ANCHO, MINIMO = 330, 110             # (1-ene-2027) en la pantalla de un Mac pequeño se encoge; fija, la página se salía por la derecha

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(22)
        self.setMinimumWidth(self.MINIMO)
        self.setMaximumWidth(self.ANCHO)
        self._de = self._k = self._ve = self._parte = 0.0
        self._texto, self._gordo = "", False

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.ANCHO, 22)

    def text(self) -> str:
        return self._texto

    def pon(self, desde: float, parte: float, texto: str, gordo: bool = False) -> None:
        """`desde` y `parte`, de 0 a 1 de todo el evento; `texto` «» = no se sabe (o el paso está apagado)."""
        self._gordo = gordo
        self._parte = max(0.0, min(1.0, parte)) if texto else 0.0
        if texto:
            self._texto = texto
            self._va("_de", max(0.0, min(1.0, desde)), 420)
        self._va("_k", self._parte, 420)
        self._va("_ve", 1.0 if texto else 0.0, 220)
        if not texto:
            self._texto = ""

    def vacia(self) -> None:
        """Sin barra, lista para crecer. (26-dic-2026: ya, no en el próximo cuadro: la página entraba con las barras llenas y se vaciaban)"""
        v = self.__dict__.get("_vivos", {}).get("_k")
        if v is not None:
            v.stop()
        self._pon("_k", 0.0)

    def crece(self) -> None:
        if self._k != self._parte:
            self._va("_k", self._parte, 240 + 900 * self._parte)

    def paintEvent(self, _):  # noqa: N802
        if self._ve <= 0.01:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self._ve)
        p.setFont(font(12, QFont.Weight.DemiBold, tnum=True))
        p.setPen(QColor(T.TEXT if self._gordo else T.MUTED))
        p.drawText(QRectF(self.width() - 80, 0, 80, self.height()), int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), self._texto)
        w, y = self.width() - 90.0, self.height() / 2 - 3
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 9))
        p.drawRoundedRect(QRectF(0, y, w, 6), 3, 3)
        largo = max(6.0, w * self._k)
        p.setBrush(QColor(T.ACCENT if self._gordo else "#6E6E76" if T.NUEVA else "#5A6172"))
        p.drawRoundedRect(QRectF(min(w - largo, w * self._de), y, largo, 6), 3, 3)


# ------------------------------------------------------------------------------------------------------------------ cifras y letras
class Rodillo(QLabel):
    """Una etiqueta que cambia rodando: solo los caracteres distintos, el viejo sube y el nuevo llega de abajo. `text()` ya es el nuevo."""

    def __init__(self, text: str = "", color: str = T.TEXT, parent=None, **k):
        super().__init__(text, parent, **k)
        self.color, self._antes, self._t0 = color, text, 0.0
        self._reloj = anim.frame_timer(self, 16, self._tic)

    def setText(self, text: str) -> None:  # noqa: N802
        antes = self.text()
        super().setText(text)
        if text != antes and antes not in ("", "—", "…") and self.isVisible() and not T.reduce_motion():
            self._antes, self._t0 = antes, time.monotonic()
            self._reloj.start()

    def _tic(self) -> None:
        if not self.isVisible() or time.monotonic() - self._t0 > 0.34 + 0.03 * len(self.text()):
            self._t0 = 0.0
            self._reloj.stop()
        self.update()

    def paintEvent(self, e):  # noqa: N802
        if not self._t0:
            super().paintEvent(e)
            return
        p = QPainter(self)
        p.setFont(self.font())
        fm = QFontMetricsF(self.font())
        r = QRectF(self.contentsRect())
        ahora, antes = self.text(), self._antes
        al = self.alignment()
        x = r.left() + (r.width() - fm.horizontalAdvance(ahora)) * (0.5 if al & Qt.AlignmentFlag.AlignHCenter else
                                                                    1.0 if al & Qt.AlignmentFlag.AlignRight else 0.0)
        base = r.top() + (r.height() - fm.height()) / 2 + fm.ascent()
        t = time.monotonic() - self._t0
        c = QColor(self.color)
        for i, ch in enumerate(ahora):
            viejo = antes[i] if i < len(antes) else " "
            k = 1.0 if ch == viejo else _sale((t - 0.03 * i) / 0.32)
            for letra, dy, a in ((viejo, -k * r.height() * 0.7, 1 - k), (ch, (1 - k) * r.height() * 0.7, k)):
                if a > 0.02:
                    c.setAlphaF(min(1.0, a))
                    p.setPen(c)
                    p.drawText(QPointF(x, base + dy), letra)
            x += fm.horizontalAdvance(ch)


class Descifra(QLabel):
    """La huella del equipo: al llegar, sus letras corren y se van quedando fijas de izquierda a derecha. `text()` ya es la buena."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._t0 = 0.0
        self._reloj = anim.frame_timer(self, 33, self._tic)

    def setText(self, text: str) -> None:  # noqa: N802
        if text != self.text() and len(text) > 3 and self.isVisible() and not T.reduce_motion():
            self._t0 = time.monotonic()
            self._reloj.start()
        super().setText(text)

    def _tic(self) -> None:
        if not self.isVisible() or time.monotonic() - self._t0 > 0.9:
            self._t0 = 0.0
            self._reloj.stop()
        self.update()

    def paintEvent(self, e):  # noqa: N802
        if not self._t0:
            super().paintEvent(e)
            return
        t = (time.monotonic() - self._t0) / 0.8
        txt = self.text()
        fijas = int(t * (len(txt) + 1))
        r = random.Random(int(time.monotonic() * 24))
        p = QPainter(self)
        p.setFont(self.font())
        fm = QFontMetricsF(self.font())
        x, base = float(self.contentsRect().left()), self.contentsRect().top() + (self.contentsRect().height() - fm.height()) / 2 + fm.ascent()
        for i, ch in enumerate(txt):
            c = QColor(T.ACCENT)
            c.setAlphaF(1.0 if i < fijas else 0.4)
            p.setPen(c)
            p.drawText(QPointF(x, base), ch if i < fijas or not ch.isalnum() else r.choice("0123456789ABCDEF"))
            x += fm.horizontalAdvance(ch)


class Yema(QWidget):
    """La huella del equipo dibujada: sus surcos salen de su identificador (otro PC, otro dibujo). Se traza de dentro afuera."""

    def __init__(self, lado: int = 64, parent=None):
        super().__init__(parent)
        self.setFixedSize(lado, lado)
        self.clave, self._t0 = "", 0.0
        self._reloj = anim.frame_timer(self, 16, self._tic)

    def pon(self, clave: str) -> None:
        if clave == self.clave:
            return
        self.clave = clave
        self.traza()

    def traza(self) -> None:
        if self.clave and self.isVisible() and not T.reduce_motion():
            self._t0 = time.monotonic()
            self._reloj.start()
        self.update()

    def _tic(self) -> None:
        if not self.isVisible() or time.monotonic() - self._t0 > 1.3:
            self._t0 = 0.0
            self._reloj.stop()
        self.update()

    def enterEvent(self, e):  # noqa: N802
        if not self._t0:
            self.traza()
        super().enterEvent(e)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s, cx = self.width(), self.width() / 2
        d = hashlib.sha256(self.clave.encode()).digest()
        t = time.monotonic() - self._t0 if self._t0 else 9.0
        for i in range(7):
            r = s * (0.055 + 0.062 * i)
            k = _sale((t - 0.09 * i) / 0.62)
            if k <= 0.01:
                continue
            c = QColor(T.ACCENT if self.clave else T.BORDER_HI)
            c.setAlphaF(1.0 - 0.09 * i if self.clave else 1.0)
            p.setPen(QPen(c, s * 0.032, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            caja = QRectF(cx - r, s * 0.5 - r * 1.16, 2 * r, 2.32 * r)
            de, corte, hueco = d[i] * 360 / 255, 150 + d[8 + i] * 90 / 255, 26 + d[16 + i] * 20 / 255
            p.drawArc(caja, round(de * 16), round(corte * k * 16))
            p.drawArc(caja, round((de + corte + hueco) * 16), round((360 - corte - 2 * hueco) * k * 16))


# ------------------------------------------------------------------------------------------------------------------ botones
class Loseta(_Vivo, QPushButton):
    """Un botón grande con su dibujo y su nombre. Al acercarse sube un poco y el dibujo se mueve; al pulsarlo se hunde."""

    def __init__(self, nombre: str, text: str, parent=None):
        super().__init__(text, parent)
        self.nombre = nombre
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("noveil", True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(89)
        self._enc = self._baja = self._bien = 0.0
        self.vueltas = _Vueltas(self, DIBUJOS[nombre][1])
        self._ya = QTimer(self, singleShot=True, interval=2200, timeout=lambda: self._va("_bien", 0.0, 260))
        self.pressed.connect(lambda: self._va("_baja", 1.0, 70))
        self.released.connect(lambda: self._va("_baja", 0.0, 240, rebote=2.0))

    def hecho(self) -> None:
        """Un ✓ que se escribe sobre su dibujo y se va solo."""
        self._bien = 0.0
        self._va("_bien", 1.0, 420)
        self._ya.start()

    def sizeHint(self):  # noqa: N802
        return QSize(120, 89)

    def minimumSizeHint(self):  # noqa: N802
        return QSize(96, 89)

    def enterEvent(self, e):  # noqa: N802
        self._va("_enc", 1.0, 160)
        self.vueltas.mira(True)
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        self._va("_enc", 0.0, 220)
        self.vueltas.mira(False)
        super().leaveEvent(e)

    def hideEvent(self, e):  # noqa: N802
        self.vueltas.para()
        super().hideEvent(e)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.5)
        enc = self._enc
        r = QRectF(self.rect()).adjusted(1, 3, -1, -3).translated(0, -2 * enc + 3 * self._baja)
        foco = self.property("kbfocus") in (True, "true")
        p.setPen(QPen(QColor(T.ACCENT), 2) if foco else QPen(mix(QColor(T.BORDER), QColor(T.BORDER_HI), enc), 1))
        p.setBrush(mix(QColor(T.SURFACE), QColor(T.SURFACE_HOVER), enc))
        p.drawRoundedRect(r, 14, 14)
        cx, cy = r.center().x(), r.top() + 33
        b = max(0.0, min(1.0, self._bien))
        if b < 1:
            p.save()
            p.setOpacity(p.opacity() * (1 - b))
            pinta(p, self.nombre, cx, cy, 34, mix(QColor("#A9AEB9"), QColor(T.TEXT), enc), QColor(T.ACCENT), self.vueltas.t())
            p.restore()
        if b > 0:
            _Lapiz(p, cx, cy, 34, QColor(T.OK), QColor(T.OK)).visto(0, 0, 0.55, b, w=1.5)
        p.setFont(font(13, QFont.Weight.DemiBold))
        p.setPen(mix(QColor("#C6CAD3"), QColor(T.TEXT), enc))
        fm = QFontMetricsF(p.font())
        p.drawText(QRectF(r.left() + 6, r.top() + 57, r.width() - 12, 20), int(Qt.AlignmentFlag.AlignCenter),
                   fm.elidedText(self.text(), Qt.TextElideMode.ElideRight, r.width() - 12))


class Insignia(_Vivo, QWidget):
    """Cómo está un programa, en una esquina de su icono: ✓ bien, «!» le falta algo, ✕ mal, un aro que gira si se está con él. Nada: no está."""

    COL = {"ok": T.OK, "warn": T.WARN, "error": T.DANGER, "busy": T.ACCENT}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedSize(20, 20)
        self.kind, self._k = "", 0.0
        self._reloj = anim.frame_timer(self, 16, self.update)

    def pon(self, kind: str) -> None:
        if kind == self.kind:
            return
        self.kind = kind
        self._k = 0.0
        self._va("_k", 1.0, 380, rebote=2.6)
        if kind == "busy" and self.isVisible() and not T.reduce_motion():
            self._reloj.start()
        else:
            self._reloj.stop()

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        if self.kind == "busy" and not T.reduce_motion():
            self._reloj.start()

    def hideEvent(self, e):  # noqa: N802
        self._reloj.stop()
        super().hideEvent(e)

    def paintEvent(self, _):  # noqa: N802
        if self.kind not in self.COL or self._k <= 0.02:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c, k = QColor(self.COL[self.kind]), self._k
        p.translate(10, 10)
        p.scale(k, k)
        p.setPen(QPen(QColor(T.SURFACE), 2.5))
        p.setBrush(QColor(T.SURFACE) if self.kind == "busy" else c)
        p.drawEllipse(QPointF(0, 0), 8, 8)
        tinta = QPen(QColor(T.ACCENT_INK), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        if self.kind == "busy":
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(c, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(QRectF(-6, -6, 12, 12), round(-(time.monotonic() * 400) % 360 * 16), 230 * 16)
            return
        p.setPen(tinta)
        if self.kind == "ok":
            p.drawPolyline([QPointF(-3.2, 0.3), QPointF(-0.9, 2.7), QPointF(3.4, -2.4)])
        elif self.kind == "warn":
            p.drawLine(QPointF(0, -3.6), QPointF(0, 0.6))
            p.drawPoint(QPointF(0, 3.5))
        else:
            p.drawLine(QPointF(-2.5, -2.5), QPointF(2.5, 2.5))
            p.drawLine(QPointF(2.5, -2.5), QPointF(-2.5, 2.5))


class BotonAbre(_Vivo, QPushButton):
    """Solo su dibujo; al acercarse a la fila se abre y dice su nombre. `siempre`: abierto todo el rato (lo que toca hacer)."""

    ALTO, CERRADO = 34, 38

    def __init__(self, nombre: str, text: str, color: str, siempre: bool = False, parent=None):
        super().__init__(text, parent)
        self.nombre, self.color, self.siempre = nombre, color, siempre
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("noveil", True)
        self._enc = 0.0
        self._abre = 1.0 if siempre else 0.0
        self.vueltas = _Vueltas(self, DIBUJOS[nombre][1])
        self.setFixedSize(round(self._ancho()), self.ALTO)

    def _ancho(self) -> float:
        lleno = 42 + QFontMetricsF(font(12, QFont.Weight.DemiBold)).horizontalAdvance(self.text()) + 14
        return self.CERRADO + (lleno - self.CERRADO) * max(0.0, min(1.0, self._abre))

    def setText(self, t: str) -> None:  # noqa: N802
        super().setText(t)
        self.setFixedWidth(round(self._ancho()))

    def _pon(self, attr: str, v) -> None:
        super()._pon(attr, v)
        if attr == "_abre":
            self.setFixedWidth(round(self._ancho()))

    def abre(self, on: bool) -> None:
        if not self.siempre:
            self._va("_abre", 1.0 if on else 0.0, 220)

    def enterEvent(self, e):  # noqa: N802
        self._va("_enc", 1.0, 140)
        self.vueltas.mira(True)
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        self._va("_enc", 0.0, 200)
        self.vueltas.mira(False)
        super().leaveEvent(e)

    def focusInEvent(self, e):  # noqa: N802
        self.abre(True)
        super().focusInEvent(e)

    def focusOutEvent(self, e):  # noqa: N802
        self.abre(False)
        super().focusOutEvent(e)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isEnabled()
        if not on:
            p.setOpacity(0.45)
        col, enc = QColor(self.color), self._enc if on else 0.0
        fondo = QColor(col)
        fondo.setAlphaF(0.12 * enc)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        foco = self.property("kbfocus") in (True, "true")
        p.setPen(QPen(QColor(T.ACCENT), 2) if foco else QPen(mix(QColor(T.BORDER_HI), col, enc), 1))
        p.setBrush(fondo)
        p.drawRoundedRect(r, 10, 10)
        tinta = mix(QColor(T.TEXT if self.siempre else T.MUTED), col, enc)
        if self.isDown():
            p.translate(0, 1)
        pinta(p, self.nombre, 19, self.height() / 2, 17, tinta, tinta, self.vueltas.t())
        k = max(0.0, min(1.0, self._abre))
        if k > 0.02:
            tinta.setAlphaF(k)
            p.setPen(tinta)
            p.setFont(font(12, QFont.Weight.DemiBold))
            p.setClipRect(QRectF(0, 0, self.width() - 6, self.height()))
            p.drawText(QRectF(38, 0, 300, self.height()), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.text())


class Engrane(_Vivo, QWidget):
    """El engranaje de la cabecera de Ajustes: gira hacia donde va la pestaña."""

    def __init__(self, lado: int = 26, parent=None):
        super().__init__(parent)
        self.setFixedSize(lado, lado)
        self._g, self._hasta = 0.0, 0.0
        from rawflow.ui.iconos import qta
        self._pm = qta.icon("ph.gear-six", color=T.ACCENT).pixmap(QSize(lado * 2, lado * 2))

    def gira(self, grados: float) -> None:
        self._hasta += grados
        self._va("_g", self._hasta, 420)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.translate(self.width() / 2, self.height() / 2)
        p.rotate(self._g)
        n = self.width()
        p.drawPixmap(QRectF(-n / 2, -n / 2, n, n), self._pm, QRectF(self._pm.rect()))


class Tecla(_Vivo, QWidget):
    """Un atajo: su tecla, que se hunde al mirarla, y lo que hace."""

    def __init__(self, tecla: str, que: str, parent=None):
        super().__init__(parent)
        self.tecla, self.que = tecla, que
        self._baja = self._enc = 0.0
        self.setAccessibleName(f"{tecla}: {que}")
        self._ft, self._fq = font(12, QFont.Weight.DemiBold), font(12)
        self._w = max(38.0, QFontMetricsF(self._ft).horizontalAdvance(tecla) + 18)
        self.setFixedHeight(32)
        self.setMinimumWidth(round(self._w) + 40)
        self._sube = QTimer(self, singleShot=True, interval=110, timeout=lambda: self._va("_baja", 0.0, 240, rebote=2.4))

    def enterEvent(self, e):  # noqa: N802
        self._va("_enc", 1.0, 120)
        self._va("_baja", 1.0, 80)
        self._sube.start()
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        self._va("_enc", 0.0, 200)
        super().leaveEvent(e)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(1, 2, self._w, 25)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#090A0D"))
        if not T.NUEVA:                            # (el canto de la tecla: en la nueva, plana)
            p.drawRoundedRect(r.adjusted(0, 3, 0, 3), 7, 7)
        r.translate(0, 2.4 * self._baja)
        p.setPen(QPen(mix(QColor(T.BORDER_HI), QColor(T.ACCENT_DIM), self._enc), 1) if not T.NUEVA else Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.SURFACE_HOVER))
        p.drawRoundedRect(r, 7 if not T.NUEVA else 9, 7 if not T.NUEVA else 9)
        p.setFont(self._ft)
        p.setPen(QColor(T.TEXT))
        p.drawText(r, int(Qt.AlignmentFlag.AlignCenter), self.tecla)
        p.setFont(self._fq)
        p.setPen(mix(QColor(T.MUTED), QColor(T.TEXT), self._enc))
        x = r.right() + 9
        p.drawText(QRectF(x, 0, self.width() - x, 30), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                   QFontMetricsF(self._fq).elidedText(self.que, Qt.TextElideMode.ElideRight, self.width() - x))


class Teclas(QWidget):
    """Una fila de atajos («Clic» elige · «Doble clic» grande…), en vez de un renglón de instrucciones."""

    def __init__(self, pares, parent=None):
        super().__init__(parent)
        self.pares = list(pares)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        for tecla, que in self.pares:
            t = Tecla(tecla, que)
            t.setFixedWidth(round(t._w + 12 + QFontMetricsF(t._fq).horizontalAdvance(que)) + 4)
            lay.addWidget(t)
        lay.addStretch(1)

    def text(self) -> str:
        return " · ".join(f"{a}: {b}" for a, b in self.pares)


class Puntos(_Vivo, QWidget):
    """En qué página se está: el punto de la actual se estira y se desliza a la siguiente."""

    def __init__(self, n: int, parent=None):
        super().__init__(parent)
        self.n, self._i = n, 0.0
        self.setFixedSize(n * 16 + 14, 10)

    def ve(self, i: int) -> None:
        self._va("_i", float(i), 320, rebote=1.2)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        x = 1.0
        for j in range(self.n):
            k = max(0.0, 1 - abs(self._i - j))
            p.setBrush(mix(QColor(T.BORDER_HI), QColor(T.ACCENT), k))
            p.drawRoundedRect(QRectF(x, 1.5, 7 + 14 * k, 7), 3.5, 3.5)
            x += 7 + 14 * k + 8


class Escenario(_Vivo, QWidget):
    """Una escena grande que se repite; al cambiar de página, la de antes sale por la izquierda y la nueva entra por la derecha."""

    def __init__(self, escenas, parent=None):
        super().__init__(parent)
        self.escenas, self.i, self.antes, self._paso = list(escenas), 0, None, 1.0
        self.setMinimumHeight(132)
        self._t0 = time.monotonic()
        self._reloj = anim.frame_timer(self, 16, self.update)

    def ve(self, i: int) -> None:
        if i != self.i:
            self.antes, self.i, self._paso, self._t0 = self.i, i, 0.0, time.monotonic()
            self._va("_paso", 1.0, 420)

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        if not T.reduce_motion():
            self._reloj.start()

    def hideEvent(self, e):  # noqa: N802
        self._reloj.stop()
        super().hideEvent(e)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = time.monotonic() - self._t0 if not T.reduce_motion() else 0.0
        r, k = QRectF(self.rect()), self._paso
        for i, dx, a in ((self.antes, -k, 1 - k), (self.i, 1 - k, k)):
            if i is None or a <= 0.01:
                continue
            p.save()
            p.setOpacity(a)
            p.translate(dx * 120, 0)
            self.escenas[i](p, r, t)
            p.restore()


def escena_dibujo(nombre: str, lado: float = 96):
    """Una escena con uno de los dibujos, en grande."""
    dura = DIBUJOS[nombre][1]

    def pon(p, r, t):
        u = t / (dura * 1.3)
        pinta(p, nombre, r.center().x(), r.center().y(), lado, QColor("#C6CAD3"), QColor(T.ACCENT), u % 1.0 if t else 0.0)
    return pon


def escena_memoria(p, r, t) -> None:
    """De la memoria a la carpeta: las fotos cruzan una detrás de otra."""
    gris, lima, cx, cy, lejos = QColor("#C6CAD3"), QColor(T.ACCENT), r.center().x(), r.center().y(), 118.0
    for i in range(4):
        u = ((t / 2.6 if t else 0.12) + i / 4) % 1.0
        L = _Lapiz(p, cx - lejos + 2 * lejos * u, cy - 16 * math.sin(math.pi * u), 30, lima, lima)
        L.rec(0, 0, 1.3, 1.0, 0.18, relleno=0.22, a=min(1.0, 7 * u, 7 * (1 - u)))
    for x, f in ((-lejos, _tarjeta_), (lejos, _carpeta_)):
        L = _Lapiz(p, cx + x, cy, 84, gris, lima)
        q = L.pt(0, 0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(QRectF(q.x() - 40, q.y() - 34, 80, 68), 10, 10)      # (lo que llega se mete dentro)
        f(L, 0, 0, 1.45)


def escena_pasos(p, r, t) -> None:
    """Los 8 pasos en fila: la luz los recorre y cada uno despierta a su paso."""
    from rawflow import stepicons
    n, ancho = 8, min(r.width() - 40, 440.0)
    y, x0 = r.center().y(), r.center().x() - ancho / 2
    u = (t % 3.4) / 2.6 * (n - 1) if t else 0.0
    p.setPen(QPen(QColor(T.BORDER_HI), 2))
    p.drawLine(QPointF(x0, y), QPointF(x0 + ancho, y))
    for i in range(n):
        x = x0 + ancho * i / (n - 1)
        k = max(0.0, 1 - abs(u - i) / 1.1)
        p.setPen(QPen(mix(QColor(T.BORDER_HI), QColor(T.ACCENT), k), 1.4))
        p.setBrush(QColor(T.BG))
        z = 20 + 3 * k
        p.drawRoundedRect(QRectF(x - z, y - z, 2 * z, 2 * z), 12, 12)
        stepicons.paint(p, i, x, y, 21 + 3 * k, mix(QColor("#8B909B"), QColor(T.ACCENT), k), t, k > 0.05)


# ------------------------------------------------------------------------------------------------------------------ la página
class Columnas(QWidget):
    """Dos columnas de tarjetas; si no caben (ventana estrecha), una debajo de otra."""

    CABEN = 640

    def __init__(self, n: int = 2, parent=None):
        super().__init__(parent)
        self.setObjectName("setPage")
        self.lay = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(14)
        self.cols: list[QVBoxLayout] = []
        for _ in range(n):
            c = QVBoxLayout()
            c.setSpacing(10)
            self.lay.addLayout(c, 1)
            self.cols.append(c)

    def cierra(self) -> None:
        """Todas las tarjetas puestas: lo que sobre, abajo."""
        for c in self.cols:
            c.addStretch(1)

    def _mira(self) -> None:
        d = QBoxLayout.Direction.LeftToRight if self.width() >= self.CABEN else QBoxLayout.Direction.TopToBottom
        if self.isVisible() and self.lay.direction() != d:       # (antes de verse mide 100 px: no cuenta)
            self.lay.setDirection(d)

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self._mira()

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        self._mira()


class Entrada(QWidget):
    """La página que llega: una foto de ella encima, partida en sus piezas, que entran una tras otra desde donde vino la pestaña. No mueve
    nada de verdad (ni recoloca ni pide tamaños): al acabar se quita y debajo está la página."""

    DUR, PASO, LEJOS = 0.34, 0.03, 26

    def __init__(self, vista: QWidget, piezas_: list[QWidget], abajo: bool = True, antes=None):
        super().__init__(vista)
        self.antes = antes                               # la página de la que se viene: se va mientras esta llega
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, not T.NUEVA)
        self.foto = vista.grab()
        self.signo = 1 if abajo else -1
        marco = vista.rect()
        trozos = []
        for w in piezas_:
            r = QRect(w.mapTo(vista, w.rect().topLeft()), w.size()).intersected(marco)
            if w.isVisible() and not r.isEmpty():
                trozos.append(r)
        trozos.sort(key=lambda r: (r.top(), r.left()))
        self.trozos = trozos if abajo else trozos[::-1]
        self.setGeometry(marco)
        self.t0 = time.monotonic()
        self.reloj = anim.frame_timer(self, 16, self._tic)
        self.show()
        self.raise_()
        self.reloj.start()

    def _tic(self) -> None:
        if time.monotonic() - self.t0 > self.DUR + self.PASO * len(self.trozos):
            self.reloj.stop()
            self.hide()
            self.deleteLater()
        else:
            self.update()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        if T.NUEVA:                                      # (el negro de la pieza, y sin salirse de su esquina redonda)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            c = QPainterPath()
            c.addRoundedRect(QRectF(self.rect()).adjusted(-90, -90, 0, 0), 40, 40)
            p.fillPath(c, QColor(T.BG))
        else:
            p.fillRect(self.rect(), QColor(T.SURFACE_2))
        d = self.foto.devicePixelRatio()
        t = time.monotonic() - self.t0
        if self.antes is not None and t < 0.13:
            p.setOpacity(1 - t / 0.13)
            p.drawPixmap(QPointF(0, -self.signo * 60 * t), self.antes)
        for i, r in enumerate(self.trozos):
            k = _sale((t - self.PASO * i) / self.DUR)
            if k <= 0:
                continue
            p.setOpacity(k)
            p.drawPixmap(QRectF(r).translated(0, self.signo * self.LEJOS * (1 - k)), self.foto,
                         QRectF(r.x() * d, r.y() * d, r.width() * d, r.height() * d))


def sale(vista: QWidget):
    """La foto de la página que se va (para `entra`), o None si no hay que moverla."""
    return None if T.reduce_motion() or not vista.isVisible() else vista.grab()


def entra(vista: QWidget, piezas_, abajo: bool = True, antes=None) -> None:
    """La página de `vista` acaba de cambiar: que sus piezas lleguen. Con «Reducir movimiento», ya está puesta."""
    for viejo in vista.findChildren(Entrada, options=Qt.FindChildOption.FindDirectChildrenOnly):
        viejo.reloj.stop()
        viejo.hide()
        viejo.deleteLater()
    if T.reduce_motion() or not vista.isVisible():
        return
    piezas_ = [w for w in piezas_ if w is not None]
    for _ in range(2):                                   # (al cambiar de ancho, las columnas se recolocan y piden otra vuelta)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
    if piezas_:
        Entrada(vista, piezas_, abajo, antes)


# ------------------------------------------------------------------------------------------------------------------ el disco de destino
class Disco(_Vivo, QWidget):
    """El disco donde irá el evento, de un vistazo: lo ocupado (gris), lo que ocupará el evento (crece hasta su sitio: lima si sobra, ámbar
    si va justo, rojo si no cabe) y lo que queda. Debajo, la letra y lo que queda libre; lo demás, en su globo de ayuda."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(380, 36)
        self._lleno = self._evento = 0.0
        self._texto, self.color = "", T.ACCENT

    def text(self) -> str:
        return self._texto

    def pon(self, total: float, libre: float, evento: float, texto: str, color: str = "", ayuda: str = "") -> None:
        """`total` = 0: no se encuentra el disco (solo el texto)."""
        self._texto, self.color = texto, color or T.ACCENT
        self.setToolTip(ayuda)
        self.setAccessibleName(f"{texto}. {ayuda}")
        lleno = max(0.0, min(1.0, 1 - libre / total)) if total else 0.0
        self._va("_lleno", lleno, 420)
        self._va("_evento", max(0.012 if evento > 0 else 0.0, min(1.0 - lleno, evento / total)) if total else 0.0, 620)
        self.hay = bool(total)
        self.update()

    hay = True

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        k, self._evento = self._evento, 0.0
        self._va("_evento", k, 700)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = float(self.width())
        if self.hay:
            pista = QRectF(0, 5, w, 6)
            c = QPainterPath()
            c.addRoundedRect(pista, 3, 3)
            p.setClipPath(c)
            p.fillRect(pista, QColor("#2A2A2E" if T.NUEVA else "#2A2F3A"))
            x = w * self._lleno
            p.fillRect(QRectF(0, 5, max(0.0, x - 1.5), 6), QColor("#6E6E76" if T.NUEVA else "#5A6172"))
            p.fillRect(QRectF(x, 5, w * self._evento, 6), QColor(self.color))
            p.setClipping(False)
        p.setFont(font(13, QFont.Weight.Medium, tnum=True))
        p.setPen(QColor(T.MUTED if self.color == T.ACCENT else self.color))
        p.drawText(QRectF(0, 15, w, 20), int(Qt.AlignmentFlag.AlignCenter),
                   QFontMetricsF(p.font()).elidedText(self._texto, Qt.TextElideMode.ElideMiddle, w))


__all__ = ["DIBUJOS", "pinta", "Dibujo", "DibujoPaso", "Engrane", "Tecla", "Yema", "Fila", "Explica", "Camino", "Tiempo", "Rodillo", "Descifra", "Loseta", "BotonAbre",
           "Columnas", "Entrada", "sale", "entra", "Disco", "Insignia",
           "Teclas", "Puntos", "Escenario", "escena_dibujo", "escena_memoria", "escena_pasos"]
