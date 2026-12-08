"""Ventana «Fotos malas»: ver lo que apartó la Selección IA (miniatura y motivo) y recuperar las que sí valen.

Recuperar = pasar la foto a «1 Original/Fotos buenas» (seleccion.restore). Al cerrar, RawFlow ofrece procesarlas
(«Procesar las recuperadas»): DxO, Imagen y Retouch4me SOLO con esas, y nunca se vuelven a apartar.
Las miniaturas salen de la vista previa JPEG que trae cada RAW (sin programas externos: vale en Mac y Windows).
"""
from __future__ import annotations

import mmap
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QBuffer, QByteArray, QSize, Qt, QThread, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QImageReader, QPixmap, QTransform
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout)

from . import seleccion
from . import theme as T

THUMB = 220

QSS = f"""
QDialog {{ background: {T.BG}; }}
QListWidget {{ background: {T.SURFACE}; color: {T.TEXT}; border: 1px solid {T.BORDER}; border-radius: 12px;
               padding: 8px; }}
QListWidget::item {{ border-radius: 8px; padding: 6px; }}
QListWidget::item:selected {{ background: {T.SURFACE_2}; border: 2px solid {T.ACCENT}; color: {T.TEXT}; }}
#primary {{ padding: 9px 22px; font-size: 14px; border-radius: 10px; }}
"""


def preview_image(path: Path, side: int = THUMB) -> Optional[QImage]:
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
    from . import seleccion_win as sw                  # (lectura del TIFF en Python puro: no necesita OpenCV)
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

    def __init__(self, paths: List[Path], parent=None):
        super().__init__(parent)
        self.paths = paths
        self.stop = False

    def run(self):
        for i, p in enumerate(self.paths):
            if self.stop:
                return
            img = preview_image(p)
            if img is not None:
                self.thumb.emit(i, img)


class MalasDialog(QDialog):
    """`auto`: segundos sin tocarla para que se cierre sola y el evento siga (29-nov-2026: se abre durante el evento,
    justo después de la Selección IA). Cada vez que la tocas, la cuenta vuelve a empezar. 0 = no se cierra sola."""
    AUTO = 120

    def __init__(self, event_dir: Optional[Path], parent=None, auto: int = 0, folder: Optional[Path] = None):
        """(7-dic-2026) folder: una carpeta del Modo selección (sus «Descartadas», también JPG) en vez de un evento."""
        super().__init__(parent)
        from . import core
        if folder is not None:
            from . import descartar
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

        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setIconSize(QSize(THUMB, THUMB))
        self.grid.setGridSize(QSize(THUMB + 24, THUMB + 84))
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setMovement(QListWidget.Movement.Static)
        self.grid.setWordWrap(True)
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.grid.itemSelectionChanged.connect(self._sel_changed)
        self.grid.itemDoubleClicked.connect(self._big)
        self.kinds = QHBoxLayout()                      # «Repetidas (33)», «Ojos cerrados (8)»…: elige todo el grupo
        self.kinds.setSpacing(8)
        lay.addLayout(self.kinds)
        lay.addWidget(self.grid, 1)

        row = QHBoxLayout()
        self.msg = QLabel("", objectName="faint")
        row.addWidget(self.msg, 1)
        close = QPushButton("Seguir con el evento" if auto else "Cerrar")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        self.back = QPushButton("Recuperar", objectName="primary")
        self.back.clicked.connect(self._restore)
        row.addWidget(self.back)
        lay.addLayout(row)
        self.worker: Optional[ThumbWorker] = None
        try:                                            # lo que vio la IA de cada apartada (7-dic-2026)
            self.ai = seleccion.ai_rows(self.raw)
        except Exception:  # noqa: BLE001
            self.ai = {}
        self._fill()
        if auto:
            from PySide6.QtCore import QTimer
            self.timer = QTimer(self, interval=1000, timeout=self._tick)
            self.timer.start()
            self._tick(first=True)

    def _ai(self, name: str):
        """Lo que vio la IA de esa foto. (7-dic-2026) Ya sin el RAW, la mala es su DNG de DxO: se busca por el nombre
        de la toma («IMG_1-DxO_….dng» → «IMG_1.CR2»)."""
        row = self.ai.get(name)
        if row is None and "-DxO" in name:
            from . import core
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

    def _fill(self):
        if self.worker:
            self.worker.stop = True
            self.worker.wait(3000)
        self.grid.clear()
        fotos = seleccion.bad_photos(self.raw, self.bad_name, self.exts)
        view = {p.name: seleccion.ai_view(self._ai(p.name), why) for p, why in fotos}
        fotos.sort(key=lambda t: -view[t[0].name][1])   # primero las dudosas (Gemma las ve buenas); luego, por nombre
        dudosas = sum(1 for v in view.values() if v[1] >= seleccion.GEMMA_DOUBT)
        self.paths = [p for p, _ in fotos]
        blank = QPixmap(THUMB, int(THUMB * 2 / 3))
        blank.fill(Qt.GlobalColor.transparent)
        for p, why in fotos:
            ia = view[p.name][0]
            k = seleccion.kind(why)
            k = next((one for kk, one, _m in seleccion.KINDS if kk == k), "") or why[:28]
            it = QListWidgetItem(QIcon(blank), f"{p.stem}\n{k}" + (f"\n{ia}" if ia else ""))
            it.setToolTip("\n".join(x for x in (p.name, why, ia) if x))
            if view[p.name][1] >= seleccion.GEMMA_DOUBT:
                it.setForeground(QColor(T.WARN))
            it.setData(Qt.ItemDataRole.UserRole, p.name)
            it.setData(Qt.ItemDataRole.UserRole + 1, why)
            it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            self.grid.addItem(it)
        n = len(fotos)
        self._fill_kinds(fotos)
        if self.sitio:
            self.intro.setText(
                (f"{n} foto{'s' if n != 1 else ''} en «{self.raw.name}/{self.bad_name}» (ninguna se borró). Elige las "
                 "que sí valen y pulsa «Recuperar»: vuelven a su carpeta y no se vuelven a apartar. Doble clic: la "
                 "ves grande junto a la buena de su momento." + self._doubt_text(dudosas)) if n else
                f"No queda ninguna foto en «{self.bad_name}».")
        else:
            self.intro.setText(
                (f"{n} foto{'s' if n != 1 else ''} apartada{'s' if n != 1 else ''} en «1 Original/Fotos malas» (ninguna se "
                 "borró). Elige las que sí valen y pulsa «Recuperar»: pasan a «Fotos buenas», RawFlow las procesa y no "
                 "las vuelve a apartar. Doble clic: la ves grande junto a la buena de su momento."
                 + self._doubt_text(dudosas)) if n else
                "No queda ninguna foto en «Fotos malas».")
        self._sel_changed()
        if self.paths:
            self.worker = ThumbWorker(list(self.paths), self)
            self.worker.thumb.connect(self._set_thumb)
            self.worker.start()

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
        """Elige todas las de un motivo (luego «Recuperar» las devuelve todas)."""
        self._touch()
        self.grid.clearSelection()
        for i in range(self.grid.count()):
            it = self.grid.item(i)
            if seleccion.kind(it.data(Qt.ItemDataRole.UserRole + 1) or "") == k:
                it.setSelected(True)

    def _set_thumb(self, i: int, img: QImage):
        it = self.grid.item(i)
        if it is not None:
            it.setIcon(QIcon(QPixmap.fromImage(img)))

    def _sel_changed(self):
        self._touch()
        k = len(self.grid.selectedItems())
        self.back.setEnabled(k > 0)
        self.back.setText(f"Recuperar {k}" if k else "Recuperar")
        if self.restored and not self.auto:
            self.msg.setText(f"✓  {self.restored} recuperada{'s' if self.restored != 1 else ''} en «Fotos buenas».")

    def _restore(self):
        names = [it.data(Qt.ItemDataRole.UserRole) for it in self.grid.selectedItems()]
        self.restored += seleccion.restore(self.raw, names, self.bad_name)
        self._fill()

    def _big(self, it: QListWidgetItem):
        """(7-dic-2026, «aplica todo», mejora 5) La apartada grande, al lado de la buena de su momento (la que se quedó),
        con su motivo y «Recuperar esta»."""
        self._touch()
        name = it.data(Qt.ItemDataRole.UserRole)
        why = it.data(Qt.ItemDataRole.UserRole + 1) or ""
        p = self.raw / self.bad_name / name
        img = preview_image(p, 1400)
        if img is None:
            return
        try:
            mate = seleccion.kept_partner(self.raw, p, why, self.bad_name, self.exts)
        except OSError:
            mate = None
        img2 = preview_image(mate, 1400) if mate is not None else None
        d = QDialog(self)
        d.setWindowTitle(f"{p.name} · {why}" if why else p.name)
        d.setStyleSheet(QSS)
        v = QVBoxLayout(d)
        v.setContentsMargins(20, 18, 20, 16)
        scr = self.screen().availableGeometry() if self.screen() else None
        w = (min(1700, scr.width() - 120) if scr else 1500) // (2 if img2 is not None else 1) - 20
        h = (min(900, scr.height() - 220) if scr else 800)
        fila = QHBoxLayout()
        for im, titulo in ((img, f"Apartada · {p.stem}"), (img2, f"Se quedó · {mate.stem}" if mate else "")):
            if im is None:
                continue
            col = QVBoxLayout()
            col.addWidget(QLabel(titulo, objectName="sectionTitle"))
            lab = QLabel()
            lab.setPixmap(QPixmap.fromImage(im).scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio,
                                                       Qt.TransformationMode.SmoothTransformation))
            col.addWidget(lab, 1)
            fila.addLayout(col)
        v.addLayout(fila, 1)
        pie = QHBoxLayout()
        ia = seleccion.ai_view(self._ai(name), why)[0]
        txt = QLabel(" · ".join(x for x in (why, ia) if x), objectName="muted")
        txt.setWordWrap(True)
        pie.addWidget(txt, 1)
        cerrar = QPushButton("Cerrar")
        cerrar.clicked.connect(d.reject)
        pie.addWidget(cerrar)
        volver = QPushButton("Recuperar esta", objectName="primary")
        volver.clicked.connect(d.accept)
        pie.addWidget(volver)
        v.addLayout(pie)
        if d.exec() == QDialog.DialogCode.Accepted:
            self.restored += seleccion.restore(self.raw, [name], self.bad_name)
            self._fill()

    def done(self, r):
        t = getattr(self, "timer", None)
        if t is not None:
            t.stop()
        if self.worker:
            self.worker.stop = True
            self.worker.wait(3000)
        super().done(r)
