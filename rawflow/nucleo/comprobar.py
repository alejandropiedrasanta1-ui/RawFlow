"""¿Quedó todo instalado, y funciona? Lo último que hace el instalador, en Windows y en el Mac: «RawFlow --comprobar --avance <archivo>».

(28-dic-2026, el usuario: «pulir el instalador para verificar que tenga todo eso instalado, que funcione en Mac, que funcione en Windows») Cada cosa se
prueba de verdad, no se mira solo si el archivo está: el programa contra la lista que se hizo al compilarlo (un antivirus se lleva una DLL sin decir nada),
que se pueda escribir en su carpeta y que no quede nada suyo fuera, que arranque el Python de la IA y vea la tarjeta, que cada modelo esté entero (lo que
dice su propia cabecera) y que una foto pase por ella. Lo de la IA que no esté bien lo vuelve a bajar «--poner-ia», que mira lo mismo (ia_mac.sano).
Lo que falte de fuera (DxO, Luminar…) se dice, sin darlo por fallo: cada uno se instala aparte."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from rawflow import carpeta

PIEZAS = "piezas.json"                           # {archivo: bytes}, junto al programa (tools/piezas.py, al compilar)
NOMBRES = {"openai/clip-vit-large-patch14": "CLIP", "google/siglip2-base-patch16-224": "SigLIP2 caras", "google/siglip2-large-patch16-384": "SigLIP2 ojos",
           "facebook/dinov2-small": "DINOv2", "google/gemma-4-E4B-it": "Gemma 4"}
OK, AVISO, MAL = "ok", "aviso", "mal"


def _programa() -> tuple[str, str]:
    base = getattr(sys, "_MEIPASS", None)
    if not base:
        return AVISO, "desde el código"
    if carpeta.MAC:
        app = next((p for p in Path(sys.executable).parents if p.suffix == ".app"), None)
        r = subprocess.run(["/usr/bin/codesign", "--verify", "--deep", str(app)], capture_output=True, text=True, timeout=180)
        return (OK, "entero") if r.returncode == 0 else (MAL, "le falta o le cambió algo: " + r.stderr.strip().splitlines()[-1][:120] if r.stderr.strip() else "dañado")
    try:
        piezas = json.loads((Path(base) / PIEZAS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return MAL, "le falta su lista de piezas"
    falta = []
    for n, tam in piezas.items():
        try:
            if (Path(base) / n).stat().st_size != tam:
                falta.append(n)
        except OSError:
            falta.append(n)
    if falta:
        return MAL, f"le {'falta' if len(falta) == 1 else 'faltan'} {len(falta)} de {len(piezas)} piezas ({falta[0]}): ¿el antivirus?"
    return OK, f"{len(piezas)} piezas"


def _en_su_carpeta() -> tuple[str, str]:
    c = carpeta.casa()
    if c is None:
        return AVISO, "RawFlow no está en una carpeta propia"
    for d in (c, carpeta.datos(), carpeta.temporal(), carpeta.eventos()):
        if d is None:
            return AVISO, "los eventos van al Escritorio: esta carpeta está escondida"
        p = d / f".prueba {os.getpid()}"
        try:
            d.mkdir(parents=True, exist_ok=True)
            p.write_text("x", encoding="utf-8")
            p.unlink()
        except OSError as e:
            return MAL, f"no se puede escribir en «{d}» ({e.strerror or e})"
    fuera = [str(de) for de, _ in carpeta._origenes()]
    if fuera:
        return AVISO, f"queda algo fuera: {fuera[0]}"
    return OK, str(c)


BODA_GB = 100            # lo que pide RawFlow para empezar una boda de 800 fotos (SPACE_FACTOR de ui/app.py)


def _sitio() -> list[tuple[str, str, str]]:
    """(31-dic-2026) Los eventos van en esa misma carpeta: si en su disco ya no cabe una boda, se dice ahora y no la noche del evento."""
    d = carpeta.eventos()
    if d is None:
        return []
    libre = shutil.disk_usage(d if d.is_dir() else d.anchor).free / 2**30
    return [(AVISO, "Sitio para tus eventos", f"quedan {libre:.0f} GB y una boda pide unos {BODA_GB}")] if libre < BODA_GB else []


def _seleccion() -> tuple[str, str]:
    """La parte de la Selección que va dentro del programa: OpenCV y sus modelos (en el Mac, además, Vision)."""
    from rawflow import seleccion
    motor = seleccion.engine()
    if not motor:
        return MAL, "no arranca"
    if motor == "win":
        from rawflow import seleccion_win
        seleccion_win.Engine()
    return OK, "lista"


def _ia() -> list[tuple[str, str, str]]:
    """[(estado, nombre, detalle)]: el motor y cada modelo. Vacía si este equipo no puede con ella."""
    from rawflow import ia_mac
    no = ia_mac.requisitos(False)
    if no:
        return [(AVISO, "La IA local", no)]
    out: list[tuple[str, str, str]] = []
    if ia_mac.python() is None:
        out.append((MAL, "El motor de la IA", "sin instalar"))
    else:
        bien, dice = ia_mac.motor_vivo()
        out.append((OK if bien else MAL, "El motor de la IA", dice))
    for repo, _gb, _p in ia_mac.MODELOS + ([ia_mac.GEMMA] if ia_mac.gemma_cabe() else []):
        n = NOMBRES.get(repo, repo)
        if not ia_mac._repo_dir(repo).exists():
            out.append((MAL, n, "sin descargar"))
        else:
            out.append((OK, n, "entero") if ia_mac._model_ok(repo) else (MAL, n, "a medias o dañado"))
    return out


ESPERA_IA = 420.0        # s. Un Mac de GitHub, sin tarjeta gráfica: 118 s una vez y más de 180 la siguiente


def _mira_una_foto() -> tuple[str, str]:
    """Una foto de muestra por la IA, de principio a fin: arranca su Python, carga los modelos y contesta. (31-dic-2026) Que tarde no es que
    esté rota: el instalador decía «no quedó bien, ábrelo otra vez y lo repara», y no había nada que reparar."""
    import cv2
    import numpy as np

    from rawflow import RAIZ, clip_win
    im = cv2.imdecode(np.fromfile(str(RAIZ / "fondo" / "01.jpg"), np.uint8), cv2.IMREAD_COLOR)
    if im is None:
        return AVISO, "sin foto de muestra"
    t = time.monotonic()
    c = clip_win.Clip.start()
    if c is None:
        return MAL, "no arranca"
    c.add(0, clip_win.crop(im))
    r = c.finish(ESPERA_IA).get(0)
    if not r:
        return (AVISO, f"tarda más de {ESPERA_IA / 60:.0f} min en este equipo") if c.lenta else (MAL, "no contestó" + c.por_que)
    return OK, f"contestó en {time.monotonic() - t:.0f} s"


def _programas() -> tuple[str, str]:
    from rawflow import programas
    f = programas.missing()
    return (OK, "todos") if not f else (AVISO, "aún falta instalar " + ", ".join(f))


def todo(dice: Callable[[int, int, str], None] = lambda i, n, t: None, sin_ia: bool = False) -> list[tuple[str, str, str]]:
    """[(«ok» | «aviso» | «mal», qué, detalle)]. Nunca lanza: lo que falle al mirarlo cuenta como mal. `sin_ia`: se dejó para después (o no cabe)."""
    out: list[tuple[str, str, str]] = []

    def una(que: str, fn) -> None:
        try:
            r = fn()
        except Exception as e:  # noqa: BLE001
            r = (MAL, str(e).strip().splitlines()[0][:140] if str(e).strip() else type(e).__name__)
        out.extend(r if isinstance(r, list) else [(r[0], que, r[1])])
    pasos = [("El programa", _programa), ("Todo en su carpeta", _en_su_carpeta), ("El sitio libre", _sitio), ("La Selección", _seleccion),
             ("La IA local", (lambda: (AVISO, "para después")) if sin_ia else _ia),
             ("La IA mira una foto", _mira_una_foto), ("Los programas que usa", _programas)]
    antes_ia = 0
    for i, (que, fn) in enumerate(pasos):
        dice(i, len(pasos), que)
        if que == "La IA local":
            antes_ia = len(out)
        if fn is _mira_una_foto and any(e == MAL or q == "La IA local" for e, q, _ in out[antes_ia:]):
            continue                                     # (sin la IA entera no hay nada que probar)
        una(que, fn)
    dice(len(pasos), len(pasos), "")
    return out


def main(argv: list[str]) -> int:
    """En el archivo de --avance (UTF-8), «0 a 1000|qué mira» y al acabar «fin|» y la lista en JSON. 0 = todo bien (los avisos no son fallos)."""
    f = argv[argv.index("--avance") + 1] if "--avance" in argv and argv.index("--avance") + 1 < len(argv) else ""

    def escribe(t: str) -> None:
        for _ in range(20 if t.startswith("fin|") else 1):
            try:
                if f:
                    with open(f + ".tmp", "w", encoding="utf-8") as h:
                        h.write(t)
                    os.replace(f + ".tmp", f)
                return
            except OSError:                              # (el instalador lo está leyendo)
                time.sleep(0.1)
    r = todo(lambda i, n, que: escribe(f"{i * 1000 // n}|{que}"), "--sin-ia" in argv)
    linea = json.dumps(r, ensure_ascii=False)
    try:
        with open(carpeta.datos() / "comprobacion.log", "a", encoding="utf-8") as h:
            h.write(time.strftime("%Y-%m-%d %H:%M:%S\n") + "".join(f"  {'✓' if e == OK else '·' if e == AVISO else '✗'} {q}: {d}\n" for e, q, d in r))
    except OSError:
        pass
    escribe("fin|" + linea)
    if not f:
        print(linea)
    return 1 if any(e == MAL for e, _q, _d in r) else 0
