"""Informe para soporte (4-dic-2026, pedido: «si pasa algún problema en el Mac, que se solucione con pasarte el
reporte»). Un .zip en el Escritorio con TODO lo que hace falta para entender un fallo sin estar delante del equipo:

  · LEEME.txt — versión de RawFlow, sistema (macOS/Windows, procesador, memoria, disco libre), Python y librerías,
    programas encontrados (y si están listos: Luminar, JPEGmini y sus ajustes), permisos del Mac, pantallas, los
    ajustes de RawFlow (sin claves) y las carpetas del último evento (cuántos archivos y cuánto pesan; ninguna foto).
  · registro.log (el final), problemas.log, fallos.log, acciones.log y el registro de antes si lo hay.
  · diagnostico/ — las capturas y textos de los fallos de los últimos 7 días (las 40 más nuevas).
  · Mac: los informes de cierre inesperado de RawFlow que guarda macOS (DiagnosticReports), los 5 más nuevos.
  · JPEGmini: su registro de los últimos 2 días. Retouch4me: sus avisos, salida y trabajo del último mes.

Nada sale del equipo: el usuario decide a quién se lo manda. Las claves (API de Imagen, contraseñas) no van.
"""
from __future__ import annotations

import io
import json
import os
import platform
import re
import sys
import time
import zipfile
from pathlib import Path
from typing import Callable, List, Optional

TAIL = 4_000_000                       # del registro, solo el final (lo de los últimos eventos)
SECRET = re.compile(r"(key|clave|token|pass|secret|api)", re.I)


def data_dir() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") / "RawFlow"
    return Path.home() / "Library/Application Support/RawFlow"


def desktop() -> Path:
    d = Path.home() / "Desktop"
    if sys.platform == "win32":
        try:
            from PySide6.QtCore import QStandardPaths
            loc = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation)
            if loc:
                d = Path(loc)
        except Exception:  # noqa: BLE001
            pass
    return d if d.is_dir() else Path.home()


def _tail(p: Path, n: int = TAIL) -> bytes:
    with open(p, "rb") as f:
        size = p.stat().st_size
        if size > n:
            f.seek(size - n)
            data = f.read()
            return b"[... solo el final del registro ...]\n" + data[data.find(b"\n") + 1:]
        return f.read()


def _try(fn: Callable[[], object], default="?"):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        return f"{default} ({type(e).__name__}: {e})" if default == "?" else default


def _ver(mod: str) -> str:
    try:
        from importlib.metadata import version
        return version(mod)
    except Exception:  # noqa: BLE001
        return "-"


def _gb(b: float) -> str:
    return f"{b / 1e9:,.1f} GB"


def last_event(log: Path) -> Optional[Path]:
    """La carpeta del último evento del registro («=== EVENTO <ruta> (…)»)."""
    try:
        for line in reversed(_tail(log, 2_000_000).decode("utf-8", "replace").splitlines()):
            m = re.search(r"=== EVENTO (.+?)\s+\(", line)
            if m:
                return Path(m.group(1))
    except OSError:
        pass
    return None


def _tree(ev: Path) -> List[str]:
    """Carpetas del evento con cuántos archivos y cuánto pesan (dos niveles; ninguna foto va en el informe)."""
    out = [f"{ev}"]
    if not ev.is_dir():
        return out + ["   (ya no existe)"]
    for d in sorted(ev.iterdir()):
        if d.is_file():
            out.append(f"   {d.name}  ({d.stat().st_size:,} bytes)")
            continue
        subs = [d] + sorted(x for x in d.iterdir() if x.is_dir())
        for s in subs:
            fs = [f for f in s.iterdir() if f.is_file()]
            name = d.name if s == d else f"{d.name}/{s.name}"
            exts = {}
            for f in fs:
                exts[f.suffix.lower() or f.name] = exts.get(f.suffix.lower() or f.name, 0) + 1
            out.append(f"   {name}: {len(fs):,} archivos · {_gb(sum(f.stat().st_size for f in fs))} · "
                       + ", ".join(f"{k} {v}" for k, v in sorted(exts.items(), key=lambda kv: -kv[1])[:6]))
    return out


def summary(settings=None) -> str:
    """El texto de LEEME.txt."""
    from . import __version__
    L: List[str] = []
    w = L.append
    w(f"INFORME DE RAWFLOW {__version__} · {time.strftime('%Y-%m-%d %H:%M:%S')}")
    w("Mándalo tal cual a quien te ayuda con RawFlow: lleva lo necesario para ver qué pasó.")
    w("")
    w("== Equipo")
    if sys.platform == "darwin":
        w(f"macOS {platform.mac_ver()[0]} · {platform.machine()}")
    else:
        w(f"{platform.system()} {platform.release()} (build {platform.version()}) · {platform.machine()}")
    w(f"procesador: {platform.processor() or '?'} · núcleos: {os.cpu_count()}")
    try:
        import psutil
        vm = psutil.virtual_memory()
        w(f"memoria: {_gb(vm.total)} (libre {_gb(vm.available)}) · RawFlow usa {psutil.Process().memory_info().rss / 1e6:,.0f} MB")
        ev = last_event(data_dir() / "registro.log")
        for p in dict.fromkeys(x for x in (Path.home().anchor, ev.anchor if ev else "") if x):
            du = psutil.disk_usage(p)
            w(f"disco {p}: libre {_gb(du.free)} de {_gb(du.total)}")
    except Exception as e:  # noqa: BLE001
        w(f"(memoria/disco: {e})")
    w(f"RawFlow {'compilada' if getattr(sys, 'frozen', False) else 'desde el código'}: {sys.executable}")
    w(f"Python {platform.python_version()} · PySide6 {_ver('PySide6')} · psutil {_ver('psutil')} · "
      f"numpy {_ver('numpy')} · opencv {_ver('opencv-python') if _ver('opencv-python') != '-' else _ver('opencv-python-headless')}")
    try:
        from PySide6.QtGui import QGuiApplication
        for s in QGuiApplication.screens():
            g = s.geometry()
            w(f"pantalla {s.name()}: {g.width()}×{g.height()} en ({g.x()},{g.y()}) · escala {s.devicePixelRatio():g}")
    except Exception:  # noqa: BLE001
        pass
    w("")
    w("== Programas")
    from . import programas
    for k, v in _try(programas.found, {}).items():
        w(f"{k}: {v or 'NO ENCONTRADO'}")
    try:
        from . import cineslide_mcp
        w(f"CineSlide versión: {cineslide_mcp.version(programas.cineslide_dir())}")
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import jpegmini_win
        ok, why = jpegmini_win.available()
        w(f"JPEGmini Pro 5: {jpegmini_win.app_path() or 'NO ENCONTRADO'} · "
          f"{'listo' if ok else why}{' · ' + jpegmini_win.setup_problem() if ok and jpegmini_win.setup_problem() else ''}")
    except Exception as e:  # noqa: BLE001
        w(f"JPEGmini: {e}")
    if sys.platform == "win32":
        try:
            from . import luminar_win
            ok, why = luminar_win.available()
            w(f"Luminar Neo: {luminar_win.app_path() or 'NO ENCONTRADO'} · {'listo, preajuste ' + luminar_win.PRESET if ok else why}")
        except Exception as e:  # noqa: BLE001
            w(f"Luminar: {e}")
    else:
        w("Luminar Neo: (solo en Windows; en el Mac las fotos finales son las de Retouch4me)")
    if sys.platform == "darwin":
        w("")
        w("== Permisos del Mac")
        try:
            from . import permissions
            for p in permissions.all_perms():
                if p.key.startswith("auto_") or p.key == "utm":
                    continue                     # (comprobarlos puede abrir avisos de macOS: no aquí)
                w(f"{p.title}: {'sí' if _try(p.check, False) is True else 'NO'}")
        except Exception as e:  # noqa: BLE001
            w(f"(permisos: {e})")
    if settings is not None:
        w("")
        w("== Ajustes de RawFlow (sin claves)")
        try:
            for k in sorted(settings.allKeys()):
                v = settings.value(k)
                w(f"{k} = {'(oculto)' if SECRET.search(k) else str(v)[:200]}")
        except Exception as e:  # noqa: BLE001
            w(f"(ajustes: {e})")
    ev = last_event(data_dir() / "registro.log")
    if ev:
        w("")
        w("== Último evento (carpetas; ninguna foto va en el informe)")
        L.extend(_try(lambda: _tree(ev), [str(ev)]))
    return "\n".join(L) + "\n"


# fallos.log en Windows: «faulthandler» anota como «Windows fatal exception» excepciones que Windows maneja solo y
# RawFlow sigue tan tranquila. La de COM 0x8001010d (RPC_E_CANTCALLOUT_ININPUTSYNCCALL) salía 84 veces en una semana
# (4-dic-2026) y tapaba los fallos de verdad: se quitan (cada bloque llega hasta la siguiente entrada).
BENIGN = re.compile(r"^Windows fatal exception: code 0x8001010d\b", re.I)
ENTRY = re.compile(r"^(\d{4}-\d{2}-\d{2} |Windows fatal exception:|Fatal Python error)")


def clean_crash_log(text: str):
    """(texto sin los bloques que no son fallos, cuántos se quitaron)."""
    out, skip, n = [], False, 0
    for line in text.splitlines(keepends=True):
        if ENTRY.match(line):
            skip = bool(BENIGN.match(line))
            n += skip
        if not skip:
            out.append(line)
    return "".join(out), n


def compact_crash_log(p: Path, cap: int = 1_000_000) -> None:
    """Al abrir RawFlow: fallos.log sin ese ruido y como mucho `cap` bytes (lo más nuevo)."""
    try:
        if not p.is_file() or p.stat().st_size < 4096:
            return
        raw = p.read_bytes()
        text, n = clean_crash_log(raw.decode("utf-8", "replace"))
        data = text.encode("utf-8")
        if len(data) > cap:
            data = data[-cap:]
            data = data[data.find(b"\n") + 1:]
        if n or len(data) < len(raw):
            p.write_bytes(data)
    except OSError:                                      # (otra RawFlow abierta con él: se deja como está)
        pass


def _recent(folder: Path, days: float, limit: int, pattern: str = "*") -> List[Path]:
    if not folder.is_dir():
        return []
    cut = time.time() - days * 86400
    fs = [p for p in folder.glob(pattern) if p.is_file() and p.stat().st_mtime >= cut]
    return sorted(fs, key=lambda p: p.stat().st_mtime, reverse=True)[:limit]


def build(dest: Optional[Path] = None, settings=None) -> Path:
    """Crea el .zip y devuelve su ruta."""
    from . import __version__
    d = data_dir()
    dest = Path(dest) if dest else desktop()
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"Informe RawFlow {__version__} {time.strftime('%Y-%m-%d %H.%M')}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("LEEME.txt", summary(settings))
        for name in ("registro.log", "registro.anterior.log", "problemas.log", "fallos.log", "acciones.log",
                     "imagen_proyectos.txt"):
            p = d / name
            if p.is_file():
                data = _tail(p, TAIL if name.startswith("registro") else 2_000_000)
                if name == "fallos.log":
                    txt, n = clean_crash_log(data.decode("utf-8", "replace"))
                    data = ((f"[{n} avisos de Windows (COM 0x8001010d) quitados: no son fallos]\n" if n else "")
                            + txt).encode("utf-8")
                z.writestr(name, data)
        for p in _recent(d, 30, 12, "retouch4me-*"):            # Retouch4me: sus avisos, salida y trabajo
            z.writestr(f"retouch4me/{p.name}", _tail(p, 1_000_000))
        for p in _recent(d / "diagnostico", 7, 40):
            z.write(p, f"diagnostico/{p.name}")
        if sys.platform == "darwin":
            for p in _recent(Path.home() / "Library/Logs/DiagnosticReports", 30, 5, "RawFlow*"):
                z.write(p, f"cierres de macOS/{p.name}")
        try:
            from . import jpegmini_win
            for p in _recent(jpegmini_win._appdata() / "logs", 2, 2, "*.jsonl"):
                z.writestr(f"jpegmini/{p.name}", _tail(p, 2_000_000))
        except Exception:  # noqa: BLE001
            pass
    return out
