"""En un Mac de verdad (lo pasa .github/workflows/probar-mac.yml): con la pantalla de proceso puesta, otro programa enseña ventanas en los niveles
de los menús (101), las etiquetas de ayuda (200) y las de Qt (1000). Todas tienen que quedar DETRÁS, y «Parar» y «Ver carpeta», delante.
(26-dic-2026, el usuario: «que ninguna cosa esté encima de RawFlow… en Mac tiene que funcionar excelente»)"""
import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

if sys.platform != "darwin":
    sys.exit("solo en un Mac")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.pop("QT_QPA_PLATFORM", None)
os.environ["RAWFLOW_SIN_APPS"] = "1"
LISTA = '''import CoreGraphics
for w in (CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]]) ?? [] {
  let b = w["kCGWindowBounds"] as? [String: Any] ?? [:]
  print(w["kCGWindowOwnerPID"] ?? 0, w["kCGWindowLayer"] ?? 0, b["Width"] ?? 0, b["Height"] ?? 0)
}'''


def gira(app, s):
    t = time.monotonic()
    while time.monotonic() - t < s:
        app.processEvents()
        time.sleep(.01)


if "--ajeno" in sys.argv:                                 # el otro programa: tres ventanitas «siempre encima»
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QWidget
    from rawflow.overlays import set_level
    app, ws = QApplication([]), []
    for i, n in enumerate((101, 200, 1000)):
        w = QWidget(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        w.setGeometry(200 + 60 * i, 200 + 60 * i, 211 + i, 90)
        w.show()
        set_level(w, n)
        ws.append(w)
    print("listo", flush=True)
    gira(app, 40)
    sys.exit()
from PySide6.QtWidgets import QApplication  # noqa: E402
from rawflow import app as ra  # noqa: E402
from rawflow.runscreen import FolderButton, StopButton  # noqa: E402
from rawflow.pipeline import STEPS  # noqa: E402

app = QApplication([])
assert app.platformName() == "cocoa", app.platformName()
from rawflow.isla_proceso import ProcesoIsla  # noqa: E402
from rawflow.runscreen import RunScreen  # noqa: E402

exe = Path("/tmp/lista_ventanas")
Path("/tmp/lista_ventanas.swift").write_text(LISTA)
subprocess.run(["swiftc", "-O", "-o", str(exe), "/tmp/lista_ventanas.swift"], check=True)
mal = []
for clase in (ProcesoIsla, RunScreen):
    rs, botones = clase(STEPS), [StopButton(), FolderButton()]
    rs.open("Boda de prueba", "8 fotos", 0)
    for b in botones:
        b.open(app.primaryScreen())
    gira(app, 1.5)
    otro = subprocess.Popen([sys.executable, __file__, "--ajeno"], stdout=subprocess.PIPE, text=True)
    assert otro.stdout.readline().strip() == "listo"
    gira(app, 1.5)
    filas = [ln.split() for ln in subprocess.run([str(exe)], capture_output=True, text=True).stdout.splitlines()]      # de delante atrás
    otro.kill()
    g = app.primaryScreen().geometry()
    print(clase.__name__, "pantalla", g.width(), g.height())
    for f in filas:
        print("   ", "RawFlow" if int(f[0]) == os.getpid() else "ajena " if int(f[0]) == otro.pid else "otra  ", "nivel", f[1], "·", f[2], "×", f[3])
    cual = next((i for i, f in enumerate(filas) if int(f[0]) == os.getpid() and float(f[2]) >= g.width() - 1 and float(f[3]) >= g.height() - 1), None)
    ajenas = [i for i, f in enumerate(filas) if int(f[0]) == otro.pid]
    nuestras = [i for i, f in enumerate(filas) if int(f[0]) == os.getpid() and i != cual]
    if cual is None or len(ajenas) != 3 or min(ajenas) < cual:
        mal.append(f"{clase.__name__}: la pantalla va la {cual} y las ajenas, {ajenas}")
    if cual is not None and (len(nuestras) < 2 or max(nuestras) > cual):
        mal.append(f"{clase.__name__}: los botones ({nuestras}) no están delante de la pantalla ({cual})")
    rs.on_done = None
    rs.timer.stop()
    for w in (rs, *botones):
        w.hide()
    gira(app, .3)
print("MAL: " + " · ".join(mal) if mal else "bien: nada por delante de RawFlow", flush=True)
os._exit(1 if mal else 0)
