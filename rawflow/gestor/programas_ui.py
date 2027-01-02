"""⚙ Ajustes › pestaña «Programas»: los programas que usa RawFlow, como un gestor de aplicaciones. Arriba, un resumen
(instalados, actualizaciones, espacio en disco); debajo, una fila por programa con su icono de verdad (apagado, en gris,
si no está instalado), el paso de RawFlow en que se usa, su versión, su carpeta, lo que ocupa y su estado. Clic derecho
(o ⋯): «Descargar el programa», «Verificar actualizaciones», «Abrir su carpeta» y «Desinstalar desde la raíz…»; mientras
se desinstala, la fila enseña una barra y en qué va. La lógica está en programas_admin.py.
(21-dic-2026, «sigue puliendo más la interfaz de programas»)"""
from __future__ import annotations

import math
import os
import sys
import threading
from pathlib import Path
from collections.abc import Callable

from PySide6.QtCore import QObject, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QApplication, QDialog, QFileIconProvider, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu,
                               QProgressBar, QPushButton, QVBoxLayout, QWidget)

from rawflow import programas_admin as pa
from rawflow import theme as T
from rawflow import dibujos as dib
from rawflow.widgets import ElidedLabel, hide_from_capture, set_button_icon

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
QLabel#progMeta {{ color:{T.FAINT}; font-size:11px; }}
QLabel#progPill {{ border-radius:10px; font-size:11px; font-weight:700; padding:3px 10px; }}
QLabel#progPill[kind="ok"] {{ background:rgba({T.OK_RGB},0.12); color:{T.OK}; border:1px solid rgba({T.OK_RGB},0.35); }}
QLabel#progPill[kind="warn"] {{ background:rgba(255,181,71,0.12); color:{T.WARN}; border:1px solid rgba(255,181,71,0.35); }}
QLabel#progPill[kind="off"] {{ background:transparent; color:{T.FAINT}; border:1px solid {T.BORDER}; }}
QLabel#progPill[kind="busy"] {{ background:rgba({T.ACCENT_RGB},0.10); color:{T.ACCENT}; border:1px solid {T.ACCENT_DIM}; }}
QLabel#progPill[kind="error"] {{ background:rgba(255,107,107,0.12); color:{T.DANGER}; border:1px solid rgba(255,107,107,0.4); }}
QPushButton#progAct {{ background:transparent; border:1px solid {T.BORDER_HI}; border-radius:9px; color:{T.TEXT};
    font-size:12px; font-weight:600; padding:6px 14px; }}
QPushButton#progAct:hover {{ background:{T.SURFACE_HOVER}; border-color:{T.MUTED}; }}
QPushButton#progAct:disabled {{ color:{T.FAINT}; border-color:{T.BORDER}; }}
QPushButton#progMore {{ background:transparent; border:none; border-radius:8px; }}
QPushButton#progMore:hover {{ background:{T.SURFACE_HOVER}; }}
QFrame#progStat {{ background:{T.SURFACE}; border:1px solid {T.BORDER}; border-radius:12px; }}
QFrame#progStat QLabel {{ background:transparent; }}
QLabel#progStatNum {{ color:{T.TEXT}; font-size:20px; font-weight:700; }}
QLabel#progStatLbl {{ color:{T.MUTED}; font-size:11px; font-weight:600; }}
QLabel#progStart {{ background:rgba(255,181,71,0.10); border:1px solid rgba(255,181,71,0.35); border-radius:7px;
    color:{T.WARN}; font-size:11px; font-weight:700; padding:1px 7px; }}
QFrame#progDetails {{ background:{T.BG}; border:1px solid {T.BORDER}; border-radius:10px; }}
QFrame#progDetails QLabel {{ background:transparent; }}
QLabel#progKey {{ color:{T.FAINT}; font-size:11px; font-weight:700; letter-spacing:0.6px; }}
QLabel#progVal {{ color:{T.TEXT}; font-size:12px; }}
QLabel#progList {{ color:{T.MUTED}; font-size:11px; }}
QFrame#progCheck {{ background:{T.SURFACE}; border:1px solid {T.BORDER_HI}; border-radius:14px; }}
QFrame#progCheck[kind="ok"] {{ border-color:rgba({T.OK_RGB},0.38); }}
QFrame#progCheck[kind="warn"] {{ border-color:rgba(255,181,71,0.42); }}
QFrame#progCheck[kind="error"] {{ border-color:rgba(255,107,107,0.45); }}
QFrame#progCheck QLabel {{ background:transparent; }}
QLabel#checkTitle {{ color:{T.TEXT}; font-size:15px; font-weight:700; }}
QLabel#checkWhen {{ color:{T.FAINT}; font-size:11px; }}
QLabel#checkName {{ color:{T.TEXT}; font-size:12px; font-weight:700; }}
QLabel#checkLine {{ color:{T.TEXT}; font-size:12px; }}
QLabel#checkLine[kind="info"] {{ color:{T.MUTED}; }}
QLabel#checkLine[kind="aviso"] {{ color:{T.WARN}; }}
QLabel#checkLine[kind="mal"] {{ color:{T.DANGER}; }}
QProgressBar#progBar {{ background:{T.BG}; border:none; border-radius:2px; max-height:4px; }}
QProgressBar#progBar::chunk {{ background:{T.ACCENT}; border-radius:2px; }}
"""
if T.NUEVA:
    TILE_QSS += f"""
QFrame#progRow {{ border:none; border-radius:22px; }}
QFrame#progRow:hover {{ background:{T.SURFACE_2}; }}
QFrame#progRow[off="true"] {{ background:transparent; border:none; }}
QLabel#progIconBox {{ border:none; border-radius:15px; }}
QLabel#progName {{ font-weight:500; }}
QLabel#progStep {{ background:{T.SURFACE_2}; border:none; border-radius:9px; font-weight:500; padding:2px 9px; }}
QFrame#progRow QLabel#progStart {{ background:rgba(255,181,71,0.13); border:none; border-radius:10px; font-size:11px; font-weight:600; padding:4px 10px; }}
QPushButton#progAct {{ background:{T.SURFACE_2}; border:none; border-radius:15px; font-weight:500; padding:0 16px; min-height:32px; max-height:32px; }}
QPushButton#progMore {{ border-radius:15px; }}
QFrame#progStat, QFrame#progCheck {{ border:none; border-radius:22px; }}
QLabel#progStatNum {{ font-size:21px; font-weight:500; }}
QLabel#progStatLbl {{ font-weight:500; }}
QFrame#progDetails {{ border:none; border-radius:18px; }}
"""
    TILE_QSS = T.fino(TILE_QSS)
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
        from rawflow.ui.iconos import qta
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


def install_dir(st: pa.Status) -> Path | None:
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
            from rawflow.ui.iconos import qta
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
    checked = Signal(str, bool, str)    # (clave, bien, texto) al terminar de mirar el perfil en su app (Imagen)
    looked = Signal(str, str)           # (clave, «ok» | «nueva» | «nose») al terminar de buscar su versión nueva; («», «») = todos
    updated = Signal(str, bool, str)    # (clave, bien, texto) al terminar de actualizarlo


class CuentaDialog(QDialog):
    """(21-dic-2026) Correo y contraseña de un programa, para que RawFlow inicie sesión por ti. Se guardan cifrados en
    este equipo (rawflow/cuentas.py: un archivo de la carpeta de RawFlow que solo abre tu usuario de Windows), nunca en su registro ni en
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
            QCheckBox {{ color:{T.MUTED}; font-size:12px; }}""" + ("" if not T.NUEVA else f"""
            QLineEdit {{ background:{T.SURFACE_2}; border:1px solid transparent; border-radius:16px; padding:10px 14px; }}
            QLineEdit:focus {{ border-color:{T.MUTED}; }}
            QLabel#cuKey {{ font-size:13px; font-weight:500; }}"""))
        outer.addWidget(card)
        from rawflow.ux_dialogos import _pieza
        _pieza(self, outer, card)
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
        # (21-dic-2026, «para todos los programas») en los que RawFlow no puede escribirla, se dice por qué
        sub = QLabel("RawFlow inicia sesión por ti cuando la pida." if cuentas.auto(key) else
                     f"A mano para cuando la pida. RawFlow no la escribe por ti: {cuentas.NOTA.get(key, 'no ve su pantalla de entrada')}.",
                     objectName="rfText")
        sub.setWordWrap(True)
        sub.setMinimumWidth(420)
        lay.addWidget(sub)
        lay.addSpacing(4)
        have = cuentas.load(key)
        lay.addWidget(QLabel(T.rotulo("CORREO"), objectName="cuKey"))
        self.mail = QLineEdit(have[0] if have else "")
        self.mail.setPlaceholderText("tu@correo.com")
        self.mail.setAccessibleName("Correo")
        lay.addWidget(self.mail)
        lay.addWidget(QLabel(T.rotulo("CONTRASEÑA O CLAVE DE LICENCIA" if key == "jpegmini" else "CONTRASEÑA"),
                             objectName="cuKey"))
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw.setPlaceholderText("•••••••• (guardada)" if have else "tu contraseña")
        self.pw.setAccessibleName("Contraseña")
        lay.addWidget(self.pw)
        self.show_pw = QCheckBox("Ver")
        self.show_pw.setAccessibleName("Ver la contraseña")
        self.show_pw.toggled.connect(lambda on: self.pw.setEchoMode(
            QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        lay.addWidget(self.show_pw)
        safe = QHBoxLayout()                               # el candado se cierra al abrir la ventana; la explicación entera, al mirarlo
        safe.setSpacing(8)
        self.candado = dib.Dibujo("permiso", 22, caja=False)
        safe.addWidget(self.candado)
        txt = QLabel("Cifrada, solo en este equipo", objectName="cuSafe")
        txt.setToolTip(f"Se guarda en {cuentas.donde()}: solo la abre tu usuario de este equipo. No sale a internet ni aparece en los "
                       "registros o informes de RawFlow.")
        safe.addWidget(txt, 1)
        lay.addLayout(safe)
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
        self.btn_ok.setStyleSheet("" if T.NUEVA else "padding:9px 22px; font-size:14px;")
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
            self.msg.setText(f"No se pudo guardar en {cuentas.donde()}.")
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
        self.candado.vueltas.toca(2)


class ProgramTile(QFrame):
    """Una fila: su icono con su insignia (cómo está) | nombre, paso, versión y tamaño | avisos | acción | ⋯
    (25-dic-2026, «menos texto y más motions») «Instalado» lo dice la insignia; qué hace y su carpeta, el rincón de la barra al mirarla (y
    su ficha); «Desinstalar» es solo su papelera hasta que te acercas."""

    def __init__(self, page: ProgramsPage, st: pa.Status):
        super().__init__(objectName="progRow")
        self.page, self.st = page, st
        self.size_text = ""
        self.fuente = ("", "") if st.installed or st.rest else pa.install_source(st.prog)      # de dónde saldría «Instalar»
        self.setProperty("off", not st.installed)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: self.page.show_menu(self, self.mapToGlobal(pos)))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 8, 8)
        outer.setSpacing(10)
        lay = QHBoxLayout()
        lay.setSpacing(14)
        outer.addLayout(lay)
        self.details: QFrame | None = None             # su ficha (se arma al abrirla)
        self.startup = pa.startup_items(st.prog) if st.installed else []
        self.icon = QLabel(objectName="progIconBox")
        self.icon.setFixedSize(46, 46)
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon.setPixmap(program_icon(st, 30))
        self.insignia = dib.Insignia(self.icon)
        self.insignia.move(27, 27)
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
        tags = QHBoxLayout()                               # sus avisos, delante de los botones
        tags.setSpacing(6)
        self.preset_chip = None
        if st.installed:
            from rawflow import preajustes
            if preajustes.status(st.prog.key)[0] in ("falta", "sin_datos"):
                self.preset_chip = QLabel("Sin preajuste", objectName="progStart")
                self.preset_chip.setToolTip(f"Le falta el preajuste «{preajustes.NAME}»: ábrelo una vez o pulsa «Poner "
                                            "preajuste» en su ficha")
                tags.addWidget(self.preset_chip, 0, Qt.AlignmentFlag.AlignVCenter)
        self.start_chip = None
        if self.startup:                                   # se abre solo al encender el equipo
            self.start_chip = QLabel("Arranca solo", objectName="progStart")
            self.start_chip.setToolTip("Arranca con Windows:\n" + "\n".join(self.startup))
            tags.addWidget(self.start_chip, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addStretch(1)
        col.addLayout(top)
        what = what or st.prog.what
        self.what = QLabel(what[:1].upper() + what[1:], self)      # (no se ve en la fila: lo cuenta el rincón al mirarla)
        self.what.hide()
        self.titulo, self.dibujo, self._retrato = st.prog.name, None, None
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
        if tags.count():
            lay.addLayout(tags)
        self.state = QLabel(objectName="progPill")
        self.state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.state, 0, Qt.AlignmentFlag.AlignVCenter)
        # (28-dic-2026) con una versión nueva que RawFlow sabe poner
        self.upd = dib.BotonAbre("bajar", "Actualizar", T.ACCENT, siempre=True)
        self.upd.setToolTip("Baja la versión nueva, comprueba su firma y la instala. No borra nada suyo")
        self.upd.clicked.connect(lambda: self.page.ask_update(self.st))
        self.upd.hide()
        lay.addWidget(self.upd, 0, Qt.AlignmentFlag.AlignVCenter)
        if st.installed:
            self.act = dib.BotonAbre("papelera", "Desinstalar", T.DANGER)
            self.act.clicked.connect(lambda: self.page.ask_uninstall(self.st))
        elif st.rest:                                      # ya quitado, pero dejó restos
            self.act = dib.BotonAbre("papelera", "Limpiar restos", T.DANGER, siempre=True)
            self.act.clicked.connect(lambda: self.page.ask_uninstall(self.st))
        else:
            self.act = dib.BotonAbre("bajar", "Instalar", T.ACCENT, siempre=True)
            self.act.setToolTip({"guardado": f"Con su instalador guardado: {Path(self.fuente[1]).name}",
                                 "bajar": "Baja su instalador oficial, comprueba su firma y lo instala",
                                 "pagina": "Abre su página: pide iniciar sesión"}.get(self.fuente[0], ""))
            self.act.clicked.connect(lambda: self.page.ask_install(self.st))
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
        set_button_icon(self.caret, "ph.caret-down-bold", T.MUTED, 16)
        self.caret.setFixedSize(30, 30)
        self.caret.setCursor(Qt.CursorShape.PointingHandCursor)
        self.caret.setToolTip("Ver su ficha")
        self.caret.setAccessibleName(f"Ficha de {st.prog.name}")
        self.caret.clicked.connect(self.toggle_details)
        lay.addWidget(self.caret, 0, Qt.AlignmentFlag.AlignVCenter)
        self.set_meta()
        self.set_state()

    @property
    def que(self) -> str:
        """Lo que cuenta el rincón de la barra: qué hace y dónde está."""
        d = install_dir(self.st) if self.st.installed else None
        return self.what.text() + "." + (f"\n{d}" if d else "")

    def escena(self, p, r, t) -> None:
        """Su icono en grande, que respira."""
        if self._retrato is None:
            self._retrato = program_icon(self.st, 56)
        k = 56 * (0.86 + 0.14 * min(1.0, t * 5 or 1.0)) + 1.5 * math.sin(t * 2.4)
        c = r.center()
        p.setRenderHint(p.RenderHint.SmoothPixmapTransform)
        p.drawPixmap(QRectF(c.x() - k / 2, c.y() - k / 2, k, k), self._retrato, QRectF(self._retrato.rect()))

    def enterEvent(self, e):  # noqa: N802
        self.act.abre(True)
        if self.page.explica is not None and not T.NUEVA:
            self.page.explica.muestra(self)
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        self.act.abre(self.act.hasFocus())
        if self.page.explica is not None:
            self.page.explica.calla(self)
        super().leaveEvent(e)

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
        anim.spin_icon(self.caret, 180 if opening else 0)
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
        if st.installed and st.prog.key == "imagen":       # (23-dic-2026) cuáles tiene marcadas ahora mismo
            from rawflow import imagen_win as iw
            now = iw.tools_now()
            rows.append(("HERRAMIENTAS", "RawFlow activa en cada evento: " + iw.tools_names() if now is None else
                         ("⚠ " if [k for k in iw.TOOLS_ON if k not in now] else "✓ ") + "Activadas ahora: "
                         + (iw.tools_names(now) or "ninguna (RawFlow las activa al crear el próximo evento)")))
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
            more = f"\n… y {len(lines) - 5} más" if len(lines) > 5 else ""
            tail = "" if deep is not None else "\nY lo que encuentre a fondo en el registro y el disco"
            if pl.count() or st.installed:
                rows.append(("AL DESINSTALAR" if st.installed else "RESTOS EN EL EQUIPO",
                             (f"Se borran {pl.count()}: {pl.summary()}\n" + "\n".join(lines[:5]) + more
                              if pl.count() else "Solo el programa") + tail))
        from rawflow import cuentas
        self.account_btn = None
        if st.prog.key in cuentas.NAMES:
            mail = cuentas.email(st.prog.key)
            if cuentas.auto(st.prog.key):
                rows.append(("CUENTA", f"{cuentas.masked(mail)} · RawFlow inicia sesión solo" if mail else
                             "Sin guardar: si pide iniciar sesión, RawFlow te avisa"))
            else:                                  # (se guarda, pero RawFlow no la escribe: se dice por qué)
                rows.append(("CUENTA", (f"{cuentas.masked(mail)} · guardada en {cuentas.donde()}" if mail else
                                        "Sin cuenta guardada") + f". RawFlow no la escribe: {cuentas.NOTA[st.prog.key]}"))
        found = self.page.deep.get(st.prog.key)
        if found is not None:
            extra = (pl.count() - pa.plan(st.prog).count()) if pl is not None else 0
            rows.append(("BÚSQUEDA A FONDO", f"{found.scanned:,} claves del registro y los accesos directos mirados · "
                                             f"{max(extra, 0)} restos más que la lista fija"))
        if st.prog.note:
            rows.append(("NOTA", st.prog.note))
        self.detail_vals: dict[str, QLabel] = {}
        self.deep_btn = None
        fila = QHBoxLayout()                               # sus botones, uno al lado del otro
        fila.setSpacing(8)
        g.addLayout(fila, len(rows), 1)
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
            fila.addWidget(self.deep_btn)
        if st.prog.key in cuentas.NAMES:
            self.account_btn = QPushButton("Cambiar cuenta" if cuentas.email(st.prog.key) else "Guardar cuenta",
                                           objectName="progAct")
            self.account_btn.setIcon(_qta("ph.user-circle", T.TEXT))
            self.account_btn.setIconSize(QSize(14, 14))
            self.account_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.account_btn.clicked.connect(lambda: self.page.edit_account(self.st))
            fila.addWidget(self.account_btn)
        self.preset_btn = None
        if pk in ("falta", "sin_datos"):                    # poner su preajuste «CINEMA» desde aquí
            self.preset_btn = QPushButton(f"Poner preajuste «{preajustes.NAME}»", objectName="progAct")
            self.preset_btn.setIcon(_qta("ph.magic-wand", T.TEXT))
            self.preset_btn.setIconSize(QSize(14, 14))
            self.preset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.preset_btn.clicked.connect(lambda: self.page.put_preset(self.st))
            fila.addWidget(self.preset_btn)
        fila.addStretch(1)
        for i, (k, v) in enumerate(rows):
            kl = QLabel(k.capitalize().replace("windows", "Windows") if T.NUEVA else k, objectName="progKey")
            g.addWidget(kl, i, 0, Qt.AlignmentFlag.AlignTop)
            vl = QLabel(v, objectName="progList" if k in ("AL DESINSTALAR", "RESTOS EN EL EQUIPO") else "progVal")
            if T.NUEVA and v.startswith("⚠ "):               # (1-ene-2027: el ⚠ salía como un emoji de colores y descuadraba su renglón)
                vl.setText(v[2:])
                vl.setStyleSheet(f"color:{T.WARN};")
            vl.setWordWrap(True)
            vl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            vl.setCursor(Qt.CursorShape.IBeamCursor)
            g.addWidget(vl, i, 1)
            self.detail_vals[k] = vl
        return f

    def set_meta(self):
        st = self.st
        if st.installed:
            parts = [x for x in (st.version or "Instalado", self.size_text) if x]
        elif st.rest:
            parts = [f"Dejó {st.rest} resto{'s' if st.rest > 1 else ''}"]
        else:
            parts = [{"guardado": "Instalador guardado", "bajar": "Se baja solo", "pagina": "Pide iniciar sesión"}.get(
                self.fuente[0], "Sin instalador")]
        self.meta.setText("  ·  ".join(parts))

    def set_state(self, text: str = "", kind: str = ""):
        """`text` «» = lo de siempre (instalado, sin instalar o con restos): eso ya lo dice la insignia, sin pastilla."""
        callado = not text and not (self.st.rest and not self.st.installed)
        if not text:
            if self.st.installed:
                text, kind = "● Instalado", kind or "ok"
            elif self.st.rest:
                n = self.st.rest
                text, kind = f"queda{'n' if n > 1 else ''} {n} resto{'s' if n > 1 else ''}", kind or "warn"
            else:
                text, kind = "○ No instalado", kind or "off"
        self.state.setText(text)
        self.state.setVisible(not callado)
        if self.preset_chip is not None:
            self.preset_chip.setVisible(callado)            # (el Chequeo ya dice cómo quedó su preajuste)
        self.state.setProperty("kind", kind)
        self.state.style().unpolish(self.state)
        self.state.style().polish(self.state)
        self.insignia.pon("warn" if callado and self.preset_chip is not None else kind)
        self.icon.setAccessibleName(text)

    def set_busy(self, on: bool, text: str = ""):
        self.bar.setRange(0, 0)
        self.bar.setVisible(on)
        self.act.setEnabled(not on)
        self.upd.setEnabled(not on)
        self.setProperty("busy", on)
        self.style().unpolish(self)
        self.style().polish(self)
        if text:
            self.meta.setText(text)


class CheckCard(QFrame):
    """(23-dic-2026, «mejora el chequeo de los programas para revisar que los perfiles estén instalados correctamente») El
    resultado del «Chequeo» encima de la lista: cada programa con lo que se miró, renglón a renglón. Antes solo quedaba
    una frase recortada en cada fila y el resto se escondía en su globo de ayuda."""
    ICONS = {"ok": ("ph.check-bold", T.OK), "puesto": ("ph.magic-wand", T.ACCENT), "info": ("ph.info", T.FAINT),
             "aviso": ("ph.warning", T.WARN), "mal": ("ph.x-bold", T.DANGER)}

    def __init__(self, page: ProgramsPage, title: str, kind: str, rows):
        """`rows`: [(nombre, [(«ok» | «puesto» | «info» | «aviso» | «mal», texto)])], en el orden de los pasos."""
        super().__init__(objectName="progCheck")
        self.setProperty("kind", kind)
        self.lines: list = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 10, 14)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(10)
        self.title = QLabel(title, objectName="checkTitle")
        head.addWidget(self.title)
        from rawflow import timing
        head.addWidget(QLabel(f"a las {timing.clock()}", objectName="checkWhen"), 0, Qt.AlignmentFlag.AlignVCenter)
        head.addStretch(1)
        self.btn_close = QPushButton("", objectName="progMore")
        self.btn_close.setIcon(_qta("ph.x", T.MUTED))
        self.btn_close.setIconSize(QSize(15, 15))
        self.btn_close.setFixedSize(28, 28)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setToolTip("Cerrar")
        self.btn_close.setAccessibleName("Cerrar el resultado del chequeo")
        self.btn_close.clicked.connect(page.hide_card)
        head.addWidget(self.btn_close)
        lay.addLayout(head)
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(4)
        g.setColumnStretch(2, 1)
        r = 0
        for i, (name, lines) in enumerate(rows):
            if i:
                g.setRowMinimumHeight(r, 6)                  # (un respiro entre programas)
                r += 1
            nl = QLabel(name, objectName="checkName")
            nl.setMinimumWidth(128)
            g.addWidget(nl, r, 0, Qt.AlignmentFlag.AlignTop)
            for k, text in lines:
                icon, color = self.ICONS[k]
                ic = QLabel()
                ic.setPixmap(_qta(icon, color).pixmap(14, 14))
                ic.setFixedWidth(18)
                g.addWidget(ic, r, 1, Qt.AlignmentFlag.AlignTop)
                tl = QLabel(text, objectName="checkLine")
                tl.setProperty("kind", k)
                tl.setWordWrap(True)
                tl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                g.addWidget(tl, r, 2)
                self.lines.append((name, k, text))
                r += 1
        lay.addLayout(g)


class _Stat(QFrame):
    def __init__(self, icon: str, label: str):
        super().__init__(objectName="progStat")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(12)
        ic = QLabel()
        ic.setPixmap(_qta(icon, T.ACCENT).pixmap(22, 22))
        lay.addWidget(ic)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.num = dib.Rodillo("—", objectName="progStatNum")
        col.addWidget(self.num)
        col.addWidget(QLabel(label, objectName="progStatLbl"))
        lay.addLayout(col, 1)


class ProgramsPage(QWidget):
    """La pestaña entera. `log(texto)` va al registro de RawFlow; `busy()` dice si hay un evento en marcha (entonces
    no se desinstala nada)."""

    def __init__(self, log: Callable[[str], None] = lambda s: None, busy: Callable[[], bool] = lambda: False,
                 parent=None, explica=None):
        super().__init__(parent)
        self.log, self.busy, self.explica = log, busy, explica      # `explica`: el rincón de la barra de Ajustes (dibujos.Explica)
        self.setStyleSheet(TILE_QSS)
        self.tiles: dict[str, ProgramTile] = {}
        self._bridge = _Bridge()
        self._bridge.done.connect(self._finished)
        self._bridge.line.connect(self._line)               # (el registro se toca solo desde el hilo principal)
        self._bridge.size.connect(self._size_ready)
        self._bridge.deep.connect(self._deep_ready)
        self._bridge.got.connect(self._got)
        self._bridge.installed.connect(self._installed)
        self._bridge.stage.connect(self._stage)
        self._bridge.checked.connect(self._checked)
        self._bridge.looked.connect(self._looked)
        self._bridge.updated.connect(self._updated)
        self.looking = False                               # buscando versiones nuevas
        self.deep: dict[str, object] = {}                  # clave → resultado de «Buscar a fondo»
        self.deep_busy: str | None = None
        self._batch = 0
        self._sizes: dict[str, int] = {}
        self.working: str | None = None
        self.checking: str | None = None                # el programa cuya app se abrió para el «Chequeo» (Imagen)
        self.check_res: dict[str, object] = {}             # clave → preajustes.Chequeo del último «Chequeo»
        self.mirados: dict[str, tuple[str, str]] = {}      # clave → (su versión, lo que contestó) en la última búsqueda de versiones nuevas
        self.pregunto = True                               # ¿había alguno a quien preguntarle?
        self.faltan: set[str] = set()                      # a los que se les ha preguntado y aún no contestan
        self.solo = ""                                     # «Verificar actualizaciones» de un solo programa
        self.card: CheckCard | None = None              # su resultado, encima de la lista
        self._chk_stop = self._chk_quiet = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        stats = QHBoxLayout()
        stats.setSpacing(10)
        self.stat_inst = _Stat("ph.check-circle", "instalados")
        self.stat_upd = _Stat("ph.arrow-circle-up", "actualizaciones")
        self.stat_disk = _Stat("ph.hard-drives", "en disco")
        for s in (self.stat_inst, self.stat_upd, self.stat_disk):
            stats.addWidget(s, 1)
        lay.addLayout(stats)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.btn_check = QPushButton("Actualizaciones", objectName="progAct")
        self.btn_check.setToolTip("Mira si algún programa tiene una versión nueva")
        self.btn_check.setIcon(_qta("ph.arrows-clockwise", T.TEXT))
        self.btn_check.setIconSize(QSize(15, 15))
        self.btn_check.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_check.clicked.connect(self._gira_y_mira)
        bar.addWidget(self.btn_check)
        # (22-dic-2026, el usuario: «crea un botón a la par de buscar actualización que diga Chequeo y revise que todos los
        # programas tengan su perfil hecho»)
        self.btn_profiles = QPushButton("Chequeo", objectName="progAct")
        self.btn_profiles.setIcon(_qta("ph.checks", T.TEXT))
        self.btn_profiles.setIconSize(QSize(15, 15))
        self.btn_profiles.setToolTip("Mira que cada programa tenga su perfil y lo que necesita. Lo que falte, lo pone")
        self.btn_profiles.setAccessibleName("Chequeo de los perfiles")
        self.btn_profiles.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_profiles.clicked.connect(self.check_profiles)
        bar.addWidget(self.btn_profiles)
        bar.addStretch(1)
        self.btn_refresh = QPushButton("", objectName="progAct")
        set_button_icon(self.btn_refresh, "ph.arrow-counter-clockwise", T.TEXT, 15)
        self.btn_refresh.setToolTip("Volver a buscar los programas")
        self.btn_refresh.setAccessibleName("Actualizar lista")
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.clicked.connect(self.refresh)
        bar.addWidget(self.btn_refresh)
        lay.addLayout(bar)
        self.card_box = QVBoxLayout()
        lay.addLayout(self.card_box)
        self.list = QVBoxLayout()
        self.list.setSpacing(6)
        lay.addLayout(self.list)
        lay.addStretch(1)
        self.refresh()

    def piezas(self) -> list:
        """Lo que entra, una cosa tras otra, al llegar a la pestaña (dibujos.entra)."""
        return [self.stat_inst, self.stat_upd, self.stat_disk, self.btn_profiles, self.btn_check, self.btn_refresh, self.card,
                *self.tiles.values()]

    def _gira_y_mira(self):
        if not self.look_all():
            return self._ocupado()
        for t in self.tiles.values():                      # cada insignia vuelve a saltar: se ha mirado
            k, t.insignia.kind = t.insignia.kind, ""
            t.insignia.pon(k)

    def _ocupado(self) -> None:
        """(1-ene-2027) Con otro trabajo en marcha, el botón no hacía nada y no decía por qué."""
        from rawflow.ux_dialogos import tell
        tell(self.window(), "Espera un momento", "Está terminando otro trabajo con un programa.", "info")

    def _verifica(self, st: pa.Status) -> None:
        """«Verificar actualizaciones» del menú ⋯ (1-ene-2027: solo repetía lo que ya se sabía, sin preguntar a nadie)."""
        if not st.installed:
            self.check(st)
        elif not self.look_all(solo=st.prog.key):
            self._ocupado()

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
        busy = self.working or self.deep_busy               # (21-dic-2026, revisión) si se rehace la lista a mitad de
        if busy in self.tiles:                              # un trabajo, su fila sigue ocupada (barra, sin botones)
            self.tiles[busy].set_busy(True, "Sigue en marcha…")
            self.tiles[busy].set_state("Trabajando…", "busy")
        self._update_count()
        if not self.checking:                               # (lista nueva: lo del «Chequeo» de antes ya no cuenta…
            self.check_res = {}
            self._drop_card()
        for k in self.check_res:                            # …salvo que siga en marcha con la app de Imagen)
            if k != self.checking:
                self._show_check(k)
        for k, (ver, kind) in list(self.mirados.items()):   # (1-ene-2027) lo que ya contestó cada uno al buscar versiones, si sigue siendo el mismo
            if k in self.tiles and k != busy and k not in self.check_res and k not in self.faltan and self.tiles[k].st.version == ver:
                self.check(self.tiles[k].st, kind, callado=True)
        for k in self.faltan & set(self.tiles):            # (la lista rehecha a mitad de una búsqueda: los que faltan, siguen buscándose)
            self.tiles[k].set_state("Buscando…", "busy")
        self._measure([s for s in sts if s.installed])

    def _update_count(self):
        """Actualizaciones esperando (sin internet: lo que ya bajaron o anunciaron sus actualizadores)."""
        n = 0
        for t in self.tiles.values():
            if t.st.installed and t.st.prog.key not in self.faltan:
                try:
                    if pa.check_update(t.st)[0] == "nueva":
                        n += 1
                        self._nueva(t)
                except Exception:  # noqa: BLE001
                    pass
        self.stat_upd.num.setText(str(n) if n else "…" if self.faltan else "Al día")

    def _measure(self, sts):
        """Lo que ocupa cada uno, en segundo plano (DxO tiene decenas de miles de archivos)."""
        self._batch += 1
        batch, todo = self._batch, [(s.prog.key, install_dir(s)) for s in sts]
        self._sizes = {}
        self.stat_disk.num.setText("…" if todo else "0 B")

        def work():
            for key, d in todo:
                try:
                    if batch != self._batch:               # (22-dic-2026) lista rehecha: esta medida ya no la espera nadie
                        return
                    self._bridge.size.emit(batch, key, dir_size(d) if d else 0)
                except RuntimeError:                       # la página se cerró mientras medía
                    return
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
                if key in self.check_res:                  # (lo que dijo el «Chequeo» sigue a la vista)
                    t.meta.setText(self.check_res[key].text)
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
        # (1-ene-2027, «en las esquinas tiene un efecto raro») sin la sombra de rectángulo de Windows, y transparente fuera de sus esquinas redondas
        m.setWindowFlags(m.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        m.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        m.setStyleSheet(MENU_QSS)
        a = m.addAction(_qta("ph.download-simple", T.TEXT), "Descargar e instalar", lambda: self.ask_install(st))
        a.setEnabled(not st.installed and self.working is None)
        m.addAction(_qta("ph.globe", T.TEXT), "Abrir su página de descarga", lambda: self.download(st))
        m.addAction(_qta("ph.arrows-clockwise", T.TEXT), "Verificar actualizaciones", lambda: self._verifica(st))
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

    # ---------------------------------------------------------------- versiones nuevas (28-dic-2026: buscarlas de verdad y ponerlas)
    def _nueva(self, tile: ProgramTile) -> None:
        from rawflow import actualizar
        tile.set_state("↑ Actualización", "warn")
        self._boton(tile, tile.st.prog.key in actualizar.SABE)

    @staticmethod
    def _boton(tile: ProgramTile, la_pone: bool) -> None:
        """«Actualizar» (la pone RawFlow) o «Abrir» (se actualiza él solo al abrirse; Bridge, con Creative Cloud)."""
        tile.upd.setText("Actualizar" if la_pone else "Abrir")
        tile.upd.setToolTip("Baja la versión nueva, comprueba su firma y la instala. No borra nada suyo" if la_pone else
                            "Abre Creative Cloud, que es quien la pone" if tile.st.prog.key == "bridge" else "Lo abre: se actualiza él solo")
        tile.upd.show()

    def look_all(self, sin: str = "", solo: str = "") -> bool:
        """«Actualizaciones»: pregunta de cada programa si hay una versión más nueva, uno tras otro, y lo va diciendo en su fila. `sin`: el que se
        acaba de actualizar, que ya se sabe cómo está. `solo`: nada más ese (su menú ⋯)."""
        if self.looking or self.working or self.deep_busy:
            return False
        todos = [t.st for t in self.tiles.values() if t.st.installed and t.st.prog.key != sin and solo in ("", t.st.prog.key)]
        from rawflow import actualizar
        if self.busy():                                    # (con un evento en marcha no se abre ningún programa: de Arams, lo que ya se sabe)
            for s in [s for s in todos if s.prog.key == "arams"]:
                todos.remove(s)
                self.check(s)
        if not todos:
            return True
        self.looking, self.pregunto = True, any(s.prog.key in actualizar.PREGUNTA for s in todos)
        self.faltan, self.solo = {s.prog.key for s in todos}, solo
        self.btn_check.setEnabled(False)
        self.btn_profiles.setEnabled(False)                # (los dos escriben en las mismas filas)
        self.btn_check.setText("Buscando…")
        for s in todos:
            t = self.tiles[s.prog.key]
            t.set_state("Buscando…", "busy")
            if s.prog.key == "arams":
                t.meta.setText("Le pregunto a Arams: se abre unos segundos, sin ponerse delante…")
        self.stat_upd.num.setText("…")

        # (1-ene-2027) a todos a la vez, y cada fila contesta en cuanto lo sabe: Arams tarda unos segundos y los demás no tienen por qué esperarle
        import queue
        dicho: queue.SimpleQueue = queue.SimpleQueue()

        def work():
            for s in todos:
                threading.Thread(target=lambda s=s: dicho.put((s.prog.key, actualizar.mira(s.prog.key, s.version)[0])), daemon=True,
                                 name=f"version-{s.prog.key}").start()
            try:
                for _ in todos:
                    self._bridge.looked.emit(*dicho.get())
                self._bridge.looked.emit("", "")
            except RuntimeError:                           # (la página se cerró)
                pass
        threading.Thread(target=work, daemon=True, name="buscar-versiones").start()
        return True

    def _looked(self, key: str, kind: str) -> None:
        if key:
            self.faltan.discard(key)
            t = self.tiles.get(key)
            if t is not None:
                self.mirados[key] = (t.st.version, kind)
                self.check(t.st, kind)
                self._update_count()
            return
        self.looking, self.faltan = False, set()
        self.btn_check.setEnabled(True)
        self.btn_profiles.setEnabled(True)
        self.btn_check.setText("Actualizaciones")
        self._update_count()
        una = self.tiles.get(self.solo)
        if una is not None:                                # (su menú ⋯: lo que se supo de ese, y nada más)
            return self._aviso(una.toolTip(), {"↑ Actualización": "warn", "✓ Al día": "ok"}.get(una.state.text(), "info"))
        if not self.pregunto:                              # (tras actualizar el único que publica su versión: no hay nada que añadir)
            return
        nuevas = [t.st.prog.name for t in self.tiles.values() if t.st.installed and pa.check_update(t.st)[0] == "nueva"]
        puestos = [t for t in self.tiles.values() if t.st.installed]
        vistos = [t.st.prog.name for t in puestos if t.state.text() in ("✓ Al día", "✓ Actualizado")]
        sin = [t.st.prog.name for t in puestos if t.state.text() == "Sin dato"]
        y_ = lambda ls: " y ".join([", ".join(ls[:-1]), ls[-1]] if len(ls) > 1 else ls)                      # noqa: E731
        text = (f"Hay versión nueva de {y_(nuevas)}." if nuevas else
                "No pude saber si hay versiones nuevas. Revisa la conexión." if not vistos else
                f"{y_(vistos)}: al día. Falta saber {y_(sin)}." if sin else
                f"Todo al día: {len(vistos)} programas." if len(vistos) > 1 else f"{vistos[0]}: al día.")
        self.log(f"Programas: {text}")
        self._aviso(text, "warn" if nuevas or not vistos else "ok")

    def _aviso(self, text: str, kind: str) -> None:
        try:
            from rawflow import ux
            ux.toast(self.window().centralWidget() if hasattr(self.window(), "centralWidget") else self.window(), text, kind)
        except Exception:  # noqa: BLE001
            pass

    def ask_update(self, st: pa.Status) -> bool:
        from rawflow import actualizar
        from rawflow.ux_dialogos import ask, tell
        if self.busy():
            tell(self.window(), "Hay un evento en marcha",
                 "Mientras RawFlow trabaja no se actualiza ningún programa. Espera a que termine.", "warn")
            return False
        if self.working or self.deep_busy or self.looking:
            tell(self.window(), "Espera un momento", "Está terminando otro trabajo con un programa.", "info")
            return False
        nueva = actualizar.NUEVAS.get(st.prog.key, "")
        if st.prog.key not in actualizar.SABE:
            return self._abre_y_se_pone(st, nueva)
        ok = ask(self.window(), f"¿Actualizar {st.prog.name}{' a la ' + nueva if nueva else ''}?",
                 "RawFlow la baja, comprueba que la firme su fabricante y la instala encima: tus ajustes y tu cuenta se quedan. "
                 "Si lo tienes abierto, se cierra." + ("\n\nWindows te pedirá permiso para instalarla." if st.prog.key == "arams" else ""),
                 "Actualizar", "Ahora no", "question")
        if ok:
            self.start_update(st)
        return ok

    def _abre_y_se_pone(self, st: pa.Status, nueva: str) -> bool:
        """(1-ene-2027) Los que se actualizan a sí mismos: RawFlow los abre, y al volver a buscar lo comprueba."""
        from rawflow import actualizar
        from rawflow.ux_dialogos import ask, tell
        quien = "Creative Cloud" if st.prog.key == "bridge" else st.prog.name
        if not ask(self.window(), f"¿Abrir {quien}?", (f"La {nueva} de {st.prog.name} la pone {'Creative Cloud' if quien != st.prog.name else 'él mismo'}: al abrirse, la busca. "
                   if nueva else f"{quien} mira si hay una versión nueva de {st.prog.name} al abrirse. ") + "Cuando acabe, vuelve aquí y pulsa «Actualizaciones».",
                   "Abrir", "Ahora no", "question"):
            return False
        que = ""
        try:
            que = actualizar.abre(st.prog.key, st.exe)
        except OSError as e:
            self.log(f"⚠ No se pudo abrir {quien}: {e}")
        if not que:
            tell(self.window(), f"No pude abrir {quien}", "Ábrelo tú desde el menú Inicio: al abrirse busca su versión nueva.", "warn")
            return False
        self.mirados.pop(st.prog.key, None)                # (puede cambiar en cuanto se ponga)
        self.log(f"Programas: abierto {quien} para que se actualice {st.prog.name}.")
        tile = self.tiles.get(st.prog.key)
        if tile:
            tile.set_state("↗ Abierto", "busy")
        return True

    def start_update(self, st: pa.Status, **falso) -> None:
        """`falso`: lo que cambian las pruebas (actualizar.actualiza)."""
        from rawflow import actualizar
        key = self.working = st.prog.key
        tile = self.tiles.get(key)
        if tile:
            tile.set_state("Actualizando…", "busy")
            tile.set_busy(True, "Bajando la versión nueva…")

        def work():
            try:
                good, text = actualizar.actualiza(st.prog, st.version, self._bridge.line.emit, lambda d, t: self._bridge.got.emit(key, d, t),
                                                  lambda i, n, w: self._bridge.stage.emit(key, i, n, w), **falso)
            except Exception as e:  # noqa: BLE001
                good, text = False, f"No se pudo actualizar {st.prog.name}: {e}"
            self._bridge.updated.emit(key, good, text)
        threading.Thread(target=work, daemon=True, name=f"actualizar-{key}").start()

    def _updated(self, key: str, good: bool, text: str) -> None:
        self.working = None
        self.log(("✓ " if good else "⚠ ") + text)
        self.refresh()
        tile = self.tiles.get(key)
        if tile:
            tile.set_state("✓ Actualizado" if good else "⚠ Sin actualizar", "ok" if good else "warn")
            tile.meta.setText(text)
            tile.setToolTip(text)
        self._aviso(text, "ok" if good else "warn")
        if good:                                           # (1-ene-2027, «ya no revisa las demás una vez actualizada») sigue con los otros
            self.mirados.pop(key, None)
            self.look_all(sin=key)

    def check(self, st: pa.Status, visto: str = "", callado: bool = False) -> str:
        """Lo que se sabe de su versión, en su fila. `visto`: lo que acaba de contestar al preguntar (actualizar.mira)."""
        kind, text = pa.check_update(st)
        if visto == "ok" and kind == "nose":
            kind, text = "ok", f"{st.prog.name} está al día ({st.version})."
        tile = self.tiles.get(st.prog.key)
        if tile:
            tile.upd.hide()
            if kind == "nueva":
                self._nueva(tile)
            else:
                if kind == "nose" and st.prog.key == "bridge":             # (lo sabe Creative Cloud: con abrirlo vuelve a mirar)
                    self._boton(tile, False)
                tile.set_state({"ok": "✓ Al día", "nose": "Sin dato", "no": "○ No instalado"}[kind], {"ok": "ok", "nose": "off", "no": "off"}[kind])
            tile.setToolTip(text)
            if kind != "no":
                corto = text if tile.upd.isHidden() else text.split(": ", 1)[-1].split(". ")[0]      # (qué hacer lo dice el botón de al lado; entero, en su globo)
                tile.meta.setText(corto[:1].upper() + corto[1:])
        if not callado:
            self.log(f"Programas: {text}")
        return kind

    def _open_dir(self, d: Path | None):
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
            from rawflow import cuentas
            self.log(f"Programas: cuenta de {st.prog.name} {what} ({cuentas.donde()}).")   # (nunca el correo ni la clave)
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

    # ---------------------------------------------------------------- chequeo de los perfiles (22-dic-2026)
    _CHECK_PILL = {"listo": ("✓ Listo", "ok"), "puesto": ("✓ Arreglado", "ok"), "aviso": ("⚠ Revisar", "warn"),
                   "abrir": ("⚠ Por abrir", "warn"), "mal": ("⚠ Falta algo", "error"), "imagen": ("Sin revisar", "warn")}
    _WITH_PROFILE = ("dxo", "imagen", "arams", "luminar")

    def check_profiles(self) -> bool:
        """«Chequeo»: cada programa instalado, por dentro (preajustes.examine): su perfil, lo que lleva y lo que necesita. Lo
        que se puede arreglar se arregla al momento; el perfil de Imagen vive en su cuenta: si no consta que esta cuenta lo
        tenga, se pregunta y se abre la app. Con la app abierta el botón dice «Parar». → True si empezó o terminó."""
        from rawflow import preajustes
        from rawflow.ux_dialogos import ask, tell
        if self.checking:
            self.stop_check()
            return False
        if self.busy():
            tell(self.window(), "Hay un evento en marcha",
                 "RawFlow ya comprueba cada perfil en su paso. Para revisarlos todos, espera a que termine.", "warn")
            return False
        if self.working or self.deep_busy or self.looking:
            tell(self.window(), "Espera un momento", "Está terminando otro trabajo con un programa.", "info")
            return False
        res = {k: preajustes.examine(k) for k, t in self.tiles.items() if t.st.installed}
        if any(r.kind == "puesto" for r in res.values()):
            self.refresh()                                 # (su ficha y su aviso «Falta preajuste», al día)
        self._drop_card()
        self.check_res = res
        for k in self.check_res:
            self._show_check(k)
        if "imagen" in res and res["imagen"].kind == "imagen":
            from rawflow import imagen_win
            name = imagen_win.expected_profile()
            where = " en el monitor de la izquierda" if len(QApplication.screens()) > 1 else ""
            if ask(self.window(), "¿Revisar el perfil de Imagen AI?",
                   f"El perfil «{name}» vive en tu cuenta de Imagen: para verlo hay que abrir la app. RawFlow la abre{where}, lo "
                   "busca en la Biblioteca de perfiles y, si falta, lo añade. Es gratis: no sube fotos, no crea "
                   "proyectos y nunca entra en la Tienda.\n\nLas herramientas no van en el perfil: RawFlow las marca al "
                   f"crear el proyecto de cada evento ({imagen_win.tools_names()}).\n\n"
                   "Tarda cerca de un minuto y pulsa unas cuantas veces; "
                   "puedes pararlo con el mismo botón.", "Revisar Imagen", "Ahora no", "question"):
                self._check_app("imagen")
                return True
        self._check_done()
        return True

    def _show_check(self, key: str):
        tile, got = self.tiles.get(key), self.check_res[key]
        if tile is not None:
            text, kind = self._CHECK_PILL[got.kind]
            if key in self._WITH_PROFILE:
                text = {"listo": "✓ Perfil listo", "puesto": "✓ Perfil puesto"}.get(got.kind, text)
            tile.set_state(text, kind)
            tile.meta.setText(got.text)
            tile.setToolTip("\n".join(x for _, x in got.lines) or got.text)

    def _check_app(self, key: str, runner=None):
        """El perfil de Imagen, en su app y en otro hilo. Con dos monitores, todo en el de la izquierda (como en un
        evento): el otro queda libre y el teclado se devuelve."""
        self.working = self.checking = key
        self._chk_stop = False
        self.btn_profiles.setText("Parar")
        set_button_icon(self.btn_profiles, "ph.stop", T.TEXT, 15)
        tile = self.tiles.get(key)
        if tile is not None:
            tile.set_state("Revisando…", "busy")
            tile.set_busy(True, "Abriendo Imagen AI…")
        self._quiet(True)

        def work():
            try:
                if runner is None:
                    from rawflow import imagen_win
                    good, text = imagen_win.ensure_profile(self._bridge.line.emit, lambda: self._chk_stop)
                else:
                    good, text = runner(self._bridge.line.emit, lambda: self._chk_stop)
            except Exception as e:  # noqa: BLE001
                good, text = False, f"{type(e).__name__}: {e}"
            self._bridge.checked.emit(key, good, text)
        threading.Thread(target=work, daemon=True, name=f"chequeo-{key}").start()

    def en_obras(self) -> str:
        """Lo que se está instalando, quitando o actualizando ahora («» = nada): mientras, no empieza ningún evento. (El «Chequeo» de Imagen no
        cuenta: al empezar uno, se para solo; ni la búsqueda a fondo de restos, que solo mira.)"""
        if self.working and not self.checking:
            t = self.tiles.get(self.working)
            return f"con {t.st.prog.name if t is not None else self.working}"
        return "de buscar versiones nuevas" if self.looking else ""

    def stop_check(self, event: bool = False):
        """Para el «Chequeo» de Imagen. `event`: empieza un evento, que ya puso él su monitor de trabajo (no tocarlo)."""
        if not self.checking:
            return
        self._chk_stop = True
        self._chk_quiet = self._chk_quiet and not event
        self.btn_profiles.setEnabled(False)
        self.btn_profiles.setText("Parando…")

    def _quiet(self, on: bool):
        if sys.platform != "win32" or os.environ.get("RAWFLOW_SIN_APPS") == "1":
            return
        try:
            from rawflow import winscreen
            if on:
                hide_from_capture(self.window())           # (si RawFlow queda encima de Imagen, se lee Imagen)
                mons = winscreen.monitors()
                self._chk_quiet = len(mons) > 1
                if self._chk_quiet:
                    winscreen.set_work(mons[0], quiet=True)
            elif self._chk_quiet:
                self._chk_quiet = False
                winscreen.set_work(None, quiet=False)
        except Exception as e:  # noqa: BLE001
            self.log(f"    (modo tranquilo no disponible: {e})")

    def _checked(self, key: str, good: bool, text: str):
        from rawflow import preajustes
        stopped = self._chk_stop or text.startswith("Cancelado")
        self.working = self.checking = None
        self._chk_stop = False
        self._quiet(False)
        self.btn_profiles.setEnabled(True)
        self.btn_profiles.setText("Chequeo")
        set_button_icon(self.btn_profiles, "ph.checks", T.TEXT, 15)
        text = text[:1].upper() + text[1:]
        if good:
            got = preajustes.examine(key)                 # (ya consta en su cuenta: con sus herramientas y su plan)
            if got.kind == "imagen":                      # (su registro no dice qué cuenta es: vale lo que se vio en la app)
                got = preajustes.Chequeo("listo", text, [("ok", text)])
            if "añadido" in text:
                got.kind, got.text = "puesto", text
                got.lines.insert(0, ("puesto", "Tu cuenta no tenía el perfil: añadido ahora"))
        elif stopped:
            got = preajustes.Chequeo("imagen", "Chequeo parado: su perfil queda sin revisar",
                                     [("aviso", "Chequeo parado: su perfil queda sin revisar")])
        else:
            got = preajustes.Chequeo("mal", text, [("mal", text)])
        self.check_res[key] = got
        tile = self.tiles.get(key)
        if tile is not None:
            tile.set_busy(False)
        self._show_check(key)
        self._check_done()

    def _check_done(self) -> str:
        """El resumen: al registro, en un aviso y, con todo lo que se miró, en la tarjeta de encima de la lista."""
        name = lambda k: self.tiles[k].st.prog.name if k in self.tiles else k      # noqa: E731
        res = self.check_res
        made = [name(k) for k, r in res.items() if r.kind == "puesto"]
        bad = [k for k, r in res.items() if r.kind not in ("listo", "puesto")]
        for k, r in res.items():
            self.log(f"{'✓' if k not in bad else '⚠'} Chequeo · {name(k)}: " + " | ".join(x for _, x in r.lines))
        if not res:
            text = "Chequeo: no hay programas instalados"
        elif not bad:
            text = f"Chequeo: {len(res)} de {len(res)} bien" + (f" · arreglado ahora: {', '.join(made)}" if made else "")
        else:
            text = f"Chequeo: {len(res) - len(bad)} de {len(res)} bien · mira {', '.join(name(k) for k in bad)}"
        self.log(text)
        self._drop_card()
        if res:
            from rawflow import anim
            rows = [(name(k), res[k].lines if k in res else [("info", "No está instalado en este equipo")]) for k in self.tiles]
            kind = "ok" if not bad else "error" if any(res[k].kind == "mal" for k in bad) else "warn"
            self.card = CheckCard(self, text.replace("Chequeo: ", "Chequeo · ", 1), kind, rows)
            self.card.hide()
            self.card_box.addWidget(self.card)
            anim.reveal(self.card)
        try:
            from rawflow import ux
            ux.toast(self.window().centralWidget() if hasattr(self.window(), "centralWidget") else self.window(),
                     text, "warn" if bad else "ok")
        except Exception:  # noqa: BLE001
            pass
        return text

    def hide_card(self):
        if self.card is not None:
            from rawflow import anim
            anim.conceal(self.card)

    def _drop_card(self):
        if self.card is not None:
            self.card_box.removeWidget(self.card)
            self.card.hide()
            self.card.deleteLater()
            self.card = None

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
        if good and cuentas.auto(key) and not cuentas.email(key) and tile is not None and self.isVisible():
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
        if tile is not None and self.checking:              # («Imagen: compruebo el perfil…»)
            tile.meta.setText(text.strip().removeprefix("Imagen: "))
        elif tile is not None and text.startswith(tile.st.prog.name + ":"):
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
