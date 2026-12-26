r"""Dónde vive RawFlow en Windows: UNA carpeta, la que se elige al instalar, en el disco que sea.

(24-dic-2026, el usuario: «necesito que el instalador seleccione dónde se va a instalar todo, sin excepción, que no salga
nada de esa carpeta que escoja, o disco diferente»)

    <carpeta>\RawFlow.exe, _internal\      el programa (lo pone el instalador)
    <carpeta>\Datos\                       todo lo demás: ajustes.ini, registros, historial, diagnóstico, cuentas (cifradas),
                                           la IA local y sus modelos (25 GB), instaladores bajados…
    <carpeta>\Datos\temporal\              lo de usar y tirar, también lo de sus ayudantes (PyTorch, uv…)

Antes eran seis sitios: %APPDATA%\RawFlow, %LOCALAPPDATA%\RawFlow, %USERPROFILE%\Library\…, el registro de Windows, el almacén
de credenciales y %TEMP%. traer() lo junta: lo llama el instalador al acabar (con su barra) y, por si acaso, RawFlow al abrirse.
En el mismo disco es instantáneo; a otro, copia, comprueba cada archivo y solo entonces borra el original. Si se corta, sigue
donde iba, y mientras tanto la IA se usa desde donde estaba.

Fuera solo queda lo que Windows necesita para saber que RawFlow existe: el acceso directo y su ficha en «Aplicaciones».

La carpeta se puede mover a mano (o cambiar de letra el disco): todo se busca a partir de RawFlow.exe y arregla_ia() pone al
día el Python de la IA. En el Mac no cambia nada. Este módulo no importa nada de RawFlow (lo usan todos, también la copia que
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
DATOS = "Datos"
TEMPORAL = "temporal"
# La ficha de RawFlow en «Aplicaciones» (AppId de windows/RawFlow.iss): dice dónde está instalada
FICHA = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{8E0B6D0C-6C1B-4E7B-9B55-5A1F0C7A4D18}_is1"
AJUSTES_VIEJOS = r"Software\RawFlow"
PROGRAMA = ("RawFlow.exe", "_internal")                  # lo que pone el instalador (con sus unins000.*)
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
        if (d / DATOS).is_dir():
            return d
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
    """¿Todo va en la carpeta elegida? (No: el Mac, las pruebas y una instalación de antes.)"""
    if not WIN or _probando():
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
    if not WIN:
        return Path.home() / "Library/Application Support/RawFlow"
    e = os.environ.get("RAWFLOW_DATOS", "").strip()
    if e:
        return Path(e)
    r = raiz() or instalada()
    return r / DATOS if r is not None else _viejos()[0]


def grande(nombre: str) -> Path:
    """«IA local», «modelos» o la caché de la Selección. Mientras no se hayan podido traer (otro disco, en uso), donde
    estaban: la Selección nunca se queda sin su IA por una mudanza a medias."""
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
        e.update(TEMP=t, TMP=t, HF_HOME=str(c / "huggingface"), TORCH_HOME=str(c / "torch"), XDG_CACHE_HOME=str(c),
                 CUDA_CACHE_PATH=str(c / "cuda"), MPLCONFIGDIR=str(c / "matplotlib"), UV_NO_CONFIG="1")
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
            if os.path.isabs(ruta) and os.path.isdir(fin):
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
    otro, i = a.with_name(f"{a.stem} (de antes){a.suffix}"), 2
    while os.path.lexists(otro):
        otro, i = a.with_name(f"{a.stem} (de antes {i}){a.suffix}"), i + 1
    _mueve(de, otro, avance)


# ---------------------------------------------------------------------------------------------------- traer lo de antes
def _suyo(base: Path, p: Path) -> bool:
    """¿Es de RawFlow y hay que traerlo? (Se puede instalar en la propia carpeta de antes: el programa no se mueve.)"""
    r = raiz()
    dentro = r is not None and os.path.normcase(str(base)) == os.path.normcase(str(r))
    d = os.path.normcase(str(datos()))
    aqui = os.path.normcase(str(p))
    if aqui == d or d.startswith(aqui + os.sep):         # (la carpeta nueva, o una que la contiene)
        return False
    return not (dentro and (p.name in PROGRAMA or _UNINS.match(p.name)))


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
    bases = [roam, lib, loc]
    if desde is not None and (desde / DATOS).is_dir():
        bases.insert(0, desde / DATOS)
    for base in bases:
        try:
            out += [(p, datos() / p.name) for p in sorted(base.iterdir()) if _suyo(base, p)] if base.is_dir() else []
        except OSError:
            pass
    t = Path(os.environ.get("TEMP") or loc.parent / "Temp")
    if (t / "RawFlow-instaladores").is_dir():
        out.append((t / "RawFlow-instaladores", datos() / "instaladores"))
    return out + _copias_en_otros()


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
    viejo = QSettings("HKEY_CURRENT_USER\\" + k + "\\RawFlow", QSettings.Format.NativeFormat)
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


def arranca_ia(ia: Path | None = None) -> bool:
    """¿El Python de la IA arranca desde donde está ahora? (True si no hay IA.)"""
    import subprocess
    ia = datos() / "IA local" if ia is None else ia
    py = ia / "python" / "Scripts" / "python.exe"
    if not py.is_file():
        return True
    try:
        r = subprocess.run([str(py), "-I", "-c", "import sys, json; print(sys.base_prefix)"], capture_output=True, timeout=90,
                           env=entorno(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        dentro = os.path.normcase(r.stdout.decode("utf-8", "replace").strip()).startswith(os.path.normcase(str(ia)))
        return r.returncode == 0 and dentro
    except (OSError, subprocess.SubprocessError):
        return False


def _quita_programa(vieja: Path) -> None:
    """Se eligió otra carpeta: el programa de la anterior, fuera. Solo sus archivos; la carpeta, si se queda vacía."""
    r = raiz()
    if not (vieja / PROGRAMA[0]).is_file() or r is None or os.path.normcase(str(vieja)) == os.path.normcase(str(r)):
        return
    for p in [vieja / n for n in PROGRAMA] + [p for p in vieja.iterdir() if _UNINS.match(p.name)]:
        if p.exists():
            _borra(p)
    for d in (vieja / DATOS / TEMPORAL, vieja / DATOS, vieja):
        try:
            d.rmdir()
        except OSError:
            pass


class Resultado:
    """Qué pasó con la mudanza: lo traído, los bytes que siguen fuera y por qué."""

    def __init__(self):
        self.traidos: list[str] = []
        self.fallos: list[str] = []
        self.quedan = 0

    def texto(self) -> str:
        return "; ".join(self.fallos[:3])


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
    lista = _origenes(desde)
    aqui = _disco(datos())
    pesan = {de: tamano(de) if _disco(de) != aqui else 0 for de, _ in lista}     # (en el mismo disco no se copia nada)
    lejos = sum(pesan.values())
    libre = shutil.disk_usage(datos()).free
    if rapido:                                           # al abrir: lo grande de otro disco es cosa del instalador
        r.quedan = sum(n for n in pesan.values() if n >= RAPIDO_MB * 1e6)
        lista = [x for x in lista if pesan[x[0]] < RAPIDO_MB * 1e6]
    elif lejos and libre < lejos + MARGEN_GB * 1e9:
        r.fallos.append(f"hacen falta {_gb(lejos + MARGEN_GB * 1e9)} libres en {datos().drive} y hay {_gb(libre)}")
        r.quedan = lejos
        lista = [x for x in lista if not pesan[x[0]]]
    total = max(1, sum(pesan[de] for de, _ in lista))
    hecho, candado, ultimo = [0], threading.Lock(), [0.0]

    def suma(n: int) -> None:
        if parar():
            raise Parar("se paró")
        with candado:
            hecho[0] += n
            if time.monotonic() - ultimo[0] > 0.15:
                ultimo[0] = time.monotonic()
                avance(min(1.0, hecho[0] / total), f"{_gb(min(hecho[0], total))} de {_gb(total)}")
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
    for paso in (traer_ajustes, _traer_cuentas, _limpia_temp_viejo):
        try:
            paso()
        except Exception as e:  # noqa: BLE001
            r.fallos.append(str(e)[:160])
    for d in _viejos():                                  # las carpetas de antes, si se quedaron vacías
        _quita_vacias(d)
    if not arregla_ia() or ("IA local" in r.traidos and not arranca_ia()):
        r.fallos.append("la IA local está en su carpeta, pero su Python no arranca")
    if desde is not None and not r.quedan:
        try:
            _quita_programa(desde)
        except OSError as e:
            r.fallos.append(f"el programa anterior sigue en «{desde}» ({e.strerror or e}): puedes borrarlo a mano")
    avance(1.0, "")
    return r


def _quita_vacias(d: Path) -> None:
    """La carpeta «RawFlow» de antes y, en «Library\\Application Support», también las de encima, solo si están vacías."""
    try:
        d.rmdir()
        if d.parent.name == "Application Support":
            d.parent.rmdir()
            d.parent.parent.rmdir()
    except OSError:
        pass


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

    def escribe(t: str) -> None:
        if f:
            try:
                with open(f + ".tmp", "w", encoding="mbcs", errors="replace") as h:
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
            if not f or open(f, encoding="mbcs", errors="replace").read().startswith("fin|"):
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
