"""La pieza negra de las tres ventanas que solo hay en el Mac (IA local, Permisos y Máquina virtual), como los avisos de la interfaz nueva.
(1-ene-2027) Vistas en las fotos del Mac de GitHub: eran las últimas con la barra del sistema, el título en mayúsculas y un párrafo antes de poder hacer nada."""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from rawflow import anim
from rawflow import dibujos as dib
from rawflow import theme as T
from rawflow.ux_dialogos import _CARD_QSS, _pieza, _SinHoja
from rawflow.widgets import font

_QSS = f"""
#rfCard QLineEdit {{ background: {T.SURFACE_2}; border: 1px solid transparent; border-radius: 16px; padding: 10px 14px; color: {T.TEXT}; font-size: 15px; }}
#rfCard QLineEdit:focus {{ border-color: {T.MUTED}; }}
#rfCifra {{ color: {T.TEXT}; font-size: 26px; font-weight: 500; }}
#rfNota {{ color: {T.MUTED}; font-size: 14px; }}
#rfAviso {{ color: {T.WARN}; font-size: 14px; }}
#rfFila {{ background: {T.SURFACE}; border-radius: 18px; }}
#rfFila QLabel#rfQue {{ color: {T.TEXT}; font-size: 15px; font-weight: 500; }}
#rfFila QLabel#rfPara {{ color: {T.MUTED}; font-size: 13px; }}
#rfFila QPushButton {{ min-height: 32px; max-height: 32px; border-radius: 16px; padding: 0 16px; font-size: 13px; }}
"""


class Pieza(_SinHoja):
    """Sin barra del sistema; se arrastra por cualquier sitio. Arriba, su dibujo, su nombre y una cifra; en medio `cuerpo`; abajo, los botones."""

    def __init__(self, titulo: str, dibujo: str, parent=None, ancho: int = 560):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(titulo)
        fuera = QVBoxLayout(self)
        fuera.setContentsMargins(14, 14, 14, 14)
        self.tarjeta = QFrame(objectName="rfCard")
        self.tarjeta.setStyleSheet(_CARD_QSS + (T.fino(_QSS) if T.NUEVA else _QSS))
        self.tarjeta.setMinimumWidth(ancho)
        fuera.addWidget(self.tarjeta)
        _pieza(self, fuera, self.tarjeta)
        lay = self.lay = QVBoxLayout(self.tarjeta)
        lay.setContentsMargins(32, 28, 32, 26)
        lay.setSpacing(16)
        cabeza = QHBoxLayout()
        cabeza.setSpacing(12)
        self.dibujo = dib.Dibujo(dibujo, 32, caja=False, color=T.TEXT)
        cabeza.addWidget(self.dibujo)
        cabeza.addWidget(QLabel(titulo, objectName="rfTitle"))
        cabeza.addStretch(1)
        self.cifra = QLabel("", objectName="rfCifra")
        cabeza.addWidget(self.cifra)
        lay.addLayout(cabeza)
        self.cuerpo = QVBoxLayout()
        self.cuerpo.setSpacing(10)
        lay.addLayout(self.cuerpo, 1)
        self.pie = QHBoxLayout()
        self.pie.setSpacing(10)
        lay.addSpacing(2)
        lay.addLayout(self.pie)

    def boton(self, texto: str, al, nombre: str = "") -> QPushButton:
        b = QPushButton(texto, objectName=nombre)
        b.setFixedHeight(40)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(lambda: al())
        self.pie.addWidget(b)
        return b

    def nota(self, texto: str, nombre: str = "rfNota") -> QLabel:
        q = QLabel(texto, objectName=nombre)
        q.setWordWrap(True)
        self.cuerpo.addWidget(q)
        return q

    @staticmethod
    def dice(q: QLabel, texto: str, aviso: bool = False) -> None:
        """Cambia una nota y su color. Vacía, no ocupa."""
        q.setText(texto)
        q.setVisible(bool(texto))
        q.setObjectName("rfAviso" if aviso else "rfNota")
        q.style().unpolish(q)
        q.style().polish(q)

    def encaja(self) -> None:
        """Lo que mide, con lo que lleva ahora."""
        for w in self.findChildren(QWidget):
            w.ensurePolished()
        self.tarjeta.layout().activate()
        self.layout().activate()
        ancho = max(self.sizeHint().width(), self.minimumSizeHint().width())
        alto = self.layout().totalHeightForWidth(ancho) if self.layout().hasHeightForWidth() else self.sizeHint().height()
        self.resize(ancho, alto)

    def centra(self) -> None:
        p = self.parentWidget()
        g = p.window().frameGeometry() if p is not None and p.isVisible() else self.screen().availableGeometry()
        s = self.screen().availableGeometry()
        x = min(max(s.left(), g.center().x() - self.width() // 2), max(s.left(), s.right() - self.width()))
        y = min(max(s.top(), g.center().y() - self.height() // 2), max(s.top(), s.bottom() - self.height()))
        self.move(QPoint(x, y))

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        self.encaja()
        self.centra()
        anim.fade_in_window(self, 200)
        self.dibujo.vueltas.toca(2)

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.windowHandle() is not None:
            self.windowHandle().startSystemMove()
        super().mousePressEvent(e)


class Partes(QWidget):
    """De qué está hecho algo y cómo va cada parte: un aro que se cierra y, al acabar, su ✓ (como en el instalador)."""
    ALTO, HUECO = 40, 8

    def __init__(self, parent=None):
        super().__init__(parent)
        self.partes: dict[str, list[float]] = {}           # {nombre: [lo que lleva (0 a 1), lo que se ve, cuándo acabó]}
        self.letra = font(13)
        self.reloj = QTimer(self, interval=16, timeout=self._tic)
        self.setFixedHeight(self.ALTO)

    def pon(self, partes: dict[str, float], al_momento: bool = False) -> None:
        for n in [n for n in self.partes if n not in partes]:
            del self.partes[n]
        for n, v in partes.items():
            q = self.partes.setdefault(n, [v, v, -9.0])
            if al_momento:
                q[:] = [v, v, -9.0]
            elif v >= 1 > q[0]:
                q[2] = time.monotonic()
            q[0] = v
        self.setMinimumWidth(int(sum(self._an(n) + self.HUECO for n in self.partes)) + 2)
        if self.isVisible() and not T.reduce_motion():
            self.reloj.start()
        else:
            self._quieta()
        self.update()

    def _an(self, n: str) -> float:
        return 58 + QFontMetricsF(self.letra).horizontalAdvance(n)

    def _quieta(self) -> None:
        for q in self.partes.values():
            q[1] = q[0]

    def _tic(self) -> None:
        mueve = False
        for q in self.partes.values():
            q[1] += (q[0] - q[1]) * .12
            if abs(q[0] - q[1]) < .002:
                q[1] = q[0]
            mueve = mueve or q[1] != q[0] or time.monotonic() - q[2] < 1.2
        if not mueve:
            self.reloj.stop()
        self.update()

    def hideEvent(self, e):  # noqa: N802
        self.reloj.stop()
        self._quieta()
        super().hideEvent(e)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(self.letra)
        x, ahora = 0.0, time.monotonic()
        for n, (va, ve, t) in self.partes.items():
            an, h, hecha = self._an(n), ahora - t, va >= 1 and ve > .97
            salta = 0.0 if T.reduce_motion() or h > 1.2 else .14 * math.exp(-5 * h) * math.cos(13 * h)
            p.save()
            p.translate(x + an / 2, self.ALTO / 2)
            p.scale(1 + salta, 1 + salta)
            p.translate(-an / 2, 0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(T.SURFACE_2 if va > 0 else T.SURFACE))
            p.drawRoundedRect(QRectF(0, -19, an, 38), 19, 19)
            o, c = QPointF(21, 0), QColor(T.TEXT)
            if hecha:
                p.setBrush(c)
                p.drawEllipse(o, 8.5, 8.5)
                p.setPen(QPen(QColor(T.ACCENT_INK), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.drawPolyline([QPointF(17.2, .3), QPointF(20, 3), QPointF(25, -2.9)])
            else:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(T.FAINT), 2.6))
                p.drawEllipse(o, 7.2, 7.2)
                if ve > .004:
                    p.setPen(QPen(c, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    p.drawArc(QRectF(13.8, -7.2, 14.4, 14.4), 90 * 16, -round(360 * 16 * ve))
            p.setPen(QColor(T.TEXT if va > 0 else T.MUTED))
            p.drawText(QRectF(38, -19, an - 38, 38), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, n)
            p.restore()
            x += an + self.HUECO


class Luz(QWidget):
    """El estado de una fila: un aro que late mientras se mira, el ✓ que se dibuja al concederse, un punto ámbar si falta, o una raya si aún no toca."""
    LADO = 26

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.LADO, self.LADO)
        self.estado, self.t = "", time.monotonic()
        self.reloj = QTimer(self, interval=16, timeout=self._tic)

    def pon(self, estado: str) -> None:
        """«» mirando · «si» · «falta» · «luego»."""
        if estado != self.estado:
            self.estado, self.t = estado, time.monotonic()
        if self.isVisible() and not T.reduce_motion():
            self.reloj.start()
        self.update()

    def _tic(self) -> None:
        if self.estado and time.monotonic() - self.t > .7:
            self.reloj.stop()
        self.update()

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        if not T.reduce_motion():
            self.reloj.start()

    def hideEvent(self, e):  # noqa: N802
        self.reloj.stop()
        super().hideEvent(e)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        o, h = QPointF(self.LADO / 2, self.LADO / 2), time.monotonic() - self.t
        k = 1.0 if T.reduce_motion() else min(1.0, h / .32)
        k = 1 - (1 - k) ** 3
        if self.estado == "si":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(T.TEXT))
            p.drawEllipse(o, 9.5 * k, 9.5 * k)
            if k > .5:
                p.setPen(QPen(QColor(T.ACCENT_INK), 2.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.drawPolyline([o + QPointF(-4.2, .3), o + QPointF(-1.1, 3.4), o + QPointF(4.4, -3.2)])
        elif self.estado == "falta":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(T.WARN))
            p.drawEllipse(o, 5 * k, 5 * k)
        elif self.estado == "luego":
            p.setPen(QPen(QColor(T.FAINT), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(o + QPointF(-4.5 * k, 0), o + QPointF(4.5 * k, 0))
        else:
            c = QColor(T.MUTED)
            c.setAlphaF(.35 if T.reduce_motion() else .22 + .3 * (.5 + .5 * math.sin(h * 5)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(c, 2.2))
            p.drawEllipse(o, 7.5, 7.5)
