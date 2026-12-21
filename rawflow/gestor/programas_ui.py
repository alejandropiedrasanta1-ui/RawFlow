"""⚙ Ajustes › pestaña «Programas»: los programas que usa RawFlow, como un gestor de aplicaciones. Arriba, un resumen
(instalados, actualizaciones, espacio en disco); debajo, una fila por programa con su icono de verdad (apagado, en gris,
si no está instalado), el paso de RawFlow en que se usa, su versión, su carpeta, lo que ocupa y su estado. Clic derecho
(o ⋯): «Descargar el programa», «Verificar actualizaciones», «Abrir su carpeta» y «Desinstalar desde la raíz…»; mientras
se desinstala, la fila enseña una barra y en qué va. La lógica está en programas_admin.py.
(21-dic-2026, «sigue puliendo más la interfaz de programas»)"""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Callable, Dict, Optional

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QDialog, QFileIconProvider, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu,
                               QProgressBar, QPushButton, QVBoxLayout, QWidget)

from rawflow import programas_admin as pa
from rawflow import theme as T
from rawflow.widgets import ElidedLabel

TILE_QSS = f"""
QFrame#progRow {{ background:{T.SURFACE}; border:1px solid {T.BORDER}; border-radius:14px; }}
QFrame#progRow:hover {{ border-color:{T.BORDER_HI}; background:{T.SURFACE_HOVER}; }}
QFrame#progRow[off="true"] {{ background:transparent; border-style:dashed; }}
QFrame#progRow[busy="true"] {{ border-color:{T.ACCENT_DIM}; }}
QFrame#progRow QLabel {{ background:transparent; }}
QLabel#progIconBox {{ background:{T.BG}; border:1px solid {T.BORDER}; border-radius:13px; }}
QLabel#progName {{ color:{T.TEXT}; font-size:15px; font-weight:700; }}
QLabel#progName[off="true"] {{ color:{T.MUTED}; }}
QLabel#progStep {{ background:{T.BG}; border:1px solid {T.BORDER}; border-radius:7px; color:{T.MUTED}; font-size:11px;
    font-weight:700; padding:1px 7px; }}
QLabel#progWhat {{ color:{T.MUTED}; font-size:12px; }}
QLabel#progMeta {{ color:{T.FAINT}; font-size:11px; }}
QLabel#progPill {{ border-radius:10px; font-size:11px; font-weight:700; padding:3px 10px; }}
QLabel#progPill[kind="ok"] {{ background:rgba(91,228,155,0.12); color:{T.OK}; border:1px solid rgba(91,228,155,0.35); }}
QLabel#progPill[kind="warn"] {{ background:rgba(255,181,71,0.12); color:{T.WARN}; border:1px solid rgba(255,181,71,0.35); }}
QLabel#progPill[kind="off"] {{ background:transparent; color:{T.FAINT}; border:1px solid {T.BORDER}; }}
QLabel#progPill[kind="busy"] {{ background:rgba(215,255,79,0.10); color:{T.ACCENT}; border:1px solid {T.ACCENT_DIM}; }}
QLabel#progPill[kind="error"] {{ background:rgba(255,107,107,0.12); color:{T.DANGER}; border:1px solid rgba(255,107,107,0.4); }}
QPushButton#progAct {{ background:transparent; border:1px solid {T.BORDER_HI}; border-radius:9px; color:{T.TEXT};
    font-size:12px; font-weight:600; padding:6px 14px; }}
QPushButton#progAct:hover {{ background:{T.SURFACE_HOVER}; border-color:{T.MUTED}; }}
QPushButton#progAct:disabled {{ color:{T.FAINT}; border-color:{T.BORDER}; }}
QPushButton#progDanger {{ background:transparent; border:1px solid {T.BORDER}; border-radius:9px; color:{T.DANGER};
    font-size:12px; font-weight:600; padding:6px 14px; }}
QPushButton#progDanger:hover {{ border-color:{T.DANGER}; background:rgba(255,107,107,0.08); }}
QPushButton#progDanger:disabled {{ color:{T.FAINT}; border-color:{T.BORDER}; }}
QPushButton#progMore {{ background:transparent; border:none; border-radius:8px; }}
QPushButton#progMore:hover {{ background:{T.SURFACE_HOVER}; }}
QFrame#progStat {{ background:{T.SURFACE}; border:1px solid {T.BORDER}; border-radius:12px; }}
QFrame#progStat QLabel {{ background:transparent; }}
QLabel#progStatNum {{ color:{T.TEXT}; font-size:20px; font-weight:700; }}
QLabel#progStatLbl {{ color:{T.MUTED}; font-size:11px; font-weight:600; }}
QLabel#progGroup {{ color:{T.FAINT}; font-size:11px; font-weight:700; letter-spacing:1.4px; }}
QLabel#progStart {{ background:rgba(255,181,71,0.10); border:1px solid rgba(255,181,71,0.35); border-radius:7px;
    color:{T.WARN}; font-size:11px; font-weight:700; padding:1px 7px; }}
QFrame#progDetails {{ background:{T.BG}; border:1px solid {T.BORDER}; border-radius:10px; }}
QFrame#progDetails QLabel {{ background:transparent; }}
QLabel#progKey {{ color:{T.FAINT}; font-size:11px; font-weight:700; letter-spacing:0.6px; }}
QLabel#progVal {{ color:{T.TEXT}; font-size:12px; }}
QLabel#progList {{ color:{T.MUTED}; font-size:11px; }}
QProgressBar#progBar {{ background:{T.BG}; border:none; border-radius:2px; max-height:4px; }}
QProgressBar#progBar::chunk {{ background:{T.ACCENT}; border-radius:2px; }}
"""
MENU_QSS = f"""
QMenu {{ background:{T.SURFACE}; border:1px solid {T.BORDER_HI}; border-radius:12px; padding:6px; color:{T.TEXT}; }}
QMenu::item {{ padding:8px 22px 8px 10px; border-radius:7px; font-size:13px; }}
QMenu::item:selected {{ background:{T.SURFACE_HOVER}; }}
QMenu::item:disabled {{ color:{T.FAINT}; }}
QMenu::icon {{ padding-left:8px; }}
QMenu::separator {{ height:1px; background:{T.BORDER}; margin:5px 8px; }}
"""


def _qta(name: str, color: str):
    try:
        import qtawesome as qta
        return qta.icon(name, color=color)
    except Exception:  # noqa: BLE001
        return QIcon()


def human_size(n: int) -> str:
    """1536 → «1.5 KB»; como el resto de RawFlow (punto decimal)."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def dir_size(path: Path, cap: int = 400_000) -> int:
    """Lo que ocupa una carpeta (con sus subcarpetas, también ocultas); se para a los `cap` archivos."""
    total, seen, stack = 0, 0, [str(path)]
    while stack and seen < cap:
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    seen += 1
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        else:
                            total += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def install_dir(st: pa.Status) -> Optional[Path]:
    """La carpeta donde está instalado (la de su .exe, o la de su icono)."""
    for x in (st.exe, st.icon):
        if x and Path(x).exists():
            return Path(x).parent
    loc = ((st.entry or {}).get("InstallLocation") or "").strip('"')
    return Path(loc) if loc and Path(loc).is_dir() else None


def _win_icon(path: str, size: int) -> QPixmap:
    """El icono de verdad de un .exe/.ico de Windows, al tamaño pedido (SHDefExtractIcon: el del Explorador)."""
    import sys
    if sys.platform != "win32" or not path:
        return QPixmap()
    try:
        import ctypes
        from ctypes import wintypes
        from PySide6.QtGui import QImage
        hicon = wintypes.HICON()
        shell = ctypes.windll.shell32
        shell.SHDefExtractIconW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.UINT,
                                            ctypes.POINTER(wintypes.HICON), ctypes.POINTER(wintypes.HICON),
                                            wintypes.UINT]
        if shell.SHDefExtractIconW(path, 0, 0, ctypes.byref(hicon), None, (size & 0xFFFF) | (16 << 16)) != 0 or not hicon:
            return QPixmap()
        img = QImage.fromHICON(int(ctypes.cast(hicon, ctypes.c_void_p).value or 0))
        ctypes.windll.user32.DestroyIcon(hicon)
        return QPixmap.fromImage(img) if not img.isNull() else QPixmap()
    except Exception:  # noqa: BLE001
        return QPixmap()


def program_icon(st: pa.Status, size: int = 44) -> QPixmap:
    """Su icono de verdad (el de su .exe o .ico); si no está instalado, apagado (en gris)."""
    pm = _win_icon(st.icon, size * 2)
    if pm.isNull() and st.icon:
        try:
            from PySide6.QtCore import QFileInfo
            ic = QIcon(st.icon) if st.icon.lower().endswith(".ico") else QFileIconProvider().icon(QFileInfo(st.icon))
            pm = ic.pixmap(QSize(size * 2, size * 2))
        except Exception:  # noqa: BLE001
            pm = QPixmap()
    if pm.isNull():
        try:
            import qtawesome as qta
            pm = qta.icon("ph.app-window", color=T.MUTED).pixmap(QSize(size * 2, size * 2))
        except Exception:  # noqa: BLE001
            return QPixmap()
    pm = pm.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    if not st.installed:                                       # apagado: gris y tenue
        pm = QIcon(pm).pixmap(QSize(size, size), QIcon.Mode.Disabled)
    return pm


class _Bridge(QObject):
    done = Signal(str, bool, str)       # clave, bien, texto
    line = Signal(str)                  # lo que va al registro, desde el hilo de desinstalar
    size = Signal(int, str, object)     # (tanda, clave, bytes) desde el hilo que mide las carpetas
    deep = Signal(str, object)          # (clave, Deep) cuando termina la búsqueda a fondo
    got = Signal(str, object, object)   # (clave, bajado, total) mientras se baja un instalador
    installed = Signal(str, bool, str)  # (clave, bien, texto) al terminar de instalar
    stage = Signal(str, int, int, str)  # (clave, paso, pasos, qué) mientras se desinstala o instala


class CuentaDialog(QDialog):
    """(21-dic-2026) Correo y contraseña de un programa, para que RawFlow inicie sesión por ti. Se guardan cifrados en
    la bóveda de Windows de este equipo (rawflow/cuentas.py): nunca en archivos de RawFlow, ni en su registro, ni en
    internet. Modal, con el mismo aspecto que las tarjetas de RawFlow."""

    def __init__(self, parent, key: str, name: str, after_install: bool = False):
        from PySide6.QtWidgets import QCheckBox, QLineEdit
        from rawflow import cuentas
        from rawflow.ux_dialogos import _CARD_QSS, _icon_label
        QDialog.__init__(self, parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        self.setWindowTitle(f"Cuenta de {name}")
        self.key, self.name = key, name
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        card = QFrame(objectName="rfCard")
        card.setStyleSheet(_CARD_QSS + f"""
            QLineEdit {{ background:{T.BG}; border:1px solid {T.BORDER_HI}; border-radius:10px; padding:9px 12px;
                         color:{T.TEXT}; font-size:14px; }}
            QLineEdit:focus {{ border-color:{T.ACCENT_DIM}; }}
            QLabel#cuKey {{ color:{T.MUTED}; font-size:12px; font-weight:700; }}
            QLabel#cuSafe {{ color:{T.FAINT}; font-size:12px; }}
            QCheckBox {{ color:{T.MUTED}; font-size:12px; }}""")
        outer.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(26, 22, 26, 20)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(_icon_label("ph.user-circle", T.ACCENT), 0, Qt.AlignmentFlag.AlignTop)
        tl = QLabel((f"{name} ya está instalado: ¿entro yo con tu cuenta?" if after_install else
                     f"Tu cuenta de {name}"), objectName="rfTitle")
        tl.setWordWrap(True)
        head.addWidget(tl, 1)
        lay.addLayout(head)
        sub = QLabel(f"Cuando {name} pida iniciar sesión, RawFlow escribe tu correo y tu contraseña y sigue solo "
                     "(también después de reinstalarlo, como en un equipo nuevo).", objectName="rfText")
        sub.setWordWrap(True)
        sub.setMinimumWidth(420)
        lay.addWidget(sub)
        lay.addSpacing(4)
        have = cuentas.load(key)
        lay.addWidget(QLabel("CORREO", objectName="cuKey"))
        self.mail = QLineEdit(have[0] if have else "")
        self.mail.setPlaceholderText("tu@correo.com")
        self.mail.setAccessibleName("Correo")
        lay.addWidget(self.mail)
        lay.addWidget(QLabel("CONTRASEÑA", objectName="cuKey"))
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw.setPlaceholderText("•••••••• (guardada)" if have else "tu contraseña")
        self.pw.setAccessibleName("Contraseña")
        lay.addWidget(self.pw)
        self.show_pw = QCheckBox("Ver la contraseña")
        self.show_pw.toggled.connect(lambda on: self.pw.setEchoMode(
            QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        lay.addWidget(self.show_pw)
        safe = QLabel("🔒 Se guarda cifrada en la bóveda de Windows de este equipo (Administrador de credenciales), "
                      "solo para tu usuario. Nunca sale a internet ni aparece en los registros o informes de RawFlow.",
                      objectName="cuSafe")
        safe.setWordWrap(True)
        lay.addWidget(safe)
        self.msg = QLabel("", objectName="cuSafe")
        self.msg.setStyleSheet(f"color:{T.DANGER};")
        lay.addWidget(self.msg)
        row = QHBoxLayout()
        self.btn_del = None
        if have:
            self.btn_del = QPushButton("Borrar cuenta")
            self.btn_del.setStyleSheet(f"color:{T.DANGER};")
            self.btn_del.setMinimumHeight(38)
            self.btn_del.clicked.connect(self._delete)
            row.addWidget(self.btn_del)
        row.addStretch(1)
        no = QPushButton("Ahora no" if after_install else "Cancelar")
        no.setMinimumHeight(38)
        no.clicked.connect(self.reject)
        row.addWidget(no)
        self.btn_ok = QPushButton("Guardar", objectName="primary")
        self.btn_ok.setStyleSheet("padding:9px 22px; font-size:14px;")
        self.btn_ok.setMinimumHeight(38)
        self.btn_ok.setDefault(True)
        self.btn_ok.clicked.connect(self._save)
        row.addWidget(self.btn_ok)
        lay.addLayout(row)
        (self.pw if have else self.mail).setFocus()
        self.result_text = ""

    def _save(self):
        from rawflow import cuentas
        mail, pw = self.mail.text().strip(), self.pw.text()
        have = cuentas.load(self.key)
        if have and not pw and mail == have[0]:      # sin tocar la contraseña: se queda la guardada
            self.result_text = "sin cambios"
            self.accept()
            return
        if "@" not in mail or "." not in mail.split("@")[-1]:
            self.msg.setText("Escribe un correo válido.")
            return
        if not pw:
            self.msg.setText("Escribe la contraseña.")
            return
        if not cuentas.save(self.key, mail, pw):
            self.msg.setText("Windows no dejó guardarla en su bóveda.")
            return
        self.pw.clear()
        self.result_text = "guardada"
        self.accept()

    def _delete(self):
        from rawflow import cuentas
        cuentas.delete(self.key)
        self.result_text = "borrada"
        self.accept()

    def showEvent(self, e):  # noqa: N802
        QDialog.showEvent(self, e)
        p = self.parentWidget()
        if p is not None and p.isVisible():
            g = p.window().frameGeometry()
            self.adjustSize()
            self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)


class ProgramTile(QFrame):
    """Una fila: icono | nombre, paso, qué hace y su carpeta | estado | acción | ⋯"""

    def __init__(self, page: "ProgramsPage", st: pa.Status):
        super().__init__(objectName="progRow")
        self.page, self.st = page, st
        self.size_text = ""
        self.setProperty("off", not st.installed)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: self.page.show_menu(self, self.mapToGlobal(pos)))
        self.setToolTip("Clic: ver su ficha · Clic derecho: descargar, verificar actualizaciones o desinstalar")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 10, 12)
        outer.setSpacing(10)
        lay = QHBoxLayout()
        lay.setSpacing(14)
        outer.addLayout(lay)
        self.details: Optional[QFrame] = None             # su ficha (se arma al abrirla)
        self.startup = pa.startup_items(st.prog) if st.installed else []
        self.icon = QLabel(objectName="progIconBox")
        self.icon.setFixedSize(54, 54)
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon.setPixmap(program_icon(st, 36))
        lay.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.name = QLabel(st.prog.name, objectName="progName")
        self.name.setProperty("off", not st.installed)
        top.addWidget(self.name)
        step, _, what = st.prog.what.partition(" · ")
        self.step = QLabel(step, objectName="progStep")
        top.addWidget(self.step)
        self.preset_chip = None
        if st.installed:
            from rawflow import preajustes
            if preajustes.status(st.prog.key)[0] in ("falta", "sin_datos"):
                self.preset_chip = QLabel("Falta preajuste", objectName="progStart")
                self.preset_chip.setToolTip(f"Le falta el preajuste «{preajustes.NAME}»: ábrelo una vez o pulsa «Poner "
                                            "preajuste» en su ficha")
                top.addWidget(self.preset_chip)
        self.start_chip = None
        if self.startup:                                   # se abre solo al encender el equipo
            self.start_chip = QLabel("Arranca con Windows", objectName="progStart")
            self.start_chip.setToolTip("\n".join(self.startup))
            top.addWidget(self.start_chip)
        top.addStretch(1)
        col.addLayout(top)
        what = what or st.prog.what
        self.what = QLabel(what[:1].upper() + what[1:], objectName="progWhat")
        col.addWidget(self.what)
        self.meta = ElidedLabel("", mode=Qt.TextElideMode.ElideMiddle)
        self.meta.setObjectName("progMeta")
        col.addWidget(self.meta)
        self.bar = QProgressBar(objectName="progBar")        # mientras se desinstala
        self.bar.setRange(0, 0)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(4)
        self.bar.hide()
        col.addWidget(self.bar)
        self.report_btn = QPushButton("Ver informe", objectName="progAct")
        self.report_btn.setIcon(_qta("ph.file-text", T.TEXT))
        self.report_btn.setIconSize(QSize(13, 13))
        self.report_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.report_btn.setToolTip("Lo que se hizo, paso a paso, y lo que se borró (se guarda en «diagnostico»)")
        self.report_btn.clicked.connect(lambda: self.page.open_report(self.st.prog.key))
        self.report_btn.hide()
        col.addWidget(self.report_btn, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addLayout(col, 1)
        self.state = QLabel(objectName="progPill")
        self.state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.state, 0, Qt.AlignmentFlag.AlignVCenter)
        if st.installed:
            self.act = QPushButton("Desinstalar", objectName="progDanger")
            self.act.setIcon(_qta("ph.trash", T.DANGER))
            self.act.clicked.connect(lambda: self.page.ask_uninstall(self.st))
        elif st.rest:                                      # ya quitado, pero dejó restos
            self.act = QPushButton("Limpiar restos", objectName="progDanger")
            self.act.setIcon(_qta("ph.trash", T.DANGER))
            self.act.clicked.connect(lambda: self.page.ask_uninstall(self.st))
        else:
            self.act = QPushButton("Instalar", objectName="progAct")
            self.act.setIcon(_qta("ph.download-simple", T.TEXT))
            self.act.clicked.connect(lambda: self.page.ask_install(self.st))
        self.act.setIconSize(QSize(15, 15))
        self.act.setCursor(Qt.CursorShape.PointingHandCursor)
        self.act.setMinimumWidth(128)
        lay.addWidget(self.act, 0, Qt.AlignmentFlag.AlignVCenter)
        self.more = QPushButton("", objectName="progMore")
        self.more.setIcon(_qta("ph.dots-three-vertical-bold", T.MUTED))
        self.more.setIconSize(QSize(18, 18))
        self.more.setFixedSize(30, 30)
        self.more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more.setToolTip("Más opciones")
        self.more.setAccessibleName(f"Opciones de {st.prog.name}")
        self.more.clicked.connect(lambda: self.page.show_menu(
            self, self.more.mapToGlobal(self.more.rect().bottomLeft())))
        lay.addWidget(self.more, 0, Qt.AlignmentFlag.AlignVCenter)
        self.caret = QPushButton("", objectName="progMore")
        self.caret.setIcon(_qta("ph.caret-down-bold", T.MUTED))
        self.caret.setIconSize(QSize(16, 16))
        self.caret.setFixedSize(30, 30)
        self.caret.setCursor(Qt.CursorShape.PointingHandCursor)
        self.caret.setToolTip("Ver su ficha")
        self.caret.setAccessibleName(f"Ficha de {st.prog.name}")
        self.caret.clicked.connect(self.toggle_details)
        lay.addWidget(self.caret, 0, Qt.AlignmentFlag.AlignVCenter)
        self.set_meta()
        self.set_state()

    def mouseReleaseEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.toggle_details()
        super().mouseReleaseEvent(e)

    def toggle_details(self):
        from rawflow import anim
        if self.details is None:
            self.details = self._build_details()
            self.layout().addWidget(self.details)
            self.details.hide()
        opening = self.details.isHidden() or anim.leaving(self.details)
        self.caret.setIcon(_qta("ph.caret-up-bold" if opening else "ph.caret-down-bold", T.MUTED))
        if opening:
            self.details.show()
            anim.reveal(self.details)
        else:
            anim.conceal(self.details)

    def _build_details(self) -> QFrame:
        """La ficha: versión, carpeta, lo que ocupa, si arranca con Windows, sus módulos y lo que se borraría."""
        st = self.st
        f = QFrame(objectName="progDetails")
        g = QGridLayout(f)
        g.setContentsMargins(16, 12, 16, 12)
        g.setHorizontalSpacing(18)
        g.setVerticalSpacing(8)
        g.setColumnStretch(1, 1)
        rows = []
        if st.installed:
            d = install_dir(st)
            rows += [("VERSIÓN", st.version or "—"), ("CARPETA", str(d) if d else "—"),
                     ("OCUPA", self.size_text or "midiendo…"),
                     ("ARRANCA CON WINDOWS", "Sí · " + "; ".join(self.startup) if self.startup else "No")]
            mods = pa.modules(st.prog)
            if mods:
                rows.append(("MÓDULOS", " · ".join(f"{n} {v}".strip() for n, v in mods)))
        elif st.prog.url:
            rows.append(("DESCARGA", st.prog.url))
        from rawflow import preajustes
        pk, ptxt = preajustes.status(st.prog.key) if st.installed else ("", "")
        if pk:
            rows.append(("PREAJUSTE" if pk != "nube" else "PERFIL", ("✓ " if pk == "ok" else "⚠ " if pk in (
                "falta", "sin_datos") else "") + ptxt))
        try:
            pl = pa.plan(st.prog)
            lines = [x.lstrip("• ") for x in pl.lines()]
        except Exception:  # noqa: BLE001
            pl, lines = None, []
        if pl is not None:
            deep = self.page.deep.get(st.prog.key)
            if deep is not None:
                pl = pa.merge(pl, deep)
                lines = [x.lstrip("• ") for x in pl.lines()]
            more = f"\n… y {len(lines) - 5} más (la lista entera sale al pulsar «Desinstalar»)" if len(lines) > 5 else ""
            tail = ("" if deep is not None else
                    "\nAdemás, al desinstalar busca a fondo en todo el registro y el disco (asociaciones de archivos, "
                    "componentes, su instalador…). «Buscar a fondo» lo enseña ya.")
            if pl.count() or st.installed:
                rows.append(("AL DESINSTALAR" if st.installed else "RESTOS EN EL EQUIPO",
                             (f"Se borran {pl.count()}: {pl.summary()}\n" + "\n".join(lines[:5]) + more
                              if pl.count() else "Solo el programa") + tail))
        from rawflow import cuentas
        self.account_btn = None
        if st.prog.key in cuentas.NAMES:
            mail = cuentas.email(st.prog.key)
            rows.append(("CUENTA", (f"{cuentas.masked(mail)} · guardada en la bóveda de Windows: RawFlow inicia "
                                    "sesión solo") if mail else "Sin cuenta guardada: si pide iniciar sesión, RawFlow "
                                                                "se para y te avisa"))
        found = self.page.deep.get(st.prog.key)
        if found is not None:
            extra = (pl.count() - pa.plan(st.prog).count()) if pl is not None else 0
            rows.append(("BÚSQUEDA A FONDO", f"{found.scanned:,} claves del registro y los accesos directos mirados · "
                                             f"{max(extra, 0)} restos más que la lista fija"))
        if st.prog.note:
            rows.append(("NOTA", st.prog.note))
        self.detail_vals: Dict[str, QLabel] = {}
        self.deep_btn = None
        if st.installed or (pl is not None and pl.count()):
            self.deep_btn = QPushButton("Buscar otra vez" if self.page.deep.get(st.prog.key) is not None
                                        else "Buscar a fondo", objectName="progAct")
            self.deep_btn.setIcon(_qta("ph.magnifying-glass", T.TEXT))
            self.deep_btn.setIconSize(QSize(14, 14))
            self.deep_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.deep_btn.setToolTip("Recorre todo el registro y el disco buscando lo suyo (unos 30 s). Solo mira.")
            self.deep_btn.clicked.connect(lambda: self.page.deep_search(self.st))
            if self.page.deep_busy == st.prog.key:
                self.deep_btn.setEnabled(False)
                self.deep_btn.setText("Buscando a fondo…")
            g.addWidget(self.deep_btn, len(rows), 1, Qt.AlignmentFlag.AlignLeft)
        if st.prog.key in cuentas.NAMES:
            self.account_btn = QPushButton("Cambiar cuenta" if cuentas.email(st.prog.key) else "Guardar cuenta",
                                           objectName="progAct")
            self.account_btn.setIcon(_qta("ph.user-circle", T.TEXT))
            self.account_btn.setIconSize(QSize(14, 14))
            self.account_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.account_btn.clicked.connect(lambda: self.page.edit_account(self.st))
            g.addWidget(self.account_btn, len(rows) + 2, 1, Qt.AlignmentFlag.AlignLeft)
        self.preset_btn = None
        if pk in ("falta", "sin_datos"):                    # poner su preajuste «CINEMA» desde aquí
            self.preset_btn = QPushButton(f"Poner preajuste «{preajustes.NAME}»", objectName="progAct")
            self.preset_btn.setIcon(_qta("ph.magic-wand", T.TEXT))
            self.preset_btn.setIconSize(QSize(14, 14))
            self.preset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.preset_btn.clicked.connect(lambda: self.page.put_preset(self.st))
            g.addWidget(self.preset_btn, len(rows) + 1, 1, Qt.AlignmentFlag.AlignLeft)
        for i, (k, v) in enumerate(rows):
            kl = QLabel(k, objectName="progKey")
            g.addWidget(kl, i, 0, Qt.AlignmentFlag.AlignTop)
            vl = QLabel(v, objectName="progList" if k in ("AL DESINSTALAR", "RESTOS EN EL EQUIPO") else "progVal")
            vl.setWordWrap(True)
            vl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            vl.setCursor(Qt.CursorShape.IBeamCursor)
            g.addWidget(vl, i, 1)
            self.detail_vals[k] = vl
        return f

    def set_meta(self):
        st = self.st
        if st.installed:
            parts = [f"Versión {st.version}" if st.version else "Instalado"]
            d = install_dir(st)
            if d:
                parts.append(str(d))
            if self.size_text:
                parts.append(self.size_text)
        elif st.rest:
            parts = [f"Ya no está instalado, pero dejó {st.rest} resto{'s' if st.rest > 1 else ''} en el equipo"]
        else:
            kind, src = pa.install_source(st.prog)
            parts = ["No está en este equipo · «Instalar» " + {
                "guardado": f"usa el instalador guardado ({Path(src).name})",
                "bajar": "baja su instalador oficial",
                "pagina": "abre su página (pide iniciar sesión)"}.get(kind, "no tiene de dónde instalarlo")]
        self.meta.setText("  ·  ".join(parts))

    def set_state(self, text: str = "", kind: str = ""):
        if not text:
            if self.st.installed:
                text, kind = "● Instalado", kind or "ok"
            elif self.st.rest:
                n = self.st.rest
                text, kind = f"queda{'n' if n > 1 else ''} {n} resto{'s' if n > 1 else ''}", kind or "warn"
            else:
                text, kind = "○ No instalado", kind or "off"
        self.state.setText(text)
        self.state.setProperty("kind", kind)
        self.state.style().unpolish(self.state)
        self.state.style().polish(self.state)

    def set_busy(self, on: bool, text: str = ""):
        self.bar.setRange(0, 0)
        self.bar.setVisible(on)
        self.act.setEnabled(not on)
        self.setProperty("busy", on)
        self.style().unpolish(self)
        self.style().polish(self)
        if text:
            self.meta.setText(text)


class _Stat(QFrame):
    def __init__(self, icon: str, label: str):
        super().__init__(objectName="progStat")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(12)
        ic = QLabel()
        ic.setPixmap(_qta(icon, T.ACCENT).pixmap(22, 22))
        lay.addWidget(ic)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.num = QLabel("—", objectName="progStatNum")
        col.addWidget(self.num)
        col.addWidget(QLabel(label, objectName="progStatLbl"))
        lay.addLayout(col, 1)


class ProgramsPage(QWidget):
    """La pestaña entera. `log(texto)` va al registro de RawFlow; `busy()` dice si hay un evento en marcha (entonces
    no se desinstala nada)."""

    def __init__(self, log: Callable[[str], None] = lambda s: None, busy: Callable[[], bool] = lambda: False,
                 parent=None):
        super().__init__(parent)
        self.log, self.busy = log, busy
        self.setStyleSheet(TILE_QSS)
        self.tiles: Dict[str, ProgramTile] = {}
        self._bridge = _Bridge()
        self._bridge.done.connect(self._finished)
        self._bridge.line.connect(self._line)               # (el registro se toca solo desde el hilo principal)
        self._bridge.size.connect(self._size_ready)
        self._bridge.deep.connect(self._deep_ready)
        self._bridge.got.connect(self._got)
        self._bridge.installed.connect(self._installed)
        self._bridge.stage.connect(self._stage)
        self.deep: Dict[str, object] = {}                  # clave → resultado de «Buscar a fondo»
        self.deep_busy: Optional[str] = None
        self._batch = 0
        self._sizes: Dict[str, int] = {}
        self.working: Optional[str] = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        stats = QHBoxLayout()
        stats.setSpacing(10)
        self.stat_inst = _Stat("ph.check-circle", "INSTALADOS")
        self.stat_upd = _Stat("ph.arrow-circle-up", "ACTUALIZACIONES")
        self.stat_disk = _Stat("ph.hard-drives", "EN DISCO")
        for s in (self.stat_inst, self.stat_upd, self.stat_disk):
            stats.addWidget(s, 1)
        lay.addLayout(stats)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.summary = QLabel("", objectName="progGroup")
        bar.addWidget(self.summary, 1)
        self.btn_check = QPushButton("Verificar actualizaciones", objectName="progAct")
        self.btn_check.setIcon(_qta("ph.arrows-clockwise", T.TEXT))
        self.btn_check.setIconSize(QSize(15, 15))
        self.btn_check.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_check.clicked.connect(self.check_all)
        bar.addWidget(self.btn_check)
        self.btn_refresh = QPushButton("", objectName="progAct")
        self.btn_refresh.setIcon(_qta("ph.arrow-counter-clockwise", T.TEXT))
        self.btn_refresh.setIconSize(QSize(15, 15))
        self.btn_refresh.setToolTip("Actualizar lista (vuelve a buscar los programas)")
        self.btn_refresh.setAccessibleName("Actualizar lista")
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.clicked.connect(self.refresh)
        bar.addWidget(self.btn_refresh)
        lay.addLayout(bar)
        self.list = QVBoxLayout()
        self.list.setSpacing(8)
        lay.addLayout(self.list)
        tip = QLabel("Clic derecho (o los tres puntos) en un programa: descargarlo, verificar si tiene actualización, abrir su carpeta "
                     "o desinstalarlo desde la raíz: programa, configuración, archivos ocultos, registro y rastros de "
                     "Windows, como si nunca se hubiera instalado.")
        tip.setWordWrap(True)
        tip.setStyleSheet(f"color:{T.FAINT}; font-size:12px;")
        lay.addWidget(tip)
        lay.addStretch(1)
        self.refresh()

    # ---------------------------------------------------------------- lista
    def refresh(self):
        while self.list.count():
            w = self.list.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self.tiles.clear()
        sts = pa.status_all()
        from rawflow import anim
        for i, st in enumerate(sts):
            t = ProgramTile(self, st)
            self.tiles[st.prog.key] = t
            self.list.addWidget(t)
            if self.isVisible():                           # entran escalonadas, con un fundido corto
                anim.fade_in(t, anim.ENTER_MS, delay=35 * i)
        n = sum(1 for s in sts if s.installed)
        self.stat_inst.num.setText(f"{n} de {len(sts)}")
        self.summary.setText("PROGRAMAS QUE USA RAWFLOW")
        busy = self.working or self.deep_busy               # (21-dic-2026, revisión) si se rehace la lista a mitad de
        if busy in self.tiles:                              # un trabajo, su fila sigue ocupada (barra, sin botones)
            self.tiles[busy].set_busy(True, "Trabajando… (sigue en marcha)")
            self.tiles[busy].set_state("Trabajando…", "busy")
        self._update_count()
        self._measure([s for s in sts if s.installed])

    def _update_count(self):
        """Actualizaciones esperando (sin internet: lo que ya bajaron o anunciaron sus actualizadores)."""
        n = 0
        for t in self.tiles.values():
            if t.st.installed:
                try:
                    if pa.check_update(t.st)[0] == "nueva":
                        n += 1
                        t.set_state("↑ Actualización", "warn")
                except Exception:  # noqa: BLE001
                    pass
        self.stat_upd.num.setText(str(n) if n else "Al día")

    def _measure(self, sts):
        """Lo que ocupa cada uno, en segundo plano (DxO tiene decenas de miles de archivos)."""
        self._batch += 1
        batch, todo = self._batch, [(s.prog.key, install_dir(s)) for s in sts]
        self._sizes = {}
        self.stat_disk.num.setText("…" if todo else "0 B")

        def work():
            for key, d in todo:
                self._bridge.size.emit(batch, key, dir_size(d) if d else 0)
        threading.Thread(target=work, daemon=True, name="programas-tamano").start()

    def _size_ready(self, batch: int, key: str, n):
        if batch != self._batch:
            return
        self._sizes[key] = int(n or 0)
        t = self.tiles.get(key)
        if t is not None and n:
            t.size_text = human_size(int(n))
            if t.details is not None and "OCUPA" in t.detail_vals:
                t.detail_vals["OCUPA"].setText(t.size_text)
            if self.working != key:
                t.set_meta()
        if len(self._sizes) == sum(1 for x in self.tiles.values() if x.st.installed):
            self.stat_disk.num.setText(human_size(sum(self._sizes.values())))

    # ---------------------------------------------------------------- búsqueda a fondo (solo mira)
    def deep_search(self, st: pa.Status):
        if self.deep_busy or self.working:                 # (21-dic-2026, revisión) una cosa cada vez
            return
        self.deep_busy = st.prog.key
        tile = self.tiles.get(st.prog.key)
        if tile is not None and tile.deep_btn is not None:
            tile.deep_btn.setEnabled(False)
            tile.deep_btn.setText("Buscando a fondo…")
            tile.set_busy(True, "Buscando a fondo en todo el registro y el disco…")
        e = st.entry

        def work():
            try:
                d = pa.deep_scan(st.prog, e)
            except Exception:  # noqa: BLE001
                d = None
            self._bridge.deep.emit(st.prog.key, d)
        threading.Thread(target=work, daemon=True, name=f"a-fondo-{st.prog.key}").start()

    def _deep_ready(self, key: str, d):
        self.deep_busy = None
        if d is not None:
            self.deep[key] = d
        tile = self.tiles.get(key)
        if tile is None:
            return
        tile.set_busy(False)
        tile.set_meta()
        if tile.details is not None:                       # la ficha, otra vez, con lo encontrado
            open_ = not tile.details.isHidden()
            tile.details.setParent(None)
            tile.details.deleteLater()
            tile.details = tile._build_details()
            tile.layout().addWidget(tile.details)
            tile.details.setVisible(open_)
        if d is not None:
            n = pa.merge(pa.plan(tile.st.prog), d).count()
            self.log(f"Programas: {tile.st.prog.name} · búsqueda a fondo: {d.scanned} claves del registro miradas, "
                     f"{n} restos suyos")

    # ---------------------------------------------------------------- menú (clic derecho y ⋯)
    def show_menu(self, tile: ProgramTile, at) -> QMenu:
        st = tile.st
        m = QMenu(self)
        m.setStyleSheet(MENU_QSS)
        a = m.addAction(_qta("ph.download-simple", T.TEXT), "Descargar e instalar", lambda: self.ask_install(st))
        a.setEnabled(not st.installed and self.working is None)
        m.addAction(_qta("ph.globe", T.TEXT), "Abrir su página de descarga", lambda: self.download(st))
        m.addAction(_qta("ph.arrows-clockwise", T.TEXT), "Verificar actualizaciones", lambda: self.check(st))
        if st.installed and install_dir(st):
            m.addAction(_qta("ph.folder-open", T.TEXT), "Abrir su carpeta", lambda: self._open_dir(install_dir(st)))
        from rawflow import cuentas
        if st.prog.key in cuentas.NAMES:
            m.addAction(_qta("ph.user-circle", T.TEXT), "Cuenta para iniciar sesión…", lambda: self.edit_account(st))
        if pa.last_report(st.prog.key):
            m.addAction(_qta("ph.file-text", T.TEXT), "Ver último informe", lambda: self.open_report(st.prog.key))
        m.addSeparator()
        u = m.addAction(_qta("ph.trash", T.DANGER),
                        "Desinstalar desde la raíz…" if st.installed or not st.rest else "Limpiar restos…",
                        lambda: self.ask_uninstall(st))
        u.setEnabled((st.installed or st.rest > 0) and self.working is None)
        self._menu = m
        if at is not None:
            m.popup(at)
        return m

    def download(self, st: pa.Status):
        got = pa.open_download(st.prog)
        tile = self.tiles.get(st.prog.key)
        if tile:
            tile.set_state("↗ Abierta" if got else "Sin descarga", "busy" if got else "warn")
            tile.meta.setText(f"Página de descarga abierta: {got}" if got else
                              "No hay página de descarga para este programa")
        self.log(f"Programas: {st.prog.name} · descarga {'abierta: ' + got if got else 'no disponible'}")

    def check(self, st: pa.Status) -> str:
        kind, text = pa.check_update(st)
        tile = self.tiles.get(st.prog.key)
        if tile:
            tile.set_state({"ok": "✓ Al día", "nueva": "↑ Actualización", "no": "○ No instalado"}[kind],
                           {"ok": "ok", "nueva": "warn", "no": "off"}[kind])
            tile.setToolTip(text)
            if kind != "no":
                tile.meta.setText(text)
        self.log(f"Programas: {text}")
        return kind

    def check_all(self):
        res = [self.check(t.st) for t in self.tiles.values() if t.st.installed]
        n = res.count("nueva")
        self.stat_upd.num.setText(str(n) if n else "Al día")

    def _open_dir(self, d: Optional[Path]):
        if not d:
            return
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))

    def edit_account(self, st: pa.Status, after_install: bool = False) -> str:
        """La ventana de la cuenta. → «guardada» | «borrada» | «sin cambios» | "" (cancelada)."""
        d = CuentaDialog(self.window(), st.prog.key, st.prog.name, after_install)
        self._account_dialog = d
        if d.exec() != QDialog.DialogCode.Accepted:
            return ""
        what = d.result_text
        if what in ("guardada", "borrada"):
            self.log(f"Programas: cuenta de {st.prog.name} {what} (bóveda de Windows).")   # (nunca el correo ni la clave)
            self.refresh()
            tile = self.tiles.get(st.prog.key)
            if tile is not None:
                tile.meta.setText(f"Cuenta {what}: " + ("RawFlow iniciará sesión solo cuando lo pida."
                                                       if what == "guardada" else "ya no inicia sesión solo."))
        return what

    def put_preset(self, st: pa.Status):
        from rawflow import preajustes
        ok, why = preajustes.ensure(st.prog.key)
        text = (f"{st.prog.name}: preajuste «{preajustes.NAME}» puesto." if ok and why else
                f"{st.prog.name}: el preajuste «{preajustes.NAME}» ya estaba." if ok else f"{st.prog.name}: {why}.")
        self.log(("✓ " if ok else "⚠ ") + text)
        self.refresh()
        tile = self.tiles.get(st.prog.key)
        if tile:
            tile.meta.setText(text)
        return ok

    # ---------------------------------------------------------------- volver a instalar
    def ask_install(self, st: pa.Status) -> bool:
        from rawflow.ux_dialogos import ask, tell
        if self.busy():
            tell(self.window(), "Hay un evento en marcha",
                 "Mientras RawFlow trabaja no se instala ningún programa. Espera a que termine.", "warn")
            return False
        if self.working:
            return False
        if self.deep_busy:
            tell(self.window(), "Espera un momento", "Está terminando la búsqueda a fondo de un programa.", "info")
            return False
        kind, src = pa.install_source(st.prog)
        if kind == "pagina":                               # pide iniciar sesión: su página, y al volver lo encuentra
            self.download(st)                              # (21-dic-2026, revisión) sin limpiar nada, aquí mismo
            tile = self.tiles.get(st.prog.key)
            if tile is not None:
                tile.meta.setText(f"{st.prog.name} pide iniciar sesión en su página para bajarlo: cuando lo bajes (se "
                                  "queda en Descargas), pulsa otra vez «Instalar».")
            return True
        if not kind:
            tell(self.window(), f"No hay instalador de {st.prog.name}",
                 "No encuentro su instalador en el equipo ni una página de descarga.", "warn")
            return False
        text = (f"Se usa el instalador que ya está en el equipo:\n{src}" if kind == "guardado" else
                f"Se baja su instalador oficial de {src.split('/')[2]} (unos cientos de MB).")
        rest = pa.plan(st.prog).count()
        if rest:                                           # quitado por fuera: dejó su configuración y su sesión
            text += (f"\n\nAntes se borran {rest} restos de la instalación anterior (configuración, sesión, datos), "
                     "para que empiece como en un equipo nuevo.")
        ok = ask(self.window(), f"¿Instalar {st.prog.name}?",
                 text + "\n\nAntes de ejecutarlo se comprueba que esté firmado por su fabricante; al terminar se "
                 "comprueba que quedó instalado.", "Instalar", "Cancelar", "question")
        if ok:
            self.start_install(st)
        return ok

    def start_install(self, st: pa.Status, runner=None, fetch=None, verify=None):
        self.working = st.prog.key
        tile = self.tiles.get(st.prog.key)
        if tile:
            tile.set_state("Instalando…", "busy")
            tile.set_busy(True, "Buscando su instalador…")
        key = st.prog.key

        def work():
            try:
                good, text = pa.install(st.prog, self._bridge.line.emit,
                                        lambda d, t: self._bridge.got.emit(key, d, t), runner, fetch, verify,
                                        step=lambda i, n, w: self._bridge.stage.emit(key, i, n, w))
            except Exception as e:  # noqa: BLE001
                good, text = False, f"No se pudo instalar {st.prog.name}: {e}"
            self._bridge.installed.emit(key, good, text)
        threading.Thread(target=work, daemon=True, name=f"instalar-{key}").start()

    def _stage(self, key: str, i: int, n: int, what: str):
        """Paso i de n: la barra avanza por pasos y la fila dice en cuál va."""
        tile = self.tiles.get(key)
        if tile is None:
            return
        tile.bar.setRange(0, n * 10)
        tile.bar.setValue((i - 1) * 10 + 3)
        tile.meta.setText(f"Paso {i} de {n} · {what}…")
        tile.set_state(f"Paso {i} de {n}", "busy")

    def open_report(self, key: str):
        f = pa.last_report(key)
        if not f:
            return
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(f)))

    def _show_report(self, key: str):
        tile = self.tiles.get(key)
        if tile is not None and pa.last_report(key):
            tile.report_btn.show()

    def _got(self, key: str, done, total):
        tile = self.tiles.get(key)
        if tile is None:
            return
        done, total = int(done or 0), int(total or 0)
        if total:
            tile.bar.setRange(0, 1000)
            tile.bar.setValue(int(done * 1000 / total))
            tile.meta.setText(f"Bajando su instalador · {human_size(done)} de {human_size(total)}")
        else:
            tile.meta.setText(f"Bajando su instalador · {human_size(done)}")

    def _installed(self, key: str, good: bool, text: str):
        self.working = None
        page = pa.PAGE_PENDING.pop(key, "")                # (21-dic-2026, revisión) la página, en el hilo principal
        if page:
            st0 = self.tiles[key].st if key in self.tiles else None
            if st0 is not None:
                pa.open_download(st0.prog)
        self.log(("✓ " if good else "⚠ ") + text)
        self.deep.pop(key, None)
        self.refresh()
        tile = self.tiles.get(key)
        if tile:
            tile.set_state("✓ Instalado" if good else "⚠ Sin instalar", "ok" if good else "warn")
            tile.meta.setText(text)
            tile.setToolTip(text)
        self._show_report(key)
        from rawflow import cuentas
        if good and key in cuentas.NAMES and not cuentas.email(key) and tile is not None and self.isVisible():
            from PySide6.QtCore import QTimer                # (después del aviso: la ventana de la cuenta)
            QTimer.singleShot(600, self, lambda: self.edit_account(self.tiles[key].st, after_install=True)
                              if key in self.tiles else None)
        try:
            from rawflow import ux
            ux.toast(self.window().centralWidget() if hasattr(self.window(), "centralWidget") else self.window(),
                     text, "ok" if good else "warn")
        except Exception:  # noqa: BLE001
            pass

    # ---------------------------------------------------------------- desinstalar desde la raíz
    def ask_uninstall(self, st: pa.Status) -> bool:
        from rawflow.ux_dialogos import ask, tell
        if self.busy():
            tell(self.window(), "Hay un evento en marcha",
                 "Mientras RawFlow trabaja no se desinstala ningún programa. Espera a que termine.", "warn")
            return False
        if self.working:
            return False
        if self.deep_busy:                                 # (21-dic-2026, revisión) una cosa cada vez
            tell(self.window(), "Espera un momento", "Está terminando la búsqueda a fondo de un programa.", "info")
            return False
        pl = pa.plan(st.prog)
        deep = self.deep.get(st.prog.key)
        if deep is not None:
            pl = pa.merge(pl, deep)
        lines = pl.lines()
        listado = "\n".join(lines[:24]) + (f"\n• … y {len(lines) - 24} más" if len(lines) > 24 else "")
        detail = f"Se borra ({pl.count()}):\n{listado or '• (nada más que el programa)'}"
        if st.prog.note:
            detail += f"\n\n{st.prog.note}"
        what = (f"Se cierra {st.prog.name}, se abre su desinstalador oficial y después se borra todo lo que deja: "
                "carpetas, archivos ocultos y temporales, accesos directos, sus claves del registro, su arranque "
                "automático y los rastros que Windows guarda de él (firewall, instalador, caché de nombres, Prefetch). "
                "Antes de borrar busca a fondo en todo el registro y el disco (asociaciones de archivos, componentes, "
                "su instalador, servicios) y al final comprueba que no quede nada, como si nunca se hubiera instalado."
                if st.installed else
                f"{st.prog.name} ya no está instalado, pero dejó restos en el equipo. Se borran todos.")
        ok = ask(self.window(), f"¿Desinstalar {st.prog.name} desde la raíz?" if st.installed else
                 f"¿Limpiar los restos de {st.prog.name}?",
                 what + " No se puede deshacer: para volver a usarlo hay que descargarlo e instalarlo otra vez.",
                 "Desinstalar" if st.installed else "Limpiar", "Cancelar", "warn", detail)
        if ok:
            self.start_uninstall(st)
        return ok

    def start_uninstall(self, st: pa.Status, runner=None):
        self.working = st.prog.key
        tile = self.tiles.get(st.prog.key)
        if tile:
            tile.set_state("Desinstalando…", "busy")
            tile.set_busy(True, "Cerrando el programa…")
        self.log(f"Programas: desinstalando {st.prog.name} desde la raíz…")

        def work():
            try:
                good, text = pa.uninstall(st.prog, self._bridge.line.emit, runner,
                                          step=lambda i, n, w: self._bridge.stage.emit(st.prog.key, i, n, w))
            except Exception as e:  # noqa: BLE001
                good, text = False, f"No se pudo desinstalar {st.prog.name}: {e}"
            self._bridge.done.emit(st.prog.key, good, text)
        threading.Thread(target=work, daemon=True, name=f"desinstalar-{st.prog.key}").start()

    def _line(self, text: str):
        """Cada paso de desinstalar o instalar: al registro y, en la fila, en qué va."""
        self.log(text)
        tile = self.tiles.get(self.working or "")
        if tile is not None and text.startswith(tile.st.prog.name + ":"):
            tile.meta.setText(text.split(":", 1)[1].strip())

    def _finished(self, key: str, good: bool, text: str):
        self.working = None
        self.deep.pop(key, None)                            # (21-dic-2026, revisión) lo encontrado ya no está
        self.log(("✓ " if good else "⚠ ") + text)
        self.refresh()
        tile = self.tiles.get(key)
        if tile:
            tile.set_state("✓ Desinstalado" if good else "⚠ No terminó", "ok" if good else "error")
            tile.setToolTip(text)
            tile.meta.setText(text)
        self._show_report(key)
        try:
            from rawflow import ux
            ux.toast(self.window().centralWidget() if hasattr(self.window(), "centralWidget") else self.window(),
                     text, "ok" if good else "error")
        except Exception:  # noqa: BLE001
            pass
