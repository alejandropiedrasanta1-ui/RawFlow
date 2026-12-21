"""Lógica sin interfaz: detección de unidades, escaneo de RAW, copia y DxO.

Funciona en macOS, Windows y Linux. No depende de Qt, así que se puede
probar o usar desde la línea de comandos.
"""
from __future__ import annotations

import collections
import datetime as dt
import glob
import os
import platform
import re
import shutil
import string
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

import psutil

SYSTEM = platform.system()  # "Darwin", "Windows", "Linux"

# Pruebas (RAWFLOW_SIN_APPS=1): registro y ajustes en una carpeta temporal propia de esa ejecución, nunca en los de
# verdad (26-nov-2026: al compilar, las pruebas escribían en registro.log y cambiaban la pantalla donde se abre).
TEST_DIR = Path(__import__("tempfile").gettempdir()) / f"RawFlow-pruebas-{os.getpid()}"


def user_settings():
    """Los ajustes de RawFlow (registro de Windows / preferencias del Mac); en pruebas, un .ini temporal. Los mismos
    para la ventana y para el pipeline (4-dic-2026: el pipeline leía los de verdad también en las pruebas)."""
    from PySide6.QtCore import QSettings
    if os.environ.get("RAWFLOW_SIN_APPS") == "1":
        TEST_DIR.mkdir(parents=True, exist_ok=True)
        return QSettings(str(TEST_DIR / "ajustes.ini"), QSettings.Format.IniFormat)
    return QSettings("RawFlow", "RawFlow")


# Leer lo que escriben los programas de consola (tasklist, powercfg, schtasks, PowerShell, nvidia-smi…):
#     subprocess.run([...], capture_output=True, timeout=5, **core.TEXT)
# En Windows escriben en la página de códigos OEM (850 en español), NO en UTF-8. Con Python 3.15 (UTF-8 por defecto),
# «text=True» a secas fallaba al leer «GUID de plan de energía» o «INFORMACIÓN: no hay tareas…»: la salida llegaba
# vacía y el fallo quedaba en fallos.log (30-nov-2026: 105 veces, una cada 30 s; el aviso del plan de energía en
# «Ahorro» no podía salir nunca). «replace»: un carácter raro jamás tumba la lectura.
TEXT = {"text": True, "encoding": "oem" if SYSTEM == "Windows" else "utf-8", "errors": "replace"}

# --------------------------------------------------------------------------
# Formatos RAW de foto (no incluye RAW de video como .braw / .r3d)
# --------------------------------------------------------------------------
RAW_EXTENSIONS = {
    ".dng",                                  # Adobe / Leica / Pentax / móviles
    ".cr2", ".cr3", ".crw",                  # Canon
    ".nef", ".nrw",                          # Nikon
    ".arw", ".srf", ".sr2",                  # Sony
    ".raf",                                  # Fujifilm
    ".orf", ".ori",                          # Olympus / OM System
    ".rw2", ".raw", ".rwl",                  # Panasonic / Leica
    ".pef", ".ptx",                          # Pentax
    ".srw",                                  # Samsung
    ".x3f",                                  # Sigma
    ".3fr", ".fff",                          # Hasselblad
    ".iiq", ".cap", ".eip",                  # Phase One
    ".mos",                                  # Leaf
    ".mef",                                  # Mamiya
    ".mrw",                                  # Minolta
    ".kdc", ".dcr", ".dcs",                  # Kodak
    ".erf",                                  # Epson
    ".gpr",                                  # GoPro
    ".bay",                                  # Casio
    ".k25", ".mdc",                          # Kodak antiguas / Minolta
}

# Lo que DxO PureRAW sabe abrir (se lee de su Info.plist; esta lista es la de PureRAW 6)
PURERAW_EXTENSIONS_DEFAULT = {".3fr", ".arw", ".cr2", ".cr3", ".crw", ".dng", ".fff", ".gpr", ".iiq",
                              ".mrw", ".nef", ".nrw", ".orf", ".ori", ".pef", ".raf", ".rw2", ".rwl", ".srw"}
_DXO_EXT_CACHE: dict = {}


def dxo_extensions(app_path: str = "") -> set:
    """Extensiones RAW que acepta la versión instalada de PureRAW."""
    if app_path in _DXO_EXT_CACHE:
        return _DXO_EXT_CACHE[app_path]
    exts = set()
    try:
        import plistlib
        with open(Path(app_path) / "Contents/Info.plist", "rb") as f:
            info = plistlib.load(f)
        for dt_ in info.get("CFBundleDocumentTypes", []):
            for e in dt_.get("CFBundleTypeExtensions", []):
                e = "." + str(e).lower().lstrip(".")
                if e in RAW_EXTENSIONS:
                    exts.add(e)
    except Exception:  # noqa: BLE001
        pass
    exts = exts or set(PURERAW_EXTENSIONS_DEFAULT)
    _DXO_EXT_CACHE[app_path] = exts
    return exts

# Carpetas que nunca vale la pena recorrer
SKIP_DIRS = {
    ".spotlight-v100", ".trashes", ".fseventsd", ".temporaryitems",
    ".documentrevisions-v100", "system volume information", "$recycle.bin",
    "recycler", ".trash", ".trash-1000", "lost+found",
}


# --------------------------------------------------------------------------
# Unidades
# --------------------------------------------------------------------------
@dataclass
class Drive:
    mountpoint: str
    label: str
    fstype: str
    total: int
    used: int
    removable: bool

    @property
    def key(self) -> str:
        return self.mountpoint


def _win_volume(root: str):
    """Etiqueta y sistema de archivos de una unidad de Windows (API nativa); OSError si no hay nada dentro."""
    import ctypes

    buf = ctypes.create_unicode_buffer(261)
    fs_buf = ctypes.create_unicode_buffer(261)
    if not ctypes.windll.kernel32.GetVolumeInformationW(ctypes.c_wchar_p(root), buf, 261, None, None, None, fs_buf, 261):
        raise OSError(f"sin volumen en {root}")
    return buf.value, fs_buf.value

_WIN_VOL_CACHE: dict = {}                # letra → (etiqueta, sistema de archivos, total, usado) mientras siga puesta
_WIN_BUS_EXTERNOS = {7, 12, 13}          # USB y tarjetas de memoria (SD, MMC); lo interno es SATA=11, NVMe=17, RAID=8…


def _win_probe(root: str):
    """(bus, lista) de una letra de Windows: por dónde está conectado su disco (7=USB, 12=SD, 13=MMC, 11=SATA,
    17=NVMe…; -1 si no se sabe) y si tiene algo dentro (un lector sin tarjeta no). Son dos preguntas al controlador,
    sin leer el disco ni pedir permisos de administrador: se pueden repetir cada segundo sin frenar la memoria."""
    import ctypes
    import struct
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                              wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID,
                                  wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k.CreateFileW("\\\\.\\" + root[:2], 0, 3, None, 3, 0, None)
    if h is None or h == wintypes.HANDLE(-1).value:
        return -1, False
    try:
        bus = -1
        query = struct.pack("<III", 0, 0, 0)                 # StorageDeviceProperty, PropertyStandardQuery
        out = ctypes.create_string_buffer(1024)
        n = wintypes.DWORD(0)
        if k.DeviceIoControl(h, 0x2D1400, query, len(query), out, len(out), ctypes.byref(n), None) and n.value >= 32:
            bus = struct.unpack_from("<I", out.raw, 28)[0]   # STORAGE_DEVICE_DESCRIPTOR.BusType
        lista = bool(k.DeviceIoControl(h, 0x2D0800, None, 0, None, 0, ctypes.byref(n), None))   # CHECK_VERIFY2
        return bus, lista
    finally:
        k.CloseHandle(h)


def _win_bus_type(root: str) -> int:
    return _win_probe(root)[0]

_MAC_INFO_CACHE: dict = {}


def _mac_disk_info(mountpoint: str) -> dict:
    """Consulta diskutil (una vez por volumen) si el disco es interno/extraíble."""
    if mountpoint in _MAC_INFO_CACHE:
        return _MAC_INFO_CACHE[mountpoint]
    info = {}
    try:
        import plistlib
        out = subprocess.run(["diskutil", "info", "-plist", mountpoint],
                             capture_output=True, timeout=5).stdout
        d = plistlib.loads(out)
        bus = str(d.get("BusProtocol", ""))
        info = {
            # .dmg / .iso montados (instaladores, ISOs de máquinas virtuales): no son memorias
            "virtual": bus == "Disk Image" or d.get("VirtualOrPhysical") == "Virtual",
            "internal": bool(d.get("Internal", False)) and d.get("BusProtocol") not in ("USB", "SD"),
            "removable": bool(d.get("RemovableMedia") or d.get("Removable")
                              or d.get("Ejectable") or d.get("BusProtocol") in ("USB", "SD")),
        }
    except Exception:
        pass
    _MAC_INFO_CACHE[mountpoint] = info
    return info


def list_drives() -> List[Drive]:
    """Lista memorias, USB y discos externos (nunca los discos internos del equipo)."""
    if os.environ.get("RAWFLOW_SIN_APPS") == "1":
        # (17-dic-2026) En las pruebas, NUNCA las memorias de verdad: una ventana de prueba vio el disco «BODA» (G:,
        # 499 ARW en FOTOS) como memoria, empezó un evento en el Escritorio real y MOVIÓ 2 fotos del disco (se
        # devolvieron). Las pruebas de memorias usan carpetas suyas o simulan esta función.
        return []
    drives: List[Drive] = []
    seen = set()

    if SYSTEM == "Windows":
        # Todo con la API nativa (ctypes suelta el GIL): psutil.disk_partitions() tarda segundos con algunos discos y,
        # como no lo suelta, congelaba la ventana cada vez que el vigilante miraba las memorias.
        import ctypes
        k = ctypes.windll.kernel32
        sys_drive = os.environ.get("SystemDrive", "C:").upper().rstrip("\\") + "\\"
        mask = k.GetLogicalDrives()
        presentes = set()
        for i, letter in enumerate(string.ascii_uppercase):
            root = f"{letter}:\\"
            if not (mask >> i) & 1 or root == sys_drive:
                continue
            dtype = k.GetDriveTypeW(ctypes.c_wchar_p(root))
            if dtype not in (2, 3):  # red, CD, disco RAM…
                continue
            bus, lista = _win_probe(root)
            if bus not in _WIN_BUS_EXTERNOS and not (bus == -1 and dtype == 2):
                continue  # solo USB y tarjetas: los discos internos de la PC (SATA, NVMe…) ni se tocan
            if not lista:
                continue  # lector sin tarjeta
            try:
                if root not in _WIN_VOL_CACHE:      # etiqueta y tamaños se leen UNA vez por memoria: preguntarlos en
                    u = shutil.disk_usage(root)     # cada vuelta tarda (hasta 1 s en algunas USB) y la frena
                    _WIN_VOL_CACHE[root] = _win_volume(root) + (u.total, u.used)
                label, fstype, total, used = _WIN_VOL_CACHE[root]
            except Exception:
                continue  # aún montándose, o ilegible
            presentes.add(root)
            drives.append(Drive(root, label or f"Disco {root[:2]}", fstype, total, used, dtype == 2))
        for root in [r for r in _WIN_VOL_CACHE if r not in presentes]:
            _WIN_VOL_CACHE.pop(root, None)             # la sacaron: la siguiente puede llamarse distinto
        return drives

    # macOS / Linux
    if SYSTEM == "Darwin":
        prefixes = ("/Volumes/",)
    else:
        prefixes = ("/media/", "/run/media/", "/mnt/")

    for p in psutil.disk_partitions(all=False):
        mp = p.mountpoint
        if not mp.startswith(prefixes) or mp in seen:
            continue
        # "Macintosh HD" en /Volumes suele ser un enlace a "/"
        try:
            if os.path.realpath(mp) == "/":
                continue
        except OSError:
            continue
        seen.add(mp)
        try:
            u = psutil.disk_usage(mp)
        except Exception:
            continue
        removable = p.fstype.lower() in {"msdos", "exfat", "vfat", "fat32", "ntfs", "fuseblk"}
        if SYSTEM == "Darwin":
            info = _mac_disk_info(mp)
            if info.get("virtual") and not (os.environ.get("RAWFLOW_SIMULAR_USB")
                                            and os.path.basename(mp) == os.environ["RAWFLOW_SIMULAR_USB"]):
                continue  # imágenes de disco montadas (UTM.dmg, ISOs…): no son dispositivos
            if info.get("internal") and not info.get("removable"):
                continue  # Recovery, Preboot, particiones del disco interno…
            removable = removable or info.get("removable", False)
        drives.append(Drive(mp, os.path.basename(mp.rstrip("/")) or mp,
                            p.fstype, u.total, u.used, removable))
    return drives


# --------------------------------------------------------------------------
# Escaneo
# --------------------------------------------------------------------------
@dataclass
class RawFile:
    path: str
    size: int
    mtime: float
    drive: str

    @property
    def ext(self) -> str:
        return os.path.splitext(self.path)[1].upper().lstrip(".")


@dataclass
class ScanResult:
    files: List[RawFile] = field(default_factory=list)

    @property
    def total_bytes(self) -> int:
        return sum(f.size for f in self.files)

    def by_format(self) -> collections.Counter:
        return collections.Counter(f.ext for f in self.files)

    def event_date(self) -> Optional[dt.date]:
        """Fecha más frecuente de las fotos (= día del evento)."""
        if not self.files:
            return None
        days = collections.Counter(
            dt.date.fromtimestamp(f.mtime) for f in self.files
        )
        return days.most_common(1)[0][0]

    def date_range(self):
        if not self.files:
            return None, None
        ts = [f.mtime for f in self.files]
        return dt.date.fromtimestamp(min(ts)), dt.date.fromtimestamp(max(ts))


EVENT_DIRS = ("1 original", "2 dngs", "3 imagen ai", "3 jpeg sin imagen", "4 fotos finales", "5 fotos finales luminar",
              "5 presentaci", "6 presentaci", "fotos buenas", "fotos malas",
              "3 fotos finales", "4 presentaci", "5 álbum",
              "2 fotos finales", "3 presentaci", "dngs")         # carpetas de un evento de RawFlow (también las de antes)


def is_event_dir(name: str) -> bool:
    """¿Es una de las carpetas de un evento ya hecho («1 Original», «2 Fotos finales»…)?"""
    import unicodedata
    n = unicodedata.normalize("NFC", name).lower()
    # (14-dic-2026) las de ahora, sin número: el nombre EXACTO (con «original» al principio entraría «Originales»)
    if n in ("original", "fotos finales", "presentación de fotos"):
        return True
    return any(n.startswith(e) for e in EVENT_DIRS)


def source_is_disk(root: str, fstype: str = "carpeta") -> bool:
    """(20-dic-2026, MEJORAS-400 nº 101) ¿Las fotos de `root` vienen de un DISCO (interno: SATA, NVMe…) y no de una
    tarjeta o memoria USB? Las memorias que RawFlow detecta solas son siempre USB o tarjetas; una carpeta arrastrada
    puede estar en cualquiera: se pregunta al controlador por dónde está conectado su disco (sin leerlo)."""
    if fstype != "carpeta":
        return False
    if SYSTEM != "Windows":
        return True                         # Mac: una carpeta arrastrada suele ser de un disco (interno o SSD)
    try:
        bus, _ = _win_probe(str(Path(root).anchor or root))
    except Exception:  # noqa: BLE001
        return False
    return bus not in _WIN_BUS_EXTERNOS and bus != -1


def folder_drive(path) -> "Drive":
    """Una carpeta arrastrada a RawFlow: se trata como una memoria más (pero nunca se expulsa)."""
    p = Path(path)
    return Drive(mountpoint=str(p), label=p.name or str(p), fstype="carpeta", total=0, used=0, removable=False)


def scan_paths(paths, root: str, on_progress: Optional[Callable[[int, int], None]] = None,
               should_stop: Callable[[], bool] = lambda: False) -> List[RawFile]:
    """Fotos arrastradas sueltas (o carpetas): sus RAW, con `root` como su «memoria»."""
    found: List[RawFile] = []
    for x in paths:
        if should_stop():
            break
        if os.path.isdir(x):
            for f in scan_drive(x, None, should_stop, skip_events=True):
                found.append(RawFile(f.path, f.size, f.mtime, root))
        elif os.path.splitext(x)[1].lower() in RAW_EXTENSIONS and not os.path.basename(x).startswith("._"):
            try:
                st = os.stat(x)
            except OSError:
                continue
            if st.st_size:
                found.append(RawFile(str(x), st.st_size, st.st_mtime, root))
        if on_progress:
            on_progress(len(found), len(found))
    return found


def scan_drive(root: str,
               on_progress: Optional[Callable[[int, int], None]] = None,
               should_stop: Callable[[], bool] = lambda: False, skip_events: bool = False) -> List[RawFile]:
    """Recorre una unidad (o una carpeta arrastrada) y devuelve sus archivos RAW. `skip_events`: no entra en las
    carpetas de eventos ya hechos (así arrastrar el Escritorio nunca se lleva las fotos de otros eventos)."""
    # (26-nov-2026) con os.scandir: en Windows el tamaño y la fecha vienen YA en el listado de la carpeta (sin abrir
    # cada foto). Antes, os.walk + os.stat por cada RAW: en una USB, una consulta por foto (≈1-3 ms cada una).
    found: List[RawFile] = []
    visited = 0
    stack = [root]
    while stack:
        if should_stop():
            break
        d = stack.pop()
        try:
            it = os.scandir(d)
        except OSError:
            continue
        subdirs = []
        with it:
            for e in it:
                name = e.name
                try:
                    if e.is_dir(follow_symlinks=False):
                        if (name.lower() not in SKIP_DIRS and not name.startswith(".")
                                and not (skip_events and is_event_dir(name))):
                            subdirs.append(e.path)
                        continue
                except OSError:
                    continue
                visited += 1
                if name.startswith("._"):  # basura de macOS en tarjetas FAT
                    continue
                if os.path.splitext(name)[1].lower() in RAW_EXTENSIONS:
                    try:
                        st = e.stat()
                    except OSError:
                        continue
                    if st.st_size == 0:
                        continue
                    found.append(RawFile(e.path, st.st_size, st.st_mtime, root))
                if on_progress and visited % 200 == 0:
                    on_progress(visited, len(found))
        stack.extend(reversed(sorted(subdirs)))     # mismo orden que antes (carpetas en orden de nombre)
    if on_progress:
        on_progress(visited, len(found))
    return found


# --------------------------------------------------------------------------
# Carpeta del evento
# --------------------------------------------------------------------------
_BAD_CHARS = '<>:"/\\|?*'


def clean_name(text: str) -> str:
    text = "".join("-" if c in _BAD_CHARS else c for c in text).strip(" .")
    return " ".join(text.split())


MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def date_name(d: Optional[dt.date] = None) -> str:
    """19 nov 2026"""
    d = d or dt.date.today()
    return f"{d.day} {MESES[d.month - 1]} {d.year}"


def unique_folder(path: Path) -> Path:
    """Si ya existe una carpeta con ese nombre, devuelve «Nombre 2», «Nombre 3»…"""
    if not path.exists():
        return path
    n = 2
    while (path.parent / f"{path.name} {n}").exists():
        n += 1
    return path.parent / f"{path.name} {n}"


EVENT_GAP = 4 * 3600     # s sin fotos a partir de los que PUEDE ser otro evento (medido 24-nov-2026: dentro de una
#                          boda o unos XV el hueco más largo fue 1,6 h)
EVENT_GAP_SURE = 8 * 3600   # …y a partir de los que SEGURO lo es (pasó la noche: «BODA 14 NOV YO», 9,6 h). Entre 4 y 8 h
#                          es dudoso (iglesia por la mañana y fiesta por la noche, o dos eventos el mismo día): se pregunta
EVENT_MIN = 20           # un grupito de menos fotos (pruebas de cámara…) no es un evento: va con el más cercano


_SHOT_CACHE: dict = {}


def shot_time(f: RawFile) -> float:
    """Hora de la TOMA (EXIF del RAW: solo se lee su cabecera; el CR3 de Canon, desde el 15-dic-2026) o, si no la
    trae, la del archivo. La del archivo no basta: si las fotos se copiaron o tocaron después, es la de ese momento
    («14 NOV ZONA 11 BODA»: tomadas el 13-14 nov, archivos del 16-18)."""
    k = (f.path, f.size, f.mtime)
    if k not in _SHOT_CACHE:
        t = None
        try:
            import mmap
            from . import seleccion_win as _sw          # (lectura del TIFF en Python puro: vale en Mac y Windows)
            with open(f.path, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as m:
                tf = _sw._tiff(m)
            t = _sw._exif_time(tf["exif"]) if tf else None
        except (OSError, ValueError, KeyError):
            t = None
        _SHOT_CACHE[k] = t if t is not None else f.mtime
    return _SHOT_CACHE[k]


SAME_PEOPLE = 0.15      # caras principales de un lado que son alguien del otro: ≥15 % = la MISMA gente (mismo evento:
DIFF_PEOPLE = 0.05      # medido 28-71 %) · ≤5 % = OTRA gente (eventos distintos: medido 0 % en 12 pares). En medio, o
#                         sin caras claras, deciden las horas


def split_events(files: List[RawFile], gap: float = EVENT_GAP, min_size: int = EVENT_MIN,
                 when: Callable[[RawFile], float] = shot_time, sure: float = EVENT_GAP_SURE,
                 doubtful: Optional[Callable[[List[RawFile], List[RawFile], float], bool]] = None,
                 people: Optional[Callable[[List[RawFile], List[RawFile]], Optional[float]]] = None
                 ) -> List[List[RawFile]]:
    """Separa las fotos en eventos por los HUECOS de tiempo entre tomas (no por la fecha: el reloj de la cámara puede
    estar mal; en «BODA 14 NOV YO» marcaba 2018) y por la GENTE: people(antes, después) dice qué parte de las caras
    principales se repite (seleccion_win.people_overlap). La misma gente = el mismo evento, aunque pase la noche; otra
    gente = otro evento, aunque sea el mismo día. Sin opinión de las caras: un hueco de `sure` o más separa; uno entre
    `gap` y `sure` separa solo si doubtful(antes, después, segundos) dice True. Dos memorias del mismo evento (dos
    cámaras) se juntan solas porque sus fotos se intercalan. Devuelve los eventos en orden, cada uno por hora."""
    groups = _gap_groups(files, gap, min_size, when)
    out: List[List[RawFile]] = groups[:1]
    for prev, g in zip(groups, groups[1:]):
        hole = when(g[0]) - when(prev[-1])
        ov = people(prev, g) if people is not None else None
        if ov is not None and ov >= SAME_PEOPLE:
            split = False
        elif ov is not None and ov <= DIFF_PEOPLE:
            split = True
        else:
            split = hole >= sure or (doubtful is not None and doubtful(out[-1], g, hole))
        if split:
            out.append(g)
        else:
            out[-1] = out[-1] + g
    return out


def candidate_gaps(files: List[RawFile], when: Callable[[RawFile], float] = shot_time) -> List[tuple]:
    """Los tramos vecinos separados por un hueco ≥ EVENT_GAP: [(antes, después)]. Es lo que mide people_overlap."""
    g = _gap_groups(files, EVENT_GAP, EVENT_MIN, when)
    return list(zip(g, g[1:]))


def split_in_two(files: List[RawFile], when: Callable[[RawFile], float] = shot_time) -> List[List[RawFile]]:
    """Dos eventos sí o sí (lo pediste con el botón y la detección no encontró dónde): por el hueco más largo, sin
    dejar un trozo de menos de EVENT_MIN fotos."""
    fs = sorted(files, key=when)
    if len(fs) < 2 * EVENT_MIN:
        return [fs] if fs else []
    i = max(range(EVENT_MIN, len(fs) - EVENT_MIN + 1), key=lambda j: when(fs[j]) - when(fs[j - 1]))
    return [fs[:i], fs[i:]]


def doubtful_gaps(files: List[RawFile], when: Callable[[RawFile], float] = shot_time) -> List[tuple]:
    """Los huecos dudosos (entre EVENT_GAP y EVENT_GAP_SURE): [(fotos antes, fotos después, segundos)], para preguntar."""
    found: List[tuple] = []
    split_events(files, when=when, doubtful=lambda a, b, s: found.append((a, b, s)) or False)
    return found


def _gap_groups(files: List[RawFile], gap: float, min_size: int, when) -> List[List[RawFile]]:
    """Grupos separados por huecos ≥ `gap`, con los grupitos (< min_size) juntados a su vecino más cercano."""
    fs = sorted(files, key=when)
    if not fs:
        return []
    groups: List[List[RawFile]] = [[fs[0]]]
    for a, b in zip(fs, fs[1:]):
        if when(b) - when(a) >= gap:
            groups.append([b])
        else:
            groups[-1].append(b)
    while len(groups) > 1:                           # los grupitos se juntan con el vecino más cercano en el tiempo
        small = min(range(len(groups)), key=lambda i: len(groups[i]))
        if len(groups[small]) >= min_size:
            break
        g = groups.pop(small)
        if small == 0:
            groups[0] = g + groups[0]
        elif small == len(groups):
            groups[-1] += g
        else:
            before = when(g[0]) - when(groups[small - 1][-1])
            after = when(groups[small][0]) - when(g[-1])
            if before <= after:
                groups[small - 1] += g
            else:
                groups[small] = g + groups[small]
    return groups


def event_folder(base: str, date: dt.date, event_name: str) -> Path:
    """<base>/<Nombre del evento>  (si no hay nombre: <base>/2026-11-18)"""
    clean = clean_name(event_name)
    return Path(base) / (clean or date.strftime("%Y-%m-%d"))


def default_base_dir() -> str:
    """Escritorio (ahí se crea la carpeta del evento). En Windows se pregunta al sistema dónde está de verdad
    (con OneDrive suele ser «OneDrive\\Escritorio», no «C:\\Users\\…\\Desktop»)."""
    if SYSTEM == "Windows":
        try:
            import ctypes
            import uuid
            guid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("B4BFCC3A-DB2C-424C-B029-7FE99A87C641").bytes_le)
            out = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out)) == 0:
                d = Path(out.value)
                ctypes.windll.ole32.CoTaskMemFree(out)
                if d.exists():
                    return str(d)
        except Exception:  # noqa: BLE001
            pass
    desk = Path.home() / "Desktop"
    return str(desk if desk.exists() else Path.home())


# --------------------------------------------------------------------------
# Copia
# --------------------------------------------------------------------------
CHUNK = 8 * 1024 * 1024


@dataclass
class CopyStats:
    copied: int = 0
    skipped: int = 0
    removed: int = 0          # RAW borrados de la memoria (modo mover)
    failed: int = 0
    bytes_done: int = 0
    errors: List[str] = field(default_factory=list)
    disk_full: bool = False   # (21-dic-2026) el disco del evento se llenó: las que faltan no se intentan


def is_disk_full(e) -> bool:
    """(21-dic-2026) ¿Es «no queda espacio en el disco»? (ENOSPC; en Windows, errores 112 y 39)."""
    import errno
    return isinstance(e, OSError) and (getattr(e, "errno", None) == errno.ENOSPC
                                       or getattr(e, "winerror", None) in (112, 39))


DISK_FULL_MSG = "no cabe: el disco del evento está lleno"


def _same_content(a: str, b: Path) -> bool:
    """¿Es exactamente la misma foto? (tamaño y bytes). Dos cámaras pueden dar el mismo nombre y,
    con RAW sin comprimir, también el mismo tamaño: comparar solo el tamaño borraría fotos distintas."""
    import filecmp
    try:
        return os.path.getsize(a) == b.stat().st_size and filecmp.cmp(a, str(b), shallow=False)
    except OSError:
        return False


def _unique_target(dest_dir: Path, name: str, size: int, src: str = "", taken: Optional[set] = None):
    """Devuelve (ruta, ya_existe_igual). Nunca pisa ni descarta una foto distinta:
      · mismo nombre y MISMO contenido (la misma memoria otra vez) → ya está, se salta;
      · mismo nombre (o mismo nombre base con otra extensión: DSC0001.ARW / DSC0001.CR3) y otra foto →
        DSC0001_1.ARW, DSC0001_2.ARW… (DxO, Imagen y las fotos finales usan el nombre base)."""
    stem, ext = os.path.splitext(name)
    taken = taken if taken is not None else set()
    existing = {}
    try:
        for p in dest_dir.iterdir():
            if not p.name.endswith(".part"):
                existing.setdefault(p.stem.lower(), []).append(p)
    except OSError:
        pass
    n = 0
    while True:
        cand = name if n == 0 else f"{stem}_{n}{ext}"
        cstem = os.path.splitext(cand)[0].lower()
        same_name = [p for p in existing.get(cstem, []) if p.name.lower() == cand.lower()]
        if same_name and src and _same_content(src, same_name[0]):
            return same_name[0], True
        if not same_name and cstem not in existing and cstem not in taken:
            return dest_dir / cand, False
        n += 1


def _copy_times(src: str, dst) -> None:
    """La fecha de la foto pasa a su copia (con ella se ordenan y se numeran las finales). SOLO las fechas: copystat
    copiaba también «solo lectura» / «bloqueado» de las fotos PROTEGIDAS en la cámara, y en Mac una copia bloqueada ya
    no se puede renombrar ni borrar (el paso 1 fallaba); en Windows la copia quedaba de solo lectura."""
    st = os.stat(src)
    os.utime(dst, ns=(st.st_atime_ns, st.st_mtime_ns))


def copy_files(files: Iterable[RawFile], dest_dir: Path,
               on_progress: Optional[Callable[[int, str], None]] = None,
               should_stop: Callable[[], bool] = lambda: False,
               move: bool = False) -> CopyStats:
    """Copia los RAW a dest_dir. Con move=True borra cada original de la memoria,
    pero solo cuando su copia está completa, en disco y con el mismo tamaño."""
    dest_dir.mkdir(parents=True, exist_ok=True)

    def remove_source(f, name):
        try:
            os.remove(f.path)
            stats.removed += 1
        except Exception as e:  # noqa: BLE001
            stats.errors.append(f"{name}: copiado, pero no se pudo borrar de la memoria ({e})")

    stats = CopyStats()
    for f in files:
        if should_stop():
            break
        name = os.path.basename(f.path)
        if stats.disk_full:                     # (21-dic-2026) lleno: las demás ni se intentan (siguen en la memoria)
            stats.failed += 1
            stats.bytes_done += f.size
            stats.errors.append(f"{name}: {DISK_FULL_MSG}")
            continue
        target, same = _unique_target(dest_dir, name, f.size, f.path)
        if same:
            stats.skipped += 1
            stats.bytes_done += f.size
            if move:
                remove_source(f, name)
            if on_progress:
                on_progress(stats.bytes_done, name)
            continue
        tmp = target.with_name(target.name + ".part")
        try:
            with open(f.path, "rb") as src, open(tmp, "wb") as dst:
                while True:
                    if should_stop():
                        raise InterruptedError
                    chunk = src.read(CHUNK)
                    if not chunk:
                        break
                    dst.write(chunk)
                    stats.bytes_done += len(chunk)
                    if on_progress:
                        on_progress(stats.bytes_done, name)
                dst.flush()
                os.fsync(dst.fileno())          # que esté de verdad en el disco antes de borrar
            _copy_times(f.path, tmp)
            if os.path.getsize(tmp) != f.size:
                raise IOError("el tamaño no coincide tras copiar")
            os.replace(tmp, target)
            stats.copied += 1
            if move:
                remove_source(f, name)
        except InterruptedError:
            tmp.unlink(missing_ok=True)
            break
        except Exception as e:  # noqa: BLE001
            tmp.unlink(missing_ok=True)
            stats.failed += 1
            stats.disk_full = stats.disk_full or is_disk_full(e)
            stats.errors.append(f"{name}: {DISK_FULL_MSG if is_disk_full(e) else e}")
    return stats


def move_files_parallel(files: List[RawFile], dest_dir: Path,
                        on_progress: Optional[Callable[[int, str], None]] = None,
                        should_stop: Callable[[], bool] = lambda: False,
                        move: bool = True, on_file: Optional[Callable[[Path], None]] = None) -> CopyStats:
    """Como copy_files, pero más rápido: copia nativa de macOS (fcopyfile) y una tarea
    por memoria, así dos tarjetas se leen a la vez. Cada original se borra solo cuando su
    copia está completa, sincronizada en disco y con el mismo tamaño.
    on_file(ruta): cada copia ya completa en su sitio (4.65: la Selección IA la mide mientras sigue la copia)."""
    import threading
    from concurrent.futures.thread import ThreadPoolExecutor   # directo: en Python 3.15 el otro es perezoso y falla
    dest_dir.mkdir(parents=True, exist_ok=True)
    stats = CopyStats()
    lock = threading.Lock()
    reserved: set = set()

    def pick(name: str, size: int, src: str):
        with lock:                               # reserva por nombre base: dos memorias a la vez no chocan
            target, same = _unique_target(dest_dir, name, size, src, reserved)
            if not same:
                reserved.add(target.stem.lower())
            return target, same

    def done(nbytes: int, name: str, kind: str, err: str = ""):
        with lock:
            stats.bytes_done += nbytes
            if kind == "copied":
                stats.copied += 1
            elif kind == "skipped":
                stats.skipped += 1
            elif kind == "failed":
                stats.failed += 1
                stats.errors.append(f"{name}: {err}")
            elif kind == "removed_err":
                stats.errors.append(f"{name}: copiado, pero no se pudo borrar de la memoria ({err})")
            if kind == "removed":
                stats.removed += 1
            b = stats.bytes_done
        if on_progress and kind in ("copied", "skipped", "failed"):
            on_progress(b, name)

    def remove(f: RawFile, name: str):
        if not move:
            return
        try:
            os.remove(f.path)
            done(0, name, "removed")
        except Exception as e:  # noqa: BLE001
            done(0, name, "removed_err", str(e))

    def fail(f: RawFile, name: str, tmp: Path, e: Exception):
        try:
            Path(tmp).unlink(missing_ok=True)
        except OSError:                             # ni se puede quitar el resto: que no tumbe toda la memoria
            pass
        if is_disk_full(e):                         # (21-dic-2026) se llenó el disco: las que faltan ya no se intentan
            stats.disk_full = True
            done(f.size, name, "failed", DISK_FULL_MSG)
        else:
            done(f.size, name, "failed", str(e))

    def finish(f: RawFile, name: str, tmp: Path, target: Path, ok_list: list):
        """Cierra una copia (en otro hilo, mientras se lee la siguiente): a disco, misma hora, mismo tamaño."""
        try:
            # Windows: fsync pide escritura. Y SIEMPRE en binario (O_BINARY): abierto en modo texto para leer y
            # escribir, Windows le QUITA el último byte al archivo si es 0x1A («fin de archivo» de MS-DOS); la
            # foto quedaba 1 byte más corta, no pasaba la comprobación de tamaño y se quedaba fuera del evento.
            fd = os.open(tmp, (os.O_RDWR | getattr(os, "O_BINARY", 0)) if SYSTEM == "Windows" else os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            _copy_times(f.path, tmp)
            if os.path.getsize(tmp) != f.size:
                raise IOError("el tamaño no coincide tras copiar")
            os.replace(tmp, target)
            done(f.size, name, "copied")
            ok_list.append((f, name))
            if on_file is not None:
                try:
                    on_file(target)
                except Exception:  # noqa: BLE001  (nunca frena la copia)
                    pass
        except Exception as e:  # noqa: BLE001
            fail(f, name, tmp, e)

    def one_drive(group: List[RawFile]):
        # (4.26) La lectura de la tarjeta manda (≈75 MB/s medidos): mientras se lee una foto, otro hilo cierra la
        # anterior (fsync + comprobar) y las originales se borran AL FINAL de la memoria, no entre lectura y lectura.
        # Cada original solo se borra si su copia quedó completa, en disco y con el mismo tamaño (como antes).
        ok_list: list = []
        with ThreadPoolExecutor(max_workers=1) as closer:
            try:
                for f in group:
                    if should_stop():
                        return
                    name = os.path.basename(f.path)
                    if stats.disk_full:                 # (21-dic-2026) lleno: siguen en la memoria, sin intentarlas
                        done(f.size, name, "failed", DISK_FULL_MSG)
                        continue
                    target, same = pick(name, f.size, f.path)
                    if same:
                        done(f.size, name, "skipped")
                        ok_list.append((f, name))
                        continue
                    tmp = target.with_name(target.name + ".part")
                    try:
                        shutil.copyfile(f.path, tmp)    # copia en el kernel (fcopyfile / CopyFile2)
                    except Exception as e:  # noqa: BLE001
                        fail(f, name, tmp, e)
                        continue
                    closer.submit(finish, f, name, tmp, target, ok_list)
            finally:
                closer.shutdown(wait=True)              # todas cerradas antes de borrar nada
                for f, name in list(ok_list):
                    remove(f, name)

    # Dos memorias con LAS MISMAS fotos (cámara con doble ranura en espejo): leídas a la vez, la segunda no veía aún
    # la copia de la primera (a medio escribir) y guardaba la misma foto otra vez como «DSC0001_1» → el evento entero
    # salía doble. Las repetidas (mismo nombre y tamaño) se dejan para después: ya con la primera en el disco se
    # comparan de verdad (iguales → se saltan; distintas → «_1», como siempre).
    seen, primero, repetidas = set(), [], []
    for f in files:
        k = (os.path.basename(f.path).lower(), f.size)
        (repetidas if k in seen else primero).append(f)
        seen.add(k)
    groups: Dict[str, List[RawFile]] = {}
    for f in primero:
        groups.setdefault(f.drive, []).append(f)
    with ThreadPoolExecutor(max_workers=max(1, min(4, len(groups)))) as ex:
        list(ex.map(one_drive, groups.values()))
    if repetidas:
        one_drive(repetidas)
    return stats


# --------------------------------------------------------------------------
# DxO
# --------------------------------------------------------------------------
def find_dxo_apps() -> List[str]:
    """Busca DxO PureRAW / PhotoLab instalados. Lo más nuevo primero."""
    found: List[str] = []
    if SYSTEM == "Darwin":
        patterns = [
            "/Applications/DxO PureRAW*.app",
            "/Applications/*/DxO PureRAW*.app",
            "/Applications/DxO PhotoLab*.app",
            "/Applications/*/DxO PhotoLab*.app",
            os.path.expanduser("~/Applications/DxO*.app"),
        ]
    elif SYSTEM == "Windows":
        pf = [os.environ.get(k, "") for k in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)")]
        patterns = []
        for base in {p for p in pf if p}:
            patterns += [
                os.path.join(base, "DxO", "*PureRAW*", "*PureRAW*.exe"),
                os.path.join(base, "DxO", "*PhotoLab*", "*PhotoLab*.exe"),
                os.path.join(base, "DxO Labs", "*", "*PureRAW*.exe"),
                os.path.join(base, "DxO Labs", "*", "*PhotoLab*.exe"),
            ]
    else:
        patterns = []
    for pat in patterns:
        for p in glob.glob(pat):
            low = os.path.basename(p).lower()
            if "uninstall" in low or "unins" in low or "helper" in low:
                continue
            if p not in found:
                found.append(p)
    found.sort(key=lambda p: ("pureraw" not in p.lower(), -_version_of(p)))
    return found


def _version_of(path: str) -> int:
    digits = "".join(c if c.isdigit() else " " for c in os.path.basename(path)).split()
    return int(digits[-1]) if digits else 0


def dxo_display_name(path: str) -> str:
    return os.path.splitext(os.path.basename(path))[0]


def open_in_dxo(app_path: str, folder: Path) -> None:
    """Abre la carpeta del evento en DxO (PureRAW la mete en la cola directo)."""
    folder = str(folder)
    if SYSTEM == "Darwin":
        subprocess.Popen(["open", "-a", app_path, folder])
    elif SYSTEM == "Windows":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([app_path, folder], creationflags=flags, close_fds=True)
    else:
        subprocess.Popen([app_path, folder])


def reveal_in_file_manager(folder: Path) -> None:
    if SYSTEM == "Darwin":                     # una ventana del Finder delante, grande y centrada
        p = str(folder).replace("\\", "\\\\").replace('"', '\\"')
        script = f'''
tell application "Finder"
  activate
  set w to make new Finder window to (POSIX file "{p}" as alias)
  set current view of w to icon view
  set b to bounds of window of desktop
  set W to item 3 of b
  set H to item 4 of b
  set bounds of w to {{(W - 1000) div 2, (H - 620) div 2, (W + 1000) div 2, (H + 620) div 2}}
end tell'''
        r = subprocess.run(["osascript", "-e", script], capture_output=True, timeout=20)
        if r.returncode != 0:
            subprocess.Popen(["open", str(folder)])
    elif SYSTEM == "Windows":
        os.startfile(str(folder))  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", str(folder)])


def eject_drive(mountpoint: str) -> bool:
    try:
        if SYSTEM == "Darwin":
            import time as _t
            for i in range(4):                    # Spotlight u otra app puede tenerla ocupada un momento
                if not os.path.exists(mountpoint):
                    return True
                if subprocess.run(["diskutil", "eject", mountpoint], capture_output=True,
                                  timeout=60).returncode == 0:
                    return True
                _t.sleep(1.5 * (i + 1))
            return subprocess.run(["diskutil", "unmount", mountpoint], capture_output=True,
                                  timeout=60).returncode == 0
        if SYSTEM == "Windows":
            # «Eject» no dice si lo consiguió (y PowerShell salía con 0 aunque la memoria siguiera puesta: RawFlow decía
            # «ya puedes sacarla» sin ser verdad). Ahora se espera hasta 12 s a que la unidad deje de estar disponible.
            letter = mountpoint[:2]
            if not (len(letter) == 2 and letter[0].isalpha() and letter[0].isascii() and letter[1] == ":"):
                return False
            ps = (f"$i=(New-Object -ComObject Shell.Application).Namespace(17).ParseName('{letter}');"
                  "if(-not $i){exit 1};$i.InvokeVerb('Eject');"
                  f"foreach($n in 1..24){{Start-Sleep -Milliseconds 500;if(-not (Test-Path '{letter}\\')){{exit 0}}}};"
                  "exit 1")
            return subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                                  capture_output=True, timeout=45,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                                  ).returncode == 0
        return subprocess.run(["udisksctl", "unmount", "-b", mountpoint],
                              capture_output=True).returncode == 0
    except Exception:
        return False


def release_drive(mountpoint: str) -> Optional[str]:
    """Mac: deja la memoria lista para sacarla SIN expulsarla: la desmonta (todo escrito, nada abierto) pero el lector
    sigue viéndola, así RawFlow sabe cuándo la retiras de verdad (desaparece /dev/diskN; ver drive_present).
    Devuelve el disco que vigilar («disk4»), "" si ya no estaba montada, o None si no se pudo (sigue ocupada)."""
    import plistlib
    import time as _t
    if not os.path.exists(mountpoint):
        return ""
    whole = ""
    try:
        d = plistlib.loads(subprocess.run(["diskutil", "info", "-plist", mountpoint],
                                          capture_output=True, timeout=20).stdout)
        whole = str(d.get("ParentWholeDisk") or d.get("DeviceIdentifier") or "")
    except Exception:  # noqa: BLE001
        pass
    target = f"/dev/{whole}" if whole else mountpoint
    for i in range(4):                            # Spotlight u otra app puede tenerla ocupada un momento
        if not os.path.exists(mountpoint):
            return whole if whole and drive_present(whole) else ""
        cmd = ["diskutil", "unmountDisk", target] if whole else ["diskutil", "unmount", mountpoint]
        try:
            if subprocess.run(cmd, capture_output=True, timeout=60).returncode == 0:
                return whole if whole and drive_present(whole) else ""
        except Exception:  # noqa: BLE001
            pass
        _t.sleep(1.5 * (i + 1))
    return None


def drive_present(disk: str) -> bool:
    """¿Sigue puesta la memoria «diskN»? (al sacarla, macOS borra /dev/diskN al instante). En Windows «win:<id>»: el
    dispositivo expulsado sigue en la lista (en espera, problema 47) hasta que lo desenchufas."""
    if disk.startswith("win:"):
        return win_devnode(disk[4:])[0]
    if disk == "wait:":                           # Windows sin saber qué dispositivo era: sigue hasta cerrarlo a mano
        return True
    return bool(disk) and os.path.exists(f"/dev/{disk}")


def win_device_id(root: str) -> str:
    """Windows: el id del dispositivo (USBSTOR\\DISK&VEN_…\\…&0) de la memoria con esa letra, o "" si no se sabe.
    Se pregunta ANTES de expulsarla (después la letra ya no está)."""
    letter = root[:1]
    if SYSTEM != "Windows" or not (letter.isascii() and letter.isalpha()):
        return ""
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              f"(Get-Partition -DriveLetter {letter} -ErrorAction Stop | Get-Disk).Path"],
                             capture_output=True, timeout=20, **TEXT,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""
    p = out.splitlines()[0] if out else ""        # \\?\usbstor#disk&ven_…&rev_…#serie&0#{53f56307-…}
    if not p.startswith("\\\\?\\") or "#{" not in p:
        return ""
    return p[4:].split("#{")[0].replace("#", "\\").upper()


def win_devnode(dev_id: str):
    """(¿está en la lista de dispositivos?, nº de problema o 0) del dispositivo `dev_id` (cfgmgr32, sin PowerShell:
    se puede mirar cada medio segundo). 47 = «preparado para quitarlo con seguridad, pero aún no se quitó»."""
    if not dev_id or SYSTEM != "Windows":
        return False, 0
    import ctypes
    from ctypes import wintypes
    cm = ctypes.WinDLL("cfgmgr32")
    dn, status, problem = wintypes.DWORD(0), wintypes.ULONG(0), wintypes.ULONG(0)
    if cm.CM_Locate_DevNodeW(ctypes.byref(dn), ctypes.c_wchar_p(dev_id), 0) != 0:   # 0 = normal: solo si está puesto
        return False, 0
    if cm.CM_Get_DevNode_Status(ctypes.byref(status), ctypes.byref(problem), dn, 0) != 0:
        return True, 0
    return True, int(problem.value) if status.value & 0x400 else 0                     # DN_HAS_PROBLEM


def power_state():
    """(con cargador, % de batería, minutos que quedan con batería) en Mac. Sin batería o si no se sabe:
    (True, None, None)."""
    if SYSTEM == "Windows":                    # portátil con Windows: lo dice psutil (sin batería: None)
        try:
            b = psutil.sensors_battery()
        except Exception:  # noqa: BLE001
            b = None
        if b is None:
            return True, None, None
        secs = b.secsleft if isinstance(b.secsleft, int) and b.secsleft > 0 else None
        return bool(b.power_plugged), int(round(b.percent)), (secs // 60 if secs and not b.power_plugged else None)
    if SYSTEM != "Darwin":
        return True, None, None
    import re
    try:
        out = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=5).stdout
    except Exception:  # noqa: BLE001
        return True, None, None
    first = out.splitlines()[0] if out else ""
    ac = "Battery Power" not in first
    m = re.search(r"(\d+)%", out)
    pct = int(m.group(1)) if m else None
    m = re.search(r"(\d+):(\d\d) remaining", out)
    mins = int(m.group(1)) * 60 + int(m.group(2)) if m and not ac and "discharging" in out else None
    return ac, pct, (mins or None)


def low_power_mode() -> bool:
    """¿Está el modo de bajo consumo (macOS frena CPU y GPU; en Windows, el plan «Ahorro de energía»)? RawFlow no
    puede quitarlo solo (pide contraseña de administrador): solo avisa."""
    import re
    try:
        if SYSTEM == "Darwin":
            out = subprocess.run(["pmset", "-g"], capture_output=True, text=True, timeout=5).stdout
            m = re.search(r"^\s*lowpowermode\s+(\d)", out, re.M)
            return bool(m and m.group(1) == "1")
        if SYSTEM == "Windows":
            out = subprocess.run(["powercfg", "/getactivescheme"], capture_output=True, timeout=5, **TEXT,
                                 creationflags=0x08000000).stdout.lower()
            return "a1841308-3541-4fab-bc81-f71556f20b4a" in out      # «Economizador / Ahorro de energía»
    except Exception:  # noqa: BLE001
        pass
    return False


_VOICE: list = []


def _spanish_voice() -> str:
    """Una voz en español de las instaladas en el Mac («» si no hay)."""
    if not _VOICE:
        import re
        v = ""
        try:
            out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=8).stdout
            names = [m.group(1).strip() for m in re.finditer(r"^(.*?)\s+(es_[A-Z]{2})\s+#", out, re.M)]
            for want in ("Paulina", "Mónica", "Monica", "Flo (Español (México))", "Eddy (Español (México))",
                         "Flo (Español (España))", "Eddy (Español (España))"):
                if want in names:
                    v = want
                    break
            if not v and names:
                v = names[0]
        except Exception:  # noqa: BLE001
            pass
        _VOICE.append(v)
    return _VOICE[0]


def alert(title: str, text: str, speak: str = ""):
    """Mac: sonido + notificación (+ voz en español si `speak`). Windows: sonido de alerta (+ voz). No espera a nada."""
    if SYSTEM == "Windows":
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            if speak:                          # la voz del sistema (en español si Windows está en español)
                q = speak.replace("'", "''")
                subprocess.Popen(["powershell", "-NoProfile", "-Command",
                                  "Add-Type -AssemblyName System.Speech; "
                                  f"(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak('{q}')"],
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:  # noqa: BLE001
            pass
        return
    if SYSTEM != "Darwin":
        return
    try:
        subprocess.Popen(["afplay", "/System/Library/Sounds/Sosumi.aiff"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        q = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')    # noqa: E731
        subprocess.Popen(["osascript", "-e", f'display notification "{q(text)}" with title "{q(title)}"'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if speak:
            voice = _spanish_voice()
            subprocess.Popen(["say"] + (["-v", voice] if voice else []) + [speak],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        pass


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit not in ("B", "KB") else f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


SLOW_READER_MBS = 60          # MB/s: por debajo, el lector (o la memoria) es lo que frena el paso 1
SLOW_READER_MIN = 3 * 1024 ** 3


def slow_reader_hint(slow_bytes: int, total_bytes: int, secs: float) -> str:
    """(4.65, mejora 8) Aviso si la memoria se leyó despacio. Solo con 3 GB o más venidos de otro disco y que sean casi
    todo el paso (si no, la velocidad mide otra cosa). En este PC se midieron 37-41 MB/s (5-dic-2026): un lector
    USB 3 / UHS-II (o CFexpress) lee 3-6 veces más rápido. Es hardware: RawFlow solo lo dice."""
    if slow_bytes < SLOW_READER_MIN or secs <= 0 or slow_bytes < 0.8 * max(1, total_bytes):
        return ""
    mbs = slow_bytes / secs / 1024 ** 2
    if mbs >= SLOW_READER_MBS:
        return ""
    mins = (secs - slow_bytes / (180 * 1024 ** 2)) / 60
    return (f"La memoria se leyó a {mbs:.0f} MB/s: es el lector (o la tarjeta) lo que frena el paso 1. Con un lector "
            f"USB 3 / UHS-II (≈180 MB/s) este evento habría tardado unos {max(0, mins):.0f} min menos en copiarse.")


# --------------------------------------------------------------------------
# Procesado automático en DxO PureRAW con un preajuste (ej. CINEMA)
# --------------------------------------------------------------------------
# PureRAW no tiene línea de comandos oficial, pero acepta el mismo modo que usa
# su plugin de Lightroom: "--as-lightroom-last-settings-plugin --batch-file=…".
# En ese modo procesa SIN abrir la interfaz con el PRIMER preajuste de
# ProcessingPresets.json. Por eso RawFlow pone el preajuste elegido primero y le
# activa la subcarpeta de salida (DNG).
DEFAULT_PRESET = "CINEMA"
# Carpeta del evento: una carpeta numerada por paso, en el orden en que trabajan (el Finder las muestra así)
# los pasos, por nombre (su número es la posición): así añadir un paso no descoloca nada
# (7-dic-2026, pedido) DxO va ANTES de la Selección IA: Mover → DxO → Selección IA → Imagen… (hasta 4.76: Selección, DxO)
STEP_MOVE, STEP_DXO, STEP_SEL, STEP_IMG, STEP_RET, STEP_LUM, STEP_PRES, STEP_MINI = range(8)   # (4-dic-2026: JPEGmini)
STEP_FINAL = 8                               # la revisión final (panel COMPROBADO), después del último paso

# (14-dic-2026, el usuario: «quita los números en las carpetas que me entregas») Sin número delante: «Original»,
# «Fotos finales», «Presentación de fotos». Hasta la 5.11, «1 Original», «2 Fotos finales», «3 Presentación de fotos»:
# `migrate_event_layout` los renombra solos (sin copiar ni borrar nada) al seguir o revisar un evento de antes.
NUMBERED_DIRS = (("1 Original", "Original"), ("2 Fotos finales", "Fotos finales"),
                 ("3 Presentación de fotos", "Presentación de fotos"))
RAW_SUBFOLDER = "Original"                   # 1 Mover: los RAW
GOOD_SUBFOLDER = "Fotos buenas"              # 2 Selección IA: dentro de «1 Original», las que siguen el proceso
BAD_SUBFOLDER = "Fotos malas"                #   … y las apartadas (con su motivo en «motivos.txt»; desde 4.78 se borran al acabar bien)
# 4-dic-2026 (4.59, orden pedido): en el evento SOLO 1 Original · 2 Fotos finales · 3 Presentación de fotos. Todo lo
# intermedio (DNG de DxO, Imagen y Retouch4me) va DENTRO de «1 Original», junto a «Fotos buenas» y «Fotos malas».
# (27-nov-2026, 4.38-4.58: 1 Original · 2 DNGs · 3 Fotos finales · 4 Presentación de fotos; se migra solo)
OUTPUT_SUBFOLDER = "Original/DNGs"           # DxO
IMAGEN_SUBFOLDER = "Original/Imagen AI"      # Imagen + Bridge: JPEG con las ediciones de Imagen
JPEG_SIN_SUBFOLDER = "Original/JPEG sin Imagen"     # si Imagen está desactivado (doble clic): Bridge tal cual
FINAL_SUBFOLDER = "Original/Retouch4me"      # Retouch4me retoca las de Imagen (con Luminar desactivado: «2 Fotos finales»)
LUMINAR_SUBFOLDER = "Fotos finales"          # Luminar Neo: «CINEMA» a las de Retouch4me; luego JPEGmini, en su sitio → se entregan
PRES_SUBFOLDER = "Presentación de fotos"     # CineSlide (4.38-4.58: «4 …»; 4.23-4.37: «6 …»; hasta 4.22: «5 …»; se migran)
ALBUM_SUBFOLDER = "5 Álbum de fotos"         # (1-dic → 4-dic-2026) el álbum de CineSlide: ya NO se hace (pedido); la carpeta
#                                              de un evento viejo se deja como está


def event_of_dngs(dngs) -> Path:
    """La carpeta del evento a partir de la de sus DNG («<evento>/1 Original/DNGs» o una tanda dentro). (4-dic-2026:
    con los DNG dentro de «1 Original», `dngs.parent` ya NO es el evento.)"""
    d = Path(dngs)
    if d.name.startswith("Tanda "):
        d = d.parent
    for _ in Path(OUTPUT_SUBFOLDER).parts:
        d = d.parent
    return d


def _rename_retry(old: Path, new: Path, tries: int = 6) -> None:
    """os.rename con unos reintentos (≈1,5 s): en Windows el Explorador (miniaturas) o el antivirus pueden tener la
    carpeta ocupada un instante. Si no se puede, el error sale (y la carpeta vieja se queda como estaba)."""
    import time
    for i in range(tries):
        try:
            os.rename(old, new)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.25)


def migrate_event_layout(ev) -> List[str]:
    """Eventos de versiones anteriores → el orden de 4.59 (1 Original · 2 Fotos finales · 3 Presentación de fotos;
    DNG, Imagen y Retouch4me dentro de «1 Original»). Solo cambia carpetas de sitio (renombrar: instantáneo): no
    copia ni borra ninguna foto. Si ya existen las dos, junta lo que falte en la nueva. Devuelve lo que movió."""
    ev = Path(ev)
    # (14-dic-2026) primero, sin número: «1 Original» → «Original»… (lo de más abajo ya cae en el sitio nuevo)
    moves = [(ev / old, ev / new) for old, new in NUMBERED_DIRS]
    moves += [(ev / "2 DNGs" / "Imagen AI", ev / IMAGEN_SUBFOLDER),          # antes de 4.15
             (ev / "2 DNGs" / "JPEG sin Imagen", ev / JPEG_SIN_SUBFOLDER),
             (ev / "2 DNGs", ev / OUTPUT_SUBFOLDER),                         # 4.38-4.58 → dentro de «1 Original»
             (ev / "6 Presentación de fotos", ev / PRES_SUBFOLDER),          # 4.23-4.37
             (ev / "5 Presentación de fotos", ev / PRES_SUBFOLDER),          # hasta 4.22
             (ev / "4 Presentación de fotos", ev / PRES_SUBFOLDER),          # 4.38-4.58
             (ev / "4 Fotos finales", ev / FINAL_SUBFOLDER),                 # Retouch4me (4.15-4.37) → «1 Original»
             (ev / "3 Fotos finales", ev / LUMINAR_SUBFOLDER),               # 4.38-4.58
             (ev / "5 Fotos finales Luminar", ev / LUMINAR_SUBFOLDER),       # Luminar (4.23-4.37)
             (ev / "3 Imagen AI", ev / IMAGEN_SUBFOLDER),
             (ev / "3 JPEG sin Imagen", ev / JPEG_SIN_SUBFOLDER)]
    done = []
    for old, new in moves:
        try:
            if not old.is_dir() or (new.exists() and old.resolve() == new.resolve()):
                continue
            new.parent.mkdir(parents=True, exist_ok=True)
            if not new.exists():
                _rename_retry(old, new)
            else:
                for p in list(old.iterdir()):
                    if p.name == ".DS_Store":
                        p.unlink()
                    elif not (new / p.name).exists():
                        os.rename(p, new / p.name)
                try:
                    old.rmdir()
                except OSError:
                    pass
            done.append(f"«{old.relative_to(ev).as_posix()}» → «{new.relative_to(ev).as_posix()}»")
        except OSError:
            pass
    # (4-dic-2026) la marca de JPEGmini («.rawflow_jpegmini_<carpeta>.json») iba suelta en el evento: pasa dentro de
    # «1 Original» y, si su carpeta cambió de nombre («3 Fotos finales» → «2 Fotos finales»), con el nombre nuevo; si
    # no, JPEGmini volvería a pasar las fotos ya aligeradas
    nuevo = {"3 Fotos finales": LUMINAR_SUBFOLDER, "5 Fotos finales Luminar": LUMINAR_SUBFOLDER,
             "2 Fotos finales": LUMINAR_SUBFOLDER}
    if (ev / RAW_SUBFOLDER).is_dir():
        # (14-dic-2026) la marca ya dentro de «Original» con el nombre viejo («…_2 Fotos finales.json»): con el nuevo
        for f in (ev / RAW_SUBFOLDER).glob(".rawflow_jpegmini_*.json"):
            carpeta = f.name[len(".rawflow_jpegmini_"):-len(".json")]
            if carpeta in nuevo:
                dest = f.with_name(f".rawflow_jpegmini_{nuevo[carpeta]}.json")
                try:
                    if dest.exists():
                        f.unlink()
                    else:
                        os.rename(f, dest)
                    done.append(f"«{f.name}» → «{dest.name}»")
                except OSError:
                    pass
        for f in ev.glob(".rawflow_jpegmini_*.json"):
            carpeta = f.name[len(".rawflow_jpegmini_"):-len(".json")]
            dest = ev / RAW_SUBFOLDER / f".rawflow_jpegmini_{nuevo.get(carpeta, carpeta)}.json"
            try:
                if dest.exists():
                    f.unlink()
                else:
                    os.rename(f, dest)
                done.append(f"«{f.name}» → «{dest.relative_to(ev).as_posix()}»")
            except OSError:
                pass
    return done


def is_pureraw(app_path: str) -> bool:
    return "pureraw" in os.path.basename(app_path).lower()


def pureraw_presets_file(app_path: str = "") -> Optional[Path]:
    ver = _version_of(app_path) or 6
    names = [f"DxO PureRAW {ver}", "DxO PureRAW 6"]
    roots: List[Path] = []
    if SYSTEM == "Darwin":
        roots = [Path.home() / "Library" / "DxO_Labs"]
    elif SYSTEM == "Windows":
        for env in ("LOCALAPPDATA", "APPDATA"):
            if os.environ.get(env):
                base = Path(os.environ[env])
                roots += [base / "DxO_Labs", base / "DxO Labs", base / "DxO"]
    for root in roots:
        for n in names:
            p = root / n / "ProcessingPresets.json"
            if p.exists():
                return p
    for root in roots:  # búsqueda más amplia
        hits = list(root.glob("*PureRAW*/ProcessingPresets.json")) if root.exists() else []
        if hits:
            return hits[0]
    return None


def list_pureraw_presets(app_path: str = "") -> List[str]:
    p = pureraw_presets_file(app_path)
    if not p:
        return []
    try:
        import json
        return [x.get("name", "") for x in json.loads(p.read_text(encoding="utf-8"))]
    except Exception:
        return []


# (7-dic-2026) DNG siempre comprimido: 1 = JPEG XL (10 MB por foto de 24 MP); 0 = JPEG sin pérdida (86 MB).
# Medido con un CR2 de 6000×4000: la vista previa interna sigue igual y los programas de después lo leen bien.
DNG_COMPRESSION = 1
# (14-dic-2026, el usuario: «verifica que estás escogiendo en DxO DeepPRIME XD3 comprimido para que pesen menos los
# DNGs») El método de ruido va fijo, igual que la compresión: 5 = DeepPRIME XD3 (el valor del preajuste de fábrica
# «DeepPRIME XD3 - DNG»; «DeepPRIME 3 - DNG» trae 3). Medido en los eventos reales: «Boda - 6 dic 2026» (A7 III,
# 24 MP) 266 DNG XD3 + JPEG XL, 10,4 MB de media; «Boda - 5 dic 2026» (26 MP) 310, 18,5 MB.
DXO_XD3 = 5
DNG_JPEG_XL = 52546                 # etiqueta TIFF 259 (Compression) de la imagen principal; 7 = JPEG sin pérdida


def ensure_preset_first(app_path: str, preset: str = DEFAULT_PRESET,
                        subfolder: str = OUTPUT_SUBFOLDER, destination: Optional[Path] = None) -> str:
    """Pone el preajuste primero. Con `destination`, los DNG van a esa carpeta exacta
    (p. ej. <evento>/DNGs); si no, a <carpeta de los RAW>/<subfolder>.
    Devuelve el nombre exacto del preajuste. Lanza RuntimeError si no existe."""
    import json
    path = pureraw_presets_file(app_path)
    if not path:
        raise RuntimeError("No encontré los preajustes de PureRAW (ProcessingPresets.json).")
    data = json.loads(path.read_text(encoding="utf-8"))
    match = next((x for x in data if x.get("name", "").strip().lower() == preset.strip().lower()), None)
    if not match:                                     # (20-dic-2026) falta: RawFlow trae una copia y la crea
        from . import preajustes
        if preajustes.ensure_dxo(app_path, preset)[0]:
            data = json.loads(path.read_text(encoding="utf-8"))
            match = next((x for x in data if x.get("name", "").strip().lower() == preset.strip().lower()), None)
    if not match:
        names = ", ".join(x.get("name", "") for x in data)
        raise RuntimeError(f"El preajuste «{preset}» no existe en PureRAW. Hay: {names}")
    if destination is not None:
        Path(destination).mkdir(parents=True, exist_ok=True)
        wanted = {
            "SubfolderActivatedValue": False,
            "CustomDestinationFolderActivatedValue": True,
            "CustomDestinationFolderValue": str(destination),
            "DngOutputFormat": True,
            "DngCompressionTypeSavedValue": DNG_COMPRESSION,
            "ProcessingTypedValue": DXO_XD3,
        }
    else:
        wanted = {
            "SubfolderActivatedValue": bool(subfolder),
            "SubfolderValue": subfolder,
            "CustomDestinationFolderActivatedValue": False,
            "DngOutputFormat": True,
            "DngCompressionTypeSavedValue": DNG_COMPRESSION,
            "ProcessingTypedValue": DXO_XD3,
        }
    changed = data[0] is not match or any(match.get(k) != v for k, v in wanted.items())
    if changed:
        backup = path.with_name("ProcessingPresets.backup-antes-de-RawFlow.json")
        if not backup.exists():
            shutil.copy2(path, backup)
        match.update(wanted)
        data.remove(match)
        data.insert(0, match)
        tmp = path.with_suffix(".rawflow.tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    return match["name"]


def _batch_dir() -> Path:
    # PureRAW (y su plugin) usan /private/tmp en Mac; en Windows el TEMP normal.
    if SYSTEM == "Darwin":
        return Path("/private/tmp")
    import tempfile
    return Path(tempfile.gettempdir())


def start_pureraw_batch(app_path: str, raw_paths: List[str]) -> Path:
    """Manda los RAW a PureRAW para que los procese solo. Devuelve el batch file."""
    import uuid
    batch = _batch_dir() / f"DxO-BatchFile-RawFlow-{uuid.uuid4().hex[:12]}.txt"
    batch.write_text("\n".join(raw_paths), encoding="utf-8")
    args = ["--as-lightroom-last-settings-plugin", "--lr-version=14.0", f"--batch-file={batch}"]
    if SYSTEM == "Darwin":
        subprocess.Popen(["open", "-n", "-g", "-a", app_path, "--args", *args])
    elif SYSTEM == "Windows":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([app_path, *args], creationflags=flags, close_fds=True)
    else:
        subprocess.Popen([app_path, *args])
    return batch


def jpeg_meta(path) -> dict:
    """(20-dic-2026, MEJORAS-400 nº 158 y 159) De la cabecera de un JPEG (sin decodificarlo): {"fecha": hay fecha de la
    toma (EXIF DateTimeOriginal), "orient": orientación EXIF (0 = no tiene), "icc": nombre corto del perfil de color
    («sRGB», «Adobe RGB», «Display P3», «ProPhoto», «otro»; "" = sin perfil, que los visores toman como sRGB)}."""
    import struct
    out = {"jpeg": False, "fecha": False, "orient": 0, "icc": ""}
    try:
        with open(path, "rb") as f:
            data = f.read(256 * 1024)
    except OSError:
        return out
    if data[:2] != b"\xff\xd8":
        return out
    out["jpeg"] = True
    i = 2
    icc = b""
    while i + 4 <= len(data) and data[i] == 0xFF:
        mk = data[i + 1]
        if mk in (0xD9, 0xDA):                       # fin o empiezan los datos de la imagen
            break
        ln = struct.unpack(">H", data[i + 2:i + 4])[0]
        seg = data[i + 4:i + 2 + ln]
        if mk == 0xE1 and seg[:6] == b"Exif\x00\x00":
            t = seg[6:]
            try:
                e = "<" if t[:2] == b"II" else ">"
                def ifd(off):
                    n = struct.unpack(e + "H", t[off:off + 2])[0]
                    for k in range(n):
                        p = off + 2 + 12 * k
                        tag, typ, cnt, val = struct.unpack(e + "HHII", t[p:p + 12])
                        yield tag, typ, cnt, val, t[p + 8:p + 12]
                ifd0 = struct.unpack(e + "I", t[4:8])[0]
                for tag, typ, cnt, val, raw in ifd(ifd0):
                    if tag == 0x0112:
                        out["orient"] = struct.unpack(e + "H", raw[:2])[0]
                    elif tag == 0x8769:
                        for tag2, *_r in ifd(val):
                            if tag2 == 0x9003:
                                out["fecha"] = True
            except (struct.error, IndexError):
                pass
        elif mk == 0xE2 and seg[:12] == b"ICC_PROFILE\x00":
            icc += seg[14:]
        i += 2 + ln
    if icc:
        low = icc[:4096].lower().replace(b"\x00", b"")
        out["icc"] = ("sRGB" if b"srgb" in low else "Adobe RGB" if b"adobe rgb" in low else
                      "Display P3" if b"p3" in low else "ProPhoto" if b"prophoto" in low else "otro")
    return out


def finals_issues(folder, limit: int = 0) -> str:
    """(nº 158 y 159) Lo raro de las fotos finales, en una frase («3 sin fecha de la toma · 2 en Adobe RGB»; "" si
    todo bien). Los perfiles que no son sRGB salen apagados en Instagram, WhatsApp y la mayoría de pantallas."""
    from collections import Counter
    fotos = sorted(q for q in Path(folder).glob("*.jp*g") if not q.name.startswith(".")) if Path(folder).is_dir() else []
    if limit:
        fotos = fotos[:limit]
    sin_fecha, perfiles = 0, Counter()
    for q in fotos:
        m = jpeg_meta(q)
        if not m["jpeg"]:                              # (lo que no es un JPEG de verdad no se juzga)
            continue
        sin_fecha += not m["fecha"]
        if m["icc"] not in ("", "sRGB"):
            perfiles[m["icc"]] += 1
    parts = ([f"{sin_fecha} sin fecha de la toma"] if sin_fecha else []) + [f"{n} en {p}" for p, n in perfiles.items()]
    return " · ".join(parts)


def jpeg_cut(path) -> bool:
    """(14-dic-2026) ¿JPEG cortado a medias? Vacío, o empieza como JPEG (FF D8) y su marca de fin (FF D9) no está en
    sus últimos 4 KB (detrás puede haber relleno o MPF): el programa se cerró o se paró escribiéndolo. Lo que no
    empieza como JPEG no se juzga (no es de un programa del evento). Como `imagen_win._jpeg_complete` y
    `jpegmini_win._is_jpeg`, que ya lo miraban en Bridge y en JPEGmini."""
    try:
        with open(path, "rb") as f:
            head = f.read(2)
            if not head:
                return True
            if head != b"\xff\xd8":
                return False
            f.seek(0, 2)
            n = f.tell()
            f.seek(max(0, n - 4096))
            return b"\xff\xd9" not in f.read()
    except OSError:
        return False                          # (sin poder leerlo no se decide nada: ni se borra)


def mp4_cut(path) -> bool:
    """(14-dic-2026) ¿Video MP4 cortado a medias? Vacío, o empieza como MP4 («ftyp») y sus cajas de primer nivel (que
    se recorren solo por sus cabeceras) no llegan enteras: falta moov o mdat, o una acaba más allá del final del
    archivo (CineSlide se cerró o se paró escribiéndolo). Lo que no empieza como MP4 no se juzga. Comprobado con los
    7 videos de 360-508 MB de «Boda - 6 dic», «6 diciembre», «14 NOV REU» y «27 NOV BODA YO»: enteros los 7."""
    try:
        size = os.path.getsize(path)
        if size == 0:
            return True
        with open(path, "rb") as f:
            head = f.read(8)
        if head[4:8] != b"ftyp":
            return False
    except OSError:
        return False                          # (sin poder leerlo no se decide nada)
    return not _mp4_boxes_ok(path, size)


def _mp4_boxes_ok(path, size: int) -> bool:
    import struct
    try:
        seen, pos = [], 0
        with open(path, "rb") as f:
            while pos + 8 <= size:
                f.seek(pos)
                n, kind = struct.unpack(">I4s", f.read(8))
                head = 8
                if n == 1:                               # tamaño de 64 bits
                    n = struct.unpack(">Q", f.read(8))[0]
                    head = 16
                elif n == 0:                             # hasta el final del archivo
                    n = size - pos
                if n < head or pos + n > size:
                    return False                         # cortado: la caja no cabe en lo que hay
                seen.append(kind)
                pos += n
        return bool(seen) and seen[0] == b"ftyp" and b"moov" in seen and b"mdat" in seen and size - pos < 8
    except (OSError, struct.error):
        return False


_DNG_OK: dict = {}


def dng_compression(path) -> Optional[int]:
    """La compresión (etiqueta TIFF 259) de la imagen PRINCIPAL de un DNG (no de sus vistas previas): 52546 = JPEG
    XL, 7 = JPEG sin pérdida, 1 = sin comprimir. None si el archivo no lo dice (o no se puede leer)."""
    import struct
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(8)
            e = "<" if head[:2] == b"II" else ">" if head[:2] == b"MM" else ""
            if not e:
                return None
            todo, seen = [struct.unpack(e + "I", head[4:8])[0]], set()
            while todo and len(seen) < 32:
                off = todo.pop(0)
                if not off or off in seen or off + 2 > size:
                    continue
                seen.add(off)
                f.seek(off)
                n = struct.unpack(e + "H", f.read(2))[0]
                ents = f.read(12 * n)
                tags = {}
                for i in range(len(ents) // 12):
                    tag, typ, cnt = struct.unpack(e + "HHI", ents[12 * i:12 * i + 8])
                    raw = ents[12 * i + 8:12 * i + 12]
                    if typ == 3 and cnt == 1:
                        tags[tag] = [struct.unpack(e + "H", raw[:2])[0]]
                    elif typ in (4, 13) and cnt == 1:
                        tags[tag] = [struct.unpack(e + "I", raw)[0]]
                    elif typ in (4, 13) and 1 < cnt <= 64:
                        here = f.tell()
                        f.seek(struct.unpack(e + "I", raw)[0])
                        tags[tag] = list(struct.unpack(e + "%dI" % cnt, f.read(4 * cnt)))
                        f.seek(here)
                nxt = f.read(4)
                if (tags.get(254) or [1])[0] == 0 and tags.get(259):          # NewSubfileType 0: la imagen
                    return tags[259][0]
                todo += tags.get(330) or []                                     # SubIFDs
                if len(nxt) == 4:
                    todo.append(struct.unpack(e + "I", nxt)[0])
    except (OSError, struct.error):
        return None
    return None


def dng_quality(dngs, sample: int = 6) -> Tuple[List[str], float]:
    """(problemas, MB de media) de los DNG de DxO: que sean DeepPRIME XD3 (lo dice su nombre, «…-DxO_DeepPRIME
    XD3.dng») y que la imagen vaya en JPEG XL. Se miran unos pocos repartidos (la cabecera, no la foto entera)."""
    dngs = [Path(q) for q in dngs]
    if not dngs:
        return [], 0.0
    mb = sum(q.stat().st_size for q in dngs if q.exists()) / len(dngs) / 1e6
    malas = []
    otro = sorted({q.stem.split("-DxO_", 1)[1] for q in dngs if "-DxO_" in q.stem} - {"DeepPRIME XD3"})
    if otro:
        malas.append(f"no son DeepPRIME XD3 ({', '.join(otro[:2])})")
    paso = max(1, len(dngs) // sample)
    comp = {dng_compression(q) for q in dngs[::paso][:sample]} - {None}
    if comp - {DNG_JPEG_XL}:
        malas.append("sin comprimir en JPEG XL (pesan varias veces más)")
    return malas, mb


def dng_complete(path) -> bool:
    """Igual que _dng_complete, pero recuerda los ya comprobados (mismo tamaño y fecha → mismo resultado)."""
    try:
        st = os.stat(path)
    except OSError:
        return False
    k = (str(path), st.st_size, st.st_mtime_ns)
    if k not in _DNG_OK:
        if len(_DNG_OK) > 20000:
            _DNG_OK.clear()
        _DNG_OK[k] = _dng_complete(path)
    return _DNG_OK[k]


def _dng_complete(path) -> bool:
    """¿El DNG está entero? Un DNG dice dónde están todos sus datos de imagen; si el archivo termina antes
    (DxO se cerró a mitad de escribirlo), está cortado y NO cuenta como hecho."""
    import struct
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        head = f.read(8)
        if head[:2] == b"II": e = "<"
        elif head[:2] == b"MM": e = ">"
        else: return False
        if struct.unpack(e + "H", head[2:4])[0] != 42: return False
        first = struct.unpack(e + "I", head[4:8])[0]
        need, seen, todo = 0, set(), [first]
        TS = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4, 16: 8}
        def vals(typ, cnt, raw_off):
            sz = TS.get(typ, 1) * cnt
            if sz <= 4: data = raw_off
            else:
                off = struct.unpack(e + "I", raw_off)[0]
                if off + sz > size: return None
                f.seek(off); data = f.read(sz)
            if typ == 3: return list(struct.unpack(e + "%dH" % cnt, data[:2 * cnt]))
            if typ in (4, 13): return list(struct.unpack(e + "%dI" % cnt, data[:4 * cnt]))
            return []
        while todo:
            off = todo.pop()
            if off in seen or off == 0 or off + 2 > size: continue
            seen.add(off)
            f.seek(off); n = struct.unpack(e + "H", f.read(2))[0]
            ents = f.read(12 * n)
            if len(ents) < 12 * n: return False
            tags = {}
            for i in range(n):
                tag, typ, cnt = struct.unpack(e + "HHI", ents[12 * i:12 * i + 8])
                tags[tag] = (typ, cnt, ents[12 * i + 8:12 * i + 12])
            nxt = f.read(4)
            if len(nxt) == 4: todo.append(struct.unpack(e + "I", nxt)[0])
            if 330 in tags:
                v = vals(*tags[330]); todo += v or []
            for o_tag, c_tag in ((273, 279), (324, 325)):
                if o_tag in tags and c_tag in tags:
                    offs, cnts = vals(*tags[o_tag]), vals(*tags[c_tag])
                    if offs is None or cnts is None: return False
                    for a, b in zip(offs, cnts): need = max(need, a + b)
        return need > 0 and need <= size


# --------------------------------------------------------------------------
# Eventos grandes por TANDAS: mientras DxO trabaja (GPU/Neural Engine), las fotos que ya tiene suben a Imagen por
# tandas (red). Así, al terminar DxO, Imagen ya tiene casi todo subido y editado. Medido con 480 NEF (65 MB por DNG):
# DxO ~10 s/foto, subida a Imagen ~5 s/foto (12 MB/s): la subida le sigue el paso a DxO.
# --------------------------------------------------------------------------
TANDA_PREFIX = "Tanda "


def tanda_size(n: int) -> int:
    """Fotos por tanda para un evento de `n` fotos; 0 = sin tandas (todo seguido, como siempre).
    RAWFLOW_TANDAS=0 las desactiva; RAWFLOW_TANDA=k fuerza tandas de k fotos (pruebas)."""
    import math
    if os.environ.get("RAWFLOW_TANDAS", "1") == "0":
        return 0
    forced = os.environ.get("RAWFLOW_TANDA", "") or os.environ.get("RAWFLOW_TANDA1", "")
    if forced.isdigit() and 0 < int(forced) < n:
        return int(forced)
    if n < 60:
        return 0
    return max(30, math.ceil(n / 5))


def dng_base(p) -> str:
    """«DSC01592-DxO_DeepPRIME XD3.dng» → «dsc01592» (el nombre de la foto, igual que el RAW y el JPEG)."""
    return Path(p).stem.split("-DxO")[0].lower()


def jpg_stems(folder: Path) -> set:
    """Nombres (sin extensión, en minúsculas) de los JPEG visibles de una carpeta."""
    if not Path(folder).is_dir():
        return set()
    return {p.stem.lower() for p in Path(folder).iterdir()
            if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg") and not p.name.startswith(".")}


# ---- candado de Imagen: ninguna foto sigue (ni a Retouch4me ni a las finales) sin las ediciones de Imagen
IMAGEN_MARK = b"crs:Temperature"     # Imagen SIEMPRE fija el balance de blancos y Camera Raw lo guarda así: dentro
                                      # del DNG (XMP) y en los metadatos del JPEG que exporta Bridge. Un DNG de DxO
                                      # sin Imagen, o un JPEG exportado sin Imagen, no lo llevan (medido: 1.077 fotos)
NIVEL_MARK = b"rawflow:Nivelado"      # (8-dic-2026) o editada por RawFlow en vez de Imagen (ver nivelar.py): vale igual
EDIT_MARKS = (IMAGEN_MARK, NIVEL_MARK)


def _xmp_blocks(p: Path) -> Optional[List[bytes]]:
    """XMP de un DNG/TIFF (etiqueta 700 del primer IFD) o de un JPEG (segmentos APP1). None = no se pudo leer
    la estructura (entonces se busca en el archivo entero)."""
    import struct
    try:
        with open(p, "rb") as f:
            head = f.read(16)
            if head[:2] in (b"II", b"MM"):                         # DNG / TIFF
                e = "<" if head[:2] == b"II" else ">"
                magic, off = struct.unpack(e + "HI", head[2:8])
                if magic != 42:
                    return None
                f.seek(off)
                n = struct.unpack(e + "H", f.read(2))[0]
                if not 0 < n < 1000:
                    return None
                for _ in range(n):
                    tag, typ, cnt, val = struct.unpack(e + "HHII", f.read(12))
                    if tag == 700:
                        if cnt <= 4 or cnt > 64_000_000:
                            return None
                        f.seek(val)
                        return [f.read(cnt)]
                return []
            if head[:2] == b"\xff\xd8":                              # JPEG: APP1 hasta el comienzo de la imagen
                f.seek(2)
                out = []
                while True:
                    m = f.read(4)
                    if len(m) < 4 or m[0] != 0xFF:
                        return out if out else None
                    kind, size = m[1], struct.unpack(">H", m[2:4])[0]
                    if kind == 0xDA:                                 # empieza la imagen: ya no hay más metadatos
                        return out
                    data = f.read(max(0, size - 2))
                    if kind == 0xE1 and b"ns.adobe.com/x" in data[:64]:
                        out.append(data)
    except (OSError, struct.error):
        return None
    return None


def has_imagen_edits(p) -> bool:
    """¿Lleva esta foto (DNG de «2 DNGs» o JPEG de «Imagen AI» / «Fotos finales») las ediciones de Imagen?
    Lee solo sus metadatos (milisegundos); si no se entiende su estructura, busca en el archivo entero."""
    p = Path(p)
    side = p.with_suffix(".xmp")                                     # Imagen por clave API: .xmp al lado del DNG
    try:
        if side.exists() and any(m in side.read_bytes() for m in EDIT_MARKS):
            return True
    except OSError:
        pass
    blocks = _xmp_blocks(p)
    if blocks is not None:
        return any(m in b for b in blocks for m in EDIT_MARKS)
    try:
        with open(p, "rb") as f:
            tail = b""
            while True:
                chunk = f.read(1_000_000)
                if not chunk:
                    return False
                if any(m in tail + chunk for m in EDIT_MARKS):
                    return True
                tail = chunk[-32:]
    except OSError:
        return False


def parse_volume_health(text: str) -> List[Tuple[str, str, str]]:
    """Líneas «G|MI BODA|Warning» (salida de failing_drives) → [("G", "MI BODA", "Warning")], sin las sanas."""
    out = []
    for line in (text or "").splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) == 3 and len(parts[0]) == 1 and parts[0].isalpha() and parts[2] and parts[2] != "Healthy":
            out.append((parts[0].upper(), parts[1], parts[2]))
    return out


def failing_drives(timeout: float = 15.0) -> List[Tuple[str, str, str]]:
    """(9-dic-2026, «XV años») Unidades que Windows marca con avería (Get-Volume: HealthStatus ≠ Healthy). La memoria
    USB G: «MI BODA» daba errores de lectura (eventos 51/153 de «disk») justo cuando Retouch4me se cayó (17:41) y cada
    vez que se abría Luminar (18:18, 18:21, 18:23, 18:24): las 4 veces se quedó en blanco. Sin ella, Luminar abrió en
    13 s. Solo Windows; [] si no se puede saber."""
    if SYSTEM != "Windows":
        return []
    cmd = ("Get-Volume | Where-Object { $_.DriveLetter } | ForEach-Object "
           "{ \"$($_.DriveLetter)|$($_.FileSystemLabel)|$($_.HealthStatus)\" }")
    try:
        # (5.25, fallos.log 16-dic 02:22:05: UnicodeDecodeError 0xa5) PowerShell escribe en la página OEM, no UTF-8:
        # con «text=True» a secas, una etiqueta con Ñ/acentos rompía la lectura y la revisión de discos no salía
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True,
                           timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **TEXT)
        return parse_volume_health(r.stdout)
    except Exception:  # noqa: BLE001
        return []


def diag_dir() -> Path:
    """%APPDATA%\\RawFlow\\diagnostico (Windows) o ~/Library/Application Support/RawFlow/diagnostico (Mac); en
    pruebas, la carpeta temporal de esa ejecución."""
    if os.environ.get("RAWFLOW_SIN_APPS") == "1":
        return TEST_DIR / "diagnostico"
    if SYSTEM == "Windows":
        return Path(os.environ.get("APPDATA") or Path.home()) / "RawFlow" / "diagnostico"
    return Path.home() / "Library/Application Support/RawFlow/diagnostico"


# (5.25) 16-dic-2026, «Boda - 12 dic 2026»: a las 02:37:23 se abrió el Tráiler automático y, como hace al abrirse,
# cerró DxO PureRAW «para ir más rápido» a mitad del paso 2 (272 de 423; RawFlow lo reabrió con las 151 que faltaban).
# Mientras un evento corre, RawFlow deja este archivo: un programa que lo vea con el pid vivo NO debe cerrar las apps de
# EVENT_APPS (las usa el evento). Se borra al terminar; si RawFlow se cae, queda con un pid muerto (= no hay evento).
EVENT_APPS = ["PureRAWv6.exe", "PureRAWv6_saver.exe", "ImagenAI.exe", "Adobe Bridge.exe", "Luminar Neo.exe",
              "CineSlide.exe", "JPEGmini Pro.exe", "Retouch4me*"]


def event_mark_path() -> Path:
    if os.environ.get("RAWFLOW_SIN_APPS") == "1":
        return TEST_DIR / "evento_en_marcha.json"
    if SYSTEM == "Windows":
        return Path(os.environ.get("APPDATA") or Path.home()) / "RawFlow" / "evento_en_marcha.json"
    return Path.home() / "Library/Application Support/RawFlow/evento_en_marcha.json"


def event_mark(event) -> None:
    """Deja «evento en marcha» (ver EVENT_APPS). Nunca falla: es un aviso para otros programas."""
    import json
    from datetime import datetime as _dt
    try:
        p = event_mark_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({"pid": os.getpid(), "evento": Path(event).name, "carpeta": str(event),
                                   "desde": _dt.now().isoformat(timespec="seconds"), "no_cerrar": EVENT_APPS,
                                   "que_es": "RawFlow está procesando un evento: no cierres estas apps"},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def event_unmark() -> None:
    """Quita la marca, solo si es de este proceso (otro RawFlow pudo empezar otro evento)."""
    import json
    p = event_mark_path()
    try:
        if json.loads(p.read_text(encoding="utf-8")).get("pid") == os.getpid():
            p.unlink()
    except (OSError, ValueError, AttributeError):
        pass


def event_running() -> Optional[dict]:
    """La marca de un evento en marcha con su pid vivo, o None."""
    import json
    try:
        d = json.loads(event_mark_path().read_text(encoding="utf-8"))
        import psutil
        return d if isinstance(d, dict) and psutil.pid_exists(int(d.get("pid", 0))) else None
    except Exception:  # noqa: BLE001
        return None


def trailer_just_opened(window_s: float = 90.0) -> bool:
    """(5.25) ¿Se abrió el Tráiler automático hace menos de window_s? Al abrirse cierra DxO y Retouch4me (sus versiones
    sin la marca de event_mark): así el registro dice quién cerró la app en vez de «se cerró» sin más."""
    if SYSTEM != "Windows":
        return False
    try:
        import psutil
        import time as _t
        now = _t.time()
        for p in psutil.process_iter(["name", "create_time"]):
            if ((p.info.get("name") or "").lower().startswith("trailerautomatico")
                    and now - (p.info.get("create_time") or 0) < window_s):
                return True
    except Exception:  # noqa: BLE001
        return False
    return False


KEEP_BAD_JPEGS = 10           # JPEG malos guardados como prueba (~12 MB cada uno): los más nuevos


def keep_bad_jpeg(p, dng_dir=None) -> Optional[Path]:
    """(9-dic-2026, «XV años»: Bridge sacó IMG_1408.jpg sin las ediciones de Imagen y el arreglo lo BORRÓ: no quedó
    nada para saber por qué) El JPEG sin Imagen se MUEVE a «diagnostico» con un .txt de lo que se sabe (su XMP, el de
    su DNG, horas), en vez de borrarlo. Devuelve dónde quedó (None si no se pudo: entonces se borra, como antes)."""
    import time as _t
    p = Path(p)
    d = diag_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
        stem = d / f"{_t.strftime('%Y%m%d-%H%M%S')}-jpeg-sin-imagen-{p.stem}"

        def crs(q) -> str:
            data = b"".join(_xmp_blocks(q) or [])
            if not data:                              # estructura no entendida: el XMP esté donde esté
                raw = Path(q).read_bytes()
                i = raw.find(b"<x:xmpmeta")
                j = raw.find(b"</x:xmpmeta>", i)
                data = raw[i:j + 12] if 0 <= i < j else b""
            import re as _re
            keys = sorted({k.decode() for k in _re.findall(rb"crs:(\w+)", data)})
            return f"{len(data)} bytes de XMP · {len(keys)} ajustes crs: {', '.join(keys[:25])}"
        st = p.stat()
        lines = [f"JPEG: {p}", f"  {st.st_size} bytes · escrito {_t.strftime('%H:%M:%S', _t.localtime(st.st_mtime))}",
                 f"  {crs(p)}"]
        ddir = Path(dng_dir) if dng_dir else p.parent.parent / Path(OUTPUT_SUBFOLDER).name
        dng = next((q for q in ddir.glob("*.dng") if dng_base(q) == p.stem.lower()), None) if ddir.is_dir() else None
        if dng:
            ds = dng.stat()
            lines += [f"DNG: {dng}", f"  escrito {_t.strftime('%H:%M:%S', _t.localtime(ds.st_mtime))} · "
                      f"con Imagen: {has_imagen_edits(dng)}", f"  {crs(dng)}"]
        Path(str(stem) + ".txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        dest = Path(str(stem) + p.suffix.lower())
        shutil.move(str(p), str(dest))
        for old in sorted(d.glob("*-jpeg-sin-imagen-*.jp*g"))[:-KEEP_BAD_JPEGS]:
            old.unlink(missing_ok=True)
        return dest
    except OSError:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass
        return None


def without_imagen(paths) -> List[Path]:
    """Las que NO llevan las ediciones de Imagen."""
    return [Path(p) for p in paths if not has_imagen_edits(p)]


def source_stem(p) -> str:
    """De qué foto viene un JPEG ya numerado («37.jpg»): Camera Raw deja en sus metadatos el nombre del RAW original
    (xmpMM:PreservedFileName) y el del DNG (crs:RawFileName). «EDN_4441.NEF» → «edn_4441». '' si no lo dice."""
    import re
    blocks = _xmp_blocks(Path(p)) or []
    data = b"".join(blocks)
    for key in (rb"PreservedFileName", rb"RawFileName"):
        m = re.search(key + rb'(?:="|>)([^"<]+)', data)
        if m:
            name = m.group(1).decode("utf-8", "replace").strip()
            return dng_base(Path(name)).rsplit(".", 1)[0].lower() if name else ""
    return ""


def processed_stems(out_dir: Path) -> set:
    """Nombres base de RAW que ya tienen su DNG procesado (DSC0001-DxO_….dng)."""
    done = set()
    if out_dir.is_dir():
        for p in out_dir.iterdir():
            if p.suffix.lower() == ".dng" and "-DxO" in p.stem and dng_complete(p):
                done.add(p.stem.split("-DxO")[0].lower())
    return done


def files_settled(paths, wait: float = 0.6) -> bool:
    """True si ninguno de los archivos cambia de tamaño en `wait` segundos (ya se terminaron de escribir)."""
    import time as _t
    def sizes():
        out = {}
        for p in paths:
            try:
                out[str(p)] = os.path.getsize(p)
            except OSError:
                out[str(p)] = -1
        return out
    a = sizes()
    _t.sleep(wait)
    return a == sizes() and all(v > 0 for v in a.values())


def remove_broken_dngs(out_dir: Path) -> List[str]:
    """Borra los DNG cortados (para que DxO los vuelva a hacer). Devuelve sus nombres."""
    gone = []
    if out_dir.is_dir():
        for p in out_dir.glob("*.dng"):
            try:
                if not dng_complete(p):
                    p.unlink()
                    gone.append(p.name)
            except OSError:
                pass
    return gone


def collect_dxo_dngs(event_dir: Path, subfolder: str = OUTPUT_SUBFOLDER) -> int:
    """Windows: PureRAW, lanzado en modo plugin, deja cada DNG JUNTO a su RAW e ignora la carpeta de destino del
    preajuste y la de sus ajustes guardados (medido el 23-nov-2026 con PureRAW 6: los 5 DNG salieron en «1 Original» y
    RawFlow esperaba en «2 DNGs» hasta dar «DxO no empezó»). Aquí se pasan a «2 DNGs» los que ya están completos; uno
    que PureRAW aún escribe no se deja mover (Windows lo tiene abierto) y entra en la siguiente vuelta.
    Solo se toca un «X-DxO….dng» que tiene su RAW «X» al lado: un DNG que venía así de la cámara o de la memoria se queda.
    Devuelve cuántos movió. En Mac no hace nada (allí PureRAW sí respeta el destino)."""
    if SYSTEM != "Windows":
        return 0
    out_dir = Path(event_dir) / subfolder
    moved = 0
    for d in (raw_dir(event_dir), raw_dir(event_dir) / GOOD_SUBFOLDER):
        if not d.is_dir():
            continue
        try:
            files = [p for p in d.iterdir() if p.is_file()]
        except OSError:
            continue
        fuentes = {p.stem.lower() for p in files if p.suffix.lower() in RAW_EXTENSIONS and "-DxO" not in p.stem}
        for p in files:
            if p.suffix.lower() != ".dng" or "-DxO" not in p.stem or dng_base(p) not in fuentes:
                continue
            try:
                if not dng_complete(p):
                    continue
                out_dir.mkdir(parents=True, exist_ok=True)
                os.replace(p, out_dir / p.name)
                moved += 1
            except OSError:
                continue                # PureRAW aún lo tiene abierto: en la siguiente vuelta
    return moved

def remove_partial_dxo_dngs(event_dir: Path) -> int:
    """Windows: borra los DNG A MEDIAS que PureRAW dejó junto a su RAW (se cortó o se canceló mientras escribía), para
    que se vuelvan a hacer. Llamar después de collect_dxo_dngs (los completos ya pasaron a «2 DNGs») y con PureRAW
    cerrado. Solo toca un «X-DxO….dng» incompleto que tiene su RAW «X» al lado. Devuelve cuántos borró."""
    if SYSTEM != "Windows":
        return 0
    gone = 0
    for d in (raw_dir(event_dir), raw_dir(event_dir) / GOOD_SUBFOLDER):
        if not d.is_dir():
            continue
        try:
            files = [p for p in d.iterdir() if p.is_file()]
        except OSError:
            continue
        fuentes = {p.stem.lower() for p in files if p.suffix.lower() in RAW_EXTENSIONS and "-DxO" not in p.stem}
        for p in files:
            if p.suffix.lower() == ".dng" and "-DxO" in p.stem and dng_base(p) in fuentes:
                try:
                    if not dng_complete(p):
                        p.unlink()
                        gone += 1
                except OSError:
                    pass
    return gone


def raw_dir(event_dir: Path) -> Path:
    """Donde están los RAW del evento: <evento>/Original (o la propia carpeta si es antigua)."""
    sub = event_dir / RAW_SUBFOLDER
    return sub if sub.is_dir() else event_dir


APARTADAS = ".rawflow_apartadas.json"     # en «2 DNGs»: fotos que un paso no pudo hacer tras todos sus reintentos


def apartadas(event_dir: Path) -> Dict[str, str]:
    """{nombre base en minúsculas: motivo} de las fotos apartadas del evento (el resto sigue sin ellas)."""
    import json
    try:
        d = json.loads((Path(event_dir) / OUTPUT_SUBFOLDER / APARTADAS).read_text(encoding="utf-8"))
        return {str(k).lower(): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def apartar(event_dir: Path, stems: Iterable[str], motivo: str) -> None:
    """Aparta esas fotos del resto del evento (se guarda al momento: un reintento tampoco se atasca con ellas)."""
    import json
    d = apartadas(event_dir)
    for s in stems:
        d.setdefault(str(s).lower(), motivo)
    f = Path(event_dir) / OUTPUT_SUBFOLDER / APARTADAS
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def good_raws(event_dir: Path, exts: Optional[set] = None) -> List[Path]:
    """Los RAW que siguen el proceso: los de «1 Original» (aún sin separar, o de antes de la Selección IA) y los de
    «1 Original/Fotos buenas». Nunca los de «Fotos malas»."""
    exts = exts or RAW_EXTENSIONS
    out: List[Path] = []
    for d in (raw_dir(event_dir), raw_dir(event_dir) / GOOD_SUBFOLDER):
        if d.is_dir():
            todos = [p for p in d.iterdir() if p.is_file() and not p.name.startswith(".")]
            fuentes = {p.stem.lower() for p in todos if p.suffix.lower() in RAW_EXTENSIONS and "-DxO" not in p.stem}
            # Windows: PureRAW deja su DNG («X-DxO_….dng») junto al RAW «X» hasta que pasa a «2 DNGs». Ese DNG es el
            # RESULTADO de una foto, no otra foto: contado como RAW, uno a medias (DxO cortado) se mandaba a revelar
            # como si fuera nuevo y el paso nunca terminaba.
            out += [p for p in todos if p.suffix.lower() in exts
                    and not (p.suffix.lower() == ".dng" and "-DxO" in p.stem and dng_base(p) in fuentes)
                    and not is_named_dng(p)]       # (14-dic-2026) los DNG ya renombrados al acabar: no son fotos nuevas
    return sorted(out, key=lambda p: p.name)


BAD_DNG_SUBFOLDER = "DxO"   # (7-dic-2026) «1 Original/Fotos malas/DxO»: los DNG de las malas, hasta el final.
# FUERA de «DNGs»: la app de Imagen (Windows) mira también sus subcarpetas y no creaba el proyecto («Imagen ve 6
# fotos en la carpeta y hay 5 DNG», prueba real del 7-dic). La ventana «Fotos malas» y sus cuentas no miran subcarpetas.


def parked_dir(event_dir: Path) -> Path:
    return raw_dir(event_dir) / BAD_SUBFOLDER / BAD_DNG_SUBFOLDER


def _dng_index(*dirs: Path) -> Dict[str, Path]:
    """{nombre base del RAW: su DNG de DxO completo} de esas carpetas (sin subcarpetas)."""
    out: Dict[str, Path] = {}
    for d in dirs:
        if d.is_dir():
            ok = processed_stems(d)                      # los completos (comprobados enteros: dng_complete)
            for p in d.iterdir():
                if p.is_file() and p.suffix.lower() == ".dng" and "-DxO" in p.stem and dng_base(p) in ok:
                    out.setdefault(dng_base(p), p)
    return out


def _raw_files(d: Path) -> List[Path]:
    """Los RAW de la cámara en esa carpeta (no los DNG que hizo DxO)."""
    return [p for p in d.iterdir() if p.is_file() and p.suffix.lower() in RAW_EXTENSIONS and "-DxO" not in p.stem
            and not p.name.startswith(".")] if d.is_dir() else []


def park_bad_dngs(event_dir: Path) -> int:
    """(7-dic-2026) Con DxO antes de la Selección IA, cada foto mala ya tiene su DNG: ese DNG va a «Fotos malas/DxO»
    (así Imagen y los demás no lo ven) y vuelve a «DNGs» si recuperas la foto. Devuelve cuántos movió."""
    raw = raw_dir(event_dir)
    dngs = Path(event_dir) / OUTPUT_SUBFOLDER
    parked = parked_dir(event_dir)
    bad = {p.stem.lower() for p in _raw_files(raw / BAD_SUBFOLDER)}
    good = {p.stem.lower() for p in _raw_files(raw) + _raw_files(raw / GOOD_SUBFOLDER)}
    n = 0
    for d in (raw, raw / GOOD_SUBFOLDER):                # una mala ya sin RAW que tú pasaste a mano a «Fotos buenas»:
        for base, p in _dng_index(d).items():            # es un DNG hecho, no una foto que revelar → con los DNG
            if base not in good and not (dngs / p.name).exists():
                dngs.mkdir(parents=True, exist_ok=True)
                os.replace(p, dngs / p.name)
                n += 1
    for src, dst, want in ((dngs, parked, bad), (parked, dngs, good)):
        for base, p in _dng_index(src).items():
            if base in want:
                dst.mkdir(parents=True, exist_ok=True)
                if not (dst / p.name).exists():
                    os.replace(p, dst / p.name)
                    n += 1
    return n


def delete_originals(event_dir: Path) -> Tuple[int, int, List[str]]:
    """(7-dic-2026, pedido: «elimina las originales y deja solo la de DxO») Borra PARA SIEMPRE cada RAW cuyo DNG de DxO
    está completo (comprobado entero, ver dng_complete). El de una foto mala ocupa su sitio en «Fotos malas» (con su
    motivo), así se puede seguir recuperando. Los RAW sin DNG (DxO no los revela) se quedan.
    Devuelve (borrados, bytes liberados, nombres que se quedaron)."""
    raw = raw_dir(event_dir)
    dngs = Path(event_dir) / OUTPUT_SUBFOLDER
    parked = parked_dir(event_dir)
    park_bad_dngs(event_dir)
    idx = _dng_index(dngs, parked)
    n, freed, kept, renamed = 0, 0, [], {}
    for d in (raw, raw / GOOD_SUBFOLDER, raw / BAD_SUBFOLDER):
        for p in _raw_files(d):
            dng = idx.get(p.stem.lower())
            if dng is None or not dng.is_file():
                kept.append(p.name)
                continue
            if d.name == BAD_SUBFOLDER and d != raw:     # la mala: su DNG se queda en su lugar, con su motivo
                target = d / dng.name
                if not target.exists():
                    os.replace(dng, target)
                renamed[p.name] = target.name
            try:
                size = p.stat().st_size
                p.unlink()
            except OSError:
                kept.append(p.name)
                continue
            n, freed = n + 1, freed + size
            for side in (p.with_suffix(".xmp"), p.with_suffix(".XMP")):
                side.unlink(missing_ok=True)
    if renamed:                                          # «motivos.txt»: el motivo pasa al nombre del DNG
        f = raw / BAD_SUBFOLDER / "motivos.txt"
        try:
            lines = f.read_text(encoding="utf-8").splitlines()
            out = []
            for line in lines:
                name, tab, why = line.partition("\t")
                out.append(renamed.get(name, name) + tab + why if tab else line)
            f.write_text("\n".join(out) + "\n", encoding="utf-8")
        except OSError:
            pass
    for d in (parked, raw / GOOD_SUBFOLDER):             # carpetas que quedaron vacías
        try:
            d.rmdir()
        except OSError:
            pass
    return n, freed, kept


def clean_original(event_dir: Path, final: Path) -> Tuple[int, int]:
    """(7-dic-2026, pedido: «Fotos malas, Imagen AI, Retouch4me, .rawflow_jpegmini… ESOS LOS ELIMINAS, y en Original
    dejas los DNGs comprimidos») Con el evento terminado y revisado, en «1 Original» queda solo la carpeta «DNGs».
    Se borran para siempre los JPEG de paso («Imagen AI», «JPEG sin Imagen», «Retouch4me»), «Fotos malas» y las marcas
    de RawFlow. Nunca lo que todavía hace falta: un RAW que DxO no reveló se queda (y su carpeta), y `final` (la
    carpeta de las fotos entregadas, que según los pasos encendidos puede ser «1 Original/Retouch4me») no se toca;
    sin fotos en `final` no se borra nada.
    Devuelve (archivos borrados, bytes liberados)."""
    import shutil
    ev = Path(event_dir)
    raw = raw_dir(ev)
    if not raw.is_dir():
        return 0, 0
    final = Path(final).resolve()
    if not final.is_dir() or not any(not q.name.startswith(".") for q in final.glob("*.jp*g")):
        return 0, 0
    gone = [ev / IMAGEN_SUBFOLDER, ev / JPEG_SIN_SUBFOLDER, ev / FINAL_SUBFOLDER]
    gone = [d for d in gone if d.resolve() != final and d.resolve() not in final.parents]
    bad = raw / BAD_SUBFOLDER
    if not _raw_files(bad):
        gone.append(bad)                                 # (un RAW sin DNG dentro: se queda, es la única copia)
    n = size = 0
    for d in gone:
        if not d.is_dir():
            continue
        for q in d.rglob("*"):
            if q.is_file():
                try:
                    n, size = n + 1, size + q.stat().st_size
                except OSError:
                    pass
        shutil.rmtree(d, ignore_errors=True)
    for q in list(raw.glob(".rawflow_*")):               # marcas (JPEGmini…): sueltas en «1 Original»
        if q.is_file():
            q.unlink(missing_ok=True)
    return n, size


# (14-dic-2026, el usuario: «en la carpeta Original saca los DNGs de la carpeta y solo déjalos afuera dentro de la
# carpeta Original renombrados así: Boda - 5 dic 2026 -1, -2, -3…») Al final, los DNG de DxO van sueltos en «Original»
# con el nombre del evento y el número de SU foto final («7.jpg» ↔ «Boda - 5 dic 2026 -7.dng»). Así se reconocen:
# son DNG (también una extensión de RAW), pero son el RESULTADO de DxO, no fotos por procesar.
_NAMED_DNG = re.compile(r" -\d+$")


def is_named_dng(p) -> bool:
    """¿Un DNG ya renombrado al acabar («Boda - 5 dic 2026 -7.dng»)?"""
    p = Path(p)
    return p.suffix.lower() == ".dng" and bool(_NAMED_DNG.search(p.stem))


def named_dngs(event_dir) -> List[Path]:
    """Los DNG renombrados sueltos en «Original» (evento terminado), por su número."""
    raw = Path(event_dir) / RAW_SUBFOLDER
    if not raw.is_dir():
        return []
    out = [q for q in raw.iterdir() if q.is_file() and not q.name.startswith(".") and is_named_dng(q)]
    return sorted(out, key=lambda q: int(_NAMED_DNG.search(q.stem).group(0)[2:]))


def rename_dngs(event_dir, final) -> Tuple[int, List[str]]:
    """Saca los DNG de «Original/DNGs» a «Original» como «<evento> -N.dng», N = el número de su foto final (lo dicen
    los metadatos de la final, `source_stem`); los que no tengan final van detrás, en orden de nombre. Su .xmp (las
    ediciones de Imagen) se lleva el mismo nombre. Nunca pisa nada: si el nombre ya existe, ese DNG se queda donde
    estaba. Las «Tanda N» (enlaces a los mismos DNG) se quitan solo si de verdad son el mismo archivo. Si «DNGs»
    queda vacía (o solo con marcas de RawFlow), se quita. Solo renombra: no copia ni borra ninguna foto.
    Devuelve (DNG movidos, avisos)."""
    ev = Path(event_dir)
    src = ev / OUTPUT_SUBFOLDER
    raw = ev / RAW_SUBFOLDER
    avisos: List[str] = []
    if not src.is_dir() or not raw.is_dir():
        return 0, avisos
    dngs = sorted((q for q in src.iterdir() if q.is_file() and q.suffix.lower() == ".dng"
                   and not q.name.startswith(".")), key=lambda q: q.name.lower())
    if not dngs:
        return 0, avisos
    numero: Dict[str, int] = {}                          # «dsc1000» → 7 (su final es «7.jpg»)
    fin = Path(final) if final else None
    if fin is not None and fin.is_dir():
        for j in fin.iterdir():
            if j.suffix.lower() in (".jpg", ".jpeg") and j.stem.isdigit() and not j.name.startswith("."):
                s = source_stem(j) or ""
                if s and s not in numero:
                    numero[s] = int(j.stem)
    usados = {int(_NAMED_DNG.search(q.stem).group(0)[2:]) for q in named_dngs(ev)}
    siguiente = max(list(numero.values()) + list(usados) + [0]) + 1
    plan = []
    for q in dngs:
        n = numero.get(dng_base(q))
        if n is None or n in usados:
            n = siguiente
            siguiente += 1
        usados.add(n)
        plan.append((q, raw / f"{ev.name} -{n}.dng"))
    movidos = 0
    inodos = set()
    for q, dest in plan:
        if dest.exists():
            avisos.append(f"«{dest.name}» ya existía: «{q.name}» se queda en «{OUTPUT_SUBFOLDER}»")
            continue
        try:
            ino = os.stat(q).st_ino
            _rename_retry(q, dest)
        except OSError as e:
            avisos.append(f"No pude mover «{q.name}» ({str(e).splitlines()[0][:60]})")
            continue
        movidos += 1
        inodos.add(ino)
        for x in (q.with_suffix(".xmp"), q.with_suffix(".XMP")):    # sus ediciones de Imagen, con el mismo nombre
            if x.is_file():
                try:
                    if not dest.with_suffix(".xmp").exists():
                        _rename_retry(x, dest.with_suffix(".xmp"))
                except OSError:
                    pass
                break
    for t in [d for d in src.iterdir() if d.is_dir() and d.name.startswith("Tanda ")]:
        for f in list(t.iterdir()):
            try:
                if f.is_file() and os.stat(f).st_ino in inodos:   # el mismo archivo (enlace): fuera
                    f.unlink()
            except OSError:
                pass
        try:
            t.rmdir()
        except OSError:
            pass
    resto = [q for q in src.iterdir() if not (q.is_file() and q.name.startswith(".rawflow"))]
    if not resto:
        for q in list(src.iterdir()):
            q.unlink(missing_ok=True)
        try:
            src.rmdir()
        except OSError:
            pass
    return movidos, avisos


def pending_raws(event_dir: Path, subfolder: str = OUTPUT_SUBFOLDER, exts: Optional[set] = None) -> List[str]:
    done = processed_stems(event_dir / subfolder)
    skip = apartadas(event_dir)
    return [str(p) for p in good_raws(event_dir, exts) if p.stem.lower() not in done and p.stem.lower() not in skip]


def kill_pureraw_batches() -> None:
    """Cierra cualquier PureRAW que RawFlow dejara procesando un lote (por un corte o un reintento). Medido: si hay
    uno vivo, PureRAW abre el lote nuevo con la lista VACÍA y no procesa nada, sin avisar."""
    if SYSTEM == "Windows":
        try:
            ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*DxO-BatchFile-RawFlow*' "
                  "-and $_.Name -like 'PureRAW*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass
        return
    if SYSTEM != "Darwin":
        return
    try:
        if subprocess.run(["pgrep", "-f", "DxO-BatchFile-RawFlow"], capture_output=True).returncode == 0:
            subprocess.run(["pkill", "-f", "DxO-BatchFile-RawFlow"], capture_output=True)
            import time as _t
            for _ in range(20):
                if subprocess.run(["pgrep", "-f", "DxO-BatchFile-RawFlow"], capture_output=True).returncode != 0:
                    break
                _t.sleep(0.25)
    except Exception:
        pass


def close_pureraw_helper(batch: Path) -> None:
    """Cierra la ventanita «¡Listo!» que deja el modo plugin al terminar."""
    try:
        if SYSTEM == "Darwin":
            subprocess.run(["pkill", "-f", batch.name], capture_output=True)
        elif SYSTEM == "Windows":
            ps = (f"Get-CimInstance Win32_Process | Where-Object {{ $_.CommandLine -like '*{batch.name}*' }}"
                  " | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        pass
