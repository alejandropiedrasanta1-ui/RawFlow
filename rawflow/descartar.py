"""(7-dic-2026, pedido: «si solo dejo activa la selección y arrastro una carpeta, que la analice y en esa misma carpeta
cree otra que diga Descartadas»)

Con la Selección IA encendida y DxO apagado (sin DxO no hay DNG: Imagen, Retouch4me, Luminar, CineSlide y JPEGmini
tampoco se hacen), lo ARRASTRADO no se lleva a una carpeta de evento: se analiza donde está. Las malas van a
«Descartadas» dentro de su misma carpeta (con su motivo en «motivos.txt»); las buenas no se mueven. Nunca se borra nada.
Cada subcarpeta con RAW tiene su propia «Descartadas». Una foto que devuelvas a su carpeta no se vuelve a apartar.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Dict, Iterable, List

from PySide6.QtCore import QThread, Signal

from . import core

DIR_NAME = "Descartadas"
# (7-dic-2026) «no funciona»: la carpeta arrastrada eran «FOTOS FINALES» (596 JPG/JPEG, ningún RAW) y no se miraba nada.
# Aquí también se analizan los JPEG (el evento normal sigue siendo solo de RAW).
EXTS = frozenset(core.RAW_EXTENSIONS) | {".jpg", ".jpeg"}
SKIP_DIRS = {DIR_NAME.lower(), core.BAD_SUBFOLDER.lower()}     # lo ya apartado no se vuelve a mirar


def groups(dropped: Dict[str, List[str]]) -> Dict[Path, set]:
    """Carpeta → nombres de los RAW a analizar en ella. Carpetas arrastradas: todos sus RAW, subcarpeta por
    subcarpeta; fotos sueltas: solo esas, en su carpeta."""
    out: Dict[Path, set] = {}

    def add(f: Path):
        if (f.suffix.lower() in EXTS and not f.name.startswith(".")
                and not any(p.name.lower() in SKIP_DIRS for p in f.parents)):
            out.setdefault(f.parent, set()).add(f.name)

    for _key, paths in dropped.items():
        for x in paths:
            p = Path(x)
            if p.is_dir():
                for f in p.rglob("*"):
                    if f.is_file():
                        add(f)
            elif p.is_file():
                add(p)
    return out


def count(dropped: Dict[str, List[str]]) -> int:
    return sum(len(v) for v in groups(dropped).values())


class CullWorker(QThread):
    """Selección IA en el sitio, carpeta por carpeta. finished_cull: (resumen, error)."""
    status = Signal(str)
    progress = Signal(float)
    finished_cull = Signal(dict, str)

    def __init__(self, dropped: Dict[str, List[str]], parent=None):
        super().__init__(parent)
        self.dropped = {k: list(v) for k, v in dropped.items()}
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        from . import seleccion
        res = {"carpetas": [], "buenas": 0, "descartadas": 0, "motivos": {}, "segundos": 0.0}
        t0 = time.monotonic()
        try:
            motor = seleccion.engine()
            if not motor:
                raise RuntimeError("La Selección IA no está disponible en este equipo.")
            rf = None
            if motor == "mac":
                from .imagen_ui import _rfui
                rf = _rfui()
            work = sorted(groups(self.dropped).items(), key=lambda kv: str(kv[0]).lower())
            total = sum(len(v) for _, v in work) or 1
            hechas = 0
            for folder, names in work:
                if self._stop:
                    raise RuntimeError("Cancelado.")
                n = len(names)
                self.status.emit(f"Selección IA: analizando {n:,} fotos de «{folder.name}»…")
                base = hechas

                def prog(f, base=base, n=n):
                    self.progress.emit(min(1.0, (base + f * n) / total))

                dec = seleccion.run(folder, rf, set(), self.status.emit, lambda: self._stop, prog,
                                    bad_name=DIR_NAME, only=names, exts=EXTS)
                hechas += n
                self.progress.emit(hechas / total)
                res["carpetas"].append((str(folder), n - len(dec), len(dec)))
                res["buenas"] += n - len(dec)
                res["descartadas"] += len(dec)
                res["motivos"].update(dec)
            res["segundos"] = time.monotonic() - t0
            self.finished_cull.emit(res, "")
        except Exception as e:  # noqa: BLE001
            res["segundos"] = time.monotonic() - t0
            self.finished_cull.emit(res, str(e).splitlines()[0][:200] if str(e) else type(e).__name__)


def only_selection(off: Iterable[int], sel_ok: bool) -> bool:
    """¿Está puesto «solo Selección IA»? (Selección encendida y DxO apagado: lo demás no se puede hacer sin DNG)."""
    off = set(off)
    return sel_ok and core.STEP_SEL not in off and core.STEP_DXO in off
