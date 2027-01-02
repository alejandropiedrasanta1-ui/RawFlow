"""Gemma 4 E4B para la Selección IA en Windows (7-dic-2026, el usuario: «pule más el análisis más profundo, agrega otra
IA local para que analice más las tomas y mejore el análisis de descarte»). Una IA que VE la foto entera y la juzga
como un fotógrafo: ¿se puede entregar o está movida/desenfocada? Corre con el Python y la Gemma 4 E4B de la IA local
de RawFlow (rawflow/ia_mac.py; rawflow/gemma_run.py), en la GPU. Si no está, la Selección IA hace lo mismo que antes.

    g = Gemma.start(log, clip)   # None si no hay Gemma en este equipo (o RAWFLOW_GEMMA=0)
    g.add(i, prep(foto_bgr))     # mientras se miden las fotos (no espera nunca)
    clip.finish()                # (CLIP primero: si Gemma no cabía a su lado, entra ahora)
    res = g.finish()             # {i: {"p": [A…G]}} (vacío si algo falló: nunca para la selección)

La memoria de video manda (medido en la RTX 5070 Ti de 16 GB): Gemma ocupa ≈10 GB y el proceso de CLIP + los dos
SigLIP ≈3,5. En la tarjeta vacía caben juntos y Gemma trabaja a la par (también mientras se copia la memoria), pero con
DaVinci abierto (+3,4 GB) no: entonces Gemma espera su turno y entra cuando CLIP termina (596 fotos: 155 s en vez de
130 s sin Gemma). Si Gemma no cabe ni sola, se sigue sin ella. Nunca se deja que Windows
pase la memoria de video a la RAM: así 596 fotos tardaban más de 15 minutos (ver gemma_run.NECESITA_GB).

Las fotos esperan en PNG (sin pérdida, ≈770 KB): en JPEG, aun al 95 %, Gemma ve los bloques de la compresión como
detalle y deja de ver movidas (1 (101).jpg: 0,98 «borrosa» tal cual o en PNG, 0,07 en JPEG). Pasadas EN_RAM fotos en
espera, las demás esperan en una carpeta temporal del disco (un evento de 3.000 serían 2,3 GB de RAM).

Lo que decide con su opinión está en rawflow/seleccion.py (GEMMA_*). Mide ≈0,3-0,45 s por foto.
"""
from __future__ import annotations

import collections
import json
import os
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from collections.abc import Callable

from . import clip_win

REPO = "models--google--gemma-4-E4B-it"
PATCH, TOKENS, POOL = 16, 280, 3      # los del procesador de Gemma 4 (processor_config.json): 2.520 trozos de 16 px
# (7-dic-2026, «aplica todo», más velocidad) Probado con 140 (la mitad del detalle): las 596 de «28 NOV BODA» en 123 s
# en vez de 184, pero dejaba de ver 5 de las 9 movidas (101, 16, 196, 21, 344). No compensa: se queda en 280.
EN_RAM = 300                          # fotos esperando en la RAM (≈770 KB cada una en PNG); las demás, en el disco
ESPERA_CLIP = 300.0                   # s esperando a que CLIP cargue antes de ver si Gemma cabe a su lado
ESPERA_LISTO = 400.0                  # s para cargar Gemma (en frío, 15 GB desde el disco)
SIN_RESPUESTA = 90.0                  # s sin ninguna foto contestada: Gemma se trabó, se sigue sin lo que falte


def _modelo() -> str | None:
    otra = os.environ.get("RAWFLOW_GEMMA_MODELO", "").strip()
    if otra and os.path.isfile(os.path.join(otra, "model.safetensors")):
        return otra
    return clip_win._snapshot(REPO)


def _script() -> Path | None:
    p = Path(__file__).with_name("gemma_run.py")
    if not p.is_file() and sys.platform == "darwin":     # (5.01) la app del Mac: la copia de ia_mac
        from . import ia_mac
        return ia_mac.script("gemma_run.py")
    return p if p.is_file() else None


def available() -> bool:
    if os.environ.get("RAWFLOW_GEMMA") == "0" or (sys.platform not in ("win32", "darwin")
                                                  and not os.environ.get("RAWFLOW_CLIP_PYTHON")):
        return False
    return bool(clip_win._python() and _modelo() and _script())


def tamano(alto: int, ancho: int) -> tuple:
    """(alto, ancho) al que Gemma 4 lleva una foto (get_aspect_ratio_preserving_size de transformers): lo más grande
    que da ≤ 2.520 trozos de 16 px, múltiplo de 48."""
    import math
    lado = POOL * PATCH
    f = math.sqrt(TOKENS * POOL * POOL * PATCH * PATCH / float(alto * ancho))
    return max(lado, int(f * alto / lado) * lado), max(lado, int(f * ancho / lado) * lado)


def prep(img_bgr) -> bytes | None:
    """La foto como la quiere Gemma, ya de su tamaño (así no la redimensiona ella), en PNG (sin pérdida: ver arriba)
    para que espere en menos sitio. Se hace en el hilo que mide la foto."""
    import cv2
    h, w = img_bgr.shape[:2]
    th, tw = tamano(h, w)
    im = cv2.resize(img_bgr, (tw, th), interpolation=cv2.INTER_AREA if th < h else cv2.INTER_CUBIC)
    ok, b = cv2.imencode(".png", im, [cv2.IMWRITE_PNG_COMPRESSION, 1])
    return b.tobytes() if ok else None


def _rgb(png: bytes):
    import cv2
    import numpy as np
    im = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    return None if im is None else cv2.cvtColor(im, cv2.COLOR_BGR2RGB)


class Gemma:
    def __init__(self, log: Callable[[str], None], clip=None):
        self.log, self.clip = log, clip
        self.res: dict[int, dict] = {}
        self.cola: collections.deque = collections.deque()      # (número, PNG o archivo con el PNG) por mandar
        self.tmp: str | None = None                             # carpeta de las que esperan en el disco
        self.cv = threading.Condition()
        self.cerrado = False             # finish(): ya no llegan más fotos
        self.parado = False              # cancel()
        self.turno = threading.Event()   # CLIP terminó: si Gemma no cabía a su lado, ahora sí
        self.esperan = threading.Event()     # (24-dic-2026) la Selección (paso 3) ya espera por ella: último intento
        self.t_listo: float | None = None    # cuándo terminó de cargar…
        self.t_fin: float | None = None      # …y cuándo acabó
        self.fin = threading.Event()     # el trabajo de Gemma acabó (bien o no)
        self.p: subprocess.Popen | None = None
        self.disp = "?"
        self.aviso = ""
        self.enviadas = 0
        self.cargando = False
        self.t0 = time.monotonic()
        threading.Thread(target=self._trabajar, daemon=True, name="gemma").start()

    @classmethod
    def start(cls, log: Callable[[str], None] = lambda m: None, clip=None) -> Gemma | None:
        if not available():
            return None
        return cls(log, clip)

    # ---- lo que usa seleccion_win
    def add(self, i: int, png) -> None:
        """png: lo de prep(). No espera nunca: la foto queda en la cola hasta que Gemma la pida."""
        if png is None or self.parado:
            return
        with self.cv:
            n = len(self.cola)
        if n >= EN_RAM:
            try:                                     # muchas esperando: al disco
                import tempfile
                if self.tmp is None:
                    self.tmp = tempfile.mkdtemp(prefix="rawflow_gemma_")
                ruta = os.path.join(self.tmp, f"{i}.png")
                with open(ruta, "wb") as f:
                    f.write(png)
                png = ruta
            except OSError:
                pass
        with self.cv:
            self.cola.append((i, png))
            self.cv.notify()

    def hechas(self) -> int:
        return len(self.res)

    def clip_cerrado(self, ultimo: bool = True) -> None:
        """CLIP ya soltó la tarjeta (si Gemma esperaba su turno, entra). `ultimo`=False: aún es el paso de DxO; si ahora
        tampoco cabe, lo intenta otra vez cuando la Selección espere por ella."""
        if ultimo:
            self.esperan.set()
        self.turno.set()

    def no_more(self) -> None:
        """(24-dic-2026) Ya no llegan más fotos: contesta las que le quedan y suelta la tarjeta sin esperar a finish()."""
        with self.cv:
            self.cerrado = True
            self.cv.notify()

    def finish(self, avance: Callable[[int], None] = lambda n: None) -> dict[int, dict]:
        """Espera a que Gemma conteste todas las fotos (mientras sigan llegando respuestas) y la cierra."""
        self.no_more()
        self.esperan.set()
        self.turno.set()
        visto, t_visto = -1, time.monotonic()
        while not self.fin.wait(1.0):
            n = len(self.res)
            if n != visto or self.cargando:          # (cargar en frío puede tardar: eso lo vigila _lanzar)
                if n != visto:
                    try:
                        avance(n)
                    except Exception:  # noqa: BLE001
                        pass
                visto, t_visto = n, time.monotonic()
            elif time.monotonic() - t_visto > SIN_RESPUESTA:
                self.cancel()
        if self.res:
            self.log(f"Selección IA: Gemma ({self.disp}) revisó {len(self.res)} fotos "
                     f"en {clip_win.tardo(self.t0, self.t_listo, self.t_fin)}")
        elif self.aviso:
            self.log(f"Selección IA: Gemma {self.aviso}; sigo sin ella")
        elif not self.parado:
            self.log("Selección IA: Gemma no contestó; sigo sin ella")
        return self.res

    def cancel(self) -> None:
        self.parado = True
        with self.cv:
            self.cola.clear()
            self.cv.notify()
        self.esperan.set()
        self.turno.set()
        p = self.p
        if p is not None:
            try:
                p.kill()
            except Exception:  # noqa: BLE001
                pass

    # ---- por dentro (un hilo)
    def _lanzar(self) -> subprocess.Popen | None:
        """Arranca gemma_run y espera a que cargue: el proceso, o None (no cabe en la GPU, no arrancó…)."""
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
            from . import carpeta
            env = dict(carpeta.entorno(), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", PYTHONIOENCODING="utf-8")
            err = subprocess.DEVNULL
            try:                                     # lo que diga si falla, para revisarlo
                import tempfile
                err = open(os.path.join(tempfile.gettempdir(), "rawflow_gemma.log"), "w", encoding="utf-8")
            except OSError:
                pass
            p = subprocess.Popen([clip_win._python(), "-u", str(_script()), "--modelo", _modelo()]
                                 + (["--cpu"] if os.environ.get("RAWFLOW_IA_CPU") == "1" else []),
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, env=env,
                                 creationflags=flags)
        except Exception as e:  # noqa: BLE001
            self.aviso = f"no arrancó ({type(e).__name__})"
            return None
        self.p = p
        listo = threading.Event()
        cargada = []

        def leer():
            try:
                for line in p.stdout:
                    s = line.decode("utf-8", "replace").strip()
                    if s.startswith("LISTO"):
                        self.t_listo = time.monotonic()
                        self.disp = s[6:] or "?"
                        cargada.append(1)
                        listo.set()
                    elif s.startswith("AVISO "):
                        self.aviso = s[6:]
                    elif s.startswith("{"):
                        try:
                            d = json.loads(s)
                            self.res[int(d.pop("i"))] = d
                        except (ValueError, KeyError):
                            pass
            finally:
                listo.set()
        self.lector = threading.Thread(target=leer, daemon=True, name="gemma-lee")
        self.lector.start()
        t = time.monotonic()
        self.cargando = True
        try:
            while not listo.wait(0.5):
                if self.parado or time.monotonic() - t > ESPERA_LISTO:
                    self.aviso = self.aviso or "tardó demasiado en cargar"
                    p.kill()
                    return None
        finally:
            self.cargando = False
        if not cargada:
            return None                              # se fue sin cargar (AVISO: no cabe en la tarjeta…)
        self.aviso = ""
        return p

    def _trabajar(self) -> None:
        try:
            if self.clip is not None:                # CLIP carga primero (si no, los dos a la vez no caben)
                self.clip.listo.wait(ESPERA_CLIP)
            p = None if self.parado else self._lanzar()
            if p is None and not self.parado and "no cabe" in self.aviso:
                self.turno.wait()                    # no cabe al lado de CLIP: cuando CLIP termine
                if not self.parado:
                    self.log("Selección IA: Gemma entra ahora que CLIP terminó (a la vez no cabían)")
                    ultimo = self.esperan.is_set()
                    p = self._lanzar()
                    if p is None and not ultimo and not self.parado and "no cabe" in self.aviso:
                        self.esperan.wait()          # (24-dic-2026) DxO tiene la tarjeta: en el paso 3 ya la soltó
                        if not self.parado:
                            p = self._lanzar()
            if p is None or self.parado:
                return
            while True:
                with self.cv:
                    while not self.cola and not self.cerrado and not self.parado:
                        self.cv.wait()
                    if self.parado or (not self.cola and self.cerrado):
                        break
                    i, png = self.cola.popleft()
                if isinstance(png, str):                 # esperaba en el disco
                    try:
                        with open(png, "rb") as f:
                            dato = f.read()
                        os.remove(png)
                    except OSError:
                        continue
                    png = dato
                im = _rgb(png)
                if im is None:
                    continue
                h, w = im.shape[:2]
                p.stdin.write(struct.pack("<IHH", i, h, w) + im.tobytes())
                self.enviadas += 1
            try:
                p.stdin.close()
            except Exception:  # noqa: BLE001
                pass
            self.lector.join()                       # contesta lo que le queda y se cierra sola
        except Exception:  # noqa: BLE001  (Gemma se cayó: se sigue con lo que contestó)
            pass
        finally:
            self.t_fin = time.monotonic()
            if self.tmp:
                import shutil
                shutil.rmtree(self.tmp, ignore_errors=True)
            if self.p is not None and self.p.poll() is None:
                try:
                    self.p.kill()
                except Exception:  # noqa: BLE001
                    pass
            self.fin.set()
