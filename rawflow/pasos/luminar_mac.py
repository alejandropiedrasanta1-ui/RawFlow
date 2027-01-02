"""Paso 6 · Luminar Neo en el Mac (5-dic-2026: «en Mac está instalado Luminar Neo y no lo detecta»).

Los mismos pasos que en Windows (ver luminar_win):
  1. catálogo NUEVO del evento (Archivo → Catálogo → Nuevo), así no se mezclan eventos;
  2. Archivo → «Añadir carpeta con imágenes» → «1 Original/Retouch4me» del evento;
  3. el preajuste «CINEMA AJUSTE»/«CINEMA» (Mis preajustes) a una foto; Copiar ajustes → todas → Pegar ajustes;
  4. Exportar → «JPEG · 100 % de calidad» → «2 Fotos finales» (mismos nombres).

Diferencias con Windows: en el Mac Luminar usa la BARRA DE MENÚS de macOS, así que los menús se pulsan por
Accesibilidad (System Events), sin leer la pantalla, y en español o en inglés; los selectores de carpeta y «Guardar»
son los de macOS (⌘⇧G + ruta). Lo de dentro de la ventana (preajustes, Exportar) se encuentra con el OCR de macOS
(tools/rfui), como Imagen y Bridge en imagen_ui. Si algo no sale, se guarda una captura y el MENÚ ENTERO de Luminar en
Application Support/RawFlow/diagnostico, y el evento sigue con las fotos de Retouch4me (como sin Luminar).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from functools import lru_cache
from pathlib import Path
from collections.abc import Callable

from rawflow import luminar_win as lw          # lo que no depende del sistema (preajustes, catálogo, nombres…)

APP = "Luminar Neo"
EXE = APP                                # (nombre del proceso, como EXE en Windows)
PRESETS = lw.PRESETS
PRESET = PRESETS[0]
Log = Callable[[str], None]

# Rótulos que se buscan (español primero, luego inglés). Se comparan sin acentos y por el principio.
M_CATALOG = ("Catálogo", "Catalog")
M_NEW = ("Nuevo", "New")
M_ADD_FOLDER = ("Añadir carpeta", "Agregar carpeta", "Add Folder")
M_COPY = ("Copiar ajustes", "Copiar ediciones", "Copy Adjustments", "Copy Edits")
M_PASTE = ("Pegar ajustes", "Pegar ediciones", "Paste Adjustments", "Paste Edits")
EMPTY = ("Aún no hay fotos", "No photos yet", "No images yet")
M_CREATE = ("Crear nuevo cat", "Create new cat")
CONFIRM = ("Elegir", "Abrir", "Seleccionar", "Añadir", "Choose", "Open", "Select", "Add")


# ---------------------------------------------------------------- dónde está
# (5.00, 10-dic-2026: «ya está instalado Luminar y dice que no existe») Antes: solo «Luminar Neo*.app» directamente en
# /Applications (o ~/Applications, Setapp, Skylum) o lo que dijera Spotlight, y el «no está» se guardaba hasta cerrar
# RawFlow: instalado con RawFlow abierto, o dentro de una carpeta (/Applications/Luminar Neo/Luminar Neo.app) con
# Spotlight sin indexarlo, seguía «no disponible aquí». Ahora se mira también un nivel dentro de cada carpeta y el
# registro de apps de macOS (LaunchServices, no depende de Spotlight); el «no está» se vuelve a mirar a los 20 s; y el
# nombre del proceso sale de la propia app (Info.plist), no se supone.
OLD_LUMINAR = ("luminar 2018", "luminar 3", "luminar 4", "luminar ai", "luminar flex", "luminar share", "luminar bridge")
RECHECK_S = 20.0
_FOUND: dict = {"path": None, "t": -1e9}
LSREGISTER = ("/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/"
              "lsregister")


def _bases() -> list[Path]:
    home = Path.home()
    return [Path("/Applications"), home / "Applications", Path("/Applications/Setapp"), Path("/Applications/Skylum")]


def _is_neo(p: Path) -> bool:
    """¿Es Luminar Neo (o como se llame ahora)? No los Luminar viejos (4, AI…), que tienen otros menús."""
    n = p.name[:-4].strip().lower() if p.name.lower().endswith(".app") else ""
    return n.startswith("luminar") and not n.startswith(OLD_LUMINAR) and p.is_dir()


def _rank(p: Path):
    n = p.name.lower()
    return (0 if n.startswith("luminar neo") else 1, "/trash/" in str(p).lower(), len(str(p)), str(p))


def _candidates() -> list[Path]:
    found: list[Path] = []
    for base in _bases():
        if not base.is_dir():
            continue
        for pat in ("Luminar*.app", "*/Luminar*.app"):       # (y un nivel dentro: /Applications/Luminar Neo/…)
            try:
                found += [p for p in base.glob(pat) if _is_neo(p)]
            except OSError:
                continue
    if found:
        return found
    try:                                                     # Spotlight
        out = subprocess.run(["mdfind", "kMDItemContentType == 'com.apple.application-bundle' && "
                              "kMDItemFSName == 'Luminar*.app'"], capture_output=True, text=True, timeout=8).stdout
        found += [Path(x) for x in out.splitlines() if x.endswith(".app") and _is_neo(Path(x))]
    except Exception:  # noqa: BLE001
        pass
    if found:
        return found
    try:                                                     # registro de apps de macOS (sin Spotlight)
        out = subprocess.run([LSREGISTER, "-dump"], capture_output=True, text=True, timeout=20, errors="replace").stdout
        for m in re.finditer(r"path:\s+(.+?\.app)(?=\s|$)", out, re.M):
            p = Path(m.group(1).strip())
            if _is_neo(p) and p not in found:
                found.append(p)
    except Exception:  # noqa: BLE001
        pass
    return found


def _names_from(app: Path) -> None:
    """APP (para «tell application») y EXE (proceso, para pgrep/pkill) de la app encontrada, por su Info.plist."""
    global APP, EXE
    try:
        import plistlib
        info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    except Exception:  # noqa: BLE001
        info = {}
    APP = str(info.get("CFBundleName") or app.name[:-4])
    EXE = str(info.get("CFBundleExecutable") or APP)


def app_path() -> Path | None:
    """Luminar Neo.app: en Aplicaciones (o una carpeta dentro), la del usuario, Setapp, Spotlight o el registro de apps
    de macOS. Encontrada, se recuerda mientras exista; no encontrada, se vuelve a mirar pasados RECHECK_S segundos."""
    if sys.platform != "darwin":
        return None
    p = _FOUND["path"]
    if p is not None and Path(p).is_dir():
        return p
    if p is None and time.monotonic() - _FOUND["t"] < RECHECK_S:
        return None
    cands = sorted(set(_candidates()), key=_rank)
    p = cands[0] if cands else None
    if p is not None and p != _FOUND["path"]:
        _names_from(p)
        _preset_files.cache_clear()                          # (recién instalado: sus preajustes, también nuevos)
    _FOUND.update(path=p, t=time.monotonic())
    return p


def _data_dirs() -> list[Path]:
    """Carpetas de datos de Luminar en el Mac (la normal y la de la App Store, que va «en su contenedor»)."""
    home = Path.home() / "Library"
    out = []
    for base in (home / "Application Support", home / "Containers", home / "Group Containers"):
        try:
            out += [d for d in base.iterdir() if "luminar" in d.name.lower() and d.is_dir()]
        except OSError:
            continue
    return out


@lru_cache(maxsize=1)
def _preset_files() -> tuple[Path, ...]:
    found = []
    for d in _data_dirs():
        try:
            for f in d.rglob("template.lmps"):
                if f.parent.suffix == ".lnp" and "user" in f.parent.parent.name.lower():
                    found.append(f)
                if len(found) > 400:
                    break
        except OSError:
            continue
    return tuple(found)


def _user_presets() -> list[str]:
    out = []
    for f in _preset_files():
        try:
            out.append(str(json.loads(f.read_text(encoding="utf-8")).get("name", "")).strip())
        except (OSError, ValueError):
            continue
    return out


def find_preset() -> str | None:
    have = {n.lower(): n for n in _user_presets()}
    return next((have[p.lower()] for p in PRESETS if p.lower() in have), None)


def available() -> tuple[bool, str]:
    if sys.platform != "darwin":
        return False, "solo en el Mac"
    from rawflow import imagen_win
    if imagen_win.no_apps():
        return False, "desactivado en pruebas"
    if not app_path():
        return False, "no encuentro Luminar Neo"
    global PRESET
    if _preset_files():                  # se sabe dónde guarda Luminar los preajustes: tiene que estar
        found = find_preset()
        if not found:
            return False, f"no encuentro el preajuste «{' » ni «'.join(PRESETS)}» en Mis preajustes de Luminar"
        PRESET = found
    return True, ""                      # (si no se sabe dónde están, se busca en la propia ventana de Luminar)


def informe() -> str:
    """Una línea para el informe de soporte."""
    p = app_path()
    if not p:
        return "Luminar Neo: NO ENCONTRADO"
    ok, why = available()
    pres = _user_presets()
    return (f"Luminar Neo: {p} · {'listo, preajuste ' + PRESET if ok else why} · "
            f"{len(pres)} preajustes propios{(' (' + ', '.join(pres[:6]) + ')') if pres else ''}")


# ---------------------------------------------------------------- menús (Accesibilidad)
def _osa(script: str, timeout: int = 30) -> str:
    try:
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):        # (1-ene-2027) pulsar un menú que abre un selector no vuelve hasta que se cierra: no es un fallo,
        return ""                                        # y tiraba el paso. Lo que hacía falta se comprueba después
    return r.stdout.strip()


def menu_dump() -> list[list[str]]:
    """Todos los menús de Luminar, hasta 3 niveles: [["Archivo", "Catálogo", "Nuevo…"], …]."""
    script = f'''
set out to ""
tell application "System Events" to tell process "{APP}"
  repeat with t in menu bar items of menu bar 1
    set tn to name of t
    try
      repeat with mi in menu items of menu 1 of t
        set n to name of mi
        if n is not missing value then
          set out to out & tn & tab & n & linefeed
          try
            repeat with sm in menu items of menu 1 of mi
              set sn to name of sm
              if sn is not missing value then set out to out & tn & tab & n & tab & sn & linefeed
            end repeat
          end try
        end if
      end repeat
    end try
  end repeat
end tell
return out'''
    try:
        return [ln.split("\t") for ln in _osa(script, timeout=40).splitlines() if ln.strip()]
    except Exception:  # noqa: BLE001
        return []


def _starts(name: str, cands) -> bool:
    from rawflow.imagen_ui import norm
    n = norm(name).strip(" .…")
    return any(n.startswith(norm(c)) for c in cands)


def find_menu(last, parent=(), menus=None) -> list[str] | None:
    """La ruta del menú cuyo último rótulo empieza por uno de `last` (y su padre por uno de `parent`, si se da)."""
    for path in menus if menus is not None else menu_dump():
        if len(path) >= 2 and _starts(path[-1], last) and (not parent or _starts(path[-2], parent)):
            return path
    return None


def _q(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def click_menu(path: list[str]) -> None:
    ref = f'menu bar item "{_q(path[0])}" of menu bar 1'
    for item in path[1:-1]:
        ref = f'menu item "{_q(item)}" of menu 1 of {ref}'
    _osa(f'tell application "System Events" to tell process "{APP}" to click menu item "{_q(path[-1])}" of menu 1 '
         f'of {ref}')


def _menu(s, last, parent=(), what: str = "") -> None:
    from rawflow.imagen_ui import UIError
    menus: list[list[str]] = []
    path = None
    for _ in range(3):                   # (1-ene-2027) recién abierto, o con un aviso delante, los menús aún no están
        s.activate(app=APP, process=APP)
        menus = menu_dump()
        path = find_menu(last, parent, menus)
        if path or s.should_stop():
            break
        time.sleep(2)
    if not path:
        _diag(s, f"luminar-menu-{what or last[0]}", menus)
        raise UIError(f"No encuentro «{' › '.join(parent[:1] + last[:1]) if parent else last[0]}» en los menús de "
                      "Luminar.")
    click_menu(path)
    time.sleep(1.2)


# ---------------------------------------------------------------- ventana
def _rect() -> tuple[float, float, float, float]:
    from rawflow.imagen_ui import _win
    x, y, w, h = _win(APP)
    return float(x), float(y), float(w), float(h)


def _inside(b: dict, region, r=None) -> bool:
    x, y, w, h = r or _rect()
    cx, cy = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
    return x + region[0] * w <= cx <= x + region[2] * w and y + region[1] * h <= cy <= y + region[3] * h


def _click_box(s, b: dict, after: float = 0.8) -> None:
    s.click(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)
    time.sleep(after)


def _esc(s) -> None:
    s.keys("53")                         # Esc


def _find_any(s, texts, boxes, exact=False, region=None, r=None) -> list[dict]:
    out = []
    for t in texts:
        out += [b for b in s.find(t, exact=exact, boxes=boxes) if not region or _inside(b, region, r)]
    return out


def _diag(s, label: str, menus=None, boxes=None) -> None:
    """Captura + textos leídos (imagen_ui._diag) y, aparte, el menú entero de Luminar: con eso se ve qué rótulo
    tiene en ESTE Mac lo que no se encontró."""
    try:
        from rawflow.imagen_ui import _diag as diag
        diag(s, label, boxes)
        from rawflow import core
        d = core.diag_dir()              # (20-dic-2026) la misma; en pruebas, la temporal
        d.mkdir(parents=True, exist_ok=True)
        rows = menus if menus is not None else menu_dump()
        (d / f"{time.strftime('%Y%m%d-%H%M%S')}-{label}-menus.txt").write_text(
            "\n".join(" › ".join(p) for p in rows) or "(sin menús: ¿falta el permiso de Accesibilidad?)",
            encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def _panels() -> int:
    """Ventanas + hojas de Luminar (y +100 si está el servicio de «Abrir/Guardar» de macOS): cambia al abrirse un
    selector de carpetas o «Guardar como», sin depender de leer la pantalla."""
    script = f"""tell application "System Events"
  set k to 0
  if exists process "{APP}" then
    tell process "{APP}"
      set k to count windows
      repeat with w in windows
        set k to k + (count sheets of w)
      end repeat
    end tell
  end if
  if exists process "Open and Save Panel Service" then
    if (count windows of process "Open and Save Panel Service") > 0 then set k to k + 100
  end if
end tell
return k"""
    try:
        v = _osa(script, timeout=10)
        return int(v) if v.lstrip("-").isdigit() else -1
    except Exception:  # noqa: BLE001
        return -1


def _pide_panel(s, last, parent, what: str) -> bool:
    """Un menú que abre un selector de macOS. Si no se abre (Luminar aún estaba en otra cosa y la orden se perdió), se pide otra vez."""
    for k in range(3):
        before = _panels()
        _menu(s, last, parent, what)
        if _wait_panel(s, before, 15 if k else 10):
            return True
    return False


def _wait_panel(s, before: int, timeout: float = 15) -> bool:
    """¿Se abrió un selector/«Guardar» (cambió _panels)? Espera como mucho `timeout` s."""
    from rawflow.imagen_ui import UIError
    t0 = time.time()
    while time.time() - t0 < timeout:
        if s.should_stop():
            raise UIError("Cancelado.")
        v = _panels()
        if v != before and v >= 0:
            time.sleep(0.8)
            return True
        time.sleep(0.4)
    return False


def _running() -> bool:
    return subprocess.run(["pgrep", "-x", EXE], capture_output=True).returncode == 0


def close(wait: int = 30) -> None:
    if not _running():
        return
    # (1-ene-2027) sin esperar a que conteste: si Luminar pregunta «¿Guardar los cambios?», no vuelve hasta que alguien responda, y a los 30 s daba un error
    # antes de llegar al «No guardar» de aquí abajo (Luminar se quedaba abierto)
    subprocess.Popen(["osascript", "-e", f'if application "{APP}" is running then tell application "{APP}" to quit'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = time.time()
    while _running() and time.time() - t0 < wait:
        time.sleep(0.5)
        # «¿Guardar los cambios?» al salir: no hace falta (el catálogo del evento ya está guardado)
        for t in ("No guardar", "Don't Save", "Don’t Save"):
            _osa(f'tell application "System Events" to tell process "{APP}"\n'
                 f'  try\n    click button "{t}" of window 1\n  end try\nend tell', timeout=5)
    if _running():
        subprocess.run(["pkill", "-x", EXE], capture_output=True)
        time.sleep(1)


# ---------------------------------------------------------------- el paso
def run(event_dir: Path, src: Path, out: Path, log: Log, should_stop=lambda: False,
        progress=lambda f: None, prepared: Path | None = None) -> int:
    """Todo el paso (como luminar_win.run). Devuelve cuántas fotos hay en `out` con el preajuste comprobado."""
    from rawflow.imagen_ui import Screen, UIError, check_permissions
    event_dir, src, out = Path(event_dir), Path(src), Path(out)
    fotos = lw._jpgs(src)
    n = len(fotos)
    if not n:
        return 0
    falta = check_permissions()
    if falta:
        raise UIError(f"Luminar necesita el permiso de {falta} para RawFlow (Ajustes del Sistema › Privacidad).")
    s = Screen(log, should_stop)
    tmp = out.with_name(out.name + ".exportando")
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        _open(s, log)
        _new_catalog(s, lw._catalog_for(event_dir), log)
        _add_folder(s, src, n, log)
        same: list[str] = []
        for vez in range(2):
            _select_all(s)
            _apply_preset(s, log)
            _sync_all(s, n, log)
            k = _export(s, tmp, n, log, should_stop, progress, src.name)
            if k < n:
                raise UIError(f"Luminar exportó {k} de {n} fotos.")
            ok, same = changed(src, tmp)
            if ok * 2 >= n:
                break
            if vez:
                raise UIError(f"«{PRESET}» no se aplicó a {len(same)} de {n} fotos ({', '.join(same[:5])}).")
            log(f"   («{PRESET}» no se pegó en {len(same)} de {n} fotos: vuelvo a aplicarlo y exportar)")
            shutil.rmtree(tmp, ignore_errors=True)
        from rawflow import core
        rotas = [p.name for p in lw._jpgs(tmp) if core.jpeg_cut(p)]      # (1-ene-2027, como en Windows) ninguna cortada a las finales
        if rotas:
            raise UIError(core.segun(len(rotas), "Luminar dejó {n} foto[s] cortada[s] a medias ") + f"({', '.join(rotas[:5])}).")
        if same:
            log(core.segun(len(same), "Luminar: {n} foto[s] casi no [cambia|cambian] con ") + f"«{PRESET}» ({', '.join(same[:5])}): "
                + core.segun(len(same), "se [deja|dejan] así."))
        core.swap_finals(tmp, out, core.delivered_finals(event_dir))      # (las que un evento terminado ya entregó se quedan)
        log(f"✓  Luminar: {n:,} fotos con «{PRESET}» en «{out.name}».")
        return len(lw._jpgs(out))
    finally:                                             # (1-ene-2027: primero se cierra; aún exportando, volvía a hacer la carpeta que se acababa de quitar)
        try:
            close()
        except Exception:  # noqa: BLE001
            pass
        shutil.rmtree(tmp, ignore_errors=True)


def _open(s, log: Log) -> None:
    from rawflow.imagen_ui import UIError
    close(wait=20)                       # estado conocido: abierto de cero
    log("Luminar: abriendo…")
    subprocess.run(["open", "-a", str(app_path())], capture_output=True, timeout=30)
    t0 = pedido = time.time()
    while time.time() - t0 < 120:
        if time.time() - pedido > 25 and not _running():       # (1-ene-2027) se pidió y no arrancó (o se cerró al arrancar): se pide otra vez
            pedido = time.time()
            subprocess.run(["open", "-a", str(app_path())], capture_output=True, timeout=30)
        if s.should_stop():
            raise UIError("Cancelado.")
        n = _osa(f'tell application "System Events" to if exists process "{APP}" then count windows of process "{APP}"',
                 timeout=10)
        if n.isdigit() and int(n) > 0:
            break
        time.sleep(1)
    else:
        raise UIError("Luminar no llegó a abrirse.")
    s.activate(app=APP, process=APP)
    _espera_lista(s, log)


def _espera_lista(s, log: Log) -> None:
    """Hasta que se ve su ventana de siempre. (1-ene-2027, como en Windows) Antes puede decir que no encuentra su último catálogo —pasa siempre la primera vez
    tras llevar los catálogos a otra carpeta— y se le hace uno; o pedir la cuenta, y eso solo lo arregla la persona: se dice tal cual."""
    from rawflow.imagen_ui import UIError
    t0, creados, pide = time.time(), 0, 0
    while time.time() - t0 < 90:
        if s.should_stop():
            raise UIError("Cancelado.")
        boxes = s.ocr()
        msg = lw._blocked(boxes)
        pide = pide + 1 if msg else 0
        if pide >= 4:                    # (varias lecturas seguidas: al abrir, asoma un momento)
            _diag(s, "luminar-cuenta", boxes=boxes)
            raise UIError(msg)
        crear = _find_any(s, M_CREATE, boxes) if lw._dice_que_falta(boxes) and creados < 2 else []
        if crear:
            log("   (Luminar no encuentra su último catálogo: creo uno nuevo para que arranque)")
            creados += 1
            before = _panels()
            _click_box(s, crear[0], after=1.0)
            if _wait_panel(s, before):
                from rawflow import core
                d = lw.catalog_dir()
                d.mkdir(parents=True, exist_ok=True)
                _guarda_como(s, core.unique_folder(d / "RawFlow arranque"))
            t0 = time.time()
            continue
        if not msg and not lw._dice_que_falta(boxes) and _find_any(s, ("Exportar", "Añadir fotos", "Export", "Add Photos"), boxes):
            return
        time.sleep(0.8)
    _diag(s, "luminar-abrir")
    raise UIError("Luminar se abrió, pero no llegó a enseñar sus fotos ni «Exportar».")


def _veces(boxes, name: str) -> int:
    """En cuántos sitios de la pantalla se lee ese nombre."""
    from rawflow.imagen_ui import norm
    return sum(norm(name)[:14] in norm(b["t"]) for b in boxes)


def _va_a(s, d: Path) -> list[dict]:
    """El selector de macOS, ya abierto, en esa carpeta: ⌘⇧G y la ruta, hasta que se lee su nombre en él. (1-ene-2027) Si esa orden se perdía, el selector se
    quedaba en la última que usó: al exportar era la de Retouch4me, y Luminar escribía encima de ellas. → lo que se lee, para pulsar el botón."""
    boxes: list[dict] = []
    for _ in range(4):
        s.goto_folder(d)
        boxes = s.ocr()
        if _veces(boxes, d.name):
            break
    return boxes


def _elige_carpeta(s, d: Path, textos, nunca: str = "", habia: int = 0) -> None:
    """Esa carpeta en el selector ya abierto, y su botón principal (abajo a la derecha). Si el clic se perdió, el selector sigue ahí: se pulsa otra vez.
    `nunca`: la carpeta a la que no se puede ir, y las veces que su nombre ya se leía antes de abrirlo: si `d` no se lee y ese sale una vez más, es que el
    selector está en ella."""
    from rawflow.imagen_ui import UIError
    abierto = _panels()
    boxes = _va_a(s, d)
    if nunca and not _veces(boxes, d.name) and _veces(boxes, nunca) > habia:
        _diag(s, "luminar-otra-carpeta", boxes=boxes)
        _esc(s)
        raise UIError(f"El selector de Luminar se quedó en «{nunca}»: no exporto ahí, que escribiría encima de esas fotos.")
    for k in range(4):
        b = _find_any(s, textos, boxes, exact=True)
        if b:
            _click_box(s, max(b, key=lambda q: (q["y"], q["x"])), after=1.5)
        elif not k:
            s.keys("36")
        t0 = time.time()
        while time.time() - t0 < 5:
            if _panels() not in (abierto, -1):
                return
            time.sleep(0.5)
        boxes = s.ocr()


def _guarda_como(s, path: Path) -> None:
    """El «Guardar como» de macOS, ya abierto: la carpeta (⌘⇧G), el nombre e Intro."""
    s.goto_folder(path.parent)           # (se vuelve al campo del nombre)
    s.keys("a", "command")
    s.type(path.stem)
    time.sleep(0.5)
    s.keys("36")                         # Intro = Guardar


def _new_catalog(s, path: Path, log: Log) -> None:
    from rawflow.imagen_ui import UIError
    log(f"Luminar: catálogo nuevo «{path.stem}»…")
    path.parent.mkdir(parents=True, exist_ok=True)
    if not _pide_panel(s, M_NEW, M_CATALOG, "catalogo"):
        _diag(s, "luminar-guardar-como")
        raise UIError("Luminar no abrió «Guardar como» para el catálogo nuevo.")
    _guarda_como(s, path)
    t0 = time.time()
    while time.time() - t0 < 60:
        if s.should_stop():
            raise UIError("Cancelado.")
        boxes = s.ocr()
        rep = _find_any(s, ("Reemplazar", "Replace"), boxes, exact=True)
        if rep:                          # ya existía (no debería: el nombre es nuevo)
            _click_box(s, rep[0], after=1.5)
            continue
        if _find_any(s, EMPTY, boxes):
            time.sleep(1)
            return
        time.sleep(1)
    _diag(s, "luminar-catalogo")
    raise UIError("Luminar no abrió el catálogo nuevo (vacío).")


def _add_folder(s, src: Path, n: int, log: Log) -> None:
    from rawflow.imagen_ui import UIError
    log(f"Luminar: añadiendo las {n:,} fotos de «{src.name}»…")
    if not _pide_panel(s, M_ADD_FOLDER, (), "anadir"):
        _diag(s, "luminar-anadir")
        raise UIError("Luminar no abrió el selector de carpetas.")
    _elige_carpeta(s, src, CONFIRM)
    t0 = time.time()
    while time.time() - t0 < max(120, n * 2):
        if s.should_stop():
            raise UIError("Cancelado.")
        boxes = s.ocr()
        if s.find(src.name, boxes=boxes) and not _find_any(s, EMPTY, boxes):
            time.sleep(3)
            return
        time.sleep(1)
    _diag(s, "luminar-importar")
    raise UIError("Luminar no mostró las fotos añadidas.")


def _select_all(s) -> None:
    x, y, w, h = _rect()
    s.activate(app=APP, process=APP)
    s.click(x + 0.45 * w, y + 0.5 * h)
    time.sleep(0.5)
    s.keys("a", "command")
    time.sleep(1.0)


def _is_item(text: str, name: str) -> bool:
    from rawflow.imagen_ui import norm
    t, nn = norm(text).strip(" .…"), norm(name)
    return nn[:10] in t if len(nn) >= 10 else t == nn


def _apply_preset(s, log: Log) -> None:
    """Pestaña Preajustes (barra derecha) → Mis preajustes → el preajuste."""
    from rawflow.imagen_ui import UIError
    right = (0.72, 0.04, 1.0, 0.97)
    names = [PRESET] + [p for p in PRESETS if p != PRESET]
    for _ in range(8):
        r = _rect()
        boxes = s.ocr()
        item = [b for b in boxes for nm in names if _is_item(b["t"], nm) and _inside(b, right, r)]
        if item:
            log(f"Luminar: aplicando «{item[0]['t'].strip()}»…")
            _click_box(s, min(item, key=lambda b: b["y"]), after=3.0)
            return
        mis = _find_any(s, ("Mis preajustes", "My Presets"), boxes, region=right, r=r)
        if mis:
            _click_box(s, mis[0], after=1.5)
            continue
        tab = _find_any(s, ("Preajustes", "Presets"), boxes, exact=True, region=(0.6, 0.0, 1.0, 0.25), r=r)
        if tab:
            _click_box(s, tab[0], after=1.5)
        else:
            time.sleep(1.5)
    _diag(s, "luminar-preajuste")
    raise UIError(f"No encuentro el preajuste «{PRESET}» en Mis preajustes de Luminar.")


def _sync_all(s, n: int, log: Log) -> None:
    """Copiar ajustes (la foto con el preajuste) → todas seleccionadas → Pegar ajustes. Por el menú de macOS; si
    este Luminar no los tiene ahí, por su botón «Acciones» (como en Windows)."""
    log(f"Luminar: copiando «{PRESET}» a las {n:,} fotos…")
    cp = pg = None
    for _ in range(3):                   # (1-ene-2027) a veces macOS no contesta con los menús: no es que no estén
        menus = menu_dump()
        cp, pg = find_menu(M_COPY, (), menus), find_menu(M_PASTE, (), menus)
        if menus:
            break
        time.sleep(2)
    if cp and pg:
        s.activate(app=APP, process=APP)
        click_menu(cp)
        time.sleep(1.0)
        _select_all(s)
        click_menu(pg)
    else:
        _acciones(s, ("Copiar ajustes", "Copy Adjustments"))
        _select_all(s)
        _acciones(s, ("Pegar ajustes", "Paste Adjustments"))
    # (1-ene-2027, como en Windows) ni una vez «Pegando ajustes…» con 40 fotos o más: la orden se perdió, y se exportaba la boda entera sin CINEMA para notarlo
    # al final. Pegar lo mismo otra vez no cambia nada.
    veces = 0 if not (cp and pg) else 4 if n >= 40 else 1      # (con pocas es un suspiro y no se ve: se pega dos veces y ya)
    for _ in range(veces):
        if _pegando(s, n):
            break
        s.activate(app=APP, process=APP)
        click_menu(cp)               # type: ignore[arg-type]   # (quizá la que se perdió fue la de copiar: la foto activa sigue siendo la del preajuste)
        time.sleep(1.0)
        click_menu(pg)               # type: ignore[arg-type]
    else:
        _pegando(s, n)
    time.sleep(2)


def _pegando(s, n: int) -> bool:
    """Espera a que acabe «Pegando ajustes…» (4 lecturas seguidas sin verlo). ¿Se llegó a ver?"""
    from rawflow.imagen_ui import UIError, norm
    t0, quiet, vio = time.time(), 0, False
    time.sleep(0.4)
    while time.time() - t0 < max(60, n * 1.5) and quiet < 4:
        if s.should_stop():
            raise UIError("Cancelado.")
        busy = any(k in norm(b["t"]) for b in s.ocr() for k in ("pegando", "pasting", "sincroniz", "syncing"))
        vio, quiet = vio or busy, 0 if busy else quiet + 1
        time.sleep(1)
    return vio


def _acciones(s, item) -> None:
    from rawflow.imagen_ui import UIError
    for _ in range(3):
        r = _rect()
        boxes = s.ocr()
        a = _find_any(s, ("Acciones", "Actions"), boxes, exact=True, region=(0.55, 0, 0.95, 0.1), r=r)
        if not a:
            time.sleep(1)
            continue
        _click_box(s, a[0], after=1.0)
        aj = [b for b in _find_any(s, ("Ajustes", "Adjustments"), s.ocr(), exact=True) if b["y"] > a[0]["y"] + 5]
        if aj:
            _click_box(s, min(aj, key=lambda b: b["y"]), after=0.9)
            it = _find_any(s, item, s.ocr(), exact=True)
            if it:
                _click_box(s, it[0], after=1.2)
                return
        _esc(s)
        time.sleep(1)
    _diag(s, "luminar-acciones")
    raise UIError(f"No encuentro «{item[0]}» en Luminar (ni en sus menús ni en «Acciones»).")


def _count(text: str, n: int) -> int:
    from rawflow.imagen_ui import norm
    t = norm(text)
    for k in ("eleccionad", "selected"):
        if k in t:
            return lw._count(t.split(k)[0] + "eleccionad", n)
    return 0


def _pide_exportar(s, n: int, log: Log, should_stop) -> list[dict]:
    """Todas elegidas, Exportar → «JPEG · 100 % de calidad», y el selector de la carpeta abierto. Cada clic puede perderse: se mira qué hay y se vuelve a pedir.
    → lo que se leía justo antes de abrirse el selector."""
    from rawflow.imagen_ui import UIError, norm
    is_q = lambda q: ("calidad" in norm(q["t"]) or "quality" in norm(q["t"])) and "100" in re.sub(r"\s", "", q["t"])  # noqa: E731
    k, calidad, pedidas = 0, False, 0
    boxes: list[dict] = []
    for _ in range(6):
        _select_all(s)
        r = _rect()
        b = _find_any(s, ("Exportar", "Export"), s.ocr(), exact=True, region=(0.7, 0, 1.0, 0.1), r=r)
        if not b:
            time.sleep(2)
            continue
        _click_box(s, b[0], after=1.5)
        k, t1, qs = 0, time.time(), []
        while time.time() - t1 < max(20, n * 0.15):
            if should_stop() or s.should_stop():
                raise UIError("Cancelado.")
            boxes = s.ocr()
            k = max([k] + [_count(q["t"], n) for q in boxes])
            qs = [q for q in boxes if is_q(q)] or qs
            if k >= n and qs or not (k or qs) and time.time() - t1 > 8 + n * 0.02:       # (1-ene-2027: si el menú ni se abrió, no se le espera entero)
                break
            time.sleep(1)
        calidad = calidad or bool(qs)
        if k >= n and qs:
            # (20-dic-2026, auditoría: aquí se pisaba «before», el conjunto de JPEG de antes, y el paso 6 fallaba siempre en el Mac)
            paneles = _panels()
            _click_box(s, min(qs, key=lambda q: q["y"]), after=0.5)
            if _wait_panel(s, paneles):
                return boxes
            pedidas += 1
            log("   (Luminar no abrió el selector de la carpeta: vuelvo a pedirlo)")
        else:
            log(f"Luminar: Exportar muestra {k} de {n} seleccionadas; reintento…")
        _esc(s)
        time.sleep(1)
    _diag(s, "luminar-exportar", boxes=boxes)
    raise UIError("Luminar no abrió el selector de la carpeta de exportación." if pedidas else f"Luminar no seleccionó las {n} fotos para exportar." if k < n or calidad
                  else "No encuentro «JPEG · 100 % de calidad» en Exportar de Luminar.")


def _export(s, out: Path, n: int, log: Log, should_stop=lambda: False, progress=lambda f: None, origen: str = "") -> int:
    """`origen`: el nombre de la carpeta de la que salen las fotos (ahí no se exporta nunca)."""
    from rawflow.imagen_ui import UIError
    out.mkdir(parents=True, exist_ok=True)
    before = {p.name for p in lw._jpgs(out)}
    veia = _pide_exportar(s, n, log, should_stop)
    log(f"Luminar: exportando {n:,} JPEG (100 %) a «{out.name}»…")
    _elige_carpeta(s, out, CONFIRM + ("Exportar", "Export"), origen, _veces(veia, origen) if origen else 0)
    t0 = last_t = first_t = mira_t = time.time()
    last, muerto = -1, 0
    while True:
        if should_stop():
            raise UIError("Cancelado.")
        fs = [p for p in lw._jpgs(out) if p.name not in before or p.stat().st_mtime >= t0 - 5]
        k = len(fs)
        progress(min(1.0, k / max(1, n)))
        if k != last:
            last, last_t = k, time.time()
            if k:
                log(f"Luminar: {k:,} de {n:,} exportadas")
                if k == 1:
                    first_t = time.time()
                elif k >= 3:
                    try:
                        from rawflow import core, live
                        per = (time.time() - first_t) / (k - 1)
                        live.set_eta(core.STEP_LUM, per * (n - k))
                        live.set("lum", f"{k:,} de {n:,} fotos  ·  {per:.1f} s por foto  ·  CINEMA")
                    except Exception:  # noqa: BLE001
                        pass
        if k >= n:
            lw._settled(fs)
            lw._whole(fs, log, should_stop)              # (1-ene-2027, como en Windows) y TODAS enteras, no solo quietas 3 s
            return len(lw._jpgs(out))
        if time.time() - mira_t > 8:                     # (1-ene-2027) si Luminar se cerró, se sabe ya: en una boda de 800 se le esperaba 40 minutos
            mira_t, muerto = time.time(), 0 if _running() else muerto + 1
            if muerto > 1:
                raise UIError(f"Luminar se cerró mientras exportaba ({k} de {n}).")
        if time.time() - last_t > lw.paciencia(n, k, last_t - first_t):
            _diag(s, "luminar-exportando")
            raise UIError(f"Luminar dejó de exportar ({k} de {n}).")
        time.sleep(1.5)


# ---------------------------------------------------------------- comprobar que se aplicó
def _small(p: Path, w: int = 96) -> bytes | None:
    """La foto en pequeño (RGB, `w` de ancho), con Qt: en el Mac no hay OpenCV."""
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QImage, QImageReader
    rd = QImageReader(str(p))
    sz = rd.size()
    if not sz.isValid() or sz.width() <= 0:
        return None
    rd.setScaledSize(QSize(w, max(1, round(sz.height() * w / sz.width()))))
    img = rd.read()
    if img.isNull():
        return None
    img = img.convertToFormat(QImage.Format.Format_RGB888)
    row = img.width() * 3
    bits = bytes(img.constBits())
    bpl = img.bytesPerLine()
    return b"".join(bits[y * bpl:y * bpl + row] for y in range(img.height()))


def changed(src: Path, out: Path, min_diff: float = 2.0) -> tuple[int, list[str]]:
    """Como luminar_win._changed (diferencia media de píxeles en pequeño: sin el preajuste ≈1, con él ≈5), sin
    OpenCV. (cuántas cambiaron, las que no)."""
    from concurrent.futures.thread import ThreadPoolExecutor

    def diff(p: Path) -> float:
        try:
            a, b = _small(p), _small(Path(out) / p.name)
            if not a or not b or len(a) != len(b):
                return 0.0 if not b else 99.0
            return sum(abs(x - y) for x, y in zip(a, b)) / len(a)
        except Exception:  # noqa: BLE001
            return 0.0
    fotos = lw._jpgs(src)
    with ThreadPoolExecutor(max(2, min(6, (os.cpu_count() or 4) // 2))) as ex:
        ds = list(ex.map(diff, fotos))
    same = [p.name for p, d in zip(fotos, ds) if d < min_diff]
    return len(fotos) - len(same), same
