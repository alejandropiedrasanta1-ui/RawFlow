"""(24-dic-2026, el usuario: «sigue puliendo más la interfaz del programa y sus animaciones») Piezas dibujadas a mano del inicio y de
Ajustes:

  · KeyPill    las teclas «Boda» / «XV años» (propuesta 10, 9-dic): al pulsarlas se hunden de verdad
  · GoButton   «Empezar»: espera la memoria (una tarjeta que asoma), la lee (una luz que lo recorre), se llena y se hunde al pulsarlo
  · TimeStrip  el tiempo de los 8 pasos en una sola barra: de un vistazo, qué se lleva la noche
  · RailGlide  el fondo de la pestaña elegida de Ajustes: se desliza de una a otra
  · Fichas     las cifras del final, que suben contando
  · Combo      el desplegable de Ajustes y de «Configurar Imagen»

Sin letra de relleno (el usuario, 9-dic: «elimina eso», por el texto de espera del inicio): lo que haya que explicar, con movimiento.
Todo va con el reloj, se puede cortar a medias (sigue desde donde esté), se queda quieto si no se ve y, con «Reducir movimiento», llega
de golpe a su sitio.
"""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QFontMetrics, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QFrame, QComboBox, QPushButton, QSizePolicy, QStyledItemDelegate, QWidget

from rawflow import anim
from rawflow import theme as T
from rawflow.widgets import RippleButton, font, mix

_C = QEasingCurve.Type


def _sale(x: float) -> float:
    """0→1 que sale deprisa y llega suave."""
    x = 0.0 if x < 0 else 1.0 if x > 1 else x
    return 1 - (1 - x) ** 4


class _Vivo:
    """Lleva un atributo de un sitio a otro, desde donde esté: si algo cambia a medias, no salta."""

    def _va(self, attr: str, a: float, ms: int, curva=_C.OutCubic, rebote: float = 0.0) -> None:
        d = self.__dict__.setdefault("_vivos", {})
        v = d.get(attr)
        if v is None:
            v = d[attr] = QVariantAnimation(self)
            v.valueChanged.connect(lambda x, n=attr: self._pon(n, x))
        v.stop()
        if T.reduce_motion() or not self.isVisible():
            self._pon(attr, a)
            return
        c = QEasingCurve(_C.OutBack if rebote and T.decorative() else curva)
        if rebote and T.decorative():
            c.setOvershoot(rebote)
        v.setDuration(anim.dur(ms))
        v.setEasingCurve(c)
        v.setStartValue(float(getattr(self, attr)))
        v.setEndValue(float(a))
        v.start()

    def _pon(self, attr: str, v) -> None:
        setattr(self, attr, float(v))
        self.update()


# ------------------------------------------------------------------------------------------------------------------ las teclas
class KeyPill(_Vivo, QPushButton):
    """Una tecla con relieve. El canto sigue todo el contorno (hecho con el borde de una hoja de estilo salía una media luna negra debajo);
    al pulsarla baja en 70 ms y al soltarla vuelve con un pequeño rebote, o se queda a medio hundir y en lima si es la elegida."""

    CANTO = 5.0

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("noveil", True)              # (el velo de «ratón encima» de ux.py: aquí lo pone la propia tecla)
        self._baja = self._lima = self._enc = 0.0
        self._letra = font(15, QFont.Weight.DemiBold)      # (guardada: la hoja de estilo de toda la app le pone 13 px a la del botón)
        self.pressed.connect(self._mira)
        self.released.connect(self._mira)
        self.toggled.connect(lambda _on: self._mira())

    def _mira(self) -> None:
        dedo, puesta = self.isDown(), self.isChecked()
        self._va("_baja", 1.0 if dedo else 0.72 if puesta else 0.0, 70 if dedo else 240, rebote=0.0 if dedo or puesta else 2.4)
        self._va("_lima", 1.0 if puesta else 0.0, 200)

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        self._baja, self._lima = (0.72, 1.0) if self.isChecked() else (0.0, 0.0)

    def enterEvent(self, e):  # noqa: N802
        self._va("_enc", 1.0, 140)
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        self._va("_enc", 0.0, 200)
        super().leaveEvent(e)

    def sizeHint(self):  # noqa: N802
        t = self.text().strip()
        return QSize(26 + 21 + 8 + QFontMetrics(self._letra).horizontalAdvance(t) + 28, 62)

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.55)
        k, enc, c = max(0.0, min(1.0, self._lima)), self._enc, self.CANTO
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        tapa = QRectF(r.left(), r.top() + self._baja * (c - 1), r.width(), r.height() - c)
        rad = tapa.height() / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(mix(QColor("#090A0D"), QColor("#7B9324"), k))                                    # el canto
        p.drawRoundedRect(r.adjusted(0, c, 0, 0), rad, rad)
        g = QLinearGradient(0, tapa.top(), 0, tapa.bottom())
        g.setColorAt(0, mix(mix(QColor("#2B303A"), QColor("#353B48"), enc), QColor("#E4FF80"), k))
        g.setColorAt(1, mix(mix(QColor("#20242C"), QColor("#282D37"), enc), QColor("#CDF43F"), k))
        p.setBrush(g)
        p.setPen(QPen(mix(mix(QColor("#343945"), QColor("#454B59"), enc), QColor("#E9FF9C"), k), 1))
        p.drawRoundedRect(tapa, rad, rad)
        t, fm = self.text().strip(), QFontMetricsF(self._letra)
        tw = fm.horizontalAdvance(t)
        x, cy = tapa.center().x() - (21 + 8 + tw) / 2, tapa.center().y()
        if not self.icon().isNull():
            n = self.iconSize()
            pm = self.icon().pixmap(n, self.devicePixelRatioF())
            p.drawPixmap(QRectF(x + (21 - n.width()) / 2, cy - n.height() / 2, n.width(), n.height()), pm, QRectF(pm.rect()))
        p.setFont(self._letra)
        p.setPen(mix(mix(QColor("#B4B8C1"), QColor(T.TEXT), enc), QColor(T.ACCENT_INK), k))
        p.drawText(QPointF(x + 29, cy + (fm.ascent() - fm.descent()) / 2), t)
        if self.property("kbfocus") is True or self.property("kbfocus") == "true":
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(T.TEXT if k > 0.5 else T.ACCENT), 2))
            p.drawRoundedRect(tapa.adjusted(1, 1, -1, -1), rad, rad)


# ------------------------------------------------------------------------------------------------------------------ «Empezar»
class GoButton(RippleButton):
    """«Empezar». Mientras no hay memoria, una tarjeta asoma a la izquierda de la palabra y sube y baja despacio; mientras se lee, una luz lima
    recorre el botón (antes, una rayita suelta fuera del panel); y al estar lista se llena de izquierda a derecha (RippleButton)."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._espera, self._t0 = "", time.monotonic()
        self._reloj = anim.frame_timer(self, 33, self._tic)

    def espera(self, que: str) -> None:
        """«memoria», «leyendo» o «» (lista, o nada que esperar)."""
        if que != self._espera:
            self._espera, self._t0 = que, time.monotonic()
            self._gira()
            self.update()

    def _gira(self) -> None:
        if self._espera and self.isVisible() and T.decorative():
            # la tarjetita va a 6 px por segundo: 15 cuadros le sobran (y puede estar horas esperando); la luz, rápida y breve, a 60
            self._reloj.start(66 if self._espera == "memoria" else 16)
        else:
            self._reloj.stop()

    def _tic(self) -> None:
        w = self.window()
        if self._espera == "leyendo":
            self.update()
        elif w is not None and w.isActiveWindow():      # (esperando y al fondo: quieta; y se repinta solo la tarjetita, no el botón entero)
            x, y = self._sitio()
            self.update(QRectF(x - 2, y - 6, 20, 34).toAlignedRect())

    def _sitio(self) -> tuple[float, float]:
        """Esquina de la tarjetita, a la izquierda de la palabra."""
        c = QRectF(self.rect()).center()
        return c.x() - QFontMetricsF(self.font()).horizontalAdvance(self.text()) / 2 - 34, c.y() - 10

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        self._gira()

    def hideEvent(self, e):  # noqa: N802
        self._reloj.stop()
        super().hideEvent(e)

    def paintEvent(self, e):  # noqa: N802
        super().paintEvent(e)
        if not self._espera or self.isEnabled():
            return
        t = (time.monotonic() - self._t0) if T.decorative() else 0.0
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        if self._espera == "leyendo":
            clip = QPainterPath()
            clip.addRoundedRect(r.adjusted(1, 1, -1, -1), 13, 13)
            p.setClipPath(clip)
            w = r.width() * 0.42
            x = r.left() - w + (r.width() + w) * ((t / 1.35) % 1.0) if T.decorative() else r.center().x() - w / 2
            g = QLinearGradient(x, 0, x + w, 0)
            for s, a in ((0.0, 0), (0.55, 62), (1.0, 0)):
                c = QColor(T.ACCENT)
                c.setAlpha(a)
                g.setColorAt(s, c)
            p.fillRect(QRectF(x, r.top(), w, r.height()), g)
            return
        x, y = self._sitio()
        y += 3.0 * math.sin(t * 2.1)
        c = QColor(T.ACCENT)
        c.setAlphaF(0.55 + 0.25 * math.sin(t * 2.1 + 0.6))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        sd = QPainterPath(QPointF(x + 5, y))
        for q in ((x + 15, y), (x + 15, y + 20), (x, y + 20), (x, y + 5)):
            sd.lineTo(*q)
        sd.closeSubpath()
        p.drawPath(sd)
        p.setBrush(QColor("#2A2E36"))
        for i in range(3):
            p.drawRect(QRectF(x + 5 + i * 3.4, y + 2.4, 1.6, 4.6))


# ------------------------------------------------------------------------------------------------------------------ el tiempo por pasos
class TimeStrip(_Vivo, QWidget):
    """El tiempo de cada paso, a lo ancho de una sola barra: el que más tarda, en lima. Al pasar el ratón, crece y dice cuál es y cuánto.
    Los tramos entran creciendo uno tras otro; si cambia la estimación, se mueven desde donde estaban."""

    ALTO, HUECO = 6.0, 3.0

    def __init__(self, nombres, texto, parent=None):
        super().__init__(parent)
        self.nombres, self._texto = list(nombres), texto          # texto(segundos) → «1 h 05 min»
        n = len(self.nombres)
        self.seg = [0.0] * n
        self._de = [0.0] * n                                       # desde dónde se mueve cada tramo
        self._k, self._t0, self._sobre = 1.0, 0.0, -1
        self._alza = [0.0] * n
        self.setFixedHeight(22)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self._reloj = anim.frame_timer(self, 16, self._tic)

    def set_times(self, seg) -> None:
        seg = [max(0.0, float(x or 0)) for x in seg]
        if seg == self.seg:
            return
        nueva = not any(self.seg)
        self._de, self.seg = ([0.0] * len(seg) if nueva else self._ahora()), seg
        self._t0 = time.monotonic()
        self._escalona = nueva
        if T.reduce_motion() or not self.isVisible():
            self._t0 = 0.0
        else:
            self._reloj.start()
        self.update()

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        if any(self.seg) and not T.reduce_motion():
            self._de, self._t0, self._escalona = [0.0] * len(self.seg), time.monotonic(), True
            self._reloj.start()

    _escalona = False
    DUR, PASO = 0.42, 0.035

    def _ahora(self) -> list[float]:
        """Lo que se ve ahora de cada tramo (0 → su tiempo)."""
        if not self._t0:
            return list(self.seg)
        t = time.monotonic() - self._t0
        return [a + (b - a) * _sale((t - (i * self.PASO if self._escalona else 0)) / self.DUR) for i, (a, b) in enumerate(zip(self._de, self.seg))]

    def _tic(self) -> None:
        quieto = True
        for i in range(len(self.seg)):
            q = 1.0 if i == self._sobre else 0.0
            if abs(self._alza[i] - q) > 0.01:
                self._alza[i] += (q - self._alza[i]) * 0.28
                quieto = False
            else:
                self._alza[i] = q
        if self._t0 and time.monotonic() - self._t0 < self.DUR + self.PASO * len(self.seg) + 0.05:
            quieto = False
        elif self._t0:
            self._t0 = 0.0
        self.update()
        if quieto:
            self._reloj.stop()

    def _tramos(self) -> list[tuple[int, QRectF]]:
        v, total = self._ahora(), sum(self.seg) or 1.0
        van = [i for i, s in enumerate(self.seg) if s > 0]
        libre = self.width() - self.HUECO * max(0, len(van) - 1) - 6.0 * len(van)       # (cada tramo, 6 px como poco: que se vea y se pueda señalar)
        x, out = 0.0, []
        for i in van:
            w = (6.0 + max(0.0, libre) * self.seg[i] / total) * min(1.0, v[i] / self.seg[i] if self.seg[i] else 0.0)
            a = self.ALTO + 6.0 * self._alza[i]
            out.append((i, QRectF(x, self.height() / 2 - a / 2, w, a)))
            x += 6.0 + max(0.0, libre) * self.seg[i] / total + self.HUECO
        return out

    def mouseMoveEvent(self, e):  # noqa: N802
        x = e.position().x()
        i = next((i for i, r in self._tramos() if r.left() - self.HUECO <= x <= r.right() + self.HUECO), -1)
        if i != self._sobre:
            self._sobre = i
            self.setToolTip(f"{i + 1}. {self.nombres[i]}: {self._texto(self.seg[i])}" if i >= 0 else "")
            if T.reduce_motion():
                self._alza = [1.0 if k == i else 0.0 for k in range(len(self.seg))]
                self.update()
            else:
                self._reloj.start()

    def leaveEvent(self, e):  # noqa: N802
        self._sobre = -1
        self._alza = [0.0] * len(self.seg) if T.reduce_motion() else self._alza
        self._reloj.start()
        super().leaveEvent(e)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        top = max(self.seg) if any(self.seg) else 1.0
        for i, r in self._tramos():
            if r.width() < 0.5:
                continue
            c = mix(QColor("#3A404D"), QColor(T.ACCENT), 1.0 if self.seg[i] == top else 0.55 * self._alza[i])
            p.setBrush(c)
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)


# ------------------------------------------------------------------------------------------------------------------ las pestañas de Ajustes
class RailGlide(QWidget):
    """Lo que marca la pestaña elegida: su fondo y una pastilla lima a la izquierda. Al cambiar, el borde de delante sale primero y el de atrás lo
    sigue: se estira y se recoge en vez de saltar. Va detrás de los botones y no recibe clics."""

    DUR = 0.30

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._de, self._a, self._t0 = (0.0, 0.0), (0.0, 0.0), 0.0
        self._reloj = anim.frame_timer(self, 16, self._tic)

    def go(self, y: float, h: float, animado: bool = True) -> None:
        a = (float(y), float(y + h))
        if a == self._a:
            return
        self._de = self._ahora() if self._a != (0.0, 0.0) else a
        self._a = a
        if animado and self.isVisible() and not T.reduce_motion() and self._de != a:
            self._t0 = time.monotonic()
            self._reloj.start()
        else:
            self._t0 = 0.0
        self.update()

    def _ahora(self) -> tuple[float, float]:
        if not self._t0:
            return self._a
        t = (time.monotonic() - self._t0) / (self.DUR * (0.7 if T.motion_level() == "suaves" else 1.0))
        abajo = self._a[0] > self._de[0]
        pri, seg = _sale(t / 0.72), _sale((t - 0.20) / 0.80)                       # el borde que va delante, y el que lo sigue
        ka, kb = (seg, pri) if abajo else (pri, seg)
        return self._de[0] + (self._a[0] - self._de[0]) * ka, self._de[1] + (self._a[1] - self._de[1]) * kb

    def _tic(self) -> None:
        if self._t0 and time.monotonic() - self._t0 > self.DUR + 0.05:
            self._t0 = 0.0
            self._reloj.stop()
        self.update()

    def paintEvent(self, _):  # noqa: N802
        y0, y1 = self._ahora()
        if y1 - y0 < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        r = QRectF(0, y0, self.width(), y1 - y0)
        p.setBrush(QColor(T.SURFACE_HOVER))
        if T.NUEVA:                                # (una pastilla entera, como en la barra de abajo)
            p.drawRoundedRect(r, r.height() / 2 if r.height() < 60 else 20, min(20, r.height() / 2))
            return
        p.drawRoundedRect(r, 10, 10)
        p.setBrush(QColor(T.ACCENT))
        h = max(16.0, r.height() * 0.44)
        p.drawRoundedRect(QRectF(0, r.center().y() - h / 2, 3.5, h), 1.75, 1.75)


# ------------------------------------------------------------------------------------------------------------------ las cifras del final
class Fichas(QWidget):
    """«682 fotos», «4 h 02 min», «362 apartadas»: cada una entra con un pequeño salto, una tras otra, y su número sube contando."""

    ENTRA, CUENTA, PASO, ALTO = 0.5, 0.9, 0.09, 78

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(self.ALTO + 10)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.fichas: list[tuple[str, str, bool]] = []              # (cifra, qué es, ¿la principal?)
        self._t0 = 0.0
        self._reloj = anim.frame_timer(self, 16, self._tic)
        self.hide()

    def pon(self, fichas) -> None:
        """[(«682», «fotos finales», True), («4 h 02 min», «en total», False)…]; [] = nada."""
        self.fichas = [(str(a), str(b), bool(c)) for a, b, c in fichas]
        self._t0 = time.monotonic() if self.fichas and not T.reduce_motion() else 0.0
        if self._t0 and self.isVisible():
            self._reloj.start()
        self.setAccessibleName(", ".join(f"{a} {b}" for a, b, _ in self.fichas))
        self.update()

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        if self.fichas and not T.reduce_motion():
            self._t0 = time.monotonic()
            self._reloj.start()

    def hideEvent(self, e):  # noqa: N802
        self._reloj.stop()
        super().hideEvent(e)

    def _tic(self) -> None:
        if time.monotonic() - self._t0 > self.ENTRA + self.CUENTA + self.PASO * len(self.fichas) + 0.3:
            self._t0 = 0.0
            self._reloj.stop()
        self.update()

    @staticmethod
    def _a_medias(cifra: str, k: float) -> str:
        """«1,044» a medio contar; lo que no es un número entero (un tiempo) se queda como está."""
        limpio = cifra.replace(",", "")
        return f"{int(round(int(limpio) * k)):,}" if limpio.isdigit() and k < 1 else cifra

    def paintEvent(self, _):  # noqa: N802
        if not self.fichas:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fc, fq = font(26, QFont.Weight.Bold, tnum=True), font(12, QFont.Weight.Medium)
        mc, mq = QFontMetricsF(fc), QFontMetricsF(fq)
        anchos = [max(118.0, mc.horizontalAdvance(a) + 44, mq.horizontalAdvance(b) + 36) for a, b, _ in self.fichas]
        x = (self.width() - sum(anchos) - 10 * (len(anchos) - 1)) / 2
        t = time.monotonic() - self._t0 if self._t0 else 99.0
        for i, ((cifra, que, lima), w) in enumerate(zip(self.fichas, anchos)):
            lima = lima and not T.NUEVA                          # (en la nueva, una ficha blanca parece un botón)
            s = t - 0.12 - i * self.PASO
            g = 1.0 if s > 1.2 else 0.0 if s <= 0 else 1 - math.exp(-8 * s) * math.cos(10 * s)                       # un muelle
            if s > 0:
                p.save()
                p.setOpacity(min(1.0, s / 0.2))
                p.translate(x + w / 2, 5 + self.ALTO / 2 + 18 * (1 - g))
                e = 0.86 + 0.14 * g
                p.scale(e, e)
                r = QRectF(-w / 2, -self.ALTO / 2, w, self.ALTO)
                p.setPen(Qt.PenStyle.NoPen if lima or T.NUEVA else QPen(QColor(T.BORDER_HI), 1))
                p.setBrush(QColor(T.ACCENT) if lima else QColor(T.SURFACE if T.NUEVA else T.SURFACE_2))
                p.drawRoundedRect(r, T.R_CARD if T.NUEVA else 16, T.R_CARD if T.NUEVA else 16)
                p.setFont(fc)
                p.setPen(QColor(T.ACCENT_INK if lima else T.TEXT))
                p.drawText(QRectF(r.left(), r.top() + 12, w, 32), int(Qt.AlignmentFlag.AlignCenter), self._a_medias(cifra, _sale(s / self.CUENTA)))
                p.setFont(fq)
                c = QColor(T.ACCENT_INK) if lima else QColor(T.MUTED)
                if lima:
                    c.setAlphaF(0.72)
                p.setPen(c)
                p.drawText(QRectF(r.left(), r.top() + 46, w, 20), int(Qt.AlignmentFlag.AlignCenter), que)
                p.restore()
            x += w + 10


__all__ = ["KeyPill", "GoButton", "TimeStrip", "RailGlide", "Fichas", "Combo"]


COMBO_QSS = f"""
QComboBox::drop-down {{ border: none; background: transparent; width: 28px; }}
QComboBox::down-arrow {{ image: none; width: 0; height: 0; }}
QComboBox QAbstractItemView {{ background: {T.SURFACE}; color: {T.TEXT}; border: 1px solid {T.BORDER_HI}; padding: 4px; outline: none; }}
QComboBox QAbstractItemView::item {{ min-height: 30px; padding: 0 8px; border: none; border-radius: 6px; }}
QComboBox QAbstractItemView::item:hover, QComboBox QAbstractItemView::item:selected {{ background: {T.SURFACE_HOVER}; color: {T.TEXT}; }}
"""
if T.NUEVA:
    COMBO_QSS += f"""
QComboBox QAbstractItemView {{ background: {T.SURFACE_2}; border: none; border-radius: 18px; padding: 7px; }}
QComboBox QAbstractItemView::item {{ min-height: 34px; padding: 0 12px; border-radius: 12px; }}
"""


class Combo(QComboBox):
    """El desplegable. Con las esquinas redondas en la hoja de estilo, Qt pintaba encima la casilla cuadrada de la flecha: las de la derecha salían
    cortadas. La flecha va dibujada aquí, y la rueda del ratón no lo cambia sin querer al pasar por encima bajando por Ajustes."""

    def __init__(self, parent=None, **k):
        super().__init__(parent, **k)
        self.setItemDelegate(QStyledItemDelegate(self))          # (sin él, Qt no hace caso al alto ni al redondeo de cada renglón)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if T.NUEVA:                                              # (la lista, con sus esquinas redondas: la ventana que la lleva es una caja)
            caja = self.view().parentWidget()
            if caja is not None:
                caja.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
                caja.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
                caja.setFrameShape(QFrame.Shape.NoFrame)
                caja.setStyleSheet("QComboBoxPrivateContainer { background: transparent; border: none; }")

    def wheelEvent(self, e):  # noqa: N802
        e.ignore()                                               # (que baje la página)

    def enterEvent(self, e):  # noqa: N802
        super().enterEvent(e)
        self.update()

    def leaveEvent(self, e):  # noqa: N802
        super().leaveEvent(e)
        self.update()

    def paintEvent(self, e):  # noqa: N802
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = T.FAINT if not self.isEnabled() else T.TEXT if self.underMouse() or self.hasFocus() else T.MUTED
        p.setPen(QPen(QColor(col), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        x, y = self.width() - 17.0, self.height() / 2
        p.drawPolyline([QPointF(x - 4.5, y - 2.2), QPointF(x, y + 2.3), QPointF(x + 4.5, y - 2.2)])


class VentanaAjustes(QWidget):
    """(1-ene-2027, «buscar actualización o Chequeo se cierra y me lleva a inicio») La ventana de Ajustes. Era de las emergentes (Popup) y eso traía dos
    cosas: se cerraba en cuanto otro programa pasaba delante (Retouch4me Arams e Imagen, al preguntarles su versión), y Windows le ponía una sombra de
    rectángulo que asomaba por las esquinas redondas. Ahora es una ventana normal, encima de la de RawFlow y pegada a ella: se queda hasta que la
    cierren la ✕, Esc o un clic en lo de detrás. `recoloca()`: la ventana de RawFlow se movió o cambió de tamaño."""

    def __init__(self, mw: QWidget, recoloca):
        super().__init__(mw, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        self.mw, self.recoloca, self._mira = mw, recoloca, None
        self.setWindowTitle("Ajustes de RawFlow")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def setVisible(self, on: bool):  # noqa: N802
        suyo = not on and self.isVisible() and QApplication.activeWindow() is self
        super().setVisible(on)
        if suyo:                                                     # al cerrarse, el teclado vuelve a RawFlow (sin quitárselo a otro programa)
            self.mw.activateWindow()

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        h = self.mw.windowHandle()
        if h is not None and h is not self._mira:
            self._mira = h
            h.installEventFilter(self)

    def hideEvent(self, e):  # noqa: N802
        super().hideEvent(e)
        if self._mira is not None:
            self._mira.removeEventFilter(self)
            self._mira = None

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() == Qt.Key.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(e)

    def eventFilter(self, obj, ev):  # noqa: N802
        t = ev.type()
        if obj is not self._mira or not self.isVisible():
            return False
        if t in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick, QEvent.Type.TouchBegin):
            en = self.mw.childAt(ev.position().toPoint()) if t != QEvent.Type.TouchBegin else None
            wb = getattr(self.mw, "winbtns", None)
            if en is not None and wb is not None and (en is wb or wb.isAncestorOf(en)):
                return False                                     # (— ▢ ✕: hacen lo suyo; al volver, Ajustes sigue donde estaba)
            self.hide()
            return True
        if t in (QEvent.Type.Move, QEvent.Type.Resize):
            QTimer.singleShot(0, self, self._sigue)
        elif t == QEvent.Type.FocusIn:
            QTimer.singleShot(0, self, self._delante)
        return False

    def _sigue(self) -> None:
        if self.isVisible() and not self.mw.isMinimized():
            self.recoloca()

    def _delante(self) -> None:
        """Se vuelve a RawFlow (de otro programa, o de una pregunta que se contestó): el teclado, a Ajustes y no a lo de detrás."""
        if self.isVisible() and QApplication.activeWindow() is self.mw and QApplication.activeModalWidget() is None:
            self.raise_()
            self.activateWindow()
