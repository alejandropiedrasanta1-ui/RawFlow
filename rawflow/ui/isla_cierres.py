"""Cómo acaba cada cosa (31-dic-2026, «más animaciones, más procesos terminados de animaciones»). Los motions de mientras trabaja están en
isla_motion; aquí, los de cuando termina: cada paso remata a su manera (las fotos caen en una, el diafragma se cierra, el visor atrapa la foto,
saltan estrellas, pasa el brillo, sale el sol, la cuenta del cine, los marcos se aprietan), de ahí nace su ✓ y el ✓ vuela a su tramo de la barra.
Y lo que antes acababa sin decir nada: ordenar las fotos, en qué se fue la noche, un programa instalado, un evento a la cola.

Como los de isla_motion: cada función pinta un momento y no guarda nada; cuándo toca lo dicen isla e isla_proceso.
"""
from __future__ import annotations

import functools
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient

from rawflow.ui import isla_piezas as z
from rawflow.ui.isla_motion import chispa, entre, disco, pluma, sello, visor
from rawflow.ui.isla_piezas import BLANCO, G1, NEGRO, mezcla, tope

NACE, VUELA, LLEGA = .3, 1.05, 1.5                             # (en segundos) sale el ✓, se va hacia la barra, llega a su tramo
CIERRE = 1.95                                                  # …y todo ha acabado
ESPERA = 4.4                                                   # lo que dura el «pon la memoria» del inicio vacío
MUEVE, MUEVE_CADA = .5, .78                                    # al ordenar: lo que tarda una foto en correrse, y cada cuánto va otra
VUELO = .85                                                    # lo que tarda un evento en llegar a la cola


# ------------------------------------------------------------------ el remate de cada paso, de 0 a ~0,9 s, alrededor de (cx, cy)
def _caen_en_una(p, forma, caja, cx, cy, s) -> None:
    """Mover: las fotos llegan de todas partes y se juntan en una."""
    w, h = caja[2], caja[3]
    for i in range(14):
        k = z.IGUAL(tope((s - .016 * (i * 5 % 14)) / .46))
        if not 0 < k < 1:
            continue
        an, lejos = math.radians(360 / 14 * i + 46 * k), 1 - k
        t = mezcla(1.25, .4, k)
        p.save()
        p.setOpacity(p.opacity() * tope(k * 6))
        p.translate(cx + math.cos(an) * w * .6 * lejos, cy + math.sin(an) * h * .7 * lejos)
        p.rotate((i % 5 - 2) * 11 * lejos)
        p.scale(t, t)
        _fotito(p, 74, 52)
        p.restore()


def _fotito(p, w: float, h: float, papel: str = BLANCO, tinta: str = NEGRO) -> None:
    """Una foto dibujada, centrada en (0, 0)."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(papel))
    p.drawRoundedRect(QRectF(-w / 2, -h / 2, w, h), h * .22, h * .22)
    p.setPen(pluma(1, h * .075, tinta))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPolyline([QPointF(w * a, h * b) for a, b in ((-.32, .26), (-.1, -.06), (.05, .14), (.17, -.02), (.34, .26))])
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(tinta))
    p.drawEllipse(QPointF(w * .2, -h * .2), h * .07, h * .07)


def _diafragma(p, forma, caja, cx, cy, s) -> None:
    """DxO: el objetivo se cierra hasta el tamaño del ✓ y se vuelve a abrir."""
    c = entre(s, 0, .34) * (1 - entre(s, .5, .9))
    if c <= .004:
        return
    n, lejos = 8, math.hypot(caja[2], caja[3]) / 2 * 1.12
    ra, giro = mezcla(lejos, 82.0, c), math.radians(100 * c)
    pts = [QPointF(cx + ra * math.cos(giro + math.tau * i / n), cy + ra * math.sin(giro + math.tau * i / n)) for i in range(n)]
    hojas = QPainterPath()
    hojas.addRect(QRectF(*caja[:4]))
    hojas.addPolygon(QPolygonF([*pts, pts[0]]))                # (el hueco: con par e impar, lo de dentro queda libre)
    p.fillPath(hojas, QColor("#0A0A0C"))
    p.setPen(pluma(.9, 3, "#3C3C43"))
    for i in range(n):                                         # el filo de cada hoja, que sigue por fuera del hueco
        a, b = pts[i - 1], pts[i]
        d = math.hypot(b.x() - a.x(), b.y() - a.y()) or 1.0
        p.drawLine(a, QPointF(b.x() + (b.x() - a.x()) / d * lejos * 2, b.y() + (b.y() - a.y()) / d * lejos * 2))


def _atrapa(p, forma, caja, cx, cy, s) -> None:
    """Selección: el visor se cierra sobre la foto y la deja elegida."""
    x, y, w, h, _r = caja
    a = tope(s / .1) * (1 - entre(s, .5, .8))
    if a <= .01:
        return
    k = z.REBOTE(tope(s / .5))
    ww, hh = max(150.0, mezcla(w - 60, 188, k)), max(150.0, mezcla(h - 60, 188, k))
    p.fillPath(forma, QColor(0, 0, 0, round(96 * a * tope(k))))
    visor(p, QRectF(cx - ww / 2, cy - hh / 2, ww, hh), a, 6)
    b = entre(s, .26, .32) * (1 - entre(s, .32, .6))           # atrapada: el destello del disparo
    if b > 0:
        p.fillPath(forma, QColor(255, 255, 255, round(120 * b)))


def _estrellas(p, forma, caja, cx, cy, s) -> None:
    """Imagen: la varita: un aro que se abre y las estrellas saltando."""
    w, h = caja[2], caja[3]
    v = tope(s / .7)
    if 0 < v < 1:
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(pluma(.75 * (1 - v), mezcla(12, 1.5, v)))
        q = mezcla(18, math.hypot(w, h) / 2, z.SUAVE(v))
        p.drawEllipse(QPointF(cx, cy), q, q)
    for i in range(18):
        v = tope((s - .05 - .011 * (i * 7 % 18)) / (.6 + .02 * (i % 4)))
        if not 0 < v < 1:
            continue
        an, d = math.radians(20 * i + 9 * (i % 3)), mezcla(50, w * (.44, .27, .36)[i % 3], z.SUAVE(v))
        chispa(p, cx + math.cos(an) * d, cy + math.sin(an) * d * .74, (26, 15, 20)[i % 3] * math.sin(math.pi * v), math.sin(math.pi * v) * 1.2, 150 * v)


def _brillo(p, forma, caja, cx, cy, s) -> None:
    """Retouch4me: el brillo de algo recién pulido, en diagonal, y tres chispas por donde pasa."""
    x, y, w, h, _r = caja
    p.save()
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
    for ini, an, fuerza in ((0.0, .15, 170), (.07, .04, 255), (.17, .02, 150)):
        v = tope((s - ini) / .62)
        if not 0 < v < 1:
            continue
        m = x - w * .3 + z.IGUAL(v) * (w * 1.6 + h * .5)
        g = QLinearGradient(m - an * w, y, m + an * w, y + 2 * an * w * .55)
        for t, q in ((0, 0), (.5, round(fuerza * math.sin(math.pi * v))), (1, 0)):
            g.setColorAt(t, QColor(255, 255, 255, q))
        p.fillRect(QRectF(x, y, w, h), g)
    p.restore()
    for ax, ay, t0 in ((.2, .7, .1), (.36, .26, .16), (.72, .72, .32), (.82, .24, .38)):
        v = tope((s - t0) / .42)
        chispa(p, x + w * ax, y + h * ay, 30 * math.sin(math.pi * v), math.sin(math.pi * v), 70 * v)


def _amanece(p, forma, caja, cx, cy, s) -> None:
    """Luminar: sale el sol por detrás del ✓."""
    a = entre(s, 0, .24) * (1 - entre(s, .62, 1.0))
    if a <= .01:
        return
    lejos = math.hypot(caja[2], caja[3]) / 2 * mezcla(.35, 1.1, z.SUAVE(tope(s / .6)))
    c = QPainterPath()
    for i in range(16):
        an, media = math.tau * i / 16 + .42 * s, .085 if i % 2 else .05
        c.moveTo(cx, cy)
        c.lineTo(cx + lejos * math.cos(an - media), cy + lejos * math.sin(an - media))
        c.lineTo(cx + lejos * math.cos(an + media), cy + lejos * math.sin(an + media))
        c.closeSubpath()
    p.save()
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
    for camino, radio, fuerza in ((c, lejos, 215), (forma, lejos * .62, 150)):
        g = QRadialGradient(QPointF(cx, cy), max(1.0, radio))
        for t, q in ((0, 1.0), (.35, .55), (1, 0.0)):
            g.setColorAt(t, QColor(255, 247, 232, round(fuerza * a * q)))
        p.fillPath(camino, g)
    p.restore()


def _cuenta_de_cine(p, forma, caja, cx, cy, s) -> None:
    """CineSlide: la cuenta de las películas: la aguja da su vuelta y, al llegar, empieza."""
    x, y, w, h, _r = caja
    a = tope(s / .08) * (1 - entre(s, .5, .74))
    if a <= .01:
        return
    k, lejos = tope(s / .46), math.hypot(w, h)
    p.fillPath(forma, QColor(0, 0, 0, round(70 * a)))
    q = QPainterPath(QPointF(cx, cy))
    q.arcTo(QRectF(cx - lejos, cy - lejos, 2 * lejos, 2 * lejos), 90, -360 * k)
    q.closeSubpath()
    p.fillPath(q, QColor(0, 0, 0, round(110 * a)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(pluma(.5 * a, 2.5))
    p.drawLine(QPointF(x, cy), QPointF(x + w, cy))
    p.drawLine(QPointF(cx, y), QPointF(cx, y + h))
    p.setPen(pluma(.95 * a, 5))
    for ra in (h * .33, h * .4):
        p.drawEllipse(QPointF(cx, cy), ra, ra)
    an = math.radians(90 - 360 * k)
    p.drawLine(QPointF(cx, cy), QPointF(cx + lejos * math.cos(an), cy - lejos * math.sin(an)))


def _se_aprieta(p, forma, caja, cx, cy, s) -> None:
    """JPEGmini: los marcos de la foto se aprietan, uno tras otro, hasta caber en el ✓."""
    w, h = caja[2], caja[3]
    p.setBrush(Qt.BrushStyle.NoBrush)
    for j in range(5):
        v = tope((s - .055 * j) / .44)
        if not 0 < v < 1:
            continue
        k = z.IGUAL(v)
        ww, hh = mezcla(w - 14, 132, k), mezcla(h - 14, 132, k)
        p.setPen(pluma(.95 * math.sin(math.pi * tope(v * .82 + .1)), mezcla(3, 7, k)))
        p.drawPath(z.cont(cx - ww / 2, cy - hh / 2, ww, hh, mezcla(68, 66, k)))


REMATES = (_caen_en_una, _diafragma, _atrapa, _estrellas, _brillo, _amanece, _cuenta_de_cine, _se_aprieta)


def cierra(p: QPainter, forma: QPainterPath, caja, paso: int, s: float, tramo_en: tuple | None = None) -> None:
    """El final del paso `paso`, hace `s` segundos: su remate, su ✓ y (con `tramo_en`) el ✓ volando hasta ese punto de la barra."""
    if not 0 < s < CIERRE:
        return
    cx, cy = caja[0] + caja[2] / 2, caja[1] + caja[3] / 2
    p.save()
    p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
    REMATES[int(tope(paso, 0, 7))](p, forma, caja, cx, cy, s)
    p.restore()
    if tramo_en is None:
        return sello(p, cx, cy, s - NACE)
    if s < VUELA:
        return sello(p, cx, cy, s - NACE, queda=True)
    dx, dy = tramo_en
    if s < LLEGA:                                              # coge un poco de impulso hacia arriba y cae en su sitio
        v = tope((s - VUELA) / (LLEGA - VUELA))
        k = v * v * (3 - 2 * v)
        p.save()
        p.setOpacity(p.opacity() * (1 - tope((v - .86) / .14)))
        disco(p, mezcla(cx, dx, k), mezcla(cy, dy, k * k) - 74 * math.sin(math.pi * v) * (1 - v), 58 * mezcla(1.0, .1, k))
        p.restore()
        return
    v = tope((s - LLEGA) / (CIERRE - LLEGA))
    p.save()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(pluma(.9 * (1 - v), mezcla(4, 1, v)))
    q = mezcla(4, 26, z.SUAVE(v))
    p.drawEllipse(QPointF(dx, dy), q, q)
    p.restore()


def se_hincha(s: float) -> float:
    """Cuánto engorda el tramo de la barra al recibir su ✓ (0..1)."""
    t = s - LLEGA
    return math.sin(math.pi * t / .4) if 0 < t < .4 else 0.0


# ------------------------------------------------------------------ «Terminando»: las fotos se van poniendo en orden
def mesa(n: int) -> int:
    """De cuántas columnas es la mesa con `n` fotos: siempre falta una, que es el hueco por el que se mueven. 0: con tan pocas, no."""
    return 3 if n >= 8 else 2 if n >= 3 else 0


@functools.lru_cache(maxsize=256)
def _puestas(cols: int, m: int) -> tuple:
    """→ (qué foto hay en cada sitio tras `m` movimientos, con -1 en el hueco; la que se acaba de mover y de dónde venía)."""
    if m <= 0:
        return tuple([*range(cols * cols - 1), -1]), -1, cols * cols - 1
    antes, movida, venia = _puestas(cols, m - 1)
    hueco = antes.index(-1)
    f, c = divmod(hueco, cols)
    al_lado = [ff * cols + cc for ff, cc in ((f - 1, c), (f, c + 1), (f + 1, c), (f, c - 1)) if 0 <= ff < cols and 0 <= cc < cols]
    otras = [q for q in al_lado if antes[q] != movida] or al_lado       # (la que acaba de moverse, no vuelve)
    va = otras[(m * 7 + hueco) % len(otras)]
    ls = list(antes)
    ls[hueco], ls[va] = ls[va], -1
    return tuple(ls), antes[va], va


def ordena_vivo(t: float) -> bool:
    """¿Se está moviendo algo en ese momento? (entre una y otra, quieta: esto puede durar un rato)"""
    return 0 <= t < 1.3 or t >= 1.3 and (t - 1.3) % MUEVE_CADA < MUEVE + .05


def ordena(p: QPainter, forma: QPainterPath, caja, t: float, fotos, px: float, sale: float = 1.0) -> bool:
    """La foto grande se hace pequeña y ocupa su sitio entre las demás; luego se van corriendo, una a una, al hueco. `fotos`: (Cara, estado); la
    primera es la que se estaba viendo. → False si son pocas (y no pinta nada)."""
    cols = mesa(len(fotos))
    if not cols:
        return False
    x, y, w, h, _r = caja
    g = 12.0
    a, al = (w - g * (cols - 1)) / cols, (h - g * (cols - 1)) / cols
    m = max(0, int((t - 1.3) // MUEVE_CADA) + 1) if t >= 1.3 else 0
    # (tras muchos minutos no hace falta la cuenta entera: vuelve a empezar desde una de las primeras)
    en, movida, venia = _puestas(cols, m % 240)
    f = z.IGUAL(tope(((t - 1.3) % MUEVE_CADA) / MUEVE)) if m else 1.0
    p.save()
    p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
    p.fillPath(forma, QColor("#0E0E10"))
    base = p.opacity()
    k0 = z.IGUAL(tope(t / .8))
    for sitio, n in sorted(enumerate(en), key=lambda q: (q[1] == 0 and k0 < 1, q[1] == movida)):
        if n < 0:
            continue
        c, e = fotos[n]
        fi, co = divmod(sitio, cols)
        qx, qy = x + co * (a + g), y + fi * (al + g)
        if n == movida and f < 1:
            fi, co = divmod(venia, cols)
            qx, qy = mezcla(x + co * (a + g), qx, f), mezcla(y + fi * (al + g), qy, f)
        if n == 0 and k0 < 1:                                  # la grande, encogiéndose hasta su sitio
            z.pinta(p, z.cont(mezcla(x, qx, k0), mezcla(y, qy, k0), mezcla(w, a, k0), mezcla(h, al, k0), mezcla(74, 26, k0)),
                    c.pix(w, h, e, px), mezcla(x, qx, k0), mezcla(y, qy, k0), mezcla(w, a, k0), mezcla(h, al, k0))
            continue
        k = z.REBOTE(tope((t - .28 - .055 * n) / .5)) if n else 1.0
        if k <= .01:
            continue
        s = mezcla(.5, 1.0, k)
        p.setOpacity(base * tope(k * 1.6))
        z.pinta(p, z.cont(qx + a * (1 - s) / 2, qy + al * (1 - s) / 2, a * s, al * s, 26), c.pix(a, al, e, px), qx + a * (1 - s) / 2, qy + al * (1 - s) / 2, a * s, al * s)
        p.setOpacity(base)
    p.restore()
    return True


# ------------------------------------------------------------------ al terminar: en qué se fue la noche
def anchos(duras, w: float, hueco: float = 8.0, menos: float = 9.0) -> list[float]:
    """Lo que mide cada tramo: según lo que tardó, y ninguno tan fino que no se vea."""
    n = len(duras)
    libre = w - hueco * (n - 1)
    if sum(duras) <= 0:
        return [libre / n] * n
    todo = sum(duras)
    ws = [max(menos, libre * d / todo) for d in duras]
    sobra = sum(ws) - libre
    gordos = sum(q for q in ws if q > menos) or 1.0
    return [q - sobra * q / gordos if q > menos else q for q in ws]


def reparto(p: QPainter, x: float, y: float, w: float, duras, s: float) -> None:
    """Los ocho tramos de la barra, iguales, se estiran hasta lo que tardó cada paso de verdad; en los que caben, su icono y su tiempo. `duras`:
    [(paso, segundos)]."""
    if s <= 0 or len(duras) < 2:
        return
    n, hueco = len(duras), 8.0
    ws, igual = anchos([d for _i, d in duras], w, hueco), (w - hueco * (n - 1)) / n
    mayor = max(range(n), key=lambda j: duras[j][1])
    X = x
    for j, (i, seg) in enumerate(duras):
        a = mezcla(igual, ws[j], z.IGUAL(tope((s - .25) / .8)))
        k = z.REBOTE(tope((s - .03 * j) / .4))
        gr = 7 * k
        z.barra(p, X, y - gr / 2, a, gr, NEGRO if j == mayor else "#A3A3AC")
        sale = z.SUAVE(tope((s - .95 - .05 * j) / .4))
        if sale > 0 and ws[j] >= 40:
            cabe = ws[j] >= z.ancho(z.reloj(seg), 19) + 44 and seg >= 30
            with z.Aparte(p, sale):
                col = NEGRO if j == mayor else z.TINTA_2
                if cabe:
                    an = z.ancho(z.reloj(seg), 19) + 30
                    z.icono(p, z.PASO_IC[i], X + a / 2 - an / 2 + 11, y + 28 - 8 * (1 - sale), 23, col, 1.7, sale)
                    z.tx(p, z.reloj(seg), X + a / 2 - an / 2 + 30, y + 35 - 8 * (1 - sale), 19, col)
                else:
                    z.icono(p, z.PASO_IC[i], X + a / 2, y + 28 - 8 * (1 - sale), 23, col, 1.7, sale)
        X += a + hueco


# ------------------------------------------------------------------ si se para: hasta dónde llegó
def hasta_aqui(p: QPainter, x: float, y: float, ra: float, hechos: int, s: float, col) -> None:
    """Un aro de ocho tramos alrededor del icono: los hechos se llenan uno a uno y el que falló se queda en rojo, latiendo dos veces."""
    p.save()
    p.setBrush(Qt.BrushStyle.NoBrush)
    q = QRectF(x - ra, y - ra, 2 * ra, 2 * ra)
    for i in range(8):
        a0 = 90 - i * 45 - 5
        p.setPen(pluma(1, 5, "#2C2C31"))
        p.drawArc(q, round(a0 * 16), -35 * 16)
        k = z.SUAVE(tope((s - .06 * i) / .22))
        if k > 0 and i <= hechos:
            late = .55 + .45 * abs(math.cos(math.pi * (s - .06 * i) * 1.4)) if i == hechos and s < .06 * i + 1.43 else 1.0
            p.setPen(pluma(late, 5 if i < hechos else 6.5, BLANCO if i < hechos else QColor(col).name()))
            p.drawArc(q, round(a0 * 16), -round(35 * 16 * k))
    p.restore()


# ------------------------------------------------------------------ el inicio vacío: la memoria entra y salen sus fotos
def espera(p: QPainter, cx: float, arriba: float, t: float) -> None:
    """`arriba`: el borde de arriba de la pieza (se pinta antes que ella: lo que entra, desaparece detrás)."""
    if not 0 < t < ESPERA:
        return
    baja, mete = z.SUAVE(tope(t / .6)), z.IGUAL(tope((t - .85) / .3))
    if mete < 1:                                               # la memoria llega desde arriba, espera un momento y entra
        p.save()
        p.setClipRect(QRectF(cx - 300, arriba - 500, 600, 546), Qt.ClipOperation.IntersectClip)      # (por debajo de la pieza no asoma)
        p.setOpacity(p.opacity() * tope(t / .25))
        p.translate(cx, mezcla(mezcla(arriba - 330, arriba - 108, baja) - 14 * math.sin(math.pi * tope((t - .55) / .3)), arriba + 84, mete))
        p.scale(.92, .92)
        _memoria(p)
        p.restore()
    for i, an in enumerate((-62, -32, 0, 32, 62)):             # y salen sus fotos, en abanico; luego vuelven, una a una
        ida = z.REBOTE(tope((t - 1.12 - .05 * abs(i - 2)) / .62))
        vuelta = z.IGUAL(tope((t - 2.95 - .13 * i) / .42))
        k = ida * (1 - vuelta)
        if t < 1.12 or vuelta >= 1:
            continue
        flota = 5 * math.sin(2.3 * t + i * 1.3) * tope((t - 1.7) / .4) * (1 - vuelta)
        ra = math.radians(an)
        p.save()
        p.setOpacity(p.opacity() * tope(ida * 5))
        p.translate(cx + math.sin(ra) * 262 * k, arriba + 44 - (46 + 196 * math.cos(ra * .72)) * k + flota)
        p.rotate(an * .34 * k)
        s = mezcla(.42, 1.0, k)
        p.scale(s, s)
        for g, al in ((9, 9), (5, 14), (2, 20)):
            p.fillPath(z.cont(-66 - g, -46 - g + 9, 132 + 2 * g, 92 + 2 * g, 20 + g), QColor(20, 20, 30, al))
        _fotito(p, 132, 92, "#FFFFFF" if i != 2 else NEGRO, "#B9B9C2" if i != 2 else BLANCO)
        p.restore()


def traga(t: float) -> float:
    """Lo que se abre la pieza al entrarle algo (la memoria, y luego cada foto): 0..1."""
    v = sum(math.exp(-9 * (t - g)) * math.sin(math.pi * tope((t - g) / .26)) * f for g, f in ((1.06, 1.6), *((3.3 + .13 * i, .8) for i in range(5))) if t > g)
    return tope(v)


def _memoria(p: QPainter) -> None:
    """Una tarjeta de memoria, centrada en (0, 0): 104 × 136."""
    c = QPainterPath(QPointF(-52, 58))
    c.lineTo(-52, -56)
    c.quadTo(-52, -68, -40, -68)
    c.lineTo(20, -68)
    c.quadTo(26, -68, 30, -64)
    c.lineTo(48, -46)
    c.quadTo(52, -42, 52, -36)
    c.lineTo(52, 58)
    c.quadTo(52, 68, 42, 68)
    c.lineTo(-42, 68)
    c.quadTo(-52, 68, -52, 58)
    p.fillPath(c, QColor(NEGRO))
    p.setPen(pluma(1, 6, BLANCO))
    for i in range(4):
        p.drawLine(QPointF(-32 + i * 18, -50), QPointF(-32 + i * 18, -32))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#1D1D20"))
    p.drawRoundedRect(QRectF(-36, -12, 72, 62), 12, 12)
    z.icono(p, "marca", 0, 19, 50, BLANCO, 2.2)


# ------------------------------------------------------------------ un programa instalado, y un evento a la cola
def instalado(p: QPainter, x: float, y: float, ra: float, s: float) -> None:
    """El aro que giraba se cierra, y sale su ✓."""
    if not 0 < s < 1.7:
        return
    k = z.IGUAL(tope(s / .4))
    p.save()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, round(255 * (1 - entre(s, .5, .8)))), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawArc(QRectF(x - ra, y - ra, 2 * ra, 2 * ra), 90 * 16, -round(16 * mezcla(100, 360, k)))
    p.restore()
    sello(p, x, y, s - .34, ra * .82)
    for i in range(6):
        v = tope((s - .46 - .02 * i) / .5)
        an = math.radians(60 * i + 15)
        chispa(p, x + math.cos(an) * ra * mezcla(.9, 1.55, v), y + math.sin(an) * ra * mezcla(.9, 1.55, v), 12 * math.sin(math.pi * v), math.sin(math.pi * v), 90 * v)


def bajando(p: QPainter, x: float, y: float, ra: float, f: float, t: float) -> None:
    """Un programa que se baja: el aro se llena con lo que lleva (y dentro corre una luz: sigue vivo); si no se sabe cuánto, un trozo que da vueltas."""
    p.save()
    p.setBrush(Qt.BrushStyle.NoBrush)
    q = QRectF(x - ra, y - ra, 2 * ra, 2 * ra)
    if f <= .004 or f >= .999:
        p.setPen(pluma(1, 5))
        p.drawArc(q, int(-t * 260 % 360 * 16), 100 * 16)
    else:
        p.setPen(pluma(1, 5, "#3A3A3F"))
        p.drawEllipse(q)
        p.setPen(pluma(1, 5))
        p.drawArc(q, 90 * 16, -round(360 * 16 * f))
        an = math.radians(90 - 360 * f * (t * .6 % 1))         # la luz va del principio a la punta, una y otra vez
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 150))
        p.drawEllipse(QPointF(x + ra * math.cos(an), y - ra * math.sin(an)), 1.7, 1.7)
    p.restore()


def a_la_cola(p: QPainter, desde, hasta, s: float, foto=None) -> None:
    """La foto del evento se encoge y salta a la cola, en la barra de abajo. `foto(w, h)`: cómo se ve (None: una dibujada)."""
    v = tope(s / VUELO)
    if not 0 < v < 1:
        return
    x, y, w, h = desde
    k = z.IGUAL(v)
    t = mezcla(1.0, .055, z.SUAVE(tope(v * 1.25)))
    cx, cy = mezcla(x + w / 2, hasta[0], k), mezcla(y + h / 2, hasta[1], k * k) - 120 * math.sin(math.pi * v) * (1 - v * .6)
    p.save()
    p.setOpacity(p.opacity() * tope(v * 9) * (1 - tope((v - .9) / .1)))
    p.translate(cx, cy)
    p.rotate(-9 * math.sin(math.pi * v))
    p.scale(t, t)
    forma = z.cont(-w / 2, -h / 2, w, h, mezcla(48, 130, k))
    if foto is not None:
        z.pinta(p, forma, foto, -w / 2, -h / 2, w, h)
    else:
        p.fillPath(forma, QColor(NEGRO))
        z.icono(p, "foto", 0, 0, h * .5, G1)
    p.restore()


def llega_a_la_cola(s: float) -> float:
    """El numerito de la cola, al recibirlo (1 = como siempre)."""
    t = s - VUELO * .9
    return 1 + .7 * math.exp(-5 * t) * abs(math.sin(math.tau * 1.4 * t)) if 0 < t < .9 else 1.0
