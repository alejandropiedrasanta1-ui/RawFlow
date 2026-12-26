"""Diálogo «Configurar Imagen»: clave API (en el Llavero del Mac; cifrada en Windows), perfil y tipo de fotografía."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from rawflow import imagen
from rawflow import theme as T
from rawflow.ui.piezas import COMBO_QSS, Combo

QSS = f"""
QDialog {{ background: {T.BG}; }}
QComboBox {{ background: {T.SURFACE_2}; border: 1px solid {T.BORDER}; border-radius: 10px;
    padding: 8px 12px; font-size: 14px; }}
QComboBox:hover {{ border-color: {T.BORDER_HI}; }}
QComboBox:focus {{ border-color: {T.ACCENT}; }}
QComboBox:disabled {{ color: {T.FAINT}; }}
QComboBox QLineEdit {{ background: transparent; border: none; padding: 0; font-size: 14px; }}
QLabel#campo {{ font-size: 13px; color: {T.TEXT}; }}
#primary {{ padding: 9px 22px; font-size: 14px; border-radius: 10px; }}
""" + COMBO_QSS + ("" if not T.NUEVA else """
QComboBox { border: 1px solid transparent; border-radius: 15px; padding: 8px 14px; }
#primary { border-radius: 17px; }
""")


class ProfilesWorker(QThread):
    done = Signal(list, str)

    def __init__(self, key: str, parent=None):
        super().__init__(parent)
        self.key = key

    def run(self):
        try:
            self.done.emit(imagen.Client(self.key).profiles(), "")
        except Exception as e:  # noqa: BLE001
            self.done.emit([], str(e))


class ImagenDialog(QDialog):
    ED_IMAGEN = "Imagen AI  ·  en la nube, cobra por foto"
    ED_RAWFLOW = "RawFlow  ·  sin internet, gratis"

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.worker = None
        self.setWindowTitle("Configurar Imagen")
        self.setMinimumWidth(600)
        self.setStyleSheet(QSS)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 24, 26, 22)
        lay.setSpacing(12)
        lay.addWidget(QLabel("Imagen AI" if T.NUEVA else "IMAGEN AI  ·  PASO 4", objectName="sectionTitle"))
        # (8-dic-2026) quién edita: Imagen AI o RawFlow (sin Imagen: nivela las exposiciones como Imagen, ver nivelar.py)
        def fila(g: QGridLayout, texto: str, campo) -> None:
            """Una etiqueta y su campo, a la misma altura (con QFormLayout la etiqueta quedaba arriba) y todas del mismo ancho."""
            i, et = g.rowCount(), QLabel(texto, objectName="campo")
            et.setFixedWidth(126)
            g.addWidget(et, i, 0, Qt.AlignmentFlag.AlignVCenter)
            if isinstance(campo, QWidget):
                g.addWidget(campo, i, 1)
                et.setBuddy(campo)
            else:
                g.addLayout(campo, i, 1)

        def rejilla() -> QGridLayout:
            g = QGridLayout()
            g.setHorizontalSpacing(12)
            g.setVerticalSpacing(10)
            g.setColumnStretch(1, 1)
            return g
        erow = rejilla()
        self.editor = Combo()
        self.editor.addItems([self.ED_IMAGEN, self.ED_RAWFLOW])
        self.editor.setCurrentIndex(1 if str(settings.value("editor", "imagen")) == "rawflow" else 0)
        fila(erow, "Editar con", self.editor)
        lay.addLayout(erow)
        self.rf_note = QLabel("Nivela la luz y el color como tu perfil de Imagen. No recorta ni endereza.", objectName="muted")
        self.rf_note.setToolTip("Lo aprendió de 4,178 fotos de 8 eventos que editó Imagen. Después Bridge exporta los JPEG y siguen a "
                                "Retouch4me, como siempre.")
        self.rf_note.setWordWrap(True)
        lay.addWidget(self.rf_note)
        intro = QLabel("Con clave API, sin abrir su app. Se guarda cifrada en este equipo.", objectName="muted")
        intro.setToolTip("Sube los DNG de «Original/DNGs», los edita con tu perfil y guarda los JPEG en «Original/Imagen AI».\n"
                         "Para quitar la clave, borra el campo y pulsa Guardar.")
        intro.setWordWrap(True)
        self.nube = QWidget()                      # lo de Imagen: con «RawFlow» elegido no pinta nada, y se quita (antes, apagado)
        nl = QVBoxLayout(self.nube)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.setSpacing(12)
        nl.addWidget(intro)
        lay.addWidget(self.nube)

        form = rejilla()
        krow = QHBoxLayout()
        krow.setSpacing(8)
        self.key = QLineEdit(imagen.get_api_key())
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText("Pega aquí tu clave")
        krow.addWidget(self.key, 1)
        self.test = QPushButton("Comprobar")
        self.test.clicked.connect(self._load_profiles)
        krow.addWidget(self.test)
        fila(form, "Clave API", krow)
        self.profile = Combo()
        self.profile.setEditable(True)
        self.profile.addItem(settings.value("imagen_profile", imagen.DEFAULT_PROFILE))
        fila(form, "Perfil", self.profile)
        self.ptype = Combo()
        self.ptype.addItems(list(imagen.PHOTO_TYPES))
        self.ptype.setCurrentText(settings.value("imagen_type", imagen.DEFAULT_TYPE))
        fila(form, "Tipo de foto", self.ptype)
        # (22-dic-2026) en Windows, manejando la app, son cinco (imagen_win.TOOLS_ON); con clave API, las tres primeras
        win = sys.platform == "win32"
        tools = QLabel("Recortar · Enderezar · Máscara de sujeto" + (" · Dientes · Fondo" if win else ""), objectName="muted")
        if win:
            from rawflow import imagen_win
            tools.setToolTip("RawFlow las marca al crear el proyecto de cada evento: " + imagen_win.tools_names()
                             + ".\nCon clave API, solo las tres primeras.")
        fila(form, "Herramientas", tools)
        nl.addLayout(form)

        self.msg = QLabel("¿Sin clave? Pídela a support@imagen-ai.com", objectName="faint")
        self.msg.setWordWrap(True)
        self.msg.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        nl.addWidget(self.msg)

        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(lambda: self.reject())    # (24-dic-2026) directo a un método que tapa al de Qt, RawFlow se caía al salir (PySide 6.12.1)
        row.addWidget(cancel)
        save = QPushButton("Guardar", objectName="primary")
        save.clicked.connect(self._save)
        row.addWidget(save)
        lay.addLayout(row)
        self.editor.currentIndexChanged.connect(self._editor_changed)
        self._editor_changed()

    def _editor_changed(self, *_):
        rf = self.editor.currentIndex() == 1
        self.rf_note.setVisible(rf)
        self.nube.setVisible(not rf)
        self.layout().activate()                   # (si no, adjustSize aún cuenta lo que se acaba de esconder)
        self.adjustSize()

    def _load_profiles(self):
        k = self.key.text().strip()
        if not k or self.worker:
            return
        self.test.setEnabled(False)
        self.msg.setText("Comprobando…")
        self.worker = ProfilesWorker(k, self)
        self.worker.done.connect(self._profiles_done)
        self.worker.start()

    def _profiles_done(self, profiles: list, err: str):
        self.worker = None
        self.test.setEnabled(True)
        if err:
            self.msg.setText(f"✗  {err}")
            return
        cur = self.profile.currentText()
        self.profile.clear()
        names = [p.get("profile_name", "") for p in profiles if p.get("profile_name")]
        self.profile.addItems(names)
        if cur in names:
            self.profile.setCurrentText(cur)
        self.msg.setText(f"✓  Clave correcta · {len(names)} perfiles")

    def _save(self):
        try:
            imagen.set_api_key(self.key.text())
        except imagen.ImagenError as e:
            self.msg.setText(f"✗  {e}")
            return
        self.settings.setValue("imagen_profile", self.profile.currentText().strip() or imagen.DEFAULT_PROFILE)
        self.settings.setValue("imagen_type", self.ptype.currentText())
        self.settings.setValue("editor", "rawflow" if self.editor.currentIndex() == 1 else "imagen")
        self.accept()

    def reject(self):
        if self.worker:
            self.worker.wait(3000)
        super().reject()
