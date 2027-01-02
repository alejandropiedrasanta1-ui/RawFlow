"""CLIP para la Selección IA en Windows (3-dic-2026, el usuario: «mejora el modelo de selección de fotos, aprovecha las
IAs de Cinema Tráiler»). Desde el 11-dic-2026 («NO PUEDES USAR CINEMA TRAILER, LAS IAS DE ELLOS») usa SOLO la IA
local de RawFlow (rawflow/ia_mac.py, ⚙ › IA local): su Python con PyTorch y su CLIP ViT-L/14, en la GPU
(rawflow/clip_run.py). Si no está, la Selección IA hace lo mismo que antes y lo dice en el registro.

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
from collections.abc import Callable

LADO = 224
REPO = "models--openai--clip-vit-large-patch14"
ARCHIVOS = ("model.safetensors", "config.json", "tokenizer.json")
# (7-dic-2026) SigLIP2 base (el mismo que trae CineCaptions; desde el 11-dic, la copia de RawFlow) para la cara a
# tamaño real; si no está, solo CLIP (como antes)
REPO_SIGLIP = "models--google--siglip2-base-patch16-224"
# (7-dic-2026) SigLIP2 large 384 (descargado aparte, 3,5 GB) mira los OJOS de esa cara («ojos»); si no está, sin él
REPO_SIGLIP_L = "models--google--siglip2-large-patch16-384"
LADO_L = 384
# (15-dic-2026, el usuario: «agrega más IAs locales para ese análisis… repetidas que de verdad lo sean») DINOv2 small
# (facebook, Apache 2.0, 88 MB): la huella de «la misma toma» para las repetidas (ver seleccion.DINO_DUP). Mira la foto
# ENTERA a 224 × 336 (no el recorte central de CLIP). Si no está, las repetidas se deciden con CLIP, como antes.
REPO_DINO = "models--facebook--dinov2-small"
ARCHIVOS_DINO = ("model.safetensors", "config.json")
DINO_CORTO, DINO_LARGO = 224, 336        # múltiplos de 14 (los parches de DINOv2); 3:2 como las cámaras
CARA_MIN_PX = 60        # caras más pequeñas no se mandan (igual que seleccion.BLUR_FACE_PX)
ESPERA_FIN = 120.0       # s, al terminar, para las fotos que aún no contestó (normalmente < 2 s)
ESPERA_LISTO = 300.0     # s para cargar CLIP (frío, desde el disco); si no, se sigue sin él (31-dic-2026: eran 180, y con otra sesión a tope todo iba 4 veces más lento)


def _python() -> str | None:
    """El Python con PyTorch: RAWFLOW_CLIP_PYTHON o la IA local que instala RawFlow (rawflow/ia_mac.py, ⚙ › IA local).
    (11-dic-2026, el usuario: «NO PUEDES USAR CINEMA TRAILER, LAS IAS DE ELLOS») Ya no el de Tráiler ni CineCaptions."""
    env = os.environ.get("RAWFLOW_CLIP_PYTHON")
    if env:
        return env if os.path.isfile(env) else None
    from . import ia_mac
    return ia_mac.python()


def _modelo() -> str | None:
    """La carpeta de CLIP L/14, la que descargó RawFlow (nunca la de Tráiler automático)."""
    return _snapshot(REPO)


def _siglip() -> str | None:
    """La carpeta de SigLIP2 base 224 de la IA local (ver _snapshot: en Windows, solo la de RawFlow), o None."""
    if os.environ.get("RAWFLOW_SIGLIP") == "0":
        return None
    return _snapshot(REPO_SIGLIP)


def _siglip_l() -> str | None:
    """La carpeta de SigLIP2 large 384 de la IA local (ver _snapshot), o None (RAWFLOW_SIGLIP=0 también lo apaga)."""
    if os.environ.get("RAWFLOW_SIGLIP") == "0" or os.environ.get("RAWFLOW_SIGLIP_L") == "0":
        return None
    return _snapshot(REPO_SIGLIP_L)


def _dino() -> str | None:
    """La carpeta de DINOv2 small (la que bajó la IA local de RawFlow), o None (RAWFLOW_DINO=0 también lo apaga)."""
    if os.environ.get("RAWFLOW_DINO") == "0":
        return None
    return _snapshot(REPO_DINO, ARCHIVOS_DINO)


_OJOS: bool | None = None
_DINO: bool | None = None


def ojos_disponible() -> bool:
    """¿Está SigLIP2 large? (se mira una vez: measure_file prepara el recorte a 384 solo si lo está)."""
    global _OJOS
    if _OJOS is None:
        _OJOS = bool(_siglip_l())
    return _OJOS


def dino_disponible() -> bool:
    """¿Está DINOv2? (se mira una vez: la foto entera a 224 × 336 solo se prepara si lo está)."""
    global _DINO
    if _DINO is None:
        _DINO = bool(_dino())
    return _DINO


def hub_propio() -> str:
    """(11-dic-2026) La cache de modelos de RawFlow, aparte de la de Hugging Face: el 11-dic-2026 a la 1:31 PM algo
    vació ~/.cache/huggingface y RawFlow se quedó sin SigLIP2 (caras y ojos) ni Gemma, sin avisar. Aquí no la toca
    ningún otro programa. Misma forma que la de Hugging Face (models--x--y/snapshots/...). (24-dic-2026) En Windows, en la
    carpeta elegida al instalar (carpeta.py)."""
    from . import carpeta
    if sys.platform == "win32" or carpeta.nueva():
        return str(carpeta.grande("modelos"))
    return os.path.join(os.environ.get("LOCALAPPDATA", "") or os.path.expanduser("~"), "RawFlow", "modelos")


def _snapshot(repo: str, archivos: tuple = ARCHIVOS) -> str | None:
    hub = os.environ.get("HF_HUB_CACHE") or os.path.join(
        os.environ.get("HF_HOME") or os.path.join(os.path.expanduser("~"), ".cache", "huggingface"), "hub")
    # SOLO la propia (la de Hugging Face era la de CineCaptions); en un Mac de los de antes, sin carpeta, la IA local baja a la de HF
    from . import carpeta
    for h in ((hub_propio(),) if sys.platform == "win32" or carpeta.nueva() else (hub_propio(), hub)):
        snaps = os.path.join(h, repo, "snapshots")
        try:
            carpetas = sorted((os.path.join(snaps, d) for d in os.listdir(snaps)), key=os.path.getmtime, reverse=True)
        except OSError:
            continue
        c = next((c for c in carpetas if all(os.path.exists(os.path.join(c, f)) for f in archivos)), None)
        if c:
            return c
    return None


def faltan() -> list:
    """(11-dic-2026) Lo que la Selección IA no tiene en este equipo, para decirlo (antes se seguía sin ello, callado)."""
    out = []
    if not _python():
        out.append("el motor de IA")
    if not _modelo():
        out.append("CLIP (suelo, techo, movidas y repetidas)")
    if not _snapshot(REPO_SIGLIP):
        out.append("SigLIP2 (caras movidas)")
    if not _snapshot(REPO_SIGLIP_L):
        out.append("SigLIP2 large (ojos)")
    if not _snapshot(REPO_DINO, ARCHIVOS_DINO):
        out.append("DINOv2 (repetidas)")
    try:
        from . import gemma_win
        if not gemma_win._modelo():
            out.append("Gemma (fotos sin intención)")
    except Exception:  # noqa: BLE001
        pass
    return out


def textos(nombre: str) -> str | None:
    """(24-dic-2026) Dónde guardan los ayudantes las huellas de sus frases (clip_run.py, etiquetas_run.py): junto al motor
    de la IA local, y se van con él si se quita. None: sin guardarlas (se calculan cada vez, como antes)."""
    try:
        from . import core, ia_mac
        d = Path(core.TEST_DIR) if os.environ.get("RAWFLOW_SIN_APPS") == "1" else ia_mac.base()
        return str(d / nombre) if d.is_dir() else None
    except Exception:  # noqa: BLE001
        return None


def _script() -> Path | None:
    p = Path(__file__).with_name("clip_run.py")
    if not p.is_file() and sys.platform == "darwin":     # (5.01) la app del Mac: la copia de ia_mac
        from . import ia_mac
        return ia_mac.script("clip_run.py")
    return p if p.is_file() else None


def available() -> bool:
    if os.environ.get("RAWFLOW_CLIP") == "0" or (sys.platform not in ("win32", "darwin")
                                                 and not os.environ.get("RAWFLOW_CLIP_PYTHON")):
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


def crop_dino(img_bgr):
    """(15-dic-2026) La foto ENTERA para DINOv2: 336 × 224 si es horizontal, 224 × 336 si es vertical, en RGB (uint8).
    Entera y no el centro: dos tomas con otro encuadre o con alguien que entra por un lado ya no son la misma."""
    import cv2
    h, w = img_bgr.shape[:2]
    sz = (DINO_LARGO, DINO_CORTO) if w >= h else (DINO_CORTO, DINO_LARGO)
    return cv2.cvtColor(cv2.resize(img_bgr, sz, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)


def crop_cara(big_bgr, caras, lado: int = LADO):
    """(7-dic-2026) La cara principal MÁS NÍTIDA («nitn») a tamaño real, con un poco de margen, a «lado» (224 para
    SigLIP2 base, 384 para el large: la MISMA zona, solo cambia a qué tamaño se lleva) en RGB; None si no hay ninguna
    de ≥60 px. «big_bgr» es la vista previa grande (en la que se midieron las caras)."""
    import cv2
    from .seleccion import _main_faces
    fs = [f for f in _main_faces({"caras": caras}) if f.get("px", 0) >= CARA_MIN_PX and f.get("nitn", -1) >= 0]
    if not fs:
        return None
    f = max(fs, key=lambda f: f["nitn"])
    H, W = big_bgr.shape[:2]
    s = min(H, W, max(LADO, int(1.3 * f["w"] * W)))
    cx, cy = (f["x"] + f["w"] / 2) * W, (f["y"] + f["h"] / 2) * H
    x0, y0 = int(min(max(0, cx - s / 2), W - s)), int(min(max(0, cy - s / 2), H - s))
    im = big_bgr[y0:y0 + s, x0:x0 + s]
    if s != lado:
        im = cv2.resize(im, (lado, lado), interpolation=cv2.INTER_AREA if s > lado else cv2.INTER_CUBIC)
    return cv2.cvtColor(im, cv2.COLOR_BGR2RGB)


def tardo(t0: float, listo: float | None, fin: float | None) -> str:
    """(24-dic-2026) «12 s (y 19 s en cargar)»: contaba desde que arrancaba hasta que se le preguntaba (en una boda copiada de
    la memoria, «1044 fotos en 3438 s»: todo el paso de DxO, esperando)."""
    fin = fin or time.monotonic()
    return f"{fin - listo:.0f} s (y {listo - t0:.0f} s en cargar)" if listo and listo <= fin else f"{fin - t0:.0f} s"


def _err_tail(f) -> str:
    """(21-dic-2026) La última línea con texto de lo que CLIP escribió al fallar (su error de Python), o ""."""
    try:
        lines = [x.strip() for x in Path(f).read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
        return " ".join(lines[-1].split())[:180] if lines else ""
    except (OSError, TypeError):
        return ""


class Clip:
    errp: str | None = None      # (21-dic-2026) archivo con lo que CLIP escribe al fallar (antes se tiraba)
    cerrado = False              # (24-dic-2026) no_more(): ya no admite fotos
    t_listo: float | None = None     # cuándo terminó de cargar…
    t_fin: float | None = None       # …y cuándo contestó la última

    def __init__(self, proc: subprocess.Popen, log: Callable[[str], None]):
        self.p, self.log = proc, log
        self.q: queue.Queue = queue.Queue()
        self.res: dict[int, dict] = {}
        self.listo = threading.Event()
        self.ok = True
        self.t0 = time.monotonic()
        threading.Thread(target=self._enviar, daemon=True, name="clip-envia").start()
        self.lector = threading.Thread(target=self._leer, daemon=True, name="clip-lee")
        self.lector.start()

    @classmethod
    def start(cls, log: Callable[[str], None] = lambda m: None) -> Clip | None:
        if not available():
            return None
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
            from . import carpeta
            env = dict(carpeta.entorno(), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", PYTHONIOENCODING="utf-8")
            sig, sigl, dino = _siglip(), _siglip_l(), _dino()
            tx = textos("textos_clip.npz")
            args = ([_python(), "-u", str(_script()), "--modelo", _modelo()] + (["--siglip", sig] if sig else [])
                    + (["--textos", tx] if tx else [])
                    + (["--siglip_l", sigl] if sigl else []) + (["--dino", dino] if dino else [])
                    + (["--cpu"] if os.environ.get("RAWFLOW_IA_CPU") == "1" else []))
            import tempfile
            errf = tempfile.NamedTemporaryFile(prefix="rawflow-clip-", suffix=".txt", delete=False)
            try:
                p = subprocess.Popen(args, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=errf, env=env, creationflags=flags)
            finally:
                errf.close()
        except Exception as e:  # noqa: BLE001
            log(f"Selección IA: CLIP no arrancó ({type(e).__name__}: {e}); sigo sin él")
            return None
        c = cls(p, log)
        c.errp = errf.name
        return c

    def _why(self) -> str:
        """« (RuntimeError: CUDA out of memory)» si CLIP dejó un error; si no, ""."""
        t = _err_tail(self.errp) if self.errp else ""
        return f" ({t})" if t else ""

    def _drop_err(self) -> None:
        if self.errp:
            for _ in range(20):                          # (30-dic-2026) su proceso tarda un instante en soltarlo tras cerrar la salida: se quedaba ahí
                try:
                    os.unlink(self.errp)
                    break
                except FileNotFoundError:
                    break
                except OSError:
                    time.sleep(0.05)
            self.errp = None

    def add(self, i: int, rgb) -> None:
        """rgb: el recorte de crop(), o (crop(), crop_cara() o None[, crop_cara(…, LADO_L) o None[, crop_dino() o
        None]]) (se prepara en el hilo que mide la foto)."""
        if not self.ok or rgb is None:
            return
        foto, cara, ojos, entera = (tuple(rgb) + (None, None, None))[:4] if isinstance(rgb, tuple) \
            else (rgb, None, None, None)
        try:
            # (7-dic-2026) bit 1 = sigue la cara a 224 (SigLIP2 base); bit 2 = sigue a 384 (SigLIP2 large, «ojos»)
            # (15-dic-2026) bit 4 = sigue la foto entera para DINOv2 (224 × 336); bit 8 = y es vertical (336 de alto)
            marca = (1 if cara is not None else 0) | (2 if ojos is not None else 0) \
                | (4 if entera is not None else 0) | (8 if entera is not None and entera.shape[0] > entera.shape[1] else 0)
            cola = bytes([marca]) + (cara.tobytes() if cara is not None else b"") + (ojos.tobytes() if ojos is not None else b"") \
                + (entera.tobytes() if entera is not None else b"")
            self.q.put(struct.pack("<I", i) + foto.tobytes() + cola)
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
                    self.t_listo = time.monotonic()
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
            self.t_fin = time.monotonic()
            self.listo.set()

    def no_more(self) -> None:
        """(24-dic-2026) Ya no llegan más fotos: contesta las que le quedan, se cierra solo y suelta la GPU. Lo que dijo
        espera aquí a finish()."""
        self.cerrado = True
        self.q.put(None)

    def wait_closed(self, timeout: float) -> None:
        """Tras no_more(): espera a que se haya cerrado de verdad (la memoria de la tarjeta, libre)."""
        try:
            self.lector.join(timeout)
            self.p.wait(10)
        except Exception:  # noqa: BLE001
            pass

    lenta, por_que = False, ""

    def finish(self, espera: float = 0.0) -> dict[int, dict]:
        """Espera a que CLIP conteste todas las fotos enviadas y lo cierra (suelta la GPU). `espera`: cuánto, si no es lo de siempre."""
        self.cerrado = True
        self.q.put(None)
        if not self.listo.wait(espera or ESPERA_LISTO):
            self.log("Selección IA: CLIP tardó demasiado en cargar; sigo sin él")
        self.lector.join((espera or ESPERA_FIN) if self.listo.is_set() else 1.0)
        crashed = self.p.poll() not in (None, 0)       # (21-dic-2026) se cayó solo (no lo cerramos nosotros)
        self.lenta = self.lector.is_alive() and not self.res     # (31-dic-2026: seguía en ello; no está rota, es que tarda)
        if self.p.poll() is None:
            self.p.kill()
        try:
            self.p.wait(10)                             # (que suelte el archivo de su error)
        except Exception:  # noqa: BLE001
            pass
        if self.res:
            self.log(f"Selección IA: CLIP ({getattr(self, 'disp', '?')}) miró {len(self.res)} fotos "
                     f"en {tardo(self.t0, self.t_listo, self.t_fin)}"
                     + (f"; se cayó antes de terminar{self._why()}" if crashed else ""))
        else:
            self.por_que = self._why()
            self.log(f"Selección IA: CLIP no contestó{self.por_que}; sigo sin él")
        self._drop_err()
        return self.res

    def cancel(self) -> None:
        try:
            self.p.kill()
            self.p.wait(10)
        except Exception:  # noqa: BLE001
            pass
        self._drop_err()
