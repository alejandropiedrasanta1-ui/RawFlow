"""La ventana del instalador del Mac: ¿dónde? → la carpeta → el número → Listo. Los mismos dibujos, colores y letras que la de Windows (windows/ventana,
en C#); lo que hace, en instalador.py. (28-dic-2026)

Todo va pintado en 1080 × 640. Cada escena es un método `_pinta_…`; las zonas que se pulsan se apuntan al pintarlas (`_zona`), así nunca hay un botón
donde no se ve. `foto(escena, …)` dibuja una quieta, para mirarla sin instalar nada."""
from __future__ import annotations

import math
import os
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QIcon, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

from rawflow import RAIZ, __version__
from rawflow.mac import instalador as ins
from rawflow.ui import a_salvo  # noqa: F401  (un fallo al dibujar no cierra la instalación a medias)

W, H, M = 1080, 640, 56
VERDE, ROSA, INDIGO, MANGO, TINTA, BLANCO = (QColor(x) for x in ("#0B7A63", "#C81F66", "#34479E", "#FFC93D", "#1B2140", "#FFFFFF"))
COLORES, TENUES, GRIS = (VERDE, ROSA, INDIGO), tuple(QColor(x) for x in ("#A6DDCF", "#FFC4DA", "#C7D1F7")), QColor("#B9BED6")
FOTOS = ("02", "44", "26", "14", "24")
ASOMA = ((-92, -190, -14), (-31, -214, -5), (38, -216, 6), (98, -190, 15))
CARPETA, MIENTRAS = (W / 2, 428, 1.24), (838, 586, 1.2)          # dónde está la carpeta (x, y, tamaño): al elegir y mientras se instala
MOTOR = ("CLIP", "SigLIP2 caras", "SigLIP2 ojos", "DINOv2", "Gemma 4")


def lim(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def sal(x: float) -> float:                      # sale deprisa y se posa
    return 1 - (1 - lim(x)) ** 4


def vai(x: float) -> float:                      # arranca y frena
    x = lim(x)
    return 8 * x**4 if x < 0.5 else 1 - (-2 * x + 2) ** 4 / 2


def mez(a: float, b: float, u: float) -> float:
    return a + (b - a) * u


def con(c: QColor, a: float) -> QColor:
    c = QColor(c)
    c.setAlphaF(lim(a))
    return c


def _letras() -> tuple[str, str]:
    """(la de los rótulos, la del texto). En la app van en rawflow/mac/letras; desde el código, las de la ventana de Windows."""
    out = []
    for f, si_no in (("montserrat-black.ttf", "Avenir Next Heavy"), ("poppins-semibold.ttf", "Avenir Next")):
        p = next((d / f for d in (RAIZ / "mac/letras", RAIZ.parent / "windows/ventana") if (d / f).is_file()), None)
        fam = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(p))) if p else []
        out.append(fam[0] if fam else si_no)
    return out[0], out[1]


class Ventana(QWidget):
    def __init__(self, quieto: bool | None = None):
        super().__init__()
        self.setWindowTitle(" " if sys.platform == "darwin" else "Instalar RawFlow")   # (macOS lo escribe encima del rótulo; vacío, pondría el de la app)
        for h in ("ExpandedClientAreaHint", "NoTitleBarBackgroundHint"):               # el color llega hasta arriba, con sus tres botones encima
            if hasattr(Qt.WindowType, h):
                self.setWindowFlag(getattr(Qt.WindowType, h), True)
        self.setFixedSize(W, H)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.rotulo, self.chica = _letras()
        self.icono = QImage(str(RAIZ / "mac/letras/icono.png"))
        if self.icono.isNull():
            from rawflow.widgets import app_icon
            self.icono = app_icon().pixmap(256).toImage()
        self.setWindowIcon(QIcon(str(RAIZ / "mac/letras/icono.png")))
        self.quieto = ins.corre(["/usr/bin/defaults", "read", "com.apple.universalaccess", "reduceMotion"], 5) == "1" if quieto is None else quieto
        self.fotos: list[tuple[QImage, QImage]] = []     # (como sale de la cámara, revelada)
        self.discos: list[ins.Disco] = []
        self.previa: Path | None = None
        self.juicio: ins.Juicio | None = None
        self.donde = Path.home() / ins.NOMBRE
        self.color, self.avance, self.detalle, self.queda, self.mensaje = 2, 0.0, "", "", ""
        self.cosas: list[tuple[str, str, str]] = []
        self.arreglo, self.solo = "", False              # qué se puede arreglar desde «Listo.» («repara», «ia» o nada), y si ya se ha pedido: empieza él solo
        self.piezas: dict[str, list[float]] = {}         # la IA, por partes: {nombre: [lo que lleva (0 a 1), lo que se ve, cuándo acabó]}
        self.ocupada, self.abierta = "", False           # el evento que está haciendo RawFlow ahora mismo, y si está abierta
        self.baja_ia = self.dejada = self.sabe = False
        self.escena, self.t, self.te, self.t_ia, self.t_sabe = "discos", 0.0, 0.0, 0.0, 0.0
        self.inst: ins.Instalacion | None = None
        self.t_copia = -9.0
        self.cola: queue.SimpleQueue = queue.SimpleQueue()
        self.zonas: list[tuple[str, QRectF, Callable[[], None]]] = []
        self.encima: dict[str, float] = {}               # cuánto se ha acercado el ratón (o el teclado) a cada zona: 0 a 1
        self.raton, self.foco, self.abajo = QPointF(-1, -1), "", ""
        self.t0 = time.monotonic()
        self.reloj = QTimer(self, interval=16, timeout=self._cuadro)
        self.reloj.setTimerType(Qt.TimerType.PreciseTimer)

    # ------------------------------------------------------------------------------------------------ lo que pasa
    def empieza(self) -> None:
        def sabe() -> None:
            self.cola.put(("discos", (ins.discos(), ins.previa()[0])))
        threading.Thread(target=sabe, daemon=True, name="discos").start()
        threading.Thread(target=self._revela, daemon=True, name="fotos").start()
        threading.Thread(target=self._vigila, daemon=True, name="vigila").start()
        self.reloj.start()

    def _vigila(self) -> None:
        """Mientras se elige: ¿RawFlow está abierta? ¿con un evento? (así no se deja empezar; al acabar, se puede)"""
        antes: tuple[str, bool] = ("", False)
        vols: list[str] | None = None
        while not self.cerrada:
            if self.escena == "discos" and self.sabe:            # un disco que se conecta (o se quita) con el instalador ya abierto
                try:
                    hay = sorted(os.listdir("/Volumes"))
                    if vols is not None and hay != vols:
                        self.cola.put(("otros_discos", ins.discos()))
                    vols = hay
                except OSError:
                    pass
            if self.escena in ("discos", "carpeta"):
                try:
                    ahora = ins.evento_en_marcha(self.previa), bool(ins.abiertas())
                except Exception:  # noqa: BLE001  (sin poder mirarlo, como si no: «cierra» lo comprueba al empezar)
                    ahora = "", False
                if ahora != antes:
                    antes = ahora
                    self.cola.put(("rawflow", ahora))
            time.sleep(1.2)

    def _revela(self) -> None:
        out = []
        for n in FOTOS:
            im = QImage(str(RAIZ / "fondo" / f"{n}.jpg"))
            if im.isNull():
                continue
            an, al = im.width(), im.height()
            w = min(an, al * 230 / 296)
            im = im.copy(int((an - w) / 2), 0, int(w), al).scaled(552, 710, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            out.append((im.convertToFormat(QImage.Format.Format_Grayscale8).convertToFormat(QImage.Format.Format_RGB32), im.convertToFormat(QImage.Format.Format_RGB32)))
        self.fotos = out

    def _entra(self, e: str) -> None:
        self.escena, self.te, self.foco = e, self.t, ""
        self.setAccessibleName({"discos": "¿Dónde instalar RawFlow?", "carpeta": f"Instalar en {self.donde}", "instalando": "Instalando RawFlow",
                                "listo": "Listo. RawFlow está instalado", "error": f"No se pudo. {self.mensaje}"}[e])

    def _elige(self, d: Path, color: int) -> None:
        self.donde, self.color, self.juicio = d, color, None       # (1-ene-2027: aquí se olvidaban los discos, y al volver atrás «¿Dónde?» se quedaba en blanco)
        self._entra("carpeta")

        def juzga() -> None:
            try:
                j = ins.juzga(d)
            except Exception as e:  # noqa: BLE001
                j = ins.Juicio(d, no=f"No pude mirar esa carpeta ({e}).")
            self.cola.put(("juicio", j))
        threading.Thread(target=juzga, daemon=True, name="juzga").start()

    def _otra(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "¿Dónde pongo RawFlow?", str(self.donde.parent if self.escena == "carpeta" else Path.home()))
        if d:
            d = ins.destino(d)
            i = next((i for i, x in enumerate(self.discos) if x.raiz == ins._raiz_de(d)), 2)
            self._elige(d, i % 3)

    def _vuelve(self) -> None:
        self.solo = False
        self._entra("discos")

    def _impide(self) -> str:
        """Por qué no se puede empezar («»: se puede)."""
        return (self.juicio.no if self.juicio else "") or (f"RawFlow está con «{self.ocupada}». Cuando termine, sigue aquí mismo." if self.ocupada else "")

    def _repara(self) -> None:
        """(1-ene-2027) «Reparar» o «Seguir con la IA»: se vuelve a mirar la carpeta y, si vale, empieza solo (si no, ahí se ve por qué)."""
        self._elige(self.donde, self.color)
        self.solo = True

    def _avisa(self) -> None:
        """Con la ventana detrás de otra, el icono del Dock salta una vez."""
        if not self.isActiveWindow():
            QApplication.alert(self, 1000)               # (sin el tiempo saltaba sin parar hasta pulsarlo: visto en la grabación del 2-ene-2027)

    def _chapa(self) -> None:
        """El tanto por ciento, en el icono del Dock: son veinte minutos, y se está en otra cosa."""
        n = max(1, int(self.avance)) if self.escena == "instalando" else 0
        if n != self.chapa:
            self.chapa = n
            QApplication.instance().setBadgeNumber(n)

    chapa, cerrada = 0, False

    # (2-ene-2027, el usuario: «que deje en el Dock el programa instalado y se cierre el instalador») Si todo quedó bien, se va ella sola
    CIERRA_S = 7.0                                       # lo que espera en «Listo.», desde que se lee o se mueve el ratón por encima
    se_cierra, toca, en_dock = True, 0.0, False

    def _le_queda(self) -> float | None:
        """Los segundos que faltan para que se cierre sola. None si no toca: aún no acabó, o hay algo que arreglar y se queda para eso."""
        if not self.se_cierra or self.escena != "listo" or self.arreglo or self.queda or any(c[0] == "mal" for c in self.cosas):
            return None
        return lim((self.CIERRA_S - (self.t - max(self.te + 2.0, self.toca))) / self.CIERRA_S) * self.CIERRA_S

    def _instala(self) -> None:
        self.solo = False
        if self.juicio is None or self._impide():
            return
        self.arreglo, self.piezas = "", {}
        self.avance, self.detalle, self.queda, self.cosas, self.baja_ia, self.dejada = 0.0, "", "", [], False, False
        self.inst = ins.Instalacion(self.donde, lambda t, d: self.cola.put((t, d)), con_ia=self.juicio.con_ia)
        self._entra("instalando")
        self.inst.empieza()

    def _deja_ia(self) -> None:
        if self.inst is not None and self.baja_ia and not self.dejada:
            self.dejada = True
            self.inst.luego.set()

    def _abre(self, que: Path) -> None:
        subprocess.Popen(["/usr/bin/open", str(que)])
        if que.suffix == ".app":
            QTimer.singleShot(400, self.close)

    def _suceso(self, tipo: str, d) -> None:
        if tipo == "discos":
            self.discos, self.previa = d
            self.sabe, self.te = True, self.t
        elif tipo == "otros_discos":
            self.discos = d
        elif tipo == "juicio" and d.donde == self.donde:
            self.juicio, self.t_sabe = d, self.t
        elif tipo == "rawflow":
            self.ocupada, self.abierta = d
            self.t_sabe = self.t if self.escena == "carpeta" and self.juicio else self.t_sabe
        elif tipo == "arreglo":
            self.arreglo = d
        elif tipo == "dock":
            self.en_dock = bool(d)
        elif tipo == "piezas":
            for n, v in d:
                q = self.piezas.setdefault(n, [v, 1.0 if v >= 1 else 0.0, -9.0])
                if v >= 1 > q[0]:
                    q[2] = self.t
                q[0] = max(q[0], v)
        elif tipo == "avance":
            self.avance = max(self.avance, min(100.0, d))
        elif tipo == "detalle":
            self.detalle = d
        elif tipo == "ia":
            self.baja_ia, self.t_ia = d, self.t
        elif tipo == "cosa":
            self.cosas.append(tuple(d))
        elif tipo == "queda":
            self.queda = d
        elif tipo == "fin":
            self.avance = 100.0
            self._entra("listo")
            self._avisa()
        elif tipo == "fallo":
            self.mensaje = d
            self._entra("error")
            self._avisa()

    def _cuadro(self) -> None:
        self.t = time.monotonic() - self.t0
        while not self.cola.empty():
            self._suceso(*self.cola.get())
        if self.solo and self.escena == "carpeta" and self.juicio is not None:
            if self._impide():
                self.solo = False
            elif self.t - max(self.te, self.t_sabe) > 0.9:       # (un momento para ver a qué carpeta va)
                self._instala()
        for q in self.piezas.values():
            q[1] += (q[0] - q[1]) * 0.1
        self._chapa()
        if self._le_queda() == 0:
            self.reloj.stop()
            self.close()
            return
        sobre = self._en(self.raton) or self.foco
        for k in {*self.encima, sobre} - {""}:
            v = self.encima.get(k, 0.0)
            self.encima[k] = v + ((1.0 if k == sobre else 0.0) - v) * 0.22
        self.setCursor(Qt.CursorShape.PointingHandCursor if self._en(self.raton) else Qt.CursorShape.ArrowCursor)
        self.update()

    # ------------------------------------------------------------------------------------------------ ratón y teclado
    def _en(self, p: QPointF) -> str:
        return next((i for i, r, _ in reversed(self.zonas) if r.contains(p)), "")

    def _donde(self, e) -> QPointF:                      # (en una pantalla pequeña va reducida)
        return QPointF(e.position().x() * W / self.width(), e.position().y() * H / self.height())

    def mouseMoveEvent(self, e) -> None:
        self.raton, self.foco, self.toca = self._donde(e), "", self.t

    def leaveEvent(self, _e: QEvent) -> None:
        self.raton = QPointF(-1, -1)

    def mousePressEvent(self, e) -> None:
        self.abajo = self._en(self._donde(e))
        if not self.abajo and self.windowHandle() is not None:
            self.windowHandle().startSystemMove()

    def mouseReleaseEvent(self, e) -> None:
        z = self._en(self._donde(e))
        if z and z == self.abajo:
            self._pulsa(z)
        self.abajo = ""

    def _pulsa(self, z: str) -> None:
        next((al for i, _, al in self.zonas if i == z), lambda: None)()

    def event(self, e: QEvent) -> bool:
        if e.type() == QEvent.Type.KeyPress and e.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):       # (si no, Qt se lo queda)
            self.keyPressEvent(e)
            return True
        return super().event(e)

    def keyPressEvent(self, e) -> None:
        ids = [i for i, _, _ in self.zonas]
        k, self.toca = e.key(), self.t
        if k in (Qt.Key.Key_Tab, Qt.Key.Key_Right, Qt.Key.Key_Down, Qt.Key.Key_Backtab, Qt.Key.Key_Left, Qt.Key.Key_Up) and ids:
            d = 1 if k in (Qt.Key.Key_Tab, Qt.Key.Key_Right, Qt.Key.Key_Down) else -1
            self.foco = ids[(ids.index(self.foco) + d) % len(ids)] if self.foco in ids else ids[0 if d > 0 else -1]
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._pulsa(self.foco or next((x for x in ("instala", "repara" if self.arreglo == "repara" else "abre", "otravez") if x in ids), ""))
        elif k == Qt.Key.Key_Escape and "vuelve" in ids:
            self._pulsa("vuelve")

    def closeEvent(self, e) -> None:
        if self.escena == "instalando":                  # (a medias no se cierra; si baja la IA, cerrar es «para después»)
            self._deja_ia()
            e.ignore()
        else:
            self.cerrada = True
            e.accept()

    # ------------------------------------------------------------------------------------------------ piezas
    def _f(self, px: float, chica: bool = False, junta: float = -0.02) -> QFont:
        f = QFont(self.chica if chica else self.rotulo)
        f.setPixelSize(max(1, round(px)))
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0 if chica else px * junta)
        return f

    @staticmethod
    def _an(f: QFont, s: str) -> float:
        return QFontMetricsF(f).horizontalAdvance(s)

    def _tx(self, p: QPainter, s: str, f: QFont, x: float, y: float, c: QColor) -> None:
        p.setFont(f)
        p.setPen(c)
        p.drawText(QPointF(x, y), s)

    def _sube(self, p: QPainter, s: str, f: QFont, x: float, y: float, c: QColor, a: float) -> None:
        """El rótulo entra desde abajo, por una rendija."""
        if a <= 0:
            return
        alto = f.pixelSize()
        p.save()
        if a < 1:
            p.setClipRect(QRectF(x - 20, y - alto * 1.02, W, alto * 1.28), Qt.ClipOperation.IntersectClip)
        self._tx(p, s, f, x, y + (1 - a) * alto * 1.1, c)
        p.restore()

    def _parrafo(self, p: QPainter, s: str, px: float, x: float, y: float, ancho: float, c: QColor, a: float, lineas: int = 3) -> None:
        while True:                                      # (tan grande como quepa: un aviso largo perdía el final)
            f, out, va = self._f(px, True), [], ""
            for w in s.split():
                if va and self._an(f, va + " " + w) > ancho:
                    out.append(va)
                    va = w
                else:
                    va = (va + " " + w).strip()
            if len(out) < lineas or px <= 11:
                break
            px -= 0.5
        for i, ln in enumerate((out + [va])[:lineas]):
            self._tx(p, ln, f, x, y + px + i * px * 1.45, con(c, c.alphaF() * a))

    @staticmethod
    def _rec(p: QPainter, c: QColor, r: QRectF, rad: float) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(r, rad, rad)

    def _zona(self, i: str, r: QRectF, al: Callable[[], None]) -> None:
        self.zonas.append((i, QRectF(r), al))

    def _aro(self, p: QPainter, i: str, r: QRectF, rad: float, c: QColor) -> None:
        if self.foco == i:
            p.setPen(QPen(c, 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(-6, -6, 6, 6), rad + 6, rad + 6)

    def _pastilla(self, p: QPainter, i: str, s: str, x: float, y: float, px: float, sobre: QColor, al, a: float, principal: bool = True) -> QRectF:
        f = self._f(px, not principal, -0.01)
        alto = round(px * 2.5)
        r = QRectF(x, y, self._an(f, s) + alto * 1.02, alto)
        if a <= 0:
            return r
        e = self.encima.get(i, 0.0)
        p.save()
        p.setOpacity(a)
        p.translate(r.center())
        p.scale(1 + 0.035 * e, 1 + 0.035 * e)
        p.translate(-r.center())
        oscuro = sobre == MANGO or sobre == BLANCO
        fondo, letra = (TINTA, BLANCO) if oscuro and principal else (MANGO, TINTA) if principal else (con(TINTA if oscuro else BLANCO, 0.12 + 0.1 * e), TINTA if oscuro else BLANCO)
        self._rec(p, fondo, r, alto / 2)
        self._tx(p, s, f, x + alto * 0.51, y + alto / 2 + px * 0.355, letra)
        self._aro(p, i, r, alto / 2, TINTA if oscuro else BLANCO)
        p.restore()
        if a > 0.5:
            self._zona(i, r, al)
        return r

    def _redondo(self, p: QPainter, i: str, x: float, y: float, d: float, sobre: QColor, al, a: float, flecha: bool) -> None:
        if a <= 0:
            return
        e, r = self.encima.get(i, 0.0), QRectF(x, y, d, d)
        c = TINTA if sobre in (MANGO, BLANCO) else BLANCO
        p.save()
        p.setOpacity(a)
        self._rec(p, con(c, 0.13 + 0.12 * e), r, d / 2)
        cx, cy = r.center().x(), r.center().y()
        if flecha:
            p.setPen(QPen(c, 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.translate(-3 * e, 0)
            p.drawLine(QPointF(cx - 9, cy), QPointF(cx + 9, cy))
            p.drawPolyline([QPointF(cx - 2, cy - 7.5), QPointF(cx - 9.5, cy), QPointF(cx - 2, cy + 7.5)])
        else:
            self._rec(p, con(c, 0.55), QRectF(cx - 12, cy - 10, 10, 8), 3)
            self._rec(p, c, QRectF(cx - 12, cy - 7 + 1.5 * e, 24, 17 - 1.5 * e), 4)
        p.restore()
        self._aro(p, i, r, d / 2, c)
        if a > 0.5:
            self._zona(i, r, al)

    @staticmethod
    def _hoja(abajo: float, arriba: float, alto: float, rad: float) -> QPainterPath:
        """Un trapecio de esquinas redondas, con el centro de la base en (0, 0)."""
        a, b = abajo / 2, arriba / 2
        i = (b - a) * rad / alto
        q = QPainterPath(QPointF(-a + rad, 0))
        q.quadTo(-a, 0, -a - i, -rad)
        q.lineTo(-b + i, -alto + rad)
        q.quadTo(-b, -alto, -b + rad, -alto)
        q.lineTo(b - rad, -alto)
        q.quadTo(b, -alto, b - i, -alto + rad)
        q.lineTo(a + i, -rad)
        q.quadTo(a, 0, a - rad, 0)
        q.closeSubpath()
        return q

    def _carpeta(self, p: QPainter, cx: float, cy: float, k: float, abre: float, aplasta: float, dentro: Callable[[], None] | None, tapa: QColor, con_icono: bool) -> None:
        p.save()
        if dentro is not None:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(con(TINTA, 0.13))
            p.drawEllipse(QPointF(cx, cy + 5), 158 * k * (1 + aplasta), 13 * k)
        p.translate(cx, cy)
        p.scale(k * (1 + aplasta * 0.7), k * (1 - aplasta))
        fondo = QColor("#3B4270") if tapa == TINTA else TENUES[self.color]
        self._rec(p, fondo, QRectF(-150, -224, 124, 80), 20)
        self._rec(p, fondo, QRectF(-150, -198, 300, 198), 22)
        if dentro is not None:
            dentro()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(tapa)
        p.drawPath(self._hoja(300, 300 + 34 * abre, 168 - 40 * abre, 24))
        if con_icono:
            p.drawImage(QRectF(-28, -112 + 26 * abre, 56, 56 - 7 * abre), self.icono)
        p.restore()

    def _cosa(self, p: QPainter, tipo: int, x: float, y: float, giro: float, k: float, n: int = 0) -> None:
        """0 el programa · 1 una tarjeta de memoria · 2 una foto · 3 los ajustes · 4 a 6 piezas sueltas."""
        p.save()
        p.translate(x, y)
        p.rotate(giro)
        p.scale(k, k)
        otro = COLORES[(self.color + 1 + n % 2) % 3]
        if tipo == 0:
            for i in range(6, 0, -1):
                self._rec(p, con(TINTA, 0.022), QRectF(-42 - i * 1.6, -37 - i * 1.6, 84 + i * 3.2, 84 + i * 3.2), 20 + i * 1.6)
            p.drawImage(QRectF(-46, -46, 92, 92), self.icono)
        elif tipo == 1:
            q = QPainterPath(QPointF(-28, -56))
            q.lineTo(14, -56)
            q.quadTo(22, -56, 27, -51)
            q.lineTo(37, -40)
            q.quadTo(42, -35, 42, -27)
            q.lineTo(42, 42)
            q.quadTo(42, 56, 28, 56)
            q.lineTo(-28, 56)
            q.quadTo(-42, 56, -42, 42)
            q.lineTo(-42, -42)
            q.quadTo(-42, -56, -28, -56)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(otro)
            p.drawPath(q)
            for i in range(4):
                self._rec(p, MANGO, QRectF(-31 + i * 13, -47, 8, 17), 3)
            f = self._f(24)
            self._tx(p, "RAW", f, -self._an(f, "RAW") / 2, 11, BLANCO)
            self._rec(p, con(BLANCO, 0.3), QRectF(-28, 32, 56, 8), 4)
            self._rec(p, MANGO, QRectF(-28, 32, 18 + (n * 13) % 38, 8), 4)
        elif tipo == 2:
            self._rec(p, con(TINTA, 0.05), QRectF(-50, -62, 104, 132), 8)
            self._rec(p, BLANCO, QRectF(-49, -65, 98, 130), 7)
            if self.fotos:
                im = self.fotos[n % len(self.fotos)][1]
                p.drawImage(QRectF(-41, -57, 82, 94), im, QRectF(0, 0, im.width(), im.width() * 94 / 82))
        elif tipo == 3:
            self._rec(p, MANGO, QRectF(-28, -63, 80, 108), 9)
            self._rec(p, BLANCO, QRectF(-40, -54, 80, 108), 9)
            self._rec(p, con(TINTA, 0.85), QRectF(-27, -39, 32, 9), 4.5)
            for i in range(3):
                yy, v = -12 + i * 22, -25 + 50 * ((0.25 + i * 0.37 + n * 0.13) % 1)
                self._rec(p, con(TINTA, 0.15), QRectF(-27, yy - 3, 54, 6), 3)
                self._rec(p, COLORES[i], QRectF(-27, yy - 3, v + 27, 6), 3)
                p.drawEllipse(QPointF(v, yy), 7.5, 7.5)
                p.setBrush(BLANCO)
                p.drawEllipse(QPointF(v, yy), 3.2, 3.2)
        elif tipo == 4:
            self._rec(p, otro, QRectF(-24, -24, 48, 48), 13)
        elif tipo == 5:
            self._rec(p, BLANCO, QRectF(-23, -23, 46, 46), 23)
        else:
            self._rec(p, TINTA, QRectF(-30, -13, 60, 26), 13)
        p.restore()

    def _abanico(self, p: QPainter, s: float, techo: float) -> None:
        """Lo que asoma de la carpeta: cada cosa cae a su tiempo, bota y se queda."""
        for i, (x, y0, g) in enumerate(ASOMA):
            u = 1.0 if self.quieto else lim((s - 0.25 - i * 0.24) / 0.44)
            if u <= 0:
                continue
            d = max(0.0, s - 0.69 - i * 0.24)
            bota = 0 if self.quieto else 16 * math.exp(-7 * d) * math.sin(22 * d)
            self._cosa(p, i, x, mez(techo, y0, u * u) - bota, mez(g * 4 + 20, g, sal(u)), 1, 0 if i == 2 else i)

    def _aplasta(self, s: float) -> float:
        return 0.0 if self.quieto else sum(0.07 * math.exp(-9 * d) * math.cos(24 * d) for d in (s - 0.69 - i * 0.24 for i in range(4)) if d > 0)

    # ------------------------------------------------------------------------------------------------ escenas
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.TextAntialiasing)
        p.scale(self.width() / W, self.height() / H)
        self.zonas = []
        fondo = getattr(self, "_pinta_" + self.escena)(p, self.t - self.te)
        c = TINTA if fondo in (MANGO, BLANCO) else BLANCO
        p.drawImage(QRectF(92, 9, 22, 22), self.icono)
        self._tx(p, f"RawFlow {__version__}", self._f(13, True), 121, 25, c)
        p.end()

    def _col(self, i: int, n: int) -> QRectF:
        hueco, mas = 10, 150
        an = (W - 2 * M - mas - hueco * n) / n if n else 0
        return QRectF(M + i * (an + hueco), 214, an if i < n else mas, 378)

    def _pinta_discos(self, p: QPainter, s: float) -> QColor:
        p.fillRect(QRectF(0, 0, W, H), BLANCO)
        self._sube(p, "¿Dónde?", self._f(87, junta=-0.028), M - 5, 141, TINTA, sal((s - 0.05) / 0.6) if self.sabe else 0)
        n = len(self.discos)
        for i in range(n + 1) if self.sabe else ():
            a = 1.0 if self.quieto else sal((s - 0.12 - i * 0.07) / 0.75)
            c, k = self._col(i, n), f"disco{i}" if i < n else "otra"
            e = self.encima.get(k, 0.0)
            p.save()
            p.translate(0, (1 - a) * (H - 194) - 7 * e)
            r = QRectF(c.x(), c.y(), c.width(), c.height() + 7 * e)
            if i == n:
                self._rec(p, MANGO, r, 26)
                self._mas(p, c, e)
            else:
                self._rec(p, GRIS if self.discos[i].no else COLORES[i % 3], r, 26)
                self._tanque(p, self.discos[i], r, i, e, sal((s - 0.45 - i * 0.07) / 1.1))
            self._aro(p, k, c, 26, TINTA)
            p.restore()
            if a > 0.9:
                self._zona(k, c, self._otra if i == n else lambda i=i: self._elige(ins.propone(self.discos[i].raiz, self.previa), i % 3))
        return BLANCO

    def _tanque(self, p: QPainter, d: ins.Disco, r: QRectF, i: int, e: float, sube: float) -> None:
        """Un disco, lleno hasta donde está ocupado; el nivel se mueve al señalarlo."""
        x, w = r.x() + 22, r.width() - 44
        lleno = 1 - d.libre / d.total if d.total else 0
        nivel, ola = r.bottom() - r.height() * lleno * sube, (0 if self.quieto else 2.5 + 6 * e) * (0.4 + 0.6 * sube)
        caja = QPainterPath()
        caja.addRoundedRect(r, 26, 26)
        p.save()
        p.setClipPath(caja, Qt.ClipOperation.IntersectClip)
        for capa in range(2):
            q = QPainterPath(r.bottomLeft())
            px = 0.0
            while px <= r.width() + 7:
                q.lineTo(r.x() + px, nivel + capa * 7 + ola * math.sin(px / 34 + self.t * (2.6 + capa) + i * 1.7 + capa * 2))
                px += 8
            q.lineTo(r.right() + 8, r.bottom())
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(con(TINTA, 0.14 if capa == 0 else 0.18))
            p.drawPath(q)
        pl = min(165.0, w * 1.08)                        # en el Mac los discos tienen nombre, no letra: la inicial grande y el nombre debajo
        self._tx(p, (d.nombre.strip() or "?")[0].upper(), self._f(pl, junta=-0.028), x - pl * 0.06, r.y() + 62 + pl * 0.72, BLANCO)
        fn = self._f(17, True)
        self._tx(p, QFontMetricsF(fn).elidedText(d.nombre, Qt.TextElideMode.ElideRight, w), fn, x, r.y() + 378 - 66, BLANCO)
        libre = d.no or f"{d.libre:,.0f} GB"
        f = self._f(31, junta=-0.01)
        if self._an(f, libre) > w:
            f = self._f(max(11.0, 31 * w / self._an(f, libre)), junta=-0.01)
        self._tx(p, libre, f, x - 1, r.y() + 378 - 28, BLANCO)
        p.restore()

    def _mas(self, p: QPainter, r: QRectF, e: float) -> None:
        v, c = vai(e), r.center()
        p.save()
        p.translate(c)
        p.save()
        p.rotate(90 * v)
        p.setPen(QPen(con(TINTA, 1 - v), 11, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(-31, 0), QPointF(31, 0))
        p.drawLine(QPointF(0, -31), QPointF(0, 31))
        p.restore()
        if v > 0.01:
            p.setOpacity(v)
            self._carpeta(p, 0, 42, 0.3 * (0.7 + 0.3 * v), e, 0, None, TINTA, False)
        p.restore()

    def _pinta_carpeta(self, p: QPainter, s: float) -> QColor:
        fondo, j = COLORES[self.color], self.juicio
        p.fillRect(QRectF(0, 0, W, H), fondo)
        no = self._impide()
        llega = 1.0 if self.quieto else 1 - math.exp(-7 * s) * math.cos(9 * s)
        d = max(0.0, self.t - self.t_sabe)
        niega = 13 * math.exp(-5 * d) * math.sin(34 * d) if no and not self.quieto else 0
        x, y, k = CARPETA
        self._carpeta(p, x + niega, y + (1 - llega) * 260, k, 1 - 0.35 * self.encima.get("instala", 0.0), 0 if no else self._aplasta(s),
                      lambda: None if no else self._abanico(p, s, -480), BLANCO, True)
        b, f = sal((s - 0.5) / 0.5), self._f(25, junta=-0.01)
        ruta = QFontMetricsF(f).elidedText(str(self.donde).replace(str(Path.home()), "~", 1), Qt.TextElideMode.ElideMiddle, W - 2 * M)
        an = self._an(f, ruta)
        self._sube(p, ruta, f, x - an / 2, 491, BLANCO, b)
        self._rec(p, con(BLANCO, 0.35 + 0.65 * self.encima.get("ruta", 0.0)), QRectF(x - an / 2, 501, an * b, 2), 1)
        if b > 0.5:
            self._zona("ruta", QRectF(x - an / 2 - 10, 462, an + 20, 46), self._otra)
        if no:
            fc = self._f(18, True)
            if self._an(fc, no) > W - 2 * M:
                fc = self._f(max(11.0, 18 * (W - 2 * M) / self._an(fc, no)), True)
            self._tx(p, no, fc, x - self._an(fc, no) / 2, 545, con(MANGO, b))
            self._redondo(p, "vuelve", x - 62, 566, 56, fondo, self._vuelve, b, True)
            self._redondo(p, "cambia", x + 6, 566, 56, fondo, self._otra, b, False)
            return fondo
        if self.solo:                                    # (reparando: va a empezar él solo)
            return fondo
        b = min(b, sal((self.t - self.t_sabe) / 0.5)) if j else 0.0       # (mientras se mira la carpeta, los botones esperan)
        que = j.que if j else "Instalar"
        ab = self._an(self._f(26, junta=-0.01), que) + 65 * 1.02
        r = self._pastilla(p, "instala", que, x - ab / 2, 533, 26, fondo, self._instala, b)
        self._redondo(p, "vuelve", r.x() - 68, 537.5, 56, fondo, self._vuelve, b, True)
        self._redondo(p, "cambia", r.right() + 12, 537.5, 56, fondo, self._otra, b, False)
        dice = "" if j is None else "RawFlow está abierto: se cerrará al empezar." if self.abierta else j.aviso()
        if dice:
            fc = self._f(15, True)
            if self._an(fc, dice) > W - 2 * M:
                fc = self._f(max(10.0, 15 * (W - 2 * M) / self._an(fc, dice)), True)
            self._tx(p, dice, fc, x - self._an(fc, dice) / 2, 625, con(MANGO, b) if j.justo() and not self.abierta else con(BLANCO, 0.92 * b))
        return fondo

    def _numero(self, p: QPainter, n: str, c: QColor, entra: float) -> None:
        self._sube(p, n, self._f(264, junta=-0.034), M - 12, 416, c, entra)
        if self.detalle:
            self._tx(p, self.detalle, self._f(19, True), M, 482, con(c, 0.85))

    def _las_piezas(self, p: QPainter, c: QColor, fondo: QColor) -> None:
        """(1-ene-2027) De qué está hecha la IA y cómo va cada parte: un aro que se cierra y, al acabar, su ✓."""
        if not self.baja_ia:
            return
        x, f = float(M), self._f(15.5, True)
        for i, (n, (va, ve, t)) in enumerate(self.piezas.items()):
            a, an, h = sal((self.t - self.t_ia - 0.25 - i * 0.07) / 0.55), 63 + self._an(f, n), self.t - t
            if a > 0:
                hecha, salta = va >= 1, 0.0 if self.quieto or h > 1.2 else 0.16 * math.exp(-5 * h) * math.cos(13 * h)
                p.save()
                p.setOpacity(a)
                p.translate(x + an / 2, 110 - (1 - a) * 26)
                p.scale(1 + salta, 1 + salta)
                p.translate(-an / 2, 0)
                self._rec(p, con(c, 0.2 if hecha else 0.16 if va > 0 else 0.08), QRectF(0, -20, an, 40), 20)
                o = QPointF(23, 0)
                if hecha:
                    k = 1.0 if self.quieto else sal(h / 0.35)
                    p.setBrush(c)
                    p.drawEllipse(o, 9.5 * k, 9.5 * k)
                    p.setPen(QPen(fondo, 2.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                    p.drawPolyline([QPointF(18.8, 0.3), QPointF(21.9, 3.3), QPointF(27.4, -3.2)])
                else:
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(con(c, 0.3), 3))
                    p.drawEllipse(o, 8, 8)
                    p.setPen(QPen(c, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    if ve > 0.004:
                        p.drawArc(QRectF(15, -8, 16, 16), 90 * 16, -round(360 * 16 * ve))
                self._tx(p, n, f, 42, 5.5, con(c, 1 if hecha or va > 0 else 0.6))
                p.restore()
            x += an + 8

    def _pinta_instalando(self, p: QPainter, s: float) -> QColor:
        fondo, u = COLORES[self.color], vai(s / 0.65)
        p.fillRect(QRectF(0, 0, W, H), fondo)
        n, entra = str(int(self.avance)), sal((s - 0.35) / 0.6)
        self._numero(p, n, BLANCO, entra)
        self._las_piezas(p, BLANCO, fondo)
        m = QRectF(mez(440, 0, u), mez(532, 0, u), mez(200, max(self.avance / 100 * W, 12), u), mez(68, H, u))
        p.save()
        q = QPainterPath()
        q.addRoundedRect(m, mez(34, 0, u), mez(34, 0, u))
        p.setClipPath(q)
        p.fillRect(m, MANGO)
        self._numero(p, n, TINTA, entra)
        self._las_piezas(p, TINTA, MANGO)
        p.restore()

        def dentro() -> None:
            if not self.quieto:                          # llueven cosas en la carpeta mientras trabaja
                for i in range(3):
                    v = (self.t * 0.55 + i / 3) % 1.0
                    if v < 0.62:
                        k = int(self.t * 0.55 + i / 3) * 3 + i
                        self._cosa(p, k % 7, -110 + (k * 53) % 220, mez(-560, -150, (v / 0.62) ** 2), (1 - v / 0.62) * (90 if k % 2 else -90), 0.8, k)
            self._abanico(p, 9, 0)
        a, b = CARPETA, MIENTRAS
        self._carpeta(p, mez(a[0], b[0], u), mez(a[1], b[1], u), mez(a[2], b[2], u), 1, 0, dentro, BLANCO, True)
        if self.baja_ia and not self.dejada:
            self._pastilla(p, "luego", "Dejarla para después", M, 512, 17, MANGO, self._deja_ia, sal((self.t - self.t_ia - 1) / 0.5))
        return MANGO if self.avance / 100 * W > 230 else fondo

    def _pinta_listo(self, p: QPainter, s: float) -> QColor:
        p.fillRect(QRectF(0, 0, W, H), MANGO)
        g = 1.0 if self.quieto else 1 - math.exp(-5 * s) * math.cos(8.5 * s)
        x, y, k = MIENTRAS

        def dentro() -> None:
            self._abanico(p, 9, 0)
            if not self.fotos:
                return
            p.save()                                     # la foto sale de la carpeta todavía en RAW, y se revela
            p.translate(4, mez(-60, -274, g))
            p.rotate(4.5 * g)
            for i in range(7, 0, -1):
                self._rec(p, con(TINTA, 0.026), QRectF(-124 - i * 2, -150 - i * 2, 248 + i * 4, 314 + i * 4), 8 + i * 2)
            self._rec(p, BLANCO, QRectF(-124, -157, 248, 314), 8)
            v = max(0.0, s - 0.45)
            n, u = int(v // 4.1), v % 4.1
            cruda, bien = self.fotos[n % len(self.fotos)]
            r, pasa = QRectF(-115, -148, 230, 296), vai((u - 0.5) / 1.2)
            if n and u < 0.35:
                p.drawImage(r, self.fotos[(n - 1) % len(self.fotos)][1])
                p.setOpacity(u / 0.35)
            p.drawImage(r, cruda)
            p.drawImage(QRectF(-115, -148, 230 * pasa, 296), bien, QRectF(0, 0, bien.width() * pasa, bien.height()))
            if 0 < pasa < 1:
                p.fillRect(QRectF(-116.5 + 230 * pasa, -148, 3, 296), MANGO)
            p.restore()
        self._carpeta(p, x, y, k, 1, 0 if self.quieto else 0.09 * math.exp(-7 * s) * math.sin(20 * s), dentro, BLANCO, True)
        mal = any(c[0] == "mal" for c in self.cosas)
        self._sube(p, "Casi." if mal else "Listo.", self._f(156, junta=-0.028), M - 11, 226, TINTA, sal((s - 0.28) / 0.7))
        for i, (e, t) in enumerate(self.repaso()[:7]):
            a, yy = sal((s - 0.75 - i * 0.09) / 0.45), 278 + i * 27
            if a <= 0:
                continue
            p.save()
            p.setOpacity(a)
            p.translate((1 - a) * -14, 0)
            self._rec(p, VERDE if e == "ok" else ROSA if e == "mal" else con(TINTA, 0.28), QRectF(M, yy - 15, 18, 18), 9)
            p.setPen(QPen(BLANCO, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            if e == "ok":
                p.drawPolyline([QPointF(M + 4.8, yy - 5.8), QPointF(M + 7.9, yy - 2.8), QPointF(M + 13.4, yy - 9.2)])
            elif e == "mal":
                p.drawLine(QPointF(M + 5.8, yy - 9.2), QPointF(M + 12.2, yy - 2.8))
                p.drawLine(QPointF(M + 12.2, yy - 9.2), QPointF(M + 5.8, yy - 2.8))
            else:
                p.drawLine(QPointF(M + 5.2, yy - 6), QPointF(M + 12.8, yy - 6))
            f = self._f(16.5, True)
            self._tx(p, QFontMetricsF(f).elidedText(t, Qt.TextElideMode.ElideRight, 545), f, M + 30, yy, TINTA)
            p.restore()
        b = sal((s - 1.05) / 0.5)
        if self.queda:
            self._parrafo(p, self.queda, 15, M, 466, 540, TINTA, b, 2)
        elif (q := self._le_queda()) is not None:
            self._parrafo(p, ("RawFlow ya está en tu Dock. " if self.en_dock else "") + "Esta ventana se cierra sola.", 15, M, 466, 540, TINTA, b, 2)
            p.fillRect(QRectF(0, H - 6, W * q / self.CIERRA_S, 6), con(TINTA, 0.55 * b))
        x, abre = float(M), lambda: self._abre(self.donde / "RawFlow.app")
        if self.arreglo == "repara":                     # algo no quedó bien: lo primero es repararlo; si solo falta la IA, abrir, y la descarga al lado
            x = self._pastilla(p, "repara", "Reparar", x, 526, 26, MANGO, self._repara, b).right() + 12
            r = self._pastilla(p, "abre", "Abrir así", x, 537.5, 17, MANGO, abre, b, False)
        else:
            r = self._pastilla(p, "abre", "Abrir", x, 526, 26, MANGO, abre, b)
            if self.arreglo == "ia":
                r = self._pastilla(p, "repara", "Seguir con la IA", r.right() + 12, 537.5, 17, MANGO, self._repara, b, False)
        self._redondo(p, "ver", r.right() + 12, 530.5, 56, MANGO, lambda: self._abre(self.donde), b, False)
        return MANGO

    def repaso(self) -> list[tuple[str, str]]:
        """Lo comprobado, en renglones: las IA juntas; lo que no esté bien, con su nombre."""
        out: list[tuple[str, str]] = []
        ia = [c for c in self.cosas if c[1] in MOTOR]
        for e, q, d in self.cosas:
            if q in MOTOR:
                if q == ia[0][1]:
                    bien, faltan = list(dict.fromkeys(c[1].split()[0] for c in ia if c[0] == "ok")), sum(c[0] != "ok" for c in ia)
                    out.append(("mal" if faltan else "ok", "La IA: " + (" · ".join(bien) or "ninguna") + (f" (falta{'n' if faltan > 1 else ''} {faltan})" if faltan else "")))
            elif q == "La Selección" and e == "ok":
                continue                                 # (va dentro de «El programa»)
            elif q == "Todo en su carpeta" and e == "ok":
                out.append((e, "Todo en " + d.replace(str(Path.home()), "~", 1)))
            elif q == "Los programas que usa":
                out.append((e, "Tus programas, todos puestos" if e == "ok" else "Programas: " + d))
            else:
                out.append((e, q if e == "ok" and q != "La IA mira una foto" else f"{q}: {d}"))
        return out

    def _copia(self) -> None:
        """Lo que pasó, con sus horas, al portapapeles: para mandarlo (como en Windows)."""
        from rawflow import __version__
        QApplication.clipboard().setText(f"RawFlow {__version__} · Mac · {self.donde}\n{self.mensaje}\n" + "\n".join(getattr(self.inst, "lineas", [])))
        self.t_copia = self.t

    def _pinta_error(self, p: QPainter, s: float) -> QColor:
        fondo, d = COLORES[self.color], max(0.0, s - 0.35)
        p.fillRect(QRectF(0, 0, W, H), fondo)
        self._sube(p, "No se", self._f(110, junta=-0.028), M - 7, 226, BLANCO, sal((s - 0.2) / 0.6))
        self._sube(p, "pudo.", self._f(110, junta=-0.028), M - 7, 334, BLANCO, sal((s - 0.28) / 0.6))
        b = sal((s - 0.5) / 0.5)
        self._parrafo(p, self.mensaje, 20, M, 372, 572, BLANCO, b, 5)
        x, y, k = MIENTRAS
        self._carpeta(p, x + (0 if self.quieto else 15 * math.exp(-4 * d) * math.sin(30 * d)), y, k, 1 - sal((s - 0.15) / 0.45), 0, lambda: None, BLANCO, True)
        r = self._pastilla(p, "vuelve", "Otro disco", M, 526, 26, fondo, self._vuelve, b)
        r = self._pastilla(p, "otravez", "Otra vez", r.right() + 12, 537.5, 17, fondo, lambda: self._elige(self.donde, self.color), b, False)
        self._pastilla(p, "copia", "Copiado" if self.t - self.t_copia < 2 else "Copiar detalles", r.right() + 10, 537.5, 17, fondo, self._copia, b, False)
        return fondo


def foto(v: Ventana, escena: str, s: float = 9.0) -> QImage:
    """Una escena, como se ve a los `s` segundos de empezar (para mirarla sin instalar nada)."""
    v.escena, v.t, v.te, v.t_ia, v.t_sabe, v.sabe = escena, s, 0.0, 0.0, 0.0, True
    return v.grab().toImage()


def coloca(v: Ventana) -> None:
    """En el centro, y reducida si la pantalla es más pequeña que ella."""
    g = QApplication.primaryScreen().availableGeometry()
    k = min(1.0, (g.width() - 24) / W, (g.height() - 24) / H)
    v.setFixedSize(round(W * k), round(H * k))
    v.move(g.center().x() - v.width() // 2, max(g.y(), g.center().y() - v.height() // 2))


def corre() -> int:
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Instalar RawFlow")
    v = Ventana()
    coloca(v)
    v.show()
    v.raise_()
    v.activateWindow()
    v.empieza()
    return app.exec()
