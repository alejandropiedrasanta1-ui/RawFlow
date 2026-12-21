"""⚙ Ajustes › Programas: los programas que usa RawFlow, si están, su versión, dónde descargarlos, si tienen una
actualización y desinstalarlos «desde la raíz», como si nunca se hubieran instalado (solo Windows).

(21-dic-2026, el usuario: «que diga PROGRAMAS y salga todos los programas instalados que use el programa y pueda
desinstalarlo desde raíz como si fuera nuevo… con clic derecho que diga descargar el programa y verificar
actualizaciones».)

Desinstalar desde la raíz = 1) cerrar el programa, 2) su desinstalador oficial (el de «Aplicaciones instaladas» de
Windows), 3) borrar lo que deja detrás: su carpeta de programa, su configuración y caché en AppData/ProgramData y su
actualizador. Solo esas carpetas, escritas aquí una por una: nunca una carpeta compartida entera (Adobe, Skylum, DxO),
nunca fotos, catálogos ni Documentos. La licencia de DxO NO se borra (cada activación cuenta: se libera desde la cuenta
de DxO). Los preajustes «CINEMA» se van con el programa: RawFlow los vuelve a poner al reinstalarlo.
"""
from __future__ import annotations
from rawflow import RAIZ

import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from rawflow import core

WIN = sys.platform == "win32"


@dataclass(frozen=True)
class Prog:
    key: str                 # corto, para ajustes y pruebas
    name: str                # como se ve en la pestaña
    what: str                # qué hace en RawFlow (una línea)
    reg: str                 # expresión del nombre en «Aplicaciones instaladas» (DisplayName)
    url: str                 # página oficial de descarga
    procs: Tuple[str, ...]   # sus procesos (para cerrarlo antes de desinstalar)
    leftovers: Tuple[str, ...] = field(default_factory=tuple)   # restos: %VARIABLE%\carpeta o archivo (con * )
    note: str = ""           # aviso propio al desinstalar
    keys: Tuple[str, ...] = field(default_factory=tuple)        # sus claves del registro (HKCU\… / HKLM\…, con *)
    run: Tuple[str, ...] = field(default_factory=tuple)         # sus valores de arranque automático (…\Run)
    parents: Tuple[str, ...] = field(default_factory=tuple)     # del fabricante: se quitan SOLO si quedan vacías


_SM_USER = r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"           # menú Inicio (este usuario)
_SM_ALL = r"%ProgramData%\Microsoft\Windows\Start Menu\Programs"        # menú Inicio (todos)

# (21-dic-2026, «que al desinstalar no exista nada de ese programa ni en archivos ocultos ni registros») Cada resto
# escrito uno por uno, visto en el equipo del evento: carpetas, accesos directos (también los de arranque), sus
# temporales, sus claves y protocolos del registro y su arranque automático. Nunca por parecido de nombre («IMAGEN»
# coincide con carpetas tuyas del Escritorio) ni nada del fabricante entero que usen otros programas.
PROGRAMS: Tuple[Prog, ...] = (
    Prog("dxo", "DxO PureRAW", "Paso 2 · revela los RAW y quita el ruido", r"^DxO PureRAW",
         "https://www.dxo.com/dxo-pureraw/download/", ("PureRawv6.exe", "DxO.PureRAW.exe", "PureRAW.exe"),
         (r"%ProgramW6432%\DxO\DxO PureRAW*", r"%LOCALAPPDATA%\DxO_Labs\DxO PureRAW*",
          r"%ProgramData%\DxO Labs\DxO PureRAW*", r"%LOCALAPPDATA%\DxO PureRAW* Plugin",
          _SM_ALL + r"\DxO PureRAW*.lnk", _SM_ALL + r"\Startup\DxO PureRAW*.lnk", _SM_USER + r"\DxO PureRAW*.lnk",
          r"%TEMP%\dxo-*-PureRAWv*", r"%TEMP%\qtsingleapp-DxOPur-*", r"%LOCALAPPDATA%\PureRAWv*"),
         "La licencia de DxO se queda (cada activación cuenta): libérala desde tu cuenta de DxO si cambias de equipo.",
         keys=(r"HKCU\Software\DxO\DxO PureRAW*", r"HKLM\SOFTWARE\DxO\DxO PureRAW*"),
         parents=(r"%ProgramW6432%\DxO", r"%LOCALAPPDATA%\DxO_Labs", r"%ProgramData%\DxO Labs",
                  r"HKCU\Software\DxO", r"HKLM\SOFTWARE\DxO")),
    Prog("imagen", "Imagen AI", "Paso 4 · edita las fotos con tu perfil", r"^ImagenAI",
         "https://imagen-ai.com/download/", ("ImagenAI.exe",),
         (r"%LOCALAPPDATA%\Programs\ImagenAI", r"%APPDATA%\imagenai", r"%LOCALAPPDATA%\imagenai",
          r"%LOCALAPPDATA%\imagenai-updater", _SM_USER + r"\ImagenAI.lnk", r"%TEMP%\imagen-engine-*",
          r"%USERPROFILE%\imagenai"),
         "Al volver a instalarla tendrás que iniciar sesión otra vez.",
         keys=(r"HKCU\Software\Classes\imagen-app",)),
    Prog("bridge", "Adobe Bridge", "Paso 4 · exporta las fotos editadas", r"^Adobe Bridge",
         "https://www.adobe.com/products/bridge.html", ("Adobe Bridge.exe", "Bridge.exe"),
         (r"%ProgramW6432%\Adobe\Adobe Bridge*", r"%APPDATA%\Adobe\Bridge", r"%APPDATA%\Adobe\Bridge 2*",
          _SM_ALL + r"\Adobe Bridge*.lnk", r"%TEMP%\Adobe\Bridge",
          r"%CommonProgramW6432%\Adobe\Bridge * Extensions", r"%CommonProgramW6432%\Adobe\Startup Scripts CC\Adobe Bridge*",
          r"%CommonProgramFiles(x86)%\Adobe\Installers\uninstallXml\KBRG_*.pimx",
          r"%CommonProgramFiles(x86)%\Adobe\PCF\{KBRG-*}*.xml"),
         "Se desinstala con Creative Cloud; Creative Cloud y las demás apps de Adobe se quedan.",
         keys=(r"HKCU\Software\Adobe\Bridge*", r"HKLM\SOFTWARE\Adobe\Adobe Bridge"), run=("AdobeBridge",)),
    Prog("arams", "Retouch4me Arams", "Paso 5 · retoca pieles y rostros", r"^Retouch4me Arams",
         "https://retouch4me.com/", ("Retouch4me Arams.exe",),
         (r"%ProgramW6432%\Retouch4me Arams", r"%APPDATA%\retouch4me-arams",
          r"%LOCALAPPDATA%\retouch4me-arams-updater", _SM_ALL + r"\Retouch4me Arams.lnk",
          r"%TEMP%\Retouch4meContentCache", r"%APPDATA%\Adobe\Lightroom\Modules\R4MArams.lrplugin"),
         "Sus módulos (Heal, Dodge Burn…) y sus ajustes se quedan: se quitan aparte en Aplicaciones instaladas.",
         keys=(r"HKCU\Software\Classes\arams",)),
    Prog("luminar", "Luminar Neo", "Paso 6 · aplica el preajuste final", r"^Luminar Neo",
         "https://skylum.com/luminar", ("Luminar Neo.exe",),
         (r"%ProgramW6432%\Skylum\Luminar Neo", r"%APPDATA%\Luminar Neo", r"%ProgramData%\Luminar Neo",
          _SM_USER + r"\Startup\Luminar.lnk", _SM_USER + r"\Luminar Neo.lnk", _SM_ALL + r"\Luminar Neo.lnk",
          r"%ProgramData%\Microsoft\Windows\Start Menu\Luminar.lnk"),
         "Tus catálogos y fotos de Luminar (en Imágenes/Documentos) no se tocan.",
         keys=(r"HKLM\SOFTWARE\Skylum\Luminar Neo", r"HKCU\Software\Classes\luminarneo"),
         parents=(r"%ProgramW6432%\Skylum", r"HKLM\SOFTWARE\Skylum")),
    Prog("cineslide", "CineSlide", "Paso 7 · arma la presentación de fotos", r"^CineSlide",
         "", ("CineSlide.exe",),
         (r"%ProgramFiles(x86)%\CineSlide", _SM_ALL + r"\CineSlide.lnk", _SM_ALL + r"\Desinstalar CineSlide.lnk")),
    Prog("jpegmini", "JPEGmini Pro", "Paso 8 · aligera las fotos finales", r"^JPEGmini",
         "https://www.jpegmini.com/download", ("JPEGmini Pro.exe", "JPEGmini Pro 5.exe"),
         (r"%LOCALAPPDATA%\Programs\jpegmini-pro-5", r"%APPDATA%\JPEGmini Pro 5",
          r"%LOCALAPPDATA%\jpegmini-pro-5-updater", _SM_USER + r"\JPEGmini Pro 5.lnk",
          r"%LOCALAPPDATA%\Packages\jpegmini.pro5.engine"),
         "Al volver a instalarlo tendrás que activar tu licencia otra vez.",
         keys=(r"HKCU\Software\Classes\jpegmini",)),
)
BY_KEY = {p.key: p for p in PROGRAMS}


# ------------------------------------------------------------------ «Aplicaciones instaladas» (registro de Windows)
_UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"


def _entries() -> List[dict]:
    """Todas las entradas de «Aplicaciones instaladas» (64 y 32 bits, todo el equipo y este usuario)."""
    if not WIN or os.environ.get("RAWFLOW_SIN_APPS") == "1":
        return list(_FAKE_ENTRIES)
    import winreg
    out = []
    for hive, sub, wow in ((winreg.HKEY_LOCAL_MACHINE, _UNINSTALL, winreg.KEY_WOW64_64KEY),
                           (winreg.HKEY_LOCAL_MACHINE, _UNINSTALL, winreg.KEY_WOW64_32KEY),
                           (winreg.HKEY_CURRENT_USER, _UNINSTALL, 0)):
        try:
            root = winreg.OpenKey(hive, sub, 0, winreg.KEY_READ | wow)
        except OSError:
            continue
        with root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                try:
                    name = winreg.EnumKey(root, i)
                    with winreg.OpenKey(root, name) as k:
                        d = {"machine": hive == winreg.HKEY_LOCAL_MACHINE, "id": name}
                        for v in ("DisplayName", "DisplayVersion", "InstallLocation", "UninstallString",
                                  "QuietUninstallString", "DisplayIcon"):
                            try:
                                d[v] = str(winreg.QueryValueEx(k, v)[0] or "")
                            except OSError:
                                d[v] = ""
                    if d["DisplayName"]:
                        out.append(d)
                except OSError:
                    continue
    return out


_FAKE_ENTRIES: List[dict] = []     # pruebas: lo que «está instalado» (nunca el registro de verdad)


def entry(p: Prog, entries: Optional[List[dict]] = None) -> Optional[dict]:
    rx = re.compile(p.reg, re.I)
    for e in (entries if entries is not None else _entries()):
        if rx.search(e.get("DisplayName", "")):
            return e
    return None


def _exe_of(p: Prog, e: Optional[dict]) -> str:
    """El .exe del programa (para su icono y su versión)."""
    try:
        from rawflow import programas, luminar_win
        hit = {"dxo": programas.dxo, "imagen": programas.imagen, "bridge": programas.bridge,
               "arams": programas.arams, "luminar": luminar_win.app_path}.get(p.key)
        if hit is not None:
            v = hit()
            if v and str(v).lower().endswith(".exe") and Path(str(v)).exists():
                return str(v)
    except Exception:  # noqa: BLE001
        pass
    if e:
        icon = (e.get("DisplayIcon") or "").split(",")[0].strip('"')
        if icon.lower().endswith(".exe") and "unins" not in icon.lower() and Path(icon).exists():
            return icon
        loc = (e.get("InstallLocation") or "").strip('"')
        for name in p.procs:
            if loc and (Path(loc) / name).exists():
                return str(Path(loc) / name)
    return ""


@dataclass
class Status:
    prog: Prog
    installed: bool
    version: str = ""
    exe: str = ""
    icon: str = ""           # archivo del que sale su icono (.exe o .ico)
    entry: Optional[dict] = None
    rest: int = 0            # no instalado, pero quedan restos suyos (carpetas, registro…): «Limpiar restos»


def status_all() -> List[Status]:
    entries = _entries()
    out = []
    for p in PROGRAMS:
        e = entry(p, entries)
        exe = _exe_of(p, e)
        ver = ""
        if exe:
            try:
                from rawflow.actualizaciones import file_version
                ver = file_version(exe)
            except Exception:  # noqa: BLE001
                ver = ""
        ver = ver or (e or {}).get("DisplayVersion", "")
        icon = exe or ((e or {}).get("DisplayIcon", "").split(",")[0].strip('"'))
        st = Status(p, bool(e or exe), ver, exe, icon, e)
        if not st.installed:
            try:
                st.rest = plan(p).count()
            except Exception:  # noqa: BLE001
                st.rest = 0
        out.append(st)
    return out


# ------------------------------------------------------------------ actualizaciones (sin salir a internet)
_UPD_NAME = {"dxo": "DxO PureRAW", "imagen": "Imagen AI", "bridge": "Adobe Bridge", "arams": "Retouch4me Arams",
             "luminar": "Luminar Neo"}


def check_update(st: Status) -> Tuple[str, str]:
    """(«ok» | «nueva» | «no», texto): si el programa ya bajó o anunció una versión nueva. Mira lo mismo que el aviso
    al arrancar (actualizaciones.py): su actualizador y su registro, sin internet. Si no lo sabe, dice dónde mirar."""
    p = st.prog
    if not st.installed:
        return "no", f"{p.name} no está instalado."
    try:
        from rawflow import actualizaciones as up
        name = _UPD_NAME.get(p.key, p.name)
        for n, cur, new in up.pending({name: st.version} if st.version else {}):
            if n == name:
                return "nueva", (f"{p.name}: hay una versión nueva esperando ({cur} → {new}). Ábrelo e instálala "
                                 "antes del próximo evento.")
    except Exception:  # noqa: BLE001
        pass
    if p.key in ("imagen", "arams"):
        return "ok", f"{p.name} está al día ({st.version or 'versión instalada'})."
    return "ok", (f"{p.name} {st.version}: no tiene una actualización ya descargada. Para ver si hay una más nueva, "
                  "ábrelo (o su página) y búscala ahí.")


# ------------------------------------------------------------------ desinstalar desde la raíz
def _testing() -> bool:
    return os.environ.get("RAWFLOW_SIN_APPS") == "1"


_ENV_FALLBACK = {"ProgramW6432": "ProgramFiles", "CommonProgramW6432": "CommonProgramFiles"}


def _env_sub(pattern: str) -> Optional[str]:
    """%VARIABLE% → su valor; None si falta alguna (nunca se queda en la raíz)."""
    bad = []

    def var(m):
        v = os.environ.get(m.group(1)) or os.environ.get(_ENV_FALLBACK.get(m.group(1), "\0"), "")
        if not v:
            bad.append(m.group(1))
        return v
    s = re.sub(r"%([^%]+)%", var, pattern)
    return None if bad else s


def _expand(pattern: str) -> List[Path]:
    """%VARIABLE%\\carpeta o archivo (con *) → lo que existe (carpetas y archivos, también ocultos)."""
    s = _env_sub(pattern)
    if not s:
        return []
    import glob
    return [Path(x) for x in sorted(glob.glob(s, include_hidden=True)) if os.path.lexists(x)]


_ROOT_ENV = ("APPDATA", "LOCALAPPDATA", "ProgramData", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "TEMP",
             "USERPROFILE", "PUBLIC", "CommonProgramFiles", "CommonProgramFiles(x86)", "CommonProgramW6432",
             "SystemRoot")
_ROOTS_CACHE: Dict[tuple, Tuple[set, set]] = {}


def _roots() -> Tuple[set, set]:
    """(bases bajo las que se puede borrar, sitios que nunca se borran). (21-dic-2026) Guardado mientras no cambien
    las variables de entorno: se pedía para cada ruta (≈15 rutas resueltas cada vez: 88 ms por programa)."""
    k = tuple(os.environ.get(v) for v in _ROOT_ENV)
    if k not in _ROOTS_CACHE:
        _ROOTS_CACHE.clear()
        _ROOTS_CACHE[k] = _roots_now()
    return _ROOTS_CACHE[k]


def _roots_now() -> Tuple[set, set]:
    roots = {os.environ.get(k, "") for k in ("APPDATA", "LOCALAPPDATA", "ProgramData", "ProgramFiles",
                                             "ProgramFiles(x86)", "ProgramW6432", "TEMP", "USERPROFILE", "PUBLIC",
                                             "CommonProgramFiles", "CommonProgramFiles(x86)", "CommonProgramW6432")}
    if os.environ.get("LOCALAPPDATA"):
        roots.add(os.path.join(os.environ["LOCALAPPDATA"], "Programs"))
        roots.add(os.path.join(os.environ["LOCALAPPDATA"], "Packages"))
    roots = {str(Path(x).resolve()).lower() for x in roots if x}
    never = {str(Path(os.environ[k]).resolve()).lower() for k in ("SystemRoot", "PUBLIC") if os.environ.get(k)}
    if os.environ.get("PUBLIC"):                                 # (de Público solo su Escritorio, nunca entero)
        never |= {str((Path(os.environ["PUBLIC"]) / x).resolve()).lower() for x in (
            "Desktop", "Documents", "Pictures", "Videos", "Music", "Downloads")}
    home = os.environ.get("USERPROFILE")
    if home:                                                     # las carpetas tuyas del perfil, nunca enteras
        never |= {str((Path(home) / x).resolve()).lower() for x in (
            "AppData", "AppData/Local", "AppData/Roaming", "AppData/LocalLow", "Desktop", "Documents", "Pictures",
            "Videos", "Music", "Downloads", "OneDrive", "Favorites", "Links", "Saved Games", "Contacts", "Searches")}
    for base in ("APPDATA", "ProgramData"):                     # los menús Inicio y su carpeta de arranque, enteros
        if os.environ.get(base):
            sm = Path(os.environ[base]) / "Microsoft" / "Windows" / "Start Menu"
            never |= {str(x.resolve()).lower() for x in (sm, sm / "Programs", sm / "Programs" / "Startup")}
    return roots, never


def _under(path: Path) -> Tuple[bool, str]:
    """(está por debajo de una base permitida y no es una de ellas ni algo prohibido, su ruta en minúsculas)."""
    try:
        r = path.resolve()
    except OSError:
        return False, ""
    low = str(r).lower()
    sysroot = os.environ.get("SystemRoot")
    if sysroot and str(r.parent).lower() == str((Path(sysroot) / "Prefetch").resolve()).lower():
        return r.suffix.lower() == ".pf", low                   # de Windows, solo su rastro en Prefetch (*.pf)
    if sysroot and str(r.parent).lower() == str((Path(sysroot) / "Installer").resolve()).lower():
        return bool(re.fullmatch(r"\{[0-9a-f-]{36}\}", r.name, re.I)), low   # y la caché de SU MSI ({GUID})
    roots, never = _roots()
    if len(r.parts) < 3 or low in roots or low in never:
        return False, low
    return any(low.startswith(x + os.sep) for x in roots), low


def _safe(path: Path) -> bool:
    """Nunca: una unidad, el perfil o sus carpetas (Escritorio, Documentos, Imágenes…), AppData/ProgramData/Archivos
    de programa/Temp enteros, los menús Inicio, ni la carpeta de un fabricante entera (Adobe, Skylum, DxO…: esas solo
    si quedan vacías, ver `parents`)."""
    ok, low = _under(path)
    if not ok:
        return False
    roots, _ = _roots()
    vendors = {"adobe", "skylum", "dxo", "dxo labs", "dxo_labs", "common files", "microsoft", "nvidia corporation"}
    return not (path.name.lower() in vendors and str(path.resolve().parent).lower() in roots)


def _auto_files(p: Prog) -> List[str]:
    """Rastros que Windows y la tarjeta gráfica dejan con el nombre de su .exe: registro de NVIDIA, volcados de
    fallos, informes de errores y Prefetch."""
    out = []
    for exe in p.procs:
        if exe.lower() in _GENERIC_EXES:               # (21-dic-2026, revisión) nombre que puede ser de otro programa
            continue
        out += [rf"%ProgramData%\NVIDIA Corporation\NVIDIA App\UXD\Log.{exe}.log",
                rf"%LOCALAPPDATA%\CrashDumps\{exe}.*.dmp",
                rf"%SystemRoot%\Prefetch\{exe.upper()}-*.pf"]
        for base in ("%LOCALAPPDATA%", "%ProgramData%"):
            for q in ("ReportArchive", "ReportQueue"):
                out.append(rf"{base}\Microsoft\Windows\WER\{q}\*_{exe}_*")
    return out


def leftovers(p: Prog) -> List[Path]:
    """Carpetas y archivos del programa que existen (también ocultos): lo que se borra."""
    seen, out = set(), []
    for pat in tuple(p.leftovers) + tuple(_auto_files(p)):
        for d in _expand(pat):
            k = str(d).lower()
            if k not in seen and _safe(d):
                seen.add(k)
                out.append(d)
    if _testing():                                   # (pruebas: solo dentro de la carpeta temporal, nunca lo de verdad)
        import tempfile
        tmp = str(Path(tempfile.gettempdir()).resolve()).lower() + os.sep
        out = [d for d in out if str(d.resolve()).lower().startswith(tmp)]
    return out


def _path_pats(p: Prog) -> List[str]:
    """Las carpetas del programa (con su *), en minúsculas: con ellas se reconocen sus rastros en Windows."""
    out = []
    for pat in p.leftovers:
        if pat.lower().endswith((".lnk", ".log", ".pf", ".dmp", ".pimx", ".xml")):
            continue
        s = _env_sub(pat)
        if s and len(Path(s.replace("*", "x")).parts) >= 3:
            out.append(s.lower().rstrip("\\"))
    return out


def _is_ours(path_text: str, pats: List[str]) -> bool:
    """¿`path_text` (una ruta, o una ruta + «.FriendlyAppName») está dentro de una carpeta del programa?"""
    import fnmatch
    t = path_text.lower().strip('"')
    return any(fnmatch.fnmatchcase(t, pt) or fnmatch.fnmatchcase(t, pt + "\\*") for pt in pats)


# ---- registro (en las pruebas, uno simulado: nunca se toca el de verdad)
_FAKE_REG: Dict[str, set] = {}       # pruebas: {«HKCU\\Software\\…» (como se escribió): {nombres de sus valores}}
_FAKE_FW: List[str] = []             # pruebas: programas con regla en el firewall
_RUN = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"
_CV = r"SOFTWARE\Microsoft\Windows\CurrentVersion"
# donde Windows apunta rastros de cada programa (nombre del valor = ruta del programa)
_TRACE_KEYS = (r"HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache",
               r"HKCU\Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Compatibility Assistant\Store",
               r"HKCU\Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers",
               r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers",
               r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Installer\Folders",
               r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\FeatureUsage\AppSwitched",
               r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\FeatureUsage\ShowJumpView",
               r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\FeatureUsage\AppBadgeUpdated",
               r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\FeatureUsage\AppLaunch")
_STARTUP_KEYS = tuple(f"{h}\\{_CV}\\Explorer\\StartupApproved\\{k}" for h in ("HKCU", "HKLM")
                      for k in ("Run", "Run32", "StartupFolder"))
_GENERIC_EXES = {"bridge.exe", "pureraw.exe"}        # nombres que podría tener otro programa: sin App Paths por nombre


def _reg_split(path: str) -> Tuple[str, str]:
    hive, _, sub = path.partition("\\")
    return hive.upper(), sub


def _fake_find(path: str) -> Optional[str]:
    low = path.lower()
    return next((k for k in _FAKE_REG if k.lower() == low), None)


def _reg_open(path: str):
    import winreg
    hive, sub = _reg_split(path)
    root = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}[hive]
    return winreg.OpenKey(root, sub, 0, winreg.KEY_READ | (winreg.KEY_WOW64_64KEY if hive == "HKLM" else 0))


def reg_exists(path: str) -> bool:
    if _testing() or not WIN:
        return _fake_find(path) is not None
    try:
        _reg_open(path).Close()
        return True
    except OSError:
        return False


def _reg_children(path: str) -> List[str]:
    if _testing() or not WIN:
        pre = path.lower() + "\\"
        return sorted({k[len(pre):].split("\\")[0] for k in _FAKE_REG if k.lower().startswith(pre)})
    import winreg
    try:
        with _reg_open(path) as k:
            return [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
    except OSError:
        return []


def _reg_values(path: str) -> List[str]:
    if _testing() or not WIN:
        return sorted(_fake_vals(path))
    import winreg
    try:
        with _reg_open(path) as k:
            return [winreg.EnumValue(k, i)[0] for i in range(winreg.QueryInfoKey(k)[1])]
    except OSError:
        return []


def _reg_expand(pattern: str) -> List[str]:
    """«HKCU\\Software\\Adobe\\Bridge*» → las claves que existen (el * solo en el último nombre)."""
    import fnmatch
    parent, _, last = pattern.rpartition("\\")
    if "*" not in last:
        return [pattern] if reg_exists(pattern) else []
    return [f"{parent}\\{c}" for c in _reg_children(parent) if fnmatch.fnmatch(c.lower(), last.lower())]


def _safe_key(path: str) -> bool:
    """Solo claves del propio programa: HKCU/HKLM\\Software\\<fabricante>\\<algo> o un protocolo suyo en Classes. Nunca
    Microsoft, Windows, Policies, Classes entero ni la clave de un fabricante entera."""
    parts = path.split("\\")
    if len(parts) < 4 or parts[0].upper() not in ("HKCU", "HKLM") or parts[1].lower() != "software":
        return False
    if parts[2].lower() in ("microsoft", "policies", "wow6432node", "windows", "clients", "registeredapplications"):
        return False
    if parts[2].lower() == "classes" and (len(parts) != 4 or parts[3].startswith((".", "*")) or
                                          parts[3].lower() in ("clsid", "interface", "typelib", "appid",
                                                               "applications", "local settings")):
        return False
    return True


def _auto_keys(p: Prog) -> List[str]:
    """Claves que Windows crea con el nombre de su .exe: «Abrir con» (Classes\\Applications) y App Paths."""
    out = []
    for exe in p.procs:
        if exe.lower() in _GENERIC_EXES:
            continue
        for k in (rf"HKCU\Software\Classes\Applications\{exe}", rf"HKLM\SOFTWARE\Classes\Applications\{exe}",
                  rf"HKCU\{_CV}\App Paths\{exe}", rf"HKLM\{_CV}\App Paths\{exe}"):
            if reg_exists(k):
                out.append(k)
    return out


def _reg_delete(path: str) -> bool:
    """Borra la clave y todo lo de dentro (este usuario; las del equipo van con permiso, ver _admin_cmd)."""
    if _testing() or not WIN:
        low = path.lower()
        for k in [k for k in _FAKE_REG if k.lower() == low or k.lower().startswith(low + "\\")]:
            del _FAKE_REG[k]
        return True
    import ctypes
    import winreg
    hive, sub = _reg_split(path)
    root = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}[hive]
    ctypes.windll.advapi32.RegDeleteTreeW(ctypes.c_void_p(int(root)), sub)
    try:
        winreg.DeleteKeyEx(root, sub, winreg.KEY_WOW64_64KEY if hive == "HKLM" else 0, 0)
    except OSError:
        pass
    return not reg_exists(path)


def _trace_values(p: Prog, files: List[Path]) -> List[Tuple[str, str]]:
    """[(clave, valor)] con rastros del programa: su arranque automático, sus permisos de arranque (StartupApproved),
    y lo que Windows apunta con la ruta de su .exe o de sus carpetas (MuiCache, compatibilidad, carpetas de su MSI,
    uso de apps). Solo valores cuyo NOMBRE es una ruta dentro de sus carpetas, o su nombre exacto."""
    import fnmatch
    out = []
    for hive in ("HKCU", "HKLM"):                                # arranque automático (…\Run)
        key = f"{hive}\\{_RUN}"
        have = {v.lower(): v for v in _reg_values(key)}
        out += [(key, have[n.lower()]) for n in p.run if n.lower() in have]
    lnks = [Path(x).name.lower() for x in p.leftovers if x.lower().endswith(".lnk")]
    names = {n.lower() for n in p.run}
    for key in _STARTUP_KEYS:                                    # permisos de arranque de esas mismas entradas
        for v in _reg_values(key):
            if v.lower() in names or any(fnmatch.fnmatchcase(v.lower(), ln) for ln in lnks):
                out.append((key, v))
    pats = _path_pats(p)
    for key in _TRACE_KEYS:
        out += [(key, v) for v in _reg_values(key) if _is_ours(v, pats)]
    return out


def _value_delete(key: str, name: str) -> bool:
    if _testing() or not WIN:
        f = _fake_find(key)
        if f:
            v = _FAKE_REG[f]
            if isinstance(v, dict):
                v.pop(name, None)
            else:
                v.discard(name)
        return True
    import winreg
    hive, sub = _reg_split(key)
    root = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}[hive]
    try:
        with winreg.OpenKey(root, sub, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, name)
    except OSError:
        pass
    return name not in _reg_values(key)


def _firewall(p: Prog) -> List[str]:
    """Programas del firewall de Windows (sus .exe) que están dentro de las carpetas del programa."""
    pats = _path_pats(p)
    if _testing() or not WIN:
        return [x for x in _FAKE_FW if _is_ours(x, pats)]
    import winreg
    apps = set()
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules",
                            0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                m = re.search(r"\|App=([^|]+)\|", str(winreg.EnumValue(k, i)[1]))
                if m and _is_ours(m.group(1), pats):
                    apps.add(m.group(1))
    except OSError:
        pass
    return sorted(apps)


# ---- lo que se borra
@dataclass
class Plan:
    files: List[Path]                    # carpetas y archivos (también ocultos, accesos directos y rastros de Windows)
    keys: List[str]                      # claves del registro
    values: List[Tuple[str, str]]        # (clave, valor): arranque automático y rastros de Windows
    firewall: List[str]                  # sus reglas del firewall (por programa)
    parents: List[str]                   # del fabricante, que quedarán vacías (carpetas o claves)
    services: List[str] = field(default_factory=list)   # sus servicios de Windows (búsqueda a fondo)

    def lines(self) -> List[str]:
        out = [f"• {d}" for d in self.files]
        out += [f"• Registro: {k}" for k in self.keys]
        by_key: Dict[str, List[str]] = {}
        for k, v in self.values:
            by_key.setdefault(k, []).append(v)
        for k, vs in by_key.items():
            parts = k.split("\\")
            where = "\\".join(parts[-2:]) if parts[-2] in ("StartupApproved", "Installer", "AppCompatFlags",
                                                             "FeatureUsage") else parts[-1]
            if len(vs) > 3:                                      # (p. ej. las 55 rutas de su MSI): una línea
                out.append(f"• Registro: {where} › {len(vs)} entradas de este programa")
            else:
                out += [f"• Registro: {where} › {v}" for v in vs]
        out += [f"• Firewall: {x}" for x in self.firewall]
        out += [f"• Servicio de Windows: {x}" for x in self.services]
        out += [f"• {x}  (vacía)" for x in self.parents]
        return out

    def count(self) -> int:
        return (len(self.files) + len(self.keys) + len(self.values) + len(self.firewall) + len(self.parents)
                + len(self.services))

    def summary(self) -> str:
        """«10 carpetas y archivos · 2 claves y 58 entradas del registro · 1 regla del firewall · 5 carpetas vacías»."""
        def n(x, one, many):
            return f"{x} {one if x == 1 else many}"
        parts = []
        if self.files:
            parts.append(n(len(self.files), "carpeta o archivo", "carpetas y archivos"))
        reg = len(self.keys) + len(self.values)
        if reg:
            parts.append(n(reg, "entrada del registro", "entradas del registro"))
        if self.firewall:
            parts.append(n(len(self.firewall), "regla del firewall", "reglas del firewall"))
        if self.services:
            parts.append(n(len(self.services), "servicio de Windows", "servicios de Windows"))
        if self.parents:
            parts.append(n(len(self.parents), "carpeta vacía del fabricante", "carpetas vacías del fabricante"))
        return " · ".join(parts)


def _will_be_empty_dir(d: Path, going: List[Path]) -> bool:
    try:
        kids = list(d.iterdir())
    except OSError:
        return False
    gone = {str(x.resolve()).lower() for x in going}
    return all(str(k.resolve()).lower() in gone for k in kids)


def _will_be_empty_key(k: str, going: List[str]) -> bool:
    if _reg_values(k):
        return False
    gone = {x.lower() for x in going}
    return all(f"{k}\\{c}".lower() in gone for c in _reg_children(k))


def plan(p: Prog) -> Plan:
    """Todo lo del programa que hay ahora en el equipo (lo que se borra al desinstalarlo desde la raíz)."""
    files = leftovers(p)
    keys = [k for pat in p.keys for k in _reg_expand(pat) if _safe_key(k)] + _auto_keys(p)
    values = _trace_values(p, files)
    fw = _firewall(p)
    parents = []
    for par in p.parents:
        if par.upper().startswith(("HKCU\\", "HKLM\\")):
            if reg_exists(par) and _will_be_empty_key(par, keys):
                parents.append(par)
        else:
            for d in _expand(par):
                if d.is_dir() and _under(d)[0] and _will_be_empty_dir(d, files):
                    parents.append(str(d))
    return Plan(files, keys, values, fw, parents)


def _rm(path: Path) -> bool:
    """Borra carpeta o archivo, también ocultos y de solo lectura."""
    import stat

    def force(func, p, *_):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass
    try:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, onexc=force)
        else:
            force(os.unlink, str(path))
    except OSError:
        pass
    return not os.path.lexists(path)


def _close(p: Prog, log) -> None:
    if _testing():                                   # (pruebas: nunca se cierra un programa de verdad)
        return
    try:
        import psutil
    except ImportError:
        return
    low = {x.lower() for x in p.procs}
    pats = _path_pats(p)
    procs = []
    for q in psutil.process_iter(["name", "exe"]):
        n_ = (q.info.get("name") or "").lower()
        if n_ not in low:
            continue
        exe = q.info.get("exe") or ""
        # (21-dic-2026, revisión) «Bridge.exe» o «PureRAW.exe» pueden ser de otro programa: esos, solo si su .exe
        # está en las carpetas de este; los demás, también si no deja mirar su ruta
        if exe and not _is_ours(exe, pats) and n_ in _GENERIC_EXES:
            continue
        if not exe and n_ in _GENERIC_EXES:
            continue
        procs.append(q)
    for q in procs:
        try:
            q.terminate()
        except psutil.Error:
            pass
    _, alive = psutil.wait_procs(procs, timeout=8)
    for q in alive:
        try:
            q.kill()
        except psutil.Error:
            pass
    if procs:
        log(f"{p.name}: cerrado para desinstalarlo.")


def _uninstall_cmd(e: dict) -> str:
    cmd = (e.get("QuietUninstallString") or e.get("UninstallString") or "").strip()
    if re.match(r"(?i)msiexec(\.exe)?\s", cmd):                  # MSI: /X (quitar, nunca /I) y con su barra
        m = re.search(r"\{[0-9A-F-]+\}", cmd, re.I)
        cmd = f"MsiExec.exe /X{m.group(0)} /qb /norestart" if m else cmd
    return cmd


def _run_elevated(cmd: str, wait_s: int = 1800, show: bool = False) -> int:
    """Ejecuta `cmd` con permiso de administrador (Windows pide confirmación) y espera a que termine."""
    import ctypes
    from ctypes import wintypes
    exe, args = _split(cmd)

    class SEI(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]
    sei = SEI()
    sei.cbSize = ctypes.sizeof(SEI)
    sei.fMask = 0x00000040                                       # SEE_MASK_NOCLOSEPROCESS
    sei.lpVerb, sei.lpFile, sei.lpParameters, sei.nShow = "runas", exe, args, (1 if show else 0)
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)) or not sei.hProcess:
        return -1                                                # «No» en la pregunta de Windows, o no arrancó
    k32 = ctypes.windll.kernel32
    k32.WaitForSingleObject(sei.hProcess, wait_s * 1000)
    code = wintypes.DWORD()
    k32.GetExitCodeProcess(sei.hProcess, ctypes.byref(code))
    k32.CloseHandle(sei.hProcess)
    return int(code.value)


def _split(cmd: str) -> Tuple[str, str]:
    cmd = cmd.strip()
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        return cmd[1:end], cmd[end + 1:].strip()
    m = re.match(r"(?i)(.+?\.exe)\s*(.*)$", cmd)
    return (m.group(1), m.group(2)) if m else (cmd, "")


_UNINSTALLER_RX = re.compile(r"(?i)^(un_.*|au_|.*unins.*|.*uninstall.*|msiexec|hdbox.*|setup)\.exe$")


def _uninstaller_running(since: float) -> bool:
    """(21-dic-2026, revisión) ¿Sigue trabajando un desinstalador lanzado desde `since` (o uno de sus hijos)?"""
    if _testing():
        return False
    try:
        import psutil
        for q in psutil.process_iter(["name", "create_time"]):
            if (q.info.get("create_time") or 0) >= since and _UNINSTALLER_RX.match(q.info.get("name") or ""):
                return True
    except Exception:  # noqa: BLE001
        return False
    return False


def _still_there(p: Prog) -> bool:
    return entry(p) is not None


_HIVE_LONG = {"HKCU": "HKEY_CURRENT_USER", "HKLM": "HKEY_LOCAL_MACHINE"}


def _reg_file(ops: List[Tuple[str, str, str]]) -> str:
    """Texto .reg que borra las claves y valores de `ops` (se importa con permiso, en una sola pregunta)."""
    def long(k):
        h, sub = _reg_split(k)
        return f"{_HIVE_LONG[h]}\\{sub}"

    def esc(v):
        return v.replace("\\", "\\\\").replace('"', '\\"')
    lines = ["Windows Registry Editor Version 5.00", ""]
    for kind, a, _ in ops:
        if kind == "key":
            lines += [f"[-{long(a)}]", ""]
    by_key: Dict[str, List[str]] = {}
    for kind, a, b in ops:
        if kind == "value":
            by_key.setdefault(a, []).append(b)
    for k, names in by_key.items():
        lines.append(f"[{long(k)}]")
        lines += [f'"{esc(n)}"=-' for n in names]
        lines.append("")
    return "\r\n".join(lines) + "\r\n"


# ---- búsqueda a fondo (como un desinstalador profesional: después de su desinstalador oficial, todo el registro)
# (21-dic-2026, «que no exista nada al desinstalar, como una máquina nueva sin ese programa: investiga a fondo»)
# Recorrido de prueba en el equipo del evento: 793.389 claves en 53 s. Lo que quedaba fuera de la lista fija:
# asociaciones de archivos (Skylum.LuminarNeo, Adobe.adobebridge, Bridge.Collection, Beamr.JPEGminiPro5.Photo…), la
# opción «Bridge 16» del clic derecho en carpetas, componentes COM (CLSID), los «AutoPlay» de Bridge, el registro de su
# MSI (Products, Features, UpgradeCodes y 1.319 componentes de DxO), claves Software\<id> con su InstallLocation, la
# preferencia de tarjeta gráfica (DirectX) y su ficha en la caché del menú Inicio. Se reconocen SOLO por las carpetas
# exactas del programa o por su código de instalación (GUID); una clave se borra entera solo si es suya: todo lo que
# apunta a un programa dentro de ella apunta al suyo (o a Windows).
_SHARED_CLASSES = {"*", "directory", "folder", "drive", "allfilesystemobjects", "desktopbackground", "lnkfile",
                   "systemfileassociations", "unknown"}
_SKIP_CLASSES = {"installer", "local settings", "interface", "typelib", "appid", "wow6432node", "mime"}
_GUID_RX = re.compile(r"\{[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\}", re.I)
_UUID_RX = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_PATH_RX = re.compile(r"[a-z]:\\[^\"|*?<>\r\n,]+", re.I)
_ENV_PATH_RX = re.compile(r"%[a-z0-9_()]+%\\[^\"|*?<>\r\n,]+", re.I)
DEEP_ROOTS = ("HKCU\\Software", "HKLM\\SOFTWARE", "HKLM\\SYSTEM\\CurrentControlSet\\Services")


def _fake_vals(key: str) -> Dict[str, str]:
    f = _fake_find(key)
    v = _FAKE_REG.get(f) if f else None
    if isinstance(v, dict):
        return dict(v)
    return {n: "" for n in (v or ())}


def product_code(e: Optional[dict]) -> str:
    """El código de instalación (GUID) de un programa instalado con MSI, en minúsculas; "" si no lo es."""
    if not e:
        return ""
    for x in (e.get("UninstallString", ""), e.get("ModifyPath", ""), e.get("id", "")):
        if "msiexec" in str(x).lower() or _GUID_RX.fullmatch(str(x)):
            m = _GUID_RX.search(str(x))
            if m:
                return m.group(0).lower()
    return ""


def packed_guid(g: str) -> str:
    """{C8C83F54-39FE-4B63-A86D-E6625379FDF7} → «45f38c8cef9336b48ad66e263597df7f» (como lo guarda Windows Installer)."""
    h = g.strip("{}").replace("-", "")
    if len(h) != 32:
        return ""
    out = h[0:8][::-1] + h[8:12][::-1] + h[12:16][::-1]
    out += "".join(h[i:i + 2][::-1] for i in range(16, 32, 2))
    return out.lower()


VENDOR_DIRS = {"adobe", "skylum", "dxo", "dxo labs", "dxo_labs", "common files", "microsoft", "nvidia corporation",
               "programs", "packages", "windowsapps", "temp"}


def _tokens(p: Prog, e: Optional[dict] = None) -> List[str]:
    """Las carpetas del programa (en minúsculas): con ellas se reconoce lo suyo. Las que vienen de un comodín acaban en
    «*» (prefijo: «…\\dxo pureraw*» vale para «DxO PureRAW 6»); las demás, exactas. (21-dic-2026, revisión) Nunca la
    carpeta de un fabricante entera (una InstallLocation «C:\\Program Files\\Adobe» haría suyo todo Adobe)."""
    out = set()
    for t in _path_pats(p):
        star = "*" in t
        t = t.split("*")[0].rstrip("\\")
        if len(Path(t.rstrip()).parts) >= 3:
            out.add(t + "*" if star else t.rstrip())
    loc = ((e or {}).get("InstallLocation") or "").strip('"').rstrip("\\").lower()
    if loc and len(Path(loc).parts) >= 3:
        out.add(loc)
    roots, never = _roots()

    def ok(t: str) -> bool:
        base = t.rstrip("*").rstrip("\\ ")
        name = base.rsplit("\\", 1)[-1]
        return base not in roots and base not in never and name not in VENDOR_DIRS and len(name) >= 3
    return sorted(t for t in out if ok(t))


_BOUND = set('\\"\';,|)] \t')


def _tok_at(low: str, t: str) -> bool:
    """¿Aparece el token `t` en `low` con borde? Exacto: lo que sigue es fin, «\\», comilla… (no «Adobe Bridge» dentro
    de «Adobe Bridgeport»); con «*», como prefijo."""
    if t.endswith("*"):
        return t[:-1] in low
    i = low.find(t)
    while i >= 0:
        j = i + len(t)
        if j >= len(low) or low[j] in _BOUND:
            return True
        i = low.find(t, i + 1)
    return False


def _hit(text: str, toks: List[str]) -> bool:
    low = text.lower()
    return any(_tok_at(low, t) for t in toks)


def _walk_reg(roots) -> "List[Tuple[str, Dict[str, str]]]":
    """(clave, {valor: texto}) de todo lo que cuelga de `roots` (en las pruebas, del registro simulado)."""
    if _testing() or not WIN:
        lows = [r.lower() for r in roots]
        return [(k, _fake_vals(k)) for k in sorted(_FAKE_REG)
                if any(k.lower() == r or k.lower().startswith(r + "\\") for r in lows)]
    return _walk_real(roots)


def _walk_real(roots):
    import winreg
    out = []
    for r in roots:
        hive, sub = _reg_split(r)
        root = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}[hive]
        view = winreg.KEY_WOW64_64KEY if hive == "HKLM" else 0
        stack = [sub]
        while stack:
            s = stack.pop()
            try:
                k = winreg.OpenKey(root, s, 0, winreg.KEY_READ | view)
            except OSError:
                continue
            with k:
                try:
                    nsub, nval, _ = winreg.QueryInfoKey(k)
                except OSError:
                    continue
                vals = {}
                for i in range(nval):
                    try:
                        n, d, _ = winreg.EnumValue(k, i)
                    except OSError:
                        continue
                    if isinstance(d, bytes):
                        d = d.decode("utf-16-le", "ignore") if len(d) % 2 == 0 else ""
                    elif isinstance(d, list):
                        d = "\n".join(map(str, d))
                    vals[n] = str(d)
                out.append((f"{hive}\\{s}", vals))
                for i in range(nsub):
                    try:
                        stack.append(f"{s}\\{winreg.EnumKey(k, i)}")
                    except OSError:
                        continue
    return out


def _container(parts: List[str]) -> Tuple[str, str]:
    """La clave «dueña» de un valor que apunta al programa: (clave, tipo), o ("", "") si no se borra nada entero."""
    low = [x.lower() for x in parts]
    if len(low) >= 5 and low[:4] == ["hklm", "system", "currentcontrolset", "services"]:
        return "\\".join(parts[:5]), "svc"
    if "classes" in low:
        ci = low.index("classes")
        rest, rl = parts[ci + 1:], low[ci + 1:]
        if not rest or rl[0] in _SKIP_CLASSES:
            return "", ""
        if rl[0] == "clsid" and len(rest) >= 2:
            return "\\".join(parts[:ci + 3]), "clsid"
        if rl[0] == "applications" and len(rest) >= 2:
            return "\\".join(parts[:ci + 3]), "key"
        if rl[0] in _SHARED_CLASSES or rl[0].startswith("."):
            if "shellex" in rl:
                return "", ""
            if "shell" in rl and rl.index("shell") + 1 < len(rl):
                si = rl.index("shell")
                return "\\".join(parts[:ci + 1 + si + 2]), "verb"
            return "", ""
        return "\\".join(parts[:ci + 2]), "progid"
    for name, typ in (("app paths", "key"), ("uninstall", "key")):
        if name in low and low.index(name) + 1 < len(low):
            i = low.index(name)
            return "\\".join(parts[:i + 2]), typ
    if "autoplayhandlers" in low and "handlers" in low:
        i = low.index("handlers")
        if i + 1 < len(low):
            return "\\".join(parts[:i + 2]), "handler"
    if len(parts) == 3 and _UUID_RX.match(parts[2]):                  # HKCU\Software\<id> (instaladores Electron)
        return "\\".join(parts), "key"
    if len(parts) == 4 and low[2] == "wow6432node" and _UUID_RX.match(parts[3]):
        return "\\".join(parts), "key"
    return "", ""


_NAME_STOP = {"pro", "exe", "the", "app", "for", "neo"}


def _named_for(p: Prog, name: str) -> bool:
    """¿El nombre (un tipo de archivo de Classes) lleva el del programa? «Skylum.LuminarNeo», «Adobe.adobebridge»,
    «Bridge.Collection», «Beamr.JPEGminiPro5.Photo», «DxO PureRAW 6 file»: sí; «jpegfile», «Paint.Picture»: no."""
    words = set(re.findall(r"[a-z0-9]{4,}", (p.name + " " + p.key + " " + " ".join(
        x.rsplit(".", 1)[0] for x in p.procs)).lower())) - _NAME_STOP
    low = name.lower()
    return any(w in low for w in words)


def _owned(key: str, toks: List[str], walk: Dict[str, Dict[str, str]]) -> bool:
    """¿Todo lo que dentro de `key` apunta a un programa apunta al suyo (o a Windows)?"""
    sysroot = (os.environ.get("SystemRoot") or r"C:\Windows").lower()
    kl = key.lower()
    seen = False
    for k, vals in walk.items():
        if k.lower() != kl and not k.lower().startswith(kl + "\\"):
            continue
        for d in vals.values():
            paths = [m.lower().strip() for m in _PATH_RX.findall(d)]
            for m in _ENV_PATH_RX.findall(d):                  # (21-dic-2026, revisión) «%ProgramFiles%\Otro\x.exe»
                ex = _env_sub(m)
                paths.append((ex or m).lower().strip())
            for ml in paths:
                if _hit(ml, toks):
                    seen = True
                elif not ml.startswith(sysroot) and ("." in ml.rsplit("\\", 1)[-1]):
                    return False                                       # también apunta a otro programa: no es suya
    return seen


@dataclass
class Deep:
    keys: List[str] = field(default_factory=list)
    values: List[Tuple[str, str]] = field(default_factory=list)
    services: List[str] = field(default_factory=list)
    files: List[Path] = field(default_factory=list)
    scanned: int = 0


def deep_scan(p: Prog, e: Optional[dict] = None) -> Deep:
    """Todo el registro (y los accesos directos de Escritorio, Inicio y barra de tareas) buscando lo del programa.
    Tarda ~1 min con todo el registro; en segundo plano."""
    toks = _tokens(p, e)
    guid = product_code(e)
    packed = packed_guid(guid) if guid else ""
    ids = [x for x in (guid, packed) if x]
    walk = _walk_reg(DEEP_ROOTS)
    by_key = {k: v for k, v in walk}
    out = Deep(scanned=len(walk))
    keys: List[str] = []
    handlers, progids = set(), set()

    def under(k):
        kl = k.lower()
        return any(kl == x.lower() or kl.startswith(x.lower() + "\\") for x in keys)

    for k, vals in walk:
        if under(k) or k.lower().endswith("\\firewallpolicy\\firewallrules"):   # (el firewall: con netsh)
            continue
        parts = k.split("\\")
        low = [x.lower() for x in parts]
        hit = next((i for i, x in enumerate(low) if any(t in x for t in ids)), None) if ids else None
        if hit is not None and hit >= 3:                               # su MSI, su desinstalación, su ficha del Inicio
            keys.append("\\".join(parts[:hit + 1]))
            continue
        for name, data in vals.items():
            nl = name.lower()
            if ids and (nl in ids or any(t in nl for t in ids)):       # p. ej. componentes de su MSI
                out.values.append((k, name))
                continue
            if toks and _hit(nl, toks):                                # el nombre del valor ES una ruta suya
                out.values.append((k, name))
                continue
            if not (toks and _hit(data, toks)) and not (ids and any(t in data.lower() for t in ids)):
                continue
            owner, typ = _container(parts)
            if not owner or under(owner):
                continue
            if typ == "progid" and not _named_for(p, owner.rsplit("\\", 1)[-1]):
                # (21-dic-2026, revisión) un tipo de archivo que no lleva su nombre (jpegfile, pngfile, Paint.Picture…)
                # es de Windows o de otro programa: de ahí solo su opción del clic derecho, nunca la clave entera
                low_ = [x.lower() for x in parts]
                ci = low_.index("classes")
                if "shell" in low_[ci + 2:] and low_.index("shell", ci + 2) + 1 < len(low_):
                    si = low_.index("shell", ci + 2)
                    owner, typ = "\\".join(parts[:si + 2]), "verb"
                else:
                    continue
            if typ == "svc":
                if nl == "imagepath" and _owned(owner, toks, by_key):        # (y solo si el servicio es suyo)
                    out.services.append(parts[4])
                    keys.append(owner)
                continue
            if _owned(owner, toks, by_key):
                keys.append(owner)
                if typ == "handler":
                    handlers.add(owner.rsplit("\\", 1)[-1].lower())
                if typ == "progid":
                    progids.add(owner.rsplit("\\", 1)[-1].lower())
    # lo que apuntaba a lo que se va: eventos de AutoPlay y «Abrir con» de las extensiones
    for k, vals in walk:
        if under(k):
            continue
        kl = k.lower()
        if "autoplayhandlers\\eventhandlers" in kl:
            out.values += [(k, n) for n in vals if n.lower() in handlers]
        if kl.endswith("\\openwithprogids") and progids:
            out.values += [(k, n) for n in vals if n.lower() in progids]
    keys = [k for k in keys if k.split("\\")[0].upper() in ("HKCU", "HKLM") and len(k.split("\\")) >= 3]
    out.keys = sorted(set(keys), key=str.lower)
    seen = set()
    out.values = [(k, n) for k, n in out.values if not under(k) and not ((k.lower(), n.lower()) in seen or
                                                                         seen.add((k.lower(), n.lower())))]
    out.files = _deep_files(toks, guid)
    return out


def _deep_files(toks: List[str], guid: str) -> List[Path]:
    """Accesos directos que apuntan a sus carpetas (Escritorio, Inicio, barra de tareas, Enviar a) y la caché de su MSI
    en Windows\\Installer. Los recientes que apuntan a TUS archivos (catálogos, fotos) se quedan."""
    out = []
    if not toks:
        return out
    home = os.environ.get("USERPROFILE", "")
    dirs = [Path(home) / "Desktop", Path(os.environ.get("PUBLIC", "\0")) / "Desktop"]
    for base in ("APPDATA", "ProgramData"):
        if os.environ.get(base):
            dirs.append(Path(os.environ[base]) / "Microsoft" / "Windows" / "Start Menu")
    if os.environ.get("APPDATA"):
        dirs += [Path(os.environ["APPDATA"]) / "Microsoft" / "Internet Explorer" / "Quick Launch",
                 Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "SendTo"]
    for d in dirs:
        if not d.is_dir():
            continue
        for f in d.rglob("*"):
            if f.suffix.lower() not in (".lnk", ".url") or not f.is_file():
                continue
            try:
                raw = f.read_bytes()[:16384]
            except OSError:
                continue
            text = (raw.decode("utf-16-le", "ignore") + "\n" + raw.decode("latin-1", "ignore")).lower()
            if _hit(text, toks) and _safe(f):
                out.append(f)
    sysroot = os.environ.get("SystemRoot")
    if guid and sysroot:
        d = Path(sysroot) / "Installer" / guid.upper()
        if d.is_dir():
            out.append(d)
    if _testing():                                   # (pruebas: solo dentro de la carpeta temporal)
        import tempfile
        tmp = str(Path(tempfile.gettempdir()).resolve()).lower() + os.sep
        out = [f for f in out if str(f.resolve()).lower().startswith(tmp)]
    return out


def merge(pl: "Plan", deep: Deep) -> "Plan":
    """El plan de siempre + lo que encontró la búsqueda a fondo (sin repetir)."""
    files = list(pl.files)
    fl = {str(f).lower() for f in files}
    files += [f for f in deep.files if str(f).lower() not in fl]
    keys = list(pl.keys)
    kl = [k.lower() for k in keys]
    for k in deep.keys:
        if not any(k.lower() == x or k.lower().startswith(x + "\\") for x in kl):
            keys.append(k)
            kl.append(k.lower())
    have = {(k.lower(), v.lower()) for k, v in pl.values}
    values = list(pl.values) + [(k, v) for k, v in deep.values if (k.lower(), v.lower()) not in have and not any(
        k.lower() == x or k.lower().startswith(x + "\\") for x in kl)]
    return Plan(files, keys, values, list(pl.firewall), list(pl.parents), services=list(deep.services))


def remaining(pl: "Plan") -> "Plan":
    """De `pl`, lo que sigue en el equipo (comprobación final, uno por uno)."""
    return Plan([f for f in pl.files if os.path.lexists(f)], [k for k in pl.keys if reg_exists(k)],
                [(k, v) for k, v in pl.values if v in _reg_values(k)],
                [x for x in pl.firewall if x in _firewall_all()], [x for x in pl.parents if (
                    reg_exists(x) if x.upper().startswith(("HKCU\\", "HKLM\\")) else os.path.lexists(x))],
                services=[s for s in pl.services if reg_exists(f"HKLM\\SYSTEM\\CurrentControlSet\\Services\\{s}")])


def _firewall_all() -> List[str]:
    if _testing() or not WIN:
        return list(_FAKE_FW)
    import winreg
    apps = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules",
                            0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                m = re.search(r"\|App=([^|]+)\|", str(winreg.EnumValue(k, i)[1]))
                if m:
                    apps.append(m.group(1))
    except OSError:
        pass
    return apps


def _admin_cmd(ops: List[Tuple[str, str, str]], reg_path: Optional[Path]) -> str:
    """Una sola orden (una sola pregunta de Windows) para todo lo que necesita permiso de administrador: el registro
    del equipo con un .reg, las reglas del firewall con netsh y las carpetas/archivos protegidos."""
    parts = []
    if reg_path is not None:
        parts.append(f'reg import "{reg_path}" /reg:64')
    for kind, a, _ in ops:
        if kind == "svc":
            parts.append(f'sc stop "{a}" & sc delete "{a}"')
    for kind, a, _ in ops:
        if kind == "fw":
            parts.append(f'netsh advfirewall firewall delete rule name=all program="{a}"')
    for kind, a, _ in ops:
        if kind == "dir":
            parts.append(f'rmdir /s /q "{a}"')
        elif kind == "file":
            parts.append(f'attrib -r -s -h "{a}" & del /f /q /a "{a}"')
    return "cmd.exe /c " + " & ".join(parts)


def _uninstall(p: Prog, log: Callable[[str], None] = lambda s: None,
               runner: Optional[Callable[[str, bool], int]] = None, step=lambda i, n, t: None) -> Tuple[bool, str]:
    """Desinstala `p` desde la raíz: cerrarlo, su desinstalador oficial y después TODO lo que deja (carpetas, archivos
    ocultos, accesos directos, temporales, claves y protocolos del registro, arranque automático, rastros de Windows
    —MuiCache, compatibilidad, carpetas de su MSI, App Paths, «Abrir con», firewall, Prefetch, volcados, informes de
    errores— y las carpetas/claves del fabricante que queden vacías). Al final lo vuelve a buscar todo y dice si quedó
    algo. → (bien, resumen). `runner(cmd, admin)` (pruebas) sustituye a ejecutar de verdad; en las pruebas, sin él, no
    hace nada."""
    real = runner is None
    if runner is None:
        if _testing() or not WIN:
            return False, "En pruebas no se desinstala nada de verdad."
        def runner(cmd, admin):  # noqa: E306
            if admin:                                # (el desinstalador oficial se ve: puede preguntar algo; la
                return _run_elevated(cmd, show=not cmd.lower().startswith("cmd.exe /c "))   # limpieza, escondida)
            exe, args = _split(cmd)
            return subprocess.run(f'"{exe}" {args}', timeout=1800).returncode
    e = entry(p)
    step(1, 5, "Cerrando el programa y guardando tu preajuste")
    _close(p, log)
    # (21-dic-2026) antes de nada, una copia de su preajuste «CINEMA» (el tuyo): al reinstalarlo se pone ese
    ok_b, why_b = presets_backup(p)
    if why_b:
        log(f"{p.name}: " + ("copia de tu preajuste «CINEMA» guardada en RawFlow." if ok_b else why_b))
    if e:
        cmd = _uninstall_cmd(e)
        if cmd:
            step(2, 5, "Su desinstalador oficial")
            log(f"{p.name}: abriendo su desinstalador…")
            code = runner(cmd, bool(e.get("machine")))
            if code == -1:
                return False, f"No se desinstaló {p.name}: Windows no dio permiso (o se canceló)."
            t_un = time.time()                                    # (algunos desinstaladores siguen solos un rato:
            while _still_there(p):                                # los NSIS se copian a Temp y el de Adobe tarda)
                if not real:
                    break
                waited = time.time() - t_un
                if waited > 1800 or (waited > 30 and not _uninstaller_running(t_un - 5)):
                    break
                time.sleep(2)
            if _still_there(p):                                   # cancelado o sin terminar: NO se borra nada
                return False, (f"{p.name} sigue instalado: su desinstalador se canceló o no terminó. No borré nada; "
                               "pulsa otra vez «Desinstalar» para seguir.")
            _close(p, log)                                        # (alguno vuelve a abrir el programa al acabar)
    step(3, 5, "Buscando restos a fondo en el registro y el disco")
    log(f"{p.name}: buscando restos a fondo en todo el registro y el disco…")
    pl = merge(plan(p), deep_scan(p, e))
    step(4, 5, f"Borrando {pl.count()} restos")
    admin: List[Tuple[str, str, str]] = [("svc", x, "") for x in pl.services]
    for d in pl.files:                                            # 1) carpetas y archivos de este usuario
        if not _rm(d):
            admin.append(("dir" if d.is_dir() else "file", str(d), ""))
    for k in pl.keys:                                             # 2) registro de este usuario; el del equipo, con permiso
        if not (k.upper().startswith("HKCU\\") and _reg_delete(k)):
            admin.append(("key", k, ""))
    for key, name in pl.values:
        if not (key.upper().startswith("HKCU\\") and _value_delete(key, name)):
            admin.append(("value", key, name))
    admin += [("fw", x, "") for x in pl.firewall]                 # 3) sus reglas del firewall
    for par in pl.parents:                                        # 4) lo del fabricante que quedó vacío
        if par.upper().startswith(("HKCU\\", "HKLM\\")):
            if par.upper().startswith("HKCU\\") and (_reg_children(par) or _reg_values(par)):
                continue                                          # (otra vez, justo antes: solo si está vacía)
            if not (par.upper().startswith("HKCU\\") and _reg_delete(par)):
                admin.append(("key", par, ""))
        else:
            try:
                os.rmdir(par)
            except OSError:
                admin.append(("dir", par, ""))
    if admin:                                                     # todo lo que pide permiso, de una vez
        import tempfile
        log(f"{p.name}: borrando {len(admin)} restos que necesitan permiso de administrador…")
        regs = [x for x in admin if x[0] in ("key", "value")]
        reg_path = None
        if regs:
            reg_path = Path(tempfile.gettempdir()) / f"rawflow-limpiar-{p.key}.reg"
            reg_path.write_text(_reg_file(regs), encoding="utf-16")
        try:
            code = runner(_admin_cmd(admin, reg_path), True)
        finally:
            if reg_path is not None:
                try:
                    reg_path.unlink()
                except OSError:
                    pass
        if _testing():                                            # (pruebas: se hace aquí, en lo simulado)
            for kind, a, b in admin:
                if kind in ("dir", "file"):
                    _rm(Path(a))
                elif kind == "key":
                    _reg_delete(a)
                elif kind == "value":
                    _value_delete(a, b)
                elif kind == "fw":
                    _FAKE_FW[:] = [x for x in _FAKE_FW if x.lower() != a.lower()]
                elif kind == "svc":
                    _reg_delete(f"HKLM\\SYSTEM\\CurrentControlSet\\Services\\{a}")
        if code == -1:
            log(f"{p.name}: Windows no dio permiso para borrar los restos del equipo.")
    # 5) comprobación final: se vuelve a buscar todo
    step(5, 5, "Comprobando que no quede nada")
    left = remaining(pl)                                          # uno por uno, lo que se iba a borrar
    if not left.count():
        left = plan(p)                                            # y otra vez la lista de siempre
    total = pl.count()
    if _still_there(p):
        return False, (f"{p.name} sigue en Aplicaciones instaladas: su desinstalador no terminó. Ábrelo desde "
                       "Configuración › Aplicaciones o pulsa otra vez «Desinstalar».")
    if left.count():
        log(f"{p.name}: quedó sin borrar: " + "; ".join(x.lstrip("• ") for x in left.lines()))
        return False, (f"{p.name} se desinstaló, pero quedaron {left.count()} restos sin borrar (están en el "
                       "registro de RawFlow). Reinicia el equipo y pulsa otra vez «Limpiar restos» para terminar.")
    for x in pl.lines():
        log(f"{p.name}: borrado {x.lstrip('• ')}")
    extra = (f" Se borraron {total} restos (carpetas, archivos ocultos, accesos, registro y rastros de Windows)."
             if total else "")
    return True, (f"{p.name} desinstalado desde la raíz: no queda nada suyo en el equipo.{extra} Para volver a "
                  "usarlo, «Descargar el programa».")


# ------------------------------------------------------------------ volver a instalar
# (21-dic-2026, «verifica que al volverse a instalar sí baje e instale el instalador del programa») «Instalar»:
#   1) el instalador que ya tengas (carpeta INSTALADORES de RawFlow, Descargas o uno bajado antes por RawFlow);
#   2) si no hay y la marca deja bajarlo directo (Imagen: su CDN oficial), se baja;
#   3) se comprueba su firma digital: tiene que ser del fabricante (si no, NO se ejecuta);
#   4) se instala (en silencio si su instalador lo permite; si no, con su ventana) y
#   5) se comprueba que quedó instalado y con qué versión.
# DxO, Bridge (Creative Cloud) y Luminar piden iniciar sesión para bajar: se abre su página y, cuando lo bajas a
# Descargas, «Instalar» lo encuentra solo.
INSTALL = {
    "dxo": dict(direct="", signer="DxO", silent="", names=("DxO_PureRaw*.exe", "DxO_PureRAW*.exe",
                                                         "DxO*PureRAW*Setup*.exe")),
    "imagen": dict(direct="https://app-web-server.imagen-ai-op.com/download/latest?os=windows&app_type=photo",
                   signer="imagen-ai.com", silent="/S", names=("ImagenAI-*-win.exe",)),
    "bridge": dict(direct="", signer="Adobe", silent="", names=("Bridge_Set-Up*.exe", "Bridge*Set-Up*.exe")),
    "arams": dict(direct="", signer="RELU", silent="/S /allusers", names=("Retouch4me_Arams_*.exe",)),
    "luminar": dict(direct="", signer="Skylum", silent="", names=("Luminar*Neo*Setup*.exe", "LuminarNeo*.exe",
                                                                 "Luminar_Neo*.exe")),
    "cineslide": dict(direct="", signer="", silent="", names=("Instalar_CineSlide_*.exe",)),
    "jpegmini": dict(direct="", signer="Beamr", silent="/S", names=("JPEGmini*Setup*.exe", "JPEGmini*Pro*.exe")),
}


def _own_installers() -> Path:
    """La carpeta de instaladores que acompaña a RawFlow (en el equipo donde se programa)."""
    return RAIZ.parent.parent / "INSTALADORES" / "WINDOWS" / "Programas para Windows"


def download_dir() -> Path:
    import tempfile
    return Path(tempfile.gettempdir()) / "RawFlow-instaladores"


def _vtuple(name: str) -> Tuple[int, ...]:
    m = re.search(r"(\d+(?:[._]\d+)+)", name)
    return tuple(int(x) for x in re.split(r"[._]", m.group(1))) if m else ()


def find_installer(p: Prog, dirs: Optional[List[Path]] = None) -> Optional[Path]:
    """El instalador más nuevo que ya está en el equipo (o None)."""
    import fnmatch
    cfg = INSTALL.get(p.key, {})
    if dirs is None:
        dirs = [_own_installers(), Path(os.environ.get("USERPROFILE", "\0")) / "Downloads", download_dir()]
    hits = []
    for d in dirs:
        if not d.is_dir():
            continue
        for f in list(d.glob("*")) + list(d.glob("*/*")):
            if f.is_file() and f.stat().st_size > 1_000_000 and any(
                    fnmatch.fnmatch(f.name.lower(), pat.lower()) for pat in cfg.get("names", ())):
                hits.append(f)
    if not hits:
        return None
    return max(hits, key=lambda f: (_vtuple(f.name), f.stat().st_mtime))


def signature(path: Path) -> Tuple[str, str]:
    """(estado, firmante) de la firma digital del instalador, p. ej. ("Valid", "CN=RELU OÜ")."""
    if not WIN:
        return "", ""
    import json
    ps = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; $s = Get-AuthenticodeSignature -LiteralPath $env:RF_FILE; "
          "@{s = [string]$s.Status; who = [string]$s.SignerCertificate.Subject} | ConvertTo-Json -Compress")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                             timeout=60, env={**os.environ, "RF_FILE": str(path)},
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        d = json.loads(out.stdout.decode("utf-8", "ignore") or "{}")
        return str(d.get("s") or ""), str(d.get("who") or "")
    except (OSError, subprocess.SubprocessError, ValueError):
        return "", ""


def _signer_matches(subject: str, signer: str) -> bool:
    """(21-dic-2026, revisión) El firmante, campo a campo: el CN= u O= empieza por el nombre del fabricante
    («Adobe Inc.», «RELU OÜ», «DxO Labs») o el E= es de su dominio («…@imagen-ai.com»); no basta con que aparezca."""
    want = signer.lower()
    for part in re.split(r",\s*(?=[A-Z]+=)", subject or ""):
        k, _, v = part.partition("=")
        k, v = k.strip().upper(), v.strip().strip('"').lower()
        if k in ("CN", "O") and (v == want or v.startswith(want + " ") or v.startswith(want + ",")):
            return True
        if k == "E" and "." in want and v.endswith("@" + want):
            return True
    return False


def signature_ok(p: Prog, path: Path) -> Tuple[bool, str]:
    """¿Se puede ejecutar? Firmado (válido) por su fabricante. Sin firmante esperado (CineSlide, tuyo): solo si viene
    de la carpeta de instaladores de RawFlow."""
    signer = INSTALL.get(p.key, {}).get("signer", "")
    if not signer:
        own = str(_own_installers().resolve()).lower()
        ok = str(path.resolve()).lower().startswith(own + os.sep)
        return ok, "instalador propio de RawFlow" if ok else "sin firma y fuera de la carpeta de instaladores"
    status, who = signature(path)
    if status == "Valid" and _signer_matches(who, signer):
        return True, who.split(",")[0]
    return False, (f"firma «{status or 'ninguna'}» de «{who.split(',')[0] or 'nadie'}», no de {signer}")


def download(url: str, dest: Path, progress: Callable[[int, int], None] = lambda d, t: None) -> Path:
    """Baja `url` a la carpeta `dest` (con su nombre de verdad, el del final de la redirección). → el archivo."""
    import urllib.request
    dest.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "RawFlow"})
    with urllib.request.urlopen(req, timeout=60) as r:
        name = Path(r.geturl().split("?")[0]).name or "instalador.exe"
        total = int(r.headers.get("Content-Length") or 0)
        part = dest / (name + ".part")
        done = 0
        with open(part, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                progress(done, total)
    if total and done != total:
        part.unlink(missing_ok=True)
        raise OSError(f"la descarga se cortó ({done} de {total} bytes)")
    out = dest / name
    os.replace(part, out)
    return out


def _run_wait(exe: str, args: str, wait_s: int = 3600) -> int:
    """Abre el instalador (él pide permiso si lo necesita) y espera a que termine. -1 = no arrancó o «No»."""
    import ctypes
    from ctypes import wintypes

    class SEI(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]
    sei = SEI()
    sei.cbSize = ctypes.sizeof(SEI)
    sei.fMask = 0x00000040
    sei.lpVerb, sei.lpFile, sei.lpParameters, sei.nShow = "open", exe, args, 1
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)) or not sei.hProcess:
        return -1
    k32 = ctypes.windll.kernel32
    k32.WaitForSingleObject(sei.hProcess, wait_s * 1000)
    code = wintypes.DWORD()
    k32.GetExitCodeProcess(sei.hProcess, ctypes.byref(code))
    k32.CloseHandle(sei.hProcess)
    return int(code.value)


def install_source(p: Prog) -> Tuple[str, str]:
    """De dónde saldría: ("guardado", ruta) · ("bajar", url) · ("pagina", url) · ("", "")."""
    f = find_installer(p)
    if f:
        return "guardado", str(f)
    cfg = INSTALL.get(p.key, {})
    if cfg.get("direct"):
        return "bajar", cfg["direct"]
    return ("pagina", p.url) if p.url else ("", "")


def _install(p: Prog, log: Callable[[str], None] = lambda s: None,
             progress: Callable[[int, int], None] = lambda d, t: None, runner=None, fetch=None, verify=None,
             wait_s: float = 120, clean_runner=None, step=lambda i, n, t: None) -> Tuple[bool, str]:
    """Busca o baja el instalador oficial, comprueba su firma, lo instala y comprueba que quedó instalado.
    → (bien, resumen). `runner(exe, args)`, `fetch(url, carpeta, progreso)` y `verify(prog, ruta)` (pruebas)
    sustituyen a ejecutar, bajar y mirar la firma de verdad; en las pruebas, sin `runner`, no hace nada."""
    real = runner is None
    if runner is None:
        if _testing() or not WIN:
            return False, "En pruebas no se instala nada de verdad."
        runner = _run_wait
    if entry(p) is not None:
        return True, f"{p.name} ya está instalado."
    # (21-dic-2026, «al desinstalar Imagen y volverlo a instalar todavía tenía mis datos: debe ser como una computadora
    # nueva») Si se quitó por fuera de RawFlow (Configuración de Windows o su propio desinstalador), su configuración,
    # su sesión y sus datos se quedan (el de Imagen guarda a propósito %APPDATA%\imagenai) y al reinstalarlo los
    # encuentra. Antes de instalar se limpia todo lo suyo, igual que «Desinstalar desde la raíz».
    cfg0 = INSTALL.get(p.key, {})
    if find_installer(p) is None and not cfg0.get("direct"):
        # (21-dic-2026, revisión) pide iniciar sesión en su página: no se limpia nada (antes se limpiaba y luego solo
        # había que abrir la página, en cada clic) y la página la abre la pestaña (hilo principal), no este hilo
        PAGE_PENDING[p.key] = p.url
        return False, (f"{p.name} pide iniciar sesión en su página para bajarlo: la abro. Cuando lo bajes (se queda "
                       "en Descargas), pulsa otra vez «Instalar» y RawFlow lo instala.")
    step(1, 5, "Limpiando lo de una instalación anterior")
    if (real or clean_runner is not None) and plan(p).count():
        log(f"{p.name}: quedan restos de una instalación anterior (configuración, sesión, datos): los borro antes "
            "de instalar, para que empiece como en un equipo nuevo…")
        ok_c, why_c = uninstall(p, log, None if real else clean_runner, report=False)
        if not ok_c:
            return False, f"No instalé {p.name}: antes hay que limpiar lo de la instalación anterior y no se pudo. {why_c}"
    cfg = INSTALL.get(p.key, {})
    step(2, 5, "Buscando o bajando su instalador oficial")
    path = find_installer(p)
    if path is not None:
        log(f"{p.name}: uso el instalador que ya está en el equipo: «{path}».")
    elif cfg.get("direct"):
        log(f"{p.name}: bajando su instalador oficial…")
        try:
            path = (fetch or download)(cfg["direct"], download_dir(), progress)
        except Exception as e:  # noqa: BLE001
            return False, f"No pude bajar el instalador de {p.name}: {e}. Revisa la conexión y pulsa otra vez «Instalar»."
        log(f"{p.name}: bajado «{path.name}» ({path.stat().st_size / 1048576:.0f} MB).")
    else:                                                       # (ya no pasa: se mira antes de limpiar)
        PAGE_PENDING[p.key] = p.url
        return False, (f"{p.name} pide iniciar sesión en su página para bajarlo: la abro. Cuando lo bajes, pulsa otra "
                       "vez «Instalar».")
    step(3, 5, "Comprobando su firma digital")
    ok, who = (verify or signature_ok)(p, path)
    if not ok:
        return False, f"No ejecuto «{path.name}»: {who}. Bájalo de la página oficial de {p.name}."
    log(f"{p.name}: firma comprobada ({who}). Instalando…")
    step(4, 5, "Instalando")
    code = runner(str(path), cfg.get("silent", ""))
    if code == -1:
        return False, f"No se instaló {p.name}: el instalador no arrancó o Windows no dio permiso."
    step(5, 5, "Comprobando que quedó instalado y poniendo su preajuste")
    t0 = time.time()
    while entry(p) is None and time.time() - t0 < wait_s:          # (algunos acaban de registrarse después)
        time.sleep(2 if real else 0)
        if not real:
            break
    e = entry(p)
    if e is None:
        return False, (f"El instalador de {p.name} terminó, pero {p.name} no aparece instalado (¿se canceló?). "
                       "Pulsa otra vez «Instalar».")
    ver = e.get("DisplayVersion", "")
    msg = f"{p.name} instalado de nuevo{(' · versión ' + ver) if ver else ''}. Comprobado en Aplicaciones instaladas."
    pre = presets_restore(p)
    if pre:
        log(f"{p.name}: {pre}")
        msg += " " + pre
    return True, msg


PAGE_PENDING: Dict[str, str] = {}          # {programa: su página}, para que la abra la pestaña (hilo principal)


# ---- informes («Ver informe»: la prueba de lo que se hizo, 21-dic-2026)
LAST_REPORT: Dict[str, Path] = {}


def reports_dir() -> Path:
    if _testing():
        return core.TEST_DIR / "diagnostico" / "programas"
    return Path(os.environ.get("APPDATA") or Path.home()) / "RawFlow" / "diagnostico" / "programas"


def _report(p: Prog, kind: str, ok: bool, msg: str, lines: List[str]) -> Optional[Path]:
    """Guarda el informe (texto) y se queda con los 40 más nuevos. → su ruta."""
    try:
        d = reports_dir()
        d.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        f = d / f"{stamp}-{kind}-{p.key}.txt"
        head = [f"RawFlow · {kind} · {p.name}", time.strftime("%d-%m-%Y %H:%M:%S"),
                "Resultado: " + ("BIEN" if ok else "NO TERMINÓ"), msg, "", "Lo que se hizo, paso a paso:"]
        f.write_text("\n".join(head + [f"  {x}" for x in lines]) + "\n", encoding="utf-8")
        for old in sorted(d.glob("*.txt"))[:-40]:
            old.unlink(missing_ok=True)
        LAST_REPORT[p.key] = f
        return f
    except OSError:
        return None


def last_report(key: str) -> Optional[Path]:
    """El informe más nuevo de ese programa (de esta sesión o de antes)."""
    f = LAST_REPORT.get(key)
    if f and f.exists():
        return f
    hits = sorted(reports_dir().glob(f"*-{key}.txt")) if reports_dir().is_dir() else []
    return hits[-1] if hits else None


def uninstall(p: Prog, log: Callable[[str], None] = lambda s: None,
              runner: Optional[Callable[[str, bool], int]] = None, step=None, report: bool = True) -> Tuple[bool, str]:
    """Desinstalar desde la raíz (ver _uninstall), con pasos y su informe guardado (LAST_REPORT)."""
    lines: List[str] = []

    def tee(t):
        lines.append(t)
        log(t)

    def st(i, n, t):
        lines.append(f"[paso {i} de {n}] {t}")
        if step:
            step(i, n, t)
    ok, msg = _uninstall(p, tee, runner, st)
    if report and not msg.startswith("En pruebas"):
        _report(p, "desinstalar", ok, msg, lines)
    return ok, msg


def install(p: Prog, log: Callable[[str], None] = lambda s: None,
            progress: Callable[[int, int], None] = lambda d, t: None, runner=None, fetch=None, verify=None,
            wait_s: float = 120, clean_runner=None, step=None) -> Tuple[bool, str]:
    """Volver a instalar (ver _install), con pasos y su informe guardado (LAST_REPORT)."""
    lines: List[str] = []

    def tee(t):
        lines.append(t)
        log(t)

    def st(i, n, t):
        lines.append(f"[paso {i} de {n}] {t}")
        if step:
            step(i, n, t)
    ok, msg = _install(p, tee, progress, runner, fetch, verify, wait_s, clean_runner, st)
    if not msg.startswith("En pruebas") and "ya está instalado" not in msg:
        _report(p, "instalar", ok, msg, lines)
    return ok, msg


def presets_backup(p: Prog) -> Tuple[bool, str]:
    """Copia del preajuste «CINEMA» del usuario antes de desinstalar (DxO, Arams, Luminar). En pruebas, nada."""
    if _testing():
        return True, ""
    from rawflow import preajustes
    return preajustes.backup(p.key)


def presets_restore(p: Prog) -> str:
    """Tras instalar: pone su preajuste «CINEMA» (tu copia o la de fábrica). → frase para el usuario ("" si no usa)."""
    from rawflow import preajustes
    if p.key == "imagen":
        return "Su perfil «CLEAN & CRISP» vuelve al iniciar sesión con tu cuenta (RawFlow lo añade si falta)."
    if p.key not in ("dxo", "arams", "luminar") or _testing():
        return ""
    ok, why = preajustes.ensure(p.key)
    if ok:
        return f"Preajuste «{preajustes.NAME}» puesto." if why else f"Preajuste «{preajustes.NAME}»: ya estaba."
    if "ábrelo una vez" in why:
        return (f"Ábrelo una vez y ciérralo: RawFlow pone su preajuste «{preajustes.NAME}» solo (o pulsa «Poner "
                "preajuste» en su ficha).")
    return f"⚠ Preajuste: {why}."


def open_download(p: Prog) -> str:
    """Abre la página oficial de descarga (o, sin ella, el instalador guardado de CineSlide). → lo que abrió, o ""."""
    target = p.url
    if not target and p.key == "cineslide":
        d = RAIZ.parent.parent / "INSTALADORES" / "WINDOWS" / "Programas para Windows" / "5 CineSlide"
        if d.is_dir():                              # (solo existe en el equipo donde se programa RawFlow)
            target = str(d)
    if not target:
        return ""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    QDesktopServices.openUrl(QUrl(target) if "://" in target else QUrl.fromLocalFile(target))
    return target


def startup_items(p: Prog) -> List[str]:
    """Lo que hace que el programa se abra solo al encender Windows: sus accesos en las carpetas «Inicio» y sus
    valores de arranque automático (…\\Run). Solo se lee."""
    out = [f"Acceso «{d.name}» en la carpeta Inicio" for pat in p.leftovers if "\\startup\\" in pat.lower()
           for d in _expand(pat)]
    for hive in ("HKCU", "HKLM"):
        key = f"{hive}\\{_RUN}"
        have = {v.lower(): v for v in _reg_values(key)}
        out += [f"Arranque automático «{have[n.lower()]}»" for n in p.run
                if n.lower() in have and _reg_data(key, have[n.lower()])]   # (vacío: no abre nada)
    return out


def _reg_data(key: str, name: str) -> str:
    """El texto de un valor del registro ("" si no hay); en las pruebas, el nombre (nunca vacío)."""
    if _testing() or not WIN:
        return _fake_vals(key).get(name) or name
    import winreg
    try:
        with _reg_open(key) as k:
            return str(winreg.QueryValueEx(k, name)[0] or "").strip()
    except OSError:
        return ""


_MODULE_RX = {"arams": re.compile(r"^Retouch4me (?!Arams)(.+?)(?: version [\d.]+)?$", re.I)}


def modules(p: Prog, entries: Optional[List[dict]] = None) -> List[Tuple[str, str]]:
    """[(nombre, versión)] de los módulos instalados aparte que usa el programa (los de Retouch4me con Arams)."""
    rx = _MODULE_RX.get(p.key)
    if rx is None:
        return []
    out = []
    for e in (entries if entries is not None else _entries()):
        m = rx.match(e.get("DisplayName", ""))
        if m:
            out.append((m.group(1).strip(), e.get("DisplayVersion", "")))
    return sorted(out)


def summary_line(statuses: List[Status]) -> str:
    n = sum(1 for s in statuses if s.installed)
    return f"{n} de {len(statuses)} instalados"


__all__ = ["PROGRAMS", "BY_KEY", "Prog", "Status", "status_all", "check_update", "leftovers", "uninstall",
           "open_download", "summary_line", "entry"]
_ = core  # (core: para que el módulo cargue lo mismo que el resto de RawFlow)
