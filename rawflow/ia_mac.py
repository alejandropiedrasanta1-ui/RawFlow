"""IA local de la Selección en el Mac: CLIP, los dos SigLIP2 y Gemma 4, como en Windows (10-dic-2026, el usuario:
«que tenga lo mismo que en Windows, que no le falte ninguna función» y «sí, llévalos»).

Al principio, en Windows esas IAs corrían con el Python de CineCaptions y sus modelos (desde el 11-dic-2026 no: ver
el último párrafo). En el Mac no hay nada de eso, así que RawFlow lo instala él cuando se pide (⚙ › «IA local», nunca
solo; desde la 5.33, 18-dic-2026, ese botón ya no está en el menú):
  · un Python propio con PyTorch (la GPU del Mac: «mps»), transformers, OpenCV y numpy en
    ~/Library/Application Support/RawFlow/IA local (con uv, de astral.sh);
  · los modelos en la cache de Hugging Face (~/.cache/huggingface/hub), los MISMOS que en Windows:
    CLIP L/14 (1,6 GB), SigLIP2 base (1,4 GB), SigLIP2 large 384 (3,3 GB), DINOv2 small (88 MB, desde el 15-dic-2026:
    las repetidas) y, si se elige, Gemma 4 E4B (14,9 GB).
Hace falta un Mac con chip Apple (M1 o posterior) y macOS 14; Gemma, además, 24 GB de memoria o más.

En la Selección (seleccion.analyze, en el Mac) cada foto, según la va midiendo Vision, se manda a ia_mac_run.py (con
ese Python): lee la misma vista previa que Windows, mide la nitidez como Windows («nitz» y la «nitn» de cada cara que
vio Vision) y pasa las fotos a CLIP y Gemma con el MISMO código que en Windows (clip_win, gemma_win). Así las reglas
de seleccion.py, calibradas en Windows con esas medidas, valen igual. Si algo falla, la selección sigue sin ellas.
Este módulo no importa nada que no venga con Python: también lo usa la app del Mac, que no lleva numpy ni OpenCV.

(11-dic-2026, el usuario: «NO PUEDES USAR CINEMA TRAILER, LAS IAS DE ELLOS») En Windows también: RawFlow instala su
propio Python (PyTorch con CUDA, para la NVIDIA) en «IA local» y sus modelos en «modelos» (clip_win.hub_propio), las dos en
la carpeta de RawFlow (carpeta.py; hasta la 5.44, en %LOCALAPPDATA%/RawFlow). Ya no usa el Python ni los modelos de Tráiler automático ni de
CineCaptions: ese día la cache de Hugging Face que compartían se vació y la Selección se quedó sin SigLIP2 ni Gemma.

(28-dic-2026, el usuario: «pule el instalador para que lo descargue») En Windows la baja el INSTALADOR, con el programa ya en su
sitio: «RawFlow.exe --poner-ia» (poner), de las páginas oficiales de Astral, PyTorch, PyPI y Hugging Face. Se puede dejar para
después y, si se corta, al abrir otra vez el instalador sigue donde iba.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from pathlib import Path
from collections.abc import Callable

UV_URL = "https://github.com/astral-sh/uv/releases/latest/download/uv-aarch64-apple-darwin.tar.gz"
WIN = sys.platform == "win32"
# fijo: la 0.13.14 (10-dic-2026) no instalaba Python en Windows («Missing expected target directory for Python minor
# version link»); la 0.9.5 sí, pero no conoce Python 3.15. (17-dic-2026) La 0.13.17 ya lo instala bien (probado ese día
# en el PC de RawFlow: Python 3.15.3 en 2,6 min). Va en su propio archivo (uv-<versión>.exe): el uv.exe viejo no sirve.
# (20-dic-2026, el usuario: «actualiza todas las librerías») La 0.14.0 (17-dic; caché por contenido y certificados del
# sistema): probada en el PC de RawFlow en una carpeta aparte con lo mismo que _motor: Python 3.15.3, torch 2.16.0+cu132
# y transformers 5.27.1 en 131 s, la GPU vista (RTX 5070 Ti) y el mismo enlace «cpython-3.15» → «cpython-3.15.3».
# Solo cuenta al instalar o actualizar el motor: el que ya está no se rehace (MOTOR no cambia).
UV_VER_WIN = "0.14.0"
UV_URL_WIN = f"https://github.com/astral-sh/uv/releases/download/{UV_VER_WIN}/uv-x86_64-pc-windows-msvc.zip"
# (17-dic-2026, el usuario: «actualiza las librerías y todo lo nuevo y Python el más nuevo») PyTorch 2.16 con CUDA
# 13.2 (el índice cu128 se quedó en la 2.11): trae las RTX 50 (Blackwell, sm_120); pide un controlador NVIDIA 595 o
# más nuevo (el del PC de RawFlow: 621, CUDA 13.5)
TORCH_INDEX_WIN = "https://download.pytorch.org/whl/cu132"
TORCH = "torch>=2.16"      # (en Windows, del índice de arriba; en el Mac, el de PyPI, que ya usa la GPU de Apple)
PY_VER = "3.15"            # (17-dic-2026) el Python más nuevo. (31-dic-2026, «todo lo más moderno») también en el Mac: iba por el 3.14
# transformers y tokenizers, fijas: con las que se midió todo (tokenizers 1.0 no: transformers 5.27 pide menos de la 0.24)
PAQUETES = ["transformers==5.27.1", "tokenizers==0.23.3", "safetensors", "numpy", "opencv-python-headless", "huggingface_hub", "psutil",
            "accelerate"]   # (11-dic-2026) sin él Gemma no carga en Windows («device_map requires accelerate»)
# Lo que se escribe en «.listo»: si el motor instalado no lo lleva, está viejo y «Actualizar» lo rehace (los modelos se
# quedan). Cambiarlo cuando cambie PY_VER, TORCH o PAQUETES.
MOTOR = ("motor 2: Python 3.15 · PyTorch 2.16 cu132 · transformers 5.27.1" if WIN else
         "motor 2: Python 3.15 · PyTorch 2.16 · transformers 5.27.1")
# (repo, GB que se descargan, archivos): los mismos que busca clip_win._snapshot / gemma_win._modelo
MODELOS = [("openai/clip-vit-large-patch14", 1.6, ["*.json", "*.txt", "model.safetensors"]),
           ("google/siglip2-base-patch16-224", 1.4, ["*.json", "model.safetensors", "tokenizer.model"]),
           ("google/siglip2-large-patch16-384", 3.3, ["*.json", "model.safetensors", "tokenizer.model"]),
           # (15-dic-2026) DINOv2 small (Meta, Apache 2.0, 88 MB): la huella de las repetidas (clip_win.REPO_DINO)
           ("facebook/dinov2-small", 0.09, ["*.json", "model.safetensors"])]
GEMMA = ("google/gemma-4-E4B-it", 14.9, ["*.json", "model.safetensors", "chat_template.jinja"])
NOMBRES = {"motor": "Motor", "openai/clip-vit-large-patch14": "CLIP", "google/siglip2-base-patch16-224": "SigLIP2", "google/siglip2-large-patch16-384": "SigLIP2",
           "facebook/dinov2-small": "DINOv2", "google/gemma-4-E4B-it": "Gemma 4"}      # como los enseña el instalador
PYTHON_GB = 1.2               # lo que ocupa el Python con PyTorch y lo demás
PYTHON_GB_WIN = 5.0           # en Windows, PyTorch con CUDA pesa mucho más (≈4,5 GB)
MIN_RAM_GB = 16               # CLIP + los dos SigLIP ≈ 3,5 GB, con Vision y RawFlow al lado
GEMMA_RAM_GB = 24             # Gemma ≈ 10 GB más (en Windows: 9,6 GB de pico)
GEMMA_VRAM_GB = 11.0          # en Windows, lo que tiene que tener la tarjeta para que Gemma quepa (gemma_run.NECESITA_GB, 10, y lo que usa la pantalla)
MARGEN_DISCO_GB = 5
MAC_MIN = (14, 0)             # PyTorch 2.15 para el Mac pide macOS 14 (y bfloat16 en la GPU, para Gemma)
SIN_NOTICIAS_S = 600.0        # en la selección: tanto sin ninguna respuesta del ayudante = se trabó (Gemma carga ≤ 4 min)


# ---------------------------------------------------------------------------------------------------- dónde
def base() -> Path:
    if WIN:
        from . import carpeta
        return carpeta.grande("IA local")        # (24-dic-2026) en la carpeta elegida al instalar
    from . import carpeta
    return carpeta.datos() / "IA local" if carpeta.nueva() else Path.home() / "Library/Application Support/RawFlow/IA local"


def _py_path(carpeta: str = "python") -> Path:
    if WIN:
        return base() / carpeta / "Scripts" / "python.exe"
    return base() / carpeta / "bin" / "python3"


def python() -> str | None:
    """El Python de la IA local, si ya se instaló entero (si la instalación se cortó, no cuenta)."""
    p = _py_path()
    return str(p) if p.exists() and (base() / "python" / ".listo").exists() else None


def viejo() -> bool:
    """(17-dic-2026) ¿El motor instalado es de antes (otro Python, PyTorch o transformers)? Sigue sirviendo:
    «Actualizar» lo rehace al lado y solo lo cambia si el nuevo quedó bien."""
    if python() is None:
        return False
    try:
        return MOTOR not in (base() / "python" / ".listo").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def _suya() -> bool:
    """¿Los modelos van en la carpeta de RawFlow? (28-dic-2026: también en el Mac, si se instaló con carpeta)"""
    from . import carpeta
    return WIN or carpeta.nueva()


def _hub() -> Path:
    if _suya():                                  # (11-dic-2026) la suya, no la de Hugging Face que comparten otros
        from . import clip_win
        return Path(clip_win.hub_propio())
    h = os.environ.get("HF_HUB_CACHE") or os.path.join(
        os.environ.get("HF_HOME") or os.path.join(os.path.expanduser("~"), ".cache", "huggingface"), "hub")
    return Path(h)


def _repo_dir(repo: str) -> Path:
    return _hub() / ("models--" + repo.replace("/", "--"))


def _model_ok(repo: str) -> bool:
    from . import clip_win
    nombre = _repo_dir(repo).name
    d = clip_win._snapshot(nombre, clip_win.ARCHIVOS_DINO if nombre == clip_win.REPO_DINO else clip_win.ARCHIVOS)
    return d is not None and pesos_enteros(Path(d) / "model.safetensors")


def pesos_enteros(f: Path) -> bool:
    """(28-dic-2026) ¿Están todos los pesos? Un .safetensors empieza diciendo dónde acaba cada uno: tiene que medir exactamente eso."""
    try:
        with open(f, "rb") as h:
            n = int.from_bytes(h.read(8), "little")
            if not 2 < n < 100_000_000:
                return False
            cab = json.loads(h.read(n))
        return f.stat().st_size == 8 + n + max(v["data_offsets"][1] for k, v in cab.items() if k != "__metadata__")
    except (OSError, ValueError, KeyError, TypeError):
        return False


def motor_vivo() -> tuple[bool, str]:
    """(arranca y ve la tarjeta, qué es o por qué no)."""
    from . import carpeta
    py = _py_path()
    code = ("import sys, torch, transformers, cv2, numpy; print(sys.version.split()[0], '· PyTorch', torch.__version__.split('+')[0], '·',"
            + ("torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'SIN TARJETA')" if WIN else "'GPU de Apple' if torch.backends.mps.is_available() else 'SIN TARJETA')"))
    try:
        r = subprocess.run([str(py), "-c", code], capture_output=True, timeout=180, env=carpeta.entorno(), creationflags=0x08000000 if WIN else 0)
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"no arranca ({type(e).__name__})"
    s = r.stdout.decode("utf-8", "replace").strip()
    if r.returncode != 0 or not s:
        cola = r.stderr.decode("utf-8", "replace").strip().splitlines()
        return False, "no arranca" + (f": {cola[-1][:120]}" if cola else "")
    if "SIN TARJETA" in s and os.environ.get("RAWFLOW_IA_SIN_REQUISITOS") != "1":
        return False, "no ve la tarjeta gráfica: ¿controlador viejo?" if WIN else "no ve la tarjeta gráfica"
    return True, "Python " + s


def gemma_cabe() -> bool:
    """¿Puede este equipo con Gemma? (Windows: la memoria de su tarjeta; Mac: la suya)"""
    return vram_gb() >= GEMMA_VRAM_GB if WIN else not requisitos(True)


def raiz() -> Path | None:
    """La carpeta que contiene el paquete «rawflow» en .py. La app del Mac lleva una copia aparte, en «ia_py» (ver
    build_mac.sh): NO la carpeta de la app, donde psutil y demás están compilados para OTRO Python."""
    here = Path(__file__).resolve().parent
    if (here / "ia_mac_run.py").is_file() and not getattr(sys, "frozen", False):
        return here.parent
    mei = getattr(sys, "_MEIPASS", None)
    if mei and (Path(mei) / "ia_py" / "rawflow" / "ia_mac_run.py").is_file():
        return Path(mei) / "ia_py"
    return None


def script(name: str) -> Path | None:
    """Un .py de esa copia (clip_run.py, gemma_run.py…), o None."""
    r = raiz()
    p = r / "rawflow" / name if r else None
    return p if p is not None and p.is_file() else None


# ---------------------------------------------------------------------------------------------------- qué hay
def ram_gb() -> float:
    try:
        r = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5)
        return int(r.stdout.strip()) / 2**30
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def _mac_version() -> tuple:
    try:
        return tuple(int(x) for x in platform.mac_ver()[0].split(".")[:2])
    except ValueError:
        return (0, 0)


def _nvidia() -> bool:
    """¿Hay una tarjeta NVIDIA con su controlador (nvidia-smi contesta)?"""
    try:
        # (17-dic-2026) con la página de códigos de la consola y «replace»: con «text=True» a secas, Python 3.15 lee
        # en UTF-8 y un acento de la consola tumbaba la lectura (UnicodeDecodeError en fallos.log, salida vacía)
        e = os.environ.get("RAWFLOW_VRAM", "").strip()       # (las pruebas: la misma tarjeta de mentira que en vram_gb)
        if e:
            return float(e) > 0
        r = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, timeout=10,
                           encoding="oem" if WIN else "utf-8", errors="replace",
                           creationflags=0x08000000 if WIN else 0)
        return r.returncode == 0 and "GPU" in (r.stdout or "")
    except (OSError, subprocess.SubprocessError):
        return False


def vram_gb() -> float:
    """La memoria de la tarjeta NVIDIA (la mayor, si hay varias), en GB; 0 si no hay o no contesta. RAWFLOW_VRAM: las pruebas."""
    e = os.environ.get("RAWFLOW_VRAM", "").strip()
    if e:
        return float(e)
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True,
                           timeout=20, encoding="oem" if WIN else "utf-8", errors="replace", creationflags=0x08000000 if WIN else 0)
        return max((int(x) for x in r.stdout.split() if x.isdigit()), default=0) / 1024 if r.returncode == 0 else 0.0
    except (OSError, subprocess.SubprocessError):
        return 0.0


def requisitos(gemma: bool = False, ram: float | None = None, machine: str | None = None,
               mac: tuple | None = None, system: str | None = None, nvidia: bool | None = None) -> str:
    """'' si este equipo puede con la IA local (con Gemma si gemma=True); si no, por qué no."""
    if os.environ.get("RAWFLOW_IA_SIN_REQUISITOS") == "1" and system is None:   # solo la prueba en el Mac de GitHub (7 GB de memoria: sin Gemma)
        return "Gemma no cabe" if gemma and sys.platform == "darwin" and ram_gb() < GEMMA_RAM_GB - 0.5 else ""
    system = system or sys.platform
    if system == "win32":
        if not (_nvidia() if nvidia is None else nvidia):
            return "hace falta una tarjeta NVIDIA (la IA corre en ella)"
        return ""
    if system != "darwin":
        return "solo en el Mac y en Windows"
    if (machine or platform.machine()) != "arm64":
        return "hace falta un Mac con chip Apple (M1 o posterior): en uno con Intel iría demasiado lento"
    mac = mac or _mac_version()
    if mac < MAC_MIN:
        return f"hace falta macOS {MAC_MIN[0]} o más nuevo"
    ram = ram_gb() if ram is None else ram
    if ram and ram < MIN_RAM_GB - 0.5:
        return f"este Mac tiene {ram:.0f} GB de memoria y hacen falta {MIN_RAM_GB}"
    if gemma and ram and ram < GEMMA_RAM_GB - 0.5:
        return f"Gemma necesita un Mac con {GEMMA_RAM_GB} GB de memoria (este tiene {ram:.0f})"
    return ""


def status() -> dict[str, bool]:
    return {"python": python() is not None, "clip": _model_ok(MODELOS[0][0]), "siglip": _model_ok(MODELOS[1][0]),
            "siglip_l": _model_ok(MODELOS[2][0]), "dino": _model_ok(MODELOS[3][0]), "gemma": _model_ok(GEMMA[0])}


def installed() -> bool:
    s = status()
    return s["python"] and s["clip"]


def available() -> bool:
    """¿Se usa en la Selección? (Mac, instalada, y la copia de los .py que corre con su Python)."""
    return sys.platform == "darwin" and os.environ.get("RAWFLOW_CLIP") != "0" and installed() and raiz() is not None


def describe() -> str:
    s = status()
    partes = [n for n, k in (("CLIP", "clip"), ("SigLIP2 base", "siglip"), ("SigLIP2 large", "siglip_l"),
                             ("DINOv2", "dino"), ("Gemma 4", "gemma")) if s[k]]
    if not s["python"]:
        return "No instalada."
    return ("Instalada: " + (", ".join(partes) if partes else "solo el motor (faltan los modelos)") + "."
            + (" Su motor es de antes: «Actualizar» lo pone al día (Python, PyTorch y transformers nuevos)."
               if viejo() else ""))


def size_gb(gemma: bool) -> float:
    s = status()
    gb = 0.0 if s["python"] and not viejo() else (PYTHON_GB_WIN if WIN else PYTHON_GB)
    for (repo, g, _), k in zip(MODELOS, ("clip", "siglip", "siglip_l", "dino")):
        gb += 0.0 if s[k] else g
    if gemma and not s["gemma"]:
        gb += GEMMA[1]
    return gb


# ---------------------------------------------------------------------------------------------------- instalar
class Cancelado(RuntimeError):
    pass


def _run(args: list[str], log, should_stop, env=None, timeout: float = 3600.0) -> str:
    """Corre un comando; lo que escribe se guarda y, si falla, sus últimas líneas van al error."""
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as out:
        # (28-dic-2026) sin su ventana negra: uv y Python son programas de consola, y RawFlow.exe no tiene una
        p = subprocess.Popen(args, stdout=out, stderr=subprocess.STDOUT, env=env, creationflags=0x08000000 if WIN else 0)
        t0 = time.monotonic()
        while p.poll() is None:
            if should_stop():
                p.kill()
                raise Cancelado("Cancelado.")
            if time.monotonic() - t0 > timeout:
                p.kill()
                raise RuntimeError(f"{Path(args[0]).name} tardó más de {timeout / 60:.0f} min")
            time.sleep(0.5)
        out.seek(0)
        txt = out.read()
    if p.returncode != 0:
        cola = " · ".join(ln.strip() for ln in txt.strip().splitlines()[-6:])
        raise RuntimeError(f"{Path(args[0]).name} {args[1] if len(args) > 1 else ''} falló ({p.returncode}): {cola}")
    return txt


def _dir_bytes(p: Path) -> int:
    n = 0
    for dp, _, fs in os.walk(p):
        for f in fs:
            try:
                n += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return n


def _get_uv(log, should_stop) -> Path:
    uv = base() / (f"uv-{UV_VER_WIN}.exe" if WIN else "uv")
    if uv.is_file():
        return uv
    import urllib.request
    log("IA local: descargando uv (el instalador de Python, de astral.sh)…")
    tmp = Path(tempfile.mkdtemp(prefix="rawflow_uv_"))
    try:
        tgz = tmp / ("uv.zip" if WIN else "uv.tar.gz")
        with urllib.request.urlopen(UV_URL_WIN if WIN else UV_URL, timeout=60) as r, open(tgz, "wb") as f:
            while True:
                if should_stop():
                    raise Cancelado("Cancelado.")
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
        if WIN:
            import zipfile
            with zipfile.ZipFile(tgz) as z:
                m = next((m for m in z.namelist() if Path(m).name == "uv.exe"), None)
                if m is None:
                    raise RuntimeError("el paquete de uv no trae «uv.exe»")
                uv.parent.mkdir(parents=True, exist_ok=True)
                nuevo = uv.with_name(uv.name + ".nuevo")       # (con su nombre, solo entero: a medias, ya no se volvía a bajar)
                with z.open(m) as src, open(nuevo, "wb") as f:
                    shutil.copyfileobj(src, f)
            os.replace(nuevo, uv)
            return uv
        with tarfile.open(tgz) as t:
            m = next((m for m in t.getmembers() if m.isfile() and Path(m.name).name == "uv"), None)
            if m is None:
                raise RuntimeError("el paquete de uv no trae «uv»")
            src = t.extractfile(m)
            uv.parent.mkdir(parents=True, exist_ok=True)
            nuevo = uv.with_name(uv.name + ".nuevo")
            with open(nuevo, "wb") as f:
                shutil.copyfileobj(src, f)
        nuevo.chmod(0o755)
        os.replace(nuevo, uv)
        return uv
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# (28-dic-2026) En Windows, los modelos los baja RawFlow, no huggingface_hub: medido ese día, su versión 2.8 empieza de cero un archivo cortado
# (y deja el trozo de antes ocupando sitio). Gemma es UN archivo de 14,9 GB: a 20 MB/s, un corte tiraba hasta doce minutos.
HF = "https://huggingface.co"
TROZO = 32 << 20
CONEXIONES = 6                # medido con 200 Mb/s: 1 → 12 MB/s; 4 → 20; 8 y 16, igual que 4


def _pide(url: str, rango: tuple[int, int] | None = None, timeout: float = 60):
    import urllib.request
    h = {"User-Agent": "RawFlow"}
    if rango:
        h["Range"] = f"bytes={rango[0]}-{rango[1]}"
    return urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout)


def _huella(f: Path, git: bool, should_stop) -> str:
    """El SHA-256 del archivo o, si `git`, la huella con que lo guarda Git (la que da Hugging Face de los pequeños)."""
    import hashlib
    h = hashlib.sha1(b"blob %d\0" % f.stat().st_size) if git else hashlib.sha256()
    with open(f, "rb") as g:
        while b := g.read(8 << 20):
            if should_stop():
                raise Cancelado("Cancelado.")
            h.update(b)
    return h.hexdigest()


def _baja_archivo(url: str, dest: Path, n: int, huella: str, should_stop, suma: Callable[[int], None]) -> None:
    """Un archivo por trozos, con varias conexiones a la vez. Lo que ya bajó queda apuntado en «<archivo>.mapa»: si se corta (o se va la
    luz), la vez siguiente sigue con los que faltan. Con su nombre, solo cuando está entero y su huella es la buena."""
    import errno
    import http.client
    from concurrent.futures.thread import ThreadPoolExecutor
    parte, mapa = dest.with_name(dest.name + ".parte"), dest.with_name(dest.name + ".mapa")
    dest.parent.mkdir(parents=True, exist_ok=True)
    trozos = max(1, -(-n // TROZO))
    hechos: set[int] = set()
    try:
        if parte.stat().st_size == n:
            # (30-dic-2026, auditoría) la última línea, solo si está entera: un corte a mitad dejaba «1» de «12», y lo siguiente se le pegaba detrás
            hechos = {int(x) for x in mapa.read_text(encoding="ascii").rpartition("\n")[0].split() if int(x) < trozos}
            mapa.write_text("".join(f"{i}\n" for i in sorted(hechos)), encoding="ascii")
    except (OSError, ValueError):
        hechos = set()
    if not hechos:
        mapa.unlink(missing_ok=True)
        with open(parte, "wb") as f:
            f.truncate(n)
    largo = lambda i: min(TROZO, n - i * TROZO)          # noqa: E731
    suma(sum(largo(i) for i in hechos))
    candado, corte = threading.Lock(), threading.Event()

    def uno(i: int, f, m) -> None:
        for intento in range(5):
            if corte.is_set() or should_stop():
                raise Cancelado("Cancelado.")
            datos, contado = bytearray(), 0
            try:
                with _pide(url, (i * TROZO, i * TROZO + largo(i) - 1)) as r:
                    if r.status != 206 and trozos > 1:
                        raise OSError(f"connection: el servidor no da trozos ({r.status})")
                    while b := r.read(1 << 20):
                        if corte.is_set() or should_stop():
                            raise Cancelado("Cancelado.")
                        datos += b
                        contado += len(b)
                        suma(len(b))
                if len(datos) != largo(i):
                    raise OSError(f"connection: llegó cortado ({len(datos)} de {largo(i)})")
                with candado:
                    f.seek(i * TROZO)
                    f.write(datos)
                    f.flush()
                    os.fsync(f.fileno())         # (antes de apuntarlo: si se va la luz, lo apuntado está)
                    m.write(f"{i}\n")
                    m.flush()
                return
            except Cancelado:
                raise
            except (OSError, http.client.HTTPException) as e:       # (URLError, tiempo agotado, conexión cortada…)
                suma(-contado)
                if getattr(e, "errno", None) == errno.ENOSPC or getattr(e, "winerror", None) in (39, 112) or intento == 4:
                    raise
                corte.wait(2 ** intento)
    if len(hechos) < trozos and n:
        with open(parte, "r+b") as f, open(mapa, "a", encoding="ascii") as m, ThreadPoolExecutor(CONEXIONES, thread_name_prefix="ia-baja") as ex:
            futs = [ex.submit(uno, i, f, m) for i in range(trozos) if i not in hechos]
            try:
                for x in futs:
                    x.result()
            except BaseException:
                corte.set()
                for x in futs:
                    x.cancel()
                raise
    if huella and _huella(parte, len(huella) == 40, should_stop) != huella:
        parte.unlink(missing_ok=True)            # (dañado: no hay forma de saber qué trozo, se baja otra vez)
        mapa.unlink(missing_ok=True)
        suma(-n)
        raise RuntimeError(f"«{dest.name}» llegó dañado")
    os.replace(parte, dest)
    mapa.unlink(missing_ok=True)


def _bien(f: Path, n: int, huella: str, should_stop) -> bool:
    """¿Ese archivo de un modelo está ya, y bien? Los pequeños, por su huella (un momento); los pesos, por lo que dice su cabecera."""
    try:
        if not f.is_file() or f.stat().st_size != n:
            return False
        return _huella(f, len(huella) == 40, should_stop) == huella if huella and n < 64 << 20 else f.suffix != ".safetensors" or pesos_enteros(f)
    except OSError:
        return False


def _quita_danados(gemma: bool, log) -> None:
    """(30-dic-2026, auditoría) Un disco que falla o un corte de luz dejan archivos de su tamaño, pero llenos de ceros. Al abrir otra vez el instalador
    «para repararlo» se daban por buenos y la IA seguía sin arrancar: fuera, y se vuelven a bajar (solo ellos)."""
    for repo, _gb, _p in MODELOS + ([GEMMA] if gemma else []):
        for f in sorted(_repo_dir(repo).glob("snapshots/*/*")):
            try:
                if f.suffix == ".json":
                    json.loads(f.read_bytes())
                    continue
                if f.name != "model.safetensors" or pesos_enteros(f):
                    continue
            except ValueError:
                pass
            except OSError:
                continue
            log(f"⚠ {repo.split('/')[1]}: «{f.name}» está dañado, lo bajo otra vez")
            for x in {f, f.with_name("config.json")} if f.suffix == ".json" else {f}:       # (sin «config.json», el modelo cuenta como incompleto)
                x.unlink(missing_ok=True)


def _baja_modelo(repo: str, pats: list[str], should_stop, avance: Callable[[float], None]) -> None:
    """Un modelo de Hugging Face a la carpeta de modelos de RawFlow, con la misma forma que su caché (models--x--y/snapshots/<versión>/…).
    `avance`: los GB que ya hay de él."""
    from fnmatch import fnmatch
    d = _repo_dir(repo)
    with _pide(f"{HF}/api/models/{repo}?blobs=true") as r:
        j = json.loads(r.read())
    ver = str(j["sha"])
    lista = [(s["rfilename"], int(s.get("size") or 0), (s.get("lfs") or {}).get("sha256") or s.get("blobId") or "")
             for s in j["siblings"] if any(fnmatch(s["rfilename"], p) for p in pats)]
    for p in (d / "blobs").glob("*.incomplete"):         # (restos de huggingface_hub: no los puede aprovechar nadie)
        p.unlink(missing_ok=True)
    van, candado, ultimo = [0], threading.Lock(), [0.0]

    def suma(n: int) -> None:
        with candado:
            van[0] += n
            if time.monotonic() - ultimo[0] < 1:
                return
            ultimo[0] = time.monotonic()
        avance(van[0] / 2**30)
    for nombre, n, huella in sorted(lista, key=lambda x: x[1]):      # los pesos, al final: con ellos puestos, está entero
        dest = d / "snapshots" / ver / nombre
        if _bien(dest, n, huella, should_stop):
            suma(n)
            continue
        _baja_archivo(f"{HF}/{repo}/resolve/{ver}/{nombre}", dest, n, huella, should_stop, suma)
    (d / "refs").mkdir(exist_ok=True)
    (d / "refs/main").write_text(ver, encoding="ascii")


def _ya_bajado(repo: str) -> float:
    """Los GB que ya hay de un modelo a medias: sus archivos enteros y los trozos apuntados."""
    n = 0
    for p in _repo_dir(repo).glob("snapshots/*/**/*"):
        try:
            if p.suffix == ".mapa":
                n += len(p.read_text(encoding="ascii").split()) * TROZO
            elif p.suffix != ".parte" and p.is_file():
                n += p.stat().st_size
        except OSError:
            pass
    return n / 2**30


def _hub_de_antes() -> Path:
    """Donde bajaba los modelos la IA local del Mac hasta la 5.46: la caché de Hugging Face del usuario, que comparten otros programas."""
    return Path(os.environ.get("HF_HOME") or Path.home() / ".cache/huggingface") / "hub"


def _del_hub_de_antes(repo: str) -> Path | None:
    """La copia entera de un modelo que quedara ahí, o None."""
    fs = sorted((_hub_de_antes() / ("models--" + repo.replace("/", "--"))).glob("snapshots/*/model.safetensors")) if not WIN else []
    return next((f.parent for f in fs if pesos_enteros(f)), None)


def _aprovecha(gemma: bool, log) -> None:
    """(28-dic-2026) En el Mac: lo que ya se bajó a la caché de Hugging Face se copia a la carpeta de RawFlow, en vez de volver a bajarlo. De allí no
    se quita (la usan otros programas); en el mismo disco, macOS no ocupa sitio dos veces (cp -c)."""
    for repo, _gb, _p in MODELOS + ([GEMMA] if gemma else []):
        de = None if _model_ok(repo) else _del_hub_de_antes(repo)
        if de is None:
            continue
        a = _repo_dir(repo) / "snapshots" / de.name
        shutil.rmtree(a, ignore_errors=True)
        a.parent.mkdir(parents=True, exist_ok=True)
        for args in (["/bin/cp", "-cRL"], ["/bin/cp", "-RL"]):       # (-L: allí son enlaces a «blobs»)
            if subprocess.run([*args, str(de), str(a)], capture_output=True).returncode == 0 and _model_ok(repo):
                log(f"IA local: {repo.split('/')[1]} ya estaba en este Mac")
                break
            shutil.rmtree(a, ignore_errors=True)


def _motor(b: Path, actualizar: bool, log, should_stop) -> None:
    """Instala el Python de la IA local con PyTorch y lo demás. Al actualizar, lo hace en «python-nuevo» y
    solo si quedó bien (ve la GPU) cambia el viejo por él: si algo falla, la IA local sigue con el de antes."""
    uv = _get_uv(log, should_stop)
    from . import carpeta
    env = dict(carpeta.entorno(), UV_PYTHON_INSTALL_DIR=str(b / "pythons"), UV_CACHE_DIR=str(b / "cache"),
               UV_NO_PROGRESS="1", UV_PYTHON_INSTALL_BIN="0", UV_PYTHON_INSTALL_REGISTRY="0")
    dest = "python-nuevo" if actualizar else "python"
    py = _py_path(dest)
    log(f"IA local: {'actualizando el motor: ' if actualizar else 'instalando '}Python {PY_VER}…")
    try:
        # su PROPIO Python (dentro de «IA local»): si el del sistema o el de Homebrew se actualiza, esto no se rompe
        _run([str(uv), "venv", "--clear", "--managed-python", "--python", PY_VER, str(b / dest)], log, should_stop, env)
        if WIN:                                  # PyTorch con CUDA (el de PyPI, en Windows, solo usa el procesador)
            log("IA local: instalando PyTorch para la tarjeta NVIDIA (≈3 GB)…")
            _run([str(uv), "pip", "install", "--python", str(py), TORCH, "--index-url", TORCH_INDEX_WIN],
                 log, should_stop, env)
        log("IA local: instalando transformers y OpenCV…" if WIN else
            "IA local: instalando PyTorch, transformers y OpenCV (≈1 GB)…")
        _run([str(uv), "pip", "install", "--python", str(py), *([] if WIN else [TORCH]), *PAQUETES],
             log, should_stop, env)
        gpu = "torch.cuda.is_available()" if WIN else "torch.backends.mps.is_available()"
        r = _run([str(py), "-c", "import sys, torch, transformers, cv2, numpy; "
                  f"print(sys.version.split()[0], torch.__version__, transformers.__version__, {gpu})"],
                 log, should_stop, env, timeout=300)
        if WIN and not r.strip().endswith("True"):
            raise RuntimeError(f"PyTorch no ve la tarjeta NVIDIA ({r.strip()}): ¿controlador NVIDIA viejo?")
        log(f"IA local: motor listo (Python, torch, transformers, GPU): {r.strip()}")
        (b / dest / ".listo").write_text(time.strftime("%Y-%m-%d %H:%M") + f"\n{MOTOR}\n", encoding="utf-8")
        if actualizar:
            _cambiar_motor(b, log)
        if carpeta.nueva():                      # (que siga arrancando si un día se mueve la carpeta o cambia la letra del disco)
            carpeta.arregla_ia(b)
    except BaseException:
        if actualizar:                           # lo a medias, fuera; el motor de antes no se ha tocado
            shutil.rmtree(b / dest, ignore_errors=True)
        raise                                    # (28-dic-2026) «cache» se queda: los paquetes que ya bajaron no se bajan otra vez
    shutil.rmtree(b / "cache", ignore_errors=True)           # los paquetes descargados ya no hacen falta


def _cambiar_motor(b: Path, log) -> None:
    """«python-nuevo» pasa a ser «python». Si el viejo está en uso (una selección corriendo), no se toca nada."""
    viejo_dir = b / "python-viejo"
    shutil.rmtree(viejo_dir, ignore_errors=True)
    try:
        os.replace(b / "python", viejo_dir)
    except OSError as e:
        raise RuntimeError(f"el motor de antes está en uso ({e.strerror}): cierra la Selección IA y vuelve a "
                           "pulsar «Actualizar»") from None
    try:
        os.replace(b / "python-nuevo", b / "python")
    except OSError:
        os.replace(viejo_dir, b / "python")      # se deja como estaba
        raise
    shutil.rmtree(viejo_dir, ignore_errors=True)
    # el Python de antes (pythons/cpython-3.14…) y el uv viejo ya no los usa nadie. OJO (17-dic-2026, pasó en el PC
    # de RawFlow): con uv 0.13 «home» es el ENLACE «cpython-3.15-…» a la carpeta de verdad «cpython-3.15.3-…»; borrar
    # todo lo que no fuera «home» se llevó esa carpeta y el motor nuevo dejó de arrancar. Solo se quita lo de OTRA
    # versión de Python, y nunca el destino de «home».
    try:
        cfg = (b / "python" / "pyvenv.cfg").read_text(encoding="utf-8", errors="replace")
        home = next((ln.split("=", 1)[1].strip() for ln in cfg.splitlines() if ln.startswith("home")), "")
        destino = os.path.normcase(os.path.realpath(home)) if home else ""
        for d in (b / "pythons").iterdir() if home and (b / "pythons").is_dir() else []:
            if (not d.is_dir() or d.name.startswith(".") or d.name.startswith(f"cpython-{PY_VER}")
                    or os.path.normcase(os.path.realpath(d)) == destino or os.path.normcase(str(d)) == os.path.normcase(home)):
                continue
            shutil.rmtree(d, ignore_errors=True)
        for u in b.glob("uv*.exe"):
            if u.name != f"uv-{UV_VER_WIN}.exe":
                u.unlink(missing_ok=True)
    except OSError:
        pass
    log("IA local: motor actualizado (el de antes, quitado).")


def install(gemma: bool, log: Callable[[str], None], progress: Callable[[float], None] = lambda f: None,
            should_stop: Callable[[], bool] = lambda: False, pieza: Callable[[str, float], None] = lambda q, f: None) -> None:
    """Instala lo que falte (el Python y los modelos). Lanza RuntimeError con el motivo si no se puede. `pieza`: cuál va («motor» o el modelo) y cuánto lleva."""
    from . import carpeta
    why = requisitos(gemma)
    if why:
        raise RuntimeError(why)
    need = size_gb(gemma)
    b = base()
    b.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(b).free / 2**30     # (lo que ya bajó de una descarga cortada no se pide otra vez)
    free += sum(min(g, _ya_bajado(r)) for r, g, _ in MODELOS + ([GEMMA] if gemma else []) if not _model_ok(r))
    if free < need + MARGEN_DISCO_GB:
        raise RuntimeError(f"hacen falta {need + MARGEN_DISCO_GB:.0f} GB libres en el disco y hay {free:.0f}")
    total = max(need, 0.1)
    hecho = [0.0]
    motor_gb = PYTHON_GB_WIN if WIN else PYTHON_GB

    ahora = ["motor", motor_gb]

    def avance(gb_extra: float = 0.0):
        pieza(str(ahora[0]), min(1.0, gb_extra / float(ahora[1])))
        progress(min(1.0, (hecho[0] + gb_extra) / total))

    actualizar = viejo()
    if python() is None or actualizar:
        fin = threading.Event()

        def mide(fin=fin):                       # (28-dic-2026) también el motor va diciendo por dónde va: son minutos
            while not fin.wait(1.5):
                avance(min(motor_gb * 0.95, _dir_bytes(b / "cache") / 2**30))
        threading.Thread(target=mide, daemon=True, name="ia-mac-motor").start()
        try:
            _motor(b, actualizar, log, should_stop)
        finally:
            fin.set()
        pieza("motor", 1.0)
        hecho[0] += motor_gb                     # (en Windows se contaba lo del Mac, 1,2 GB: el avance no llegaba al final)
        ahora = ["", 1.0]
        avance()
    for repo, gb, pats in MODELOS + ([GEMMA] if gemma else []):
        if _model_ok(repo):
            continue
        log(f"IA local: descargando {repo.split('/')[1]} ({gb:.1f} GB)…")
        ahora = [repo, gb]
        if _suya():
            _baja_modelo(repo, pats, should_stop, lambda x, gb=gb: avance(min(gb, x)))
            if not _model_ok(repo):
                raise RuntimeError(f"{repo} no quedó completo")
            pieza(repo, 1.0)
            hecho[0] += gb
            ahora = ["", 1.0]
            avance()
            continue
        d = _repo_dir(repo)
        code = ("import sys; from huggingface_hub import snapshot_download; "
                "snapshot_download(sys.argv[1], allow_patterns=sys.argv[2:])")
        env_m = dict(carpeta.entorno(), HF_HUB_CACHE=str(_hub()), HF_HUB_DISABLE_TELEMETRY="1")
        fin = threading.Event()
        err: list[BaseException] = []

        def bajar(repo=repo, code=code, pats=pats, env_m=env_m, err=err, fin=fin):
            try:
                _run([str(_py_path()), "-c", code, repo, *pats], log, should_stop, env=env_m, timeout=4 * 3600)
            except BaseException as e:  # noqa: BLE001
                err.append(e)
            finally:
                fin.set()
        threading.Thread(target=bajar, daemon=True, name="ia-mac-modelo").start()
        while not fin.wait(2.0):
            avance(min(gb, _dir_bytes(d) / 2**30))
        if err:
            raise err[0]
        if not _model_ok(repo):
            raise RuntimeError(f"{repo} no quedó completo (¿se cortó internet?)")
        pieza(repo, 1.0)
        hecho[0] += gb
        ahora = ["", 1.0]
        avance()
    log("IA local: lista. " + describe())


# ---------------------------------------------------------------------------------------------------- lo que llama el instalador
_DE_RED = ("getaddrinfo", "urlopen", "connection", "connect error", "connecterror", "timed out", "timeout", "max retries", "ssl", "dns", "network",
           "error sending request", "localentrynotfound", "offline", "temporary failure", "remotedisconnected", "incompleteread", "se cortó internet",
           "winerror 10", "http error 5", "http error 429")
_LLENO = ("no space left", "os error 112", "winerror 112", "errno 28", "gb libres")


def _porque(e: BaseException) -> tuple[str, str]:
    """(por qué no se pudo, con palabras; de qué es: «red» —vale la pena insistir—, «disco» —no— u «otra» —una vez más—)"""
    t = str(e).strip() or type(e).__name__
    bajo = t.lower()
    if any(x in bajo for x in _LLENO):
        return (t if "GB libres" in t else "se llenó el disco"), "disco"
    if any(x in bajo for x in _DE_RED):
        return "se cortó internet", "red"
    return t.splitlines()[0][:200], "otra"


def _tiempo(s: float) -> str:
    m = round(s / 60)
    return "queda menos de 1 min" if s < 60 else "queda 1 min" if m < 2 else f"quedan unos {m} min" if m < 90 else f"quedan unas {s / 3600:.0f} h"


ESPERAS = (5, 10, 20, 40, 60, 60)                # s entre un intento y el siguiente, si es cosa de internet


def lo_que_lleva(gemma: bool) -> dict[str, float]:
    """Cada parte de la IA («motor» o su modelo) y cuánto hay ya de ella, de 0 a 1."""
    s = status()
    out = {"motor": 1.0 if s["python"] and not viejo() else 0.0}
    for (repo, _g, _p), k in zip(MODELOS + ([GEMMA] if gemma else []), ("clip", "siglip", "siglip_l", "dino", "gemma")):
        out[repo] = 1.0 if s[k] else 0.0
    return out


def por_nombre(lleva: dict[str, float]) -> dict[str, float]:
    """Lo mismo, con el nombre que se enseña (los dos SigLIP2, juntos: cada uno, por lo que pesa)."""
    pesa = {"motor": 1.0, **{r: g for r, g, _p in MODELOS + [GEMMA]}}
    grupos: dict[str, list[str]] = {}
    for q in lleva:
        grupos.setdefault(NOMBRES.get(q, q), []).append(q)
    return {n: sum(lleva[q] * pesa[q] for q in qs) / sum(pesa[q] for q in qs) for n, qs in grupos.items()}


def poner(argv: list[str]) -> int:
    """RawFlow.exe --poner-ia [--avance <archivo>]: baja lo que falte de la IA local a la carpeta de RawFlow. En el archivo (UTF-8), «0 a
    1000|texto|piezas» mientras trabaja (las piezas, «Motor=1000,CLIP=430,…») y al acabar «fin|» y lo que falte, dicho para la persona. Se para si aparece «<archivo>.parar».
    0 = está entera, o este equipo no puede con ella; 1 = queda algo."""
    f = argv[argv.index("--avance") + 1] if "--avance" in argv and argv.index("--avance") + 1 < len(argv) else ""

    def escribe(t: str) -> None:
        if f:
            try:
                with open(f + ".tmp", "w", encoding="utf-8") as h:
                    h.write(t)
                os.replace(f + ".tmp", f)
            except OSError:                      # (el instalador lo está leyendo: la próxima)
                pass

    def acaba(t: str, codigo: int) -> int:
        for _ in range(20):                      # (este sí tiene que llegar)
            escribe("fin|" + t)
            try:
                if not f or open(f, encoding="utf-8").read().startswith("fin|"):
                    break
            except OSError:
                pass
            time.sleep(0.1)
        return codigo

    def apunta(m: str) -> None:
        try:
            from . import carpeta
            with open(carpeta.datos() / "ia_instalacion.log", "a", encoding="utf-8") as h:
                h.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + m + "\n")
        except OSError:
            pass

    def parar() -> bool:
        return bool(f) and os.path.exists(f + ".parar")
    escribe("0|")
    no = requisitos(False)
    if no:
        apunta(f"La IA local no se pone: {no}.")
        return acaba("", 0)
    gemma = gemma_cabe()
    if python() is not None:                     # (28-dic-2026) ¿arranca de verdad? Si no, se pone otra vez; los modelos dañados, igual (_model_ok)
        bien, dice = motor_vivo()
        if not bien and "tarjeta" not in dice:
            apunta(f"⚠ El motor de la IA {dice}: lo pongo de nuevo.")
            (base() / "python" / ".listo").unlink(missing_ok=True)
    if _suya():
        _quita_danados(gemma, apunta)
    if not WIN and _suya():
        escribe("0|Buscando lo que ya tienes…")
        _aprovecha(gemma, apunta)
    total = size_gb(gemma)
    if total <= 0:
        return acaba("", 0)
    apunta(f"Faltan {total:.1f} GB de la IA local ({f'tarjeta de {vram_gb():.0f} GB' if WIN else f'{ram_gb():.0f} GB de memoria'}"
           f"{'' if gemma else ': sin Gemma, no cabría'}).")
    marcas: list[tuple[float, float]] = []       # (cuándo, GB que había): el ritmo de los últimos dos minutos y medio
    va = [0.0]
    lleva = lo_que_lleva(gemma)                  # (1-ene-2027) por partes: 26 GB eran veinte minutos de un solo número

    def piezas() -> str:
        return ",".join(f"{n}={v * 1000:.0f}" for n, v in por_nombre(lleva).items())

    def pieza(q: str, x: float) -> None:
        if q in lleva:
            lleva[q] = max(lleva[q], x)

    def avance(x: float) -> None:
        falta = size_gb_inicio[0]
        va[0] = max(va[0], min(total, total - falta + x * falta))
        t = time.monotonic()
        if marcas and va[0] - marcas[-1][1] > 0.4:       # (de golpe: lo que ya estaba bajado de otro día no dice nada del ritmo)
            marcas.clear()
        marcas.append((t, va[0]))
        while len(marcas) > 2 and t - marcas[0][0] > 150:
            marcas.pop(0)
        dt, dg = t - marcas[0][0], va[0] - marcas[0][1]
        queda = f" · {dg / dt * 1024:.0f} MB/s · {_tiempo((total - va[0]) * dt / dg)}" if dt > 8 and dg > 0.02 else ""
        escribe(f"{va[0] / total * 1000:.0f}|{va[0]:.1f} GB de {total:.1f} GB{queda}|{piezas()}")
    motivo, otras = "", 0
    size_gb_inicio = [total]
    red = 0
    while True:
        try:
            size_gb_inicio[0] = max(size_gb(gemma), 0.01)
            antes = va[0]
            install(gemma, apunta, avance, parar, pieza)
            motivo = ""
            break
        except Cancelado:
            motivo = "la has dejado para después"
            break
        except Exception as e:  # noqa: BLE001
            motivo, clase = _porque(e)
            es_red = clase == "red"
            apunta(f"⚠ {motivo} · {str(e)[:600]}")
            red = 1 if va[0] > antes + 0.05 else red + 1                          # (si bajó algo, vuelta a empezar a contar)
            otras += not es_red
            if (es_red and red > len(ESPERAS)) or otras > 1 or clase == "disco":
                break
            escribe(f"{va[0] / total * 1000:.0f}|{'Se cortó internet. Lo intento otra vez…' if es_red else 'Un momento…'}|{piezas()}")
            marcas.clear()
            fin = time.monotonic() + (ESPERAS[red - 1] if es_red else 3)
            while time.monotonic() < fin and not parar():
                time.sleep(0.25)
            if parar():
                motivo = "la has dejado para después"
                break
    if not motivo:
        # (1-ene-2027, visto en el Mac de GitHub) el instalador mira esto unas siete veces por segundo, y el final llegaba detrás: la última pieza nunca enseñaba su ✓
        for q in lleva:
            lleva[q] = 1.0
        for _ in range(3 if f else 0):
            escribe(f"1000|Ya está la IA.|{piezas()}")
            time.sleep(0.3)
        return acaba("", 0)
    return acaba(f"La IA va por {va[0]:.1f} GB de {total:.1f} GB: {motivo}. Sigue donde iba, ahora o al abrir otra vez este instalador.", 1)


def remove(log: Callable[[str], None] = lambda m: None) -> None:
    """Quita el Python de la IA local y sus modelos (deja libre ese espacio)."""
    shutil.rmtree(base(), ignore_errors=True)
    for repo, _, _ in MODELOS + [GEMMA]:
        shutil.rmtree(_repo_dir(repo), ignore_errors=True)
    try:                                         # quitada a propósito: la Selección no avisa de que «faltan»
        from .seleccion import ia_forget
        ia_forget()
    except Exception:  # noqa: BLE001
        pass
    log("IA local: quitada (el Python y los modelos).")


# ---------------------------------------------------------------------------------------------------- en la selección
class Extra:
    """El ayudante (ia_mac_run.py) mientras Vision mide: add() por foto, finish() al final (lo junta en las filas)."""

    def __init__(self, p: subprocess.Popen, log: Callable[[str], None]):
        self.p, self.log = p, log
        self.ok = True
        self.n = 0
        self.medidas: dict[int, dict] = {}
        self.clip: dict[int, dict] = {}
        self.gemma: dict[int, dict] = {}
        self.gemma_n = 0
        self.t_msg = time.monotonic()
        self.t0 = time.monotonic()
        self.fin = threading.Event()
        self.lock = threading.Lock()
        threading.Thread(target=self._leer, daemon=True, name="ia-mac-lee").start()

    @classmethod
    def start(cls, log: Callable[[str], None] = lambda m: None) -> Extra | None:
        if not available():
            return None
        try:
            from . import carpeta
            env = dict(carpeta.entorno(), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", PYTHONIOENCODING="utf-8", PYTORCH_ENABLE_MPS_FALLBACK="1")
            env.pop("RAWFLOW_CLIP_PYTHON", None)                  # (el ayudante pone el suyo)
            err = subprocess.DEVNULL
            try:
                err = open(os.path.join(tempfile.gettempdir(), "rawflow_ia_mac.log"), "w", encoding="utf-8")
            except OSError:
                pass
            r = raiz()
            p = subprocess.Popen([python(), "-u", str(r / "rawflow" / "ia_mac_run.py"), str(r)],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, env=env,
                                 text=True, encoding="utf-8", errors="replace")
        except Exception as e:  # noqa: BLE001
            log(f"Selección IA: la IA local no arrancó ({type(e).__name__}); sigo sin ella")
            return None
        log("Selección IA: con la IA local del Mac (CLIP" + (" y Gemma" if status()["gemma"]
                                                            and os.environ.get("RAWFLOW_GEMMA") != "0" else "") + ")")
        return cls(p, log)

    def _leer(self) -> None:
        try:
            for line in self.p.stdout:
                self.t_msg = time.monotonic()
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                t = d.pop("t", "")
                i = d.pop("i", None)
                if t == "m" and i is not None:
                    self.medidas[int(i)] = d
                elif t == "clip" and i is not None:
                    self.clip[int(i)] = d
                elif t == "gemma" and i is not None:
                    self.gemma[int(i)] = d
                elif t == "g":
                    self.gemma_n = int(d.get("n", 0))
                elif t == "log":
                    self.log(str(d.get("m", "")))
                elif t == "fin":
                    break
        except Exception:  # noqa: BLE001
            pass
        finally:
            self.ok = False
            self.fin.set()

    def add(self, i: int, path: str, row: dict) -> None:
        if not self.ok:
            return
        caras = [{k: f.get(k) for k in ("x", "y", "w", "h", "px")} for f in row.get("caras", [])
                 if all(isinstance(f.get(k), (int, float)) for k in ("x", "y", "w", "h"))]
        try:
            with self.lock:
                self.p.stdin.write(json.dumps({"i": i, "path": path, "caras": caras}) + "\n")
                self.p.stdin.flush()
            self.n += 1
        except Exception:  # noqa: BLE001  (se cayó: el lector lo nota)
            self.ok = False

    def finish(self, rows: list[dict], should_stop: Callable[[], bool] = lambda: False,
               progress: Callable[[float], None] = lambda f: None) -> int:
        """Espera a que termine (mientras siga contestando) y añade a cada fila lo que vio. Devuelve cuántas."""
        try:
            self.p.stdin.close()
        except Exception:  # noqa: BLE001
            pass
        self.t_msg = time.monotonic()
        while not self.fin.wait(1.0):
            if should_stop():
                self.cancel()
                break
            if time.monotonic() - self.t_msg > SIN_NOTICIAS_S:
                self.log("Selección IA: la IA local dejó de contestar; sigo con lo que dijo")
                self.cancel()
                break
            if self.n:
                progress(min(1.0, max(len(self.clip), self.gemma_n) / self.n))
        if self.p.poll() is None:
            try:
                self.p.wait(5)
            except subprocess.TimeoutExpired:
                self.cancel()
        return self.merge(rows)

    def merge(self, rows: list[dict]) -> int:
        from .seleccion_win import _set_clip, _set_gemma
        n = 0
        for i, row in enumerate(rows):
            m = self.medidas.get(i)
            if m and m.get("error") is None:
                if isinstance(m.get("nitz"), (int, float)):
                    row["nitz"] = m["nitz"]
                nitn = m.get("nitn") or []
                caras = row.get("caras") or []
                for f, v in zip(caras, nitn):
                    if isinstance(v, (int, float)) and v >= 0:
                        f["nitn"] = v
                n += 1
            if i in self.clip:
                _set_clip(row, self.clip[i])
            if i in self.gemma:
                _set_gemma(row, self.gemma[i])
        self.log(f"Selección IA: IA local del Mac: {n} fotos medidas, CLIP {len(self.clip)}, Gemma {len(self.gemma)}, "
                 f"en {time.monotonic() - self.t0:.0f} s")
        return n

    def cancel(self) -> None:
        try:
            self.p.kill()
        except Exception:  # noqa: BLE001
            pass
