"""Informe para soporte (4-dic-2026, pedido: «si pasa algún problema en el Mac, que se solucione con pasarte el
reporte»). Un .zip en la carpeta de RawFlow (en el Mac, en el Escritorio) con TODO lo que hace falta para entender un fallo sin estar delante del equipo:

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

import json
import os
import platform
import re
import sys
import time
import zipfile
from pathlib import Path
from collections.abc import Callable

TAIL = 4_000_000                       # del registro, solo el final (lo de los últimos eventos)
SECRET = re.compile(r"(key|clave|token|pass|secret|api)", re.I)
# ajustes globales de macOS que QSettings mezcla con los de RawFlow (por si fallbacksEnabled no basta)
_MAC_GLOBAL = re.compile(r"^(Apple|NS|AK|KB_|UI[A-Z]|com/apple/|Country$|InitialKeyRepeat$|KeyRepeat$)")


def data_dir() -> Path:
    from rawflow import carpeta
    return carpeta.datos()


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


def destino() -> Path:
    """Dónde se deja: en «Informes», en la carpeta de RawFlow (28-dic-2026); en el Mac, en el Escritorio."""
    from rawflow import carpeta
    if carpeta.informes() is None and (os.environ.get("RAWFLOW_SIN_APPS") == "1" or os.environ.get("RAWFLOW_DATOS", "").strip()):
        return carpeta.datos()          # (31-dic-2026: las pruebas dejaron cinco informes en el Escritorio de verdad)
    return carpeta.informes() or desktop()


def donde() -> str:
    from rawflow import carpeta
    return "en el Escritorio" if carpeta.informes() is None else "en «Informes», en la carpeta de RawFlow"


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


_MOD_OF = {"PySide6": "PySide6", "psutil": "psutil", "numpy": "numpy", "opencv-python": "cv2",
           "opencv-python-headless": "cv2"}


def _ver(mod: str) -> str:
    try:
        from importlib.metadata import version
        return version(mod)
    except Exception:  # noqa: BLE001
        pass
    # (5.03) la app compilada no lleva los datos de instalación de los paquetes («PySide6 -» en el reporte del Mac):
    # la versión del propio módulo, si ya está cargado o se puede cargar
    name = _MOD_OF.get(mod)
    if not name:
        return "-"
    try:
        import importlib
        m = importlib.import_module(name)
        return str(getattr(m, "__version__", "") or "-")
    except Exception:  # noqa: BLE001
        return "-"


def _gb(b: float) -> str:
    return f"{b / 1e9:,.1f} GB"


def last_event(log: Path) -> Path | None:
    """La carpeta del último evento del registro («=== EVENTO <ruta> (…)»)."""
    try:
        for line in reversed(_tail(log, 2_000_000).decode("utf-8", "replace").splitlines()):
            m = re.search(r"=== EVENTO (.+?)\s+\(", line)
            if m:
                return Path(m.group(1))
    except OSError:
        pass
    return None


def _tree(ev: Path) -> list[str]:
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
    from rawflow import __version__
    L: list[str] = []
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
      f"numpy {_ver('numpy')} · opencv {_ver('opencv-python-headless')}")
    try:
        from PySide6.QtGui import QGuiApplication
        for s in QGuiApplication.screens():
            g = s.geometry()
            w(f"pantalla {s.name()}: {g.width()}×{g.height()} en ({g.x()},{g.y()}) · escala {s.devicePixelRatio():g}")
    except Exception:  # noqa: BLE001
        pass
    w("")
    w("== Programas")
    from rawflow import programas
    for k, v in _try(programas.found, {}).items():
        w(f"{k}: {v or 'NO ENCONTRADO'}")
    try:
        from rawflow import cineslide_mcp
        w(f"CineSlide versión: {cineslide_mcp.version(programas.cineslide_dir())}")
    except Exception:  # noqa: BLE001
        pass
    try:
        from rawflow import jpegmini_win
        ok, why = jpegmini_win.available()
        w(f"JPEGmini Pro 5: {jpegmini_win.app_path() or 'NO ENCONTRADO'} · "
          f"{'listo' if ok else why}{' · ' + jpegmini_win.setup_problem() if ok and jpegmini_win.setup_problem() else ''}")
    except Exception as e:  # noqa: BLE001
        w(f"JPEGmini: {e}")
    if sys.platform == "win32":
        try:
            from rawflow import luminar_win
            ok, why = luminar_win.available()
            w(f"Luminar Neo: {luminar_win.app_path() or 'NO ENCONTRADO'} · {'listo, preajuste ' + luminar_win.PRESET if ok else why}")
        except Exception as e:  # noqa: BLE001
            w(f"Luminar: {e}")
    else:
        try:
            from rawflow import luminar_mac
            w(luminar_mac.informe() + ("" if luminar_mac.app_path() else
                                       " (sin él, las fotos finales son las de Retouch4me)"))
        except Exception as e:  # noqa: BLE001
            w(f"Luminar: {e}")
    try:                                                    # (5.01) CLIP, SigLIP2 y Gemma de la Selección
        from rawflow import clip_win, gemma_win
        if sys.platform == "darwin":
            from rawflow import ia_mac
            w(f"IA local (Selección): {ia_mac.describe()} · {ia_mac.requisitos(True) or 'Mac apto también para Gemma'}")
        w(f"Selección IA: CLIP {'sí' if clip_win.available() else 'no'} · Gemma {'sí' if gemma_win.available() else 'no'}")
    except Exception as e:  # noqa: BLE001
        w(f"IA local: {e}")
    if sys.platform == "darwin":
        w("")
        w("== Permisos del Mac")
        try:
            from rawflow import permissions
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
            # (5.03) en el Mac, QSettings también da los ajustes GLOBALES de macOS (AppleLocale, NSGlass…, KeyRepeat):
            # en el reporte del 10-dic-2026 tapaban los de RawFlow. Solo los propios.
            fb = settings.fallbacksEnabled() if hasattr(settings, "fallbacksEnabled") else None
            if fb:
                settings.setFallbacksEnabled(False)
            try:
                keys = sorted(k for k in settings.allKeys() if not _MAC_GLOBAL.match(k))
                for k in keys:
                    v = settings.value(k)
                    w(f"{k} = {'(oculto)' if SECRET.search(k) else str(v)[:200]}")
            finally:
                if fb:
                    settings.setFallbacksEnabled(True)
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
            keep: Callable[[Path], bool] | None = None) -> list[Path]:
    """Los `limit` archivos más nuevos de `folder` que casan con `pattern` (y con `keep`, si se da: se mira antes de
    cortar, de los más nuevos a los más viejos)."""
    if not folder.is_dir():
        return []
    cut = time.time() - days * 86400
    fs = sorted((p for p in folder.glob(pattern) if p.is_file() and p.stat().st_mtime >= cut),
                key=lambda p: p.stat().st_mtime, reverse=True)
    out: list[Path] = []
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


def mac_crash_reports(folder: Path | None = None) -> list[Path]:
    """Los informes de cierre de macOS que van al .zip (sin repetir), los más nuevos primero en cada programa; también
    los de «Retired» (los ya enviados a Apple)."""
    base = Path(folder) if folder else Path.home() / "Library/Logs/DiagnosticReports"
    out: list[Path] = []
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


def _lines_tail(p: Path, n_bytes: int) -> list[str]:
    if not p.is_file():
        return []
    return _tail(p, n_bytes).decode("utf-8", "replace").splitlines()


def collapse_progress(lines: list[str]) -> list[str]:
    """Las líneas seguidas que solo cambian en los números («Retouch4me: 178 de 1111 retocadas…», cientos) quedan en
    la primera, «… (N iguales) …» y la última."""
    out: list[str] = []
    run: list[str] = []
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


def problems_now() -> list[str]:
    """Lo que ya se sabe que está mal en este equipo (para leerlo primero)."""
    out: list[str] = []
    try:
        from rawflow import programas
        for k, v in programas.found().items():
            if not v:
                out.append(f"No encuentro {k}.")
    except Exception as e:  # noqa: BLE001
        out.append(f"(programas: {e})")
    try:
        if sys.platform == "darwin":
            from rawflow import luminar_mac
            ok, why = luminar_mac.available()
            if not ok:
                out.append(f"Luminar Neo: {why}.")
            from rawflow import permissions
            for p in permissions.all_perms():
                if p.key.startswith("auto_") or p.key == "utm":
                    continue
                if _try(p.check, False) is not True:
                    out.append(f"Falta el permiso de {p.title} para RawFlow"
                               + (" (opcional: solo evita que macOS pregunte por carpetas)." if p.key == "fulldisk"
                                  else "."))
        else:
            from rawflow import luminar_win
            ok, why = luminar_win.available()
            if not ok:
                out.append(f"Luminar Neo: {why}.")
    except Exception as e:  # noqa: BLE001
        out.append(f"(comprobaciones: {e})")
    try:
        from rawflow import jpegmini_win
        ok, why = jpegmini_win.available()
        if not ok:
            out.append(f"JPEGmini: {why}.")
        elif jpegmini_win.setup_problem():               # (5.03) estaba solo en «Programas»: es algo que falla
            out.append(f"JPEGmini: {jpegmini_win.setup_problem()}")
    except Exception:  # noqa: BLE001
        pass
    try:                                                 # (5.03) programas que macOS vio cerrarse solos (2 días)
        if sys.platform == "darwin":
            for ln in mac_crash_lines(days=2):
                out.append(f"Se cerró solo: {ln}")
    except Exception:  # noqa: BLE001
        pass
    return out


def _ips(p: Path) -> dict:
    """Lo esencial de un informe de cierre de macOS (.ips: una línea JSON de cabecera y luego JSON; o .crash en
    texto): {"app", "hora", "motivo"}."""
    try:
        raw = p.read_bytes()[:2_000_000].decode("utf-8", "replace")
    except OSError:
        return {}
    out = {"app": p.name.split("-")[0], "hora": time.strftime("%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime))}
    head, _, body = raw.partition("\n")
    motivo = []
    try:
        h = json.loads(head)
        out["app"] = h.get("app_name") or h.get("name") or out["app"]
        if h.get("app_version"):
            out["app"] += f" {h['app_version']}"
        b = json.loads(body)
        ex = b.get("exception") or {}
        if ex:
            motivo.append(" ".join(str(ex.get(k)) for k in ("type", "signal", "subtype") if ex.get(k)))
        term = b.get("termination") or {}
        if term.get("indicator") or term.get("namespace"):
            motivo.append(" ".join(str(term.get(k)) for k in ("namespace", "indicator") if term.get(k)))
        asi = b.get("asi") or {}
        for v in asi.values():
            if isinstance(v, list) and v:
                motivo.append(str(v[0])[:200])
                break
        th = (b.get("threads") or [])
        for t in th:
            if t.get("triggered"):
                fr = [f.get("symbol") for f in (t.get("frames") or [])[:4] if f.get("symbol")]
                if fr:
                    motivo.append("en " + " ← ".join(fr)[:200])
                break
    except (ValueError, AttributeError, TypeError):
        for key in ("Exception Type:", "Termination Reason:", "Application Specific Information:"):
            i = raw.find(key)
            if i >= 0:
                motivo.append(raw[i:i + 160].splitlines()[0].strip())
    out["motivo"] = " · ".join(m for m in motivo if m) or "(sin motivo legible)"
    return out


def mac_crash_lines(days: int = 2, folder: Path | None = None) -> list[str]:
    """Una línea por cierre inesperado reciente de RawFlow o de los programas que maneja (macOS DiagnosticReports)."""
    base = Path(folder) if folder else Path.home() / "Library/Logs/DiagnosticReports"
    lines = []
    for d in (base, base / "Retired"):
        for pattern, _, limit in MAC_CRASHES:
            for p in _recent(d, days, limit, pattern):
                i = _ips(p)
                if i:
                    ln = f"{i['app']} ({i['hora']}): {i['motivo']}"
                    if ln not in lines:
                        lines.append(ln)
    return lines[:12]


def pureraw_log_tail(n: int = 30) -> list[str]:
    """(5.03) Las últimas líneas del registro de DxO PureRAW (Mac o Windows): dice por qué no procesa o se cierra."""
    home = Path.home()
    if sys.platform == "win32":
        bases = [Path(os.environ.get("LOCALAPPDATA", "")) / "DxO_Labs"]
    else:                     # Mac: las carpetas de DxO dentro de Logs, Application Support y Containers, se llamen como se llamen
        bases = []
        for root in (home / "Library/Logs", home / "Library/Application Support", home / "Library/Containers"):
            try:
                bases += [p for p in root.iterdir() if p.is_dir() and ("dxo" in p.name.lower() or "pureraw" in p.name.lower())]
            except OSError:
                pass
    best = None
    for b in bases:
        if not b.is_dir():
            continue
        for dp, dns, fns in os.walk(b):
            if dp.count(os.sep) - str(b).count(os.sep) >= 5:
                dns[:] = []
            for f in fns:
                if "pureraw" in (dp + f).lower() and f.lower().endswith((".txt", ".log")):
                    p = Path(dp) / f
                    try:
                        if best is None or p.stat().st_mtime > best.stat().st_mtime:
                            best = p
                    except OSError:
                        pass
    if best is None:
        return []
    lines = _lines_tail(best, 400_000)
    bad = re.compile(r"(\b(ERROR|WARN\w*|FATAL|CRITICAL)\b|exception|crash|fail|unsupported|not supported|licen|"
                     r"camera|cámara|denied|permission)", re.I)
    keep = [ln for ln in lines[:-8] if bad.search(ln)][-(n - 8):] + lines[-8:]
    return [f"({best})"] + [ln[:300] for ln in keep]


def _equipo() -> str:
    """«Equipo: ESTUDIO · huella RF-7C1A-93F0-2B6E-D415» (ver ⚙ › Soporte › Este equipo)."""
    from rawflow import huella
    d = huella.collect()
    return f"Equipo: {d.get('nombre') or '?'} · huella {d.get('huella') or '?'}"


def copy_text(settings=None, max_chars: int = COPY_MAX) -> str:
    """El reporte en texto, para copiarlo y pegarlo en el chat."""
    from rawflow import __version__
    d = data_dir()
    head = [f"REPORTE DE RAWFLOW {__version__} · {'Mac' if sys.platform == 'darwin' else 'Windows'} · "
            f"{time.strftime('%Y-%m-%d %H:%M:%S')}"]
    pc = _try(lambda: _equipo(), "")                     # (21-dic-2026) qué PC es (sin IP ni números de serie)
    head += ([pc] if pc else []) + [""]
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
    dxo = _try(lambda: pureraw_log_tail(30), [])        # (5.03) «DxO se cerró»: lo que dijo DxO
    crash_mac = _try(lambda: mac_crash_lines(days=7), []) if sys.platform == "darwin" else []
    # (título, líneas, si no cabe se guarda el FINAL): lo más útil primero
    sections = [("", head, False), ("", summ_lines, False),
                ("== Errores y avisos del registro (los últimos)", errs, True),
                ("== Cierres inesperados que vio macOS (7 días)", crash_mac, False),
                ("== Diagnósticos guardados (los más nuevos)", diags, False),
                ("== Registro de DxO PureRAW (el final)", dxo, True),
                ("== fallos.log (el final)", crashes, True), ("== problemas.log (el final)", probs, True),
                ("== Registro (el final, avance resumido)", tail, True)]
    out: list[str] = []
    budget = max_chars
    for title, body, keep_end in sections:
        if not body:
            continue
        text = "\n".join(([title] if title else []) + body + [""])
        if len(text) > budget:                         # no cabe entera: un trozo, y se dice
            keep: list[str] = []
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


def build(dest: Path | None = None, settings=None) -> Path:
    """Crea el .zip y devuelve su ruta."""
    from rawflow import __version__
    d = data_dir()
    dest = Path(dest) if dest else destino()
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
            from rawflow import jpegmini_win
            for p in _recent(jpegmini_win._appdata() / "logs", 2, 2, "*.jsonl"):
                z.writestr(f"jpegmini/{p.name}", _tail(p, 2_000_000))
        except Exception:  # noqa: BLE001
            pass
    return out
