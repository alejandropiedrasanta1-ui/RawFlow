"""(4.81, «APLICA TODO» de las 100 mejoras de interfaz y animaciones, 8-dic-2026) Piezas comunes de la interfaz:

- AppPolish: en TODA la app, la mano en lo que se pulsa (79), el foco visible solo con Tab (81) y el fondo de los
  botones que se aclara suave al pasar el ratón (67), en vez de saltar.
- Toast: avisos leves que entran deslizando abajo y se van solos (52).
- friendly_path: «Escritorio › 8 dic 2026» en vez de la ruta entera (27).
- TaskbarProgress: el avance en el botón de la barra de tareas de Windows y en el Dock del Mac (40).
- progress_icon: el icono de la bandeja con un anillo de avance (97, 98).
- chime: un sonido suave al terminar, que se puede apagar (47).
- historial: los últimos eventos con su duración y sus fotos (49).
- export_settings / import_settings: pasar los ajustes a otro equipo, sin claves (100).
- NOVEDADES: lo nuevo de cada versión, en 3 líneas, la primera vez que se abre (99).
- Recolector: la memoria de Python se recoge solo en el hilo de la interfaz (22-dic-2026).
"""
from __future__ import annotations

import json
import re
import math
import os
import sys
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QApplication, QDialog, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QWidget)

from rawflow import anim
from rawflow import theme as T


# ------------------------------------------------------------------ AppPolish (mejoras 67, 79, 81)
class _HoverVeil(QWidget):
    """Capa encima de un botón que lo aclara al pasar el ratón con un fundido de 120 ms (el QSS solo sabe saltar)."""

    def __init__(self, b: QAbstractButton, radius: float, peak: int):
        super().__init__(b)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.r, self.peak, self.k = radius, peak, 0.0
        self.a = QVariantAnimation(self, duration=120, easingCurve=QEasingCurve.Type.OutCubic)
        self.a.valueChanged.connect(self._step)
        self.setGeometry(b.rect())
        self.hide()

    def _step(self, v):
        self.k = float(v)
        self.setVisible(self.k > 0.01)
        self.update()

    def to(self, on: bool):
        target = 1.0 if on else 0.0
        if T.reduce_motion():
            self.a.stop()
            self._step(target)
            return
        self.a.stop()
        self.a.setDuration(anim.dur(120 if on else 160))
        self.a.setStartValue(self.k)
        self.a.setEndValue(target)
        self.a.start()

    def paintEvent(self, _):  # noqa: N802
        if self.k <= 0.01:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        rad = min(self.r, r.height() / 2)
        path.addRoundedRect(r, rad, rad)
        p.fillPath(path, QColor(255, 255, 255, int(self.peak * self.k)))


_NO_VEIL = {"primary", "ghost", "kindPill", "gearButton", "danger"}


def _veil_for(b) -> _HoverVeil | None:
    v = getattr(b, "_rf_veil", None)
    if v is not None:
        return v
    from rawflow.widgets import SwitchButton
    if not isinstance(b, QPushButton) or isinstance(b, SwitchButton) or b.objectName() in _NO_VEIL \
            or b.isFlat() or b.property("noveil"):
        return None
    rad = T.R_CHIP if b.objectName() == "chipButton" else T.R_BTN
    v = b._rf_veil = _HoverVeil(b, rad, 12)
    return v


class AppPolish(QObject):
    """Filtro de eventos de TODA la app (QApplication.installEventFilter). Solo mira 6 tipos de evento: barato."""
    _TYPES = {QEvent.Type.Polish, QEvent.Type.FocusIn, QEvent.Type.FocusOut, QEvent.Type.Enter, QEvent.Type.Leave,
              QEvent.Type.Resize, QEvent.Type.ToolTip, QEvent.Type.Show}

    def eventFilter(self, obj, ev):  # noqa: N802
        t = ev.type()
        if t not in self._TYPES:
            return False
        if t == QEvent.Type.ToolTip:               # (25-dic-2026) la interfaz nueva no suelta información al pasar el ratón
            return T.NUEVA
        try:
            if t == QEvent.Type.Show:
                # (1-ene-2027) Historial, Registro, «Fotos malas»…: salían con la barra gris de Windows y el icono verde de antes encima del negro
                if T.NUEVA and isinstance(obj, QDialog) and obj.isWindow() and not obj.windowFlags() & Qt.WindowType.FramelessWindowHint:
                    from rawflow.widgets import barra_negra
                    barra_negra(obj)
                return False
            if t == QEvent.Type.Polish:
                if isinstance(obj, QAbstractButton) and obj.cursor().shape() == Qt.CursorShape.ArrowCursor:
                    obj.setCursor(Qt.CursorShape.PointingHandCursor)          # (79) la mano en todo lo que se pulsa
                if T.NUEVA and isinstance(obj, QPushButton):
                    from rawflow.widgets import con_aire
                    con_aire(obj)
            elif t in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
                if isinstance(obj, (QAbstractButton, QLineEdit)):
                    kb = t == QEvent.Type.FocusIn and ev.reason() in (Qt.FocusReason.TabFocusReason,
                                                                       Qt.FocusReason.BacktabFocusReason)
                    if bool(obj.property("kbfocus")) != kb:                   # (81) anillo SOLO con el teclado
                        obj.setProperty("kbfocus", kb)
                        obj.style().unpolish(obj)
                        obj.style().polish(obj)
            elif t in (QEvent.Type.Enter, QEvent.Type.Leave):
                if isinstance(obj, QPushButton):
                    v = _veil_for(obj)
                    if v is not None:
                        v.setGeometry(obj.rect())
                        v.raise_()
                        v.to(t == QEvent.Type.Enter and obj.isEnabled())
            elif t == QEvent.Type.Resize:
                v = getattr(obj, "_rf_veil", None)
                if v is not None:
                    v.setGeometry(obj.rect())
        except RuntimeError:          # (el widget se está borrando)
            pass
        return False


def install(app: QApplication) -> AppPolish:
    f = AppPolish(app)
    app.installEventFilter(f)
    app._rf_polish = f
    return f


# ------------------------------------------------------------------ Recolector (22-dic-2026)
class Recolector(QObject):
    """La basura de Python (objetos que se apuntan unos a otros) se recoge SOLO aquí: en el hilo de la interfaz y entre
    dos eventos. En automático salta en el hilo que toque (medido con la ventana abierta: 10 de 10 veces en otro) y Qt no
    aguanta que le borren desde otro hilo un temporizador o una animación en marcha: con PySide solo, 15 caídas de 15
    (0xC0000005); en este hilo, ninguna. A RawFlow no le ha pasado, y así no puede pasarle. Con los mismos umbrales que
    Python: ≈0,3 ms lo reciente y 14 ms todo, cada varios minutos."""
    CADA_MS = 1000

    def __init__(self, parent=None):
        super().__init__(parent)
        import gc
        self._gc, self.umbral = gc, gc.get_threshold()
        gc.disable()
        self._t = QTimer(self)
        self._t.setInterval(self.CADA_MS)
        self._t.timeout.connect(self.mira)
        self._t.start()

    def mira(self) -> int:
        """Recoge si ya toca (lo reciente casi siempre; todo, de vez en cuando). Cuántos objetos soltó."""
        n = self._gc.get_count()
        toca = [i for i in range(3) if n[i] > self.umbral[i]]
        if 0 not in toca:                          # casi nada nuevo desde la última vez
            return 0
        return self._gc.collect(2 if toca == [0, 1, 2] else 1 if 1 in toca else 0)


# ------------------------------------------------------------------ Toast (mejora 52)
class Toast(QWidget):
    """Aviso leve abajo en el centro: entra deslizando, se va solo. `kind`: info, ok, warn, error."""
    COLORS = {"info": T.TEXT, "ok": T.OK, "warn": T.WARN, "error": T.DANGER}
    ICONS = {"info": "ph.info", "ok": "ph.check-circle", "warn": "ph.warning", "error": "ph.warning-circle"}
    _live: list[Toast] = []

    def __init__(self, host: QWidget, text: str, kind: str = "info", ms: int = 4200,
                 action: tuple | None = None, icon: str = ""):
        super().__init__(host)
        self.kind = kind
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("toast")
        c = self.COLORS.get(kind, T.TEXT)
        self.setStyleSheet(f"#toast {{ background: rgba(28,31,38,0.97); border: 1px solid {T.BORDER_HI}; "
                           f"border-radius: {T.R_CARD}px; }} #toast QLabel {{ background: transparent; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 12 if action else 18, 10)
        lay.setSpacing(10)
        try:
            if T.NUEVA and not icon:               # (31-dic-2026) en la interfaz nueva, el icono se dibuja solo
                from rawflow.ui.isla_piezas import Firma
                ic = Firma(kind if kind in self.ICONS else "info", c)
            else:
                from rawflow.ui.iconos import qta
                ic = QLabel()
                ic.setPixmap(qta.icon(icon or self.ICONS.get(kind, "ph.info"), color=c).pixmap(18, 18))
            lay.addWidget(ic)
        except Exception:  # noqa: BLE001
            pass
        self.lbl = QLabel(text)
        self.lbl.setStyleSheet(f"color:{T.TEXT}; font-size:{T.FS['base']}px; font-weight:500;")
        self.lbl.ensurePolished()
        one_line = self.lbl.sizeHint().width()          # en una línea si cabe (antes partía hasta los cortos)
        if one_line > 560:
            self.lbl.setWordWrap(True)
            self.lbl.setFixedWidth(560)
        else:
            self.lbl.setFixedWidth(one_line + 2)
        lay.addWidget(self.lbl, 1)
        if action:
            b = QPushButton(action[0], objectName="chipButton")
            b.setFixedHeight(28)
            b.setProperty("tone", "accent")
            b.clicked.connect(lambda: (action[1](), self.close_now()))
            lay.addWidget(b)
        self.adjustSize()
        if T.NUEVA:                                # (con el radio mayor que medio alto, Qt deja las esquinas de caja)
            self.setStyleSheet(f"#toast {{ background: #000000; border: none; border-radius: {min(21, self.height() // 2)}px; }}"
                               " #toast QLabel { background: transparent; }")
        self.eff = QGraphicsOpacityEffect(self)
        self.eff.setOpacity(0.0)
        self.setGraphicsEffect(self.eff)
        self.k = 0.0
        self.a = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=anim.dur(anim.ENTER_MS + 60),
                                   easingCurve=anim.EASE_ENTER)
        self.a.valueChanged.connect(self._step)
        mine = [t for t in Toast._de(host) if not getattr(t, "_closing", False)]
        for old in mine[:max(0, len(mine) - 2)]:        # como mucho 3 a la vez: el más viejo se va
            old.close_now()
        Toast._live.append(self)
        # (17-dic-2026, fallos.log del 16-dic: «'Toast' object has no attribute 'timer'» y «… '_paused'») con el ratón
        # ya encima, show() manda enterEvent al momento: el temporizador y su estado tienen que existir ANTES de show()
        self.timer = QTimer(self, singleShot=True, interval=ms, timeout=self.close_now)
        # (14-dic-2026, «microanimaciones») Una línea fina abajo enseña lo que le queda y, con el ratón encima, el aviso
        # se queda quieto (para leerlo con calma; al salir, sigue con lo que le quedaba, al menos 1,2 s)
        import time as _t
        self._clock = _t.monotonic
        self._ms, self._left = ms, ms / 1000.0
        self._t_end = self._clock() + self._left
        self._paused = False
        self.bar = anim.frame_timer(self, 33, self.update)
        self._place()
        self.show()
        self.raise_()
        if T.reduce_motion():
            self._step(1.0)
        else:
            self.a.start()
        if not self._paused:
            self._t_end = self._clock() + self._left
            self.timer.start()
        if not T.reduce_motion():
            self.bar.start()
        host.installEventFilter(self)

    @property
    def host(self) -> QWidget | None:
        """Su ventana. (22-dic-2026) Se le pregunta a Qt, NO se guarda: si el aviso era lo último que la sujetaba, al
        borrarse él Python borraba la ventana, y ella lo borraba a él otra vez a mitad (0xC0000005 en Qt6Widgets
        +0x3ec170). Tumbaba las pruebas 60 s después de la de los avisos, en la que tocara. En la app no pasaba: van sobre
        la ventana principal o algo suyo."""
        return self.parentWidget()

    @classmethod
    def _de(cls, host) -> list[Toast]:
        """Los avisos de esa ventana, el más viejo primero. Los que se fueron con la suya se olvidan."""
        out = []
        for t in list(cls._live):
            try:
                if t.parentWidget() is host:
                    out.append(t)
            except RuntimeError:                  # (su ventana se cerró con él dentro)
                cls._live.remove(t)
        return out

    def remaining(self) -> float:
        """Lo que le queda (0..1) antes de irse solo."""
        left = self._left if self._paused else max(0.0, self._t_end - self._clock())
        return max(0.0, min(1.0, left / max(0.001, self._ms / 1000.0)))

    def enterEvent(self, e):  # noqa: N802
        if not getattr(self, "_closing", False) and self.timer.isActive():
            self._left = max(0.0, self._t_end - self._clock())
            self._paused = True
            self.timer.stop()
            self.bar.stop()                       # (quieta: no hace falta repintar)
            self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        if self._paused and not getattr(self, "_closing", False):
            self._paused = False
            self._left = max(1.2, self._left)
            self._t_end = self._clock() + self._left
            self.timer.start(int(self._left * 1000))
            if not T.reduce_motion():
                self.bar.start()
        super().leaveEvent(e)

    def paintEvent(self, e):  # noqa: N802
        super().paintEvent(e)
        if T.reduce_motion():
            return
        k = self.remaining()
        if k <= 0.0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QColor(self.COLORS.get(self.kind, T.TEXT))
        c.setAlpha(110 if self._paused else 70)
        inset = 24 if T.NUEVA else T.R_CARD
        w = (self.width() - 2 * inset) * k
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(inset, self.height() - 3.5, w, 2), 1, 1)

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() == QEvent.Type.Resize and obj is self.host:
            self._place()
        return False

    def _slot(self) -> int:
        live = Toast._de(self.host)
        return live.index(self) if self in live else 0

    def _target_y(self) -> int:
        """(31-dic-2026) Detrás de los que ya están, con lo que mide cada uno: se contaba la altura de este, y uno corto detrás de otro de
        varias líneas salía encima de él."""
        antes = Toast._de(self.host)[:self._slot()]
        if T.NUEVA:
            return 14 + sum(t.height() + 8 for t in antes)
        return self.host.height() - 70 - self.height() - sum(t.height() + 10 for t in antes)

    def _place(self):
        try:
            h = self.host
            by = getattr(self, "_by", None)
            y0 = int(round(by)) if by is not None else self._target_y()
            dy = int((-30 if T.NUEVA else 16) * (1.0 - self.k))
            self.move(QPoint((h.width() - self.width()) // 2, y0 + dy))
        except RuntimeError:
            pass

    def _glide(self) -> None:
        """(14-dic-2026) Se fue el aviso de debajo: este baja a su sitio deslizándose (antes, de golpe)."""
        try:
            to = self._target_y()
            fr = self.y() - int((-30 if T.NUEVA else 16) * (1.0 - self.k))
        except RuntimeError:
            return
        old = getattr(self, "_glide_a", None)
        if old is not None:
            old.stop()
        if abs(to - fr) < 2 or T.reduce_motion() or not self.isVisible():
            self._by = None
            self._place()
            return
        a = QVariantAnimation(self, startValue=float(fr), endValue=float(to), duration=anim.dur(anim.MOVE_MS - 80),
                              easingCurve=anim.EASE_MOVE)

        def step(v):
            self._by = float(v)
            self._place()

        def done():
            self._by = None
            self._place()
        a.valueChanged.connect(step)
        a.finished.connect(done)
        self._glide_a = a
        a.start()

    def _step(self, v):
        self.k = float(v)
        try:
            self.eff.setOpacity(self.k)
        except RuntimeError:
            return
        self._place()

    def close_now(self):
        if getattr(self, "_closing", False):
            return
        self._closing = True
        try:
            self.bar.stop()
        except (AttributeError, RuntimeError):
            pass

        def gone():
            if self in Toast._live:
                Toast._live.remove(self)
            for t in list(Toast._live):
                try:
                    t._glide()
                except RuntimeError:
                    pass
            self.deleteLater()
        if T.reduce_motion():
            gone()
            return
        self.a.stop()
        self.a.setDuration(anim.dur(anim.EXIT_MS))
        self.a.setEasingCurve(anim.EASE_EXIT)
        self.a.setStartValue(self.k)
        self.a.setEndValue(0.0)
        self.a.finished.connect(gone)
        self.a.start()


def toast(host: QWidget, text: str, kind: str = "info", ms: int = 4200, action=None, icon: str = "") -> Toast | None:
    try:
        if host is None or not host.isVisible():
            return None
        return Toast(host, text, kind, ms, action, icon)
    except RuntimeError:
        return None


# ------------------------------------------------------------------ rutas amables (mejora 27)
def friendly_path(p) -> str:
    """«C:/Users/ana/Desktop/8 dic 2026» → «Escritorio › 8 dic 2026». Lo que no cuelga de una carpeta conocida va
    con su unidad («E: › Eventos › Boda»)."""
    try:
        p = Path(p)
        home = Path.home()
        known = [(home / "OneDrive" / "Escritorio", "Escritorio"), (home / "OneDrive" / "Desktop", "Escritorio"),
                 (home / "Desktop", "Escritorio"), (home / "Escritorio", "Escritorio"),
                 (home / "Documents", "Documentos"), (home / "Pictures", "Imágenes"), (home / "Downloads", "Descargas"),
                 (home, "Inicio")]
        for base, name in known:
            try:
                rel = p.relative_to(base)
            except ValueError:
                continue
            return " › ".join([name] + list(rel.parts))
        parts = list(p.parts)
        if parts and (parts[0].endswith("\\") or parts[0].endswith("/")):
            parts[0] = parts[0].rstrip("\\/") or "/"
        if len(parts) > 1 and parts[0] == "/" and parts[1] == "Volumes" and len(parts) > 2:
            parts = parts[2:]                                      # Mac: «/Volumes/Disco/…» → «Disco › …»
        return " › ".join(parts)
    except Exception:  # noqa: BLE001
        return str(p)


# ------------------------------------------------------------------ barra de tareas / Dock (mejora 40)
class TaskbarProgress:
    """El avance del evento en el botón de RawFlow de la barra de tareas (Windows, ITaskbarList3) o en el Dock (Mac,
    con el porcentaje en el globo, si PyObjC está). Si algo falla, no hace nada (es solo un adorno)."""
    NOPROGRESS, INDETERMINATE, NORMAL, ERROR, PAUSED = 0, 1, 2, 4, 8

    def __init__(self, win: QWidget):
        self.win, self.tb, self.ok = win, None, False
        self._last = None
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes

                class GUID(ctypes.Structure):
                    _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort),
                                ("d", ctypes.c_ubyte * 8)]
                ole32 = ctypes.windll.ole32
                ole32.CoInitialize(None)          # (ya iniciado por Qt: no pasa nada)
                clsid, iid = GUID(), GUID()
                ole32.CLSIDFromString("{56FDF344-FD6D-11d0-958A-006097C9A090}", ctypes.byref(clsid))
                ole32.CLSIDFromString("{ea1afb91-9e28-4b86-90e9-9e9f8a5eefaf}", ctypes.byref(iid))
                ptr = ctypes.c_void_p()
                if ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(ptr)) != 0 \
                        or not ptr.value:
                    return
                vt = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                HR = ctypes.c_long
                self._init = ctypes.WINFUNCTYPE(HR, ctypes.c_void_p)(vt[3])
                self._val = ctypes.WINFUNCTYPE(HR, ctypes.c_void_p, wintypes.HWND, ctypes.c_ulonglong,
                                               ctypes.c_ulonglong)(vt[9])
                self._state = ctypes.WINFUNCTYPE(HR, ctypes.c_void_p, wintypes.HWND, ctypes.c_int)(vt[10])
                self._rel = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vt[2])
                self.tb = ptr
                self.ok = self._init(ptr) == 0
            except Exception:  # noqa: BLE001
                self.ok = False
        elif sys.platform == "darwin":
            try:
                import AppKit  # noqa: F401  (PyObjC; si no está, el Dock se queda como siempre)
                self.ok = True
            except Exception:  # noqa: BLE001
                self.ok = False

    def set(self, frac: float | None, state: int = NORMAL) -> None:
        """frac 0..1; None = sin barra. state: NORMAL, INDETERMINATE, ERROR, PAUSED."""
        if not self.ok:
            return
        key = (None if frac is None else round(frac, 3), state)
        if key == self._last:
            return
        self._last = key
        try:
            if sys.platform == "win32":
                hwnd = int(self.win.winId())
                if frac is None:
                    self._state(self.tb, hwnd, self.NOPROGRESS)
                else:
                    self._state(self.tb, hwnd, state)
                    if state != self.INDETERMINATE:
                        self._val(self.tb, hwnd, int(max(0.0, min(1.0, frac)) * 1000), 1000)
            elif sys.platform == "darwin":
                import AppKit
                tile = AppKit.NSApp.dockTile()
                tile.setBadgeLabel_("" if frac is None else f"{int(round(max(0.0, min(1.0, frac)) * 100))}%")
        except Exception:  # noqa: BLE001
            self.ok = False

    def close(self):
        self.set(None)
        if sys.platform == "win32" and self.tb is not None:
            try:
                self._rel(self.tb)
            except Exception:  # noqa: BLE001
                pass
            self.tb = None
            self.ok = False


# ------------------------------------------------------------------ icono con anillo de avance (mejoras 97 y 98)
def progress_icon(base: QIcon, frac: float | None, fail: bool = False) -> QIcon:
    """El icono de RawFlow con un anillo lima que se llena (bandeja de Windows y barra de menús del Mac)."""
    S = 64
    pm = QPixmap(S, S)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    base.paint(p, 10, 10, S - 20, S - 20)
    if frac is not None:
        pen = QPen(QColor(255, 255, 255, 50), 6)
        p.setPen(pen)
        p.drawEllipse(QRectF(4, 4, S - 8, S - 8))
        pen.setColor(QColor(T.DANGER if fail else T.ACCENT))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        span = int(-360 * 16 * max(0.02, min(1.0, frac)))
        p.drawArc(QRectF(4, 4, S - 8, S - 8), 90 * 16, span)
    p.end()
    return QIcon(pm)


# ------------------------------------------------------------------ sonido al terminar (mejora 47)
_CHIME: list = []


def _chime_wav() -> str | None:
    """Dos notas suaves (Mi y Si, con caída) en un .wav temporal: se hace una vez."""
    if _CHIME:
        return _CHIME[0]
    try:
        import struct
        import tempfile
        import wave
        rate = 44100
        path = Path(tempfile.gettempdir()) / "rawflow_fin.wav"
        frames = bytearray()
        n = int(rate * 1.1)
        for i in range(n):
            t = i / rate
            v = 0.0
            for f0, t0 in ((659.25, 0.0), (987.77, 0.16)):
                if t >= t0:
                    tt = t - t0
                    env = min(1.0, tt / 0.012) * math.exp(-tt * 4.2)
                    v += 0.22 * env * (math.sin(2 * math.pi * f0 * tt) + 0.25 * math.sin(4 * math.pi * f0 * tt))
            frames += struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767))
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(bytes(frames))
        _CHIME.append(str(path))
        return str(path)
    except Exception:  # noqa: BLE001
        return None


def chime(ok: bool = True) -> None:
    """Suena el aviso de fin (o el del sistema si falló). Se apaga en ⚙ › «Sonido al terminar»."""
    try:
        if sys.platform == "win32":
            import winsound
            wav = _chime_wav() if ok else None
            if wav:
                winsound.PlaySound(wav, winsound.SND_FILENAME | winsound.SND_ASYNC)
            else:
                winsound.PlaySound("SystemHand", winsound.SND_ALIAS | winsound.SND_ASYNC)
        elif sys.platform == "darwin":
            import subprocess
            snd = "/System/Library/Sounds/Glass.aiff" if ok else "/System/Library/Sounds/Basso.aiff"
            subprocess.Popen(["afplay", snd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            QApplication.beep()
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ historial de eventos (mejora 49)
def history_path(log: Path) -> Path:
    return Path(log).with_name("historial.json")


def history_load(log: Path) -> list:
    try:
        data = json.loads(history_path(log).read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def history_add(log: Path, entry: dict, keep: int = 300) -> None:
    items = history_load(log)
    items.append(entry)
    try:
        p = history_path(log)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(items[-keep:], ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def history_csv(items: list, path: Path, dec: str = "") -> int:
    """(20-dic-2026, MEJORAS-400 nº 171) El historial de eventos a un .csv (se abre en Excel): fecha, evento, fotos,
    minutos, si terminó bien, el error y la carpeta. Con «;» y BOM: el Excel en español lo abre en columnas. Devuelve
    cuántas filas escribió. `dec`: el separador decimal; "" = el de este equipo (22-dic-2026: siempre con coma, un Excel
    de Guatemala, donde la coma es la de los miles, leería «43,9» minutos como 439)."""
    import csv
    if not dec:
        from PySide6.QtCore import QLocale
        dec = QLocale.system().decimalPoint() or "."
    rows = 0
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["fecha", "evento", "fotos", "minutos", "terminado", "error", "carpeta"])
        for it in items:
            seg = float(it.get("segundos") or 0)
            w.writerow([str(it.get("fecha", "")).replace("T", " "), it.get("nombre", ""), int(it.get("fotos") or 0),
                        f"{seg / 60:.1f}".replace(".", dec), "sí" if it.get("ok") else "no", it.get("error", "") or "",
                        it.get("carpeta", "")])
            rows += 1
    return rows


# ------------------------------------------------------------------ exportar / importar ajustes (mejora 100)
_SECRET = ("key", "clave", "token", "api", "apikey", "password", "contrasena", "secret")
_SKIP = ("geometry", "window", "ventana", "pantalla", "screen", "pendiente", "telemetr")
# de este equipo y nada más: lo que ya vio, lo que se pidió una vez, el usuario de la máquina virtual
_LOCAL = {"problemas_vistos", "perms_shown_v2", "version_vista", "tour_visto", "vm_user", "pasos_version"}
_PATHS = {"dxo_path", "dest_base_v2", "copia_destino"}     # rutas: solo si existen en el equipo que importa


def _exportable(k: str) -> bool:
    low = k.lower()
    words = [w for w in re.split(r"[^a-z0-9]+", low) if w]       # por palabras: «modo_rapido» no es «api»
    return (not any(w in _SECRET or w.endswith(("key", "token", "password")) for w in words)
            and not any(x in low for x in _SKIP) and low not in _LOCAL)


def export_settings(settings, path: Path) -> int:
    """Los ajustes a un .json (sin claves ni contraseñas, ni el tamaño/sitio de la ventana). Devuelve cuántos."""
    out = {}
    for k in settings.allKeys():
        if not _exportable(k):
            continue
        v = settings.value(k)
        try:
            json.dumps(v)
        except (TypeError, ValueError):
            v = str(v)
        out[k] = v
    from rawflow import __version__
    Path(path).write_text(json.dumps({"rawflow": __version__, "ajustes": out}, ensure_ascii=False, indent=1),
                          encoding="utf-8")
    return len(out)


def import_settings(settings, path: Path) -> int:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    items = data.get("ajustes") if isinstance(data, dict) else None
    if not isinstance(items, dict):
        raise ValueError("Ese archivo no tiene ajustes de RawFlow.")
    n = 0
    for k, v in items.items():
        if not _exportable(k):
            continue
        if k in _PATHS and v and not Path(str(v)).exists():
            continue                                   # esa carpeta / ese programa no está en este equipo
        settings.setValue(k, v)
        n += 1
    settings.sync()
    return n


# ------------------------------------------------------------------ novedades (mejora 99)
NOVEDADES = {      # (15-dic-2026, mejora 478) al día otra vez: se dejó de llenar en la 4.86
    "5.50": ["Pasa el ratón por cualquier opción de ⚙ › General: un video corto te enseña lo que hace.",
             "Soporte, más limpio: sin la lista de atajos. Las teclas siguen funcionando."],
    "5.49": ["«Actualizaciones» pregunta ya por los siete programas, todos a la vez, y dice cuál tiene una versión nueva.",
             "JPEGmini se actualiza desde aquí, como Imagen y Retouch4me. Los demás se abren con «Abrir» y se ponen solos.",
             "La interfaz, repasada pantalla por pantalla: botones, calendario, Historial, Registro, Pasos y Programas."],
    "5.48": ["«Actualizaciones» y «Chequeo» ya no te sacan de Programas: Ajustes se queda abierto hasta que lo cierres tú.",
             "Al actualizar un programa, RawFlow sigue mirando los demás, y cada uno conserva lo que ya contestó.",
             "Las esquinas de Ajustes, limpias: sin la raya gris que les ponía Windows."],
    "5.47": ["RawFlow entero en una sola carpeta, en el disco que elijas. Ahí van también tus eventos, en «EVENTOS».",
             "El instalador descarga la IA él solo (hasta 26 GB). Puedes dejarla para después: al volver a abrirlo, sigue donde iba.",
             "Al acabar, el instalador comprueba pieza por pieza que quedó todo y que funciona; si algo falla, lo repara al abrirlo otra vez.",
             "En el Mac, igual: ya no va a Aplicaciones. Eliges el disco y todo queda junto.",
             "El instalador te avisa si en ese disco ya no cabría una boda, y al mudar de disco dice cuánto falta.",
             "Mientras descarga la IA ves cada pieza, y si algo no queda bien, «Reparar» lo arregla ahí mismo.",
             "⚙ › Programas busca de verdad las versiones nuevas de Imagen y Retouch4me, y las pone con «Actualizar».",
             "También para el Mac: la interfaz nueva, las caras en tus fotos y la IA local, otra vez en Ajustes.",
             "En cada paso ves las fotos de ese evento, también si lo sigues otro día sin la memoria puesta.",
             "El nombre ya lleva la fecha de la boda, sacada de las fotos, y no la del día en que las copias.",
             "Cada paso termina a su manera, y su ✓ vuela a la barra. Al acabar, ves en qué se fue la noche.",
             "RawFlow maneja Imagen, Bridge y Luminar sin tu ratón ni tu teclado; si alguno no obedece, espera a que hagas una pausa.",
             "Imagen cambió sus botones de descarga el 31 de diciembre: RawFlow ya conoce los nuevos y los de antes.",
             "Nada se pone delante de la pantalla de proceso, y tus ventanas no se cuelan en su monitor.",
             "Retouch4me y Luminar enseñan el antes y el después de verdad, y cada foto apartada dice por qué.",
             "Modo selección, en grande: cada foto apartada dice por qué, y al final ves el evento entero, con las buenas a color.",
             "Pasos y Programas enseñan en tu foto lo que hace cada uno, y en Programas ves su versión.",
             "Al acabar sale «Revisar», para recuperar alguna de las apartadas: se escondía nada más aparecer.",
             "La cola enseña la foto de cada evento. Y si algo se para, tu foto sigue ahí, con lo que pasó debajo.",
             "Con un solo monitor, «Fotos malas» sale delante: se abría debajo y el evento esperaba dos minutos.",
             "Si se va la luz mientras cambias RawFlow de disco, al volver sigue donde iba y no olvida ningún evento.",
             "Arreglado en el Mac: «Parar» desaparecía durante el evento, y «Permisos» no cabía en pantallas pequeñas."],
    "5.46": ["Interfaz nueva, en blanco y negro: tu foto en grande y una pieza negra que cambia de forma. La de siempre sigue en ⚙ › General.",
             "Instalador nuevo: eliges el disco o la carpeta, y ahí va todo RawFlow, también la IA y los ajustes. Nada queda fuera.",
             "Cada paso enseña en tu foto lo que está haciendo: la lupa de DxO, el encuadre de Imagen, la luz de Luminar…",
             "Al terminar, tus fotos finales salen como copias en papel, y el resultado trae sus cifras: fotos, tiempo y apartadas.",
             "El inicio dice con movimiento lo que espera y lo que lee, y en qué paso se va el tiempo.",
             "Ajustes casi sin letra: cada opción es un dibujo que se mueve; al pasar por ella, te dice qué hace. Todo cabe sin bajar.",
             "Los pasos, unidos por una línea: apagas uno y lo rodea, y ves qué parte de la noche se lleva cada uno.",
             "La pantalla de proceso dibuja la CPU, la tarjeta gráfica y la memoria; el inicio, el sitio del disco.",
             "Historial nuevo: cuándo fue cada evento, cuánto tardó y, si se paró, por qué.",
             "La Selección, centrada y sin saltos entre fotos verticales y horizontales.",
             "La IA de la Selección usa menos tarjeta gráfica y la suelta en cuanto acaba.",
             "Arreglado: un DNG que ya venía revelado paraba el evento en Imagen. Ahora sigue desde ahí, sin repetir ni cobrar.",
             "Arreglado: si Bridge seguía abierto, actualizar RawFlow podía dejarla sin arrancar."],
    "5.44": ["Bridge abre la exportación aunque estés usando el PC: RawFlow se la pide directamente, sin ratón.",
             "Si Bridge pierde la selección, RawFlow vuelve a elegir todas las fotos antes de exportar."],
    "5.43": ["Lo ya entregado no vuelve a pasar por Luminar al recuperar una foto mala, aunque tengas algo tuyo en «Fotos finales».",
             "Si una foto entregada está abierta en otro programa, RawFlow te dice cuál es y espera a que la cierres.",
             "Un corte de luz ya no estropea el historial de tiempos ni la cola de la noche."],
    "5.42": ["Bodas y XV: las fotos finales se llaman por su parte: Maquillaje 001, Iglesia 001, Recepción 001… (⚙ › General).",
             "Al terminar se borran los RAW, nunca un DNG: los de las apartadas quedan en «Fotos malas», con su motivo.",
             "Recupera fotos malas con el evento ya terminado: salen detrás de las entregadas, que no se tocan.",
             "Lo que pongas tú en «Fotos finales» (portada, carpetas, otros nombres) se queda como está al seguir el evento.",
             "Dos cámaras con la misma numeración: cada foto con su DNG y su número, sin mezclarse.",
             "La barra de cada paso, más limpia: sin la rayita de lo estimado.",
             "Selección IA: la misma pose con otra familia ya no es repetida, y cuida más los besos y los abrazos.",
             "Selección IA: quita más repetidas de verdad y aparta menos fotos buenas por un defecto que no tenían.",
             "Varios eventos en una memoria: se hacen todos, y el PC no se apaga hasta acabar el último.",
             "Varias memorias: la siguiente entra limpia y con su nombre, y «Parar» ya no vuelve a empezar solo.",
             "Soporte › «Este equipo»: la huella de tu PC, su IP, MAC, ID de Windows y números de serie, para copiar.",
             # (22-dic-2026)
             "Cuenta nueva de Imagen: RawFlow le pone solo su perfil CLEAN & CRISP.",
             "⚙ › Programas › «Chequeo»: abre el perfil de cada programa, dice qué lleva y pone el que falte.",
             "«Chequeo» también dice si Imagen tiene marcadas sus 5 herramientas, sin abrirla.",
             "Nunca medio evento: si la copia se corta o sacas la memoria, al ponerla otra vez RawFlow sigue ese evento.",
             "La memoria se expulsa solo si no le queda ninguna foto sin copiar; si una carpeta no se deja leer, lo dice.",
             "Si se desconecta el disco del evento, lo dice; al conectarlo otra vez, «Reintentar» sigue donde iba.",
             "Cola: si falta la memoria de un evento, lo deja apuntado y sigue con el siguiente.",
             "Cola con un solo lector: sacas una tarjeta, pones la siguiente en la misma ranura y también entra.",
             "La Selección IA también se reintenta sola, sin perder lo que ya había apartado.",
             "Herramientas de Imagen: si no quedan a la primera se repite, y su registro confirma con cuáles se creó.",
             "Tiempos más reales: cuentan solo las fotos que quedan tras la Selección IA, y un reintento empieza de cero.",
             "Pantalla de proceso: cada paso tiene su animación, y su barra crece y dice su porcentaje.",
             "El paso de Imagen dice en qué va: abrir, entrar, crear el proyecto, subir, editar en la nube o descargar.",
             "Retouch4me usa solo los motores que caben en la tarjeta gráfica: con DaVinci abierto ya no se atasca.",
             "Retouch4me no pierde tiempo entre foto y foto, y si no puede trabajar lo avisa desde el paso de Imagen.",
             "JPEGmini ya no se queda con tu teclado mientras trabaja.",
             "Desinstalar de raíz limpia más a fondo, también si falta el desinstalador del programa.",
             "Los avisos largos se leen enteros en la pantalla de proceso, y los números van todos igual (1,044 y 3.3).",
             "RawFlow reserva 640 MB menos de memoria: queda libre para DxO, Retouch4me y DaVinci.",
             "Entrar con tu cuenta espera a la pantalla de la contraseña aunque internet vaya lento.",
             "Las novedades, en su tarjeta: una por línea y también las de las versiones que te saltaste."],
    "5.41": ["Cuenta para iniciar sesión en los 7 programas (clic derecho en ⚙ › Programas), cifrada en la bóveda de Windows.",
             "RawFlow entra solo en Luminar, DxO y JPEGmini (como en Imagen) cuando piden iniciar sesión.",
             "Si un programa pide un código por correo o SMS, RawFlow se para y te lo dice: eso lo escribes tú."],
    "5.40": ["Cola nocturna: «Añadir a la cola» junto a Empezar; los eventos se hacen solos, uno tras otro, y por la mañana el resumen.",
             "Disco lleno al copiar la memoria: el paso 1 se para y lo dice, sin expulsar la memoria; «Reintentar» sigue.",
             "Si la IA local no se usa (etiquetas, nivelado, Selección IA), el registro dice por qué.",
             "Soporte › «Buscar versión nueva» busca aunque la búsqueda automática esté apagada, y dice cómo acabó.",
             "Ajustes: buscador (Ctrl+F), pestañas con Ctrl+1…4 y avisos en cada pestaña.",
             "«Limpiar registro» borra también los videos de diagnóstico y las capturas de cada paso.",
             "Más firme: la cuenta guardada nunca rompe Programas ni el paso de Imagen; «No cerrar» funciona en el Mac."],
    "5.39": ["⚙ Ajustes es ahora un panel con pestañas: Pasos, General, Programas y Soporte.",
             "Programas: los 7 programas con su versión y tamaño; instalar, verificar y desinstalar desde la raíz.",
             "Desinstalar busca a fondo en el registro y el disco y deja un informe con todo lo que borró.",
             "Al reinstalar se ponen otra vez tus preajustes «CINEMA» (DxO, Arams y Luminar).",
             "Cuenta de Imagen AI guardada en la bóveda de Windows: si pide iniciar sesión, RawFlow entra.",
             "General: 11 opciones nuevas (etiquetas, igualar exposición, Retouch4me, programas que no se cierran…)."],
    "5.38": ["Pantalla de proceso: al pasar de Imagen a Bridge, el estado se funde y el nombre se desliza; el anillo lleva el icono de Bridge.",
             "Ritmo del paso: segundos por foto de los últimos 30 s junto a la media del paso («14 s/foto · media 15 s»).",
             "Últimos 10 min del evento: cuenta atrás con segundos («faltan 8 min 42 s»).",
             "Mover desde un disco (no una tarjeta) se estima a su ritmo real: 31 s en vez de 14 min.",
             "Cada reintento queda en el registro con su causa y los segundos que costó; al final, un resumen del evento.",
             "Imagen y Bridge con menos lecturas de pantalla: botones rojos por color y la calidad 12 comprobada de una vez.",
             "Luminar: se cierra solo la búsqueda que tapaba el menú y se espera a que salga el preajuste CINEMA.",
             "Selección IA: lo quemado en un solo color ya no aparta la foto (se recupera al revelar).",
             "Cada paso dice a qué hora acaba; al retomar un evento, los pasos ya hechos enseñan lo que tardaron.",
             "Un reintento se ve en la pantalla: «intento 2 de 3» y cuántos van en el evento.",
             "La pastilla de ritmo late al cambiar y pasa a ámbar si el paso va a menos de la mitad de lo normal.",
             "Historial de eventos: botón «Exportar CSV…» para abrirlo en Excel.",
             "Cada foto apartada lleva un .xmp con su motivo: se ve en Bridge y en Lightroom como rechazada.",
             "Lo que falta del evento se corrige con lo que se desvían los pasos ya hechos.",
             "Al terminar: tiempo entre pasos y comparación con tu evento anterior del mismo tipo (fotos/min).",
             "«Apagar monitores» avisa 3-2-1 antes de apagar (otro clic lo cancela) y al encenderse la pantalla entra suave.",
             "Fotos finales revisadas al acabar: avisa si alguna no tiene fecha de la toma o no va en sRGB.",
             "Aviso antes de DxO si quedan menos de 8 GB de memoria libre.",
             "Una app que nunca se cierra con su X (como la consola de audio Realtek) ya no hace esperar 12 s en cada evento.",
             "Al terminar: cuántas fotos de la prueba de Imagen gastó el evento y cuántas quedan.",
             "Si una versión nueva hace un paso más de un 15 % más lento que la anterior, el registro lo avisa.",
             "Las etiquetas de las fotos finales se escriben de 4 en 4 (un 35 % más rápido).",
             "Al terminar, cuánto tiempo tuvo RawFlow el ratón y el teclado ocupados.",
             "«Todo listo» dibuja su palomita al pasar a verde y el engranaje de ajustes gira al abrirse.",
             "El contador de problemas da un salto cuando entra uno nuevo."],
    "5.37": ["Imagen AI con otra cuenta: el plan y el proyecto de la cuenta anterior ya no estorban; el evento sigue en la nueva.",
             "Al abrir, RawFlow avisa si DxO, Imagen, Bridge, Retouch4me o Luminar tienen una actualización esperando o cambiaron de versión.",
             "Los avisos de actualización, novedades o encuestas que tapan un programa se dejan para luego solos (nunca se pulsa «Actualizar»).",
             "Si falta el preajuste «CINEMA» en DxO, Retouch4me o Luminar, RawFlow lo crea solo.",
             "En Imagen elige (o añade) el perfil CLEAN & CRISP y marca siempre las 5 herramientas.",
             "Cuenta nueva de Imagen (lista vacía, tarjetas, sin perfil por defecto): el paso 4 lo resuelve solo.",
             "«Apagar monitores»: se encienden al tocar cualquier tecla, hacer clic o mover el ratón (ya no solo Enter).",
             "Mientras Bridge exporta, la pantalla dice «Adobe Bridge» y cuántos JPEG lleva, no «Imagen AI editando»."],
    "5.36": ["Tiempos estimados más precisos: cada paso usa el ritmo de tus últimos eventos (DxO: error del 14 % al 6 %).",
             "Etiquetas: si Windows bloquea una foto un momento, se reintenta y no queda ningún temporal en «Fotos finales».",
             "Si faltan modelos de la IA, el aviso dice cómo recuperarlos: con la IA local de RawFlow, no con CineCaptions.",
             "El instalador dice los pasos en su orden real: DxO antes de la Selección IA."],
    "5.35": ["Si la prueba de Imagen no alcanza para el evento, RawFlow avisa antes de empezar y ofrece «Editar con RawFlow».",
             "Si Imagen bloquea la descarga por la prueba, el paso 4 para al momento y dice por qué (antes reintentaba minutos)."],
    "5.34": ["El botón de Imagen AI dice tu plan: «plan de pago» o «prueba: quedan N de 2,000 fotos» (en rojo si no quedan).",
             "El dato es el que anota Imagen al preparar cada descarga; al pasar el ratón ves cuándo lo dijo."],
    "5.33": ["«Editar con RawFlow» iguala la exposición entre fotos de una misma escena: quedan más parejas que con Imagen.",
             "Cuando hay personas compara la piel, y nunca mueve una foto más de medio paso.",
             "El menú ⚙ ya no tiene «IA local» ni «Mover mis ventanas» (siempre encendido)."],
    "5.32": ["Los momentos de las etiquetas siguen el orden del evento por la hora de la toma: aciertan más (boda: 57 % → 86 % de las fotos).",
             "Los detalles (anillos, zapatos…) se quedan como «Detalles» aunque caigan en medio de otro momento."],
    "5.31": ["Cada foto final lleva etiquetas: momento (Ceremonia, Baile…), vertical u horizontal y tipo de evento. Las ven Windows y Lightroom.",
             "Si las fotos no cuadran con el tipo de evento (una «Boda» que parece un XV años o al revés), RawFlow te avisa.",
             "IA local: el botón «Actualizar» la pone al día (Python 3.15 y PyTorch 2.16) sin borrar nada si algo falla."],
    "5.30": ["El nivelado de exposición usa la IA local (DINOv2): mira qué hay en cada foto y acierta más (error 0.17 → 0.14 pasos).",
             "Imagen: si al descargar pide «Origen de las fotos», RawFlow la reinicia al momento en vez de perder 3 minutos.",
             "Arreglado un error de los avisos flotantes cuando el ratón estaba encima al aparecer."],
    "5.29": ["Imagen y Bridge se maximizan siempre en el monitor del evento: sus botones ya no quedan cortados.",
             "Si Imagen se abre en el otro monitor, llega al de trabajo ocupándolo entero, sin quitarte el teclado."],
    "5.27": ["Imagen AI con eventos «XV años»: el paso 4 ya no se para con «No pude escribir el nombre del proyecto».",
             "El lector de pantalla de Windows lee «XV» como «W»; ahora cuenta como el mismo nombre."],
    "5.25": ["Mientras hay un evento, RawFlow avisa a otros programas (el Tráiler) que no cierren DxO ni Retouch4me.",
             "Si DxO se cierra justo al abrirse el Tráiler automático, el registro lo dice. La revisión de discos ya no falla.",
             "«Problemas»: fuera «Abrir capturas» y «Abrir registro completo»."],
    "5.24": ["Pantalla de proceso: «EN VIVO» enseña lo que hace Imagen, Bridge o Luminar; si algo falla, queda un video.",
             "Imagen: comprueba el perfil (CLEAN & CRISP) y el nombre exacto del proyecto; Bridge, que estén todas.",
             "Bridge con una exportación de otro trabajo atascada: se cierra y avisa. Menos avisos repetidos."],
    "5.23": ["Imagen AI: cada proyecto sale con Recortar, Enderezar, Máscara de sujeto y de fondo y Blanquear los dientes.",
             "«Suavizar la piel» se quita en Imagen: la piel ya la retoca Retouch4me (dos veces quedaba de plástico).",
             "Si RawFlow no logra dejarlas así, avisa con ⚠ y crea el proyecto igual (el evento no se para)."],
    "5.22": ["Selección IA: las fotos verticales de Canon CR3 ya se analizan derechas (antes, de lado y sin ver las caras).",
             "La foto de la pista con estelas de luz pero la cara nítida ya no se aparta como «movida».",
             "«Fotos malas» en grande: ← → pasa a la siguiente, R la recupera y un clic la pone al 100 %."],
    "5.21": ["Imagen AI: Bridge ya reconoce las fotos «_MG_» de Canon (el evento se paraba con «Bridge no muestra los DNG»).",
             "Selección IA: repetidas con DINOv2 (⚙ › IA local, 88 MB): menos fotos buenas apartadas por parecidas.",
             "«Fotos malas»: un clic elige o quita cada foto (varias a la vez), Mayús+clic un tramo, «Todas» y «Ninguna»."],
    "5.20": ["Selección IA: de cada ráfaga de fotos casi iguales se queda UNA, la mejor (antes dos, una de respaldo).",
             "La que se queda nunca es la movida; una repetida solo se salva por los ojos o la cara de alguien principal."],
    "5.19": ["Retouch4me: si un script abre DaVinci sin ventana a mitad del paso, RawFlow lo cierra (con ventana, avisa).",
             "Luminar e Imagen: antes de elegir carpeta se lee la ruta escrita; si faltan letras, se corrige sola."],
    "5.18": ["Pantalla de proceso: barra, número y minutos van juntos, también si Retouch4me se reinicia a mitad.",
             "Un aviso (DaVinci abierto) ya no cambia la cuenta de fotos: va detrás de ella."],
    "5.17": ["Imagen AI: si ya bajó las ediciones, RawFlow sigue aunque Windows no la deje delante; lee «Revisa en Adobe»."],
    "5.16": ["Imagen AI: RawFlow vuelve a encontrar «Proyectos» con la barra lateral nueva de Imagen (Tienda de perfiles)."],
    "5.15": ["Selección IA: ve muchas más repetidas y «Fotos malas» nueva, con teclado y la que se quedó al pasar el ratón.",
             "Editar con RawFlow más cerca de Imagen AI y 8 veces más rápido; con Imagen, aprende a la sombra.",
             "Si Bridge u otro programa se cae, RawFlow lo cierra al momento y lo reintenta limpio.",
             "Ninguna foto ni video cortado a medias pasa de un paso al siguiente."],
    "5.14": ["«Fotos malas» con el teclado (flechas, Espacio, R, Intro) y, al pasar el ratón, la foto que se quedó.",
             "Si un programa se cae con «dejó de funcionar», RawFlow lo cierra al momento y lo reintenta limpio.",
             "Con Imagen AI, RawFlow calcula a la vez sus propios ajustes y guarda la diferencia para seguir aprendiendo."],
    "5.13": ["Selección IA: ve muchas más repetidas (BODA 27: de 13 a 42) y ordena por la hora de la toma.",
             "«Fotos malas» nueva: tarjetas con el motivo y cuál se queda; recuperar ya no te sube arriba.",
             "Editar con RawFlow: más cerca de Imagen AI, aprende la Sony FX30 y nivela 8 veces más rápido.",
             "Si Adobe Bridge se cuelga, RawFlow lo cierra y lo abre otra vez al momento."],
    "5.12": ["Ninguna foto ni video cortado a medias pasa de un paso al siguiente: se rehace al momento."],
    "5.11": ["La interfaz sin saltos ni parpadeos: botones que no tiemblan y números que no bailan."],
    "5.10": ["Selección IA con su propia IA (CLIP y Gemma en tu tarjeta gráfica): más repetidas y tomas al techo."],
    "5.09": ["Proyecto nuevo en Imagen por evento, horas AM/PM y tiempos con el ritmo real."],
    "4.86": ["Windows: sin la barra de título de Windows; minimizar, maximizar y cerrar van dentro de RawFlow."],
    "4.85": ["Icono nuevo y botones Boda / XV años como teclas (otro clic en la elegida la quita).",
             "Calendario con Ayer, Sábado y Domingo arriba.",
             "⚙ más simple: sin «Más», ni animaciones, tamaño de texto o sonido."],
    "4.84": ["Retouch4me: si su motor se frena o se cae, RawFlow lo reinicia solo y sigue con las que faltan."],
    "4.83": ["Bridge ya no se atasca al rehacer una sola foto en el monitor de 1080p.",
             "«Apagar monitores»: siguen apagados hasta que pulsas Enter, aunque el evento acabe o haya un error."],
    "4.82": ["El fondo de fotos ya no se mueve con el ratón.",
             "El menú ⚙ se abre debajo de ⚙ y el calendario va oscuro como el resto.",
             "Pantallas pequeñas y ultrapanorámicas: nada se tapa ni se corta, tampoco durante el proceso."],
    "4.81": ["Interfaz pulida: avisos que entran deslizando, botones que se aclaran suave y foco con Tab.",
             "Al terminar: mosaico de las fotos finales, antes y después, historial y sonido suave.",
             "En ⚙: animaciones completas, suaves o ninguna; exportar e importar ajustes; atajos de teclado."],
}


def news_for(version: str) -> list[str]:
    return NOVEDADES.get(version, [])


def news_since(seen: str, current: str, limit: int = 14):
    """(21-dic-2026) Las novedades de TODAS las versiones desde la que se vio (sin incluirla) hasta la actual, la más
    nueva primero: [(versión, [novedades])]. Antes solo las de la actual: de la 5.35 a la 5.41 no se veía nada de lo
    de en medio. Como mucho `limit` líneas (las más nuevas). Sin versión vista: solo la actual."""
    from rawflow.update import version_tuple
    cur = version_tuple(current)
    old = version_tuple(seen) if seen else cur[:-1] + (cur[-1] - 1,) if cur else ()
    out, n = [], 0
    for v in sorted(NOVEDADES, key=version_tuple, reverse=True):
        if not (old < version_tuple(v) <= cur):
            continue
        items = NOVEDADES[v][: max(0, limit - n)]
        if not items:
            break
        out.append((v, items))
        n += len(items)
    return out


# ------------------------------------------------------------------ tarjetas: días, cámaras, ya copiadas, miniaturas
CAMS = {"CR2": "Canon", "CR3": "Canon", "CRW": "Canon", "NEF": "Nikon", "NRW": "Nikon", "ARW": "Sony", "SR2": "Sony",
        "SRF": "Sony", "RAF": "Fujifilm", "ORF": "OM", "RW2": "Panasonic", "PEF": "Pentax", "3FR": "Hasselblad",
        "IIQ": "Phase One", "DNG": "DNG", "X3F": "Sigma", "RWL": "Leica"}
_WD = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def card_info(files) -> tuple:
    """(días [(«sáb 6», fotos)], cámaras [(«Canon», fotos)]) de una memoria (11, 13, 14). El día es el de la toma."""
    import datetime as _dt
    from collections import Counter
    from rawflow import core
    days, cams = Counter(), Counter()
    cache = getattr(core, "_SHOT_CACHE", {})          # (ya leídas al analizar la memoria: aquí no se lee nada)
    for f in files:
        t = cache.get((f.path, f.size, f.mtime)) or getattr(f, "mtime", 0) or 0
        if t:
            d = _dt.date.fromtimestamp(t)
            days[d] += 1
        cams[CAMS.get(getattr(f, "ext", ""), getattr(f, "ext", "") or "RAW")] += 1
    dl = [(f"{_WD[d.weekday()]} {d.day}", n) for d, n in sorted(days.items())]
    return dl, cams.most_common()


_IMP: dict = {}


def _imp_path(log) -> Path:
    return Path(log).with_name("importadas.json")


def _key(f) -> str:
    return f"{os.path.basename(getattr(f, 'path', str(f))).lower()}|{int(getattr(f, 'size', 0) or 0)}"


def imported_load(log) -> set:
    p = str(_imp_path(log))
    if p not in _IMP:
        try:
            _IMP[p] = set(json.loads(Path(p).read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            _IMP[p] = set()
    return _IMP[p]


def imported_add(log, files, keep: int = 250_000) -> None:
    """(15) Lo que se pasó por RawFlow (nombre + tamaño): la próxima vez, la tarjeta dice «N ya copiadas»."""
    s = imported_load(log)
    s.update(_key(f) for f in files)
    if len(s) > keep:
        for k in list(s)[:len(s) - keep]:
            s.discard(k)
    try:
        p = _imp_path(log)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(sorted(s)), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def imported_count(log, files) -> int:
    s = imported_load(log)
    return sum(1 for f in files if _key(f) in s) if s else 0


def _embedded_jpeg(path, side: int):
    """La vista previa JPEG más grande que lleva un RAW en sus primeros 8 MB (CR2, NEF, ARW, CR3, RAF…), leída a
    escala (rápido: el decodificador reduce al leer). None si no hay."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize
    from PySide6.QtGui import QImageReader
    from rawflow import core
    with open(path, "rb", opener=core.sin_estorbar) as f:
        data = f.read(8 * 1024 * 1024)
    best, best_w, i = None, 0, 0
    for _ in range(16):                                    # (como mucho 16 candidatos: no se recorre todo)
        i = data.find(b"\xff\xd8\xff", i)
        if i < 0:
            break
        chunk = QByteArray(data[i:i + 6 * 1024 * 1024])
        buf = QBuffer(chunk)
        buf.open(QIODevice.OpenModeFlag.ReadOnly)
        r = QImageReader(buf, b"jpg")
        sz = r.size()
        if sz.isValid() and sz.width() > best_w:
            best, best_w = chunk, sz.width()
            if best_w >= 1000:                             # ya es grande de sobra para una miniatura
                break
        i += 3
    if best is None or best_w < 100:
        return None
    buf = QBuffer(best)
    buf.open(QIODevice.OpenModeFlag.ReadOnly)
    r = QImageReader(buf, b"jpg")
    sz = r.size()
    k = min(1.0, side * 2 / max(1, max(sz.width(), sz.height())))
    r.setScaledSize(QSize(max(1, int(sz.width() * k)), max(1, int(sz.height() * k))))
    img = r.read()
    return None if img.isNull() else img


def raw_thumb(path, side: int = 160):
    """La vista previa JPEG que lleva dentro un RAW (CR2, NEF, ARW, CR3, DNG…), reducida. None si no hay.
    (8-dic-2026: antes solo entendía DNG; con CR2 de Canon las tarjetas salían sin miniaturas.)"""
    try:
        from PySide6.QtGui import QImage
        img = None
        if Path(path).suffix.lower() == ".dng":
            from rawflow import nivelar
            data = nivelar._preview_bytes(Path(path))
            if data:
                img = QImage.fromData(data)
        if img is None or img.isNull():
            img = _embedded_jpeg(path, side)
        if img is None or img.isNull():
            return None
        return img.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    except Exception:  # noqa: BLE001
        return None