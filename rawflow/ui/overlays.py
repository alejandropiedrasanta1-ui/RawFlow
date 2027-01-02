"""Ventanas flotantes de RawFlow:
  · EjectToast — «Saca la memoria USB»: la USB sale del puerto hacia la derecha (animación).
  · MiniPanel  — panel compacto siempre encima mientras RawFlow maneja otras apps (pasos 3 y 4);
                 no recibe clics y RawFlow lo ignora al leer la pantalla.
"""
from __future__ import annotations

import sys
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from rawflow import theme as T
from rawflow.widgets import font

# Rectángulo (x, y, w, h) en puntos de pantalla del panel flotante visible, o None.
# imagen_ui.Screen.ocr() descarta lo que caiga ahí dentro.
OVERLAY_RECT = None


def _flags(click_through: bool) -> Qt.WindowType:
    f = (Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
         | Qt.WindowType.WindowDoesNotAcceptFocus)
    if click_through:
        f |= Qt.WindowType.WindowTransparentForInput
    return f


# --------------------------------------------------------------------------
TOAST_RECT = None        # rectángulo del aviso de la memoria en pantalla (el OCR lo ignora), o None


class EjectToast(QWidget):
    """«Saca la memoria USB», con la USB saliendo del puerto. Se QUEDA en pantalla, animándose, hasta que
    sacas la memoria de verdad: RawFlow la desmonta sin expulsarla y vigila /dev/diskN, que macOS borra al retirarla.
    En Windows vigila el dispositivo USB expulsado («win:<id>», en espera hasta desenchufarlo; core.win_devnode).
    No recibe clics (RawFlow sigue manejando las apps de debajo). Al acabar el evento, un clic también lo cierra, por
    si algún lector no avisara al sacar la tarjeta."""

    CYCLE, MOVE = 2.4, 1.2          # s: la USB sale del puerto en 1,2 s y vuelve a empezar
    # 26-nov-2026, el usuario: «tiene que estar hasta que yo retire la USB… que esté en grande avisando saca USB».
    # Grande, en el centro de la pantalla de proceso, con el borde latiendo; no se va sola hasta que la quitas.

    def __init__(self, items):
        super().__init__(None, _flags(True))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        if isinstance(items, str):                     # solo nombres (sin disco que vigilar)
            items = [{"name": n.strip(), "disk": ""} for n in items.split(",") if n.strip()]
        self.items = [dict(it) for it in items]
        if any(it.get("disk") for it in self.items):   # las que ya no estaban no hace falta esperarlas
            self.items = [it for it in self.items if it.get("disk")]
        self.t = 0.0                                   # fase del tirón (en unidades de MOVE)
        self.t0 = time.monotonic()
        self.done_t = 0.0
        self._closing = False
        self.resize(900, 400)                          # (place() lo ajusta a la pantalla)
        from rawflow.anim import frame_timer                  # ~30 fps y de precisión en Windows (a 40 ms del temporizador
        self.tick = frame_timer(self, 33, self._tick)  # normal salía a 31 o a 47 ms y la memoria subía a tirones)
        self.poll = QTimer(self, interval=600)         # ¿sigue puesta?
        self.poll.timeout.connect(self._check)
        self.setWindowOpacity(0.0)
        self.fade = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=250)
        self.fade.valueChanged.connect(self._opacity)

    @property
    def names(self) -> str:
        return ", ".join(it["name"] for it in self.items)

    def watching(self) -> bool:
        return any(it.get("disk") for it in self.items)

    def add(self, items):
        """Otra memoria soltada mientras el aviso sigue en pantalla: se suma a la espera."""
        have = {(it["name"], it.get("disk")) for it in self.items}
        self.items += [dict(it) for it in items if (it["name"], it.get("disk")) not in have and it.get("disk")]
        self.update()
        if self.watching() and not self.poll.isActive():
            self.poll.start()

    def _opacity(self, v):
        self.setWindowOpacity(float(v))

    def place(self):
        """GRANDE y en el centro de la pantalla de proceso (que se vea desde lejos)."""
        global TOAST_RECT
        import sys
        g = (getattr(self, "target", None) or QGuiApplication.primaryScreen()).geometry()   # la de la pantalla de proceso
        if sys.platform == "darwin":
            # Mac: el OCR de Imagen IGNORA lo que cae dentro de TOAST_RECT (imagen_ui): uno grande en el centro le
            # taparía los botones toda la vida del aviso (revisión 26-nov-2026). Ahí sigue pequeño y a un lado.
            w, h = 520, 200
            self.resize(w, h)
            cx, cy = g.center().x(), g.top() + g.height() * 0.43
            R = min(g.width(), g.height()) * 0.165
            x, y = int(cx - R - 48 - w), int(cy - h / 2)
            if x < g.left() + 16:
                x, y = g.center().x() - w // 2, g.top() + 60
            self.move(x, y)
            TOAST_RECT = (x, y, w, h)
            return
        # Windows: no sale en las capturas (hide_from_capture) ni recibe clics: puede ir grande y en el centro
        w = int(max(560, min(1100, g.width() * 0.62)))
        h = int(max(260, min(480, g.height() * 0.40, w * 0.44)))
        self.resize(w, h)
        x, y = g.center().x() - w // 2, int(g.top() + g.height() * 0.45 - h / 2)
        self.move(x, y)
        TOAST_RECT = None

    def popup(self):
        self.place()
        self.show()
        self.raise_()
        self.fade.start()
        if not T.reduce_motion():                      # «Reducir movimiento»: tarjeta quieta en la ranura
            self.tick.start()
        if self.watching():
            self.poll.start()
        elif sys.platform == "darwin":                 # Mac sin disco que vigilar: ya no estaba puesta (release_drive
            QTimer.singleShot(9000, self._out)         # devolvió ""): no hay nada que esperar
        # (Windows: siempre hay algo que vigilar —«win:» o «wait:»—; se queda hasta que la quitas o la cierras)

    def poke(self):
        """Windows avisó de un cambio de dispositivos: mirar ya si la quitaste (sin esperar a la siguiente vuelta)."""
        if self.watching() and not self._closing and not self.done_t:
            self._check()

    def allow_dismiss(self):
        """Fin del evento: si el aviso sigue, un clic lo cierra."""
        if self._closing or not self.isVisible():
            return
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, False)
        self.show()                                    # setWindowFlag la oculta: volver a mostrarla y subirla
        set_level(self, LEVEL_TOAST)

    def _tick(self):
        if self.done_t:                                # «Memoria retirada»: la USB se va y la palomita se dibuja
            if time.monotonic() - self.done_t < 0.8:
                self.update()
            return
        el = (time.monotonic() - self.t0) % self.CYCLE
        self.t = el / self.MOVE                        # 0-1: sale del puerto · 1-1,4: se desvanece · luego espera
        self.update()                                  # (el borde y el LED laten todo el rato)

    def _check(self):
        from rawflow import core
        still = [it for it in self.items if core.drive_present(it.get("disk", ""))]
        if len(still) != len(self.items):
            self.items = still or self.items
            self.update()
        if not still and not self.done_t:              # retirada: «✓ Memoria retirada» y se va
            self.poll.stop()
            self.done_t = time.monotonic()
            if not self.tick.isActive() and not T.reduce_motion():
                self.tick.start()                      # (para dibujar la palomita)
            self.update()
            QTimer.singleShot(1400, self._out)

    def _out(self):
        global TOAST_RECT
        if self._closing:
            return
        self._closing = True
        TOAST_RECT = None
        self.tick.stop()
        self.poll.stop()
        self.fade.setDirection(QVariantAnimation.Direction.Backward)
        self.fade.finished.connect(self.close)
        self.fade.start()

    def mousePressEvent(self, e):  # noqa: N802
        self._out()

    def paintEvent(self, e):  # noqa: N802
        """Propuesta 2 (4-dic-2026, elegida por el usuario): el equipo de lado con su LED latiendo y la memoria USB
        que sale del puerto hacia la derecha con líneas de movimiento y una flecha que invita a tirar. Al sacarla, la
        USB sale volando, el borde pasa de lima a verde y se dibuja la palomita. Diseñado en 920×420 y escalado."""
        import math
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        R = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        s = min(R.width() / 920, R.height() / 420)
        now = time.monotonic()
        still = T.reduce_motion()
        ok = bool(self.done_t)
        dt = now - self.done_t if ok else 0.0

        def eo(x):
            x = max(0.0, min(1.0, x))
            return 1 - (1 - x) ** 3

        def eio(x):
            x = max(0.0, min(1.0, x))
            return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2

        def beat(period):
            return 0.0 if still else 0.5 + 0.5 * math.sin((now - self.t0) * 2 * math.pi / period)

        def col(h, a=1.0):
            c = QColor(h)
            c.setAlphaF(max(0.0, min(1.0, a)))
            return c

        k = 1.0 if (ok and still) else eo(dt / 0.6)
        if ok:
            a_, b_ = QColor(T.ACCENT), QColor(T.OK)
            edge = QColor.fromRgbF(a_.redF() + (b_.redF() - a_.redF()) * k, a_.greenF() + (b_.greenF() - a_.greenF()) * k,
                                   a_.blueF() + (b_.blueF() - a_.blueF()) * k)
        else:                                          # el borde LATE (se ve de reojo desde lejos)
            edge = col(T.ACCENT, 0.5 + 0.5 * beat(1.2))
        width = 4.0 * max(1.0, s)
        p.setPen(QPen(edge, width))
        p.setBrush(QColor(T.SURFACE if not T.NUEVA else T.BG))
        p.drawRoundedRect(R.adjusted(width / 2, width / 2, -width / 2, -width / 2), 48 if T.NUEVA else 28, 48 if T.NUEVA else 28)
        p.translate(R.center().x() - 460 * s, R.center().y() - 210 * s)   # de aquí en adelante, en unidades 920×420
        p.scale(s, s)

        port = QRectF(90, 90, 110, 150)                # el equipo, de lado, con su ranura y su LED
        p.setPen(QPen(QColor(T.MUTED), 3))
        p.setBrush(QColor(T.SURFACE_2))
        p.drawRoundedRect(port, 16, 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.BG))
        p.drawRect(QRectF(port.right() - 8, port.top() + 52, 12, 46))
        p.setBrush(QColor(T.OK) if ok else col(T.ACCENT, 0.3 + 0.7 * (1.0 if still else beat(0.6))))
        p.drawEllipse(QPointF(port.right() - 30, port.top() + 28), 7, 7)

        hh, uw = 46.0, 170.0
        base_x = port.right() + hh * 0.85 - 4

        def usb(x, line, a):
            p.save()
            p.setOpacity(p.opacity() * a)
            y = port.top() + 52
            p.setPen(QPen(QColor(line), 3))
            p.setBrush(QColor(T.SURFACE_2))
            p.drawRoundedRect(QRectF(x, y, uw, hh), hh * 0.22, hh * 0.22)            # cuerpo
            p.setBrush(QColor(T.BORDER_HI))
            p.drawRect(QRectF(x - hh * 0.85, y + hh * 0.18, hh * 0.85, hh * 0.64))   # conector
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col(line, 0.8))
            for kk in (0.33, 0.55):
                p.drawRect(QRectF(x - hh * 0.62, y + hh * kk, hh * 0.18, hh * 0.12))
            p.restore()

        if not ok:
            cyc = 0.0 if still else self.t
            pull = eio(min(cyc, 1.0))
            vis = 1.0 if cyc < 1.0 else 1 - eio((cyc - 1.0) / 0.5)
            x = base_x + 170 * pull
            for i in range(3):                         # líneas de movimiento
                ln = 30 + 20 * i
                p.setPen(QPen(col(T.ACCENT, 0.35 * pull * vis), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                yy = port.top() + 60 + i * 16
                p.drawLine(QPointF(x - hh * 0.85 - 18 - ln, yy), QPointF(x - hh * 0.85 - 18, yy))
            usb(x, T.ACCENT, vis)
            p.setOpacity(0.5 + 0.5 * (1.0 if still else beat(0.8)))   # flecha: «tira hacia aquí»
            ax = 560 + 14 * beat(0.8)
            p.setPen(QPen(QColor(T.ACCENT), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawLine(QPointF(ax, port.top() + 75), QPointF(ax + 70, port.top() + 75))
            p.drawPolyline([QPointF(ax + 48, port.top() + 55), QPointF(ax + 70, port.top() + 75),
                            QPointF(ax + 48, port.top() + 95)])
            p.setOpacity(1.0)
            title, sub, tcol = "Saca la memoria USB", f"{self.names}  ·  fotos copiadas y verificadas", T.TEXT
        else:
            fly = 1.0 if still else eo(dt / 0.5)
            usb(base_x + 170 + 500 * fly, T.OK, 1 - fly)
            kc = 1.0 if still else eo((dt - 0.15) / 0.5)
            u = 34.0                                   # palomita que se dibuja de izquierda a derecha
            path = QPainterPath()
            cx, cy = 640.0, port.top() + 75
            path.moveTo(cx - 1.4 * u, cy)
            path.lineTo(cx - 0.4 * u, cy + u)
            path.lineTo(cx + 1.5 * u, cy - 1.1 * u)
            pen = QPen(QColor(T.OK), u * 0.32, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            if kc < 1.0:
                n = path.length() / pen.widthF()
                pen.setDashPattern([max(0.01, n * kc), n + 1])
            if kc > 0:
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)
            title, sub, tcol = "Memoria retirada", "Sigo con la Selección IA", T.OK
        p.setPen(QColor(tcol))
        p.setFont(font(44, QFont.Weight.Bold))
        p.drawText(QRectF(90, 420 - 150, 920 - 180, 60), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title)
        p.setPen(QColor(T.MUTED))
        p.setFont(font(20))
        p.drawText(QRectF(90, 420 - 90, 920 - 180, 36), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(sub, Qt.TextElideMode.ElideRight, 920 - 180))


# --------------------------------------------------------------------------
class MiniPanel(QWidget):
    """Panel compacto, siempre encima, abajo en el centro: paso actual, tiempo y lo que falta."""

    def __init__(self):
        super().__init__(None, _flags(True))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.resize(560, 74)
        self.title, self.sub, self.right = "", "", ""
        self.frac = -1.0
        self.phase = 0.0
        self.t0 = time.monotonic()
        from rawflow.anim import frame_timer
        self.timer = frame_timer(self, 33, self._spin)

    def _spin(self):
        if 0 <= self.frac <= 1:                        # con avance conocido la barra no se mueve sola: nada que repintar
            return
        x = ((time.monotonic() - self.t0) / 3.0) % 1.0      # va y vuelve suave, con el reloj (antes, a saltos de 60 ms)
        from rawflow.anim import smooth
        self.phase = smooth(2 * x if x < 0.5 else 2 * (1 - x))
        self.update()

    def place(self):
        global OVERLAY_RECT
        g = QGuiApplication.primaryScreen().availableGeometry()
        x, y = g.center().x() - self.width() // 2, g.bottom() - self.height() - 14
        self.move(x, y)
        OVERLAY_RECT = (x - 6, y - 6, self.width() + 12, self.height() + 12)

    def set(self, title: str = None, sub: str = None, right: str = None, frac: float = None):
        if title is not None:
            self.title = title
        if sub is not None:
            self.sub = sub
        if right is not None:
            self.right = right
        if frac is not None:
            self.frac = frac
        self.update()

    def showEvent(self, e):  # noqa: N802
        self.place()
        self.timer.start()
        super().showEvent(e)

    def hideEvent(self, e):  # noqa: N802
        global OVERLAY_RECT
        OVERLAY_RECT = None
        self.timer.stop()
        super().hideEvent(e)

    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        if T.NUEVA:                                    # (26-dic-2026) la pieza negra, en pequeño (con un filo, por si detrás todo es negro)
            p.setPen(QPen(QColor(255, 255, 255, 36), 1))
            p.setBrush(QColor(0, 0, 0))
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        else:
            p.setPen(QPen(QColor(T.ACCENT), 1.2))
            p.setBrush(QColor(13, 14, 17, 238))
            p.drawRoundedRect(r, 18, 18)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.ACCENT))
        p.drawEllipse(QRectF(r.left() + (22 if T.NUEVA else 18), r.center().y() - 5, 10, 10))
        if T.NUEVA:
            p.translate(8, 0)
            r = r.adjusted(0, 0, -26, 0)
        p.setPen(QColor(T.TEXT))
        p.setFont(font(14, QFont.Weight.Bold))
        p.drawText(QRectF(r.left() + 40, r.top() + 12, r.width() - 200, 22), Qt.AlignmentFlag.AlignLeft,
                   self.title if T.NUEVA else f"RAWFLOW · {self.title}")
        p.setPen(QColor(T.MUTED))
        p.setFont(font(11.5))
        fm = p.fontMetrics()
        p.drawText(QRectF(r.left() + 40, r.top() + 36, r.width() - 200, 20), Qt.AlignmentFlag.AlignLeft,
                   fm.elidedText(self.sub, Qt.TextElideMode.ElideRight, int(r.width() - 200)))
        p.setPen(QColor(T.ACCENT))
        p.setFont(font(13, QFont.Weight.Bold))
        p.drawText(QRectF(r.right() - 160, r.top() + 12, 145, 22), Qt.AlignmentFlag.AlignRight, self.right)
        # barra
        bar = QRectF(r.left() + 40, r.bottom() - 12, r.width() - 56, 4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.BORDER))
        p.drawRoundedRect(bar, 2, 2)
        p.setBrush(QColor(T.ACCENT))
        if 0 <= self.frac <= 1:
            p.drawRoundedRect(QRectF(bar.left(), bar.top(), bar.width() * self.frac, bar.height()), 2, 2)
        else:
            w = bar.width() * 0.25
            p.drawRoundedRect(QRectF(bar.left() + (bar.width() - w) * self.phase, bar.top(), w, bar.height()), 2, 2)


def now() -> float:
    return time.monotonic()


# --------------------------------------------------------------------------
# Niveles de ventana de macOS: por encima de la barra de menús (24) y del Dock (20).
LEVEL_CURTAIN, LEVEL_MAIN = 25, 26
# (26-dic-2026, «ninguna app delante de RawFlow… en Mac tiene que funcionar excelente») Durante el evento eso no bastaba: los menús de las apps
# salen en el 101, sus etiquetas de ayuda en el 200 y las de los programas hechos con Qt en el 1000, por delante de la pantalla de proceso. Ella,
# sus botones y el aviso de la memoria van encima de todos. (La ventana principal NO: sus propias listas quedarían debajo.)
LEVEL_COVER = 1001
LEVEL_TOAST = LEVEL_COVER + 2


def set_level(w: QWidget, level: int):
    """Pone la ventana nativa de `w` en un nivel de macOS (0 = normal). Sin efecto fuera de Mac."""
    import sys
    if sys.platform != "darwin":
        return
    from PySide6.QtGui import QGuiApplication
    if QGuiApplication.platformName() != "cocoa":   # (4-dic-2026) sin ventana nativa (pruebas «offscreen»): winId no es
        return                                      # un NSView y objc_msgSend se caía con «Segmentation fault»
    try:
        import ctypes
        objc = ctypes.cdll.LoadLibrary("/usr/lib/libobjc.A.dylib")
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        send = objc.objc_msgSend
        send.restype = ctypes.c_void_p
        send.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        win = send(ctypes.c_void_p(int(w.winId())), objc.sel_registerName(b"window"))
        if not win:
            return
        setl = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long)(("objc_msgSend", objc))
        setl(win, objc.sel_registerName(b"setLevel:"), level)
        # en todos los escritorios y fuera del Stage Manager / Cmd+Tab
        setl(win, objc.sel_registerName(b"setCollectionBehavior:"), (1 | 16 | 64 | 256) if level else 0)
    except Exception:  # noqa: BLE001
        pass


class Curtain(QWidget):
    """Fondo de RawFlow a pantalla completa durante todo el proceso: tapa DxO, Imagen, Bridge y Retouch4me.
    No recibe clics (pasan a la app de debajo) ni el foco. Mientras RawFlow maneja otras apps (pasos 3-4)
    la ventana de RawFlow se oculta y aquí se pinta su imagen en directo, en el mismo sitio."""

    def __init__(self):
        super().__init__(None, _flags(True))
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.src = None            # ventana de RawFlow a pintar (oculta) o None
        self.src_pos = None
        self.snap = None
        self.hint = ""
        self.timer = QTimer(self, interval=500, timeout=self._refresh)

    def cover(self):
        self.setGeometry(QGuiApplication.primaryScreen().geometry())
        self.show()
        set_level(self, LEVEL_CURTAIN)

    def mirror(self, w: QWidget = None, hint: str = ""):
        """w: ventana de RawFlow que se acaba de ocultar (se pinta aquí); None: dejar de pintarla."""
        self.src, self.hint = w, hint
        if w is not None:
            self.src_pos = w.geometry().topLeft() - self.geometry().topLeft()
            self._refresh()
            self.timer.start()
        else:
            self.timer.stop()
            self.snap = None
            self.update()

    def _refresh(self):
        if self.src is not None:
            self.snap = self.src.grab()
            self.update()

    def hideEvent(self, e):  # noqa: N802
        self.timer.stop()
        super().hideEvent(e)

    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.BG))
        if self.snap is not None and self.src_pos is not None:
            p.drawPixmap(self.src_pos, self.snap)
        if self.hint:
            p.setPen(QColor(T.MUTED))
            p.setFont(font(12.5))
            p.drawText(QRectF(0, self.height() - 46, self.width(), 24), Qt.AlignmentFlag.AlignCenter, self.hint)
