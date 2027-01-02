"""Paso 6 · Luminar Neo (Windows), pedido del usuario el 24-nov-2026 (video «PASO 5 LUMINAR»):

  1. catálogo NUEVO para el evento (Archivo → Catálogo → Nuevo), así no se mezclan fotos de eventos distintos;
  2. «Añadir carpeta con imágenes» (Ctrl+Mayús+N) → la carpeta «1 Original/Retouch4me» del evento;
  3. a una foto, el preajuste «CINEMA AJUSTE» (Mis preajustes); Acciones → Ajustes → Copiar ajustes; todas
     seleccionadas → Pegar ajustes;
  4. Exportar → «JPEG · 100 % de calidad» → carpeta «2 Fotos finales» (mismos nombres: 1.jpg, 2.jpg…).

Luminar no tiene línea de comandos: se maneja su ventana leyendo la pantalla (OCR de Windows) y con clics, como
Bridge e Imagen en imagen_win. Las fotos nunca se tocan: Luminar solo lee «1 Original/Retouch4me» y escribe en la nueva.
Al terminar se comprueba que cada foto exportada CAMBIÓ respecto a la de Retouch4me (si el preajuste no se aplicó,
saldrían iguales) y se cierra Luminar.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from collections.abc import Callable

EXE = "Luminar Neo.exe"
PRESETS = ("CINEMA AJUSTE", "CINEMA")    # el primero que exista en Mis preajustes (26-nov-2026: el del usuario es «CINEMA»)
PRESET = PRESETS[0]                     # el que se usa: lo fija available() con el que encuentre
_ROAM = Path(os.environ.get("APPDATA") or (Path.home() / "AppData/Roaming"))
DATA = _ROAM / "Luminar Neo"
Log = Callable[[str], None]


def app_path() -> Path | None:
    for base in (os.environ.get("ProgramW6432"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if not base:
            continue
        for p in (Path(base) / "Skylum" / "Luminar Neo" / EXE, Path(base) / "Programs" / "Luminar Neo" / EXE):
            if p.exists():
                return p
    return None


def _user_presets() -> list[str]:
    """Nombres de Mis preajustes (cada preajuste es una carpeta .lnp con su template.lmps en JSON)."""
    out = []
    for f in (DATA / "Data" / "Presets" / "Users").glob("*.lnp/template.lmps"):
        try:
            out.append(str(json.loads(f.read_text(encoding="utf-8")).get("name", "")).strip())
        except (OSError, ValueError):
            continue
    return out


def find_preset() -> str | None:
    """El nombre, tal cual está en Luminar, del primero de PRESETS que exista; None si ninguno."""
    have = {n.lower(): n for n in _user_presets()}
    return next((have[p.lower()] for p in PRESETS if p.lower() in have), None)


def preset_exists(name: str | None = None) -> bool:
    if name is None:
        return find_preset() is not None
    return name.lower() in {n.lower() for n in _user_presets()}


def _is_item(text: str, name: str) -> bool:
    """¿Este rótulo de la lista es el preajuste `name`? Los largos salen cortados («CINEMA AJUS…»); uno corto como
    «CINEMA» se compara entero (que no valga «Cinematic» ni otro que empiece igual)."""
    from rawflow import imagen_win as iw
    t, n = iw.norm(text).strip(" .…"), iw.norm(name)
    if len(n) >= 10:
        return n[:10] in t
    return t == n


def available() -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "solo en Windows"
    from rawflow import imagen_win
    if imagen_win.no_apps():
        return False, "desactivado en pruebas"
    if not app_path():
        return False, "no encuentro Luminar Neo"
    global PRESET
    found = find_preset()
    if not found:                                    # (20-dic-2026) falta: RawFlow trae una copia y la crea
        from rawflow import preajustes
        if preajustes.ensure_luminar()[0]:
            found = find_preset()
    if not found:
        return False, f"no encuentro el preajuste «{' » ni «'.join(PRESETS)}» en Mis preajustes de Luminar"
    PRESET = found
    return True, ""


def _catalog_for(event_dir: Path) -> Path:
    from rawflow import core
    cat = catalog_dir() / (core.clean_name(Path(event_dir).name) or "Evento")
    cat = core.unique_folder(cat)                    # (si se rehace, otro catálogo nuevo: nunca se mezclan)
    return cat.parent / (cat.name + ".luminarneo")   # Luminar crea él la carpeta «<evento>»


def _lit(log: Log):
    """Pantallas encendidas mientras trabaja Luminar (winscreen.displays_on): con ellas apagadas su interfaz
    (Chromium) no se dibuja y la ventana se queda en blanco (5.05, 10-dic-2026)."""
    from rawflow import winscreen as ws
    if ws.MON_MODE[0]:
        log("   (enciendo las pantallas mientras trabaja Luminar: apagadas, su ventana sale en blanco; al acabar se "
            "apagan otra vez)")
    return ws.displays_on()


def prepare(event_dir: Path, log: Log, should_stop=lambda: False) -> Path:
    with _lit(log):
        return _prepare(event_dir, log, should_stop)


def run(event_dir: Path, src: Path, out: Path, log: Log, should_stop=lambda: False,
        progress=lambda f: None, prepared: Path | None = None) -> int:
    with _lit(log):
        return _run(event_dir, src, out, log, should_stop, progress, prepared)


def _prepare(event_dir: Path, log: Log, should_stop=lambda: False) -> Path:
    """27-nov-2026 (más rápido): Luminar abierto y con el catálogo NUEVO y vacío del evento, mientras Retouch4me
    termina sus últimas fotos (el motor de Retouch4me no tiene ventana: no se estorban). No toca ninguna foto: el
    paso 6 empieza igual, después del 5, solo que sin esperar a que Luminar se abra (~1:30 menos). Devuelve el
    catálogo; si algo falla, Luminar queda cerrado y el paso 6 lo hace todo como siempre."""
    from rawflow import imagen_win as iw
    s = iw.Screen(log, should_stop, EXE)
    cat = _catalog_for(event_dir)
    try:
        _open(s, log)
        _new_catalog(s, cat, log)
        return cat
    except Exception:
        try:
            iw.close_app(EXE, wait=30)
        except Exception:  # noqa: BLE001
            pass
        raise


def _still_prepared(s, cat: Path, log: Log = lambda m: None) -> bool:
    """¿Sigue abierto Luminar con el catálogo vacío que se preparó?
    27-nov-2026 (evento «26 nov 2026»): antes se ponía delante para mirarlo; con Chrome de la persona delante eso
    fallaba sin decir nada y se abría todo otra vez (catálogo de más, ~1 min perdido). Leer no necesita tenerlo
    delante (está en el monitor de trabajo): se mira tal cual y solo si no se ve se intenta traer delante."""
    if not cat or not Path(cat).exists():
        log("   (lo preparado antes no sirve: el catálogo ya no está; abro Luminar de nuevo)")
        return False
    if not s.main_window():
        log("   (lo preparado antes no sirve: Luminar se cerró; lo abro de nuevo)")
        return False
    empty = lambda boxes: bool(s.find("Aún no hay fotos", boxes=boxes))         # noqa: E731
    for k in range(3):
        try:
            if k == 2:
                s.front(force=True)
            if empty(s.ocr()) or empty(s.ocr_tiles(3)):
                return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(1.5)
    log("   (lo preparado antes no sirve: Luminar no muestra el catálogo vacío; lo abro de nuevo)")
    return False


def _run(event_dir: Path, src: Path, out: Path, log: Log, should_stop=lambda: False,
         progress=lambda f: None, prepared: Path | None = None) -> int:
    """Todo el paso. Devuelve cuántas fotos hay en `out` al terminar (con el preajuste comprobado).
    `prepared`: catálogo vacío ya abierto por prepare() (si ya no está, se abre todo como siempre)."""
    from rawflow import imagen_win as iw
    event_dir, src, out = Path(event_dir), Path(src), Path(out)
    fotos = _jpgs(src)
    n = len(fotos)
    if not n:
        return 0
    s = iw.Screen(log, should_stop, EXE)
    tmp = out.with_name(out.name + ".exportando")    # se exporta aparte y se cambia al final: nunca a medias
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        if prepared and _still_prepared(s, prepared, log):
            log(f"Luminar: ya estaba abierto con el catálogo nuevo «{Path(prepared).stem}».")
        else:
            _open(s, log)
            _new_catalog(s, _catalog_for(event_dir), log)
        # 27-nov-2026 (evento «26 nov 2026»: Luminar se abrió 4 veces): si un clic de la persona en otra ventana corta
        # una parte, se repite ESA parte con Luminar como está, no el paso entero (catálogo nuevo + volver a añadir).
        local = lambda what, fn, again=lambda: True: _local(s, log, should_stop, what, fn, again)   # noqa: E731
        local("añadir las fotos", lambda: _add_folder(s, src, n, log), lambda: _nothing_added(s))
        for vez in range(2):
            local("aplicar el preajuste", lambda: _aplica(s, log))
            local("copiar el preajuste", lambda: _sync_all(s, n, log))
            k = local("exportar", lambda: _export(s, tmp, n, log, should_stop, progress), lambda: not _jpgs(tmp))
            if k < n:
                raise iw.UIError(f"Luminar exportó {k} de {n} fotos.")
            ok, same = _changed(src, tmp)
            if ok * 2 >= n:
                break
            # la mayoría salió igual: el ajuste no se pegó. 27-nov-2026 (evento «26 nov 2026»: se pegó solo en la foto
            # activa, 342 de 343 sin CINEMA, y era el último intento → el evento se paró). Se repite aquí UNA vez,
            # con Luminar como está (catálogo y fotos ya dentro), antes de gastar un intento entero del paso.
            if vez:
                raise iw.UIError(f"«{PRESET}» no se aplicó a {len(same)} de {n} fotos ({', '.join(same[:5])}).")
            log(f"   («{PRESET}» no se pegó en {len(same)} de {n} fotos: vuelvo a aplicarlo y exportar, sin cerrar "
                "Luminar)")
            shutil.rmtree(tmp, ignore_errors=True)
        # (14-dic-2026) ninguna cortada a «2 Fotos finales»: la comparación de arriba no lo ve (una que no se puede
        # abrir contaba como «casi no cambia» y se dejaba así; una a medias se abre con la parte de abajo gris)
        from rawflow import core
        rotas = [p.name for p in _jpgs(tmp) if core.jpeg_cut(p)]
        if rotas:
            raise iw.UIError(core.segun(len(rotas), "Luminar dejó {n} foto[s] cortada[s] a medias ") + f"({', '.join(rotas[:5])}).")
        if same:
            log(core.segun(len(same), "Luminar: {n} foto[s] casi no [cambia|cambian] con ") + f"«{PRESET}» ({', '.join(same[:5])}): "
                + core.segun(len(same), "se [deja|dejan] así."))
        core.swap_finals(tmp, out, core.delivered_finals(event_dir))      # (las que un evento terminado ya entregó se quedan)
        log(f"✓  Luminar: {n:,} fotos con «{PRESET}» en «{out.name}».")
        return len(_jpgs(out))
    finally:                                         # (1-ene-2027: primero se cierra; aún exportando, tenía abierta una y la carpeta a medias se quedaba)
        try:
            iw.close_app(EXE, wait=30)
        except Exception:  # noqa: BLE001
            pass
        shutil.rmtree(tmp, ignore_errors=True)


def _local(s, log: Log, should_stop, what: str, fn, again=lambda: True):
    """`fn()` hasta 3 veces dentro del paso. Solo se repite si se cortó por la ventana (otra se puso delante, un clic
    de la persona…), Luminar sigue abierto y `again()` dice que repetirla no duplica nada; si no, el error sube y
    el paso se reintenta entero como siempre."""
    from rawflow import imagen_win as iw
    from rawflow import winscreen as ws
    for k in range(3):
        try:
            return fn()
        except (iw.UIError, ws.FocusLost) as e:
            msg = str(e).splitlines()[0] if str(e) else type(e).__name__
            if msg == "Cancelado." or should_stop() or s.should_stop() or k == 2 or not s.main_window():
                raise
            try:
                ok = again()
            except Exception:  # noqa: BLE001
                ok = False
            if not ok:
                raise
            log(f"   ({what}: {msg[:90]} · lo repito aquí, sin empezar Luminar de cero)")
            for w in ws.windows(exe=s.exe):          # un selector de carpetas a medias se cierra
                if any(x in w["title"].lower() for x in ("carpeta", "folder", "abrir", "examinar")):
                    try:
                        ws.close_window(w["hwnd"])
                    except Exception:  # noqa: BLE001
                        pass
            try:
                s.esc()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(3)


def _nothing_added(s) -> bool:
    """¿El catálogo sigue vacío? (entonces volver a añadir la carpeta no duplica nada)"""
    return bool(s.find("Aún no hay fotos", boxes=s.ocr()) or s.find("Aún no hay fotos", boxes=s.ocr_tiles(3)))


def catalog_dir() -> Path:
    """Donde quedan los catálogos de cada evento: «Catálogos Luminar RawFlow», en los datos de RawFlow (28-dic-2026; antes, en Imágenes)."""
    from rawflow import carpeta
    return carpeta.catalogos()


# ------------------------------------------------------------------------------------------------- pantalla
def _jpgs(folder: Path) -> list[Path]:
    return sorted(p for p in Path(folder).glob("*.jp*g") if not p.name.startswith(".")) if Path(folder).is_dir() else []


UI_WAIT = 90           # lo normal: la interfaz de Luminar responde antes (medido: 13-40 s)
BLANK_MAX = 240        # en blanco pero vivo: hasta aquí se espera, sin cerrarlo y abrirlo otra vez


def _blank_hint() -> str:
    """Si hay una unidad con avería, dicha (en «XV años» Luminar se quedó en blanco con la USB G: fallando)."""
    try:
        from rawflow import core
        bad = core.failing_drives()
    except Exception:  # noqa: BLE001
        bad = []
    if not bad:
        return ""
    letter, label, _h = bad[0]
    return (f" La unidad {letter}:{f' «{label}»' if label else ''} da errores de lectura y la última vez Luminar se "
            "quedó así con ella conectada: desconéctala y pulsa Reintentar.")


def _state() -> str:
    """Cómo estaban la tarjeta y los procesos cuando Luminar se quedó en blanco o no salió de su pantalla de carga.
    10-dic-2026 («Boda - 5 dic» 22:39-22:51): 3 intentos en blanco seguidos, justo tras 6 h 45 min de Retouch4me; a
    las 23:10, abierto a mano, salió en 12 s (con el mismo catálogo). Se descartó el catálogo; sin medir en el momento
    no se sabe qué lo retiene (¿motores de Retouch4me vivos, la tarjeta llena, otra app?). Nunca falla: '' si no sabe."""
    if os.environ.get("RAWFLOW_SIN_APPS") == "1":   # (las pruebas: sin nvidia-smi ni el segundo de espera)
        return ""
    parts: list[str] = []
    try:
        from rawflow import retouch_engine as r4m
        g = r4m._gpu_snapshot()
        if g:
            parts.append("tarjeta: " + g)
    except Exception:  # noqa: BLE001
        r4m = None
    try:
        from rawflow import core
        r = subprocess.run(["nvidia-smi", "--query-compute-apps=process_name,used_memory",
                            "--format=csv,noheader,nounits"], capture_output=True, timeout=5, **core.TEXT,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        apps = []
        for line in (r.stdout or "").splitlines():
            name, _, used = line.rpartition(",")
            name = Path(name.strip()).name
            if name:
                used = used.strip()
                apps.append(name + (f" {float(used) / 1024:.1f} GB" if used.replace(".", "").isdigit() else ""))
        if r.returncode == 0:
            parts.append("cálculo en la tarjeta: " + (", ".join(apps[:6]) + (" …" if len(apps) > 6 else "")
                                                      if apps else "nadie"))
    except Exception:  # noqa: BLE001
        pass
    try:
        import psutil
        hogs = dict(r4m.GPU_HOGS) if r4m else {}
        r4m_exe = Path(str(r4m.BIN)).name.lower() if r4m else "retouch4me arams.exe"
        lum, n_r4m, others = [], 0, set()
        for p in psutil.process_iter(["name"]):
            n = (p.info.get("name") or "").lower()
            if n == EXE.lower():
                lum.append(p)
            elif n == r4m_exe:
                n_r4m += 1
            elif n in hogs:
                others.add(hogs[n])
        for p in lum:
            try:
                p.cpu_percent(None)
            except psutil.Error:
                pass
        time.sleep(1.0)
        cpu = ram = 0.0
        for p in lum:
            try:
                cpu += p.cpu_percent(None)
                ram += p.memory_info().rss
            except psutil.Error:
                pass
        parts.append(f"Luminar: {len(lum)} proceso{'s' if len(lum) != 1 else ''}, "
                     f"{cpu / (psutil.cpu_count() or 1):.0f} % de la CPU, {ram / 1024 ** 3:.1f} GB de memoria")
        parts.append(f"motores de Retouch4me vivos: {n_r4m}")
        if others:
            parts.append("otras apps de la tarjeta abiertas: " + ", ".join(sorted(others)))
    except Exception:  # noqa: BLE001
        pass
    try:
        lines = (DATA / "mipl" / "Logs" / "log_mipl.txt").read_text(encoding="utf-8", errors="replace").splitlines()
        last = next((ln for ln in reversed(lines) if ln.startswith("<")), "")
        if last:
            parts.append("registro de Luminar: " + last[:110])
    except OSError:
        pass
    return " · ".join(parts)


def _hung() -> bool:
    """¿Las ventanas de Luminar están colgadas («No responde»: Windows lo dice tras 5 s sin atender)? (10-dic-2026:
    el de las 07:54 seguía así una hora después; esperar no servía de nada)"""
    try:
        from rawflow import winscreen as ws
        wins = ws.windows(exe=EXE)
        return bool(wins) and all(ws.user32.IsHungAppWindow(w["hwnd"]) for w in wins)
    except Exception:  # noqa: BLE001
        return False


def _wait_ui(s, log: Log) -> None:
    """Espera a que la interfaz de Luminar responda («Exportar» / «Añadir fotos»).
    9-dic-2026 («XV años»): la ventana se quedó TODA en blanco (el OCR no leía nada) y a los 90 s se cerraba y se abría
    otra vez; las 3 veces igual, en 5 min, y el evento se paró. Ahora, si está en blanco y Luminar sigue vivo, se le da
    hasta BLANK_MAX (puede estar cargando o esperando al disco) en vez de reabrirlo; y si no se arregla, el error lo
    dice tal cual y, si hay una unidad con avería, cuál."""
    from rawflow import imagen_win as iw
    t0, said, creado = time.time(), False, []

    def falta(boxes) -> bool:                         # (31-dic-2026) «No se ha encontrado el catálogo», dentro de su ventana grande
        if creado or not _lost_catalog(s, log, boxes):
            return False
        creado.append(True)                           # (una vez: si vuelve a salir, que lo diga el error)
        return True
    while True:
        try:
            s.de_paso = falta
            try:
                s.wait("Exportar", "Añadir fotos", timeout=UI_WAIT if not said else 45)
            finally:
                s.de_paso = None
            if said:
                log(f"   (Luminar ya responde, tras {int(time.time() - t0)} s en blanco)")
            return
        except iw.UIError as e:
            if "Cancelado" in str(e):
                raise
            try:
                blank = not s.ocr()
            except Exception:  # noqa: BLE001
                blank = False
            if not blank:
                raise                                 # se ve algo, pero no lo de siempre: lo de antes
            secs = int(time.time() - t0)
            hung = _hung()
            if secs >= BLANK_MAX or not iw._running(EXE) or hung:
                st = _state()
                if st:
                    log(f"   (estado al rendirme: {st})")
                if iw._running(EXE):                  # (10-dic-2026) colgado y vivo bloqueaba al siguiente intento
                    iw.force_close(EXE)
                raise iw.UIError(f"Luminar se quedó con la ventana en blanco ({secs // 60}:{secs % 60:02d})"
                                 + (", colgado («No responde»): lo cerré a la fuerza." if hung else ".")
                                 + _blank_hint())
            if not said:
                hint = _blank_hint()
                log("   (Luminar sigue con la ventana en blanco: lo dejo cargar en vez de cerrarlo)"
                    + (" ⚠" + hint if hint else ""))
                st = _state()
                if st:
                    log(f"   (estado: {st})")
                said = True


LOST_CATALOG = ("no se ha encontrado el cat", "catalog not found", "no se puede encontrar el cat")      # («catálogc», «caté…»: la lectura los parte)


def _lost_catalog(s, log: Log, boxes=None) -> bool:
    """(11-dic-2026, prueba de 5 fotos) Si se borró el último catálogo que usó Luminar, al abrirse NO sale su ventana:
    sale un aviso pequeño «No se ha encontrado el catálogo Luminar… Crear nuevo catálogo… / Selecciona un Catálogo
    Diferente…» y se quedaba ahí hasta «Luminar no llegó a abrirse» (2:30 por intento, los 3 intentos). Ahora se pulsa
    «Crear nuevo catálogo» y se guarda uno de arranque en «Catálogos Luminar RawFlow» (el del evento se crea después,
    como siempre). True = era ese aviso y se resolvió.
    (31-dic-2026, evento de prueba) También sale DENTRO de su ventana grande, y ahí no se miraba: tres intentos de 96 s y el evento, parado. Pasa
    siempre la primera vez tras llevar los catálogos a la carpeta de RawFlow. `boxes`: lo que ya se leyó (_wait_ui lo mira en cada lectura)."""
    from rawflow import core
    from rawflow import imagen_win as iw

    def arranque() -> None:
        catalog_dir().mkdir(parents=True, exist_ok=True)
        start = core.unique_folder(catalog_dir() / "RawFlow arranque")
        _save_as(s, start.parent / (start.name + ".luminarneo"))
    if boxes is not None and not _dice_que_falta(boxes):
        return False
    if _sin_su_catalogo():                                 # (26-dic-2026) sin ratón ni leer la pantalla
        log("   (Luminar no encuentra su último catálogo —se borró—: creo uno nuevo para que arranque)")
        if _espera_a(s, lambda: _save_dialog_open(s), 8.0):
            arranque()
            return True
    try:
        boxes = s.ocr() if boxes is None else boxes
    except Exception:  # noqa: BLE001
        return False
    if not _dice_que_falta(boxes):
        return False
    btn = [b for b in boxes if "crear nuevo cat" in iw.norm(b["t"]) or "create new cat" in iw.norm(b["t"])]
    if not btn:
        return False
    log("   (Luminar no encuentra su último catálogo —se borró—: creo uno nuevo para que arranque)")
    s.click_box(btn[0], after=1.5)
    arranque()
    return True


def _dice_que_falta(boxes) -> bool:
    from rawflow.imagen_win import norm
    text = " ".join(norm(b["t"]) for b in boxes)
    return any(k in text for k in LOST_CATALOG)


def _presentacion(w) -> bool:
    """¿Es la pantalla de carga de Luminar? (31-dic-2026) Por su clase, no por su tamaño: en un monitor al 150 % mide 1092 px, pasaba por la ventana
    principal (más de 900), se maximizaba ella y ya no se miraba si faltaba el catálogo."""
    from rawflow import winscreen as ws
    try:
        return "splashscreen" in ws._class_of(w["hwnd"])
    except Exception:  # noqa: BLE001
        return False


def _open(s, log: Log) -> None:
    """Luminar cerrado y abierto otra vez (estado conocido), maximizado en la pantalla principal."""
    from rawflow import imagen_win as iw
    from rawflow import winscreen as ws
    if s.main_window() or iw._running(EXE):
        iw.close_app(EXE, wait=30)
        if iw._running(EXE):                         # (10-dic-2026) colgado: no atiende la X y bloquea al nuevo
            log("   (Luminar no se cerró —estaba colgado—: lo cierro a la fuerza antes de abrirlo otra vez)")
            iw.force_close(EXE)
    exe = app_path()
    log("Luminar: abriendo…")
    subprocess.Popen([str(exe)], creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                     | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0), close_fds=True)
    t0, lost_done = time.time(), False
    while True:
        if s.should_stop():
            raise iw.UIError("Cancelado.")
        wins = ws.windows(exe=EXE)
        big = [w for w in wins if w["rect"][2] > 900 or w["min"]]
        if big and not any(w["rect"][2] < 900 and not w["min"] or _presentacion(w) for w in wins):   # ya no está la pantalla de carga
            break
        if wins and time.time() - t0 > 8 and not lost_done:
            lost_done = _lost_catalog(s, log)
        if time.time() - t0 > 150:
            st = _state()
            if st:
                log(f"   (estado al no abrirse: {st})")
            iw.force_close(EXE)                       # (10-dic-2026) que no quede uno colgado para el siguiente
            raise iw.UIError("Luminar no llegó a abrirse.")
        time.sleep(1)
    w = big[0]
    if w["min"]:                                     # a veces se abre minimizado
        import ctypes
        ctypes.windll.user32.ShowWindow(w["hwnd"], 9)
        time.sleep(1.5)
    ws.activate(w["hwnd"], maximize=True, primary=True)
    _wait_ui(s, log)                                  # la interfaz ya responde
    for _ in range(3):                                # puede haber dos seguidos
        if not _close_ads(s, log):
            break
    _check_signed_in(s)
    # (y termina de cargar el catálogo anterior) 4.65: hasta que la ventana deja de cambiar (2-6 s; antes 6 fijos)
    ws.wait_stable(s.rect or w["rect"], min_s=2.0, max_s=6.0, settle=1.2, should_stop=s.should_stop)
    _close_modal(s)                                   # (22-dic-2026) su aviso de versión nueva sale unos segundos después
    if _updating(s) and not getattr(s, "_lum_updated", False):
        _wait_update(s, log)
        s._lum_updated = True
        _open(s, log)


SIGN_IN_MSG = ("Luminar pide iniciar sesión (su panel «Introduce el correo electrónico» tapa el menú): ábrelo, entra "
               "con tu cuenta y pulsa «Seguir».")
TRIAL_MSG = ("Luminar pide revisar su licencia: dice que está «en modo de prueba» porque tu licencia ya está activada "
             "en el máximo de equipos. En Luminar pulsa «Administrar mi licencia» y libera un equipo que ya no uses "
             "(o «Continuar Prueba» para seguir hoy) y pulsa «Seguir».")


def _blocked(boxes) -> str:
    """Aviso de Luminar que tapa el menú y solo la persona puede resolver ('' si no hay ninguno)."""
    from rawflow.imagen_win import norm
    t = norm(" ".join(b["t"] for b in boxes))
    if _signed_out(boxes):
        return SIGN_IN_MSG
    # 7-dic-2026 (prueba completa, tras iniciar sesión): «Luminar está en modo de prueba · ya has activado tu licencia
    # en el número máximo de dispositivos · Administrar mi licencia / Continuar Prueba · 7 días restantes».
    if any(k in t for k in ("modo de prueba", "continuar prueba", "maximo de dispositivos", "continue trial", "maximum number of devices")):
        return TRIAL_MSG
    return ""


def _signed_out(boxes) -> bool:
    """7-dic-2026 (prueba completa): Luminar abrió con la sesión cerrada; su panel «Usa el correo que introdujiste al
    comprar Luminar · Introduce el correo electrónico · Continuar con Email» tapaba el menú y salía «No encuentro
    "Archivo"» tres veces. Iniciar sesión lo hace la persona: se avisa claro y no se gastan los reintentos."""
    from rawflow.imagen_win import norm
    t = norm(" ".join(b["t"] for b in boxes))
    return any(k in t for k in ("continuar con email", "introduce el correo", "introdujiste al comprar", "continue with email", "enter your email"))


LUM_PROMO = ("luminar ultimate", "pasate a", "actualiza a", "hazte pro", "cyber monday", "rebajas", "% off",
             "descuento", "precio especial", "solo hoy", "regalo")


def _sin_rotulo(s, boxes) -> list[dict]:
    """(22-dic-2026, visto en las capturas de la prueba real) Con una versión pendiente, Luminar deja un rótulo fijo
    «Actualización disponible» en su barra de arriba. No tapa nada, pero junto a cualquier «Cerrar» u «Omitir» de la
    pantalla parecía un aviso y se habría pulsado ese botón: aquí no cuenta."""
    from rawflow import imagen_win as iw
    boxes = [b for b in boxes if "novedades en el mercado" not in iw.norm(b["t"])]     # (el de su tienda, siempre a la vista)
    try:
        top = s.window()["rect"][1]
    except Exception:  # noqa: BLE001
        return boxes
    return [b for b in boxes if not (iw.norm(b["t"]).strip() == "actualizacion disponible" and b["y"] < top + 70)]


def _close_ads(s, log: Log, boxes=None) -> bool:
    """(11-dic-2026, revisión) Un anuncio de Skylum encima de Luminar (oferta, «Upgrade», Black Friday…) taparía el
    menú y el paso fallaría con «No encuentro…». Como en Imagen: si hay palabras de anuncio Y un botón de RECHAZAR
    («Ahora no», «Más tarde», «No, gracias»…), se pulsa ese; NUNCA el de comprar, ni una ✕ a ciegas (la de la ventana
    de Luminar está en la misma barra). Sin botón de rechazar no se toca nada. True si cerró uno."""
    from rawflow import imagen_win as iw
    try:
        boxes = _sin_rotulo(s, s.ocr() if boxes is None else boxes)
    except Exception:  # noqa: BLE001
        return False
    t = iw.norm(" ".join(b["t"] for b in boxes))
    if iw._popup_no(boxes) is not None:                # (20-dic-2026) actualización, novedades, recorrido, encuesta
        from types import SimpleNamespace
        return iw._close_popup(SimpleNamespace(log=lambda m: log("   (" + m + ")"), click_box=s.click_box), boxes,
                               "Luminar")
    if not any(k in t for k in iw.PROMO + LUM_PROMO):
        return False
    no = [b for b in boxes if any(k in iw.norm(b["t"]) for k in iw.PROMO_NO)]
    if not no:
        return False
    log(f"   (Luminar: cierro un anuncio que tapaba la pantalla, con «{no[0]['t'].strip()[:40]}»)")
    s.click_box(no[0], after=1.0)
    return True


def _news_panel(boxes) -> dict | None:
    """El título de la ventana «Novedades en 1.29.3» de Luminar («Siguiente» / «Actualizar Ahora» y una ✕), si está."""
    from rawflow import imagen_win as iw
    ts = [(iw.norm(b["t"]).strip(), b) for b in boxes or ()]
    if not any("ahora" in t and ("actual" in t or "actus" in t) for t, _ in ts):    # (el OCR lee «Actuslizar Ahora»)
        return None
    # («Novedades» solo o con su versión en la misma lectura; «Novedades en el Mercado» es un rótulo fijo de Luminar)
    return next((b for t, b in ts if re.match(r"novedades( en \d|$)", t)), None)


def _close_modal(s) -> int:
    """(22-dic-2026, prueba real) El aviso «Hay disponible una nueva versión» y «Novedades» son ventanas APARTE, sin
    título ni dueño, que dejan deshabilitada la principal. Al traer Luminar delante se quedan detrás: la pantalla se veía
    normal y ningún clic hacía nada (2 intentos de 3 min cada uno). Ver imagen_win.close_modal."""
    from rawflow import imagen_win as iw
    return iw.close_modal(s, "Luminar", _news_panel)


def _clear_notices(s, tries: int = 4) -> int:
    """(22-dic-2026, prueba real de 5 fotos) Skylum sacó la 1.29.3 y Luminar abrió con «Hay disponible una nueva versión ·
    Recordar más tarde / Instalar actualización» encima de «Novedades»: tapaban el menú, «No encuentro Archivo» 3 veces
    y evento parado, con el ratón y el teclado ocupados 6 min y medio. _close_ads ya sabía cerrar el primero, pero solo
    se miraba al ABRIR y el aviso sale unos segundos después. Ahora, cada vez que se va a usar el menú.
    «Novedades» no tiene botón de dejarlo: Esc y, si sigue, su ✕ (arriba a la derecha de ESE panel, que va centrado).
    Nunca «Instalar actualización» ni «Actualizar Ahora». Devuelve cuántos cerró."""
    n, por_esc = _close_modal(s), False
    for _ in range(tries):
        try:
            boxes = s.ocr()
        except Exception:  # noqa: BLE001
            return n
        if _close_ads(s, s.log, boxes):
            n += 1
            continue
        t = _news_panel(boxes)
        if t is None:
            break
        if not por_esc:
            s.esc()
            por_esc = True
            time.sleep(0.8)
            continue
        from rawflow import winscreen as ws
        w = s.window()
        sc = ws.dpi_scale(w["hwnd"]) if w else 1.0
        x = 2 * (s.rect[0] + s.rect[2] / 2) - (t["x"] - 24 * sc) - 14 * sc      # (borde derecho del panel, menos 14 px)
        s.log("   (Luminar: cierro «Novedades», que tapaba el menú, con su ✕)")
        s.click(x, t["y"] - 44 * sc)
        n += 1
        time.sleep(1.0)
    return n


def _check_signed_in(s) -> None:
    from rawflow import imagen_win as iw
    try:
        boxes = s.ocr()
        msg = _blocked(boxes)
    except Exception:  # noqa: BLE001
        return
    if msg == SIGN_IN_MSG and not getattr(s, "_lum_login", False):
        # (21-dic-2026, «para todos los programas») con la cuenta guardada en ⚙ › Programas › Luminar Neo, RawFlow
        # entra solo (rawflow/pasos/sesion.py: el correo, «Continuar», la contraseña); una vez por apertura
        from rawflow import sesion
        s._lum_login = True
        r = sesion.entrar(s, "luminar", "Luminar", boxes)
        if r == sesion.HECHO:
            time.sleep(3)
            try:
                msg = _blocked(s.ocr())
            except Exception:  # noqa: BLE001
                msg = ""
            if not msg:
                s.log("Luminar: sesión iniciada con tu cuenta guardada.")
                return
        if r != sesion.SIN_CUENTA:                 # (tras escribir la cuenta: sin captura, puede verse el correo)
            raise iw.UIError(sesion.aviso(r if r != sesion.HECHO else "no_entro", "Luminar", "Luminar Neo"))
        msg = sesion.aviso(r, "Luminar", "Luminar Neo", SIGN_IN_MSG)
    if msg:
        iw.diag(s, "luminar-licencia")
        raise iw.UIError(msg)


UPDATER = "Luminar_Installer.exe"


def _updating(s) -> bool:
    """4-dic-2026 (prueba real): Luminar abrió con su actualización bajándose («Descargando actualización…» y luego
    «Listo para instalar», una ventana que tapa todo y no se cierra con Esc): el menú no se abría (3 fallos). Al
    acabar de bajar se instala SOLA (Luminar_Installer.exe cierra Luminar y lo vuelve a abrir, ~1 min)."""
    try:
        return any(s.find(t, boxes=s.ocr()) for t in ("Descargando actualiz", "Listo para instalar"))
    except Exception:  # noqa: BLE001
        return False


def _wait_update(s, log: Log) -> None:
    """Espera a que Luminar se actualice solo (como mucho 15 min) en vez de pelear con su ventana."""
    from rawflow import imagen_win as iw
    log("Luminar se está actualizando solo: espero a que termine y lo abro otra vez…")
    t0, seen, quiet = time.time(), False, None
    while time.time() - t0 < 900:
        if s.should_stop():
            raise iw.UIError("Cancelado.")
        now = iw._running(UPDATER)
        seen = seen or now
        if seen and not now:
            break
        if not seen and not _updating(s):            # (la ventana se fue sin instalador: nada más que esperar…)
            quiet = quiet or time.time()
            if time.time() - quiet > 20:             # (revisión) …pero 20 s seguidos: al pulsar «Instalar» Luminar se
                return                               # cierra un momento ANTES de que salga su instalador
        else:
            quiet = None
        time.sleep(3)
    else:
        raise iw.UIError("La actualización de Luminar no terminó en 15 min: instálala a mano y reanuda.")
    log(f"   ✓ Luminar actualizado en {int(time.time() - t0)} s")
    time.sleep(5)


def _menu(s, *path: str, then: str = "") -> None:
    """Menú del logo «luminar» → Archivo → … Los submenús de Luminar se abren al PASAR el ratón: tras cada clic se
    comprueba que se ve lo siguiente (path[i+1] o `then`) y, si no, se vuelve a poner el ratón sobre ese elemento.
    Modo tranquilo (26-nov-2026): todo el recorrido cuenta como UNA acción (el teclado no se devuelve a mitad, que
    cerraría el menú) y el cursor se queda en el menú hasta el final (si volviera a su sitio tras cada clic, el
    submenú no se abriría); al acabar vuelve a donde lo tenía la persona."""
    from rawflow import imagen_win as iw
    from rawflow import winscreen as ws
    told = 0.0
    for attempt in range(MENU_USER_TRIES):
        ws.begin_action(s.should_stop)
        try:
            _menu_walk(s, path, then)
            return
        except iw.UIError as e:
            if attempt == MENU_USER_TRIES - 1 or str(e).startswith("Luminar pide") or not _user_closed_menu():
                raise
        finally:
            ws.end_action()
            if not getattr(s, "_hold", 0):    # (dentro de s.holding(): el cursor sigue en el menú hasta el final)
                ws.restore_cursor()
        # 4-dic-2026 (prueba real de 10 fotos, con la persona usando el PC): el menú de Luminar es suyo (no de
        # Windows) y se cierra en cuanto otra ventana coge el foco; un clic de la persona en otro sitio a mitad del
        # recorrido = «No encuentro "Archivo"/"Catálogo"», 3 intentos y evento parado. Eso no es un fallo de
        # Luminar: se espera a que la persona pare un momento y se repite, sin gastar los intentos del paso.
        told = _wait_user_idle(s, told)


def _wait_user_idle(s, told: float) -> float:
    """Espera a que la persona pare un momento (ratón y teclado quietos MENU_IDLE_MS), avisando como mucho cada 2 min.
    Devuelve cuándo avisó por última vez."""
    from rawflow import imagen_win as iw
    from rawflow import winscreen as ws
    if time.time() - told > 120:
        told = time.time()
        s.log("   (Luminar necesita unos segundos sin que uses ratón ni teclado para abrir su menú: en cuanto "
              "pares un momento, sigo)")
    t0 = time.time()
    while ws.user_active(MENU_IDLE_MS) and time.time() - t0 < 600:
        if s.should_stop():
            raise iw.UIError("Cancelado.")
        time.sleep(0.3)
    return told


MENU_USER_TRIES = 15        # menús cerrados porque la persona usaba el PC (modo tranquilo) antes de darlo por perdido
MENU_IDLE_MS = 2500         # quieta este rato antes de volver a abrir el menú


def _user_closed_menu() -> bool:
    """¿El menú falló porque la persona estaba usando el PC (modo tranquilo: tocó ratón o teclado en los últimos
    10 s)? Solo eso: otra causa (un aviso, Luminar colgado) sigue fallando como siempre, sin esperas largas."""
    from rawflow import winscreen as ws
    return bool(ws.QUIET[0]) and ws.user_active(10000)


def _search_open(boxes) -> bool:
    """(20-dic-2026, nº 221) ¿Está abierta la búsqueda de Luminar («Buscar en sus fotos» / «Busque por objeto…»)?
    Se reconoce aunque el OCR lea mal alguna letra («Buscar en sus fato!»)."""
    from rawflow import imagen_win as iw
    for b in boxes or ():
        t = iw.norm(b.get("t", ""))
        if "busque por objeto" in t or "buscar en sus" in t or ("arboles" in t and "montanas" in t):
            return True
    return False


def _menu_walk(s, path, then: str) -> None:
    from rawflow import imagen_win as iw

    def read(k: int):
        """Una vuelta a tamaño real y otra POR TROZOS ×3: en el monitor de 1080p (modo tranquilo) el menú de Luminar
        se veía abierto pero su letra pequeña no se leía a tamaño real (prueba de 5 fotos, 26-nov-2026)."""
        return s.ocr() if k % 2 == 0 else s.ocr_tiles(3)

    for k in range(8):                               # (con un catálogo grande, Luminar tarda en responder al abrir)
        s.front(force=True)                          # Luminar delante (otra ventana o Alt+Tab se llevan el clic)
        _clear_notices(s)                            # (22-dic-2026) un aviso encima no deja abrir el menú
        if (k and k % 2 == 0) or _search_open(s.ocr()):
            # (20-dic-2026, MEJORAS-400 nº 221, prueba de 2 fotos) el OCR leyó «Buscar en sus fato!»: la búsqueda tapaba
            # el menú y no se reconocía (8 vueltas y «No encuentro Archivo»). Ahora también por su otro renglón, que sí
            # se lee («Busque por objeto…»), y desde la PRIMERA vuelta.
            # 27-nov-2026 (prueba de 5 fotos): un Ctrl+F suelto abrió «Buscar en sus fotos» encima y el menú no se
            # abría (3 intentos perdidos). Esc cierra la búsqueda, un menú a medias o la vista de una foto.
            s.esc()
            time.sleep(0.6)
        if s.find("Archivo", exact=True, boxes=read(k), region=(0, 0.04, 0.08, 0.12)) or                 s.find("Archivo", exact=True, boxes=read(k + 1), region=(0, 0.04, 0.08, 0.12)):
            break
        s.click(s.rect[0] + 0.033 * s.rect[2], s.rect[1] + 0.033 * s.rect[3], restore=False)   # el logo
        t0, j = time.time(), 0
        while time.time() - t0 < 5 and not s.find("Archivo", exact=True, boxes=read(j),
                                                     region=(0, 0.04, 0.08, 0.12)):
            j += 1
            time.sleep(0.3)
    for i, item in enumerate(path):
        nxt = path[i + 1] if i + 1 < len(path) else then
        for _try in range(4):
            boxes = read(_try)
            hits = [b for b in s.find(item, exact=True, boxes=boxes) if b["y"] > s.rect[1] + 0.05 * s.rect[3]]
            if not hits and _try % 2 == 0:
                boxes = read(1)
                hits = [b for b in s.find(item, exact=True, boxes=boxes) if b["y"] > s.rect[1] + 0.05 * s.rect[3]]
            if not hits:
                break
            b = min(hits, key=lambda q: q["x"]) if not i else max(hits, key=lambda q: q["x"])
            s.click_box(b, after=0.9, restore=False)
            if not nxt or any(q["x"] > b["x"] + b["w"] and q["y"] > s.rect[1] + 0.05 * s.rect[3]
                              for bs in (s.ocr(), s.ocr_tiles(3)) for q in s.find(nxt, boxes=bs)):
                break                                # se abrió su submenú (lo siguiente está a su derecha, no
            #                                          el «Catálogo» de la barra de arriba)
        else:
            hits = []
        if not hits:
            _check_signed_in(s)
            iw.diag(s, f"luminar-menu-{item}")
            raise iw.UIError(f"No encuentro «{item}» en el menú de Luminar.")


def _name_typed(path: Path, boxes) -> bool:
    """¿Se lee en pantalla el principio del nombre del archivo? Sin tildes ni mayúsculas en los dos lados."""
    from rawflow import imagen_win as iw

    def canon(t: str) -> str:
        # (26-nov-2026, prueba de 5 fotos: se escribió bien pero el OCR leyó «RawFIow» —I por l— y se daba por mal
        # escrito; las letras que el OCR confunde valen igual)
        t = iw.norm(t)
        for a, b in (("l", "i"), ("1", "i"), ("|", "i"), ("0", "o"), ("–", "-"), ("—", "-")):
            t = t.replace(a, b)
        # (4-dic-2026, prueba real de 10 fotos: «Boda - 4 dic…» bien escrito, el OCR leyó «Boda- 4 dic» y se
        # reintentaba el paso entero: los espacios no cuentan)
        return "".join(t.split())
    # el principio O el final del nombre: con una ruta larga el campo enseña solo una parte
    wants = {w for w in (canon(path.stem[:12]), canon(path.stem[-12:])) if w}
    return any(w in canon(b["t"]) for b in boxes for w in wants)


def _filename_edit(hwnd):
    """El cuadro de texto de «Nombre de archivo» de un diálogo Abrir/Guardar de Windows (control 0x47C → su Edit),
    o None."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    u.GetDlgItem.argtypes = [wintypes.HWND, ctypes.c_int]
    u.GetDlgItem.restype = wintypes.HWND
    u.GetDlgCtrlID.argtypes = [wintypes.HWND]
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetParent.argtypes = [wintypes.HWND]
    u.GetParent.restype = wintypes.HWND
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(h, _l):
        buf = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(h, buf, 64)
        if buf.value == "Edit":
            par = u.GetParent(h)
            # Windows 11 (medido 10-dic-2026, árbol del diálogo): «Nombre de archivo» es un Edit con id 0x3E9 dentro
            # de un ComboBox; el de la barra de direcciones lleva 0xA205 y no vale. Diálogos antiguos: «cmb13» 0x47C
            if u.GetDlgCtrlID(h) == 0x3E9 or (par and (u.GetDlgCtrlID(par) == 0x47C or (
                    u.GetParent(par) and u.GetDlgCtrlID(u.GetParent(par)) == 0x47C))):
                found.append(h)
                return False
        return True
    u.EnumChildWindows(wintypes.HWND(hwnd), each, 0)
    return found[0] if found else None


def _filename_field_text(hwnd) -> str | None:
    """(10-dic-2026, «Boda - 9 dic 2026») Lo escrito en «Nombre de archivo», leído a Windows (WM_GETTEXT), no a la
    pantalla: la ruta estaba bien escrita, pero medio campo salía resaltado en azul y el OCR solo leía «umlnarneo»;
    el paso 6 se paró. None = no se pudo leer (entonces, el OCR como antes)."""
    import ctypes
    from ctypes import wintypes
    try:
        edit = _filename_edit(hwnd)
        if not edit:
            return None
        u = ctypes.windll.user32
        u.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.SendMessageW.restype = ctypes.c_ssize_t
        n = int(u.SendMessageW(edit, 0x000E, 0, 0))                    # WM_GETTEXTLENGTH
        buf = ctypes.create_unicode_buffer(max(1, n) + 1)
        u.SendMessageW(edit, 0x000D, len(buf), ctypes.cast(buf, ctypes.c_void_p).value)   # WM_GETTEXT
        return buf.value
    except Exception:  # noqa: BLE001
        return None


def _field_ok(want, got: str | None) -> bool:
    """¿El campo dice la ruta pedida? (mayúsculas y espacios de los lados no cuentan)"""
    return got is not None and got.strip().lower() == str(want).strip().lower()


def _save_as(s, path: Path) -> None:
    """Diálogo «Guardar como» de Windows: la ruta completa en «Nombre de archivo» y Guardar."""
    from rawflow import imagen_win as iw
    from rawflow import winscreen as ws
    # (11-dic-2026, probado: aquí NO vale escribir la ruta por mensaje como en el selector de carpetas de Imagen
    # —ws.dialog_accept—: el campo la mostraba, pero Luminar guardó con su nombre «Luminar Neo Catalog (1)»)
    # (26-dic-2026, probado con Luminar 1.29 en un escritorio oculto) …letra a letra (typed) sí vale: guarda donde se le dice, con tildes y todo
    # (1-ene-2027, recorrido real de las 04:25: Windows no atendió el primer «Guardar»; no se volvía a pedir, se miraba 30 s la ventana grande en vez del diálogo, y se
    # perdía un intento del paso) Se pide varias veces; y a la tercera, el diálogo se cierra y se abre otro
    from rawflow.pasos import luminar_directo as ld
    visto = False
    for k in range(5):
        if s.should_stop():
            raise iw.UIError("Cancelado.")
        d = next(iter(ws.file_dialogs(EXE, ("guardar", "save"))), None)
        if d is None:
            if visto:
                return                               # (lo aceptó, solo que tarde: que el catálogo esté vacío lo mira _new_catalog)
            break
        visto = True
        if ws.dialog_accept(d["hwnd"], str(path), typed=True, twice=True):
            return
        if k == 2:
            ws.dialog_cancel(d["hwnd"])
            if not (ld.menu("main_menu_file_item", "main_menu_file_catalog_item", "main_menu_file_catalog_new_item") and _espera_a(s, lambda: _save_dialog_open(s), 8.0)):
                iw.diag(s, "luminar-guardar-como")
                raise iw.UIError("Luminar no volvió a abrir «Guardar como» para el catálogo nuevo.")
        time.sleep(.5)
    t0 = time.time()
    while time.time() - t0 < 30:
        w = next((v for v in ws.windows(exe=EXE) if "guardar" in iw.norm(v["title"])), None)
        if w is None and visto:
            return
        if w:
            ws.activate(w["hwnd"], maximize=False)
            time.sleep(0.8)
            if not s.find("Nombre de archivo", boxes=s.ocr()):
                time.sleep(0.5)
                continue
            s.keys("alt+n")                          # «Nombre de archivo» (atajo de los diálogos de Windows)
            time.sleep(0.4)
            s.keys("ctrl+a")
            s.type(str(path))
            time.sleep(0.6)
            # se ve escrito: Guardar. 26-nov-2026 (revisión): las DOS partes con norm (sin tildes ni mayúsculas);
            # antes solo lo leído, y un catálogo «Boda José…» nunca «se veía escrito» y se reintentaba 30 s.
            # 10-dic-2026: primero se le pregunta a Windows qué dice el campo; la pantalla, solo si no se puede
            got = _filename_field_text(w["hwnd"])
            if _field_ok(path, got) or (got is None and (_name_typed(path, s.ocr())
                                                         or _name_typed(path, s.ocr(scale=2)))):
                s.keys("enter")
                time.sleep(1.5)
                return
            lab = s.find("Nombre de archivo")        # no entró: clic en el campo y otra vez
            if lab:
                b = lab[0]
                s.click(b["x"] + b["w"] + 8 * b["h"], b["y"] + b["h"] / 2)
                time.sleep(0.4)
        time.sleep(0.5)
    iw.diag(s, "luminar-guardar-como")
    raise iw.UIError("No pude escribir el nombre del catálogo en «Guardar como» de Luminar.")


SAVE_DIALOG_WAIT = 12        # s tras «Nuevo…» hasta ver «Guardar como»
SAVE_DIALOG_TRIES = 8        # menús repetidos porque la persona usaba el PC…
SAVE_DIALOG_OTHER = 2        # …y por otra causa (estas sí acaban en fallo)


def _save_dialog_open(s) -> bool:
    """¿Hay un «Guardar como» de Luminar abierto?"""
    from rawflow import imagen_win as iw
    from rawflow import winscreen as ws
    w = s.window()
    if w and "guardar" in iw.norm(w["title"]):
        return True
    try:
        return any("guardar" in iw.norm(o.get("title", "")) for o in ws.windows(exe=EXE))
    except Exception:  # noqa: BLE001
        return False


def _menu_directo(*ids: str) -> bool:
    """(26-dic-2026, el usuario: «ya no quiero que use mi mouse y teclado») El menú de Luminar por su accesibilidad: cada opción, por su nombre interno
    (main_menu_file_item…), sin ratón, sin teclado y sin que Luminar esté delante. Antes había que pasear el puntero por él, y un clic de la persona en
    su monitor lo cerraba. False: este Luminar no se deja (entonces, como siempre)."""
    import os

    from rawflow.sistema import uia
    if not uia.OK or os.environ.get("RAWFLOW_SIN_MANOS") == "0":
        return False
    logo = None
    try:
        logo = uia.con_id(EXE, "topbar_menu_toggle")
        if logo is None or not logo.marca(True):
            return False
        if uia.espera(lambda: uia.con_id(EXE, ids[0]), 1.5) is None:      # (31-dic-2026) cerrado con Esc se queda marcado sin estarlo: otra vez
            logo.marca(False)
            logo.marca(True)
        from rawflow.pasos import luminar_directo as ld
        c = ld.despliega(*ids)
        if c is None or not c.vivo or not c.pulsa():
            raise LookupError(ids[-1])
        return True
    except Exception:  # noqa: BLE001
        try:
            if logo is not None:
                logo.marca(False)
        except Exception:  # noqa: BLE001
            pass
        return False


def _sin_su_catalogo() -> bool:
    """(26-dic-2026) Borrado o movido el último catálogo, Luminar se abre con «No se ha encontrado el catálogo» y nada más: ni menú ni ventana. Su botón
    «Crear nuevo catálogo…» es justo lo que hace falta aquí."""
    import os

    from rawflow.sistema import uia
    if not uia.OK or os.environ.get("RAWFLOW_SIN_MANOS") == "0":
        return False
    try:
        b = uia.con_id(EXE, "message_box_yes_btn")
        return b is not None and "cat" in b.nombre.lower() and b.pulsa()
    except Exception:  # noqa: BLE001
        return False


def _espera_a(s, que, seg: float) -> bool:
    from rawflow import imagen_win as iw
    t0 = time.time()
    while time.time() - t0 < seg:
        if s.should_stop():
            raise iw.UIError("Cancelado.")
        if que():
            return True
        time.sleep(0.2)
    return False


def _open_save_dialog(s) -> None:
    """Archivo → Catálogo → Nuevo… hasta que aparezca «Guardar como». (10-dic-2026, «Boda - 9 dic 2026» con la 4.97:
    la persona veía una película en Chrome en el otro monitor; su clic cerró el menú de Luminar justo al pulsar
    «Nuevo…», el diálogo no salió, se esperaron 30 s y se gastó un intento del paso. Ahora: si no sale en 12 s y la
    persona usaba el PC, se espera a que pare y se repite el menú, sin gastar intentos.)"""
    from rawflow import imagen_win as iw
    from rawflow.pasos import luminar_directo as ld
    for _ in range(3):                                 # (1-ene-2027) una orden perdida o un menú que se cierra solo no es para pasar al ratón
        if not (_sin_su_catalogo() or ld.menu("main_menu_file_item", "main_menu_file_catalog_item", "main_menu_file_catalog_new_item")):
            break
        if _espera_a(s, lambda: _save_dialog_open(s), 8.0):
            return
    if _save_dialog_open(s):
        return
    told, other = 0.0, 0
    for _ in range(SAVE_DIALOG_TRIES):
        if s.should_stop():
            raise iw.UIError("Cancelado.")
        err = None
        try:
            with s.holding():
                _menu(s, "Archivo", "Catálogo", then="Nuevo")
                s.tap("Nuevo...", "Nuevo…", timeout=10)
        except iw.UIError as e:
            err = e
        if err is None:
            t0 = time.time()
            while time.time() - t0 < SAVE_DIALOG_WAIT:
                if _save_dialog_open(s):
                    return
                time.sleep(0.4)
        if _user_closed_menu():
            told = _wait_user_idle(s, told)
            continue
        other += 1
        if other >= SAVE_DIALOG_OTHER:
            if err is not None:
                raise err
            break
    iw.diag(s, "luminar-guardar-como")
    raise iw.UIError("Luminar no abrió «Guardar como» para el catálogo nuevo.")


def _new_catalog(s, path: Path, log: Log) -> None:
    from rawflow import imagen_win as iw
    path.parent.mkdir(parents=True, exist_ok=True)
    log(f"Luminar: catálogo nuevo «{path.stem}»…")
    # (26-nov-2026, prueba de 5 fotos: el submenú se abre al pasar el ratón; si el cursor volvía a su sitio al acabar
    # _menu, se cerraba antes de pulsar «Nuevo…». Todo el recorrido, con el último clic, va junto)
    _open_save_dialog(s)
    _save_as(s, path)
    t0 = time.time()
    while time.time() - t0 < 60:                     # el catálogo NUEVO está vacío: «Aún no hay fotos»
        if s.should_stop():
            raise iw.UIError("Cancelado.")
        boxes = s.ocr()
        if s.find("Aún no hay fotos", boxes=boxes):
            return
        err = s.find("Unable to create", boxes=boxes) or s.find("No se pudo crear", boxes=boxes)
        if err:                                      # (p. ej. «Path is too long»): Luminar sigue con el catálogo
            iw.diag(s, "luminar-catalogo")           # de antes; NO se sigue: se mezclarían eventos
            ok = s.find("Aceptar", exact=True, boxes=boxes) or s.find("OK", exact=True, boxes=boxes)
            if ok:
                s.click_box(ok[0])
            raise iw.UIError(f"Luminar no pudo crear el catálogo en «{path.parent}».")
        b = s.find("Sí", exact=True, boxes=boxes) or s.find("Reemplazar", boxes=boxes)   # ya existía: reemplazar
        if b:
            s.click_box(b[0])
        elif _close_ads(s, log, boxes):              # (22-dic-2026: el aviso de versión nueva sale cuando quiere)
            continue
        time.sleep(1)
    iw.diag(s, "luminar-catalogo")
    raise iw.UIError("Luminar no abrió el catálogo nuevo (vacío).")


def _select_all(s) -> None:
    """Todas las fotos de la carpeta seleccionadas (clic en la cuadrícula/película y Ctrl+A)."""
    s.front(force=True)
    s.click(s.rect[0] + 0.45 * s.rect[2], s.rect[1] + 0.5 * s.rect[3])
    time.sleep(0.5)
    s.keys("ctrl+a")
    time.sleep(1.0)


def _aplica(s, log: Log) -> None:
    """(31-dic-2026) Por su nombre, con un solo clic de verdad (luminar_directo); si este Luminar no se deja, como siempre."""
    from rawflow.pasos import luminar_directo as ld
    log(f"Luminar: aplicando «{PRESET}»…")
    if not ld.preajuste(s, PRESET):
        _select_all(s)
        _apply_preset(s, log)


def _apply_preset(s, log: Log, name: str | None = None) -> None:
    """Pestaña Preajustes (barra derecha) → Mis Preajustes → el preajuste (con las fotos seleccionadas)."""
    from rawflow import imagen_win as iw
    name = name or PRESET
    right = (0.8, 0.05, 1.0, 0.95)
    for k in range(6):
        boxes = _read_panel(s, right, k)
        if any(_is_item(b["t"], name) for b in boxes if s.inside(b, right)):
            break
        mis = s.find("Mis Preajustes", boxes=boxes, region=right)
        if mis:
            s.click_box(mis[0], after=0.5)
            # (20-dic-2026, nº 221, prueba de 2 fotos: «No encuentro el preajuste CINEMA» con «Mis Preajustes» a la
            # vista) con la foto aún cargando, Luminar tarda en abrir la carpeta: antes se volvía a pulsar a los 1,5 s
            # (4 veces) sin dejarle abrirla. Ahora se espera a que salga el preajuste, hasta 6 s, antes de repetir.
            if _wait_item(s, name, right, 6.0):
                break
            continue
        tab = s.find("Preajustes", exact=True, boxes=boxes, region=(0.95, 0.05, 1.0, 0.2))
        if tab:
            s.click_box(tab[0], after=1.5)
        else:
            s.keys("t")                              # atajo de la vista Preajustes
            time.sleep(1.5)
    item = []
    for k in range(3):
        item = [b for b in _read_panel(s, right, k) if _is_item(b["t"], name) and s.inside(b, right)]
        if item:
            break
    if not item:
        iw.diag(s, "luminar-preajuste")
        raise iw.UIError(f"No encuentro el preajuste «{name}» en Mis preajustes de Luminar.")
    s.click_box(item[0], after=1.0)
    from rawflow import winscreen as ws                    # 4.65: hasta que la foto deja de cambiar (1-3 s; antes 3 fijos)
    ws.wait_stable(s.rect, min_s=1.0, max_s=2.0, settle=0.8, should_stop=s.should_stop)


def _wait_item(s, name: str, region, timeout: float) -> bool:
    """(nº 221) ¿Sale el preajuste `name` en `region` antes de `timeout` s? (lee cada ~0,5 s)"""
    t0, k = time.time(), 0
    while time.time() - t0 < timeout:
        if s.should_stop():
            return False
        if any(_is_item(b["t"], name) for b in _read_panel(s, region, k) if s.inside(b, region)):
            return True
        k += 1
        time.sleep(0.5)
    return False


def _read_panel(s, region, k: int = 0) -> list[dict]:
    """(22-dic-2026, prueba real de 5 fotos: «No encuentro el preajuste CINEMA» con «Mis Preajustes» a la vista) Con una
    foto clara llenando la ventana, el OCR de la ventana ENTERA se dejaba los rótulos del panel (0 de 3 en las capturas
    del fallo); leyendo solo el panel los ve siempre (9 de 9) y tarda la tercera parte. Cada vuelta, a otro tamaño."""
    return s.ocr(scale=(1, 2, 3)[k % 3], region=region)


def _acciones(s, item: str) -> None:
    """Botón «Acciones» (arriba) → Ajustes → `item` («Copiar Ajustes», «Pegar Ajustes»…). Modo tranquilo: como
    _menu, todo es UNA acción y el cursor se queda en el menú hasta el final."""
    from rawflow import winscreen as ws
    ws.begin_action(s.should_stop)
    try:
        _acciones_walk(s, item)
    finally:
        ws.end_action()
        ws.restore_cursor()


def _acciones_walk(s, item: str) -> None:
    from rawflow import imagen_win as iw
    for _ in range(3):
        s.front(force=True)
        s.tap("Acciones", timeout=15, region=(0.75, 0, 0.9, 0.06), after=1.0)
        for _h in range(3):
            aj = [b for b in s.find("Ajustes", exact=True) if b["y"] > s.rect[1] + 0.06 * s.rect[3]]
            if not aj:
                break
            s.click_box(min(aj, key=lambda b: b["y"]), after=0.9, restore=False)   # (pasar por encima abre su submenú)
            it = s.find(item, exact=True)
            if it:
                s.click_box(it[0], after=1.2, restore=False)
                return
        s.esc()
        time.sleep(1)
    iw.diag(s, "luminar-acciones")
    raise iw.UIError(f"No encuentro Acciones → Ajustes → «{item}» en Luminar.")


def _sync_all(s, n: int, log: Log) -> None:
    """Los ajustes de la foto activa (con el preajuste) a TODAS: Copiar Ajustes → todas seleccionadas → Pegar
    Ajustes (como en el video del usuario). Espera a que termine «Pegando ajustes»."""
    from rawflow.pasos import luminar_directo as ld
    log(f"Luminar: copiando «{PRESET}» a las {n:,} fotos…")
    solo = ld.copia_y_pega(n)
    if not solo:
        _acciones(s, "Copiar Ajustes")
        _select_all(s)
        _acciones(s, "Pegar Ajustes")
    # (1-ene-2027) Ni una vez «Pegando ajustes…»: o fue un suspiro o la orden se perdió, y entonces se exportaba la boda entera sin CINEMA para notarlo al
    # final. Pegar lo mismo otra vez no cambia nada.
    for _ in range(5 if n >= 40 else 1):               # (con 40 o más tarda lo bastante para verse)
        if _pegando(s, n) or not solo or ld.ocupado():
            return
        if not ld.pega():
            if n < 40:                                 # (pocas: si no se pegó, se ve al comparar lo exportado y se repite en segundos)
                return
            _acciones(s, "Pegar Ajustes")
            break
    _pegando(s, n)


def _pegando(s, n: int) -> bool:
    """Espera a que acabe «Pegando ajustes…». ¿Se llegó a ver?"""
    from rawflow import imagen_win as iw
    vio = False
    t0 = time.time()
    time.sleep(.4)                                         # (1-ene-2027) antes 2 s: con pocas fotos ya había acabado y se tomaba por una orden perdida
    # 25-nov-2026 (revisión): salía a la PRIMERA lectura sin «pegando» (el OCR la falla a veces, o Luminar aún no la
    # dibujó): ahora hacen falta 4 lecturas seguidas sin ella (alternando tamaño), y se mira si pulsaron «Parar».
    quiet, j = 0, 0
    while time.time() - t0 < max(60, n * 1.5) and quiet < 4:     # mientras se ve «Pegando ajustes…»
        if s.should_stop():
            raise iw.UIError("Cancelado.")
        busy = any("pegando" in iw.norm(b["t"]) for b in s.ocr(scale=2 if j % 2 else 1))
        vio = vio or busy
        j += 1
        quiet = 0 if busy else quiet + 1
        time.sleep(1)
    time.sleep(2)
    return vio


def _changed(src: Path, out: Path, min_diff: float = 2.0) -> tuple[int, list[str]]:
    """¿Cada foto exportada cambió respecto a su original de Retouch4me? (diferencia media de píxeles en pequeño; sin
    el preajuste, volver a guardar el JPEG da ≈0,8-1,1; con «CINEMA AJUSTE», ≈5). (cuántas cambiaron, las que no)."""
    import cv2
    import numpy as np
    from concurrent.futures.thread import ThreadPoolExecutor

    def diff(p: Path) -> float:
        q = Path(out) / p.name
        try:
            a = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_REDUCED_COLOR_8)
            b = cv2.imdecode(np.fromfile(str(q), np.uint8), cv2.IMREAD_REDUCED_COLOR_8)
            b = cv2.resize(b, (a.shape[1], a.shape[0]))
            return float(np.abs(a.astype(np.int16) - b.astype(np.int16)).mean())
        except Exception:  # noqa: BLE001
            return 0.0
    fotos = _jpgs(src)
    with ThreadPoolExecutor(max(2, min(8, (os.cpu_count() or 4) // 2))) as ex:   # (4.26) 411 fotos: 68 s → unos 12 s
        ds = list(ex.map(diff, fotos))
    same = [p.name for p, d in zip(fotos, ds) if d < min_diff]
    return len(fotos) - len(same), same


def _settled(files: list[Path], most: float = 3.0) -> None:
    """Espera a que los archivos más nuevos dejen de crecer (dos lecturas iguales seguidas), como mucho `most` s."""
    def mtime(q):
        try:
            return q.stat().st_mtime
        except OSError:
            return 0.0

    def sizes():
        out = []
        for p in sorted(files, key=mtime)[-4:]:
            try:
                out.append(p.stat().st_size)
            except OSError:
                out.append(-1)
        return out
    t0, last = time.time(), None
    while time.time() - t0 < most:
        cur = sizes()
        if cur == last and -1 not in cur and 0 not in cur:
            return
        last = cur
        time.sleep(0.4)


def _whole(files: list[Path], log: Log, should_stop=lambda: False, most: float = 60.0) -> list[Path]:
    """(14-dic-2026, «previene errores o reintentos, verifica cada paso») Con todas ya en la carpeta, espera a que cada
    JPEG esté ENTERO (su marca de fin), como mucho `most` s: antes bastaba con que las 4 más nuevas no crecieran en 3 s,
    y una que Luminar aún escribía (100 % de calidad, a un disco lento) pasaba cortada a las fotos finales. Devuelve
    las que siguen cortadas (las mira luego el paso entero)."""
    from rawflow import core
    t0 = time.time()
    bad = [p for p in files if core.jpeg_cut(p)]
    while bad and time.time() - t0 < most and not should_stop():
        time.sleep(0.5)
        bad = [p for p in bad if core.jpeg_cut(p)]
    waited = time.time() - t0
    if waited >= 1.0:
        log(f"Luminar: esperé {waited:.0f} s a que terminara de escribir las últimas"
            + (f" ({len(bad)} siguen cortadas: {', '.join(p.name for p in bad[:5])})" if bad else ""))
    return bad


def _count(text: str, n: int) -> int:
    """Cuántas fotos dice «N seleccionadas». El OCR a veces parte el número («41 1») o se come una cifra repetida
    («411» → «41»): si lo leído es `n` con UNA cifra menos, cuenta como `n` (la exportación comprueba luego que
    salgan las `n`)."""
    import re
    digits = "".join(re.findall(r"\d", text.split("eleccionad")[0]))
    if not digits:
        return 0
    k = int(digits)
    full = str(n)
    if k < n and len(full) >= 3 and len(digits) == len(full) - 1 and any(full[:i] + full[i + 1:] == digits for i in range(len(full))):
        return n
    return k


def _menu_all(boxes: list[dict], ocr=None) -> bool:
    """(11-dic-2026, «Boda - 5 dic 2026», 1.111 fotos) El OCR de Windows no lee «1111»: la cabecera gris del menú
    Exportar, «1111 fotos seleccionadas», desaparece ENTERA de la lectura (a cualquier escala, con o sin contraste);
    sin el número lee «fotos seleccionadas» al momento. Se pasó 54 min reintentando con el menú abierto y las 1.111
    seleccionadas. Si el menú está abierto y su cabecera no salió, se lee la cabecera sola quitándole por la
    izquierda un trozo cada vez más ancho: con «seleccionadas» (plural) están todas, porque se acaba de hacer Ctrl+A
    en la carpeta (y al exportar se comprueba que salgan las n)."""
    from rawflow import imagen_win as iw
    from rawflow import winscreen as ws
    ocr = ocr or (lambda r: ws.ocr(r, scale=3))
    nb = [b for b in boxes if "nueva export" in iw.norm(b["t"])]
    if not nb:
        return False
    b = min(nb, key=lambda x: x["y"])
    h = max(8.0, b["h"])
    for off in (0, 1.5, 3, 4.5, 6):                  # la cabecera está a ~2,7 alturas de letra sobre «Nueva…»
        rect = (int(b["x"] + (off - 1) * h), int(b["y"] - 3.8 * h), int((17 - off) * h), int(2.4 * h))
        try:
            ts = [iw.norm(x["t"]) for x in ocr(rect)]
        except Exception:  # noqa: BLE001
            return False
        if any("seleccionadas" in t for t in ts):
            return True
        if any("seleccionada" in t for t in ts):    # «1 foto seleccionada»: no es «todas»
            return False
    return False


def _abre_exportar(s, n: int, log: Log, should_stop) -> None:
    """Todas elegidas y Exportar → «JPEG · 100 % de calidad», leyendo la pantalla y con el ratón (si luminar_directo no pudo)."""
    import re
    from rawflow import imagen_win as iw
    for _ in range(3):
        _select_all(s)
        s.tap("Exportar", exact=True, timeout=15, region=(0.85, 0, 0.97, 0.06), after=1.5)
        k, t1, j, seen = 0, time.time(), 0, ""
        while time.time() - t1 < max(20, n * 0.15):  # tras pegar a cientos de fotos el menú sale vacío o gris un rato
            if should_stop() or s.should_stop():
                raise iw.UIError("Cancelado.")
            boxes = s.ocr(scale=2 if j % 2 else 1)
            j += 1
            for b in boxes:
                if "seleccionad" in iw.norm(b["t"]):
                    seen = b["t"]
                    k = max(k, _count(b["t"], n))
            if not seen and _menu_all(boxes):
                k, seen = n, f"{n} fotos seleccionadas (el número no se lee)"
            if k >= n:
                break
            time.sleep(1)
        if k >= n:
            break
        menu = any("nueva export" in iw.norm(b["t"]) for b in boxes)
        log(f"Luminar: el menú Exportar muestra {k} de {n} seleccionadas («{seen}»"
            + ("" if menu else "; el menú no se abrió") + "); reintento…")
        s.esc()
        if not menu:
            _close_ads(s, log)                       # (un anuncio encima no deja abrir el menú)
        time.sleep(1)
    else:
        iw.diag(s, "luminar-exportar")
        raise iw.UIError(f"Luminar no seleccionó las {n} fotos para exportar.")
    # 25-nov-2026 (revisión): era UNA lectura a tamaño real exigiendo «100» literal; el OCR parte o se come cifras en
    # este menú («411» → «41»). Se prueba primero lo ya leído y luego ~10 s alternando tamaño. Nunca otra calidad.
    is_q = lambda b: "calidad" in iw.norm(b["t"]) and "100" in re.sub(r"\s", "", b["t"])     # noqa: E731
    q = [b for b in boxes if is_q(b)]
    t_q, j = time.time(), 0
    while not q and time.time() - t_q < 10:
        if should_stop() or s.should_stop():
            raise iw.UIError("Cancelado.")
        q = [b for b in s.ocr(scale=2 if j % 2 else 1) if is_q(b)]
        j += 1
        if not q:
            time.sleep(0.5)
    if not q:
        iw.diag(s, "luminar-exportar")
        raise iw.UIError("No encuentro «JPEG · 100 % de calidad» en Exportar de Luminar.")
    s.click_box(min(q, key=lambda b: b["y"]), after=1.5)


def paciencia(n: int, k: int, lleva: float) -> float:
    """Los segundos sin ninguna foto nueva que se le aguantan a Luminar exportando. (1-ene-2027) Con su ritmo ya visto (`lleva` s entre la primera y la última
    de `k`), 60 veces lo que tarda una, y nunca menos de 5 min: con una boda de 800 eran 40 minutos parado antes de darse cuenta."""
    de_siempre = max(180.0, 30.0 + n * 3)
    return min(de_siempre, max(300.0, 60 * lleva / (k - 1))) if k >= 5 else de_siempre


def _export(s, out: Path, n: int, log: Log, should_stop=lambda: False, progress=lambda f: None) -> int:
    """Exportar → «JPEG · 100 % de calidad» → carpeta `out`. Espera a que estén las `n` fotos enteras."""
    from rawflow import imagen_win as iw
    from rawflow.pasos import luminar_directo as ld
    out.mkdir(parents=True, exist_ok=True)
    before = {p.name for p in _jpgs(out)}
    if not ld.exporta(s, n):
        _abre_exportar(s, n, log, should_stop)
    log(f"Luminar: exportando {n:,} JPEG (100 %) a «{out.name}»…")
    iw._pick_folder(s, out)
    t0, last, last_t = time.time(), -1, time.time()
    first_t, mira_t, muerto = t0, t0, 0
    while True:                                      # hasta que estén todas y ninguna esté a medio escribir
        if should_stop():
            raise iw.UIError("Cancelado.")
        fs = [p for p in _jpgs(out) if p.name not in before or p.stat().st_mtime >= t0 - 5]
        k = len(fs)
        progress(min(1.0, k / max(1, n)))
        if k != last:
            last, last_t = k, time.time()
            if k:
                log(f"Luminar: {k:,} de {n:,} exportadas")
                if k == 1:
                    first_t = time.time()
                elif k >= 3:                         # lo que falta con el ritmo REAL de esta exportación (26-nov-2026:
                    try:                             # se quedaba la estimación de antes de empezar: 8:10 → tardó 9:26)
                        from rawflow import core, live
                        per = (time.time() - first_t) / (k - 1)
                        live.set_eta(core.STEP_LUM, per * (n - k))
                        live.set("lum", f"{k:,} de {n:,} fotos  ·  {per:.1f} s por foto  ·  CINEMA")
                    except Exception:  # noqa: BLE001
                        pass
        if k >= n:
            _settled(fs)                             # la última termina de escribirse (antes 3 s fijos)
            _whole(fs, log, should_stop)             # (14-dic-2026) y TODAS enteras, no solo quietas 3 s
            return len(_jpgs(out))
        if time.time() - mira_t > 8:                 # (1-ene-2027) si Luminar se cerró, se sabe ya: en una boda de 800 se le esperaba 40 minutos
            mira_t, muerto = time.time(), 0 if iw._running(s.exe) or s.main_window() else muerto + 1
            if muerto > 1:
                raise iw.UIError(f"Luminar se cerró mientras exportaba ({k} de {n}).")
        if time.time() - last_t > paciencia(n, k, last_t - first_t):
            iw.diag(s, "luminar-exportando")
            raise iw.UIError(f"Luminar dejó de exportar ({k} de {n}).")
        time.sleep(1.5)


def _add_folder(s, src: Path, n: int, log: Log) -> None:
    from rawflow import imagen_win as iw
    from rawflow.pasos import luminar_directo as ld
    log(f"Luminar: añadiendo las {n:,} fotos de «{src.name}»…")
    from rawflow import winscreen as ws
    picker = lambda: [w for w in ws.windows(exe=s.exe)                                 # noqa: E731
                      if any(k in w["title"].lower() for k in ("carpeta", "folder", "abrir", "examinar"))]
    for intento in range(3):
        # 25-nov-2026 (revisión): el atajo se mandaba UNA vez; si Luminar aún cambiaba de catálogo o no tenía el
        # foco se perdía, y tras 30 s se repetía TODO el paso. Ahora, si a los 8 s no hay selector de carpetas, se
        # manda otra vez, solo con Luminar delante y sin ningún selector abierto (dentro de uno, Ctrl+Mayús+N
        # crearía una «Nueva carpeta»). 26-nov-2026 (revisión): si Luminar no quedaba delante se salía del bucle SIN
        # mandar el atajo; ahora se vuelve a traer delante y se intenta otra vez.
        if picker():
            break
        if not intento and any(ld.menu("main_menu_file_item", "main_menu_file_add_folder_item") and _espera_a(s, picker, 8.0) for _ in range(3)):
            break                                    # (26-dic-2026) sin ratón ni teclado; si no, el atajo de siempre
        try:
            s.front(force=True)                      # (26-nov-2026: front da UIError si no queda delante; aquí
        except iw.UIError:                           # ya hay sus propios reintentos)
            pass
        if (ws.foreground().get("exe") or "").lower() != s.exe.lower():
            time.sleep(1.0)
            continue
        s.keys("ctrl+shift+n")                       # Archivo → Añadir carpeta con imágenes…
        t0 = time.time()
        while not picker() and time.time() - t0 < 8:
            if s.should_stop():
                raise iw.UIError("Cancelado.")
            time.sleep(0.4)
        if picker():
            break
        if not intento:
            log("   (no se abrió el selector de carpetas: vuelvo a pedirlo)")
    time.sleep(0.5)
    iw._pick_folder(s, src)
    t0 = time.time()
    while time.time() - t0 < max(120, n * 2):        # hasta que se ve la carpeta con sus fotos
        if s.should_stop():
            raise iw.UIError("Cancelado.")
        boxes = s.ocr()
        if s.find(src.name, boxes=boxes) and not s.find("Aún no hay fotos", boxes=boxes):
            time.sleep(3)
            return
        time.sleep(1)
    iw.diag(s, "luminar-importar")
    raise iw.UIError("Luminar no mostró las fotos añadidas.")
