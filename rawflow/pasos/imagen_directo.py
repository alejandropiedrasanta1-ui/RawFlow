"""La lista de proyectos de Imagen, tal como la da Imagen: por accesibilidad, sin leer la pantalla (31-dic-2026, Windows).

Cada proyecto es una fila «Abrir <nombre>» con sus celdas: nombre, perfil, estado, nº de fotos, fecha, nube y siguiente paso. Medido con la Imagen de verdad en
un escritorio oculto: 0,06 s la lista entera (leer la pantalla, ~1 s, y a veces no leía el estado: el evento de prueba esperó 3 min con «no se lee»).

Lo que dice el estado mientras trabaja, en orden: «Subiendo fotos · 61% 0.61», «Preparando la edición», «Edición · Falta 1 minuto 0.666025», «Edición · Casi listo 1»,
«Lista para revisión» y, ya descargado, «Entrenar Perfil». El número del final es su barra (0 a 1).

Desde ese día el botón «Revisa ediciones» está SIEMPRE, también con la subida al 0 %: antes solo salía al terminar, y RawFlow lo tomaba por «ya está»."""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field

from rawflow.pasos.imagen_ui import norm

EXE = "ImagenAI.exe"
CELDA = "50029"                       # DataItem: las celdas de la tabla


@dataclass
class Fila:
    estado: str                       # sin el número de la barra
    avance: float | None = None       # la barra, 0 a 1
    fotos: int | None = None
    boton: object = None              # el control del «siguiente paso» («Revisa ediciones», «Revisa en Adobe»…)
    celdas: list[str] = field(default_factory=list)

    def falta_min(self) -> int | None:
        """Los minutos que dice Imagen que faltan («Falta 1 minuto», «Faltan 12 minutos», «Faltan 2 horas»)."""
        m = re.search(r"faltan? (\d+) (minuto|hora)", norm(self.estado))
        return int(m.group(1)) * (60 if m.group(2) == "hora" else 1) if m else None


def _se_puede() -> bool:
    return sys.platform == "win32" and os.environ.get("RAWFLOW_SIN_APPS") != "1" and os.environ.get("RAWFLOW_SIN_MANOS") != "0"


def _de(controles: list, proyecto: str) -> Fila | None:
    filas = [c for c in controles if c.nombre.strip() in (f"Abrir {proyecto}", f"Open {proyecto}") and c.rect[2] > 400]
    if not filas:
        return None
    x0, y0, an, al = filas[0].rect
    dentro = sorted((c for c in controles if c.rect[2] > 0 and c.nombre.strip() and c.nombre != filas[0].nombre and x0 <= c.rect[0] < x0 + an
                     and y0 <= c.rect[1] + c.rect[3] / 2 < y0 + al), key=lambda c: c.rect[0])
    celdas = [c for c in dentro if c.tipo == CELDA]
    if len(celdas) < 4:
        return None
    # el estado, por el título de su columna; si no está, la tercera
    titulo = next((c for c in controles if c.nombre.strip() in ("Estado", "Status") and c.rect[2] > 0 and c.rect[1] < y0), None)
    estado = min(celdas, key=lambda c: abs(c.rect[0] - titulo.rect[0])) if titulo is not None else celdas[2]
    texto = estado.nombre.strip()
    m = re.search(r"\s(\d(?:\.\d+)?)$", texto)
    avance = min(1.0, float(m.group(1))) if m else None
    i = celdas.index(estado)
    fotos = next((int(c.nombre) for c in celdas[i + 1:i + 3] if c.nombre.strip().isdigit()), None)
    botones = [c for c in dentro if c.tipo == "boton" and re.match(r"(revis|descarg|entrenar|review|download|train)", norm(c.nombre))]
    return Fila(texto[:m.start()].strip() if m else texto, avance, fotos, botones[-1] if botones else None, [c.nombre for c in celdas])


def fila(proyecto: str) -> Fila | None:
    """La fila de ese proyecto (nombre exacto), o None si no se ve la lista, no está en ella o Imagen no la deja leer así: entonces, leyendo la pantalla."""
    if not _se_puede() or not proyecto:
        return None
    try:
        from rawflow.sistema import uia
        for h in uia.ventanas_de(EXE):
            r = uia.de_ventana(h)
            f = _de(r.todos(), proyecto) if r is not None else None
            if f is not None:
                return f
    except Exception:  # noqa: BLE001  (una ventana que se cierra mientras se mira)
        pass
    return None


def boton(*nombres: str) -> object | None:
    """El botón de Imagen que se llama exactamente así (su control), o None."""
    if not _se_puede():
        return None
    try:
        from rawflow.sistema import uia
        for h in uia.ventanas_de(EXE):
            r = uia.de_ventana(h)
            for c in r.todos() if r is not None else ():
                if c.tipo == "boton" and c.nombre.strip() in nombres and c.rect[2] > 0 and not c.escondido:
                    return c
    except Exception:  # noqa: BLE001
        pass
    return None


def en_adobe() -> bool:
    """Con el menú de «Revisa ediciones» abierto, elige «Revisa en Adobe» por su nombre. Solo si al lado está «Revisa en Imagen» (ver imagen_ui.opcion_adobe)."""
    if not _se_puede():
        return False
    try:
        from rawflow.sistema import uia
        for h in uia.ventanas_de(EXE):
            r = uia.de_ventana(h)
            cs = [c for c in (r.todos() if r is not None else []) if c.rect[2] > 0 and norm(c.nombre).strip() in ("revisa en adobe", "revisa en imagen", "review in adobe", "review in imagen")]
            for a in cs:
                if norm(a.nombre).strip().endswith("adobe") and any(not norm(c.nombre).strip().endswith("adobe") and 0 < c.rect[1] - a.rect[1] < 4 * a.rect[3] and abs(c.rect[0] - a.rect[0]) < 40
                                                                   for c in cs):
                    return bool(a.pulsa())
    except Exception:  # noqa: BLE001
        pass
    return False
