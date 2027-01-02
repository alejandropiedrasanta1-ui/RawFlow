"""Paso 8 · JPEGmini Pro 5 (Windows y Mac): las fotos finales pesan menos, en su misma carpeta, sin crear otra.

Mac (4-dic-2026, «que Mac tenga todo lo que tiene Windows»): la misma app (Electron) con los mismos archivos en
~/Library/Application Support/JPEGmini Pro 5 (presets.json, state.json, logs/…jsonl); se le pasa la carpeta con
`open -g -a` (como soltarla en su icono, sin ponerla delante) y se cierra con «quit». Mismo registro, mismas
comprobaciones: si algo no cuadra, el paso para con su motivo y el informe para soporte lo lleva.

4-dic-2026, pedido del usuario: «después de CineSlide, un paso extra con JPEGmini Pro: se arrastran las fotos finales
de Luminar y las reemplaza con menos tamaño». Lo mismo que arrastrarlas, sin ratón: JPEGmini abre lo que recibe al
arrancar («Abrir con…»; si ya está abierto, se lo pasa a la ventana que hay) y lo optimiza con el ajuste elegido en
JPEGmini, que tiene que ser «Reemplazar originales» sin preguntar (así lo dejó el usuario el 1-dic).

Cómo se sabe lo que hace: su registro (%APPDATA%\\JPEGmini Pro 5\\logs\\jpegmini-AAAA-MM-DD.jsonl, fecha UTC) apunta
`session.started` (cuántas fotos), una línea por foto (`worker.optimize.done` / `file.outcome` si ya estaba
optimizada) y `session.finished` con el resumen (optimizadas, fallidas…). RawFlow lee solo lo nuevo.

Medido en este PC (i5-12400, 30-nov: fotos de Luminar de 13-27 MB):
  · 10 fotos: 239 MB → 63 MB (-74 %) en 9-16 s · 343 fotos (1-dic, a mano): 7,36 GB → 2,38 GB en 2:57.
  · Prioridad alta frente a normal, con otro proceso usando 7 núcleos: 11,6 s frente a 11,4 s (mediana de 3): no
    cambia nada; JPEGmini reparte su trabajo en sus propios procesos.

Las fechas: JPEGmini deja la hora de AHORA en cada foto. RawFlow les devuelve la que tenían, para que la presentación
y el álbum (hechos con esas mismas fotos) sigan «al día» y un «Reintentar» no los rehaga por nada.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from collections.abc import Callable

EXE = "JPEGmini Pro 5.exe"
MAC_NAME = "JPEGmini Pro 5"              # el proceso y la app en el Mac («JPEGmini Pro 5.app»)
MARK = ".rawflow_jpegmini_{}.json"       # junto a la carpeta (la de entrega queda limpia): {nombre: [bytes, mtime]}
START_TIMEOUT = 120.0                    # s hasta `session.started` (arrancar + licencia; el 4-dic: 3-6 s)
OTRA_TANDA = (10.0, 40.0)                # s que se espera a la del evento si la que acabó no es de tantas fotos · si en el disco no cambió lo que dice (ver _es_la_mia)
STALL_TIMEOUT = 180.0                    # s sin ninguna línea nueva mientras optimiza = trabado
FAILS = ("failed", "partial", "unsupported", "notStarted", "retryable")
LEFT_WHY = {"FILE_HARD_LINK": "son enlaces duros: JPEGmini no toca un archivo que está en dos sitios",
            "KEPT_METADATA_UNREADABLE": "JPEGmini no pudo leer sus metadatos en ese momento"}

Log = Callable[[str], None]


class JPEGminiError(RuntimeError):
    pass


def _appdata() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "JPEGmini Pro 5"
    return Path(os.environ.get("APPDATA", str(Path.home() / "AppData/Roaming"))) / "JPEGmini Pro 5"


def _mac_app() -> Path | None:
    for root in (Path("/Applications"), Path.home() / "Applications"):
        for name in (f"{MAC_NAME}.app", "JPEGmini Pro.app"):
            if (root / name).is_dir():
                return root / name
    return None


def app_path() -> Path | None:
    if sys.platform == "darwin":
        return _mac_app()
    """El .exe de JPEGmini Pro 5 (se instala por usuario en %LOCALAPPDATA%\\Programs\\jpegmini-pro-5)."""
    roots = [Path(os.environ.get("LOCALAPPDATA", "")) / "Programs",
             Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
             Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))]
    for r in roots:
        for d in ("jpegmini-pro-5", "JPEGmini Pro 5", "JPEGmini Pro"):
            p = r / d / EXE
            if p.is_file():
                return p
    return None


def available() -> tuple[bool, str]:
    """(se puede usar, por qué no). En pruebas (RAWFLOW_SIN_APPS=1) nunca se abre."""
    if sys.platform not in ("win32", "darwin"):
        return False, "solo en Windows y Mac"
    if os.environ.get("RAWFLOW_SIN_APPS") == "1":
        return False, "desactivado en pruebas"
    if app_path() is None:
        return False, "no encuentro JPEGmini Pro 5"
    return True, ""


def setup_problem() -> str:
    """'' si JPEGmini está listo para reemplazar las fotos sin preguntar; si no, qué hay que cambiar en JPEGmini."""
    d = _appdata()
    try:
        pre = json.loads((d / "presets.json").read_text(encoding="utf-8"))
        sel = next((x for x in pre.get("presets", []) if x.get("id") == pre.get("selectedId")), None)
    except (OSError, ValueError):
        return ""                                        # sin ajustes aún (recién instalado): lo dirá su registro
    if sel is None:
        return ""
    if (sel.get("to") or {}).get("kind") != "replace":
        return (f"JPEGmini tiene elegido «{sel.get('name', '?')}», que deja COPIAS en otra carpeta. Ábrelo, elige "
                "«Reemplazar originales» y pulsa Reintentar")
    sizes = sel.get("sizes") or []
    if any((s.get("rule") or {}).get("m") != "full" for s in sizes) or len(sizes) > 1:
        return "JPEGmini tiene elegido cambiar el tamaño (píxeles) de las fotos: déjalo en «Tamaño completo»"
    try:
        st = json.loads((d / "state.json").read_text(encoding="utf-8")).get("settings", {})
    except (OSError, ValueError):
        st = {}
    if st.get("askBeforeReplace"):
        return ("JPEGmini pregunta antes de reemplazar (Ajustes → «Preguntar antes de reemplazar los originales»): "
                "apágalo y pulsa Reintentar")
    return ""


def fix_setup() -> str:
    """(5.03, reporte del Mac del 10-dic-2026: «JPEGmini tiene elegido Copies») si JPEGmini está CERRADO y tiene el
    preajuste «Reemplazar originales» (a tamaño completo), lo deja elegido en vez de parar el evento. Devuelve el
    nombre del preajuste elegido ('' si no cambió nada). Guarda una copia del archivo antes (core.keep_original)."""
    d = _appdata()
    f = d / "presets.json"
    try:
        pre = json.loads(f.read_text(encoding="utf-8"))
        sel = next((x for x in pre.get("presets", []) if x.get("id") == pre.get("selectedId")), None)
    except (OSError, ValueError):
        return ""
    if sel is not None and (sel.get("to") or {}).get("kind") == "replace":
        return ""

    def ok(x):
        sizes = x.get("sizes") or []
        return ((x.get("to") or {}).get("kind") == "replace" and len(sizes) == 1
                and (sizes[0].get("rule") or {}).get("m") == "full")
    good = sorted((x for x in pre.get("presets", []) if ok(x)), key=lambda x: x.get("builtIn") != "replace")
    if not good or _running():                          # abierto, JPEGmini volvería a escribir su archivo
        return ""
    try:
        from rawflow import core
        core.keep_original(f, "jpegmini_antes_de_RawFlow.json")
        pre["selectedId"] = good[0]["id"]
        tmp = d / "presets.json.rawflow-tmp"
        tmp.write_text(json.dumps(pre, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, f)
    except OSError:
        return ""
    return str(good[0].get("name") or good[0]["id"])


def _jpgs(folder: Path) -> list[Path]:
    return sorted(p for p in folder.glob("*") if p.suffix.lower() in (".jpg", ".jpeg") and not p.name.startswith("."))


def _old_mark_path(folder: Path) -> Path:
    return folder.parent / MARK.format(folder.name)


def _mark_path(folder: Path) -> Path:
    """(4-dic-2026, pedido: el evento con SOLO 3 carpetas) la marca va dentro de «1 Original»; suelta junto a las
    carpetas se veía en Windows como un archivo más del evento. Fuera de un evento, junto a la carpeta, como antes."""
    from rawflow import core
    inner = folder.parent / core.RAW_SUBFOLDER
    return inner / MARK.format(folder.name) if inner.is_dir() else _old_mark_path(folder)


def _read_mark(folder: Path) -> dict:
    for f in (_mark_path(folder), _old_mark_path(folder)):        # (la de antes de 4.59, suelta en el evento)
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return {}


def pending(folder: Path) -> list[Path]:
    """Las fotos de `folder` que aún no pasaron por JPEGmini (o que cambiaron después: otra exportación de Luminar)."""
    mark = _read_mark(folder)
    out = []
    for p in _jpgs(folder):
        m = mark.get(p.name)
        try:
            if not m or p.stat().st_size != m[0]:
                out.append(p)
        except OSError:
            out.append(p)
    return out


def _log_files(since_utc: dt.datetime) -> list[Path]:
    d = _appdata() / "logs"
    days = {since_utc.date(), dt.datetime.now(dt.timezone.utc).date()}
    return [d / f"jpegmini-{x:%Y-%m-%d}.jsonl" for x in sorted(days)]


class _Tail:
    """Lee solo las líneas NUEVAS del registro de JPEGmini (también si cambia de día UTC a mitad)."""

    def __init__(self, t0: dt.datetime):
        self.t0 = t0
        self.pos = {}
        for f in _log_files(t0):
            try:
                self.pos[f] = f.stat().st_size
            except OSError:
                self.pos[f] = 0

    def new(self) -> list[dict]:
        out = []
        for f in _log_files(self.t0):
            start = self.pos.get(f, 0)
            try:
                with open(f, "rb") as fh:
                    fh.seek(start)
                    data = fh.read()
            except OSError:
                continue
            cut = data.rfind(b"\n") + 1                   # una línea a medio escribir se lee la próxima vez
            self.pos[f] = start + cut
            for ln in data[:cut].splitlines():
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    pass
        return out


def _running() -> bool:
    want = (MAC_NAME if sys.platform == "darwin" else EXE).lower()
    try:
        import psutil
        return any((p.info.get("name") or "").lower() == want for p in psutil.process_iter(["name"]))
    except Exception:  # noqa: BLE001
        return False


def close(wait: float = 20.0) -> None:
    """Cierra JPEGmini (como su X; si no sale, a la fuerza: ya terminó su trabajo)."""
    if sys.platform == "darwin":
        try:
            subprocess.run(["/usr/bin/osascript", "-e", f'tell application "{MAC_NAME}" to quit'], capture_output=True,
                           timeout=15)
        except Exception:  # noqa: BLE001
            pass
        t0 = time.time()
        while _running() and time.time() - t0 < wait:
            time.sleep(0.5)
        if _running():
            subprocess.run(["/usr/bin/pkill", "-x", MAC_NAME], capture_output=True)
        return
    nw = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        subprocess.run(["taskkill", "/IM", EXE], capture_output=True, timeout=15, creationflags=nw)
    except Exception:  # noqa: BLE001
        pass
    t0 = time.time()
    while _running() and time.time() - t0 < wait:
        time.sleep(0.5)
    if _running():
        try:
            subprocess.run(["taskkill", "/F", "/T", "/IM", EXE], capture_output=True, timeout=15, creationflags=nw)
        except Exception:  # noqa: BLE001
            pass


def _is_jpeg(p: Path) -> bool:
    """¿Sigue siendo un JPEG entero? (empieza en FFD8 y acaba en FFD9, como mucho con relleno detrás)."""
    try:
        with open(p, "rb") as f:
            if f.read(2) != b"\xff\xd8":
                return False
            f.seek(max(0, p.stat().st_size - 4096))
            return b"\xff\xd9" in f.read()
    except OSError:
        return False


def _header_marks(f) -> tuple[bool, int]:
    """Recorre los segmentos de la cabecera (hasta FFDA, donde empieza la imagen) leyendo solo lo necesario.
    → (¿hay un comentario FFFE con «JPEGmini»?, bytes de cabecera)."""
    f.seek(0)
    if f.read(2) != b"\xff\xd8":
        return False, 0
    pos, hit = 2, False
    while True:
        h = f.read(4)
        if len(h) < 4 or h[0] != 0xFF:
            return hit, pos
        m = h[1]
        if m == 0xFF:                                     # relleno 0xFF: se salta un byte
            f.seek(pos + 1)
            pos += 1
            continue
        if m == 0xDA:
            return hit, pos
        seg_len = int.from_bytes(h[2:4], "big")
        if seg_len < 2:
            return hit, pos
        if m == 0xFE:
            body = f.read(seg_len - 2)
            if b"JPEGmini" in body:
                hit = True
        else:
            f.seek(pos + 2 + seg_len)
        pos += 2 + seg_len


def strip_mark(p: Path) -> bool:
    """Quita la nota «Optimized by JPEGmini…» (un comentario JPEG, FFFE) de una foto, sin tocar la imagen ni su fecha.
    4-dic-2026 (prueba real): Luminar COPIA esa nota de la foto de origen a la que exporta; si la de Retouch4me ya
    había pasado por JPEGmini (evento terminado con Luminar desactivado y reanudado con él), JPEGmini daba la nueva
    por «ya optimizada» y la dejaba en 11 MB (−0 %). Devuelve si la quitó.
    (revisión) La nota se busca en TODA la cabecera (antes solo en los primeros 64 KB: con un EXIF o ICC grande se
    escapaba) y la foto solo se lee entera si la tiene; si no se puede reemplazar, no queda ningún «.sinmarca»."""
    tmp = p.with_name(p.name + ".sinmarca")
    try:
        with open(p, "rb") as f:
            hit, _ = _header_marks(f)
        if not hit:
            return False
        data = p.read_bytes()
        out, i, cut = bytearray(data[:2]), 2, False
        while i + 4 <= len(data) and data[i] == 0xFF:
            m = data[i + 1]
            if m == 0xFF:                                 # relleno
                out += data[i:i + 1]
                i += 1
                continue
            if m == 0xDA:                                 # empieza la imagen: lo demás, tal cual
                break
            seg_len = int.from_bytes(data[i + 2:i + 4], "big")
            if seg_len < 2:
                break
            seg = data[i:i + 2 + seg_len]
            if m == 0xFE and b"JPEGmini" in seg:
                cut = True
            else:
                out += seg
            i += 2 + seg_len
        if not cut:
            return False
        out += data[i:]
        st = p.stat()
        tmp.write_bytes(bytes(out))
        os.replace(tmp, p)
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
        return True
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return False


# (11-dic-2026, «Boda - 5 dic»: «JPEGmini dejó 1 de 1111 fotos sin optimizar» → reintento del paso entero, 8 min)
# JPEGmini dejó UNA tal cual con «KEPT_METADATA_UNREADABLE» y en el reintento salió bien: es pasajero. Las que deja
# así por un motivo pasajero se repiten al momento, solo ellas (las ya hechas JPEGmini las salta), sin gastar un
# reintento del paso. Los enlaces duros no: repetir no lo arregla.
LEFT_FOR_GOOD = ("FILE_HARD_LINK",)


def run(folder: Path, log: Log, progress=lambda f: None, should_stop=lambda: False,
        live_set=lambda text: None) -> dict:
    """Optimiza con JPEGmini las fotos de `folder` (ver _run_once); lo que deje por algo pasajero, otra vez."""
    try:
        return _run_once(folder, log, progress, should_stop, live_set)
    except JPEGminiError as e:
        codes = getattr(e, "codes", None)
        if not getattr(e, "left", 0) or not codes or any(k in LEFT_FOR_GOOD for k in codes) or should_stop():
            raise
        first_in = getattr(e, "bytes_in", 0)
        log(f"   (JPEGmini dejó {e.left} sin hacer ({', '.join(sorted(codes))}): las repito ahora, solo esas)")
        r = _run_once(folder, log, progress, should_stop, live_set)
        if first_in > r.get("bytes_in", 0):
            r = dict(r, bytes_in=first_in)
        return r


LOGIN_AFTER = 30.0                       # s sin empezar a partir de los que se mira si pide iniciar sesión


_FRONT: dict = {}                        # la ventana que la persona tenía delante (ver winscreen.keep_away)
MINIMIZE = False                         # minimizarlo además NO: medido alternando 3 y 3 veces con 5 fotos, minimizado
#                                          tarda 4,1-4,4 s y sin minimizar 3,1-3,2 s (Chromium frena lo minimizado)


def _window_away(away: bool) -> None:
    """(22-dic-2026, «sin que me toque el mouse o el teclado para el monitor derecho») En Windows, JPEGmini se pone
    delante al abrirse y se queda con el teclado mientras trabaja (medido con 3 fotos: 2,1 s; en un evento entero, todo
    el paso). Su avance se lee de su registro, no de su ventana: con `away`, si tiene el teclado vuelve a la ventana que
    la persona tenía delante (winscreen.keep_away; medido: 0,06-0,10 s delante en vez de todo el paso); sin `away`,
    una suya minimizada se vuelve a mostrar, sin activarla, para poder leerla. En pruebas, nada."""
    if sys.platform != "win32" or os.environ.get("RAWFLOW_SIN_APPS") == "1":
        return
    try:
        from rawflow import winscreen
        if away:
            winscreen.keep_away(("jpegmini",), _FRONT, minimize=MINIMIZE)
        else:
            winscreen.restore_quiet(("jpegmini",))
    except Exception:  # noqa: BLE001
        pass


def _login_if_asked(log: Log, should_stop=lambda: False) -> str:
    """(21-dic-2026) JPEGmini no empieza: ¿su ventana pide iniciar sesión o activar? Con la cuenta guardada en
    ⚙ › Programas › JPEGmini Pro, RawFlow la escribe (pasos/sesion.py). "" = no pide nada (o no se ve su ventana);
    "ok" = entró; si no, el texto de qué hacer."""
    try:
        from rawflow import imagen_win as iw, sesion
        s = iw.Screen(log, should_stop, EXE)
        if s.window() is None:
            return ""
        boxes = s.ocr()
        if not sesion.asks(boxes):
            return ""
        r = sesion.entrar(s, "jpegmini", "JPEGmini", boxes)
        return "ok" if r == sesion.HECHO else sesion.aviso(r, "JPEGmini", "JPEGmini Pro")
    except Exception:  # noqa: BLE001
        return ""


def _cambiadas(fotos: list[Path], antes: dict) -> int:
    """Cuántas no están ya como antes (o no están)."""
    k = 0
    for p in fotos:
        try:
            s = p.stat()
            k += (s.st_size, s.st_mtime_ns) != (antes[p.name].st_size, antes[p.name].st_mtime_ns)
        except OSError:
            k += 1
    return k


def _es_la_mia(empezo: dict, acabo: dict, fotos: list[Path], antes: dict) -> float | None:
    """¿Esa tanda de JPEGmini es la del evento? (1-ene-2027, un JPEGmini de mentira caprichoso) Con otra tanda de la persona a la vez, su «terminado» se tomaba por el del
    evento: se cerraba JPEGmini y quedaban fotos marcadas como hechas sin estarlo. Manda el disco: si dice que aligeró 30, aquí tienen que haber cambiado 30.
    → 0: es ella · None: no lo es · segundos: una cosa cuadra y la otra no; se espera ese rato a la buena y, si no llega, era esta."""
    if not empezo.get("sessionId"):
        return 0.0                                # (sin identificador no hay forma de saberlo: como siempre)
    disco = _cambiadas(fotos, antes) >= int(acabo.get("optimized", 0) or 0)
    tantas = empezo.get("count", len(fotos)) == len(fotos)
    return 0.0 if disco and tantas else OTRA_TANDA[0] if disco else OTRA_TANDA[1] if tantas else None


def _run_once(folder: Path, log: Log, progress=lambda f: None, should_stop=lambda: False,
              live_set=lambda text: None) -> dict:
    """Optimiza con JPEGmini las fotos de `folder`, en su sitio. → {"n", "optimized", "already", "bytes_in",
    "bytes_out", "seconds"}. Si algo sale mal, las fotos quedan como estaban (JPEGmini solo reemplaza la foto cuando
    la nueva está escrita y verificada)."""
    folder = Path(folder)
    exe = app_path()
    if exe is None:
        raise JPEGminiError("No encuentro JPEGmini Pro 5.")
    fotos = _jpgs(folder)
    if not fotos:
        return {"n": 0, "optimized": 0, "already": 0, "bytes_in": 0, "bytes_out": 0, "seconds": 0.0}
    why = setup_problem()
    if why:
        raise JPEGminiError(why + ".")
    before = {p.name: p.stat() for p in fotos}
    bytes_in = sum(s.st_size for s in before.values())
    n = len(fotos)
    tail = _Tail(dt.datetime.now(dt.timezone.utc))
    t0 = t_abre = time.monotonic()
    if sys.platform == "darwin":                      # como soltar la carpeta en su icono, sin ponerla delante
        subprocess.Popen(["/usr/bin/open", "-g", "-a", str(exe), str(folder)], close_fds=True)
    else:
        _FRONT.clear()
        _window_away(True)                            # (apunta la ventana que la persona tiene delante ahora)
        subprocess.Popen([str(exe), str(folder)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                         close_fds=True)
    started = finished = quizas = None             # (quizas: acabó una tanda que no sé si es la del evento)
    quizas_t = 0.0                                 # (hasta cuándo se espera a otra)
    tandas: dict = {}                              # las que tiene abiertas, por su identificador: {id: su «session.started»}
    login_tried = False                            # (21-dic-2026) su pantalla de iniciar sesión, una vez
    codes: dict[str, int] = {}                     # motivo de cada foto que no pudo («FILE_HARD_LINK»…)
    done = 0
    last = time.monotonic()
    try:
        while True:
            if should_stop():
                raise JPEGminiError("Cancelado.")
            for e in tail.new():
                last = time.monotonic()
                ev = e.get("event")
                if ev == "drop.placeRefused":
                    raise JPEGminiError("JPEGmini no acepta fotos de esa carpeta (es de sistema o de una app): pasa el evento a "
                                        "otra, como «EVENTOS» de RawFlow, el Escritorio o un disco de trabajo.")
                if ev == "session.started":
                    if started is None:
                        log(f"JPEGmini: optimizando {n:,} fotos (reemplaza las originales)…")
                    tandas[e.get("sessionId")] = started = e
                elif started and ev in ("worker.optimize.done", "file.outcome"):
                    done += 1
                    progress(min(0.99, done / max(1, n)))
                    live_set(f"{min(done, n):,} de {n:,} fotos")
                elif finished is None and ev == "session.finished" and e.get("sessionId") in tandas:
                    fin = e.get("params", {})
                    es = _es_la_mia(tandas.pop(e.get("sessionId")), fin, fotos, before)
                    if es == 0:
                        finished = fin
                    elif es is not None:
                        quizas, quizas_t = fin, time.monotonic() + es
                    elif not tandas and quizas is None:      # (era otra, de la persona: la del evento está por llegar)
                        started, done, t_abre = None, 0, time.monotonic()
                if ev == "file.failed" and e.get("code"):
                    codes[str(e["code"])] = codes.get(str(e["code"]), 0) + 1
                if started and ev == "file.outcome" and e.get("code") == "fileKept" and e.get("reason"):
                    codes[str(e["reason"])] = codes.get(str(e["reason"]), 0) + 1     # (dejada tal cual: por qué)
            now = time.monotonic()
            if finished is None and quizas is not None and not tandas and now > quizas_t:
                if quizas.get("optimized") and not _cambiadas(fotos, before):
                    raise JPEGminiError("JPEGmini terminó sin tocar las fotos del evento (¿tenías otra tanda tuya en él?).")
                finished = quizas
            if finished is not None:
                break
            if sys.platform == "win32" and started is None and not login_tried and now - t0 > LOGIN_AFTER:
                login_tried = True                 # (21-dic-2026, «para todos los programas») ¿pide iniciar sesión?
                _window_away(False)                # (estaba minimizada: que se vea, para poder leerla)
                r = _login_if_asked(log, should_stop)
                if r == "ok":
                    log("JPEGmini: entré con tu cuenta guardada; espero a que empiece…")
                    t0 = t_abre = time.monotonic()
                elif r:
                    raise JPEGminiError(r)
            if started is None and now - t_abre > START_TIMEOUT:
                raise JPEGminiError("JPEGmini no empezó en 2 min (¿pide iniciar sesión, la licencia o aceptar algo? "
                                    "Ábrelo, revísalo y pulsa Reintentar).")
            if started is not None and now - last > STALL_TIMEOUT:
                raise JPEGminiError(f"JPEGmini lleva 3 min sin avanzar ({done} de {n} fotos).")
            if started is not None or now - t0 < LOGIN_AFTER - 5:   # (si tarda en empezar, su ventana se deja ver:
                _window_away(True)                                  # puede estar pidiendo iniciar sesión)
            # mientras se abre (es cuando se pone delante, dos veces en 1 s) se mira más seguido: el teclado vuelve antes
            time.sleep(0.1 if started is None and now - t0 < LOGIN_AFTER - 5 else 0.3)
    finally:
        if finished is None:                       # cortado o parado: que JPEGmini no reemplace nada más después
            try:
                close()
            except Exception:  # noqa: BLE001
                pass
        # fechas de antes (también si se cortó: las que ya reemplazó quedan bien fechadas)
        for p in fotos:
            s = before[p.name]
            try:
                if p.stat().st_mtime != s.st_mtime:
                    os.utime(p, ns=(s.st_atime_ns, s.st_mtime_ns))
            except OSError:
                pass
    secs = time.monotonic() - t0
    bad = {k: finished.get(k, 0) for k in FAILS if finished.get(k, 0)}
    after = [p for p in _jpgs(folder) if p.name in before]     # (1-ene-2027) lo que la persona añadió mientras tanto no pasó por aquí: ni cuenta ni se da por hecho
    broken = [p.name for p in after if not _is_jpeg(p)]
    if len(after) < n:
        raise JPEGminiError(f"Después de JPEGmini faltan fotos: hay {len(after)} de {n}.")
    if broken:
        from rawflow import core
        raise JPEGminiError(core.segun(len(broken), "{n} foto[s] no [quedó|quedaron] bien después de JPEGmini ")
                            + f"({', '.join(broken[:3])}).")
    if bad:
        raise JPEGminiError("JPEGmini no pudo con " + ", ".join(f"{v} ({k})" for k, v in bad.items()) + ".")
    left = int(finished.get("leftAsIs", 0) or 0)
    if left:
        # (5-dic-2026) las dejó tal cual SIN decirlo como fallo: antes RawFlow daba el paso por bueno con 0 optimizadas.
        # Medido con fotos enlazadas (enlace duro): 0 de 20, motivo FILE_HARD_LINK. En eventos reales: nunca (0).
        why = ", ".join(f"{v} {LEFT_WHY.get(k, k)}" for k, v in sorted(codes.items(), key=lambda x: -x[1]))
        err = JPEGminiError(f"JPEGmini dejó {left} de {n} fotos sin optimizar" + (f" ({why})" if why else "") + ".")
        err.left, err.codes, err.bytes_in = left, dict(codes), bytes_in
        raise err
    bytes_out = sum(p.stat().st_size for p in after)
    mark = _read_mark(folder)
    for p in after:
        st = p.stat()
        mark[p.name] = [st.st_size, st.st_mtime]
    try:
        _mark_path(folder).write_text(json.dumps(mark, ensure_ascii=False), encoding="utf-8")
        if _mark_path(folder) != _old_mark_path(folder):
            _old_mark_path(folder).unlink(missing_ok=True)     # la suelta de antes, ya pasada dentro
    except OSError:
        pass
    return {"n": n, "optimized": int(finished.get("optimized", 0)), "already": int(finished.get("already", 0)),
            "bytes_in": bytes_in, "bytes_out": bytes_out, "seconds": secs}
