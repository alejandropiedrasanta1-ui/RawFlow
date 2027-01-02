"""La pantalla de proceso de la interfaz nueva (25-dic-2026, «me gusta la 1 y la 8, combínalas» → «Constrúyela»).

La pieza negra abraza la foto y el botón se estira hasta ser el avance. La foto ES el paso: lo que ya va hecho se ve a un lado
de la línea y lo que falta, al otro; en cuanto el evento tiene fotos terminadas, son esas las que salen. En la Selección pasan
una tras otra y las malas caen en una gota, a la derecha. Entra en gris y acaba en color, con más fotos a los lados.

Todo lo que sabe (cuentas, tiempos, avisos, problemas, la última foto terminada, el final) es de RunScreen, la de siempre: de aquí
son solo el dibujo y cuándo se repinta. Quieta no gasta: se repinta cuando algo cambia o se mueve.
"""
from __future__ import annotations

import math
import os
import re
import sys
import threading
import time

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

from rawflow import theme as T
from rawflow.runscreen import THUMB_EVERY, RunScreen, _decode_thumb
from rawflow.ui import isla_cierres as ci
from rawflow.ui import isla_motion as mo
from rawflow.ui import isla_piezas as z
from rawflow.ui.isla import CASA, FORMAS, LADOS
from rawflow.ui.isla_piezas import ALTO, ANCHO, BLANCO, G1, G2, G3, NEGRO, V, Aparte, icono, mezcla, tope, tramo, tx

PIEZA = (370, 56, 860, 776, 100)                  # abrazando la foto
FOTO = (398, 84, 804, 536, 74)
CAIDA = (420, 300, 760, 236, 92)                  # si se para: qué pasó
CAIDA_FOTO = (360, 552, 880, 196, 92)             # …y con foto, debajo de ella: luego el inicio la enseña ahí mismo
AVANCE = (418, 722, 764, 6)
BOTON = (988, 606, 232, 84)
GRANO, GRANO_COPIA = .55, .2                       # el ruido: antes de DxO, mucho; al copiar, poco (con el mismo, 26-dic-2026, no se reconocía la foto)
CALMA = 5.0                                        # s entre foto y foto en la Selección cuando la cuenta ya no se mueve
SALTO, LLEGA = 1.6, 1.05                          # s entre foto y foto: en la Selección, y al copiar la memoria
BRILLO = 3.4                                      # cada cuánto recorre una luz el tramo en marcha (señal de vida en un paso de horas)
POSA = .8                                          # lo que se queda delante una apartada, con su motivo, antes de caer
CAE, CAE_CADA = POSA + .85, 1.0                           # lo que tarda en caer una apartada, y cada cuánto sale la siguiente


def segundos(t: str) -> float:
    """«1 h 05 min», «9 min», «6:20» o «34 s», en segundos (0 = no lo dice)."""
    t = str(t or "")
    if m := re.search(r"(\d+):(\d\d)(?!\d)", t):
        return int(m[1]) * 60.0 + int(m[2])
    return sum(int(m[1]) * u for u, x in ((3600.0, "h"), (60.0, "min"), (1.0, "s")) if (m := re.search(rf"(\d+)\s*{x}\b", t)))


CORTO = ((r"^Moviendo\b.*", "Copiando la memoria"), (r"^DxO procesando\b.*? con (\S.*)", r"Revelando con «\1»"), (r"^Selección IA: separando\b.*", "Buscando las malas"),
         (r"^Imagen AI:? creando\b.*", "Creando el proyecto"), (r"^Imagen AI editando\b.*", "Editando en la nube"), (r"^Imagen AI:? (editando|subiendo|descargando)\b.*", r"\1"), (r"^Subiendo\b.*", "Subiendo a Imagen"),
         (r"^Preparando Imagen AI.*", "Abriendo Imagen"), (r"^Abriendo Imagen AI.*", "Abriendo Imagen"),
         (r"^Bridge exportando\b.*", "Exportando con Bridge"), (r"^Retouch4me retocando\b.*", "Retocando la piel"), (r"^Luminar aplicando («.+?»).*", r"Aplicando \1"),
         (r"^Preparando .* para CineSlide.*", "Preparando las fotos"), (r"^CineSlide creando\b.*", "Creando la presentación"), (r"^JPEGmini\b.*", "Aligerando las finales"),
         (r"^RawFlow nivelando\b.*", "Nivelando la luz"), (r"^[\d.,]+ apartadas?\b.*", "Están en «Fotos malas»"))


def corto(t: str) -> str:
    """Lo que está haciendo, en tres palabras: el paso y cuántas van ya están en grande. (26-dic-2026: en la prueba real salía cortado, «…en bue…»)"""
    t = (t or "").rstrip("…. ")
    for a, b in CORTO:
        if re.match(a, t):
            t = re.sub(a, b, t)
            return t[:1].upper() + t[1:]
    return t


# ---- las fotos de verdad de cada paso (26-dic-2026, el usuario, viendo un evento retomado: «deben verse las fotos reales, porque se está
# haciendo cada paso». Sin la memoria puesta —reintentar, retomar, la cola— salían las de muestra de RawFlow, y con ella, siempre las mismas seis)
VARIAS = 6                                         # cuántas se tienen a mano en los pasos que las pasan solas
_JPG, _DNG = (".jpg", ".jpeg"), (".dng",)


def _en(d, exts, nombre=None) -> dict:
    """{nombre de la foto: (ruta, fecha)} de una carpeta, en su orden; las que llevan menos de 1,5 s escritas (a medias), no."""
    out, limite = {}, time.time() - 1.5
    try:
        with os.scandir(d) as it:
            for q in it:
                base, ext = os.path.splitext(q.name)
                if q.name.startswith(".") or ext.lower() not in exts or not q.is_file() or (m := q.stat().st_mtime) > limite:
                    continue
                out[(nombre(q.path) if nombre else base).lower()] = (q.path, m)
    except OSError:
        pass
    return dict(sorted(out.items()))


def motivo_corto(m: str) -> str:
    """«repetida, con ojos cerrados: se queda DSC1.ARW (…)» → «Ojos cerrados»: lo que cabe sobre la foto que cae."""
    m = str(m or "").lower().split(":")[0]
    for busca, dice in (("ojos cerrados", "Ojos cerrados"), ("repetida", "Repetida"), ("movida", "Movida"), ("desenfocada", "Desenfocada"), ("negra", "Negra"),
                        ("piso", "Al piso"), ("oscura", "Muy oscura"), ("quemada", "Quemada"), ("fallida", "Toma fallida")):
        if busca in m:
            return dice
    return ""


def megas(b: float) -> str:
    return f"{b / 1e6:.1f} MB" if b < 99.5e6 else f"{b / 1e6:.0f} MB"


def fotos_del_paso(ev, cur: int, n: int = -1) -> tuple[list, bool]:
    """([(foto, la misma antes de este paso o None)], ¿van pasando?) de lo que el paso `cur` tiene ahora entre manos; `n`: por cuántas va.
    Solo mira las carpetas del evento; se llama en otro hilo."""
    from rawflow import core
    ev = os.fspath(ev)

    def sub(nombre):
        return os.path.join(ev, *nombre.split("/"))

    def reparte(ls):                               # unas cuantas, de todo el evento
        return ls[:: max(1, len(ls) // VARIAS)][:VARIAS]
    ori = sub(core.RAW_SUBFOLDER)
    raws = {**_en(ori, core.RAW_EXTENSIONS), **_en(os.path.join(ori, core.GOOD_SUBFOLDER), core.RAW_EXTENSIONS)}
    raws = dict(sorted((k, v) for k, v in raws.items() if "-dxo" not in k))
    dngs = _en(sub(core.OUTPUT_SUBFOLDER), _DNG, core.dng_base) if cur >= 1 else {}
    crudas = [v[0] for v in raws.values()]
    dng = [v[0] for v in dngs.values()]
    if cur <= 0:
        ult = sorted(raws.values(), key=lambda v: -v[1])[:VARIAS]
        return [(v[0], None) for v in ult], True
    if cur == 1:                                   # DxO: el último DNG hecho; aún sin ninguno, el RAW que toca
        hechas = {**dngs, **_en(ori, _DNG, core.dng_base)}
        hechas = {k: v for k, v in hechas.items() if "-dxo" in v[0].lower()}
        if hechas:
            return [(max(hechas.values(), key=lambda v: v[1])[0], None)], False
        return [(q, None) for q in crudas[:1]], False
    if cur == 2:                                   # la Selección: por donde va mirando
        ls = dng or crudas
        i = min(max(0, n), max(0, len(ls) - 1))
        return [(q, None) for q in (ls[i:] + ls[:i])[:VARIAS]], True
    editadas = _en(sub(core.IMAGEN_SUBFOLDER), _JPG) or _en(sub(core.JPEG_SIN_SUBFOLDER), _JPG)
    if cur == 3:                                   # Imagen: las que ha subido; en cuanto Bridge las saca, la última ya editada
        if editadas:
            return [(max(editadas.values(), key=lambda v: v[1])[0], None)], False
        return [(q, None) for q in reparte(dng or crudas)], True
    retocadas = _en(sub(core.FINAL_SUBFOLDER), _JPG)
    finales = _en(sub(core.LUMINAR_SUBFOLDER), _JPG)
    if cur in (4, 5):                              # Retouch4me y Luminar: el antes y el después de verdad de la última hecha
        antes, ahora = (editadas, retocadas or finales) if cur == 4 else (retocadas or editadas, _en(sub(core.LUMINAR_SUBFOLDER) + ".exportando", _JPG) or finales)
        if antes and not (ahora and set(ahora) & set(antes)):
            return [(next(iter(antes.values()))[0], None)], False
        if ahora:
            k = max((x for x in ahora if x in antes), key=lambda x: ahora[x][1], default=None) or max(ahora, key=lambda x: ahora[x][1])
            return [(ahora[k][0], antes[k][0] if k in antes else None)], False
        return [(q, None) for q in (dng or crudas)[:1]], False
    ls = finales or retocadas or editadas
    if cur == 6 and len(ls) > 1:                   # CineSlide: las finales, una tras otra
        return [(v[0], None) for v in reparte(list(ls.values()))], True
    return [(v[0], None) for v in sorted(ls.values(), key=lambda v: -v[1])[:1]] or [(q, None) for q in (dng or crudas)[:1]], False


class ProcesoIsla(RunScreen):
    mazo: list = []                               # las fotos de la memoria (isla_piezas.Cara): las primeras que se ven
    retrato = None                                # cómo estaba el inicio al pulsar «Empezar»: (foto de la capa, su sitio en el lienzo)

    def __init__(self, steps):
        super().__init__(steps)
        self._zera()

    def _zera(self) -> None:
        self.pz = V(tuple(float(v) for v in FORMAS["barra"]))
        self.fr = V(tuple(float(v) for v in CASA))
        self.bt = V(tuple(float(v) for v in BOTON))
        self.dentro, self.linea, self.cambio, self.aviso_v, self.gota, self.lados_v = (V(0.0) for _ in range(6))
        self.barras = V(0.0)
        self.num = V(0.0)
        self.cara = self.antes = None
        self.fotos: list[z.Cara] = []              # las terminadas que ya han salido (para CineSlide y el final)
        self.finales: list[z.Cara] = []
        self._i_mazo, self._sal_t = 0, 0.0
        self._listas = False                       # ¿la foto que se ve ya es una de las terminadas?
        self._clave = None                         # lo que se pintó la última vez (si no cambia, no se repinta)
        self._nace_t = 0.0
        self._abraza_t = 0.0
        self._n_malas = 0
        self._golpe = 0.0
        self._ult_n = -1.0
        self._visto = ("", 0.0)
        self._fase, self._fase_t = 0.0, 0.0        # por cuál va lo que pasa solo (fotos que llegan, que se eligen, que se presentan)
        self._recien = None
        self._ult_paso = -1                        # el último que estuvo en marcha: entre uno y otro se sigue viendo el suyo
        self._vieja, self.funde = None, V(1.0)     # la foto del paso anterior, que se deshace en la nueva
        self._nombre_ant = ("", 0.0)
        self.rueda, self.rueda_f = z.Rueda(), z.Rueda()
        self._pedido = None                        # de qué paso se leyeron las últimas
        self._leidas: dict = {}                    # ruta → Cara (solo la toca el hilo que lee, uno a la vez)
        self._pesos: dict = {}                     # nombre → lo que pesaba cada final antes de JPEGmini
        self._peso_t = 0.0
        self._prox = None                          # el mazo que entra en cuanto la que pasa termina de pasar
        self._hecho_t, self._hecho_i = 0.0, 0      # cuándo acabó el último paso, y cuál (su remate y su ✓ sobre la foto: isla_cierres)
        self._duro: dict[int, float] = {}          # paso → lo que ha tardado (los de esta vez; al terminar, en qué se fue la noche)
        self._mesa, self._mesa_t = None, 0.0       # «Terminando»: las fotos que se van ordenando, y desde cuándo

    # ------------------------------------------------------------------ control (lo demás, de RunScreen)
    def open(self, event: str, subtitle: str, start_at: int = 0, desde=None):
        self._zera()
        self.fotos = []
        self.cara = self.mazo[0] if self.mazo else None        # (sin la memoria: las del evento, en cuanto se leen; nunca las de muestra)
        super().open(event, subtitle, start_at, desde=None)
        self._nace_t = time.monotonic()
        self._abraza()
        self.timer.start(16)

    def _abraza(self) -> None:
        """La pieza sube y rodea la foto; el botón «Empezar» se estira y es el avance."""
        e = .3
        self._abraza_t = time.monotonic() + e
        self.pz.ir(tuple(float(v) for v in PIEZA), .9, espera=e)
        self.fr.ir(tuple(float(v) for v in FOTO), .9, espera=e)
        self.bt.ir(tuple(float(v) for v in AVANCE), .8, espera=e)
        self.dentro.ir(1.0, .25, z.recta, e)
        self.barras.ir(1.0, .4, espera=e + .75)

    def ola_ms(self) -> int:
        """Mientras entra fundida, la ventana de RawFlow sigue detrás (si no, se veía un instante el escritorio)."""
        if not self.isVisible() or self._rm or self._op >= .99:
            return 0
        return max(1, int((self.t0 + .32 - time.monotonic()) * 1000))

    def _render_base(self, W, H, t, now) -> QPixmap:      # (la capa de la antigua: aquí no hay)
        return QPixmap(1, 1)

    def _guarda_foto(self) -> None:
        """La foto tal como está ahora mismo, para que el paso siguiente salga de ella y no de golpe."""
        if not self.isVisible() or T.reduce_motion() or not getattr(self, "px", 0):
            return
        now = time.monotonic()
        _x, _y, w, h, _r = self.fr.en(now)
        pm = QPixmap(max(2, round(w * self.px)), max(2, round(h * self.px)))
        pm.fill(QColor(NEGRO))
        q = QPainter(pm)
        q.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        q.scale(self.px, self.px)
        caja = (0.0, 0.0, w, h, 0.0)
        self._foto(q, caja, self._paso_visto(), now)
        q.translate(-_x, -_y)
        self._cae_mala(q, (_x, _y, w, h, _r), self._paso_visto(), now)       # (si una iba cayendo, también se deshace)
        q.end()
        self._vieja = pm
        self.funde.pon(0.0)
        self.funde.ir(1.0, .55, z.IGUAL)

    def _paso_visto(self) -> int:
        """El paso cuya foto se ve: el que está en marcha o, entre uno y otro, el que acaba de terminar."""
        cur = self._cur()
        return cur if cur >= 0 else self._ult_paso

    def set_step(self, i: int, state: str):
        era = self._cur()
        if state == "done" and 0 <= i < len(self.state) and self.state[i] == "run" and (d := time.monotonic() - (self.changed[i] or 0.0)) > .8:
            self._hecho_t, self._hecho_i = time.monotonic(), i       # (uno que ya estaba hecho pasa sin más)
            self._duro[i] = self._duro.get(i, 0.0) + d
        if state == "run" and 0 <= i < len(self.state) and self.state[i] != "run":
            self._guarda_foto()
            self._mesa = None
            if self._ult_paso >= 0:
                self._nombre_ant = (self._nombre(self._ult_paso), time.monotonic())
                self._cuenta_ant = self._ult_cuenta if self._ult_paso >= 0 else ("", "")
            if self._ult_paso in (0, 2) and len(self.mazo) > 1 and not self._listas:      # sigue con la que se estaba viendo
                # (al copiar, la que entra se ve casi entera desde el primer momento; en la Selección, a la mitad)
                cada, ya = (LLEGA, .07) if self._ult_paso == 0 else (SALTO, .31)
                self._i_mazo = (int(self._fase) + ((self._fase % 1) * cada > ya)) % len(self.mazo)
                self.cara = self.mazo[self._i_mazo]
            self._ult_paso, self._fase, self._fase_t = i, 0.0, 0.0
        super().set_step(i, state)
        if self._cur() != era and self._cur() >= 0:
            ahora = time.monotonic()
            self.linea.pon(0.0)
            self._por_foto, self._dura = 0.0, segundos(self.times[self._cur()]) if self._cur() < len(self.times) else 0.0
            self._visto = ("", 0.0)
            self._sal_t = ahora + .5
            self._ult_n = -1.0
            self.antes = None
            self.rueda = z.Rueda()                 # (la cuenta del paso nuevo no rueda desde la del anterior)
            if self._cur() == 2:
                self._n_malas, self._caen, self._malas_leidas = 0, (), None
            elif self._cur() > 3:
                self.gota.ir(0.0, .6)              # (cuántas se apartaron queda a la vista mientras edita Imagen)

    def set_texts(self, status: str = None, detail: str = None):
        super().set_texts(status, detail)
        for t in (status, detail):
            m = re.search(r"(\d[\d,.]*) apartada", t or "")
            if m:
                antes, self._n_malas = self._n_malas, int(re.sub(r"\D", "", m.group(1)) or 0)
                if self._n_malas and self._cur() in (2, 3):
                    self.gota.ir(1.0, .8, z.REBOTE)
                    if not antes:
                        self._busca_malas(self._n_malas)

    def _fade_out(self):
        """(26-dic-2026, prueba real) Al irse se veía un instante el inicio de ANTES del evento (la foto en gris y «Empezar»): el resultado se
        ponía después de cerrar. Ahora se pone antes, detrás de esta, que enseña lo mismo; y entonces se va."""
        cb = self.on_done
        if self.fin is not None and self.fin[0] and cb is not None:
            self.on_done, self._se_va = None, True
            try:
                cb()
                if self.fin is None:               # (cb empezó el evento siguiente: esta pantalla ya es la suya)
                    return
                w = self._ventana() if self._ventana is not None else None
                isla = getattr(w, "isla", None)
                if isla is not None:
                    isla.mira()
            finally:
                self._se_va = False
        super()._fade_out()

    _se_va = False
    _ventana = None                                # quién es la ventana de RawFlow (la pone app.py)

    def finish(self, ok, title, text, done, hold: float = 2.6, total: int = 0, fotos=()):
        if ok and self.fin is None:
            self._guarda_foto()                    # (26-dic-2026) la del último paso, con su raya a medias, se deshace: antes se quitaba de golpe
        reparte = .7 if ok and len(self._duras()) > 1 and T.decorative() else 0.0       # (que dé tiempo a ver en qué se fue la noche)
        super().finish(ok, title, text, done, hold=hold + (.8 if ok and fotos else 0) + reparte, total=total)
        self.gota.ir(0.0, .4)
        self.barras.ir(0.0, .2)
        if ok:
            self.pz.ir(tuple(float(v) for v in FORMAS["barra"]), .95)
            self.fr.ir(tuple(float(v) for v in CASA), .95)
            self.dentro.ir(0.0, .6, z.SUAVE, .05)
            self.num.pon(float(self._fin_from))
            self.num.ir(float(self._fin_total), 1.1, z.SUAVE, .5)
            if fotos:
                threading.Thread(target=self._lee_finales, args=(list(fotos)[:7], self._prints_n), daemon=True, name="fotos-del-final").start()
        else:
            # (1-ene-2027) la foto se quitaba y quedaba un hueco blanco con la pieza en medio: ahora sale de ella, se apaga y se queda
            con = self.cara is not None
            self.pz.ir(tuple(float(v) for v in (CAIDA_FOTO if con else CAIDA)), .8)
            if con:
                self.fr.ir(tuple(float(v) for v in CASA), .9)
                self.dentro.ir(0.0, .6, z.SUAVE, .05)
        self.linea.ir(1.0, .3)

    _recien = None
    _pie_ult = ("", "")

    def _duras(self) -> list[tuple[int, float]]:
        """Lo que ha tardado cada paso de los que se han visto acabar: [(paso, segundos)]."""
        return [(i, d) for i, d in sorted(self._duro.items()) if i < 8]

    def _a_ordenar(self, now: float) -> None:
        """Hechos todos los pasos, mientras revisa y ordena: las fotos, sobre la mesa (en cuanto el ✓ del último ha volado)."""
        t0 = self._remata() if self.fin is None and self.cara is not None and T.decorative() else 0.0
        if not t0:
            self._mesa = None
        elif self._mesa is None and now >= max(t0, self._hecho_t + ci.VUELA) + .35:
            ls = [(self.cara, z.TAL_CUAL if self._listas else z.ESTADOS[7])]
            for c, e in (*((c, z.TAL_CUAL) for c in reversed(self.fotos)), *((c, z.ESTADOS[7]) for c in self.mazo)):
                if all(c.clave != q.clave for q, _e in ls):
                    ls.append((c, e))
            self._guarda_foto()                    # (si la última pantalla era un montón, se deshace)
            self._mesa, self._mesa_t = ls[:8] if ci.mesa(len(ls)) == 3 else ls[:3], now

    def _lee_finales(self, rutas, n: int) -> None:
        out = []
        for r in rutas:
            c = z.cara_de(r, 1500)                # (todas: en el inicio, luego, van pasando por el centro)
            if c is not None:
                out.append(c)
        if out and n == self._prints_n:
            i = next((k for k, c in enumerate(out) if c.tumbada), 0)
            out.insert(0, out.pop(i))
            self._recien = out

    # ------------------------------------------------------------------ las fotos de este paso
    def _thumb_tick(self, now: float):
        """Cada pocos segundos (y al cambiar de paso) y en otro hilo: las fotos que este paso tiene entre manos."""
        nxt, self._thumb_next = self._thumb_next, None
        cur = max(0, self._paso_visto())
        if nxt is not None and nxt[0] == self._ev_dir and nxt[1] == cur and self.fin is None:
            self._recibe(*nxt[2:], now)
        if self._prox is not None and self._en_reposo():
            self._entra_mazo()
        if self._ev_dir is None or self.fin is not None or self._thumb_busy or not self.isVisible():
            return
        cada = {0: LLEGA * VARIAS, 2: SALTO * VARIAS}.get(cur, 0.0) if len(self.mazo) > 1 and not self._listas else 0.0
        if cur == self._pedido and now - self._thumb_poll < (1.0 if cur == 7 else max(THUMB_EVERY, cada)):      # (las que pasan solas, cuando ya se han visto todas)
            return
        self._thumb_poll, self._thumb_busy, self._pedido = now, True, cur
        ev, n = self._ev_dir, int(self._ult_n)
        lado = int(min(2200, max(900, FOTO[2] * self.k * self.devicePixelRatioF() * 1.1)))
        threading.Thread(target=self._lee_paso, args=(ev, cur, n, lado, self._leidas, getattr(self, "px", 0)), daemon=True, name="rawflow-foto").start()

    def _lee_paso(self, ev, cur: int, n: int, lado: int, leidas: dict, px: float = 0.0) -> None:
        def una(ruta, como=None):
            c = leidas.get(ruta)
            if c is None:
                im = _decode_thumb(ruta, lado) if ruta.lower().endswith(_JPG) else z.abre(ruta, lado)
                if im is None or im.isNull():
                    return None
                todas: list = []
                donde = z.busca_cara(im, todas)
                if como is not None and como.tumbada == (im.width() >= im.height()):
                    donde, todas = como.cara, como.caras       # (el mismo recorte que su «antes»: si no, saltaba al pasar la línea)
                c = leidas[ruta] = z.Cara(im, ruta, donde, todas)
                while len(leidas) > 3 * VARIAS:
                    leidas.pop(next(iter(leidas)))
            return c
        try:
            if cur >= 5:                           # (lo que pesa cada final la primera vez que se ve: aún sin JPEGmini)
                from rawflow import core
                for ruta, _m in _en(os.path.join(os.fspath(ev), core.LUMINAR_SUBFOLDER), _JPG).values():
                    self._pesos.setdefault(os.path.basename(ruta).lower(), os.path.getsize(ruta))
            rutas, pasan = fotos_del_paso(ev, cur, n)
            salen: list = []
            for ruta, antes in rutas:
                a = una(antes) if antes else None
                c = una(ruta, a)
                if c is None:
                    continue
                c.previa = a
                if cur == 7 and (pesaba := self._pesos.get(os.path.basename(ruta).lower())) and (pesa := os.path.getsize(ruta)) < pesaba * .97:
                    c.peso = (pesaba, pesa)
                if px:                             # (cómo se va a ver en este paso: recortada y revelada ya, para que no se pare nada al entrar)
                    e0, e1 = self._mira_de(cur, ruta.lower().endswith(_JPG))
                    for q, e, g in ((a, z.TAL_CUAL, 0.0), (c, z.TAL_CUAL, 0.0)) if a is not None else ((c, e0, GRANO if cur == 1 else 0.0), (c, e1, GRANO_COPIA if cur == 0 else 0.0)):
                        q.prepara(FOTO[2], FOTO[3], e, px, g)
                if cur == 4 and a is not None and c.cerca is None and px and (v := mo.ventana_cerca(c, FOTO[2], FOTO[3])) is not None:
                    rx, ry, rw, rh = c.recorte(FOTO[2], FOTO[3])      # (la cara de cerca, antes y después, con todo su detalle)
                    iw, ih = c.im.width(), c.im.height()
                    de = ((rx + v.x() / FOTO[2] * rw) / iw, (ry + v.y() / FOTO[3] * rh) / ih, v.width() / FOTO[2] * rw / iw, v.height() / FOTO[3] * rh / ih)
                    for q, r_ in ((a, antes), (c, ruta)):
                        q.cerca = z.trozo(r_, *de, round(FOTO[2] * px))
                salen.append(c)
                if len(salen) == 1 or len(salen) == len(rutas):
                    self._thumb_next = (ev, cur, list(salen), pasan)
        except Exception:  # noqa: BLE001  (sin foto nueva: se queda la que hay)
            pass
        finally:
            self._thumb_busy = False

    def _recibe(self, caras: list, pasan: bool, now: float) -> None:
        c = caras[0]
        lista = str(c.clave).lower().endswith(_JPG)
        if lista and all(q.clave != c.clave for q in self.fotos):
            self.fotos = [*self.fotos[-7:], c]
        if self.cara is None:                      # la primera: aparece fundida
            self._guarda_foto()
            self.cara, self._clave = c, None
        if pasan:
            if len(caras) > 1 and [q.clave for q in caras] != [q.clave for q in self.mazo]:
                self._prox = caras
            if self._paso_visto() == 6 and len(caras) > 1:        # (las que va a llevar la presentación, y cada una una vez)
                self.fotos = list(caras)
            if self._paso_visto() == 3 and all(self.cara.clave != q.clave for q in caras):
                self._entra(c, now)
        elif c.clave != self.cara.clave:
            self._entra(c, now)
        self._listas = lista
        if getattr(c, "peso", None) and not self._peso_t:
            self._peso_t, self._clave = now, None

    def _entra(self, c: z.Cara, now: float) -> None:
        """Otra foto empuja a la que está; la misma, un paso más hecha, se transforma en su sitio (al numerarlas, Luminar la veía «nueva»)."""
        if self.cara is not None and z.misma_foto(self.cara, c):
            self._guarda_foto()
            self.antes, self.cara, self._clave = None, c, None
        else:
            self._pon(c, now)

    def _en_reposo(self) -> bool:
        """¿Está quieta la foto? (el mazo no se cambia con una a medio pasar)"""
        cur = self._paso_visto()
        if cur not in (0, 2) or self._fase <= 0 or len(self.mazo) < 2:
            return True
        cada, mueve = {0: (LLEGA, .9), 2: (SALTO, .62)}[cur]
        return (self._fase % 1) * cada >= mueve

    def _entra_mazo(self) -> None:
        """El mazo nuevo, con la que se está viendo en su mismo sitio: la siguiente en pasar ya es de las nuevas."""
        nuevo, self._prox = self._prox, None
        if self._paso_visto() in (0, 2) and self.mazo:
            i = int(self._fase) + (1 if self._fase > 0 and len(self.mazo) > 1 else 0)
            ve = self.mazo[i % len(self.mazo)]
            nuevo = [q for q in nuevo if q.clave != ve.clave]
            sale = [ve] * (len(nuevo) + 1)
            for k, q in enumerate(nuevo):
                sale[(i + 1 + k) % len(sale)] = q
            nuevo = sale
        self.mazo, self._i_mazo, self._clave = nuevo, 0, None

    def _pon(self, c: z.Cara, now: float) -> None:
        if c is self.cara:
            return
        self.antes, self.cara = self.cara, c
        self.cambio.pon(0.0)
        self.cambio.ir(1.0, .75, z.IGUAL, ahora=now)

    # ------------------------------------------------------------------ cada fotograma
    @property
    def k(self) -> float:
        return min(self.width() / ANCHO, self.height() / ALTO)

    def _vivo(self, now: float) -> bool:
        return (any(v.vivo(now) for v in (self.pz, self.fr, self.bt, self.dentro, self.linea, self.cambio, self.aviso_v, self.gota, self.lados_v,
                                          self.barras, self.num, self.funde))
                or self.rueda.vivo(now) or self.rueda_f.vivo(now) or now - self._golpe < .6 or now < self._abraza_t + 1.6 or now - self._nace_t < .5
                or any(c and now - c < 1.4 for c in self.changed) or now - self._hecho_t < ci.CIERRE or self._mesa and ci.ordena_vivo(now - self._mesa_t) or self._peso_t and now - self._peso_t < 1.5 or any(now < t + CAE + .1 for t, _ in self._caen) or self.retrato is not None and now - self.t0 < .8 or self.fin is not None and now - self.fin[3] < 3.3)

    def _pasan(self) -> bool:
        """¿Hay fotos pasando solas? (al copiar, en la Selección y en CineSlide)"""
        return self.fin is None and T.decorative() and self._paso_visto() in (0, 2, 6)

    def _avanza_fase(self, now: float) -> bool:
        """Pasan mientras el paso avanza de verdad: si la cuenta lleva 5 s sin moverse, la que iba acaba de pasar y se queda. → ¿se mueve ahora?"""
        if not self._pasan() or self._cur() < 0 or now < self._sal_t:
            self._fase_t = now
            return False
        cur = self._cur()
        cada, mueve = {0: (LLEGA, .9), 2: (SALTO, SALTO - .05), 6: (1.5, .75)}[cur]
        dt, self._fase_t = min(.1, now - self._fase_t) if self._fase_t else 0.0, now
        en = (self._fase % 1) * cada
        parada = cur != 6 and self._ult_n >= 0 and now - max(self._golpe, self.changed[cur]) > 5.0
        if parada and en >= mueve:                 # (26-dic-2026, prueba real: contadas todas, la IA las mira otra vez y luego espera a que veas
            if cur != 2 or self._de_la_cuenta(2) < 1 or now - self._calma_t < CALMA:      # las malas: la foto se quedaba clavada 2 minutos. Ahí siguen
                # pasando, despacio. Parada A MEDIAS se queda quieta: es la señal de que algo no avanza)
                return False
            self._calma_t, self._fase = now, math.floor(self._fase) + 1.0      # (la siguiente, de una vez)
            return True
        self._fase += dt / cada
        return en < mueve or (self._fase % 1) * cada < mueve

    _calma_t = 0.0
    _acto_de, _acto_t = -1, 0.0

    def _toca_acto(self, now: float) -> None:
        """El motion del paso (isla_motion): al empezar y luego de vez en cuando; en un paso de horas, menos."""
        cur = self._cur()
        if self.fin is not None or cur not in mo.DURA or not T.decorative() or self.cara is None:
            self._acto_de, self._acto_t = -1, 0.0
        elif cur != self._acto_de:
            self._acto_de, self._acto_t = cur, self.changed[cur] + 1.2
        elif cur == 2 and self._se_mueven:         # (pasando fotos: el visor va con cada una)
            self._acto_t = now - mo.DURA[2] + 2.0
        else:
            lleva = now - self.changed[cur]
            if now - self._acto_t - mo.DURA[cur] > (5.0 if lleva < 180 else 12.0 if lleva < 1200 else 28.0):
                self._acto_t = now

    _se_mueven = False

    def _acto(self, now: float, cur: int | None = None) -> float:
        """0..1 mientras se ve el del paso en marcha; -1 si ahora no."""
        de = self._cur() if cur is None else cur
        if not self._acto_t or de != self._acto_de or de != self._cur() or self.fin is not None:
            return -1.0
        u = (now - self._acto_t) / mo.DURA[de]
        return u if 0 <= u < 1 else -1.0

    def _brilla(self, now: float) -> float:
        """0..1 mientras la luz recorre el tramo del paso en marcha; -1 si ahora no."""
        cur = self._cur()
        if sys.platform != "win32" or not T.decorative() or cur < 0 or self.fin is not None or now - self.changed[cur] < 1.5:
            return -1.0
        k = ((now - self.changed[cur]) % BRILLO) / .9
        return k if k < 1 else -1.0

    def _sitio_brillo(self) -> QRect:
        k, u = self.k, (764 - 70) / 8
        x = (self.width() - ANCHO * k) / 2 + (418 + self._cur() * (u + 10)) * k
        y = (self.height() - ALTO * k) / 2 + 716 * k
        return QRect(int(x) - 2, int(y) - 1, int(u * k) + 5, int(18 * k) + 3)

    def _frame(self):
        now = time.monotonic()
        self._fade(now)
        self._poll_problems(now)
        self._thumb_tick(now)
        self._sigue(now)
        if self._recien is not None and self.fin is not None:      # ya están las finales: la grande se deshace en la que queda
            self._guarda_foto()
            self.finales, self._recien = self._recien, None
        if self._malas_leidas is not None:
            self._caen, self._malas_leidas = tuple((now + .15 + j * CAE_CADA, c) for j, c in enumerate(self._malas_leidas)), None
        self._toca_acto(now)
        self._a_ordenar(now)
        vivo = self._vivo(now) or self._acto(now) >= 0
        pasa = self._se_mueven = self._avanza_fase(now)
        clave = self._que_dice()
        fundido = self._op < .99 or self.fin is not None and len(self.fin) == 5
        if vivo or pasa or fundido or clave != self._clave:
            self._clave = clave
            self.update()
        luz = self._brilla(now) >= 0
        if luz or self._luz:                       # (la luz: solo se repinta su tramo; y una vez más al irse)
            self.update(self._sitio_brillo()) if self._cur() >= 0 else None
        self._luz = luz
        quiere = 16 if vivo or pasa or fundido or luz else 100      # (quieta, 10 veces por segundo solo se mira si cambió algo)
        if self.timer.interval() != quiere:
            self.timer.setInterval(quiere)

    _luz = False

    def _que_dice(self) -> tuple:
        cur = self._cur()
        return (tuple(self.state), cur, self._cuenta(cur) if cur >= 0 else None, self._pie(), self._tarde(cur), self._el_aviso(), self._n_malas,
                len(self.problems), self.esc, len(self.finales), round(self.linea.b, 3), id(self.cara))

    def _sigue(self, now: float) -> None:
        """La línea va hacia el avance real; y, sin fotos terminadas todavía, va saliendo otra de la memoria."""
        cur = self._cur()
        if cur < 0 or self.fin is not None:
            return
        f = self.step_frac if 0 <= self.step_frac <= 1 else self._de_la_cuenta(cur)
        s = self._entre_fotos(cur, now)
        if f > self.linea.b + .002 or f < self.linea.b - .2 and s < self.linea.b - .2:
            self.linea.ir(float(max(f, s)), .7, ahora=now)
        elif s > self.linea.b + .012:
            self.linea.ir(s, 1.2, z.recta, ahora=now)
        n = self._cuantas(cur)
        if n >= 0 and n != self._ult_n:
            if self._ult_n >= 0:
                self._golpe = now
                if n > self._ult_n:                # lo que tardó esta: para la siguiente
                    self._por_foto = (now - self._desde_n) / (n - self._ult_n)
            self._desde_n = now
            self._ult_n = n
        clave, t = self._visto
        if not self._listas and cur not in (0, 2) and len(self.mazo) > 1:
            if clave != str(cur):
                self._visto = (str(cur), now)
            elif now - t > 6.0 and (cur == 3 or n > 0 and self._ev_dir is None) and T.decorative():      # (Imagen no cuenta: mientras edita, van pasando)
                self._visto = (clave, now)
                self._i_mazo = (self._i_mazo + 1) % len(self.mazo)
                self._pon(self.mazo[self._i_mazo], now)

    _por_foto, _desde_n, _dura = 0.0, 0.0, 0.0

    def _entre_fotos(self, cur: int, now: float) -> float:
        """(26-dic-2026, prueba real con 2 fotos: DxO tuvo la barra clavada en 0 los 34 s que tardó) Con pocas fotos, o en un paso que no
        las cuenta, la línea avanza también entre una y otra, según lo que suelen tardar; nunca llega a dar por hecha la que falta."""
        if not T.decorative() or self.state[cur] != "run":
            return 0.0
        c = self._count(cur)
        t = self._int(re.sub(r"[^\d.,]", "", c[1])) if c and c[1] != "%" else 0
        n = max(0, self._cuantas(cur)) if t else 0
        if t > 60 or n >= t > 0 or not t and 0 < self.step_frac <= 1:
            return 0.0
        dice, sep, falta = str(self.times[cur] if cur < len(self.times) else "").partition("faltan")      # («1:20  ·  faltan 3 min  ·  acaba…»)
        if sep:
            self._dura = segundos(dice) + segundos(falta.split("·")[0])
        todo = self._dura
        una = self._por_foto if t and n and self._por_foto > 0 else todo / max(1, t)
        if una <= 0:
            return 0.0
        q = now - (self._desde_n if t and n else self.changed[cur] or now)
        return tope((n + .92 * (1 - math.exp(-1.6 * max(0.0, q) / una))) / max(1, t))

    def _de_la_cuenta(self, cur: int) -> float:
        c = self._count(cur)
        if not c:
            return 0.0
        if c[1] == "%":
            return tope(self._int(c[0]) / 100)
        t = self._int(re.sub(r"[^\d.,]", "", c[1]))
        return tope(self._int(c[0]) / t) if t > 0 else 0.0

    def _cuantas(self, cur: int) -> float:
        c = self._count(cur)
        return self._int(c[0]) if c and c[1].startswith("/ ") else -1.0

    # ------------------------------------------------------------------ lo que dice
    _ult_cuenta = _cuenta_ant = ("", "")

    def _cuenta(self, cur: int) -> tuple[str, str]:
        if self.state[cur] != "run":               # (terminado: la última que se vio, mientras se va)
            return self._ult_cuenta
        self._ult_cuenta = self._cuenta_ya(cur)
        return self._ult_cuenta

    def _cuenta_ya(self, cur: int) -> tuple[str, str]:
        c = self._count(cur)
        if c:
            return (f"{c[0]} %", "") if c[1] == "%" else (c[0], f" {c[1]}")
        t = self.times[cur] if cur < len(self.times) else ""
        return re.sub(r"\s*·.*", "", t or ""), ""

    def _nombre(self, cur: int) -> str:
        n = self._big_name(cur)
        return {"Selección IA": "Selección", "Imagen AI": "Imagen", "Nivelar · RawFlow": "Nivelar", "Adobe Bridge": "Bridge"}.get(n, n)

    def _pie(self) -> tuple[str, str]:
        """Abajo de la pieza: qué está haciendo y, a la derecha, cuánto falta y a qué hora acaba."""
        if self.fin is None and self._remata():
            return "Revisando y ordenando las fotos", ""
        return corto(self.status), "   ".join(x for x in (self.left, self.end) if x)

    def _tarde(self, cur: int) -> bool:
        return bool(0 <= cur < len(self._late) and self._late[cur])

    def _el_aviso(self) -> tuple[str, str]:
        if self._banner_on and self._banner_txt:
            return self._banner_txt, self._banner_tone
        return (self.power, "warn") if self.power else ("", "")

    def _estados(self, cur: int) -> tuple[tuple, tuple]:
        """Cómo se ve la foto antes y después de este paso."""
        return self._mira_de(cur, self._listas)

    @staticmethod
    def _mira_de(cur: int, lista: bool) -> tuple[tuple, tuple]:
        if lista:                                  # (una terminada: ya trae lo suyo; lo que falta, algo más apagado)
            return ((1, .92, .96, 1) if cur <= 3 else (0, .93, .95, .84)), z.TAL_CUAL
        return z.ESTADOS[max(0, cur - 1)], z.ESTADOS[tope(cur, 0, 7)]

    # ------------------------------------------------------------------ pintar
    def paintEvent(self, ev):  # noqa: N802
        now = time.monotonic()
        self._last_paint = now
        if self._cur() >= 0 and self._luz and self._sitio_brillo().contains(ev.rect()):       # solo la luz del tramo en marcha
            p = QPainter(self)
            p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
            p.fillRect(ev.rect(), QColor(NEGRO))
            p.translate((self.width() - ANCHO * self.k) / 2, (self.height() - ALTO * self.k) / 2)
            p.scale(self.k, self.k)
            self._t_paso(p, self._cur(), now, None)
            p.end()
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.TextAntialiasing)
        W, H = self.width(), self.height()
        if getattr(self, "_fondo", None) is None or self._fondo.size() != self.size():
            self._fondo = z.fondo(W, H)
        p.drawPixmap(0, 0, self._fondo)
        k = self.k
        p.translate((W - ANCHO * k) / 2, (H - ALTO * k) / 2)
        p.scale(k, k)
        self.px = k * self.devicePixelRatioF()
        den = self.dentro.en(now)
        x, y, w, h, r = self.pz.en(now)
        cae = self.fin is not None and not self.fin[0]
        fx, fy, fw, fh, fr = self.fr.en(now)
        fiesta = self.fin is not None and self.fin[0] and T.decorative()
        if self.fin is not None and self.fin[0]:
            self._lados(p, now)
        if fiesta:
            mo.onda(p, x, y, w, h, r, (now - self.fin[3] - .45) / 1.5)
        if cae and now - self.fin[3] < .6 and T.decorative():     # se paró: la pieza dice que no
            q = now - self.fin[3]
            x += 16 * math.exp(-6 * q) * math.sin(math.tau * 6 * q)
        cur = self._paso_visto()
        if cur == 7 and now - self._golpe < .5 and T.decorative():       # JPEGmini: la foto se encoge un pelo con cada una
            s = .035 * math.sin(math.pi * (now - self._golpe) / .5)
            fx, fy, fw, fh = fx + fw * s / 2, fy + fh * s / 2, fw * (1 - s), fh * (1 - s)
        ju = self._acto(now, 7) if cur == 7 else -1.0
        entera = (fx, fy, fw, fh, fr)
        if ju >= 0:
            s = 1 - mo.apretada(ju)
            fx, fy, fw, fh = fx + fw * s / 2, fy + fh * s / 2, fw * (1 - s), fh * (1 - s)
        a_foto = 1 - tramo(now, self.fin[3], .3) if cae and self.cara is None else 1.0
        caja = (fx, fy, fw, fh, fr)
        if den < 1 and a_foto > 0:
            with Aparte(p, a_foto):
                z.sombra(p, fx + 14, fy + 12, fw - 28, fh - 28, fr, .42 * (1 - den), 70, 28)
                self._foto(p, caja, cur, now)
        if fiesta:
            mo.destello(p, z.cont(fx, fy, fw, fh, fr), (now - self.fin[3] - .3) / .7)
        self._gota(p, now)
        z.pieza(p, x, y, w, h, r)
        if den > 0 and a_foto > 0:
            with Aparte(p, a_foto):
                p.setClipRect(QRectF(-600, -600, 2800, mezcla(586.0, 900.0, den) + 600))
                self._foto(p, caja, cur, now)
        if ju >= 0:
            mo.aprieta(p, entera, ju)
        if self._hecho_t and self.fin is None and T.decorative():
            ci.cierra(p, z.cont(*caja), caja, self._hecho_i, now - self._hecho_t, (418 + self._hecho_i * ((764 - 70) / 8 + 10) + (764 - 70) / 16, 725)
                      if self.barras.b >= 1 else None)
        self._cae_mala(p, caja, cur, now)
        if self.fin is None and self._cur() >= 0 and T.decorative() and den > .5:
            mo.contorno(p, z.cont(*caja), (now - self.changed[self._cur()] - .2) / 1.15)
        if self.fin is None:
            self._t_paso(p, self._paso_visto(), now, caja)
        elif self.fin[0]:
            self._t_paso(p, self._paso_visto(), now, caja)          # (lo del último paso, yéndose)
            self._t_final(p, now, y)
            if fiesta:
                mo.papelitos(p, x, y + 10, w, now - self.fin[3] - .55)
        else:
            self._t_parado(p, now, x, y, w, h)
        self._t_boton(p, now)
        self._fuera(p, now)
        self._como_estaba(p, now)
        p.end()

    def _como_estaba(self, p, now) -> None:
        """Al empezar, el inicio (su nombre, su barra, las que asoman) se deshace encima: es la misma pantalla que sigue, no otra."""
        if self.retrato is None:
            return
        a = 1 - tramo(now, self.t0 + .22, .42, z.IGUAL)
        if a <= 0 or self.fin is not None:
            self.retrato = None
            return
        pm, r = self.retrato
        with Aparte(p, a):
            p.drawPixmap(r, pm, QRectF(pm.rect()))

    def _foto(self, p: QPainter, caja, cur: int, now: float) -> None:
        """La foto del paso; recién cambiado, deshaciéndose la del anterior por encima."""
        self._foto_paso(p, caja, cur, now)
        k = self.funde.en(now)
        if self._vieja is not None and k < 1:
            x, y, w, h, r = caja
            with Aparte(p, 1 - k):
                z.pinta(p, z.cont(x, y, w, h, r), self._vieja, x, y, w, h)
        elif k >= 1:
            self._vieja = None

    def _foto_paso(self, p: QPainter, caja, cur: int, now: float) -> None:
        x, y, w, h, r = caja
        forma = z.cont(x, y, w, h, r)
        W, H = FOTO[2], FOTO[3]
        c = self.cara
        if self.fin is not None and not self.fin[0]:
            if c is not None:
                z.pinta(p, forma, c.pix(CASA[2], CASA[3], self._estados(max(0, cur))[1], self.px), x, y, w, h)
                p.fillPath(forma, QColor(0, 0, 0, round(125 * tramo(now, self.fin[3] + .1, .7))))
            return
        if self.fin is not None:
            c = self.finales[0] if self.finales else c
            if c is not None:
                z.pinta(p, forma, c.pix(CASA[2], CASA[3], z.TAL_CUAL if self._listas or self.finales else z.ESTADOS[7], self.px), x, y, w, h)
            return
        if c is None:
            p.fillPath(forma, QColor(G3))
            return
        if cur < 0:                                # aún no empieza ninguno: la del inicio, en gris
            z.pinta(p, forma, c.pix(W, H, z.GRIS, self.px), x, y, w, h)
            return
        if self._mesa and ci.ordena(p, forma, caja, now - self._mesa_t, self._mesa, self.px):
            return
        a, b = self._estados(cur)
        if cur == 0 and self._pasan() and len(self.mazo) > 1:
            return self._llegan(p, forma, caja, b)
        if cur == 2 and self._pasan() and len(self.mazo) > 1:
            return self._pasa_mazo(p, forma, caja, now, b)
        if cur == 6 and self._pasan() and max(len(self.fotos), len(self.mazo)) > 1:
            return self._pasa_cine(p, forma, caja, now, b)
        k = self.linea.en(now) if self._cur() == cur else 1.0      # (ya terminado: hecha entera)
        cam = self.cambio.en(now) if self.antes is not None else 1.0
        u = self._acto(now, cur) if cam >= 1 else -1.0
        suelo = forma

        def media(cc, hasta: float) -> None:
            """La foto `cc`, hecha hasta la línea y por hacer desde ella (en el paso 1 aún no hay nada antes: entra desde abajo)."""
            if cur == 0:
                p.fillPath(forma, QColor("#161618"))
                p.save()
                p.setClipRect(QRectF(x, y + h * (1 - hasta), w, h), Qt.ClipOperation.IntersectClip)
                z.pinta(p, forma, cc.pix(W, H, b, self.px, GRANO_COPIA), x, y, w, h)
                p.restore()
                return
            v = cc.previa if cur in (4, 5) else None                # (el antes de verdad: la misma foto, sin este paso)
            z.pinta(p, suelo, v.pix(W, H, z.TAL_CUAL, self.px) if v is not None else cc.pix(W, H, a, self.px, GRANO if cur == 1 else 0.0), x, y, w, h)
            if hasta > 0:
                p.save()
                p.setClipRect(QRectF(x, y, w * hasta, h), Qt.ClipOperation.IntersectClip)
                z.pinta(p, suelo, cc.pix(W, H, z.TAL_CUAL if v is not None else b, self.px), x, y, w, h)
                p.restore()
        if cam < 1 and self.antes is not None:     # llega otra: entra por la derecha, empujando
            for cc, dx in ((self.antes, -w * cam), (c, w * (1 - cam))):
                p.save()
                f0 = forma
                p.setClipPath(f0, Qt.ClipOperation.IntersectClip)
                z.pinta(p, f0, cc.pix(W, H, a if k < .5 else b, self.px, (GRANO_COPIA, GRANO)[cur] if cur <= 1 and k < .5 else 0.0), x + dx, y, w, h)
                p.restore()
        elif cur == 3 and u >= 0 and (g := mo.torcida(u)):       # Imagen: la foto se tuerce y se endereza
            suelo = QPainterPath()
            suelo.addRect(QRectF(x, y, w, h))
            p.save()
            p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
            p.translate(x + w / 2, y + h / 2)
            p.rotate(g)
            p.scale(1 + abs(g) * .03, 1 + abs(g) * .03)
            p.translate(-x - w / 2, -y - h / 2)
            media(c, k)
            p.restore()
        elif cur in (4, 5) and u >= 0 and c.previa is not None and (cur == 5 or mo.ventana_cerca(c, W, H) is not None):
            de_verdad = c.previa.pix(W, H, z.TAL_CUAL, self.px), c.pix(W, H, z.TAL_CUAL, self.px)
            if cur == 4:
                return mo.de_cerca(p, forma, caja, *de_verdad, c, u, k)
            return mo.descubre(p, forma, caja, *de_verdad, u, k)
        else:
            media(c, k)
        if u >= 0:
            if cur == 1:
                mo.lupa(p, forma, caja, c, c.pix(W, H, b, self.px), u)
            elif cur == 2:
                mo.enfoca(p, forma, caja, c, u)
            elif cur == 3:
                mo.encuadra(p, forma, caja, u)
            elif cur == 4:
                mo.repasa(p, forma, caja, c, u)
            elif cur == 5:
                mo.rayo(p, forma, caja, u)
        if 0 < k < 1 and cam >= 1:
            p.save()
            p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
            if u >= 0:                             # (con el motion encima, la línea se aparta: en Imagen parecía otra de la rejilla)
                p.setOpacity(p.opacity() * (1 - .8 * mo.asoma(u)))
            if cur == 0:
                p.fillRect(QRectF(x, y + h * (1 - k) - 1.5, w, 3), QColor(BLANCO))
            else:
                p.fillRect(QRectF(x + w * k - 1.5, y, 3, h), QColor(BLANCO))
            p.restore()
        if cur == 7 and (peso := getattr(c, "peso", None)) and self._peso_t:      # JPEGmini: lo que pesaba y lo que pesa esa misma foto
            k7 = tope((now - self._peso_t) / .4)
            baja = mezcla(peso[0], peso[1], z.IGUAL(tope((now - self._peso_t - .35) / .9)))
            self._pastilla(p, f"{megas(peso[0])}  →  {megas(baja)}", x + w / 2, y + h - 54, 28, z.REBOTE(k7) if T.decorative() else 1.0)
        g = now - self._golpe                      # Retouch4me y Luminar: con cada foto, el pincel o la luz pasan por ella
        if cur in (4, 5) and 0 <= g < .5 and cam >= 1 and u < 0 and T.decorative():
            q = g / .5
            p.save()
            p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
            p.setPen(QPen(QColor(255, 255, 255, round(230 * math.sin(math.pi * q))), 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            if cur == 4:                           # (por las caras de la foto que se está viendo)
                fx, fy = c.donde(W, H)
                ra = tope((c.cara[2] if c.cara else .16) * W * .42, 46, 120)
                p.drawEllipse(QPointF(x + w * fx + ra * .7 * mezcla(-1, 1, z.IGUAL(q)), y + h * fy - ra * .3 * math.sin(q * 6)), ra, ra)
            else:
                p.drawEllipse(QPointF(x + w * .3, y + h * .15), 40 + 900 * q, 40 + 900 * q)
            p.restore()

    def _paso_sel(self, now: float) -> tuple[int, float]:
        """(cuál va, cuánto lleva yéndose)."""
        i = int(self._fase)
        return i, z.IGUAL(tope((self._fase - i) * SALTO / .62)) if self._fase > 0 else 0.0

    def _llegan(self, p, forma, caja, e) -> None:
        """Copiando: una entra desde la derecha, encima de la otra, y la siguiente se arma por piezas."""
        x, y, w, h, r = caja
        i = int(self._fase)
        if i % 2:
            m, W, H = self.mazo, FOTO[2], FOTO[3]
            z.pinta(p, forma, m[i % len(m)].pix(W, H, e, self.px, GRANO_COPIA), x, y, w, h)
            return mo.mosaico(p, forma, caja, m[(i + 1) % len(m)].pix(W, H, e, self.px, GRANO_COPIA), tope((self._fase - i) * LLEGA / .88))
        f = z.SUAVE(tope((self._fase - i) * LLEGA / .62)) if self._fase > 0 else 0.0
        m, W, H = self.mazo, FOTO[2], FOTO[3]
        s = 1 - .05 * f                            # (la que queda debajo se echa un poco atrás)
        p.fillPath(forma, QColor("#161618"))
        z.pinta(p, z.cont(x + w * (1 - s) / 2, y + h * (1 - s) / 2, w * s, h * s, r), m[i % len(m)].pix(W, H, e, self.px, GRANO_COPIA), x + w * (1 - s) / 2,
                y + h * (1 - s) / 2, w * s, h * s)
        if f > 0:
            p.save()
            p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
            dx = w * 1.03 * (1 - f)
            z.pinta(p, z.cont(x + dx, y, w, h, r), m[(i + 1) % len(m)].pix(W, H, e, self.px, GRANO_COPIA), x + dx, y, w, h)
            p.restore()

    def _pasa_mazo(self, p, forma, caja, now, e) -> None:
        """La Selección: la IA las mira una tras otra. Cuál se aparta no se sabe hasta el final: ahí caen las de verdad (`_cae_mala`)."""
        x, y, w, h, r = caja
        i, f = self._paso_sel(now)
        m = self.mazo
        v, sig = m[i % len(m)], m[(i + 1) % len(m)]
        W, H = FOTO[2], FOTO[3]
        z.pinta(p, forma, sig.pix(W, H, e, self.px), x, y, w, h)
        if f >= 1:
            t = (self._fase - i) * SALTO
            u = self._acto(now, 2)
            if self._se_mueven:
                mo.enfoca(p, forma, caja, sig, (t - .62) / (SALTO - .67))
            elif u >= 0:
                mo.enfoca(p, forma, caja, sig, u)
            return
        p.save()
        p.setClipPath(forma, Qt.ClipOperation.IntersectClip)
        z.pinta(p, z.cont(x - w * 1.02 * f, y, w, h, r), v.pix(W, H, e, self.px), x - w * 1.02 * f, y, w, h)
        p.restore()

    def _busca_malas(self, n: int) -> None:
        """(26-dic-2026, prueba real: con 0 apartadas, la pantalla tiraba fotos buenas) Las que la IA apartó de verdad, hasta tres, para verlas caer."""
        ev, vez = self._ev_dir, self._prints_n

        def lee():
            from rawflow import core, seleccion
            fs = list(seleccion.bad_photos(core.raw_dir(ev)))
            salen = []
            for q, por_que, *_ in fs[::max(1, len(fs) // 3)][:3]:
                if (c := z.cara_de(str(q), 1100)) is not None:
                    c.motivo = motivo_corto(por_que)
                    salen.append(c)
            if salen and vez == self._prints_n and self.fin is None:
                self._malas_leidas = salen
        if ev is not None and T.decorative():
            threading.Thread(target=lee, daemon=True, name="fotos-apartadas").start()

    _malas_leidas = None
    _caen: tuple = ()                              # (cuándo empieza a caer cada una, su foto)

    def _cae_mala(self, p, caja, cur, now) -> None:
        """Las apartadas, una tras otra: se pone delante, dice por qué y cae en la gota."""
        velo = max((min(tope((now - t) / .3), 1 - tope((now - t - POSA) / (CAE - POSA))) for t, _c in self._caen if 0 < now - t < CAE), default=0.0)
        if velo > 0:                               # (lo de detrás, más apagado mientras tanto)
            p.fillPath(z.cont(*caja), QColor(0, 0, 0, round(135 * velo)))
        for t0, c in self._caen:
            t = now - t0
            if not 0 < t < CAE:
                continue
            pone, f = z.SUAVE(tope(t / .32)), z.IGUAL(tope((t - POSA) / (CAE - POSA)))
            x, y, w, h, r = caja
            s = mezcla(mezcla(1.0, .88, pone), .05, f)
            p.save()
            p.setOpacity(p.opacity() * tope(t / .14) * (1 - tope(f * 5 - 4)))
            p.translate(mezcla(x + w / 2, 1351.0, f * f), y + h / 2 - 90 * math.sin(math.pi * f))
            p.rotate(mezcla(-1.6 * pone, 11, f))
            p.scale(s, s)
            forma = z.cont(-w / 2, -h / 2, w, h, r)
            z.pinta(p, forma, c.pix(FOTO[2], FOTO[3], z.ESTADOS[2], self.px), -w / 2, -h / 2, w, h)
            p.fillPath(forma, QColor(0, 0, 0, round(mezcla(46 * pone, 150, tope(f * 2.5)))))          # (se va apagando según cae)
            que = getattr(c, "motivo", "")
            if que:
                self._pastilla(p, que, 0.0, h / 2 - 62, 34, z.REBOTE(tope((t - .14) / .3)))
            p.restore()
            if f > .9:
                self._bote = now

    def _pastilla(self, p, texto: str, cx: float, cy: float, px: float, k: float) -> None:
        """Una pastilla negra con texto, centrada en (cx, cy); `k`: de 0 a 1, cuánto ha salido."""
        if k <= .02:
            return
        w, h = z.ancho(texto, px) + px * 1.5, px * 1.9
        p.save()
        p.translate(cx, cy)
        p.scale(mezcla(.6, 1.0, k), mezcla(.6, 1.0, k))
        p.setOpacity(p.opacity() * tope(k))
        p.fillPath(z.cont(-w / 2, -h / 2, w, h, h / 2), QColor(NEGRO))
        tx(p, texto, 0, px * .35, px, al="cen")
        p.restore()

    def _pasa_cine(self, p, forma, caja, now, e) -> None:
        """CineSlide: las del evento caen en un montón, como en la presentación que está haciendo."""
        m = self.fotos if len(self.fotos) > 1 else self.mazo
        como = z.TAL_CUAL if m is self.fotos else e
        mo.monton(p, forma, caja, self._fase, lambda i: (m[i % len(m)], como), self.px)

    _bote = 0.0

    def _gota(self, p, now) -> None:
        """Las apartadas: una gota negra que sale de la pieza."""
        k = self.gota.en(now)
        if k <= .003:
            return
        b = math.exp(-max(0.0, now - self._bote) * 9) if self._bote and now - self._bote < .8 else 0.0
        w, h = 178 * (1 + .1 * b), 104 * (1 + .12 * b)
        cy = FOTO[1] + FOTO[3] / 2
        x = mezcla(1110.0, 1262.0, k) - (w - 178) / 2
        if k < .8:                                 # aún pegada: el cuello
            u = 1 - k / .8
            hh = 54 * u + 6
            c = QPainterPath()
            c.moveTo(1222, cy - 50 * u - 14)
            c.quadTo(1250, cy - hh * .3, x + 30, cy - 32)
            c.lineTo(x + 30, cy + 32)
            c.quadTo(1250, cy + hh * .3, 1222, cy + 50 * u + 14)
            p.fillPath(c, QColor(NEGRO))
        z.pieza(p, x, cy - h / 2, w, h, h / 2, .4)
        with Aparte(p, k * 2 - 1):
            tx(p, f"{self._n_malas:,}", x + w / 2, cy + 6, 38, al="cen")
            tx(p, "apartadas" if self._n_malas != 1 else "apartada", x + w / 2, cy + 31, 18, G1, al="cen")

    def _remata(self) -> float:
        """Desde cuándo están hechos todos los pasos y aún falta lo último (revisar, etiquetar, ordenar «Original»); 0 = no es ahora."""
        if self._ult_paso < 0 or any(s in ("wait", "run", "error") for s in self.state) or not any(s == "done" for s in self.state):
            return 0.0
        return max(self.changed) or 0.0

    def _t_paso(self, p, cur, now, caja) -> None:
        a = self.barras.en(now)
        if a <= .004:
            return
        remata = self._remata() if self.fin is None else 0.0
        with Aparte(p, a):
            if remata:                             # (prueba real del 26-dic-2026: unos 20 s con el título en blanco)
                q, k = tramo(now, remata, .22), tramo(now, remata + .1, .42)
                with Aparte(p, 1 - q):
                    tx(p, self._nombre(cur), 418, 690 - 30 * q, 46)
                with Aparte(p, k):
                    tx(p, "Terminando", 418, 690 + (1 - k) * 22, 46)
            elif cur >= 0:
                k = tramo(now, self.changed[cur] + (.1 if self._nombre_ant[0] and self.fin is None else 0), .42) if self.state[cur] == "run" else 1.0
                n, de = self._cuenta(cur)
                ad = z.ancho(de, 46) if de else 0
                nombre, (ido, t) = self._nombre(cur), self._nombre_ant
                if ido and now - t < .24:          # el de antes sube y se va, y entra el nuevo
                    q = tramo(now, t, .22)
                    with Aparte(p, 1 - q):     # (con su cuenta: antes se quitaba de golpe)
                        tx(p, ido, 418, 690 - 30 * q, 46)
                        a = tx(p, self._cuenta_ant[1], 1182, 690 - 30 * q, 46, "#6E6E76", al="der")
                        tx(p, self._cuenta_ant[0], 1182 - a, 690 - 30 * q, 46, al="der")
                with Aparte(p, k):
                    tx(p, nombre, 418, 690 + (1 - k) * 22, 46, w=764 - ad - z.ancho(n, 46) - 30)
                    if de:
                        tx(p, de, 1182, 690, 46, "#6E6E76", al="der")
                    self.rueda.pon(n, now)
                    self.rueda.pinta(p, 1182 - ad, 690, 46, al="der")
            u = (764 - 70) / 8
            for i, s in enumerate(self.state):
                X = 418 + i * (u + 10)
                g = now - self.changed[i] if s in ("done", "skip") and self.changed[i] else 9.0
                if i == self._hecho_i and now - self._hecho_t < ci.CIERRE:       # recién acabado: le llega su ✓ volando y se hincha
                    gr = 6 + (6 * ci.se_hincha(now - self._hecho_t) if T.decorative() else 0)
                else:
                    gr = 6 + (5 * math.sin(math.pi * g / .5) if g < .5 and T.decorative() else 0)
                z.barra(p, X, 725 - gr / 2, u, gr, "#1D1D20" if s == "off" else G2)
                v = 1.0 if s in ("done", "skip") else self.linea.en(now) if i == cur else 0.0
                if v > 0:
                    z.barra(p, X, 725 - gr / 2, max(6.0, u * v), gr, T.WARN if i == cur and self._tarde(cur) else BLANCO)
                if i == cur and v > 0 and caja is not None and T.decorative():
                    mo.latido(p, X + max(6.0, u * v), 725, now - self._golpe)
                luz = self._brilla(now) if i == cur else -1.0
                if luz >= 0:                       # sigue vivo, aunque la cuenta tarde en moverse
                    p.save()
                    q = QPainterPath()
                    q.addRoundedRect(QRectF(X, 722, u, 6), 3, 3)
                    p.setClipPath(q, Qt.ClipOperation.IntersectClip)
                    xl, aw = X - 30 + (u + 60) * z.IGUAL(luz), 26.0
                    g_ = QLinearGradient(xl - aw, 0, xl + aw, 0)
                    c_ = QColor("#6A6A72") if xl > X + u * v else QColor("#8C8C94")
                    g_.setColorAt(0, QColor(c_.red(), c_.green(), c_.blue(), 0))
                    g_.setColorAt(.5, c_)
                    g_.setColorAt(1, QColor(c_.red(), c_.green(), c_.blue(), 0))
                    p.fillRect(QRectF(xl - aw, 720, 2 * aw, 10), g_)
                    p.restore()
            if self.fin is None:                   # (al acabar se vacían los tiempos: lo que se va es lo último que había)
                self._pie_ult = self._pie()
            que, falta = self._pie_ult
            self.rueda_f.pon(falta, now)
            aw = self.rueda_f.pinta(p, 1182, 772, 22, G1, al="der")
            tx(p, que, 418, 772, 22, G1, w=764 - aw - 36)

    def _t_boton(self, p, now) -> None:
        """«Empezar» se estira hasta ser la barra; ya partida en ocho, la pinta `_t_paso`."""
        k = self.barras.en(now)
        if self.fin is not None or k >= 1:
            return
        x, y, w, h = self.bt.en(now)
        with Aparte(p, 1 - k):
            p.fillPath(z.cont(x, y, w, h, h / 2), QColor(BLANCO))
            a = 1 - tramo(now, self._abraza_t, .14)
            if a > 0:
                with Aparte(p, a):
                    tx(p, "Empezar", x + w / 2, y + h / 2 + 10, 29, NEGRO, al="cen")
        a = 1 - tramo(now, self._abraza_t, .12)
        if a > 0 and self.retrato is None:         # (sin él, p. ej. un evento que sigue solo)
            with Aparte(p, a):
                tx(p, self.ev_name, 408, 659, 34, w=540)

    def _t_final(self, p, now, y0) -> None:
        k = tramo(now, self.fin[3] + .4, .5)
        if k <= 0:
            return
        with Aparte(p, k):
            n = round(self.num.en(now))
            if self._fin_total:
                a = tx(p, f"{n:,}", 408, y0 + 64, 52)
                tx(p, "fotos", 408 + a + 12, y0 + 64, 26, G1)
                tx(p, self.ev_name, 408, y0 + 97, 23, G1, w=520)
            else:
                tx(p, "Listo", 408, y0 + 64, 46)
                tx(p, self.ev_name, 408, y0 + 97, 23, G1, w=520)
            tx(p, self.elapsed, 1182, y0 + 74, 34, al="der")
        duras = self._duras()
        if len(duras) > 1:
            ci.reparto(p, 418, 744, 764, duras, now - self.fin[3] - .95 if not T.reduce_motion() else 9.0)

    def _t_parado(self, p, now, x, y, w, h) -> None:
        k = tramo(now, self.fin[3] + .3, .45)
        if k <= 0:
            return
        i = next((j for j, s in enumerate(self.state) if s == "error"), self._ult_paso)
        y0 = y + (h - CAIDA[3]) / 2 + (14 if z.ancho(self.fin[2], 24) < w - 250 else 0)      # (con una línea sola, todo un poco más abajo)
        with Aparte(p, k):
            z.redondo(p, x + 104, y + h / 2, 48, G3)
            ci.hasta_aqui(p, x + 104, y + h / 2, 62, i, now - self.fin[3] - .45 if not T.reduce_motion() else 9.0, T.DANGER)
            icono(p, z.PASO_IC[i] if 0 <= i < 8 else "aviso", x + 104, y + h / 2, 48, T.DANGER, 1.5, tramo(now, self.fin[3] + .35, .8, z.IGUAL))
            x0, an = x + 184, w - 244
            titulo = self.fin[1] if z.ancho(self.fin[1], 42) <= an else self.fin[1].replace("Se detuvo en ", "").strip("«»")
            tx(p, titulo, x0, y0 + 92, 42, w=an)
            p.setFont(z.letra(24))
            p.setPen(QColor(G1))
            p.drawText(QRectF(x0, y0 + 112, an, 96), int(Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap), self.fin[2])

    def _lados(self, p, now) -> None:
        orden = (0, 3, 1, 4, 2, 5)
        if len(self.finales) > 2 and self.lados_v.b < 1:
            self.lados_v.ir(1.0, 1.35, z.recta)
        t = self.lados_v.en(now) * 1.35
        for j, c in enumerate(z.a_los_lados(self.finales)):
            k = 1.0 if T.reduce_motion() else z.REBOTE((t - j * .07) / .9)
            if k <= .01:
                continue
            i = orden[j]
            x, y, w, h, r = LADOS[i]
            x, y = mezcla(470.0 if i < 3 else 846.0, float(x), k), mezcla(210.0, float(y), k)
            with Aparte(p, min(1.0, k * 4)):
                z.pinta(p, z.cont(x, y, w, h, r), c.pix(w, h, z.TAL_CUAL, self.px), x, y, w, h)

    def _fuera(self, p, now) -> None:
        """Fuera de la pieza: el aviso (arriba), los problemas del evento (a la izquierda) y cómo cancelar."""
        texto, tono = self._el_aviso()
        self.aviso_v.ir(1.0 if texto and self.fin is None else 0.0, .5, z.REBOTE)
        if texto:
            self._aviso_txt = (texto, tono)
        k = self.aviso_v.en(now)
        if k > .01:
            texto, tono = self._aviso_txt
            w = min(1100.0, z.ancho(texto, 22) + 76)
            y = mezcla(-60.0, 6.0, k)
            z.pieza(p, 800 - w / 2, y, w, 44, 22, .3)
            z.redondo(p, 800 - w / 2 + 26, y + 22, 6, T.WARN if tono == "warn" else T.DANGER if tono == "error" else BLANCO)
            tx(p, texto, 800 - w / 2 + 46, y + 29.5, 22, w=w - 64)
        n = len(self.problems)
        if n and self.fin is None:
            cy = FOTO[1] + FOTO[3] / 2
            z.pieza(p, 160, cy - 52, 178, 104, 52, .4)
            x = 249 - (z.ancho(str(n), 38) + 42) / 2
            icono(p, "aviso", x + 16, cy - 7, 32, T.WARN)
            tx(p, str(n), x + 42, cy + 6, 38)
            tx(p, "avisos" if n != 1 else "aviso", 249, cy + 31, 18, G1, al="cen")
        if self.esc and self.fin is None:
            tx(p, "Esc tres veces para cancelar", 800, 872, 19, z.TINTA_2, al="cen")

    _aviso_txt = ("", "")

