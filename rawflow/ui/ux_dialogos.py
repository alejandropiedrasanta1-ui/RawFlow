"""(4.81, las 100 mejoras de interfaz) Ventanas propias con el aspecto de RawFlow:

- ask / tell: preguntas y avisos en una tarjeta oscura (título, qué pasó, qué hacer y sus botones) en vez de la
  ventana gris del sistema (51).
- TourDialog: la primera vez, un recorrido de 3 pantallas (90).
- LogDialog: el registro con colores, filtros (todo, avisos, errores) y búsqueda (60).
- HistoryDialog: los últimos eventos con su duración y sus fotos (49).
- BeforeAfterDialog: antes (el DNG) y después (la foto final), con un deslizador (44).
- ResultStrip: al terminar, las fotos finales en mosaico y la grande pasando sola 10 s (41, 42).
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPen, QPixmap, QTextCharFormat, \
    QTextCursor
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QSizePolicy, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QPushButton, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

from rawflow import anim
from rawflow import dibujos as dib
from rawflow.piezas import _Vivo
from rawflow import theme as T

_CARD_QSS = f"""
#rfCard {{ background: {T.SURFACE}; border: 1px solid {T.BORDER_HI}; border-radius: {T.R_CARD + 4}px; }}
#rfCard QLabel {{ background: transparent; }}
#rfTitle {{ color: {T.TEXT}; font-size: {T.FS['lg'] + 1}px; font-weight: 700; }}
#rfText {{ color: {T.MUTED}; font-size: {T.FS['base'] + 1}px; }}
"""
if T.NUEVA:                # (26-dic-2026) la misma pieza negra
    _CARD_QSS += f"""
#rfCard {{ background: {T.BG}; border: none; border-radius: 34px; }}
#rfTitle {{ font-size: 21px; font-weight: 500; }}
#rfText {{ font-size: 15px; }}
#rfCard QPushButton {{ background: {T.SURFACE_2}; border: none; border-radius: 20px; min-height: 40px; max-height: 40px;
    padding: 0 22px; font-size: 15px; font-weight: 500; }}
#rfCard QPushButton#primary {{ background: {T.ACCENT}; color: {T.ACCENT_INK}; }}
#rfCard QPushButton#primary:hover {{ background: #E8E8EC; }}
#rfCard QPushButton#ghost {{ background: transparent; color: {T.MUTED}; }}
#rfCard QPushButton#ghost:hover {{ color: {T.TEXT}; }}
"""
    _CARD_QSS = T.fino(_CARD_QSS)


def _pieza(d: QDialog, outer, card) -> None:
    """La tarjeta, con sombra blanda y sitio para ella (la ventana de detrás es clara)."""
    if not T.NUEVA:
        return
    from PySide6.QtWidgets import QGraphicsDropShadowEffect
    outer.setContentsMargins(46, 34, 46, 62)
    s = QGraphicsDropShadowEffect(card)
    s.setBlurRadius(64)
    s.setOffset(0, 22)
    s.setColor(QColor(20, 20, 30, 120))
    card.setGraphicsEffect(s)


def _vela(d: QDialog, on: bool) -> None:
    """Con la interfaz nueva, lo de detrás se aclara mientras hay que contestar."""
    p = d.parentWidget()
    isla = getattr(p.window(), "isla", None) if p is not None else None
    if isla is not None and d.isModal():
        isla.vela(on)


_KIND = {"question": ("pregunta", T.ACCENT), "info": ("informa", T.TEXT), "ok": ("bien", T.OK),
         "warn": ("problemas", T.WARN), "error": ("problemas", T.DANGER)}      # (25-dic-2026: dibujos, que se mueven al salir)


def _icon_label(name: str, color: str, size: int = 26) -> QLabel:
    lb = QLabel()
    try:
        from rawflow.ui.iconos import qta
        lb.setPixmap(qta.icon(name, color=color).pixmap(size, size))
    except Exception:  # noqa: BLE001
        pass
    lb.setFixedSize(size + 4, size + 4)
    return lb


class _SinHoja(QDialog):
    """(28-dic-2026, visto en un Mac) open() la vuelve una «hoja» de macOS, que pone su propio fondo blanco detrás de la tarjeta: allí, una ventana normal."""

    def open(self) -> None:
        if sys.platform != "darwin":
            super().open()
            return
        self.setModal(True)
        self.show()


class CardDialog(_SinHoja):
    """Tarjeta modal: icono, título, texto y botones. Enter = el botón principal, Esc = el otro."""

    def __init__(self, parent, title: str, text: str, kind: str = "info", yes: str = "Aceptar",
                 no: str | None = None, detail: str = "", extra: str | None = None):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        self.setWindowTitle(title or "RawFlow")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        card = QFrame(objectName="rfCard")
        card.setStyleSheet(_CARD_QSS)
        outer.addWidget(card)
        _pieza(self, outer, card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(*((32, 28, 32, 26) if T.NUEVA else (26, 22, 26, 20)))
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(12)
        ic, col = _KIND.get(kind, _KIND["info"])
        self.dibujo = dib.Dibujo(ic, 32, caja=False, color=col)
        head.addWidget(self.dibujo, 0, Qt.AlignmentFlag.AlignTop)
        tl = QLabel(title, objectName="rfTitle")
        tl.setWordWrap(True)
        head.addWidget(tl, 1)
        lay.addLayout(head)
        body = self.body = QLabel(text, objectName="rfText")
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setMinimumWidth(380)
        body.setMaximumWidth(560)
        if T.NUEVA:                                    # (1-ene-2027) el texto, al ras de su título y no del icono
            body.setContentsMargins(44, 0, 0, 0)
            body.setMinimumWidth(424)
            body.setMaximumWidth(604)
        lay.addWidget(body)
        if detail:
            d = QLabel(detail)
            d.setWordWrap(True)
            if T.NUEVA:
                d.setContentsMargins(44, 0, 0, 0)
            d.setStyleSheet(f"color:{T.FAINT}; font-size:{T.FS['sm']}px;")
            lay.addWidget(d)
        lay.addSpacing(8)
        row = QHBoxLayout()
        row.addStretch(1)
        self.no_btn = None
        if no:
            self.no_btn = QPushButton(no)
            self.no_btn.setMinimumHeight(38)
            self.no_btn.clicked.connect(self.reject)
            row.addWidget(self.no_btn)
        self.extra_btn = None
        if extra:                                   # un tercer botón: exec() devuelve 2
            self.extra_btn = QPushButton(extra)
            self.extra_btn.setMinimumHeight(38)
            self.extra_btn.clicked.connect(lambda: self.done(2))
            row.addWidget(self.extra_btn)
        self.yes_btn = QPushButton(yes, objectName="primary" if kind in ("question", "ok", "info") else "")
        if kind in ("warn", "error"):
            self.yes_btn.setObjectName("primary")
        self.yes_btn.setStyleSheet("" if T.NUEVA else "padding:9px 22px; font-size:14px;")
        self.yes_btn.setMinimumHeight(38)
        if T.NUEVA:
            for b in (self.no_btn, self.extra_btn, self.yes_btn):
                if b is not None:
                    b.setFixedHeight(40)
        self.yes_btn.setDefault(True)
        self.yes_btn.clicked.connect(self.accept)
        row.addWidget(self.yes_btn)
        lay.addLayout(row)
        self.yes_btn.setFocus()

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        p = self.parentWidget()
        if p is not None and p.isVisible():
            g = p.window().frameGeometry()
            self.adjustSize()                          # (no pasa de 2/3 de la pantalla: con un texto largo, lo de abajo se cortaba)
            hace = self.layout().totalHeightForWidth(self.width()) if self.layout().hasHeightForWidth() else 0
            if hace > self.height():
                self.resize(self.width(), min(hace, self.screen().availableGeometry().height() - 20))
            self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)
        anim.fade_in_window(self, 200)
        if T.NUEVA:
            _vela(self, True)
            if T.decorative():                     # sube a su sitio con la curva de la pieza
                from PySide6.QtCore import QPropertyAnimation
                a = self._sube = QPropertyAnimation(self, b"pos", self)
                a.setDuration(520)
                a.setStartValue(self.pos() + QPoint(0, 34))
                a.setEndValue(self.pos())
                c = QEasingCurve(QEasingCurve.Type.BezierSpline)
                c.addCubicBezierSegment(QPointF(.2, .9), QPointF(.24, 1), QPointF(1, 1))
                a.setEasingCurve(c)
                a.start()
        self.dibujo.vueltas.toca(2)

    def hideEvent(self, e):  # noqa: N802
        if T.NUEVA:
            _vela(self, False)
        super().hideEvent(e)


def ask(parent, title: str, text: str, yes: str = "Sí", no: str = "No", kind: str = "question",
        detail: str = "", extra: tuple | None = None) -> bool:
    """(51) Pregunta con la tarjeta de RawFlow. True = el botón principal. `extra`: (rótulo, lo que hace) de un tercer botón."""
    r = CardDialog(parent, title, text, kind, yes, no, detail, extra[0] if extra else None).exec()
    if extra and r == 2:
        extra[1]()
    return r == QDialog.DialogCode.Accepted


def choose(parent, title: str, text: str, yes: str, extra: str, no: str = "Cerrar", kind: str = "question",
           detail: str = "") -> str:
    """Tres botones: "yes", "extra" o "no"."""
    r = CardDialog(parent, title, text, kind, yes, no, detail, extra).exec()
    return "yes" if r == 1 else "extra" if r == 2 else "no"


def tell(parent, title: str, text: str, kind: str = "info", button: str = "Entendido", detail: str = "", wait: bool = True):
    """(51) Aviso con la tarjeta de RawFlow: qué pasó y qué hacer. (23-dic-2026) wait=False: se queda ahí sin parar nada (la
    devuelve): de noche, lo que venía detrás esperaba a que alguien la cerrara."""
    d = CardDialog(parent, title, text, kind, button, None, detail)
    if wait:
        d.exec()
        return None
    d.setModal(False)
    d.show()
    return d


# ------------------------------------------------------------------ recorrido de la primera vez (mejora 90)
class TourDialog(_SinHoja):
    """Cómo se usa, en tres escenas (25-dic-2026: antes, tres iconos quietos con su párrafo)."""
    PAGES = [(dib.escena_memoria, "Conecta la memoria", "O arrastra una carpeta de fotos"),
             (dib.escena_pasos, "Elige los pasos", "En ⚙. Se recuerdan para el próximo evento"),
             (dib.escena_dibujo("solo", 92), "Pulsa Empezar", "La pantalla dice cuánto falta y suena al terminar")]

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        self.i = 0
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        card = QFrame(objectName="rfCard")
        card.setStyleSheet(_CARD_QSS)
        card.setFixedWidth(540)
        outer.addWidget(card)
        _pieza(self, outer, card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(6)
        self.escena = dib.Escenario([x[0] for x in self.PAGES])
        lay.addWidget(self.escena)
        self.title = QLabel(objectName="rfTitle")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.title)
        self.text = QLabel(objectName="rfText")
        self.text.setWordWrap(True)
        self.text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.text)
        lay.addSpacing(14)
        row = QHBoxLayout()
        self.skip = QPushButton("Saltar", objectName="ghost")
        self.skip.setFixedWidth(116)
        self.skip.clicked.connect(self.reject)
        row.addWidget(self.skip)
        row.addStretch(1)
        self.dots = dib.Puntos(len(self.PAGES))
        row.addWidget(self.dots, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)
        self.next = QPushButton("Siguiente", objectName="primary")
        self.next.setStyleSheet("padding:0;" if T.NUEVA else "padding:9px 0; font-size:14px;")
        self.next.setFixedWidth(116)
        self.next.clicked.connect(self._next)
        row.addWidget(self.next)
        lay.addLayout(row)
        self._show_page()

    def _show_page(self):
        _, title, text = self.PAGES[self.i]
        self.escena.ve(self.i)
        self.title.setText(title)
        self.text.setText(text)
        self.dots.ve(self.i)
        self.next.setText("Empezar" if self.i == len(self.PAGES) - 1 else "Siguiente")
        anim.fade_in(self.title, 260)
        anim.fade_in(self.text, 320)

    def _next(self):
        if self.i >= len(self.PAGES) - 1:
            self.accept()
            return
        self.i += 1
        self._show_page()

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        p = self.parentWidget()
        if p is not None and p.isVisible():
            g = p.window().frameGeometry()
            self.adjustSize()
            self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)
        anim.fade_in_window(self, 220)


# ------------------------------------------------------------------ registro con colores y filtros (mejora 60)
def line_tone(ln: str) -> str:
    """El color de una línea del registro: error, warn, ok, head o normal."""
    low = ln.lower()
    if "✗" in ln or "error" in low or "falló" in low or "fallo" in low or "traceback" in low:
        return "error"
    if "⚠" in ln or "aviso" in low:
        return "warn"
    if "✓" in ln or "terminado" in low:
        return "ok"
    if "===" in ln:
        return "head"
    return "normal"


class LogDialog(QDialog):
    COLORS = {"error": T.DANGER, "warn": T.WARN, "ok": T.OK, "head": T.ACCENT, "normal": T.MUTED}

    def __init__(self, parent, log_path: Path, max_lines: int = 4000):
        super().__init__(parent)
        self.setWindowTitle("Registro de RawFlow")
        self.resize(980, 640)
        self.setStyleSheet(f"QDialog {{ background:{T.BG}; }}")
        self.lines: list[str] = []
        try:
            data = Path(log_path).read_text(encoding="utf-8", errors="replace").splitlines()
            self.lines = data[-max_lines:]
        except OSError:
            pass
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.filters = {}
        for key, name in (("all", "Todo"), ("warn", "Avisos"), ("error", "Errores")):
            b = QPushButton(name, objectName="chipButton")
            b.setCheckable(True)
            b.setFixedHeight(T.CHIP_H)
            b.clicked.connect(lambda _=False, k=key: self._set_filter(k))
            top.addWidget(b)
            self.filters[key] = b
        top.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(280)
        self.search.textChanged.connect(lambda _: self._render())
        top.addWidget(self.search)
        lay.addLayout(top)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        mono = QFont()
        mono.setFamilies(T.MONO_FAMILIES)
        mono.setPointSizeF(9.5)
        self.view.setFont(mono)
        self.view.setStyleSheet(f"QPlainTextEdit {{ background:{T.SURFACE}; border:{'none' if T.NUEVA else f'1px solid {T.BORDER}'}; "
                                f"border-radius:{T.R_CARD}px; padding:{14 if T.NUEVA else 8}px; }}")
        lay.addWidget(self.view, 1)
        self.count = QLabel()
        self.count.setStyleSheet(f"color:{T.FAINT}; font-size:{T.FS['sm']}px;")
        lay.addWidget(self.count)
        self.mode = "all"
        self._set_filter("all")

    def _set_filter(self, key: str):
        self.mode = key
        for k, b in self.filters.items():
            b.setChecked(k == key)
        self._render()

    def visible_lines(self) -> list[str]:
        q = self.search.text().strip().lower()
        out = []
        for ln in self.lines:
            tone = line_tone(ln)
            if self.mode == "warn" and tone not in ("warn", "error"):
                continue
            if self.mode == "error" and tone != "error":
                continue
            if q and q not in ln.lower():
                continue
            out.append(ln)
        return out

    def _render(self):
        lines = self.visible_lines()
        self.view.clear()
        cur = self.view.textCursor()
        fmt = QTextCharFormat()
        for ln in lines:
            fmt.setForeground(QColor(self.COLORS[line_tone(ln)]))
            cur.insertText(ln + "\n", fmt)
        self.view.moveCursor(QTextCursor.MoveOperation.End)
        self.count.setText(f"{len(lines):,} de {len(self.lines):,} líneas")


# ------------------------------------------------------------------ historial (mejora 49)
def _dur(sec) -> str:
    try:
        s = int(sec)
    except (TypeError, ValueError):
        return "—"
    h, m = divmod(s // 60, 60)
    return f"{h} h {m:02d} min" if h else f"{m} min"


_DIAS, _MESES = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom"), ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def history_when(fecha: str) -> str:
    """«2026-12-23T20:28» → «mié 23 dic · 8:28 PM» (el año, solo si no es este)."""
    import datetime as dt
    try:
        d = dt.datetime.fromisoformat(str(fecha))
    except ValueError:
        return str(fecha)[:16].replace("T", " ")
    ano = f" {d.year}" if d.year != dt.date.today().year else ""
    return f"{_DIAS[d.weekday()]} {d.day} {_MESES[d.month - 1]}{ano} · {d.hour % 12 or 12}:{d.minute:02d} {'AM' if d.hour < 12 else 'PM'}"


def history_totals(items: list) -> tuple[int, int, float]:
    """(eventos terminados, fotos entregadas, segundos de trabajo). El mismo evento hecho dos veces cuenta una; lo añadido después (fotos
    rescatadas), suma."""
    enteras, sueltas, seg = {}, {}, 0.0
    for it in items:
        try:
            seg += float(it.get("segundos") or 0)
            if not it.get("ok"):
                continue
            k, n = str(it.get("carpeta") or it.get("nombre") or "").lower(), int(it.get("fotos") or 0)
        except (TypeError, ValueError, AttributeError):
            continue
        enteras.setdefault(k, 0)
        if it.get("parcial"):
            sueltas[k] = sueltas.get(k, 0) + n
        else:
            enteras[k] = max(enteras[k], n)
    return len(enteras), sum(enteras.values()) + sum(sueltas.values()), seg


class _EventRow(QStyledItemDelegate):
    """Un evento del historial: si terminó, su nombre, cuándo (o por qué se paró), sus fotos y cuánto tardó, con una barra para comparar."""

    ALTO, ENTRA, PASO = 66, 0.32, 0.035

    def __init__(self, vista):
        super().__init__(vista)
        self.top = 1.0
        self.t0 = 0.0

    def sizeHint(self, _o, _i):  # noqa: N802
        return QSize(200, self.ALTO)

    def paint(self, p, o, i):
        import time
        it = i.data(Qt.ItemDataRole.UserRole) or {}
        k = 1.0
        if self.t0:
            x = (time.monotonic() - self.t0 - min(i.row(), 12) * self.PASO) / self.ENTRA
            x = 0.0 if x < 0 else 1.0 if x > 1 else x
            k = 1 - (1 - x) ** 3
        if k <= 0:
            return
        ok, encima = bool(it.get("ok")), bool(o.state & QStyle.StateFlag.State_MouseOver)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(k)
        r = QRectF(o.rect).adjusted(2, 3, -2, -3).translated(0, 10 * (1 - k))
        p.setPen(QPen(QColor(T.BORDER_HI if encima else T.BORDER), 1) if not T.NUEVA else Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.SURFACE_2 if encima else T.SURFACE))
        p.drawRoundedRect(r, 20 if T.NUEVA else 12, 20 if T.NUEVA else 12)
        col = QColor(T.OK if ok else T.DANGER)
        c = QPointF(r.left() + 28, r.center().y())                         # ✓ o ✗, en su círculo
        fondo = QColor(col)
        fondo.setAlpha(34)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fondo)
        p.drawEllipse(c, 14, 14)
        p.setPen(QPen(col, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if ok:
            p.drawPolyline([QPointF(c.x() - 5, c.y() + 0.5), QPointF(c.x() - 1.5, c.y() + 4), QPointF(c.x() + 5.5, c.y() - 4)])
        else:
            p.drawLine(QPointF(c.x() - 4, c.y() - 4), QPointF(c.x() + 4, c.y() + 4))
            p.drawLine(QPointF(c.x() + 4, c.y() - 4), QPointF(c.x() - 4, c.y() + 4))
        from rawflow.widgets import font
        der = r.right() - 18                                               # a la derecha: las fotos, el tiempo y su barra
        seg = float(it.get("segundos") or 0)
        p.setFont(font(14, QFont.Weight.DemiBold, tnum=True))
        p.setPen(QColor(T.TEXT))
        p.drawText(QRectF(der - 110, r.top() + 11, 110, 20), int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), _dur(seg))
        barra = QRectF(der - 90, r.bottom() - 18, 90, 4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.BORDER))
        p.drawRoundedRect(barra, 2, 2)
        p.setBrush(QColor(T.ACCENT if ok else T.DANGER))
        p.drawRoundedRect(QRectF(barra.left(), barra.top(), max(4.0, barra.width() * min(1.0, seg / self.top) * k), 4), 2, 2)
        n = int(it.get("fotos") or 0)
        if n:
            p.setPen(QColor(T.TEXT))
            p.drawText(QRectF(der - 230, r.top() + 11, 100, 20), int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), f"{n:,}")
            p.setFont(font(12))
            p.setPen(QColor(T.MUTED))
            que = ("añadida" if n == 1 else "añadidas") if it.get("parcial") else ("foto" if n == 1 else "fotos")
            p.drawText(QRectF(der - 230, r.top() + 31, 100, 18), int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), que)
        x, w = r.left() + 56, der - 250 - (r.left() + 56)
        f = font(15, QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor(T.TEXT))
        p.drawText(QRectF(x, r.top() + 10, w, 22), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                   QFontMetrics(f).elidedText(str(it.get("nombre", "")), Qt.TextElideMode.ElideRight, int(w)))
        f = font(12.5)
        p.setFont(f)
        cuando = history_when(it.get("fecha", ""))
        p.setPen(QColor(T.MUTED))
        p.drawText(QRectF(x, r.top() + 32, w, 18), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), cuando)
        if not ok:
            dx = QFontMetrics(f).horizontalAdvance(cuando + "   ")
            por = str(it.get("error") or "Con problemas").splitlines()[0]
            p.setPen(QColor(T.DANGER))
            p.drawText(QRectF(x + dx, r.top() + 32, w - dx, 18), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                       QFontMetrics(f).elidedText(por, Qt.TextElideMode.ElideRight, int(w - dx)))
        p.restore()


class HistoryDialog(QDialog):
    """Los eventos hechos, el último arriba. (24-dic-2026: era una tabla con las fechas y los errores cortados)"""

    def __init__(self, parent, items: list):
        super().__init__(parent)
        from rawflow.ui import piezas
        self.setWindowTitle("Historial de eventos")
        self.resize(860, 620)
        self.setStyleSheet(f"QDialog {{ background:{T.BG}; }} QListWidget {{ background:transparent; border:none; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 18)
        lay.setSpacing(12)
        t = QLabel("Historial" if items else "Aún no hay eventos")
        t.setStyleSheet(T.fino(f"font-size:{24 if T.NUEVA else T.FS['xl']}px; font-weight:700;"))
        lay.addWidget(t)
        self.items = list(reversed(items))
        self.fichas = piezas.Fichas()
        n, fotos, seg = history_totals(items)
        if n:
            self.fichas.pon([(f"{n:,}", "evento" if n == 1 else "eventos", True), (f"{fotos:,}", "fotos entregadas", False)]
                            + ([(f"{round(seg / 3600):,} h", "trabajando", False)] if seg >= 3600 else []))
            self.fichas.show()
        lay.addWidget(self.fichas)
        self.lista = QListWidget()
        self.lista.setMouseTracking(True)
        self.lista.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.lista.verticalScrollBar().setSingleStep(22)
        self.lista.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.fila = _EventRow(self.lista)
        self.fila.top = max([float(i.get("segundos") or 0) for i in self.items] or [1.0]) or 1.0
        self.lista.setItemDelegate(self.fila)
        for it in self.items:
            q = QListWidgetItem()
            q.setData(Qt.ItemDataRole.UserRole, it)
            err = "" if it.get("ok") else f"\n{it.get('error') or 'Con problemas'}"
            q.setToolTip(f"{it.get('carpeta', '')}{err}")
            q.setData(Qt.ItemDataRole.AccessibleTextRole, f"{it.get('nombre', '')}, {history_when(it.get('fecha', ''))}, {it.get('fotos', 0)} fotos, "
                                                          f"{_dur(it.get('segundos'))}, {'terminado' if it.get('ok') else 'se detuvo'}")
            self.lista.addItem(q)
        self.lista.itemActivated.connect(lambda q: self._open(self.lista.row(q), 0))      # (doble clic, o Intro)
        lay.addWidget(self.lista, 1)
        hint = QLabel("Doble clic abre su carpeta" if items else "")
        hint.setStyleSheet(f"color:{T.FAINT}; font-size:{T.FS['sm']}px;")
        row = QHBoxLayout()
        row.addWidget(hint, 1)
        self.csv_btn = QPushButton("Exportar CSV…", objectName="chipButton")     # (20-dic-2026, nº 171)
        self.csv_btn.setFixedHeight(T.CHIP_H)
        self.csv_btn.setToolTip("Guardar el historial en un archivo que abre Excel")
        self.csv_btn.setEnabled(bool(self.items))
        self.csv_btn.clicked.connect(self._export_csv)
        row.addWidget(self.csv_btn)
        lay.addLayout(row)
        self._reloj = anim.frame_timer(self, 16, self._tic)

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        if self.items and T.decorative():
            import time
            self.fila.t0 = time.monotonic()
            self._reloj.start()

    def _tic(self):
        import time
        if time.monotonic() - self.fila.t0 > self.fila.ENTRA + 13 * self.fila.PASO + 0.05:
            self.fila.t0 = 0.0
            self._reloj.stop()
        self.lista.viewport().update()

    def _export_csv(self):
        from PySide6.QtWidgets import QFileDialog
        from rawflow.ux import history_csv
        path, _ = QFileDialog.getSaveFileName(self, "Exportar historial", str(Path.home() / "Historial RawFlow.csv"),
                                              "CSV (*.csv)")
        if path:
            try:
                history_csv(list(reversed(self.items)), Path(path))
            except OSError:
                pass

    def _open(self, row: int, _col: int):
        p = self.items[row].get("carpeta") if 0 <= row < len(self.items) else None
        if p and Path(p).exists():
            from rawflow import core
            core.reveal_in_file_manager(Path(p))


# ------------------------------------------------------------------ antes y después (mejora 44)
def load_scaled(path: Path, side: int) -> QImage | None:
    """Una foto (JPEG o la vista previa de un DNG) reducida a `side` px de lado largo, sin cargarla entera."""
    try:
        path = Path(path)
        if path.suffix.lower() == ".dng":
            from rawflow import nivelar
            data = nivelar._preview_bytes(path)
            if not data:
                return None
            img = QImage.fromData(data)
        else:
            from rawflow.widgets import lector
            r, _vivo = lector(path)
            r.setAutoTransform(True)
            sz = r.size()
            if sz.isValid() and max(sz.width(), sz.height()) > side:
                k = side / max(sz.width(), sz.height())
                r.setScaledSize(QSize(max(1, int(sz.width() * k)), max(1, int(sz.height() * k))))
            img = r.read()
        if img.isNull():
            return None
        if max(img.width(), img.height()) > side:
            img = img.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        return img
    except Exception:  # noqa: BLE001
        return None


def find_pair(ev: Path, final_dir=None) -> tuple | None:
    """(DNG de antes, JPEG de después) de un evento. Las finales van numeradas («37.jpg»), así que de qué foto viene
    cada una lo dicen sus metadatos (core.source_stem: el nombre del RAW o del DNG que dejó Camera Raw); si no lo
    dicen, el nombre del archivo. Se busca en las finales, luego en Retouch4me y luego en Imagen AI. None si no hay."""
    from rawflow import core
    ev = Path(ev)
    dng_dir = ev / core.OUTPUT_SUBFOLDER
    named = core.named_dngs(ev)
    if named:
        # (14-dic-2026) evento terminado: los DNG sueltos en «Original» con el número de su final («… -7.dng» ↔ «7.jpg»)
        fin = Path(final_dir) if final_dir is not None else ev / core.LUMINAR_SUBFOLDER
        por_n = {int(q.stem.rsplit(" -", 1)[1]): q for q in named}
        js = {n: q for n in por_n if (q := fin / f"{n}.jpg").is_file()}
        js.update({n: q for k, n in core.renamed_finals(ev).items() if n in por_n and (q := fin / k).is_file()})      # («Iglesia 012.jpg»)
        ns = sorted(js)
        if ns:
            n = ns[len(ns) // 3] if len(ns) > 2 else ns[0]     # una del medio (no la primera: suele ser un detalle)
            return por_n[n], js[n]
    if not dng_dir.is_dir():
        return None
    dngs = {}
    for q in dng_dir.iterdir():
        if q.suffix.lower() == ".dng" and not q.name.startswith("."):
            dngs.setdefault(q.stem.split("-DxO")[0].lower(), q)
    if not dngs:
        return None
    seen = set()
    for d in (final_dir, ev / core.LUMINAR_SUBFOLDER, ev / core.FINAL_SUBFOLDER, ev / core.IMAGEN_SUBFOLDER):
        if d is None or not Path(d).is_dir() or str(d) in seen:
            continue
        seen.add(str(d))
        js = [j for j in Path(d).iterdir() if j.suffix.lower() in (".jpg", ".jpeg") and not j.name.startswith(".")]
        js.sort(key=lambda j: (0, int(j.stem)) if j.stem.isdigit() else (1, j.stem.lower()))
        if len(js) > 2:                    # una del medio del evento, no la primera (suele ser un detalle o la entrada)
            js = js[len(js) // 3:] + js[:len(js) // 3]
        for j in js[:60]:
            for k in (core.source_stem(j), j.stem.split("-DxO")[0].lower()):
                if k and k in dngs:
                    return dngs[k], j
    return None


class _Split(_Vivo, QWidget):
    """Las dos fotos y su línea. (25-dic-2026) Al abrirse, la línea barre la foto de lado a lado y se queda en medio: se ve el cambio y que
    se arrastra, sin escribirlo."""

    def __init__(self, before: QImage, after: QImage):
        super().__init__()
        self.b, self.a = QPixmap.fromImage(before), QPixmap.fromImage(after)
        self.k = 0.5
        self._ido = False
        self.setMinimumSize(640, 420)
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setMouseTracking(False)

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        if not self._ido and T.decorative():
            self._ido = True
            self.k = 0.96
            QTimer.singleShot(260, self, lambda: self._ido is True and self._va("k", 0.06, 720, QEasingCurve.Type.InOutCubic))
            QTimer.singleShot(1040, self, lambda: self._ido is True and self._va("k", 0.5, 560, QEasingCurve.Type.InOutCubic))

    def _mia(self) -> None:
        """La persona ya la mueve: el barrido se para donde esté."""
        self._ido = "ya"
        v = self.__dict__.get("_vivos", {}).get("k")
        if v is not None:
            v.stop()

    def mousePressEvent(self, e):  # noqa: N802
        self._mia()
        self._move(e.position().x())

    def mouseMoveEvent(self, e):  # noqa: N802
        self._move(e.position().x())

    def _move(self, x: float):
        r = self._rect()
        if r.width() > 0:
            self.k = max(0.0, min(1.0, (x - r.left()) / r.width()))
            self.update()

    def _rect(self) -> QRectF:
        pm = self.a
        if pm.isNull():
            return QRectF()
        k = min(self.width() / pm.width(), self.height() / pm.height())
        w, h = pm.width() * k, pm.height() * k
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._rect()
        if r.isEmpty():
            return
        path = QPainterPath()
        path.addRoundedRect(r, T.R_CARD, T.R_CARD)
        p.setClipPath(path)
        p.drawPixmap(r, self.a, QRectF(self.a.rect()))
        x = r.left() + r.width() * self.k
        p.save()
        p.setClipRect(QRectF(r.left(), r.top(), x - r.left(), r.height()), Qt.ClipOperation.IntersectClip)
        p.drawPixmap(r, self.b, QRectF(self.b.rect()))
        p.restore()
        p.setClipping(False)
        p.setPen(QPen(QColor(T.ACCENT), 2))
        p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
        p.setBrush(QColor(T.ACCENT))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(x, r.center().y()), 9, 9)
        p.setPen(QColor(T.TEXT))
        f = p.font()
        f.setPointSizeF(10)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(r.left() + 12, r.top() + 10, 200, 22), Qt.AlignmentFlag.AlignLeft, "ANTES")
        p.drawText(QRectF(r.right() - 212, r.top() + 10, 200, 22), Qt.AlignmentFlag.AlignRight, "DESPUÉS")


class BeforeAfterDialog(QDialog):
    def __init__(self, parent, before: Path, after: Path):
        super().__init__(parent)
        self.setWindowTitle("Antes y después")
        g = self.screen().availableGeometry()
        self.resize(min(1100, g.width() - 40), min(760, g.height() - 60))      # (que quepa también en un portátil)
        self.setStyleSheet(f"QDialog {{ background:{T.BG}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        b, a = load_scaled(before, 1800), load_scaled(after, 1800)
        if b is None or a is None:
            lay.addWidget(QLabel("No se pudo leer la foto de antes o la de después."))
            return
        self.split = _Split(b, a)
        lay.addWidget(self.split, 1)
        self.split.setToolTip(f"{Path(before).name} (DNG de DxO)  →  {Path(after).name}")


# ------------------------------------------------------------------ al terminar: mosaico y pase (mejoras 41, 42)
class ResultStrip(QWidget):
    """Debajo del título al terminar: una foto grande que va cambiando sola (10 s) y una tira con las demás.
    Las fotos se leen en otro hilo y entran con un fundido."""
    loaded = Signal(int, QImage)
    clicked_photo = Signal(str)

    N = 13               # (24-dic-2026) la grande y 12 en dos filas: con 12 en total quedaba un hueco abajo a la derecha

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(168)
        self.setContentsMargins(0, 18, 0, 0)          # (aire con el título; sin fotos se esconde entera)
        self.setMaximumWidth(1040)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.paths: list[Path] = []
        self.imgs: dict = {}
        self.fade: dict = {}
        self.cur, self.k = 0, 1.0
        self.loaded.connect(self._got)
        self.tick = anim.frame_timer(self, 33, self._tick)
        self.cycle = QTimer(self, interval=2000, timeout=self._next)
        self._gen = 0
        self._t_end = 0.0
        self.hide()

    def sizeHint(self):  # noqa: N802
        return QSize(1040, 168)            # (centrada en su fila: sin esto la fila le daba 0 px de ancho)

    def set_folder(self, folder: Path | None):
        """Unas pocas fotos finales de `folder`, repartidas por todo el evento (None = se esconde). (14-dic-2026) Entra creciendo y se va
        encogiéndose (`anim.reveal` / `conceal`): antes sus 168 px aparecían y se iban de golpe y el lobby saltaba."""
        self._gen += 1
        if folder is None:                             # se va con sus fotos puestas (se encoge); las de antes se
            self.cycle.stop()                          # olvidan al recibir otra carpeta
            if self.isVisible():
                anim.conceal(self)
            else:
                self.hide()
            return
        self.imgs.clear()
        self.fade.clear()
        self._t_in = {}
        self.paths = []
        if folder is not None and Path(folder).is_dir():
            js = sorted((q for q in Path(folder).iterdir()
                         if q.suffix.lower() in (".jpg", ".jpeg") and not q.name.startswith(".")),
                        key=lambda q: (0, int(q.stem), "") if q.stem.isdigit() else (1, 0, q.stem.lower()))
            step = max(1, len(js) // self.N) if js else 1
            self.paths = js[::step][:self.N]
        if not self.paths:
            self.cycle.stop()
            self.tick.stop()
            self.hide()
            return
        gen = self._gen
        paths = list(self.paths)

        def work():
            for i, p in enumerate(paths):
                if gen != self._gen:
                    return
                img = load_scaled(p, 420)
                if img is not None:
                    try:
                        self.loaded.emit(i, img)
                    except RuntimeError:
                        return
        threading.Thread(target=work, daemon=True, name="mosaico-final").start()
        self.cur, self.k = 0, 1.0
        import time
        self._t_end = time.monotonic() + 10.0          # (42) la grande pasa sola 10 s; luego se queda quieta
        if self.isVisible() and not anim.leaving(self):
            anim.fade_in(self, 300)                    # (otra carpeta con la tira ya puesta: solo el fundido)
        else:
            anim.reveal(self, 300)
        if not T.reduce_motion():
            self.cycle.start()

    # (14-dic-2026) Fundidos con el RELOJ (antes +0,09 y +0,05 por vuelta: con un fotograma tarde, iban a tirones y
    # más lentos) y con curva. Las pequeñas entran escalonadas (una tras otra, no todas a la vez) y suben 6 px.
    FADE_S, SWAP_S, STAGGER_S = 0.32, 0.62, 0.05

    def _got(self, i: int, img: QImage):
        import time
        self.imgs[i] = QPixmap.fromImage(img)
        now = time.monotonic()
        self._t_in = getattr(self, "_t_in", {})
        last = max(self._t_in.values(), default=0.0)
        self._t_in[i] = max(now, last + self.STAGGER_S)          # (escalonadas aunque lleguen juntas)
        self.fade[i] = 0.0
        if not self.tick.isActive():
            self.tick.start()

    def _next(self):
        import time
        if time.monotonic() > self._t_end or len(self.imgs) < 2:
            if time.monotonic() > self._t_end:
                self.cycle.stop()
            return
        keys = sorted(self.imgs)
        self.prev = self.cur
        self.cur = keys[(keys.index(self.cur) + 1) % len(keys)] if self.cur in keys else keys[0]
        self._swap(self.cur)

    def _swap(self, i: int) -> None:
        """La grande pasa a la foto `i` con un fundido (de la que había)."""
        import time
        self.cur, self.k = i, 0.0
        self._t_swap = time.monotonic()
        if T.reduce_motion():
            self.k = 1.0
        if not self.tick.isActive():
            self.tick.start()
        self.update()

    def _tick(self):
        import time
        now = time.monotonic()
        busy = False
        instant = T.reduce_motion()
        t_in = getattr(self, "_t_in", {})
        for i in list(self.fade):
            if self.fade[i] < 1.0:
                x = 1.0 if instant else (now - t_in.get(i, now)) / anim.dur(int(self.FADE_S * 1000)) * 1000
                self.fade[i] = max(0.0, min(1.0, x))
                busy = busy or self.fade[i] < 1.0
        if self.k < 1.0:
            x = (now - getattr(self, "_t_swap", now)) / anim.dur(int(self.SWAP_S * 1000)) * 1000
            self.k = max(0.0, min(1.0, x))
            busy = busy or self.k < 1.0
        self.update()
        if not busy:
            self.tick.stop()

    def _layout(self):
        # (14-dic-2026) Con el alto de SIEMPRE (168 menos el margen), no el de ahora: al entrar creciendo y al irse
        # encogiéndose (`anim.reveal`/`conceal`), las fotos se aplastaban con la tira (y con 0 px de alto el
        # dibujo dividía por cero, un error en el registro en cada fotograma). Ahora la tira las va destapando.
        cr = self.contentsRect()
        H, y0 = max(1, 168 - self.contentsMargins().top() - self.contentsMargins().bottom()), cr.top()
        n_small = max(0, len(self.imgs) - 1)
        th = (H - 8) / 2
        tw = th * 1.5
        cols = max(1, (n_small + 1) // 2)
        total = H * 1.5 + 12 + cols * (tw + 8) - 8 if n_small else H * 1.5
        x0 = max(0.0, (self.width() - total) / 2)                  # centrado bajo el título
        big = QRectF(x0, y0, H * 1.5, H)
        small = []
        x = big.right() + 12
        for c in range(cols):
            for r in range(2):
                small.append(QRectF(x + c * (tw + 8), y0 + r * (th + 8), tw, th))
        small = [q for q in small if q.right() <= self.width()]
        return big, small

    def mousePressEvent(self, e):  # noqa: N802
        big, small = self._layout()
        pos = e.position()
        if big.contains(pos) and self.cur < len(self.paths):
            self.clicked_photo.emit(str(self.paths[self.cur]))
            return
        keys = [i for i in sorted(self.imgs) if i != self.cur]
        for r, i in zip(small, keys):
            if r.contains(pos):
                self.prev = self.cur
                self.cycle.stop()
                self._swap(i)
                return

    def paintEvent(self, _):  # noqa: N802
        if not self.imgs:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        big, small = self._layout()

        def draw(pm: QPixmap, r: QRectF, op: float):
            if pm is None or op <= 0 or r.width() <= 0 or r.height() <= 0 or pm.width() <= 0 or pm.height() <= 0:
                return
            k = max(r.width() / pm.width(), r.height() / pm.height())
            sw, sh = r.width() / k, r.height() / k
            src = QRectF((pm.width() - sw) / 2, (pm.height() - sh) / 2, sw, sh)
            path = QPainterPath()
            path.addRoundedRect(r, 10, 10)
            p.save()
            p.setClipPath(path)
            p.setOpacity(op)
            p.drawPixmap(r, pm, src)
            p.restore()
            p.setPen(QPen(QColor(255, 255, 255, 30), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, 10, 10)

        ease = anim.smooth
        prev = getattr(self, "prev", None)
        if prev is not None and self.k < 1.0 and prev in self.imgs and prev != self.cur:
            draw(self.imgs[prev], big, 1.0)
        if self.cur in self.imgs:
            draw(self.imgs[self.cur], big, ease(self.k) * ease(self.fade.get(self.cur, 1.0)))
        keys = [i for i in sorted(self.imgs) if i != self.cur]
        for r, i in zip(small, keys):
            f = ease(self.fade.get(i, 1.0))
            draw(self.imgs[i], r.translated(0, 6.0 * (1.0 - f)), f * 0.85)   # entra subiendo 6 px mientras aparece
