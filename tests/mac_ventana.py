"""En un Mac de verdad (lo pasa .github/workflows/probar-mac.yml): la ventana de «Instalar RawFlow», dibujada por macOS y con sus discos de verdad.
Volver atrás, un disco que se conecta con ella abierta, un evento en marcha, un disco donde no cabe la IA, instalar ahí y «Reparar» una pieza dañada.
(1-ene-2027, el usuario: «mejora el instalador tanto en Mac como Windows»)   mac_ventana.py

La app que se copia es la YA COMPILADA (dist/). Toca la Biblioteca y el Dock: solo en un Mac de usar y tirar (con CI=true). Lo deja todo como estaba."""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

if sys.platform != "darwin" or os.environ.get("CI") != "true":
    sys.exit("solo en el Mac de GitHub")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
NOMBRE = "BODAS 2027"
DISCO, IMAGEN, LIB = Path("/Volumes") / NOMBRE, Path("/tmp/ventana.sparseimage"), Path.home() / "Library/Application Support/RawFlow"
SAL = Path("/tmp/diagnostico-mac/ventana")
SAL.mkdir(parents=True, exist_ok=True)
os.environ.update(RAWFLOW_APP_ORIGEN=str(RAIZ / "dist/Instalar RawFlow.app/Contents/Resources/RawFlow.app"), RAWFLOW_SIMULAR_DISCO=NOMBRE, RAWFLOW_IA_SIN_REQUISITOS="1")

if not Path(os.environ["RAWFLOW_APP_ORIGEN"]).is_dir():
    sys.exit("no hay instalador compilado")            # (1-ene-2027: esperaba media hora a una instalación que no podía empezar)

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])
assert app.platformName() == "cocoa", app.platformName()
from rawflow.mac import instalador as ins, instalador_ventana as V  # noqa: E402
from rawflow.ui.a_salvo import FALLOS  # noqa: E402

mal: list[str] = []


def ok(que: str, bien: object, dice: object = "") -> None:
    print(("  ✓ " if bien else "  ✗ ") + que + (f" · {dice}" if dice != "" and not bien else ""), flush=True)
    if not bien:
        mal.append(f"{que} · {dice}")


def gira(s: float) -> None:
    t = time.monotonic()
    while time.monotonic() - t < s:
        app.processEvents()
        time.sleep(.004)


def hasta(f, s: float) -> bool:
    t = time.monotonic()
    while time.monotonic() - t < s:
        gira(.1)
        if f():
            return True
    return False


def foto(nombre: str) -> int:
    """La escena, guardada. → cuántos tonos tiene (una en blanco, uno o dos)."""
    im = v.grab().toImage()
    im.save(str(SAL / f"{nombre}.png"))
    return len({im.pixel(x * im.width() // 60, y * im.height() // 40) for x in range(1, 60) for y in range(5, 40)})


def zonas() -> list[str]:
    return [i for i, _r, _a in v.zonas]


def tecla(k) -> None:
    QApplication.sendEvent(v, QKeyEvent(QEvent.Type.KeyPress, k, Qt.KeyboardModifier.NoModifier))


def corre(*a) -> str:
    r = subprocess.run([str(x) for x in a], capture_output=True, text=True)
    return (r.stdout + r.stderr).strip()


shutil.rmtree(LIB, ignore_errors=True)               # (lo que dejaron ahí las pruebas de antes, en este Mac de usar y tirar)
v = V.Ventana()
v.se_cierra = False                                  # (al acabar se cerraría sola: eso se mira al final)
V.coloca(v)
try:
    print("\n=== 1 · ¿Dónde?")
    v.show()
    v.raise_()
    v.empieza()
    ok("salen los discos", hasta(lambda: v.sabe and len(v.zonas) >= 2, 40), zonas())
    gira(1.5)
    ok("el del Mac, el primero y con sitio", v.discos and v.discos[0].raiz == "/" and v.discos[0].libre > 1, v.discos)
    print("   ", v.discos)
    ok("se ve", foto("1_donde") > 20)

    print("\n=== 2 · Elegir y volver atrás (se quedaba en blanco)")
    v._pulsa("disco0")
    ok("mira la carpeta y deja instalar", hasta(lambda: v.juicio is not None and "instala" in zonas(), 90), (v.juicio, zonas()))
    print("   ", v.juicio)
    gira(1)
    ok("se ve", foto("2_carpeta") > 20)
    tecla(Qt.Key.Key_Escape)
    gira(1.8)
    ok("vuelve a los discos, y se ven", v.escena == "discos" and "disco0" in zonas() and foto("2_de_vuelta") > 20, (v.escena, zonas()))

    print("\n=== 3 · Un disco que se conecta con el instalador abierto")
    print("   ", corre("hdiutil", "create", "-size", "12g", "-type", "SPARSE", "-fs", "APFS", "-volname", NOMBRE, IMAGEN.with_suffix(""))[-200:])
    corre("hdiutil", "attach", IMAGEN)
    i = lambda: next((n for n, d in enumerate(v.discos) if d.raiz == str(DISCO)), -1)      # noqa: E731
    ok("aparece solo", hasta(lambda: i() > 0 and f"disco{i()}" in zonas(), 25), v.discos)
    gira(1)
    foto("3_conectado")

    print("\n=== 4 · RawFlow, con un evento en marcha: no deja empezar; al acabar, sí")
    LIB.mkdir(parents=True, exist_ok=True)
    marca = LIB / "evento_en_marcha.json"
    marca.write_text(f'{{"evento": "Boda de prueba", "pid": {os.getpid()}}}', encoding="utf-8")
    v._pulsa(f"disco{i()}")
    ok("lo dice y no deja", hasta(lambda: v.juicio is not None and v._impide() and "vuelve" in zonas() and "instala" not in zonas(), 60), (v._impide(), zonas()))
    print("   ", v._impide())
    foto("4_con_evento")
    shutil.rmtree(LIB, ignore_errors=True)
    ok("acaba el evento, y se puede", hasta(lambda: "instala" in zonas(), 15), (v._impide(), zonas()))

    print("\n=== 5 · Ahí no cabe la IA: lo dice, y se instala sin ella")
    print("   ", v.juicio.aviso())
    ok("lo dice", v.juicio.no_cabe_ia > 0 and not v.juicio.con_ia and not v.juicio.no, v.juicio)
    foto("5_no_cabe_la_ia")
    chapas: set[str] = set()

    def chapa() -> bool:
        try:
            from AppKit import NSApplication
            chapas.add(str(NSApplication.sharedApplication().dockTile().badgeLabel() or ""))
        except Exception:  # noqa: BLE001  (sin pyobjc: se mira lo que se le pidió)
            chapas.add(str(v.chapa or ""))
        return v.escena in ("listo", "error")

    def instalada(nombre: str, pulsa) -> None:
        v.cosas = []
        pulsa()
        ok("empieza", hasta(lambda: v.escena == "instalando", 60), (v.escena, v._impide()))
        ok("acaba bien", hasta(chapa, 900) and v.escena == "listo", (v.escena, v.mensaje))
        gira(2.5)
        foto(nombre)
        print("   ", v.repaso(), "· queda:", v.queda or "nada", "· por arreglar:", v.arreglo or "nada")
        ok("nada dañado", v.cosas and not any(c[0] == "mal" for c in v.cosas), v.cosas)
        ok("nada que arreglar", not v.arreglo, v.arreglo)
    instalada("5_listo", lambda: v._pulsa("instala"))
    print("    en el icono del Dock:", sorted(chapas))
    ok("el avance se vio en el Dock, y se quita al acabar", len(chapas - {""}) > 2 and v.chapa == 0, chapas)
    d = DISCO / "RawFlow"
    ok("todo en su carpeta", sorted(x.name for x in d.iterdir() if x.name not in (".DS_Store", "Informes")) == ["Datos", "EVENTOS", "RawFlow.app", "RawFlow.casa"], [x.name for x in d.iterdir()])

    print("\n=== 6 · Una pieza de la app, dañada: «Reparar» la repone sin salir de la ventana")
    (d / "Datos/suyo.txt").write_text("suyo", encoding="utf-8")
    pieza = max((x for x in (d / "RawFlow.app/Contents").rglob("*.jpg") if x.is_file() and not x.is_symlink()), key=lambda x: x.stat().st_size)
    bueno = pieza.read_bytes()
    pieza.write_bytes(bytes(len(bueno)))
    dice = corre(d / "RawFlow.app/Contents/MacOS/RawFlow", "--comprobar", "--sin-ia")
    ok("se nota que está dañada", "le falta o le cambió algo" in dice, dice[-500:])
    v.arreglo = "repara"
    hasta(lambda: "repara" in zonas(), 5)
    foto("6_reparar")
    ok("sale el botón", "repara" in zonas(), zonas())
    instalada("6_reparada", lambda: v._pulsa("repara"))
    ok("la pieza, como era", pieza.read_bytes() == bueno)
    ok("y lo suyo, intacto", (d / "Datos/suyo.txt").read_text(encoding="utf-8") == "suyo")

    print("\n=== 7 · Se quita el disco, y las escenas que aquí no se han visto")
    v._vuelve()
    gira(1)
    corre("hdiutil", "detach", "-force", DISCO)
    ok("desaparece solo", hasta(lambda: i() < 0, 25), v.discos)
    v.reloj.stop()
    v.color, v.avance, v.detalle, v.baja_ia = 0, 47.0, "IA local · 9.9 GB de 21.3 GB · 24 MB/s · quedan unos 9 min", True
    v.piezas = {"Motor": [1, 1, 1.0], "CLIP": [1, 1, 4.0], "SigLIP2": [.6, .6, -9], "DINOv2": [0, 0, -9], "Gemma 4": [0, 0, -9]}
    for escena in ("instalando", "error"):
        v.mensaje = "El disco se desconectó a la mitad. No se perdió nada: conéctalo y prueba otra vez."
        V.foto(v, escena).save(str(SAL / f"7_{escena}.png"))
    ok("ningún fallo al dibujar", not FALLOS, FALLOS[:3])

    print("\n=== 8 · Acabó bien: se cierra sola; con algo por arreglar, no")
    v.cosas, v.queda, v.arreglo, v.en_dock, v.baja_ia, v.se_cierra = [("ok", "El programa", "entero")], "Falta traer algo.", "repara", True, False, True
    v.reloj.start()
    v._entra("listo")
    gira(v.CIERRA_S + 3)
    ok("con algo por arreglar se queda", v.isVisible() and not v.cerrada)
    v.queda, v.arreglo = "", ""
    v._entra("listo")
    gira(3)
    foto("8_se_cierra_sola")
    ok("y si no, se va", hasta(lambda: v.cerrada and not v.isVisible(), v.CIERRA_S + 4), (v._le_queda(), v.cerrada))
finally:
    v.escena = "listo"
    v.close()
    subprocess.run(["hdiutil", "detach", "-force", str(DISCO)], capture_output=True)
    IMAGEN.unlink(missing_ok=True)
    shutil.rmtree(LIB, ignore_errors=True)
print(f"\n{len(mal)} mal" + "".join("\n  ✗ " + x[:900] for x in mal))
sys.exit(bool(mal))
