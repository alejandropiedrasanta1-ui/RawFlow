"""Ventana «Máquina virtual» (UTM, Mac)."""
from __future__ import annotations

import re
import webbrowser
from pathlib import Path

from PySide6.QtCore import QEvent, QThread, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout

from rawflow import theme as T
from rawflow import vm
from rawflow.pieza import Luz, Pieza
from rawflow.widgets import SlimProgress

UTM_PAGE = "https://mac.getutm.app"


# ==========================================================================
# «Instalar máquina virtual»: todo automático
# ==========================================================================
class InstallWorker(QThread):
    log = Signal(str)
    done = Signal(str, str)     # uuid, error

    def __init__(self, iso: Path, user: str, parent=None):
        super().__init__(parent)
        self.iso, self.user = iso, user
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        """Todo en este Mac y con los instaladores de la carpeta «Instaladores»; cada máquina sale igual:
        Windows limpio (sin apps de reclamo), los programas y RawFlow instalados, escritorio y barra con solo los
        programas de RawFlow, inicio de sesión guiado (una cosa cada vez), reinicio y «base» guardada.
        Con base: copia en segundos, puesta al día, y solo se pide lo nuevo."""
        import json

        from rawflow import vm_auto
        from rawflow import vm_programas as vp
        vp.BUSY = True                             # si empieza un evento mientras tanto, no apaga esta máquina
        try:
            self._run(json, vm_auto, vp)
        finally:
            vp.BUSY = False

    def _run(self, json, vm_auto, vp):
        try:
            clon = vp.from_base("RawFlow Windows", self.log.emit)   # base con programas y sesiones: segundos
            if clon:
                self.log.emit("Poniendo al día la copia: RawFlow, Windows limpio, escritorio y barra…")
                self.log.emit("   RawFlow: " + vp.update_exe(clon, self.log.emit))
                nuevos = vp.install_missing(clon, self.log.emit)   # instaladores añadidos después de la base
                try:
                    falta_dxo = not json.loads(vp.detect(clon)).get("DxO PureRAW")
                except Exception:  # noqa: BLE001
                    falta_dxo = False
                pide = tuple(n for n in nuevos if n in vp.SIGN_IN)
                if (pide or falta_dxo) and not self._stop:
                    self._guide(vp, clon, pide)
                if (nuevos or falta_dxo) and not self._stop:
                    self._finish(vp, clon)                 # la base se renueva con lo nuevo
                self.done.emit(clon, "")
                return
            uuid = vm_auto.install_windows(self.iso, self.user, self.log.emit,
                                           should_stop=lambda: self._stop, name="RawFlow Windows")
            # 2.ª parte: Windows limpio, los programas de «Instaladores» y RawFlow, sin clics
            if uuid and not self._stop and vp.installers_root():
                self.log.emit("Dentro de Windows: quito lo que no sirve e instalo los programas de «Instaladores» y "
                              "RawFlow (sin clics)…")
                arch = "arm64" if vm.inspect_iso(self.iso).arch == "aarch64" else "amd64"
                res = vp.provision(uuid, self.log.emit, arch=arch)
                for k, v in res.items():
                    self.log.emit(f"   {k}: {v}")
                if not self._stop:
                    self._guide(vp, uuid, None)            # 3.ª: iniciar sesión, una cosa cada vez
                if not self._stop:
                    self._finish(vp, uuid)                 # 4.ª: barra fija (reinicio) y base guardada
            self.done.emit(uuid, "")
        except Exception as e:  # noqa: BLE001
            self.done.emit("", str(e))

    def _guide(self, vp, vm_id: str, only):
        import subprocess
        self.log.emit("Ahora te toca iniciar sesión, UNA cosa cada vez: mira la ventana de Windows; el aviso de abajo "
                      "dice qué hacer y, al cerrar cada programa, se abre el siguiente.")
        subprocess.run(["open", "-a", "UTM"], capture_output=True)   # que la ventana de Windows quede a la vista
        res = vp.guided_setup(vm_id, self.log.emit, only=only)
        for k, v in res.items():
            self.log.emit(f"   {k}: {v}")

    def _finish(self, vp, vm_id: str):
        res = vp.finish_setup(vm_id, self.log.emit)
        for k, v in res.items():
            if k != "RawFlow ve":
                self.log.emit(f"   {k}: {v}")
        try:
            ve = __import__("json").loads(res.get("RawFlow ve", "{}"))
            self.log.emit("RawFlow ve en Windows: " + ", ".join(k for k, v in ve.items() if v) + ".")
        except Exception:  # noqa: BLE001
            pass


def _tu_nombre() -> str:
    """El nombre de quien usa este Mac, para la cuenta de Windows."""
    try:
        import getpass
        import pwd
        n = pwd.getpwnam(getpass.getuser()).pw_gecos.split(",")[0].split()
        return re.sub(r"[^A-Za-z0-9ÁÉÍÓÚáéíóúÑñ]", "", n[0])[:20] or "Usuario"
    except Exception:  # noqa: BLE001  (sin nombre, o en Windows, en las pruebas)
        return "Usuario"


class InstallVMDialog(Pieza):
    """Un clic: crea la VM de Windows, la instala sola con cuenta local y drivers."""

    def __init__(self, settings, parent=None):
        from rawflow import vm_auto
        super().__init__("Máquina virtual", "maquina", parent)
        self.settings = settings
        self.worker: InstallWorker | None = None
        self.nota("Windows, los programas y RawFlow, puestos solos.")
        self.iso: Path | None = None
        rec = vm.recommended()
        self.filas = [self._fila("Windows 11 ARM", vm_auto.WIN_PAGE), self._fila("UTM", UTM_PAGE)]
        f = QFrame(objectName="rfFila")
        h = QHBoxLayout(f)
        h.setContentsMargins(18, 10, 10, 10)
        h.addWidget(QLabel("Tu nombre en Windows", objectName="rfQue"), 1)
        self.user = QLineEdit(str(self.settings.value("vm_user", "") or _tu_nombre()))
        self.user.setStyleSheet(f"background: {T.BG};" if T.NUEVA else "")
        self.user.setFixedWidth(220)
        h.addWidget(self.user)
        self.cuerpo.addWidget(f)
        self.bar = SlimProgress(height=6)
        self.bar.hide()
        self.cuerpo.addWidget(self.bar)
        self.state = self.nota(f"{rec['memory_mb'] // 1024} GB de memoria · {rec['cores']} núcleos · 64 GB de disco. Al instalar aceptas los términos de Windows y de UTM; "
                               "Windows queda sin activar.")
        self.logbox = QPlainTextEdit(readOnly=True)
        self.logbox.setFixedHeight(170)
        self.logbox.setStyleSheet(f"background: {T.SURFACE}; border: none; border-radius: 16px; padding: 10px; color: {T.MUTED};")
        self.logbox.hide()
        self.cuerpo.addWidget(self.logbox)
        self.detalles = self.boton("Detalles", self._detalles, "ghost")
        self.detalles.hide()
        self.pie.addStretch(1)
        self.close_btn = self.boton("Cerrar", self.reject)
        self.go = self.boton("Instalar", self._start, "primary")
        self._mira()

    def _mira(self) -> None:
        """¿Están ya el Windows y UTM? (se vuelve a mirar al volver de descargarlos: 1-ene-2027, había que cerrar la ventana y abrirla)"""
        from rawflow import vm_auto
        self.iso, ver = vm_auto.find_windows_iso(), vm.utm_version()
        for (luz, q, b), esta, dice in zip(self.filas, (self.iso, ver), (f"{self.iso.name} · {vm.inspect_iso(self.iso).label}" if self.iso else "Descárgalo y déjalo en Descargas",
                                                                       f"{ver} instalado" if ver else "Instálalo primero")):
            luz.pon("si" if esta else "falta")
            q.setText(dice)
            b.setVisible(not esta)
        self.go.setVisible(bool(self.iso and ver))

    def changeEvent(self, e):  # noqa: N802
        super().changeEvent(e)
        if e.type() == QEvent.Type.ActivationChange and self.isActiveWindow() and self.worker is None and self.isVisible() and self.go.isHidden() and self.user.isEnabled():
            self._mira()
            self.encaja()

    def _fila(self, que: str, pagina: str) -> tuple[Luz, QLabel, QPushButton]:
        f = QFrame(objectName="rfFila")
        h = QHBoxLayout(f)
        h.setContentsMargins(16, 11, 12, 11)
        h.setSpacing(12)
        luz = Luz()
        h.addWidget(luz)
        v = QVBoxLayout()
        v.setSpacing(1)
        v.addWidget(QLabel(que, objectName="rfQue"))
        q = QLabel("", objectName="rfPara")
        q.setWordWrap(True)
        v.addWidget(q)
        h.addLayout(v, 1)
        b = QPushButton("Descargar")
        b.clicked.connect(lambda: webbrowser.open(pagina))
        h.addWidget(b)
        self.cuerpo.addWidget(f)
        return luz, q, b

    def _detalles(self):
        self.logbox.setVisible(not self.logbox.isVisible())
        self.encaja()

    def _log(self, s: str):
        self.logbox.appendPlainText(s)
        if s.strip():
            self.dice(self.state, s.strip().splitlines()[-1][:220])
        self.detalles.show()

    def _start(self):
        user = self.user.text().strip() or "Usuario"
        if not re.fullmatch(r"[A-Za-z0-9 ._\-ÁÉÍÓÚáéíóúÑñ]{1,20}", user):
            self.dice(self.state, "El nombre solo puede llevar letras, números y espacios (20 como mucho).", True)
            self.user.setFocus()
            return
        self.settings.setValue("vm_user", user)
        self.user.setEnabled(False)
        self.go.hide()
        self.close_btn.setText("Ocultar")
        self.bar.show()
        self.bar.setIndeterminate(True)
        self.dice(self.state, "Empezando…")
        self.worker = InstallWorker(self.iso, user, self)
        self.worker.log.connect(self._log)
        self.worker.done.connect(self._done)
        self.worker.start()
        self.encaja()

    def _done(self, uuid: str, err: str):
        self.worker = None
        self.bar.setIndeterminate(False)
        self.bar.hide()
        self.cifra.setText("" if err else "Lista")
        if err:
            self._log(f"✗  {err}")
            self.dice(self.state, err, True)
            self.user.setEnabled(True)
            self.go.setText("Reintentar")
            self.go.show()
        self.close_btn.setText("Cerrar" if err else "Listo")
        self.encaja()
        self.show()                                  # (si se había ocultado, sale a decirlo)
        self.raise_()

    def reject(self):
        if self.worker:
            # se puede ocultar: el hilo sigue y la VM se instala sola
            self.hide()
            return
        super().reject()
