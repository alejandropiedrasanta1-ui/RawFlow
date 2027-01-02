"""¿Qué día fue el evento? (31-dic-2026) El nombre salía con la fecha de HOY, y casi siempre se copia días después: de 16 eventos
seguidos, 15 llevaban otra, puesta a mano en el calendario; con «Empezar sola» no da tiempo (un «11 dic» se canceló a los 5 s para
volver a empezar como «6 dic»).

El día sale de las FOTOS: el que más tiene. Medido en 74 eventos ya entregados: con el reloj de la cámara en hora acierta siempre
(45 de 45). Pero tres cámaras lo llevan mal —una Sony A7 III, 2,903 días atrasada, igual en 20 eventos de todo un año—, así que:
  · una fecha imposible (futura, o de hace más de PLAZO días) no se cree;
  · lo que va mal cada reloj se aprende la primera vez que eliges tú el día (o que otra cámara del mismo evento sí va en hora), y desde
    entonces esa cámara también da el suyo;
  · sin nada de eso, la de hoy, como siempre.

Solo mira y propone el nombre: ni el orden de las fotos ni la separación de eventos cambian."""
from __future__ import annotations

import collections
import datetime as dt
import json

PLAZO = 90               # días: un evento se copia como mucho tres meses después. El reloj mal puesto que menos se aparta, 179
DIA = 86400.0
TARDE = 18 * 3600.0      # con un solo evento visto no se sabe la hora de verdad: se supone la foto de en medio a las 6 de la tarde
MINIMO = 5               # con menos fotos de una cámara no se aprende nada (una prueba, el día antes)


def _dia(t: float) -> dt.date | None:
    try:
        return dt.date.fromtimestamp(t)
    except (OverflowError, OSError, ValueError):
        return None


def dia_de(ts) -> dt.date | None:
    """El día con más fotos (a igualdad, el primero)."""
    c = collections.Counter(d for d in map(_dia, ts) if d is not None)
    return min(c, key=lambda d: (-c[d], d)) if c else None


def _vale(d: dt.date | None, hoy: dt.date) -> bool:
    return d is not None and 0 <= (hoy - d).days <= PLAZO


def _desfase(reloj) -> float | None:
    """Los segundos que hay que sumarle a ese reloj (dentro de lo que cuadra con todo lo visto)."""
    try:
        lo, hi, mejor = (float(x) for x in reloj)
    except (TypeError, ValueError):
        return None
    return min(max(mejor, lo), hi)


def del_evento(tomas, relojes: dict | None = None, hoy: dt.date | None = None) -> dt.date | None:
    """El día del evento, o None si las fotos no lo dicen. `tomas`: [(cámara, hora de la toma)]; `relojes`: lo aprendido."""
    hoy = hoy or dt.date.today()
    por = collections.defaultdict(list)
    for cam, t in tomas:
        por[cam].append(t)
    votos: collections.Counter = collections.Counter()
    for cam, ts in por.items():
        s = _desfase((relojes or {}).get(cam))
        d = dia_de([t + s for t in ts]) if s is not None else None
        if not _vale(d, hoy):              # (nada aprendido, o ya puso el reloj en hora)
            d = dia_de(ts)
        if _vale(d, hoy):
            votos[d] += len(ts)
    return min(votos, key=lambda d: (-votos[d], d)) if votos else None


def de_carpeta(ev, hoy: dt.date | None = None) -> dt.date | None:
    """El día de un evento que ya está en su carpeta, por sus RAW y sus DNG. (31-dic-2026, prueba real) Para la presentación: sin fecha en el nombre
    del evento, CineSlide ponía en la intro la de HOY."""
    import os
    from pathlib import Path
    from rawflow import core
    fs = []
    for p in sorted(core.raw_dir(Path(ev)).rglob("*")):
        if p.suffix.lower() in core.RAW_EXTENSIONS and not p.name.startswith("."):
            try:
                st = p.stat()
            except OSError:
                continue
            fs.append(core.RawFile(os.fspath(p), st.st_size, st.st_mtime, ""))
    fs = fs[::max(1, len(fs) // 300)]
    return del_evento([(core.camera(f), core.shot_time(f)) for f in fs], lee(core.user_settings().value("relojes_camaras", "")), hoy)


def aprende(tomas, dia: dt.date, relojes: dict | None = None, hoy: dt.date | None = None) -> dict:
    """Se sabe qué día fue: lo que va mal el reloj de cada cámara, {cámara: [mínimo, máximo, mejor]} en segundos. Cada evento estrecha
    lo que se sabe; si ya no cuadra (se quedó sin pila, se tocó el reloj), empieza de cero. El que va en hora sale de la lista.
    Solo de un reloj que marca un día imposible: si el suyo es creíble y elegiste otro, el que manda en ese evento eres tú, pero la
    cámara no va mal."""
    out, hoy = dict(relojes or {}), hoy or dt.date.today()
    por = collections.defaultdict(list)
    for cam, t in tomas:
        por[cam].append(t)
    base = dt.datetime(dia.year, dia.month, dia.day).timestamp()
    for cam, ts in por.items():
        if not cam or len(ts) < MINIMO:
            continue
        suyo = dia_de(ts)
        if suyo == dia or _vale(suyo, hoy):
            out.pop(cam, None)
            continue
        medio = sorted(ts)[len(ts) // 2]
        lo, hi, mejor = base - medio, base + DIA - 1 - medio, base + TARDE - medio
        try:
            a, b, _m = (float(x) for x in out.get(cam) or ())
            if max(a, lo) <= min(b, hi):
                lo, hi = max(a, lo), min(b, hi)
        except (TypeError, ValueError):
            pass
        out[cam] = [round(lo), round(hi), round(min(max(mejor, lo), hi))]
    return out


def de_texto(texto: str) -> dt.date | None:
    """El día que dice «19 dic 2026» (como lo escribe core.date_name; «19 dic. 2026» o «19 diciembre 2026», también)."""
    from rawflow import core
    try:
        d, mes, a = texto.strip().lower().split()[:3]
        return dt.date(int(a), core.MESES.index(mes[:3]) + 1, int(d))
    except (ValueError, IndexError):
        return None


def lee(texto) -> dict:
    """Lo guardado en los ajustes (un texto JSON). Algo roto: nada aprendido."""
    try:
        d = json.loads(texto or "{}")
        return {str(k): v for k, v in d.items() if _desfase(v) is not None}
    except (TypeError, ValueError, AttributeError):
        return {}


def escribe(relojes: dict) -> str:
    return json.dumps(relojes, ensure_ascii=False, separators=(",", ":"))
