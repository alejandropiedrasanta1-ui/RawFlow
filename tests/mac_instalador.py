"""En un Mac de verdad (lo pasa .github/workflows/probar-mac.yml): «Instalar RawFlow.app», YA COMPILADO, instala, trae lo de antes, muda de disco, baja la
IA, repara lo dañado, se actualiza y se abre; y cada vez se mira que TODO quede en la carpeta elegida y nada fuera.
(28-dic-2026, el usuario: «que funcione en Mac… en una sola carpeta en el disco que seleccione»)   mac_instalador.py [--sin-ia]

El «disco externo» es una imagen APFS montada; RawFlow no las acepta como disco salvo con RAWFLOW_SIMULAR_DISCO. Toca Aplicaciones y la Biblioteca del
usuario: solo en un Mac de usar y tirar (con CI=true)."""
import json
import os
import plistlib
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import unquote

if sys.platform != "darwin" or os.environ.get("CI") != "true":
    sys.exit("solo en el Mac de GitHub")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
INST = RAIZ / "dist/Instalar RawFlow.app"
DENTRO = INST / "Contents/Resources/RawFlow.app"
SAL = Path("/tmp/diagnostico-mac/instalador")
SAL.mkdir(parents=True, exist_ok=True)
CASA, LIB, APPS = Path.home(), Path.home() / "Library/Application Support/RawFlow", Path("/Applications/RawFlow.app")
DISCO = Path("/Volumes/BODAS & XV")               # (30-dic-2026) un nombre de los que se ponen: con espacio y con «&»
IA = "--sin-ia" not in sys.argv
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("RAWFLOW_", "QT_", "PYTHON"))} | {"RAWFLOW_SIMULAR_DISCO": DISCO.name, "RAWFLOW_IA_SIN_REQUISITOS": "1"}


def corre(*a, **k) -> subprocess.CompletedProcess:
    return subprocess.run([str(x) for x in a], capture_output=True, text=True, **k)


def titulo(t: str) -> None:
    print(f"\n=== {t}", flush=True)


def foto(nombre: str) -> None:
    corre("screencapture", "-x", SAL / f"{nombre}.png", timeout=30)


def instala(en: Path, *mas: str, espera: int = 0) -> str:
    t = time.monotonic()
    p = subprocess.Popen([str(DENTRO / "Contents/MacOS/RawFlow"), "--instalador", "--en", str(en), *mas], env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    dicho = []
    for ln in p.stdout:
        dicho.append(ln)
        print("   ", ln.rstrip(), flush=True)
    cod, s = p.wait(), "".join(dicho)
    print(f"    → código {cod} en {time.monotonic() - t:.0f} s", flush=True)
    assert cod == espera, f"esperaba {espera} y salió {cod}"
    return s


def todo_dentro(d: Path, ia: bool) -> None:
    """Lo que tiene que haber en la carpeta, y nada de RawFlow fuera de ella."""
    app = d / "RawFlow.app"
    for x in ("RawFlow.casa", "Datos", "EVENTOS", "RawFlow.app/Contents/MacOS/RawFlow"):
        assert (d / x).exists(), f"falta {x}"
    sobra = [x.name for x in d.iterdir() if x.name not in ("RawFlow.casa", "RawFlow.app", "Datos", "EVENTOS", "Informes", ".DS_Store")]
    assert not sobra, f"sobra en la carpeta: {sobra}"
    assert corre("codesign", "--verify", "--deep", app).returncode == 0, "la firma no vale"
    assert "quarantine" not in corre("xattr", "-r", app).stdout, "sigue en cuarentena"
    fuera = [p for p in (LIB, APPS, CASA / "Applications/RawFlow.app", CASA / "RawFlow") if p.exists() and p != d]
    assert not fuera, f"queda fuera: {fuera}"
    # (31-dic-2026) lo demás con su nombre en la Biblioteca lo pone macOS él solo (preferencias de ventanas, estado guardado): se enseña, para saberlo
    print("    en la Biblioteca, de macOS: " + (", ".join(sorted(str(p.relative_to(CASA / "Library")) for p in (CASA / "Library").glob("*/*awflow*"))) or "nada"), flush=True)
    if ia:
        assert (d / "Datos/IA local/python/.listo").is_file() and len(list((d / "Datos/modelos").glob("models--*"))) == 4, list((d / "Datos/modelos").glob("*"))
    pl = plistlib.loads(subprocess.run(["defaults", "export", "com.apple.dock", "-"], capture_output=True).stdout)
    dock = [u for u in (unquote(x.get("tile-data", {}).get("file-data", {}).get("_CFURLString", "")) for x in pl.get("persistent-apps", [])) if "RawFlow.app" in u]
    assert dock == [f"file://{app}/"], f"el Dock no lleva a esta RawFlow, sino a {dock}"
    print(f"    todo en «{d}»: " + " · ".join(f"{x.name} {corre('du', '-sh', x).stdout.split()[0]}" for x in sorted(d.iterdir()) if x.is_dir()), flush=True)


def abierta(app: Path) -> list[int]:
    return [int(x.split(None, 1)[0]) for x in corre("ps", "-axo", "pid=,command=").stdout.splitlines() if x.split(None, 1)[1].startswith(str(app / "Contents/MacOS/RawFlow"))]


def main() -> None:
    from PySide6.QtCore import QSettings
    assert DENTRO.is_dir(), "no hay instalador compilado"
    titulo("0 · Como si hubiera una RawFlow de antes: en Aplicaciones, con sus datos en la Biblioteca y sus ajustes en las preferencias")
    shutil.rmtree(APPS, ignore_errors=True)
    corre("ditto", DENTRO, APPS)
    LIB.mkdir(parents=True, exist_ok=True)
    (LIB / "tiempos.csv").write_text("paso,s\nDxO,12\n", encoding="utf-8")
    (LIB / "modelos").mkdir(exist_ok=True)
    s = QSettings("RawFlow", "RawFlow")
    s.setValue("prueba_nube", "si")
    s.sync()

    titulo("1 · Carpetas que no valen: lo dice y no toca nada")
    for mala in ("/Applications/RawFlow", CASA / "Library/RawFlow", "/Volumes/NO ESTÁ/RawFlow", CASA / "Library/Mobile Documents/RawFlow"):
        instala(Path(mala), "--sin-ia", espera=2)
    assert APPS.is_dir() and LIB.is_dir()

    titulo("2 · En el disco del Mac, sin la IA: trae lo de la Biblioteca y los ajustes, y quita la de Aplicaciones")
    en_casa = CASA / "RawFlow"
    instala(en_casa, "--sin-ia")
    todo_dentro(en_casa, False)
    assert (en_casa / "Datos/tiempos.csv").is_file()
    assert QSettings(str(en_casa / "Datos/ajustes.ini"), QSettings.Format.IniFormat).value("prueba_nube") == "si", "no trajo los ajustes"
    ev = en_casa / "EVENTOS/ANA Y LUIS/1 RAW"
    ev.mkdir(parents=True)
    (ev / "a ñ.dng").write_bytes(os.urandom(3_000_000))
    huella = (ev / "a ñ.dng").read_bytes()

    titulo("3 · A un disco externo" + (", bajando la IA" if IA else ""))
    corre("hdiutil", "create", "-size", "40g", "-type", "SPARSE", "-fs", "APFS", "-volname", DISCO.name, "/tmp/disco")
    print("   ", corre("hdiutil", "attach", "/tmp/disco.sparseimage").stdout.strip().replace("\n", "\n    "))
    assert DISCO.is_dir()
    d = DISCO / "RawFlow"
    dicho = instala(d, *([] if IA else ["--sin-ia"]))
    todo_dentro(d, IA)
    if IA:                                               # (1-ene-2027) la IA, pieza a pieza: cada una avisa al acabar
        listas = [x.split()[-2] for x in dicho.splitlines() if x.endswith(" ✓")]
        print("    piezas:", listas)
        assert listas[0] == "Motor" and {"CLIP", "SigLIP2", "DINOv2"} <= set(listas) and len(listas) == len(set(listas)), listas
    assert (d / "EVENTOS/ANA Y LUIS/1 RAW/a ñ.dng").read_bytes() == huella, "la foto del evento no llegó igual"

    titulo("4 · La app, abierta desde ahí: escribe dentro, no fuera, y su disco no es una memoria de la cámara")
    e = {k: v for k, v in ENV.items() if k != "RAWFLOW_IA_SIN_REQUISITOS"} | {"RAWFLOW_SIN_ACTUALIZAR": "1"}
    p = subprocess.Popen([str(d / "RawFlow.app/Contents/MacOS/RawFlow")], env=e, stdout=open(SAL / "abierta.txt", "w"), stderr=subprocess.STDOUT)
    time.sleep(16)
    foto("abierta")
    viva = p.poll() is None
    p.terminate()
    try:
        p.wait(20)
    except subprocess.TimeoutExpired:
        p.kill()
    print("   ", (SAL / "abierta.txt").read_text()[-1200:])
    assert viva, "se cerró sola"
    print("    Datos:", sorted(x.name for x in (d / "Datos").iterdir()))
    assert not LIB.exists(), f"escribió fuera: {sorted(LIB.rglob('*'))[:9]}"
    ve = [corre(sys.executable, "-c", "from rawflow import core; print([x.mountpoint for x in core.list_drives()])", cwd=RAIZ,
                env=ENV | {"RAWFLOW_SIMULAR_USB": DISCO.name, "PYTHONPATH": str(RAIZ)} | x) for x in ({}, {"RAWFLOW_DATOS": str(d / "Datos")})]
    print("    sin RawFlow en él / con RawFlow en él:", [x.stdout.strip() for x in ve], ve[1].stderr.strip()[-600:])
    assert ve[1].returncode == 0 and DISCO.name in ve[0].stdout and DISCO.name not in ve[1].stdout, "su propio disco sale como memoria de la cámara"
    # (30-dic-2026, auditoría) el aviso que la abre al conectar una memoria, con ese nombre de disco: su archivo vale y macOS lo tiene puesto
    agente = CASA / "Library/LaunchAgents/com.rawflow.usb.plist"
    r = corre("plutil", "-lint", agente)
    print("   ", r.stdout.strip())
    guion = Path(corre("plutil", "-extract", "ProgramArguments.1", "raw", agente).stdout.strip())
    assert r.returncode == 0 and guion == d / "Datos/usb_check.sh" and corre("bash", "-n", guion).returncode == 0, guion
    assert corre("launchctl", "print", f"gui/{os.getuid()}/com.rawflow.usb").returncode == 0, "macOS no tiene puesto el aviso de la memoria"
    # …y la carpeta del evento, en una ventana del Finder centrada
    r = corre(sys.executable, "-c", f"from pathlib import Path; from rawflow import core; core.reveal_in_file_manager(Path({str(d / 'EVENTOS')!r}))", cwd=RAIZ, env=ENV | {"PYTHONPATH": str(RAIZ)})
    time.sleep(2)
    foto("finder")
    v = corre("osascript", "-e", 'tell application "Finder" to get {bounds of front Finder window, bounds of window of desktop}').stdout.strip()
    print("    ventana del Finder y escritorio:", v or "(macOS no deja preguntarlo)", r.stderr.strip()[-300:])
    if v:
        x0, _y0, x1, _y1, _a, _b, ancho, _alto = (int(x) for x in v.split(","))
        assert abs((x0 + x1) - ancho) <= 4 and abs((x1 - x0) - 1000) <= 4, f"la ventana del Finder no está centrada: {v}"

    if IA:
        titulo("5 · Un modelo dañado: el instalador, otra vez, lo encuentra y repone solo ese")
        peso = next((d / "Datos/modelos").glob("models--facebook--dinov2-small/snapshots/*/model.safetensors"))
        bien = peso.stat().st_size
        with open(peso, "r+b") as f:
            f.truncate(bien - 5000)
        r = corre(d / "RawFlow.app/Contents/MacOS/RawFlow", "--comprobar", env=ENV)
        assert r.returncode == 1 and "a medias o dañado" in r.stdout, r.stdout[-900:]
        instala(d)
        assert peso.stat().st_size == bien
        # …y de su tamaño, pero lleno de ceros por delante (un corte de luz): antes no se reponía nunca
        antes = {p: p.read_bytes() for p in (peso, peso.with_name("preprocessor_config.json")) if p.is_file()}
        for p, b in antes.items():
            p.write_bytes(b"\0" * min(4096, len(b)) + b[4096:])
        assert corre(d / "RawFlow.app/Contents/MacOS/RawFlow", "--comprobar", env=ENV).returncode == 1
        instala(d)
        assert all(p.read_bytes() == b for p, b in antes.items()), "no repuso lo dañado"
        todo_dentro(d, True)

    titulo("6 · La carpeta, movida a mano: al abrir se pone al día sola")
    otra = DISCO / "FOTOS 2027/RawFlow"
    otra.parent.mkdir()
    os.rename(d, otra)
    for a in (["--mudar"], ["--comprobar", *([] if IA else ["--sin-ia"])]):
        r = corre(otra / "RawFlow.app/Contents/MacOS/RawFlow", *a, env=ENV)
        print("   ", a, r.returncode, r.stdout.strip()[-900:])
        assert r.returncode == 0
    os.rename(otra, d)
    otra.parent.rmdir()
    corre(d / "RawFlow.app/Contents/MacOS/RawFlow", "--mudar", env=ENV)

    titulo("7 · Actualizar desde RawFlow: «Instalar RawFlow.app --actualizar», como la abre ella; cambia la app ahí mismo y la abre")
    ino = (d / "RawFlow.app").stat().st_ino
    corre("open", "-n", INST, "--args", "--actualizar", d / "RawFlow.app")
    for _ in range(90):
        time.sleep(1)
        if (d / "RawFlow.app").exists() and (d / "RawFlow.app").stat().st_ino != ino and abierta(d / "RawFlow.app"):
            break
    time.sleep(4)
    foto("actualizada")
    ab = abierta(d / "RawFlow.app")
    print("    abierta:", ab)
    assert ab and (d / "RawFlow.app").stat().st_ino != ino, "no se actualizó o no se abrió"
    for x in ab:
        os.kill(x, 15)
    time.sleep(3)
    todo_dentro(d, IA)

    titulo("8 · La ventana del instalador, abierta como el Finder")
    corre("open", "-n", INST)
    for i in range(3):
        time.sleep(6)
        foto(f"ventana{i}")
    v = [x for x in corre("ps", "-axo", "pid=,command=").stdout.splitlines() if "--instalador" in x and "RawFlow.app" in x and "instalar-rawflow." in x]
    print("   ", v)
    assert v, "la ventana del instalador no se quedó abierta"
    for x in v:
        subprocess.run(["kill", x.split()[0]])
    time.sleep(4)
    quedan = list(Path(os.environ.get("TMPDIR", "/tmp")).glob("instalar-rawflow.*"))
    assert not quedan, f"el instalador deja su copia: {quedan}"

    titulo("9 · Todo con la ventana, a golpe de tecla: del disco externo al del Mac")
    def tecla(n: int) -> None:
        corre("osascript", "-e", f'tell application "System Events" to key code {n}', timeout=30)
        time.sleep(1)
    e = {k: x for k, x in ENV.items() if k != "RAWFLOW_IA_SIN_REQUISITOS"}
    p = subprocess.Popen([str(DENTRO / "Contents/MacOS/RawFlow"), "--instalador"], env=e, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    time.sleep(8)
    foto("w1_discos")
    tecla(124)                                           # → el primer disco, el del Mac
    foto("w2_elegido")
    tecla(36)
    time.sleep(12)
    foto("w3_carpeta")
    tecla(36)
    t, n = time.monotonic(), 0
    hecho = en_casa / "Datos/comprobacion.log"
    era = (d / "Datos/comprobacion.log").stat().st_size
    while time.monotonic() - t < 900 and not (hecho.is_file() and hecho.stat().st_size > era):
        time.sleep(4)
        n += 1
        if n in (1, 3, 8):
            foto(f"w4_va{n}")
    print(f"    con la ventana, en {time.monotonic() - t:.0f} s")
    time.sleep(4)
    foto("w5_listo")
    assert p.poll() is None, "la ventana se cerró antes de poder leerla"
    # (2-ene-2027, «que deje en el Dock el programa instalado y se cierre el instalador»)
    try:
        cod = p.wait(timeout=40)
    except subprocess.TimeoutExpired:
        p.terminate()
        raise AssertionError("el instalador no se cierra solo al acabar bien") from None
    assert cod == 0, f"al cerrarse, código {cod}"
    time.sleep(3)
    foto("w6_cerrado_y_en_el_dock")
    todo_dentro(en_casa, IA)
    assert not d.exists(), f"queda en el disco externo: {list(d.iterdir())}"
    assert (en_casa / "EVENTOS/ANA Y LUIS/1 RAW/a ñ.dng").read_bytes() == huella
    d = en_casa

    titulo("Lo que dijo la última comprobación")
    print((d / "Datos/comprobacion.log").read_text(encoding="utf-8")[-1500:])
    print(json.dumps({"bien": True}))


try:
    main()
finally:
    for c in (DISCO / "RawFlow", CASA / "RawFlow"):
        for x in ("Datos/comprobacion.log", "Datos/instalacion.log", "Datos/ia_instalacion.log", "Datos/mudanza.log", "Datos/registro.log"):
            if (c / x).is_file():
                shutil.copy(c / x, SAL)
    corre("hdiutil", "detach", "-force", DISCO)
