"""Cola nocturna: varios eventos en fila que RawFlow hace uno detrás de otro, sin esperar a nadie, y por la mañana un
resumen de cada uno.

(21-dic-2026, el usuario eligió la 9 de «10 mejoras top»: «Cola nocturna. Dejas varios eventos en fila al irte a
dormir, RawFlow los procesa uno tras otro y por la mañana tienes un resumen de cada uno».)

Aquí solo lo que no es ventana (se prueba sin Qt): los trabajos, sus carpetas sin choques, cuánto tardará la cola,
cuándo se para toda la cola, el resultado de cada evento, el resumen y qué reintentar. La ventana (app.py) añade a la
cola, la enseña (ui/colapanel.py) y la recorre.

Reglas:
  · Un evento que se detiene NO para la cola: se apunta y sigue el siguiente (de noche no hay nadie para contestar).
  · Sí la paran: «Cancelar» (lo pediste tú: lo que queda se queda en la cola, en pausa) y el disco lleno (los
    siguientes fallarían igual).
  · Entre eventos no se abre nada que espere un clic (avisos, Explorador): todo va al resumen de la mañana.
  · «Apagar la PC al terminar» apaga tras el ÚLTIMO, y solo si todos acabaron bien (si no, el resumen se queda en
    pantalla para reintentar).
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from collections.abc import Iterable

ESPERA_ENTRE = 1500          # ms entre un evento y el siguiente (como los varios eventos de una memoria)


@dataclass
class Trabajo:
    """Un evento de la cola: a qué carpeta va y con qué fotos."""
    dest: Path
    files: list = field(default_factory=list)       # core.RawFile; vacío = seguir la carpeta desde `start`
    eject: list = field(default_factory=list)       # memorias a expulsar cuando sus fotos estén copiadas
    roots: set = field(default_factory=set)         # carpetas arrastradas de otro disco (se copian, no se mueven)
    keys: tuple = ()                                # memorias o carpetas de donde salió (no se enseñan otra vez)
    origen: str = ""                                # «EOS_DIGITAL (E:)», «carpeta «Boda Ana»»…
    start: int = 0                                  # paso desde el que empieza (0 = desde copiar la memoria)
    est_s: float = 0.0                              # cuánto se estimó al añadirlo

    @property
    def nombre(self) -> str:
        return Path(self.dest).name

    @property
    def n(self) -> int:
        return len(self.files)

    @property
    def bytes(self) -> int:
        return sum(int(getattr(f, "size", 0) or 0) for f in self.files)


@dataclass
class Resultado:
    """Cómo acabó un evento de la cola (para el resumen de la mañana)."""
    nombre: str
    carpeta: str
    ok: bool
    error: str = ""
    paso: str = ""                # el paso donde se detuvo («Luminar»)
    paso_i: int = 0
    fotos: int = 0                # fotos finales (o buenas, si el evento acaba en la Selección IA)
    que: str = "fotos finales"    # (21-dic-2026) «fotos buenas» sin DxO
    segundos: float = 0.0
    avisos: int = 0
    no_empezado: bool = False     # la cola se paró antes de llegar a él
    trabajo: Trabajo | None = None
    sueltas: int = 0              # (23-dic-2026) fotos que ya no estaban en su memoria o carpeta: salió sin ellas
    ilegibles: int = 0            # …y las que no se pudieron leer: siguen en su memoria
    textos: list = field(default_factory=list)      # …y qué decía cada aviso: «1 aviso» a secas no servía de nada

    @property
    def entero(self) -> bool:
        """¿Acabó bien, y con todas sus fotos?"""
        return self.ok and not self.sueltas and not self.ilegibles


# ------------------------------------------------------------------ sus memorias y carpetas
def claves(trabajos: Iterable[Trabajo]) -> set:
    """(23-dic-2026) Las memorias de esos eventos, cada una por cuál es (core.volume_id): otra tarjeta en la misma letra no es
    ella, y ella en otra letra, sí. Las carpetas arrastradas, y una memoria que no se sabe cuál es, por su ruta."""
    from rawflow import core
    out: set = set()
    for t in trabajos:
        ids = {f.drive: f.vol for f in t.files if f.vol and not core._is_folder(f.drive)}
        out |= {ids.get(k, k) for k in t.keys} | set(ids.values())
    return out


# ------------------------------------------------------------------ carpetas
def unique_dest(path, taken: Iterable) -> Path:
    """Como core.unique_folder («Boda 2», «Boda 3»), pero sin repetir tampoco una carpeta que ya está en la cola y aún
    no existe (dos eventos con el mismo nombre irían a la misma carpeta)."""
    from rawflow import core
    base = Path(path)
    taken_l = {os.path.normcase(str(Path(t))) for t in taken}
    cand, k = core.unique_folder(base), 1
    while os.path.normcase(str(cand)) in taken_l:
        k += 1
        cand = core.unique_folder(base.with_name(f"{base.name} {k}"))
    return cand


# ------------------------------------------------------------------ tiempos
def dur(sec: float) -> str:
    """«45 s», «12 min», «2 h 05 min»."""
    sec = int(round(max(0.0, float(sec or 0))))
    if sec < 60:
        return f"{sec} s"
    if sec < 3600:
        return f"{sec // 60} min"
    return f"{sec // 3600} h {sec % 3600 // 60:02d} min"


def hora(ts: float) -> str:
    """«4:50 AM» (como todas las horas de RawFlow: 12 horas, AM o PM)."""
    from rawflow.timing import clock
    return clock(ts)


def cabecera(trabajos: list[Trabajo], ahora: float | None = None) -> str:
    """«3 eventos · 2,140 fotos · ≈ 6 h 10 min · termina hacia las 4:50 AM» (sin estimación: sin las dos últimas)."""
    n = len(trabajos)
    if not n:
        return ""
    fotos = sum(t.n for t in trabajos)
    s = f"{n} evento{'s' if n != 1 else ''}"
    if fotos:
        s += f" · {fotos:,} fotos"
    est = sum(max(0.0, t.est_s) for t in trabajos)
    if est >= 60:
        ahora = time.time() if ahora is None else ahora
        s += f" · ≈ {dur(est)} · termina hacia las {hora(ahora + est)}"
    return s


# ------------------------------------------------------------------ ¿se para toda la cola?
_LLENO = ("se llenó", "espacio suficiente en el disco", "no space left", "errno 28", "winerror 112",
          "not enough space on the disk")


def parar(err: str) -> str:
    """"" = sigue el siguiente evento; si no, por qué se para TODA la cola («cancelada» o «disco lleno»)."""
    if not err:
        return ""
    if err.strip() == "Cancelado.":
        return "cancelada"
    low = err.lower()
    if any(w in low for w in _LLENO):
        return "disco lleno"
    return ""


# ------------------------------------------------------------------ resumen de la mañana
def resumen(resultados: list[Resultado], t0: float, t1: float) -> tuple[str, list[str], str]:
    """(título, una línea por evento, pie) para la tarjeta de la mañana, el registro y «ultima_cola.txt»."""
    from rawflow import core
    ok = [r for r in resultados if r.ok]
    hechos = [r for r in resultados if not r.no_empezado]
    cortos = sum(not r.entero for r in ok)
    if ok and len(ok) == len(resultados):
        titulo = ((f"Cola terminada: a {cortos} eventos les faltaron fotos" if cortos > 1 else
                   "Cola terminada: a un evento le faltaron fotos") if cortos else
                  "Cola terminada: todo bien" if len(ok) > 1 else "Cola terminada")
    elif not ok:
        titulo = "Cola terminada: ningún evento acabó bien"
    else:
        titulo = f"Cola terminada: {len(ok)} de {len(resultados)} bien"
    lineas = []
    for r in resultados:
        if r.ok:
            lineas.append(f"✓ {r.nombre}: {r.fotos:,} {r.que} · {dur(r.segundos)}"
                          + ((f" · {r.sueltas:,} fotos ya no estaban en su sitio" if r.sueltas > 1 else
                              " · 1 foto ya no estaba en su sitio") if r.sueltas else "")
                          + (core.segun(r.ilegibles, " · {n} foto[s] no se [pudo|pudieron] leer de su memoria") if r.ilegibles
                             else "")
                          + (f" · {r.avisos} aviso{'s' if r.avisos != 1 else ''}" if r.avisos else "")
                          + "".join(f"\n      {first_line(x, 170)}" for x in r.textos[:3])
                          + (f"\n      (y {len(r.textos) - 3} más, en el registro)" if len(r.textos) > 3 else ""))
        elif r.no_empezado:
            lineas.append(f"– {r.nombre}: no empezó ({r.error})")
        elif r.error.strip() == "Cancelado.":
            lineas.append(f"■ {r.nombre}: cancelado en «{r.paso}»")
        else:
            lineas.append(f"✗ {r.nombre}: se detuvo en «{r.paso}» · {first_line(r.error)}")
    fotos = sum(r.fotos for r in ok)
    ques = {r.que for r in ok}
    que = ques.pop() if len(ques) == 1 else "fotos"
    pie = (f"De {hora(t0)} a {hora(t1)} ({dur(t1 - t0)})" if hechos else "") \
        + (f" · {fotos:,} {que} en total" if fotos else "")
    return titulo, lineas, pie.lstrip(" ·")


def first_line(err: str, n: int = 110) -> str:
    line = (err or "").strip().splitlines()[0] if (err or "").strip() else ""
    return line if len(line) <= n else line[: n - 1] + "…"


def texto(resultados: list[Resultado], t0: float, t1: float) -> str:
    """El resumen entero en texto (para el registro y «ultima_cola.txt»)."""
    titulo, lineas, pie = resumen(resultados, t0, t1)
    return "\n".join([titulo, *("  " + x for x in lineas), pie] if pie else [titulo, *("  " + x for x in lineas)])


# ------------------------------------------------------------------ reintentar
def para_reintentar(resultados: list[Resultado]) -> list[Trabajo]:
    """Los eventos que no acabaron, listos para otra cola: cada uno desde el paso donde se detuvo (el paso 1, con todas sus
    fotos: `preparar` mira al empezar cuáles faltan y si su memoria está puesta); los que no empezaron, enteros."""
    out: list[Trabajo] = []
    for r in resultados:
        t = r.trabajo
        if r.ok or t is None:
            continue
        if r.no_empezado:
            out.append(t)
        elif r.paso_i == 0:
            out.append(replace(t, start=0))
        elif Path(t.dest).is_dir():
            out.append(replace(t, files=[], eject=[], start=r.paso_i))
    return out


# ------------------------------------------------------------------ guardada (por si RawFlow se cierra o se cae)
ARCHIVO = "cola.json"        # junto a registro.log


def _job_dict(t: Trabajo) -> dict:
    from rawflow import core
    return {"dest": str(t.dest), "files": [core.photo_row(f) for f in t.files],
            "eject": list(t.eject), "roots": sorted(t.roots), "keys": list(t.keys), "origen": t.origen,
            "start": int(t.start), "est_s": float(t.est_s)}


def _job_from(d: dict) -> Trabajo:
    from rawflow import core
    return Trabajo(dest=Path(d["dest"]), files=[core.photo_from(x) for x in d.get("files") or []],
                   eject=list(d.get("eject") or []), roots=set(d.get("roots") or []), keys=tuple(d.get("keys") or ()),
                   origen=str(d.get("origen") or ""), start=int(d.get("start") or 0), est_s=float(d.get("est_s") or 0))


def guardar(path: Path, trabajos: list[Trabajo], actual: Trabajo | None = None) -> None:
    """La cola en disco (cada vez que cambia). Sin nada que guardar, el archivo se borra."""
    import json
    path = Path(path)
    try:
        if not trabajos and actual is None:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": 1, "guardada": time.time(),
                                   "actual": _job_dict(actual) if actual is not None else None,
                                   "trabajos": [_job_dict(t) for t in trabajos]}, ensure_ascii=False),
                       encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def cargar(path: Path) -> tuple[Trabajo | None, list[Trabajo]]:
    """(el que estaba en marcha o None, los que esperaban) de una cola guardada; (None, []) si no hay o no se lee."""
    import json
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        actual = _job_from(d["actual"]) if d.get("actual") else None
        return actual, [_job_from(x) for x in d.get("trabajos") or []]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None, []


def _vacia(d: Path) -> bool:
    """¿Ese evento aún no tiene ni una foto? (su carpeta no existe, RawFlow se cerró antes de copiar nada, o solo hay
    cosas tuyas: con el contrato en PDF dentro se daba por empezado y decía «No hay fotos RAW para mover»)"""
    from rawflow import core
    try:
        suyas = [q for q in Path(d).iterdir() if q.is_dir() and core.is_event_dir(q.name)]
    except OSError:
        return True
    return not any(q.is_file() and not q.name.startswith(".") for c in suyas for q in c.rglob("*"))


def _por_copiar(t: Trabajo, resume):
    """Lo que le falta al paso 1 de ese evento, como core.photos_left (None = nada: sigue desde el paso que toque)."""
    from rawflow import core
    dest = Path(t.dest)
    lista = (dest / core.MOVE_JOB).is_file()
    job = core.move_job_left(dest)                 # la lista que deja el paso 1 mientras copia
    if job is not None or lista or not t.files:
        return job
    if _vacia(dest):                               # sin empezar
        return core.photos_left(dest, t.files, t.eject, t.roots)
    # empezado y sin lista: su paso 1 acabó (o no se pudo guardar, con el disco lleno). Solo cuentan las que siguen a la
    # vista sin copiar; y si el evento ya está terminado y limpio, ninguna
    r, ya = core.photos_left(dest, t.files, t.eject, t.roots), core.EventPhotos(dest)
    quedan = [f for f in r[0] if not ya(f)] if r else []
    from rawflow import partes                     # (solo le falta el nombre de sus finales: también está terminado)
    return (quedan, [], r[2], r[3]) if quedan and partes.pendiente(dest) is None and resume(dest) is not None else None


def retomar(actual: Trabajo | None, resume) -> Trabajo | None:
    """El evento que iba cuando RawFlow se cerró, listo para seguir: si le faltan fotos por copiar, desde el paso 1 con
    todas ellas, también las de una memoria que no está puesta (`preparar` lo mira otra vez al empezar); si no, desde el
    paso que le falta según su carpeta (`resume(carpeta)` → paso o None si ya está terminado). None = no hay nada que
    seguir. (23-dic-2026: sin la memoria delante seguía con medio evento y olvidaba las que faltaban.)"""
    from rawflow import core
    if actual is None:
        return None
    if not actual.start:
        actual = replace(actual, dest=core.event_renamed(actual.dest, actual.files))
    job = None if actual.start else _por_copiar(actual, resume)
    if job is not None:
        return replace(actual, files=job[0] + job[1], eject=job[2], roots=set(job[3]), start=0)
    if not Path(actual.dest).is_dir():
        return None
    step = resume(Path(actual.dest))
    return None if step is None else replace(actual, files=[], eject=[], start=int(step))


def preparar(t: Trabajo, resume, skip=()) -> tuple[Trabajo, list, list]:
    """Un evento de la cola justo antes de empezar, con sus fotos como están AHORA (puede llevar horas esperando, o venir
    de un cierre a mitad). Devuelve (el trabajo, las que faltan porque su memoria no está puesta, las que ya no están en
    una que sí). Con las segundas no se empieza: saldría medio evento. Las terceras las borraste tú: sigue sin ellas, y lo
    dicen el evento y el resumen de la cola."""
    from rawflow import core
    if t.start:
        return t, [], []
    t = replace(t, dest=core.event_renamed(t.dest, t.files, skip))
    for _ in range(2):                             # «ya no está» vale si se ve igual dos veces: la memoria podía estar
        job = _por_copiar(t, resume)               # volviendo justo mientras se miraba
        if job is None:                            # todo copiado (o un evento sin fotos que mirar)
            step = resume(Path(t.dest)) if Path(t.dest).is_dir() else 0
            return replace(t, files=[], eject=[], start=int(step or 0)), [], []
        left, lost, eject, roots = job
        if t.files:                                # (las que ya dijiste que no: están en la lista de la carpeta, y «Reintentar» repetía el
            suyas = {(os.path.basename(f.path).lower(), f.size) for f in t.files}      # mismo error siempre)
            lost = [f for f in lost if (os.path.basename(f.path).lower(), f.size) in suyas]
        fuera = core.card_missing(left, lost)
        if fuera or not lost:
            break
    return replace(t, files=left + lost, eject=eject, roots=set(roots), start=0), fuera, [] if fuera else lost


def mismo(a, b) -> bool:
    """¿Son la misma carpeta de evento?"""
    return bool(a) and bool(b) and os.path.normcase(str(a)) == os.path.normcase(str(b))


def sin(t: Trabajo, fotos) -> Trabajo:
    """Ese evento sin esas fotos."""
    fuera = {f.path for f in fotos}
    return replace(t, files=[f for f in t.files if f.path not in fuera])


def total(t: Trabajo) -> int:
    """De cuántas fotos es ese evento: las ya copiadas y las que le quedan."""
    from rawflow import core
    ya = core.EventPhotos(Path(t.dest))
    return len(ya) + sum(not ya(f) for f in t.files)


def faltan_text(n: int, total: int, carpeta: str = "") -> str:
    """Por qué no empezó ese evento de la cola: su memoria no está puesta, o ya no existe esa carpeta."""
    return ("sus fotos no están" if n >= total else f"{'falta' if n == 1 else 'faltan'} {n:,} de sus {total:,} fotos") \
        + (f" (ya no existe la carpeta «{carpeta}»)" if carpeta else ": pon su memoria y reinténtalo")
