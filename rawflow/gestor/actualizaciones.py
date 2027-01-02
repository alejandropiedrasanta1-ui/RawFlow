"""Al arrancar RawFlow: ¿algún programa que maneja tiene una actualización pendiente o se actualizó? (solo Windows)

(20-dic-2026, el usuario: «cada que arranque que verifique que no hay actualizaciones en los programas») RawFlow maneja
DxO, Imagen, Bridge, Retouch4me y Luminar leyendo su pantalla. Una actualización estorba de dos maneras:
  · PENDIENTE: el programa la bajó y la instalará (o la pedirá con un aviso) al abrirse, en mitad del evento;
  · HECHA: el programa ya es otra versión y sus pantallas pueden haber cambiado (ese mismo día Imagen 27.10.9 quitó el
    contador «(5/10)» de las herramientas y el paso 4 avisó sin motivo).
Aquí solo se MIRA, sin abrir ningún programa ni salir a internet:
  · la versión instalada de cada uno (la de su .exe) contra la que había la última vez que arrancó RawFlow;
  · lo que su actualizador ya bajó (Imagen y Retouch4me guardan el instalador en «<programa>-updater\\pending»);
  · lo último que dijeron los actualizadores de Imagen y de Retouch4me en su registro.
(28-dic-2026) Preguntar fuera, bajarla y ponerla, con su botón: actualizar.py.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

PENDING_DIRS = {"Imagen AI": "imagenai-updater", "Retouch4me Arams": "retouch4me-arams-updater"}
_STATUS_RE = re.compile(r'update-manager status change \{"0":\{"status":"(\w+)","version":"([\d.]+)"')


def enabled() -> bool:
    return sys.platform == "win32" and os.environ.get("RAWFLOW_SIN_APPS") != "1"


def vt(v: str) -> tuple[int, ...]:
    """«27.10.9» → (27, 10, 9). Los ceros del final no cuentan («6.2.0.0» = «6.2»)."""
    t = [int(x) for x in re.findall(r"\d+", v or "")[:4]]
    while t and t[-1] == 0:
        t.pop()
    return tuple(t)


def file_version(path: str) -> str:
    """La versión del .exe (la de sus propiedades), p. ej. «27.10.9»; "" si no se puede leer."""
    if sys.platform != "win32" or not path:
        return ""
    import ctypes
    from ctypes import wintypes
    try:
        ver = ctypes.WinDLL("version", use_last_error=True)
        ver.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        ver.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        ver.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
                                       ctypes.POINTER(wintypes.UINT)]
        n = ver.GetFileVersionInfoSizeW(path, None)
        if not n:
            return ""
        buf = ctypes.create_string_buffer(n)
        if not ver.GetFileVersionInfoW(path, 0, n, buf):
            return ""
        p, size = ctypes.c_void_p(), wintypes.UINT()
        if not ver.VerQueryValueW(buf, "\\", ctypes.byref(p), ctypes.byref(size)) or size.value < 16:
            return ""
        ms, ls = (ctypes.c_uint32 * 4).from_address(p.value)[2:4]       # VS_FIXEDFILEINFO.dwFileVersionMS / LS
        parts = [ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF]
        while len(parts) > 2 and parts[-1] == 0:
            parts.pop()
        return ".".join(str(x) for x in parts)
    except (OSError, ValueError, AttributeError):
        return ""


def installed() -> dict[str, str]:
    """{programa: versión instalada} de los que están y se pueden leer."""
    from rawflow import programas
    exes = {k: v for k, v in programas.found().items() if v and str(v).lower().endswith(".exe")}
    try:
        from rawflow import luminar_win
        lum = luminar_win.app_path()
        if lum:
            exes["Luminar Neo"] = str(lum)
    except Exception:  # noqa: BLE001
        pass
    out = {}
    for name, exe in exes.items():
        v = file_version(str(exe))
        if v:
            out[name] = v
    return out


def downloaded(name: str) -> str:
    """La versión que el actualizador de `name` ya bajó y aún no instaló («…-updater\\pending»); "" si no hay."""
    base, sub = os.environ.get("LOCALAPPDATA"), PENDING_DIRS.get(name)
    if not base or not sub:
        return ""
    d = Path(base) / sub / "pending"
    try:
        info = json.loads((d / "update-info.json").read_text(encoding="utf-8"))
        fn = str(info.get("fileName") or "")
        if not fn or not (d / fn).exists():
            return ""
    except (OSError, ValueError, AttributeError):
        return ""
    m = re.search(r"(\d+(?:\.\d+){1,3})", fn)
    return m.group(1) if m else ""


def imagen_says() -> tuple[str, str]:
    """Lo último que dijo el actualizador de Imagen en su registro: (estado, versión), p. ej. ("NO_UPDATE",
    "27.10.9"); ("", "") si no dijo nada."""
    try:
        from rawflow import imagen_win
        for text in imagen_win._log_texts(3):
            ms = _STATUS_RE.findall(text)
            if ms:
                return ms[-1]
    except Exception:  # noqa: BLE001
        pass
    return "", ""


_ARAMS_RE = re.compile(r"(Found version|is not available \(latest version:) ([\d.]+\d)")


def arams_says(desde: float = 0.0) -> tuple[str, str]:
    """Lo último que averiguó Arams al abrirse: («nueva» | «al día», la última versión publicada); ("", "") si no lo dijo. `desde`: solo lo de una
    sesión empezada después de ese momento."""
    try:
        logs = sorted((Path(os.environ.get("APPDATA", "")) / "retouch4me-arams" / "logs").glob("*/arams.log"), key=lambda p: p.stat().st_mtime)
        for f in logs[-1:-6:-1]:
            if desde and f.stat().st_ctime < desde:
                break
            ms = _ARAMS_RE.findall(f.read_text(encoding="utf-8", errors="replace"))
            if ms:
                return ("nueva" if ms[-1][0].startswith("Found") else "al día"), ms[-1][1]
    except OSError:
        pass
    return "", ""


_CATALOGO: dict[str, tuple[float, str]] = {}            # {ruta: (cuándo se escribió, la versión de Bridge)}: pesa 11 MB y se lee una vez


def bridge_says(catalogo: Path | None = None) -> tuple[str, float]:
    """(la última versión de Bridge que conoce Creative Cloud en este equipo, cuándo lo miró); ("", 0) si no hay catálogo."""
    f = catalogo or Path(os.environ.get("ProgramData") or "\0") / "Adobe" / "OOBE" / "ffc"
    try:
        cuando = f.stat().st_mtime
        if _CATALOGO.get(str(f), (0.0, ""))[0] != cuando:
            vs = [x.decode() for x in re.findall(rb'<product version="([\d.]+)" id="KBRG"', f.read_bytes())]
            _CATALOGO[str(f)] = cuando, max(vs, key=vt, default="")
        v = _CATALOGO[str(f)][1]
        return (v, cuando) if v else ("", 0.0)
    except (OSError, ValueError):
        return "", 0.0


def pending(have: dict[str, str] | None = None) -> list[tuple[str, str, str]]:
    """[(programa, versión instalada, versión que espera)] con una actualización ya bajada o anunciada."""
    have = installed() if have is None else have
    out = []
    for name, cur in have.items():
        new = downloaded(name)
        if name == "Imagen AI":
            st, v = imagen_says()
            if st and st != "NO_UPDATE" and vt(v) > vt(new):
                new = v
        if name == "Retouch4me Arams":
            v = arams_says()[1]
            if vt(v) > vt(new):
                new = v
        if new and vt(new) > vt(cur):
            out.append((name, cur, new))
    return out


def changed(store: Path, have: dict[str, str] | None = None) -> list[tuple[str, str, str]]:
    """[(programa, versión de la última vez, versión de ahora)] de los que cambiaron desde el arranque anterior. Apunta
    las de ahora en `store` (la primera vez no hay con qué comparar: [])."""
    have = installed() if have is None else have
    try:
        old = json.loads(store.read_text(encoding="utf-8"))
        old = old if isinstance(old, dict) else {}
    except (OSError, ValueError):
        old = {}
    out = [(n, str(old[n]), v) for n, v in have.items() if n in old and vt(str(old[n])) != vt(v)]
    new = {**old, **have}
    if new != old:
        try:
            store.parent.mkdir(parents=True, exist_ok=True)
            tmp = store.with_name(store.name + ".tmp")
            tmp.write_text(json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, store)
        except OSError:
            pass
    return out


def check(store: Path) -> tuple[list[str], list[str]]:
    """(avisos de actualizaciones PENDIENTES, avisos de programas que se ACTUALIZARON desde la última vez)."""
    if not enabled():
        return [], []
    have = installed()
    pend = [f"{n} tiene una actualización esperando ({cur} → {new}): ábrelo e instálala antes del evento, o la "
            "pedirá a mitad." for n, cur, new in pending(have)]
    hechas = [f"{n} se actualizó ({a} → {b}) desde la última vez: si su paso falla, puede ser por eso; pásame el "
              "reporte." for n, a, b in changed(store, have)]
    return pend, hechas
