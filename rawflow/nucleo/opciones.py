"""⚙ Ajustes › General: opciones de cómo trabaja RawFlow que antes solo se podían cambiar con variables de entorno.

(21-dic-2026, el usuario: «mejora la página general para que tenga más opciones y ajustes») Cada opción enciende o
apaga algo que el código ya hacía (todas vienen ENCENDIDAS, como hasta hoy): se guarda en los ajustes de RawFlow y, al
arrancar o al cambiarla, se pone su variable (RAWFLOW_…) para que el pipeline la lea donde siempre. Si no se ha tocado
nunca, no se pone nada: manda lo de antes (y lo que fijen las pruebas).
(25-dic-2026, «menos texto y más motions») El título, corto: es lo único que se lee en su fila. `desc` (una frase) sale en el rincón de
la barra al mirarla, con `dibujo` (rawflow/ui/dibujos.py) en grande.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Opcion:
    key: str                 # clave en los ajustes de RawFlow
    env: str                 # variable que lee el código
    group: str               # tarjeta de la página General
    title: str
    desc: str
    kind: str = "switch"     # «switch» | «choice» | «text»
    off_value: str = "0"     # lo que vale la variable con el interruptor apagado
    on_value: str = ""       # "" = se quita (lo de siempre)
    choices: tuple[tuple[str, str], ...] = field(default_factory=tuple)   # (texto, valor)
    dibujo: str = ""         # el suyo, de rawflow/ui/dibujos.py
    default: bool = True     # cómo viene de fábrica (23-dic-2026: apagado, lo que aún no se ha medido en un evento real)


OPCIONES: tuple[Opcion, ...] = (
    Opcion("op_copiar_antes", "RAWFLOW_COPIAR_ANTES", "memoria", "Copiar al conectar",
           "Copia los RAW mientras escribes el nombre: al pulsar Empezar ya están.", dibujo="copiar"),
    Opcion("op_ia_al_copiar", "RAWFLOW_IA_AL_COPIAR", "memoria", "IA mientras copia",
           "La Selección IA mide cada foto según llega: el paso 3 casi no tarda.", dibujo="mirar"),
    Opcion("op_igualar", "RAWFLOW_IGUALAR", "seleccion", "Igualar la luz",
           "Las fotos seguidas de una misma escena salen con la misma exposición.", dibujo="igualar"),
    Opcion("op_nivelar_ia", "RAWFLOW_NIVELAR_DINO", "seleccion", "Nivelar con IA",
           "La IA local (DINOv2) reconoce escenas parecidas para nivelar la exposición.", dibujo="nivelar"),
    Opcion("op_r4m_calentar", "RAWFLOW_R4M_CALENTAR", "retoque", "Precalentar",
           "Retouch4me carga su motor mientras Imagen trabaja: el paso 5 arranca sin esperar.", dibujo="calentar"),
    Opcion("op_r4m_adelanto", "RAWFLOW_ADELANTO", "retoque", "Adelantar",
           "Retouch4me empieza mientras Bridge exporta (más de 70 fotos). Aún sin medir en un evento real.",
           on_value="1", default=False, dibujo="adelantar"),
    Opcion("op_r4m_procesos", "RAWFLOW_R4M_PROCESOS", "retoque", "Fotos a la vez",
           "Cuántas retoca Retouch4me a la vez. Automático: las que caben en la gráfica, hasta 3.", kind="choice",
           choices=(("Automático", ""), ("1", "1"), ("2", "2"), ("3", "3"), ("4", "4")), dibujo="varias"),
    Opcion("op_mini_a_la_vez", "RAWFLOW_MINI_A_LA_VEZ", "retoque", "JPEGmini a la vez",
           "Aligera las fotos finales mientras CineSlide arma la presentación.", dibujo="a_la_vez"),
    Opcion("op_etiquetas", "RAWFLOW_ETIQUETAS", "entrega", "Etiquetas",
           "Cada foto final lleva el evento, la fecha y su momento: se buscan en Bridge y Lightroom.", dibujo="etiqueta"),
    Opcion("op_etiquetas_ia", "RAWFLOW_ETIQUETAS_IA", "entrega", "Momentos con IA",
           "La IA local reconoce Ceremonia, Familia, Baile… para las etiquetas.", dibujo="momentos"),
    Opcion("op_partes", "RAWFLOW_PARTES", "entrega", "Por partes",
           "Nombra las finales Maquillaje, Iglesia y Recepción. Si no lo ve claro, solo numeradas.", kind="choice",
           choices=(("Bodas y XV", ""), ("Solo bodas", "bodas"), ("No", "0")), dibujo="partes"),
    Opcion("op_no_cerrar", "RAWFLOW_NO_CERRAR", "equipo", "No cerrar",
           "RawFlow cierra los demás programas al empezar; estos no. Separados por comas: Spotify, WhatsApp.", kind="text",
           dibujo="proteger"),
    Opcion("op_actualizar", "RAWFLOW_SIN_ACTUALIZAR", "equipo", "Buscar versiones",
           "Al abrir, mira si hay una RawFlow nueva. Nunca con un evento en marcha.", off_value="1", dibujo="buscar"),
)
BY_KEY: dict[str, Opcion] = {o.key: o for o in OPCIONES}
GROUPS = (("memoria", "Al conectar"), ("seleccion", "Selección"),
          ("retoque", "Retoque"), ("entrega", "Entrega"), ("equipo", "Equipo"))


def _stored(settings, o: Opcion):
    v = settings.value(o.key, None)
    return None if v is None or v == "" and o.kind == "switch" else v


def is_on(settings, o: Opcion) -> bool:
    v = _stored(settings, o)
    if v is None:                                   # sin tocar: lo que diga la variable (encendido por defecto)
        return os.environ.get(o.env, o.on_value if o.default else o.off_value) != o.off_value
    return str(v).lower() in ("true", "1", "yes")


def value(settings, o: Opcion) -> str:
    v = _stored(settings, o)
    return str(v) if v is not None else os.environ.get(o.env, "")


def _set_env(o: Opcion, on=None, text=None) -> None:
    if o.kind == "switch":
        v = "" if on == o.default else o.on_value if on else o.off_value      # (como viene de fábrica: sin la variable)
        if v:
            os.environ[o.env] = v
        else:
            os.environ.pop(o.env, None)
    else:
        if text:
            os.environ[o.env] = text
        else:
            os.environ.pop(o.env, None)


def apply(settings) -> list[str]:
    """Al arrancar: pone las variables de las opciones que el usuario ha cambiado alguna vez. → sus claves."""
    done = []
    for o in OPCIONES:
        v = _stored(settings, o)
        if v is None:
            continue
        if o.kind == "switch":
            _set_env(o, on=str(v).lower() in ("true", "1", "yes"))
        else:
            t = str(v).strip()
            _set_env(o, text=no_cerrar_names(t) if o.key == "op_no_cerrar" else t)   # (lo guardado con «.exe» en Mac)
        done.append(o.key)
    return done


def set_switch(settings, key: str, on: bool) -> None:
    o = BY_KEY[key]
    settings.setValue(o.key, bool(on))
    _set_env(o, on=bool(on))


def no_cerrar_names(text: str, windows: bool = None) -> str:
    """«Spotify; WhatsApp» → «Spotify.exe,WhatsApp.exe» en Windows y «Spotify,WhatsApp» en el Mac (21-dic-2026: antes
    siempre con «.exe», y el Mac, que los llama sin él, los cerraba igual). Sin repetidos."""
    import sys
    win = sys.platform == "win32" if windows is None else windows
    out: list[str] = []
    for n in str(text or "").replace(";", ",").split(","):
        n = n.strip()
        if n.lower().endswith(".exe"):
            n = n[:-4].strip()
        if n:
            n = n + ".exe" if win else n
            if n.lower() not in (x.lower() for x in out):
                out.append(n)
    return ",".join(out)


def set_value(settings, key: str, text: str) -> None:
    o = BY_KEY[key]
    if o.key == "op_no_cerrar":
        text = no_cerrar_names(text)
    settings.setValue(o.key, text)
    _set_env(o, text=text)


def reset(settings) -> None:
    """Todas como vienen de fábrica (encendidas menos lo que está por medir, Automático, sin excepciones)."""
    for o in OPCIONES:
        settings.remove(o.key)
        _set_env(o, on=o.default) if o.kind == "switch" else _set_env(o, text="")
