"""Iconos de los 8 pasos, dibujados a mano (29-nov-2026, pedido: «mejora los iconos de cada paso y las animaciones»).

Antes eran iconos genéricos de una librería (Phosphor). Ahora cada paso tiene el suyo, del mismo trazo, y se MUEVE
mientras ese paso trabaja (t = segundos; anim=False lo deja quieto, p. ej. con «Reducir movimiento»):
  1 Mover          memoria → bandeja: la flecha baja una y otra vez
  2 Selección IA   destellos: el grande late y el pequeño parpadea
  3 DxO            diafragma: las láminas giran
  4 Imagen AI      varita mágica: las chispas de la punta se encienden por turnos
  5 Retouch4me     cara en el visor: el visor enfoca (entra y sale)
  6 Luminar        sol en el horizonte: los rayos laten y el sol sube un poco
  7 CineSlide      fotograma de película: la película corre y el «play» late
  8 JPEGmini       foto con flechas que la aprietan: la foto se encoge y vuelve (pesa menos, misma foto)
Se usan en la ventana (StepIcon, en cada paso) y en la pantalla de proceso (paint()). Solo QPainter: nada que cargar.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from rawflow import theme as T


def _pen(c: QColor, w: float) -> QPen:
    return QPen(c, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


def _star(cx: float, cy: float, r: float) -> QPainterPath:
    """Destello de 4 puntas (lados curvos hacia dentro)."""
    p = QPainterPath()
    p.moveTo(cx, cy - r)
    for ax, ay in ((r, 0), (0, r), (-r, 0), (0, -r)):
        p.quadTo(cx, cy, cx + ax, cy + ay)
    p.closeSubpath()
    return p


def _wave(t: float, speed: float = 1.0, phase: float = 0.0) -> float:
    """0..1 suave."""
    return 0.5 + 0.5 * math.sin((t * speed + phase) * 2 * math.pi)


BRIDGE = 8                               # (20-dic-2026) icono propio de Adobe Bridge (paso 4, mientras exporta)


def paint(p: QPainter, step: int, cx: float, cy: float, size: float, color, t: float = 0.0,
          anim: bool = False) -> None:
    """Icono del paso `step` (0-7) centrado en (cx, cy), de `size` px de lado, del color dado."""
    c = QColor(color)
    s = size / 2.0                       # medio lado: el dibujo va de -1 a 1
    w = max(1.2, size * 0.085)           # grosor del trazo
    t = t if anim else 0.0
    X = lambda v: cx + v * s             # noqa: E731
    Y = lambda v: cy + v * s             # noqa: E731
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(c, w))
    if step == 0:                        # MOVER: flecha que baja a la bandeja
        tray = QPainterPath()
        tray.moveTo(X(-0.85), Y(0.3))
        tray.lineTo(X(-0.85), Y(0.85))
        tray.lineTo(X(0.85), Y(0.85))
        tray.lineTo(X(0.85), Y(0.3))
        p.drawPath(tray)
        ph = (t * 0.9) % 1.0 if anim else 0.55
        dy = -0.35 + 0.45 * (1 - (1 - ph) ** 2)        # baja frenando
        a = 1.0 if not anim else min(1.0, ph / 0.15, (1 - ph) / 0.2 + 0.25)
        cc = QColor(c)
        cc.setAlphaF(c.alphaF() * max(0.0, min(1.0, a)))
        p.setPen(_pen(cc, w))
        p.drawLine(QPointF(X(0), Y(-0.75 + dy)), QPointF(X(0), Y(0.35 + dy)))
        head = QPainterPath()
        head.moveTo(X(-0.38), Y(-0.02 + dy))
        head.lineTo(X(0), Y(0.38 + dy))
        head.lineTo(X(0.38), Y(-0.02 + dy))
        p.drawPath(head)
    elif step == 2:                      # SELECCIÓN IA: destellos (7-dic-2026: paso 3, tras DxO)
        k1 = 0.9 + 0.12 * _wave(t, 0.9)
        k2 = 0.55 + 0.45 * _wave(t, 1.3, 0.35)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawPath(_star(X(-0.15), Y(0.12), 0.78 * s * k1))
        cc = QColor(c)
        cc.setAlphaF(c.alphaF() * (0.55 + 0.45 * k2) if anim else c.alphaF())
        p.setBrush(cc)
        p.drawPath(_star(X(0.6), Y(-0.6), 0.34 * s * (k2 if anim else 1.0)))
        p.drawEllipse(QPointF(X(0.62), Y(0.62)), 0.09 * s, 0.09 * s)
    elif step == 1:                      # DxO: diafragma (7-dic-2026: paso 2)
        R = 0.86 * s
        p.drawEllipse(QPointF(cx, cy), R, R)
        clip = QPainterPath()
        clip.addEllipse(QPointF(cx, cy), R, R)
        p.setClipPath(clip)
        rot = math.radians(t * 50) if anim else 0.0
        ri = 0.36 * R                    # abertura del centro (hexágono) y una lámina desde cada vértice hasta el borde
        p.setPen(_pen(c, w * 0.85))
        for k in range(6):
            a = rot + k * math.pi / 3
            ux, uy, vx, vy = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
            h = ri * math.tan(math.pi / 6)
            x0, y0 = cx + ri * ux - h * vx, cy + ri * uy - h * vy
            p.drawLine(QPointF(x0, y0), QPointF(x0 + 2.2 * R * vx, y0 + 2.2 * R * vy))
        p.setClipping(False)
    elif step == 3:                      # IMAGEN AI: varita mágica
        p.setPen(_pen(c, w * 1.25))
        p.drawLine(QPointF(X(-0.78), Y(0.78)), QPointF(X(0.25), Y(-0.25)))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        sparks = ((0.62, -0.62, 0.34, 0.0), (0.78, 0.12, 0.2, 0.33), (-0.1, -0.78, 0.2, 0.66))
        for x, y, r, ph in sparks:
            k = (0.35 + 0.65 * _wave(t, 1.1, ph)) if anim else 1.0
            p.drawPath(_star(X(x), Y(y), r * s * k))
    elif step == BRIDGE:                 # (20-dic-2026, MEJORAS-400 nº 3) ADOBE BRIDGE exportando: hoja con flecha que sale
        hoja = QPainterPath()
        hoja.moveTo(X(0.15), Y(-0.85))
        hoja.lineTo(X(-0.75), Y(-0.85))
        hoja.lineTo(X(-0.75), Y(0.85))
        hoja.lineTo(X(0.45), Y(0.85))
        hoja.lineTo(X(0.45), Y(0.35))
        p.drawPath(hoja)
        ph = (t * 0.8) % 1.0 if anim else 0.6
        dx = 0.25 * (1 - (1 - ph) ** 2)                 # la flecha sale hacia la derecha frenando
        p.drawLine(QPointF(X(-0.3 + dx), Y(-0.1)), QPointF(X(0.55 + dx), Y(-0.1)))
        punta = QPainterPath()
        punta.moveTo(X(0.22 + dx), Y(-0.42))
        punta.lineTo(X(0.58 + dx), Y(-0.1))
        punta.lineTo(X(0.22 + dx), Y(0.22))
        p.drawPath(punta)
    elif step == 4:                      # RETOUCH4ME: cara en el visor
        k = 1.0 + (0.09 * (_wave(t, 0.8) - 0.5) * 2 if anim else 0.0)
        L, e = 0.34, 0.88 * k
        for sx in (-1, 1):
            for sy in (-1, 1):
                br = QPainterPath()
                br.moveTo(X(sx * e), Y(sy * (e - L)))
                br.lineTo(X(sx * e), Y(sy * e))
                br.lineTo(X(sx * (e - L)), Y(sy * e))
                p.drawPath(br)
        p.setPen(_pen(c, w * 0.9))
        p.drawEllipse(QPointF(X(0), Y(-0.02)), 0.42 * s, 0.46 * s)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        for ex in (-0.15, 0.15):
            p.drawEllipse(QPointF(X(ex), Y(-0.1)), 0.06 * s, 0.06 * s)
        p.setPen(_pen(c, w * 0.75))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(X(-0.18), Y(-0.02), 0.36 * s, 0.24 * s), 200 * 16, 140 * 16)
    elif step == 5:                      # LUMINAR: sol en el horizonte
        rise = 0.06 * _wave(t, 0.5) if anim else 0.0
        hy = 0.5
        p.drawLine(QPointF(X(-0.92), Y(hy)), QPointF(X(0.92), Y(hy)))
        clip = QPainterPath()
        clip.addRect(QRectF(cx - s * 1.2, cy - s * 1.2, s * 2.4, (hy + 1.2) * s - w * 0.6))
        p.setClipPath(clip)
        p.drawEllipse(QPointF(X(0), Y(hy - rise)), 0.42 * s, 0.42 * s)
        p.setClipping(False)
        for k in range(5):
            a = math.radians(180 + 22.5 + k * 33.75)
            ln = 0.2 + (0.08 * _wave(t, 1.2, k * 0.2) if anim else 0.04)
            r0 = 0.6
            p.drawLine(QPointF(X(r0 * math.cos(a)), Y(hy - rise + r0 * math.sin(a))),
                       QPointF(X((r0 + ln) * math.cos(a)), Y(hy - rise + (r0 + ln) * math.sin(a))))
    elif step == 6:                      # CINESLIDE: película con «play»
        rect = QRectF(X(-0.9), Y(-0.68), 1.8 * s, 1.36 * s)
        p.drawRoundedRect(rect, 0.16 * s, 0.16 * s)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 0.16 * s, 0.16 * s)
        p.setClipPath(clip)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        off = ((t * 0.6) % 1.0) * 0.45 if anim else 0.0
        hole = 0.13 * s
        for row in (-0.5, 0.5):
            x = -1.15 + off
            while x < 1.0:
                p.drawRoundedRect(QRectF(X(x), Y(row) - hole / 2, hole * 1.1, hole), hole * 0.25, hole * 0.25)
                x += 0.45
        p.setClipping(False)
        k = 1.0 + (0.12 * _wave(t, 1.0) if anim else 0.0)
        tri = QPainterPath()
        tri.moveTo(X(-0.16 * k), Y(-0.24 * k))
        tri.lineTo(X(0.26 * k), Y(0))
        tri.lineTo(X(-0.16 * k), Y(0.24 * k))
        tri.closeSubpath()
        p.drawPath(tri)
    elif step == 7:                      # JPEGMINI: foto (montaña y sol) que las flechas aprietan
        k = 1.0 - (0.14 * _wave(t, 0.8) if anim else 0.0)
        hw, hh = 0.56 * k, 0.44 * k
        rect = QRectF(X(-hw), Y(-hh), 2 * hw * s, 2 * hh * s)
        p.drawRoundedRect(rect, 0.1 * s, 0.1 * s)
        hill = QPainterPath()
        hill.moveTo(X(-hw), Y(hh * 0.55))
        hill.lineTo(X(-hw * 0.3), Y(-hh * 0.05))
        hill.lineTo(X(hw * 0.15), Y(hh * 0.4))
        hill.lineTo(X(hw * 0.45), Y(hh * 0.15))
        hill.lineTo(X(hw), Y(hh * 0.5))
        p.setPen(_pen(c, w * 0.8))
        p.drawPath(hill)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawEllipse(QPointF(X(hw * 0.42), Y(-hh * 0.45)), 0.09 * s * k, 0.09 * s * k)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(_pen(c, w))
        for sx, sy in ((-1, -1), (1, 1)):    # dos flechas en diagonal, hacia el centro
            tip = (sx * (hw + 0.05), sy * (hh + 0.05))
            p.drawLine(QPointF(X(sx * 0.98), Y(sy * 0.98)), QPointF(X(tip[0]), Y(tip[1])))
            p.drawLine(QPointF(X(tip[0]), Y(tip[1])), QPointF(X(tip[0] + sx * 0.24), Y(tip[1])))
            p.drawLine(QPointF(X(tip[0]), Y(tip[1])), QPointF(X(tip[0]), Y(tip[1] + sy * 0.24)))
    p.restore()


class StepIcon(QWidget):
    """El icono de un paso en la ventana: toma el color de su estado y se mueve solo mientras su paso trabaja."""

    def __init__(self, step: int, size: int = 20, parent=None):
        super().__init__(parent)
        self.step, self.side = step, size
        self.setFixedSize(size, size)
        self.color = QColor("#5B606B")
        self.anim = False
        self._t0 = 0.0
        self._pop = 1.0
        from rawflow.anim import frame_timer
        self.timer = frame_timer(self, 33, self.update)    # (de precisión en Windows: el icono no da tironcitos)
        self.pop_timer = QTimer(self, interval=16, timeout=self._pop_step)
        self._pop_t = 0.0

    def set_state(self, color, running: bool, pop: bool = False):
        import time
        self.color = QColor(color)
        moving = running and not T.reduce_motion()
        if moving and not self.anim:
            self._t0 = time.monotonic()
        self.anim = moving
        if moving and self.isVisible():        # oculto (la ventana, durante el evento): no gira el temporizador
            self.timer.start()
        else:
            self.timer.stop()
        if pop and not T.reduce_motion() and self.isVisible():
            self._pop_t = time.monotonic()
            self.pop_timer.start()
        self.update()

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        if self.anim:
            self.timer.start()

    def hideEvent(self, e):  # noqa: N802
        super().hideEvent(e)
        self.timer.stop()

    def _pop_step(self):
        import time
        a = (time.monotonic() - self._pop_t) / 0.45
        if a >= 1:
            self._pop = 1.0
            self.pop_timer.stop()
        else:
            self._pop = 1.0 + 0.35 * math.sin(a * math.pi) * (1 - a)
        self.update()

    def paintEvent(self, _):  # noqa: N802
        import time
        p = QPainter(self)
        t = time.monotonic() - self._t0 if self.anim else 0.0
        sz = self.side * 0.86 * self._pop
        paint(p, self.step, self.width() / 2, self.height() / 2, sz, self.color, t, self.anim)
        p.end()
