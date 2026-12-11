"""Informe para soporte (4-dic-2026, pedido: «si pasa algún problema en el Mac, que se solucione con pasarte el
reporte»). Un .zip en el Escritorio con TODO lo que hace falta para entender un fallo sin estar delante del equipo:

  · LEEME.txt — versión de RawFlow, sistema (macOS/Windows, procesador, memoria, disco libre), Python y librerías,
    programas encontrados (y si están listos: Luminar, JPEGmini y sus ajustes), permisos del Mac, pantallas, los
    ajustes de RawFlow (sin claves) y las carpetas del último evento (cuántos archivos y cuánto pesan; ninguna foto).
  · registro.log (el final), problemas.log, fallos.log, acciones.log y el registro de antes si lo hay.
  · diagnostico/ — las capturas y textos de los fallos de los últimos 7 días (las 40 más nuevas).
  · Mac: los informes de cierre inesperado que guarda macOS (DiagnosticReports, también «Retired»): de RawFlow y de
    rfui, su ayudante nativo (los 5 más nuevos del mes), y de DxO (PureRAWv6), Imagen (y su motor imagent), Bridge,
    Retouch4me, JPEGmini y el Python de CineSlide (2 de la semana de cada uno).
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
        try:
            from . import luminar_mac
            w(luminar_mac.informe() + ("" if luminar_mac.app_path() else
                                       " (sin él, las fotos finales son las de Retouch4me)"))
        except Exception as e:  # noqa: BLE001
            w(f"Luminar: {e}")
    try:                                                    # (5.01) CLIP, SigLIP2 y Gemma de la Selección
        from . import clip_win, gemma_win
        if sys.platform == "darwin":
            from . import ia_mac
            w(f"IA local (Selección): {ia_mac.describe()} · {ia_mac.requisitos(True) or 'Mac apto también para Gemma'}")
        w(f"Selección IA: CLIP {'sí' if clip_win.available() else 'no'} · Gemma {'sí' if gemma_win.available() else 'no'}")
    except Exception as e:  # noqa: BLE001
        w(f"IA local: {e}")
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


def _recent(folder: Path, days: float, limit: int, pattern: str = "*",
            keep: Optional[Callable[[Path], bool]] = None) -> List[Path]:
    """Los `limit` archivos más nuevos de `folder` que casan con `pattern` (y con `keep`, si se da: se mira antes de
    cortar, de los más nuevos a los más viejos)."""
    if not folder.is_dir():
        return []
    cut = time.time() - days * 86400
    fs = sorted((p for p in folder.glob(pattern) if p.is_file() and p.stat().st_mtime >= cut),
                key=lambda p: p.stat().st_mtime, reverse=True)
    out: List[Path] = []
    for p in fs:
        if len(out) >= limit:
            break
        if keep is None or keep(p):
            out.append(p)
    return out


# Mac: cierres inesperados que guarda macOS, con el nombre del PROCESO que se cayó (y en el Mac el glob distingue
# mayúsculas). Los de RawFlow y los de rfui (su ayudante nativo que lee la pantalla y pulsa: si se cae, Imagen o
# Retouch4me «fallan» sin más pista) del último mes; y los de los programas que RawFlow maneja, de la última semana
# (un DxO o un Imagen que se cierra solo se ve en RawFlow como un paso que no acaba). DxO PureRAW 6 corre como
# «PureRAWv6» (y su «….PureRAWv6.standalone.xpcbridge»); el motor de Imagen, como «imagent».
MAC_CRASHES = (("RawFlow*", 30, 5), ("rfui*", 30, 5), ("*PureRAW*", 7, 2), ("DxO*", 7, 2), ("Imagen*", 7, 2),
               ("imagent*", 7, 2), ("Adobe Bridge*", 7, 2), ("Retouch4me*", 7, 2), ("JPEGmini*", 7, 2))


def _de_cineslide(p: Path) -> bool:
    """¿Es el Python de CineSlide? (su ruta, …/CineSlide/python/…, va en el informe: procPath y usedImages)."""
    try:
        with open(p, "rb") as f:
            return b"CineSlide" in f.read(262_144)
    except OSError:
        return False


def mac_crash_reports(folder: Optional[Path] = None) -> List[Path]:
    """Los informes de cierre de macOS que van al .zip (sin repetir), los más nuevos primero en cada programa; también
    los de «Retired» (los ya enviados a Apple)."""
    base = Path(folder) if folder else Path.home() / "Library/Logs/DiagnosticReports"
    out: List[Path] = []
    for d in (base, base / "Retired"):
        for pattern, days, limit in MAC_CRASHES:
            for p in _recent(d, days, limit, pattern):
                if p not in out:
                    out.append(p)
        # CineSlide en el Mac es su propio Python (…/CineSlide/python/bin/python3): macOS guarda «python3.15-….ips»
        # (o «Python-…»). Solo los suyos (por su ruta dentro), los 2 más nuevos de la semana.
        n = 0
        for pattern in ("python*", "Python*"):
            for p in _recent(d, 7, 2, pattern, keep=_de_cineslide):
                if p not in out and n < 2:
                    out.append(p)
                    n += 1
    return out


# ---------------------------------------------------------------- (5.00) reporte para COPIAR y pegar en el chat
# 10-dic-2026, pedido: «mejora los logs para solo copiarlos y mandarte el reporte». El .zip hay que guardarlo y
# adjuntarlo; esto es TEXTO: un botón lo copia y se pega tal cual. Lo esencial primero (equipo, programas, lo que falla
# ahora), luego los errores de los últimos días, los diagnósticos guardados y el final del registro, con las líneas de
# avance repetidas resumidas. Cabe en un mensaje (≈ 60.000 caracteres como mucho).
COPY_MAX = 60_000
ERR_WORDS = re.compile(r"(⚠|✗|\berror\b|traceback|exception|falló|fallo|no pude|no se pudo|se trabó|se cortaron|"
                       r"se frenó|se cayó|no encuentro|no existe|cancelad|sin retocar|no respond)", re.I)


def _lines_tail(p: Path, n_bytes: int) -> List[str]:
    if not p.is_file():
        return []
    return _tail(p, n_bytes).decode("utf-8", "replace").splitlines()


def collapse_progress(lines: List[str]) -> List[str]:
    """Las líneas seguidas que solo cambian en los números («Retouch4me: 178 de 1111 retocadas…», cientos) quedan en
    la primera, «… (N iguales) …» y la última."""
    out: List[str] = []
    run: List[str] = []
    key = None

    def flush():
        if len(run) > 3:
            out.extend([run[0], f"      … ({len(run) - 2} líneas iguales con otros números) …", run[-1]])
        else:
            out.extend(run)
    for ln in lines:
        msg = ln[20:] if re.match(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", ln) else ln
        k = re.sub(r"\d[\d,.:]*", "#", msg).strip()
        if k == key and "#" in k:
            run.append(ln)
            continue
        flush()
        run, key = [ln], k
    flush()
    return out


def problems_now() -> List[str]:
    """Lo que ya se sabe que está mal en este equipo (para leerlo primero)."""
    out: List[str] = []
    try:
        from . import programas
        for k, v in programas.found().items():
            if not v:
                out.append(f"No encuentro {k}.")
    except Exception as e:  # noqa: BLE001
        out.append(f"(programas: {e})")
    try:
        if sys.platform == "darwin":
            from . import luminar_mac
            ok, why = luminar_mac.available()
            if not ok:
                out.append(f"Luminar Neo: {why}.")
            from . import permissions
            for p in permissions.all_perms():
                if p.key.startswith("auto_") or p.key == "utm":
                    continue
                if _try(p.check, False) is not True:
                    out.append(f"Falta el permiso de {p.title} para RawFlow.")
        else:
            from . import luminar_win
            ok, why = luminar_win.available()
            if not ok:
                out.append(f"Luminar Neo: {why}.")
    except Exception as e:  # noqa: BLE001
        out.append(f"(comprobaciones: {e})")
    try:
        from . import jpegmini_win
        ok, why = jpegmini_win.available()
        if not ok:
            out.append(f"JPEGmini: {why}.")
    except Exception:  # noqa: BLE001
        pass
    return out


def copy_text(settings=None, max_chars: int = COPY_MAX) -> str:
    """El reporte en texto, para copiarlo y pegarlo en el chat."""
    from . import __version__
    d = data_dir()
    head = [f"REPORTE DE RAWFLOW {__version__} · {'Mac' if sys.platform == 'darwin' else 'Windows'} · "
            f"{time.strftime('%Y-%m-%d %H:%M:%S')}", ""]
    now = problems_now()
    head += ["== Lo que falla ahora"] + ([f"- {x}" for x in now] or ["(nada detectado)"]) + [""]
    summ = _try(lambda: summary(settings), "(no pude armar el resumen)")
    summ_lines = str(summ).splitlines()[2:]              # (sin el título ni «Mándalo tal cual…»)
    while summ_lines and not summ_lines[0].strip():
        summ_lines.pop(0)
    cut = next((i for i, ln in enumerate(summ_lines) if ln.startswith("== Ajustes")), None)
    if cut is not None:                                  # los ajustes, al final y recortados
        rest = summ_lines[cut:]
        summ_lines = summ_lines[:cut] + rest[:1] + rest[1:41] + (["(…)"] if len(rest) > 41 else [])
    log = _lines_tail(d / "registro.log", 3_000_000)
    errs = [ln for ln in log if ERR_WORDS.search(ln)]
    errs = list(dict.fromkeys(errs))[-80:]
    diags = []
    for p in _recent(d / "diagnostico", 7, 6, "*.txt"):
        diags += [f"--- {p.name}"] + _lines_tail(p, 2500)
    crashes = _lines_tail(d / "fallos.log", 12_000)
    if crashes:
        crashes = clean_crash_log("\n".join(crashes))[0].splitlines()[-60:]
    probs = _lines_tail(d / "problemas.log", 6000)[-40:]
    tail = collapse_progress(log[-1500:])[-250:]
    # (título, líneas, si no cabe se guarda el FINAL): lo más útil primero
    sections = [("", head, False), ("", summ_lines, False),
                ("== Errores y avisos del registro (los últimos)", errs, True),
                ("== Diagnósticos guardados (los más nuevos)", diags, False),
                ("== fallos.log (el final)", crashes, True), ("== problemas.log (el final)", probs, True),
                ("== Registro (el final, avance resumido)", tail, True)]
    out: List[str] = []
    budget = max_chars
    for title, body, keep_end in sections:
        if not body:
            continue
        text = "\n".join(([title] if title else []) + body + [""])
        if len(text) > budget:                         # no cabe entera: un trozo, y se dice
            keep: List[str] = []
            used = len(title) + 80
            for ln in (reversed(body) if keep_end else body):
                if used + len(ln) + 1 > budget:
                    break
                keep.append(ln)
                used += len(ln) + 1
            if keep_end:
                keep.reverse()
            note = "(… recortado: lo de antes va en el informe .zip)" if keep_end else \
                "(… recortado: el resto va en el informe .zip)"
            text = "\n".join(([title] if title else []) + ([note] if keep_end else []) + keep
                             + ([] if keep_end else [note]) + [""])
        out.append(text)
        budget -= len(text)
        if budget < 200:
            break
    return "\n".join(out).rstrip() + "\n"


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
        for p in sorted((d / "retouch4me-registro").glob("motor-*/r4me_engine_events.log")):   # (4.99) su registro
            z.writestr(f"retouch4me/{p.parent.name}-{p.name}", _tail(p, 1_000_000))             # interno, por motor
        for p in _recent(d / "diagnostico", 7, 40):
            z.write(p, f"diagnostico/{p.name}")
        if sys.platform == "darwin":
            for p in mac_crash_reports():
                z.write(p, f"cierres de macOS/{p.name}")
        try:
            from . import jpegmini_win
            for p in _recent(jpegmini_win._appdata() / "logs", 2, 2, "*.jsonl"):
                z.writestr(f"jpegmini/{p.name}", _tail(p, 2_000_000))
        except Exception:  # noqa: BLE001
            pass
    return out
