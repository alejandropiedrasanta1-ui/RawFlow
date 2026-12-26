"""Widgets dibujados a mano para un look moderno y consistente en Mac y Windows."""
from __future__ import annotations
from rawflow import RAIZ

import math
import re
import time

from PySide6.QtCore import (QEasingCurve, QEvent, QPointF, QRectF, Qt, QTimer,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetrics, QIcon, QLinearGradient,
                           QPainter, QPainterPath, QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QSizePolicy, QWidget

from rawflow import theme as T
from rawflow.core import Drive, human_size


_FONTS: dict = {}       # (tamaño, peso, mono) → QFont ya resuelta
_FAMILY: dict = {}      # mono → familia elegida ("" = la del sistema); se mira una vez, no en cada pintado


def _load_fonts() -> None:
    """Carga la Inter que viene DENTRO de RawFlow (rawflow/fonts, licencia OFL), para que la interfaz se vea igual en
    cualquier equipo, tenga o no esa fuente instalada (sin ella todo salía en Segoe UI). (4-dic-2026) También en el
    Mac: desde la 4.59 la app de Mac las lleva dentro, pero solo se cargaban en Windows y el Mac salía en SF."""
    import sys
    from pathlib import Path
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    for d in (base / "rawflow" / "fonts", RAIZ / "fonts"):
        if d.is_dir():
            for p in sorted(d.glob("*.ttf")):
                QFontDatabase.addApplicationFont(str(p))
            return


def _family(mono: bool) -> str:
    if mono not in _FAMILY:
        import sys
        if not _FAMILY:
            _load_fonts()
        have = set(QFontDatabase.families())            # lento con muchas fuentes instaladas: solo una vez
        if not mono:
            pref = ["Inter 18pt", "Inter"]          # la incluida («Inter 18pt» por dentro) tiene todos los pesos
            if T.NUEVA:                             # (26-dic-2026) la misma que la pieza: Ajustes y los avisos iban en otra
                pref = ["Helvetica Neue", *pref]
        else:                                           # en Windows la fija del sistema es Courier New: mejor una moderna
            pref = ["Cascadia Mono", "Cascadia Code", "Consolas"] if sys.platform == "win32" else []
        _FAMILY[mono] = next((f for f in pref if f in have), "")
    return _FAMILY[mono]


def font(size: float, weight=QFont.Weight.Normal, mono=False, tnum=False) -> QFont:
    """`tnum`: cifras de igual ancho (tiempos, contadores): los números no «bailan» al cambiar y las columnas
    cuadran, con la misma letra que el resto (antes los tiempos iban en una fuente de terminal)."""
    if T.NUEVA and int(weight) > 500:       # (26-dic-2026) la nueva no usa negritas
        weight = QFont.Weight.Medium
    key = (round(size), weight, bool(mono), bool(tnum))
    f = _FONTS.get(key)
    if f is None:
        kind = QFontDatabase.SystemFont.FixedFont if mono else QFontDatabase.SystemFont.GeneralFont
        f = QFontDatabase.systemFont(kind)  # SF en Mac, Segoe UI en Windows
        fam = _family(bool(mono))
        if fam:
            f.setFamily(fam)
        f.setPixelSize(max(1, key[0]))
        f.setWeight(weight)
        if tnum and not mono:
            try:
                f.setFeature(QFont.Tag("tnum"), 1)
            except Exception:  # noqa: BLE001  (Qt < 6.7: sin cifras tabulares, nada más)
                pass
        _FONTS[key] = f
    return QFont(f)                         # copia barata: quien la reciba puede cambiarla sin tocar la guardada


def tint_titlebar(w: QWidget, color: str = "") -> None:
    """Windows 11: pinta la barra de título del color de la ventana (en Windows 10 se queda la oscura normal)."""
    import sys
    if sys.platform != "win32":
        return
    try:
        import ctypes
        c = QColor(color or T.BG)
        ref = ctypes.c_uint(c.red() | (c.green() << 8) | (c.blue() << 16))            # COLORREF = 0x00BBGGRR
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        hwnd = ctypes.c_void_p(int(w.winId()))
        dwm(hwnd, 35, ctypes.byref(ref), 4)                                            # DWMWA_CAPTION_COLOR
        dwm(hwnd, 34, ctypes.byref(ctypes.c_uint(QColor(T.BORDER).red() | (QColor(T.BORDER).green() << 8)
                                                 | (QColor(T.BORDER).blue() << 16))), 4)   # DWMWA_BORDER_COLOR
    except Exception:  # noqa: BLE001
        pass

def hide_from_capture(w: QWidget) -> None:
    """Windows: esta ventana de RawFlow no sale en las capturas que hace RawFlow (sí la ves tú). Así RawFlow puede leer
    ImagenAI y Bridge, que trabajan DEBAJO de su pantalla de proceso (en Mac lo hace rfui al capturar).
    30-nov-2026: solo en las de RawFlow; tú sí puedes capturarla (Win+Shift+S, Impr Pant)."""
    import sys
    if sys.platform != "win32":
        return
    try:
        from rawflow import winscreen
        winscreen.hide_in_captures(int(w.winId()))
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------
class ElidedLabel(QLabel):
    """Etiqueta que recorta el texto con «…» si no cabe (por el medio: útil para rutas largas; o por el final) y
    enseña el texto entero al pasar el ratón. Nunca ensancha su fila."""

    def __init__(self, text: str = "", parent=None, mode=Qt.TextElideMode.ElideMiddle):
        super().__init__(parent)
        self._full, self._mode = text, mode
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def full(self) -> str:
        return self._full

    fade_changes = False        # True: al cambiar el texto aparece con un fundido corto (no salta de golpe)

    def setText(self, text: str) -> None:  # noqa: N802
        changed = text != self._full
        self._full = text
        self._update()
        if changed and self.fade_changes and text and self.isVisible() and not T.reduce_motion():
            # (4.26) con cambios seguidos («Analizando… 3 fotos», «… 4 fotos») cada uno volvía a empezar el fundido
            # desde 25 %: el texto parpadeaba. Ahora solo entra con fundido el primero de una racha; los demás se
            # cambian sin más (si el fundido aún va, sigue hasta el final).
            import time as _t
            now = _t.monotonic()
            quiet = now - getattr(self, "_last_change", 0.0) > 0.7
            self._last_change = now
            if quiet:
                from rawflow import anim
                anim.fade_in(self, 200, start=0.25)

    def setFont(self, f) -> None:  # noqa: N802
        super().setFont(f)
        self._update()

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self._update()

    def _update(self):
        fm = QFontMetrics(self.font())
        shown = fm.elidedText(self._full, self._mode, max(40, self.width()))
        super().setText(shown)
        # el texto entero al pasar el ratón SOLO si está recortado: repetir lo que ya se lee no ayuda, y en los pasos
        # tapaba el aviso «Doble clic: activar o desactivar este paso»
        self.setToolTip(self._full if shown != self._full else "")


_NUM = re.compile(r"\d[\d.,:]*")


def _shape(t: str) -> str:
    """El mensaje sin sus números: «Selección IA: 3 de 120» y «… 4 de 120» son el mismo mensaje que avanza."""
    return _NUM.sub("#", t or "")


class StatusLabel(ElidedLabel):
    """La línea de estado: verde si algo terminó bien («✓ Listo…»), roja si se detuvo o falló, gris lo demás.
    Así el resultado se ve de un vistazo, sin leerlo."""

    BAD = ("⚠", "✗", "✘", "Se detuvo", "No se pudo")

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent, mode=Qt.TextElideMode.ElideRight)

    def setText(self, text: str) -> None:  # noqa: N802
        old = self.full()                    # (el texto entero: text() puede venir recortado «…»)
        fc, self.fade_changes = self.fade_changes, False     # el fundido lo decide AQUÍ, una sola vez
        try:
            super().setText(text)
        finally:
            self.fade_changes = fc
        # 5-dic-2026: un mensaje NUEVO entra con un fundido corto (antes saltaba). (14-dic-2026) Antes se miraban los
        # 16 primeros caracteres: «Selección IA: 3 de 120…», «… 4 de 120…» eran «nuevos» cada vez y el fundido volvía a
        # empezar desde el 30 % en cada aviso (41 fundidos en 40 avisos seguidos: la línea parpadeaba sin parar). Ahora
        # un número que avanza no cuenta como mensaje nuevo, y en una racha de avisos solo entra fundido el primero.
        if text and text != old and self.isVisible() and not T.reduce_motion():
            now = time.monotonic()
            quiet = now - getattr(self, "_last_change", 0.0) > 0.7
            self._last_change = now
            if quiet and _shape(old) != _shape(text):
                from rawflow import anim
                anim.fade_in(self, 220, start=0.3)
        s = (text or "").lstrip()
        tone = "ok" if s.startswith(("✓", "✔")) else "bad" if s.startswith(self.BAD) else ""
        if tone != getattr(self, "_tone", None):
            self._tone = tone
            col = {"ok": T.OK, "bad": T.DANGER}.get(tone, T.MUTED)
            self.setStyleSheet(f"color:{col};" + (" font-weight:600;" if tone else ""))


class PathLabel(QWidget):
    """Ruta de la carpeta del evento: la carpeta que se crea, resaltada al final; lo de antes, atenuado. Si no cabe se
    recorta por el medio de la parte atenuada (el nombre del evento siempre se ve). Entera al pasar el ratón."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = ""
        self._f1, self._f2 = font(13), font(13, QFont.Weight.DemiBold)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(QFontMetrics(self._f2).height() + 4)

    def text(self) -> str:
        return self._text

    full = text

    def setText(self, text: str) -> None:  # noqa: N802
        if text != self._text:
            self._text = text
            self.setToolTip(text)
            self.update()

    def paintEvent(self, _):  # noqa: N802
        t = self._text
        sep = t.rfind(" › ")                          # (4.81, mejora 27) «Escritorio › 8 dic 2026»
        if sep >= 0:
            base, name = t[:sep + 3], t[sep + 3:]
        else:
            cut = max(t.rfind("\\"), t.rfind("/"))
            base, name = (t[:cut + 1], t[cut + 1:]) if cut >= 0 else ("", t)
        fm1, fm2 = QFontMetrics(self._f1), QFontMetrics(self._f2)
        w, h = self.width(), self.height()
        if fm2.horizontalAdvance(name) >= w - 40:                 # ni el nombre cabe: solo él, recortado al final
            base, name = "", fm2.elidedText(name, Qt.TextElideMode.ElideRight, w)
        elif fm1.horizontalAdvance(base) > w - fm2.horizontalAdvance(name):
            base = fm1.elidedText(base, Qt.TextElideMode.ElideMiddle, w - fm2.horizontalAdvance(name))
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        bw = fm1.horizontalAdvance(base)
        align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        p.setFont(self._f1)
        p.setPen(QColor(T.MUTED))
        p.drawText(QRectF(0, 0, bw + 2, h), align, base)
        p.setFont(self._f2)
        p.setPen(QColor(T.TEXT))
        p.drawText(QRectF(bw, 0, max(0, w - bw), h), align, name)


class SwitchButton(QPushButton):
    """Interruptor (un estado, no una acción): pastilla con su palanca, lima si está encendido. Sigue siendo un
    QPushButton «checkable» (toggled, setChecked, barra espaciadora…); solo cambia cómo se ve."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFont(font(12, QFont.Weight.DemiBold))
        self._k, self._hov = 0.0, False
        self.soft = False                 # (4.81, mejora 75) lima más apagado: listas de interruptores (el lima vivo,
        #                                   para la acción principal)
        self._a = QVariantAnimation(self, duration=180, easingCurve=QEasingCurve.Type.OutCubic)
        self._a.valueChanged.connect(self._step)
        self.toggled.connect(self._animate)
        # (14-dic-2026, «microanimaciones») El paso del ratón se FUNDE (antes el borde, la palanca y el texto cambiaban
        # de color de golpe) y, mientras se mantiene pulsado, la palanca se estira un poco hacia donde va a ir
        # (se nota que el clic «entró» antes de soltarlo).
        self._h, self._p = 0.0, 0.0
        self._ha = QVariantAnimation(self, duration=140, easingCurve=QEasingCurve.Type.OutCubic)
        self._ha.valueChanged.connect(lambda v: self._set("_h", v))
        self._pa = QVariantAnimation(self, duration=120, easingCurve=QEasingCurve.Type.OutCubic)
        self._pa.valueChanged.connect(lambda v: self._set("_p", v))
        self.pressed.connect(lambda: self._ease(self._pa, "_p", 1.0, 110))
        self.released.connect(lambda: self._ease(self._pa, "_p", 0.0, 200))

    def _set(self, name: str, v) -> None:
        setattr(self, name, float(v))
        self.update()

    def _ease(self, a: QVariantAnimation, name: str, to: float, ms: int) -> None:
        a.stop()
        if T.reduce_motion() or not self.isVisible():
            self._set(name, to)
            return
        from rawflow.anim import dur
        a.setDuration(dur(ms))
        a.setStartValue(getattr(self, name))
        a.setEndValue(to)
        a.start()

    def _step(self, v) -> None:
        self._k = float(v)
        self.update()

    def _animate(self, on: bool) -> None:
        to = 1.0 if on else 0.0
        self._a.stop()
        if T.reduce_motion() or not self.isVisible():
            self._step(to)
            return
        # (4.81, mejora 68) la palanca da un pequeño rebote al llegar (solo con las animaciones «completas»)
        bounce = T.decorative()
        self._a.setDuration(260 if bounce else 180)
        if bounce:
            c = QEasingCurve(QEasingCurve.Type.OutBack)
            c.setOvershoot(2.2)
            self._a.setEasingCurve(c)
        else:
            self._a.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._a.setStartValue(self._k)
        self._a.setEndValue(to)
        self._a.start()

    def sizeHint(self):  # noqa: N802
        from PySide6.QtCore import QSize
        if not self.text():                           # (24-dic-2026) sin texto (Ajustes): solo la palanca, más grande y sin otra pastilla alrededor
            return QSize(46, 28)
        return QSize(12 + 28 + 9 + QFontMetrics(self.font()).horizontalAdvance(self.text()) + 14, 28)

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()

    def enterEvent(self, e):  # noqa: N802
        self._hov = True
        self._ease(self._ha, "_h", 1.0, 140)
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        self._hov = False
        self._ease(self._ha, "_h", 0.0, 200)
        super().leaveEvent(e)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        kp = self._k                                     # (con el rebote pasa un poco de 0..1: solo la palanca)
        k = 0.0 if kp < 0 else 1.0 if kp > 1 else kp
        h = self._h                                      # 0..1: el ratón encima (fundido)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        lime = T.ACCENT_DIM if self.soft else T.ACCENT
        off_bg = QColor(T.SURFACE_2)
        off_bg.setAlpha(0)
        on_bg = QColor(lime)
        on_bg.setAlpha(22)
        on_border = QColor(lime)
        on_border.setAlpha(115)
        sola = not self.text()
        if sola:
            tw, th = 40.0, 22.0
            tr = QRectF(r.right() - tw - 2, r.center().y() - th / 2, tw, th)
            p.setPen(Qt.PenStyle.NoPen)
            if self.property("kbfocus") is True or self.property("kbfocus") == "true":
                p.setPen(QPen(QColor(T.ACCENT), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(tr.adjusted(-3, -3, 3, 3), th / 2 + 3, th / 2 + 3)
                p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(mix(mix(QColor("#2E2E33" if T.NUEVA else "#2E323D"), QColor("#3E3E45" if T.NUEVA else "#3C4250"), h), mix(QColor(lime), QColor(T.ACCENT), 0.35 * h), k))
        else:
            p.setPen(QPen(mix(mix(QColor(T.BORDER), QColor(T.BORDER_HI), h), on_border, k), 1))
            p.setBrush(mix(off_bg, on_bg, k))
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
            tw, th = 28.0, 16.0                                       # la palanca
            tr = QRectF(r.left() + 11, r.center().y() - th / 2, tw, th)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(mix(QColor(T.BORDER_HI), QColor(lime), k))
        p.drawRoundedRect(tr, th / 2, th / 2)
        d = th - 4
        dw = d + 5.0 * self._p                           # pulsado: la bola se estira (hasta 5 px) hacia su destino
        # apagada (a la izquierda) crece hacia la derecha; encendida, hacia la izquierda; a medio camino, a medias
        # (con `k` y no con isChecked(): al soltar cambia de golpe y la bola daba un saltito de 5 px)
        x = tr.left() + 2 + (tw - d - 4) * kp - (dw - d) * k     # (sin límites: el rebote de la palanca se ve)
        p.setBrush(mix(mix(QColor(T.MUTED), QColor(T.TEXT), h), QColor(T.ACCENT_INK), k))
        p.drawRoundedRect(QRectF(x, tr.top() + 2, dw, d), d / 2, d / 2)
        if sola:
            return
        p.setPen(mix(mix(QColor(T.MUTED), QColor(T.TEXT), h), QColor(lime), k))
        p.setFont(self.font())
        p.drawText(QRectF(tr.right() + 9, r.top(), r.right() - tr.right() - 9, r.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text())


# --------------------------------------------------------------------------
class SlimProgress(QWidget):
    """Barra de progreso fina con animación suave y modo indeterminado."""

    PERIOD = 1.35                         # s que tarda el brillo en cruzar la barra (modo «trabajando»)

    def __init__(self, parent=None, height=8):
        super().__init__(parent)
        self.setFixedHeight(height)
        self._value = 0.0
        self._indeterminate = False
        self._ind = 0.0                   # 0 = barra con su avance · 1 = brillo que la recorre (se funden, no saltan)
        import time as _time
        self._now = _time.monotonic
        self._t0 = self._now()
        self._anim = QVariantAnimation(self, duration=350,
                                       easingCurve=QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._set_raw)
        self._mode = QVariantAnimation(self, duration=200, easingCurve=QEasingCurve.Type.OutCubic)
        self._mode.valueChanged.connect(self._set_ind)
        self._timer = QTimer(self, interval=16, timeout=self._tick)

    def _set_raw(self, v):
        self._value = float(v)
        self.update()

    def _set_ind(self, v):
        self._ind = float(v)
        if self._ind <= 0.0 and not self._indeterminate:
            self._timer.stop()
        self.update()

    def _set_flash(self, v):
        self._flash = float(v)
        self.update()

    def setValue(self, v: float, animate=True):  # noqa: N802
        v = max(0.0, min(1.0, v))
        if animate and self.isVisible() and not T.reduce_motion():
            if abs(v - float(self._anim.endValue() or 0.0)) < 1e-6 and self._anim.state() == QVariantAnimation.State.Running:
                return                    # ya iba hacia ahí: no se vuelve a empezar (el avance llega muchas veces seguidas)
            going = float(self._anim.endValue() or 0.0) if self._anim.state() == QVariantAnimation.State.Running \
                else self._value
            if v < going - 0.02:
                # (14-dic-2026) Vuelve a empezar (paso nuevo): antes la barra se deslizaba HACIA ATRÁS 350 ms, como si
                # se deshiciera lo hecho. Ahora se vacía ya y lo nuevo crece desde ahí.
                self._anim.stop()
                self._set_raw(v)
                return
            if v >= 0.999 > going:
                # (14-dic-2026, «microanimaciones») Al llegar al 100 %: un destello que la recorre y se apaga
                fl = getattr(self, "_fl", None)
                if fl is None:
                    fl = self._fl = QVariantAnimation(self, startValue=0.0, endValue=1.0,
                                                      easingCurve=QEasingCurve.Type.OutQuad)
                    fl.valueChanged.connect(self._set_flash)
                    fl.finished.connect(lambda: self._set_flash(0.0))
                from rawflow.anim import dur
                fl.stop()
                fl.setDuration(dur(900))
                QTimer.singleShot(dur(300), self, fl.start)    # (cuando la barra ya casi llegó; si se borra, nada)
            self._anim.stop()
            self._anim.setStartValue(self._value)
            self._anim.setEndValue(v)
            self._anim.start()
        else:
            self._anim.stop()
            self._set_raw(v)

    def setIndeterminate(self, on: bool):  # noqa: N802
        on = bool(on)
        if on == self._indeterminate:     # (se pide en cada aviso de avance: sin cambio no hay nada que hacer)
            return
        self._indeterminate = on
        self._mode.stop()
        if on and self._ind <= 0.0:
            self._t0 = self._now()        # el brillo entra por la izquierda, no por donde tocara
        if T.reduce_motion() or not self.isVisible():
            self._set_ind(1.0 if on else 0.0)
        else:                             # (30-nov-2026) de «trabajando» a «con avance» y al revés con un fundido corto:
            self._mode.setStartValue(self._ind)   # antes el brillo desaparecía de golpe y la barra salía ya rellena
            self._mode.setEndValue(1.0 if on else 0.0)
            self._mode.start()
        if on:
            self._timer.start()
        self.update()

    def _tick(self):
        if not self.isVisible():          # ventana escondida durante el proceso: no gastar 60 ticks por segundo
            return
        self.update()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        rad = r.height() / 2
        p.setPen(Qt.PenStyle.NoPen)
        if getattr(self, "hide_idle", False) and (self._value <= 0 or self._value >= 1) and self._ind <= 0.0:
            return                        # (4-dic-2026) en el lobby: vacía o ya llena (terminado), no se pinta
        p.setBrush(QColor(T.SURFACE_2))
        p.drawRoundedRect(r, rad, rad)
        ind = self._ind
        if self._value > 0 and ind < 1.0:
            p.setOpacity(1.0 - ind)
            fill = QRectF(0, 0, max(r.height(), r.width() * self._value), r.height())
            g = QLinearGradient(0, 0, fill.width(), 0)
            g.setColorAt(0, QColor(T.ACCENT_DIM))
            g.setColorAt(1, QColor(T.ACCENT))
            p.setBrush(g)
            p.drawRoundedRect(fill, rad, rad)
            if self._value < 0.999 and fill.width() > r.height() * 1.5:    # (22-dic-2026) la punta encendida, como en la
                p.setBrush(mix(QColor(T.ACCENT), QColor("#FFFFFF"), 0.6))  # pantalla de proceso
                p.drawEllipse(QPointF(fill.right() - rad, r.center().y()), rad * 0.6, rad * 0.6)
            fk = getattr(self, "_flash", 0.0)
            if 0.0 < fk < 1.0:                      # el destello del 100 %: una luz que cruza y se apaga al final
                x = -r.width() * 0.25 + r.width() * 1.5 * fk
                fw = r.width() * 0.25
                g2 = QLinearGradient(x - fw, 0, x + fw, 0)
                c = QColor(255, 255, 255, int(150 * (1.0 - fk) ** 0.6))
                c0 = QColor(255, 255, 255, 0)
                g2.setColorAt(0, c0)
                g2.setColorAt(0.5, c)
                g2.setColorAt(1, c0)
                p.setBrush(g2)
                p.drawRoundedRect(fill, rad, rad)
        if ind > 0.0:
            # el avance sale del RELOJ (no de contar vueltas del temporizador): el brillo cruza siempre a la misma
            # velocidad, arrancando y frenando suave, aunque la ventana esté ocupada con otra cosa
            from rawflow.anim import smooth
            ph = smooth(((self._now() - self._t0) / self.PERIOD) % 1.0)
            w = r.width() * 0.32
            x = -w + (r.width() + w) * ph
            g = QLinearGradient(x, 0, x + w, 0)
            c = QColor(T.ACCENT)
            c0 = QColor(c)
            c0.setAlpha(0)
            g.setColorAt(0, c0)
            g.setColorAt(0.5, c)
            g.setColorAt(1, c0)
            path = QPainterPath()
            path.addRoundedRect(r, rad, rad)
            p.setClipPath(path)
            p.setOpacity(ind)
            p.setBrush(g)
            p.drawRect(QRectF(x, 0, w, r.height()))


_ICONS: dict = {}


def icon_pixmap_named(name: str, color: str, size: int = 16, dpr: float = 2.0):
    """Icono de la colección Phosphor (librería qtawesome), p. ej. «ph.folder-open», como imagen nítida del color
    pedido. None si la librería no está o ese icono no existe: quien lo pide sigue sin icono, sin romper nada."""
    key = (name, color, size, dpr)
    if key not in _ICONS:
        pm = None
        try:
            import os
            os.environ.setdefault("QT_API", "pyside6")
            from rawflow.ui.iconos import qta
            pm = qta.icon(name, color=QColor(color)).pixmap(int(size * dpr), int(size * dpr))
            pm.setDevicePixelRatio(dpr)
        except Exception:  # noqa: BLE001
            pm = None
        _ICONS[key] = pm
    return _ICONS[key]


def boxed_icon(name: str, color: str, size: float, box: int, dpr: float = 2.0):
    """El icono a `size` px, centrado en un hueco fijo de `box` px (transparente alrededor). None si no hay icono."""
    pm = icon_pixmap_named(name, color, size, dpr)
    if pm is None:
        return None
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPixmap
    canvas = QPixmap(int(round(box * dpr)), int(round(box * dpr)))
    canvas.fill(Qt.GlobalColor.transparent)
    canvas.setDevicePixelRatio(dpr)
    p = QPainter(canvas)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    off = (box - size) / 2
    p.drawPixmap(QRectF(off, off, size, size), pm, QRectF(pm.rect()))
    p.end()
    return canvas


def set_button_icon(btn, name: str, color: str, size: int = 15, box: int = 0) -> None:
    """Pone el icono a un botón. Con `box` (> size), el icono va en un hueco fijo de `box` px: así puede crecer
    (anim.bounce_icon) sin que el botón cambie de tamaño ni el texto de al lado se mueva."""
    box = max(box, size)
    pm = boxed_icon(name, color, size, box) if box > size else icon_pixmap_named(name, color, size)
    if pm is not None:
        from PySide6.QtCore import QSize
        btn.setIcon(QIcon(pm))
        btn.setIconSize(QSize(box, box))
        btn._rf_icon = (name, color, size, box)


class SegmentSlider(QWidget):
    """(4.64) El fondo lima del tipo elegido (Boda / XV años / Otro) como una pieza que SE DESLIZA de uno a otro
    (antes el fondo saltaba de golpe). Va detrás de los botones, dentro de la barra; no recibe clics."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.target = None
        self.buttons: list = []           # los botones de la barra: el que tapa la pieza va en oscuro (on_lit)
        self.on_lit = None
        self._lit: dict = {}
        self._a = QVariantAnimation(self, duration=300, easingCurve=QEasingCurve.Type.OutCubic)
        self._a.valueChanged.connect(self._step)
        self._a.finished.connect(self._relit)
        self.hide()
        self.lower()

    def _step(self, v) -> None:
        self.setGeometry(v.toRect() if hasattr(v, "toRect") else v)
        self._relit()

    def _relit(self) -> None:
        """El texto y el icono pasan a oscuro cuando la pieza lima tapa más de la mitad del botón (no antes: a
        medio camino salía texto oscuro sobre la barra oscura)."""
        g = self.geometry()
        # (8-dic-2026) quieta, en oscuro SOLO el botón elegido: al cambiar la barra de ancho (al entrar una memoria, a
        # 1280×720) «Boda» se quedaba en oscuro sobre la barra oscura con la pieza en «Otro» (se miraba solo al moverse
        # el elegido). Mientras se desliza, por lo que tapa.
        moving = self._a.state() == QVariantAnimation.State.Running
        for b in self.buttons:
            bg = b.geometry()
            if not self.isVisible() or bg.width() <= 0:
                lit = False
            elif not moving:
                lit = b is self.target
            else:
                lit = g.intersected(bg).width() > bg.width() * 0.5
            if self._lit.get(id(b)) != lit:
                self._lit[id(b)] = lit
                if self.on_lit:
                    self.on_lit(b, lit)

    def follow(self, btn: QWidget, animate: bool = True) -> None:
        """Va al botón `btn` (deslizándose si ya se veía y se puede animar; si no, se pone ya)."""
        from PySide6.QtCore import QRect
        from rawflow import theme as T
        if btn is not self.target:
            if self.target is not None:
                self.target.removeEventFilter(self)
            btn.installEventFilter(self)          # si la barra cambia de tamaño, se recoloca con él
            self.target = btn
        goal = QRect(btn.geometry())
        if animate and self.isVisible() and self.geometry() != goal and not T.reduce_motion() and goal.width() > 0:
            self._a.stop()
            self._a.setStartValue(QRectF(self.geometry()))
            self._a.setEndValue(QRectF(goal))
            self._a.start()
        else:
            self._a.stop()
            self.setGeometry(goal)
        self.show()
        self.lower()
        self.update()
        if self._a.state() != QVariantAnimation.State.Running:
            self._relit()

    def eventFilter(self, obj, ev):  # noqa: N802
        from PySide6.QtCore import QEvent
        if obj is self.target:
            if ev.type() in (QEvent.Type.Move, QEvent.Type.Resize) and self._a.state() != QVariantAnimation.State.Running:
                self.setGeometry(obj.geometry())
                self._relit()
            elif ev.type() == QEvent.Type.EnabledChange:      # durante el evento, apagado: lima apagado
                self.update()
        return False

    def paintEvent(self, _):  # noqa: N802
        from rawflow import theme as T
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        dim = self.target is not None and not self.target.isEnabled()
        p.setBrush(QColor(T.ACCENT_DIM if dim else T.ACCENT))
        r = QRectF(self.rect())
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)

class RippleButton(QPushButton):
    """Botón que, al pulsarlo, suelta una onda desde donde tocaste (se nota que «entró» el clic)."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._pos = QPointF(0, 0)
        self._k = 1.0
        self._a = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=460,
                                    easingCurve=QEasingCurve.Type.OutCubic)
        self._a.valueChanged.connect(self._step)
        # (20-dic-2026, MEJORAS-400 nº 41) al pasar de apagado a listo, el color entra de izquierda a derecha (380 ms)
        self._fill = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=380,
                                       easingCurve=QEasingCurve.Type.OutCubic)
        self._fill.valueChanged.connect(lambda _v: self.update())
        # (24-dic-2026) mientras lo pulsas se hunde un pelo (2 %) y al soltarlo vuelve: el dedo lo nota antes de que pase nada
        self._hund = 0.0
        self._ha = QVariantAnimation(self)
        self._ha.valueChanged.connect(self._hunde)
        self.pressed.connect(lambda: self._pulsa(1.0, 90, QEasingCurve.Type.OutCubic))
        self.released.connect(lambda: self._pulsa(0.0, 240, QEasingCurve.Type.OutBack))

    def _hunde(self, v) -> None:
        self._hund = float(v)
        self.update()

    def _pulsa(self, a: float, ms: int, curva) -> None:
        self._ha.stop()
        if T.reduce_motion() or not self.isVisible():
            self._hunde(0.0)
            return
        self._ha.setDuration(ms)
        self._ha.setEasingCurve(curva)
        self._ha.setStartValue(self._hund)
        self._ha.setEndValue(a)
        self._ha.start()

    def _step(self, v) -> None:
        self._k = float(v)
        self.update()

    def _rotulo(self) -> str:
        """(24-dic-2026) Lo que se enseña: mientras entra el color, el número sube contando hasta el suyo, siempre con las mismas cifras
        (de 1,000 a 1,044): así el texto, que va centrado, no baila. `text()` es siempre el de verdad."""
        import re
        t, k = self.text(), self.fill_k()
        m = re.search(r"\d[\d,]*", t) if k < 1.0 else None
        n = int(m.group(0).replace(",", "")) if m else 0
        if n < 100:
            return t
        desde = 10 ** (len(str(n)) - 1)
        return t[:m.start()] + f"{round(desde + (n - desde) * k):,}" + t[m.end():]

    def changeEvent(self, e):  # noqa: N802
        super().changeEvent(e)
        if e.type() == QEvent.Type.EnabledChange:
            if self.isEnabled() and self.isVisible() and not T.reduce_motion():
                self._fill.stop()
                self._fill.start()
            elif not self.isEnabled():
                self._fill.stop()

    def fill_k(self) -> float:
        """Cuánto del botón ya tiene su color (1 = entero; <1 mientras entra tras habilitarse)."""
        return float(self._fill.currentValue()) if self._fill.state() == QVariantAnimation.State.Running else 1.0

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.isEnabled() and not T.reduce_motion():
            self._pos = QPointF(e.position())
            self._a.stop()
            self._a.start()
        super().mousePressEvent(e)

    def keyPressEvent(self, e):  # noqa: N802
        # (14-dic-2026, «microanimaciones») Con el teclado (Espacio, Intro) la onda sale del centro: antes solo con el
        # ratón, y al pulsar con Tab + Espacio no se notaba nada hasta que cambiaba la pantalla.
        if e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter) and not e.isAutoRepeat() \
                and self.isEnabled() and not T.reduce_motion():
            self._pos = QPointF(self.width() / 2, self.height() / 2)
            self._a.stop()
            self._a.start()
        super().keyPressEvent(e)

    def paintEvent(self, e):  # noqa: N802
        from PySide6.QtWidgets import QStyle, QStyleOptionButton
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        opt.text = self._rotulo()
        p = QPainter(self)
        if abs(self._hund) > 0.001:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            c, k = QRectF(self.rect()).center(), 1.0 - 0.02 * self._hund
            p.translate(c)
            p.scale(k, k)
            p.translate(-c)
        self.style().drawControl(QStyle.ControlElement.CE_PushButton, opt, p, self)
        p.end()
        fk = self.fill_k()
        if fk < 1.0:                                  # (nº 41) lo que aún no se llenó, tapado con el fondo apagado
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(self.rect()), 14, 14)
            p.setClipPath(clip)
            x = self.width() * fk
            c = QColor(T.BG)
            c.setAlphaF(0.55)
            p.fillRect(QRectF(x, 0, self.width() - x, self.height()), c)
            p.end()
        if self._a.state() != QVariantAnimation.State.Running:
            return
        # (4.26) la onda era un círculo de borde duro tan grande que se veía como una franja barriendo el botón y
        # tapaba el texto. Ahora es una onda suave (borde difuminado) que llega a la esquina más lejana y se apaga.
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 14, 14)
        p.setClipPath(clip)
        far = max(((self._pos.x() - x) ** 2 + (self._pos.y() - y) ** 2) ** 0.5
                  for x in (0, self.width()) for y in (0, self.height()))
        r = 12 + self._k * far
        g = QRadialGradient(self._pos, r)
        a = 0.22 * (1.0 - self._k) ** 1.4
        for stop, f in ((0.0, 0.55), (0.75, 1.0), (1.0, 0.0)):
            c = QColor("#FFFFFF")
            c.setAlphaF(a * f)
            g.setColorAt(stop, c)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawEllipse(self._pos, r, r)


def mix(a: QColor, b: QColor, k: float) -> QColor:
    """Color entre `a` (k=0) y `b` (k=1), con su transparencia: para pasar de un estado a otro sin saltos."""
    k = 0.0 if k < 0 else 1.0 if k > 1 else k
    return QColor(round(a.red() + (b.red() - a.red()) * k), round(a.green() + (b.green() - a.green()) * k),
                  round(a.blue() + (b.blue() - a.blue()) * k), round(a.alpha() + (b.alpha() - a.alpha()) * k))


class ActivityView(QWidget):
    """Lo último que hizo RawFlow, en renglones (lo más nuevo abajo; lo antiguo se desvanece hacia arriba). Cada
    renglón nuevo entra subiendo con un fundido. `add()` se puede llamar desde cualquier hilo."""

    MAX = 400
    IN_MS = 260

    def __init__(self, parent=None):
        super().__init__(parent)
        import collections
        self._pending: collections.deque = collections.deque()
        self._lines: list[tuple] = []                 # (hora, texto, momento en que entró)
        self.setMinimumHeight(0)                      # lo único que cede si la ventana es baja (nunca pisa «Empezar»)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._poll = QTimer(self, interval=150, timeout=self._drain)
        self._poll.start()
        self._frames = QTimer(self, interval=16, timeout=self.update)     # solo mientras entra un renglón

    def add(self, text: str) -> None:
        s = text.strip()
        s = s.lstrip("·").strip()
        if s and not s.startswith("==="):
            from rawflow.timing import clock
            self._pending.append((clock(secs=True), s))      # (11-dic-2026) «3:05:12 PM»

    def _drain(self) -> None:
        if not self._pending:
            return
        import time as _t
        now = _t.monotonic()
        while self._pending:
            hh, s = self._pending.popleft()
            if self._lines and self._lines[-1][1] == s:           # el mismo aviso repetido: una sola vez
                continue
            self._lines.append((hh, s, now))
        del self._lines[:-self.MAX]
        if self.isVisible() and not T.reduce_motion():
            self._frames.start()
        self.update()

    def paintEvent(self, _):  # noqa: N802
        import time as _t
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        w, h = self.width(), self.height()
        p.fillRect(QRectF(0, 0, w, 1), QColor(T.BORDER))          # separa lo de ahora (arriba) del historial
        if h < 56:                                                 # ventana muy baja: sin sitio para renglones
            self._frames.stop()
            return
        p.setFont(font(11, QFont.Weight.DemiBold))
        p.setPen(QColor(T.MUTED))
        f = p.font()
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5)
        p.setFont(f)
        p.drawText(QPointF(0, 32), "ACTIVIDAD")
        top = 46
        if not self._lines:
            p.setFont(font(12.5))
            p.setPen(QColor(T.FAINT))
            p.drawText(QRectF(0, top, w, 22), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       "Aquí verás, paso a paso, lo que RawFlow va haciendo.")
            self._frames.stop()
            return
        now = _t.monotonic()
        tf, lf = font(11.5, tnum=True), font(12)
        fm = QFontMetrics(lf)
        row = 23
        n = max(1, int((h - top) // row))
        vis = self._lines[-n:]
        age = (now - vis[-1][2]) * 1000.0
        k = 1.0 if age >= self.IN_MS or T.reduce_motion() else 1 - (1 - age / self.IN_MS) ** 3    # salida suave
        if k >= 1.0:
            self._frames.stop()
        lleno = len(self._lines) > n                                 # ya no caben todos: la lista se desplaza
        shift = (1.0 - k) * row if lleno else 0.0                    # todo sube un renglón mientras entra el nuevo
        y0 = h - len(vis) * row if lleno else top                    # mientras caben, bajo el título y hacia abajo
        p.setClipRect(QRectF(0, top - 4, w, h - top + 4))
        tw = QFontMetrics(tf).horizontalAdvance("12:59:59 PM") + 2     # (11-dic-2026) la hora en 12 h es más ancha
        for i, (hh, s, _t0) in enumerate(vis):
            y = y0 + i * row + shift
            depth = len(vis) - 1 - i                                 # 0 = el más nuevo
            a = max(0.22, 1.0 - depth * (0.78 / max(4, n)))
            if depth == 0:
                a *= k
            c = QColor(T.FAINT)
            c.setAlphaF(a * 0.9)
            p.setPen(c)
            p.setFont(tf)
            p.drawText(QRectF(0, y, tw, row), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, hh)
            c = QColor(T.TEXT if depth == 0 else T.MUTED)
            if s.startswith(("✓", "✔")):
                c = QColor(T.OK)
            elif s.startswith(("⚠", "✗", "✘")):
                c = QColor(T.DANGER)
            c.setAlphaF(a)
            p.setPen(c)
            p.setFont(lf)
            p.drawText(QRectF(tw + 8, y, w - tw - 8, row), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       fm.elidedText(s, Qt.TextElideMode.ElideRight, int(w - tw - 12)))


# --------------------------------------------------------------------------
class DriveCard(QFrame):
    """Tarjeta de una memoria/USB. Clic para incluirla o excluirla."""

    toggled = Signal(str, bool)
    H = 116
    H2 = 174                                     # (4.81) con miniaturas, días y cámaras

    def __init__(self, drive: Drive, parent=None):
        super().__init__(parent)
        self.drive = drive
        self.selected = True
        self.state = "scanning"  # scanning | done | empty
        self.visited = 0
        self.found = 0
        self.found_bytes = 0
        self.formats: list[str] = []
        self.events = 0                          # eventos que trae (separados por horas sin fotos); 0 = sin saber
        self._hover = False
        self._pressed = False
        self._sel, self._hov = 1.0, 0.0          # 0..1: cuánto de «marcada» y de «ratón encima» (se animan)
        self._a_sel = QVariantAnimation(self, duration=220, easingCurve=QEasingCurve.Type.OutCubic)
        self._a_sel.valueChanged.connect(lambda v: self._blend("_sel", v))
        self._a_hov = QVariantAnimation(self, duration=150, easingCurve=QEasingCurve.Type.OutCubic)
        self._a_hov.valueChanged.connect(lambda v: self._blend("_hov", v))
        self._phase = 0.0
        import time as _time
        self._now = _time.monotonic
        self._born = self._now()                 # (26-nov-2026) «¡encontré una!»: ondas desde el icono al aparecer
        self._done_t = 0.0                       # …y al contar sus fotos: el número sube y el icono da un salto
        # (4.81, mejoras 11, 13, 14, 15 y 18) miniaturas, días con sus fotos, cámaras, cuántas ya se copiaron antes y
        # el tiempo estimado; con eso la tarjeta crece (animada) de H a H2
        self.thumbs: list = []                   # [(QPixmap, hora en que llegó)]
        self.days: list = []                     # [("sáb 6", 820)]
        self.cams: list = []                     # [("Canon", 620)]
        self.copied = 0
        self.est = ""
        self.unread = ""                         # (23-dic-2026) la carpeta suya que no se dejó leer
        self._h_anim = None
        self.setFixedHeight(self.H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        if drive.fstype == "carpeta":
            self.setToolTip(drive.mountpoint)             # la ruta entera (en la tarjeta solo cabe dónde está)
        self._timer = QTimer(self, interval=16, timeout=self._tick)
        self._timer.start()
        self._fade = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=380,
                                       easingCurve=QEasingCurve.Type.OutCubic)
        self._fade.valueChanged.connect(lambda _: self.update())
        self._fade.start()

    # --- estado ---------------------------------------------------------
    def set_selected(self, on: bool):
        self.selected = bool(on)
        self._go(self._a_sel, "_sel", 1.0 if on else 0.0)

    def set_scanning(self, visited: int, found: int):
        self.state = "scanning"
        self.visited, self.found = visited, found
        if not self._timer.isActive():
            self._timer.start()
        self.update()

    RIPPLE, COUNT = 1.6, 0.9                     # s: ondas al aparecer; el número contando al terminar

    def set_done(self, found: int, found_bytes: int, formats: list[str]):
        new = self.state == "scanning" or found != self.found
        self.state = "done" if found else "empty"
        self.found, self.found_bytes, self.formats = found, found_bytes, formats
        if new and found and not T.reduce_motion():
            self._done_t = self._now()           # el número sube contando y el icono salta
            self._timer.start()
        elif not self._animating():
            self._timer.stop()
        self.update()

    def set_unread(self, name: str) -> None:
        if name != self.unread:
            self.unread = name
            self.setToolTip(f"No pude leer «{name}»: puede tener más fotos." if name else "")
            self.update()

    def _animating(self) -> bool:
        if T.reduce_motion():
            return False
        now = self._now()
        return now - self._born < self.RIPPLE or (self._done_t and now - self._done_t < self.COUNT)

    def set_info(self, days=None, cams=None, copied: int = 0, est: str = "") -> None:
        changed = (days or []) != self.days or (cams or []) != self.cams or copied != self.copied or est != self.est
        self.days, self.cams, self.copied, self.est = list(days or []), list(cams or []), int(copied or 0), est or ""
        if changed:
            self._grow()
            self.update()

    def add_thumb(self, img) -> None:
        """Una miniatura más (QImage), que entra con un fundido."""
        from PySide6.QtGui import QPixmap
        if len(self.thumbs) >= 4 or img is None or img.isNull():
            return
        self.thumbs.append((QPixmap.fromImage(img), self._now()))
        self._grow()
        if not T.reduce_motion():
            self._timer.start()
        self.update()

    def _tall(self) -> bool:
        return bool(self.thumbs or self.days or self.cams)

    def _grow(self) -> None:
        to = self.H2 if self._tall() else self.H
        if self.maximumHeight() == to or getattr(self, "_rf_slide", None) is not None and \
                self._rf_slide.state() == QVariantAnimation.State.Running:
            if self.maximumHeight() != to and self.minimumHeight() == self.maximumHeight():
                QTimer.singleShot(450, self._grow)          # aún entrando: crece al acabar
            return
        if T.reduce_motion() or not self.isVisible():
            self.setFixedHeight(to)
            return
        a = self._h_anim = QVariantAnimation(self, startValue=float(self.height()), endValue=float(to), duration=320,
                                             easingCurve=QEasingCurve.Type.OutCubic)
        a.valueChanged.connect(lambda v: self.setFixedHeight(int(float(v))))
        a.start()

    def set_events(self, n: int):
        if n != self.events:
            self.events = n
            self.update()

    def _tick(self):
        from rawflow.anim import smooth                 # con el reloj (no contando vueltas): cruza siempre a la misma velocidad
        self._phase = smooth(((self._now() - self._born) / 1.5) % 1.0)
        if self.state != "scanning" and not self._animating() and not self._thumbs_fading():
            self._timer.stop()                   # terminó todo: no se repinta más
        self.update()

    def _thumbs_fading(self) -> bool:
        now = self._now()
        return any(now - t < 0.5 for _, t in self.thumbs) and not T.reduce_motion()

    # --- interacción ----------------------------------------------------
    def _blend(self, attr: str, v) -> None:
        setattr(self, attr, float(v))
        self.update()

    def _go(self, a: QVariantAnimation, attr: str, to: float) -> None:
        """Lleva la mezcla a `to` con una transición corta (o de golpe con «Reducir movimiento»)."""
        if T.reduce_motion() or not self.isVisible():
            a.stop()
            self._blend(attr, to)
            return
        a.stop()
        a.setStartValue(float(getattr(self, attr)))
        a.setEndValue(float(to))
        a.start()

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self.update()

    def mouseReleaseEvent(self, e):  # noqa: N802
        self._pressed = False
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.set_selected(not self.selected)
            self.toggled.emit(self.drive.key, self.selected)
        self.update()

    def enterEvent(self, _):  # noqa: N802
        self._hover = True
        self._go(self._a_hov, "_hov", 1.0)

    def leaveEvent(self, _):  # noqa: N802
        self._hover = False
        self._pressed = False
        self._go(self._a_hov, "_hov", 0.0)

    # --- dibujo ---------------------------------------------------------
    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        v = self._fade.currentValue()
        p.setOpacity(1.0 if v is None else float(v))
        # mientras entra o sale (su alto se anima) se dibuja ENTERA y se ve lo que cabe: con el alto del momento,
        # la barra y los textos de abajo se montaban sobre el nombre
        full_h = self.H2 if self._tall() else self.H
        r = QRectF(0, 0, self.width(), max(self.height(), full_h)).adjusted(1, 3, -1, -1)

        sel, hov = self._sel, self._hov
        if hov > 0.01 and self.isEnabled() and T.decorative():   # (4.81, mejora 19) sube 2 px con su sombra
            p.setPen(Qt.PenStyle.NoPen)
            for k in range(3):
                sh = QColor(0, 0, 0, int((34 - 10 * k) * hov))
                p.setBrush(sh)
                p.drawRoundedRect(r.adjusted(2 - k, 3 + k, -2 + k, 2 + k), 14 + k, 14 + k)
            p.translate(0, -2.0 * hov)
        bg = mix(mix(QColor(T.SURFACE_2), QColor("#20232B"), hov), QColor("#1E2318"), sel)
        if self._pressed:
            bg = bg.darker(112)                   # se «hunde» un poco mientras se pulsa
        acc = QColor(T.ACCENT)
        acc.setAlpha(170)
        border = mix(mix(QColor(T.BORDER), QColor(T.BORDER_HI), hov), acc, sel)
        now = self._now()
        rip = 1.0 if T.reduce_motion() else min(1.0, (now - self._born) / self.RIPPLE)      # 0→1 al aparecer
        cnt = 1.0 if not self._done_t else min(1.0, (now - self._done_t) / self.COUNT)     # 0→1 al contar
        glow = (1.0 - rip) ** 2                   # el borde se enciende al llegar y se apaga
        flash = (1.0 - cnt) ** 2 if self._done_t else 0.0
        if glow > 0.01 or flash > 0.01:
            halo = QColor(T.OK if flash > glow else T.ACCENT)
            halo.setAlphaF(min(1.0, 0.9 * max(glow, flash)))
            border = mix(border, halo, max(glow, flash))
        p.setPen(QPen(border, 1.3 + 1.7 * max(glow, flash)))
        p.setBrush(bg)
        p.drawRoundedRect(r, 14, 14)
        if self.state == "scanning" and not T.reduce_motion():   # (4.81, mejora 70) un brillo cruza la tarjeta leyendo
            band = r.width() * 0.55
            x = r.left() - band + (r.width() + band * 2) * self._phase
            g = QLinearGradient(x, r.top(), x + band, r.bottom())
            c0, c1 = QColor(255, 255, 255, 0), QColor(255, 255, 255, 16)
            g.setColorAt(0, c0)
            g.setColorAt(0.5, c1)
            g.setColorAt(1, c0)
            clip = QPainterPath()
            clip.addRoundedRect(r, 14, 14)
            p.save()
            p.setClipPath(clip)
            p.fillRect(r, g)
            p.restore()

        # icono: tarjeta SD, o carpeta si se arrastró a RawFlow
        ix, iy = r.left() + 18, r.top() + 18
        icon = QRectF(ix, iy, 40, 40)
        if rip < 1.0:                             # ondas tipo sonar desde el icono: «¡encontré una!»
            p.save()
            p.setClipRect(r)
            for k0 in (0.0, 0.28):
                t = (rip - k0) / (1.0 - k0) if rip > k0 else 0.0
                if 0.0 < t < 1.0:
                    e = QEasingCurve(QEasingCurve.Type.OutCubic).valueForProgress(t)
                    rad = 20 + 70 * e
                    ring = QColor(T.ACCENT)
                    ring.setAlphaF(0.75 * (1.0 - t))
                    p.setPen(QPen(ring, 2.0 + 2.0 * (1.0 - t)))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawEllipse(icon.center(), rad, rad)
            p.restore()
        pop = 1.0
        if self._done_t and cnt < 1.0:            # el icono da un saltito al terminar de contar
            pop = 1.0 + 0.18 * math.sin(math.pi * min(1.0, cnt / 0.45))
        p.save()
        if pop != 1.0:
            c0 = icon.center()
            p.translate(c0)
            p.scale(pop, pop)
            p.translate(-c0)
        p.setPen(Qt.PenStyle.NoPen)
        chip = mix(QColor(T.BORDER_HI), QColor(T.ACCENT), sel)
        p.setBrush(chip)
        p.drawRoundedRect(icon, 10, 10)
        ink = mix(QColor(T.MUTED), QColor(T.ACCENT_INK), sel)
        if self.drive.fstype in ("carpeta", "sueltas"):
            fx, fy = ix + 9, iy + 12
            p.setBrush(ink)
            p.drawRoundedRect(QRectF(fx, fy, 10, 5), 1.5, 1.5)          # pestaña
            p.drawRoundedRect(QRectF(fx, fy + 3, 22, 15), 2.5, 2.5)     # carpeta
        else:
            sd = QPainterPath()
            sx, sy, sw, sh = ix + 12, iy + 9, 16, 22
            sd.moveTo(sx + 5, sy)
            sd.lineTo(sx + sw, sy)
            sd.lineTo(sx + sw, sy + sh)
            sd.lineTo(sx, sy + sh)
            sd.lineTo(sx, sy + 5)
            sd.closeSubpath()
            p.setBrush(ink)
            p.drawPath(sd)
            p.setBrush(chip)
            for k in range(3):
                p.drawRect(QRectF(sx + 5 + k * 3.6, sy + 2.5, 1.6, 5))
        p.restore()

        # textos (el nombre deja sitio al check; la línea de debajo ya no lo tiene encima y usa todo el ancho)
        tx = ix + 56
        tw = r.width() - (tx - r.left()) - 52
        p.setPen(QColor(T.TEXT))
        p.setFont(font(14, QFont.Weight.DemiBold))
        fm = QFontMetrics(p.font())
        p.drawText(QPointF(tx, iy + 16), fm.elidedText(self.drive.label, Qt.TextElideMode.ElideRight, int(tw)))
        p.setFont(font(11.5))
        p.setPen(QColor(T.MUTED))
        if self.drive.fstype == "carpeta":                  # dónde está (la carpeta de arriba), en Mac y en Windows
            import os
            up = os.path.basename(os.path.dirname(self.drive.mountpoint.rstrip("\\/")))
            sub = f"Carpeta · en {up}" if up else "Carpeta arrastrada"
        elif self.drive.fstype == "sueltas":
            sub = "Fotos arrastradas"
        else:
            kind = "Memoria" if self.drive.removable else "Disco externo"
            sub = f"{kind} · {human_size(self.drive.total)}"
        fm = QFontMetrics(p.font())
        sub_w = int(r.right() - 18 - tx)
        if self.unread:
            p.setPen(QColor(T.WARN))
            p.drawText(QPointF(tx, iy + 36), fm.elidedText(f"⚠ No pude leer «{self.unread}»", Qt.TextElideMode.ElideRight, sub_w))
            p.setPen(QColor(T.MUTED))
        elif self.copied:                                  # (4.81, mejora 15) ya pasaron por RawFlow antes
            tag = f"  ·  {self.copied:,} ya copiadas"
            sub_t = fm.elidedText(sub, Qt.TextElideMode.ElideRight, max(40, sub_w - fm.horizontalAdvance(tag)))
            p.drawText(QPointF(tx, iy + 36), sub_t)
            p.setPen(QColor(T.WARN))
            p.drawText(QPointF(tx + fm.horizontalAdvance(sub_t), iy + 36), tag)
            p.setPen(QColor(T.MUTED))
        else:
            p.drawText(QPointF(tx, iy + 36), fm.elidedText(sub, Qt.TextElideMode.ElideRight, sub_w))
        if self._tall():                                   # (4.81, mejoras 11, 13 y 14) miniaturas, días y cámaras
            ty0 = iy + 52
            room = (r.right() - 18) - ix                    # (las 4 caben siempre: antes la 4.ª se cortaba)
            tw_ = max(30.0, min(56.0, (room - 3 * 7) / 4))
            th_ = round(tw_ * 37 / 56)
            now2 = self._now()
            for i, (pm, t0) in enumerate(self.thumbs[:4]):
                tr = QRectF(ix + i * (tw_ + 7), ty0, tw_, th_)
                op = 1.0 if T.reduce_motion() else min(1.0, (now2 - t0) / 0.45)
                k_ = max(tr.width() / pm.width(), tr.height() / pm.height())
                sw_, sh_ = tr.width() / k_, tr.height() / k_
                src = QRectF((pm.width() - sw_) / 2, (pm.height() - sh_) / 2, sw_, sh_)
                clip = QPainterPath()
                clip.addRoundedRect(tr, 6, 6)
                p.save()
                p.setClipPath(clip)
                p.setOpacity(p.opacity() * op)
                p.drawPixmap(tr, pm, src)
                p.restore()
            # «dom 16 · Sony»; con varios días o cámaras, cuántas de cada: «vie 13 (1) · sáb 14 (4) · Canon 4 · Sony 1»
            one_d = len(self.days) == 1
            bits = [d if one_d else f"{d} ({n:,})" for d, n in self.days[:3]]
            if len(self.days) > 3:
                bits.append(f"+{len(self.days) - 3} días")
            one_c = len(self.cams) == 1
            bits += [c if one_c else f"{c} {n:,}" for c, n in self.cams[:3]]
            line = "  ·  ".join(bits)
            if line:
                p.setFont(font(11, QFont.Weight.Medium))
                p.setPen(QColor(T.MUTED))
                fm3 = QFontMetrics(p.font())
                p.drawText(QPointF(ix, ty0 + th_ + 17), fm3.elidedText(line, Qt.TextElideMode.ElideRight,
                                                                       int(r.width() - 36)))

        # check
        cr = QRectF(r.right() - 38, r.top() + 18, 22, 22)
        base_op = p.opacity()
        if sel < 1.0:                             # el aro vacío se va mientras entra el check
            p.setOpacity(base_op * (1.0 - sel))
            p.setPen(QPen(QColor(T.BORDER_HI), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(cr)
        if sel > 0.0:                             # el check entra creciendo desde el centro
            p.setOpacity(base_op * sel)
            k = 0.6 + 0.4 * sel
            c = cr.center()
            p.save()
            p.translate(c)
            p.scale(k, k)
            p.translate(-c)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(T.ACCENT))
            p.drawEllipse(cr)
            pen = QPen(QColor(T.ACCENT_INK), 2.2, Qt.PenStyle.SolidLine,
                       Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            path = QPainterPath(QPointF(cr.left() + 6, cr.center().y()))
            path.lineTo(cr.left() + 9.5, cr.center().y() + 3.5)
            path.lineTo(cr.right() - 5.5, cr.top() + 7.5)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            p.restore()
        p.setOpacity(base_op)

        # barra / estado
        by = r.bottom() - 32
        bar = QRectF(r.left() + 18, by, r.width() - 36, 4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.BG))
        if self.state == "scanning" or self.drive.total:   # carpeta arrastrada: no tiene «capacidad», sin barra vacía
            p.drawRoundedRect(bar, 2, 2)
        if self.state == "scanning":
            w = bar.width() * 0.28
            x = bar.left() - w + (bar.width() + w) * self._phase
            g = QLinearGradient(x, 0, x + w, 0)
            c = QColor(T.ACCENT)
            c0 = QColor(c)
            c0.setAlpha(0)
            g.setColorAt(0, c0)
            g.setColorAt(.5, c)
            g.setColorAt(1, c0)
            clip = QPainterPath()
            clip.addRoundedRect(bar, 2, 2)
            p.save()
            p.setClipPath(clip)
            p.setBrush(g)
            p.drawRect(QRectF(x, bar.top(), w, bar.height()))
            p.restore()
        elif self.drive.total:
            frac = min(1.0, self.drive.used / self.drive.total)
            p.setBrush(mix(QColor(T.FAINT), QColor(T.ACCENT), sel))
            p.drawRoundedRect(QRectF(bar.left(), bar.top(), max(4, bar.width() * frac), 4), 2, 2)

        p.setFont(font(11.5, QFont.Weight.Medium))
        ty = r.bottom() - 10
        if self.state == "scanning":
            p.setPen(QColor(T.MUTED))
            p.drawText(QPointF(bar.left(), ty),
                       f"Analizando…  {self.visited:,} archivos  ·  {self.found:,} RAW")
        elif self.state == "empty":
            p.setPen(QColor(T.FAINT))
            p.drawText(QPointF(bar.left(), ty), "Sin archivos RAW")
        else:
            col = mix(QColor(T.MUTED), QColor(T.ACCENT), sel)
            if flash > 0.01:
                col = mix(col, QColor(T.OK), flash)
            p.setPen(col)
            shown = self.found if cnt >= 1.0 else int(round(
                self.found * QEasingCurve(QEasingCurve.Type.OutCubic).valueForProgress(cnt)))
            fm = QFontMetrics(p.font())
            fmt = "  ".join(self.formats[:4])
            txt, fmt = self._pie(f"{shown:,} RAW", fmt, fm, bar.width())
            p.drawText(QPointF(bar.left(), ty), txt)
            p.setPen(QColor(T.MUTED))
            p.drawText(QPointF(bar.right() - fm.horizontalAdvance(fmt), ty), fmt)

    def _pie(self, cuantas: str, fmt: str, fm: QFontMetrics, ancho: float) -> tuple[str, str]:
        """(24-dic-2026) Lo que cabe en el renglón de abajo, de más a menos importante: cuántas, cuánto tardará, cuánto ocupan, cuántos
        eventos y el formato. (Con 1,044 fotos el tiempo se montaba encima de «ARW»: «≈ 7 h 16 minARW»)."""
        peso = human_size(self.found_bytes)
        ev = f"{self.events} evento{'s' if self.events != 1 else ''}" if self.events else ""
        est = self.est if self.est and self.selected else ""        # (4.81, mejora 18) cuánto tardará
        for bits, f in (((cuantas, peso, ev, est), fmt), ((cuantas, peso, ev, est), ""), ((cuantas, peso, est), ""), ((cuantas, est), "")):
            t = "  ·  ".join(b for b in bits if b)
            if fm.horizontalAdvance(t) + (fm.horizontalAdvance(f) + 14 if f else 0) <= ancho:
                return t, f
        return fm.elidedText(t, Qt.TextElideMode.ElideRight, int(ancho)), ""


# --------------------------------------------------------------------------
class EmptyDrives(QWidget):
    """Estado vacío: invita a conectar una memoria."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(220)
        self._phase = 0.0
        import time as _time
        from rawflow.anim import frame_timer
        self._now = _time.monotonic
        self._t0 = self._now()
        self._t = frame_timer(self, 33, self._tick)   # (de precisión en Windows: el de 30 ms iba a saltos de 31/47 ms)
        self._t.start()

    def _tick(self):
        w = self.window()                       # oculta, al fondo o durante un evento: no se anima (CPU y calor)
        if not self.isVisible() or not (w and w.isActiveWindow()):
            if self._t.interval() != 300:       # …y solo mira de vez en cuando si ya toca volver a animarse
                self._t.setInterval(300)
            return
        if self._t.interval() != 33:
            self._t.setInterval(33)
        self._phase = ((self._now() - self._t0) * 0.5) % 1.0     # un pulso cada 2 s, medido con el reloj
        self.update()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        pen = QPen(QColor(T.BORDER_HI), 1.3, Qt.PenStyle.DashLine)
        pen.setDashPattern([4, 4])
        # (14-dic-2026, «microanimaciones») el borde punteado avanza despacio (6 px/s, con el reloj): el hueco «espera»
        # algo; con «Reducir movimiento» o sin la ventana delante, quieto (no se repinta)
        if T.decorative():
            pen.setDashOffset(-((self._now() - self._t0) * 6.0 / 1.3) % 8.0)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 14, 14)
        c = r.center()
        # pulso
        import math
        for k in range(2):
            ph = (self._phase + k * 0.5) % 1.0
            e = 1.0 - (1.0 - ph) ** 2.2             # la onda sale rápida y se va frenando mientras se apaga (tipo sonar)
            col = QColor(T.ACCENT)
            col.setAlphaF(0.42 * (1 - ph) ** 1.5)
            p.setPen(QPen(col, 1.5))
            rad = 14 + 32 * e
            p.drawEllipse(QPointF(c.x(), c.y() - 22), rad, rad)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.ACCENT))
        # el punto respira entero con la onda (antes solo a lo ancho: se veía como un óvalo que se aplastaba)
        dot = 6 + math.sin(self._phase * 6.283) * 0.8
        p.drawEllipse(QPointF(c.x(), c.y() - 22), dot, dot)
        tr = QRectF(r.left() + 18, c.y() + 18, r.width() - 36, 60)        # el texto se ajusta al ancho: nunca se corta
        wrap = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap
        p.setPen(QColor(T.TEXT))
        p.setFont(font(14, QFont.Weight.DemiBold))
        used = p.boundingRect(tr, wrap, "Conecta una memoria\no arrastra aquí una carpeta")
        p.drawText(tr, wrap, "Conecta una memoria\no arrastra aquí una carpeta")
        p.setPen(QColor(T.MUTED))
        p.setFont(font(12))
        p.drawText(QRectF(tr.left(), used.bottom() + 8, tr.width(), 40), wrap,
                   "También fotos sueltas o un evento de RawFlow")


class DropOverlay(QWidget):
    """Mientras arrastras algo encima de RawFlow: «Suelta para añadir», con un marco lima a rayas que se mueve.
    No recibe clics ni lo que se suelta (eso lo hace la ventana): solo se ve, y aparece y se va con un fundido."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAcceptDrops(False)
        self._k, self._target, self._dash = 0.0, 0.0, 0.0
        import time as _time
        self._now = _time.monotonic
        self._last = 0.0
        self._t = QTimer(self, interval=16, timeout=self._tick)
        self.hide()

    def show_over(self, on: bool):
        self._target = 1.0 if on else 0.0
        if T.reduce_motion():                     # «Reducir movimiento» de macOS: sin fundido, al instante
            self._k = self._target
        if on:
            self.setGeometry(self.parentWidget().rect())
            self.raise_()
            self.show()
        if not self._t.isActive():
            self._last = self._now()
        self._t.start()

    def _tick(self):
        import math
        now = self._now()
        dt = min(0.1, max(0.0, now - self._last))
        self._last = now
        # entrar: rápido y frenando (decelera); salir: aún más rápido. Con el reloj: igual de rápido a 60 que a 30 fps
        rate = 10.9 if self._target > self._k else 15.5
        self._k += ((self._target - self._k) * (1.0 - math.exp(-rate * dt)) if abs(self._target - self._k) > 0.01
                    else (self._target - self._k))
        # (30-nov-2026) las rayas del marco daban un salto cada 0,4 s: el desfase volvía a empezar en 16 y el dibujo de
        # la raya mide 11 (6 de raya + 5 de hueco); ahora da la vuelta justo donde se repite y avanza con el reloj
        self._dash = (self._dash + 37.5 * dt) % 11.0
        if self._k <= 0.001 and self._target == 0.0:
            self._t.stop()
            self.hide()
        self.update()

    def paintEvent(self, _):  # noqa: N802
        k = self._k
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg = QColor(T.BG)
        bg.setAlphaF(0.95 * k)
        p.fillRect(self.rect(), bg)
        r = QRectF(self.rect()).adjusted(22, 22, -22, -22)
        r.adjust((1 - k) * 18, (1 - k) * 18, -(1 - k) * 18, -(1 - k) * 18)   # crece un poco al aparecer
        acc = QColor(T.ACCENT)
        acc.setAlphaF(0.9 * k)
        pen = QPen(acc, 2.2, Qt.PenStyle.CustomDashLine)
        pen.setDashPattern([6, 5])
        pen.setDashOffset(self._dash)
        p.setPen(pen)
        fill = QColor(T.ACCENT)
        fill.setAlphaF(0.05 * k)
        p.setBrush(fill)
        p.drawRoundedRect(r, 22, 22)
        c = r.center()
        # icono: carpeta con flecha hacia abajo
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(acc)
        p.drawRoundedRect(QRectF(c.x() - 34, c.y() - 74, 28, 12), 4, 4)
        p.drawRoundedRect(QRectF(c.x() - 34, c.y() - 66, 68, 48), 8, 8)
        ink = QColor(T.ACCENT_INK)
        p.setPen(QPen(ink, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawLine(QPointF(c.x(), c.y() - 56), QPointF(c.x(), c.y() - 30))
        path = QPainterPath(QPointF(c.x() - 10, c.y() - 40))
        path.lineTo(c.x(), c.y() - 30)
        path.lineTo(c.x() + 10, c.y() - 40)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        txt = QColor(T.TEXT)
        txt.setAlphaF(k)
        p.setPen(txt)
        p.setFont(font(24, QFont.Weight.Bold))
        p.drawText(QRectF(r.left(), c.y() + 2, r.width(), 36), Qt.AlignmentFlag.AlignHCenter, "Suelta para añadir")
        mut = QColor(T.MUTED)
        mut.setAlphaF(k)
        p.setPen(mut)
        p.setFont(font(14))
        p.drawText(QRectF(r.left() + 30, c.y() + 42, r.width() - 60, 50),
                   Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap,
                   "Carpetas de fotos (con sus subcarpetas), fotos sueltas o un evento de RawFlow")
        if getattr(self, "count_text", ""):                # (4.81, mejora 9) lo que trae, antes de soltar
            acc2 = QColor(T.ACCENT)
            acc2.setAlphaF(k)
            p.setPen(acc2)
            p.setFont(font(17, QFont.Weight.Bold))
            p.drawText(QRectF(r.left(), c.y() + 96, r.width(), 30), Qt.AlignmentFlag.AlignHCenter, self.count_text)


# --------------------------------------------------------------------------
def icon_pixmap(size: int = 256) -> QPixmap:
    """El icono de RawFlow dibujado nítido a «size» píxeles (vectorial: no se reescala un mapa de bits).
    (9-dic-2026) «Pasos sobre lima»: cuadro lima y el camino de los pasos, de oliva claro a tinta, hasta el ✓ final
    (antes: tarjeta de memoria lima sobre fondo oscuro). Dibujado sobre una rejilla de 512."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 512, size / 512)
    ink = QColor(T.ACCENT_INK)
    fondo = QLinearGradient(0, 16, 0, 496)
    fondo.setColorAt(0.0, QColor("#E6FF86"))
    fondo.setColorAt(1.0, QColor("#C4EE36"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(fondo)
    p.drawRoundedRect(QRectF(16, 16, 480, 480), 108, 108)
    borde = QColor("#6F8A22")
    borde.setAlphaF(0.45)
    p.setPen(QPen(borde, 2))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(17, 17, 478, 478), 107, 107)
    camino = QPainterPath()
    camino.moveTo(150, 140)
    camino.lineTo(300, 140)
    camino.arcTo(QRectF(242, 140, 116, 116), 90, -180)
    camino.lineTo(212, 256)
    camino.arcTo(QRectF(154, 256, 116, 116), 90, 180)
    camino.lineTo(350, 372)
    tinta = QLinearGradient(150, 140, 358, 372)
    tinta.setColorAt(0.0, QColor("#92AD37"))
    tinta.setColorAt(1.0, ink)
    p.setPen(QPen(tinta, 26, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(camino)
    p.setPen(Qt.PenStyle.NoPen)
    for (cx, cy, r), c in (((150, 140, 32), QColor("#92AD37")), ((256, 256, 32), QColor("#566622")),
                           ((358, 372, 50), ink)):
        p.setBrush(c)
        p.drawEllipse(QPointF(cx, cy), r, r)
    p.setPen(QPen(QColor(T.ACCENT), 17, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    check = QPainterPath()
    check.moveTo(335, 373)
    check.lineTo(351, 389)
    check.lineTo(382, 357)
    p.drawPath(check)
    p.end()
    return pm


def app_icon() -> QIcon:
    ico = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        ico.addPixmap(icon_pixmap(s))
    return ico
