"""La cola nocturna en la pantalla de inicio (21-dic-2026): bajo «Empezar», los eventos que esperan su turno, con
cuántas fotos traen, de dónde salen y cuánto tardarán; cada uno se quita con su ✕ (no borra nada) y «Vaciar» los
quita todos. La lógica está en rawflow/nucleo/cola.py; la ventana (app.py) la llena con set_jobs()."""
from __future__ import annotations


from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from rawflow import anim, cola
from rawflow import theme as T
from rawflow.ui.dibujos import Dibujo
from rawflow.widgets import ElidedLabel, font, set_button_icon

QSS = f"""
QFrame#queuePanel {{ background: {T.SURFACE}; border: 1px solid {T.BORDER}; border-radius: 14px; }}
QFrame#queuePanel QLabel {{ background: transparent; }}
QLabel#queueTitle {{ color: {T.ACCENT}; font-size: 11px; font-weight: 700; letter-spacing: 1px; }}
QLabel#queueHead {{ color: {T.MUTED}; font-size: 12px; font-weight: 600; }}
QFrame#queuePanel QLabel#queueNum {{ color: {T.ACCENT_INK}; background: {T.ACCENT}; border-radius: 10px;
                                    font-size: 11px; font-weight: 700; }}
QLabel#queueName {{ color: {T.TEXT}; font-size: 14px; font-weight: 600; }}
QLabel#queueSub {{ color: {T.MUTED}; font-size: 12px; }}
QPushButton#queueX {{ background: transparent; border: none; border-radius: 8px; }}
QPushButton#queueX:hover {{ background: rgba(255,255,255,0.07); }}
QPushButton#queueClear {{ background: transparent; border: none; color: {T.MUTED}; font-size: 12px; font-weight: 600;
                         padding: 2px 6px; }}
QPushButton#queueClear:hover {{ color: {T.TEXT}; }}
"""


class QueuePanel(QFrame):
    """La lista de la cola. remove(i): quitar el i-ésimo; clear(): vaciarla."""
    remove = Signal(int)
    clear = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("queuePanel")
        self.setStyleSheet(QSS)
        self.setMaximumWidth(620)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 12, 12)
        lay.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.icon = Dibujo("luna", 24, caja=False)        # (25-dic-2026) se mece al llegar un evento y al pasar el ratón
        top.addWidget(self.icon)
        self.title = QLabel("COLA NOCTURNA", objectName="queueTitle")
        top.addWidget(self.title)
        top.addStretch(1)
        self.clear_btn = QPushButton("Vaciar", objectName="queueClear")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.setToolTip("Quitar todos los eventos de la cola (no se borra nada: las fotos siguen donde están)")
        self.clear_btn.clicked.connect(self.clear.emit)
        top.addWidget(self.clear_btn)
        lay.addLayout(top)
        # (el total en su propia línea: junto al título se cortaba en «termin…»)
        self.head = ElidedLabel("", mode=Qt.TextElideMode.ElideRight)
        self.head.setObjectName("queueHead")
        self.head.setFont(font(12, QFont.Weight.DemiBold, tnum=True))
        self.head.setContentsMargins(26, 0, 0, 2)
        lay.addWidget(self.head)
        self.rows_box = QVBoxLayout()
        self.rows_box.setSpacing(2)
        lay.addLayout(self.rows_box)
        self.foot = QLabel("", objectName="queueSub")
        self.foot.setWordWrap(True)
        lay.addWidget(self.foot)
        self._rows: list[QWidget] = []
        self.hide()

    def set_jobs(self, jobs: list[cola.Trabajo], running: bool = False, extra: str = "") -> None:
        """Enseña los eventos que esperan. `running`: la cola va (sin ✕ ni «Vaciar»: el que está en marcha se para
        con Cancelar). `extra`: una línea abajo («En pausa: …»)."""
        nuevo = 0 < len(self._rows) < len(jobs) and self.isVisible()      # se acaba de añadir otro: entra creciendo
        for w in self._rows:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self._rows = []
        self.head.setText(cola.cabecera(jobs))
        self.clear_btn.setVisible(bool(jobs) and not running)
        for i, j in enumerate(jobs):
            self._rows.append(self._row(i, j, running))
            self.rows_box.addWidget(self._rows[-1])
        self.foot.setText(extra)
        self.foot.setVisible(bool(extra) and bool(jobs))
        self.setVisible(bool(jobs))
        if nuevo:
            anim.slide_in(self._rows[-1])
        if jobs:
            self.icon.vueltas.toca()

    def enterEvent(self, e):  # noqa: N802
        self.icon.vueltas.mira(True)
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        self.icon.vueltas.mira(False)
        super().leaveEvent(e)

    def _row(self, i: int, j: cola.Trabajo, running: bool) -> QWidget:
        w = QWidget()
        r = QHBoxLayout(w)
        r.setContentsMargins(0, 4, 0, 4)
        r.setSpacing(10)
        num = QLabel(str(i + 1), objectName="queueNum")
        num.setFixedSize(20, 20)
        num.setAlignment(Qt.AlignmentFlag.AlignCenter)
        r.addWidget(num, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(0)
        name = ElidedLabel(j.nombre, mode=Qt.TextElideMode.ElideMiddle)
        name.setObjectName("queueName")
        col.addWidget(name)
        bits = [f"{j.n:,} fotos" if j.n else (f"sigue desde el paso {j.start + 1}" if j.start else "")]
        if j.origen:
            bits.append(j.origen)
        if j.est_s >= 60:
            bits.append(f"≈ {cola.dur(j.est_s)}")
        sub = ElidedLabel("  ·  ".join(b for b in bits if b), mode=Qt.TextElideMode.ElideRight)
        sub.setObjectName("queueSub")
        sub.setFont(font(12, tnum=True))
        col.addWidget(sub)
        r.addLayout(col, 1)
        if not running:
            x = QPushButton("", objectName="queueX")
            x.setFixedSize(28, 28)
            x.setCursor(Qt.CursorShape.PointingHandCursor)
            set_button_icon(x, "ph.x", T.MUTED, 14)
            x.setToolTip("Quitar de la cola (no se borra nada)")
            x.setAccessibleName(f"Quitar «{j.nombre}» de la cola")
            x.clicked.connect(lambda _=False, k=i: self.remove.emit(k))
            r.addWidget(x, 0, Qt.AlignmentFlag.AlignVCenter)
        return w
