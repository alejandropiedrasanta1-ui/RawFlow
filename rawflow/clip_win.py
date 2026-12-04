"""CLIP para la Selección IA en Windows (3-dic-2026, el usuario: «mejora el modelo de selección de fotos, aprovecha las
IAs de Cinema Tráiler»). Usa el CLIP ViT-L/14 que ya tiene este equipo para Tráiler automático / CineCaptions, en la GPU
y con el Python de CineCaptions (rawflow/clip_run.py): no va dentro de RawFlow ni se descarga nada. Si no está, la
Selección IA hace lo mismo que antes.

Le pregunta a cada foto dos cosas que OpenCV no ve bien (umbrales en rawflow/seleccion.py):
  · «borrosa»: ¿está desenfocada o movida? Solo cuenta junto con la nitidez medida (nitz): a 224 px CLIP no distingue
    una foto blanda de una con bokeh, la nitidez sí;
  · «suelo»: ¿es una foto al suelo? (la etiqueta de escena que en el Mac da Vision y en Windows faltaba).
Medido con «30 nov 2026» (917 fotos): CLIP corre a 3,7 ms por foto en la RTX 5070 Ti, a la par que el análisis.

    c = Clip.start(log)        # None si no hay CLIP en este equipo (o RAWFLOW_CLIP=0)
    c.add(i, crop(foto_bgr))   # mientras se miden las fotos (no espera)
    res = c.finish()           # {i: {"borrosa", "suelo"}} (vacío si algo falló: nunca para la selección)
"""
from __future__ import annotations

import json
import os
import queue
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Dict, Optional

LADO = 224
REPO = "models--openai--clip-vit-large-patch14"
ARCHIVOS = ("model.safetensors", "config.json", "tokenizer.json")
ESPERA_FIN = 120.0       # s, al terminar, para las fotos que aún no contestó (normalmente < 2 s)
ESPERA_LISTO = 180.0     # s para cargar CLIP (frío, desde el disco); si no, se sigue sin él


def _python() -> Optional[str]:
    """El Python con PyTorch: RAWFLOW_CLIP_PYTHON, el propio de Tráiler automático o el de CineCaptions."""
    env = os.environ.get("RAWFLOW_CLIP_PYTHON")
    if env:
        return env if os.path.isfile(env) else None
    base = os.environ.get("LOCALAPPDATA", "")
    for p in (os.path.join(base, "TrailerAutomatico", "ia", "motor", "python", "python.exe"),
              os.path.join(base, "CineCaptions", "motor_qwen", "python", "python.exe")):
        if os.path.isfile(p):
            return p
    return None


def _modelo() -> Optional[str]:
    """La carpeta de CLIP L/14: la propia de Tráiler automático o la de la cache de Hugging Face (CineCaptions)."""
    base = os.environ.get("LOCALAPPDATA", "")
    propia = os.path.join(base, "TrailerAutomatico", "ia", "modelos", "clip")
    if all(os.path.exists(os.path.join(propia, f)) for f in ARCHIVOS):
        return propia
    hub = os.environ.get("HF_HUB_CACHE") or os.path.join(
        os.environ.get("HF_HOME") or os.path.join(os.path.expanduser("~"), ".cache", "huggingface"), "hub")
    snaps = os.path.join(hub, REPO, "snapshots")
    try:
        carpetas = sorted((os.path.join(snaps, d) for d in os.listdir(snaps)), key=os.path.getmtime, reverse=True)
    except OSError:
        return None
    return next((c for c in carpetas if all(os.path.exists(os.path.join(c, f)) for f in ARCHIVOS)), None)


def _script() -> Optional[Path]:
    p = Path(__file__).with_name("clip_run.py")
    return p if p.is_file() else None


def available() -> bool:
    if os.environ.get("RAWFLOW_CLIP") == "0" or sys.platform != "win32" and not os.environ.get("RAWFLOW_CLIP_PYTHON"):
        return False
    return bool(_python() and _modelo() and _script())


def crop(img_bgr):
    """El recorte que espera CLIP: lado corto a 224 y el centro, en RGB (uint8)."""
    import cv2
    h, w = img_bgr.shape[:2]
    k = LADO / min(h, w)
    im = cv2.resize(img_bgr, (max(LADO, round(w * k)), max(LADO, round(h * k))),
                    interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    h, w = im.shape[:2]
    y, x = (h - LADO) // 2, (w - LADO) // 2
    return cv2.cvtColor(im[y:y + LADO, x:x + LADO], cv2.COLOR_BGR2RGB)


class Clip:
    def __init__(self, proc: subprocess.Popen, log: Callable[[str], None]):
        self.p, self.log = proc, log
        self.q: "queue.Queue" = queue.Queue()
        self.res: Dict[int, dict] = {}
        self.listo = threading.Event()
        self.ok = True
        self.t0 = time.monotonic()
        threading.Thread(target=self._enviar, daemon=True, name="clip-envia").start()
        self.lector = threading.Thread(target=self._leer, daemon=True, name="clip-lee")
        self.lector.start()

    @classmethod
    def start(cls, log: Callable[[str], None] = lambda m: None) -> Optional["Clip"]:
        if not available():
            return None
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
            env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", PYTHONIOENCODING="utf-8")
            p = subprocess.Popen([_python(), "-u", str(_script()), "--modelo", _modelo()], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, creationflags=flags)
        except Exception as e:  # noqa: BLE001
            log(f"Selección IA: CLIP no arrancó ({type(e).__name__}); sigo sin él")
            return None
        return cls(p, log)

    def add(self, i: int, rgb) -> None:
        """rgb: el recorte de crop() (se prepara en el hilo que mide la foto)."""
        if not self.ok or rgb is None:
            return
        try:
            self.q.put(struct.pack("<I", i) + rgb.tobytes())
        except Exception:  # noqa: BLE001
            pass

    def _enviar(self) -> None:
        try:
            while True:
                b = self.q.get()
                if b is None:
                    break
                self.p.stdin.write(b)
        except Exception:  # noqa: BLE001  (CLIP se cayó: el lector lo nota)
            self.ok = False
        finally:
            try:
                self.p.stdin.close()
            except Exception:  # noqa: BLE001
                pass

    def _leer(self) -> None:
        try:
            for line in self.p.stdout:
                s = line.decode("utf-8", "replace").strip()
                if s.startswith("LISTO"):
                    self.listo.set()
                    self.disp = s[6:]
                elif s.startswith("{"):
                    try:
                        d = json.loads(s)
                        self.res[int(d.pop("i"))] = d
                    except (ValueError, KeyError):
                        pass
        finally:
            self.ok = False
            self.listo.set()

    def finish(self) -> Dict[int, dict]:
        """Espera a que CLIP conteste todas las fotos enviadas y lo cierra (suelta la GPU)."""
        self.q.put(None)
        if not self.listo.wait(ESPERA_LISTO):
            self.log("Selección IA: CLIP tardó demasiado en cargar; sigo sin él")
        self.lector.join(ESPERA_FIN if self.listo.is_set() else 1.0)
        if self.p.poll() is None:
            self.p.kill()
        if self.res:
            self.log(f"Selección IA: CLIP ({getattr(self, 'disp', '?')}) miró {len(self.res)} fotos "
                     f"en {time.monotonic() - self.t0:.0f} s")
        else:
            self.log("Selección IA: CLIP no contestó; sigo sin él")
        return self.res

    def cancel(self) -> None:
        try:
            self.p.kill()
        except Exception:  # noqa: BLE001
            pass
