"""Ventana «IA local» (Mac): instalar o quitar CLIP, los SigLIP2, DINOv2 y Gemma para la Selección IA (rawflow/ia_mac.py)."""
from __future__ import annotations

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from rawflow import ia_mac
from rawflow.pieza import Partes, Pieza
from rawflow.widgets import SlimProgress, SwitchButton


class InstallWorker(QThread):
    log = Signal(str)
    progress = Signal(float)
    parte = Signal(str, float)  # qué («motor» o su modelo) y cuánto lleva
    done = Signal(str)          # '' = bien; si no, el motivo

    def __init__(self, gemma: bool, parent=None):
        super().__init__(parent)
        self.gemma = gemma
        self.stop = False

    def run(self):
        try:
            ia_mac.install(self.gemma, self.log.emit, self.progress.emit, lambda: self.stop, self.parte.emit)
            self.done.emit("")
        except Exception as e:  # noqa: BLE001
            self.done.emit("la has dejado para después" if self.stop else str(e) or type(e).__name__)


def _frase(t: str) -> str:
    return t and t[:1].upper() + t[1:] + ("" if t.endswith((".", "…")) else ".")


class IAMacDialog(Pieza):
    def __init__(self, log=lambda m: None, parent=None):
        super().__init__("IA local", "mirar", parent)
        self.app_log = log
        self.worker: InstallWorker | None = None
        self.fallo = ""
        self.nota("Aparta las movidas, las repetidas y los ojos cerrados. Sin internet.")
        self.partes = Partes()
        self.cuerpo.addWidget(self.partes)
        fila = QFrame(objectName="rfFila")
        h = QHBoxLayout(fila)
        h.setContentsMargins(18, 12, 14, 12)
        v = QVBoxLayout()
        v.setSpacing(1)
        v.addWidget(QLabel("Gemma 4", objectName="rfQue"))
        self.para_gemma = QLabel("", objectName="rfPara")
        v.addWidget(self.para_gemma)
        h.addLayout(v, 1)
        self.chk_gemma = SwitchButton("")
        self.chk_gemma.soft = True
        h.addWidget(self.chk_gemma)
        self.cuerpo.addWidget(fila)
        self.bar = SlimProgress(height=6)
        self.bar.hide()
        self.cuerpo.addWidget(self.bar)
        self.state = self.nota("")
        self.btn_remove = self.boton("Quitar", self._remove, "ghost")
        self.pie.addStretch(1)
        self.btn_close = self.boton("Cerrar", self._cierra)
        self.btn_install = self.boton("Instalar", self._install, "primary")
        self.chk_gemma.toggled.connect(lambda _: self._refresh())
        self._refresh()

    def _refresh(self):
        s, busy = ia_mac.status(), self.worker is not None
        why, why_g = ia_mac.requisitos(False), ia_mac.requisitos(True)
        self.chk_gemma.blockSignals(True)
        if s["gemma"]:
            self.chk_gemma.setChecked(True)
        elif why_g and self.chk_gemma.isChecked():
            self.chk_gemma.setChecked(False)
        self.chk_gemma.blockSignals(False)
        self.chk_gemma.setEnabled(not why_g and not s["gemma"] and not busy)
        gemma = self.chk_gemma.isChecked()
        self.para_gemma.setText(_frase(why_g) if why_g and not why and not s["gemma"] else f"Mira cada foto entera · {ia_mac.GEMMA[1]:.0f} GB")
        if not busy:
            self.lleva = ia_mac.lo_que_lleva(gemma)
            self.partes.pon(ia_mac.por_nombre(self.lleva))
        gb = ia_mac.size_gb(gemma)
        verbo = "Actualizar" if ia_mac.viejo() else "Instalar"       # (17-dic-2026) el motor de antes
        if not busy:
            self.cifra.setText("" if why else "Instalada" if gb <= 0.05 else f"{gb:.0f} GB" if gb >= 1 else f"{gb * 1024:.0f} MB")
            self.dice(self.state, _frase(why) if why else _frase(self.fallo), bool(why or self.fallo))
        self.btn_install.setText("Seguir" if self.fallo and gb > 0.05 else verbo)
        self.btn_install.setVisible(not busy and not why and gb > 0.05)
        self.btn_remove.setVisible(not busy and bool(s["python"] or s["clip"] or s["gemma"]))
        self.btn_close.setEnabled(True)
        self.btn_close.setText("Parar" if busy else "Cerrar")
        self.encaja()

    def _install(self):
        self.fallo = ""
        self.bar.setValue(0, False)
        self.bar.show()
        self.cifra.setText("0 %")
        self.dice(self.state, "Empezando…")
        self.worker = InstallWorker(self.chk_gemma.isChecked(), self)
        self.worker.log.connect(self._line)
        self.worker.progress.connect(self._va)
        self.worker.parte.connect(self._parte)
        self.worker.done.connect(self._done)
        self.app_log("IA local: instalando" + (" con Gemma" if self.worker.gemma else "") + "…")
        self.worker.start()
        self._refresh()

    def _va(self, f: float):
        self.bar.setValue(f)
        self.cifra.setText(f"{int(100 * f)} %")

    def _parte(self, q: str, x: float):
        if q in self.lleva and x > self.lleva[q]:
            self.lleva[q] = x
            self.partes.pon(ia_mac.por_nombre(self.lleva))

    def _line(self, m: str):
        self.app_log(m)
        t = m.removeprefix("IA local:").strip().splitlines()
        if t:
            self.dice(self.state, _frase(t[-1][:160]))

    def _done(self, err: str):
        self.worker = None
        self.fallo = err
        if err:
            self.app_log(f"IA local: no se pudo instalar: {err}")
        self.bar.hide()
        self._refresh()

    def _cierra(self):
        if self.worker is None:
            super().reject()
            return
        self.worker.stop = True                      # (lo ya bajado se queda: sigue donde iba)
        self.btn_close.setEnabled(False)
        self.btn_close.setText("Parando…")

    def _remove(self):
        from rawflow.ux_dialogos import ask
        if ask(self, "¿Quitar la IA local?", "La Selección sigue con la de Apple.", yes="Quitar", no="Dejarla", detail="Se puede volver a instalar."):
            ia_mac.remove(self.app_log)
            self._refresh()

    def closeEvent(self, e):  # noqa: N802
        """(1-ene-2027) No se podía cerrar de ninguna forma, ni con «Cerrar»: `reject` llamaba a `close`, Qt llama a `reject` al cerrar y, como la ventana seguía ahí,
        lo daba por anulado. Se vio al pulsar Esc en las pruebas del Mac."""
        if self.worker is not None:
            self.worker.stop = True                  # se corta lo que esté descargando; lo ya bajado se queda
            self.worker.wait(15000)
        super().reject()
        e.accept()

    def reject(self):
        """Esc: lo mismo que su botón (bajando, «Parar»)."""
        if self.btn_close.isEnabled():
            self._cierra()
