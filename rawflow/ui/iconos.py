"""La librería de iconos (QtAwesome), con sus letras cargadas desde la carpeta del programa.

(24-dic-2026, el usuario: «que no salga nada de esa carpeta») QtAwesome copia por su cuenta sus 12 letras y sus tablas a
%LOCALAPPDATA%\\Microsoft\\Windows\\Fonts y las apunta en el registro, por si una directiva de Windows prohíbe las que no
están ahí. Sin eso las lee de su propia carpeta, como en el Mac. Las que ya puso una RawFlow de antes no se borran: las
comparten otros programas (CineCaptions, Tráiler automático).

En todo RawFlow: «from rawflow.ui.iconos import qta», nunca «import qtawesome» a secas (lo vigila una prueba).
"""
import qtawesome as qta
from qtawesome import iconic_font

iconic_font.IconicFont._install_fonts = lambda self, fonts_directory, system_wide=False: fonts_directory

__all__ = ["qta"]
