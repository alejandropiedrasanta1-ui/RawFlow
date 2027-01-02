"""Paso 4 sin ventanas: retoque con el MOTOR de Retouch4me (el que Arams usa por dentro) y tu preajuste de Arams.

Por qué es más rápido: de lo que tarda Arams, casi todo es el motor (con CINEMA, Stray Hairs ~45 s por foto
en la GPU). La ventana de Arams solo añadía tiempo y memoria: abrirla, crear el proyecto, importar, generar
vistas previas, exportar con OCR y clics, y borrar el proyecto. Aquí se llama al MISMO motor con la MISMA
cadena de plugins que arma Arams con el preajuste (leído de su base de datos) → fotos idénticas píxel a píxel.

El motor corre en un proceso aparte (el propio ejecutable de Arams en modo Node, ver r4m_worker.js) que carga
los plugins UNA vez y retoca las fotos una tras otra. Cada foto terminada aparece entera en «Fotos finales»
(se escribe con nombre temporal y se renombra): si algo se corta, no se pierde ninguna y al reintentar solo se
hacen las que faltan.

Si el preajuste usa algo que este camino no reproduce (máscaras, caras, plugins que no están aquí…) o un plugin
no carga, se lanza EngineUnavailable y el paso usa Arams con la pantalla, como antes (arams_ui).
"""
from __future__ import annotations
from rawflow import RAIZ

import collections
import json
import os
import queue
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from rawflow import core, live
from rawflow.core import STEP_RET

if sys.platform == "win32":             # Windows: mismo Arams (1.10), mismo motor y misma base de datos; cambian las rutas
    from rawflow import programas as _prog
    BIN = _prog.arams() or Path(r"C:\Program Files\Retouch4me Arams\Retouch4me Arams.exe")
    APP = BIN.parent
    _ROAM = Path(os.environ.get("APPDATA") or (Path.home() / "AppData/Roaming"))
    DB = _ROAM / "retouch4me-arams/data/db.sqlite"
    PLUGINS_DEFAULT = r"C:\Program Files\Common Files\Adobe\Plug-Ins\CC\Filters"
    PLUGIN_EXT = ".8bf"                 # en Windows cada plugin es un archivo .8bf (en Mac, una carpeta .plugin)
else:
    APP = Path("/Applications/Retouch4me Arams.app")
    BIN = APP / "Contents/MacOS/Retouch4me Arams"
    DB = Path.home() / "Library/Application Support/retouch4me-arams/data/db.sqlite"
    PLUGINS_DEFAULT = "/Library/Application Support/Adobe/Plug-Ins/CC"
    PLUGIN_EXT = ".plugin"
WORK = core.carpeta.datos()              # sus trabajos, avisos y registros
PRESET = "CINEMA"
TMP_PREFIX = ".rf-r4m-"

# Orden en que Arams encadena los plugins (su lista «Om»), y los que este camino sabe preparar igual que Arams.
ORDER = ["Clean Backdrop", "Heal", "Dust", "Fabric", "Stray Hairs", "Eye Vessels", "Eye Brilliance",
         "White Teeth", "Mattifier", "Dodge Burn", "Skin Tone", "Portrait Volumes", "Tone Mapping",
         "Color Correction", "Lab Image Details"]
MASKS = ("mask_skin", "mask_not_skin", "mask_eyes", "mask_not_eyes")
SCHEMA: dict[str, tuple[str, ...]] = {          # parámetros de cada plugin (sin las máscaras, que van siempre)
    "Heal": ("Scale", "Alpha1", "Alpha2"),
    "Stray Hairs": ("Alpha1",),
    "Mattifier": ("Scale", "Alpha1"),
    "Dodge Burn": ("Scale", "Alpha1", "Alpha2"),
    "Portrait Volumes": ("Scale", "Alpha1"),
}
# plugins que, instalados, cambian las máscaras que Arams manda (no se reproducen aquí → Arams con ventana)
MASK_PLUGINS = ("Skin Mask", "Eye Brilliance")


class EngineUnavailable(Exception):
    """Este camino no sirve para este preajuste / este Mac: usar Arams con la pantalla."""


# ------------------------------------------------------------------ preajuste
def _db_rows(sql: str, args=()) -> list:
    if not DB.exists():
        raise EngineUnavailable("no encuentro la base de datos de Arams")
    last = None
    for _ in range(5):                                 # Arams puede estar escribiendo justo ahora
        try:
            uri = (DB.as_uri() if sys.platform == "win32" else f"file:{DB}") + "?mode=ro"   # C:\… con espacios
            con = sqlite3.connect(uri, uri=True, timeout=5)
            try:
                return con.execute(sql, args).fetchall()
            finally:
                con.close()
        except sqlite3.Error as e:
            last = e
            time.sleep(0.4)
    raise EngineUnavailable(f"no pude leer la base de datos de Arams ({last})")


def read_settings() -> dict[str, str]:
    return {k: v for k, v in _db_rows("SELECT id, value FROM Settings")}


def read_preset(name: str = PRESET) -> dict:
    rows = _db_rows("SELECT value FROM Presets WHERE path = ?", (name,))
    if not rows and sys.platform == "win32":          # (20-dic-2026) falta: RawFlow trae una copia y la crea
        from rawflow import preajustes
        if preajustes.ensure_arams(name)[0]:
            rows = _db_rows("SELECT value FROM Presets WHERE path = ?", (name,))
    if not rows:
        raise EngineUnavailable(f"no encuentro el preajuste «{name}» en Arams")
    try:
        return json.loads(rows[0][0])
    except ValueError as e:
        raise EngineUnavailable(f"el preajuste «{name}» no se puede leer ({e})")


def _plugin_paths(folder: Path) -> dict[str, Path]:
    """{«Heal»: …/Retouch4me Heal.plugin, …} como los encuentra Arams. Las versiones demo no cuentan: Arams
    no las aplica al exportar, así que con una demo el paso va por Arams con ventana (hace lo mismo que él)."""
    found: dict[str, Path] = {}
    if not folder.is_dir():
        return found
    bundles = []
    for root, dirs, files in os.walk(folder):          # como Arams: no se entra dentro de los .plugin
        if PLUGIN_EXT == ".plugin":
            for d in list(dirs):
                if d.lower().endswith(".plugin"):
                    bundles.append(Path(root) / d)
                    dirs.remove(d)
        else:
            bundles += [Path(root) / f for f in files if f.lower().endswith(PLUGIN_EXT)]
    for p in sorted(bundles):
        n = p.name[:-len(PLUGIN_EXT)].lower()
        if not n.startswith("retouch4me ") or n.endswith("automation") or " demo" in n:
            continue
        key = n[len("retouch4me "):]
        for pid in ORDER + list(MASK_PLUGINS):
            if pid.lower() == key and pid not in found:
                found[pid] = p
    return found


def _num(v, default: float) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


# (28-dic-2026) Arams 1.11 guarda sus preajustes de otra manera (su base de datos, versión 29): en vez de una lista con «Alpha1» de 0 a 100, un módulo por
# nombre con «opacity» de 0 a 1 y «enabled». Los nombres de cada uno, según la tabla de equivalencias del propio Arams 1.11 (migrate_node_v1_to_v0, en su
# app.asar); su motor sigue entendiendo los de siempre. Sin esto, el paso 5 se paraba: «el preajuste tiene un formato que no conozco».
_DE_AHORA = {"Heal": {"opacity": "Alpha1", "Sensitivity": "Alpha1", "moles": "Alpha2"}, "Dodge Burn": {"opacity": "Alpha1", "Warmth": "Alpha2"},
             "White Teeth": {"Whiteness": "Alpha1", "Brightness": "Alpha2"}}
_COLOR_NEUTRO = ("Exposure", "Temperature", "Tint", "Contrast", "Saturation", "Blacks")


def como_antes(preset: dict) -> dict:
    """El preajuste con el formato de siempre (Arams 1.10), venga como venga."""
    mods = preset.get("preset") if isinstance(preset, dict) else None
    if not isinstance(mods, dict):
        return preset
    lista = []
    for pid, mod in mods.items():
        up = (mod or {}).get("User Params") if isinstance(mod, dict) else None
        if not isinstance(up, dict):
            raise EngineUnavailable("el preajuste tiene un formato que no conozco")
        nombres, params = _DE_AHORA.get(pid, {"opacity": "Alpha1"}), {}
        for k, v in up.items():
            if k in nombres:
                params[nombres[k]] = round(_num(v, 0.0) * 100, 4)
            elif k not in ("enabled", "masksChain", "overrides"):
                params[k] = v
        for m in up.get("masksChain") or []:
            quien = m.get("id") if isinstance(m, dict) else None
            params[f"mask_{'not_' if isinstance(m, dict) and m.get('invert') else ''}{quien if quien in ('skin', 'eyes') else 'skin'}"] = True
        puesto = bool(up.get("enabled"))
        if pid == "Basic Color Correction":              # (no lleva «enabled»: cuenta si mueve algo)
            b, ia = up.get("Basic") or {}, up.get("AI") or {}
            puesto = any(_num(b.get(k), 0.0) for k in _COLOR_NEUTRO) or str(ia.get("Color Correction Mode") or "None") != "None"
        elif pid == "Color Curves":
            puesto = bool(up)
        if puesto and any(_num((x or {}).get("opacity"), 1.0) != 1.0 for x in (up.get("overrides") or {}).values() if isinstance(x, dict)):
            raise EngineUnavailable("el preajuste tiene ajustes por persona/género")
        lista.append({"id": pid, "params": params, "selected": puesto})
    return {**preset, "preset": lista}


def build_plugins(preset: dict, settings: dict[str, str], installed: dict[str, Path]) -> list[dict]:
    """La cadena de plugins EXACTA que Arams manda a su motor al exportar en local con este preajuste
    (funciones Fr/wT/vT/zI/kI de Arams 1.10, caso sin caras ni ajustes por género)."""
    nuevo = isinstance(preset, dict) and isinstance(preset.get("preset"), dict)
    preset = como_antes(preset)
    if not isinstance(preset, dict) or not isinstance(preset.get("preset"), list):
        raise EngineUnavailable("el preajuste tiene un formato que no conozco")
    if preset.get("overrides"):
        raise EngineUnavailable("el preajuste tiene ajustes por persona/género")
    if preset.get("customLut"):
        raise EngineUnavailable("el preajuste lleva una LUT")
    if str(settings.get("faceAutoSearchEnabled", "0")) not in ("0", "false", ""):
        raise EngineUnavailable("Arams tiene activada la búsqueda de caras")
    if str(settings.get("useCloudProcessing", "false")) in ("1", "true"):
        raise EngineUnavailable("Arams está en modo de procesado en la nube")
    if any(m in installed for m in MASK_PLUGINS):
        raise EngineUnavailable("hay plugins de máscara instalados (Skin Mask / Eye Brilliance)")
    expert = str(settings.get("enableExpertSettings", "0")) in ("1", "true")
    out = []
    for entry in preset["preset"]:
        pid, params = entry.get("id"), entry.get("params") or {}
        if not entry.get("selected"):
            continue
        if pid not in SCHEMA:
            raise EngineUnavailable(f"el preajuste usa «{pid}»")
        if pid not in installed:
            raise EngineUnavailable(f"no está instalado el plugin «{pid}»")
        if any(params.get(m) for m in MASKS):
            raise EngineUnavailable(f"«{pid}» usa máscaras")
        a1 = _num(params.get("Alpha1"), 100.0)
        a2 = _num(params.get("Alpha2"), 0.0)
        if not (a1 > 0 or (pid == "Heal" and a2 > 0)):
            continue                                       # intensidad 0: Arams no lo manda
        up: dict = {}
        for k in SCHEMA[pid]:
            if k == "Scale":
                up["Scale"] = int(_num(params.get("Scale"), 0)) if expert else 0      # 0 = Auto
            elif k == "Alpha1":
                up["Alpha1"] = a1 * 0.01 if a1 else a1
            elif k == "Alpha2":
                up["Alpha2"] = a2 * 0.01 if a2 else a2
        up.update(dict.fromkeys(MASKS, False))
        if pid == "Heal" and not nuevo:                    # (el motor de Arams 1.11 no lo quiere: «External Heal semantic moles is unsupported…
            up["moles"] = up.get("Alpha2", 0)              # preserve native Alpha1/Alpha2 settings», y no retoca la foto)
        up["process_image"] = True
        up["splitProcessing"] = {"intensityGenderMale": 0, "intensityGenderFemale": 0, "intensityRest": 1}
        up["metadata"] = {"faces": []}
        out.append({"id": pid, "User Params": up, "path": str(installed[pid])})
    out.sort(key=lambda p: ORDER.index(p["id"]))
    if not out:
        raise EngineUnavailable(f"el preajuste «{PRESET}» no tiene ningún retoque activo")
    return out


def plan(name: str = PRESET) -> list[dict]:
    settings = read_settings()
    folder = Path(settings.get("pluginsPath") or PLUGINS_DEFAULT)
    return build_plugins(read_preset(name), settings, _plugin_paths(folder))


def worker_js() -> Path | None:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    for p in (base / "rawflow/r4m_worker.js", RAIZ / "r4m_worker.js"):
        if p.exists():
            return p
    return None


def usable() -> tuple[bool, str]:
    """(True, resumen) si el paso 4 puede ir por el motor directo; si no, (False, motivo)."""
    if sys.platform not in ("darwin", "win32"):
        return False, "solo en Mac y Windows"
    if sys.platform == "win32" and os.environ.get("RAWFLOW_SIN_APPS") == "1":   # pruebas: nunca el motor de verdad
        return False, "desactivado en pruebas"
    if not BIN.exists():
        return False, "no encuentro Retouch4me Arams"
    if not worker_js():
        return False, "falta r4m_worker.js dentro de RawFlow"
    try:
        chain = plan()
    except EngineUnavailable as e:
        return False, str(e)
    return True, " · ".join(f"{p['id']} {round(p['User Params'].get('Alpha1', 0) * 100)}" for p in chain)


# ------------------------------------------------------------------ retoque
def _jpgs(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir()
                  if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg") and not p.name.startswith("."))


def _mmss(sec: float) -> str:
    from rawflow.timing import left_str              # (11-dic-2026) «45 s», «6:42» o «1 h 05 min» (no «340:07»)
    return left_str(sec)


# ---- motor frenado o caído (9-dic-2026, boda de 299 fotos con DaVinci Resolve abierto): el motor fue de 35 s a 108 s
# y 177 s por foto (32 fotos en 1 h 37 min) y luego se cayó («cannot create a Filter Instance»): las 267 que faltaban
# fallaron una tras otra en 4 min. Al reintentar, con el motor NUEVO y Resolve aún abierto, 21-26 s por foto. Así que
# reiniciar el motor lo arregla: se hace en cuanto se nota, sin gastar los intentos del paso.
SLOW_MIN_DONE = 8            # fotos hechas antes de juzgar el ritmo
SLOW_FACTOR = 2.5            # las 3 últimas, más de 2,5 veces lo que tardaban las primeras…
SLOW_MARGIN_S = 45.0         # …y al menos 45 s más (fotos de grupo: algo más lentas, no es frenarse)
ERR_STREAK = 5               # fotos seguidas que fallan: el motor se cayó
MAX_RESTARTS = 3             # reinicios por paso; si sigue igual, falla como antes y el paso lo reintenta


STUCK_MIN_S = 600.0          # (10-dic-2026) sin acabar ninguna foto este rato (o 10× lo normal): motor atascado
STUCK_FACTOR = 10.0
FREE_RESTART_MIN_OK = 5     # (10-dic-2026) un corte tras ≥ 5 fotos bien no gasta reinicio…
MAX_FREE_RESTARTS = 12       # …hasta este tope (que un motor que hace 5 y se cae no reintente sin fin)

# (4.99, 10-dic-2026, «Boda - 9 dic 2026», 684 fotos: 6 h 26 min con 3 h 14 min estimadas) A las 02:15:02 se reinició el
# driver de la tarjeta; los motores nuevos arrancaron 3 s después y fueron a 191 s por foto (antes, 61 s): 3 veces más
# lentos durante 2 h 55 min. El vigilante de «se frenó» no lo vio porque comparaba con el principio de ESE arranque, que
# ya nació lento. Ahora se recuerda el ritmo sano del evento (s/foto ya repartido entre motores) y cada arranque nuevo se
# compara con él desde la 4.ª foto; y tras un reinicio del driver se espera a que se asiente antes de arrancar motores.
SLOW_MIN_KNOWN = 4           # con el ritmo sano ya conocido, fotos hechas antes de juzgar
GPU_RESET_WAIT_S = 30.0      # espera tras un reinicio del driver de la tarjeta antes de arrancar motores
HOG_CHECK_S = 180.0          # cada cuánto se mira si se abrió una app pesada (DaVinci Resolve…) durante el paso
NOGUI_CHECK_S = 20.0         # (5.19) cada cuánto se mira si se abrió DaVinci SIN ventana (se cierra solo)
_HEALTHY: dict[str, float] = {}   # carpeta de destino del evento → mejor s/foto (repartido) medido en este evento
_HEALTHY_K: dict[str, int] = {}   # (22-dic-2026) …y con cuántos motores: 3 → 14 s y 1 → 23-26 s; no se comparan entre sí
GROW_EVERY_S = 10.0          # (22-dic-2026) cada cuánto se mira si la tarjeta se liberó y caben más motores
GROW_WINDOW_S = 90.0         # …y durante cuánto tiene que estarlo (más que una foto entera: 25-60 s)
GROW_MIN_LEFT = 10           # con menos fotos por hacer no compensa parar y arrancar con más (~20 s)
MAX_GROWS = 6                # por paso (que abrir y cerrar DaVinci sin parar no lo tenga reiniciando)


class _Restart(RuntimeError):
    """El motor se frenó o se cayó: se para y se arranca otro con las fotos que faltan.
    `progressed`: antes del corte iba bien (≥ FREE_RESTART_MIN_OK fotos): no cuenta como reinicio.
    `gpu_reset`: Windows reinició el driver de la tarjeta (None: no se miró).
    `grow`: no falló nada; la tarjeta se liberó y se sigue con más motores (ni reinicio ni diagnóstico)."""

    def __init__(self, msg: str, progressed: bool = False, gpu_reset: bool | None = None, grow: bool = False):
        super().__init__(msg)
        self.progressed = progressed
        self.gpu_reset = gpu_reset
        self.grow = grow


def _gpu_resets(window_s: int = 180) -> list[str]:
    """Horas (HH:MM:SS) a las que Windows reinició el driver de la tarjeta gráfica en los últimos `window_s` segundos
    (NVIDIA «nvlddmkm» 153 / pantalla 4101). (10-dic-2026, «Boda - 9 dic 2026»: a las 02:15:02 el driver se reinició y a
    las 02:15:03 los 3 motores se habían cortado a la vez, sin error y con código 0. 26 veces en 7 días.)"""
    if sys.platform != "win32" or os.environ.get("RAWFLOW_SIN_APPS") == "1":
        return []
    ps = ("$t=(Get-Date).AddSeconds(-%d); Get-WinEvent -FilterHashtable @{LogName='System';StartTime=$t} "
          "-ErrorAction SilentlyContinue | Where-Object { ($_.ProviderName -eq 'nvlddmkm' -and $_.Id -eq 153) -or "
          "($_.ProviderName -eq 'Display' -and $_.Id -eq 4101) } | ForEach-Object { $_.TimeCreated.ToString('HH:mm:ss') }"
          % int(window_s))
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **core.TEXT)
        return sorted({x.strip() for x in (r.stdout or "").splitlines() if x.strip()})
    except Exception:  # noqa: BLE001
        return []


def _gpu_reset_recent(window_s: int = 180) -> bool:
    """¿Windows reinició el driver de la tarjeta gráfica hace poco?"""
    return bool(_gpu_resets(window_s))


# ---------------------------------------------------------------- (4.99) diagnóstico cuando algo falla
# 10-dic-2026: de los cortes de las 01:54 y 02:15 solo quedó «códigos 0, 0, 0» y «START 52»: el registro interno del
# motor (qué plugin hacía, si leía o guardaba la foto) lo compartían los 3 motores y se pisaba en cada arranque, y nada
# decía cómo estaba la tarjeta. Ahora cada fallo o reinicio deja en «diagnostico» un resumen .txt y un .zip con todo.
ENGINE_LOG = "r4me_engine_events.log"
DIAG_KEEP = 30               # incidentes de Retouch4me que se guardan (los más nuevos)


def _engine_logdir(w: int) -> Path:
    """Carpeta del registro interno de cada motor (cada uno la suya: antes los 3 escribían en el mismo archivo)."""
    return WORK / "retouch4me-registro" / f"motor-{w + 1}"


def _tail_bytes(p: Path, n: int) -> bytes:
    try:
        with open(p, "rb") as f:
            size = p.stat().st_size
            if size > n:
                f.seek(size - n)
                data = f.read()
                return b"[... solo el final ...]\n" + data[data.find(b"\n") + 1:]
            return f.read()
    except OSError:
        return b""


def _engine_where(w: int) -> str:
    """Qué hacía el motor w según su registro interno: «en Stray Hairs desde 02:14:31», «leyendo la foto»…"""
    lines = _tail_bytes(_engine_logdir(w) / ENGINE_LOG, 300_000).decode("utf-8", "replace").splitlines()
    import re
    state, last = "", ""
    for ln in lines:
        if not ln.startswith("[20"):
            continue
        t = ln[12:20]
        last = t
        m = re.search(r"\{plugin: ([^}]+?) \d+/\d+\} (Start processing|Processing finished)", ln)
        if m:
            state = (f"en {m.group(1)} desde {t}" if m.group(2) == "Start processing"
                     else f"acabó {m.group(1)} a las {t}")
        elif "Loading image" in ln:
            state = f"leyendo la foto desde {t}"
        elif "SaveImageToFile" in ln:
            state = f"guardando la foto desde {t}"
        elif "Image saved successfully" in ln:
            state = f"foto guardada a las {t}"
    return (state + (f" (última línea {last})" if last and last not in state else "")) if state else ""


def _gpu_snapshot() -> str:
    """«uso 99 % · 11.2 de 15.9 GB · 52 °C · 157 W · 2850 MHz · P2», o "" si no hay nvidia-smi."""
    if os.environ.get("RAWFLOW_SIN_APPS") == "1":
        return ""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu,"
                            "power.draw,clocks.sm,pstate", "--format=csv,noheader,nounits"],
                           capture_output=True, timeout=5, **core.TEXT,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        v = [x.strip() for x in (r.stdout or "").splitlines()[0].split(",")]
        return (f"uso {v[0]} % · {float(v[1]) / 1024:.1f} de {float(v[2]) / 1024:.1f} GB · {v[3]} °C · "
                f"{float(v[4]):.0f} W · {v[5]} MHz · {v[6]}")
    except Exception:  # noqa: BLE001
        return ""


def _system_snapshot(dest: Path) -> str:
    out = []
    try:
        import shutil
        out.append(f"Libre en el disco de las fotos: {shutil.disk_usage(dest).free / 1024 ** 3:.1f} GB")
    except Exception:  # noqa: BLE001
        pass
    try:
        import psutil
        vm = psutil.virtual_memory()
        out.append(f"Memoria del equipo: {vm.available / 1024 ** 3:.1f} GB libres de {vm.total / 1024 ** 3:.0f} GB · "
                   f"procesador al {psutil.cpu_percent(interval=0.3):.0f} %")
    except Exception:  # noqa: BLE001
        pass
    return "\n".join(out)


def _save_diag(reason: str, state: str, k: int, dest: Path) -> Path | None:
    """Guarda en «diagnostico» `AAAAMMDD-HHMMSS-retouch4me.txt` (resumen legible) y `.zip` (resumen + avisos, salida y
    registro interno de cada motor). Devuelve el .zip, o None si no se pudo (nunca para el paso)."""
    import zipfile
    from datetime import datetime
    try:
        from rawflow import __version__
        d = core.diag_dir()
        d.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        n = 2
        while (d / f"{stamp}-retouch4me.zip").exists():
            stamp = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{n}"
            n += 1
        body = [f"RawFlow {__version__} · Retouch4me · {datetime.now():%Y-%m-%d %H:%M:%S}", f"Motivo: {reason}", "",
                state or "(los motores no llegaron a arrancar)", ""]
        if os.environ.get("RAWFLOW_SIN_APPS") != "1":
            body += ["Tarjeta gráfica: " + (_gpu_snapshot() or "no pude leerla"),
                     "Reinicios del driver de la tarjeta (última hora): " + (", ".join(_gpu_resets(3600)) or "ninguno"),
                     "Apps pesadas abiertas: " + (", ".join(a for a, _ in gpu_hogs()) or "ninguna")]
        body.append(_system_snapshot(dest))
        text = "\n".join(body).rstrip() + "\n"
        (d / f"{stamp}-retouch4me.txt").write_text(text, encoding="utf-8")
        out = d / f"{stamp}-retouch4me.zip"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            z.writestr("resumen.txt", text)
            for w in range(k):
                suf = "" if w == 0 else f"-{w + 1}"
                for name in (f"retouch4me-avisos{suf}.txt", f"retouch4me-salida{suf}.log"):
                    if (WORK / name).is_file():
                        z.writestr(name, _tail_bytes(WORK / name, 1_500_000))
                for name in (ENGINE_LOG, "r4me_engine_events.bak"):
                    p = _engine_logdir(w) / name
                    if p.is_file():
                        z.writestr(f"motor-{w + 1}/{name}", _tail_bytes(p, 3_000_000))
        old = sorted(d.glob("*-retouch4me.zip"), key=lambda p: p.stat().st_mtime, reverse=True)[DIAG_KEEP:]
        for p in old:
            p.unlink(missing_ok=True)
            p.with_suffix(".txt").unlink(missing_ok=True)
        return out
    except Exception:  # noqa: BLE001
        return None


RUN: dict[str, object] = {}   # el arranque en curso: «snap» (estado para el diagnóstico), «slowest», «k»


def _slowed(durs: list[float], ref: float | None = None) -> tuple[float, float] | None:
    """(segundos por foto al principio, ahora) si el motor se frenó; None si va normal. Por proceso: `durs` son lo que
    tardó cada foto. El principio, sin la primera (lleva el arranque del motor). `ref`: lo que tardaba cada foto por
    proceso cuando iba sano antes en este evento (4.99): con él se juzga ya desde la 4.ª foto, y vale el más rápido."""
    import statistics
    known = ref is not None and ref > 0
    if len(durs) < (SLOW_MIN_KNOWN if known else SLOW_MIN_DONE):
        return None
    base = statistics.median(durs[1:6]) if len(durs) >= SLOW_MIN_DONE else None
    if known:
        base = ref if base is None else min(base, ref)
    now = statistics.median(durs[-3:])
    return (base, now) if now > max(SLOW_FACTOR * base, base + SLOW_MARGIN_S) else None


def _wait_driver(log, should_stop) -> None:
    """(4.99) Tras un reinicio del driver de la tarjeta, espera a que se asiente antes de arrancar motores nuevos."""
    log(f"   Espero {GPU_RESET_WAIT_S:.0f} s a que la tarjeta gráfica se recupere antes de arrancar los motores.")
    for _ in range(int(GPU_RESET_WAIT_S)):
        if should_stop():
            raise RuntimeError("Cancelado.")
        time.sleep(1.0)


def retouch(src: Path, dest: Path, log, should_stop=lambda: False, progress=lambda f: None,
            preset: str = PRESET, expected_total: int | None = None) -> int:
    """Retoca los JPEG de `src` con el preajuste de Arams y los deja en `dest` con el mismo nombre.
    Devuelve cuántas fotos retocadas hay en `dest`. Las que ya estaban hechas no se repiten.
    `expected_total`: fotos de TODO el evento (por tandas aún no están todas en `src`), para el «X de N · quedan».
    Si el motor se frena o se cae, se reinicia (hasta MAX_RESTARTS veces) y sigue con las que faltan."""
    restarts = free = grows = grew_from = 0            # `grew_from`: los motores que había antes de sumar más
    causes: list[str] = []                             # (4.99) por qué se reinició cada vez, para el resumen final
    slowest: list = [0.0, "", 0.0]                     # foto más lenta del paso: segundos, nombre, lo normal entonces
    t_all = time.monotonic()
    while True:
        try:
            n = _retouch_once(src, dest, log, should_stop, progress, preset, expected_total,
                              can_restart=restarts < MAX_RESTARTS and free < MAX_FREE_RESTARTS,
                              can_grow=grows < MAX_GROWS, grew_from=grew_from)
            _note_slowest(slowest)
            if RUN.get("snap") or causes:              # (solo si de verdad se retocó algo ahora)
                log(f"Retouch4me: resumen · {n} fotos · {_mmss(time.monotonic() - t_all)} · "
                    + (f"{len(causes)} reinicio{'s' if len(causes) > 1 else ''} ({'; '.join(causes)})" if causes
                       else "sin reinicios")
                    + (f" · la más lenta: {slowest[1]} ({slowest[0]:.0f} s; lo normal, {slowest[2]:.0f} s)"
                       if slowest[1] else ""))
            return n
        except _Restart as e:
            _note_slowest(slowest)
            if e.grow:                                 # (22-dic-2026) nada falló: caben más motores
                grows, grew_from = grows + 1, int(RUN.get("k") or 0)
                log(str(e))
                continue
            grew_from = 0
            reset = e.gpu_reset if e.gpu_reset is not None else _gpu_reset_recent()
            causes.append(_cause(str(e), reset))
            if e.progressed and free < MAX_FREE_RESTARTS:     # iba bien: arranco otro sin gastar reinicio
                free += 1
                log(f"   {e} Arranco el motor otra vez y sigo con las que faltan.")
            else:
                restarts += 1
                log(f"   {e} Reinicio el motor de Retouch4me ({restarts} de {MAX_RESTARTS}) y sigo con las que faltan.")
            _diag_and_log(str(e), dest, log)
            if reset:
                _wait_driver(log, should_stop)
        except Exception as e:  # noqa: BLE001
            if "Cancelado" not in str(e) and RUN.get("snap"):    # falla el paso (lo reintenta el pipeline)
                _diag_and_log(str(e), dest, log)
            raise


def _cause(msg: str, reset: bool) -> str:
    """Causa corta de un reinicio, para el resumen: «driver de la tarjeta», «se frenó»…"""
    if reset or "driver" in msg:
        return "driver de la tarjeta"
    for clave, txt in (("se frenó", "se frenó"), ("se cayó", "fotos seguidas sin retocar"),
                       ("sin acabar ninguna", "atascado"), ("se cortaron", "se cortaron sin aviso")):
        if clave in msg:
            return txt
    return msg[:60]


def _note_slowest(slowest: list) -> None:
    s = RUN.get("slowest")
    if isinstance(s, list) and s and s[0] > slowest[0]:
        slowest[:] = list(s)


def _diag_and_log(reason: str, dest: Path, log) -> None:
    """Guarda el diagnóstico del arranque que acaba de fallar y deja en el registro UNA línea con lo esencial."""
    snap = RUN.get("snap")
    full, short = snap() if callable(snap) else ("", "")
    zip_ = _save_diag(reason, full, int(RUN.get("k") or 1), Path(dest))
    gpu = _gpu_snapshot()
    log("   Diagnóstico: " + "; ".join(x for x in (short, ("tarjeta " + gpu) if gpu else "") if x)
        + (f" · todo en «diagnostico/{zip_.name}»" if zip_ else ""))
    RUN.pop("snap", None)


def _drop_tmp(dest: Path) -> None:
    """Borra las fotos a medias. (22-dic-2026, revisión) Un motor recién parado puede tener la suya abierta un instante:
    Windows no deja borrarla y ese error paraba el paso (sin haber fallado ninguna foto). Se insiste un momento y, si no,
    se queda: la borra el arranque siguiente y nunca cuenta como foto."""
    for _ in range(6):
        left = False
        for p in dest.glob(TMP_PREFIX + "*"):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                left = True
        if not left:
            return
        time.sleep(0.3)


def _retouch_once(src: Path, dest: Path, log, should_stop, progress, preset: str, expected_total: int | None,
                  can_restart: bool = True, can_grow: bool = False, grew_from: int = 0) -> int:
    RUN.clear()
    src, dest = Path(src), Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    _drop_tmp(dest)                                    # restos de un intento cortado
    photos = _jpgs(src)
    if not photos:
        raise RuntimeError(f"No hay JPEG en «{src}».")
    done_names = {p.name for p in dest.glob("*.jp*g") if p.stat().st_size > 100_000} if dest != src else set()
    todo = [p for p in photos if p.name not in done_names]
    already = len(photos) - len(todo)
    if not todo:
        log(f"Retouch4me: las {len(photos)} fotos ya estaban retocadas.")
        return len(photos)
    chain = plan(preset)
    warm_wait(log)                                     # (4.65) el motor calentado durante Imagen, ya terminado
    if already:
        log("Retouch4me: " + core.resume_text(already, len(todo)))
    stop_file = WORK / "retouch4me-parar"
    WORK.mkdir(parents=True, exist_ok=True)
    stop_file.unlink(missing_ok=True)
    items = [{"in": str(p), "tmp": str(dest / (TMP_PREFIX + p.name)), "out": str(dest / p.name)} for p in todo]
    LAST_DECISION[0] = ""
    if os.environ.get("RAWFLOW_SIN_APPS") != "1":
        close_headless_resolve(log)                   # (5.19) antes de contar la memoria libre: así caben 3 motores
    k = processes(len(items))
    if LAST_DECISION[0]:
        log(LAST_DECISION[0])
    real = os.environ.get("RAWFLOW_SIN_APPS") != "1"
    aviso = gpu_warning() if real else ""
    warn = [""]                                       # aviso corto que va DETRÁS de la cuenta en «EN MARCHA»
    if aviso:
        log("⚠ " + aviso)
        warn[0] = aviso.split(":")[0]
    key = str(dest)
    ref_eff = _HEALTHY.get(key)                       # (4.99) s/foto sano de este evento (repartido entre motores)
    # lo mismo, por proceso. (22-dic-2026) Si se midió con otro número de motores, con el MAYOR de los dos: 14 s con 3
    # motores son 42 s cada uno, y uno solo va igual o más deprisa (23-26 s). Así un motor sano con DaVinci abierto no
    # parece «frenado», y uno que nace lento de verdad (191 s, la 4.99) sí se nota.
    ref = ref_eff * max(k, _HEALTHY_K.get(key, k)) if ref_eff else None
    can_grow = k > grew_from and can_grow and _may_grow(k)   # (el último cambio no sirvió: no se intenta más)
    vram: collections.deque = collections.deque()   # [(cuándo, MB libres)] del último rato, con los motores en marcha
    vram_t = 0.0                                      # cuándo toca volver a mirarla
    hogs_seen = {a for a, _ in gpu_hogs()} if real else set()   # las que ya estaban (ya avisadas si estorbaban)
    hog_t = [time.monotonic()]
    nogui_t = [time.monotonic()]
    parts =[list(range(i, len(items), k)) for i in range(k)]   # foto i → proceso i % k (cada uno, su parte)
    env0 = dict(os.environ, ELECTRON_RUN_AS_NODE="1")
    for v in ("NODE_OPTIONS", "ELECTRON_NO_ASAR", "RF_FD", "RF_FILE"):
        env0.pop(v, None)
    lines: queue.Queue[tuple[int, str | None]] = queue.Queue()
    procs: list[subprocess.Popen] = []
    early: collections.deque = collections.deque()   # avisos leídos mientras arrancaban los motores, y cuándo llegaron
    for old in WORK.glob("retouch4me-trabajo-*.json"):      # los de otra vez con más procesos: fuera
        old.unlink(missing_ok=True)
    for w, idx in enumerate(parts):
        job_file = WORK / ("retouch4me-trabajo.json" if w == 0 else f"retouch4me-trabajo-{w + 1}.json")
        _engine_logdir(w).mkdir(parents=True, exist_ok=True)
        job_file.write_text(json.dumps({"logDir": str(_engine_logdir(w)), "stopFile": str(stop_file),
                                        "plugins": chain, "quality": 100, "items": [items[i] for i in idx]},
                                       ensure_ascii=False), encoding="utf-8")
        procs.append(_start_worker(w, job_file, env0, lines))
        if w < k - 1:
            # Escalonados: el siguiente motor arranca cuando este ya cargó sus plugins. Arrancando los 3 a la vez, a
            # veces uno no cargaba («código 3», 24-nov-2026) y se repetía todo el paso. Cuesta ~1 s por motor.
            t_w = time.monotonic()
            while time.monotonic() - t_w < 90:
                try:
                    got = lines.get(timeout=1.0)
                except queue.Empty:
                    if should_stop():
                        break
                    continue
                early.append((*got, time.monotonic()))
                if got[0] == w and (got[1] is None or got[1].startswith(("READY", "FATAL", "LOADERR"))):
                    break

    total = len(todo)
    ok_n, errors, loaderr, durs = 0, [], [], []
    streak = 0                                        # fotos seguidas que fallaron
    t_start = last_seen = last_done = time.monotonic()
    cur = [-1] * k                                    # foto en curso de cada proceso (índice en `items`)
    photo_t0 = [t_start] * k
    ready_n = ended = finished_n = 0
    rcs: list[int | None] = [None] * k
    # (4.99) lo que hace falta para el diagnóstico si algo falla
    done_w = [0] * k                                  # fotos hechas por cada motor
    mem_w = [0] * k                                   # memoria del motor tras su última foto (MB)
    said_exit = [False] * k                           # salió por Node («EXIT»): si no, lo cerró su parte nativa
    rc_own: list[int | None] = [None] * k          # código con que salió SOLO (antes de que RawFlow lo parara)
    killed = [False] * k                              # RawFlow lo paró
    tail_w = [collections.deque(maxlen=6) for _ in range(k)]   # sus últimas señales (sin PROG)
    prog_w = [""] * k                                 # su último PROG
    lost_w = [""] * k                                 # la foto a cuya mitad salió
    slowest = RUN.setdefault("slowest", [0.0, "", 0.0])
    RUN["k"] = k

    def pace() -> float:
        """Segundos por foto de CADA proceso: media de las ya hechas en este evento (sin la primera, que lleva el
        arranque del motor), o lo típico con CINEMA mientras no hay datos. Con k procesos salen k a la vez."""
        d = durs[1:] or durs
        return max(0.1, sum(d) / len(d)) if d else 55.0

    # 15-dic-2026 (boda de 282 fotos, motores reiniciados a las 17:19 con 164 hechas): la barra iba con las fotos del
    # TRAMO (18 de 118 = 15 %) mientras la cuenta decía 182 de 282 (65 %); y el aviso de DaVinci TAPABA la cuenta en
    # «EN MARCHA», así que la pantalla sacaba el número de esa barra equivocada («20 de 282»). Ahora barra, cuenta y
    # lo que falta salen de las mismas fotos: las de todo el evento.
    all_n = max(expected_total or 0, already + len(todo))
    eta_last = [0.0, time.monotonic()]                 # (lo que faltaba al acabar la última foto, cuándo)

    def lane() -> None:
        live.set("ret", count_text(already, ok_n, all_n, sep=",", unit="fotos")
                 + (f"  ·  {pace() / k:.0f} s por foto" if durs else "")
                 + (f" ({k} a la vez)" if k > 1 else "") + "  ·  CINEMA"
                 + (f"  ·  ⚠ {warn[0]}" if warn[0] else ""))

    def stop_all():
        vivos = [(j, p) for j, p in enumerate(procs) if p.poll() is None]
        for j, p in vivos:
            killed[j] = True
            p.kill()
        t_end = time.monotonic() + 5                   # (22-dic-2026, revisión) a que suelten sus archivos y la memoria
        for _, p in vivos:                             # de la tarjeta, antes de borrar lo que quedó a medias
            try:
                p.wait(timeout=max(0.1, t_end - time.monotonic()))
            except Exception:  # noqa: BLE001  (no se deja cerrar: se sigue)
                pass

    def snap() -> tuple[str, str]:
        """(texto completo, resumen de una línea) de cómo estaba cada motor al fallar."""
        now_ = time.monotonic()
        full = [f"Fotos: {already + ok_n} de {already + total} hechas ({ok_n} en este arranque, que lleva "
                f"{_mmss(now_ - t_start)}) · {k} motor{'es' if k > 1 else ''} a la vez",
                f"Ritmo: {pace():.0f} s por foto en cada motor" + (f" · cuando iba bien en este evento, {ref:.0f} s"
                                                                     if ref else "")
                + (f" · la más lenta: {slowest[1]} ({slowest[0]:.0f} s)" if slowest[1] else ""),
                f"Errores de fotos en este arranque: {len(errors)}" + (f" (la última: {errors[-1]})" if errors else "")]
        short = []
        for j in range(k):
            name = Path(items[cur[j]]["in"]).name if cur[j] >= 0 else ""
            where = _engine_where(j)
            if rc_own[j] is not None:
                how = (f"salió solo con código {rc_own[j]}" + ("" if said_exit[j] else
                       " SIN despedirse (lo cerró su parte nativa o Windows)"))
            elif killed[j]:
                how = "vivo hasta que RawFlow lo paró"
            else:
                how = "vivo"
            full.append(f"Motor {j + 1}: {how} · {done_w[j]} fotos hechas"
                        + (f" · en {name} desde hace {_mmss(now_ - photo_t0[j])}" if name else
                           f" · salió a mitad de {lost_w[j]}" if lost_w[j] else " · sin foto en curso")
                        + (f" (progreso {prog_w[j]})" if name and prog_w[j] else "")
                        + (f" · {where}" if where else "") + (f" · memoria {mem_w[j]} MB" if mem_w[j] else "")
                        + (" · últimas señales: " + " | ".join(tail_w[j]) if tail_w[j] else ""))
            short.append(f"motor {j + 1} "
                         + (f"en {name} ({_mmss(now_ - photo_t0[j])}{', ' + where if where else ''})" if name
                            else f"a mitad de {lost_w[j]}{', ' + where if where else ''}" if lost_w[j]
                            else "sin foto")
                         + (f", salió solo con código {rc_own[j]}{'' if said_exit[j] else ', sin despedirse'}"
                            if rc_own[j] is not None else ""))
        return "\n".join(full), ", ".join(short)
    RUN["snap"] = snap
    lane()                                             # (un tramo nuevo sigue la cuenta del evento: 164 de 282)
    progress(already / all_n)

    try:
        while ended < k:
            if should_stop():
                stop_file.touch()                          # cada motor corta la foto en curso y sale
                for p in procs:
                    try:
                        p.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        p.kill()
                raise RuntimeError("Cancelado.")
            # primero, lo leído al arrancar. (1-ene-2027) Con la hora a la que llegó: si el primer motor acababa una foto mientras los otros cargaban, su «empiezo» y su
            # «acabé» se leían juntos y salía «0 s por foto · quedan 0 s» (o una división por cero)
            llego = None
            try:
                if early:
                    w, line, llego = early.popleft()
                else:
                    w, line = lines.get(timeout=1.0)
            except queue.Empty:
                w, line = -1, ""
            now = time.monotonic()
            llego = llego or now
            if can_grow and ready_n and now >= vram_t:
                libre_mb = _gpu_free_mb()                   # (≈50 ms cada 10 s; solo si caben menos motores que el tope)
                vram_t = now + GROW_EVERY_S
                if libre_mb is not None:
                    vram.append((now, libre_mb))
                    while now - vram[0][0] > GROW_WINDOW_S * 1.5:
                        vram.popleft()
                else:                                       # (22-dic-2026, revisión) la tarjeta no contesta (su programa
                    vram.clear()                            # espera hasta 5 s): se cuenta de cero y se prueba al minuto,
                    vram_t = now + 60                       # no en cada señal del motor
            # (10-dic-2026, «Boda - 9 dic 2026»: de 02:50 a 04:59 ninguna foto acabó, pero los motores seguían mandando
            # PROG y el vigilante de abajo, que mira CUALQUIER señal, no saltaba: 2 h 9 min perdidas). Vale lo acabado:
            # sin ninguna foto terminada en 10× lo normal (mín. 10 min), o una foto que lleva eso, se corta y se sigue.
            if ready_n:
                stuck_lim = max(STUCK_MIN_S, min(pace(), ref or pace()) * STUCK_FACTOR)
                oldest = min([photo_t0[j] for j in range(k) if cur[j] >= 0] or [now])
                idle = max(now - last_done, now - oldest)
                if idle > stuck_lim:
                    stop_all()
                    msg = f"Retouch4me lleva {_mmss(idle)} sin acabar ninguna foto ({ok_n} de {total} en este tramo)"
                    if can_restart:
                        raise _Restart(msg + ".", progressed=ok_n >= FREE_RESTART_MIN_OK)
                    raise RuntimeError(msg + ": reintento con las que faltan.")
            if line is None:                                # ese proceso terminó
                if 0 <= w < k:
                    if not killed[w]:
                        try:
                            rc_own[w] = procs[w].poll()
                        except Exception:  # noqa: BLE001
                            pass
                        if rc_own[w] is None:
                            rc_own[w] = -999                 # (terminó, sin código legible)
                    if cur[w] >= 0:                         # se fue a mitad de foto: que lo diga el diagnóstico
                        lost_w[w] = f"{Path(items[cur[w]]['in']).name} ({_mmss(now - photo_t0[w])})"
                    cur[w] = -1
                ended += 1
                continue
            if not line:
                # vigilante: sin señal de NINGÚN motor mucho más de lo normal → cortar y reintentar las que faltan
                if now - last_seen > (max(300.0, pace() * 6) if ok_n else 600.0):
                    stop_all()
                    msg = f"El motor de Retouch4me dejó de avanzar ({ok_n} de {total})"
                    if can_restart:                         # (1-ene-2027) como el que se atasca dando señales: otro motor, sin gastar un intento del paso
                        raise _Restart(msg + ".", progressed=ok_n >= FREE_RESTART_MIN_OK)
                    raise RuntimeError(msg + ": reintento con las que faltan.")
                busy = [min(0.95, (now - photo_t0[j]) / pace()) for j in range(k) if cur[j] >= 0]
                if busy:                                    # barra suave dentro de cada foto (por tiempo)
                    progress((already + ok_n + sum(busy)) / all_n)
                    lane()                                  # (la cuenta no caduca en «EN MARCHA» si una foto tarda)
                    if eta_last[0]:                         # lo que falta, bajando con el reloj (no caduca a los 90 s);
                        left_n = all_n - already - ok_n     # nunca menos que las fotos que aún ni empezaron
                        floor = max(0, left_n - len(busy)) * (eta_last[0] / max(1, left_n + 0.0))
                        live.set_eta(STEP_RET, max(floor, eta_last[0] - (now - eta_last[1])))
                if real and now - nogui_t[0] > NOGUI_CHECK_S:
                    nogui_t[0] = now
                    if close_headless_resolve(log):
                        hogs_seen.discard("DaVinci Resolve")    # si luego lo abres TÚ, sí se avisa
                        hog_t[0] = now - HOG_CHECK_S - 1        # y se mira ya si queda otra app (quita el aviso)
                if real and now - hog_t[0] > HOG_CHECK_S:
                    # (4.99) una app pesada abierta A MITAD del paso (el 10-dic a las 05:10 DaVinci Resolve ocupaba
                    # 10 GB y nadie lo dijo hasta el siguiente arranque): se avisa en cuanto aparece
                    hog_t[0] = now
                    hogs_now = [a for a, _ in gpu_hogs()]
                    if "DaVinci Resolve" in hogs_now and close_headless_resolve(log):
                        hogs_now = [a for a, _ in gpu_hogs()]
                    if warn[0] and not hogs_now:            # (se cerró: el aviso sale de «EN MARCHA»)
                        warn[0] = ""
                        lane()
                    for app in [a for a in hogs_now if a not in hogs_seen]:
                        hogs_seen.add(app)
                        msg = (f"{app} se abrió y usa la tarjeta gráfica: Retouch4me irá más lento mientras siga "
                               "abierto. Ciérralo para que vaya a su ritmo.")
                        log("⚠ " + msg)
                        warn[0] = f"{app} abierto: va más lento"
                        lane()
                continue
            last_seen = now
            kind, _, rest = line.partition(" ")
            if 0 <= w < k:                                  # (4.99) para el diagnóstico
                if kind == "PROG":
                    prog_w[w] = rest.rpartition(" ")[2]
                elif kind != "MEM":
                    tail_w[w].append(f"{datetime.now():%H:%M:%S} {line[:140]}")
                if kind == "MEM":
                    try:
                        mem_w[w] = int(rest.split()[-1])
                    except (ValueError, IndexError):
                        pass
                elif kind == "EXIT":
                    said_exit[w] = True
                elif kind == "CRASH":
                    log(f"   Retouch4me (motor {w + 1}): error interno del guion: {rest[:200]}")
            if kind in ("READY", "OK", "ERR"):
                last_done = now
            if kind == "READY":
                ready_n += 1
                if ready_n == 1:
                    log(f"Retouch4me: motor listo ({' → '.join(p['id'] for p in chain)}) · {total} fotos"
                        + (f" · {k} a la vez" if k > 1 else ""))
            elif kind == "START":
                j = int(rest)
                cur[w], photo_t0[w] = (parts[w][j] if 0 <= j < len(parts[w]) else -1), llego
            elif kind == "OK":
                ok_n += 1
                durs.append(llego - photo_t0[w])
                if 0 <= w < k:
                    done_w[w] += 1
                    if durs[-1] > slowest[0] and 0 <= cur[w] < len(items):
                        slowest[:] = [durs[-1], Path(items[cur[w]]["in"]).name, pace()]
                cur[w] = -1
                left = all_n - already - ok_n
                progress((already + ok_n) / all_n)
                # lo que falta: con el ritmo de las ÚLTIMAS fotos (si el equipo se calienta o vienen fotos de grupo,
                # se nota enseguida) mezclado con la media del evento; con k procesos, k fotos a la vez
                recent = durs[-25:] if len(durs) > 3 else durs
                eta_pace = (0.6 * (sum(recent) / len(recent)) + 0.4 * pace()) / k
                log(f"Retouch4me: {count_text(already, ok_n, all_n, unit='retocadas')}  ·  {pace() / k:.0f} s por foto"
                    + (f"  ·  quedan {_mmss(eta_pace * left)}" if left > 0 else ""))
                lane()
                live.set_eta(STEP_RET, eta_pace * left)
                eta_last[:] = [eta_pace * left, now]
                streak = 0
                slow = _slowed(durs, ref) if can_restart and left > 0 else None
                if slow:
                    stop_all()
                    raise _Restart(f"El motor se frenó: {slow[1]:.0f} s por foto (cuando iba bien, {slow[0]:.0f} s).")
                if len(durs) >= SLOW_MIN_DONE:              # (4.99) el ritmo sano del evento, para los arranques nuevos
                    import statistics
                    eff = statistics.median(durs[1:6]) / k
                    if eff > 0 and (key not in _HEALTHY or eff < _HEALTHY[key] or _HEALTHY_K.get(key, k) != k):
                        _HEALTHY[key], _HEALTHY_K[key] = eff, k
                if vram and now - vram[0][0] >= GROW_WINDOW_S:
                    # (22-dic-2026) DaVinci se cerró (o soltó memoria) a mitad del paso: antes se seguía con los motores
                    # del principio hasta el final (1 → 26 s por foto; 3 → 14 s). Se decide al ACABAR una foto, para no
                    # tirar casi nada, y con lo MENOS que hubo libre en todo el rato (ver _can_grow)
                    libres = min(f for _, f in vram)
                    more = _can_grow(k, left, libres)
                    if more:
                        stop_all()
                        raise _Restart(f"Retouch4me: la tarjeta gráfica quedó libre ({libres / 1024:.1f} GB): sigo con "
                                       f"{more} motores en vez de {k} (más rápido).", grow=True)
            elif kind == "ERR":
                p_ = rest.split(" ", 2)
                j = int(p_[0]) if p_ and p_[0].lstrip("-").isdigit() else -1
                i = parts[w][j] if 0 <= j < len(parts[w]) else -1
                name = Path(items[i]["in"]).name if 0 <= i < len(items) else "?"
                why = p_[2] if len(p_) > 2 else rest
                errors.append(f"{name}: {why}")
                cur[w] = -1
                log(f"   Retouch4me no pudo con {name} ({why})" + (f" · motor {w + 1}" if k > 1 else ""))
                streak += 1
                if can_restart and streak >= ERR_STREAK:
                    stop_all()
                    raise _Restart(f"El motor se cayó: {streak} fotos seguidas sin retocar ({why[:80]}).")
            elif kind in ("LOADERR", "FATAL"):
                loaderr.append(rest)
            elif kind in ("END", "STOPPED"):
                finished_n += kind == "END"
            # PROG: solo señal de vida (el motor reinicia su cuenta en cada plugin)
        for j, p in enumerate(procs):
            rcs[j] = p.wait(timeout=30)
    finally:
        stop_all()
        _drop_tmp(dest)
    if loaderr or ready_n < k:
        raise EngineUnavailable("el motor no cargó los plugins"
                                + (f" ({loaderr[0]})" if loaderr else f" (código {next((c for c in rcs if c), None)})"))
    if errors or finished_n < k:
        # (el diagnóstico de este arranque lo guarda retouch() al recibir el error: avisos, salida y registro interno)
        if not errors and can_restart and ok_n > 0:
            # (10-dic-2026) los motores se cortaron sin error a mitad de foto (reinicio del driver de la tarjeta):
            # antes se gastaba un intento del paso entero; ahora se arranca otro motor al momento
            reset = _gpu_reset_recent()
            quiet = [j for j in range(k) if rc_own[j] is not None and not said_exit[j]]
            why = ("Windows reinició el driver de la tarjeta gráfica y los motores se cortaron"
                   if reset else "Los motores se cortaron a mitad de foto"
                   + (" sin despedirse (los cerró su parte nativa, no RawFlow)" if quiet else ""))
            raise _Restart(f"{why} ({ok_n} de {total} hechas en este tramo).",
                           progressed=ok_n >= FREE_RESTART_MIN_OK, gpu_reset=reset)
        msg = f"Retouch4me: {len(errors) or total - ok_n} fotos sin retocar"
        raise RuntimeError(msg + (f" ({errors[0]})" if errors else "") + ": reintento con las que faltan.")
    log(f"✓  Retouch4me: {already + ok_n} fotos retocadas con {preset} en «{dest.name}» "
        f"(motor directo{f', {k} a la vez' if k > 1 else ''}, {_mmss(time.monotonic() - t_start)}).")
    if sys.platform == "darwin":                       # (4.65) el Mac aprende si le va mejor 1 motor o 2
        record_pace(k, pace() / k, ok_n)
    return already + ok_n


def _start_worker(w: int, job_file: Path, env0: dict, lines: queue.Queue, flags: int = 0) -> subprocess.Popen:
    """Arranca un proceso del motor con su trabajo; sus avisos llegan a `lines` como (w, línea) y (w, None) al salir.
    `flags`: lo que se añade al crearlo en Windows (la prioridad del que adelanta fotos)."""
    env = dict(env0)
    noise = open(WORK / ("retouch4me-salida.log" if w == 0 else f"retouch4me-salida-{w + 1}.log"), "w",
                 encoding="utf-8")                    # lo que imprime el motor suelto
    if sys.platform == "win32":                       # Windows no hereda descriptores sueltos: los avisos van a un
        chan = WORK / ("retouch4me-avisos.txt" if w == 0 else f"retouch4me-avisos-{w + 1}.txt")   # archivo que se sigue
        chan.write_text("", encoding="utf-8")
        env["RF_FILE"] = str(chan)
        try:
            proc = subprocess.Popen([str(BIN), str(worker_js()), str(job_file)], stdin=subprocess.PIPE,
                                    stdout=noise, stderr=subprocess.STDOUT, env=env, cwd=str(WORK),
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | flags)
        finally:
            noise.close()

        def reader():
            buf = ""
            with open(chan, encoding="utf-8", errors="replace") as f:
                while True:
                    chunk = f.read()
                    if chunk:
                        buf += chunk
                        *full, buf = buf.split("\n")
                        for line in full:
                            lines.put((w, line.rstrip("\r")))
                        continue
                    if proc.poll() is not None:           # el motor salió: lo último que dejara escrito y fin
                        rest = f.read()
                        for line in (buf + rest).split("\n"):
                            if line.strip():
                                lines.put((w, line.rstrip("\r")))
                        break
                    time.sleep(0.2)
            lines.put((w, None))
    else:
        rfd, wfd = os.pipe()                          # canal de avisos del trabajador (ver r4m_worker.js)
        env["RF_FD"] = str(wfd)
        try:
            proc = subprocess.Popen([str(BIN), str(worker_js()), str(job_file)], stdin=subprocess.PIPE,
                                    stdout=noise, stderr=subprocess.STDOUT, env=env, cwd=str(WORK),
                                    pass_fds=(wfd,))
        finally:
            os.close(wfd)
            noise.close()

        def reader():
            with os.fdopen(rfd, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    lines.put((w, line.rstrip("\n")))
            lines.put((w, None))
    threading.Thread(target=reader, daemon=True).start()
    return proc


def count_text(already: int, done_now: int, total: int, sep: str = "", unit: str = "") -> str:
    """(20-dic-2026, MEJORAS-400 nº 130) «151 de 479» y, en un paso retomado, de dónde salen: «151 de 479 (112 de antes
    + 39 ahora)». Así el ritmo y el «quedan» (que solo cuentan lo de ahora, nº 102) se entienden."""
    f = (lambda n: f"{n:,}") if sep else str
    out = f"{f(already + done_now)} de {f(total)}" + (f" {unit}" if unit else "")   # («de 14 fotos» seguido)
    if already > 0:
        out += f" ({f(already)} de antes + {f(done_now)} ahora)"
    return out


def processes(n_fotos: int) -> int:
    """Cuántos motores a la vez. Medido (24-nov-2026, RTX 5070 Ti 16 GB): 1 → 23 s por foto, 3 → 16 s, fotos
    idénticas byte a byte. Cada motor ocupa ≈3,5 GB de la tarjeta: se usan los que quepan en la memoria LIBRE de la
    tarjeta (con margen), como mucho 3. Mac: 1 (memoria compartida con todo el sistema; sin medir).
    RAWFLOW_R4M_PROCESOS (⚙ General › «Fotos de Retouch4me a la vez») lo fija; 1 = como antes.
    (22-dic-2026) En Windows lo fijado es un MÁXIMO: nunca más motores de los que caben. «XV años - 19 dic 2026», con 4
    fijados y DaVinci abierto (3,8 GB libres): 4 motores peleando por la memoria, 10 min sin acabar ninguna foto, los 3
    reinicios gastados y 30 fotos en 26 min (52 s por foto); con 1 motor y DaVinci abierto, medido, 26 s por foto."""
    fijo = _fixed()
    n = fijo
    if n <= 0 or _capped():
        n = n or 1
        tope = fijo or MAX_PROCS
        if sys.platform == "darwin":
            n = mac_engines(n_fotos)
        if sys.platform == "win32":
            # 25-nov-2026 (revisión): era UNA lectura de nvidia-smi; si tardaba o la tarjeta aún soltaba memoria de
            # las apps recién cerradas, iba con 1 motor TODO el paso (≈23 s/foto en vez de ≈16,5) sin decir nada. Se
            # reintenta si no responde y, si da menos de 3, se vuelve a mirar unos segundos (vale la ÚLTIMA lectura).
            free = None
            for _ in range(3):
                free = _gpu_free_mb()
                if free is not None:
                    break
                time.sleep(2)
            t0 = time.time()
            want = min(tope, MAX_PROCS, n_fotos)         # (revisión 26-nov-2026: con 1-2 fotos esperaba 20 s para nada)
            while free is not None and _fit(free) < want and time.time() - t0 < 20:
                time.sleep(4)
                free = _gpu_free_mb() or free
            if free is not None:
                n = min(tope, _fit(free))
            sale = min(n, n_fotos)
            LAST_DECISION[0] = (f"Retouch4me: {sale} motor{'es' if sale > 1 else ''} a la vez · "
                                + (f"{free / 1024:.1f} GB libres en la tarjeta" if free is not None
                                   else "no pude leer la tarjeta gráfica")
                                + (f" (en Ajustes tienes {fijo}: no caben más)" if fijo > n else ""))
    return max(1, min(n, n_fotos))


def _fixed() -> int:
    """Los motores fijados en ⚙ General (0 = Automático)."""
    try:
        return max(0, int(os.environ.get("RAWFLOW_R4M_PROCESOS", "0")))
    except ValueError:
        return 0


def _capped() -> bool:
    """¿Lo fijado se recorta a lo que cabe en la tarjeta? Solo en Windows (en el Mac no hay cómo leerla) y nunca en las
    pruebas con programas simulados."""
    return sys.platform == "win32" and os.environ.get("RAWFLOW_SIN_APPS") != "1"


def _fit(free: float) -> int:
    """Motores que caben en `free` MB libres de la tarjeta, con margen (mínimo 1)."""
    return max(1, int((free - 1500) // VRAM_PER_PROC))


def _may_grow(k: int) -> bool:
    """¿Tiene sentido vigilar la tarjeta por si caben más motores? (Windows, y con menos de los que podría)"""
    return _capped() and k < min(_fixed() or MAX_PROCS, MAX_PROCS)


def _can_grow(k: int, left: int, free: float | None) -> int:
    """Motores que cabrían en total si con los `k` que ya trabajan quedara sitio para alguno más; 0 si no compensa.
    `free`: MB libres CON los `k` motores cargados, y el MÍNIMO de un rato largo (GROW_WINDOW_S), no una lectura: un
    motor suelta su memoria un momento entre foto y foto (medido el 22-dic-2026 con 2 motores de verdad: 9-10 GB libres
    justo al acabar una, 4 a mitad de foto) y parecía que cabía otro sin ser cierto."""
    if free is None or left < GROW_MIN_LEFT or not _may_grow(k):
        return 0
    n = min(_fixed() or MAX_PROCS, MAX_PROCS, k + max(0, int((free - 1500) // VRAM_PER_PROC)), left)
    return n if n > k else 0


LAST_DECISION = [""]          # cómo se eligió el nº de motores (para el registro)

# ---------------------------------------------------------------- (4.65, mejora 5) Mac: ¿1 motor o 2? Lo mide él mismo
PACE_FILE = WORK / "retouch4me-motores.json"      # {"1": [s/foto, …], "2": […]} de eventos reales de ESTE equipo
MAC_MIN_RAM = 24 * 1024 ** 3                      # con menos memoria (compartida con la gráfica), siempre 1 motor
MAC_EXPLORE_EVERY = 6                             # cada tantos eventos se vuelve a probar el que va perdiendo


def _paces() -> dict[str, list[float]]:
    try:
        d = json.loads(PACE_FILE.read_text(encoding="utf-8"))
        return {k: [float(x) for x in v][-8:] for k, v in d.items() if k in ("1", "2")}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def record_pace(k: int, s_per_photo: float, n_fotos: int) -> None:
    """Ritmo real de un evento (segundos por foto con k motores, ya repartido). Solo con 10 fotos o más (con menos
    manda el arranque) y nunca en pruebas."""
    if n_fotos < 10 or s_per_photo <= 0 or k not in (1, 2) or os.environ.get("RAWFLOW_SIN_APPS") == "1":
        return
    d = _paces()
    d.setdefault(str(k), []).append(round(s_per_photo, 2))
    d[str(k)] = d[str(k)][-8:]
    try:
        PACE_FILE.parent.mkdir(parents=True, exist_ok=True)
        PACE_FILE.write_text(json.dumps(d), encoding="utf-8")
    except OSError:
        pass


def mac_engines(n_fotos: int) -> int:
    """5-dic-2026 (4.65): en el Mac iba siempre 1 motor («sin medir»). En Windows, de 1 a 3 motores se pasó de 23 a
    16 s por foto; en el Mac la gráfica y la memoria son compartidas y sin ventilador puede no compensar. Así que el
    Mac lo MIDE con sus eventos: si tiene memoria de sobra (24 GB o más y 8 GB libres) prueba 2 motores una vez; luego
    usa el que vaya más rápido (mediana de sus eventos) y cada 6 eventos vuelve a probar el otro, por si cambió."""
    import statistics
    try:
        import psutil
        vm = psutil.virtual_memory()
        roomy = vm.total >= MAC_MIN_RAM and vm.available >= 8 * 1024 ** 3
    except Exception:  # noqa: BLE001
        roomy = False
    if not roomy or n_fotos < 10:
        LAST_DECISION[0] = "Retouch4me: 1 motor (el Mac no tiene memoria de sobra para 2)" if not roomy else ""
        return 1
    d = _paces()
    one, two = d.get("1", []), d.get("2", [])
    if not two:
        LAST_DECISION[0] = "Retouch4me: pruebo 2 motores a la vez en este Mac (se mide y se queda el más rápido)"
        return 2
    if not one:
        LAST_DECISION[0] = "Retouch4me: pruebo 1 motor para compararlo con 2"
        return 1
    m1, m2 = statistics.median(one), statistics.median(two)
    best, other = (2, 1) if m2 < m1 * 0.95 else (1, 2)
    runs = len(one) + len(two)
    pick = other if runs % MAC_EXPLORE_EVERY == 0 else best
    LAST_DECISION[0] = (f"Retouch4me: {pick} motor{'es' if pick > 1 else ''} · medido en este Mac: 1 → {m1:.0f} s/foto,"
                        f" 2 → {m2:.0f} s/foto" + (" (vuelvo a probar el otro)" if pick != best else ""))
    return pick


# ---------------------------------------------------------------- (4.65, mejora 4) calentar el motor antes de tiempo
_WARM: dict[str, object] = {"proc": None, "t0": 0.0, "dir": None, "dicho": False}
WARM_MAX_S = 150.0
CANNOT = "⚠ Retouch4me no puede retocar"     # (la ventana deja este aviso puesto: hay que hacer algo antes de su paso)


def _cannot(notes: str) -> str:
    """Por qué ese motor no podrá con ninguna foto (la cuenta, la licencia, un plugin que no carga); «» si no es eso."""
    for ln in notes.splitlines():
        kind, _, rest = ln.partition(" ")
        p = rest.split(" ", 2) + ["", "", ""]
        if kind == "LOADERR":
            return f"no carga {p[0].strip(chr(34))}: {p[2].strip()}"[:110]
        if kind == "FATAL":
            return rest.partition(" ")[2].strip()[:110] or "su motor no arranca"
        if kind == "ERR" and p[1].isdigit() and int(p[1]) in STOP_CODES:
            return p[2].strip()[:110]
    return ""


def _say_cannot(log, why: str = "") -> None:
    """Se sabe media hora antes, o más: da tiempo a arreglarlo. Una vez por evento."""
    if not _WARM.get("dicho"):
        _WARM["dicho"] = True
        log(f"{CANNOT} en este momento{f' ({why})' if why else ''}: ábrelo y mira si pide entrar con tu cuenta o actualizar "
            "algo, antes de que llegue su paso.")


def _warm_watch(proc, d: Path, log) -> None:
    """(23-dic-2026) Si el motor de calentar no pudo con su foto por la cuenta o por un plugin, se dice YA. Hasta llegar al
    paso de Retouch4me no se sabía: el evento se paraba ahí, con la noche por delante."""
    try:
        proc.wait(timeout=WARM_MAX_S)
        why = _cannot((d / "avisos.txt").read_text(encoding="utf-8", errors="replace"))
    except (subprocess.TimeoutExpired, OSError):
        return
    if why:
        _say_cannot(log, why)


def warm_up(log=lambda m: None) -> bool:
    """5-dic-2026 (4.65): el motor carga sus plugins en ≈1,2 s (READY, medido), pero la PRIMERA foto de un motor
    tarda mucho más que las demás la primera vez tras encender el equipo (medido el 4-dic: 99 s frente a 47-50 s;
    con el equipo ya caliente, 34 s frente a 29-48): leer los modelos del disco y preparar la tarjeta gráfica.
    Esto lo hace UN motor con UNA foto pequeña (de las de muestra de RawFlow) al empezar el paso de Imagen, que es
    nube y red (la tarjeta está libre), y se cierra solo; así los motores del paso de Retouch4me ya lo encuentran
    hecho. Nunca a la vez que Retouch4me: el paso espera a que termine (como mucho 150 s). RAWFLOW_R4M_CALENTAR=0."""
    if os.environ.get("RAWFLOW_R4M_CALENTAR", "1") == "0" or warm_busy():
        return False
    ok, _ = usable()
    if not ok:
        return False
    try:
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        sample = next((p for p in ((base / "rawflow/fondo/01.jpg"), RAIZ / "fondo" / "01.jpg")
                       if p.exists()), None)
        if sample is None:
            return False
        chain = plan()
        d = WORK / "retouch4me-calentar"
        d.mkdir(parents=True, exist_ok=True)
        for p in d.iterdir():
            if p.is_file():
                p.unlink(missing_ok=True)
        job = d / "trabajo.json"
        job.write_text(json.dumps({"logDir": str(WORK / "retouch4me-registro"), "stopFile": str(d / "parar"),
                                   "plugins": chain, "quality": 90,
                                   "items": [{"in": str(sample), "tmp": str(d / (TMP_PREFIX + "muestra.jpg")),
                                              "out": str(d / "muestra.jpg")}]}, ensure_ascii=False), encoding="utf-8")
        env = dict(os.environ, ELECTRON_RUN_AS_NODE="1")
        for v in ("NODE_OPTIONS", "ELECTRON_NO_ASAR", "RF_FD", "RF_FILE"):
            env.pop(v, None)
        env["RF_FILE"] = str(d / "avisos.txt")      # (sus avisos a un archivo: nadie los espera)
        proc = subprocess.Popen([str(BIN), str(worker_js()), str(job)], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env, cwd=str(WORK),
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as e:  # noqa: BLE001
        log(f"(Retouch4me: no pude calentar el motor: {str(e)[:80]})")
        return False
    _WARM.update(proc=proc, t0=time.monotonic(), dir=d, dicho=False)
    log("Retouch4me: preparando su motor mientras Imagen trabaja en la nube (la tarjeta gráfica está libre)")
    threading.Thread(target=_warm_watch, args=(proc, d, log), daemon=True, name="retouch4me-calienta").start()
    return True


def warm_busy() -> bool:
    p = _WARM.get("proc")
    return p is not None and p.poll() is None


def warm_wait(log=lambda m: None) -> None:
    """Antes de retocar: que el motor de calentar haya acabado (o se corta: nunca dos trabajos en la tarjeta)."""
    p = _WARM.get("proc")
    if p is None:
        return
    left = WARM_MAX_S - (time.monotonic() - float(_WARM.get("t0") or 0))
    try:
        p.wait(timeout=max(0.0, left))
    except subprocess.TimeoutExpired:
        try:
            (Path(_WARM["dir"]) / "parar").touch()
            p.wait(timeout=10)
        except Exception:  # noqa: BLE001
            p.kill()
    try:
        secs = ""
        av = Path(_WARM["dir"]) / "avisos.txt"
        for ln in av.read_text(encoding="utf-8", errors="replace").splitlines() if av.exists() else []:
            if ln.startswith("OK "):
                secs = ln.split()[-1]
        if secs:
            log(f"Retouch4me: motor preparado de antemano (su primera foto: {float(secs):.0f} s)")
    except Exception:  # noqa: BLE001
        pass
    _WARM.update(proc=None)


def warm_stop() -> None:
    p = _WARM.get("proc")
    if p is not None and p.poll() is None:
        try:
            p.kill()
        except OSError:
            pass
    _WARM.update(proc=None)


MAX_PROCS = 3                 # 25-nov-2026, sin otras apps en la tarjeta: 3 → 17,5 s/foto, 4 → 17,4 s/foto y 15,3 GB de
#                               16 (la GPU ya va al tope con 3): no compensa el riesgo de llenarla
VRAM_PER_PROC = 3600          # MB por motor (medido: 1 motor +3,7 GB; 3 motores ≈ +10,5 GB)


GPU_HOGS = {"resolve.exe": "DaVinci Resolve", "adobe premiere pro.exe": "Premiere Pro", "afterfx.exe": "After Effects",
            "photoshop.exe": "Photoshop", "lightroom.exe": "Lightroom", "obs64.exe": "OBS", "topaz video ai.exe":
            "Topaz Video AI", "cineslide.exe": "CineSlide"}


# (5.00, «que el Mac tenga lo mismo que Windows») En el Mac la tarjeta es compartida con todo el sistema: una app pesada
# abierta frena Retouch4me igual o más. Allí no hay nvidia-smi: se mira por el nombre del proceso (ps).
MAC_GPU_HOGS = {"resolve": "DaVinci Resolve", "adobe premiere pro": "Premiere Pro", "after effects": "After Effects",
                "adobe photoshop": "Photoshop", "adobe lightroom": "Lightroom", "lightroom": "Lightroom",
                "obs": "OBS", "topaz video ai": "Topaz Video AI", "final cut pro": "Final Cut Pro",
                "cineslide": "CineSlide"}


def _mac_hogs(ps_out: str) -> list[tuple[str, float]]:
    """Las apps pesadas en la salida de «ps -axco comm» (un nombre de proceso por línea)."""
    names = {ln.strip().lower() for ln in ps_out.splitlines() if ln.strip()}
    found = []
    for key, app in MAC_GPU_HOGS.items():
        if app not in [a for a, _ in found] and any(n == key or n.startswith(key + " ") for n in names):
            found.append((app, 0.0))
    return found


def gpu_hogs() -> list[tuple[str, float]]:
    """[(app, MB de la tarjeta que ocupa)] de las apps pesadas abiertas que usan la tarjeta gráfica (en el Mac, MB 0:
    no se puede saber por app)."""
    if sys.platform == "darwin":
        try:
            return _mac_hogs(subprocess.run(["ps", "-axco", "comm"], capture_output=True, text=True,
                                            timeout=5).stdout or "")
        except (OSError, subprocess.SubprocessError):
            return []
    if sys.platform != "win32":
        return []
    try:
        r = subprocess.run(["nvidia-smi", "--query-compute-apps=process_name,used_memory", "--format=csv,noheader,nounits"],
                           capture_output=True, timeout=5, **core.TEXT,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        t = (subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, timeout=10, **core.TEXT,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout or "").lower()
    except (OSError, subprocess.SubprocessError):
        return []
    mb: dict[str, float] = {}
    for line in (r.stdout or "").splitlines():         # (con WDDM la memoria por app suele salir «[N/A]»)
        name, _, used = line.rpartition(",")
        try:
            mb[Path(name.strip()).name.lower()] = float(used)
        except ValueError:
            pass
    return [(app, mb.get(exe, 0.0)) for exe, app in GPU_HOGS.items() if f'"{exe}"' in t]


# (5.19) 15-dic-2026, «Boda - 12 dic 2026»: un script (el Tráiler automático, para otra tarea) abrió DaVinci Resolve SIN
# ventana («-nogui») tres veces mientras Retouch4me retocaba: 14 de 16 GB de la tarjeta, 1 motor en vez de 3, de 16 s a
# 65-500 s por foto, cortes y reinicios: unos 50 min perdidos. Un DaVinci sin ventana no lo está usando nadie a mano,
# así que durante Retouch4me se cierra solo (y se dice en el registro). Abierto con ventana, solo se avisa, como antes.
def _resolve_cmdlines() -> list[tuple[int, str]]:
    """[(pid, línea de órdenes)] de los DaVinci Resolve abiertos (solo Windows; [] si no hay o no se puede mirar)."""
    if sys.platform != "win32":
        return []
    nw = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        t = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Resolve.exe", "/FO", "CSV", "/NH"], capture_output=True,
                           timeout=10, **core.TEXT, creationflags=nw).stdout or ""
        if "resolve.exe" not in t.lower():                 # lo normal: ni está abierto (y no se lanza PowerShell)
            return []
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                            "Get-CimInstance Win32_Process -Filter \"Name='Resolve.exe'\" | "
                            "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }"],
                           capture_output=True, timeout=30, **core.TEXT, creationflags=nw)
    except (OSError, subprocess.SubprocessError):
        return []
    out = []
    for ln in (r.stdout or "").splitlines():
        pid, _, cmd = ln.partition("\t")
        if pid.strip().isdigit():
            out.append((int(pid.strip()), cmd))
    return out


def _headless(cmd: str) -> bool:
    """¿Es un DaVinci abierto sin ventana (por un script)?"""
    return "-nogui" in cmd.lower().split()


def _kill_pid(pid: int) -> None:
    try:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, timeout=15,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        pass


def close_headless_resolve(log=lambda m: None) -> int:
    """Cierra los DaVinci Resolve abiertos sin ventana; devuelve cuántos. El que tiene ventana no se toca."""
    pids = [p for p, c in _resolve_cmdlines() if _headless(c)]
    for p in pids:
        _kill_pid(p)
    if pids:
        log("Cerré DaVinci Resolve: estaba abierto sin ventana (lo abrió un script o el Tráiler automático) y frenaba "
            "Retouch4me.")
    return len(pids)


def gpu_warning() -> str:
    """Aviso si otra app pesada ocupa la tarjeta y deja poca memoria: medido con DaVinci Resolve abierto (9-11 GB),
    Retouch4me fue de 23 s a 98 s por foto y no cabía más de un motor."""
    if sys.platform == "darwin":                       # (5.00) sin medir memoria: basta con que esté abierta
        hogs = [a for a, _ in gpu_hogs()]
        return (f"{' y '.join(hogs)} {'está abierto' if len(hogs) == 1 else 'están abiertos'} y comparte la tarjeta "
                "gráfica del Mac: Retouch4me irá bastante más lento. Ciérralo para que vaya más rápido.") if hogs else ""
    free = _gpu_free_mb()
    if free is None or free >= MAX_PROCS * VRAM_PER_PROC + 1500:
        return ""
    hogs = [a for a, _ in gpu_hogs()]
    if not hogs:
        return ""
    return (f"{' y '.join(hogs)} {'está' if len(hogs) == 1 else 'están'} usando la tarjeta gráfica (quedan "
            f"{free / 1024:.1f} GB libres): Retouch4me irá bastante más lento. Ciérralo para que vaya más rápido.")


def _gpu_free_mb() -> float | None:
    """Memoria libre de la tarjeta NVIDIA (MB), o None si no hay nvidia-smi."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                           capture_output=True, timeout=5, **core.TEXT,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        vals = [float(x) for x in (r.stdout or "").split() if x.strip()]
        return max(vals) if r.returncode == 0 and vals else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


# ---------------------------------------------------------------- (23-dic-2026) adelantar mientras Bridge exporta
# Bridge saca un JPEG cada ≈2 s (21 min en la boda de 682) y casi no usa la tarjeta gráfica; Retouch4me, a 14 s por foto,
# esperaba a la última para empezar. Ahora UN motor va retocando las primeras que salen: el mismo motor con el mismo
# ajuste (fotos idénticas), en su carpeta aparte, y el paso de Retouch4me se las encuentra hechas, como al reintentar.
AHEAD_DIR = ".rawflow_adelanto"    # dentro de la carpeta de los JPEG de Bridge (se borra entera al acabar el evento)
AHEAD_W = 8                        # su nº de motor: sus archivos (retouch4me-avisos-9…) no son los de los del paso
AHEAD_MIN_JPG = 12                 # JPEG nuevos de Bridge antes de arrancarlo (Bridge ya tiene cogida su memoria)
AHEAD_MIN_LEFT = 60                # …y los que le faltan: con menos no da tiempo a ganar nada
AHEAD_AGE_S = 8.0                  # un JPEG se coge cuando lleva este rato sin cambiar (Bridge ya va por otro)
AHEAD_BATCH = 20                   # fotos por tanda (van copiadas: Bridge aún renombra las suyas al acabar)
AHEAD_SPARE_MB = 2500              # memoria de la tarjeta que se le deja a Bridge, además de la del motor
AHEAD_LOW_MB = 600                 # menos libre que esto, tres veces seguidas: la tarjeta no da para los dos, se deja
AHEAD_LOW_S = 10.0                 # cada cuánto se mira la memoria de la tarjeta
AHEAD_STUCK_S = 300.0              # sin acabar ninguna foto en este rato: se deja
AHEAD_MAX_ERR = 3                  # fotos seguidas que fallan: se deja
AHEAD_POLL_S = 2.0                 # cada cuánto mira si hay JPEG nuevos
AHEAD_GPU_S = 15.0                 # cada cuánto se mira si la tarjeta ya tiene sitio, antes de arrancar
AHEAD_NO_MORE = "basta"            # marca en su carpeta: Bridge falló con los dos trabajando; en ese evento no vuelve
STOP_CODES = (1, 10, 16, 21, 22, 23, 31, 32, 36)   # errores de licencia o de plugin: el motor sale (r4m_worker.js)


def _photo_name(p: Path) -> str:
    """El nombre que tendrá la foto: «DSC01-DxO_DeepPRIME XD3.jpg» → «DSC01.jpg» (como imagen_win.clean_exports)."""
    return Path(p).stem.split("-DxO")[0] + ".jpg"


def _chain_sign(chain: list[dict]) -> str:
    """Huella del ajuste con que se retoca: si cambia antes del paso de Retouch4me, lo adelantado no vale."""
    import hashlib
    return hashlib.sha1(json.dumps(chain, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _ahead_index(box: Path, sign: str) -> dict[str, list[int]]:
    """{foto: [bytes, fecha]} del JPEG de Bridge del que se hizo cada foto adelantada, con ese ajuste y ya acabada."""
    try:
        d = json.loads((box / "indice.json").read_text(encoding="utf-8"))
        return {str(k): [int(v[0]), int(v[1])] for k, v in d["fotos"].items()
                if d["ajuste"] == sign and (box / "hechas" / k).is_file()}
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        return {}


def ahead_allowed(src: Path) -> bool:
    return not (Path(src) / AHEAD_DIR / AHEAD_NO_MORE).exists()


class Ahead:
    """Un motor de Retouch4me que retoca, mientras Bridge exporta, las fotos que ya salieron. Nada de lo suyo cuenta hasta
    que hand_over() lo pasa a la carpeta de Retouch4me. Si algo falla se deja, y ya está: el paso de Retouch4me hace las
    que falten, como siempre."""

    def __init__(self, src: Path, dest: Path, total: int, log, should_stop=lambda: False):
        self.src, self.dest, self.total = Path(src), Path(dest), int(total)
        self.box = self.src / AHEAD_DIR
        self.log, self.should_stop = log, should_stop
        self.end = threading.Event()                  # empieza el paso de Retouch4me: acaba la foto en curso y ya
        self.halt = False                             # parar del todo, a mitad de foto
        self.done = 0
        self.why = ""                                 # por qué lo dejó, si lo dejó
        self.worked = False                           # ¿llegó a arrancar su motor?
        self.account = False                          # paró por la licencia o un plugin: su paso fallará igual
        self.old: set | None = None                # los que ya estaban al empezar
        self.cut: dict[str, list[int]] = {}           # JPEG a medias (Bridge se cayó): no se miran hasta que cambien
        self.proc: subprocess.Popen | None = None
        self.sign = ""
        self.index: dict[str, list[int]] = {}
        self.thread = threading.Thread(target=self._run, daemon=True, name="retouch4me-adelanta")

    def start(self) -> Ahead:
        self.thread.start()
        return self

    def alive(self) -> bool:
        return self.thread.is_alive()

    def finish(self, wait: float = 90.0) -> None:
        """Que acabe la foto que tiene entre manos (≈20 s) y cierre."""
        self.end.set()
        t0 = time.monotonic()
        while self.thread.is_alive() and time.monotonic() - t0 < wait and not self.should_stop():
            self.thread.join(0.5)
        self.stop()

    def stop(self) -> None:
        """Lo cierra ya (la foto a medias se pierde; las acabadas, no)."""
        self.halt = True
        self.end.set()
        self._kill()
        if self.thread.is_alive():
            self.thread.join(10)

    def quit(self) -> None:
        """Se cierra y no vuelve en este evento, tampoco con «Reintentar» (lo ya retocado sí vale en su paso)."""
        self.stop()
        try:
            self.box.mkdir(parents=True, exist_ok=True)
            (self.box / AHEAD_NO_MORE).touch()
        except OSError:
            pass

    def _kill(self) -> None:
        p = self.proc
        if p is not None and p.poll() is None:
            try:
                p.kill()
                p.wait(timeout=10)                    # que suelte la tarjeta antes de que arranquen los del paso
            except Exception:  # noqa: BLE001
                pass

    def _over(self) -> bool:
        return self.end.is_set() or self.should_stop()

    def _jpgs(self) -> list[Path]:
        return _jpgs(self.src) if self.src.is_dir() else []

    def _fresh(self) -> list[Path]:
        """JPEG de Bridge sin adelantar ni retocar, del más antiguo al más nuevo. Los que ya estaban al empezar, no: en un
        disco sin enlaces (exFAT), al retomar un evento Bridge los saca todos otra vez y lo retocado de ellos no valía."""
        out, now = [], time.time()
        for p in self._jpgs():
            name = _photo_name(p)
            if p.name in self.old or (self.dest / name).exists():
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            if now - st.st_mtime >= AHEAD_AGE_S and [st.st_size, st.st_mtime_ns] not in (self.index.get(name), self.cut.get(name)):
                out.append((st.st_mtime, p.name, p))
        return [p for _, _, p in sorted(out)]

    def _run(self) -> None:
        try:
            self._work()
        except Exception as e:  # noqa: BLE001  (es un adelanto: nunca para el evento)
            self.why = core.error_text(e, 120)
        self._kill()
        live.set("ret", "")
        if self.why:
            self.log(f"   (Retouch4me deja de adelantar fotos: {self.why}; sigue en su paso)")
        if self.account:                              # (se sabe media hora antes: da tiempo a arreglarlo)
            _say_cannot(self.log)

    def _work(self) -> None:
        self.old = {p.name for p in self._jpgs()}
        while len(self._jpgs()) < len(self.old) + AHEAD_MIN_JPG:
            if self._over():
                return
            self.end.wait(AHEAD_POLL_S)
        free = None
        while True:                                   # (otro programa puede tener la tarjeta ocupada un rato)
            if self._over() or self.total - len(self._jpgs()) < AHEAD_MIN_LEFT:
                if free is not None and not self.should_stop():
                    self.log(f"   (Retouch4me no adelanta fotos mientras Bridge exporta: otro programa ocupa la tarjeta "
                             f"gráfica, {free / 1024:.1f} GB libres; las hace en su paso)")
                return
            if not warm_busy():                       # (el motor de calentar: nunca dos a la vez junto a Bridge)
                free = _gpu_free_mb() or 0
                if free >= VRAM_PER_PROC + AHEAD_SPARE_MB:
                    break
            self.end.wait(AHEAD_GPU_S)
        chain = plan()
        self.sign = _chain_sign(chain)
        self.index = _ahead_index(self.box, self.sign)    # (evento retomado: lo adelantado antes sigue valiendo)
        self.log("Retouch4me: un motor va retocando las primeras fotos mientras Bridge exporta las demás")
        while not self._over():
            fotos = self._fresh()[:AHEAD_BATCH]
            if not fotos:
                self.end.wait(AHEAD_POLL_S)
            elif not self._batch(fotos, chain):
                return

    def _batch(self, fotos: list[Path], chain: list[dict]) -> bool:
        """Retoca esas fotos. False = no seguir."""
        import shutil
        inn, out = self.box / "entrada", self.box / "hechas"
        for d in (inn, out):
            d.mkdir(parents=True, exist_ok=True)
        items = []
        for p in fotos:
            name = _photo_name(p)
            try:
                st = p.stat()
                shutil.copyfile(p, inn / name)
                if (inn / name).stat().st_size != st.st_size:
                    continue                          # (Bridge aún la escribía: en la tanda siguiente)
                if core.jpeg_cut(inn / name):         # (a medias: Bridge se cayó escribiéndola)
                    self.cut[name] = [st.st_size, st.st_mtime_ns]
                    continue
                (out / name).unlink(missing_ok=True)      # (Bridge la rehízo: la retocada de antes ya no vale)
            except OSError:
                continue
            self.index[name] = [st.st_size, st.st_mtime_ns]
            items.append({"in": str(inn / name), "tmp": str(out / (TMP_PREFIX + name)), "out": str(out / name)})
        if not items:
            self.end.wait(AHEAD_POLL_S)
            return True
        (self.box / "indice.json").write_text(json.dumps({"ajuste": self.sign, "fotos": self.index},
                                                         ensure_ascii=False), encoding="utf-8")
        last_file = self.box / "ultima"               # (si aparece, el motor acaba la foto en curso y sale)
        last_file.unlink(missing_ok=True)
        _engine_logdir(AHEAD_W).mkdir(parents=True, exist_ok=True)
        job = self.box / "trabajo.json"
        job.write_text(json.dumps({"logDir": str(_engine_logdir(AHEAD_W)), "stopFile": str(self.box / "parar"),
                                   "lastFile": str(last_file), "plugins": chain, "quality": 100, "items": items},
                                  ensure_ascii=False), encoding="utf-8")
        env = dict(os.environ, ELECTRON_RUN_AS_NODE="1")
        for v in ("NODE_OPTIONS", "ELECTRON_NO_ASAR", "RF_FD", "RF_FILE"):
            env.pop(v, None)
        lines: queue.Queue[tuple[int, str | None]] = queue.Queue()
        if self._over():
            return False
        # (prioridad por debajo de lo normal: el procesador, primero para Bridge; boost_apps no se la sube)
        self.proc = _start_worker(AHEAD_W, job, env, lines, getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
        self.worked = True
        seen = time.monotonic()
        vram_t, low, errs, ended, said = seen + AHEAD_LOW_S, 0, 0, False, ""
        while True:
            if self.halt or self.should_stop():
                return False
            if self.end.is_set() and not last_file.exists():
                last_file.touch()
            try:
                _, line = lines.get(timeout=1.0)
            except queue.Empty:
                line = ""
            if line is None:                          # el motor salió
                break
            now = time.monotonic()
            kind, _, rest = line.partition(" ")
            if kind == "OK":
                self.done, errs, seen = self.done + 1, 0, now
                live.set("ret", (f"{self.done:,} fotos retocadas" if self.done > 1 else "1 foto retocada")
                         + "  ·  adelanta mientras Bridge exporta")
            elif kind == "ERR":                       # «ERR <foto> <código> <motivo>»
                p_ = rest.split(" ", 2) + ["", "", ""]
                errs, seen, said = errs + 1, now, p_[2].strip()[:100]
                self.account = p_[1].isdigit() and int(p_[1]) in STOP_CODES
            elif kind in ("FATAL", "LOADERR"):
                self.why = f"el motor no cargó sus plugins ({rest[:100]})"
                self.account = True
            elif kind == "END":
                ended = True
            if errs >= AHEAD_MAX_ERR:
                self.why = f"{errs} fotos seguidas sin retocar ({said})"
            elif now - seen > AHEAD_STUCK_S:
                self.why = f"lleva {_mmss(now - seen)} sin acabar ninguna"
            elif now >= vram_t:
                vram_t = now + AHEAD_LOW_S
                free = _gpu_free_mb()
                low = low + 1 if free is not None and free < AHEAD_LOW_MB else 0
                if low >= 3:
                    self.why = "la tarjeta gráfica está llena"
            if self.why:
                return False
        if not ended and not self._over():
            self.why = f"el motor no pudo con una foto ({said})" if errs else "su motor se cerró a mitad de foto"
        for d in items:
            try:
                Path(d["in"]).unlink(missing_ok=True)
            except OSError:                           # (el antivirus la tiene abierta un instante: se va con la carpeta)
                pass
        return ended


def hand_over(src: Path, dest: Path, log=lambda m: None) -> int:
    """Lo adelantado mientras Bridge exportaba pasa a la carpeta de Retouch4me: solo las fotos cuyo JPEG sigue siendo el
    mismo (si Bridge lo rehízo, esa foto se retoca otra vez en su paso). Devuelve cuántas."""
    import shutil
    src, dest = Path(src), Path(dest)
    box = src / AHEAD_DIR
    if not box.is_dir():
        return 0
    n = 0
    for name, was in _ahead_index(box, _chain_sign(plan())).items():
        out, final = box / "hechas" / name, dest / name
        try:
            st = (src / name).stat()
            if [st.st_size, st.st_mtime_ns] != was or final.exists() or out.stat().st_size <= 100_000 \
                    or core.jpeg_cut(out):
                continue
            dest.mkdir(parents=True, exist_ok=True)
            core.replace_retry(out, final)
            n += 1
        except OSError:                               # (no se deja mover: se hace en su paso)
            continue
    shutil.rmtree(box, ignore_errors=True)
    if n:
        log(f"Retouch4me: {n:,} foto{'s' if n != 1 else ''} ya retocada{'s' if n != 1 else ''} mientras Bridge exportaba.")
    return n
