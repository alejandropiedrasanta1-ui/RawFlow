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

import threading
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QImageReader, QPainter, QPainterPath, QPen, QPixmap, QTextCharFormat, \
    QTextCursor
from PySide6.QtWidgets import (QDialog, QSizePolicy, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from rawflow import anim
from rawflow import theme as T

_CARD_QSS = f"""
#rfCard {{ background: {T.SURFACE}; border: 1px solid {T.BORDER_HI}; border-radius: {T.R_CARD + 4}px; }}
#rfCard QLabel {{ background: transparent; }}
#rfTitle {{ color: {T.TEXT}; font-size: {T.FS['lg'] + 1}px; font-weight: 700; }}
#rfText {{ color: {T.MUTED}; font-size: {T.FS['base'] + 1}px; }}
"""
_KIND = {"question": ("ph.question", T.ACCENT), "info": ("ph.info", T.TEXT), "ok": ("ph.check-circle", T.OK),
         "warn": ("ph.warning", T.WARN), "error": ("ph.warning-circle", T.DANGER)}


def _icon_label(name: str, color: str, size: int = 26) -> QLabel:
    lb = QLabel()
    try:
        import qtawesome as qta
        lb.setPixmap(qta.icon(name, color=color).pixmap(size, size))
    except Exception:  # noqa: BLE001
        pass
    lb.setFixedSize(size + 4, size + 4)
    return lb


class CardDialog(QDialog):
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
        lay = QVBoxLayout(card)
        lay.setContentsMargins(26, 22, 26, 20)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(12)
        ic, col = _KIND.get(kind, _KIND["info"])
        head.addWidget(_icon_label(ic, col), 0, Qt.AlignmentFlag.AlignTop)
        tl = QLabel(title, objectName="rfTitle")
        tl.setWordWrap(True)
        head.addWidget(tl, 1)
        lay.addLayout(head)
        body = self.body = QLabel(text, objectName="rfText")
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setMinimumWidth(380)
        body.setMaximumWidth(560)
        lay.addWidget(body)
        if detail:
            d = QLabel(detail)
            d.setWordWrap(True)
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
        self.yes_btn.setStyleSheet("padding:9px 22px; font-size:14px;")
        self.yes_btn.setMinimumHeight(38)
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
            self.adjustSize()
            self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)
        anim.fade_in_window(self, 200)


def ask(parent, title: str, text: str, yes: str = "Sí", no: str = "No", kind: str = "question",
        detail: str = "") -> bool:
    """(51) Pregunta con la tarjeta de RawFlow. True = el botón principal."""
    d = CardDialog(parent, title, text, kind, yes, no, detail)
    return d.exec() == QDialog.DialogCode.Accepted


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
class TourDialog(QDialog):
    PAGES = [
        ("ph.sim-card", "1 · Conecta la memoria", "RawFlow la ve sola. También puedes arrastrar una carpeta de fotos "
                                                 "encima de la ventana."),
        ("ph.gear-six", "2 · Elige los pasos", "En ⚙ enciendes o apagas DxO, la Selección IA, Imagen AI, Retouch4me, "
                                               "Luminar, CineSlide y JPEGmini. Se recuerda para el próximo evento."),
        ("ph.play", "3 · Empezar y listo", "Escribe el nombre del evento y pulsa Empezar (o Enter). La pantalla de "
                                           "proceso dice qué hace y cuánto falta; al terminar suena un aviso."),
    ]

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        self.i = 0
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        card = QFrame(objectName="rfCard")
        card.setStyleSheet(_CARD_QSS)
        card.setFixedWidth(520)
        outer.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(30, 28, 30, 22)
        lay.setSpacing(12)
        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.icon)
        self.title = QLabel(objectName="rfTitle")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.title)
        self.text = QLabel(objectName="rfText")
        self.text.setWordWrap(True)
        self.text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text.setMinimumHeight(64)
        lay.addWidget(self.text)
        self.dots = QLabel()
        self.dots.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.dots)
        row = QHBoxLayout()
        self.skip = QPushButton("Saltar", objectName="ghost")
        self.skip.clicked.connect(self.reject)
        row.addWidget(self.skip)
        row.addStretch(1)
        self.next = QPushButton("Siguiente", objectName="primary")
        self.next.setStyleSheet("padding:9px 26px; font-size:14px;")
        self.next.clicked.connect(self._next)
        row.addWidget(self.next)
        lay.addLayout(row)
        self._show_page()

    def _show_page(self):
        ic, title, text = self.PAGES[self.i]
        try:
            import qtawesome as qta
            self.icon.setPixmap(qta.icon(ic, color=T.ACCENT).pixmap(48, 48))
        except Exception:  # noqa: BLE001
            pass
        self.title.setText(title)
        self.text.setText(text)
        self.dots.setText("  ".join("●" if k == self.i else "○" for k in range(len(self.PAGES))))
        self.dots.setStyleSheet(f"color:{T.ACCENT}; font-size:11px;")
        self.next.setText("Empezar" if self.i == len(self.PAGES) - 1 else "Siguiente")
        anim.fade_in(self.text, 200)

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
        self.search.setPlaceholderText("Buscar en el registro…")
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
        self.view.setStyleSheet(f"QPlainTextEdit {{ background:{T.SURFACE}; border:1px solid {T.BORDER}; "
                                f"border-radius:{T.R_CARD}px; padding:8px; }}")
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


class HistoryDialog(QDialog):
    def __init__(self, parent, items: list):
        super().__init__(parent)
        self.setWindowTitle("Historial de eventos")
        self.resize(860, 520)
        self.setStyleSheet(f"QDialog {{ background:{T.BG}; }} QTableWidget {{ background:{T.SURFACE}; "
                           f"border:1px solid {T.BORDER}; border-radius:{T.R_CARD}px; gridline-color:{T.BORDER}; }}"
                           f"QHeaderView::section {{ background:{T.SURFACE_2}; color:{T.MUTED}; border:none; "
                           f"padding:6px; font-weight:600; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        t = QLabel("Últimos eventos" if items else "Aún no hay eventos terminados con esta versión.")
        t.setStyleSheet(f"font-size:{T.FS['lg']}px; font-weight:700;")
        lay.addWidget(t)
        self.items = list(reversed(items))
        tab = self.table = QTableWidget(len(self.items), 5)
        tab.setHorizontalHeaderLabels(["Fecha", "Evento", "Fotos", "Duración", "Resultado"])
        tab.verticalHeader().hide()
        tab.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tab.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        tab.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for r, it in enumerate(self.items):
            ok = bool(it.get("ok"))
            vals = [str(it.get("fecha", ""))[:16].replace("T", " "), str(it.get("nombre", "")),
                    f"{int(it.get('fotos', 0) or 0):,}", _dur(it.get("segundos")),
                    "✓ Terminado" if ok else "✗ " + str(it.get("error", "Con problemas"))[:40]]
            for c, v in enumerate(vals):
                cell = QTableWidgetItem(v)
                if c == 4:
                    cell.setForeground(QColor(T.OK if ok else T.DANGER))
                tab.setItem(r, c, cell)
        tab.cellDoubleClicked.connect(self._open)
        lay.addWidget(tab, 1)
        hint = QLabel("Doble clic en un evento para abrir su carpeta.")
        hint.setStyleSheet(f"color:{T.FAINT}; font-size:{T.FS['sm']}px;")
        row = QHBoxLayout()
        row.addWidget(hint, 1)
        self.csv_btn = QPushButton("Exportar CSV…", objectName="chipButton")     # (20-dic-2026, nº 171)
        self.csv_btn.setToolTip("Guardar el historial en un archivo que abre Excel")
        self.csv_btn.setEnabled(bool(self.items))
        self.csv_btn.clicked.connect(self._export_csv)
        row.addWidget(self.csv_btn)
        lay.addLayout(row)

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
            r = QImageReader(str(path))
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


class _Split(QWidget):
    def __init__(self, before: QImage, after: QImage):
        super().__init__()
        self.b, self.a = QPixmap.fromImage(before), QPixmap.fromImage(after)
        self.k = 0.5
        self.setMinimumSize(640, 420)
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setMouseTracking(False)

    def mousePressEvent(self, e):  # noqa: N802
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
        self.resize(1100, 760)
        self.setStyleSheet(f"QDialog {{ background:{T.BG}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        b, a = load_scaled(before, 1800), load_scaled(after, 1800)
        if b is None or a is None:
            lay.addWidget(QLabel("No se pudo leer la foto de antes o la de después."))
            return
        self.split = _Split(b, a)
        lay.addWidget(self.split, 1)
        cap = QLabel(f"Arrastra la línea · antes: {Path(before).name} (DNG de DxO) · después: {Path(after).name}")
        cap.setStyleSheet(f"color:{T.FAINT}; font-size:{T.FS['sm']}px;")
        lay.addWidget(cap)


# ------------------------------------------------------------------ al terminar: mosaico y pase (mejoras 41, 42)
class ResultStrip(QWidget):
    """Debajo del título al terminar: una foto grande que va cambiando sola (10 s) y una tira con las demás.
    Las fotos se leen en otro hilo y entran con un fundido."""
    loaded = Signal(int, QImage)
    clicked_photo = Signal(str)

    N = 12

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
        """Las 12 primeras fotos finales de `folder` (None = se esconde). (14-dic-2026) Entra creciendo y se va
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
