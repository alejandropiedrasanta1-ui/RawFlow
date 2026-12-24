"""Ventana «Fotos malas»: ver lo que apartó la Selección IA (miniatura y motivo) y recuperar las que sí valen.

Recuperar = pasar la foto a «1 Original/Fotos buenas» (seleccion.restore). Al cerrar, RawFlow ofrece procesarlas
(«Procesar las recuperadas»): DxO, Imagen y Retouch4me SOLO con esas, y nunca se vuelven a apartar.
Las miniaturas salen de la vista previa JPEG que trae cada RAW (sin programas externos: vale en Mac y Windows).
"""
from __future__ import annotations

import mmap
from pathlib import Path

import re
import time

from PySide6.QtCore import (QBuffer, QByteArray, QEvent, QItemSelectionModel, QObject, QPointF, QRect, QRectF, QSize, Qt,
                            QThread, QTimer, Signal)
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QImage, QImageReader, QPainter, QPainterPath, QPen, QPixmap,
                           QTransform)
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

from rawflow import seleccion
from rawflow import theme as T

THUMB = 220
LOAD = 380               # (14-dic-2026) lado de la miniatura que se lee: a 220 px se veía blanda en pantallas al 150 %
PEEK_MS = 350           # (15-dic-2026, mejora 561) ratón quieto antes de enseñar la que se quedó
CELL_W = 236             # ancho mínimo de cada tarjeta (las columnas se reparten el ancho: sin hueco a la derecha)
BOX_H = 156              # alto de la foto en la tarjeta (antes una caja cuadrada de 220: mucho hueco entre filas)
CELL_H = BOX_H + 90      # (15-dic-2026: con 82, «queda IMG_…» de una repetida pisaba el borde de la elegida)
GRID_MARGIN = 12
FADE = 0.22              # s que tarda en aparecer cada miniatura
R_NAME, R_WHY, R_IA, R_DOUBT, R_PIX, R_T = (Qt.ItemDataRole.UserRole + k for k in range(6))

HOW = ("Clic: elige o quita (puedes elegir varias)  ·  Mayús+clic: todas las de en medio  ·  Doble clic: grande, junto "
       "a la que se quedó  ·  Espacio elige, R recupera, Esc suelta lo elegido")

QSS = f"""
QDialog {{ background: {T.BG}; }}
QListWidget {{ background: {T.SURFACE}; color: {T.TEXT}; border: 1px solid {T.BORDER}; border-radius: 12px;
               padding: 6px; outline: none; }}
QListWidget::item, QListWidget::item:selected, QListWidget::item:hover {{ background: transparent; border: none; }}
#primary {{ padding: 9px 22px; font-size: 14px; border-radius: 10px; }}
"""


def _kept_of(why: str) -> str:
    """«se queda IMG_1» / «se quedan IMG_1 y IMG_2» de una repetida (lo que se ve en la tarjeta)."""
    m = re.search(r"se quedan? ([^()]+?)\s*(\(|$)", why)
    return f"queda{'n' if 'se quedan' in why else ''} {m.group(1).strip()}" if m else ""


class _Peek(QWidget):
    """(15-dic-2026, mejora 561) Al dejar el ratón sobre una repetida: al lado, la foto que se quedó (sin abrir nada).
    Una ventanita flotante que no se lleva el foco ni los clics."""

    SIDE = 300

    def __init__(self, parent):
        super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setObjectName("peek")
        self.setStyleSheet(f"#peek {{ background: {T.SURFACE}; border: 1px solid {T.BORDER_HI}; border-radius: 12px; }}"
                           f"QLabel {{ background: transparent; color: {T.TEXT}; border: none; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 10)
        v.setSpacing(6)
        self.title = QLabel("")
        from rawflow.widgets import font
        self.title.setFont(font(11.5, QFont.Weight.DemiBold))
        self.pic = QLabel()
        self.pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.title)
        v.addWidget(self.pic)
        self.name = None                                  # la apartada a la que acompaña

    def show_for(self, name: str, title: str, pix: QPixmap, card) -> None:
        """Junto a la tarjeta `card` (rectángulo global): a la derecha, o a la izquierda si no cabe."""
        self.name = name
        self.title.setText(title)
        self.pic.setPixmap(pix)
        self.adjustSize()
        scr = self.screen().availableGeometry() if self.screen() else None
        x, y = card.right() + 8, card.top()
        if scr is not None:
            if x + self.width() > scr.right():
                x = card.left() - 8 - self.width()
            y = max(scr.top(), min(y, scr.bottom() - self.height()))
        self.move(x, y)
        self.show()


class _Pic(QLabel):
    """Una foto de la vista grande. Un clic avisa en qué punto de la foto fue (0-1, 0-1): ahí se pone al 100 %."""

    def __init__(self, on_click):
        super().__init__()
        self.on_click = on_click
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, e):  # noqa: N802
        pm = self.pixmap()
        if e.button() == Qt.MouseButton.LeftButton and pm is not None and not pm.isNull():
            r = QRect(0, 0, pm.width(), pm.height())
            r.moveCenter(self.rect().center())
            pos = e.position()
            self.on_click(min(1.0, max(0.0, (pos.x() - r.left()) / max(1, r.width()))),
                          min(1.0, max(0.0, (pos.y() - r.top()) / max(1, r.height()))))
        super().mousePressEvent(e)


class _Big(QDialog):
    """(15-dic-2026, el usuario: «pule más la interfaz») La apartada grande junto a la que se quedó de su momento.
    ← → pasa a la de al lado sin cerrar, R o Intro la recupera (y sigue con la siguiente), Z o un clic la pone al 100 %
    (las dos a la vez y en el mismo sitio: Z, en la cara) para ver si de verdad está movida; otro clic, entera."""
    VIEW = 1400
    HOW = "← →  otra apartada  ·  R  recuperar esta  ·  clic o Z  al 100 % (otra vez: entera)  ·  Esc  cerrar"

    def __init__(self, owner: MalasDialog, name: str):
        super().__init__(owner)
        self.o = owner
        self.setStyleSheet(QSS)
        scr = owner.screen().availableGeometry() if owner.screen() else None
        self.W = min(1700, scr.width() - 120) if scr else 1500
        self.H = min(860, scr.height() - 260) if scr else 800
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 16, 20, 14)
        v.setSpacing(10)
        fila = QHBoxLayout()
        fila.setSpacing(16)
        self.cols = []
        for _ in range(2):
            col = QVBoxLayout()
            t = QLabel("", objectName="sectionTitle")
            pic = _Pic(self._click)
            col.addWidget(t)
            col.addWidget(pic, 1)
            fila.addLayout(col)
            self.cols.append((t, pic))
        v.addLayout(fila, 1)
        pie = QHBoxLayout()
        self.count = QLabel("", objectName="muted")
        pie.addWidget(self.count)
        self.txt = QLabel("", objectName="muted")
        self.txt.setWordWrap(True)
        pie.addWidget(self.txt, 1)
        self.prev_btn = QPushButton("‹  Anterior")
        self.next_btn = QPushButton("Siguiente  ›")
        cerrar = QPushButton("Cerrar")
        self.volver = QPushButton("Recuperar esta", objectName="primary")
        for b, f in ((self.prev_btn, lambda: self._go(-1)), (self.next_btn, lambda: self._go(1)), (cerrar, self.reject),
                     (self.volver, self._recover)):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # las flechas e Intro son de la vista, no de los botones
            b.setAutoDefault(False)
            b.clicked.connect(f)
            pie.addWidget(b)
        v.addLayout(pie)
        self.hint = QLabel(self.HOW, objectName="muted")
        v.addWidget(self.hint)
        self.name = ""
        self._load(name)

    def _load(self, name: str) -> None:
        o = self.o
        it = o.items.get(name)
        if it is None:
            return
        self.name = name
        why = it.data(R_WHY) or ""
        p = o.raw / o.bad_name / name
        try:
            mate = seleccion.kept_partner(o.raw, p, why, o.bad_name, o.exts)
        except OSError:
            mate = None
        self.paths = [p, mate]
        self.imgs = [preview_image(p, self.VIEW), preview_image(mate, self.VIEW) if mate is not None else None]
        self.full: list[QImage | None] = [None, None]          # al 100 %: se lee al pedirlo
        self.titles = [f"Apartada · {p.stem}", f"Se quedó · {mate.stem}" if mate is not None else ""]
        self.zoom = None
        self.setWindowTitle(f"{p.name} · {why}" if why else p.name)
        ia = seleccion.ai_view(o._ai(name), why)[0]
        self.txt.setText(" · ".join(x for x in (why, ia) if x))
        self.count.setText(f"{o.grid.row(it) + 1} de {o.grid.count()}")
        self.prev_btn.setEnabled(o._neighbour(name, -1) is not None)
        self.next_btn.setEnabled(o._neighbour(name, 1) is not None)
        o.grid.setCurrentItem(it, QItemSelectionModel.SelectionFlag.NoUpdate)    # al cerrar, sigues donde ibas
        o.grid.scrollToItem(it)
        self._paint()

    def _paint(self) -> None:
        two = self.imgs[1] is not None
        w = self.W // (2 if two else 1) - 20
        # el hueco de cada foto: lo que ocupa entera (sin franjas vacías encima y debajo de las apaisadas); al 100 %,
        # ese mismo trozo
        fit = [im.size().scaled(w, self.H, Qt.AspectRatioMode.KeepAspectRatio) for im in self.imgs if im is not None]
        w, h = max(s.width() for s in fit), max(s.height() for s in fit)
        for i, (t, pic) in enumerate(self.cols):
            im = self.imgs[i]
            t.setVisible(im is not None)
            pic.setVisible(im is not None)
            if im is None:
                continue
            t.setText(self.titles[i] + ("  ·  al 100 %" if self.zoom else ""))
            if self.zoom is None:
                pix = QPixmap.fromImage(im).scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio,
                                                   Qt.TransformationMode.SmoothTransformation)
            else:
                if self.full[i] is None:
                    self.full[i] = preview_image(self.paths[i], 100000) or im
                f = self.full[i]
                cw, ch = min(w, f.width()), min(h, f.height())
                fx, fy = self.zoom
                x0 = int(min(max(0.0, fx * f.width() - cw / 2), f.width() - cw))
                y0 = int(min(max(0.0, fy * f.height() - ch / 2), f.height() - ch))
                pix = QPixmap.fromImage(f.copy(x0, y0, cw, ch))
            pic.setFixedSize(w, h)
            pic.setPixmap(pix)

    def _click(self, fx: float, fy: float) -> None:
        self.o._touch()
        self.zoom = None if self.zoom else (fx, fy)
        self._paint()

    def _face_point(self):
        """El centro de la cara principal más grande (donde mirar si está movida); sin caras, el centro."""
        r = self.o._ai(self.name) or {}
        fs = seleccion._main_faces(r) if r.get("caras") else []
        if not fs:
            return 0.5, 0.5
        f = max(fs, key=lambda q: q.get("px", 0))
        x, y = f["x"] + f["w"] / 2, f["y"] + f["h"] / 2
        if r.get("sin_girar"):                     # se analizó sin el giro de la cámara; aquí se ve con él
            from rawflow import seleccion_win as sw
            o = sw._orient(self.paths[0])
            x, y = (1 - y, x) if o == 6 else (y, 1 - x) if o == 8 else (x, y)
        return x, y

    def _go(self, step: int) -> None:
        self.o._touch()
        nxt = self.o._neighbour(self.name, step)
        if nxt is not None:
            self._load(nxt)

    def _recover(self) -> None:
        o = self.o
        o._touch()
        name = self.name
        nxt = o._neighbour(name, 1) or o._neighbour(name, -1)
        o.restored += seleccion.restore(o.raw, [name], o.bad_name)
        o._drop([name])
        if name in o.items:                                       # no se pudo mover: se queda aquí
            return
        if nxt is None:
            self.accept()
        else:
            self._load(nxt)

    def keyPressEvent(self, e):  # noqa: N802
        k = e.key()
        if e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            return super().keyPressEvent(e)
        if k in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            self._go(-1)
        elif k in (Qt.Key.Key_Right, Qt.Key.Key_Down):
            self._go(1)
        elif k in (Qt.Key.Key_R, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._recover()
        elif k in (Qt.Key.Key_Z, Qt.Key.Key_Space):
            self._click(*self._face_point())
        else:
            super().keyPressEvent(e)


class _Card(QStyledItemDelegate):
    """(14-dic-2026, el usuario: «sigue mejorando las animaciones y la interfaz») Cada apartada como una tarjeta: la
    foto con esquinas redondeadas que aparece con un fundido (antes, de golpe), el nombre, el motivo en una etiqueta
    de color y debajo lo que se queda (repetidas) o lo que ve Gemma. Elegida: borde lima y una marca."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from rawflow.widgets import font
        self.f_name = font(12.5, QFont.Weight.DemiBold)
        self.f_chip = font(11, QFont.Weight.DemiBold)
        self.f_ia = font(11)

    def sizeHint(self, option, index):  # noqa: N802
        return QSize(CELL_W, CELL_H)

    def paint(self, p: QPainter, option, index):
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(option.rect).adjusted(5, 5, -5, -5)
        sel = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        doubt = float(index.data(R_DOUBT) or 0) >= seleccion.GEMMA_DOUBT
        if sel or hover:
            p.setPen(QPen(QColor(T.ACCENT if sel else T.BORDER_HI), 2 if sel else 1))
            p.setBrush(QColor(T.SURFACE_2 if sel else T.SURFACE_HOVER))
            p.drawRoundedRect(r, 12, 12)
        box = QRectF(r.left() + 8, r.top() + 8, r.width() - 16, BOX_H)
        pix = index.data(R_PIX)
        if isinstance(pix, QPixmap) and not pix.isNull():
            dpr = pix.devicePixelRatio() or 1.0
            pw, ph = pix.width() / dpr, pix.height() / dpr
            k = min(box.width() / pw, box.height() / ph)
            img = QRectF(0, 0, pw * k, ph * k)
            img.moveCenter(box.center())
            t = index.data(R_T)
            a = 1.0 if t is None else min(1.0, (time.monotonic() - float(t)) / FADE)
            a = 1 - (1 - a) ** 3                          # sale rápido y se asienta suave
            path = QPainterPath()
            path.addRoundedRect(img, 8, 8)
            p.setClipPath(path)
            p.setOpacity(a)
            p.drawPixmap(img, pix, QRectF(pix.rect()))
            p.setOpacity(1.0)
            p.setClipping(False)
        else:                                             # mientras se lee: un hueco del tamaño de una foto
            ph = QRectF(0, 0, box.width(), box.width() * 2 / 3)
            ph.moveCenter(box.center())
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(T.SURFACE_2))
            p.drawRoundedRect(ph, 8, 8)
        c = QRectF(box.right() - 26, box.top() + 6, 20, 20)    # marca, arriba a la derecha de la foto
        if hover and not sel:                             # (15-dic-2026) vacía al pasar el ratón: «un clic la elige»
            p.setPen(QPen(QColor(255, 255, 255, 230), 1.6))
            p.setBrush(QColor(0, 0, 0, 90))
            p.drawEllipse(c)
        if sel:                                           # llena: elegida
            p.setPen(QPen(QColor(T.ACCENT_INK), 1.5))
            p.setBrush(QColor(T.ACCENT))
            p.drawEllipse(c)
            pen = QPen(QColor(T.ACCENT_INK), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                       Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.drawPolyline([c.center() + QPointF(-4.5, 0.2), c.center() + QPointF(-1.2, 3.4),
                            c.center() + QPointF(4.6, -3.2)])
        y = box.bottom() + 8
        name = Path(str(index.data(R_NAME) or "")).stem
        p.setFont(self.f_name)
        p.setPen(QColor(T.TEXT))
        p.drawText(QRectF(r.left() + 10, y, r.width() - 20, 18), Qt.AlignmentFlag.AlignCenter,
                   QFontMetrics(self.f_name).elidedText(name, Qt.TextElideMode.ElideRight, int(r.width() - 20)))
        why = str(index.data(R_WHY) or "")
        k = seleccion.kind(why)
        label = next((one for kk, one, _m in seleccion.KINDS if kk == k), "") or why[:28]
        col = QColor(T.WARN if doubt else T.MUTED if k == "repetida" else T.DANGER)
        fm = QFontMetrics(self.f_chip)
        cw = min(r.width() - 20, fm.horizontalAdvance(label) + 16)
        chip = QRectF(r.center().x() - cw / 2, y + 22, cw, 20)
        bg = QColor(col)
        bg.setAlphaF(0.16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(chip, 10, 10)
        p.setFont(self.f_chip)
        p.setPen(col)
        p.drawText(chip, Qt.AlignmentFlag.AlignCenter, fm.elidedText(label, Qt.TextElideMode.ElideRight, int(cw - 12)))
        extra = _kept_of(why) if k == "repetida" else str(index.data(R_IA) or "")
        if extra:
            p.setFont(self.f_ia)
            p.setPen(QColor(T.WARN if doubt else T.FAINT))
            p.drawText(QRectF(r.left() + 10, y + 46, r.width() - 20, 16), Qt.AlignmentFlag.AlignCenter,
                       QFontMetrics(self.f_ia).elidedText(extra, Qt.TextElideMode.ElideRight, int(r.width() - 20)))
        p.restore()


class _Columns(QObject):
    """Reparte el ancho entre las columnas (antes quedaba un hueco a la derecha de la última)."""

    def __init__(self, grid: QListWidget):
        super().__init__(grid)
        self.grid = grid
        grid.viewport().installEventFilter(self)

    def eventFilter(self, obj, e):  # noqa: N802
        if e.type() == QEvent.Type.Resize:
            # (15-dic-2026) 12 px de margen: con 2, Qt no metía la última columna (1174 px: 4 × 293 no cabían, y
            # quedaban 3 columnas con un hueco de 290 px a la derecha)
            vw = max(CELL_W, self.grid.viewport().width() - GRID_MARGIN)
            cols = max(1, vw // CELL_W)
            w = vw // cols
            if self.grid.gridSize().width() != w:
                self.grid.setGridSize(QSize(w, CELL_H))
        return False


def preview_image(path: Path, side: int = THUMB) -> QImage | None:
    """La vista previa JPEG incrustada en el RAW, reducida a `side` px de lado mayor y ya derecha. None si no trae.
    (7-dic-2026) Un JPG (Modo selección) se lee tal cual."""
    if Path(path).suffix.lower() in (".jpg", ".jpeg"):
        r = QImageReader(str(path))
        r.setAutoTransform(True)
        sz = r.size()
        if sz.isValid():
            k = min(1.0, side / max(sz.width(), sz.height()))
            r.setScaledSize(QSize(max(1, int(sz.width() * k)), max(1, int(sz.height() * k))))
        img = r.read()
        return None if img.isNull() else img
    from rawflow import seleccion_win as sw                  # (lectura del TIFF en Python puro: no necesita OpenCV)
    try:
        with open(path, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as m:
            t = sw._tiff(m)
            cands = list(t["jpegs"]) if t else []
            cands = [(o, ln) for o, ln in cands if 0 < o < len(m) - 4 and bytes(m[o:o + 2]) == b"\xff\xd8"]
            if not cands:
                cands = sw._scan_jpegs(m)
            orient = t["orient"] if t else 1
            best = None
            for o, ln in sorted(cands, key=lambda c: c[1]):       # la más pequeña que llegue al tamaño
                data = QByteArray(bytes(m[o:o + min(ln, len(m) - o)]))
                buf = QBuffer(data)
                r = QImageReader(buf, b"jpg")
                r.setAutoTransform(False)
                sz = r.size()
                if not sz.isValid():
                    continue
                best = (data, sz)
                if max(sz.width(), sz.height()) >= side:
                    break
    except (OSError, ValueError):
        return None
    if best is None:
        return None
    data, sz = best
    buf = QBuffer(data)                                # (que viva mientras se lee)
    r = QImageReader(buf, b"jpg")
    r.setAutoTransform(False)
    k = min(1.0, side / max(sz.width(), sz.height()))
    r.setScaledSize(QSize(max(1, int(sz.width() * k)), max(1, int(sz.height() * k))))
    img = r.read()
    if img.isNull():
        return None
    ang = {3: 180, 6: 90, 8: -90}.get(orient)
    return img.transformed(QTransform().rotate(ang)) if ang else img


class ThumbWorker(QThread):
    """Carga las miniaturas en segundo plano (la ventana se abre al momento)."""
    thumb = Signal(int, QImage)

    def __init__(self, paths: list[Path], parent=None):
        super().__init__(parent)
        self.paths = paths
        self.stop = False

    def run(self):
        for i, p in enumerate(self.paths):
            if self.stop:
                return
            img = preview_image(p, LOAD)
            if img is not None:
                self.thumb.emit(i, img)


class MalasDialog(QDialog):
    """`auto`: segundos sin tocarla para que se cierre sola y el evento siga (29-nov-2026: se abre durante el evento,
    justo después de la Selección IA). Cada vez que la tocas, la cuenta vuelve a empezar. 0 = no se cierra sola."""
    AUTO = 120

    def __init__(self, event_dir: Path | None, parent=None, auto: int = 0, folder: Path | None = None):
        """(7-dic-2026) folder: una carpeta del Modo selección (sus «Descartadas», también JPG) en vez de un evento."""
        super().__init__(parent)
        from rawflow import core
        if folder is not None:
            from rawflow import descartar
            self.raw, self.bad_name, self.exts = Path(folder), descartar.DIR_NAME, descartar.EXTS
        else:
            self.raw, self.bad_name, self.exts = Path(event_dir) / core.RAW_SUBFOLDER, seleccion.DIR_NAME, None
        self.sitio = folder is not None
        self.restored = 0
        self.auto = auto
        self.left = auto
        self.setWindowTitle(f"Descartadas · {self.raw.name}" if self.sitio else "Fotos malas")
        self.setMinimumSize(900, 620)
        self.setStyleSheet(QSS)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 24, 26, 22)
        lay.setSpacing(12)
        lay.addWidget(QLabel("SELECCIÓN IA  ·  " + ("DESCARTADAS" if self.sitio else "FOTOS MALAS"), objectName="sectionTitle"))
        self.intro = QLabel("", objectName="muted")
        self.intro.setWordWrap(True)
        lay.addWidget(self.intro)
        self.hint = QLabel(HOW, objectName="faint")      # (15-dic-2026) cómo se elige, aparte y en gris
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)

        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setGridSize(QSize(CELL_W, CELL_H))
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setMovement(QListWidget.Movement.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.setMouseTracking(True)                # (para el realce al pasar el ratón)
        self.grid.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)   # rueda suave, no de fila en fila
        self.grid.verticalScrollBar().setSingleStep(24)
        self.grid.setItemDelegate(_Card(self.grid))
        _Columns(self.grid)
        self.items: dict = {}                           # nombre → su tarjeta
        self.fade = QTimer(self, interval=16, timeout=self._fade_step)   # fundido de las miniaturas al llegar
        # (15-dic-2026, el usuario: «que pueda escoger varias con clicks») cada clic elige o quita esa foto, sin
        # soltar las demás (antes un clic sin Ctrl dejaba elegida solo esa); Mayús+clic elige todo el tramo
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self._anchor: str | None = None              # la última que se tocó con un clic (inicio del tramo)
        self._eat_release = False
        self.grid.itemSelectionChanged.connect(self._sel_changed)
        self.grid.itemDoubleClicked.connect(self._big)
        self.grid.installEventFilter(self)             # (15-dic-2026, mejora 562) atajos: Espacio, R, Intro
        self.grid.viewport().installEventFilter(self)  # (15-dic-2026, mejora 561) la que se quedó, al pasar el ratón
        self.peek = _Peek(self)
        self.peek_timer = QTimer(self, singleShot=True, interval=PEEK_MS, timeout=self._peek_show)
        self._hover = None                              # nombre de la tarjeta bajo el ratón
        self._peek_pix: dict = {}                       # apartada → (título, miniatura de la que se quedó) o None
        self.kinds = QHBoxLayout()                      # «Repetidas (33)», «Ojos cerrados (8)»…: elige todo el grupo
        self.kinds.setSpacing(8)
        lay.addLayout(self.kinds)
        lay.addWidget(self.grid, 1)

        row = QHBoxLayout()
        self.msg = QLabel("", objectName="faint")
        from rawflow.widgets import font
        self.msg.setFont(font(12, tnum=True))           # la cuenta atrás no baila
        row.addWidget(self.msg, 1)
        close = QPushButton("Seguir con el evento" if auto else "Cerrar")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        self.all_btn = QPushButton("Todas")
        self.all_btn.setToolTip("Elegir todas las fotos de la lista (Ctrl+A)")
        self.all_btn.clicked.connect(self._pick_all)
        row.addWidget(self.all_btn)
        self.none_btn = QPushButton("Ninguna")
        self.none_btn.setToolTip("Quitar la elección (Esc)")
        self.none_btn.clicked.connect(self._pick_none)
        row.addWidget(self.none_btn)
        self.back = QPushButton("Recuperar", objectName="primary")
        # «Recuperar 12» no cabía en el ancho de «Recuperar» (salía cortado): sitio para el número desde el principio
        self.back.setMinimumWidth(self.back.fontMetrics().horizontalAdvance("Recuperar 888") + 56)
        self.back.clicked.connect(self._restore)
        row.addWidget(self.back)
        lay.addLayout(row)
        self.worker: ThumbWorker | None = None
        try:                                            # lo que vio la IA de cada apartada (7-dic-2026)
            self.ai = seleccion.ai_rows(self.raw)
        except Exception:  # noqa: BLE001
            self.ai = {}
        self._fill()
        if auto:
            self.timer = QTimer(self, interval=1000, timeout=self._tick)
            self.timer.start()
            self._tick(first=True)

    def _ai(self, name: str):
        """Lo que vio la IA de esa foto. (7-dic-2026) Ya sin el RAW, la mala es su DNG de DxO: se busca por el nombre
        de la toma («IMG_1-DxO_….dng» → «IMG_1.CR2»)."""
        row = self.ai.get(name)
        if row is None and "-DxO" in name:
            from rawflow import core
            base = core.dng_base(Path(name))
            row = next((v for k, v in self.ai.items() if Path(k).stem.lower() == base), None)
        return row

    def _touch(self):
        """La tocaste: la cuenta para seguir sola vuelve a empezar."""
        if self.auto:
            self.left = self.auto
            self._tick(first=True)

    def _tick(self, first: bool = False):
        if not first:
            self.left -= 1
        if self.left <= 0:
            self.accept()
            return
        m, s = divmod(self.left, 60)
        self.msg.setText((f"✓  {self.restored} recuperada{'s' if self.restored != 1 else ''}  ·  " if self.restored else "")
                         + f"El evento sigue solo en {m}:{s:02d} si no tocas nada.")

    def mousePressEvent(self, e):  # noqa: N802
        self._touch()
        super().mousePressEvent(e)

    def keyPressEvent(self, e):  # noqa: N802
        self._touch()
        super().keyPressEvent(e)

    def _peek_hover(self, pos) -> None:
        it = self.grid.itemAt(pos)
        name = it.data(R_NAME) if it is not None else None
        if name == self._hover:
            return
        self._hover = name
        self.peek.hide()
        self.peek_timer.stop()
        if name and "se queda" in (it.data(R_WHY) or ""):
            self.peek_timer.start()

    def _peek_show(self) -> None:
        name = self._hover
        it = self.items.get(name) if name else None
        if it is None or not self.isVisible():
            return
        if name not in self._peek_pix:
            got = None
            try:
                mate = seleccion.kept_partner(self.raw, self.raw / self.bad_name / name, it.data(R_WHY) or "",
                                              self.bad_name, self.exts)
                img = preview_image(mate, LOAD) if mate is not None else None
                if img is not None:
                    pix = QPixmap.fromImage(img).scaled(_Peek.SIDE, _Peek.SIDE, Qt.AspectRatioMode.KeepAspectRatio,
                                                        Qt.TransformationMode.SmoothTransformation)
                    got = (f"Se quedó · {mate.stem}", pix)
            except OSError:
                got = None
            self._peek_pix[name] = got
        got = self._peek_pix.get(name)
        if got is None or self._hover != name:
            return
        r = self.grid.visualItemRect(it)
        tl = self.grid.viewport().mapToGlobal(r.topLeft())
        self.peek.show_for(name, got[0], got[1], QRect(tl, r.size()))

    def eventFilter(self, obj, e):  # noqa: N802
        """(15-dic-2026, mejora 562) Revisar sin ratón: flechas para moverse (las de la lista), Espacio elige o quita la
        foto, R recupera las elegidas e Intro la ve grande. Intro ya no pulsa «Seguir con el evento» por sorpresa.
        (mejora 561) Y en la lista, el ratón quieto sobre una repetida enseña al lado la que se quedó."""
        if obj is self.grid.viewport():
            t = e.type()
            if t == QEvent.Type.MouseMove:
                self._peek_hover(e.position().toPoint())
            elif t in (QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.Wheel):
                self._hover = None
                self.peek_timer.stop()
                self.peek.hide()
            if t == QEvent.Type.MouseButtonRelease and self._eat_release:
                self._eat_release = False                 # (el «soltar» de un clic ya atendido: Qt no lo rehace)
                return True
            if t == QEvent.Type.MouseButtonPress and e.button() == Qt.MouseButton.LeftButton:
                self._touch()
                it = self.grid.itemAt(e.position().toPoint())
                if it is None:
                    self._eat_release = True              # clic en el hueco: no se suelta lo elegido
                    return True
                if e.modifiers() & Qt.KeyboardModifier.ShiftModifier and self._anchor in self.items:
                    self._pick_range(self.items[self._anchor], it)
                    self._eat_release = True
                    return True
                self._anchor = it.data(R_NAME)
            return super().eventFilter(obj, e)
        if obj is self.grid and e.type() == QEvent.Type.KeyPress and not e.modifiers() & (
                Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            self._touch()
            it = self.grid.currentItem()
            k = e.key()
            if k == Qt.Key.Key_Space and it is not None:
                it.setSelected(not it.isSelected())
                return True
            if k == Qt.Key.Key_R:
                if self.grid.selectedItems():
                    self._restore()
                return True
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if it is not None:
                    self._big(it)
                return True
            if k == Qt.Key.Key_Escape and self.grid.selectedItems():   # Esc primero suelta lo elegido; luego cierra
                self._pick_none()
                return True
        return super().eventFilter(obj, e)

    def _pick_range(self, a: QListWidgetItem, b: QListWidgetItem) -> None:
        """Mayús+clic: elige todas las de en medio (las demás elegidas se quedan)."""
        i, j = sorted((self.grid.row(a), self.grid.row(b)))
        self.grid.blockSignals(True)
        for k in range(i, j + 1):
            self.grid.item(k).setSelected(True)
        self.grid.blockSignals(False)
        self.grid.setCurrentItem(b, QItemSelectionModel.SelectionFlag.NoUpdate)
        self._sel_changed()

    def _pick_all(self) -> None:
        self._touch()
        self.grid.selectAll()

    def _pick_none(self) -> None:
        self._touch()
        self.grid.clearSelection()

    def _fill(self):
        if self.worker:
            self.worker.stop = True
            self.worker.wait(3000)
        self.grid.clear()
        self.items = {}
        fotos = seleccion.bad_photos(self.raw, self.bad_name, self.exts)
        view = {p.name: seleccion.ai_view(self._ai(p.name), why) for p, why in fotos}
        fotos.sort(key=lambda t: -view[t[0].name][1])   # primero las dudosas (Gemma las ve buenas); luego, por nombre
        self.paths = [p for p, _ in fotos]
        for p, why in fotos:
            ia, doubt = view[p.name]
            it = QListWidgetItem()
            it.setToolTip("\n".join(x for x in (p.name, why, ia) if x))
            it.setData(R_NAME, p.name)
            it.setData(R_WHY, why)
            it.setData(R_IA, ia)
            it.setData(R_DOUBT, doubt)
            self.grid.addItem(it)
            self.items[p.name] = it
        self._texts()
        if self.paths:
            self.worker = ThumbWorker(list(self.paths), self)
            self.worker.thumb.connect(self._set_thumb)
            self.worker.start()

    def _texts(self):
        """La explicación de arriba y los botones «Repetidas (33)»… con las que quedan en la lista."""
        fotos = [(Path(it.data(R_NAME)), it.data(R_WHY) or "") for it in self.items.values()]
        dudosas = sum(1 for it in self.items.values() if float(it.data(R_DOUBT) or 0) >= seleccion.GEMMA_DOUBT)
        n = len(fotos)
        self._fill_kinds(fotos)
        if self.sitio:
            self.intro.setText(
                (f"{n} foto{'s' if n != 1 else ''} en «{self.raw.name}/{self.bad_name}» (ninguna se borró). Elige las "
                 "que sí valen y pulsa «Recuperar»: vuelven a su carpeta y no se vuelven a apartar."
                 + self._doubt_text(dudosas)) if n else
                f"No queda ninguna foto en «{self.bad_name}».")
        else:
            self.intro.setText(
                (f"{n} foto{'s' if n != 1 else ''} apartada{'s' if n != 1 else ''} en «Original/Fotos malas» (ninguna se "
                 "borró). Elige las que sí valen y pulsa «Recuperar»: vuelven con las buenas, RawFlow las procesa y no "
                 "las vuelve a apartar." + self._doubt_text(dudosas)) if n else
                "No queda ninguna foto en «Fotos malas».")
        self._sel_changed()

    @staticmethod
    def _doubt_text(k: int) -> str:
        """(7-dic-2026, «Por todo») Aviso de las dudosas, que van primero y en ámbar."""
        if not k:
            return ""
        s = "s" if k != 1 else ""
        return (f" Primero, en ámbar, {k} dudosa{s}: apartada{s} por un defecto, pero la IA que mira la foto entera "
                f"(Gemma) la{s} ve buena{s}. Míralas antes.")

    def _fill_kinds(self, fotos):
        while self.kinds.count():
            w = self.kinds.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        from collections import Counter
        c = Counter(seleccion.kind(why) for _, why in fotos)
        names = {k: many for k, _one, many in seleccion.KINDS}
        if len(fotos) < 2:
            return
        lab = QLabel("Elegir todas:", objectName="faint")
        self.kinds.addWidget(lab)
        for k, v in c.most_common():
            b = QPushButton(f"{names.get(k, 'otras').capitalize()} ({v})")
            b.clicked.connect(lambda _=False, k=k: self._pick_kind(k))
            self.kinds.addWidget(b)
        self.kinds.addStretch(1)

    def _pick_kind(self, k: str):
        """Elige todas las de un motivo y las SUMA a las que ya elegiste (15-dic-2026: antes soltaba las demás); si
        ya estaban todas elegidas, las quita."""
        self._touch()
        its = [self.grid.item(i) for i in range(self.grid.count())
               if seleccion.kind(self.grid.item(i).data(R_WHY) or "") == k]
        on = not all(it.isSelected() for it in its)
        self.grid.blockSignals(True)
        for it in its:
            it.setSelected(on)
        self.grid.blockSignals(False)
        self._sel_changed()

    def _set_thumb(self, i: int, img: QImage):
        """Llega una miniatura (por su NOMBRE: si ya recuperaste alguna, los números de fila cambiaron)."""
        if not 0 <= i < len(self.paths):
            return
        it = self.items.get(self.paths[i].name)
        if it is None:
            return
        pix = QPixmap.fromImage(img)
        it.setData(R_PIX, pix)
        it.setData(R_T, time.monotonic())
        if not self.fade.isActive():
            self.fade.start()

    def _fade_step(self):
        """Repinta mientras alguna miniatura está apareciendo; luego, quieto (sin gastar)."""
        now = time.monotonic()
        busy = False
        for it in self.items.values():
            t = it.data(R_T)
            if t is not None:
                if now - float(t) < FADE:
                    busy = True
                else:
                    it.setData(R_T, None)
        self.grid.viewport().update()
        if not busy:
            self.fade.stop()

    def _drop(self, names):
        """(14-dic-2026) Quita de la lista las que ya volvieron, sin rehacerla: antes se vaciaba entera, las
        miniaturas se volvían a cargar (todas en blanco un momento) y la lista saltaba arriba del todo."""
        bad = self.raw / self.bad_name
        for name in names:
            if (bad / name).exists():                   # (no se pudo mover: se queda)
                continue
            it = self.items.pop(name, None)
            if it is not None:
                self.grid.takeItem(self.grid.row(it))
        self._texts()

    def _sel_changed(self):
        self._touch()
        k = len(self.grid.selectedItems())
        n = self.grid.count()
        self.back.setEnabled(k > 0)
        self.back.setText(f"Recuperar {k}" if k else "Recuperar")
        self.all_btn.setEnabled(0 < n and k < n)
        self.none_btn.setEnabled(k > 0)
        if self.restored and not self.auto:
            self.msg.setText(f"✓  {self.restored} recuperada{'s' if self.restored != 1 else ''}: vuelve{'n' if self.restored != 1 else ''} "
                             "con las buenas.")

    def _restore(self):
        names = [it.data(R_NAME) for it in self.grid.selectedItems()]
        self.restored += seleccion.restore(self.raw, names, self.bad_name)
        self._drop(names)

    def _big(self, it: QListWidgetItem):
        """(7-dic-2026, «aplica todo», mejora 5) La apartada grande, al lado de la buena de su momento (la que se quedó),
        con su motivo y «Recuperar esta». (15-dic-2026) Ahí mismo se pasa a la siguiente (← →), se recupera con R y un
        clic la enseña al 100 % (las dos a la vez, en el mismo sitio): para ver si de verdad está movida."""
        self._touch()
        if preview_image(self.raw / self.bad_name / it.data(R_NAME), 64) is None:
            return
        b = _Big(self, it.data(R_NAME))
        b.exec()

    def _neighbour(self, name: str, step: int) -> str | None:
        """La de al lado en la lista (step −1/+1), None al llegar al final."""
        it = self.items.get(name)
        if it is None:
            return None
        k = self.grid.row(it) + step
        return self.grid.item(k).data(R_NAME) if 0 <= k < self.grid.count() else None

    def done(self, r):
        self.peek_timer.stop()
        self.peek.hide()
        t = getattr(self, "timer", None)
        if t is not None:
            t.stop()
        self.fade.stop()
        if self.worker:
            self.worker.stop = True
            self.worker.wait(3000)
        super().done(r)
