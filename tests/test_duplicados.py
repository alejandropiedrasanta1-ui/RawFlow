"""Pruebas de casos duplicados (carpetas, archivos, proyectos). Se ejecutan con:

    .venv/bin/python tests/test_duplicados.py

Usan carpetas temporales: no tocan el Escritorio, las memorias ni las apps.
"""
from __future__ import annotations

import os as _os
_os.environ.setdefault("RAWFLOW_INTERFAZ", "antigua")      # (25-dic-2026) las de la pantalla miran la de siempre; la nueva tiene las suyas
_os.environ["RAWFLOW_SIN_APPS"] = "1"      # las pruebas NUNCA manejan ImagenAI, Bridge ni Retouch4me de verdad
_os.environ["RAWFLOW_ETIQUETAS"] = "0"     # (17-dic-2026) ni etiquetas en las finales de prueba
_os.environ["RAWFLOW_PARTES"] = "0"        # (23-dic-2026) ni nombres por partes: preguntaría a la IA local de verdad
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from rawflow import core  # noqa: E402

# (25-dic-2026) Las pruebas recogen lo suyo: cada tanda dejaba unas 60 carpetas en la temporal («tmp…», «rf_…»), y cada guion que importa
# este módulo, una más: 4.851 carpetas y varios GB en diez días.
_HECHAS: list[str] = []
_mkdtemp = tempfile.mkdtemp


def _apunta(suffix=None, prefix=None, dir=None):  # noqa: A002
    _HECHAS.append(_mkdtemp(suffix, prefix or "rawflow-pruebas-", dir))
    return _HECHAS[-1]


tempfile.mkdtemp = _apunta


def recoge(dias: float = 1.0, segundos: float = 20.0) -> None:
    """Fuera las carpetas temporales de esta tanda y las que dejara otra que se cortó (de hace más de `dias`)."""
    for d in [*_HECHAS, str(core.TEST_DIR)]:
        shutil.rmtree(d, ignore_errors=True)
    antes, hasta = time.time() - dias * 86400, time.monotonic() + segundos
    with os.scandir(tempfile.gettempdir()) as it:
        for e in it:
            try:
                if (re.match(r"(?i)rawflow-pruebas-|rf_[a-z]+_", e.name) and e.is_dir(follow_symlinks=False)
                        and e.stat(follow_symlinks=False).st_mtime < antes):
                    shutil.rmtree(e.path, ignore_errors=True)
            except OSError:
                pass
            if time.monotonic() > hasta:
                break


TMP = Path(tempfile.mkdtemp())
from rawflow import imagen_ui as _iu  # noqa: E402
_iu._ACT = TMP / "acciones.log"        # las pruebas no escriben en el registro de acciones de verdad
RESULTS = []


def caso(fn):
    RESULTS.append(fn)
    return fn


def caso_antigua(fn):
    """Mira cómo está hecha la interfaz antigua: en la tanda de la nueva (RAWFLOW_INTERFAZ=nueva) no se pasa."""
    return fn if os.environ.get("RAWFLOW_INTERFAZ") == "nueva" else caso(fn)


def h(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def write(p: Path, data: bytes) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def raw(card: Path, name: str, seed: int, size: int = 4096) -> core.RawFile:
    """Un «RAW» de prueba: contenido distinto según la semilla, mismo tamaño si se pide."""
    data = bytes((seed * 31 + i) % 251 for i in range(size))
    p = write(card / "DCIM" / name, data)
    st = p.stat()
    return core.RawFile(path=str(p), size=st.st_size, mtime=st.st_mtime, drive=str(card))


def dngs_de(ev: Path) -> list:
    """Los DNG del evento: en «Original/DNGs» mientras se trabaja y, al acabar, sueltos en «Original» con su nombre."""
    return [*(ev / core.OUTPUT_SUBFOLDER).glob("*.dng"), *(ev / core.RAW_SUBFOLDER).glob("*.dng")]


def entregadas(ev: Path) -> Path:
    """Dónde están las fotos finales: la de siempre o, si ese paso ya se limpió, «Fotos finales»."""
    return next((d for d in (ev / core.LUMINAR_SUBFOLDER, ev / core.FINAL_SUBFOLDER) if any(d.glob("*.jpg"))), ev / core.LUMINAR_SUBFOLDER)


def fin_dir(ev: Path, off=()) -> Path:
    """Donde quedan las fotos de Retouch4me tras el evento: «Original/Retouch4me» si después va Luminar (Windows);
    en el Mac (no hay Luminar) o con Luminar apagado, directamente «Fotos finales» (pipeline.retouch_dir)."""
    from rawflow import pipeline
    return pipeline.retouch_dir(Path(ev), off)


def fresh(name: str) -> Path:
    d = TMP / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    return d


# ---------------------------------------------------------------- carpetas de evento
@caso
def carpeta_evento_duplicada():
    base = fresh("eventos")
    a = core.unique_folder(base / "20 nov 2026")
    assert a.name == "20 nov 2026"
    a.mkdir()
    b = core.unique_folder(base / "20 nov 2026")
    assert b.name == "20 nov 2026 2", b
    b.mkdir()
    (base / "20 nov 2026 3").mkdir()                      # hueco ocupado a mano
    c = core.unique_folder(base / "20 nov 2026")
    assert c.name == "20 nov 2026 4", c


@caso
def nombre_evento_con_signos():
    for bad in ("Boda/Ana:Luis", "  boda  ana  ", "fin."):
        n = core.clean_name(bad)
        assert "/" not in n and ":" not in n and n == n.strip(" ."), (bad, n)


# ---------------------------------------------------------------- archivos repetidos al copiar
@caso
def dos_camaras_mismo_nombre_y_mismo_tamano():
    """El caso peligroso: DSC00001.ARW en dos memorias, distintas fotos, MISMO tamaño (RAW sin comprimir)."""
    c1, c2, dest = fresh("cam1"), fresh("cam2"), fresh("orig1")
    f1, f2 = raw(c1, "DSC00001.ARW", 1), raw(c2, "DSC00001.ARW", 2)
    h1, h2 = h(Path(f1.path)), h(Path(f2.path))
    assert h1 != h2 and f1.size == f2.size
    st = core.move_files_parallel([f1, f2], dest)
    got = sorted(dest.iterdir())
    assert st.failed == 0 and st.copied == 2, (st.copied, st.skipped, st.errors)
    assert sorted(h(p) for p in got) == sorted([h1, h2]), "se perdió una foto"
    assert not Path(f1.path).exists() and not Path(f2.path).exists()      # se borraron de la memoria…
    assert len(got) == 2                                                  # …porque las dos están copiadas


@caso
def misma_memoria_otra_vez():
    """Volver a meter la misma memoria: las fotos idénticas no se duplican."""
    c1, dest = fresh("cam3"), fresh("orig2")
    f = raw(c1, "DSC00002.ARW", 5)
    data = Path(f.path).read_bytes()
    core.move_files_parallel([f], dest)
    f_again = raw(c1, "DSC00002.ARW", 5)                  # la misma foto otra vez
    assert Path(f_again.path).read_bytes() == data
    st = core.move_files_parallel([f_again], dest)
    assert st.skipped == 1 and st.copied == 0
    assert [p.name for p in dest.iterdir()] == ["DSC00002.ARW"]


@caso
def mismo_nombre_base_otra_extension():
    """DSC0001.ARW (Sony) y DSC0001.CR3 (Canon): DxO e Imagen usan el nombre base → no pueden coincidir."""
    c1, c2, dest = fresh("sony"), fresh("canon"), fresh("orig3")
    st = core.move_files_parallel([raw(c1, "DSC0001.ARW", 7), raw(c2, "DSC0001.CR3", 8)], dest)
    stems = [p.stem.lower() for p in dest.iterdir()]
    assert st.copied == 2 and len(set(stems)) == 2, stems


@caso
def mayusculas_minusculas():
    c1, c2, dest = fresh("m1"), fresh("m2"), fresh("orig4")
    st = core.move_files_parallel([raw(c1, "dsc0009.arw", 9), raw(c2, "DSC0009.ARW", 10)], dest)
    assert st.copied == 2 and len({p.stem.lower() for p in dest.iterdir()}) == 2


@caso
def muchas_repetidas_en_paralelo():
    """3 memorias a la vez con los mismos 20 nombres: 60 fotos distintas, ninguna se pierde."""
    cards = [fresh(f"par{i}") for i in range(3)]
    dest = fresh("orig5")
    files = [raw(c, f"IMG_{k:04d}.CR3", i * 100 + k) for i, c in enumerate(cards) for k in range(20)]
    hashes = sorted(h(Path(f.path)) for f in files)
    st = core.move_files_parallel(files, dest)
    assert st.copied == 60 and st.failed == 0, (st.copied, st.errors[:3])
    assert sorted(h(p) for p in dest.iterdir()) == hashes
    assert len({p.stem.lower() for p in dest.iterdir()}) == 60


@caso
def ya_existia_un_sufijo():
    """Si ya hay DSC1.ARW y DSC1_1.ARW, la siguiente distinta es DSC1_2.ARW."""
    c, dest = fresh("suf"), fresh("orig6")
    write(dest / "DSC1.ARW", b"a" * 100)
    write(dest / "DSC1_1.ARW", b"b" * 100)
    st = core.move_files_parallel([raw(c, "DSC1.ARW", 3, size=100)], dest)
    assert st.copied == 1 and (dest / "DSC1_2.ARW").exists()


# ---------------------------------------------------------------- DNG / JPEG
@caso
def dng_pendientes_con_sufijos():
    ev = fresh("ev_dng")
    for n in ("A.ARW", "A_1.ARW", "B.CR3"):
        write(ev / core.RAW_SUBFOLDER / n, b"x")
    write(ev / core.OUTPUT_SUBFOLDER / "A-DxO_DeepPRIME XD3.dng", _mini_dng())
    pend = sorted(Path(p).name for p in core.pending_raws(ev))
    assert pend == ["A_1.ARW", "B.CR3"], pend


def _mini_dng(n_data: int = 5000) -> bytes:
    """TIFF/DNG mínimo: cabecera + 1 IFD con StripOffsets/StripByteCounts + datos."""
    import struct
    data_off = 8 + 2 + 2 * 12 + 4
    ifd = struct.pack("<H", 2)
    ifd += struct.pack("<HHII", 273, 4, 1, data_off)        # StripOffsets
    ifd += struct.pack("<HHII", 279, 4, 1, n_data)          # StripByteCounts
    ifd += struct.pack("<I", 0)
    return b"II" + struct.pack("<HI", 42, 8) + ifd + bytes(n_data)


@caso
def dng_cortado_no_cuenta():
    """DxO cerrado a mitad: el DNG a medias no cuenta como hecho y se borra para rehacerlo."""
    out = fresh("dng_cut")
    full = _mini_dng()
    write(out / "A-DxO_DeepPRIME XD3.dng", full)
    write(out / "B-DxO_DeepPRIME XD3.dng", full[: len(full) - 1500])       # cortado
    assert core.dng_complete(out / "A-DxO_DeepPRIME XD3.dng")
    assert not core.dng_complete(out / "B-DxO_DeepPRIME XD3.dng")
    assert core.processed_stems(out) == {"a"}
    assert core.remove_broken_dngs(out) == ["B-DxO_DeepPRIME XD3.dng"]
    assert [p.name for p in out.iterdir()] == ["A-DxO_DeepPRIME XD3.dng"]


@caso
def exportaciones_de_bridge_repetidas():
    from rawflow.imagen_ui import clean_exports
    out = fresh("bridge")
    write(out / "DSC1.jpg", b"viejo")                                   # de un intento anterior
    write(out / "DSC1-DxO_DeepPRIME XD3.jpg", b"nuevo")
    write(out / "DSC2-DxO_DeepPRIME XD3.jpg", b"dos")
    n = clean_exports(out)
    names = sorted(p.name for p in out.iterdir())
    assert names == ["DSC1.jpg", "DSC2.jpg"] and n == 2, names
    assert (out / "DSC1.jpg").read_bytes() == b"nuevo"


@caso
def numeracion_final_sin_pisar():
    from rawflow.pipeline import Pipeline
    ev = fresh("ev_num")
    fin = ev / core.FINAL_SUBFOLDER
    for i, n in enumerate(("C.jpg", "2.jpg", "A.jpg")):                 # un nombre ya es un número
        write(fin / n, n.encode())
        write(ev / core.RAW_SUBFOLDER / (Path(n).stem + ".ARW"), b"r")
        os.utime(ev / core.RAW_SUBFOLDER / (Path(n).stem + ".ARW"), (1000 + i, 1000 + i))
    pl = Pipeline.__new__(Pipeline)
    pl.ev_dir = ev

    class _S:
        def emit(self, *_):
            pass
    pl.detail = _S()
    Pipeline._number_finals(pl, fin)
    names = sorted(p.name for p in fin.iterdir())
    assert names == ["1.jpg", "2.jpg", "3.jpg"], names
    assert sorted(p.read_bytes() for p in fin.iterdir()) == sorted([b"C.jpg", b"2.jpg", b"A.jpg"])
    assert (fin / "1.jpg").read_bytes() == b"C.jpg"                       # orden de captura


# ---------------------------------------------------------------- proyectos de Imagen / Retouch4me
@caso
def proyecto_imagen_nombre_libre():
    from rawflow import imagen_win as iw
    antes, iw.HIST = iw.HIST, TMP / "hist.txt"
    try:
        iw.HIST.write_text("20 nov 2026 n2\n")
        visibles = ["Proyectos", "20 nov 2026", "Boda Ana", "20 nov 2026 n3"]
        assert iw.free_name("20 nov 2026", visibles) == "20 nov 2026 n4"
        assert iw.free_name("Boda Luis", visibles) == "Boda Luis"
        assert iw.free_name("Boda Ana", ["Boda Ana", "boda  ana n2"]) == "Boda Ana n3"
        # «20 nov 2026 2» (evento repetido) no es lo mismo que «20 nov 2026 n2» (proyecto repetido)
        assert iw.free_name("20 nov 2026 2", ["20 nov 2026 n2", "20 nov 2026"]) == "20 nov 2026 2"
    finally:
        iw.HIST = antes


@caso
def proyecto_imagen_no_confundir():
    """Buscando «20 nov 2026 #2» nunca debe devolver la fila del proyecto viejo «20 nov 2026» (en la pantalla del Mac)."""
    from rawflow import imagen_win as iw
    from rawflow.pasos import imagen_mac
    m = object.__new__(imagen_mac.Manos)
    m.rect = (0.0, 29.0, 1280.0, 803.0)
    rows = [{"t": "20 nov 2026", "x": 130, "y": 400, "w": 100, "h": 14},          # viejo, más abajo
            {"t": "20 nov 2026 #2", "x": 130, "y": 300, "w": 120, "h": 14},       # nuevo, arriba
            {"t": "Boda", "x": 130, "y": 200, "w": 50, "h": 14}]
    assert iw._row(m, "20 nov 2026 #2", rows)["y"] == 300
    assert iw._row(m, "20 nov 2026", rows)["y"] == 400               # el exacto, no el «#2»
    # nunca un parecido: «20 nov 2026» (u otro) no cuenta como «20 nov 2026 3 #2»
    otros = [{"t": "20 nov 2026", "x": 130, "y": 300, "w": 100, "h": 14},
             {"t": "20 nov 2026 3", "x": 130, "y": 340, "w": 100, "h": 14}]
    assert iw._row(m, "20 nov 2026 3 #2", otros) is None
    # nombre largo recortado por Imagen con «…»
    largo = [{"t": "Boda de Ana y Luis en la Hacienda…", "x": 130, "y": 320, "w": 200, "h": 14}]
    assert iw._row(m, "Boda de Ana y Luis en la Hacienda San Miguel", largo)["y"] == 320


@caso
def ningun_qobject_tapa_metodos_de_qt():
    """Un atributo con el nombre de un método de Qt (p. ej. «event») rompe las señales en silencio."""
    import inspect
    from PySide6.QtCore import QObject
    from rawflow import app, inputlock, pipeline, runscreen, overlays
    import re as _re
    bad = []
    for mod in (app, inputlock, pipeline, runscreen, overlays):
        for name, cls in inspect.getmembers(mod, inspect.isclass):
            if not issubclass(cls, QObject) or cls.__module__ != mod.__name__:
                continue
            reserved = {n for b in cls.__mro__ if b.__module__.startswith("PySide6")
                        for n in dir(b) if not n.startswith("_")}
            for attr in set(_re.findall(r"self\.([A-Za-z_]\w*)\s*(?:,[^=\n]*)?=(?!=)", inspect.getsource(cls))):
                if attr in reserved and attr not in cls.__dict__:
                    bad.append(f"{name}.{attr}")
    assert not bad, bad


@caso
def limpieza_al_terminar():
    """Evento terminado: no quedan marcas internas ni temporales, y las fotos siguen todas."""
    from rawflow.pipeline import Pipeline
    ev = fresh("ev_fin")
    d = ev / core.OUTPUT_SUBFOLDER
    write(d / "A-DxO_DeepPRIME XD3.dng", _mini_dng())
    write(d / ".rawflow_imagen_ok", b"x")
    write(d / ".rawflow_imagen_proyecto", b"20 nov 2026")
    write(ev / ".presentacion-123" / "x.mp4", b"v")
    write(ev / core.FINAL_SUBFOLDER / "1.jpg", b"j")
    write(ev / core.FINAL_SUBFOLDER / "2.jpg.part", b"p")
    pl = Pipeline.__new__(Pipeline)
    pl.ev_dir = ev
    Pipeline._clean_traces(pl)
    left = sorted(p.relative_to(ev).as_posix() for p in ev.rglob("*") if p.is_file())
    assert left == sorted([f"{core.OUTPUT_SUBFOLDER}/A-DxO_DeepPRIME XD3.dng", f"{core.FINAL_SUBFOLDER}/1.jpg"]), left


@caso
def funciona_en_windows():
    """Con SYSTEM=Windows ninguna parte exclusiva de Mac debe romper (se omite o se salta)."""
    import importlib
    from rawflow import pipeline as P, inputlock, overlays
    old = core.SYSTEM
    try:
        core.SYSTEM = "Windows"
        importlib.reload(P)
        aw = P.full_speed()                     # 26-nov-2026: en Windows mantiene la pantalla encendida (y se quita)
        assert aw is None or hasattr(aw, "terminate")
        if aw is not None:
            aw.terminate()
        P.stage_manager(False); P.restore_stage_manager(); P.quit_other_apps(); P.prelaunch("X")
        # Escucha de «Esc ×3» (ya no bloquea teclado ni ratón): en Windows va por rawflow.winlock (o RawFlow.exe
        # --escuchar), nunca por rfui (Mac). El proceso se SIMULA: no hace falta poner un gancho de teclado de verdad
        # en el equipo de quien pasa las pruebas.
        import io
        lanzados = []

        class _Bloqueo:
            def __init__(self, cmd, *a, **k):
                lanzados.append([str(x) for x in cmd])
                self.stdin, self.stdout = io.StringIO(), io.StringIO("ERROR simulado en la prueba\n")

            def poll(self):
                return 0

            def terminate(self):
                pass

            def kill(self):
                pass

            def wait(self, *a, **k):
                return 0
        popen = inputlock.subprocess.Popen
        inputlock.subprocess.Popen = _Bloqueo
        try:
            assert inputlock.InputLock().listen() is False     # sin «LISTENING» del proceso: no hay escucha
            # y un ayudante que dijera «BLOCKING» (el bloqueo de antes) JAMÁS se acepta: nada debe bloquear
            _Bloqueo.__init__ = lambda self, cmd, *a, **k: (lanzados.append([str(x) for x in cmd]), setattr(
                self, "stdin", io.StringIO()), setattr(self, "stdout", io.StringIO("BLOCKING hook\n")))[0]
            assert inputlock.InputLock().listen() is False
        finally:
            inputlock.subprocess.Popen = popen
        assert len(lanzados) == 2 and not any("rfui" in x.lower() for x in lanzados[0]), lanzados
        assert lanzados[0][-2:] == ["-m", "rawflow.winlock"] or lanzados[0][-1] == "--escuchar", lanzados
        assert not any("block" in x.lower() or "bloqueo" in x.lower() for c in lanzados for x in c), lanzados
        import subprocess
        real = subprocess.run
        subprocess.run = lambda cmd, *a, **k: (_ for _ in ()).throw(FileNotFoundError(cmd[0])) \
            if cmd[0] in ("pgrep", "pkill", "osascript", "defaults") else real(cmd, *a, **k)
        try:
            P._running("PureRAWv6")                  # no debe usar pgrep en Windows
            P.Pipeline._reset_app(P.Pipeline.__new__(P.Pipeline), 3)
        except FileNotFoundError as e:
            raise AssertionError(f"usa {e} en Windows")
        except Exception:  # noqa: BLE001
            pass                                     # tasklist no existe en Mac: da igual aquí
        finally:
            subprocess.run = real
        from rawflow import timing
        assert len(timing.Estimator().estimate(10, 10 * 50_000_000)) == 8          # (4-dic-2026: + JPEGmini)
    finally:
        core.SYSTEM = old
        importlib.reload(P)


@caso
def contar_fotos_del_proyecto():
    """La columna «Fotos» de Imagen leída por OCR (a veces lee «З» cirílica en vez de 3), con sus títulos donde estén; la fecha de al lado, partida, no es un número de fotos."""
    from rawflow import imagen_win as iw
    from rawflow.pasos import imagen_mac
    for w, h in ((1280, 803), (1512, 944), (1920, 1051), (2560, 1411)):
        m = object.__new__(imagen_mac.Manos)
        m.rect = (0.0, 29.0, float(w), float(h))
        c = lambda t, f, y, an=40: {"t": t, "x": f * w, "y": y, "w": an, "h": 14}                                         # noqa: E731
        titulos = [c("Nombre del proyecto", .10, 166), c("Perfil", .36, 166), c("Estado", .62, 166), c("Fotos", .735, 166), c("Fecha", .785, 166)]
        fila = [c("20 nov 2026 3 #3", .10, 300), c("• Lista para revisión", .62, 300, 120), c("З", .736, 301, 8), c("20", .785, 300, 12), c("nov 2026", .80, 300)]
        fila.append({"t": "Revisa ediciones v", "x": w - 233.0, "y": 300, "w": 110, "h": 14})
        st, n, botones = iw._row_parts(m, fila[0], titulos + fila)
        assert (st, n) == ("• Lista para revisión", 3) and "Revisa ediciones v" in [b["t"] for b in botones], (w, st, n, botones)
        assert iw._row_parts(m, fila[0], [t for t in titulos if t["t"] not in ("Fotos", "Estado")] + fila)[:2] == (st, n)      # dos títulos sin leer: donde estaban
        assert iw._row_parts(m, fila[0], titulos + fila[:2])[1] is None


@caso
def retouch_reanuda_sin_repetir():
    """Retouch4me reintentado: las que ya están en «Original/Retouch4me» no se vuelven a retocar."""
    from rawflow import arams_ui
    if core.SYSTEM != "Darwin" or not arams_ui.APP_PATH.exists():
        return                                   # necesita Retouch4me Arams instalado (en GitHub no lo está)

    src, dest = fresh("ret_src"), fresh("ret_dst")
    for n in ("A.jpg", "B.jpg", "C.jpg"):
        write(src / n, b"x" * 200_000)
    write(dest / "A.jpg", b"y" * 200_000)                                      # ya retocada
    from rawflow import carpeta
    stage = carpeta.datos() / "retouch"
    calls = {}
    orig = arams_ui.check_permissions
    arams_ui.check_permissions = lambda: "PRUEBA"                              # cortar antes de abrir Arams
    try:
        arams_ui.retouch(src, "Prueba", lambda m: calls.setdefault("log", m), dest=dest)
    except arams_ui.UIError as e:
        assert "PRUEBA" in str(e)
    finally:
        arams_ui.check_permissions = orig
    staged = sorted(p.name for p in (stage / "Prueba").glob("*.jpg"))
    shutil.rmtree(stage, ignore_errors=True)
    assert staged == ["B.jpg", "C.jpg"], staged


# ---------------------------------------------------------------- Retouch4me: motor directo (sin ventana)
_CINEMA = {"name": "CINEMA", "overrides": None, "editMode": "all", "customLut": None, "preset": [
    {"id": "Color Correction", "params": {"Color Correction Mode": "None", "Exposure": 0}, "selected": False},
    {"id": "Heal", "params": {"Scale": 0, "Alpha1": 58, "Alpha2": 0, "mask_skin": False}, "selected": True},
    {"id": "Dodge Burn", "params": {"Scale": 0, "Alpha1": 20, "Alpha2": 0, "mask_skin": False}, "selected": True},
    {"id": "Mattifier", "params": {"Scale": 0, "Alpha1": 10, "mask_skin": False}, "selected": True},
    {"id": "Skin Tone", "params": {"Scale": 0, "Alpha1": 100, "mask_skin": False}, "selected": False},
    {"id": "Portrait Volumes", "params": {"Scale": 0, "Alpha1": 30, "mask_skin": False}, "selected": True},
    {"id": "Eye Vessels", "params": {"Scale": 0, "Alpha1": 100, "mask_eyes": True}, "selected": False},
    {"id": "Stray Hairs", "params": {"Alpha1": 100}, "selected": True},
]}
_PL = "/Library/Application Support/Adobe/Plug-Ins/CC/Retouch4me "
_SPLIT = {"intensityGenderMale": 0, "intensityGenderFemale": 0, "intensityRest": 1}
_M = {"mask_skin": False, "mask_not_skin": False, "mask_eyes": False, "mask_not_eyes": False}
# lo que Arams 1.10.5 mandó de verdad a su motor con CINEMA (registro de Arams, 20-nov-2026 11:12:22)
_ARAMS_CHAIN = [
    {"id": "Heal", "User Params": {"Scale": 0, "Alpha1": 0.58, "Alpha2": 0, **_M, "moles": 0, "process_image": True,
                                   "splitProcessing": _SPLIT, "metadata": {"faces": []}}, "path": _PL + "Heal.plugin"},
    {"id": "Stray Hairs", "User Params": {"Alpha1": 1, **_M, "process_image": True, "splitProcessing": _SPLIT,
                                          "metadata": {"faces": []}}, "path": _PL + "Stray Hairs.plugin"},
    {"id": "Mattifier", "User Params": {"Scale": 0, "Alpha1": 0.1, **_M, "process_image": True,
                                        "splitProcessing": _SPLIT, "metadata": {"faces": []}},
     "path": _PL + "Mattifier.plugin"},
    {"id": "Dodge Burn", "User Params": {"Scale": 0, "Alpha1": 0.2, "Alpha2": 0, **_M, "process_image": True,
                                         "splitProcessing": _SPLIT, "metadata": {"faces": []}},
     "path": _PL + "Dodge Burn.plugin"},
    {"id": "Portrait Volumes", "User Params": {"Scale": 0, "Alpha1": 0.3, **_M, "process_image": True,
                                               "splitProcessing": _SPLIT, "metadata": {"faces": []}},
     "path": _PL + "Portrait Volumes.plugin"},
]
_INSTALLED = {k: Path(_PL + k + ".plugin") for k in ("Heal", "Stray Hairs", "Mattifier", "Dodge Burn",
                                                     "Portrait Volumes")}
_SETTINGS = {"faceAutoSearchEnabled": "0", "enableExpertSettings": "0", "useCloudProcessing": "false"}


@caso
def seleccion_fallida_desenfocada():
    """Sin caras y casi sin nitidez frente al evento (boda 14 nov: bokeh total, movida) → fallida; una foto blanda
    pero con algo nítido (el gato, a 0,13 de la mediana) o con una cara, NO; con pocas fotos no se aplica."""
    from rawflow import seleccion as S

    def fila(n, nit, caras=()):
        return {"foto": f"F{n:04d}.ARW", "t": n * 60.0, "caras": list(caras), "personas": len(caras), "lum": 80,
                "negro": 5, "quemado": 0, "desv": 50, "nit": nit}
    rows = [fila(i, 260 + i) for i in range(40)]
    rows[5]["nit"] = 4                                              # desenfocada del todo, sin caras
    rows[9]["nit"] = 36                                             # blanda pero buena (0,13 de la mediana)
    rows[12]["nit"] = 3
    rows[12]["caras"] = [{"x": 0.4, "y": 0.4, "w": 0.1, "h": 0.15, "ojoI": 0.3, "ojoD": 0.3, "px": 200, "nit": 3}]
    d = S.decide(rows)
    assert set(d) == {"F0005.ARW"} and "desenfocada" in d["F0005.ARW"], d
    assert S.decide(rows[:15]) == {}, "con menos de 20 fotos no hay mediana: no se aplica"


@caso
def memoria_con_dos_eventos():
    """Una memoria con dos eventos (boda el sábado, XV el domingo; o dos el mismo día con horas de diferencia) se
    separa por los huecos entre tomas; un evento largo con pausas de hasta 3 h sigue siendo UNO; un grupito de pruebas
    de cámara no es un evento; dos cámaras del mismo evento se juntan."""
    H = 3600.0
    t0 = 1_800_000_000.0

    def fotos(cam, start, n, step=30.0):
        return [core.RawFile(f"/m/{cam}{i:04d}.ARW", 1, start + i * step, "m") for i in range(n)]
    when = lambda f: f.mtime                                                   # noqa: E731
    boda = fotos("A", t0, 300) + fotos("A", t0 + 300 * 30 + 3 * H, 200)        # pausa de 3 h: misma boda
    xv = fotos("A", t0 + 30 * H, 250)                                          # al día siguiente
    g = core.split_events(boda + xv, when=when)
    assert [len(x) for x in g] == [500, 250], [len(x) for x in g]
    pruebas = fotos("A", t0 - 10 * H, 5)                                       # pruebas de cámara la víspera
    assert [len(x) for x in core.split_events(pruebas + boda, when=when)] == [505]
    cam_b = fotos("B", t0 + 15, 280, step=31.0)                                # otra cámara, el mismo evento
    assert [len(x) for x in core.split_events(boda + cam_b + xv, when=when)] == [780, 250]
    assert core.split_events([], when=when) == []
    tarde = fotos("A", t0 + 300 * 30 + 5 * H, 120)                            # 5 h después, el mismo día: DUDOSO
    assert [len(x) for x in core.split_events(fotos("A", t0, 300) + tarde, when=when)] == [420]    # sin respuesta: uno
    assert [len(x) for x in core.split_events(fotos("A", t0, 300) + tarde, when=when,
                                              doubtful=lambda a, b, s: True)] == [300, 120]        # «son dos»
    dud = core.doubtful_gaps(fotos("A", t0, 300) + tarde + xv, when=when)
    assert [(len(a), len(b), round(s / H)) for a, b, s in dud] == [(300, 120, 5)], dud   # el de 30 h no se pregunta
    # la GENTE manda: la misma gente tras la noche = un evento (boda en dos días); otra gente el mismo día = dos
    misma = lambda a, b: 0.6                                                              # noqa: E731
    otra = lambda a, b: 0.0                                                               # noqa: E731
    assert [len(x) for x in core.split_events(boda + xv, when=when, people=misma)] == [750]
    assert [len(x) for x in core.split_events(fotos("A", t0, 300) + tarde, when=when, people=otra)] == [300, 120]
    assert [len(x) for x in core.split_events(boda + xv, when=when, people=lambda a, b: None)] == [500, 250]
    assert [len(x) for x in core.split_in_two(fotos("A", t0, 100) + fotos("A", t0 + 100 * 30 + 2 * H, 60),
                                              when=when)] == [100, 60]      # el botón: por el hueco más largo
    assert [len(x) for x in core.split_in_two(fotos("A", t0, 30), when=when)] == [30]   # muy pocas: no se parte


@caso
def cerrar_apps_windows():
    """Al empezar un evento en Windows: cada app con ventana se cierra como su X; la que se queda en segundo plano sin
    ventana (Chrome…) se termina con sus subprocesos; la que sigue con ventana (pregunta si guardar) se FUERZA
    (decisión del usuario); Windows (explorer…), los ventiladores (FanControl, aunque tenga ventana), RawFlow, Claude
    (25-nov-2026: el usuario lo quiere abierto para que vigile el evento) y RAWFLOW_NO_CERRAR no se tocan. Todo simulado: no cierra nada real."""
    if sys.platform != "win32":                       # (cierre de apps de Windows: en el Mac lo hace osascript)
        return
    from rawflow import pipeline as pl, winscreen as ws
    import psutil
    vivos = {10: "Resolve.exe", 11: "spotify.exe", 12: "spotify.exe", 13: "Editor.exe", 14: "explorer.exe",
             15: "Protegida.exe", 16: "FanControl.exe", 17: "claude.exe", 18: "chrome.exe", 19: "msedge.exe"}
    con_ventana = {10, 11, 13, 14, 15, 16, 17, 18, 19}
    hijos = {11: [12]}
    quiere_cerrar = {10: "sale", 11: "se esconde", 13: "pregunta"}
    terminados, cerradas_x = [], []

    def windows(title_part="", exe=""):
        return [{"hwnd": 1000 + p, "title": vivos[p], "pid": p, "exe": vivos[p], "rect": (0, 0, 800, 600), "min": False}
                for p in sorted(con_ventana) if p in vivos]

    def close_window(h):
        p = h - 1000
        cerradas_x.append(vivos[p])
        if quiere_cerrar.get(p) == "sale":
            vivos.pop(p)
        elif quiere_cerrar.get(p) == "se esconde":
            con_ventana.discard(p)

    class P:
        def __init__(self, pid=None):
            self.pid = pid if pid is not None else 1
            if pid is not None and pid not in vivos:
                raise psutil.NoSuchProcess(pid)

        def parent(self):
            return None

        def is_running(self):
            return self.pid in vivos

        def children(self, recursive=False):
            return [P(c) for c in hijos.get(self.pid, [])]

        def terminate(self):
            terminados.append(vivos.pop(self.pid, "?"))

        kill = terminate
    orig = (ws.windows, ws.close_window, psutil.Process, psutil.wait_procs, pl.background_sweep, pl._own_tree)
    ws.windows, ws.close_window, psutil.Process = windows, close_window, P
    psutil.wait_procs = lambda procs, timeout=0: ([], [])
    barrido = []
    pl.background_sweep = lambda log, keep, protected=(): barrido.append(1) or ["fondo"]
    pl._own_tree = lambda: {1}
    try:
        r = pl.quit_other_apps_windows(lambda m: None, wait=1, keep_extra=["Protegida.exe"])
    finally:
        ws.windows, ws.close_window, psutil.Process, psutil.wait_procs, pl.background_sweep, pl._own_tree = orig
    # (11-dic-2026) DaVinci Resolve se queda: lo usa Tráiler automático («deja Google, Claude y Tráiler Cinema»)
    assert sorted(cerradas_x) == ["Editor.exe", "spotify.exe"], cerradas_x   # ni explorer, ni protegida, ni Resolve,
    assert r == {"cerradas": ["spotify.exe"], "forzadas": ["Editor.exe"], "fondo": ["fondo"], "abiertas": []}, r
    assert barrido, "después, todo lo de segundo plano"                                     # ni FanControl
    assert sorted(terminados) == ["Editor.exe", "spotify.exe", "spotify.exe"], terminados    # forzada; Chrome + hijo
    assert 14 in vivos and 15 in vivos and 16 in vivos and 17 in vivos                      # Windows/protegida/ventiladores/Claude
    assert 18 in vivos and 19 in vivos            # 25-nov-2026: el navegador se queda (el usuario lo usa mientras tanto)


@caso
def fotos_malas_recuperar():
    """Ventana «Fotos malas»: lista lo apartado con su motivo; recuperar pasa la foto (y su .xmp) a «Fotos buenas» y
    desde entonces la Selección IA no la vuelve a apartar."""
    from rawflow import seleccion as S
    raw = fresh("malas_evento") / core.RAW_SUBFOLDER
    raw.mkdir(parents=True)
    for n in ("A.ARW", "B.ARW", "C.ARW"):
        write(raw / n, n.encode() * 100)
    write(raw / "B.xmp", b"<x/>")
    S.apply(raw, {"A.ARW": "toma negra (tapa puesta)", "B.ARW": "repetida: se queda C (la mejor de las dos)"})
    fotos = S.bad_photos(raw)
    assert [(p.name, w[:10]) for p, w in fotos] == [("A.ARW", "toma negra"), ("B.ARW", "repetida: ")], fotos
    assert S.restore(raw, ["B.ARW", "NO.ARW"]) == 1
    good = raw / core.GOOD_SUBFOLDER
    assert (good / "B.ARW").exists() and (good / "B.xmp").exists() and not (raw / core.BAD_SUBFOLDER / "B.ARW").exists()
    assert [p.name for p, _ in S.bad_photos(raw)] == ["A.ARW"]
    assert "B.ARW" in S.kept_restored(raw), "recuperada: nunca se vuelve a apartar"


@caso
def banco_descarte():
    """Las REGLAS con 5 eventos reales guardados (tools/calibrar/banco.py). Si esto cambia, mirar a ojo las fotos que
    cambian y actualizar las cifras a propósito. Boda 14 nov: las únicas «buenas» (según otra IA) que se apartan
    están revisadas (DSC02626 sin flash, DSC02628 ojos cerrados; las demás, repetidas de la misma pose)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "calibrar"))
    import banco
    # 25-nov-2026: + ojos cerrados del todo a solas, + cara movida/desenfocada, + quemada sin caras (pedido del usuario).
    # Revisadas a ojo con recortes de cada cara (boda 14 nov: las 10 «movidas» y las 10 de ojos que la otra IA daba
    # por buenas lo están de verdad; XV 15/8 nov: 6 de 8 ojos cerrados, 2 mirando abajo con los ojos casi cerrados).
    # 26-nov-2026 (pedido del usuario): de 3+ casi iguales se quedan 2 (respaldo) y ningún momento se queda sin foto:
    # antes 58 / 129 / 114 / 54 / 105.
    # 29-nov-2026 (pedido del usuario): la ÚNICA foto de un momento no se aparta aunque tenga un defecto (keep_unique):
    # antes 47 / 126 / 94 / 47 / 92 (se salvan 48: 24 ojos cerrados, 18 movidas, 4 oscuras, 3 quemadas… en la boda 42).
    # 30-nov-2026 (pedido del usuario: «ninguna toma borrosa debe pasar»): las movidas ya no se rescatan por ser la única
    # de su momento ni por ser protagonistas: boda 14 nov 84 → 102 (+18 movidas, las mismas revisadas a ojo el 25-nov).
    # (Estos datos no traen «nitz»: la regla nueva de la zona más nítida no cambia nada aquí; ver Prueba 96.)
    # 6-dic-2026 (el usuario: «se cuelan malas, repetidas mal»): «30 nov 2026» con el motor de Windows de hoy (CLIP,
    # nitz, nitn, marca «motor»). 165 → 194: +10 borrosas (CLIP_SOFT) y +19 repetidas (DUP_DIST_WIN), miradas a ojo.
    # 7-dic-2026: 194 → 195, DSC04686 (CLIP_SOFT_ALLFACE: los novios movidos con el fondo nítido); 195 → 201 con SigLIP2
    # en la cara («clip_cara», CLIP_FACE_SUM; el evento se volvió a analizar con el motor de hoy), miradas a tamaño real
    # 7-dic-2026: + «26 nov 2026» (343 CR2, quince años de noche) y la boda del 14 nov en zona 11 (394 CR2), analizados
    # con el motor de la 4.67 (SigLIP2 incluido): 1 y 45 apartadas; ver borrosas_revisadas_a_mano
    # 7-dic-2026 (4.68): los 3 eventos vueltos a analizar con SigLIP2 large («clip_ojos»): 26 nov 1 → 9 (las 8 son
    # borrosas revisadas a mano; IMG_9851 se queda: otra cara a 0,49, ver CLIP_EYES_OTHER); 30 nov y zona 11 no cambian
    # 14-dic-2026 (el usuario: «de 1000 fotos solo me descartas 5 o 10… tienes que ver fotos repetidas»): una
    # repetida ya no se «rescata» como la única de su momento (su gemela SIEMPRE se queda). 20nov 44 → 47 y jutiapa
    # 93 → 99: las nuevas son pares casi idénticos a 0,2-1,3 s (OSZ_0066/0067, EDN_4941/4940…), mirados uno a uno.
    # (Estos datos no traen la huella de CLIP: los umbrales nuevos de CLIP_DUP no cambian nada aquí; ver Prueba a13.)
    # 14-dic-2026: una repetida ya no se salva por «se le ve la cara» cuando en la que se queda sale al menos la misma
    # gente (la cara se movió y no se emparejó por su sitio; ver seleccion.better_in). En «ZONA 11» salvaba 26 (la
    # novia peinándose ×7, el velo en el altar, las mesas…) y en «BODA 27» 8, miradas una a una con la que se queda:
    # en todas la persona sale también. Aquí: boda14nov 102 → 104, jutiapa 99 → 101, xv15 45 → 46, xv8 91 → 93,
    # 30nov 201 → 202, zona14nov 44 → 49.
    # 15-dic-2026 (el usuario: «de cada ráfaga debe quedar una sola, la mejor… de 1000 fotos debes descartar 400, no 5
    # o 10», «tomas realmente malas o repetidas»): sin la toma de respaldo, una repetida ya no se salva por una cara
    # pequeña del fondo ni por un foco que salta de una persona a otra, la mejor nunca es la claramente movida y, en
    # Windows, a ≤ 2 s se juntan hasta 0,30 con la hora en centésimas y si no entra nadie más (DUP_BURST_WIN; mirado a ojo en «14 NOV REU», ver seleccion.py). 20nov 47 →
    # 54, boda14nov 104 → 109, jutiapa 101 → 115, xv15 46 → 56, xv8 93 → 107, 30nov 202 → 210, 26nov 9 → 10,
    # zona14nov 49 → 65; de las fotos marcadas «buena» solo DSC01759 (boda14nov), la de respaldo «casi idéntica» a
    # DSC01760.
    # (23-dic-2026) unos pies tomados por cara o un invitado en el borde ya no la hacen «movida» (_not_blurred): 30 nov 210 → 208,
    # 26 nov 10 → 9; las negras con gente porque no saltó el flash (_no_flash): boda14nov 109 → 112
    ref = {"20nov_480": 54, "boda14nov_1604": 112, "jutiapa_597": 115, "xv15nov_376_win": 56, "xv8nov_516_win": 107,
           "30nov_917_win": 208, "26nov_343_win": 9, "zona14nov_394_win": 65}
    # (14-dic-2026: zona14nov 45 → 44, _MG_9555, los anillos entre hojas: una «cara» falsa en las hojas, ver
    # seleccion.FALSE_FACE_CONF)
    vistas = {}
    for f in sorted(banco.DATOS.glob("*.jsonl")):
        e = banco.evaluar(banco.cargar(f))
        vistas[f.stem] = e
        assert e["apartadas"] == ref.get(f.stem), (f.stem, e["apartadas"], e["resumen"])
    assert set(vistas) == set(ref), sorted(vistas)
    b = vistas["boda14nov_1604"]["buenas"]
    sueltas = {k for k, v in b.items() if not v.startswith("repetida")}
    # las 3 con otra casi igual + (30-nov-2026) las 10 «movidas» que la otra IA daba por buenas y que la revisión a ojo
    # del 25-nov confirmó movidas: antes se salvaban por ser la única de su momento
    movidas = {"DSC01897.ARW", "DSC02210.ARW", "DSC02211.ARW", "DSC02223.ARW", "DSC02638.ARW", "DSC02643.ARW",
               "DSC02649.ARW", "DSC02652.ARW", "DSC02712.ARW", "DSC02730.ARW"}
    assert sueltas == {"DSC02296.ARW", "DSC02628.ARW", "DSC02653.ARW"} | movidas, sorted(sueltas)
    assert all(b[k].startswith("movida") for k in movidas)
    # 6-dic-2026, «30 nov 2026», revisadas a tamaño real: las borrosas que se colaban y las repetidas que se quedaban
    n = vistas["30nov_917_win"]["decisiones"]
    borrosas = {"DSC04468", "DSC04687", "DSC04724", "DSC04875", "DSC04887", "DSC04888", "DSC04909", "DSC04915",
                "DSC05163", "DSC05167"}
    assert all(n.get(f"{k}.ARW", "").startswith("desenfocada o movida") for k in borrosas), \
        {k: n.get(f"{k}.ARW") for k in borrosas}
    assert n["DSC04769.ARW"] == "repetida: se queda DSC04768 (la mejor de las dos: ojos abiertos)", n["DSC04769.ARW"]
    for k in ("DSC04766", "DSC04771", "DSC04775", "DSC04785", "DSC04882", "DSC05022", "DSC05177"):   # misma foto
        assert n.get(f"{k}.ARW", "").startswith("repetida"), (k, n.get(f"{k}.ARW"))
    for k in ("DSC05038", "DSC04445", "DSC04987", "DSC05044", "DSC04986", "DSC04863"):   # caras nítidas con poca luz
        assert f"{k}.ARW" not in n, (k, n[f"{k}.ARW"])
    for k in ("DSC05152", "DSC05148", "DSC05130", "DSC04613", "DSC04619"):   # 0,22-0,25: otro momento, se quedan
        assert f"{k}.ARW" not in n and f"DSC{int(k[3:]) + 1:05d}.ARW" not in n, k
    # 7-dic-2026: todas las caras movidas aunque el fondo salga nítido → fuera; las de cara 0,089-0,094 (nítidas a
    # tamaño real) se quedan; DSC04661 se queda por ser la única de un momento donde todas salieron movidas
    assert n.get("DSC04686.ARW", "").startswith("desenfocada o movida"), n.get("DSC04686.ARW")
    for k in ("DSC05178", "DSC04585", "DSC04705", "DSC04691", "DSC05118", "DSC04661"):
        assert f"{k}.ARW" not in n, (k, n[f"{k}.ARW"])
    # 7-dic-2026, SigLIP2 en la cara: las que se colaban (el foco se fue al fondo, la entrada de la novia…) fuera; las
    # nítidas dudosas más altas (DSC04725 1,19; 04691; 05178) se quedan
    cara = "desenfocada o movida: la cara más nítida se ve borrosa a tamaño real"
    for k in ("DSC04575", "DSC04587", "DSC04908", "DSC05165", "DSC04717", "DSC04692"):
        assert n.get(f"{k}.ARW") == cara, (k, n.get(f"{k}.ARW"))
    assert "DSC04725.ARW" not in n, n["DSC04725.ARW"]
    # 7-dic-2026 (4.68), SigLIP2 large mirando los ojos: las borrosas de pista del 26 nov (de noche, ISO alto)
    q = vistas["26nov_343_win"]["decisiones"]
    ojos = "desenfocada o movida: los ojos se ven borrosos a tamaño real"
    for k in ("9331", "9579", "9758", "9787", "9797", "9813", "9840"):     # (23-dic-2026: la 9838 no; ver borrosas_revisadas_a_mano)
        assert q.get(f"IMG_{k}.CR2") == ojos, (k, q.get(f"IMG_{k}.CR2"))


@caso
def borrosas_revisadas_a_mano():
    """7-dic-2026 (el usuario: «se puede mejorar el análisis?»): 184 fotos dudosas de 3 eventos (mejor cara con nitn <
    0,25), revisadas a mano con la cara a tamaño real (borrosas_revisadas.tsv). Ninguna NÍTIDA se aparta por borrosa;
    de las 48 borrosas se apartan 22. Las que se cuelan son sobre todo del 26 nov (quince años de noche, ISO alto):
    ni CLIP, ni SigLIP2, ni la nitidez medida a 96-256 px las separan de las nítidas del 30 nov (medido: con 128 px el
    ruido cuenta como detalle y separa PEOR). Si esto sube, mirar las fotos nuevas antes de cambiar las cifras."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "calibrar"))
    import banco
    marcas = [l.split("\t") for l in (banco.DATOS / "borrosas_revisadas.tsv").read_text(encoding="utf-8").splitlines()
              if l and not l.startswith("#")]
    assert len(marcas) == 184, len(marcas)
    dec, atrapadas, nitidas = {}, {}, []
    for ev, foto, marca in marcas:
        if ev not in dec:
            dec[ev] = banco.evaluar(banco.cargar(banco.DATOS / f"{ev}.jsonl"))["decisiones"]
        borrosa = dec[ev].get(foto, "").startswith(("desenfocada o movida", "movida o desenfocada"))
        if marca == "S" and borrosa:
            nitidas.append((ev, foto, dec[ev][foto]))
        if marca == "B":
            atrapadas.setdefault(ev, [0, 0])[0 if borrosa else 1] += 1
    assert not nitidas, nitidas
    # (4.68) SigLIP2 large mirando los ojos: 26 nov 1 → 9 de 22; en total 22 → 30 de 48, y ninguna nítida
    # (14-dic-2026) _MG_9555 pasa a S (ver el .tsv): zona14nov [1, 1] → [0, 1]
    # (23-dic-2026) IMG_9838: la borrosa es la cara de un invitado pegado al borde izquierdo; detrás hay cinco nítidas: se queda
    assert atrapadas == {"26nov_343_win": [8, 14], "30nov_917_win": [20, 4], "zona14nov_394_win": [0, 1]}, atrapadas


@caso
def motor_retouch_cadena_igual_a_arams():
    """El paso 4 sin ventana manda al motor EXACTAMENTE la misma cadena que Arams (mismo orden, mismos valores)."""
    from rawflow import retouch_engine as r
    def igual(c):                                       # la ruta del plugin, con «/» en cualquier sistema
        return [dict(x, path=Path(x["path"]).as_posix()) for x in c]
    assert igual(r.build_plugins(_CINEMA, _SETTINGS, _INSTALLED)) == igual(_ARAMS_CHAIN)


@caso
def motor_retouch_lo_que_no_cubre_va_por_arams():
    """Lo que el motor directo no reproduce igual que Arams → EngineUnavailable (y el paso usa la ventana)."""
    import copy
    from rawflow import retouch_engine as r

    def falla(preset, settings=_SETTINGS, installed=_INSTALLED):
        try:
            r.build_plugins(preset, settings, installed)
        except r.EngineUnavailable:
            return True
        return False
    p = copy.deepcopy(_CINEMA)
    p["overrides"] = {"male": []}
    assert falla(p)                                                      # ajustes por género
    p = copy.deepcopy(_CINEMA)
    p["preset"][1]["params"]["mask_skin"] = True
    assert falla(p)                                                      # máscaras
    p = copy.deepcopy(_CINEMA)
    p["preset"][4]["selected"] = True
    assert falla(p)                                                      # plugin que no sabe preparar (Skin Tone)
    assert falla(_CINEMA, dict(_SETTINGS, faceAutoSearchEnabled="1"))    # búsqueda de caras
    assert falla(_CINEMA, installed={k: v for k, v in _INSTALLED.items() if k != "Stray Hairs"})   # falta un plugin
    assert falla(_CINEMA, installed=dict(_INSTALLED, **{"Skin Mask": Path("/x")}))  # máscaras instaladas


@caso
def motor_retouch_intensidad_cero_no_se_manda():
    """Un plugin marcado con intensidad 0 no va en la cadena (como en Arams); el orden es el de Arams."""
    import copy
    from rawflow import retouch_engine as r
    p = copy.deepcopy(_CINEMA)
    p["preset"][7]["params"]["Alpha1"] = 0                               # Stray Hairs a 0
    ids = [x["id"] for x in r.build_plugins(p, _SETTINGS, _INSTALLED)]
    assert ids == ["Heal", "Mattifier", "Dodge Burn", "Portrait Volumes"], ids


@caso
def motor_retouch_reanuda_sin_repetir():
    """Con un motor simulado: solo se retocan las que faltan, cada foto aparece entera (sin temporales) y
    un fallo de una foto hace que el paso se reintente (sin perder las hechas)."""
    import json
    import stat
    from rawflow import retouch_engine as r
    src, dest, bindir = fresh("eng_src"), fresh("eng_dst"), fresh("eng_bin")
    for n in ("A.jpg", "B.jpg", "C.jpg"):
        write(src / n, n.encode() * 60_000)
    write(dest / "A.jpg", b"y" * 200_000)                                 # ya retocada antes
    if sys.platform == "win32":                         # Windows: envoltorio .cmd (CreateProcess no lee «#!»)
        fake = bindir / "motor_falso.cmd"
        fake.write_text(f'@"{sys.executable}" "{bindir / "motor_falso.py"}" %*\n')
    else:                                               # la ruta de Python tiene espacios: envoltorio sh
        fake = bindir / "motor_falso"
        fake.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{bindir / "motor_falso.py"}" "$@"\n')
    (bindir / "motor_falso.py").write_text("""
import json, os, shutil, sys
job = json.load(open(sys.argv[2], encoding="utf-8"))
if "RF_FILE" in os.environ:                             # Windows: los avisos van a un archivo, línea a línea
    out = open(os.environ["RF_FILE"], "a", encoding="utf-8", buffering=1)
else:
    out = os.fdopen(int(os.environ["RF_FD"]), "w", buffering=1)
print("READY 0.1", file=out)
for i, it in enumerate(job["items"]):
    print("START", i, file=out)
    if os.path.basename(it["in"]) == os.environ.get("FALLA", ""):
        print("ERR", i, 19, "fallo de prueba", file=out); continue
    shutil.copy(it["in"], it["tmp"]); os.rename(it["tmp"], it["out"])
    print("OK", i, "0.01", file=out)
print("END 0.2", file=out)
""", encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    orig = (r.BIN, r.plan, r.WORK)
    r.BIN, r.plan, r.WORK = fake, (lambda name="CINEMA": _ARAMS_CHAIN), bindir
    try:
        os.environ["FALLA"] = "C.jpg"
        try:
            r.retouch(src, dest, lambda m: None)
            raise AssertionError("tenía que fallar con C.jpg")
        except RuntimeError as e:
            assert "C.jpg" in str(e), e
        assert sorted(p.name for p in dest.iterdir()) == ["A.jpg", "B.jpg"]        # B hecha, sin temporales

        def pedidas():                                  # lo que se mandó a TODOS los motores (uno o varios a la vez)
            return sorted(Path(i["in"]).name for f in bindir.glob("retouch4me-trabajo*.json")
                          for i in json.loads(f.read_text())["items"])
        assert pedidas() == ["B.jpg", "C.jpg"]                                     # A no se repitió
        os.environ["FALLA"] = ""
        assert r.retouch(src, dest, lambda m: None) == 3                          # reintento: solo C
        assert pedidas() == ["C.jpg"]
        assert (dest / "B.jpg").read_bytes() == (src / "B.jpg").read_bytes()
    finally:
        r.BIN, r.plan, r.WORK = orig
    if os.environ.get("RAWFLOW_R4M_PROCESOS") is None:  # lo mismo con 3 motores a la vez (las fotos se reparten)
        os.environ["RAWFLOW_R4M_PROCESOS"] = "3"
        try:
            motor_retouch_reanuda_sin_repetir()
        finally:
            del os.environ["RAWFLOW_R4M_PROCESOS"]
        os.environ.pop("FALLA", None)


@caso
def bridge_calidad_12_solo_si_lo_dice():
    """Bridge: la calidad solo se deja sin tocar si la casilla dice 12 en la fila de «Máxima» (10 u 11 también son
    «Máxima», y un 12 en otra fila no cuenta)."""
    from rawflow import imagen_ui as u
    lab = {"t": "Máxima", "x": 600, "y": 300, "w": 60, "h": 16}
    assert u.quality_is_12([{"t": "12", "x": 560, "y": 299, "w": 20, "h": 16}], lab)
    assert not u.quality_is_12([{"t": "10", "x": 560, "y": 299, "w": 20, "h": 16}], lab)
    assert not u.quality_is_12([{"t": "12", "x": 560, "y": 340, "w": 20, "h": 16}], lab)      # otra fila
    assert not u.quality_is_12([{"t": "12", "x": 560, "y": 299, "w": 20, "h": 16}], dict(lab, t="Alta"))


# ---------------------------------------------------------------- eventos grandes por tandas
@caso
def tandas_tamano():
    """Imagen sube por tandas de 1/5 del evento (mínimo 30) desde 60 fotos; con menos, todo seguido.
    RAWFLOW_TANDAS=0 las apaga."""
    assert core.tanda_size(59) == 0 and core.tanda_size(60) == 30
    assert core.tanda_size(100) == 30 and core.tanda_size(300) == 60 and core.tanda_size(480) == 96
    os.environ["RAWFLOW_TANDAS"] = "0"
    try:
        assert core.tanda_size(480) == 0
    finally:
        os.environ.pop("RAWFLOW_TANDAS", None)


@caso
def tandas_devolver_a_dngs():
    """Al terminar una tanda, sus DNG (editados por Imagen en su sitio O reescritos) y los .xmp vuelven a «2 DNGs»
    y la carpeta de la tanda desaparece. Nunca queda un DNG sin editar en «2 DNGs»."""
    from rawflow.pipeline import Pipeline
    d = fresh("tanda_merge")
    a, b = write(d / "A-DxO.dng", b"A0"), write(d / "B-DxO.dng", b"B0")
    t = Pipeline._new_tanda(d, [a, b])
    assert sorted(x.name for x in t.iterdir()) == ["A-DxO.dng", "B-DxO.dng"] and os.path.samefile(a, t / a.name)
    with open(t / "A-DxO.dng", "ab") as f:                 # Imagen escribe en el MISMO archivo (enlace)
        f.write(b"+edit")
    (t / "B-DxO.dng").unlink()                              # Imagen REESCRIBE el archivo (otro inodo)
    write(t / "B-DxO.dng", b"B1+edit")
    write(t / "B-DxO.xmp", b"<xmp/>")                       # y deja un .xmp al lado
    write(t / ".rawflow_imagen_ok", b"x")
    Pipeline._merge_tanda(t)
    assert not t.exists()
    assert (d / "A-DxO.dng").read_bytes() == b"A0+edit" and (d / "B-DxO.dng").read_bytes() == b"B1+edit"
    assert (d / "B-DxO.xmp").exists() and not (d / ".rawflow_imagen_ok").exists()


def _evento_tandas(n: int) -> Path:
    ev = fresh(f"tandas_ev_{n}")
    for i in range(n):
        write(ev / core.RAW_SUBFOLDER / f"DSC{1000 + i}.ARW", bytes([i % 250]) * 64)
    return ev


class _Falsos:
    """DxO, Imagen, Bridge y Retouch4me simulados (rápidos), con la hora de cada cosa para comprobar el orden."""

    def __init__(self, falla_edicion=""):
        import threading as th
        from rawflow import imagen_ui, pipeline as pl, retouch_engine as re_
        self.mods = (core, imagen_ui, pl, re_)
        self.th, self.falla_edicion = th, falla_edicion
        self.subidas, self.ediciones, self.bridges, self.archived, self.ret_calls, self.quits = [], [], [], [], [], []
        self.t = {}
        self._orig = []

    def _set(self, obj, name, val):
        self._orig.append((obj, name, getattr(obj, name)))
        setattr(obj, name, val)

    def __enter__(self):
        import time as tm
        core_, iu, pl, re_ = self.mods
        stop = self.th.Event()
        self.stop = stop

        def batch(app, raws):                               # «DxO»: un DNG cada 30 ms, en otro hilo
            ev_ = next(q for q in Path(raws[0]).parents if q.name == core.RAW_SUBFOLDER).parent
            out = ev_ / core.OUTPUT_SUBFOLDER

            def go():
                for r in raws:
                    if stop.is_set():
                        return
                    tm.sleep(0.03)
                    write(out / (Path(r).stem + "-DxO_DeepPRIME XD3.dng"), b"DNG" * 100)
                self.t["dxo_fin"] = tm.monotonic()
            self.th.Thread(target=go, daemon=True).start()
            return Path("/nonexistent/batch.txt")
        for name, val in (("is_pureraw", lambda a: True), ("ensure_preset_first", lambda *a, **k: "CINEMA"),
                          ("dxo_extensions", lambda a: {".arw"}), ("kill_pureraw_batches", lambda: None),
                          ("start_pureraw_batch", batch), ("close_pureraw_helper", lambda b: None),
                          ("processed_stems", lambda d: {core.dng_base(q) for q in Path(d).glob("*.dng")}),
                          ("remove_broken_dngs", lambda d: []),
                          ("files_settled", lambda paths, wait=0.6: True)):
            self._set(core_, name, val)

        def start_project(ev, sub, log, should_stop=lambda: False, project="", **k):
            d = Path(ev) / sub
            (d / ".rawflow_imagen_proyecto").write_text(project, encoding="utf-8")
            self.subidas.append((sub, project, len(list(d.glob("*.dng"))), tm.monotonic()))
            return project

        def edit_only(ev, sub, log, should_stop=lambda: False, project="", **k):
            d = Path(ev) / sub
            if (d / ".rawflow_imagen_ok").exists():
                return                                         # ya editada: ni se pide ni se cobra otra vez
            if self.falla_edicion and sub.endswith(self.falla_edicion):
                raise iu.UIError("Imagen se cerró (prueba)")
            if not (d / ".rawflow_imagen_proyecto").exists():
                (d / ".rawflow_imagen_proyecto").write_text(project, encoding="utf-8")
            for q in d.glob("*.dng"):                          # «Imagen» escribe su edición en el DNG
                with open(q, "ab") as f:
                    f.write(b"+imagen " + core.IMAGEN_MARK)   # como Imagen: crs:Temperature en el DNG
            (d / ".rawflow_imagen_ok").write_text("ok", encoding="utf-8")
            self.ediciones.append((sub, len(list(d.glob("*.dng"))), tm.monotonic()))

        def run(ev, sub, log, should_stop=lambda: False, out_dir=None, progress=lambda f: None, archive=True, **k):
            d = Path(ev) / sub                                 # como el de verdad: Imagen (si falta) y luego Bridge
            if not (d / ".rawflow_imagen_ok").exists():
                for q in d.glob("*.dng"):
                    if not core.has_imagen_edits(q):
                        with open(q, "ab") as fh:
                            fh.write(b"+imagen " + core.IMAGEN_MARK)
                (d / ".rawflow_imagen_ok").write_text("ok", encoding="utf-8")
                self.ediciones.append((sub, len(list(d.glob("*.dng"))), tm.monotonic()))
            elif core.without_imagen(d.glob("*.dng")):         # marca sin ediciones: el de verdad se niega
                raise iu.UIError(f"DNG sin las ediciones de Imagen en {sub}: no se exportan sin Imagen.")
            assert not core.without_imagen(d.glob("*.dng")), f"Bridge sin ediciones de Imagen en {sub}"
            dn = sorted(d.glob("*.dng"))
            for q in dn:
                write(Path(out_dir) / (core.dng_base(q).upper() + ".jpg"),          # Camera Raw copia los ajustes
                      b"J" * 1000 + (b" " + core.IMAGEN_MARK if core.has_imagen_edits(q) else b""))
            self.bridges.append((sub, len(dn), tm.monotonic()))
            return Path(out_dir)
        from rawflow import seleccion as sel_

        def analizar(paths, rfui, log=None, should_stop=None, progress=None):
            return [{"foto": Path(q).name, "t": i * 20.0, "caras": [], "personas": 1, "lum": 120, "negro": 2,
                     "quemado": 1, "desv": 45, "nit": 400, "estetica": 0.6, "escena": [["people", 0.9]]}
                    for i, q in enumerate(paths)]
        self._set(sel_, "analyze", analizar)
        # Windows: la Selección IA mide con seleccion_win; que use la misma IA simulada (la que ponga cada prueba)
        if sys.platform == "win32":
            from rawflow import seleccion_win as sw
            self._set(sw, "analyze", lambda paths, log=None, should_stop=None, progress=None:
                      sel_.analyze(paths, "", log, should_stop, progress))
            self._set(sw, "rescue", lambda rows, req, path_of: 0)
        self._set(iu, "_rfui", lambda: "/bin/echo")
        self._set(iu, "start_project", start_project)
        self._set(iu, "edit_only", edit_only)
        self._set(iu, "run", run)
        self._set(iu, "archive_project", lambda s, name: self.archived.append(name) or True)
        self._set(iu, "Screen", lambda *a, **k: None)

        def retouch(src, dest, log, should_stop=lambda: False, progress=lambda f: None, expected_total=None, **k):
            Path(dest).mkdir(parents=True, exist_ok=True)
            todo = sorted(p for p in Path(src).glob("*.jpg") if not (Path(dest) / p.name).exists())
            self.ret_calls.append((len(todo), tm.monotonic()))
            for p in todo:
                shutil.copy(p, Path(dest) / p.name)
            return len(list(Path(dest).glob("*.jpg")))
        self._set(re_, "retouch", retouch)
        self._set(re_, "usable", lambda: (True, "prueba"))

        def quit_apps(names, wait=10.0):
            self.quits.append((tuple(names), tm.monotonic()))
        # nada del Mac de verdad: ni cerrar apps ni tocar el Stage Manager (podría haber un evento real en marcha)
        for name, val in (("_engine_ok", lambda: True), ("prelaunch", lambda *a: None), ("quit_apps", quit_apps),
                          ("_running", lambda *a: True), ("quit_other_apps", lambda *a, **k: None),
                          ("stage_manager", lambda on: None), ("restore_stage_manager", lambda: None)):
            self._set(pl, name, val)
        self._set(pl.Pipeline, "_reset_app", lambda self_, i: None)
        self._set(pl.Pipeline, "_dxo_dialog", lambda self_, stop: None)
        self._set(pl.Pipeline, "_present", lambda self_: "skip")
        self._set(pl.Pipeline, "_close_apps", lambda self_: None)
        if sys.platform == "win32":
            self._falsos_windows(run, tm)
        return self

    def _falsos_windows(self, run, tm):
        """Windows: Imagen y Bridge van por imagen_win (no por imagen_ui); los mismos «programas» simulados."""
        from rawflow import imagen_win as iw

        def run_win(ev, sub, log, should_stop=lambda: False, photo_type="", out_dir=None, progress=lambda f: None,
                    charge_ok=True):
            d = Path(ev) / sub                                 # como el de verdad: edita lo que falte (sin marca)
            sin = core.without_imagen(d.glob("*.dng"))
            for q in sin:
                with open(q, "ab") as fh:
                    fh.write(b"+imagen " + core.IMAGEN_MARK)
            if sin:
                self.ediciones.append((sub, len(sin), tm.monotonic()))
            (d / ".rawflow_imagen_ok").write_text("ok", encoding="utf-8")
            return run(ev, sub, log, should_stop=should_stop, out_dir=out_dir, progress=progress)

        def bridge_only(ev, sub, log, should_stop=lambda: False, out_dir=None, progress=lambda f: None):
            dn = sorted((Path(ev) / sub).glob("*.dng"))
            for q in dn:
                write(Path(out_dir) / (core.dng_base(q).upper() + ".jpg"), b"J" * 1000)
            self.bridges.append((sub, len(dn), tm.monotonic()))
            return Path(out_dir)
        for name, val in (("available", lambda: True), ("bridge_path", lambda: Path("Bridge.exe")),
                          ("run", run_win), ("bridge_only", bridge_only), ("close_app", lambda *a, **k: None)):
            self._set(iw, name, val)

    def __exit__(self, *a):
        self.stop.set()
        for obj, name, val in reversed(self._orig):
            setattr(obj, name, val)

    def quit_time(self, app: str) -> float:
        return min((t for names, t in self.quits if any(app in n for n in names)), default=float("inf"))


def _correr(ev: Path, desde: int, off=(core.STEP_SEL,)):
    """(7-dic-2026, 4.77) La Selección IA va después de DxO y, encendida, no hay tandas mientras DxO trabaja: estas
    pruebas de tandas la apagan (antes, empezar en DxO ya se la saltaba)."""
    from rawflow.pipeline import Pipeline
    p = Pipeline(ev, [], "/Applications/PureRAW 6/DxO PureRAW 6.app", "CINEMA", [], desde, off=off)
    p._run_steps()
    return p


def _hay_imagen() -> bool:
    return core.SYSTEM == "Darwin" and Path("/Applications/ImagenAI.app").exists()


@caso
def tandas_flujo_completo():
    """Evento de 100 fotos: mientras DxO trabaja, las tandas de 30 suben a Imagen; al terminar, DxO se CIERRA, Imagen
    descarga, TODO vuelve a «2 DNGs», Bridge exporta de una vez, Imagen y Bridge se cierran y solo entonces Retouch4me
    (nunca dos trabajos de GPU a la vez). Carpetas finales como siempre."""
    if not _hay_imagen():
        return
    from rawflow.pipeline import Pipeline
    ev = _evento_tandas(100)
    with _Falsos() as f:
        p = _correr(ev, core.STEP_DXO)
    assert "failed_step" not in p.summary, p.summary
    k = len(f.subidas)                                         # tandas de 30 exactas; la última, lo que quede
    assert k >= 2 and [x[0] for x in f.subidas] == [f"Original/DNGs/Tanda {i}" for i in range(1, k + 1)], f.subidas
    assert [x[1] for x in f.subidas] == [f"Tanda {i} {ev.name}" for i in range(1, k + 1)], f.subidas
    assert all(x[2] == 30 for x in f.subidas[:-1]) and sum(x[2] for x in f.subidas) == 100, f.subidas
    assert f.subidas[0][3] < f.t["dxo_fin"], "la tanda 1 tenía que subir MIENTRAS DxO trabajaba"
    assert f.quit_time("DxO PureRAW") < min(x[2] for x in f.ediciones), "DxO tenía que cerrarse antes de Imagen"
    assert [(x[0], x[1]) for x in f.ediciones] == [(x[0], x[2]) for x in f.subidas], f.ediciones
    assert [(x[0], x[1]) for x in f.bridges] == [(core.OUTPUT_SUBFOLDER, 100)], f.bridges          # UN Bridge con todo
    assert f.archived == [x[1] for x in f.subidas], f.archived
    assert f.quit_time("ImagenAI") < f.ret_calls[0][1], "Imagen y Bridge tenían que cerrarse antes de Retouch4me"
    assert f.ret_calls[0][1] > f.t["dxo_fin"] and [c[0] for c in f.ret_calls] == [100], f.ret_calls
    dngs = ev / core.OUTPUT_SUBFOLDER
    assert not Pipeline._tanda_dirs(dngs)
    assert len(dngs_de(ev)) == 100 and all(core.has_imagen_edits(q) for q in dngs_de(ev))
    assert not (core.event_of_dngs(dngs) / core.IMAGEN_SUBFOLDER).exists()     # (7-dic-2026) JPEG de paso: borrados al acabar
    assert sorted(int(q.stem) for q in fin_dir(ev).glob("*.jpg")) == list(range(1, 101))


@caso
def tandas_falla_imagen_y_se_retoma_sin_recobrar():
    """Si Imagen falla con la tanda 2, el evento se para en «Imagen» (paso 3). Al reintentar, la tanda 1 (ya editada)
    no se vuelve a pedir ni cobrar, ni se crean proyectos nuevos; las demás se retoman y todo termina bien."""
    if not _hay_imagen():
        return
    from rawflow.pipeline import Pipeline
    ev = _evento_tandas(100)
    with _Falsos(falla_edicion="Tanda 2") as f:
        p = _correr(ev, core.STEP_DXO)
    assert p.summary.get("failed_step") == 3, p.summary
    assert [x[0] for x in f.ediciones] == ["Original/DNGs/Tanda 1"], f.ediciones
    dngs = ev / core.OUTPUT_SUBFOLDER
    names = [x[0].split("/")[-1] for x in f.subidas]
    assert [t.name for t in Pipeline._tanda_dirs(dngs)] == names and len(names) >= 2, names
    with _Falsos() as g:
        p2 = _correr(ev, 3)
    assert "failed_step" not in p2.summary, p2.summary
    assert g.subidas == [], g.subidas                                   # ningún proyecto nuevo
    assert [x[0] for x in g.ediciones] == [f"{core.OUTPUT_SUBFOLDER}/{n}" for n in names[1:]], g.ediciones
    assert [(x[0], x[1]) for x in g.bridges] == [(core.OUTPUT_SUBFOLDER, 100)], g.bridges
    assert not Pipeline._tanda_dirs(dngs)
    assert sorted(int(q.stem) for q in fin_dir(ev).glob("*.jpg")) == list(range(1, 101))


@caso
def tandas_cancelar_cierra_dxo():
    """Esc ×3 mientras DxO trabaja y la tanda 2 sube: el evento se cancela, DxO se cierra y se reintenta desde DxO."""
    if not _hay_imagen():
        return
    from rawflow import imagen_ui
    from rawflow.pipeline import Pipeline
    ev = _evento_tandas(100)
    with _Falsos() as f:
        p = Pipeline(ev, [], "/Applications/PureRAW 6/DxO PureRAW 6.app", "CINEMA", [], core.STEP_DXO,
                     off=(core.STEP_SEL,))
        orig = imagen_ui.start_project

        def subir_y_cancelar(ev_, sub, *a, **k):
            if sub.endswith("Tanda 2"):
                p.stop()                                      # el usuario pulsa Esc ×3
                raise imagen_ui.UIError("Cancelado.")
            return orig(ev_, sub, *a, **k)
        imagen_ui.start_project = subir_y_cancelar
        try:
            p._run_steps()
        finally:
            imagen_ui.start_project = orig
    assert p.summary.get("failed_step") == core.STEP_DXO, p.summary
    assert f.quit_time("DxO PureRAW") < float("inf"), "DxO tenía que cerrarse"
    assert f.ret_calls == [] and f.bridges == [], (f.ret_calls, f.bridges)


@caso
def tandas_reintento_con_dxo_a_medias():
    """Corte con DxO a medias y una tanda ya subiendo: reintentar desde DxO termina DxO, retoma esa tanda (sin
    crear otro proyecto) y lo que DxO hizo después va en una tanda nueva. Todo termina bien."""
    if not _hay_imagen():
        return
    from rawflow.pipeline import Pipeline
    ev = _evento_tandas(50)
    dngs = ev / core.OUTPUT_SUBFOLDER
    dngs.mkdir()
    for i in range(20):                                       # DxO hizo 20 antes del corte
        write(dngs / f"DSC{1000 + i}-DxO_DeepPRIME XD3.dng", b"DNG" * 100)
    t1 = Pipeline._new_tanda(dngs, sorted(dngs.glob("*.dng"))[:14])     # la tanda 1 ya subía a Imagen
    (t1 / ".rawflow_imagen_proyecto").write_text(f"Tanda 1 {ev.name}", encoding="utf-8")
    with _Falsos() as f:
        p = _correr(ev, core.STEP_DXO)
    assert "failed_step" not in p.summary, p.summary
    assert f.subidas == [], f.subidas
    assert [(x[0], x[1]) for x in f.ediciones] == [("Original/DNGs/Tanda 1", 14), ("Original/DNGs/Tanda 2", 36)], f.ediciones
    assert [(x[0], x[1]) for x in f.bridges] == [(core.OUTPUT_SUBFOLDER, 50)], f.bridges
    assert not Pipeline._tanda_dirs(dngs) and len(dngs_de(ev)) == 50
    assert sorted(int(q.stem) for q in fin_dir(ev).glob("*.jpg")) == list(range(1, 51))


@caso
def reintento_solo_bridge_con_parte_exportada():
    """Como el evento real: Imagen ya editó todo («2 DNGs» con su marca), Bridge exportó 12 y se cortó. Reintentar:
    solo las que faltan van a Bridge (sin volver a Imagen ni crear proyectos) y nada se duplica."""
    if not _hay_imagen():
        return
    from rawflow.pipeline import Pipeline
    ev = _evento_tandas(40)
    dngs = ev / core.OUTPUT_SUBFOLDER
    for i in range(40):
        write(dngs / f"DSC{1000 + i}-DxO_DeepPRIME XD3.dng", b"DNG+imagen " + core.IMAGEN_MARK)
    (dngs / ".rawflow_imagen_ok").write_text("ok", encoding="utf-8")
    for i in range(12):
        write(core.event_of_dngs(dngs) / core.IMAGEN_SUBFOLDER / f"DSC{1000 + i}.jpg", b"J" * 1000 + b" " + core.IMAGEN_MARK)
    with _Falsos() as f:
        p = _correr(ev, 3)
    assert "failed_step" not in p.summary, p.summary
    assert f.ediciones == [] and f.subidas == [], (f.ediciones, f.subidas)
    assert [(x[0], x[1]) for x in f.bridges] == [("Original/DNGs/Tanda 1", 28)], f.bridges
    assert not (core.event_of_dngs(dngs) / core.IMAGEN_SUBFOLDER).exists() and not Pipeline._tanda_dirs(dngs)   # (7-dic-2026) borrados al acabar
    assert sorted(int(q.stem) for q in fin_dir(ev).glob("*.jpg")) == list(range(1, 41))


@caso
def sin_tandas_evento_pequeno_igual_que_siempre():
    """Con pocas fotos no hay tandas: todo seguido como antes, y cada programa se cierra al acabar su paso."""
    if not _hay_imagen():
        return
    ev = _evento_tandas(8)
    with _Falsos() as f:
        (ev / core.OUTPUT_SUBFOLDER).mkdir(exist_ok=True)
        (ev / core.OUTPUT_SUBFOLDER / ".rawflow_imagen_ok").write_text("ok", encoding="utf-8")   # Imagen ya editó
        p = _correr(ev, core.STEP_DXO)
    assert "failed_step" not in p.summary, p.summary
    assert f.subidas == [] and [(x[0], x[1]) for x in f.bridges] == [(core.OUTPUT_SUBFOLDER, 8)], (f.subidas, f.bridges)
    assert f.quit_time("DxO PureRAW") < f.bridges[0][2] and f.quit_time("ImagenAI") < f.ret_calls[0][1]
    assert sorted(int(q.stem) for q in fin_dir(ev).glob("*.jpg")) == list(range(1, 9))


@caso
def tiempos_se_aprenden_con_lo_que_falta():
    """Al reanudar (como el evento real: DxO hizo 413 de 480 antes del corte), el tiempo de DxO se aprende con las
    fotos que hizo ESTA vez, no con el total del evento (si no, la siguiente estimación sale 7 veces corta). Igual
    Retouch4me con las que ya estaban retocadas."""
    if not _hay_imagen():
        return
    ev = _evento_tandas(50)
    dngs = ev / core.OUTPUT_SUBFOLDER
    for i in range(20):                                       # DxO hizo 20 antes del corte
        write(dngs / f"DSC{1000 + i}-DxO_DeepPRIME XD3.dng", b"DNG" * 100)
    (dngs / ".rawflow_imagen_ok").write_text("ok", encoding="utf-8")
    for i in range(5):                                        # y Retouch4me, 5 (con Imagen, como las de verdad)
        write(ev / core.FINAL_SUBFOLDER / f"DSC{1000 + i}.jpg", b"F" * 1000 + b" " + core.IMAGEN_MARK)
    with _Falsos() as f:
        p = _correr(ev, core.STEP_DXO)
    assert "failed_step" not in p.summary, p.summary
    assert p.work[core.STEP_DXO] == (30, 30 * 64), p.work                 # 30 RAW de 64 bytes
    assert p.work[4][0] == 45, p.work
    assert [c[0] for c in f.ret_calls] == [45], f.ret_calls
    assert sorted(int(q.stem) for q in entregadas(ev).glob("*.jpg")) == list(range(1, 51))


@caso
def opcion_marcada_se_lee_con_vineta():
    """Imagen recuerda «Carpeta» y la marca: el OCR lee «• Carpeta». La búsqueda exacta la tiene que encontrar
    (por eso se paró el evento real en «Nuevo proyecto»), pero sin confundir textos más largos."""
    from rawflow import imagen_ui as u
    s = u.Screen.__new__(u.Screen)
    boxes = [{"t": "• Carpeta", "x": 459, "y": 234, "w": 60, "h": 14},
             {"t": "Elige una carpeta", "x": 558, "y": 368, "w": 120, "h": 14}]
    assert [b["t"] for b in s.find("Carpeta", exact=True, boxes=boxes)] == ["• Carpeta"]
    assert s.find("Elige", exact=True, boxes=boxes) == []


@caso
def dxo_aviso_modulos_opticos():
    """DxO parado en «Módulos ópticos DxO» (equipo nuevo): se pulsa «Guardar» (descargar el módulo que propone
    PureRAW). Cajas = lo que leyó el OCR del aviso real con la Nikon Z6 II + 28-75. Sin aviso, no se toca nada."""
    from rawflow import imagen_ui as u
    real = [{"t": "DxO PureRAW 6", "x": 40, "y": 2, "w": 90, "h": 12},
            {"t": "Módulos ópticos DxO", "x": 342, "y": 231, "w": 150, "h": 20},
            {"t": "Para aplicar correcciones ópticas personalizadas específicas de sus equipos, se necesitan",
             "x": 342, "y": 268, "w": 500, "h": 12},
            {"t": "• Nikon Z6 II + Nikkor Z 28-75mm F2.8 (RAW)", "x": 350, "y": 369, "w": 300, "h": 14},
            {"t": "Para descargar", "x": 792, "y": 369, "w": 90, "h": 14},
            {"t": "Cancelar", "x": 760, "y": 530, "w": 40, "h": 14},
            {"t": "Guardar", "x": 852, "y": 529, "w": 44, "h": 14}]
    clicks, screens = [], {"boxes": real}

    class FakeScreen:
        def __init__(self, *a, **k):
            pass

        def ocr(self):
            return screens["boxes"]

        def click(self, x, y, n=1):
            clicks.append((round(x), round(y)))
    orig = (u.Screen, u.check_permissions, u.subprocess.run)
    u.Screen, u.check_permissions = FakeScreen, (lambda: "")
    u.subprocess.run = lambda *a, **k: None
    try:
        assert u.dxo_modules_dialog(lambda m: None) == "Nikon Z6 II + Nikkor Z 28-75mm F2.8 (RAW)"
        assert clicks == [(874, 536)], clicks                    # el centro de «Guardar»
        screens["boxes"] = [b for b in real if "dulos" not in b["t"]]
        assert u.dxo_modules_dialog(lambda m: None) is None and len(clicks) == 1
    finally:
        u.Screen, u.check_permissions, u.subprocess.run = orig


def _raw_falso(path: Path, bgr, fecha: str = "2026:11:15 18:30:05", subseg: str = "37", orient: int = 6) -> Path:
    """Un «RAW» mínimo con la estructura de un NEF: TIFF con su JPEG incrustado en un sub-IFD, la orientación y los
    datos de la toma (hora con centésimas, f/2.8, 1/200 s, ISO 400)."""
    import struct
    import cv2
    jpg = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()
    fecha_b = fecha.encode() + b"\0"

    def ifd(entries, nxt=0):
        return struct.pack("<H", len(entries)) + b"".join(entries) + struct.pack("<I", nxt)

    def e(tag, typ, count, value):
        return struct.pack("<HHI", tag, typ, count) + (value if isinstance(value, bytes) else struct.pack("<I", value))
    o_ifd0 = 8
    o_sub = o_ifd0 + 2 + 3 * 12 + 4
    o_exif = o_sub + 2 + 2 * 12 + 4
    o_data = o_exif + 2 + 5 * 12 + 4
    o_vel, o_f, o_fecha = o_data, o_data + 8, o_data + 16
    o_jpg = o_fecha + len(fecha_b)
    body = b"II*\0" + struct.pack("<I", o_ifd0)
    body += ifd([e(0x0112, 3, 1, struct.pack("<HH", orient, 0)), e(0x014A, 4, 1, o_sub), e(0x8769, 4, 1, o_exif)])
    body += ifd([e(0x0201, 4, 1, o_jpg), e(0x0202, 4, 1, len(jpg))])
    body += ifd([e(0x829A, 5, 1, o_vel), e(0x829D, 5, 1, o_f), e(0x8827, 3, 1, struct.pack("<HH", 400, 0)),
                 e(0x9003, 2, len(fecha_b), o_fecha), e(0x9291, 2, len(subseg) + 1, (subseg.encode() + b"\0\0\0\0")[:4])])
    body += struct.pack("<II", 1, 200) + struct.pack("<II", 28, 10) + fecha_b + jpg
    return write(path, body)


@caso
def seleccion_ia_en_windows():
    """Motor de Windows de la Selección IA (rawflow/seleccion_win.py, con OpenCV): lee de un RAW su vista previa ya
    derecha, la hora con centésimas y la exposición; da las medidas en la escala de Vision; y con dos tomas iguales
    seguidas, las reglas de siempre apartan una como repetida. (Sin OpenCV —en el Mac— no se usa: se salta.)"""
    import math
    from rawflow import seleccion as S, seleccion_win as W
    if not W.available()[0]:
        return
    import cv2
    import numpy as np
    d = fresh("sel_win")
    y, x = np.mgrid[0:200, 0:300]
    img = np.dstack([(x * 255 // 300), (y * 255 // 200), ((x + y) % 256)]).astype(np.uint8)
    cv2.circle(img, (150, 100), 50, (255, 255, 255), -1)
    a = _raw_falso(d / "DSC_0001.NEF", img)
    big, info = W.read_raw(a)
    assert big is not None and big.shape[:2] == (300, 200), None if big is None else big.shape    # girada (orientación 6)
    assert abs(info["t"] % 1 - 0.37) < 1e-6, info                                              # centésimas de la hora
    assert abs(info["ev"] - (math.log2(2.8 * 2.8 * 200) - 2)) < 1e-6, info                       # f/2.8, 1/200 s, ISO 400
    assert W.read_raw(write(d / "basura.NEF", b"esto no es una foto" * 50))[0] is None
    # escala de Vision: sin saltos, y los umbrales de las reglas caen donde se calibró
    assert abs(W._to_vision(0.37, 0.0) - 0.16) < 1e-9 and W._to_vision(0.0, 0.0) == 0.0
    vals = [W._to_vision(k / 100, 0.0) for k in range(0, 160)]
    assert all(q >= p for p, q in zip(vals, vals[1:])), "el parecido tiene que crecer siempre"
    assert W._to_vision(0.2, 0.3) > W._to_vision(0.2, 0.0)                # otra composición = más distintas
    elipse = [(100 * math.cos(t), 30 * math.sin(t)) for t in (k * math.pi / 8 for k in range(16))]
    girada = [(px * math.cos(0.5) - py * math.sin(0.5), px * math.sin(0.5) + py * math.cos(0.5)) for px, py in elipse]
    assert abs(W._eye_ratio(elipse) - 0.3) < 0.01 and abs(W._eye_ratio(girada) - 0.3) < 0.01      # cabeza ladeada: igual
    st = W.region_stats(np.zeros((40, 60), np.uint8))
    assert st["lum"] == 0 and st["negro"] == 100 and st["nit"] == 0, st
    # dos tomas iguales a 1 s y otra distinta 2 min después → una repetida apartada; la distinta y la negra aparte
    _raw_falso(d / "DSC_0002.NEF", img, fecha="2026:11:15 18:30:06")
    # (una gris lisa no vale de «distinta»: desde el 26-nov-2026 eso es una toma a la pared)
    otra = np.ascontiguousarray(img[::-1, ::-1, ::-1])
    cv2.rectangle(otra, (20, 20), (120, 90), (0, 0, 0), -1)
    _raw_falso(d / "DSC_0003.NEF", otra, fecha="2026:11:15 18:32:10")
    _raw_falso(d / "DSC_0004.NEF", np.zeros((200, 300, 3), np.uint8), fecha="2026:11:15 18:40:00")
    # (23-dic-2026) sin la IA local, aunque esté en este PC: cargar CLIP en la tarjeta gráfica tardaba hasta 2 min y le
    # quitaba 3 GB a lo que hubiera en marcha; aquí se prueban las cuentas de OpenCV, iguales en todos los equipos
    from unittest import mock
    with mock.patch.dict(os.environ, {"RAWFLOW_CLIP": "0", "RAWFLOW_GEMMA": "0"}):
        rows = W.analyze([str(d / f"DSC_000{k}.NEF") for k in (1, 2, 3, 4)])
    assert [r.get("error") for r in rows] == [None] * 4 and rows[1]["dist_prev"] < 0.05 < rows[2]["dist_prev"], rows
    assert all(k in rows[0] for k in ("foto", "t", "ev", "lum", "negro", "quemado", "desv", "nit", "caras", "personas"))
    dec = S.decide(rows)
    assert sorted(dec) == ["DSC_0002.NEF", "DSC_0004.NEF"] or sorted(dec) == ["DSC_0001.NEF", "DSC_0004.NEF"], dec
    assert any(v.startswith("repetida") for v in dec.values()) and "negra" in dec["DSC_0004.NEF"], dec
    assert S.engine() == ("win" if core.SYSTEM == "Windows" else S.engine())


@caso
def luminar_lee_las_seleccionadas():
    """Menú Exportar de Luminar con 411 fotos (25-nov-2026): el OCR leía «41 seleccionadas» y el paso 6 fallaba 3
    veces. Una cifra comida o el número partido cuentan como n (solo con 3+ cifras); otro número, no."""
    from rawflow.luminar_win import _count
    assert [_count(t, 411) for t in ("411 seleccionadas", "41 seleccionadas", "41 1 seleccionadas",
                                     "0 seleccionadas", "Ninguna seleccionada", "12 seleccionadas")] == [411, 411, 411, 0, 0, 12]
    assert _count("4 seleccionadas", 41) == 4 and _count("1.234 seleccionadas", 1234) == 1234


# ---------------------------------------------------------------- ejecutar
@caso
def barrido_respeta_claude_y_sus_herramientas():
    """El barrido de segundo plano no cierra Claude NI lo que cuelga de él (node, pwsh, python…): 25-nov-2026 las
    cerraba y Claude se quedaba sin poder vigilar el evento. Lo demás (Adobe, un python suelto) sí. Simulado."""
    from rawflow import pipeline as pl
    import psutil
    yo = psutil.Process().username()
    tabla = {100: ("claude.exe", r"C:\Apps\Claude\claude.exe", 1), 101: ("node.exe", r"C:\Apps\node\node.exe", 100),
             102: ("pwsh.exe", r"C:\PS\pwsh.exe", 101), 103: ("python.exe", r"C:\Py\python.exe", 102),
             200: ("python.exe", r"C:\Py\python.exe", 1), 201: ("CoreSync.exe", r"C:\Adobe\CoreSync.exe", 1)}

    class P:
        def __init__(self, pid):
            n, e, pp = tabla[pid]
            self.pid, self.info = pid, {"pid": pid, "ppid": pp, "name": n, "exe": e, "username": yo}
    vistos = []
    orig = (psutil.process_iter, pl._own_tree)
    psutil.process_iter, pl._own_tree = (lambda attrs=None: [P(k) for k in tabla]), (lambda: set())
    try:
        pl.background_sweep(lambda m: None, filtro=lambda p: vistos.append(p.pid) or False)
    finally:
        psutil.process_iter, pl._own_tree = orig
    assert sorted(vistos) == [200, 201], vistos


@caso
def pruebas_no_tocan_tus_ajustes_ni_tu_registro():
    """26-nov-2026: al compilar, las pruebas escribían en el registro.log de verdad y cambiaban ajustes (la pantalla
    donde se abre). En modo pruebas, registro y ajustes van a una carpeta temporal."""
    from rawflow import app as ra
    s = ra.user_settings()
    assert s.format().name == "IniFormat" and "RawFlow-pruebas" in s.fileName(), s.fileName()
    assert "RawFlow-pruebas" in str(ra.MainWindow.LOG), ra.MainWindow.LOG


@caso
def espacio_para_el_evento_entero():
    """26-nov-2026: un evento ocupa ~3,2 veces sus RAW (medido en «25 nov 2026»: 31,4 → 99,3 GB). RawFlow pide eso y
    un margen antes de copiar nada. (7-dic-2026) Con el DNG comprimido (0,33× el RAW en vez de 1,3×, para todas las
    fotos) ese evento serían ~77 GB: 99,3 − 40,8 de DNG sin comprimir + 18,8 contándolos a 0,6×."""
    from rawflow import app as ra
    raw = 31.4 * 1024 ** 3
    assert raw * ra.SPACE_FACTOR + ra.SPACE_MARGIN > 77.3 * 1024 ** 3


@caso
def copia_de_seguridad_de_lo_que_se_entrega():
    """26-nov-2026: al terminar bien, las fotos finales y los videos se copian a la carpeta elegida; lo que ya estaba
    no se repite, y nada queda a medias («.copiando»)."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from rawflow import app as ra
    d = fresh("copia")
    fin = d / "ev" / "3 Fotos finales"
    pres = d / "ev" / "4 Presentación de fotos"
    write(fin / "1.jpg", b"A" * 100)
    write(fin / "2.jpg", b"B" * 200)
    write(pres / "Presentación horizontal.mp4", b"V" * 300)
    dest = d / "copia" / "ev"
    res = []
    w = ra.BackupWorker([fin, pres], dest)
    w.done.connect(lambda ok, m: res.append((ok, m)))
    w.run()                                            # (en el mismo hilo: sin esperar)
    assert res and res[0][0], res
    assert (dest / fin.name / "2.jpg").read_bytes() == b"B" * 200
    assert (dest / pres.name / "Presentación horizontal.mp4").stat().st_size == 300
    assert not list(dest.rglob("*.copiando"))
    res.clear()
    w2 = ra.BackupWorker([fin, pres], dest)
    w2.done.connect(lambda ok, m: res.append((ok, m)))
    w2.run()
    assert res[0][0] and "3 ya estaban" in res[0][1], res


@caso
def modo_tranquilo_no_cierra_tus_programas():
    """26-nov-2026 (prueba de 5 fotos): con el modo tranquilo, RawFlow cerró DaVinci Resolve (a la fuerza: preguntaba
    algo). 11-dic-2026, el usuario: «cierra lo que solo quita rendimiento; deja Google, Claude y Tráiler Cinema»: con
    el modo tranquilo SÍ se cierra, pero en modo suave (gentle): lo que pregunta «¿guardar?» no se fuerza, y Resolve,
    Chrome, Claude y Tráiler se quedan (eso lo mira la prueba 151 de pruebas_rawflow)."""
    if sys.platform != "win32":
        return
    import os
    from rawflow import pipeline as pl, winscreen as ws
    llamadas = []
    guardado, env = pl.quit_other_apps_windows, os.environ.get("RAWFLOW_SIN_APPS")
    pl.quit_other_apps_windows = lambda *a, **k: llamadas.append(k.get("gentle")) or {}
    os.environ["RAWFLOW_SIN_APPS"] = "0"
    try:
        ws.set_work(ws.monitors()[0], quiet=True)
        pl.quit_other_apps(lambda m: None)
        ws.set_work(ws.monitors()[0], quiet=False)
        pl.quit_other_apps(lambda m: None)
        assert llamadas == [True, False], llamadas
    finally:
        ws.set_work(None, quiet=False)
        pl.quit_other_apps_windows = guardado
        if env is None:
            os.environ.pop("RAWFLOW_SIN_APPS", None)
        else:
            os.environ["RAWFLOW_SIN_APPS"] = env


@caso
def modo_tranquilo_monitor_izquierdo():
    """26-nov-2026, el usuario: «todo en el monitor de la izquierda, debajo de la pantalla de proceso, y el otro libre;
    que no me cambies el ratón». Lo que no necesita apps abiertas: se activa y se apaga, el teclado no se devuelve
    a mitad de una acción, lo que manda RawFlow no cuenta como «la persona está usando el ratón», y sin modo
    tranquilo nada cambia (ni espera ni mueve nada). La prueba con ventanas de verdad se hizo en vivo."""
    if sys.platform != "win32":
        return
    import time
    from rawflow import winscreen as ws
    mons = ws.monitors()
    assert mons and all(m[2] > 0 and m[3] > 0 for m in mons) and mons == sorted(mons), mons
    ws.set_work(None, quiet=False)
    assert not ws.QUIET[0]
    t0 = time.monotonic()
    ws.wait_user_idle()                                   # sin modo tranquilo: no espera nada
    ws.begin_action(); ws.end_action()
    assert time.monotonic() - t0 < 0.05 and not ws._FOCUS["busy"]
    assert ws.keep_on_work("notepad.exe") == 0
    ws.set_work(mons[0], quiet=True)
    try:
        assert ws.QUIET[0] and ws.WORK[0] == mons[0]
        ws._FOCUS["user"] = None
        ws.begin_action()
        assert ws._FOCUS["busy"]                         # durante la acción el teclado no se devuelve
        ok = False                                       # (si la persona usa el PC mientras se compila, su ratón SÍ
        for _ in range(10):                              # cuenta: se repite hasta pillar un momento quieto)
            ws._send(ws._key(0x87), ws._key(0x87, True))  # (F24: nadie la usa) → lo último lo mandó RawFlow
            time.sleep(0.05)
            if not ws.user_active(400):
                ok = True
                break
            time.sleep(0.5)
        assert ok, "lo que manda RawFlow no es la persona"
        ws.end_action()
        assert not ws._FOCUS["busy"] and ws._FOCUS["last"] > 0
    finally:
        ws.set_work(None, quiet=False)
    assert not ws.QUIET[0] and ws.WORK[0] is None


@caso
def clip_de_trailer_borrosa_y_suelo():
    """3-dic-2026: con el CLIP de Tráiler automático, la Selección IA aparta las borrosas que se colaban (aunque YuNet
    vea una cara) y las tomas al suelo; sin CLIP (o con poca confianza) todo sigue como antes."""
    from rawflow import seleccion as s
    cara = {"px": 120, "nitn": 0.117, "x": 0.4, "y": 0.3, "w": 0.05, "h": 0.07}
    borrosa = {"foto": "DSC04959.ARW", "nitz": 0.016, "caras": [cara], "personas": 1, "clip_borrosa": 0.90}
    assert s._zone_blur(borrosa).startswith(s.BLUR_WHY), s._zone_blur(borrosa)
    # la buena más cercana medida (DSC04568, «30 nov 2026»): CLIP 0,81 sin caras, con algo nítido (nitz 0,099)
    assert not s._zone_blur({"foto": "DSC04568.ARW", "nitz": 0.0993, "caras": [], "clip_borrosa": 0.81})
    assert not s._zone_blur({**borrosa, "nitz": 0.099})                 # con algo nítido (bokeh), no
    # 6-dic-2026 (CLIP_SOFT): CLIP algo seguro + nada nítido + ninguna cara nítida = borrosa (DSC04909: 0,77 / 0,030
    # / cara 0,074); con la cara nítida (DSC05038, 0,136… o más) o con CLIP bajo (≤ 0,16 en las buenas), no
    medio = {**borrosa, "nitz": 0.030, "clip_borrosa": 0.40, "caras": [{**cara, "nitn": 0.074}]}
    assert s._zone_blur(medio).startswith(s.BLUR_WHY), s._zone_blur(medio)
    assert not s._zone_blur({**medio, "caras": [{**cara, "nitn": 0.16}]})
    assert not s._zone_blur({**medio, "clip_borrosa": 0.16})
    assert not s._zone_blur({**medio, "nitz": 0.08})
    assert not s._zone_blur({k: v for k, v in borrosa.items() if k != "clip_borrosa"})   # sin CLIP: como antes
    # 7-dic-2026 (CLIP_FACE_SUM): CLIP en la foto + SigLIP2 en la cara ≥ 1,20 con la mejor cara en la zona dudosa
    # (DSC04908: 0,50 + 0,78, cara 0,096, fondo nítido); la nítida más alta (DSC04725: 0,48 + 0,71) no; cara nítida
    # (≥ 0,16) o sin «clip_cara» (Mac, o sin SigLIP2): como antes
    foco = {**borrosa, "nitz": 0.5, "clip_borrosa": 0.50, "clip_cara": 0.78, "caras": [{**cara, "nitn": 0.096}]}
    assert s._zone_blur(foco).startswith(s.BLUR_WHY), s._zone_blur(foco)
    assert not s._zone_blur({**foco, "clip_borrosa": 0.48, "clip_cara": 0.71})
    assert not s._zone_blur({**foco, "caras": [{**cara, "nitn": 0.16}]})
    assert not s._zone_blur({k: v for k, v in foco.items() if k != "clip_cara"})
    # 7-dic-2026 (4.68, CLIP_EYES_*): SigLIP2 large en los ojos − 10 × nitn ≥ 3,70 con la mejor cara < 0,25 (IMG_9787:
    # 6,60 − 0,90); la nítida más alta (DSC05122) da 3,55; con otra cara nítida (≥ 0,50) de al menos la mitad de lado
    # (≥ 0,35: los novios detrás de alguien movido de paso, OSZ_0309) o sin «clip_ojos» (sin el large, o Mac): no
    ojo = {**borrosa, "nitz": 0.29, "clip_borrosa": 0.0, "caras": [{**cara, "px": 259, "nitn": 0.090}],
           "clip_ojos": 6.60}
    assert s._zone_blur(ojo) == "desenfocada o movida: los ojos se ven borrosos a tamaño real", s._zone_blur(ojo)
    assert not s._zone_blur({**ojo, "clip_ojos": 4.50})                          # 4,50 − 0,90 = 3,60 < 3,70
    assert not s._zone_blur({**ojo, "caras": [{**cara, "px": 259, "nitn": 0.25}]})
    lejos = {**cara, "px": 181, "nitn": 0.85, "x": 0.6, "w": 0.03, "h": 0.04}   # más chica: no es cara principal
    assert not s._zone_blur({**ojo, "caras": ojo["caras"] + [lejos]})
    assert s._zone_blur({**ojo, "caras": ojo["caras"] + [{**lejos, "px": 120}]}).startswith(s.BLUR_WHY)
    assert s._zone_blur({**ojo, "caras": ojo["caras"] + [{**lejos, "nitn": 0.30}]}).startswith(s.BLUR_WHY)
    assert not s._zone_blur({k: v for k, v in ojo.items() if k != "clip_ojos"})
    suelo ={"foto": "DSC04347.ARW", "lum": 90, "negro": 2, "quemado": 0, "desv": 40, "caras": [], "personas": 0,
             "clip_suelo": 0.99}
    assert s.kind(s._accidental(suelo)) == "piso", s._accidental(suelo)
    assert not s._accidental({**suelo, "clip_suelo": 0.91})             # pista LED del XV «26 nov»: 0,909
    assert not s._accidental({**suelo, "caras": [cara], "personas": 1})  # con gente, nunca «al piso»
    if sys.platform != "win32":                       # CLIP de Windows (numpy/OpenCV): en el Mac no se instalan
        return
    from rawflow import clip_win
    import numpy as np
    assert clip_win.crop(np.zeros((1067, 1600, 3), np.uint8)).shape == (224, 224, 3)
    # la cara más nítida a tamaño real: 224×224 RGB; sin caras de ≥60 px, None (no se manda)
    big = np.zeros((4000, 6000, 3), np.uint8)
    big[1300:1500, 2500:2700] = (10, 20, 200)                          # la cara nítida (BGR rojo → RGB)
    fs = [{**cara, "nitn": 0.05, "x": 0.1}, {**cara, "nitn": 0.12, "x": 0.42, "y": 0.33}]
    c = clip_win.crop_cara(big, fs)
    assert c.shape == (224, 224, 3) and c[112, 112].tolist() == [200, 20, 10], (c.shape, c[112, 112])
    assert clip_win.crop_cara(big, [{**cara, "px": 40}]) is None and clip_win.crop_cara(big, []) is None
    c3 = clip_win.crop_cara(big, fs, clip_win.LADO_L)                  # (4.68) la misma zona a 384 para el large
    assert c3.shape == (384, 384, 3) and c3[192, 192].tolist() == [200, 20, 10], (c3.shape, c3[192, 192])
    # lo que se manda al ayudante: número + foto + 1 + cara, o número + foto + 0 (sin cara)
    falso = clip_win.Clip.__new__(clip_win.Clip)
    falso.ok, falso.q = True, __import__("queue").Queue()
    foto = np.zeros((224, 224, 3), np.uint8)
    falso.add(7, (foto, c))
    falso.add(8, (foto, None))
    falso.add(9, foto)
    falso.add(10, (foto, c, c3))
    falso.add(11, (foto, None, None))
    a, b, d, e, g = falso.q.get(), falso.q.get(), falso.q.get(), falso.q.get(), falso.q.get()
    assert len(a) == 4 + 2 * 224 * 224 * 3 + 1 and a[4 + 224 * 224 * 3] == 1, len(a)
    assert len(b) == len(d) == 4 + 224 * 224 * 3 + 1 and b[-1] == 0 and b[4:] == d[4:]
    # (4.68) marca 3 = cara a 224 + la misma a 384 (SigLIP2 large); sin caras, igual que antes
    assert len(e) == 4 + 2 * 224 * 224 * 3 + 1 + 384 * 384 * 3 and e[4 + 224 * 224 * 3] == 3, len(e)
    assert g[4:] == b[4:]
    os.environ["RAWFLOW_CLIP"] = "0"
    try:
        assert clip_win.Clip.start() is None
    finally:
        os.environ.pop("RAWFLOW_CLIP", None)


@caso
def numero_gigante_de_la_pantalla_de_proceso():
    """4-dic-2026: el número enorme sale de lo que ya cuenta el paso («601 de 838 retocadas», «12,3 GB de 45,1 GB»),
    nunca de «intento 1 de 3» ni «Paso 1 de 7», ni de un texto que llegó en el paso anterior; si no hay cuenta, el %."""
    import time as _t
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from rawflow import live, runscreen
    from rawflow.pipeline import STEPS
    rs = runscreen.RunScreen(STEPS)
    live.reset()
    try:
        rs.set_step(4, "run")
        rs.set_texts(status="Retouch4me retocando 838 fotos…", detail="Retouch4me: 601 de 838 retocadas · quedan 54:54")
        assert rs._count(4) == ("601", "/ 838"), rs._count(4)
        rs.set_texts(detail="Se trabó (Luminar). Reparando… intento 1 de 3")
        assert rs._count_now(4) is None, rs._count_now(4)              # «intento 1 de 3» no es la cuenta…
        assert rs._count(4) == ("601", "/ 838"), rs._count(4)          # …y se queda la última de este paso
        rs.set_texts(detail="✓ comprobado · paso 4: 838 de 838 con Imagen · comprobadas una a una")
        assert rs._count_now(4) is None, rs._count_now(4)              # un resumen, no avance
        rs.set_texts(detail="Retouch4me: 661 ya estaban hechas; sigo con las 177 que faltan.")
        assert rs._count(4) == ("661", "/ 838"), rs._count(4)          # (evento real del 30-nov)
        for a, b, dice in ((1, 4, "1 ya estaba hecha; sigo con las 4 que faltan."),
                           (4, 1, "4 ya estaban hechas; sigo con la 1 que falta.")):          # (23-dic-2026)
            assert core.resume_text(a, b) == dice
            rs.set_texts(detail="Retouch4me: " + dice)
            assert rs._count(4) == (str(a), "/ 5"), rs._count(4)
        rs.set_texts(detail="Retouch4me: " + core.resume_text(661, 177))
        assert rs._count(4) == ("661", "/ 838"), rs._count(4)
        live.set("ret", "838 de 838 fotos")
        rs.set_step(4, "done")
        assert "ret" not in dict(live.lanes())                          # al acabar el paso se quita de «EN MARCHA»
        rs.set_step(4, "run")
        rs.set_texts(status="Retouch4me retocando 838 fotos…")       # (el estado llega después de empezar el paso)
        rs.set_step_frac(0.5)
        assert rs._count(4) == ("419", "/ 838"), rs._count(4)    # el % de «retocando 838 fotos», en fotos
        rs.set_texts(status="Retouch4me trabajando…")
        assert rs._count(4) == ("50", "%"), rs._count(4)          # sin cuántas son: el %
        rs.set_step(1, "run")
        rs.set_texts(status="Selección IA: separando 1,917 fotos en buenas y malas…")
        rs.set_step_frac(0.25)
        assert rs._count(1) == ("479", "/ 1,917"), rs._count(1)
        live.set("subida", "18.0 MB/s  ·  120 de 980 MB")
        rs.set_step(3, "run")
        assert rs._count(3) == ("120", "de 980 MB"), rs._count(3)
        live.set("ret", "1,204 de 1,500 fotos  ·  15 s por foto")
        assert rs._count(4) == ("1,204", "/ 1,500"), rs._count(4)
        rs.set_step(0, "run")
        live.set("mover", "182 MB/s  ·  12,3 GB de 45,1 GB")
        rs.set_texts(status="Paso 1 de 7 · Mover…")
        assert rs._count(0) == ("12,3", "de 45,1 GB"), rs._count(0)
        # 9-dic-2026 (evento real «XV años»): en Imagen salía «145 / 233» (el % del paso en fotos) con 0 editadas
        live.reset()
        imagen = [i for i, s in enumerate(STEPS) if s[0] == "Imagen AI"][0]
        rs.set_step(imagen, "run")
        rs.set_texts(status="Imagen AI editando 233 fotos…", detail="Imagen: descargando ediciones a los DNG…")
        rs.set_step_frac(0.622)
        assert rs._count_now(imagen) is None, rs._count_now(imagen)        # sin cuenta real: reloj y lo que falta
        live.set("subida", "18.0 MB/s  ·  45 %  ·  quedan 2:10")
        assert rs._count_now(imagen) == ("45", "%"), rs._count_now(imagen)   # la subida: su % real
        live.set("subida", "")
        live.set("imagen", "descargando las ediciones: 0 de 233 fotos")
        assert rs._count(imagen) == ("0", "/ 233"), rs._count(imagen)        # la de verdad, contada DNG a DNG
        live.set("imagen", "descargando las ediciones: 141 de 233 fotos")
        assert rs._count(imagen) == ("141", "/ 233"), rs._count(imagen)
        live.reset()
        rs.step_frac = -1.0
        rs.changed[0] = _t.monotonic() + 5                       # un texto de ANTES de empezar el paso no vale
        rs.detail, rs.detail_t = "Retouch4me: 838 de 838 retocadas", _t.monotonic()
        assert rs._count(0) is None
    finally:
        live.reset()
        rs.deleteLater()


@caso
def jpeg_sin_imagen_se_guarda_y_se_rehace_al_momento():
    """9-dic-2026 («XV años»): Bridge sacó IMG_1408.jpg sin las ediciones de Imagen; el arreglo lo BORRÓ y repitió el
    paso entero (1,5 min y un «reintento» en pantalla). Ahora el JPEG malo queda en «diagnostico» con su .txt (XMP del
    JPEG y del DNG) y Bridge rehace SOLO ese, al momento, con Bridge abierto; los buenos no se tocan."""
    import tempfile
    import types
    from rawflow import imagen_win as iw
    tmp = Path(tempfile.mkdtemp())
    ev = tmp / "XV"
    dng_dir, out = ev / core.OUTPUT_SUBFOLDER, ev / core.IMAGEN_SUBFOLDER
    dng_dir.mkdir(parents=True)
    out.mkdir(parents=True)
    xmp = b"<x:xmpmeta><rdf:Description crs:Temperature=\"5200\" crs:Exposure2012=\"+0.30\"/></x:xmpmeta>"
    dngs = []
    for name in ("IMG_1402", "IMG_1405", "IMG_1408"):
        q = dng_dir / f"{name}-DxO_DeepPRIME XD3.dng"
        q.write_bytes(b"II*\x00" + b"0" * 32 + xmp)
        dngs.append(q)
        j = out / f"{name}.jpg"
        j.write_bytes(b"\xff\xd8" + b"1" * 64 + (b"" if name == "IMG_1408" else xmp))
    said, rounds = [], []

    def fake_export(s, d, o, expected, progress=lambda f: None):
        rounds.append(sorted(p.name for p in o.glob("*.jpg")))
        for q in dngs:
            j = o / (core.dng_base(q).upper() + ".jpg")
            if not j.exists():
                j.write_bytes(b"\xff\xd8" + b"1" * 64 + xmp)
        return len(list(o.glob("*.jpg")))
    orig = iw.bridge_export
    iw.bridge_export = fake_export
    try:
        bueno = (out / "IMG_1402.jpg").stat().st_mtime_ns
        iw._repair_without_imagen(types.SimpleNamespace(log=said.append), dng_dir, out, dngs)
        assert rounds == [["IMG_1402.jpg", "IMG_1405.jpg"]], rounds        # una vuelta, sin el malo
        assert not iw._jpgs_without_imagen(out, dngs)                        # los 3 con Imagen
        assert (out / "IMG_1402.jpg").stat().st_mtime_ns == bueno           # el bueno, intacto
        guardados = list(core.diag_dir().glob("*-jpeg-sin-imagen-IMG_1408.jpg"))
        assert guardados, list(core.diag_dir().glob("*"))
        txt = Path(str(guardados[0])[:-4] + ".txt").read_text(encoding="utf-8")
        assert "IMG_1408-DxO" in txt and "con Imagen: True" in txt and "Temperature" in txt, txt
        assert any("IMG_1408.jpg" in t and "diagnostico" in t and "vuelta 1" in t for t in said), said
        # y si todo está bien, no se exporta nada
        rounds.clear()
        iw._repair_without_imagen(types.SimpleNamespace(log=said.append), dng_dir, out, dngs)
        assert rounds == [], rounds
    finally:
        iw.bridge_export = orig
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(core.diag_dir(), ignore_errors=True)


@caso
def selector_de_carpetas_con_la_ruta_ya_escrita():
    """9-dic-2026 («Boda - 9 dic 2026», 740 fotos): el selector de Imagen se quedó abierto con la ruta escrita y el OCR
    leía «Carpeta: C:\\Users\\…\\DNGs» en UNA caja: los intentos 2, 3 y 4 no veían «Carpeta:» y el paso acabó en «No se
    abrió el selector de carpetas». Ahora vale el rótulo pegado a la ruta, y el clic va dentro de esa caja."""
    from rawflow import imagen_win as iw
    rect = (-1920, 461, 1920, 1080)
    sola = {"t": "Carpeta:", "x": -1782, "y": 1458, "w": 60, "h": 14}
    pegada = {"t": r"Carpeta: C:\Users\aleja\Desktop\Boda - 9 dic 2026\Original\DNGs", "x": -1782, "y": 1458,
              "w": 420, "h": 14}
    boton = {"t": "Elegir carpeta", "x": -244, "y": 1487, "w": 80, "h": 14}
    titulo = {"t": "Seleccionar carpeta", "x": -1909, "y": 472, "w": 120, "h": 14}
    lab, btn = iw._picker_parts([titulo, pegada, boton], rect)
    assert lab == [pegada] and btn == [boton], (lab, btn)                 # el título (arriba) no cuenta
    lab, btn = iw._picker_parts([titulo, sola, boton], rect)
    assert lab == [sola] and btn == [boton], (lab, btn)
    assert iw._picker_parts([pegada, boton], None) == ([], [])
    assert not iw._is_folder_label("Carpetas recientes") and not iw._is_folder_label("Nueva carpeta")
    x, _y = iw._field_point(sola)
    assert x > sola["x"] + sola["w"], x                                    # a la derecha del rótulo
    x, _y = iw._field_point(pegada)
    assert pegada["x"] < x < pegada["x"] + pegada["w"], x                  # dentro de la caja con la ruta


@caso
def apps_del_evento_al_monitor_izquierdo():
    """9-dic-2026, el usuario: «todos los programas que vayas usando pásalos al monitor izquierdo sin excepción, así
    no me tocan el monitor derecho». Las apps del evento (aunque no estén en APP_EXES) van al de trabajo; las de la
    persona no se mueven, y lo que está en el monitor derecho nunca cuenta como «tapa la ventana» (no se minimiza)."""
    from rawflow import winscreen as ws
    old = (ws.QUIET[0], ws.WORK[0], ws.windows, ws.keep_on_work, set(ws.APP_EXES))
    movidas = []
    try:
        ws.QUIET[0], ws.WORK[0] = True, (-1920, 461, 1920, 1080)       # izquierdo; el derecho es el principal
        ws.APP_EXES.clear()
        ws.APP_EXES.add("adobe bridge.exe")
        ws.windows = lambda title_part="", exe="": [
            {"hwnd": 1, "exe": "chrome.exe", "rect": (-11, -11, 3462, 1462), "min": False},
            {"hwnd": 2, "exe": "ImagenAI.exe", "rect": (758, 156, 1923, 1128), "min": False},
            {"hwnd": 3, "exe": "ImagenAI.exe", "rect": (900, 300, 800, 600), "min": False},   # su selector
            {"hwnd": 4, "exe": "Adobe Bridge.exe", "rect": (100, 100, 1600, 900), "min": False},
            {"hwnd": 5, "exe": "Luminar Neo.exe", "rect": (-1900, 500, 1800, 1000), "min": False}]
        ws.keep_on_work = lambda exe, maximize=True: movidas.append((exe, maximize)) or 1
        n = ws.keep_apps_on_work(("imagenai", "adobe bridge", "luminar neo"))
        assert sorted(movidas) == [("adobe bridge.exe", False), ("imagenai.exe", False), ("luminar neo.exe", False)], movidas
        assert n == 3 and not any(e == "chrome.exe" for e, _ in movidas)
        assert not ws.on_work((-11, -11, 3462, 1462))                    # Chrome, a la derecha: no se toca
        assert ws.on_work((-1900, 500, 1800, 1000))
        ws.QUIET[0] = False
        movidas.clear()
        assert ws.keep_apps_on_work(("imagenai",)) == 0 and not movidas   # sin modo tranquilo, nada
        assert ws.on_work((-11, -11, 3462, 1462))
    finally:
        ws.QUIET[0], ws.WORK[0], ws.windows, ws.keep_on_work = old[:4]
        ws.APP_EXES.clear()
        ws.APP_EXES.update(old[4])


@caso
def cada_ventana_a_su_monitor_al_aparecer():
    """9-dic-2026, el usuario: «que ningún programa que abra o use vaya al monitor izquierdo y solo deja en el
    izquierdo los programas que usa RawFlow, siempre que abran del monitor izquierdo». Ventana que aparece: la de una
    app del evento, al de trabajo (sin activarla); la tuya, al tuyo; RawFlow, el escritorio o la barra, ni se tocan."""
    import time
    from rawflow import winscreen as ws
    if sys.platform != "win32":
        return
    for exe in ("imagenai.exe", "adobe bridge.exe", "luminar neo.exe", "retouch4me arams.exe", "jpegmini pro.exe",
                "dxo pureraw 5.exe", "cineslide.exe", "adobe_licensing_wf.exe", "adobe crash processor.exe"):
        assert ws.is_event_app(exe), exe
    for exe in ("chrome.exe", "explorer.exe", "claude.exe", "adobe premiere pro.exe", "photoshop.exe", ""):
        assert not ws.is_event_app(exe), exe
    izq, der = (-1920, 461, 1920, 1080), (0, 0, 3440, 1440)
    assert ws._target((758, 156, 1923, 1128), None, izq) == (-1900, 481, 1880, 1040)     # cabe entera, centrada
    x, y, w_, h_ = ws._target((-1800, 600, 800, 500), izq, der)                          # mismo sitio relativo
    assert (x, y, w_, h_) == (120, 139, 800, 500), (x, y, w_, h_)
    assert 0 <= x and x + w_ <= 3440 and 0 <= y and y + h_ <= 1440
    old = (ws.QUIET[0], ws.WORK[0], ws.MOVE_USERS[0], ws._exe_of_hwnd, ws.windows_rect, ws._move_into, ws.free_monitor,
           ws._held, ws.user32)
    movs = []

    class U:                                     # Windows simulado: todas de primer nivel, visibles, sin minimizar
        def __getattr__(self, name):
            return getattr(old[8], name)
        GetAncestor = staticmethod(lambda h, f: h)
        IsWindowVisible = staticmethod(lambda h: 1)
        IsIconic = staticmethod(lambda h: 0)
        GetClassNameW = staticmethod(lambda h, buf, n: buf.__setattr__("value", "Chrome_WidgetWin_1"))
        GetWindowLongW = staticmethod(lambda h, i: 0)
    win = {1: (77, "imagenai.exe", (758, 156, 1923, 1128)), 2: (78, "chrome.exe", (-1900, 500, 1600, 900)),
           3: (79, "chrome.exe", (100, 100, 1600, 900)), 4: (__import__("os").getpid(), "rawflow.exe", izq),
           5: (80, "luminar neo.exe", (-1900, 470, 1880, 1060))}
    try:
        ws.QUIET[0], ws.WORK[0], ws.MOVE_USERS[0] = True, izq, True
        ws.user32 = U()
        ws._exe_of_hwnd = lambda h: win[h][:2]
        ws.windows_rect = lambda h: win[h][2]
        ws._move_into = lambda h, rect, src, dst, rezoom, fill=False, espera=True: movs.append((h, dst, rezoom))
        ws.free_monitor = lambda: der
        ws._held = lambda: False
        got = [ws.place_window(h) for h in (1, 2, 3, 4, 5)]
        assert got == ["app", "tuya", "", "", ""], got
        assert movs == [(1, izq, False), (2, der, True)], movs                # la app, sin activarla
        ws.MOVE_USERS[0] = False                                             # «Mover mis ventanas» apagado
        movs.clear()
        assert [ws.place_window(h) for h in (1, 2)] == ["app", ""] and len(movs) == 1
        ws.QUIET[0] = False                                                  # fuera del evento: nada
        assert ws.place_window(1) == "" and len(movs) == 1
    finally:
        (ws.QUIET[0], ws.WORK[0], ws.MOVE_USERS[0], ws._exe_of_hwnd, ws.windows_rect, ws._move_into, ws.free_monitor,
         ws._held, ws.user32) = old
    # el vigilante de Windows arranca con el modo tranquilo y se para sin él
    ws.QUIET[0] = True
    try:
        ws._hook_start()
        for _ in range(50):
            if ws._HOOK["tid"]:
                break
            time.sleep(0.02)
        assert ws._HOOK["tid"], "el vigilante no arrancó"
    finally:
        ws.QUIET[0] = False
        ws._hook_stop()
        ws._HOOK["thread"].join(2)
    assert not ws._HOOK["thread"].is_alive() and not ws._HOOK["tid"]


@caso
def luminar_en_blanco_se_espera_sin_reabrir():
    """9-dic-2026 («XV años»): la ventana de Luminar se quedó toda en blanco; a los 90 s se cerraba y se abría otra
    vez (3 veces en 5 min) y el evento se paró. En blanco y vivo: se espera (sin reabrir); si no se arregla, el error
    lo dice y nombra la unidad con avería. Si se ve algo que no es lo esperado, como antes."""
    from rawflow import imagen_win as iw
    from rawflow import luminar_win as lw
    old = (lw.UI_WAIT, lw.BLANK_MAX, iw._running, core.failing_drives, lw._hung, iw.force_close)
    killed = []

    class S:
        def __init__(self, blank_rounds, shows=None):
            self.blank_rounds, self.shows, self.waits = blank_rounds, shows, 0

        def should_stop(self):
            return False

        def wait(self, *texts, timeout=30, **k):
            self.waits += 1
            if self.waits > self.blank_rounds:
                return {"t": "Exportar"}
            raise iw.UIError("No apareció «Exportar / Añadir fotos» en pantalla.")

        def ocr(self, **k):
            return self.shows or []
    try:
        lw.UI_WAIT, lw.BLANK_MAX = 0, 3600
        iw._running = lambda exe: True
        lw._hung = lambda: False
        iw.force_close = lambda exe, wait=15: killed.append(exe) or True
        core.failing_drives = lambda timeout=15.0: [("G", "MI BODA", "Warning")]
        said = []
        s = S(blank_rounds=3)
        lw._wait_ui(s, said.append)                                         # en blanco 3 veces y luego responde
        assert s.waits == 4, s.waits
        assert any("en blanco" in t and "G: «MI BODA»" in t for t in said), said
        assert any("ya responde" in t for t in said), said
        lw.BLANK_MAX = 0                                                    # en blanco demasiado: error claro
        try:
            lw._wait_ui(S(blank_rounds=99), [].append)
            raise AssertionError("tenía que fallar")
        except iw.UIError as e:
            assert "ventana en blanco" in str(e) and "desconéctala" in str(e), e
        lw.BLANK_MAX = 3600                                                 # se ve otra cosa: el error de siempre
        try:
            lw._wait_ui(S(blank_rounds=99, shows=[{"t": "Iniciar sesión"}]), [].append)
            raise AssertionError("tenía que fallar")
        except iw.UIError as e:
            assert "No apareció" in str(e), e
        lw._hung = lambda: True                                             # (10-dic-2026) colgado: no se espera,
        killed.clear()                                                      # se cierra a la fuerza
        try:
            lw._wait_ui(S(blank_rounds=99), [].append)
            raise AssertionError("tenía que fallar")
        except iw.UIError as e:
            assert "No responde" in str(e) and killed == [lw.EXE], (e, killed)
        lw._hung = lambda: False
        from rawflow import pipeline
        assert pipeline.PREP_LUMINAR_EARLY is False                         # no se abre con Retouch4me trabajando
        iw._running = lambda exe: False                                     # Luminar se cerró: no se espera
        try:
            lw._wait_ui(S(blank_rounds=99), [].append)
            raise AssertionError("tenía que fallar")
        except iw.UIError as e:
            assert "ventana en blanco" in str(e), e
    finally:
        lw.UI_WAIT, lw.BLANK_MAX, iw._running, core.failing_drives, lw._hung, iw.force_close = old


@caso
def memoria_usb_que_falla_y_motor_parado():
    """9-dic-2026 («XV años»): la memoria USB G: «MI BODA» (Windows la marca «Warning») daba errores de lectura cuando
    Retouch4me se cayó y cada vez que Luminar se quedó en blanco. Se avisa antes de empezar; y si los motores de
    Retouch4me se paran, su salida queda en «diagnostico» (el reintento la pisaba)."""
    from rawflow import retouch_engine as re4
    got = core.parse_volume_health("C||Healthy\nG|MI BODA|Warning\nE|Datos|Healthy\n\nbasura\nH||Unhealthy\n")
    assert got == [("G", "MI BODA", "Warning"), ("H", "", "Unhealthy")], got
    assert core.parse_volume_health("") == []
    work = re4.WORK
    tmp = Path(__import__("tempfile").mkdtemp())
    try:
        re4.WORK = tmp
        (tmp / "retouch4me-salida.log").write_text("motor 1: GPU perdida\n", encoding="utf-8")
        (tmp / "retouch4me-avisos-2.txt").write_text("PROG 3\n", encoding="utf-8")
        # (4.99) un .zip con todo y un .txt legible; el registro interno de cada motor, en su carpeta
        re4._engine_logdir(0).mkdir(parents=True)
        (re4._engine_logdir(0) / re4.ENGINE_LOG).write_text(
            "[2026-12-10 02:14:31:100] {pool: 1} {plugin: Stray Hairs 9/12} Start processing\n", encoding="utf-8")
        assert re4._engine_where(0) == "en Stray Hairs desde 02:14:31", re4._engine_where(0)
        z_ = re4._save_diag("Los motores se cortaron", "Motor 1: salió solo con código 3221225477", 3, tmp)
        import zipfile
        names = zipfile.ZipFile(z_).namelist()
        for n in ("resumen.txt", "retouch4me-salida.log", "retouch4me-avisos-2.txt", "motor-1/" + re4.ENGINE_LOG):
            assert n in names, names
        txt = z_.with_suffix(".txt").read_text(encoding="utf-8")
        assert "Motivo: Los motores se cortaron" in txt and "3221225477" in txt, txt
    finally:
        re4.WORK = work
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(core.diag_dir(), ignore_errors=True)


@caso
def estimacion_de_imagen_con_lo_medido():
    """9-dic-2026: «XV años» retomado desde el paso 4 (proyecto ya subido y editado) decía «estimado 15:34»: contaba
    subir y editar otra vez. Ahora: lo que quede de nube + bajar + Bridge, con lo MEDIDO en el registro de Imagen."""
    import tempfile
    import time
    from rawflow import timing
    if sys.platform != "win32":                  # (la app de Imagen y su «.rawflow_imagen_proyecto» son de Windows; en
        return                                   # el Mac la estimación es otra: el Mac no se publicaba desde la 4.91)
    tmp = Path(tempfile.mkdtemp())
    orig = timing.HIST
    timing.HIST = tmp / "tiempos.csv"                         # sin historial: los puntos de partida medidos
    try:
        ev = tmp / "XV años - 28 nov 2026"
        dngs = ev / core.OUTPUT_SUBFOLDER
        dngs.mkdir(parents=True)
        e = timing.Estimator()
        p = lambda ph, n: timing.SEED[ph][0] + timing.SEED[ph][1] * n          # noqa: E731
        entero = e.estimate_event(ev, 233, 0, start=3)[3]
        assert abs(entero - (p("imagen", 233) + p("bridge", 233))) < 1, entero
        (dngs / ".rawflow_imagen_proyecto").write_text("XV años - 28 nov 2026", encoding="utf-8")
        retomado = e.estimate_event(ev, 233, 0, start=3)[3]
        assert abs(retomado - (p("nube", 233) + p("descarga", 233) + p("bridge", 233))) < 3, retomado
        old = time.time() - 3600                                # subido hace 1 h: la nube ya acabó
        os.utime(dngs / ".rawflow_imagen_proyecto", (old, old))
        tarde = e.estimate_event(ev, 233, 0, start=3)[3]
        assert abs(tarde - (p("descarga", 233) + p("bridge", 233))) < 1, tarde
        assert tarde < entero - 300, (tarde, entero)
        (dngs / ".rawflow_imagen_ok").write_text("ok", encoding="utf-8")
        assert abs(e.estimate_event(ev, 233, 0, start=3)[3] - p("bridge", 233)) < 1
    finally:
        timing.HIST = orig
        shutil.rmtree(tmp, ignore_errors=True)


@caso
def imagen_descarga_que_no_arranca():
    """9-dic-2026 (evento real «XV años», 233 fotos): el clic en «Descargar ediciones» no entró y el diálogo se cerró;
    RawFlow esperó ~8 min para nada. Ahora el registro de Imagen dice en segundos que no empezó y se reabre YA, sin
    gastar intentos; si empezó (aunque falle después), no se toma por «no arrancó»."""
    import tempfile
    import time
    import types
    from rawflow import imagen_win as iw
    from rawflow import live
    tmp = Path(tempfile.mkdtemp())
    logs_dir, dng_dir = tmp / "logs", tmp / "XV" / "Original" / "DNGs"
    logs_dir.mkdir(parents=True)
    dng_dir.mkdir(parents=True)
    dngs = []
    for i in range(3):
        q = dng_dir / f"F{i}.dng"
        q.write_bytes(b"II*\x00" + b"0" * 64)
        dngs.append(q)
    rlog = logs_dir / "renderer.2026-12-09.log"
    rlog.write_text("[..] info: export_price_estimate\n", encoding="utf-8")
    said: list = []
    fake = types.SimpleNamespace(log=said.append, should_stop=lambda: False, ocr=lambda **k: [],
                                 find=lambda *a, **k: [], click_box=lambda *a, **k: None, rect=(0, 0, 1280, 750))
    orig = (iw.LOGS, iw.START_CHECK, iw.NOSTART_GIVEUP, iw.time.sleep, iw.diag, iw._download_button,
            iw._open_download_dialog, iw._open_projects, iw._await_download)
    iw.LOGS, iw.START_CHECK, iw.NOSTART_GIVEUP = logs_dir, 0, 0
    iw.time.sleep, iw.diag = (lambda *_: None), (lambda *a, **k: None)
    iw._download_button = lambda s, boxes: None              # el diálogo ya no está
    try:
        # 1) sin «download_clicked» en el registro de Imagen y sin diálogo: NO_ARRANCA al momento (no ~8 min)
        t0 = time.time()
        res = iw._await_download(fake, dng_dir, iw._log_mark(), dngs)
        assert res and res[0] == "NO_ARRANCA", res
        assert time.time() - t0 < 10, time.time() - t0
        # 2) si Imagen apuntó que empezó (y luego falla), es su resultado, no «no arrancó»
        mark = iw._log_mark()
        with open(rlog, "a", encoding="utf-8") as h:
            h.write("[..] info: bypass_download_requested {}\n")
            path = json.dumps(str(dng_dir))[1:-1]
            h.write('[..] info: edit_download_directory_xmp_finished {"path":"' + path
                    + '","status":"FAILURE","totalSuccess":0,"total":3,"errorCode":"DOWNLOAD_XMP_ERROR"}\n')
        res = iw._await_download(fake, dng_dir, mark, dngs)
        assert res and res[0] == "FAILURE", res
        # 3) _download_edits: el 1.º no arranca → se reabre sin esperar ni gastar intento; el 2.º baja todo
        calls = []
        iw._open_download_dialog = lambda *a: calls.append("dialogo")
        iw._open_projects = lambda *a: calls.append("proyectos")
        iw._download_button = lambda s, boxes: {"t": "Descargar ediciones", "x": 1, "y": 1, "w": 9, "h": 9}

        def await_dl(s, d, mk, ds):
            if calls.count("dialogo") == 1:
                return ("NO_ARRANCA", "el clic no entró")
            for q in ds:
                with open(q, "ab") as fh:
                    fh.write(b"+imagen " + core.IMAGEN_MARK)
            return ("SUCCESS", len(ds), len(ds), "")
        iw._await_download = await_dl
        iw._download_edits(fake, dng_dir, "XV años - 28 nov 2026")
        assert calls == ["dialogo", "proyectos", "dialogo"], calls
        assert any("lo reabro ya (1 de 3)" in t for t in said), said
        assert not any("intento 2" in t for t in said), said            # no gastó un intento de verdad
        assert not core.without_imagen(dngs)
        # 4) «quedan» sale del ritmo REAL: 1 de 3 bajadas en 10 s → quedan 0:20
        for q in dngs[1:]:
            q.write_bytes(b"II*\x00" + b"0" * 64)
        iw._report_real(dngs, time.time() - 10, 0)
        lane = dict(live.lanes()).get("imagen", "")
        assert "1 de 3 fotos" in lane and re.search(r"quedan [23]\d s", lane), lane      # (20 s; un parón del equipo lo sube un poco)
    finally:
        (iw.LOGS, iw.START_CHECK, iw.NOSTART_GIVEUP, iw.time.sleep, iw.diag, iw._download_button,
         iw._open_download_dialog, iw._open_projects, iw._await_download) = orig
        live.reset()
        shutil.rmtree(tmp, ignore_errors=True)


@caso
def jpegmini_aligera_en_su_sitio():
    """4-dic-2026, paso 8: JPEGmini (falso: escribe su registro como el de verdad y achica las fotos) reemplaza las
    fotos finales en su carpeta; RawFlow sigue el avance por su registro, les devuelve la fecha de antes (la
    presentación sigue «al día»), comprueba que siguen siendo JPEG enteros y apunta lo hecho para reanudar. Si
    JPEGmini rechaza la carpeta o una foto falla, se dice claro."""
    import datetime as dt
    import json
    import threading
    from rawflow import jpegmini_win as jm
    from rawflow import pipeline as pl
    ev = TMP / "jm_evento"
    fin = ev / "3 Fotos finales"
    fin.mkdir(parents=True)
    for i in range(1, 6):
        (fin / f"{i}.jpg").write_bytes(b"\xff\xd8" + bytes([i]) * 200_000 + b"\xff\xd9")
    old = {p.name: p.stat().st_mtime_ns for p in fin.iterdir()}
    appd, logs = TMP / "jm_appdata", TMP / "jm_appdata" / "JPEGmini Pro 5" / "logs"
    logs.mkdir(parents=True)
    (appd / "JPEGmini Pro 5" / "presets.json").write_text(json.dumps({"selectedId": "replace", "presets": [
        {"id": "replace", "name": "Reemplazar originales", "to": {"kind": "replace"}, "sizes": [{"rule": {"m": "full"}}]},
        {"id": "copies", "name": "Copias", "to": {"kind": "beside"}, "sizes": [{"rule": {"m": "full"}}]}]}), encoding="utf-8")
    (appd / "JPEGmini Pro 5" / "state.json").write_text('{"settings": {"askBeforeReplace": false}}', encoding="utf-8")
    modo = {"v": "bien"}

    def falso_jpegmini(args, **k):
        carpeta = Path(args[-1])               # Windows: [exe, carpeta]; Mac: [open, -g, -a, app, carpeta]

        def trabajar():
            f = logs / f"jpegmini-{dt.datetime.now(dt.timezone.utc):%Y-%m-%d}.jsonl"
            w = lambda e, **x: f.open("a", encoding="utf-8").write(json.dumps({"event": e, **x}) + "\n")  # noqa: E731
            if modo["v"] == "rechaza":
                w("drop.placeRefused", reason="system")
                return
            fotos = sorted(carpeta.glob("*.jpg"))
            w("session.started", count=len(fotos))
            if modo["v"] == "enlace":          # (5-dic-2026, registro real) fotos con enlace duro: las deja tal cual
                for p in fotos:
                    w("file.failed", code="FILE_HARD_LINK", scope="file", file="h:x.jpg")
                w("session.finished", params={"total": len(fotos), "optimized": 0, "failed": 0,
                                              "leftAsIs": len(fotos)})
                return
            for p in fotos:
                p.write_bytes(b"\xff\xd8" + b"m" * 60_000 + b"\xff\xd9")      # más ligera, misma foto
                w("worker.optimize.done", bytes=60_004)
            w("session.finished", params={"total": len(fotos), "optimized": len(fotos),
                                          "failed": 1 if modo["v"] == "falla" else 0})
        threading.Timer(0.2, trabajar).start()

    vistos = []
    orig = (jm.subprocess.Popen, jm.app_path, jm.close, os.environ.get("APPDATA"), jm._appdata)
    try:
        jm.subprocess.Popen, jm.app_path, jm.close = falso_jpegmini, lambda: Path("JPEGmini Pro 5.exe"), lambda **k: None
        os.environ["APPDATA"] = str(appd)
        if sys.platform == "darwin":           # en el Mac sus datos van en ~/Library/Application Support
            jm._appdata = lambda: appd / "JPEGmini Pro 5"
        assert jm.setup_problem() == ""
        assert [p.name for p in jm.pending(fin)] == ["1.jpg", "2.jpg", "3.jpg", "4.jpg", "5.jpg"]
        r = jm.run(fin, lambda s: None, progress=vistos.append)
        assert r["n"] == 5 and r["optimized"] == 5 and r["bytes_out"] < r["bytes_in"] / 3, r
        assert vistos and vistos[-1] > 0.9, vistos                             # el avance, foto a foto
        assert {p.name: p.stat().st_mtime_ns for p in fin.iterdir()} == old    # con su fecha de antes
        assert jm.pending(fin) == [] and not list(fin.glob(".*"))               # hecho, y la carpeta de entrega limpia
        assert pl.presentation_current is not None
        (fin / "6.jpg").write_bytes(b"\xff\xd8" + b"n" * 100 + b"\xff\xd9")      # una nueva de Luminar: solo esa falta
        assert [p.name for p in jm.pending(fin)] == ["6.jpg"]
        modo["v"] = "falla"
        try:
            jm.run(fin, lambda s: None)
            raise AssertionError("una foto fallida no se dijo")
        except jm.JPEGminiError as e:
            assert "failed" in str(e), e
        modo["v"] = "enlace"                   # antes: «bien» con 0 optimizadas
        try:
            jm.run(fin, lambda s: None)
            raise AssertionError("las fotos dejadas tal cual no se dijeron")
        except jm.JPEGminiError as e:
            assert "6 de 6 fotos sin optimizar" in str(e) and "enlaces duros" in str(e), e
        modo["v"] = "rechaza"
        try:
            jm.run(fin, lambda s: None)
            raise AssertionError("la carpeta rechazada no se dijo")
        except jm.JPEGminiError as e:
            assert "Escritorio" in str(e), e
        pre = json.loads((appd / "JPEGmini Pro 5" / "presets.json").read_text(encoding="utf-8"))
        pre["selectedId"] = "copies"                                            # ajuste de copias: no se usa
        (appd / "JPEGmini Pro 5" / "presets.json").write_text(json.dumps(pre), encoding="utf-8")
        assert "Reemplazar originales" in jm.setup_problem()
    finally:
        jm.subprocess.Popen, jm.app_path, jm.close = orig[:3]
        jm._appdata = orig[4]
        if orig[3] is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = orig[3]
    assert pl.STEPS[-1][0] == "JPEGmini" and pl.STEP_MINI == len(pl.STEPS) - 1 and pl.STEP_MINI in pl.TOGGLEABLE



@caso
def aviso_de_windows_espera_y_sigue():
    """4-dic-2026: un aviso «Seguridad de Windows» encima de todo cerraba el menú de Luminar (evento parado): ahora
    RawFlow lo dice, ESPERA a que se responda y sigue; sin aviso no espera nada."""
    import types
    from rawflow import imagen_win as iw
    from rawflow import winscreen as ws
    answers = ["Seguridad de Windows", "Seguridad de Windows", "Seguridad de Windows", ""]
    logs: list = []
    fake = types.SimpleNamespace(log=logs.append, should_stop=lambda: False, exe="Luminar Neo.exe")
    orig = (ws.system_prompt, iw.time.sleep, os.environ.get("RAWFLOW_SIN_APPS"))
    ws.system_prompt = lambda: answers.pop(0) if answers else ""
    iw.time.sleep = lambda *_: None
    os.environ.pop("RAWFLOW_SIN_APPS", None)
    try:
        iw.Screen._wait_prompt(fake)
        assert not answers, answers                       # preguntó hasta que el aviso se fue
        assert "Seguridad de Windows" in logs[0] and "Luminar Neo" in logs[0], logs
        assert "respondido" in logs[-1], logs
        logs.clear()
        iw.Screen._wait_prompt(fake)                     # sin aviso: nada que decir
        assert not logs, logs
        answers[:] = ["Seguridad de Windows"] * 5
        fake.should_stop = lambda: True
        try:
            iw.Screen._wait_prompt(fake)
            raise AssertionError("debía cancelar")
        except iw.UIError as e:
            assert "Cancelado" in str(e)
    finally:
        ws.system_prompt, iw.time.sleep = orig[:2]
        if orig[2] is not None:
            os.environ["RAWFLOW_SIN_APPS"] = orig[2]


@caso
def menu_de_luminar_espera_si_usas_el_pc():
    """4-dic-2026: en modo tranquilo, si la persona usa el PC el menú de Luminar se cierra solo; antes eran 3 fallos y
    el evento parado. Ahora se espera a que pare y se repite sin gastar intentos; un fallo SIN la persona falla igual."""
    import types
    from rawflow import imagen_win as iw
    from rawflow import luminar_win as lw
    from rawflow import winscreen as ws
    calls, logs = [], []
    fake = types.SimpleNamespace(should_stop=lambda: False, log=logs.append, _hold=0)

    def walk(_s, path, then):
        calls.append(path)
        if len(calls) <= 2:
            raise iw.UIError("No encuentro «Archivo» en el menú de Luminar.")
    orig = (lw._menu_walk, ws.begin_action, ws.end_action, ws.restore_cursor, ws.user_active, ws.QUIET[0],
            lw.time.sleep)
    lw._menu_walk, ws.begin_action, ws.end_action, ws.restore_cursor = walk, (lambda *a: None), (lambda: None),         (lambda: None)
    lw.time.sleep = lambda *_: None
    try:
        ws.QUIET[0] = True
        ws.user_active = lambda ms=0: ms == 10000          # tocó hace poco, y ya está quieta
        lw._menu(fake, "Archivo", "Catálogo", then="Nuevo")
        assert len(calls) == 3 and len(logs) == 1 and "ratón" in logs[0], (calls, logs)
        calls.clear()
        ws.user_active = lambda ms=0: False                # nadie tocó nada: el fallo es de verdad
        try:
            lw._menu(fake, "Archivo")
            raise AssertionError("debía fallar")
        except iw.UIError:
            assert len(calls) == 1, calls
        calls.clear()
        ws.QUIET[0] = False                                # modo normal: tampoco espera
        ws.user_active = lambda ms=0: True
        try:
            lw._menu(fake, "Archivo")
            raise AssertionError("debía fallar")
        except iw.UIError:
            assert len(calls) == 1, calls
    finally:
        (lw._menu_walk, ws.begin_action, ws.end_action, ws.restore_cursor, ws.user_active, ws.QUIET[0],
         lw.time.sleep) = orig


@caso
def luminar_actualizandose_se_espera():
    """4-dic-2026: Luminar abrió bajándose su actualización (ventana que tapa todo): se espera a que su instalador
    acabe en vez de fallar 3 veces con el menú."""
    import types
    from rawflow import imagen_win as iw
    from rawflow import luminar_win as lw
    screen = ["Descargando actualización...", "Listo para instalar"]
    fake = types.SimpleNamespace(should_stop=lambda: False, ocr=lambda: list(screen),
                                 find=lambda t, boxes=None: [b for b in boxes if t.lower() in b.lower()])
    assert lw._updating(fake)
    runs = [False, True, True, False]
    logs = []
    orig = (iw._running, lw.time.sleep)
    iw._running, lw.time.sleep = (lambda exe: runs.pop(0) if runs else False), (lambda *_: None)
    try:
        lw._wait_update(fake, logs.append)
        assert not runs and "actualizado" in logs[-1], (runs, logs)
        screen.clear()
        assert not lw._updating(fake)
        logs.clear()
        lw._wait_update(fake, logs.append)          # sin instalador ni ventana: no espera
        assert len(logs) == 1, logs
    finally:
        iw._running, lw.time.sleep = orig


@caso
def arranque_sin_cuadros_sueltos():
    """9-dic-2026 («cuando arranca sale un cuadro y luego arranca»): al crear la ventana no se enseña ninguna otra
    ventana suelta (los interruptores de ⚙ salían 0,17 s como ventanitas de 200×65 antes de la ventana)."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QApplication, QWidget
    app = QApplication.instance() or QApplication([])
    from rawflow import app as ra
    shown = []

    class Spy(QObject):
        def eventFilter(self, o, e):  # noqa: N802
            if e.type() == QEvent.Type.Show and isinstance(o, QWidget) and o.isWindow():
                shown.append(f"{type(o).__name__} {o.width()}x{o.height()}")
            return False
    spy = Spy()
    app.installEventFilter(spy)
    try:
        w = ra.MainWindow()
        app.processEvents()
    finally:
        app.removeEventFilter(spy)
    try:
        assert not shown, shown
    finally:
        w.shutdown()
        w.deleteLater()


@caso
def lobby_nombre_tipo_y_engranaje():
    """4-dic-2026 (propuesta 2): al abrir, nombre + tipo en una barra; los pasos en el menú ⚙ (apagar uno se nota
    junto al ⚙ y se guarda igual que el doble clic); un evento de RawFlow arrastrado pone «Revisar/Seguir» en el sitio
    de Empezar con el nombre del evento de título; la barra de progreso vacía no se pinta."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from rawflow import app as ra
    # (14-dic-2026) sin las memorias de verdad del equipo: con una tarjeta puesta (G:\, 118 GB) el lobby hace lo que
    # toca con una memoria y esta prueba fallaba sin ningún fallo en RawFlow
    lista = core.list_drives
    core.list_drives = lambda *a, **k: []
    w = ra.MainWindow()
    w.resize(1280, 800)
    w.show()
    was_off = set(w.steps_off)
    try:
        for _ in range(5):
            app.processEvents()
        assert w.lobby_title.text() == ra.MainWindow.LOBBY_TITLE and w.lobby_bar.isVisible() and w.go.isVisible()
        assert not w.left_panel.isVisible()                            # una memoria o ninguna: sin columna
        w._set_kind("Boda")
        assert w.kind_btns["Boda"].isChecked() and not w.kind_btns["XV años"].isChecked()
        assert w.name_edit.text().startswith("Boda - "), w.name_edit.text()
        assert "Otro" not in w.kind_btns                              # (9-dic-2026) «elimina eso»
        if sys.platform == "win32":                                    # (9-dic-2026) — ▢ ✕ dentro, sin pisar el ⚙
            from PySide6.QtCore import QRect, QPoint
            wb = w.winbtns
            assert wb is not None and wb.geometry().right() >= w.centralWidget().width() - 10, wb.geometry()
            gear = QRect(w.btn_gear.mapTo(w.centralWidget(), QPoint(0, 0)), w.btn_gear.size())
            assert not gear.intersects(wb.geometry()), (gear, wb.geometry())
            # (1-ene-2027) con la nueva, el ⚙ de siempre no se ve: van a la altura del logo, que dibuja la isla
            eje = gear.center().y() if w.isla is None else w.isla.eje_cabecera()
            assert abs(eje - wb.geometry().center().y()) <= 2, (eje, wb.geometry())
        w._set_kind("")
        w._sync_kind(w.name_edit.text())
        assert not any(b.isChecked() for b in w.kind_btns.values()) and not w.name_edit.text().startswith("Boda")
        assert not any(b.property("lit") for b in w.kind_btns.values())   # sin tipo: ninguno en lima
        w.kind_btns["XV años"].click()
        assert [k for k, b in w.kind_btns.items() if b.isChecked()] == ["XV años"], w.name_edit.text()
        w.kind_btns["Boda"].click()
        assert [k for k, b in w.kind_btns.items() if b.isChecked()] == ["Boda"], w.name_edit.text()
        w.kind_btns["Boda"].click()                                    # otro clic en el puesto: sin tipo
        assert not any(b.isChecked() for b in w.kind_btns.values()), w.name_edit.text()
        assert not w.name_edit.text().startswith("Boda") and w.name_edit.text().strip(), w.name_edit.text()
        if 5 not in w.steps_off:
            w._menu_step(5, False)                                     # Luminar apagado desde el menú
        assert 5 in w.steps_off and "sin Luminar" in w.steps_note.text() and not w.steps_note.isHidden()
        w._open_menu()
        app.processEvents()
        assert w.menu.isVisible() and w.menu.height() <= w.MENU_H and w.menu.width() <= w.MENU_W
        assert w.menu_tabs["pasos"][1].widget().sizeHint().height() > 300      # los 8 pasos, dentro de su pestaña
        w.menu.hide()
        w._menu_step(5, True)
        # (14-dic-2026) la nota se va con un fundido (`anim.conceal`): se espera a que acabe (≈0,22 s)
        import time as _t
        _fin = _t.monotonic() + 1.5
        while not w.steps_note.isHidden() and _t.monotonic() < _fin:
            app.processEvents()
            _t.sleep(0.005)
        assert 5 not in w.steps_off and w.steps_note.isHidden()
        assert w.progress.hide_idle and w.progress._value == 0         # (la pista vacía no se pinta)
        # evento de RawFlow delante: Revisar ocupa el sitio de Empezar y el título es el evento
        w.go.setEnabled(False)
        w.last_event = Path("C:/x/Boda - 1 dic 2026 Ana")
        w.retry.setText("Revisar «Boda - 1 dic 2026 Ana»")
        w.retry.show()
        for _ in range(5):
            app.processEvents()
        assert w.lobby_title.text() == "«Boda - 1 dic 2026 Ana»" and w.lobby_bar.isHidden() and w.go.isHidden()
        assert w.retry.text() == "Revisar" and w.retry.objectName() == "primary", w.retry.text()
        # (revisión) otro evento encima con «Revisar» ya a la vista: título y botón pasan al nuevo
        w.last_event = Path("C:/x/XV años - 2 dic 2026 Sofi")
        w.retry.setText("Seguir «XV años - 2 dic 2026 Sofi» desde el paso 5")
        w._retry_full = None
        w._sync_actions()
        assert w.lobby_title.text() == "«XV años - 2 dic 2026 Sofi»" and w.retry.text() == "Seguir desde el paso 5"
        w.last_event = Path("C:/x/Boda - 1 dic 2026 Ana")
        w.retry.setText("Revisar «Boda - 1 dic 2026 Ana»")
        w._retry_full = None
        w._sync_actions()
        w.go.setEnabled(True)                                          # fotos nuevas: vuelve el lobby
        w._sync_actions()
        assert w.lobby_title.text() == ra.MainWindow.LOBBY_TITLE and not w.go.isHidden()
        assert w.retry.text() == "Revisar «Boda - 1 dic 2026 Ana»", w.retry.text()
        # terminado bien (sin memoria): «Abrir carpeta» es el botón grande y el título dice «✓ Terminado»
        w.retry.hide()
        w.go.setEnabled(False)
        w.open_btn.show()
        for _ in range(5):
            app.processEvents()
        assert w.open_btn.objectName() == "primary" and w.lobby_sub.text() == "✓ Terminado" and w.go.isHidden()
        w.open_btn.hide()
        w.go.setEnabled(True)
        w._sync_actions()
    finally:
        for k in set(w.steps_off) ^ was_off:                          # lo guardado queda como estaba
            w._toggle_step(k)
        w.close()
        core.list_drives = lista


@caso
def nota_de_jpegmini_que_copia_luminar():
    """4-dic-2026: Luminar copia la nota «Optimized by JPEGmini» de su origen y JPEGmini daba sus fotos nuevas por
    «ya optimizadas» (−0 %). strip_mark la quita sin tocar la imagen ni la fecha; sin nota, no hace nada."""
    from rawflow import jpegmini_win as jm
    d = TMP / "nota_jpegmini"
    d.mkdir(parents=True, exist_ok=True)
    com = b"Optimized by JPEGmini 3.18"
    head = b"\xff\xd8" + b"\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    body = b"\xff\xdb\x00\x04\x00\x01" + b"\xff\xda\x00\x02" + b"\x124" * 50 + b"\xff\xd9"
    p = d / "1.jpg"
    p.write_bytes(head + b"\xff\xfe" + (len(com) + 2).to_bytes(2, "big") + com + body)
    os.utime(p, (1_700_000_000, 1_700_000_000))
    assert jm.strip_mark(p) and p.read_bytes() == head + body, p.read_bytes()[:60]
    assert int(p.stat().st_mtime) == 1_700_000_000 and jm._is_jpeg(p)
    assert not jm.strip_mark(p)                           # ya sin nota
    q = d / "2.jpg"
    q.write_bytes(head + b"\xff\xfe\x00\x06hola" + body)  # otro comentario: se queda
    assert not jm.strip_mark(q) and b"hola" in q.read_bytes()


@caso
def marca_jpegmini_tardia_y_relleno():
    """La nota de JPEGmini detrás de un perfil de color grande (APP2 de 90 KB) y con bytes 0xFF de relleno entre
    segmentos: antes solo se miraban los primeros KB y la nota se quedaba; tampoco debe quedar ningún temporal."""
    from rawflow import jpegmini_win as jm
    d = fresh("jpegmini-tardia")
    com = b"Optimized by JPEGmini 3.18"
    app2 = (b"\xff\xe2" + (45_000 + 2).to_bytes(2, "big") + bytes(45_000)) * 2   # perfil ICC en dos trozos
    head = b"\xff\xd8" + app2 + b"\xff"                     # un 0xFF de relleno antes del siguiente segmento
    body = b"\xff\xdb\x00\x04\x00\x01" + b"\xff\xda\x00\x02" + b"\x124" * 50 + b"\xff\xd9"
    p = d / "tardia.jpg"
    p.write_bytes(head + b"\xff\xfe" + (len(com) + 2).to_bytes(2, "big") + com + body)
    os.utime(p, (1_700_000_000, 1_700_000_000))
    assert jm._header_marks(open(p, "rb"))[0]
    assert jm.strip_mark(p) and b"JPEGmini" not in p.read_bytes() and p.read_bytes().endswith(body)
    assert int(p.stat().st_mtime) == 1_700_000_000
    assert not list(d.glob("*.sinmarca")), list(d.iterdir())
    t = d / "cortada.jpg"                                   # cortada a mitad de segmento: no se toca ni revienta
    t.write_bytes(b"\xff\xd8\xff\xe2\x40\x00" + bytes(10))
    assert not jm.strip_mark(t) and t.stat().st_size == 16


@caso
def nombre_de_proyecto_fallido_no_se_gasta():
    """Un intento que no llega a «crear proyecto» devuelve su nombre: el siguiente usa el mismo, no «… n2»."""
    from rawflow import imagen_win as iw
    viejo = iw.HIST
    iw.HIST = fresh("hist-imagen") / "imagen_proyectos.txt"
    try:
        iw._remember("Boda X")
        assert iw.free_name("Boda X", []) == "Boda X n2"
        iw._remember("Boda X n2")
        iw._forget("Boda X n2")                             # ese intento falló
        assert iw.free_name("Boda X", []) == "Boda X n2"
        assert iw.HIST.read_text(encoding="utf-8").splitlines() == ["Boda X"]
    finally:
        iw.HIST = viejo


@caso
def marca_de_jpegmini_dentro_de_original():
    """Solo 3 carpetas en el evento (4-dic-2026): la marca de JPEGmini va dentro de «Original»; la de un evento
    4.58 (suelta, «3 Fotos finales») se pasa ahí con el nombre nuevo y sigue valiendo (nada se vuelve a aligerar)."""
    from rawflow import jpegmini_win as jm
    ev = fresh("marca-jpegmini")
    fin = ev / "3 Fotos finales"
    for i in (1, 2):
        write(fin / f"{i}.jpg", b"\xff\xd8" + bytes(100 * i) + b"\xff\xd9")
    write(ev / "Original" / "A.ARW", b"x")
    vieja = ev / ".rawflow_jpegmini_3 Fotos finales.json"
    vieja.write_text(json.dumps({f"{i}.jpg": [(fin / f"{i}.jpg").stat().st_size, 0] for i in (1, 2)}), encoding="utf-8")
    assert jm.pending(fin) == []
    core.migrate_event_layout(ev)
    fin = ev / core.LUMINAR_SUBFOLDER
    assert sorted(x.name for x in ev.iterdir()) == ["Fotos finales", "Original"], list(ev.iterdir())
    assert (ev / "Original" / ".rawflow_jpegmini_Fotos finales.json").is_file()
    assert jm.pending(fin) == [] and jm._mark_path(fin).parent.name == "Original"
    write(fin / "3.jpg", b"\xff\xd8" + bytes(50) + b"\xff\xd9")        # una nueva: esa sí falta
    assert [p.name for p in jm.pending(fin)] == ["3.jpg"]


@caso
def mac_sin_luminar_entrega_en_fotos_finales():
    """En el Mac no hay Luminar: Retouch4me deja las suyas directamente en «Fotos finales» (antes quedaban en
    «Original/Retouch4me» y el evento de Mac no tenía «Fotos finales»). En Windows, como siempre."""
    from rawflow import pipeline as pl
    ev = fresh("mac-sin-luminar")
    viejo = core.SYSTEM
    try:
        core.SYSTEM = "Darwin"
        assert not pl.luminar_on(())
        assert pl.retouch_dir(ev).relative_to(ev).as_posix() == "Fotos finales"
        assert pl.deliver_dir(ev).relative_to(ev).as_posix() == "Fotos finales"
        core.SYSTEM = "Windows"
        assert pl.luminar_on(()) and pl.retouch_dir(ev).relative_to(ev).as_posix() == "Original/Retouch4me"
        assert not pl.luminar_on({core.STEP_LUM})
    finally:
        core.SYSTEM = viejo


@caso
def informe_para_soporte():
    """El .zip para soporte lleva LEEME (equipo, programas, ajustes SIN claves, carpetas del último evento), los
    registros y las capturas de los fallos; ni fotos ni la clave de Imagen."""
    import zipfile
    from PySide6.QtCore import QSettings
    from rawflow import informe
    d = fresh("informe-datos")
    ev = fresh("informe-evento")
    write(ev / "Original" / "A.ARW", b"x" * 100)
    write(ev / "Fotos finales" / "1.jpg", b"j" * 50)
    write(d / "registro.log", f"2026-12-04 10:00:00  === EVENTO {ev}  (1 fotos, desde el paso 1)\n".encode())
    write(d / "problemas.log", "x Se trabó\n".encode())
    write(d / "diagnostico" / "20261204-1-fallo.png", b"PNG")
    write(d / "retouch4me-avisos.txt", b"aviso")
    ajustes = QSettings(str(d / "ajustes.ini"), QSettings.Format.IniFormat)
    ajustes.setValue("imagen_api_key", "SECRETO-123")
    ajustes.setValue("pasos_apagados", "5")
    viejo = informe.data_dir
    informe.data_dir = lambda: d
    try:
        z = zipfile.ZipFile(informe.build(dest=d / "salida", settings=ajustes))
        names = set(z.namelist())
        assert {"LEEME.txt", "registro.log", "problemas.log", "diagnostico/20261204-1-fallo.png",
                "retouch4me/retouch4me-avisos.txt"} <= names, names
        leeme = z.read("LEEME.txt").decode("utf-8")
        assert "SECRETO-123" not in leeme and "imagen_api_key = (oculto)" in leeme and "pasos_apagados = 5" in leeme
        assert "Fotos finales: 1 archivos" in leeme and "== Programas" in leeme, leeme
        assert not any(n.endswith((".jpg", ".ARW")) for n in names), names     # ninguna foto
    finally:
        informe.data_dir = viejo


@caso
def informe_cierres_del_mac():
    """El informe del Mac lleva los cierres inesperados de RawFlow y de rfui (su ayudante nativo; del último mes) y
    los de los programas que maneja (de la última semana), con los nombres que les pone macOS de verdad (el del
    proceso: DxO PureRAW 6 es «PureRAWv6» y su xpcbridge, el motor de Imagen «imagent», y CineSlide su propio Python,
    reconocido por su ruta dentro del informe), también los de «Retired»; ni los de otras apps ni los viejos."""
    import time
    from rawflow import informe
    d = fresh("diagnostic_reports")
    ahora = time.time()
    de_cs = '{"procPath":"\\/Users\\/u\\/Library\\/Application Support\\/CineSlide\\/python\\/bin\\/python3.15"}'

    def cierre(nombre: str, dias: float, texto: str = "{}") -> Path:
        p = d / nombre
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(texto, encoding="utf-8")
        os.utime(p, (ahora - dias * 86400, ahora - dias * 86400))
        return p
    quiero = {cierre("RawFlow-2026-12-01-101010.ips", 3), cierre("rfui-2026-11-20-101010.ips", 14),
              cierre("PureRAWv6-2026-12-03-101010.ips", 1),
              cierre("HBU78K46ZD.com.dxo-labs.PureRAWv6.standalone.xpcbridge-2026-12-03-111111.ips", 1),
              cierre("ImagenAI-2026-12-04-101010.ips", 0.5), cierre("imagent-2026-12-04-080000.ips", 0.3),
              cierre("Retouch4me Arams-2026-12-04-090000.ips", 0.2),
              cierre("python3.15-2026-12-04-101010.ips", 0.4, de_cs),           # CineSlide (su Python)
              cierre("Retired/RawFlow-2026-11-30-101010.ips", 4)}
    cierre("PureRAWv6-2026-11-20-101010.ips", 14)            # de un programa que maneja, pero viejo
    cierre("Safari-2026-12-03-101010.ips", 1)                # de otra app
    cierre("RawFlow-2026-10-01-101010.ips", 60)              # de RawFlow, pero de hace dos meses
    cierre("python3.15-2026-12-03-101010.ips", 1,            # otro Python, no el de CineSlide
           '{"procPath":"\\/usr\\/local\\/bin\\/python3.15"}')
    got = informe.mac_crash_reports(d)
    assert set(got) == quiero and len(got) == len(quiero), sorted(p.name for p in got)
    assert informe.mac_crash_reports(d / "no-existe") == []


@caso
def fallos_log_sin_ruido_de_windows():
    """fallos.log: los «Windows fatal exception: code 0x8001010d» (COM; RawFlow sigue bien) se quitan al abrir y en el
    informe; los fallos de verdad (de Python o de otro código) se quedan; el archivo no pasa de su tope."""
    from rawflow import informe
    d = fresh("fallos-log")
    ruido = ("Windows fatal exception: code 0x8001010d\n\nThread 0x1 [DriveWatcher] (most recent call first):\n"
             "  File \"app.py\", line 94 in run\n\nCurrent thread 0x2 (most recent call first):\n"
             "  File \"app.py\", line 3474 in main\n\nCurrent thread's C stack trace (most recent call first):\n"
             "  <cannot get C stack on this system>\n")
    real = "2026-12-04 10:00:00 Traceback (most recent call last):\n  File \"x.py\", line 1\nKeyError: 5\n\n"
    nativo = "Windows fatal exception: access violation\n\nCurrent thread 0x2 (most recent call first):\n  File \"y\"\n"
    texto = ruido * 3 + real + ruido + nativo + ruido
    limpio, n = informe.clean_crash_log(texto)
    assert n == 5 and "0x8001010d" not in limpio, (n, limpio)
    assert real in limpio and nativo in limpio, limpio
    p = d / "fallos.log"
    p.write_text(texto * 400, encoding="utf-8")               # ~500 KB, casi todo ruido
    informe.compact_crash_log(p, cap=20_000)
    t = p.read_text(encoding="utf-8")
    assert "0x8001010d" not in t and "KeyError: 5" in t and len(t.encode()) <= 20_000, len(t)
    assert t.startswith(("2026-", "Windows fatal exception: access", "\n", "Current", "  File")), t[:80]


@caso
def seleccion_ia_comprobada_en_segundo_plano():
    """Al abrir, la Selección IA se da por buena si OpenCV está instalado (sin cargarlo: 0,15 s menos); si luego no
    carga de verdad, su paso pasa a «No disponible» y no cuenta en el tiempo."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from rawflow import seleccion, seleccion_win, core
    from rawflow import app as ra
    if core.SYSTEM == "Windows":
        assert seleccion_win.available(quick=True) == seleccion_win.available()
        assert seleccion.engine(quick=True) == seleccion.engine()
    s = ra.user_settings()
    s.setValue("autorun", False)
    w = ra.MainWindow()
    try:
        w._log = lambda m: None
        w._on_sel_checked(w.sel_engine)                         # lo mismo: nada cambia
        w._on_sel_checked("")                                   # OpenCV no cargó de verdad
        assert w.sel_engine == "" and w.timepanel.unavailable.get(core.STEP_SEL) == "no disponible"
        assert not w._review_expected()                         # sin motor no se espera la revisión de las malas
    finally:
        w.shutdown()
        w.close()
        w.deleteLater()
        app.processEvents()


@caso
def apagar_al_terminar_tambien_en_el_mac():
    """«Apagar … al terminar» funciona también en el Mac (antes el interruptor no hacía nada): 60 s de aviso con
    «Cancelar el apagado» y luego «shut down» de System Events. «Apagar monitores» solo sale en Windows (en el Mac
    RawFlow lee la pantalla y con los monitores dormidos fallaría)."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from unittest import mock
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from rawflow import app as ra, runscreen
    mb = runscreen.MonitorsButton()
    assert mb.btn.isVisibleTo(mb) == (sys.platform == "win32")
    assert mb.pc.text() == f"○  Apagar {mb.PC} al terminar" and mb.PC == ("el Mac" if sys.platform == "darwin"
                                                                         else "la PC")
    mb.deleteLater()
    s = ra.user_settings()
    s.setValue("autorun", False)
    w = ra.MainWindow()
    logs = []
    w._log = logs.append
    try:
        with mock.patch.object(sys, "platform", "darwin"), mock.patch.dict(os.environ, {"RAWFLOW_SIN_APPS": "0"}), \
                mock.patch("rawflow.ux_dialogos.CardDialog.show", lambda self: None), \
                mock.patch.object(w, "showNormal", lambda: None):
            w._shutdown_when_idle()
        assert w._mac_off.isActive() and w._mac_off.interval() == 60_000, logs
        assert any("el Mac se apaga en 60 s" in m for m in logs), logs
        w._mac_off.stop()                                       # (lo que hace «Cancelar el apagado» en el Mac)
        fallo = mock.Mock(returncode=1, stderr="no permitido")
        with mock.patch("subprocess.run", return_value=fallo) as run:
            w._mac_shutdown_now()
        assert run.call_args[0][0][:2] == ["osascript", "-e"] and "shut down" in run.call_args[0][0][2]
        assert any("No pude apagar el Mac: no permitido" in m for m in logs), logs
    finally:
        w.shutdown()
        w.close()
        w.deleteLater()
        app.processEvents()


@caso
def imagen_ai_tambien_en_el_mac():
    """4-dic-2026: el botón «Imagen AI» (estado, clave API, perfil y tipo de foto) sale también en el Mac (antes no:
    allí no se podía poner la clave ni elegir el tipo) y el tipo elegido llega a la app de Imagen del Mac en todas sus
    llamadas (antes siempre «Bodas»). La clave se mira al abrir y al guardar, no en cada repaso de 15 s (en el Mac
    cada consulta es un proceso del llavero en el hilo de la ventana). El pipeline lee los mismos ajustes que la
    ventana: en pruebas, el .ini temporal, nunca los de verdad."""
    import ast
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from unittest import mock
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from rawflow import app as ra, imagen, pipeline as pl, programas
    s = ra.user_settings()
    assert "RawFlow-pruebas" in s.fileName(), s.fileName()
    s.setValue("autorun", False)
    consultas = []
    with mock.patch.object(imagen, "get_api_key", lambda: consultas.append(1) or ""):
        w = ra.MainWindow()
        try:
            n = len(consultas)
            for _ in range(3):
                w._refresh_ready()                                       # lo de cada 15 s, sin evento
            assert len(consultas) == n, (n, len(consultas))
            with mock.patch.object(core, "SYSTEM", "Darwin"), \
                    mock.patch.object(programas, "imagen", lambda: Path("/Applications/ImagenAI.app")), \
                    mock.patch.object(programas, "bridge", lambda: Path("/Applications/Adobe Bridge 2026")):
                w._imagen_button()
                assert not w.btn_imagen.isHidden() and w.btn_imagen.text() == "Imagen AI · con su app", \
                    w.btn_imagen.text()
            with mock.patch.object(imagen, "get_api_key", lambda: "clave"):
                w._imagen_key(fresh=True)                                # (lo que pasa al guardar el diálogo)
                w._refresh_ready()
            assert w.btn_imagen.text() == "Imagen AI · clave API", w.btn_imagen.text()
        finally:
            w.shutdown()
            w.close()
            w.deleteLater()
            app.processEvents()
    s.setValue("imagen_type", "Eventos")
    try:
        assert pl.imagen_type() == "Eventos"
    finally:
        s.remove("imagen_type")
    assert pl.imagen_type() == imagen.DEFAULT_TYPE
    # cada llamada a la app de Imagen del Mac lleva el tipo elegido
    arbol = ast.parse(Path(pl.__file__).read_text(encoding="utf-8"))
    llamadas = [c for c in ast.walk(arbol) if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)
                and isinstance(c.func.value, ast.Name) and c.func.value.id == "imagen_ui"
                and c.func.attr in ("run", "start_project", "edit_only")]
    assert len(llamadas) >= 5, len(llamadas)
    sin = [c.lineno for c in llamadas if "photo_type" not in {k.arg for k in c.keywords}]
    assert not sin, f"imagen_ui sin photo_type en las líneas {sin}"
    assert "self.btn_imagen.setVisible(" not in Path(ra.__file__).read_text(encoding="utf-8")   # en Mac y Windows


@caso
def editar_con_rawflow_en_ajustes():
    """8-dic-2026 («Deja en ajustes la opción de reemplazar Imagen AI por la mía así no se rompe el flujo de los
    pasos»): en ⚙ › Ajustes, un interruptor «Editar con RawFlow en vez de Imagen AI». Cambia solo quién hace el paso 4
    (el mismo ajuste «editor» que «Editar con» en Configurar Imagen): los pasos, su orden y los apagados siguen igual;
    la pastilla y el menú dicen quién edita. Con un evento en marcha no se puede cambiar."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from unittest import mock
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from rawflow import app as ra, pipeline as pl
    from rawflow.core import STEP_IMG
    s = ra.user_settings()
    assert "RawFlow-pruebas" in s.fileName(), s.fileName()
    s.setValue("autorun", False)
    s.setValue("editor", "imagen")
    w = ra.MainWindow()
    try:
        w._sync_menu()
        assert not w.editor_switch.isChecked() and w.pills[STEP_IMG].title.text() == "Imagen AI"
        pasos = [p.title.text() for i, p in enumerate(w.pills) if i != STEP_IMG]
        off = set(w.steps_off)
        w.editor_switch.setChecked(True)                                 # encender: edita RawFlow
        assert pl.editor() == "rawflow" and s.value("editor") == "rawflow"
        assert w.pills[STEP_IMG].title.text() == "RawFlow", w.pills[STEP_IMG].title.text()   # cabe: «Edita RawFlow» salía «Edit…»
        assert w.btn_imagen.text().startswith("Edita RawFlow"), w.btn_imagen.text()
        assert "RawFlow" in w.editor_note.text()
        if STEP_IMG in w.menu_switches:
            assert w.menu_switches[STEP_IMG][1].text().endswith("lo hace RawFlow")
        assert len(w.pills) == len(pl.STEPS) and set(w.steps_off) == off and STEP_IMG not in w.steps_off
        from rawflow import timing                                       # el paso 4 se estima sin nube ni subida
        e_rf = timing.Estimator().estimate(200, 200 * 40 * 2 ** 20)[STEP_IMG]
        assert [p.title.text() for i, p in enumerate(w.pills) if i != STEP_IMG] == pasos   # los demás, igual
        with mock.patch.object(w, "pipe", mock.Mock(isRunning=lambda: True)):   # evento en marcha: no se cambia
            w.editor_switch.setChecked(False)
            assert pl.editor() == "rawflow" and w.editor_switch.isChecked()
        w.editor_switch.setChecked(False)                                # apagar: Imagen AI, como siempre
        assert pl.editor() == "imagen" and w.pills[STEP_IMG].title.text() == "Imagen AI"
        assert not w.btn_imagen.text().startswith("Edita RawFlow")
        e_im = timing.Estimator().estimate(200, 200 * 40 * 2 ** 20)[STEP_IMG]
        assert e_rf < e_im * 0.7, (e_rf, e_im)
    finally:
        s.remove("editor")
        w.shutdown()
        w.close()
        w.deleteLater()
        app.processEvents()


@caso
def estimacion_con_luminar_apagado():
    """Con Luminar apagado y fotos sin retocar, Retouch4me rehace y CineSlide/JPEGmini cuentan; sin nada nuevo
    que hacer, CineSlide (ya hecho) no suma."""
    from rawflow import timing, core
    ev = fresh("estimar-sin-luminar")
    for sub in (core.OUTPUT_SUBFOLDER, core.IMAGEN_SUBFOLDER):
        for i in range(4):
            write(ev / sub / f"F{i}.{'dng' if sub == core.OUTPUT_SUBFOLDER else 'jpg'}", b"x")
    write(ev / core.PRES_SUBFOLDER / "slide.mp4", b"x")
    est = timing.Estimator().estimate_event(ev, 4, 4 * 25_000_000, start=3, off=(5,))
    assert est[5] == 0.0 or est[5] >= 0, est
    assert est[4] > 0 and est[6] > 0, est                   # retoca 4 → el pase de fotos se rehace
    for i in range(4):
        write(ev / core.LUMINAR_SUBFOLDER / f"F{i}.jpg", b"x")   # sin Luminar, Retouch4me deja aquí las suyas
    est = timing.Estimator().estimate_event(ev, 4, 4 * 25_000_000, start=3, off=(5,))
    assert est[4] == 0.0, est                               # todas retocadas: Retouch4me no suma


@caso
def luminar_en_el_mac():
    """5-dic-2026 («en Mac está instalado Luminar Neo y no lo detecta»): el Mac usa Luminar si lo tiene. Menús en
    español o inglés (con «…» y acentos), la orden de AppleScript, «N seleccionadas/selected», los preajustes de su
    carpeta de datos y, sin Luminar, Retouch4me sigue entregando en «Fotos finales»."""
    from rawflow import imagen_win, luminar_mac as lm, pipeline
    es = [["Archivo", "Catálogo", "Abrir…"], ["Archivo", "Catálogo", "Nuevo…"],
          ["Archivo", "Añadir carpeta con imágenes…"], ["Imagen", "Ajustes", "Copiar ajustes"],
          ["Imagen", "Ajustes", "Pegar ajustes"], ["Edición", "Nuevo álbum"]]
    en = [["File", "Catalog", "New..."], ["File", "Add Folder with Photos..."], ["Image", "Adjustments", "Copy Adjustments"]]
    assert lm.find_menu(lm.M_NEW, lm.M_CATALOG, es) == ["Archivo", "Catálogo", "Nuevo…"]   # no «Nuevo álbum»
    assert lm.find_menu(lm.M_NEW, lm.M_CATALOG, en) == ["File", "Catalog", "New..."]
    assert lm.find_menu(lm.M_ADD_FOLDER, (), es)[-1].startswith("Añadir carpeta")
    assert lm.find_menu(lm.M_ADD_FOLDER, (), en) == ["File", "Add Folder with Photos..."]
    assert lm.find_menu(lm.M_PASTE, (), es) == ["Imagen", "Ajustes", "Pegar ajustes"]
    assert lm.find_menu(lm.M_PASTE, (), en) is None
    sent = []
    old = lm._osa
    lm._osa = lambda s, timeout=30: sent.append(s) or ""
    try:
        lm.click_menu(["Archivo", "Catálogo", 'Nuevo "x"…'])
    finally:
        lm._osa = old
    assert sent and 'click menu item "Nuevo \\"x\\"…" of menu 1 of menu item "Catálogo" of menu 1 of menu bar item ' \
                    '"Archivo" of menu bar 1' in sent[0], sent
    assert lm._count("Exportar 411 seleccionadas", 411) == 411
    assert lm._count("411 selected", 411) == 411 and lm._count("41 selected", 411) == 411   # (el OCR se come una cifra)
    assert lm._count("JPEG · 100 % de calidad", 411) == 0
    # preajustes: carpeta de datos de Luminar (normal o de la App Store) → Users/<x>.lnp/template.lmps
    data = fresh("luminar-mac-datos") / "Luminar Neo"
    for name, sub in (("CINEMA", "Users"), ("Cinematic", "Users"), ("CINEMA AJUSTE", "Skylum")):
        write(data / "Data" / "Presets" / sub / f"{name}.lnp" / "template.lmps", json.dumps({"name": name}).encode())
    old_dirs = lm._data_dirs
    lm._data_dirs = lambda: [data]
    lm._preset_files.cache_clear()
    try:
        assert sorted(lm._user_presets()) == ["CINEMA", "Cinematic"], lm._user_presets()   # (no los de Skylum)
        assert lm.find_preset() == "CINEMA"
    finally:
        lm._data_dirs = old_dirs
        lm._preset_files.cache_clear()
    # con/sin Luminar en el Mac: dónde deja Retouch4me las suyas
    ev = fresh("luminar-mac-ev")
    sys0, na, ap = core.SYSTEM, imagen_win.no_apps, lm.app_path
    try:
        core.SYSTEM = "Darwin"
        imagen_win.no_apps = lambda: False
        lm.app_path = lambda: Path("/Applications/Luminar Neo.app")
        assert pipeline.luminar_on() and pipeline.luminar_mod() is lm
        assert pipeline.retouch_dir(ev) == ev / core.FINAL_SUBFOLDER
        assert not pipeline.luminar_on((core.STEP_LUM,))
        lm.app_path = lambda: None
        assert not pipeline.luminar_on()
        assert pipeline.retouch_dir(ev) == ev / core.LUMINAR_SUBFOLDER
    finally:
        core.SYSTEM, imagen_win.no_apps, lm.app_path = sys0, na, ap


@caso
def luminar_mac_comprueba_el_preajuste_sin_opencv():
    """En el Mac no hay OpenCV: «¿se aplicó el preajuste?» se mira con Qt. Volver a guardar la misma foto ≈ igual;
    con otro color, cambió."""
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from rawflow import luminar_mac as lm
    base = fresh("luminar-mac-diff")
    src, out = base / "src", base / "out"
    src.mkdir()
    out.mkdir()

    def foto(p: Path, c: QColor, q: int = 95):
        img = QImage(400, 300, QImage.Format.Format_RGB888)
        img.fill(c)
        for x in range(0, 400, 40):                      # algo de detalle
            for y in range(300):
                img.setPixelColor(x, y, QColor(20, 20, 20))
        assert img.save(str(p), "JPG", q)
    foto(src / "1.jpg", QColor(180, 140, 100))
    foto(out / "1.jpg", QColor(180, 140, 100), 85)       # igual, otra compresión
    foto(src / "2.jpg", QColor(180, 140, 100))
    foto(out / "2.jpg", QColor(150, 120, 120))           # «con el preajuste»
    n, same = lm.changed(src, out)
    assert n == 1 and same == ["1.jpg"], (n, same)


@caso
def aparecen_con_fundido():
    """5-dic-2026 («sigue mejorando las animaciones»): un botón que aparece entra con fundido y al acabar no le queda
    ningún efecto; uno con su propio brillo (Empezar) solo se muestra y lo conserva; la línea de estado funde un
    mensaje nuevo, pero no una cuenta atrás que avanza."""
    import time as _t
    from PySide6.QtWidgets import QApplication, QGraphicsOpacityEffect, QPushButton, QVBoxLayout, QWidget
    app = QApplication.instance() or QApplication([])
    from rawflow import anim, theme as T
    from rawflow.widgets import StatusLabel
    if T.reduce_motion():
        return                                          # (con «Reducir movimiento» no hay fundidos que mirar)
    win = QWidget()
    lay = QVBoxLayout(win)
    b, go, st = QPushButton("Reintentar"), QPushButton("Empezar"), StatusLabel("Conecta una memoria")
    for w in (b, go, st):
        lay.addWidget(w)
    b.hide()
    go.hide()
    win.show()
    app.processEvents()
    glow = anim.Glow(go)
    anim.reveal(b)
    anim.reveal(go)
    assert b.isVisible() and isinstance(b.graphicsEffect(), QGraphicsOpacityEffect)
    assert go.isVisible() and go.graphicsEffect() is glow.eff                    # su brillo sigue ahí
    anim.reveal(b)                                      # ya visible: no vuelve a empezar
    st.setText("RawFlow 4.62 está lista: se instala sola en 9 s")
    assert isinstance(st.graphicsEffect(), QGraphicsOpacityEffect)
    t0 = _t.time()
    while _t.time() - t0 < 0.8:
        app.processEvents()
        _t.sleep(0.02)
    assert b.graphicsEffect() is None and st.graphicsEffect() is None             # acabado: sin efecto (no cuesta)
    st.setText("RawFlow 4.62 está lista: se instala sola en 8 s")
    assert st.graphicsEffect() is None                  # cuenta atrás: sin parpadeo
    glow.timer.stop()
    win.close()


@caso
def muro_de_fotos_del_lobby():
    """5-dic-2026 («el lobby, como collage animado»; propuesta 1, «Muro inclinado»): las fotos van dentro de RawFlow
    con sus créditos; el muro cubre la ventana, cada fotograma cuesta poco, se mueve a lo largo de las columnas y se
    queda quieto durante un evento, al fondo o con «Reducir movimiento»."""
    import time as _t
    from PySide6.QtWidgets import QApplication, QWidget
    app = QApplication.instance() or QApplication([])
    from rawflow import muro
    d = muro.photo_dir()
    fotos = sorted(d.glob("*.jpg")) if d else []
    assert len(fotos) >= 30, fotos
    cred = (d / "CREDITOS.txt").read_text(encoding="utf-8")
    for f in fotos:                                     # cada foto con su autor y su licencia
        assert f"{f.name}  " in cred, f.name
    assert cred.count("Licencia: ") == len(fotos) and cred.count("Autor: ") == len(fotos)
    assert sum(f.stat().st_size for f in fotos) < 4_000_000          # ligeras (van dentro del instalador)
    busy = [False]
    win = QWidget()
    win.resize(1280, 720)
    m = muro.Muro(win, content=lambda: None, busy=lambda: busy[0])
    m.setGeometry(win.rect())
    win.show()
    app.processEvents()
    m._build()
    assert m.cols and m.buf is not None
    m._render()
    a = m.buf.copy()
    ts = []
    for _ in range(10):
        m.moved += 0.033
        t0 = _t.perf_counter()
        m._render()
        ts.append(_t.perf_counter() - t0)
    assert m.buf != a                                   # se movió
    assert sorted(ts)[5] < 0.030, ts                     # un fotograma, muy por debajo de los 50 ms que tiene
    cov = sum(1 for x in range(0, 1280, 64) for y in range(0, 720, 48)
              if m.buf.pixelColor(x, y).name() != "#0d0e11")
    assert cov > 0.6 * 20 * 15, cov                    # el muro llena la ventana (salvo los huecos entre fotos)
    busy[0] = True
    assert not m.moving()                               # durante un evento: quieto
    win.close()


# ---------------------------------------------------------------- 4.81: las 100 mejoras de interfaz y animaciones
def _contraste(a: str, b: str) -> float:
    def lum(hx):
        hx = hx.lstrip("#")
        r, g, b_ = (int(hx[i:i + 2], 16) / 255 for i in (0, 2, 4))
        f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b_)
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


@caso
def contraste_de_los_textos():
    """8-dic-2026 (mejora 86): cada color de texto del tema se lee (WCAG AA, 4,5:1) sobre los tres fondos donde va:
    la ventana, los paneles y el menú ⚙. FAINT daba 4,4:1 sobre el menú: ahora 4,6:1."""
    from rawflow import theme as T
    fondos = {"BG": T.BG, "SURFACE": T.SURFACE, "SURFACE_2": T.SURFACE_2}
    for fg in ("TEXT", "MUTED", "FAINT", "ACCENT", "OK", "WARN", "DANGER"):
        for k, bg in fondos.items():
            c = _contraste(getattr(T, fg), bg)
            assert c >= 4.5, (fg, k, round(c, 2))
    assert _contraste(T.ACCENT_INK, T.ACCENT) >= 7                    # el texto del botón lima
    assert _contraste(T.ACCENT_DIM, T.SURFACE_2) >= 3                 # interruptores de los pasos (no es texto: 3:1)


def _jpg_con_xmp(p: Path, raw_name: str) -> Path:
    """Un JPEG como los finales: numerado, y de qué foto viene solo lo dicen sus metadatos (crs:RawFileName)."""
    from PySide6.QtGui import QColor, QImage
    im = QImage(96, 64, QImage.Format.Format_RGB32)
    im.fill(QColor("#808a90"))
    p.parent.mkdir(parents=True, exist_ok=True)
    im.save(str(p))
    data = p.read_bytes()
    xmp = (b'http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.'
           b'org/1999/02/22-rdf-syntax-ns#"><rdf:Description xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/" '
           b'crs:RawFileName="' + raw_name.encode() + b'"/></rdf:RDF></x:xmpmeta>')
    p.write_bytes(data[:2] + b"\xff\xe1" + (len(xmp) + 2).to_bytes(2, "big") + xmp + data[2:])
    return p


@caso
def interfaz_481_piezas():
    """8-dic-2026 (mejoras 13-15, 27, 44, 49, 54, 100): las piezas nuevas, sin ventana.
    · la ruta se dice como «Escritorio › 8 dic 2026»;
    · la tarjeta sabe sus días y cámaras, y cuántas fotos ya pasaron por RawFlow (importadas.json);
    · el historial guarda cada evento;
    · los ajustes se exportan SIN claves ni lo que es de este equipo, y las rutas que no existen aquí no se importan;
    · «Antes y después» empareja la foto final numerada («2.jpg») con su DNG por los metadatos, no por el nombre;
    · antes de cerrar tus programas hay CLOSE_GRACE s con «No cerrar», y con él no se cierra nada."""
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from PySide6.QtCore import QSettings
    from rawflow import pipeline, ux
    from rawflow.ux_dialogos import find_pair
    home = Path.home()
    assert ux.friendly_path(home / "Desktop" / "8 dic 2026") == "Escritorio › 8 dic 2026"
    assert ux.friendly_path(Path("E:/") / "Eventos" / "Boda") in ("E: › Eventos › Boda", "E:/ › Eventos › Boda") or \
        sys.platform != "win32", ux.friendly_path(Path("E:/") / "Eventos" / "Boda")
    d = fresh("ui481")
    log = d / "registro.log"
    card = fresh("ui481-memoria")
    files = [raw(card, f"DSC_{i:04d}.NEF", i) for i in range(4)] + [raw(card, "IMG_0001.CR3", 9)]
    days, cams = ux.card_info(files)
    assert sum(n for _, n in days) == 5 and dict(cams) == {"Nikon": 4, "Canon": 1}, (days, cams)
    assert ux.imported_count(log, files) == 0
    ux.imported_add(log, files[:3])
    ux._IMP.clear()                                        # (otra vez desde el disco, como al abrir RawFlow)
    assert ux.imported_count(log, files) == 3
    ux.history_add(log, {"nombre": "Boda A", "ok": True, "fotos": 820})
    ux.history_add(log, {"nombre": "XV B", "ok": False, "fotos": 0})
    assert [x["nombre"] for x in ux.history_load(log)] == ["Boda A", "XV B"]
    s1 = QSettings(str(d / "a.ini"), QSettings.Format.IniFormat)
    for k, v in {"pasos_apagados": "3", "imagen_api_key": "SECRETO", "modo_rapido": "1", "ventana": "x",
                 "problemas_vistos": 7, "dest_base_v2": str(d / "no-existe"), "copia_destino": str(d)}.items():
        s1.setValue(k, v)
    n = ux.export_settings(s1, d / "aj.json")
    txt = (d / "aj.json").read_text(encoding="utf-8")
    assert "SECRETO" not in txt and "problemas_vistos" not in txt and '"ventana"' not in txt, txt
    assert "modo_rapido" in txt and n == 4, (n, txt)       # «rapido» lleva «api» dentro: no es una clave
    s2 = QSettings(str(d / "b.ini"), QSettings.Format.IniFormat)
    m = ux.import_settings(s2, d / "aj.json")
    assert m == 3 and s2.value("pasos_apagados") == "3" and s2.value("dest_base_v2") is None, m
    assert s2.value("copia_destino") == str(d) and s2.value("imagen_api_key") is None
    # antes y después
    ev = fresh("ui481-evento")
    for st in ("DSC_0001", "DSC_0002", "DSC_0003"):
        write(ev / core.OUTPUT_SUBFOLDER / f"{st}-DxO_DeepPRIME XD2s.dng", b"II*\x00" + bytes(64))
    final = ev / core.LUMINAR_SUBFOLDER
    for i, st in enumerate(("DSC_0003", "DSC_0001", "DSC_0002"), 1):
        _jpg_con_xmp(final / f"{i}.jpg", f"{st}-DxO_DeepPRIME XD2s.dng")
    pair = find_pair(ev, final)
    assert pair is not None, "sin pareja"
    dng, jpg = pair
    assert core.source_stem(jpg) == core.dng_base(dng), (dng.name, jpg.name)
    assert find_pair(fresh("ui481-vacio")) is None
    # mejora 54: el aviso antes de cerrar programas
    assert pipeline.apps_to_close_names() == []            # en las pruebas: nada (no se cierra nada de verdad)
    from unittest import mock
    p = pipeline.Pipeline.__new__(pipeline.Pipeline)
    p.keep_apps, p._stop = True, False
    seen, quit_calls = [], []
    p.closing_soon = mock.Mock(emit=seen.append)
    p.detail = mock.Mock(emit=lambda s: None)
    with mock.patch.object(pipeline, "apps_to_close_names", lambda: ["Chrome", "Word"]), \
            mock.patch.object(pipeline, "quit_other_apps", lambda *a, **k: quit_calls.append(1)), \
            mock.patch.object(pipeline, "CLOSE_GRACE", 0.3):
        p._quit_others()
        assert seen == ["Chrome, Word"] and quit_calls == []          # «No cerrar»: nada se cierra
        p.keep_apps = False
        p._quit_others()
        assert quit_calls == [1]                                      # sin pulsarlo: se cierran, como siempre


def _cortados(win) -> list:
    """Lo que se ve de la ventana y se sale de ella o queda más angosto de lo que necesita (mejoras 95 y 96)."""
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtWidgets import QAbstractButton, QLabel, QLineEdit, QWidget
    out = []
    full = QRect(QPoint(0, 0), win.size())
    for w in win.findChildren(QWidget):
        if not isinstance(w, (QAbstractButton, QLabel, QLineEdit)) or not w.isVisible() or w.window() is not win or w.width() <= 2 or w.height() <= 2:
            continue
        r = QRect(w.mapTo(win, QPoint(0, 0)), w.size())
        txt = (getattr(w, "text", lambda: "")() or "").strip()
        if not full.contains(r):
            out.append(("fuera", type(w).__name__, txt[:30], r.getRect()))
        elif isinstance(w, QAbstractButton) and txt and w.width() < w.minimumSizeHint().width() - 1:
            out.append(("angosto", txt[:30], w.width(), w.minimumSizeHint().width()))
    return out


def _captura(nombre: str, img) -> str:
    """(mejora 94) Guarda la captura y la compara con la de la vez anterior en este equipo; dice cuánto cambió."""
    # (28-dic-2026) en lo temporal: iba a AppData/Local/RawFlow, y RawFlow se la llevaba a su carpeta como si fuera suya
    base = Path(tempfile.gettempdir()) / "rawflow-capturas-pruebas"
    base.mkdir(parents=True, exist_ok=True)
    p = base / f"{nombre}.png"
    from PySide6.QtGui import QImage
    prev = QImage(str(p)) if p.exists() else None
    img.save(str(p))
    if prev is None or prev.size() != img.size():
        return "nueva"
    a, b = prev.scaled(160, 100), img.scaled(160, 100)
    diff = sum(1 for x in range(160) for y in range(100)
               if abs(a.pixelColor(x, y).lightness() - b.pixelColor(x, y).lightness()) > 24)
    return f"{diff / 160:.0f} % distinta"


@caso_antigua
def ventana_481():
    """8-dic-2026 (mejoras 4, 5, 9, 17, 23, 41-43, 54, 80, 82, 94-96): la ventana con lo nuevo.
    · el cursor llega al nombre; Enter empieza; hay 6 atajos (Ctrl+, Ctrl+N Ctrl+O F1 Ctrl+L Ctrl+H);
    · el menú ⚙ tiene secciones que se pliegan y se recuerdan;
    · la fecha del nombre se cambia con un calendario, sin tocar «Boda -» ni lo que va detrás;
    · lo escrito tras la fecha se recuerda y se sugiere;
    · el espacio del disco de destino se dice antes de empezar; al arrastrar se cuentan los RAW;
    · al terminar: tira de fotos finales (con ancho: antes se quedaba en 0 px) y los botones de después;
    · los avisos cortos van en una línea, como mucho 3 a la vez;
    · a 1280×720 y a 1536×864 (Windows al 150 % y al 125 % en 1080p) nada se corta ni se sale."""
    from PySide6.QtCore import QDate
    from PySide6.QtGui import QImage, QColor
    from PySide6.QtWidgets import QApplication, QPushButton
    app = QApplication.instance() or QApplication([])
    from rawflow import app as ra, theme as T, ux
    import time as _t

    def pump(sec):
        t0 = _t.monotonic()
        while _t.monotonic() - t0 < sec:
            app.processEvents()
            _t.sleep(0.01)
    s = ra.user_settings()
    s.setValue("autorun", False)
    s.remove("menu_plegado")
    s.remove("nombres_recientes")
    w = ra.MainWindow()
    try:
        w.resize(1280, 720)
        w.show()
        pump(0.8)
        assert len(w._sc) == 6
        assert app.focusWidget() is w.name_edit and not w.name_edit.hasSelectedText()
        corte = _cortados(w)
        assert not corte, corte
        print(f"      captura 1280×720: {_captura('inicio_1280x720', w.grab().toImage())}")
        w._open_menu()
        pump(0.5)
        # (21-dic-2026) Ajustes es un panel de pestañas: se recuerda la última que se abrió
        assert set(w.menu_tabs) == {"pasos", "ajustes", "programas", "soporte"}
        w.menu_tabs["soporte"][0].click()
        assert str(s.value("ajustes_pestana", "")) == "soporte"
        assert w.menu_stack.currentWidget() is w.menu_tabs["soporte"][1]
        w.menu_tabs["pasos"][0].click()
        assert str(s.value("ajustes_pestana", "")) == "pasos"
        w.menu.hide()
        # nombre: fecha, sugerencias
        w.name_edit.setText("Boda - " + core.date_name() + " Ana y Luis")
        w._date_chosen(QDate(2026, 11, 28))
        assert w.name_edit.text() == "Boda - 28 nov 2026 Ana y Luis", w.name_edit.text()
        w._remember_name(w.name_edit.text())
        w._name_typed(core.date_name() + " A")
        assert w._name_model.stringList()[0] == core.date_name() + " Ana y Luis", w._name_model.stringList()
        w._new_event()
        assert w.name_edit.text().strip() == core.date_name()
        # espacio y arrastre
        w._space_text(10 * 1024 ** 3)
        assert w.space_line.isVisibleTo(w) and "libres" in w.space_line.text(), w.space_line.text()
        card = fresh("ui481-arrastre")
        for i in range(7):
            raw(card, f"DSC_{i:04d}.NEF", i)
        assert w._drop_count([card]) == "7 fotos RAW"
        # avisos
        t1 = ux.toast(w.centralWidget(), "Ruta copiada", "ok")
        assert t1 is not None and not t1.lbl.wordWrap() and t1.height() < 60, t1.height()
        for i in range(4):
            ux.toast(w.centralWidget(), f"aviso {i}", "info")
        pump(0.1)
        vivos = [t for t in ux.Toast._de(w.centralWidget()) if not getattr(t, "_closing", False)]
        assert len(vivos) == 3, len(vivos)
        # mejora 54 en la ventana: «No cerrar»
        class _P:
            keep_apps = False

            def isRunning(self):
                return False
        w.pipe = _P()
        w._closing_soon("Chrome, Word")
        pump(0.1)
        b = [x for x in w.centralWidget().findChildren(QPushButton) if x.text() == "No cerrar"]
        assert b, "sin «No cerrar»"
        b[-1].click()
        assert w.pipe.keep_apps
        w.pipe = None
        # final del evento: tira de fotos y botones
        fin = fresh("ui481-fin") / "Fotos finales"
        for i in range(14):
            im = QImage(300, 200, QImage.Format.Format_RGB32)
            im.fill(QColor.fromHsv(i * 25, 120, 200))
            fin.mkdir(parents=True, exist_ok=True)
            im.save(str(fin / f"{i + 1}.jpg"))
        w._open_target = fin
        w.result_strip.set_folder(fin)
        w.after_row.show()
        pump(1.0)
        st = w.result_strip
        assert st.width() > 600 and len(st.imgs) == 13, (st.width(), len(st.imgs))       # (la grande y dos filas de 6)
        assert [q.name for q in st.paths][:3] == ["1.jpg", "2.jpg", "3.jpg"], [q.name for q in st.paths]
        corte = _cortados(w)
        assert not corte, corte
        print(f"      captura final 1280×720: {_captura('final_1280x720', w.grab().toImage())}")
        w._hide_result()
        pump(0.6)                              # (14-dic-2026) se van encogiéndose (≈0,3 s), no de golpe
        assert not st.isVisibleTo(w) and not w.after_row.isVisibleTo(w)
        w.resize(1536, 864)
        pump(0.4)
        corte = _cortados(w)
        assert not corte, corte
        T.set_motion_level("ninguna")
        assert T.reduce_motion() and not T.decorative()
        T.set_motion_level("completas")
    finally:
        T.set_motion_level("completas")
        w.shutdown()
        w.close()


@caso_antigua
def pantallas_sin_cortes():
    """8-dic-2026 (el usuario: «tiene algunos bugs y problemas visuales y adaptabilidad en las pantallas y no me gusta
    que el fondo se mueva con el mouse»):
    · el muro de fotos ya no se mueve con el ratón (sin paralaje);
    · el menú ⚙ se abre DEBAJO de ⚙ (a 1080 se abría arriba del todo, tapando ⚙ y «Todo listo») y se desplaza por dentro;
    · el calendario va oscuro: cabecera sin blanco, sábados y domingos sin rojo, días de después de hoy apagados;
    · en pantallas bajas, el tiempo estimado enseña solo el total (los pasos, al pasar el ratón);
    · Boda / XV años / Otro: con la pieza lima quieta, solo el elegido va en oscuro;
    · proceso: «Apagar la PC» y «Apagar monitores» en una fila (a 720 y 768 tapaban «JPEGmini»); en la
      ultrapanorámica los botones van dentro del bloque centrado; «8:20 · faltan 6 min» se ve entero (o queda el
      reloj, nunca «faltan 6 …»); al terminar, el paso que iba ya no dice «faltan…»."""
    from PySide6.QtCore import QDate, QRect, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetrics
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from rawflow import app as ra, muro, runscreen
    import time as _t

    def pump(sec):
        t0 = _t.monotonic()
        while _t.monotonic() - t0 < sec:
            app.processEvents()
            _t.sleep(0.01)
    assert not hasattr(muro.Muro, "_parallax") and not hasattr(muro, "PARALLAX")
    # --- proceso
    assert runscreen._inset(QRect(0, 0, 1920, 1080)) == 0 and runscreen._inset(QRect(0, 0, 2752, 1152)) == 352
    mb = runscreen.MonitorsButton()
    mb.adjustSize()
    if mb.btn.isVisibleTo(mb):
        assert mb.pc.geometry().top() == mb.btn.geometry().top() and mb.height() < 60, (mb.pc.geometry(), mb.height())
    mb.deleteLater()
    rs = runscreen.RunScreen(list(ra.STEPS))
    rs.state = ["done", "done", "done", "run", "wait", "wait", "wait", "wait"]
    rs.times = ["0:42", "3:10", "1:05", "8:20  ·  faltan 6 min", "", "", "", ""]
    W, H = 1920, 1080
    rs._seg_rs = rs._seg_rects(W, H)
    fm = QFontMetrics(rs._f(max(11.0, H * 0.016), QFont.Weight.Medium, tnum=True))
    r = rs._seg_rs[3]
    w0 = r.width() - 30
    tw, txt = rs._seg_time(3, rs.times[3], fm, w0)
    assert txt == rs.times[3] and fm.horizontalAdvance(txt) <= tw, (tw, txt)            # cabe alargándose
    rs.times[4] = "≈ 4 min"                                    # la columna de al lado ocupada: queda el reloj
    tw, txt = rs._seg_time(3, rs.times[3], fm, 60)
    assert txt == "8:20" and "…" not in txt, txt
    rs.times[4] = ""
    rs.finish(False, "Parado", "", lambda: None, hold=60)
    assert rs.times[3] == "8:20" and rs.times[0] == "0:42", rs.times
    rs.timer.stop()
    rs.deleteLater()
    # --- ventana
    s = ra.user_settings()
    s.setValue("autorun", False)
    w = ra.MainWindow()
    try:
        w.resize(1280, 720)
        w.show()
        pump(0.8)
        assert w.timepanel.rows_box.isHidden() and "Mover" in w.timepanel.total.toolTip()     # (720: solo el total)
        w._open_menu()
        pump(0.5)
        # (21-dic-2026) Ajustes es una página centrada sobre la ventana (antes, un menú bajo ⚙): entera en la pantalla,
        # centrada en horizontal, con el fondo oscurecido detrás; al cerrarla, el fondo se va
        scr = w.screen().availableGeometry()
        g, win = w.menu.geometry(), w.frameGeometry()
        assert scr.contains(g), (g, scr)
        assert abs(g.center().x() - win.intersected(scr).center().x()) <= 2, (g, win)
        assert w.menu_scrim.isVisible() and w.menu_scrim.geometry() == w.centralWidget().rect()
        assert w.menu_head.isVisible() and w.menu_close.isVisible()
        w.menu_close.click()
        pump(0.3)
        assert not w.menu.isVisible() and not w.menu_scrim.isVisible()
        w._pick_date()
        pump(0.3)
        cal = w._cal
        assert cal.headerTextFormat().background().color() != QColor("white")
        for d in (Qt.DayOfWeek.Saturday, Qt.DayOfWeek.Sunday):
            assert cal.weekdayTextFormat(d).foreground().color() != QColor(Qt.GlobalColor.red)
        assert cal.dateTextFormat(QDate.currentDate().addDays(1)).foreground().color() == QColor(w.CAL_OFF)
        pop = w._cal_pop
        assert cal.width() >= 340 and scr.contains(pop.geometry()), pop.geometry()
        today = QDate.currentDate()                             # (atajos: Ayer, Sábado y Domingo, antes de hoy)
        quick = {t: b._rf_date for b, t, _ in w._cal_quick}
        assert quick["Ayer"] == today.addDays(-1), quick
        assert quick["Sábado"].dayOfWeek() == 6 and 1 <= quick["Sábado"].daysTo(today) <= 7, quick
        assert quick["Domingo"].dayOfWeek() == 7 and 1 <= quick["Domingo"].daysTo(today) <= 7, quick
        pop.hide()
        w._set_kind("XV años")                                  # (teclas físicas) solo la elegida en lima
        w._sync_kind(w.name_edit.text())
        pump(0.4)
        lit = {k: bool(b.property("lit")) for k, b in w.kind_btns.items()}
        assert lit == {"Boda": False, "XV años": True}, lit
        w.resize(1920, 1040)
        pump(0.4)
        assert not w.timepanel.rows_box.isHidden()
    finally:
        w.shutdown()
        w.close()


def limpiar_ventanas() -> None:
    """(22-dic-2026) Las ventanas de cada prueba se borran DE VERDAD al terminarla: un `deleteLater()` pedido fuera del
    bucle de eventos no se cumple con `processEvents()`, y las de pruebas ya pasadas seguían vivas (y animándose) durante
    las siguientes. La memoria se recoge solo aquí, entre prueba y prueba: las dos tandas corren con el recolector de
    Python parado, como RawFlow (`ux.Recolector` dice por qué)."""
    if "PySide6.QtWidgets" not in sys.modules:
        return
    from PySide6.QtCore import QCoreApplication, QEvent
    if QCoreApplication.instance() is None:
        return
    import gc
    puesto = gc.isenabled()
    gc.disable()
    try:
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        gc.collect()
    finally:
        if puesto:
            gc.enable()


def nada_fallo_al_pintar() -> None:
    """(31-dic-2026) RawFlow ya no se cae si algo falla al dibujarse (ui/a_salvo.py): en las pruebas, que se note."""
    m = sys.modules.get("rawflow.ui.a_salvo")
    if m is not None and m.FALLOS:
        fs = m.FALLOS[:]
        m.FALLOS.clear()
        m._DICHOS.clear()
        raise AssertionError("falló al pintar: " + " · ".join(fs[:3]))


def tirones(segundos: float = 2.0) -> int:
    """La pausa más larga (ms) que da ahora el equipo al pedirle «duerme 3 ms»: suelto, menos de 20; con otra sesión exprimiéndolo, más de 1.000."""
    peor, fin = 0.0, time.perf_counter() + segundos
    while time.perf_counter() < fin:
        a = time.perf_counter()
        time.sleep(0.003)
        peor = max(peor, time.perf_counter() - a)
    return int(peor * 1000)


def a_la_otra(fn, limpia, veces: int = 6) -> int:
    """(31-dic-2026, dos compilaciones paradas por 13 pruebas distintas) Muchas pruebas miden una animación a media décima de segundo, y con el equipo a tirones no
    aciertan. La que falla se repite, y solo vale si pasa DOS veces seguidas: un fallo de verdad no lo consigue. → el intento en que lo logró (0: falla). El resultado
    dice siempre cuáles fueron: si una sale una y otra vez, hay algo que mirar."""
    seguidas, caidas = 0, 1
    for n in range(2, veces + 2):
        limpia()
        for _ in range(25):                        # (a que pase el tirón: medir en medio de otro no dice nada; un minuto como mucho)
            if tirones(1.0) < 40:
                break
            time.sleep(1.5)
        try:
            fn()
            nada_fallo_al_pintar()
            seguidas += 1
            if seguidas == 2:
                limpia()
                # (1-ene-2027: una prueba anticuada cayó cinco veces con el equipo en calma y se dio por «tirones») Cuatro caídas o más y nada que lo explique: es un fallo
                return 0 if caidas >= 4 and tirones(2.0) < 40 else n
        except Exception:  # noqa: BLE001
            seguidas = 0
            caidas += 1
            if n >= veces:                         # (ya no le quedan dos)
                break
    return 0


def main() -> int:
    import gc
    gc.disable()                                   # (ver limpiar_ventanas)
    ok, repetidas = 0, []
    for fn in RESULTS:
        try:
            fn()
            nada_fallo_al_pintar()
            print(f"  ✓ {fn.__name__}", flush=True)
            ok += 1
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            n = a_la_otra(fn, limpiar_ventanas)
            print(f"  {'↻' if n else '✗'} {fn.__name__}" + (f"  (bien dos veces seguidas, a la {n}.ª; el equipo da tirones de {tirones()} ms)" if n else ""), flush=True)
            ok += bool(n)
            repetidas += [fn.__name__] if n else []
        limpiar_ventanas()
    recoge()
    print(f"\n{ok} de {len(RESULTS)} pruebas bien" + (f" · {len(repetidas)} repetidas: {', '.join(repetidas)}" if repetidas else ""))
    return 0 if ok == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
