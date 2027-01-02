"""La Selección suelta («Modo selección») en la interfaz nueva: la foto que la IA está mirando, en grande, como en la pantalla de proceso.

(1-ene-2027, «mejora la interfaz y sus animaciones») Antes se metía dentro de la pieza la animación de la interfaz antigua (cullview): una foto pequeña, un montón cortado a la izquierda y
mucho negro alrededor. Los datos siguen llegando a `cullview` (qué foto, sus caras, cuántas van, por qué se aparta cada una); aquí solo se cuentan de otra manera:

- mirando: una tras otra, con el visor que busca las caras y las enfoca; mientras la IA carga (o en el Mac, que no manda miniaturas), fotos de esa misma carpeta;
- al acabar: las apartadas salen de una en una con su motivo y caen a su lado; y al final, el evento entero en una hoja: las buenas cogen color y las malas se apagan.

Las fotos se leen y se recortan en un hilo: pintar un cuadro no abre ninguna."""
from __future__ import annotations

import math
import threading

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen

from rawflow import theme as T
from rawflow.ui import isla_motion as mo
from rawflow.ui import isla_piezas as z
from rawflow.ui.isla_piezas import BLANCO, G1, G2, NEGRO, V, Aparte, icono, mezcla, tope, tramo, tx

PIEZA = (400, 40, 800, 700, 96)
FOTO = (748.0, 500.0, 74.0)                       # ancho, alto y esquinas de la foto, a 26 de los bordes de la pieza
CADA = 1.7                                        # s entre una foto y la siguiente
PASA = .62                                        # …de ellos, lo que tarda en irse
REJAS, HUECO = ((6, 4), (4, 3), (3, 2)), 10.0     # la hoja del final: la mayor que se llene
CAE, POSA = .78, .62                              # lo que tarda en caer una apartada, y lo que se queda delante con su motivo
GRIS = z.ESTADOS[2]
APAGADA = (1, .5, .9, 1)


def ritmo(i: int) -> tuple[float, float]:
    """(cuándo sale la apartada i, cuánto se queda): las tres primeras, para leerlas; las demás, seguidas."""
    return (i * 1.25, POSA) if i < 3 else (3.3 + (i - 3) * .46, .22)


class Criba:
    def __init__(self, cv, de_donde=lambda: (), avisa=lambda: None, apartada=lambda _n: None):
        self.cv, self.de_donde, self.avisa = cv, de_donde, avisa        # cullview · las fotos de la carpeta, por si no llegan · «hay algo que pintar»
        self.apartada = apartada                   # (nombre) → dónde quedó esa apartada, para verla entera
        self.px = 1.0
        self._vacia()

    def _vacia(self) -> None:
        self.fase, self.de = "", ("", 0)
        self.act = self.ant = self.sig = None      # la que se ve, la que se va y la que espera (ya recortada)
        self.t_cambio = self.t_ini = -9.0
        self.ultima = ""                           # el nombre de la última que se pidió
        self.ocupado, self.vez = False, getattr(self, "vez", 0) + 1       # (vez: lo que traiga un hilo de otra tanda no vale)
        self.reserva: list = []
        self.van, self.van_antes = z.Rueda(), 0
        # al acabar
        self.malas: list = []                      # [(Cara, motivo)]
        self.hoja: list = []                       # [(Cara, ¿mala?)]
        self.t_fin = self.t_hoja = 0.0             # cuándo empezaron a salir las apartadas, y la hoja
        self.reja = REJAS[0]
        self.listo = False                         # ya está todo leído
        self.n_buenas, self.n_malas, self.parte = V(0.0), z.Rueda(), V(0.0)
        self.rb, self.bote = z.Rueda(), 0.0

    # ------------------------------------------------------------------ los datos
    def _hilo(self, que) -> None:
        vez, self.ocupado = self.vez, True

        def trabaja():
            try:
                que(lambda: vez == self.vez)
            except Exception:  # noqa: BLE001     (una foto que no se deja leer: la siguiente)
                pass
            if vez == self.vez:
                self.ocupado = False
            try:
                self.avisa()
            except RuntimeError:                   # (RawFlow se cerró)
                pass
        threading.Thread(target=trabaja, daemon=True, name="isla-criba").start()

    def _cara(self, nombre: str, caras=(), jpg: bytes = b"") -> z.Cara | None:
        jpg = jpg or self.cv.jpgs.get(nombre)
        im = QImage.fromData(jpg) if jpg else QImage()
        if im.isNull():
            return None
        cs = [(x + w / 2, y + h / 2, w, h) for x, y, w, h in caras]       # (de la esquina, como las da la IA, al centro)
        mayor = max(cs, key=lambda q: q[2], default=None)
        return z.Cara(im, nombre, (mayor[0], mayor[1], mayor[2]) if mayor else None, cs)

    def toca(self, ahora: float) -> bool:
        """Lo mira el reloj lento de la ventana: ¿hay algo nuevo que enseñar?"""
        cv = self.cv
        if cv.phase != self.fase or (cv.label, cv.total) != self.de:
            if cv.phase != "result" or self.fase != "scan":
                self._vacia()
            self.fase, self.de = cv.phase, (cv.label, cv.total)
            if self.fase == "scan":
                self.t_ini = ahora
            elif self.fase == "result":
                self._acaba()
            return True
        if self.fase == "scan":
            self.van.pon(f"{cv.done:,}", ahora)
            cambia, self.van_antes = cv.done != self.van_antes, cv.done
            if not self.ocupado and self.sig is None:
                self._pide(ahora)
            if self.sig is not None and ahora - self.t_cambio >= (CADA if self.act is not None else 0):
                self.ant, self.act, self.sig, self.t_cambio = self.act, self.sig, None, ahora
                return True
            return cambia
        return False

    def _pide(self, ahora: float) -> None:
        cv = self.cv
        nombre, jpg, caras = cv.grande or cv.pending or ("", b"", ())
        if jpg and nombre != self.ultima:
            self.ultima = nombre

            def lee(vale):
                c = self._cara(nombre, caras, jpg)
                if c is not None:
                    c.prepara(FOTO[0], FOTO[1], GRIS, self.px)
                    if vale():
                        self.sig = c
            self._hilo(lee)
        elif not cv.order and ahora - self.t_ini > .5:      # aún no llega ninguna: unas de la carpeta, para no enseñar un hueco
            if not self.reserva:
                def busca(vale):
                    rutas = list(self.de_donde())
                    n = len(rutas)
                    for q in (.42, .12, .68, .27, .85) if n >= 5 else [i / max(1, n) for i in range(n)]:
                        c = z.cara_de(rutas[min(n - 1, int(n * q))], 1000)
                        if c is not None:
                            c.prepara(FOTO[0], FOTO[1], GRIS, self.px)
                            if not vale():
                                return
                            self.reserva.append(c)
                            if self.sig is None and len(self.reserva) == 1:
                                self.sig = c
                    if not self.reserva and vale():
                        self.reserva = [None]
                self._hilo(busca)
            elif len(self.reserva) > 1 and ahora - self.t_cambio > CADA * 2:
                self.reserva.append(self.reserva.pop(0))
                self.sig = self.reserva[0]

    def _acaba(self) -> None:
        cv, px = self.cv, self.px
        orden = [n for n in cv.order if n in cv.jpgs]
        quieta = T.reduce_motion()
        salen = list(cv.parade) or ([] if quieta or orden else list(cv.why)[:12])       # (en el Mac no llegan miniaturas: por sus nombres)

        def de_la_hoja() -> list:
            """[(cómo leerla, ¿mala?)]: repartidas por todo el evento, tantas malas como le tocan."""
            todas = [(n, n in cv.why) for n in orden]
            if not todas:
                ma = [q for n in cv.why if (q := self.apartada(n)) is not None]
                todas = [(q, False) for q in self.de_donde()]
                for i, q in enumerate(ma):         # (entre las buenas, a intervalos)
                    todas.insert(int((i + .5) * (len(todas) + 1) / max(1, len(ma))), (q, True))
            self.reja = next((r for r in REJAS if r[0] * r[1] <= len(todas)), (0, 0))
            k = self.reja[0] * self.reja[1]
            if not k:                              # (menos de seis: la hoja no dice nada; se queda la última foto)
                return []
            ma, bu = [i for i, t in enumerate(todas) if t[1]], [i for i, t in enumerate(todas) if not t[1]]
            m = min(len(ma), max(1 if ma else 0, round(k * len(ma) / max(1, len(todas)))))      # (al azar del reparto, de 5 apartadas salía una)
            m = max(m, k - len(bu))
            return [todas[i] for i in sorted([ma[int((j + .5) * len(ma) / m)] for j in range(m)] + [bu[int((j + .5) * len(bu) / (k - m))] for j in range(k - m)])]

        def lee(vale):
            for n in salen:
                ruta = self.apartada(n)
                c = (z.cara_de(ruta, 1100) if ruta else None) or self._cara(n)
                if c is not None:
                    c.prepara(FOTO[0], FOTO[1], GRIS, px)
                    if not vale():
                        return
                    self.malas.append((c, motivo(cv.why.get(n, ""))))
            elegidas = de_la_hoja()
            a, al = celda(self.reja)
            for n, mala in elegidas:
                c = self._cara(n) if isinstance(n, str) else z.cara_de(n, 420)
                if c is None:
                    continue
                c.prepara(a, al, GRIS, px)
                c.prepara(a, al, APAGADA if mala else z.TAL_CUAL, px)
                if not vale():
                    return
                self.hoja.append((c, mala))
            self.listo = vale()
        if cv.err:
            self.listo = True
        else:
            self._hilo(lee)

    def _tiempos(self, ahora: float) -> None:
        """Las apartadas salen en cuanto hay una leída; la hoja, cuando acaban ellas y está leída entera."""
        cv = self.cv
        if self.fase != "result" or cv.err:
            return
        if not self.t_fin and (self.malas or self.listo):
            self.t_fin = ahora + .25
            self.n_buenas.ir(float(cv.n_good), 1.2, espera=.3, ahora=ahora)
        if self.t_fin and not self.t_hoja and self.listo:
            n = len(self.malas)
            fin = self.t_fin + (ritmo(n - 1)[0] + ritmo(n - 1)[1] + CAE if n else 0) + .15
            if ahora >= fin:
                self.t_hoja = ahora
                self.parte.ir(1.0, 1.0, z.IGUAL, .9, ahora)

    def viva(self, ahora: float) -> bool:
        """¿Hay que pintar otro cuadro?"""
        if self.fase == "scan":
            return T.decorative() and ahora - self.t_cambio < CADA or self.van.vivo(ahora)
        if self.fase != "result" or self.cv.err:
            return False
        return not self.t_hoja or ahora - self.t_hoja < 3.4 or any(q.vivo(ahora) for q in (self.n_buenas, self.parte, self.n_malas, self.rb)) or ahora - self.bote < .8

    def cierra(self) -> None:
        """RawFlow se cierra: que el hilo no lea ninguna más."""
        self.vez += 1
        self.avisa = lambda: None

    def acabada(self, ahora: float) -> bool:
        return self.fase != "result" or bool(self.cv.err) or self.t_hoja > 0 and ahora - self.t_hoja > 3.3

    # ------------------------------------------------------------------ el dibujo
    def pinta(self, p: QPainter, ahora: float, caja, px: float, aviso: str = "") -> None:
        """Dentro de la pieza (`caja`: la pieza, aunque aún esté cambiando de forma)."""
        self.px = px
        self._tiempos(ahora)
        cv = self.cv
        x, y, w, h = caja[0] + 26, caja[1] + 26, caja[2] - 52, caja[3] - 200
        r = FOTO[2]
        forma = z.cont(x, y, w, h, r)
        p.fillPath(forma, QColor("#111113"))
        if self.t_hoja and self.hoja:
            if (q := tope((ahora - self.t_hoja) / .45)) < 1 and not T.reduce_motion():      # (la última foto se deshace debajo: si no, un instante en negro)
                with Aparte(p, 1 - q):
                    self._pinta_foto(p, ahora, forma, (x, y, w, h, r))
            self._pinta_hoja(p, ahora, forma, (x, y, w, h))
        else:
            self._pinta_foto(p, ahora, forma, (x, y, w, h, r))
        if self.fase == "result" and not cv.err:
            s = ahora - self.t_hoja - 1.9 if self.t_hoja else 0.0
            if s > 0 and T.decorative():
                mo.sello(p, x + w / 2, y + h / 2, s)
        self._textos(p, ahora, x + 20, y + h, w - 40, aviso)

    def _pinta_foto(self, p, ahora, forma, caja) -> None:
        x, y, w, h, r = caja
        c = self.act
        if c is None:
            k = .5 + .5 * math.sin((ahora - self.t_ini) * 3.2)
            icono(p, "foto", x + w / 2, y + h / 2, 92, z.color(G2, G1, k), 1.2)
            return
        t = ahora - self.t_cambio
        f = z.IGUAL(tope(t / PASA)) if self.ant is not None and not T.reduce_motion() else 1.0
        s = mezcla(.94, 1.0, f)                    # la que llega estaba detrás, un poco más pequeña
        z.pinta(p, z.cont(x + w * (1 - s) / 2, y + h * (1 - s) / 2, w * s, h * s, r), c.pix(FOTO[0], FOTO[1], GRIS, self.px), x + w * (1 - s) / 2, y + h * (1 - s) / 2, w * s, h * s)
        if f < 1:
            p.fillPath(forma, QColor(0, 0, 0, round(120 * (1 - f))))
            p.save()
            p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
            p.translate(x + w / 2 - w * 1.06 * f, y + h / 2)
            p.rotate(-5 * f)
            z.pinta(p, z.cont(-w / 2, -h / 2, w, h, r), self.ant.pix(FOTO[0], FOTO[1], GRIS, self.px), -w / 2, -h / 2, w, h)
            p.restore()
        elif self.fase == "scan" and T.decorative():
            mo.enfoca(p, forma, caja, c, (t - PASA) / (CADA - PASA - .04))
        if self.fase == "result":                  # (lo de detrás, apagado mientras salen las apartadas; o del todo, si no acabó bien)
            p.fillPath(forma, QColor(0, 0, 0, 150 if self.cv.err else round(60 + 90 * tope((ahora - self.t_fin) / .3)) if self.t_fin else 60))

    def encima(self, p, ahora, caja, a: float) -> None:
        """Cada apartada se pone delante, dice por qué y se va volando a su lado. (Por encima de la pieza y de su gota: dentro se cortaba en el borde.)"""
        if self.fase != "result" or self.cv.err or not self.t_fin or self.t_hoja or a <= .01:
            return
        x, y, w, h, r = caja[0] + 26, caja[1] + 26, caja[2] - 52, caja[3] - 200, FOTO[2]
        caidas = 0
        for i, (c, que) in enumerate(self.malas):
            sale, queda = ritmo(i)
            t = ahora - self.t_fin - sale
            if t <= 0:
                break
            f = z.IGUAL(tope((t - queda) / CAE))
            if f > .86:
                caidas = i + 1
                if f < 1:
                    self.bote = ahora
            if f >= 1:
                continue
            pone = z.REBOTE(tope(t / .34))
            s = mezcla(mezcla(1.04, .84, pone), .12, f)
            p.save()
            p.setOpacity(a * tope(t / .12) * (1 - tope(f * 4 - 3)))
            p.translate(mezcla(x + w / 2, x + w + 133, f * f), y + h / 2 - 90 * math.sin(math.pi * f))
            p.rotate(mezcla(-1.6 if i % 2 else 1.4, 13, f))
            p.scale(s, s)
            fo = z.cont(-w / 2, -h / 2, w, h, r)
            z.pinta(p, fo, c.pix(FOTO[0], FOTO[1], GRIS, self.px), -w / 2, -h / 2, w, h)
            p.fillPath(fo, QColor(0, 0, 0, round(mezcla(30, 150, tope(f * 2.2)))))
            if que:
                self._pastilla(p, que, h / 2 - 58, z.REBOTE(tope((t - .12) / .3)))
            p.restore()
        if caidas:
            self.n_malas.pon(f"{min(caidas, self.cv.n_bad):,}", ahora)

    @staticmethod
    def _pastilla(p, texto: str, cy: float, k: float, px: float = 32.0) -> None:
        if k <= .02:
            return
        w, h = z.ancho(texto, px) + px * 1.5, px * 1.9
        p.save()
        p.translate(0, cy)
        p.scale(mezcla(.6, 1.0, k), mezcla(.6, 1.0, k))
        p.setOpacity(p.opacity() * tope(k))
        p.fillPath(z.cont(-w / 2, -h / 2, w, h, h / 2), QColor(NEGRO))
        tx(p, texto, 0, px * .35, px, al="cen")
        p.restore()

    def _pinta_hoja(self, p, ahora, forma, caja) -> None:
        """El evento entero en pequeño: salen del centro hacia fuera; luego, de izquierda a derecha, las buenas cogen color y las malas se apagan."""
        x, y, w, h = caja
        cols, filas = self.reja
        a, al = celda(self.reja, w, h)
        t = ahora - self.t_hoja if not T.reduce_motion() else 99.0
        p.save()
        p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
        base = p.opacity()
        for i, (c, mala) in enumerate(self.hoja):
            fi, co = divmod(i, cols)
            lejos = math.hypot(co - (cols - 1) / 2, fi - (filas - 1) / 2)
            k = z.REBOTE(tope((t - lejos * .11) / .5))
            if k <= .01:
                continue
            d = z.IGUAL(tope((t - .95 - (co + fi * .35) * .09) / .5))         # su veredicto
            s = mezcla(.5, 1.0, k) * ((1 - .14 * d) if mala else 1 + .05 * math.sin(math.pi * d))
            qx, qy, an, at = x + co * (a + HUECO), y + fi * (al + HUECO), a * s, al * s
            qx, qy = qx + (a - an) / 2, qy + (al - at) / 2
            fo = z.cont(qx, qy, an, at, min(a, al) * .2 * s)
            p.setOpacity(base * tope(k * 1.6))
            z.pinta(p, fo, c.pix(a, al, GRIS, self.px), qx, qy, an, at)
            if d > 0:
                p.setOpacity(base * d)
                z.pinta(p, fo, c.pix(a, al, APAGADA if mala else z.TAL_CUAL, self.px), qx, qy, an, at)
                if mala:
                    p.fillPath(fo, QColor(0, 0, 0, 150))
                    p.setPen(QPen(QColor(255, 255, 255, 200), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    g, m = 9 * d, QPointF(qx + an / 2, qy + at / 2)
                    p.drawLine(m + QPointF(-g, -g), m + QPointF(g, g))
                    p.drawLine(m + QPointF(g, -g), m + QPointF(-g, g))
        p.restore()

    def _textos(self, p, ahora, x, y, w, aviso) -> None:
        cv = self.cv
        fin = self.fase == "result"
        total = f"{cv.total:,}"
        if fin and not cv.err:
            tx(p, self.de[0], x, y + 66, 40, w=w - z.ancho(total, 40) - 90)
            a = tx(p, "fotos", x + w, y + 66, 22, G1, al="der")
            tx(p, total, x + w - a - 10, y + 66, 40, al="der")
        else:
            a = tx(p, f" / {total}", x + w, y + 66, 40, "#6E6E76", al="der")
            self.van.pon(f"{cv.done:,}", ahora)
            a += self.van.pinta(p, x + w - a, y + 66, 40, al="der")
            tx(p, "Selección" if not cv.err else "Parada", x, y + 66, 40, w=w - a - 24)
        # la barra: lo mirado; y al final, qué parte se queda y qué parte no
        v = 1.0 if fin and not cv.err else cv.done / cv.total if cv.total else 0.0
        k = self.parte.en(ahora)
        z.barra(p, x, y + 92, w, 6, G2)
        if k > 0 and cv.n_good + cv.n_bad > 0:
            b = tope(cv.n_good / (cv.n_good + cv.n_bad), .02, .98)
            p.fillRect(QRectF(x - 1, y + 90, w + 2, 10), QColor(NEGRO))
            corte, g = mezcla(1.0, b, k) * w, 7 * k
            z.barra(p, x, y + 92, max(6.0, corte - g / 2), 6, BLANCO)
            z.barra(p, x + corte + g / 2, y + 92, w - corte - g / 2, 6, G1)
        elif v > 0:
            z.barra(p, x, y + 92, max(6.0, w * v), 6, BLANCO)
        if fin and not cv.err:                     # (cuántas de cada, en sus gotas: aquí, dónde están)
            with Aparte(p, tramo(ahora, self.t_hoja + 1.4, .5) if self.t_hoja else 0.0):
                tx(p, "Las apartadas, en «Descartadas»" if cv.n_bad else "Ninguna que apartar", x, y + 130, 22, G1)
            return
        izq, der = (aviso, "") if cv.err else (self.de[0], self._falta(ahora))
        a = tx(p, der, x + w, y + 130, 22, G1, al="der") if der else 0
        tx(p, izq, x, y + 130, 22, T.WARN if cv.err else G1, w=w - a - 20)

    def _falta(self, ahora: float) -> str:
        """Lo que queda, al ritmo que lleva (cuando ya hay con qué saberlo)."""
        cv, va = self.cv, ahora - self.t_ini
        if cv.done < 12 or va < 6 or not cv.total:
            return ""
        s = va / cv.done * (cv.total - cv.done)
        return z.reloj(s) if s >= 60 else "menos de 1 min" if s > 1 else ""

    def lados(self, p: QPainter, ahora: float, caja, a: float) -> None:
        """Las gotas: a la derecha, las apartadas; a la izquierda, las que se quedan. Salen de la pieza cuando empiezan a repartirse."""
        cv = self.cv
        if self.fase != "result" or cv.err or not self.t_fin or a <= .01:
            return
        x, y, w = caja[0], caja[1], caja[2]
        cy = y + 26 + FOTO[1] / 2
        if self.t_hoja:
            self.n_malas.pon(f"{cv.n_bad:,}", ahora)
        self.rb.pon(f"{round(self.n_buenas.en(ahora)):,}", ahora, sin=self.n_buenas.vivo(ahora))
        b = math.exp(-max(0.0, ahora - self.bote) * 9) if ahora - self.bote < .8 else 0.0
        for lado, rueda, n, que, hay, bo in ((1, self.n_malas, cv.n_bad, "apartada", bool(cv.n_bad), b), (-1, self.rb, cv.n_good, "buena", True, 0.0)):
            k = tramo(ahora, self.t_fin + (.15 if lado < 0 else 0), .7, z.REBOTE) if hay else 0.0
            if k <= .01:
                continue
            an, al = 178 * (1 + .1 * bo), 104 * (1 + .12 * bo)
            cx = (x + w + 107 if lado > 0 else x - 107) - lado * 150 * (1 - k)
            with Aparte(p, min(1.0, k * 2) * a):
                if k < .8:                         # aún pegada a la pieza: el cuello
                    u, borde = 1 - k / .8, x + w - 10 if lado > 0 else x + 10
                    c = QPainterPath()
                    c.moveTo(borde, cy - 50 * u - 14)
                    c.quadTo(borde + lado * 30, cy - 12, cx, cy - 32)
                    c.lineTo(cx, cy + 32)
                    c.quadTo(borde + lado * 30, cy + 12, borde, cy + 50 * u + 14)
                    p.fillPath(c, QColor(NEGRO))
                z.pieza(p, cx - an / 2, cy - al / 2, an, al, al / 2, .4)
                if not rueda.txt:
                    rueda.pon("0", ahora)
                rueda.pinta(p, cx, cy + 6, 38, BLANCO if lado < 0 else "#C9C9CF", al="cen")
                tx(p, que + ("" if n == 1 else "s"), cx, cy + 31, 18, G1, al="cen")


def celda(reja: tuple, w: float = FOTO[0], h: float = FOTO[1]) -> tuple[float, float]:
    cols, filas = max(1, reja[0]), max(1, reja[1])
    return (w - HUECO * (cols - 1)) / cols, (h - HUECO * (filas - 1)) / filas


def motivo(m: str) -> str:
    from rawflow.ui.isla_proceso import motivo_corto
    return motivo_corto(m)

