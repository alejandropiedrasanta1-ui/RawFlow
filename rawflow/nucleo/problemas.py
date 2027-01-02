"""Registro de problemas (27-nov-2026, a petición): cada reintento, fallo, aviso o captura de fallo de un paso se
apunta también en «problemas.log» (junto a registro.log) con el evento y el paso, y un icono abajo a la derecha de
la ventana de RawFlow lo enseña, con cuántos hay sin ver. Así se ve de un vistazo qué falló y se puede copiar para
arreglarlo, sin buscar en las miles de líneas del registro."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QRect, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QDialog, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QPushButton,
                               QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

from rawflow import theme as T

MAX_BYTES = 1_000_000

# lo que cuenta como problema (en el texto tal como va al registro)
_START = ("Se trabó", "⚠", "=== FIN ERROR", "✗")
_HAS = ("(captura del fallo:", "lo repito aquí", "no salió", "reintento", "vuelvo a pedirlo", "no se abrió",
        "Windows no deja", "No consigo", "no consigo", "bloqueada o apagada", "lo preparado antes no sirve",
        "Reparando…", "] error", "no se pegó", "no se aplicó")


REPEAT_S = 3600.0      # (16-dic-2026) el mismo aviso «⚠» en el mismo evento y paso, una vez por hora


def is_capture(line: str) -> bool:
    """¿Es la línea «(captura del fallo: …)»? Acompaña al problema de al lado (no es otro problema): no se cuenta."""
    return "(captura del fallo:" in line


def count(lines: list[str]) -> int:
    """(16-dic-2026, el usuario veía «44» tras un evento que acabó bien) Cuántos problemas hay en esas líneas: las de
    «captura del fallo» van con el problema de al lado y no suman (eran 15 de los 44)."""
    return sum(1 for x in lines if not is_capture(x))


def _same_key(text: str) -> str:
    """El aviso sin sus números («quedan 7.3 GB libres» = «quedan 2.0 GB libres»): para no repetirlo."""
    return re.sub(r"\d+(?:[.,]\d+)?", "#", text)


def is_problem(text: str) -> bool:
    t = text.strip().lstrip("·").strip()
    # (23-dic-2026) ni la línea fija «↻ REINTENTO | …» (su aviso es «Se trabó…»: si la causa decía «reintento», contaba
    # dos veces y el panel ponía «3 reintentos» con 2) ni el «Resumen: … · sin reintentos» de un evento que acabó bien
    if not t or t.startswith(("=== FIN OK", "↻ REINTENTO", "Resumen:")):
        return False
    return t.startswith(_START) or any(k in t for k in _HAS)


class Recorder:
    """Lo usa MainWindow._log: sabe el evento y el paso en marcha para que cada problema diga dónde fue."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.event = ""
        self.step = ""
        self._said: dict = {}            # (evento, paso, aviso sin números) → cuándo se apuntó

    def feed(self, text: str) -> None:
        t = text.strip()
        if t.startswith("=== EVENTO"):
            self.event = Path(t[len("=== EVENTO"):].split("  (")[0].strip()).name
            self.step = ""
        elif t.startswith("[paso ") and "]" in t:
            self.step = t[1:t.index("]")]
        if not is_problem(text):
            return
        if t.lstrip("·").strip().startswith("⚠"):
            # 16-dic-2026: «DaVinci Resolve está usando la tarjeta gráfica (quedan 7.3 GB libres)…» salía 8 veces en
            # la misma boda (cada vez que se volvía a medir). El mismo aviso, en el mismo evento y paso: una por hora.
            k = (self.event, self.step, _same_key(t))
            now = time.time()
            if now - self._said.get(k, -1e9) < REPEAT_S:
                return
            self._said[k] = now
        where = " · ".join(x for x in (self.event, self.step) if x)
        line = time.strftime("%Y-%m-%d %H:%M:%S") + "  " + (f"[{where}]  " if where else "") + t.lstrip("·").strip()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size > MAX_BYTES:
                self.path.replace(self.path.with_suffix(".anterior.log"))
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass


def seed(path: Path, log_path: Path) -> bool:
    """Primera vez (no hay problemas.log): se llena con los problemas que ya estaban en registro.log, con su hora."""
    path, log_path = Path(path), Path(log_path)
    if path.exists() or not log_path.exists():
        return False
    r = Recorder(path)
    out = []
    try:
        for raw in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
            stamp, text = raw[:19], raw[21:]
            before = r.path
            r.path = Path(os.devnull)                # solo para seguir evento y paso
            r.feed(text)
            r.path = before
            if is_problem(text):
                where = " · ".join(x for x in (r.event, r.step) if x)
                out.append(stamp + "  " + (f"[{where}]  " if where else "") + text.strip().lstrip("·").strip())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(x + "\n" for x in out[-2000:]), encoding="utf-8")
        return True
    except OSError:
        return False


def read_lines(path: Path) -> list[str]:
    try:
        return [x for x in Path(path).read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
    except OSError:
        return []


def reveal(p: Path) -> None:
    """Enseña el archivo seleccionado en el Explorador / Finder."""
    try:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(p)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(p)])
        else:
            _open_path(p.parent)
    except Exception:  # noqa: BLE001
        pass


def make_report(parent=None, dest=None) -> Path | None:
    """Crea el informe para soporte (informe.py), lo enseña y devuelve su ruta (None si no se pudo)."""
    from rawflow import informe
    settings = getattr(parent, "settings", None)
    if settings is None and parent is not None and parent.parent() is not None:
        settings = getattr(parent.parent(), "settings", None)
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        p = informe.build(dest=dest, settings=settings)
    except Exception:  # noqa: BLE001
        return None
    finally:
        QApplication.restoreOverrideCursor()
    if os.environ.get("RAWFLOW_SIN_APPS") != "1":
        reveal(p)
    return p


def copy_report(parent=None) -> int:
    """(5.00) Copia el reporte en TEXTO (informe.copy_text) para pegarlo en el chat; también queda en
    «Reporte RawFlow.txt» junto al registro. Devuelve cuántos caracteres se copiaron (0 si no se pudo)."""
    from rawflow import informe
    settings = getattr(parent, "settings", None)
    if settings is None and parent is not None and parent.parent() is not None:
        settings = getattr(parent.parent(), "settings", None)
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        text = informe.copy_text(settings)
        QApplication.clipboard().setText(text)
        try:
            (informe.data_dir() / "Reporte RawFlow.txt").write_text(text, encoding="utf-8")
        except OSError:
            pass
        return len(text)
    except Exception:  # noqa: BLE001
        return 0
    finally:
        QApplication.restoreOverrideCursor()


def _open_path(p: Path) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(str(p))                     # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
    except Exception:  # noqa: BLE001
        pass


class ProblemsButton(QWidget):
    """Icono redondo abajo a la derecha: triángulo de aviso y, si hay problemas sin ver, su número en rojo."""
    clicked = Signal()
    SIZE = 44

    def __init__(self, path: Path, settings, parent=None):
        super().__init__(parent)
        self.path, self.settings = Path(path), settings
        self.total, self.unseen, self._hover = 0, 0, False
        self.setFixedSize(self.SIZE + 14, self.SIZE + 10)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Problemas: reintentos y fallos de los pasos")
        self._size = -1
        self._size_seen = False                     # (la primera lectura, al abrir, no salta)
        self._pop = 1.0
        self._timer = QTimer(self, interval=2000, timeout=self.refresh)
        self._timer.start()
        self.refresh()

    def refresh(self) -> None:
        try:
            size = self.path.stat().st_size if self.path.exists() else 0
        except OSError:
            size = 0
        if size == self._size:
            return
        self._size = size
        self.total = count(read_lines(self.path))
        seen = int(self.settings.value("problemas_vistos", 0) or 0)
        if seen > self.total:                        # el archivo se rotó o se vació
            seen = 0
            self.settings.setValue("problemas_vistos", 0)
        before = self.unseen
        self.unseen = self.total - seen
        if self.unseen > before and before >= 0 and self._size_seen:
            self._jump()                            # (20-dic-2026, MEJORAS-400 nº 66) el contador salta al sumar uno
        self._size_seen = True
        self.setToolTip(f"Problemas: {self.unseen} sin ver de {self.total}" if self.total else
                        "Problemas: ninguno por ahora")
        self.update()

    def _jump(self) -> None:
        """(nº 66) La pastilla roja crece un 35 % y vuelve (300 ms). Sin animaciones, no."""
        if not T.decorative():
            return
        import math
        from PySide6.QtCore import QVariantAnimation
        a = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=300)

        def step(v):
            self._pop = 1.0 + 0.35 * math.sin(float(v) * math.pi)
            self.update()
        a.valueChanged.connect(step)
        a.finished.connect(lambda: (setattr(self, "_pop", 1.0), self.update()))
        self._pop_a = a
        a.start()

    def mark_seen(self) -> None:
        self.settings.setValue("problemas_vistos", self.total)
        self.unseen = 0
        self.update()

    def enterEvent(self, e):  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, e):  # noqa: N802
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        d = self.SIZE
        c = QRectF(4, 6, d, d)
        p.setPen(QPen(QColor(T.BORDER_HI if self._hover else T.BORDER), 1))
        p.setBrush(QColor(T.SURFACE_2 if self._hover else T.SURFACE))
        p.drawEllipse(c)
        col = QColor(T.DANGER if self.unseen else T.MUTED)
        cx, cy = c.center().x(), c.center().y()
        tri = QPainterPath()
        tri.moveTo(cx, cy - 10)
        tri.lineTo(cx + 11, cy + 9)
        tri.lineTo(cx - 11, cy + 9)
        tri.closeSubpath()
        p.setPen(QPen(col, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(tri)
        p.drawLine(int(cx), int(cy - 3), int(cx), int(cy + 3))
        p.drawPoint(int(cx), int(cy + 6))
        if self.unseen:
            txt = str(self.unseen) if self.unseen < 100 else "99+"
            f = QFont(self.font())
            f.setPixelSize(11)
            f.setBold(True)
            p.setFont(f)
            w = max(18, p.fontMetrics().horizontalAdvance(txt) + 10)
            r = QRectF(self.width() - w - 1, 1, w, 18)
            if self._pop != 1.0:                     # (nº 66) el salto, desde su centro
                c0 = r.center()
                r = QRectF(c0.x() - w * self._pop / 2, c0.y() - 9 * self._pop, w * self._pop, 18 * self._pop)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(T.DANGER))
            p.drawRoundedRect(r, 9, 9)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, txt)
        p.end()


# ---------------------------------------------------------------------------------------------- ventana «Problemas»
# 30-nov-2026 (a petición): más clara. Cada problema es una fila con su tipo (Error / Reintento / Aviso / Captura),
# la hora, el paso y el texto limpio; agrupados por evento; filtros por tipo y buscador; y «Limpiar registro…».

_MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
_RETRY_RE = re.compile(r"Se trabó \((.*)\)\.?\s*Reparando(?:…|\.\.\.)?\s*intento (\d+) de (\d+)", re.S)
WARN = "#FFB547"
INFO = "#7AB8FF"
KINDS = {                                    # tipo: (etiqueta, color)
    "error": ("Error", T.DANGER),
    "retry": ("Reintento", WARN),
    "warn": ("Aviso", INFO),
    "shot": ("Captura", T.MUTED),
}
_FILTERS = (("all", "Todo"), ("error", "Errores"), ("retry", "Reintentos"), ("warn", "Avisos"), ("shot", "Capturas"))
R_KIND, R_DATA, R_SHOT = Qt.ItemDataRole.UserRole, Qt.ItemDataRole.UserRole + 1, Qt.ItemDataRole.UserRole + 2
_SHOT_EXT = (".png", ".jpg", ".jpeg", ".txt", ".mp4")   # (21-dic-2026) también los videos del fallo (envivo)
_SHOT_SUBDIRS = ("pasos",)   # (21-dic-2026) las capturas de cada paso (save_step_shot); «programas» (informes de lo
                             # que se desinstaló) se queda: es el registro de qué se borró del equipo


def shot_files(diag_dir: Path):
    """Las capturas y videos de diagnóstico que «Limpiar registro» puede borrar (los de «diagnostico» y los de cada
    paso en «diagnostico/pasos»). Antes se quedaban los .mp4 y las de cada paso."""
    diag_dir = Path(diag_dir)
    out = []
    for d in (diag_dir, *(diag_dir / x for x in _SHOT_SUBDIRS)):
        try:
            out += [f for f in d.iterdir() if f.is_file() and f.suffix.lower() in _SHOT_EXT]
        except OSError:
            pass
    return out


def parse(line: str) -> dict:
    """«2026-11-30 04:12:23  [30 nov 2026 · paso 4 Imagen AI]  texto» → sus partes, el tipo y el texto limpio."""
    stamp, rest = line[:19], line[19:].strip()
    where = ""
    if rest.startswith("[") and "]" in rest:
        where, rest = rest[1:rest.index("]")], rest[rest.index("]") + 1:].strip()
    event, _, step = where.partition(" · ")
    if not step and event.startswith("paso "):
        event, step = "", event
    kind, msg, extra, shot = "warn", rest, "", ""
    if rest.startswith("=== FIN ERROR"):
        kind, msg = "error", rest.split(":", 1)[1].strip() if ":" in rest else "El evento terminó con error"
        extra = "el evento se paró aquí"
    elif rest.startswith("[paso") and rest.endswith("] error"):
        kind, msg = "error", "El paso terminó con error"
    elif rest.startswith("✗"):
        kind, msg = "error", rest[1:].strip()
    elif "captura del fallo:" in rest:
        kind = "shot"
        shot = rest.split("captura del fallo:", 1)[1].strip().split(" ")[0]
        msg, extra = "Captura de la pantalla en el momento del fallo", shot
    elif (rest.startswith("Se trabó") or "Reparando" in rest or "reintento" in rest.lower() or "lo repito" in rest
          or "otra vez" in rest or "vuelvo a pedirlo" in rest):
        kind = "retry"
        m = _RETRY_RE.match(rest)
        if m:
            msg, extra = m.group(1).strip(), f"intento {m.group(2)} de {m.group(3)}"
    elif rest.startswith("⚠"):
        msg = rest.lstrip("⚠").strip()
    msg = msg.strip()
    if msg.startswith("(") and msg.endswith(")"):
        msg = msg[1:-1].strip()
    if msg[:1].islower():
        msg = msg[0].upper() + msg[1:]
    try:
        y, mo, d = int(stamp[:4]), int(stamp[5:7]), int(stamp[8:10])
        date = f"{d} {_MESES[mo - 1]}" + ("" if y == time.localtime().tm_year else f" {y}")
    except (ValueError, IndexError):
        date = stamp[:10]
    return {"stamp": stamp, "time": stamp[11:19], "date": date, "event": event, "step": step, "kind": kind,
            "msg": msg, "extra": extra, "shot": shot, "raw": line}


def clear_all(path: Path, log_path: Path, diag_dir: Path, shots: bool = True) -> int:
    """«Limpiar registro»: vacía problemas.log y registro.log (no se borran: si faltara problemas.log, seed() lo
    volvería a llenar con lo de registro.log), borra sus copias «.anterior.log» y, si se pide, las capturas de
    «diagnostico». Las fotos, los eventos y los ajustes no se tocan. Devuelve cuántas capturas se borraron."""
    path, log_path, diag_dir = Path(path), Path(log_path), Path(diag_dir)
    for f in (path, log_path):
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("", encoding="utf-8")
        except OSError:
            pass
        try:
            f.with_suffix(".anterior.log").unlink(missing_ok=True)
        except OSError:
            pass
    n = 0
    if shots and diag_dir.is_dir():
        for f in shot_files(diag_dir):
            try:
                f.unlink()
                n += 1
            except OSError:
                pass
    return n


def _tint(color: str, alpha: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(alpha)
    return c


class _RowDelegate(QStyledItemDelegate):
    """Pinta las filas: barra de color, hora y fecha, etiqueta del tipo, paso, texto y «Ver captura»."""
    PAD, TIME_W, SHOT_W = 14, 92, 118

    def __init__(self, view: QListWidget, open_shot):
        super().__init__(view)
        self.view, self.open_shot = view, open_shot
        base = QFont(view.font())
        self.f_msg = QFont(base)
        self.f_msg.setPixelSize(13)
        self.f_time = QFont(base)
        self.f_time.setPixelSize(13)
        self.f_time.setWeight(QFont.Weight.DemiBold)
        self.f_small = QFont(base)
        self.f_small.setPixelSize(11)
        self.f_badge = QFont(base)
        self.f_badge.setPixelSize(10)
        self.f_badge.setWeight(QFont.Weight.Bold)
        self.f_badge.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.6)
        self.f_head = QFont(base)
        self.f_head.setPixelSize(14)
        self.f_head.setWeight(QFont.Weight.Bold)

    def _msg_rect(self, r: QRect, d: dict) -> QRect:
        x0 = r.x() + self.PAD + self.TIME_W
        right = r.right() - self.PAD - (self.SHOT_W if d.get("shot") else 0)
        return QRect(x0, r.y() + 36, max(120, right - x0), 10_000)

    def _shot_rect(self, r: QRect) -> QRect:
        return QRect(r.right() - self.PAD - self.SHOT_W + 14, r.y() + (r.height() - 28) // 2, self.SHOT_W - 14, 28)

    def sizeHint(self, option, index):  # noqa: N802
        w = self.view.viewport().width()
        if index.data(R_KIND) == "header":
            return QSize(w, 48 if index.row() else 34)
        d = index.data(R_DATA) or {}
        mr = self._msg_rect(QRect(0, 0, w, 100), d)
        h = QFontMetrics(self.f_msg).boundingRect(mr, int(Qt.TextFlag.TextWordWrap), d.get("msg", "")).height()
        return QSize(w, max(66, 36 + h + 16))

    def paint(self, p: QPainter, option, index):
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = option.rect
        if index.data(R_KIND) == "header":
            self._paint_header(p, r, index.data(R_DATA) or {})
            p.restore()
            return
        d = index.data(R_DATA) or {}
        label, col = KINDS.get(d.get("kind"), KINDS["warn"])
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        sel = bool(option.state & QStyle.StateFlag.State_Selected)
        card = QRectF(r.adjusted(1, 3, -1, -3))
        p.setPen(QPen(QColor(T.BORDER_HI if (hover or sel) else T.BORDER), 1))
        p.setBrush(QColor(T.SURFACE_2 if (hover or sel) else T.SURFACE))
        p.drawRoundedRect(card, 10, 10)
        p.setPen(Qt.PenStyle.NoPen)                                   # barra de color a la izquierda
        p.setBrush(QColor(col))
        p.drawRoundedRect(QRectF(card.x() + 7, card.y() + 11, 3, card.height() - 22), 1.5, 1.5)
        x = r.x() + self.PAD + 8                                      # hora y fecha
        p.setFont(self.f_time)
        p.setPen(QColor(T.TEXT))
        p.drawText(QRect(x, r.y() + 12, self.TIME_W, 18), int(Qt.AlignmentFlag.AlignLeft), d.get("time", ""))
        p.setFont(self.f_small)
        p.setPen(QColor(T.FAINT))
        p.drawText(QRect(x, r.y() + 32, self.TIME_W, 16), int(Qt.AlignmentFlag.AlignLeft), d.get("date", ""))
        x0 = r.x() + self.PAD + self.TIME_W                           # tipo · paso · detalle
        p.setFont(self.f_badge)
        bw = QFontMetrics(self.f_badge).horizontalAdvance(label.upper()) + 18
        badge = QRectF(x0, r.y() + 12, bw, 18)
        p.setPen(QPen(_tint(col, 0.45), 1))
        p.setBrush(_tint(col, 0.12))
        p.drawRoundedRect(badge, 9, 9)
        p.setPen(QColor(col))
        p.drawText(badge, int(Qt.AlignmentFlag.AlignCenter), label.upper())
        meta = " · ".join(x for x in (d.get("step", ""), d.get("extra", "") if d.get("kind") != "shot" else "") if x)
        if meta:
            p.setFont(self.f_small)
            p.setPen(QColor(T.MUTED))
            mw = max(10, r.right() - self.PAD - (self.SHOT_W if d.get("shot") else 0) - int(badge.right()) - 10)
            p.drawText(QRect(int(badge.right()) + 10, r.y() + 12, mw, 18),
                       int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                       QFontMetrics(self.f_small).elidedText(meta, Qt.TextElideMode.ElideRight, mw))
        p.setFont(self.f_msg)                                         # texto
        p.setPen(QColor(T.TEXT if d.get("kind") != "shot" else T.MUTED))
        mr = self._msg_rect(r, d)
        p.drawText(QRect(mr.x(), mr.y(), mr.width(), max(10, r.bottom() - mr.y())), int(Qt.TextFlag.TextWordWrap),
                   d.get("msg", ""))
        if d.get("shot"):                                             # «Ver captura»
            sr = QRectF(self._shot_rect(r))
            ok = bool(index.data(R_SHOT))
            p.setPen(QPen(QColor(T.BORDER_HI if ok else T.BORDER), 1))
            p.setBrush(QColor("#2A2F3B" if (ok and hover) else T.SURFACE_2))
            p.drawRoundedRect(sr, 8, 8)
            p.setFont(self.f_small)
            p.setPen(QColor(T.TEXT if ok else T.FAINT))
            p.drawText(sr, int(Qt.AlignmentFlag.AlignCenter), "Ver captura" if ok else "Ya no está")
        p.restore()

    def _paint_header(self, p: QPainter, r: QRect, d: dict):
        y = r.bottom() - 26
        p.setFont(self.f_head)
        p.setPen(QColor(T.TEXT))
        title = d.get("event") or "Sin evento"
        tw = QFontMetrics(self.f_head).horizontalAdvance(title)
        p.drawText(QRect(r.x() + 4, y, tw + 4, 22), int(Qt.AlignmentFlag.AlignVCenter), title)
        p.setFont(self.f_small)
        p.setPen(QColor(T.FAINT))
        p.drawText(QRect(r.x() + tw + 18, y, max(10, r.width() - tw - 22), 22), int(Qt.AlignmentFlag.AlignVCenter),
                   d.get("summary", ""))

    def editorEvent(self, event, model, option, index):  # noqa: N802
        if (event.type() == QEvent.Type.MouseButtonRelease and index.data(R_KIND) != "header"
                and index.data(R_SHOT) and self._shot_rect(option.rect).contains(event.position().toPoint())):
            self.open_shot(index.data(R_SHOT))
            return True
        return super().editorEvent(event, model, option, index)


class _ConfirmClear(QDialog):
    """Confirmación de «Limpiar registro…»: qué se vacía, que no se deshace y que las fotos no se tocan."""

    def __init__(self, n_problems: int, n_shots: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Limpiar registro")
        self.setStyleSheet(f"QDialog {{ background: {T.SURFACE}; }}")
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 24, 26, 20)
        lay.setSpacing(10)
        t = QLabel("¿Limpiar el registro completo?")
        t.setStyleSheet(f"font-size: 17px; font-weight: 700; color: {T.TEXT};")
        lay.addWidget(t)
        b = QLabel(f"Se vacían la lista de problemas ({n_problems}) y el registro completo (registro.log). "
                   "No se puede deshacer.<br><br>Tus fotos, tus eventos y tus ajustes no se tocan.")
        b.setWordWrap(True)
        b.setStyleSheet(f"color: {T.MUTED}; font-size: 13px;")
        lay.addWidget(b)
        self.shots = QCheckBox(f"Borrar también las capturas y videos de diagnóstico ({n_shots})")
        self.shots.setChecked(n_shots > 0)
        self.shots.setEnabled(n_shots > 0)
        lay.addSpacing(4)
        lay.addWidget(self.shots)
        lay.addSpacing(12)
        row = QHBoxLayout()
        row.addStretch(1)
        no = QPushButton("Cancelar")
        no.clicked.connect(self.reject)
        yes = QPushButton("Limpiar todo")
        yes.setStyleSheet(f"QPushButton {{ background: {T.DANGER}; color: #1A0A0A; border: none; font-weight: 700;"
                          f" padding: 9px 18px; border-radius: 10px; }} QPushButton:hover {{ background: #FF8585; }}")
        yes.clicked.connect(self.accept)
        row.addWidget(no)
        row.addWidget(yes)
        lay.addLayout(row)
        no.setDefault(True)
        no.setFocus()


class ProblemsDialog(QDialog):
    """Lista de problemas (lo más nuevo arriba, agrupado por evento). Filtros por tipo y buscador; «Ver captura»
    (o doble clic) abre la captura del fallo; «Copiar» deja lo que se ve en el portapapeles; «Limpiar registro…»
    lo vacía todo tras confirmarlo."""

    def __init__(self, path: Path, log_path: Path, diag_dir: Path, parent=None):
        super().__init__(parent)
        self.path, self.log_path, self.diag_dir = Path(path), Path(log_path), Path(diag_dir)
        self.lines: list[str] = []
        self.kind = "all"
        self.setWindowTitle("RawFlow · Problemas")
        self.resize(1020, 660)
        self.setMinimumSize(660, 440)
        self.setStyleSheet(
            f"QDialog {{ background: {T.BG}; }}"
            f"QListWidget {{ background: transparent; border: none; }}"
            f"QListWidget::item {{ border: none; background: transparent; }}"
            f"QLineEdit#search {{ font-size: 13px; padding: 7px 12px; border-radius: 14px; min-width: 240px; }}"
            f"#danger {{ background: transparent; border: 1px solid rgba(255,107,107,0.4); color: {T.DANGER}; }}"
            f"#danger:hover {{ background: rgba(255,107,107,0.10); border-color: rgba(255,107,107,0.7); }}"
            f"#danger:disabled {{ color: {T.FAINT}; border-color: {T.BORDER}; }}"
            # (4-dic-2026) del alto de los demás botones de la fila: con el «primary» grande salía cortado
            f"#primary {{ padding: 7px 16px; font-size: 13px; border-radius: 10px; }}"
            # (1-ene-2027) con la nueva, como las demás: pastillas enteras y sin rayas ni bordes sueltos
            + ("" if not T.NUEVA else f"#primary {{ border-radius: 15px; }} #danger {{ background: {T.SURFACE_2}; border: none; }}"
               f"#danger:hover {{ background: rgba(255,107,107,0.16); }} #danger:disabled {{ background: {T.SURFACE}; color: {T.FAINT}; }}"))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(14)

        top = QHBoxLayout()
        tl = QVBoxLayout()
        tl.setSpacing(2)
        title = QLabel("Problemas")
        title.setStyleSheet(f"font-size: {22 if T.NUEVA else 20}px; font-weight: {500 if T.NUEVA else 800}; color: {T.TEXT};")
        self.head = QLabel()
        self.head.setStyleSheet(f"color: {T.MUTED}; font-size: 13px;")
        tl.addWidget(title)
        tl.addWidget(self.head)
        top.addLayout(tl, 1)
        self.search = QLineEdit(objectName="search")
        self.search.setPlaceholderText("Buscar")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        top.addWidget(self.search, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addLayout(top)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.chips = {}
        for key, txt in _FILTERS:
            b = QPushButton(txt, objectName="chipButton")
            b.setCheckable(True)
            b.setFixedHeight(28)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._set_kind(k))
            self.group.addButton(b)
            self.chips[key] = (b, txt)
            chips.addWidget(b)
        self.chips["all"][0].setChecked(True)
        chips.addStretch(1)
        lay.addLayout(chips)

        self.list = QListWidget()
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.verticalScrollBar().setSingleStep(20)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setMouseTracking(True)
        self.list.setItemDelegate(_RowDelegate(self.list, lambda p: _open_path(Path(p))))
        self.list.itemDoubleClicked.connect(self._open_item)
        lay.addWidget(self.list, 1)
        self.empty = QLabel()
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet(f"color: {T.MUTED}; font-size: 14px; background: {T.SURFACE};"
                                 + ("border: none; border-radius: 22px; padding: 40px;" if T.NUEVA else f" border: 1px dashed {T.BORDER}; border-radius: 14px; padding: 40px;"))
        lay.addWidget(self.empty, 1)

        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {T.BORDER if not T.NUEVA else 'transparent'};")
        lay.addWidget(line)
        row = QHBoxLayout()
        row.setSpacing(8)
        # (4-dic-2026) un .zip con todo lo necesario para arreglar un fallo sin estar delante (ver informe.py)
        self.report_btn = QPushButton("Informe .zip", objectName="primary")
        from rawflow import informe
        self.report_btn.setToolTip(f"Un .zip {informe.donde()} con todo lo necesario para arreglarlo (sin fotos ni claves)")
        self.report_btn.clicked.connect(self._report)
        row.addWidget(self.report_btn)
        self.copy_btn = QPushButton("Copiar todo")
        self.copy_btn.clicked.connect(self._copy)
        row.addWidget(self.copy_btn)
        self.copy_rep_btn = QPushButton("Copiar reporte")       # (5.00) texto listo para pegar en el chat
        self.copy_rep_btn.setToolTip("En texto, para pegarlo en el chat con quien te ayuda (sin fotos ni claves)")
        self.copy_rep_btn.clicked.connect(self._copy_report)
        row.addWidget(self.copy_rep_btn)
        # (16-dic-2026) sin «Abrir capturas» ni «Abrir registro completo»: el usuario los pidió fuera
        self.copied = QLabel("")
        self.copied.setStyleSheet(f"color: {T.OK}; padding-left: 6px;")
        row.addWidget(self.copied)
        row.addStretch(1)
        self.clear_btn = QPushButton("Limpiar…", objectName="danger")
        self.clear_btn.setToolTip("Vacía la lista de problemas y el registro completo (pide confirmación)")
        self.clear_btn.clicked.connect(self._clear)
        row.addWidget(self.clear_btn)
        close = QPushButton("Cerrar")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)
        for i in range(row.count()):               # ningún botón se recorta («r informe para sop» a 900 px)
            b = row.itemAt(i).widget()
            if isinstance(b, QPushButton):
                b.setMinimumWidth(b.sizeHint().width())
        self.setMinimumWidth(max(660, lay.totalMinimumSize().width()))
        self.reload()
        self.list.setFocus()                       # (el buscador no se enciende solo al abrir)

    # ---- datos
    def reload(self) -> None:
        self.lines = read_lines(self.path)
        rows = [parse(x) for x in self.lines]
        counts = {k: sum(1 for d in rows if d["kind"] == k) for k in KINDS}
        n = len(rows)
        if n:
            last = rows[-1]
            ne = counts["error"]
            self.head.setText(f"{n} registrado{'s' if n != 1 else ''} · el último: {last['date']}, {last['time'][:5]}"
                              + (f" · {ne} error{'es' if ne != 1 else ''}" if ne else ""))
        else:
            self.head.setText("Nada registrado")
        for key, (b, txt) in self.chips.items():
            c = n if key == "all" else counts.get(key, 0)
            b.setText(f"{txt}  {c}")
            if key == "error":
                b.setProperty("tone", "bad" if c else "")
                b.style().unpolish(b)
                b.style().polish(b)
        self.list.clear()
        groups: list[tuple] = []                   # (evento, [filas]): lo más nuevo arriba
        for d in reversed(rows):
            if not groups or groups[-1][0] != d["event"]:
                groups.append((d["event"], []))
            groups[-1][1].append(d)
        for ev, ds in groups:
            h = QListWidgetItem()
            h.setFlags(Qt.ItemFlag.NoItemFlags)
            ne = sum(1 for d in ds if d["kind"] == "error")
            span = ds[0]["date"] if ds[-1]["date"] == ds[0]["date"] else f"{ds[-1]['date']} – {ds[0]['date']}"
            h.setData(R_KIND, "header")
            h.setData(R_DATA, {"event": ev, "summary": f"{len(ds)} problema{'s' if len(ds) != 1 else ''}"
                               + (f" · {ne} error{'es' if ne != 1 else ''}" if ne else "") + f" · {span}"})
            self.list.addItem(h)
            for d in ds:
                it = QListWidgetItem()
                it.setData(R_KIND, d["kind"])
                it.setData(R_DATA, d)
                shot = self._shot_path(d["shot"])
                if shot:
                    it.setData(R_SHOT, str(shot))
                it.setToolTip(d["raw"])
                self.list.addItem(it)
        self.clear_btn.setEnabled(bool(n) or self._n_shots() > 0)
        self._apply_filter()

    def _shot_path(self, name: str):
        if not name:
            return None
        p = self.diag_dir / name
        return p if p.exists() else None

    def _n_shots(self) -> int:
        return len(shot_files(self.diag_dir))

    # ---- filtros
    def _set_kind(self, k: str) -> None:
        self.kind = k
        self._apply_filter()

    def _visible_lines(self) -> list[str]:
        out = []
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(R_KIND) != "header" and not it.isHidden():
                out.append(it.data(R_DATA)["raw"])
        return list(reversed(out))

    def _apply_filter(self, *_):
        q = self.search.text().strip().lower()
        header, shown, total = None, 0, 0
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(R_KIND) == "header":
                if header is not None:
                    header.setHidden(shown == 0)
                header, shown = it, 0
                continue
            d = it.data(R_DATA)
            ok = (self.kind == "all" or d["kind"] == self.kind) and (not q or q in d["raw"].lower())
            it.setHidden(not ok)
            shown += ok
            total += ok
        if header is not None:
            header.setHidden(shown == 0)
        has = total > 0
        self.list.setVisible(has)
        self.empty.setVisible(not has)
        self.empty.setText("✓  Todo en orden" if not self.lines
                           else "Nada coincide con el filtro.")
        filtered = self.kind != "all" or bool(q)
        self.copy_btn.setText(f"Copiar {total} visible{'s' if total != 1 else ''}" if filtered else "Copiar todo")
        self.copy_btn.setEnabled(has)

    # ---- acciones
    def _open_item(self, it: QListWidgetItem) -> None:
        p = it.data(R_SHOT)
        if p:
            _open_path(Path(p))

    def _report(self) -> None:
        p = make_report(self)
        self.copied.setStyleSheet(f"color: {T.OK if p else T.DANGER}; padding-left: 6px;")
        self.copied.setText(f"✓ Informe en «{p.parent.name}»" if p else "No se pudo crear el informe")
        self.copied.setToolTip(str(p) if p else "")     # (el nombre entero empujaba los botones de la fila)
        self.last_report = p
        QTimer.singleShot(6000, lambda: self.copied.setText(""))

    def _copy_report(self) -> None:
        n = copy_report(self)
        self.copied.setStyleSheet(f"color: {T.OK if n else T.DANGER}; padding-left: 6px;")
        self.copied.setText("✓ Reporte copiado: pégalo en el chat" if n else "No se pudo copiar el reporte")
        QTimer.singleShot(6000, lambda: self.copied.setText(""))

    def _copy(self) -> None:
        QApplication.clipboard().setText("\n".join(self._visible_lines()))
        self.copied.setText("Copiado ✓")
        QTimer.singleShot(2500, lambda: self.copied.setText(""))

    def _clear(self) -> None:
        d = _ConfirmClear(len(self.lines), self._n_shots(), self)
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        n = clear_all(self.path, self.log_path, self.diag_dir, shots=d.shots.isChecked())
        self.search.clear()
        self.chips["all"][0].setChecked(True)
        self.kind = "all"
        self.reload()
        self.copied.setText("Registro limpio ✓" + (f" · {n} capturas borradas" if n else ""))
        QTimer.singleShot(3500, lambda: self.copied.setText(""))
