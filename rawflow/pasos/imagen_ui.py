"""Paso 3 sin clave API: maneja la app ImagenAI y Adobe Bridge como lo harías tú.

Secuencia (la del video):
  ImagenAI → Nuevo proyecto → Carpeta → Explorar → <evento>/DNGs → Elegir carpeta
  → nombre = evento · tipo Bodas → Siguiente → Siguiente (perfil) → Crear proyecto
  → esperar «Lista para reseña» → Revisar Ediciones en Adobe → Descargar todas las ediciones
  → Descargar ediciones (esto COBRA en Imagen) → Bridge (Adobe Camera Raw)
  → Bridge: seleccionar todo → Exportación personalizada → carpeta <evento>/Fotos finales,
    JPEG calidad 12 → Exportar → nombres limpios (DSC01592.jpg).

Encuentra cada botón leyendo la pantalla con el OCR de macOS (tools/rfui), no con
coordenadas fijas. Necesita la pantalla desbloqueada y los permisos de Accesibilidad y
Grabación de pantalla para RawFlow. Si algo no aparece, se detiene y dice en qué paso.
"""
from __future__ import annotations
from rawflow import RAIZ

import difflib
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path
from rawflow import live
from rawflow import core
from rawflow.core import files_settled
from collections.abc import Callable

FINAL_SUBFOLDER = "Original/Retouch4me"       # (= core.FINAL_SUBFOLDER; 4.38; sin número: 14-dic-2026)
IMAGEN_APP = "ImagenAI"
BRIDGE_ID = "com.adobe.bridge"
Log = Callable[[str], None]


class UIError(Exception):
    pass


PROG = [lambda f: None]
_CLIP = [None]                   # portapapeles del usuario antes del evento


def restore_clipboard():
    if _CLIP[0] is not None:
        try:
            subprocess.run(["pbcopy"], input=_CLIP[0], timeout=5)
        except Exception:  # noqa: BLE001
            pass
        _CLIP[0] = None          # avance del paso 3 (0..1) hacia la pantalla de RawFlow


def _prog(f: float):
    try:
        PROG[0](max(0.0, min(1.0, f)))
    except Exception:  # noqa: BLE001
        pass


def _mmss(sec: float) -> str:
    from rawflow.timing import left_str              # (11-dic-2026) «45 s», «6:42» o «1 h 05 min» (no «340:07»)
    return left_str(sec)


def _rfui() -> str:
    here = Path(getattr(sys, "_MEIPASS", RAIZ.parent))
    for p in (here / "rfui", here / "tools" / "rfui", RAIZ.parent / "tools" / "rfui"):
        if p.exists():
            return str(p)
    raise UIError("Falta la herramienta rfui dentro de RawFlow.")


class RfuiServer:
    """5-dic-2026 (4.65, mejora 10): «rfui servidor» se queda abierto y recibe las órdenes por stdin (una línea JSON
    por orden; su salida acaba en «\\x1eFIN»). Antes cada lectura de pantalla y cada clic abría un proceso nuevo de
    rfui (cargar el binario, Vision y la captura de pantalla): en un evento son cientos. Si el rfui es de antes (no
    conoce «servidor») o se cae, se vuelve SOLO a un proceso por orden, como hasta la 4.64. RAWFLOW_RFUI_SERVIDOR=0."""
    END = "\x1eFIN"
    OK = frozenset(("ocr", "shot", "click", "drag", "scroll", "type", "key", "check"))   # = SERVER_OK de rfui.swift

    def __init__(self, path: str):
        self.path = path
        self.p: subprocess.Popen | None = None
        self.q: queue.Queue[str | None] = queue.Queue()
        self.lock = threading.Lock()
        self.dead = os.environ.get("RAWFLOW_RFUI_SERVIDOR", "1") == "0"

    def _start(self) -> bool:
        if self.dead:
            return False
        if self.p is not None and self.p.poll() is None:
            return True
        try:
            self.p = subprocess.Popen([self.path, "servidor"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                                      bufsize=1)
        except OSError:
            self.dead = True
            return False
        self.q = queue.Queue()
        out, q = self.p.stdout, self.q

        def reader():
            try:
                for line in out:
                    q.put(line.rstrip("\n"))
            except (OSError, ValueError):
                pass
            q.put(None)
        threading.Thread(target=reader, daemon=True, name="rfui-servidor").start()
        return True

    def call(self, args, timeout: float = 60) -> str | None:
        """La salida de la orden, o None si el servidor no sirve (entonces: un proceso para esa orden)."""
        if not args or str(args[0]) not in self.OK:        # las demás (ask, block, cull…) siempre con su proceso
            return None
        with self.lock:
            if not self._start():
                return None
            try:
                self.p.stdin.write(json.dumps([str(a) for a in args]) + "\n")
                self.p.stdin.flush()
            except (OSError, ValueError):
                self._fail()
                return None
            lines, t_end = [], time.monotonic() + timeout
            while True:
                try:
                    ln = self.q.get(timeout=max(0.05, t_end - time.monotonic()))
                except queue.Empty:
                    self._fail(kill=True)                   # colgado: se descarta (la orden va por el camino de antes)
                    return None
                if ln is None:                             # rfui antiguo (sin «servidor») o se cayó
                    self._fail()
                    return None
                if ln == self.END:
                    return "\n".join(lines)
                lines.append(ln)

    def _fail(self, kill: bool = False) -> None:
        p, self.p = self.p, None
        if p is not None:
            try:
                if kill or p.poll() is None:
                    p.kill()
            except OSError:
                pass
        self.fails = getattr(self, "fails", 0) + 1
        if self.fails >= 2:                                # dos fallos: este rfui no sirve como servidor
            self.dead = True

    def close(self) -> None:
        with self.lock:
            p, self.p = self.p, None
        if p is not None:
            try:
                p.stdin.close()
                p.wait(timeout=2)
            except Exception:  # noqa: BLE001
                try:
                    p.kill()
                except OSError:
                    pass


_SERVERS: dict = {}


def rfui_server(path: str) -> RfuiServer:
    s = _SERVERS.get(path)
    if s is None:
        s = _SERVERS[path] = RfuiServer(path)
    return s


BULLETS = "•·◉○●◦▪▫◆◇-–—>»"            # marcas de opción / viñetas que el OCR pone delante de un rótulo


def norm(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


_ACT = core.carpeta.datos() / "acciones.log"
_T0 = [time.monotonic()]


def act(msg: str):
    """Registro fino de cada acción con su hora (para encontrar esperas que sobran)."""
    try:
        now = time.monotonic()
        with open(_ACT, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%H:%M:%S')} +{now - _T0[0]:6.2f}s  {msg}\n")
        _T0[0] = now
    except OSError:
        pass


def _orden(script: str, timeout: float = 20) -> str:
    """Una orden a macOS y lo que contesta; «» si no contesta a tiempo. (1-ene-2027) Con la app colgada no volvía en minutos, o daba un error que tiraba el paso:
    lo que hacía falta se ve después en la pantalla."""
    try:
        return subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


class Screen:
    def __init__(self, log: Log, should_stop=lambda: False):
        self._last = ("", [])
        self.rf = _rfui()
        self.log, self.should_stop = log, should_stop
        self.front = None            # (proceso, orden AppleScript para traerlo) de la app que se está manejando
        self._fcheck = 0.0

    # ---- bajo nivel
    def run(self, *a):
        if rfui_server(self.rf).call(a) is not None:     # (4.65) por el rfui que ya está abierto
            return
        subprocess.run([self.rf, *map(str, a)], check=False)

    def keep_front(self):
        """Si otra app se puso delante (Bridge al conectar una memoria, un aviso de fallo…), vuelve a traer
        la app que se está manejando: RawFlow solo ve y toca la que está en primer plano."""
        if not self.front or time.time() - self._fcheck < 1.5:
            return
        self._fcheck = time.time()
        proc, target = self.front
        r = _orden('tell application "System Events" to get name of first process whose frontmost is true', 10)
        if r and r != proc and r not in ("Open and Save Panel Service", "SecurityAgent"):
            dismiss_crash_dialogs()
            _orden(f"tell {target} to activate", 15)
            time.sleep(0.8)

    def ocr(self) -> list[dict]:
        try:
            self.keep_front()
        except Exception:  # noqa: BLE001
            pass
        out = rfui_server(self.rf).call(["ocr"])          # (4.65) por el rfui que ya está abierto
        if out is None:
            out = subprocess.run([self.rf, "ocr"], capture_output=True, text=True, timeout=60).stdout
        try:
            boxes = json.loads(out or "[]")
        except ValueError:
            return []
        from rawflow import overlays                      # ignorar el panel flotante y el aviso de la memoria de RawFlow
        for r in (overlays.OVERLAY_RECT, overlays.TOAST_RECT):
            if r:
                boxes = [b for b in boxes if not (r[0] <= b["x"] + b["w"] / 2 <= r[0] + r[2]
                                                  and r[1] <= b["y"] + b["h"] / 2 <= r[1] + r[3])]
        return boxes

    def click(self, x, y, n=1):
        self.run("click", round(x), round(y), n)

    def type(self, text: str):
        self.run("type", text)

    def keys(self, key: str, mods: str = ""):
        """Atajos con modificadores por System Events (las apps Electron no aceptan los de CGEvent)."""
        using = f" using {{{', '.join(m + ' down' for m in mods.split(','))}}}" if mods else ""
        k = f'key code {key}' if key.isdigit() else f'keystroke "{key}"'
        _orden(f'tell application "System Events" to {k}{using}')

    def activate(self, app: str = "", bundle: str = "", process: str = ""):
        target = f'application id "{bundle}"' if bundle else f'application "{app}"'
        self.front = (process or app, target)
        _orden(f"tell {target} to activate")
        time.sleep(1.0)
        self.fill(process or app)

    def fill(self, process: str):
        """Pone la ventana de la app ocupando toda la pantalla (debajo de la barra de menús),
        para que los botones estén siempre en el mismo sitio, la hayas movido o no."""
        if not process:
            return
        x, y, w, h = pantalla()
        _orden(f'tell application "System Events" to tell process "{process}"\n'
               f'  if (count of windows) > 0 then\n'
               f'    set position of window 1 to {{{x}, {y}}}\n'
               f'    set size of window 1 to {{{w}, {h}}}\n'
               f'  end if\nend tell', 15)
        time.sleep(0.6)

    # ---- por texto
    def find(self, text: str, exact=False, region=None, boxes=None) -> list[dict]:
        t = norm(text)
        res = []
        for b in boxes if boxes is not None else self.ocr():
            n = norm(b["t"])
            # una opción marcada se lee con su viñeta («• Carpeta»): para comparar exacto se quita
            if (n == t or n.strip().lstrip(BULLETS).strip() == t) if exact else (t in n):
                if region and not (region[0] <= b["x"] <= region[2] and region[1] <= b["y"] <= region[3]):
                    continue
                res.append(b)
        return res

    def wait(self, *texts: str, timeout=30, exact=False, region=None) -> dict:
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.should_stop():
                raise UIError("Cancelado.")
            boxes = self.ocr()
            for txt in texts:
                f = self.find(txt, exact, region, boxes)
                if f:
                    self._last = (txt, f)
                    act(f"apareció «{txt}» ({time.time() - t0:.1f}s)")
                    return f[0]
            time.sleep(0.15)                        # cada lectura ya tarda ~0,3 s: reaccionar enseguida
        raise UIError(f"No apareció «{' / '.join(texts)}» en pantalla.")

    def tap(self, *texts: str, timeout=30, exact=False, region=None, pick=0, after=0.8) -> dict:
        b = self.wait(*texts, timeout=timeout, exact=exact, region=region)
        boxes = self._last[1]                       # las cajas de esa misma lectura (sin releer)
        boxes = sorted(boxes or [b], key=lambda x: (x["y"], x["x"]))   # pick=-1 → el de más abajo
        b = boxes[pick]
        self.click(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)
        act(f"clic «{b['t']}»  (+{after}s de espera)")
        time.sleep(after)
        return b

    def goto_folder(self, path: Path) -> bool:
        """En un selector de carpetas de macOS: Cmd+Mayús+G, escribe la ruta, Intro.
        (1-ene-2027) Antes del Intro se mira que la ruta esté escrita. Si ⌘⇧G se perdía, el selector se quedaba en la última carpeta que usó, que es la del evento
        anterior: Imagen subía (y cobraba) aquellos DNG, y Bridge dejaba los JPEG en otra boda. → si se llegó a leer (en el Mac de GitHub se leyó siempre)."""
        leida = False
        for k in range(3):
            self.keys("g", "command,shift")
            time.sleep(0.9 + k)
            self.keys("a", "command")
            self.type(str(path).rstrip("/") + "/")      # «/» final: entra en la carpeta (no solo la selecciona)
            time.sleep(0.8)                             # (pegar con ⌘V falla en el diálogo de Bridge: se escribe)
            leida = ruta_escrita(self.ocr(), path)
            if leida:
                break
            act(f"no leo la ruta de «{Path(path).name}» en el selector ({k + 1})")
        self.keys("36")
        time.sleep(1.0)
        act(f"carpeta {path.name}")
        return leida


def ruta_escrita(boxes, path) -> bool:
    """¿Se lee esa ruta, escrita, en la pantalla? Basta su final con una barra al lado: el nombre suelto de la carpeta también sale en otros sitios, y en un
    campo estrecho solo cabe el final."""
    nn = "".join(norm(Path(path).name).split())
    return any(nn + "/" in t or "/" + nn in t for t in ("".join(norm(b["t"]).split()) for b in boxes))


def pantalla() -> tuple[int, int, int, int]:
    """(x, y, ancho, alto) de lo que se puede usar de la pantalla PRINCIPAL: sin la barra de menús ni el Dock. (1-ene-2027) Se preguntaba al Finder por su
    escritorio, que con dos monitores da los dos juntos: la ventana se estiraba por encima del segundo y sus botones de la derecha quedaban donde RawFlow no mira
    (solo lee la principal). Y el Dock, si no se esconde, tapaba los de abajo."""
    try:
        from PySide6.QtGui import QGuiApplication
        sc = QGuiApplication.primaryScreen() if QGuiApplication.instance() is not None else None
        if sc is not None:
            g = sc.availableGeometry()
            if g.width() > 600 and g.height() > 400:
                return g.x(), g.y(), g.width(), g.height()
    except Exception:  # noqa: BLE001
        pass
    try:                                              # (sin la ventana de RawFlow: las pruebas)
        w, h = [int(v) for v in _orden('tell application "Finder" to get bounds of window of desktop', 10).replace(" ", "").split(",")][2:4]
        return 0, 29, w, h - 29
    except Exception:  # noqa: BLE001
        return 0, 29, 1280, 803


def _win(process: str = "ImagenAI"):
    out = _orden(f'tell application "System Events" to tell process "{process}" to get {{position, size}} of window 1')
    n = [int(v) for v in out.replace(" ", "").split(",") if v.strip().lstrip("-").isdigit()]
    return n if len(n) == 4 else [0, 29, 1280, 803]


def check_permissions() -> str:
    """'' si hay permisos; si no, el texto de lo que falta (se comprueba en la propia RawFlow,
    que es la app que aparece en Ajustes; su herramienta interna hereda sus permisos)."""
    from rawflow.permissions import _ax_trusted, _screen_ok
    miss = []
    if not _ax_trusted(False):
        miss.append("Accesibilidad")
    if not _screen_ok(False):
        miss.append("Grabación de pantalla")
    return ", ".join(miss)


# --------------------------------------------------------------------------
def _key(t: str) -> str:
    return "".join(c for c in norm(t) if c.isalnum() or c == "#")


def dismiss_crash_dialogs():
    """Cierra las ventanas «X se cerró inesperadamente» de macOS: se ponen delante y tapan la app que se maneja."""
    for n in ("Problem Reporter", "ReportCrash"):
        subprocess.run(["pkill", "-x", n], capture_output=True)


def imagen_edit(s: Screen, dng_dir: Path, project: str, photo_type: str = "Bodas",
                charge_ok: bool = True, wait_minutes: int = 90) -> bool:
    """Edita en Imagen y descarga (ver imagen_mac: la misma lógica que en Windows). True si hizo todo; False si retomó un proyecto ya creado."""
    from rawflow.pasos import imagen_mac
    return imagen_mac.edita(s.log, s.should_stop, dng_dir, project, photo_type, charge_ok, wait_minutes)


def start_project(event_dir: Path, dng_subfolder: str, log: Log, should_stop=lambda: False, project: str = "",
                  photo_type: str = "Bodas") -> str:
    """Por tandas, mientras DxO sigue: crea el proyecto en Imagen con esa carpeta y lo deja SUBIENDO (no espera
    la edición). Si ya estaba creado (marca), no hace nada. Devuelve el nombre del proyecto."""
    dng_dir = event_dir / dng_subfolder
    pfile = dng_dir / ".rawflow_imagen_proyecto"
    if pfile.exists():
        return pfile.read_text(encoding="utf-8").strip()
    miss = check_permissions()
    if miss:
        raise UIError(f"RawFlow necesita permiso de {miss} (botón «Permisos»).")
    from rawflow.pasos import imagen_mac
    return imagen_mac.empieza(log, should_stop, dng_dir, project or event_dir.name, photo_type)


def edit_only(event_dir: Path, dng_subfolder: str, log: Log, should_stop=lambda: False, project: str = "",
              photo_type: str = "Bodas", progress=lambda f: None) -> None:
    """Imagen de una carpeta (crea o retoma su proyecto, espera la edición y descarga) SIN Bridge. Deja la marca
    «.rawflow_imagen_ok» para no volver a pedir (ni cobrar) esas ediciones."""
    PROG[0] = progress
    dng_dir = event_dir / dng_subfolder
    mark = dng_dir / ".rawflow_imagen_ok"
    dngs = list(dng_dir.glob("*.dng"))
    if mark.exists():
        if dngs and not core.without_imagen(dngs):    # la marca sola no basta: cada DNG lleva sus ediciones
            return
        mark.unlink(missing_ok=True)
        log("Imagen: la marca decía «hecho» pero faltan ediciones en los DNG: se vuelven a pedir.")
    miss = check_permissions()
    if miss:
        raise UIError(f"RawFlow necesita permiso de {miss} (botón «Permisos»).")
    if not dngs:
        raise UIError(f"No hay DNG en «{dng_dir}».")
    from rawflow.timing import record
    s = Screen(log, should_stop)
    dismiss_crash_dialogs()
    t0 = time.monotonic()
    if imagen_edit(s, dng_dir, project or event_dir.name, photo_type):
        record("imagen", len(dngs), sum(p.stat().st_size for p in dngs), time.monotonic() - t0)
    falta = core.without_imagen(dngs)
    if falta:                                          # nunca «hecho» sin las ediciones en TODOS los DNG
        raise UIError(f"Imagen no puso sus ediciones en {len(falta)} de {len(dngs)} DNG ({falta[0].name}…).")
    mark.write_text(time.strftime("%Y-%m-%d %H:%M"), encoding="utf-8")


def prelaunch_bridge():
    """Abre Bridge en segundo plano (sin ponerlo delante) para que esté listo cuando toque exportar: en frío
    tarda ~25 s en mostrar la carpeta; ya abierto, 2-3 s. La ventana de Arams solo si el paso 4 la necesita."""
    try:
        if subprocess.run(["pgrep", "-x", Path(_bridge_app()).stem], capture_output=True).returncode != 0:
            subprocess.Popen(["open", "-g", "-a", _bridge_app()], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        from rawflow.retouch_engine import usable
        if not usable()[0] and Path("/Applications/Retouch4me Arams.app").exists():
            subprocess.Popen(["open", "-g", "-a", "/Applications/Retouch4me Arams.app"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        pass


READY = ("resena", "revisar", "revision", "review", "listo", "lista")
BUSY = ("subiendo", "edicion", "editando", "procesando", "cargando", "en cola", "preparando")


def lista_para_bajar(st: str) -> bool:
    """¿Dice la fila del proyecto que ya se puede descargar? (31-dic-2026) En el Mac solo valía «reseña» o «Revisar Ediciones» a la letra: Imagen dice ahora
    «Lista para revisión» y «Revisa ediciones», y allí no habría acabado nunca. El botón se aparta: su «ediciones» no es que siga editando, y que esté no es
    que haya acabado (desde ese día está siempre, con la subida al 0 % también). Solo vale el estado."""
    resto = _BOTON.sub(" ", norm(st))
    return any(k in resto for k in READY) and not any(k in resto for k in BUSY)


_BOTON = re.compile(r"\brevisar?\s+(?:ediciones|en\s+\w+)")
SIN_ESTADO = 40              # lecturas seguidas (unos 2 min) con el botón a la vista y el estado sin leer: se sigue, y la descarga ya mira foto a foto


# Cómo apunta Imagen en su registro que una descarga de ediciones acabó: hasta el 31-dic-2026 («path», «total») y desde ese día («folderPath», «images»).
# Sin el nombre nuevo, RawFlow no se enteraba y esperaba el tope con las ediciones ya puestas (5 min con 2 fotos; con 800, 27).
FIN_DESCARGA = ("edit_download_directory_xmp_finished", "unified_xmp_download_finished")


def fin_de_descarga(line: str) -> tuple[str, str, int, int, str] | None:
    """(carpeta, estado, correctas, total, código de error) de una línea del registro de Imagen que diga que acabó una descarga, o None."""
    if not any(k in line for k in FIN_DESCARGA):
        return None
    m = re.search(r'"(?:path|folderPath)":"((?:[^"\\]|\\.)*)"', line)
    try:
        path = json.loads('"' + m.group(1) + '"') if m else ""
    except ValueError:
        path = m.group(1) if m else ""
    st, code = (re.search(rf'"{k}":"(\w+)"', line) for k in ("status", "errorCode"))
    okn, tot = re.search(r'"totalSuccess":(\d+)', line), re.search(r'"(?:total|images)":(\d+)', line)
    return path, st.group(1) if st else "", int(okn.group(1)) if okn else 0, int(tot.group(1)) if tot else 0, code.group(1) if code else ""


def otra_carpeta(registro: str, dng_dir: Path) -> str:
    """La carpeta que Imagen acaba de recibir, si NO es la de este evento; «» si lo es o si no lo dice. (1-ene-2027) Su registro la apunta exacta al elegirla,
    antes de subir nada («files.isDirectory», en todas sus versiones): si el selector se quedó en otra, subía las fotos de otro evento."""
    vistas = re.findall(r'"id":"files\.isDirectory","args":\["((?:[^"\\]|\\.)*)"', registro)
    if not vistas:
        return ""
    try:
        ruta = json.loads(f'"{vistas[-1]}"')
        clave = [unicodedata.normalize("NFC", os.path.normcase(os.path.realpath(t))).rstrip("\\/").casefold() for t in (ruta, str(dng_dir))]
        return "" if clave[0] == clave[1] or os.path.samefile(ruta, dng_dir) else ruta
    except ValueError:
        return ""
    except OSError:                                    # (alguna de las dos no existe: son distintas, salvo que no se pueda mirar la del evento)
        return ruta if Path(dng_dir).is_dir() else ""


def ruta_ajena(boxes, dng_dir: Path) -> str:
    """La ruta del diálogo «Descargar ediciones», si se lee ENTERA y no lleva el nombre de este evento; «» si lo lleva o no se puede saber.
    (1-ene-2027) Es el último candado antes de pagar. En Windows no servía: le bastaba leer «DNGs», que está en todas. En el Mac pedía el nombre en un solo trozo, y
    Windows enseñó que la ruta sale a trozos («nov 2026\\2 DNGS»): se habría parado con el evento bien."""
    solo = lambda t: "".join(c for c in norm(t) if c.isalnum())                      # noqa: E731
    ev = solo(core.event_of_dngs(dng_dir).name)
    for b in boxes:
        if len(ev) < 5 or not re.match(r"\s*(?:/\s?\w|[A-Za-z]\s?[:;]\s?[\\/])", b["t"]):
            continue
        t = ""
        for q in sorted((q for q in boxes if q["x"] >= b["x"] and abs(q["y"] - b["y"]) <= max(6, 0.6 * b["h"])), key=lambda q: q["x"]):
            if "explorar" in norm(q["t"]) or "browse" in norm(q["t"]):
                break
            t += q["t"]
        k = solo(t)
        if "dng" not in k or "…" in t or ".." in t:
            continue                                   # cortada: no se sabe
        if sum(m.size for m in difflib.SequenceMatcher(None, ev, k, autojunk=False).get_matching_blocks() if m.size > 2) < 0.7 * len(ev):
            return t
    return ""


def opcion_adobe(boxes, boton: dict | None = None) -> dict | None:
    """(31-dic-2026, evento de prueba: el paso 4 agotó sus 4 intentos) Desde hoy el botón «Revisa ediciones» de Imagen no abre la descarga: despliega un
    menú con «Revisa en Adobe» (la descarga de siempre) y, justo debajo, «Revisa en Imagen» (su editor). → la caja de «Revisa en Adobe», o None si ese
    menú no está. Se reconoce por ir los dos juntos: otro proyecto de la lista puede tener un BOTÓN que diga «Revisa en Adobe», y ese no se toca."""
    for a in boxes:
        if "adob" not in norm(a["t"]) or (boton is not None and abs(a["y"] - boton["y"]) > 12 * a["h"]):
            continue
        for c in boxes:
            n = norm(c["t"])
            if (0.9 * a["h"] < c["y"] - a["y"] < 4 * a["h"] and abs(c["x"] - a["x"]) < 5 * a["h"] and "adob" not in n and "edicion" not in n
                    and ("revis" in n or "review" in n)):
                return a
    return None


def dxo_modules_dialog(log: Log, should_stop=lambda: False) -> str | None:
    """PureRAW (en modo lote) se queda parado con el aviso «Módulos ópticos DxO» cuando llega un equipo nuevo (cámara
    + objetivo) cuyo módulo aún no tiene: sin respuesta NO procesa nada (medido: Nikon Z6 II + Nikkor Z 28-75,
    0 de 480 en 3 intentos). Si el aviso está en pantalla se acepta lo que propone PureRAW: descargar y guardar ese
    módulo (= las mismas correcciones ópticas que si pulsaras «Guardar» tú). Devuelve el equipo, o None si no hay aviso."""
    if check_permissions():
        return None
    s = Screen(log, should_stop)

    def find_dialog():
        boxes = s.ocr()
        title = [b for b in boxes if "modulos opticos" in norm(b["t"]) or "optics modules" in norm(b["t"])]
        if not title:
            return boxes, None, []
        btn = [b for b in boxes if norm(b["t"]).strip() in ("guardar", "save") and b["y"] > title[0]["y"]]
        return boxes, title[0], btn
    # PureRAW va en segundo plano y otras ventanas (p. ej. Imagen, que se abre por adelantado mientras DxO trabaja)
    # tapan su aviso: primero se trae delante y DESPUÉS se mira la pantalla
    subprocess.run(["osascript", "-e", 'tell application "System Events" to set frontmost of '
                    '(every process whose name is "PureRAWv6") to true'], capture_output=True, timeout=10)
    time.sleep(0.6)
    boxes, title, btn = find_dialog()
    if title is None or not btn:
        return None
    b = max(btn, key=lambda x: x["y"])
    gear = [x["t"].strip(" •·") for x in boxes if "+" in x["t"] and title["y"] < x["y"] < b["y"]]
    s.click(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)
    act(f"DxO: módulo óptico «{gear[0] if gear else '?'}» → Guardar")
    return gear[0] if gear else "un equipo nuevo"


def _bridge_app() -> str:
    apps = sorted(Path("/Applications").glob("Adobe Bridge*/Adobe Bridge*.app"))
    if not apps:
        raise UIError("No encuentro Adobe Bridge en Aplicaciones.")
    return str(apps[-1])


def _bridge_prompts(s: Screen):
    """Avisos de Bridge que bloquean (p. ej. «¿Desea abrir automáticamente el cuadro de diálogo de importación?»
    al conectar una memoria): «No volver a mostrar» + «No»."""
    for _ in range(3):
        boxes = s.ocr()
        q = s.find("abrir automaticamente el cuadro", boxes=boxes) or s.find("cuadro de dialogo importar", boxes=boxes)
        if not q:
            return
        s.log("Bridge: cerrando el aviso de importación…")
        nv = s.find("No volver a mostrar", boxes=boxes)
        if nv:
            s.click(nv[0]["x"] + 8, nv[0]["y"] + nv[0]["h"] / 2)
            time.sleep(0.4)
        no = [b for b in boxes if norm(b["t"]) == "no" and b["y"] > q[0]["y"]]
        if no:
            b = no[0]
            s.click(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)
        else:
            s.keys("53")
        time.sleep(1.2)


def archive_project(s: Screen, project: str) -> bool:
    """Archiva en Imagen el proyecto del evento para que la lista quede limpia (ver imagen_mac.archiva)."""
    from rawflow.pasos import imagen_mac
    return imagen_mac.archiva(s.log, s.should_stop, project)


BRIDGE_PROG = [lambda f: None]


def clean_exports(out_dir: Path) -> int:
    """«DSC0001-DxO_DeepPRIME XD3.jpg» → «DSC0001.jpg». Si ya había una de un intento anterior, la nueva
    la sustituye (nunca quedan fotos repetidas). Devuelve cuántas fotos hay."""
    for p in sorted(out_dir.glob("*.jpg")):
        if "-DxO" in p.stem:
            os.replace(p, out_dir / (p.stem.split("-DxO")[0] + ".jpg"))
    return len([p for p in out_dir.glob("*.jpg") if "-DxO" not in p.stem])


def _diag(s: Screen, label: str, boxes=None):
    """Guarda lo que ve RawFlow cuando algo no aparece (captura sin la pantalla de RawFlow + app delante + textos
    leídos) en Application Support/RawFlow/diagnostico (las 12 últimas), para entender el fallo sin repetirlo."""
    try:
        from rawflow import core
        d = core.diag_dir()          # (20-dic-2026) la misma; en pruebas, la temporal: nunca borra diagnósticos reales
        d.mkdir(parents=True, exist_ok=True)
        for old in sorted(d.glob("*"))[:-22]:
            old.unlink()
        stem = d / f"{time.strftime('%Y%m%d-%H%M%S')}-{label}"
        s.run("shot", str(stem) + ".png")
        front = subprocess.run(["osascript", "-e", 'tell application "System Events" to get name of first process '
                                'whose frontmost is true'], capture_output=True, text=True, timeout=10).stdout.strip()
        txt = [f"{round(b['x'])},{round(b['y'])} {b['t']}" for b in (boxes or [])][:80]
        Path(str(stem) + ".txt").write_text(f"delante: {front}\n" + "\n".join(txt), encoding="utf-8")
        act(f"diagnóstico {stem.name} (delante: {front})")
    except Exception:  # noqa: BLE001
        pass


def quality_is_12(boxes: list[dict], label: dict) -> bool:
    """¿La casilla numérica de «Calidad de imagen» ya dice 12? (está a la izquierda del rótulo Baja/…/Máxima,
    en la misma fila). «Máxima» sola no basta: también es 10 u 11."""
    if norm(label["t"]) != "maxima":
        return False
    cy = label["y"] + label["h"] / 2
    return any(b["t"].strip() == "12" and abs(b["y"] + b["h"] / 2 - cy) < 12 and label["x"] - 140 < b["x"] < label["x"]
               for b in boxes)


def _centro(b: dict) -> tuple[float, float]:
    return b["x"] + b["w"] / 2, b["y"] + b["h"] / 2


def bridge_explorar(boxes) -> dict | None:
    """El «Explorar…» de «Carpeta específica» en el diálogo de exportar de Bridge: el que está más cerca de ese rótulo, no más arriba. (1-ene-2027) Se buscaba entre
    los puntos (300, 350) y (700, 500), que es donde cae en una pantalla de 1280 × 832: el diálogo va centrado, y en cualquier otra está en otro sitio."""
    ancla = [b for b in boxes if "carpeta especifica" in norm(b["t"])] or [b for b in boxes if norm(b["t"]).strip(" :") == "guardar en"]
    cand = [b for b in boxes if norm(b["t"]).strip(" .…").startswith("explorar")]
    if not ancla:
        return None
    ax, ay = _centro(ancla[0])
    cand = [b for b in cand if -20 < _centro(b)[1] - ay < 160 and abs(_centro(b)[0] - ax) < 480]
    return min(cand, key=lambda b: (_centro(b)[0] - ax) ** 2 + (_centro(b)[1] - ay) ** 2) if cand else None


def bridge_exportar(boxes) -> dict | None:
    """El botón azul «Exportar» de ese diálogo: el que está justo encima de «Cancelar»; si «Cancelar» no se lee, el de más arriba a la derecha de «Opciones de
    guardado». El título del diálogo, el panel de Bridge y su menú también dicen «Exportar»: esos no."""
    exp = [b for b in boxes if norm(b["t"]).strip() == "exportar"]
    for c in (b for b in boxes if norm(b["t"]).strip() == "cancelar"):
        cx, cy = _centro(c)
        cerca = [b for b in exp if 10 < cy - _centro(b)[1] < 80 and abs(_centro(b)[0] - cx) < 50]
        if cerca:
            return max(cerca, key=lambda b: b["y"])
        if any("opciones de guardado" in norm(b["t"]) and abs(_centro(b)[1] - cy) < 420 for b in boxes):
            return {"t": "Exportar", "x": c["x"], "y": c["y"] - 3.4 * c["h"], "w": c["w"], "h": c["h"]}      # no se lee: su sitio es ese
    og = next((b for b in boxes if "opciones de guardado" in norm(b["t"])), None)
    if og is None:
        return None
    cerca = [b for b in exp if b["x"] > og["x"] + 250 and abs(_centro(b)[1] - _centro(og)[1]) < 260 and b["x"] - og["x"] < 760]
    return min(cerca, key=lambda b: abs(_centro(b)[1] - _centro(og)[1])) if cerca else None


def _bridge_abierto(s: Screen, boxes) -> bool:
    """¿Está delante el diálogo de exportar?"""
    return any(s.find(t, exact=e, boxes=boxes) for t, e in (("Opciones de guardado", False), ("Calidad de imagen", False), ("Guardar en", True)))


def _hasta_ver(s: Screen, busca, que: str, timeout: float = 10) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if s.should_stop():
            raise UIError("Cancelado.")
        b = busca(s.ocr())
        if b is not None:
            return b
        time.sleep(0.2)
    _diag(s, "bridge-sin-" + norm(que), s.ocr())
    raise UIError(f"No veo «{que}» en el diálogo de exportar de Bridge.")


def bridge_export(s: Screen, dng_dir: Path, out_dir: Path, expected: int) -> int:
    """Bridge exporta a `out_dir` los JPEG que FALTAN de los DNG de `dng_dir`. → cuántos hay. (1-ene-2027, como en Windows) Tras un atasco se repetían todos desde
    el principio: en una boda de 800, un parón de Bridge en la 600 eran otra vez 800, y con dos parones no se acababa nunca."""
    import shutil
    from rawflow.pasos.imagen_win import MISSING_DIR, _link_missing, _missing_dngs
    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(dng_dir / MISSING_DIR, ignore_errors=True)          # resto de un intento cortado
    dngs, faltan = sorted(dng_dir.glob("*.dng")), _missing_dngs(dng_dir, out_dir)
    if dngs and not faltan:
        s.log(f"Bridge: los {len(dngs)} JPEG ya estaban exportados en «{out_dir.name}».")
        return clean_exports(out_dir)
    sub = _link_missing(dng_dir, faltan) if 0 < len(faltan) < len(dngs) else None
    if sub is None:
        return _bridge_export_dir(s, dng_dir, out_dir, expected)
    s.log(f"Bridge: ya había {len(dngs) - len(faltan)} de {len(dngs)} JPEG (se quedan); exporto " + (f"los {len(faltan)} que faltan." if len(faltan) != 1 else "el que falta."))
    try:
        return _bridge_export_dir(s, sub, out_dir, len(faltan))
    finally:
        shutil.rmtree(sub, ignore_errors=True)


def _bridge_export_dir(s: Screen, dng_dir: Path, out_dir: Path, expected: int) -> int:
    log = s.log
    out_dir.mkdir(parents=True, exist_ok=True)
    for p in out_dir.glob("*-DxO*.jpg"):              # restos de un intento anterior a medias
        p.unlink()
    before = {p.name for p in out_dir.glob("*.jpg")}
    subprocess.run(["open", "-a", _bridge_app(), str(dng_dir)], check=False)
    time.sleep(0.5)
    s.activate(bundle=BRIDGE_ID, process=Path(_bridge_app()).stem)
    for _ in range(4):                  # (1-ene-2027) el diálogo de un intento anterior, aún abierto: en un portátil tapa «Contenido: …» y cada intento fallaba
        boxes = s.ocr()
        if not _bridge_abierto(s, boxes) and not s.find("Elegir", exact=True, boxes=boxes):      # (o su selector de carpetas)
            break
        s.keys("53")
        time.sleep(0.8)
    for k in range(9):                  # ya abierto (se abrió mientras Imagen editaba): 2-3 s; en frío ~25 s
        try:
            s.wait(f"Contenido: {dng_dir.name if len(dng_dir.name) <= 12 else dng_dir.name[:4]}", timeout=10)      # (un nombre largo sale cortado en la pestaña)
            break
        except UIError as e:
            if k == 8 or "Cancelado" in str(e):       # (1-ene-2027) «Parar» se tomaba por «aún no sale» y se insistía ocho veces más
                raise
            # un Bridge que aún estaba arrancando ignora la carpeta pedida: se vuelve a pedir
            subprocess.run(["open", "-a", _bridge_app(), str(dng_dir)], check=False)
            s.activate(bundle=BRIDGE_ID, process=Path(_bridge_app()).stem)
    _bridge_prompts(s)
    log(f"Bridge: exportando JPEG a «{out_dir.name}»…")
    s.keys("53")
    # con Bridge ya abierto, «Contenido: X» sale al instante pero las miniaturas tardan unos segundos más (más aún
    # si Retouch4me está usando la GPU, como pasa por tandas): esperar a que se vean los nombres de los DNG
    t0w, reopened, diag = time.time(), 0, False
    wx, wy, ww, _wh = _win(Path(_bridge_app()).stem)
    # (1-ene-2027) «Contenido: DNGs» lo dice la carpeta de CUALQUIER evento: un Bridge que no hiciera caso a la que se le pide seguía en la del anterior y se
    # exportaban sus fotos. Ahora tienen que ser las de este.
    from rawflow.pasos.imagen_win import _bridge_items, _bridge_selected, son_de
    mia = son_de([p.stem for p in dng_dir.glob("*.dng")])
    while True:
        boxes = s.ocr()
        vistas = [b for b in boxes if ".dng" in norm(b["t"]) and wx + 250 < b["x"] < wx + ww - 240 and b["y"] > wy + 150]      # (entre los dos paneles)
        thumbs = [b for b in vistas if mia(b["t"])]
        if thumbs and ((_bridge_items(boxes) or expected) >= expected or time.time() - t0w > 15):      # (y todas: si aún las está listando, espera)
            break
        if s.should_stop():
            raise UIError("Cancelado.")
        el = time.time() - t0w
        if el > 4 and not diag:                       # para entender el caso si vuelve a pasar
            diag = True
            _diag(s, "bridge-sin-dng", boxes)
        if el > 8 * (reopened + 1) and reopened < 2 and not thumbs:  # recuperar: volver a pedir la carpeta y traer Bridge delante
            reopened += 1
            act(f"Bridge sin DNG a la vista: reabro «{dng_dir.name}» ({reopened})")
            subprocess.run(["open", "-a", _bridge_app(), str(dng_dir)], check=False)
            s.activate(bundle=BRIDGE_ID, process=Path(_bridge_app()).stem)
        if el > 30:
            _diag(s, "bridge-sin-dng-final", s.ocr())
            raise UIError("Bridge enseña las fotos de otra carpeta, no las de este evento: no exporto." if vistas else "Bridge no muestra los DNG.")
        time.sleep(0.3)
    t = min(thumbs, key=lambda b: (b["y"], b["x"]))

    def todas():
        """Todas elegidas, mirando su barra de estado («800 elementos, 800 seleccionados»): con ⌘A perdido se exportaba UNA y se esperaba a las demás."""
        for k in range(4):
            s.click(t["x"] + 35, t["y"] - 60)    # una miniatura
            time.sleep(0.6)
            s.keys("a", "command")
            time.sleep(1.0)
            n = _bridge_selected(s.ocr())
            if n is None or n >= expected:       # (sin leerla, se sigue: lo que falte se ve al exportar)
                return
            act(f"Bridge: {n} de {expected} elegidas ({k + 1})")
    todas()
    # destino del arrastre: «Exportación personalizada» (el OCR a veces no la lee por su icono;
    # está justo encima de «Exportar a DNG»)
    for k in range(4):
        boxes = s.ocr()
        cp, ed = s.find("Exportación personalizada", boxes=boxes), s.find("Exportar a DNG", boxes=boxes)
        if cp:
            tx, ty = _centro(cp[0])
            break
        if ed:
            tx, ty = ed[0]["x"] + 60, ed[0]["y"] + ed[0]["h"] / 2 - 30
            break
        time.sleep(0.5)
    else:
        raise UIError("No encuentro el panel «Exportar» de Bridge (Ventana → Exportar).")
    for k in range(3):                 # si Bridge aún cargaba miniaturas, el arrastre no cuenta: repetirlo aquí
        s.run("drag", round(t["x"] + 35), round(t["y"] - 70), round(tx), round(ty))
        try:
            s.wait("Guardar en", "Opciones de guardado", timeout=8)
            break
        except UIError as e:
            if k == 2 or "Cancelado" in str(e):
                raise
            log("   Bridge no recibió el arrastre: lo repito…")
            s.keys("53")
            todas()
    time.sleep(0.3)
    # Guardar en → Carpeta específica → Explorar → ruta
    for _ in range(6):
        boxes = s.ocr()
        if bridge_explorar(boxes):                    # («Explorar…» solo está con «Carpeta específica» elegida)
            break
        op = s.find("Carpeta específica", boxes=boxes) or s.find("Ubicación del archivo original", boxes=boxes)      # la de la lista, o la casilla que la abre
        og = s.find("Opciones de guardado", boxes=boxes)
        if op:
            s.click(op[0]["x"] + min(100, op[0]["w"] / 2), _centro(op[0])[1])
        elif og and not s.find("Guardar en", exact=True, boxes=boxes):      # (1-ene-2027) plegado, como lo deja RawFlow al exportar: sin abrirlo, no hay carpeta que elegir
            s.click(og[0]["x"] - 20, og[0]["y"] + og[0]["h"] / 2)
        time.sleep(0.6)
    for k in range(3):
        s.click(*_centro(_hasta_ver(s, bridge_explorar, "Explorar")))
        time.sleep(0.2)
        try:
            s.wait("Elegir", exact=True, timeout=10 if k == 2 else 5)     # el selector de carpetas ya está abierto
            break
        except UIError as e:
            if "Cancelado" in str(e) or k == 2:
                raise
    if not s.goto_folder(out_dir):                    # (1-ene-2027) en Bridge nadie dice después a qué carpeta fue: sin verla, no se exporta
        _diag(s, "bridge-otra-carpeta")
        for _ in range(3):
            s.keys("53")
            time.sleep(0.6)
        raise UIError(f"El selector de Bridge no fue a «{out_dir.name}»: no exporto, que podría escribir en la carpeta de otro evento.")
    for k in range(3):
        s.tap("Elegir", exact=True, timeout=15, after=0.8)
        if not s.find("Elegir", exact=True):
            break                                     # (si el clic se perdió, el selector sigue delante)
    # contraer «Opciones de guardado» para ver la calidad y ponerla en 12
    og = s.wait("Opciones de guardado", timeout=10)
    for _ in range(3):
        if not s.find("Guardar en", exact=True):
            break
        s.click(og["x"] - 20, og["y"] + og["h"] / 2)     # la flecha ˅ a la izquierda
        time.sleep(0.6)
    for k in range(3):
        fmt = s.wait("Formato", exact=True, timeout=10)
        boxes = s.ocr()
        if [b for b in boxes if norm(b["t"]) == "jpeg" and abs(b["y"] - fmt["y"]) < 50] or s.find("Calidad de imagen", boxes=boxes):
            break                                     # (la calidad solo está con JPEG)
        op = [b for b in boxes if norm(b["t"]) == "jpeg" and b["x"] > fmt["x"] - 20]
        if not op:
            s.click(fmt["x"] + 200, fmt["y"] + 26)
            time.sleep(0.6)
            op = [b for b in s.ocr() if norm(b["t"]) == "jpeg" and b["x"] > fmt["x"] - 20]
        if op:
            s.click(*_centro(op[0]))
            time.sleep(1)
    for k in range(4):
        q = s.wait("Calidad de imagen", timeout=10)
        qboxes = s.ocr()
        lv = [b for b in qboxes if norm(b["t"]) in ("baja", "media", "alta", "maxima")
              and 0 < b["y"] - q["y"] < 45 and b["x"] > q["x"] + 150]
        if lv and quality_is_12(qboxes, lv[0]):       # Bridge suele recordar el 12 de la última vez
            act("calidad en 12")
            break
        if lv and k < 3:
            s.click(lv[0]["x"] - 14, lv[0]["y"] + lv[0]["h"] / 2, 2)   # casilla numérica a la izquierda
            time.sleep(0.3)
            s.keys("a", "command")
            s.type("12")
            s.keys("48")
            time.sleep(0.8)
    else:                                             # (1-ene-2027) bastaba con leer «Máxima», que también la dicen 10 y 11: si el clic se perdía, salía en 10
        _diag(s, "bridge-calidad", qboxes)
        raise UIError("No pude poner la calidad JPEG en 12 en Bridge." if lv else "No encuentro la calidad JPEG en el diálogo de Bridge.")
    boton = _hasta_ver(s, bridge_exportar, "Exportar")
    for k in range(4):                                # (1-ene-2027) si el clic se pierde, el diálogo sigue ahí: antes se esperaban 5 minutos a unos JPEG que no iban a salir
        s.click(*_centro(boton))
        time.sleep(1.5)
        boxes = s.ocr()
        boton = bridge_exportar(boxes) if _bridge_abierto(s, boxes) else None
        if boton is None:
            break
        act(f"el diálogo de exportar sigue abierto ({k + 1})")
    t0 = last_t = time.time()
    last_n = 0
    while True:                                  # vigilante: sin JPEG nuevo mucho más de lo normal → reintento
        new = [p for p in out_dir.glob("*.jpg") if p.name not in before]
        if len(new) >= expected and files_settled(new, 0.5) and not any(core.jpeg_cut(p) for p in new):
            break
        if s.should_stop():
            raise UIError("Cancelado.")
        if len(new) != last_n:
            last_n, last_t = len(new), time.time()
            BRIDGE_PROG[0](last_n / max(1, expected))
            el = last_t - t0
            log(f"Bridge: {last_n} de {expected} JPEG" + (f"  ·  quedan {_mmss(el / last_n * (expected - last_n))}"
                                                           if last_n else ""))
            if last_n:
                live.set("bridge", f"{last_n:,} de {expected:,} JPEG  ·  {el / last_n:.1f} s/foto  ·  calidad 12")
                if last_n >= 3:                        # Bridge es lo último del paso 3: su ritmo real manda
                    live.set_eta(core.STEP_IMG, el / last_n * (expected - last_n))
        per = (last_t - t0) / last_n if last_n else 0
        if time.time() - last_t > (max(120, per * 8) if last_n else 5 * 60):
            raise UIError(f"Bridge dejó de exportar ({last_n} de {expected}).")
        time.sleep(0.5)
    n = clean_exports(out_dir)
    s.keys("53")
    log(f"✓  Bridge: {n} JPEG en «{out_dir.name}».")
    live.set("bridge", "")
    return n


def archive_event(dng_dir: Path, log: Log, should_stop=lambda: False) -> None:
    """Archiva en Imagen el proyecto del evento (ya descargado y exportado). Se puede llamar en paralelo con el
    retoque por motor directo, que no usa la pantalla: así no suma tiempo al evento."""
    pf = Path(dng_dir) / ".rawflow_imagen_proyecto"
    if not pf.exists():
        return
    try:
        if archive_project(Screen(log, should_stop), pf.read_text(encoding="utf-8").strip()):
            pf.unlink(missing_ok=True)
    except Exception as e:  # noqa: BLE001
        log(f"   (no pude archivar el proyecto en Imagen: {e})")


def run(event_dir: Path, dng_subfolder: str, log: Log, should_stop=lambda: False,
        photo_type: str = "Bodas", out_dir: Path | None = None, progress=lambda f: None,
        archive: bool = True, project: str | None = None) -> Path:
    """Imagen (si aún no editó) + Bridge para los DNG de event_dir/dng_subfolder. `dng_subfolder` puede ser
    «2 DNGs» (todo el evento) o «2 DNGs/Tanda N» (una tanda); `project` = nombre del proyecto en Imagen."""
    PROG[0] = progress
    try:
        return _run(event_dir, dng_subfolder, log, should_stop, photo_type, out_dir, archive, project)
    finally:
        live.set("imagen", "")


def bridge_only(event_dir: Path, dng_subfolder: str, log: Log, should_stop=lambda: False,
                out_dir: Path | None = None, progress=lambda f: None) -> Path:
    """Imagen AI DESACTIVADO (doble clic en su paso): solo Bridge, con los DNG tal cual, sin pedir nada a Imagen."""
    PROG[0] = progress
    try:
        miss = check_permissions()
        if miss:
            raise UIError(f"RawFlow necesita permiso de {miss} (botón «Permisos»).")
        dng_dir = event_dir / dng_subfolder
        dngs = [p for p in dng_dir.glob("*") if p.suffix.lower() == ".dng"]
        if not dngs:
            raise UIError(f"No hay DNG en «{dng_dir}».")
        s = Screen(log, should_stop)
        dismiss_crash_dialogs()
        out = Path(out_dir) if out_dir else event_dir / FINAL_SUBFOLDER
        BRIDGE_PROG[0] = lambda f: _prog(f)
        t0 = time.monotonic()
        bridge_export(s, dng_dir, out, len(dngs))
        _prog(1.0)
        from rawflow.timing import record
        record("bridge", len(dngs), sum(p.stat().st_size for p in dngs), time.monotonic() - t0)
        return out
    finally:
        live.set("imagen", "")


def _run(event_dir, dng_subfolder, log, should_stop, photo_type, out_dir, archive, project) -> Path:
    miss = check_permissions()
    if miss:
        raise UIError(f"RawFlow necesita permiso de {miss} (botón «Permisos»).")
    dng_dir = event_dir / dng_subfolder
    dngs = [p for p in dng_dir.glob("*") if p.suffix.lower() == ".dng"]
    if not dngs:
        raise UIError(f"No hay DNG en «{dng_dir}».")
    s = Screen(log, should_stop)
    nbytes = sum(p.stat().st_size for p in dngs)
    from rawflow.timing import record
    mark = dng_dir / ".rawflow_imagen_ok"
    mark_was = mark.exists()
    if mark.exists():                                   # reintento: las ediciones ya se descargaron (no cobrar otra vez)
        falta = core.without_imagen(dngs)
        if falta:                                       # CANDADO: a Bridge solo DNG con las ediciones de Imagen
            mark.unlink(missing_ok=True)
            raise UIError(f"{len(falta)} DNG no llevan las ediciones de Imagen ({falta[0].name}…): "
                          "no se exportan sin Imagen.")
        log("Imagen ya editó estas fotos: paso directo a Bridge.")
    else:
        dismiss_crash_dialogs()
        t0 = time.monotonic()
        if imagen_edit(s, dng_dir, project or event_dir.name, photo_type):
            record("imagen", len(dngs), nbytes, time.monotonic() - t0)   # tiempo real en la nube
        falta = core.without_imagen(dngs)
        if falta:
            raise UIError(f"Imagen no puso sus ediciones en {len(falta)} de {len(dngs)} DNG ({falta[0].name}…).")
        mark.write_text(time.strftime("%Y-%m-%d %H:%M"))
    dismiss_crash_dialogs()
    out = Path(out_dir) if out_dir else event_dir / FINAL_SUBFOLDER
    t0 = time.monotonic()
    base = 0.0 if mark_was else 0.80                  # Imagen ya hecho antes: el paso es solo Bridge
    BRIDGE_PROG[0] = lambda f: _prog(base + (1 - base) * f)
    bridge_export(s, dng_dir, out, len(dngs))
    # CANDADO: cada JPEG exportado lleva las ediciones de Imagen; el que no, se borra y el paso se repite
    sin = core.without_imagen(j for j in (out / (q.stem.split("-DxO")[0] + ".jpg") for q in dngs) if j.exists())
    if sin:
        for j in sin:
            core.keep_bad_jpeg(j, dng_dir)             # (9-dic-2026) a «diagnostico» como prueba, no a la basura
        raise UIError(f"Bridge exportó {len(sin)} JPEG sin las ediciones de Imagen ({sin[0].name}…): se repiten.")
    _prog(1.0)
    record("bridge", len(dngs), nbytes, time.monotonic() - t0)
    if archive:                                        # todo descargado y exportado: archivar en Imagen
        archive_event(dng_dir, log, should_stop)
    return out
