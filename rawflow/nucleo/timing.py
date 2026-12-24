"""Tiempos de cada paso, con datos REALES medidos en este Mac.

Cada vez que un paso termina se guarda en «tiempos.csv» (fecha, fase, fotos, bytes, segundos).
Para estimar, cada fase se ajusta a   tiempo = parte fija + segundos por foto × fotos
con una recta robusta (Theil-Sen ponderado, _robust_line) sobre sus últimas mediciones; en un evento de verdad
(> 30 fotos) el ritmo por foto es el de los ÚLTIMOS eventos de verdad, pesando más los recientes (rate). Sin datos
todavía, usa las mediciones de las pruebas de RawFlow.

Fases:  move (por bytes) · dxo · imagen (nube) · bridge · ret (Retouch4me) · pres (CineSlide)
"""
from __future__ import annotations

import csv
import time
from pathlib import Path

HIST = Path.home() / "Library/Application Support/RawFlow/tiempos.csv"

# Medido en las pruebas (MacBook Air M5, 2 fotos Sony ARW de 24 MP / 50 MB) — punto de partida.
SEED: dict[str, tuple[float, float]] = {        # fase: (segundos fijos, segundos por foto)
    "dxo": (6.0, 11.5),
    "imagen": (200.0, 2.0),                      # crear proyecto + subir + editar en la nube + descargar
    "bridge": (22.0, 3.0),                       # abrir Bridge + exportar JPEG calidad 12
    "ret": (3.0, 58.0),                          # Retouch4me por motor directo (CINEMA: Stray Hairs ~45 s)
    "lum": (60.0, 1.5),                          # Luminar Neo: abrir + catálogo + preajuste + exportar (se aprende)
    "pres": (7.0, 2.5),                          # CineSlide tema 4
    "sel": (2.0, 0.08),                          # Selección IA (vista previa del RAW con Vision); se aprende
    "mini": (8.0, 0.55),                         # JPEGmini Pro 5 (4-dic-2026, Windows: 343 → 2:57 · 10 → 9-16 s)
    # (9-dic-2026) partes de Imagen medidas en SU registro (26-nov → 9-dic, 11 proyectos): de «subida acabada» a
    # «lista para revisar» (211 → 2:07 · 343 → 2:07 · 838 → 4:12) y de «empieza a bajar» a «bajado» (211 → 19 s ·
    # 585 → 59 s · 838 → 1:52). Antes la nube se suponía a 6 s/foto (233 fotos → 23 min; fueron ~2 min).
    "nube": (95.0, 0.18),
    "descarga": (2.0, 0.1),
}
import sys as _sys
if _sys.platform == "win32":                    # (4.24) Windows tenía las del Mac: 612 fotos salían ≈14 h 30 y eran ≈5 h.
    # 30-nov-2026: punto de partida = lo medido en eventos ENTEROS de este PC (i5-12400 + RTX 5070 Ti, NEF; 5 eventos
    # de 5 a 838 fotos en tiempos.csv), no en pruebas de 8 fotos: DxO salía a 4 s/foto y en un evento va a 2,3-2,7;
    # Retouch4me tarda ≈4,5 min en cargar sus modelos (5 fotos: 6 min) y de eso se decían 20 s.
    SEED.update({
        "dxo": (15.0, 2.7),                     # 585 fotos 22:52 · 838 fotos 38:10
        "imagen": (140.0, 1.25),                # subir + editar en la nube + descargar: 211 → 5:51 · 838 → 20:43
        "bridge": (25.0, 2.3),                  # 211 JPEG 7:53 · 838 JPEG 33:12
        "ret": (270.0, 15.0),                   # 3 motores a la vez: 211 → 50:38 · 585 → 2 h 26
        "lum": (150.0, 1.9),                    # 211 → 9:26 · 559 → 20:00
        "pres": (12.0, 0.25),                   # 211 → 1:00 · 577 → 2:20
        "sel": (3.0, 0.04),                     # OpenCV, varias a la vez: 435 fotos en 19 s
    })
MOVE_BPS = 90e6                                  # lectura típica de tarjeta por USB (se aprende)
MOVE_MAX_BPS = 600e6                             # más rápido que esto no es una copia: es un cambio de carpeta en el
#                                                  mismo disco (instantáneo) y no dice nada de la tarjeta
# (20-dic-2026, MEJORAS-400 nº 101) copiar de un DISCO (otra unidad interna, una carpeta arrastrada) no va al ritmo
# de una tarjeta: «Boda - 19 dic» (697 RAW de D:) se estimó en 14:34 y tardó 31 s (1 GB/s). Se aprende aparte.
DISK_BPS = 400e6
DISK_MAX_BPS = 6e9
UPLOAD_BPS = 15e6                                 # subida a Imagen (se aprende de cada subida real)
DNG_PER_RAW = 0.6                                 # (7-dic-2026) DNG comprimido (JPEG XL): ~0,33-0,6× el RAW (antes 1,75×)
REVIEW_PAUSE = 120.0                              # «Fotos malas» se abre tras la Selección IA y sigue sola a los 2 min


_REAL_HIST = HIST


RAWFLOW_SPP = 0.1            # «Editar con RawFlow»: medir y escribir los ajustes, segundos por foto (8-dic-2026)


def _rawflow_edits() -> bool:
    """¿El paso 4 lo hace RawFlow en vez de Imagen? (el ajuste «editor», ver pipeline.editor)"""
    try:
        from rawflow.pipeline import editor
        return editor() == "rawflow"
    except Exception:  # noqa: BLE001
        return False


def record(phase: str, n: int, nbytes: int, seconds: float):
    """Guarda una medición real."""
    if seconds <= 0.5 or n <= 0:
        return
    import os
    if os.environ.get("RAWFLOW_SIN_APPS") == "1" and HIST == _REAL_HIST:
        return                                       # pruebas (programas simulados): nunca en el historial de verdad
    try:
        HIST.parent.mkdir(parents=True, exist_ok=True)
        new = not HIST.exists()
        with open(HIST, "a", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["fecha", "fase", "fotos", "bytes", "segundos", "version"])
            try:                                      # (20-dic-2026, nº 300) con qué versión de RawFlow se midió
                from rawflow import __version__ as ver
            except Exception:  # noqa: BLE001
                ver = ""
            w.writerow([time.strftime("%Y-%m-%d %H:%M"), phase, n, nbytes, round(seconds, 2), ver])
    except OSError:
        pass


def _history() -> dict[str, list[tuple[int, int, float]]]:
    out: dict[str, list[tuple[int, int, float]]] = {}
    try:
        with open(HIST, encoding="utf-8", errors="replace", newline="") as f:
            for r in csv.DictReader(f):
                try:
                    out.setdefault(r["fase"], []).append((int(r["fotos"]), int(r["bytes"]), float(r["segundos"])))
                except (KeyError, ValueError, TypeError):      # (una línea a medias, de un corte de luz)
                    pass
    except OSError:
        pass
    return out


def _median(xs) -> float:
    xs = sorted(xs)
    k = len(xs)
    return xs[k // 2] if k % 2 else (xs[k // 2 - 1] + xs[k // 2]) / 2.0


def _wmedian(pairs) -> float:
    """Mediana ponderada de [(valor, peso)]."""
    pairs = sorted(pairs)
    half, acc = sum(w for _, w in pairs) / 2.0, 0.0
    for v, w in pairs:
        acc += w
        if acc >= half:
            return v
    return pairs[-1][0]


def _robust_line(pts, low: float = 0.05) -> tuple[float, float]:
    """(fijo, por foto) de la recta que mejor explica las mediciones SIN dejarse arrastrar por una rara (Theil-Sen
    ponderado: la pendiente es la mediana de las pendientes entre cada par de eventos de distinto tamaño, y cada par
    pesa lo que se diferencian sus tamaños: comparar un evento de 5 fotos con uno de 838 dice mucho más del ritmo por
    foto que comparar dos pruebas de 5). Con mínimos cuadrados, un solo evento lento —Retouch4me con DaVinci abierto
    fue a 98 s/foto en vez de 23— movía toda la estimación; así hace falta que la mayoría de lo medido diga lo mismo."""
    slopes = [((s2 - s1) / (n2 - n1), abs(n2 - n1)) for i, (n1, s1) in enumerate(pts) for n2, s2 in pts[i + 1:]
              if n2 != n1]
    spp = max(low, _wmedian(slopes))
    fixed = max(0.0, _median([s - spp * n for n, s in pts]))
    return fixed, spp


def model(phase: str, hist=None) -> tuple[float, float, int]:
    """(segundos fijos, segundos por foto, nº de mediciones usadas)."""
    keep = 6 if phase == "ret" else 30               # Retouch4me: el Mac (sin ventilador) se calienta → lo reciente
    pts = [(n, s) for n, _, s in (hist if hist is not None else _history()).get(phase, [])][-keep:]
    fixed0, spp0 = SEED[phase]
    if not pts:
        return fixed0, spp0, 0
    # lo mínimo creíble por foto. Era 0,05 s para todo: la Selección IA va a 0,04 s/foto en este PC y lo medido se
    # quedaba en ese tope (838 fotos: «45 s» en vez de los 36 reales). Ahora, un cuarto del punto de partida de la fase.
    low = min(0.05, spp0 * 0.25)
    ns = {n for n, _ in pts}
    if len(ns) >= 2 and max(ns) >= 3 * min(ns):       # tamaños de evento bien distintos: fijo + por foto
        fixed, spp = _robust_line(pts, low)
        return fixed, spp, len(pts)
    # tamaños parecidos: se mantiene el por-foto conocido y se corrige la parte fija (o al revés si son muchas)
    n = sum(n for n, _ in pts) / len(pts)
    avg = sum(s for _, s in pts) / len(pts)
    if n >= 20:
        spp = max(low, (avg - fixed0) / n)
        return fixed0, spp, len(pts)
    fixed = avg - spp0 * n
    if fixed < 0:                                    # lo medido es MÁS rápido que el punto de partida: manda lo medido
        return 0.0, max(low, avg / max(1.0, n)), len(pts)    # (antes se quedaba el por-foto de partida, demasiado alto)
    return fixed, spp0, len(pts)


GRANDE = 30              # fotos: más que esto es un evento de verdad (no una prueba de 5-10 fotos)
RECIENTE_PESO = 0.3      # cada evento anterior pesa un 30 % menos que el siguiente (el último pesa 1; el de antes, 0,7…)
RECIENTE_N = 8           # eventos de verdad que cuentan para el ritmo reciente


def rate(phase: str, hist, big: bool) -> tuple[float, float]:
    """(segundos fijos, segundos por foto) para estimar una fase. `big`: el evento es de verdad (> GRANDE fotos).
    (20-dic-2026, el usuario: «sigue puliendo para que dé datos más precisos») Con un evento de verdad, el ritmo por
    foto es la mediana PONDERADA de los últimos RECIENTE_N eventos de verdad (lo reciente pesa más): el ritmo cambia
    con las versiones (la nube de Imagen pasó de 0,2-0,5 a 1,1-1,3 s/foto con sus herramientas de IA, 5.23; DxO de
    3,4-4,0 a ≈3,0 s/foto desde el 11-dic) y la recta de las 30 últimas mediciones tardaba semanas en enterarse.
    Medido prediciendo cada evento real de tiempos.csv con lo medido antes: el error medio de DxO, Imagen, Bridge,
    Luminar, CineSlide, JPEGmini y Selección bajó de 1,96 a 1,56 min por paso (DxO 14 % → 6 %, nube 54 % → 33 %,
    JPEGmini 16 % → 6 %) y lo que suman fuera de Retouch4me, de ±3,0 a ±1,5 min por evento; con pesos de 0,15 a 0,4 y
    de 6 a 10 eventos sale casi igual (1,54-1,67 min). Retouch4me sigue con la mediana de sus 3 últimos (11-dic-2026):
    con los 5 últimos acertaba algo mejor de media (12 % frente a 14 %) pero peor en los dos eventos más recientes, y
    es el 70 % del evento: no se cambia hasta que más eventos lo confirmen."""
    f, spp, _ = model(phase, hist)
    if not big:
        return f, spp
    big_rates = [(sec - f) / k for k, _, sec in hist.get(phase, []) if k > GRANDE]
    if phase == "ret":
        # (11-dic-2026, «datos reales más precisos») muchas fotos = horas de GPU: ritmo SOSTENIDO de los 3 últimos
        # eventos GRANDES; antes, la mediana de los 6 últimos contando pruebas de 5 fotos (una tardó 23 min con
        # DaVinci abierto) y nunca menos que el modelo: 266 fotos salían en 1 h 37 y fueron 1 h 09
        if big_rates:
            spp = _median(big_rates[-3:])
        return f, spp
    big_rates = big_rates[-RECIENTE_N:]
    if len(big_rates) >= 3:
        pesos = [(1 - RECIENTE_PESO) ** (len(big_rates) - 1 - j) for j in range(len(big_rates))]
        spp = max(spp * 0.25, _wmedian(list(zip(big_rates, pesos))))
    return f, spp


def _sel_time(n: int, hist=None, review: bool = False) -> float:
    """Selección IA: lo que tarda en mirar las fotos, MEDIDO en este equipo (fase «sel»; sin mediciones aún: Mac ≈0,08 s
    por foto, Windows ≈0,04). `review`: más la pausa de la ventana «Fotos malas» (se abre sola al acabar y sigue a los
    2 min si no la tocas; fase «revision»: lo que de verdad se esperó las últimas veces). Antes el paso decía «37 s» y
    con la pausa eran casi 3 min."""
    if n <= 0:
        return 0.0
    h = hist if hist is not None else _history()
    f, spp = rate("sel", h, n > GRANDE)
    t = f + spp * n
    if review:
        waits = [s for _, _, s in h.get("revision", [])][-6:]
        t += _median(waits) if waits else REVIEW_PAUSE
    return t


def _tanda1(n: int) -> int:
    """Fotos por tanda si un evento de n fotos sube a Imagen por tandas en este Mac (ver core.tanda_size)."""
    try:
        import sys
        from rawflow import core
        if sys.platform != "darwin" or not Path("/Applications/ImagenAI.app").exists():
            return 0
        return core.tanda_size(n)
    except Exception:  # noqa: BLE001
        return 0


SEL_STEP = 2             # el paso de la Selección IA (pipeline.STEP_SEL): los de después solo trabajan con las buenas
KEEP_LAST = 3            # eventos que cuentan para «cuántas fotos quedan tras la Selección»


def kept_history() -> list[tuple[int, int]]:
    """[(fotos, buenas)] de cada evento de verdad (> GRANDE fotos) que pasó por la Selección IA, en orden. Sale de lo ya
    anotado en tiempos.csv: tras «sel» va «revision» (cuántas se apartaron) o, si no se apartó ninguna, el paso siguiente
    con las fotos que usó."""
    rows = []
    try:
        with open(HIST, encoding="utf-8", errors="replace", newline="") as f:
            for r in csv.DictReader(f):
                try:
                    rows.append((r["fase"], int(r["fotos"])))
                except (KeyError, ValueError, TypeError):
                    pass
    except OSError:
        return []
    out = []
    for k, (ph, n) in enumerate(rows):
        if ph != "sel" or n <= GRANDE:
            continue
        for ph2, n2 in rows[k + 1:]:
            if ph2 in ("sel", "move", "move_disco", "dxo"):
                break                                  # empezó otro evento: de este no se sabe
            if ph2 == "revision" and 0 < n2 < n:
                out.append((n, n - n2))
                break
            if ph2 in ("subida", "nube", "imagen", "bridge", "ret", "lum", "pres", "mini") and GRANDE < n2 <= n:
                out.append((n, n2))
                break
    return out


def keep_ratio() -> float:
    """(22-dic-2026, «Boda - 12 dic 2026»: 1.044 fotos, 362 apartadas, y Retouch4me seguía diciendo «≈ 3 h 55 min», lo de
    las 1.044) Qué parte de las fotos queda tras la Selección IA: la mediana de los KEEP_LAST últimos eventos (en este
    PC, 79 %, 69 % y 65 %). Sin eventos medidos, 1: se cuentan todas, como antes. Medido con los 7 eventos de
    tiempos.csv que tienen lo de después: contar solo las buenas baja el error de lo que falta de un 18 % a un 11 %."""
    rows = kept_history()[-KEEP_LAST:]
    return _median([g / n for n, g in rows]) if rows else 1.0


def kept_n(n: int, keep: float = None) -> int:
    """Con cuántas de `n` fotos trabajarán los pasos de después de la Selección (eventos pequeños: todas)."""
    if n <= GRANDE:
        return n
    return max(1, min(n, int(round(n * (keep_ratio() if keep is None else keep)))))


def upload_bps(hist=None) -> float:
    # (b > 0: una subida anotada con 0 bytes daba velocidad 0 y la estimación fallaba al dividir entre ella)
    pts = [(b, s) for _, b, s in (hist if hist is not None else _history()).get("subida", []) if s > 2 and b > 0][-10:]
    return sum(b for b, _ in pts) / sum(s for _, s in pts) if pts else UPLOAD_BPS


def _move_bps(hist) -> float:
    """Velocidad REAL de copiar de la memoria a este equipo. No cuentan los «movimientos» dentro del mismo disco (una
    carpeta arrastrada: 11 GB en 8 s): mezclados con las tarjetas (≈40 MB/s) subían la media a 47 MB/s y una tarjeta
    de 45 GB salía en 16 min cuando tarda 20."""
    pts = [(b, s) for _, b, s in hist.get("move", []) if b > 200e6 and s > 0 and b / s <= MOVE_MAX_BPS][-10:]
    if not pts:
        return MOVE_BPS
    return sum(b for b, _ in pts) / sum(s for _, s in pts)


def _disk_bps(hist) -> float:
    """(nº 101) Velocidad REAL de copiar desde otro disco (no tarjeta): sus copias se anotan como «move_disco»."""
    pts = [(b, s) for _, b, s in hist.get("move_disco", []) if b > 200e6 and s > 0 and b / s <= DISK_MAX_BPS][-10:]
    if not pts:
        return DISK_BPS
    return sum(b for b, _ in pts) / sum(s for _, s in pts)


def move_seconds(to_copy: int, disk_bytes: int, n: int, hist=None) -> float:
    """(nº 101) Lo que tarda el paso 1: lo de tarjetas a su ritmo, lo de discos al suyo; nada que copiar, al momento."""
    h = hist if hist is not None else _history()
    to_copy = max(0, int(to_copy))
    if to_copy <= 0:
        return min(30.0, 2.0 + 0.01 * n)
    disk = max(0, min(int(disk_bytes or 0), to_copy))
    return max(2.0, (to_copy - disk) / _move_bps(h) + disk / _disk_bps(h))


def _versioned_rows() -> list[tuple[str, int, float, str]]:
    """[(fase, fotos, segundos, versión)] de tiempos.csv; las filas de antes (sin versión) no salen. La 6.ª columna
    se lee también en los archivos viejos, cuya cabecera solo tiene 5."""
    out = []
    try:
        with open(HIST, encoding="utf-8", errors="replace", newline="") as f:
            rd = csv.reader(f)
            next(rd, None)
            for r in rd:
                if len(r) >= 6 and r[5]:
                    try:
                        out.append((r[1], int(r[2]), float(r[4]), r[5]))
                    except ValueError:
                        continue
    except OSError:
        pass
    return out


def _vkey(v: str):
    return tuple(int(x) if x.isdigit() else 0 for x in v.split("."))


def regressions(rows=None, min_n: int = 2, limit: float = 0.15) -> list[str]:
    """(20-dic-2026, MEJORAS-400 nº 300) Pasos que van MÁS LENTOS con la versión nueva de RawFlow que con la anterior:
    mediana de segundos por foto (eventos de verdad, > GRANDE fotos) de la última versión con `min_n` eventos frente a
    la anterior con otros tantos; avisa si es más de un `limit` peor. Sin datos suficientes, nada."""
    import statistics
    rows = _versioned_rows() if rows is None else rows
    by: dict[str, dict[str, list[float]]] = {}
    for ph, n, s, v in rows:
        if n > GRANDE and s > 0:
            by.setdefault(ph, {}).setdefault(v, []).append(s / n)
    names = {"dxo": "DxO", "imagen": "Imagen", "bridge": "Bridge", "ret": "Retouch4me", "lum": "Luminar",
             "pres": "CineSlide", "mini": "JPEGmini", "sel": "Selección IA"}
    out = []
    for ph, vs in by.items():
        ok = sorted((v for v, xs in vs.items() if len(xs) >= min_n), key=_vkey)
        if len(ok) < 2:
            continue
        new, old = ok[-1], ok[-2]
        a, b = statistics.median(vs[new]), statistics.median(vs[old])
        if a > b * (1 + limit):
            c = lambda x: f"{x:.2f}"                        # noqa: E731
            out.append(f"{names.get(ph, ph)}: {c(a)} s por foto con la {new}, {c(b)} con la {old} "
                       f"(+{(a / b - 1) * 100:.0f} %)")
    return out


def backtest(hist=None, phases=("dxo", "imagen", "bridge", "ret", "lum", "pres", "mini", "sel"),
             recent: int = 6) -> dict[str, tuple[float, int]]:
    """(20-dic-2026, MEJORAS-400 nº 180) Cuánto acierta la estimación con los eventos de VERDAD guardados: cada evento
    (> GRANDE fotos) se predice solo con lo medido ANTES que él, como habría pasado ese día. → {fase: (error medio en
    %, eventos probados)} de los `recent` últimos (los primeros eventos, con casi nada medido antes, fallaban mucho
    más y no dicen cómo acierta hoy); fases con menos de 3 eventos probados no salen."""
    h = hist if hist is not None else _history()
    out: dict[str, tuple[float, int]] = {}
    for ph in phases:
        rows = h.get(ph, [])
        errs = []
        for k, (n, b, s) in enumerate(rows):
            if n <= GRANDE or s <= 0 or k < 3:
                continue
            f, spp = rate(ph, {ph: rows[:k]}, True)
            pred = f + spp * n
            errs.append(abs(pred - s) / s * 100)
        errs = errs[-recent:]
        if len(errs) >= 3:
            out[ph] = (sum(errs) / len(errs), len(errs))
    return out


class Estimator:
    """Interfaz que usa la app: estimate() por paso y learn() al terminar cada paso."""

    def __init__(self, settings=None):
        self.s = settings

    def estimate(self, n: int, nbytes: int, move_bytes: int = None, review: bool = False,
                 disk_bytes: int = 0, keep: float = None) -> list[float]:
        """`move_bytes`: lo que de verdad hay que COPIAR desde otro disco o memoria (None = todo). Lo que ya está en el
        disco del evento (una carpeta arrastrada del mismo disco) solo cambia de carpeta: instantáneo.
        `review`: la Selección IA abrirá la ventana «Fotos malas» (su pausa cuenta en el paso 3).
        `disk_bytes`: (nº 101) de lo que hay que copiar, lo que viene de un disco y no de una tarjeta.
        `keep`: (22-dic-2026) qué parte de las fotos queda tras la Selección (None = lo de tus últimos eventos si la
        Selección va a trabajar; 1 = todas, ya separadas)."""
        if n <= 0:
            return [0, 0, 0, 0, 0, 0, 0]
        h = _history()
        m = kept_n(n, keep) if review or keep is not None else n       # las buenas: Imagen y todo lo de después

        def p(ph):
            f, spp = rate(ph, h, n > GRANDE)           # (20-dic-2026) el ritmo de los últimos eventos de verdad
            return f + spp * (n if ph == "dxo" else m)
        # Imagen: lo medido (crear proyecto + editar + descargar) + la SUBIDA de los DNG a la velocidad real
        dng_bytes = nbytes * DNG_PER_RAW * m / n
        small = sum(b for _, b, _ in h.get("imagen", [])[-5:]) / max(1, len(h.get("imagen", [])[-5:]))
        upload = max(0.0, dng_bytes - small) / upload_bps(h)
        import sys
        if sys.platform == "win32":
            # Windows: lo anotado en «imagen» es el paso ENTERO de su app (subir + editar + descargar; imagen_win.run)
            # y la app no sube el DNG entero. Sumar además la subida la contaba dos veces: 838 fotos salían en
            # 1 h 04 y fueron 53:55 (30-nov-2026). Antes solo se quitaba si no había ninguna «subida» anotada… y
            # imagen_win siempre anota una.
            upload = 0.0
        sel = _sel_time(n, h, review)                    # Selección IA: lo medido (+ la pausa de «Fotos malas»)
        to_copy = nbytes if move_bytes is None else max(0, min(int(move_bytes), int(nbytes)))
        move = move_seconds(to_copy, disk_bytes, n, h)   # (nº 101) tarjeta, disco o mismo disco (al momento)
        est = [move, p("dxo"), sel, p("imagen") + upload + p("bridge"), p("ret"), p("lum"), p("pres"), p("mini")]
        k = _tanda1(n)
        if _rawflow_edits():
            # (8-dic-2026, prueba real: «estimado 3:44», fue 1:01) edita RawFlow: sin nube ni subida; nivelar va a
            # ~0,1 s por foto (medido) y luego Bridge exporta, como siempre
            est[3] = 2.0 + RAWFLOW_SPP * m + p("bridge")
        elif k:     # por tandas: la subida a Imagen va mientras DxO trabaja; después solo la última tanda + Bridge
            f_img, spp_img, _ = model("imagen", h)
            est[3] = f_img + spp_img * k + upload * (k / n) + p("bridge")
        return est

    def estimate_event(self, ev, n: int, nbytes: int, start: int = 0, move_bytes: int = None,
                       review: bool = False, off=(), disk_bytes: int = 0) -> list[float]:
        """Como estimate(), pero solo con lo que de verdad FALTA en esa carpeta de evento: pasos ya hechos = 0,
        DxO solo los DNG que faltan, Imagen solo Bridge si ya editó, Retouch4me solo las que faltan…"""
        from pathlib import Path
        # (22-dic-2026) antes de la Selección, `n` son todas y luego quedarán menos; después, `n` ya son las buenas
        keep = keep_ratio() if review and start <= SEL_STEP else 1.0
        est = self.estimate(n, nbytes, move_bytes, review, disk_bytes, keep)
        if n <= 0:
            return est
        m = kept_n(n, keep)
        h = _history()

        def p(ph, k):
            # (20-dic-2026) con el mismo ritmo que estimate(): al retomar un evento, Retouch4me usaba el de la recta
            # de siempre y no el de sus últimos eventos de verdad (lo de arriba y lo de aquí no cuadraban)
            f, spp = rate(ph, h, n > GRANDE)
            return 0.0 if k <= 0 else f + spp * k
        ev = Path(ev) if ev else None
        if ev is None or not ev.is_dir():
            return [0.0 if i < start else e for i, e in enumerate(est)]
        try:
            from rawflow import core
            core.migrate_event_layout(ev)                      # (antes de contar: «1 Original» → «Original»)
            dngs = ev / core.OUTPUT_SUBFOLDER
            done_dng = len(core.processed_stems(dngs))
            pend_dng = max(0, n - done_dng)
            imgs = ev / core.IMAGEN_SUBFOLDER
            n_img = len(list(imgs.glob("*.jp*g"))) if imgs.is_dir() else 0
            fin = ev / core.FINAL_SUBFOLDER
            n_fin = len([q for q in fin.glob("*.jp*g")]) if fin.is_dir() else 0
            pres = ev / core.PRES_SUBFOLDER
            has_pres = pres.is_dir() and any(pres.glob("*.mp4"))
            lum = ev / core.LUMINAR_SUBFOLDER
            n_lum = len([q for q in lum.glob("*.jp*g")]) if lum.is_dir() else 0
            # (23-dic-2026) segundo pase (150 recuperadas de una boda de 682): Retouch4me y Luminar solo hacen las nuevas, pero el
            # video se rehace con las 832. Decía «CineSlide: estimado 53 s» y tardó 3:43
            finales = n_lum
            ya = min(core.delivered_finals(ev), n_lum)
            n_lum -= ya
            if done_dng:                                       # sin DNG aún: lo de estimate() (tandas incluidas)
                est[1] = p("dxo", pend_dng)                   # (7-dic-2026) DxO es el paso 2; la Selección, el 3
            if n_img >= m:
                est[3] = 0.0
            elif (dngs / ".rawflow_imagen_ok").exists():
                est[3] = p("bridge", m)                       # Imagen ya editó: solo falta Bridge
            elif (dngs / ".rawflow_imagen_proyecto").exists() and not _rawflow_edits():
                # (9-dic-2026, «XV años» retomado desde el paso 4: «estimado 15:34» con el proyecto ya subido y
                # editado) proyecto ya creado y subido: falta lo que quede de nube + bajar + Bridge
                age = time.time() - (dngs / ".rawflow_imagen_proyecto").stat().st_mtime
                est[3] = max(0.0, p("nube", m) - age) + p("descarga", m) + p("bridge", m)
            # (revisión 4-dic) con Luminar desactivado, Retouch4me deja las suyas en «2 Fotos finales»: ahí se cuentan
            from rawflow.pipeline import luminar_on
            lum_off = not luminar_on(off)                       # (Mac sin Luminar Neo: como desactivado)
            est[4] = p("ret", max(0, m - (n_lum if lum_off else n_fin)))
            ret_runs = est[4] > 0
            est[5] = 0.0 if n_fin and n_lum >= n_fin and not ret_runs else est[5]
            # (26-nov-2026: «cualquier .mp4» daba la presentación por hecha y CineSlide salía «estimado 0 s» aunque
            # hubiera que rehacerla; ahora, la misma comprobación que el paso: los dos videos y al día)
            try:
                from rawflow.pipeline import presentation_current
                has_pres = has_pres and presentation_current(pres, lum if finales else fin)
            except Exception:  # noqa: BLE001
                pass
            # 4-dic-2026 (prueba real desde el paso 6): con Luminar por hacer, sus fotos aún no existen: la presentación
            # se rehará y JPEGmini tendrá TODAS las nuevas (antes salían «estimado 0 s» los dos, mirando las viejas)
            lum_runs = not lum_off and est[5] > 0
            redo = lum_runs or (lum_off and ret_runs)           # fotos finales nuevas: presentación y JPEGmini, todo
            est[6] = 0.0 if has_pres and not redo else p("pres", m + ya) if ya else est[6]
            if len(est) > 7 and redo:
                est[7] = p("mini", m)
            elif len(est) > 7 and (finales or n_fin):          # JPEGmini: solo las finales que aún no pasaron
                from rawflow import jpegmini_win
                k = len(jpegmini_win.pending(lum if finales else fin))
                est[7] = p("mini", k)
        except Exception:  # noqa: BLE001
            pass
        return [0.0 if i < start else e for i, e in enumerate(est)]

    def learn(self, step: int, seconds: float, n: int, nbytes: int, disk: bool = False):
        """Paso terminado con trabajo real. El paso 3 lo guarda imagen_ui por partes (nube / Bridge).
        `disk`: (nº 101) el paso 1 copió desde un disco, no desde una tarjeta (se aprende aparte)."""
        phase = {0: "move", 1: "dxo", 4: "ret", 5: "lum", 6: "pres", 7: "mini"}.get(step)   # STEP_MOVE … _PRES, _MINI
        if phase == "move" and disk:
            phase = "move_disco"
        if phase and (phase in ("move", "move_disco") or seconds > 3):      # «ya estaba hecho» no cuenta
            record(phase, n, nbytes, seconds)

    def confidence_n(self, off=(), rawflow_edits: bool = False) -> int:
        """(nº 115) Mediciones de verdad de la fase que menos tiene, entre las que más pesan (DxO, Imagen, Retouch4me,
        Luminar): de eso depende cuánto fiarse del total. (21-dic-2026, revisión) Solo las de los pasos que se van a
        hacer: con Luminar apagado o editando con RawFlow, la horquilla («14-17 min») ya no se queda para siempre."""
        h = _history()
        phases = [ph for ph, step in (("dxo", 1), ("imagen", 3), ("ret", 4), ("lum", 5))
                  if step not in set(off or ()) and not (ph == "imagen" and rawflow_edits)]
        return min((model(ph, h)[2] for ph in phases), default=99)

    def explain(self, n: int = 0) -> str:
        """Texto corto: en qué se basa la estimación."""
        h = _history()
        k = sum(model(ph, h)[2] for ph in SEED)
        return f"según {k} mediciones reales" if k else "según las pruebas de RawFlow"

    STEP_PHASES = (("move", "move_disco"), ("dxo",), ("sel",), ("imagen", "bridge"), ("ret",), ("lum",), ("pres",), ("mini",))
    PHASE_NAMES = {"move": "Copia de la memoria", "move_disco": "Copia desde un disco", "sel": "Selección IA", "dxo": "DxO", "imagen": "Imagen AI",
                   "bridge": "Bridge", "ret": "Retouch4me", "lum": "Luminar", "pres": "CineSlide", "mini": "JPEGmini"}

    def basis(self, n: int = 0, review: bool = False) -> list[str]:
        """Por paso, de dónde sale su tiempo estimado (para verlo al pasar el ratón): cuántas veces se midió en ESTE
        equipo y cómo fue la última («838 fotos en 38:10»), o que aún es el punto de partida de RawFlow. Con las `n`
        fotos del evento y la Selección IA por delante (`review`), también con cuántas se calculó (22-dic-2026)."""
        h = _history()
        out = []
        for phases in self.STEP_PHASES:
            parts = []
            for ph in phases:
                rows = h.get(ph, [])
                if ph == "move":
                    rows = [r for r in rows if r[1] > 200e6 and r[2] > 0 and r[1] / r[2] <= MOVE_MAX_BPS]
                if ph == "move_disco":                 # (nº 101) solo si ya se copió alguna vez desde un disco
                    rows = [r for r in rows if r[1] > 200e6 and r[2] > 0 and r[1] / r[2] <= DISK_MAX_BPS]
                    if not rows:
                        continue
                if not rows:
                    parts.append(f"{self.PHASE_NAMES[ph]}: sin medir aún en este equipo (punto de partida de RawFlow)")
                    continue
                k, b, s = rows[-1]
                last = (f"{b / 1e9:.1f} GB a {b / s / 1e6:.0f} MB/s" if ph.startswith("move")
                        else f"{k:,} fotos en {fmt(s)}")
                parts.append(f"{self.PHASE_NAMES[ph]}: medido {len(rows)} {'vez' if len(rows) == 1 else 'veces'} "
                             f"en este equipo (la última: {last})")
            out.append("\n".join(parts))
        m = kept_n(n) if review else n
        if 0 < m < n:
            nota = f"\nCon ~{m:,} de las {n:,} fotos: las que suelen quedar tras la Selección IA"
            out = [t + nota if i > SEL_STEP else t for i, t in enumerate(out)]
        return out


MINI_OVERLAP = 0.7      # de lo que coinciden, lo que se ahorra (los dos tiran del procesador, limitado a 65 W en el PC)


def overlap_mini(est: list[float], n: int) -> list[float]:
    """(4.65) JPEGmini trabaja a la vez que CineSlide (pipeline._mini_alongside, con 40 fotos o más): su paso solo
    espera lo que le quede cuando CineSlide acaba. Sin medir aún el solape, se cuenta que ahorra el 70 % de lo que
    coinciden (no el 100 %: se quitan procesador el uno al otro)."""
    import os
    if (len(est) > 7 and n >= 40 and est[6] > 0 and est[7] > 0
            and os.environ.get("RAWFLOW_MINI_A_LA_VEZ", "1") != "0"):
        est[7] = max(est[7] * 0.1, est[7] - MINI_OVERLAP * min(est[6], est[7]))
    return est


def fmt(sec: float) -> str:
    sec = int(round(max(0, sec)))
    if sec < 60:
        return f"{sec} s"
    m, s = divmod(sec, 60)
    if m < 60:
        return f"{m}:{s:02d}"
    h, m = divmod(m, 60)
    return f"{h} h {m:02d} min"


def fmt_est(sec: float) -> str:
    """Estimaciones y lo que falta, en palabras («25 min», «1 h 05 min»): «25:10» se leía como una hora del día."""
    sec = max(0.0, float(sec))
    if sec < 60:
        return "menos de 1 min"
    m = int(round(sec / 60.0))
    if m < 60:
        return f"{m} min"
    h, m = divmod(m, 60)
    return f"{h} h {m:02d} min"


def approx_range(sec: float, n_meas: int) -> str:
    """(20-dic-2026, MEJORAS-400 nº 115) Con pocas mediciones de verdad, una horquilla en vez de un número que parece
    exacto: «14-17 min» (±10 % con 3-5 mediciones; ±20 % con menos). Con 6 o más, como siempre («≈ 15 min»)."""
    if sec < 60 or n_meas >= 6:
        return approx(sec)
    k = 0.10 if n_meas >= 3 else 0.20
    lo, hi = sec * (1 - k), sec * (1 + k)
    if hi < 3600:
        return f"{int(round(lo / 60))}-{int(round(hi / 60))} min"
    return f"{fmt_est(lo)} - {fmt_est(hi)}"


def left_header(sec: float) -> str:
    """(20-dic-2026, MEJORAS-400 nº 21) Lo que falta del evento en la cabecera: en palabras («faltan 25 min») y, en los
    últimos 10 min, cuenta atrás con segundos («faltan 8 min 42 s»; con «:» se leía como una hora del día)."""
    sec = max(0.0, float(sec))
    if sec <= 1:
        return "terminando…"
    if sec < 600:
        m, s = divmod(int(round(sec)), 60)
        return f"faltan {m} min {s:02d} s" if m else f"faltan {s} s"
    return f"faltan {fmt_est(sec)}"


def approx(sec: float) -> str:
    """«≈ 25 min» (o «menos de 1 min», sin el ≈ delante)."""
    return fmt_est(sec) if sec < 60 else f"≈ {fmt_est(sec)}"


_DIAS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")


def clock(when=None, secs: bool = False) -> str:
    """(11-dic-2026, el usuario: «los tiempos en formato 12 horas, AM o PM») Una hora del día: «3:05 PM»,
    «12:40 AM», «9:07:31 AM» con `secs`. `when`: segundos de time.time() o un datetime (None = ahora)."""
    import datetime as _dt
    if when is None:
        d = _dt.datetime.now()
    elif isinstance(when, _dt.datetime):
        d = when
    else:
        d = _dt.datetime.fromtimestamp(float(when))
    h = d.hour % 12 or 12
    return f"{h}:{d.minute:02d}" + (f":{d.second:02d}" if secs else "") + (" AM" if d.hour < 12 else " PM")


def left_str(sec: float) -> str:
    """Lo que falta en una línea de avance: «45 s», «6:42» (min:s) o, desde 1 h, «1 h 05 min» (antes salía
    «quedan 340:07»)."""
    sec = int(round(max(0.0, float(sec))))
    if sec < 60:
        return f"{sec} s"
    if sec < 3600:
        return f"{sec // 60}:{sec % 60:02d}"
    return f"{sec // 3600} h {sec % 3600 // 60:02d} min"


class Pace:
    """(11-dic-2026, «datos reales más precisos») Segundos por foto con el ritmo REAL de las últimas `window`
    fotos, sin el arranque del programa (la primera foto de DxO tardó 31 s y salía «quedan 340:07» para un paso
    de 30 min) y siguiendo los cambios de ritmo (el procesador baja de 4,4 a 2,7 GHz a los pocos segundos, otro
    programa abierto…). per() es None hasta tener 2 fotos hechas."""

    def __init__(self, window: int = 30):
        self.window = max(2, int(window))
        self.marks: list[tuple] = []          # (momento, hechas)

    def add(self, done: int, now: float = None) -> None:
        now = time.monotonic() if now is None else now
        if done <= 0:
            # (14-dic-2026) con 0 hechas no se mide: ese momento es cuando ARRANCA el programa, y su arranque (≈30 s en
            # DxO) entraba en el ritmo hasta la foto 30. Con la boda de 310 fotos, en la foto 10 decía «quedan 27 min»
            # y faltaban 14; el error medio del «quedan» bajó de 83 s a 38 s midiendo desde la 1.ª foto hecha.
            return
        if not self.marks or done > self.marks[-1][1]:
            self.marks.append((now, done))
            while len(self.marks) > 2 and self.marks[-1][1] - self.marks[1][1] >= self.window:
                self.marks.pop(0)

    MIN_SPAN = 2        # (20-dic-2026, MEJORAS-400 nº 193) «quedan» solo con 3 fotos medidas: con 2, una sola
    #                     diferencia (la 2.ª foto llega a los 0,3 s de la 1.ª) daba «quedan 2 min» en un paso de 1 h

    def per(self) -> float | None:
        if len(self.marks) < 2:
            return None
        (t0, n0), (t1, n1) = self.marks[0], self.marks[-1]
        if n1 - n0 < self.MIN_SPAN:
            return None
        return (t1 - t0) / (n1 - n0) if n1 > n0 and t1 > t0 else None

    def left(self, total: int) -> float | None:
        p = self.per()
        return None if p is None or not self.marks else p * max(0, total - self.marks[-1][1])


class Countdown:
    """(14-dic-2026, «pule más los datos reales») El «quedan …» que se ve. El ritmo de DxO sale a rachas (un DNG a
    los 2 s, el siguiente a los 4 s) y el cálculo crudo bailaba con cada foto: «quedan 7:12 · 7:16 · 7:08 · 7:18 ·
    7:07» (registro del evento real «Boda - 6 dic 2026 2»). Ahora lo que se muestra BAJA con el reloj y se acerca
    poco a poco (k) al cálculo nuevo, hacia arriba o hacia abajo. Repetido con los tiempos reales de la boda de 310
    fotos: sube 11 veces en vez de 62, el salto mayor es de 15 s (antes 51 s) y acierta igual (40 s de error medio,
    38 s el crudo). Se probó también no dejarlo subir salvo si iba mucho más lento: acertaba peor (al final de un lote
    DxO siempre tarda un poco más de lo que dice el ritmo)."""

    def __init__(self, k: float = 0.25):
        self.k = k
        self.v: float | None = None        # la estimación suavizada de la última vez
        self.t = 0.0                          # cuándo
        self.s: float | None = None        # lo que se MOSTRÓ (no sube por una nadería)
        self.ts = 0.0

    def update(self, raw: float | None, now: float = None) -> float | None:
        now = time.monotonic() if now is None else now
        if raw is None:
            return None if self.v is None else max(0.0, self.v - (now - self.t))
        raw = max(0.0, float(raw))
        if self.v is None:
            self.v, self.t = raw, now
            return raw
        cur = max(0.0, self.v - (now - self.t))           # lo de antes, contando lo que ya pasó
        cur += self.k * (raw - cur)                        # y un poco hacia el cálculo nuevo
        self.v, self.t = cur, now
        # lo que se ve no SUBE por menos de 4 s (o del 4 %): «3:46 · 3:48 · 3:46» se leía como un fallo; por dentro
        # la estimación sí se corrige, y si de verdad va más lento, sube
        prev = None if self.s is None else max(0.0, self.s - (now - self.ts))
        out = prev if prev is not None and prev < cur < prev + max(4.0, 0.04 * cur) else cur
        self.s, self.ts = out, now
        return out


def end_phrase(left: float, now: float = None) -> str:
    """A qué hora termina: «≈ 5:48 PM», «mañana ≈ 10:33 AM» o «el jue ≈ 10:33 AM». Sin «mañana», un evento de
    13 h empezado por la noche parecía acabar a las 10:33 de HOY."""
    import datetime as _dt
    t0 = _dt.datetime.fromtimestamp(time.time() if now is None else now)
    end = t0 + _dt.timedelta(seconds=max(0.0, float(left)))
    days = (end.date() - t0.date()).days
    hhmm = clock(end)
    if days <= 0:
        return f"≈ {hhmm}"
    if days == 1:
        return f"mañana ≈ {hhmm}"
    return f"el {_DIAS[end.weekday()]} ≈ {hhmm}"
