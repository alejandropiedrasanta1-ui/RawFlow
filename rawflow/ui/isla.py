"""La interfaz nueva: el inicio, Pasos y Programas (25-dic-2026, «me gusta la 1 y la 8, combínalas» → «Constrúyela», «pero deja
en ajustes para escoger la antigua»). La de proceso, en isla_proceso.py; lo común, en isla_piezas.py.

Es una capa opaca encima del inicio de siempre, que sigue vivo debajo: esta lee de él qué hay (`Isla.lee`) y, al pulsar algo,
pulsa el botón de siempre. Así todo lo que RawFlow sabe hacer pasa por el mismo sitio con las dos, y en ⚙ › General se elige.

  Inicio     una foto tuya, grande (o una por memoria), y la pieza negra con el nombre, boda o XV y «Empezar»
  Pasos      la foto se abre en sus ocho estados: cómo queda tras cada paso, lo que tarda y su interruptor
  Programas  esas ocho tiras se cierran en ocho botones redondos
"""
from __future__ import annotations

import math
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QCompleter, QLineEdit, QWidget

from rawflow import anim
from rawflow import theme as T
from rawflow.ui import isla_cierres as ci
from rawflow.ui import isla_criba as cr
from rawflow.ui import isla_motion as mo
from rawflow.ui import isla_piezas as z
from rawflow.ui.isla_piezas import ALTO, ANCHO, BLANCO, G1, G2, G3, NEGRO, SUAVE, V, Aparte, icono, mezcla, tope, tramo, tx

FORMAS = {"vacio": (590, 404, 420, 92, 46), "solo": (360, 388, 880, 124, 62), "cerca": (530, 322, 540, 256, 92),
          "barra": (360, 586, 880, 124, 62), "pasos": (96, 66, 1408, 622, 92), "prog": (330, 104, 940, 566, 96),
          "cola": (380, 200, 840, 420, 84), "sel": (470, 330, 660, 240, 92), "criba": cr.PIEZA}
CASA = (340, 56, 920, 552, 48)                    # la foto del inicio
LADOS = tuple((x, y, 284, 248, 40) for x in (40, 1276) for y in (84, 348, 612))      # al terminar, más fotos a los lados
PILA = (-.05, .04, -.022)                         # las que asoman por detrás
TURNO_S = 8.0                                     # cada cuánto pasa a otra foto de la memoria
TRUECA = 1.0                                      # al terminar: lo que tarda la grande en cambiarse con una de los lados
VISTAS = ("inicio", "pasos", "prog", "cola")
PROG_IC = {"rawflow": "marca", "dxo": "dxo", "imagen": "ima", "bridge": "puente", "arams": "ret", "luminar": "lum",
           "cineslide": "cin", "jpegmini": "jpg"}
PROG_NOMBRE = {"rawflow": "RawFlow", "dxo": "DxO", "imagen": "Imagen", "bridge": "Bridge", "arams": "Retouch4me", "luminar": "Luminar",
               "cineslide": "CineSlide", "jpegmini": "JPEGmini"}
PROG_PASO = {"rawflow": 0, "dxo": 1, "imagen": 3, "bridge": 8, "arams": 4, "luminar": 5, "cineslide": 6, "jpegmini": 7}      # qué le hace a la foto (isla_motion.sena)
OLA_PROG = (1.0, .1, 1.5)                         # Programas, al abrirse: cuándo empieza cada uno a enseñarlo, cada cuánto el siguiente y lo que dura
MIRA_MS = 110                                     # cada cuánto se mira cómo está lo de debajo
SENA_S = .55                                      # lo que tarda cada tira de Pasos en quedarse con su seña


@dataclass(frozen=True)
class Estado:
    """Lo que hay que enseñar. Dos iguales = no hay nada que mover."""
    modo: str = "vacio"                           # vacio · lee · listo · cola · evento · final · sel
    n: int = 0                                    # fotos elegidas (leyendo: las que van)
    tiempo: float = 0.0                           # lo que tardará, en segundos
    memorias: tuple = ()                          # (clave, nombre, fotos, elegida)
    boton: str = "Empezar"
    vale: bool = False                            # ¿se puede pulsar?
    tipo: str = ""
    nombre: str = ""                              # lo que va tras la fecha
    fecha: str = ""
    titulo: str = ""                              # el evento del que se habla (al reintentar o al terminar)
    acciones: tuple = ()                          # (clave, icono, palabra, encendida)
    aviso: str = ""
    grave: bool = False
    falta: str = ""                               # «Falta: Imagen AI»
    version: str = ""                             # hay una RawFlow nueva
    off: tuple = ()                               # pasos apagados con su interruptor
    fuera: tuple = ()                             # …y los que por eso (o por este equipo) tampoco se hacen
    nunca: tuple = ()                             # los que este equipo no puede hacer
    tiempos: tuple = ()
    en_cola: int = 0
    cola: tuple = ()                              # (nombre, fotos, segundos, de dónde) de cada evento que espera
    nota: str = ""                                # lo que dice la cola, en pausa
    criba: str = ""                               # Modo selección: la fase de su animación


def corta(v: str) -> str:
    """La versión, sin su cola de ceros ni de números que no dicen nada: «1.29.3.0» → «1.29.3»."""
    ps = re.sub(r"[^\d.]", "", str(v or "")).strip(".").split(".")[:3]
    while len(ps) > 2 and ps[-1].strip("0") == "":
        ps.pop()
    return ".".join(ps)


class Isla(QWidget):
    llega = Signal(str, object, object)           # (de qué tanda, cuál, su Cara) desde su hilo
    prog_listo = Signal(object)
    _criba_avisa = Signal()                       # (desde el hilo de la Selección: ya hay otra foto lista)

    def __init__(self, mw, padre: QWidget):
        super().__init__(padre)
        self.setObjectName("isla")
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("RawFlow")
        self.mw = mw
        self.e = Estado()
        self.vista, self.modo, self.escribe = "inicio", "vacio", False
        ahora = time.monotonic()
        self.t_nace, self.t_vista, self.t_modo, self.t_mos = ahora, ahora, ahora, 0.0
        self.pz = V(tuple(float(v) for v in FORMAS["vacio"]))
        self.cap = {k: V(0.0) for k in ("vacio", "lee", "barra", "sel", "pasos", "prog", "cola")}
        self.cap["vacio"].pon(1.0)
        self.muelle = V((0.0,))                    # (la barra de abajo: cuál está elegida)
        self.sale, self.pila, self.tono, self.enc = V(0.0), V(0.0), V(0.0), V(0.0)      # foto fuera, las de detrás, color, por encima de la pieza
        self.tiras = [V((0.0,) * 6) for _ in range(8)]
        self.t_img, self.t_ab, self.t_redondo, self.t_a = V(0.0), V(0.0), V(0.0), V(0.0)
        self.en_tiras = False
        self.apaga = [V(0.0) for _ in range(8)]
        self.cuenta = V(0.0)                       # el número que sube (leyendo, y las finales)
        self.boton_w = V(232.0)
        self.tipo_v = {"Boda": V(0.0), "XV años": V(0.0)}
        self.cuadros: dict[str, dict] = {}         # memoria → su foto y su sitio
        self.portadas: dict[str, list[z.Cara]] = {}
        self.muestra: list[z.Cara] = []
        self.finales: list[z.Cara] = []
        self._tanda, self._pedido = 0, {}
        self.baraja_t = 0.0
        self.progs: list[dict] | None = None
        self._prog_t, self._prog_busca = 0.0, False
        self.pasa_t = -9.0                         # cuándo empezó a pasar a la siguiente
        self.golpes: dict[str, float] = {}         # clave → cuándo se pulsó (el corazón late, la corona salta, el engranaje gira)
        self.t_guino = -9.0                        # «Pon la memoria»: cuándo empezó a enseñarlo (entra una memoria y salen sus fotos)
        self.t_trueca, self.trueca_j = -9.0, 0     # al terminar: cuándo empezó la grande a cambiarse con una de los lados, y con cuál
        self.de_cola: dict[str, z.Cara | None] = {}      # una foto de cada evento que espera (None: pedida, o no hay)
        self.fila_v: dict[str, V] = {}             # …y su sitio en el inicio, cuando solo hay cola
        self.mir = V((0.0, 0.0))                   # hacia dónde está el ratón (de -1 a 1): las fotos se corren un pelo, cada una según lo lejos que esté
        self.vuela = None                          # la foto del evento que va camino de la cola (None: ninguna; se dibuja)
        self.instala = ("", -9.0)                  # el programa que se acaba de instalar, y cuándo
        self.baja_v = V(0.0)                       # …y, mientras, cuánto lleva bajado (0..1)
        self._acaba: tuple | None = None           # (cuál, si estaba, si tenía versión nueva, veces mirado) del que acaba de terminar
        self.t_cuenta = self.t_num = 0.0           # cuándo empezó la cuenta atrás, y cuándo salió el número que va
        self.t_mini: dict[int, float] = {}         # Pasos: cuándo hace cada tira lo de su programa (isla_motion.mini)
        self.con_sena: set[int] = set()            # …y las que ya la hicieron: tienen puesta su seña
        self.redibuja = (-1, 0.0)                  # Programas: qué icono se dibuja otra vez, y cuándo empezó
        self._sig = 0
        self.t_tecla, self.t_activo = 0.0, ahora   # la última tecla, y el último movimiento por aquí
        self.suelta_v, self.suelta_n = V(0.0), ""  # arrastrando algo encima
        self.px = 1.0                              # píxeles de verdad por cada uno del lienzo (lo pone cada pintada)
        self.panel: tuple | None = None            # Ajustes está abierto: la pieza ocupa su sitio
        self.oculta, self.vela_v = V(0.0), V(0.0)  # la barra de abajo, escondida; y todo aclarado detrás de un aviso
        self.engrane: dict | None = None           # el de Ajustes, de la barra a su título (o de vuelta): de dónde a dónde, y desde cuándo
        self.r_total, self.r_n = z.Rueda(), z.Rueda()
        self.zonas: list[tuple] = []               # (forma, clave, qué hacer)
        self.sobre, self.baja, self.foco = "", "", ""
        self.toque: dict[str, V] = {}
        self._fondo = None
        self._ultimo = 0.0
        self.edit = QLineEdit(self)
        self.edit.setObjectName("islaNombre")
        self.edit.setFrame(False)
        self.edit.setAccessibleName("Nombre del evento")
        self.edit.setPlaceholderText("Pon el nombre")
        self.edit.setAcceptDrops(False)
        self.edit.textEdited.connect(self._escrito)
        self.edit.returnPressed.connect(self._enter)
        self.edit.hide()
        self.caja_cv = QWidget(self)               # (la animación de la Selección de la interfaz antigua: aquí solo da los datos, a isla_criba)
        self.caja_cv.hide()
        self.criba = cr.Criba(mw.cullview, self._de_la_criba, self._criba_avisa.emit, self._apartada)
        oculto = mw.cullview.isHidden()
        mw.cullview.setParent(self.caja_cv)
        mw.cullview.setVisible(not oculto)
        self._nombres = None
        self.llega.connect(self._foto_llega)
        self.prog_listo.connect(self._progs_llegan)
        self._criba_avisa.connect(self._anda)
        self.reloj = anim.frame_timer(self, 16, self._tic)
        self.vigia = QTimer(self, interval=MIRA_MS, timeout=self.mira)
        self.turno = QTimer(self, interval=int(TURNO_S * 1000), timeout=self._turno)

    # ------------------------------------------------------------------ medidas
    @property
    def k(self) -> float:
        return min(self.width() / ANCHO, self.height() / ALTO, 1.5) or 1.0

    @property
    def ox(self) -> float:
        return (self.width() - ANCHO * self.k) / 2

    @property
    def oy(self) -> float:
        return (self.height() - ALTO * self.k) / 2

    def _a_px(self, r) -> QRectF:
        k = self.k
        return QRectF(self.ox + r[0] * k, self.oy + r[1] * k, r[2] * k, r[3] * k)

    # ------------------------------------------------------------------ qué hay debajo
    def lee(self) -> Estado:
        """Cómo está RawFlow ahora mismo, de lo que ya dice el inicio de siempre."""
        mw = self.mw

        def ve(w) -> bool:
            return w is not None and w.isVisibleTo(mw) and not anim.leaving(w)
        from rawflow.pipeline import effective_off
        nunca = tuple(i for i, (sw, _n) in getattr(mw, "menu_switches", {}).items() if not sw.isEnabled())
        off = tuple(sorted(mw.steps_off))
        comun = dict(falta=mw.ready_chip.text().lstrip("● ").strip() if ve(mw.ready_chip) and mw.ready_chip.objectName() == "chipWarn" else "",
                     version=mw.btn_update.text().strip() if ve(mw.btn_update) else "", off=off,
                     fuera=tuple(sorted(set(effective_off(mw.steps_off)) | set(nunca))), nunca=nunca,
                     en_cola=len(getattr(mw, "night_queue", ()) or ()), nota=getattr(mw, "_queue_note", "") or "",
                     cola=tuple((j.nombre, j.n, round(j.est_s), j.origen) for j in getattr(mw, "night_queue", ()) or ()))
        if mw.sel_mode():
            fase = mw.cullview.phase or ""
            acc = tuple((c, ic, t, False) for w, c, ic, t in ((mw.cancel, "cancel", "equis", "Parar"), (mw.open_btn, "open_btn", "carp", "Carpeta"),
                                                              (mw.bad_btn, "bad_btn", "foto", "Revisar")) if ve(w))
            return Estado(modo="sel", titulo=mw.lobby_title.text(), aviso=(re.sub(r"^Selección IA: analizando.*", "", mw.status.full().strip()) if fase else mw.lobby_sub.text()), criba=fase,
                          acciones=acc if fase else (), **comun)
        texto, tipo_nombre = mw.name_edit.text(), ""
        tipo_nombre, resto = mw._split_kind(texto)
        m = mw.DATE_RE.match(resto)
        fecha = m.group(0).strip() if m else ""
        nombre = (resto[m.end():] if m else resto).lstrip()
        comun.update(tipo=tipo_nombre, nombre=nombre, fecha=fecha)
        avisa = mw.status.full().strip() if hasattr(mw.status, "full") else mw.status.text().strip()
        acc = []
        for w, clave, ic, palabra in ((mw.cancel, "cancel", "equis", "No empezar"),      # («2 eventos»: fuera, lo pidió el 26-dic-2026)
                                      (mw.queue_btn, "queue_btn", "cola", "A la cola"), (mw.new_btn, "new_btn", "mas", "Nuevo"),
                                      (mw.bad_btn, "bad_btn", "foto", "Malas")):
            if ve(w):
                acc.append((clave, ic, palabra, False))
        if not ve(mw.go) and not ve(mw.lobby_bar) and (ve(mw.retry) or ve(mw.open_btn)):
            final = not ve(mw.retry)
            if final:
                if ve(mw.after_row):
                    for clave, ic, palabra in (("ba", "partida", "Antes"), ("pres", "cin", "Verla"), ("new", "mas", "Nuevo")):
                        if not mw.after_btns[clave].isHidden():
                            acc.append(("after:" + clave, ic, palabra, False))
            elif ve(mw.open_btn):
                acc.append(("open_btn", "carp", "Carpeta", False))
            total = 0
            for c in getattr(mw.fichas, "fichas", ()) or ():
                if len(c) > 2 and c[2]:
                    total = int(re.sub(r"\D", "", c[0]) or 0)
            partes = [x.strip() for x in avisa.split(" · ")[2:]] if final else [avisa]
            b = mw.retry if not final else mw.open_btn
            corto = "Abrir" if final else re.split(r" desde | el evento|  ·  ", b.text())[0].strip() or "Seguir"
            return Estado(modo="final" if final else "evento", n=total, titulo=mw.lobby_title.text().strip("«» "), boton=corto, vale=b.isEnabled(),
                          acciones=tuple(acc[:4]), aviso="   ".join(p for p in partes if p), grave=not final, **comun)
        leyendo = any(mw.cards[c].selected for c in mw.scanners if c in mw.cards)
        mem = tuple((c, (t.drive.label or t.drive.mountpoint or "").strip(), len(mw.results.get(c) or ()) or t.found, bool(t.selected))
                    for c, t in mw.cards.items())
        n = sum(x[2] for x in mem if x[3])
        disco = getattr(mw, "space_line", None)
        if disco is not None and ve(disco) and getattr(disco, "color", "") in (T.WARN, T.DANGER):
            aviso, grave = getattr(disco, "_texto", ""), disco.color == T.DANGER
            m = re.match(r"(.+?):?  ·  (.+?) libres(?:  ·  faltan ~(.+))?$", aviso)
            if m:                                   # (1-ene-2027) los dos, dichos igual: «C:  ·  193.3 GB libres  ·  faltan ~9.0 GB» no se entendía
                aviso = f"No cabe en {m[1]}: faltan {m[3]} (quedan {m[2]})" if m[3] else f"Queda poco sitio en {m[1]}: {m[2]}"
        else:
            aviso, grave = avisa, avisa.startswith("⚠")
        if (re.search(r"\d [KMGT]?B  ·  ", aviso) and "libres" not in aviso or aviso == "Analizando memorias…" or aviso.endswith("activado otra vez.")
                or aviso.startswith("Autoejecutar: memoria")
                or aviso in mw.STEP_OFF_TXT.values()):
            aviso = ""                              # (lo que ya se ve: cuánto ocupa y tarda, en la pieza; los pasos apagados, en Pasos)
        texto_b = mw.go.text()
        boton = texto_b.split("  ·  ")[0].strip().rstrip("…") or "Empezar"
        if boton.startswith("Empieza solo en"):
            boton = "Empieza en " + re.sub(r"\D", "", boton)
        modo = "lee" if leyendo else "listo" if n and mem else "cola" if mw.go.isEnabled() else "vacio"
        return Estado(modo=modo, n=n, tiempo=float(getattr(mw, "_lobby_total", 0.0) or 0.0), memorias=mem, boton=boton, vale=mw.go.isEnabled(),
                      acciones=tuple(acc), aviso=aviso, grave=grave,
                      tiempos=tuple(round(float(x)) for x in (getattr(mw, "_lobby_est", None) or ())), **comun)

    def mira(self) -> None:
        if not self.isVisible():
            return
        try:
            e = self.lee()
        except (RuntimeError, AttributeError, KeyError):      # (la ventana, a medio montar o cerrándose)
            return
        if e != self.e:
            self._aplica(e)
        elif self.modo == "lee" and self._modo_de(e) != self.modo:
            self._aplica(e)
        pb = self.mw.probbtn
        if pb.isHidden() == (pb.unseen > 0):       # (los problemas, a la vista solo si hay alguno sin ver; la lista entera, en ⚙ › Soporte)
            pb.setVisible(pb.unseen > 0)
        for c in self.cuadros:                     # (la memoria se ve antes de que acabe de leerse: su foto, en cuanto se sepan sus archivos)
            self._pide_portadas(c)
        if self.vista == "prog":
            self._mira_trabajo()
        if self.e.criba and self.criba.toca(time.monotonic()):
            self._anda()

    def _modo_de(self, e: Estado) -> str:
        """El modo que se ENSEÑA: tras leer la memoria espera (como mucho 1,2 s) a que llegue su foto, y sin memoria se puede ir
        escribiendo el nombre."""
        if e.modo == "listo" and self.modo in ("lee", "vacio", "nombre") and not self._foto_de(e) and time.monotonic() - self.t_listo < 1.2:
            return "lee"
        if e.modo in ("vacio", "cola") and (self.escribe or e.modo == "cola"):
            return "nombre"
        return "vacio" if e.modo == "cola" else e.modo

    t_listo = t_lee = t_onda = 0.0
    t_cola = -9.0                                 # cuándo se puso el último evento a la cola

    def _foto_de(self, e: Estado):
        for c, _n, _k, sel in e.memorias:
            if sel and self.portadas.get(c):
                return self.portadas[c][0]
        return None

    def _aplica(self, e: Estado) -> None:
        ant, self.e = self.e, e
        ahora = self.t_activo = time.monotonic()
        if e.modo == "listo" and ant.modo != "listo":
            self.t_listo = ahora
        if e.boton.startswith("Empieza en") and not ant.boton.startswith("Empieza en"):
            self.t_cuenta = ahora
        if e.boton.startswith("Empieza en") and e.boton != ant.boton:
            self.t_num = ahora
        if e.memorias != ant.memorias:
            self._memorias()
        if e.modo != "vacio" and e.modo != "cola":
            self.escribe = False
        if e.cola != ant.cola:
            self._pide_cola()
            if len(e.cola) > len(ant.cola) and self.vista == "inicio" and T.decorative():
                self.t_cola, self.vuela = ahora, self._foto_de(ant) or self._foto_de(e)
            if self.vista == "cola":
                self.pz.ir(self._caja("cola"), .55) if e.cola else self.ve("inicio")
        if e.n != ant.n:
            self.cuenta.ir(float(e.n), .9 if e.modo == "final" else .35, z.SUAVE)
        for t, v in self.tipo_v.items():
            v.ir(1.0 if e.tipo == t else 0.0, .3)
        for i in range(8):
            self.apaga[i].ir(1.0 if i in e.fuera else 0.0, .35)
            if i in ant.fuera and i not in e.fuera and self.vista == "pasos" and T.decorative():
                self.t_mini[i] = ahora + .2        # (al encenderlo, lo enseña)
        puesto = False
        if e.modo in ("final", "evento") and (ant.modo != e.modo or ant.titulo != e.titulo):
            suyas = [c for c in getattr(self.mw.runscreen, "finales", ()) if e.modo == "final" and self._es_del_evento(c)]
            if suyas:                              # la pantalla de proceso acaba de enseñarlas: siguen ahí, no vuelven a entrar
                self.finales, puesto = suyas, True
                self._tanda += 1
            else:
                self._pide_finales(e.modo)
        if not self.edit.hasFocus() or e.nombre.strip() != self.edit.text().strip():
            if e.nombre != self.edit.text():
                self.edit.setText(e.nombre)
        modo = self._modo_de(e)
        if modo != self.modo or e.criba != ant.criba:
            self._cambia_modo(modo)
        self._ancho_boton()
        if puesto and self.vista == "inicio":
            for v in self._vivos():
                v.pon(v.b)
            self.t_mos = self.t_modo = ahora - 9
        if self.vista != "inicio" and (e.boton.startswith("Empieza en") and ant.boton != e.boton or e.modo in ("final", "evento") and ant.modo != e.modo):
            self.ve("inicio")                      # (va a empezar sola, o acaba de terminar: que se vea, mires lo que mires)
        for c in [c for c in self.portadas if c not in self.cuadros]:
            del self.portadas[c]
        self.setAccessibleDescription(f"{e.modo}. {e.titulo or e.nombre}. {e.aviso}".strip(". "))
        self._anda()

    # ------------------------------------------------------------------ formas
    def _forma(self) -> str:
        if self.panel:
            return "panel"
        if self.vista != "inicio":
            return self.vista
        m = self.modo
        if m == "sel":
            return "criba" if self.e.criba else "sel"
        if m == "evento":
            return "barra" if self.finales else "solo"
        if m == "nombre" and self._fila():
            return "barra"
        return {"vacio": "vacio", "nombre": "solo", "lee": "cerca"}.get(m, "barra")

    def _capa(self) -> str:
        if self.panel:
            return ""
        if self.vista != "inicio":
            return self.vista
        return {"nombre": "barra", "listo": "barra", "evento": "barra", "final": "barra"}.get(self.modo, self.modo)

    def _caja(self, forma: str) -> tuple:
        """El sitio de esa forma (la cola, tan alta como eventos tenga; Ajustes, donde se abra)."""
        if forma == "panel" and self.panel:
            return self.panel
        if forma == "cola":
            alto = 176.0 + 82 * min(6, max(1, len(self.e.cola)))
            return (360.0, 400 - alto / 2, 880.0, alto, 84.0)
        return tuple(float(v) for v in FORMAS[forma])

    def _posa(self, d: float = z.DUR, espera: float = 0.0) -> None:
        """La pieza va a su forma, y lo que dice cambia con ella."""
        self.pz.ir(self._caja(self._forma()), d, espera=espera)
        capa = self._capa()
        for c, v in self.cap.items():
            v.ir(1.0, .34, espera=espera + .34) if c == capa else v.ir(0.0, .12, z.recta)

    def _panel_en(self, r) -> tuple:
        p, k = self.mapFromGlobal(r.topLeft()), self.k
        return ((p.x() - self.ox) / k, (p.y() - self.oy) / k, r.width() / k, r.height() / k, 40 / k)

    def sigue_panel(self, r) -> None:
        """Ajustes cambió de sitio con la ventana: la pieza, detrás de él en el mismo cuadro."""
        if self.panel is None or self.panel == (caja := self._panel_en(r)):
            return
        self.panel = caja
        self.pz.pon(caja)
        self._anda()
        self.update()

    def abre_panel(self, r) -> None:
        """La pieza crece hasta `r` (un QRect de la pantalla): ahí se va a abrir Ajustes. Lo demás se recoge."""
        self.panel = self._panel_en(r)
        self._posa(.52)
        self.sale.ir(0.0, .34, z.IGUAL)
        self.pila.ir(0.0, .16)
        self.t_a.ir(0.0, .2)
        self.oculta.ir(1.0, .4)
        self.foco = ""
        self._anda()

    def cierra_panel(self) -> None:
        if self.panel is None:
            return
        self.panel = None
        self._posa(.7)
        if self.vista == "inicio" and self._hay_foto():
            self.sale.ir(1.0, .75, espera=.06)
            self.pila.ir(1.0 if self.modo == "listo" else 0.0, .5, z.REBOTE, .7)
        elif self.vista in ("pasos", "prog"):
            self.t_a.ir(1.0, .35, espera=.22)
        self.oculta.ir(0.0, .55, z.REBOTE, .18)
        if self.engrane is not None and T.decorative():
            self.engrane.update(t=time.monotonic(), va=False)
        self._anda()

    GIRA_S = (.5, .36)                             # lo que tarda el engranaje en volver a la barra, y en llegar a su título

    def vuela_engrane(self, eje, lado: float, pm, rotulo, sitio) -> None:
        """(1-ene-2027) Mientras la pieza crece hasta ser Ajustes se veía un cuarto de segundo en negro. Ahora el engranaje de la barra sube rodando hasta su título,
        y el título sale de él. `eje`, `sitio`: dónde quedan, en la pantalla; `pm`, `rotulo`: sus dibujos de verdad, para que el cambio no se note."""
        if not T.decorative():
            self.engrane = None
            return
        k = self.k
        a = lambda q: ((q.x() - self.ox) / k, (q.y() - self.oy) / k)                     # noqa: E731
        self.engrane = {"t": time.monotonic(), "va": True, "a": a(self.mapFromGlobal(eje)), "lado": lado / k, "pm": pm, "rotulo": rotulo,
                        "sitio": (*a(self.mapFromGlobal(sitio.topLeft())), sitio.width() / k, sitio.height() / k)}
        self._anda()

    def _rueda(self, ahora: float) -> bool:
        """¿Va el engranaje de camino ahora mismo? (entonces no está en la barra)"""
        return self.engrane is not None and ahora - self.engrane["t"] < self.GIRA_S[self.engrane["va"]] + .5 * self.engrane["va"]

    def _t_engrane(self, p, ahora: float) -> None:
        if not self._rueda(ahora):
            return
        g = self.engrane
        dura = self.GIRA_S[g["va"]]
        t = tope((ahora - g["t"]) / dura)
        u = z.IGUAL(t) if g["va"] else 1 - z.IGUAL(t)                                      # 0, en la barra; 1, en el título
        ms = self._muelles()
        bx, by = 800 - 33.5 * (len(ms) - 1) + ms.index("ajustes") * 67, 822 + (0 if g["va"] else self._baja_muelle() * self.oculta.en(ahora))
        tx_, ty = g["a"]
        mx, my = mezcla(bx, 800.0, .5), mezcla(by, ty, .62)                                # sube por el medio y luego se va a su rincón
        x = (1 - u) ** 2 * bx + 2 * u * (1 - u) * mx + u * u * tx_
        y = (1 - u) ** 2 * by + 2 * u * (1 - u) * my + u * u * ty
        lado = mezcla(28.0, g["lado"], u) * (1 + 1.5 * math.sin(math.pi * u))
        cambia = tope((u - .25) / .4)
        z.redondo(p, x, y, lado * .95, NEGRO)                                              # la gota en la que viaja: solo se nota fuera de la pieza y de la barra
        if cambia < 1:
            with Aparte(p, 1 - cambia):
                icono(p, "ajustes", x, y, lado, z.color("#8A8A92", BLANCO, tope(u / .2)), giro=-360 * u)
        if cambia > 0:
            p.save()
            p.setOpacity(cambia)
            p.translate(x, y)
            p.rotate(-360 * u)
            p.drawPixmap(QRectF(-lado / 2, -lado / 2, lado, lado), g["pm"], QRectF(g["pm"].rect()))
            p.restore()
        if g["va"] and (a := tope((ahora - g["t"] - dura * .74) / .2)) > 0:           # el título, desde el engranaje hacia la derecha
            rx, ry, rw, rh = g["sitio"]
            p.save()
            p.setClipRect(QRectF(rx, ry, rw * SUAVE(a), rh))
            p.setOpacity(a)
            p.drawPixmap(QRectF(rx - 14 * (1 - SUAVE(a)), ry, rw, rh), g["rotulo"], QRectF(g["rotulo"].rect()))
            p.restore()

    def vela(self, on: bool) -> None:
        self.vela_v.ir(1.0 if on else 0.0, .3)
        self._anda()

    def _hay_foto(self) -> bool:
        return self.modo == "listo" or self.modo in ("final", "evento") and bool(self.finales) or bool(self._fila())

    def _cambia_modo(self, modo: str) -> None:
        antes, self.modo = self.modo, modo
        ahora = self.t_modo = time.monotonic()
        foto = self._hay_foto()
        if modo == "lee":
            self.t_lee = ahora
        if antes == "vacio" and modo in ("lee", "listo") and self.vista == "inicio" and T.decorative():
            self.t_onda = ahora
        if modo == "final":
            self.t_mos = ahora + .2
        if foto and not self.panel:
            if self.sale.b < 1:
                self.sale.ir(1.0, .9, espera=.05)
                c = self._foto_de(self.e)
                if antes in ("lee", "vacio", "nombre") and c is not None and self.vista == "inicio":
                    self.baraja_t = ahora + .1
            self.pila.ir(1.0 if modo == "listo" else 0.0, .5, z.REBOTE, .75)
        elif not foto:
            self.pila.ir(0.0, .2)
            self.sale.ir(0.0, .55, z.IGUAL)
        self.tono.ir(1.0 if modo in ("final", "evento") else 0.0, .5)
        if self.vista == "inicio":
            self._posa()
        if modo == "nombre":
            QTimer.singleShot(420, self, self._enfoca)

    def ve(self, vista: str) -> None:
        """A otra pantalla: la foto se abre en ocho, las ocho se cierran en botones, y vuelta."""
        if vista == self.vista or vista not in VISTAS:
            return
        antes, self.vista = self.vista, vista
        ahora = self.t_vista = time.monotonic()
        self.muelle.ir((float(self._muelles().index(vista)),), .42)
        self.foco = ""
        if vista == "prog":
            self._pide_progs()
        if vista == "pasos" and T.decorative():    # al abrirse, una ola: cada tira enseña lo que hace su programa
            self.t_mini = {i: ahora + 1.0 + k * mo.MINI_CADA for k, i in enumerate(i for i in range(8) if i not in self.e.fuera)}
            self.con_sena.clear()
            self._sig = 0
        if vista in ("pasos", "prog"):
            if not self.en_tiras:
                self._tiras_desde_casa(ahora)
            self.en_tiras = True
            for i, v in enumerate(self.tiras):
                r = self._tira_pasos(i) if vista == "pasos" else self._tira_prog(i)
                v.ir(tuple(float(x) for x in r), .82, espera=i * .006 if vista == "pasos" else (i % 4 + (i > 3)) * .012)
            self.t_a.ir(1.0, .2)
            self.t_ab.ir(1.0, .5)
            self.enc.ir(1.0, .2, z.recta)
            self.t_redondo.ir(1.0 if vista == "prog" else 0.0, .8)
            self.t_img.ir(0.0 if vista == "prog" else 1.0, .38, z.IGUAL, .1 if vista == "prog" else 0.0)
            self._posa(espera=.0 if vista == "pasos" else .08)
        else:
            if self.en_tiras:
                casa = self._casa_en(ahora)
                for i, v in enumerate(self.tiras):
                    v.ir(self._tira_casa(i, casa), .8, espera=(7 - i) * .01)
                self.t_img.ir(1.0, .2)
                self.t_ab.ir(0.0, .6)
                self.t_redondo.ir(0.0, .7)
                self.enc.ir(0.0, .45, SUAVE, .12)
                if not self._hay_foto():
                    self.t_a.ir(0.0, .3, espera=.1)
                QTimer.singleShot(0 if T.reduce_motion() else 900, self, self._fin_tiras)
            self._posa(espera=.1 if antes != "cola" else 0.0)
        if vista == "cola":
            self.sale.ir(0.0, .5, z.IGUAL)
        elif antes == "cola" and self._hay_foto():
            self.sale.ir(1.0, .8)
        con_pila = vista == "inicio" and self.modo == "listo"
        self.pila.ir(1.0 if con_pila else 0.0, .5 if con_pila else .16, z.REBOTE if con_pila else SUAVE, .6 if con_pila else 0.0)
        self._anda()

    def _fin_tiras(self) -> None:
        if self.vista in ("pasos", "prog"):
            return
        if any(v.vivo(time.monotonic()) for v in self.tiras):          # (fuiste y volviste deprisa: aún no han llegado)
            QTimer.singleShot(60, self, self._fin_tiras)
            return
        self.en_tiras = False
        self._anda()

    def _casa_en(self, ahora: float) -> tuple:
        """Dónde está ahora lo que se abre en tiras: las fotos del inicio o, sin ellas, la propia pieza."""
        if self._hay_foto():
            rs = [c["r"].b for c in self.cuadros.values()] if self.modo == "listo" and self.cuadros else [CASA]
            x, y = min(r[0] for r in rs), min(r[1] for r in rs)
            return (x, y, max(r[0] + r[2] for r in rs) - x, max(r[1] + r[3] for r in rs) - y, 48)
        x, y, w, h, r = FORMAS["vacio"] if self.vista == "inicio" else self.pz.en(ahora)
        return (x + 20, y + 10, w - 40, h - 20, 20)

    def _tiras_desde_casa(self, ahora: float) -> None:
        casa = self._casa_en(ahora)
        for i, v in enumerate(self.tiras):
            v.pon(self._tira_casa(i, casa))
        self.t_ab.pon(0.0)
        self.t_redondo.pon(0.0)
        self.t_img.pon(1.0)
        self.t_a.pon(1.0 if self._hay_foto() else 0.0)
        self.enc.pon(0.0)

    @staticmethod
    def _tira_casa(i: int, c) -> tuple:
        w = c[2] / 8
        return (c[0] + i * w, float(c[1]), w + (.4 if i < 7 else 0.0), float(c[3]), float(c[4]) if i == 0 else 0.0, float(c[4]) if i == 7 else 0.0)

    @staticmethod
    def _tira_pasos(i: int) -> tuple:
        return (148 + i * 164.5, 176, 152.5, 304, 30, 30)

    @staticmethod
    def _centro_prog(i: int) -> tuple:
        return 447.5 + (i % 4) * 235, 227 + (i // 4) * 250      # (1-ene-2027: el mismo aire arriba que abajo; la fila de abajo rozaba el borde)

    def _tira_prog(self, i: int) -> tuple:
        x, y = self._centro_prog(i)
        return (x - 62, y - 62, 124, 124, 62, 62)

    # ------------------------------------------------------------------ memorias y sus fotos
    def _memorias(self) -> None:
        """Una foto por memoria; con dos o más se reparten el sitio y se elige pulsándolas."""
        mem = self.e.memorias
        n = len(mem)
        for c in [c for c in self.cuadros if c not in {m[0] for m in mem}]:
            del self.cuadros[c]
            self._pedido.pop(c, None)
        total = {1: 920, 2: 1100, 3: 1260}.get(n, 1400)
        w = (total - 14 * (n - 1)) / max(1, n)
        for i, (c, _nom, _k, sel) in enumerate(mem):
            r = (800 - total / 2 + i * (w + 14), 56.0, w, 552.0, 48.0)
            q = self.cuadros.get(c)
            if q is None:
                q = self.cuadros[c] = {"r": V(r), "sel": V(1.0 if sel else 0.0)}
            q["r"].ir(r, .7)
            q["sel"].ir(1.0 if sel else 0.0, .3)
            self._pide_portadas(c)

    def _pide_portadas(self, clave: str) -> None:
        fs = self.mw.results.get(clave) or ()
        if not fs or self._pedido.get(clave) == (len(fs), fs[0].path):
            return
        self._pedido[clave] = (len(fs), fs[0].path)
        n = len(fs)
        orden = [.42, .12, .68, .27, .85, .55, .05, .95] if n >= 8 else [i / max(1, n) for i in range(n)]
        rutas = [fs[min(n - 1, int(n * q))].path for q in orden]
        self.portadas.pop(clave, None)
        self._lee_fotos("mem:" + clave, rutas)

    def _pide_cola(self) -> None:
        """Una foto de cada evento que espera: la que ya se enseñaba de su memoria o, si no, una de sus archivos."""
        js = list(getattr(self.mw, "night_queue", ()) or ())
        for n in [n for n in self.de_cola if n not in {j.nombre for j in js}]:
            del self.de_cola[n]
            self.fila_v.pop(n, None)
        for j in js:
            if j.nombre in self.de_cola:
                continue
            self.de_cola[j.nombre] = next((ls[0] for k in j.keys if (ls := self.portadas.get(k))), None)
            if self.de_cola[j.nombre] is None:
                def busca(j=j):
                    from rawflow import core
                    fs = [f.path for f in j.files] or sorted(p for p in (Path(j.dest) / core.RAW_SUBFOLDER).glob("*.*") if p.suffix.lower() in (".jpg", ".dng", ".nef", ".arw", ".cr2", ".cr3", ".raf"))
                    return [fs[int(len(fs) * .42)]] if fs else []
                self._lee_fotos("cola:" + j.nombre, busca)

    def _fila(self) -> list:
        """Sin memoria puesta y con eventos esperando: los tres primeros, para enseñarlos en vez de un hueco. [(nombre, fotos, Cara)]"""
        if self.modo != "nombre" or self.e.modo != "cola":
            return []
        ls = [(n, k, c) for n, k, *_ in self.e.cola[:3] if (c := self.de_cola.get(n)) is not None]
        return ls if len(ls) == min(3, len(self.e.cola)) else []      # (todas o ninguna: de una en una, saltaban de sitio)

    def _es_del_evento(self, c: z.Cara) -> bool:
        d = getattr(self.mw, "_open_target", None)
        try:
            return bool(d) and Path(str(c.clave)).parent == Path(d)
        except (TypeError, ValueError):
            return False

    def _pide_finales(self, modo: str) -> None:
        mw = self.mw
        ev = getattr(mw, "last_event", None)
        final = getattr(mw, "_open_target", None) if modo == "final" else None
        self.finales = []
        self._tanda += 1
        tanda = f"fin:{self._tanda}"

        def busca():
            rutas = []
            try:
                sitios = [Path(final)] if final else []
                if ev:
                    from rawflow import core
                    from rawflow.runscreen import THUMB_DIRS
                    sitios += [Path(ev, *d.split("/")) for d in THUMB_DIRS] + [Path(ev) / core.RAW_SUBFOLDER]
                exts = {".jpg", ".jpeg", ".dng", ".nef", ".arw", ".cr2", ".cr3", ".raf"}
                for s in sitios:
                    if s.is_dir():
                        js = sorted(p for p in s.iterdir() if p.suffix.lower() in exts and not p.name.startswith("."))
                        if js:
                            n = len(js)
                            rutas = [js[int(n * q)] for q in (.42, .08, .24, .33, .58, .71, .88)] if n >= 7 else js
                            break
            except OSError:
                pass
            return rutas
        self._lee_fotos(tanda, busca)

    def _lee_fotos(self, tanda: str, rutas) -> None:
        def trabaja():
            for i, r in enumerate(rutas() if callable(rutas) else rutas):
                if getattr(self.mw, "_cerrada", False):
                    return
                c = z.cara_de(r, 1700 if i == 0 or tanda.startswith("fin:") else 1000)       # (al terminar, todas pasan por el centro)
                if c is None:
                    continue
                try:
                    self.llega.emit(tanda, str(r), c)
                except RuntimeError:               # (RawFlow se cerró)
                    return
        threading.Thread(target=trabaja, daemon=True, name="isla-fotos").start()

    @Slot(str, object, object)
    def _foto_llega(self, tanda: str, cual, c) -> None:
        if tanda.startswith("mem:"):
            clave = tanda[4:]
            if clave not in self.cuadros:
                return
            ls = self.portadas.setdefault(clave, [])
            if ls and c.tumbada and not ls[0].tumbada:         # (la grande, mejor apaisada)
                ls.insert(0, c)
            else:
                ls.append(c)
            if self.modo != self._modo_de(self.e):
                self._cambia_modo(self._modo_de(self.e))
            if ls[0] is c:
                self._prepara(c, 0)
        elif tanda.startswith("trueca:"):
            self._ya_trueca(tanda, cual, c)
        elif tanda.startswith("cola:"):
            self.de_cola[tanda[5:]] = c
            if self.modo == "nombre":
                self._cambia_modo(self.modo)
        elif tanda == f"fin:{self._tanda}":
            if self.finales and c.tumbada and not self.finales[0].tumbada:
                self.finales.insert(0, c)
            else:
                self.finales.append(c)
            if len(self.finales) == 1 and self.modo in ("final", "evento"):
                self._cambia_modo(self.modo)
        self._anda()

    def _prepara(self, c: z.Cara, i: int) -> None:
        """Sus ocho estados, hechos uno a uno y sin prisa, para que Pasos se abra sin tirones la primera vez."""
        px = self.k * self.devicePixelRatioF()
        if not self._movido(time.monotonic()):
            if i < 8:
                c.pix(304 * CASA[2] / CASA[3], 304, self._estado_de(i), px, .5 if i == 0 else 0.0)
            else:
                ls = self.portadas.get(next(iter(self.cuadros), "")) or []
                if len(ls) > i - 7:
                    ls[i - 7].pix(CASA[2], CASA[3], z.GRIS, px)
            i += 1
        if i < 10 and c is self._foto_de(self.e):
            QTimer.singleShot(40, self, lambda: self._prepara(c, i))

    def retrato(self) -> tuple | None:
        """Cómo se ve ahora, y qué sitio ocupa en el lienzo: la pantalla de proceso sale de aquí."""
        if not self.isVisible() or T.reduce_motion():
            return None
        return self.grab(), QRectF(-self.ox / self.k, -self.oy / self.k, self.width() / self.k, self.height() / self.k)

    def fotos_para_el_proceso(self) -> list:
        """Las que ya se han leído de la memoria: la pantalla de proceso empieza con ellas."""
        for c, _n, _k, sel in self.e.memorias:
            if sel and self.portadas.get(c):
                return list(self.portadas[c])
        return []                                  # (26-dic-2026: antes, las finales del evento ANTERIOR; las de este las lee la pantalla)

    def _cara_tiras(self) -> z.Cara | None:
        c = self._foto_de(self.e) if self.modo == "listo" else self.finales[0] if self.finales and self.modo in ("final", "evento") else None
        if c is None and (fila := self._fila()):
            c = fila[0][2]
        if c is None:
            if not self.muestra:
                self.muestra = z.de_muestra(1)
            c = self.muestra[0] if self.muestra else None
        return c

    # ------------------------------------------------------------------ el nombre
    def _escrito(self, texto: str) -> None:
        """Lo que se escribe va detrás de la fecha, como siempre: «Boda - 25 dic 2026 Ana y Luis»."""
        self.t_tecla = self.t_activo = time.monotonic()
        mw = self.mw
        tipo, resto = mw._split_kind(mw.name_edit.text())          # (de lo que hay AHORA, no de la última mirada)
        m = mw.DATE_RE.match(resto)
        nuevo = f"{m.group(0).strip()} {texto}" if m else texto
        mw.name_edit.setText(f"{tipo} - {nuevo}" if tipo else nuevo)
        mw._name_typed(mw.name_edit.text())
        self._sugiere()
        self._letra_nombre()
        self.mira()

    def _sugiere(self) -> None:
        from PySide6.QtCore import QStringListModel
        if self._nombres is None:
            self._nombres = QStringListModel(self)
            c = QCompleter(self._nombres, self)
            c.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            c.popup().setObjectName("rfCompleter")
            c.popup().setStyleSheet("QListView#rfCompleter { background:#000000; border:1px solid #2A2A2E; border-radius:12px; font-size:15px;"
                                    " color:#FFFFFF; } QListView#rfCompleter::item { padding:7px 12px; }"
                                    "QListView#rfCompleter::item:selected { background:#2A2A2E; color:#FFFFFF; }")
            c.activated.connect(lambda t: self._escrito(str(t)))
            self.edit.setCompleter(c)
        ls = [x for x in self.mw._recent_names() if x]
        if ls != self._nombres.stringList():
            self._nombres.setStringList(ls)

    def _enter(self) -> None:
        if self.mw.go.isEnabled() and self.modo in ("listo", "nombre"):
            self.mw._start()

    def _enfoca(self) -> None:
        if self.edit.isVisible() and not self.edit.hasFocus():       # (ya escribiendo, el cursor se queda donde lo tengas)
            self.edit.setFocus()
            self.edit.end(False)

    def _sitio_nombre(self, y0: float) -> tuple:
        """El renglón del nombre: del borde a los botones de boda y XV."""
        return 408.0, y0 + 20, 1220.0 - self.boton_w.b - 590.0, 52.0

    def _letra_nombre(self) -> float:
        t = self.edit.text() or self.edit.placeholderText()
        w = self._sitio_nombre(0)[2] - 10
        px = 40.0
        while px > 26 and z.ancho(t, px) > w:
            px -= 2
        self._px_nombre = px
        n = max(1, round(px * self.k))
        if n != self._px_edit:                     # (por estilo: el de la aplicación le pone 13 px a todo y manda sobre setFont)
            self._px_edit = n
            self.edit.setStyleSheet(f"QLineEdit#islaNombre {{ background: transparent; border: none; padding: 0; margin: 0; color: #FFFFFF;"
                                    f" font-family: '{z.familia()}'; font-size: {n}px; font-weight: 500; letter-spacing: {-.025 * n:.2f}px;"
                                    " selection-background-color: #FFFFFF; selection-color: #000000; }"
                                    "QLineEdit#islaNombre:focus { border: none; }")
        return px

    _px_nombre, _px_edit = 40.0, 0

    def _quita_edit(self) -> None:
        """Esconderlo sin que Qt le pase el foco a otra cosa por su cuenta."""
        if self.edit.hasFocus():
            self.setFocus()
        self.edit.hide()
        self.foco = ""

    def _pon_edit(self, ahora: float) -> None:
        """El cuadro de texto de verdad, solo con la pieza quieta en su sitio (mientras se mueve, el nombre va pintado)."""
        quieto = (self.vista == "inicio" and not self.panel and self.modo in ("listo", "nombre") and not self.pz.vivo(ahora) and self.cap["barra"].en(ahora) >= .999
                  and not self.mw.countdown_left)
        if quieto:
            self._letra_nombre()
            r = self._a_px(self._sitio_nombre(self.pz.b[1])).toRect()
            if self.edit.geometry() != r:
                self.edit.setGeometry(r)
            if self.edit.isHidden():
                self.edit.show()
                if self.isActiveWindow() or self.mw.isActiveWindow():
                    self._enfoca()
        elif not self.edit.isHidden():
            self._quita_edit()

    def _de_la_criba(self) -> list:
        """Las fotos de la carpeta que se está mirando (desde un hilo), por si la IA aún no manda ninguna."""
        from rawflow import descartar
        cull = getattr(self.mw, "cull", None)
        return sorted(d / n for d, ns in descartar.groups(getattr(cull, "dropped", None) or {}).items() for n in ns)

    def abre_al_acabar(self, carpeta: Path, vez: int | None = None, hasta: float = 0.0) -> None:
        """Abre `carpeta` cuando la Selección suelta termine de enseñar lo que hizo (o ya, si no se ve). Si mientras tanto empieza otra, no."""
        from rawflow import core
        ahora = time.monotonic()
        if vez is None:
            self.criba.toca(ahora)
            vez, hasta = self.criba.vez, ahora + 20
        if vez != self.criba.vez:
            return
        if not self.isVisible() or T.reduce_motion() or self.criba.acabada(ahora) or ahora > hasta:
            core.reveal_in_file_manager(carpeta)
            return
        QTimer.singleShot(250, self, lambda: self.abre_al_acabar(carpeta, vez, hasta))

    def _apartada(self, nombre: str) -> Path | None:
        """Dónde dejó la Selección suelta esa foto (desde un hilo)."""
        from rawflow import descartar
        cull = getattr(self.mw, "cull", None)
        for xs in (getattr(cull, "dropped", None) or {}).values():
            for x in xs:
                d = Path(x) if Path(x).is_dir() else Path(x).parent
                if (q := d / descartar.DIR_NAME / nombre).is_file():
                    return q
        return None

    # ------------------------------------------------------------------ programas
    def _pide_progs(self, fresco: bool = False) -> None:
        if self._prog_busca or (self.progs is not None and not fresco and time.monotonic() - self._prog_t < 20):
            return
        self._prog_busca = True

        def trabaja():
            out = []
            try:
                from rawflow import programas_admin as pa
                for st in pa.status_all():
                    nueva, otra = False, ""
                    try:
                        que, dice = pa.check_update(st) if st.installed else ("no", "")
                        nueva = que == "nueva"
                        otra = m.group(1) if nueva and (m := re.search(r"→ ([\d.]+)", dice)) else ""
                    except Exception:  # noqa: BLE001
                        pass
                    out.append({"k": st.prog.key, "hay": bool(st.installed), "nueva": nueva, "st": st, "v": corta(st.version), "otra": corta(otra)})
            except Exception:  # noqa: BLE001  (sin poder mirar el equipo: solo los nombres)
                pass
            try:
                self.prog_listo.emit(out)
            except RuntimeError:
                pass
        threading.Thread(target=trabaja, daemon=True, name="isla-programas").start()

    @Slot(object)
    def _progs_llegan(self, ls) -> None:
        self._prog_busca, self._prog_t = False, time.monotonic()
        self.progs = list(ls)
        if self._acaba:                            # ¿ha quedado instalado (o al día) el que acaba de terminar? Si es que sí, que se vea
            k, hay, nueva, n = self._acaba
            d = self._prog(list(PROG_IC).index(k))
            if d["hay"] and (not hay or nueva and not d["nueva"]):
                self._acaba, self.instala = None, (k, time.monotonic())
            elif n < 2:
                self._acaba = (k, hay, nueva, n + 1)
                QTimer.singleShot(700, self, lambda: self._pide_progs(True))
            else:
                self._acaba = None
        self._anda()

    def _prog(self, i: int) -> dict:
        claves = list(PROG_IC)
        k = claves[i]
        if k == "rawflow":
            from rawflow import __version__
            return {"k": k, "hay": True, "nueva": bool(self.e.version), "st": None, "v": corta(__version__), "otra": corta(re.sub(r"[^\d.]", "", str(self.e.version or "")))}
        return next((p for p in self.progs or () if p["k"] == k), {"k": k, "hay": self.progs is None, "nueva": False, "st": None})

    def _pulsa_prog(self, i: int) -> None:
        mw, d = self.mw, self._prog(i)
        if d["k"] == "rawflow":
            (mw.btn_update.click() if d["nueva"] else mw._check_update_now())
            return
        mw._ensure_programs()
        t = mw.programs_page.tiles.get(d["k"])
        if t is not None and not t.st.installed and not t.st.rest:
            mw.programs_page.ask_install(t.st)
            self._pide_progs(True)
            return
        mw._open_menu("programas")
        t = mw.programs_page.tiles.get(d["k"])
        if t is not None:
            QTimer.singleShot(420, t, t.toggle_details)

    _trabaja = ""

    def _mira_trabajo(self) -> None:
        pg = getattr(self.mw, "programs_page", None)
        w = getattr(pg, "working", None) or ""
        if w != self._trabaja:
            if self._trabaja and not w and T.decorative():
                d = next((p for p in self.progs or () if p["k"] == self._trabaja), None)
                self._acaba = (d["k"], d["hay"], d["nueva"], 0) if d else None
            self._trabaja = w
            self.baja_v.pon(0.0)
            self._pide_progs(True)
            self._anda()
        if w and (f := self._bajado(w)) > 0 and abs(f - self.baja_v.b) > .004:
            self.baja_v.ir(f, .6, SUAVE)

    def _bajado(self, k: str) -> float:
        """Cuánto lleva bajado ese programa, según su fila de ⚙ › Programas; 0 si no se sabe (abriendo, instalando…)."""
        b = getattr((getattr(getattr(self.mw, "programs_page", None), "tiles", None) or {}).get(k), "bar", None)
        try:
            return b.value() / b.maximum() if b is not None and b.maximum() > 1 else 0.0
        except RuntimeError:                       # (la fila se rehízo)
            return 0.0

    # ------------------------------------------------------------------ lo que pasa solo
    def _turno(self) -> None:
        """Cada 8 s, si la estás mirando y no escribes: otra foto de la memoria; o, sin ella, la tarjetita recuerda qué hay que hacer."""
        ahora = time.monotonic()
        if not T.decorative() or self.panel or not self.window().isActiveWindow() or self.window().isMinimized() or self.suelta_v.b:
            return
        if ahora - self.t_activo > 120:            # (nadie la mira hace un rato: que descanse el equipo)
            return
        if self.vista in ("pasos", "prog"):        # el siguiente enseña otra vez lo suyo
            if ahora - self.t_vista > 6:
                hay = [i for i in range(8) if self.vista == "prog" or i not in self.e.fuera]
                i = hay[self._sig % len(hay)] if hay else 0
                self._sig += 1
                if self.vista == "pasos":
                    self.t_mini[i] = ahora
                else:
                    self.redibuja = (i, ahora)
                self._anda()
            return
        if self.vista != "inicio":
            return
        if self.modo == "vacio":
            self.t_guino = ahora
            self._anda()
        elif self.modo == "listo" and not self.e.boton.startswith("Empieza en") and ahora - self.t_tecla > 5:
            self._otra()
        elif self.modo == "final":
            self._trueca()

    def _trueca(self) -> None:
        """Terminado: la grande y una de los lados se cambian el sitio."""
        n = len(z.a_los_lados(self.finales))
        hay = [j for j in range(1, n + 1) if self.finales[j].tumbada]
        if not hay or self.t_trueca > 0 or self.en_tiras or self._movido(time.monotonic()):
            return
        j = next((j for j in hay if j > self.trueca_j), hay[0])
        tanda, px, lado = f"trueca:{self._tanda}", self.px, LADOS[(0, 3, 1, 4, 2, 5)[j - 1]]

        def prepara(grande=self.finales[0], otra=self.finales[j]):       # (los recortes, antes de empezar: si no, el primer cuadro da un tirón)
            for c in (grande, otra):
                for q in (lado[2:4], CASA[2:4]):
                    c.prepara(*q, z.TAL_CUAL, px)
            try:
                self.llega.emit(tanda, j, otra)
            except RuntimeError:                   # (RawFlow se cerró)
                pass
        threading.Thread(target=prepara, daemon=True, name="isla-trueca").start()

    def _ya_trueca(self, tanda: str, j: int, otra) -> None:
        if tanda != f"trueca:{self._tanda}" or self.modo != "final" or self.en_tiras or self.t_trueca > 0 or not (j < len(self.finales) and self.finales[j] is otra):
            return
        self.trueca_j, self.t_trueca = j, time.monotonic()
        QTimer.singleShot(0 if T.reduce_motion() else round(TRUECA * 1000) + 20, self, self._trocada)

    def _trocada(self) -> None:
        if self.t_trueca <= 0:
            return
        self.t_trueca = -9.0
        ls, j = self.finales, self.trueca_j
        if j < len(ls):
            ls[0], ls[j] = ls[j], ls[0]
        self._anda()

    def _pinta_trueque(self, p, ahora: float) -> None:
        """La grande encoge hasta el hueco que deja la otra, y la otra crece hasta su sitio, por delante."""
        k = z.IGUAL(tope((ahora - self.t_trueca) / TRUECA))
        lado = LADOS[(0, 3, 1, 4, 2, 5)[self.trueca_j - 1]]
        for c, de, a in ((self.finales[0], CASA, lado), (self.finales[self.trueca_j], lado, CASA)):
            x, y, w, h, r = mezcla(tuple(float(v) for v in de), tuple(float(v) for v in a), k)
            y -= 34 * math.sin(math.pi * k) * (1 if a is CASA else -1)
            z.sombra(p, x + 14, y + 12, w - 28, h - 28, r, .42 * (k if a is CASA else 1 - k), 70, 28)
            forma = z.cont(x, y, w, h, r)
            for q, op in (((lado[2], lado[3]), 1.0), ((CASA[2], CASA[3]), k if a is CASA else 1 - k)):      # (un recorte se deshace en el otro)
                with Aparte(p, op):
                    pm = c.pix(*q, z.TAL_CUAL, self.px)
                    s = max(w / q[0], h / q[1])
                    z.pinta(p, forma, pm, x + (w - q[0] * s) / 2, y + (h - q[1] * s) / 2, q[0] * s, q[1] * s)

    def _otra(self) -> None:
        """La foto se va a un lado y la que asomaba detrás pasa delante."""
        ls = self.portadas.get(next(iter(self.cuadros), "")) or []
        if len(self.cuadros) != 1 or len(ls) < 4 or self._pasando(time.monotonic()) or self.en_tiras or self.sale.en(time.monotonic()) < 1:
            return
        self.pasa_t = time.monotonic()
        self.turno.start()
        QTimer.singleShot(0 if T.reduce_motion() else 760, self, self._paso_otra)
        self._anda()

    def _pasando(self, ahora: float) -> bool:
        return self.pasa_t > 0

    def _paso_otra(self) -> None:
        if self.pasa_t <= 0:
            return
        self.pasa_t = -9.0
        ls = self.portadas.get(next(iter(self.cuadros), ""))
        if ls:
            ls.append(ls.pop(0))
            self._prepara(ls[0], 0)
        self._anda()

    def suelta(self, on: bool, cuantas: str = "") -> None:
        """Arrastras algo por encima: la pieza se abre para que lo sueltes."""
        self.suelta_n = cuantas or (self.suelta_n if not on else "")
        self.suelta_v.ir(1.0 if on else 0.0, .5 if on else .3, z.REBOTE if on else SUAVE)
        self._anda()

    # ------------------------------------------------------------------ el reloj
    def _anda(self) -> None:
        if self.isVisible() and not self.reloj.isActive():
            self.reloj.start()
        self.update()

    def _vivos(self):
        yield from (self.mir, self.pz, self.muelle, self.sale, self.pila, self.tono, self.enc, self.t_img, self.t_ab, self.t_redondo, self.t_a, self.cuenta,
                    self.boton_w, self.suelta_v, self.oculta, self.vela_v)
        yield from self.cap.values()
        yield from self.tiras
        yield from self.apaga
        yield from self.tipo_v.values()
        yield from self.toque.values()
        for q in self.cuadros.values():
            yield q["r"]
            yield q["sel"]

    def _movido(self, ahora: float) -> bool:
        return (any(v.vivo(ahora) for v in self._vivos()) or ahora - self.t_vista < (OLA_PROG[0] + 7 * OLA_PROG[1] + OLA_PROG[2] + .1 if self.vista == "prog" else 1.35) or ahora - self.t_modo < 1.2 or ahora < self.t_mos + 1.4
                or ahora < self.baraja_t + 1.0 or ahora - self.t_onda < 1.6 or ahora - self.t_nace < 1.2 or self.pasa_t > 0
                or self.modo == "vacio" and self.vista == "inicio" and not self.panel and ahora - self.t_guino < ci.ESPERA
                or ahora - self.t_cola < ci.VUELO + 1.0 or ahora - self.instala[1] < 2.3 or self.t_trueca > 0
                or self._rueda(ahora) or self.r_total.vivo(ahora) or self.r_n.vivo(ahora) or any(ahora - t < .95 for t in self.golpes.values())
                or self.vista == "pasos" and any(ahora < t + mo.MINI + SENA_S + .05 for t in self.t_mini.values()) or ahora - self.redibuja[1] < .95)

    def _late(self) -> bool:
        """Lo que se mueve mientras se espera: leer la memoria y un programa instalándose."""
        return T.decorative() and (self.modo == "lee" and self.vista == "inicio" or self.vista == "prog" and bool(self._trabaja)
                                   or self.e.boton.startswith("Empieza en") or self.suelta_v.b > 0
                                   ) or bool(self.e.criba) and self.vista == "inicio" and self.criba.viva(time.monotonic())

    def _tic(self) -> None:
        ahora = time.monotonic()
        if not self.isVisible() or not (self._movido(ahora) or self._late()):
            self.reloj.stop()
        self.update()

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        self.vigia.start()
        self.turno.start()
        if self.modo == "vacio" and T.decorative():
            self.t_guino = time.monotonic() + .9   # (nada más abrirse ya enseña qué hay que hacer; luego, cada TURNO_S)
            self._anda()
        QTimer.singleShot(0, self, self.mira)

    def hideEvent(self, e):  # noqa: N802
        super().hideEvent(e)
        self.vigia.stop()
        self.turno.stop()
        self.reloj.stop()

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self._fondo = None
        self._quita_edit()
        self.update()

    def changeEvent(self, e):  # noqa: N802
        super().changeEvent(e)
        if e.type() == QEvent.Type.EnabledChange:
            self.update()

    # ------------------------------------------------------------------ ratón y teclas
    def _en(self, pos) -> str:
        q = QPointF((pos.x() - self.ox) / self.k, (pos.y() - self.oy) / self.k)
        for forma, clave, _f in reversed(self.zonas):
            if forma.contains(q):
                return clave
        return ""

    def _sobre(self, clave: str) -> None:
        if clave == self.sobre:
            return
        for c, a in ((self.sobre, 0.0), (clave, 1.0)):
            if c:
                self.toque.setdefault(c, V(0.0)).ir(a, .18)
        self.sobre = clave
        self.setCursor(Qt.CursorShape.PointingHandCursor if clave else Qt.CursorShape.ArrowCursor)
        self._anda()

    def mouseMoveEvent(self, e):  # noqa: N802
        self.t_activo = time.monotonic()
        self._sobre(self._en(e.position()))
        if self.vista == "inicio" and not self.panel and self._hay_foto() and not self.en_tiras and T.decorative():
            a, b = (tope(2 * v / max(1, lado) - 1, -1, 1) for v, lado in ((e.position().x(), self.width()), (e.position().y(), self.height())))
            if abs(a - self.mir.b[0]) + abs(b - self.mir.b[1]) > .02:
                self.mir.ir((a, b), .9)
                self._anda()

    def leaveEvent(self, e):  # noqa: N802
        self._sobre("")
        if self.mir.b != (0.0, 0.0):
            self.mir.ir((0.0, 0.0), .9)
            self._anda()
        super().leaveEvent(e)

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self.baja = self._en(e.position())
            self.foco = ""
            self._anda()

    def mouseReleaseEvent(self, e):  # noqa: N802
        c, self.baja = self.baja, ""
        self._anda()
        if c and c == self._en(e.position()):
            self.pulsa(c)

    def pulsa(self, clave: str) -> None:
        f = next((f for _p, c, f in reversed(self.zonas) if c == clave), None)
        if f is not None:
            self.golpes = {c: t for c, t in self.golpes.items() if time.monotonic() - t < 1}
            self.golpes[clave] = time.monotonic()
            f()
            QTimer.singleShot(0, self, self.mira)

    def se_pulsa(self, pos) -> bool:
        """(titlebar) ¿En ese punto hay algo que se pulsa? Si no, de ahí se arrastra la ventana."""
        return bool(self._en(QPointF(pos)))

    def focusNextPrevChild(self, sig: bool) -> bool:  # noqa: N802
        cs = [c for _p, c, _f in self.zonas]
        if self.edit.isVisible():
            cs.insert(next((i for i, c in enumerate(cs) if c.startswith("tipo:")), 0), "nombre")
        if not cs:
            return True
        ahora_en = "nombre" if self.edit.hasFocus() else self.foco
        i = (cs.index(ahora_en) + (1 if sig else -1)) % len(cs) if ahora_en in cs else 0 if sig else len(cs) - 1
        if cs[i] == "nombre":
            self.foco = ""
            self.edit.setFocus()
        else:
            self.setFocus()
            self.foco = cs[i]
        self._anda()
        return True

    def keyPressEvent(self, e):  # noqa: N802
        k = e.key()
        if self.foco and k in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            return self.pulsa(self.foco)
        if k == Qt.Key.Key_Escape and self.vista != "inicio":
            return self.ve("inicio")
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.vista == "inicio":
            return self._enter()
        t = e.text()
        if self.vista == "inicio" and t and t.isprintable() and not e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            if self.modo == "vacio":                # escribir sin más ya es ponerle nombre (aunque no haya memoria)
                self._a_escribir()
            if self.modo in ("nombre", "listo"):
                self.edit.setText(self.edit.text() + t)
                self._escrito(self.edit.text())
                return None
        return super().keyPressEvent(e)

    def _a_escribir(self) -> None:
        self.escribe = True
        self._cambia_modo(self._modo_de(self.e))
        self._anda()

    def _fecha(self) -> None:
        mw = self.mw
        mw._pick_date()
        pop = getattr(mw, "_cal_pop", None)
        if pop is not None:
            r = self._a_px(self.pz.b)
            g = self.mapToGlobal(r.topLeft().toPoint())
            scr = (self.screen()).availableGeometry()
            pop.move(max(scr.left() + 8, g.x() + 30), max(scr.top() + 8, g.y() - pop.height() - 8))

    def _tipo(self, t: str) -> None:
        foco = self.edit.hasFocus()
        self.mw._kind_clicked(t)
        if foco or self.edit.isVisible():
            QTimer.singleShot(0, self, self._enfoca)

    def _accion(self, clave: str) -> None:
        mw = self.mw
        b = mw.after_btns[clave[6:]] if clave.startswith("after:") else getattr(mw, clave)
        b.click()

    def _boton(self) -> None:
        mw = self.mw
        {"evento": mw.retry, "final": mw.open_btn}.get(self.modo, mw.go).click()

    def _memoria(self, clave: str) -> None:
        c = self.mw.cards.get(clave)
        if c is not None:
            c.set_selected(not c.selected)
            c.toggled.emit(c.drive.key, c.selected)

    def _llave(self, i: int) -> None:
        self.mw._menu_step(i, i in self.mw.steps_off)

    # ------------------------------------------------------------------ pintar
    def _desde(self, clave: str) -> float:
        """Hace cuánto se pulsó (99 si no hace poco)."""
        return self._ahora - self.golpes[clave] if clave in self.golpes and T.decorative() else 99.0

    def _zona(self, forma: QPainterPath, clave: str, f) -> float:
        """Apunta una zona que se pulsa. → cuánto crece ahora mismo (el ratón encima, o hundida)."""
        self.zonas.append((forma, clave, f))
        v = self.toque.get(clave)
        s = 1.0 + .035 * (v.en(self._ahora) if v is not None else 0.0)
        return s * (.95 if self.baja == clave and self.sobre == clave else 1.0)

    def _ancho_boton(self) -> None:
        self.boton_w.ir(max(232.0, min(380.0, z.ancho(self.e.boton, 29) + 84)), .3)

    def paintEvent(self, ev):  # noqa: N802
        self._ahora = ahora = time.monotonic()
        if not self.edit.isHidden() and self.edit.geometry().contains(ev.rect()):
            p = QPainter(self)                     # solo parpadea el cursor del nombre: debajo, el negro de la pieza
            p.fillRect(ev.rect(), QColor(NEGRO))
            p.end()
            return
        self._pon_edit(ahora)
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.TextAntialiasing)
        if self._fondo is None or self._fondo.size() != self.size():
            self._fondo = z.fondo(self.width(), self.height())
        p.drawPixmap(0, 0, self._fondo)
        self.zonas = []
        self._cabecera(p)
        p.translate(self.ox, self.oy)
        p.scale(self.k, self.k)
        self.px = self.k * self.devicePixelRatioF()
        # las fotos, la pieza y, según el momento, las tiras por delante o por detrás de ella
        enc = self.enc.en(ahora) if self.en_tiras else 0.0
        self._lados(p, ahora)
        if self.en_tiras:
            if enc < 1:
                if self._hay_foto():
                    c = self._casa_en(ahora)
                    if len(self.cuadros) == 1:
                        self._asoman(p, ahora, c, next(iter(self.cuadros)))
                    z.sombra(p, c[0] + 14, c[1] + 12, c[2] - 28, c[3] - 28, c[4], .42 * (1 - tope(self.t_ab.en(ahora) * 1.6)), 70, 28)
                self._pinta_tiras(p, ahora)
        else:
            self._fotos(p, ahora)
        x, y, w, h, r = self.pz.en(ahora)
        na = tramo(ahora, self.t_nace, .7, z.REBOTE)
        if na < 1:
            x, y, w, h = x + w * (1 - na) / 2, y + h * (1 - na) / 2, w * na, h * na
        self._gotas(p, ahora)
        if self.e.criba and self.vista == "inicio":
            self.criba.lados(p, ahora, (x, y, w, h), self.cap["sel"].en(ahora))
        if ahora - self.t_onda < 1.6:              # llegó la memoria
            mo.onda(p, x, y, w, h, r, (ahora - self.t_onda) / 1.6)
        va = self.cap["vacio"].en(ahora) * na
        if va > .004 and T.decorative() and 0 < ahora - self.t_guino < ci.ESPERA:
            with Aparte(p, va):
                ci.espera(p, x + w / 2, y, ahora - self.t_guino)
            g = 14 * ci.traga(ahora - self.t_guino) * va
            z.pieza(p, x - g, y - g * .25, w + 2 * g, h + g * .5, r)
        else:
            z.pieza(p, x, y, w, h, r)
        self._capas(p, ahora, (x, y, w, h, r), na, ("barra",))
        if self.en_tiras and enc > 0:
            p.save()
            p.setClipRect(QRectF(-400, -400, 2400, mezcla(self.FILO, 860.0, enc) + 400))
            self._pinta_tiras(p, ahora)
            p.restore()
        self._capas(p, ahora, (x, y, w, h, r), na, ("vacio", "lee", "sel", "pasos", "prog", "cola"))
        if self.e.criba and self.vista == "inicio":
            self.criba.encima(p, ahora, (x, y, w, h), self.cap["sel"].en(ahora))
        self._renglon(p, ahora)
        self._muelle(p, ahora)
        self._t_engrane(p, ahora)
        if (s := ahora - self.t_cola) < ci.VUELO and "cola" in (ms := self._muelles()):
            r5 = tuple(float(v) for v in CASA[:4])
            ci.a_la_cola(p, r5, (800 - 33.5 * (len(ms) - 1) + ms.index("cola") * 67, 822.0), s,
                         self.vuela.pix(CASA[2], CASA[3], z.GRIS, self.px) if self.vuela is not None else None)
        elif self.vuela is not None:
            self.vuela = None
        self._t_suelta(p, ahora)
        vk = self.vela_v.en(ahora)
        if vk > 0:
            p.save()
            p.resetTransform()
            p.fillRect(self.rect(), QColor(238, 238, 242, round(165 * vk)))
            p.restore()
        if self.foco:
            forma = next((f for f, c, _ in self.zonas if c == self.foco), None)
            if forma is None:
                self.foco = ""
            else:
                b = forma.boundingRect().adjusted(-6, -6, 6, 6)
                p.setPen(QPen(QColor("#7A7A82"), 3))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(z.cont(b.x(), b.y(), b.width(), b.height(), min(b.width(), b.height()) / 2))
        p.end()

    def _capas(self, p, ahora: float, caja, na: float, cuales) -> None:
        """Lo que dice la pieza ahora (y lo que decía, mientras se desvanece)."""
        x, y, w, h, r = caja
        for capa in cuales:
            a = self.cap[capa].en(ahora) * na
            if a <= .004:
                continue
            y0 = y
            if capa == "barra":
                if self.cap[capa].b > 0:
                    self._y_barra = y
                else:                              # (yéndose: donde estaba, sin subir con la pieza)
                    y0 = self._y_barra
            p.save()
            p.setClipPath(z.cont(x, y, w, h, r))
            p.setOpacity(a)
            getattr(self, "_t_" + capa)(p, ahora, x, y0, w, h, a > .6 and self.cap[capa].b > 0)
            p.restore()

    _y_barra = 586.0
    FILO = 586.0                                   # el borde de arriba de la barra: por debajo, la pieza tapa la foto

    # ---- arriba: la marca y lo que haya que saber
    def _alto_marca(self) -> float:
        return max(30.0, min(40.0, 40 * self.k * 1.1))

    def eje_cabecera(self) -> float:
        """A qué altura (en píxeles) va el centro del logo: ahí van también — ▢ ✕."""
        return 14.0 + self._alto_marca() / 2

    def _cabecera(self, p: QPainter) -> None:
        """(en píxeles, no en el lienzo: a la altura de — ▢ ✕)"""
        p.save()
        alto = self._alto_marca()
        x, y = 18.0, 14.0
        p.fillPath(z.cont(x, y, alto, alto, alto * .31), QColor(NEGRO))
        icono(p, "marca", x + alto / 2, y + alto / 2, alto * .74, BLANCO, 1.9, tramo(self._ahora, self.t_nace + .15, .95, z.IGUAL))
        x += alto + 10
        for clave, texto, ic, f in (("falta", self.e.falta, "aviso", lambda: self.ve("prog")),
                                    ("version", self.e.version, "sube", self.mw.btn_update.click)):
            if texto:
                w = z.ancho(texto, 13) + 44
                forma = z.cont(x, y + (alto - 30) / 2, w, 30, 15)
                k = self.k
                enlienzo = forma.translated(-self.ox, -self.oy)
                from PySide6.QtGui import QTransform
                self.zonas.append((QTransform().scale(1 / k, 1 / k).map(enlienzo), clave, f))
                p.fillPath(forma, QColor("#1C1C1F" if self.sobre == clave else NEGRO))
                icono(p, ic, x + 17, y + alto / 2, 15, T.WARN if clave == "falta" else BLANCO, 1.9)
                tx(p, texto, x + 30, y + alto / 2 + 4.6, 13)
                x += w + 8
        p.restore()

    # ---- las fotos
    def _fotos(self, p: QPainter, ahora: float) -> None:
        s = self.sale.en(ahora)
        if s <= .002:
            return
        if self.t_trueca > 0 and self.trueca_j < len(self.finales):
            return self._pinta_trueque(p, ahora)
        if fila := self._fila():
            return self._pinta_fila(p, ahora, fila, s)
        if self.modo in ("final", "evento") or (not self.cuadros and self.finales):
            cajas = [(CASA, self.finales[0] if self.finales else None, 1.0, "")]
        else:
            cajas = [(q["r"].en(ahora), (self.portadas.get(c) or [None])[0], q["sel"].en(ahora), c) for c, q in self.cuadros.items()]
        if not cajas:
            return
        ls = self.portadas.get(cajas[0][3]) or []
        desde = (612.0, 350.0, 376.0, 200.0, 60.0)      # sale de detrás de la pieza
        if len(cajas) == 1 and s > .9:
            self._asoman(p, ahora, cajas[0][0], cajas[0][3])
        tono = self.tono.en(ahora)
        varias = len(cajas) > 1
        for r5, cara, sel, clave in cajas:
            fin = tuple(float(v) for v in r5)
            x, y, w, h, r = mezcla(desde, fin, s)
            if not varias:
                mx, my = self.mir.en(ahora)
                x, y = x + 7 * mx * s, y + 4 * my * s
            if self.baraja_t and ahora < self.baraja_t + .95 and not varias:      # pasan las de la memoria hasta quedarse la suya
                q = 1 - (1 - tope((ahora - self.baraja_t) / .95)) ** 2
                if len(ls) > 2:
                    cara = ls[(len(ls) - 1 - int(q * (len(ls) - .01))) % len(ls)]
            with Aparte(p, min(1.0, s * 3)):
                forma = z.cont(x, y, w, h, r)
                z.sombra(p, x + 14, y + 12, w - 28, h - 28, r, .42 * (.4 + .6 * sel), 70, 28)
                if not varias and self.modo == "listo" and s >= 1 and len(ls) > 3:
                    self._zona(forma, "foto", self._otra)
                if self.pasa_t > 0 and not varias and len(ls) > 3 and s >= 1:
                    self._pasa_foto(p, ahora, (x, y, w, h, r), ls)
                    continue
                if cara is None:
                    p.fillPath(forma, QColor("#CFCFD6"))
                else:
                    a = p.opacity()
                    if tono < 1:
                        z.pinta(p, forma, cara.pix(fin[2], fin[3], z.GRIS, self.px), x, y, w, h)
                    if tono > 0:
                        p.setOpacity(a * tono)
                        z.pinta(p, forma, cara.pix(fin[2], fin[3], z.TAL_CUAL, self.px), x, y, w, h)
                        p.setOpacity(a)
                if not varias and self.e.boton.startswith("Empieza en") and T.decorative() and (nu := re.sub(r"\D", "", self.e.boton)):
                    mo.cuenta_atras(p, forma, (x, y, w, h, r), int(nu), ahora - self.t_num, ahora - self.t_cuenta)
                if sel < 1:
                    p.fillPath(forma, QColor(236, 236, 240, round(205 * (1 - sel))))
                if varias and s > .95:             # con varias, cada una dice cuál es, y se pulsa para elegirla
                    e = next((m for m in self.e.memorias if m[0] == clave), None)
                    if e:
                        t = f"{e[1] or 'Memoria'}   {e[2]:,}"
                        aw = min(w - 40, z.ancho(t, 22) + 72)
                        cy = y + h - 74
                        p.fillPath(z.cont(x + 20, cy - 24, aw, 48, 24), QColor(NEGRO))
                        c = self._zona(forma, "mem:" + clave, lambda k=clave: self._memoria(k))
                        z.redondo(p, x + 44, cy, 11 * c, z.color(G2, BLANCO, sel))
                        if sel > .5:
                            icono(p, "sel", x + 44, cy, 17, NEGRO, 3)
                        tx(p, t, x + 64, cy + 7.5, 22, w=aw - 60)

    def _pinta_fila(self, p: QPainter, ahora: float, fila: list, s: float) -> None:
        """Los eventos de la cola, en orden: el primero, entero; los que le siguen, algo más apagados."""
        n = len(fila)
        total = {1: 920, 2: 1100}.get(n, 1260)
        w = (total - 14 * (n - 1)) / n
        mx, my = self.mir.en(ahora)
        for i, (nombre, k, cara) in enumerate(fila):
            r5 = (800 - total / 2 + i * (w + 14), 56.0, w, 552.0, 48.0)
            v = self.fila_v.get(nombre)
            if v is None:
                v = self.fila_v[nombre] = V(r5)
            elif v.b != r5:
                v.ir(r5, .7)
            e = z.SUAVE(tope((s - i * .08) / (1 - i * .08))) if s < 1 else 1.0
            x, y, an, al, r = mezcla((612.0, 350.0, 376.0, 200.0, 60.0), v.en(ahora), e)
            x, y = x + (7 - 3 * i) * mx * s, y + 4 * my * s
            with Aparte(p, min(1.0, e * 3)):
                forma = z.cont(x, y, an, al, r)
                z.sombra(p, x + 14, y + 12, an - 28, al - 28, r, .42, 70, 28)
                z.pinta(p, forma, cara.pix(w, 552, z.GRIS, self.px), x, y, an, al)
                if i:
                    p.fillPath(forma, QColor(0, 0, 0, 34 + 30 * i))
                self._zona(forma, f"fila:{i}", lambda: self.ve("cola"))
                corto = self.mw._split_kind(nombre)[1].lstrip("-– ").strip() or nombre
                t = z.corta(corto, 22, an - 200) + (f"   {k:,}" if k else "")
                aw = min(an - 40, z.ancho(t, 22) + 76)
                cy = y + al - 74
                p.fillPath(z.cont(x + 20, cy - 24, aw, 48, 24), QColor(NEGRO))
                z.redondo(p, x + 46, cy, 14, BLANCO if i == 0 else G2)
                tx(p, str(i + 1), x + 46, cy + 6, 17, NEGRO if i == 0 else BLANCO, al="cen")
                tx(p, t, x + 70, cy + 7.5, 22, w=aw - 64)

    def _asoman(self, p: QPainter, ahora: float, caja, clave: str) -> None:
        """Otras tres de la memoria, un poco giradas, por detrás de la grande (y, al pasar a otra, cada una avanza un puesto)."""
        pila, ls = self.pila.en(ahora), self.portadas.get(clave) or []
        if pila <= .01 or len(ls) < 4:
            return
        x, y, w, h, _r = caja
        v = self.toque.get("foto")
        abre = pila * (1 + .55 * (v.en(ahora) if v is not None else 0.0))      # el ratón encima: se abren un poco más
        k = self._k_pasa(ahora)
        mx, my = self.mir.en(ahora)
        ang = (0.0, *PILA)
        puestos = [(ls[(j + 1) % len(ls)], j + 1) for j in range(4 if k > 0 and len(ls) > 4 else 3)]
        for c, j in reversed(puestos):
            if k > 0 and j == 1:
                continue                           # (esta es la que pasa delante: la pinta _fotos)
            g = mezcla(ang[j] if j < 4 else 0.0, ang[j - 1], k) if k > 0 else ang[j]
            p.save()
            if j == 4:
                p.setOpacity(p.opacity() * k)
            lejos = mezcla(float(j), j - 1.0, k) if k > 0 else float(j)      # (cuanto más atrás, más al revés que la de delante)
            p.translate(x + w / 2 - 6 * lejos * mx, y + h / 2 - 2.5 * lejos * my - 10.5 * lejos * pila)
            p.rotate(57.3 * g * abre * .4)
            e = 1 - .055 * lejos                  # (1-ene-2027) cada una más pequeña, más arriba y más oscura: se ve que es otra foto, y no asoman rayas por los lados
            forma = z.cont(-w * e / 2, -h / 2, w * e, h - 34, 44)
            z.pinta(p, forma, c.pix(904, 524, z.GRIS, self.px * .7), -w * e / 2, -h / 2, w * e, h - 34)
            p.fillPath(forma, QColor(12, 12, 14, round(tope(46 + 34 * lejos, 0, 150))))
            p.restore()

    def _k_pasa(self, ahora: float) -> float:
        return SUAVE(tope((ahora - self.pasa_t) / .75)) if self.pasa_t > 0 else 0.0

    def _pasa_foto(self, p: QPainter, ahora: float, caja, ls: list) -> None:
        """La de delante se va a la izquierda y la primera de la pila ocupa su sitio."""
        x, y, w, h, r = caja
        k = self._k_pasa(ahora)
        for c, g, s, dx, a in ((ls[1], PILA[0] * (1 - k), mezcla(.982, 1.0, k), 0.0, 1.0), (ls[0], -.045 * k, 1.0, -260 * k, (1 - k) ** 1.3)):
            if a <= .01:
                continue
            p.save()
            p.setOpacity(p.opacity() * a)
            p.translate(x + w / 2 + dx, y + h / 2)
            p.rotate(57.3 * g)
            p.scale(s, s)
            z.pinta(p, z.cont(-w / 2, -h / 2, w, h, r), c.pix(w, h, z.GRIS, self.px), -w / 2, -h / 2, w, h)
            p.restore()

    def _lados(self, p: QPainter, ahora: float) -> None:
        """Al terminar, más fotos a los lados: salen de detrás de la grande."""
        if self.modo != "final" or len(self.finales) < 2:
            return
        s = (1 - self.t_ab.en(ahora) if self.en_tiras else 1.0) * (1 - self.oculta.en(ahora))
        orden = (0, 3, 1, 4, 2, 5)
        mx, my = self.mir.en(ahora)
        for j, c in enumerate(z.a_los_lados(self.finales)):
            i = orden[j]
            k = tramo(ahora, self.t_mos + .2 + j * .06, .95) * s
            if k <= .01 or self.t_trueca > 0 and j + 1 == self.trueca_j:       # (esa va camino del centro)
                continue
            x, y, w, h, r = LADOS[i]
            x = mezcla(470.0 if i < 3 else 846.0, float(x), k)
            y = mezcla(210.0, float(y), k)
            x, y = x - (5 + 3 * (i % 3)) * mx * k, y - (3 + 2 * (i % 3)) * my * k
            with Aparte(p, min(1.0, k * 4)):
                f = z.cont(x, y, w, h, r)
                clave = f"foto:{j + 1}"
                self._zona(f, clave, lambda q=c: self._ensena(q))
                z.pinta(p, f, c.pix(w, h, z.TAL_CUAL, self.px), x, y, w, h)

    def _ensena(self, c: z.Cara) -> None:
        from rawflow import core
        core.reveal_in_file_manager(Path(str(c.clave)))

    # ---- las tiras
    def _otras(self, cara) -> list:
        """Para el montón de CineSlide: las de la memoria (o las finales)."""
        ls = self.finales if self.modo in ("final", "evento") else self.portadas.get(next(iter(self.cuadros), "")) or []
        return [c for c in ls if c is not None][:5] or [cara]

    def _estado_de(self, i: int) -> tuple:
        """Cómo está la foto al salir del paso i: CineSlide y JPEGmini no la cambian (es la del último que la tocó)."""
        if i > 5:
            i = next((j for j in range(5, -1, -1) if j not in self.e.fuera), 0)
        return z.ESTADOS[i]

    def _sena(self, i: int, ahora: float) -> float:
        """Cuánto se ve la seña de la tira `i` (isla_motion.sena): sale al acabar su motion, y se aparta mientras lo repite."""
        t = self.t_mini.get(i)
        if t is None or not T.decorative():
            return 1.0
        s = ahora - t
        if s >= mo.MINI:
            self.con_sena.add(i)
            return SUAVE(tope((s - mo.MINI) / SENA_S))
        return 1 - tope(s / .18) if i in self.con_sena else 0.0

    def _pinta_tiras(self, p: QPainter, ahora: float) -> None:
        cara = self._cara_tiras()
        ab, img, red, a0 = self.t_ab.en(ahora), self.t_img.en(ahora), self.t_redondo.en(ahora), self.t_a.en(ahora)
        if a0 <= .002:
            return
        casa = self._casa_en(ahora)
        raz = casa[2] / casa[3] if self._hay_foto() else 1.667
        cen = cara.donde(raz * 304, 304, 152 / (raz * 304))[0] if cara is not None else .5       # (cada tira, con la pareja en medio)
        for i, v in enumerate(self.tiras):
            x, y, w, h, ri, rd = v.en(ahora)
            if ab > 0 and red < 1:
                t_ = self.toque.get(f"paso:{i}")
                y += ab * (1 - red) * (12 * self.apaga[i].en(ahora) - 9 * (t_.en(ahora) if t_ is not None else 0.0))
            forma = z.esquinas(x, y, w, h, ri, rd)
            off = self.apaga[i].en(ahora)
            with Aparte(p, a0):
                fondo_a = tope(ab * 3)
                if fondo_a > 0:
                    d = self._prog(i) if red > .5 else None
                    p.setOpacity(a0 * fondo_a)
                    p.fillPath(forma, QColor(G3) if d is None or d["hay"] else QColor("#131315"))
                a = img * (1 - .8 * off * ab)
                if a > .004 and cara is not None:
                    alto = max(h, h * (1 + .29 * red))
                    an = alto * raz
                    cx = min(x, max(x + w - an, mezcla(casa[0] + 0.0, x + w / 2 - an * cen, ab)))
                    if ab < 1:
                        p.setOpacity(a0 * a)
                        color = self.modo in ("final", "evento")
                        z.pinta(p, forma, cara.pix(casa[2], casa[3], z.TAL_CUAL if color else z.GRIS, self.px), cx, y, an, alto)
                    s = self._sena(i, ahora) * tope((ab - .9) / .1) * tope(1 - red * 6) * (1 - off)
                    if ab > 0 and not (s > .995 and i in (6, 7)):                            # (esas dos la tapan entera)
                        p.setOpacity(a0 * a * ab)
                        z.pinta(p, forma, cara.pix(304 * raz, 304, self._estado_de(i), self.px, .5 if i == 0 else 0.0), cx, y, an, alto)
                    u = (ahora - self.t_mini.get(i, -99.0)) / mo.MINI
                    if s > .004:
                        p.setOpacity(a0)
                        mo.sena(p, i, forma, (x, y, w, h, ri), (cx, y, an, alto), cara, lambda e_, g_: cara.pix(304 * raz, 304, e_, self.px, g_), s,
                                self._otras(cara), self.px)
                    if 0 < u < 1 and ab >= .97 and red < .02 and off < .3:
                        p.setOpacity(a0 * (1 - off))
                        mo.mini(p, i, forma, (x, y, w, h, ri), (cx, y, an, alto), cara, lambda e_, g_: cara.pix(304 * raz, 304, e_, self.px, g_), u,
                                self._otras(cara), self.px)

    # ---- lo que dice la pieza
    def _t_vacio(self, p, ahora, x, y, w, h, vivo) -> None:
        if vivo:
            self._zona(z.cont(x, y, w, h, 46), "vacio", self._a_escribir)
        cx, cy = x + w / 2, y + h / 2
        tx(p, "Pon la memoria", cx + 18, cy + 11, 32, al="cen")
        s = 1 - z.ancho("Pon la memoria", 32) / 2
        g = ahora - self.t_guino
        self._tarjeta(p, cx - 24 + s, cy, .26 * (1 + .22 * ci.traga(g) if 0 < g < ci.ESPERA and T.decorative() else 1), 1.0)

    @staticmethod
    def _tarjeta(p: QPainter, cx: float, cy: float, k: float, llena: float) -> None:
        """La memoria, a trazo; `llena`: hasta dónde van leídas sus fotos."""
        p.save()
        p.translate(cx, cy)
        p.scale(k, k)
        p.setPen(QPen(QColor(BLANCO), 4 if k > .5 else 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        c = QPainterPath()
        c.moveTo(-44, 58)
        c.lineTo(-44, -58)
        c.lineTo(20, -58)
        c.lineTo(44, -34)
        c.lineTo(44, 58)
        c.closeSubpath()
        p.drawPath(c)
        if k > .5:
            for i in range(3):
                p.drawLine(QPointF(-24 + i * 17, -40), QPointF(-24 + i * 17, -22))
            p.fillRect(QRectF(-30, 44 - 58 * llena, 60, 58 * llena), QColor(BLANCO))
        p.restore()

    def _t_lee(self, p, ahora, x, y, w, h, vivo) -> None:
        cx, cy = x + w / 2, y + h / 2
        t = ahora - self.t_lee
        self._tarjeta(p, cx - 160, mezcla(cy - 270, cy, tramo(ahora, self.t_lee, .5)), 1.0,
                      1.0 if self.e.modo == "listo" else .5 + .5 * math.sin(t * 3.2 - 1.57))
        n = f"{round(self.cuenta.en(ahora)):,}"
        tx(p, n, cx - 74, cy + 30, 86 if len(n) < 6 else 74)

    def _t_sel(self, p, ahora, x, y, w, h, vivo) -> None:
        cx = x + w / 2
        if self.e.criba:
            return self.criba.pinta(p, ahora, (x, y, w, h), self.px, self.e.aviso)
        icono(p, "foto", cx - 24 * tramo(ahora, self.t_modo + .5, .6, z.REBOTE), y + 62, 46, BLANCO, 1.4)
        icono(p, "foto", cx + 24 * tramo(ahora, self.t_modo + .5, .6, z.REBOTE), y + 62, 46, "#6A6A72", 1.4)
        tx(p, self.e.titulo, cx, y + 146, 40, al="cen", w=w - 80)
        tx(p, self.e.aviso, cx, y + 188, 23, G1, al="cen", w=w - 80)

    def _t_barra(self, p, ahora, x, y0, w, h, vivo) -> None:
        """El nombre, boda o XV y el botón. Al terminar: cuántas, de quién y «Abrir»."""
        e, evento = self.e, self.modo in ("final", "evento")
        bw = self.boton_w.en(ahora)
        bx = 1220.0 - bw
        if evento:
            hueco = bx - 60 - 66 * len(e.acciones) - 408
            if self.modo == "final" and e.n:
                a = tx(p, f"{round(self.cuenta.en(ahora)):,}", 408, y0 + 64, 52)
                tx(p, "fotos", 408 + a + 12, y0 + 64, 26, G1)
                tx(p, e.titulo, 408, y0 + 97, 23, G1, w=hueco)
            else:
                quien, cuando = self._de_quien(e.titulo)
                px = next((q for q in (40, 34, 30, 26) if z.ancho(quien, q) <= hueco), 26)
                tx(p, quien, 408, y0 + 61, px, w=hueco)
                tx(p, cuando, 408, y0 + 94, 22, G1, w=hueco)
            for i, (clave, ic, palabra, _on) in enumerate(e.acciones):
                self._redondo(p, bx - 46 - 66 * (len(e.acciones) - 1 - i), y0 + 50, 27, ic, palabra, clave, vivo)
        else:
            if self.edit.isHidden():
                t, px = self.edit.text(), self._px_nombre
                r = self._sitio_nombre(y0)
                m = QFontMetricsF(z.letra(px))
                tx(p, t or "Pon el nombre", r[0] + 2 / self.k, r[1] + (r[3] - m.height()) / 2 + m.ascent(), px, BLANCO if t else "#7A7A82", w=r[2])
            x1, yb = 408.0, y0 + 95
            if e.n:
                icono(p, "foto", x1 + 11, yb - 8, 24, G1)
                self.r_n.pon(f"{e.n:,}", ahora)
                x1 += 30 + self.r_n.pinta(p, x1 + 30, yb, 22, G1) + 22
            if e.tiempo >= 60:
                x1 += tx(p, z.reloj(e.tiempo), x1, yb, 22, G1) + 22
            if e.fecha:
                a = z.ancho(e.fecha, 22)
                zona = QPainterPath()
                zona.addRoundedRect(QRectF(x1 - 8, yb - 26, a + 16, 36), 10, 10)
                s = self._zona(zona, "fecha", self._fecha) if vivo else 1.0
                tx(p, e.fecha, x1, yb, 22, z.color(G1, BLANCO, (s - 1) / .035 if s > 1 else 0))
            for i, (t, ic) in enumerate((("Boda", "cor"), ("XV años", "coro"))):
                cx, cy, on = bx - 132 + i * 78, y0 + 62, self.tipo_v[t].en(ahora)
                c = QPainterPath()
                c.addEllipse(QPointF(cx, cy), 32, 32)
                s = self._zona(c, "tipo:" + t, lambda q=t: self._tipo(q)) if vivo else 1.0
                z.redondo(p, cx, cy, 32 * s, z.color(G3, BLANCO, on))
                g = self._desde("tipo:" + t)
                icono(p, ic, cx, cy - (12 * z.salto(g) if i else 0), 30 * s * (1 if i else z.latido(g)), z.color(BLANCO, NEGRO, on))
        self._pinta_boton(p, ahora, bx, y0 + 20, bw, 84, vivo)

    def _de_quien(self, titulo: str) -> tuple[str, str]:
        """«Boda - 19 dic 2026 Ana y Luis» → («Ana y Luis», «Boda   19 dic 2026»)."""
        tipo, resto = self.mw._split_kind(titulo)
        m = self.mw.DATE_RE.match(resto)
        quien = (resto[m.end():] if m else resto).strip(" -")
        if not m or not quien:
            return titulo, "A medias" if self.modo == "evento" else "Terminado"
        return quien, "   ".join(q for q in (tipo, m.group(0).strip()) if q)

    def _pinta_boton(self, p, ahora, x, y, w, h, vivo) -> None:
        e = self.e
        s = self._zona(z.cont(x, y, w, h, h / 2), "boton", self._boton) if vivo and e.vale else 1.0
        p.save()
        p.translate(x + w / 2, y + h / 2)
        p.scale(s, s)
        texto = e.boton if e.vale or e.modo != "vacio" else "Pon la memoria"
        px = 29 if z.ancho(texto, 29) < w - 40 else 24
        if texto.startswith("Empieza en") and T.decorative():
            queda = tope(1 - (ahora - self.t_cuenta) / 3)
            p.fillPath(z.cont(-w / 2, -h / 2, w, h, h / 2), QColor(G3))
            tx(p, texto, 0, px * .345, px, BLANCO, al="cen", w=w - 36)
            p.setClipRect(QRectF(-w / 2, -h / 2, w * queda, h), Qt.ClipOperation.IntersectClip)
            p.fillPath(z.cont(-w / 2, -h / 2, w, h, h / 2), QColor(BLANCO))
            tx(p, texto, 0, px * .345, px, NEGRO, al="cen", w=w - 36)
        else:
            p.fillPath(z.cont(-w / 2, -h / 2, w, h, h / 2), QColor(BLANCO if e.vale else G3))
            tx(p, texto, 0, px * .345, px, NEGRO if e.vale else "#8A8A92", al="cen", w=w - 36)
        p.restore()

    def _redondo(self, p, cx, cy, r, ic, palabra, clave, vivo) -> None:
        """Un botón redondo con su palabra debajo."""
        c = QPainterPath()
        c.addRect(QRectF(cx - 33, cy - r - 4, 66, 2 * r + 34))
        s = self._zona(c, "acc:" + clave, lambda k=clave: self._accion(k)) if vivo else 1.0
        z.redondo(p, cx, cy, r * s, G3)
        icono(p, ic, cx, cy, r * .98 * s, BLANCO)
        tx(p, palabra, cx, cy + r + 21, 16, G1, al="cen")

    def _gotas(self, p, ahora) -> None:
        """Lo demás que se puede hacer: gotas negras que salen de la pieza por la derecha."""
        ver = not self.panel and self.vista == "inicio" and (self.modo in ("listo", "nombre") or self.modo == "sel" and self.e.criba)
        acc = self.e.acciones if ver else ()
        y = {"listo": 648, "sel": 628}.get(self.modo, 450)
        borde = 1200.0 if self.modo == "sel" else 1240.0
        n = len(acc)
        for i, (clave, ic, palabra, on) in enumerate(acc):
            v = self.toque.setdefault("gota:" + clave, V(0.0))
            v.ir(1.0, .6, z.REBOTE, .5)
            k = v.en(ahora)
            if k <= .01:
                continue
            w = z.ancho(palabra, 22) + 84
            cy = y + (i - (n - 1) / 2) * 68
            x = mezcla(borde - w, borde + 18, k)
            f = z.cont(x, cy - 28, w, 56, 28)
            s = self._zona(f, "acc:" + clave, lambda c=clave: self._accion(c)) if k > .9 else 1.0
            with Aparte(p, min(1.0, k * 1.5)):
                z.pieza(p, x, cy - 28, w, 56, 28, .3)
                if on:
                    p.fillPath(z.cont(x + 5, cy - 23, w - 10, 46, 23), QColor(BLANCO))
                col = NEGRO if on else z.color("#E8E8EC", BLANCO, (s - 1) / .035 if s > 1 else 0)
                icono(p, ic, x + 34, cy, 26, col)
                tx(p, palabra, x + 56, cy + 7.5, 22, col)
        for clave in [c for c in self.toque if c.startswith("gota:") and c[5:] not in {a[0] for a in acc}]:
            del self.toque[clave]

    def _renglon(self, p, ahora) -> None:
        """Debajo de la pieza, lo que haya que decir (un aviso; o cuántas quedaron en cada parte)."""
        e = self.e
        if self.vista != "inicio" or self.panel or self.modo == "sel" or not e.aviso:
            return
        a = self.cap["barra"].en(ahora) if self.modo not in ("vacio", "lee", "sel") else 1.0
        y0 = self.pz.b[1] + self.pz.b[3]
        if a <= .01:
            return
        with Aparte(p, a):
            f = z.letra(22)
            p.setFont(f)
            p.setPen(QColor("#B3261E" if e.grave else z.TINTA_2))
            p.drawText(QRectF(260, y0 + 14, 1080, 56), int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap), e.aviso)

    def _t_suelta(self, p, ahora) -> None:
        k = self.suelta_v.en(ahora)
        if k <= .01:
            return
        p.save()
        p.resetTransform()
        p.fillRect(self.rect(), QColor(238, 238, 242, round(225 * tope(k))))
        p.restore()
        w, h = mezcla(420.0, 720.0, k), mezcla(92.0, 300.0, k)
        with Aparte(p, k * 1.5):
            z.pieza(p, 800 - w / 2, 420 - h / 2, w, h, min(h / 2, 100))
            if T.decorative():
                mo.caen_dentro(p, 800, 420 - 50, ahora, tope(k * 2 - 1))
            icono(p, "carp", 800, 420 - 44 + (1 - tope(k)) * 40, 84, BLANCO, 1.3, tope(k))
            tx(p, "Suelta", 800, 420 + 56, 44, al="cen")
            tx(p, self.suelta_n, 800, 420 + 96, 24, G1, al="cen", w=w - 80)

    def _t_pasos(self, p, ahora, x, y, w, h, vivo) -> None:
        e, t0 = self.e, self.t_vista + (.3 if self.vista == "pasos" else -9)
        total = sum(t for i, t in enumerate(e.tiempos) if i not in e.fuera)
        n = 8 - len(e.fuera)
        self.r_total.pon(z.reloj(total) if total else f"{n} de 8", ahora, sin=self.vista != "pasos" or ahora - self.t_vista < .6)
        self.r_total.pinta(p, 800, 144, 50, al="cen")
        if self.r_total.vivo(ahora) and not self.reloj.isActive():
            self.reloj.start()
        mayor = max(e.tiempos, default=0) or 1
        for i, nombre in enumerate(z.PASO_CORTO):
            k = tramo(ahora, t0 + i * .03, .6)
            if k <= 0:
                continue
            on, X, dy = 1 - self.apaga[i].en(ahora), 148 + i * 164.5, (1 - k) * 34
            with Aparte(p, k):
                if i == 3 and self._propia():
                    nombre = "RawFlow"
                tx(p, nombre, X, 526 + dy, 26, z.color("#7A7A82", BLANCO, on), w=160)      # (1-ene-2027: todo al ras de su tira)
                t = e.tiempos[i] if i < len(e.tiempos) and i not in e.fuera else 0
                tx(p, "No disponible" if i in e.nunca else z.reloj(t).replace(" min", "") if t >= 3600 else z.reloj(t) if t >= 30 else "—" if i in e.fuera else "",
                   X, 560 + dy, 21, G1, w=152)
                if t:                              # en qué se va la noche
                    kb = tramo(ahora, t0 + .25 + i * .045, .8)
                    z.barra(p, X, 573, 152, 3, G3)
                    z.barra(p, X, 573, max(3.0, 152 * t / mayor * kb * on), 3, BLANCO if t == mayor else "#8A8A92")
                if i and i not in e.nunca:
                    puesto = 1 - (1.0 if i in e.off else 0.0)
                    v = self.toque.setdefault(f"llave:{i}", V(puesto))
                    v.ir(puesto, .3)
                    zona = QPainterPath()
                    zona.addRoundedRect(QRectF(X, 176, 152, 456), 30, 30)
                    if vivo:
                        self._zona(zona, f"paso:{i}", lambda q=i: self._llave(q))
                    z.llave(p, X, 594 + dy, v.en(ahora), .94)

    def _t_cola(self, p, ahora, x, y, w, h, vivo) -> None:
        """Los eventos que esperan su turno: cuál, cuántas fotos y cuánto tardará; la ✕ lo quita (no borra nada)."""
        ls, t0 = self.e.cola, self.t_vista + (.26 if self.vista == "cola" else -9)
        seg = sum(j[2] for j in ls)
        a = tx(p, z.reloj(seg) if seg >= 60 else f"{len(ls)}", x + 52, y + 72, 44)
        if seg >= 60:
            from rawflow.timing import clock
            tx(p, clock(time.time() + seg), x + 52 + a + 18, y + 72, 24, G1)
        corre = getattr(self.mw, "_queue_on", False)
        if ls and not corre:
            f = z.cont(x + w - 160, y + 36, 112, 48, 24)
            s = self._zona(f, "cola:vaciar", self.mw._queue_clear) if vivo else 1.0
            p.fillPath(f, z.color(G3, "#3A3A3F", (s - 1) / .035 if s > 1 else 0))
            tx(p, "Vaciar", x + w - 104, y + 67, 20, al="cen")
        for i, (nombre, n, est, origen) in enumerate(ls[:6]):
            k = tramo(ahora, t0 + i * .06, .6)
            if k <= 0:
                continue
            yy = y + 118 + i * 82 + (1 - k) * 30
            with Aparte(p, k):
                fo = z.cont(x + 50, yy - 2, 98, 66, 20)
                cara = self.de_cola.get(nombre)
                p.fillPath(fo, QColor(G3))
                if cara is not None:
                    z.pinta(p, fo, cara.pix(98, 66, z.TAL_CUAL if i == 0 else z.GRIS, self.px), x + 50, yy - 2, 98, 66)
                cx, cy, ra = (x + 52, yy + 2, 15) if cara is not None else (x + 99, yy + 31, 18)
                if cara is not None:
                    z.redondo(p, cx, cy, ra + 3.5, NEGRO)
                z.redondo(p, cx, cy, ra, BLANCO if i == 0 else G2)
                tx(p, str(i + 1), cx, cy + 6.2, 17, NEGRO if i == 0 else BLANCO, al="cen")
                tx(p, nombre, x + 170, yy + 26, 27, w=w - 306)
                tx(p, "   ".join(q for q in (f"{n:,} fotos" if n else "", z.reloj(est) if est >= 60 else "", origen) if q), x + 170, yy + 54, 20, G1, w=w - 306)
                if not corre:
                    c = QPainterPath()
                    c.addEllipse(QPointF(x + w - 74, yy + 30), 22, 22)
                    s = self._zona(c, f"cola:{i}", lambda q=i: self.mw._queue_remove(q)) if vivo else 1.0
                    if s > 1:
                        z.redondo(p, x + w - 74, yy + 30, 22, G3)
                    icono(p, "equis", x + w - 74, yy + 30, 22 * s, BLANCO if s > 1 else G1)
        if len(ls) > 6:
            tx(p, f"y {len(ls) - 6} más", x + w / 2, y + h - 26, 20, G1, al="cen")
        elif self.e.nota:
            tx(p, self.e.nota, x + w / 2, y + h - 24, 20, G1, al="cen", w=w - 120)

    @staticmethod
    def _propia() -> bool:
        from rawflow.pipeline import editor
        return editor() == "rawflow"

    def _t_prog(self, p, ahora, x, y, w, h, vivo) -> None:
        t0 = self.t_vista + (.28 if self.vista == "prog" else -9)
        for i in range(8):
            k = tramo(ahora, t0 + (i % 4 + (i > 3)) * .04, .6)
            if k <= 0:
                continue
            d = self._prog(i)
            cx, cy = self._centro_prog(i)
            zona = QPainterPath()
            zona.addEllipse(QPointF(cx, cy), 62, 62)
            s = self._zona(zona, "prog:" + d["k"], lambda q=i: self._pulsa_prog(q)) if vivo else 1.0
            with Aparte(p, k):
                if s > 1.001:
                    z.redondo(p, cx, cy, 62, "#3A3A3F")
                hecho = ahora - self.instala[1] if self.instala[0] == d["k"] else 99.0       # (recién instalado: su ✓, y el icono se dibuja otra vez)
                ve = self._ensena(d["k"], i, ahora) if hecho > 2.3 and self._trabaja != d["k"] else 0.0
                if ve > .004:
                    self._lo_que_hace(p, d["k"], cx, cy, 62 * (1 + .14 * ve), ve)
                op = p.opacity()
                p.setOpacity(op * (1 - ve))
                icono(p, PROG_IC[d["k"]], cx, cy, 54 * s * z.latido(self._desde("prog:" + d["k"])), BLANCO if d["hay"] else "#75757D", 1.35,
                      tope(1 - hecho / .4) if hecho < .8 else tramo(ahora, self.instala[1] + 1.4, .8, z.IGUAL) if hecho < 2.3 else tramo(ahora, self.redibuja[1] if self.redibuja[0] == i and ahora - self.redibuja[1] < .9 else t0 + .06 + (i % 4 + (i > 3)) * .05, .8, z.IGUAL))
                p.setOpacity(op)
                tx(p, PROG_NOMBRE[d["k"]], cx, cy + 104 + 7 * ve + (1 - k) * 20, 26, BLANCO if d["hay"] else "#8A8A92", al="cen")
                if v := d.get("v"):                 # su versión; y si hay otra, cuál
                    n = f"{v}  →  {d['otra']}" if d["nueva"] and d.get("otra") else v
                    tx(p, n, cx, cy + 132 + 7 * ve + (1 - k) * 26, 17, BLANCO if d["nueva"] else "#77777F", al="cen")
                en = self._trabaja == d["k"] and d["k"]
                if hecho < 2.3:
                    ci.instalado(p, cx, cy, 62, hecho)
                if not d["hay"] and not en and ve < .99:
                    p.setPen(mo.pluma(1 - ve, 2.5, "#4A4A50"))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawEllipse(QPointF(cx, cy), 61, 61)
                if d["nueva"] or not d["hay"] and self.progs is not None and not en:
                    px, py = cx + 44, cy - 44
                    z.redondo(p, px, py, 23, NEGRO)
                    z.redondo(p, px, py, 18, BLANCO)
                    icono(p, "sube" if d["nueva"] else "mas", px, py, 24, NEGRO, 2.3)
                if en:                              # bajando: el aro se llena con lo que lleva; sin saberlo (o instalando), da vueltas
                    ci.bajando(p, cx, cy, 62, self.baja_v.en(ahora), ahora)

    def _ensena(self, k: str, i: int, ahora: float) -> float:
        """Cuánto enseña el círculo de ese programa lo que hace: con el ratón encima, y uno tras otro al abrirse Programas."""
        v = self.toque.get("prog:" + k)
        a = v.en(ahora) if v is not None else 0.0
        if T.decorative() and self.vista == "prog":
            u = (ahora - self.t_vista - OLA_PROG[0] - i * OLA_PROG[1]) / OLA_PROG[2]
            if 0 < u < 1:
                a = max(a, mo.asoma(u, .3, .3))
        return a if self._cara_tiras() is not None else 0.0

    def _lo_que_hace(self, p, k: str, cx: float, cy: float, ra: float, a: float) -> None:
        """(1-ene-2027) Ocho iconos contaban poco: el círculo se abre a tu foto y se ve lo que ese programa le hace."""
        c = self._cara_tiras()
        alto = 2 * ra * 1.34
        raz = c.im.width() / max(1, c.im.height())
        an = max(2 * ra, alto * raz)
        fx, fy = c.donde(160 * raz, 160, 124 / (160 * raz))
        x, y = tope(cx - an * fx, cx + ra - an, cx - ra), tope(cy - alto * fy, cy + ra - alto, cy - ra)
        forma = QPainterPath()
        forma.addEllipse(QPointF(cx, cy), ra, ra)
        i = PROG_PASO[k]
        pix = lambda e, g: c.pix(round(160 * raz), 160, e, self.px, g)                   # noqa: E731
        with Aparte(p, a):
            z.pinta(p, forma, pix(z.ESTADOS[5] if i in (0, 8) else z.ESTADOS[min(i, 5)], 0.0), x, y, an, alto)
            mo.sena(p, i, forma, (cx - ra, cy - ra, 2 * ra, 2 * ra, ra), (x, y, an, alto), c, pix, SUAVE(a), self._otras(c), self.px)
            if i == 8:                              # Bridge: la saca ya hecha
                mo.disco(p, cx + ra * .5, cy + ra * .5, 15 * z.REBOTE(a), a)

    # ---- la barra de abajo
    def _muelles(self) -> list[str]:
        return ["inicio", "pasos", "prog"] + (["cola"] if self.e.en_cola or self.vista == "cola" else []) + ["ajustes"]

    MUELLE_IC = {"inicio": "casa", "pasos": "pasos", "prog": "prog", "cola": "cola", "ajustes": "ajustes"}

    def _baja_muelle(self) -> float:
        """Lo que baja la barra para perderse de vista. (2-ene-2027: siempre 160; en una ventana más alta que ancha asomaba por abajo con Ajustes abierto)"""
        return max(160.0, (self.height() - self.oy) / max(.01, self.k) - 783 + 30)

    def _muelle(self, p, ahora) -> None:
        ms = self._muelles()
        k = tramo(ahora, self.t_nace + .5, .7, z.REBOTE)
        w = 64 + 67 * len(ms)
        x, y = 800 - w / 2, 783 + (1 - k + self.oculta.en(ahora)) * self._baja_muelle()
        z.pieza(p, x, y, w, 78, 39, .4)
        x0 = x + 65.5
        u = self.muelle.en(ahora)[0]
        z.redondo(p, x0 + u * 67, y + 39, 27, G3)
        for i, m in enumerate(ms):
            cx = x0 + i * 67
            c = QPainterPath()
            c.addRect(QRectF(cx - 33, y, 66, 78))
            s = self._zona(c, "ir:" + m, (lambda: self.mw._open_menu("ajustes")) if m == "ajustes" else (lambda q=m: self.ve(q)))
            cerca = tope(1 - abs(u - i))
            g = self._desde("ir:" + m)
            if m == "ajustes" and self._rueda(ahora):
                continue                           # (va de camino a su título, o de vuelta)
            icono(p, self.MUELLE_IC[m], cx, y + 39 - (0 if m == "ajustes" else 7 * z.salto(g)), 28 * s,
                  z.color("#8A8A92", BLANCO, max(cerca, (s - 1) / .035 if s > 1 else 0)), giro=90 * SUAVE(tope(g / .7)) if m == "ajustes" and g < 1 else 0)
            punto = m == "pasos" and self.e.off or m == "prog" and (self.e.version or self.e.falta)
            if m == "cola" and self.e.en_cola:
                z.redondo(p, cx + 15, y + 25, 11 * ci.llega_a_la_cola(ahora - self.t_cola), BLANCO)
                tx(p, str(self.e.en_cola), cx + 15, y + 30.5, 15, NEGRO, al="cen")
            elif punto:
                z.redondo(p, cx + 14, y + 26, 4.5, BLANCO)
