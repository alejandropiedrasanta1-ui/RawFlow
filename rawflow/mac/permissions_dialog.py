"""Ventana «Permisos» (Mac): los pide de una vez y enseña cuáles faltan. Los tres que se activan en Ajustes, arriba y con su botón; los que pregunta macOS, abajo."""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from rawflow import permissions as P
from rawflow.pieza import Luz, Pieza


# Permisos que se activan en Ajustes del Sistema (con su interruptor)
SETTINGS_KEYS = ("ax", "screen", "fulldisk")


class PermWorker(QThread):
    """Pide (opcional) y comprueba permisos fuera del hilo de la interfaz:
    los avisos de macOS se quedan esperando a que respondas."""
    status = Signal(str, object)
    finished_all = Signal()

    def __init__(self, perms: list[P.Perm], ask: bool, parent=None):
        super().__init__(parent)
        self.perms, self.ask = perms, ask

    def run(self):
        for p in self.perms:
            ok = False
            try:
                ok = p.check()
                if self.ask and ok is False and p.key not in SETTINGS_KEYS:
                    p.request()
                    ok = p.check()
            except Exception:  # noqa: BLE001
                ok = False
            self.status.emit(p.key, ok)
        self.finished_all.emit()


class PermissionsDialog(Pieza):
    COLUMNAS = 3

    def __init__(self, parent=None):
        super().__init__("Permisos", "permiso", parent, 660)
        self.perms = P.all_perms()
        self.luces: dict[str, Luz] = {}
        self.estado: dict[str, object] = {}
        self.worker: PermWorker | None = None
        self.queue: list[P.Perm] = []
        self.poll = QTimer(self, interval=1000, timeout=self._poll_section)

        dentro = QWidget()                      # (26-dic-2026, visto en un Mac de 768 puntos) la lista no cabía y «Pedir todos» quedaba debajo del
        dl = QVBoxLayout(dentro)                # Dock, fuera de la pantalla: ahora se desplaza ella y los botones están siempre a la vista
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(8)
        self.lista = QScrollArea()
        self.lista.setWidgetResizable(True)
        self.lista.setFrameShape(QFrame.Shape.NoFrame)
        self.lista.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.lista.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.lista.setWidget(dentro)
        self.cuerpo.addWidget(self.lista, 1)
        nombres = P.section_names()
        for q in (x for x in self.perms if x.key in SETTINGS_KEYS):
            f = QFrame(objectName="rfFila")
            h = QHBoxLayout(f)
            h.setContentsMargins(16, 11, 12, 11)
            h.setSpacing(12)
            h.addWidget(self._luz(q.key))
            v = QVBoxLayout()
            v.setSpacing(1)
            v.addWidget(QLabel(q.title, objectName="rfQue"))
            otro = nombres.get(q.key, q.title)
            para = QLabel(q.why if otro == q.title else f"En Ajustes se llama «{otro}»", objectName="rfPara")
            para.setToolTip(q.why)
            v.addWidget(para)
            h.addLayout(v, 1)
            b = QPushButton("Abrir")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, q=q: q.request())
            h.addWidget(b)
            dl.addWidget(f)
        otros = [x for x in self.perms if x.key not in SETTINGS_KEYS]
        caja = QFrame(objectName="rfFila")
        g = QGridLayout(caja)
        g.setContentsMargins(16, 12, 12, 12)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(8)
        filas = -(-len(otros) // self.COLUMNAS)
        for i, q in enumerate(otros):           # (de arriba abajo, y a la columna siguiente)
            t = QLabel(q.title.removeprefix("Carpeta ").removeprefix("Controlar "), objectName="rfPara")
            t.setToolTip(q.why)
            h = QHBoxLayout()
            h.setSpacing(8)
            h.addWidget(self._luz(q.key))
            h.addWidget(t, 1)
            g.addLayout(h, i % filas, i // filas)
        for c in range(self.COLUMNAS):
            g.setColumnStretch(c, 1)
        if otros:
            dl.addWidget(caja)
        self.note = QLabel("", objectName="rfNota")
        self.note.setWordWrap(True)
        self.note.hide()
        dl.addWidget(self.note)
        dl.addStretch(1)

        self.fix = self.boton("Reparar", self._repair, "ghost")
        self.fix.setToolTip("Si ves RawFlow activado en Ajustes y aquí falta: borra la aprobación de una versión anterior y te lleva a cada sección.")
        self.pie.addStretch(1)
        self.reabrir = self.boton("Reabrir RawFlow", self._reabre)
        self.reabrir.setToolTip("macOS solo aplica «Grabación de pantalla» al reabrir la app.")
        self.reabrir.hide()
        self.close_btn = self.boton("Cerrar", self.accept)
        self.go = self.boton("Pedir todos", lambda: self._run(True), "primary")
        self._run(False)

    def _luz(self, key: str) -> Luz:
        self.luces[key] = Luz()
        return self.luces[key]

    alto_pantalla: int | None = None            # (las pruebas ponen el de un Mac pequeño)

    def encaja(self):
        """Entera si cabe; si no, lo que deje la pantalla (menos la barra de menús y el Dock), y la lista se desplaza."""
        for w in self.findChildren(QWidget):
            w.ensurePolished()
        alto_pantalla = self.alto_pantalla or self.screen().availableGeometry().height()
        dl = self.lista.widget().layout()
        dl.activate()
        m, t = self.layout().contentsMargins(), self.lay.contentsMargins()
        ancho = self.tarjeta.minimumWidth() + m.left() + m.right()
        self.lista.setFixedHeight(10)
        self.lay.activate()
        self.layout().activate()
        fuera = self.layout().totalHeightForWidth(ancho) if self.layout().hasHeightForWidth() else self.layout().totalSizeHint().height()
        entera = dl.totalHeightForWidth(self.tarjeta.minimumWidth() - t.left() - t.right()) if dl.hasHeightForWidth() else dl.totalSizeHint().height()
        self.lista.setFixedHeight(max(120, min(entera + 2, alto_pantalla - 40 - (fuera - 10))))
        self.lay.activate()
        self.layout().activate()
        self.resize(ancho, fuera - 10 + self.lista.height())

    @staticmethod
    def _donde_esta() -> str:
        """Dónde buscar RawFlow al pulsar «+» en Ajustes. (30-dic-2026, auditoría) Decía siempre «Aplicaciones», y ya no va ahí."""
        from rawflow import carpeta
        c = carpeta.casa()
        return "Aplicaciones" if c is None else f"la carpeta «{c.name}»" + (f" del disco «{c.parts[2]}»" if c.parts[1:2] == ("Volumes",) else " de tu inicio" if c.parent == c.home() else "")

    def _reabre(self):
        P.relaunch()
        QApplication.quit()

    def _repair(self):
        from rawflow.ux_dialogos import ask, tell
        n = P.section_names()
        if not ask(self, "¿Reparar los permisos?", "Borro las aprobaciones viejas de RawFlow y te llevo a cada sección de Ajustes. En cada una, activa RawFlow.",
                   yes="Empezar", no="Ahora no", detail=f"{n['ax']} · {n['screen']} · {n['fulldisk']}. Si no aparece, pulsa «+» y elígela en {self._donde_esta()}."):
            return
        err = P.repair()
        if err:
            tell(self, "macOS no dejó borrar alguna", "En Ajustes, quita RawFlow con «–» y vuelve a añadirla con «+».", "warn", detail=err[:300])
        self.queue = [p for p in self.perms if p.key in SETTINGS_KEYS]
        self._next_section()

    def _next_section(self):
        while self.queue and self.queue[0].check():
            self._set(self.queue.pop(0).key, True)
        if not self.queue:
            self.dice(self.note, "")
            self._run(True)
            return
        p = self.queue[0]
        self.dice(self.note, f"En Ajustes, «{P.section_names().get(p.key, p.title)}»: activa RawFlow. Si no aparece, «+», y elígela en {self._donde_esta()}.")
        self.luces[p.key].pon("")
        self.encaja()
        p.request()
        self.wait_n = 0
        self.poll.start()

    def _poll_section(self):
        self.wait_n += 1
        p = self.queue[0]
        ok = p.check()
        # Grabación de pantalla no se detecta hasta reabrir RawFlow: se da 40 s y se sigue
        if ok or self.wait_n > (40 if p.key == "screen" else 240):
            self.poll.stop()
            self._set(p.key, ok)
            self.queue.pop(0)
            self._next_section()

    def _run(self, ask: bool):
        if self.worker or self.queue:
            return
        self.pidio = ask or getattr(self, "pidio", False)
        if ask or not self.estado:
            for k, c in self.luces.items():
                if self.estado.get(k) is not True:
                    c.pon("")
        self.go.setEnabled(False)
        self.worker = PermWorker(self.perms, ask, self)
        self.worker.status.connect(self._set)
        self.worker.finished_all.connect(self._done)
        self.worker.start()

    def _set(self, key: str, ok):
        self.estado[key] = ok
        self.luces[key].pon("luego" if ok is None else "si" if ok else "falta")
        self.luces[key].setToolTip("Esa app está cerrada: macOS lo preguntará cuando RawFlow la use." if ok is None else "Concedido" if ok else "Falta")
        cuentan = [v for v in self.estado.values() if v is not None]
        faltan = sum(v is False for v in cuentan)
        self.cifra.setText(f"{len(cuentan) - faltan} / {len(cuentan)}")
        self.go.setVisible(bool(faltan))
        self.fix.setVisible(any(self.estado.get(k) is False for k in SETTINGS_KEYS))
        self.reabrir.setVisible(self.estado.get("screen") is False and getattr(self, "pidio", False))
        self.close_btn.setText("Cerrar" if faltan else "Listo")

    def _done(self):
        self.worker = None
        self.go.setEnabled(True)
        self.encaja()

    def changeEvent(self, e):  # noqa: N802
        """Al volver de Ajustes se mira otra vez, sin tener que pedirlo (1-ene-2027: había un botón «Comprobar»)."""
        super().changeEvent(e)
        if e.type() == QEvent.Type.ActivationChange and self.isActiveWindow() and self.estado and not self.queue:
            self._run(False)

    def closeEvent(self, e):  # noqa: N802
        self.hide()          # solo se oculta; el hilo (si está pidiendo) termina solo
        e.accept()           # (1-ene-2027: anulándolo, macOS podía no dejar salir de RawFlow con ella abierta, tampoco con su «Reabrir RawFlow»)

    def reject(self):
        self.hide()

    def accept(self):
        self.hide()
