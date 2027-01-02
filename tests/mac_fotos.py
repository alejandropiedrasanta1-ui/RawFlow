"""En un Mac de verdad (lo pasa .github/workflows/probar-mac.yml): la interfaz nueva, dibujada por macOS, y la app YA COMPILADA abierta un rato.
Deja las fotos en /tmp/diagnostico-mac/fotos y dice a cuántos cuadros por segundo va. Falla si algo sale vacío, si hay un error o si la app se cierra.
(26-dic-2026, el usuario: «compila y verifica que funcione bien Mac sin fallas»)   mac_fotos.py [--app dist/RawFlow.app] [--aqui]"""
import os
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
SAL = Path(tempfile.gettempdir() if "--aqui" in sys.argv else "/tmp") / "diagnostico-mac" / "fotos"
SAL.mkdir(parents=True, exist_ok=True)
if sys.platform != "darwin" and "--aqui" not in sys.argv:
    sys.exit("solo en un Mac")
if sys.platform != "darwin":                               # en el PC del usuario, NUNCA una ventana a la vista (pasó el 26-dic-2026)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"


def app_compilada(app: Path) -> None:
    """La abre como el Finder, sin programas de verdad, la mira 14 s y la cierra."""
    casa = Path(tempfile.mkdtemp())
    env = {k: v for k, v in os.environ.items() if not k.startswith(("RAWFLOW_", "QT_", "PYTHON"))} | {"RAWFLOW_SIN_APPS": "1", "RAWFLOW_SIN_ACTUALIZAR": "1"}
    salida = open(casa / "salida.txt", "w+", encoding="utf-8")
    p = subprocess.Popen([str(app / "Contents/MacOS/RawFlow")], env=env, stdout=salida, stderr=subprocess.STDOUT)
    time.sleep(14)
    viva = p.poll() is None
    subprocess.run(["screencapture", "-x", str(SAL / "app_compilada.png")], timeout=30)
    ps = subprocess.run(["ps", "-o", "%cpu=,rss=", "-p", str(p.pid)], capture_output=True, text=True).stdout.split()
    p.terminate()
    try:
        cod = p.wait(20)
    except subprocess.TimeoutExpired:
        p.kill()
        cod = "no se cerró en 20 s"
    salida.seek(0)
    dicho = salida.read()
    print(f"app compilada: viva a los 14 s: {viva} · procesador y memoria: {ps} · al cerrar: {cod}")
    print(dicho[-1500:])
    assert viva, "la app compilada se cerró sola"
    assert "Traceback" not in dicho and "Fatal Python error" not in dicho, dicho[-3000:]


if "--app" in sys.argv:
    app_compilada(Path(sys.argv[sys.argv.index("--app") + 1]).resolve())
    sys.exit()

sys.path.insert(0, str(RAIZ))
os.environ["RAWFLOW_SIN_APPS"], os.environ["RAWFLOW_INTERFAZ"], os.environ["RAWFLOW_SIN_ACTUALIZAR"] = "1", "nueva", "1"
fallos: list[str] = []


def _error(*a) -> None:                                   # (se dice en el acto: si el guion se cae, no llega a la lista del final)
    fallos.append("".join(traceback.format_exception(*a)))
    print("ERROR", fallos[-1], file=sys.stderr, flush=True)


sys.excepthook = _error
from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QImage, QKeyEvent, QRegion  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton, QScrollArea, QWidget  # noqa: E402

app = QApplication([])
assert app.platformName() == ("cocoa" if sys.platform == "darwin" else "offscreen"), app.platformName()
from rawflow import app as ra, core, isla_piezas as z, theme as T  # noqa: E402

T.set_motion_level("completas")
from rawflow import ux  # noqa: E402
app.setStyle("Fusion")                                    # (lo mismo que `app.main`: sin esto los botones salen con el dibujo del sistema)
app.setFont(ra.font(13))
app.setStyleSheet(T.QSS)
ux.install(app)
MUESTRAS = sorted(q for q in (RAIZ / "rawflow/fondo").rglob("*") if q.suffix.lower() in (".jpg", ".jpeg", ".webp", ".png"))[:9]
turno = [-1]


def abre(_ruta, lado=1500):
    turno[0] += 1
    return QImage(str(MUESTRAS[turno[0] % len(MUESTRAS)]))


z.abre = abre
print("letra:", z.familia(), "· Qt:", app.platformName(), "· muestras:", len(MUESTRAS), "· fotos con caras (OpenCV):", sum(z.busca_cara(QImage(str(q))) is not None for q in MUESTRAS))


def gira(s: float) -> None:
    t = time.monotonic()
    while time.monotonic() - t < s:
        app.processEvents()
        time.sleep(.002)


def foto(w, nombre: str) -> None:
    im = w.grab().toImage()
    im.save(str(SAL / f"{nombre}.png"))
    tonos = {im.pixel(x * im.width() // 40, y * im.height() // 24) for x in range(1, 40) for y in range(1, 24)}
    print(f"  {nombre:18} {im.width()}×{im.height()} · {len(tonos)} colores distintos")
    if len(tonos) < 5:
        fallos.append(f"{nombre}: sale casi vacía")


memoria = Path(tempfile.mkdtemp()) / "NIKON" / "DCIM"
memoria.mkdir(parents=True)
for i in range(24):
    q = memoria / f"DSC{i:04d}.NEF"
    q.write_bytes(b"x" * 6000)
    os.utime(q, (1_797_000_000 + 60 * i,) * 2)
w = ra.MainWindow()
w.btn_auto.setChecked(False)
w.setGeometry(QRect(40, 60, 1440, 860))
w.show()
gira(1.6)
i = w.isla
foto(w, "01_vacio")
w._add_dropped([memoria.parent])
fin = time.monotonic() + 15
while (i.modo != "listo" or not i._hay_foto()) and time.monotonic() < fin:
    gira(.1)
i.edit.setText("Ana y Luis")
i._escrito("Ana y Luis")
i.pulsa("tipo:Boda")
gira(1.6)
foto(w, "02_con_fotos")
assert i.modo == "listo" and i.e.n == 24, (i.modo, i.e.n)

cuadros: list[float] = []
pinta = i._capas
i._capas = lambda *a: (cuadros.append(time.perf_counter()), pinta(*a))[1]
for vista, nombre in (("pasos", "03_pasos"), ("prog", "04_programas"), ("inicio", "05_vuelta")):
    cuadros.clear()
    i.ve(vista)
    gira(1.3)
    ts = sorted(set(cuadros))
    huecos = [b - a for a, b in zip(ts, ts[1:]) if b - a > .002]
    print(f"a {vista}: {len(huecos) / max(.001, ts[-1] - ts[0]):.0f} cuadros por segundo, el hueco peor {max(huecos) * 1000:.0f} ms" if len(huecos) > 3 else f"a {vista}: sin medida")
    if len(huecos) <= 3:
        fallos.append(f"{vista}: no se mueve")
    foto(w, nombre)
i.pulsa("ir:ajustes")
gira(1.6)
foto(w.menu, "06_ajustes")


def repasa(v, nombre: str) -> None:
    """Una ventana: su foto, que quepa en la pantalla y que ningún botón se haya quedado cuadrado (Qt quita el redondeo si no cabe en su alto)."""
    foto(v, nombre)
    for sa in v.findChildren(QScrollArea):                 # (1-ene-2027) Ajustes › Pasos se salía por la derecha en una pantalla pequeña
        if sys.platform == "darwin" and sa.isVisible() and sa.widget() is not None and sa.widget().width() > sa.viewport().width() + 1:
            fallos.append(f"{nombre}: se corta por la derecha ({sa.widget().width()} en {sa.viewport().width()})")
    g, f = v.screen().availableGeometry(), v.frameGeometry()
    if v.isWindow() and sys.platform == "darwin" and (f.height() > g.height() or f.width() > g.width()):
        fallos.append(f"{nombre}: no cabe ({f.width()}×{f.height()} en {g.width()}×{g.height()})")
    for b in v.findChildren(QPushButton):
        if b.isVisible() and b.width() > 24:
            q = QImage(b.size(), QImage.Format.Format_ARGB32_Premultiplied)
            q.fill(0)
            b.render(q, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)      # (sobre nada: se ve lo que pinta él)
            if q.pixelColor(1, 1).alpha() > 200:
                fallos.append(f"{nombre}: el botón «{b.text() or b.objectName()}» sale cuadrado ({b.width()}×{b.height()})")


repasa(w.menu, "06_ajustes")
for pestana in ("pasos", "programas", "soporte"):
    w._menu_tab(pestana, False)
    gira(1.4)
    repasa(w.menu, f"07_{pestana}")
w.menu.hide()
gira(1.0)
if sys.platform == "darwin":                               # las ventanas que solo hay en el Mac
    from rawflow.ia_mac_dialog import IAMacDialog
    from rawflow.permissions_dialog import PermissionsDialog
    from rawflow.vm_dialog import InstallVMDialog
    for nombre, hace in (("08_permisos", lambda: PermissionsDialog(w)), ("08_ia_local", lambda: IAMacDialog(lambda *_: None, w)), ("08_maquina", lambda: InstallVMDialog(w.settings, w))):
        try:
            v = hace()
            t = time.monotonic()
            v.show()
            gira(3.0)
            while nombre == "08_permisos" and v.worker is not None and time.monotonic() - t < 60:
                gira(.2)
            repasa(v, nombre)
            if nombre == "08_permisos":                # (1-ene-2027) mira solo los permisos, sin pedir nada, y otra vez al volver de Ajustes
                print(f"    permisos mirados en {time.monotonic() - t:.1f} s: {v.cifra.text()} · faltan:", ", ".join(k for k, x in v.estado.items() if x is False) or "ninguno")
                if v.worker is not None or not v.estado:
                    fallos.append("08_permisos: no acaba de mirarlos")
                w.activateWindow()
                gira(1.0)
                veces = [0]
                run = v._run
                v._run = lambda pide: (veces.__setitem__(0, veces[0] + 1), run(pide))[1]
                v.raise_()
                v.activateWindow()
                gira(2.0)
                print("    al volver a ella, mira otra vez:", bool(veces[0]), "" if v.isActiveWindow() else "(macOS no le dio el foco)")
                if v.isActiveWindow() and not veces[0]:
                    fallos.append("08_permisos: al volver de Ajustes no mira otra vez")
            QApplication.sendEvent(v, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
            gira(.5)
            if v.isVisible():
                fallos.append(f"{nombre}: Esc no la cierra")
                v.hide()
        except Exception:  # noqa: BLE001
            fallos.append(nombre + ": " + traceback.format_exc()[-900:])

if sys.platform == "darwin":                               # (1-ene-2027) ¿cómo se llama de verdad esa sección en este macOS? Solo se enseña
    import platform
    from rawflow import permissions
    permissions._guide("Privacy_Accessibility")
    gira(5)
    subprocess.run(["screencapture", "-x", str(SAL / "08_ajustes_de_macos.png")], timeout=30)
    print("macOS", platform.mac_ver()[0], "· RawFlow la llama", permissions.section_names()["ax"], "· ventana:",
          subprocess.run(["osascript", "-e", 'tell application "System Events" to tell process "System Settings" to get name of window 1'], capture_output=True, text=True, timeout=30).stdout.strip())
    subprocess.run(["osascript", "-e", 'tell application "System Settings" to quit'], capture_output=True, timeout=30)
    gira(1)
from rawflow.ux_dialogos import ask  # noqa: E402


def mira_aviso() -> None:
    d = QApplication.activeModalWidget()
    if d is None:
        fallos.append("09_se_detuvo: no salió")
        return
    repasa(d, "09_se_detuvo")
    b = next((b for b in d.findChildren(QPushButton) if b.text() == "Reintentar"), None)
    b.click() if b is not None else d.reject()


QTimer.singleShot(1500, mira_aviso)                       # (1-ene-2027) «Reintentar», en el propio aviso
if not ask(w, "Se detuvo en el paso 4: Imagen AI", "Imagen no abrió «Nuevo proyecto».", yes="Reintentar", no="Cerrar", kind="error", detail="Lo ya hecho se queda.", extra=("Copiar reporte", lambda: None)):
    fallos.append("09_se_detuvo: «Reintentar» no contesta que sí")
gira(.6)
rs = w.runscreen
rs.mazo, rs.retrato = i.fotos_para_el_proceso(), i.retrato()
rs.open("Boda - 26 dic 2026 Ana y Luis", "24 fotos", 0)
gira(1.8)
TXT = ("Moviendo 24 fotos a «Original»…", "DxO procesando 24 fotos con CINEMA…", "Selección IA: separando 24 fotos en buenas y malas…", "Imagen AI editando 24 fotos en la nube…",
       "Retouch4me retocando 24 fotos con CINEMA…", "Luminar aplicando «CINEMA» a 24 fotos…", "CineSlide creando la presentación (tema 4 · Montón de fotos)…", "JPEGmini aligerando 24 fotos finales…")
for p, que in enumerate(TXT):
    if p:
        rs.set_step(p - 1, "done")
    rs.set_step(p, "run")
    for n in range(1, 13):
        rs.set_texts(que, f"{n} de 24 fotos")
        rs.set_step_frac(n / 24)
        rs.set_times(["2 min"] * 8, "9 min", "faltan 20 min", "termina ≈ 5:42 AM", (p + n / 24) / 8)
        gira(.2)
    foto(rs, f"1{p}_{('mover', 'dxo', 'seleccion', 'imagen', 'retouch', 'luminar', 'cineslide', 'jpegmini')[p]}")
rs.set_step(7, "done")
gira(1.0)
foto(rs, "18_terminando")
rs.finish(True, "¡Listo!", "24 fotos finales", lambda: None, hold=4, total=24, fotos=[str(q) for q in MUESTRAS[:7]])
gira(1.6)
foto(rs, "19_final")
gira(4.0)
w.shutdown()
w.close()
gira(.3)
for f in fallos:
    print("FALLO:", f)
print("fotos en", SAL, "·", "todo bien" if not fallos else f"{len(fallos)} fallos")
core.kill_pureraw_batches()
sys.stdout.flush()
os._exit(1 if fallos else 0)
