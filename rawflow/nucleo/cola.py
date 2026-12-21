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
from typing import Iterable, List, Optional, Tuple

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
    trabajo: Optional[Trabajo] = None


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


def cabecera(trabajos: List[Trabajo], ahora: Optional[float] = None) -> str:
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
def resumen(resultados: List[Resultado], t0: float, t1: float) -> Tuple[str, List[str], str]:
    """(título, una línea por evento, pie) para la tarjeta de la mañana, el registro y «ultima_cola.txt»."""
    ok = [r for r in resultados if r.ok]
    hechos = [r for r in resultados if not r.no_empezado]
    if ok and len(ok) == len(resultados):
        titulo = "Cola terminada: todo bien" if len(ok) > 1 else "Cola terminada"
    elif not ok:
        titulo = "Cola terminada: ningún evento acabó bien"
    else:
        titulo = f"Cola terminada: {len(ok)} de {len(resultados)} bien"
    lineas = []
    for r in resultados:
        if r.ok:
            lineas.append(f"✓ {r.nombre}: {r.fotos:,} {r.que} · {dur(r.segundos)}"
                          + (f" · {r.avisos} aviso{'s' if r.avisos != 1 else ''}" if r.avisos else ""))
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


def texto(resultados: List[Resultado], t0: float, t1: float) -> str:
    """El resumen entero en texto (para el registro y «ultima_cola.txt»)."""
    titulo, lineas, pie = resumen(resultados, t0, t1)
    return "\n".join([titulo, *("  " + x for x in lineas), pie] if pie else [titulo, *("  " + x for x in lineas)])


# ------------------------------------------------------------------ reintentar
def para_reintentar(resultados: List[Resultado]) -> List[Trabajo]:
    """Los eventos que no acabaron, listos para otra cola: cada uno desde el paso donde se detuvo (el paso 1, con las
    fotos que aún sigan en la memoria o la carpeta); los que no empezaron, enteros."""
    out: List[Trabajo] = []
    for r in resultados:
        t = r.trabajo
        if r.ok or t is None:
            continue
        if r.no_empezado:
            out.append(t)
        elif r.paso_i == 0:
            out.append(replace(t, files=[f for f in t.files if os.path.exists(f.path)], start=0))
        elif Path(t.dest).is_dir():
            out.append(replace(t, files=[], eject=[], start=r.paso_i))
    return out


# ------------------------------------------------------------------ guardada (por si RawFlow se cierra o se cae)
ARCHIVO = "cola.json"        # junto a registro.log


def _job_dict(t: Trabajo) -> dict:
    return {"dest": str(t.dest), "files": [[f.path, int(f.size), float(f.mtime), f.drive] for f in t.files],
            "eject": list(t.eject), "roots": sorted(t.roots), "keys": list(t.keys), "origen": t.origen,
            "start": int(t.start), "est_s": float(t.est_s)}


def _job_from(d: dict) -> Trabajo:
    from rawflow import core
    return Trabajo(dest=Path(d["dest"]), files=[core.RawFile(str(p), int(s), float(m), str(dr))
                                                for p, s, m, dr in d.get("files") or []],
                   eject=list(d.get("eject") or []), roots=set(d.get("roots") or []), keys=tuple(d.get("keys") or ()),
                   origen=str(d.get("origen") or ""), start=int(d.get("start") or 0), est_s=float(d.get("est_s") or 0))


def guardar(path: Path, trabajos: List[Trabajo], actual: Optional[Trabajo] = None) -> None:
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


def cargar(path: Path) -> Tuple[Optional[Trabajo], List[Trabajo]]:
    """(el que estaba en marcha o None, los que esperaban) de una cola guardada; (None, []) si no hay o no se lee."""
    import json
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        actual = _job_from(d["actual"]) if d.get("actual") else None
        return actual, [_job_from(x) for x in d.get("trabajos") or []]
    except (OSError, ValueError, KeyError, TypeError):
        return None, []


def retomar(actual: Optional[Trabajo], resume) -> Optional[Trabajo]:
    """El evento que iba cuando RawFlow se cerró, listo para seguir: si quedan fotos en su memoria o carpeta, sigue
    copiándolas (paso 1); si no, desde el paso que le falta según su carpeta (`resume(carpeta)` → paso o None si ya
    está terminado). None = no hay nada que seguir."""
    if actual is None:
        return None
    quedan = [f for f in actual.files if os.path.exists(f.path)]
    if quedan:
        return replace(actual, files=quedan, start=0)
    if not Path(actual.dest).is_dir():
        return None
    step = resume(Path(actual.dest))
    return None if step is None else replace(actual, files=[], eject=[], start=int(step))
