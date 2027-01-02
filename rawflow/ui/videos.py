"""Los videos de ⚙ › General. (2-ene-2027, el usuario: «crea un video de cada ajuste en la página General, al pasar el mouse»)

Cada opción tiene el suyo: unos segundos, en bucle, que enseñan lo que hace con fotos de bodas y XV (las del muro, que ya vienen con RawFlow). No son
archivos: los dibuja RawFlow al momento, así que salen nítidos en cualquier monitor, no pesan y no hace falta nada para verlos.

  VIDEOS     {dibujo de la fila: (quién lo pinta, cuánto dura)}. Cada uno pinta en un lienzo de 400 × 236; `t`, los segundos que lleva.
  Cine       la pieza negra que sale al lado de Ajustes con el video de la fila que se mira. Si no hay sitio, el mismo video va al rincón de Ajustes.

El primer cuadro y el último de cada video son iguales (o se funden), para que el bucle no dé un salto: lo mira la prueba 464.
"""
from __future__ import annotations

import math
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import QWidget

from rawflow import anim
from rawflow import theme as T
from rawflow.ui import isla_motion as mo
from rawflow.ui import isla_piezas as z

W, H = 400.0, 236.0
NEGRO, BLANCO, GRIS, TENUE = "#000000", "#FFFFFF", "#9A9AA2", "#3A3A40"
SUELO, TARJETA = "#121215", "#1E1E22"
PLANA = (0, .70, .84, .66)                        # una foto sin editar: (gris, contraste, luz, color)
BUENA = (0, 1.06, 1.05, 1.18)
OSCURA = (0, .86, .46, .9)
NUBE = "M7.4 18 H17 A4 4 0 0 0 17.8 10.1 A6 6 0 0 0 6.3 9.3 A4.4 4.4 0 0 0 7.4 18 Z"
ESCUDO = "M12 3.6 L19 6.2 V11.6 C19 16 16 19 12 20.6 C8 19 5 16 5 11.6 V6.2 Z"
LUPA = "M10.5 4.5 A6 6 0 1 0 10.5 16.5 A6 6 0 1 0 10.5 4.5 M15 15 L20 20"
DISCO = "M5 6 H19 Q20.5 6 20.5 7.5 V16.5 Q20.5 18 19 18 H5 Q3.5 18 3.5 16.5 V7.5 Q3.5 6 5 6 M16.5 15 H17.5 M7 15 H12"
ETIQUETA = "M4.5 5.5 H12 L20 13.5 L13.5 20 L5.5 12 Z M9 9 V9.1"
e = mo.entre
_FOTOS: dict[int, z.Cara] = {}


# ------------------------------------------------------------------ herramientas
def foto(n: int) -> z.Cara:
    """La foto `n` del muro."""
    if n not in _FOTOS:
        im = QImage(str(Path(__file__).resolve().parents[1] / "fondo" / f"{n:02d}.jpg"))
        if im.isNull():
            im = QImage(48, 32, QImage.Format.Format_RGB32)
            im.fill(QColor("#55555C"))
        _FOTOS[n] = z.Cara(im, f"muro-{n}")
    return _FOTOS[n]


def vive(t: float, a: float, b: float, sube: float = .3, baja: float = .3) -> float:
    """0 → 1 al llegar `a`, y otra vez a 0 al llegar `b`."""
    return e(t, a, a + sube) * (1 - e(t, b - baja, b))


def pon(p: QPainter, n: int, x: float, y: float, w: float, h: float, r: float = 12, rev=z.TAL_CUAL, a: float = 1.0, px: float = 1.0, tam=None, giro: float = 0.0) -> None:
    """La foto `n` en ese sitio. `tam`: a qué tamaño se recorta (fijo, aunque `w` y `h` se muevan: si no, se recortaría otra vez en cada cuadro)."""
    if a <= .004 or w < 1 or h < 1:
        return
    with z.Aparte(p, a):
        if giro:
            p.translate(x + w / 2, y + h / 2)
            p.rotate(giro)
            p.translate(-x - w / 2, -y - h / 2)
        tw, th = tam or (w, h)
        z.pinta(p, z.cont(x, y, w, h, r), foto(n).pix(tw, th, rev, px), x, y, w, h)


def movida(p: QPainter, n: int, x: float, y: float, w: float, h: float, r: float = 12, a: float = 1.0, giro: float = 0.0) -> None:
    """La misma, desenfocada: recortada a unos pocos puntos y estirada."""
    pon(p, n, x, y, w, h, r, (0, .9, .8, .9), a, 1.0, (26, 26 * h / max(1, w)), giro)


def trazo(p: QPainter, d: str, x: float, y: float, lado: float, col, grueso: float = 1.7, hasta: float = 1.0) -> None:
    """Un dibujo de línea que no está entre los de la isla."""
    if d not in z.IC:
        z.IC[d] = d
    z.icono(p, d, x, y, lado, col, grueso, hasta)


def pastilla(p: QPainter, s: str, x: float, y: float, a: float = 1.0, h: float = 28, px: float = 13.5, bg=BLANCO, fg=NEGRO, ic: str = "", al: str = "izq", k: float = 1.0) -> float:
    """Un rótulo redondo, con su icono. `y`: su centro. `k`: cuánto ha crecido. → lo que ocupa."""
    an = z.ancho(s, px) + (h * .9 if not ic else h * 1.65)
    x -= an / 2 if al == "cen" else an if al == "der" else 0
    if a <= .004:
        return an
    with z.Aparte(p, a):
        if k != 1:
            p.translate(x + an / 2, y)
            p.scale(k, k)
            p.translate(-x - an / 2, -y)
        p.fillPath(z.cont(x, y - h / 2, an, h, h / 2), QColor(bg))
        dx = h * .45
        if ic:
            (trazo if ic in (NUBE, ESCUDO, LUPA, DISCO, ETIQUETA) else z.icono)(p, ic, x + h * .58, y, h * .62, fg, 2.1)
            dx = h * 1.05
        z.tx(p, s, x + dx, y + px * .36, px, fg)
    return an


def marca(p: QPainter, x: float, y: float, r: float, bien: bool, a: float = 1.0, k: float = 1.0) -> None:
    """✓ blanco o ✕ rojo, en su círculo."""
    if a <= .004:
        return
    with z.Aparte(p, a):
        z.redondo(p, x, y, r * k, BLANCO if bien else T.DANGER)
        z.icono(p, "sel" if bien else "equis", x, y, r * 1.35 * k, NEGRO if bien else BLANCO, 3)


def barra(p: QPainter, x: float, y: float, w: float, k: float, h: float = 5, col=BLANCO, fondo=TENUE) -> None:
    z.barra(p, x, y, w, h, fondo)
    if k > 0:
        z.barra(p, x, y, max(h, w * z.tope(k)), h, col)


def suelo(p: QPainter, claro: bool = False) -> None:
    if not claro:
        p.fillRect(QRectF(0, 0, W, H), QColor(SUELO))
        return
    g = QLinearGradient(0, 0, 0, H)
    g.setColorAt(0, QColor(z.FONDO_A))
    g.setColorAt(1, QColor(z.FONDO_B))
    p.fillRect(QRectF(0, 0, W, H), g)


def linea(p: QPainter, x0: float, y0: float, x1: float, y1: float, a: float = 1.0, g: float = 2.5, col: str = BLANCO) -> None:
    if a > .004:
        p.setPen(mo.pluma(a, g, col))
        p.drawLine(QPointF(x0, y0), QPointF(x1, y1))


def arco(p: QPainter, x: float, y: float, r: float, k: float, a: float = 1.0, g: float = 4, col: str = BLANCO, base: float = .2) -> None:
    """Un círculo que se va completando desde arriba."""
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(mo.pluma(a * base, g, col))
    p.drawEllipse(QPointF(x, y), r, r)
    p.setPen(mo.pluma(a, g, col))
    p.drawArc(QRectF(x - r, y - r, 2 * r, 2 * r), 90 * 16, -round(360 * 16 * z.tope(k)))


# ------------------------------------------------------------------ Edición
def v_editor(p: QPainter, t: float, px: float) -> None:
    """La foto plana; la nube se tacha; y la luz de RawFlow la cruza y la deja hecha."""
    fin = e(t, 5.5, 6)
    pon(p, 20, 0, 0, W, H, 0, PLANA, 1, px)
    k = e(t, 1.9, 3.7)
    if k > 0:
        p.save()
        p.setClipRect(QRectF(0, 0, W * k, H), Qt.ClipOperation.IntersectClip)
        pon(p, 20, 0, 0, W, H, 0, BUENA, 1 - fin, px)
        p.restore()
        linea(p, W * k, 0, W * k, H, vive(t, 1.9, 3.75, .15, .15), 3)
    a = vive(t, .25, 1.95)
    if a > 0:
        with z.Aparte(p, a):
            z.redondo(p, W / 2, H / 2, 40 * (.8 + .2 * z.REBOTE(z.tope((t - .25) / .45))), NEGRO)
            trazo(p, NUBE, W / 2, H / 2 + 1, 42, BLANCO, 1.7)
            c = e(t, .95, 1.3)
            linea(p, W / 2 - 20, H / 2 + 20, W / 2 - 20 + 40 * c, H / 2 + 20 - 40 * c, 1 if c > 0 else 0, 9, NEGRO)
            linea(p, W / 2 - 20, H / 2 + 20, W / 2 - 20 + 40 * c, H / 2 + 20 - 40 * c, 1 if c > 0 else 0, 3.4, T.DANGER)
    s = vive(t, 3.7, 5.9)
    pastilla(p, "Sin internet", 16, H - 28, s, 32, 14.5, ic="marca", k=.85 + .15 * z.REBOTE(z.tope((t - 3.7) / .4)))


def v_ajustar(p: QPainter, t: float, px: float) -> None:
    """Tres mandos se mueven solos y la foto cambia con cada uno."""
    fin = e(t, 5.4, 6)
    luz, con, col = (e(t, a, a + .9) for a in (.6, 1.6, 2.6))
    pon(p, 13, 0, 0, W, H, 0, (0, .7, .7, .6), 1, px)
    for k, rev in ((luz, (0, .74, 1.0, .6)), (con, (0, 1, 1.03, .62)), (col, BUENA)):
        pon(p, 13, 0, 0, W, H, 0, rev, k * (1 - fin), px)
    a = vive(t, .1, 5.8)
    with z.Aparte(p, a):
        p.fillPath(z.cont(246 + 16 * (1 - a), 46, 138, 144, 26), QColor(0, 0, 0, 222))
        for i, (ic, k, de, a_) in enumerate((("lum", luz, .18, .66), ("dxo", con, .3, .74), ("ima", col, .12, .8))):
            y, v = 82 + i * 37, z.mezcla(de, a_, k * (1 - fin))
            z.icono(p, ic, 268 + 16 * (1 - a), y, 21, BLANCO, 1.8)
            barra(p, 288 + 16 * (1 - a), y - 2, 78, v, 4)
            z.redondo(p, 288 + 16 * (1 - a) + 78 * v, y, 7, BLANCO)
    pastilla(p, "Tu perfil", 16, H - 28, vive(t, 3.6, 5.8), 32, 14.5, ic="sel", k=.85 + .15 * z.REBOTE(z.tope((t - 3.6) / .4)))


# ------------------------------------------------------------------ Selección
def v_separar(p: QPainter, t: float, px: float) -> None:
    """Una carpeta se abre y cada foto cae en su montón: las buenas a un lado, las malas al otro."""
    suelo(p)
    LOTE = ((3, 1), (34, 1), (36, 0), (20, 1), (25, 0), (46, 1), (7, 1), (50, 1))
    fin = 1 - e(t, 6.4, 6.9)
    with z.Aparte(p, fin):
        buenas = malas = 0
        for i, (n, bien) in enumerate(LOTE):
            s = .5 + i * .66
            if t < s:
                break
            llega, va = z.REBOTE(z.tope((t - s) / .32)), e(t, s + .42, s + .86)
            buenas, malas = buenas + (bien and va > .6), malas + (not bien and va > .6)
            j = sum(1 for m, b in LOTE[:i] if b == bien)
            dx, dy, g = z.mezcla(140, 262 if bien else 18, va), z.mezcla(64, 66 + 3 * j, va), z.mezcla(0, (-7, 5, -3, 8, -5, 2)[j % 6], va)
            w, h = z.mezcla(120 * (.6 + .4 * llega), 120, va), z.mezcla(84 * (.6 + .4 * llega), 84, va)
            (pon if bien else movida)(p, n, dx + (120 - w) / 2, dy + (84 - h) / 2, w, h, 12, **({"px": px, "tam": (120, 84)} if bien else {}), a=z.tope(llega * 1.5), giro=g)
            if va < .5:
                marca(p, 200, 168, 13, bool(bien), vive(t, s + .2, s + .62, .12, .12), z.REBOTE(z.tope((t - s - .2) / .22)))
        for x, s, n, bien in ((78, "Malas", malas, False), (322, "Buenas", buenas, True)):
            a = e(t, .1, .5)
            z.tx(p, s, x, 204, 15, z.color(SUELO, GRIS, a), al="cen")
            z.tx(p, str(n), x, 42, 26, z.color(SUELO, BLANCO if bien or not n else T.DANGER, a), al="cen")
    z.icono(p, "carp", 200, 30, 32, BLANCO, 1.7, e(t, 0, .45) * 1.0 if t < .5 else 1.0) if fin > .5 else None


def v_lupa(p: QPainter, t: float, px: float) -> None:
    """La lupa recorre la foto entera y da con lo que estaba movido."""
    fin = e(t, 4.9, 5.4)
    pon(p, 36, 0, 0, W, H, 0, (0, .8, .7, .8), 1, px)
    u = z.tope((t - .4) / 2.7)
    cx, cy = 70 + 260 * (.5 - .5 * math.cos(u * math.pi * 2.3)), 52 + 120 * u
    a = vive(t, .2, 3.5)
    if a > 0:
        p.save()
        c = QPainterPath()
        c.addEllipse(QPointF(cx, cy), 46, 46)
        p.setClipPath(c, Qt.ClipOperation.IntersectClip)
        pon(p, 36, -cx * .6, -cy * .6, W * 1.6, H * 1.6, 0, BUENA, a, px, (W, H))
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(mo.pluma(a, 4.5))
        p.drawEllipse(QPointF(cx, cy), 46, 46)
        linea(p, cx + 34, cy + 34, cx + 56, cy + 56, a, 8)
    s = vive(t, 3.3, 5.2)
    movida(p, 36, 0, 0, W, H, 0, s * .9)
    marca(p, W / 2, H / 2 - 8, 30, False, s, z.REBOTE(z.tope((t - 3.3) / .4)))
    pastilla(p, "Movida", W / 2, H - 42, s, 30, 14.5, bg="#00000000" if s < .01 else NEGRO, fg=BLANCO, al="cen")
    pon(p, 36, 0, 0, W, H, 0, (0, .8, .7, .8), fin, px)


def v_igualar(p: QPainter, t: float, px: float) -> None:
    """Tres fotos seguidas con luces distintas; pasa la onda y quedan iguales."""
    suelo(p)
    LUZ = ((0, .9, .42, .9), (0, 1, .82, 1), (0, .8, 1.62, .8))
    YA = (214.0, 200.0, 180.0)
    fin = e(t, 5, 5.6)
    ks = [e(t, 1.3 + .38 * i, 2.2 + .38 * i) * (1 - fin) for i in range(3)]
    pts = []
    for i, n in enumerate((6, 7, 8)):
        x = 14 + i * 126
        pon(p, n, x, 16, 120, 148, 16, LUZ[i], 1, px)
        pon(p, n, x, 16, 120, 148, 16, BUENA, ks[i], px)
        pts.append(QPointF(x + 60, z.mezcla(YA[i], 198.0, z.REBOTE(ks[i]) if fin == 0 else ks[i])))
    o = vive(t, 1.2, 3.0, .2, .3)
    if o > 0:
        x = z.mezcla(-10, W + 10, e(t, 1.2, 3.0, z.recta))
        g = QLinearGradient(x - 60, 0, x + 10, 0)
        for s, q in ((0, 0), (.85, round(150 * o)), (1, 0)):
            g.setColorAt(s, QColor(255, 255, 255, q))
        p.fillRect(QRectF(x - 60, 16, 70, 148), g)
    c = QPainterPath(pts[0])
    for a_, b in zip(pts, pts[1:]):
        m = (a_.x() + b.x()) / 2
        c.cubicTo(QPointF(m, a_.y()), QPointF(m, b.y()), b)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(mo.pluma(.35, 2.5))
    p.drawPath(c)
    for q, k in zip(pts, ks):
        z.redondo(p, q.x(), q.y(), 6.5, z.color("#77777F", BLANCO, k))


def v_nivelar(p: QPainter, t: float, px: float) -> None:
    """Busca entre tus escenas la que se parece, y toma su luz."""
    suelo(p)
    fin = e(t, 5.5, 6.1)
    k = e(t, 3.1, 4.2) * (1 - fin)
    pon(p, 3, 14, 16, 232, 204, 18, OSCURA, 1, px)
    pon(p, 3, 14, 16, 232, 204, 18, BUENA, k, px)
    OTRAS, TOCA = (34, 46, 4), 2
    i = 0 if t < 1.15 else 1 if t < 1.75 else 2
    visto = e(t, 2.3, 2.6) * (1 - fin)
    for j, n in enumerate(OTRAS):
        y = 16 + j * 70
        a = e(t, .15 + .1 * j, .5 + .1 * j) * (1 - fin)
        apaga = 1 - (.72 * visto if j != TOCA else 0)
        pon(p, n, 268, y + 8 * (1 - a), 118, 64, 14, BUENA, a * apaga, px)
    if .55 < t < 5.4:
        y = z.mezcla(16 + 70 * max(0, i - 1), 16 + 70 * i, z.SUAVE(z.tope((t - (.55, 1.15, 1.75)[i]) / .3))) if i else 16
        mo.visor(p, QRectF(262, y - 6, 130, 76), vive(t, .55, 5.4, .15, .3), 3.2)
        r = .5 + .5 * math.sin(t * 9) if t < 2.3 else 0
        linea(p, 250, 118, 262, y + 32, (.25 + .5 * r) * (1 - visto), 2.5)
    marca(p, 380, 164, 12, True, visto, z.REBOTE(z.tope((t - 2.3) / .35)))
    if 2.6 < t < 4.2:                              # la luz, viajando de una a otra
        for q in range(7):
            u = z.tope((t - 2.6 - q * .07) / .9)
            if 0 < u < 1:
                v = z.IGUAL(u)
                z.redondo(p, z.mezcla(290, 130, v), 188 - 70 * v - 46 * math.sin(math.pi * v), 5.5 - .5 * q, QColor(255, 255, 255, round(220 * math.sin(math.pi * u))))


# ------------------------------------------------------------------ Entrega
def v_etiqueta(p: QPainter, t: float, px: float) -> None:
    """A la foto le salen sus etiquetas; después se escribe una y aparecen todas las suyas."""
    suelo(p)
    a1, a2 = 1 - e(t, 3.2, 3.6), e(t, 3.5, 3.9) * (1 - e(t, 7.0, 7.5))
    if a1 > 0 or t > 7.2:
        with z.Aparte(p, max(a1, e(t, 7.2, 7.5))):
            pon(p, 7, 16, 18, 214, 200, 18, BUENA, 1, px)
            for i, s in enumerate(("Boda", "Ana y Luis", "25 dic 2026", "Ceremonia")):
                s0 = .45 + i * .42
                k = z.REBOTE(z.tope((t - s0) / .36)) if t < 7 else 0
                pastilla(p, s, 250, 46 + i * 48, z.tope((t - s0) / .15) if t < 7 else 0, 32, 14, ic=ETIQUETA, k=.7 + .3 * k)
    if a2 > 0:
        with z.Aparte(p, a2):
            p.fillPath(z.cont(16, 14, 368, 42, 21), QColor(TARJETA))
            trazo(p, LUPA, 40, 35, 21, GRIS, 2)
            s = "Baile"[:int(z.tope((t - 4.1) / .7) * 5.01)]
            an = z.tx(p, s, 58, 41, 18, BLANCO)
            if (t * 1.8) % 1 < .55:
                linea(p, 60 + an, 25, 60 + an, 45, 1, 2)
            hay = e(t, 4.85, 5.3)
            for i, n in enumerate((7, 34, 20, 37, 10, 36, 3, 38)):
                si = n in (34, 36, 37, 38)
                x, y = 16 + (i % 4) * 94, 70 + (i // 4) * 78
                c = hay if si else 0
                pon(p, n, x - 2 * c, y - 2 * c, 86 + 4 * c, 68 + 4 * c, 13, BUENA, 1 if si else 1 - .84 * hay, px, (90, 72))
            z.tx(p, "4 fotos", 368, 41, 15, z.color(TARJETA, GRIS, hay), al="der")


def v_momentos(p: QPainter, t: float, px: float) -> None:
    """La IA mira cada foto y dice qué momento es."""
    LOTE = ((19, "Preparativos", (150, 30, 110, 120)), (7, "Ceremonia", (150, 60, 110, 130)), (46, "Familia", (60, 60, 280, 130)), (34, "Baile", (140, 50, 130, 140)))
    i, u = int(t / 1.6) % 4, t % 1.6
    n, s, v = LOTE[i]
    pon(p, LOTE[i - 1][0], 0, 0, W, H, 0, BUENA, 1, px)
    k = e(u, 0, .34)
    pon(p, n, 0, 0, W, H, 0, BUENA, k, px)
    c = z.REBOTE(z.tope((u - .22) / .45))
    q = QRectF(*v)
    g = 46 * (1 - c)
    mo.visor(p, q.adjusted(-g, -g, g, g), vive(u, .2, 1.6, .2, .2), 4)
    a = vive(u, .62, 1.6, .16, .2)
    pastilla(p, s, W / 2, H - 30, a, 36, 17, al="cen", ic="sel", k=.82 + .18 * z.REBOTE(z.tope((u - .62) / .36)))


def v_partes(p: QPainter, t: float, px: float) -> None:
    """Las finales, revueltas, se ordenan solas en sus tres partes y cambian de nombre."""
    suelo(p)
    # (foto, su columna y su renglón, al final; el orden de la lista es el revuelto)
    LOTE = ((34, 2, 0), (2, 1, 0), (19, 0, 0), (16, 2, 1), (21, 0, 1), (10, 1, 1))
    PARTE = ("Maquillaje", "Iglesia", "Recepción")
    vuelve = e(t, 5.9, 6.5)
    for c, s in enumerate(PARTE):
        a = e(t, 1.9 + .12 * c, 2.3 + .12 * c) * (1 - vuelve)
        z.tx(p, s, 16 + c * 127 + 57, 26 + 8 * (1 - a), 16, z.color(SUELO, BLANCO, a), al="cen")
    for i, (n, c, r) in enumerate(LOTE):
        k = e(t, .9 + .09 * i, 1.9 + .09 * i) * (1 - vuelve)
        x = z.mezcla(16 + (i % 3) * 127, 16 + c * 127, k)
        y = z.mezcla(22 + (i // 3) * 104, 38 + r * 98, k) - 16 * math.sin(math.pi * k) * (1 if i % 2 else -1)
        pon(p, n, x, y, 114, 74, 13, BUENA, 1, px)
        nuevo = f"{PARTE[c]} {r + 1}"
        if k < .5:
            z.tx(p, f"DSC0{4120 + 37 * i}", x + 57, y + 90, 12.5, z.color(SUELO, GRIS, 1 - k * 2), al="cen")
        else:
            z.tx(p, nuevo, x + 57, y + 90, 12.5, z.color(SUELO, BLANCO, k * 2 - 1), al="cen")


# ------------------------------------------------------------------ Al conectar
def _memoria(p: QPainter, x: float, y: float, k: float = 1.0, col=NEGRO) -> None:
    """Una tarjeta de memoria."""
    w, h = 54 * k, 68 * k
    c = QPainterPath(QPointF(x - w / 2 + 6, y - h / 2))
    c.lineTo(x + w / 2 - 17 * k, y - h / 2)
    c.lineTo(x + w / 2, y - h / 2 + 17 * k)
    c.lineTo(x + w / 2, y + h / 2 - 6)
    c.quadTo(x + w / 2, y + h / 2, x + w / 2 - 6, y + h / 2)
    c.lineTo(x - w / 2 + 6, y + h / 2)
    c.quadTo(x - w / 2, y + h / 2, x - w / 2, y + h / 2 - 6)
    c.lineTo(x - w / 2, y - h / 2 + 6)
    c.quadTo(x - w / 2, y - h / 2, x - w / 2 + 6, y - h / 2)
    p.fillPath(c, QColor(col))
    for i in range(4):
        z.barra(p, x - w / 2 + (9 + i * 8) * k, y - h / 2 + 8 * k, 4 * k, 12 * k, GRIS)


def v_solo(p: QPainter, t: float, px: float) -> None:
    """Entra la memoria, cuenta 3, 2, 1 y empieza sin tocar nada."""
    suelo(p, True)
    fin = e(t, 6.5, 7)
    entra = e(t, .2, .95, z.IGUAL)
    sube = z.SUAVE(z.tope((t - 1.0) / .7)) * (1 - fin)
    if sube > 0:
        x, y, w, h = z.mezcla(140, 56, sube), z.mezcla(150, 12, sube), z.mezcla(120, 288, sube), z.mezcla(40, 170, sube)
        caja, forma = (x, y, w, h, 24.0), z.cont(x, y, w, h, 24)
        z.pinta(p, forma, foto(20).pix(288, 170, z.GRIS, px), x, y, w, h)
        pon(p, 20, x, y, w, h, 24, BUENA, e(t, 4.7, 5.2) * (1 - fin), px, (288, 170))
        if 1.6 < t < 4.6:
            mo.cuenta_atras(p, forma, caja, 3 - int(t - 1.6), (t - 1.6) % 1, t - 1.6)
    if entra < 1:
        _memoria(p, W / 2, z.mezcla(40, 190, entra))
    with z.Aparte(p, e(t, 6.65, 7)):                 # (la siguiente memoria: así el bucle no da un salto)
        _memoria(p, W / 2, 40)
    pulsa = z.latido(t - 4.6)
    w = z.mezcla(176, 236, sube)
    z.pieza(p, W / 2 - w / 2, 160, w, 56, 28, .5)
    a = e(t, 4.6, 5.0) * (1 - fin)
    with z.Aparte(p, (1 - e(t, .9, 1.3)) if t < 3 else fin):
        z.tx(p, "Pon la memoria", W / 2, 194, 17, BLANCO, al="cen")
    with z.Aparte(p, e(t, 1.3, 1.7) * (1 - a) * (1 - fin)):
        bw = 196 * (1 + (pulsa - 1) * .2)
        p.fillPath(z.cont(W / 2 - bw / 2, 168, bw, 40, 20), QColor(BLANCO))
        z.tx(p, f"Empieza en {max(1, 3 - int(max(0, t - 1.6)))}" if t < 4.6 else "Empezar", W / 2, 194, 17, NEGRO, al="cen")
    with z.Aparte(p, a):
        z.tx(p, "Mover", W / 2 - 96, 188, 16, BLANCO)
        z.tx(p, f"{round(1044 * e(t, 4.8, 6.6, z.recta)):,}", W / 2 + 96, 188, 16, BLANCO, al="der")
        barra(p, W / 2 - 96, 197, 192, e(t, 4.8, 6.6, z.recta), 4)


def v_copiar(p: QPainter, t: float, px: float) -> None:
    """Mientras se escribe el nombre, las fotos ya van cayendo en el disco."""
    suelo(p, True)
    fin = 1 - vive(t, 0, 6.6, .35, .45)
    k = e(t, .5, 4.2, z.recta)
    with z.Aparte(p, 1 - fin):
        z.pieza(p, 30, 16, 340, 62, 31, .45)
        s = "Ana y Luis"[:int(k * 10.01)]
        an = z.tx(p, s, 56, 54, 22, BLANCO)
        if (t * 1.7) % 1 < .55 and t < 4.6:
            linea(p, 58 + an, 34, 58 + an, 60, 1, 2)
        listo = e(t, 4.3, 4.6)
        bw = 108 * (.94 + .06 * z.REBOTE(listo)) * (1 + (z.latido(t - 5.1) - 1) * .25)
        p.fillPath(z.cont(306 - bw / 2, 26, bw, 42, 21), z.color("#26262A", BLANCO, listo))
        z.tx(p, "Empezar", 306, 53, 16, z.color("#66666C", NEGRO, listo), al="cen")
        _memoria(p, 74, 152, 1)
        z.pieza(p, 292, 118, 78, 68, 20, .3)
        trazo(p, DISCO, 331, 152, 40, BLANCO, 1.6)
    for i in range(7):                             # una tras otra, por el aire, mientras dura el nombre
        s0 = .5 + i * .53
        u = z.tope((t - s0) / .95)
        if 0 < u < 1:
            v = z.IGUAL(u)
            pon(p, (7, 34, 20, 3, 46, 50, 37)[i], z.mezcla(70, 300, v) - 6, 122 - 50 * math.sin(math.pi * v) + 8, 58, 42, 9, z.TAL_CUAL, math.sin(math.pi * u) ** .5, px, giro=-8 + 16 * v)
    with z.Aparte(p, 1 - fin):
        barra(p, 48, 206, 304, k, 6, NEGRO, "#CDCDD4")
        marca(p, 366, 122, 13, True, e(t, 4.2, 4.35), z.REBOTE(z.tope((t - 4.2) / .35)))


def v_mirar(p: QPainter, t: float, px: float) -> None:
    """Las fotos llegan en fila y, al pasar por delante, la IA ya sabe cuál vale."""
    suelo(p)
    LOTE, PASO = ((3, 1), (36, 0), (20, 1), (34, 1), (25, 0), (46, 1), (50, 1)), 126.0
    largo = PASO * len(LOTE)
    av = largo * t / 7.0
    for i, (n, bien) in enumerate(LOTE):
        x = (i * PASO + av) % largo - PASO
        if x > W:
            continue
        pasada = z.tope((x + 57 - 200) / 26)
        mala = pasada if not bien else 0
        (pon if bien else movida)(p, n, x, 64 + 5 * mala, 114, 92, 14, **({"px": px, "rev": BUENA} if bien else {}), a=1 - .55 * mala)
        marca(p, x + 97, 142 + 5 * mala, 13, bool(bien), z.tope(pasada * 2), z.REBOTE(pasada))
    c = .5 + .5 * math.sin(t * 2 * math.pi * 1)
    mo.visor(p, QRectF(200 - 66, 52, 132, 116), .75 + .25 * c, 4)
    linea(p, 200, 46, 200, 174, .5 + .4 * c, 2.5)
    k = (t / 7.0) % 1
    a = vive(t, 0, 7, .25, .25)
    z.tx(p, "Copiando", 16, 30, 15, z.color(SUELO, GRIS, a))
    z.tx(p, f"{round(1044 * k):,}", 384, 30, 15, z.color(SUELO, BLANCO, a), al="der")
    barra(p, 16, 206, 368, k * 1.0, 5, z.color(SUELO, BLANCO, a), z.color(SUELO, TENUE, 1))


# ------------------------------------------------------------------ Retoque
def _carril(p: QPainter, y: float, ic: str, s: str, k: float, a: float = 1.0) -> None:
    z.redondo(p, 44, y, 25, TARJETA)
    z.icono(p, ic, 44, y, 28, z.color("#77777F", BLANCO, a), 1.7)
    z.tx(p, s, 86, y - 6, 17, z.color("#77777F", BLANCO, a))
    barra(p, 86, y + 8, 298, k, 6)


def v_calentar(p: QPainter, t: float, px: float) -> None:
    """Mientras Imagen trabaja, el motor de Retouch4me se calienta; al acabar una, arranca la otra sin esperar."""
    suelo(p)
    fin = vive(t, 0, 6.4, .35, .45)
    with z.Aparte(p, fin):
        im, calor = e(t, .2, 3.2, z.recta), e(t, .8, 3.0)
        _carril(p, 62, "ima", "Imagen", im, 1 - .4 * e(t, 3.2, 3.5))
        marca(p, 372, 48, 11, True, e(t, 3.2, 3.35), z.REBOTE(z.tope((t - 3.2) / .35)))
        ya = e(t, 3.25, 5.7, z.recta)
        _carril(p, 164, "ret", "Retouch4me", ya, .35 + .65 * calor)
        arco(p, 44, 164, 31, calor, 1, 4.5, z.color("#FFFFFF", T.WARN, calor).name(), .15)
        for i in range(3):                         # el calor, subiendo
            u = ((t * .8 + i / 3) % 1)
            a = calor * math.sin(math.pi * u) * (1 - e(t, 3.3, 3.7))
            if a > .02:
                c = QPainterPath(QPointF(32 + i * 12, 126 - 18 * u))
                c.cubicTo(QPointF(28 + i * 12, 120 - 18 * u), QPointF(36 + i * 12, 114 - 18 * u), QPointF(32 + i * 12, 108 - 18 * u))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(mo.pluma(a * .9, 2.6, T.WARN))
                p.drawPath(c)
        u = z.tope((t - 3.2) / .4)
        if 0 < u < 1:
            z.redondo(p, z.mezcla(384, 86, z.IGUAL(u)), z.mezcla(72, 174, z.IGUAL(u)), 6, BLANCO)
        pastilla(p, "0 s de espera", 384, 208, vive(t, 3.6, 6.2), 28, 13.5, al="der", k=.85 + .15 * z.REBOTE(z.tope((t - 3.6) / .4)))


def v_adelantar(p: QPainter, t: float, px: float) -> None:
    """Bridge va sacando fotos y Retouch4me las toma según salen, sin esperar a la última."""
    suelo(p)
    LOTE = (3, 20, 34, 46, 50)
    fin = vive(t, 0, 6.4, .35, .45)
    with z.Aparte(p, fin):
        for y, ic, s in ((20, "puente", "Bridge"), (126, "ret", "Retouch4me")):
            z.icono(p, ic, 26, y + 1, 20, GRIS, 1.9)
            z.tx(p, s, 42, y + 6, 15, GRIS)
        for i, n in enumerate(LOTE):
            x, s1, s2 = 16 + i * 75, .4 + i * .72, 1.35 + i * .8
            for y in (38, 144):
                p.fillPath(z.cont(x, y, 68, 62, 13), QColor(TARJETA))
            a = e(t, s1, s1 + .3)
            pon(p, n, x, 38 + 14 * (1 - a), 68, 62, 13, PLANA, a, px)
            b = z.tope((t - s2) / .45)
            if b > 0:                              # baja de un carril al otro
                v = z.IGUAL(b)
                pon(p, n, x, z.mezcla(38, 144, v), 68, 62, 13, PLANA, 1, px)
                hecha = e(t, s2 + .55, s2 + 1.0)
                pon(p, n, x, z.mezcla(38, 144, v), 68, 62, 13, BUENA, hecha, px)
                arco(p, x + 34, 175, 20, z.tope((t - s2 - .45) / .55), vive(t, s2 + .4, s2 + 1.15, .1, .15), 3.5)
                mo.chispa(p, x + 56, 156, 10 * math.sin(math.pi * z.tope((t - s2 - .95) / .6)), 1)


def v_varias(p: QPainter, t: float, px: float) -> None:
    """De una en una… y de tres en tres."""
    suelo(p)
    fin = e(t, 6.5, 7.0)
    tres = e(t, 3.3, 3.7) * (1 - fin)
    for i, n in enumerate((12, 21, 9)):
        x, k = 14 + i * 126, 0.0
        if t < 3.3:
            k = z.tope((t - .3 - i * .95) / .9)
            activa = 0 < k < 1
        else:
            k = z.tope((t - 3.9) / 1.0) if t < 5.2 else 1.0
            activa = t < 4.9
        hecha = (e(k, .8, 1) if t < 3.3 else e(k, .8, 1)) * (1 - e(t, 3.15, 3.4) if t < 3.5 else 1 - fin)
        pon(p, n, x, 52, 120, 138, 16, (0, .84, .84, .82), 1, px)
        pon(p, n, x, 52, 120, 138, 16, BUENA, hecha, px)
        if activa and k > 0:
            fx, fy = foto(n).donde(120, 138)
            arco(p, x + 120 * z.tope(fx, .3, .7), 52 + 138 * z.tope(fy, .3, .62), 34, k, 1, 4.5)
        marca(p, x + 100, 170, 13, True, hecha, z.REBOTE(hecha))
    for s, a in (("1 a la vez", vive(t, .1, 3.4)), ("3 a la vez", vive(t, 3.5, 6.9))):
        pastilla(p, s, W / 2, 27, a, 32, 15, al="cen")
    barra(p, 14, 208, 372, (e(t, .3, 3.1, z.recta) / 3 if t < 3.3 else z.mezcla(1 / 3, 1, e(t, 3.9, 4.9, z.recta))) * (1 - fin), 5)
    _ = tres


def v_a_la_vez(p: QPainter, t: float, px: float) -> None:
    """CineSlide arma su video y, a la vez, JPEGmini aligera las fotos."""
    suelo(p)
    fin = vive(t, 0, 6.2, .35, .45)
    k = e(t, .4, 5.1, z.recta)
    with z.Aparte(p, fin):
        for x, ic, s in ((14, "cin", "CineSlide"), (206, "jpg", "JPEGmini")):
            p.fillPath(z.cont(x, 14, 180, 208, 24), QColor(TARJETA))
            z.icono(p, ic, x + 26, 38, 21, BLANCO, 1.9)
            z.tx(p, s, x + 44, 44, 16, BLANCO)
            barra(p, x + 16, 202, 148, k, 5)
        ls, u = (37, 3, 46, 20), t * .9
        i, v = int(u) % 4, e(u % 1, .62, 1)
        p.save()
        p.setClipPath(z.cont(30, 62, 148, 124, 14), Qt.ClipOperation.IntersectClip)
        pon(p, ls[i], 30 - 148 * v, 62, 148, 124, 0, BUENA, 1, px)
        pon(p, ls[(i + 1) % 4], 30 + 148 * (1 - v), 62, 148, 124, 0, BUENA, 1, px)
        for j in range(8):                         # los agujeros de la película
            for y in (66, 177):
                z.barra(p, 30 + (j * 20 - (t * 26) % 20) + 4, y, 10, 5, QColor(0, 0, 0, 190))
        p.restore()
        ap = e(t, .8, 4.6, z.IGUAL)
        w, h = z.mezcla(128, 66, ap), z.mezcla(88, 45, ap)
        cx, cy = 296, 118
        pon(p, 50, cx - w / 2, cy - h / 2, w, h, z.mezcla(14, 9, ap), BUENA, 1, px, (128, 88))
        g = 8 + 5 * math.sin(t * 5)
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            qx, qy = cx + sx * (w / 2 + g), cy + sy * (h / 2 + g)
            a = vive(t, .8, 4.8)
            linea(p, qx, qy, qx + sx * 9, qy, a, 2.6)
            linea(p, qx, qy, qx, qy + sy * 9, a, 2.6)
        z.tx(p, f"{z.mezcla(12.4, 3.1, ap):.1f} MB", cx, 190, 15, BLANCO, al="cen")


# ------------------------------------------------------------------ Equipo
def v_interfaz(p: QPainter, t: float, px: float) -> None:
    """La nueva y la antigua, con una cortina que va de una a otra."""
    LIMA = "#C8FF4D"
    suelo(p, True)
    z.pinta(p, z.cont(102, 20, 196, 124, 22), foto(20).pix(196, 124, z.GRIS, px), 102, 20, 196, 124)
    z.pieza(p, 92, 134, 216, 44, 22, .5)
    z.tx(p, "Ana y Luis", 112, 161, 15, BLANCO)
    p.fillPath(z.cont(222, 140, 80, 32, 16), QColor(BLANCO))
    z.tx(p, "Empezar", 262, 161, 13, NEGRO, al="cen")
    z.pieza(p, 150, 194, 100, 28, 14, .35)
    for i in range(4):
        z.redondo(p, 170 + i * 20, 208, 4, BLANCO if i == 0 else "#66666C")
    k = vive(t, 1.2, 5.0, 1.0, 1.0)
    x = W * (1 - k)
    if k > 0:
        p.save()
        p.setClipRect(QRectF(x, 0, W - x, H), Qt.ClipOperation.IntersectClip)
        p.fillRect(QRectF(0, 0, W, H), QColor("#0B0D12"))
        for i, n in enumerate((3, 34, 46, 50, 7, 37, 20, 38)):
            pon(p, n, 6 + (i % 4) * 98, 6 + (i // 4) * 114, 94, 110, 6, (0, .9, .42, .7), 1, px)
        p.fillPath(z.cont(46, 62, 308, 116, 12), QColor("#14171F"))
        z.tx(p, "¿Qué evento es?", 66, 92, 17, BLANCO)
        p.fillPath(z.cont(66, 104, 176, 34, 8), QColor("#1E222C"))
        z.tx(p, "Ana y Luis", 78, 126, 14, "#C6CAD3")
        p.fillPath(z.cont(252, 104, 84, 34, 8), QColor(LIMA))
        z.tx(p, "Empezar", 294, 126, 13.5, "#0B0D12", al="cen")
        for i in range(8):
            z.barra(p, 66 + i * 34, 156, 28, 5, LIMA if i < 3 else "#2C313D")
        p.restore()
        if 0 < k < 1:
            linea(p, x, 0, x, H, 1, 3)
    pastilla(p, "Nueva", 14, 24, 1 - k, 28, 13.5, NEGRO, BLANCO)
    pastilla(p, "Antigua", W - 14, 24, k, 28, 13.5, LIMA, "#0B0D12", al="der")


def v_proteger(p: QPainter, t: float, px: float) -> None:
    """Al empezar, RawFlow cierra los demás programas; los de tu lista se quedan."""
    suelo(p, True)
    vuelve = e(t, 5.4, 6)
    onda = z.tope((t - 1.9) / .9)
    LOTE = ((14, 14, "Spotify", True), (206, 14, "Navegador", False), (14, 124, "Juego", False), (206, 124, "WhatsApp", True))
    for i, (x, y, s, queda) in enumerate(LOTE):
        k = 0.0 if queda else e(t, 2.1 + .12 * i, 2.6 + .12 * i) * (1 - vuelve)
        m = 1 + (.03 * math.sin(math.pi * z.tope((t - 2.1) / .6)) if queda else -.22 * k)
        with z.Aparte(p, 1 - k):
            p.translate(x + 90, y + 49)
            p.scale(m, m)
            p.translate(-x - 90, -y - 49)
            z.pieza(p, x, y, 180, 98, 16, .25)
            for j in range(3):
                z.redondo(p, x + 16 + j * 12, y + 15, 3.4, "#55555C")
            z.tx(p, s, x + 90, y + 60, 17, BLANCO, al="cen")
            z.barra(p, x + 50, y + 74, 80, 4, TENUE)
        if queda:
            a = e(t, .5 + .2 * (i > 0), .9 + .2 * (i > 0)) * (1 - vuelve)
            r = 16 * (.6 + .4 * z.REBOTE(a)) * z.latido(t - 2.3)
            with z.Aparte(p, a):
                z.redondo(p, x + 160, y + 14, r + 2, BLANCO)
                trazo(p, ESCUDO, x + 160, y + 14.5, r * 1.35, NEGRO, 2.2)
    if 0 < onda < 1:
        mo.onda(p, W / 2 - 30, H / 2 - 22, 60, 44, 22, onda, NEGRO, 150)
    a = vive(t, 1.3, 5.7)
    if a > .01:
        z.sombra(p, W / 2 - 62, H / 2 - 20, 124, 42, 21, .5 * a, 16, 6)
    pastilla(p, "Empezar", W / 2, H / 2, a, 46, 18, BLANCO, NEGRO, al="cen", ic="marca", k=(.8 + .2 * z.REBOTE(z.tope((t - 1.3) / .4))) * (1 + (z.latido(t - 1.85) - 1) * .4))


def v_buscar(p: QPainter, t: float, px: float) -> None:
    """Mira si hay una RawFlow nueva, la encuentra y se pone."""
    suelo(p, True)
    cx, cy, fin = W / 2, 104.0, e(t, 5.6, 6.1)
    busca, halla, pone = vive(t, .2, 2.0), e(t, 2.0, 2.35), e(t, 3.1, 4.5)
    bote = 1 + .07 * math.sin(math.pi * z.tope((t - 4.5) / .4))
    p.save()
    p.translate(cx, cy)
    p.scale(bote, bote)
    z.pieza(p, -48, -48, 96, 96, 29, .5)
    z.icono(p, "marca", 0, 0, 74, BLANCO, 1.9)
    p.restore()
    if busca > 0:
        for i in range(2):
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(mo.pluma(busca * (.9 if i == 0 else .35), 4, NEGRO))
            p.drawArc(QRectF(cx - 68, cy - 68, 136, 136), round((-t * 300 + 180 * i) * 16), 84 * 16)
    if 0 < pone and t < 4.8:
        arco(p, cx, cy, 68, pone, 1 - e(t, 4.5, 4.8), 5, NEGRO, .12)
    a = halla * (1 - e(t, 4.5, 4.6)) * (1 - fin)
    if a > 0:
        with z.Aparte(p, a):
            k = z.REBOTE(z.tope((t - 2.0) / .4))
            z.redondo(p, cx + 46, cy - 46, 22 * k, BLANCO)
            z.redondo(p, cx + 46, cy - 46, 18 * k, NEGRO)
            z.icono(p, "sube", cx + 46, cy - 46 - 3 * abs(math.sin(t * 4)), 23 * k, BLANCO, 2.6)
    marca_ = e(t, 4.5, 4.65) * (1 - fin)
    if marca_ > 0:
        with z.Aparte(p, marca_):
            k = z.REBOTE(z.tope((t - 4.5) / .4))
            z.redondo(p, cx + 46, cy - 46, 22 * k, BLANCO)
            z.redondo(p, cx + 46, cy - 46, 18 * k, NEGRO)
            z.icono(p, "sel", cx + 46, cy - 46, 23 * k, BLANCO, 3)
    for s, q in (("Buscando", vive(t, .2, 2.0)), ("Hay una nueva", vive(t, 2.1, 4.5)), ("Al día", vive(t, 4.6, 6.0))):
        with z.Aparte(p, q):
            z.tx(p, s, cx, 212, 18, NEGRO, al="cen")


VIDEOS = {
    "editor": (v_editor, 6.0), "ajustar": (v_ajustar, 6.0), "separar": (v_separar, 7.0), "lupa": (v_lupa, 5.4), "igualar": (v_igualar, 5.6),
    "nivelar": (v_nivelar, 6.1), "etiqueta": (v_etiqueta, 7.5), "momentos": (v_momentos, 6.4), "partes": (v_partes, 6.5), "solo": (v_solo, 7.0),
    "copiar": (v_copiar, 6.6), "mirar": (v_mirar, 7.0), "calentar": (v_calentar, 6.4), "adelantar": (v_adelantar, 6.4), "varias": (v_varias, 7.0),
    "a_la_vez": (v_a_la_vez, 6.2), "interfaz": (v_interfaz, 6.0), "proteger": (v_proteger, 6.0), "buscar": (v_buscar, 6.1),
}
QUIETO = {"editor": 4.6, "ajustar": 4.4, "separar": 5.6, "lupa": 4.0, "igualar": 4.0, "nivelar": 4.8, "etiqueta": 2.6, "momentos": 2.6, "partes": 4.4, "solo": 2.4, "copiar": 3.0,
          "mirar": 2.4, "calentar": 4.4, "adelantar": 4.0, "varias": 4.6, "a_la_vez": 3.0, "interfaz": 1.7, "proteger": 3.6, "buscar": 3.6}      # sin animaciones: el cuadro que lo cuenta


def pinta(cual: str, p: QPainter, r: QRectF, t: float, radio: float = 14.0, px: float = 1.0) -> None:
    """El video `cual` dentro de `r`, en el segundo `t` (en bucle)."""
    fn, dura = VIDEOS[cual]
    k = max(r.width() / W, r.height() / H)
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    p.setClipPath(z.cont(r.x(), r.y(), r.width(), r.height(), radio), Qt.ClipOperation.IntersectClip)
    p.translate(r.center().x() - W * k / 2, r.center().y() - H * k / 2)
    p.scale(k, k)
    try:
        fn(p, QUIETO[cual] if T.reduce_motion() else t % dura, px * k)
    finally:
        p.restore()


def escena(cual: str):
    """Para el rincón de Ajustes (dibujos.Explica), cuando al lado no hay sitio."""
    return lambda p, r, t: pinta(cual, p, r, t, 14.0, p.device().devicePixelRatioF())


# ------------------------------------------------------------------ la pieza que sale al lado
class Cine(QWidget):
    """Pegada a la derecha de Ajustes, a la altura de la fila que se mira: su video, su nombre y qué hace. Al pasar a otra fila se desliza hasta ella."""
    ANCHO, MIN, SEP, MARGEN = 470.0, 268.0, 20.0, 34.0      # la pieza; lo menos que puede medir; lo que la separa de Ajustes; sitio para su sombra

    def __init__(self, padre: QWidget):
        super().__init__(padre)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.fila = self.antes = None
        self.cual = ""
        self.ve, self.y_, self.cambia = z.V(0.0), z.V(0.0), z.V(1.0)
        self.w = self.ANCHO
        self.panel = QRectF()
        self.t0 = self.t_antes = 0.0
        self.reloj = anim.frame_timer(self, 16, self._tic)
        self.espera = QTimer(self, singleShot=True, interval=90, timeout=self._sale)
        self.adios = QTimer(self, singleShot=True, interval=170, timeout=self._se_va)
        self.fuego = QTimer(self, interval=24, timeout=self._calienta)
        self.pend: list = []
        self._lienzo = None
        self.hide()

    @staticmethod
    def alto(w: float) -> float:
        """Lo que mide de alto con ese ancho: el video (con 10 px de aire) y dos renglones."""
        return 10 + (w - 20) * H / W + 92

    def sitio(self, panel: QRectF) -> float:
        """El ancho que cabe entre Ajustes y el borde de la ventana (0: no cabe)."""
        hay = self.parentWidget().width() - panel.right() - self.SEP - 16
        return min(self.ANCHO, hay) if hay >= self.MIN else 0.0

    def prepara(self, panel: QRectF, cuales) -> None:
        """Con Ajustes ya quieto: cada foto de cada video, leída y recortada a su tamaño, de una en una. La primera vez que se usaban daban tirones de
        hasta 87 ms (medido, 2-ene-2027)."""
        w, px = self.sitio(panel), self.devicePixelRatioF()
        if not w or T.reduce_motion() or getattr(self, "_hecho", None) == (w, px):
            return
        self._hecho = w, px
        self._lienzo = QImage(8, 8, QImage.Format.Format_RGB32)      # (pintar en un lienzo mínimo: lo que cuesta es recortar, no pintar)
        self.pend = [(c, VIDEOS[c][1] * i / 9) for c in cuales for i in range(9)]
        self.fuego.start()

    def _calienta(self) -> None:
        if not self.pend:
            self.fuego.stop()
            return
        t0 = time.perf_counter()
        while self.pend and time.perf_counter() - t0 < .006:
            c, t = self.pend.pop(0)
            p = QPainter(self._lienzo)
            pinta(c, p, QRectF(0, 0, self.w_de(), self.w_de() * H / W), t, 26, self.devicePixelRatioF())
            p.end()

    def w_de(self) -> float:
        return self._hecho[0] - 20

    def muestra(self, fila, cual: str, panel: QRectF, y: float) -> bool:
        """`panel`: dónde está Ajustes, y `y`: la mitad de la fila, en la ventana de RawFlow. → False si no cabe."""
        w = self.sitio(panel)
        if not w or cual not in VIDEOS:
            return False
        self.adios.stop()
        if fila is self.fila and self.ve.b == 1.0:
            return True
        self._va = (fila, cual, QRectF(panel), y, w)
        if self.ve.b == 1.0:
            self._sale()
        elif not self.espera.isActive():
            self.espera.start()                    # (pasar por encima de camino a otra cosa no lo saca)
        return True

    _va = None

    def calla(self, fila) -> None:
        if self._va is not None and self._va[0] is fila:
            self.espera.stop()
            self.adios.start()

    def cierra(self) -> None:
        """Ajustes se cierra o cambia de pestaña: fuera ya."""
        self.espera.stop()
        self.adios.stop()
        self.reloj.stop()
        self.fuego.stop()
        self.fila = self._va = None
        self.ve.pon(0.0)
        self.hide()
        if self.pend:                              # (a medias: la próxima vez, entero)
            self.pend, self._hecho = [], None

    def _sale(self) -> None:
        if self._va is None:
            return
        fila, cual, self.panel, y, self.w = self._va
        ahora, quieto = time.monotonic(), T.reduce_motion()
        h = self.alto(self.w)
        yy = z.tope(y - h / 2, 14, max(14, self.parentWidget().height() - h - 22))
        if self.ve.b < 1:
            self.y_.pon(yy)
            self.cambia.pon(1.0)
            self.antes = None
        else:
            self.y_.ir(yy, .5)
            self.antes, self.t_antes = (self.cual, self.t0), ahora
            self.cambia.pon(0.0)
            self.cambia.ir(1.0, .28, z.IGUAL)
        self.fila, self.cual, self.t0 = fila, cual, ahora
        self.ve.ir(1.0, .46)
        # (todo el carril de la derecha: la pieza se desliza por él sin mover la ventanita)
        self.setGeometry(round(self.panel.right() + self.SEP - self.MARGEN), 0, round(self.w + 2 * self.MARGEN), self.parentWidget().height())
        self.show()
        self.raise_()
        if not quieto:
            self.reloj.start()
        self.update()

    def _se_va(self) -> None:
        self.fila = self._va = None
        self.ve.ir(0.0, .24, z.IGUAL)
        if T.reduce_motion():
            self.hide()
        else:
            self.reloj.start()

    def _caja(self, ahora: float) -> QRectF:
        return QRectF(self.MARGEN, self.y_.en(ahora), self.w, self.alto(self.w))

    def _tic(self) -> None:
        ahora = time.monotonic()
        if self.ve.b == 0 and not self.ve.vivo(ahora):
            self.reloj.stop()
            self.hide()
            return
        if self.y_.vivo(ahora) or self.ve.vivo(ahora):
            self.update()
        else:                                      # (quieta: solo el cuadro del video)
            c = self._caja(ahora)
            self.update(QRectF(c.x(), c.y(), c.width(), c.height()).toAlignedRect() if self.cambia.vivo(ahora) else
                        QRectF(c.x() + 8, c.y() + 8, c.width() - 16, (self.w - 20) * H / W + 6).toAlignedRect())

    def hideEvent(self, ev):  # noqa: N802
        self.reloj.stop()
        super().hideEvent(ev)

    def paintEvent(self, _e):  # noqa: N802
        ahora = time.monotonic()
        v = self.ve.en(ahora)
        if v <= .004 or not self.cual:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        c = self._caja(ahora)
        p.setOpacity(z.tope(v * 1.25))
        # sale de detrás de Ajustes, creciendo un poco
        k = .94 + .06 * v
        p.translate(c.x() - 44 * (1 - v), c.center().y())
        p.scale(k, k)
        p.translate(-c.x(), -c.center().y())
        z.sombra(p, c.x(), c.y(), c.width(), c.height(), 34, .3, 30, 12)
        p.fillPath(z.cont(c.x(), c.y(), c.width(), c.height(), 34), QColor(NEGRO))
        hv = (self.w - 20) * H / W
        r, px = QRectF(c.x() + 10, c.y() + 10, self.w - 20, hv), self.devicePixelRatioF()
        q, base = self.cambia.en(ahora), p.opacity()
        if q < 1 and self.antes:
            pinta(self.antes[0], p, r, ahora - self.antes[1], 26, px)
        p.setOpacity(base * q)
        pinta(self.cual, p, r, ahora - self.t0, 26, px)
        if self.fila is not None:
            self._dicho = (self.fila.titulo, self.fila.que)
        titulo, que = self._dicho
        y, g = r.bottom() + 12, z.tope(self.w / 404, .9, 1.16)
        z.tx(p, titulo, c.x() + 22, y + 15 * g, 17 * g, BLANCO, w=self.w - 44)
        p.setFont(z.letra(13 * g))
        p.setPen(QColor(GRIS))
        p.drawText(QRectF(c.x() + 22, y + 23 * g, self.w - 44, 44), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap), que)
        p.end()

    _dicho = ("", "")
