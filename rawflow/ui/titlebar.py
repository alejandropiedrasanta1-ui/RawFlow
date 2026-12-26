"""(9-dic-2026, el usuario: «mételo adentro del programa») Windows: sin la barra de título de Windows. Minimizar,
maximizar y cerrar van dentro de RawFlow, arriba a la derecha, a la altura del ⚙; la fila de arriba (la marca, el
fondo) sirve para arrastrar la ventana. Siguen funcionando los bordes para cambiar el tamaño, el doble clic para
maximizar, Snap (arrastrar a un borde, Win+flechas) y, en Windows 11, el menú de Snap al pasar por ▢.

Cómo: la ventana conserva su estilo de Windows (marco que se estira, animaciones, sombra, esquinas redondas), pero
WM_NCCALCSIZE le da a RawFlow toda la ventana y WM_NCHITTEST dice qué es borde, qué es barra para arrastrar y qué es ▢.
En el Mac no cambia nada: los semáforos de macOS siguen como siempre."""
from __future__ import annotations

import sys
from collections.abc import Callable

from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QColor, QCursor, QFont, QPainter
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QWidget

from rawflow import theme as T

ON = sys.platform == "win32"

BTN_W, BTN_H = 46, 40                 # como los de Windows 11, a la altura del ⚙ (40 px)
EDGE = 8                              # px del borde con los que se estira la ventana
CLOSE_RED = "#C42B1C"                 # el rojo de «cerrar» de Windows 11

# mensajes y valores de Windows
WM_NCCALCSIZE, WM_NCHITTEST = 0x0083, 0x0084
WM_NCMOUSEMOVE, WM_NCLBUTTONDOWN, WM_NCLBUTTONUP, WM_NCLBUTTONDBLCLK = 0x00A0, 0x00A1, 0x00A2, 0x00A3
WM_NCMOUSELEAVE = 0x02A2
HTCLIENT, HTCAPTION, HTMAXBUTTON = 1, 2, 9
HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT, HTTOPRIGHT, HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = 10, 11, 12, 13, 14, 15, 16, 17

GLYPHS = {"min": "", "max": "", "restore": "", "close": ""}   # Segoe Fluent Icons / MDL2


class _WinButton(QAbstractButton):
    """Un botón de ventana dibujado a mano: el símbolo de Windows, fondo al pasar el ratón (rojo en cerrar)."""

    def __init__(self, kind: str, parent: QWidget):
        super().__init__(parent)
        self.kind = kind
        self.nc_hover = False         # ▢ recibe el ratón por Windows (menú de Snap), no por Qt
        self.nc_down = False
        self.setFixedSize(BTN_W, BTN_H)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setAccessibleName({"min": "Minimizar", "max": "Maximizar", "close": "Cerrar"}[kind])
        self.setToolTip(self.accessibleName())
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def enterEvent(self, e):  # noqa: N802
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        hover = self.underMouse() or self.nc_hover
        down = self.isDown() or self.nc_down
        if hover or down:
            if self.kind == "close":
                c = QColor(CLOSE_RED)
                if down:
                    c = c.darker(115)
            else:
                c = QColor(*T.VENTANA_SOBRE, 26 if down else 18)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(self.rect().adjusted(1, 4, -1, -4), 6, 6)
        g = self.kind
        if g == "max" and self.window().isMaximized():
            g = "restore"
        f = QFont()
        f.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
        f.setPixelSize(10)
        p.setFont(f)
        txt = QColor("white") if (self.kind == "close" and (hover or down)) else QColor(T.VENTANA)
        if not self.window().isActiveWindow() and not (hover or down):
            txt = QColor(T.VENTANA_2)
        p.setPen(txt)
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, GLYPHS[g])


class WindowButtons(QWidget):
    """— ▢ ✕ arriba a la derecha de la ventana (por encima del muro de fotos)."""

    def __init__(self, win: QWidget, parent: QWidget):
        super().__init__(parent)
        self.win = win
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.b_min = _WinButton("min", self)
        self.b_max = _WinButton("max", self)
        self.b_close = _WinButton("close", self)
        for b in (self.b_min, self.b_max, self.b_close):
            lay.addWidget(b)
        self.b_min.clicked.connect(win.showMinimized)
        self.b_max.clicked.connect(self.toggle_max)
        self.b_close.clicked.connect(win.close)
        self.setFixedSize(BTN_W * 3, BTN_H)
        win.installEventFilter(self)

    def toggle_max(self) -> None:
        if self.win.isMaximized():
            self.win.showNormal()
        else:
            self.win.showMaximized()

    def eventFilter(self, obj, ev):  # noqa: N802
        if obj is self.win and ev.type() in (QEvent.Type.WindowStateChange, QEvent.Type.ActivationChange):
            for b in (self.b_min, self.b_max, self.b_close):
                b.update()
        return False

    def set_nc(self, hover: bool, down: bool | None = None) -> None:
        b = self.b_max
        changed = b.nc_hover != hover or (down is not None and b.nc_down != down)
        b.nc_hover = hover
        if down is not None:
            b.nc_down = down
        if changed:
            b.update()


def setup(win: QWidget) -> None:
    """Antes de enseñar la ventana: sin el marco de Qt, pero con el estilo de Windows que da bordes, Snap,
    animaciones y sombra. (Con FramelessWindowHint Qt no cuenta marco: así sus medidas y las nuestras coinciden.)"""
    if not ON:
        return
    win.setWindowFlags(win.windowFlags() | Qt.WindowType.FramelessWindowHint)
    try:
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        hwnd = wintypes.HWND(int(win.winId()))
        GWL_STYLE = -16
        WS_CAPTION, WS_THICKFRAME, WS_SYSMENU = 0x00C00000, 0x00040000, 0x00080000
        WS_MINIMIZEBOX, WS_MAXIMIZEBOX = 0x00020000, 0x00010000
        get = getattr(u, "GetWindowLongPtrW", u.GetWindowLongW)
        put = getattr(u, "SetWindowLongPtrW", u.SetWindowLongW)
        get.restype = ctypes.c_ssize_t
        get.argtypes = [wintypes.HWND, ctypes.c_int]
        put.restype = ctypes.c_ssize_t
        put.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        put(hwnd, GWL_STYLE, get(hwnd, GWL_STYLE) | WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX
            | WS_MAXIMIZEBOX)

        class MARGINS(ctypes.Structure):
            _fields_ = [("l", ctypes.c_int), ("r", ctypes.c_int), ("t", ctypes.c_int), ("b", ctypes.c_int)]
        ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(MARGINS(0, 0, 1, 0)))   # la sombra
        SWP = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020          # NOSIZE NOMOVE NOZORDER NOACTIVATE FRAMECHANGED
        u.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP)
    except Exception:  # noqa: BLE001
        pass


def _resize_border(hwnd) -> tuple:
    """Lo que Windows deja fuera del monitor al maximizar una ventana con bordes (marco + relleno), en px reales."""
    import ctypes
    u = ctypes.windll.user32
    try:
        dpi = u.GetDpiForWindow(hwnd)
        fx = u.GetSystemMetricsForDpi(32, dpi) + u.GetSystemMetricsForDpi(92, dpi)   # SM_CXSIZEFRAME + PADDEDBORDER
        fy = u.GetSystemMetricsForDpi(33, dpi) + u.GetSystemMetricsForDpi(92, dpi)   # SM_CYSIZEFRAME
    except Exception:  # noqa: BLE001
        fx = u.GetSystemMetrics(32) + u.GetSystemMetrics(92)
        fy = u.GetSystemMetrics(33) + u.GetSystemMetrics(92)
    return fx, fy


def handle(win: QWidget, buttons: WindowButtons | None, drag_h: Callable[[], int], message) -> int | None:
    """Desde nativeEvent: el resultado para Windows, o None si lo lleva Qt como siempre."""
    from ctypes import wintypes
    msg = wintypes.MSG.from_address(int(message))
    m = msg.message
    if m == WM_NCCALCSIZE:
        if not msg.wParam:
            return None
        if win.isMaximized() and not win.isFullScreen():
            # maximizada, Windows la pone un marco más grande que el monitor: sin esto se cortaría por los lados
            rc = wintypes.RECT.from_address(msg.lParam)
            fx, fy = _resize_border(msg.hWnd)
            rc.left += fx
            rc.right -= fx
            rc.top += fy
            rc.bottom -= fy
        return 0                                  # el resto de la ventana, todo para RawFlow (sin barra de título)
    if m == WM_NCHITTEST:
        p = win.mapFromGlobal(QCursor.pos())
        x, y, w, h = p.x(), p.y(), win.width(), win.height()
        if not (win.isMaximized() or win.isFullScreen()):
            left, right, top, bottom = x < EDGE, x >= w - EDGE, y < EDGE, y >= h - EDGE
            if top and left:
                return HTTOPLEFT
            if top and right:
                return HTTOPRIGHT
            if bottom and left:
                return HTBOTTOMLEFT
            if bottom and right:
                return HTBOTTOMRIGHT
            if left:
                return HTLEFT
            if right:
                return HTRIGHT
            if top:
                return HTTOP
            if bottom:
                return HTBOTTOM
        if buttons is not None and buttons.isVisible():
            bm = buttons.b_max
            if QRect(bm.mapTo(win, QPoint(0, 0)), bm.size()).contains(p):
                return HTMAXBUTTON                # Windows 11 enseña su menú de Snap al pasar por ▢
        if y < drag_h():
            cw = win.centralWidget()
            child = cw.childAt(cw.mapFrom(win, p)) if cw is not None else None
            pulsa = getattr(child, "se_pulsa", None)       # (25-dic-2026) la interfaz nueva es una sola pieza: ella sabe dónde hay botones
            if pulsa is not None:
                return HTCLIENT if pulsa(child.mapFrom(win, p)) else HTCAPTION
            if child is None or _draggable(child, cw):
                return HTCAPTION
        return HTCLIENT
    if buttons is not None and m in (WM_NCMOUSEMOVE, WM_NCLBUTTONDOWN, WM_NCLBUTTONUP, WM_NCLBUTTONDBLCLK,
                                     WM_NCMOUSELEAVE):
        on_max = m != WM_NCMOUSELEAVE and msg.wParam == HTMAXBUTTON
        if m == WM_NCMOUSELEAVE or (m == WM_NCMOUSEMOVE and not on_max):
            buttons.set_nc(False, False)
            return None
        if not on_max:
            buttons.set_nc(False, False)
            return None
        if m == WM_NCMOUSEMOVE:
            buttons.set_nc(True)
            _track_nc_leave(msg.hWnd)
            return None                           # que Windows también lo vea: así sale el menú de Snap
        if m in (WM_NCLBUTTONDOWN, WM_NCLBUTTONDBLCLK):
            buttons.set_nc(True, True)
            return 0                              # sin el botón viejo de Windows
        if m == WM_NCLBUTTONUP:
            was = buttons.b_max.nc_down
            buttons.set_nc(True, False)
            if was:
                buttons.toggle_max()
            return 0
    return None


def _draggable(child: QWidget, root: QWidget) -> bool:
    """¿Arrastra la ventana? Sí el fondo, el muro y los textos; no los botones, interruptores ni campos."""
    from PySide6.QtWidgets import QLabel, QLineEdit
    w = child
    while w is not None and w is not root:
        if isinstance(w, (QAbstractButton, QLineEdit)) or w.objectName() in ("chipButton", "gearButton"):
            return False
        if not isinstance(w, QLabel) and w.focusPolicy() != Qt.FocusPolicy.NoFocus \
                and type(w).__name__ not in ("Muro", "QWidget", "QFrame"):
            return False
        w = w.parentWidget()
    return True


def _track_nc_leave(hwnd) -> None:
    import ctypes
    from ctypes import wintypes

    class TRACKMOUSEEVENT(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("dwFlags", wintypes.DWORD), ("hwndTrack", wintypes.HWND),
                    ("dwHoverTime", wintypes.DWORD)]
    TME_LEAVE, TME_NONCLIENT = 0x2, 0x10
    t = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), TME_LEAVE | TME_NONCLIENT, hwnd, 0)
    try:
        ctypes.windll.user32.TrackMouseEvent(ctypes.byref(t))
    except Exception:  # noqa: BLE001
        pass
