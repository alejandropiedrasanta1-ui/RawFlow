"""Las fotos finales, con el nombre de su parte del evento: «Maquillaje 001.jpg», «Iglesia 001.jpg», «Recepción 001.jpg» (23-dic-2026,
el usuario: «renombra las fotos finales por 3 categorías: maquillaje, iglesia, recepción», «Sí, siempre» y «Sí, también en XV»).

Dónde acaba cada parte lo dicen dos cosas a la vez: lo que la IA local ve en cada foto (CLIP, `modelos/lugar_clip.json`) y los huecos sin
fotos (el viaje a la iglesia y al salón). Se busca el par de cortes que mejor explica TODO el evento, siempre en ese orden
(`cortar`); cortar donde no hay un hueco cuesta. Lo de antes (el maquillaje y los retratos con el vestido) es «Maquillaje»; si solo hubo
una sesión de fotos en otro sitio, «Sesión». Si la ceremonia no fue en una iglesia (jardín, playa, civil), «Ceremonia». Si algo no está
claro no se nombra, y si no lo está nada, las fotos se quedan numeradas: mejor un número que un nombre equivocado.

Aprendido el 23-dic-2026 con 84 eventos editados del archivo del usuario (75 bodas y 9 XV, 72 fotos de cada uno, anotadas mirándolas).
Examinando cada uno con unos pesos que no lo habían visto, fotos en la parte equivocada: bodas 2.3 % (7 de 75 se quedan numeradas), XV 0.8 %
(2 de 9). Con iglesia casi siempre salen exactas; lo que falla son ceremonias de jardín o en el salón. La boda entera del 12-dic (785 finales),
que no se usó para aprender, sale igual que mirándola. Con dos cámaras a distinta hora, cada una se parte por su lado (`grupos`).

Es lo último del evento: hasta ahí todo trabaja con «1.jpg … N.jpg» (Retouch4me, Luminar, JPEGmini, CineSlide y los DNG «<evento> -N.dng»).
Qué número era cada una queda en `Original` (MARCA, para RawFlow; LISTA, para abrirla con Excel): así se sabe siempre cuál es su DNG.
Una foto que se añade después (una mala recuperada, la memoria de otra cámara) sigue la cuenta de su parte (`como_las_vecinas`), y las ya
entregadas no cambian de nombre. Si se corta antes de nombrarlas, queda apuntado (`apunta`) y «Seguir» lo acaba."""
from __future__ import annotations

import csv
import json
import math
import os
import re
import unicodedata
from pathlib import Path
from collections.abc import Callable, Sequence

from rawflow.core import NAMES_LIST as LISTA, NAMES_MARK as MARCA, NAMING_MARK, renamed_finals as nombradas

CLASES = "MICSR"                              # casa u hotel · iglesia · ceremonia fuera de una iglesia · sesión de fotos · recepción
NOMBRES = {"M": "Maquillaje", "S": "Sesión", "I": "Iglesia", "C": "Ceremonia", "R": "Recepción"}
TODAS = tuple(NOMBRES.values())
COSTE, HUECO = 60.0, 240.0                    # lo que cuesta un corte sin hueco; con un hueco de 4 min, la mitad; con uno de 1 h, nada
SESION, SUELO = 0.6, 0.02                     # una sesión de fotos puede ser de cualquier parte…
ANTES = 0.9                                   # …pero más de lo de antes (los retratos con el vestido, tras el maquillaje: en los XV, siempre)
VE_M, VE_S = 0.5, 0.4                         # lo de antes es «Maquillaje» si se ve maquillaje en unas cuantas; si solo hay sesión, «Sesión»
SEGURO = {"M": 0.42, "I": 0.45, "C": 0.45}    # media mínima de lo que ve la IA en una parte (sin contar lo que ve como sesión)
FIESTA = 0.35                                 # …y de la recepción, en las fotos de una ceremonia que se le suman
DUDA_MS, DUDA_IC = 0.6, 0.7                   # …o, si duda entre dos que son lo mismo (maquillaje y sesión; iglesia y jardín), de las dos juntas
CLARA = 0.6                                   # una foto que la IA ve clara de una parte: si más de la mitad acaba en otra, no se nombra
JUNTAS = 8.0                                  # dos cámaras van juntas si así el evento se explica casi igual de bien (con 30, una segunda
#                                               cámara con pocas fotos y la hora corrida caía entera en la parte equivocada)
SOLA = 0.5                                    # un evento de una sola parte se nombra si está así de claro
MINIMO = 40                                   # con menos fotos no se parte
_NOMBRE = re.compile(r"(\D+?) (\d{3,})\.jpe?g", re.I)


def _raw(ev: Path) -> Path:
    from rawflow import core
    return core.raw_dir(Path(ev))


def parte_de(p) -> str:
    """«Iglesia» para «Iglesia 012.jpg»; «» si no lleva el nombre de una parte."""
    m = _NOMBRE.fullmatch(unicodedata.normalize("NFC", Path(p).name))      # (en el Mac la «ó» puede venir en dos piezas)
    return m[1] if m and m[1] in TODAS else ""


def final_de(ev, final, n: int) -> Path | None:
    """La foto final número `n` de un evento, se llame «7.jpg» o «Maquillaje 007.jpg»; None si ya no está."""
    p = Path(final) / f"{n}.jpg"
    if p.is_file():
        return p
    return next((q for k, v in nombradas(ev).items() if v == n and (q := Path(final) / k).is_file()), None)


def _escribe(p: Path, texto: str, codigo: str = "utf-8") -> None:
    tmp = p.with_name(p.name + ".tmp")
    try:
        with open(tmp, "w", encoding=codigo, newline="") as fh:
            fh.write(texto)
            fh.flush()
            os.fsync(fh.fileno())
        if p.exists() and os.name == "nt":                   # (oculta: Windows no deja sustituirla con el atributo puesto)
            import ctypes
            ctypes.windll.kernel32.SetFileAttributesW(str(p), 0x80)
        os.replace(tmp, p)
    except OSError:                                          # (la lista, abierta en Excel)
        tmp.unlink(missing_ok=True)
        raise


def _marca(ev, d: dict[str, int]) -> None:
    p = _raw(ev) / MARCA
    _escribe(p, json.dumps(d, ensure_ascii=False, indent=0))
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetFileAttributesW(str(p), 0x2)


def _numeros(final: Path) -> dict[int, Path]:
    from rawflow import core
    return {n: q for q in Path(final).iterdir() if (n := core.final_number(q)) is not None} if Path(final).is_dir() else {}


def pendiente(ev, quita: bool = False) -> int | None:
    """Si el evento se cerró y no llegó a nombrar sus finales, cuántas había entregado antes de ese pase; None si no falta nada."""
    p = _raw(ev) / NAMING_MARK
    try:
        n = int(p.read_text(encoding="utf-8") or 0) if p.is_file() else None
        if quita and p.is_file():
            p.unlink()
        return n
    except (OSError, ValueError):
        return None


def apunta(ev, antes: int) -> None:
    """Falta nombrar las finales de este evento (`antes`: las que ya había entregado; si un pase anterior se cortó sin nombrar las suyas,
    desde aquellas). Se quita al acabar: ver `pendiente`."""
    try:
        if toca(Path(ev).name):
            ya = pendiente(ev)
            _escribe(_raw(ev) / NAMING_MARK, str(int(antes if ya is None else min(antes, ya))))
    except OSError:
        pass


def completar(ev, final, lista_vieja: bool = False) -> int:
    """Se cortó (la luz, un visor con la foto abierta) a mitad de cambiar los nombres: los que faltan, y la lista si no está al día. Devuelve
    cuántos nombres puso."""
    from rawflow import core
    hay, k = _numeros(final), 0
    for nombre, n in nombradas(ev).items() if hay else ():
        if n in hay and not (Path(final) / nombre).exists():
            try:
                core._rename_retry(hay[n], Path(final) / nombre)
                k += 1
            except OSError:
                pass
    q, m = _raw(ev) / LISTA, _raw(ev) / MARCA                # (más vieja que la marca: estaba abierta en Excel cuando tocaba ponerla al día)
    if nombradas(ev) and (k or lista_vieja or not q.is_file() or m.is_file() and q.stat().st_mtime < m.stat().st_mtime):
        lista(ev, final)
    return k


def nombrar(ev, final, partes: dict[int, str]) -> tuple[dict[str, int], int]:
    """«N.jpg» → «<parte> 001.jpg»… para las de `partes` ({número: parte}), en el orden de su número y detrás de las que ya haya en esa parte
    (también si alguna la quitaste: su número no se repite). Primero se apunta qué nombre le toca a cada una: si se corta, `completar` acaba.
    Devuelve ({parte: cuántas}, cuántas no se dejaron)."""
    from rawflow import core
    ev, final = Path(ev), Path(final)
    ya, hay, usado, plan, cuenta, mal = nombradas(ev), _numeros(final), {}, [], {}, 0
    for nombre in list(ya) + [q.name for q in final.iterdir()]:
        m = _NOMBRE.fullmatch(unicodedata.normalize("NFC", nombre))
        if m:
            usado[m[1]] = max(usado.get(m[1], 0), int(m[2]))
    for n in sorted(partes):
        if n in hay:
            k = usado[partes[n]] = usado.get(partes[n], 0) + 1
            plan.append((hay[n], f"{partes[n]} {k:03d}{hay[n].suffix.lower()}", n))
    if not plan:
        return {}, 0
    _marca(ev, {**ya, **{nuevo: n for _q, nuevo, n in plan}})
    for q, nuevo, _n in plan:
        try:
            if (final / nuevo).exists():
                raise FileExistsError(nuevo)
            core._rename_retry(q, final / nuevo)
            cuenta[nuevo.rsplit(" ", 1)[0]] = cuenta.get(nuevo.rsplit(" ", 1)[0], 0) + 1
        except OSError:                                      # abierta en otro programa: se queda con su número hasta la próxima
            mal += 1
    lista(ev, final)
    return cuenta, mal


def lista(ev, final) -> None:
    """Para el usuario: qué número (y qué DNG) era cada foto final. Con «;» y BOM: Excel en español la abre en columnas."""
    import datetime as dt
    import io
    from rawflow import core, seleccion_win as sw
    ev, final, d = Path(ev), Path(final), nombradas(ev)
    dng = _dngs(ev)
    s = io.StringIO()
    w = csv.writer(s, delimiter=";", lineterminator="\r\n")
    w.writerow(["foto final", "número de antes", "su DNG", "RAW", "hora de la cámara"])
    for nombre, n in sorted(d.items(), key=lambda x: x[1]):
        q = dng.get(n)
        t = sw.shot_time(final / nombre) if (final / nombre).is_file() else sw.shot_time(q) if q else None
        w.writerow([nombre, n, q.name if q else "", core.raw_name_in(q) if q else "",
                    dt.datetime.fromtimestamp(t).strftime("%H:%M:%S") if t else ""])
    try:
        _escribe(_raw(ev) / LISTA, s.getvalue(), "utf-8-sig")
    except OSError:                                          # (abierta en Excel: se queda la de antes)
        pass


def en_orden(final) -> list[Path]:
    """Las finales de una carpeta en el orden de la toma si alguna lleva el nombre de su parte ([] si no). CineSlide las ordena por nombre, y
    «Iglesia» saldría en el video antes que «Maquillaje»."""
    from rawflow import seleccion_win as sw
    fs = [q for q in Path(final).iterdir() if q.suffix.lower() in (".jpg", ".jpeg") and not q.name.startswith(".")]
    if not any(parte_de(q) for q in fs):
        return []
    lugar = {k: i for i, k in enumerate(TODAS)}
    clave = lambda q: (lugar.get(parte_de(q), len(lugar)), [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", q.name.lower())])   # noqa: E731
    horas = {q: sw.shot_time(q) for q in fs}
    if all(horas.values()):
        return sorted(fs, key=lambda q: (horas[q], clave(q)))
    return sorted(fs, key=clave)


# ------------------------------------------------------------------------------------------------ dónde acaba cada parte
def _encaja(fila: Sequence[float], k: str) -> float:
    """Lo bien que encaja una foto (lo que ve la IA en ella) en la parte `k`."""
    return math.log(SUELO + (ANTES if k == "M" else SESION) * fila[3] + max(0.0, fila[CLASES.index(k)]))


def cortar(p: Sequence[Sequence[float]], horas: Sequence[float], sin: str = "") -> tuple[str, int, int, float]:
    """(I o C, a, b, nota): [0, a) lo de antes · [a, b) iglesia o ceremonia · [b, n) recepción. Cada parte puede quedar vacía; las de `sin`, seguro.
    `p`: lo que ve la IA en cada foto (CLASES), en orden de hora. Prueba todos los pares de cortes (de una pasada)."""
    n = len(p)
    ac = {k: [0.0] for k in "MICR"}                          # sumas acumuladas de lo bien que encaja cada foto en cada parte
    for fila in p:
        for k in ac:
            ac[k].append(ac[k][-1] + _encaja(fila, k))
    pena = [0.0 if i in (0, n) else COSTE / (1 + max(0.0, horas[i] - horas[i - 1]) / HUECO) for i in range(n + 1)]
    mejor = ("I", 0, 0, -math.inf)
    for medio in "IC":
        m, pre, ia = ac[medio], -math.inf, 0
        for b in range(n + 1):
            v = ac["M"][b] - m[b] - pena[b]
            if v > pre and ("M" not in sin or b == 0):
                pre, ia = v, b
            if medio in sin and "M" not in sin:              # sin parte de en medio: de casa a la recepción
                nota, a = ac["M"][b] + ac["R"][n] - ac["R"][b] - pena[b], b
            elif medio in sin:
                nota, a = (ac["R"][n], 0) if b == 0 else (-math.inf, 0)
            else:
                nota, a = pre + m[b] + ac["R"][n] - ac["R"][b] - (pena[b] if ia != b else 0.0), ia
            if nota > mejor[3]:
                mejor = (medio, a, b, nota)
    return mejor


def _letras(p, horas, seguras: str = "") -> tuple[list[str], float]:
    """La parte de cada foto (en orden de hora), quitando la que la IA no ve clara; y la nota de esos cortes. `seguras`: las que ya se saben
    de este evento (las vio la otra cámara): esas no se quitan."""
    n, sin, sobra = len(p), "", range(0)
    while True:
        medio, a, b, nota = cortar(p, horas, sin)
        out = ["M"] * a + [medio] * (b - a) + ["R"] * (n - b)
        if medio == "C" and b == n and a < b and "C" not in sin + seguras:      # (una ceremonia fuera de una iglesia solo se separa si después se ve
            sin, sobra = sin + "C", range(a, b)              # la recepción: una fiesta de día en el jardín salía toda «Ceremonia», con pastel)
            continue
        for k in "MIC":
            ix = [i for i, x in enumerate(out) if x == k]
            if not ix:
                continue
            if k == "M" and sum(p[i][0] >= VE_M for i in ix) < max(3, 0.04 * a):      # (no se ve maquillaje: ¿una sesión, en otro sitio?)
                if sum(p[i][3] for i in ix) >= VE_S * a:
                    out[:a] = ["S"] * a
                    continue
            else:                                            # (dudar entre iglesia y jardín, o entre maquillaje y sesión, no es no verla: salía
                resto = sum(1 - p[i][3] for i in ix)         # todo «Recepción», desde el maquillaje)
                se_ve = k == "M" or sum(p[i][1] + p[i][2] >= VE_M for i in ix) >= 0.2 * len(ix)      # (una sesión en un jardín, no)
                if se_ve and (sum(p[i][CLASES.index(k)] for i in ix) >= SEGURO[k] * resto
                              or k == "M" and sum(p[i][0] + p[i][3] for i in ix) >= DUDA_MS * a
                              or k in "IC" and sum(p[i][1] + p[i][2] for i in ix) >= DUDA_IC * resto):
                    continue
            if k in seguras:
                continue
            sin += k                                         # (la que falla sale, y se vuelve a cortar con las demás)
            break
        else:
            sobra = [i for i in sobra if out[i] == "R"]      # (…y si lo que se quitó no parece una recepción —una boda civil sin fotos de
            if sobra and not seguras and sum(p[i][4] for i in sobra) < FIESTA * sum(1 - p[i][3] for i in sobra):      # la fiesta—, no se nombra)
                return [""] * n, nota
            return out, nota


def grupos(fotos: Sequence[tuple[int, float, str, Sequence[float]]]) -> list[list[tuple[int, float, str, Sequence[float]]]]:
    """Las fotos (número, hora, cámara, lo que ve la IA) por reloj: dos cámaras con la misma hora van juntas; con la hora distinta, cada una
    aparte (una boda del archivo: el baile de una caía en el maquillaje de la otra). Van juntas si así el evento se explica igual de bien."""
    por: dict[str, list] = {}
    for f in fotos:
        por.setdefault(f[2], []).append(f)
    nota = lambda g: cortar([f[3] for f in g], [f[1] for f in g])[3]      # noqa: E731
    out: list[list] = []
    for g in sorted(por.values(), key=len, reverse=True):
        g = sorted(g, key=lambda f: f[1])
        for i, otro in enumerate(out):
            juntas = sorted(otro + g, key=lambda f: f[1])
            if nota(juntas) >= nota(otro) + nota(g) - JUNTAS:
                out[i] = juntas
                break
        else:
            out.append(g)
    return out


def repartir(fotos: Sequence[tuple[int, float, str, Sequence[float]]], seguras: str = "") -> tuple[dict[int, str], str]:
    """({número: «Maquillaje» | «Sesión» | «Iglesia» | «Ceremonia» | «Recepción»}, «») o ({}, por qué no). Las `fotos`, como en `grupos`;
    `seguras`, como en `_letras`."""
    if len(fotos) < MINIMO:
        return {}, f"son pocas ({len(fotos)})"
    de: dict[int, str] = {}
    for g in sorted(grupos(fotos), key=len, reverse=True):
        letras = _letras([f[3] for f in g], [f[1] for f in g], seguras)[0]
        de.update((f[0], k) for f, k in zip(g, letras))
        if not seguras:                                      # (la cámara que hizo más dice qué partes hubo: la segunda, con el reloj a un año
            seguras = "".join(set(letras)) + ("IC" if {"I", "C"} & set(letras) else "")      # y solo un rato del maquillaje, iba a «Recepción»)
    if "" in de.values():
        return {}, "la IA no distingue las partes de este evento"
    ve = {f[0]: f[3] for f in fotos}
    medios = {k: sum(x == k for x in de.values()) for k in "IC"}
    if medios["I"] and medios["C"]:                          # (cada cámara dijo una cosa: la de la que hizo más)
        gana = "I" if medios["I"] >= medios["C"] else "C"
        de = {n: gana if k in "IC" else k for n, k in de.items()}
    for k in "MI":                                           # (la iglesia entera como «Recepción», o el maquillaje como «Iglesia»: absurdo)
        claras = [n for n in de if ve[n][CLASES.index(k)] >= CLARA]
        if len(claras) >= max(5, len(de) // 20) and sum(de[n] not in ("IC" if k == "I" else k) for n in claras) > len(claras) / 2:
            return {}, "la IA no distingue las partes de este evento"
    if len(set(de.values())) == 1:
        k = next(iter(de.values()))
        if sum(ve[n][CLASES.index(k)] for n in de) / len(de) < SOLA:
            return {}, "la IA no distingue las partes de este evento"
    return {n: NOMBRES[k] for n, k in de.items()}, ""


def como_las_vecinas(nuevas: dict[int, tuple[float, str]], ya: dict[str, tuple[float, str]],
                     ve: dict[int, Sequence[float]] | None = None) -> dict[int, str]:
    """Segundo pase: cada foto nueva ({número: (hora, cámara)}), a la parte de la ya entregada más cercana en la hora ({nombre: (hora,
    cámara)}): de su misma cámara, si hay. Las de otra pueden no llevar la misma hora (la memoria de la segunda cámara, con el reloj a un año:
    iban todas a «Recepción»): si lo que ve la IA en ellas (`ve`) no cuadra con esas vecinas, se parten por su cuenta; si no se puede, o están
    a más de una hora y no se sabe qué se ve, no se nombran."""
    out: dict[int, str] = {}
    letra, hay = {v: k for k, v in NOMBRES.items()}, {parte_de(nombre) for nombre in ya}
    for cam in sorted({c for _h, c in nuevas.values()}):
        g = sorted((h, n) for n, (h, c) in nuevas.items() if c == cam)
        suyas = [(h, parte_de(nombre)) for nombre, (h, c) in ya.items() if c == cam]
        con = suyas or [(h, parte_de(nombre)) for nombre, (h, _c) in ya.items()]
        if not con:
            continue
        cerca = {n: min((abs(x - h), k) for x, k in con) for h, n in g}
        de = {n: k for n, (_d, k) in cerca.items()}
        p = [(ve or {}).get(n) for _h, n in g]
        if not suyas and all(p):
            nota = sum(_encaja(q, letra[de[n]].replace("S", "M")) for q, (_h, n) in zip(p, g))
            if nota < cortar(p, [h for h, _n in g])[3] - JUNTAS:
                partes = "".join(letra[k] for k in hay if k in letra)
                de = repartir([(n, h, cam, q) for q, (h, n) in zip(p, g)], partes + ("IC" if {"I", "C"} & set(partes) else ""))[0]
                for a, b in (("Iglesia", "Ceremonia"), ("Ceremonia", "Iglesia")):      # (la misma ceremonia, con el nombre que ya tiene)
                    if b in hay and a not in hay:
                        de = {n: b if k == a else k for n, k in de.items()}
        elif not suyas:
            de = {n: k for n, (d, k) in cerca.items() if d <= 3600}
        out.update(de)
    return out


def _entregadas(ev: Path, final: Path, dng: dict[int, Path]) -> dict[str, tuple[float, str]]:
    """{nombre: (hora, cámara)} de las finales ya nombradas, estén o no en la carpeta (las separaste en subcarpetas, te llevaste las de la
    iglesia…): la hora la dice su DNG «-N». Y las que nombraste a mano, sin lista."""
    from rawflow import seleccion_win as sw
    out = {}
    for nombre, n in nombradas(ev).items():
        for q in (dng.get(n), final / nombre):
            h, cam = sw.shot_info(q) if q is not None and Path(q).is_file() else (None, "")
            if h is not None and parte_de(nombre):
                out[nombre] = (h, cam)
                break
    for q in final.rglob("*.jp*g"):
        if parte_de(q) and q.name not in out:
            h, cam = sw.shot_info(q)
            if h is not None:
                out[q.name] = (h, cam)
    return out


def _dngs(ev: Path) -> dict[int, Path]:
    from rawflow import core
    return {int(m[1]): q for q in core.named_dngs(ev) if (m := re.search(r" -(\d+)$", q.stem))}


# ------------------------------------------------------------------------------------------------------------- todo
def toca(evento: str) -> bool:
    """¿A este evento se le nombran las finales por partes? (⚙ General; de fábrica, a las bodas y los XV: «Sí, también en XV»)."""
    v = os.environ.get("RAWFLOW_PARTES", "")                 # («xv», lo de antes: igual que de fábrica)
    if v == "0":
        return False
    from rawflow.etiquetas import evento_tag
    tipo = evento_tag(evento)
    return tipo == "Boda" or (v != "bodas" and tipo is not None)


def al_terminar(ev, final, lugar: dict[str, Sequence[float]], antes: int = 0,
                log: Callable[[str], None] = lambda m: None) -> dict[str, int]:
    """Lo último del evento: nombra las finales que aún van por número. `lugar`: {nombre de la foto: lo que ve la IA} (etiquetas.tag_folder).
    `antes`: cuántas había entregado ya al empezar este pase. Devuelve {parte: cuántas}; {} si se quedan numeradas (y dice por qué)."""
    from rawflow import core, seleccion_win as sw
    ev, final = Path(ev), Path(final)
    completar(ev, final)
    todas = _numeros(final)
    hay = {n: q for n, q in todas.items() if n > antes}      # (las ya entregadas no cambian de nombre)
    dng = _dngs(ev) if hay else {}
    con_nombre = _entregadas(ev, final, dng) if antes and hay else {}
    if len(con_nombre) <= len(todas) - len(hay):             # (se entregó numerado y tú nombraste a mano unas pocas: sigue numerado)
        con_nombre = {}
    # (si las demás ya llevan nombre, la nueva también, aunque hayas cambiado el de la carpeta del evento)
    if not hay or not (toca(ev.name) or con_nombre and os.environ.get("RAWFLOW_PARTES", "") != "0"):
        return {}
    info = {n: sw.shot_info(q) for n, q in hay.items()}
    if con_nombre:                                           # un segundo pase: las nuevas, con las de su momento
        de_dng = {n: sw.shot_info(dng[n]) if n in dng else (None, "") for n in info}      # (la misma fuente que las entregadas)
        partes = como_las_vecinas({n: x for n in info if (x := de_dng[n] if de_dng[n][0] is not None else info[n])[0] is not None}, con_nombre,
                                  {n: lugar.get(q.name) for n, q in hay.items()})
        por_que = "" if partes else "su hora no cuadra con las que ya estaban"
    elif antes:                                              # (ya se entregó numerado: así sigue)
        return {}
    elif len(hay) < MINIMO:
        partes, por_que = {}, f"son pocas ({len(hay)})"
    else:
        fotos = [(n, h, c, lugar[hay[n].name]) for n, (h, c) in sorted(info.items()) if h is not None and lugar.get(hay[n].name)]
        partes, por_que = repartir(fotos) if len(fotos) >= 0.8 * len(hay) else ({}, "la IA local no miró las fotos" if not lugar
                                                                                 else "a muchas fotos les falta la hora")
        ellas = dict(partes)
        for n in set(hay) - set(ellas) if ellas else ():     # (las que la IA no pudo ver, con la más cercana en la hora; sin hora, en el número)
            h = info[n][0]
            partes[n] = ellas[min(ellas, key=lambda x: (abs(info[x][0] - h) if h is not None else 0, abs(x - n)))]
    if not partes:
        log(f"    Las fotos finales {'nuevas ' if con_nombre else ''}se quedan numeradas: {por_que}.")
        return {}
    cuenta, mal = nombrar(ev, final, partes)
    if cuenta:
        log("    Fotos finales por partes: " + " · ".join(f"{k} {cuenta[k]:,}" for k in TODAS if cuenta.get(k))
            + f" (qué número era cada una, en «{_raw(ev).name}\\{LISTA}»)")
    if mal:
        log(core.segun(mal, "    ⚠ {n} foto[s] final[es] [estaba|estaban] abierta[s] en otro programa y [sigue|siguen] con su número."))
    return cuenta
