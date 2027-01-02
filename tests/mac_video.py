"""En un Mac de verdad (lo pasa .github/workflows/probar-mac.yml): instalar RawFlow como lo haría una persona, con el ratón, y GRABARLO.
(2-ene-2027, el usuario: «verifica que en Mac el instalador funcione, que seleccione en dónde se va a instalar, que deje en el Dock el programa instalado
y se cierre el instalador, y dame un video de cómo se ve haciendo todos los pasos»)   mac_video.py

Doble clic en «Instalar RawFlow» desde el Finder → mira un disco, vuelve atrás y elige otro → «Instalar» → «Listo» → se cierra solo → RawFlow está en el Dock
→ se abre desde ahí. La app es la YA COMPILADA. Lo grabado, en /tmp/video-mac: el video en dos partes (en medio, mientras baja la IA, una foto de
la pantalla cada 3 s: grabando sin parar, ese Mac de 7 GB no acababa de comprobarla), los momentos (marcas.json) y fotos sueltas.
Toca el Dock, la Biblioteca y el idioma: solo en un Mac de usar y tirar (con CI=true)."""
import ctypes
import json
import os
import plistlib
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import unquote

if sys.platform != "darwin" or os.environ.get("CI") != "true":
    sys.exit("solo en el Mac de GitHub")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
SAL = Path("/tmp/video-mac")
shutil.rmtree(SAL, ignore_errors=True)
SAL.mkdir(parents=True)
NOMBRE = "BODAS 2027"
DISCO, IMAGEN, CASA = Path("/Volumes") / NOMBRE, Path("/tmp/bodas.sparseimage"), Path.home()
D = DISCO / "RawFlow"
ZIP, RFUI = RAIZ / "dist/Instalar RawFlow (Mac).zip", RAIZ / "tools/rfui"
assert ZIP.is_file() and RFUI.is_file(), "no hay instalador compilado"
os.environ.update(RAWFLOW_SIMULAR_DISCO=NOMBRE, RAWFLOW_IA_SIN_REQUISITOS="1")
mal: list[str] = []


def corre(*a, t: float = 60, **k) -> str:
    try:
        r = subprocess.run([str(x) for x in a], capture_output=True, text=True, timeout=t, **k)
        return (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return f"(no acabó en {t} s)"


def osa(s: str) -> str:
    return corre("osascript", "-e", s, t=30)


def ok(que: str, bien: object, dice: object = "") -> None:
    print(("  ✓ " if bien else "  ✗ ") + que + (f" · {dice}" if dice != "" and not bien else ""), flush=True)
    if not bien:
        mal.append(f"{que} · {dice}")


# ------------------------------------------------------------------ el ratón, moviéndose como una mano
cg = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")


class Punto(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class Caja(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double), ("w", ctypes.c_double), ("h", ctypes.c_double)]


cg.CGEventCreateMouseEvent.restype = ctypes.c_void_p
cg.CGEventCreateMouseEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32, Punto, ctypes.c_uint32]
cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
cg.CGEventSetIntegerValueField.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int64]
cg.CGDisplayBounds.restype, cg.CGDisplayBounds.argtypes = Caja, [ctypes.c_uint32]
cg.CGMainDisplayID.restype = ctypes.c_uint32


def pantalla_grande() -> None:
    """La del Mac de GitHub sale a 1024 × 768: se le pide una como la de un portátil (dura lo que dure este guion)."""
    cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    cf.CFArrayGetCount.restype, cf.CFArrayGetCount.argtypes = ctypes.c_long, [ctypes.c_void_p]
    cf.CFArrayGetValueAtIndex.restype, cf.CFArrayGetValueAtIndex.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_long]
    cg.CGDisplayCopyAllDisplayModes.restype, cg.CGDisplayCopyAllDisplayModes.argtypes = ctypes.c_void_p, [ctypes.c_uint32, ctypes.c_void_p]
    for f in (cg.CGDisplayModeGetWidth, cg.CGDisplayModeGetHeight):
        f.restype, f.argtypes = ctypes.c_size_t, [ctypes.c_void_p]
    cg.CGDisplaySetDisplayMode.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p]
    d = cg.CGMainDisplayID()
    a = cg.CGDisplayCopyAllDisplayModes(d, None)
    ms = [cf.CFArrayGetValueAtIndex(a, i) for i in range(cf.CFArrayGetCount(a))] if a else []
    ts = {(cg.CGDisplayModeGetWidth(m), cg.CGDisplayModeGetHeight(m)): m for m in ms}
    print("pantallas que admite:", sorted(ts), flush=True)
    va = [t for t in ts if 1280 <= t[0] <= 1680 and t[0] / t[1] > 1.5]
    if va:
        t = min(va, key=lambda t: abs(t[0] - 1440))
        print("   ", t, "→", cg.CGDisplaySetDisplayMode(d, ts[t], None), flush=True)
        time.sleep(4)


pantalla_grande()
PANT = cg.CGDisplayBounds(cg.CGMainDisplayID())
aqui = [PANT.w * .5, PANT.h * .6]


def _ev(tipo: int, clics: int = 0) -> None:
    e = cg.CGEventCreateMouseEvent(None, tipo, Punto(*aqui), 0)
    if clics:
        cg.CGEventSetIntegerValueField(e, 1, clics)
    cg.CGEventPost(0, e)


def ve(x: float, y: float, s: float = .8) -> None:
    x0, y0, t0 = *aqui, time.monotonic()
    while True:
        u = min(1.0, (time.monotonic() - t0) / s)
        k = u * u * (3 - 2 * u)
        aqui[:] = [x0 + (x - x0) * k, y0 + (y - y0) * k]
        _ev(5)
        if u >= 1:
            return
        time.sleep(1 / 90)


def pulsa(n: int = 1) -> None:
    for i in range(1, n + 1):
        _ev(1, i)
        time.sleep(.07)
        _ev(2, i)
        time.sleep(.09)


# ------------------------------------------------------------------ lo que hay en la pantalla
def lee() -> list[dict]:
    try:
        return json.loads(subprocess.run([str(RFUI), "ocr"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60).stdout or b"[]")     # (con lo de error mezclado, no se leía)
    except (ValueError, subprocess.TimeoutExpired):
        return []


def busca(*palabras: str) -> dict | None:
    return next((b for b in lee() for p in palabras if b["t"].strip().lower() == p.lower()), None) or \
        next((b for b in lee() for p in palabras if p.lower() in b["t"].lower()), None)


def ventana() -> tuple[float, float, float, float] | None:
    """Dónde está la ventana del instalador (o la de RawFlow), en puntos."""
    s = osa('tell application "System Events" to get {position, size} of window 1 of (first process whose name is "RawFlow")')
    try:
        x, y, w, h = (float(v) for v in s.replace("{", "").replace("}", "").split(","))
        return (x, y, w, h) if w > 300 else None
    except ValueError:
        return None


def procesos(que: str) -> list[str]:
    return [x for x in corre("ps", "-axo", "pid=,command=").splitlines() if que in x and "mac_video" not in x and " ps " not in x]


def hasta(f, s: float, cada: float = .4):
    t = time.monotonic()
    while time.monotonic() - t < s:
        r = f()
        if r:
            return r
        time.sleep(cada)
    return None


def permite() -> bool:
    """macOS pregunta si RawFlow puede usar un disco externo: se le dice que sí, como haría cualquiera."""
    b = next((b for b in lee() if b["t"].strip() in ("Allow", "Permitir")), None)
    if b:
        print("    macOS pregunta, y se le permite:", [x["t"] for x in lee() if "RawFlow" in x["t"]][:3], flush=True)
        foto("permiso")
        marca("permiso")
        ve(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2, .6)
        pulsa()
        time.sleep(1)
    return bool(b)


# ------------------------------------------------------------------ grabar
t_graba, marcas, cuadros, partes, para = [time.monotonic()], [], [], [], threading.Event()


def marca(que: str) -> None:
    marcas.append([round(time.monotonic() - t_graba[0], 2), que])
    print(f"    [{marcas[-1][0]:7.1f} s] {que}", flush=True)


def foto(nombre: str) -> None:
    corre("screencapture", "-x", "-C", SAL / f"{nombre}.png", t=30)


def graba() -> None:
    f = SAL / f"parte{len(partes) + 1}.mov"
    partes.append([f.name, round(time.monotonic() - t_graba[0], 2), 0.0, subprocess.Popen(["screencapture", "-v", "-k", "-x", str(f)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)])


def corta() -> None:
    if partes and not partes[-1][2]:
        partes[-1][2] = round(time.monotonic() - t_graba[0], 2)
        partes[-1][3].send_signal(signal.SIGINT)
        try:
            partes[-1][3].wait(timeout=90)
        except subprocess.TimeoutExpired:
            partes[-1][3].kill()


def a_ratos(cada: float = 3.0) -> None:
    """Una foto de la pantalla cada tanto, hasta que se diga."""
    (SAL / "cuadros").mkdir(exist_ok=True)
    while not para.wait(cada):
        f = SAL / "cuadros" / f"{len(cuadros):05d}.jpg"
        cuadros.append([round(time.monotonic() - t_graba[0], 2), f.name])
        corre("screencapture", "-x", "-C", "-t", "jpg", f, t=20)


# ------------------------------------------------------------------ dónde está cada botón: lo dice la misma ventana, dibujada aquí sin pantalla
def zonas(escena: str, donde: Path | None = None) -> dict[str, tuple[float, float]]:
    from PySide6.QtWidgets import QApplication
    global _app, _v
    if "_app" not in globals():
        _app = QApplication.instance() or QApplication(["mac_video", "-platform", "offscreen"])     # (sin variable: «open» se la pasaría a RawFlow)
        from rawflow.mac import instalador_ventana as V
        _v = V.Ventana(quieto=True)
    from rawflow.mac import instalador as ins, instalador_ventana as V
    _v.discos = ins.discos()
    if donde is not None:
        _v.donde, _v.juicio = donde, ins.juzga(donde)
    V.foto(_v, escena, 9)
    return {i: (r.center().x(), r.center().y()) for i, r, _a in _v.zonas}


def punto(z: tuple[float, float]) -> tuple[float, float]:
    from rawflow.mac import instalador_ventana as V
    x, y, w, h = ventana() or (0, 0, V.W, V.H)
    k = w / V.W
    return x + z[0] * k, y + (h - V.H * k) + z[1] * k


def en_el_dock() -> list[str]:
    d = plistlib.loads(subprocess.run(["defaults", "export", "com.apple.dock", "-"], capture_output=True, timeout=20).stdout)
    u = [str(((x.get("tile-data") or {}).get("file-data") or {}).get("_CFURLString") or "") for c in ("persistent-apps", "recent-apps") for x in d.get(c) or []]
    return [unquote(x) for x in u if "rawflow" in x.lower()]


print("macOS", corre("sw_vers", "-productVersion"), "· pantalla", PANT.w, "x", PANT.h, "· permisos:", corre(RFUI, "check"), flush=True)
# ---- un Mac como el de cualquiera: en español, con su Finder y el instalador en Descargas
corre("defaults", "write", "-g", "AppleLanguages", "-array", "es-419", "es")
corre("defaults", "write", "-g", "AppleLocale", "es_GT")
corre("defaults", "write", "com.apple.dock", "tilesize", "-int", "56")
fondos = sorted(x for x in Path("/System/Library/Desktop Pictures").glob("*") if x.suffix in (".heic", ".jpg", ".madesktop"))
print("    fondos:", [x.name for x in fondos][:12])
if fondos:
    print("   ", osa(f'tell application "System Events" to tell every desktop to set picture to "{fondos[0]}"'))
for a in ("Finder", "Dock", "ControlCenter", "SystemUIServer"):
    corre("killall", a)
for x in (CASA / "Library/Application Support/RawFlow", CASA / "RawFlow", Path("/Applications/RawFlow.app")):
    shutil.rmtree(x, ignore_errors=True)
DESC = CASA / "Downloads"
DESC.mkdir(exist_ok=True)
(DESC / ".localized").touch()                                  # (con él, el Finder la llama «Descargas»)
for x in (x for x in DESC.iterdir() if x.name != ".localized"):
    shutil.rmtree(x, ignore_errors=True) if x.is_dir() else x.unlink(missing_ok=True)
corre("ditto", "-x", "-k", ZIP, DESC, t=300)
print("    Descargas:", [x.name for x in DESC.iterdir()])
print("   ", corre("hdiutil", "create", "-size", "500g", "-type", "SPARSE", "-fs", "APFS", "-volname", NOMBRE, IMAGEN.with_suffix(""))[-120:])
corre("hdiutil", "attach", IMAGEN)
cine = CASA / "Library/Application Support/CineSlide/python/bin"      # (los demás programas los deja puestos, vacíos, probar-mac.yml)
cine.mkdir(parents=True, exist_ok=True)
(cine / "python3").touch()
for k in ("RAWFLOW_SIMULAR_DISCO", "RAWFLOW_IA_SIN_REQUISITOS"):        # (para lo que se abra con doble clic)
    corre("launchctl", "setenv", k, os.environ[k])
time.sleep(5)
corre("open", DESC)
time.sleep(3)
ow, oh = min(900, PANT.w * .6), min(480, PANT.h * .55)
osa(f'tell application "System Events" to tell process "Finder" to set position of window 1 to {{{int((PANT.w - ow) / 2)}, {int(PANT.h * .16)}}}')
osa(f'tell application "System Events" to tell process "Finder" to set size of window 1 to {{{int(ow)}, {int(oh)}}}')
osa('tell application "System Events" to tell process "Finder" to keystroke "1" using command down')
time.sleep(2)
_ev(5)
graba()
time.sleep(4)
try:
    print("\n=== 1 · Doble clic en «Instalar RawFlow»", flush=True)
    foto("1_descargas")
    marca("descargas")
    time.sleep(1.5)
    b = busca("Instalar RawFlow", "Instalar RawFlow.app")
    if b:
        ve(b["x"] + b["w"] / 2, b["y"] - 34, 1.2)
        pulsa(2)
    if not hasta(lambda: procesos("--instalador"), 25):
        print("    (el doble clic no lo abrió: se abre igual que el Finder)", [x["t"] for x in lee()][:25])
        corre("open", DESC / "Instalar RawFlow.app")
    marca("abriendo")
    ok("se abre el instalador", hasta(ventana, 90))
    time.sleep(3)
    foto("2_donde")
    print("\n=== 2 · ¿Dónde? Se mira un disco, se vuelve atrás y se elige el otro", flush=True)
    marca("donde")
    zs = zonas("discos")
    from rawflow.mac import instalador as ins
    ds = ins.discos()
    print("   ", [(x.nombre, round(x.libre), x.no) for x in ds], list(zs), "ventana", ventana())
    i = next((n for n, x in enumerate(ds) if x.raiz == str(DISCO)), -1)
    ok("salen el disco del Mac y el externo", i > 0 and "disco0" in zs and f"disco{i}" in zs, (ds, list(zs)))
    time.sleep(1)
    ve(*punto(zs["disco0"]), 1.0)
    time.sleep(1.2)
    ve(*punto(zs[f"disco{i}"]), .8)
    time.sleep(1.2)
    ve(*punto(zs["disco0"]), .7)
    time.sleep(.5)
    pulsa()
    marca("mira el del Mac")
    time.sleep(5)
    foto("3_el_del_mac")
    zc = zonas("carpeta", CASA / "RawFlow")
    print("   ", list(zc))
    ve(*punto(zc["vuelve"]), .9)
    pulsa()
    time.sleep(2.5)
    ve(*punto(zs[f"disco{i}"]), .9)
    time.sleep(.4)
    pulsa()
    marca("elige el externo")
    time.sleep(5)
    permite()
    foto("4_el_externo")
    zc = zonas("carpeta", D)
    ok("deja instalar ahí", "instala" in zc, list(zc))
    print("\n=== 3 · Instalar", flush=True)
    ve(*punto(zc["instala"]), .9)
    time.sleep(.6)
    pulsa()
    marca("instala")
    x, y, w, h = ventana() or (0, 0, 900, 600)
    time.sleep(1.5)
    ve(min(PANT.w - 30, x + w + 60), y + h * .75, 1.0)        # (el ratón, fuera: si no, el instalador espera)
    hecho, t, visto = D / "Datos/comprobacion.log", time.monotonic(), 0
    acabo = lambda: hecho.is_file() and "Los programas que usa" in hecho.read_text(encoding="utf-8", errors="replace")     # noqa: E731
    while time.monotonic() - t < 2700 and not acabo():
        if time.monotonic() - t < 60:
            permite()
        elif not partes[-1][2]:
            corta()
            threading.Thread(target=a_ratos, daemon=True).start()
        if int((time.monotonic() - t) / 20) > visto:
            visto += 1
            if visto in (1, 3, 8, 15):
                foto(f"5_instalando_{visto}")
        if not procesos("--instalador"):
            break
        hasta(acabo, 1, .02)
    ok("acaba", acabo(), procesos("--instalador"))
    # a punto de decir «Listo»: se le para 2 s, lo que tarda en volver a grabar, para que salga entero
    pids = [int(x.split()[0]) for x in procesos("--instalador")]
    for x in pids:
        os.kill(x, signal.SIGSTOP)
    para.set()
    graba()
    time.sleep(2.5)
    for x in pids:
        os.kill(x, signal.SIGCONT)
    marca("listo")
    time.sleep(3.5)
    foto("6_listo")
    ok("sigue a la vista para leerlo", procesos("--instalador"))
    print("\n=== 4 · Se cierra solo, y RawFlow está en el Dock", flush=True)
    ok("el instalador se cierra solo", hasta(lambda: not procesos("--instalador"), 40), procesos("--instalador"))
    marca("cerrado")
    time.sleep(2.5)
    foto("7_cerrado")
    hay = en_el_dock()
    print("    en el Dock:", hay)
    ok("uno en el Dock, y el de la carpeta elegida", [u for u in hay if u.rstrip("/") == f"file://{D}/RawFlow.app"] and not [u for u in hay if str(D) not in u], hay)
    ok("no deja nada de paso", not list(Path(os.environ.get("TMPDIR", "/tmp")).glob("instalar-rawflow.*")))
    ok("todo en la carpeta elegida", sorted(q.name for q in D.iterdir() if q.name not in (".DS_Store", "Informes")) == ["Datos", "EVENTOS", "RawFlow.app", "RawFlow.casa"], [q.name for q in D.iterdir()])
    ok("y nada en la del otro disco", not (CASA / "RawFlow").exists() and not Path("/Applications/RawFlow.app").exists())
    corre("open", D)
    time.sleep(3)
    marca("carpeta")
    time.sleep(4)
    foto("8_carpeta")
    osa('tell application "System Events" to tell process "Finder" to keystroke "w" using command down')
    time.sleep(1)
    print("\n=== 5 · Se abre desde el Dock", flush=True)
    s = osa('tell application "System Events" to tell process "Dock" to get {position, size} of (first UI element of list 1 whose name is "RawFlow")')
    print("    su icono:", s)
    try:
        dx, dy, dw, dh = (float(v) for v in s.replace("{", "").replace("}", "").split(","))
        marca("dock")
        ve(dx + dw / 2, dy + dh / 2, 1.3)
        time.sleep(1.8)
        foto("9_en_el_dock")
        pulsa()
    except ValueError:
        ok("el icono se ve en el Dock", False, s)
        corre("open", D / "RawFlow.app")
    ab = hasta(lambda: [x for x in procesos(f"{D}/RawFlow.app/Contents/MacOS/RawFlow") if " --" not in x], 60)
    ok("se abre RawFlow, la de la carpeta elegida", ab, procesos("RawFlow"))
    ok("con su ventana", hasta(ventana, 90), procesos("RawFlow"))
    marca("abierta")
    permite()
    time.sleep(14)
    foto("10_rawflow_abierta")
    marca("fin")
finally:
    para.set()
    corta()
    (SAL / "marcas.json").write_text(json.dumps({"marcas": marcas, "cuadros": cuadros, "partes": [x[:3] for x in partes], "pantalla": [PANT.w, PANT.h]}, ensure_ascii=False, indent=1), encoding="utf-8")
    for x in ("comprobacion.log", "instalacion.log", "ia_instalacion.log", "registro.log"):
        if (D / "Datos" / x).is_file():
            shutil.copy(D / "Datos" / x, SAL)
    corre("pkill", "-f", "RawFlow.app/Contents/MacOS/RawFlow")
    time.sleep(2)
    corre("hdiutil", "detach", "-force", DISCO)
    print("\n    lo grabado:", [(x.name, x.stat().st_size >> 10) for x in sorted(SAL.iterdir()) if x.is_file()], "KB · cuadros sueltos:", len(cuadros))
print(f"\n{len(mal)} mal" + "".join("\n  ✗ " + x[:900] for x in mal))
sys.exit(bool(mal))
