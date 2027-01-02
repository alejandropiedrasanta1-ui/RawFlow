"""En un Mac de verdad (lo pasa .github/workflows/probar-mac.yml): el paso 6 entero, luminar_mac.run, contra un «Luminar Neo» de mentira hecho con AppKit
(tests/mac/LuminarFalso.swift): menús por Accesibilidad, ⌘⇧G en los selectores de macOS, OCR de la pantalla y clics de verdad. (26-dic-2026, «debe funcionar
en Mac todos los pasos»: escrito en la 4.62 sin un Mac, nunca se había ejecutado entero.)"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

if sys.platform != "darwin":
    sys.exit("solo en un Mac")
AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
for k in ("RAWFLOW_SIN_APPS",):
    os.environ.pop(k, None)
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter  # noqa: E402

app = QGuiApplication([])
from rawflow import core, imagen_ui, luminar_mac as lm  # noqa: E402

falta = imagen_ui.check_permissions()
print("permisos que faltan:", falta or "ninguno", flush=True)
if falta:
    print(f"::warning::este Mac de GitHub no deja probar Luminar: falta {falta}")
    sys.exit(0)
A = Path("/Applications/Luminar Neo.app")
if not (AQUI.parent / "tools/rfui").exists():                # (la compila build_mac.sh, si llega)
    subprocess.run(["swiftc", "-O", str(AQUI.parent / "tools/rfui.swift"), "-o", str(AQUI.parent / "tools/rfui")], check=True)
if not (A / "Contents/MacOS/Luminar Neo").exists():
    (A / "Contents/MacOS").mkdir(parents=True, exist_ok=True)
    (A / "Contents/Info.plist").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                                           '<plist version="1.0"><dict><key>CFBundleName</key><string>Luminar Neo</string><key>CFBundleExecutable</key><string>Luminar Neo</string>'
                                           "<key>CFBundleIdentifier</key><string>com.rawflow.luminar-falso</string><key>CFBundlePackageType</key><string>APPL</string>"
                                           "<key>NSHighResolutionCapable</key><true/></dict></plist>\n", encoding="utf-8")
    subprocess.run(["swiftc", "-O", "-o", str(A / "Contents/MacOS/Luminar Neo"), str(AQUI / "mac/LuminarFalso.swift")], check=True)
base = Path("/tmp/rawflow-luminar")
shutil.rmtree(base, ignore_errors=True)
ev = base / "Boda - 26 dic 2026 Ana y Luis"
src, out = ev / "Original/Retouch4me", ev / "Fotos finales"
src.mkdir(parents=True)
idas: list[str] = []                                         # (1-ene-2027) cada ⌘⇧G: si se repiten, es que el nombre de la carpeta no se lee en el selector
avisos: list[str] = []
act = imagen_ui.act
imagen_ui.act = lambda m: (avisos.append(m) if "no leo la ruta" in m else None, act(m))[1]
va = imagen_ui.Screen.goto_folder
imagen_ui.Screen.goto_folder = lambda self, p: (idas.append(Path(p).name), va(self, p))[1]
for i in range(1, 5):
    im = QImage(1500, 1000, QImage.Format.Format_RGB32)
    p = QPainter(im)
    g = QLinearGradient(0, 0, 1500, 1000)
    g.setColorAt(0, QColor.fromHsv(i * 70 % 360, 90, 240))
    g.setColorAt(1, QColor.fromHsv(i * 70 % 360, 160, 120))
    p.fillRect(0, 0, 1500, 1000, g)
    p.end()
    assert im.save(str(src / f"{i}.jpg"), "JPG", 94)
print("Luminar:", lm.informe(), flush=True)
ok, por_que = lm.available()
assert ok, por_que
t, fallo = time.monotonic(), None
try:
    n = lm.run(ev, src, out, lambda m: print(f"  {time.monotonic() - t:5.1f} s  {m}", flush=True))
    hechas = sorted(q.name for q in out.glob("*.jpg"))
    assert n == 4 and hechas == ["1.jpg", "2.jpg", "3.jpg", "4.jpg"], (n, hechas)
    bien, iguales = lm.changed(src, out)
    assert bien == 4, f"el preajuste no se aplicó a {iguales}"
    assert not lm._running(), "Luminar se quedó abierto"
    print(f"bien: el paso 6 entero en el Mac, 4 fotos en {time.monotonic() - t:.0f} s · carpetas: {idas}", flush=True)
    if avisos:
        print(f"::warning::la ruta no se lee en «Ir a la carpeta»: {avisos}", flush=True)
    if len(idas) != len(set(idas)):
        print(f"::warning::el nombre de la carpeta no se lee en el selector de macOS: {idas}", flush=True)
    # (1-ene-2027) otra vez, con lo que pasa de verdad: su último catálogo ya no está, y al salir pregunta si guarda
    (base / "falta").touch()
    (base / "pregunta").touch()
    ev2, t = base / "XV años - 2 ene 2027 María", time.monotonic()
    shutil.copytree(src, ev2 / "Original/Retouch4me")
    n = lm.run(ev2, ev2 / "Original/Retouch4me", ev2 / "Fotos finales", lambda m: print(f"  {time.monotonic() - t:5.1f} s  {m}", flush=True))
    assert n == 4 and lm.changed(src, ev2 / "Fotos finales")[0] == 4 and not (base / "falta").exists(), (n, sorted((ev2 / "Fotos finales").glob("*")))
    assert not lm._running(), "Luminar se quedó abierto"
    print(f"bien: también sin su catálogo y preguntando al salir, en {time.monotonic() - t:.0f} s", flush=True)
    # …y otra, perdiéndose ⌘⇧G (el selector se queda en la carpeta del evento anterior): una vez sí y otra no, y después todas. Puede pararse y decirlo; lo que
    # no puede es traer las fotos de otro evento ni escribir encima de ellas
    (base / "pregunta").unlink(missing_ok=True)
    antes = {q: q.read_bytes() for e in (ev, ev2) for q in sorted(e.rglob("*.jpg"))}
    teclas = imagen_ui.Screen.keys
    for dia, vez, pierde in ((3, "una de cada dos", lambda k: k % 2 == 0), (4, "todas", lambda k: True)):
        cuenta = [-1]

        def keys(self, key, mods="", pierde=pierde, cuenta=cuenta):
            if key == "g" and mods == "command,shift":
                cuenta[0] += 1
                if pierde(cuenta[0]):
                    return
            teclas(self, key, mods)
        ev3, t = base / f"XV años - {dia} ene 2027 Sofía", time.monotonic()
        suyas = ev3 / "Original/Retouch4me"
        suyas.mkdir(parents=True)
        for k, q in enumerate(sorted(src.glob("*.jpg")), 1):
            shutil.copy(q, suyas / f"s{k}.jpg")          # (con otros nombres: si trae las de otro evento, se nota)
        imagen_ui.Screen.keys = keys
        try:
            n = lm.run(ev3, suyas, ev3 / "Fotos finales", lambda m: print(f"  {time.monotonic() - t:5.1f} s  {m}", flush=True))
            que = f"salió, {n} fotos"
            assert sorted(q.name for q in (ev3 / "Fotos finales").glob("*.jpg")) == [f"s{k}.jpg" for k in range(1, 5)], "no son las de este evento"
        except AssertionError:
            raise
        except Exception as e:  # noqa: BLE001
            que = f"se paró y lo dijo: {e}"
        finally:
            imagen_ui.Screen.keys = teclas
        ahora = {q: q.read_bytes() for q in antes if q.exists()}
        assert ahora == antes, f"tocó las fotos de otro evento: {[q.name for q in antes if ahora.get(q) != antes[q]]}"
        assert sorted(suyas.glob("*")) == [suyas / f"s{k}.jpg" for k in range(1, 5)], "escribió en la carpeta de Retouch4me"
        print(f"bien: perdiéndose ⌘⇧G ({vez}), {que} · {time.monotonic() - t:.0f} s", flush=True)
except Exception as e:  # noqa: BLE001
    fallo = e
    print(f"::error::Luminar en el Mac: {type(e).__name__}: {e}", flush=True)
d = core.diag_dir()
Path("/tmp/diagnostico-mac").mkdir(exist_ok=True)
for q in sorted(d.glob("*")) if d.is_dir() else []:
    if q.is_file() and "luminar" in q.name:
        shutil.copy(q, "/tmp/diagnostico-mac")
        if q.suffix == ".txt" and fallo is not None:
            print(f"--- {q.name}\n{q.read_text(errors='replace')[:2500]}", flush=True)
sys.stdout.flush()
os._exit(1 if fallo else 0)
