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
# Solo cuenta al instalar o actualizar el motor: el que ya está no se rehace (MOTOR_WIN no cambia).
UV_VER_WIN = "0.14.0"
UV_URL_WIN = f"https://github.com/astral-sh/uv/releases/download/{UV_VER_WIN}/uv-x86_64-pc-windows-msvc.zip"
# (17-dic-2026, el usuario: «actualiza las librerías y todo lo nuevo y Python el más nuevo») PyTorch 2.16 con CUDA
# 13.2 (el índice cu128 se quedó en la 2.11): trae las RTX 50 (Blackwell, sm_120); pide un controlador NVIDIA 595 o
# más nuevo (el del PC de RawFlow: 621, CUDA 13.5)
TORCH_INDEX_WIN = "https://download.pytorch.org/whl/cu132"
TORCH_WIN = "torch>=2.16"
PY_VER = "3.14"            # (todo lo de PAQUETES tiene paquete hecho para 3.14 en el Mac)
PY_VER_WIN = "3.15"        # (17-dic-2026) el Python más nuevo: PyTorch 2.16 ya trae paquete para 3.15 en Windows
# Las de transformers y tokenizers, fijas: con las que se midió todo (en el Mac, las de antes: allí no se ha probado)
PAQUETES = ["torch>=2.9", "transformers==5.24.1", "tokenizers==0.23.3", "safetensors", "numpy",
            "opencv-python-headless", "huggingface_hub", "psutil",
            "accelerate"]   # (11-dic-2026) sin él Gemma no carga en Windows («device_map requires accelerate»)
PAQUETES_WIN = ["transformers==5.27.1", "tokenizers==0.23.3"] + PAQUETES[3:]
# Lo que se escribe en «.listo»: si el motor instalado no lo lleva, está viejo y «Actualizar» lo rehace (los modelos se
# quedan). Cambiarlo cuando cambie PY_VER_WIN, TORCH_WIN o PAQUETES_WIN.
MOTOR_WIN = "motor 2: Python 3.15 · PyTorch 2.16 cu132 · transformers 5.27.1"
# (repo, GB que se descargan, archivos): los mismos que busca clip_win._snapshot / gemma_win._modelo
MODELOS = [("openai/clip-vit-large-patch14", 1.6, ["*.json", "*.txt", "model.safetensors"]),
           ("google/siglip2-base-patch16-224", 1.4, ["*.json", "model.safetensors", "tokenizer.model"]),
           ("google/siglip2-large-patch16-384", 3.3, ["*.json", "model.safetensors", "tokenizer.model"]),
           # (15-dic-2026) DINOv2 small (Meta, Apache 2.0, 88 MB): la huella de las repetidas (clip_win.REPO_DINO)
           ("facebook/dinov2-small", 0.09, ["*.json", "model.safetensors"])]
GEMMA = ("google/gemma-4-E4B-it", 14.9, ["*.json", "model.safetensors", "chat_template.jinja"])
PYTHON_GB = 1.2               # lo que ocupa el Python con PyTorch y lo demás
PYTHON_GB_WIN = 5.0           # en Windows, PyTorch con CUDA pesa mucho más (≈4,5 GB)
MIN_RAM_GB = 16               # CLIP + los dos SigLIP ≈ 3,5 GB, con Vision y RawFlow al lado
GEMMA_RAM_GB = 24             # Gemma ≈ 10 GB más (en Windows: 9,6 GB de pico)
MARGEN_DISCO_GB = 5
MAC_MIN = (14, 0)             # PyTorch 2.15 para el Mac pide macOS 14 (y bfloat16 en la GPU, para Gemma)
SIN_NOTICIAS_S = 600.0        # en la selección: tanto sin ninguna respuesta del ayudante = se trabó (Gemma carga ≤ 4 min)


# ---------------------------------------------------------------------------------------------------- dónde
def base() -> Path:
    if WIN:
        from . import carpeta
        return carpeta.grande("IA local")        # (24-dic-2026) en la carpeta elegida al instalar
    return Path.home() / "Library/Application Support/RawFlow/IA local"


def _py_path(carpeta: str = "python") -> Path:
    if WIN:
        return base() / carpeta / "Scripts" / "python.exe"
    return base() / carpeta / "bin" / "python3"


def python() -> str | None:
    """El Python de la IA local, si ya se instaló entero (si la instalación se cortó, no cuenta)."""
    p = _py_path()
    return str(p) if p.exists() and (base() / "python" / ".listo").exists() else None


def viejo() -> bool:
    """(17-dic-2026) ¿El motor instalado es de antes (Windows: otro Python, PyTorch o transformers)? Sigue sirviendo:
    «Actualizar» lo rehace al lado y solo lo cambia si el nuevo quedó bien."""
    if not WIN or python() is None:
        return False
    try:
        return MOTOR_WIN not in (base() / "python" / ".listo").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def _hub() -> Path:
    if WIN:                                      # (11-dic-2026) la suya, no la de Hugging Face que comparten otros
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
    return clip_win._snapshot(nombre, clip_win.ARCHIVOS_DINO if nombre == clip_win.REPO_DINO
                              else clip_win.ARCHIVOS) is not None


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
        r = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, timeout=10,
                           encoding="oem" if WIN else "utf-8", errors="replace",
                           creationflags=0x08000000 if WIN else 0)
        return r.returncode == 0 and "GPU" in (r.stdout or "")
    except (OSError, subprocess.SubprocessError):
        return False


def requisitos(gemma: bool = False, ram: float | None = None, machine: str | None = None,
               mac: tuple | None = None, system: str | None = None, nvidia: bool | None = None) -> str:
    """'' si este equipo puede con la IA local (con Gemma si gemma=True); si no, por qué no."""
    if os.environ.get("RAWFLOW_IA_SIN_REQUISITOS") == "1" and system is None:   # solo la prueba en el Mac de GitHub
        return ""                                                               # (7 GB de memoria)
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
        p = subprocess.Popen(args, stdout=out, stderr=subprocess.STDOUT, env=env)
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
                with z.open(m) as src, open(uv, "wb") as f:
                    shutil.copyfileobj(src, f)
            return uv
        with tarfile.open(tgz) as t:
            m = next((m for m in t.getmembers() if m.isfile() and Path(m.name).name == "uv"), None)
            if m is None:
                raise RuntimeError("el paquete de uv no trae «uv»")
            src = t.extractfile(m)
            uv.parent.mkdir(parents=True, exist_ok=True)
            with open(uv, "wb") as f:
                shutil.copyfileobj(src, f)
        uv.chmod(0o755)
        return uv
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _motor(b: Path, actualizar: bool, log, should_stop) -> None:
    """Instala el Python de la IA local con PyTorch y lo demás. Al actualizar (Windows), lo hace en «python-nuevo» y
    solo si quedó bien (ve la GPU) cambia el viejo por él: si algo falla, la IA local sigue con el de antes."""
    uv = _get_uv(log, should_stop)
    from . import carpeta
    env = dict(carpeta.entorno(), UV_PYTHON_INSTALL_DIR=str(b / "pythons"), UV_CACHE_DIR=str(b / "cache"),
               UV_NO_PROGRESS="1", UV_PYTHON_INSTALL_BIN="0", UV_PYTHON_INSTALL_REGISTRY="0")
    ver = PY_VER_WIN if WIN else PY_VER
    dest = "python-nuevo" if actualizar else "python"
    py = _py_path(dest)
    log(f"IA local: {'actualizando el motor: ' if actualizar else 'instalando '}Python {ver}…")
    try:
        # su PROPIO Python (dentro de «IA local»): si el del sistema o el de Homebrew se actualiza, esto no se rompe
        _run([str(uv), "venv", "--clear", "--managed-python", "--python", ver, str(b / dest)], log, should_stop, env)
        if WIN:                                  # PyTorch con CUDA (el de PyPI, en Windows, solo usa el procesador)
            log("IA local: instalando PyTorch para la tarjeta NVIDIA (≈3 GB)…")
            _run([str(uv), "pip", "install", "--python", str(py), TORCH_WIN, "--index-url", TORCH_INDEX_WIN],
                 log, should_stop, env)
        log("IA local: instalando transformers y OpenCV…" if WIN else
            "IA local: instalando PyTorch, transformers y OpenCV (≈1 GB)…")
        _run([str(uv), "pip", "install", "--python", str(py), *(PAQUETES_WIN if WIN else PAQUETES)],
             log, should_stop, env)
        gpu = "torch.cuda.is_available()" if WIN else "torch.backends.mps.is_available()"
        r = _run([str(py), "-c", "import sys, torch, transformers, cv2, numpy; "
                  f"print(sys.version.split()[0], torch.__version__, transformers.__version__, {gpu})"],
                 log, should_stop, env, timeout=300)
        if WIN and not r.strip().endswith("True"):
            raise RuntimeError(f"PyTorch no ve la tarjeta NVIDIA ({r.strip()}): ¿controlador NVIDIA viejo?")
        log(f"IA local: motor listo (Python, torch, transformers, GPU): {r.strip()}")
        (b / dest / ".listo").write_text(time.strftime("%Y-%m-%d %H:%M") + (f"\n{MOTOR_WIN}\n" if WIN else ""),
                                         encoding="utf-8")
        if actualizar:
            _cambiar_motor(b, log)
        if carpeta.nueva():                      # (que siga arrancando si un día se mueve la carpeta o cambia la letra del disco)
            carpeta.arregla_ia(b)
    except BaseException:
        if actualizar:                           # lo a medias, fuera; el motor de antes no se ha tocado
            shutil.rmtree(b / dest, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(b / "cache", ignore_errors=True)       # los paquetes descargados ya no hacen falta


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
        ver = PY_VER_WIN if WIN else PY_VER
        destino = os.path.normcase(os.path.realpath(home)) if home else ""
        for d in (b / "pythons").iterdir() if home and (b / "pythons").is_dir() else []:
            if (not d.is_dir() or d.name.startswith(".") or d.name.startswith(f"cpython-{ver}")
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
            should_stop: Callable[[], bool] = lambda: False) -> None:
    """Instala lo que falte (el Python y los modelos). Lanza RuntimeError con el motivo si no se puede."""
    why = requisitos(gemma)
    if why:
        raise RuntimeError(why)
    need = size_gb(gemma)
    b = base()
    b.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(b).free / 2**30
    if free < need + MARGEN_DISCO_GB:
        raise RuntimeError(f"hacen falta {need + MARGEN_DISCO_GB:.0f} GB libres en el disco y hay {free:.0f}")
    total = max(need, 0.1)
    hecho = [0.0]

    def avance(gb_extra: float = 0.0):
        progress(min(1.0, (hecho[0] + gb_extra) / total))

    actualizar = viejo()
    if python() is None or actualizar:
        _motor(b, actualizar, log, should_stop)
        hecho[0] += PYTHON_GB
        avance()
    for repo, gb, pats in MODELOS + ([GEMMA] if gemma else []):
        if _model_ok(repo):
            continue
        log(f"IA local: descargando {repo.split('/')[1]} ({gb:.1f} GB)…")
        d = _repo_dir(repo)
        antes = _dir_bytes(d) if d.exists() else 0
        code = ("import sys; from huggingface_hub import snapshot_download; "
                "snapshot_download(sys.argv[1], allow_patterns=sys.argv[2:])")
        from . import carpeta
        env_m = dict(carpeta.entorno(), HF_HUB_CACHE=str(_hub()), HF_HUB_DISABLE_TELEMETRY="1")
        fin = threading.Event()
        err: list[BaseException] = []

        def bajar():
            try:
                _run([str(_py_path()), "-c", code, repo, *pats], log, should_stop, env=env_m, timeout=4 * 3600)
            except BaseException as e:  # noqa: BLE001
                err.append(e)
            finally:
                fin.set()
        threading.Thread(target=bajar, daemon=True, name="ia-mac-modelo").start()
        while not fin.wait(2.0):
            got = (_dir_bytes(d) if d.exists() else 0) - antes
            avance(min(gb, got / 2**30))
        if err:
            raise err[0]
        if not _model_ok(repo):
            raise RuntimeError(f"{repo} no quedó completo (¿se cortó internet?)")
        hecho[0] += gb
        avance()
    log("IA local: lista. " + describe())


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
            env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", PYTHONIOENCODING="utf-8",
                       PYTORCH_ENABLE_MPS_FALLBACK="1")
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
