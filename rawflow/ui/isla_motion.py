"""Los motions de cada paso (26-dic-2026, «mejora sus animaciones y agrega más motions graphics»): lo que ese programa le hace a la foto,
dibujado sobre ella con sus caras de verdad. Mover la arma por piezas, DxO la mira con una lupa que quita el ruido, la Selección
enfoca cada cara, Imagen la endereza y la encuadra, Retouch4me repasa la piel, Luminar le pasa la luz, CineSlide las amontona (su
tema se llama así) y JPEGmini la aprieta. Blanco, negro y poco más.

Cada función pinta un momento `u`, de 0 a 1, y no guarda nada: cuándo toca y cuánto dura lo dice isla_proceso.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient, QTransform

from rawflow.ui import isla_piezas as z
from rawflow.ui.isla_piezas import BLANCO, NEGRO, mezcla, tope

DURA = {1: 3.6, 2: 2.8, 3: 3.0, 4: 4.8, 5: 3.4, 7: 1.5}       # lo que dura el de cada paso, en segundos
LUPA = 1.45                                                    # cuánto aumenta la de DxO


def entre(u: float, a: float, b: float, curva=z.IGUAL) -> float:
    return curva(tope((u - a) / (b - a)))


def asoma(u: float, entra: float = .12, sale: float = .14) -> float:
    """Aparece y se va: 0 → 1 → 0."""
    return min(entre(u, 0, entra, z.SUAVE), 1 - entre(u, 1 - sale, 1))


def pluma(a: float, ancho: float, col: str = BLANCO) -> QPen:
    c = QColor(col)
    c.setAlphaF(tope(a))
    return QPen(c, ancho, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


def caras_en(c, caja, n: int = 3, ventana=None) -> list[QRectF]:
    """Las caras de la foto `c` que se ven en `caja`, de izquierda a derecha (las `n` mayores). `ventana`: qué parte de ella está a la vista."""
    x, y, w, h, _r = caja
    vx, vy, vw, vh = (ventana or caja)[:4]
    ma = min(20.0, vw * .06)
    rx, ry, sw, sh = c.recorte(w, h)
    iw, ih = c.im.width(), c.im.height()
    out = []
    for fx, fy, fw, fh in sorted(getattr(c, "caras", ()) or (), key=lambda q: -q[2])[:n * 2]:
        q = QRectF(x + (fx * iw - rx) / sw * w, y + (fy * ih - ry) / sh * h, fw * iw / sw * w, fh * ih / sh * h)
        if vx + ma < q.center().x() < vx + vw - ma and vy + ma < q.center().y() < vy + vh - ma:
            out.append(q)
    return sorted(out[:n], key=lambda q: q.center().x())


# ------------------------------------------------------------------ en todos: una luz da la vuelta al marco cuando empieza el paso
def contorno(p: QPainter, forma: QPainterPath, u: float) -> None:
    if not 0 < u < 1:
        return
    g = 4.0
    largo = forma.length()
    k, cola = z.IGUAL(u), largo * .2 * math.sin(math.pi * u) + 6
    pen = pluma(math.sin(math.pi * u) * .95, g)
    pen.setDashPattern([cola / g, max(1.0, largo - cola) / g])
    pen.setDashOffset(-(k * largo * 1.02 - cola) / g)
    p.save()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(pen)
    p.drawPath(forma)
    p.restore()


# ------------------------------------------------------------------ 1 · Mover: la foto se arma por piezas
def mosaico(p: QPainter, forma: QPainterPath, caja, pm, f: float, cols: int = 7, filas: int = 5) -> None:
    x, y, w, h, _r = caja
    b, d = QBrush(pm), pm.devicePixelRatio()
    b.setTransform(QTransform().translate(x, y).scale(w / (pm.width() / d), h / (pm.height() / d)))
    a, al = w / cols, h / filas
    p.save()
    p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
    p.setPen(Qt.PenStyle.NoPen)
    for c in range(cols):
        for r in range(filas):
            o = (c + (filas - 1 - r)) / (cols + filas - 2)
            k = z.SUAVE(tope((f - .58 * o) / .42))
            if k <= 0:
                continue
            t, m = .35 + .65 * k, 1.2 * (k >= 1)               # (ya puestas, se pisan un pelo: sin rayas entre ellas)
            cx, cy = x + a * (c + .5), y + al * (r + .5) + 46 * (1 - k)
            p.setOpacity(tope(k * 1.6))
            p.setBrush(b)
            p.drawRoundedRect(QRectF(cx - a * t / 2 - m / 2, cy - al * t / 2 - m / 2, a * t + m, al * t + m), 16 * (1 - k), 16 * (1 - k))
    p.restore()


# ------------------------------------------------------------------ 2 · DxO: una lupa pasea por ella, y dentro ya está limpia
def lupa(p: QPainter, forma: QPainterPath, caja, c, limpia, u: float, ventana=None) -> None:
    x, y, w, h, _r = caja
    vx, vy, vw, vh = (ventana or caja)[:4]
    a = asoma(u, .14, .12)
    if a <= .01:
        return
    va = [q.center() for q in caras_en(c, caja, 3, ventana)] or [QPointF(vx + vw * .5, vy + vh * .4)]
    va = [QPointF(vx + vw * .1, vy + vh * .78), *va, QPointF(vx + vw * .92, vy + vh * .3)]
    q = tope((u - .04) / .9) * (len(va) - 1)
    i = min(int(q), len(va) - 2)
    f = z.IGUAL(q - i)
    cx, cy = mezcla(va[i].x(), va[i + 1].x(), f), mezcla(va[i].y(), va[i + 1].y(), f) - 26 * math.sin(math.pi * f)
    ra = min(h * .22, 118) * mezcla(.4, 1.0, a)
    d = limpia.devicePixelRatio()
    b = QBrush(limpia)
    b.setTransform(QTransform().translate(cx, cy).scale(LUPA, LUPA).translate(x - cx, y - cy).scale(w / (limpia.width() / d), h / (limpia.height() / d)))
    p.save()
    p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
    p.setOpacity(p.opacity() * a)
    p.setPen(QPen(QColor(0, 0, 0, 70), 14))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(cx, cy + 4), ra + 1, ra + 1)
    p.setPen(pluma(1, 4))
    p.setBrush(b)
    p.drawEllipse(QPointF(cx, cy), ra, ra)
    p.setPen(pluma(.55, 3))                                    # (el brillo del cristal)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(cx - ra * .8, cy - ra * .8, ra * 1.6, ra * 1.6), 112 * 16, 42 * 16)
    p.restore()


# ------------------------------------------------------------------ 3 · Selección: el visor busca y enfoca cada cara
def visor(p: QPainter, q: QRectF, a: float, g: float = 4.0) -> None:
    """Las cuatro esquinas de un visor alrededor de `q`."""
    ll = min(q.width(), q.height()) * .24
    r = min(20.0, ll * .7)
    c = QPainterPath()
    for sx, sy in ((0, 0), (1, 0), (1, 1), (0, 1)):
        ex, ey = (q.right() if sx else q.left()), (q.bottom() if sy else q.top())
        dx, dy = -1 if sx else 1, -1 if sy else 1
        c.moveTo(ex, ey + dy * ll)
        c.lineTo(ex, ey + dy * r)
        c.quadTo(ex, ey, ex + dx * r, ey)
        c.lineTo(ex + dx * ll, ey)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(pluma(a * .35, g + 3, NEGRO))
    p.drawPath(c)
    p.setPen(pluma(a, g))
    p.drawPath(c)


def enfoca(p: QPainter, forma: QPainterPath, caja, c, u: float, ventana=None) -> None:
    x, y, w, h = (ventana or caja)[:4]
    m = min(34.0, w * .1)
    a = asoma(u, .1, .12)
    if a <= .01:
        return

    def alrededor(q: QRectF) -> QRectF:
        lado = max(min(96.0, w * .5), max(q.width(), q.height()) * 1.55)
        return QRectF(q.center().x() - lado / 2, q.center().y() - lado / 2, lado, lado)
    va = [alrededor(q) for q in caras_en(c, caja, 3, ventana)] or [QRectF(x + w * .29, y + h * .16, w * .42, h * .6)]
    va = [QRectF(x + m, y + m, w - 2 * m, h - 2 * m), *va]
    q = tope(u / .86) * (len(va) - 1)
    i = min(int(q), len(va) - 2)
    f = z.REBOTE(tope((q - i) / .55))                          # (salta a la siguiente y se queda un momento en ella)
    de, a_ = va[i], va[i + 1]
    ya = QRectF(mezcla(de.x(), a_.x(), f), mezcla(de.y(), a_.y(), f), max(40.0, mezcla(de.width(), a_.width(), f)), max(40.0, mezcla(de.height(), a_.height(), f)))
    p.save()
    p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
    visor(p, ya, a, 5.5)
    t = tope(((q - i) - .55) / .3)                             # enfocada: un punto en el centro, que late
    if 0 < t < 1:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, round(230 * a * math.sin(math.pi * t))))
        p.drawEllipse(ya.center(), 7 * z.SUAVE(t), 7 * z.SUAVE(t))
    p.restore()


# ------------------------------------------------------------------ 4 · Imagen: la endereza y la encuadra
def torcida(u: float) -> float:
    """Los grados que está girada la foto en ese momento."""
    return -2.4 * entre(u, .04, .24) * (1 - entre(u, .34, .7, z.REBOTE))


def encuadra(p: QPainter, forma: QPainterPath, caja, u: float) -> None:
    x, y, w, h, _r = caja
    a = asoma(u, .1, .16)
    if a <= .01:
        return
    m = min(30.0, w * .09) * entre(u, .5, .76, z.REBOTE)
    tm = min(30.0, w * .09)
    q = QRectF(x + m, y + m * .8, w - 2 * m, h - 1.6 * m)
    p.save()
    p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
    if m > .5:                                                 # lo de fuera, más oscuro
        fuera = QPainterPath()
        fuera.addRect(QRectF(x - 4, y - 4, w + 8, h + 8))
        fuera.addRoundedRect(q, min(44.0, w * .12), min(44.0, w * .12))
        p.fillPath(fuera, QColor(0, 0, 0, round(150 * a * tope(m / tm))))
    k = entre(u, .02, .3, z.SUAVE)                             # los tercios, creciendo desde el centro
    p.setPen(pluma(.62 * a, 2))
    for t in (1 / 3, 2 / 3):
        gx, gy = q.left() + q.width() * t, q.top() + q.height() * t
        p.drawLine(QPointF(gx, q.center().y() - q.height() / 2 * k), QPointF(gx, q.center().y() + q.height() / 2 * k))
        p.drawLine(QPointF(q.center().x() - q.width() / 2 * k, gy), QPointF(q.center().x() + q.width() / 2 * k, gy))
    if m > .5:
        visor(p, q, a * tope(m / tm * 1.2), 5 if w > 400 else 3)
    b = entre(u, .74, .8) * (1 - entre(u, .8, .96))            # encuadrada: un destello
    if b > 0:
        p.fillRect(q, QColor(255, 255, 255, round(70 * b)))
    p.restore()


# ------------------------------------------------------------------ 5 · Retouch4me: repasa cada cara y se lleva las marcas
def repasa(p: QPainter, forma: QPainterPath, caja, c, u: float, ventana=None) -> None:
    x, y, w, h = (ventana or caja)[:4]
    q0 = min(h * .32, w * .5)
    cs = caras_en(c, caja, 3, ventana) or [QRectF(x + (w - q0) / 2, y + h * .4 - q0 * .62, q0, q0 * 1.25)]
    parte = .5 if len(cs) > 1 else .74
    p.save()
    p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
    for j, q in enumerate(cs):
        s = (1 - parte - .04) * j / max(1, len(cs) - 1)
        v = tope((u - s) / parte)
        if not 0 < v < 1:
            continue
        a = asoma(v, .12, .24)
        rx, ry = max(min(40.0, w * .2), q.width() * .66), max(min(50.0, w * .25), q.height() * .68)
        o = QRectF(q.center().x() - rx, q.center().y() - ry, 2 * rx, 2 * ry)
        k = entre(v, 0, .72)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(pluma(a * .9, 3.5))
        p.drawArc(o, 90 * 16, -round(360 * 16 * k))
        an = math.radians(90 - 360 * k)                        # la punta del pincel, que va dibujando
        if k < 1:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, round(255 * a)))
            p.drawEllipse(QPointF(o.center().x() + rx * math.cos(an), o.center().y() - ry * math.sin(an)), 8, 8)
        for i in range(5):                                     # las marcas: un destello, y ya no están
            t = tope((v - .16 - i * .11) / .26)
            if not 0 < t < 1:
                continue
            ax, ay = ((-.42, -.1), (.3, -.34), (.44, .16), (-.2, .36), (.06, .04))[i]
            chispa(p, o.center().x() + rx * ax, o.center().y() + ry * ay, 13 * math.sin(math.pi * t) * tope(rx / 60, .7, 1.6), math.sin(math.pi * t) * a, 60 * t)
    p.restore()


def ventana_cerca(c, w: float, h: float) -> QRectF | None:
    """Qué trozo de la foto (en un marco de w × h) se ve al acercarse a la cara mayor: ella, a un cuarto del ancho. None: sin caras."""
    cs = caras_en(c, (0.0, 0.0, w, h, 0.0), 1)
    if not cs:
        return None
    q = cs[0]
    s = tope(.27 * w / max(1.0, q.width()), 1.35, 3.6)
    vw, vh = w / s, h / s
    return QRectF(tope(q.center().x() - vw / 2, 0, w - vw), tope(q.center().y() - vh * .46, 0, h - vh), vw, vh)


def de_cerca(p: QPainter, forma: QPainterPath, caja, antes, despues, c, u: float, k: float) -> None:
    """(26-dic-2026) La cámara se acerca a la cara y la línea le pasa por encima: a un lado la piel como venía, al otro ya retocada. De verdad:
    son las dos fotos del evento, y de cerca se cargan con todo su detalle (a foto entera, el retoque no se aprecia)."""
    x, y, w, h, _r = caja
    v = ventana_cerca(c, w, h)
    if v is None:
        return
    e = entre(u, 0, .22) * (1 - entre(u, .82, 1))
    hasta = mezcla(k, .06, entre(u, 0, .2)) if u < .26 else mezcla(.06, .94, entre(u, .26, .7)) if u < .76 else mezcla(.94, k, entre(u, .8, 1))
    vx, vy, vw = mezcla(0.0, v.x(), e), mezcla(0.0, v.y(), e), mezcla(w, v.width(), e)
    s = w / vw
    todo = QPainterPath()
    todo.addRect(QRectF(0, 0, w, h))
    p.save()
    p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
    for foto, pm, x0, x1 in ((c.previa, antes, 0.0, 1.0), (c, despues, 0.0, hasta)):
        if x1 <= 0:
            continue
        p.save()
        p.setClipRect(QRectF(x + w * x0, y, w * (x1 - x0), h), Qt.ClipOperation.IntersectClip)
        p.translate(x, y)
        p.scale(s, s)
        p.translate(-vx, -vy)
        z.pinta(p, todo, pm, 0, 0, w, h)
        cerca = foto.de_cerca() if foto is not None else None
        a = tope((e - .93) / .07)                              # (solo cuando ya llena el marco: antes se le veía el borde)
        if cerca is not None and a > 0:                        # (el mismo trozo, con su detalle)
            p.setOpacity(p.opacity() * a)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            p.drawPixmap(v, cerca, QRectF(cerca.rect()))
        p.restore()
    p.fillRect(QRectF(x + w * hasta - 1.5, y, 3, h), QColor(BLANCO))
    b = entre(u, .24, .32) * (1 - entre(u, .7, .78))           # el tirador de la línea, mientras pasa
    if b > .01:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, round(255 * b)))
        p.drawEllipse(QPointF(x + w * hasta, y + h * .5), 17, 17)
        p.setPen(QPen(QColor(0, 0, 0, round(255 * b)), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        for d in (-1, 1):
            p.drawPolyline([QPointF(x + w * hasta + d * 4, y + h * .5 - 5), QPointF(x + w * hasta + d * 9, y + h * .5), QPointF(x + w * hasta + d * 4, y + h * .5 + 5)])
    for i, (ax, ay) in enumerate(((-.24, -.16), (.1, -.3), (.24, .08), (-.08, .2), (.02, -.05))):      # por donde ya ha pasado, un destello
        t = tope((hasta - (.5 + ax) - .02) / .2) if .26 < u < .8 else 0.0
        if 0 < t < 1:
            chispa(p, x + w * (.5 + ax), y + h * (.5 + ay), 15 * math.sin(math.pi * t), math.sin(math.pi * t), 60 * t)
    p.restore()


def chispa(p: QPainter, x: float, y: float, r: float, a: float, gira: float = 0.0) -> None:
    """Una estrella de cuatro puntas."""
    if r <= .3 or a <= .01:
        return
    c = QPainterPath(QPointF(0, -r))
    for ex, ey in ((r, 0), (0, r), (-r, 0), (0, -r)):
        c.quadTo(0, 0, ex, ey)
    p.save()
    p.translate(x, y)
    p.rotate(gira)
    p.fillPath(c, QColor(255, 255, 255, round(255 * tope(a))))
    p.restore()


# ------------------------------------------------------------------ 6 · Luminar: la luz cruza la foto
def rayo(p: QPainter, forma: QPainterPath, caja, u: float) -> None:
    x, y, w, h, _r = caja
    p.save()
    p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
    for ini, dura, an, fuerza in ((0.0, .78, .34, 150), (.2, .72, .11, 190), (.32, .68, .05, 150)):
        v = tope((u - ini) / dura)
        if not 0 < v < 1:
            continue
        m = mezcla(-.35, 1.35, z.IGUAL(v)) * (w + h * .5)
        g = QLinearGradient(x + m - an * w, y, x + m + an * w, y + h * .42)
        f = round(fuerza * math.sin(math.pi * v))
        for t, q in ((0, 0), (.5, f), (1, 0)):
            g.setColorAt(t, QColor(255, 248, 236, q))
        p.fillRect(QRectF(x, y, w, h), g)
    _bokeh(p, x, y, w, h, u)
    p.restore()


def _bokeh(p: QPainter, x: float, y: float, w: float, h: float, u: float) -> None:
    for j, (bx, by, br, t0) in enumerate(((.2, .28, 66, .1), (.72, .2, 92, .26), (.56, .7, 54, .38), (.88, .58, 40, .46))):
        v = tope((u - t0) / .5)                                # destellos redondos del objetivo
        if 0 < v < 1:
            c = QPointF(x + w * bx + 60 * v, y + h * by - 14 * v)
            g = QRadialGradient(c, br)
            f = round((92 - 12 * j) * math.sin(math.pi * v))
            for t, q in ((0, f // 2), (.86, f), (1, 0)):
                g.setColorAt(t, QColor(255, 250, 240, q))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(c, br, br)


def descubre(p: QPainter, forma: QPainterPath, caja, antes, despues, u: float, k: float) -> None:
    """(26-dic-2026) La luz cruza la foto y, por donde ha pasado, ya es la de Luminar: las dos son las del evento. `k`: por dónde va la línea."""
    x, y, w, h, _r = caja
    borde = mezcla(k, -.2, entre(u, 0, .2)) if u < .22 else mezcla(-.2, 1.2, entre(u, .22, .8, z.recta)) if u < .82 else mezcla(1.2, k, entre(u, .86, 1))
    cae = .16 * w * entre(u, .04, .2) * (1 - entre(u, .86, .98))      # (la luz va inclinada; la línea del avance, recta)
    arriba, abajo = x + w * borde + cae, x + w * borde - cae
    p.save()
    p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
    z.pinta(p, forma, antes, x, y, w, h)
    hecha = QPainterPath(QPointF(x - w, y))
    for q in (QPointF(arriba, y), QPointF(abajo, y + h), QPointF(x - w, y + h)):
        hecha.lineTo(q)
    hecha.closeSubpath()
    p.save()
    p.setClipPath(hecha, Qt.ClipOperation.IntersectClip)
    z.pinta(p, forma, despues, x, y, w, h)
    p.restore()
    f = entre(u, .16, .26) * (1 - entre(u, .76, .86))
    if f > .01:
        p.save()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
        largo = math.hypot(h, 2 * cae) or 1.0
        nx, ny = h / largo, 2 * cae / largo                    # (a través de la luz)
        mx, my = (arriba + abajo) / 2, y + h / 2
        for ancho, fuerza in ((.3, 90), (.1, 170), (.018, 255)):
            g = QLinearGradient(mx - nx * w * ancho, my - ny * w * ancho, mx + nx * w * ancho * .5, my + ny * w * ancho * .5)
            for t, q in ((0, 0), (.66, round(fuerza * f)), (1, 0)):
                g.setColorAt(t, QColor(255, 248, 236, q))
            p.fillRect(QRectF(x, y, w, h), g)
        _bokeh(p, x, y, w, h, tope((u - .1) / .8))
        p.restore()
    if f < 1:
        p.setPen(pluma(1 - f, 3))
        p.drawLine(QPointF(arriba, y), QPointF(abajo, y + h))
    p.restore()


# ------------------------------------------------------------------ 7 · CineSlide: «Montón de fotos», como en el video que está haciendo
def monton(p: QPainter, forma: QPainterPath, caja, fase: float, da, px: float, cae: float = .5) -> None:
    """`da(i)`: la foto número i (su Cara y cómo se ve). `fase`: cuántas han caído ya, con decimales."""
    x, y, w, h, _r = caja
    n = int(fase)
    p.save()
    p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
    p.fillPath(forma, QColor("#0E0E10"))
    base = p.opacity()
    for j in range(max(0, n - 4), n + 1):
        c, e = da(j)
        tum = c.tumbada
        fw, fh = (w * .66, h * .7) if tum else (h * .62, h * .86)
        k = tope((fase - j) / cae) if j == n else 1.0
        f = z.SUAVE(k)
        gi = ((j * 37) % 13 - 6) * 1.15
        cx = x + w / 2 + ((j * 53) % 9 - 4) * w * .022
        cy = y + h / 2 + ((j * 29) % 7 - 3) * h * .018
        t = mezcla(1.42, 1.0, f)
        p.save()
        p.setOpacity(base * tope(k * 3.2))
        p.translate(cx, cy + mezcla(-70, 0, f))
        p.rotate(gi + (1 - f) * 7)
        p.scale(t, t)
        for g, al in ((9, 26), (4, 44)):                       # (una sombra corta: dos contornos, sin desenfocar nada)
            p.fillPath(z.cont(-fw / 2 - g, -fh / 2 - g + 8, fw + 2 * g, fh + 2 * g, 26 + g), QColor(0, 0, 0, al))
        z.pinta(p, z.cont(-fw / 2, -fh / 2, fw, fh, 26), c.pix(fw, fh, e, px), -fw / 2, -fh / 2, fw, fh)
        if j < n:                                              # las de debajo, algo apagadas
            p.fillPath(z.cont(-fw / 2, -fh / 2, fw, fh, 26), QColor(0, 0, 0, round(34 * tope(fase - j, 0, 3))))
        p.restore()
    p.restore()


# ------------------------------------------------------------------ 8 · JPEGmini: la aprieta (y sigue igual de grande)
def apretada(u: float) -> float:
    """Cuánto se encoge la foto en ese momento (1 = nada)."""
    return 1 - .055 * entre(u, .12, .5) * (1 - entre(u, .56, .9, z.REBOTE))


def aprieta(p: QPainter, caja, u: float) -> None:
    x, y, w, h, r = caja
    p.save()
    p.setBrush(Qt.BrushStyle.NoBrush)
    for j in range(3):
        v = tope((u - j * .13) / .52)
        if 0 < v < 1:
            m = mezcla(-min(26.0, w * .035), min(40.0, w * .2), z.IGUAL(v))
            p.setPen(pluma(.85 * math.sin(math.pi * v), 3.5 - j * .6))
            p.drawPath(z.cont(x + m, y + m, w - 2 * m, h - 2 * m, max(20.0, r - m * .6)))
    p.restore()


# ------------------------------------------------------------------ los ocho, en pequeño: las tiras de Pasos
MINI, MINI_CADA = 1.55, .17                                    # lo que dura cada uno, y cada cuánto empieza el siguiente en la ola


def mini(p: QPainter, i: int, forma: QPainterPath, tira, foto, c, pix, u: float, otras=(), px: float = 1.0) -> None:
    """Lo que hace el paso `i`, en su tira. `foto`: el rectángulo entero de la foto (más ancha que la tira); `pix(estado, grano)`: cómo está en cada momento."""
    if not 0 < u < 1:
        return
    x, y, w, h, r = tira
    foto = (*foto[:4], r)
    base = p.opacity()
    if i == 0:                                                 # Mover: se arma por piezas
        p.setOpacity(base * tope(u * 9))
        p.fillPath(forma, QColor("#161618"))
        p.setOpacity(base)
        mosaico(p, forma, foto, pix(z.ESTADOS[0], .5), tope(u * 1.1 - .1), 12, 5)
    elif i == 1:                                               # DxO: vuelve el ruido, y la lupa enseña que ya no está
        p.setOpacity(base * asoma(u, .1, .3))
        z.pinta(p, forma, pix(z.ESTADOS[0], .55), *foto[:4])
        p.setOpacity(base)
        lupa(p, forma, foto, c, pix(z.ESTADOS[1], 0.0), u, tira)
    elif i == 2:
        enfoca(p, forma, foto, c, u, tira)
    elif i == 3:
        encuadra(p, forma, tira, u)
    elif i == 4:
        repasa(p, forma, foto, c, u, tira)
    elif i == 5:
        rayo(p, forma, tira, u)
    elif i == 6 and otras:
        p.setOpacity(base * asoma(u, .06, .1))
        monton(p, forma, tira, u * 3.4, lambda j: (otras[j % len(otras)], z.TAL_CUAL), px)
    elif i == 7:
        aprieta(p, tira, u)
    p.setOpacity(base)


def sena(p: QPainter, i: int, forma: QPainterPath, tira, foto, c, pix, a: float, otras=(), px: float = 1.0) -> None:
    """(1-ene-2027) Cómo queda la tira del paso `i` cuando acaba lo suyo: las cinco últimas eran la misma foto y solo las distinguía el nombre. DxO, medio limpia; la
    Selección, enfocada y elegida; Imagen, a medio dar color; Retouch4me, la cara de cerca; Luminar, con su luz; CineSlide, en fotogramas; JPEGmini, encogida.
    `a`: cuánto se ha puesto ya (0..1)."""
    if a <= .004 or not 1 <= i <= 7 or c is None:
        return
    x, y, w, h, r = tira
    fx, fy, fw, fh = foto[:4]
    base, m = p.opacity(), w * .07
    bola = r >= min(w, h) * .49                                # (en Programas, un círculo: nada en las esquinas)
    cs = caras_en(c, (*foto[:4], r), 2, tira)
    ojo = max(cs, key=lambda q: q.width()).center() if cs else QPointF(x + w / 2, y + h * .36)
    p.save()
    p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
    if i in (1, 3):                                            # a medias: a un lado, como entró; al otro, como sale
        cx = x + w * mezcla(0.0, .5, a)
        p.save()
        p.setClipRect(QRectF(x - 2, y - 2, cx - x + 2, h + 4), Qt.ClipOperation.IntersectClip)
        z.pinta(p, forma, pix(z.ESTADOS[0], .55) if i == 1 else pix(z.ESTADOS[2], 0.0), fx, fy, fw, fh)
        p.restore()
        p.setPen(pluma(a, 2.5))
        p.drawLine(QPointF(cx, y), QPointF(cx, y + h))
        cy, ra = y + h * .84, w * .085 * z.REBOTE(a)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, round(255 * tope(a * 2))))
        p.drawEllipse(QPointF(cx, cy), ra, ra)
        p.setPen(pluma(a, 2.2, NEGRO))
        for s in (-1, 1):
            p.drawLine(QPointF(cx + s * ra * .5, cy), QPointF(cx + s * ra * .22, cy - ra * .28))
            p.drawLine(QPointF(cx + s * ra * .5, cy), QPointF(cx + s * ra * .22, cy + ra * .28))
    elif i == 2:
        q = QRectF(x + w * .2, y + h * .2, w * .6, w * .6)
        if cs:
            todas = cs[0].united(cs[-1])
            lado = max(w * .52, min(w * .8, max(todas.width(), todas.height()) * 1.5))
            q = QRectF(todas.center().x() - lado / 2, todas.center().y() - lado / 2, lado, lado)
        q.moveLeft(tope(q.x(), x + m, x + w - m - q.width()))
        g = (1 - a) * w * .12
        visor(p, q.adjusted(-g, -g, g, g), a, 3.2)
        disco(p, x + w - m - 15, y + h - m - 15, 15 * z.REBOTE(a), a)
    elif i == 4:                                               # se acerca a la cara
        cerca = tope(h * .44 / max(1.0, max((q.height() for q in cs), default=h * .2)), 1.3, 2.4)      # (una cara ya grande no se acerca tanto)
        k = mezcla(1.0, cerca, z.SUAVE(a))
        an, al = fw * k, fh * k
        ox = tope(x + w / 2 - (ojo.x() - fx) * k, x + w - an, x)
        oy = tope(y + h * .44 - (ojo.y() - fy) * k, y + h - al, y)
        p.setOpacity(base * tope(a * 4))
        z.pinta(p, forma, c.pix(round(fw * cerca), round(fh * cerca), z.ESTADOS[4], px), ox, oy, an, al)
        chispa(p, x + w * (.74 if bola else .8), y + h * (.2 if bola else .14), 11 * a, a, 40 * (1 - a))
        chispa(p, x + w * (.6 if bola else .66), y + h * (.13 if bola else .2), 5.5 * a, a, -40 * (1 - a))
    elif i == 5:
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
        sx, sy = (x + w * .84, y + h * .14) if bola else (x + w * .96, y + h * .02)
        g = QRadialGradient(QPointF(sx, sy), h * .78)
        for t, f in ((0, 235), (.16, 150), (.45, 60), (1, 0)):
            g.setColorAt(t, QColor(255, 214, 150, round(f * a)))
        p.fillRect(QRectF(x, y, w, h), g)
        p.translate(sx, sy)
        for an, ancho, f in ((118, 7, 62), (136, 11, 84), (157, 6, 52)):                     # tres rayos que bajan de la esquina
            p.save()
            p.rotate(an + 10 * (1 - a))
            g = QLinearGradient(0, 0, h * .95 * a + 1, 0)
            g.setColorAt(0, QColor(255, 232, 190, round(f * a)))
            g.setColorAt(1, QColor(255, 232, 190, 0))
            t = math.tan(math.radians(ancho / 2)) * h
            c_ = QPainterPath(QPointF(0, 0))
            c_.lineTo(h, -t)
            c_.lineTo(h, t)
            c_.closeSubpath()
            p.fillPath(c_, g)
            p.restore()
    elif i == 6:                                               # un trozo de película
        p.setOpacity(base * tope(a * 2))
        p.fillPath(forma, QColor("#0B0B0C"))
        lado, sep = w * .135, h * .022
        alto = (h - sep * 2) / 2.6
        baja = (1 - z.SUAVE(a)) * alto * .8
        y0 = y + h / 2 - alto * 1.5 - sep + baja
        for j in range(3):
            o = otras[j % len(otras)] if len(otras) > 2 else c
            q = QRectF(x + lado, y0 + j * (alto + sep), w - 2 * lado, alto)
            ve = QPainterPath()
            ve.addRoundedRect(q, 7, 7)
            z.pinta(p, ve, o.pix(round(q.width()), round(q.height()), z.ESTADOS[5], px), q.x(), q.y(), q.width(), q.height())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#E9E9EC"))
        paso = alto / 4 + sep / 4
        n = int(h / paso) + 4
        for j in range(n):
            yy = y0 + (j - 2) * paso + paso / 2 - 4.5
            for cx in (x + lado * .5, x + w - lado * .5):
                p.drawRoundedRect(QRectF(cx - 3.6, yy, 7.2, 9), 2.2, 2.2)
        ra = w * .13 * z.REBOTE(a)
        p.setBrush(QColor(0, 0, 0, 150))
        p.drawEllipse(QPointF(x + w / 2, y + h / 2 + baja * .2), ra, ra)
        p.setBrush(QColor(BLANCO))
        t = QPainterPath(QPointF(x + w / 2 - ra * .3, y + h / 2 - ra * .45 + baja * .2))
        t.lineTo(x + w / 2 + ra * .5, y + h / 2 + baja * .2)
        t.lineTo(x + w / 2 - ra * .3, y + h / 2 + ra * .45 + baja * .2)
        t.closeSubpath()
        p.drawPath(t)
    elif i == 7:                                               # la misma foto, en menos sitio
        p.setOpacity(base * tope(a * 4))
        p.fillPath(forma, QColor("#1A1A1C"))
        p.setOpacity(base)
        k = mezcla(1.0, .58, z.REBOTE(a))
        q = QRectF(x + w / 2 * (1 - k), y + h / 2 * (1 - k), w * k, h * k)
        z.pinta(p, z.cont(q.x(), q.y(), q.width(), q.height(), r * k), pix(z.ESTADOS[5], 0.0), q.x() + (fx - x) * k, q.y() + (fy - y) * k, fw * k, fh * k)
        if not bola:
            visor(p, QRectF(x + m, y + m, w - 2 * m, h - 2 * m), .55 * a, 2.4)
        p.setPen(pluma(.9 * a, 2.6))
        for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):                                  # las cuatro flechas que la aprietan
            cx, cy = (x + w / 2 - sx * w * .25, y + h / 2 - sy * h * .25) if bola else (x + w / 2 - sx * (w * k / 2 + 7), y + h / 2 - sy * (h * k / 2 + 9))
            p.drawLine(QPointF(cx - sx * 9, cy - sy * 9), QPointF(cx, cy))
            p.drawLine(QPointF(cx, cy), QPointF(cx - sx * 7, cy))
            p.drawLine(QPointF(cx, cy), QPointF(cx, cy - sy * 7))
    p.restore()


# ------------------------------------------------------------------ la cuenta atrás, un paso terminado y el latido de la barra
def cuenta_atras(p: QPainter, forma: QPainterPath, caja, n: int, s: float, lleva: float = 9.0) -> None:
    """3, 2, 1 sobre la foto, con el segundo que corre alrededor. `s`: hace cuánto salió este número; `lleva`: hace cuánto empezó la cuenta."""
    x, y, w, h, _r = caja
    cx, cy, ra = x + w / 2, y + h * .46, h * .27
    k, sale = z.REBOTE(tope(s / .42)), entre(s, .8, 1.0)
    p.save()
    p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
    p.setOpacity(p.opacity() * entre(lleva, 0, .4))
    p.fillPath(forma, QColor(0, 0, 0, 92))
    base = p.opacity()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(pluma(.22, 6))
    p.drawEllipse(QPointF(cx, cy), ra, ra)
    p.setPen(pluma(1, 6))
    p.drawArc(QRectF(cx - ra, cy - ra, 2 * ra, 2 * ra), 90 * 16, -round(360 * 16 * tope(1 - s)))
    p.setOpacity(base * tope(s / .16) * (1 - sale))
    p.translate(cx, cy)
    t = mezcla(1.7, 1.0, k) * (1 - .25 * sale)
    p.scale(t, t)
    z.tx(p, str(n), 0, ra * .37, ra * 1.06, al="cen")
    p.restore()


def disco(p: QPainter, x: float, y: float, ra: float, dibujado: float = 1.0) -> None:
    """El ✓: un disco blanco con la palomita; `dibujado`: cuánto de ella se ha trazado ya."""
    p.save()
    p.translate(x, y)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, 60))
    p.drawEllipse(QPointF(0, ra * .1), ra * 1.09, ra * 1.09)
    p.setBrush(QColor(BLANCO))
    p.drawEllipse(QPointF(0, 0), ra, ra)
    a, b, c = QPointF(-ra * .42, ra * .03), QPointF(-ra * .1, ra * .35), QPointF(ra * .45, -ra * .3)
    v = dibujado * 2.9                                         # la palomita, a trazo
    if v > 0:
        pal = QPainterPath(a)
        f = tope(v)
        pal.lineTo(mezcla(a.x(), b.x(), f), mezcla(a.y(), b.y(), f))
        if v > 1:
            f = tope((v - 1) / 1.9)
            pal.lineTo(mezcla(b.x(), c.x(), f), mezcla(b.y(), c.y(), f))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(pluma(1, ra * .16, NEGRO))
        p.drawPath(pal)
    p.restore()


def sello(p: QPainter, x: float, y: float, s: float, ra: float = 58.0, queda: bool = False) -> None:
    """El ✓ de algo terminado, hace `s` segundos. `queda`: sin irse (de quitarlo se encarga quien lo pide)."""
    if s <= 0 or s >= 1.25 and not queda:
        return
    k, sale = z.REBOTE(tope(s / .42)), 0.0 if queda else entre(s, .92, 1.25)
    p.save()
    for j in range(2):                                         # dos ondas, al ponerse
        v = tope((s - .12 - j * .1) / .6)
        if 0 < v < 1:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(pluma(.6 * (1 - v), mezcla(5, 1, v)))
            q = ra * mezcla(1.0, 2.1, z.SUAVE(v))
            p.drawEllipse(QPointF(x, y), q, q)
    p.setOpacity(p.opacity() * tope(s / .12) * (1 - sale))
    disco(p, x, y, ra * mezcla(.3, 1.0, k) * (1 + .18 * sale), z.IGUAL(tope((s - .14) / .38)))
    p.restore()


def latido(p: QPainter, x: float, y: float, s: float) -> None:
    """En la punta de la barra, al terminar una foto."""
    v = tope(s / .55)
    if 0 < v < 1:
        p.save()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(pluma(.9 * (1 - v), mezcla(4, 1, v)))
        q = mezcla(3, 19, z.SUAVE(v))
        p.drawEllipse(QPointF(x, y), q, q)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, round(255 * (1 - v))))
        p.drawEllipse(QPointF(x, y), 5.5, 5.5)
        p.restore()


def caen_dentro(p: QPainter, x: float, y: float, t: float, a: float = 1.0) -> None:
    """Fotos (a trazo) que caen en la carpeta de (x, y), una tras otra, mientras la arrastras."""
    p.save()
    p.setClipRect(QRectF(x - 200, y - 98, 400, 106), Qt.ClipOperation.IntersectClip)      # (de borde a boca de la carpeta: por fuera de la pieza, nada)
    for j in range(3):
        v = (t / 1.35 + j / 3) % 1
        k = z.IGUAL(tope(v / .8))
        op = tope(v * 6) * (1 - tope((v - .62) / .18)) * a
        if op <= .01:
            continue
        lado = (-1, 1, .15)[j]
        p.save()
        p.setOpacity(p.opacity() * op)
        p.translate(x + lado * 58 * (1 - k) ** 1.3, y - 128 * (1 - k) - 4)
        p.rotate(lado * 24 * (1 - k))
        s = mezcla(1.0, .55, k)
        p.scale(s, s)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(BLANCO))
        p.drawRoundedRect(QRectF(-29, -20, 58, 40), 9, 9)
        p.setPen(pluma(1, 3.4, NEGRO))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolyline([QPointF(-19, 11), QPointF(-6, -3), QPointF(3, 6), QPointF(10, -1), QPointF(20, 11)])
        p.restore()
    p.restore()


# ------------------------------------------------------------------ al llegar algo y al terminar
def onda(p: QPainter, x: float, y: float, w: float, h: float, r: float, u: float, col: str = NEGRO, lejos: float = 96.0) -> None:
    """Dos ondas que salen de una pieza."""
    p.save()
    p.setBrush(Qt.BrushStyle.NoBrush)
    for j in range(2):
        v = tope((u - j * .16) / .84)
        if 0 < v < 1:
            e = lejos * z.SUAVE(v)
            p.setPen(pluma(.3 * (1 - v) ** 1.4, mezcla(5, 1.5, v), col))
            p.drawPath(z.cont(x - e, y - e, w + 2 * e, h + 2 * e, r + e))
    p.restore()


def papelitos(p: QPainter, x: float, y: float, w: float, s: float, n: int = 44) -> None:
    """Confeti en blanco y negro: sale de las dos puntas de la barra (x, y, w: su borde de arriba) a los `s` segundos y cae."""
    if not 0 < s < 2.7:
        return
    p.save()
    base = p.opacity()
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(n):
        a, b, c = (i * 73 % 101) / 101, (i * 47 % 97) / 97, (i * 31 % 89) / 89
        t = s - .28 * c
        if t <= 0:
            continue
        lado = -1 if i % 2 else 1                              # (los de la derecha tiran a la derecha, y algunos hacia dentro)
        aire = 1 - math.exp(-1.7 * t)
        px = x + w / 2 + lado * w * .46 + lado * (420 * b - 150) * aire
        py = y - (640 + 420 * a) * aire * .82 + 330 * t * t
        op = 1 - tope((s - 1.7) / .9)
        if op <= 0 or py > 930:
            continue
        p.save()
        p.setOpacity(base * op)
        p.translate(px, py)
        p.rotate(360 * (b + t * (.35 + .8 * c) * lado))
        p.scale(1, math.cos(t * (5 + 4 * a) + 6 * c))          # (dan vueltas al caer)
        p.setBrush(QColor((BLANCO, NEGRO, "#C9C9D0", BLANCO, "#55555C")[i % 5]))
        if i % 3:
            p.drawRoundedRect(QRectF(-10 - 4 * b, -4.5, 20 + 8 * b, 9), 4.5, 4.5)
        else:
            p.drawEllipse(QPointF(0, 0), 6 + 3 * a, 6 + 3 * a)
        p.restore()
    p.restore()


def destello(p: QPainter, forma: QPainterPath, u: float) -> None:
    """El de la cámara, al salir la foto final."""
    if 0 < u < 1:
        p.fillPath(forma, QColor(255, 255, 255, round(190 * (1 - z.SUAVE(u)))))
