"""Un fallo al dibujar no puede parar un evento. (31-dic-2026) Si una ventana fallaba a mitad de pintarse, Qt se quedaba con el pincel abierto y se caía
RawFlow entero, con el evento en marcha (comprobado: salida 139 a la primera). Desde aquí, toda ventana de RawFlow que se dibuje sola se pinta a salvo:
el pincel se cierra, el fallo se escribe una vez en fallos.log y lo demás sigue. Se pone solo, al nacer cada clase: no hay que acordarse.
"""
from __future__ import annotations

import functools
import sys

FALLOS: list[str] = []                          # los de esta vez, uno por sitio (las pruebas miran que no haya ninguno)
_DICHOS: set = set()


def _suelta(tb) -> tuple:
    """Cierra los pinceles que quedaron abiertos por el camino. → (archivo, línea) donde falló."""
    from PySide6.QtGui import QPainter
    donde = ("", 0)
    while tb is not None:
        donde = tb.tb_frame.f_code.co_filename, tb.tb_lineno
        for v in list(tb.tb_frame.f_locals.values()):
            if isinstance(v, QPainter) and v.isActive():
                v.end()
        tb = tb.tb_next
    return donde


def a_salvo(pinta):
    @functools.wraps(pinta)
    def paintEvent(self, e):  # noqa: N802
        try:
            return pinta(self, e)
        except Exception as x:  # noqa: BLE001
            sitio = _suelta(x.__traceback__)
            if sitio not in _DICHOS:                # (a 60 veces por segundo, una basta)
                _DICHOS.add(sitio)
                FALLOS.append(f"{type(self).__name__}: {type(x).__name__}: {x} ({sitio[0]}:{sitio[1]})")
                sys.excepthook(type(x), x, x.__traceback__)
            return None
    paintEvent.a_salvo = True
    return paintEvent


def pon() -> None:
    from PySide6.QtWidgets import QWidget

    def nace(cls, **_k):
        f = cls.__dict__.get("paintEvent")
        if f is not None and not getattr(f, "a_salvo", False):
            cls.paintEvent = a_salvo(f)
    QWidget.__init_subclass__ = classmethod(nace)
