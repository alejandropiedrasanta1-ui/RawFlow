"""El instalador del Mac: qué discos hay, si una carpeta vale, y ponerlo todo en ella (la ventana, en instalador_ventana.py).

(28-dic-2026, el usuario: «que funcione en Mac… en una sola carpeta en el disco que seleccione») Antes copiaba RawFlow a Aplicaciones sin preguntar y sus
datos iban a la Biblioteca. Ahora, lo mismo que en Windows (windows/ventana y RawFlow.iss):

    <disco>/RawFlow/RawFlow.casa · RawFlow.app · Datos/ · EVENTOS/

Lo lanza «Instalar RawFlow.app» (mac/instalar.sh) con la RawFlow.app que lleva dentro: «RawFlow --instalador». En Aplicaciones no puede ir: JPEGmini rechaza
las fotos de ahí. Trae lo que hubiera de antes (carpeta.traer), baja la IA (ia_mac.poner) y al final se comprueba pieza por pieza (nucleo/comprobar.py).
Al actualizarse desde RawFlow («--actualizar <app>») no pregunta ni muda nada: la cambia donde está. Sin ventana, diciendo cada paso: «--en <carpeta>»
(y «--sin-ia»)."""
from __future__ import annotations

import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, unquote

from rawflow import carpeta, core

NOMBRE = "RawFlow"
IDENT = "com.rawflow.app"
PROGRAMA_GB = 1.0                                # el sitio que se pide para el programa (ocupa unos 400 MB)
BODA_GB = 100                                    # lo que pide RawFlow para empezar una boda de 800 fotos (SPACE_FACTOR de ui/app.py): los eventos van ahí
FORMATOS = ("apfs", "hfs")                       # en exFAT no hay enlaces ni permisos: ni la app ni el Python de la IA funcionarían
FORMATO = {"exfat": "exFAT", "msdos": "FAT", "ntfs": "NTFS", "ufsd_ntfs": "NTFS"}             # los de otros equipos, con su nombre de siempre
LSREGISTER = "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"


@dataclass
class Disco:
    raiz: str                                    # «/» o «/Volumes/CLIENTES»
    nombre: str
    libre: float                                 # GB
    total: float
    no: str = ""                                 # por qué no se puede


class NoSePudo(RuntimeError):
    """Con palabras, para la persona."""


def corre(args: list[str], timeout: float = 60) -> str:
    """Lo que contesta una orden de macOS («» si falla)."""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


# ---------------------------------------------------------------------------------------------------- dónde
def _espacio(p: str) -> tuple[float, float]:
    try:
        u = shutil.disk_usage(p)
        return u.free / 2**30, u.total / 2**30
    except OSError:
        return 0.0, 0.0


def discos() -> list[Disco]:
    """El disco del Mac y los externos en los que puede ir (los que no, con el porqué). Nunca imágenes de disco ni los de red."""
    import psutil
    libre, total = _espacio("/")
    nombre = next((n for n in sorted(os.listdir("/Volumes")) if os.path.realpath(f"/Volumes/{n}") == "/"), "") if os.path.isdir("/Volumes") else ""
    out = [Disco("/", nombre or "Este Mac", libre, total)]
    for p in psutil.disk_partitions(all=False):
        mp = p.mountpoint
        if not mp.startswith("/Volumes/") or os.path.realpath(mp) == "/":
            continue
        info = core._mac_disk_info(mp)
        if info.get("virtual") and os.path.basename(mp) != os.environ.get("RAWFLOW_SIMULAR_DISCO", ""):
            continue
        libre, total = _espacio(mp)
        if total < 4:
            continue
        no = ("" if p.fstype.lower() in FORMATOS else f"Está en {FORMATO.get(p.fstype.lower(), p.fstype.upper())}")
        if "ro" in (p.opts or "").split(","):
            no = "Es de solo lectura"
        out.append(Disco(mp, os.path.basename(mp), libre, total, no))
    return out[:1] + sorted(out[1:], key=lambda d: (bool(d.no), -d.libre))[:4]


def propone(raiz: str, previa: Path | None = None) -> Path:
    """La carpeta que propone cada disco: donde ya está, o «RawFlow» en su raíz (en el del Mac, en la de la persona: en «/» macOS no deja)."""
    if previa is not None and _raiz_de(previa) == raiz:
        return previa
    return (Path.home() if raiz == "/" else Path(raiz)) / NOMBRE


def _raiz_de(p: Path) -> str:
    q = Path(p).parts
    return str(Path(*q[:3])) if len(q) > 2 and q[1] == "Volumes" else "/"


def es_de_rawflow(d: Path) -> bool:
    return (d / carpeta.MARCA).is_file() or (d / carpeta.APP).is_dir() and (d / carpeta.DATOS).is_dir()


def _vacia(d: Path) -> bool:
    try:
        return not any(x.name != ".DS_Store" for x in d.iterdir())
    except FileNotFoundError:
        return True
    except OSError:
        return False


def destino(elegida: str | Path) -> Path:
    """Una carpeta con otras cosas no se mezcla: RawFlow va en la suya, dentro de esa."""
    d = Path(elegida)
    if str(d) == _raiz_de(d) or not (es_de_rawflow(d) or _vacia(d)):
        return (Path.home() if str(d) == "/" else d) / NOMBRE
    return d


def _en_icloud(d: Path) -> bool:
    """(31-dic-2026) ¿Está en el Escritorio o en Documentos, y el Mac los sube a iCloud? La ruta es la de siempre: se sabe porque iCloud tiene los suyos."""
    nube = Path.home() / "Library/Mobile Documents/com~apple~CloudDocs"
    return any((d == Path.home() / x or Path.home() / x in d.parents) and (nube / x).exists() for x in ("Desktop", "Documents"))


def por_que_no(d: Path, falta_gb: float) -> str:
    """Por qué no vale esa carpeta («» = vale)."""
    if carpeta._de_windows(d) or any(str(d).startswith(x) for x in ("/Applications", "/System", "/Library", "/private", "/usr")):
        return f"En Aplicaciones y en la Biblioteca, JPEGmini no acepta fotos. Elige otra, como «{Path.home() / NOMBRE}»."
    if any(x in str(d) for x in ("/Library/Mobile Documents", "/Library/CloudStorage", "/OneDrive", "/Dropbox")) or _en_icloud(d):
        return "Eso lo subiría todo a internet. Elige otra carpeta."
    raiz = _raiz_de(d)
    if not os.path.isdir(raiz):
        return "Ese disco no está conectado."
    if raiz != "/":
        x = next((x for x in discos() if x.raiz == raiz), None)
        if x is None:
            return "Ahí no se puede: elige un disco del equipo o uno externo."
        if x.no:
            return f"{x.no}. Elige otro disco." if "solo lectura" in x.no else f"{x.no} y hace falta APFS (Utilidad de Discos lo cambia, borrando lo que tenga). Elige otro disco."
    if not (es_de_rawflow(d) or _vacia(d)):
        return f"Ahí ya hay una carpeta «{d.name}» con otras cosas. Elige otra."
    libre = _espacio(raiz)[0]
    if libre < falta_gb:
        return f"No cabe: quedan {libre:.0f} GB y hacen falta {falta_gb:.0f}. Elige otro disco."
    e = d
    while not e.exists():
        e = e.parent
    p = e / f".prueba de RawFlow {os.getpid()}"
    try:
        p.write_text("x", encoding="utf-8")
        p.unlink()
    except OSError:
        return "macOS no deja escribir ahí. Elige otra carpeta."
    return ""


# ---------------------------------------------------------------------------------------------------- la que ya hay
def mia() -> Path:
    """La RawFlow.app desde la que corre este instalador (la que se va a copiar)."""
    e = os.environ.get("RAWFLOW_APP_ORIGEN", "")
    if e:
        return Path(e)
    return next((p for p in Path(sys.executable).parents if p.suffix == ".app"), Path(sys.executable))


def _version(app: Path) -> str:
    try:
        with open(app / "Contents/Info.plist", "rb") as f:
            d = plistlib.load(f)
        return str(d.get("CFBundleShortVersionString") or "") if d.get("CFBundleIdentifier") == IDENT else ""
    except (OSError, ValueError, plistlib.InvalidFileException):
        return ""


def instaladas() -> list[Path]:
    """Las RawFlow.app que ya hay en el Mac (nunca la del propio instalador): primero las que tienen su carpeta, y de ellas la más nueva."""
    vistas: list[Path] = []
    cand = [Path("/Applications") / carpeta.APP, Path.home() / "Applications" / carpeta.APP, Path.home() / NOMBRE / carpeta.APP]
    cand += [Path(x) for x in corre(["/usr/bin/mdfind", f"kMDItemCFBundleIdentifier == '{IDENT}'"], 15).splitlines()]
    cand += [Path(d.raiz) / NOMBRE / carpeta.APP for d in discos()[1:]]
    cand += [Path(unquote(u.removeprefix("file://"))) for u in map(_url, _dock().get("persistent-apps") or []) if u.rstrip("/").endswith("/" + carpeta.APP)]   # (Spotlight no mira todos los discos)
    yo = os.path.realpath(mia())
    for a in cand:
        r = os.path.realpath(a)
        if a.is_dir() and _version(a) and r != yo and not any(x in r for x in ("Instalar RawFlow.app", "/.Trash/", "/instalar-rawflow.")) and r not in map(os.path.realpath, vistas):
            vistas.append(a)
    from rawflow.nucleo.update import version_tuple
    return sorted(vistas, key=lambda a: (es_de_rawflow(a.parent), version_tuple(_version(a))), reverse=True)


def previa() -> tuple[Path | None, Path | None, str]:
    """(su carpeta, si es de las de una carpeta; la app; su versión) de la que ya hay."""
    a = next(iter(instaladas()), None)
    if a is None:
        return None, None, ""
    return (a.parent if es_de_rawflow(a.parent) else None), a, _version(a)


@dataclass
class Juicio:
    """Lo que hay que saber de una carpeta antes de instalar en ella."""
    donde: Path
    no: str = ""                                 # por qué no se puede
    que: str = "Instalar"                        # lo que dirá el botón
    ia: float = 0.0                              # GB de IA que se descargarán
    con_ia: bool = True                          # ¿puede este Mac con ella, y cabe ahí?
    no_cabe_ia: float = 0.0                      # los GB que pesa, si es que ahí no cabe: RawFlow va sin ella
    trae: float = 0.0                            # GB que hay que traer de otro disco
    queda: float = 9999.0                        # GB que quedarán en ese disco para los eventos

    def aviso(self) -> str:
        """Lo que conviene saber antes de pulsar."""
        out = [f"Se descargan {self.ia:.0f} GB de IA: se puede dejar para después."] if self.ia >= 1 else [] if self.con_ia else \
            [f"Aquí no cabe la IA ({self.no_cabe_ia:.0f} GB): RawFlow irá sin ella."] if self.no_cabe_ia else ["Este Mac no puede con la IA local: RawFlow irá sin ella."]
        if self.queda < 3 * BODA_GB and self.que in ("Instalar", "Mudar"):
            out.append(f"{'Solo quedan' if self.justo() else 'Quedan'} {max(0, self.queda):.0f} GB para tus eventos; una boda pide unos {BODA_GB}.")
        return " ".join(out)

    def justo(self) -> bool:
        return self.queda < BODA_GB and self.que in ("Instalar", "Mudar")


def juzga(d: Path) -> Juicio:
    from rawflow import __version__, ia_mac
    from rawflow.nucleo.update import version_tuple
    antes, _app, ver = previa()
    j = Juicio(d, con_ia=not ia_mac.requisitos(False))
    j.ia = cuanta_ia(d)
    lib = Path.home() / "Library/Application Support/RawFlow"
    for p in ([antes / carpeta.DATOS, antes / carpeta.EVENTOS] if antes is not None and not _la_misma(antes, d) else []) + [lib]:
        if p.is_dir() and _raiz_de(p) != _raiz_de(d):
            j.trae += carpeta.tamano(p) / 2**30
    j.no = por_que_no(d, PROGRAMA_GB + j.trae)
    if not j.no and j.ia and _espacio(_raiz_de(d))[0] < PROGRAMA_GB + j.ia + j.trae + ia_mac.MARGEN_DISCO_GB:
        j.no_cabe_ia, j.ia, j.con_ia = j.ia, 0.0, False      # (1-ene-2027) como en Windows: a un Mac con 20 GB libres no se le podía poner RawFlow, que pesa 1
    if antes is not None and _la_misma(antes, d):
        a, b = version_tuple(__version__), version_tuple(ver)
        j.que = "Actualizar" if a > b else f"Volver a la {__version__}" if a < b else "Reinstalar"
    elif antes is not None:
        j.que = "Mudar"
    j.queda = _espacio(_raiz_de(d))[0] - PROGRAMA_GB - j.ia - j.trae
    return j


def _la_misma(a: Path, b: Path) -> bool:
    return os.path.realpath(a) == os.path.realpath(b)


# ---------------------------------------------------------------------------------------------------- ponerla
def abiertas() -> list[str]:
    """Las RawFlow.app abiertas ahora (nunca este instalador)."""
    import psutil
    yo, out = os.path.realpath(mia()), []
    for q in psutil.process_iter(["pid", "exe"]):
        e = q.info.get("exe") or ""
        if q.info["pid"] != os.getpid() and e.endswith(f"/{carpeta.APP}/Contents/MacOS/{NOMBRE}") and not os.path.realpath(e).startswith(yo):
            out.append(e.split("/Contents/MacOS/")[0])
    return out


def evento_en_marcha(antes: Path | None) -> str:
    """(1-ene-2027, como en Windows) El evento que está procesando la RawFlow que ya hay («»: ninguno): core.event_mark lo deja apuntado con su número de proceso."""
    import psutil
    for d in ([antes / carpeta.DATOS] if antes is not None else []) + [Path.home() / "Library/Application Support/RawFlow"]:
        try:
            j = json.loads((d / "evento_en_marcha.json").read_text(encoding="utf-8"))
            if psutil.Process(int(j["pid"])).name().lower().startswith(("rawflow", "python")):       # (el número puede ser ya de otro programa)
                return str(j["evento"])
        except (OSError, ValueError, KeyError, TypeError, psutil.Error):
            pass
    return ""


def cierra(espera: float = 25) -> None:
    """Las RawFlow abiertas (no este instalador), como con su «Salir». Si está con un evento, ella pregunta: no se fuerza."""
    apps = abiertas()
    for a in dict.fromkeys(apps):
        corre(["/usr/bin/osascript", "-e", f'tell application "{a}" to quit'], 10)
    t = time.monotonic()
    while apps and time.monotonic() - t < espera:
        time.sleep(0.5)
        apps = abiertas()
    if apps:
        raise NoSePudo("RawFlow sigue abierto (¿tiene un evento en marcha?). Ciérralo y prueba otra vez.")


def copia_app(a: Path, avance: Callable[[float], None]) -> None:
    """La app, a un nombre provisional y, solo si llegó entera, a su sitio: nunca queda a medias."""
    de, nueva, vieja = mia(), a.with_name(f".{a.name}.instalando"), a.with_name(f".{a.name}.anterior")
    a.parent.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(nueva, ignore_errors=True)
    total = max(1, carpeta.tamano(de))
    p = subprocess.Popen(["/usr/bin/ditto", str(de), str(nueva)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    while p.poll() is None:
        avance(min(0.98, carpeta.tamano(nueva) / total if nueva.exists() else 0))
        time.sleep(0.2)
    if p.returncode != 0 or not (nueva / "Contents/MacOS" / NOMBRE).is_file():
        dice = (p.stderr.read() or b"").decode("utf-8", "replace").strip().splitlines()
        shutil.rmtree(nueva, ignore_errors=True)
        raise NoSePudo("No se pudo copiar RawFlow" + (f" ({dice[-1][:120]})" if dice else "") + ". Mira si queda espacio en el disco.")
    shutil.rmtree(vieja, ignore_errors=True)
    if a.exists():
        os.rename(a, vieja)
    try:
        os.rename(nueva, a)
    except OSError as e:
        if vieja.exists():
            os.rename(vieja, a)
        raise NoSePudo(f"No se pudo dejar RawFlow en «{a.parent}» ({e.strerror}).") from None
    shutil.rmtree(vieja, ignore_errors=True)
    corre(["/usr/bin/xattr", "-dr", "com.apple.quarantine", str(a)])              # (que macOS no vuelva a preguntar al abrirla)
    corre(["/usr/bin/touch", str(a)])                                             # (y enseñe el icono nuevo, no el que guardaba)
    corre([LSREGISTER, "-f", str(a)])
    avance(1.0)


def _dock() -> dict:
    try:
        return plistlib.loads(subprocess.run(["/usr/bin/defaults", "export", "com.apple.dock", "-"], capture_output=True, timeout=20).stdout)
    except (OSError, ValueError, subprocess.SubprocessError, plistlib.InvalidFileException):
        return {}


def _url(x: dict) -> str:
    return str(((x.get("tile-data") or {}).get("file-data") or {}).get("_CFURLString") or "")


def en_el_dock(a: Path) -> bool:
    """Un solo RawFlow en el Dock, el de ahora; en el sitio donde estuviera el de antes. → ¿quedó puesto?"""
    try:
        d = _dock()
        if not d:                                        # (no se pudo leer: nunca se escribe encima)
            return False
        apps, pone, es = list(d.get("persistent-apps") or []), None, "file://" + quote(str(a)) + "/"
        for i, x in enumerate(list(apps)):
            u = _url(x)
            if u.rstrip("/").endswith("/" + carpeta.APP):
                if unquote(u) == unquote(es) and pone is None:   # (31-dic-2026, Mac de verdad: el Dock guarda «&» tal cual, no «%26»)
                    return True
                pone = i if pone is None else pone
        apps = [x for x in apps if not _url(x).rstrip("/").endswith("/" + carpeta.APP)]
        apps.insert(len(apps) if pone is None else min(pone, len(apps)), {"tile-type": "file-tile", "tile-data": {"file-label": NOMBRE, "bundle-identifier": IDENT,
                    "file-data": {"_CFURLString": es, "_CFURLStringType": 15}}})
        d["persistent-apps"] = apps
        subprocess.run(["/usr/bin/defaults", "import", "com.apple.dock", "-"], input=plistlib.dumps(d), capture_output=True, timeout=20)
        corre(["/usr/bin/killall", "Dock"])
        return any(unquote(_url(x)) == unquote(es) for x in _dock().get("persistent-apps") or [])
    except (OSError, ValueError, subprocess.SubprocessError, plistlib.InvalidFileException):
        return False                                     # (sin su icono en el Dock, RawFlow funciona igual)


class Instalacion:
    """Todo, en orden, en un hilo. Lo que va pasando sale por `evento(tipo, dato)`: «avance» (0 a 100), «detalle», «ia» (bajándola: se puede dejar),
    «piezas» (las de la IA: [(nombre, 0 a 1)]), «cosa» (estado, qué, detalle), «queda» (lo que falte, dicho), «arreglo» («repara», «ia» o nada: lo que se puede
    hacer desde «Listo.»), «fin» y «fallo»."""

    def __init__(self, donde: Path, evento: Callable[[str, object], None], en_sitio: Path | None = None, con_ia: bool = True):
        self.donde, self.evento_, self.en_sitio, self.con_ia = Path(donde), evento, en_sitio, con_ia
        self.lineas: list[str] = []                      # lo que fue pasando, con su hora: a «Datos/instalacion.log» y a «Copiar detalles»
        self._va, self._hechas = -1, set[str]()
        self.luego = threading.Event()
        self.app = en_sitio or self.donde / carpeta.APP

    def evento(self, tipo: str, d: object) -> None:
        if tipo == "avance" and int(d) // 10 != self._va or tipo in ("cosa", "queda", "fallo"):       # type: ignore[call-overload]
            linea = f"{int(d)} %" if tipo == "avance" else f"{d[0]:6} {d[1]}: {d[2]}" if tipo == "cosa" else str(d)       # type: ignore[call-overload, index]
            self._va = int(d) // 10 if tipo == "avance" else self._va       # type: ignore[call-overload]
            self.lineas.append(time.strftime("%H:%M:%S  ") + linea)
        self.evento_(tipo, d)

    def _apunta(self) -> None:
        """(31-dic-2026) También con la ventana: solo se apuntaba al instalar sin ella, y de un fallo no quedaba nada que mirar."""
        try:
            if (self.donde / carpeta.DATOS).is_dir():
                with open(self.donde / carpeta.DATOS / "instalacion.log", "a", encoding="utf-8") as h:
                    h.write(time.strftime("%Y-%m-%d\n") + "\n".join(self.lineas) + "\n")
        except OSError:
            pass

    def empieza(self) -> None:
        threading.Thread(target=self.corre, daemon=True, name="instalar").start()

    def corre(self) -> None:
        try:
            self._pon()
            self.evento("fin", "")
        except NoSePudo as e:
            self.evento("fallo", str(e))
        except Exception as e:  # noqa: BLE001
            self.evento("fallo", f"No se pudo instalar ({e}). Prueba otra vez.")
        finally:
            self._apunta()

    def _pon(self) -> None:
        antes, _app, _v = previa()
        try:                                             # (son muchos minutos: que el Mac no se duerma mientras)
            subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
        self.evento("avance", 1.0)
        cierra()
        suya = self.en_sitio is None or es_de_rawflow(self.app.parent)
        if suya:                                         # (la marca, antes que nada: si se corta a mitad, la próxima vez sabe que esta carpeta es la suya)
            for d in (carpeta.DATOS, carpeta.EVENTOS):
                (self.donde / d).mkdir(parents=True, exist_ok=True)
            (self.donde / carpeta.MARCA).write_text("Esta carpeta es de RawFlow. Dentro va todo: el programa, los datos y las fotos de cada evento (en «EVENTOS»).\n"
                                                    "Puedes moverla entera a otro sitio. No borres este archivo.\n", encoding="utf-8")
        copia_app(self.app, lambda f: self.evento("avance", 1 + f * (7 if self.con_ia else 60)))
        if not suya:
            return                                       # (una de antes, en Aplicaciones, que se actualiza sola: sigue como estaba)
        base = 8 if self.con_ia else 61
        cod, queda = self._pide(["--mudar", *(["--desde", str(antes)] if antes is not None and antes != self.donde else [])], "mudanza",
                                lambda f, t: (self.evento("avance", base + f * (6 if self.con_ia else 24)), self.evento("detalle", t)))
        if self.en_sitio is not None:
            return
        arreglo = ""                                     # (1-ene-2027) lo que falte se arregla desde aquí mismo, con un botón
        if queda:
            arreglo = "repara"
            self.evento("queda", f"Falta traer algo: {queda.rstrip('.')}. No se perdió nada: cierra lo que lo esté usando y pulsa «Reparar».")
        else:
            for a in (Path("/Applications") / carpeta.APP, Path.home() / "Applications" / carpeta.APP):
                if _version(a) and not _la_misma(a, self.app):       # (la de antes, en Aplicaciones: ya está todo aquí, y habría dos)
                    shutil.rmtree(a, ignore_errors=True)
        self.evento("dock", en_el_dock(self.app))
        sin_ia = not self.con_ia
        if self.con_ia:
            self.evento("ia", True)
            cod, dice = self._pide(["--poner-ia"], "ia", self._va_la_ia, parar=self.luego)
            self.evento("ia", False)
            sin_ia = cod != 0
            if dice and not queda:
                queda, arreglo = dice, "ia"
                self.evento("queda", dice)
        cod, dice = self._pide(["--comprobar", *(["--sin-ia"] if sin_ia else [])], "comprueba",
                               lambda f, t: (self.evento("avance", 96 + f * 3), self.evento("detalle", f"Comprobando · {t}…" if t else "")), tope=900)
        self.evento("detalle", "")
        try:
            cosas = [tuple(c) for c in json.loads(dice)]
        except (ValueError, TypeError):
            cosas = [("mal", "El programa", f"no arranca (código {cod})")]
        for c in cosas:
            self.evento("cosa", c)
        mal = ", ".join(f"{q} ({d})" for e, q, d in cosas if e == "mal")
        if mal:
            if arreglo != "repara":
                self.evento("queda", f"No quedó bien: {mal}. Pulsa «Reparar»: solo se repone eso.")
            arreglo = "repara"
        self.evento("arreglo", arreglo)

    def _va_la_ia(self, f: float, t: str) -> None:
        """«lo que se dice|Motor=1000,CLIP=430,…», de ia_mac.poner."""
        dice, _, ps = t.partition("|")
        self.evento("avance", 14 + f * 82)
        self.evento("detalle", f"IA local · {dice}" if re.match(r"\d", dice) else dice or "Preparando la descarga de la IA…")
        piezas = [(n, int(v) / 1000) for n, _, v in (x.partition("=") for x in ps.split(",")) if v.isdigit()]
        if piezas:
            self.evento("piezas", piezas)
            for n in [n for n, v in piezas if v >= 1 and n not in self._hechas]:      # (al registro, la hora a la que acabó cada una)
                self._hechas.add(n)
                self.lineas.append(time.strftime("%H:%M:%S  ") + f"IA     {n} ✓")

    def _pide(self, args: list[str], nombre: str, va: Callable[[float, str], None], parar: threading.Event | None = None, tope: float = 0) -> tuple[int, str]:
        """La RawFlow recién puesta hace su parte y va diciendo por dónde va. → (código, lo que dijo al acabar). `tope`: los segundos que se le dan (0: los que haga falta)."""
        f = Path(tempfile.mkdtemp(prefix="rawflow-instala-")) / f"{nombre}.txt"
        env = {k: v for k, v in os.environ.items() if not k.startswith(("RAWFLOW_DATOS", "_PYI", "_MEI", "PYTHON", "QT_"))}       # (es otra app, no una hija de esta)
        try:
            p = subprocess.Popen([str(self.app / "Contents/MacOS" / NOMBRE), *args, "--avance", str(f)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            return -1, f"RawFlow no arranca ({e.strerror})"
        try:
            t_luego, t0 = 0.0, time.monotonic()
            while True:
                acabo = p.poll() is not None
                try:
                    s = f.read_text(encoding="utf-8")
                except OSError:
                    s = ""
                if s.startswith("fin|"):
                    try:
                        return p.wait(30), s[4:].strip()
                    except subprocess.TimeoutExpired:        # (1-ene-2027) ya había acabado, pero no se cerraba: se decía «No se pudo instalar» con todo bien puesto
                        p.kill()
                        return int(bool(s[4:].strip())), s[4:].strip()
                if acabo:
                    return p.returncode or -1, "RawFlow dejó de contestar"
                if tope and time.monotonic() - t0 > tope:
                    p.kill()
                    return -1, "RawFlow no contestó a tiempo"
                n, _, t = s.partition("|")
                if n.isdigit():
                    va(int(n) / 1000, t)
                if parar is not None and parar.is_set():
                    if not t_luego:
                        Path(str(f) + ".parar").touch()
                        t_luego = time.monotonic()
                    elif time.monotonic() - t_luego > 30:
                        p.kill()
                        return 1, "La IA quedó para después. Sigue donde iba, ahora o al abrir otra vez este instalador."
                time.sleep(0.15)
        finally:
            shutil.rmtree(f.parent, ignore_errors=True)


def cuanta_ia(d: Path) -> float:
    """Los GB de IA que habría que bajar si RawFlow va a esa carpeta (0: ya está, o este Mac no puede con ella)."""
    from rawflow import ia_mac
    if ia_mac.requisitos(False):
        return 0.0
    antes = previa()[0]
    sitios = [d / carpeta.DATOS, *([antes / carpeta.DATOS] if antes else []), Path.home() / "Library/Application Support/RawFlow"]
    gb = 0.0 if any((s / "IA local/python/.listo").is_file() for s in sitios) else ia_mac.PYTHON_GB
    for repo, g, _p in ia_mac.MODELOS + ([ia_mac.GEMMA] if ia_mac.gemma_cabe() else []):
        n = "models--" + repo.replace("/", "--")
        if ia_mac._del_hub_de_antes(repo) is None and not any(ia_mac.pesos_enteros(f) for s in sitios for f in (s / "modelos" / n).glob("snapshots/*/model.safetensors")):
            gb += g
    return gb


def _sin_ventana(inst: Instalacion) -> int:
    """Instala diciendo cada paso por la salida (y en «Datos/instalacion.log»). 0 = todo bien; 1 = falta algo; 2 = no se pudo."""
    codigo, dichas = [0], [0]

    def evento(tipo: str, d: object) -> None:
        if tipo == "fallo":
            codigo[0] = 2
        elif tipo == "queda" or tipo == "cosa" and d[0] == "mal":       # type: ignore[index]
            codigo[0] = max(codigo[0], 1)
        while dichas[0] < len(inst.lineas):
            print(inst.lineas[dichas[0]], flush=True)
            dichas[0] += 1
    inst.evento_ = evento
    inst.corre()
    return codigo[0]


def main(argv: list[str]) -> int:
    """--instalador [--actualizar <RawFlow.app que ya hay> | --en <carpeta> [--sin-ia]]"""
    def tras(x: str) -> str:
        return argv[argv.index(x) + 1] if x in argv and argv.index(x) + 1 < len(argv) else ""
    from rawflow import ia_mac
    con_ia = "--sin-ia" not in argv and not ia_mac.requisitos(False)
    if tras("--en"):
        j = juzga(destino(Path(tras("--en")).expanduser()))
        if j.no:
            print(j.no, flush=True)
            return 2
        if j.no_cabe_ia:
            print(j.aviso(), flush=True)
        return _sin_ventana(Instalacion(j.donde, lambda t, d: None, con_ia=con_ia and not j.no_cabe_ia))
    app = Path(tras("--actualizar")) if tras("--actualizar") else None
    if app is not None and app.is_dir():
        dice: list[str] = []
        inst = Instalacion(app.parent, lambda t, d: dice.append(str(d)) if t == "fallo" else None, en_sitio=app, con_ia=False)
        inst.corre()
        if dice:
            corre(["/usr/bin/osascript", "-e", "on run a", "-e", 'display alert "RawFlow no se actualizó" message (item 1 of a) as critical', "-e", "end run", dice[0]], 600)
        corre(["/usr/bin/open", str(app)])
        return 2 if dice else 0
    from rawflow.mac import instalador_ventana
    return instalador_ventana.corre()
