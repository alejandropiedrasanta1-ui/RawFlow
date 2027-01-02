"""Tema visual: grafito oscuro con acento lima (estilo pantalla de cámara)."""

import os as _os
import sys as _sys


def _interfaz() -> str:
    """«nueva» (25-dic-2026: blanco y negro, una foto y una pieza negra que cambia de forma) o «antigua» (la lima, tal como estaba).
    Se elige en ⚙ › General y vale para toda la sesión: los colores entran en los estilos al cargarse cada módulo."""
    v = _os.environ.get("RAWFLOW_INTERFAZ", "").strip().lower()
    if v not in ("nueva", "antigua"):
        try:
            from rawflow import core
            v = str(core.user_settings().value("interfaz", "") or "").strip().lower()
        except Exception:  # noqa: BLE001  (sin ajustes que leer: la de siempre no, la nueva)
            v = ""
    return v if v == "antigua" else "nueva"


INTERFAZ = _interfaz()
NUEVA = INTERFAZ == "nueva"

BG = "#0D0E11"
SURFACE = "#15171C"
SURFACE_2 = "#1C1F26"
BORDER = "#262A33"
BORDER_HI = "#353A46"
TEXT = "#F1F2F4"
MUTED = "#8B909B"
FAINT = "#838894"          # (4.10) antes #5A5F6A: 2,8:1; (4.81) 4,6:1 también sobre el menú ⚙ (SURFACE_2), WCAG AA
ACCENT = "#D7FF4F"
ACCENT_DIM = "#9DBA3A"
ACCENT_INK = "#11140A"
DANGER = "#FF6B6B"
OK = "#5BE49B"
WARN = "#FFB547"           # (4.65) ámbar: un paso que tardó bastante más de lo estimado
# (4.81, mejora 72) los grises de «pasar el ratón» y «pulsado» estaban escritos a mano en varios sitios
SURFACE_HOVER = "#222631"
SURFACE_PRESSED = "#1A1D24"
ACCENT_RGB, OK_RGB = "215,255,79", "91,228,155"      # los mismos, para «rgba(…)»
VENTANA, VENTANA_2, VENTANA_SOBRE = TEXT, MUTED, (255, 255, 255)      # — ▢ ✕: el trazo, el trazo sin foco y el velo al pasar


def rgb(c: str) -> tuple[int, int, int]:
    """«#D7FF4F» → (215, 255, 79)."""
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


if NUEVA:                  # (25-dic-2026) la interfaz nueva: negro, blanco y grises; el ámbar y el rojo, solo para avisar
    BG, SURFACE, SURFACE_2, BORDER, BORDER_HI = "#000000", "#131315", "#1E1E21", "#1C1C1F", "#2C2C30"
    TEXT, MUTED, FAINT = "#FFFFFF", "#9A9AA1", "#8A8A92"
    ACCENT, ACCENT_DIM, ACCENT_INK, OK = "#FFFFFF", "#B9B9C0", "#000000", "#FFFFFF"
    SURFACE_HOVER, SURFACE_PRESSED = "#242428", "#161618"
    ACCENT_RGB = OK_RGB = "255,255,255"
    VENTANA, VENTANA_2, VENTANA_SOBRE = "#2A2A2E", "#9A9AA1", (0, 0, 0)      # (van sobre el fondo claro)
# (4.81, mejoras 71 y 74) UNA escala de letra y de esquinas para toda la app (antes 9 tamaños sueltos de 11 a 34 px)
FS = {"xs": 11, "sm": 12, "base": 13, "md": 15, "lg": 17, "xl": 22, "xxl": 28, "hero": 38}
R_CARD, R_BTN, R_CHIP, R_INPUT = (14, 10, 16, 10) if not NUEVA else (22, 15, 16, 15)
CHIP_H = 32                # (4.81, mejora 87) chips y botones pequeños: 32 px de alto (antes 28), más fáciles de pulsar

MONO_FAMILIES = ["JetBrains Mono", "SF Mono", "Menlo", "Cascadia Mono", "Consolas", "monospace"]

QSS = f"""
* {{ outline: none; }}
QWidget {{ color: {TEXT}; font-size: 13px; }}
QMainWindow, #root {{ background: {BG}; }}

#panel {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: {R_CARD + 2}px;
}}
#sectionTitle {{ color: {MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1.5px; }}
#wordmark {{ font-size: 22px; font-weight: 800; letter-spacing: 3px; }}
#tagline {{ color: {MUTED}; font-size: 13px; }}
#muted {{ color: {MUTED}; }}
#faint {{ color: {FAINT}; font-size: 12px; }}
#bigNumber {{ font-size: 34px; font-weight: 700; }}
#bigLabel {{ color: {MUTED}; font-size: 12px; }}
#pathLabel {{ color: {TEXT}; font-size: 13px; }}

#chip {{
    background: {SURFACE_2}; border: 1px solid {BORDER};
    border-radius: 14px; padding: 3px 12px; color: {MUTED}; font-size: 12px; font-weight: 600;
}}
#chipOk {{
    background: rgba({OK_RGB},0.10); border: 1px solid rgba({OK_RGB},0.35);
    border-radius: 14px; padding: 3px 12px; color: {OK}; font-size: 12px; font-weight: 600;
}}
#chipWarn {{
    background: rgba(255,107,107,0.10); border: 1px solid rgba(255,107,107,0.35);
    border-radius: 14px; padding: 3px 12px; color: {DANGER}; font-size: 12px; font-weight: 600;
}}
#formatChip {{
    background: rgba({ACCENT_RGB},0.08); border: 1px solid rgba({ACCENT_RGB},0.30);
    border-radius: 9px; padding: 2px 8px; color: {ACCENT}; font-size: 11px; font-weight: 600;
}}

QLineEdit, QDateEdit {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 10px;
    padding: 10px 12px; font-size: 15px; font-weight: 400; selection-background-color: {ACCENT};
    selection-color: {ACCENT_INK};
}}
QLineEdit:focus, QDateEdit:focus {{ border: 1px solid {ACCENT}; }}
QLineEdit::placeholder {{ color: {FAINT}; }}
QLineEdit#eventName {{ font-size: 17px; font-weight: 500; padding: 11px 14px; border-radius: {R_INPUT}px; }}
QLineEdit#eventName:hover {{ border-color: {BORDER_HI}; }}
QLineEdit#eventName:focus {{ border-color: {ACCENT}; }}
QLineEdit#eventName:disabled {{ color: {MUTED}; background: {SURFACE}; }}
QDateEdit::drop-down {{ border: none; width: 26px; }}
QDateEdit::down-arrow {{ image: none; width: 0; }}

QCalendarWidget QWidget {{ background: {SURFACE_2}; color: {TEXT}; }}
QCalendarWidget QToolButton {{ background: transparent; color: {TEXT}; font-weight: 600; padding: 6px; }}
QCalendarWidget QAbstractItemView:enabled {{
    background: {SURFACE}; selection-background-color: {ACCENT}; selection-color: {ACCENT_INK};
}}

QPushButton {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 10px;
    padding: 8px 14px; color: {TEXT}; font-weight: 500;
}}
QPushButton:hover {{ border-color: {BORDER_HI}; }}      /* (4.81, mejora 67) el fondo lo aclara ux.HoverVeil, suave */
QPushButton:pressed {{ background: {SURFACE_PRESSED}; }}
QPushButton:disabled {{ color: {FAINT}; }}

#primary {{
    background: {ACCENT}; color: {ACCENT_INK}; border: none; border-radius: 14px;
    padding: 16px 22px; font-size: 16px; font-weight: 700;
}}
#primary:hover {{ background: {"#E8E8EC" if NUEVA else "#E3FF7A"}; }}
#primary:pressed {{ background: {ACCENT_DIM}; }}
#primary:disabled {{ background: {"#2A2A2E" if NUEVA else "#2A2E36"}; color: {FAINT}; border: 1px solid rgba({ACCENT_RGB},0.16); }}

#ghost {{ background: transparent; border: none; color: {MUTED}; padding: 4px 6px; }}
#ghost:hover {{ color: {TEXT}; }}

/* botones de la cabecera: misma pastilla que los chips de estado (alto, radio y borde iguales) */
#chipButton {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 14px;
    padding: 0 12px; color: {MUTED}; font-size: 12px; font-weight: 600;
}}
#chipButton:hover {{ border-color: {BORDER_HI}; color: {TEXT}; }}
#chipButton:pressed {{ background: {SURFACE_PRESSED}; }}
#chipButton:checked {{ color: {ACCENT}; border-color: rgba({ACCENT_RGB},0.55); background: rgba({ACCENT_RGB},0.10); }}
#chipButton[tone="bad"] {{ color: {DANGER}; border-color: rgba(255,107,107,0.45); background: rgba(255,107,107,0.08); }}
#chipButton[tone="bad"]:hover {{ border-color: rgba(255,107,107,0.7); }}
#chipButton[tone="accent"] {{ color: {ACCENT}; border-color: rgba({ACCENT_RGB},0.45); background: rgba({ACCENT_RGB},0.08); }}
#chipButton[tone="accent"]:hover {{ border-color: {ACCENT}; }}
#danger {{ background: transparent; border: 1px solid rgba(255,107,107,0.4); color: {DANGER}; }}

QCheckBox {{ color: {MUTED}; spacing: 8px; }}
QCheckBox:hover {{ color: {TEXT}; }}
QCheckBox::indicator {{
    width: 18px; height: 18px; border-radius: 6px;
    border: 1px solid {BORDER_HI}; background: {SURFACE_2};
}}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px 0; }}
QScrollBar::handle:vertical {{ background: {BORDER_HI}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QMessageBox {{ background: {SURFACE}; }}
QMessageBox QLabel {{ color: {TEXT}; font-size: 14px; }}
QMessageBox QPushButton {{ min-width: 76px; }}

/* (4.81, mejora 81) foco visible SOLO al moverse con el teclado (Tab): ux.AppPolish pone «kbfocus» */
QPushButton[kbfocus="true"], QLineEdit[kbfocus="true"] {{ border: 2px solid {ACCENT}; }}
#primary[kbfocus="true"] {{ border: 2px solid {TEXT}; }}

QToolTip {{
    background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER_HI};
    border-radius: 6px; padding: 6px;
}}
"""

if NUEVA:                  # (26-dic-2026) todas las ventanas, como la pieza: sin rayas alrededor, y los botones, pastillas
    QSS += f"""
#sectionTitle {{ color: {TEXT}; font-size: 24px; font-weight: 500; }}
QPushButton {{ border: none; border-radius: 15px; padding: 8px 16px; }}
QLineEdit, QDateEdit {{ border: 1px solid transparent; border-radius: 15px; padding: 9px 14px; }}
QLineEdit:focus, QDateEdit:focus {{ border: 1px solid {MUTED}; }}
#primary {{ border-radius: 17px; }}
#chipButton {{ border: none; border-radius: 14px; padding: 0 14px; font-weight: 500; }}
#chipButton:checked {{ background: {ACCENT}; color: {ACCENT_INK}; }}
QCheckBox::indicator {{ border: none; border-radius: 7px; }}
QToolTip {{ border: none; border-radius: 10px; padding: 8px 12px; }}
"""
    if _sys.platform == "darwin":      # (26-dic-2026, visto en un Mac) su letra es más baja: el botón quedaba en 28 puntos, menos que su redondeo (15 + 15), y
        QSS += "QPushButton { border-radius: 14px; padding: 9px 16px; }\n"              # entonces Qt lo dibuja cuadrado


def rotulo(s: str) -> str:
    """«CORREO»: con la interfaz nueva, sin gritar («Correo»)."""
    return s if not NUEVA else s[:1] + s[1:].lower()


def fino(qss: str) -> str:
    """Con la interfaz nueva no hay negritas ni letras separadas (Qt no hace caso de «letter-spacing: 0»: hay que quitarlo)."""
    import re
    return qss if not NUEVA else re.sub(r"letter-spacing: ?[\d.]+(px)?;?", "", re.sub(r"font-weight: ?[67]00", "font-weight:500", qss))


QSS = fino(QSS)

_REDUCE_MOTION: list = []
MOTION_LEVELS = ("completas", "suaves", "ninguna")
_MOTION: list = []


def _system_reduce() -> bool:
    """¿El sistema pide menos movimiento? Mac: «Reducir movimiento» (Accesibilidad). Windows (4.81, mejora 62):
    «Efectos de animación» apagado (Configuración › Accesibilidad › Efectos visuales)."""
    v = False
    try:
        import subprocess
        import sys
        if sys.platform == "darwin":
            out = subprocess.run(["defaults", "read", "com.apple.universalaccess", "reduceMotion"],
                                 capture_output=True, text=True, timeout=3).stdout.strip()
            v = out == "1"
        elif sys.platform == "win32":
            import ctypes
            on = ctypes.c_int(1)
            if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0):   # SPI_GETCLIENTAREAANIMATION
                v = not on.value
    except Exception:  # noqa: BLE001
        pass
    return v


def motion_level() -> str:
    """(4.81, mejora 62) ⚙ › «Animaciones»: completas (todo), suaves (más cortas y sin adornos: rebotes, parallax,
    brillos que cruzan) o ninguna. Con el sistema en «reducir movimiento», ninguna."""
    # (9-dic-2026, «deja todo por default») ya no se elige en ⚙: siempre «completas» (lo guardado antes no cuenta)
    if not _MOTION:
        _MOTION.append("completas")
    return _MOTION[0]


def set_motion_level(lvl: str) -> None:
    from rawflow.core import user_settings
    user_settings().setValue("animaciones", lvl)
    _MOTION[:] = [lvl if lvl in MOTION_LEVELS else "completas"]


def reduce_motion() -> bool:
    """¿Nada de animaciones decorativas? Si el sistema lo pide o en ⚙ › Animaciones = «ninguna»: se respeta."""
    if not _REDUCE_MOTION:
        _REDUCE_MOTION.append(_system_reduce())
    return _REDUCE_MOTION[0] or motion_level() == "ninguna"


def decorative() -> bool:
    """¿Adornos (rebotes, parallax, barridos de luz)? Solo con las animaciones «completas» y sin «reducir movimiento»."""
    return not reduce_motion() and motion_level() == "completas"
