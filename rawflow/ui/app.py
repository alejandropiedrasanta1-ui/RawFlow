"""Ventana principal de RawFlow: conectas la memoria, escribes el evento y pulsas Empezar."""
from __future__ import annotations


import math
import os
import shutil
import sys
import threading
import time
import weakref
from pathlib import Path

from PySide6.QtCore import (QByteArray, QDate, QEasingCurve, QEvent, QLocale, QPoint, QPointF, QRectF, QSize, Qt, QThread,
                            QTimer, QVariantAnimation, Signal, Slot)
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QTextCharFormat
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                               QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget, QGridLayout)

from rawflow import core
from rawflow import theme as T
from rawflow.core import STEP_DXO, STEP_FINAL, STEP_IMG, STEP_LUM, STEP_MINI, STEP_PRES, STEP_RET, STEP_SEL
from rawflow.pipeline import (PRES_DIR, STEPS, TOGGLEABLE, Pipeline, deliver_dir, effective_off, event_gone_text, event_root,
                       editor, event_cleaned, event_raws, folders, luminar_on, result_count, resume_step)
from rawflow.timing import Estimator, approx, approx_range, end_phrase, fmt, fmt_est, left_header
from rawflow import anim
from rawflow import ux
from rawflow.ui import dibujos, piezas, videos
from rawflow.widgets import (ActivityView, DriveCard, ElidedLabel, EmptyDrives,
                      SlimProgress, StatusLabel, SwitchButton, app_icon, font, hide_from_capture, set_button_icon,
                      tint_titlebar)

APP_NAME = "RawFlow"
_TEST_DIR = core.TEST_DIR            # pruebas: registro y ajustes en una carpeta temporal (ver core.user_settings)
user_settings = core.user_settings


# Espacio que ocupa un evento entero frente a sus RAW. Medido (26-nov-2026, «25 nov 2026»): 31,4 GB de RAW → 99,3 GB
# de evento (3,17×: originales 1,1× · DNG 1,3× · Imagen 0,2× · finales 0,2× · Luminar 0,3× · videos), + margen.
# (7-dic-2026) DNG comprimido (JPEG XL: 10 MB de un CR2 de 31 MB; se cuenta 0,6× por si otra cámara da más) para TODAS
# las fotos (DxO va antes de la Selección): durante el evento ≈ 1,1 + 0,6 + 0,2 + 0,2 + 0,3 + videos. Al terminar se
# borran los RAW originales, pero mientras tanto conviven.
SPACE_FACTOR = 2.6
SPACE_MARGIN = 10 * 1024 ** 3


IMAGEN_APP = Path("/Applications/ImagenAI.app")


# ==========================================================================
# Hilos
# ==========================================================================
_SUELTOS: list = []      # hilos que no pararon a tiempo al cerrar: aquí nadie los destruye trabajando (MainWindow.shutdown)


class DriveWatcher(QThread):
    """Vigila las memorias fuera de la interfaz (diskutil puede tardar y congelaría la ventana)."""
    changed = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stop = False
        self._wake = threading.Event()
        self._fast_until = 0.0

    def stop(self):
        self._stop = True
        self._wake.set()

    def poke(self):
        """Windows avisó de un cambio de dispositivos (WM_DEVICECHANGE): mirar YA y, unos segundos, cada 0,25 s
        (la letra sale antes de que se pueda leer la etiqueta). Antes se esperaba la siguiente vuelta (hasta 0,8 s)."""
        self._fast_until = time.monotonic() + 4.0
        self._wake.set()

    def run(self):
        last = None
        while not self._stop:
            try:
                drives = core.list_drives()
                if self._stop:                     # (4-dic-2026) parado mientras diskutil contestaba: ya no se avisa
                    return                         # (en el Mac de GitHub ese aviso tardío borraba las memorias de p80)
                keys = sorted((d.key, d.vol) for d in drives)     # (la letra y cuál es: pudiste cambiar la tarjeta)
                if keys != last:
                    # olvidar la info de volúmenes que ya no están (otra tarjeta puede montarse igual)
                    for k in list(core._MAC_INFO_CACHE):
                        if k not in {d.key for d in drives}:
                            core._MAC_INFO_CACHE.pop(k, None)
                    last = keys
                    self.changed.emit(drives)
            except Exception:  # noqa: BLE001
                pass
            if self._stop:
                return
            self._wake.wait(0.25 if time.monotonic() < self._fast_until else 0.8)   # cortable y despertable
            self._wake.clear()


class UpdateWorker(QThread):
    """Mira en GitHub si hay versión nueva (o la descarga), sin parar la interfaz."""
    found = Signal(dict)                # hay una versión más nueva: sus datos
    nothing = Signal(bool)              # (21-dic-2026) no hay nada nuevo: True = no se pudo llegar a GitHub
    progress = Signal(float)            # 0..1 de la descarga
    ready = Signal(str, str)            # (ruta del instalador, error)

    def __init__(self, parent=None, info: dict = None, manual: bool = False):
        super().__init__(parent)
        self.info = info                # None = solo mirar; con datos = descargar esa versión
        self.manual = manual            # (21-dic-2026) Soporte › «Buscar ahora»: aunque esté apagada en General
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        from rawflow import __version__, update
        if self.info is None:
            info = update.check(__version__, manual=self.manual)
            if self._stop:
                return
            if info:
                self.found.emit(info)
            else:
                self.nothing.emit(bool(update.NO_NET[0]))
            return
        try:
            path = update.download(self.info, self.progress.emit, lambda: self._stop)
            self.ready.emit(str(path), "")
        except Exception as e:  # noqa: BLE001
            self.ready.emit("", core.error_text(e))


class ScanWorker(QThread):
    progress = Signal(str, int, int)
    counted = Signal(str, list)         # recorrida la memoria: ya se sabe cuántas fotos (antes de mirar horas y gente)
    finished_scan = Signal(str, list)

    def __init__(self, key: str, parent=None, paths=None, bases=(), skip=()):
        super().__init__(parent)
        self.key = key
        self.paths = paths              # carpeta o fotos arrastradas (si no, la memoria `key`)
        self.bases, self.skip = tuple(bases), tuple(skip)      # (23-dic-2026) dónde puede haber eventos a medias…
        self.pend = (None, 0)           # …y de cuál son estas fotos, con cuántas le faltan (core.pending_event)
        self.unread: list = []          # (23-dic-2026) carpetas que están y no se dejaron leer
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        last = [0.0]

        def prog(visited, found):
            now = time.monotonic()
            if now - last[0] > 0.08:
                last[0] = now
                self.progress.emit(self.key, visited, found)

        if self.paths:
            files = core.scan_paths(self.paths, self.key, prog, lambda: self._stop, unread=self.unread)
        else:
            # skip_events: en un disco externo de trabajo (que también sale como «memoria») jamás se entra en las
            # carpetas de eventos ya hechos: sus RAW y sus DNG se movían al evento nuevo, vaciando los anteriores
            files = core.scan_drive(self.key, prog, lambda: self._stop, skip_events=True, unread=self.unread)
        if not self._stop:                        # la tarjeta ya enseña cuántas hay (lo de los eventos llega después)
            self.counted.emit(self.key, files)
        # la hora de cada TOMA (para ver si la memoria trae varios eventos): aquí, en segundo plano, y no al pintar el
        # resumen. (4.26) Varias a la vez: 1.300 NEF 5,8 s → 0,6 s (el disco atiende varias lecturas pequeñas juntas)
        from concurrent.futures.thread import ThreadPoolExecutor
        with ThreadPoolExecutor(8) as ex:
            for _ in ex.map(lambda f: None if self._stop else core.shot_time(f), files):
                pass
        if self._stop:
            return
        # ¿uno o varios eventos? En cada hueco de 4 h o más se mira si es la MISMA gente (≈8 s por hueco; solo si los
        # hay). Lo usa el botón «2 eventos» (se ilumina si son dos claros) y dónde separar si lo pulsas.
        if core.SYSTEM == "Windows" and os.environ.get("RAWFLOW_SIN_APPS") != "1":
            try:
                from rawflow import seleccion_win
                for a, b in core.candidate_gaps(files):
                    if self._stop:
                        return
                    seleccion_win.people_overlap(a, b, lambda: self._stop)
            except Exception:  # noqa: BLE001  (sin caras: deciden las horas)
                pass
        if files and not self._stop:
            try:
                self.pend = core.pending_event(self.bases, files, self.skip)
                if self.paths and self.pend[0]:              # (una carpeta con una COPIA de esas fotos: decía «Aquí están» y luego pedía la
                    lista = (core._move_job_read(self.pend[0]) or ((),))[0]      # memoria; la carpeta de la que salió el evento, sí es)
                    if not {os.path.normcase(q.path) for q in lista} & {os.path.normcase(f.path) for f in files}:
                        self.pend = (None, 0)
            except Exception:  # noqa: BLE001  (sin esto, como una memoria nueva)
                pass
        if not self._stop:
            self.finished_scan.emit(self.key, files)


# ==========================================================================
# Piezas
# ==========================================================================
# 4-dic-2026 · lobby (propuesta 2): nombre y tipo en UNA barra redonda; menú ⚙ con los pasos y los ajustes
# 9-dic-2026 (propuesta 10, «teclas físicas»): Boda / XV años son teclas con relieve; la elegida queda hundida y en lima
# (24-dic-2026: dibujadas, en piezas.KeyPill; con el borde de una hoja de estilo salía una media luna negra debajo)
KIND_KEY_INK = "#B4B8C1"      # texto e icono de la tecla sin pulsar
LOBBY_QSS = f"""
QFrame#lobbyBar {{ background: {T.SURFACE_2}; border: 2px solid {T.BORDER}; border-radius: 42px; }}
QFrame#lobbyBar[focus="true"] {{ border: 2px solid {T.ACCENT}; }}
QLineEdit#lobbyName {{ background: transparent; border: none; padding: 0 4px; color: {T.TEXT};
    font-size: 26px; font-weight: 600; }}
QLineEdit#lobbyName:disabled {{ color: {T.MUTED}; }}
QFrame#lobbyMenu {{ background: {T.SURFACE_2}; border: 1px solid {T.BORDER_HI}; border-radius: {T.R_CARD + 2}px; }}
QFrame#lobbyMenu QLabel {{ background: transparent; }}
"""
# (21-dic-2026) panel de Ajustes con pestañas: barra de pestañas a la izquierda, páginas con tarjetas a la derecha
SETTINGS_QSS = f"""
QFrame#setRail {{ background: {T.BG}; border-bottom-left-radius: {T.R_CARD + 2}px; }}
QPushButton#setTab {{ background: transparent; border: none; border-radius: 10px; color: {T.MUTED}; text-align: left;
    padding: 0 12px; font-size: 14px; font-weight: 600; }}
QPushButton#setTab:hover:!checked {{ background: rgba(255, 255, 255, 0.035); color: {T.TEXT}; }}
QPushButton#setTab:checked {{ color: {T.TEXT}; }}      /* (24-dic-2026) su fondo es piezas.RailGlide, que se desliza de una a otra */
QWidget#setPage {{ background: transparent; }}
QLabel#setTitle {{ color: {T.TEXT}; font-size: 20px; font-weight: 700; }}
QLabel#setPageSub {{ color: {T.MUTED}; font-size: 13px; }}
QLabel#setGroup {{ color: {T.FAINT}; font-size: 11px; font-weight: 700; letter-spacing: 1.4px; padding: 2px 2px 0 6px; }}
QFrame#setCard {{ background: {T.SURFACE}; border: 1px solid {T.BORDER}; border-radius: 14px; }}
QLabel#setRowTitle {{ color: {T.TEXT}; font-size: 14px; font-weight: 600; }}
QLabel#setRowDesc {{ color: {T.MUTED}; font-size: 12px; }}
QLabel#setStepNum {{ background: {T.SURFACE_HOVER}; border-radius: 13px; color: {T.MUTED}; font-size: 12px;
    font-weight: 700; }}
QLabel#setStepNum[on="true"] {{ background: {"#3A3A3F" if T.NUEVA else "#303723"}; color: {T.ACCENT}; }}      /* (opaco: la línea que une los pasos va detrás) */
QFrame#setStat {{ background: {T.SURFACE}; border: 1px solid {T.BORDER}; border-radius: 12px; }}
QFrame#setStat QLabel {{ background: transparent; }}
QLabel#setStatNum {{ color: {T.TEXT}; font-size: 20px; font-weight: 700; }}
QLabel#setStatLbl {{ color: {T.MUTED}; font-size: 11px; font-weight: 600; }}
QWidget#setRow {{ border-radius: 10px; border: 1px solid transparent; }}
QWidget#setRow:hover {{ background: rgba(255, 255, 255, 0.035); }}
QWidget#setRow[hit="true"] {{ background: rgba({T.ACCENT_RGB}, 0.06); border-color: rgba({T.ACCENT_RGB}, 0.28); }}
QLineEdit#setSearch {{ background: {T.BG}; border: 1px solid {T.BORDER_HI}; border-radius: 17px; padding: 0 12px;
    color: {T.TEXT}; font-size: 13px; }}
QLineEdit#setSearch:focus {{ border-color: {T.ACCENT_DIM}; }}
QLabel#setBadgeCount {{ background: {T.SURFACE_HOVER}; border-radius: 9px; color: {T.MUTED}; font-size: 11px;
    font-weight: 700; padding: 1px 7px; }}
QLabel#setBadgeCount[kind="warn"] {{ background: rgba(255, 181, 71, 0.14); color: {T.WARN}; }}
QLabel#setBadgeCount[kind="hit"] {{ background: rgba({T.ACCENT_RGB}, 0.16); color: {T.ACCENT}; }}
QLabel#pcHuella {{ color: {T.ACCENT}; font-size: 20px; font-weight: 700; letter-spacing: 1px; padding-top: 4px; }}
QLabel#pcKey {{ color: {T.MUTED}; font-size: 12px; }}
QLabel#pcVal {{ color: {T.TEXT}; font-size: 12px; }}
QLabel#pcSec {{ color: {T.FAINT}; font-size: 10px; font-weight: 700; letter-spacing: 1.2px; padding-top: 9px; }}
QComboBox#setCombo, QLineEdit#setInput {{ background: {T.BG}; border: 1px solid {T.BORDER_HI}; border-radius: 9px;
    padding: 6px 10px; color: {T.TEXT}; font-size: 13px; }}
QComboBox#setCombo:focus, QLineEdit#setInput:focus {{ border-color: {T.ACCENT_DIM}; }}
""" + piezas.COMBO_QSS + ("" if not T.NUEVA else f"""
QFrame#lobbyMenu {{ background: {T.BG}; border: none; border-radius: 40px; }}
QFrame#setRail {{ background: transparent; border: none; }}
QPushButton#setTab {{ border-radius: 20px; padding: 0 16px; font-size: 15px; font-weight: 500; }}
QPushButton#setTab:hover:!checked {{ background: transparent; }}
QLabel#setTitle {{ font-size: 24px; font-weight: 500; }}
QLabel#setGroup {{ color: {T.MUTED}; font-size: 13px; font-weight: 500; letter-spacing: 0; padding: 4px 2px 0 12px; }}
QFrame#setCard, QFrame#setStat {{ background: {T.SURFACE}; border: none; border-radius: 22px; }}
QLabel#setRowTitle {{ font-size: 15px; font-weight: 500; }}
QLabel#setStatNum {{ font-size: 21px; font-weight: 500; }}
QLabel#setStatLbl {{ font-weight: 500; }}
QWidget#setRow {{ border-radius: 16px; }}
QLineEdit#setSearch {{ background: {T.SURFACE_2}; border: none; border-radius: 18px; }}
QComboBox#setCombo, QLineEdit#setInput {{ background: {T.SURFACE_2}; border: none; border-radius: 15px; padding: 7px 12px; }}
""")
GEAR_QSS = f"""
QPushButton#gearButton {{ background: {T.SURFACE if not T.NUEVA else T.SURFACE_2}; border: 1px solid {T.BORDER}; border-radius: 20px; }}
QPushButton#gearButton:hover {{ border-color: {T.BORDER_HI}; background: {T.SURFACE_HOVER}; }}
"""


def panel() -> QFrame:
    f = QFrame()
    f.setObjectName("panel")
    return f


def label(text: str, name: str = "") -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    return lb


class Stat(QWidget):
    def __init__(self, caption: str, reserve: str = ""):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.value = label("—", "bigNumber")
        self.value.setFont(font(32, QFont.Weight.Bold, tnum=True))       # al contar, las cifras no bailan
        if reserve:   # (4.26) al contar, el ancho cambiaba en cada cifra: las columnas bailaban y «102.2 MB» salía cortado
            from PySide6.QtGui import QFontMetrics
            self.value.setMinimumWidth(QFontMetrics(self.value.font()).horizontalAdvance(reserve) + 4)
        lay.addWidget(self.value)
        lay.addWidget(label(caption, "bigLabel"))
        self._n, self._fmt = 0.0, None
        self._a = QVariantAnimation(self, duration=520, easingCurve=QEasingCurve.Type.OutCubic)
        self._a.valueChanged.connect(lambda v: self._fmt and self.value.setText(self._fmt(float(v))))

    def set_number(self, n: float, fmt) -> None:
        """Pone un número; si cambió y se ve, cuenta desde el anterior hasta el nuevo (no salta de golpe)."""
        n = float(n)
        self._fmt = fmt
        if n == self._n or not self.isVisible() or T.reduce_motion():
            self._a.stop()
            self._n = n
            self.value.setText(fmt(n))
            return
        start = float(self._a.currentValue()) if self._a.state() == QVariantAnimation.State.Running else self._n
        self._a.stop()
        self._n = n
        self._a.setStartValue(start)
        self._a.setEndValue(n)
        self._a.start()


def _qc(c: str) -> QColor:
    """«#RRGGBB», «transparent» o «rgba(r,g,b,a)» → QColor (para animar los colores del tema)."""
    c = c.strip()
    if c.startswith("rgba("):
        r, g, b, a = (float(x) for x in c[5:-1].split(","))
        q = QColor(int(r), int(g), int(b))
        q.setAlphaF(a)
        return q
    if c == "transparent":
        q = QColor(0, 0, 0)
        q.setAlphaF(0.0)
        return q
    return QColor(c)


class BackupWorker(QThread):
    """Copia carpetas enteras a `dest` (cada una con su nombre), en segundo plano. Lo que ya está con el mismo tamaño
    se salta (si se repite, solo copia lo que falte); cada archivo se escribe aparte y se renombra al acabar."""
    done = Signal(bool, str)

    def __init__(self, srcs, dest: Path, parent=None):
        super().__init__(parent)
        self.srcs, self.dest = list(srcs), Path(dest)
        self._stop = False

    def stop(self):
        self._stop = True                  # (al cerrar RawFlow: corta YA, también a mitad de un video; lo copiado vale)

    def _copy(self, f: Path, tmp: Path) -> bool:
        """Copia por trozos para poder cortar a mitad de un archivo grande (un video de 500 MB a un disco lento
        tardaba más que lo que RawFlow espera al cerrarse). False si se cortó."""
        with open(f, "rb") as a, open(tmp, "wb") as b:
            while True:
                if self._stop:
                    return False
                chunk = a.read(8 << 20)
                if not chunk:
                    return True
                b.write(chunk)

    def run(self):
        n = skipped = 0
        size = 0
        tmp = None
        try:
            for src in self.srcs:
                for f in sorted(p for p in Path(src).rglob("*") if p.is_file() and not p.name.startswith(".")):
                    if self._stop:
                        return
                    out = self.dest / src.name / f.relative_to(src)
                    st = f.stat()
                    if out.exists() and out.stat().st_size == st.st_size:
                        skipped += 1
                        continue
                    out.parent.mkdir(parents=True, exist_ok=True)
                    tmp = out.with_name(out.name + ".copiando")
                    if not self._copy(f, tmp):
                        tmp.unlink(missing_ok=True)
                        return
                    if tmp.stat().st_size != st.st_size:
                        raise OSError(f"{f.name} llegó incompleta")
                    os.utime(tmp, ns=(st.st_atime_ns, st.st_mtime_ns))
                    os.replace(tmp, out)
                    tmp = None
                    n += 1
                    size += st.st_size
        except Exception as e:  # noqa: BLE001
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
            self.done.emit(False, f"La copia de seguridad en «{self.dest}» no se completó ({e}). Las fotos y los "
                                  "videos siguen completos en la carpeta del evento.")
            return
        self.done.emit(True, f"Copia de seguridad hecha en «{self.dest}»: {n:,} archivos ({core.human_size(size)})"
                       + (f", {skipped:,} ya estaban" if skipped else "") + ".")


def _inside(path, root) -> bool:
    """¿`path` está dentro de `root` (una unidad «X:\\» o un volumen «/Volumes/SD»)?"""
    try:
        a = os.path.normcase(os.path.abspath(str(path)))
        b = os.path.normcase(os.path.abspath(str(root))).rstrip("\\/")
        return a == b or a.startswith(b + os.sep)
    except (OSError, ValueError):
        return False


def _mix(a: QColor, b: QColor, k: float) -> QColor:
    return QColor.fromRgbF(a.redF() + (b.redF() - a.redF()) * k, a.greenF() + (b.greenF() - a.greenF()) * k,
                           a.blueF() + (b.blueF() - a.blueF()) * k, a.alphaF() + (b.alphaF() - a.alphaF()) * k)


STEP_ICONS = ("ph.download-simple", "ph.aperture", "ph.sparkle", "ph.magic-wand", "ph.user-focus", "ph.sun-horizon",
              "ph.play-circle", "ph.arrows-in")      # uno por paso (4.24: faltaba el de Luminar y CineSlide se quedaba sin icono)


class StepPill(QFrame):
    """Un paso de la secuencia: número, nombre y su carpeta («→ Imagen AI»); al acabar, lo COMPROBADO
    («✓ 597 con Imagen»). Cambia de color con una transición corta. Doble clic: activa o desactiva el paso
    (Imagen AI, Retouch4me, CineSlide)."""
    double_clicked = Signal(int)
    COLORS = {"wait": (T.SURFACE_2, T.BORDER, T.FAINT), "run": (f"rgba({T.ACCENT_RGB},0.10)", T.ACCENT, T.ACCENT),
              "off": ("transparent", T.BORDER, T.FAINT),
              "done": (f"rgba({T.OK_RGB},0.08)", f"rgba({T.OK_RGB},0.45)", T.OK),
              "skip": (f"rgba({T.OK_RGB},0.08)", f"rgba({T.OK_RGB},0.45)", T.OK),
              "error": ("rgba(255,107,107,0.10)", "rgba(255,107,107,0.5)", T.DANGER)}

    WIDE = 150                                     # más estrecha que esto: sin icono (el texto tiene prioridad)
    TIGHT = 118                                    # y más que esto: sin el círculo del número
    ICON_IDLE = "#5B606B"                          # icono en espera: discreto pero visible (antes casi no se veía)

    def __init__(self, n: int, title: str, sub: str):
        super().__init__()
        self.setObjectName("stepPill")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setMinimumHeight(52)                  # con la ventana baja, nombre y carpeta nunca se montan
        self._compact = False
        self.lay = lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 9, 6, 9)
        lay.setSpacing(7)
        self.num = QLabel(str(n))
        self.num.setFixedSize(20, 20)
        self.num.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.num.setFont(font(11, QFont.Weight.Bold))
        lay.addWidget(self.num)
        txt = QVBoxLayout()
        txt.setSpacing(0)
        self.title = ElidedLabel(title, mode=Qt.TextElideMode.ElideRight)   # estrecha: «Retouc…», no se corta a lo bruto
        self.title.setFont(font(12, QFont.Weight.DemiBold))
        self.sub = ElidedLabel(sub, mode=Qt.TextElideMode.ElideRight)   # si no cabe: «…» (y entero al pasar el ratón)
        self.sub.setFont(font(11))
        txt.addWidget(self.title)
        txt.addWidget(self.sub)
        lay.addLayout(txt, 1)
        from rawflow.stepicons import StepIcon            # 29-nov-2026: icono propio de cada paso, que se mueve al trabajar
        self.ico = StepIcon(n - 1, 22)             # (a la derecha; toma el color de su estado)
        self._ico_name = STEP_ICONS[n - 1] if 0 < n <= len(STEP_ICONS) else ""
        lay.addWidget(self.ico)
        lay.addSpacing(4)
        self.sub_text, self.off, self.state, self.note, self.note_state = sub, False, "wait", "", ""
        self.unavail = ""                          # «Solo en Mac»: el paso no existe en este equipo (siempre apagado)
        self._pm_ok = False
        self.toggleable = (n - 1) in TOGGLEABLE
        self._hover = False
        bg, border, _ = self.COLORS["wait"]
        self._from = self._to = (_qc(bg), _qc(border))
        self._k, self._dash = 1.0, False
        self._anim = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=280,
                                       easingCurve=QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._anim_step)
        # 29-nov-2026: mientras el paso trabaja, un brillo recorre su borde (y el fondo respira un poco)
        import time as _time
        self._clock = _time.monotonic
        self._sweep = anim.frame_timer(self, 33, self.update)   # (de precisión en Windows: sin tironcitos)
        # (14-dic-2026, «sigue puliendo») El ratón encima se funde (antes el borde saltaba) y el brillo del paso en
        # marcha ENTRA y SE VA con un fundido (antes aparecía y desaparecía de golpe al empezar y al acabar el paso)
        self._h, self._g = 0.0, 0.0
        self._ha = QVariantAnimation(self, duration=140, easingCurve=QEasingCurve.Type.OutCubic)
        self._ha.valueChanged.connect(lambda v: (setattr(self, "_h", float(v)), self.update()))
        self._ga = QVariantAnimation(self, duration=360, easingCurve=QEasingCurve.Type.InOutQuad)
        self._ga.valueChanged.connect(lambda v: setattr(self, "_g", float(v)))
        self._ga.finished.connect(self._glow_done)
        if self.toggleable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip("Doble clic: activar o desactivar este paso")
        else:
            self.setToolTip("Este paso siempre se hace")
        self.set("wait")

    def _anim_step(self, v):
        self._k = float(v)
        self.update()

    def _hover_to(self, on: bool) -> None:
        self._ha.stop()
        if T.reduce_motion() or not self.isVisible():
            self._h = 1.0 if on else 0.0
            self.update()
            return
        self._ha.setDuration(anim.dur(140 if on else 220))
        self._ha.setStartValue(self._h)
        self._ha.setEndValue(1.0 if on else 0.0)
        self._ha.start()

    def _glow_to(self, on: bool) -> None:
        """El brillo del paso en marcha: entra (on) o se va (off) con un fundido; quieto, ni se pinta ni gira."""
        to = 1.0 if on else 0.0
        self._ga.stop()
        if T.reduce_motion() or not self.isVisible():
            self._g = 0.0 if T.reduce_motion() else to
            self._glow_done()
            return
        if abs(self._g - to) < 1e-6:
            self._glow_done()
            return
        self._sweep.start()                    # (también mientras se va: el brillo se apaga girando)
        self._ga.setDuration(anim.dur(360 if on else 520))
        self._ga.setStartValue(self._g)
        self._ga.setEndValue(to)
        self._ga.start()

    def _glow_done(self) -> None:
        if self._g <= 0.0 or self.state != "run" or T.reduce_motion() or not self.isVisible():
            if self._ga.state() != QVariantAnimation.State.Running:
                self._sweep.stop()
        self.update()

    def enterEvent(self, e):  # noqa: N802
        self._hover = True
        self._hover_to(True)
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        self._hover = False
        self._hover_to(False)
        super().leaveEvent(e)

    def mouseDoubleClickEvent(self, e):  # noqa: N802
        self.double_clicked.emit(int(self.property("n") or 0) - 1)
        e.accept()

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self.ico.setVisible(self._pm_ok and self.width() >= self.WIDE)
        compact = self.width() < self.WIDE
        # 4-dic-2026 (8 pasos con JPEGmini): a 1280 cada paso mide ~99 px y se leía «Selecci…», «JPEGm…». Muy
        # estrecho: sin el círculo del número (el orden ya se ve) y el nombre cabe entero.
        self.num.setVisible(self.width() >= self.TIGHT)
        if compact != self._compact:               # estrecha: menos margen y sin «→», así cabe «Fotos buenas»
            self._compact = compact                # entero (antes «→ Fotos bue…» con la ventana a 1440)
            self.lay.setContentsMargins(*((6, 9, 2, 9) if compact else (8, 9, 6, 9)))
            self.lay.setSpacing(5 if compact else 7)
            self.set(self.state)

    def _sub_display(self, text: str) -> str:
        return text[2:] if self._compact and text.startswith("→ ") else text

    def set_unavailable(self, text: str, tip: str = ""):
        """El paso no existe en este equipo (la Selección IA en Windows): apagado siempre, con `text` en vez de
        «Desactivado», sin tachar y sin invitar al doble clic."""
        self.unavail = text
        self.toggleable = False
        self.setCursor(Qt.CursorShape.ArrowCursor)
        if tip:
            self.setToolTip(tip)
        self.set_off(True)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg = _mix(self._from[0], self._to[0], self._k)
        border = _mix(self._from[1], self._to[1], self._k)
        if self._h > 0.0 and self.toggleable and self.state in ("wait", "done", "skip", "error"):
            border = _mix(border, QColor(T.ACCENT if self.state == "wait" and not self.off else T.BORDER_HI),
                          0.55 * self._h)
        pen = QPen(border, 1.0, Qt.PenStyle.CustomDashLine if self._dash else Qt.PenStyle.SolidLine)
        if self._dash:
            pen.setDashPattern([4, 3])
        p.setPen(pen)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        gl = self._g
        running = gl > 0.0 and self._sweep.isActive()
        if running:                                # el fondo respira despacio
            t = self._clock()
            k = 0.5 + 0.5 * math.sin(t * 2.2)
            bg = _mix(bg, QColor(*T.rgb(T.ACCENT), 46), 0.35 * k * gl)
        p.setBrush(bg)
        p.drawRoundedRect(r, 12, 12)
        if running:                                # brillo que recorre el borde (con su fundido de entrada y salida)
            from PySide6.QtGui import QConicalGradient
            ang = (t * 140) % 360
            g = QConicalGradient(r.center(), -ang)
            hi, lo = int(255 * gl), int(40 * gl)
            g.setColorAt(0.0, QColor(*T.rgb(T.ACCENT), hi))
            g.setColorAt(0.10, QColor(*T.rgb(T.ACCENT), lo))
            g.setColorAt(0.5, QColor(*T.rgb(T.ACCENT), 0))
            g.setColorAt(0.90, QColor(*T.rgb(T.ACCENT), lo))
            g.setColorAt(1.0, QColor(*T.rgb(T.ACCENT), hi))
            p.setPen(QPen(g, 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 11.5, 11.5)

    def set_off(self, off: bool):
        """Paso desactivado: gris, «–» y «Desactivado» (se ve antes de empezar y durante el proceso)."""
        self.off = off or bool(self.unavail)
        self.set(self.state)

    def set_note(self, state: str, text: str):
        """Lo comprobado al acabar el paso («✓ 597 con Imagen»): en lugar de la carpeta, hasta el próximo evento."""
        self.note, self.note_state = text, state
        self.set(self.state)

    def set(self, state: str):
        self.state = state
        if self.off and state == "wait":
            state = "off"
        bg, border, fg = self.COLORS.get(state, self.COLORS["wait"])
        new = (_qc(bg), _qc(border))
        if (new[0].rgba(), new[1].rgba()) != (self._to[0].rgba(), self._to[1].rgba()):
            cur = (_mix(self._from[0], self._to[0], self._k), _mix(self._from[1], self._to[1], self._k))
            self._from, self._to = cur, new
            self._anim.stop()
            if T.reduce_motion() or not self.isVisible():
                self._k = 1.0
            else:
                self._k = 0.0
                self._anim.start()
        self._dash = state == "off"
        mark = {"done": "✓", "skip": "✓", "error": "!", "off": "–"}.get(state)
        old_num = self.num.text()
        if mark:
            self.num.setText(mark)
        elif self.num.text() in ("✓", "!", "–"):
            self.num.setText(str(self.property("n") or ""))
        if self.num.text() != old_num and self.num.isVisible():
            anim.fade_in(self.num, 240, start=0.15)     # (el «3» que pasa a «✓» se funde, no salta)
        note = {"ok": "✓ ", "warn": "! ", "off": "– "}.get(self.note_state, "") + self.note if self.note else ""
        self.sub.setText((self.unavail or "Desactivado") if state == "off" else (note or self._sub_display(self.sub_text)))
        self.num.setStyleSheet(f"background:{border if state not in ('wait', 'off') else T.BORDER}; color:"
                               f"{T.ACCENT_INK if state in ('run', 'done', 'skip') else T.TEXT}; border-radius:10px;")
        self.title.setStyleSheet(f"color:{T.TEXT if state not in ('wait', 'off') else T.MUTED};"
                                 + (" text-decoration: line-through;" if state == "off" and not self.unavail else ""))
        note_col = {"ok": T.OK, "warn": T.DANGER}.get(self.note_state) if self.note and state != "off" else None
        self.sub.setStyleSheet(f"color:{note_col or (fg if state != 'wait' else T.FAINT)};")
        was = getattr(self, "_last_state", None)
        self._last_state = state
        self.ico.set_state(fg if state not in ("wait", "off") else self.ICON_IDLE, state == "run",
                           pop=state in ("done", "skip") and was == "run")
        self._pm_ok = True
        self.ico.setVisible(self.width() >= self.WIDE)
        # el brillo del borde solo se anima si la pastilla SE VE: durante el evento la ventana está oculta tras la
        # pantalla de proceso y el temporizador giraba 30 veces por segundo durante horas para nada (ver showEvent)
        self._glow_to(state == "run" and not T.reduce_motion())
        self.update()

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        if self.state == "run" and not T.reduce_motion():
            if self._ga.state() != QVariantAnimation.State.Running:
                self._g = 1.0
            self._sweep.start()

    def hideEvent(self, e):  # noqa: N802
        super().hideEvent(e)
        self._ga.stop()
        self._g = 1.0 if self.state == "run" else 0.0      # (al volver a verse, como estaba; sin fundidos a medias)
        self._sweep.stop()


class CompareBar(QWidget):
    """5-dic-2026 (4.65): al terminar, debajo de cada paso, lo que tardó de verdad frente a lo estimado. La barra es el
    tiempo real (verde; ámbar si se pasó más de un 25 %) y la rayita blanca, lo estimado. Todas a la misma escala, así
    se ve de un vistazo qué paso se llevó el evento. Siempre ocupa su sitio (vacía no pinta): la lista no salta."""
    H = 4

    def __init__(self):
        super().__init__()
        self.setFixedHeight(self.H)
        self.real = self.est = self.scale = 0.0

    def set(self, real: float, est: float, scale: float):
        self.real, self.est, self.scale = real, est, scale
        self.update()

    def clear(self):
        if self.scale:
            self.set(0.0, 0.0, 0.0)

    def paintEvent(self, e):  # noqa: N802
        if self.scale <= 0 or self.real <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        w, h = self.width(), self.height()
        p.setBrush(QColor(255, 255, 255, 18))
        p.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
        over = self.est > 0 and self.real > self.est * 1.25
        p.setBrush(QColor(T.WARN if over else T.OK))
        p.drawRoundedRect(QRectF(0, 0, max(h, w * min(1.0, self.real / self.scale)), h), h / 2, h / 2)
        if self.est > 0:
            x = w * min(1.0, self.est / self.scale)
            p.setBrush(QColor(255, 255, 255, 210))
            p.drawRect(QRectF(max(0.0, x - 1), -1, 2, h + 2))
        p.end()


def compare_line(names: list[str], real: list[float | None], est: list[float]) -> str:
    """Una línea para el registro: «Tiempos: DxO 38:11 (estimado 35:00) · …»; solo los pasos que trabajaron."""
    parts = [f"{n} {fmt(r)} (estimado {fmt(e)})" for n, r, e in zip(names, real, est) if r and r >= 1 and e > 0]
    return ("Tiempos: " + " · ".join(parts)) if parts else ""


def event_summary_line(n: int, real: list[float | None], retries: list[dict] = (), gaps: float = 0.0,
                       fallbacks: int = 0, busy: tuple = (0.0, 0), stopped: int = None) -> str:
    """(20-dic-2026, MEJORAS-400 nº 146, 149 y 152) Resumen al final del registro: fotos, tiempo de trabajo, fotos por
    minuto del evento entero y el tiempo perdido en reintentos (sumado de las líneas «↻ REINTENTO», nº 151).
    `stopped`: (22-dic-2026) el paso en el que se paró. Sin acabar no hay «fotos/min» que valga: decía «1,044 fotos en
    1 h 08 min · 15,3 fotos/min» de un evento parado en el paso 4 de 8."""
    work = sum(r for r in real if r and r >= 1)
    if n <= 0 or work <= 0:
        return ""
    if stopped is not None and 0 <= stopped < len(STEPS):
        line = f"Resumen: {n:,} fotos · parado en el paso {stopped + 1} ({STEPS[stopped][0]}) tras {fmt(work)} de trabajo"
    else:
        line = f"Resumen: {n:,} fotos en {fmt(work)} · {n / (work / 60):.1f} fotos/min"
    retries = list(retries or ())
    if retries:
        lost = sum(float(r.get("segundos") or 0) for r in retries)
        line += f" · {len(retries)} reintento{'s' if len(retries) != 1 else ''} ({fmt(lost)} perdidos)"
    else:
        line += " · sin reintentos"
    if gaps >= 1:                                       # (20-dic-2026, nº 183) cerrar y abrir programas entre pasos
        line += f" · {fmt(gaps)} entre pasos"
    if busy and busy[0] >= 1:                           # (nº 147) lo que RawFlow tuvo el ratón y el teclado
        line += f" · ratón y teclado ocupados {fmt(busy[0])} ({busy[1]} acciones)"
    if fallbacks:                                       # (nº 176) rótulos que no se leyeron y se pulsaron por su sitio
        line += f" · {fallbacks} clic{'s' if fallbacks != 1 else ''} por su sitio (sin leer el rótulo)"
    return line


def _busy_now() -> tuple:
    """(nº 147) (segundos, acciones) con el ratón y el teclado en manos de RawFlow en este evento (solo Windows)."""
    if sys.platform != "win32":
        return (0.0, 0)
    try:
        from rawflow import winscreen
        return winscreen.busy_take()
    except Exception:  # noqa: BLE001
        return (0.0, 0)


def compare_previous(items: list, name: str, folder: str, n: int, secs: float) -> str:
    """(20-dic-2026, MEJORAS-400 nº 199) Este evento frente al anterior del MISMO tipo («Boda», «XV años»: la primera
    palabra del nombre) que terminó bien y tenía más de 30 fotos: «Frente a «Boda - 5 dic 2026» (312 fotos, 2,1
    fotos/min): este, 1,9 fotos/min (−10 %)». "" si no hay con qué comparar."""
    kind = (name.split(" - ")[0] or name).strip().lower()
    if not kind or n <= 0 or secs <= 0:
        return ""
    for it in reversed(items or []):
        # (23-dic-2026) «parcial»: un segundo pase o un «Reintentar», que no hicieron el evento entero en ese tiempo
        if (it.get("ok") and not it.get("parcial") and str(it.get("carpeta", "")) != str(folder) and int(it.get("fotos") or 0) > 30
                and float(it.get("segundos") or 0) > 0
                and str(it.get("nombre", "")).split(" - ")[0].strip().lower() == kind):
            a = int(it["fotos"]) / (float(it["segundos"]) / 60)
            b = n / (secs / 60)
            d = (b / a - 1) * 100
            return (f"Frente a «{it.get('nombre')}» ({int(it['fotos']):,} fotos, {a:.1f} fotos/min): este, "
                    f"{b:.1f} fotos/min ({'+' if d >= 0 else '−'}{abs(d):.0f} %)")
    return ""


def space_after(left: float, want: float, n: int) -> str:
    """(20-dic-2026, MEJORAS-400 nº 136) Tras este evento, para cuántas fotos más alcanza el disco (con lo que ocupa
    cada foto de ESTE evento con todos sus pasos): «  ·  después, sitio para ~2,300 fotos más»."""
    if n <= 0 or want <= 0 or left <= 0:
        return ""
    more = int(left / (want / n))
    if more < 50:
        return "  ·  después, casi lleno"
    more = int(round(more, -2)) if more >= 1000 else int(round(more, -1))
    return f"  ·  después, sitio para ~{more:,} fotos más"


STEP_SHOTS_KEEP = 24              # (nº 168) capturas de la pantalla de proceso que se guardan (3 eventos de 8 pasos)


def save_step_shot(widget, folder: Path, i: int, state: str, side: int = 1280) -> Path | None:
    """(20-dic-2026, MEJORAS-400 nº 168) La pantalla de proceso al terminar el paso i, en «diagnostico»
    («20261220-195737-paso8-done.jpg», 1280 px, ~150 KB): para ver luego qué decía en cada momento. Se quedan las
    STEP_SHOTS_KEEP últimas."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    pm = widget.grab()
    if pm.isNull():
        return None
    img = pm.toImage()
    if img.width() > side:
        img = img.scaledToWidth(side, Qt.TransformationMode.SmoothTransformation)
    f = folder / f"{time.strftime('%Y%m%d-%H%M%S')}-paso{i + 1}-{state}.jpg"
    if not img.save(str(f), "JPG", 82):
        return None
    for old in sorted(folder.glob("*-paso*-*.jpg"))[:-STEP_SHOTS_KEEP]:
        old.unlink(missing_ok=True)
    return f


def imagen_cost_line(before: dict, after: dict) -> str:
    """(20-dic-2026, MEJORAS-400 nº 150) Cuántas fotos de la prueba de Imagen gastó el evento: lo que quedaba al
    empezar menos lo que queda al acabar, según el registro de Imagen («Imagen: este evento gastó 479 fotos de
    prueba · quedan 1,521 de 2,000»). Con plan de pago, o si no se sabe, nada."""
    if not before or not after or not before.get("prueba") or not after.get("prueba"):
        return ""
    q0, q1 = before.get("quedan"), after.get("quedan")
    if q0 is None or q1 is None or q1 > q0 or after.get("cuando") == before.get("cuando"):
        return ""
    tot = f" de {after['total']:,}" if after.get("total") else ""
    return f"Imagen: este evento gastó {q0 - q1:,} fotos de prueba · quedan {q1:,}{tot}"


def resumed_banner(start: int) -> str:
    """(20-dic-2026, MEJORAS-400 nº 40) Al retomar un evento, la franja de arriba lo dice unos segundos: «Retomado:
    sigue desde el paso 5 (Retouch4me) · 4 pasos ya hechos». Desde el paso 1, nada."""
    if not 0 < start < len(STEPS):
        return ""
    return (f"Retomado: sigue desde el paso {start + 1} ({STEPS[start][0]})  ·  {start} paso"
            f"{'s' if start != 1 else ''} ya hecho{'s' if start != 1 else ''}")


def retry_banner(line: str, total: int) -> str:
    """(20-dic-2026, MEJORAS-400 nº 39 y 145) De «↻ REINTENTO | paso 6 Luminar Neo | intento 1 de 3 | 40 s | causa: …»
    (nº 151), la franja de la pantalla de proceso: «Luminar Neo: intento 2 de 3 · 1 reintento en este evento»."""
    import re as _re
    m = _re.match(r"↻ REINTENTO \| paso \d+ (.+?) \| intento (\d+) de (\d+) \|", line)
    if not m:
        return ""
    return (f"{m.group(1)}: intento {int(m.group(2)) + 1} de {m.group(3)}  ·  {total} reintento"
            f"{'s' if total != 1 else ''} en este evento")


def past_step_times(log: Path, event: str, tail: int = 4_000_000) -> dict:
    """(20-dic-2026, MEJORAS-400 nº 129) {paso: «12:05»} con lo que tardó cada paso de ESE evento la última vez que
    trabajó de verdad (las líneas «[paso N …] done  en 12:05» del registro tras su «=== EVENTO»). Al retomar un
    evento, los pasos ya hechos dicen su tiempo en vez de «—». Los «en 0 s» (ya estaba hecho) no cuentan."""
    import os as _os
    import re as _re
    try:
        with open(log, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - tail))
            txt = f.read().decode("utf-8", "replace")
    except OSError:
        return {}
    want = _os.path.normcase(str(event).rstrip("\\/"))
    cur, out = None, {}
    for line in txt.splitlines():
        body = line[21:] if len(line) > 21 else ""
        if body.startswith("=== EVENTO "):
            cur = _os.path.normcase(body[len("=== EVENTO "):].split("  (")[0].strip().rstrip("\\/"))
            continue
        if cur != want:
            continue
        m = _re.match(r"\[paso (\d+) [^\]]*\] done\s+en (.+?)(?: \(estimado|$)", body)
        if m and m.group(2).strip() not in ("0 s", "1 s"):
            out[int(m.group(1)) - 1] = m.group(2).strip()
    return out


def step_line(el: float, rem: float, now: float = None) -> str:
    """El tiempo del paso en marcha: «11:27  ·  faltan 25 min  ·  acaba 7:33 PM». (20-dic-2026, MEJORAS-400 nº 128) la
    hora en que acaba ESTE paso, no solo el evento; con menos de 2 min, sin hora (cambiaría a cada momento)."""
    if rem <= 1:
        return f"{fmt(el)}  ·  casi"
    line = f"{fmt(el)}  ·  faltan {fmt_est(rem)}"
    if rem >= 120:
        from rawflow.timing import clock
        line += f"  ·  acaba {clock((time.time() if now is None else now) + rem)}"
    return line


def double_warning(name: str, elapsed: float, est: float) -> str:
    """(20-dic-2026, MEJORAS-400 nº 172) Aviso cuando un paso lleva el DOBLE de lo que suele tardar (su estimación sale
    del ritmo de los últimos eventos): algo lo frena (otra app usando la tarjeta, un aviso tapando el programa…).
    Solo pasos de 2 min o más (en los cortos, el doble es ruido)."""
    if est < 120 or elapsed < 2 * est:
        return ""
    return f"⚠ {name} lleva {fmt(elapsed)}, el doble de lo que suele tardar ({fmt(est)}): algo lo está frenando."


class ClockWatch:
    """(20-dic-2026, MEJORAS-400 nº 164) ¿Cambió la hora del sistema durante el evento (ajuste a mano, cambio de zona
    al viajar, sincronización)? Se compara lo que avanzó el reloj de la pared con lo que avanzó el reloj monotónico
    (el que usan todas las mediciones de RawFlow, nº 181): si difieren más de `limit` s, las horas del registro y la
    «hora de fin» saltan aunque los tiempos medidos sigan bien. Devuelve el salto (s) la primera vez; luego, 0."""

    def __init__(self, limit: float = 60.0, wall=None, mono=None):
        self.limit = limit
        self.wall, self.mono = wall or time.time, mono or time.monotonic
        self.w0, self.m0 = self.wall(), self.mono()

    def jump(self) -> float:
        w, m = self.wall(), self.mono()
        d = (w - self.w0) - (m - self.m0)
        if abs(d) > self.limit:
            self.w0, self.m0 = w, m                   # (un solo aviso por salto)
            return d
        return 0.0


def key_label(combo: str, mac: bool | None = None) -> str:
    """(21-dic-2026) «Ctrl+F» como se pulsa en este equipo: en el Mac «⌘F» (Qt pone Ctrl = ⌘ allí)."""
    mac = sys.platform == "darwin" if mac is None else mac
    return combo.replace("Ctrl+", "⌘") if mac else combo


def run_stamp() -> str:
    """(20-dic-2026, MEJORAS-400 nº 154 y 196) Al empezar cada evento: versión exacta, cuándo se compiló y la zona
    horaria (un evento de viaje no se confunde con las horas del registro)."""
    import sys as _s
    from rawflow import __version__
    try:
        src = Path(_s.executable) if getattr(_s, "frozen", False) else Path(__file__)
        built = time.strftime("%Y-%m-%d %H:%M", time.localtime(src.stat().st_mtime))
    except OSError:
        built = "?"
    z = time.strftime("%z")
    zona = f"UTC{z[:3]}:{z[3:]}" if len(z) == 5 else (z or "?")
    return f"RawFlow {__version__} · compilado {built} · hora local {zona}"


class TimePanel(QFrame):
    """Tiempos de cada paso: estimado antes de empezar; transcurrido y restante durante."""

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.title = label("TIEMPO ESTIMADO", "sectionTitle")
        lay.addWidget(self.title)
        lay.addSpacing(10)
        self.rows = []
        self.bars: list[CompareBar] = []
        # (8-dic-2026) los 8 pasos van en una caja que se esconde en pantallas bajas (set_compact): a 1280×720 o
        # 1366×768 ocupaban el panel y la tarjeta de la memoria salía cortada
        self.rows_box = QWidget()
        rbl = QVBoxLayout(self.rows_box)
        rbl.setContentsMargins(0, 0, 0, 0)
        rbl.setSpacing(0)
        lay.addWidget(self.rows_box)
        for i, (t, _) in enumerate(STEPS, 1):
            r = QHBoxLayout()
            r.setContentsMargins(0, 7, 0, 7 - CompareBar.H)        # (la barra de abajo ocupa lo que se quita)
            name = QLabel(f"<span style='color:{T.FAINT}'>{i}</span>&nbsp;&nbsp;&nbsp;{t}")   # número atenuado
            name.setFont(font(13, QFont.Weight.DemiBold, tnum=True))
            val = QLabel("—")
            val.setFont(font(13, QFont.Weight.Medium, tnum=True))      # misma letra que el resto, cifras alineadas
            val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            r.addWidget(name, 1)
            r.addWidget(val)
            rbl.addLayout(r)
            bar = CompareBar()
            rbl.addWidget(bar)
            self.bars.append(bar)
            self.rows.append((name, val))
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background:{T.BORDER};")
        lay.addSpacing(6)
        lay.addWidget(line)
        lay.addSpacing(10)
        tr = QHBoxLayout()
        self.total_name = QLabel("Total")
        self.total_name.setFont(font(15, QFont.Weight.Bold))
        self.total = QLabel("—")
        self.total.setFont(font(22, QFont.Weight.Bold))
        self.total.setStyleSheet(f"color:{T.ACCENT};")
        self.total.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        tr.addWidget(self.total_name, 1)
        tr.addWidget(self.total)
        lay.addLayout(tr)
        self.foot = label("", "faint")
        self.foot.setAlignment(Qt.AlignmentFlag.AlignRight)
        lay.addSpacing(4)
        lay.addWidget(self.foot)
        self.basis = label("", "faint")             # en qué se basa la estimación («según 43 mediciones reales»)
        self.basis.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.basis.setStyleSheet(f"color:{T.FAINT}; font-size:11px;")
        self.basis.hide()
        lay.addWidget(self.basis)
        # (24-dic-2026) en pantallas bajas los 8 pasos se escondían y quedaba el título solo: van en una barra (al pasar el ratón, cada uno)
        self.strip = piezas.TimeStrip([s[0] for s in STEPS], approx)
        self.strip.hide()
        lay.insertWidget(lay.indexOf(self.rows_box), self.strip)
        self.est = [0.0] * len(STEPS)
        self.start = [0.0] * len(STEPS)
        self.dur: list[float | None] = [None] * len(STEPS)
        self.cur = -1
        self.t0 = 0.0
        self.frac = -1.0
        self.off: set = set()
        self.unavailable: dict[int, str] = {}       # pasos que no existen en este equipo: {paso: «solo en Mac»}

    def set_compact(self, on: bool) -> None:
        """(8-dic-2026) En pantallas bajas, solo el total (los pasos, al pasar el ratón por él)."""
        if self.rows_box.isHidden() == on:
            return
        self.rows_box.setVisible(not on)
        self.strip.setVisible(on)
        self._total_tip()

    def _total_tip(self) -> None:
        tip = "\n".join(f"{i}. {STEPS[i - 1][0]}: {v.text()}" for i, (_, v) in enumerate(self.rows, 1)) \
            if self.rows_box.isHidden() else ""
        self.total.setToolTip(tip)
        self.total_name.setToolTip(tip)

    @staticmethod
    def _put(lbl: QLabel, text: str):
        """Cambia un valor con un fundido corto (no salta de golpe); si no cambió, nada. (14-dic-2026) Un reloj que
        avanza («0:02», «0:03»…) cambia sin fundido: antes volvía a fundirse desde el 20 % cada segundo."""
        old = lbl.text()
        if old != text:
            lbl.setText(text)
            from rawflow.widgets import _shape
            if _shape(old) != _shape(text):
                anim.fade_in(lbl, 260, start=0.2)

    def _style(self, i: int, state: str):
        name, val = self.rows[i]
        col = {"wait": T.MUTED, "run": T.ACCENT, "done": T.OK, "error": T.DANGER, "off": T.FAINT}[state]
        # apagado: atenuado (antes salía en blanco, más visible que los pasos que sí se van a hacer)
        anim.tint(name, {'wait': T.MUTED, 'off': T.FAINT}.get(state, T.TEXT))     # (con fundido, no de golpe)
        anim.tint(val, col)

    def show_estimate(self, est: list[float]):
        self.strip.set_times(est)
        self.title.setText("TIEMPO ESTIMADO")
        for b in self.bars:
            b.clear()
        self.est = list(est)
        for i, e in enumerate(est):
            if i in self.unavailable:
                self.rows[i][1].setText(self.unavailable[i])
                self._style(i, "off")
            elif i in self.off and i != STEP_IMG:         # Imagen desactivado aún tiene Bridge: su tiempo cuenta
                self.rows[i][1].setText("desactivado")
                self._style(i, "off")
            else:
                self._put(self.rows[i][1], approx(e) + ("  · solo Bridge" if i in self.off else ""))
                self._style(i, "wait")
        self.total_name.setText("Total")
        self._put(self.total, approx(sum(est)))
        self.foot.setText(f"Termina {end_phrase(sum(est))}")
        self._total_tip()

    def set_basis(self, per_step: list[str], summary: str):
        """De dónde sale cada tiempo (30-nov-2026, «datos más reales»): al pasar el ratón por un paso, cuántas veces se
        midió en este equipo y cómo fue la última; debajo del total, cuántas mediciones reales hay detrás."""
        for (name, val), tip in zip(self.rows, per_step):
            name.setToolTip(tip)
            val.setToolTip(tip)
        self.basis.setText(summary[:1].upper() + summary[1:] + " en este equipo" if summary else "")
        self.foot.setToolTip(self.basis.text())        # (25-dic-2026: de dónde sale, al pasar el ratón por la hora)

    def begin_run(self, est: list[float], start_at: int, past: dict = None):
        self.basis.hide()                           # durante el proceso mandan los tiempos reales de cada paso
        for b in self.bars:
            b.clear()
        self.title.setText("TIEMPO DEL PROCESO")
        self._frac0 = None                          # (21-dic-2026, revisión) el avance de partida es de ESTE arranque
        self.est = (list(est) + [0.0] * len(STEPS))[:len(STEPS)]   # (una estimación de antes, con un paso menos, no falla)
        self.dur = [0.0 if i < start_at else None for i in range(len(STEPS))]
        # cada evento mide desde cero: con las horas de inicio del evento anterior, al reintentar los pasos ya hechos
        # salían con «✓ 15:00» (el rato desde entonces) y ese tiempo falso se guardaba como medición real
        self.start = [0.0] * len(STEPS)
        self.gaps, self._last_end = 0.0, 0.0           # (nº 183) tiempo entre pasos de este arranque
        self._try0, self._run_f0 = 0.0, None           # (22-dic-2026) el intento en marcha (ver `retry`)
        self.lost = [0.0] * len(STEPS)                 # y lo perdido en reintentos, por paso
        self.cur, self.t0, self.frac = -1, time.monotonic(), -1.0
        for i in range(len(STEPS)):
            if i in self.unavailable:
                self._style(i, "off")
                self.rows[i][1].setText(self.unavailable[i])
            elif i >= start_at and i in self.off and i != STEP_IMG:
                self._style(i, "off")
                self.rows[i][1].setText("desactivado")
            else:
                self._style(i, "done" if i < start_at else "wait")
                # (20-dic-2026, nº 129) lo que tardó de verdad en el intento anterior (del registro), no «—»
                self.rows[i][1].setText((f"✓ {past[i]} (antes)" if past and i in past else "—") if i < start_at
                                        else approx(self.est[i]))
        self.tick()

    def step(self, i: int, state: str):
        now = time.monotonic()
        if state == "run":
            self.cur, self.frac = i, -1.0
            self.start[i] = now
            # (21-dic-2026, revisión) al reintentar un paso a medias, el avance de partida del intento anterior no
            # vale: «faltan» salía casi en cero (contaba lo ya hecho como hecho en este rato)
            self._frac0 = None
            self._try0, self._run_f0 = 0.0, None        # (22-dic-2026) primer intento de este paso
            last = getattr(self, "_last_end", 0.0)      # (20-dic-2026, nº 183) cerrar uno y abrir el siguiente
            if last and now > last:
                self.gaps = getattr(self, "gaps", 0.0) + (now - last)
            self._last_end = 0.0
            self._style(i, "run")
        elif state == "off":
            self.dur[i] = (now - self.start[i]) if self.start[i] else 0.0
            self._style(i, "off")
            self.rows[i][1].setText(self.unavailable.get(i) or
                                    ("desactivado" + (f"  · {fmt(self.dur[i])}" if self.dur[i] >= 1 else "")))
            if i == self.cur:
                self.cur = -1
        elif state in ("done", "skip", "error") and self.start[i]:
            self.dur[i] = now - self.start[i]
            self._last_end = now
            self._style(i, "error" if state == "error" else "done")
            self._put(self.rows[i][1], ("✗ " if state == "error" else "✓ ") + fmt(self.dur[i]))
            if i == self.cur:
                self.cur = -1
        self.tick()

    def set_future(self, est: list[float]) -> None:
        """(22-dic-2026) Otra estimación para los pasos que aún NO empezaron (tras la Selección IA se sabe cuántas fotos
        quedan). Los ya hechos y el que está en marcha conservan la suya: con ella se comparan al terminar."""
        for i in range(len(STEPS)):
            if i >= len(est) or i == self.cur or self.dur[i] is not None or i in self.unavailable:
                continue
            if i in self.off and i != STEP_IMG:
                continue
            self.est[i] = est[i]
            self._put(self.rows[i][1], approx(est[i]))
        self.tick()

    def retry(self) -> None:
        """(22-dic-2026, «Boda - 12 dic 2026»: 3 reintentos en Imagen sin poder entrar y decía «faltan 46 min», los 53
        estimados menos los 7 perdidos) El paso en marcha empieza OTRO intento: lo que gastó el que falló no es avance.
        Se cuenta desde aquí, y solo lo que el paso conserve hecho (Retouch4me sigue por donde iba) resta."""
        if self.cur < 0:
            return
        now = time.monotonic()
        f0 = getattr(self, "_frac0", None)
        if getattr(self, "_run_f0", None) is None:     # con cuánto empezó el paso en este arranque: a eso va la estimación
            self._run_f0 = f0[1] if f0 and f0[0] == self.cur else 0.0
        if not hasattr(self, "lost"):
            self.lost = [0.0] * len(STEPS)
        self.lost[self.cur] += now - (getattr(self, "_try0", 0.0) or self.start[self.cur])
        self._try0, self._frac0 = now, None
        self.tick()

    def remaining_current(self) -> float:
        if self.cur < 0:
            return 0.0
        again = getattr(self, "_try0", 0.0)          # (22-dic-2026) en un reintento, el tiempo cuenta desde que empezó
        el = time.monotonic() - (again or self.start[self.cur])
        from rawflow import live
        own = live.eta(self.cur, max_age=300)      # el propio paso sabe en qué fase va y a qué ritmo real
        if own is not None:
            return own
        whole = self.est[self.cur]
        if again and 0 < self.frac < 1:              # (lo que ya estaba hecho al empezar este intento no se repite)
            f0 = getattr(self, "_frac0", None)
            hecho = f0[1] if f0 and f0[0] == self.cur else self.frac
            whole *= (1 - hecho) / max(0.01, 1 - (getattr(self, "_run_f0", None) or 0.0))
        model = max(0.0, whole - el)
        if 0.02 <= self.frac < 1 and el > 3:
            # (20-dic-2026, evento retomado con 112 de 479 ya hechas: «faltan 30 min» el primer minuto; eran 1 h 23)
            # El avance con el que EMPIEZA el paso (lo ya hecho en un intento anterior) no se hizo en este rato: el
            # ritmo real sale solo de lo avanzado DESDE entonces; hasta que avance algo, manda la estimación.
            f0 = getattr(self, "_frac0", None)
            if f0 is None or f0[0] != self.cur or self.frac < f0[1]:
                # (23-dic-2026, revisión) en un reintento, la primera cifra es siempre lo que ya estaba hecho, llegue
                # cuando llegue: a los 21 s contaba como avance de ese rato («menos de 1 min» cuando faltaban 22)
                f0 = self._frac0 = (self.cur, self.frac if el < 20 or again else 0.0)
                self._el0 = el if again else 0.0
            gained = self.frac - f0[1]
            if gained < 0.01:
                return model
            seen = (el - getattr(self, "_el0", 0.0)) * (1 - self.frac) / gained    # lo que dice el avance real
            w = min(1.0, 0.35 + gained * 1.3)          # cuanto más avanza, más manda lo real
            return w * seen + (1 - w) * model
        if self.frac >= 1:
            return 0.0
        return model

    def left_seconds(self) -> float:
        return self.remaining_current() + self._future_left()

    DRIFT_MIN_S = 300.0                 # (nº 121) con menos de 5 min estimados ya hechos, no se corrige nada
    DRIFT_CLAMP = (0.8, 1.25)

    def drift(self) -> float:
        """(20-dic-2026, MEJORAS-400 nº 121) Cuánto se está desviando ESTE evento de lo estimado (real / estimado de los
        pasos ya hechos en este arranque), a medias y con tope: si DxO tardó un 6 % más, lo que falta se alarga un 3 %.
        El equipo (temperatura, otra app abierta, el límite de 65 W) suele afectar a todos los pasos a la vez."""
        # (22-dic-2026) sin los pasos con reintentos: que Imagen no abriera a la primera no hace más lento al equipo.
        # (23-dic-2026, revisión) ni más rápido: el último intento de DxO solo hace las que faltaban y, contado como el
        # paso entero, decía «faltan 3 h 02» por 3 h 48
        lost = getattr(self, "lost", None) or [0.0] * len(STEPS)
        rows = [(d, e) for i, d, e in self.compared() if e and e >= 60 and d >= 60 and not lost[i]]
        est = sum(e for _, e in rows)
        if est < self.DRIFT_MIN_S:
            return 1.0
        ratio = sum(d for d, _ in rows) / est
        return max(self.DRIFT_CLAMP[0], min(self.DRIFT_CLAMP[1], 1.0 + 0.5 * (ratio - 1.0)))

    def _future_left(self) -> float:
        """Lo estimado de los pasos que aún no empezaron, corregido por la desviación del evento (nº 121)."""
        k = self.drift()
        return k * sum(self.est[j] for j in range(len(STEPS)) if self.dur[j] is None and j != self.cur)

    def tick(self):
        if self.cur >= 0:
            el = time.monotonic() - self.start[self.cur]
            rem = self.remaining_current()
            self.rows[self.cur][1].setText(step_line(el, rem))
        left = self.remaining_current() + self._future_left()
        if self.t0:
            el_total = time.monotonic() - self.t0
            self.total_name.setText(f"Total&nbsp;&nbsp;<span style='color:{T.MUTED}; font-weight:500'>"
                                    f"{fmt(el_total)}</span>")
            self.total.setText(f"faltan {fmt_est(left)}" if left > 1 else "terminando…")
            self.foot.setText(f"Termina {end_phrase(left)}")

    def finish(self, ok: bool):
        el = time.monotonic() - self.t0 if self.t0 else 0
        self.cur = -1
        self.total_name.setText("Total")
        self.total.setText(fmt(el))
        self.foot.setText("Terminado ✓" if ok else "Se detuvo")
        self.t0 = 0.0
        self.show_compare(ok)

    def compared(self) -> list[tuple]:
        """[(paso, real, estimado)] de los pasos que trabajaron en ESTE arranque (no los ya hechos ni los apagados)."""
        out = []
        for i, d in enumerate(self.dur):
            if d is None or d < 1 or i in self.unavailable or (i in self.off and i != STEP_IMG):
                continue
            out.append((i, d, self.est[i] if i < len(self.est) else 0.0))
        return out

    def show_compare(self, ok: bool):
        """(4.65) Lo real frente a lo estimado, paso a paso (barras) y en total (debajo del total)."""
        rows = self.compared()
        if not rows:
            return
        scale = max(max(r, e) for _, r, e in rows)
        for i, real, est in rows:
            self.bars[i].set(real, est, scale)
            if est > 0:
                d = real - est
                tip = (f"Tardó {fmt(real)} · estimado {fmt(est)} · "
                       + (f"{fmt(abs(d))} {'más' if d > 0 else 'menos'} ({100 * d / est:+.0f} %)" if abs(d) >= 30
                          else "justo lo estimado"))
                for w in self.rows[i]:
                    w.setToolTip(tip)
        real_t, est_t = sum(r for _, r, _ in rows), sum(e for _, _, e in rows)
        if ok and est_t > 0 and abs(real_t - est_t) >= 60:
            d = real_t - est_t
            self.foot.setText(f"Terminado ✓ · {fmt_est(abs(d))} {'más' if d > 0 else 'menos'} de lo estimado")


def pending_list(settings) -> list:
    """(23-dic-2026) [(carpeta, paso)] de los eventos que se quedaron a medias; el último que se paró, al final. Se guardaba
    UNO: con otro evento entre medias, el primero no volvía a ofrecerse."""
    import json
    try:
        out = [(str(p), int(s)) for p, s in json.loads(str(settings.value("pendientes", "") or "[]"))]
    except (TypeError, ValueError):
        out = []
    try:
        top, paso = str(settings.value("pendiente_evento", "") or ""), int(settings.value("pendiente_paso", 0) or 0)
    except (TypeError, ValueError):
        return out
    if not top:                                    # (lo quitó una RawFlow de antes, que solo sabe de uno)
        return out[:-1]
    return [x for x in out if x[0] != top] + [(top, paso)]


def pending_store(settings, items) -> None:
    import json
    items = list(items)[-8:]
    if items:
        settings.setValue("pendientes", json.dumps(items, ensure_ascii=False))
        settings.setValue("pendiente_evento", items[-1][0])
        settings.setValue("pendiente_paso", int(items[-1][1]))
        settings.setValue("pasos_version", 3)      # (23-dic-2026) con el orden de ahora: parado en la Selección IA, al reabrir
        return                                     # decía «desde el paso 2»
    for k in ("pendientes", "pendiente_evento", "pendiente_paso"):
        settings.remove(k)


class MainWindow(QMainWindow):
    kind_found = Signal(tuple, dict)      # (tarjetas, resultado de tipo_evento.detect): Boda / XV años, en su hilo
    sel_checked = Signal(str)             # el motor de la Selección IA, comprobado de verdad (OpenCV cargado), en su hilo
    thumb_ready = Signal(str, object)     # (4.81, mejora 11) miniatura de una memoria, leída en otro hilo
    pc_ready = Signal(object)             # (21-dic-2026) lo que identifica a este equipo, leído en otro hilo
    pc_public = Signal(str)               # (y su IP pública, solo con su botón)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1180, 800)
        self.setMinimumSize(1060, 720)

        self.settings = user_settings()
        try:                                      # (21-dic-2026) las opciones de ⚙ › General que se cambiaron alguna vez
            from rawflow import opciones
            opciones.apply(self.settings)
        except Exception:  # noqa: BLE001           # (nunca para el arranque)
            pass
        self.base_dir = self.settings.value("dest_base_v2", core.default_base_dir())
        apps = [a for a in core.find_dxo_apps() if core.is_pureraw(a)] or core.find_dxo_apps()
        saved = self.settings.value("dxo_path", "")
        self.dxo_path = saved if saved and os.path.exists(saved) else (apps[0] if apps else "")
        self.preset = self.settings.value("dxo_preset", core.DEFAULT_PRESET)
        self.steps_off = self._load_steps_off()
        # Ganchos de PRUEBA, solo para este arranque: nada se guarda en tus ajustes (README, «Prueba con memoria falsa»):
        #   open --env RAWFLOW_SIMULAR_USB=PRUEBA_SD --env "RAWFLOW_EVENTO=…" --env RAWFLOW_AUTOEJECUTAR=1
        #        --env RAWFLOW_PASOS=todos -a /Applications/RawFlow.app
        self.steps_test = os.environ.get("RAWFLOW_PASOS", "").strip().lower() == "todos"
        if self.steps_test:
            self.steps_off = set()                      # los 6 pasos, sin tocar «pasos_apagados»
        if any(os.environ.get(k) for k in ("RAWFLOW_SIMULAR_USB", "RAWFLOW_EVENTO", "RAWFLOW_AUTOEJECUTAR", "RAWFLOW_PASOS")):
            self.setWindowTitle(f"{APP_NAME} · PRUEBA")  # que se vea que este arranque es de prueba

        self.cards: dict[str, DriveCard] = {}
        self.dropped: dict[str, list[str]] = {}    # carpetas / fotos ARRASTRADAS: como memorias, nunca se expulsan
        self._drop_n = 0
        self.setAcceptDrops(True)
        self.drop_overlay = None                   # «Suelta para añadir» (se crea con la ventana)
        self.results: dict[str, list[core.RawFile]] = {}
        self.scanners: dict[str, ScanWorker] = {}
        self._cerrada = False                      # shutdown() ya pasó
        self.hidden: dict[str, DriveCard] = {}     # memorias revisándose que aún no enseñan RAW (no se ven)
        # (21-dic-2026, mejora 9: cola nocturna) eventos esperando su turno (rawflow/nucleo/cola.py)
        self.night_queue: list = []
        self._queue_on = False                     # la cola va (entre eventos no se abre nada que espere un clic)
        self._queue_paused = False                 # se canceló uno: lo que queda espera «Seguir con la cola»
        self._queue_results: list = []             # cómo acabaron los de esta cola (cola.Resultado)
        self._queue_note = ""                      # lo que dice su panel, en pausa
        self._queued_keys: set = set()             # memorias (cuál es cada una) y carpetas ya en la cola: no se enseñan
        self._unread: dict[str, list] = {}         # memoria → sus carpetas que no se dejaron leer
        self._queue_undone: list = []              # eventos de la cola que no acabaron: sus fotos no empiezan otro solas
        self.no_raw: dict[str, str] = {}           # memorias puestas sin ningún RAW (no se enseñan) → cuál es
        self.backups: set = set()                  # copias de seguridad en marcha (BackupWorker)
        self.pipe: Pipeline | None = None
        self.last_event: Path | None = None
        self.failed_step = 0
        self._pend_cards: dict[str, tuple] = {}    # memoria → (evento a medias, cuántas fotos suyas trae)
        self._pend_found: dict[str, tuple] = {}    # …lo mismo, según las listas que hay en las carpetas de los eventos
        self._pend_no: set = set()                 # eventos a medias que dejaste con «Proyecto nuevo»: sus fotos, para otro
        self._event_queue: list = []               # los demás eventos de una memoria que traía varios, esperando su turno
        self._next_due = False                     # va a empezar uno de esos: entre uno y otro no se empieza nada más
        self._tras_obras = None                    # el evento que espera a que acabe una instalación de ⚙ › Programas (_run)
        self._off_wish = False                     # «Apagar la PC al terminar»: al acabar el ÚLTIMO de los que van seguidos
        self._off_due = False                      # acabó bien y toca apagar (cuando no venga nada detrás)
        self._off_box = None                       # la tarjeta de «se apaga en 60 s», con el apagado ya programado
        self._avisos_antes: list = []              # avisos por decir: [(evento, avisos)]
        self._aviso_box = None                     # …y la tarjeta que los dice (no para nada)
        self._used: set = set()                    # memorias de un evento que siguen puestas y se están mirando otra vez
        self._left_cards: set = set()              # …y las que aún traen fotos, con su evento ya terminado
        self._run_keys: set = set()                # las memorias del evento (o los eventos) que se empezó
        self.perm_dialog = None
        self.vm_install_dialog = None
        self.estimator = Estimator(self.settings)
        self.run_n, self.run_bytes = 0, 0
        self.clock = QTimer(self, interval=1000, timeout=lambda: (self.timepanel.tick(), self._run_tick()))
        self.power_timer = QTimer(self, interval=5000)       # ¿sin cargador durante el evento? → avisar
        self.power_timer.timeout.connect(self._power_tick)
        self.power_note = {"warned": False, "level": -1, "last": 0.0}
        self.sampler = None
        self.countdown_left = 0
        self.autorun_keys = ()
        from rawflow.overlays import Curtain, MiniPanel
        self.mini = MiniPanel()
        self.curtain = Curtain()
        self.mirrored = False
        from rawflow.runscreen import FolderButton, MonitorsButton, RunScreen, StopButton
        from rawflow.inputlock import InputLock
        self.isla = None                           # (25-dic-2026) la interfaz nueva, encima del inicio de siempre (rawflow/ui/isla.py)
        if T.NUEVA:
            from rawflow.isla_proceso import ProcesoIsla
            self.runscreen = ProcesoIsla(STEPS)
        else:
            self.runscreen = RunScreen(STEPS)
        self.stopbtn = StopButton()                 # «Parar», siempre a mano durante el evento
        self.monbtn = MonitorsButton()              # «Apagar monitores» (abajo a la derecha; Enter para encenderlos)
        self.stopbtn.stop.connect(self._stop_clicked)
        self.folderbtn = FolderButton()             # (4.81, mejora 39) «Ver carpeta» del evento, sin pararlo
        self.folderbtn.clicked.connect(lambda: self.last_event and core.reveal_in_file_manager(Path(self.last_event)))
        self._banner_t = QTimer(self, singleShot=True, interval=25_000,     # (mejora 56) el aviso ⚠ se va solo
                                timeout=lambda: self.runscreen.set_banner(""))
        self.inputlock = InputLock(self)
        self.inputlock.cancel.connect(self._lock_cancel)
        self.inputlock.state.connect(self._lock_state)

        from rawflow.pipeline import restore_stage_manager
        restore_stage_manager()                 # por si RawFlow se cerró a mitad de un evento
        self._build()
        self._refresh_ready()
        # programas instalados DESPUÉS de abrir RawFlow (p. ej. en un PC nuevo): se detectan solos, sin reiniciar
        self.ready_timer = QTimer(self, interval=15000)
        self.ready_timer.timeout.connect(self._refresh_ready_idle)
        self.ready_timer.start()
        ev, desde = os.environ.get("RAWFLOW_PRUEBA_EVENTO"), os.environ.get("RAWFLOW_PRUEBA_DESDE")
        if ev and desde and Path(ev).is_dir():   # solo pruebas: reintentar un evento desde el paso N
            QTimer.singleShot(1500, self, lambda: self._run(Path(ev), [], [], int(desde) - 1))
        else:
            self._offer_pending()               # un evento que quedó a medias (aunque RawFlow se cerrara)
            self._queue_restore()               # (21-dic-2026) y la cola nocturna, si RawFlow se cerró con ella
        self._update_summary()
        self._shortcuts()                          # (4.81, mejoras 30 y 82) Ctrl+, Ctrl+N, Ctrl+O, F1, Ctrl+L, Ctrl+H
        self.thumb_ready.connect(self._on_thumb)
        QTimer.singleShot(400, self._focus_name)   # (4.81, mejora 4) se puede escribir el nombre sin pulsar antes
        QTimer.singleShot(1800, self, lambda: (self._maybe_news_or_tour(), self._show_later()))   # (4.81, mejoras 90 y 99)

        if core.SYSTEM == "Darwin" and getattr(sys, "frozen", False):
            try:                                   # abrir RawFlow sola al conectar una memoria con RAW
                from rawflow import autostart
                autostart.install()
            except Exception:  # noqa: BLE001
                pass
        self.kind_found.connect(self._on_kind_found)
        self.sel_checked.connect(self._on_sel_checked)
        import threading                            # el modelo de caras, cargado ya (Boda / XV al conectar la memoria)
        threading.Thread(target=self._warm, daemon=True, name="tipo-de-evento-modelo").start()
        self.watcher = DriveWatcher(self)
        self.watcher.changed.connect(self._drives_changed)
        self.watcher.start()
        if core.SYSTEM == "Darwin" and getattr(sys, "frozen", False) \
                and not self.settings.value("perms_shown_v2", False, type=bool):
            self.settings.setValue("perms_shown_v2", True)
            QTimer.singleShot(900, self._show_permissions)

    # ------------------------------------------------------------------ UI
    def _build(self):
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        # 5-dic-2026 (propuesta 1 «Muro inclinado», elegida): detrás de todo, un muro de fotos inclinado que se mueve
        # despacio; el contenido del lobby va encima, en un panel de cristal. Quieto durante el evento y al fondo.
        from rawflow.muro import Muro
        self.muro = Muro(root, content=self._lobby_rect, busy=lambda: bool(self.pipe and self.pipe.isRunning()))
        from rawflow.problemas import ProblemsButton, seed
        if seed(self.LOG.with_name("problemas.log"), self.LOG):       # historial: lo de antes del último evento, visto
            old = ""
            try:
                for ln in self.LOG.read_text(encoding="utf-8", errors="replace").splitlines():
                    if ln[21:].startswith("=== EVENTO"):
                        old = ln[:19]
            except OSError:
                pass
            from rawflow.problemas import is_capture, read_lines
            self.settings.setValue("problemas_vistos", sum(1 for x in read_lines(self.LOG.with_name("problemas.log"))
                                                           if not is_capture(x)
                                                           if x[:19] < old))
        self.probbtn = ProblemsButton(self.LOG.with_name("problemas.log"), self.settings, root)   # abajo a la derecha
        self.probbtn.clicked.connect(self._problems_open)
        self.probbtn.setAccessibleName("Problemas y avisos")           # (4.81, mejora 85)
        QTimer.singleShot(0, self._place_probbtn)
        outer = self._outer = QVBoxLayout(root)
        outer.setContentsMargins(28, 22, 28, 58)   # (abajo: el icono de problemas)
        outer.setSpacing(18)

        head = QHBoxLayout()
        # (9-dic-2026, «el icono aún sigue sin aparecer») el icono de RawFlow delante de la marca (antes un punto lima):
        # sin la barra de título de Windows, era el único sitio donde se veía dentro del programa
        from rawflow.widgets import icon_pixmap
        dot = QLabel()
        dot.setFixedSize(30, 30)
        dpr = 3.0
        pm = icon_pixmap(int(30 * dpr))
        pm.setDevicePixelRatio(dpr)
        dot.setPixmap(pm)
        dot.setAccessibleName("RawFlow")
        word = label("RAWFLOW", "wordmark")
        word.setFont(font(21, QFont.Weight.ExtraBold))
        from PySide6.QtWidgets import QGraphicsDropShadowEffect
        sh = QGraphicsDropShadowEffect(word)       # (4.81, mejora 76) se lee también sobre una foto clara del muro
        sh.setOffset(0, 1)
        sh.setBlurRadius(16)
        sh.setColor(QColor(0, 0, 0, 200))
        word.setGraphicsEffect(sh)
        head.setSpacing(8)                         # (sin esto heredaba los 18 px de la ventana: todo muy separado)
        head.addWidget(dot)
        head.addSpacing(6)                         # el icono va pegado a la marca: es parte del logotipo
        head.addWidget(word)
        from rawflow import __version__
        ver = label(f"v{__version__}", "faint")
        ver.setFont(font(11, QFont.Weight.DemiBold))
        ver.setStyleSheet(f"color:{T.MUTED}; border:1px solid {T.BORDER}; border-radius:7px; padding:1px 6px;")
        head.addSpacing(2)
        head.addWidget(ver, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addSpacing(16)
        head.addStretch(1)
        # a la derecha, todo con la misma pastilla (28 px de alto): estado, interruptor y botones secundarios
        self.btn_update = QPushButton("", objectName="chipButton")   # aparece solo si hay una versión nueva en GitHub
        self.btn_update.setProperty("tone", "accent")
        self.btn_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_update.clicked.connect(self._update_now)
        self.btn_update.hide()
        head.addWidget(self.btn_update)
        self.ready_chip = label("", "chip")
        head.addWidget(self.ready_chip)
        self.btn_auto = SwitchButton("Autoejecutar")
        self.btn_auto.setToolTip("Al conectar una memoria con RAW, RawFlow empieza sola (con cuenta atrás de 3 s).")
        self.btn_auto.setChecked(self.settings.value("autorun", True, type=bool))
        if os.environ.get("RAWFLOW_AUTOEJECUTAR") == "1":      # prueba: encendido en este arranque (no se guarda)
            self.btn_auto.setChecked(True)
        self.btn_auto.toggled.connect(self._auto_toggled)
        self._auto_style()
        # 30-nov-2026: «Mover mis ventanas» (apagado): durante el evento, ¿llevar al monitor libre las ventanas TUYAS
        # que caigan en el de trabajo? Apagado, RawFlow no toca ninguna ventana tuya.
        self.btn_mine = SwitchButton("Mover mis ventanas")
        self.btn_mine.setToolTip("Encendido: durante el evento, tus ventanas (Chrome, carpetas…) que caigan en el monitor "
                                 "de trabajo se llevan al otro. Apagado: RawFlow no toca ninguna ventana tuya.")
        # (9-dic-2026, el usuario: «que ningún programa que abra o use vaya al monitor izquierdo… solo los programas
        # que usa RawFlow») ahora viene ENCENDIDO; clave nueva para que no valga el «apagado» guardado de antes
        # (18-dic-2026, el usuario: «quita y déjalo por default») fuera del menú y SIEMPRE encendido: no vale un
        # «apagado» guardado de antes
        self.btn_mine.setChecked(True)
        self.btn_mine.toggled.connect(self._mine_toggled)
        # (9-dic-2026) solo hide(), NUNCA setVisible(True): un widget sin padre que se «enseña» sale un instante como
        # ventana suelta al abrir RawFlow (el «cuadro» que aparecía antes de la ventana)
        self.btn_mine.hide()
        self._mine_toggled(self.btn_mine.isChecked())
        # 7-dic-2026 (pedido): «Modo selección»: sin nombre ni Empezar; arrastras una carpeta y se analiza en su sitio
        # (las malas a «Descartadas», dentro de esa misma carpeta)
        self.btn_sel = SwitchButton("Modo selección")
        self.btn_sel.setToolTip("Encendido: solo arrastras una carpeta y RawFlow separa sus fotos en buenas y malas ahí "
                                "mismo (las malas, a «Descartadas»). Sin evento, sin DxO ni lo demás.")
        self.btn_sel.setChecked(self.settings.value("modo_seleccion", False, type=bool))
        self.btn_sel.toggled.connect(self._sel_mode_toggled)
        # 7-dic-2026 (el usuario: «agrega otra IA local para que analice más las tomas»): Gemma 4 revisa cada foto
        # entera en la Selección IA (rawflow/gemma_win.py). Encendido por defecto; apagado, la selección va más rápida
        self.btn_gemma = SwitchButton("Análisis profundo")
        self.btn_gemma.setToolTip("Encendido: además de medir cada foto, una IA local (Gemma 4) la mira entera como un "
                                  "fotógrafo y aparta las movidas o desenfocadas que se colaban. Tarda unos 0.3 s más "
                                  "por foto en Windows (mientras se copia la memoria, casi nada); en el Mac, más.")
        self.btn_gemma.setChecked(self.settings.value("seleccion_gemma", True, type=bool))
        self.btn_gemma.toggled.connect(self._gemma_toggled)
        if not self._gemma_here():                 # (5.01) también en el Mac, con la IA local instalada
            self.btn_gemma.hide()
        self._gemma_toggled(self.btn_gemma.isChecked(), quiet=True)
        # (5.01, «que el Mac tenga lo mismo que Windows»): CLIP, SigLIP2 y Gemma en el Mac (rawflow/ia_mac.py)
        self.btn_ia_mac = QPushButton("IA local", objectName="chipButton")
        self.btn_ia_mac.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ia_mac.setToolTip("Instala en este Mac las IAs que usa la Selección en Windows (CLIP, SigLIP2 y, si "
                                   "quieres, Gemma 4) para apartar mejor las fotos movidas o desenfocadas.")
        self.btn_ia_mac.clicked.connect(self._ia_mac)
        self.ia_mac_dialog = None
        if core.SYSTEM != "Darwin":                      # (18-dic-2026, «elimina eso») fuera de Ajustes. (26-dic-2026, «sí, solo en el Mac»)
            self.btn_ia_mac.hide()                       # allí es la única forma de instalarla, y desde la 5.33 no se podía
        self.btn_perms = QPushButton("Permisos", objectName="chipButton")
        self.btn_perms.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_perms.clicked.connect(self._show_permissions)
        if core.SYSTEM != "Darwin":
            self.btn_perms.hide()
        self.btn_vm = QPushButton("Instalar máquina virtual", objectName="chipButton")   # secundario: el lima es de «Empezar»
        self.btn_vm.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_vm.clicked.connect(self._install_vm)
        if core.SYSTEM != "Darwin":
            self.btn_vm.hide()
        for b in (self.btn_auto, self.btn_mine, self.btn_sel, self.btn_gemma, self.btn_ia_mac, self.btn_perms, self.btn_vm):
            b.setMinimumWidth(b.sizeHint().width())
        # Imagen AI: su app con Bridge, o una clave API; aquí se escribe la clave y se eligen el perfil y el tipo de
        # foto (Mac y Windows)
        self.btn_imagen = QPushButton("Imagen AI", objectName="chipButton")
        self.btn_imagen.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_imagen.clicked.connect(self._config_imagen)
        # (4-dic-2026) si algo falla (sobre todo en el Mac): un .zip con todo para arreglarlo sin estar delante
        self.btn_report = dibujos.Loseta("paquete", "Informe .zip")
        from rawflow import informe
        self.btn_report.setToolTip(f"Un .zip {informe.donde()} con todo lo necesario para arreglarlo (sin fotos ni claves)")
        self.btn_report.clicked.connect(self._make_report)
        # (5.00, «mejora los logs para solo copiarlos y mandarte el reporte») el reporte en texto, para pegarlo
        self.btn_copy_report = dibujos.Loseta("reporte", "Copiar reporte")
        self.btn_copy_report.setToolTip("En texto, para pegarlo en el chat con quien te ayuda (sin fotos ni claves)")
        self.btn_copy_report.clicked.connect(self._copy_report)
        for w in (self.btn_update, self.ready_chip, self.btn_auto, self.btn_perms, self.btn_vm, self.btn_ia_mac, self.btn_imagen):
            w.setFixedHeight(T.CHIP_H)             # (4.81, mejora 87) 32 px: más fáciles de pulsar
        # 4-dic-2026 (lobby, propuesta 2): los ajustes y los pasos van al menú del engranaje; aquí solo el aviso de
        # pasos apagados («7 pasos · sin Luminar», para que no se olvide) y el botón ⚙.
        self.steps_note = label("", "faint")
        self.steps_note.setStyleSheet(f"color:{T.ACCENT}; font-size:12px; font-weight:600;")
        self.steps_note.hide()
        head.addWidget(self.steps_note)
        head.addSpacing(4)
        self.btn_gear = QPushButton("", objectName="gearButton")
        self.btn_gear.setFixedSize(40, 40)
        self.btn_gear.setStyleSheet(GEAR_QSS)
        self.btn_gear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_gear.setToolTip("Pasos de este evento y ajustes  (Ctrl+,)")
        self.btn_gear.setAccessibleName("Pasos y ajustes")
        set_button_icon(self.btn_gear, "ph.gear-six", T.TEXT, 20)
        self.btn_gear.clicked.connect(self._open_menu)
        head.addWidget(self.btn_gear)
        # (9-dic-2026, «mételo adentro del programa») Windows: — ▢ ✕ dentro de RawFlow, a la altura del ⚙, pegados al
        # borde derecho; si el contenido llega hasta ahí (ventana estrecha), la fila de arriba les deja sitio
        from rawflow import titlebar
        self.winbtns = titlebar.WindowButtons(self, root) if titlebar.ON else None
        self._head_pad = QWidget()
        self._head_pad.setFixedWidth(0)
        head.addWidget(self._head_pad)
        outer.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(20)
        outer.addLayout(body, 1)

        # --- memorias
        left = panel()
        left.setFixedWidth(320)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(20, 20, 20, 20)
        ll.setSpacing(14)
        self.drive_head = QWidget()
        lh = QHBoxLayout(self.drive_head)
        lh.setContentsMargins(0, 0, 0, 0)
        lh.addWidget(label("MEMORIAS", "sectionTitle"))
        lh.addStretch(1)
        self.drive_count = label("", "faint")
        lh.addWidget(self.drive_count)
        ll.addWidget(self.drive_head)
        self.empty = EmptyDrives()
        ll.addWidget(self.empty, 1)
        self.cards_scroll = QScrollArea()
        self.cards_scroll.setWidgetResizable(True)
        self.cards_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        self.cards_lay = QVBoxLayout(holder)
        self.cards_lay.setContentsMargins(0, 0, 6, 0)
        self.cards_lay.setSpacing(10)
        self.cards_lay.addStretch(1)
        self.cards_scroll.setWidget(holder)
        self.cards_scroll.hide()
        ll.addWidget(self.cards_scroll, 1)
        self.time_sep = QFrame()
        self.time_sep.setFixedHeight(1)
        self.time_sep.setStyleSheet(f"background:{T.BORDER};")
        ll.addWidget(self.time_sep)
        self.timepanel = TimePanel()
        ll.addWidget(self.timepanel)
        self.time_fill = QWidget()                 # empuja los tiempos arriba durante el proceso
        ll.addWidget(self.time_fill, 1)
        self.time_fill.hide()
        self.time_sep.hide()
        self.timepanel.hide()
        self.left_panel = left                     # (lobby) solo a la vista con 2 o más memorias: para elegir cuáles
        left.hide()
        body.addWidget(left)

        # 4-dic-2026 · LOBBY (propuesta 2 elegida por el usuario): solo la pregunta, el nombre con el tipo de evento a la
        # par en UNA barra, y Empezar. Los pasos y los ajustes van al menú ⚙ (arriba); durante el evento manda la
        # pantalla de proceso (número gigante). Lo de antes (resumen, pastillas, actividad) sigue vivo pero oculto
        # en self._legacy: el resto del programa lo sigue usando igual.
        right = QVBoxLayout()
        right.setSpacing(0)
        body.addLayout(right, 1)
        self._legacy = QWidget(root)
        self._legacy.hide()
        leg = QVBoxLayout(self._legacy)
        right.addStretch(3)
        self.lobby_title = title = QLabel(self.LOBBY_TITLE)
        title.setFont(font(36, QFont.Weight.Bold))
        title.setStyleSheet(f"color:{T.TEXT}; font-size:38px; font-weight:700; background:transparent;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setWordWrap(True)                     # un nombre de evento largo no ensancha la ventana
        right.addWidget(title)
        right.addSpacing(6)
        self.lobby_sub = sub = label(self.LOBBY_SUB, "muted")
        sub.setStyleSheet(f"color:{T.MUTED}; font-size:15px; background:transparent;")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right.addWidget(sub)
        # (25-dic-2026, «menos texto y más motions») Modo selección, esperando: las fotos caen a un lado o al otro
        self.sel_dibujo = dibujos.Escenario([dibujos.escena_dibujo("separar", 104)])
        self.sel_dibujo.setFixedSize(300, 132)
        self.sel_dibujo.hide()
        right.addWidget(self.sel_dibujo, 0, Qt.AlignmentFlag.AlignHCenter)
        from rawflow.ux_dialogos import ResultStrip       # (4.81, mejoras 41 y 42) al terminar: las fotos finales
        self.result_strip = ResultStrip()
        self.result_strip.clicked_photo.connect(lambda p: core.reveal_in_file_manager(Path(p)))
        right.addWidget(self.result_strip, 0, Qt.AlignmentFlag.AlignHCenter)
        right.addSpacing(18)
        self.fichas = piezas.Fichas()              # (24-dic-2026) cuántas fotos, en cuánto tiempo y cuántas se apartaron: suben contando
        right.addWidget(self.fichas)
        right.addSpacing(12)
        from rawflow.cullview import CullView                 # (7-dic-2026) Modo selección: las fotos y la decisión, animadas
        self.cullview = CullView()
        self.cullview.hide()
        right.addWidget(self.cullview, 0, Qt.AlignmentFlag.AlignHCenter)

        self.lobby_bar = QFrame(objectName="lobbyBar")
        self.lobby_bar.setFixedHeight(84)
        self.lobby_bar.setMaximumWidth(1040)
        self.lobby_bar.setStyleSheet(LOBBY_QSS)
        bl = QHBoxLayout(self.lobby_bar)
        bl.setContentsMargins(30, 11, 11, 11)
        bl.setSpacing(6)
        self.name_edit = QLineEdit(core.date_name() + " ")
        self.name_edit.setObjectName("lobbyName")
        self.name_edit.setFont(font(26, QFont.Weight.DemiBold))
        self.name_edit.setAcceptDrops(False)        # soltar una carpeta encima no escribe su ruta en el nombre
        self.auto_name = core.date_name()          # la fecha que pone RawFlow: la de las fotos (_pon_fecha); la tuya no se toca
        self._fecha_a_mano = ""
        self.name_edit.setPlaceholderText(core.date_name())
        self.name_edit.setToolTip("Ya lleva la fecha del evento. Puedes añadir algo (ej. «Ana y Luis») o empezar así.")
        if os.environ.get("RAWFLOW_EVENTO", "").strip():          # prueba: nombre del evento (no se guarda)
            self.name_edit.setText(os.environ["RAWFLOW_EVENTO"].strip())
        self.name_edit.textChanged.connect(self._sync_kind)
        self.name_edit.returnPressed.connect(lambda: self.go.isEnabled() and self._start())
        self.name_edit.installEventFilter(self)    # la barra se ilumina mientras se escribe (ver eventFilter)
        self.name_edit.setAccessibleName("Nombre del evento")
        # (4.81, mejora 5) los nombres que ya usaste («Ana y Luis»…) se sugieren al escribir tras la fecha
        from PySide6.QtCore import QStringListModel
        from PySide6.QtWidgets import QCompleter
        self._name_model = QStringListModel(self)
        comp = QCompleter(self._name_model, self)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setFilterMode(Qt.MatchFlag.MatchStartsWith)
        comp.popup().setObjectName("rfCompleter")
        comp.popup().setStyleSheet(
            f"QListView#rfCompleter {{ background:{T.SURFACE_2}; border:1px solid {T.BORDER_HI}; border-radius:10px; "
            f"padding:0px; font-size:15px; color:{T.TEXT}; }} QListView#rfCompleter::item {{ padding:6px 10px; }}"
            f"QListView#rfCompleter::item:selected {{ background:rgba({T.ACCENT_RGB},0.14); color:{T.ACCENT}; }}")
        self.name_edit.setCompleter(comp)
        self.name_edit.textEdited.connect(self._name_typed)
        self._calm_t = QTimer(self, singleShot=True, interval=1800, timeout=lambda: self._muro_calm(False))
        bl.addWidget(self.name_edit, 1)
        # (4.81, mejora 80) el evento fue otro día: la fecha del nombre se elige en un calendario
        self.date_btn = QPushButton("", objectName="dateBtn")
        self.date_btn.setFixedSize(40, 40)
        self.date_btn.setProperty("noveil", True)
        self.date_btn.setStyleSheet("QPushButton#dateBtn { background: transparent; border: none; border-radius: 10px; }"
                                    "QPushButton#dateBtn:hover { background: rgba(255,255,255,0.07); }")
        set_button_icon(self.date_btn, "ph.calendar-blank", T.MUTED, 19)
        self.date_btn.setToolTip("Cambiar la fecha del nombre (si el evento fue otro día)")
        self.date_btn.setAccessibleName("Elegir la fecha del evento")
        self.date_btn.clicked.connect(self._pick_date)
        bl.addWidget(self.date_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        div = QFrame()
        div.setFixedSize(1, 46)
        div.setStyleSheet(f"background:{T.BORDER};")
        bl.addWidget(div, 0, Qt.AlignmentFlag.AlignVCenter)
        bl.addSpacing(6)
        # 29-nov-2026 (pedido): «Boda» / «XV años» ponen el tipo delante («Boda - 29 nov 2026») y así se llama también
        # la carpeta. (9-dic-2026: sin «Otro»; un segundo clic en el elegido lo quita y el evento queda sin tipo)
        self.kind_btns = {}
        # (9-dic-2026, propuesta 10) teclas: la elegida se hunde y se pone lima (antes, una pieza lima que se deslizaba)
        for kind in ("Boda", "XV años"):                 # (9-dic-2026, el usuario: «elimina eso») sin «Otro»
            b = piezas.KeyPill("  " + kind)
            b.setObjectName("kindPill")
            b.setFixedHeight(62)
            b.setFont(font(15, QFont.Weight.DemiBold))
            set_button_icon(b, self.KIND_ICONS[kind], KIND_KEY_INK, 16, box=21)   # hueco fijo: el saltito no mueve el texto
            b.setToolTip(f"Pone «{kind} - » delante del nombre (y de la carpeta del evento). "
                         "Otro clic lo quita.")
            b.clicked.connect(lambda _on, k=kind: self._kind_clicked(k))
            bl.addWidget(b)
            self.kind_btns[kind] = b
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.lobby_bar, 12)
        row.addStretch(1)
        right.addLayout(row)
        # Botón sutil «2 eventos» (pedido del usuario): sin pulsarlo, todo es UN evento. Pulsado, RawFlow separa y
        # la detección (horas + caras) dice DÓNDE. Si la detección ve dos eventos claros, se ilumina: «¿2 eventos?».
        self.multi_event = False
        self.btn_events = QPushButton("2 eventos", objectName="chipButton")
        self.btn_events.setCheckable(True)
        self.btn_events.setFixedHeight(30)
        self.btn_events.setCursor(Qt.CursorShape.PointingHandCursor)
        set_button_icon(self.btn_events, "ph.copy-simple", T.MUTED, 14)
        self.btn_events.setToolTip("¿La memoria trae dos eventos (p. ej. una boda y unos XV)? Púlsalo y cada uno irá a "
                                   "su carpeta. Si no lo pulsas, todo es un solo evento.")
        self.btn_events.toggled.connect(self._events_toggled)
        self.btn_events.hide()
        right.addSpacing(12)
        right.addWidget(self.btn_events, 0, Qt.AlignmentFlag.AlignHCenter)
        right.addSpacing(22)

        brow = QHBoxLayout()
        brow.setSpacing(10)
        brow.addStretch(1)
        self.run_spacer = QWidget(self._legacy)    # (de antes: durante el proceso ya no hace falta)
        self.run_spacer.hide()
        self.go = piezas.GoButton("Empezar")       # con onda al pulsar; y sin memoria, o leyéndola, lo dice él (sin texto)
        self.go.setObjectName("primary")
        self.go.setCursor(Qt.CursorShape.PointingHandCursor)
        self.go.setMinimumHeight(64)
        self.go.setMinimumWidth(380)
        self.go.setStyleSheet("font-size:17px; font-weight:700;")
        # (14-dic-2026, «hay botones que tiemblan… Empezar») cifras de igual ancho: al leer la memoria el texto
        # («Empezar · 1,111 fotos» → «1,184») va centrado y con cifras normales se corría de lado con cada número
        self.go.setFont(font(17, QFont.Weight.Bold, tnum=True))
        self.go.clicked.connect(self._start)
        self.go_glow = anim.Glow(self.go)
        brow.addWidget(self.go)
        # (21-dic-2026, mejora 9) «Añadir a la cola»: este evento espera su turno y queda todo listo para el siguiente
        self.queue_btn = QPushButton("Añadir a la cola")
        set_button_icon(self.queue_btn, "ph.list-plus", T.TEXT, 16)
        self.queue_btn.setMinimumHeight(64)
        self.queue_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.queue_btn.setToolTip("Cola nocturna: este evento espera su turno. Conecta o arrastra el siguiente, ponle "
                                  "nombre y añádelo también; «Empezar cola» los hace todos, uno detrás de otro.")
        self.queue_btn.clicked.connect(self._queue_add)
        self.queue_btn.hide()
        brow.addWidget(self.queue_btn)
        self.retry = QPushButton("Reintentar")
        set_button_icon(self.retry, "ph.arrow-counter-clockwise", T.TEXT, 16)
        self.retry.setMinimumHeight(64)
        self.retry.clicked.connect(self._retry)
        self.retry.hide()
        self.retry.installEventFilter(self)        # al salir o irse, el lobby se recoloca (_sync_actions)
        brow.addWidget(self.retry)
        # (11-dic-2026, el usuario: «a la par de reintentar el paso haya un botón de proyecto nuevo… lo está guardando
        # en el D: y con un nombre que no escogí»). Arrastró «D: PEPI», que traía dentro «1 Original» (copiada de un
        # Mac): RawFlow la tomó por un evento suyo y lo siguió AHÍ, en D: y con ese nombre. Este botón, siempre al lado
        # de Reintentar/Seguir/Revisar: esas fotos como un proyecto NUEVO (tu nombre, tu carpeta de siempre; la carpeta
        # de origen no se toca), o —con un evento que quedó a medias— olvidarlo (sin borrar nada) y empezar otro.
        self.new_btn = QPushButton("Proyecto nuevo")
        set_button_icon(self.new_btn, "ph.plus", T.TEXT, 16)
        self.new_btn.setMinimumHeight(64)
        self.new_btn.setToolTip("Empezar un proyecto nuevo, con el nombre que tú escribas, en vez de seguir este")
        self.new_btn.clicked.connect(self._new_project)
        self.new_btn.hide()
        brow.addWidget(self.new_btn)
        self.open_btn = QPushButton("Abrir carpeta")
        set_button_icon(self.open_btn, "ph.folder-open", T.TEXT, 16)
        self.open_btn.setMinimumHeight(64)
        self.open_btn.clicked.connect(lambda: (getattr(self, "_open_target", None) or self.last_event)
                                      and core.reveal_in_file_manager(getattr(self, "_open_target", None) or self.last_event))
        self.open_btn.hide()
        self.open_btn.installEventFilter(self)
        brow.addWidget(self.open_btn)
        self.bad_btn = QPushButton("Fotos malas")               # ver lo que apartó la Selección IA y recuperar
        set_button_icon(self.bad_btn, "ph.image", T.TEXT, 16)
        self.bad_btn.setMinimumHeight(64)
        self.bad_btn.clicked.connect(self._review_bad)
        self.bad_btn.hide()
        brow.addWidget(self.bad_btn)
        self.cancel = QPushButton("Cancelar", objectName="danger")
        set_button_icon(self.cancel, "ph.x", T.DANGER, 15)
        self.cancel.setMinimumHeight(64)
        self.cancel.setMinimumWidth(150)
        self.cancel.clicked.connect(self._cancel)
        self.cancel.hide()
        brow.addWidget(self.cancel)
        brow.addStretch(1)
        right.addLayout(brow)
        from rawflow.colapanel import QueuePanel   # (21-dic-2026, mejora 9) la cola nocturna, bajo los botones
        self.queue_panel = QueuePanel()
        self.queue_panel.setMinimumWidth(520)
        self.queue_panel.remove.connect(self._queue_remove)
        self.queue_panel.clear.connect(self._queue_clear)
        qrow = QHBoxLayout()
        qrow.setContentsMargins(0, 14, 0, 0)
        qrow.addStretch(1)
        qrow.addWidget(self.queue_panel)
        qrow.addStretch(1)
        right.addLayout(qrow)
        # (4.81, mejoras 43, 44 y 48) al terminar bien: la presentación, antes y después, copiar la ruta y otro evento
        self.after_row = QWidget()
        ar = QHBoxLayout(self.after_row)
        ar.setContentsMargins(0, 12, 0, 0)
        ar.setSpacing(8)
        ar.addStretch(1)
        self.after_btns = {}
        for key, txt, ic, tip in (("pres", "Presentación", "ph.monitor-play", "Abrir la carpeta de la presentación"),
                                  ("ba", "Antes y después", "ph.columns", "Comparar una foto: el DNG y la final"),
                                  ("copy", "Copiar ruta", "ph.copy", "Copiar la ruta de las fotos finales"),
                                  ("new", "Nuevo evento", "ph.plus", "Dejar todo listo para otro evento  (Ctrl+N)")):
            b = QPushButton(txt, objectName="chipButton")
            b.setFixedHeight(T.CHIP_H)
            set_button_icon(b, ic, T.MUTED, 14)
            b.setToolTip(tip)
            ar.addWidget(b)
            self.after_btns[key] = b
        ar.addStretch(1)
        self.after_btns["pres"].clicked.connect(self._open_pres)
        self.after_btns["ba"].clicked.connect(self._before_after)
        self.after_btns["copy"].clicked.connect(self._copy_path)
        self.after_btns["new"].clicked.connect(self._new_event)
        self.after_row.hide()
        right.addWidget(self.after_row)
        right.addSpacing(16)
        # (9-dic-2026, el usuario: «elimina eso») sin texto de espera: el recuadro de arriba ya dice qué hacer
        self.status = StatusLabel("")
        self.status.setObjectName("muted")
        self.status.setStyleSheet("font-size:14px;")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.fade_changes = True            # cada mensaje nuevo entra con un fundido corto
        right.addWidget(self.status)
        # (24-dic-2026) en qué se va ese tiempo: los 8 pasos en una barra, del ancho de «Empezar» (al pasar el ratón, cada uno)
        self.time_strip = piezas.TimeStrip([s[0] for s in STEPS], approx)
        self.time_strip.setFixedSize(380, 34)
        self.time_strip.hide()
        right.addWidget(self.time_strip, 0, Qt.AlignmentFlag.AlignHCenter)
        self.detail = ElidedLabel("", mode=Qt.TextElideMode.ElideRight)
        self.detail.setStyleSheet(f"color:{T.MUTED}; font-weight:600; padding-top:4px;")   # lobby: secundario
        self.detail.setFont(font(13, QFont.Weight.DemiBold, tnum=True))
        self.detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right.addWidget(self.detail)
        self.space_line = dibujos.Disco()          # (4.81, mejoras 17 y 57) el disco de destino, ANTES de empezar. (25-dic-2026) una barra
        self.space_line.hide()
        right.addWidget(self.space_line, 0, Qt.AlignmentFlag.AlignHCenter)
        right.addSpacing(8)
        self.progress = SlimProgress()
        self.progress.setFixedWidth(380)
        self.progress.hide_idle = True             # vacía no se ve (antes quedaba una pista gris bajo Empezar)
        right.addWidget(self.progress, 0, Qt.AlignmentFlag.AlignHCenter)
        right.addStretch(4)

        # --- lo de antes, oculto (lo siguen usando la estimación, los registros y las pruebas)
        self.st_count = Stat("fotos RAW", reserve="8,888")
        self.st_size = Stat("en total", reserve="888.8 MB")
        self.st_days = Stat("fecha", reserve="88 sep")
        for w in (self.st_count, self.st_size, self.st_days):
            leg.addWidget(w)
        fmt_box = QWidget()
        self.fmt_row = QHBoxLayout(fmt_box)
        self.fmt_row.addStretch(1)
        leg.addWidget(fmt_box)
        self.pills: list[StepPill] = []
        for i, (t, sub_) in enumerate(STEPS, 1):
            p = StepPill(i, t, sub_)
            p.setProperty("n", i)
            p.double_clicked.connect(self._toggle_step)
            p.set_off(i - 1 in effective_off(self.steps_off))   # (7-dic-2026) sin DxO, los de después también
            self.pills.append(p)
            leg.addWidget(p)
        from rawflow import seleccion
        self.sel_engine = seleccion.engine(quick=True)   # «mac» (IA de Apple), «win» (OpenCV, dentro de RawFlow) o «»
        self._sel_unavailable()                          # (OpenCV se carga de verdad en segundo plano: _check_sel)
        self.activity = ActivityView()             # lo que RawFlow va haciendo (también en registro.log)
        leg.addWidget(self.activity)
        self._build_menu()
        self._sync_kind(self.name_edit.text())
        self._sync_menu()
        if T.NUEVA:
            # (25-dic-2026) lo de arriba sigue siendo el que sabe y el que hace; la nueva es una capa opaca encima que lo lee y pulsa
            # sus botones. El muro, escondido: ni se arma ni se mueve.
            from rawflow.isla import Isla
            self.muro.hide()
            self.isla = Isla(self, root)
            self.isla.setGeometry(root.rect())
            self.isla.raise_()
            self.runscreen._ventana = weakref.ref(self)
            self.name_edit.setFocusProxy(self.isla.edit)
            self.probbtn.raise_()

    def _sel_unavailable(self):
        """Este equipo no puede analizar las fotos: se dice en su paso, no «≈ 0 s»."""
        if not self.sel_engine:
            self.pills[STEP_SEL].set_unavailable("No disponible", "La Selección IA no puede analizar las fotos en este "
                                                 "equipo (falta su motor): todas las fotos pasan a DxO.")
            self.timepanel.unavailable = {STEP_SEL: "no disponible"}

    def _warm(self):
        """En segundo plano al abrir: OpenCV cargado de verdad (¿hay Selección IA?) y el modelo de caras listo."""
        from rawflow import seleccion, tipo_evento
        try:
            self.sel_checked.emit(seleccion.engine())
        except RuntimeError:                         # la ventana ya se cerró
            return
        tipo_evento.warm()

    @Slot(str)
    def _on_sel_checked(self, eng: str):
        if eng == self.sel_engine:
            return
        self.sel_engine = eng
        if not eng:
            self._log("⚠ Selección IA: OpenCV no carga en este equipo; todas las fotos pasan a DxO.")
        self._sel_unavailable()
        self._sync_menu()

    def _lobby_rect(self):
        """El rectángulo del contenido del lobby (pregunta, barra, botones, estado), con margen: ahí va el cristal del
        muro de fotos (muro.py) para que el texto se lea bien encima de las fotos."""
        from PySide6.QtCore import QRect
        root = self.centralWidget()
        wide, top, bottom = QRect(), None, None
        for name in ("lobby_title", "lobby_sub", "sel_dibujo", "result_strip", "cullview", "lobby_bar", "btn_events", "go", "retry", "new_btn",
                     "open_btn", "bad_btn", "fichas", "after_row", "cancel", "status", "detail", "space_line", "time_strip"):
            w = getattr(self, name, None)
            if w is None or not w.isVisibleTo(root) or w.height() <= 1 or (name == "detail" and not w.full()):
                continue
            if name == "status" and not w.full():       # (vacío, dejaba un hueco debajo)
                continue
            g = QRect(w.mapTo(root, w.rect().topLeft()), w.size())
            top = g.top() if top is None else min(top, g.top())
            bottom = g.bottom() if bottom is None else max(bottom, g.bottom())
            if name not in ("lobby_title", "lobby_sub", "sel_dibujo", "status", "detail", "space_line", "after_row", "fichas"):   # (todo el ancho)
                wide = wide.united(g)
        if top is not None and not wide.isValid() and self.sel_mode():   # (7-dic-2026) solo el título: cristal de 900 px
            wide = QRect(root.width() // 2 - 450, top, 900, 1)
        if top is None or not wide.isValid():
            return None
        return QRect(wide.left() - 48, top - 34, wide.width() + 96, bottom - top + 34 + 28)

    def _scene_fade(self) -> None:
        """(14-dic-2026) Antes de un cambio grande del lobby (Modo selección, «Empezar» ↔ «Reintentar»/«Abrir
        carpeta», empezar a analizar): lo de antes se desvanece encima de lo nuevo en vez de saltar todo de sitio.
        Solo el panel (el cristal): el muro de fuera sigue moviéndose sin quedarse congelado en la foto."""
        root = self.centralWidget()
        if root is None or not self.isVisible() or self.isla is not None:      # (la nueva ya se mueve sola)
            return
        r = self._lobby_rect()
        anim.crossfade(root, r.adjusted(-4, -4, 4, 4) if r is not None else None)

    KIND_ICONS = {"Boda": "ph.heart", "XV años": "ph.crown-simple"}
    LOBBY_TITLE = "¿Cómo se llama el evento?"
    LOBBY_SUB = ""                                 # (25-dic-2026, «menos texto»; antes, «Así se llamará la carpeta»)
    SEL_TITLE = "Arrastra tu carpeta"
    SEL_SUB = "Buenas y malas, separadas ahí mismo"

    def _sync_actions(self):
        """(4-dic-2026) Con un evento de RawFlow delante (arrastrado, fallado o recién terminado) la acción es
        «Seguir / Revisar / Reintentar» o, si terminó bien, «Abrir carpeta»: ese botón ocupa el sitio de Empezar (que
        no sirve) y el título dice qué evento es, en vez de pedir un nombre que no se va a usar. Con fotos nuevas que
        empezar, vuelve el lobby normal."""
        if self.pipe is not None and self.pipe.isRunning():
            return                                  # durante el proceso manda la pantalla de proceso
        if self.sel_mode():                         # (7-dic-2026) Modo selección: solo «arrastra tu carpeta»
            cv = self.cullview
            # (1-ene-2027) «Revisar descartadas» se escondía en cuanto salía: nadie lo llegó a ver
            revisar = cv.phase == "result" and bool(getattr(self, "_cull_folders", None))
            if (any(w.isVisible() for w in (self.go, self.lobby_bar, self.retry, self.new_btn, self.open_btn)) or self.bad_btn.isVisibleTo(self) and not revisar
                    or cv.isVisibleTo(self) != bool(cv.phase)):
                self._scene_fade()                  # (14-dic-2026) cambia la escena: fundido, no salto
            for w in (self.go, self.lobby_bar, self.retry, self.new_btn, self.open_btn, self.queue_btn):
                w.setVisible(False)
            self.bad_btn.setVisible(revisar)
            cv.setVisible(bool(cv.phase))
            self.sel_dibujo.setVisible(not cv.phase)
            self.lobby_title.setText(f"Analizando «{cv.label}»" if cv.phase == "scan" else
                                     f"«{cv.label}»" if cv.phase == "result" else self.SEL_TITLE)
            self.lobby_sub.setText("Las malas, a «Descartadas»" if cv.phase == "scan" else
                                   "Arrastra otra cuando quieras" if cv.phase == "result" else self.SEL_SUB)
            self.lobby_sub.setStyleSheet(f"color:{T.MUTED}; font-size:15px; background:transparent;")
            self.lobby_sub.show()
            return
        self.sel_dibujo.hide()
        import re
        # siempre a la par de Reintentar/Seguir/Revisar (o con la memoria de un evento a medias: lo nombra el texto de abajo)
        self.new_btn.setVisible(self.retry.isVisibleTo(self) or self._pending_n() > 0)
        prim = (self.retry if self.retry.isVisibleTo(self) else
                self.open_btn if self.open_btn.isVisibleTo(self) else None)
        scanning = any(self.cards[k].selected for k in getattr(self, "scanners", {}) if k in self.cards)
        ev_mode = prim is not None and not self.go.isEnabled() and not scanning   # (leyendo una memoria: sin parpadeo)
        if self.go.isVisibleTo(self) == ev_mode or self.lobby_bar.isVisibleTo(self) == ev_mode:
            self._scene_fade()                      # (14-dic-2026) Empezar ↔ Reintentar/Abrir carpeta: fundido
        self.go.setVisible(not ev_mode)
        self.lobby_bar.setVisible(not ev_mode)
        if ev_mode:
            self.queue_btn.hide()
        icons = {self.retry: "ph.arrow-counter-clockwise", self.new_btn: "ph.plus", self.open_btn: "ph.folder-open",
                 self.bad_btn: "ph.image"}
        for b in (self.retry, self.new_btn, self.open_btn, self.bad_btn):
            main = ev_mode and b is prim
            b.setObjectName("primary" if main else "")
            b.setMinimumWidth(380 if main else 0)
            b.setStyleSheet("font-size:17px; font-weight:700;" if main else
                            "font-size:14px; font-weight:600;" if ev_mode else "")
            set_button_icon(b, icons[b], T.ACCENT_INK if main else T.TEXT, 17 if main else 16)
            b.style().unpolish(b)
            b.style().polish(b)
        if ev_mode and prim is self.retry:          # el nombre ya está en el título: «Revisar», «Seguir desde el paso 5»
            full = self.retry.text()
            short = re.sub(r"\s*«[^»]*»", "", full)
            if short != full:
                self.retry.setText(short)
                self.retry.setToolTip(full)
                self._retry_full = (short, full)
        elif getattr(self, "_retry_full", None):   # al lado de Empezar vuelve a decir de qué evento es
            short, full = self._retry_full
            if self.retry.text() == short:
                self.retry.setText(full)
            self._retry_full = None
        ev = getattr(self, "last_event", None)
        if ev_mode and ev:
            self.lobby_title.setText(f"«{Path(ev).name}»")
            done = prim is self.open_btn
            self.lobby_sub.setText("✓ Terminado" if done else "Evento de RawFlow")
            self.lobby_sub.setStyleSheet(f"color:{T.ACCENT if done else T.MUTED}; font-size:15px; "
                                         f"font-weight:{600 if done else 400}; background:transparent;")
        else:
            self.lobby_title.setText(self.LOBBY_TITLE)
            self.lobby_sub.setText(self.LOBBY_SUB)
        self.lobby_sub.setVisible(bool(self.lobby_sub.text()))

    # ------------------------------------------------------------ menú ⚙: pasos y ajustes (4-dic-2026)
    # (21-dic-2026, «pule todos sus pasos») qué hace cada paso, en una línea (la carpeta donde deja las fotos va detrás)
    STEP_DESC = ["Copia los RAW de la memoria a la carpeta del evento",
                 "Revela los RAW y les quita el ruido",
                 "Aparta las repetidas, movidas, negras y con ojos cerrados",
                 "Edita cada foto con tu perfil",
                 "Retoca pieles y rostros",
                 "Aplica el preajuste final «CINEMA»",
                 "Arma la presentación de fotos",
                 "Aligera las fotos finales sin perder calidad"]

    def _build_menu(self):
        """⚙ Ajustes: panel de pestañas centrado sobre RawFlow, con el resto de la ventana oscurecido detrás.
        (21-dic-2026, el usuario: «pop up completo de la página de ajustes», «interfaz más profesional», «haz que
        Ajustes sea un panel de pestañas», «que diga PROGRAMAS y salgan todos los programas instalados»). A la izquierda
        las pestañas (Pasos, General, Programas, Soporte; se recuerda la última), a la derecha su página, que se
        desplaza si no cabe. Esc, la ✕ o un clic fuera la cierran. Lo de dentro es lo mismo que antes tenía el menú:
        los pasos de este evento (interruptores; Mover, siempre) y los ajustes.
        (25-dic-2026, el usuario: «mejora todas secciones y pestañas, menos texto y más motions») Cada fila es su dibujo, su
        nombre y su control. Lo que hace, solo de la fila que se está mirando: en el rincón de la barra (`dibujos.Explica`), con
        su escena en grande. Sin títulos de página (la pestaña ya lo dice) ni párrafos."""
        from rawflow import opciones, stepicons
        dib = dibujos
        m = self.menu = piezas.VentanaAjustes(self, self._menu_recoloca)
        ml = QVBoxLayout(m)
        ml.setContentsMargins(0, 0, 0, 0)
        box = QFrame(objectName="lobbyMenu")
        box.setStyleSheet(T.fino(LOBBY_QSS + SETTINGS_QSS))
        ml.addWidget(box)
        bx = QVBoxLayout(box)
        bx.setContentsMargins(0, 0, 0, 0)
        bx.setSpacing(0)
        from rawflow.ui.iconos import qta
        from rawflow import __version__

        # --- cabecera: el engranaje (gira al cambiar de pestaña), «Ajustes», el buscador y la ✕
        hd = self.menu_head = QWidget()
        hl = QHBoxLayout(hd)
        hl.setContentsMargins(24, 13, 16, 13)
        hl.setSpacing(12)
        self.menu_wheel = dib.Engrane(26)
        hl.addWidget(self.menu_wheel, 0, Qt.AlignmentFlag.AlignVCenter)
        self.menu_rotulo = QLabel("Ajustes", objectName="setTitle")
        hl.addWidget(self.menu_rotulo, 1)
        # (21-dic-2026) buscador: filtra las filas de todas las pestañas a la vez (Ctrl+F)
        self.menu_search = QLineEdit(objectName="setSearch")
        self.menu_search.setPlaceholderText("Buscar   " + key_label("Ctrl+F"))
        self.menu_search.setClearButtonEnabled(True)
        self.menu_search.setFixedSize(230, 36)     # (24-dic-2026: con el radio mayor que medio alto, Qt lo dejaba con esquinas de caja)
        self.menu_search.setAccessibleName("Buscar en Ajustes")
        self.menu_search.addAction(qta.icon("ph.magnifying-glass", color=T.MUTED), QLineEdit.ActionPosition.LeadingPosition)
        self.menu_search.textChanged.connect(self._menu_search)
        hl.addWidget(self.menu_search, 0, Qt.AlignmentFlag.AlignVCenter)
        self.menu_close = QPushButton("", objectName="gearButton")
        self.menu_close.setFixedSize(36, 36)
        self.menu_close.setStyleSheet(GEAR_QSS.replace("20px", "18px"))
        self.menu_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.menu_close.setToolTip("Cerrar  (Esc)")
        self.menu_close.setAccessibleName("Cerrar ajustes")
        set_button_icon(self.menu_close, "ph.x", T.MUTED, 18)
        self.menu_close.clicked.connect(m.hide)
        hl.addWidget(self.menu_close, 0, Qt.AlignmentFlag.AlignVCenter)
        bx.addWidget(hd)
        hr = QFrame()
        hr.setFixedHeight(1)
        hr.setStyleSheet(f"background:{T.BORDER if not T.NUEVA else 'transparent'};")
        bx.addWidget(hr)

        # el fondo oscurecido detrás del panel (sobre la ventana de RawFlow; se va al cerrarlo)
        self.menu_scrim = QWidget(self.centralWidget() or self)
        self.menu_scrim.setStyleSheet("background: rgba(0, 0, 0, 130);")
        self.menu_scrim.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.menu_scrim.hide()

        def _closed():
            try:                                        # (al cerrar RawFlow el ⚙ ya puede estar borrado)
                anim.spin_icon(self.btn_gear, 0)
                self.menu_scrim.hide()
                if self._cine is not None:
                    self._cine.cierra()
                if self.isla is not None:
                    self.isla.cierra_panel()
            except RuntimeError:
                pass
        anim.on_hide(m, _closed)

        # --- cuerpo: pestañas a la izquierda, su página a la derecha
        body = QWidget()
        bl = QHBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        rail = QFrame(objectName="setRail")
        rail.setFixedWidth(206)
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(14, 16, 14, 16)
        rl.setSpacing(4)
        bl.addWidget(rail)
        self.menu_glide = piezas.RailGlide(rail)
        self.menu_glide.setGeometry(14, 0, 178, 2000)
        self.menu_glide.lower()
        self.menu_explica = dib.Explica()           # el rincón de abajo: qué hace lo que se está mirando
        vr = QFrame()
        vr.setFixedWidth(1)
        vr.setStyleSheet(f"background:{T.BORDER if not T.NUEVA else 'transparent'};")
        bl.addWidget(vr)
        stack = self.menu_stack = QStackedWidget()
        bl.addWidget(stack, 1)
        bx.addWidget(body, 1)
        from PySide6.QtWidgets import QButtonGroup
        group = QButtonGroup(rail)
        group.setExclusive(True)
        self.menu_tabs = {}

        # (21-dic-2026, «sigue puliendo la página de ajustes y todas sus pestañas») cada fila se apunta en un índice
        # (pestaña, texto, fila, tarjeta) para el buscador de la cabecera; cada pestaña lleva su aviso en la barra
        self.menu_index, self.menu_cards, self.menu_badges, self.menu_empty = [], {}, {}, {}
        self.menu_sueltos = {}                          # lo que no es una fila (cifras, losetas, botones): solo sin buscar
        cur = {"tab": "", "card": None}

        def page(key: str, icon: str, title: str) -> QVBoxLayout:
            cur["tab"] = key
            self.menu_cards[key], self.menu_sueltos[key] = [], []
            b = QPushButton(f"  {title}", objectName="setTab")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setProperty("noveil", True)
            b.setMinimumHeight(40)
            b.setIconSize(QSize(18, 18))
            b.setIcon(qta.icon(icon, color=T.MUTED, color_active=T.TEXT, color_on=T.ACCENT))
            b.setAccessibleName(f"Pestaña {title}")
            bh = QHBoxLayout(b)                      # su aviso, a la derecha («7/8», «2», resultados del buscador)
            bh.setContentsMargins(0, 0, 10, 0)
            bh.addStretch(1)
            badge = QLabel("", objectName="setBadgeCount")
            badge.setFixedHeight(20)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.hide()
            bh.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
            self.menu_badges[key] = badge
            group.addButton(b)
            rl.addWidget(b)
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            sc.setFrameShape(QFrame.Shape.NoFrame)
            sc.setStyleSheet("QScrollArea { background: transparent; border: none; }")
            inner = QWidget(objectName="setPage")
            sc.setWidget(inner)
            sc.viewport().setAutoFillBackground(False)
            lay = QVBoxLayout(inner)
            lay.setContentsMargins(24, 20, 24, 20)
            lay.setSpacing(10)
            # (1-ene-2027) al salir la barra de desplazamiento (abrir la ficha de un programa), todo se encogía 8 px de golpe: los pone el margen
            barra = sc.verticalScrollBar()
            barra.rangeChanged.connect(lambda _a, b, lay=lay, barra=barra: lay.setContentsMargins(24, 20, 24 - (barra.sizeHint().width() if b > 0 else 0), 20))
            emp = QLabel("Nada aquí", objectName="setPageSub")
            emp.setAlignment(Qt.AlignmentFlag.AlignCenter)
            emp.hide()
            lay.addWidget(emp)
            self.menu_empty[key] = emp
            stack.addWidget(sc)
            self.menu_tabs[key] = (b, sc)
            b.clicked.connect(lambda _=False, k=key: self._menu_tab(k))
            return lay

        def card(lay: QVBoxLayout, title: str = "") -> QVBoxLayout:
            t = None
            if title:
                t = QLabel(title if T.NUEVA else title.upper(), objectName="setGroup")
                lay.addWidget(t)
            f = QFrame(objectName="setCard")
            cl = QVBoxLayout(f)
            cl.setContentsMargins(7, 7, 7, 7)
            cl.setSpacing(0)
            lay.addWidget(f)
            cur["card"] = {"frame": f, "title": t, "rows": [], "seps": []}
            self.menu_cards[cur["tab"]].append(cur["card"])
            return cl

        def index_row(w: QWidget, text: str) -> None:
            w.setObjectName("setRow")
            w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            e = {"tab": cur["tab"], "text": text.lower(), "w": w, "card": cur["card"]}
            self.menu_index.append(e)
            if cur["card"] is not None:
                cur["card"]["rows"].append(e)

        def row(cl: QVBoxLayout, title: str, desc: str, control: QWidget, dibujo: str = "", extra: QWidget = None,
                ve: bool = True) -> dib.Fila:
            """Una fila: su dibujo, su nombre y su control. `desc` sale en el rincón al mirarla (y la encuentra el buscador).
            `ve=False`: sin nombre, porque su botón ya lo dice."""
            d = dib.Dibujo(dibujo) if dibujo else None
            fila = dib.Fila(title, desc, self.menu_explica, d)
            if cur["tab"] == "ajustes" and dibujo in videos.VIDEOS and (ve or dibujo == "ajustar"):       # (2-ene-2027) al pasar el ratón, su video
                fila.video, fila.escena, fila.cine = dibujo, videos.escena(dibujo), self._cine_mira
            r = QHBoxLayout(fila)
            r.setContentsMargins(8, 5, 8, 5)
            r.setSpacing(12)
            if d is not None:
                r.addWidget(d, 0, Qt.AlignmentFlag.AlignVCenter)
            if ve:
                col = QVBoxLayout()
                col.setSpacing(1)
                a = QLabel(title, objectName="setRowTitle")
                a.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)     # (no ensancha su columna)
                col.addWidget(a)
                if extra is not None:
                    col.addWidget(extra)
                r.addLayout(col, 1)
                r.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
            else:
                r.addWidget(control, 1, Qt.AlignmentFlag.AlignVCenter)
            fila.setMinimumHeight(46)
            fila.vigila(control)
            if d is not None and isinstance(control, SwitchButton):       # apagada, en gris; al encenderla, da una vuelta
                control.toggled.connect(d.enciende)
                d.enciende(control.isChecked(), False)
            cl.addWidget(fila)
            index_row(fila, f"{title} {desc} {control.toolTip()}")
            return fila

        def stat(parent_lay: QHBoxLayout, icon: str, label_: str) -> QLabel:
            """Una cifra con su icono y su rótulo (como el resumen de Programas)."""
            f = QFrame(objectName="setStat")
            h = QHBoxLayout(f)
            h.setContentsMargins(14, 8, 14, 8)
            h.setSpacing(12)
            ic_ = QLabel()
            ic_.setPixmap(qta.icon(icon, color=T.ACCENT).pixmap(22, 22))
            h.addWidget(ic_)
            v = QVBoxLayout()
            v.setSpacing(0)
            num_ = dib.Rodillo("—", objectName="setStatNum")
            v.addWidget(num_)
            v.addWidget(QLabel(label_, objectName="setStatLbl"))
            h.addLayout(v, 1)
            parent_lay.addWidget(f, 1)
            self.menu_sueltos[cur["tab"]].append(f)
            return num_

        def action(text: str, icon: str, slot, tip: str = "") -> QPushButton:
            b = QPushButton(text, objectName="chipButton")
            b.setIcon(qta.icon(icon, color=T.TEXT))
            b.setIconSize(QSize(15, 15))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(T.CHIP_H)
            if tip:
                b.setToolTip(tip)
                if not text:
                    b.setAccessibleName(tip)
            b.clicked.connect(slot)
            return b

        def as_switch(b) -> QWidget:
            """Los interruptores de antes (con su texto) como interruptor de fila: sin texto, 52×28."""
            b.setText("")
            b.setMinimumWidth(0)
            b.soft = True
            b.setFixedSize(52, 28)
            return b

        # --- PASOS
        # (21-dic-2026, «pule todos sus pasos para que todo se vea bonito y profesional») arriba, el resumen (pasos activos, tiempo
        # estimado, quién edita). (25-dic-2026) una línea une los 8: al apagar uno, lo rodea y los demás siguen en su sitio; cada paso,
        # con su icono vivo y su tiempo como una barra. Al abrir, una luz los recorre y cada uno despierta a su paso.
        lay = page("pasos", "ph.checks", "Pasos")
        srow = QHBoxLayout()
        srow.setSpacing(10)
        self.steps_stat_on = stat(srow, "ph.check-circle", "activos")
        self.steps_stat_time = stat(srow, "ph.timer", "en total")
        self.steps_stat_editor = stat(srow, "ph.magic-wand", "edita")
        lay.addLayout(srow)
        cl = card(lay)
        self.menu_switches, self.menu_times, self.menu_icons, self.menu_nums = {}, {}, {}, {}
        for i, (name, sub_) in enumerate(STEPS):
            what_ = self.STEP_DESC[i] if i < len(self.STEP_DESC) else ""
            ic = self.menu_icons[i] = dib.DibujoPaso(i)

            def escena(p, r_, t, k=i):
                stepicons.scene(p, k, r_.center().x(), r_.center().y(), 78, QColor("#C6CAD3"), QColor(T.ACCENT), t, t > 0)
            rw = dib.Fila(name, f"{what_}.\n{sub_}", self.menu_explica, ic, escena)
            r = QHBoxLayout(rw)
            r.setContentsMargins(10, 0, 10, 0)
            r.setSpacing(16)
            rw.setFixedHeight(58)
            num = QLabel(str(i + 1), objectName="setStepNum")   # el número del paso, como en la pantalla de proceso
            num.setFixedSize(26, 26)
            num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.menu_nums[i] = num
            r.addWidget(num)
            r.addSpacing(4)                            # (por aquí pasa la línea cuando rodea un paso apagado)
            r.addWidget(ic)
            n = QLabel(name)
            n.setProperty("rf_extra", "font-size:15px; font-weight:600;")
            n.setStyleSheet(f"color:{T.TEXT}; font-size:15px; font-weight:600;")
            n.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)     # (todas miden lo mismo: si no, al encoger, cada barra saldría distinta)
            n.ensurePolished()
            n.setMinimumWidth(max(n.fontMetrics().horizontalAdvance(f"{STEPS[k_][0]}  · no disponible aquí") for k_ in (STEP_SEL, STEP_LUM)) + 2)
            r.addWidget(n, 1)
            tl = self.menu_times[i] = dib.Tiempo()     # (4.81, mejora 25) lo que suma de tiempo
            r.addWidget(tl, 0, Qt.AlignmentFlag.AlignVCenter)
            if i in TOGGLEABLE:
                sw = SwitchButton("")
                sw.soft = True                         # (4.81, mejora 75) lima apagado: el vivo es de Empezar
                sw.setFixedSize(52, 28)
                sw.setAccessibleName(f"Paso {i + 1}: {name}")
                sw.toggled.connect(lambda on, k=i: self._menu_step(k, on))
                r.addWidget(sw, 0, Qt.AlignmentFlag.AlignVCenter)
                rw.vigila(sw)
                self.menu_switches[i] = (sw, n)
            else:
                al = QLabel("siempre", objectName="setRowDesc")
                al.setFixedWidth(52)
                al.setAlignment(Qt.AlignmentFlag.AlignCenter)
                r.addWidget(al, 0, Qt.AlignmentFlag.AlignVCenter)
            cl.addWidget(rw)
            index_row(rw, f"paso {i + 1} {name} {sub_} {what_}")
        self.menu_camino = dib.Camino(cur["card"]["frame"], list(self.menu_nums.values()))
        self.menu_camino.al_pasar = self._paso_despierta
        foot_ = QHBoxLayout()
        foot_.setContentsMargins(4, 0, 0, 0)
        self.menu_sum = label("", "faint")
        foot_.addWidget(self.menu_sum, 1)
        self.btn_steps_all = action("Encender todos", "ph.check-square", self._steps_all_on)
        hueco = self.btn_steps_all.sizePolicy()
        hueco.setRetainSizeWhenHidden(True)            # (al aparecer, nada cambia de sitio)
        self.btn_steps_all.setSizePolicy(hueco)
        foot_.addWidget(self.btn_steps_all)
        lay.addLayout(foot_)
        lay.addStretch(1)

        # --- GENERAL
        # (21-dic-2026, «mejora la página general para que tenga más opciones y ajustes») por tarjetas, cada opción en su fila. Las
        # nuevas (rawflow/opciones.py) encienden o apagan algo que el código ya hacía; todas vienen como hasta hoy.
        # (25-dic-2026) en dos columnas: las 18 a la vista, sin bajar.
        lay = page("ajustes", "ph.sliders-horizontal", "General")
        cols = self.menu_cols = dib.Columnas()
        lay.addWidget(cols)
        izq, der = cols.cols
        cl = card(izq, "Edición")
        # (8-dic-2026, «Deja en ajustes la opción de reemplazar Imagen AI por la mía así no se rompe el flujo de los
        # pasos») quién edita en el paso 4: Imagen AI o RawFlow. El paso sigue en su sitio, con su carpeta.
        self.editor_note = QLabel("", cols)            # (lo que dice el rincón al mirar esa fila: cambia con el interruptor)
        self.editor_note.hide()
        self.editor_switch = SwitchButton("")
        self.editor_switch.soft = True
        self.editor_switch.setFixedSize(52, 28)
        self.editor_switch.setAccessibleName("Editar con RawFlow en vez de Imagen AI")
        self.editor_switch.toggled.connect(self._menu_editor)
        self.editor_row = row(cl, "Editar con RawFlow", "En vez de Imagen AI: sin internet y gratis.", self.editor_switch, "editor")
        row(cl, "Imagen AI", "Su perfil, el tipo de foto y la clave: con su app y Bridge, o por internet.", self.btn_imagen, "ajustar",
            ve=False)
        if core.SYSTEM == "Darwin":
            for b, d_, que in ((self.btn_ia_mac, "mirar", "Las mismas que en Windows: apartan mejor las movidas y las desenfocadas."),
                               (self.btn_perms, "permiso", "Lo que macOS tiene que dejarle a RawFlow para manejar los programas."),
                               (self.btn_vm, "maquina", "Un Windows dentro del Mac, para los programas que solo hay allí.")):
                row(cl, b.text(), que, b, d_, ve=False)
        self.opt_widgets, self.opt_filas = {}, {}

        def option_row(cl_: QVBoxLayout, o) -> None:
            if o.kind == "switch":
                w = SwitchButton("")
                w.soft = True
                w.setFixedSize(52, 28)
                w.setChecked(opciones.is_on(self.settings, o))
                w.toggled.connect(lambda on, k=o.key: self._option_switch(k, on))
            elif o.kind == "choice":
                w = piezas.Combo(objectName="setCombo")
                for t_, v_ in o.choices:
                    w.addItem(t_, v_)
                w.setCurrentIndex(max(0, w.findData(opciones.value(self.settings, o))))
                w.setFixedWidth(132)
                w.currentIndexChanged.connect(lambda _i, k=o.key, ww=w: self._option_value(k, ww.currentData()))
            else:
                w = QLineEdit(objectName="setInput")
                w.setText(", ".join(x[:-4] if x.lower().endswith(".exe") else x
                                    for x in opciones.value(self.settings, o).split(",") if x))
                w.setPlaceholderText("Ninguno")
                w.setFixedWidth(160)
                w.editingFinished.connect(lambda k=o.key, ww=w: self._option_value(k, ww.text()))
            w.setAccessibleName(o.title)
            self.opt_widgets[o.key] = w
            f_ = self.opt_filas[o.key] = row(cl_, o.title, o.desc, w, o.dibujo)
            if o.kind == "choice":                     # el dibujo enseña lo elegido (cuántas a la vez…)
                f_.dibujo.valor = w.currentData() or ""
                w.currentIndexChanged.connect(lambda _i, ww=w, d=f_.dibujo: d.pon(ww.currentData() or ""))

        for gkey, gtitle in opciones.GROUPS:
            cl = card(izq if gkey in ("seleccion", "entrega") else der, gtitle)
            if gkey == "memoria":                       # los interruptores de siempre, en su fila
                row(cl, "Empezar sola", "Al conectar una memoria con fotos, con una cuenta atrás de 3 s que puedes parar.",
                    as_switch(self.btn_auto), "solo")
            if gkey == "seleccion":
                row(cl, "Modo selección", "Sin evento: arrastras una carpeta y separa las buenas de las malas ahí mismo.",
                    as_switch(self.btn_sel), "separar")
                if self._gemma_here():
                    row(cl, "Análisis profundo", "Una IA local (Gemma) mira cada foto entera y caza las movidas que se colaban.",
                        as_switch(self.btn_gemma), "lupa")
            if gkey == "equipo":                        # (25-dic-2026, «pero deja en ajustes para escoger la antigua»)
                from rawflow.isla_piezas import DosInterfaces
                self.pick_ui = DosInterfaces(T.INTERFAZ)
                self.pick_ui.elegida.connect(self._cambia_interfaz)
                row(cl, "Interfaz", "La nueva: una foto y una pieza negra que cambia de forma. La antigua: la de siempre, en lima.", self.pick_ui,
                    "interfaz")
                self.menu_index[-1]["text"] += " nueva antigua aspecto diseño blanco y negro lima clásica anterior"
            for o in [o for o in opciones.OPCIONES if o.group == gkey]:
                option_row(cl, o)
        rrow = QHBoxLayout()
        rrow.addStretch(1)
        self.btn_opt_reset = action("Restablecer", "ph.arrow-counter-clockwise", self._options_reset, "Todo como vino de fábrica")
        rrow.addWidget(self.btn_opt_reset)
        self.menu_sueltos["ajustes"].append(self.btn_opt_reset)
        izq.addLayout(rrow)
        cols.cierra()
        # (9-dic-2026, el usuario: «elimina eso, deja todo por default») sin «Animaciones», «Tamaño del texto» ni
        # «Sonido al terminar»; sin «CARPETA DEL EVENTO» (dónde se crea y la copia de seguridad siguen como estaban).
        lay.addStretch(1)

        # --- PROGRAMAS
        lay = page("programas", "ph.squares-four", "Programas")
        self.programs_page = None
        self._programs_lay = lay                       # (se llena al abrir la pestaña: mira el registro de Windows)

        # --- SOPORTE
        # (21-dic-2026, «mejora la página de soporte») reportes, registros y carpetas, ayuda con sus atajos y «Acerca de».
        # (25-dic-2026) lo que era una lista de ocho filas con su párrafo y su botón, en ocho losetas
        lay = page("soporte", "ph.lifebuoy", "Soporte")
        diag_dir = self.LOG.parent / "diagnostico"
        grid = QGridLayout()
        grid.setSpacing(5)                             # (cada loseta deja 3 px alrededor para levantarse)
        losetas = [self.btn_copy_report, self.btn_report]
        for dibujo_, text_, tip_, slot_ in (
                ("registro", "Registro", "Todo lo que hizo, paso a paso  (Ctrl+L)", self._show_log),
                ("historial", "Historial", "Los eventos, con sus tiempos  (Ctrl+H)", self._show_history),
                ("problemas", "Problemas", "Reintentos, fallos y avisos de los últimos eventos", self._problems_open),
                ("captura", "Capturas", "Lo que se veía en pantalla cuando algo falló", lambda: self._open_path(diag_dir)),
                ("carpeta", "Datos", "Registros, historial y ajustes de este equipo", lambda: self._open_path(self.LOG.parent)),
                ("brujula", "Recorrido", "Un repaso corto de cómo se usa  (F1)", self._show_tour)):
            b = dib.Loseta(dibujo_, text_)
            b.setToolTip(tip_)
            b.clicked.connect(slot_)
            losetas.append(b)
        for k_i, b in enumerate(losetas):
            grid.addWidget(b, k_i // 4, k_i % 4)
            cur["card"] = None
            self.menu_index.append({"tab": "soporte", "text": f"{b.text()} {b.toolTip()}".lower(), "w": b, "card": None})
        lay.addLayout(grid)
        # (21-dic-2026, «el identificador de la PC, la IP de la PC, cosas únicas para identificar esta PC, su huella»)
        cl = card(lay, "Este equipo")
        self.pc_huella = dib.Descifra("…", objectName="pcHuella")
        self.pc_huella.setFont(font(20, QFont.Weight.Bold, mono=True))
        self.pc_huella.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.pc_yema = dib.Yema(62)
        fila = dib.Fila("Huella del equipo", "Única de este PC. No cambia al reinstalar RawFlow ni Windows.", self.menu_explica,
                        escena=lambda p, r_, t: dib.pinta(p, "maquina", r_.center().x(), r_.center().y(), 62, "#C6CAD3", T.ACCENT,
                                                          (t % 1.9) / 1.9))
        fh = QHBoxLayout(fila)
        fh.setContentsMargins(12, 8, 8, 8)
        fh.setSpacing(18)
        fh.addWidget(self.pc_yema)
        fh.addWidget(self.pc_huella, 1)
        fh.addWidget(action("Copiar", "ph.copy", lambda: self._pc_copy(huella_only=True),
                            "Copiar la huella (identificador ip mac del equipo)"))
        cl.addWidget(fila)
        index_row(fila, "huella del equipo identificador ip mac copiar")
        self.pc_pub = QLabel("", objectName="pcVal")
        self.pc_pub.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.pc_pub.hide()
        self.btn_pc_pub = action("Ver", "ph.globe", self._pc_public, "Pregunta a api.ipify.org (solo al pulsar)")
        row(cl, "IP pública", "La que ve internet. Se pregunta fuera (api.ipify.org), solo si pulsas.", self.btn_pc_pub, "mundo",
            extra=self.pc_pub)
        prow = QHBoxLayout()
        prow.setContentsMargins(8, 6, 8, 5)
        prow.setSpacing(8)
        # (25-dic-2026) los 45 datos, plegados: se abren al pedirlos (o si el buscador encuentra algo dentro)
        self.btn_pc_mas = action("Todos los datos", "ph.caret-down", lambda: self._pc_pliega())
        set_button_icon(self.btn_pc_mas, "ph.caret-down", T.TEXT, 14)
        prow.addWidget(self.btn_pc_mas)
        self.pc_estado = QLabel("", objectName="setRowDesc")       # («41 de 45 datos · leídos en 0.8 s», y los avisos)
        self.pc_estado.setWordWrap(True)
        prow.addWidget(self.pc_estado, 1)
        self.btn_pc_leer = action("", "ph.arrows-clockwise", lambda: self._pc_load(fresh=True), "Volver a leer")
        prow.addWidget(self.btn_pc_leer)
        prow.addWidget(action("Copiar todo", "ph.copy-simple", lambda: self._pc_copy()))
        cl.addLayout(prow)
        self.pc_fold = QWidget()
        pf = QVBoxLayout(self.pc_fold)
        pf.setContentsMargins(0, 0, 0, 0)
        pcbox = QWidget()
        pf.addWidget(pcbox)
        pg_ = QGridLayout(pcbox)
        pg_.setContentsMargins(10, 6, 10, 8)
        pg_.setHorizontalSpacing(18)
        pg_.setVerticalSpacing(5)
        # (21-dic-2026, «pule más la huella… con más datos que los programas ven para identificar las PCs») las
        # filas, por grupos, salen de `huella.SECCIONES` (la misma tabla que «Copiar todo»)
        import html as html_
        from rawflow import huella as hu_
        self.pc_vals: dict[str, QLabel] = {}
        self.pc_keys: dict[str, QLabel] = {}       # (el rótulo de cada fila, para esconderla con su valor)
        self.pc_secs: list[tuple[QLabel, list[str]]] = []
        # (22-dic-2026, «continúa puliendo») cada fila dice qué clase de dato es con un punto de color (la leyenda,
        # arriba) y lo explica al pasar el ratón por su nombre: `huella.NOTAS`
        tono_ = {"huella": T.ACCENT, "fijo": T.OK, "windows": T.WARN, "comun": T.FAINT}
        clases_ = dict(hu_.CLASES)

        def punto_(clase: str, px: int = 8) -> str:
            return f'<span style="color:{tono_.get(clase, T.FAINT)}; font-size:{px}px;">●</span>'
        self.pc_leyenda = QLabel(" &nbsp;&nbsp;&nbsp; ".join(
            f"{punto_(c_)}&nbsp;{html_.escape(t_).replace(' ', '&nbsp;')}" for c_, t_ in hu_.CLASES),
            objectName="setRowDesc")
        self.pc_leyenda.setTextFormat(Qt.TextFormat.RichText)
        self.pc_leyenda.setWordWrap(True)
        pg_.addWidget(self.pc_leyenda, 0, 0, 1, 2)
        i_ = 1
        for sec_, filas_ in hu_.SECCIONES:
            s_ = QLabel(sec_.upper(), objectName="pcSec")
            pg_.addWidget(s_, i_, 0, 1, 2)
            self.pc_secs.append((s_, [k_ for k_, _l in filas_]))
            i_ += 1
            for key_, lab_ in filas_:
                clase_, que_ = hu_.NOTAS.get(key_, ("comun", ""))
                self.pc_keys[key_] = QLabel(f"{punto_(clase_)}&nbsp;&nbsp;{html_.escape(lab_)}", objectName="pcKey")
                self.pc_keys[key_].setTextFormat(Qt.TextFormat.RichText)
                if que_:                           # (con <qt> la ayuda se parte en líneas sola)
                    self.pc_keys[key_].setToolTip(
                        f"<qt>{html_.escape(que_)}<br>{punto_(clase_, 9)} <span style=\"color:{T.MUTED};\">"
                        f"{html_.escape(clases_.get(clase_, '').capitalize())}</span></qt>")
                pg_.addWidget(self.pc_keys[key_], i_, 0, Qt.AlignmentFlag.AlignTop)
                v_ = QLabel("…", objectName="pcVal")
                v_.setFont(font(12, tnum=True))    # (la de ancho fijo ponía el ID de Windows en mayúsculas)
                v_.setWordWrap(True)
                v_.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                pg_.addWidget(v_, i_, 1)
                self.pc_vals[key_] = v_
                i_ += 1
        pg_.setColumnStretch(1, 1)
        self.pc_fold.hide()
        cl.addWidget(self.pc_fold)
        index_row(pcbox, "este equipo identificador nombre usuario ip local mac red windows machineguid uuid placa base "
                         "numero de serie bios chasis disco discos volumen procesador tarjeta grafica gpu memoria ram "
                         "modulos sistema sid dominio producto instalado perfil de hardware hwid telemetria "
                         "windows update publicidad adaptadores wifi ethernet bluetooth pantallas monitor edid tpm "
                         "arranque seguro secure boot firmware eui wwn guid duid dhcp propietario registrado idioma "
                         "zona horaria resolucion")
        self._pc_row = self.menu_index[-1]
        # (2-ene-2027, el usuario: «elimina eso») sin la tarjeta «Atajos»: los atajos siguen valiendo, solo no se listan
        cl = card(lay)
        self.about_line = QLabel(run_stamp(), objectName="setRowDesc")
        self.about_line.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.about_line.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row(cl, f"RawFlow {__version__}", "Busca ahora si hay una versión nueva, aunque la búsqueda automática esté apagada.",
            action("Buscar versión", "ph.arrow-circle-up", self._check_update_now), "rf", extra=self.about_line)
        lay.addStretch(1)

        rl.addStretch(1)
        rl.addWidget(self.menu_explica)
        rl.addSpacing(8)
        foot = QLabel(f"RawFlow {__version__}", objectName="setRowDesc")
        foot.setContentsMargins(10, 0, 0, 0)
        rl.addWidget(foot)
        last = str(self.settings.value("ajustes_pestana", "pasos") or "pasos")
        self._menu_tab(last if last in self.menu_tabs else "pasos", save=False)
        # (21-dic-2026) Ctrl+1…4: cada pestaña; Ctrl+F: el buscador
        from PySide6.QtGui import QKeySequence, QShortcut
        for n_, key_ in enumerate(self.menu_tabs, 1):
            sc_ = QShortcut(QKeySequence(f"Ctrl+{n_}"), m)
            sc_.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc_.activated.connect(lambda k=key_: self._menu_tab(k))
            self.menu_tabs[key_][0].setToolTip(f"Ctrl+{n_}")
        sc_ = QShortcut(QKeySequence("Ctrl+F"), m)
        sc_.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        sc_.activated.connect(lambda: (self.menu_search.setFocus(), self.menu_search.selectAll()))
        m.setFixedWidth(self.MENU_W)

    MENU_W = 1040                                   # (21-dic-2026) panel de Ajustes con pestañas (antes, menú de 480)
    MENU_H = 720

    def _menu_tab(self, key: str, save: bool = True) -> None:
        """Enseña la pestaña `key` (pasos, ajustes, programas, soporte) y la recuerda para la próxima vez."""
        b, sc = self.menu_tabs[key]
        if self._cine is not None and self.menu_stack.currentWidget() is not sc:
            self._cine.cierra()
        antes = self.menu_stack.currentIndex()
        foto_ = dibujos.sale(self.menu_stack.currentWidget().viewport()) if self.menu_stack.currentWidget() is not sc else None
        b.setChecked(True)
        self._glide()
        if key == "programas":
            self._ensure_programs()
        if key == "ajustes":
            QTimer.singleShot(900, self, self._cine_prepara)
        if self.menu_stack.currentWidget() is not sc:
            self.menu_stack.setCurrentWidget(sc)
            if self.menu.isVisible():
                # (25-dic-2026) la página llega desde donde fue la marca de la pestaña, pieza a pieza, y el engranaje gira hacia allí
                pasos_ = self.menu_stack.currentIndex() - antes
                self.menu_wheel.gira(60 * pasos_)
                if key == "pasos" and not T.reduce_motion():
                    for tl in self.menu_times.values():      # (antes de la foto con la que entra la página)
                        tl.vacia()
                dibujos.entra(sc.viewport(), self._menu_pieces(key), pasos_ > 0, foto_)
                if key == "pasos":
                    self._pasos_despiertan(340)
        if key == "soporte" and self.menu.isVisible():
            self._pc_load()                        # (21-dic-2026) «Este equipo», la primera vez
        if save:
            self.settings.setValue("ajustes_pestana", key)

    def _menu_pieces(self, key: str) -> list:
        """Las piezas de una pestaña, para que entren una tras otra: sus tarjetas con su rótulo, sus cifras y sus losetas."""
        out = [w for w in self.menu_sueltos.get(key, ())]
        for c in self.menu_cards.get(key, ()):
            out += [c["title"], c["frame"]]
        out += [e["w"] for e in self.menu_index if e["tab"] == key and e["card"] is None]
        if key == "pasos":
            out += [self.menu_sum, self.btn_steps_all]
        if key == "programas" and self.programs_page is not None:
            out += self.programs_page.piezas()
        return out

    def _pasos_despiertan(self, espera: int = 0) -> None:
        """(25-dic-2026) Al abrir Pasos: una luz baja por la línea y, al llegar a cada uno, su icono se mueve y su barra de tiempo crece."""
        if T.reduce_motion():
            return
        for tl in self.menu_times.values():
            tl.vacia()
        self._crecen = True
        QTimer.singleShot(espera, self.menu_camino, self.menu_camino.luz)
        QTimer.singleShot(espera + 2100, self, self._pasos_despiertos)

    def _pasos_despiertos(self) -> None:
        """(por si la luz no llegó a pasar: se cerró a medias) ninguna barra se queda sin crecer."""
        self._crecen = False
        for tl in self.menu_times.values():
            tl.crece()

    def _paso_despierta(self, i: int) -> None:
        self.menu_icons[i].vueltas.toca()
        if getattr(self, "_crecen", False):
            self.menu_times[i].crece()

    def _pc_pliega(self, abre: bool | None = None) -> None:
        """«Todos los datos» de este equipo: se abren y se cierran con su altura."""
        cerrado = self.pc_fold.isHidden() or anim.leaving(self.pc_fold)
        abre = cerrado if abre is None else abre
        self._pc_abierto = bool(abre)
        if abre == (not cerrado):
            return
        anim.spin_icon(self.btn_pc_mas, 180 if abre else 0)
        if abre:
            self.pc_fold.show()
            anim.reveal(self.pc_fold)
        else:
            anim.conceal(self.pc_fold)

    def _glide(self, animado: bool = True) -> None:
        """(24-dic-2026) Lo que marca la pestaña elegida se desliza hasta ella (al abrir Ajustes ya está en su sitio)."""
        b = next((b for b, _ in self.menu_tabs.values() if b.isChecked()), None)
        if b is not None and b.height() > 10 and self.menu.isVisible():
            self.menu_glide.go(b.y(), b.height(), animado)

    def _ensure_programs(self):
        """La pestaña Programas se arma la primera vez que hace falta (mira el registro de Windows)."""
        if self.programs_page is None:
            from rawflow.programas_ui import ProgramsPage
            self.programs_page = ProgramsPage(log=self._log, busy=lambda: bool(self.pipe and self.pipe.isRunning()),
                                              explica=self.menu_explica)
            lay = self._programs_lay
            lay.insertWidget(lay.count(), self.programs_page)
            lay.addStretch(1)
        return self.programs_page

    def _pc_load(self, fresh: bool = False) -> None:
        """(21-dic-2026) Soporte › «Este equipo»: se lee en otro hilo la primera vez que se abre la pestaña (Windows
        tarda ~1 s en contestar lo del hardware) y se pinta al llegar. `fresh`: «Volver a leer» (tras cambiar de red,
        conectar una pantalla…); mientras tanto se queda lo que había."""
        if getattr(self, "_pc_busy", False) or (getattr(self, "_pc_data", None) is not None and not fresh):
            return
        self._pc_busy = True
        self.pc_estado.setText("Leyendo…")
        self.btn_pc_leer.setEnabled(False)
        if not getattr(self, "_pc_wired", False):
            self.pc_ready.connect(self._pc_fill)
            self.pc_public.connect(self._pc_public_done)
            self._pc_wired = True
        import threading

        def work():
            try:
                from rawflow import huella
                d = huella.collect(fresh=fresh)
            except Exception:  # noqa: BLE001
                d = {}
            try:
                self.pc_ready.emit(d)
            except RuntimeError:                   # (la ventana ya se cerró)
                pass
        threading.Thread(target=work, daemon=True, name="huella-del-equipo").start()

    def _pc_fill(self, d: dict) -> None:
        from rawflow import huella
        self._pc_busy, self._pc_data = False, dict(d or {})
        d = self._pc_data
        self.pc_huella.setText(str(d.get("huella") or "—"))
        self.pc_yema.pon(str(d.get("huella") or ""))
        vals, porque = huella.vista(d), huella.vacios(d)
        self.pc_estado.setText(huella.resumen(d))
        self.btn_pc_leer.setEnabled(True)
        for key, lab in self.pc_vals.items():
            v = vals.get(key, "")
            # («—»: Windows no lo dio, no hay permiso o este PC no lo tiene; si se sabe por qué, se dice)
            lab.setText(huella.pintar(v) if v else "—" + (f" ({porque[key]})" if key in porque else ""))
            lab.setToolTip(v)
            ver = bool(v) or sys.platform == "win32"   # (en el Mac no hay registro ni TPM: sus filas no salen vacías)
            lab.setVisible(ver)
            self.pc_keys[key].setVisible(ver)
        for sec, keys in self.pc_secs:
            sec.setVisible(any(not self.pc_vals[k].isHidden() for k in keys))

    def _pc_copy(self, huella_only: bool = False) -> None:
        d = getattr(self, "_pc_data", None)
        if not d:
            ux.toast(self.centralWidget(), "Aún estoy leyendo los datos del equipo…", "ok")
            return
        from rawflow import huella
        txt = str(d.get("huella") or "") if huella_only else huella.text(d, getattr(self, "_pc_pub_ip", ""))
        QApplication.clipboard().setText(txt)
        ux.toast(self.centralWidget(), "Huella copiada." if huella_only else "Datos de este equipo copiados.", "ok")

    def _pc_public(self) -> None:
        """«Ver IP pública»: la ÚNICA consulta fuera del equipo (api.ipify.org), y solo al pulsarlo."""
        if getattr(self, "_pc_pub_busy", False):
            return
        if not getattr(self, "_pc_wired", False):
            self.pc_ready.connect(self._pc_fill)
            self.pc_public.connect(self._pc_public_done)
            self._pc_wired = True
        self._pc_pub_busy = True
        self.btn_pc_pub.setEnabled(False)
        self.btn_pc_pub.setText("…")
        import threading

        def work():
            from rawflow import huella
            ip = huella.public_ip()
            try:
                self.pc_public.emit(ip)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True, name="ip-publica").start()

    def _pc_public_done(self, ip: str) -> None:
        self._pc_pub_busy = False
        self.btn_pc_pub.setEnabled(True)
        self.btn_pc_pub.setText("Ver")
        self._pc_pub_ip = ip
        self.pc_pub.setText(ip or "¿Sin internet?")
        self.pc_pub.show()

    def _menu_search(self, text: str) -> dict[str, int]:
        """(21-dic-2026) Filtra las filas de todas las pestañas: se ven las que tienen todas las palabras, marcadas;
        cada pestaña dice cuántas tiene y, si la que está abierta no tiene ninguna, se pasa a la primera que sí.
        → {pestaña: coincidencias}."""
        import unicodedata

        def fold(t: str) -> str:
            return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")
        words = fold(text).split()
        counts = dict.fromkeys(self.menu_tabs, 0)
        for e in self.menu_index:
            hit = all(w in fold(e["text"]) for w in words)
            e["w"].setVisible(hit or not words)
            if bool(e["w"].property("hit")) != bool(words and hit):
                e["w"].setProperty("hit", bool(words and hit))
                e["w"].style().unpolish(e["w"])
                e["w"].style().polish(e["w"])
            counts[e["tab"]] += bool(words and hit)
        for cards in self.menu_cards.values():
            for c in cards:
                show = not words or any(all(w in fold(r["text"]) for w in words) for r in c["rows"])
                c["frame"].setVisible(show)
                if c["title"] is not None:
                    c["title"].setVisible(show)
                for s_ in c["seps"]:
                    s_.setVisible(not words)
        if words or self.programs_page is not None:
            pp = self._ensure_programs()
            for t in pp.tiles.values():
                hit = all(w in fold(f"{t.st.prog.name} {t.st.prog.what}") for w in words)
                t.setVisible(hit or not words)
                counts["programas"] += bool(words and hit)
        for k, emp in self.menu_empty.items():
            emp.setVisible(bool(words) and counts[k] == 0)
        for ws in self.menu_sueltos.values():                # (los resúmenes y botones sueltos, solo sin buscar)
            for w in ws:
                w.setVisible(not words)
        self.menu_sum.setVisible(not words)
        self.btn_steps_all.setVisible(not words and self.btn_steps_all.isEnabled())
        # los datos de este equipo están plegados: se abren si lo que se busca está dentro, y vuelven a como estaban
        self.pc_fold.setVisible(bool(self._pc_row["w"].property("hit")) if words else getattr(self, "_pc_abierto", False))
        self._menu_badges(counts if words else None)
        if words:
            now = next((k for k, (b, sc) in self.menu_tabs.items() if self.menu_stack.currentWidget() is sc), "")
            if not counts.get(now) and any(counts.values()):
                self._menu_tab(next(k for k in self.menu_tabs if counts[k]), save=False)
        return counts

    def _menu_badges(self, counts: dict[str, int] | None = None) -> None:
        """El aviso de cada pestaña: con búsqueda, cuántas coincidencias; sin ella, «7/8» si hay pasos apagados y en
        Programas cuántos piden atención (sin instalar, con restos, sin su preajuste o con actualización)."""
        def show(k, text, kind=""):
            b = self.menu_badges.get(k)
            if b is None:
                return
            b.setText(text)
            b.setVisible(bool(text))
            if b.property("kind") != kind:
                b.setProperty("kind", kind)
                b.style().unpolish(b)
                b.style().polish(b)
        if counts is not None:
            for k, n in counts.items():
                show(k, str(n) if n else "", "hit")
            return
        off = len(self.steps_off)
        show("pasos", f"{len(STEPS) - off}/{len(STEPS)}" if off else "", "warn")
        show("ajustes", "")
        show("soporte", "")
        show("programas", str(self._programs_attention) if getattr(self, "_programs_attention", 0) else "", "warn")

    def _programs_check(self):
        """Cuántos programas piden atención (para su aviso en la barra); se mira al abrir Ajustes."""
        if os.environ.get("RAWFLOW_SIN_APPS") == "1" and self.programs_page is None:
            n = 0
        else:
            try:
                from rawflow import preajustes, programas_admin as pa
                n = 0
                for st in pa.status_all():
                    if not st.installed or st.rest:
                        n += 1
                    elif preajustes.status(st.prog.key)[0] in ("falta", "sin_datos"):
                        n += 1
            except Exception:  # noqa: BLE001
                n = 0
        self._programs_attention = n
        if not self.menu_search.text().strip():
            self._menu_badges()

    def _fit_menu(self, keep_pos: bool = False) -> None:
        """Tamaño del panel: MENU_W × MENU_H, sin pasar de la ventana ni de la pantalla (entonces la página se
        desplaza por dentro)."""
        m = self.menu
        top, room = self._menu_room()
        area = self._menu_area()
        m.setFixedWidth(min(self.MENU_W, max(560, area.width())))
        h = min(self.MENU_H, room)
        m.setFixedHeight(h)
        self.menu_explica.setVisible(h >= 560)      # (ventana muy baja: lo que hace cada fila, en su globo de ayuda)
        if keep_pos:
            m.move(m.x(), max(area.top(), area.y() + (area.height() - h) // 2))

    def _menu_area(self):
        """(21-dic-2026) Donde va el panel de Ajustes: sobre la ventana de RawFlow, sin salirse de la pantalla."""
        scr = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        win = self.frameGeometry() if self.isVisible() else scr
        area = win.intersected(scr) if win.intersects(scr) else scr
        return area.adjusted(24, 24, -24, -24)

    def _menu_room(self):
        """(arriba, alto) que tiene el panel de Ajustes: centrado sobre la ventana; nunca menos de 360 px (ventana muy
        baja: usa la pantalla)."""
        area = self._menu_area()
        if area.height() < 360:
            area = (self.screen() or QApplication.primaryScreen()).availableGeometry().adjusted(8, 8, -8, -8)
        return area.top(), area.height()

    _cine = None                                    # la pieza con el video de la opción que se mira (ui/videos.py)

    def _cine_prepara(self) -> None:
        """General a la vista y ya quieta: sus videos, listos para salir sin un tirón."""
        if T.NUEVA and self.isla is not None and self.menu.isVisible() and self.menu_stack.currentWidget() is self.menu_tabs["ajustes"][1]:
            if self._cine is None:
                self._cine = videos.Cine(self.centralWidget())
            panel = QRectF(QPointF(self.centralWidget().mapFromGlobal(self.menu.pos())), self.menu.size().toSizeF())
            self._cine.prepara(panel, [f.video for f in self.menu_tabs["ajustes"][1].findChildren(dibujos.Fila) if f.cine is not None])

    def _cine_mira(self, fila, on: bool) -> None:
        """⚙ › General: el ratón (o el tabulador) llega a una opción, o se va. Su video sale al lado de Ajustes; si no hay sitio, en su rincón."""
        if self._cine is None:
            if not on:
                return
            self._cine = videos.Cine(self.centralWidget())
        if not on:
            self._cine.calla(fila)
            self.menu_explica.calla(fila)
            return
        if not self.menu.isVisible() or self.isla is None:
            return
        cw = self.centralWidget()
        panel = QRectF(QPointF(cw.mapFromGlobal(self.menu.pos())), self.menu.size().toSizeF())
        y = cw.mapFromGlobal(fila.mapToGlobal(QPoint(0, fila.height() // 2))).y()
        if not self._cine.muestra(fila, fila.video, panel, y):
            self.menu_explica.muestra(fila)

    def _menu_sitio(self) -> tuple[int, int]:
        area, m = self._menu_area(), self.menu
        return area.x() + (area.width() - m.width()) // 2, max(self._menu_room()[0], area.y() + (area.height() - m.height()) // 2)

    def _menu_recoloca(self) -> None:
        """(1-ene-2027) La ventana de RawFlow se movió o cambió de tamaño con Ajustes abierto: se queda en su centro, con la pieza detrás."""
        from PySide6.QtCore import QRect
        m = self.menu
        if self._cine is not None:
            self._cine.cierra()
        self._fit_menu()
        x, y = self._menu_sitio()
        m.move(x, y)
        if self.isla is not None and self.isla.panel is not None:
            self.isla.sigue_panel(QRect(x, y, m.width(), m.height()))
        elif self.menu_scrim.isVisible():
            self.menu_scrim.setGeometry(self.centralWidget().rect())

    def _open_menu(self, tab: str | None = None):
        self._sync_menu()
        if self.menu_search.text():
            self.menu_search.clear()
        self._menu_badges()
        QTimer.singleShot(0, self, self._programs_check)
        if tab:
            self._menu_tab(tab)
        elif self.menu_stack.currentWidget() is self.menu_tabs.get("programas", (None, None))[1] \
                and self.programs_page is not None:
            self.programs_page.refresh()                # (por si se instaló o quitó algo mientras estaba cerrado)
        m = self.menu
        if m.isVisible():                               # (ya abierto: solo cambió de pestaña)
            return
        anim.spin_icon(self.btn_gear, 60)               # (20-dic-2026, nº 52) gira 60° al abrir y vuelve al cerrar
        self._fit_menu()
        x, y = self._menu_sitio()
        if self.isla is not None and self.isla.isVisible():      # (26-dic-2026) la nueva: la pieza crece hasta ser Ajustes, y lo de dentro aparece en ella
            return self._menu_en_la_pieza(x, y)
        cw = self.centralWidget()                       # el resto de RawFlow, oscurecido detrás
        if cw is not None and self.isVisible():
            self.menu_scrim.setGeometry(cw.rect())
            self.menu_scrim.raise_()
            self.menu_scrim.show()
            anim.fade_in(self.menu_scrim, anim.ENTER_MS)
        # (4.81, mejora 29) aparece con un fundido y subiendo 12 px (Esc, la ✕ o un clic fuera lo cierran)
        if T.decorative():
            from PySide6.QtCore import QPropertyAnimation
            m.move(x, y + 12)
            a = QPropertyAnimation(m, b"pos", m)
            a.setDuration(anim.dur(anim.ENTER_MS))
            a.setStartValue(QPoint(x, y + 12))
            a.setEndValue(QPoint(x, y))
            a.setEasingCurve(anim.EASE_ENTER)
            m.show()
            a.start()
        else:
            m.move(x, y)
            m.show()
        self._glide(False)
        anim.fade_in_window(m, anim.ENTER_MS)
        if self.menu_stack.currentWidget() is self.menu_tabs.get("soporte", (None, None))[1]:
            self._pc_load()                        # (21-dic-2026) Ajustes se abrió con Soporte delante
        elif self.menu_stack.currentWidget() is self.menu_tabs.get("pasos", (None, None))[1]:
            self._pasos_despiertan(180)

    def _menu_en_la_pieza(self, x: int, y: int) -> None:
        """Ajustes con la interfaz nueva: la pieza negra va hasta su sitio y, ya casi puesta, se ve lo de dentro (del mismo negro)."""
        from PySide6.QtCore import QPropertyAnimation, QRect
        m = self.menu
        m.move(x, y)
        self.isla.abre_panel(QRect(x, y, m.width(), m.height()))
        QTimer.singleShot(1200, self, self._cine_prepara)
        quieto = T.reduce_motion()
        m.setWindowOpacity(1.0 if quieto else 0.0)
        m.show()
        self._glide(False)
        if not quieto:
            self._engrane_sube()
            a = self._menu_asoma = QPropertyAnimation(m, b"windowOpacity", m)
            a.setDuration(260)
            a.setStartValue(0.0)
            a.setEndValue(1.0)
            a.setEasingCurve(anim.EASE_ENTER)

            def asoma_():
                if m.isVisible():
                    a.start()
                    key = next((k for k, (_b, sc) in self.menu_tabs.items() if sc is self.menu_stack.currentWidget()), None)
                    if key:                        # (sus tarjetas, una tras otra)
                        dibujos.entra(self.menu_stack.currentWidget().viewport(), self._menu_pieces(key), True, None)
            QTimer.singleShot(290, m, asoma_)
        if self.menu_stack.currentWidget() is self.menu_tabs.get("soporte", (None, None))[1]:
            self._pc_load()
        elif self.menu_stack.currentWidget() is self.menu_tabs.get("pasos", (None, None))[1]:
            self._pasos_despiertan(420)

    def _engrane_sube(self) -> None:
        """El engranaje de la barra, rodando hasta el título de Ajustes (lo dibuja la isla, debajo de esta ventana, que aún no se ve)."""
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QPainter, QPixmap
        rueda, rot = self.menu_wheel, self.menu_rotulo
        g = self.devicePixelRatioF()
        ancho = min(rot.width(), rot.sizeHint().width() + 4)
        pm = QPixmap(round(ancho * g), round(rot.height() * g))
        pm.setDevicePixelRatio(g)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setFont(rot.font())
        p.setPen(QColor(T.TEXT))
        p.drawText(QRect(0, 0, ancho, rot.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, rot.text())
        p.end()
        self.isla.vuela_engrane(rueda.mapToGlobal(rueda.rect().center()), rueda.width(), rueda._pm, pm, QRect(rot.mapToGlobal(QPoint(0, 0)), rot.size().boundedTo(QSize(ancho, rot.height()))))

    def _steps_all_on(self):
        """(21-dic-2026) «Encender todos»: los pasos apagados vuelven (los que este equipo puede hacer)."""
        if self.pipe is not None and self.pipe.isRunning():
            return
        for i in sorted(self.steps_off):
            if i in TOGGLEABLE:
                self._menu_step(i, True)
        self._sync_menu()

    def _cambia_interfaz(self, cual: str) -> None:
        """(25-dic-2026) ⚙ › General › Interfaz: la nueva o la antigua. Los colores entran al arrancar, así que RawFlow se vuelve a abrir."""
        if self._busy() or getattr(self, "backups", None):
            self.pick_ui.pon(T.INTERFAZ)
            self.status.setText("Con un evento en marcha no se cambia la interfaz.")
            return
        self.settings.setValue("interfaz", cual)
        self.settings.sync()
        self._log(f"Ajustes: interfaz {cual}.")
        if cual == T.INTERFAZ:                         # (volvió a la que ya se ve)
            return
        from rawflow.ux_dialogos import ask
        if ask(self, f"Interfaz {cual}", "RawFlow se cierra y se vuelve a abrir con ella.", yes="Abrir de nuevo", no="Luego"):
            self._reabre()

    def _reabre(self) -> None:
        """RawFlow se cierra y se abre otra vez (el mismo programa, con sus mismas opciones)."""
        from PySide6.QtCore import QProcess
        args = sys.argv[1:] if getattr(sys, "frozen", False) else [os.path.abspath(sys.argv[0]), *sys.argv[1:]]
        os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        if self.close():
            QProcess.startDetached(sys.executable, args)
            QApplication.quit()

    def _option_switch(self, key: str, on: bool):
        from rawflow import opciones
        opciones.set_switch(self.settings, key, on)
        self._log(f"Ajustes: «{opciones.BY_KEY[key].title}» {'encendido' if on else 'apagado'}.")

    def _option_value(self, key: str, value):
        from rawflow import opciones
        o = opciones.BY_KEY[key]
        if str(opciones.value(self.settings, o)) == str(value or "") and o.kind != "text":
            return
        opciones.set_value(self.settings, key, str(value or ""))
        shown = str(value or "").strip() or ("Automático" if o.kind == "choice" else "ninguno")
        self._log(f"Ajustes: «{o.title}»: {shown}.")

    def _options_reset(self):
        from rawflow import opciones
        opciones.reset(self.settings)
        for key, w in getattr(self, "opt_widgets", {}).items():
            w.blockSignals(True)
            d = self.opt_filas[key].dibujo
            if isinstance(w, SwitchButton):
                on = opciones.BY_KEY[key].default        # (25-dic-2026) antes las pintaba todas encendidas, y «Adelantar» viene apagada
                w.setChecked(on)
                w._animate(on)
                d.enciende(on)
            elif hasattr(w, "setCurrentIndex"):
                w.setCurrentIndex(0)
                d.pon(w.currentData() or "")
            else:
                w.clear()
            w.blockSignals(False)
        self._log("Ajustes: opciones de «General» como de fábrica.")
        ux.toast(self.centralWidget(), "Todo como de fábrica.", "ok")

    def _open_path(self, path):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        try:
            Path(path).mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _check_update_now(self):
        """Soporte › «Buscar ahora»: busca aunque la automática esté apagada, y dice qué encontró."""
        if not self._check_update(manual=True):
            ux.toast(self.centralWidget(), "Ya estoy mirando si hay una versión nueva…", "ok")
            return
        ux.toast(self.centralWidget(), "Buscando una versión nueva de RawFlow…", "ok")

    def _menu_editor(self, on: bool):
        """⚙ › «Editar con RawFlow en vez de Imagen AI»: el mismo ajuste que «Editar con» en Configurar Imagen. Solo
        cambia quién hace el paso 4; los pasos, su orden y sus carpetas siguen igual."""
        if self.pipe is not None and self.pipe.isRunning():
            self._sync_menu()                      # mientras trabaja no se cambia (el interruptor vuelve a su sitio)
            return
        if (editor() == "rawflow") != on:
            self.settings.setValue("editor", "rawflow" if on else "imagen")
            self.settings.sync()
            self._log("Paso 4 (Imagen AI): " + ("lo hace RawFlow, sin Imagen AI." if on else "lo hace Imagen AI."))
            self.status.setText("Edita RawFlow: el paso de Imagen AI lo hace RawFlow, sin internet. Los demás pasos "
                                "siguen igual." if on else "Edita Imagen AI, como siempre.")
            ux.toast(self.centralWidget(), "Edita RawFlow: sin internet ni Imagen AI." if on else
                     "Edita Imagen AI, como siempre.", "ok")
        self._refresh_ready()
        try:
            self._update_summary()
        except Exception:  # noqa: BLE001
            pass
        self._sync_menu()

    def _menu_step(self, i: int, on: bool):
        if (i in self.steps_off) == on:            # el interruptor y lo guardado no coinciden: se cambia el paso
            self._toggle_step(i)
        self._sync_menu()

    def _off_names(self) -> list[str]:
        return [STEPS[k][0] for k in sorted(self.steps_off)]

    def _copy_report(self):
        from rawflow.problemas import copy_report
        n = copy_report(self)
        self._log("Reporte copiado: pégalo en el chat." if n else "⚠ No se pudo copiar el reporte.")
        ux.toast(self.centralWidget(), "Reporte copiado: pégalo en el chat." if n else
                 "No se pudo copiar el reporte.", "ok" if n else "error")
        if n:
            self.btn_copy_report.hecho()

    def _make_report(self):
        from rawflow.problemas import make_report
        p = make_report(self)
        self._log(f"Informe para soporte: «{p}»" if p else "⚠ No se pudo crear el informe para soporte.")
        if p:
            from rawflow import informe
            ux.toast(self.centralWidget(), f"Informe para soporte {informe.donde()}.", "ok")
            self.btn_report.hecho()

    def _sync_menu(self):
        """Interruptores = pasos guardados; resumen en el menú y aviso junto al engranaje si hay alguno apagado."""
        running = bool(self.pipe and self.pipe.isRunning())
        sin = set(self.steps_off)                       # (1-ene-2027, visto en un Mac sin Luminar) los que no se harán: apagados o imposibles aquí; decía «8 de 8»
        for i, (sw, n) in getattr(self, "menu_switches", {}).items():
            sw.blockSignals(True)
            sw.setChecked(i not in self.steps_off)
            sw._step(1.0 if i not in self.steps_off else 0.0)
            sw.blockSignals(False)
            gone = ((i == STEP_SEL and not getattr(self, "sel_engine", "x"))  # este equipo no puede (falta su motor)
                    or (i == STEP_LUM and core.SYSTEM == "Darwin" and not luminar_on()))   # Mac sin Luminar
            if gone:
                sin.add(i)
                sw.blockSignals(True)
                sw.setChecked(False)
                sw._step(0.0)
                sw.blockSignals(False)
            sw.setEnabled(not running and not gone)
            n.setText(STEPS[i][0] + ("  · no disponible aquí" if gone else
                                     "  · lo hace RawFlow" if i == STEP_IMG and editor() == "rawflow" else ""))
            self._fade_color(n, T.FAINT if i in self.steps_off or gone else T.TEXT)   # (4.81, mejora 26) suave
        est = getattr(self, "_lobby_est", None) or []
        vale = [est[i] if i < len(est) and i not in sin else 0 for i in range(len(STEPS))]
        noche, tope = sum(vale) or 1, max(vale)
        for i, tl in getattr(self, "menu_times", {}).items():      # (4.81, mejoras 24 y 25) icono y tiempo de cada paso
            off_i = i in sin
            self.menu_icons[i].enciende(not off_i, False)
            tl.pon(sum(vale[:i]) / noche, vale[i] / noche, self._short_time(vale[i]) if vale[i] >= 20 else "", 0 < vale[i] == tope)
            num_ = self.menu_nums[i]
            if num_.property("on") != (not off_i):
                num_.setProperty("on", not off_i)
                num_.style().unpolish(num_)
                num_.style().polish(num_)
        if hasattr(self, "menu_camino"):
            self.menu_camino.pon(sin)
        if hasattr(self, "editor_switch"):
            rf = editor() == "rawflow"
            self.editor_switch.blockSignals(True)
            self.editor_switch.setChecked(rf)
            self.editor_switch._step(1.0 if rf else 0.0)
            self.editor_switch.blockSignals(False)
            self.editor_switch.setEnabled(not running)
            self.editor_note.setText("RawFlow hace el paso 4: sin internet y sin pagar por foto." if rf else
                                     "Ahora edita Imagen AI: en la nube y cobra por foto. Encendido, lo hace RawFlow, gratis.")
            if hasattr(self, "editor_row"):
                self.editor_row.que = self.editor_note.text()
                self.editor_row.dibujo.enciende(rf)
        off = self._off_names()
        n_on = len(STEPS) - len(off)
        note = f"{n_on} pasos · sin {', '.join(off)}" if off else ""
        if hasattr(self, "steps_note"):
            fm = self.steps_note.fontMetrics()      # junto al ⚙: nunca ensancha la barra de arriba
            self.steps_note.setText(fm.elidedText(note, Qt.TextElideMode.ElideRight, 320))
            self.steps_note.setToolTip(note)
            if bool(off) != (self.steps_note.isVisibleTo(self) and not anim.leaving(self.steps_note)):
                # (14-dic-2026, «sigue puliendo») junto al ⚙: entra y se va con un fundido (antes, de golpe)
                anim.reveal(self.steps_note) if off else anim.conceal(self.steps_note)
        if hasattr(self, "menu_sum"):                   # (25-dic-2026) cuántos y cuánto ya lo dicen las cifras de arriba: aquí, solo qué falta
            txt = f"Sin {', '.join(off)}" if off else ""
            if txt and txt != self.menu_sum.text() and self.menu.isVisible():
                anim.fade_in(self.menu_sum, anim.ENTER_MS, start=0.25)   # (4.81, mejora 26) el aviso no salta
            self.menu_sum.setText(txt)
            self.menu_sum.setStyleSheet(f"color:{T.ACCENT}; font-weight:600;")
        if hasattr(self, "menu_badges") and not self.menu_search.text().strip():
            self._menu_badges()
        if hasattr(self, "steps_stat_on"):
            tot = getattr(self, "_lobby_total", 0.0)
            self.steps_stat_on.setText(f"{len(STEPS) - len(sin)} de {len(STEPS)}")
            self.steps_stat_time.setText(approx(tot) if tot else "—")
            self.steps_stat_editor.setText("RawFlow" if editor() == "rawflow" else "Imagen AI")
            if hasattr(self, "btn_steps_all"):
                hay = bool(off) and not running
                self.btn_steps_all.setEnabled(hay)
                if hay and self.btn_steps_all.isHidden() and not self.menu_search.text().strip():
                    self.btn_steps_all.show()
                    anim.fade_in(self.btn_steps_all, anim.ENTER_MS)
                elif not hay:
                    self.btn_steps_all.hide()

    def eventFilter(self, obj, ev):  # noqa: N802
        if obj in (getattr(self, "retry", None), getattr(self, "open_btn", None)) and ev.type() in (QEvent.Type.Show, QEvent.Type.Hide):
            QTimer.singleShot(0, self, self._sync_actions)
        if obj is getattr(self, "name_edit", None) and ev.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            if ev.type() == QEvent.Type.FocusOut:
                self._muro_calm(False)
            self.lobby_bar.setProperty("focus", ev.type() == QEvent.Type.FocusIn)
            self.lobby_bar.style().unpolish(self.lobby_bar)
            self.lobby_bar.style().polish(self.lobby_bar)
        return super().eventFilter(obj, ev)

    # ------------------------------------------------------------ 4.81: las 100 mejoras de interfaz (8-dic-2026)
    def _shortcuts(self):
        """(mejoras 30 y 82) Ctrl+, ajustes · Ctrl+N nuevo evento · Ctrl+O abrir carpeta · F1 recorrido · Ctrl+L
        registro · Ctrl+H historial (en el Mac, ⌘ en vez de Ctrl). Enter = Empezar, desde el nombre."""
        from PySide6.QtGui import QKeySequence, QShortcut
        self._sc = []
        for keys, fn in (("Ctrl+,", self._open_menu), ("Ctrl+N", self._new_event), ("Ctrl+O", self._open_folder_dialog),
                         ("F1", self._show_tour), ("Ctrl+L", self._show_log), ("Ctrl+H", self._show_history)):
            sc = QShortcut(QKeySequence(keys), self)
            sc.activated.connect(fn)
            self._sc.append(sc)

    def _busy(self) -> bool:
        return bool(self.pipe is not None and self.pipe.isRunning()) or bool(getattr(self, "_next_due", False))

    def _focus_name(self):
        """(mejora 4) El cursor ya está en el nombre, al final: se escribe sin pulsar antes. (31-dic-2026) Si ya habías escrito, se queda donde
        lo tengas: esto llega 0,4 s después de abrir y se lo llevaba al final."""
        try:
            if self.name_edit.isVisible() and self.name_edit.isEnabled() and not self._busy():
                escribe = self.name_edit.hasFocus() or self.name_edit.text().strip() != self.auto_name
                self.name_edit.setFocus(Qt.FocusReason.OtherFocusReason)
                if not escribe:
                    self.name_edit.end(False)
        except RuntimeError:
            pass

    def _maybe_news_or_tour(self):
        """(mejoras 90 y 99) Primera vez en este equipo: el recorrido de 3 pantallas. Tras actualizar: las novedades
        en 3 líneas (una sola vez por versión)."""
        if os.environ.get("RAWFLOW_SIN_APPS") == "1" or self._busy():
            return
        from rawflow import __version__
        s = self.settings
        seen = str(s.value("version_vista", "") or "")
        veteran = bool(seen) or len([k for k in s.allKeys() if k not in ("version_vista", "tour_visto")]) >= 6
        s.setValue("version_vista", __version__)
        if not veteran and not s.value("tour_visto", False, type=bool):
            s.setValue("tour_visto", True)
            self._show_tour()
            return
        if seen != __version__:
            groups = ux.news_since(seen, __version__, limit=10)
            if groups:
                self._show_news(groups, seen)

    def _show_news(self, groups, seen: str = "") -> None:
        """(21-dic-2026) Las novedades en su tarjeta, una por línea y por versión, hasta que pulses «Entendido» (antes,
        un aviso de 12 s con 400-700 letras seguidas que no se llegaba a leer). Una sola vez por versión."""
        import html
        from rawflow import __version__
        from rawflow.ux_dialogos import CardDialog
        many = len(groups) > 1
        parts = []
        for k, (v, items) in enumerate(groups):
            if many:                               # (con <br>, no párrafos: así QLabel mide bien su alto y no corta)
                parts.append(("<br>" if k else "") + f"<b style='color:{T.ACCENT}'>RawFlow {v}</b>")
            parts += [f"•&nbsp; {html.escape(t)}" for t in items]
        everything = ux.news_since(seen, __version__, limit=10 ** 6)
        total = sum(len(i) for _, i in everything)
        shown = sum(len(items) for _, items in groups)
        detail = (f"Desde la {seen}: {len(everything)} versiones nuevas." if seen and len(everything) > 1 else "") + \
                 (f" Y {total - shown} cosas más: están en el README." if total > shown else "")
        d = CardDialog(self, f"Lo nuevo de RawFlow {__version__}", "<br>".join(parts), "ok", "Entendido", None,
                       detail.strip())
        d.body.setTextFormat(Qt.TextFormat.RichText)
        d.body.setFixedWidth(560)
        self._news_dlg = d
        d.open()

    def _show_tour(self):
        from rawflow.ux_dialogos import TourDialog
        self._tour = TourDialog(self)
        self._tour.open()

    def _show_log(self):
        from rawflow.ux_dialogos import LogDialog
        self._logdlg = LogDialog(self, self.LOG)
        self._logdlg.open()

    def _show_history(self):
        from rawflow.ux_dialogos import HistoryDialog
        self._histdlg = HistoryDialog(self, ux.history_load(self.LOG))
        self._histdlg.open()



    def _new_event(self):
        """(mejoras 43 y 82) Todo listo para otro evento: fuera lo del anterior, el nombre con la fecha de hoy."""
        if self._busy():
            return
        self._hide_result()
        self.open_btn.hide()
        self.bad_btn.hide()
        self._nombre_limpio()
        self._update_summary()
        self._sync_actions()
        self._focus_name()

    def _new_project(self):
        """Botón «Proyecto nuevo» (al lado de Reintentar/Seguir). Se olvida el evento ofrecido —sin borrar nada— y
        queda todo listo para uno nuevo con tu nombre. Si era una carpeta arrastrada que parecía un evento, sus fotos
        originales quedan cargadas como fotos sueltas del proyecto nuevo (se COPIAN o mueven a la carpeta nueva
        como siempre; DNG y archivos de paso de la carpeta de origen no se usan)."""
        if self._busy():
            return
        drop = getattr(self, "_offered_drop", None)
        ev = drop or self._pending_ev() or self.last_event     # (el que arrastraste, no el que esperaba: mezclaba dos clientes)
        if ev is not None:
            self._remember_pending(Path(ev), None)
            self._pend_no.add(str(ev))             # (sus fotos, si las eliges ahora, son para otro evento)
            for d in (self._pend_cards, self._pend_found):
                for k in [k for k, v in d.items() if v[0] is not None and str(v[0]) == str(ev)]:
                    del d[k]
        self.pending_msg = ""
        self._retry_full = None
        self.retry.hide()
        self.new_btn.hide()
        self.last_event, self.failed_step, self._offered_drop = None, 0, None
        self._move_job, self._queue_undone = None, []
        if self._queued_keys:                      # (la memoria de uno que cancelaste en la cola no volvía a salir)
            self._queue_forget_keys()
        self._new_event()
        raws = event_raws(drop) if drop is not None else []
        if raws:
            self._add_dropped(raws)
            n = len(raws)
            self.status.setText(f"Proyecto nuevo con las {n} foto{'s' if n != 1 else ''} de «{drop.name}»: escribe el "
                                "nombre y pulsa Empezar. La carpeta de origen no se toca.")
            self._log(f"Proyecto nuevo con las {n} fotos de {drop} (en vez de seguirlo ahí)")
        else:
            self.status.setText("Listo para un proyecto nuevo: mete la memoria o arrastra las fotos.")
            if ev is not None:
                self._log(f"Proyecto nuevo: se deja «{ev}» como estaba (no se borra nada)")
        self._sync_actions()

    def _open_folder_dialog(self):
        if self._busy():
            return
        d = QFileDialog.getExistingDirectory(self, "Elegir una carpeta de fotos", str(Path.home()))
        if d:
            self._add_dropped([Path(d)])

    import re as _re
    DATE_RE = _re.compile(r"^\s*\d{1,2} [^\W\d_]+\.? \d{4}")
    del _re

    def _recent_names(self) -> list:
        v = self.settings.value("nombres_recientes", [])
        if isinstance(v, str):
            v = [v] if v else []
        return [str(x) for x in (v or []) if str(x).strip()]

    def _remember_name(self, text: str) -> None:
        """(mejora 5) Lo que va tras la fecha («Ana y Luis») se guarda para sugerirlo la próxima vez."""
        _, rest = self._split_kind(text)
        m = self.DATE_RE.match(rest)
        suffix = (rest[m.end():] if m else rest).strip(" -")
        if not suffix or suffix in (core.date_name(), self.auto_name):
            return
        lst = [suffix] + [x for x in self._recent_names() if x.lower() != suffix.lower()]
        self.settings.setValue("nombres_recientes", lst[:30])

    def _name_typed(self, text: str) -> None:
        self._muro_calm(True)                      # (mejora 10) el muro se calma mientras escribes
        self._calm_t.start()
        kind, rest = self._split_kind(text)
        m = self.DATE_RE.match(rest)
        if not m:
            return
        prefix = text[:len(text) - len(rest)] + m.group(0).strip() + " "
        self._name_model.setStringList([prefix + n for n in self._recent_names()])

    def _muro_calm(self, on: bool) -> None:
        f = getattr(getattr(self, "muro", None), "calm", None)
        if callable(f):
            try:
                f(bool(on))
            except Exception:  # noqa: BLE001
                pass

    _CAL_WD = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")
    _CAL_MES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")

    def _build_date_popup(self) -> None:
        """(9-dic-2026, propuesta 3 «Atajos primero») Encima del mes, tres botones para los casos de siempre:
        Ayer, Sábado y Domingo (los últimos antes de hoy). Hoy no lleva botón: ya sale elegido al abrir."""
        from PySide6.QtWidgets import QCalendarWidget
        pop = self._cal_pop = QFrame(self, objectName="calVentana" if T.NUEVA else "calPop")
        pop.setWindowFlags(Qt.WindowType.Popup)
        pop.setStyleSheet(f"""
            QFrame#calPop {{ background-color: {T.SURFACE_2}; border: 1px solid {T.BORDER_HI}; }}
            QPushButton#calQuick {{ background-color: {T.SURFACE}; border: 1px solid {T.BORDER_HI};
                border-radius: {T.R_BTN}px; }}
            QPushButton#calQuick:focus {{ border-color: {T.ACCENT}; }}
            QLabel#calQuickTop {{ color: {T.TEXT}; font-size: 13px; font-weight: 600; background: transparent; }}
            QLabel#calQuickSub {{ color: {T.MUTED}; font-size: 12px; background: transparent; }}
            QFrame#calSep {{ background-color: {T.BORDER}; border: none; }}
        """)
        if T.NUEVA:                                # (26-dic-2026) otra pieza negra, y el día elegido, un círculo blanco
            pop.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
            pop.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            pop.setStyleSheet(pop.styleSheet() + f"""
                QFrame#calPop {{ background-color: {T.BG}; border: none; border-radius: 30px; }}
                QPushButton#calQuick {{ background-color: {T.SURFACE_2}; border: none; border-radius: 18px; }}
                QLabel#calQuickTop {{ font-weight: 500; }}
                QFrame#calSep {{ background-color: transparent; }}
            """)
        caja = pop
        if T.NUEVA:                                # (31-dic-2026) a una ventana transparente Qt no le pinta el fondo de su hoja de estilo: los
            fuera = QVBoxLayout(pop)               # atajos y el mes salían sueltos sobre la foto. El fondo, en una pieza de dentro
            fuera.setContentsMargins(0, 0, 0, 0)
            caja = QFrame(objectName="calPop")
            fuera.addWidget(caja)
        lay = QVBoxLayout(caja)
        lay.setContentsMargins(*((18, 18, 18, 14) if T.NUEVA else (12, 12, 12, 4)))
        lay.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(6)
        self._cal_quick = []
        for title in ("Ayer", "Sábado", "Domingo"):
            b = QPushButton("", objectName="calQuick")
            b.setFixedHeight(48)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            bl = QVBoxLayout(b)
            bl.setContentsMargins(4, 5, 4, 5)
            bl.setSpacing(0)
            top = QLabel(title, objectName="calQuickTop")
            sub = QLabel("", objectName="calQuickSub")
            for lbl in (top, sub):
                lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                bl.addWidget(lbl)
            b.clicked.connect(lambda _=False, btn=b: self._date_chosen(btn._rf_date))
            row.addWidget(b, 1)
            self._cal_quick.append((b, title, sub))
        lay.addLayout(row)
        sep = QFrame(objectName="calSep")
        sep.setFixedHeight(1)
        lay.addWidget(sep)
        if T.NUEVA:
            from rawflow.isla_piezas import Mes
            cal = self._cal = Mes(pop)
        else:
            cal = self._cal = QCalendarWidget(pop)
        cal.setGridVisible(False)
        cal.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        cal.clicked.connect(self._date_chosen)
        cal.activated.connect(self._date_chosen)
        self._style_calendar(cal)
        lay.addWidget(cal)

    def _quick_dates(self, today: QDate) -> None:
        """Pone fecha y texto a Ayer / Sábado / Domingo: siempre los últimos ANTES de hoy (hoy domingo: «Domingo» es
        el de hace una semana). Si la fecha cae en otro mes, lleva el mes («sáb 28 nov»)."""
        back = {"Ayer": 1, "Sábado": (today.dayOfWeek() - 6) % 7 or 7, "Domingo": (today.dayOfWeek() - 7) % 7 or 7}
        for b, title, sub in self._cal_quick:
            d = today.addDays(-back[title])
            txt = f"{self._CAL_WD[d.dayOfWeek() - 1]} {d.day()}"
            if d.month() != today.month():
                txt += f" {self._CAL_MES[d.month() - 1]}"
            b._rf_date = d
            sub.setText(txt)
            b.setAccessibleName(f"{title}, {txt}")

    def _pick_date(self):
        """(mejora 80) La fecha del nombre, en un calendario (hasta hoy), con atajos Ayer / Sábado / Domingo."""
        if getattr(self, "_cal_pop", None) is None:
            self._build_date_popup()
        pop, cal = self._cal_pop, self._cal
        today = QDate.currentDate()
        self._quick_dates(today)
        cal.setMaximumDate(today)
        cal.setDateTextFormat(QDate(), QTextCharFormat())            # (los días de después de hoy, apagados)
        off = QTextCharFormat()
        off.setForeground(QColor(self.CAL_OFF))
        for k in range(1, 46):
            cal.setDateTextFormat(today.addDays(k), off)
        puesta = self._fecha_puesta()              # (31-dic-2026: se abría siempre en hoy, aunque el nombre dijera otro día)
        cal.setSelectedDate(QDate(puesta.year, puesta.month, puesta.day) if puesta else today)
        pop.adjustSize()
        g = self.date_btn.mapToGlobal(self.date_btn.rect().bottomLeft())
        scr = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        x = max(scr.left() + 8, min(g.x() - pop.width() // 2 + 20, scr.right() - pop.width() - 8))
        y = g.y() + 6 if g.y() + 6 + pop.height() <= scr.bottom() - 8 else \
            self.date_btn.mapToGlobal(self.date_btn.rect().topLeft()).y() - pop.height() - 6
        pop.move(x, max(scr.top() + 8, y))                          # (dentro de la pantalla, aunque la ventana no)
        pop.show()
        cal.setFocus()
        anim.fade_in_window(pop, anim.ENTER_MS)

    CAL_OFF = "#4C515D"        # días que no se pueden elegir (después de hoy) y los de otro mes

    def _style_calendar(self, cal) -> None:
        """(8-dic-2026) El calendario salía con el estilo de Windows: la fila de los días en blanco, sábados y domingos
        en rojo y los días de después de hoy igual que los demás. Ahora, oscuro como el resto de RawFlow."""
        fondo_ = T.BG if T.NUEVA else T.SURFACE_2
        cal.setStyleSheet(f"""
            QCalendarWidget {{ background-color: {fondo_}; border: none; }}
            QCalendarWidget QWidget#qt_calendar_navigationbar {{ background-color: {fondo_};
                border-bottom: 1px solid {T.BORDER if not T.NUEVA else 'transparent'}; padding: 4px; }}
            QCalendarWidget QToolButton {{ color: {T.TEXT}; background: transparent; border: none;
                border-radius: 6px; padding: 4px 8px; font-weight: 600; }}
            QCalendarWidget QToolButton:hover {{ background-color: {T.SURFACE_HOVER}; }}
            QCalendarWidget QToolButton:disabled {{ color: {self.CAL_OFF}; }}
            QCalendarWidget QToolButton#qt_calendar_prevmonth, QCalendarWidget QToolButton#qt_calendar_nextmonth {{
                min-width: 30px; min-height: 30px; padding: 0; border-radius: 15px; }}
            QCalendarWidget QToolButton::menu-indicator {{ image: none; width: 0; }}
            QCalendarWidget QSpinBox {{ color: {T.TEXT}; background-color: {T.SURFACE}; border: 1px solid {T.BORDER};
                border-radius: 6px; padding: 2px 6px; selection-background-color: {T.ACCENT};
                selection-color: {T.ACCENT_INK}; }}
            QCalendarWidget QAbstractItemView {{ color: {T.TEXT}; background-color: {fondo_};
                alternate-background-color: {fondo_}; selection-background-color: {T.ACCENT};
                selection-color: {T.ACCENT_INK}; outline: 0; border: none; font-size: 14px; }}
            QCalendarWidget QAbstractItemView:disabled {{ color: {self.CAL_OFF}; }}
            QCalendarWidget QMenu {{ background-color: {fondo_}; color: {T.TEXT}; border: 1px solid {T.BORDER_HI}; }}
            QCalendarWidget QMenu::item:selected {{ background-color: {T.SURFACE_HOVER}; }}
        """)
        if T.NUEVA:                                # (1-ene-2027) las flechas de Windows, negras sobre negro, no se veían
            from PySide6.QtWidgets import QToolButton
            from rawflow.ui.iconos import qta
            for cual, ic in (("qt_calendar_prevmonth", "ph.caret-left-bold"), ("qt_calendar_nextmonth", "ph.caret-right-bold")):
                b = cal.findChild(QToolButton, cual)
                if b is not None:
                    b.setIcon(qta.icon(ic, color=T.TEXT, color_disabled=self.CAL_OFF))
                    b.setIconSize(QSize(15, 15))
        head = QTextCharFormat()
        head.setForeground(QColor(T.MUTED))
        head.setBackground(QColor(fondo_))
        cal.setHeaderTextFormat(head)
        for d in (Qt.DayOfWeek.Saturday, Qt.DayOfWeek.Sunday):      # (sin rojo: un formato vacío deja el de todos)
            cal.setWeekdayTextFormat(d, QTextCharFormat())
        cal.setMinimumSize(340, 270)                                # (a 1080 salía de 275×160, con letra diminuta)

    def _date_chosen(self, qd):
        import datetime as _dt
        if getattr(self, "_cal_pop", None) is not None:
            self._cal_pop.hide()
        new = self._fecha_a_mano = core.date_name(_dt.date(qd.year(), qd.month(), qd.day()))
        kind, rest = self._split_kind(self.name_edit.text())
        m = self.DATE_RE.match(rest)
        rest2 = (new + rest[m.end():]) if m else (new + " " + rest.lstrip())
        if rest2.strip() == new:
            rest2 = new + " "
        self.name_edit.setText(f"{kind} - {rest2}" if kind else rest2)
        self.name_edit.setFocus()
        self.name_edit.end(False)

    # ------------------------------------------------------------ la fecha del nombre, de las fotos (31-dic-2026, nucleo/fecha.py)
    def _fecha_puesta(self):
        """El día que dice ahora el nombre (None si no lleva)."""
        from rawflow.nucleo import fecha
        m = self.DATE_RE.match(self._split_kind(self.name_edit.text())[1])
        return fecha.de_texto(m.group(0)) if m else None

    def _nombre_limpio(self) -> None:
        """El nombre, para otro evento: solo la fecha (la de hoy, hasta que haya fotos que digan otra)."""
        self.auto_name, self._fecha_a_mano = core.date_name(), ""
        self.name_edit.setPlaceholderText(self.auto_name)
        self.name_edit.setText(self.auto_name + " ")

    def _pon_fecha(self, files) -> None:
        """La fecha que pone RawFlow: el día del evento según las fotos o, si no lo dicen, hoy. La que elegiste tú, y lo que hayas
        escrito detrás, se quedan."""
        from rawflow.nucleo import fecha
        dia = None
        if files:
            clave = (core.date_name(), len(files), *((f.path, f.size, f.mtime) for f in (files[0], files[-1])))      # (otra memoria puede traer
            # los mismos nombres en la misma letra)
            if getattr(self, "_dia_fotos", (None, None))[0] != clave:
                tomas = [(core.camera(f), core.shot_time(f)) for f in files]
                self._dia_fotos = (clave, fecha.del_evento(tomas, fecha.lee(self.settings.value("relojes_camaras", ""))))
            dia = self._dia_fotos[1]
        nueva = core.date_name(dia)
        if nueva == self.auto_name:
            return
        antes, self.auto_name = self.auto_name, nueva
        self.name_edit.setPlaceholderText(nueva)
        texto = self.name_edit.text()
        kind, rest = self._split_kind(texto)
        m = self.DATE_RE.match(rest)
        if not m or m.group(0).strip() != antes or antes == self._fecha_a_mano:
            return
        cola_ = len(texto) - self.name_edit.cursorPosition()        # (si estás escribiendo los nombres, el cursor no se mueve)
        self.name_edit.setText((f"{kind} - " if kind else "") + nueva + (rest[m.end():] or " "))
        self.name_edit.setCursorPosition(max(0, len(self.name_edit.text()) - cola_))

    def _aprende_reloj(self, groups) -> None:
        """Empieza un evento y se sabe su día (lo elegiste tú, o lo dice otra cámara): el reloj que marca un día imposible queda
        apuntado, y la próxima vez esa cámara también da la fecha buena."""
        from rawflow.nucleo import fecha
        dia = self._fecha_puesta()
        if dia is None or len(groups) != 1:        # (dos eventos en la memoria: la fecha es de uno)
            return
        if core.date_name(dia) == self.auto_name != self._fecha_a_mano and getattr(self, "_dia_fotos", (None, None))[1] is None:
            return                                 # la de hoy, que nadie tocó: no dice nada
        tomas = [(core.camera(f), core.shot_time(f)) for f in groups[0]]
        antes = fecha.lee(self.settings.value("relojes_camaras", ""))
        ahora = fecha.aprende(tomas, dia, antes)
        if ahora == antes:
            return
        self.settings.setValue("relojes_camaras", fecha.escribe(ahora))
        self._dia_fotos = (None, None)
        for cam in ahora.keys() - antes.keys():
            suyo = fecha.dia_de([t for c, t in tomas if c == cam])
            self._log(f"    El reloj de la cámara «{cam}» va mal: marca {core.date_name(suyo) if suyo else 'un día imposible'} y el evento fue el "
                      f"{core.date_name(dia)}. La fecha del nombre ya sale corregida; conviene ponerla en hora.")

    def _fade_color(self, lbl, color: str) -> None:
        """(mejora 26) El color de un texto cambia con una transición corta (no de golpe)."""
        cur = getattr(lbl, "_rf_col", None)
        if cur == color:
            return
        lbl._rf_col = color
        mas = lbl.property("rf_extra") or ""            # (su letra, si no es la de siempre: la hoja nueva sustituye a la de antes)
        if cur is None or T.reduce_motion() or not lbl.isVisible():
            lbl.setStyleSheet(f"color:{color}; {mas}")
            return
        from PySide6.QtCore import QAbstractAnimation, QVariantAnimation
        a = QVariantAnimation(lbl, duration=anim.dur(180), startValue=QColor(cur), endValue=QColor(color))
        a.valueChanged.connect(lambda c, w=lbl: w.setStyleSheet(f"color:{QColor(c).name()}; {mas}"))
        a.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)

    @staticmethod
    def _short_time(sec: float) -> str:
        s = int(round(sec or 0))
        if s < 60:
            return f"{s} s"
        m = int(round(s / 60))
        if m < 60:
            return f"{m} min"
        h, mm = divmod(m, 60)
        return f"{h} h {mm:02d}"

    def _card_extras(self, key: str, files) -> None:
        """(mejoras 11, 13, 14, 15 y 18) La tarjeta dice sus días, sus cámaras, cuántas ya pasaron por RawFlow y
        cuánto tardará; y enseña 4 miniaturas (leídas en otro hilo, de lo que lleva dentro cada RAW)."""
        card = self.cards.get(key)
        if card is None or not files:
            return
        try:
            days, cams = ux.card_info(files)
            res = core.ScanResult(files)
            est = sum(self._apply_off(self.estimator.estimate(
                len(files), res.total_bytes, move_bytes=self._copy_bytes(files), disk_bytes=self._disk_bytes(files),
                review=self._review_expected()), len(files)))
            card.set_info(days, cams, ux.imported_count(self.LOG, files), approx(est))
        except Exception as e:  # noqa: BLE001
            self._log(f"    (datos de la tarjeta: {type(e).__name__}: {e})")
        if card.thumbs or getattr(card, "_thumbs_asked", False):
            return
        card._thumbs_asked = True
        n = len(files)
        picks = [files[int(i * (n - 1) / 3)] for i in range(4)] if n >= 4 else list(files)
        paths = [f.path for f in picks]

        def work():
            for pth in paths:
                img = ux.raw_thumb(pth, 160)
                if img is None:
                    continue
                try:
                    self.thumb_ready.emit(key, img)
                except RuntimeError:
                    return
        threading.Thread(target=work, daemon=True, name="miniaturas-memoria").start()

    @Slot(str, object)
    def _on_thumb(self, key: str, img) -> None:
        card = self.cards.get(key) or self.hidden.get(key)
        if card is not None:
            card.add_thumb(img)

    def _space_text(self, need: int, n: int = 0) -> None:
        """(mejoras 17 y 57) Antes de empezar: el disco de destino, en lima (sobra), ámbar (justo) o rojo (falta)."""
        lbl = getattr(self, "space_line", None)
        if lbl is None:
            return
        if not need or self._busy():
            anim.conceal(lbl)                      # (14-dic-2026) se encoge y se va: lo de alrededor no salta
            return
        probe = self._dest()
        while not probe.exists() and probe.parent != probe:
            probe = probe.parent
        try:
            du = shutil.disk_usage(probe)
        except OSError:
            lbl.pon(0, 0, 0, f"⚠ No encuentro el disco de destino ({self.base_dir}): conéctalo", T.DANGER)
            anim.reveal(lbl)
            return
        free = du.free
        uso = need * SPACE_FACTOR                  # (23-dic-2026) lo que ocupa el evento; el margen es colchón, no fotos:
        want = uso + SPACE_MARGIN                  # con 5 decía «ocupará ~10.6 GB · después, sitio para ~60 fotos más»
        drive = str(probe.anchor or probe).rstrip("\\/") or str(probe)
        falta = free < want
        col = T.ACCENT if free >= want * 1.5 else T.DANGER if falta else T.WARN
        # (25-dic-2026) a la vista, la barra y lo que queda libre; el resto de la cuenta, al pasar el ratón
        ayuda = f"El evento ocupará ~{core.human_size(want if falta else uso)}"
        if not falta:
            ayuda += space_after(free - want, uso, n)      # (20-dic-2026, nº 136)
        lbl.pon(du.total, free, uso, f"{drive}  ·  {core.human_size(free)} libres"
                + (f"  ·  faltan ~{core.human_size(want - free)}" if falta else ""), col, ayuda)
        if not lbl.isVisible() or anim.leaving(lbl):
            anim.reveal(lbl)

    @staticmethod
    def _drop_count(paths) -> str:
        """(mejora 9) Cuántas fotos RAW trae lo que se arrastra, mirado en 0,15 s como mucho («Más de N…» si no da)."""
        import time as _t
        exts = core.RAW_EXTENSIONS
        n, t0, more, stack = 0, _t.monotonic(), False, []
        for p in paths:
            try:
                if p.is_dir():
                    stack.append(str(p))
                elif p.suffix.lower() in exts:
                    n += 1
            except OSError:
                pass
        while stack:
            if _t.monotonic() - t0 > 0.15:
                more = True
                break
            d = stack.pop()
            try:
                with os.scandir(d) as it:
                    for e in it:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        elif os.path.splitext(e.name)[1].lower() in exts:
                            n += 1
            except OSError:
                pass
        if not n and not more:
            return ""
        return f"Más de {n:,} fotos RAW…" if more else f"{n:,} foto{'s' if n != 1 else ''} RAW"

    def _open_pres(self):
        ev = self.last_event
        if ev and (Path(ev) / PRES_DIR).is_dir():
            core.reveal_in_file_manager(Path(ev) / PRES_DIR)

    def _before_after(self):
        """(mejora 44) Antes (el DNG de DxO) y después (la foto final), con un deslizador."""
        from rawflow.ux_dialogos import BeforeAfterDialog, find_pair
        ev = self.last_event
        pair = find_pair(Path(ev), getattr(self, "_open_target", None)) if ev else None
        if not pair:
            ux.toast(self.centralWidget(), "No encontré una foto final con su DNG para comparar.", "warn")
            return
        self._badlg = BeforeAfterDialog(self, *pair)
        self._badlg.open()

    def _copy_path(self):
        t = getattr(self, "_open_target", None) or self.last_event
        if t:
            QApplication.clipboard().setText(str(t))
            ux.toast(self.centralWidget(), f"Ruta copiada: {ux.friendly_path(t)}", "ok")

    def _hide_result(self):
        self._result_msg = ""
        if hasattr(self, "result_strip"):
            self.result_strip.set_folder(None)
            anim.conceal(self.fichas)
            anim.conceal(self.after_row)           # (14-dic-2026) se encoge y se va, sin saltos
        self._open_target = None
        if hasattr(self, "open_btn") and self.open_btn.text() == "Fotos finales":
            self.open_btn.setText("Abrir carpeta")

    def _app_ic(self):
        ic = getattr(self, "_app_icon_c", None)
        if ic is None:
            ic = self._app_icon_c = app_icon()
        return ic

    def _ensure_tray(self):
        from PySide6.QtWidgets import QSystemTrayIcon
        tray = getattr(self, "_tray", None)
        if tray is None:
            tray = self._tray = QSystemTrayIcon(self._app_ic(), self)
            tray.setToolTip(APP_NAME)
            tray.messageClicked.connect(lambda: (self.showNormal(), self.raise_(), self.activateWindow()))
        return tray

    def _progress_start(self):
        """(mejoras 40, 97 y 98) El avance del evento en la barra de tareas (Windows) o el Dock (Mac) y en el icono de
        la bandeja / barra de menús, con un anillo que se llena."""
        try:
            self._tbp = ux.TaskbarProgress(self.runscreen)
            self._tbp.set(0.0)
        except Exception:  # noqa: BLE001
            self._tbp = None
        self._tray_k = -1
        if os.environ.get("RAWFLOW_SIN_APPS") == "1":
            return
        try:
            from PySide6.QtWidgets import QSystemTrayIcon
            if QSystemTrayIcon.isSystemTrayAvailable():
                t = self._ensure_tray()
                t.setIcon(ux.progress_icon(self._app_ic(), 0.0))
                t.show()
        except Exception:  # noqa: BLE001
            pass

    def _progress_tick(self, frac: float, left: float):
        tb = getattr(self, "_tbp", None)
        if tb is not None:
            tb.set(frac)
        t = getattr(self, "_tray", None)
        if t is not None and t.isVisible():
            k = int(max(0.0, min(1.0, frac)) * 100)
            if k != getattr(self, "_tray_k", -1):
                self._tray_k = k
                t.setIcon(ux.progress_icon(self._app_ic(), frac))
            t.setToolTip(f"{APP_NAME} · {getattr(self, '_run_name', '')} · {k} % · termina {end_phrase(left)}")

    def _progress_end(self, ok: bool):
        tb = getattr(self, "_tbp", None)
        if tb is not None:
            tb.set(1.0, ux.TaskbarProgress.NORMAL if ok else ux.TaskbarProgress.ERROR)
            QTimer.singleShot(6000, tb.close)
            self._tbp = None
        t = getattr(self, "_tray", None)
        if t is not None:
            t.setIcon(self._app_ic())
            t.setToolTip(APP_NAME)
            QTimer.singleShot(60_000, t.hide)

    def _vs_estimate(self) -> str:
        """(mejora 45) «7 min antes de lo previsto» / «5 min más de lo previsto» / «justo a tiempo»."""
        est, t0 = getattr(self, "_run_est", 0.0), getattr(self, "_run_t0", None)
        if not est or not t0:
            return ""
        d = est - (time.time() - t0)
        if abs(d) < max(60.0, 0.05 * est):
            return "justo a tiempo"
        return f"{self._short_time(abs(d))} {'antes' if d > 0 else 'más'} de lo previsto"

    def _record_history(self, ev: Path, err: str) -> None:
        """(mejoras 15 y 49) El evento al historial; si terminó bien, sus fotos a «ya copiadas»."""
        try:
            import datetime as _dt
            t0, had = getattr(self, "_run_t0", None), getattr(self, "_run_had", 0)
            n = 0
            if not err:
                try:
                    n = len(list(deliver_dir(ev, self.steps_off).glob("*.jp*g")))
                except OSError:
                    n = 0
                n -= had if n > had else 0             # (las de este pase: 150 recuperadas salían como «832 fotos» en 1 h)
                files = getattr(self, "_run_files", None)
                if files:
                    ux.imported_add(self.LOG, files)
            ux.history_add(self.LOG, {"fecha": _dt.datetime.now().isoformat(timespec="minutes"), "nombre": ev.name,
                                      "carpeta": str(ev), "fotos": n or self.run_n,
                                      "segundos": int(time.time() - t0) if t0 else None, "ok": not err,
                                      "error": err.splitlines()[0][:80] if err else "",
                                      **({"parcial": True} if had or getattr(self, "_run_start", 0) else {})})
        except Exception as e:  # noqa: BLE001
            self._log(f"    (historial: {type(e).__name__}: {e})")

    def _closing_soon(self, names: str):
        """(4.81, mejora 54) En la pantalla de proceso: «Cierro Chrome y Word en 6 s…», contando, con «No cerrar»."""
        from rawflow.pipeline import CLOSE_GRACE
        pipe = self.pipe
        lst = [n for n in names.split(", ") if n]
        txt = ", ".join(lst[:4]) + (f" y {len(lst) - 4} más" if len(lst) > 4 else "")

        def keep():
            if pipe is not None:
                pipe.keep_apps = True
            self._log(f"    «No cerrar»: {names} siguen abiertos en este evento.")
        host = self.runscreen if self.runscreen.isVisible() and not getattr(self.runscreen, "_se_va", False) else self.centralWidget()
        t = ux.toast(host, f"Cierro {txt} en {int(CLOSE_GRACE)} s para que RawFlow tenga el equipo libre.", "warn",
                     ms=int(CLOSE_GRACE * 1000) + 400, action=("No cerrar", keep), icon="ph.timer")
        if t is None:
            return
        end = time.monotonic() + CLOSE_GRACE

        def tick():
            try:
                left = max(0, int(round(end - time.monotonic())))
                t.lbl.setText(f"Cierro {txt} en {left} s para que RawFlow tenga el equipo libre." if left else
                              f"Cerrando {txt}…")
                if left:
                    QTimer.singleShot(250, tick)
            except RuntimeError:
                pass
        tick()

    def _final_thumb_icon(self):
        """(mejora 46) Una foto final del evento, para la notificación."""
        try:
            from PySide6.QtGui import QIcon, QPixmap
            from rawflow.ux_dialogos import load_scaled
            final = deliver_dir(Path(self.last_event), self.steps_off)
            js = sorted(q for q in final.glob("*.jp*g") if not q.name.startswith("."))
            img = load_scaled(js[0], 256) if js else None
            return QIcon(QPixmap.fromImage(img)) if img is not None else None
        except Exception:  # noqa: BLE001
            return None

    # ------------------------------------------------------------ apps necesarias
    def _imagen_key(self, fresh: bool = False) -> bool:
        """¿Hay clave API de Imagen? Se mira al abrir y al guardar «Configurar Imagen», no en cada repaso de 15 s
        (4-dic-2026: en el Mac cada consulta es un proceso del llavero, `security`, en el hilo de la ventana)."""
        if fresh or getattr(self, "_has_imagen_key", None) is None:
            from rawflow import imagen
            self._has_imagen_key = bool(imagen.get_api_key())
        return self._has_imagen_key

    def _missing_apps(self) -> list[str]:
        """Programas que faltan, en Mac y en Windows (un equipo con todo instalado se detecta solo)."""
        from rawflow import programas
        miss = programas.missing(api_key=self._imagen_key())
        if editor() == "rawflow":                     # (8-dic-2026) sin Imagen: edita RawFlow, solo hace falta Bridge
            miss = [m for m in miss if m not in ("Imagen AI", "Adobe Bridge")]
            if not programas.found().get("Adobe Bridge"):
                miss.append("Adobe Bridge")
        if not (self.dxo_path and core.is_pureraw(self.dxo_path)):
            miss = ["DxO PureRAW"] + [m for m in miss if m != "DxO PureRAW"]
        return miss

    @Slot()
    def _refresh_ready_idle(self):
        """Cada 15 s, sin evento en marcha: ¿se instaló o se quitó algún programa? (si cambia DxO, se toma el nuevo)"""
        if self.pipe is not None and self.pipe.isRunning():
            return
        from rawflow import programas
        d = programas.dxo()
        if d and not (self.dxo_path and core.is_pureraw(self.dxo_path) and os.path.exists(self.dxo_path)):
            self.dxo_path = d
        before = self.ready_chip.text()
        self._refresh_ready()
        if self.ready_chip.text() != before:
            self._refresh_ready_changed()

    def _refresh_ready_changed(self):
        """Algo cambió (p. ej. acabas de instalar DxO): se vuelve a mirar si ya se puede empezar."""
        try:
            self._update_summary()
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------ telemetrías de Windows (una vez por equipo)
    def offer_telemetry_off(self):
        """Si este Windows tiene las telemetrías activas, se pregunta UNA vez y se desactivan con el permiso de
        administrador (el aviso de Windows). La respuesta se recuerda: no vuelve a preguntar."""
        if core.SYSTEM != "Windows" or os.environ.get("RAWFLOW_SIN_APPS") == "1":
            return
        if self.settings.value("telemetria_preguntada", False, type=bool):
            return
        if self.pipe is not None and self.pipe.isRunning():
            QTimer.singleShot(60_000, self.offer_telemetry_off)       # con un evento en marcha, luego
            return
        from rawflow import winopt
        try:
            if winopt.disabled():
                self.settings.setValue("telemetria_preguntada", True)
                return
        except Exception:  # noqa: BLE001
            return
        from rawflow.ux_dialogos import ask
        yes = ask(self, "¿Desactivo las telemetrías de Windows?",
                  "Para que RawFlow vaya más fluido. Windows pedirá permiso de administrador una sola vez.",
                  yes="Desactivarlas", no="Ahora no",
                  detail="Quedan desactivadas para siempre (servicio de telemetría y tareas que recogen datos). "
                         "Se puede deshacer.")
        self.settings.setValue("telemetria_preguntada", True)
        if not yes:
            return
        ok = winopt.run_elevated()
        self._log("Telemetrías de Windows: " + ("desactivadas." if ok else "no se desactivaron (¿dijiste «No» en el "
                                                                         "aviso de Windows?)."))
        self.status.setText("✓  Telemetrías de Windows desactivadas en este equipo." if ok else
                            "No se desactivaron las telemetrías de Windows.")

    # ------------------------------------------------------------ actualizaciones
    def start_update_check(self):
        """Al abrir (y cada 6 horas): ¿hay una versión nueva publicada? Si la hay, aparece su botón arriba."""
        from rawflow import update
        if not update.enabled():
            return
        self.update_info = None
        self._upd_worker = None
        self._upd_timer = QTimer(self, interval=6 * 3600 * 1000, timeout=self._check_update)
        self._upd_timer.start()
        QTimer.singleShot(4000, self._check_update)

    def start_programs_check(self):
        """(20-dic-2026, «cada que arranque que verifique que no hay actualizaciones en los programas») Al abrir: ¿DxO,
        Imagen, Bridge, Retouch4me o Luminar tienen una actualización esperando, o se actualizaron desde la última
        vez? Solo mira archivos (no abre ningún programa) y lo dice en el registro y con un aviso."""
        from rawflow import actualizaciones
        if actualizaciones.enabled():
            QTimer.singleShot(5000, self, self._check_programs)

    def _check_programs(self):
        from rawflow import actualizaciones
        try:
            pend, hechas = actualizaciones.check(self.LOG.parent / "programas_versiones.json")
        except Exception:  # noqa: BLE001              # (mirar versiones nunca para la ventana)
            return
        for t in pend + hechas:
            self._log("⚠ " + t)
        if pend or hechas:
            ux.toast(self.centralWidget(), (pend + hechas)[0] + (f"  (+{len(pend + hechas) - 1} más en el registro)"
                                                                 if len(pend + hechas) > 1 else ""), "warn", ms=15000)
        else:
            self._log("Programas: sin actualizaciones pendientes ni cambios de versión.")
        # (20-dic-2026) …y que cada programa tenga su preajuste «CINEMA»: el que falte se crea aquí, no a medio evento
        if sys.platform == "win32" and os.environ.get("RAWFLOW_SIN_APPS") != "1":      # (31-dic-2026) el de exportar de Bridge: solo los lee al abrirse
            from rawflow import programas
            from rawflow.pasos import bridge_directo
            exe = programas.bridge()
            if exe:
                bridge_directo.prepara(exe)
        try:
            from rawflow import preajustes
            made, bad = preajustes.check(getattr(self, "dxo_path", "") or "")
        except Exception:  # noqa: BLE001
            return
        for t in made:
            self._log("✓ " + t + ".")
        for t in bad:
            self._log("⚠ Chequeo · " + t + ".")
        if bad:
            ux.toast(self.centralWidget(), "Chequeo · " + bad[0], "warn", ms=15000)
        elif not made:
            self._log("Chequeo: «CINEMA» está bien puesto en DxO, Retouch4me (con sus módulos) y Luminar.")

    def _check_update(self, manual: bool = False) -> bool:
        """Mira si hay versión nueva (en otro hilo). → False si ya se estaba mirando."""
        w = getattr(self, "_upd_worker", None)
        if w is not None and w.isRunning():
            return False
        self._upd_worker = UpdateWorker(self, manual=manual)
        self._upd_worker.found.connect(self._update_found)
        if manual:
            self._upd_worker.nothing.connect(self._update_nothing)
        self._upd_worker.start()
        return True

    def _update_nothing(self, no_net: bool):
        """(21-dic-2026) Al buscar a mano y no haber nada: decirlo (antes no se sabía si había terminado)."""
        from rawflow import __version__
        if no_net:
            ux.toast(self.centralWidget(), "No pude mirar si hay versión nueva: sin conexión con GitHub.", "error")
            self._log("Buscar versión nueva: sin conexión con GitHub.")
        else:
            ux.toast(self.centralWidget(), f"Tienes la última versión de RawFlow ({__version__}).", "ok")
            self._log(f"Buscar versión nueva: ya tienes la última ({__version__}).")

    def _update_found(self, info: dict):
        self.update_info = info
        self.btn_update.setText(f"Actualizar a {info['version']}")
        set_button_icon(self.btn_update, "ph.arrow-circle-up", T.ACCENT, 16)
        self.btn_update.setToolTip(f"Hay una versión nueva de RawFlow ({info['version']}). Se descarga, se instala y "
                                   "RawFlow se abre otra vez sola. Tus ajustes y tus eventos no se tocan.")
        if not self.btn_update.isVisible():
            self.btn_update.show()
            anim.fade_in(self.btn_update, 400)
        self._log(f"Hay una versión nueva de RawFlow: {info['version']}")
        from rawflow import update
        if update.enabled():                       # (21-dic-2026) con la búsqueda automática apagada (⚙ › General),
            self._auto_download(info)              # lo encontrado a mano se queda en el botón: no se baja sola

    # ---- actualización automática: se baja sola y se instala cuando RawFlow está quieto
    AUTO_WAIT = 30                             # s de aviso antes de instalar (cualquier actividad lo cancela)

    def _auto_download(self, info: dict):
        """Se baja en segundo plano, sin preguntar ni bloquear nada (los eventos siguen pudiendo empezar)."""
        done = getattr(self, "_upd_path", None)
        if done and done[0] == info["version"]:
            return
        w = getattr(self, "_upd_auto", None)
        try:
            if w is not None and w.isRunning():
                return
        except RuntimeError:
            pass
        w = self._upd_auto = UpdateWorker(self, info)
        w.ready.connect(lambda path, err, v=info["version"]: self._auto_ready(v, path, err))
        w.start()

    def _auto_ready(self, version: str, path: str, err: str):
        if err or not path:
            self._upd_now = False
            self.btn_update.setEnabled(True)
            self.btn_update.setText(f"Actualizar a {version}")
            self._log(f"⚠ Actualización automática: {err or 'no se pudo descargar'} (queda el botón para hacerlo a mano)")
            return
        self._upd_path = (version, path)
        self._log(f"Actualización {version} descargada: se instala sola cuando RawFlow esté libre.")
        if getattr(self, "_upd_now", False):       # la pediste con el botón mientras se bajaba
            self._upd_now = False
            self.btn_update.setEnabled(True)
            if not (self.pipe is not None and self.pipe.isRunning()):
                self._install_downloaded()
                return
        if getattr(self, "_upd_idle", None) is None:
            self._upd_idle = QTimer(self, interval=20_000, timeout=self._auto_tick)
            self._upd_idle.start()
        QTimer.singleShot(1500, self._auto_tick)

    def _idle_for_update(self) -> bool:
        """¿Se puede cerrar RawFlow para instalar? Sin evento, sin cuenta atrás, sin memorias ni carpetas puestas, sin
        ninguna ventana abierta encima y sin descargas a mano."""
        if self.pipe is not None and self.pipe.isRunning():
            return False
        if (self.countdown_left or self.cards or self._updating() or self._next_due or self._off_due
                or self._off_box is not None or self.backups):       # (se instalaba una versión nueva mientras el PC se apagaba)
            return False
        if getattr(self, "night_queue", None) or getattr(self, "_queue_on", False):
            return False                           # (21-dic-2026) con cola nocturna: sus memorias ya no se ven en la
                                                   # lista y parecía «libre»; al instalarse, la cola se perdía
        return QApplication.activeModalWidget() is None

    def _auto_tick(self):
        if not getattr(self, "_upd_path", None) or getattr(self, "_upd_count", 0):
            return
        if not self._idle_for_update():
            return
        self._upd_count = self.AUTO_WAIT
        self._upd_cd = QTimer(self, interval=1000, timeout=self._auto_count)
        self._upd_cd.start()
        self._auto_count(first=True)

    def _auto_count(self, first: bool = False):
        v = self._upd_path[0]
        if not self._idle_for_update():            # pusiste una memoria, empezó algo…: se espera a otro momento
            self._upd_cd.stop()
            self._upd_count = 0
            self.btn_update.setText(f"Actualizar a {v}")
            self._update_summary()
            return
        if not first:
            self._upd_count -= 1
        if self._upd_count <= 0:
            self._upd_cd.stop()
            self._install_downloaded()
            return
        self.btn_update.setText(f"Actualizar ya  ·  sola en {self._upd_count} s")
        self.status.setText(f"RawFlow {v} está lista: se instala sola en {self._upd_count} s y se abre otra vez "
                            "(tus ajustes y eventos no se tocan). Si pones una memoria, espera a que termines.")

    def _install_downloaded(self):
        v, path = self._upd_path
        from rawflow import update
        try:
            update.install(Path(path))
        except Exception as e:  # noqa: BLE001
            self._upd_count = 0
            self._upd_path = None                  # se vuelve a bajar en la próxima comprobación
            self.btn_update.setText(f"Actualizar a {v}")
            self.status.setText(f"No se pudo abrir el instalador: {e}")
            self._log(f"⚠ Actualización: no se pudo abrir el instalador: {e}")
            return
        self._log(f"Instalando RawFlow {v}: RawFlow se cierra y se abre actualizada.")
        self.status.setText("Instalando… RawFlow se abrirá sola en un momento.")
        QTimer.singleShot(600, self.close)

    def _update_now(self):
        info = getattr(self, "update_info", None)
        if not info:
            return
        if self.pipe is not None and self.pipe.isRunning():
            ux.toast(self.centralWidget(), "Hay un evento en marcha: actualiza cuando termine.", "warn")
            return
        done = getattr(self, "_upd_path", None)
        if done and done[0] == info["version"] and Path(done[1]).exists():   # ya bajada: se instala ahora
            if getattr(self, "_upd_count", 0):
                self._upd_cd.stop()
            self._install_downloaded()
            return
        w = getattr(self, "_upd_auto", None)
        try:
            bajando = w is not None and w.isRunning()
        except RuntimeError:
            bajando = False
        if bajando:                                # la automática ya la está bajando: se instala en cuanto acabe
            self._upd_now = True
            self.btn_update.setEnabled(False)
            self.btn_update.setText("Descargando… se instala al terminar")
            return
        mb = info["size"] / 1e6 if info.get("size") else 0
        from rawflow.ux_dialogos import ask
        news = ux.news_for(str(info["version"]))
        if not ask(self, f"¿Actualizar RawFlow a la versión {info['version']}?",
                   f"Se descarga{f' ({mb:.0f} MB)' if mb else ''}, se instala y RawFlow se abre otra vez. "
                   "Tus ajustes y tus eventos no se tocan.", yes="Actualizar", no="Ahora no",
                   detail=("Novedades: " + " ".join(news)) if news else ""):
            return
        self.btn_update.setEnabled(False)
        self.go.setEnabled(False)
        self.status.setText("Descargando la actualización…")
        self.progress.setIndeterminate(False)
        w = self._upd_dl = UpdateWorker(self, info)
        w.progress.connect(lambda f: (self.progress.setValue(f), self.btn_update.setText(f"Descargando… {int(f * 100)} %")))
        w.ready.connect(self._update_ready)
        w.start()

    def _update_ready(self, path: str, err: str):
        info = getattr(self, "update_info", None) or {}
        self._upd_dl = None                    # la descarga ya terminó (su hilo sigue vivo colgado de la ventana)
        if err or not path:
            self.btn_update.setEnabled(True)
            self.btn_update.setText(f"Actualizar a {info.get('version', '')}")
            self.status.setText(f"No se pudo actualizar: {err}")
            self._log(f"⚠ Actualización: {err}")
            self._update_summary()
            return
        if self.pipe is not None and self.pipe.isRunning():   # jamás instalar (y cerrar RawFlow) con un evento en marcha
            self.btn_update.setEnabled(True)
            self.btn_update.setText(f"Actualizar a {info.get('version', '')}")
            self._log("    Actualización descargada, pero hay un evento en marcha: se instala cuando la pidas otra vez.")
            return
        from rawflow import update
        try:
            update.install(Path(path))
        except Exception as e:  # noqa: BLE001
            self.btn_update.setEnabled(True)
            self.btn_update.setText(f"Actualizar a {info.get('version', '')}")
            self._update_summary()             # «Empezar» vuelve a estar disponible (se había apagado al descargar)
            self.status.setText(f"No se pudo abrir el instalador: {e}")
            self._log(f"⚠ Actualización: no se pudo abrir el instalador: {e}")
            return
        self._log(f"Instalando RawFlow {info.get('version', '')}: RawFlow se cierra y se abre actualizada.")
        self.status.setText("Instalando… RawFlow se abrirá sola en un momento.")
        QTimer.singleShot(600, self.close)

    def _config_imagen(self):
        """«Configurar Imagen»: clave API, perfil y tipo de fotografía."""
        if self.pipe is not None and self.pipe.isRunning():
            return
        from rawflow.imagen_dialog import ImagenDialog
        d = ImagenDialog(self.settings, self)
        d.exec()
        d.deleteLater()                                # (se quedaba una escondida por cada vez que se abría)
        self._imagen_key(fresh=True)
        self._refresh_ready()

    def _imagen_button(self):
        """El botón dice si hay clave: sin ella, el paso de Imagen (y con él Retouch4me y CineSlide) se omite.
        (4-dic-2026) También en el Mac: allí no salía y no se podía poner la clave, el perfil ni el tipo de foto."""
        key = self._imagen_key()
        pills = getattr(self, "pills", None)
        if pills and len(pills) > STEP_IMG:           # (8-dic-2026) la pastilla del paso 4 dice quién edita
            want = "RawFlow" if editor() == "rawflow" else STEPS[STEP_IMG][0]   # (corto: «Edita RawFlow» salía «Edit…»)
            if getattr(pills[STEP_IMG].title, "_full", None) != want:   # (text() es lo que se ve, quizá con «…»)
                pills[STEP_IMG].title.setText(want)
        if editor() == "rawflow":                     # (8-dic-2026) sin Imagen: edita RawFlow, solo hace falta Bridge
            if core.SYSTEM == "Darwin":
                from rawflow import programas
                ok = bool(programas.bridge())
            else:
                from rawflow import imagen_win
                ok = imagen_win.bridge_path() is not None
            self.btn_imagen.setText("Edita RawFlow" if ok else "Edita RawFlow · falta Bridge")
            set_button_icon(self.btn_imagen, "ph.check-circle" if ok else "ph.warning-circle", T.OK if ok else T.DANGER, 15)
            self.btn_imagen.setProperty("tone", "" if ok else "bad")
            self.btn_imagen.style().unpolish(self.btn_imagen)
            self.btn_imagen.style().polish(self.btn_imagen)
            self.btn_imagen.setToolTip("Edita RawFlow, sin Imagen: nivela la exposición de cada foto como Imagen, sin "
                                       "internet. Bridge exporta los JPEG.\nPulsa para volver a Imagen AI.")
            return
        if core.SYSTEM == "Darwin":
            from rawflow import programas
            app = bool(programas.imagen()) and bool(programas.bridge())
        else:
            from rawflow import imagen_win
            app = imagen_win.available() and imagen_win.bridge_path() is not None
        # (18-dic-2026, «dime aquí cuántas fotos puedo editar en Imagen AI y si tengo plan activo o de prueba») con su
        # app en Windows, el plan que anotó Imagen en su registro (imagen_win.plan): «plan de pago» o «prueba: 0 de 2.000»
        corto, larga, agotado = "", "", False
        if app and not key and core.SYSTEM == "Windows":
            try:
                corto, larga, agotado = imagen_win.plan_text(imagen_win.plan())
            except Exception:  # noqa: BLE001         # (leer el registro de Imagen nunca para la ventana)
                corto, larga, agotado = "", "", False
        self.btn_imagen.setText("Imagen AI · clave API" if key else
                                (f"Imagen AI · {corto}" if corto else "Imagen AI · con su app") if app
                                else "Imagen AI · falta")
        ok = bool(key or app) and not agotado
        set_button_icon(self.btn_imagen, "ph.check-circle" if ok else "ph.warning-circle", T.OK if ok else T.DANGER, 15)
        self.btn_imagen.setProperty("tone", "" if ok else "bad")
        self.btn_imagen.style().unpolish(self.btn_imagen)
        self.btn_imagen.style().polish(self.btn_imagen)
        self.btn_imagen.setToolTip(
            "Imagen AI con tu clave API. Pulsa para cambiar la clave, el perfil o el tipo de fotografía." if key else
            (larga + "\n" if larga else "") +
            "Imagen AI con su app (ImagenAI, con tu sesión iniciada) y Adobe Bridge: RawFlow las maneja por ti.\n"
            "Con una clave API iría sin abrir ventanas: pulsa para escribirla." if app else
            "Falta la app ImagenAI con Adobe Bridge, o una clave API: sin eso el evento se queda en los DNG.\n"
            "Pulsa para escribir tu clave.")

    def _refresh_ready(self):
        self._imagen_button()
        miss = self._missing_apps()
        was_ok = self.ready_chip.objectName() == "chipOk"
        if miss:
            self.ready_chip.setObjectName("chipWarn")
            self.ready_chip.setText("●  Falta: " + ", ".join(miss))
            anim.draw_check(self.ready_chip, None)
        else:
            self.ready_chip.setObjectName("chipOk")
            # (20-dic-2026, MEJORAS-400 nº 50) al pasar a verde, una palomita que se dibuja en el sitio del punto
            self.ready_chip.setText("●  Todo listo" if not T.decorative() else "    Todo listo")
            if T.decorative():
                anim.draw_check(self.ready_chip, T.OK, animate=not was_ok)
        self.ready_chip.setToolTip("DxO · Imagen · Bridge · Retouch4me · CineSlide" + (" — falta: " + ", ".join(miss)
                                   if miss else " listos") + (f"\n{self.dxo_path}" if self.dxo_path else ""))
        self.ready_chip.style().unpolish(self.ready_chip)
        self.ready_chip.style().polish(self.ready_chip)

    # ------------------------------------------------------------ memorias
    def _drives_changed(self, drives: list):
        if self._cerrada:                          # (la ventana ya se cierra: no se empieza nada)
            return
        if self.pipe and self.pipe.isRunning():
            return                      # mientras se mueven fotos no tocamos las tarjetas
        now = {d.key: d for d in drives}

        def fuera(key: str, vol: str) -> bool:
            """¿La quitaron? (23-dic-2026: también si en su letra hay ya otra. Con la tarjeta cambiada durante un evento, al
            acabar seguía en pantalla la lista de la anterior; y en un mismo lector, la segunda de la cola no salía)"""
            return key not in now or bool(vol and now[key].vol and now[key].vol != vol)
        for key in list(self.cards):
            if key not in self.dropped and fuera(key, self.cards[key].drive.vol):     # (lo arrastrado no es una memoria)
                self._remove_drive(key)
        for key in list(self.hidden):                          # aún revisándose (sin RAW vistos) y ya la quitaron
            if fuera(key, self.hidden[key].drive.vol):
                self._forget_hidden(key)
        self.no_raw = {k: v for k, v in self.no_raw.items() if not fuera(k, v)}     # si vuelve, se revisa otra vez
        for key, d in now.items():
            if (key not in self.cards and key not in self.hidden and key not in self.no_raw
                    and not {key, d.vol} & self._queued_keys):                       # (ya está en la cola nocturna)
                self._add_drive(d)
        n = len(self.cards)
        self.drive_count.setText(f"{n} detectada{'s' if n != 1 else ''}" if n else "")
        if n:
            self.showing_result = False
        self._update_summary()

    def _clear_result(self):
        """Llega otra memoria o carpeta: lo del evento anterior (pasos en verde con lo comprobado, barra llena, el
        detalle de sus carpetas) se va, para que no parezca del evento nuevo."""
        if not getattr(self, "_result_shown", False):
            return
        self._result_shown = False
        self._hide_result()                        # (4.81) el mosaico y los botones del evento anterior se van
        for p in self.pills:
            p.set_note("", "")
            p.set("wait")
        self.progress.setValue(0.0, animate=False)
        self.detail.setText("")

    def _add_drive(self, d: core.Drive):
        card = DriveCard(d)
        card.toggled.connect(lambda *_: self._update_summary())
        if d.key in self.dropped:                  # carpeta o fotos arrastradas: se enseñan ya (las pusiste tú)
            self._show_card(d.key, card)
        else:
            # 26-nov-2026, el usuario: «debe detectar SOLO memorias que tengan imágenes RAW». La memoria se revisa
            # escondida y su tarjeta sale (con su animación) al encontrar el primer RAW; sin ninguno, ni aparece.
            self.hidden[d.key] = card
        self._scan(d.key)

    def _scan(self, key: str) -> None:
        if self._cerrada:                          # (24-dic-2026) un aviso del vigilante que llegó tarde: esa lectura nadie la esperaba
            return
        w = ScanWorker(key, self, paths=self.dropped.get(key), bases=self._event_bases(), skip=self._pend_no)
        w.progress.connect(self._scan_progress)
        w.counted.connect(self._scan_counted)
        w.finished_scan.connect(self._scan_done)
        w.finished.connect(w.deleteLater)
        self.scanners[key] = w
        w.start()

    def _event_bases(self) -> list:
        """Dónde puede haber eventos a medias: donde se crean, donde esté cualquiera de los que se pararon y (28-dic-2026) el Escritorio,
        donde se creaban hasta la 5.46."""
        out = [str(self.base_dir)]
        if os.environ.get("RAWFLOW_SIN_APPS") != "1" and core.desktop_dir() not in out:       # (en las pruebas, nunca el de verdad)
            out.append(core.desktop_dir())
        for ev in (self.last_event, *(p for p, _ in pending_list(self.settings))):
            if ev and str(Path(ev).parent) not in out:
                out.append(str(Path(ev).parent))
        return out

    def _rescan_used(self, ev: Path) -> None:
        """(23-dic-2026) Acabó o se paró un evento y su memoria sigue puesta (el paso 1 se cortó: disco lleno, «Cancelar»;
        o no se pudo expulsar): se mira otra vez. Su tarjeta seguía con las fotos de antes, y «Empezar · 30 fotos»
        empezaba OTRO evento con las 18 que quedaban en ella."""
        job = getattr(self, "_move_job", None)
        if self._busy():
            return
        suyas, self._run_keys = set(self._run_keys), set()     # (también si traía varios eventos: `job` es del primero)
        for key in [k for k in self.cards if k not in self.dropped and k not in self.scanners]:
            vol = self.cards[key].drive.vol              # (la de otra boda, ya puesta en ese lector, no es la que acaba de terminar)
            if key in suyas or (job and job[0] == ev and any(f.path.startswith(key) and (not vol or not f.vol or f.vol == vol)
                                                             for f in job[1])):
                self.results.pop(key, None)
                self._used.add(key)
                self._scan(key)
        self._update_summary()

    def _show_card(self, key: str, card) -> None:
        self._clear_result()
        self.cards[key] = card
        self.cards_lay.insertWidget(0, card)       # (4.81, mejora 20) la recién llegada, arriba
        card._born = card._now()                   # las ondas de «¡encontré una!» empiezan al aparecer
        anim.slide_in(card)                        # la tarjeta entra deslizándose y aparece
        n = len(self.cards)
        self.drive_count.setText(f"{n} detectada{'s' if n != 1 else ''}")
        self.showing_result = False
        self._update_summary()

    def _reveal(self, key: str) -> None:
        """La memoria tiene RAW: su tarjeta aparece."""
        card = self.hidden.pop(key, None)
        if card is not None:
            self._show_card(key, card)

    def _forget_hidden(self, key: str, no_raw: bool = False) -> None:
        """Memoria sin RAW (o quitada mientras se revisaba): no se enseña ni cuenta para nada."""
        card = self.hidden.pop(key, None)
        if card is not None:
            card.deleteLater()
        if no_raw:
            self.no_raw[key] = card.drive.vol if card is not None else ""
        else:
            w = self.scanners.pop(key, None)
            if w:
                w.stop()

    def _remove_drive(self, key: str):
        self._left_cards.discard(key)
        self._used.discard(key)                      # (23-dic-2026, revisión) la siguiente en ese lector salía SIN ELEGIR, y la boda se
        self.results.pop(key, None)                  # hacía sola con la otra cámara; o no empezaba («Autoejecutar» la daba por hecha)
        self.autorun_keys = tuple(k for k in self.autorun_keys if k != key)
        if key in self.cards and self.countdown_left:
            self.autorun_keys = ()                       # (no llegó a empezar: la que pongas después en ese lector, sí)
            self._stop_countdown()
        w = self.scanners.pop(key, None)
        if w:
            w.stop()
        self.dropped.pop(key, None)
        self._unread.pop(key, None)
        card = self.cards.pop(key)
        card.setEnabled(False)                       # ya no cuenta: sale encogiéndose y se quita al terminar
        self._leaving = getattr(self, "_leaving", 0) + 1

        def gone(c=card):
            c.setParent(None)
            c.deleteLater()
            self._leaving = max(0, getattr(self, "_leaving", 1) - 1)
            if not self.cards and not self._leaving and self.drive_head.isVisible():
                self._left_mode("cards")             # ya salió la última: ahora sí, «Conecta una memoria»
        anim.slide_out(card, gone)
        self.results.pop(key, None)

    def _stale(self, key) -> bool:
        """¿Aviso de una revisión VIEJA? (memoria quitada y vuelta a poner mientras se revisaba: la revisión anterior,
        ya parada, aún mandaba sus avisos y podía dar la memoria por «sin RAW» o quitar de la lista la nueva).
        Revisión 26-nov-2026."""
        w = self.sender()
        return isinstance(w, ScanWorker) and self.scanners.get(key) is not w

    def _scan_progress(self, key, visited, found):
        if self._stale(key):
            return
        if key in self.hidden and found > 0:
            self._reveal(key)
        if key in self.cards:
            self.cards[key].set_scanning(visited, found)

    def _scan_counted(self, key, files):
        """Ya se sabe cuántas fotos trae: la tarjeta lo enseña (con su animación) sin esperar a lo de los eventos."""
        if self._stale(key):
            return
        raiz = lambda d: d in (key, *(self.dropped.get(key) or ()))      # noqa: E731
        malas = [d for d in getattr(self.scanners.get(key), "unread", ()) if files or raiz(d) or "dcim" in d.lower()]
        if malas and malas != self._unread.get(key):
            self._log(f"    ⚠ {key}: no pude leer " + ", ".join(malas[:5]) + ("…" if len(malas) > 5 else ""))
        self._unread[key] = malas
        if key in self.hidden:
            if not files and not malas:            # ni un RAW: esta memoria no es de fotos, no aparece
                self._forget_hidden(key, no_raw=True)
                return
            self._reveal(key)
        if key in self.cards:
            self.cards[key].set_unread(self._unread_names(malas))
        if key in self.cards and key not in self.results:
            res = core.ScanResult(files)
            self.cards[key].set_done(len(files), res.total_bytes, [f for f, _ in res.by_format().most_common()])

    @staticmethod
    def _unread_names(folders) -> str:
        """«101MSDCF», «101MSDCF y 102MSDCF», «101MSDCF y 3 carpetas más» (la memoria entera, por su letra)."""
        n = [Path(d).name or str(d).rstrip("\\/") for d in folders]
        return "" if not n else n[0] if len(n) == 1 else f"{n[0]} y {n[1]}" if len(n) == 2 else f"{n[0]} y {len(n) - 1} carpetas más"

    def _unread_ok(self, keys) -> bool:
        """(23-dic-2026) Alguna carpeta de esas memorias no se dejó leer: ahí puede haber fotos que no entrarían. Se saltaba
        sin decirlo, y la memoria se expulsaba con ellas dentro. ¿Seguir igual?"""
        malas = [d for k in keys for d in self._unread.get(k, ())]
        if not malas:
            return True
        self._stop_countdown()
        from rawflow.ux_dialogos import ask
        return ask(self, "No pude leer toda la memoria", f"No se deja leer: {self._unread_names(malas)}.\nPuede tener más "
                   "fotos, y no entrarían en el evento.", yes="Empezar sin ellas", no="No empezar", kind="warn",
                   detail="Saca la memoria y vuelve a ponerla, o prueba con otro lector o puerto USB. Si sigues, RawFlow no "
                          "la expulsa: revisa esa carpeta antes de borrar la memoria.")

    def _scan_done(self, key, files):
        if self._stale(key):
            return
        if key in self.hidden:                     # (si no llegó «counted»; ANTES de quitarla de la lista: si no,
            self._scan_counted(key, files)         # _stale la tomaría por una revisión vieja)
        self._pend_found[key] = getattr(self.scanners.pop(key, None), "pend", (None, 0))
        if key not in self.cards:
            return
        if key in self._used and not files and not self._unread.get(key):      # (_rescan_used) la memoria del evento quedó
            self._used.discard(key)                                            # vacía: su tarjeta sobra
            self.no_raw[key] = self.cards[key].drive.vol
            self._remove_drive(key)
            self.showing_result = getattr(self, "_result_shown", False)
            self.drive_count.setText(f"{len(self.cards)} detectada{'s' if len(self.cards) != 1 else ''}" if self.cards else "")
            self._update_summary()
            return
        self.results[key] = files
        # (23-dic-2026) lo que quedó en la memoria del evento que acaba de terminar (una que no se deja leer, o las que
        # disparaste después) no se mezcla con la siguiente: salían en el mismo evento la boda y los XV
        # (también la del evento a medias: con otra memoria puesta, «Parar» no paraba, volvía a empezarlo solo una y otra vez)
        (self._left_cards.add if key in self._used else self._left_cards.discard)(key)
        self._used.discard(key)
        if any(self.results.get(k) for k in self.cards if k not in self._left_cards and k not in self._used):
            for k in self._left_cards & set(self.cards):
                self.cards[k].set_selected(False)
        if self.night_queue and key not in self.dropped and self._queue_left_here(files):
            self.cards[key].set_selected(False)    # (la quitaste con ✕: vuelve sin elegir; «Empezar cola» la hacía igual)
        res = core.ScanResult(files)
        self.cards[key].set_done(len(files), res.total_bytes, [f for f, _ in res.by_format().most_common()])
        self._card_extras(key, files)              # (4.81, mejoras 11, 13, 14, 15 y 18)
        self._mark_pending([key])
        self._update_summary()

    def _mark_pending(self, keys) -> None:
        """(23-dic-2026) ¿Alguna de estas memorias trae las fotos que le faltan al evento que se cortó copiando? Con
        «Autoejecutar» empezaba OTRO evento con ellas, y a mano, el botón grande también. Ahora «Empezar» sigue ese."""
        ev, suyas = self.last_event, {}            # {su foto: ¿falta?} (las copiadas que aún no se quitaron también son
        if self.failed_step == 0 and ev and (Path(ev) / core.MOVE_JOB).is_file() and not self._busy():      # suyas)
            job, ya = core.move_job_left(ev), core.EventPhotos(ev)
            suyas = {os.path.normcase(f.path): not ya(f) for f in job[0]} if job else {}
        for k in keys:
            aqui = [suyas[p] for p in (os.path.normcase(f.path) for f in self.results.get(k, ())) if p in suyas]
            self._pend_cards[k] = ((ev, sum(aqui) or len(aqui)) if aqui else      # …o de otro que se paró antes que ese
                                   getattr(self, "_pend_found", {}).get(k, (None, 0)))

    def _pending_ev(self) -> Path | None:
        """El evento cortado a mitad de la copia del que son las memorias elegidas (None: de ninguno). Si hay de dos, primero el
        último que se paró."""
        evs = []
        for k, c in self.cards.items():
            ev, n = self._pend_cards.get(k, (None, 0))
            if c.selected and ev and n and ev not in evs and (Path(ev) / core.MOVE_JOB).is_file():
                evs.append(ev)
        return None if not evs else self.last_event if self.last_event in evs else evs[0]

    def _pending_n(self) -> int:
        """Cuántas fotos de las que le faltan al evento a medias están en las memorias elegidas (0: no es la suya)."""
        ev = self._pending_ev()
        return 0 if ev is None else sum(self._pend_cards[k][1] for k, c in self.cards.items()
                                        if c.selected and self._pend_cards.get(k, (None, 0))[0] == ev)

    def _pending_here(self) -> str:
        """Qué decir si está puesta la memoria del evento a medias («» si no lo está)."""
        n = self._pending_n()
        return ("" if not n else ("Aquí está la foto que le falta" if n == 1 else f"Aquí están las {n:,} fotos que le faltan")
                + f" a «{Path(self._pending_ev()).name}». Para hacer otro evento con ellas, «Proyecto nuevo».")

    def _follow(self, ev: Path) -> None:
        """«Seguir el evento»: el de las memorias elegidas, aunque después se parara (o acabara) otro."""
        suyas = {k for k, v in self._pend_cards.items() if v[0] == ev}
        self.autorun_keys = tuple(k for k in self.autorun_keys if k in suyas)     # (si hay otra puesta, le toca después)
        self.last_event, self.failed_step, self._retry_full = Path(ev), 0, None
        self.retry.setText(f"Reintentar «{Path(ev).name}» desde el paso 1")        # (por si preguntas algo y no empieza)
        self._retry()

    # ------------------------------------------------------------ ¿uno o varios eventos? (botón «2 eventos»)
    @staticmethod
    def _people(before, after):
        """La gente que se repite entre dos tramos, ya medida al analizar la memoria (nunca se mide aquí: la ventana
        no espera). None si no se midió o no hay caras claras."""
        try:
            from rawflow import seleccion_win
            return seleccion_win.people_cached(before, after)
        except Exception:  # noqa: BLE001
            return None

    def _events_toggled(self, on: bool):
        self.multi_event = bool(on)
        self._groups_key = None
        self._update_summary()

    # ------------------------------------------------------------ resumen
    def _selected_files(self) -> list[core.RawFile]:
        out: list[core.RawFile] = []
        for key, card in self.cards.items():
            if card.selected:
                out += self.results.get(key, [])
        out.sort(key=lambda f: f.mtime)
        return out

    def _update_summary(self):
        files = self._selected_files()
        res = core.ScanResult(files)
        scanning = any(self.cards[k].selected for k in self.scanners if k in self.cards)
        self._lobby_total = 0.0                    # (lo pone abajo el resumen de UN evento; si no, el menú no da hora)
        self.st_count.set_number(len(files), lambda v: f"{int(round(v)):,}")
        self.st_size.set_number(res.total_bytes if files else 0, lambda v: core.human_size(int(v)) if v >= 1 else "—")
        a, b = self._shot_dates(files)             # el día de las TOMAS (EXIF), no el del archivo
        fmt = lambda d: QLocale().toString(QDate(d.year, d.month, d.day), "dd MMM")  # noqa: E731
        days = (fmt(a) if a == b else f"{fmt(a)} – {fmt(b)}") if a else "—"
        if days != self.st_days.value.text():
            self.st_days.value.setText(days)
            anim.fade_in(self.st_days.value, 240, start=0.2)     # como los demás números: no cambia de golpe
        fmts = res.by_format().most_common()
        if fmts != getattr(self, "_fmts", None):           # solo si cambian: rehacerlas siempre las hacía parpadear
            self._fmts = fmts
            while self.fmt_row.count() > 1:
                it = self.fmt_row.takeAt(0)
                if it.widget():
                    it.widget().hide()                     # fuera ya: no se queda pintada hasta que Qt la borre
                    it.widget().deleteLater()
            for k, (ext, n) in enumerate(fmts):
                chip = label(f"{ext}  {n:,}", "formatChip")
                self.fmt_row.insertWidget(self.fmt_row.count() - 1, chip)
                chip.show()
                anim.fade_in(chip, 260, delay=40 * k)      # entran una tras otra

        if self.pipe and self.pipe.isRunning():
            return
        if not scanning:                           # (aquí y no antes: con un evento en marcha, al pasar la medianoche cambiaba el nombre y,
            self._pon_fecha(files)                 # al acabar, el tipo y los novios se quedaban puestos para la memoria siguiente)
        if scanning:
            self.status.setText("Analizando memorias…")        # (24-dic-2026: la luz que lo acompaña recorre «Empezar»; la rayita de
        self.progress.setIndeterminate(False)                  # antes salía suelta, por fuera del panel)
        self.go.espera("leyendo" if scanning else "" if self.cards or getattr(self, "night_queue", None) else "memoria")
        if not scanning:
            if not self.cards:
                # (23-dic-2026) sin memorias puestas, lo que acaba de pasar («✓ Listo: … 682 fotos finales», «Se detuvo
                # en…») se queda a la vista: se borraba en el mismo instante en que salía
                # (24-dic-2026: en Modo selección, nada: «las malas van a «Descartadas»» ya lo dice el subtítulo, justo encima)
                self.status.setText(getattr(self, "pending_msg", "") or ("" if self.sel_mode() else getattr(self, "_result_msg", "")))
            elif not files:
                self.status.setText("No hay fotos RAW en las memorias seleccionadas.")
            else:
                groups = self._event_groups(files) if not scanning else []
                if len(groups) > 1:
                    fmt_d = lambda f: core.date_name(core.dt.date.fromtimestamp(core.shot_time(f)))  # noqa: E731
                    self.status.setText(
                        f"{len(groups)} eventos → {len(groups)} carpetas:  " + "  ·  ".join(
                            f"Evento {i}: {fmt_d(g[0])}, {len(g):,} fotos" for i, g in enumerate(groups, 1)))
                    self.status.setToolTip("La memoria trae varios eventos (hay horas sin fotos entre ellos): cada "
                                           "uno va a su carpeta y se hacen uno detrás de otro.")
                else:
                    tot = sum(self._apply_off(self.estimator.estimate(
                        len(files), res.total_bytes, move_bytes=self._copy_bytes(files), disk_bytes=self._disk_bytes(files),
                        review=self._review_expected()), len(files)))
                    self._lobby_total = tot
                    self._lobby_est = self._apply_off(self.estimator.estimate(
                        len(files), res.total_bytes, move_bytes=self._copy_bytes(files), disk_bytes=self._disk_bytes(files),
                        review=self._review_expected()), len(files))
                    src = (" + ".join(c.drive.label or c.drive.mountpoint for c in self.cards.values() if c.selected)
                           if len(self.cards) <= 2 else f"{len(self.cards)} memorias")
                    self.status.setText(("" if len(self.cards) > 1 else f"{src}  ·  ") + f"{core.human_size(res.total_bytes)}  ·  "
                                        f"{approx_range(tot, self.estimator.confidence_n(effective_off(self.steps_off), editor() == 'rawflow'))}")   # (nº 115)
                    self.status.setToolTip(f"{src}  ·  {len(files):,} fotos")
                if self._pending_here():           # (recién parado, por qué: el botón ya dice «Seguir el evento»)
                    self.status.setText(getattr(self, "_result_shown", False) and getattr(self, "_result_msg", "")
                                        or self._pending_here())
                elif any(self._unread.get(k) for k, c in self.cards.items() if c.selected):
                    malas = [d for k, c in self.cards.items() if c.selected for d in self._unread.get(k, ())]
                    self.status.setText(f"⚠ No pude leer {self._unread_names(malas)}: puede tener más fotos. Saca la memoria y "
                                        "vuelve a ponerla, o prueba con otro lector.")
                elif not getattr(self, "night_queue", None) and self._queue_left_here(files):
                    self.status.setText(f"Estas fotos eran de «{self._queue_left_here(files)}», en la cola. «Empezar» hace un "
                                        "evento nuevo con ellas.")
        if hasattr(self, "btn_events"):
            if not self.cards and self.btn_events.isChecked():   # sin memorias: la próxima empieza como UN evento
                self.btn_events.blockSignals(True)
                self.btn_events.setChecked(False)
                self.btn_events.blockSignals(False)
                self.multi_event = False
            show = bool(files) and not scanning and not (self.pipe and self.pipe.isRunning())
            if show:
                self._event_groups(files)
                self._paint_events_button()
            anim.reveal(self.btn_events) if show else anim.conceal(self.btn_events)   # (14-dic-2026: sin saltos)
        updating = self._updating()
        queue = getattr(self, "night_queue", [])
        self.go.setEnabled((bool(files) or bool(queue)) and not scanning and not updating)
        qb = getattr(self, "queue_btn", None)      # (21-dic-2026, mejora 9) «Añadir a la cola»
        if qb is not None:
            want = (bool(files) and not scanning and not updating and not self._cull_wanted()
                    and not self.sel_mode() and not getattr(self, "_queue_on", False))
            if want != qb.isVisibleTo(self):
                anim.reveal(qb) if want else anim.conceal(qb)
        en = self.go.isEnabled()                   # (4.81, mejora 3) al quedar listo, un brillo cruza Empezar
        if en and not getattr(self, "_go_was", False):
            # (14-dic-2026) atado al botón: si Empezar ya no existe, no se dispara (antes «RippleButton already deleted»)
            QTimer.singleShot(160, self.go, lambda: self.go.isVisible() and anim.sheen(self.go, 14))
        self._go_was = en
        self._space_text(res.total_bytes if files and not scanning else 0, len(files) if files else 0)
        if files and not scanning:
            if getattr(self, "showing_result", False):          # otro evento: las comprobaciones del anterior se van
                for p in self.pills:
                    p.set_note("", "")
            self.showing_result = False
            self.timepanel.off = effective_off(self.steps_off)
            est = self.estimator.estimate(len(files), res.total_bytes, move_bytes=self._copy_bytes(files), disk_bytes=self._disk_bytes(files),
                                          review=self._review_expected())
            self.timepanel.show_estimate(self._apply_off(est, len(files)))
            self.time_strip.set_times(self._apply_off(est, len(files)))
            self.timepanel.set_basis(self.estimator.basis(len(files), self._review_expected()), self.estimator.explain())
        if not files:
            self._lobby_total = 0.0
            self._lobby_est = []
        self._sync_menu()
        QTimer.singleShot(0, self, self._sync_actions)   # (Empezar se enciende/apaga más abajo)
        if getattr(self, "showing_result", False) and not self.cards:
            self._left_mode("result")          # deja a la vista los tiempos del último evento
        else:
            self._left_mode("cards")
            self.timepanel.setVisible(bool(files) and not scanning)
            self.time_sep.setVisible(self.timepanel.isVisible())
        una = bool(files) and not scanning and not self.left_panel.isVisibleTo(self) and not self._cull_wanted()    # (con la columna, va en ella)
        if una != (self.time_strip.isVisibleTo(self) and not anim.leaving(self.time_strip)):
            anim.reveal(self.time_strip) if una else anim.conceal(self.time_strip)
        if not self.countdown_left:
            n_ev = len(self._event_groups(files)) if files and not scanning else 1
            self.go.setText((f"Empezar  ·  {n_ev} eventos  ·  {len(files):,} fotos" if n_ev > 1 else
                             f"Empezar  ·  {len(files):,} fotos") if files else "Empezar")
            if files and self._cull_wanted():      # (7-dic-2026) solo Selección: se analiza en su carpeta
                self.go.setText(f"Seleccionar en su carpeta  ·  {len(files):,} fotos")
            elif queue:                            # (21-dic-2026) con cola: lo de delante también entra al empezar
                n_q = len(queue) + (self._queue_front(n_ev) if files and not scanning else 0)
                self.go.setText(("Seguir con la cola" if getattr(self, "_queue_paused", False) else "Empezar cola")
                                + f"  ·  {n_q} evento{'s' if n_q != 1 else ''}")
            elif self._pending_here():             # (23-dic-2026) la memoria del evento que se cortó copiando
                n_p = self._pending_n()
                self.go.setText(f"Seguir el evento  ·  {n_p:,} foto{'s' if n_p != 1 else ''}")
        keys = tuple(sorted(k for k, c in self.cards.items() if c.selected and self.results.get(k)))
        if files and not scanning and keys:
            self._detect_kind(keys, files)
        if (self.btn_auto.isChecked() and files and not scanning and not self.countdown_left and not updating
                and keys and keys != self.autorun_keys and not self.sel_mode()
                and not queue and not getattr(self, "_queue_on", False)     # (con cola: la empiezas tú)
                # (23-dic-2026) ni con los demás eventos de la memoria anterior esperando: la cuenta atrás seguía por debajo
                # del siguiente y el tercero se quedaba sin hacer, con sus fotos ya quitadas de la memoria
                and not (getattr(self, "_event_queue", None) and not getattr(self, "_last_err", ""))
                and not getattr(self, "_next_due", False)
                and not any(self._unread.get(k) for k in keys)              # (ni con una memoria leída a medias)
                and (self._pending_n() or not self._queue_left_here(files))):
            self.autorun_keys = keys
            self._begin_countdown()

    # ------------------------------------------------------------ revisión antes de empezar (30-nov-2026)
    def _precheck(self) -> None:
        """Lo que se sabe ANTES de empezar y antes se descubría horas después: apps pesadas en la tarjeta gráfica
        (DaVinci Resolve apareció 8 veces en «problemas.log»: Retouch4me pasa de ~23 s a ~98 s por foto). Solo avisa
        (en el registro, en «Problemas» y en la barra de estado): no se cierra nada de la persona sin preguntar."""
        if core.SYSTEM != "Windows" or os.environ.get("RAWFLOW_SIN_APPS") == "1":
            return
        import threading

        def work():
            try:
                from rawflow import retouch_engine
                hogs = [a for a, _ in retouch_engine.gpu_hogs() if a != "CineSlide"]
                # (5.25) 16-dic «Boda - 12 dic 2026»: el aviso pedía cerrar un DaVinci que no tenía ventana (el que el
                # Tráiler automático deja escondido): no hay nada que cerrar a mano. Si sigue en el paso 5, se cierra solo.
                rc = retouch_engine._resolve_cmdlines() if "DaVinci Resolve" in hogs else []
                if rc and all(retouch_engine._headless(c) for _, c in rc):
                    hogs.remove("DaVinci Resolve")
                    self._log("    Antes de empezar: DaVinci Resolve está abierto sin ventana (lo usa el Tráiler "
                              "automático). Si sigue abierto al llegar a Retouch4me, RawFlow lo cierra solo.")
            except Exception:  # noqa: BLE001
                hogs = []
            if hogs:
                self._log(f"    ⚠ Antes de empezar: {' y '.join(hogs)} {'está' if len(hogs) == 1 else 'están'} abierto "
                          "y usa la tarjeta gráfica: Retouch4me irá hasta 4 veces más lento. Ciérralo antes del paso 5.")
            for letter, label, _health in core.failing_drives():    # (9-dic-2026) una memoria USB que falla
                name = f"{letter}: «{label}»" if label else f"{letter}:"
                self._log(f"    ⚠ Antes de empezar: la unidad {name} da errores de lectura (Windows la marca con "
                          "avería). Desconéctala: con ella conectada, Luminar se quedó en blanco y Retouch4me se cayó. "
                          "Si tiene fotos de un cliente, cópialas a otro disco cuanto antes.")
        threading.Thread(target=work, daemon=True, name="revision-previa").start()

    # ------------------------------------------------------------ ¿Boda o XV años? (30-nov-2026)
    def _detect_kind(self, keys: tuple, files) -> None:
        """Al conectar la memoria (con autoejecutar no da tiempo a elegirlo): mira unas fotos en segundo plano y pone
        «Boda» o «XV años» delante del nombre. Solo si aún no lleva ninguno (si lo eligió la persona, no se toca) y
        una vez por memoria. Dudoso: no pone nada."""
        if keys == getattr(self, "_kind_keys", None) or self._split_kind(self.name_edit.text())[0]:
            return
        self._kind_keys = keys
        self._kind_busy = keys
        paths = [f.path for f in files]
        import threading

        def work():
            try:
                from rawflow import tipo_evento
                r = tipo_evento.detect(paths)
            except Exception as e:  # noqa: BLE001
                r = {"kind": "", "error": str(e)}
            try:                                    # (14-dic-2026) la ventana pudo cerrarse mientras miraba
                self.kind_found.emit(keys, r)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True, name="tipo-de-evento").start()

    def _on_kind_found(self, keys: tuple, r: dict) -> None:
        self._kind_busy = None
        if keys != getattr(self, "_kind_keys", None) or (self.pipe and self.pipe.isRunning()):
            return                                          # otra memoria, o el evento ya empezó (la carpeta ya existe)
        kind = r.get("kind", "")
        self._log(f"    Tipo de evento: {kind or 'sin decidir'}  (de blanco en {r.get('ratio', 0):.0%} de "
                  f"{r.get('faces', 0)} fotos con caras · {r.get('photos', 0)} miradas · {r.get('secs', 0)} s)")
        if kind and not self._split_kind(self.name_edit.text())[0]:
            focused = self.name_edit.hasFocus()
            _, rest = self._split_kind(self.name_edit.text())
            rest = rest if rest.strip() else self.auto_name + " "
            self.name_edit.setText(f"{kind} - {rest}")
            if not focused:
                self.name_edit.clearFocus()

    # ------------------------------------------------------------ autoejecutar
    def _auto_style(self):
        # interruptor (estado), no un botón de acción: lo dibuja SwitchButton; el único relleno en lima es «Empezar»
        on = self.btn_auto.isChecked()
        self.btn_auto.setAccessibleName("Autoejecutar: " + ("sí" if on else "no"))

    def _mine_toggled(self, on: bool):
        self.settings.setValue("mover_mis_ventanas_2", bool(on))
        if core.SYSTEM == "Windows":
            try:
                from rawflow import winscreen
                winscreen.MOVE_USERS[0] = bool(on)
            except Exception:  # noqa: BLE001
                pass

    @staticmethod
    def _gemma_here() -> bool:
        """¿Está Gemma 4 (la de la IA local de RawFlow) en este equipo? (sin el interruptor RAWFLOW_GEMMA)"""
        try:
            from rawflow import gemma_win
            return bool(gemma_win.clip_win._python() and gemma_win._modelo() and gemma_win._script())
        except Exception:  # noqa: BLE001
            return False

    def _gemma_toggled(self, on: bool, quiet: bool = False):
        """(7-dic-2026) «Análisis profundo»: Gemma en la Selección IA (gemma_win.available mira RAWFLOW_GEMMA)."""
        self.settings.setValue("seleccion_gemma", bool(on))
        if on:
            os.environ.pop("RAWFLOW_GEMMA", None)
        else:
            os.environ["RAWFLOW_GEMMA"] = "0"
        if not quiet:
            self._log(f"Análisis profundo (Gemma): {'encendido' if on else 'apagado'}")
            self.status.setText("Análisis profundo encendido: una IA local revisa cada foto entera y aparta las movidas."
                                if on else "Análisis profundo apagado: la selección va más rápida, sin Gemma.")

    def sel_mode(self) -> bool:
        b = self.__dict__.get("btn_sel")
        return bool(b is not None and b.isChecked())

    def _sel_mode_toggled(self, on: bool):
        """(7-dic-2026) Modo selección: el centro dice «Arrastra tu carpeta»; al soltarla se analiza en su sitio."""
        self.settings.setValue("modo_seleccion", bool(on))
        self._log(f"Modo selección: {'encendido' if on else 'apagado'}")
        self._scene_fade()                         # (14-dic-2026) el lobby cambia entero: fundido, no salto
        if on:
            self._stop_countdown()
            self.status.setText("Modo selección: arrastra una carpeta de fotos y se separan en buenas y malas ahí mismo.")
        else:
            self.status.setText("Modo selección apagado: el evento normal (nombre, Empezar y todos los pasos).")
            self.cullview.clear()
            self.cullview.hide()
            self.go.show()
            self.lobby_bar.show()
        self._update_summary()
        self._sync_actions()

    def _auto_toggled(self, on: bool):
        self.settings.setValue("autorun", on)
        self._auto_style()
        if not on:
            self._stop_countdown()

    def _begin_countdown(self):
        self.countdown_left = 3
        self._countdown_id = getattr(self, "_countdown_id", 0) + 1     # cada cuenta atrás, la suya
        self.cancel.show()
        self.cancel.setText("No empezar")
        self.raise_()
        self.activateWindow()
        self._countdown_tick(self._countdown_id)

    def _countdown_tick(self, cid: int = None):
        # un «tic» que quedó pendiente de una cuenta atrás cancelada no cuenta en la siguiente (iba al doble de rápido)
        if not self.countdown_left or (cid is not None and cid != getattr(self, "_countdown_id", cid)):
            return
        n = self._selected_files()
        if not n:                                  # desmarcaste las tarjetas durante la cuenta atrás: no hay nada que empezar
            self._stop_countdown()
            return
        self.go.setText(f"Empieza solo en {self.countdown_left}…  ·  {len(n):,} fotos")
        self.status.setText(f"Autoejecutar: sigue «{Path(self._pending_ev()).name}» con las fotos que le faltan." if self._pending_n()
                            else "Autoejecutar: memoria con RAW detectada. Empieza sola.")
        QTimer.singleShot(1000, self, lambda: self._countdown_next(cid))

    def _countdown_next(self, cid: int = None):
        """Pasó un segundo entero: 3 → 2 → 1 → empieza (antes el «1» no llegaba a verse: empezaba a los 2 s)."""
        if not self.countdown_left or (cid is not None and cid != getattr(self, "_countdown_id", cid)):
            return
        self.countdown_left -= 1
        if self.countdown_left > 0:
            self._countdown_tick(cid)
            return
        # (23-dic-2026, revisión) la segunda cámara, que aún se lee: la misma boda salía en dos eventos. Como mucho 1 min: una
        # memoria que no termina de leerse no deja la noche sin empezar (a esa le toca después)
        if any(self.cards[k].selected for k in self.scanners if k in self.cards) and getattr(self, "_scan_wait", 0) < 240:
            self._scan_wait = getattr(self, "_scan_wait", 0) + 1
            self.countdown_left = 1
            self.go.setText("Leyendo la otra memoria…")
            QTimer.singleShot(250, self, lambda: self._countdown_next(cid))
            return
        self._scan_wait = 0
        # ¿Boda o XV? todavía mirando: se espera un poco (máx. 2 s) para que la carpeta nazca con su nombre
        if getattr(self, "_kind_busy", None) and getattr(self, "_kind_wait", 0) < 8:
            self._kind_wait = getattr(self, "_kind_wait", 0) + 1
            self.countdown_left = 1
            self.go.setText("Mirando si es boda o XV…")
            QTimer.singleShot(250, self, lambda: self._countdown_next(cid))
            return
        self._kind_wait = 0
        self.countdown_left = 0
        self.cancel.setText("Cancelar")
        self.cancel.hide()
        n, n_p = len(self._selected_files()), self._pending_n()
        self.go.setText(f"Seguir el evento  ·  {n_p:,} fotos" if n_p else f"Empezar  ·  {n:,} fotos" if n else "Empezar")
        self._start()

    def _stop_countdown(self):
        if self.countdown_left:
            self.countdown_left = 0
            self.cancel.setText("Cancelar")
            self.cancel.hide()
            self._update_summary()

    # ------------------------------------------------------------ siempre delante
    def _pin(self, on: bool):
        """on: RawFlow por encima de todo (barra de menús y Dock incluidos), con el fondo que tapa las demás apps."""
        from rawflow.overlays import LEVEL_MAIN, set_level
        if bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint) != on:
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
        if on:
            self.curtain.cover()
        else:
            self.curtain.hide()
        self.show()
        set_level(self, LEVEL_MAIN if on else 0)
        self.raise_()
        self.activateWindow()

    # ------------------------------------------------------------ destino
    def _dest(self) -> Path:
        """<donde van los eventos>/<nombre> (por defecto la fecha del evento); si ya existe: «… 2», «… 3»."""
        name = core.clean_name(self.name_edit.text()) or self.auto_name
        return core.unique_folder(Path(self.base_dir) / name)

    def _event_groups(self, files) -> list:
        """Los eventos que trae lo seleccionado (core.split_events), recordado mientras no cambien las fotos."""
        multi = getattr(self, "multi_event", False)
        key = (len(files), files[0].path if files else "", files[-1].path if files else "", multi)
        if getattr(self, "_groups_key", None) != key:
            self._groups_key = key
            # lo que ve la detección (horas + caras), para iluminar el botón si hay dos eventos claros
            self._suggested = core.split_events(files, people=self._people) if files else []
            if not files:
                self._groups = []
            elif not multi:                        # sin pulsar «2 eventos»: un solo evento, siempre
                self._groups = [sorted(files, key=core.shot_time)]
            else:                                  # pulsado: separa, y la detección dice dónde
                g = core.split_events(files, people=self._people, doubtful=lambda a, b, s: True)
                self._groups = g if len(g) > 1 else core.split_in_two(files)
            for k, card in self.cards.items():     # la memoria dice cuántos eventos lleva (solo si son varios)
                try:
                    card.set_events(len(self._groups) if len(self._groups) > 1 and card.selected else 0)
                except AttributeError:
                    pass
            self._paint_events_button()
        return self._groups

    def _paint_events_button(self):
        b = getattr(self, "btn_events", None)
        if b is None:
            return
        n_sug = len(getattr(self, "_suggested", []) or [])
        # estilo propio en cada estado (el «:checked» de Windows lo pintaba azul y el tono no se aplicaba al cambiar)
        pill = "border-radius: 14px; padding: 0 12px; font-size: 12px; font-weight: 600;"
        if self.multi_event:
            n = len(self._groups)
            b.setText(f"{n} eventos" if n > 1 else "2 eventos")
            b.setStyleSheet(f"QPushButton {{ {pill} background: {T.ACCENT}; color: {T.ACCENT_INK}; "
                            f"border: 1px solid {T.ACCENT}; }}")
            set_button_icon(b, "ph.copy-simple", T.ACCENT_INK, 14)
            b.setToolTip("Cada evento irá a su carpeta. Púlsalo otra vez para que sea uno solo.")
        elif n_sug > 1:
            b.setText(f"¿{n_sug} eventos?")
            b.setStyleSheet(f"QPushButton {{ {pill} background: rgba({T.ACCENT_RGB},0.08); color: {T.ACCENT}; "
                            f"border: 1px solid rgba({T.ACCENT_RGB},0.45); }} QPushButton:hover {{ border-color: {T.ACCENT}; }}")
            set_button_icon(b, "ph.copy-simple", T.ACCENT, 14)
            b.setToolTip(f"Parece que la memoria trae {n_sug} eventos (horas sin fotos y gente distinta). Púlsalo y "
                         "cada uno irá a su carpeta. Si no, todo es un solo evento.")
        else:
            b.setText("2 eventos")
            b.setStyleSheet("")
            set_button_icon(b, "ph.copy-simple", T.MUTED, 14)
            b.setToolTip("¿La memoria trae dos eventos (p. ej. una boda y unos XV)? Púlsalo y cada uno irá a su "
                         "carpeta. Si no lo pulsas, todo es un solo evento.")

    def _dests(self, n: int) -> list[Path]:
        """Una carpeta por evento: «<nombre> - Evento 1», «<nombre> - Evento 2»… (sin pisar ninguna que ya exista)."""
        name = core.clean_name(self.name_edit.text()) or self.auto_name
        out: list[Path] = []
        for i in range(1, n + 1):
            p = core.unique_folder(Path(self.base_dir) / f"{name} - Evento {i}")
            out.append(p)
        return out

    KINDS = ("Boda", "XV años")

    def _split_kind(self, text: str):
        """(«Boda» / «XV años» / «», el resto del nombre)."""
        t = text.lstrip()
        for k in self.KINDS:
            for sep in (" - ", " -", " "):
                if t.lower().startswith((k + sep).lower()):
                    return k, t[len(k + sep):].lstrip(" -")
            if t.lower() == k.lower():
                return k, ""
        return "", text

    def _kind_clicked(self, kind: str):
        """Clic en Boda / XV años: ese tipo delante del nombre. (9-dic-2026, sin «Otro») un clic en el que ya está
        puesto lo quita: el evento queda sin tipo."""
        was = self._split_kind(self.name_edit.text())[0]
        self._set_kind("" if kind == was else kind)
        self._sync_kind(self.name_edit.text())
        if kind != was and kind in getattr(self, "kind_btns", {}):
            anim.bounce_icon(self.kind_btns[kind], 16, 21)     # (4.81, mejora 6)

    def _set_kind(self, kind: str):
        _, rest = self._split_kind(self.name_edit.text())
        rest = rest if rest.strip() else self.auto_name + " "
        self.name_edit.setText(f"{kind} - {rest}" if kind else rest)
        self.name_edit.setFocus()
        self.name_edit.end(False)

    def _sync_kind(self, text: str):
        """El botón encendido es el que está escrito delante del nombre (si lo escribes o lo borras a mano, también)."""
        kind, _ = self._split_kind(text)
        for k, b in getattr(self, "kind_btns", {}).items():
            on = k == kind
            if b.isChecked() != on:
                b.setChecked(on)
            if b.property("lit") != on:
                self._kind_lit(b, on)

    def _kind_lit(self, b, lit: bool):
        """Tecla hundida (lima): icono en oscuro; sin pulsar, en gris claro."""
        b.setProperty("lit", lit)
        k = next((k for k, x in self.kind_btns.items() if x is b), "")
        if k:
            set_button_icon(b, self.KIND_ICONS[k], T.ACCENT_INK if lit else KIND_KEY_INK, 16, box=21)

    # ------------------------------------------------------------ copia de seguridad de lo que se entrega
    def _backup_dir(self) -> str:
        """La copia de seguridad guardada (ya no se elige en ⚙: 9-dic-2026). Vacío = sin copia."""
        return str(self.settings.value("copia_destino", "") or "")

    def _start_backup(self, ev: Path):
        """Evento terminado bien: copia en segundo plano lo que se entrega (fotos finales —las de Luminar si las hay—
        y los videos) a <copia>/<evento>/. No para nada ni retrasa el siguiente evento."""
        d = self._backup_dir()
        if not d:
            return
        from rawflow.pipeline import deliver_dir
        srcs = [deliver_dir(ev, self.steps_off), ev / PRES_DIR]
        w = BackupWorker([s for s in srcs if s.is_dir()], Path(d) / ev.name, self)
        w.done.connect(self._backup_done)
        self.backups.add(w)                        # (todas: con autoejecutar puede haber dos copiando a la vez)
        w.finished.connect(lambda w=w: (self.backups.discard(w), w.deleteLater()))
        self._log(f"Copia de seguridad de «{ev.name}» → {Path(d) / ev.name}…")
        w.start()

    @Slot(bool, str)
    def _backup_done(self, ok: bool, msg: str):
        self._log(("✓ " if ok else "⚠ ") + msg)
        if not (self.pipe and self.pipe.isRunning()):
            self.status.setText(("✓ " if ok else "⚠ ") + msg)
        if not ok:
            self._notify_done(False, "Copia de seguridad", msg)

    # ------------------------------------------------------------ apagar la PC al terminar (30-nov-2026)
    def _shutdown_when_idle(self, waited: int = 0):
        """Espera a que acabe la copia de seguridad (y a que no empiece otro evento) y apaga la PC con 60 s de aviso de
        Windows. «Cancelar el apagado» lo anula (shutdown /a). (23-dic-2026) Si detrás viene otro evento (la memoria traía
        varios, o hay otra puesta con «Autoejecutar»), al acabar ese: se apagaba a los 60 s con el segundo a medias."""
        if self.pipe and self.pipe.isRunning():
            return                                     # (lo lleva ese evento: ver _run)
        if self._more_coming() and waited < 1800:
            QTimer.singleShot(1000, self, lambda: self._off_due and self._shutdown_when_idle(waited + 1))
            return
        if self.backups and waited < 4 * 3600:
            if waited == 0:
                self._log(f"    «Apagar {self.monbtn.PC} al terminar»: espero a que acabe la copia de seguridad…")
            QTimer.singleShot(5000, self, lambda: self._shutdown_when_idle(waited + 5))
            return
        self._off_due = False
        self._shutdown_program()

    def _more_coming(self) -> bool:
        """¿Va a empezar otro evento sin que nadie toque nada? (el siguiente de la memoria, o una cuenta atrás; una memoria que se
        está revisando con «Autoejecutar» puede acabar en otra)."""
        solo = getattr(self, "btn_auto", None) is not None and self.btn_auto.isChecked() and not self.sel_mode()
        return bool(getattr(self, "_next_due", False) or self.countdown_left or (solo and self.scanners))

    def _shutdown_program(self) -> None:
        """Programa el apagado (60 s) y lo dice en una tarjeta con «Cancelar el apagado»."""
        import subprocess
        if sys.platform not in ("win32", "darwin") or os.environ.get("RAWFLOW_SIN_APPS") == "1":
            return
        mac = sys.platform == "darwin"                 # (4-dic-2026) también el Mac: antes el interruptor no hacía nada
        quien = "el Mac" if mac else "la PC"
        self._log(f"    Evento terminado: {quien} se apaga en 60 s (pulsa «Cancelar el apagado» para que no).")
        if mac:                                        # 60 s de RawFlow y luego «shut down» de System Events (el
            self._mac_off = QTimer(self, singleShot=True, interval=60_000)   # permiso para controlarlo ya lo tiene)
            self._mac_off.timeout.connect(self._mac_shutdown_now)
            self._mac_off.start()
        else:
            try:
                subprocess.run(["shutdown", "/s", "/t", "60", "/c",
                                "RawFlow terminó el evento: la PC se apaga en 60 s."],
                               capture_output=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, subprocess.SubprocessError) as e:
                self._log(f"    ⚠ No pude programar el apagado: {e}")
                return
        from rawflow.ux_dialogos import CardDialog       # (4.81, mejoras 51 y 54) tarjeta con la cuenta atrás, en vivo
        quien_m = quien[0].upper() + quien[1:]
        visto = self.settings.value("al_abrir", "")      # (23-dic-2026) los avisos, o el resumen de la cola: se verán al abrir
        box = CardDialog(self, "El evento terminó bien", f"{quien_m} se apagará en 60 s.", "warn",
                         yes="Cancelar el apagado", detail="Lo que pasó se te enseña al abrir RawFlow." if visto else "")
        box.setModal(False)
        end = time.monotonic() + 60

        def tick():
            try:
                left = max(0, int(round(end - time.monotonic())))
                box.body.setText(f"{quien_m} se apagará en {left} s." if left else f"Apagando {quien}…")
                if left and box.isVisible():
                    QTimer.singleShot(500, tick)
            except RuntimeError:
                pass

        def on_cancel():
            self._shutdown_abort()
            self.status.setText("Apagado cancelado.")
            ux.toast(self.centralWidget(), "Apagado cancelado.", "ok")
            self._show_later()                           # (sigues aquí: se ve ya)
        box.accepted.connect(on_cancel)
        self._off_box = box
        self.showNormal()
        self.raise_()
        box.show()
        tick()

    def _shutdown_abort(self, why: str = "") -> None:
        """El apagado ya programado se anula: lo pediste, o empieza otro evento (con esos 60 s corriendo, se apagaba igual)."""
        import subprocess
        box, self._off_box = self._off_box, None
        if box is None:
            return
        if sys.platform == "darwin":
            self._mac_off.stop()
        else:
            try:
                subprocess.run(["shutdown", "/a"], capture_output=True, timeout=10,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, subprocess.SubprocessError) as e:
                self._log(f"    ⚠ No pude anular el apagado: {e}")
        self._log("    Apagado cancelado" + (f": {why}." if why else "."))
        try:
            box.close()
        except RuntimeError:
            pass

    def _show_later(self) -> None:
        """(23-dic-2026) Lo que no viste porque la PC se apagó al terminar: los avisos del evento, o el resumen de la cola."""
        import json
        try:
            d = json.loads(str(self.settings.value("al_abrir", "") or "null"))
            self.settings.remove("al_abrir")
            if d:
                from rawflow.ux_dialogos import tell
                tell(self, str(d["titulo"]), str(d["texto"]), str(d.get("tipo") or "info"), detail=str(d.get("pie") or ""),
                     wait=False)
        except (TypeError, ValueError, KeyError):
            pass

    def _save_later(self, titulo: str, texto: str, tipo: str = "info", pie: str = "") -> None:
        import json
        try:                                       # (lo de antes que aún no viste, delante: el de otra memoria lo borraba)
            antes = json.loads(str(self.settings.value("al_abrir", "") or "null")) or {}
        except (TypeError, ValueError):
            antes = {}
        if antes.get("texto"):
            texto = f"{antes['texto']}\n\n{titulo}\n{texto}"
            titulo = str(antes.get("titulo") or titulo)
            tipo = "warn" if "warn" in (tipo, antes.get("tipo")) else tipo
        self.settings.setValue("al_abrir", json.dumps({"titulo": titulo, "texto": texto, "tipo": tipo, "pie": pie},
                                                      ensure_ascii=False))
        self.settings.sync()                       # (la PC se apaga enseguida)

    def _tell_avisos(self, ev: str, avisos) -> None:
        """Los avisos del evento, en su tarjeta (con los de los anteriores de la misma memoria). No para nada: esperaba un clic, y
        de noche el segundo evento no empezaba. Si la PC se va a apagar, se guardan para cuando abras RawFlow."""
        juntos = [*self._avisos_antes, *([(ev, list(avisos))] if avisos else [])]
        self._avisos_antes = []
        if not juntos:
            return
        titulo = "El evento terminó, con avisos" if len(juntos) == 1 else "Los eventos terminaron, con avisos"
        texto = "\n\n".join((f"«{n}»\n" if len(juntos) > 1 or n != ev or self._off_due else "") + "• " + "\n• ".join(a) for n, a in juntos)
        if self._off_due:
            self._save_later(titulo, texto, "warn")
            return
        from rawflow.ux_dialogos import tell
        self._aviso_box = (tell(self, titulo, texto, "warn", wait=False), juntos)

    def _mac_shutdown_now(self):
        """Mac: apaga como «Apagar…» del menú Apple (los programas se cierran; si uno no quiere, macOS no apaga)."""
        import subprocess
        if self.pipe and self.pipe.isRunning():
            self._log("    «Apagar el Mac al terminar»: empezó otro evento; no se apaga.")
            return
        try:
            r = subprocess.run(["osascript", "-e", 'tell application "System Events" to shut down'],
                               capture_output=True, text=True, timeout=30)
            if r.returncode != 0:
                self._log(f"    ⚠ No pude apagar el Mac: {(r.stderr or '').strip()[:200]}")
        except (OSError, subprocess.SubprocessError) as e:
            self._log(f"    ⚠ No pude apagar el Mac: {e}")

    # ------------------------------------------------------------ arrastrar carpetas y fotos (sin excepción)
    def _overlay(self, on: bool):
        if self.isla is not None:                  # (25-dic-2026) la nueva abre su pieza
            self.isla.suelta(on)
            return
        from rawflow.widgets import DropOverlay
        if self.drop_overlay is None and on:
            self.drop_overlay = DropOverlay(self.centralWidget())
        if self.drop_overlay is not None:
            self.drop_overlay.show_over(on)

    def dragEnterEvent(self, e):  # noqa: N802
        if e.mimeData().hasUrls() and any(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()
            if not (self.pipe is not None and self.pipe.isRunning()):
                self.status.setText("Suelta aquí: se separan en buenas y malas en esa misma carpeta."
                                    if self.sel_mode() else
                                    "Suelta aquí: carpetas de fotos, fotos sueltas o un evento de RawFlow.")
                self._overlay(True)
                if self.isla is not None:
                    self.isla.suelta(True, self._drop_count([Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]))
                if self.drop_overlay is not None:      # (4.81, mejora 9) cuántas fotos trae, antes de soltar
                    self.drop_overlay.count_text = self._drop_count(
                        [Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()])
                    self.drop_overlay.update()
        else:
            e.ignore()

    def dragMoveEvent(self, e):  # noqa: N802
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):  # noqa: N802
        self._overlay(False)
        self._update_summary()

    def dropEvent(self, e):  # noqa: N802
        paths = [Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        e.acceptProposedAction()
        self._overlay(False)
        self._add_dropped(paths)

    def _add_dropped(self, paths: list[Path]):
        """Lo que se suelta en RawFlow: cada carpeta (con sus subcarpetas) es una tarjeta más, como una memoria; las
        fotos sueltas van juntas en otra; un evento de RawFlow se ofrece para seguir (o revisar) donde se quedó."""
        cull = getattr(self, "cull", None)
        if (self.pipe is not None and self.pipe.isRunning()) or (cull is not None and cull.isRunning()):
            self.status.setText("Mientras trabaja no se pueden añadir fotos: espera a que termine.")
            return
        if MainWindow.sel_mode(self):              # (7-dic-2026) Modo selección: se analiza ya, sin tarjeta ni Empezar
            self._log(f"Arrastrado a RawFlow (modo selección): {', '.join(str(p) for p in paths)[:300]}")
            self._start_cull({str(p): [str(p)] for p in paths if p.exists()})
            return
        sueltas, nuevas = [], 0
        for p in paths:
            if p.is_dir():
                ev = event_root(p)
                if ev is not None:
                    self._offer_event(ev)
                    continue
                key = str(p)
                if key not in self.cards:
                    self.dropped[key] = [key]
                    self._add_drive(core.folder_drive(p))
                    nuevas += 1
            elif p.is_file():
                sueltas.append(str(p))
        if sueltas:
            self._drop_n += 1
            n = len(sueltas)
            key = f"arrastradas-{self._drop_n}"
            self.dropped[key] = sueltas
            self._add_drive(core.Drive(mountpoint=key, label=f"{n} foto{'s' if n != 1 else ''} sueltas",
                                       fstype="sueltas", total=0, used=0, removable=False))
            nuevas += 1
        if nuevas:
            self.showing_result = False
            n = len(self.cards)
            self.drive_count.setText(f"{n} detectada{'s' if n != 1 else ''}" if n else "")
            self._log(f"Arrastrado a RawFlow: {', '.join(str(p) for p in paths)[:300]}")
            self._update_summary()

    def _offer_event(self, ev: Path):
        """Un evento de RawFlow arrastrado: botón para seguir desde el paso que le falta (o revisarlo entero)."""
        r = resume_step(ev, self.steps_off)
        if r is None:
            if event_cleaned(ev, self.steps_off) or core.named_dngs(ev) or core.bad_dngs(ev):      # (23-dic-2026: decía que no tenía fotos)
                # (y sin lo del anterior: con «Reintentar «XV»» a la vista, el botón corría esta boda y los XV se quedaban sin hacer)
                self._hide_result()
                self.last_event, self.failed_step, self._offered_drop, self._retry_full = ev, 0, None, None
                self.retry.hide()
                self.status.setText(f"«{ev.name}» ya está terminado: en «{core.RAW_SUBFOLDER}» están sus DNG, y las fotos finales, "
                                    "entregadas. No hay nada que rehacer.")
                self._show_bad_btn(ev)                 # (de «Fotos malas» aún se puede recuperar alguna)
                self._sync_actions()
                self._log(f"Evento arrastrado: {ev} → ya está terminado")
            else:
                self.status.setText(f"«{ev.name}» no tiene fotos en «{core.RAW_SUBFOLDER}».")
            return
        step, falta = r
        self.last_event, self.failed_step = ev, step
        self._offered_drop = ev                    # (para «Proyecto nuevo»: sus fotos como proyecto nuevo)
        if falta:
            self.retry.setText(f"Seguir «{ev.name}» desde el paso {step + 1}")
            self.status.setText(f"«{ev.name}»: le falta {falta}. Pulsa «Seguir» y sigue desde el paso {step + 1} "
                                f"({STEPS[step][0]}).")
        else:
            self.retry.setText(f"Revisar «{ev.name}»")
            self.status.setText(f"«{ev.name}» está terminado. «Revisar» comprueba foto a foto que todo lleve Imagen "
                                "y rehace solo lo que no esté bien.")
        anim.reveal(self.retry)
        self._retry_full = None                    # texto nuevo: nada que devolver del evento de antes
        self._show_bad_btn(ev)
        self._sync_actions()                       # otro evento arrastrado encima: título y botón, del nuevo
        self._log(f"Evento arrastrado: {ev} → paso {step + 1}" + (f" (falta {falta})" if falta else " (revisar)"))

    # ------------------------------------------------------------ fotos malas (Selección IA)
    def _show_bad_btn(self, ev: Path):
        from rawflow import seleccion
        self._cull_folders = []                    # (el botón vuelve a ser el del evento)
        try:
            n = len(seleccion.bad_photos(Path(ev) / core.RAW_SUBFOLDER))
        except OSError:
            n = 0
        self.bad_btn.setText(f"Fotos malas ({n})")
        anim.reveal(self.bad_btn) if n > 0 else self.bad_btn.hide()

    def _review_during_event(self, ev: str):
        """29-nov-2026: tras la Selección IA, la ventana «Fotos malas» se abre sola (en tu monitor, no en el de
        trabajo) para recuperar lo que valga antes de DxO; sin tocarla, a los 2 min se cierra y el evento sigue."""
        pipe = self.pipe
        from rawflow.malas_dialog import MalasDialog
        try:
            dlg = MalasDialog(Path(ev), self, auto=MalasDialog.AUTO)
            dlg.setWindowModality(Qt.WindowModality.NonModal)
            work = getattr(self.runscreen, "target", None)
            free = [s for s in QApplication.screens() if s is not work]
            scr = free[0] if free else QApplication.primaryScreen()
            g = scr.availableGeometry()
            dlg.resize(min(1200, g.width() - 80), min(820, g.height() - 80))
            dlg.move(g.center().x() - dlg.width() // 2, g.center().y() - dlg.height() // 2)

            def closed(_r=0):
                if dlg.restored:
                    self._log(core.segun(dlg.restored, "Fotos malas: {n} recuperada[s] durante el evento"))
                if pipe is not None:
                    pipe.review_done.set()
            dlg.finished.connect(closed)
            self._review_dlg = dlg
            tapada = scr is work                   # (26-dic-2026) con un solo monitor —casi todos los Mac— se abría DEBAJO de la pantalla de
            if tapada:                             # proceso: nadie la veía y el evento esperaba sus 2 minutos para nada
                dlg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
            dlg.show()
            dlg.raise_()
            if tapada:
                from rawflow.overlays import LEVEL_COVER, set_level
                set_level(dlg, LEVEL_COVER + 1)
                dlg.activateWindow()
        except Exception as e:  # noqa: BLE001  (nunca para el evento)
            self._log(f"    ⚠ No se pudo abrir la revisión de «Fotos malas»: {e}")
            if pipe is not None:
                pipe.review_done.set()

    def _review_bad(self):
        """Ventana con lo apartado; si recuperas alguna, «Seguir» la procesa desde la Selección IA (solo esas)."""
        if getattr(self, "_cull_folders", None):  # (7-dic-2026) tras el Modo selección: sus «Descartadas»
            from rawflow.malas_dialog import MalasDialog
            total = 0
            for f in list(self._cull_folders):
                dlg = MalasDialog(None, self, folder=f)
                dlg.exec()
                total += dlg.restored
            if total:
                self.status.setText(f"✓ {total} foto{'s' if total != 1 else ''} devuelta{'s' if total != 1 else ''} a su "
                                    "carpeta: no se vuelven a apartar.")
                self._log(core.segun(total, "Descartadas: {n} recuperada[s] (Modo selección)"))
            return
        if not self.last_event:
            return
        from rawflow.malas_dialog import MalasDialog
        ev = Path(self.last_event)                 # (23-dic-2026) con la ventana abierta pudo empezar solo otro evento
        dlg = MalasDialog(ev, self)
        dlg.exec()
        if dlg.restored:                           # (se recuerda: cerrando RawFlow sin procesarlas no estaban ni en «Fotos malas»
            self._remember_pending(ev, STEP_SEL)   # ni en las finales, y nada lo decía)
            self._log(core.segun(dlg.restored, "Fotos malas: {n} recuperada[s] en ") + f"«{ev}»")
        if self._busy() or self.last_event is None or Path(self.last_event) != ev:
            if dlg.restored:
                self.status.setText(core.segun(dlg.restored, "{n} foto[s] recuperada[s] de ") + f"«{ev.name}»: arrastra su carpeta "
                                    "aquí cuando acabe este evento y pulsa «Seguir».")
            return
        self._show_bad_btn(ev)
        if dlg.restored:
            self.failed_step = STEP_SEL
            self.retry.setText(f"Procesar {dlg.restored} recuperada{'s' if dlg.restored != 1 else ''}")
            anim.reveal(self.retry)
            n = core.delivered_finals(ev)
            self.status.setText(core.segun(dlg.restored, "{n} foto[s] recuperada[s]. Pulsa «Procesar» y [pasa|pasan] por Imagen, "
                                           "Retouch4me y Luminar (solo [esa|esas])")
                                + (f"; van detrás de las {n:,} que ya entregaste." if n else "; no se vuelven a apartar."))
        self._sync_actions()                       # el botón grande y el título, con el texto nuevo

    # ------------------------------------------------------------ pasos activados / desactivados (doble clic)
    def _load_steps_off(self) -> set:
        """Pasos desactivados, guardados por NOMBRE («Imagen AI», …): así añadir un paso no cambia cuáles están
        apagados. Los de antes de la Selección IA (por número, y su interruptor) se pasan una sola vez."""
        names_by_step = {t: i for i, (t, _) in enumerate(STEPS)}
        raw = self.settings.value("pasos_apagados", None)
        if raw is None:                                   # primera vez con 6 pasos: lo de antes, por nombre
            old = str(self.settings.value("pasos_desactivados", "") or "")
            viejos = {2: "Imagen AI", 3: "Retouch4me", 4: "CineSlide"}
            names = [viejos[int(x)] for x in old.split(",") if x.strip().isdigit() and int(x) in viejos]
            if not self.settings.value("seleccion_ia", True, type=bool):
                names.append("Selección IA")
            raw = ",".join(names)
            self.settings.setValue("pasos_apagados", raw)
            try:                                          # evento a medias guardado con la numeración de 5 pasos
                if int(self.settings.value("pasos_version", 1) or 1) < 2:
                    st = self.settings.value("pendiente_paso", None)
                    if st is not None and int(st) >= 1:
                        self.settings.setValue("pendiente_paso", int(st) + 1)
                    self.settings.setValue("pasos_version", 2)
            except (TypeError, ValueError):
                pass
        return {names_by_step[n] for n in str(raw).split(",") if n in names_by_step and names_by_step[n] in TOGGLEABLE}

    STEP_OFF_TXT = {STEP_SEL: "Selección IA desactivada: todas las fotos pasan por Imagen y Retouch4me.",
                    # (7-dic-2026) pedido: «que DxO se pueda desactivar»
                    STEP_DXO: "DxO desactivado: sin DNG no se hacen Imagen, Retouch4me, Luminar, CineSlide ni JPEGmini. "
                              "Con la Selección IA encendida, una carpeta arrastrada se analiza en su sitio (las malas, a «Descartadas»).",
                    STEP_IMG: "Imagen AI desactivado: Bridge exporta los JPEG sin Imagen (a «Original/JPEG sin Imagen»).",
                    STEP_RET: "Retouch4me desactivado: las fotos finales salen de Imagen sin retocar.",
                    # (30-nov-2026) faltaba Luminar: su doble clic fallaba (KeyError: 5 en fallos.log) y el paso quedaba
                    # apagado en la memoria pero encendido en pantalla y sin guardarse
                    STEP_LUM: "Luminar desactivado: se entregan las fotos de Retouch4me, sin el ajuste «CINEMA» de Luminar.",
                    STEP_PRES: "CineSlide desactivado: el evento va sin presentación.",
                    STEP_MINI: "JPEGmini desactivado: las fotos finales se entregan a tamaño completo."}

    def _toggle_step(self, i: int):
        """Doble clic en un paso: lo activa o lo desactiva (se recuerda para los próximos eventos)."""
        if self.pipe is not None and self.pipe.isRunning():
            self.status.setText("Mientras trabaja no se pueden cambiar los pasos: espera a que termine.")
            return
        if i not in TOGGLEABLE:
            self.status.setText(f"«{STEPS[i][0]}» siempre se hace: sin él no hay "
                                + ("fotos en la carpeta del evento." if i == 0 else "DNG para los demás pasos."))
            return
        if i in self.steps_off:
            self.steps_off.discard(i)
            msg = f"{STEPS[i][0]} activado otra vez."
        else:
            self.steps_off.add(i)
            msg = self.STEP_OFF_TXT.get(i) or f"{STEPS[i][0]} desactivado."   # (un paso nuevo sin su frase no falla)
        if not getattr(self, "steps_test", False):       # en una prueba con RAWFLOW_PASOS no se guarda nada
            self.settings.setValue("pasos_apagados", ",".join(STEPS[k][0] for k in sorted(self.steps_off)))
        eff = effective_off(self.steps_off)              # (7-dic-2026) DxO arrastra a los de después
        for k, pill in enumerate(self.pills):
            pill.set_off(k in eff)
        self._log(f"Paso {i + 1} ({STEPS[i][0]}): {'desactivado' if i in self.steps_off else 'activado'}")
        self._update_summary()
        if i == STEP_SEL and not getattr(self, "sel_engine", "x"):   # aquí no hay motor: se recuerda igual, pero se dice
            msg = "La Selección IA no está disponible en este equipo: todas las fotos pasan a DxO."
        self.status.setText(msg)

    def _apply_off(self, est: list[float], n: int, start: int = 0) -> list[float]:
        """Tiempo estimado sin los pasos desactivados (Imagen desactivado = solo Bridge). `start`: desde qué paso se
        sigue (después de la Selección IA, `n` ya son las buenas)."""
        est = list(est)
        if start <= STEP_SEL and STEP_SEL not in self.steps_off and getattr(self, "sel_engine", ""):
            from rawflow import timing                     # (22-dic-2026) Bridge y lo de después, solo con las buenas
            n = timing.kept_n(n)
        if STEP_SEL in self.steps_off or not getattr(self, "sel_engine", "x"):
            est[STEP_SEL] = 0.0
        if STEP_IMG in self.steps_off and est[STEP_IMG] > 0:
            from rawflow import timing
            f, spp, _ = timing.model("bridge")
            est[STEP_IMG] = f + spp * n
        if STEP_RET in self.steps_off:
            est[STEP_RET] = min(est[STEP_RET], 2.0 + 0.05 * n)   # solo copiar las fotos
        if not luminar_on(self.steps_off):   # (Mac sin Luminar) (30-nov-2026) apagado seguía sumando: 838 fotos, 30 min de más en el
            est[STEP_LUM] = 0.0                   # total y en «termina a las…»
        if STEP_PRES in self.steps_off:
            est[STEP_PRES] = 0.0
        if STEP_MINI in self.steps_off and len(est) > STEP_MINI:
            est[STEP_MINI] = 0.0
        if STEP_DXO in self.steps_off:                   # (7-dic-2026) sin DxO no se hace nada de ahí en adelante
            for k in range(STEP_DXO, len(est)):        # (la Selección IA, ahora después de DxO, sí se hace)
                if k != STEP_SEL:
                    est[k] = 0.0
        from rawflow.timing import overlap_mini
        return overlap_mini(est, n)

    # ------------------------------------------------------------ datos reales para la estimación (30-nov-2026)
    def _copy_bytes(self, files) -> int:
        """Lo que de verdad hay que COPIAR desde otro disco o memoria. Las fotos que ya están en el disco donde se crea
        el evento (una carpeta arrastrada del mismo disco, un disco de trabajo) solo cambian de carpeta: al momento.
        Se mira una vez por memoria/carpeta (no por foto) y se recuerda."""
        from rawflow.pipeline import _device_of
        dev = _device_of(self.base_dir)
        far = self.__dict__.setdefault("_far_roots", {})
        total = 0
        for f in files:
            k = (f.drive, str(self.base_dir))
            if k not in far:
                far[k] = dev is None or _device_of(f.path) != dev
            if far[k]:
                total += f.size
        return total

    def _disk_bytes(self, files) -> int:
        """(20-dic-2026, MEJORAS-400 nº 101) De lo que hay que copiar, lo que viene de un DISCO (otra unidad interna,
        una carpeta arrastrada) y no de una tarjeta o memoria USB: va a otro ritmo (1 GB/s contra 40-90 MB/s).
        Se mira una vez por memoria/carpeta y se recuerda."""
        self._copy_bytes(files)                    # (rellena qué memorias están en otro disco)
        far = self.__dict__.get("_far_roots", {})
        kind = self.__dict__.setdefault("_disk_roots", {})
        total = 0
        for f in files:
            if not far.get((f.drive, str(self.base_dir))):
                continue
            if f.drive not in kind:
                d = (self.cards.get(f.drive) or getattr(self, "hidden", {}).get(f.drive)) if hasattr(self, "cards") else None
                d = getattr(d, "drive", d)
                kind[f.drive] = core.source_is_disk(f.drive, getattr(d, "fstype", "carpeta"))
            if kind[f.drive]:
                total += f.size
        return total

    def _review_expected(self) -> bool:
        """¿Se abrirá la ventana «Fotos malas» tras la Selección IA? (su pausa cuenta en el tiempo del paso 2)"""
        return STEP_SEL not in self.steps_off and bool(getattr(self, "sel_engine", ""))

    @staticmethod
    def _shot_dates(files):
        """(primer día, último día) de las TOMAS: la hora que guardó la cámara (ya leída al analizar la memoria); la
        fecha del archivo solo si esa foto no la trae. Antes el resumen enseñaba la fecha del archivo: fotos copiadas
        o tocadas después salían con el día de la copia, no el del evento."""
        import datetime as _dt
        if not files:
            return None, None
        cache = core._SHOT_CACHE
        ts = [cache.get((f.path, f.size, f.mtime), f.mtime) for f in files]
        try:
            return _dt.date.fromtimestamp(min(ts)), _dt.date.fromtimestamp(max(ts))
        except (OverflowError, OSError, ValueError):       # una hora imposible en el EXIF: la del archivo
            ts = [f.mtime for f in files]
            return _dt.date.fromtimestamp(min(ts)), _dt.date.fromtimestamp(max(ts))

    # ------------------------------------------------------------ secuencia
    def _updating(self) -> bool:
        """¿Se está descargando una actualización? Mientras, no se empieza un evento (al acabar la descarga RawFlow se
        cierra para instalarse)."""
        w = getattr(self, "_upd_dl", None)
        try:
            return w is not None and w.isRunning()
        except RuntimeError:
            return False

    def _start(self):
        if getattr(self, "_next_due", False):      # (23-dic-2026) ya va a empezar el siguiente evento de la misma memoria: si
            return                                 # empezaba otro, ese se perdía
        if getattr(self, "night_queue", None) and not self._busy():   # (21-dic-2026, mejora 9) cola nocturna:
            if self._selected_files() and not self._queue_add():       # lo de delante también entra, al final
                return
            self._queue_start()
            return
        files = self._selected_files()
        if not files or self._updating():
            return
        if self._cull_wanted():                    # (7-dic-2026) solo Selección + carpeta arrastrada: en su sitio
            self._start_cull()
            return
        if self._pending_n() and not self._busy():   # (23-dic-2026) son las fotos que le faltan al evento a medias
            self._follow(self._pending_ev())
            return
        miss = [] if STEP_DXO in self.steps_off else self._missing_apps()   # sin DxO: solo Mover y Selección
        if miss:
            from rawflow.ux_dialogos import tell
            tell(self, "Faltan programas", "Para la secuencia completa falta:\n\n• " + "\n• ".join(miss),
                 "warn", detail="Instálalos y RawFlow los detecta sola, sin reiniciar.")
            return
        self._precheck()
        if core.SYSTEM == "Darwin" and IMAGEN_APP.exists():
            from rawflow import imagen, imagen_ui
            if not imagen.get_api_key() and imagen_ui.check_permissions():
                from rawflow.ux_dialogos import tell
                tell(self, "Faltan permisos", "RawFlow necesita los permisos de Accesibilidad y "
                     "Grabación de pantalla para manejar Imagen, Bridge y Retouch4me.", "warn",
                     button="Abrir permisos")
                self._show_permissions()
                return
        dest = self._dest()
        need = sum(f.size for f in files)
        probe = dest
        while not probe.exists() and probe.parent != probe:
            probe = probe.parent
        try:
            free = shutil.disk_usage(probe).free
        except OSError:                    # el disco de destino no está (p. ej. un disco externo sin conectar):
            self._stop_countdown()         # antes «Empezar» no hacía nada, sin decir por qué
            self.status.setText(f"⚠ No encuentro el disco de «{self.base_dir}»: conéctalo.")
            from rawflow.ux_dialogos import tell
            tell(self, "No encuentro el disco de destino", f"No se puede crear la carpeta del evento en:\n\n"
                 f"{self.base_dir}", "error",
                 detail="Ese disco no está conectado: conéctalo (RawFlow crea ahí los eventos).")   # (21-dic-2026: «Cambiar», ⚙ › Carpeta, ya no existe)
            return
        want = need * SPACE_FACTOR + SPACE_MARGIN
        if free < want:
            self._stop_countdown()         # (con autoejecutar: no arranca sola un evento que se quedaría sin espacio)
            drive = str(probe.anchor or probe)
            from rawflow.ux_dialogos import ask
            go_on = ask(self, f"No hay espacio suficiente en {drive}",
                        f"Fotos RAW: {core.human_size(need)}  ·  el evento entero ocupará ~{core.human_size(want)}\n"
                        f"(originales, DNG, JPEG de Imagen, finales, Luminar y videos)\n"
                        f"Libre ahora: {core.human_size(free)}  ·  faltan ~{core.human_size(want - free)}",
                        yes="Empezar igualmente", no="No empezar", kind="warn",
                        detail="Libera espacio en ese disco: por ejemplo, pasa a otro disco los eventos ya "
                               "entregados.")
            if not go_on:
                self.status.setText(f"⚠ Falta espacio en {drive}: ~{core.human_size(want - free)}.")
                return
        if not self._imagen_trial_ok(len(files)) or not self._unread_ok([k for k, c in self.cards.items() if c.selected]):
            return
        self._remember_name(self.name_edit.text())   # (4.81, mejora 5) para sugerirlo la próxima vez
        eject = [k for k, c in self.cards.items() if c.selected and k not in self.dropped   # carpetas: nunca
                 and not self._unread.get(k)       # (ni la que no se pudo leer entera)
                 and not _inside(dest, k)]         # ni el disco donde se crea el evento (se quedaría sin destino)
        # (lo que quede en ellas al acabar no empieza otro evento solo)
        self.autorun_keys = tuple(sorted(k for k, c in self.cards.items() if c.selected and self.results.get(k)))
        self._run_keys = set(self.autorun_keys)
        groups = self._event_groups(files)
        self._aprende_reloj(groups)
        if self.btn_events.isChecked():            # (era para ESTA memoria: se quedaba pulsado y partía en dos la boda siguiente)
            self.btn_events.setChecked(False)
        espera = self._waiting_events()
        self._event_queue, self._event_total = espera, 1 + len(espera)
        if len(groups) > 1:                        # la memoria trae varios eventos: cada uno en su carpeta, en orden,
            dests = self._dests(len(groups))       # y la memoria se expulsa al terminar el ÚLTIMO
            jobs = [(d, g, eject if i == len(groups) - 1 else [], self._copy_roots(d))
                    for i, (d, g) in enumerate(zip(dests, groups))]
            self._event_queue, self._event_total = jobs[1:] + espera, len(jobs) + len(espera)
            self._log(f"La memoria trae {len(jobs)} eventos: " + " · ".join(f"«{d.name}» ({len(g):,} fotos)"
                                                                           for d, g, _, _ in jobs))
            d, g, ej, roots = jobs[0]
            self._run(d, g, ej, 0, copy_roots=roots)
            return
        self._run(dest, files, eject, 0, copy_roots=self._copy_roots(dest))

    def _waiting_events(self) -> list:
        """(23-dic-2026) Empiezas otro evento y aún esperaban los demás de la memoria anterior (el primero se paró): van
        después de este. Se olvidaban, con sus fotos ya copiadas a su carpeta y quitadas de la memoria. Si lo CANCELASTE, no
        empiezan solos: quedan a medias, para seguirlos cuando quieras."""
        espera = list(getattr(self, "_event_queue", None) or [])
        if espera and getattr(self, "_last_err", "") == "Cancelado.":
            a_medias = []
            for d, *_ in espera:
                step = self._resume_at(Path(d)) if Path(d).is_dir() else None
                if step is not None:
                    a_medias.append((str(d), step))
            antes = pending_list(self.settings)
            pending_store(self.settings, [x for x in a_medias if x[0] not in {p for p, _ in antes}] + antes)
            espera = []
        if espera:
            self._log("Después de este siguen los que esperaban: " + " · ".join(f"«{q[0].name}»" for q in espera))
        return espera

    # ------------------------------------------------------------ cola nocturna (21-dic-2026, mejora 9)
    def _queue_front(self, n_ev: int) -> int:
        """Cuántos eventos más entran en la cola con lo que hay delante (el que se quedó a medias puede estar ya en ella)."""
        ev = self._pending_ev()
        if ev is None:
            return n_ev
        from rawflow import cola
        otras = any(c.selected and self.results.get(k) and self._pend_cards.get(k, (None, 0))[0] != ev
                    for k, c in self.cards.items())
        return (not any(cola.mismo(j.dest, ev) for j in self.night_queue)) + otras

    def _queue_pending(self, ev: Path) -> None:
        """(23-dic-2026) La memoria elegida es la del evento a medias: a la cola va ESE, el primero, no otro con lo que le falta.
        Antes no se podía, y con ella puesta «Empezar cola» y «Seguir con la cola» no hacían nada."""
        from rawflow import cola
        keys = tuple(k for k, c in self.cards.items() if c.selected and self._pend_cards.get(k, (None, 0))[0] == ev)
        if not any(cola.mismo(j.dest, ev) for j in self.night_queue):
            left, lost, eject, roots = core.move_job_left(ev) or ([], [], [], set())
            job = cola.Trabajo(dest=Path(ev), files=left + lost, eject=list(eject), roots=set(roots), keys=keys,
                               origen=self._queue_origin(keys), est_s=self._queue_estimate(left + lost))
            self.night_queue.insert(0, job)
            self._log(f"Cola nocturna: añadido «{job.nombre}», que se quedó a medias (le faltan {job.n:,} fotos)")
        self._queued_keys |= cola.claves(self.night_queue)
        for k in keys:
            self._remove_drive(k)

    def _queue_origin(self, keys) -> str:
        """De dónde salen las fotos, para la lista: «EOS_DIGITAL (E:)», «carpeta «Boda Ana»»."""
        out = []
        for k in keys:
            if k in self.dropped:
                paths = self.dropped.get(k) or []
                out.append(f"carpeta «{Path(paths[0]).name}»" if len(paths) == 1 else f"{len(paths)} carpetas o fotos")
            else:
                c = self.cards.get(k)
                d = getattr(c, "drive", None)
                mp = str(getattr(d, "mountpoint", k) or k).rstrip("\\/")
                out.append(f"{getattr(d, 'label', '') or 'Memoria'} ({mp})")
        return " + ".join(out)

    def _queue_estimate(self, files) -> float:
        """Cuánto tardará ese evento (lo mismo que enseña la pantalla de inicio); 0 si no se puede saber."""
        try:
            res = core.ScanResult(files)
            return float(sum(self._apply_off(self.estimator.estimate(
                len(files), res.total_bytes, move_bytes=self._copy_bytes(files), disk_bytes=self._disk_bytes(files),
                review=self._review_expected()), len(files))))
        except Exception:  # noqa: BLE001
            return 0.0

    def _queue_add(self) -> bool:
        """«Añadir a la cola»: lo elegido (memorias o carpetas, con su nombre) espera su turno, cada evento en su
        carpeta (con «2 eventos», uno por evento), y queda todo listo para el siguiente. True si se añadió."""
        from rawflow import cola
        files = self._selected_files()
        scanning = any(self.cards[k].selected for k in self.scanners if k in self.cards)
        if not files or scanning or self._busy() or self._updating() or getattr(self, "_queue_on", False):
            return False
        if self._cull_wanted():
            self.status.setText("La cola es para eventos completos: «Seleccionar en su carpeta» se hace al momento.")
            return False
        ev = self._pending_ev()
        if ev is not None:
            self._queue_pending(ev)
        # (23-dic-2026) las que ya son de un evento de la cola (su memoria, sin poder saber cuál es, sale otra vez): no hacen
        # otro. Salía uno de más, sin fotos, que siempre fallaba
        que = lambda f: (os.path.basename(f.path).lower(), f.size, round(f.mtime))      # noqa: E731
        ya = {que(f) for j in self.night_queue for f in j.files}
        for k in [k for k, c in self.cards.items() if c.selected and self.results.get(k)
                  and all(que(f) in ya for f in self.results[k])]:
            self._remove_drive(k)
        files = self._selected_files()
        if not files:
            if ev is not None:
                ux.toast(self.centralWidget(), f"«{Path(ev).name}» en la cola: sigue con las fotos que le faltan.", "ok")
            self._queue_save()
            self._queue_refresh()
            self._update_summary()
            return True
        keys = tuple(k for k, c in self.cards.items() if c.selected and self.results.get(k))
        if not self._unread_ok(keys):
            return False
        sin_leer = {k for k in keys if self._unread.get(k)}
        groups = self._event_groups(files)
        if len(groups) < 2:
            groups = [sorted(files, key=core.shot_time)]
        name = core.clean_name(self.name_edit.text()) or self.auto_name
        self._aprende_reloj(groups)
        base = Path(self.base_dir)
        taken = [j.dest for j in self.night_queue]
        dests: list[Path] = []
        for i in range(len(groups)):
            want = base / (f"{name} - Evento {i + 1}" if len(groups) > 1 else name)
            dests.append(cola.unique_dest(want, taken + dests))
        eject = [k for k in keys if k not in self.dropped and k not in sin_leer and not _inside(dests[0], k)]
        origen = self._queue_origin(keys)
        jobs = [cola.Trabajo(dest=d, files=list(g), eject=eject if i == len(groups) - 1 else [],
                             roots=self._copy_roots(d), keys=keys, origen=origen, est_s=self._queue_estimate(g))
                for i, (d, g) in enumerate(zip(dests, groups))]
        self.night_queue += jobs
        self._queued_keys |= cola.claves(jobs)
        self._remember_name(self.name_edit.text())
        for k in keys:                             # sus tarjetas se van: ya están en la cola
            if k in self.cards:
                self._remove_drive(k)
        if getattr(self, "btn_events", None) is not None and self.btn_events.isChecked():
            self.btn_events.setChecked(False)      # (el siguiente empieza como UN evento)
        self._nombre_limpio()
        for j in jobs:
            self._log(f"Cola nocturna: añadido «{j.nombre}» ({j.n:,} fotos · {j.origen})"
                      + (f" · ≈ {cola.dur(j.est_s)}" if j.est_s >= 60 else ""))
        n = len(self.night_queue)
        self._queue_save()
        ux.toast(self.centralWidget(), f"«{jobs[0].nombre}» en la cola ({n}). Conecta o arrastra el siguiente, o pulsa "
                 "«Empezar cola».", "ok")
        self._queue_refresh()
        self._update_summary()
        self._sync_actions()
        return True

    def _queue_file(self) -> Path:
        from rawflow import cola
        return self.LOG.parent / cola.ARCHIVO

    def _queue_save(self, mas=()) -> None:
        """(21-dic-2026) La cola en «cola.json» en cada cambio: si RawFlow se cierra o se cae de noche, se recupera.
        (23-dic-2026) También los de la cola que no acabaron, y los demás eventos de una memoria que traía varios (con el
        que va): si se cerraba antes de llegar a ellos, nadie volvía a nombrarlos."""
        from rawflow import cola
        espera = [cola.Trabajo(dest=d, files=list(fs), eject=list(ej), roots=set(r), origen="de la misma memoria")
                  for d, fs, ej, r in getattr(self, "_event_queue", None) or []]
        va, job = getattr(self, "_queue_current", None), getattr(self, "_move_job", None)
        if espera and va is None and self.last_event:      # (el que va, también si sus fotos ya se habían copiado por adelantado: si
            va = (cola.Trabajo(dest=job[0], files=list(job[1]), eject=list(job[2]), roots=set(job[3]))      # se iba la luz, nadie lo
                  if job and job[0] == self.last_event else cola.Trabajo(dest=Path(self.last_event)))      # nombraba)
        cola.guardar(self._queue_file(), [*self.night_queue, *cola.para_reintentar(getattr(self, "_queue_results", None) or []),
                                          *mas, *espera], va)

    def _resume_at(self, ev: Path):
        """El paso por el que sigue esa carpeta (None: terminada, o sin fotos)."""
        return (resume_step(ev, self.steps_off) or (None,))[0]

    def _queue_restore(self) -> None:
        """Al abrir: la cola que quedó guardada vuelve EN PAUSA (no arranca sola): el evento que iba sigue desde el paso
        que le falta (o copiando lo que quede en su memoria) y luego los que esperaban."""
        from rawflow import cola
        actual, rest = cola.cargar(self._queue_file())
        if actual is None and not rest:
            return
        sin = 0                                    # fotos por copiar cuya memoria no está puesta
        try:
            cur = cola.retomar(actual, self._resume_at)
            sin = len(cola.preparar(cur, self._resume_at)[1]) if cur is not None else 0
        except Exception:  # noqa: BLE001
            cur = None
        jobs = ([cur] if cur is not None else []) + rest
        if not jobs:
            cola.guardar(self._queue_file(), [])
            return
        self.night_queue = jobs
        self._queued_keys |= cola.claves(jobs)
        self._queue_paused = True
        n = len(jobs)
        self._queue_note = (f"RawFlow se cerró con la cola a medias: «Seguir con la cola» hace {'los' if n > 1 else 'el'} "
                            f"{n} que falta{'n' if n > 1 else ''}"
                            + (f" (empezando por «{cur.nombre}» desde el paso {cur.start + 1}"
                               + (f": pon su memoria, {'falta 1 foto' if sin == 1 else f'faltan {sin:,} fotos'}" if sin else "")
                               + ")" if cur is not None else "")
                            + ". «Vaciar» la olvida.")
        self._log(f"Cola nocturna recuperada al abrir: {n} evento{'s' if n > 1 else ''} · "
                  + " · ".join(f"«{j.nombre}»" for j in jobs))
        self._queue_save()
        self._queue_refresh()

    def _queue_awake(self, on: bool) -> None:
        """(21-dic-2026) Mientras va la cola, el equipo no se suspende (la pantalla sí puede apagarse): cada evento lo
        mantiene despierto desde su hilo, pero entre uno y otro nadie lo hacía y Windows podía dormirse ahí."""
        if os.environ.get("RAWFLOW_SIN_APPS") == "1":
            return
        try:
            if sys.platform == "win32":
                import ctypes                      # ES_CONTINUOUS | ES_SYSTEM_REQUIRED (en el hilo de la ventana)
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x00000001 if on else 0))
            elif sys.platform == "darwin":
                old = getattr(self, "_queue_caff", None)
                if old is not None:
                    old.terminate()
                    self._queue_caff = None
                if on:
                    import subprocess
                    self._queue_caff = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
        except Exception:  # noqa: BLE001
            pass

    def _queue_refresh(self) -> None:
        p = getattr(self, "queue_panel", None)
        if p is not None:
            p.set_jobs(self.night_queue, running=getattr(self, "_queue_on", False),
                       extra=getattr(self, "_queue_note", ""))

    def _queue_left_here(self, files) -> str:
        """(23-dic-2026) El evento de la cola que no acabó (o que quitaste de ella) y del que son estas fotos; «» si de
        ninguno. Con «Autoejecutar», al acabar la cola empezaba solo OTRO evento con ellas, y las quitaba de la memoria."""
        if not self._queue_undone:
            return ""
        que = lambda f: (os.path.basename(f.path).lower(), f.size, round(f.mtime))      # noqa: E731
        estas = {que(f) for f in files}
        return next((j.nombre for j in self._queue_undone if any(que(f) in estas for f in j.files)), "")

    def _queue_forget_keys(self, menos=()) -> None:
        """Las memorias que ya no están en ningún evento de la cola (ni en `menos`) vuelven a poder salir, si siguen
        puestas."""
        from rawflow import cola
        self._queued_keys &= cola.claves([*self.night_queue, *menos])
        try:
            self._drives_changed(core.list_drives())
        except Exception:  # noqa: BLE001
            pass

    def _queue_remove(self, i: int) -> None:
        """✕ en un evento de la cola: se quita (no se borra nada; su memoria, si sigue puesta, vuelve a salir)."""
        if getattr(self, "_queue_on", False) or not (0 <= i < len(self.night_queue)):
            return
        j = self.night_queue.pop(i)
        self._queue_undone = [*self._queue_undone, j]    # (lo quitaste: que no empiece solo)
        self._log(f"Cola nocturna: quitado «{j.nombre}»")
        self._queue_save()
        if not self.night_queue:
            self._queue_paused, self._queue_note = False, ""
        self._queue_forget_keys()
        self._queue_refresh()
        self._update_summary()

    def _queue_clear(self) -> None:
        if getattr(self, "_queue_on", False) or not self.night_queue:
            return
        from rawflow.ux_dialogos import ask
        n = len(self.night_queue)
        if not ask(self, "¿Vaciar la cola?", f"Se quitan los {n} eventos de la cola nocturna." if n > 1 else
                   "Se quita el evento de la cola nocturna.", yes="Vaciar", no="Dejarla", kind="question",
                   detail="No se borra nada: las fotos siguen en sus memorias o carpetas."):
            return
        self._queue_undone = [*self._queue_undone, *self.night_queue]
        self.night_queue, self._queue_results = [], []
        self._queue_paused, self._queue_note = False, ""
        self._log("Cola nocturna: vaciada")
        self._queue_save()
        self._queue_forget_keys()
        self._queue_refresh()
        self._update_summary()

    def _queue_start(self) -> None:
        """«Empezar cola»: lo que vale para toda la cola se mira UNA vez ahora (programas, espacio para todos, la prueba
        de Imagen); luego los eventos van solos, uno detrás de otro."""
        from rawflow import cola
        if not self.night_queue or self._busy() or getattr(self, "_queue_on", False):
            return
        miss = [] if STEP_DXO in self.steps_off else self._missing_apps()
        if miss:
            from rawflow.ux_dialogos import tell
            tell(self, "Faltan programas", "Para la secuencia completa falta:\n\n• " + "\n• ".join(miss),
                 "warn", detail="Instálalos y RawFlow los detecta sola, sin reiniciar.")
            return
        self._precheck()
        need = sum(j.bytes for j in self.night_queue)
        if getattr(self, "_last_err", "") != "Cancelado.":           # (y los que esperaban de una memoria: van detrás, ver abajo)
            need += sum(f.size for q in getattr(self, "_event_queue", None) or [] for f in q[1])
        probe = Path(self.base_dir)
        while not probe.exists() and probe.parent != probe:
            probe = probe.parent
        try:
            free = shutil.disk_usage(probe).free
        except OSError:
            from rawflow.ux_dialogos import tell
            tell(self, "No encuentro el disco de destino", f"No se pueden crear las carpetas de la cola en:\n\n"
                 f"{self.base_dir}", "error", detail="Ese disco no está conectado: conéctalo (RawFlow crea ahí los eventos).")
            return
        want = need * SPACE_FACTOR + SPACE_MARGIN
        if need and free < want:
            drive = str(probe.anchor or probe)
            from rawflow.ux_dialogos import ask
            if not ask(self, f"No hay espacio para toda la cola en {drive}",
                       f"Fotos RAW de la cola: {core.human_size(need)}  ·  ocuparán ~{core.human_size(want)}\n"
                       f"Libre ahora: {core.human_size(free)}  ·  faltan ~{core.human_size(want - free)}",
                       yes="Empezar igualmente", no="No empezar", kind="warn",
                       detail="Si el disco se llena, la cola se para ahí (lo ya hecho se queda). Libera espacio: por "
                              "ejemplo, pasa a otro disco los eventos ya entregados."):
                return
        if not self._imagen_trial_ok(sum(j.n for j in self.night_queue)):
            return
        # (23-dic-2026, revisión) los demás eventos de una memoria que se paró en el primero: se olvidaban, con sus fotos ya sacadas
        self.night_queue += [cola.Trabajo(dest=d, files=list(fs), eject=list(ej), roots=set(r), origen="de la misma memoria")
                             for d, fs, ej, r in self._waiting_events()]
        self._event_queue = []
        if not getattr(self, "_queue_paused", False) or not getattr(self, "_queue_results", None):
            self._queue_results, self._queue_t0 = [], time.time()
            self._queue_total = len(self.night_queue)
        else:                                      # (sigue tras una pausa: cuenta con los de antes)
            self._queue_total = len(self._queue_results) + len(self.night_queue)
        self._queue_on, self._queue_paused, self._queue_note = True, False, ""
        self._queue_undone = []
        self._queue_shutdown = False
        self._queue_awake(True)
        self._log("=== COLA NOCTURNA: " + cola.cabecera(self.night_queue) + "  —  "
                  + " · ".join(f"«{j.nombre}»" for j in self.night_queue))
        self._queue_refresh()
        if getattr(self, "queue_btn", None) is not None:
            self.queue_btn.hide()
        self._queue_next()

    def _queue_next(self) -> None:
        """El siguiente evento de la cola (o el resumen, si no queda ninguno)."""
        from rawflow import cola
        if not getattr(self, "_queue_on", False):
            return
        if self._busy():                           # (no debería pasar: se mira otra vez en 2 s)
            QTimer.singleShot(2000, self, self._queue_next)
            return
        if not self.night_queue:
            self._queue_end()
            return
        job, why, sueltas = self.night_queue.pop(0), "", []
        try:                                       # (23-dic-2026) sin la memoria de alguna de sus fotos no se empieza:
            job, faltan, sueltas = cola.preparar(job, self._resume_at, self._pend_no)      # salía medio evento, sin decirlo
            if faltan:
                aqui = all(core.card_there(f) for f in faltan)       # (su memoria o su disco sí está)
                why = cola.faltan_text(len(faltan), cola.total(job), Path(faltan[0].path).parent.name if aqui else "")
            elif core.too_many_gone(len(sueltas), cola.total(job)):
                why = (f"{len(sueltas):,} de sus {cola.total(job):,} fotos ya no están en su sitio (¿las borraste o las "
                       "moviste?): «Reintentar» sigue sin ellas")
                job = cola.sin(job, sueltas)
        except Exception as e:  # noqa: BLE001  (un evento raro no para la cola)
            why = core.error_text(e)
        self._queue_current, self._event_queue, self._queue_sueltas = job, [], len(sueltas)
        i = len(self._queue_results) + 1
        if why:
            self._queue_results.append(cola.Resultado(job.nombre, str(job.dest), False, paso=STEPS[0][0], paso_i=0,
                                                      error=why, trabajo=job))
            self._log(f"    ⚠ Cola nocturna: «{job.nombre}»: {why}. Sigo con el siguiente")
            if (Path(job.dest) / core.MOVE_JOB).is_file():     # (se cortó copiando: al acabar la cola, a mano)
                self._remember_pending(Path(job.dest), 0)
            self._queue_current = None
            QTimer.singleShot(200, self, self._queue_next)
            return
        if sueltas:
            una = len(sueltas) == 1
            self._log(f"    ⚠ «{job.nombre}»: {'1 foto' if una else f'{len(sueltas):,} fotos'} de la cola ya no "
                      f"{'está en su memoria o carpeta (¿la' if una else 'están en su memoria o carpeta (¿las'} borraste?): "
                      f"el evento sigue sin {'ella' if una else 'ellas'}")
        self._log(f"Cola nocturna: evento {i} de {self._queue_total}: «{job.nombre}»")
        self._queue_save()                         # (el que va, aparte: si RawFlow se cae, se sigue por él)
        self._queue_refresh()
        self._queue_job_t0 = time.time()
        self._run(Path(job.dest), job.files, [m for m in job.eject if os.path.exists(m)], job.start, copy_roots=job.roots)
        nxt = f" · después: «{self.night_queue[0].nombre}»" if self.night_queue else " · es el último"
        msg = f"Cola nocturna · evento {i} de {self._queue_total}{nxt}"
        try:
            if not self.runscreen._banner_txt or not self.runscreen._banner_on:
                self.runscreen.set_banner(msg, "info")
                QTimer.singleShot(15_000, self, lambda m=msg: self.runscreen._banner_txt == m
                                  and self.runscreen.set_banner(""))
        except Exception:  # noqa: BLE001
            pass

    def _queue_after(self, event: str, err: str, summary: dict) -> None:
        """Acabó un evento de la cola: se apunta y sigue el siguiente. Para TODA la cola solo «Cancelar» (lo que queda,
        en pausa) y el disco lleno (los siguientes fallarían igual)."""
        from rawflow import cola
        job, self._queue_current = getattr(self, "_queue_current", None), None
        r = self._queue_result(event, err, summary, job, getattr(self, "_queue_job_t0", time.time()),
                               getattr(self, "_queue_sueltas", 0))
        self._queue_results.append(r)
        self._queue_save()
        why = cola.parar(err)
        if why == "cancelada":
            self._queue_on, self._queue_paused, self._queue_shutdown = False, bool(self.night_queue), False
            self._queue_awake(False)
            if self.night_queue:
                self._queue_note = (f"En pausa: cancelaste «{r.nombre}». «Seguir con la cola» hace los que quedan; "
                                    "«Reintentar» sigue ese desde donde se quedó.")
                self._log(f"Cola nocturna: en pausa (cancelado «{r.nombre}»); quedan {len(self.night_queue)}")
                self._queue_refresh()
                self._update_summary()
                return
            self._queue_end()
            return
        if why == "disco lleno":
            for j in self.night_queue:
                self._queue_results.append(cola.Resultado(j.nombre, str(j.dest), False, error="el disco se llenó antes",
                                                          no_empezado=True, trabajo=j))
            self.night_queue = []
            self._queue_end()
            return
        if self.night_queue:
            QTimer.singleShot(cola.ESPERA_ENTRE, self, self._queue_next)
        else:
            self._queue_end()

    def _queue_result(self, event, err: str, summary: dict, job, t0: float, sueltas: int = 0):
        """Cómo acabó un evento, para el resumen de la cola."""
        from rawflow import cola
        fs = summary.get("failed_step", 0) if err else 0
        fs = fs if isinstance(fs, int) and 0 <= fs < len(STEPS) else len(STEPS) - 1
        n, que = result_count(Path(event), self.steps_off) if not err else (0, "fotos finales")
        mal, idas = summary.get("sin_copiar") or (0, 0)       # (23-dic-2026) las que el paso 1 no pudo copiar
        avisos = list(summary.get("avisos", []) or [])
        return cola.Resultado(Path(event).name, str(event), not err, error=err or "", paso=STEPS[fs][0] if err else "",
                              paso_i=fs, fotos=n, que=que, segundos=time.time() - t0, avisos=len(avisos), textos=avisos,
                              trabajo=job, sueltas=max(sueltas, idas), ilegibles=mal)     # (son las mismas: salían dobles)

    def _queue_settle(self, ev: Path, err: str, summary: dict) -> None:
        """(23-dic-2026) Seguiste a mano («Reintentar») uno de la cola en pausa. Si acabó bien, ya no espera en ella, y el resumen
        no lo da por cancelado; si se paró en otro paso, seguirá por ese."""
        from dataclasses import replace
        from rawflow import cola
        if not self.night_queue and not self._queue_results:
            return
        fs, mio = summary.get("failed_step", 0), lambda j: cola.mismo(j.dest, ev)
        if err:
            self.night_queue = [replace(j, files=[], eject=[], start=fs) if mio(j) and isinstance(fs, int) and fs > 0 else j
                                for j in self.night_queue]
        else:
            quedaban = len(self.night_queue)
            self.night_queue = [j for j in self.night_queue if not mio(j)]
            self._queue_results = [self._queue_result(ev, "", summary, r.trabajo, getattr(self, "_run_t0", None) or time.time())
                                   if not r.ok and cola.mismo(r.carpeta, ev) else r for r in self._queue_results]
            n = len(self.night_queue)
            if quedaban and not n:                 # era el último que esperaba: la cola acabó
                self._queue_end()
                return
            if n != quedaban and self._queue_note:
                self._queue_note = ("En pausa: «Seguir con la cola» hace " + ("el que queda." if n == 1 else f"los {n} que quedan."))
        self._queue_save()
        self._queue_refresh()
        self._update_summary()

    def _queue_end(self) -> None:
        """Fin de la cola: el resumen de la mañana (registro, «ultima_cola.txt», aviso y su tarjeta) y, si se pidió y
        todo acabó bien, apagar la PC."""
        from rawflow import cola
        res, t0, t1 = list(getattr(self, "_queue_results", [])), getattr(self, "_queue_t0", time.time()), time.time()
        self._queue_on, self._queue_paused, self._queue_note = False, False, ""
        self._queue_results = []
        self._queue_awake(False)
        retry = cola.para_reintentar(res)
        self._queue_save(retry)                    # (hasta que contestes al resumen: si se cierra antes, siguen en la cola)
        # (lo que quedó sin copiar en la memoria de uno ya hecho —una foto ilegible— entraba en el evento de la siguiente)
        self._used |= {k for r in res if r.ok and r.trabajo for k in core.own_cards(r.trabajo.keys, r.trabajo.files)
                       if not core._is_folder(k)}
        self._queue_undone = retry                 # (23-dic-2026) sus memorias no empiezan otro evento solas; y hasta que
        self._queue_forget_keys(retry)             # contestes al resumen, ni se enseñan
        self._queue_refresh()
        self._update_summary()
        if not res:
            return
        titulo, lineas, pie = cola.resumen(res, t0, t1)
        self._log(f"=== {titulo}" + (f"  ·  {pie}" if pie else ""))
        for ln in lineas:
            self._log("    " + ln)
        try:
            (self.LOG.parent / "ultima_cola.txt").write_text(
                time.strftime("%Y-%m-%d %H:%M  ") + cola.texto(res, t0, t1) + "\n", encoding="utf-8")
        except OSError:
            pass
        all_ok = all(r.entero for r in res)
        self._queue_last = res
        self._notify_done(all_ok, titulo, pie or "\n".join(lineas[:3]))
        if getattr(self, "_queue_shutdown", False):
            self._queue_shutdown = False
            if all_ok:
                self._save_later(titulo, "\n".join(lineas), "ok", pie)      # (23-dic-2026) la PC se apaga: el resumen, al abrir
                self._off_due = True
                QTimer.singleShot(4000, self, lambda: self._off_due and self._shutdown_when_idle())
                return
            self._log(f"    ⚠ «Apagar {self.monbtn.PC} al terminar»: NO se apaga porque no todos los eventos acabaron "
                      "bien (el resumen se queda en pantalla para reintentar).")
        if os.environ.get("RAWFLOW_SIN_APPS") == "1":     # (pruebas: sin tarjetas que esperen un clic: «Cerrar»)
            self._queue_save()
            if retry:
                self._offer_pending()
                self._queue_forget_keys()
            return
        from rawflow.ux_dialogos import ask, tell
        body = "\n".join(lineas)
        if retry:
            n = len(retry)
            if ask(self, titulo, body, yes=("Reintentar el que no acabó" if n == 1 else f"Reintentar los {n} que no acabaron"),
                   no="Cerrar", kind="warn", detail=(pie + "\n" if pie else "") + "Cada uno sigue desde donde se "
                   "quedó. El resumen también está en «ultima_cola.txt» (⚙ › Soporte › Datos de RawFlow)."):
                self.night_queue = retry
                self._queued_keys |= cola.claves(retry)
                self._queue_refresh()
                self._queue_start()
            else:                                  # (23-dic-2026) «Cerrar»: el que no acabó queda a mano en «Reintentar»;
                self._queue_save()
                self._offer_pending()              # hasta cerrar y abrir RawFlow no había cómo seguirlo
                self._queue_forget_keys()
        else:
            tell(self, titulo, body, "ok" if all_ok else "warn", detail=pie)

    def _imagen_trial_ok(self, n_fotos: int) -> bool:
        """(18-dic-2026, «prevenir errores») Imagen con su app y, según lo último que anotó, en PRUEBA sin fotos
        suficientes para este evento: Imagen editaría todo y luego no dejaría descargar (el paso 4 se pararía tras
        subir y editar). Se avisa antes de empezar y se ofrece «Editar con RawFlow». Solo avisa: el dato puede ser
        viejo (si ya activaste un plan, «Seguir con Imagen»). True = se empieza."""
        if (STEP_IMG in self.steps_off or editor() == "rawflow" or core.SYSTEM != "Windows" or self._imagen_key()
                or not n_fotos):
            return True
        try:
            from rawflow import imagen_win
            p = imagen_win.plan()
        except Exception:  # noqa: BLE001
            return True
        # (22-dic-2026) a Imagen solo van las buenas: con 1,000 de prueba y 1,044 RAW avisaba, y tras la Selección eran 682.
        # Con prudencia: la parte MAYOR que quedó en tus últimos eventos (si no alcanza ni así, se pregunta)
        suben = n_fotos
        if self._review_expected():
            from rawflow import timing
            hechos = timing.kept_history()[-timing.KEEP_LAST:]
            if hechos and n_fotos > timing.GRANDE:
                suben = min(n_fotos, int(-(-n_fotos * max(g / k for k, g in hechos) // 1)))
        if not p or not p.get("prueba") or p.get("quedan") is None or p["quedan"] >= suben:
            return True
        self._stop_countdown()
        from rawflow.ux_dialogos import choose
        tot = f" de {p['total']:,}" if p.get("total") else ""
        menos = f" (hasta {suben:,} tras la Selección IA)" if suben < n_fotos else ""
        r = choose(self, "Imagen AI: la prueba no alcanza",
                   f"Según Imagen (el {p['cuando'].strftime('%d-%m %H:%M')}) tu cuenta está en PRUEBA y quedan "
                   f"{p['quedan']:,}{tot} fotos; este evento trae {n_fotos:,}{menos}.\n\n"
                   "Imagen las editaría pero no dejaría descargarlas, y el evento se pararía en el paso 4.",
                   yes="Editar con RawFlow", extra="Seguir con Imagen", no="No empezar", kind="warn",
                   detail="«Seguir con Imagen» si ya activaste un plan: el dato se actualiza en la próxima descarga.")
        if r == "yes":
            self._menu_editor(True)
            return True
        if r == "extra":
            self._log("Imagen en prueba sin fotos suficientes, según su último aviso: sigo con Imagen (elegido).")
            return True
        self.status.setText("Imagen AI: la prueba no alcanza para este evento. Activa un plan o usa «Editar con RawFlow».")
        return False

    # ------------------------------------------------------------ solo Selección IA, en el sitio (7-dic-2026)
    def _cull_wanted(self) -> bool:
        """Selección encendida, DxO apagado y TODO lo elegido arrastrado (carpetas o fotos sueltas): se analiza donde
        está, sin carpeta de evento. Con una memoria elegida, el evento normal (Mover + Selección)."""
        from rawflow import descartar
        keys = [k for k, c in self.cards.items() if c.selected]
        return (bool(keys) and all(k in self.dropped for k in keys)
                and descartar.only_selection(self.steps_off, bool(getattr(self, "sel_engine", "x"))))

    def _start_cull(self, sel=None):
        from rawflow import descartar, seleccion
        cull = getattr(self, "cull", None)
        if cull is not None and cull.isRunning():
            return
        self._stop_countdown()
        if sel is None:
            sel = {k: self.dropped[k] for k, c in self.cards.items() if c.selected and k in self.dropped}
        if not seleccion.engine(quick=True):
            self.status.setText("La Selección IA no está disponible en este equipo.")
            return
        n = descartar.count(sel)
        if not n:
            self.status.setText("No hay fotos (RAW o JPG) en lo arrastrado.")
            return
        self._log(f"=== SOLO SELECCIÓN IA en el sitio ({n} fotos): " + " · ".join(sel)[:300])
        self._scene_fade()                         # (14-dic-2026) del lobby al análisis: fundido, no salto
        self.cull = descartar.CullWorker(sel, self)
        self.cull.status.connect(self.status.setText)
        self.cull.status.connect(self._log_status)
        self.cull.progress.connect(self.cullview.set_progress)
        self.cull.begin.connect(self.cullview.start)
        self.cull.begin.connect(lambda *_: self._sync_actions())
        self.cull.seen.connect(self.cullview.add)
        self.cull.grande.connect(self.cullview.pon_grande)
        self.cull.finished_cull.connect(self._cull_done)
        for w in (self.go, self.retry, self.new_btn, self.open_btn, self.bad_btn):
            w.hide()
        self.cancel.setText("Cancelar")
        self.cancel.show()
        self.status.setText(f"Selección IA: analizando {n:,} fotos en su carpeta…")
        self.detail.setText("")
        self.cull.start()

    def _cull_done(self, res: dict, err: str):
        from rawflow import descartar, seleccion
        self.cullview.finish(res, err)
        self.cancel.hide()
        self.go.setVisible(not self.sel_mode())
        for key in list(self.dropped):             # hecho: sus tarjetas sobran (si vuelves a arrastrar, no repite)
            if key in self.cards and self.cards[key].selected and not err:
                self.dropped.pop(key, None)
                self._remove_drive(key)
        self._update_summary()                     # (antes del resultado: si no, lo tapaba «Conecta una memoria…»)
        lines = [f"«{Path(f).name}»: {b:,} buenas · {d:,} a «{descartar.DIR_NAME}»" for f, b, d in res.get("carpetas", [])]
        for ln in lines:
            self._log("    " + ln)
        b, d = res.get("buenas", 0), res.get("descartadas", 0)
        if err:
            self._log(f"    Selección IA en el sitio: {err}")
            self.status.setText(("Cancelado. " if err == "Cancelado." else f"⚠ {err} · ")
                                + (f"Hechas: {b:,} buenas · {d:,} descartadas." if lines else "No se movió ninguna foto."))
        else:
            self.status.setText(f"✓ Selección IA: {b:,} buenas · {d:,} en «{descartar.DIR_NAME}»"
                                + (f" ({seleccion.summary(res.get('motivos', {}))})" if d else "")
                                + f" · {res.get('segundos', 0) / 60:.1f} min")
        self.detail.setText("  ·  ".join(lines)[:400] + ("  ·  Ninguna se borra: el motivo de cada una está en "
                                                          "«motivos.txt»." if d else ""))
        if d and not err:                          # se abre la «Descartadas» (la primera, si hay varias)
            for f, _b, dd in res.get("carpetas", []):
                if dd:
                    isla = getattr(self, "isla", None)      # (1-ene-2027: el Explorador se abría encima de lo que se está enseñando)
                    (isla.abre_al_acabar if isla is not None else core.reveal_in_file_manager)(Path(f) / descartar.DIR_NAME)
                    break
        # (7-dic-2026, «aplica todo», mejora 5) «Revisar descartadas»: cada una al lado de la buena de su momento
        self._cull_folders = [Path(f) for f, _b, dd in res.get("carpetas", []) if dd]
        if self._cull_folders:
            self.bad_btn.setText(f"Revisar descartadas ({d:,})")
            anim.reveal(self.bad_btn)
        self._sync_actions()

    def _event_gone(self) -> bool:
        """(23-dic-2026) «Reintentar», y la carpeta del evento no está: su disco se desconectó, o la moviste. Se dice; antes
        hacía otra con el mismo nombre y seguía ahí con lo que quedaba en la memoria (el evento, partido en dos)."""
        ev = Path(self.last_event)
        if ev.is_dir():
            return False
        if core.disk_there(ev):
            otra = core.event_renamed(ev, self._move_job[1]) if self._move_job_mine() else ev
            if otra != ev:                           # le cambiaste el nombre con el paso 1 a medias: es esa
                self.last_event, self._move_job = otra, (otra, *self._move_job[1:])
                return False
            if self.failed_step == 0:                # ¿se paró antes de crearla? (ninguna foto salió de su memoria)
                faltan = (core.photos_left(*self._move_job) or ((), ()))[1] if self._move_job_mine() else ()
                if not any(core.card_there(f) for f in faltan):
                    return False
        self.status.setText("⚠ " + event_gone_text(ev).replace("\n", " "))
        return True

    def _retry(self):
        if not self.last_event or self._event_gone():
            return
        if getattr(self, "countdown_left", 0):     # (23-dic-2026, revisión) con la cuenta atrás de otra memoria en marcha: a esa le toca
            self.countdown_left = 0                # después; seguía por debajo, se gastaba, y esa boda no se hacía
            self.cancel.setText("Cancelar")
            self.autorun_keys = tuple(k for k in self.autorun_keys if self._pend_cards.get(k, (None, 0))[0] == self.last_event)
        if (getattr(self, "_event_queue", None) and getattr(self, "_last_err", "") == "Cancelado."
                and Path(self.last_event).name != getattr(self, "_run_name", "")):
            self._event_queue = self._waiting_events()      # (los de una memoria que cancelaste no empiezan solos detrás de otro)
        if self.failed_step == 0:
            # Se detuvo (o lo cancelaste) MOVIENDO: seguir con las fotos que aún están en la memoria o en la carpeta.
            # Antes el reintento daba el paso 1 por hecho con las que ya había y el evento seguía con la mitad.
            # (23-dic-2026) también si RawFlow se cerró a mitad: la lista está en la carpeta del evento
            sabe = (Path(self.last_event) / core.MOVE_JOB).is_file() or self._move_job_mine()
            job = core.move_job_left(self.last_event) or self._move_job_here()
            if job is not None:
                left, lost, eject, roots = job
                if lost and not self._go_without(lost, left):
                    return
                if left:
                    self._run(self.last_event, left, eject, 0, copy_roots=roots)
                    return
                core.move_job_done(self.last_event)      # decidido: el paso 1 ya no las espera
            elif sabe:                                   # se cerró justo al acabar de copiar: no falta ninguna
                step = self._resume_at(self.last_event)
                if step:
                    self._run(self.last_event, [], [], step)
                    return
        self._run(self.last_event, [], [], self.failed_step)

    def _move_job_here(self):
        """La lista del paso 1 que se paró en esta sesión (si no se pudo guardar en la carpeta: disco lleno)."""
        return core.photos_left(*self._move_job) if self._move_job_mine() else None

    def _move_job_mine(self) -> bool:
        job = getattr(self, "_move_job", None)
        return bool(job) and job[0] == self.last_event

    def _go_without(self, lost, left=()) -> bool:
        """(23-dic-2026) Faltan fotos por copiar y no se ven: ¿seguir sin ellas? (antes seguía sin más y el evento salía a
        medias; las fotos siguen en la memoria, pero parecía todo hecho). Con su memoria puesta es que las borraste o las
        moviste: «ponla» no servía de nada."""
        from rawflow.ux_dialogos import ask
        n, ev = len(lost), self.last_event.name
        una = n == 1
        if not core.card_missing(left, lost):
            if ask(self, core.segun(n, "Ya no [está|están] {n} foto[s]"),
                   core.segun(n, "Su memoria está puesta y [esa foto ya no está|esas fotos ya no están] en ella: ¿[la|las] borraste "
                                 "o [la|las] moviste?\n\nSi [la|las] moviste, devuélve[la|las] a su sitio y pulsa otra vez "
                                 "«Reintentar»."),
                   yes=core.segun(n, "Seguir sin [ella|ellas]"), no="Voy a mirarlo", kind="warn",
                   detail=("Las demás sí se copian. " if left else "")
                   + core.segun(n, "Si sigues sin [ella|ellas], no [estará|estarán] en las fotos finales ni en la presentación.")):
                return True
            self.pending_msg = (core.segun(n, "⚠ {n} foto[s] de ") + f"«{ev}» " + core.segun(
                n, "ya no [está|están] en su memoria: si [la|las] moviste, devuélve[la|las] y pulsa Reintentar."))
            self.status.setText(self.pending_msg)
            return False
        if ask(self, "Falta 1 foto por copiar" if una else f"Faltan {n:,} fotos por copiar",
               f"«{ev}» se cortó mientras copiaba, y la memoria con " + ("esa foto" if una else "esas fotos")
               + f" no está puesta (o ya no {'la' if una else 'las'} tiene).\n\nPonla y pulsa otra vez «Reintentar»: se "
                 "copian solo las que faltan.",
               yes="Seguir sin ella" if una else "Seguir sin ellas", no="Voy a ponerla", kind="warn",
               detail=("Las de la otra memoria sí se copian. " if left else "")
               + "Si sigues sin ellas, no estarán en las fotos finales ni en la presentación (siguen en su memoria)."):
            return True
        # (24-dic-2026: guardado, que se quede. El siguiente aviso del vigilante de memorias lo cambiaba por el de antes al momento)
        self.pending_msg = f"⚠ Pon la memoria y pulsa Reintentar: {'falta 1 foto' if una else f'faltan {n:,} fotos'} de «{ev}»."
        self.status.setText(self.pending_msg)
        return False

    # ------------------------------------------------------------ evento a medias
    def _remember_pending(self, ev: Path, step):
        """Guarda el evento que se detuvo (y en qué paso) para poder retomarlo aunque RawFlow se cierre;
        si ese evento termina bien, se olvida."""
        self.pending_msg = ""
        try:
            quedan = [x for x in pending_list(self.settings) if x[0] != str(ev)        # (ni los que borraste o renombraste)
                      and (Path(x[0]).is_dir() or not core.disk_there(x[0]))]
            pending_store(self.settings, quedan + ([(str(ev), int(step))] if step is not None else []))
        except Exception:  # noqa: BLE001
            pass

    def _offer_pending(self):
        """Al abrir RawFlow: si un evento quedó a medias, botón «Reintentar «evento» desde el paso N»."""
        self._ofrecer = self._busy()               # (al cerrar el resumen de la cola ofrecía el que ya estaba en marcha: al acabar ese)
        if self._ofrecer:
            return
        ev, step = next(((Path(p), s) for p, s in reversed(pending_list(self.settings))      # (el último que siga ahí)
                         if p.strip(". ") and Path(p).is_dir() and 0 <= s < len(STEPS)), (None, 0))
        if ev is None:
            return
        try:                                              # (7-dic-2026) guardado con Selección 2 · DxO 3: desde DxO
            if int(self.settings.value("pasos_version", 2) or 2) < 3:
                if step == STEP_SEL:
                    step = STEP_DXO
                    self.settings.setValue("pendiente_paso", step)
                self.settings.setValue("pasos_version", 3)
        except (TypeError, ValueError):
            pass
        self.last_event, self.failed_step = ev, step
        self._offered_drop = None
        self.retry.setText(f"Reintentar «{ev.name}» desde el paso {step + 1}")
        self._retry_full = None                    # (texto nuevo, como en _offer_event)
        anim.reveal(self.retry)
        self.pending_msg = (f"«{ev.name}» quedó a medias en «{STEPS[step][0]}». "
                            + ("Pon su memoria y pulsa Reintentar: copia las que faltan y sigue." if step == 0 else
                               "Pulsa Reintentar para seguir donde se quedó."))
        self._mark_pending(list(self.results))     # (su memoria ya estaba puesta al abrir RawFlow)
        if self._pending_n():
            self._update_summary()                 # («Seguir el evento» en el botón grande)
        self.status.setText(self._pending_here() or self.pending_msg)

    def _copy_roots(self, dest: Path) -> set:
        """Carpetas arrastradas de OTRO disco: sus fotos se COPIAN (el original se queda donde estaba). Las del mismo
        disco se mueven (instantáneo, sin ocupar el doble). (23-dic-2026) Las de otro EVENTO («Proyecto nuevo» con sus fotos) se
        copian siempre: se movían, y ese evento se quedaba sin sus originales."""
        probe = Path(dest)
        while not probe.exists() and probe.parent != probe:
            probe = probe.parent
        # (23-dic-2026) y la misma letra: el disco viejo clonado al cambiar de SSD conserva el número (en Windows, st_dev), se
        # daba por el mismo, y su carpeta se movía al evento: el respaldo se quedaba sin sus RAW
        disco = lambda x: (os.stat(x).st_dev, os.path.splitdrive(os.path.realpath(x))[0].lower())     # noqa: E731
        try:
            dev = disco(probe)
        except OSError:
            return set(self.dropped)
        out = set()
        de_evento = lambda x: any(event_root(q) is not None for q in (Path(x), *list(Path(x).parents)[:2]))   # noqa: E731
        for key, paths in self.dropped.items():
            try:
                if any(disco(x) != dev or de_evento(x) for x in paths):
                    out.add(key)
            except OSError:
                out.add(key)
        return out

    def _mira_obras(self) -> None:
        """Cada segundo, mientras un evento espera: ¿ya acabó ⚙ › Programas?"""
        job = self._tras_obras
        if job is None:
            return
        pg = self.programs_page
        if pg is not None and pg.en_obras():
            QTimer.singleShot(1000, self, self._mira_obras)
            return
        self._tras_obras, self._next_due = None, False
        self._run(*job)

    def _run(self, event: Path, files, eject, start: int, copy_roots=(), premoved: bool = False):
        if self.pipe is not None and self.pipe.isRunning():   # un doble clic no arranca el mismo evento dos veces
            return
        # (30-dic-2026, auditoría) con «Actualizar» o «Instalar» de ⚙ › Programas a medias se podía empezar un evento (o empezaba solo, al meter la
        # memoria): a mitad de él, el instalador cerraba Imagen o cambiaba Arams. Ahora espera a que acabe y sigue él solo
        pg = getattr(self, "programs_page", None)
        obras = pg.en_obras() if pg is not None else ""
        if obras:
            nuevo, self._tras_obras = self._tras_obras is None, (event, files, eject, start, copy_roots, premoved)
            self._next_due = True
            self.status.setText(f"«{Path(event).name}» empieza solo en cuanto termine {obras} (⚙ › Programas).")
            if nuevo:
                self._log(f"«{Path(event).name}» espera a que termine {obras}")
                QTimer.singleShot(1000, self, self._mira_obras)
            return
        self.last_event = event
        self._offered_drop = None
        self._next_due = False
        # (23-dic-2026) si es uno de los que esperaban (se paró el primero y seguiste tú con su carpeta), ya no espera: al
        # terminar volvía a empezar desde cero y fallaba, con sus fotos ya entregadas
        self._event_queue = [q for q in getattr(self, "_event_queue", None) or [] if q[0] != event]
        # (24-dic-2026) desde dónde se abre la pantalla de proceso: el botón que lo empieza (antes de que se esconda)
        b = next((b for b in (self.retry, self.go) if b.isVisible() and (b.underMouse() or b.hasFocus())), self.go if self.go.isVisible() else self.retry)
        desde = QPointF(b.mapToGlobal(b.rect().center())) if self.isVisible() and b.isVisible() else None
        if self._off_box is not None:              # (23-dic-2026) la PC se iba a apagar en unos segundos
            self._shutdown_abort(f"empieza «{Path(event).name}»")
            self._off_wish = True
        if self._off_due:                          # …o iba a hacerlo: al acabar este (en su pantalla sale encendido)
            self._off_due, self._off_wish = False, True
            self._log(f"    «Apagar {self.monbtn.PC} al terminar»: empieza otro evento; se apaga al acabar ese.")
        box, self._aviso_box = self._aviso_box or (None, []), None
        try:
            if box[0] is not None and box[0].isVisible():      # la tarjeta del anterior, sin leer: al acabar este
                self._avisos_antes = [*box[1], *self._avisos_antes]
                box[0].close()
        except RuntimeError:
            pass
        if event.is_dir():
            core.migrate_event_layout(event)           # evento de antes de 4.15: carpetas 1-5 (solo renombra)
        separadas = False
        if files:
            self.run_n, self.run_bytes = len(files), sum(f.size for f in files)
            self._move_job = (event, list(files), list(eject), set(copy_roots))   # por si se para moviendo (_retry)
            try:                            # reintento del paso 1: las que ya se movieron antes también son del evento
                raw = folders(event)[0]
                if raw.is_dir():
                    names = {os.path.basename(f.path).lower() for f in files}
                    hechas = core.delivered(event)     # (23-dic-2026: menos las que un evento terminado ya entregó)
                    ya = [p for p in raw.iterdir()
                          if p.suffix.lower() in core.RAW_EXTENSIONS and p.name.lower() not in names
                          and p.stem.lower() not in hechas and not core.is_named_dng(p)]
                    self.run_n += len(ya)
                    self.run_bytes += sum(p.stat().st_size for p in ya)
            except OSError:
                pass
        else:                               # reintento: contar lo que ya está en la carpeta
            rs = core.good_raws(event)      # sueltas en «1 Original» o ya en «Fotos buenas» (si no, salían «0 fotos»)
            self.run_n, self.run_bytes = len(rs), 0
            # (23-dic-2026, revisión) ya separadas, `run_n` son las buenas: se descontaban otra vez las malas de siempre
            # (20 recuperadas: «3 min» por 1 h 06) y la Selección IA no tiene nada que mirar
            separadas = bool(rs) and all(p.parent.name == core.GOOD_SUBFOLDER for p in rs)
            if not rs and core.delivered_finals(event):    # (23-dic-2026) recuperadas de un evento terminado: solo tienen DNG
                rs, separadas = core.pending_dngs(event), True      # (salía «0 fotos · terminando…» todo el rato)
                self.run_n = len(rs)
            for p in rs:
                try:
                    self.run_bytes += p.stat().st_size
                except OSError:
                    pass
        # (20-dic-2026, nº 101) ¿el paso 1 copia de un disco y no de una tarjeta? Se aprende aparte al terminar
        self._run_disk = bool(files) and self._disk_bytes(files) * 2 > max(1, self._copy_bytes(files))
        est = self.estimator.estimate_event(event if not files else None, self.run_n, self.run_bytes, start,
                                            move_bytes=self._copy_bytes(files) if files else None,
                                            disk_bytes=self._disk_bytes(files) if files else 0,
                                            review=self._review_expected() and not separadas, off=set(self.steps_off))
        if separadas:
            est[STEP_SEL] = 0.0
        est = self._apply_off(est, self.run_n, max(start, STEP_SEL + 1) if separadas else start)
        self._left_mode("run")
        self.timepanel.off = effective_off(self.steps_off)
        try:                                           # (20-dic-2026, nº 129) los pasos ya hechos, con su tiempo
            past = past_step_times(self.LOG, str(event)) if start else {}
        except Exception:  # noqa: BLE001
            past = {}
        self.timepanel.begin_run(est, start, past)
        self.clock.start()
        for i, p in enumerate(self.pills):
            p.set_note("", "")
            p.set("done" if i < start else "wait")
        from rawflow import live as _live
        _live.clear_checks()                      # el panel COMPROBADO empieza limpio en cada evento
        if self.steps_off:
            self._log("    Pasos desactivados: " + ", ".join(STEPS[k][0] for k in sorted(self.steps_off)))
        self._run_start = start                    # (21-dic-2026) desde qué paso empezó (para comparar con el anterior)
        self._run_had = core.delivered_finals(event)       # (y cuántas tenía ya entregadas: un segundo pase no es un evento entero)
        self._queue_save()                         # (si la memoria traía varios eventos: este y los que esperan)
        self.pipe = Pipeline(event, files, self.dxo_path, self.preset, eject, start, self, off=self.steps_off,
                             copy_roots=copy_roots)
        self.pipe.premoved = premoved                  # (4.65) su paso 1 ya se hizo mientras iba el evento anterior
        self.pipe.step.connect(self._on_step)
        self.pipe.status.connect(self.status.setText)
        self.pipe.detail.connect(self.detail.setText)
        self.pipe.progress.connect(self._on_progress)
        self.pipe.finished_all.connect(self._on_finished)
        self.pipe.ejected.connect(self._eject_toast)
        self.pipe.check.connect(self._on_check)
        self.pipe.review.connect(self._review_during_event)
        self.pipe.closing_soon.connect(self._closing_soon)   # (4.81, mejora 54) aviso antes de cerrar tus programas
        self.pipe.review_ui = True
        self.pipe.status.connect(self.runscreen.set_status)
        self.pipe.detail.connect(self.runscreen.set_detail)
        self.pipe.progress.connect(self.runscreen.set_step_frac)
        self.pipe.status.connect(self._log_status)
        self.pipe.detail.connect(self._log_detail)
        self.pipe.detail.connect(self._banner_from_detail)
        self.pipe.step.connect(self._log_step)
        self.pipe.finished_all.connect(self._log_end)
        self._log(f"=== EVENTO {event}  ({self.run_n} fotos, desde el paso {start + 1})")
        try:
            self._log("    " + run_stamp())             # (20-dic-2026, nº 154 y 196)
        except Exception:  # noqa: BLE001
            pass
        if self.programs_page is not None:         # (22-dic-2026) un «Chequeo» con Imagen abierta: que la suelte
            self.programs_page.stop_check(event=True)
        # pantalla completa de proceso (el ratón y el teclado ya NO se bloquean: solo se escucha Esc ×3 para cancelar)
        self.runscreen.target = self._work_screen()            # la pantalla de proceso (Windows con 2+: la izquierda)
        self.runscreen.problems_path = self.LOG.with_name("problemas.log")   # sus problemas, en vivo (30-nov-2026)
        # (8-dic-2026) editando RawFlow (sin Imagen), su paso se ve como lo que es
        self.runscreen.steps = [("Nivelar · RawFlow" if i == STEP_IMG and editor() == "rawflow" else n, s)
                                for i, (n, s) in enumerate(STEPS)]
        if self.isla is not None:                          # (25-dic-2026) la nueva empieza con las fotos de la memoria, ya leídas
            self.runscreen.mazo = self.isla.fotos_para_el_proceso() if start == 0 else []      # (retomado: las del propio evento)
            self.runscreen.retrato = self.isla.retrato()
        self.menu.hide()                                   # (1-ene-2027: ya no se cierra solo; un evento que empieza solo lo dejaba encima)
        self.runscreen.open(event.name, f"{self.run_n:,} fotos  ·  {event}", start, desde=desde)
        if core.SYSTEM == "Windows":                       # (20-dic-2026, nº 147) ratón ocupado: desde cero
            try:
                from rawflow import winscreen as _ws
                _ws.busy_take()
            except Exception:  # noqa: BLE001
                pass
        self._img_plan0 = None                             # (20-dic-2026, nº 150) la prueba de Imagen al empezar
        if core.SYSTEM == "Windows" and STEP_IMG not in self.steps_off and editor() != "rawflow":
            try:
                from rawflow import imagen_win
                self._img_plan0 = imagen_win.plan()
            except Exception:  # noqa: BLE001
                pass
        self.runscreen.set_banner("")              # (21-dic-2026) ANTES de la de «Retomado» (se borraba al momento)
        msg = resumed_banner(start)                        # (20-dic-2026, nº 40) «Retomado: sigue desde el paso 5…»
        if msg:
            self.runscreen.set_banner(msg, "info")
            # (se va sola a los 8 s; si para entonces hay otro aviso, ese se queda: su propio reloj lo quita)
            QTimer.singleShot(8_000, self, lambda m=msg: self.runscreen._banner_txt == m and self.runscreen.set_banner(""))
        apagar = self._off_wish or (getattr(self, "_queue_on", False) and getattr(self, "_queue_shutdown", False))
        self._off_wish = False

        def flotan():                              # «Detener», «Apagar» y «Carpeta»
            self.stopbtn.open(self.runscreen.target)
            self.monbtn.open(self.runscreen.target, **({"keep": True} if apagar else {}))
            self.folderbtn.open(self.runscreen.target)
            for w in (self.stopbtn, self.monbtn, self.folderbtn):
                hide_from_capture(w)
        ms = self.runscreen.ola_ms()               # (24-dic-2026) cuando pasa la mancha que abre «Empezar»: si no, flotaban sobre el inicio

        def al_pasar(veces: int = 0):
            queda = self.runscreen.ola_ms()
            if queda and veces < 40:               # (cuenta desde su primer fotograma, que tarda lo que tarde la capa en montarse)
                QTimer.singleShot(max(40, queda), self, lambda: al_pasar(veces + 1))
            elif self.runscreen.isVisible() and self.runscreen.fin is None:
                flotan()
        al_pasar() if ms else flotan()
        self.runscreen.set_event_dir(event)       # (4.81, mejora 33) la última foto terminada, en pequeño
        self._late = set()
        for w in (self.runscreen, self.mini, self.curtain):
            hide_from_capture(w)
        if core.SYSTEM == "Windows":               # (26-dic-2026) y ninguna app del evento se queda por delante de ella
            try:
                from rawflow import winscreen as _ws
                _ws.set_cover(int(self.runscreen.winId()))
            except Exception:  # noqa: BLE001
                pass
        for k in effective_off(self.steps_off):
            if k >= start:
                self.runscreen.set_step(k, "off")
        self.runscreen.set_texts(status="Empezando…", detail="")
        if ms:                                     # (24-dic-2026) con la mancha, esta ventana se esconde cuando su primer fotograma ya la tapa: antes se
            self.setUpdatesEnabled(False)          # veía un instante el escritorio. Hasta entonces, quieta como está (lo de aquí abajo la cambia entera)
            self.runscreen.tapado = self._tapada
            QTimer.singleShot(2500, self, self.runscreen.tapa)          # (pase lo que pase)
        else:
            self.hide()
        self.runscreen.esc = False
        if os.environ.get("RAWFLOW_SIN_BLOQUEO") != "1":       # (pruebas: sin lanzar el ayudante que escucha el teclado)
            self.runscreen.esc = self.inputlock.listen()       # Esc ×3 para cancelar; ratón y teclado quedan LIBRES
        from rawflow import live, metrics                 # mediciones en vivo (programas, MB/s, CPU/GPU) y batería
        live.reset()
        self.runscreen.set_power("")
        self.power_note = {"warned": False, "level": -1, "last": 0.0}
        if self.sampler is not None:               # (26-dic-2026: nunca dos midiendo a la vez)
            self.sampler.stop()
        self.sampler = metrics.Sampler(every=3.0)
        self.sampler.start()
        self.power_timer.start()
        self._run_t0 = time.time()                 # (4.81, mejora 45) para decir «7 min antes de lo previsto»
        self._run_est = sum(est[start:]) if est else 0.0
        self._run_files = list(files or [])        # (4.81, mejora 15) se apuntan al terminar bien
        self._run_name = event.name
        self._progress_start()                     # (4.81, mejoras 40, 97 y 98) avance en la bandeja y la barra
        self._run_tick()
        for w in (self.go, self.retry, self.new_btn, self.open_btn, self.bad_btn):
            w.hide()
        self.run_spacer.show()
        self.cancel.show()
        self.name_edit.setEnabled(False)
        for b in getattr(self, "kind_btns", {}).values():
            b.setEnabled(False)
        self.detail.setText("")
        self.pipe.start()

    def _tapada(self) -> None:
        """La pantalla de proceso ya cubre este monitor."""
        self.hide()
        self.setUpdatesEnabled(True)

    def _left_mode(self, mode: str):
        """cards: memorias (+ estimación abajo) · run/result: solo los tiempos, arriba."""
        cards = mode == "cards"
        n = len(self.cards)
        leaving = cards and n == 0 and getattr(self, "_leaving", 0) > 0 and self.cards_scroll.isVisible()
        self.drive_head.setVisible(cards)
        # (4.26) la última memoria se iba de golpe: la lista se ocultaba antes de que su tarjeta se encogiera. Ahora
        # la lista sigue hasta que acaba de salir y el «Conecta una memoria» entra con un fundido.
        show_empty = cards and n == 0 and not leaving
        if show_empty and not self.empty.isVisible():
            self.empty.setVisible(True)
            anim.fade_in(self.empty, 320, start=0.0)
        else:
            self.empty.setVisible(show_empty)
        self.cards_scroll.setVisible(cards and (n > 0 or leaving))
        self.time_sep.setVisible(False)
        was = self.time_fill.isVisible()
        self.time_fill.setVisible(not cards)
        if not cards:
            self.timepanel.show()
        if was != (not cards):                     # la columna cambia de forma: entra con un fundido, no de golpe
            anim.fade_in(self.timepanel, 280, start=0.15)
        # 4-dic-2026 (lobby): la columna de memorias solo sale con 2 o más (para elegir cuáles); con una o ninguna, el
        # lobby va solo. Durante y después del evento, los tiempos los da la pantalla de proceso.
        if hasattr(self, "left_panel"):
            off_card = any(not c.selected for c in self.cards.values())
            want = cards and (n > 1 or off_card)
            if want != self.left_panel.isVisibleTo(self) and self.isVisible():
                # (14-dic-2026, «sigue puliendo») La columna de memorias entra o se va con la 2.ª memoria y el lobby se
                # mueve de lado: antes todo saltaba en un fotograma; ahora lo de antes se desvanece encima (como
                # `_scene_fade`, pero con la columna: del borde izquierdo al final del lobby)
                root = self.centralWidget()
                r = self._lobby_rect()
                if root is not None:
                    from PySide6.QtCore import QRect
                    area = QRect(0, 0, root.width() if r is None else r.right() + 8, root.height())
                    if self.left_panel.isVisibleTo(self):
                        lp = self.left_panel
                        area = area.united(QRect(lp.mapTo(root, lp.rect().topLeft()), lp.size()))
                    anim.crossfade(root, area)
            self.left_panel.setVisible(want)

    @Slot(str)
    def _eject_toast(self, data: str):
        """Aviso «Ya puedes retirar la memoria»: se queda hasta que la sacas de verdad."""
        import json
        from rawflow.overlays import EjectToast
        from rawflow.overlays import LEVEL_TOAST, set_level
        try:
            items = json.loads(data)
        except ValueError:
            items = data                       # solo nombres
        old = getattr(self, "toast", None)
        try:
            if old is not None and old.isVisible() and not old._closing and isinstance(items, list):
                old.add(items)                 # ya hay un aviso esperando otra memoria: se suma
                return
        except RuntimeError:                   # el aviso anterior ya se cerró (objeto de Qt borrado)
            pass
        self.toast = EjectToast(items)
        self.toast.target = getattr(self.runscreen, "target", None)   # en la pantalla donde está la de proceso
        self.toast.popup()
        set_level(self.toast, LEVEL_TOAST)
        hide_from_capture(self.toast)          # Windows: se queda hasta sacar la memoria; que no tape lo que se lee

    def _premove_start(self) -> None:
        """5-dic-2026 (4.65, mejora 7): la memoria traía VARIOS eventos. En cuanto el primero termina de copiar (paso
        1), las fotos de los siguientes se pasan YA a «1 Original» de SU carpeta, en segundo plano, mientras el
        primero sigue con DxO, Imagen… (copiar es la tarjeta y el disco, no la tarjeta gráfica). Cuando le toque al
        siguiente, su paso 1 ya está hecho (o solo copia lo que faltara). Como el paso 1: cada foto se borra de la
        memoria solo si su copia quedó completa. La memoria se sigue expulsando al acabar el último paso 1."""
        queue = getattr(self, "_event_queue", None)
        if not queue or getattr(self, "_premove", None) is not None or os.environ.get("RAWFLOW_COPIAR_ANTES") == "0":
            return
        jobs = [([f for f in job[1] if f.drive not in job[3] and core.same_photo(f.path, f)], job) for job in queue]
        jobs = [(job[0], g, job) for g, job in jobs if g]
        if not jobs:
            return
        state = {"stop": False, "done": False, "moved": {}, "failed": 0, "t0": time.monotonic()}

        def work():
            try:
                for d, g, job in jobs:
                    if state["stop"]:
                        break
                    core.move_job_save(*job)         # (23-dic-2026) si se corta, esa carpeta sabe lo que le falta
                    st = core.move_files_parallel(g, folders(d)[0], None, lambda: state["stop"], move=True)
                    core.move_job_left(d)            # (con todas copiadas, quita la lista)
                    state["moved"][str(d)] = st.copied + st.skipped
                    state["failed"] += st.failed
            except Exception as e:  # noqa: BLE001  (lo que falte lo copia el paso 1 de ese evento, como siempre)
                state["error"] = str(e)
            finally:
                state["done"] = True
        self._premove = (threading.Thread(target=work, daemon=True, name="copiar-siguientes-eventos"), state)
        self._premove[0].start()
        n = sum(len(g) for _, g, _ in jobs)
        self._log(f"    Copiando ya las {n:,} fotos de {'los siguientes eventos' if len(jobs) > 1 else 'el siguiente evento'}"
                  " de la memoria (a la vez que este evento sigue)")

    def _premove_wait(self, then) -> None:
        """Antes de empezar el siguiente evento: que la copia adelantada haya terminado (sin congelar la ventana)."""
        pm = getattr(self, "_premove", None)
        if pm is None or pm[1]["done"]:
            self._premoved_any = False
            if pm is not None:
                st = pm[1]
                moved = sum(st["moved"].values())
                self._premoved_any = moved > 0
                if moved:
                    self._log(f"    Copia adelantada: {moved:,} fotos en {fmt(time.monotonic() - st['t0'])}"
                              + (f" · {st['failed']} no se pudieron leer (las intenta otra vez su paso 1)"
                                 if st["failed"] else ""))
            self._premove = None
            then()
            return
        self.status.setText("Terminando de copiar la memoria del siguiente evento…")
        QTimer.singleShot(500, self, lambda: self._premove_wait(then))

    def _premove_stop(self) -> None:
        pm = getattr(self, "_premove", None)
        if pm is not None:
            pm[1]["stop"] = True
            pm[0].join(10)

    def _on_step(self, i: int, state: str):
        if not 0 <= i < len(self.pills):          # (un índice fuera de los 7 pasos jamás debe tumbar la interfaz)
            return
        if i == 0 and state in ("done", "skip"):
            try:
                self._premove_start()             # (4.65) la memoria trae más eventos: copiarlos ya
            except Exception:  # noqa: BLE001
                pass
        self.pills[i].set(state)
        if state in ("done", "error") and self.runscreen.isVisible():   # (20-dic-2026, nº 168) antes de pasar al
            try:                                                        # siguiente: cómo quedó la pantalla de este
                # (21-dic-2026, revisión) en su propia subcarpeta: en «diagnostico» ocupaban el sitio de las capturas
                # de fallos (Imagen y el Mac guardan solo las más nuevas de esa carpeta) y estas se borraban antes
                save_step_shot(self.runscreen, self.LOG.parent / "diagnostico" / "pasos", i, state)
            except Exception:  # noqa: BLE001
                pass
        self.runscreen.set_step(i, state)
        if state == "run":                       # pasos que usan GPU / Neural Engine a tope: pantalla en ahorro
            self.runscreen.set_eco(i >= 1)         # todo el procesado: no calentar el Mac ni quitar GPU
        if state == "run":
            self.status.setText(f"Paso {i + 1} de {len(STEPS)} · {STEPS[i][0]}…")
            if getattr(self, "last_event", None):       # si RawFlow se cierra de golpe (o se va la luz), al abrirlo
                self._remember_pending(self.last_event, i)   # ofrece seguir desde ESTE paso, no desde cero
        self.timepanel.step(i, state)
        if i == STEP_SEL and state == "done" and self.timepanel.dur[i]:    # (hecha ahora, no de un arranque anterior)
            self._reestimate()
        self._run_tick()
        retried = bool(self.pipe and (i in getattr(self.pipe, "retried", set())
                                      or i in getattr(self.pipe, "no_learn", set())))   # reintentos o tandas
        if state == "done" and self.timepanel.dur[i] and not retried:   # con reintentos no es un tiempo normal
            # lo que el paso hizo DE VERDAD (al reanudar, DxO o Retouch4me solo hacen las que faltaban)
            n, nb = getattr(self.pipe, "work", {}).get(i, (self.run_n, self.run_bytes))
            if n > 0:
                self.estimator.learn(i, self.timepanel.dur[i], n, nb, disk=i == 0 and getattr(self, "_run_disk", False))

    def _reestimate(self) -> None:
        """(22-dic-2026, «Boda - 12 dic 2026»: 362 de 1.044 fotos apartadas y lo que faltaba no bajó ni un minuto) Al
        acabar la Selección IA ya se sabe cuántas fotos quedan: los pasos siguientes se calculan con esas."""
        ev = getattr(self, "last_event", None)
        try:
            n = len(core.good_raws(ev)) if ev else 0
            if n <= 0 or n > max(1, self.run_n):
                return
            nb = int(self.run_bytes * n / max(1, self.run_n))
            antes = self.timepanel.left_seconds()
            est = self.estimator.estimate_event(ev, n, nb, STEP_SEL + 1, off=set(self.steps_off))
            self.timepanel.set_future(self._apply_off(est, n, STEP_SEL + 1))
            ahora = self.timepanel.left_seconds()
            if n < self.run_n and abs(antes - ahora) >= 60:
                self._log(f"    Tiempos con las {n:,} fotos buenas (de {self.run_n:,}): faltan {fmt_est(ahora)} "
                          f"(antes, {fmt_est(antes)})")
        except Exception as e:  # noqa: BLE001  (solo es una estimación: el evento sigue)
            self._log(f"    (no pude recalcular los tiempos tras la Selección: {type(e).__name__})")

    @Slot(int, str, str, str)
    def _on_check(self, i: int, state: str, text: str, short: str):
        """Lo comprobado de cada paso: en su pastilla («✓ 597 con Imagen») y en el registro."""
        if 0 <= i < len(self.pills):
            self.pills[i].set_note(state, short)
        self._log(f"    ✓ comprobado · {('paso ' + str(i + 1)) if i < STEP_FINAL else 'revisión final'}: {text}"
                  if state == "ok" else f"    {'⚠' if state == 'warn' else '–'} paso {i + 1}: {text}")

    def _on_progress(self, f: float):
        self.timepanel.frac = f
        if f < 0:
            self.progress.setIndeterminate(True)
        else:
            self.progress.setIndeterminate(False)
            self.progress.setValue(f)

    def _cancel(self):
        if self.countdown_left:
            self._stop_countdown()
            self.status.setText("Autoejecutar cancelado para esta memoria. Pulsa Empezar cuando quieras.")
            return
        if self.pipe:
            self.pipe.stop()
            self.status.setText("Cancelando…")
        cull = getattr(self, "cull", None)
        if cull is not None and cull.isRunning():
            cull.stop()
            self.status.setText("Cancelando… (no se mueve ninguna foto de la carpeta que se esté analizando)")

    # ------------------------------------------------------------ registro (registro.log)
    # (24-dic-2026) en la carpeta elegida al instalar, con todo lo demás. En las pruebas, nunca en el de verdad (26-nov-2026: al
    # compilar salían «Paso 4 desactivado» de las pruebas en el tuyo)
    LOG = core.carpeta.datos() / "registro.log"

    def _log(self, text: str):
        if text.startswith("=== EVENTO"):
            self._fallback_n = 0                       # (20-dic-2026, nº 176) por evento
        elif "por su sitio" in text:
            self._fallback_n = getattr(self, "_fallback_n", 0) + 1
        try:
            self.LOG.parent.mkdir(parents=True, exist_ok=True)
            if self.LOG.exists() and self.LOG.stat().st_size > 3_000_000:
                self.LOG.replace(self.LOG.with_suffix(".anterior.log"))
            with open(self.LOG, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + text + "\n")
        except OSError:
            pass
        rec = self.__dict__.get("_prob_rec")
        if rec is None:                            # problemas.log: solo reintentos, fallos y avisos (icono abajo a la der.)
            from rawflow.problemas import Recorder
            rec = self.__dict__["_prob_rec"] = Recorder(self.LOG.with_name("problemas.log"))
        rec.feed(text)
        act = getattr(self, "activity", None)
        if act is not None:
            act.add(text)                          # vale desde cualquier hilo (el panel lo recoge en el suyo)

    def _problems_open(self):
        """Icono de abajo a la derecha: la lista de problemas; al abrirla quedan vistos."""
        from rawflow.problemas import ProblemsDialog
        d = ProblemsDialog(self.LOG.with_name("problemas.log"), self.LOG, self.LOG.parent / "diagnostico", self)
        self.probbtn.mark_seen()
        d.exec()
        self.probbtn.refresh()

    def _place_probbtn(self):
        b = getattr(self, "probbtn", None)
        if b is not None:
            cw = self.centralWidget()
            m = 18 if T.NUEVA else 2                         # (1-ene-2027: rozaba el borde de abajo)
            b.move(cw.width() - b.width() - 12, cw.height() - b.height() - m)
            b.raise_()

    @Slot(str)
    def _log_status(self, t: str):
        self._log("· " + t)

    @Slot(str)
    def _log_detail(self, t: str):
        self._log("    " + t)

    @Slot(int, str)
    def _log_step(self, i: int, st: str):
        if not 0 <= i < len(STEPS):
            return
        extra = ""
        if st == "run":
            extra = f"  (estimado {fmt(self.timepanel.est[i])}; total que falta {fmt(self.timepanel.left_seconds())})"
        elif st in ("done", "skip") and self.timepanel.dur[i] is not None:
            extra = f"  en {fmt(self.timepanel.dur[i])} (estimado {fmt(self.timepanel.est[i])})"
        self._log(f"[paso {i + 1} {STEPS[i][0]}] {st}{extra}")

    @Slot(str, str)
    def _log_end(self, ev: str, err: str):
        self._log("=== FIN " + ("OK" if not err else "ERROR: " + err.replace("\n", " | ")))

    def _run_tick(self):
        """Pasa los tiempos a la pantalla de proceso."""
        if not self.runscreen.isVisible() or self.runscreen.fin:
            return
        tp = self.timepanel
        el = time.monotonic() - tp.t0 if tp.t0 else 0.0
        left = tp.left_seconds()
        self.runscreen.set_times([v.text() for _, v in tp.rows], fmt(el),
                                 left_header(left), f"termina {end_phrase(left)}",     # (nº 21: últimos 10 min, con s)
                                 el / (el + left) if el + left > 0 else 0.0)
        self._progress_tick(el / (el + left) if el + left > 0 else 0.0, left)
        self._late_tick()

    def _late_tick(self):
        """(4.81, mejora 38) El paso que va bastante más lento de lo estimado (+25 % y al menos 2 min) se pone ámbar
        en vivo en la pantalla de proceso; los demás, lima."""
        tp = self.timepanel
        late = set()
        if 0 <= tp.cur < len(STEPS) and tp.start[tp.cur] and tp.est[tp.cur] > 0:
            el = time.monotonic() - tp.start[tp.cur]
            if el > max(tp.est[tp.cur] * 1.25, tp.est[tp.cur] + 120):
                late.add(tp.cur)
            cw = getattr(self, "_clock", None)
            if cw is None or getattr(self, "_clock_ev", None) != getattr(self, "last_event", None):
                self._clock, self._clock_ev = ClockWatch(), getattr(self, "last_event", None)
            else:
                d = cw.jump()
                if d:                                  # (nº 164)
                    self._log(f"    ⚠ La hora del equipo cambió {fmt(abs(d))} "
                              f"{'adelante' if d > 0 else 'atrás'} durante el evento: los tiempos medidos siguen bien, "
                              "pero las horas del registro saltan.")
            if sys.platform == "win32":                # (20-dic-2026, nº 166) cuándo se apagaron y encendieron
                from rawflow import winscreen as _ws
                for hora, que in _ws.drain_mon_events():
                    self._log(f"    Monitores {que} ({hora})")
                    if que == "encendidos":            # (nº 35) la pantalla de proceso entra fundida
                        self.runscreen.wake_fade()
            msg = double_warning(STEPS[tp.cur][0], el, tp.est[tp.cur])
            key = (getattr(self, "last_event", None), tp.cur, tp.start[tp.cur])
            if msg and getattr(self, "_double_said", None) != key:     # (20-dic-2026, nº 172) una vez por paso
                self._double_said = key
                self._log("    " + msg)
        old = getattr(self, "_late", set())
        for i in old ^ late:
            self.runscreen.set_late(i, i in late)
        self._late = late

    @Slot(str)
    def _banner_from_detail(self, t: str):
        """(4.81, mejora 56) Un aviso («⚠ …»: algo no salió perfecto, el evento sigue) también en la franja de arriba de
        la pantalla de proceso, 25 s."""
        if t.startswith("⚠") and self.runscreen.isVisible():
            self.runscreen.set_banner(t.lstrip("⚠ ").strip(), "warn")
            self._banner_t.start()
            if t.startswith("⚠ Retouch4me no puede retocar"):      # (23-dic-2026) hay que hacer algo antes de su paso: se
                self._banner_t.stop()                              # queda puesto, no 25 s
        elif t.startswith("↻ REINTENTO"):              # (20-dic-2026, MEJORAS-400 nº 39 y 145)
            self.timepanel.retry()                     # (22-dic-2026) lo perdido no cuenta como avance
            ev = getattr(self, "last_event", None)
            if getattr(self, "_retry_ev", None) != ev:
                self._retry_ev, self._retry_n = ev, 0
            self._retry_n += 1
            msg = retry_banner(t, self._retry_n)
            if msg and self.runscreen.isVisible():
                self.runscreen.set_banner(msg, "warn")
                self._banner_t.start()

    LOW_POWER_TXT = ("Modo de bajo consumo activado: todo va más lento  ·  desactívalo en Ajustes del Sistema → Batería"
                     if sys.platform == "darwin" else                # en Windows es el plan de energía, no «Ajustes del Sistema»
                     "Plan de energía en «Ahorro»: todo va más lento  ·  cámbialo en Configuración → Sistema → Energía")

    def _low_power_tick(self):
        """Con el cargador puesto: si el modo de bajo consumo está activado (macOS frena CPU y GPU), aviso en la
        pantalla del proceso y notificación; se quita sola al desactivarlo. Se mira cada 30 s."""
        pn = self.power_note
        now = time.monotonic()
        if now - pn.get("lp_t", -1e9) < 30:
            return
        pn["lp_t"] = now
        on = core.low_power_mode()
        if on and not pn.get("lp"):
            pn["lp"] = True
            self.runscreen.set_power(self.LOW_POWER_TXT)
            self._log("    ⚠ " + self.LOW_POWER_TXT)
            core.alert("RawFlow: modo de bajo consumo", self.LOW_POWER_TXT, "")
        elif not on and pn.get("lp"):
            pn["lp"] = False
            self.runscreen.set_power("")
            self._log("    ✓ Modo de bajo consumo desactivado: a toda velocidad.")

    @Slot()
    def _power_tick(self):
        """Sin cargador durante el evento: aviso rojo en la pantalla, sonido y notificación; con poca batería
        también voz. (El 21-nov-2026 el Mac se quedó sin batería en la última foto y durmió 24 h.)"""
        from rawflow import live
        pw = live.metrics().get("power")
        if not pw or self.pipe is None:
            return
        ac, pct, mins = pw
        pn = self.power_note
        if ac or pct is None:
            if pn["warned"]:
                pn.update(warned=False, level=-1)
                self.runscreen.set_power("")
                self._log("    ✓ Cargador conectado otra vez.")
            self._low_power_tick()
            return
        left = self.timepanel.left_seconds()
        txt = f"Conecta el cargador  ·  batería {pct} %"
        if mins:
            txt += f"  ·  da para ≈ {fmt(mins * 60)}" + (f" y faltan {fmt(left)}" if left > mins * 60 else "")
        self.runscreen.set_power(txt)
        level = 3 if pct <= 8 else 2 if pct <= 15 else 1 if pct <= 30 else 0
        now = time.monotonic()
        if not pn["warned"] or level > pn["level"] or now - pn["last"] >= (600, 300, 120, 60)[level]:
            first = not pn["warned"]
            pn.update(warned=True, level=level, last=now)
            self._log(f"    ⚠ Sin cargador: batería {pct} %" + (f" (da para ≈ {fmt(mins * 60)})" if mins else ""))
            speak = (f"Batería al {pct} por ciento. Conecta el cargador para que RawFlow no se detenga."
                     if first or level >= 2 else "")
            core.alert("RawFlow: conecta el cargador", txt, speak)

    @Slot(bool)
    def _lock_state(self, on: bool):
        """La escucha de Esc ×3 empezó o terminó: la pantalla de proceso solo enseña «para cancelar, pulsa Esc tres
        veces» mientras de verdad funciona."""
        self.runscreen.esc = bool(on) and self.pipe is not None
        self.runscreen.update()

    @Slot()
    def _lock_cancel(self):
        """Esc ×3 durante el proceso: cancelar."""
        self.runscreen.esc = False
        self.runscreen.set_texts(status="Cancelando…", detail="Esc pulsado tres veces")
        if self.pipe:
            self.pipe.stop()

    @Slot()
    def _stop_clicked(self):
        """Botón «Parar» de la pantalla de proceso (dos clics): cancelar, como Esc ×3."""
        self.runscreen.esc = False
        self.runscreen.set_texts(status="Cancelando…", detail="Botón «Parar» pulsado")
        if self.pipe:
            self.pipe.stop()

    def _on_finished(self, event: str, err: str):
        summary = self.pipe.summary if self.pipe else {}
        self.pipe = None
        self.stopbtn.hide()
        self.folderbtn.hide()
        self._banner_t.stop()
        self.runscreen.set_banner("")
        self.runscreen.set_event_dir(None)
        shutdown = self.monbtn.shutdown_after()        # «Apagar la PC al terminar» (se lee antes de cerrar la ventanita)
        self.monbtn.close_all()                        # (si estaban «apagados», siguen así hasta tu Enter)
        self._off_due = False
        if shutdown and getattr(self, "_queue_on", False):   # (21-dic-2026) cola nocturna: tras el ÚLTIMO evento
            self._queue_shutdown = True
            self._log(f"    «Apagar {self.monbtn.PC} al terminar»: con la cola nocturna, se apaga al acabar el último "
                      "evento (si todos acaban bien).")
            shutdown = False
        elif getattr(self, "_queue_on", False):        # (23-dic-2026) lo quitaste en este evento
            self._queue_shutdown = False
        if shutdown:
            if err:
                self._log(f"    ⚠ «Apagar {self.monbtn.PC} al terminar»: NO se apaga porque el evento se paró "
                          + ("(lo cancelaste)." if err == "Cancelado." else "con un error: así puedes reintentar."))
            elif getattr(self, "_event_queue", None):  # (23-dic-2026) la memoria trae más eventos
                self._off_wish = True
                self._log(f"    «Apagar {self.monbtn.PC} al terminar»: la memoria trae más eventos; se apaga al acabar el último "
                          "(si acaba bien).")
            else:
                self._off_due = True                   # (al final de _after_finish: tras la pantalla final)
        if sys.platform == "win32":                    # fin del modo tranquilo: el ratón y el teclado, como siempre
            try:
                from rawflow import winscreen
                winscreen.set_work(None, quiet=False)
            except Exception:  # noqa: BLE001
                pass
        self.clock.stop()
        self.inputlock.release()
        self.runscreen.esc = False
        self.power_timer.stop()
        self.runscreen.set_power("")
        if self.sampler is not None:
            self.sampler.stop()
            self.sampler = None
        self.timepanel.finish(not err)
        try:                                           # (4.65) lo real frente a lo estimado, también en el registro
            tp = self.timepanel
            line = compare_line([STEPS[i][0] for i, _, _ in tp.compared()], [r for _, r, _ in tp.compared()],
                                [e for _, _, e in tp.compared()])
            if line:
                self._log("    " + line)
            res = event_summary_line(getattr(self, "run_n", 0), [r for _, r, _ in tp.compared()],
                                     # (22-dic-2026) de `summary`: self.pipe ya se soltó arriba y, desde que existe
                                     # este resumen, decía «sin reintentos» siempre (la boda del 12-dic tuvo 3)
                                     summary.get("reintentos", ()),
                                     getattr(tp, "gaps", 0.0), getattr(self, "_fallback_n", 0), _busy_now(),
                                     stopped=summary.get("failed_step", 0) if err else None)
            if res:                                    # (20-dic-2026, nº 146/149/152)
                self._log("    " + res)
            if not err and not getattr(self, "_run_start", 0) and not getattr(self, "_run_had", 0):   # (nº 199) frente al anterior
                # (21-dic-2026, revisión) lo MISMO que guarda el historial: fotos finales y tiempo total desde que
                # empezó (antes, aquí RAW y la suma de los pasos sin huecos: el de ahora siempre salía «más rápido»;
                # y un evento retomado no se compara: solo cuenta lo de este arranque)
                try:
                    n_final = len(list(deliver_dir(Path(event), self.steps_off).glob("*.jp*g")))
                except OSError:
                    n_final = 0
                t0_ = getattr(self, "_run_t0", None)
                wall = (time.time() - t0_) if t0_ else 0.0
                cmp_ = compare_previous(ux.history_load(self.LOG), Path(event).name, str(event),
                                        n_final or getattr(self, "run_n", 0), wall)
                if cmp_:
                    self._log("    " + cmp_)
                p0 = getattr(self, "_img_plan0", None)  # (nº 150) lo que gastó de la prueba de Imagen
                if p0:
                    from rawflow import imagen_win
                    cost = imagen_cost_line(p0, imagen_win.plan())
                    if cost:
                        self._log("    " + cost)
                from rawflow.timing import regressions        # (nº 300) ¿la versión nueva hace algún paso más lento?
                for r in regressions():
                    self._log(f"    ⚠ Más lento con esta versión: {r}")
        except Exception:  # noqa: BLE001
            pass
        ev = Path(event)
        # (30-nov-2026) Pase lo que pase al redactar el resumen (un disco que ya no está, un dato inesperado), la
        # pantalla de proceso SIEMPRE se cierra: si esto fallaba a medias se quedaba puesta, tapándolo todo, sin evento.
        title, text = ("¡Listo!", ev.name) if not err else ("Se detuvo", err.splitlines()[0][:120] if err else "")
        try:
            if err:
                fs = summary.get("failed_step", 0)
                step = STEPS[fs if isinstance(fs, int) and 0 <= fs < len(STEPS) else len(STEPS) - 1][0]
                title, text = (("Cancelado", "Puedes reintentar desde donde se quedó.") if err == "Cancelado."
                               else (f"Se detuvo en «{step}»", err.splitlines()[0][:120]))
            else:
                n, que = result_count(ev, self.steps_off)     # (sin DxO: «fotos buenas», no «0 fotos finales»)
                avisos = summary.get("avisos", [])
                title = "¡Listo!" if not avisos else "¡Listo, con avisos!"
                pres = "" if (summary.get("sin_presentacion") or STEP_PRES in getattr(self, "steps_off", ())) else " y la presentación"
                con_imagen = (summary.get("checks", {}).get(STEP_FINAL, ("", ""))[0] == "ok" and STEP_IMG not in self.steps_off)
                k = summary.get("descartadas", 0)
                text = (f"{n:,} {que}" + (", todas con Imagen," if con_imagen else "")
                        + f"{pres} en «{ev.name}»  ·  {self.timepanel.total.text()}"
                        + (f"  ·  {k} foto{'s' if k != 1 else ''} mala{'s' if k != 1 else ''} apartada{'s' if k != 1 else ''}" if k else ""))
                jm = summary.get("jpegmini") or {}
                if jm.get("bytes_in") and jm.get("bytes_out", 0) < jm["bytes_in"]:   # (4-dic-2026) cuánto se ahorró
                    text += f"  ·  −{100 * (1 - jm['bytes_out'] / jm['bytes_in']):.0f} % de peso con JPEGmini"
                if avisos:
                    text += f"  ·  {len(avisos)} aviso{'s' if len(avisos) > 1 else ''}"
                for a in avisos:
                    self._log("    ⚠ AVISO: " + a)
                phrase = self._vs_estimate()               # (4.81, mejora 45) «7 min antes de lo previsto»
                if phrase:
                    text += f"  ·  {phrase}"
                self._final_total = n
            if err != "Cancelado.":                          # (al cancelar tú, no hace falta avisar)
                self._notify_done(not err, f"{ev.name}: {title}", text)
            if not err:
                try:
                    self._start_backup(ev)
                except Exception as e:  # noqa: BLE001
                    self._log(f"⚠ No se pudo empezar la copia de seguridad ({e})")
        except Exception as e:  # noqa: BLE001
            self._log(f"    ⚠ No pude redactar el resumen del evento ({type(e).__name__}: {e}); el evento sí terminó.")
        self._record_history(ev, err)             # (4.81, mejoras 15 y 49)
        self._progress_end(not err)
        total = getattr(self, "_final_total", 0) if not err else 0
        self._final_total = 0
        fotos = self._para_el_final(ev) if not err else []
        try:                                       # (4.81, mejora 64) el número gigante acaba en las fotos finales
            self.runscreen.finish(not err, title, text, lambda: self._after_finish(event, err, summary),
                                  hold=(3.4 if fotos else 2.8) if not err else 2.0, total=total, fotos=fotos)
        except TypeError:
            self.runscreen.finish(not err, title, text, lambda: self._after_finish(event, err, summary),
                                  hold=2.8 if not err else 2.0)

    def _para_el_final(self, ev: Path) -> list:
        """(24-dic-2026) Tres fotos finales, repartidas por el evento, para la pantalla de «Listo»."""
        try:
            js = sorted(p for p in deliver_dir(ev, self.steps_off).iterdir()
                        if p.suffix.lower() in (".jpg", ".jpeg") and not p.name.startswith("."))
            if self.isla is not None and len(js) >= 7:         # (la nueva las reparte por la pantalla: una grande y seis a los lados)
                return [js[int(len(js) * k)] for k in (0.42, 0.08, 0.24, 0.33, 0.58, 0.71, 0.88)]
            return [js[int(len(js) * k)] for k in (0.18, 0.80, 0.46)] if len(js) >= 3 else js
        except OSError:
            return []

    def _work_screen(self):
        """26-nov-2026, el usuario: «usa el monitor del lado izquierdo… todo abajo de la pantalla de proceso… y el otro
        monitor libre». Windows con dos o más monitores: la pantalla de proceso va al de la IZQUIERDA y las apps que
        maneja RawFlow trabajan debajo de ella (winscreen, modo tranquilo). Con uno solo, como siempre."""
        scr = self.screen()
        try:
            from rawflow import winscreen
        except Exception:  # noqa: BLE001
            return scr
        screens = QApplication.screens()
        if sys.platform != "win32" or len(screens) < 2 or os.environ.get("RAWFLOW_SIN_APPS") == "1":
            try:
                winscreen.set_work(None, quiet=False)
            except Exception:  # noqa: BLE001
                pass
            return scr
        left = min(screens, key=lambda s: (s.geometry().x(), s.geometry().y()))
        try:
            mons = winscreen.monitors()
            winscreen.set_work(mons[0] if mons else None, quiet=True)      # el de más a la izquierda (píxeles reales)
            self._log(f"    Modo tranquilo: todo en el monitor de la izquierda ({left.name()}); el otro queda libre")
        except Exception as e:  # noqa: BLE001
            self._log(f"    (modo tranquilo no disponible: {e})")
        return left

    def _notify_done(self, ok: bool, title: str, text: str) -> None:
        """26-nov-2026: aviso al terminar (o pararse) el evento, para no tener que estar mirando: sonido del sistema,
        notificación de Windows con el resumen y el icono de RawFlow parpadeando en la barra de tareas."""
        if os.environ.get("RAWFLOW_SIN_APPS") == "1":
            return
        ux.chime(ok)                               # (9-dic-2026) siempre: ya no se apaga en ⚙
        try:
            from PySide6.QtWidgets import QSystemTrayIcon
            if QSystemTrayIcon.isSystemTrayAvailable():
                tray = getattr(self, "_tray", None)
                if tray is None:
                    tray = self._ensure_tray()
                tray.show()
                thumb = self._final_thumb_icon() if ok else None     # (4.81, mejora 46) con una foto del evento
                if thumb is not None:
                    tray.showMessage(title, text, thumb, 20000)
                else:
                    tray.showMessage(title, text, QSystemTrayIcon.MessageIcon.Information if ok
                                     else QSystemTrayIcon.MessageIcon.Warning, 20000)
                QTimer.singleShot(60_000, tray.hide)          # el icono no se queda en la bandeja
        except Exception:  # noqa: BLE001
            pass
        try:
            QApplication.alert(self, 0)                       # parpadea en la barra de tareas hasta que la mires
        except Exception:  # noqa: BLE001
            pass

    def _after_finish(self, event: str, err: str, summary: dict):
        try:                                   # el aviso de la memoria sigue si no la sacaste: ahora un clic lo cierra
            if getattr(self, "toast", None) is not None:
                self.toast.allow_dismiss()
        except RuntimeError:
            pass
        self.mini.hide()
        self.mirrored = False
        self.curtain.mirror(None)
        self._pin(False)
        self.cancel.hide()
        self.run_spacer.hide()
        self.go.show()
        self._result_shown = True                  # se ve hasta que llegue otra memoria o carpeta (_clear_result)
        self.name_edit.setEnabled(True)
        for b in getattr(self, "kind_btns", {}).values():
            b.setEnabled(True)
        anim.reveal(self.open_btn)
        self._show_bad_btn(Path(event))
        self.progress.setIndeterminate(False)
        ev = Path(event)
        self._last_err = err
        self._remember_pending(ev, summary.get("failed_step", 0) if err else None)
        if err:
            fs = summary.get("failed_step", 0)
            self.failed_step = fs if isinstance(fs, int) and 0 <= fs < len(STEPS) else len(STEPS) - 1
            self.retry.setText(f"Reintentar desde el paso {self.failed_step + 1}")
            anim.reveal(self.retry)
            self._result_msg = f"Se detuvo en «{STEPS[self.failed_step][0]}»: {err.splitlines()[0]}"      # (guardado ya: ver abajo)
            self.status.setText(self._result_msg)
            # (23-dic-2026) debajo se quedaba «Se trabó (…). Reparando… intento 2 de 2», y ya no estaba reparando nada
            self.detail.setText("Lo ya hecho se queda.")
            QTimer.singleShot(400, self.retry, lambda: self.retry.isVisible() and anim.sheen(self.retry, 14))   # (4.81, mejora 50)
            if err != "Cancelado." and not getattr(self, "_queue_on", False):   # (cola: al resumen de la mañana)
                # (4-dic-2026) con el informe a un clic: mandándolo se puede arreglar
                from rawflow.ux_dialogos import ask   # (4.81, mejora 51) qué pasó, qué hacer y su botón
                if ask(self, f"Se detuvo en el paso {self.failed_step + 1}: {STEPS[self.failed_step][0]}",
                       err, yes="Reintentar", no="Cerrar", kind="error", detail="Lo ya hecho se queda.",
                       extra=("Copiar reporte", self._copy_report)):      # (1-ene-2027: hablaba de «Reintentar» y su botón estaba detrás, tapado)
                    QTimer.singleShot(0, self, lambda: self.retry.isVisibleTo(self) and self.retry.isEnabled() and self.retry.click())      # (como pulsarlo: si ya no toca, nada)
        else:
            _, _, img, _ = folders(ev, STEP_IMG not in self.steps_off, self.steps_off)
            final = deliver_dir(ev, self.steps_off)
            n, que = result_count(ev, self.steps_off)
            self.progress.setValue(1.0)
            avisos = summary.get("avisos", [])
            off = [STEPS[k][0] for k in sorted(self.steps_off)]
            k = summary.get("descartadas", 0)
            from rawflow import seleccion
            por = seleccion.summary(summary.get("malas") or {})          # «10 repetidas · 2 con ojos cerrados»
            donde = f"en «{core.RAW_SUBFOLDER}/{core.BAD_SUBFOLDER}»"      # (23-dic-2026: hasta la 5.42 se borraban al acabar)
            if k:
                self._log(core.segun(k, "    Selección IA: {n} apartada[s] ") + donde
                          + (f": {por}" if por else ""))
            if summary.get("originales_borrados"):        # (7-dic-2026) quedan solo los DNG de DxO
                self._log(f"    RAW originales borrados: {summary['originales_borrados']:,} (quedan todos sus DNG de DxO)")
            if summary.get("originales_quedan"):
                self._log(f"    {len(summary['originales_quedan'])} RAW sin DNG siguen en «{core.RAW_SUBFOLDER}»")
            if summary.get("limpieza_original"):
                self._log(f"    «{core.RAW_SUBFOLDER}»: quedan solo los DNG ({summary['limpieza_original']:,} JPEG de paso "
                          "borrados: Bridge y Retouch4me)")
            # (24-dic-2026) guardado ANTES de seguir: al abrirse la carpeta, o un aviso, Qt atiende lo que tenga en espera, y si era «quitaron
            # la memoria», el renglón se ponía en blanco y así se quedaba (2 de 14 veces)
            self._result_msg = (f"✓  Listo: «{ev.name}» · {n:,} {que}"
                                + (core.segun(len(avisos), " · {n} aviso[s]") if avisos else "")
                                + "".join(f" · {x} {c:,}" for x, c in (summary.get("partes") or {}).items())
                                + (f" · sin {', '.join(off)}" if off else ""))
            self.status.setText(self._result_msg)
            self.status.setToolTip(core.segun(k, "{n} apartada[s] ") + donde + (f": {por}" if por else "") if k else "")
            self.detail.setText("")                    # (25-dic-2026: qué carpetas hay ya se ve al abrirla)
            if not getattr(self, "_queue_on", False):   # (cola nocturna: sin una ventana del Explorador por evento)
                core.reveal_in_file_manager(ev)
            # (4.81, mejoras 41-44 y 48) las fotos finales en mosaico y lo que se suele hacer después
            self._open_target = final if final.is_dir() else ev
            self.open_btn.setText("Fotos finales")
            self.result_strip.set_folder(final if final.is_dir() else None)
            dur = time.time() - getattr(self, "_run_t0", 0.0) if getattr(self, "_run_t0", 0.0) else 0.0
            self.fichas.pon([(f"{n:,}", que, True)] + ([(fmt_est(dur), "en total", False)] if dur >= 60 else [])
                            + ([(f"{k:,}", "apartada" if k == 1 else "apartadas", False)] if k else []) if n else [])
            anim.reveal(self.fichas) if n else self.fichas.hide()
            self.after_btns["pres"].setVisible((ev / PRES_DIR).is_dir())
            self.after_btns["ba"].setVisible(True)
            anim.reveal(self.after_row)
        self.showing_result = True
        if self.status.full() != self._result_msg:
            self.status.setText(self._result_msg)
        # (23-dic-2026, revisión) la segunda memoria heredaba el nombre y el tipo del anterior (también si se paró; si ya escribiste otro, se queda):
        if ev.name.startswith(core.clean_name(self.name_edit.text()) or self.auto_name):
            self._nombre_limpio()                  # el video de unos XV decía «Boda», o los novios de otra boda
            self._kind_keys = None
        if not getattr(self, "_queue_on", False) and (err or not getattr(self, "_event_queue", None)):
            self._rescan_used(ev)              # (antes de ver si empieza otra memoria sola: su lista era la de antes)
        suyas = {f.drive for f in getattr(self, "_run_files", None) or ()}
        for key in list(self.dropped):         # lo arrastrado ya está en el evento: su tarjeta sobra
            if key in self.cards and key not in suyas:
                continue                       # (la que dejaste sin elegir para después desaparecía)
            if key in self.cards:
                self._remove_drive(key)
            self.dropped.pop(key, None)
        try:                                   # las memorias se expulsaron durante el proceso
            self._drives_changed(core.list_drives())
        except Exception:  # noqa: BLE001
            pass
        self._update_summary()
        avisos = [] if err else summary.get("avisos", [])
        if self._next_event(err):
            self._avisos_antes += [(ev.name, list(avisos))] if avisos else []      # (se dicen al acabar el último)
            return
        if getattr(self, "_queue_on", False):
            self._queue_after(event, err, summary)        # (21-dic-2026, mejora 9) el siguiente de la cola nocturna
            return
        self._queue_settle(ev, err, summary)
        self._tell_avisos(ev.name, avisos)
        self._tell_pending(ev, err)
        if getattr(self, "_ofrecer", False) and not err:
            self._offer_pending()
        if self._off_due:
            QTimer.singleShot(1200, self, lambda: self._off_due and self._shutdown_when_idle())

    def _tell_pending(self, ev: Path, err: str) -> None:
        """(23-dic-2026) Acabó este, y otro sigue a medias: que se sepa (al volver a poner su memoria, RawFlow lo reconoce)."""
        otro = next((x for x in reversed(pending_list(self.settings)) if Path(x[0]).is_dir() and Path(x[0]) != ev), None)
        if err or otro is None or not 0 <= otro[1] < len(STEPS):
            return
        n = Path(otro[0]).name
        self._log(f"    «{n}» sigue a medias en «{STEPS[otro[1]][0]}»")
        ux.toast(self.centralWidget(), f"«{n}» sigue a medias: " + ("pon su memoria y RawFlow copia las que faltan." if not otro[1]
                                                                   else "arrastra su carpeta aquí para seguirlo."), "info", 9000)

    def _next_event(self, err: str = "", delay_ms: int = 1500) -> bool:
        """La memoria traía varios eventos: al terminar uno bien, el siguiente (en SU carpeta). True si arrancó otro."""
        queue = getattr(self, "_event_queue", None)
        if not queue or err:
            pm = getattr(self, "_premove", None)
            if queue and pm is not None:           # (4.65) se paró, pero los siguientes ya se estaban copiando
                self._premove_stop()
                self._premove = None
                names = ", ".join(f"«{q[0].name}»" for q in queue)
                self._log(f"    ⚠ Las fotos de {names} ya se copiaron (o empezaron a copiarse) a su carpeta: "
                          "arrastra esa carpeta a RawFlow para seguir con ella (lo que quede en la memoria, también).")
            return False
        nxt = queue.pop(0)
        self._next_due = True                      # (hasta que empiece, no empieza otra cosa: ver _busy)
        self._log(f"Siguiente evento de la misma memoria: «{nxt[0].name}» ({len(nxt[1]):,} fotos)")
        self.status.setText(f"Sigue el evento {self._event_total - len(queue)} de {self._event_total}: "
                            f"«{nxt[0].name}»…")

        def go():
            self._next_due = False
            # (4.65) lo que la copia adelantada ya pasó a su carpeta no está en la memoria: el paso 1 solo hace el resto.
            # (23-dic-2026) foto a foto: con la memoria ya fuera, «no está» no es «ya copiada» (salía medio evento sin
            # decirlo), y otra tarjeta en ese lector con los mismos nombres no es la suya (se llevaba esas fotos)
            ev = core.event_renamed(nxt[0], nxt[1], getattr(self, "_pend_no", ()))
            if not ev.is_dir() and nxt[1]:         # (le cambiaste el nombre mientras se hacía el anterior, con todas ya dentro: fallaba)
                try:
                    ev = next((d for d in sorted(ev.parent.iterdir()) if d.is_dir() and all(map(core.EventPhotos(d), nxt[1]))), ev)
                except OSError:
                    pass
            r = core.photos_left(ev, nxt[1], nxt[2], nxt[3])
            left, lost, eject, roots = r or ([], [], core.own_cards(nxt[2], nxt[1]), nxt[3])
            hechas = len(nxt[1]) - len(left) - len(lost)
            self._run(ev, left + lost, eject, 0, copy_roots=roots, **({"premoved": True} if hechas > 0 else {}))
        QTimer.singleShot(delay_ms, lambda: self._premove_wait(go))
        return True

    # ------------------------------------------------------------ otros
    def _show_permissions(self):
        from rawflow.permissions_dialog import PermissionsDialog
        if self.perm_dialog is None:
            self.perm_dialog = PermissionsDialog(self)
        self.perm_dialog.show()
        self.perm_dialog.raise_()
        self.perm_dialog.activateWindow()

    def _ia_mac(self):
        """(5.01) ⚙ › IA local (Mac): instalar o quitar CLIP, SigLIP2 y Gemma (rawflow/ia_mac_dialog.py)."""
        from rawflow.ia_mac_dialog import IAMacDialog
        if self.ia_mac_dialog is None or (self.ia_mac_dialog.worker is None and not self.ia_mac_dialog.isVisible()):
            self.ia_mac_dialog = IAMacDialog(self._log, self)
            self.ia_mac_dialog.finished.connect(self._ia_mac_closed)
        self.ia_mac_dialog.show()
        self.ia_mac_dialog.raise_()

    def _ia_mac_closed(self, *_):
        self.btn_gemma.setVisible(self._gemma_here())     # con Gemma recién instalada, aparece «Análisis profundo»

    def _install_vm(self):
        from rawflow.vm_dialog import InstallVMDialog
        if self.vm_install_dialog is None or (self.vm_install_dialog.worker is None
                                              and not self.vm_install_dialog.isVisible()):
            self.vm_install_dialog = InstallVMDialog(self.settings, self)
        self.vm_install_dialog.show()
        self.vm_install_dialog.raise_()

    MAX_CONTENT = 1840                              # en un monitor ultrapanorámico el contenido no se estira: se centra
    COMPACT_H = 900                                 # (8-dic-2026) más bajo que esto: tiempo estimado solo con el total

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        if getattr(self, "muro", None) is not None and self.centralWidget() is not None:
            self.muro.setGeometry(self.centralWidget().rect())
        if getattr(self, "isla", None) is not None:
            self.isla.setGeometry(self.centralWidget().rect())
        self._place_probbtn()
        tp = getattr(self, "timepanel", None)
        if tp is not None:
            tp.set_compact(self.height() < self.COMPACT_H)
        cv = getattr(self, "cullview", None)
        if cv is not None:                         # (24-dic-2026) en una ventana baja, la Selección se subía encima de la cabecera
            cv.setFixedHeight(max(300, min(400, self.height() - 490)))
        lay = getattr(self, "_outer", None)
        if lay is not None:
            side = max(28, (self.width() - self.MAX_CONTENT) // 2)
            m = lay.contentsMargins()
            if m.left() != side:
                lay.setContentsMargins(side, m.top(), side, m.bottom())
            self._place_winbtns()

    WINBTN_INSET = 6                                # — ▢ ✕: px hasta el borde derecho

    def _place_winbtns(self):
        wb = getattr(self, "winbtns", None)
        lay = getattr(self, "_outer", None)
        if wb is None or lay is None or self.centralWidget() is None:
            return
        cw = self.centralWidget()
        top = lay.contentsMargins().top()
        y = top + (self.btn_gear.height() - wb.height()) // 2
        if getattr(self, "isla", None) is not None:          # (1-ene-2027) a la altura del logo, que lo dibuja la isla: iban 8 px más abajo
            y = round(self.isla.eje_cabecera() - wb.height() / 2)
        wb.move(cw.width() - wb.width() - self.WINBTN_INSET, y)
        wb.raise_()
        need = wb.width() + self.WINBTN_INSET + 12 - lay.contentsMargins().right()
        if self._head_pad.width() != max(0, need):
            self._head_pad.setFixedWidth(max(0, need))

    def _drag_h(self) -> int:
        """Alto de la franja de arriba que arrastra la ventana (la fila de la marca y el ⚙)."""
        lay = getattr(self, "_outer", None)
        return (lay.contentsMargins().top() if lay is not None else 22) + self.btn_gear.height() + 8

    def nativeEvent(self, kind, message):  # noqa: N802
        """Windows: WM_DEVICECHANGE (memoria puesta o quitada) despierta al vigilante al instante. (9-dic-2026) Y la
        ventana sin la barra de título de Windows (rawflow/titlebar.py): bordes, arrastrar, ▢ con el menú de Snap."""
        if sys.platform == "win32" and kind == b"windows_generic_MSG" and getattr(self, "_frameless", False):
            try:
                from rawflow import titlebar
                r = titlebar.handle(self, getattr(self, "winbtns", None), self._drag_h, message)
                if r is not None:
                    return True, r
            except Exception:  # noqa: BLE001
                pass
        if sys.platform == "win32" and kind == b"windows_generic_MSG":
            try:
                import ctypes.wintypes
                msg = ctypes.wintypes.MSG.from_address(int(message))
                if msg.message == 0x0219 and msg.wParam in (0x0007, 0x8000, 0x8004):   # NODES_CHANGED, ARRIVAL, REMOVE
                    self.watcher.poke()
                    t = getattr(self, "toast", None)
                    if t is not None:
                        try:
                            t.poke()                     # el aviso «retira la memoria» mira si ya la quitaste
                        except (RuntimeError, AttributeError):
                            pass
            except Exception:  # noqa: BLE001
                pass
        return super().nativeEvent(kind, message)

    def closeEvent(self, e):  # noqa: N802
        cull = getattr(self, "cull", None)
        if cull is not None and cull.isRunning():          # (7-dic-2026) Selección en el sitio a medias
            from rawflow.ux_dialogos import ask
            if not ask(self, "La Selección IA está analizando", "¿Detenerla y salir?", yes="Detener y salir",
                       no="Seguir", kind="warn"):
                e.ignore()
                return
            cull.stop()
            cull.wait(15000)
        if self.pipe and self.pipe.isRunning():
            from rawflow.ux_dialogos import ask
            if not ask(self, "Hay un evento en proceso", "¿Detenerlo y salir? Podrás seguir desde donde se quedó.",
                       yes="Detener y salir", no="Seguir", kind="warn"):
                e.ignore()
                return
        elif getattr(self, "night_queue", None) and os.environ.get("RAWFLOW_SIN_APPS") != "1":
            from rawflow.ux_dialogos import ask       # (23-dic-2026) decía «al salir se olvida la cola», y se guarda
            n = len(self.night_queue)
            if not ask(self, "La cola nocturna tiene eventos", (f"Hay {n} eventos esperando" if n > 1 else "Hay un evento "
                       "esperando") + ": sin RawFlow abierto no se hacen.", yes="Salir", no="Seguir aquí", kind="warn",
                       detail="La cola se guarda: al abrir RawFlow, «Seguir con la cola»."):
                e.ignore()
                return
        try:                                        # la próxima vez se abre en la pantalla donde la dejaste
            if self.screen() is not None:
                self.settings.setValue("pantalla", self.screen().name())
            # 5-dic-2026 (4.65): y también con su tamaño, su sitio y si estaba maximizada (antes, siempre maximizada).
            self.settings.setValue("ventana", self.saveGeometry())
            self.settings.setValue("ventana_max", bool(self.isMaximized() or self.isFullScreen()))
        except Exception:  # noqa: BLE001
            pass
        self.shutdown()
        super().closeEvent(e)

    def shutdown(self):
        """Salir LIMPIO: se para todo lo que trabaja en segundo plano y se espera a cada hilo lo que necesita (un
        «diskutil» puede tardar 5 s). Si un hilo de Qt siguiera vivo al destruir la ventana, Qt aborta y macOS
        enseña «se cerró inesperadamente»: por eso main() sale sin destruir nada si aún queda alguno."""
        self._cerrada = True                       # desde aquí no empieza ningún hilo nuevo
        try:
            self.stopbtn.hide()
            self.folderbtn.hide()
            self.monbtn.close_all()
        except (AttributeError, RuntimeError):
            pass
        for t in (getattr(self, "clock", None), getattr(self, "power_timer", None),
                  getattr(self, "ready_timer", None)):
            try:
                t and t.stop()
            except RuntimeError:
                pass
        if self.pipe is not None and self.pipe.isRunning():
            self.pipe.stop()
        cull = getattr(self, "cull", None)           # (7-dic-2026) Selección en el sitio: se para sin mover nada
        if cull is not None and cull.isRunning():
            cull.stop()
            cull.wait(15000)
        if self.isla is not None:
            self.isla.criba.cierra()
        from rawflow.ui import isla_piezas
        isla_piezas.espera_a_los_hilos()
        try:
            self._premove_stop()              # (4.65) la copia adelantada de la memoria (cada foto queda entera)
        except Exception:  # noqa: BLE001
            pass
        try:
            self.inputlock.release()          # el ayudante que escucha Esc ×3 no se queda vivo
        except Exception:  # noqa: BLE001
            pass
        if getattr(self, "sampler", None) is not None:
            try:
                self.sampler.stop()
            except Exception:  # noqa: BLE001
                pass
        self.watcher.stop()
        for w in self._hilos():
            if isinstance(w, (ScanWorker, UpdateWorker)):
                w.stop()
        for w in (self.mini, self.curtain):
            try:
                w.close()
            except RuntimeError:
                pass
        bks = list(getattr(self, "backups", ()))
        for bk in bks:
            try:
                bk.stop()
            except RuntimeError:                   # (ya terminó y se borró)
                pass
        deadline = time.monotonic() + 20
        for th in self._hilos():
            try:
                espera = 0.1 if isinstance(th, UpdateWorker) else deadline - time.monotonic()       # (internet puede tardar: no se espera)
                if th.isRunning() and not th.wait(max(100, int(espera * 1000))):
                    th.setParent(None)
                    _SUELTOS.append(th)
            except RuntimeError:
                pass
        try:
            self.settings.sync()
        except Exception:  # noqa: BLE001
            pass

    def _hilos(self) -> list:
        """(24-dic-2026) Todos los hilos de la ventana, también los que ya no están en ninguna lista: la lectura de una memoria que se
        quitó a medias, o la búsqueda de una versión nueva. Qt cierra el programa DE GOLPE si se destruye uno trabajando, y a esos no
        los esperaba nadie (13 de 30 veces en la prueba de las memorias, con el PC cargado)."""
        out: list = []
        for th in [self.pipe, self.watcher, self.inputlock, getattr(self, "cull", None), *getattr(self, "backups", ()),
                   *self.scanners.values(), *self.findChildren(QThread)]:
            if th is not None and not any(th is x for x in out):
                out.append(th)
        return out

    def threads_alive(self) -> bool:
        from rawflow.ui import isla_piezas
        if isla_piezas.leyendo():
            return True
        for th in self._hilos() + _SUELTOS:
            try:
                if th.isRunning():
                    return True
            except RuntimeError:
                pass
        return False


def _crash_guard():
    """Fallos inesperados: quedan escritos (con su detalle) en fallos.log, en la carpeta de datos, en vez de cerrar
    RawFlow de golpe. Los de Python dentro de la interfaz se registran y la app sigue; los nativos (si los hubiera)
    dejan su traza ahí mismo para poder arreglarlos."""
    import faulthandler
    import traceback
    d = core.carpeta.datos()
    try:
        d.mkdir(parents=True, exist_ok=True)
        from rawflow.informe import compact_crash_log
        compact_crash_log(d / "fallos.log")                       # sin el ruido de Windows y como mucho 1 MB
        f = open(d / "fallos.log", "a", encoding="utf-8")         # abierto toda la vida de la app (faulthandler)
        faulthandler.enable(file=f)
    except Exception:  # noqa: BLE001
        f = None

    def hook(kind, value, tb):
        txt = "".join(traceback.format_exception(kind, value, tb))
        try:
            if f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + txt + "\n")
                f.flush()
        except Exception:  # noqa: BLE001
            pass
        sys.__stderr__ and sys.__stderr__.write(txt)
    sys.excepthook = hook
    try:
        import threading
        threading.excepthook = lambda a: hook(a.exc_type, a.exc_value, a.exc_traceback)
    except Exception:  # noqa: BLE001
        pass


def start_screen(settings):
    """En qué pantalla se abre RawFlow: donde la dejaste la última vez; si nunca la moviste y hay más de un monitor,
    en el que NO es el principal (el principal queda libre para ver trabajar a DxO, Imagen, Bridge…); si solo hay
    uno, en ese. None = dejar que el sistema decida."""
    from PySide6.QtGui import QGuiApplication
    screens = QGuiApplication.screens()
    if len(screens) < 2 or sys.platform != "win32":      # en el Mac se abre donde decide macOS, como siempre
        return None
    saved = str(settings.value("pantalla", "") or "")
    for s in screens:
        if saved and s.name() == saved:
            return s
    prim = QGuiApplication.primaryScreen()
    otros = [s for s in screens if s is not prim]
    return max(otros, key=lambda s: s.geometry().width() * s.geometry().height()) if otros else None


def restore_window(win) -> bool:
    """5-dic-2026 (4.65): la ventana vuelve con el tamaño y el sitio en que la cerraste. True = restaurada sin
    maximizar; False = maximizada (la primera vez, si la cerraste maximizada o si aquel monitor ya no está)."""
    from PySide6.QtGui import QGuiApplication
    s = win.settings
    if s.value("ventana_max", True, type=bool):
        if s.value("ventana") is not None:      # maximizada, pero en el monitor donde estaba
            try:
                g = QByteArray(s.value("ventana"))
                win.restoreGeometry(g)
            except Exception:  # noqa: BLE001
                pass
        return False
    try:
        g = s.value("ventana")
        if g is None or not win.restoreGeometry(QByteArray(g)):
            return False
    except Exception:  # noqa: BLE001
        return False
    r = win.frameGeometry()
    # que se vea de verdad: al menos su barra de título dentro de algún monitor (si no, Qt la deja fuera de la pantalla)
    for scr in QGuiApplication.screens():
        a = scr.availableGeometry()
        if a.intersects(r) and a.contains(r.topLeft() + QPoint(60, 10)):
            return True
    return False


AUTOPRUEBA_MODS = ("core", "pipeline", "informe", "seleccion", "seleccion_win", "imagen_ui", "luminar_mac",
                   "retouch_engine", "jpegmini_win", "ia_mac", "ia_mac_dialog", "clip_win", "gemma_win", "permissions",
                   "permissions_dialog", "update", "programas", "cineslide_mcp", "malas_dialog", "runscreen")


def _autoprueba(out: str) -> int:
    """(5.03) Solo para la prueba en un Mac de GitHub (RAWFLOW_AUTOPRUEBA=<archivo>): la app YA COMPILADA carga sus
    módulos, encuentra rfui y escribe el texto de «Copiar reporte» en <archivo>; sin abrir la ventana. 0 = bien."""
    import importlib
    import subprocess
    import traceback
    import rawflow
    lines, bad = [], 0
    # (21-dic-2026) también todo lo reorganizado en subcarpetas, con su nombre de siempre y con el nuevo
    names = list(dict.fromkeys(list(AUTOPRUEBA_MODS) + list(rawflow.NOMBRES) + list(rawflow.NOMBRES.values())))
    for m in names:
        try:
            importlib.import_module(f"rawflow.{m}")
            lines.append(f"OK módulo {m}")
        except Exception:  # noqa: BLE001
            bad += 1
            lines.append(f"FALLO módulo {m}: {traceback.format_exc()}")
    if sys.platform == "darwin":
        try:
            from rawflow.imagen_ui import _rfui      # (31-dic-2026: y que arranque en ESTE macOS; estaba, pero compilado solo para el 26)
            r = subprocess.run([_rfui(), "check"], capture_output=True, text=True, timeout=60)
            if r.returncode or "ax=" not in r.stdout:
                raise RuntimeError(f"no arranca ({r.returncode}): {(r.stderr or r.stdout).strip()[:300]}")
            lines.append(f"OK rfui {_rfui()} · {r.stdout.strip()}")
        except Exception as e:  # noqa: BLE001
            bad += 1
            lines.append(f"FALLO rfui: {e}")
    try:
        import cv2
        import numpy
        lines.append(f"OK OpenCV {cv2.__version__} · numpy {numpy.__version__}")
    except Exception as e:  # noqa: BLE001
        bad += 1
        lines.append(f"FALLO OpenCV: {e}")
    try:
        from rawflow import core, informe
        txt = informe.copy_text(core.user_settings())
        lines.append(f"OK reporte ({len(txt)} caracteres)")
        lines += ["", "=" * 20 + " REPORTE", txt]
    except Exception:  # noqa: BLE001
        bad += 1
        lines.append(f"FALLO reporte: {traceback.format_exc()}")
    Path(out).write_text("\n".join(lines), encoding="utf-8")
    return 1 if bad else 0


def main():
    traido = core.carpeta.al_abrir()        # (24-dic-2026) lo de una versión de antes, a su carpeta: antes que nada
    _crash_guard()
    if sys.platform == "win32":             # (23-dic-2026) con un lector vacío o un disco que se suelta, Windows abre «No
        try:                                # hay ningún disco en la unidad» y el programa se queda esperando a que alguien
            import ctypes                   # conteste (de noche, toda la cola). Así, el error le llega a RawFlow
            k = ctypes.windll.kernel32
            k.SetErrorMode(k.GetErrorMode() | 0x0001)       # SEM_FAILCRITICALERRORS
        except Exception:  # noqa: BLE001
            pass
    # Barra de tareas: icono y grupo propios, pero SOLO al abrir RawFlow desde el código (si no, sale como «Python»).
    # El RawFlow.exe instalado ya tiene los suyos; ponerle un identificador a mano hacía que Windows, al volver a
    # abrirlo desde la barra de tareas, buscara un programa llamado «rawflow.rawflow» (24-nov-2026: «Windows no
    # puede encontrar el archivo "rawflow.rawflow"»).
    if sys.platform == "win32" and not getattr(sys, "frozen", False):
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("RawFlow.RawFlow")
        except Exception:  # noqa: BLE001
            pass
    if hasattr(Qt, "HighDpiScaleFactorRoundingPolicy"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    # (9-dic-2026) ya no hay «Tamaño del texto» en ⚙: siempre al 100 % (un 115/130 % guardado antes no se aplica)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    QLocale.setDefault(QLocale(QLocale.Language.Spanish, QLocale.Country.Mexico))
    try:                                    # los botones de Qt («Sí», «No», «Aceptar»…) en español, no «Yes / No»
        from PySide6.QtCore import QLibraryInfo, QTranslator
        tr = QTranslator(app)
        if tr.load("qtbase_es", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
            app.installTranslator(tr)
    except Exception:  # noqa: BLE001
        pass
    if sys.platform == "win32":             # RawFlow es oscuro siempre: con Windows en tema claro los avisos salían con
        try:                                # letra blanca sobre fondo claro (ilegibles) y la barra de título, blanca
            app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
        except Exception:  # noqa: BLE001
            pass
    app.setStyle("Fusion")
    app.setFont(font(13))
    app.setStyleSheet(T.QSS)
    ux.install(app)                         # (4.81, mejoras 67, 79 y 81) mano, foco con Tab, botones que se aclaran suave
    app._rf_recolector = ux.Recolector(app)  # (22-dic-2026) la memoria se recoge solo en este hilo, nunca a mitad de Qt
    app.setWindowIcon(app_icon())
    if os.environ.get("RAWFLOW_AUTOPRUEBA"):
        sys.exit(_autoprueba(os.environ["RAWFLOW_AUTOPRUEBA"]))
    win = MainWindow()
    if traido.traidos or traido.fallos or traido.quedan:
        win._log(f"RawFlow, ahora todo en «{core.carpeta.raiz()}»: " + (", ".join(traido.traidos[:12]) or "nada que traer")
                 + (f" · ⚠ queda fuera: {traido.texto()}" if traido.fallos else "")
                 + (" · ⚠ la IA sigue en el otro disco (funciona igual): vuelve a pasar el instalador para traerla" if traido.quedan else ""))
    app.aboutToQuit.connect(win.shutdown)   # también al salir con ⌘Q o desde el Dock
    import threading
    from rawflow.pipeline import close_on_launch    # al abrir: UTM y los programas del proceso, cerrados (en segundo plano)
    threading.Thread(target=close_on_launch, args=(win._log,), daemon=True, name="cerrar-al-abrir").start()
    scr = start_screen(win.settings)        # con dos monitores: por defecto en el OTRO (el que no es el principal)
    if scr is not None:
        g = scr.availableGeometry()
        win.setGeometry(g.x() + 40, g.y() + 40, min(1280, g.width() - 80), min(820, g.height() - 80))
    from rawflow import titlebar
    titlebar.setup(win)                     # (9-dic-2026) Windows: sin su barra de título; — ▢ ✕ dentro de RawFlow
    win._frameless = titlebar.ON
    tint_titlebar(win)                      # Windows 11: el borde fino, del color de la ventana
    if restore_window(win):                 # (4.65) como la dejaste: tamaño, sitio y monitor
        win.show()
    else:
        win.showMaximized()                 # la primera vez (o si la dejaste maximizada): ocupando la pantalla
    win.start_update_check()                # ¿hay versión nueva en GitHub? (en segundo plano)
    win.start_programs_check()              # ¿actualizaciones en DxO, Imagen, Bridge, Retouch4me, Luminar?
    QTimer.singleShot(6000, win.offer_telemetry_off)   # Windows: telemetrías fuera (una vez por equipo)
    anim.fade_in_window(win)
    code = app.exec()
    win.shutdown()
    if win.threads_alive():                 # algo no paró a tiempo: salir sin destruir hilos vivos (sin aviso de fallo)
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    sys.exit(code)


if __name__ == "__main__":
    main()
