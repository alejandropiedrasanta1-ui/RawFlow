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
from collections.abc import Iterable

from PySide6.QtCore import QThread, Signal

from rawflow import core

DIR_NAME = "Descartadas"
# (7-dic-2026) «no funciona»: la carpeta arrastrada eran «FOTOS FINALES» (596 JPG/JPEG, ningún RAW) y no se miraba nada.
# Aquí también se analizan los JPEG (el evento normal sigue siendo solo de RAW).
EXTS = frozenset(core.RAW_EXTENSIONS) | {".jpg", ".jpeg"}
SKIP_DIRS = {DIR_NAME.lower(), core.BAD_SUBFOLDER.lower()}     # lo ya apartado no se vuelve a mirar


def groups(dropped: dict[str, list[str]]) -> dict[Path, set]:
    """Carpeta → nombres de los RAW a analizar en ella. Carpetas arrastradas: todos sus RAW, subcarpeta por
    subcarpeta; fotos sueltas: solo esas, en su carpeta."""
    out: dict[Path, set] = {}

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


def count(dropped: dict[str, list[str]]) -> int:
    return sum(len(v) for v in groups(dropped).values())


class CullWorker(QThread):
    """Selección IA en el sitio, carpeta por carpeta. finished_cull: (resumen, error)."""
    status = Signal(str)
    progress = Signal(float)
    finished_cull = Signal(dict, str)
    begin = Signal(int, str)            # (7-dic-2026) cuántas fotos y de qué carpeta, para la animación
    seen = Signal(str, bytes, list)     # una foto ya mirada: nombre, miniatura JPEG y sus caras [(x, y, w, h) de 0 a 1]
    grande = Signal(str, bytes, list)   # (1-ene-2027) lo mismo, para verla en grande: una cada GRANDE_CADA s, no todas

    def __init__(self, dropped: dict[str, list[str]], parent=None):
        super().__init__(parent)
        self.dropped = {k: list(v) for k, v in dropped.items()}
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        from rawflow import seleccion
        res = {"carpetas": [], "buenas": 0, "descartadas": 0, "motivos": {}, "segundos": 0.0}
        t0 = time.monotonic()
        try:
            motor = seleccion.engine()
            if not motor:
                raise RuntimeError("La Selección IA no está disponible en este equipo.")
            rf = None
            if motor == "mac":
                from rawflow.imagen_ui import _rfui
                rf = _rfui()
            work = sorted(groups(self.dropped).items(), key=lambda kv: str(kv[0]).lower())
            total = sum(len(v) for _, v in work) or 1
            self.begin.emit(total, work[0][0].name if len(work) == 1 else f"{len(work)} carpetas")
            self._hook_on(motor)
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
        finally:
            self._hook_off()

    THUMB = 420                         # px del lado mayor de la miniatura (la foto grande de la animación)
    GRANDE, GRANDE_CADA = 1100, 1.2     # la de la interfaz nueva ocupa media pantalla: con 420 se veía blanda (y todas a 1100 serían cientos de MB)

    def _hook_on(self, motor: str) -> None:
        """Windows: el análisis ya abre cada foto; aquí se saca una miniatura de ella (sin leerla otra vez)."""
        if motor != "win":
            return
        from rawflow import seleccion_win as W

        ult = [0.0]

        def mini(img, lado: int) -> bytes:
            import cv2
            h, w = img.shape[:2]
            k = min(1.0, lado / max(h, w))
            small = cv2.resize(img, (max(1, int(w * k)), max(1, int(h * k))), interpolation=cv2.INTER_AREA) if k < 1 else img
            ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 82])
            return buf.tobytes() if ok else b""

        def hook(path, img, caras):
            boxes = [(float(c.get("x", 0)), float(c.get("y", 0)), float(c.get("w", 0)), float(c.get("h", 0)))
                     for c in caras]
            if time.monotonic() - ult[0] >= self.GRANDE_CADA:
                ult[0] = time.monotonic()
                self.grande.emit(Path(path).name, mini(img, self.GRANDE), boxes)
            self.seen.emit(Path(path).name, mini(img, self.THUMB), boxes)

        W.ON_IMAGE[0] = hook

    @staticmethod
    def _hook_off() -> None:
        import sys
        mod = sys.modules.get("rawflow.seleccion_win")
        if mod is not None:
            mod.ON_IMAGE[0] = None


def only_selection(off: Iterable[int], sel_ok: bool) -> bool:
    """¿Está puesto «solo Selección IA»? (Selección encendida y DxO apagado: lo demás no se puede hacer sin DNG)."""
    off = set(off)
    return sel_ok and core.STEP_SEL not in off and core.STEP_DXO in off
