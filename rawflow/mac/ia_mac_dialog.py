"""Diálogo «IA local» (Mac): instalar o quitar CLIP, los SigLIP2 y Gemma para la Selección IA (rawflow/ia_mac.py)."""
from __future__ import annotations

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QVBoxLayout)

from rawflow import ia_mac
from rawflow import theme as T

DIALOG_QSS = f"""
QDialog {{ background: {T.BG}; }}
QPlainTextEdit {{ background: {T.SURFACE}; border: 1px solid {T.BORDER}; border-radius: 10px;
    padding: 8px; color: {T.MUTED}; }}
"""


class InstallWorker(QThread):
    log = Signal(str)
    progress = Signal(float)
    done = Signal(str)          # '' = bien; si no, el motivo

    def __init__(self, gemma: bool, parent=None):
        super().__init__(parent)
        self.gemma = gemma
        self.stop = False

    def run(self):
        try:
            ia_mac.install(self.gemma, self.log.emit, self.progress.emit, lambda: self.stop)
            self.done.emit("")
        except Exception as e:  # noqa: BLE001
            self.done.emit(str(e) or type(e).__name__)


class IAMacDialog(QDialog):
    def __init__(self, log=lambda m: None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("IA local para la Selección")
        self.setMinimumWidth(600)
        self.setStyleSheet(DIALOG_QSS)
        self.app_log = log
        self.worker: InstallWorker | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 24, 26, 22)
        lay.setSpacing(12)
        lay.addWidget(QLabel("IA LOCAL PARA LA SELECCIÓN", objectName="sectionTitle"))
        intro = QLabel("Las IAs de RawFlow para apartar las fotos movidas, desenfocadas, repetidas o al "
                       "suelo: CLIP y SigLIP2 (≈7 GB) y, si quieres, Gemma 4, que mira cada foto entera como un "
                       "fotógrafo («Análisis profundo», +15 GB). Corren en este equipo, sin internet, cuando ya están "
                       "descargadas.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.state = QLabel("")
        self.state.setWordWrap(True)
        lay.addWidget(self.state)
        self.chk_gemma = QCheckBox("Con Gemma 4 (análisis profundo)")
        lay.addWidget(self.chk_gemma)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.hide()
        lay.addWidget(self.bar)
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setMinimumHeight(120)
        self.out.hide()
        lay.addWidget(self.out)
        row = QHBoxLayout()
        self.btn_remove = QPushButton("Quitar")
        self.btn_remove.clicked.connect(self._remove)
        row.addWidget(self.btn_remove)
        row.addStretch(1)
        self.btn_close = QPushButton("Cerrar")
        self.btn_close.clicked.connect(self.close)
        row.addWidget(self.btn_close)
        self.btn_install = QPushButton("Instalar", objectName="primary")
        self.btn_install.clicked.connect(self._install)
        row.addWidget(self.btn_install)
        lay.addLayout(row)
        self.chk_gemma.toggled.connect(lambda _: self._refresh())
        self._refresh()

    def _refresh(self):
        s = ia_mac.status()
        ram = ia_mac.ram_gb()
        why = ia_mac.requisitos(False)
        why_g = ia_mac.requisitos(True)
        self.chk_gemma.setEnabled(not why_g and not s["gemma"])
        if s["gemma"]:
            self.chk_gemma.setChecked(True)
        elif why_g and self.chk_gemma.isChecked():
            self.chk_gemma.setChecked(False)
        self.chk_gemma.setToolTip(why_g)
        gb = ia_mac.size_gb(self.chk_gemma.isChecked())
        txt = ia_mac.describe() + (f" · Mac con {ram:.0f} GB de memoria." if ram else "")
        if why:
            txt += f"\nNo se puede en este equipo: {why}."
        elif why_g and not s["gemma"]:
            txt += f"\nSin Gemma: {why_g}."
        self.state.setText(txt)
        busy = self.worker is not None
        self.btn_install.setEnabled(not busy and not why and gb > 0.05)
        verbo = "Actualizar" if ia_mac.viejo() else "Instalar"       # (17-dic-2026) el motor de antes
        self.btn_install.setText((f"{verbo} (≈{gb:.0f} GB)" if gb >= 1 else f"{verbo} (≈{gb * 1024:.0f} MB)")
                                 if gb > 0.05 else "Instalada")
        self.btn_remove.setEnabled(not busy and (s["python"] or s["clip"] or s["gemma"]))
        self.btn_close.setText("Cancelar" if busy else "Cerrar")

    def _install(self):
        self.out.show()
        self.bar.show()
        self.bar.setValue(0)
        self.worker = InstallWorker(self.chk_gemma.isChecked(), self)
        self.worker.log.connect(self._line)
        self.worker.progress.connect(lambda f: self.bar.setValue(int(1000 * f)))
        self.worker.done.connect(self._done)
        self._line("IA local: instalando" + (" con Gemma" if self.worker.gemma else "") + "…")
        self.worker.start()
        self._refresh()

    def _line(self, m: str):
        self.out.appendPlainText(m)
        self.app_log(m)

    def _done(self, err: str):
        self.worker = None
        if err:
            self._line(f"IA local: no se pudo instalar: {err}")
        else:
            self.bar.setValue(1000)
        self._refresh()

    def _remove(self):
        if QMessageBox.question(self, "Quitar la IA local",
                                "¿Quitar el Python de la IA local y sus modelos? Se libera el espacio y la Selección "
                                "sigue con la IA de Apple, como antes. Se puede volver a instalar cuando quieras.") \
                != QMessageBox.StandardButton.Yes:
            return
        ia_mac.remove(self._line)
        self._refresh()

    def closeEvent(self, e):  # noqa: N802
        if self.worker is not None:
            self.worker.stop = True                  # se corta lo que esté descargando; lo ya bajado se queda
            self.worker.wait(15000)
        super().closeEvent(e)

    def reject(self):
        self.close()
