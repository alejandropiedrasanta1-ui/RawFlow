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
from collections.abc import Callable, Iterable

import psutil

from rawflow import carpeta

SYSTEM = platform.system()  # "Darwin", "Windows", "Linux"

# Pruebas (RAWFLOW_SIN_APPS=1): registro y ajustes en una carpeta temporal propia de esa ejecución, nunca en los de
# verdad (26-nov-2026: al compilar, las pruebas escribían en registro.log y cambiaban la pantalla donde se abre).
TEST_DIR = carpeta.PRUEBAS


def user_settings():
    """Los ajustes de RawFlow (Windows: ajustes.ini en su carpeta, 24-dic-2026, antes el registro; Mac: sus preferencias); en
    pruebas, un .ini temporal. Los mismos para la ventana y para el pipeline (4-dic-2026: el pipeline leía los de verdad
    también en las pruebas)."""
    from PySide6.QtCore import QSettings
    if carpeta.nueva():
        carpeta.datos().mkdir(parents=True, exist_ok=True)
        return QSettings(str(carpeta.datos() / "ajustes.ini"), QSettings.Format.IniFormat)
    if os.environ.get("RAWFLOW_SIN_APPS") == "1":
        TEST_DIR.mkdir(parents=True, exist_ok=True)
        return QSettings(str(TEST_DIR / "ajustes.ini"), QSettings.Format.IniFormat)
    return QSettings("RawFlow", "RawFlow")


_SIN_TEXTO = ((MemoryError, "el equipo se quedó sin memoria"), (TimeoutError, "tardó demasiado en contestar"))


def error_text(e: BaseException, n: int = 0) -> str:
    """Lo que dice un error, nunca vacío (con `n`: solo su primera línea, hasta n letras). 23-dic-2026, «reintenta los pasos
    para ver que nada esté fallando»: MemoryError y TimeoutError no traen texto, y con «str(e).splitlines()[0]» el propio
    reintento se caía («list index out of range») y paraba el evento."""
    t = str(e).strip()
    if not t:
        t = next((v for k, v in _SIN_TEXTO if isinstance(e, k)), "error sin explicación") + f" ({type(e).__name__})"
    return t.splitlines()[0][:n].rstrip() if n else t


def segun(n: int, texto: str) -> str:
    """El texto en singular o en plural: «{n} foto[s] [va|van] sin retocar» → «1 foto va sin retocar», «1,044 fotos van sin
    retocar». (23-dic-2026: los avisos decían «1 foto(s) salieron cortadas».)"""
    def elige(m) -> str:
        una, _, varias = m.group(1).rpartition("|")
        return una if n == 1 else varias
    return re.sub(r"\[([^\[\]]*)\]", elige, texto).replace("{n}", f"{n:,}")


def resume_text(done: int, left: int) -> str:
    """«661 ya estaban hechas; sigo con las 177 que faltan.» (la pantalla de proceso saca de ahí «661 / 838»). 23-dic-2026:
    al reintentar con una hecha decía «1 ya estaban hechas»."""
    return (f"{done} ya {'estaba hecha' if done == 1 else 'estaban hechas'}; sigo con "
            + (f"la {left} que falta." if left == 1 else f"las {left} que faltan."))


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
    vol: str = ""             # (23-dic-2026) cuál es (volume_id): en la misma letra puede haber ya otra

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



_MAC_UUID: dict = {}                     # memoria puesta → su número (diskutil tarda: se le pregunta una vez)
_TWINS: set = set()                      # identidades vistas en dos memorias puestas a la vez: ahí manda también la letra


def _dcim_born(root: str) -> str:
    """Cuándo se creó la carpeta DCIM de esa memoria, sin los cuartos de hora (FAT guarda la hora local); «» sin DCIM."""
    try:
        t = getattr(os.stat(os.path.join(root, "DCIM")), "st_birthtime", 0)
    except OSError:
        return ""
    return f"-{int(t) % 900:03d}" if t else ""


def volume_id(path: str) -> str:
    """(23-dic-2026) De qué memoria (o disco) es esa ruta; «» si no hay nada puesto o no se sabe. La misma en otra letra da
    lo mismo, y dos tarjetas con las MISMAS fotos (cámara de doble ranura), no. El número de serie solo no basta: las que
    vienen formateadas de fábrica lo comparten y hay cámaras que ponen siempre el mismo; con él va cuándo se creó su DCIM.
    Sin abrir ningún archivo: 0.05 ms."""
    path = str(path)
    if SYSTEM == "Windows":
        import ctypes
        sn = ctypes.c_ulong(0)
        root = os.path.splitdrive(os.path.abspath(path))[0] + "\\"
        if not ctypes.windll.kernel32.GetVolumeInformationW(ctypes.c_wchar_p(root), None, 0, ctypes.byref(sn), None, None,
                                                            None, 0):
            return ""
        born = _dcim_born(root)
        return f"{sn.value:08X}{born}" if sn.value or born else ""
    if not path.startswith("/Volumes/"):
        return "interno"                 # (el disco del equipo: siempre está)
    root = "/".join(path.split("/")[:3])
    try:
        born = _dcim_born(root)
        k = (root, os.stat(root).st_dev, born)
        if k not in _MAC_UUID:
            import plistlib
            out = subprocess.run(["diskutil", "info", "-plist", root], capture_output=True, timeout=5).stdout
            _MAC_UUID[k] = str(plistlib.loads(out).get("VolumeUUID") or "")
        return _MAC_UUID[k] + born
    except Exception:  # noqa: BLE001
        return ""


def _note_twins(drives: list[Drive]) -> list[Drive]:
    """Dos memorias puestas con la misma identidad: desde ahora no se busca ninguna de las dos en otra letra."""
    vols = [d.vol for d in drives if d.vol]
    _TWINS.update(v for v in vols if vols.count(v) > 1)
    return drives


_WIN_VOL_CACHE: dict = {}                # letra → (etiqueta, sistema de archivos, total, usado, cuál es) mientras siga puesta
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


def list_drives() -> list[Drive]:
    """Lista memorias, USB y discos externos (nunca los discos internos del equipo)."""
    if os.environ.get("RAWFLOW_SIN_APPS") == "1":
        # (17-dic-2026) En las pruebas, NUNCA las memorias de verdad: una ventana de prueba vio el disco «BODA» (G:,
        # 499 ARW en FOTOS) como memoria, empezó un evento en el Escritorio real y MOVIÓ 2 fotos del disco (se
        # devolvieron). Las pruebas de memorias usan carpetas suyas o simulan esta función.
        return []
    drives: list[Drive] = []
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
            if not (mask >> i) & 1 or root == sys_drive or carpeta.es_su_disco(root):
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
                    _WIN_VOL_CACHE[root] = _win_volume(root) + (u.total, u.used, volume_id(root))
                label, fstype, total, used, vol = _WIN_VOL_CACHE[root]
            except Exception:
                continue  # aún montándose, o ilegible
            presentes.add(root)
            drives.append(Drive(root, label or f"Disco {root[:2]}", fstype, total, used, dtype == 2, vol))
        for root in [r for r in _WIN_VOL_CACHE if r not in presentes]:
            _WIN_VOL_CACHE.pop(root, None)             # la sacaron: la siguiente puede llamarse distinto
        return _note_twins(drives)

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
            if os.path.realpath(mp) == "/" or carpeta.es_su_disco(mp):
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
                            p.fstype, u.total, u.used, removable, volume_id(mp)))
    return _note_twins(drives)


# --------------------------------------------------------------------------
# Escaneo
# --------------------------------------------------------------------------
@dataclass
class RawFile:
    path: str
    size: int
    mtime: float
    drive: str
    vol: str = ""             # (23-dic-2026) cuál es su memoria (volume_id): la reconoce en otra letra, y a otra en la suya

    @property
    def ext(self) -> str:
        return os.path.splitext(self.path)[1].upper().lstrip(".")


@dataclass
class ScanResult:
    files: list[RawFile] = field(default_factory=list)

    @property
    def total_bytes(self) -> int:
        return sum(f.size for f in self.files)

    def by_format(self) -> collections.Counter:
        return collections.Counter(f.ext for f in self.files)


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


def folder_drive(path) -> Drive:
    """Una carpeta arrastrada a RawFlow: se trata como una memoria más (pero nunca se expulsa)."""
    p = Path(path)
    return Drive(mountpoint=str(p), label=p.name or str(p), fstype="carpeta", total=0, used=0, removable=False)


def scan_paths(paths, root: str, on_progress: Callable[[int, int], None] | None = None,
               should_stop: Callable[[], bool] = lambda: False, unread: list | None = None) -> list[RawFile]:
    """Fotos arrastradas sueltas (o carpetas): sus RAW, con `root` como su «memoria»."""
    found: list[RawFile] = []
    vols: dict[str, str] = {}
    for x in paths:
        if should_stop():
            break
        if os.path.isdir(x):
            for f in scan_drive(x, None, should_stop, skip_events=True, unread=unread):
                found.append(RawFile(f.path, f.size, f.mtime, root, f.vol))
        elif os.path.splitext(x)[1].lower() in RAW_EXTENSIONS and not os.path.basename(x).startswith("._"):
            try:
                st = os.stat(x)
            except OSError:
                continue
            if st.st_size:
                d = os.path.dirname(x)
                if d not in vols:
                    vols[d] = volume_id(x)
                found.append(RawFile(str(x), st.st_size, st.st_mtime, root, vols[d]))
        if on_progress:
            on_progress(len(found), len(found))
    return found


def _is_unread(folder: str, root: str, e: OSError) -> bool:
    """¿Esa carpeta está ahí y no se deja leer (dañada, o el lector falla)? Las prohibidas de un disco de trabajo no
    cuentan: ahí no hay fotos."""
    return not isinstance(e, FileNotFoundError) and (not isinstance(e, PermissionError) or folder == root
                                                     or "dcim" in re.split(r"[\\/]", folder.lower()))


def scan_drive(root: str,
               on_progress: Callable[[int, int], None] | None = None,
               should_stop: Callable[[], bool] = lambda: False, skip_events: bool = False,
               unread: list | None = None) -> list[RawFile]:
    """Recorre una unidad (o una carpeta arrastrada) y devuelve sus archivos RAW. `skip_events`: no entra en las
    carpetas de eventos ya hechos (así arrastrar el Escritorio nunca se lleva las fotos de otros eventos). `unread`: ahí
    quedan las carpetas que no se dejaron leer (23-dic-2026: se saltaban sin decirlo, y la memoria se expulsaba con sus
    fotos dentro; si el fallo llegaba a mitad de la lista, la memoria se quedaba «analizando» para siempre)."""
    # (26-nov-2026) con os.scandir: en Windows el tamaño y la fecha vienen YA en el listado de la carpeta (sin abrir
    # cada foto). Antes, os.walk + os.stat por cada RAW: en una USB, una consulta por foto (≈1-3 ms cada una).
    found: list[RawFile] = []
    visited, vol = 0, volume_id(root)
    stack = [root]
    while stack:
        if should_stop():
            break
        d, desde = stack.pop(), len(found)
        subdirs: list[str] = []
        try:
            with os.scandir(d) as it:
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
                        except FileNotFoundError:
                            continue
                        if st.st_size == 0:
                            continue
                        found.append(RawFile(e.path, st.st_size, st.st_mtime, root, vol))
                    if on_progress and visited % 200 == 0:
                        on_progress(visited, len(found))
        except OSError as e:                         # (lo que ya se vio de ella vale)
            if unread is not None and _is_unread(d, root, e):
                unread.append(d)
        found[desde:] = sorted(found[desde:], key=lambda f: f.path)      # (26-dic-2026: el Mac da los archivos en cualquier orden)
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


def date_name(d: dt.date | None = None) -> str:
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
_CAMERA_CACHE: dict = {}


def camera(f: RawFile) -> str:
    """(31-dic-2026) La cámara que la hizo: modelo y número de serie, si lo trae («» si no se sabe). Se lee con la hora."""
    shot_time(f)
    return _CAMERA_CACHE.get((f.path, f.size, f.mtime), "")


def sin_estorbar(path, flags: int = 0) -> int:
    """Para open(…, "rb", opener=core.sin_estorbar): leer una foto del evento dejando que otro la borre, la mueva o la cambie mientras tanto.
    (31-dic-2026) En Windows, una foto abierta con el open() de siempre no se deja borrar ni sustituir: la pantalla, que enseña las del evento, la
    tenía abierta justo cuando tocaba borrarla (en las pruebas, 2 de 12 veces). En el Mac no pasa."""
    if os.name != "nt":
        return os.open(path, flags)
    import ctypes
    import msvcrt
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                              wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    h = k.CreateFileW(os.fspath(path), 0x80000000, 1 | 2 | 4, None, 3, 0x80, None)      # leer; los demás: leer, escribir y borrar
    if h is None or h == wintypes.HANDLE(-1).value:
        e = ctypes.get_last_error()
        raise OSError(None, ctypes.FormatError(e).strip(), os.fspath(path), e)          # (FileNotFoundError, PermissionError… según el número)
    return msvcrt.open_osfhandle(h, os.O_RDONLY | getattr(os, "O_BINARY", 0))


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
            with open(f.path, "rb", opener=sin_estorbar) as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as m:
                tf = _sw._tiff(m)
            t = _sw._exif_time(tf["exif"]) if tf else None
            if t is not None:                          # (sin hora propia, la del archivo: esa no es de la cámara)
                _CAMERA_CACHE[k] = f"{tf['exif'].get('modelo') or ''} {tf['exif'].get('serie') or ''}".strip()
        except (OSError, ValueError, KeyError):
            t = None
        _SHOT_CACHE[k] = t if t is not None else f.mtime
    return _SHOT_CACHE[k]


SAME_PEOPLE = 0.15      # caras principales de un lado que son alguien del otro: ≥15 % = la MISMA gente (mismo evento:
DIFF_PEOPLE = 0.05      # medido 28-71 %) · ≤5 % = OTRA gente (eventos distintos: medido 0 % en 12 pares). En medio, o
#                         sin caras claras, deciden las horas


def split_events(files: list[RawFile], gap: float = EVENT_GAP, min_size: int = EVENT_MIN,
                 when: Callable[[RawFile], float] = shot_time, sure: float = EVENT_GAP_SURE,
                 doubtful: Callable[[list[RawFile], list[RawFile], float], bool] | None = None,
                 people: Callable[[list[RawFile], list[RawFile]], float | None] | None = None
                 ) -> list[list[RawFile]]:
    """Separa las fotos en eventos por los HUECOS de tiempo entre tomas (no por la fecha: el reloj de la cámara puede
    estar mal; en «BODA 14 NOV YO» marcaba 2018) y por la GENTE: people(antes, después) dice qué parte de las caras
    principales se repite (seleccion_win.people_overlap). La misma gente = el mismo evento, aunque pase la noche; otra
    gente = otro evento, aunque sea el mismo día. Sin opinión de las caras: un hueco de `sure` o más separa; uno entre
    `gap` y `sure` separa solo si doubtful(antes, después, segundos) dice True. Dos memorias del mismo evento (dos
    cámaras) se juntan solas porque sus fotos se intercalan. Devuelve los eventos en orden, cada uno por hora."""
    groups = _gap_groups(files, gap, min_size, when)
    out: list[list[RawFile]] = groups[:1]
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


def candidate_gaps(files: list[RawFile], when: Callable[[RawFile], float] = shot_time) -> list[tuple]:
    """Los tramos vecinos separados por un hueco ≥ EVENT_GAP: [(antes, después)]. Es lo que mide people_overlap."""
    g = _gap_groups(files, EVENT_GAP, EVENT_MIN, when)
    return list(zip(g, g[1:]))


def split_in_two(files: list[RawFile], when: Callable[[RawFile], float] = shot_time) -> list[list[RawFile]]:
    """Dos eventos sí o sí (lo pediste con el botón y la detección no encontró dónde): por el hueco más largo, sin
    dejar un trozo de menos de EVENT_MIN fotos."""
    fs = sorted(files, key=when)
    if len(fs) < 2 * EVENT_MIN:
        return [fs] if fs else []
    i = max(range(EVENT_MIN, len(fs) - EVENT_MIN + 1), key=lambda j: when(fs[j]) - when(fs[j - 1]))
    return [fs[:i], fs[i:]]


def doubtful_gaps(files: list[RawFile], when: Callable[[RawFile], float] = shot_time) -> list[tuple]:
    """Los huecos dudosos (entre EVENT_GAP y EVENT_GAP_SURE): [(fotos antes, fotos después, segundos)], para preguntar."""
    found: list[tuple] = []
    split_events(files, when=when, doubtful=lambda a, b, s: found.append((a, b, s)) or False)
    return found


def _gap_groups(files: list[RawFile], gap: float, min_size: int, when) -> list[list[RawFile]]:
    """Grupos separados por huecos ≥ `gap`, con los grupitos (< min_size) juntados a su vecino más cercano."""
    fs = sorted(files, key=when)
    if not fs:
        return []
    groups: list[list[RawFile]] = [[fs[0]]]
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


def default_base_dir() -> str:
    """Donde se crea la carpeta de cada evento. (28-dic-2026) «EVENTOS», en la carpeta elegida al instalar RawFlow; mientras RawFlow siga donde
    se ponía antes (carpeta.eventos), el Escritorio."""
    d = carpeta.eventos()
    return str(d) if d is not None else desktop_dir()


def desktop_dir() -> str:
    """El Escritorio. En Windows se pregunta al sistema dónde está de verdad (con OneDrive suele ser «OneDrive\\Escritorio», no
    «C:\\Users\\…\\Desktop»)."""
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
    errors: list[str] = field(default_factory=list)
    disk_full: bool = False   # (21-dic-2026) el disco del evento se llenó: las que faltan no se intentan
    dest_gone: bool = False   # (23-dic-2026) la carpeta del evento ya no se ve (su disco se desconectó): tampoco
    kept: list[RawFile] = field(default_factory=list)      # (23-dic-2026) copiadas que siguen también en su memoria


def is_disk_full(e) -> bool:
    """(21-dic-2026) ¿Es «no queda espacio en el disco»? (ENOSPC; en Windows, errores 112 y 39)."""
    import errno
    return isinstance(e, OSError) and (getattr(e, "errno", None) == errno.ENOSPC
                                       or getattr(e, "winerror", None) in (112, 39))


DISK_FULL_MSG = "no cabe: el disco del evento está lleno"
DEST_GONE_MSG = "la carpeta del evento ya no se ve"


def _same_content(a: str, b: Path) -> bool:
    """¿Es exactamente la misma foto? (tamaño y bytes). Dos cámaras pueden dar el mismo nombre y,
    con RAW sin comprimir, también el mismo tamaño: comparar solo el tamaño borraría fotos distintas."""
    import filecmp
    try:
        return os.path.getsize(a) == b.stat().st_size and filecmp.cmp(a, str(b), shallow=False)
    except OSError:
        return False


def _unique_target(dest_dir: Path, name: str, size: int, src: str = "", taken: set | None = None):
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
               on_progress: Callable[[int, str], None] | None = None,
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
                raise OSError("el tamaño no coincide tras copiar")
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


def move_files_parallel(files: list[RawFile], dest_dir: Path,
                        on_progress: Callable[[int, str], None] | None = None,
                        should_stop: Callable[[], bool] = lambda: False,
                        move: bool = True, on_file: Callable[[Path], None] | None = None) -> CopyStats:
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
    ids: dict[str, str] = {}

    def suya(f: RawFile) -> bool:
        """(23-dic-2026) ¿Lo que hay en esa ruta es ESA foto, en SU memoria? Si cambiabas la tarjeta en el mismo lector
        antes de que acabara el paso 1, de la nueva se borraban las que se llamaban igual, sin copia en ningún sitio."""
        if not same_photo(f.path, f):
            return False
        if not f.vol:
            return True
        if SYSTEM == "Windows":
            return volume_id(f.path) == f.vol
        if f.drive not in ids:                     # (Mac: preguntarlo tarda; una vez por memoria)
            ids[f.drive] = volume_id(f.path)
        return ids[f.drive] == f.vol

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

    def remove(f: RawFile, name: str, copia: Path):
        if not move:
            return
        try:
            # (23-dic-2026) se borran al final de la memoria: si mientras tanto se soltó el disco del evento, ahí siguen
            if stats.dest_gone or os.path.getsize(copia) != f.size:
                raise OSError("su copia no se ve en la carpeta del evento")
            if os.path.exists(f.path) and os.path.samefile(f.path, copia):
                return                              # (ya estaba en el evento: es la única que hay)
            if os.path.exists(f.path) and not suya(f):
                raise OSError("en su sitio hay otra foto: ¿cambiaste la memoria?")
            os.remove(f.path)
            done(0, name, "removed")
        except Exception as e:  # noqa: BLE001
            with lock:
                stats.kept.append(f)
            done(0, name, "removed_err", str(e))

    def fail(f: RawFile, name: str, tmp: Path, e: Exception):
        try:
            Path(tmp).unlink(missing_ok=True)
        except OSError:                             # ni se puede quitar el resto: que no tumbe toda la memoria
            pass
        if is_disk_full(e):                         # (21-dic-2026) se llenó el disco: las que faltan ya no se intentan
            stats.disk_full = True
            done(f.size, name, "failed", DISK_FULL_MSG)
        elif not dest_dir.is_dir():                 # (antes se intentaban todas, y se le echaba la culpa al lector)
            stats.dest_gone = True
            done(f.size, name, "failed", DEST_GONE_MSG)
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
            st = os.stat(f.path)
            if not _same_stat(st.st_size, st.st_mtime, f):      # (RAW sin comprimir: todos pesan igual)
                raise OSError("ya no es la misma foto en la memoria")
            os.utime(tmp, ns=(st.st_atime_ns, st.st_mtime_ns))
            if os.path.getsize(tmp) != f.size:
                raise OSError("el tamaño no coincide tras copiar")
            os.replace(tmp, target)
            done(f.size, name, "copied")
            ok_list.append((f, name, target))
            if on_file is not None:
                try:
                    on_file(target)
                except Exception:  # noqa: BLE001  (nunca frena la copia)
                    pass
        except Exception as e:  # noqa: BLE001
            fail(f, name, tmp, e)

    def one_drive(group: list[RawFile]):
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
                    if stats.disk_full or stats.dest_gone:      # (21-dic-2026) lleno: siguen en la memoria, sin intentarlas
                        done(f.size, name, "failed", DISK_FULL_MSG if stats.disk_full else DEST_GONE_MSG)
                        continue
                    target, same = pick(name, f.size, f.path)
                    if same:
                        done(f.size, name, "skipped")
                        ok_list.append((f, name, target))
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
                for f, name, copia in list(ok_list):
                    remove(f, name, copia)

    # Dos memorias con LAS MISMAS fotos (cámara con doble ranura en espejo): leídas a la vez, la segunda no veía aún
    # la copia de la primera (a medio escribir) y guardaba la misma foto otra vez como «DSC0001_1» → el evento entero
    # salía doble. Las repetidas (mismo nombre y tamaño) se dejan para después: ya con la primera en el disco se
    # comparan de verdad (iguales → se saltan; distintas → «_1», como siempre).
    seen, primero, repetidas = set(), [], []
    for f in files:
        k = (os.path.basename(f.path).lower(), f.size)
        (repetidas if k in seen else primero).append(f)
        seen.add(k)
    groups: dict[str, list[RawFile]] = {}
    for f in primero:
        groups.setdefault(f.drive, []).append(f)
    with ThreadPoolExecutor(max_workers=max(1, min(4, len(groups)))) as ex:
        list(ex.map(one_drive, groups.values()))
    if repetidas:
        one_drive(repetidas)
    return stats


# ---- (23-dic-2026) el paso 1 a medias
MOVE_JOB = ".rawflow_por_copiar.json"     # en la carpeta del evento, solo mientras dura el paso 1


def photo_row(f: RawFile) -> list:
    """Una foto, como se guarda (aquí y en la cola). Si hay dos memorias iguales puestas, la suya es la de su letra."""
    return [f.path, int(f.size), float(f.mtime), f.drive, "" if f.vol in _TWINS else f.vol]


def photo_from(row) -> RawFile:
    p, s, m, d, *v = row                  # (las listas de antes no llevaban el número de serie)
    return RawFile(str(p), int(s), float(m), str(d), str(v[0]) if v else "")


def move_job_save(event_dir: Path, files: Iterable[RawFile], eject=(), copy_roots=()) -> None:
    """Qué fotos hay que pasar al evento, apuntado en su carpeta antes de empezar. Si RawFlow se cierra a mitad (se va
    la luz, se cuelga), al reabrirlo «Reintentar» copia las que faltan. Antes seguía SOLO con las ya copiadas (con 522
    de 1.044, medio evento) y lo decía al terminar."""
    import json
    f = Path(event_dir) / MOVE_JOB
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"fotos": [photo_row(q) for q in files],
                       "expulsar": [str(m) for m in eject], "copiar": [str(r) for r in copy_roots]}, fh, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())         # en el disco YA: es justo para cuando se va la luz (el 21-dic, lo último
        os.replace(tmp, f)                # escrito en registro.log quedó en ceros)
    except OSError:
        pass                              # (disco lleno o de solo lectura: ya lo dirá la copia)


def move_job_done(event_dir: Path) -> None:
    try:
        (Path(event_dir) / MOVE_JOB).unlink(missing_ok=True)
    except OSError:
        pass


def _same_stat(size: int, mtime: float, f: RawFile) -> bool:
    """Mismo tamaño y misma fecha: ±2 s (FAT y exFAT los cuentan de dos en dos) o una hora justa (FAT guarda la hora
    local: cambio de horario)."""
    d = abs(mtime - f.mtime)
    return size == f.size and (d <= 2.0 or abs(d - 3600.0) <= 2.0)


def same_photo(path: str, f: RawFile) -> bool:
    """¿En esa ruta está ESA foto? El nombre no basta: con otra tarjeta en la misma letra (numeración que se reinicia, dos
    cámaras iguales) entraban en el evento, y se borraban de su tarjeta, las fotos de otro."""
    try:
        st = os.stat(path)
    except OSError:
        return False
    return _same_stat(st.st_size, st.st_mtime, f)


def _same_shot(now: RawFile, f: RawFile) -> bool:
    """La foto que hay ahora en ese sitio, ¿se tomó a la hora que decía el archivo de aquella? La cámara apunta las dos al
    disparar (el archivo, hasta que vacía el búfer; la zona horaria las separa en cuartos de hora justos). Así se reconoce
    la que calificaste con un programa que escribe dentro del RAW: cambian su tamaño y su fecha, y es la misma."""
    t = shot_time(now)
    d = f.mtime - t
    return t != now.mtime and abs(d) <= 14 * 3600 + 60 and (d + 5.0) % 900.0 <= 65.0


def _raws_in(folder: str, unread: set | None = None) -> dict[str, tuple[int, float]] | None:
    """Los RAW de una carpeta, {nombre en minúsculas: (tamaño, fecha)}, de una sola lectura (preguntando foto a foto, con
    3,000 en una tarjeta la ventana se quedaba parada). None: la carpeta no se ve (en `unread`, si está y no se deja leer)."""
    out: dict[str, tuple[int, float]] = {}
    try:
        with os.scandir(folder) as it:
            for e in it:
                if os.path.splitext(e.name)[1].lower() in RAW_EXTENSIONS and not e.name.startswith("."):
                    try:
                        st = e.stat()
                    except FileNotFoundError:
                        continue
                    out[e.name.lower()] = (st.st_size, st.st_mtime)
    except FileNotFoundError:
        return None
    except OSError:
        if unread is not None:
            unread.add(folder)
        return None
    return out


class EventPhotos:
    """¿Esa foto de la memoria ya está en el evento? Con su nombre, o «_1», «_2»… si ya había otra con ese nombre; mismo
    tamaño y misma fecha (la copia conserva la suya; _same_stat): con RAW sin comprimir, todas las fotos pesan igual."""

    def __init__(self, event_dir: Path):
        self.ya: dict[str, list[tuple[int, float]]] = {}
        raw = raw_dir(Path(event_dir))
        for c in (raw, raw / GOOD_SUBFOLDER, raw / BAD_SUBFOLDER):
            for name, st in (_raws_in(str(c)) or {}).items():
                if "-dxo" not in name:
                    self.apunta(name, *st)

    def apunta(self, name: str, size: int, mtime: float) -> None:
        self.ya.setdefault(name.lower(), []).append((size, mtime))

    def __len__(self) -> int:
        return sum(map(len, self.ya.values()))

    def __call__(self, f: RawFile) -> bool:
        stem, ext = os.path.splitext(os.path.basename(f.path).lower())
        return any(_same_stat(s, t, f)
                   for k in range(10) for s, t in self.ya.get(f"{stem}_{k}{ext}" if k else stem + ext, ()))


def _photo_root(f: RawFile) -> str:
    """La raíz de su memoria (o la carpeta arrastrada); de una foto arrastrada suelta, su carpeta."""
    return f.drive if f.drive and f.path.startswith(f.drive) else os.path.dirname(f.path)


def _is_folder(root: str) -> bool:
    """¿Es una carpeta arrastrada, y no una memoria entera?"""
    if SYSTEM == "Windows":
        return bool(os.path.splitdrive(root)[1].strip("\\/"))
    return not re.fullmatch(r"/Volumes/[^/]+/?", root)


def card_there(f: RawFile) -> bool:
    """¿Está puesta la memoria de esa foto? La suya: en su letra puede haber ya otra (sin número de serie no se sabe)."""
    root = _photo_root(f)
    return bool(f.vol) and os.path.isdir(root) and volume_id(root) == f.vol


def own_cards(mounts: Iterable[str], files: Iterable[RawFile]) -> list[str]:
    """De las memorias que hay que expulsar, las que siguen puestas y son las de esas fotos: si en su letra ya hay otra
    tarjeta, expulsarla parecería decir que está copiada."""
    vols = {f.drive: f.vol for f in files if f.vol}
    return [m for m in mounts if os.path.exists(m) and (m not in vols or volume_id(m) == vols[m])]


def _rescue_parts(event_dir: Path, files: Iterable[RawFile]) -> None:
    """(23-dic-2026) Una copia entera que se quedó en «.part»: el disco del evento se soltó justo al ponerle su nombre, con la
    foto ya quitada de la memoria, y al acabar el evento se borraba como un resto. Entera = su tamaño y su fecha, que es lo
    último que se le pone, ya escrita en el disco."""
    raw, suyas = raw_dir(Path(event_dir)), None
    for t in raw.glob("*.part"):
        if suyas is None:
            suyas = {}
            for f in files:
                suyas.setdefault(os.path.basename(f.path).lower(), []).append(f)
        final = t.with_name(t.name[:-len(".part")])
        try:
            st = t.stat()
            if not final.exists() and any(_same_stat(st.st_size, st.st_mtime, f)
                                          for f in suyas.get(re.sub(r"_\d$", "", final.stem.lower()) + final.suffix.lower(),
                                                             suyas.get(final.name.lower(), ()))):
                os.replace(t, final)
        except OSError:
            pass


def _same_batch(pares: list[tuple[RawFile, RawFile]]) -> bool:
    """De una carpeta del disco, (la de ahora, la de la lista) con el mismo nombre y peso: ¿son esas, con la hora corregida?
    Todas las tomas se movieron lo mismo. Si vaciaste la carpeta y volcaste otra tarjeta, cada una da lo suyo."""
    d = [shot_time(n) - q.mtime for n, q in pares]
    return len(d) > 2 and max(d) - min(d) <= 130.0


def photos_left(event_dir: Path, files: Iterable[RawFile], eject=(), copy_roots=()):
    """De estas fotos, lo que le falta al paso 1: (las que se ven en su memoria, las que no se ven ni están copiadas,
    memorias a expulsar, carpetas que se copian). None = no falta nada. Las ya copiadas que siguen en su memoria también
    salen: se comparan y se quitan de ella.
      · Su memoria es la que da su mismo volume_id, en la letra que sea: solo de esa se quitan fotos.
      · Si no está puesta y otra tiene esas mismas fotos (la segunda ranura de la cámara), se copian de ahí y ahí se quedan:
        antes se tomaba por la suya con otra letra, y el respaldo acababa vacío y expulsado."""
    files = list(files)
    _rescue_parts(event_dir, files)
    esta, roots = EventPhotos(event_dir), {str(r) for r in copy_roots}
    carpetas: dict[str, dict[str, tuple[int, float]] | None] = {}      # cada carpeta se mira UNA vez
    unread: set = set()                            # …y las que están y no se dejan leer
    montadas: list[Drive] | None = None

    def puestas() -> list[Drive]:                  # (se miran UNA vez: con un disco dormido, cada vez son segundos)
        nonlocal montadas
        if montadas is None:
            montadas = list_drives()
        return montadas

    def vista(p: str) -> tuple[int, float] | None:
        d, name = os.path.split(p)
        if d not in carpetas:
            carpetas[d] = _raws_in(d, unread)
        return (carpetas[d] or {}).get(name.lower())

    def es(p: str, f: RawFile) -> bool:
        st = vista(p)
        return st is not None and _same_stat(*st, f)

    def en(root: str, f: RawFile) -> str:
        return os.path.join(root, f.path[len(f.drive):].lstrip("\\/"))

    def otras(drive: str) -> list[str]:
        """Dónde más puede estar: en cada memoria puesta (o en esa misma carpeta de ella, si era una carpeta)."""
        resto = (os.path.splitdrive(drive)[1].lstrip("\\/") if SYSTEM == "Windows"
                 else re.sub(r"^/Volumes/[^/]+/?", "", drive))
        return [s for m in (d.mountpoint for d in puestas()) for s in ((m, os.path.join(m, resto)) if resto else (m,))]

    def en_disco(root: str) -> bool:
        """¿Es una carpeta de un disco, y no de una tarjeta?"""
        return _is_folder(root) and not any(d.removable and root.lower().startswith(d.mountpoint.lower()) for d in puestas())

    # 1 · dónde está ahora cada memoria: «» = fotos arrastradas sueltas (cada una en su carpeta), None = no está puesta
    grupos: dict[tuple[str, str], list[RawFile]] = {}
    for f in files:
        grupos.setdefault((f.drive, f.vol), []).append(f)
    donde: dict[tuple[str, str], str | None] = {}
    for (drive, vol), g in grupos.items():
        if not drive or not g[0].path.startswith(drive):
            donde[drive, vol] = ""
        elif os.path.isdir(drive) and (not vol or volume_id(drive) == vol):
            donde[drive, vol] = drive
        else:
            donde[drive, vol] = next((r for r in otras(drive) if vol and vol not in _TWINS and volume_id(r) == vol
                                      and any(es(en(r, f), f) for f in g)), None)
    propias = {r for r in donde.values() if r}

    # 2 · foto a foto
    left, lost, copias, tal_cual = [], [], {}, set()
    raras = []                                     # en su sitio, pero con otro tamaño o fecha que al leerla
    for f in files:
        k = (f.drive, f.vol)
        root = donde[k]
        if root is None:
            if esta(f):
                continue
            r = next((r for r in otras(f.drive) if r not in propias and es(en(r, f), f)), None)
            if r is None:
                lost.append((k, f))
            else:
                copias.setdefault(r, volume_id(r))
                left.append(RawFile(en(r, f), f.size, f.mtime, r, copias[r]))
            continue
        q = RawFile(en(root, f), f.size, f.mtime, root, f.vol) if root not in ("", f.drive) else f
        st = vista(q.path)
        if st is not None and _same_stat(*st, f):
            tal_cual.add(k)
            if f.drive not in roots or not esta(f):       # (de una carpeta que se copia no se quita nada)
                left.append(q)
        elif not esta(f):
            if os.path.dirname(q.path) in unread:         # (no la borraste: su carpeta no se deja leer. Que lo intente la
                left.append(q)                            # copia, y si no puede, que lo diga)
            else:
                (raras if st is not None else lost).append((k, q))

    # 3 · la misma foto, cambiada después de leerla (estrellas, la hora corregida): vale si otras de su memoria siguen tal
    # cual, si se tomó a la hora que decía su archivo, o si es de una carpeta del disco, pesa lo mismo y todas se movieron lo
    # mismo. Una tarjeta vaciada y usada otra vez (o su carpeta en el disco) puede repetir los nombres: esas no
    lotes: dict[tuple[str, str], bool] = {}
    actual = lambda q: RawFile(q.path, *vista(q.path), q.drive, q.vol)          # noqa: E731
    for k, q in raras:
        n = actual(q)
        vale = k in tal_cual or _same_shot(n, q)
        if not vale and k not in lotes:
            lote = [(actual(x), x) for k2, x in raras if k2 == k]
            lotes[k] = en_disco(_photo_root(q)) and all(a.size == b.size for a, b in lote) and _same_batch(lote)
        if vale or lotes[k]:
            if k[0] not in roots or not esta(n):
                left.append(n)
        else:
            lost.append((k, q))

    # 4 · su memoria está y la foto no: ¿la moviste, o cambiaste el nombre de su carpeta? Se busca en toda ella
    usadas, siguen = {q.path for q in left}, []
    sitios: dict[str, dict[tuple[str, int], list[RawFile]]] = {}
    for k, q in lost:
        x, root = None, donde[k]
        if root:
            if root not in sitios:
                sitios[root] = {}
                for y in scan_drive(root, skip_events=True):
                    sitios[root].setdefault((os.path.basename(y.path).lower(), y.size), []).append(y)
            x = next((y for y in sitios[root].get((os.path.basename(q.path).lower(), q.size), ())
                      if y.path not in usadas and _same_stat(y.size, y.mtime, q)), None)
        if x is None:
            siguen.append(q)
        else:
            usadas.add(x.path)
            left.append(RawFile(x.path, x.size, x.mtime, root, q.vol))

    for q in left:                        # dos memorias con las MISMAS fotos (doble ranura): con una puesta basta
        esta.apunta(os.path.basename(q.path), q.size, q.mtime)
    lost = [q for q in siguen if not esta(q)]
    if not left and not lost:
        return None
    ahora = {k[0]: r for k, r in donde.items() if r}
    return left, lost, [ahora.get(m, m) for m in eject], roots | {ahora[r] for r in roots if r in ahora} | set(copias)


def card_missing(left: Iterable[RawFile], lost: Iterable[RawFile]) -> list[RawFile]:
    """De las que no se ven, las de una memoria (o una carpeta) que no está puesta. Las demás faltan sueltas en una que sí
    está: las borró alguien."""
    vistas, puesta = {f.drive for f in left}, {}

    def esta_puesta(f: RawFile) -> bool:
        k = (os.path.dirname(f.path), f.drive, f.vol)
        if k not in puesta:               # (sin número de serie: si se ve alguna otra foto suya)
            puesta[k] = os.path.isdir(k[0]) and (card_there(f) if f.vol else f.drive in vistas)
        return puesta[k]
    return [f for f in lost if not esta_puesta(f)]


def too_many_gone(n: int, total: int) -> bool:
    """¿Son tantas las que ya no están que hay que preguntar antes de seguir? Borrar unas pruebas de la tarjeta es normal;
    que falte más de una de cada diez, no: el evento saldría a medias."""
    return n > max(5, total // 10)


def _move_job_read(event_dir: Path):
    """La lista de su carpeta: (fotos, memorias a expulsar, carpetas que se copian). None = no hay, o no se puede leer."""
    import json
    try:
        d = json.loads((Path(event_dir) / MOVE_JOB).read_text(encoding="utf-8"))
        return ([photo_from(x) for x in d["fotos"]], [str(m) for m in d.get("expulsar", [])],
                {str(r) for r in d.get("copiar", [])})
    except (OSError, ValueError, KeyError, TypeError):
        return None


def disk_name(path) -> str:
    """El disco de una ruta, para decirlo: «E:» (o su nombre en el Mac)."""
    p = Path(path)
    return p.parts[2] if len(p.parts) > 2 and p.parts[1] == "Volumes" else p.drive or p.anchor


def disk_there(path) -> bool:
    """¿Está conectado el disco de esa ruta? (no mira la carpeta)."""
    p = Path(path)
    raiz = Path(*p.parts[:3]) if len(p.parts) > 2 and p.parts[1] == "Volumes" else Path(p.anchor or "/")
    return os.path.isdir(raiz)


def event_renamed(event_dir: Path, files: Iterable[RawFile], skip=()) -> Path:
    """La carpeta de ese evento, aunque le cambiaras el nombre con el paso 1 a medias: la de al lado con la lista de esas
    mismas fotos. La cola empezaba otra con el nombre de antes, y el evento quedaba partido en dos."""
    ev, suyas = Path(event_dir), {f.path: f for f in files}
    if suyas and not ev.exists():
        try:
            for d in sorted(ev.parent.iterdir()):
                # (`skip`: eventos que dejaste con «Proyecto nuevo»; el nuevo, con las mismas fotos, se metía en ellos)
                job = _move_job_read(d) if (d / MOVE_JOB).is_file() and str(d) not in skip else None
                # (la fecha también: con RAW sin comprimir, otra boda repite ruta y peso)
                if job and any(f.path in suyas and _same_stat(f.size, f.mtime, suyas[f.path]) for f in job[0]):
                    return d
        except OSError:
            pass
    return ev


def pending_event(bases: Iterable, files: Iterable[RawFile], skip=()) -> tuple[Path | None, int]:
    """(23-dic-2026) De qué evento cortado a mitad del paso 1 son las fotos de una memoria recién puesta, y cuántas de ellas le
    faltan; (None, 0) si de ninguno. Se mira en la lista que deja el paso 1 en la carpeta de cada evento: la ventana solo se
    acordaba del ÚLTIMO que se paró, y con otro entre medias (o con la carpeta renombrada), al volver la memoria empezaba OTRO
    evento con lo que faltaba de la boda."""
    clave = lambda f: (os.path.basename(f.path).lower(), f.size)      # noqa: E731
    suyas: dict[tuple[str, int], list[RawFile]] = {}
    for f in files:
        suyas.setdefault(clave(f), []).append(f)
    vistas, mejor = {os.path.normcase(str(p)) for p in skip}, (None, 0, 0)
    for base in bases:
        try:
            with os.scandir(base) as it:
                carpetas = [Path(e.path) for e in it if e.is_dir()]
        except OSError:
            continue
        for d in carpetas:
            k = os.path.normcase(str(d))
            job = _move_job_read(d) if k not in vistas and (d / MOVE_JOB).is_file() else None
            vistas.add(k)
            mias = [q for q in job[0] if any(_same_stat(f.size, f.mtime, q) for f in suyas.get(clave(q), ()))] if job else []
            if len(mias) > mejor[2]:
                ya = EventPhotos(d)
                mejor = d, sum(not ya(q) for q in mias) or len(mias), len(mias)
    return mejor[:2]


def move_job_left(event_dir: Path):
    """Lo que le falta a un paso 1 que se quedó a medias, según la lista de su carpeta (ver photos_left). None = nada."""
    job = _move_job_read(event_dir)
    if job is None:
        return None
    out = photos_left(event_dir, *job)
    if out is None:
        move_job_done(event_dir)
        return None
    return out


# --------------------------------------------------------------------------
# DxO
# --------------------------------------------------------------------------
def find_dxo_apps() -> list[str]:
    """Busca DxO PureRAW / PhotoLab instalados. Lo más nuevo primero."""
    found: list[str] = []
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


def reveal_in_file_manager(folder: Path) -> None:
    if SYSTEM == "Darwin":                     # una ventana del Finder delante, grande y centrada
        p = str(folder).replace("\\", "\\\\").replace('"', '\\"')
        script = f'''
tell application "Finder"
  activate
  set w to make new Finder window to (POSIX file "{p}" as alias)
  set current view of w to icon view
  set b to bounds of window of desktop
  set ancho to item 3 of b
  set alto to item 4 of b
  set bounds of w to {{(ancho - 1000) div 2, (alto - 620) div 2, (ancho + 1000) div 2, (alto + 620) div 2}}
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


def release_drive(mountpoint: str) -> str | None:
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


def unlink_retry(path: Path, tries: int = 12) -> None:
    """(23-dic-2026) Borrar con la misma paciencia que replace_retry (≈3 s): un JPEG cortado que alguien tiene abierto un
    instante gastaba un intento entero del paso."""
    import time
    for i in range(tries):
        try:
            Path(path).unlink(missing_ok=True)
            return
        except PermissionError:
            if i == tries - 1 or SYSTEM != "Windows":
                raise
            time.sleep(0.25)


def replace_retry(src: Path, dst: Path, tries: int = 12) -> None:
    """(23-dic-2026) os.replace con paciencia (≈3 s). En Windows, una foto que otro programa tiene abierta un instante
    (miniaturas del Explorador, antivirus, Bridge) no se deja mover: en la Selección IA eso paraba el evento entero. Si
    sigue abierta, un error que dice cuál es y qué hacer (es un OSError, como el de siempre)."""
    import time
    for i in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError as e:
            if i == tries - 1 or SYSTEM != "Windows":
                raise PermissionError(f"«{Path(src).name}» está abierta en otro programa y no se puede mover: "
                                      "ciérralo y pulsa Reintentar.") from e
            time.sleep(0.25)


def migrate_event_layout(ev) -> list[str]:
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


def pureraw_presets_file(app_path: str = "") -> Path | None:
    ver = _version_of(app_path) or 6
    names = [f"DxO PureRAW {ver}", "DxO PureRAW 6"]
    roots: list[Path] = []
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


# (7-dic-2026) DNG siempre comprimido: 1 = JPEG XL (10 MB por foto de 24 MP); 0 = JPEG sin pérdida (86 MB).
# Medido con un CR2 de 6000×4000: la vista previa interna sigue igual y los programas de después lo leen bien.
DNG_COMPRESSION = 1
# (14-dic-2026, el usuario: «verifica que estás escogiendo en DxO DeepPRIME XD3 comprimido para que pesen menos los
# DNGs») El método de ruido va fijo, igual que la compresión: 5 = DeepPRIME XD3 (el valor del preajuste de fábrica
# «DeepPRIME XD3 - DNG»; «DeepPRIME 3 - DNG» trae 3). Medido en los eventos reales: «Boda - 6 dic 2026» (A7 III,
# 24 MP) 266 DNG XD3 + JPEG XL, 10,4 MB de media; «Boda - 5 dic 2026» (26 MP) 310, 18,5 MB.
DXO_XD3 = 5
# (23-dic-2026) Lo que el preajuste de PureRAW debe decir siempre: solo DNG, comprimido, con DeepPRIME XD3, y sin mandarlo a
# otra app al acabar. Un TIFF o un JPEG además del DNG son 140 MB más por foto que RawFlow no usa.
DXO_MUST = {"DngOutputFormat": True, "DngCompressionTypeSavedValue": DNG_COMPRESSION, "ProcessingTypedValue": DXO_XD3,
            "JpegOutputFormat": False, "TiffOutputFormat": False, "SmartObjectFormat": False,
            "ExportToApplicationActivatedValue": False}
DNG_JPEG_XL = 52546                 # etiqueta TIFF 259 (Compression) de la imagen principal; 7 = JPEG sin pérdida


def ensure_preset_first(app_path: str, preset: str = DEFAULT_PRESET,
                        subfolder: str = OUTPUT_SUBFOLDER, destination: Path | None = None) -> str:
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
        }
    else:
        wanted = {
            "SubfolderActivatedValue": bool(subfolder),
            "SubfolderValue": subfolder,
            "CustomDestinationFolderActivatedValue": False,
        }
    wanted.update({k: v for k, v in DXO_MUST.items() if v or k in match})     # (los «no» solo si esa versión los tiene)
    changed = data[0] is not match or any(match.get(k) != v for k, v in wanted.items())
    if changed:
        keep_original(path, "dxo_antes_de_RawFlow.json")
        match.update(wanted)
        data.remove(match)
        data.insert(0, match)
        tmp = path.with_suffix(".rawflow.tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    return match["name"]


def keep_original(path: Path, name: str) -> None:
    """Copia de un archivo de ajustes de OTRO programa (DxO, JPEGmini) tal como estaba antes de que RawFlow lo tocara: la
    primera vez y nunca más. (24-dic-2026) En la carpeta de RawFlow; antes se quedaba dentro de la del programa."""
    dest = carpeta.datos() / "preajustes_respaldo" / name
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)


def _batch_dirs() -> list[Path]:
    """Dónde deja RawFlow la lista de fotos para PureRAW: [la de siempre, la de repuesto]. Mac: /private/tmp, como su plugin.
    Windows (24-dic-2026): en la carpeta de RawFlow; PureRAW recibe la ruta entera. De repuesto, el TEMP de Windows."""
    if SYSTEM == "Darwin":
        return [Path("/private/tmp")] * 2
    import tempfile
    return [carpeta.temporal(), Path(os.environ.get("TEMP") or tempfile.gettempdir())]


BATCH_ALT = [False]        # DxO ya falló una vez en este evento: la lista, donde iba siempre (por si fuera por la carpeta)


def start_pureraw_batch(app_path: str, raw_paths: list[str]) -> Path:
    """Manda los RAW a PureRAW para que los procese solo. Devuelve el batch file."""
    import uuid
    batch = _batch_dirs()[BATCH_ALT[0]] / f"DxO-BatchFile-RawFlow-{uuid.uuid4().hex[:12]}.txt"
    batch.write_text("\n".join(raw_paths), encoding="utf-8")
    args = ["--as-lightroom-last-settings-plugin", "--lr-version=14.0", f"--batch-file={batch}"]
    if SYSTEM == "Darwin":
        subprocess.Popen(["open", "-n", "-g", "-a", app_path, "--args", *args])
    elif SYSTEM == "Windows":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        # (22-dic-2026) lanzarlo «minimizado» (STARTUPINFO) no sirve: DxO enseña su ventana igual, medido 3 y 3 veces. En
        # un evento la mandan al monitor izquierdo winscreen._hook_loop (asoma 0,02-0,1 s) y minimize_quiet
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
    empieza como JPEG no se juzga (no es de un programa del evento), salvo si empieza por ceros: así queda un archivo a
    medio guardar tras un corte de luz (con su nombre y su tamaño). Como `imagen_win._jpeg_complete` y
    `jpegmini_win._is_jpeg`, que ya lo miraban en Bridge y en JPEGmini."""
    try:
        with open(path, "rb") as f:
            head = f.read(2)
            if not head:
                return True
            if head != b"\xff\xd8":
                return head == b"\0\0"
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


def dng_compression(path) -> int | None:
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


def dng_quality(dngs, sample: int = 6) -> tuple[list[str], float]:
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


def _xmp_blocks(p: Path) -> list[bytes] | None:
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


def parse_volume_health(text: str) -> list[tuple[str, str, str]]:
    """Líneas «G|MI BODA|Warning» (salida de failing_drives) → [("G", "MI BODA", "Warning")], sin las sanas."""
    out = []
    for line in (text or "").splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) == 3 and len(parts[0]) == 1 and parts[0].isalpha() and parts[2] and parts[2] != "Healthy":
            out.append((parts[0].upper(), parts[1], parts[2]))
    return out


def failing_drives(timeout: float = 15.0) -> list[tuple[str, str, str]]:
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
    """«diagnostico», en la carpeta de datos (carpeta.py); en pruebas, la temporal de esa ejecución."""
    return carpeta.datos() / "diagnostico"


# (5.25) 16-dic-2026, «Boda - 12 dic 2026»: a las 02:37:23 se abrió el Tráiler automático y, como hace al abrirse,
# cerró DxO PureRAW «para ir más rápido» a mitad del paso 2 (272 de 423; RawFlow lo reabrió con las 151 que faltaban).
# Mientras un evento corre, RawFlow deja este archivo: un programa que lo vea con el pid vivo NO debe cerrar las apps de
# EVENT_APPS (las usa el evento). Se borra al terminar; si RawFlow se cae, queda con un pid muerto (= no hay evento).
EVENT_APPS = ["PureRAWv6.exe", "PureRAWv6_saver.exe", "ImagenAI.exe", "Adobe Bridge.exe", "Luminar Neo.exe",
              "CineSlide.exe", "JPEGmini Pro.exe", "Retouch4me*"]


def event_mark_path() -> Path:
    return carpeta.datos() / "evento_en_marcha.json"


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


def event_running() -> dict | None:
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


def keep_bad_jpeg(p, dng_dir=None) -> Path | None:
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


def without_imagen(paths) -> list[Path]:
    """Las que NO llevan las ediciones de Imagen."""
    return [Path(p) for p in paths if not has_imagen_edits(p)]


# (23-dic-2026, «verifica que Imagen tenga su perfil con sus 5 herramientas activadas») Lo que cada herramienta de IA de
# Imagen deja escrito en el DNG. Medido en «Boda - 12 dic 2026» (682 DNG): recorte y giro en 682, máscara de fondo en 682,
# la de sujeto en 676 y dientes en 374 (las fotos donde se ven).
IMAGEN_TOOL_XMP = {"recortar": rb'crs:HasCrop(?:="|>)True', "enderezar": rb'crs:CropAngle(?:="|>)[-+]?(?!0+(?:\.0*)?["<])[0-9.]',
                   "sujeto": rb'Imagen Subjects? Mask', "dientes": rb'Imagen Masks - Whiten Teeth',
                   "fondo": rb'Imagen Background Mask', "piel": rb'Imagen Masks - (?:Smooth )?Skin'}


def imagen_tools_in(paths) -> dict[str, int]:
    """En cuántas de estas fotos se ve cada herramienta de Imagen (solo lee sus metadatos: 682 DNG, unos 2 s)."""
    import re
    rx = {k: re.compile(v) for k, v in IMAGEN_TOOL_XMP.items()}
    out = dict.fromkeys(rx, 0)
    for p in paths:
        data = b"".join(_xmp_blocks(Path(p)) or [])
        for k, r in rx.items():
            out[k] += bool(r.search(data))
    return out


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


def remove_broken_dngs(out_dir: Path) -> list[str]:
    """Borra los DNG cortados (para que DxO los vuelva a hacer). Devuelve sus nombres."""
    gone = []
    ev = event_of_dngs(out_dir)
    # (23-dic-2026) solo si está su RAW para rehacerlo: de una recuperada de un evento terminado, ese DNG es lo único que queda
    raws = {p.stem.lower() for p in originals(ev)} if raw_dir(ev) in Path(out_dir).parents and raw_dir(ev) != ev else None
    if out_dir.is_dir():
        for p in out_dir.glob("*.dng"):
            try:
                if dng_complete(p):
                    continue
                if raws is None or dng_base(p) in raws:
                    p.unlink()
                    gone.append(p.name)
                    continue
                mal = raw_dir(ev) / BAD_SUBFOLDER        # sin su RAW no se puede rehacer: ni se borra ni para el evento
                mal.mkdir(exist_ok=True)
                if not (mal / p.name).exists():
                    replace_retry(p, mal / p.name)
                    with open(mal / "motivos.txt", "a", encoding="utf-8") as fh:
                        fh.write(f"{p.name}\tDNG dañado (se cortó al escribirlo) y su RAW ya no está\n")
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


def apartadas(event_dir: Path) -> dict[str, str]:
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


def good_raws(event_dir: Path, exts: set | None = None) -> list[Path]:
    """Los RAW que siguen el proceso: los de «1 Original» (aún sin separar, o de antes de la Selección IA) y los de
    «1 Original/Fotos buenas». Nunca los de «Fotos malas»."""
    exts = exts or RAW_EXTENSIONS
    out: list[Path] = []
    hechas = delivered(event_dir)                  # (23-dic-2026) de un evento terminado: ya entregadas, no son trabajo
    for d in (raw_dir(event_dir), raw_dir(event_dir) / GOOD_SUBFOLDER):
        if d.is_dir():
            todos = [p for p in d.iterdir() if p.is_file() and not p.name.startswith(".")]
            fuentes = {p.stem.lower() for p in todos if p.suffix.lower() in RAW_EXTENSIONS and "-DxO" not in p.stem}
            # Windows: PureRAW deja su DNG («X-DxO_….dng») junto al RAW «X» hasta que pasa a «2 DNGs». Ese DNG es el
            # RESULTADO de una foto, no otra foto: contado como RAW, uno a medias (DxO cortado) se mandaba a revelar
            # como si fuera nuevo y el paso nunca terminaba.
            out += [p for p in todos if p.suffix.lower() in exts
                    and not (p.suffix.lower() == ".dng" and "-DxO" in p.stem and dng_base(p) in fuentes)
                    and not is_named_dng(p)        # (14-dic-2026) los DNG ya renombrados al acabar: no son fotos nuevas
                    and p.stem.lower() not in hechas]
    return sorted(out, key=lambda p: p.name)


BAD_DNG_SUBFOLDER = "DxO"   # (7-dic-2026) «1 Original/Fotos malas/DxO»: los DNG de las malas, hasta el final.
# FUERA de «DNGs»: la app de Imagen (Windows) mira también sus subcarpetas y no creaba el proyecto («Imagen ve 6
# fotos en la carpeta y hay 5 DNG», prueba real del 7-dic). La ventana «Fotos malas» y sus cuentas no miran subcarpetas.


def parked_dir(event_dir: Path) -> Path:
    return raw_dir(event_dir) / BAD_SUBFOLDER / BAD_DNG_SUBFOLDER


def _dng_index(*dirs: Path) -> dict[str, Path]:
    """{nombre base del RAW: su DNG de DxO completo} de esas carpetas (sin subcarpetas)."""
    out: dict[str, Path] = {}
    for d in dirs:
        if d.is_dir():
            ok = processed_stems(d)                      # los completos (comprobados enteros: dng_complete)
            aqui: dict[str, Path] = {}
            for p in sorted(d.iterdir()):
                if p.is_file() and p.suffix.lower() == ".dng" and "-DxO" in p.stem and (b := dng_base(p)) in ok:
                    if b not in aqui or not dng_complete(aqui[b]):      # (DxO se cayó y repitió: hay dos, y el cortado no vale)
                        aqui[b] = p
            for b, p in aqui.items():
                out.setdefault(b, p)
    return out


def _raw_files(d: Path) -> list[Path]:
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
                replace_retry(p, dngs / p.name)
                n += 1
    for src, dst, want in ((dngs, parked, bad), (parked, dngs, good)):
        for base, p in _dng_index(src).items():
            if base in want:
                dst.mkdir(parents=True, exist_ok=True)
                if not (dst / p.name).exists():
                    replace_retry(p, dst / p.name)
                    n += 1
    return n


# (23-dic-2026, el usuario: «NUNCA DEBE ELIMINAR RAWFLOW LAS FOTOS ORIGINALES… los RAW sí elimínalos, lo que no debes son los
# DNG») Hasta la 5.42, al acabar se borraba «Fotos malas» con los DNG de DxO de las apartadas: en «Boda - 12 dic 2026» quedaron
# 682 de sus 1.044 fotos, y entre las 362 que faltaban había familias que la Selección IA había tomado por repetidas (se rehicieron
# porque sus RAW aún estaban en otro disco). Ahora se borran los RAW con su DNG entero y los JPEG de paso; un DNG, nunca.
# Esta marca, dentro de «Original», dice qué fotos entregó ya este evento y hasta qué número: si vuelves a abrirlo no se repite
# nada, y una mala que recuperas (o una foto nueva) sale detrás, sin tocar las entregadas.
DONE_MARK = ".rawflow_entregadas.json"


def originals(event_dir: Path) -> list[Path]:
    """Los RAW de la cámara de un evento, estén sueltos en «Original», en «Fotos buenas» o en «Fotos malas»."""
    raw = raw_dir(Path(event_dir))
    return [p for d in (raw, raw / GOOD_SUBFOLDER, raw / BAD_SUBFOLDER) for p in _raw_files(d)
            if not (d == raw and is_named_dng(p))]


def _done_mark(event_dir: Path) -> dict:
    import json
    try:
        d = json.loads((raw_dir(Path(event_dir)) / DONE_MARK).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _delivered_when(event_dir: Path) -> dict[str, float | None]:
    """{nombre base: hora de la toma, o None si no se sabe} de las fotos que el evento ya entregó."""
    fotos = _done_mark(event_dir).get("fotos")
    if isinstance(fotos, dict):
        return {str(k).lower(): float(v) if isinstance(v, (int, float)) else None for k, v in fotos.items()}
    return {str(k).lower(): None for k in fotos} if isinstance(fotos, list) else {}


def delivered(event_dir: Path) -> set:
    """Las fotos que un evento ya terminado entregó (nombre base del RAW, en minúsculas). Vacío: aún no terminó ninguna vez."""
    return set(_delivered_when(event_dir))


def _taken(p) -> float | None:
    """La hora de la toma que guardó la cámara (la llevan el RAW, su DNG y el JPEG); None si no la trae."""
    from . import seleccion_win                          # (solo lee la cabecera; vale en Mac y en Windows)
    return seleccion_win.shot_time(str(p))


def separate_twins(event_dir: Path) -> int:
    """(23-dic-2026) RAW añadidos a un evento terminado que se llaman como una foto ya entregada, pero son otra (la segunda
    cámara numera igual): pasan a «DSC1000_1.ARW». Con el mismo nombre se daban por entregados: ni se procesaban ni se decía, y
    al acabar se podían borrar emparejados con el DNG de la otra. Se sabe por la hora de la toma. Devuelve cuántos."""
    ev = Path(event_dir)
    raw, cuando, malas = raw_dir(ev), _delivered_when(ev), {dng_base(q): q for q in bad_dngs(ev)}
    n = 0
    for p in originals(ev) if cuando or malas else []:
        s = p.stem.lower()
        t0 = cuando.get(s)
        if t0 is None and s in malas and p.parent != raw / BAD_SUBFOLDER:      # (o como una apartada: al recuperarla, se daba por
            t0 = _taken(malas[s])                                             # entregada y no salía)
        if t0 is None or p.parent == raw / BAD_SUBFOLDER:
            continue
        t = _taken(p)
        if t is None or abs(t - t0) < 1.0:                # (el DNG puede no traer las centésimas de la cámara)
            continue
        ocupados = set(cuando) | set(malas) | {q.stem.lower() for q in originals(ev)}
        k = next(i for i in range(1, 10_000) if f"{p.stem}_{i}".lower() not in ocupados)
        for x in (p, p.with_suffix(".xmp"), p.with_suffix(".XMP")):
            if x.is_file():
                try:
                    _rename_retry(x, x.with_name(f"{p.stem}_{k}{x.suffix}"))
                except OSError:
                    break
        else:
            n += 1
    return n


def bad_dngs(event_dir: Path) -> list[Path]:
    """Los DNG de DxO de las fotos apartadas («Fotos malas», o su carpeta «DxO» mientras el evento trabaja)."""
    bad = raw_dir(Path(event_dir)) / BAD_SUBFOLDER
    return sorted(p for d in (bad, bad / BAD_DNG_SUBFOLDER) if d.is_dir() for p in d.iterdir()
                  if p.is_file() and p.suffix.lower() == ".dng" and "-DxO" in p.stem)


def delivered_finals(event_dir: Path) -> int:
    """Hasta qué número entregó un evento ya terminado («682.jpg» → 682); 0 si aún no terminó ninguna vez. Las de un segundo pase
    (una mala que recuperas, fotos nuevas) van detrás, y las entregadas no se tocan: antes se perdían unas u otras."""
    try:
        return max(0, int(_done_mark(event_dir).get("finales") or 0))
    except (ValueError, TypeError):
        return 0


def all_delivered(event_dir: Path) -> bool:
    """¿Este evento ya terminó y no hay nada nuevo desde entonces (ni un RAW ni un DNG de DxO sin entregar)?"""
    ev = Path(event_dir)
    if not delivered_finals(ev) or good_raws(ev):
        return False
    return processed_stems(ev / OUTPUT_SUBFOLDER) <= delivered(ev)


def pending_dngs(event_dir: Path) -> list[Path]:
    """Los DNG de «DNGs» que un evento ya entregado aún no entregó (una mala recuperada, fotos nuevas)."""
    d, ya = Path(event_dir) / OUTPUT_SUBFOLDER, delivered(event_dir)
    return sorted(p for p in d.glob("*.dng") if not p.name.startswith(".") and dng_base(p) not in ya) if d.is_dir() else []


def final_number(p) -> int | None:
    """7 para «7.jpg»; None para cualquier otro nombre («Portada.jpg», o «0007.jpg»: un RAW que ya se llamaba solo con números)."""
    p = Path(p)
    s = p.stem
    return int(s) if p.suffix.lower() in (".jpg", ".jpeg") and s.isascii() and s.isdigit() and str(int(s)) == s else None


def _last_final(final: Path) -> int:
    fin = Path(final)
    return max((n for j in fin.iterdir() if (n := final_number(j)) is not None), default=0) if fin.is_dir() else 0


def _mark_delivered(event_dir: Path, fotos: dict[str, float | None], finales: int, en: str = "") -> None:
    """`en`: la carpeta en la que se entregaron («Retouch4me», si no pudieron pasar a «Fotos finales»): de ahí no se borra ninguna."""
    import json
    from datetime import datetime as _dt
    p = raw_dir(Path(event_dir)) / DONE_MARK
    tmp = p.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"que_es": "Fotos de este evento que RawFlow ya entregó: si lo vuelves a abrir, no se repiten",
                   "cuando": _dt.now().isoformat(timespec="seconds"), "finales": finales, "en": en or _done_mark(event_dir).get("en", ""),
                   "fotos": dict(sorted(fotos.items()))},
                  fh, ensure_ascii=False, indent=0)
        fh.flush()
        os.fsync(fh.fileno())                            # (si se va la luz justo ahora, que no quede en ceros)
    os.replace(tmp, p)
    if SYSTEM == "Windows":                              # (con un punto delante, el Explorador la enseñaría igual)
        import ctypes
        ctypes.windll.kernel32.SetFileAttributesW(str(p), 0x2)


def swap_finals(tmp: Path, out: Path, keep: int = 0) -> None:
    """La exportación nueva (`tmp`) pasa a ser la carpeta de fotos finales `out`. Con `keep` (las que ya entregó este evento,
    1.jpg … keep.jpg) se añaden a las que hay; si no, la sustituye entera. (23-dic-2026) Se sustituía siempre: una sola foto
    procesada después de terminar se llevaba por delante todas las entregadas."""
    import shutil
    tmp, out = Path(tmp), Path(out)
    nuevas = [p for p in tmp.iterdir() if p.is_file()]
    if keep and out.is_dir():
        pisan = [p.name for p in nuevas if (n := final_number(p)) is not None and n <= keep]
        if pisan:
            raise RuntimeError(f"«{pisan[0]}» ya es una foto entregada de este evento: no la sustituyo.")
    elif out.is_dir():
        ev = out.parent
        if _last_final(out) and (named_dngs(ev) or (raw_dir(ev) / DONE_MARK).exists()):
            _rename_retry(out, unique_folder(out.with_name(f"{out.name} (antes)")))     # ya terminó una vez y no se sabe cuántas
        else:                                            # entregó: aparte, nunca fuera
            for p in list(out.iterdir()):                # (las de un intento anterior; una portada tuya, o una carpeta, se queda)
                if p.is_file() and final_number(p) is not None:
                    unlink_retry(p)
            if not any(out.iterdir()):
                out.rmdir()
    if not out.is_dir():
        tmp.rename(out)
        return
    for p in nuevas:
        replace_retry(p, out / p.name)
    shutil.rmtree(tmp, ignore_errors=True)


def finish_event(event_dir: Path, final: Path) -> tuple[int, int, list[str]]:
    """Con el evento entregado (sus finales, en `final`): apunta qué fotos entregó (DONE_MARK) y borra PARA SIEMPRE cada RAW cuyo
    DNG de DxO está completo (comprobado entero, ver dng_complete). (23-dic-2026) Nunca un DNG: el de una foto mala ocupa el sitio
    de su RAW en «Fotos malas», con su motivo, y se puede seguir recuperando. Los RAW sin DNG (DxO no los revela) se quedan.
    Si se corta a mitad, se puede repetir. Devuelve (RAW borrados, bytes liberados, los que se quedaron)."""
    ev = Path(event_dir)
    raw = raw_dir(ev)
    dngs, parked = ev / OUTPUT_SUBFOLDER, parked_dir(ev)
    park_bad_dngs(ev)
    entregadas = _delivered_when(ev)
    entregadas.update({dng_base(p): _taken(p) for p in _dng_index(dngs).values() if entregadas.get(dng_base(p)) is None})
    ultima, antes = _last_final(final), delivered_finals(ev)
    _mark_delivered(ev, entregadas, max(antes, ultima), Path(final).name if ultima > antes else "")      # (repetido: sigue donde se entregó)
    idx = _dng_index(dngs, parked, raw / BAD_SUBFOLDER)
    # (los que ya se entregaron, «<evento> -N.dng»: si devolviste sus RAW al evento, aquí se quedaban para siempre)
    nombradas = {Path(s).stem.lower(): q for q in named_dngs(ev) if (s := raw_name_in(q))}
    n, freed, kept = 0, 0, []
    todos = originals(ev)
    veces: dict[str, int] = {}
    for p in todos:
        veces[p.stem.lower()] = veces.get(p.stem.lower(), 0) + 1
    for p in todos:
        mala = p.parent == raw / BAD_SUBFOLDER
        dng = idx.get(p.stem.lower())
        if dng is None and not mala:                     # (una entregada no se mueve nunca a «Fotos malas»)
            dng = nombradas.get(p.stem.lower())
            dng = dng if dng is not None and dng_complete(dng) else None
        t, t_dng = (_taken(p), _taken(dng)) if dng is not None else (None, None)
        # (el DNG tiene que ser el de ESTE RAW, no el de otra foto con su número —la 2.ª cámara, o DSC1.CR2 y DSC1.ARW—: misma
        # hora de la toma; si no la traen, solo si no hay otro RAW que se llame igual)
        otra = abs(t - t_dng) >= 1.0 if t is not None and t_dng is not None else veces[p.stem.lower()] > 1
        if dng is None or not dng.is_file() or otra:
            kept.append(p.name)
            continue
        if mala:                                         # su DNG se queda en su lugar, con su motivo
            target = p.parent / dng.name
            if dng != target:
                if target.exists():
                    kept.append(p.name)
                    continue
                try:
                    replace_retry(dng, target)
                except OSError:                          # abierto en otro programa: ese se queda; los demás siguen
                    kept.append(p.name)
                    continue
        try:
            size = p.stat().st_size
            p.unlink()
        except OSError:
            kept.append(p.name)
            continue
        n, freed = n + 1, freed + size
        for side in (p.with_suffix(".xmp"), p.with_suffix(".XMP")):
            try:
                side.unlink(missing_ok=True)
            except OSError:                              # (abierto en otro programa: se queda; los demás RAW siguen)
                pass
    f = raw / BAD_SUBFOLDER / "motivos.txt"              # el motivo de cada una pasa al nombre de su DNG (también las de antes, si
    try:                                                 # se cortó a mitad: se quedaban sin motivo para siempre)
        suyo = {dng_base(q): q.name for q in bad_dngs(ev)}
        lineas = f.read_text(encoding="utf-8").splitlines() if f.is_file() else []
        out = []
        for line in lineas:
            name, tab, why = line.partition("\t")
            out.append(suyo.get(dng_base(name), name) + tab + why if tab and not (f.parent / name).exists() else line)
        if out != lineas:
            f.write_text("\n".join(out) + "\n", encoding="utf-8")
    except (OSError, ValueError):                        # (o lo guardaste con otra codificación)
        pass
    for d in (parked, raw / GOOD_SUBFOLDER):             # carpetas que quedaron vacías
        try:
            d.rmdir()
        except OSError:
            pass
    return n, freed, kept


def raw_name_in(p) -> str:
    """De qué RAW viene un DNG de DxO, según él mismo (OriginalRawFileName, etiqueta 50827: «DSC05915.ARW»); «» si no lo dice.
    Vale también cuando ya se llama «<evento> -7.dng»."""
    import struct
    try:
        st = os.stat(p)
        k = (str(p), st.st_size, st.st_mtime_ns)
        if k not in _RAW_NAME:
            _RAW_NAME[k] = _raw_name_in(p, struct)
        return _RAW_NAME[k]
    except OSError:
        return ""


_RAW_NAME: dict[tuple, str] = {}     # (la ventana «Fotos malas» lo pregunta de todos los DNG por cada foto que miras)


def _raw_name_in(p, struct, etiqueta: int = 50827) -> str:
    try:
        with open(p, "rb") as f:
            h = f.read(8)
            e = "<" if h[:2] == b"II" else ">"
            f.seek(struct.unpack(e + "I", h[4:8])[0])
            for _ in range(struct.unpack(e + "H", f.read(2))[0]):
                tag, _typ, n, val = struct.unpack(e + "HHII", f.read(12))
                if tag == etiqueta and 4 < n < 1024:
                    f.seek(val)
                    return f.read(n).split(b"\0")[0].decode("utf-8", "replace")
    except (OSError, struct.error):
        pass
    return ""


def made_by_dxo(p) -> bool:
    """¿Este DNG lo hizo DxO? Lo dice él mismo (Software: «DxO PureRAW 6»), se llame como se llame."""
    import struct
    return Path(p).suffix.lower() == ".dng" and _raw_name_in(p, struct, 305).startswith("DxO")


def adopt_dxo_dngs(event_dir: Path, llegaron=None) -> int:
    """(26-dic-2026, un «Boda - 12 dic 2026 -5.dng» arrastrado al inicio: «No hay DNG en …/DNGs», cuatro veces) DNG que ya hizo DxO y
    llegan como fotos de un evento nuevo: sueltos en «Original» nadie los veía (con el nombre de otro evento parecen ya entregados) o
    se revelaban dos veces. Pasan a «DNGs», con el nombre de su RAW, y el evento sigue desde ahí: DxO no los repite y, si ya llevan
    las ediciones de Imagen, tampoco se vuelven a subir ni a cobrar. `llegaron`: los nombres que acaba de traer el paso 1; sin
    ellos (al retomar un evento), solo si de ese evento aún no ha salido nada: los de uno terminado no se tocan. Devuelve cuántos."""
    ev = Path(event_dir)
    raw, dngs = raw_dir(ev), ev / OUTPUT_SUBFOLDER
    if not raw.is_dir():
        return 0
    if llegaron is None:
        if not dngs.is_dir() or (ev / DONE_MARK).exists() or (raw / DONE_MARK).exists() or any(
                d.is_dir() and d != raw and not d.name.startswith(".") for d in ev.iterdir()):
            return 0
    else:
        llegaron = {str(n).lower() for n in llegaron}
    n = 0
    for p in sorted(raw.iterdir()):
        if (not p.is_file() or p.name.startswith(".") or p.suffix.lower() != ".dng" or llegaron is not None and p.name.lower() not in llegaron
                or not made_by_dxo(p) or not dng_complete(p)):
            continue
        # uno que DxO acaba de dejar junto a su RAW es de este evento: de ese se encarga collect_dxo_dngs
        hay = {q.stem.lower() for q in originals(ev) if q != p} | (processed_stems(dngs) if dngs.is_dir() else set())
        if "-DxO" in p.stem and dng_base(p) in hay:
            continue
        base = p.stem.split("-DxO")[0] if "-DxO" in p.stem else Path(raw_name_in(p)).stem or p.stem.replace(" -", "_")
        cola = p.stem[len(base):] if "-DxO" in p.stem else "-DxO"
        k = next(i for i in range(10_000) if (f"{base}_{i}" if i else base).lower() not in hay)
        dngs.mkdir(parents=True, exist_ok=True)
        try:
            _rename_retry(p, dngs / f"{base}{f'_{k}' if k else ''}{cola}.dng")
            n += 1
        except OSError:
            pass
    return n


def adopt_delivered(event_dir: Path, final: Path) -> int:
    """(23-dic-2026) Un evento terminado con una versión de antes (borraba los RAW y no dejaba marca): se apunta qué fotos entregó
    (lo dicen sus DNG «<evento> -N.dng», ver raw_name_in, y los metadatos de las finales) y hasta qué número. Así, si le devuelves
    sus RAW, no se revela y se retoca otra vez entero, y lo que añadas va detrás. El número lo dan los mismos DNG: vale aunque
    renombraras las finales para el cliente, las repartieras en carpetas o te las llevaras. Devuelve cuántas; 0 si no es el caso."""
    ev, fin = Path(event_dir), Path(final)
    suyos = named_dngs(ev)
    if _done_mark(ev):            # (una marca ilegible, en ceros por un corte de luz, no cuenta)
        return 0
    jpgs = [j for j in fin.rglob("*") if j.suffix.lower() in (".jpg", ".jpeg") and not j.name.startswith(".")] if fin.is_dir() else []
    if not suyos and jpgs and not (ev / IMAGEN_SUBFOLDER).is_dir() and not (ev / JPEG_SIN_SUBFOLDER).is_dir():
        # (7 al 14-dic: los DNG se quedaban en «DNGs») con finales y sin JPEG de paso, ya terminó. Suyos: todos si hay una final por
        # cada uno; si hay más DNG que finales (añadiste fotos), los que ya no tienen su RAW
        d, con_raw, hay = _dng_index(ev / OUTPUT_SUBFOLDER), {p.stem.lower() for p in originals(ev)}, max(_last_final(fin), len(jpgs))
        sin = [q for b, q in d.items() if b not in con_raw]
        suyos = list(d.values()) if hay >= len(d) else sin if hay * 2 >= len(sin) else []
    if not suyos:
        return 0
    hechas = {Path(n).stem.lower(): _taken(q) for q in suyos if (n := raw_name_in(q))}
    if len(hechas) < len(suyos):                         # (alguno no lo dice: lo que digan sus finales)
        for s in filter(None, map(source_stem, jpgs)):
            hechas.setdefault(s, None)
    try:
        _mark_delivered(ev, hechas, max(_last_final(fin), len(jpgs), *(int(m.group(0)[2:]) for q in suyos if (m := _NAMED_DNG.search(q.stem)))))
    except OSError:
        return 0
    return len(hechas)


def bring_finals(event_dir: Path, final: Path) -> Path:
    """(24-dic-2026) Las fotos que se entregan, siempre en «Fotos finales»: con Luminar apagado a mitad del evento (o sin instalar) se
    quedaban dentro de «Original/Retouch4me», y en «Original» solo tienen que quedar los DNG. Si en «Fotos finales» ya hay alguna, o una está
    abierta en otro programa, se entregan donde están. Lo tuyo que hubiera ahí (un contrato, una carpeta, el «desktop.ini» de Windows) se
    queda con ellas: antes bastaba eso para no moverlas, y al recuperar luego una mala Luminar volvía a editar todas las entregadas.
    Devuelve la carpeta en la que quedan."""
    ev, final = Path(event_dir), Path(final)
    top = ev / LUMINAR_SUBFOLDER
    if final.resolve() != (ev / FINAL_SUBFOLDER).resolve() or not final.is_dir() or any(top.glob("*.jp*g")):
        return final
    suyo: list[str] = []
    try:
        for x in list(top.iterdir()) if top.is_dir() else ():
            if (final / x.name).exists():
                if x.name.lower() not in ("desktop.ini", "thumbs.db", ".ds_store"):
                    raise FileExistsError(x.name)
                x.unlink()
                continue
            replace_retry(x, final / x.name)
            suyo.append(x.name)
        if top.is_dir():
            top.rmdir()
        replace_retry(final, top)
    except OSError:
        for nombre in suyo:                                  # no se pudo: lo tuyo, donde estaba
            try:
                top.mkdir(exist_ok=True)
                replace_retry(final / nombre, top / nombre)
            except OSError:
                pass
        return final
    return top


def kept_retouched(event_dir: Path, final: Path) -> bool:
    """¿Hay en «Original/Retouch4me» fotos que no están entre las entregadas (`final`), o están más pequeñas? Entonces no se borra.
    (23-dic-2026) Con Luminar apagado se entregó ahí, y con unas pocas copiadas a «Fotos finales» para redes se borraban todas las demás
    (tampoco las que ya llevan el nombre de su parte: «Iglesia 012.jpg»)."""
    ev, final = Path(event_dir), Path(final)
    if (ev / FINAL_SUBFOLDER).resolve() == final.resolve():
        return False
    ahi = _done_mark(ev).get("en") == (ev / FINAL_SUBFOLDER).name      # (se entregó ahí)
    entregadas = {q.name.lower(): q for q in final.glob("*.jp*g")}
    entregadas.update({f"{k}.jpg": final / nombre for nombre, k in renamed_finals(ev).items() if (final / nombre).is_file()})
    for q in (ev / FINAL_SUBFOLDER).rglob("*"):
        if q.is_file() and q.suffix.lower() in (".jpg", ".jpeg") and not q.name.startswith("."):
            esta = entregadas.get(q.name.lower())
            if ahi or esta is None or _smaller(esta, q):
                return True
    return False


def clean_original(event_dir: Path, final: Path) -> tuple[int, int]:
    """(7-dic-2026, pedido) Con el evento terminado y revisado se borran los JPEG de paso («Imagen AI», «JPEG sin Imagen»,
    «Retouch4me») y las marcas de RawFlow. (23-dic-2026) Nunca «Fotos malas» (ahí están los DNG de las apartadas), ni una carpeta
    de paso en la que haya un DNG o un RAW. Tampoco `final` (la carpeta de las fotos entregadas, que según los pasos encendidos
    puede ser «Original/Retouch4me»); sin fotos en `final` no se borra nada.
    Devuelve (archivos borrados, bytes liberados)."""
    import shutil
    ev = Path(event_dir)
    raw = raw_dir(ev)
    if not raw.is_dir():
        return 0, 0
    final = Path(final).resolve()
    if not final.is_dir() or not any(not q.name.startswith(".") for q in final.glob("*.jp*g")):
        return 0, 0
    from rawflow.pasos import bridge_directo
    bridge_directo.limpia(ev / OUTPUT_SUBFOLDER)          # (31-dic-2026) los que Bridge siguió haciendo por su cuenta tras un «Parar» en mal momento
    gone = [ev / IMAGEN_SUBFOLDER, ev / JPEG_SIN_SUBFOLDER, ev / FINAL_SUBFOLDER]
    gone = [d for d in gone if d.resolve() != final and d.resolve() not in final.parents]
    n = size = 0
    for d in gone:
        dentro = [q for q in d.rglob("*") if q.is_file()] if d.is_dir() else []
        if not d.is_dir() or any(q.suffix.lower() in RAW_EXTENSIONS for q in dentro):
            continue
        if d == ev / FINAL_SUBFOLDER and kept_retouched(ev, final):
            continue
        for q in dentro:
            try:
                n, size = n + 1, size + q.stat().st_size
            except OSError:
                pass
        shutil.rmtree(d, ignore_errors=True)
    for q in list(raw.glob(".rawflow_*")):               # marcas (JPEGmini…): sueltas en «Original»
        if q.is_file() and q.name not in (DONE_MARK, NUMBERS_MARK, NAMES_MARK, NAMING_MARK):      # (los números, hasta que rename_dngs los use)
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


def named_dngs(event_dir) -> list[Path]:
    """Los DNG renombrados sueltos en «Original» (evento terminado), por su número."""
    raw = Path(event_dir) / RAW_SUBFOLDER
    if not raw.is_dir():
        return []
    out = [q for q in raw.iterdir() if q.is_file() and not q.name.startswith(".") and is_named_dng(q)]
    return sorted(out, key=lambda q: int(_NAMED_DNG.search(q.stem).group(0)[2:]))


# (23-dic-2026) Las finales que exporta Luminar no llevan el nombre de su RAW (en «Boda - 12 dic 2026», ninguna de las 682): los DNG
# se numeraban por orden de nombre y las finales por la hora de la toma. Con una cámara sale igual; con dos, o cuando el contador
# de la cámara da la vuelta (DSC09999 → DSC00001), el DNG «-7» no era el de «7.jpg». Se apunta al numerarlas.
NUMBERS_MARK = ".rawflow_numeros.json"


NAMES_MARK = ".rawflow_nombres.json"         # en «Original», oculta: {"Maquillaje 001.jpg": 1, …} (ver pasos/partes.py)
NAMES_LIST = "nombres de las finales.csv"    # …y lo mismo a la vista, para el usuario (se abre con Excel)
NAMING_MARK = ".rawflow_por_nombrar"         # el evento se cerró y aún falta ponerles nombre (se cortó justo ahí)


def renamed_finals(event_dir) -> dict[str, int]:
    """(23-dic-2026) {nombre: el número que tenía} de las finales que llevan el nombre de su parte del evento ({} si van numeradas).
    Sin la marca (o en ceros por un corte de luz), lo que diga la lista: la boda del 12-dic se nombró a mano y solo tiene la lista."""
    import csv
    import json
    raw = raw_dir(Path(event_dir))
    try:
        d = json.loads((raw / NAMES_MARK).read_text(encoding="utf-8"))
        if isinstance(d, dict) and d:
            return {str(k): int(v) for k, v in d.items()}
    except (OSError, ValueError, TypeError):
        pass
    try:
        with open(raw / NAMES_LIST, encoding="utf-8-sig", newline="") as fh:
            return {f["foto final"]: int(f["número de antes"]) for f in csv.DictReader(fh, delimiter=";")}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def note_numbers(event_dir, numeros: dict[str, int]) -> None:
    """Qué número le tocó a cada foto final ({nombre base del RAW: número}); se suma a lo ya apuntado."""
    import json
    p = raw_dir(Path(event_dir)) / NUMBERS_MARK
    try:
        tmp = p.with_suffix(".tmp")
        nuevos = set(numeros.values())                   # (una que ya no está tuvo quizá ese número: el de ahora manda)
        antes = {k: v for k, v in noted_numbers(event_dir).items() if v not in nuevos}
        tmp.write_text(json.dumps({**antes, **numeros}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass                              # (sin apuntar: se numeran como antes, por los metadatos o por nombre)


def noted_numbers(event_dir) -> dict[str, int]:
    import json
    try:
        d = json.loads((raw_dir(Path(event_dir)) / NUMBERS_MARK).read_text(encoding="utf-8"))
        return {str(k).lower(): int(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _smaller(a: Path, b: Path) -> bool:
    """¿La foto `a` es una copia más pequeña de la `b`? Los píxeles, que los dice el JPEG sin abrirlo; si no se saben, lo que ocupa."""
    from rawflow import etiquetas
    x, y = etiquetas.medidas(a), etiquetas.medidas(b)
    if x is None or y is None:
        return Path(a).stat().st_size < 0.5 * Path(b).stat().st_size
    return x[0] * x[1] < 0.9 * y[0] * y[1]


def delivered_left(event_dir: Path, final: Path, luminar: bool) -> list[str]:
    """(24-dic-2026) Las ya entregadas (o tuyas, si se entregó ahí) que siguen en «Original/Retouch4me» después de `only_new`: una abierta en
    otro programa no se deja apartar. El pase seguía como si nada, Luminar las editaba otra vez y la limpieza borraba las de antes. [] si no
    estorban: ahí es donde se entrega y Luminar está apagado."""
    ev, n = Path(event_dir), delivered_finals(event_dir)
    d = ev / FINAL_SUBFOLDER
    if not n or not d.is_dir() or (d.resolve() == Path(final).resolve() and not luminar):
        return []
    nombres, aqui = renamed_finals(ev), _done_mark(ev).get("en") == d.name
    de_paso = jpg_stems(ev / IMAGEN_SUBFOLDER) | jpg_stems(ev / JPEG_SIN_SUBFOLDER)
    out = []
    for q in d.iterdir():
        if q.name.startswith(".") or not (q.is_dir() or q.suffix.lower() in (".jpg", ".jpeg")):
            continue
        k = None if q.is_dir() else final_number(q) or nombres.get(q.name)
        if k is not None and k <= n or k is None and aqui and (q.is_dir() or q.stem.lower() not in de_paso):
            out.append(q.name)
    return sorted(out, key=lambda x: (len(x), x))


def only_new(event_dir: Path, final: Path) -> int:
    """(23-dic-2026) Antes de un segundo pase, fuera de las carpetas de trabajo lo que ya se entregó: los DNG que se quedaron en
    «DNGs» (un RAW que DxO no reveló, un JPEG abierto en un visor al limpiar, la luz) salen con su número, y los JPEG de paso de
    fotos ya entregadas se quitan. Si no, con una sola recuperada pasaba otra vez por Imagen la boda entera, y cada foto salía
    dos veces. Devuelve cuántos DNG sacó."""
    ev, n = Path(event_dir), delivered_finals(event_dir)
    if not n:
        return 0
    ya, fin = delivered(ev), Path(final).resolve()
    nombres, en = renamed_finals(ev), _done_mark(ev).get("en")
    suya = {k: fin / nombre for nombre, k in nombres.items() if (fin / nombre).is_file()}      # («Iglesia 012.jpg» era la 233.jpg)
    fuera, _avisos = rename_dngs(ev, final, ya)
    de_paso = jpg_stems(ev / IMAGEN_SUBFOLDER) | jpg_stems(ev / JPEG_SIN_SUBFOLDER)
    quedan = 0
    for d in (ev / IMAGEN_SUBFOLDER, ev / JPEG_SIN_SUBFOLDER, ev / FINAL_SUBFOLDER):
        if not d.is_dir() or d.resolve() == fin:
            continue
        for q in list(d.glob("*.jp*g")):
            k = (final_number(q) or nombres.get(q.name)) if d == ev / FINAL_SUBFOLDER else None
            try:
                esta = fin / q.name if (fin / q.name).is_file() else suya.get(k)
                # (se entregó aquí y en «Fotos finales» hay una copia pequeña, la de redes: la buena es esta)
                if q.stem.lower() in ya or (k is not None and k <= n and d.name != en and esta is not None and not _smaller(esta, q)):
                    unlink_retry(q)
                # entregada (o tuya, si se entregó ahí: tu portada pasaba por Luminar), y no está en la que se entrega: aparte, no fuera
                elif k is not None and k <= n or (k is None and d.name == en and not q.name.startswith(".") and q.stem.lower() not in de_paso):
                    aparte = d.with_name(f"{d.name} (antes)")
                    aparte.mkdir(exist_ok=True)
                    replace_retry(q, aparte / q.name)
                else:
                    quedan += 1
            except OSError:
                quedan += 1
        # (24-dic-2026) se entregó aquí y moviste unas a una carpeta tuya («Para el álbum»): con lo demás de antes; la limpieza las borraba
        for x in [x for x in d.iterdir() if x.is_dir() and not x.name.startswith(".")] if d == ev / FINAL_SUBFOLDER and d.name == en else ():
            aparte = d.with_name(f"{d.name} (antes)")
            try:
                aparte.mkdir(exist_ok=True)
                replace_retry(x, unique_folder(aparte / x.name))
            except OSError:
                quedan += 1
    if not quedan and _last_final(fin) > n:              # (pusiste tú ahí una «683.jpg»: la siguiente será la 684)
        _mark_delivered(ev, _delivered_when(ev), _last_final(fin))
    return fuera


def rename_dngs(event_dir, final, solo: set | None = None) -> tuple[int, list[str]]:
    """Saca los DNG de «Original/DNGs» a «Original» como «<evento> -N.dng», N = el número de su foto final (lo dicen
    los metadatos de la final, `source_stem`); los que no tengan final van detrás, en orden de nombre. Su .xmp (las
    ediciones de Imagen) se lleva el mismo nombre. Nunca pisa nada: si el nombre ya existe, ese DNG se queda donde
    estaba. Las «Tanda N» (enlaces a los mismos DNG) se quitan solo si de verdad son el mismo archivo. Si «DNGs»
    queda vacía (o solo con marcas de RawFlow), se quita. Solo renombra: no copia ni borra ninguna foto. `solo`: nada más
    que los de esas fotos (nombres base).
    Devuelve (DNG movidos, avisos)."""
    ev = Path(event_dir)
    src = ev / OUTPUT_SUBFOLDER
    raw = ev / RAW_SUBFOLDER
    avisos: list[str] = []
    if not src.is_dir() or not raw.is_dir():
        return 0, avisos
    dngs = sorted((q for q in src.iterdir() if q.is_file() and q.suffix.lower() == ".dng"
                   and not q.name.startswith(".") and (solo is None or dng_base(q) in solo)), key=lambda q: q.name.lower())
    if not dngs:
        return 0, avisos
    numero: dict[str, int] = {}                          # «dsc1000» → 7 (su final es «7.jpg»)
    fin = Path(final) if final else None
    if fin is not None and fin.is_dir():
        for j in fin.iterdir():
            if j.suffix.lower() in (".jpg", ".jpeg") and j.stem.isdigit() and not j.name.startswith("."):
                s = source_stem(j) or ""
                if s and s not in numero:
                    numero[s] = int(j.stem)
        con_nombre = {k for nombre, k in renamed_finals(ev).items() if (fin / nombre).is_file()}      # («Iglesia 002.jpg» era la 5)
        for s, n in noted_numbers(ev).items():           # lo que no dicen los metadatos, lo dice lo apuntado al numerarlas
            if s not in numero and n not in numero.values() and ((fin / f"{n}.jpg").is_file() or n in con_nombre):
                numero[s] = n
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
            avisos.append(f"No pude mover «{q.name}» ({error_text(e, 60)})")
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
    if not src.exists():                                 # todos con su número: lo apuntado ya no hace falta
        (raw / NUMBERS_MARK).unlink(missing_ok=True)
    return movidos, avisos


def pending_raws(event_dir: Path, subfolder: str = OUTPUT_SUBFOLDER, exts: set | None = None) -> list[str]:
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
