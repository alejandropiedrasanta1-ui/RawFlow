r"""Dónde vive RawFlow en Windows: UNA carpeta, la que se elige al instalar, en el disco que sea.

(24-dic-2026, el usuario: «necesito que el instalador seleccione dónde se va a instalar todo, sin excepción, que no salga
nada de esa carpeta que escoja, o disco diferente»)

    <carpeta>\RawFlow.casa                 la marca (la pone el instalador)
    <carpeta>\Programa\                    el programa: RawFlow.exe, _internal\ y su desinstalador
    <carpeta>\Datos\                       ajustes.ini, registros, historial, diagnóstico, cuentas (cifradas), la IA local y sus
                                           modelos (25 GB), los catálogos de Luminar, instaladores bajados…
    <carpeta>\Datos\temporal\              lo de usar y tirar, también lo de sus ayudantes (PyTorch, uv…)
    <carpeta>\EVENTOS\                     las fotos: una carpeta por evento
    <carpeta>\Informes\                    los .zip para soporte

(28-dic-2026, el usuario: «verifica si el instalador se instala en una carpeta con todo adentro sin excepciones y donde escoja; hazlo
como Tráiler XV automático») El mismo reparto que Tráiler. Hasta la 5.46 el programa iba suelto en la carpeta (RawFlow.exe y _internal, sin
«Programa»): una instalada así se actualiza donde está, sin mover el .exe (rompería lo anclado a la barra de tareas). Y los eventos iban
al Escritorio, los catálogos de Luminar a Imágenes y los informes al Escritorio.

Antes eran seis sitios: %APPDATA%\RawFlow, %LOCALAPPDATA%\RawFlow, %USERPROFILE%\Library\…, el registro de Windows, el almacén
de credenciales y %TEMP%. traer() lo junta: lo llama el instalador al acabar (con su barra) y, por si acaso, RawFlow al abrirse.
En el mismo disco es instantáneo; a otro, copia, comprueba cada archivo y solo entonces borra el original. Si se corta, sigue
donde iba, y mientras tanto la IA se usa desde donde estaba.

Fuera solo queda lo que Windows necesita para saber que RawFlow existe (el acceso directo y su ficha en «Aplicaciones») y lo que cada
programa ajeno guarda en su propia carpeta (el preajuste CINEMA dentro de DxO, de Luminar…).

La carpeta se puede mover a mano (o cambiar de letra el disco): todo se busca a partir de RawFlow.exe y arregla_ia() pone al
día el Python de la IA, y rutas_al_dia() las de los eventos.

(28-dic-2026, el usuario: «que funcione en Mac, que funcione en Windows… en una sola carpeta en el disco que seleccione») En el Mac, lo mismo, con
RawFlow.app en vez de «Programa»:

    <carpeta>/RawFlow.casa, RawFlow.app, Datos/, EVENTOS/, Informes/

La pone su instalador (mac/instalador.py). Se sabe por la marca, junto a la app; una RawFlow de antes, en Aplicaciones y con sus datos en la Biblioteca,
sigue como estaba hasta que se pase el instalador. Fuera quedan el icono del Dock y, si se pide, el aviso al conectar una memoria (los pide macOS ahí) y
la clave de Imagen (en el Llavero, que es donde macOS guarda las claves). Este módulo no importa nada de RawFlow (lo usan todos, también la copia que
lleva la IA local del Mac).
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import threading
import time
import zlib
from collections.abc import Callable
from pathlib import Path

WIN = sys.platform == "win32"
MAC = sys.platform == "darwin"
DATOS = "Datos"
TEMPORAL = "temporal"
# La ficha de RawFlow en «Aplicaciones» (AppId de windows/RawFlow.iss): dice dónde está instalada
FICHA = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{8E0B6D0C-6C1B-4E7B-9B55-5A1F0C7A4D18}_is1"
AJUSTES_VIEJOS = r"Software\RawFlow"
PROGRAMA = ("RawFlow.exe", "_internal")                  # lo que pone el instalador (con sus unins000.*)
APP = "RawFlow.app"                                      # …y en el Mac
SUBE = "Programa"                                        # …dentro de esta (hasta la 5.46, suelto en la carpeta elegida)
MARCA = "RawFlow.casa"
EVENTOS = "EVENTOS"
INFORMES = "Informes"
CATALOGOS = "Catálogos Luminar RawFlow"
_UNINS = re.compile(r"unins\d{3}\.(exe|dat|msg)$", re.I)
# de una vez al abrir RawFlow, sin barra; más que esto (la IA, si está en otro disco) lo trae el instalador
RAPIDO_MB = 300
MARGEN_GB = 2.0
TROZO = 8 << 20
SE_SUMAN = (".log", ".csv", ".jsonl")                    # si están en los dos sitios: lo de antes y luego lo nuevo


# ---------------------------------------------------------------------------------------------------- dónde
def _probando() -> bool:
    return os.environ.get("RAWFLOW_SIN_APPS") == "1" and not os.environ.get("RAWFLOW_DATOS", "").strip()


PRUEBAS = Path(tempfile.gettempdir() if _probando() or not WIN else os.environ.get("TEMP") or tempfile.gettempdir()) \
    / f"RawFlow-pruebas-{os.getpid()}"


def raiz() -> Path | None:
    """La carpeta elegida al instalar. None desde el código, y también en el .exe recién compilado de «dist» (no tiene
    «Datos»: esa carpeta la crea el instalador)."""
    if WIN and getattr(sys, "frozen", False):
        d = Path(sys.executable).parent
        if (d / DATOS).is_dir():                         # (hasta la 5.46: el .exe, suelto en la carpeta. Primero esta: alguien puede
            return d                                     # haberla llamado «Programa» y tener al lado un «Datos» suyo)
        if d.name.lower() == SUBE.lower() and ((d.parent / MARCA).is_file() or (d.parent / DATOS).is_dir()):
            return d.parent
    if MAC and getattr(sys, "frozen", False):
        app = next((p for p in Path(sys.executable).parents if p.suffix == ".app"), None)       # <carpeta>/RawFlow.app/Contents/MacOS/RawFlow
        if app is not None and ((app.parent / MARCA).is_file() or (app.parent / DATOS).is_dir()):       # (alguien puede borrar la marca)
            return app.parent
    return None


_FICHA: list[Path | None] = []


def instalada() -> Path | None:
    """Desde el código (o los guiones de prueba): la RawFlow instalada en este equipo, si ya es de las de una carpeta."""
    if not WIN:
        return None
    if not _FICHA:
        d = None
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, FICHA) as k:
                p = Path(str(winreg.QueryValueEx(k, "InstallLocation")[0]).strip('" '))
            d = p if (p / DATOS).is_dir() else None
        except (OSError, ValueError):
            d = None
        _FICHA.append(d)
    return _FICHA[0]


def nueva() -> bool:
    """¿Todo va en la carpeta elegida? (No: las pruebas y una instalación de antes.)"""
    if not (WIN or MAC) or _probando():
        return False
    return bool(os.environ.get("RAWFLOW_DATOS", "").strip()) or raiz() is not None or instalada() is not None


def _viejos() -> tuple[Path, Path, Path]:
    """Las tres carpetas de antes: (Roaming, Local, «Library» del usuario)."""
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    return (Path(os.environ.get("APPDATA") or home / "AppData/Roaming") / "RawFlow",
            Path(os.environ.get("LOCALAPPDATA") or home / "AppData/Local") / "RawFlow",
            home / "Library/Application Support/RawFlow")


def datos() -> Path:
    """La carpeta de TODO lo que guarda RawFlow. En las pruebas, una temporal de esa ejecución."""
    if _probando():
        return PRUEBAS
    e = os.environ.get("RAWFLOW_DATOS", "").strip()
    if e and (WIN or MAC):
        return Path(e)
    r = raiz() or instalada()
    if r is None and not WIN:
        return Path.home() / "Library/Application Support/RawFlow"
    return r / DATOS if r is not None else _viejos()[0]


def casa() -> Path | None:
    """La carpeta elegida al instalar, también desde el código. None: las pruebas y una instalación de antes."""
    if not nueva():
        return None
    d = datos()
    return d.parent if d.name.lower() == DATOS.lower() else None


def _de_windows(p: Path) -> bool:
    """¿Está dentro de una carpeta escondida o de sistema? JPEGmini rechaza las fotos de ahí («carpeta de una app»; leído en su
    programa el 28-dic-2026: AppData, ProgramData, Archivos de programa y Windows; en el Mac, la Biblioteca, Aplicaciones y Sistema)."""
    d = os.path.normcase(str(p)) + os.sep
    if MAC:
        return any(d.lower().startswith(b.lower() + os.sep) for b in (str(Path.home() / "Library"), "/Library", "/System", "/Applications"))
    base = [os.environ.get(v) for v in ("APPDATA", "LOCALAPPDATA", "ProgramData", "ProgramFiles", "ProgramFiles(x86)", "SystemRoot")]
    base.append(str(Path(os.environ.get("USERPROFILE") or Path.home()) / "AppData"))
    return any(d.startswith(os.path.normcase(b.rstrip("\\/")) + os.sep) for b in base if b)


def _a_la_vista(nombre: str) -> Path | None:
    c = casa()
    return None if c is None or _de_windows(c) else c / nombre


def eventos() -> Path | None:
    """Dónde se crean los eventos. None = en el Escritorio, como antes: una RawFlow instalada en la carpeta escondida que se proponía hasta la 5.46
    (AppData; en el Mac, en Aplicaciones), hasta que se pase a otra: ahí JPEGmini no aceptaría las fotos, ni nadie las encontraría."""
    d = _a_la_vista(EVENTOS)
    if d is not None:
        try:
            d.mkdir(exist_ok=True)
        except OSError:                                  # (no se puede escribir: al crear el evento ya se dice)
            pass
    return d


def informes() -> Path | None:
    """Dónde van los informes para soporte. None = el Escritorio, igual que eventos()."""
    return _a_la_vista(INFORMES)


def catalogos() -> Path:
    """Los catálogos de Luminar de cada evento. (Hasta la 5.46, en Imágenes.)"""
    return datos() / CATALOGOS if nueva() else _imagenes() / CATALOGOS


def _imagenes() -> Path:
    return Path(os.environ.get("USERPROFILE") or Path.home()) / "Pictures"


def grande(nombre: str) -> Path:
    """«IA local», «modelos» o la caché de la Selección. Mientras no se hayan podido traer (otro disco, en uso), donde
    estaban: la Selección nunca se queda sin su IA por una mudanza a medias."""
    if not WIN and not _probando():             # (26-dic-2026) en el Mac salía «~/AppData/Local/RawFlow», una ruta de Windows: los modelos de la IA y
        return datos() / nombre                 # la caché de la Selección acababan en una carpeta suelta de su inicio
    viejo = _viejos()[1] / nombre
    if not nueva():
        return viejo
    d = datos() / nombre
    return d if d.exists() or not viejo.exists() else viejo


def tiempos() -> Path:
    """tiempos.csv: una RawFlow de antes lo guardaba en «Library», como en el Mac, también en Windows."""
    return (datos() if nueva() or _probando() or not WIN else _viejos()[2]) / "tiempos.csv"


def temporal() -> Path:
    """Para lo de usar y tirar. (Antes, %TEMP%.)"""
    if not nueva():
        return Path(tempfile.gettempdir())
    d = datos() / TEMPORAL
    d.mkdir(parents=True, exist_ok=True)
    return d


def _suelta_dll() -> None:
    """PyInstaller le pone a RawFlow.exe «_internal» como carpeta de DLL, y la heredan los programas que abre: Bridge cargaba DLL de ahí, y con
    él abierto el instalador no podía cambiarlas: se cancelaba a medias y dejaba RawFlow roto (9-dic-2026). Se quita solo el momento de
    abrir otro programa, como recomienda PyInstaller."""
    import ctypes
    import subprocess
    k, b = ctypes.windll.kernel32, ctypes.create_unicode_buffer(1024)
    if not k.GetDllDirectoryW(1024, b) or not b.value:
        return
    mia, candado, abre = b.value, threading.Lock(), subprocess.Popen._execute_child

    def abre_limpio(self, *a, **kw):
        with candado:
            k.SetDllDirectoryW(None)
            try:
                return abre(self, *a, **kw)
            finally:
                k.SetDllDirectoryW(mia)
    subprocess.Popen._execute_child = abre_limpio


def preparar() -> None:
    """Al arrancar cualquier RawFlow.exe: lo temporal de Python, dentro. No toca TEMP: lo heredarían DxO, Bridge…"""
    if WIN and getattr(sys, "frozen", False):
        _suelta_dll()
    if nueva():
        try:
            tempfile.tempdir = str(temporal())
        except OSError:
            pass


def entorno(env: dict | None = None) -> dict:
    """El entorno de un ayudante de RawFlow (la IA local, uv…): lo que guarden ellos por su cuenta también se queda dentro.
    Nunca para los programas de otros (CineSlide buscaría sus modelos donde no están)."""
    e = dict(os.environ if env is None else env)
    if nueva():
        t, c = str(temporal()), datos() / "caches"       # (sin acentos: CUDA no los entiende)
        e.update(TEMP=t, TMP=t, TMPDIR=t, HF_HOME=str(c / "huggingface"), TORCH_HOME=str(c / "torch"), XDG_CACHE_HOME=str(c),
                 CUDA_CACHE_PATH=str(c / "cuda"), MPLCONFIGDIR=str(c / "matplotlib"), UV_NO_CONFIG="1")
        if MAC:                                          # (28-dic-2026) corren con el Python de la IA, no con la app: allí no hay de dónde deducir
            e["RAWFLOW_DATOS"] = str(datos())            # la carpeta (en Windows la dice el registro: instalada())
    return e


def limpia_temporal(dias: float = 3.0) -> None:
    """Lo temporal que quedó de otro día (RawFlow se cerró de golpe, un ayudante se cayó), fuera."""
    if not nueva():
        return
    antes = time.time() - dias * 86400
    try:
        for p in temporal().iterdir():
            try:
                if p.stat().st_mtime < antes:
                    _borra(p)
            except OSError:
                pass
    except OSError:
        pass


# ---------------------------------------------------------------------------------------------------- mover sin perder nada
class Parar(RuntimeError):
    """Se pidió parar la mudanza: lo ya traído queda traído; lo demás, donde estaba."""


def _enlace(p) -> bool:
    return os.path.islink(p) or getattr(os.path, "isjunction", lambda q: False)(p)


def _borra(p: Path) -> None:
    """Un archivo o una carpeta entera (sin entrar en los enlaces a otras carpetas), aunque tenga archivos de solo lectura."""
    def suelta(fn, ruta, exc):
        os.chmod(ruta, 0o700)
        fn(ruta)
    if _enlace(p):
        os.rmdir(p) if os.path.isdir(p) else os.unlink(p)
    elif p.is_dir():
        shutil.rmtree(p, onexc=suelta)
    else:
        try:
            p.unlink()
        except PermissionError:
            os.chmod(p, 0o600)
            p.unlink()


def _arbol(d: Path) -> tuple[list[tuple[Path, int]], list[Path]]:
    """([(archivo, bytes)], [enlaces]) de una carpeta, con rutas relativas y sin seguir los enlaces."""
    archivos: list[tuple[Path, int]] = []
    enlaces: list[Path] = []
    pila = [d]
    while pila:
        with os.scandir(pila.pop()) as it:
            for e in it:
                if _enlace(e.path):
                    enlaces.append(Path(e.path).relative_to(d))
                elif e.is_dir(follow_symlinks=False):
                    pila.append(Path(e.path))
                else:
                    archivos.append((Path(e.path).relative_to(d), e.stat(follow_symlinks=False).st_size))
    return archivos, enlaces


def tamano(p: Path) -> int:
    try:
        if _enlace(p):
            return 0
        return sum(n for _, n in _arbol(p)[0]) if p.is_dir() else p.stat().st_size
    except OSError:
        return 0


def _mueve_enlace(de: Path, a: Path, quita: bool = True) -> None:
    """Un enlace a otra carpeta (alguien puso los modelos en otro disco así) se hace igual en el sitio nuevo; uno relativo, de
    los que usa Hugging Face, tal cual. El del Python de la IA, que apunta a la carpeta vieja, lo rehace arregla_ia()."""
    a.parent.mkdir(parents=True, exist_ok=True)
    if not os.path.lexists(a):
        ruta, fin = os.readlink(de), os.path.realpath(de)
        try:
            if WIN and os.path.isabs(ruta) and os.path.isdir(fin):
                import _winapi
                _winapi.CreateJunction(fin, str(a))
            else:
                os.symlink(ruta, a, target_is_directory=os.path.isdir(fin))
        except (OSError, ImportError):                   # (sin permiso para hacer enlaces: lo que hay al otro lado)
            if os.path.isfile(fin):
                shutil.copy2(fin, a)
            elif not os.path.isdir(fin):
                pass                                     # (no llevaba a ningún sitio)
            else:
                raise
    if quita:
        _borra(de)


def _disco(p: Path):
    """De qué disco es (el de su primera carpeta que exista)."""
    while not p.exists() and p.parent != p:
        p = p.parent
    return os.stat(p).st_dev


def _suma(p: Path) -> int:
    n = 0
    with open(p, "rb") as f:
        while b := f.read(TROZO):
            n = zlib.crc32(b, n)
    return n


def _copia_archivo(de: Path, a: Path, avance: Callable[[int], None]) -> None:
    """Copia, vuelve a leer lo escrito y lo compara; hasta entonces no lleva su nombre."""
    st = de.stat()
    if a.is_file() and a.stat().st_size == st.st_size and abs(a.stat().st_mtime - st.st_mtime) < 2:
        avance(st.st_size)                               # (ya se trajo antes de que se cortara)
        return
    a.parent.mkdir(parents=True, exist_ok=True)
    tmp = a.with_name(a.name + ".trayendo")
    try:
        n = 0
        with open(de, "rb") as f, open(tmp, "wb") as g:
            while b := f.read(TROZO):
                n = zlib.crc32(b, n)
                g.write(b)
                avance(len(b))
        if tmp.stat().st_size != st.st_size or _suma(tmp) != n:
            raise OSError(f"«{de.name}» no se copió bien")
        os.utime(tmp, (st.st_atime, st.st_mtime))
        if not WIN:
            os.chmod(tmp, st.st_mode & 0o7777)           # (en el Mac, el Python de la IA tiene que seguir siendo un programa)
        os.replace(tmp, a)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _copia_carpeta(de: Path, a: Path, avance: Callable[[int], None]) -> None:
    from concurrent.futures.thread import ThreadPoolExecutor
    archivos, enlaces = _arbol(de)
    lista = sorted(archivos, key=lambda x: -x[1])               # los grandes primero, uno por hilo
    a.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(8, thread_name_prefix="mudanza") as ex:
        futs = [ex.submit(_copia_archivo, de / r, a / r, avance) for r, _ in lista]
        try:
            for f in futs:
                f.result()
        except BaseException:
            for f in futs:
                f.cancel()
            raise
    falta = [r for r, n in lista if not (a / r).is_file() or (a / r).stat().st_size != n]
    if falta:
        raise OSError(f"faltan {len(falta)} archivos de «{de.name}» ({falta[0]})")
    for r in enlaces:
        _mueve_enlace(de / r, a / r, quita=False)


def _iguales(x: Path, y: Path) -> bool:
    return x.is_file() and y.is_file() and x.stat().st_size == y.stat().st_size and _suma(x) == _suma(y)


def _mueve(de: Path, a: Path, avance: Callable[[int], None]) -> None:
    """Un archivo o una carpeta, a su sitio nuevo. Si allí ya hay algo con ese nombre se juntan: nunca se pierde nada."""
    if _enlace(de):
        _mueve_enlace(de, a)
        return
    if a.name == "IA local" and (a / "python" / ".listo").is_file():
        _borra(de)                                       # ya hay un motor entero: mezclar dos lo rompería
        return
    if not os.path.lexists(a):
        a.parent.mkdir(parents=True, exist_ok=True)
        if _disco(de) == _disco(a.parent):
            os.rename(de, a)
            return
        if de.is_dir():
            medias = a.with_name(a.name + ".trayendo")   # (con su nombre, solo cuando está entera)
            _copia_carpeta(de, medias, avance)
            os.rename(medias, a)
        else:
            _copia_archivo(de, a, avance)
        _borra(de)
        return
    if de.is_dir() and a.is_dir():
        for h in list(de.iterdir()):
            _mueve(h, a / h.name, avance)
        de.rmdir()
        return
    if _iguales(de, a):
        avance(de.stat().st_size)
        _borra(de)
        return
    if de.is_file() and a.is_file() and a.suffix.lower() in SE_SUMAN:
        tmp = a.with_name(a.name + ".trayendo")
        x, y = de.read_bytes(), a.read_bytes()
        if a.suffix.lower() == ".csv" and y.split(b"\n", 1)[0].strip() == x.split(b"\n", 1)[0].strip():
            y = y.split(b"\n", 1)[1] if b"\n" in y else b""             # (la cabecera, una sola vez)
        tmp.write_bytes(x + (b"" if not x or x.endswith(b"\n") else b"\n") + y)
        os.replace(tmp, a)
        avance(len(x))
        _borra(de)
        return
    if de.name in (*DEL_SISTEMA, PENDIENTE) and de.is_file():      # (lo del Finder y el Explorador no es de nadie; lo que a la anterior le
        # faltaba por traer ya está en el apunte de esta: ver traer)
        avance(de.stat().st_size)
        _borra(de)
        return
    otro, i = a.with_name(f"{a.stem} (de antes){a.suffix}"), 2
    while os.path.lexists(otro):
        otro, i = a.with_name(f"{a.stem} (de antes {i}){a.suffix}"), i + 1
    _mueve(de, otro, avance)


# ---------------------------------------------------------------------------------------------------- traer lo de antes
def _suyo(p: Path) -> bool:
    """¿Es de RawFlow y hay que traerlo? (Se puede instalar en la propia carpeta de antes: el programa no se mueve.)"""
    d = os.path.normcase(str(datos()))
    aqui = os.path.normcase(str(p))
    if aqui == d or d.startswith(aqui + os.sep):         # (la carpeta nueva, o una que la contiene)
        return False
    # (30-dic-2026, auditoría) lo de una RawFlow instalada ahí nunca es un dato suelto, tampoco si es otra (sus datos ya van en la lista, uno a uno): con
    # la de antes en %LOCALAPPDATA%\RawFlow, junto a los datos viejos, su .exe y su «_internal» (600 MB) acababan dentro de «Datos»
    return not (p.name in (*PROGRAMA, APP, SUBE, MARCA, DATOS, EVENTOS, INFORMES) or _UNINS.match(p.name))


def _copias_en_otros() -> list[tuple[Path, Path]]:
    """Las copias de seguridad que RawFlow dejaba dentro de las carpetas de DxO y de JPEGmini."""
    roam, loc, _ = (p.parent for p in _viejos())
    a = datos() / "preajustes_respaldo"
    out = [(p, a / "dxo_antes_de_RawFlow.json") for raiz_ in (loc, roam) if (raiz_ / "DxO_Labs").is_dir()
           for p in (raiz_ / "DxO_Labs").glob("*/ProcessingPresets.backup-antes-de-RawFlow.json")]
    p = roam / "JPEGmini Pro 5" / "presets.json.rawflow"
    return out + ([(p, a / "jpegmini_antes_de_RawFlow.json")] if p.is_file() else [])


def _origenes(desde: Path | None = None) -> list[tuple[Path, Path]]:
    """[(dónde está, dónde va)] de todo lo que queda fuera. `desde`: la carpeta de otra instalación (se cambió de disco)."""
    out: list[tuple[Path, Path]] = []
    roam, loc, lib = _viejos()
    bases = [roam, lib, loc] if WIN else [lib]
    if desde is not None and (desde / DATOS).is_dir():
        bases.insert(0, desde / DATOS)
    for base in bases:
        try:
            out += [(p, datos() / p.name) for p in sorted(base.iterdir()) if _suyo(p)] if base.is_dir() else []
        except OSError:
            pass
    t = Path(os.environ.get("TEMP") or loc.parent / "Temp")
    if WIN and (t / "RawFlow-instaladores").is_dir():
        out.append((t / "RawFlow-instaladores", datos() / "instaladores"))
    if (_imagenes() / CATALOGOS).is_dir():
        out.append((_imagenes() / CATALOGOS, catalogos()))
    return _eventos_de(desde) + out + (_copias_en_otros() if WIN else [])


def _eventos_de(desde: Path | None) -> list[tuple[Path, Path]]:
    """Los eventos y los informes de la carpeta anterior: también se mudan, cada uno entero (lo suelto que hubiera ahí, también)."""
    out: list[tuple[Path, Path]] = []
    for nombre, a in ((EVENTOS, eventos()), (INFORMES, informes())) if desde is not None else ():
        try:
            if a is not None and os.path.normcase(str(desde / nombre)) != os.path.normcase(str(a)) and (desde / nombre).is_dir():
                out += [(p, a / p.name) for p in sorted((desde / nombre).iterdir())]
        except OSError:
            pass
    return out


_DE_TEMP = ("RawFlow-actualizacion", "RawFlow calentar Bridge", "rawflow_gemma*", "rawflow_uv_*", "rawflow-clip-*.txt",
            "rawflow-etiquetas-*", "rawflow-nivelar-*", "rawflow-telemetria-*.ps1", "rawflow-limpiar-*.reg", "rawflow_fin.wav",
            "rawflow_ia_mac.log", "DxO-BatchFile-RawFlow-*")


def _registros_del_instalador(t: Path) -> None:
    """Inno Setup deja en %TEMP% un «Setup Log 2026-12-24 #001.txt» cada vez que se abre un instalador. El de la última instalación de
    RawFlow se guarda con sus registros y los demás suyos se borran; los de otros programas, ni tocarlos (cada uno dice de qué .exe es)."""
    suyo = re.compile(r"Original Setup EXE: [^\r\n]*\\RawFlow [\d.]+ para Windows \(Instalador\)\.exe", re.I).search
    guardado = datos() / "instalacion.log"
    for p in sorted(t.glob("Setup Log *.txt"), key=lambda p: p.name):
        try:
            texto = p.read_text(encoding="utf-8-sig", errors="replace")
            if not suyo(texto[:2000]):
                continue
            fecha = p.stat().st_mtime
            if "Starting the installation process" in texto and (not guardado.exists() or guardado.stat().st_mtime < fecha):
                guardado.write_text(texto, encoding="utf-8-sig")
                os.utime(guardado, (fecha, fecha))
            p.unlink()
        except OSError:                                  # (el instalador aún lo tiene abierto: la próxima vez)
            pass


def _limpia_temp_viejo() -> None:
    """Lo que RawFlow dejaba en %TEMP% (solo sus nombres exactos): no hace falta en ningún sitio."""
    t = Path(os.environ.get("TEMP") or _viejos()[1].parent / "Temp")
    if WIN and t.is_dir():
        _registros_del_instalador(t)
    suyo = re.compile("|".join(re.escape(x).replace(r"\*", ".*") for x in _DE_TEMP), re.I).fullmatch
    for n in os.listdir(t) if t.is_dir() else []:
        if suyo(n):
            try:
                _borra(t / n)
            except OSError:
                pass


def _clave_vieja() -> str:
    return os.environ.get("RAWFLOW_AJUSTES_VIEJOS", "").strip() or AJUSTES_VIEJOS         # (otra, en las pruebas)


def _borra_clave(k: str) -> None:
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, k, 0, winreg.KEY_READ) as h:
        hijas = [winreg.EnumKey(h, i) for i in range(winreg.QueryInfoKey(h)[0])]
    for x in hijas:
        _borra_clave(k + "\\" + x)
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, k)


def traer_ajustes() -> int:
    """Los ajustes, del registro de Windows a Datos\\ajustes.ini. Se vuelven a leer antes de quitarlos del registro."""
    from PySide6.QtCore import QSettings
    k = _clave_vieja()
    if not WIN and os.environ.get("RAWFLOW_AJUSTES_VIEJOS") == "no":                  # (las pruebas)
        return 0
    viejo = QSettings("HKEY_CURRENT_USER\\" + k + "\\RawFlow", QSettings.Format.NativeFormat) if WIN else QSettings("RawFlow", "RawFlow")
    viejo.setFallbacksEnabled(False)
    claves = viejo.allKeys()
    if claves:
        datos().mkdir(parents=True, exist_ok=True)
        f = str(datos() / "ajustes.ini")
        s = QSettings(f, QSettings.Format.IniFormat)
        ya = set(s.allKeys())                            # (lo que ya cambiaste en la nueva manda)
        for x in claves:
            if x not in ya:
                s.setValue(x, viejo.value(x))
        s.sync()
        del s
        otra = QSettings(f, QSettings.Format.IniFormat)
        falta = [x for x in claves if not otra.contains(x)]
        if otra.status() != QSettings.Status.NoError or falta:
            raise OSError(f"no se pudieron guardar los ajustes en «{f}» ({len(falta)} sin guardar)")
    if not WIN:                                          # (las preferencias de macOS, vacías: ya están en la carpeta)
        viejo.clear()
        viejo.sync()
        del viejo
        if MAC:                                          # (31-dic-2026) y el archivo vacío que quedaba en la Biblioteca
            import subprocess
            subprocess.run(["/usr/bin/defaults", "delete", "com.rawflow.RawFlow"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20, check=False)
        return len(claves)
    del viejo
    try:
        _borra_clave(k)
    except OSError:                                      # (no hay clave: nunca se usó una RawFlow de antes)
        pass
    return len(claves)


def _python_base(ia: Path, nombre: str) -> Path | None:
    """La carpeta de verdad del Python de la IA («cpython-3.15.3-…»), a partir de su nombre o del de su enlace («cpython-3.15-…»)."""
    d = ia / "pythons"
    m = re.match(r"cpython-(\d+\.\d+)(?:\.\d+)?(\D.*)?$", nombre)
    if not m or not d.is_dir():
        return None
    hay = [p for p in d.iterdir() if not _enlace(p) and (p / "python.exe").is_file()
           and re.match(rf"cpython-{re.escape(m[1])}\.\d+", p.name)]
    return next((p for p in hay if p.name == nombre), None) or max(
        hay, key=lambda p: [int(x) for x in re.findall(r"\d+", p.name.split("-")[1])], default=None)


def _pon(p: Path, datos_: bytes) -> None:
    """Escribe un archivo entero o nada."""
    tmp = p.with_name(p.name + ".nuevo")
    tmp.write_bytes(datos_)
    os.replace(tmp, p)


def _enlace_corto(ia: Path, base: Path) -> None:
    """«cpython-3.15-…» → «cpython-3.15.3-…»: lo usa uv al actualizar el motor. Sin él la IA funciona igual."""
    corto = ia / "pythons" / re.sub(r"^(cpython-\d+\.\d+)\.\d+", r"\1", base.name)
    if corto == base or (os.path.lexists(corto) and not _enlace(corto)):
        return
    try:
        if os.path.exists(corto) and os.path.samefile(corto, base):
            return
        import _winapi
        if os.path.lexists(corto):
            os.rmdir(corto)                              # (el enlace, no lo que hay detrás)
        _winapi.CreateJunction(str(base), str(corto))
    except (OSError, ImportError):
        pass


def arregla_ia(ia: Path | None = None) -> bool:
    """El Python de la IA local, tras cambiar de carpeta o de disco. True = queda bien (o no hay IA).

    Lleva su ruta escrita en dos sitios: «home», en pyvenv.cfg, y por dentro de su python.exe (el lanzador de uv). El lanzador
    se cambia por el que trae el propio Python, que solo mira pyvenv.cfg. Medido el 24-dic-2026 con la IA de este equipo
    copiada de C: a E: carga PyTorch, ve la tarjeta y no abre ni un archivo del sitio viejo."""
    ia = datos() / "IA local" if ia is None else ia
    cfg = ia / "python" / "pyvenv.cfg"
    if MAC and cfg.is_file():
        return _arregla_ia_mac(ia, cfg)
    if not WIN or not cfg.is_file():
        return True
    try:
        txt = cfg.read_text(encoding="utf-8")
        m = re.search(r"(?m)^home[ \t]*=[ \t]*(.+?)[ \t]*$", txt)
        if m is None:
            return False
        base = _python_base(ia, re.split(r"[\\/]", m[1])[-1])
        if base is None:
            return Path(m[1]).is_dir()                   # (un Python de fuera: no es el que pone RawFlow)
        if os.path.normcase(m[1]) != os.path.normcase(str(base)):
            _pon(cfg, (txt[:m.start()] + f"home = {base}" + txt[m.end():]).encode("utf-8"))
        nt = base / "Lib" / "venv" / "scripts" / "nt"
        for exe, suyos in (("python.exe", ("venvlauncher.exe", "python.exe")), ("pythonw.exe", ("venvwlauncher.exe", "pythonw.exe"))):
            p = ia / "python" / "Scripts" / exe
            if p.is_file() and b"uv trampoline" in p.read_bytes():
                _pon(p, next(nt / n for n in suyos if (nt / n).is_file()).read_bytes())
        _enlace_corto(ia, base)
        return True
    except (OSError, StopIteration):
        return False


def _arregla_ia_mac(ia: Path, cfg: Path) -> bool:
    """En el Mac la ruta va en «home» y en el enlace «python/bin/python» → …/pythons/cpython-3.14…/bin/python3.14."""
    try:
        txt = cfg.read_text(encoding="utf-8")
        m = re.search(r"(?m)^home[ \t]*=[ \t]*(.+?)[ \t]*$", txt)
        if m is None:
            return False
        viejo = Path(m[1])                               # …/pythons/cpython-3.14-macos-aarch64-none/bin
        base = ia / "pythons" / viejo.parent.name / "bin"
        if not base.is_dir():
            ver = re.match(r"cpython-\d+\.\d+", viejo.parent.name)
            base = next((d / "bin" for d in sorted((ia / "pythons").glob(f"{ver[0]}*"), reverse=True) if (d / "bin").is_dir()), base) if ver else base
        if not base.is_dir():
            return viejo.is_dir()                        # (un Python de fuera: no es el que pone RawFlow)
        if str(viejo) != str(base):
            _pon(cfg, (txt[:m.start()] + f"home = {base}" + txt[m.end():]).encode("utf-8"))
        for p in (ia / "python/bin").iterdir():
            if p.is_symlink() and os.path.isabs(os.readlink(p)) and not os.path.exists(p):
                bueno = base / os.path.basename(os.readlink(p))
                if bueno.exists():
                    p.unlink()
                    p.symlink_to(bueno)
        return True
    except OSError:
        return False


def arranca_ia(ia: Path | None = None) -> bool:
    """¿El Python de la IA arranca desde donde está ahora? (True si no hay IA.)"""
    import subprocess
    ia = datos() / "IA local" if ia is None else ia
    py = ia / "python" / "Scripts" / "python.exe" if WIN else ia / "python/bin/python3"
    if not os.path.lexists(py):
        return True
    try:
        r = subprocess.run([str(py), "-I", "-c", "import sys, json; print(sys.base_prefix)"], capture_output=True, timeout=90,
                           env=entorno(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        dentro = os.path.normcase(os.path.realpath(r.stdout.decode("utf-8", "replace").strip())).startswith(os.path.normcase(os.path.realpath(ia)))
        return r.returncode == 0 and dentro
    except (OSError, subprocess.SubprocessError):
        return False


DEL_SISTEMA = (".DS_Store", ".localized", "desktop.ini", "Thumbs.db")          # lo que macOS y Windows dejan solos en una carpeta que se abrió


def _quita_vacia(d: Path) -> None:
    """La carpeta, si no le queda nada; lo que deja el propio sistema no cuenta. (31-dic-2026, Mac de verdad: tras abrirla en el Finder, la de
    antes se quedaba para siempre, vacía y con su «.DS_Store».) OSError si hay algo más."""
    dentro = list(d.iterdir())
    if dentro and all(x.name in DEL_SISTEMA and x.is_file() and not x.is_symlink() for x in dentro):
        for x in dentro:
            x.unlink()
    d.rmdir()


def _quita_programa(vieja: Path) -> None:
    """Se eligió otra carpeta: el programa de la anterior, fuera. Solo sus archivos; la carpeta, si se queda vacía."""
    r = raiz()
    if MAC:
        if r is None or os.path.realpath(vieja) == os.path.realpath(r) or not (vieja / MARCA).is_file():
            return
        for p in (vieja / APP, vieja / MARCA):
            if p.exists():
                _borra(p)
        for d in (vieja / DATOS / TEMPORAL, vieja / DATOS, vieja / EVENTOS, vieja / INFORMES, vieja):
            try:
                _quita_vacia(d)
            except OSError:
                pass
        return
    prog = next((d for d in (vieja / SUBE, vieja) if (d / PROGRAMA[0]).is_file()                 # (suelto, hasta la 5.46; o a medio quitar)
                 or (vieja / MARCA).is_file() and (d / PROGRAMA[1]).is_dir()), vieja if (vieja / MARCA).is_file() else None)
    if prog is None or r is None or os.path.normcase(str(vieja)) == os.path.normcase(str(r)):
        return
    for p in [p for p in prog.iterdir() if _UNINS.match(p.name)] + [prog / n for n in reversed(PROGRAMA)] + [vieja / MARCA]:    # (la marca, la última)
        if p.exists():
            _borra(p)
    for d in (vieja / SUBE, vieja / DATOS / TEMPORAL, vieja / DATOS, vieja / EVENTOS, vieja / INFORMES, vieja):
        try:
            _quita_vacia(d)
        except OSError:
            pass


PENDIENTE = "mudanza_pendiente.txt"                      # en Datos: la carpeta anterior (o las anteriores), si no se pudo traer todo de ella
APUNTE = "casa.txt"                                      # en Datos: la carpeta donde estaba RawFlow la última vez que se abrió


def _ruta_nueva(v, antes: str, ahora: str):
    """El mismo dato (texto, lista, diccionario o un JSON dentro de un texto) con las rutas de la carpeta de antes cambiadas a la de
    ahora: solo las que de verdad están ya en la nueva."""
    import json
    if isinstance(v, dict):
        return {k: _ruta_nueva(x, antes, ahora) for k, x in v.items()}
    if isinstance(v, list):
        return [_ruta_nueva(x, antes, ahora) for x in v]
    if not isinstance(v, str) or not v:
        return v
    if v[0] in "[{":
        try:
            d = json.loads(v)
        except ValueError:
            return v
        n = _ruta_nueva(d, antes, ahora)
        return v if n == d else json.dumps(n, ensure_ascii=False)
    x = v.replace("/", "\\") if WIN else v
    if x.lower().startswith(antes.lower() + os.sep):
        otra = ahora + x[len(antes):]
        if os.path.exists(otra):
            return otra
    return v


def rutas_al_dia(antes: Path | None = None) -> int:
    """La carpeta cambió de sitio (con el instalador, a mano, o su disco de letra) y los eventos con ella: lo que RawFlow apunta de
    ellos —los que quedaron a medias, la cola, el historial— pasa a decir dónde están ahora. Devuelve cuántos archivos cambió."""
    import json
    c = casa()
    if c is None:
        return 0
    apunte = datos() / APUNTE
    if antes is None:
        try:
            antes = Path(apunte.read_text(encoding="utf-8").strip() or str(c))
        except (OSError, UnicodeDecodeError):
            antes = c
    n, a, b = 0, str(antes).rstrip("\\/"), str(c).rstrip("\\/")
    if os.path.normcase(a) != os.path.normcase(b):
        for nombre in ("cola.json", "historial.json"):
            f = datos() / nombre
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                otro = _ruta_nueva(d, a, b)
                if otro != d:
                    _pon(f, json.dumps(otro, ensure_ascii=False).encode("utf-8"))
                    n += 1
            except (OSError, ValueError):                # (no hay, o está dañado: quien lo lee ya sabe qué hacer)
                pass
        if (datos() / "ajustes.ini").is_file():
            from PySide6.QtCore import QSettings
            s = QSettings(str(datos() / "ajustes.ini"), QSettings.Format.IniFormat)
            cambios = 0
            for k in s.allKeys():
                v = s.value(k)
                otro = _ruta_nueva(v, a, b) if isinstance(v, str) else v
                if otro != v:
                    s.setValue(k, otro)
                    cambios += 1
            s.sync()
            n += bool(cambios)
    if not apunte.is_file() or os.path.normcase(a) != os.path.normcase(b):
        try:
            _pon(apunte, b.encode("utf-8"))
        except OSError:
            pass
    return n


class Resultado:
    """Qué pasó con la mudanza: lo traído, los bytes que siguen fuera y por qué."""

    def __init__(self):
        self.traidos: list[str] = []
        self.fallos: list[str] = []
        self.quedan = 0

    def texto(self) -> str:
        return "; ".join(self.fallos[:3])


def _sin_conectar(d: Path) -> bool:
    """¿Está en un disco que ahora no está puesto? (Uno externo: la carpeta seguirá ahí cuando vuelva.)"""
    disco = Path(*d.parts[:3]) if MAC and d.parts[1:2] == ("Volumes",) else Path(d.anchor or ".")
    return not disco.exists()


def _apunta_pendientes(ds: list[Path]) -> None:
    f = datos() / PENDIENTE
    try:
        _pon(f, "\n".join(map(str, ds)).encode("utf-8")) if ds else f.unlink(missing_ok=True)
    except OSError:
        pass


def _pendientes(d: Path) -> list[Path]:
    """Las carpetas de las que esa «Datos» aún tenía algo por traer."""
    try:
        return [Path(x.strip()) for x in (d / PENDIENTE).read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, UnicodeDecodeError):
        return []


def _gb(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB"


def traer(avance: Callable[[float, str], None] = lambda f, t: None, desde: Path | None = None, rapido: bool = False,
          parar: Callable[[], bool] = lambda: False) -> Resultado:
    """Trae a la carpeta elegida todo lo que quede fuera. Nunca lanza: lo que no se pueda (en uso, sin sitio) se queda donde
    estaba y se dice en el resultado. `rapido`: al abrir RawFlow, solo lo que es instantáneo."""
    r = Resultado()
    if not nueva():
        return r
    try:
        datos().mkdir(parents=True, exist_ok=True)
    except OSError as e:
        r.fallos.append(f"no se puede escribir en «{datos()}» ({e.strerror or e})")
        return r
    # (28-dic-2026) lo que no se pudo traer de la carpeta anterior (algo abierto, sin sitio) se vuelve a intentar: Windows ya solo sabe de la nueva
    # (30-dic-2026, auditoría) y lo que a la anterior le faltaba de la suya: al mudarse dos veces seguidas, un evento que se quedó en la primera no se
    # volvía a buscar nunca
    vistas = {os.path.normcase(str(casa() or datos()))}
    antes: list[Path] = []
    fuera: list[Path] = []                               # (su disco no está puesto: otra vez será. Se olvidaban)
    for d in [*([desde] if desde is not None else []), *_pendientes(datos()), *(_pendientes(desde / DATOS) if desde is not None else [])]:
        if os.path.normcase(str(d)) not in vistas:
            vistas.add(os.path.normcase(str(d)))
            (antes if d.is_dir() else fuera if _sin_conectar(d) else []).append(d)
    if antes:                                            # antes de mover nada: con un corte de luz a mitad, lo que aún estaba en la carpeta anterior
        _apunta_pendientes(antes + fuera)                # (los eventos también) no lo volvía a buscar nadie
    lista = list(dict(x for d in antes or [None] for x in _origenes(d)).items())
    aqui = _disco(datos())
    pesan = {de: tamano(de) if _disco(de) != aqui else 0 for de, _ in lista}     # (en el mismo disco no se copia nada)
    lejos = sum(pesan.values())
    libre = shutil.disk_usage(datos()).free
    if rapido:                                           # al abrir: lo grande de otro disco es cosa del instalador
        r.quedan = sum(n for n in pesan.values() if n >= RAPIDO_MB * 1e6)
        lista = [x for x in lista if pesan[x[0]] < RAPIDO_MB * 1e6]
    elif lejos and libre < lejos + MARGEN_GB * 1e9:
        r.fallos.append(f"hacen falta {_gb(lejos + MARGEN_GB * 1e9)} libres en {datos().drive or "ese disco"} y hay {_gb(libre)}")
        r.quedan = lejos
        lista = [x for x in lista if not pesan[x[0]]]
    total = max(1, sum(pesan[de] for de, _ in lista))
    hecho, candado, ultimo, empezo = [0], threading.Lock(), [0.0], time.monotonic()

    def dice(h: int) -> str:                             # (31-dic-2026: decía «7.8 GB de 25.1 GB», sin decir qué hacía ni cuánto quedaba)
        s = time.monotonic() - empezo
        falta = (total - h) * s / h if s > 5 and 0 < h < total else 0
        return f"Trayendo lo tuyo · {_gb(min(h, total))} de {_gb(total)}" + (f" · quedan unos {falta / 60:.0f} min" if falta >= 90 else " · casi está" if falta else "")

    def suma(n: int) -> None:
        if parar():
            raise Parar("se paró")
        with candado:
            hecho[0] += n
            if time.monotonic() - ultimo[0] > 0.15:
                ultimo[0] = time.monotonic()
                avance(min(1.0, hecho[0] / total), dice(hecho[0]))
    for de, a in lista:
        try:
            for i in range(1 if rapido else 8):          # (un ayudante que aún se está cerrando la tiene cogida un momento)
                try:
                    _mueve(de, a, suma)
                    break
                except PermissionError:
                    if i == (0 if rapido else 7):
                        raise
                    time.sleep(1)
            r.traidos.append(de.name)
        except Parar:
            r.fallos.append("se paró a mitad")
            r.quedan += tamano(de)
            break
        except Exception as e:  # noqa: BLE001  (en uso, sin permiso…: sigue donde estaba)
            r.fallos.append(f"«{de.name}»: {getattr(e, 'strerror', None) or e}")
            r.quedan += tamano(de)
    for paso in (traer_ajustes, _traer_cuentas, _limpia_temp_viejo, *(lambda d=d: rutas_al_dia(d) for d in antes or [None])):
        try:
            paso()
        except Exception as e:  # noqa: BLE001
            r.fallos.append(str(e)[:160])
    for d in _viejos():                                  # las carpetas de antes, si se quedaron vacías
        _quita_vacias(d)
    if not arregla_ia() or ("IA local" in r.traidos and not arranca_ia()):
        r.fallos.append("la IA local está en su carpeta, pero su Python no arranca")
    for d in antes if not r.quedan else ():
        try:
            _quita_programa(d)
        except OSError as e:
            r.fallos.append(f"el programa anterior sigue en «{d}» ({e.strerror or e}): puedes borrarlo a mano")
    if antes and not (r.quedan or r.fallos or fuera):    # ya está todo: las copias que un corte dejara a medias («Boda.trayendo») sobran
        for x in [*datos().glob("*.trayendo"), *(eventos() or datos()).glob("*.trayendo")]:
            try:
                _borra(x)
            except OSError:
                pass
    _apunta_pendientes((antes if r.quedan else []) + fuera)
    avance(1.0, "")
    return r


def _quita_vacias(d: Path) -> None:
    """La carpeta «RawFlow» de antes y, en «Library\\Application Support», también las de encima, solo si están vacías."""
    try:
        _quita_vacia(d)
        if d.parent.name == "Application Support":
            d.parent.rmdir()
            d.parent.parent.rmdir()
    except OSError:
        pass


def es_su_disco(raiz_: str) -> bool:
    """¿Es el disco donde está RawFlow? (28-dic-2026) Instalada en uno externo, no es una memoria de la cámara: ni se lee ni se expulsa."""
    c = casa()
    try:
        return c is not None and os.stat(raiz_).st_dev == os.stat(c).st_dev
    except OSError:
        return False


def _traer_cuentas() -> None:
    from rawflow.gestor import cuentas
    cuentas.traer()


def al_abrir() -> Resultado:
    """Al abrir RawFlow, antes que nada: lo que quede de una versión de antes, adentro, y la IA lista si se movió la carpeta.
    Nunca impide abrir."""
    r = Resultado()
    if raiz() is None:
        return r
    try:
        r = traer(rapido=True)
        limpia_temporal()
    except Exception as e:  # noqa: BLE001
        r.fallos.append(str(e)[:160])
    return r


# ---------------------------------------------------------------------------------------------------- lo que llama el instalador
def mudar(argv: list[str]) -> int:
    """RawFlow.exe --mudar [--desde <carpeta anterior>] [--avance <archivo>]: 0 = todo dentro; 1 = queda algo fuera. En el
    archivo, «porcentaje|texto» mientras trabaja y «fin|texto» al acabar (en ANSI: así lo lee Inno Setup)."""
    def tras(x: str) -> str:
        return argv[argv.index(x) + 1] if x in argv and argv.index(x) + 1 < len(argv) else ""
    f = tras("--avance")
    ansi = "mbcs" if WIN else "utf-8"                    # (Inno Setup lo lee en ANSI)

    def escribe(t: str) -> None:
        if f:
            try:
                with open(f + ".tmp", "w", encoding=ansi, errors="replace") as h:
                    h.write(t)
                os.replace(f + ".tmp", f)
            except OSError:                              # (el instalador lo está leyendo: la próxima)
                pass
    if "--prueba" in argv and not os.environ.get("RAWFLOW_AJUSTES_VIEJOS"):       # el instalador de prueba, sin carpetas de mentira
        escribe("fin|prueba sin carpetas de mentira: no se toca nada")
        return 1
    vieja = tras("--desde").rstrip("\\/")
    r = traer(lambda p, t: escribe(f"{p * 1000:.0f}|{t}"), Path(vieja) if vieja else None,
              parar=(lambda: os.path.exists(f + ".parar")) if f else (lambda: False))
    for _ in range(20):                                  # (el último sí tiene que llegar)
        escribe("fin|" + ("" if not r.fallos else r.texto()))
        try:
            if not f or open(f, encoding=ansi, errors="replace").read().startswith("fin|"):
                break
        except OSError:
            pass
        time.sleep(0.1)
    try:
        with open(datos() / "mudanza.log", "a", encoding="utf-8") as h:
            h.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + f"a {datos()} · traído: {', '.join(r.traidos) or 'nada'}"
                    + (f" · QUEDA FUERA ({_gb(r.quedan)}): {r.texto()}" if r.fallos or r.quedan else "") + "\n")
    except OSError:
        pass
    return 1 if r.fallos or r.quedan else 0
