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
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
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


# ---------------------------------------------------------------- en grande: cada paso cuenta lo que hace (22-dic-2026)
# El usuario: «mejora las animaciones de cada paso y sus barras de progreso». Los iconos de paint() valen a 20 px, pero en
# el anillo grande de la pantalla de proceso los ocho se movían casi igual (un latido) y no se distinguía qué hacía cada
# uno. scene() dibuja una escena corta en bucle, en dos tonos: el lima y el color del paso.
def _seg(u: float, a: float, b: float) -> float:
    """El tramo [a, b] del bucle, de 0 a 1 (0 antes, 1 después)."""
    return 0.0 if u <= a else 1.0 if u >= b else (u - a) / (b - a)


def _out(x: float) -> float:
    return 1 - (1 - x) ** 3


def _inout(x: float) -> float:
    return x * x * (3 - 2 * x)


def _over(x: float) -> float:
    """Llega pasándose un poco y se asienta."""
    return 1 + 2.70158 * (x - 1) ** 3 + 1.70158 * (x - 1) ** 2


def _a(c: QColor, k: float) -> QColor:
    q = QColor(c)
    q.setAlphaF(c.alphaF() * max(0.0, min(1.0, k)))
    return q


def scene(p: QPainter, step: int, cx: float, cy: float, size: float, color, color2=None, t: float = 0.0,
          anim: bool = False) -> None:
    """La escena del paso `step` (0-7 o BRIDGE) centrada en (cx, cy), en `size` px. `color2`: el tono del paso.
    anim=False: una pose fija que se entiende igual (con «Reducir movimiento» o el ahorro del Mac)."""
    c = QColor(color)
    d = QColor(color2) if color2 is not None else QColor(color)
    s = size / 2.0
    w = max(1.4, size * 0.055)
    X = lambda v: cx + v * s             # noqa: E731
    Y = lambda v: cy + v * s             # noqa: E731
    none, nob = Qt.PenStyle.NoPen, Qt.BrushStyle.NoBrush

    def foto(x, y, k=1.0, a=1.0, giro=0.0, col=c, relleno=0.16):
        """Una foto pequeña (marco, montaña y sol) con su centro en (x, y)."""
        if a <= 0.01 or k <= 0.02:
            return
        hw, hh = 0.42 * k * s, 0.31 * k * s
        p.save()
        p.translate(X(x), Y(y))
        if giro:
            p.rotate(giro)
        p.setPen(_pen(_a(col, a), w * 0.9))
        p.setBrush(_a(col, a * relleno))
        p.drawRoundedRect(QRectF(-hw, -hh, 2 * hw, 2 * hh), 0.09 * s * k, 0.09 * s * k)
        p.setBrush(nob)
        p.setPen(_pen(_a(col, a), w * 0.7))
        m = QPainterPath(QPointF(-hw * 0.72, hh * 0.62))
        m.lineTo(-hw * 0.2, -hh * 0.12)
        m.lineTo(hw * 0.2, hh * 0.42)
        m.lineTo(hw * 0.42, hh * 0.16)
        m.lineTo(hw * 0.74, hh * 0.62)
        p.drawPath(m)
        p.setPen(none)
        p.setBrush(_a(col, a))
        p.drawEllipse(QPointF(hw * 0.42, -hh * 0.42), hh * 0.17, hh * 0.17)
        p.restore()

    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(nob)
    p.setPen(_pen(c, w))
    if step == 0:                        # MOVER: las fotos caen una tras otra y la bandeja acusa el golpe
        T_ = 1.7
        golpe = 0.0
        for k in (0, 1):
            u = ((t / T_ + k * 0.5) % 1.0) if anim else (0.42 if k == 0 else 2.0)
            if u > 1:
                continue
            y = -0.98 + 1.22 * _seg(u, 0.0, 0.5) ** 2                 # cae acelerando…
            foto(0, y, 0.86, _seg(u, 0.0, 0.12) * (1 - _seg(u, 0.5, 0.66)), 0.0, d, 0.22)
            if 0.48 < u < 0.8:                                        # …y la bandeja baja y vuelve
                golpe = max(golpe, math.sin(math.pi * _seg(u, 0.48, 0.8)))
        dy = 0.09 * golpe
        b = QPainterPath(QPointF(X(-0.86), Y(0.26 + dy)))
        b.lineTo(X(-0.86), Y(0.84 + dy))
        b.lineTo(X(0.86), Y(0.84 + dy))
        b.lineTo(X(0.86), Y(0.26 + dy))
        p.setPen(_pen(c, w * 1.15))
        p.drawPath(b)
        p.setPen(_pen(_a(d, 0.55 + 0.45 * golpe), w * 0.9))
        for k, yy in enumerate((0.62, 0.46)):                         # las que ya están dentro
            p.drawLine(QPointF(X(-0.52 + 0.06 * k), Y(yy + dy)), QPointF(X(0.52 - 0.06 * k), Y(yy + dy)))
    elif step == 1:                      # DxO: el diafragma abre y cierra, y al abrirse la foto queda sin ruido
        u = (t / 3.4) % 1.0 if anim else 0.42
        ab = _inout(_seg(u, 0.04, 0.42)) * (1 - _inout(_seg(u, 0.72, 0.98)))
        R = 0.88 * s
        ri = (0.20 + 0.36 * ab) * R
        rot = math.radians(28 * ab + (t * 9 if anim else 0.0))
        p.setPen(none)
        p.setBrush(_a(d, 0.10 + 0.22 * ab))                           # la luz que entra
        p.drawEllipse(QPointF(cx, cy), ri * 1.12, ri * 1.12)
        limpio = _seg(u, 0.34, 0.62)
        for k in range(12):                                           # el grano, que se va apagando
            an, rr = k * 2.399, ri * 0.92 * math.sqrt((k + 0.6) / 12)
            pt = QPointF(cx + rr * math.cos(an), cy + rr * math.sin(an))
            p.setBrush(_a(d, (0.95 - 0.35 * (k % 3) / 2) * (1 - _seg(limpio, k / 18, k / 18 + 0.35))))
            p.drawEllipse(pt, w * 0.42, w * 0.42)
        p.setBrush(nob)
        p.setPen(_pen(c, w * 1.1))
        p.drawEllipse(QPointF(cx, cy), R, R)
        clip = QPainterPath()
        clip.addEllipse(QPointF(cx, cy), R, R)
        p.setClipPath(clip)
        p.setPen(_pen(c, w * 0.95))
        h = ri * math.tan(math.pi / 6)
        for k in range(6):
            an = rot + k * math.pi / 3
            ux, uy, vx, vy = math.cos(an), math.sin(an), -math.sin(an), math.cos(an)
            x0, y0 = cx + ri * ux - h * vx, cy + ri * uy - h * vy
            p.drawLine(QPointF(x0, y0), QPointF(x0 + 2.2 * R * vx, y0 + 2.2 * R * vy))
        p.setClipping(False)
    elif step == 2:                      # SELECCIÓN IA: mira cada foto y decide (✓ se queda, ✗ se aparta)
        T_ = 2.3
        n, u = (int(t / T_), (t / T_) % 1.0) if anim else (0, 0.66)
        mala = n % 3 == 2
        entra, sale = _out(_seg(u, 0.0, 0.16)), _seg(u, 0.82, 1.0) ** 2
        x = -0.75 * (1 - entra) + (0.0 if mala else 0.8 * sale)
        y = 0.08 + (0.75 * sale if mala else 0.0)
        al = entra * (1 - sale)
        foto(x, y, 1.55, al, 16 * sale if mala else 0.0)
        lee = _seg(u, 0.18, 0.5)
        if 0 < lee < 1:                                               # la línea que la recorre
            yy = y + (-0.44 + 0.88 * _inout(lee))
            g = QLinearGradient(0, Y(yy - 0.26), 0, Y(yy))
            g.setColorAt(0, _a(d, 0.0))
            g.setColorAt(1, _a(d, 0.55))
            p.fillRect(QRectF(X(x - 0.62), Y(max(yy - 0.26, y - 0.44)), 1.24 * s, (yy - max(yy - 0.26, y - 0.44)) * s), g)
            p.setPen(_pen(d, w))
            p.drawLine(QPointF(X(x - 0.7), Y(yy)), QPointF(X(x + 0.7), Y(yy)))
        v = _seg(u, 0.52, 0.66)
        if v > 0:                                                     # el veredicto, con un saltito
            col, r = QColor(T.DANGER if mala else T.OK), 0.3 * s * max(0.01, _over(v))
            bx, by = X(x + 0.56), Y(y + 0.42)
            p.setPen(none)
            p.setBrush(_a(col, al))
            p.drawEllipse(QPointF(bx, by), r, r)
            p.setPen(_pen(_a(QColor(T.BG), al), w))
            if mala:
                q = r * 0.36
                p.drawLine(QPointF(bx - q, by - q), QPointF(bx + q, by + q))
                p.drawLine(QPointF(bx - q, by + q), QPointF(bx + q, by - q))
            else:
                p.drawPolyline([QPointF(bx - r * 0.42, by + r * 0.02), QPointF(bx - r * 0.1, by + r * 0.34),
                                QPointF(bx + r * 0.44, by - r * 0.3)])
        p.setPen(none)
        p.setBrush(d)
        p.drawPath(_star(X(0.74), Y(-0.74), 0.26 * s * (0.72 + 0.28 * _wave(t, 0.9) if anim else 1.0)))
    elif step == 3:                      # IMAGEN AI: la varita se mueve y suelta chispas
        u = (t / 2.4) % 1.0 if anim else 0.0
        gi = 13 * math.sin(2 * math.pi * u)
        px, py = X(-0.74), Y(0.78)
        p.save()
        p.translate(px, py)
        p.rotate(gi)
        L = 1.36 * s
        k = math.sqrt(0.5)
        p.setPen(_pen(c, w * 1.7))
        p.drawLine(QPointF(0, 0), QPointF(L * 0.72 * k, -L * 0.72 * k))
        p.setPen(_pen(d if d != c else c, w * 1.7))
        p.drawLine(QPointF(L * 0.84 * k, -L * 0.84 * k), QPointF(L * k, -L * k))
        p.restore()
        an = math.radians(gi - 45)
        tx, ty = px + L * 1.1 * math.cos(an), py + L * 1.1 * math.sin(an)
        p.setPen(none)
        if anim:
            for k in range(7):                                        # cada chispa nace en la punta y se va
                v = (t / 1.5 + k / 7) % 1.0
                a2 = math.radians(-150 + 41 * ((k * 3) % 7)) + 0.4 * v
                dist = (0.14 + 0.62 * _out(v)) * s
                p.setBrush(_a(c if k % 2 else QColor(T.TEXT), (1 - v) ** 0.7))
                p.drawPath(_star(tx + dist * math.cos(a2), ty + dist * math.sin(a2) + 0.16 * s * v * v,
                                 (0.2 if k % 2 else 0.14) * s * math.sin(math.pi * min(1.0, 0.18 + v * 0.82))))
            p.setBrush(c)
            p.drawPath(_star(tx, ty, (0.24 + 0.08 * _wave(t, 1.6)) * s))
        else:
            p.setBrush(c)
            for x, y, r in ((0.55, -0.55, 0.34), (0.8, 0.12, 0.2), (-0.12, -0.78, 0.2)):
                p.drawPath(_star(X(x), Y(y), r * s))
    elif step == BRIDGE:                 # BRIDGE: de la carpeta salen los JPEG, uno tras otro
        carpeta = QPainterPath(QPointF(X(0.05), Y(-0.62)))
        for x, y in ((-0.2, -0.62), (-0.34, -0.82), (-0.86, -0.82), (-0.86, 0.72), (0.05, 0.72)):
            carpeta.lineTo(X(x), Y(y))
        p.setPen(_pen(c, w * 1.1))
        p.drawPath(carpeta)
        for k in (0, 1):                                              # (dos a la vez: con tres se amontonaban)
            u = (t / 2.0 + k / 2) % 1.0 if anim else (0.55 if k == 0 else 2.0)
            if u <= 1:
                foto(-0.62 + 1.42 * u ** 1.25, -0.02, 0.86, _seg(u, 0.0, 0.18) * (1 - _seg(u, 0.8, 1.0)), 0.0, d, 0.25)
    elif step == 4:                      # RETOUCH4ME: el visor enfoca y la pasada va dejando la piel limpia
        u = (t / 3.0) % 1.0 if anim else 0.9
        foco = _over(_seg(u, 0.0, 0.16)) * (1 - _inout(_seg(u, 0.92, 1.0)))
        e, L = 0.98 - 0.12 * foco, 0.32
        p.setPen(_pen(c, w * 1.1))
        for sx in (-1, 1):
            for sy in (-1, 1):
                p.drawPolyline([QPointF(X(sx * e), Y(sy * (e - L))), QPointF(X(sx * e), Y(sy * e)),
                                QPointF(X(sx * (e - L)), Y(sy * e))])
        fw, fh = 0.47, 0.56
        cara = QRectF(X(-fw), Y(-fh), 2 * fw * s, 2 * fh * s)
        pasa = _inout(_seg(u, 0.18, 0.72))
        yy = -fh + 2 * fh * pasa
        p.setPen(none)
        clip = QPainterPath()
        clip.addEllipse(cara)
        p.save()
        p.setClipPath(clip)
        p.fillRect(QRectF(X(-fw), Y(-fh), 2 * fw * s, (yy + fh) * s), _a(d, 0.24))          # lo ya retocado
        p.restore()
        for mx, my in ((-0.27, 0.04), (0.29, -0.3), (0.2, 0.18), (-0.13, -0.38), (-0.06, 0.4)):   # las marcas
            v = 1 - _seg(yy, my - 0.02, my + 0.12)
            p.setBrush(_a(d, 0.95 * v * (_seg(u, 0.0, 0.12) if anim else 1.0)))
            p.drawEllipse(QPointF(X(mx), Y(my)), 0.052 * s, 0.052 * s)
        p.setBrush(nob)
        p.setPen(_pen(c, w))
        p.drawEllipse(cara)
        p.setPen(none)
        p.setBrush(c)
        ojo = 0.075 * s * (0.15 if anim and 0.80 < u < 0.835 else 1.0)          # un parpadeo al acabar
        for ex in (-0.17, 0.17):
            p.drawEllipse(QPointF(X(ex), Y(-0.1)), 0.07 * s, ojo)
        p.setBrush(nob)
        p.setPen(_pen(c, w * 0.85))
        p.drawArc(QRectF(X(-0.2), Y(-0.02), 0.4 * s, 0.3 * s), 200 * 16, 140 * 16)
        if 0 < pasa < 1:
            p.setPen(_pen(d, w))
            p.drawLine(QPointF(X(-0.72), Y(yy)), QPointF(X(0.72), Y(yy)))
        br = math.sin(math.pi * _seg(u, 0.72, 0.92))
        if br > 0.02:                                                  # y el brillo de «lista»
            p.setPen(none)
            p.setBrush(QColor(T.TEXT))
            p.drawPath(_star(X(0.42), Y(-0.44), 0.2 * s * br))
    elif step == 5:                      # LUMINAR: amanece (el sol sube, los rayos crecen) y vuelve a empezar
        u = (t / 5.0) % 1.0 if anim else 0.4
        sube = _inout(_seg(u, 0.0, 0.42)) * (1 - _inout(_seg(u, 0.72, 1.0)))
        hy = 0.52
        sy = hy + 0.12 - 0.6 * sube
        clip = QPainterPath()
        clip.addRect(QRectF(cx - s * 1.2, cy - s * 1.3, s * 2.4, (hy + 1.3) * s - w * 0.5))
        p.save()
        p.setClipPath(clip)
        luz = QRadialGradient(QPointF(X(0), Y(sy)), 1.15 * s)
        luz.setColorAt(0, _a(d, 0.42 * (0.35 + 0.65 * sube)))
        luz.setColorAt(1, _a(d, 0.0))
        p.setPen(none)
        p.setBrush(luz)
        p.drawEllipse(QPointF(X(0), Y(sy)), 1.15 * s, 1.15 * s)
        p.setPen(_pen(d, w))
        giro = t * 14 if anim else 0.0
        for k in range(12):
            an = math.radians(giro + k * 30)
            r0, ln = 0.52, (0.10 + 0.16 * sube) * (1.0 if k % 2 else 0.6)
            p.drawLine(QPointF(X(r0 * math.cos(an)), Y(sy + r0 * math.sin(an))),
                       QPointF(X((r0 + ln) * math.cos(an)), Y(sy + (r0 + ln) * math.sin(an))))
        p.setPen(_pen(c, w * 1.1))
        p.setBrush(_a(c, 0.25 + 0.35 * sube))
        p.drawEllipse(QPointF(X(0), Y(sy)), 0.37 * s, 0.37 * s)
        p.restore()
        p.setBrush(nob)
        p.setPen(_pen(c, w * 1.15))
        p.drawLine(QPointF(X(-0.95), Y(hy)), QPointF(X(0.95), Y(hy)))
        p.setPen(_pen(_a(d, 0.35 + 0.5 * sube), w * 0.9))              # el reflejo en el agua
        for k, (hw, yy) in enumerate(((0.5, 0.7), (0.28, 0.87))):
            ond = 0.05 * math.sin(t * 2.4 + k * 1.7) if anim else 0.0
            p.drawLine(QPointF(X(-hw + ond), Y(yy)), QPointF(X(hw + ond), Y(yy)))
    elif step == 6:                      # CINESLIDE: la película corre y las fotos pasan de una a otra
        rect = QRectF(X(-0.96), Y(-0.74), 1.92 * s, 1.48 * s)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 0.16 * s, 0.16 * s)
        p.save()
        p.setClipPath(clip)
        v = t / 1.7 if anim else 0.0
        pos = int(v) + _inout(_seg(v % 1.0, 0.52, 1.0))                # se queda quieta y pasa a la siguiente
        for k in range(int(pos) - 1, int(pos) + 3):
            x = (k - pos) * 1.34
            if abs(x) < 1.6:
                z = 1.14 + 0.10 * max(0.0, min(1.5, v - k + 0.48)) / 1.5  # (mientras se ve, se acerca despacio)
                foto(x, 0, z, 1.0, 0.0, d if k % 2 else c, 0.2)
        p.setPen(none)
        p.setBrush(c)
        h = 0.13 * s
        x = -1.2 - (pos * 1.34) % 0.34
        while x < 1.05:
            for yy in (-0.58, 0.58):
                p.drawRoundedRect(QRectF(X(x), Y(yy) - h / 2, h * 1.15, h), h * 0.28, h * 0.28)
            x += 0.34
        p.restore()
        p.setBrush(nob)
        p.setPen(_pen(c, w * 1.1))
        p.drawRoundedRect(rect, 0.16 * s, 0.16 * s)
    elif step == 7:                      # JPEGMINI: la aprietan, pesa menos y sigue siendo la misma foto
        u = (t / 2.6) % 1.0 if anim else 0.5
        ap = _inout(_seg(u, 0.08, 0.4)) * (1 - _over(_seg(u, 0.74, 0.96)))
        k = 1.0 - 0.3 * ap
        foto(0, -0.14, 1.62 * k, 1.0, 0.0, c, 0.12 + 0.16 * ap)
        p.setPen(_pen(d, w * 1.05))
        hw, hh = 0.68 * k, 0.5 * k
        for sx, sy_ in ((-1, -1), (1, -1), (-1, 1), (1, 1)):           # cuatro flechas, desde las esquinas
            ax, ay = sx * (hw + 0.09), -0.14 + sy_ * (hh + 0.08)
            p.drawLine(QPointF(X(ax + sx * 0.2), Y(ay + sy_ * 0.17)), QPointF(X(ax), Y(ay)))
            p.drawPolyline([QPointF(X(ax + sx * 0.15), Y(ay)), QPointF(X(ax), Y(ay)), QPointF(X(ax), Y(ay + sy_ * 0.15))])
        p.setPen(none)
        p.setBrush(_a(c, 0.18))                                        # el peso, que baja
        p.drawRoundedRect(QRectF(X(-0.66), Y(0.86), 1.32 * s, 0.13 * s), 0.065 * s, 0.065 * s)
        p.setBrush(d)
        p.drawRoundedRect(QRectF(X(-0.66), Y(0.86), 1.32 * s * (1.0 - 0.62 * max(0.0, ap)), 0.13 * s), 0.065 * s, 0.065 * s)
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
