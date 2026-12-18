"""Pruebas numeradas de RawFlow: casos distintos (nombres duplicados, fallos a mitad, reintentos, actualizaciones…).
Lo que se comprueba en todas: el evento NO se para por una foto suelta, entrega el resultado final igualmente
(lo que no salió queda avisado) y un reintento sigue desde el paso donde se quedó, sin rehacer lo hecho.

    .venv/bin/python tests/pruebas_rawflow.py

Usan carpetas temporales y programas simulados (DxO, Imagen, Bridge, Retouch4me): no tocan el Escritorio, las memorias
ni las apps, y no cobran nada en Imagen.
"""
from __future__ import annotations

import os as _os
_os.environ["RAWFLOW_SIN_APPS"] = "1"      # las pruebas NUNCA manejan ImagenAI, Bridge ni Retouch4me de verdad
_os.environ["RAWFLOW_NIVELAR_DINO"] = "0"  # (17-dic-2026) ni la IA local al nivelar: lo mismo en cada equipo (pa45 la simula)
_os.environ["RAWFLOW_ETIQUETAS"] = "0"     # (17-dic-2026) ni etiquetas en las finales de prueba (pa48 las prueba)
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_duplicados as td  # noqa: E402

from rawflow import core  # noqa: E402

DXO = "/Applications/PureRAW 6/DxO PureRAW 6.app"
PRUEBAS = []
DNG_IMAGEN = b"DNG+imagen " + core.IMAGEN_MARK     # DNG ya editado por Imagen (lleva su crs:Temperature)
JPG_IMAGEN = b"J" * 1000 + b" " + core.IMAGEN_MARK  # JPEG de Bridge con las ediciones de Imagen


class Saltada(Exception):
    """La prueba no aplica en este sistema (p. ej. un recorrido que solo existe en el Mac): no cuenta como fallo."""


SOLO_MAC = sys.platform != "darwin"


def prueba(titulo: str, solo_mac: str = "", solo_win: str = ""):
    """`solo_mac` / `solo_win`: motivo por el que la prueba solo tiene sentido en el Mac / en Windows; en el otro
    sistema sale como «saltada»."""
    def deco(fn):
        if solo_mac or solo_win:
            def envuelta():
                if solo_mac and SOLO_MAC:
                    raise Saltada(f"solo Mac: {solo_mac}")
                if solo_win and sys.platform != "win32":
                    raise Saltada(f"solo Windows: {solo_win}")
                return fn()
            envuelta.__name__ = fn.__name__
            PRUEBAS.append((titulo, envuelta))
        else:
            PRUEBAS.append((titulo, fn))
        return fn
    return deco


def finales(ev: Path):
    return sorted(int(q.stem) for q in td.fin_dir(ev).glob("*.jpg"))      # (en el Mac: «Fotos finales»)


def con_dng_y_jpg(ev: Path, n: int, jpg: bool = True):
    """Evento con n RAW, sus DNG «editados por Imagen» y (si jpg) sus JPEG de Bridge."""
    dngs = ev / core.OUTPUT_SUBFOLDER
    for i in range(n):
        td.write(dngs / f"DSC{1000 + i}-DxO_DeepPRIME XD3.dng", DNG_IMAGEN)
        if jpg:
            td.write(core.event_of_dngs(dngs) / core.IMAGEN_SUBFOLDER / f"DSC{1000 + i}.jpg", JPG_IMAGEN)
    (dngs / ".rawflow_imagen_ok").write_text("ok", encoding="utf-8")
    return dngs


def dxo_que_falla(f, malas: set, llamadas: list):
    """«DxO» que nunca revela las fotos `malas` (archivo dañado) y avisa enseguida de que se paró."""
    from rawflow import pipeline as pl

    def wait(self, dngs, stems, want, stop, emit=True):
        t0 = time.monotonic()
        while time.monotonic() - t0 < 5:
            hechas = stems & {core.dng_base(q) for q in Path(dngs).glob("*.dng")}
            if len(hechas) >= len(stems - malas):
                break
            time.sleep(0.05)
        llamadas.append(len(stems))
        hechas = stems & {core.dng_base(q) for q in Path(dngs).glob("*.dng")}
        if len(hechas) < want:
            raise RuntimeError(f"DxO dejó de avanzar ({len(hechas)} de {want})")
        return hechas
    f._set(pl.Pipeline, "_wait_dxo", wait)
    batch = core.start_pureraw_batch

    def batch_sin_malas(app, raws):
        buenas = [r for r in raws if Path(r).stem.lower() not in malas]
        return batch(app, buenas) if buenas else Path("/nonexistent/batch.txt")   # DxO abre y no hace nada
    f._set(core, "start_pureraw_batch", batch_sin_malas)


def jpeg_xmp(raw_name: str, imagen: bool, extra: bytes = b"") -> bytes:
    """JPEG mínimo con XMP como el que deja Camera Raw: nombre del RAW y, si `imagen`, los ajustes de Imagen."""
    xmp = (b'<x:xmpmeta><rdf:Description xmpMM:PreservedFileName="' + raw_name.encode() + b'" '
           + (b'crs:Temperature="5200" ' if imagen else b'crs:WhiteBalance="As Shot" ') + b'/></x:xmpmeta>')
    payload = b"http://ns.adobe.com/xap/1.0/\x00" + xmp
    app1 = b"\xff\xe1" + (len(payload) + 2).to_bytes(2, "big") + payload
    return b"\xff\xd8" + app1 + b"\xff\xda\x00\x08" + b"\x00" * 6 + extra + b"\x00" * 200 + b"\xff\xd9"


def dng_xmp(imagen: bool) -> bytes:
    """DNG (TIFF) mínimo con su XMP en la etiqueta 700, con o sin las ediciones de Imagen."""
    import struct
    xmp = b"<x:xmpmeta>" + (b'crs:Temperature="5200"' if imagen else b'crs:Version="17.0"') + b"</x:xmpmeta>"
    ifd = struct.pack("<H", 1) + struct.pack("<HHII", 700, 1, len(xmp), 8 + 2 + 12 + 4) + struct.pack("<I", 0)
    return b"II*\x00" + struct.pack("<I", 8) + ifd + xmp + b"\x00" * 100


# ======================================================================= pruebas
@prueba("Evento normal de 12 fotos desde la memoria: llega entero, numerado del 1 al 12")
def p01():
    card, ev = td.fresh("p01_memoria"), td.fresh("p01_evento")
    files = [td.raw(card, f"DSC{1000 + i}.ARW", i) for i in range(12)]
    from rawflow.pipeline import Pipeline
    with td._Falsos() as f:
        (ev / core.OUTPUT_SUBFOLDER).mkdir(parents=True)
        (ev / core.OUTPUT_SUBFOLDER / ".rawflow_imagen_ok").write_text("ok", encoding="utf-8")
        p = Pipeline(ev, files, DXO, "CINEMA", [], 0)
        p._run_steps()
    assert "failed_step" not in p.summary and not p.summary.get("avisos"), p.summary
    assert not list((card / "DCIM").glob("*.ARW")), "las fotos tenían que salir de la memoria"
    # (7-dic-2026) al terminar, los RAW se borran y quedan solo sus 12 DNG de DxO; (14-dic-2026) sueltos en
    # «Original» con el nombre del evento y el número de su foto final
    nombres = [q.name for q in core.named_dngs(ev)]
    assert not core.good_raws(ev) and nombres == [f"{ev.name} -{i}.dng" for i in range(1, 13)], nombres
    assert not (ev / core.OUTPUT_SUBFOLDER).exists() and p.summary.get("dng_renombrados") == 12, p.summary
    assert p.summary.get("originales_borrados") == 12, p.summary
    assert finales(ev) == list(range(1, 13)), finales(ev)


@prueba("Dos memorias con fotos que se llaman igual (DSC1000 en las dos): ninguna pisa a otra")
def p02():
    a, b, ev = td.fresh("p02_a"), td.fresh("p02_b"), td.fresh("p02_ev")
    files = [td.raw(a, "DSC1000.ARW", 1), td.raw(a, "DSC1001.ARW", 2), td.raw(b, "DSC1000.ARW", 3)]
    sums = {td.h(Path(x.path)) for x in files}
    st = core.move_files_parallel(files, ev / core.RAW_SUBFOLDER, None, lambda: False, move=True)
    got = list((ev / core.RAW_SUBFOLDER).iterdir())
    assert st.failed == 0 and len(got) == 3 and {td.h(q) for q in got} == sums, [q.name for q in got]


@prueba("La misma memoria importada dos veces: no se duplica ninguna foto")
def p03():
    td.misma_memoria_otra_vez()


@prueba("Evento con un nombre que ya existe: se crea «… 2», nada se mezcla")
def p04():
    td.carpeta_evento_duplicada()


@prueba("Un RAW dañado que DxO no revela: el evento termina igual con las demás y lo avisa")
def p05():
    ev = td._evento_tandas(10)
    llamadas = []
    with td._Falsos() as f:
        dxo_que_falla(f, {"dsc1003"}, llamadas)
        (ev / core.OUTPUT_SUBFOLDER).mkdir(parents=True)
        (ev / core.OUTPUT_SUBFOLDER / ".rawflow_imagen_ok").write_text("ok", encoding="utf-8")
        p = td._correr(ev, core.STEP_DXO)
    assert "failed_step" not in p.summary, p.summary
    assert len(llamadas) == 3, llamadas                     # 3 intentos de DxO y luego se aparta
    assert any("DSC1003" in a for a in p.summary.get("avisos", [])), p.summary
    assert finales(ev) == list(range(1, 10)), finales(ev)     # 9 fotos entregadas
    assert p.summary.get("apartadas") == {"dsc1003": "DxO no pudo revelarla"}, p.summary
    assert not (ev / core.OUTPUT_SUBFOLDER / core.APARTADAS).exists(), "no deja marcas en la carpeta"


@prueba("Bridge se deja una foto sin exportar: reintenta solo esa y, si no sale, el evento SE PARA en Imagen "
        "(regla del 26-nov-2026: ningún paso se salta)", solo_mac="Imagen por tandas mientras DxO trabaja")
def p06():
    from rawflow import imagen_ui
    ev = td._evento_tandas(8)
    con_dng_y_jpg(ev, 8, jpg=False)
    intentos = []
    with td._Falsos() as f:
        run = imagen_ui.run

        def bridge_sin_una(ev_, sub, log, **k):
            intentos.append(sub)
            out = run(ev_, sub, log, **k)
            (Path(k["out_dir"]) / "DSC1005.jpg").unlink(missing_ok=True)   # esa no sale nunca
            return out
        f._set(imagen_ui, "run", bridge_sin_una)
        p = td._correr(ev, 3)
    assert p.summary.get("failed_step") == core.STEP_IMG, p.summary          # se para en Imagen
    assert len(intentos) >= 2 and any(s.startswith("Original/DNGs/Tanda") for s in intentos[1:]), intentos  # reintenta la que falta
    assert not finales(ev), finales(ev)                                      # nada se entrega a medias


@prueba("Retouch4me no puede con una foto: lo reintenta SOLO con esa y, si no sale, el evento SE PARA en Retouch4me "
        "(regla del 26-nov-2026: ningún paso se salta; nunca se entrega una foto sin retocar)")
def p07():
    from rawflow import retouch_engine as re_
    ev = td._evento_tandas(6)
    con_dng_y_jpg(ev, 6)
    llamadas = []
    with td._Falsos() as f:
        def retouch(src, dest, log, **k):
            Path(dest).mkdir(parents=True, exist_ok=True)
            todo = [p for p in sorted(Path(src).glob("*.jpg")) if not (Path(dest) / p.name).exists()]
            llamadas.append(len(todo))
            for p in todo:
                if p.stem != "DSC1002":
                    td.write(Path(dest) / p.name, b"RETOCADA")
            raise RuntimeError("Retouch4me: 1 fotos sin retocar (DSC1002.jpg: error del plugin)")
        f._set(re_, "retouch", retouch)
        p = td._correr(ev, 4)
    assert p.summary.get("failed_step") == core.STEP_RET, p.summary    # se para en Retouch4me
    assert llamadas == [6, 1, 1, 1], llamadas                  # 4 intentos, cada uno solo con la que falta
    fin = td.fin_dir(ev)
    assert not any(q.read_bytes() == JPG_IMAGEN for q in fin.glob("*.jpg"))  # ninguna «final» sin retocar


@prueba("CineSlide falla siempre: el evento SE PARA en CineSlide (regla del 26-nov-2026: ningún paso se salta); "
        "las fotos finales ya hechas se quedan y se reintenta desde ese paso")
def p08():
    from rawflow import pipeline as pl
    ev = td._evento_tandas(5)
    con_dng_y_jpg(ev, 5)
    veces = []
    with td._Falsos() as f:
        def present(self):
            veces.append(1)
            raise RuntimeError("CineSlide no pudo crear el video")
        f._set(pl.Pipeline, "_present", present)
        p = td._correr(ev, 4)
    assert p.summary.get("failed_step") == core.STEP_PRES and len(veces) == 3, (p.summary, veces)
    assert finales(ev) == list(range(1, 6)), p.summary


@prueba("Retouch4me se corta a mitad: el reintento automático hace SOLO las que faltan")
def p09():
    from rawflow import retouch_engine as re_
    ev = td._evento_tandas(10)
    con_dng_y_jpg(ev, 10)
    llamadas = []
    with td._Falsos() as f:
        def retouch(src, dest, log, **k):
            Path(dest).mkdir(parents=True, exist_ok=True)
            todo = [p for p in sorted(Path(src).glob("*.jpg")) if not (Path(dest) / p.name).exists()]
            llamadas.append(len(todo))
            for n, p in enumerate(todo):
                if len(llamadas) == 1 and n == 4:
                    raise RuntimeError("El motor de Retouch4me dejó de avanzar (4 de 10)")
                td.write(Path(dest) / p.name, b"RETOCADA")
            return len(list(Path(dest).glob("*.jpg")))
        f._set(re_, "retouch", retouch)
        p = td._correr(ev, 4)
    assert "failed_step" not in p.summary and llamadas == [10, 6], (p.summary, llamadas)
    assert finales(ev) == list(range(1, 11)) and not p.summary.get("avisos"), p.summary


@prueba("«Reintentar desde el paso 4»: no repite DxO, Imagen ni Bridge")
def p10():
    ev = td._evento_tandas(7)
    con_dng_y_jpg(ev, 7)
    lotes = []
    with td._Falsos() as f:
        f._set(core, "start_pureraw_batch", lambda app, raws: lotes.append(len(raws)))
        p = td._correr(ev, 4)
    assert "failed_step" not in p.summary, p.summary
    assert lotes == [] and f.bridges == [] and f.ediciones == [] and [c[0] for c in f.ret_calls] == [7]
    assert finales(ev) == list(range(1, 8))


@prueba("RawFlow se cierra de golpe a mitad de un paso: al abrirlo ofrece seguir desde ESE paso")
def p11():
    from types import SimpleNamespace as NS
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from rawflow import app as A
    QApplication.instance() or QApplication([])
    s = QSettings(str(td.TMP / "ajustes.ini"), QSettings.Format.IniFormat)
    ev = td.fresh("p11_evento")
    w = NS(settings=s, last_event=ev, pills=[NS(set=lambda st: None) for _ in range(5)],
           runscreen=NS(set_step=lambda i, st: None, set_eco=lambda on: None),
           status=NS(setText=lambda t: None), timepanel=NS(step=lambda i, st: None, dur=[None] * 5),
           _run_tick=lambda: None, pipe=None, estimator=None, run_n=1, run_bytes=1)
    w._remember_pending = lambda e, st: A.MainWindow._remember_pending(w, e, st)
    for i in range(4):                                      # pasos 1-4 en marcha… y se va la luz en el 4
        A.MainWindow._on_step(w, i, "run")
    assert s.value("pendiente_evento") == str(ev) and int(s.value("pendiente_paso")) == 3, dict(
        evento=s.value("pendiente_evento"), paso=s.value("pendiente_paso"))
    A.MainWindow._remember_pending(w, ev, None)             # al terminar bien, se olvida
    assert s.value("pendiente_evento", "") == ""


@prueba("Imagen falla en una tanda (evento grande): al reintentar no se cobra otra vez lo ya editado")
def p12():
    td.tandas_falla_imagen_y_se_retoma_sin_recobrar()


@prueba("Corte de luz con un DNG a medio escribir: se detecta y se rehace solo ese")
def p13():
    td.dng_cortado_no_cuenta()


@prueba("Bridge exportó algunas dos veces (-2, «-DxO»): se limpian, sin fotos repetidas")
def p14():
    td.exportaciones_de_bridge_repetidas()


@prueba("Numeración final 1, 2, 3… en orden de captura, sin pisar ninguna (aunque una ya se llame «2»)")
def p15():
    td.numeracion_final_sin_pisar()


@prueba("Actualización de CineSlide: la versión instalada tiene todo lo que RawFlow usa para la presentación")
def p16():
    import ast
    f = Path.home() / "Library/Application Support/CineSlide/CineSlide.py"
    if not f.exists():
        return
    tree = ast.parse(f.read_text(encoding="utf-8-sig"))
    top = {getattr(n, "name", None) for n in tree.body} | {t.id for n in tree.body if isinstance(n, ast.Assign)
                                                            for t in n.targets if isinstance(t, ast.Name)}
    need = {"MANIFEST", "_prefs_cargar", "T1_INTERNAS", "T6_INTERNAS", "AJUSTES_FIJOS", "_clave_natural",
            "_HOOK_PROGRESO", "formatos_de_video", "crear_presentacion_express"}
    assert need <= top, need - top
    fn = next(n for n in tree.body if getattr(n, "name", "") == "crear_presentacion_express")
    args = [a.arg for a in fn.args.args] + [a.arg for a in fn.args.kwonlyargs]
    assert {"musica", "carpeta_salida", "nombre"} <= set(args), args


@prueba("Actualización de RawFlow: el historial de tiempos de versiones anteriores (y líneas rotas) se lee igual")
def p17():
    from rawflow import timing
    hist = td.TMP / "tiempos.csv"
    hist.write_text("fecha,fase,fotos,bytes,segundos\n2026-11-18 10:00,dxo,7,0,90\n"
                    "basura,,,\n2026-11-20 17:45,bridge,408,1,1180.6\n2026-11-22 03:59,ret,468,1,34826\n"
                    "2026-11-22 04:12,pres,480,1,751\n2026-11-22 04:13,fase_nueva,3,1,2\n", encoding="utf-8")
    orig = timing.HIST
    timing.HIST = hist
    try:
        est = timing.Estimator().estimate(480, 480 * 30_000_000)
    finally:
        timing.HIST = orig
    assert len(est) == 8 and all(e > 0 for e in est), est           # (4-dic-2026: 8 pasos, + JPEGmini)
    assert 400 * 60 < est[core.STEP_RET] < 600 * 75, est     # Retouch4me: lo medido en este Mac


@prueba("Memoria con una foto que no se puede leer: se copian las demás, esa se queda en la memoria y se avisa")
def p18():
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        raise Saltada("como administrador (root) todo se puede leer")
    card, ev = td.fresh("p18_memoria"), td.fresh("p18_evento")
    files = [td.raw(card, f"DSC{1000 + i}.ARW", i) for i in range(6)]
    mala = Path(files[2].path)
    candado = None
    if sys.platform == "win32":                               # Windows: chmod no quita la lectura; se bloquea
        import msvcrt
        candado = open(mala, "rb")
        msvcrt.locking(candado.fileno(), msvcrt.LK_NBLCK, mala.stat().st_size)
    else:
        os.chmod(mala, 0)                                     # ilegible, como un sector dañado
    from rawflow.pipeline import Pipeline
    try:
        with td._Falsos():
            (ev / core.OUTPUT_SUBFOLDER).mkdir(parents=True)
            (ev / core.OUTPUT_SUBFOLDER / ".rawflow_imagen_ok").write_text("ok", encoding="utf-8")
            p = Pipeline(ev, files, DXO, "CINEMA", [], 0)
            p._run_steps()
    finally:
        if candado:
            msvcrt.locking(candado.fileno(), msvcrt.LK_UNLCK, mala.stat().st_size)
            candado.close()
        else:
            os.chmod(mala, 0o644)
    assert "failed_step" not in p.summary, p.summary
    assert mala.exists(), "la foto que no se pudo leer tiene que seguir en la memoria"
    assert any("DSC1002" in a for a in p.summary.get("avisos", [])), p.summary
    assert finales(ev) == list(range(1, 6)), finales(ev)


@prueba("Fallo general (Retouch4me no va con casi ninguna): se para en ese paso y el reintento sigue desde ahí")
def p19():
    from rawflow import retouch_engine as re_
    ev = td._evento_tandas(10)
    con_dng_y_jpg(ev, 10)
    with td._Falsos() as f:
        def roto(src, dest, log, **k):
            raise RuntimeError("Retouch4me: 10 fotos sin retocar (licencia caducada)")
        f._set(re_, "retouch", roto)
        p = td._correr(ev, 4)
    assert p.summary.get("failed_step") == core.STEP_RET, p.summary   # no se entregan 10 fotos sin retocar a escondidas
    assert not list(td.fin_dir(ev).glob("*.jpg"))
    lotes = []
    with td._Falsos() as g:
        g._set(core, "start_pureraw_batch", lambda app, raws: lotes.append(len(raws)))
        p2 = td._correr(ev, 4)                                # «Reintentar desde el paso 4»
    assert "failed_step" not in p2.summary and lotes == [] and g.bridges == [], p2.summary
    assert finales(ev) == list(range(1, 11))


@prueba("Esc ×3 a mitad de Retouch4me: se cancela al instante y el reintento hace solo las que faltaban")
def p20():
    from rawflow import retouch_engine as re_
    from rawflow.pipeline import Pipeline
    ev = td._evento_tandas(9)
    con_dng_y_jpg(ev, 9)
    with td._Falsos() as f:
        p = Pipeline(ev, [], DXO, "CINEMA", [], 4)

        def retouch(src, dest, log, should_stop=lambda: False, **k):
            Path(dest).mkdir(parents=True, exist_ok=True)
            for n, q in enumerate(sorted(Path(src).glob("*.jpg"))):
                if n == 4:
                    p.stop()                                  # el usuario pulsa Esc tres veces
                    raise RuntimeError("Cancelado.")
                td.write(Path(dest) / q.name, b"RETOCADA")
        f._set(re_, "retouch", retouch)
        p._run_steps()
    assert p.summary.get("failed_step") == core.STEP_RET, p.summary
    with td._Falsos() as g:
        p2 = td._correr(ev, 4)
    assert "failed_step" not in p2.summary and [c[0] for c in g.ret_calls] == [5], g.ret_calls
    assert finales(ev) == list(range(1, 10))


@prueba("Falta una foto de Bridge al llegar a Retouch4me: vuelve SOLO a Bridge por ella y sigue, sin pararse", solo_mac="Imagen por tandas mientras DxO trabaja")
def p21():
    ev = td._evento_tandas(6)
    dngs = con_dng_y_jpg(ev, 6)
    (core.event_of_dngs(dngs) / core.IMAGEN_SUBFOLDER / "DSC1004.jpg").unlink()             # se perdió un JPEG antes de Retouch4me
    with td._Falsos() as f:
        p = td._correr(ev, 4)
    assert "failed_step" not in p.summary, p.summary
    # Bridge va por esa sola foto (en su propia «Tanda N» dentro de «Original/DNGs»)
    assert [(x[0].rsplit("/" + core.TANDA_PREFIX, 1)[0], x[1]) for x in f.bridges] == [(core.OUTPUT_SUBFOLDER, 1)], \
        f.bridges
    assert finales(ev) == list(range(1, 7))


@prueba("Evento ya terminado y vuelto a lanzar: no rehace nada ni duplica nada")
def p22():
    ev = td._evento_tandas(4)
    con_dng_y_jpg(ev, 4)
    with td._Falsos() as f:
        td._correr(ev, core.STEP_DXO)
        antes = sorted((q.name, td.h(q)) for q in td.fin_dir(ev).glob("*.jpg"))
        f.ret_calls.clear()
        f.bridges.clear()
        p = td._correr(ev, core.STEP_DXO)
    assert "failed_step" not in p.summary and f.bridges == [] and f.ret_calls == [], (f.bridges, f.ret_calls)
    assert sorted((q.name, td.h(q)) for q in td.fin_dir(ev).glob("*.jpg")) == antes


@prueba("Batería: con cargador no avisa; sin cargador sabe el % y para cuánto da")
def p23():
    class R:
        def __init__(self, out):
            self.stdout = out
    orig = core.subprocess.run
    salidas = {
        "ac": "Now drawing from 'AC Power'\n -InternalBattery-0 (id=1)\t100%; charged; 0:00 remaining present: true\n",
        "bat": "Now drawing from 'Battery Power'\n -InternalBattery-0 (id=1)\t58%; discharging; 2:40 remaining present: true\n",
        "mesa": "Now drawing from 'AC Power'\n",
    }
    try:
        res = {}
        for k, out in salidas.items():
            core.subprocess.run = lambda *a, _o=out, **kw: R(_o)
            res[k] = core.power_state()
    finally:
        core.subprocess.run = orig
    if core.SYSTEM != "Darwin":
        return
    assert res["ac"] == (True, 100, None) and res["bat"] == (False, 58, 160) and res["mesa"][0] is True, res


@prueba("Tiempo que falta: manda el ritmo REAL del paso (no una estimación vieja)")
def p24():
    from PySide6.QtWidgets import QApplication
    from rawflow import live
    from rawflow.app import TimePanel
    QApplication.instance() or QApplication([])
    tp = TimePanel()
    tp.begin_run([10, 900, 40, 900, 900, 60, 60], 0)             # el modelo decía 15 min para DxO (paso 2)
    tp.step(core.STEP_DXO, "run")
    live.reset()
    live.set_eta(core.STEP_DXO, 120)                          # pero DxO va rápido: le faltan 2 min
    assert abs(tp.remaining_current() - 120) < 2, tp.remaining_current()
    live.reset()
    assert tp.remaining_current() > 600                       # sin dato del paso: el modelo


@prueba("El evento se para (error o Esc ×3): igualmente cierra DxO, Imagen, Bridge y Retouch4me (nada abierto)")
def p25():
    from rawflow import pipeline as pl
    from rawflow import retouch_engine as re_
    ev = td._evento_tandas(4)
    con_dng_y_jpg(ev, 4)
    cerradas = []
    with td._Falsos() as f:
        f._set(pl.Pipeline, "_close_apps", lambda self_: cerradas.append("todas"))

        def roto(src, dest, log, **k):
            raise RuntimeError("Retouch4me: 4 fotos sin retocar (licencia caducada)")
        f._set(re_, "retouch", roto)
        p = td._correr(ev, 4)
    assert p.summary.get("failed_step") == core.STEP_RET and cerradas == ["todas"], (p.summary, cerradas)


# --------------------------------------------------------------------------- «Instalar máquina virtual» (simulada)
class _Parches:
    """Cambia funciones el rato de la prueba y las deja como estaban (no se toca ninguna máquina de verdad)."""

    def __init__(self):
        self._orig = []

    def set(self, obj, name, val):
        self._orig.append((obj, name, getattr(obj, name)))
        setattr(obj, name, val)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        for obj, name, val in reversed(self._orig):
            setattr(obj, name, val)


def _instalar(desde_base, nuevos=(), dxo_en_base=True):
    """Corre «Instalar máquina virtual» con UTM y Windows simulados; devuelve lo que se hizo, en orden."""
    import json as js

    from rawflow import vm, vm_auto, vm_dialog
    from rawflow import vm_programas as vp
    hecho, logs = [], []
    with _Parches() as p:
        p.set(vp, "from_base", lambda name, log: (hecho.append("copia de la base"), "RawFlow Windows 2")[1]
              if desde_base else None)
        p.set(vp, "update_exe", lambda v, log: (hecho.append("RawFlow al día"), "ok")[1])
        p.set(vp, "install_missing", lambda v, log: (hecho.append("instalar lo nuevo"), list(nuevos))[1])
        p.set(vp, "detect", lambda v: js.dumps({"DxO PureRAW": "C:\\dxo.exe" if dxo_en_base or nuevos else "",
                                                 "Imagen AI": "C:\\i.exe", "Retouch4me Arams": "C:\\r.exe"}))
        p.set(vp, "installers_root", lambda: Path("/tmp"))
        p.set(vp, "provision", lambda v, log, arch="arm64": (hecho.append("limpiar + programas + barra"), {})[1])
        p.set(vp, "guided_setup", lambda v, log, only=None: (hecho.append(("guía", only)), {})[1])
        p.set(vp, "finish_setup", lambda v, log: (hecho.append("barra + reinicio + base"), {})[1])
        p.set(vm_auto, "install_windows", lambda *a, **k: (hecho.append("Windows"), "UUID-NUEVA")[1])
        p.set(vm, "inspect_iso", lambda iso: type("I", (), {"arch": "aarch64"})())
        p.set(vm_dialog.subprocess if hasattr(vm_dialog, "subprocess") else subprocess, "run",
              lambda *a, **k: None)
        w = vm_dialog.InstallWorker(Path("/tmp/win.iso"), "Alejandro")
        res = []
        w.log.connect(logs.append)
        w.done.connect(lambda u, e: res.append((u, e)))
        w.run()
    return hecho, res, logs


@prueba("Instalar máquina virtual (nueva): Windows → limpieza y programas → inicio de sesión guiado → barra, reinicio y base")
def p26():
    hecho, res, logs = _instalar(desde_base=False)
    assert hecho == ["Windows", "limpiar + programas + barra", ("guía", None), "barra + reinicio + base"], hecho
    assert res == [("UUID-NUEVA", "")], res


@prueba("Instalar máquina virtual (copia de la base, nada nuevo): segundos, sin pedir ningún inicio de sesión")
def p27():
    hecho, res, logs = _instalar(desde_base=True)
    assert hecho == ["copia de la base", "RawFlow al día", "instalar lo nuevo"], hecho
    assert res == [("RawFlow Windows 2", "")], res


@prueba("Instalar máquina virtual (copia de la base + DxO añadido después): lo instala y SOLO pide la sesión de DxO")
def p28():
    hecho, res, logs = _instalar(desde_base=True, nuevos=("DxO PureRAW",), dxo_en_base=False)
    assert hecho == ["copia de la base", "RawFlow al día", "instalar lo nuevo", ("guía", ("DxO PureRAW",)),
                     "barra + reinicio + base"], hecho


def _guia(progs, instalador_dxo=None, only=None, baja=True, apagada=False):
    """La guía de inicio de sesión con Windows simulado; devuelve los avisos que se mostraron, en orden."""
    import json as js

    from rawflow import vm_programas as vp
    avisos, abiertas = [], []
    estado = {"dxo": instalador_dxo, "progs": dict(progs)}
    with _Parches() as p:
        p.set(vp, "detect", lambda v: js.dumps(estado["progs"]))
        p.set(vp, "plan", lambda root, arch="arm64": {"dxo": estado["dxo"]})
        p.set(vp, "guide_show", lambda v, texto, exe="", proc="", minutos=45: (avisos.append(texto), str(len(avisos)))[1])
        p.set(vp, "guide_closed", lambda v, tag: not apagada)
        p.set(vp, "vm_running", lambda v: not apagada)
        p.set(vp, "guide_hide", lambda v, tag: None)
        p.set(vp, "open_page", lambda v, url: abiertas.append(url))
        p.set(vp, "wait_download", lambda v, words, minutos, log: "C:\\Users\\A\\Downloads\\DxO_PureRAW6_Setup.exe"
              if baja else None)

        def collect(v, log, root):
            estado["dxo"] = Path("/tmp/DxO_PureRAW6_Setup.exe")
        p.set(vp, "collect_downloads", collect)
        p.set(vp, "installer_kind", lambda path: "burn")

        def provision(v, log, root=None, tidy=True, skip=()):
            estado["progs"]["DxO PureRAW"] = "C:\\Program Files\\DxO\\PureRAW.exe"
            return {"DxO PureRAW": "ok"}
        p.set(vp, "provision", provision)
        p.set(vp, "ps", lambda v, s, t=0: (0, ""))
        p.set(vp.time, "sleep", lambda s: None)
        res = vp.guided_setup("VM", lambda m: None, root=Path("/tmp"), only=only)
    return avisos, abiertas, res


@prueba("Inicio de sesión guiado: una sola página (DxO) y luego cada programa de uno en uno, en orden")
def p29():
    from rawflow import vm_programas as vp
    avisos, abiertas, res = _guia({"Imagen AI": "C:\\i.exe", "Retouch4me Arams": "C:\\r.exe", "DxO PureRAW": ""})
    assert abiertas == [vp.DXO_LOGIN], abiertas                        # UNA página, nunca varias pestañas
    assert [a.split(" · ")[0] for a in avisos[:4]] == ["Paso 1 de 4", "Paso 2 de 4", "Paso 3 de 4", "Paso 4 de 4"], avisos
    assert "DxO:" in avisos[0] and "DxO PureRAW" in avisos[1] and "Retouch4me" in avisos[2] and "Imagen" in avisos[3]
    assert avisos[-1].startswith("Listo"), avisos
    assert res.get("DxO PureRAW") == "hecho" and res.get("Imagen AI") == "hecho", res


@prueba("Inicio de sesión guiado en una copia: solo lo recién instalado; si DxO ya está en «Instaladores», sin web")
def p30():
    avisos, abiertas, res = _guia({"Imagen AI": "C:\\i.exe", "Retouch4me Arams": "C:\\r.exe", "DxO PureRAW": "C:\\d.exe"},
                                  only=("Retouch4me Arams",))
    assert abiertas == [] and len(avisos) == 2 and avisos[0].startswith("Paso 1 de 1 · Retouch4me"), avisos
    avisos, abiertas, res = _guia({"Imagen AI": "C:\\i.exe", "DxO PureRAW": ""}, instalador_dxo=Path("/tmp/d.exe"),
                                  only=())
    assert abiertas == [] and avisos[0].startswith("Paso 1 de 1 · DxO PureRAW"), avisos   # instala y pide activar


@prueba("Descarga en Windows: solo cuenta cuando está ENTERA (sin .crdownload y con el tamaño quieto)")
def p31():
    from rawflow import vm_programas as vp
    salidas = iter(["NADA 1", "ARCHIVO C:\\D\\DxO_PureRAW6_Setup.exe|5000000|1",          # aún bajando
                    "ARCHIVO C:\\D\\DxO_PureRAW6_Setup.exe|900000000|0",
                    "ARCHIVO C:\\D\\DxO_PureRAW6_Setup.exe|900000000|0"])
    with _Parches() as p:
        p.set(vp, "ps", lambda v, s, t=0: (0, next(salidas)))
        p.set(vp, "vm_running", lambda v: True)
        p.set(vp.time, "sleep", lambda s: None)
        got = vp.wait_download("VM", ("pureraw", "dxo"), 1, lambda m: None)
    assert got == "C:\\D\\DxO_PureRAW6_Setup.exe", got


@prueba("Windows limpio: nunca quita lo necesario (Edge, Tienda, Fotos, códecs…) ni borra claves del registro")
def p32():
    import re

    from rawflow import vm_programas as vp
    imprescindibles = ("Microsoft.MicrosoftEdge.Stable", "Microsoft.WindowsStore", "Microsoft.DesktopAppInstaller",
                       "Microsoft.Windows.Photos", "Microsoft.ZuneMusic", "Microsoft.RawImageExtension",
                       "Microsoft.HEIFImageExtension", "Microsoft.HEVCVideoExtension", "Microsoft.WebpImageExtension",
                       "Microsoft.SecHealthUI", "Microsoft.WindowsNotepad", "Microsoft.WindowsCalculator",
                       "Microsoft.WindowsTerminal", "Microsoft.StartExperiencesApp")
    assert not set(imprescindibles) & set(vp.QUITAR), set(imprescindibles) & set(vp.QUITAR)
    for script in (vp._LIMPIEZA_PS, vp._ORDEN_PS):            # New-Item -Force BORRA una clave que ya existía
        malas = [ln for ln in script.splitlines()
                 if re.search(r"New-Item\s+-Path", ln) and "function Key" not in ln]
        assert not malas, malas


@prueba("Cerrar todo: los ayudantes huérfanos de Imagen/Retouch4me se cierran; con la app abierta, nada suyo", solo_mac="procesos del Mac (ps) de ImagenAI")
def p33():
    import subprocess as sp

    from rawflow import pipeline as pl
    imagen = "/Applications/ImagenAI.app/Contents/"
    base = [f"  501  1 {imagen}Resources/dist_main/vendor/imagent-mac/imagent -p x",                 # huérfano
            f"  502  1 {imagen}Frameworks/Electron Framework.framework/Helpers/chrome_crashpad_handler",  # huérfano
            f"  503  777 {imagen}Frameworks/Electron Framework.framework/Helpers/ImagenAI Helper",    # de RawFlow
            "  504  1 /Applications/PureRAW 6/DxO PureRAW 6.app/Contents/MacOS/PureRAWv6",            # otra app
            "  505  1 HBU78K46ZD.com.dxo-labs.PureRAWv6.standalone.xpcbridge"]
    for abierta, esperado in ((True, []), (False, [501, 502])):
        filas = base + ([f"  600  1 {imagen}MacOS/ImagenAI"] if abierta else [])
        muertos = []
        with _Parches() as p:
            p.set(sp, "run", lambda *a, **k: type("R", (), {"stdout": "\n".join(filas), "returncode": 0})())
            p.set(pl.os, "kill", lambda pid, sig: muertos.append(pid))
            pl.kill_orphan_helpers()
        assert muertos == esperado, (abierta, muertos)


@prueba("Al empezar o reintentar DESDE CUALQUIER PASO (también Retouch4me y CineSlide) se cierra todo lo demás")
def p34():
    from rawflow import imagen_ui
    from rawflow import pipeline as pl
    for desde in (0, 1, 2, 3, 4):
        cierres = []
        with _Parches() as p:
            p.set(pl, "quit_other_apps", lambda *a, **k: cierres.append(desde))
            for name in ("full_speed", "stage_manager", "restore_stage_manager"):
                p.set(pl, name, lambda *a, **k: None)
            p.set(imagen_ui, "restore_clipboard", lambda *a, **k: None)
            p.set(pl.Pipeline, "_run_steps", lambda self_: None)
            pipe = pl.Pipeline(Path("/tmp/ev"), [], DXO, "CINEMA", [], desde)
            pipe.run()
            if pipe._quitter is not None:
                pipe._quitter.join(5)
        assert cierres == [desde], (desde, cierres)


def _cerrar_todo(abiertas, vm_ocupada=False, vm_tarda=False):
    """quit_other_apps con macOS y UTM simulados; devuelve lo que pidió (cerrar apps, apagar máquinas)."""
    import subprocess as sp

    from rawflow import pipeline as pl
    from rawflow import vm_programas as vp
    hecho = {"cerrar": [], "apagar": [], "apagar_ya": [], "ocultar": []}
    vms = {"U1": "started"}
    vueltas = {"n": 0}

    def run(cmd, **k):
        txt = " ".join(cmd)
        out = ""
        if "get name of every process" in txt:
            out = ", ".join(abiertas)
        elif "to quit" in txt:
            hecho["cerrar"].append(txt.split('tell application "')[1].split('"')[0])
        elif "set visible" in txt:
            hecho["ocultar"].append(txt)
        elif cmd[:1] == ["pgrep"]:
            return type("R", (), {"returncode": 1, "stdout": ""})()
        elif cmd[:1] == [vp.UTMCTL] and cmd[1] == "stop":
            hecho["apagar_ya"].append(cmd[2])
            vms[cmd[2]] = "stopped"
        return type("R", (), {"returncode": 0, "stdout": out})()

    def popen(cmd, **k):
        if cmd[:2] == [vp.UTMCTL, "stop"]:
            hecho["apagar"].append(cmd[2])
            if not vm_tarda:
                vms[cmd[2]] = "stopped"

    def rows():
        vueltas["n"] += 1
        return [(u, st, "RawFlow Windows") for u, st in vms.items()]
    with _Parches() as p:
        p.set(sp, "run", run)
        p.set(sp, "Popen", popen)
        p.set(pl.time, "sleep", lambda s: None)
        p.set(pl, "VM_STOP_WAIT", 0.05)
        p.set(vp, "utm_rows", rows)
        p.set(vp, "BUSY", vm_ocupada)
        p.set(pl, "kill_orphan_helpers", lambda: hecho.setdefault("huerfanos", True))
        os.environ.pop("RAWFLOW_NO_CERRAR", None)
        pl.quit_other_apps(lambda s: None, wait=0.5)
    return hecho


@prueba("Cerrar todo: Windows (UTM) se apaga BIEN antes de cerrar UTM; si RawFlow instala una máquina, ni se toca", solo_mac="Windows en UTM")
def p35():
    h = _cerrar_todo(["Finder", "Claude", "UTM", "Safari", "QuickTime Player"])
    assert sorted(h["cerrar"]) == ["Claude", "QuickTime Player", "Safari", "UTM"], h       # todo menos el Finder
    assert h["apagar"] == ["U1"] and h["apagar_ya"] == [] and h.get("huerfanos"), h       # apagado normal, a tiempo
    h = _cerrar_todo(["Finder", "UTM"], vm_tarda=True)
    assert h["apagar"] == ["U1"] and h["apagar_ya"] == ["U1"] and h["cerrar"] == ["UTM"], h   # no se apagó: del todo
    h = _cerrar_todo(["Finder", "UTM", "Safari"], vm_ocupada=True)
    assert h["cerrar"] == ["Safari"] and h["apagar"] == [] and not h["ocultar"], h        # instalando: UTM sigue


@prueba("Modo de bajo consumo: se detecta (para avisar en la pantalla del proceso)")
def p36():
    import subprocess as sp
    for valor, esperado in (("1", True), ("0", False)):
        salida = f"System-wide power settings:\nCurrently in use:\n standby              1\n lowpowermode         {valor}\n"
        with _Parches() as p:
            p.set(sp, "run", lambda *a, **k: type("R", (), {"stdout": salida, "returncode": 0})())
            p.set(core, "SYSTEM", "Darwin")
            assert core.low_power_mode() is esperado, valor


@prueba("Windows se apaga a mitad de la guía (p. ej. empieza un evento): para sin error y lo dice; nada revienta")
def p37():
    import subprocess as sp

    from rawflow import vm_programas as vp
    avisos, abiertas, res = _guia({"Imagen AI": "C:\\i.exe", "Retouch4me Arams": "C:\\r.exe", "DxO PureRAW": "C:\\d.exe"},
                                  apagada=True)
    assert res.get("Windows") == vp.APAGADA, res                       # se para en el primer programa, sin excepción
    hecho = []
    with _Parches() as p:                                              # el final no toca una máquina apagada
        p.set(vp, "vm_running", lambda v: False)
        p.set(vp, "organize_desktop", lambda v, log: hecho.append("barra"))
        p.set(vp, "make_base", lambda v, log: hecho.append("base"))
        r = vp.finish_setup("VM", lambda m: None)
    assert hecho == [] and r["Base"].startswith("pendiente"), (hecho, r)

    def tarda(*a, **k):
        raise sp.TimeoutExpired("utmctl", 60)
    with _Parches() as p:                                              # una consulta que no contesta: no revienta
        p.set(vp, "_utm", tarda)
        assert vp.ps("VM", "'hola'") == (124, "TIMEOUT")


# ======================================================================= candado de Imagen (JUTIAPA, 22-nov-2026)
@prueba("JUTIAPA: Imagen «terminó» la tanda 1 pero sus ediciones no llegaron a los DNG → NADA pasa a Bridge ni a "
        "Retouch4me sin Imagen: esas fotos se piden otra vez y TODAS las finales llevan Imagen", solo_mac="Imagen por tandas mientras DxO trabaja")
def p38():
    from rawflow import imagen_ui as iu, retouch_engine as re_
    ev = td._evento_tandas(30)
    vistos_bridge, vistos_retouch, primera = [], [], []
    with td._Falsos() as f:
        f._set(core, "tanda_size", lambda n: 10)              # 3 tandas que suben mientras DxO sigue
        edit_ok, run_ok, ret_ok = iu.edit_only, iu.run, re_.retouch

        def edit_only(ev_, sub, log, *a, **k):
            d = Path(ev_) / sub
            if sub.endswith("Tanda 1") and not primera:       # lo que hizo 4.14: «hecho» sin ediciones
                primera.append(1)
                (d / ".rawflow_imagen_ok").write_text("ok", encoding="utf-8")
                return
            return edit_ok(ev_, sub, log, *a, **k)

        def run(ev_, sub, log, *a, **k):
            vistos_bridge.append(len(core.without_imagen((Path(ev_) / sub).glob("*.dng"))))
            return run_ok(ev_, sub, log, *a, **k)

        def retouch(src, dest, log, **k):
            vistos_retouch.append(len(core.without_imagen(Path(src).glob("*.jpg"))))
            return ret_ok(src, dest, log, **k)
        f._set(iu, "edit_only", edit_only)
        f._set(iu, "run", run)
        f._set(re_, "retouch", retouch)
        p = td._correr(ev, core.STEP_DXO)
    assert "failed_step" not in p.summary, p.summary
    assert primera and vistos_bridge and set(vistos_bridge) == {0}, vistos_bridge          # Bridge: nunca sin Imagen
    assert vistos_retouch and set(vistos_retouch) == {0}, vistos_retouch                  # Retouch4me: nunca sin Imagen
    fin = list(td.fin_dir(ev).glob("*.jpg"))
    assert finales(ev) == list(range(1, 31)) and not core.without_imagen(fin), core.without_imagen(fin)


@prueba("Imagen anota FAILURE al bajar las ediciones (DOWNLOAD_XMP_ERROR, como JUTIAPA): RawFlow lo lee al momento, "
        "las vuelve a pedir del MISMO proyecto y solo sigue con ellas en TODOS los DNG; si nunca llegan, se para")
def p39():
    from rawflow import imagen_ui as iu
    base = td.fresh("p39")
    logs = base / "logs"
    logs.mkdir(parents=True)
    log_f = logs / "renderer.2026-11-22.log"
    log_f.write_text("inicio\n", encoding="utf-8")
    d = base / "Boda Ñandú" / "Original" / "DNGs" / "Tanda 1"            # con acentos: la ruta se compara bien
    for i in range(3):
        td.write(d / f"DSC{i}-DxO_DeepPRIME XD3.dng", dng_xmp(False))

    def linea(status, ok, code):
        return ('[2026-11-22T20:05:40Z] info: edit_download_directory_xmp_finished {"0":{"projectId":"1","path":"'
                + str(d) + f'","status":"{status}","errorCode":' + (f'"{code}"' if code else "null")
                + f',"total":3,"totalSuccess":{ok},"totalFailed":0}}}}\n')

    class Pantalla:
        def __init__(self, exito_en):
            self.intentos, self.exito_en, self.textos = 0, exito_en, []

        def log(self, m):
            self.textos.append(m)

        def should_stop(self):
            return False

        def find(self, *a, **k):
            return []

        def tap(self, text, **k):
            if text != "Descargar ediciones":
                return
            self.intentos += 1
            with open(log_f, "a", encoding="utf-8") as h:
                if self.intentos == self.exito_en:
                    for q in d.glob("*.dng"):
                        q.write_bytes(dng_xmp(True))
                    h.write(linea("SUCCESS", 3, None))
                else:
                    h.write(linea("FAILURE", 0, "DOWNLOAD_XMP_ERROR"))
    with _Parches() as p:
        p.set(iu, "IMAGEN_LOGS", logs)
        for name in ("_open_download_dialog", "_open_projects", "_wait_uploads_idle", "_diag", "_prog"):
            p.set(iu, name, lambda *a, **k: None)
        p.set(iu, "DL_WAIT", 0)
        p.set(iu, "PROMPT_WAIT", 0)
        p.set(iu.live, "set", lambda *a, **k: None)
        s = Pantalla(exito_en=2)
        t0 = time.monotonic()
        iu._download_edits(s, d, "Tanda 1 Boda")
        assert s.intentos == 2 and not core.without_imagen(d.glob("*.dng")), s.intentos
        assert any("DOWNLOAD_XMP_ERROR" in m for m in s.textos), s.textos
        assert time.monotonic() - t0 < 15, time.monotonic() - t0     # el fallo se sabe al momento, no a los 5 min
        for q in d.glob("*.dng"):
            q.write_bytes(dng_xmp(False))
        s = Pantalla(exito_en=99)                             # nunca llegan: se para, no sigue sin Imagen
        try:
            iu._download_edits(s, d, "Tanda 1 Boda")
            raise AssertionError("siguió sin Imagen")
        except iu.UIError as e:
            assert "sin Imagen no se sigue" in str(e) and s.intentos == iu.DL_TRIES, (str(e), s.intentos)
        # edit_only: sin las ediciones en todos los DNG, NUNCA deja la marca «hecho»
        p.set(iu, "check_permissions", lambda: "")
        p.set(iu, "Screen", lambda *a, **k: None)
        p.set(iu, "dismiss_crash_dialogs", lambda: None)
        p.set(iu, "imagen_edit", lambda *a, **k: False)       # «terminó» pero no escribió nada
        try:
            iu.edit_only(base / "Boda Ñandú", "Original/DNGs/Tanda 1", lambda m: None)
            raise AssertionError("dio por hecha una tanda sin ediciones")
        except iu.UIError:
            pass
        assert not (d / ".rawflow_imagen_ok").exists()
        (d / ".rawflow_imagen_ok").write_text("ok")          # una marca vieja que miente: se vuelve a pedir
        pedidas = []
        p.set(iu, "imagen_edit", lambda *a, **k: pedidas.append(1) or [q.write_bytes(dng_xmp(True)) for q in d.glob("*.dng")] and False)
        iu.edit_only(base / "Boda Ñandú", "Original/DNGs/Tanda 1", lambda m: None)
        assert pedidas == [1] and (d / ".rawflow_imagen_ok").exists() and not core.without_imagen(d.glob("*.dng"))


@prueba("Bridge NUNCA exporta un DNG sin Imagen: aunque la marca diga «hecho», si al DNG le faltan las ediciones se "
        "niega (sin crear otro proyecto); y un JPEG que sale de Bridge sin Imagen se borra y el paso se repite")
def p40():
    from rawflow import imagen_ui as iu
    ev = td.fresh("p40")
    d = ev / core.OUTPUT_SUBFOLDER
    td.write(d / "A-DxO_DeepPRIME XD3.dng", dng_xmp(True))
    td.write(d / "B-DxO_DeepPRIME XD3.dng", dng_xmp(False))      # la de JUTIAPA: sin ediciones
    (d / ".rawflow_imagen_ok").write_text("ok")
    exports, ediciones = [], []
    with _Parches() as p:
        p.set(iu, "check_permissions", lambda: "")
        p.set(iu, "Screen", lambda *a, **k: object())
        p.set(iu, "dismiss_crash_dialogs", lambda: None)
        p.set(iu, "bridge_export", lambda s, dd, out, n: exports.append(n))
        p.set(iu, "imagen_edit", lambda *a, **k: ediciones.append(1))
        try:
            iu._run(ev, core.OUTPUT_SUBFOLDER, lambda m: None, lambda: False, "Bodas", ev / core.IMAGEN_SUBFOLDER, False, None)
            raise AssertionError("exportó sin Imagen")
        except iu.UIError as e:
            assert "sin Imagen" in str(e), e
        assert exports == [] and ediciones == [] and not (d / ".rawflow_imagen_ok").exists()
        (d / "B-DxO_DeepPRIME XD3.dng").write_bytes(dng_xmp(True))
        (d / ".rawflow_imagen_ok").write_text("ok")

        def export(s, dd, out, n):
            exports.append(n)
            out.mkdir(parents=True, exist_ok=True)
            (out / "A.jpg").write_bytes(jpeg_xmp("A.NEF", True))
            (out / "B.jpg").write_bytes(jpeg_xmp("B.NEF", False))   # Bridge la sacó sin los ajustes
        p.set(iu, "bridge_export", export)
        try:
            iu._run(ev, core.OUTPUT_SUBFOLDER, lambda m: None, lambda: False, "Bodas", ev / core.IMAGEN_SUBFOLDER, False, None)
            raise AssertionError("dejó un JPEG sin Imagen")
        except iu.UIError as e:
            assert "sin las ediciones de Imagen" in str(e), e
        assert exports == [2] and (ev / core.IMAGEN_SUBFOLDER / "A.jpg").exists() and not (ev / core.IMAGEN_SUBFOLDER / "B.jpg").exists()


@prueba("Retouch4me JAMÁS recibe una foto sin Imagen: un JPEG de «Imagen AI» sin sus ediciones hace volver al paso 3, "
        "esa foto se rehace con Imagen y solo entonces se retoca", solo_mac="Imagen por tandas mientras DxO trabaja")
def p41():
    from rawflow import retouch_engine as re_
    ev = td._evento_tandas(6)
    dngs = con_dng_y_jpg(ev, 6)
    (core.event_of_dngs(dngs) / core.IMAGEN_SUBFOLDER / "DSC1002.jpg").write_bytes(b"J" * 1000)         # exportada sin Imagen…
    (dngs / "DSC1002-DxO_DeepPRIME XD3.dng").write_bytes(b"DNG")     # …porque su DNG no tenía las ediciones
    vistos = []
    with td._Falsos() as f:
        ret_ok = re_.retouch

        def retouch(src, dest, log, **k):
            vistos.append(sorted(q.name for q in core.without_imagen(Path(src).glob("*.jpg"))))
            return ret_ok(src, dest, log, **k)
        f._set(re_, "retouch", retouch)
        p = td._correr(ev, 4)                                         # «Reintentar desde el paso 4»
    assert "failed_step" not in p.summary, p.summary
    assert vistos and all(v == [] for v in vistos), vistos
    assert [(e[0], e[1]) for e in f.ediciones] == [("Original/DNGs/Tanda 1", 1)], f.ediciones   # solo esa, por Imagen
    fin = list(td.fin_dir(ev).glob("*.jpg"))
    assert finales(ev) == list(range(1, 7)) and not core.without_imagen(fin)


@prueba("Evento YA TERMINADO con finales sin Imagen (como JUTIAPA, la 1 y la 2): «Reintentar desde el paso 3» rehace "
        "SOLO esas con Imagen, conservan su número, las demás no se tocan y el video se vuelve a hacer", solo_mac="Imagen por tandas mientras DxO trabaja")
def p42():
    from rawflow import pipeline as pl
    ev = td._evento_tandas(8)
    t0 = time.time() - 7200
    for i, q in enumerate(sorted((ev / core.RAW_SUBFOLDER).glob("*.ARW"))):
        os.utime(q, (t0 + i * 60, t0 + i * 60))                        # orden de toma: DSC1000 primero
    dngs, fin = ev / core.OUTPUT_SUBFOLDER, ev / core.FINAL_SUBFOLDER
    for i in range(8):
        con = i >= 2                                                    # DSC1000 y DSC1001: sin Imagen
        td.write(dngs / f"DSC{1000 + i}-DxO_DeepPRIME XD3.dng", DNG_IMAGEN if con else b"DNG")
        td.write(core.event_of_dngs(dngs) / core.IMAGEN_SUBFOLDER / f"DSC{1000 + i}.jpg", jpeg_xmp(f"DSC{1000 + i}.ARW", con))
        td.write(fin / f"{i + 1}.jpg", jpeg_xmp(f"DSC{1000 + i}.ARW", con, extra=b"RETOCADA"))
    antes = {n: (fin / f"{n}.jpg").read_bytes() for n in range(3, 9)}
    viejo = t0 + 3600                                                   # todo se hizo hace una hora
    for q in list(dngs.rglob("*")) + list((ev / core.IMAGEN_SUBFOLDER).glob("*")) + list(fin.glob("*")):
        if q.is_file():
            os.utime(q, (viejo, viejo))
    for k in ("horizontal", "vertical"):
        vid = td.write(ev / core.PRES_SUBFOLDER / f"Presentación {k}.mp4", b"MP4")
        os.utime(vid, (viejo + 60, viejo + 60))
    videos = []
    with td._Falsos() as f:
        def present(self_):
            out, final = self_.ev_dir / pl.PRES_DIR, self_.ev_dir / pl.FINAL_DIR
            if pl.presentation_current(out, final):
                return "done"
            videos.append(len(list(final.glob("*.jpg"))))
            for k in ("horizontal", "vertical"):
                (out / f"Presentación {k}.mp4").write_bytes(b"MP4 nuevo")
        f._set(pl.Pipeline, "_present", present)
        p = td._correr(ev, 3)
    assert "failed_step" not in p.summary, p.summary
    assert [(e[0], e[1]) for e in f.ediciones] == [("Original/DNGs/Tanda 1", 2)], f.ediciones
    assert [c[0] for c in f.ret_calls] == [2], f.ret_calls              # Retouch4me SOLO con esas 2
    assert finales(ev) == list(range(1, 9)), finales(ev)
    assert all((fin / f"{n}.jpg").read_bytes() == antes[n] for n in range(3, 9))   # las buenas, intactas
    assert not core.without_imagen(fin.glob("*.jpg"))
    assert videos == [8] and vid.read_bytes() == b"MP4 nuevo", videos


@prueba("Candado foto a foto: lee las ediciones de Imagen dentro del DNG (XMP del TIFF) y del JPEG (APP1), de qué "
        "foto es una final numerada, y el FAILURE/SUCCESS que Imagen anota en su registro (solo de esa carpeta)")
def p43():
    from rawflow import imagen_ui as iu
    d = td.fresh("p43")
    a, b = td.write(d / "a.dng", dng_xmp(True)), td.write(d / "b.dng", dng_xmp(False))
    c, e = td.write(d / "c.jpg", jpeg_xmp("EDN_4441.NEF", True)), td.write(d / "e.jpg", jpeg_xmp("EDN_4442.NEF", False))
    assert core.has_imagen_edits(a) and not core.has_imagen_edits(b)
    assert core.has_imagen_edits(c) and not core.has_imagen_edits(e)
    assert [q.name for q in core.without_imagen([a, b, c, e])] == ["b.dng", "e.jpg"]
    assert core.source_stem(c) == "edn_4441" and core.source_stem(e) == "edn_4442"
    lejos = td.write(d / "rara.dng", b"XX" + b"\0" * 3_000_000 + core.IMAGEN_MARK)   # estructura rara: todo el archivo
    assert core.has_imagen_edits(lejos)
    logs = d / "logs"
    logs.mkdir()
    f = logs / "renderer.2026-11-22.log"
    carpeta = d / "Boda Ñandú" / "Original" / "DNGs" / "Tanda 1"
    f.write_text("antes\n", encoding="utf-8")
    with _Parches() as p:
        p.set(iu, "IMAGEN_LOGS", logs)
        mark = iu._imagen_log_mark()
        assert iu.download_result(mark, carpeta) is None
        with open(f, "a", encoding="utf-8") as h:
            h.write('x edit_download_directory_xmp_finished {"0":{"path":"/otra/2 DNGs/Tanda 1","status":"SUCCESS",'
                    '"errorCode":null,"total":9,"totalSuccess":9}}\n')
            h.write('x edit_download_directory_xmp_finished {"0":{"path":"' + unicodedata.normalize("NFD", str(carpeta))
                    + '","status":"FAILURE","errorCode":"DOWNLOAD_XMP_ERROR","total":120,"totalSuccess":0}}\n')
        assert iu.download_result(mark, carpeta) == ("FAILURE", 0, 120, "DOWNLOAD_XMP_ERROR"), iu.download_result(mark, carpeta)


@prueba("Revisión final: si UNA sola foto final no viene de Imagen, el evento NO se da por entregado (vuelve al paso 3); "
        "una final que Retouch4me dejó sin metadatos pero que sale de JPEG con Imagen sí vale")
def p44():
    from rawflow import pipeline as pl
    ev = td._evento_tandas(3)
    dngs, fin = ev / core.OUTPUT_SUBFOLDER, ev / core.FINAL_SUBFOLDER
    for i in range(3):
        td.write(core.event_of_dngs(dngs) / core.IMAGEN_SUBFOLDER / f"DSC{1000 + i}.jpg", jpeg_xmp(f"DSC{1000 + i}.ARW", True))
        td.write(fin / f"{i + 1}.jpg", jpeg_xmp(f"DSC{1000 + i}.ARW", True))
    p = pl.Pipeline(ev, [], DXO, "CINEMA", [], 0)
    p._imagen_app = lambda: True                                        # Imagen por su app (Mac o Windows)
    p._audit_imagen()                                                   # todas bien: nada
    (fin / "3.jpg").write_bytes(b"sin metadatos")                       # Retouch4me no dejó el XMP: vale
    p._audit_imagen()
    (fin / "2.jpg").write_bytes(jpeg_xmp("DSC1001.ARW", False))
    viejo = time.time() - 3600
    os.utime(fin / "2.jpg", (viejo, viejo))                             # hecha ANTES que su JPEG con Imagen
    try:
        p._audit_imagen()
        raise AssertionError("dio por entregada una final sin Imagen")
    except pl.LaneFailed as e:
        assert e.step == core.STEP_IMG and "2.jpg" in str(e), str(e)


# ======================================================================= pasos desactivados con doble clic
def _correr_off(ev: Path, desde: int, off):
    from rawflow.pipeline import Pipeline
    p = Pipeline(ev, [], DXO, "CINEMA", [], desde, off=off)
    estados = []
    p.step.connect(lambda i, st: estados.append((i, st)))
    p._run_steps()
    return p, estados


@prueba("Doble clic · Imagen AI desactivado: nada sube a Imagen, Bridge exporta los DNG tal cual a «JPEG sin Imagen» "
        "(nunca a «Imagen AI»), Retouch4me trabaja con esas y el evento acaba")
def p45():
    from rawflow import imagen_ui as iu
    ev = td._evento_tandas(40)
    exportadas = []
    with td._Falsos() as f:
        f._set(core, "tanda_size", lambda n: 10)                     # aunque fuera por tandas: no sube nada

        def bridge_only(ev_, sub, log, should_stop=lambda: False, out_dir=None, progress=lambda x: None):
            d = Path(ev_) / sub
            for q in d.glob("*.dng"):
                td.write(Path(out_dir) / (core.dng_base(q).upper() + ".jpg"), b"J" * 1000)   # sin Imagen
            exportadas.append((sub, Path(out_dir).name))
            return Path(out_dir)
        f._set(iu, "bridge_only", bridge_only)
        if sys.platform == "win32":                                    # Windows: Bridge por imagen_win
            from rawflow import imagen_win as iw
            f._set(iw, "bridge_only", bridge_only)
        p, estados = _correr_off(ev, core.STEP_DXO, {3})
    assert "failed_step" not in p.summary, p.summary
    assert f.subidas == [] and f.ediciones == [] and f.bridges == [], (f.subidas, f.ediciones, f.bridges)
    assert exportadas == [(core.OUTPUT_SUBFOLDER, Path(core.JPEG_SIN_SUBFOLDER).name)], exportadas
    dngs = ev / core.OUTPUT_SUBFOLDER
    # (7-dic-2026) al acabar bien, los JPEG de paso se borran: en «Original» quedan solo los DNG
    assert not (ev / core.IMAGEN_SUBFOLDER).exists() and not (ev / core.JPEG_SIN_SUBFOLDER).exists()
    assert (3, "off") in estados and [c[0] for c in f.ret_calls] == [40], (estados, f.ret_calls)
    assert finales(ev) == list(range(1, 41))


@prueba("Doble clic · Retouch4me desactivado: las fotos finales son los JPEG de Imagen tal cual (numerados, con Imagen) "
        "y Retouch4me ni se abre")
def p46():
    ev = td._evento_tandas(5)
    dngs = con_dng_y_jpg(ev, 5)
    with td._Falsos() as f:
        p, estados = _correr_off(ev, 4, {4})
    assert "failed_step" not in p.summary, p.summary
    assert f.ret_calls == [] and (4, "off") in estados, (f.ret_calls, estados)
    fin = td.fin_dir(ev)
    assert finales(ev) == list(range(1, 6)) and all(q.read_bytes() == JPG_IMAGEN for q in fin.glob("*.jpg"))
    assert not core.without_imagen(fin.glob("*.jpg"))
    assert not (core.event_of_dngs(dngs) / core.IMAGEN_SUBFOLDER).exists()      # (7-dic-2026) JPEG de paso: borrados


@prueba("Doble clic · CineSlide desactivado: sin video (y sin tocar CineSlide); el resto del evento, igual")
def p47():
    from rawflow import pipeline as pl
    present_de_verdad = pl.Pipeline._present
    ev = td._evento_tandas(4)
    con_dng_y_jpg(ev, 4)
    with td._Falsos() as f:
        f._set(pl.Pipeline, "_present", present_de_verdad)
        # (26-nov-2026: desactivaba el paso «5», que desde que llegó Luminar es Luminar; CineSlide es STEP_PRES)
        p, estados = _correr_off(ev, 4, {core.STEP_PRES})
    assert "failed_step" not in p.summary, p.summary
    assert (core.STEP_PRES, "off") in estados and not (ev / pl.PRES_DIR).exists(), estados
    assert finales(ev) == list(range(1, 5)) and [c[0] for c in f.ret_calls] == [4]


@prueba("Doble clic en la pantalla: la pastilla avisa (Desactivado, «–»), se recuerda para el próximo evento (por "
        "nombre); Mover no se puede desactivar; DxO y la Selección IA sí")
def p48():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from rawflow import app as ra
    pill = ra.StepPill(3, "Imagen AI", "Imagen AI")
    pill.setProperty("n", 3)
    pill.resize(160, 50)
    pulsados = []
    pill.double_clicked.connect(pulsados.append)
    QTest.mouseDClick(pill, Qt.MouseButton.LeftButton, pos=QPoint(40, 20))
    assert pulsados == [2], pulsados
    pill.set_off(True)
    assert pill.sub.full() == "Desactivado" and pill.num.text() == "–"
    pill.set_off(False)
    assert pill.sub.full() == "Imagen AI" and pill.num.text() == "3"

    class Ajustes(dict):
        def setValue(self, k, v):
            self[k] = v

    class Pastilla:
        def __init__(self):
            self.off = False

        def set_off(self, v):
            self.off = v

    class Texto:
        t = ""

        def setText(self, t):
            self.t = t
    w = type("W", (), {})()
    w.pipe, w.steps_off, w.settings, w.status = None, set(), Ajustes(), Texto()
    w.pills = [Pastilla() for _ in range(6)]
    w._log = lambda m: None
    w._update_summary = lambda: None
    w.STEP_OFF_TXT = ra.MainWindow.STEP_OFF_TXT
    ra.MainWindow._toggle_step(w, 3)                                    # Imagen AI
    ra.MainWindow._toggle_step(w, 4)                                    # Retouch4me
    assert w.steps_off == {3, 4} and w.settings["pasos_apagados"] == "Imagen AI,Retouch4me" and w.pills[4].off
    ra.MainWindow._toggle_step(w, 3)                                    # otro doble clic: activado otra vez
    assert w.steps_off == {4} and w.settings["pasos_apagados"] == "Retouch4me" and not w.pills[3].off
    ra.MainWindow._toggle_step(w, 0)                                    # Mover: siempre se hace
    assert w.steps_off == {4} and "siempre se hace" in w.status.t, w.status.t
    # (7-dic-2026) DxO sí se apaga: sin DNG, los pasos de después se ven apagados (y vuelven al encenderlo)
    D, S = core.STEP_DXO, core.STEP_SEL                                 # (7-dic-2026: DxO antes de la Selección)
    ra.MainWindow._toggle_step(w, D)
    assert w.steps_off == {D, 4} and "DxO desactivado" in w.status.t and all(w.pills[k].off for k in (D, 3, 4, 5))
    assert not w.pills[S].off                                           # la Selección IA sí se puede hacer sin DxO
    ra.MainWindow._toggle_step(w, D)
    assert w.steps_off == {4} and not w.pills[3].off and w.pills[4].off
    ra.MainWindow._toggle_step(w, S)                                    # Selección IA: se desactiva con doble clic
    assert w.steps_off == {S, 4} and w.settings["pasos_apagados"] == "Selección IA,Retouch4me"


# ======================================================================= arrastrar carpetas y fotos
@prueba("Arrastrar una carpeta de fotos (con subcarpetas, de cualquier sitio): se encuentran todos sus RAW; los de "
        "eventos ya hechos que haya dentro NUNCA se tocan (arrastrar el Escritorio no se lleva otros eventos)")
def p49():
    base = td.fresh("p49")
    td.write(base / "Boda" / "A.NEF", b"x" * 100)
    td.write(base / "Boda" / "Cámara 2" / "B.CR3", b"x" * 100)
    td.write(base / "Boda" / "nota.txt", b"no")
    td.write(base / "Boda" / "._A.NEF", b"basura de macOS")
    td.write(base / "Boda" / "20 nov 2026" / "Original" / "C.NEF", b"x" * 100)     # evento ya hecho
    td.write(base / "Boda" / "20 nov 2026" / "2 DNGs" / "C-DxO_DeepPRIME XD3.dng", b"x" * 100)
    d = core.folder_drive(base / "Boda")
    assert d.key == str(base / "Boda") and d.fstype == "carpeta" and not d.removable
    fotos = core.scan_paths([d.key], d.key)
    assert sorted(Path(f.path).name for f in fotos) == ["A.NEF", "B.CR3"], [f.path for f in fotos]
    assert all(f.drive == d.key for f in fotos)
    sueltas = core.scan_paths([str(base / "Boda" / "A.NEF"), str(base / "Boda" / "nota.txt")], "arrastradas-1")
    assert [Path(f.path).name for f in sueltas] == ["A.NEF"] and sueltas[0].drive == "arrastradas-1"


@prueba("Arrastrar desde OTRO disco: las fotos se COPIAN (las originales se quedan donde estaban); del mismo disco se "
        "mueven (instantáneo); y una carpeta arrastrada jamás se expulsa")
def p50():
    from rawflow.pipeline import Pipeline
    base = td.fresh("p50")
    a = [td.write(base / "disco externo" / f"E{i}.NEF", bytes([i]) * 500) for i in range(3)]
    b = [td.write(base / "mismo disco" / f"M{i}.NEF", bytes([i + 9]) * 500) for i in range(2)]
    files = core.scan_paths([str(base / "disco externo")], "ext") + core.scan_paths([str(base / "mismo disco")], "mis")
    ev = base / "Evento"
    pl = Pipeline(ev, files, DXO, "CINEMA", [], 0, copy_roots={"ext"})
    pl._run_steps = None
    estado = pl._move()
    raw = ev / core.RAW_SUBFOLDER
    assert sorted(q.name for q in raw.glob("*.NEF")) == ["E0.NEF", "E1.NEF", "E2.NEF", "M0.NEF", "M1.NEF"], estado
    assert all(q.exists() for q in a) and not any(q.exists() for q in b)      # copiadas / movidas
    assert pl.eject == [] and pl.summary.get("moved") == 5, pl.summary


@prueba("Arrastrar un evento de RawFlow (o su «Original»): se ofrece seguir desde el paso que le falta; si está "
        "terminado, «Revisar» lo comprueba entero desde el paso 3 (Imagen foto a foto, finales y video)")
def p51():
    from rawflow import pipeline as pl
    ev = td._evento_tandas(3)
    assert pl.event_root(ev) == ev and pl.event_root(ev / core.RAW_SUBFOLDER) == ev
    assert pl.event_root(ev.parent / "otra cosa") is None
    # (7-dic-2026) DxO va antes de la Selección IA: primero los DNG de todas, luego separar
    assert pl.resume_step(ev) == (core.STEP_DXO, "DNG")
    assert pl.resume_step(ev, off={core.STEP_SEL}) == (core.STEP_DXO, "DNG")
    dngs = ev / core.OUTPUT_SUBFOLDER
    for i in range(3):
        td.write(dngs / f"DSC{1000 + i}-DxO_DeepPRIME XD3.dng", td._mini_dng())      # DNG completo de verdad
    assert pl.resume_step(ev) == (core.STEP_SEL, "separar las fotos buenas y malas")
    assert pl.resume_step(ev, off={core.STEP_SEL}) == (3, "JPEG")
    from rawflow import seleccion
    seleccion.move_rest_to_good(ev / core.RAW_SUBFOLDER)                 # ya separadas: todas buenas
    assert pl.resume_step(ev) == (3, "JPEG")
    for i in range(3):
        td.write(core.event_of_dngs(dngs) / core.IMAGEN_SUBFOLDER / f"DSC{1000 + i}.jpg", JPG_IMAGEN)
    assert pl.resume_step(ev) == (4, "fotos finales")
    for i in range(3):
        td.write(ev / core.FINAL_SUBFOLDER / f"{i + 1}.jpg", JPG_IMAGEN)
    assert pl.resume_step(ev) == (core.STEP_PRES, "la presentación")
    assert pl.resume_step(ev, off={core.STEP_PRES}) == (3, "")                    # CineSlide desactivado: ya está
    td.write(ev / pl.PRES_DIR / "Presentación.mp4", b"MP4")          # un solo video (de antes): faltan los dos
    assert pl.resume_step(ev) == (core.STEP_PRES, "la presentación")
    for k in ("horizontal", "vertical"):
        td.write(ev / pl.PRES_DIR / f"Presentación {k}.mp4", b"MP4")
    assert pl.resume_step(ev) == (3, "")                             # terminado: revisar desde Imagen
    assert core.delete_originals(ev)[0] == 3                         # (7-dic-2026) sin los RAW, igual de terminado
    assert pl.resume_step(ev) == (3, "")
    assert pl.resume_step(td.fresh("p51_vacio")) is None


@prueba("Soltar en RawFlow (sin excepción): cada carpeta es una tarjeta, las fotos sueltas van juntas en otra, un evento "
        "se ofrece para seguir; y mientras trabaja no se añade nada")
def p52():
    from rawflow import app as ra
    base = td.fresh("p52")
    carpeta = base / "Fotos de Juan"
    td.write(carpeta / "A.NEF", b"x")
    f1, f2 = td.write(base / "X1.ARW", b"x"), td.write(base / "X2.ARW", b"x")
    ev = td._evento_tandas(2)
    tarjetas, ofrecidos = [], []

    class Texto:
        t = ""

        def setText(self, t):
            self.t = t
    w = type("W", (), {})()
    w.pipe, w.cards, w.dropped, w._drop_n, w.steps_off = None, {}, {}, 0, set()
    w.drive_count, w.status = Texto(), Texto()

    def add_drive(d):
        tarjetas.append(d)
        w.cards[d.key] = d
    w._add_drive = add_drive
    w._offer_event = ofrecidos.append
    w._log = lambda m: None
    w._update_summary = lambda: None
    ra.MainWindow._add_dropped(w, [carpeta, f1, f2, ev])
    assert [(d.fstype, d.label) for d in tarjetas] == [("carpeta", "Fotos de Juan"), ("sueltas", "2 fotos sueltas")]
    assert w.dropped[str(carpeta)] == [str(carpeta)] and sorted(w.dropped[tarjetas[1].key]) == sorted([str(f1), str(f2)])
    assert ofrecidos == [ev] and w.drive_count.t == "2 detectadas"
    ra.MainWindow._add_dropped(w, [carpeta])                              # la misma otra vez: no se repite
    assert len(tarjetas) == 2

    class Corriendo:
        def isRunning(self):
            return True
    w.pipe = Corriendo()
    ra.MainWindow._add_dropped(w, [base / "X1.ARW"])
    assert len(tarjetas) == 2 and "espera a que termine" in w.status.t


@prueba("Una foto final borrada a mano en un evento ya numerado: el reintento rehace SOLO esa (con su mismo número), "
        "no las 597")
def p53():
    ev = td._evento_tandas(6)
    t0 = time.time() - 7200
    for i, q in enumerate(sorted((ev / core.RAW_SUBFOLDER).glob("*.ARW"))):
        os.utime(q, (t0 + i * 60, t0 + i * 60))
    dngs, fin = ev / core.OUTPUT_SUBFOLDER, ev / core.FINAL_SUBFOLDER
    for i in range(6):
        td.write(dngs / f"DSC{1000 + i}-DxO_DeepPRIME XD3.dng", DNG_IMAGEN)
        td.write(core.event_of_dngs(dngs) / core.IMAGEN_SUBFOLDER / f"DSC{1000 + i}.jpg", jpeg_xmp(f"DSC{1000 + i}.ARW", True))
        td.write(fin / f"{i + 1}.jpg", jpeg_xmp(f"DSC{1000 + i}.ARW", True, extra=b"RETOCADA"))
    (fin / "4.jpg").unlink()
    with td._Falsos() as f:
        p = td._correr(ev, 4)
    assert "failed_step" not in p.summary, p.summary
    assert [c[0] for c in f.ret_calls] == [1], f.ret_calls
    assert finales(ev) == list(range(1, 7)) and core.source_stem(fin / "3.jpg") == "dsc1002"


@prueba("Carpetas del evento (4.59, pedido 4-dic-2026): SOLO Original · Fotos finales · Presentación de fotos; "
        "DNG, Imagen AI y Retouch4me dentro de «Original»; un evento de antes (4.14, 4.22, 4.23-4.37, 4.38-4.58) se "
        "reordena solo (solo cambia carpetas de sitio: ni copia ni borra)")
def p54():
    from rawflow import pipeline as pl
    ev = td._evento_tandas(3)
    sale = lambda q: q.relative_to(ev).as_posix()                       # noqa: E731
    with td._Falsos() as f:
        f._set(core, "SYSTEM", "Windows")
        assert [sale(x) for x in pl.folders(ev)] == ["Original", "Original/DNGs", "Original/Imagen AI",
                                                     "Original/Retouch4me"]
        assert sale(pl.folders(ev, True, {core.STEP_LUM})[3]) == "Fotos finales"     # sin Luminar: directo a las finales
    assert pl.PRES_DIR == "Presentación de fotos" and pl.LUM_DIR == "Fotos finales" and sale(pl.folders(ev, False)[2]) == "Original/JPEG sin Imagen"
    assert core.event_of_dngs(ev / core.OUTPUT_SUBFOLDER) == ev and core.event_of_dngs(ev / core.OUTPUT_SUBFOLDER / "Tanda 2") == ev
    dngs = ev / "2 DNGs"                                    # evento hecho con 4.14: «2 DNGs/Imagen AI»
    viejas = {}
    for i in range(3):
        viejas[f"d{i}"] = td.write(dngs / f"DSC{1000 + i}-DxO_DeepPRIME XD3.dng", td._mini_dng())
        viejas[f"j{i}"] = td.write(dngs / "Imagen AI" / f"DSC{1000 + i}.jpg", JPG_IMAGEN)
    viejas["v"] = td.write(ev / "6 Presentación de fotos" / "Presentación.mp4", b"MP4")
    inodos = {k: os.stat(q).st_ino for k, q in viejas.items()}
    core.migrate_event_layout(ev)
    nombres = sorted(x.name for x in ev.iterdir() if not x.name.startswith("."))
    assert nombres == ["Original", "Presentación de fotos"], nombres
    nuevos = {f"j{i}": ev / "Original" / "Imagen AI" / f"DSC{1000 + i}.jpg" for i in range(3)}
    nuevos.update({f"d{i}": ev / "Original" / "DNGs" / f"DSC{1000 + i}-DxO_DeepPRIME XD3.dng" for i in range(3)})
    nuevos["v"] = ev / "Presentación de fotos" / "Presentación.mp4"
    assert all(os.stat(nuevos[k]).st_ino == inodos[k] for k in nuevos)  # los mismos archivos: nada copiado ni borrado
    assert core.migrate_event_layout(ev) == []                          # otra vez: nada que hacer
    td.write(dngs / "Imagen AI" / "DSC9999.jpg", JPG_IMAGEN)            # restos en el sitio viejo: se juntan
    assert core.migrate_event_layout(ev) and (ev / "Original" / "Imagen AI" / "DSC9999.jpg").exists()
    assert not dngs.exists() and len(list((ev / "Original" / "Imagen AI").glob("*.jpg"))) == 4
    # evento hecho con 4.23-4.37: 3 Imagen AI · 4 Fotos finales · 5 Fotos finales Luminar · 6 Presentación de fotos
    ev2 = td._evento_tandas(2)
    old = {"3 Imagen AI/a.jpg": "Original/Imagen AI/a.jpg", "4 Fotos finales/1.jpg": "Original/Retouch4me/1.jpg",
           "5 Fotos finales Luminar/1.jpg": "Fotos finales/1.jpg",
           "6 Presentación de fotos/Presentación.mp4": "Presentación de fotos/Presentación.mp4"}
    ino = {k: os.stat(td.write(ev2 / k, b"X" + k.encode())).st_ino for k in old}
    core.migrate_event_layout(ev2)
    assert all(os.stat(ev2 / v).st_ino == ino[k] for k, v in old.items())
    assert sorted(x.name for x in ev2.iterdir() if not x.name.startswith(".")) == [
        "Fotos finales", "Original", "Presentación de fotos"]
    ev3 = td._evento_tandas(2)                                          # evento hecho con 4.22: «5 Presentación»
    v = td.write(ev3 / "5 Presentación de fotos" / "Presentación.mp4", b"MP4")
    ino = os.stat(v).st_ino
    core.migrate_event_layout(ev3)
    assert os.stat(ev3 / "Presentación de fotos" / "Presentación.mp4").st_ino == ino and not (ev3 / "5 Presentación de fotos").exists()
    ev4 = td._evento_tandas(2)                                          # 4.38-4.58: 2 DNGs · 3 Fotos finales · 4 Presentación
    old = {"2 DNGs/A-DxO_DeepPRIME XD3.dng": "Original/DNGs/A-DxO_DeepPRIME XD3.dng",
           "2 DNGs/.rawflow_imagen_ok": "Original/DNGs/.rawflow_imagen_ok",
           "3 Fotos finales/1.jpg": "Fotos finales/1.jpg",
           "4 Presentación de fotos/Presentación horizontal.mp4": "Presentación de fotos/Presentación horizontal.mp4"}
    ino = {k: os.stat(td.write(ev4 / k, b"X" + k.encode())).st_ino for k in old}
    core.migrate_event_layout(ev4)
    assert all(os.stat(ev4 / v).st_ino == ino[k] for k, v in old.items())
    assert sorted(x.name for x in ev4.iterdir() if not x.name.startswith(".")) == [
        "Fotos finales", "Original", "Presentación de fotos"]


@prueba("Comprobado: al acabar cada paso se revisa SU carpeta (fotos, DNG completos, con Imagen una a una, retocadas) "
        "y la revisión final; se ve en la pantalla de proceso y en las pastillas")
def p55():
    from rawflow import live
    from rawflow.pipeline import Pipeline
    ev = td._evento_tandas(6)
    con_dng_y_jpg(ev, 6)
    vistos = []
    with td._Falsos() as f:
        f._set(core, "processed_stems", lambda d: {core.dng_base(q) for q in Path(d).glob("*.dng")})
        live.clear_checks()
        p = Pipeline(ev, [], DXO, "CINEMA", [], 3)
        p.check.connect(lambda i, st, txt, corto: vistos.append((i, st, corto)))
        p._run_steps()
    assert "failed_step" not in p.summary, p.summary
    por = {i: (st, c) for i, st, c in vistos}
    assert por[0] == ("ok", "6 fotos") and por[core.STEP_SEL] == ("ok", "6 buenas · 0 malas") and por[core.STEP_DXO] == ("ok", "6 DNG"), por
    assert por[3] == ("ok", "6 con Imagen") and por[4] == ("ok", "6 retocadas"), por
    assert por[core.STEP_FINAL] == ("ok", "6 con Imagen"), por        # revisión final
    assert set(live.checks()) >= {0, 1, 2, 3, 4, core.STEP_FINAL}
    ev2 = td._evento_tandas(4)                                        # una foto SIN Imagen: se ve como aviso
    d2 = con_dng_y_jpg(ev2, 4)
    (core.event_of_dngs(d2) / core.IMAGEN_SUBFOLDER / "DSC1001.jpg").write_bytes(b"J" * 1000)
    q = Pipeline(ev2, [], DXO, "CINEMA", [], 0)
    q._imagen_app = lambda: True                                      # Imagen por su app (Mac o Windows)
    vistos.clear()
    q.check.connect(lambda i, st, txt, corto: vistos.append((i, st, corto)))
    q._verify_step(3, "done")
    assert vistos == [(3, "warn", "3 de 4 con Imagen")], vistos


@prueba("Salir de RawFlow mientras analiza una carpeta (o con el vigilante de memorias trabajando): todo se para y "
        "ningún hilo queda vivo → nunca «se cerró inesperadamente»")
def p56():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from rawflow import app as ra
    base = td.fresh("p56")
    for i in range(400):                                          # carpeta con subcarpetas: el análisis tarda un poco
        td.write(base / "Fotos" / f"sub{i % 20}" / f"F{i}.NEF", b"x" * 10)
    w = ra.MainWindow()
    w.btn_auto.blockSignals(True)                                 # sin cuenta atrás y sin guardar ajustes
    w.btn_auto.setChecked(False)
    w.btn_auto.blockSignals(False)
    w._log = lambda m: None
    w._add_dropped([base / "Fotos"])
    app.processEvents()
    assert w.watcher.isRunning() and w.scanners, "debía estar trabajando"
    t0 = time.monotonic()
    w.shutdown()                                                  # lo mismo que al cerrar la ventana o ⌘Q
    assert not w.threads_alive(), "quedó un hilo vivo"
    assert time.monotonic() - t0 < 10, time.monotonic() - t0
    w.close()
    w.deleteLater()
    app.processEvents()


@prueba("Actualización automática: bajada la versión nueva, se instala SOLA cuando RawFlow está libre (aviso de 30 s); "
        "con una memoria puesta o un evento en marcha espera, y si pones una memoria durante el aviso se cancela")
def p66():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from rawflow import app as ra, update
    from unittest import mock
    _Tarjeta = lambda: mock.MagicMock(selected=False)            # una memoria puesta (no seleccionada)
    inst = td.TMP / "RawFlow-9.9-Windows-Instalador.exe"
    inst.write_bytes(b"MZ")
    w = ra.MainWindow()
    w.btn_auto.blockSignals(True)
    w.btn_auto.setChecked(False)
    w.btn_auto.blockSignals(False)
    w._log = lambda m: None
    instalados, cerrar = [], []
    orig = update.install
    update.install = lambda p: instalados.append(Path(p).name)
    w.close = lambda: cerrar.append(1) or True
    try:
        w.update_info = {"version": "9.9", "size": 2}
        w.cards = {"memoria": _Tarjeta()}                           # una memoria puesta: no se toca nada
        w._auto_ready("9.9", str(inst), "")
        w._auto_tick()
        assert not getattr(w, "_upd_count", 0) and not instalados
        w.cards = {}                                              # libre: empieza el aviso
        w._auto_tick()
        assert w._upd_count == w.AUTO_WAIT and "sola en 30 s" in w.btn_update.text(), w.btn_update.text()
        for _ in range(5):
            w._auto_count()
        w.cards = {"memoria": _Tarjeta()}                           # pones una memoria durante el aviso: se cancela
        w._auto_count()
        assert w._upd_count == 0 and not instalados and w.btn_update.text() == "Actualizar a 9.9"
        w.cards = {}
        w._auto_tick()
        for _ in range(w.AUTO_WAIT):
            w._auto_count()
        assert instalados == [inst.name], instalados              # se instaló sola, una vez
        assert "Instalando" in w.status.text()
        instalados.clear()
        w._upd_count = 0
        w._update_now()                                           # el botón: ya está bajada → se instala sin bajarla otra vez
        assert instalados == [inst.name], instalados
    finally:
        update.install = orig
        for t in ("_upd_cd", "_upd_idle"):
            if getattr(w, t, None) is not None:
                getattr(w, t).stop()
        w.shutdown()
        w.deleteLater()
        app.processEvents()


@prueba("Memoria con DOS eventos (boda y XV): sin pulsar «2 eventos» es uno (el botón lo sugiere); pulsado, cada uno va "
        "a su carpeta («Nombre - Evento 1» y «- Evento 2»), uno detrás de otro, y la memoria se expulsa al terminar el último")
def p67():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from rawflow import app as ra
    base = td.fresh("p67")
    card = base / "MEMORIA"
    t0 = time.time() - 5 * 86400
    files = []
    for i in range(30):                                             # sábado: boda
        files.append(td.raw(card, f"DSC{1000 + i}.ARW", i))
        os.utime(files[-1].path, (t0 + i * 60, t0 + i * 60))
    for i in range(25):                                             # domingo: XV
        files.append(td.raw(card, f"DSC{2000 + i}.ARW", 100 + i))
        t = t0 + 86400 + i * 60
        os.utime(files[-1].path, (t, t))
    files = core.scan_paths([str(card)], "MEMORIA")
    w = ra.MainWindow()
    w.btn_auto.blockSignals(True)
    w.btn_auto.setChecked(False)
    w.btn_auto.blockSignals(False)
    w._log = lambda m: None
    w.base_dir = str(base / "Escritorio")
    w.name_edit.setText("Fin de semana")
    corridas = []
    w._run = lambda ev, fs, eject, start, copy_roots=(): corridas.append((Path(ev).name, len(fs), list(eject)))
    w._missing_apps = lambda: []
    from unittest import mock
    w.cards = {"MEMORIA": mock.MagicMock(selected=True)}
    w.results = {"MEMORIA": files}
    w.dropped = {}
    orig = (core.list_drives, core.reveal_in_file_manager)
    core.list_drives = lambda *a, **k: []                          # nada de memorias ni Explorador de verdad
    core.reveal_in_file_manager = lambda *a, **k: None
    try:
        assert [len(g) for g in w._event_groups(files)] == [55], "sin pulsar «2 eventos»: un solo evento"
        assert w.btn_events.text() == "¿2 eventos?", w.btn_events.text()      # pero lo sugiere (1 día de hueco)
        w.btn_events.setChecked(True)                                         # lo pulsas
        assert [len(g) for g in w._event_groups(files)] == [30, 25]
        w._start()
        assert corridas == [("Fin de semana - Evento 1", 30, [])], corridas      # el primero, sin expulsar
        assert not w._next_event("Cancelado.", 0) and len(corridas) == 1       # si el primero falla, no sigue
        assert w._next_event("", 0)                                           # (lo que hace _after_finish al acabar)
        deadline = time.monotonic() + 5
        while len(corridas) < 2 and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.05)
        assert corridas[1] == ("Fin de semana - Evento 2", 25, ["MEMORIA"]), corridas   # el último expulsa
        assert not w._event_queue
    finally:
        core.list_drives, core.reveal_in_file_manager = orig
        w.cards = {}
        w.shutdown()
        w.deleteLater()
        app.processEvents()


@prueba("Paso 6 · Luminar: «CINEMA AJUSTE» a las fotos finales → «3 Fotos finales» y CineSlide hace la "
        "presentación CON ESAS; desactivado (doble clic), las de Retouch4me; si Luminar falla del todo, el evento SE PARA (ningún paso se salta) y no "
        "igual con aviso y se entregan las de Retouch4me")
def p68():
    from rawflow import luminar_win as L, pipeline as pl
    llamadas, usadas = [], []

    def run_ok(ev, src, out, log, should_stop=lambda: False, progress=lambda f: None, prepared=None):
        llamadas.append(Path(src).name)
        out.mkdir(parents=True, exist_ok=True)
        for q in sorted(Path(src).glob("*.jpg")):
            td.write(out / q.name, b"LUMINAR" + q.read_bytes())
        return len(list(out.glob("*.jpg")))

    def run_mal(*a, **k):
        raise RuntimeError("Luminar no abrió (prueba)")

    def present(self_):
        usadas.append(pl.deliver_dir(self_.ev_dir, self_.off).name)
        return "done"
    for caso, run, off in (("bien", run_ok, set()), ("apagado", run_ok, {core.STEP_LUM}), ("falla", run_mal, set())):
        ev = td._evento_tandas(4)
        con_dng_y_jpg(ev, 4)
        fin = ev / core.FINAL_SUBFOLDER
        for i in range(4):
            td.write(fin / f"{i + 1}.jpg", JPG_IMAGEN)
        llamadas.clear()
        usadas.clear()
        with td._Falsos() as f:
            f._set(L, "available", lambda: (True, ""))
            f._set(L, "run", run)
            # (4.62) el Mac también usa Luminar si lo tiene: aquí, «un equipo con Luminar» en los dos sistemas
            f._set(pl, "luminar_mod", lambda: L)
            f._set(pl, "luminar_on", lambda off=(): core.STEP_LUM not in set(off))
            f._set(pl.Pipeline, "_present", present)
            f._set(pl.Pipeline, "_reset_app", lambda self_, i: None)
            f._set(time, "sleep", lambda s: None)
            p = pl.Pipeline(ev, [], DXO, "CINEMA", [], core.STEP_LUM, off=off)
            p._run_steps()
        lum = ev / core.LUMINAR_SUBFOLDER
        if caso == "falla":                      # 26-nov-2026, regla: ningún paso se salta → se para en Luminar
            assert p.summary.get("failed_step") == core.STEP_LUM and not usadas, (p.summary, usadas)
            continue
        assert "failed_step" not in p.summary, (caso, p.summary)
        if caso == "bien":
            assert llamadas == ["Retouch4me"] and len(list(lum.glob("*.jpg"))) == 4, llamadas
            assert usadas == [core.LUMINAR_SUBFOLDER], usadas                       # la presentación, con Luminar
        elif caso == "apagado":
            assert not llamadas and not lum.exists() and usadas == [Path(core.FINAL_SUBFOLDER).name], (llamadas, usadas)
        else:
            assert len(llamadas) == 0 and usadas == [Path(core.FINAL_SUBFOLDER).name], usadas
            assert any("Luminar" in a for a in p.summary.get("avisos", [])), p.summary
            assert p.summary.get("sin_luminar")


# ======================================================================= Selección IA (tomas malas, antes de DxO)
def _cara(x=0.4, y=0.5, w=0.1, h=0.15, ojos=(0.3, 0.3), pitch=0.05, yaw=0.0, nit=300.0, lum=130.0):
    return {"x": x, "y": y, "w": w, "h": h, "ojoI": ojos[0], "ojoD": ojos[1], "pitch": pitch, "yaw": yaw,
            "nit": nit, "lum": lum}


def _foto(nombre, t, dist=None, caras=(), **k):
    r = {"foto": nombre, "t": t, "caras": list(caras), "personas": len(caras), "lum": 120, "negro": 2, "quemado": 1,
         "desv": 45, "nit": 400, "estetica": 0.6, "escena": [["people", 0.9]]}
    if dist is not None:
        r["dist_prev"] = dist
    r.update(k)
    return r


@prueba("Selección IA (reglas): un parpadeo se aparta SOLO si la toma de al lado, casi igual, tiene a esa persona con "
        "los ojos abiertos; nunca mirar abajo, otro momento, noches con flash ni detalles; sí tomas negras, al piso o fallidas")
def p57():
    from rawflow import seleccion as S
    a1 = _foto("A1.NEF", 0.0, caras=[_cara(ojos=(0.30, 0.32))])
    rows = [a1, _foto("A2.NEF", 0.4, 0.20, caras=[_cara(ojos=(0.06, 0.08))])]       # vecina casi igual, no repetida
    assert S.decide(rows) == {"A2.NEF": "ojos cerrados (en A1, la toma de al lado, está bien)"}, S.decide(rows)
    abajo = [a1, _foto("A2.NEF", 0.4, 0.20, caras=[_cara(ojos=(0.06, 0.08), pitch=0.45)])]    # mira abajo
    assert S.decide(abajo) == {}, S.decide(abajo)
    # 25-nov-2026 (el usuario: «dejó tomas con ojos cerrados»): cerrados DEL TODO se apartan aunque no haya otra toma
    solo = "ojos cerrados del todo: queda otra toma casi igual de ese momento"      # (texto del 6-dic-2026)
    otro = [a1, _foto("A2.NEF", 0.4, 0.40, caras=[_cara(ojos=(0.06, 0.08))])]        # otro momento (no casi igual)
    assert S.decide(otro) == {}, S.decide(otro)      # 29-nov-2026: la ÚNICA foto de su momento se queda (keep_unique)
    lejos = [a1, _foto("A2.NEF", 9.0, 0.20, caras=[_cara(ojos=(0.06, 0.08))])]       # 9 s después: otra toma
    assert S.decide(lejos) == {"A2.NEF": solo}
    dos = [_foto("B1.NEF", 0, caras=[_cara(ojos=(0.06, 0.07))]), _foto("B2.NEF", 0.3, 0.20, caras=[_cara(ojos=(0.05, 0.08))])]
    d = S.decide(dos)                     # las dos con los ojos cerrados: 26-nov-2026, ningún momento sin foto → una se queda
    assert len(d) == 1 and set(d.values()) == {solo}, d
    medio = [a1, _foto("A2.NEF", 9.0, 0.20, caras=[_cara(ojos=(0.13, 0.15))])]       # a medio cerrar / sonriendo: no
    assert S.decide(medio) == {}
    beso = [a1, _foto("K1.NEF", 9.0, 0.40, caras=[_cara(x=0.40, ojos=(0.05, 0.06)), _cara(x=0.47, ojos=(0.06, 0.05))])]
    assert S.decide(beso) == {}, S.decide(beso)                                       # dos caras pegadas: a propósito
    noche = [_foto("N1.NEF", 0, lum=30, negro=60, caras=[_cara(lum=140)]),            # fondo negro, cara bien
             _foto("N2.NEF", 0.5, 0.20, lum=31, negro=58, caras=[_cara(lum=135)])]
    assert S.decide(noche) == {}
    detalle = [_foto("D1.NEF", 0, caras=[], personas=0, nit=40, desv=15, estetica=0.2,
                     escena=[["textile", 0.7], ["wedding_dress", 0.6]])]
    assert S.decide(detalle) == {}                                                   # vestido colgado: se queda
    negra = [_foto("X1.NEF", 0, caras=[], personas=0, lum=3, negro=98, escena=[])]
    assert list(S.decide(negra)) == ["X1.NEF"] and "negra" in S.decide(negra)["X1.NEF"]
    piso = [_foto("P1.NEF", 0, caras=[], personas=0, desv=9, estetica=0.05, escena=[["floor", 0.8], ["tile", 0.6]])]
    assert list(S.decide(piso)) == ["P1.NEF"] and "piso" in S.decide(piso)["P1.NEF"]
    cielo = [_foto("C1.NEF", 0, caras=[], personas=0, desv=6, estetica=0.1, escena=[["sky", 0.8]])]
    assert "cielo" in S.decide(cielo).get("C1.NEF", ""), S.decide(cielo)
    anillos = [_foto("P2.NEF", 0, caras=[], personas=0, desv=9, estetica=0.05, escena=[["floor", 0.6], ["jewelry", 0.7]])]
    assert S.decide(anillos) == {}                                                   # anillos en el piso: se queda
    fallida = [_foto("F1.NEF", 0, caras=[], personas=4, estetica=-0.5)]              # baile movido, sin ninguna cara
    assert "fallida" in S.decide(fallida).get("F1.NEF", ""), S.decide(fallida)
    assert S.decide([_foto("F2.NEF", 0, caras=[_cara()], estetica=-0.5)]) == {}      # con una cara: la nota sola no basta
    quemada = [_foto("Q0.NEF", 0, caras=[_cara()]), _foto("Q1.NEF", 2, 0.5, caras=[_cara(lum=250)])]
    assert S.decide(quemada) == {}                         # otra escena (0,5): es la única de su momento, se queda
    quemada2 = [_foto("Q0.NEF", 0, caras=[_cara()]), _foto("Q1.NEF", 2, 0.2, caras=[_cara(lum=250)])]
    assert "quemadas" in S.decide(quemada2).get("Q1.NEF", "")   # con otra casi igual bien: esa sí se aparta
    assert S.decide(quemada[1:]) == {}                     # sola en su momento: no se queda el momento sin foto
    muchas = [_foto(f"M{i}.NEF", i * 0.4, 0.2 if i else None, caras=[_cara(ojos=(0.05, 0.05) if i % 2 else (0.3, 0.3))])
              for i in range(10)] + negra
    d = S.decide(muchas)                                                              # 5 de 11: no cuadra → solo lo seguro
    assert d == {"X1.NEF": S.decide(negra)["X1.NEF"]}, d
    raras = [_foto(f"R{i}.NEF", i * 30.0, caras=[], personas=2, estetica=-0.6) for i in range(10)]
    assert S.decide(raras) == {}, "si la nota baja salta en muchas, esa cámara es rara: no se aparta ninguna"
    assert S.summary({"a": "repetida: x", "b": "repetida, con ojos cerrados: x", "c": "toma negra"}) == "2 repetidas · 1 negra"


@prueba("Selección IA (paso 3, después de DxO): la toma mala va a «Fotos malas» (con su motivo) y las buenas a «Fotos "
        "buenas»; Imagen y Retouch4me SOLO trabajan con las buenas; al final los RAW se borran y en «Original» quedan "
        "solo los DNG (sin la mala, sin Imagen AI ni Retouch4me); si la IA falla, pasan todas")
def p58():
    from rawflow import seleccion as S
    from rawflow.pipeline import Pipeline, deliver_dir
    for falla in (False, True):
        base = td.fresh(f"p58_{falla}")
        for i in range(5):
            td.write(base / "memoria" / f"DSC{1000 + i}.ARW", bytes([i + 1]) * 64)
        files = core.scan_paths([str(base / "memoria")], "memoria")
        ev = base / "Evento"

        def analizar(paths, rfui, log=None, stop=None, progress=None, falla=falla):
            if falla:
                raise RuntimeError("la IA del Mac no respondió")
            return [_foto(Path(q).name, i * 20.0, caras=[], personas=0, lum=3, negro=97, escena=[])
                    if Path(q).name == "DSC1002.ARW" else _foto(Path(q).name, i * 20.0, caras=[_cara()])
                    for i, q in enumerate(paths)]
        with td._Falsos() as f:
            f._set(S, "analyze", analizar)
            p = Pipeline(ev, files, DXO, "CINEMA", [], 0)
            p._run_steps()
        assert "failed_step" not in p.summary, p.summary
        raw = ev / core.RAW_SUBFOLDER
        mala = raw / core.BAD_SUBFOLDER / "DSC1002-DxO_DeepPRIME XD3.dng"
        dngs = core.named_dngs(ev)                                 # (14-dic-2026) sueltos y renombrados
        assert not list(raw.rglob("*.ARW")), "(7-dic-2026) los RAW originales se borran: quedan solo sus DNG"
        assert p.summary.get("originales_borrados") == 5, p.summary
        # (7-dic-2026, pedido) en «Original» quedan solo los DNG: fuera Fotos malas, Imagen AI, Retouch4me y marcas;
        # (14-dic-2026) sueltos, «Evento -1.dng»…, sin la carpeta «DNGs»
        entrega = deliver_dir(ev)                                  # (sin Luminar se entrega «Original/Retouch4me»)
        quedan = sorted([q.name for q in dngs] + ([entrega.name] if entrega.parent == raw else []))
        assert sorted(q.name for q in raw.iterdir()) == quedan, sorted(q.name for q in raw.iterdir())
        assert p.summary.get("limpieza_original"), p.summary
        if falla:
            assert not mala.exists() and len(dngs) == 5 and finales(ev) == [1, 2, 3, 4, 5]
        else:
            assert not mala.exists() and not mala.parent.exists()
            assert len(dngs) == 4, dngs                                                  # Imagen ni vio la mala
            assert finales(ev) == [1, 2, 3, 4] and p.summary.get("descartadas") == 1, p.summary
            assert p.summary["checks"][core.STEP_SEL][1].startswith("4 buenas · 1 malas"), p.summary["checks"]


@prueba("(7-dic-2026) Limpieza de «Original» al acabar: fuera Imagen AI, JPEG sin Imagen, Retouch4me, Fotos malas y "
        "las marcas; nunca la carpeta que se entrega, ni un RAW sin DNG, ni nada si no hay fotos finales")
def p127():
    base = td.fresh("p127")
    raw = base / core.RAW_SUBFOLDER

    def armar():
        td.write(raw / "DNGs" / "A-DxO_DeepPRIME XD3.dng", b"d" * 10)
        td.write(base / core.IMAGEN_SUBFOLDER / "A.jpg", b"i" * 10)
        td.write(base / core.FINAL_SUBFOLDER / "1.jpg", b"r" * 10)
        td.write(raw / core.BAD_SUBFOLDER / "B-DxO_DeepPRIME XD3.dng", b"b" * 10)
        td.write(raw / core.BAD_SUBFOLDER / "motivos.txt", b"m")
        td.write(raw / ".rawflow_jpegmini_Fotos finales.json", b"{}")
    armar()
    fin = base / core.LUMINAR_SUBFOLDER
    assert core.clean_original(base, fin) == (0, 0) and (base / core.IMAGEN_SUBFOLDER).is_dir()   # sin finales: nada
    td.write(fin / "1.jpg", b"f" * 10)
    n, size = core.clean_original(base, fin)
    assert n == 4 and size == 31, (n, size)
    assert sorted(q.name for q in raw.iterdir()) == ["DNGs"] and (fin / "1.jpg").exists()
    armar()                                                     # Luminar apagado: se entrega «Original/Retouch4me»
    core.clean_original(base, base / core.FINAL_SUBFOLDER)
    assert sorted(q.name for q in raw.iterdir()) == ["DNGs", "Retouch4me"]
    armar()                                                     # una mala sin DNG (única copia): «Fotos malas» se queda
    td.write(raw / core.BAD_SUBFOLDER / "C.CR2", b"c" * 10)
    core.clean_original(base, fin)
    assert sorted(q.name for q in raw.iterdir()) == ["DNGs", core.BAD_SUBFOLDER]


@prueba("Selección IA: una foto apartada que tú devuelves a «Original» nunca se vuelve a apartar")
def p59():
    from rawflow import seleccion as S
    raw = td.fresh("p59") / core.RAW_SUBFOLDER
    td.write(raw / "DSC1.ARW", b"x" * 10)
    td.write(raw / "DSC2.ARW", b"x" * 10)
    assert S.apply(raw, {"DSC2.ARW": "toma negra"}) == 1 and not (raw / "DSC2.ARW").exists()
    (raw / S.DIR_NAME / "DSC2.ARW").rename(raw / "DSC2.ARW")                  # la recuperas tú
    assert S.kept_restored(raw) == {"DSC2.ARW"}
    vistas = []

    def analizar(paths, *a, **k):
        vistas.extend(Path(q).name for q in paths)
        return [_foto(Path(q).name, 0, caras=[], personas=0, lum=3, negro=97, escena=[]) for q in paths]
    orig = S.analyze
    S.analyze = analizar
    try:
        d = S.run(raw, "/bin/echo", set())
    finally:
        S.analyze = orig
    assert "DSC2.ARW" not in vistas and "DSC2.ARW" not in d and (raw / "DSC2.ARW").exists(), (vistas, d)


@prueba("Pasos guardados por NOMBRE: lo desactivado antes (Imagen, Retouch4me, CineSlide y el interruptor de la IA) "
        "pasa solo al nuevo orden de 6 pasos, y un evento a medias sigue desde el mismo paso")
def p60():
    from rawflow import app as ra

    class Ajustes(dict):
        def value(self, k, default=None, type=None):
            v = self.get(k, default)
            if type is bool and isinstance(v, str):
                return v.lower() in ("1", "true")
            return v

        def setValue(self, k, v):
            self[k] = v
    w = type("W", (), {})()
    w.settings = Ajustes({"pasos_desactivados": "2,3,4", "seleccion_ia": False, "pendiente_paso": 3})
    assert ra.MainWindow._load_steps_off(w) == {core.STEP_SEL, 3, 4, core.STEP_PRES}
    assert w.settings["pasos_apagados"].split(",") == ["Imagen AI", "Retouch4me", "CineSlide", "Selección IA"]
    assert w.settings["pendiente_paso"] == 4 and w.settings["pasos_version"] == 2     # Retouch4me sigue siendo Retouch4me
    assert ra.MainWindow._load_steps_off(w) == {core.STEP_SEL, 3, 4, core.STEP_PRES} and w.settings["pendiente_paso"] == 4   # solo una vez
    nuevo = type("W", (), {})()
    nuevo.settings = Ajustes()
    assert ra.MainWindow._load_steps_off(nuevo) == set() and nuevo.settings["pasos_apagados"] == ""


@prueba("Al ABRIR RawFlow todo empieza cerrado: UTM (con Windows apagado bien antes) y DxO, Imagen, Bridge, Retouch4me "
        "o CineSlide que quedaran abiertos; UTM solo sigue si RawFlow está instalando una máquina virtual", solo_mac="Windows en UTM y apps del Mac")
def p61():
    from rawflow import pipeline as pl, vm_programas as vp
    abiertas = {"UTM", "ImagenAI", "Safari"}
    orden, cerradas = [], []
    with _Parches() as p:
        p.set(pl, "kill_orphan_helpers", lambda: 0)
        p.set(pl, "_bridge_names", lambda: ["Adobe Bridge 2027"])
        r = pl.close_on_launch(running=lambda n: n in abiertas, quit_=lambda ns: (orden.append("cerrar"), cerradas.extend(ns)),
                               stop=lambda log: orden.append("apagar Windows"))
        assert sorted(r) == ["ImagenAI", "UTM"] and orden == ["apagar Windows", "cerrar"], (r, orden)
        assert "Safari" not in cerradas                                  # tus apps: al pulsar Empezar, no al abrir
        p.set(vp, "BUSY", True)                                          # instalando una máquina: UTM se queda
        orden.clear(); cerradas.clear()
        r = pl.close_on_launch(running=lambda n: n in abiertas, quit_=lambda ns: cerradas.extend(ns),
                               stop=lambda log: orden.append("apagar Windows"))
        assert r == ["ImagenAI"] and orden == [] and "UTM" not in cerradas, (r, orden)
        p.set(vp, "BUSY", False)
        assert pl.close_on_launch(running=lambda n: False, quit_=lambda ns: cerradas.append("x"), stop=lambda l: None) == []


def _grupo(dx=0.0, cerrado=None, calidad=0.5):
    """4 caras pequeñas y apretadas, como en una foto de grupo (separadas un 5 % del encuadre)."""
    cs = []
    for k in range(4):
        c = _cara(x=0.10 + 0.05 * k + dx, y=0.5, w=0.03, h=0.045)
        c["calidad"] = calidad
        if k == cerrado:
            c.update(ojoI=0.05, ojoD=0.06)
        cs.append(c)
    return cs


@prueba("Selección IA, REPETIDAS: de la misma pose disparada otra vez se queda UNA, la mejor (nadie con los ojos "
        "cerrados, mejor cara); no junta otro momento, un horquillado HDR, tomas lejos en el tiempo ni una ráfaga que cambia")
def p62():
    from rawflow import seleccion as S

    def toma(n, t, dists=(), **k):
        r = _foto(n, t, dists[0] if dists else None, **k)
        if dists:
            r["dists"] = list(dists)
        return r
    g = [toma("G1.NEF", 0.0, caras=_grupo()),
         toma("G2.NEF", 1.0, [0.12], caras=_grupo(cerrado=2, calidad=0.6)),        # la 3.ª persona parpadea
         toma("G3.NEF", 2.2, [0.13, 0.14], caras=_grupo(dx=0.02, calidad=0.55))]   # la cámara se movió un poco
    d = S.decide(g)                      # 15-dic-2026: se queda UNA (antes, de 3 o más, 2: «una de respaldo»)
    assert d == {"G1.NEF": "repetida: se queda G3 (la mejor de las 3: caras algo mejores)",
                 "G2.NEF": "repetida, con ojos cerrados: se queda G3 (la mejor de las 3: ojos abiertos)"}, d
    otro = [toma("H1.NEF", 0, caras=_grupo()), toma("H2.NEF", 0.5, [0.30], caras=_grupo())]
    assert S.decide(otro) == {}, "otro gesto o encuadre (parecido 0,30): no es repetida"
    hdr = [toma("K1.NEF", 0, ev=8.0, caras=[], personas=0, escena=[["building", 0.9]]),
           toma("K2.NEF", 0.3, [0.08], ev=9.0, caras=[], personas=0, escena=[["building", 0.9]]),
           toma("K3.NEF", 0.6, [0.08, 0.09], ev=7.0, caras=[], personas=0, escena=[["building", 0.9]])]
    assert S.decide(hdr) == {}, "horquillado (misma toma, distinta exposición): se quedan todas"
    cambia = [toma("C1.NEF", 0, caras=_grupo()), toma("C2.NEF", 0.5, [0.12], caras=_grupo()),
              toma("C3.NEF", 1.0, [0.12, 0.30], caras=_grupo())]                     # C3 ya no se parece a C1
    d = S.decide(cambia)
    assert len(d) == 1 and set(d) <= {"C1.NEF", "C2.NEF"}, d
    dos_camaras = [toma("E1.NEF", 0, caras=_grupo()), toma("O1.NEF", 0.2, [0.6], caras=_grupo()),
                   toma("E2.NEF", 0.5, [0.6, 0.1], caras=_grupo())]                  # otra cámara en medio
    d = S.decide(dos_camaras)
    assert len(d) == 1 and set(d) <= {"E1.NEF", "E2.NEF"}, d
    lejos = [toma("L1.NEF", 0, caras=_grupo()), toma("L2.NEF", 8.0, [0.1], caras=_grupo())]
    assert S.decide(lejos) == {}, "8 s después ya es otra foto"
    sin_hora = [dict(toma("Z1.NEF", 0, caras=_grupo())), dict(toma("Z2.NEF", 0, [0.12], caras=_grupo()))]
    for r in sin_hora:
        r.pop("t")
    assert S.decide(sin_hora) == {}, "sin la hora de la cámara, solo las clavadas"
    sin_hora[1]["dists"] = [0.08]
    sin_hora[1]["dist_prev"] = 0.08
    assert len(S.decide(sin_hora)) == 1
    rafaga = [toma(f"R{i}.NEF", i * 0.5, [0.13] * min(i, 4), caras=_grupo()) for i in range(30)]
    assert S.decide(rafaga) == {}, "más de la mitad repetida con 0,13: algo no cuadra, solo las clavadas (≤0,10)"


@prueba("Selección IA: en una foto de grupo cada persona se compara CONSIGO MISMA aunque la cámara se mueva un poco "
        "entre tomas (no con su vecina), y con dos cámaras se analizan las tomas de cada una seguidas")
def p63():
    from rawflow import seleccion as S
    ref = _grupo()
    otra = _grupo(dx=0.02)
    pares = S.pair_faces(ref, otra)
    assert [round(f["x"], 3) for f in pares] == [round(c["x"], 3) for c in otra], pares
    falta = otra[:1] + otra[2:]                                                     # la 2.ª persona no sale
    pares = S.pair_faces(ref, falta)
    assert pares[1] is None and [round(f["x"], 3) for f in pares if f] == [0.12, 0.22, 0.27], pares
    assert S._camera("EDN_4441") == "EDN_" and S._camera("_DSC1234") == "_DSC" and S._camera("20231010_1") == ""
    raw = td.fresh("p63") / core.RAW_SUBFOLDER
    for k, n in enumerate(("EDN_0001.NEF", "OSZ_0001.NEF", "EDN_0002.NEF", "OSZ_0002.NEF")):
        td.write(raw / n, b"x" * 10)
        os.utime(raw / n, (1000 + k, 1000 + k))                                     # intercaladas al copiarlas
    vistas = []

    def analizar(paths, *a, **k):
        vistas.extend(Path(q).name for q in paths)
        return [_foto(Path(q).name, 0, caras=[_cara()]) for q in paths]
    orig = S.analyze
    S.analyze = analizar
    try:
        S.run(raw, "/bin/echo", set())
    finally:
        S.analyze = orig
    assert vistas == ["EDN_0001.NEF", "EDN_0002.NEF", "OSZ_0001.NEF", "OSZ_0002.NEF"], vistas


@prueba("Selección IA, NO tirar tomas buenas: una repetida se aparta SOLO si la que se queda es igual o mejor para "
        "TODAS las personas (ojos más abiertos, cara tapada, mejor cara); una cara sola que se mueve no se confunde")
def p64():
    from rawflow import seleccion as S

    def cara(x, ojos=(0.3, 0.3), q=0.5, **k):
        c = _cara(x=x, y=0.5, w=0.08, h=0.12, ojos=ojos, **k)
        c.update(calidad=q, px=400)
        return c

    def toma(n, t, d=None, caras=(), **k):
        r = _foto(n, t, d, caras=list(caras), **k)
        if d is not None:
            r["dists"] = [d]
        return r
    # A: la novia (izq.) con mejor cara, pero la mamá (der.) a medio cerrar los ojos; B: la mamá con los ojos abiertos
    a = toma("A.NEF", 0, caras=[cara(0.30, q=0.85), cara(0.55, ojos=(0.15, 0.14))])
    b = toma("B.NEF", 0.4, 0.10, caras=[cara(0.30, q=0.50), cara(0.55, ojos=(0.30, 0.31))])
    assert S.decide([a, b]) == {}, "cada una tiene algo mejor: se quedan las dos"
    a2 = toma("A.NEF", 0, caras=[cara(0.30, q=0.55), cara(0.55, ojos=(0.15, 0.14))])      # la novia, igual en las dos
    d = S.decide([a2, b])
    assert list(d) == ["A.NEF"] and "se queda B" in d["A.NEF"], d          # se queda la de los ojos abiertos
    # la mamá tapada (un brazo, un teléfono) en una toma: la otra, donde se le ve la cara, no se tira
    tapada = toma("T.NEF", 0, caras=[cara(0.30, q=0.9)], ocultas=[[0.51, 0.44, 0.08, 0.12]])
    se_ve = toma("V.NEF", 0.4, 0.10, caras=[cara(0.30, q=0.4), cara(0.55, q=0.5)])
    assert S.decide([tapada, se_ve]) == {}, S.decide([tapada, se_ve])
    # una sola cara en cada toma: que el novio esté donde estaba la novia NO es «la cámara se movió»
    novio, novia = [cara(0.40)], [cara(0.47)]
    assert S.camera_shift(novio, novia) == (0.0, 0.0) and S.pair_faces(novio, novia) == [None]
    # ...pero si se mueven todas (la cámara), sí se emparejan
    grupo = [cara(0.20), cara(0.40), cara(0.60)]
    movidas = [cara(0.23), cara(0.43), cara(0.63)]
    assert [round(f["x"], 2) for f in S.pair_faces(grupo, movidas)] == [0.23, 0.43, 0.63]


@prueba("Selección IA: las caras que Vision no vio en una toma se buscan otra vez en su sitio («rfui caras»): la "
        "encontrada se compara (sin repetir la que ya estaba) y la que no aparece queda como tapada", solo_mac="ayudante rfui (Vision)")
def p65():
    from rawflow import seleccion as S
    import json as _json
    base = td.fresh("p65")
    fake = base / "rfui"
    fake.write_text("#!/usr/bin/env python3\n"
                    "import sys, json\n"
                    "for line in sys.stdin:\n"
                    "    r = json.loads(line); n = r['foto'].split('/')[-1]\n"
                    "    caras = []; ocultas = []\n"
                    "    for c in r['cajas']:\n"
                    "        if c[0] < 0.5: caras.append({'x': c[0], 'y': c[1], 'w': c[2], 'h': c[3], 'ojoI': 0.3, 'ojoD': 0.3,\n"
                    "                                     'calidad': 0.6, 'px': 300, 'rescatada': True})\n"
                    "        else: ocultas.append(c)\n"
                    "    caras.append({'x': 0.70, 'y': 0.5, 'w': 0.05, 'h': 0.07, 'rescatada': True})  # ya estaba: no se repite\n"
                    "    print(json.dumps({'foto': n, 'caras': caras, 'ocultas': ocultas}))\n", encoding="utf-8")
    fake.chmod(0o755)
    grupo = [_cara(x=0.2, y=0.5, w=0.05, h=0.07), _cara(x=0.6, y=0.5, w=0.05, h=0.07), _cara(x=0.7, y=0.5, w=0.05, h=0.07)]
    x = _foto("X.NEF", 0, caras=grupo)
    k = _foto("K.NEF", 0.5, 0.1, caras=[grupo[2]], dists=[0.1])                 # en K, Vision solo vio una
    rows = [x, k]
    req = S.rescue_requests(rows)
    assert list(req) == [1] and len(req[1]) == 2, req                            # buscar las otras dos en K
    n = S.rescue(rows, req, lambda name: base / name, str(fake))
    assert n == 1 and len(k["caras"]) == 2 and len(k["ocultas"]) == 1, (n, k["caras"], k.get("ocultas"))
    assert _json.dumps(rows)                                                    # todo sigue siendo JSON


@prueba("Imagen (Windows) abre en «Inicio» y el OCR no lee «Proyectos» en la barra lateral (24-nov-2026, evento de "
        "1.119 fotos parado): se encuentra igual por su sitio, entre «Perfiles de IA» y «Social Spotlight»")
def p69():
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    s = SimpleNamespace(rect=(758, 156, 1923, 1128))
    s.inside = lambda b, r: iw.Screen.inside(s, b, r)
    caja = lambda t, x, y, w=60, h=18: {"t": t, "x": x, "y": y, "w": w, "h": h}
    leido = [caja("Inicio", 795, 304), caja("Perfiles de", 772, 417, 80), caja("IA", 806, 436, 20),
             caja("Social", 790, 660), caja("Spotlight", 778, 679, 70), caja("Tienda de", 772, 781, 70),
             caja("Proyectos activos (13)", 880, 700, 230), caja("Crear proyecto", 970, 945, 120)]
    b = iw._sidebar(s, leido)
    assert b is not None and 520 < b["y"] + b["h"] / 2 < 590 and 760 < b["x"] < 820, b   # el botón «Proyectos»
    assert iw._sidebar(s, [caja("Proyectos", 790, 540)])["y"] == 540                     # leído: se usa tal cual
    assert iw._sidebar(s, [caja("Proyectos activos (13)", 880, 700, 230)]) is None       # el título de la lista no
    assert iw._sidebar(s, [caja("Perfiles de", 772, 417, 80)]) is None                   # sin el de abajo, no adivina
    # 25-nov-2026: tampoco leyó «Social», solo «Spotlight» (lo leído de verdad en la captura del fallo, ventana 1600×940)
    s.rect = (920, 250, 1600, 940)
    leido = [caja("Inicio", 967, 374), caja("Perfiles de", 951, 468, 64), caja("Spotlight", 956, 685, 54),
             caja("Tienda de", 952, 771, 60), caja("perfiles", 960, 786, 44),
             caja("Proyectos activos (14)", 1071, 703, 195), caja("Crear proyecto", 1148, 907, 110)]
    b = iw._sidebar(s, leido)
    assert b is not None and 250 + 290 < b["y"] + b["h"] / 2 < 250 + 350 and 940 < b["x"] < 1000, b   # su botón: 277-357
    # 15-dic-2026: ya no hay «Social Spotlight» (Inicio · Perfiles de IA · Proyectos · Tienda de perfiles) y el OCR no
    # lee «Proyectos». Lo leído de verdad (franja ×3) en las capturas del fallo; botón «Proyectos» medido en ellas.
    s.rect = (-1931, 450, 1942, 1102)                                                    # ventana grande: botón 682-746
    leido = [caja("Inicio", -1883, 561, 30, 8), caja("Perfiles de", -1896, 636, 40, 9), caja("Tienda de", -1894, 798, 40, 9),
             caja("Proyectos activos (45)", -1800, 824, 160)]
    b = iw._sidebar(s, leido)
    assert b is not None and 690 < b["y"] + b["h"] / 2 < 740, b
    b = iw._sidebar(s, [x for x in leido if x["t"] != "Inicio"])                         # sin «Inicio»: hasta «Tienda»
    assert b is not None and 690 < b["y"] + b["h"] / 2 < 740, b


@prueba("Imagen (Windows), nombre del proyecto: Imagen recoloca el diálogo y PISA lo escrito con su propuesta «2 DNGs "
        "0517» (25-nov-2026, paso 4 parado cuatro veces): RawFlow vuelve a buscar la casilla, lo escribe otra vez y "
        "solo lo da por bueno si aguanta; y el nombre repetido es «… n2» (el OCR de Windows no lee «#2»)", solo_win="Imagen de Windows")
def p70():
    import tempfile
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    caja = lambda t, x, y, w=120, h=15: {"t": t, "x": x, "y": y, "w": w, "h": h}
    nombre = "25 nov 2026 n2"
    hecho, lecturas = [], [0]
    s = SimpleNamespace(rect=(920, 250, 1600, 940), should_stop=lambda: False,
                        keys=lambda c: hecho.append(("teclas", c)), click=lambda x, y: hecho.append(("clic suelto", x, y)),
                        click_box=lambda b, after=0: hecho.append(("clic en", b["t"], b["y"])),
                        type=lambda t: (hecho.append(("escribe", t)), lecturas.__setitem__(0, 0))[0])
    s.find = lambda text, exact=False, boxes=None, region=None: iw.Screen.find(s, text, exact, boxes, region)

    def ocr(scale=1):                                   # lo visto en vivo: (rótulo 660, casilla 695) → (611, 646)
        veces = sum(1 for a in hecho if a[0] == "escribe")
        lecturas[0] += 1
        if veces == 0:
            return [caja("Total de fotos: 585", 1146, 598), caja("Nombra tu proyecto", 1146, 660, 144),
                    caja("Por ejennplc: acdas 2024, Tonn", 1162, 695, 230), caja("Elige un tipo de fotografía", 1147, 786, 215)]
        if veces == 1 and lecturas[0] == 1:             # recién escrito: se lee… y luego Imagen lo pisa y sube todo
            return [caja("Nombra tu proyecto", 1146, 660, 144), caja(nombre, 1162, 695)]
        dentro = "DNGs 0517" if veces == 1 else nombre
        return [caja("Total de fotos: 585", 1146, 549), caja("Nombra tu proyecto", 1146, 611, 144),
                caja(dentro, 1175, 646), caja("Social", 965, 670, 40), caja("Elige un tipo de fotografía", 1147, 737, 215)]
    s.ocr = ocr
    espera = iw.NAME_STAY
    try:
        iw.NAME_STAY = 0.0
        iw._type_name(s, caja("Nombra tu proyecto", 1146, 660, 144), Path("C:/eventos/25 nov 2026/Original/DNGs"), nombre)
    finally:
        iw.NAME_STAY = espera
    assert hecho == [("clic en", "Por ejennplc: acdas 2024, Tonn", 695), ("teclas", "ctrl+a"), ("escribe", nombre),
                     ("clic en", "DNGs 0517", 646), ("teclas", "ctrl+a"), ("escribe", nombre)], hecho
    hist = iw.HIST
    try:
        iw.HIST = Path(tempfile.gettempdir()) / "rawflow-prueba-no-existe.txt"
        assert iw.free_name("25 nov 2026", ["Proyectos", "25 nov 2026"]) == "25 nov 2026 n2"
        assert iw.free_name("25 nov 2026", ["25 nov 2026", "25 nov 2026 #2", "25 nov 2026 n3"]) == "25 nov 2026 n2"
        assert iw.free_name("25 nov 2026", ["25 nov 2026", "25 nov 2026 n2"]) == "25 nov 2026 n3"
        assert iw.free_name("25 nov 2026 2", ["25 nov 2026", "25 nov 2026 n2"]) == "25 nov 2026 2"   # otro evento
    finally:
        iw.HIST = hist

@prueba("Imagen (Windows) sin esperas muertas (25-nov-2026, 20 min parado): minimizada sigue contando como ventana "
        "(vuelve maximizada); si «Descargar ediciones» sigue en pantalla a los 20 s sin ningún DNG editado, se pulsa "
        "otra vez; y «Revisar Ediciones» se pulsa por su sitio si el OCR no lee el botón rojo de un proyecto listo", solo_win="Imagen de Windows")
def p71():
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    caja = lambda t, x, y, w=120, h=14: {"t": t, "x": x, "y": y, "w": w, "h": h}
    guardado = (iw.ws.windows, iw.ws.foreground, iw.ws.activate, iw.download_result, iw.core.without_imagen,
                iw.RETAP_AFTER, iw.PROMPT_WAIT, iw._find_row, iw._close_uploads)
    try:
        # 1) minimizada (199×34): es la ventana principal y front() la trae maximizada a la pantalla principal
        mini = {"hwnd": 7, "title": "Imagen AI", "rect": (-32000, -32000, 199, 34), "min": True, "exe": "ImagenAI.exe"}
        iw.ws.windows = lambda title_part="", exe="": [mini, dict(mini, hwnd=8, title="")]
        iw.ws.foreground = lambda: {"hwnd": 1, "title": "Claude", "exe": "claude.exe"}
        traidas = []
        iw.ws.activate = lambda hwnd, maximize=True, primary=False: traidas.append((hwnd, maximize, primary)) or True
        s = iw.Screen(lambda m: None)
        assert s.main_window()["hwnd"] == 7 and s.window() is None
        s.front(force=True)
        assert traidas == [(7, True, True)], traidas

        # 2) el clic en «Descargar ediciones» no entró: a los RETAP_AFTER s se pulsa otra vez (el botón, no el título)
        hecho, t0 = [], time.time()
        iw.RETAP_AFTER, iw.PROMPT_WAIT = 0.0, 0.0
        iw.core.without_imagen = lambda dngs: list(dngs)                      # ningún DNG lleva ediciones aún
        iw.download_result = lambda mark, d: ("SUCCESS", 2, 2, "") if hecho else None
        f = SimpleNamespace(rect=(0, 0, 3440, 1440), should_stop=lambda: False, log=lambda m: None,
                            click_box=lambda b, after=0: hecho.append((b["t"], b["y"])))
        # (lo leído de verdad: el botón rojo sale A TROZOS y lo único entero es el TÍTULO del diálogo, que se llama
        # igual; RawFlow pulsaba el título y la descarga nunca arrancaba)
        dialogo = [caja("Descargar ediciones", 1354, 578, 200, 18), caja("¿Tus fotos siguen aquí?", 1353, 630, 170),
                   caja("nov 2026\\2 DNGS", 1557, 680, 129), caja("Explorar", 2016, 681, 61, 12),
                   caja("9 Descargar ediciones de Imagen reemplaza las ediciones existentes.", 1364, 757, 500),
                   caja("r Ediciones en Ad", 2212, 818, 200), caja("Desca", 1910, 847, 45, 12),
                   caja("ar ediciones", 1971, 846, 90, 12), caja("r Ediciones en Ad", 2212, 1070, 200)]
        f.ocr = lambda scale=1: list(dialogo)
        f.find = lambda text, exact=False, boxes=None, region=None: iw.Screen.find(f, text, exact, boxes, region)
        b = iw._download_button(f, dialogo)
        assert 1883 < b["x"] + b["w"] / 2 < 2087 and 835 < b["y"] + b["h"] / 2 < 869, b       # dentro del botón rojo
        b = iw._download_button(f, [q for q in dialogo if q["t"] not in ("Desca", "ar ediciones")])   # ni a trozos
        assert 1883 < b["x"] + b["w"] / 2 < 2087 and 835 < b["y"] + b["h"] / 2 < 869, b       # …por su sitio
        assert iw._download_button(f, [caja("Descargar ediciones", 1354, 578)]) is None        # sin diálogo: nada
        res = iw._await_download(f, Path("C:/e/Original/DNGs"), (Path("x.log"), 0), [Path("a.dng"), Path("b.dng")])
        assert res[0] == "SUCCESS" and hecho == [("Descargar ediciones", 847)] and time.time() - t0 < 10, (res, hecho)
        # 15-dic-2026 (boda de 282 fotos): Imagen dijo SUCCESS y, al mirar si preguntaba dónde revisar, Windows no la
        # dejó delante. Ya descargado: se sigue (antes, UIError y el paso 4 en error con todo bajado)
        def sin_delante(*a, **k):
            raise iw.UIError("No consigo poner ImagenAI delante (otra ventana no la deja): no pulso a ciegas.")
        g = SimpleNamespace(**vars(f))
        g.find = sin_delante
        res = iw._await_download(g, Path("C:/e/Original/DNGs"), (Path("x.log"), 0), [Path("a.dng"), Path("b.dng")])
        assert res and res[0] == "SUCCESS", res
        iw.download_result = lambda mark, d: None                            # SIN descargar: el error sigue subiendo
        try:
            iw._await_download(g, Path("C:/e/Original/DNGs"), (Path("x.log"), 0), [Path("a.dng"), Path("b.dng")])
            raise AssertionError("sin descarga no debe seguir a ciegas")
        except iw.UIError:
            pass
        iw.download_result = lambda mark, d: ("SUCCESS", 2, 2, "") if hecho else None

        # 3) proyecto «Lista para reseña» y el botón rojo sin leer: se pulsa en la columna «Siguiente paso», en su fila
        lista = [caja("Nombre del proyecto", 228, 160, 160), caja("Perfil", 805, 159, 40), caja("Estado", 1379, 160, 50),
                 caja("Fotos", 1997, 160, 40), caja("Seguiente paso", 3126, 160, 110),
                 caja("25 nov 2026 n2", 228, 222), caja("• Lista para reseña", 1378, 221, 140), caja("585", 1996, 222, 30),
                 caja("2 DNGS", 228, 307), caja("• Ajustar perfil", 1378, 306), caja("Entrenar Perfil", 3182, 308, 106)]
        iw._close_uploads = lambda s_: None
        iw._find_row = lambda s_, project, tries=4: (lista[5], lista)
        clics = []

        class Abierto(Exception):
            pass

        def espera(*a, **k):
            raise Abierto()
        g = SimpleNamespace(rect=(-9, -9, 3458, 1458), log=lambda m: None, wait=espera,
                            click_box=lambda b, after=0: clics.append((round(b["x"] + b["w"] / 2), round(b["y"] + b["h"] / 2))))
        g.inside = lambda b, r: iw.Screen.inside(g, b, r)
        try:
            iw._open_download_dialog(g, Path("C:/e/25 nov 2026/Original/DNGs"), "25 nov 2026 n2")
        except Abierto:
            pass
        assert len(clics) == 1 and 3132 < clics[0][0] < 3352 and 215 < clics[0][1] < 245, clics   # dentro del botón
    finally:
        (iw.ws.windows, iw.ws.foreground, iw.ws.activate, iw.download_result, iw.core.without_imagen,
         iw.RETAP_AFTER, iw.PROMPT_WAIT, iw._find_row, iw._close_uploads) = guardado


@prueba("Bridge (Windows), botón azul «Exportar»: el OCR lo lee «capono» o «Expottor» (25-nov-2026, evento parado con "
        "las ediciones ya bajadas): vale un parecido y, si no, se pulsa por su sitio, justo encima de «Cancelar»", solo_win="Bridge de Windows")
def p72():
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    caja = lambda t, x, y, w, h: {"t": t, "x": x, "y": y, "w": w, "h": h}
    s = SimpleNamespace(rect=(1264, 351, 911, 737))               # el diálogo; el botón real: x 2025-2140, y 428-458
    s.inside = lambda b, r: iw.Screen.inside(s, b, r)
    dentro = lambda b: 2025 < b["x"] + b["w"] / 2 < 2140 and 428 < b["y"] + b["h"] / 2 < 458      # noqa: E731
    titulo, otro = caja("Exportar", 1290, 356, 55, 15), caja("Exportación", 1551, 456, 70, 14)
    s.ocr = lambda scale=1: [titulo, otro, caja("capono", 2032, 434, 114, 33), caja("Cancelar", 2059, 488, 55, 11)]
    assert dentro(iw._bridge_export_button(s, tries=1))                                    # por su sitio
    s.ocr = lambda scale=1: [titulo, otro, caja("Expottar", 2060, 437, 54, 12), caja("Cancelar", 2059, 488, 55, 11)]
    assert dentro(iw._bridge_export_button(s, tries=1))                                    # por parecido
    s.ocr = lambda scale=1: [titulo, otro]
    assert iw._bridge_export_button(s, tries=1) is None                                    # el título nunca vale


@prueba("Falta el preajuste de Retouch4me o de Luminar (25-nov-2026: «FIN OK» con 0 finales / sin Luminar): el evento "
        "se para con el aviso; si el programa no está instalado, el paso se sigue omitiendo")
def p73():
    from rawflow import pipeline as pl
    for why in ("no encuentro el preajuste «CINEMA» en Arams", "hay plugins de máscara instalados (Skin Mask / Eye "
                "Brilliance)", "no encuentro el preajuste «CINEMA AJUSTE» en Mis preajustes de Luminar"):
        assert not pl.not_installed(why), why
    for why in ("no encuentro Retouch4me Arams", "no encuentro Luminar Neo", "desactivado en pruebas", "solo en Windows"):
        assert pl.not_installed(why), why
    from types import SimpleNamespace                                 # _with_retries sin la ventana ni los hilos
    p = SimpleNamespace(_stop=False, RETRIES={4: 3}, retried=set(), detail=SimpleNamespace(emit=lambda *a: None),
                        _reset_app=lambda i: (_ for _ in ()).throw(AssertionError("no debe reintentar")),
                        _salvage=lambda i, e: (_ for _ in ()).throw(AssertionError("no debe apartar")))
    llamadas = []

    def paso():
        llamadas.append(1)
        raise pl.SetupMissing("Retouch4me: no encuentro el preajuste «CINEMA» en Arams.")
    try:
        pl.Pipeline._with_retries(p, 4, paso)
        raise AssertionError("debía parar el evento")
    except pl.SetupMissing:
        pass
    assert len(llamadas) == 1                                         # sin reintentos ni apartar fotos


@prueba("Selección IA en Windows, tomas al monte (25-nov-2026: 8 pasaron como buenas): toda la foto la misma textura "
        "de hierba y sin nadie → se aparta; el jardín con árboles, los caballos y las fotos con caras se quedan", solo_win="motor de selección con OpenCV")
def p74():
    import numpy as np
    from rawflow import seleccion as sel, seleccion_win as sw
    rng = np.random.default_rng(1)
    hierba = np.clip(np.dstack([rng.normal(40, 15, (400, 600)), rng.normal(130, 25, (400, 600)),
                                rng.normal(60, 15, (400, 600))]), 0, 255).astype(np.uint8)       # BGR verde con textura
    g = sw.ground_stats(hierba)
    assert g["igual"] >= sel.GROUND_SAME and g["verde"] >= sel.GROUND_GREEN, g
    jardin = hierba.copy()
    jardin[:200] = (200, 170, 120)                                                    # media foto de cielo/árboles
    assert sw.ground_stats(jardin)["igual"] < sel.GROUND_SAME
    base = {"lum": 70, "negro": 1, "quemado": 0, "desv": 30, "nit": 500, "caras": [], "personas": 0}
    assert "monte" in sel._accidental({**base, **g})
    assert not sel._accidental({**base, **sw.ground_stats(jardin)})
    assert not sel._accidental({**base, **g, "caras": [{"x": 0.4}], "personas": 1})
    assert not sel._accidental({**base, "igual": 0.9, "verde": 0.0})                 # tela con textura (no hierba)
    assert sel._accidental({**base, "igual": 0.9, "verde": 0.0, "desv": 12})          # pared lisa
    assert sel.kind(sel._accidental({**base, **g})) == "piso"


@prueba("Presentación (26-nov-2026): siempre 3 s por foto y los dos videos, «Presentación horizontal.mp4» y "
        "«Presentación vertical.mp4», aunque en CineSlide se dejara otra cosa")
def p75():
    import re
    from rawflow import pipeline as pl
    src = (Path(pl.__file__).with_name("cineslide_run.py")).read_text(encoding="utf-8")
    assert re.search(r"SEGUNDOS_POR_FOTO = 3\.0", src) and '"t_segundos_por_foto"' in src and "Los dos" in src
    assert pl.pres_name(Path("x/Presentación_horizontal.mp4"), 2) == "Presentación horizontal.mp4"
    assert pl.pres_name(Path("x/Presentación_vertical.mp4"), 2) == "Presentación vertical.mp4"
    assert pl.pres_name(Path("x/Presentación_vertical 2026-11-26 08.02.mp4"), 2) == "Presentación vertical.mp4"
    ev = td.fresh("p75")
    out, final = ev / pl.PRES_DIR, ev / pl.FINAL_DIR
    td.write(final / "1.jpg", JPG_IMAGEN)
    t = time.time() + 120
    v = td.write(out / "Presentación horizontal.mp4", b"MP4")
    os.utime(v, (t, t))
    assert not pl.presentation_current(out, final)                     # falta la vertical
    v = td.write(out / "Presentación vertical.mp4", b"MP4")
    os.utime(v, (t, t))
    assert pl.presentation_current(out, final)


@prueba("Selección IA en Windows, caras borrosas (26-nov-2026: «dejaste pasar fotos borrosas»): la nitidez de la cara "
        "se mide igual sea grande o pequeña, clara u oscura; la borrosa se aparta y la nítida (aunque oscura) se queda", solo_win="motor de selección con OpenCV")
def p76():
    import cv2
    import numpy as np
    from rawflow import seleccion as sel, seleccion_win as sw
    rng = np.random.default_rng(3)
    base = rng.integers(0, 255, (40, 40), dtype=np.uint8)
    nitida = cv2.cvtColor(cv2.resize(base, (300, 300), interpolation=cv2.INTER_NEAREST), cv2.COLOR_GRAY2BGR)
    oscura = (nitida * 0.25).astype(np.uint8)                          # poca luz y poco contraste: sigue nítida
    pequena = cv2.resize(nitida, (80, 80), interpolation=cv2.INTER_AREA)
    borrosa = cv2.GaussianBlur(nitida, (0, 0), 25)                     # ≈ 5 px de desenfoque en la cara a 64 px
    vals = {k: sw.face_sharpness(v) for k, v in (("nitida", nitida), ("oscura", oscura), ("pequena", pequena),
                                                ("borrosa", borrosa))}
    assert min(vals["nitida"], vals["oscura"], vals["pequena"]) > sel.BLUR_NORM > vals["borrosa"], vals
    cara = {"x": 0.4, "y": 0.3, "w": 0.1, "h": 0.1, "px": 150, "ojoI": 0.3, "ojoD": 0.3}
    fila = {"lum": 120, "quemado": 0, "caras": [{**cara, "nitn": vals["borrosa"]}]}
    assert "movida" in sel._defect(fila)
    fila["caras"].append({**cara, "x": 0.6, "nitn": vals["nitida"]})   # otra cara nítida: la foto vale
    assert "movida" not in sel._defect(fila)
    assert "movida" not in sel._defect({"lum": 120, "quemado": 0, "caras": [cara]})   # Mac: sin «nitn», no se juzga


@prueba("Luminar (26-nov-2026: el paso 6 no se hacía): el preajuste del usuario se llama «CINEMA», no «CINEMA AJUSTE»: "
        "vale cualquiera de los dos, y en la lista «CINEMA» no se confunde con «Cinematic»", solo_win="Luminar de Windows")
def p77():
    import json as _json
    from rawflow import luminar_win as lw
    guardado = (lw.DATA, lw.PRESET)
    base = td.fresh("p77")
    try:
        lw.DATA = base
        users = base / "Data" / "Presets" / "Users"
        assert lw.find_preset() is None
        td.write(users / "a.lnp" / "template.lmps", _json.dumps({"name": "Cinematic"}).encode())
        assert lw.find_preset() is None                                   # otro que empieza igual: no
        td.write(users / "b.lnp" / "template.lmps", _json.dumps({"name": "CINEMA"}).encode())
        assert lw.find_preset() == "CINEMA" and lw.preset_exists()
        td.write(users / "c.lnp" / "template.lmps", _json.dumps({"name": "CINEMA AJUSTE"}).encode())
        assert lw.find_preset() == "CINEMA AJUSTE"                        # si están los dos, el de siempre
    finally:
        lw.DATA, lw.PRESET = guardado
    assert lw._is_item("CINEMA", "CINEMA") and lw._is_item("Cinema", "CINEMA")
    assert not lw._is_item("Cinematic", "CINEMA") and not lw._is_item("CINEMA AJUSTE", "CINEMA")
    assert lw._is_item("CINEMA AJUS…", "CINEMA AJUSTE")


@prueba("Aviso «SACA LA USB» (26-nov-2026: «tiene que estar hasta que yo retire la USB… en grande»): grande, en el "
        "centro, y no se va solo mientras la USB siga conectada (ni aunque no se sepa cuál es)", solo_win="aviso de la USB de Windows")
def p78():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from rawflow import core, overlays as ov
    QApplication.instance() or QApplication([])
    assert core.drive_present("wait:")                                    # sin saber cuál: sigue hasta cerrarlo
    t = ov.EjectToast([{"name": "USB (E:)", "disk": "wait:"}])
    t.place()
    g = ov.QGuiApplication.primaryScreen().geometry()
    assert t.width() >= min(560, g.width()) and t.height() >= 260, (t.width(), t.height())   # grande
    assert abs((t.x() + t.width() / 2) - g.center().x()) <= 2                                 # centrado
    t._check()
    assert not t.done_t and t.watching()                                  # sigue: la USB sigue puesta
    # USB conocida: expulsada pero conectada (con o sin el «problema 47» de Windows) → sigue; desenchufada → se va
    puesta = {"v": (True, 0)}
    guardado = core.win_devnode
    try:
        core.win_devnode = lambda dev: puesta["v"]
        u = ov.EjectToast([{"name": "USB (E:)", "disk": "win:USBSTOR\\X"}])
        for estado in ((True, 0), (True, 47), (True, 21)):
            puesta["v"] = estado
            u._check()
            assert not u.done_t, estado
        puesta["v"] = (False, 0)
        u._check()
        assert u.done_t                                                   # «USB RETIRADA»
    finally:
        core.win_devnode = guardado
    w = ov.EjectToast([{"name": "USB (E:)", "disk": "wait:"}])
    w.popup()
    assert w.poll.isActive() or not w.watching() is False                 # Windows: vigila, no se va sola a los 9 s
    w.close()


@prueba("Memorias (26-nov-2026: «más rápido y con animación al encontrar una»): el recorrido da las mismas fotos con "
        "su tamaño y fecha, sin las carpetas de eventos ni la basura de macOS; la tarjeta anima al llegar y al contar")
def p79():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")             # (en el servidor de GitHub no hay pantalla)
    from PySide6.QtWidgets import QApplication
    from rawflow import widgets as wd
    QApplication.instance() or QApplication([])
    raiz = td.fresh("p79")
    td.write(raiz / "DCIM" / "100MSDCF" / "DSC0001.ARW", b"R" * 10)
    td.write(raiz / "DCIM" / "100MSDCF" / "._DSC0001.ARW", b"x")
    td.write(raiz / "DCIM" / "101MSDCF" / "DSC0002.ARW", b"R" * 20)
    td.write(raiz / "DCIM" / "101MSDCF" / "vacia.ARW", b"")
    td.write(raiz / "25 nov 2026" / "Original" / "DSC9.ARW", b"R")           # evento ya hecho: ni se toca
    td.write(raiz / "notas.txt", b"t")
    vistos = []
    fs = core.scan_drive(str(raiz), lambda v, f: vistos.append((v, f)), skip_events=True)
    assert sorted(Path(f.path).name for f in fs) == ["DSC0001.ARW", "DSC0002.ARW"], fs
    assert {f.size for f in fs} == {10, 20} and all(f.mtime > 0 for f in fs)
    assert vistos and vistos[-1][1] == 2
    from rawflow import theme as T
    guardado_rm = T.reduce_motion
    T.reduce_motion = lambda: False                                            # (en el Mac de GitHub está activo)
    try:
        _p79_tarjeta(wd, raiz)
    finally:
        T.reduce_motion = guardado_rm


def _p79_tarjeta(wd, raiz):
    c = wd.DriveCard(core.Drive(str(raiz), "USB", "exFAT", 100, 50, True))
    assert c._animating()                                                      # ondas al aparecer
    c._born -= 10
    c.set_done(2, 30, ["ARW"])
    assert c._done_t and c._animating()                                        # el número cuenta
    c._done_t -= 10
    c._tick()
    assert not c._timer.isActive()                                             # y luego, quieta (sin gastar)


@prueba("Memorias (26-nov-2026: «debe detectar SOLO memorias que tengan imágenes RAW»): una USB sin RAW no aparece "
        "(ni vuelve a aparecer) ni arranca el autoejecutar; una con RAW de cualquier cámara sí")
def p80():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from rawflow import app as ra
    base = td.fresh("p80")
    sin = base / "USB_DOCUMENTOS"
    td.write(sin / "trabajo.docx", b"d")
    td.write(sin / "fotos" / "playa.jpg", b"j")                            # JPEG: no es RAW
    con = base / "SD_CAMARA"
    td.write(con / "DCIM" / "100CANON" / "IMG_0001.CR3", b"R" * 50)
    w = ra.MainWindow()
    # (14-dic-2026) La SD de la prueba trae RAW: con «autoejecutar» encendido, su cuenta atrás (3 s) EMPEZABA UN EVENTO
    # DE VERDAD si una prueba posterior dejaba correr la interfaz unos segundos (las de animaciones de la 5.11): una
    # carpeta «14 dic 2026 N» en el Escritorio en cada pasada, el bloqueo de teclado y ratón, y al salir Python se caía
    # (0xC0000409, «QThread destruido en marcha»), y en GitHub la compilación de la 5.11 se quedó colgada. Aquí solo se
    # mira qué memorias se ven: la cuenta atrás no arranca, y la ventana se destruye al acabar.
    w._begin_countdown = lambda *a, **k: None
    w.watcher.stop()
    w.watcher.wait(10_000)                     # (4-dic-2026) y lo que ya avisó de las memorias REALES del equipo, fuera
    app.processEvents()                        # ANTES: en el Mac de GitHub llegaba tarde y borraba las de la prueba
    try:
        drives = [core.Drive(str(sin), "USB_DOCUMENTOS", "exFAT", 100, 10, True),
                  core.Drive(str(con), "SD_CAMARA", "exFAT", 100, 10, True)]
        w._drives_changed(drives)
        assert not w.cards                                                  # mientras se revisan, no se ve nada
        t0 = time.time()
        while (str(con) not in w.cards or str(sin) not in w.no_raw) and time.time() - t0 < 15:
            app.processEvents()
            time.sleep(0.02)
        assert list(w.cards) == [str(con)], list(w.cards)                   # solo la que trae RAW
        assert str(sin) in w.no_raw and str(sin) not in w.hidden
        w._drives_changed(drives)                                           # otra vuelta del vigilante: no reaparece
        assert list(w.cards) == [str(con)] and str(sin) not in w.hidden
        w._drives_changed(drives[1:])                                       # quitas la USB: se olvida
        assert str(sin) not in w.no_raw
        assert w.pipe is None or not w.pipe.isRunning(), "la prueba empezó un evento"
    finally:
        for s in list(w.scanners.values()):
            s.stop()
            s.wait(3000)
        w._stop_countdown()
        w.close()
        w.deleteLater()                        # (cerrada no basta: sus temporizadores seguían vivos)
        from PySide6.QtCore import QEvent
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        app.processEvents()


@prueba("Imagen (Windows), nombre del proyecto JUSTO antes de «Siguiente» (26-nov-2026, revisión del 25-nov): si "
        "Imagen lo pisó después de comprobarlo se escribe otra vez; si sigue ahí, o no se ve el rótulo, no se toca nada",
        solo_win="Imagen de Windows")
def p81():
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    caja = lambda t, x, y, w=120, h=15: {"t": t, "x": x, "y": y, "w": w, "h": h}
    nombre, rot = "25 nov 2026 n2", caja("Nombra tu proyecto", 1146, 611, 144)
    hecho, logs, pantalla = [], [], {}
    s = SimpleNamespace(rect=(920, 250, 1600, 940), should_stop=lambda: False, log=logs.append,
                        keys=lambda c: hecho.append(("teclas", c)), click=lambda x, y: hecho.append(("clic suelto",)),
                        click_box=lambda b, after=0: hecho.append(("clic en", b["t"])),
                        type=lambda t: (hecho.append(("escribe", t)), pantalla.__setitem__("dentro", t))[0])
    s.find = lambda text, exact=False, boxes=None, region=None: iw.Screen.find(s, text, exact, boxes, region)
    s.ocr = lambda scale=1: ([rot] if pantalla["rotulo"] else []) + [caja(pantalla["dentro"], 1175, 646)]
    espera = iw.NAME_STAY
    try:
        iw.NAME_STAY = 0.0
        pantalla.update(rotulo=True, dentro=nombre)                 # sigue ahí: nada
        iw._name_still_there(s, rot, nombre)
        assert hecho == [], hecho
        pantalla.update(rotulo=True, dentro="2 DNGs 0517")          # Imagen lo pisó: se escribe otra vez
        iw._name_still_there(s, rot, nombre)
        assert hecho == [("clic en", "2 DNGs 0517"), ("teclas", "ctrl+a"), ("escribe", nombre)], hecho
        hecho.clear()
        pantalla.update(rotulo=False, dentro="2 DNGs 0517")         # sin rótulo: no se sabe dónde está la casilla
        iw._name_still_there(s, rot, nombre)
        assert hecho == [] and any("no leo" in m for m in logs), (hecho, logs)
    finally:
        iw.NAME_STAY = espera


@prueba("Imagen (Windows), botón «Descargar ediciones» que no arranca (26-nov-2026, revisión): se vuelve a pulsar "
        "aunque algunos DNG ya trajeran ediciones (se compara con los que faltaban al empezar), se busca a tamaño real "
        "y ×2 por turnos, y tras las pulsaciones de más se para YA con un aviso claro", solo_win="Imagen de Windows")
def p82():
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    from rawflow.imagen_ui import UIError
    caja = lambda t, x, y, w=120, h=14: {"t": t, "x": x, "y": y, "w": w, "h": h}
    dialogo = [caja("Descargar ediciones", 1354, 578, 200, 18), caja("¿Tus fotos siguen aquí?", 1353, 630, 170),
               caja("Explorar", 2016, 681, 61, 12), caja("Desca", 1910, 847, 45, 12), caja("ar ediciones", 1971, 846, 90, 12)]
    guardado = (iw.download_result, iw.core.without_imagen, iw.RETAP_AFTER, iw.RETAP_MAX, iw.PROMPT_WAIT, iw.diag)
    dngs = [Path("a.dng"), Path("b.dng")]
    try:
        iw.RETAP_AFTER, iw.RETAP_MAX, iw.PROMPT_WAIT, iw.diag = 0.0, 2, 0.0, lambda *a, **k: None
        hecho, escalas = [], []

        def falso(ocr):
            f = SimpleNamespace(rect=(0, 0, 3440, 1440), should_stop=lambda: False, log=lambda m: None,
                                click_box=lambda b, after=0: hecho.append((b["t"], b["y"])))
            f.ocr = ocr
            f.find = lambda text, exact=False, boxes=None, region=None: iw.Screen.find(f, text, exact, boxes, region)
            return f
        # 1) «a» ya traía ediciones de antes (falta solo «b»): antes NUNCA se volvía a pulsar
        iw.core.without_imagen = lambda d: [Path("b.dng")] if Path("b.dng") in list(d) else []
        iw.download_result = lambda mark, d: ("SUCCESS", 2, 2, "") if hecho else None
        res = iw._await_download(falso(lambda scale=1: list(dialogo)), Path("C:/e/Original/DNGs"), (Path("x.log"), 0), dngs)
        assert res[0] == "SUCCESS" and len(hecho) == 1, (res, hecho)
        # 2) el botón solo se lee ampliado ×2: antes la escala no cambiaba si no se pulsaba
        hecho.clear()
        iw.core.without_imagen = lambda d: list(d)

        def solo_x2(scale=1):
            escalas.append(scale)
            return list(dialogo) if scale == 2 else []
        t0 = time.time()
        res = iw._await_download(falso(solo_x2), Path("C:/e/Original/DNGs"), (Path("x.log"), 0), dngs)
        assert res[0] == "SUCCESS" and len(hecho) == 1 and 2 in escalas and time.time() - t0 < 15, (res, hecho, escalas)
        # 3) nunca arranca: RETAP_MAX pulsaciones de más y se da por fallido AL MOMENTO (no los 5 min del límite),
        #    devolviendo el fallo para que _download_edits haga sus reintentos (revisión 26-nov-2026: con UIError se
        #    los saltaba)
        hecho.clear()
        iw.download_result = lambda mark, d: None
        t0 = time.time()
        res = iw._await_download(falso(lambda scale=1: list(dialogo)), Path("C:/e/Original/DNGs"), (Path("x.log"), 0), dngs)
        assert res and res[0] == "NO_ARRANCA" and "Descargar ediciones" in res[1], res
        assert len(hecho) == 2 and time.time() - t0 < 20, (hecho, time.time() - t0)
    finally:
        iw.download_result, iw.core.without_imagen, iw.RETAP_AFTER, iw.RETAP_MAX, iw.PROMPT_WAIT, iw.diag = guardado


@prueba("Imagen/Bridge (Windows), ventana delante (26-nov-2026, revisión): si Windows no la deja delante se prueba "
        "una vez más y luego UIError (nada de clics a ciegas en otra ventana); y si algo la sigue tapando, queda dicho",
        solo_win="Imagen de Windows")
def p83():
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    from rawflow.imagen_ui import UIError
    guardado = (iw.ws.windows, iw.ws.foreground, iw.ws.activate, iw.ws.click, iw.ws.user32, iw.diag)
    imagen = {"hwnd": 7, "title": "Imagen AI", "rect": (0, 0, 1920, 1040), "min": False, "exe": "ImagenAI.exe", "pid": 1}
    tapa = {"hwnd": 9, "title": "Claude", "rect": (100, 100, 800, 600), "min": False, "exe": "claude.exe", "pid": 2}
    try:
        delante, activadas, clics, minimizadas, logs = ["claude.exe"], [], [], [], []
        iw.ws.windows = lambda title_part="", exe="": [w for w in (tapa, imagen) if not exe or w["exe"] == exe]
        iw.ws.foreground = lambda: {"hwnd": 1, "title": "", "exe": delante[0]}
        iw.ws.activate = lambda hwnd, maximize=True, primary=False: activadas.append(hwnd) or delante[0] == "ImagenAI.exe"
        iw.ws.click = lambda x, y, n=1, restore=True: clics.append((x, y))
        iw.ws.user32 = SimpleNamespace(ShowWindow=lambda h, c: minimizadas.append(h))   # «Claude» no se deja
        iw.diag = lambda *a, **k: None
        s = iw.Screen(logs.append)
        assert s._uncover() is False and minimizadas == [9] and any("sigue tapando" in m for m in logs), logs
        try:
            s.front(force=True)
            raise AssertionError("debía parar con UIError")
        except UIError as e:
            assert "a ciegas" in str(e), e
        assert activadas == [7, 7], activadas                       # una vez más, y no más
        try:
            s.click(10, 10)                                         # ocr() se traga el fallo: el clic NO va a ciegas
            raise AssertionError("debía parar con UIError")
        except UIError:
            pass
        assert clics == [], clics
        iw.ws.activate = lambda hwnd, maximize=True, primary=False: (activadas.append(hwnd), delante.__setitem__(0, "ImagenAI.exe"))[0] or True
        s.click(10, 10)                                             # ya queda delante: el clic va
        assert clics == [(10, 10)] and s._blind is False, clics
    finally:
        iw.ws.windows, iw.ws.foreground, iw.ws.activate, iw.ws.click, iw.ws.user32, iw.diag = guardado


@prueba("Bridge (Windows), diálogo de exportación (26-nov-2026, revisión): «N seleccionados» se lee de la barra de "
        "estado; «Formato de imagen» plegado se despliega; la calidad JPEG vale solo con DOS lecturas iguales (tamaño "
        "real y ×2, desplazada)", solo_win="Bridge de Windows")
def p84():
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    caja = lambda t, x, y, w=60, h=12: {"t": t, "x": x, "y": y, "w": w, "h": h}
    assert iw._bridge_selected([caja("Contenido", 0, 0), caja("120 elementos, 120 seleccionados - 2,81 GB", 0, 900)]) == 120
    assert iw._bridge_selected([caja("1.234 elementos, 1 seleccionado - 25 MB", 0, 900)]) == 1
    assert iw._bridge_selected([caja("2 items, 2 selected - 50 MB", 0, 900)]) == 2
    assert iw._bridge_selected([caja("Invertir selección", 0, 0), caja("120 elementos", 0, 900)]) == 0   # 7-dic: sin «seleccionados» = ninguna (prueba real)
    assert iw._bridge_selected([caja("Invertir selección", 0, 0), caja("Exportar", 0, 900)]) is None

    s = SimpleNamespace(rect=(0, 0, 900, 700), log=lambda m: None)
    s.find = lambda text, exact=False, boxes=None, region=None: iw.Screen.find(s, text, exact, boxes, region)
    clics, plegado = [], [True]
    s.click = lambda x, y, n=1: (clics.append((x, y)), plegado.__setitem__(0, False))
    s.ocr = lambda scale=1: [caja("Formato de imagen", 300, 200, 120)] + (
        [] if plegado[0] else [caja("Formato", 320, 230), caja("Calidad de imagen", 320, 280, 100)])
    iw._bridge_unfold_format(s)
    assert clics == [(300 - 1.8 * 12, 206)], clics
    iw._bridge_unfold_format(s)                                     # desplegado: no se toca
    assert len(clics) == 1

    def lecturas(valores):
        escalas = []

        def ocr(scale=1):
            v = valores[min(len(escalas), len(valores) - 1)]
            escalas.append(scale)
            d = 30 if scale == 2 else 0                             # ×2: las cajas salen desplazadas
            return [caja("Calidad de imagen", 320, 280 + d, 100), caja(v, 330, 300 + d, 20), caja("Máxima", 380, 300 + d)]
        s.ocr = ocr
        return escalas
    esc = lecturas(["12", "12"])
    num, top = iw._bridge_quality(s)
    assert num["t"] == "12" and num["y"] == 300 and top and esc == [1, 2], (num, top, esc)   # la caja a tamaño real
    esc = lecturas(["12", "2", "12", "2"])                          # nunca dos iguales: no se da por buena
    num, top = iw._bridge_quality(s)
    assert num is not None and top is False and esc == [1, 2, 1, 2], (num, top, esc)


@prueba("Bridge (Windows), exportación a medias (26-nov-2026, revisión): los JPEG ya exportados se quedan (los "
        "cortados se borran) y Bridge exporta solo los que faltan, desde una carpeta con enlaces que luego se borra",
        solo_win="Bridge de Windows")
def p85():
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    base = td.fresh("p85")
    dng, out = base / "2 DNGs", base / "3 Imagen AI"
    for n in ("a", "b", "c-DxO_DeepPRIME XD3", "d"):
        td.write(dng / f"{n}.dng", DNG_IMAGEN)
    bueno = b"\xff\xd8" + b"J" * 2000 + b"\xff\xd9"
    td.write(out / "a.jpg", bueno)
    td.write(out / "b.jpg", b"\xff\xd8" + b"J" * 2000)               # cortado a medias: no vale
    td.write(out / "c-DxO_DeepPRIME XD3.jpg", bueno)                 # de un intento sin terminar, pero completo
    guardado = (iw._bridge_export_dir, iw.close_app)
    llamadas = []

    def exporta(s, d, o, expected, progress=lambda f: None):
        llamadas.append((d, expected, sorted(p.name for p in d.glob("*.dng"))))
        for p in d.glob("*.dng"):
            (o / (core.dng_base(p) + ".jpg")).write_bytes(bueno)
        return len(list(o.glob("*.jpg")))
    try:
        iw._bridge_export_dir, iw.close_app = exporta, lambda exe, wait=10: None
        s = SimpleNamespace(log=lambda m: None)
        a0 = (out / "a.jpg").stat().st_mtime_ns
        assert iw.bridge_export(s, dng, out, 4) == 4
        assert llamadas == [(dng / iw.MISSING_DIR, 2, ["b.dng", "d.dng"])], llamadas
        assert not (dng / iw.MISSING_DIR).exists() and (out / "a.jpg").stat().st_mtime_ns == a0
        assert sorted(p.name for p in out.glob("*.jpg")) == ["a.jpg", "b.jpg", "c.jpg", "d.jpg"]
        assert iw.bridge_export(s, dng, out, 4) == 4 and len(llamadas) == 1          # todo hecho: ni se abre Bridge
        for p in out.glob("*.jpg"):
            p.unlink()
        assert iw.bridge_export(s, dng, out, 4) == 4 and llamadas[-1][:2] == (dng, 4)   # nada hecho: la carpeta tal cual
    finally:
        iw._bridge_export_dir, iw.close_app = guardado


@prueba("Bridge (Windows), la carpeta de las que faltan (9-dic-2026, boda de 299 fotos): en el monitor de 1080p el "
        "OCR lee «RawFIow» (I por l) y la reexportación de 1 foto fallaba 4 veces con «Bridge no muestra los DNG»",
        solo_win="Bridge de Windows")
def p85b():
    from rawflow import imagen_win as iw
    # lo que leyó de verdad el Bridge del evento
    leido = [{"t": "RawFIow faltan en Bridge - Adobe Bridge"}, {"t": "RawFIow faltan en Bridge"}, {"t": "DNGs"},
             {"t": "RawFIow_ en Bridge"}, {"t": "Boda -5 dic 2026"}, {"t": "I Original"}]
    assert len(iw._bridge_here(leido, iw.MISSING_DIR)) == 2
    assert len(iw._bridge_here(leido, "DNGs")) == 1                                  # la exportación entera, igual
    assert not iw._bridge_here([{"t": "DNGs"}, {"t": "Boda -5 dic 2026"}], iw.MISSING_DIR)   # en la carpeta grande, no
    assert iw._bridge_here([{"t": "RawfIow fa1tan en Br1dge"}], iw.MISSING_DIR)


@prueba("Apagar monitores (9-dic-2026, «deben estar apagados hasta que yo toque Enter»): las capturas ya no los "
        "encienden; un clic de RawFlow o mover el ratón los despierta y se apagan otra vez a los 300 ms; al acabar el "
        "evento (bien o con error) siguen apagados; solo una captura vacía los enciende un instante",
        solo_win="monitores de Windows")
def p85c():
    from rawflow import winscreen as ws
    from rawflow import runscreen
    guardado = (ws._monitors_power_off, ws._monitors_wake, ws._capture_hiding_ours, ws.MON_MODE[0],
                ws._MON_DARK[0], ws._MON_OFF_T[0], ws.monitors_on)
    hechos = []
    try:
        # cuentas de GetTickCount (también al dar la vuelta a los 49 días)
        for base in (1_000_000, 0xFFFFFF00):
            ws._MON_OFF_T[0] = base
            t = lambda ms: (base + ms) & 0xFFFFFFFF                            # noqa: E731
            assert not ws._woken_since_off(t(1000), t(0))       # ninguna entrada después de apagar: nada
            assert not ws._woken_since_off(t(1000), t(-50))     # la entrada fue ANTES de apagar
            assert ws._woken_since_off(t(400), t(200))          # un clic de RawFlow después: otra vez apagar
            assert not ws._woken_since_off(t(200), t(100))      # aún no pasaron 300 ms del último apagado
        # capturar no enciende nada (con los monitores «apagados» por el modo)
        ws._monitors_power_off = lambda: hechos.append("off")
        ws._monitors_wake = lambda: hechos.append("on")
        normal = (0, 0, 400, 300, bytes(range(256)) * (400 * 300 * 4 // 256))
        vacia = (0, 0, 400, 300, b"\x00\x00\x00\xff" * (400 * 300))
        ws.MON_MODE[0], ws._MON_DARK[0] = True, True
        ws._capture_hiding_ours = lambda r, sc: normal
        assert ws.capture((0, 0, 400, 300)) is normal and hechos == []
        # captura vacía: se encienden un instante, se repite y se apagan
        tomas = [vacia, normal]
        ws._capture_hiding_ours = lambda r, sc: tomas.pop(0)
        assert ws.capture((0, 0, 400, 300)) is normal and hechos == ["on", "off"]
        assert not ws._blank((0, 0, 20, 10, b"\x00\x00\x00\xff" * 200))   # un trozo pequeño liso es normal
        # el evento acaba (bien o con error): no se encienden
        hechos.clear()
        ws.monitors_on = lambda: hechos.append("monitors_on")
        runscreen.MonitorsButton.close_all(type("B", (), {"hide": lambda self: hechos.append("hide")})())
        assert hechos == ["hide"], hechos
    finally:
        (ws._monitors_power_off, ws._monitors_wake, ws._capture_hiding_ours, ws.MON_MODE[0], ws._MON_DARK[0],
         ws._MON_OFF_T[0], ws.monitors_on) = guardado


@prueba("Retouch4me frenado o caído (9-dic-2026, boda de 299 fotos: de 35 s a 177 s por foto en 1 h 37 min y luego "
        "267 fallos seguidos): RawFlow reinicia el motor en cuanto lo nota y sigue con las que faltan, sin gastar "
        "intentos del paso; un ritmo lento desde el principio o una foto rota sueltos no lo reinician")
def p85d():
    import json
    import queue as q_
    from types import SimpleNamespace
    from rawflow import retouch_engine as re_
    base = td.fresh("p85d")
    src, dest = base / "Imagen AI", base / "Retouch4me"
    for i in range(14):
        td.write(src / f"F{i:02d}.jpg", b"J" * 2000)
    reloj = [0.0]
    guion = []                    # por cada arranque del motor: lista de ("ok"|"err", segundos) por foto

    class Cola:
        def __init__(self):
            self.cosas = []

        def put(self, x):
            self.cosas.append(x)

        def get(self, timeout=None):
            if not self.cosas:
                raise q_.Empty
            w, linea, t, out = self.cosas.pop(0)
            reloj[0] += t
            if out:
                Path(out).write_bytes(b"R" * 200_000)        # la foto retocada aparece al decir OK
            return w, linea

    class Proc:
        def poll(self):
            return 0

        def kill(self):
            pass

        def wait(self, timeout=None):
            return 0
    arranques = []

    def motor(w, job_file, env0, lines):
        job = json.loads(Path(job_file).read_text(encoding="utf-8"))
        plan_ = guion[len(arranques)] if len(arranques) < len(guion) else []
        arranques.append(len(job["items"]))
        lines.put((w, "READY", 0, None))
        for j, it in enumerate(job["items"]):
            kind, secs = plan_[j] if j < len(plan_) else ("ok", 20)
            if kind == "hueco":                              # (4.99) un rato sin noticias del motor, y la foto bien
                lines.put((w, "", secs, None))
                kind, secs = "ok", 20
            lines.put((w, f"START {j}", 0, None))
            if kind == "cut":                                # (10-dic-2026) se corta sin aviso (driver de la tarjeta)
                lines.put((w, None, 0, None))
                return Proc()
            lines.put((w, f"OK {j}" if kind == "ok" else f"ERR {j} x cannot create a Filter Instance", secs,
                       it["out"] if kind == "ok" else None))
        lines.put((w, "END", 0, None))
        lines.put((w, None, 0, None))
        return Proc()

    def correr(g):
        guion[:] = g
        arranques.clear()
        import shutil
        shutil.rmtree(dest, ignore_errors=True)
        re_._HEALTHY.clear()                                  # cada caso, un evento nuevo
        log = []
        n = re_.retouch(src, dest, log.append)
        return n, list(arranques), log
    dormido = []
    viejo = {k: getattr(re_, k) for k in ("_start_worker", "plan", "warm_wait", "processes", "WORK", "queue", "time",
                                          "_gpu_reset_recent", "gpu_hogs", "gpu_warning", "_resolve_cmdlines",
                                          "_kill_pid")}
    re_._resolve_cmdlines, re_._kill_pid = (lambda: []), (lambda p: None)   # nunca el DaVinci de verdad
    try:
        re_._start_worker, re_.plan, re_.warm_wait = motor, lambda p=None: [{"id": "Heal"}], lambda log=None: None
        re_.processes, re_.WORK = (lambda n: 1), base / "trabajo"
        re_.queue = SimpleNamespace(Queue=Cola, Empty=q_.Empty)
        re_.time = SimpleNamespace(monotonic=lambda: reloj[0], sleep=dormido.append)
        # se frena (como la boda): 35 s y luego 180 s → se reinicia tras la 9.ª y las 5 que faltan las hace otro motor
        n, arr, log = correr([[("ok", 35)] * 7 + [("ok", 180)] * 7])
        assert n == 14 and arr == [14, 5], (n, arr)
        assert any("se frenó" in m and "(1 de 3)" in m for m in log), log
        # (4.99) cada reinicio deja una línea de diagnóstico y su .zip; al final, un resumen con las causas y la más lenta
        from rawflow import core as core_
        diag = [m for m in log if m.strip().startswith("Diagnóstico:")]
        assert len(diag) == 1 and "motor 1" in diag[0] and "-retouch4me.zip" in diag[0], log
        zips = sorted(core_.diag_dir().glob("*-retouch4me.zip"))
        assert zips and "Motivo: El motor se frenó" in zips[-1].with_suffix(".txt").read_text(encoding="utf-8")
        res = [m for m in log if m.startswith("Retouch4me: resumen")]
        assert len(res) == 1 and "14 fotos" in res[0] and "1 reinicio (se frenó)" in res[0] and "la más lenta: F" in \
            res[0], res
        # se cae (5 fallos seguidos): reinicio enseguida, sin fallar las 11 que quedaban
        n, arr, log = correr([[("ok", 20)] * 3 + [("err", 1)] * 11])
        assert n == 14 and arr == [14, 11], (n, arr)
        assert any("se cayó" in m for m in log) and sum("no pudo con" in m for m in log) == 5, log
        # lento desde el principio (la tarjeta va justa): NO se reinicia; una foto rota suelta tampoco
        n, arr, log = correr([[("ok", 90)] * 14])
        assert n == 14 and arr == [14], arr
        assert any(m.startswith("Retouch4me: resumen") and "sin reinicios" in m for m in log), log
        assert not any("Diagnóstico:" in m for m in log), log
        try:
            correr([[("ok", 20)] * 5 + [("err", 1)] + [("ok", 20)] * 8])
            raise AssertionError("una foto sin retocar tiene que dar error (el paso la reintenta)")
        except re_._Restart:
            raise AssertionError("una foto rota suelta no es un motor caído")
        except RuntimeError as e:
            assert "1 fotos sin retocar" in str(e) and arranques == [14], (e, arranques)
        # (10-dic-2026) se corta a mitad de foto tras 8 bien (reinicio del driver): otro motor al momento, sin gastar
        # reinicio ni intento del paso
        n, arr, log = correr([[("ok", 20)] * 8 + [("cut", 1)]])
        assert n == 14 and arr == [14, 6], (n, arr)
        assert any("se cortaron" in m for m in log) and not any("de 3)" in m for m in log), log
        # (4.99) se fue sin «EXIT»: lo cerró su parte nativa, y el diagnóstico dice en qué foto estaba
        assert any("sin despedirse" in m for m in log), log
        assert any(m.strip().startswith("Diagnóstico:") and "F08.jpg" in m for m in log), log
        # cortes seguidos, cada uno tras ≥ 5 bien: todos gratis
        n, arr, log = correr([[("ok", 20)] * 5 + [("cut", 1)], [("ok", 20)] * 5 + [("cut", 1)]])
        assert n == 14 and arr == [14, 9, 4], (n, arr)
        # 15-dic-2026 (boda de 282, motores cortados con 164 hechas): la barra iba con las fotos del TRAMO (18 de 118 =
        # 15 %) y la cuenta con las del evento (182 de 282). Ahora las dos con las del evento: tras cada corte la barra
        # NO vuelve a 0 y «EN MARCHA» sigue la cuenta (5 de 14, no 0 de 9)
        import shutil
        from rawflow import live as live_
        fr, vistos = [], []
        guion[:] = [[("ok", 20)] * 5 + [("cut", 1)], [("ok", 20)] * 5 + [("cut", 1)]]
        arranques.clear()
        shutil.rmtree(dest, ignore_errors=True)
        re_._HEALTHY.clear()

        def barra(f):
            fr.append(f)
            vistos.append(dict(live_.lanes()).get("ret", ""))
        assert re_.retouch(src, dest, lambda m: None, progress=barra) == 14
        bajadas = [(a, b) for a, b in zip(fr, fr[1:]) if b < a - 1 / 14 - 1e-9]
        assert not bajadas and abs(fr[-1] - 1.0) < 1e-9, (bajadas, fr)
        assert all(" de 14 fotos" in v for v in vistos if v) and "5 de 14 fotos" in vistos[6], vistos   # tras el corte
        assert "14 de 14 fotos" in dict(live_.lanes()).get("ret", ""), live_.lanes()
        # (10-dic-2026) atascado: una foto 5000 s (los motores seguían mandando PROG): se corta a los 10 min y sigue
        n, arr, log = correr([[("ok", 20)] * 6 + [("ok", 5000)]])
        assert n == 14 and arr == [14, 7], (n, arr)
        assert any("sin acabar ninguna foto" in m for m in log) and not any("de 3)" in m for m in log), log
        # se corta tras solo 2: eso sí cuenta como reinicio
        n, arr, log = correr([[("ok", 20)] * 2 + [("cut", 1)]])
        assert n == 14 and arr == [14, 12] and any("se cortaron" in m and "(1 de 3)" in m for m in log), (arr, log)
        assert re_._slowed([40, 30, 32, 31, 35, 33, 30, 34]) is None
        assert re_._slowed([40, 30, 32, 31, 35, 33, 120, 130]) == (32, 120)
        # (4.99, «Boda - 9 dic 2026»: tras el reinicio del driver los motores nuevos nacieron a 191 s por foto en vez de
        # 61 y nadie lo vio en 2 h 55 min) el ritmo sano del evento se recuerda: el arranque nuevo que va 4 veces más
        # lento se reinicia a la 4.ª foto, aunque ese arranque «empezara» ya lento
        assert re_._slowed([80, 80, 80, 80], ref=20) == (20, 80)
        assert re_._slowed([80, 80, 80], ref=20) is None and re_._slowed([25, 22, 24, 26], ref=20) is None
        n, arr, log = correr([[("ok", 20)] * 8 + [("cut", 1)], [("ok", 80)] * 6])
        assert n == 14 and arr == [14, 6, 2], (n, arr)
        assert any("se frenó" in m and "(1 de 3)" in m for m in log), log
        # sin el ritmo de antes (evento nuevo), un motor lento desde el principio sigue sin reiniciarse
        n, arr, log = correr([[("ok", 80)] * 14])
        assert n == 14 and arr == [14], arr
        # tras un reinicio del driver, 30 s de espera antes de arrancar los motores (y nada de esperar si no lo hubo)
        re_._gpu_reset_recent = lambda window_s=180: True
        dormido.clear()
        n, arr, log = correr([[("ok", 20)] * 8 + [("cut", 1)]])
        assert n == 14 and arr == [14, 6] and len(dormido) == 30, (arr, len(dormido))
        assert any("driver" in m for m in log) and any("Espero 30 s" in m for m in log), log
        re_._gpu_reset_recent = lambda window_s=180: False
        dormido.clear()
        n, arr, log = correr([[("ok", 20)] * 8 + [("cut", 1)]])
        assert not dormido and not any("Espero" in m for m in log), log
        # DaVinci Resolve abierto A MITAD del paso: se avisa una vez (antes solo se miraba al arrancar)
        import os as os_
        llamadas = [0]

        def hogs_():                                             # al arrancar no está; luego sí
            llamadas[0] += 1
            return [] if llamadas[0] == 1 else [("DaVinci Resolve", 9000.0)]
        re_.gpu_warning = lambda: ""
        guion_ = [("ok", 20)] * 3 + [("hueco", 200)] + [("ok", 20)] * 4 + [("hueco", 200)] + [("ok", 20)] * 5
        os_.environ["RAWFLOW_SIN_APPS"] = "0"
        try:
            re_.gpu_hogs = lambda: []
            n, arr, log = correr([guion_])
            assert n == 14 and not any("se abrió" in m for m in log), log    # no se abrió nada: ningún aviso
            re_.gpu_hogs = hogs_
            n, arr, log = correr([guion_])
            avisos = [m for m in log if "DaVinci Resolve se abrió" in m]
            assert n == 14 and arr == [14] and len(avisos) == 1, log        # un aviso, y sin cortar el paso
            # 15-dic-2026: el aviso va DETRÁS de la cuenta en «EN MARCHA»; antes la tapaba y la pantalla se inventaba
            # la cuenta con la barra («20 / 282» con 176 hechas)
            ret = dict(live_.lanes()).get("ret", "")
            assert "14 de 14 fotos" in ret and "DaVinci Resolve abierto" in ret, ret
            # (5.19) DaVinci CON ventana (lo usas tú): solo se avisa, nunca se cierra
            matados = []
            re_._kill_pid = matados.append
            re_._resolve_cmdlines = lambda: [(7, '"C:\\Program Files\\Blackmagic Design\\DaVinci Resolve\\Resolve.exe"')]
            llamadas[0] = 0
            n, arr, log = correr([guion_])
            assert n == 14 and not matados and not any("Cerré DaVinci" in m for m in log), (matados, log)
            assert len([m for m in log if "DaVinci Resolve se abrió" in m]) == 1, log
            # (5.19, boda 12-dic) DaVinci SIN ventana («-nogui», lo abrió un script) a mitad del paso: se cierra solo,
            # en la siguiente mirada (cada 20 s), sin aviso de «va más lento» y sin cortar el paso
            nogui = '"C:\\Program Files\\Blackmagic Design\\DaVinci Resolve\\Resolve.exe" -nogui'
            est = {"n": 0, "vivo": True}

            def cmd_():
                est["n"] += 1
                return [(4242, nogui)] if est["n"] > 1 and est["vivo"] else []

            def matar_(p):
                matados.append(p)
                est["vivo"] = False
            re_._resolve_cmdlines, re_._kill_pid = cmd_, matar_
            re_.gpu_hogs = lambda: [("DaVinci Resolve", 9000.0)] if est["vivo"] and est["n"] > 1 else []
            n, arr, log = correr([guion_])
            assert n == 14 and arr == [14] and matados == [4242], (n, arr, matados)
            assert len([m for m in log if "Cerré DaVinci Resolve" in m]) == 1, log
            assert not any("se abrió" in m for m in log), log
            assert "DaVinci" not in dict(live_.lanes()).get("ret", ""), live_.lanes()
            # y si ya estaba abierto sin ventana al empezar: se cierra ANTES de elegir cuántos motores caben
            matados.clear()
            est.update(n=1, vivo=True)
            antes = []
            re_.processes = lambda n_: (antes.append(list(matados)), 1)[1]
            n, arr, log = correr([[("ok", 20)] * 14])
            assert n == 14 and matados == [4242] and antes == [[4242]], (matados, antes)
            assert re_._headless(nogui) and not re_._headless('"C:\\x\\Resolve.exe" -noguiX')
        finally:
            os_.environ["RAWFLOW_SIN_APPS"] = "1"
    finally:
        for k, v in viejo.items():
            setattr(re_, k, v)


@prueba("(15-dic-2026, boda de 282 fotos) Pantalla de proceso: una cuenta real del paso («176 de 282 fotos») gana "
        "siempre a la deducida de la barra; un aviso o un diagnóstico («2.0 de 15.9 GB») no la cambian")
def p85e():
    from rawflow import live, runscreen
    R = runscreen.RunScreen
    F = type("F", (), {k: R.__dict__[k] for k in ("_count", "_count_now", "_int", "LANES", "_COUNT", "_NOT_COUNT",
                                                   "_FRAC_NOT_PHOTOS", "_BATCH", "_PHOTOS")})
    s = F()
    s.steps = [("Retouch4me", "")]
    s.changed, s._last_count = [100.0], (None, None)
    s.detail, s.detail_t, s.status, s.status_t = "", 0.0, "Retouch4me retocando 282 fotos con CINEMA…", 101.0
    s.step_frac = 0.07                                   # la barra del tramo nuevo (antes: 18 de 118)
    live.reset()
    try:
        live.set("ret", "176 de 282 fotos  ·  17 s por foto (3 a la vez)  ·  CINEMA")
        assert s._count(0) == ("176", "/ 282"), s._count(0)
        live.set("ret", "DaVinci Resolve se abrió y usa la tarjeta gráfica: Retouch4me irá más lento")   # (la 5.17)
        s.detail, s.detail_t = "⚠ DaVinci Resolve se abrió y usa la tarjeta gráfica…", 102.0
        assert s._count(0) == ("176", "/ 282"), s._count(0)          # antes: («20», «/ 282»), sacado de la barra
        s.detail = "   Diagnóstico: motor 1 a mitad de IMG_1738.jpg; tarjeta uso 6 % · 2.0 de 15.9 GB · 44.96 °C"
        assert s._count(0) == ("176", "/ 282"), s._count(0)
        live.set("ret", "177 de 282 fotos  ·  18 s por foto (3 a la vez)  ·  CINEMA  ·  ⚠ DaVinci Resolve abierto")
        assert s._count(0) == ("177", "/ 282"), s._count(0)
        s.changed, s._last_count = [200.0], (None, None)             # paso nuevo sin cuenta aún: sí se deduce
        live.clear()
        s.detail, s.status_t = "", 0.0
        s.status = "Luminar editando 300 fotos…"
        s.status_t = 201.0
        assert s._count(0) == ("21", "/ 300"), s._count(0)
    finally:
        live.reset()


@prueba("Luminar (Windows), «Guardar como» (26-nov-2026, revisión): el nombre escrito se reconoce sin mirar tildes ni "
        "mayúsculas", solo_win="Luminar de Windows")
def p86():
    from rawflow import luminar_win as lw
    caja = lambda t: {"t": t, "x": 0, "y": 0, "w": 100, "h": 12}
    p = Path("E:/Eventos/Boda José María/Boda José María.luminar")
    assert lw._name_typed(p, [caja("Nombre de archivo:"), caja("E:\\Eventos\\BODA JOSE MARIA.luminar")])
    assert lw._name_typed(p, [caja("boda josé maría")])
    assert not lw._name_typed(p, [caja("Nombre de archivo:"), caja("Catálogo sin título")])
    # 4-dic-2026 (prueba real): el OCR se come un espacio («Boda- 4 dic») o confunde l/I; y con la ruta larga el
    # campo solo enseña el final
    q = Path("C:/Users/x/Pictures/Catálogos Luminar RawFlow/Boda - 4 dic 2026 Prueba real.luminarneo")
    assert lw._name_typed(q, [caja("Luminar RawFIow\\Boda- 4 dic 2026 Prueba real.luminarneo")])
    assert lw._name_typed(q, [caja("…2026 Prueba reaI.luminarneo")])
    assert not lw._name_typed(q, [caja("Boda - 3 dic 2026 Otra.luminarneo")])
    # 10-dic-2026 («Boda - 9 dic 2026»): el campo se le pregunta a Windows; la ruta bien escrita, aunque medio campo
    # salga resaltado y el OCR lea «umlnarneo», vale. Lo leído es lo escrito, sin parecidos
    assert lw._field_ok(q, str(q)) and lw._field_ok(q, "  " + str(q).upper() + " ")
    assert not lw._field_ok(q, None) and not lw._field_ok(q, "x") and not lw._field_ok(q, str(q)[:-3])
    # 10-dic-2026 (4.97): la persona en Chrome cerró el menú justo al pulsar «Nuevo…»: no salió «Guardar como». Se
    # espera a que pare y se repite el menú, sin gastar intentos; sin nadie usando el PC, 2 veces y falla
    import contextlib
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    menus, esperas, abre_en = [], [], [3]
    s = SimpleNamespace(should_stop=lambda: False, holding=contextlib.nullcontext, tap=lambda *a, **k: None)
    viejo = (lw._menu, lw._save_dialog_open, lw._user_closed_menu, lw._wait_user_idle, iw.diag, lw.SAVE_DIALOG_WAIT)
    usando = [True]
    try:
        lw._menu = lambda s_, *p, then="": menus.append(p)
        lw._save_dialog_open = lambda s_: len(menus) >= abre_en[0]
        lw._user_closed_menu = lambda: usando[0]
        lw._wait_user_idle = lambda s_, told: esperas.append(1) or told
        iw.diag = lambda *a, **k: None
        lw.SAVE_DIALOG_WAIT = 0.05
        lw._open_save_dialog(s)
        assert len(menus) == 3 and len(esperas) == 2, (menus, esperas)
        menus.clear(), esperas.clear()
        usando[0], abre_en[0] = False, 99
        try:
            lw._open_save_dialog(s)
            raise AssertionError("tenía que fallar")
        except iw.UIError as e:
            assert "Guardar como" in str(e) and len(menus) == 2 and not esperas, (e, menus)
    finally:
        lw._menu, lw._save_dialog_open, lw._user_closed_menu, lw._wait_user_idle, iw.diag, lw.SAVE_DIALOG_WAIT = viejo


@prueba("Imagen (Windows): un anuncio encima («Un año de Limitless: −30 %… Black Friday», prueba de 5 fotos del "
        "26-nov-2026) tapaba la barra lateral y Esc no lo cerraba: se pulsa «Quizá el año que viene» (o su ✕), NUNCA el "
        "botón de comprar", solo_win="Imagen de Windows")
def p87():
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    caja = lambda t, x, y, w=80, h=16: {"t": t, "x": x, "y": y, "w": w, "h": h}
    clics, s = [], SimpleNamespace(rect=(0, 0, 1938, 1098), log=lambda m: None)
    s.inside = lambda b, r: iw.Screen.inside(s, b, r)
    s.click_box = lambda b, after=0.8: clics.append(b["t"])
    anuncio = [caja("Un año de Limitless: -30 %", 815, 470), caja("Oferta de Black Friday. Por tiempo limitado.", 835, 540),
               caja("Ahorra un 30 %", 930, 590), caja("Quizá el año que viene", 900, 628), caja("Proyectos activos (15)", 129, 370)]
    assert iw._close_promo(s, anuncio) and clics == ["Quizá el año que viene"], clics
    clics.clear()
    assert iw._close_promo(s, anuncio[:3] + [caja("×", 1180, 432, 12, 12)]) and clics == ["×"], clics
    clics.clear()
    assert not iw._close_promo(s, [caja("Proyectos activos (15)", 129, 370), caja("Crear proyecto", 206, 548)])
    assert not clics                                                      # sin anuncio no se toca nada


@prueba("DxO (27-nov-2026, más rápido): si a los 90 s no hay ningún DNG y DxO no usa procesador ni disco en 45 s, se "
        "reinicia ya (antes esperaba 5 min); si está trabajando (cargando, bajando un módulo) se sigue esperando")
def p88():
    from rawflow import pipeline as pl
    clk = {}
    for t in range(0, 50, 5):                                    # parado: el contador casi no se mueve
        idle = pl._dxo_idle(clk, 100.0 + t, usage=10.0 + t * 0.01)
    assert idle, clk
    clk = {}
    for t in range(0, 50, 5):                                    # trabajando: procesador y disco suben
        idle = pl._dxo_idle(clk, 100.0 + t, usage=10.0 + t * 2)
    assert not idle, clk
    clk = {}
    for t in range(0, 30, 5):                                    # menos de 45 s mirando: aún no se decide
        idle = pl._dxo_idle(clk, 100.0 + t, usage=10.0)
    assert not idle, clk


@prueba("Windows (27-nov-2026, más rápido): durante el evento DxO, Imagen, Bridge, Retouch4me, Luminar y CineSlide van "
        "con prioridad ALTA (11-dic-2026, pedido del usuario; antes «por encima de lo normal», que también se sube) y al "
        "acabar vuelven a «normal»")
def p89():
    import threading
    from rawflow import pipeline as pl
    import psutil
    if not hasattr(psutil, "ABOVE_NORMAL_PRIORITY_CLASS"):
        raise Saltada("solo Windows: prioridades de Windows")
    puestas = []

    class P:
        def __init__(self, pid, name, nice):
            self.info, self._n = {"pid": pid, "name": name}, nice

        def nice(self, v=None):
            if v is None:
                return self._n
            puestas.append((self.info["name"], v))
            self._n = v

        def is_running(self):
            return True
    procs = [P(1, "Adobe Bridge.exe", psutil.NORMAL_PRIORITY_CLASS), P(2, "chrome.exe", psutil.NORMAL_PRIORITY_CLASS),
             P(3, "Retouch4me Arams.exe", psutil.NORMAL_PRIORITY_CLASS),
             P(4, "PureRAWv6.exe", psutil.HIGH_PRIORITY_CLASS),          # ya iba en alta: no se toca
             P(5, "JPEGmini Pro 5.exe", psutil.ABOVE_NORMAL_PRIORITY_CLASS)]   # (la dejó así un RawFlow anterior)
    orig = psutil.process_iter
    psutil.process_iter = lambda attrs=None: list(procs)
    try:
        end = threading.Event()
        end.set()
        vistos = pl.boost_apps(end, every=0.01)
    finally:
        psutil.process_iter = orig
    assert vistos == {1, 3, 4, 5}, vistos                                 # chrome: nunca
    H, N = psutil.HIGH_PRIORITY_CLASS, psutil.NORMAL_PRIORITY_CLASS
    assert puestas == [("Adobe Bridge.exe", H), ("Retouch4me Arams.exe", H), ("JPEGmini Pro 5.exe", H),
                       ("Adobe Bridge.exe", N), ("Retouch4me Arams.exe", N), ("JPEGmini Pro 5.exe", N)], puestas


@prueba("Abrir antes (27-nov-2026, más rápido): con ≤ 12 fotos por retocar Luminar se abre con su catálogo nuevo, y con "
        "≤ 15 DNG por hacer la app de Imagen queda en su lista; el paso siguiente espera a que acabe y usa lo preparado; "
        "si falla, lo hace todo en su paso; desactivado (doble clic), nada se abre")
def p90():
    from rawflow import pipeline as pl, luminar_win as L, imagen_win as iw, imagen
    ev = td._evento_tandas(2)
    preparados, mensajes = [], []
    with td._Falsos() as f:
        f._set(pl, "_real_apps", lambda: True)
        f._set(core, "SYSTEM", "Windows")
        f._set(L, "available", lambda: (True, ""))
        f._set(L, "prepare", lambda ev_, log, stop: (preparados.append("luminar"), Path("cat.luminarneo"))[1])
        f._set(iw, "available", lambda: True)
        f._set(iw, "bridge_path", lambda: Path("Bridge.exe"))
        f._set(iw, "warm_up", lambda log, stop: preparados.append("imagen"))
        f._set(imagen, "get_api_key", lambda: "")
        p0 = pl.Pipeline(ev, [], DXO, "CINEMA", [], 0)  # (10-dic-2026) Luminar ya NO se abre antes: con Retouch4me
        p0._maybe_prep_luminar(0.99, 100)               # trabajando se colgaba en blanco (2 eventos parados)
        assert "luminar" not in p0._preps and not preparados, preparados
        f._set(pl, "PREP_LUMINAR_EARLY", True)          # (lo de abajo prueba el mecanismo, por si vuelve)
        p = pl.Pipeline(ev, [], DXO, "CINEMA", [], 0)
        p.detail.connect(mensajes.append)
        p._maybe_prep_luminar(0.5, 100)                 # 50 por hacer: aún no
        p._maybe_prep_imagen(150, 211)
        assert not p._preps and not preparados, preparados
        p._maybe_prep_luminar(0.9, 100)                 # 10 por hacer: se abre (una sola vez)
        p._maybe_prep_luminar(0.95, 100)
        p._maybe_prep_imagen(200, 211)
        assert p._prep_result("luminar") == Path("cat.luminarneo")
        assert p._prep_result("imagen", timeout=5) is None and sorted(preparados) == ["imagen", "luminar"], preparados
        assert p._prep_result("luminar") is None        # ya se usó
        # falla al prepararlo: el paso lo hace todo (resultado None) y queda dicho
        f._set(L, "prepare", lambda ev_, log, stop: (_ for _ in ()).throw(RuntimeError("no se abrió")))
        p2 = pl.Pipeline(ev, [], DXO, "CINEMA", [], 0)
        p2.detail.connect(mensajes.append)
        p2._maybe_prep_luminar(0.99, 100)
        assert p2._prep_result("luminar") is None and any("no se abrió" in m for m in mensajes), mensajes
        # desactivados: nada
        p3 = pl.Pipeline(ev, [], DXO, "CINEMA", [], 0, off={core.STEP_LUM, core.STEP_IMG})
        p3._maybe_prep_luminar(0.99, 100)
        p3._maybe_prep_imagen(210, 211)
        assert not p3._preps


@prueba("Tus ventanas en tu monitor (27-nov-2026): durante el evento, Chrome o una carpeta que caen en el monitor de "
        "trabajo vuelven al libre; nunca las apps que maneja RawFlow, DxO, RawFlow misma, el escritorio ni la barra de "
        "tareas", solo_win="ventanas de Windows")
def p91():
    import os
    from rawflow import winscreen as ws
    ws.APP_EXES.update({"imagenai.exe", "adobe bridge.exe", "luminar neo.exe"})
    w = lambda exe, pid=1, ww=900, hh=600: {"exe": exe, "pid": pid, "rect": (0, 0, ww, hh)}   # noqa: E731
    assert ws._is_yours(w("chrome.exe"), "Chrome_WidgetWin_1", 0)
    assert ws._is_yours(w("explorer.exe"), "CabinetWClass", 0)                    # una carpeta
    for exe in ("ImagenAI.exe", "Adobe Bridge.exe", "Luminar Neo.exe", "PureRAWv6.exe", "RawFlow.exe",
                "SearchHost.exe"):
        assert not ws._is_yours(w(exe), "X", 0), exe
    assert not ws._is_yours(w("explorer.exe"), "Shell_TrayWnd", 0)              # barra de tareas
    assert not ws._is_yours(w("explorer.exe"), "Progman", 0)                    # escritorio
    assert not ws._is_yours(w("chrome.exe", pid=os.getpid()), "X", 0)           # RawFlow misma
    assert not ws._is_yours(w("nvidia overlay.exe"), "X", 0x80)                 # ventana flotante (herramienta)
    assert not ws._is_yours(w("chrome.exe", ww=100, hh=40), "X", 0)             # avisos diminutos

@prueba("Luminar (27-nov-2026): si un clic en otra ventana corta una parte, se repite SOLO esa parte (no el paso con "
        "catálogo nuevo); exportar no se repite si ya salió alguna foto; «Cancelado.» nunca se repite")
def p92():
    from rawflow import luminar_win as L, imagen_win as iw, winscreen as ws

    class S:
        exe = "Luminar Neo.exe"
        def main_window(self): return {"hwnd": 1}
        def should_stop(self): return False
        def esc(self): pass
    logs, n = [], {"k": 0}
    old_w, old_sleep = ws.windows, L.time.sleep
    ws.windows, L.time.sleep = (lambda *a, **k: []), (lambda s: None)
    try:
        def corta_una_vez():
            n["k"] += 1
            if n["k"] == 1:
                raise ws.FocusLost("la ventana cambió mientras RawFlow escribía")
            return 343
        assert L._local(S(), logs.append, lambda: False, "exportar", corta_una_vez) == 343 and n["k"] == 2
        assert any("lo repito aquí" in m for m in logs), logs
        for err, again in ((iw.UIError("Cancelado."), lambda: True), (iw.UIError("No se abrió el selector"), lambda: False)):
            n["k"] = 0
            def falla():
                n["k"] += 1
                raise err
            try:
                L._local(S(), logs.append, lambda: False, "x", falla, again)
                raise AssertionError("no subió el error")
            except type(err):
                assert n["k"] == 1, n
        n["k"] = 0
        def siempre():
            n["k"] += 1
            raise iw.UIError("No consigo poner Luminar delante")
        try:
            L._local(S(), logs.append, lambda: False, "x", siempre)
        except iw.UIError:
            assert n["k"] == 3
    finally:
        ws.windows, L.time.sleep = old_w, old_sleep


@prueba("Problemas (27-nov-2026): reintentos, fallos, avisos y capturas van a «problemas.log» con el evento y el paso; "
        "lo normal no")
def p93():
    from rawflow import problemas as pr
    f = td.TMP / "problemas.log"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.unlink(missing_ok=True)
    r = pr.Recorder(f)
    for t in ("=== EVENTO C:/Fotos/26 nov 2026  (343 fotos, desde el paso 1)", "[paso 6 Luminar] run  (estimado 13:13)",
              "    Luminar: 12 de 343 exportadas", "    Se trabó (No se abrió el selector de carpetas.). Reparando… intento 2 de 3",
              "       (captura del fallo: 20261127-002342-selector-de-carpetas.png en «diagnostico»)",
              "    ✓ comprobado · paso 6: 343 de 343", "=== FIN OK", "    ⚠ AVISO: algo"):
        r.feed(t)
    ls = pr.read_lines(f)
    assert len(ls) == 3, ls
    assert all("[26 nov 2026 · paso 6 Luminar]" in x for x in ls), ls
    assert "Se trabó" in ls[0] and "captura del fallo" in ls[1] and "AVISO" in ls[2]
    assert not pr.is_problem("=== FIN OK") and pr.is_problem("=== FIN ERROR: x")
    # 30-nov-2026: la ventana nueva clasifica cada línea y «Limpiar registro» lo vacía todo (sin que seed lo rellene)
    k = [pr.parse(x) for x in ls]
    assert [x["kind"] for x in k] == ["retry", "shot", "warn"], k
    assert k[0]["msg"] == "No se abrió el selector de carpetas." and k[0]["extra"] == "intento 2 de 3", k[0]
    assert k[0]["event"] == "26 nov 2026" and k[0]["step"] == "paso 6 Luminar"
    assert k[1]["shot"] == "20261127-002342-selector-de-carpetas.png"
    assert pr.parse("2026-11-30 04:12:23  [e · paso 4 Imagen AI]  === FIN ERROR: No va")["kind"] == "error"
    reg, dg = td.TMP / "registro.log", td.TMP / "diag-limpiar"
    reg.write_text("2026-11-30 04:12:23  ⚠ algo\n", encoding="utf-8")
    dg.mkdir(exist_ok=True)
    (dg / "a.png").write_bytes(b"x")
    assert pr.clear_all(f, reg, dg, shots=True) == 1 and not list(dg.iterdir())
    assert pr.read_lines(f) == [] and reg.read_text(encoding="utf-8") == "" and not pr.seed(f, reg)

@prueba("Selección IA (29-nov-2026): los PROTAGONISTAS (la cara que más sale) nunca se apartan por un defecto a solas; "
        "entre repetidas gana la que SONRÍE y mira a cámara; dos cámaras con la misma toma: sobra la peor")
def p94():
    from rawflow import seleccion as S
    import random
    rnd = random.Random(7)
    base = [rnd.gauss(0, 1) for _ in range(128)]
    nrm = lambda v: [x / sum(y * y for y in v) ** 0.5 for x in v]                     # noqa: E731
    quince = nrm(base)
    otro = lambda: nrm([rnd.gauss(0, 1) for _ in range(128)])                        # noqa: E731
    rows = []
    for i in range(30):                                                              # sale en 12 de 30 fotos
        c = [_cara(x=0.2, ojos=(0.3, 0.3))]
        c[0]["id"] = quince if i % 5 < 2 else otro()
        rows.append(_foto(f"E{i:02d}.NEF", i * 30.0, 0.6 if i else None, caras=c, estetica=None))
    # una foto suya con los ojos cerrados del todo, sola en su momento: NO se aparta (es la protagonista)
    rows[0]["caras"][0]["ojoI"] = rows[0]["caras"][0]["ojoD"] = 0.05
    rows[5]["caras"][0]["ojoI"] = rows[5]["caras"][0]["ojoD"] = 0.05
    assert S.protagonists([dict(r) for r in rows]) == 1
    d = S.decide(rows)
    assert "E00.NEF" not in d and "E05.NEF" not in d, d
    # repetidas: gana la que sonríe (misma calidad, mismos ojos)
    serio = _cara(); serio.update({"sonrisa": 0.02, "boca": 0.5, "mirada": 0.3})
    risa = _cara(); risa.update({"sonrisa": 0.9, "boca": 0.1, "mirada": 0.02})
    rep = [_foto("R1.NEF", 0, caras=[serio]), _foto("R2.NEF", 1.0, 0.05, caras=[risa])]
    ranked, _ = S.best_of(rep, [0, 1])
    assert ranked[0] == 1, ranked
    # dos cámaras, la misma toma casi igual: sobra la peor (ojos cerrados en una)
    a = _foto("AAA_0001.NEF", 0, caras=[_cara(ojos=(0.05, 0.05))], xcam=[["BBB_0001.NEF", 0.08]])
    b = _foto("BBB_0001.NEF", 0.5, caras=[_cara()], xcam=[["AAA_0001.NEF", 0.08]])
    d = S.decide([a, b])
    assert list(d) == ["AAA_0001.NEF"], d
    # la «nota» de Windows solo ordena: una foto sola nunca se aparta por ella
    sola = [_foto("N1.NEF", 0, caras=[_cara(nit=5.0)], estetica=None, nit=5)]
    assert S.decide(sola) == {} and "nota" in sola[0]


@prueba("Fotos malas durante el evento (29-nov-2026): tras la Selección IA el evento ESPERA a la ventana de revisión; "
        "lo que recuperas entra en DxO y no cuenta como apartado; sin ventana conectada, sigue sin esperar")
def p95():
    import threading
    from rawflow import seleccion as S
    from rawflow.pipeline import Pipeline
    base = td.fresh("p95")
    raw = base / core.RAW_SUBFOLDER
    for i in range(3):
        td.write(raw / S.DIR_NAME / f"M{i}.ARW", b"x" * 64)
    (raw / S.DIR_NAME / S.REASONS_FILE).write_text("".join(f"M{i}.ARW\trepetida: x\n" for i in range(3)), encoding="utf-8")
    dec = {f"M{i}.ARW": "repetida: x" for i in range(3)}
    p = Pipeline(base, [], DXO, "CINEMA", [], 0)
    assert p._review_bad(raw, dict(dec)) == dec                  # nadie escucha: no espera
    vistas = []

    def ventana(ev):
        vistas.append(ev)
        S.restore(raw, ["M1.ARW"])
        threading.Timer(0.2, p.review_done.set).start()
    p.review.connect(ventana)
    p.review_ui = True
    left = p._review_bad(raw, dict(dec))
    assert vistas == [str(base)] and sorted(left) == ["M0.ARW", "M2.ARW"], (vistas, left)
    assert (raw / S.GOOD_NAME / "M1.ARW").exists()


PRUEBA_MAX_S = 600


def main() -> int:
    ok = saltadas = 0
    print(f"PRUEBAS DE RAWFLOW ({len(PRUEBAS)} casos)\n", flush=True)
    import faulthandler
    for n, (titulo, fn) in enumerate(PRUEBAS, 1):
        t0 = time.monotonic()
        # (15-dic-2026) una prueba colgada ya no bloquea la compilación 6 h: a los 10 min se escribe dónde estaba
        # cada hilo y se sale con error
        faulthandler.dump_traceback_later(PRUEBA_MAX_S, exit=True)
        try:
            fn()
            print(f"  ✓ Prueba {n:>2}: {titulo}  ({time.monotonic() - t0:.1f} s)", flush=True)
            ok += 1
        except Saltada as s:
            print(f"  – Prueba {n:>2}: {titulo}  [saltada: {s}]", flush=True)
            saltadas += 1
        except Exception:  # noqa: BLE001
            print(f"  ✗ Prueba {n:>2}: {titulo}", flush=True)
            traceback.print_exc()
            sys.stderr.flush()
    shutil.rmtree(td.TMP, ignore_errors=True)
    faulthandler.cancel_dump_traceback_later()
    fallos = len(PRUEBAS) - ok - saltadas
    print(f"\n{ok} de {len(PRUEBAS)} pruebas bien" + (f" · {saltadas} saltadas" if saltadas else "")
          + f" · {fallos} fallos")
    return 0 if fallos == 0 else 1


@prueba("Selección IA (30-nov-2026, «ninguna borrosa debe pasar»): sin caras y sin NADA nítido se aparta; los novios "
        "movidos se apartan aunque sean protagonistas y la única foto de su momento; una nítida con cara se queda")
def p96():
    from rawflow import seleccion as S
    rows = []
    for i in range(30):                                     # un evento normal: fotos nítidas cada 60 s (momentos distintos)
        c = _cara(x=0.1 + 0.02 * (i % 5))
        c.update({"px": 200, "nitn": 0.2})
        rows.append(_foto(f"N{i:02d}.ARW", i * 60.0, 0.6 if i else None, caras=[c], nitz=0.3))
    rows.append(_foto("BOKEH.ARW", 2000.0, 0.6, caras=[], nitz=0.02, nit=30))           # salida con luces: nada nítido
    rows.append(_foto("ANILLOS.ARW", 2100.0, 0.6, caras=[], nitz=0.12, nit=60))         # detalle nítido sin caras
    mov = _cara(x=0.3)
    mov.update({"px": 160, "nitn": 0.022})
    mov2 = _cara(x=0.5)
    mov2.update({"px": 150, "nitn": 0.021})
    rows.append(_foto("NOVIOS.ARW", 2200.0, 0.6, caras=[mov, mov2], prota_forzar=True))  # única de su momento
    camiseta = _cara(x=0.6)
    camiseta.update({"px": 180, "nitn": 0.15})
    rows.append(_foto("CAMISETA.ARW", 2300.0, 0.6, caras=[camiseta], nitz=0.012))      # cara nítida, zona «baja»: se queda
    orig = S.protagonists
    S.protagonists = lambda rs: [r.__setitem__("prota", True) for r in rs if r.get("prota_forzar")] and 1
    try:
        d = S.decide(rows)
    finally:
        S.protagonists = orig
    assert d.get("BOKEH.ARW", "").startswith("desenfocada o movida"), d
    assert d.get("NOVIOS.ARW", "").startswith("movida o desenfocada"), d
    assert "ANILLOS.ARW" not in d and "CAMISETA.ARW" not in d, d
    assert not any(k[0] == "N" and k[1:3].isdigit() for k in d), d
    assert S.kind(d["BOKEH.ARW"]) == "movida"


# ======================================================================= revisión del 30-nov-2026 (fallos.log)
@prueba("Consola de Windows en español (30-nov-2026, 105 fallos en fallos.log): «GUID de plan de energía» o "
        "«INFORMACIÓN: no hay tareas» llegan en la página de códigos de la consola, no en UTF-8; se leen igual y el "
        "plan «Ahorro de energía» se detecta", solo_win="powercfg y tasklist son de Windows")
def p97():
    cp850 = bytes([71, 85, 73, 68, 32, 100, 101, 32, 112, 108, 97, 110, 32, 100, 101, 32, 101, 110, 101, 114, 103,
                   0xA1, 97])                                   # «GUID de plan de energía» tal como lo escribe powercfg
    orig = core.subprocess.run
    vistos = []

    def falso(cmd, **kw):
        vistos.append(kw.get("encoding"))
        return orig([sys.executable, "-c", "import sys; sys.stdout.buffer.write("
                     + repr(cp850 + b": a1841308-3541-4fab-bc81-f71556f20b4a  (Ahorro de energ\xa1a)") + ")"], **kw)
    core.subprocess.run = falso
    try:
        assert core.low_power_mode() is True                    # antes: la lectura fallaba y siempre decía «no»
    finally:
        core.subprocess.run = orig
    assert vistos == ["oem"], vistos
    r = orig([sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'INFORMACI\\xe0N: no hay tareas')"],
             capture_output=True, timeout=30, **core.TEXT)
    assert isinstance(r.stdout, str) and r.stdout.startswith("INFORMACI") and "no hay tareas" in r.stdout, r.stdout


@prueba("Doble clic en Luminar (30-nov-2026, «KeyError: 5» en fallos.log): se desactiva sin fallar, se guarda, y "
        "apagado ya no suma su tiempo al total estimado")
def p98():
    from rawflow import app as ra

    class Ajustes(dict):
        def setValue(self, k, v):
            self[k] = v

    class Pastilla:
        off = False

        def set_off(self, v):
            self.off = v

    class Texto:
        t = ""

        def setText(self, t):
            self.t = t
    w = type("W", (), {})()
    w.pipe, w.steps_off, w.settings, w.status, w.sel_engine = None, set(), Ajustes(), Texto(), "win"
    w.pills = [Pastilla() for _ in range(len(ra.STEPS))]
    w._log = lambda m: None
    w._update_summary = lambda: None
    w.STEP_OFF_TXT = ra.MainWindow.STEP_OFF_TXT
    assert all(i in ra.MainWindow.STEP_OFF_TXT for i in ra.TOGGLEABLE), "cada paso que se apaga tiene su frase"
    ra.MainWindow._toggle_step(w, core.STEP_LUM)
    assert w.steps_off == {core.STEP_LUM} and w.pills[core.STEP_LUM].off and "Luminar" in w.status.t, w.status.t
    assert w.settings["pasos_apagados"] == "Luminar", w.settings
    est = ra.MainWindow._apply_off(w, [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0], 100)
    assert est[core.STEP_LUM] == 0.0 and est[core.STEP_PRES] == 70.0, est
    ra.MainWindow._toggle_step(w, core.STEP_LUM)
    assert w.steps_off == set() and not w.pills[core.STEP_LUM].off


@prueba("Un fallo DESPUÉS del último paso (revisión final, cerrar las apps) no deja la pantalla de proceso puesta para "
        "siempre: el paso que falla es el último (no un «paso 8» que no existe) y la ventana lo aguanta")
def p99():
    import types
    from rawflow import app as ra
    from rawflow import pipeline as pl
    ev = td.fresh("p99")
    dicho = {"step": [], "fin": []}
    senal = lambda k: types.SimpleNamespace(emit=lambda *a: dicho[k].append(a))   # noqa: E731

    def falla():
        raise RuntimeError("la revisión final no pudo leer el disco")
    nada = lambda *a, **k: None                                                    # noqa: E731
    falso = types.SimpleNamespace(
        start_at=len(pl.STEPS), ev_dir=ev, _stop=False, _quitter=None, summary={}, step=senal("step"),
        finished_all=senal("fin"), detail=types.SimpleNamespace(emit=nada), progress=types.SimpleNamespace(emit=nada),
        _verify_step=nada, _join_archiver=nada, _audit_imagen=falla, _final_check=nada, _close_apps=nada,
        _clean_traces=nada, _move=nada, _select=nada, _dxo=nada, _imagen=nada, _retouch=nada, _luminar=nada,
        _present=nada, _jpegmini=nada)
    pl.Pipeline._run_steps(falso)
    ultimo = len(pl.STEPS) - 1
    assert dicho["step"][-1] == (ultimo, "error"), dicho["step"][-3:]
    assert falso.summary["failed_step"] == ultimo and "revisión final" in dicho["fin"][-1][1], (falso.summary, dicho["fin"])
    # y la ventana no falla aunque le llegara un paso que no existe
    w = types.SimpleNamespace(pills=[None] * len(pl.STEPS))
    ra.MainWindow._on_step(w, len(pl.STEPS), "error")
    ra.MainWindow._log_step(w, len(pl.STEPS), "error")


@prueba("Estimación con datos reales (30-nov-2026): en Windows la subida a Imagen no se cuenta dos veces; lo que ya "
        "está en el disco del evento no «tarda» en copiarse ni ensucia la velocidad de la tarjeta; la Selección IA "
        "usa lo medido (más la pausa de «Fotos malas»); y un evento raro no arrastra la estimación")
def p100():
    from rawflow import timing
    hist = td.TMP / "tiempos-p100.csv"
    hist.write_text(
        "fecha,fase,fotos,bytes,segundos\n"
        "2026-11-25 18:46,move,681,33679558144,816.28\n2026-11-26 17:30,move,211,7231228568,3.56\n"
        "2026-11-26 21:13,move,343,11205705163,8.28\n2026-11-30 03:30,move,917,45166382592,1227.81\n"
        "2026-11-26 12:45,subida,5,73600767,3.49\n2026-11-26 17:48,subida,211,16845332886,149.54\n"
        "2026-11-30 08:23,subida,838,59372651772,806.44\n"
        "2026-11-26 12:46,imagen,5,408893152,152.04\n2026-11-26 17:51,imagen,211,17189115190,350.71\n"
        "2026-11-30 08:29,imagen,838,59972375528,1243.47\n"
        "2026-11-26 13:01,bridge,5,408900998,39.66\n2026-11-26 17:59,bridge,211,17189115190,473.36\n"
        "2026-11-30 09:04,bridge,838,59973690494,1991.56\n"
        "2026-11-26 10:00,sel,435,0,19.0\n2026-11-30 03:40,sel,838,0,36.0\n2026-11-30 03:43,revision,120,0,121.0\n"
        "2026-11-20 10:00,ret,200,1,3000\n2026-11-21 10:00,ret,400,1,6000\n2026-11-22 10:00,ret,600,1,9000\n"
        "2026-11-23 10:00,ret,100,1,1500\n2026-11-24 10:00,ret,500,1,49000\n2026-11-25 10:00,ret,300,1,4500\n",
        encoding="utf-8")
    orig = timing.HIST
    timing.HIST = hist
    try:
        h = timing._history()
        E = timing.Estimator()
        n, nb = 838, 41_283_834_880
        est = E.estimate(n, nb)
        assert len(est) == 8 and all(e > 0 for e in est), est
        if sys.platform == "win32":                         # lo anotado en «imagen» ya es subir + editar + descargar
            f_i, s_i, _ = timing.model("imagen", h)
            f_b, s_b, _ = timing.model("bridge", h)
            assert abs(est[core.STEP_IMG] - (f_i + s_i * n + f_b + s_b * n)) < 1.0, est
            assert 0.85 * (1243.47 + 1991.56) < est[core.STEP_IMG] < 1.15 * (1243.47 + 1991.56), est   # lo que tardó
        bps = timing._move_bps(h)                           # 41 y 37 MB/s; los dos «movimientos» instantáneos no cuentan
        assert 35e6 < bps < 42e6, bps
        assert 0.9 * 1227.81 < E.estimate(917, 45_166_382_592)[core.STEP_MOVE] < 1.1 * 1227.81
        assert E.estimate(343, 11_205_705_163, move_bytes=0)[core.STEP_MOVE] <= 30.0        # mismo disco: al momento
        assert 30 < timing._sel_time(838, h) < 42, timing._sel_time(838, h)                 # lo medido: 838 en 36 s
        assert abs(timing._sel_time(838, h, review=True) - timing._sel_time(838, h) - 121.0) < 0.01
        assert E.estimate(n, nb, review=True)[core.STEP_SEL] > est[core.STEP_SEL] + 100
        f_r, s_r, k = timing.model("ret", h)               # 5 eventos a 15 s/foto y uno a 98: manda la mayoría
        assert k == 6 and 14.0 < s_r < 16.0 and f_r < 60, (f_r, s_r, k)
        assert len(E.basis()) == 8 and "medido 2 veces" in E.basis()[core.STEP_MOVE], E.basis()[core.STEP_MOVE]
        antes = hist.read_text(encoding="utf-8")
        timing.HIST = timing._REAL_HIST                     # las pruebas jamás escriben en el historial de verdad
        real = timing._REAL_HIST.read_bytes() if timing._REAL_HIST.exists() else None
        timing.record("dxo", 10, 1, 99.0)
        assert (timing._REAL_HIST.read_bytes() if timing._REAL_HIST.exists() else None) == real
        timing.HIST = hist
        timing.record("dxo", 10, 1, 99.0)
        assert hist.read_text(encoding="utf-8") != antes
    finally:
        timing.HIST = orig


@prueba("Pantalla de proceso (30-nov-2026): pintar SOLO lo que se mueve deja la pantalla idéntica, píxel a píxel, a "
        "pintarla entera (entrada, paso en marcha, textos y mediciones que cambian, cambio de paso y final)")
def p101():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import types
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtGui import QImage, QRegion
    from PySide6.QtWidgets import QApplication, QWidget
    QApplication.instance() or QApplication([])
    from rawflow import live, runscreen
    from rawflow.pipeline import STEPS
    reloj = [5000.0]
    orig = (runscreen.time, runscreen.PARTIAL)
    runscreen.time = types.SimpleNamespace(monotonic=lambda: reloj[0], perf_counter=time.perf_counter,
                                           strftime=time.strftime, time=time.time)
    runscreen.PARTIAL = True
    W, H = 960, 540
    rs = runscreen.RunScreen(STEPS)
    try:
        rs.open("Boda Ana y Luis", "838 fotos", 0)
        rs.timer.stop()
        rs.setGeometry(QRect(0, 0, W, H))
        pedidos = []
        rs.update = lambda *a: pedidos.append(a[0] if a else None)
        pantalla = QImage(W, H, QImage.Format.Format_RGB32)
        pantalla.fill(0)
        todo, sin = QRegion(QRect(0, 0, W, H)), QWidget.RenderFlag(0)
        cuenta = {"parcial": 0, "entero": 0}

        def fotograma(dt=0.033):
            reloj[0] += dt
            pedidos.clear()
            rs._frame()
            reg = todo
            if pedidos and all(c is not None for c in pedidos):
                reg = QRegion()
                for c in pedidos:
                    reg += c if isinstance(c, QRegion) else QRegion(c)
            pedidos.clear()
            rs.render(pantalla, reg.boundingRect().topLeft(), reg, sin)
            cuenta["parcial" if reg != todo else "entero"] += 1
            if any(c is None for c in pedidos):             # la capa cambió en un pintado parcial: pide la entera
                rs.render(pantalla, QPoint(0, 0), todo, sin)
            ref = QImage(W, H, QImage.Format.Format_RGB32)
            ref.fill(0)
            rs.render(ref, QPoint(0, 0), todo, sin)
            assert ref == pantalla, f"la pantalla no quedó igual en t={reloj[0] - 5000:.2f} s"

        def rato(seg):
            for _ in range(int(seg / 0.033)):
                fotograma()
        live.reset()
        rato(0.9)
        rs.set_step(0, "run")
        rs.set_texts(status="Paso 1 de 7 · Mover…", detail="DSC_0001.NEF  ·  41 MB/s")
        rs.set_times(["0:02  ·  faltan 20 min"] + ["≈ 3 min"] * 6, "0:02", "faltan 5 h", "termina ≈ 21:10", 0.01)
        live.set("mover", "41 MB/s  ·  1,2 GB de 45 GB")
        rato(2.4)
        for k in range(4):
            rs.set_texts(detail=f"DSC_{k:04d}.NEF  ·  41 MB/s")
            rs.set_step_frac(0.1 + k * 0.05)
            rato(0.3)
        live.set_metrics({"cpu": 37.0, "gpu": 99, "mem_used": 21.3, "mem_total": 32.0, "mem_pct": 66.0, "up": 1.0,
                          "down": 0.4, "procs": [], "power": (True, None, None), "ncpu": 12})
        rato(1.2)
        rs.set_step(0, "done")
        rs.set_step(1, "run")
        rs.set_eco(True)
        rato(1.4)
        rs.set_power("Conecta el cargador  ·  batería 41 %")
        rato(0.3)
        rs.finish(True, "¡Listo!", "838 fotos finales", lambda: None, hold=99)
        rato(0.6)
        assert cuenta["parcial"] > 40 and cuenta["entero"] > 20, cuenta      # se probaron las dos maneras de pintar
    finally:
        runscreen.time, runscreen.PARTIAL = orig
        rs.timer.stop()
        rs.hide()
        rs.deleteLater()
        live.reset()


_CINESLIDE_MCP_FALSO = r"""# CineSlide FALSO para las pruebas: habla MCP por stdio como «CineSlide.py --mcp» (9.89+)
VERSION_MOTOR = "9.90"        # CONTRATO
import json, os, sys
EXACTA = True                 # 9.90: cineslide_album acepta 'carpeta_album' (la 9.89 no)
T = {}
AQUI = os.path.dirname(os.path.abspath(__file__))
def r(i, res): sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": i, "result": res}) + "\n"); sys.stdout.flush()
def txt(i, d, err=False): r(i, {"content": [{"type": "text", "text": json.dumps(d)}], "isError": err})
def anota(nombre, a):
    with open(os.path.join(AQUI, "llamadas.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps([nombre, a]) + "\n")
for linea in sys.stdin:
    m = json.loads(linea)
    i, met, p = m.get("id"), m.get("method"), m.get("params") or {}
    if i is None:
        continue
    if met == "initialize":
        r(i, {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "cineslide"}})
    elif met == "tools/list":
        pa = {"carpeta": {}, "cantidad": {}, "destino": {}, "nombre": {}}
        if EXACTA:
            pa["carpeta_album"] = {}
        r(i, {"tools": [{"name": "cineslide_crear_video", "inputSchema": {"properties": {"carpeta": {}}}},
                        {"name": "cineslide_trabajo", "inputSchema": {}}, {"name": "cineslide_cancelar", "inputSchema": {}},
                        {"name": "cineslide_album", "inputSchema": {"properties": pa}}]})
    elif p.get("name") == "cineslide_crear_video":
        a = p["arguments"]
        anota("video", a)
        T["args"], T["vueltas"] = a, 0
        txt(i, {"id": "v1", "estado": "en cola", "progreso": 0})
    elif p.get("name") == "cineslide_trabajo":
        T["vueltas"] += 1
        a = T["args"]
        if T["vueltas"] < 2:
            txt(i, {"id": "v1", "estado": "trabajando", "progreso": 50.0, "texto": "Renderizando"})
            continue
        s = a["carpeta_salida"]
        os.makedirs(s, exist_ok=True)
        vids = [os.path.join(s, "%s_%s 2026-12-01 10.00.mp4" % (a["nombre"], k)) for k in ("horizontal", "vertical")]
        for v in vids:
            open(v, "wb").write(b"mp4")
        txt(i, {"id": "v1", "estado": "terminado", "progreso": 100, "resultado": {"videos": vids}})
    elif p.get("name") == "cineslide_album":
        a = p["arguments"]
        anota("album", a)
        d = a.get("carpeta_album") or os.path.join(a["destino"], "Álbum - " + a["nombre"])
        os.makedirs(d, exist_ok=True)
        for k in range(3):
            open(os.path.join(d, "%02d - foto.jpg" % k), "wb").write(b"jpg")
        txt(i, {"carpeta": d, "fotos": 3, "segundos": 0.1})
    else:
        txt(i, {"error": "no"}, True)
"""


def _cs_falso(tmp: Path, exacta: bool = True) -> Path:
    cs = tmp / ("cs" if exacta else "cs989")
    cs.mkdir()
    t = _CINESLIDE_MCP_FALSO if exacta else _CINESLIDE_MCP_FALSO.replace("EXACTA = True", "EXACTA = False")
    (cs / "CineSlide.py").write_text(t, encoding="utf-8")
    return cs


def _llamadas(cs: Path) -> list:
    import json
    f = cs / "llamadas.jsonl"
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


def _present_con(cs: Path, ev: Path):
    from rawflow import pipeline as pl, programas
    orig = (programas.cineslide_python, programas.cineslide_dir, programas.cineslide_data)
    programas.cineslide_python = lambda: Path(sys.executable)
    programas.cineslide_dir = lambda: cs
    programas.cineslide_data = lambda: cs / "datos"
    try:
        p = pl.Pipeline(ev, [], DXO, "CINEMA", [], 7, off=set())
        detalles, avances = [], []
        p.detail.connect(detalles.append)
        p.progress.connect(avances.append)
        r = p._present()
        return r, detalles, avances, p
    finally:
        programas.cineslide_python, programas.cineslide_dir, programas.cineslide_data = orig


@prueba("CineSlide por MCP (1-dic-2026; 4-dic-2026 sin álbum, pedido): con CineSlide 9.89+ RawFlow PIDE la presentación por "
        "su servidor MCP (los dos videos en «Presentación de fotos») y NADA más: ni álbum ni otra carpeta en el evento; "
        "con un CineSlide 9.86 se sigue usando cineslide_run.py")
def p102():
    import shutil
    import tempfile
    from rawflow import cineslide_mcp, core, pipeline as pl
    tmp = Path(tempfile.mkdtemp(prefix="rf_mcp_"))
    try:
        viejo = tmp / "cs_viejo"
        viejo.mkdir()
        (viejo / "CineSlide.py").write_text('# x\nVERSION_MOTOR = "9.86"        # CONTRATO\n', encoding="utf-8")
        cs = _cs_falso(tmp)
        assert cineslide_mcp.version(viejo) == (9, 86) and not cineslide_mcp.soporta_mcp(viejo)
        assert cineslide_mcp.version(cs) == (9, 90) and cineslide_mcp.soporta_mcp(cs)
        assert not cineslide_mcp.soporta_mcp(tmp / "no_existe")
        ev = tmp / "BODA ANA Y LUIS"
        final = pl.deliver_dir(ev, set())
        final.mkdir(parents=True)
        for k in range(4):
            (final / f"f{k}.jpg").write_bytes(b"jpg")
        out = ev / pl.PRES_DIR
        _r, detalles, avances, p = _present_con(cs, ev)
        assert sorted(x.name for x in out.iterdir()) == ["Presentación horizontal.mp4", "Presentación vertical.mp4"]
        assert not [x for x in ev.iterdir() if "lbum" in x.name or x.name[:1] in "45"], list(ev.iterdir())   # sin álbum
        ll = _llamadas(cs)
        assert [x[0] for x in ll] == ["video"], ll                          # sin álbum
        v = ll[0][1]
        assert v["album"] is False and v["tema"] == "4" and v["segundos_por_foto"] == 3.0 and v["formato"] == "los dos"
        assert v["ocasion"] == "Boda", v                     # (7-dic-2026) «BODA ANA Y LUIS»: RawFlow ya sabe que es boda
        assert not any("lbum" in d for d in detalles) and 0.5 in avances, (detalles, avances)
        assert "album" not in p.summary
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@prueba("CineSlide sabe lo que ya sabe RawFlow (7-dic-2026): el tipo (Boda / XV años) y la fecha del nombre del evento van a "
        "CineSlide; con CineSlide 10.2+ además la intro (nombres o «Mis XV Años» y debajo la fecha); con uno anterior, sin intro")
def p102b():
    import shutil
    import tempfile
    from rawflow import pipeline as pl, tipo_evento
    d = tipo_evento.datos_evento
    assert d("Boda - 14 nov 2026 Ana y Luis") == {"ocasion": "Boda", "fecha": "2026-11-14", "nombres": "Ana & Luis"}
    assert d("XV años - 8 nov 2026 - Evento 2") == {"ocasion": "XV años", "fecha": "2026-11-08", "nombres": ""}
    assert d("14 nov 2026") == {"ocasion": "", "fecha": "2026-11-14", "nombres": ""}       # «Otro»: CineSlide detecta
    assert d("Bodega 30 feb 2026") == {"ocasion": "", "fecha": "", "nombres": ""}
    # (pedido: «sí, con nombres») solo con el formato de RawFlow y si parecen personas: mejor ninguno que uno equivocado
    assert d("XV años - 8 nov 2026 Valeria Sofía - Evento 2")["nombres"] == "Valeria Sofía"
    assert d("Boda - 14 nov 2026 María José & Juan Pablo 2")["nombres"] == "María José & Juan Pablo"
    for raro in ("14 NOV ZONA 11 BODA", "Boda - 14 nov 2026 Hotel Real", "Boda - 14 nov 2026 Ana",
                 "XV años - 8 nov 2026 Salón Los Pinos", "Boda - 14 nov 2026 Ana y Luis Hotel Real"):
        assert d(raro)["nombres"] == "", raro
    tmp = Path(tempfile.mkdtemp(prefix="rf_mcp_"))
    try:
        for nuevo in (True, False):
            cs = _cs_falso(tmp)
            if nuevo:                                       # CineSlide 10.2+: cineslide_crear_video entiende 'fecha'
                f = cs / "CineSlide.py"
                f.write_text(f.read_text(encoding="utf-8").replace(
                    '"cineslide_crear_video", "inputSchema": {"properties": {"carpeta": {}}}',
                    '"cineslide_crear_video", "inputSchema": {"properties": {"carpeta": {}, "fecha": {}, "nombres_intro": {}}}'),
                    encoding="utf-8")
            ev = tmp / ("nuevo" if nuevo else "viejo") / "XV años - 8 nov 2026 Valeria"
            final = pl.deliver_dir(ev, set())
            final.mkdir(parents=True)
            for k in range(3):
                (final / f"f{k}.jpg").write_bytes(b"jpg")
            _present_con(cs, ev)
            v = _llamadas(cs)[0][1]
            assert v["ocasion"] == "XV años", v
            if nuevo:
                assert v["fecha"] == "2026-11-08" and v["intro"] is True, v
                # (7-dic-2026, con el CineSlide de verdad) sin «nombres_intro» CineSlide toma las carpetas como nombres
                # («Ev»): siempre se manda; con el formato de RawFlow, los del evento («Valeria»), y si no, "" = «Mis XV Años»
                assert v["nombres_intro"] == "Valeria", v
            else:
                assert "fecha" not in v and "intro" not in v and "nombres_intro" not in v, v
            shutil.rmtree(cs, ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@prueba("CineSlide por MCP (1-dic-2026): con la presentación al día no se pide nada; un error de CineSlide (p. ej. sin "
        "licencia) llega claro y sin restos")
def p103():
    import shutil
    import tempfile
    from rawflow import pipeline as pl
    tmp = Path(tempfile.mkdtemp(prefix="rf_mcp_"))
    try:
        cs = _cs_falso(tmp)
        ev = tmp / "XV VALERIA"
        final = pl.deliver_dir(ev, set())
        final.mkdir(parents=True)
        for k in range(3):
            (final / f"f{k}.jpg").write_bytes(b"jpg")
        time.sleep(0.05)
        out = ev / pl.PRES_DIR
        out.mkdir(parents=True)
        for k in ("horizontal", "vertical"):                                 # presentación ya al día
            (out / f"Presentación {k}.mp4").write_bytes(b"mp4")
        r, det, _a, _p = _present_con(cs, ev)                                # ya está todo: no se pide nada
        assert r == "done" and _llamadas(cs) == [], (r, _llamadas(cs))
        assert not (ev / pl.ALBUM_DIR).exists()
        # error de CineSlide en el video (sin licencia): RuntimeError con su texto, sin carpetas a medias
        mal = tmp / "mal"
        mal.mkdir()
        (mal / "CineSlide.py").write_text(_CINESLIDE_MCP_FALSO.replace(
            'txt(i, {"id": "v1", "estado": "en cola", "progreso": 0})',
            'txt(i, {"error": "Para crear el video CineSlide necesita una licencia activa"}, True)'), encoding="utf-8")
        for x in out.glob("*.mp4"):
            x.unlink()
        try:
            _present_con(mal, ev)
            raise AssertionError("tenía que fallar")
        except RuntimeError as exc:
            assert "licencia" in str(exc), exc
        assert not [x for x in ev.iterdir() if x.name.startswith(".")], list(ev.iterdir())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@prueba("CineSlide se cae AL CERRARSE (4-dic-2026: dos veces hoy, en Qt6Gui.dll, con los videos ya hechos y sin que "
        "RawFlow lo dijera): la presentación se entrega igual y el registro lo dice con su código legible")
def p104():
    import shutil
    import tempfile
    from rawflow import cineslide_mcp, pipeline as pl
    assert cineslide_mcp.exit_text(0xC0000005) == "0xC0000005, acceso a memoria no válido"
    assert cineslide_mcp.exit_text(-11) == "señal SIGSEGV" and cineslide_mcp.exit_text(3) == "código 3"
    tmp = Path(tempfile.mkdtemp(prefix="rf_mcp_"))
    try:
        cs = tmp / "cae"
        cs.mkdir()
        (cs / "CineSlide.py").write_text(_CINESLIDE_MCP_FALSO + "os._exit(3)\n", encoding="utf-8")   # se cae al cerrar
        ev = tmp / "BODA ANA Y LUIS"
        final = pl.deliver_dir(ev, set())
        final.mkdir(parents=True)
        for k in range(3):
            (final / f"f{k}.jpg").write_bytes(b"jpg")
        r, det, _a, _p = _present_con(cs, ev)
        assert sorted(x.name for x in (ev / pl.PRES_DIR).iterdir()) == ["Presentación horizontal.mp4",
                                                                       "Presentación vertical.mp4"], r
        avisos = [d for d in det if "CineSlide se cerró con un fallo" in d]
        assert len(avisos) == 1 and "código 3" in avisos[0], det
        bien = _cs_falso(tmp)                                             # el que se cierra bien: nada que decir
        ev2 = tmp / "XV VALERIA"
        fin2 = pl.deliver_dir(ev2, set())
        fin2.mkdir(parents=True)
        (fin2 / "f0.jpg").write_bytes(b"jpg")
        _r, det2, _a, _p = _present_con(bien, ev2)
        assert not [d for d in det2 if "se cerró con un fallo" in d], det2
        # no se cierra solo (sigue vivo tras cerrarle la conexión): lo cierra RawFlow y lo dice tal cual, sin «fallo»
        lento = tmp / "lento"
        lento.mkdir()
        (lento / "CineSlide.py").write_text(_CINESLIDE_MCP_FALSO + "import time\ntime.sleep(4)\n", encoding="utf-8")
        ev3 = tmp / "BODA LENTA"
        fin3 = pl.deliver_dir(ev3, set())
        fin3.mkdir(parents=True)
        (fin3 / "f0.jpg").write_bytes(b"jpg")
        orig = cineslide_mcp.CIERRE_S
        cineslide_mcp.CIERRE_S = 1.0
        try:
            _r, det3, _a, _p = _present_con(lento, ev3)
        finally:
            cineslide_mcp.CIERRE_S = orig
        assert (ev3 / pl.PRES_DIR / "Presentación horizontal.mp4").is_file(), det3
        av3 = [d for d in det3 if "CineSlide no se cerró solo en 1 s y lo cerró RawFlow" in d]
        assert len(av3) == 1 and not [d for d in det3 if "se cerró con un fallo" in d], det3
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@prueba("4.65: avisos de hardware (lector lento, CPU frenada por la BIOS), solape JPEGmini/CineSlide en lo estimado y "
        "fotogramas que se adaptan a lo que cuesta pintar")
def p105():
    from rawflow import anim, cpu_limite, timing
    G, M = 1024 ** 3, 1024 ** 2
    h = core.slow_reader_hint(20 * G, 20 * G, 20 * G / (40 * M))              # 20 GB a 40 MB/s (lo medido aquí)
    assert "40 MB/s" in h and "min menos" in h, h
    assert core.slow_reader_hint(20 * G, 20 * G, 20 * G / (150 * M)) == ""    # lector bueno: nada
    assert core.slow_reader_hint(1 * G, 1 * G, 100) == ""                     # poco: no se puede saber
    assert core.slow_reader_hint(4 * G, 40 * G, 100) == ""                    # casi todo era del mismo disco
    # medido aquí (5-dic-2026): poca carga 200-240 %, todos los núcleos 145 % desde el primer segundo (sin punta)
    luz = [230.0, 241, 219, 201, 186, 233, 212, 216, 199, 203, 229, 231]
    v = cpu_limite.verdict([(146, 145), (144, 144), (123, 119)], 2112, luz)
    assert "4,9 GHz con poca carga" in v and "se queda en 3,0 GHz" in v and "BIOS" in v, v
    assert cpu_limite.verdict([(215, 210), (212, 205)], 2112, luz) == ""        # sin límite: todos los núcleos ~210 %
    assert cpu_limite.verdict([(146, 145)], 2112, luz) == ""                    # un solo tramo: no se dice
    assert "%" in cpu_limite.verdict([(209, 120), (205, 118)])                  # punta y caída, sin referencia ni MHz
    w = cpu_limite.Watch()                                                      # tramos y poca carga, lectura a lectura
    st = [0.0, 0.0, []]
    for perf, util in [(230, 10)] * 12 + [(150, 100)] * 15 + [(220, 20)] + [(145, 98)] * 4 + [(225, 15)]:
        w.feed(perf, util, st)
    assert len(w.spans) == 1 and w.spans[0] == (150, 150) and len(w.light) == 14, (w.spans, len(w.light))
    w2 = cpu_limite.Watch()                                                     # arranca y para sin colgarse
    w2.start()
    assert w2.stop() == ""
    est = [10.0, 0, 0, 0, 0, 0, 600.0, 300.0]
    out = timing.overlap_mini(list(est), 200)
    assert out[7] == max(30.0, 300 - 0.7 * 300) and out[6] == 600, out
    assert timing.overlap_mini(list(est), 20)[7] == 300                       # pocas fotos: no va a la vez
    fb = anim.FrameBudget(9.0)
    for _ in range(80):
        fb.add(4.0)
    assert fb.interval(33) in (33, 50)                                        # barato: 30 fps (20 con batería)
    for _ in range(200):
        fb.add(30.0)
    assert fb.level == 2 and fb.interval(33) == 66, (fb.level, fb.cost)      # caro: baja hasta 15 fps
    for _ in range(300):
        fb.add(2.0)
    assert fb.level == 0, fb.level                                            # y vuelve a subir


_RFUI_FALSO = r'''
import json, sys
if len(sys.argv) > 1 and sys.argv[1] == "servidor":
    if "--viejo" in sys.argv[0:1] or VIEJO:
        print("uso: rfui ocr|shot|click"); sys.exit(2)
    for line in sys.stdin:
        a = json.loads(line)
        if a[0] == "shot":
            import time; time.sleep(30)
        print("orden " + " ".join(a)); print("segunda línea")
        print("\x1eFIN", flush=True)
    sys.exit(0)
print("cli " + " ".join(sys.argv[1:]))
'''


@prueba("4.65: rfui se queda abierto en el Mac y recibe las órdenes; con un rfui antiguo (sin «servidor») o colgado "
        "vuelve solo a un proceso por orden")
def p106():
    import tempfile
    from rawflow import imagen_ui
    tmp = Path(tempfile.mkdtemp(prefix="rf_rfui_"))
    try:
        def falso(nombre, viejo):
            py = tmp / f"{nombre}.py"
            py.write_text(_RFUI_FALSO.replace("VIEJO", str(viejo)), encoding="utf-8")
            if sys.platform == "win32":
                exe = tmp / f"{nombre}.cmd"
                exe.write_text(f'@"{sys.executable}" "{py}" %*\r\n', encoding="utf-8")
            else:
                exe = tmp / nombre
                exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{py}" "$@"\n', encoding="utf-8")
                exe.chmod(0o755)
            return str(exe)
        s = imagen_ui.RfuiServer(falso("nuevo", False))
        assert s.call(["ocr", "1"], 20) == "orden ocr 1\nsegunda línea"
        p1 = s.p.pid
        assert s.call(["click", "3", "4"], 20) == "orden click 3 4\nsegunda línea"
        assert s.p.pid == p1                                                  # el MISMO proceso
        assert s.call(["ask"], 20) is None and s.p.pid == p1                  # órdenes fuera de la lista: su proceso
        assert s.call(["shot", "x.png"], 1.0) is None and not s.dead          # colgado: se descarta (1 fallo)
        assert s.call(["key", "a"], 20) == "orden key a\nsegunda línea"       # y se vuelve a abrir
        s.close()
        v = imagen_ui.RfuiServer(falso("viejo", True))
        assert v.call(["ocr"], 20) is None and v.call(["ocr"], 20) is None
        assert v.dead and v.call(["ocr"], 20) is None                         # ya no lo intenta más
        os.environ["RAWFLOW_RFUI_SERVIDOR"] = "0"
        try:
            assert imagen_ui.RfuiServer(falso("nuevo2", False)).call(["ocr"], 20) is None
        finally:
            os.environ.pop("RAWFLOW_RFUI_SERVIDOR", None)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@prueba("4.65: en el Mac, 1 o 2 motores de Retouch4me según lo medido en ESE equipo (prueba 2, se queda con el más "
        "rápido y cada 6 eventos vuelve a probar el otro)")
def p107():
    import tempfile
    import types
    from rawflow import retouch_engine as re_
    tmp = Path(tempfile.mkdtemp(prefix="rf_motores_"))
    orig = re_.PACE_FILE
    import psutil
    orig_vm = psutil.virtual_memory
    try:
        re_.PACE_FILE = tmp / "m.json"
        psutil.virtual_memory = lambda: types.SimpleNamespace(total=32 * 1024 ** 3, available=20 * 1024 ** 3)
        assert re_.mac_engines(5) == 1                                        # pocas fotos: 1
        assert re_.mac_engines(300) == 2                                      # sin medir 2: se prueba
        re_.PACE_FILE.write_text('{"2": [30]}', encoding="utf-8")
        assert re_.mac_engines(300) == 1                                      # falta medir 1
        re_.PACE_FILE.write_text('{"1": [40, 41], "2": [30, 31, 29]}', encoding="utf-8")
        assert re_.mac_engines(300) == 2 and "2 → 30 s/foto" in re_.LAST_DECISION[0]
        re_.PACE_FILE.write_text('{"1": [30, 31, 29], "2": [40, 41, 42]}', encoding="utf-8")   # 6 eventos: explora
        assert re_.mac_engines(300) == 2 and "vuelvo a probar" in re_.LAST_DECISION[0]
        re_.PACE_FILE.write_text('{"1": [30, 31], "2": [40, 41, 42]}', encoding="utf-8")
        assert re_.mac_engines(300) == 1
        psutil.virtual_memory = lambda: types.SimpleNamespace(total=16 * 1024 ** 3, available=10 * 1024 ** 3)
        assert re_.mac_engines(300) == 1 and "memoria" in re_.LAST_DECISION[0]   # Mac de 16 GB: siempre 1
        re_.record_pace(2, 25.0, 300)                                         # en pruebas no se anota nada
        assert "25" not in re_.PACE_FILE.read_text(encoding="utf-8")
    finally:
        re_.PACE_FILE = orig
        psutil.virtual_memory = orig_vm
        shutil.rmtree(tmp, ignore_errors=True)


@prueba("4.65: la Selección IA reaprovecha lo medido mientras se copiaba, salvo si la foto cambió después",
        solo_win="la Selección mientras se copia es de Windows")
def p108():
    import tempfile
    from rawflow import seleccion_win as sw
    tmp = Path(tempfile.mkdtemp(prefix="rf_pre_"))
    pre = sw.Prefetch(2)
    try:
        pre._one = lambda path: ({"file": Path(path).name, "nitidez": 1.0}, b"huella")
        a, b, txt = tmp / "A_0001.NEF", tmp / "A_0002.NEF", tmp / "nota.txt"
        for f in (a, b, txt):
            f.write_bytes(b"raw" * 100)
        for f in (a, b, txt):
            pre.add(f)
        assert pre.count() == 2                                               # el .txt no se mide
        assert pre.take(str(a).upper()) == ({"file": "A_0001.NEF", "nitidez": 1.0}, b"huella")
        assert pre.take(str(a)) is None                                       # ya se usó
        time.sleep(0.05)
        b.write_bytes(b"otra" * 100)                                          # cambió: se vuelve a medir
        assert pre.take(str(b)) is None
        pre.add(a)
        pre.close()
        assert pre.take(str(a)) is None and pre.count() == 0
        # CLIP se carga ya con la copia: cada recorte con su número propio; el paso 2 lo hereda ya cargado
        import types
        hecho = {"add": [], "cancel": 0}
        falso = types.SimpleNamespace(add=lambda i, rgb: hecho["add"].append(i),
                                      cancel=lambda: hecho.__setitem__("cancel", hecho["cancel"] + 1))
        p2 = sw.Prefetch(1)
        p2._clip_tried, p2.clip = True, falso
        r1, r2, r3 = {"_clip": b"rgb"}, {"_clip": b"rgb"}, {"foto": "sin recorte"}
        for r in (r1, r2, r3):
            p2._clip_add(r)
        assert hecho["add"] == [sw.Prefetch.CLIP_BASE, sw.Prefetch.CLIP_BASE + 1], hecho
        assert r1 == {"_clip_id": sw.Prefetch.CLIP_BASE} and r3 == {"foto": "sin recorte"}, (r1, r3)
        assert p2.handoff_clip() is falso and p2.clip is None
        p2.close()
        assert hecho["cancel"] == 0                                           # ya es del paso 2: no se cierra
        p3 = sw.Prefetch(1)
        p3._clip_tried, p3.clip = True, falso
        p3.close()
        assert hecho["cancel"] == 1                                           # nadie lo usó: se cierra
    finally:
        pre.close()
        shutil.rmtree(tmp, ignore_errors=True)


@prueba("4.65: «pantalla quieta» en vez de esperas fijas: sigue en cuanto no cambia, nunca más que la espera de antes",
        solo_win="captura de pantalla de Windows")
def p109():
    from rawflow import winscreen as ws
    orig = ws.capture
    try:
        ws.capture = lambda rect: (0, 0, 10, 10, bytes(400))                 # quieta
        t = ws.wait_stable((0, 0, 10, 10), 0.5, 4.0, settle=0.4)
        assert 0.5 <= t < 1.5, t
        n = [0]

        def cambia(rect):
            n[0] += 1
            return 0, 0, 10, 10, bytes([n[0] % 256]) * 400
        ws.capture = cambia                                                   # se mueve sin parar: lo de antes
        t = ws.wait_stable((0, 0, 10, 10), 0.2, 1.2, settle=0.4)
        assert 1.2 <= t < 1.8, t

        def falla(rect):
            raise OSError("sin pantalla")
        ws.capture = falla
        t0 = time.monotonic()
        assert ws.wait_stable(None, 0.2, 0.6) == 0.6 and time.monotonic() - t0 >= 0.55
        assert ws.wait_stable(None, 0.2, 5.0, should_stop=lambda: True) < 0.2
    finally:
        ws.capture = orig


@prueba("4.65: resumen final con barras real contra estimado y la ventana que se acuerda de su sitio")
def p110():
    import tempfile
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QMainWindow
    QApplication.instance() or QApplication([])
    from rawflow import app
    line = app.compare_line(["Mover", "DxO", "Imagen"], [125.0, None, 3600.0], [100.0, 50.0, 3000.0])
    assert line.startswith("Tiempos: Mover") and "DxO" not in line and "estimado" in line, line
    assert app.compare_line(["Mover"], [0.2], [10.0]) == ""
    bar = app.CompareBar()
    bar.resize(200, app.CompareBar.H)
    bar.set(130.0, 100.0, 200.0)
    img = bar.grab().toImage()
    c = img.pixelColor(20, 2)
    assert c.red() > 200 and c.green() > 140 and c.blue() < 120, c.name()     # barra ámbar: tardó un 30 % más
    bar.clear()
    assert bar.scale == 0
    tmp = Path(tempfile.mkdtemp(prefix="rf_ventana_"))
    try:
        w = QMainWindow()
        w.settings = QSettings(str(tmp / "s.ini"), QSettings.Format.IniFormat)
        assert app.restore_window(w) is False                                 # primera vez: maximizada
        w.setGeometry(60, 80, 500, 400)
        w.settings.setValue("ventana", w.saveGeometry())
        w.settings.setValue("ventana_max", False)
        w2 = QMainWindow()
        w2.settings = w.settings
        ok = app.restore_window(w2)
        assert ok and w2.geometry().size() == w.geometry().size(), (ok, w2.geometry())
        w.settings.setValue("ventana_max", True)                              # la cerraste maximizada: maximizada
        w3 = QMainWindow()
        w3.settings = w.settings
        assert app.restore_window(w3) is False
        w.settings.setValue("ventana_max", False)
        w.settings.setValue("ventana", b"basura")                             # guardado roto: maximizada, sin fallar
        assert app.restore_window(w3) is False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@prueba("4.65: memoria con varios eventos: las fotos del siguiente ya se copiaron mientras iba el anterior → su paso 1 "
        "no copia nada, no ensucia la velocidad aprendida y expulsa la memoria si era el último")
def p111():
    from rawflow.pipeline import Pipeline, STEP_MOVE, RAW_DIR
    ev = td.fresh("p111")
    raw = ev / RAW_DIR
    raw.mkdir(parents=True)
    for k in range(12):
        (raw / f"DSC_{k:04d}.NEF").write_bytes(b"nef" * 100)
    p = Pipeline(ev, [], DXO, "CINEMA", [], 0)
    dicho, soltadas = [], []
    p.detail.connect(dicho.append)
    p.ejected.connect(soltadas.append)
    p.premoved = True
    p.eject = []
    assert p._move() == "done" and p.summary["moved"] == 12, (p.summary, dicho)
    assert STEP_MOVE in p.no_learn
    assert any("12 fotos ya en «Original» (copiadas mientras se procesaba el evento anterior)" in d for d in dicho), dicho
    assert not soltadas
    # sin copia adelantada (un evento normal sin memoria delante): como siempre, «ya estaban»
    p2 = Pipeline(ev, [], DXO, "CINEMA", [], 0)
    assert p2._move() == "skip" and STEP_MOVE not in p2.no_learn
    # el aviso del lector lento sale de lo medido en el paso 1
    G = 1024 ** 3
    assert core.slow_reader_hint(8 * G, 8 * G, 8 * G / (38 * 1024 ** 2)).startswith("La memoria se leyó a 38 MB/s")


@prueba("4.65: JPEGmini a la vez que CineSlide: CineSlide lee una COPIA (JPEGmini reemplaza las de verdad), solo con "
        "40 fotos o más; el paso 8 recoge su resultado o su error, y RAWFLOW_MINI_A_LA_VEZ=0 lo apaga")
def p112():
    from rawflow import jpegmini_win as jm
    from rawflow.pipeline import Pipeline, STEP_MINI, deliver_dir
    ev = td.fresh("p112")
    final = deliver_dir(ev, set())
    final.mkdir(parents=True)
    for k in range(1, 46):
        (final / f"{k}.jpg").write_bytes(b"\xff\xd8" + bytes([k]) * 5000 + b"\xff\xd9")
    llamadas = []

    def run_falso(folder, log, progress=None, should_stop=None, live_set=None):
        llamadas.append(Path(folder))
        time.sleep(0.3)
        if modo["v"] == "falla":
            raise jm.JPEGminiError("JPEGmini no pudo con 1 (failed).")
        return {"n": 45, "optimized": 45, "already": 0, "bytes_in": 225_000, "bytes_out": 90_000, "seconds": 0.3}
    modo = {"v": "bien"}
    orig = (jm.available, jm.pending, jm.setup_problem, jm.run, jm.close)
    try:
        jm.available, jm.setup_problem = (lambda: (True, "")), (lambda: "")
        jm.pending = lambda f: sorted(Path(f).glob("*.jpg"))
        jm.run, jm.close = run_falso, (lambda **k: None)
        p = Pipeline(ev, [], DXO, "CINEMA", [], 0)
        dicho = []
        p.detail.connect(dicho.append)
        p._verify_step = lambda *a, **k: None
        src = p._mini_alongside(final)
        assert src != final and src.parent == ev and src.name.startswith(".presentacion-fotos-"), src
        assert sorted(x.name for x in src.iterdir()) == sorted(x.name for x in final.iterdir())
        assert (src / "7.jpg").read_bytes() == (final / "7.jpg").read_bytes()
        assert not (src / "7.jpg").samefile(final / "7.jpg")                  # copia de verdad, no un enlace
        assert p._mini_busy()
        assert p._jpegmini() == "done" and llamadas == [final]                # el paso 8 recoge lo hecho a la vez
        assert STEP_MINI in p.no_learn and p.summary["jpegmini"]["optimized"] == 45
        assert any("a la vez que CineSlide" in d for d in dicho), dicho
        shutil.rmtree(src)
        modo["v"] = "falla"                                                   # su error sale en el paso 8
        p2 = Pipeline(ev, [], DXO, "CINEMA", [], 0)
        p2._verify_step = lambda *a, **k: None
        src2 = p2._mini_alongside(final)
        try:
            p2._jpegmini()
            raise AssertionError("el error de JPEGmini se perdió")
        except jm.JPEGminiError as e:
            assert "failed" in str(e)
        shutil.rmtree(src2, ignore_errors=True)
        for k in range(6, 46):                                                # pocas fotos: uno detrás de otro
            (final / f"{k}.jpg").unlink()
        p3 = Pipeline(ev, [], DXO, "CINEMA", [], 0)
        assert p3._mini_alongside(final) == final and p3._mini_alongside_wait() is None
        os.environ["RAWFLOW_MINI_A_LA_VEZ"] = "0"
        try:
            for k in range(6, 46):
                (final / f"{k}.jpg").write_bytes(b"\xff\xd8x\xff\xd9")
            assert Pipeline(ev, [], DXO, "CINEMA", [], 0)._mini_alongside(final) == final
        finally:
            os.environ.pop("RAWFLOW_MINI_A_LA_VEZ", None)
        assert not list(ev.glob(".presentacion-fotos-*"))
    finally:
        jm.available, jm.pending, jm.setup_problem, jm.run, jm.close = orig


@prueba("(7-dic-2026) Solo Selección IA (DxO apagado) + carpeta arrastrada: se analiza EN SU SITIO, las malas van a "
        "«Descartadas» de su misma carpeta (cada subcarpeta la suya), las buenas no se mueven, nada se borra; con DxO "
        "encendido o una memoria, el evento normal; y un evento con DxO apagado acaba tras la Selección")
def p114():
    import types
    from rawflow import app as ra, descartar, seleccion
    from rawflow import pipeline as pl
    from rawflow.core import STEP_DXO, STEP_SEL
    base = td.fresh("p114")
    for n in ("A.CR2", "B.CR2", "C.CR2", "nota.txt"):
        td.write(base / n, b"R" * 10)
    td.write(base / "Sub" / "D.CR2", b"R" * 10)
    td.write(base / "Sub" / "E.CR2", b"R" * 10)
    td.write(base / "Descartadas" / "VIEJA.CR2", b"R" * 10)          # lo ya apartado no se vuelve a mirar
    g = descartar.groups({str(base): [str(base)]})
    assert {k.name: sorted(v) for k, v in g.items()} == {"p114": ["A.CR2", "B.CR2", "C.CR2"], "Sub": ["D.CR2", "E.CR2"]}, g
    g = descartar.groups({"sueltas": [str(base / "A.CR2"), str(base / "Sub" / "E.CR2")]})   # fotos sueltas: solo esas
    assert {k.name: sorted(v) for k, v in g.items()} == {"p114": ["A.CR2"], "Sub": ["E.CR2"]}, g
    # la decisión, de mentira (la de verdad se midió con 55 RAW de una boda: 4 repetidas apartadas en 53 s)
    orig = (seleccion.engine, seleccion.decide, seleccion.rescue_requests)
    import rawflow.seleccion_win as sw
    orig_an = sw.analyze
    try:
        seleccion.engine = lambda quick=False: "win"
        sw.analyze = lambda paths, *a, **k: [{"foto": Path(x).name} for x in paths]
        seleccion.rescue_requests = lambda rows: {}
        seleccion.decide = lambda rows: {r["foto"]: "repetida: prueba" for r in rows if r["foto"] in ("B.CR2", "D.CR2")}
        w = descartar.CullWorker({str(base): [str(base)]})
        out = {}
        w.finished_cull.connect(lambda r, e: out.update(r=r, e=e))
        w.run()
        assert out["e"] == "" and out["r"]["buenas"] == 3 and out["r"]["descartadas"] == 2, out
        assert sorted(p.name for p in (base / "Descartadas").iterdir()) == ["B.CR2", "VIEJA.CR2", "motivos.txt"]
        assert sorted(p.name for p in (base / "Sub" / "Descartadas").iterdir()) == ["D.CR2", "motivos.txt"]
        assert (base / "A.CR2").exists() and (base / "C.CR2").exists() and (base / "Sub" / "E.CR2").exists()
        assert not (base / "Fotos buenas").exists() and not (base / "Fotos malas").exists()
        (base / "Descartadas" / "B.CR2").replace(base / "B.CR2")        # la devuelves: no se vuelve a apartar
        w = descartar.CullWorker({str(base): [str(base)]})
        w.finished_cull.connect(lambda r, e: out.update(r=r, e=e))
        w.run()
        assert (base / "B.CR2").exists() and out["r"]["descartadas"] == 0, out
    finally:
        seleccion.engine, seleccion.decide, seleccion.rescue_requests = orig
        sw.analyze = orig_an
    # cuándo se hace en el sitio
    win = types.SimpleNamespace(cards={"c": types.SimpleNamespace(selected=True)}, dropped={"c": ["x"]},
                                steps_off={STEP_DXO}, sel_engine="win")
    assert ra.MainWindow._cull_wanted(win)
    win.steps_off = set()                                               # todo encendido: el evento normal
    assert not ra.MainWindow._cull_wanted(win)
    win.steps_off = {STEP_DXO, STEP_SEL}                                # sin análisis: el evento normal (solo Mover)
    assert not ra.MainWindow._cull_wanted(win)
    win.steps_off, win.dropped = {STEP_DXO}, {}                         # una memoria: nunca en el sitio
    assert not ra.MainWindow._cull_wanted(win)
    # evento con DxO apagado: los pasos 3-8 salen «off» sin llamar a nada
    llamados = []
    marca = lambda n: (lambda: llamados.append(n) or "done")            # noqa: E731
    ev = td.fresh("p114ev")
    dicho = []
    nada = lambda *a, **k: None                                         # noqa: E731
    falso = types.SimpleNamespace(
        start_at=0, ev_dir=ev, _stop=False, _quitter=None, summary={}, off=pl.effective_off({STEP_DXO}),
        step=types.SimpleNamespace(emit=lambda *a: dicho.append(a)), finished_all=types.SimpleNamespace(emit=nada),
        detail=types.SimpleNamespace(emit=nada), progress=types.SimpleNamespace(emit=nada), _verify_step=nada,
        _emit_check=nada, _join_archiver=nada, _audit_imagen=marca("audit"), _final_check=marca("final"),
        _close_apps=nada, _clean_traces=nada, _rename_dngs=nada, _with_retries=lambda i, fn: fn(),
        _mend_cut=lambda i, fn, st: st,
        _move=marca("mover"),
        _select=marca("sel"), _dxo=marca("dxo"), _imagen=marca("img"), _retouch=marca("ret"),
        _luminar=marca("lum"), _present=marca("pres"), _jpegmini=marca("mini"))
    pl.Pipeline._run_steps(falso)
    assert llamados == ["mover", "sel"], llamados
    assert [s for k, s in dicho if k >= STEP_DXO and k != STEP_SEL and s != "run"] == ["off"] * (len(pl.STEPS) - STEP_DXO - 1), dicho


@prueba("(7-dic-2026) Ajuste «Modo selección»: el centro dice «Arrastra tu carpeta» (sin nombre ni Empezar); al soltar "
        "una carpeta se analiza YA en su sitio (sin tarjeta) y las malas van a «Descartadas»; apagado, vuelve el lobby")
def p115():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from rawflow import app as ra, core, seleccion
    import rawflow.seleccion_win as sw
    base = td.fresh("p115")
    for n in ("A.CR2", "B.CR2", "C.CR2"):
        td.write(base / "Fotos" / n, b"R" * 10)
    orig = (seleccion.engine, seleccion.decide, seleccion.rescue_requests, sw.analyze, core.reveal_in_file_manager)
    abiertas = []
    try:
        seleccion.engine = lambda quick=False: "win"
        sw.analyze = lambda paths, *a, **k: [{"foto": Path(x).name} for x in paths]
        seleccion.rescue_requests = lambda rows: {}
        seleccion.decide = lambda rows: {"B.CR2": "repetida: prueba"}
        core.reveal_in_file_manager = abiertas.append
        w = ra.MainWindow()
        w.btn_auto.blockSignals(True)
        w.btn_auto.setChecked(False)
        w.btn_auto.blockSignals(False)
        w._log = lambda m: None
        w.show()
        w.btn_sel.setChecked(True)
        app.processEvents()
        assert w.lobby_title.text() == w.SEL_TITLE and not w.go.isVisible() and not w.lobby_bar.isVisible()
        w._add_dropped([base / "Fotos"])
        assert w.cull is not None and not w.cards, w.status.text()
        t0 = time.monotonic()
        while w.cull.isRunning() and time.monotonic() - t0 < 20:
            app.processEvents()
            time.sleep(0.02)
        app.processEvents()
        assert sorted(p.name for p in (base / "Fotos" / "Descartadas").iterdir()) == ["B.CR2", "motivos.txt"]
        assert (base / "Fotos" / "A.CR2").exists() and "1 en «Descartadas»" in w.status.text(), w.status.text()
        assert abiertas == [base / "Fotos" / "Descartadas"], abiertas
        w.btn_sel.setChecked(False)
        app.processEvents()
        assert w.go.isVisible() and w.lobby_title.text() == w.LOBBY_TITLE
        w.shutdown()
        assert not w.threads_alive()
        w.close()
        w.deleteLater()
        app.processEvents()
    finally:
        seleccion.engine, seleccion.decide, seleccion.rescue_requests, sw.analyze, core.reveal_in_file_manager = orig


@prueba("(7-dic-2026, «no funciona»: arrastró «FOTOS FINALES», 596 JPG sin ningún RAW) El Modo selección también mira "
        "JPG/JPEG: se leen enteros, con la hora de la toma de su EXIF (sin ella no se ven las repetidas)",
        solo_win="el lector de fotos con OpenCV (seleccion_win) es de Windows")
def p116():
    import struct
    import cv2
    import numpy as np
    from rawflow import descartar, seleccion_win as sw
    base = td.fresh("p116")
    ok, enc = cv2.imencode(".jpg", np.full((300, 400, 3), 128, np.uint8))
    fecha = b"2026:11:28 20:54:44\x00"
    tiff = (b"II*\x00" + struct.pack("<I", 8)
            + struct.pack("<H", 1) + struct.pack("<HHII", 0x8769, 4, 1, 26) + struct.pack("<I", 0)
            + struct.pack("<H", 1) + struct.pack("<HHII", 0x9003, 2, len(fecha), 44) + struct.pack("<I", 0) + fecha)
    app1 = b"\xff\xe1" + struct.pack(">H", 2 + 6 + len(tiff)) + b"Exif\x00\x00" + tiff
    data = enc.tobytes()
    (base / "Final 1.jpg").write_bytes(data[:2] + app1 + data[2:])
    (base / "Final 2.JPEG").write_bytes(data)                                   # sin EXIF: se lee igual, sin hora
    img, info = sw.read_raw(str(base / "Final 1.jpg"))
    assert img is not None and img.shape[:2] == (300, 400), None if img is None else img.shape
    assert info.get("t") == time.mktime(time.strptime("2026:11:28 20:54:44", "%Y:%m:%d %H:%M:%S")), info
    img2, info2 = sw.read_raw(str(base / "Final 2.JPEG"))
    assert img2 is not None and "t" not in info2
    g = descartar.groups({str(base): [str(base)]})
    assert sorted(g[base]) == ["Final 1.jpg", "Final 2.JPEG"], g


@prueba("(7-dic-2026, «aún deja tomas en el piso» / «dejaste pasar fotos oscuras», con las medidas reales de 1 (357), "
        "(358), (359) y (133) de «28 NOV BODA») Al piso con la gente solo asomando por arriba y JPG con las caras casi "
        "negras: se apartan aunque sean la única de su momento; la pista de baile y un RAW oscuro, no")
def p117():
    from rawflow import seleccion as S
    cara = lambda y, w=0.04, lum=120.0, conf=0.9: {"x": 0.4, "y": y, "w": w, "h": w * 1.3, "lum": lum, "conf": conf}  # noqa: E731
    base = {"lum": 150.0, "negro": 1.0, "quemado": 0.0, "desv": 55.0, "nit": 200.0, "nitz": 2.0}
    filas = {
        "1 (357).jpeg": {**base, "clip_suelo": 0.131, "caras": [cara(-0.02, 0.058, 93, 0.62)]},
        "1 (358).jpeg": {**base, "clip_suelo": 0.806, "caras": [cara(0.03), cara(0.02), cara(0.01)]},
        "1 (359).jpeg": {**base, "clip_suelo": 0.996, "caras": [cara(-0.04, 0.1, 149, 0.66)]},
        "1 (133).jpg": {**base, "lum": 38.7, "negro": 34.6, "clip_suelo": 0.001,
                        "caras": [cara(0.4, 0.04, 13.9), cara(0.4, 0.042, 18.0), cara(0.4, 0.051, 17.6)]},
        "PISTA.CR2": {**base, "clip_suelo": 0.91, "caras": [cara(0.33), cara(0.35)]},          # pista LED: se queda
        "NOCHE.CR2": {**base, "lum": 38.7, "negro": 34.6, "caras": [cara(0.4, 0.05, 15.0)]},   # RAW: se revela
        "SALON.jpeg": {**base, "lum": 57.0, "negro": 21.0, "caras": [cara(0.4, 0.04, 28.7)]},  # luz cálida: se queda
    }
    for n, r in filas.items():
        r["foto"], r["personas"] = n, len(r["caras"])
    assert S._accidental(filas["1 (357).jpeg"]).startswith("toma al piso")
    assert S._accidental(filas["1 (358).jpeg"]).startswith("toma al piso")
    assert S._accidental(filas["1 (359).jpeg"]).startswith("toma al piso")
    assert S._accidental(filas["1 (133).jpg"]).startswith("oscura")
    for n in ("PISTA.CR2", "NOCHE.CR2", "SALON.jpeg"):
        assert S._accidental(filas[n]) == "", (n, S._accidental(filas[n]))
    assert S.kind("oscura: las caras casi no se ven (foto ya terminada)") != S.kind("repetida: x")
    assert any("oscura: las caras casi".startswith(p) for p in S.NOT_A_MOMENT)      # ni siendo la única se rescata


@prueba("(7-dic-2026, «una animación que vaya viéndose las fotos que analiza y la decisión») La vista del Modo selección: "
        "enseña la última foto que llega (sin cola), luego el desfile de descartadas y se queda QUIETA al acabar")
def p118():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from rawflow.cullview import CullView
    from rawflow import cullview as cvm
    v = CullView()
    v.resize(1100, 400)
    v.show()
    v.start(5, "Boda")
    im = QImage(120, 90, QImage.Format.Format_RGB32)                # (sin OpenCV: también corre en el Mac)
    im.fill(QColor(90, 90, 90))
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    im.save(buf, "JPG")
    jpg = bytes(ba)
    for k in range(5):
        v.add(f"F{k}.jpg", jpg, [(0.4, 0.2, 0.1, 0.13)])
    v._tick()
    assert v.done == 5 and [s[0] for s in v.shown] == ["F4.jpg"], v.shown          # llegan 5 de golpe: solo la última
    v.grab()
    v.finish({"buenas": 3, "descartadas": 2, "motivos": {"F1.jpg": "repetida: x", "F3.jpg": "toma al piso"}})
    assert v.parade == ["F1.jpg", "F3.jpg"] or cvm.T.reduce_motion()
    v.grab()
    v.t_result -= 60                                                                # mucho después: quieta
    v._tick()
    assert not v.timer.isActive()
    v.grab()
    v.close()
    app.processEvents()


@prueba("(7-dic-2026, «agrega otra IA local para que analice más las tomas») Gemma ve la foto borrosa: se aparta si hay "
        "gente (1-12 caras) y ninguna cara principal está nítida; nunca los detalles sin caras, la pista de baile llena "
        "ni la foto con la cara nítida (el velo); y como borrosa, ni siendo la única del momento se rescata")
def p119():
    from rawflow import seleccion as S
    cara = lambda nitn, px=400: {"x": 0.4, "y": 0.3, "w": 0.1, "h": 0.13, "px": px, "nitn": nitn, "conf": 0.9,  # noqa: E731
                                 "lum": 120.0, "ojoD": 0.3, "ojoI": 0.3, "calidad": 0.6}
    base = {"lum": 150.0, "negro": 1.0, "quemado": 0.0, "desv": 55.0, "nit": 200.0, "nitz": 2.0, "clip_borrosa": 0.05}
    filas = {
        "NOVIA_MOVIDA.jpg": {**base, "gemma_borrosa": 0.97, "caras": [cara(0.21), cara(0.15), cara(0.1)]},
        "FOCO_PLANTA.jpg": {**base, "gemma_borrosa": 0.68, "caras": [cara(0.085), cara(0.05)]},
        "ANILLO.jpg": {**base, "gemma_borrosa": 0.99, "caras": []},                                  # detalle
        "PISTA.jpg": {**base, "gemma_borrosa": 0.99, "caras": [cara(0.1, 200)] * 24},               # baile
        "VELO.jpg": {**base, "gemma_borrosa": 0.98, "caras": [cara(0.64, 1600)]},                    # estilo
        "DUDA.jpg": {**base, "gemma_borrosa": 0.50, "caras": [cara(0.1)]},                           # no basta
        "SIN_GEMMA.jpg": {**base, "caras": [cara(0.3)]},                                             # como antes
    }
    for n, r in filas.items():
        r["foto"], r["personas"] = n, len(r["caras"])
    for n in ("NOVIA_MOVIDA.jpg", "FOCO_PLANTA.jpg"):
        assert S._zone_blur(filas[n]).startswith(S.BLUR_WHY) and "Gemma" in S._zone_blur(filas[n]), n
    for n in ("ANILLO.jpg", "PISTA.jpg", "VELO.jpg", "DUDA.jpg", "SIN_GEMMA.jpg"):
        assert "Gemma" not in S._zone_blur(filas[n]), (n, S._zone_blur(filas[n]))
    assert any(S._zone_blur(filas["NOVIA_MOVIDA.jpg"]).startswith(p) for p in S.NOT_A_MOMENT)   # no se rescata


@prueba("(7-dic-2026) Gemma sin Pillow: cada foto va ya del tamaño de Gemma 4 (≤ 2.520 trozos de 16 px, múltiplo de 48) "
        "y la entrada se arma igual que su procesador (trozos, posiciones, un <|image|> por cada 3×3 entre <|image> e "
        "<image|>); con RAWFLOW_GEMMA=0 no se usa", solo_win="Gemma de CineCaptions (y numpy/OpenCV) es de Windows")
def p120():
    import numpy as np
    from rawflow import gemma_run as R, gemma_win as G
    for h, w, esp in ((4000, 6000, (624, 960)), (6000, 4000, (960, 624)), (1600, 1600, (768, 768)), (300, 6000, (144, 3552))):
        assert G.tamano(h, w) == esp, (h, w, G.tamano(h, w))
        th, tw = G.tamano(h, w)
        assert th % 48 == 0 and tw % 48 == 0 and (th // 16) * (tw // 16) <= 2520
    png = G.prep(np.full((1067, 1600, 3), (10, 20, 30), np.uint8))                              # espera en PNG
    im = G._rgb(png)
    assert isinstance(png, bytes) and im.shape == (624, 960, 3) and tuple(im[5, 5]) == (30, 20, 10)  # y sale en RGB
    ruido = np.random.default_rng(7).integers(0, 256, (624, 960, 3), dtype=np.uint8)            # ya de su tamaño:
    assert np.array_equal(G._rgb(G.prep(ruido)), ruido[:, :, ::-1])                             # sin pérdida (JPEG no)

    class Tok:
        image_token, boi_token, eoi_token = "<|image|>", "<|image>", "<image|>"

        def __call__(self, textos, **k):
            self.textos = textos
            return {"input_ids": None}
    tok = Tok()
    a = np.arange(48 * 96 * 3, dtype=np.uint8).reshape(48, 96, 3)
    t, pv, pos = R.entradas(tok, "<bos>user <|image|>Pregunta", [a], np)
    assert pv.shape == (1, 2520, 768) and pos.shape == (1, 2520, 2)
    assert pos[0, 6].tolist() == [0, 1] and pos[0, 17].tolist() == [5, 2] and pos[0, 18].tolist() == [-1, -1]                    # 3×6 trozos, luego relleno
    assert abs(pv[0, 0, 0] - a[0, 0, 0] / 255) < 1e-6 and abs(pv[0, 0, 3] - a[0, 1, 0] / 255) < 1e-6
    assert tok.textos[0] == "<bos>user <|image>" + "<|image|>" * 2 + "<image|>Pregunta"         # 18 trozos / 9
    viejo = os.environ.get("RAWFLOW_GEMMA")
    os.environ["RAWFLOW_GEMMA"] = "0"
    try:
        assert not G.available() and G.Gemma.start() is None
    finally:
        if viejo is None:
            os.environ.pop("RAWFLOW_GEMMA", None)
        else:
            os.environ["RAWFLOW_GEMMA"] = viejo


@prueba("(7-dic-2026, «aplica todo») La mejor de cada ráfaga con Gemma: entre dos casi iguales se queda la que Gemma ve "
        "nítida si la otra la ve movida; 0,97 contra 0,94 de «buena» es ruido y no cambia nada; y de un momento todo "
        "malo, la menos mala es la que Gemma no ve borrosa")
def p121():
    from rawflow import seleccion as S
    cara = lambda nitn=0.5: {"x": 0.4, "y": 0.3, "w": 0.1, "h": 0.13, "px": 400, "nitn": nitn, "conf": 0.9,  # noqa: E731
                             "lum": 120.0, "ojoD": 0.3, "ojoI": 0.3, "calidad": 0.6}
    base = {"lum": 150.0, "negro": 1.0, "quemado": 0.0, "desv": 55.0, "nit": 200.0, "nitz": 2.0}

    def filas(g0, g1, a0=0.9, a1=0.9, q0=0.6, q1=0.6):
        rs = [{**base, "foto": "A.jpg", "caras": [{**cara(), "calidad": q0}], "gemma_borrosa": g0, "gemma": [a0, g0] + [0] * 5},
              {**base, "foto": "B.jpg", "caras": [{**cara(), "calidad": q1}], "gemma_borrosa": g1, "gemma": [a1, g1] + [0] * 5}]
        for r in rs:
            r["personas"] = 1
        return rs
    assert S.best_of(filas(0.9, 0.05, q0=0.7), [0, 1])[0][0] == 1          # A mejor cara, pero Gemma la ve movida
    assert S.best_of(filas(0.05, 0.05, a0=0.94, a1=0.97, q0=0.62), [0, 1])[0][0] == 0   # ruido: manda la cara
    assert S.best_of(filas(0.05, 0.05, a0=0.30, a1=0.97, q0=0.62), [0, 1])[0][0] == 1   # diferencia clara: Gemma
    sin = filas(0.9, 0.05, q0=0.7)
    for r in sin:
        r.pop("gemma"), r.pop("gemma_borrosa")
    assert S.best_of(sin, [0, 1])[0][0] == 0                                  # sin Gemma (Mac): como antes
    a, b = filas(0.9, 0.1)
    why = "ojos medio cerrados"
    assert S._least_bad(b, why) > S._least_bad(a, why)


@prueba("(7-dic-2026, «aplica todo») Lo ya analizado se recuerda: la misma foto (nombre, tamaño y fecha) no se mide otra "
        "vez, aunque se mueva de carpeta; editada, sí; con otra versión de RawFlow se empieza de cero",
        solo_win="la caché es del motor de Windows")
def p122():
    import tempfile
    from rawflow import seleccion_win as W
    d = Path(tempfile.mkdtemp(prefix="rf_cache_"))
    viejo = os.environ.get("RAWFLOW_CACHE_DIR")
    os.environ["RAWFLOW_CACHE_DIR"] = str(d)
    try:
        f = d / "IMG_1.CR2"
        f.write_bytes(b"x" * 100)
        c = W.Cache.open()
        c.save([(str(f), {"foto": "IMG_1.CR2", "nit": 3.0}, ("huella", 1), {"borrosa": 0.1}, {"p": [0.9] + [0.0] * 6})])
        got = c.load([str(f)])[str(f)]
        assert got["o"]["nit"] == 3.0 and got["cur"] == ("huella", 1) and got["gemma"]["p"][0] == 0.9
        from rawflow import clip_win
        hay_dino, clip_win._DINO = clip_win._DINO, False                 # (15-dic-2026) sin DINOv2 (ver pa27)
        try:
            assert W._cache_ok(got, True, True) and not W._cache_ok({**got, "gemma": None}, None, True)
        finally:
            clip_win._DINO = hay_dino
        sub = d / "Descartadas"
        sub.mkdir()
        os.replace(f, sub / f.name)                                   # moverla no cambia nada
        assert str(sub / f.name) in c.load([str(sub / f.name)])
        (sub / f.name).write_bytes(b"y" * 101)                       # editarla, sí
        assert not c.load([str(sub / f.name)])
        c.close()
        c2 = W.Cache.open()
        c2.ver = "otra"
        assert not c2.load([str(sub / f.name)])
        c2.close()
        os.environ["RAWFLOW_CACHE"] = "0"
        assert W.Cache.open() is None
    finally:
        os.environ.pop("RAWFLOW_CACHE", None)
        if viejo is None:
            os.environ.pop("RAWFLOW_CACHE_DIR", None)
        else:
            os.environ["RAWFLOW_CACHE_DIR"] = viejo


@prueba("(7-dic-2026, «aplica todo») Revisar y corregir: «Recuperar» en «Descartadas» devuelve la foto a su carpeta; la "
        "buena de su momento es la que dice el motivo (o la más cercana); y cada foto que recuperas queda anotada UNA "
        "vez con su motivo y sus medidas, para afinar la IA")
def p123():
    import tempfile
    from rawflow import seleccion as S
    d = Path(tempfile.mkdtemp(prefix="rf_corr_"))
    for n in ("FOTO 1.jpg", "FOTO 2.jpg", "FOTO 3.jpg"):
        (d / n).write_bytes(b"j")
    rows = [{"foto": "FOTO 2.jpg", "nit": 1.5, "gemma_borrosa": 0.8}]
    dec = {"FOTO 2.jpg": "repetida: se queda FOTO 3 (la mejor de las dos: casi idénticas)"}
    S.apply(d, dec, "Descartadas")
    S.remember(d, rows, dec)
    bad = d / "Descartadas" / "FOTO 2.jpg"
    assert bad.exists() and S.bad_photos(d, "Descartadas", {".jpg"})[0][0] == bad
    assert S.kept_partner(d, bad, dec["FOTO 2.jpg"], "Descartadas", {".jpg"}).name == "FOTO 3.jpg"
    assert S.kept_partner(d, bad, "movida", "Descartadas", {".jpg"}) is not None       # la más cercana
    assert S.restore(d, ["FOTO 2.jpg"], "Descartadas") == 1 and (d / "FOTO 2.jpg").exists()
    corr = [r for r in S._read(S.CORRECCIONES_FILE) if r["carpeta"] == str(d)]
    assert len(corr) == 1 and corr[0]["motivo"].startswith("repetida") and corr[0]["fila"]["nit"] == 1.5
    assert S.note_corrections(d, S.kept_restored(d, "Descartadas"), "Descartadas") == 0   # una vez cada una
    assert S.corrections_summary().get("repetida", 0) >= 1


@prueba("(7-dic-2026, «Por todo») Entre tomas casi iguales, la que Gemma ve con ojos cerrados va detrás (solo desempata: "
        "mandan los ojos medidos); y al revisar, lo que vio Gemma de cada apartada, con las dudosas (las ve buenas) "
        "primero")
def p124():
    import tempfile
    from rawflow import seleccion as S
    cara = {"x": 0.4, "y": 0.3, "w": 0.1, "h": 0.13, "px": 400, "nitn": 0.5, "conf": 0.9, "lum": 120.0,
            "ojoD": 0.3, "ojoI": 0.3, "calidad": 0.6}
    base = {"lum": 150.0, "negro": 1.0, "quemado": 0.0, "desv": 55.0, "nit": 200.0, "nitz": 2.0, "personas": 1}
    g = lambda a, c: [a, 0.01, c, 0, 0, 0, 0]  # noqa: E731
    rs = [{**base, "foto": "A.jpg", "caras": [{**cara, "calidad": 0.7}], "gemma_borrosa": 0.01, "gemma": g(0.5, 0.9)},
          {**base, "foto": "B.jpg", "caras": [dict(cara)], "gemma_borrosa": 0.01, "gemma": g(0.9, 0.02)}]
    assert S.best_of(rs, [0, 1])[0][0] == 1                       # A mejor cara, pero Gemma la ve con ojos cerrados
    rs[1]["caras"][0].update(ojoD=0.02, ojoI=0.02)                # B con los ojos cerrados MEDIDOS: manda la medida
    assert S.best_of(rs, [0, 1])[0][0] == 0
    assert S.ai_view({"gemma": g(0.9, 0.0)}, "con ojos cerrados")[1] >= S.GEMMA_DOUBT          # dudosa
    assert S.ai_view({"gemma": [0.1, 0.95, 0, 0, 0, 0, 0]}, "desenfocada o movida") == ("Gemma: 95 % movida", 0.0)
    assert S.ai_view({"gemma": [0.1, 0.05, 0, 0.8, 0, 0, 0]}, "desenfocada o movida")[1] == 0.1   # no lo confirma
    assert S.ai_view({"gemma": g(0.99, 0)}, "repetida: se queda X") == ("", 0.0)
    assert S.ai_view({}, "desenfocada o movida") == ("", 0.0)                                   # Mac, sin Gemma
    d = Path(tempfile.mkdtemp(prefix="rf_ia_"))
    S.remember(d, [{"foto": "X.jpg", "gemma": g(0.9, 0)}], {"X.jpg": "ojos cerrados"})
    assert S.ai_rows(Path(str(d) + os.sep))["X.jpg"]["gemma"][0] == 0.9


@prueba("(7-dic-2026) Borrar los originales: solo el RAW con su DNG de DxO COMPLETO; el de la mala se cambia por su DNG "
        "en «Fotos malas» (con su motivo); sin DNG o con el DNG cortado, el RAW se queda")
def p125():
    from rawflow import seleccion as S
    ev = td.fresh("p125")
    raw, dngs = ev / core.RAW_SUBFOLDER, ev / core.OUTPUT_SUBFOLDER
    for n in ("A.CR2", "B.CR2", "C.CR2", "D.CR2", "E.DNG"):
        td.write(raw / n, b"R" * 50)
    td.write(raw / "A.xmp", b"x")
    S.apply(raw, {"B.CR2": "con ojos cerrados"})
    S.move_rest_to_good(raw)
    assert (raw / core.BAD_SUBFOLDER / "B.CR2").exists() and (raw / core.GOOD_SUBFOLDER / "A.xmp").exists()
    for b in ("A", "B", "E"):                                            # E: DNG de la cámara, y su DNG de DxO
        td.write(dngs / f"{b}-DxO_DeepPRIME XD3.dng", td._mini_dng())
    td.write(dngs / "C-DxO_DeepPRIME XD3.dng", b"DNG" * 100)            # cortado: no cuenta
    assert core.park_bad_dngs(ev) == 1 and (core.parked_dir(ev) / "B-DxO_DeepPRIME XD3.dng").exists()
    n, freed, kept = core.delete_originals(ev)
    assert n == 3 and freed == 150 and sorted(kept) == ["C.CR2", "D.CR2"], (n, freed, kept)
    assert sorted(q.name for q in (raw / core.GOOD_SUBFOLDER).iterdir()) == ["C.CR2", "D.CR2"]                 # y el .xmp de A, con ella
    mala = raw / core.BAD_SUBFOLDER / "B-DxO_DeepPRIME XD3.dng"
    assert mala.exists() and not (raw / core.BAD_SUBFOLDER / "B.CR2").exists()
    assert S.bad_photos(raw) == [(mala, "con ojos cerrados")], S.bad_photos(raw)
    assert not core.parked_dir(ev).exists()
    assert core.delete_originals(ev)[0] == 0                             # otra vez: nada más que borrar
    mala.rename(raw / core.GOOD_SUBFOLDER / mala.name)                   # la pasas tú a mano a «Fotos buenas»:
    assert core.park_bad_dngs(ev) == 1 and (dngs / mala.name).exists()   # es un DNG hecho: va con los DNG, no a DxO
    assert sorted(p.name for p in core.good_raws(ev)) == ["C.CR2", "D.CR2"]


@prueba("(7-dic-2026, prueba real) Imagen en Windows: el OCR lee «RawF10w … nil» por «RawFlow … n11»; el proyecto se "
        "encuentra igual, pero «n1» sigue sin valer por «n11» y el nombre libre tampoco repite uno que ya se ve")
def p126():
    from rawflow import imagen_win as iw
    import tempfile
    k = iw._ocr_key
    assert k("PRUEBA RawF10w 5 fotos nil") == k("PRUEBA RawFlow 5 fotos n11")
    assert k("PRUEBA RawF10w 5 fotos nio") == k("PRUEBA RawFlow 5 fotos n10")
    assert k("PRUEBA RawFlow 5 fotos n1") != k("PRUEBA RawFlow 5 fotos n11")
    assert k("20 nov 2026") != k("20 nov 2026 n2")
    hist = iw.HIST
    try:
        iw.HIST = Path(tempfile.mkdtemp(prefix="rf_hist_")) / "nombres.txt"
        assert iw.free_name("PRUEBA RawFlow", ["PRUEBA RawF10w", "PRUEBA RawF10w n2"]) == "PRUEBA RawFlow n3"
    finally:
        iw.HIST = hist


@prueba("(8-dic-2026, «Para sustituirlo») Editar sin Imagen: RawFlow mide la vista previa del DNG, le sube más la "
        "exposición a la toma oscura que a la clara (nivela), escribe los ajustes DENTRO del DNG (tenga o no XMP), la "
        "foto no se toca, y el candado de ediciones la acepta igual que una de Imagen; el balance de blancos, el aprendido "
        "para su cámara (temperatura/matiz con la cuenta de Camera Raw) o, si no la conoce, uno general aprendido de 5 cámaras; y las medidas de la piel")
def p127():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import struct
    import tempfile
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
    QGuiApplication.instance() or QGuiApplication([])
    from rawflow import nivelar, balance

    def jpeg(level: int) -> bytes:
        img = QImage(600, 400, QImage.Format.Format_RGB32)
        p = QPainter(img)
        for y in range(400):                          # un degradado (no una foto plana) con esa luz de fondo
            p.fillRect(0, y, 600, 1, QColor(min(255, level + y // 8), min(255, level + y // 10), level))
        p.end()
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, "JPG", 90)
        return bytes(ba.data())

    def dng(path: Path, level: int, with_xmp: bool) -> bytes:
        j = jpeg(level)
        ents = [(256, 3, 1, 600), (257, 3, 1, 400)]
        old = b'<x:xmpmeta><rdf:Description xmp:Rating="0"/></x:xmpmeta>'
        n = len(ents) + (1 if with_xmp else 0)
        data_at = 8 + 2 + 12 * n + 4
        out = b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", n)
        for tag, typ, cnt, val in ents:
            out += struct.pack("<HHIHH", tag, typ, cnt, val, 0)
        if with_xmp:
            out += struct.pack("<HHII", 700, 7, len(old), data_at)
        out += struct.pack("<I", 0) + (old if with_xmp else b"") + j
        path.write_bytes(out)
        return j

    d = Path(tempfile.mkdtemp(prefix="rf_nivelar_"))
    oscura, clara = d / "oscura.dng", d / "clara.dng"
    j_osc = dng(oscura, 25, with_xmp=False)
    dng(clara, 150, with_xmp=True)
    fo, fc = nivelar.features(oscura), nivelar.features(clara)
    assert fo and fc and len(fo) == 45 and len(nivelar._model()["mean"]) == 45, (fo, fc)   # 29 de luz + 9 de color + 7 de piel
    # la piel (8-dic-2026, «Sigue puliendo»): una foto color piel se mide entera; sin piel (gris), el brillo de toda
    # la foto y color neutro
    for name, col in (("piel.jpg", QColor(224, 172, 140)), ("gris.jpg", QColor(128, 128, 128))):
        img = QImage(600, 400, QImage.Format.Format_RGB32)
        img.fill(col)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, "JPG", 95)
        (d / name).write_bytes(bytes(ba.data()))
    fp, fg = nivelar.features(d / "piel.jpg"), nivelar.features(d / "gris.jpg")
    assert fp[38] > 0.95 and abs(fp[39] - 184 / 255) < 0.03 and abs(fp[42] - fp[39]) < 0.01, fp[38:]
    assert fg[38] == 0 and abs(fg[39] - 128 / 255) < 0.02 and fg[39] == fg[42] and fg[43:] == [0.0, 0.0], fg[38:]
    (d / "piel.jpg").unlink()
    (d / "gris.jpg").unlink()
    # balance de blancos: neutro ⇄ temperatura/matiz como Camera Raw (Sony A7 III de un DNG de DxO: 5630 K / +13)
    sony = {"model": "ILCE-7M3", "make": "SONY", "neutral": [0.4013, 1.0, 0.6755], "ab": [1.0, 1.0, 1.0],
            "cm1": [0.8664, -0.4056, 0.0403, -0.4565, 1.2378, 0.2453, -0.0301, 0.0889, 0.7157],
            "cm2": [0.7374, -0.2389, -0.0551, -0.5435, 1.3162, 0.2519, -0.1006, 0.1795, 0.6552], "ill1": 17, "ill2": 21}
    tt = balance.neutral_to_temp(sony["neutral"], sony)
    assert abs(tt[0] - 5630) < 30 and abs(tt[1] - 13) < 2, tt
    nn = balance.temp_to_neutral(4500, 10, sony)
    t2 = balance.neutral_to_temp(nn, sony)
    assert abs(t2[0] - 4500) < 5 and abs(t2[1] - 10) < 0.5, t2
    wb = balance.predict(fo, sony, nivelar._model().get("wb"))                 # cámara aprendida → su balance
    assert 2000 <= wb["Temperature"] <= 50000 and -150 <= wb["Tint"] <= 150, wb
    g = balance.predict(fo, dict(sony, model="OTRA"), nivelar._model().get("wb"))   # otra cámara: general + relativo
    assert set(g) == {"Temperature", "Tint", "CameraProfile"} and 2000 <= g["Temperature"] <= 50000, g
    assert -150 <= g["Tint"] <= 150 and g["CameraProfile"] == "Adobe Standard", g
    assert balance.predict(fo, None, nivelar._model().get("wb")) == {}    # sin el color de la cámara: «Como se tomó»
    assert balance.predict(fo, sony, None) == {}                       # sin modelo: «Como se tomó»
    # cámara conocida: la temperatura es una mezcla de sus tres modelos (½ el suyo, ¼ general, ¼ relativo)
    wbm = nivelar._model()["wb"]
    solo = balance.predict(fo, sony, {"cameras": wbm["cameras"]})
    assert wb["Tint"] == solo["Tint"] and wb["CameraProfile"] == solo["CameraProfile"], (wb, solo)
    assert wb["Temperature"] != solo["Temperature"] and 2000 <= wb["Temperature"] <= 50000, (wb, solo)
    x = nivelar.build_xmp(dict(nivelar.predict(fo), **wb)).decode("utf-8")
    assert 'crs:WhiteBalance="Custom"' in x and f'crs:Temperature="{wb["Temperature"]:.0f}"' in x, x[:400]
    assert f'crs:CameraProfile="{wb["CameraProfile"]}"' in x and x.count("crs:CameraProfile=") == 1   # el perfil de Imagen
    vo, vc = nivelar.predict(fo), nivelar.predict(fc)
    assert set(vo) == set(nivelar.VARIABLE), vo
    assert vo["Exposure2012"] > vc["Exposure2012"] + 0.3, (vo, vc)     # la oscura sube más: se igualan
    m = nivelar._model()
    for k, v in vo.items():                                            # nunca fuera de lo que hizo Imagen
        assert m["targets"][k]["lo"] <= v <= m["targets"][k]["hi"], (k, v)
    assert not core.has_imagen_edits(oscura) and not core.has_imagen_edits(clara)
    assert nivelar.edit_dir(d, log=lambda s: None) == 2
    for q, v in ((oscura, vo), (clara, vc)):
        x = b"".join(core._xmp_blocks(q)).decode("utf-8")
        assert f'crs:Exposure2012="{v["Exposure2012"]:.2f}"' in x and 'crs:WhiteBalance="As Shot"' in x, x[:300]
        assert 'crs:Contrast2012="-8"' in x and "<crs:ToneCurvePV2012>" in x       # el perfil fijo de Imagen
        assert nivelar.is_leveled(q) and core.has_imagen_edits(q)                  # el candado la acepta
    assert j_osc in oscura.read_bytes()                                # la foto (aquí su JPEG), intacta
    assert nivelar.features(oscura) == fo                              # y se sigue midiendo igual
    assert nivelar.edit_dir(d, log=lambda s: None) == 0                # ya editadas: no se repiten
    nivelar.write_xmp(oscura, nivelar.build_xmp({"Exposure2012": 1.23}))   # otra vez, con la etiqueta ya puesta
    assert 'crs:Exposure2012="1.23"' in b"".join(core._xmp_blocks(oscura)).decode("utf-8")
    shutil.rmtree(d, ignore_errors=True)



@prueba("(8-dic-2026, «Pule más y haz más pruebas para prevenir errores») Evento entero con «Editar con RawFlow» "
        "(programas simulados): Imagen AI no se usa (ni sube ni edita), RawFlow pone sus ajustes en cada DNG, Bridge "
        "exporta a «Imagen AI», Retouch4me y la revisión final las aceptan, y las comprobaciones dicen «con RawFlow»; "
        "un DNG que ya traía las ediciones de Imagen (de un intento anterior) se queda con las suyas")
def p128():
    from rawflow import imagen_ui as iu, nivelar
    from rawflow.pipeline import Pipeline
    s = core.user_settings()
    assert "RawFlow-pruebas" in s.fileName(), s.fileName()          # nunca los ajustes de verdad
    ev = td._evento_tandas(12)
    exportadas, checks = [], {}
    s.setValue("editor", "rawflow")
    try:
        with td._Falsos() as f:
            def batch(app, raws):                                    # «DxO» con DNG que son TIFF de verdad
                for r in raws:
                    st = Path(r).stem
                    td.write(ev / core.OUTPUT_SUBFOLDER / (st + "-DxO_DeepPRIME XD3.dng"), dng_xmp(st == "DSC1003"))
                return Path("/nonexistent/batch.txt")
            f._set(core, "start_pureraw_batch", batch)

            def bridge_only(ev_, sub, log, should_stop=lambda: False, out_dir=None, progress=lambda x: None):
                for q in (Path(ev_) / sub).glob("*.dng"):            # Camera Raw copia los ajustes al JPEG
                    x = b"".join(core._xmp_blocks(q) or [])
                    tag = next((b" " + m for m in (core.NIVEL_MARK, core.IMAGEN_MARK) if m in x), b"")
                    td.write(Path(out_dir) / (core.dng_base(q).upper() + ".jpg"), b"J" * 1000 + tag)
                exportadas.append(sub)
                return Path(out_dir)
            f._set(iu, "bridge_only", bridge_only)
            if sys.platform == "win32":
                from rawflow import imagen_win as iw
                f._set(iw, "bridge_only", bridge_only)
            p = Pipeline(ev, [], DXO, "CINEMA", [], core.STEP_DXO, off={core.STEP_SEL})
            p.check.connect(lambda i, st, txt, short: checks.__setitem__(i, (st, txt)))
            p._run_steps()
        assert "failed_step" not in p.summary, p.summary
        assert f.subidas == [] and f.ediciones == [] and f.bridges == [], (f.subidas, f.ediciones, f.bridges)
        assert exportadas == [core.OUTPUT_SUBFOLDER], exportadas            # una sola exportación, a «Imagen AI»
        dngs = core.named_dngs(ev)                                         # (14-dic-2026) sueltos y renombrados
        assert len(dngs) == 12, len(dngs)
        lev = [q for q in dngs if nivelar.is_leveled(q)]
        assert len(lev) == 11, [q.name for q in lev]                       # la de Imagen, con lo suyo
        x = b"".join(core._xmp_blocks(next(q for q in dngs if q not in lev)))
        assert core.IMAGEN_MARK in x and core.NIVEL_MARK not in x, x[:200]
        assert finales(ev) == list(range(1, 13)), finales(ev)
        st4, txt4 = checks.get(core.STEP_IMG, ("", ""))
        assert st4 == "ok" and "con RawFlow" in txt4 and "Imagen" not in txt4, checks.get(core.STEP_IMG)
        stf, txtf = checks.get(core.STEP_FINAL, ("", ""))
        assert stf == "ok" and "vienen de RawFlow" in txtf, checks.get(core.STEP_FINAL)
    finally:
        s.remove("editor")
    assert core.user_settings().value("editor") is None


@prueba("(8-dic-2026, «haz más pruebas para prevenir errores») Editar con RawFlow, casos raros: un DNG dañado da un "
        "error claro (qué foto y qué hacer) sin tocarlo; uno de solo lectura, otro claro tras reintentar; una vista "
        "previa que no se puede medir no para nada (va con exposición 0); un DNG «MM» (big-endian) también; parar a "
        "mitad deja las hechas; y una cámara que no conoce: el balance general y un solo perfil (el v2 de Adobe si lo tiene, como Imagen)")
def p129():
    import stat
    import struct
    from rawflow import balance, nivelar
    d = td.fresh("p129_raros")
    logs = []
    # 1) dañado: cabecera TIFF que apunta fuera del archivo
    mal = d / "mal.dng"
    mal.write_bytes(b"II*\x00" + struct.pack("<I", 10 ** 6) + b"\x00" * 50)
    antes = mal.read_bytes()
    try:
        nivelar.edit_files([mal], logs.append)
        raise AssertionError("un DNG dañado tenía que dar error")
    except RuntimeError as e:
        assert "mal.dng" in str(e) and "dañado" in str(e) and "Reintentar" in str(e), e
    assert mal.read_bytes() == antes                                    # sin tocar
    # 2) solo lectura: error claro, después de reintentar
    ro = d / "ro.dng"
    ro.write_bytes(dng_xmp(False))
    os.chmod(ro, stat.S_IREAD)
    try:
        if os.access(ro, os.W_OK):                                      # (como administrador se puede igual)
            pass
        else:
            try:
                nivelar._write_retry(ro, nivelar.build_xmp({"Exposure2012": 0.5}), tries=2, wait=0.01)
                raise AssertionError("un DNG de solo lectura tenía que dar error")
            except RuntimeError as e:
                assert "ro.dng" in str(e) and "solo lectura" in str(e), e
    finally:
        os.chmod(ro, stat.S_IREAD | stat.S_IWRITE)
    # 3) la vista previa revienta al medirla: la foto va igual, con exposición 0
    ok = d / "ok.dng"
    ok.write_bytes(dng_xmp(False))
    orig = nivelar.features
    nivelar.features = lambda q: (_ for _ in ()).throw(ValueError("vista previa rara"))
    try:
        assert nivelar.edit_files([ok], logs.append) == 1
    finally:
        nivelar.features = orig
    x = b"".join(core._xmp_blocks(ok)).decode("utf-8")
    assert nivelar.is_leveled(ok) and 'crs:Exposure2012="0.00"' in x and 'WhiteBalance="As Shot"' in x, x[:300]
    assert any("no pude medir" in s for s in logs), logs
    # 4) big-endian («MM»), sin XMP: se le añade la etiqueta y se lee bien
    be = d / "be.dng"
    ifd = struct.pack(">H", 1) + struct.pack(">HHII", 256, 4, 1, 64) + struct.pack(">I", 0)
    be.write_bytes(b"MM\x00*" + struct.pack(">I", 8) + ifd + b"\x00" * 64)
    nivelar.write_xmp(be, nivelar.build_xmp({"Exposure2012": 0.25}))
    assert nivelar.is_leveled(be) and core.has_imagen_edits(be)
    assert 'crs:Exposure2012="0.25"' in b"".join(core._xmp_blocks(be)).decode("utf-8")
    # 5) parar a mitad: las hechas, hechas; las demás, sin tocar
    tres = []
    for k in range(3):
        q = d / f"s{k}.dng"
        q.write_bytes(dng_xmp(False))
        tres.append(q)
    calls = []
    n = nivelar.edit_files(tres, logs.append, should_stop=lambda: len(calls) > 0,
                           progress=lambda fr: calls.append(fr))
    assert n == 1 and nivelar.is_leveled(tres[0]) and not nivelar.is_leveled(tres[1]), (n, calls)
    # 6) cámara que no conoce: general + relativo, el perfil «Adobe Standard» (uno solo)
    otra = {"model": "X-T5", "make": "FUJIFILM", "neutral": [0.5, 1.0, 0.6], "ab": [1.0, 1.0, 1.0],
            "cm1": [1, 0, 0, 0, 1, 0, 0, 0, 1], "cm2": [1, 0, 0, 0, 1, 0, 0, 0, 1], "ill1": 17, "ill2": 21}
    m = nivelar._model()
    wb = balance.predict([0.0] * 45, otra, m.get("wb"))
    assert set(wb) == {"Temperature", "Tint", "CameraProfile"} and wb["CameraProfile"] == "Adobe Standard", wb
    x = nivelar.build_xmp(dict({"Exposure2012": 0.1}, **wb)).decode("utf-8")
    assert 'WhiteBalance="Custom"' in x and f'crs:Temperature="{wb["Temperature"]:.0f}"' in x, x[:400]
    assert x.count("crs:CameraProfile=") == 1 and 'crs:CameraProfile="Adobe Standard"' in x, x[:400]
    # 7) cámara nueva con «Adobe Standard v2» en Camera Raw (como la Canon T7 = EOS 1500D): ese, como Imagen
    orig_std = balance._ADOBE_STD
    try:
        pd = d / "perfiles"
        pd.mkdir()
        (pd / "Canon EOS 1500D Adobe Standard v2.dcp").write_bytes(b"dcp")
        (pd / "Canon EOS 800D Adobe Standard.dcp").write_bytes(b"dcp")
        balance._ADOBE_STD = (d / "no existe", pd)
        assert balance.adobe_profile({"unique": "Canon EOS 1500D"}) == "Adobe Standard v2"
        assert balance.adobe_profile({"unique": "Canon EOS 800D"}) == "Adobe Standard"
        assert balance.adobe_profile({"unique": 'raro/:"?'}) == "Adobe Standard"
        assert balance.adobe_profile(None) == "Adobe Standard" and balance.adobe_profile({}) == "Adobe Standard"
        wb2 = balance.predict([0.0] * 45, dict(otra, unique="Canon EOS 1500D"), m.get("wb"))
        assert wb2["CameraProfile"] == "Adobe Standard v2" and wb2["Temperature"] == wb["Temperature"], wb2
    finally:
        balance._ADOBE_STD = orig_std
    # y las cámaras aprendidas llevan el perfil que usó Imagen con ellas ((14-dic-2026) 6: + la Sony FX30, que no entra
    # en el modelo general: ese sigue con las 5 de antes)
    cams = m["wb"]["cameras"]
    assert len(cams) == 6 and len(m["wb"]["general"]["cams"]) == 5, cams.keys()
    assert cams["sony ilme-fx30"]["profile"] == "Adobe Standard", cams.keys()
    assert cams["canon canon eos rebel t7"]["profile"] == "Adobe Standard v2", cams.keys()
    for k in ("sony ilce-7m3", "canon canon eos rebel t7i", "nikon corporation nikon z 6_2", "nikon corporation nikon d7500"):
        assert cams[k]["profile"] == "Adobe Standard", k
    shutil.rmtree(d, ignore_errors=True)


@prueba("(10-dic-2026, «en Mac no recibe actualizaciones») Si la última versión salió sin instalador para este sistema "
        "(la 4.97 y la 4.98, sin Mac), se ofrece la más nueva que sí lo trae (la 4.96); nada si ya la tiene, y la última "
        "si trae el suyo")
def p134():
    from rawflow import update as up
    R = "https://github.com/" + up.REPO + "/releases/download/"

    def rel(v, mac=True, win=True, **kw):
        a = [{"name": f"RawFlow-{v}-Windows-Instalador.exe", "browser_download_url": R + f"v{v}/w.exe", "size": 5}] * win
        a += [{"name": f"RawFlow-{v}-Mac.zip", "browser_download_url": R + f"v{v}/m.zip", "size": 7,
               "digest": "sha256:abc"}] * mac
        return dict({"tag_name": f"v{v}", "assets": a, "body": f"RawFlow {v}"}, **kw)
    lista = [rel("4.98", mac=False), rel("4.96"), rel("4.97", mac=False), rel("4.95"), rel("4.99", draft=True)]
    pedidas = []

    def get(url, timeout):
        pedidas.append(url)
        return lista[0] if url == up.API else (lista if url == up.API_LIST else None)
    viejo = (up._get_json, up.enabled, up.sys)
    try:
        up._get_json, up.enabled = get, lambda: True
        up.sys = type("S", (), {"platform": "darwin"})
        got = up.check("4.90")
        assert got and got["version"] == "4.96" and got["name"] == "RawFlow-4.96-Mac.zip" and got["sha256"] == "abc", got
        assert pedidas == [up.API, up.API_LIST], pedidas
        assert up.check("4.96") is None                       # ya tiene la más nueva con Mac
        pedidas.clear()
        lista[0] = rel("4.99")                                 # la última trae su .zip: ni se mira la lista
        assert up.check("4.96")["version"] == "4.99" and pedidas == [up.API], pedidas
        up.sys = type("S", (), {"platform": "win32"})          # Windows: la última (siempre trae el suyo)
        lista[0] = rel("4.98", mac=False)
        assert up.check("4.97")["name"] == "RawFlow-4.98-Windows-Instalador.exe"
        assert up.check("4.98") is None
    finally:
        up._get_json, up.enabled, up.sys = viejo


@prueba("(10-dic-2026, «ya está instalado Luminar y dice que no existe») Mac: Luminar se encuentra dentro de una "
        "carpeta de Aplicaciones o solo en el registro de apps de macOS (sin Spotlight); instalado con RawFlow abierto "
        "se ve a los 20 s sin reiniciar; un Luminar viejo (AI) no cuenta; y el nombre del proceso sale de su Info.plist")
def p135():
    import plistlib
    from types import SimpleNamespace
    from rawflow import luminar_mac as lm
    base = td.fresh("p135")
    apps = base / "Applications"
    apps.mkdir(parents=True)
    reloj = [1000.0]
    dump = [""]

    def run(cmd, **kw):
        return SimpleNamespace(stdout=dump[0] if cmd[0] == lm.LSREGISTER else "", returncode=0)

    def instala(p: Path, nombre="Luminar Neo", exe="Luminar Neo"):
        (p / "Contents").mkdir(parents=True)
        (p / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleName": nombre, "CFBundleExecutable": exe}))
    viejo = (lm.sys, lm._bases, lm.subprocess, lm.time, dict(lm._FOUND), lm.APP, lm.EXE)
    try:
        lm.sys = SimpleNamespace(platform="darwin")
        lm._bases = lambda: [apps]
        lm.subprocess = SimpleNamespace(run=run)
        lm.time = SimpleNamespace(monotonic=lambda: reloj[0])
        lm._FOUND.update(path=None, t=-1e9)
        instala(apps / "Luminar AI.app")                        # el viejo no es Luminar Neo
        assert lm.app_path() is None
        instala(apps / "Luminar Neo" / "Luminar Neo.app", exe="LuminarNeo")    # se instala con RawFlow abierto…
        reloj[0] += 5
        assert lm.app_path() is None                            # …no se vuelve a buscar a cada momento…
        reloj[0] += 20
        p = lm.app_path()                                       # …pero a los 20 s ya está, dentro de su carpeta
        assert p == apps / "Luminar Neo" / "Luminar Neo.app", p
        assert lm.APP == "Luminar Neo" and lm.EXE == "LuminarNeo", (lm.APP, lm.EXE)
        shutil.rmtree(apps / "Luminar Neo")                     # desinstalado: se busca otra vez (no se recuerda)
        assert lm.app_path() is None
        # solo lo conoce el registro de apps de macOS (fuera de Aplicaciones y sin Spotlight)
        otro = base / "Descargas" / "Luminar Neo.app"
        instala(otro)
        dump[0] = f"bundle id: 1\n    path:                       {otro} (0x1a2b)\n    name: Luminar Neo\n"
        reloj[0] += 30
        assert lm.app_path() == otro, lm.app_path()
    finally:
        lm.sys, lm._bases, lm.subprocess, lm.time, found, lm.APP, lm.EXE = viejo
        lm._FOUND.clear()
        lm._FOUND.update(found)


@prueba("(10-dic-2026, «mejora los logs para solo copiarlos y mandarte el reporte») «Copiar reporte»: texto con lo que "
        "falla, los errores, los diagnósticos y el final del registro; las líneas de avance repetidas quedan en 3; si "
        "no cabe, del registro se guarda lo ÚLTIMO; y nunca una clave")
def p136():
    from rawflow import informe
    d = td.fresh("p136")
    (d / "diagnostico").mkdir(parents=True)
    log = ["2026-12-10 01:00:00  · Retouch4me retocando 684 fotos con CINEMA…"]
    log += [f"2026-12-10 01:{i // 60:02d}:{i % 60:02d}      Retouch4me: {i} de 684 retocadas  ·  21 s por foto"
            for i in range(1, 500)]
    log += ["2026-12-10 02:15:03      Se trabó (Retouch4me: 455 fotos sin retocar: reintento con las que faltan.)",
            "2026-12-10 02:15:04      ÚLTIMA LÍNEA DEL REGISTRO"]
    (d / "registro.log").write_text("\n".join(log) + "\n", encoding="utf-8")
    (d / "diagnostico" / "20261210-021503-retouch4me.txt").write_text("Motivo: Los motores se cortaron\n",
                                                                         encoding="utf-8")

    class Ajustes:
        def allKeys(self):
            return ["imagen_api_key", "pasos_apagados"]

        def value(self, k):
            return "SECRETO-123" if "key" in k else "[]"
    viejo = informe.data_dir
    try:
        informe.data_dir = lambda: d
        t = informe.copy_text(Ajustes())
        assert t.startswith("REPORTE DE RAWFLOW") and "== Lo que falla ahora" in t, t[:300]
        assert "Se trabó (Retouch4me: 455" in t and "Motivo: Los motores se cortaron" in t, t
        assert "(497 líneas iguales con otros números)" in t and t.count("de 684 retocadas") == 2, t
        assert "SECRETO-123" not in t and "imagen_api_key = (oculto)" in t
        corto = informe.copy_text(Ajustes(), max_chars=3000)
        assert len(corto) <= 3400 and "ÚLTIMA LÍNEA DEL REGISTRO" not in corto or corto.rstrip().endswith(
            "ÚLTIMA LÍNEA DEL REGISTRO"), corto[-300:]
        assert informe.collapse_progress(["a 1", "a 2"]) == ["a 1", "a 2"]
    finally:
        informe.data_dir = viejo
    # (5.00) Mac: las apps pesadas se ven por el nombre del proceso (no hay nvidia-smi), como en Windows
    from rawflow import retouch_engine as re_
    ps = "launchd\nResolve\nAdobe Premiere Pro 2027\nObsidian\nFinder\ncineslide\n"
    assert [a for a, _ in re_._mac_hogs(ps)] == ["DaVinci Resolve", "Premiere Pro", "CineSlide"], re_._mac_hogs(ps)
    assert re_._mac_hogs("launchd\nFinder\nObsidian\n") == []


@prueba("(10-dic-2026, «sí, llévalos») IA local del Mac: qué Mac puede (chip Apple, macOS 14, 16 GB; Gemma 24 GB), y "
        "lo que dice el ayudante (nitidez como Windows, CLIP, Gemma) se junta en cada fila de Vision sin romper nada")
def p137():
    import subprocess
    from rawflow import ia_mac
    rq = ia_mac.requisitos
    assert "NVIDIA" in rq(system="win32", nvidia=False) and rq(system="win32", nvidia=True) == ""
    assert "solo en el Mac y en Windows" in rq(system="linux")
    assert "chip Apple" in rq(system="darwin", machine="x86_64", mac=(14, 5), ram=32)
    assert "macOS 14" in rq(system="darwin", machine="arm64", mac=(13, 6), ram=32)
    assert "16" in rq(system="darwin", machine="arm64", mac=(14, 5), ram=8)
    assert rq(system="darwin", machine="arm64", mac=(14, 5), ram=16) == ""
    assert "24 GB" in rq(True, system="darwin", machine="arm64", mac=(14, 5), ram=16)
    assert rq(True, system="darwin", machine="arm64", mac=(15, 1), ram=32) == ""
    # el ayudante de mentira contesta como ia_mac_run.py (una foto sin vista previa, otra con dos caras)
    d = td.fresh("p137")
    falso = d / "ayudante.py"
    falso.write_text(
        "import json, sys\n"
        "for line in sys.stdin:\n"
        "    q = json.loads(line)\n"
        "    if q['i'] == 1:\n"
        "        print(json.dumps({'t': 'm', 'i': 1, 'error': 'sin vista previa'})); continue\n"
        "    print(json.dumps({'t': 'm', 'i': q['i'], 'nitz': 0.05, 'nitn': [0.04, -1.0][:len(q['caras'])]}))\n"
        "print(json.dumps({'t': 'log', 'm': 'Selección IA: CLIP (mps) miró 1 fotos en 3 s'}))\n"
        "print(json.dumps({'t': 'clip', 'i': 0, 'borrosa': 0.9, 'suelo': 0.01, 'cara': 0.7}))\n"
        "print(json.dumps({'t': 'g', 'n': 1}))\n"
        "print(json.dumps({'t': 'gemma', 'i': 0, 'p': [0.1, 0.8, 0, 0, 0, 0, 0.1]}))\n"
        "print(json.dumps({'t': 'fin'}))\n", encoding="utf-8")
    p = subprocess.Popen([sys.executable, "-u", str(falso)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         text=True, encoding="utf-8")
    log = []
    ex = ia_mac.Extra(p, log.append)
    rows = [{"foto": "a.cr3", "caras": [{"x": 0.4, "y": 0.5, "w": 0.1, "h": 0.12, "px": 300},
                                        {"x": 0.1, "y": 0.2, "w": 0.05, "h": 0.06, "px": 150}]},
            {"foto": "b.cr3", "caras": []}]
    for i, r in enumerate(rows):
        ex.add(i, f"/fotos/{r['foto']}", r)
    assert ex.finish(rows) == 1
    a, b = rows
    assert a["nitz"] == 0.05 and a["caras"][0]["nitn"] == 0.04 and "nitn" not in a["caras"][1], a
    assert a["clip_borrosa"] == 0.9 and a["clip_cara"] == 0.7 and a["gemma_borrosa"] == 0.8, a
    assert "nitz" not in b and "clip_borrosa" not in b, b
    assert any("CLIP (mps)" in m for m in log) and any("1 fotos medidas" in m for m in log), log
    # con eso, las reglas de Windows deciden igual en el Mac: CLIP borrosa + nada nítido → apartada
    from rawflow import seleccion as sel
    assert "borrosa" in sel._zone_blur(a) or "Gemma" in sel._zone_blur(a), sel._zone_blur(a)
    # un ayudante que se cae a mitad no para la selección: se sigue con lo que dijo
    p2 = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.readline(); sys.exit(3)"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
    ex2 = ia_mac.Extra(p2, log.append)
    rows2 = [{"foto": "c.cr3", "caras": []}, {"foto": "d.cr3", "caras": []}]
    for i, r in enumerate(rows2):
        ex2.add(i, "x", r)
    assert ex2.finish(rows2) == 0 and "nitz" not in rows2[0]
    # fuera del Mac no se usa nunca
    assert ia_mac.available() is False and ia_mac.Extra.start() is None


@prueba("(10-dic-2026, en este PC desaparecieron los modelos y la Selección siguió sin CLIP ni Gemma sin decir nada) "
        "si CLIP o Gemma estaban (o el registro dice que miraron fotos) y ya no, avisa en cada selección; quitadas a "
        "propósito, no")
def p138():
    from rawflow import clip_win, gemma_win
    from rawflow import seleccion as sel
    d = sel._data_dir()
    for n in (sel.IA_SEEN, "registro.log"):
        try:
            (d / n).unlink()
        except OSError:
            pass
    viejo = (clip_win._python, clip_win._modelo, gemma_win._modelo)
    try:
        clip_win._python, clip_win._modelo, gemma_win._modelo = (lambda: "py"), (lambda: None), (lambda: None)
        (d / "registro.log").write_text("2026-12-09 23:30:11      Selección IA: CLIP (cuda) miró 740 fotos en 2593 s\n"
                                        "2026-12-09 23:31:33      Selección IA: Gemma (cuda:0) revisó 740 fotos\n",
                                        encoding="utf-8")
        log = []
        assert sel.ia_missing(log.append) == ["CLIP", "Gemma"], log
        assert log and log[0].startswith("⚠ Selección IA sin CLIP ni Gemma") and problemas_ok(log[0]), log
        (d / "registro.log").unlink()
        assert sel.ia_missing() == ["CLIP", "Gemma"]                 # (se acuerda aunque el registro rote)
        clip_win._modelo = lambda: "clip"                            # vuelve CLIP: solo falta Gemma
        assert sel.ia_missing() == ["Gemma"]
        sel.ia_forget()                                              # quitada a propósito
        clip_win._modelo = lambda: None
        assert sel.ia_missing() == []
    finally:
        clip_win._python, clip_win._modelo, gemma_win._modelo = viejo
        sel.ia_forget()


@prueba("(10-dic-2026, reporte del Mac: «DxO se cerró (0 de 760)» sin saber por qué, y los ajustes de macOS tapando "
        "los de RawFlow) el reporte lee los cierres que vio macOS (.ips), lo importante del registro de DxO, y solo "
        "los ajustes propios")
def p139():
    import json as _j
    from rawflow import informe
    d = td.fresh("p139")
    rep = d / "Reports"
    rep.mkdir()
    head = _j.dumps({"app_name": "DxO PureRAW 6", "app_version": "6.2.1", "bug_type": "309"})
    body = _j.dumps({"exception": {"type": "EXC_BAD_ACCESS", "signal": "SIGSEGV", "subtype": "KERN_INVALID_ADDRESS"},
                     "termination": {"namespace": "SIGNAL", "indicator": "Segmentation fault: 11"},
                     "threads": [{"frames": [{"symbol": "x"}]},
                                 {"triggered": True, "frames": [{"symbol": "NikonDecoder::read"}, {"symbol": "load"}]}]})
    (rep / "DxO PureRAW 6-2026-12-10-182701.ips").write_text(head + "\n" + body, encoding="utf-8")
    (rep / "Safari-2026-12-10-1.ips").write_text(head + "\n{}", encoding="utf-8")       # no es de los nuestros
    lines = informe.mac_crash_lines(days=2, folder=rep)
    assert len(lines) == 1 and "DxO PureRAW 6 6.2.1" in lines[0] and "EXC_BAD_ACCESS SIGSEGV" in lines[0] \
        and "NikonDecoder::read" in lines[0], lines
    (rep / "PureRAWv6.crash").write_text("Process: PureRAWv6\nException Type:  EXC_CRASH (SIGABRT)\n", encoding="utf-8")
    assert any("Exception Type:  EXC_CRASH (SIGABRT)" in ln for ln in informe.mac_crash_lines(2, rep))
    # registro de DxO: los errores y el final, no el DEBUG de cada foto
    old_env = {k: os.environ.get(k) for k in ("LOCALAPPDATA", "HOME")}
    try:
        os.environ["LOCALAPPDATA"] = str(d)                      # Windows: %LOCALAPPDATA%\DxO_Labs\…
        lg = d / "DxO_Labs" / "DxO PureRAW 6" / "Logs"
        if sys.platform == "darwin":                             # Mac: ~/Library/Application Support/DxO PureRAW 6/…
            os.environ["HOME"] = str(d)
            lg = d / "Library" / "Application Support" / "DxO PureRAW 6" / "Logs"
            (d / "Library" / "Logs").mkdir(parents=True)
        lg.mkdir(parents=True)
        txt = [f"17969 [1] DEBUG PureRAWv6.txt <> - saveAsDNG: foto {i}" for i in range(500)]
        txt[100] = "17969 [1] ERROR PureRAWv6.txt <> - Unsupported camera: NIKON Z6_3"
        (lg / "PureRAWv6.txt").write_text("\n".join(txt) + "\n", encoding="utf-8")
        t = informe.pureraw_log_tail(30)
        assert any("Unsupported camera" in ln for ln in t) and "foto 499" in t[-1] and len(t) <= 31, t
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    # ajustes: los de macOS fuera
    class S:
        fb = True

        def fallbacksEnabled(self):
            return self.fb

        def setFallbacksEnabled(self, v):
            self.fb = v

        def allKeys(self):
            return ["pasos_apagados", "AppleLocale", "NSGlassTintAmount", "com/apple/finder/x", "KeyRepeat",
                    "imagen_api_key"] if self.fb else ["pasos_apagados", "imagen_api_key"]

        def value(self, k):
            return "x"
    s = S()
    txt = informe.summary(s)
    assert "pasos_apagados = x" in txt and "AppleLocale" not in txt and "imagen_api_key = (oculto)" in txt, txt[-400:]
    assert s.fb is True                                      # se deja como estaba
    assert informe._ver("PySide6") not in ("", "-")


@prueba("(10-dic-2026, Mac: «DxO se cerró (0 de 760)» en 3 intentos de ~26 s) si PureRAW aún no se ha visto abierto, "
        "RawFlow espera a que se abra (macOS lo revisa tras una actualización) en vez de darlo por cerrado; si se "
        "abrió y luego desaparece, sí es un cierre")
def p140():
    import types
    from rawflow import pipeline as pl
    d = td.fresh("p140")
    dngs = d / "2 DNGs"
    dngs.mkdir()
    reloj = [1000.0]
    fake_t = types.SimpleNamespace(monotonic=lambda: reloj[0], time=lambda: reloj[0],
                                   sleep=lambda s: reloj.__setitem__(0, reloj[0] + s))

    class Yo:
        ev_dir = d

        def __init__(self):
            self.msgs = []
            self.detail = types.SimpleNamespace(emit=self.msgs.append)
            self.progress = types.SimpleNamespace(emit=lambda v: None)

        def _maybe_prep_imagen(self, done, total):
            pass

        def _dxo_dialog(self, stop):
            return None

    def correr(abierto):
        yo = Yo()
        reloj[0] = 1000.0
        try:
            pl.Pipeline._wait_dxo(yo, dngs, {"a", "b"}, 2, lambda: False)
        except RuntimeError as e:
            return str(e), reloj[0] - 1000.0, yo.msgs
        return "", reloj[0] - 1000.0, yo.msgs

    with _Parches() as p:
        p.set(pl, "time", fake_t)
        p.set(pl, "_dxo_idle", lambda clk, now, usage=None: False)
        p.set(pl, "_dxo_closed_why", lambda since: "")
        # 1) tarda 60 s en abrirse y luego no avanza: NO es «se cerró» a los 25 s
        p.set(pl, "_running", lambda *n: reloj[0] - 1000.0 > 60)
        err, t, msgs = correr(None)
        assert "se cerró" not in err and t > 60, (err, t)
        assert any("tarda en abrirse" in m for m in msgs), msgs
        # 2) nunca se abre: lo dice claro tras DXO_OPEN_MAX
        p.set(pl, "_running", lambda *n: False)
        err, t, msgs = correr(None)
        assert "no llegó a abrirse" in err and pl.DXO_OPEN_MAX <= t < pl.DXO_OPEN_MAX + 5, (err, t)
        # 3) abierto a los 30 s y cerrado a los 50 s: sí es un cierre (sin esperar al tope)
        p.set(pl, "_running", lambda *n: reloj[0] - 1000.0 < 50)
        err, t, msgs = correr(None)
        assert "DxO se cerró (0 de 2" in err and t < 55, (err, t)


@prueba("(10-dic-2026, reporte del Mac: JPEGmini con «Copies» elegido paraba el evento) con JPEGmini cerrado, RawFlow "
        "elige solo su «Reemplazar originales» (guardando una copia del archivo); abierto, o sin ese preajuste, no toca nada")
def p141():
    import json as _j
    from rawflow import jpegmini_win as jm
    d = td.fresh("p141")
    pre = {"version": 9, "selectedId": "copies", "presets": [
        {"id": "copies", "name": "Copies", "sizes": [{"rule": {"m": "full"}}], "to": {"kind": "beside"}},
        {"id": "ig", "name": "Mío", "sizes": [{"rule": {"m": "w1080"}}], "to": {"kind": "replace"}},
        {"id": "replace", "builtIn": "replace", "name": "Replace originals", "sizes": [{"rule": {"m": "full"}}],
         "to": {"kind": "replace"}}], "otra": [1, 2]}
    f = d / "presets.json"
    f.write_text(_j.dumps(pre), encoding="utf-8")
    with _Parches() as p:
        p.set(jm, "_appdata", lambda: d)
        p.set(jm, "_running", lambda: True)
        assert "Copies" in jm.setup_problem() and jm.fix_setup() == ""          # abierto: no se toca
        assert _j.loads(f.read_text(encoding="utf-8"))["selectedId"] == "copies"
        p.set(jm, "_running", lambda: False)
        assert jm.fix_setup() == "Replace originals" and jm.setup_problem() == ""
        nuevo = _j.loads(f.read_text(encoding="utf-8"))
        assert nuevo["selectedId"] == "replace" and nuevo["otra"] == [1, 2] and len(nuevo["presets"]) == 3
        assert _j.loads((d / "presets.json.rawflow").read_text(encoding="utf-8"))["selectedId"] == "copies"
        assert jm.fix_setup() == ""                                             # ya bien: nada que hacer
        pre["presets"] = pre["presets"][:2]                                     # sin «Reemplazar» a tamaño completo
        f.write_text(_j.dumps(pre), encoding="utf-8")
        assert jm.fix_setup() == "" and jm.setup_problem()


def problemas_ok(line: str) -> bool:
    from rawflow import problemas
    return problemas.is_problem(line)


@prueba("(10-dic-2026, «Boda - 5 dic»: Luminar en blanco 6 veces con las pantallas apagadas) Luminar trabaja con las "
        "pantallas encendidas: al entrar se despiertan (ratón 1 px y de vuelta); con «Apagar monitores» no se apagan "
        "mientras dure, y al salir se apagan otra vez", solo_win="pantallas de Windows")
def p142():
    import os as _o
    from rawflow import winscreen as ws, luminar_win as L
    sent, posted, logs = [], [], []

    class _U:
        def __getattr__(self, n):
            return getattr(ws.ctypes.windll.user32, n)
    fu = _U()
    fu.PostMessageW = lambda *a: posted.append(a[2:])
    old_env = _o.environ.get("RAWFLOW_SIN_APPS")
    with _Parches() as p:
        p.set(ws, "_send", lambda *i: sent.append(i[0].u.mi.dx))
        p.set(ws, "user32", fu)
        p.set(ws, "WAKE_WAIT_S", 0)
        p.set(L, "_run", lambda *a, **k: (ws._LIT[0], ws._MON_DARK[0]))
        _o.environ["RAWFLOW_SIN_APPS"] = "0"
        try:
            # sin «Apagar monitores» (Windows las apagó solo): se despiertan y al acabar no se apaga nada
            assert L.run(Path("."), Path("."), Path("."), logs.append) == (1, False)
            assert sent == [1, -1] and posted == [] and ws._LIT[0] == 0 and not logs
            # con «Apagar monitores»: dentro no se apagan ni tras una captura vacía; al acabar, sí
            ws.MON_MODE[0], ws._MON_DARK[0] = True, True
            with ws.displays_on():
                assert ws._MON_DARK[0] is False
                ws._monitors_power_off()
                assert posted == []
                with ws.displays_on():
                    pass
                assert posted == []
            assert len(posted) == 1 and posted[0][0] == 0xF170
            posted.clear()
            L.run(Path("."), Path("."), Path("."), logs.append)
            assert len(posted) == 1 and any("enciendo las pantallas" in m for m in logs)
        finally:
            ws.MON_MODE[0], ws._MON_DARK[0], ws._LIT[0] = False, False, 0
            if old_env is None:
                _o.environ.pop("RAWFLOW_SIN_APPS", None)
            else:
                _o.environ["RAWFLOW_SIN_APPS"] = old_env


@prueba("(11-dic-2026, «Boda - 5 dic», 1.111 fotos: 54 min reintentando Exportar) El OCR no lee «1111 fotos "
        "seleccionadas»: con el menú abierto se lee la cabecera sin el número; «seleccionadas» = todas, «1 foto "
        "seleccionada» no; sin menú abierto, no")
def p143():
    from rawflow import luminar_win as L
    menu = [{"t": "Exportar", "x": 3100, "y": 30, "w": 80, "h": 18},
            {"t": "Nueva exportación...", "x": 3093, "y": 172, "w": 160, "h": 18}]
    rects = []

    def fake(texto, desde):                        # el número se «come» la línea si el trozo empieza a su izquierda
        def ocr(r):
            rects.append(r)
            return [{"t": texto}] if r[0] >= desde else []
        return ocr
    assert L._menu_all(menu, fake("fotos seleccionadas", 3093 + 2 * 18))
    assert all(r[1] < 172 - 18 and r[1] + r[3] < 172 for r in rects)     # la franja está encima de «Nueva…»
    assert not L._menu_all(menu, fake("1 foto seleccionada", 0))
    assert not L._menu_all(menu, fake("", 0))
    assert not L._menu_all(menu[:1], fake("fotos seleccionadas", 0))      # menú cerrado
    assert not L._menu_all(menu, lambda r: 1 / 0)                       # un fallo del OCR no lo da por bueno


@prueba("(11-dic-2026, revisión) Un anuncio encima de Luminar se cierra con su botón de rechazar; nunca el de comprar "
        "ni una ✕; sin botón de rechazar, o sin anuncio («Ahora no» de otra cosa), no se toca nada")
def p144():
    from rawflow import luminar_win as L

    class S:
        def __init__(self, boxes):
            self.boxes, self.clicked = boxes, []

        def ocr(self, scale=1, region=None):
            return self.boxes

        def click_box(self, b, after=0.0):
            self.clicked.append(b["t"])
    b = lambda t: {"t": t, "x": 100, "y": 100, "w": 50, "h": 18}   # noqa: E731
    logs = []
    s = S([b("Black Friday: 40 % de descuento en Luminar Ultimate"), b("Comprar ahora"), b("Quizá más tarde"), b("x")])
    assert L._close_ads(s, logs.append) and s.clicked == ["Quizá más tarde"] and logs
    s = S([b("Oferta especial"), b("Comprar ahora"), b("x")])            # sin rechazar: ni comprar ni ✕
    assert not L._close_ads(s, logs.append) and s.clicked == []
    s = S([b("¿Guardar los cambios?"), b("Ahora no")])                   # no es un anuncio
    assert not L._close_ads(s, logs.append) and s.clicked == []
    s = S([b("Novedades en el Mercado"), b("Cityscape Power Presets & Bonus"), b("Exportar")])   # la vista normal
    assert not L._close_ads(s, logs.append) and s.clicked == []


@prueba("(11-dic-2026, «Boda - 5 dic»: «8.43 GB → 8.41 GB (−0 %)») Si JPEGmini se reintenta, el resumen cuenta lo que "
        "pesaban las fotos ANTES del primer intento, no lo ya aligerado; otra carpeta no se mezcla")
def p145():
    import types
    from rawflow.pipeline import Pipeline
    d = td.TMP / "p145" / "Fotos finales"
    d.mkdir(parents=True, exist_ok=True)
    for k in range(3):
        (d / f"{k}.jpg").write_bytes(b"x" * 1000)
    me = types.SimpleNamespace()
    me._mini_note_in = types.MethodType(Pipeline._mini_note_in, me)
    first = types.MethodType(Pipeline._mini_first_in, me)
    me._mini_note_in(d)                                  # primer intento: 3.000 bytes
    for k in range(3):
        (d / f"{k}.jpg").write_bytes(b"x" * 300)          # JPEGmini las aligeró (y dejó una sin hacer)
    me._mini_note_in(d)                                  # el reintento NO pisa lo del primero
    r = first(d, {"n": 3, "bytes_in": 900, "bytes_out": 900})
    assert r["bytes_in"] == 3000 and r["bytes_out"] == 900
    otra = td.TMP / "p145" / "otra"
    assert first(otra, {"bytes_in": 900})["bytes_in"] == 900          # otra carpeta: no se mezcla
    assert types.MethodType(Pipeline._mini_first_in, types.SimpleNamespace())(d, {"bytes_in": 5})["bytes_in"] == 5


@prueba("(11-dic-2026, «Boda - 5 dic»: JPEGmini dejó 1 de 1111 con «KEPT_METADATA_UNREADABLE» → reintento del paso, "
        "8 min) Lo que JPEGmini deja por algo pasajero se repite al momento, solo eso; un enlace duro no se repite")
def p146():
    from rawflow import jpegmini_win as jm
    calls, logs = [], []

    def fake(codes_seq):
        def once(folder, log, progress, should_stop, live_set):
            calls.append(folder)
            codes = codes_seq.pop(0)
            if codes:
                e = jm.JPEGminiError("JPEGmini dejó 1 de 3 fotos sin optimizar.")
                e.left, e.codes, e.bytes_in = 1, codes, 3000
                raise e
            return {"n": 3, "optimized": 1, "already": 2, "bytes_in": 1200, "bytes_out": 1100, "seconds": 1.0}
        return once
    with _Parches() as p:
        p.set(jm, "_run_once", fake([{"KEPT_METADATA_UNREADABLE": 1}, {}]))
        r = jm.run(Path("."), logs.append)
        assert len(calls) == 2 and r["bytes_in"] == 3000 and any("las repito ahora" in m for m in logs)
        calls.clear()
        p.set(jm, "_run_once", fake([{"FILE_HARD_LINK": 1}]))
        try:
            jm.run(Path("."), logs.append)
            raise AssertionError("un enlace duro no debe repetirse")
        except jm.JPEGminiError:
            assert len(calls) == 1
        calls.clear()
        p.set(jm, "_run_once", fake([{"KEPT_METADATA_UNREADABLE": 1}, {"KEPT_METADATA_UNREADABLE": 1}]))
        try:                                             # si vuelve a pasar, el error sube (el paso decide)
            jm.run(Path("."), logs.append)
            raise AssertionError("dos veces seguidas debe fallar")
        except jm.JPEGminiError:
            assert len(calls) == 2


@prueba("(11-dic-2026, el usuario: «que pueda usar mi monitor derecho… que todo sea inmediato») En modo tranquilo un "
        "clic de RawFlow es UNA llamada a SendInput: mover + pulsar + soltar + devolver el cursor (su ratón no se cuela "
        "en medio); sin devolver (submenús) el cursor se queda; fuera del modo tranquilo, como siempre",
        solo_win="SendInput de Windows")
def p147():
    from rawflow import winscreen as ws
    calls = []
    with _Parches() as p:
        p.set(ws, "_send", lambda *i: calls.append([(x.type, x.u.mi.dwFlags) for x in i]))
        p.set(ws, "cursor_pos", lambda: (3000, 50))
        p.set(ws, "user_active", lambda ms=400: False)
        p.set(ws, "_held", lambda: False)
        p.set(ws, "_out_of_the_way", lambda x, y: [])
        p.set(ws, "_set_cursor", lambda x, y: calls.append("set_cursor"))
        old = (ws.QUIET[0], ws.WORK[0], ws._SAVED[0])
        try:
            ws.QUIET[0], ws.WORK[0], ws._SAVED[0] = True, (-1920, 461, 1920, 1080), None
            ws.click(-500, 600)
            assert len(calls) == 1, calls                      # una sola llamada
            flags = [f for _, f in calls[0]]
            assert flags[0] & 0x8001 == 0x8001 and flags[1] == 0x0002 and flags[2] == 0x0004 and flags[3] & 0x8001
            assert len(flags) == 4 and ws._SAVED[0] is None
            calls.clear()
            ws.click(-500, 600, n=2)
            assert len(calls) == 1 and [f for _, f in calls[0]][1:5] == [2, 4, 2, 4]
            calls.clear()
            ws.click(-500, 600, restore=False)                 # submenú: el cursor se queda; luego restore_cursor
            assert len(calls) == 1 and len(calls[0]) == 3 and ws._SAVED[0] == (3000, 50)
            ws.restore_cursor()
            assert calls[-1] == "set_cursor" and ws._SAVED[0] is None
            calls.clear()
            ws.QUIET[0] = False                               # sin modo tranquilo: mover, pulsar y soltar por separado
            ws.click(100, 100)
            assert len(calls) == 3
        finally:
            ws.QUIET[0], ws.WORK[0], ws._SAVED[0] = old


@prueba("(11-dic-2026: el OCR no leía «Elegir carpeta» y Imagen se reintentó 3 veces) El selector de carpetas se "
        "acepta primero por mensajes de Windows (ruta + Aceptar), sin ratón ni OCR; si eso no lo cierra, el OCR de "
        "siempre", solo_win="diálogos de Windows")
def p148():
    from rawflow import imagen_win as iw, winscreen as ws
    seen = []

    class S:
        exe = "ImagenAI.exe"
        log = staticmethod(lambda m: None)
        should_stop = staticmethod(lambda: False)

        def ocr(self, scale=1):
            seen.append("ocr")
            return []

        def window(self):
            return None

    with _Parches() as p:
        p.set(ws, "file_dialogs", lambda exe, words=(): [{"hwnd": 7, "title": "Seleccionar carpeta"}])
        p.set(ws, "dialog_accept", lambda h, path, wait_s=6.0: seen.append(("acepta", h, path)) or True)
        iw._pick_folder(S(), Path("C:/x/DNGs"))
        assert seen == [("acepta", 7, str(Path("C:/x/DNGs")))], seen    # sin OCR ni clics
        seen.clear()
        p.set(ws, "dialog_accept", lambda h, path, wait_s=6.0: seen.append("acepta") or False)
        p.set(iw.time, "time", iter([0, 0, 0, 0, 0, 99, 99, 99, 99]).__next__)
        p.set(iw, "diag", lambda *a, **k: None)
        try:
            iw._pick_folder(S(), Path("C:/x/DNGs"))
        except iw.UIError:
            pass
        assert seen.count("acepta") == 2 and "ocr" in seen, seen       # 2 intentos por mensaje, luego el OCR


@prueba("(15-dic-2026, boda de 282 fotos: en Luminar se perdieron teclas y quedó «C:\\Usersc 2026\\…») Antes de pulsar "
        "«Seleccionar carpeta» se lee el campo: si la ruta no está entera, se reescribe despacio y, si no, por mensaje; "
        "con la ruta mal no se pulsa", solo_win="diálogos de Windows")
def p148b():
    from rawflow import imagen_win as iw, winscreen as ws
    hecho = []

    class S:
        exe = "Luminar Neo.exe"
        log = staticmethod(lambda m: hecho.append(("log", m)))
        keys = staticmethod(lambda c: hecho.append(("keys", c)))
        type = staticmethod(lambda t, delay=0.004: hecho.append(("type", t, delay)))
    ruta = Path("C:/Users/aleja/Desktop/Boda - 12 dic 2026/Fotos finales.exportando")
    mal = "C:\\Usersc 2026\\Fotos finales.exportando"
    with _Parches() as p:
        p.set(iw.time, "sleep", lambda s: None)
        p.set(ws, "file_dialogs", lambda exe, words=(): [{"hwnd": 7, "title": "Seleccionar carpeta"}])
        p.set(ws, "_dlg_edit", lambda h: 70 if h == 7 else None)
        textos = []
        p.set(ws, "dialog_text", lambda e: textos.pop(0))
        puesto = []
        p.set(ws, "dialog_set_text", lambda e, t: puesto.append(t) or bool(puesto_ok[0]))
        puesto_ok = [True]
        textos[:] = [str(ruta)]                                   # entró bien: nada más
        assert iw._path_ok(S(), ruta) and hecho == [], hecho
        textos[:] = [str(ruta) + "\\"]                            # (la barra final no cuenta)
        assert iw._path_ok(S(), ruta) and hecho == [], hecho
        textos[:] = [mal, str(ruta)]                              # se perdieron teclas: otra vez, despacio
        assert iw._path_ok(S(), ruta) and ("type", str(ruta), 0.04) in hecho and not puesto, hecho
        assert ("keys", "ctrl+a") in hecho and any("no entró entera" in x[1] for x in hecho if x[0] == "log"), hecho
        hecho.clear()
        textos[:] = [mal, mal]                                    # despacio tampoco: por mensaje
        assert iw._path_ok(S(), ruta) and puesto == [str(ruta)], puesto
        assert any("directamente" in x[1] for x in hecho if x[0] == "log"), hecho
        puesto.clear()
        puesto_ok[0] = False
        textos[:] = [mal, mal]                                    # nada: no se pulsa el botón
        assert not iw._path_ok(S(), ruta)
        textos[:] = [None]                                        # no se puede leer: como antes
        assert iw._path_ok(S(), ruta)
        p.set(ws, "file_dialogs", lambda exe, words=(): [])       # otro tipo de selector: como antes
        assert iw._path_ok(S(), ruta)


@prueba("(11-dic-2026) Luminar al abrirse dice «No se ha encontrado el catálogo» (se borró el último): se pulsa «Crear "
        "nuevo catálogo» y se guarda uno de arranque; con otra cosa en pantalla no se pulsa nada")
def p149():
    import tempfile
    from rawflow import luminar_win as L
    done = []

    class S:
        def __init__(self, texts):
            self.texts = texts

        def ocr(self, scale=1):
            return [{"t": t, "x": 0, "y": 20 * i, "w": 100, "h": 18} for i, t in enumerate(self.texts)]

        def click_box(self, b, after=0):
            done.append(("clic", b["t"]))

    with _Parches() as p, tempfile.TemporaryDirectory() as d:
        p.set(L, "catalog_dir", lambda: Path(d) / "Catálogos Luminar RawFlow")
        p.set(L, "_save_as", lambda s, path: done.append(("guarda", path.name)))
        assert not L._lost_catalog(S(["Cargando…"]), lambda m: None) and not done
        ok = L._lost_catalog(S(["No se ha encontrado el catálogo Luminar", "Crear nuevo catálogo..",
                                "Selecciona un Catálogo Diferente..."]), lambda m: None)
        assert ok and done == [("clic", "Crear nuevo catálogo.."), ("guarda", "RawFlow arranque.luminarneo")], done


@prueba("(11-dic-2026, «D:\\6 PEPI») Una carpeta arrastrada que parece un evento ofrece «Seguir» y, a la par, «Proyecto "
        "nuevo»: sus RAW originales (sueltos, en Fotos buenas/malas; sin DNG ni basura de macOS) quedan como fotos de "
        "un proyecto nuevo con tu nombre; con un evento a medias, «Proyecto nuevo» lo olvida sin borrar nada")
def p150():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from rawflow import app as ra, pipeline
    base = td.fresh("p150") / "6 PEPI"
    o = base / "Original"
    for n in ("A.NEF", "B.NEF", "Fotos buenas/C.NEF", "Fotos malas/D.NEF"):
        td.write(o / n, b"x" * 50)
    for n in (".DS_Store", "._A.NEF", "DNGs/A.dng", "nota.txt"):
        td.write(o / n, b"x" * 50)
    got = sorted(q.name for q in pipeline.event_raws(base))
    assert got == ["A.NEF", "B.NEF", "C.NEF", "D.NEF"], got
    w = ra.MainWindow()
    w.btn_auto.blockSignals(True)
    w.btn_auto.setChecked(False)
    w.btn_auto.blockSignals(False)
    w._log = lambda m: None
    w.settings = QSettings(str(td.TMP / "p150.ini"), QSettings.Format.IniFormat)
    w.show()
    app.processEvents()
    w._offer_event(base)
    app.processEvents()
    assert w.retry.isVisible() and w.new_btn.isVisible(), "«Proyecto nuevo» debía salir a la par de «Seguir»"
    w.new_btn.click()
    app.processEvents()
    assert not w.retry.isVisible() and not w.new_btn.isVisible() and w.last_event is None
    sueltas = [v for k, v in w.dropped.items() if k.startswith("arrastradas-")]
    assert len(sueltas) == 1 and sorted(Path(x).name for x in sueltas[0]) == got, w.dropped
    assert (o / "A.NEF").exists() and (o / "DNGs" / "A.dng").exists()                  # el origen, intacto
    # evento a medias: «Proyecto nuevo» lo olvida (pendiente fuera), sin fotos cargadas y sin borrar nada
    w.dropped.clear()
    w.settings.setValue("pendiente_evento", str(base))
    w.settings.setValue("pendiente_paso", 3)
    w._offer_pending()
    app.processEvents()
    assert w.retry.isVisible() and w.new_btn.isVisible()
    w.new_btn.click()
    app.processEvents()
    assert not w.settings.value("pendiente_evento", "") and not w.dropped and (o / "A.NEF").exists()
    assert not w.retry.isVisible()
    w.shutdown()
    w.close()
    w.deleteLater()
    app.processEvents()


@prueba("(11-dic-2026, «cierra lo que solo quita rendimiento; deja Google, Claude y Tráiler Cinema») Al empezar, también "
        "en modo tranquilo, se cierran los demás programas; Chrome, Claude, Tráiler y su DaVinci Resolve se quedan, y "
        "el que pregunta «¿guardar?» no se fuerza", solo_win="cierre de programas de Windows")
def p151():
    from rawflow import pipeline as pl, winscreen as ws
    import psutil
    wins = [{"hwnd": i, "pid": 100 + i, "exe": e, "rect": (0, 0, 800, 600)} for i, e in enumerate(
        ("chrome.exe", "claude.exe", "TrailerAutomatico.exe", "Resolve.exe", "Blip.exe", "notepad.exe",
         "NVIDIA Overlay.exe"))]
    killed, closed = [], []

    class P:
        def __init__(self, pid):
            self.pid = pid

        def is_running(self):
            return True

    with _Parches() as p:
        p.set(ws, "windows", lambda *a, **k: wins)
        p.set(pl, "_own_tree", lambda: set())
        p.set(pl, "_under_claude", lambda pid: False)
        apps = pl.windows_apps_to_close()
        # (14-dic-2026) el NVIDIA Overlay (capa del controlador, no se cierra con su X) se queda: en el evento real
        # RawFlow esperaba 12 s por él para nada
        assert sorted(e for e, _ in apps.values()) == ["Blip.exe", "notepad.exe"], apps
        # notepad sigue con su ventana (pregunta «¿guardar?»): con gentle no se fuerza; Blip sí sale
        p.set(ws, "close_window", lambda h: closed.append(h))
        p.set(psutil, "Process", P)
        p.set(pl, "_kill_tree", lambda q: killed.append(q.pid))
        p.set(pl, "background_sweep", lambda *a, **k: [])
        p.set(pl, "_pids_of", lambda exes: set())
        p.set(ws, "windows", lambda *a, **k: [w for w in wins if w["exe"] == "notepad.exe"] if closed else wins)
        r = pl.quit_other_apps_windows(lambda m: None, wait=0.2, keep_extra=[], gentle=True)
        assert r["abiertas"] == ["notepad.exe"] and 105 not in killed and not r["forzadas"], (r, killed)
        killed.clear()
        closed.clear()
        r = pl.quit_other_apps_windows(lambda m: None, wait=0.2, keep_extra=[], gentle=False)
        assert r["forzadas"] == ["notepad.exe"] and 105 in killed, (r, killed)
    # Barrido de fondo: lo que abrió el Explorador (Blip, UGREEN NAS, Pic-Time) SÍ se cierra; lo que cuelga de Claude,
    # de Tráiler o de Chrome, y DaVinci Resolve, no. Lo de la carpeta de Windows, nunca.
    ended = []

    class F:
        def __init__(self, pid, ppid, name, exe):
            self.pid, self.info, self.dead = pid, {"pid": pid, "ppid": ppid, "name": name, "exe": exe,
                                                   "username": "yo"}, False

        def memory_info(self):
            return type("M", (), {"rss": 1})()

        def terminate(self):
            ended.append(self.info["name"])
            self.dead = True

        kill = terminate

        def is_running(self):
            return not self.dead

        def status(self):
            return "running"

    pf = r"C:\Program Files"
    fake = [F(1, 0, "explorer.exe", r"C:\Windows\explorer.exe"),
            F(2, 1, "Blip.exe", pf + r"\Blip\Blip.exe"), F(3, 1, "UGREEN NAS.exe", pf + r"\UGREEN NAS\UGREEN NAS.exe"),
            F(4, 1, "PCPClientNG.exe", pf + r"\pic-time\PCPClientNG.exe"),
            F(5, 1, "claude.exe", r"C:\Users\x\claude.exe"), F(6, 5, "python.exe", r"C:\x\python.exe"),
            F(7, 1, "TrailerAutomatico.exe", r"C:\x\trailerautomatico.exe"), F(8, 7, "Resolve.exe", pf + r"\Resolve.exe"),
            F(9, 1, "chrome.exe", pf + r"\chrome.exe"), F(10, 9, "chrome_helper.exe", pf + r"\helper.exe"),
            F(11, 1, "SearchHost.exe", r"C:\Windows\SystemApps\SearchHost.exe")]
    with _Parches() as p:
        p.set(psutil, "process_iter", lambda attrs=None: fake)
        p.set(psutil, "Process", lambda pid=None: type("Me", (), {"username": lambda self: "yo"})())
        p.set(pl, "_own_tree", lambda: set())
        pl.background_sweep(lambda m: None)
    assert sorted(ended) == ["Blip.exe", "PCPClientNG.exe", "UGREEN NAS.exe"], ended


@prueba("(11-dic-2026, «Boda - 6 dic»: «262 elementos, 262 seleccionados» con 266 DNG, Ctrl+A ×3 en vano) Antes de "
        "seleccionar, se espera a que Bridge liste todos los DNG; si la barra no se lee, no se espera")
def p152():
    from rawflow import imagen_win as iw
    assert iw._bridge_items([{"t": "262 elementos, 262 seleccionado - 2,52 G"}]) == 262
    assert iw._bridge_items([{"t": "7 elementos"}]) == 7 and iw._bridge_items([{"t": "Generando"}]) is None
    reads = iter(["262 elementos, 262 seleccionados", "264 elementos", "266 elementos, 0 seleccionados"])
    seen = []

    class S:
        should_stop = staticmethod(lambda: False)

        def ocr(self, scale=1):
            t = next(reads, "266 elementos")
            seen.append(t)
            return [{"t": t}]

    with _Parches() as p:
        p.set(iw.time, "sleep", lambda s: None)
        iw._bridge_wait_listed(S(), 266)
        assert len(seen) == 3, seen                        # paró en cuanto contó los 266
        seen.clear()
        reads = iter([])
        S.ocr = lambda self, scale=1: seen.append(1) or [{"t": "?"}]
        iw._bridge_wait_listed(S(), 266)
        assert len(seen) == 2, seen                        # sin leer la barra: una mirada (y ampliada) y sigue


@prueba("(11-dic-2026) Horas en 12 h con AM/PM («3:05 PM», «mañana ≈ 12:30 AM»); lo que falta como «6:42» o «5 h 40 "
        "min» (no «340:07»); el ritmo es el real de las últimas fotos, sin el arranque de la primera")
def p153():
    import datetime as dt
    from rawflow import timing as tm
    assert tm.clock(dt.datetime(2026, 12, 11, 15, 5)) == "3:05 PM"
    assert tm.clock(dt.datetime(2026, 12, 11, 0, 40)) == "12:40 AM"
    assert tm.clock(dt.datetime(2026, 12, 11, 12, 0)) == "12:00 PM"
    assert tm.clock(dt.datetime(2026, 12, 11, 9, 7, 31), secs=True) == "9:07:31 AM"
    noche = time.mktime((2026, 12, 11, 23, 30, 0, 0, 0, -1))
    assert tm.end_phrase(3600, noche) == "mañana ≈ 12:30 AM", tm.end_phrase(3600, noche)
    assert tm.end_phrase(600, noche) == "≈ 11:40 PM"
    assert (tm.left_str(5), tm.left_str(402), tm.left_str(20407)) == ("5 s", "6:42", "5 h 40 min")
    p = tm.Pace(3)
    assert p.per() is None
    for t_, n in [(0, 1), (31, 1), (32, 2), (35, 3), (38, 4), (41, 5)]:    # la 1.ª con 31 s de arranque
        p.add(n, t_)
    assert p.per() == 3.0 and p.left(10) == 15.0, (p.per(), p.marks)
    for t_, n in [(47, 6), (53, 7), (59, 8)]:                              # el equipo va más lento: lo sigue
        p.add(n, t_)
    assert p.per() == 6.0, p.per()


def _huella(v):
    import base64
    import numpy as np
    v = np.asarray(v, np.float32)
    return base64.b64encode((v / np.linalg.norm(v)).astype(np.float16).tobytes()).decode("ascii")


def _cerca(base, d, k):
    """Un vector a distancia (1 − coseno) ≈ d de `base` (unitario), girando hacia el eje k."""
    import numpy as np
    b = np.asarray(base, np.float64)
    b /= np.linalg.norm(b)
    e = np.zeros_like(b)
    e[k] = 1.0
    e -= (e @ b) * b
    e /= np.linalg.norm(e)
    a = np.arccos(1 - d)
    return np.cos(a) * b + np.sin(a) * e


@prueba("(11-dic-2026, «deja pasar tomas repetidas») Repetidas con la huella de CLIP: la misma toma a 11 s y a "
        "0,03 se junta (antes, a más de 5 s, no); la misma escena en vertical nunca; a 0,07 es otra foto; una serie "
        "larga se junta entera (antes, 5 como mucho); sin huella, como antes")
def p154():
    import numpy as np
    from rawflow import seleccion as sel
    rng = np.random.default_rng(7)
    base = rng.normal(size=768)

    def fila(n, t, v, ori="h"):
        return {"foto": f"F{n}.jpg", "t": t, "ev": 0.0, "motor": "win", "ori": ori, "clip_emb": _huella(v),
                "dists": [0.5, 0.5, 0.5, 0.5]}
    a = [fila(1, 0, base), fila(2, 11, _cerca(base, 0.03, 1)), fila(3, 20, _cerca(base, 0.02, 2)),
         fila(4, 22, _cerca(base, 0.02, 3), ori="v"),            # vertical: otra foto
         fila(5, 60, rng.normal(size=768))]                       # otra escena
    g = sel.repeat_groups(a, sel.DUP_DIST_WIN)
    assert g == [[0, 1, 2]], g
    b = [fila(1, 0, base), fila(2, 5, _cerca(base, 0.08, 1))]      # a 0,08 y 5 s: otra foto (14-dic: 0,07 ya junta)
    assert sel.repeat_groups(b, sel.DUP_DIST_WIN) == [], sel.repeat_groups(b)
    serie = [fila(k, 0.8 * k, _cerca(base, 0.01 * (k % 3), 1 + k)) for k in range(9)]
    assert sel.repeat_groups(serie, sel.DUP_DIST_WIN) == [list(range(9))], sel.repeat_groups(serie)
    d = sel.decide([dict(r) for r in serie])
    assert len(d) == 8 and all(v.startswith("repetida") for v in d.values()), d     # se queda 1 de 9 (15-dic-2026:
    #                                                                                   antes 2, «una de respaldo»)
    viejo = [{k: v for k, v in r.items() if k != "clip_emb" and not k.startswith("_")} for r in a]   # sin huella
    assert sel.repeat_groups(viejo, sel.DUP_DIST_WIN) == []


@prueba("(11-dic-2026, «tomas del suelo y techo») Al techo: sin nadie y CLIP ve pared/techo ≥ 0,60 (o suelo+techo "
        "≥ 0,95), o la gente solo asoma por ABAJO y techo ≥ 0,10; una buena (techo 0,01) no")
def p155():
    from rawflow import seleccion as sel
    sin = {"foto": "a.jpg", "caras": [], "personas": 0, "lum": 120, "negro": 2, "quemado": 1, "desv": 50}
    assert "techo" in sel._accidental(dict(sin, clip_techo=0.7, clip_suelo=0.1))
    assert "techo" in sel._accidental(dict(sin, clip_techo=0.5, clip_suelo=0.5))
    assert sel._accidental(dict(sin, clip_techo=0.3, clip_suelo=0.2)) == ""
    abajo = [{"x": 0.4, "y": 0.93, "w": 0.04, "h": 0.05}, {"x": 0.6, "y": 0.94, "w": 0.03, "h": 0.04}]
    assert "techo" in sel._accidental({"foto": "b.jpg", "caras": abajo, "clip_techo": 0.2})
    assert sel._accidental({"foto": "b.jpg", "caras": abajo, "clip_techo": 0.01}) == ""
    medio = [{"x": 0.4, "y": 0.4, "w": 0.1, "h": 0.1}]
    assert sel._accidental({"foto": "c.jpg", "caras": medio, "clip_techo": 0.9}) == ""
    # «remember» no guarda la huella (2 KB por foto) ni lo interno
    filas = [{"foto": "x.jpg", "clip_emb": "AAAA", "_emb": object(), "lum": 3}]
    import json as _j
    import tempfile
    d = Path(tempfile.mkdtemp())
    orig = sel._data_dir
    sel._data_dir = lambda: d
    try:
        sel.remember(d, filas, {"x.jpg": "toma negra"})
        r = _j.loads((d / sel.APARTADAS_FILE).read_text(encoding="utf-8").splitlines()[-1])
    finally:
        sel._data_dir = orig
    assert r["fila"] == {"foto": "x.jpg", "lum": 3}, r


@prueba("(11-dic-2026, «Boda - 6 dic»: ninguna foto con lo de CLIP) Las fotos que CLIP no contestó se le mandan a un "
        "CLIP nuevo y vuelven con «suelo», «techo» y la huella; si faltan pocas (< 3), no")
def p156():
    import numpy as np
    from rawflow import clip_win, seleccion_win as sw
    mandadas = []

    class FakeClip:
        def add(self, i, rgb):
            mandadas.append(i)

        def finish(self):
            return {i: {"borrosa": 0.1, "suelo": 0.2, "techo": 0.3, "emb": "QUJD"} for i in mandadas}

        def cancel(self):
            pass
    rows = [{"foto": f"{k}.dng", "caras": []} for k in range(5)]
    rows[1]["clip_suelo"] = 0.5                                          # esta ya la miró
    rows[3]["error"] = "sin vista previa"
    orig = (clip_win.Clip.start, sw.read_raw, sw._clip_ready)
    clip_win.Clip.start = classmethod(lambda cls, log=None: FakeClip())
    sw.read_raw = lambda p: (np.zeros((400, 600, 3), np.uint8), {})
    sw._clip_ready = lambda: True
    try:
        dichos = []
        n = sw._clip_redo(rows, [f"{k}.dng" for k in range(5)], dichos.append, {0: {"clip": None}})
        poco = [{"foto": "a", "caras": []}, {"foto": "b", "caras": [], "clip_suelo": 0.1}]
        n2 = sw._clip_redo(poco, ["a", "b"], dichos.append)
    finally:
        clip_win.Clip.start, sw.read_raw, sw._clip_ready = orig
    assert n == 3 and sorted(mandadas) == [0, 2, 4], (n, mandadas)
    assert rows[0]["clip_techo"] == 0.3 and rows[0]["clip_emb"] == "QUJD" and rows[1]["clip_suelo"] == 0.5
    assert "clip_suelo" not in rows[3] and n2 == 0
    assert any("no miró 3 fotos" in m for m in dichos), dichos


@prueba("(11-dic-2026, la cache de Hugging Face se vació y la Selección siguió sin SigLIP2 ni Gemma, callada) Los "
        "modelos se buscan primero en la carpeta propia de RawFlow, y lo que falte se dice")
def p157():
    import tempfile
    from rawflow import clip_win
    d = Path(tempfile.mkdtemp())
    viejo = {k: os.environ.get(k) for k in ("LOCALAPPDATA", "HF_HUB_CACHE")}
    os.environ["LOCALAPPDATA"] = str(d)
    os.environ["HF_HUB_CACHE"] = str(d / "hf_vacia")
    try:
        assert clip_win._snapshot(clip_win.REPO_SIGLIP) is None
        assert any("SigLIP2 (caras" in f for f in clip_win.faltan())
        s = Path(clip_win.hub_propio()) / clip_win.REPO_SIGLIP / "snapshots" / "abc"
        s.mkdir(parents=True)
        for f in clip_win.ARCHIVOS:
            (s / f).write_text("x")
        assert clip_win._snapshot(clip_win.REPO_SIGLIP) == str(s)
        assert not any("SigLIP2 (caras" in f for f in clip_win.faltan())
    finally:
        for k, v in viejo.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _qt_app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    _bounded_events(app)
    # (15-dic-2026) el Windows de GitHub tiene apagados los «Efectos de animación» y RawFlow lo respeta (sin
    # animaciones): las 13 pruebas de animaciones fallaban allí (en la 5.11, colgadas). Aquí se prueban las animaciones
    # como en un PC normal; lo que hace RawFlow con el sistema sin animaciones lo prueban las suyas.
    from rawflow import theme as _T
    _T._REDUCE_MOTION[:] = [False]
    return app


def _bounded_events(app) -> None:
    """(15-dic-2026) La 5.11 se colgó 6 h en GitHub en la prueba 158: en su máquina lenta, con las ventanas de pruebas
    anteriores animándose (temporizadores de 33 ms), `processEvents()` sin tope no volvía nunca (siempre había otro
    fotograma pendiente) y `_girar` no llegaba a mirar el reloj. Con tope (50 ms por llamada) siempre vuelve."""
    if getattr(type(app), "_rf_bounded", False):
        return
    from PySide6.QtCore import QEventLoop
    orig = type(app).processEvents

    def processEvents(*a):  # noqa: N802
        if not a:
            return orig(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        return orig(*a)
    try:
        type(app).processEvents = staticmethod(processEvents)
        type(app)._rf_bounded = True
    except (TypeError, AttributeError):
        pass


def _girar(app, seg: float, cada=None):
    """Deja correr la interfaz `seg` segundos; `cada()` después de cada vuelta (para ir midiendo)."""
    fin = time.perf_counter() + seg
    while time.perf_counter() < fin:
        app.processEvents()
        if cada:
            cada()
        time.sleep(0.003)


@prueba("(14-dic-2026, «sigue puliendo… bugs con las animaciones») Al soltar una carpeta, «2 eventos» y la línea del "
        "destino CRECEN desde 0 (lo de debajo baja suave; antes el nombre subía 20 px y Empezar bajaba 10 de golpe, y "
        "el chip centrado se quedaba en 17 px y saltaba a 30); al irse se ENCOGEN; y si vuelven a mitad, desde ahí")
def p158():
    app = _qt_app()
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget
    from rawflow import anim
    win = QWidget()
    lay = QVBoxLayout(win)
    lay.setSpacing(0)
    lay.addStretch(3)
    arriba, abajo = QLabel("¿Cómo se llama el evento?"), QLabel("Empezar")
    chip = QPushButton("2 eventos")
    chip.setFixedHeight(30)
    chip.setStyleSheet("padding: 0 12px;")        # (su alto «ideal» queda por debajo de 30, como en RawFlow)
    chip.hide()
    lay.addWidget(arriba)
    lay.addWidget(chip, 0, Qt.AlignmentFlag.AlignHCenter)
    lay.addWidget(abajo)
    lay.addStretch(4)
    win.resize(600, 400)
    win.show()
    _girar(app, 0.2)
    y0 = abajo.y()
    vistos = []
    anim.reveal(chip)
    _girar(app, 0.6, lambda: vistos.append((chip.height(), abajo.y())))
    altos = [h for h, _ in vistos]
    assert altos[-1] == 30 and chip.minimumHeight() == chip.maximumHeight() == 30, (altos[-5:], chip.maximumHeight())
    assert all(b >= a for a, b in zip(altos, altos[1:])), f"el alto no crece siempre: {altos}"
    assert max(b - a for a, b in zip(altos, altos[1:])) <= 16, f"crece a saltos: {altos}"
    ys = [y0] + [y for _, y in vistos]
    assert max(abs(b - a) for a, b in zip(ys, ys[1:])) <= 10, f"lo de debajo salta: {ys}"
    assert len(set(altos)) >= 4, f"no se vio crecer: {altos}"
    # se va: se encoge (sigue «visible» mientras tanto) y al final se oculta, con su alto de siempre
    anim.conceal(chip)
    assert chip.isVisible() and anim.leaving(chip)
    _girar(app, 0.14)
    medio = chip.height()
    assert 0 < medio < 30, medio
    anim.reveal(chip)                              # vuelve a mitad: no se oculta, crece desde donde iba
    assert not anim.leaving(chip)
    hs = []
    _girar(app, 0.6, lambda: hs.append(chip.height()))
    assert chip.isVisible() and chip.height() == 30, (chip.isVisible(), chip.height())
    assert hs[0] >= medio - 2, (medio, hs[:4])
    anim.conceal(chip)
    _girar(app, 0.6)
    assert not chip.isVisible() and not anim.leaving(chip)
    assert chip.minimumHeight() == chip.maximumHeight() == 30
    win.close()


@prueba("(14-dic-2026) La línea de estado no parpadea: 40 avisos seguidos («Selección IA: 3 de 120…», «4 de 120…») "
        "entran con UN fundido (antes 41: cada número nuevo volvía a empezar desde el 30 %); un mensaje distinto tras "
        "una pausa, con el suyo")
def p159():
    app = _qt_app()
    from PySide6.QtWidgets import QVBoxLayout, QWidget
    from rawflow import anim, widgets
    cuenta = [0]
    orig = anim.fade_in
    anim.fade_in = lambda *a, **k: (cuenta.__setitem__(0, cuenta[0] + 1), orig(*a, **k))[1]
    try:
        win = QWidget()
        s = widgets.StatusLabel("")
        s.fade_changes = True
        QVBoxLayout(win).addWidget(s)
        win.resize(700, 80)
        win.show()
        s.setText("Mirando la memoria…")
        _girar(app, 0.8)
        c0 = cuenta[0]
        for i in range(1, 41):
            s.setText(f"Selección IA: {i} de 120 fotos · {i * 3} s")
            _girar(app, 0.03)
        assert cuenta[0] - c0 == 1, cuenta[0] - c0
        _girar(app, 0.8)
        c0 = cuenta[0]
        s.setText("✓ Selección IA: 100 buenas · 20 en «Descartadas»")
        assert cuenta[0] - c0 == 1, cuenta[0] - c0
        assert widgets._shape("faltan 5 h 40 min") == widgets._shape("faltan 4 h 2 min")
        assert widgets._shape("Copiando 1.234 fotos") != widgets._shape("Revelando 1.234 fotos")
        win.close()
    finally:
        anim.fade_in = orig


@prueba("(14-dic-2026) El cristal del lobby sigue al contenido SUAVE (antes cambiaba de tamaño de golpe) y no se queda "
        "con el tamaño viejo cuando el muro está quieto; un cambio grande del lobby (Modo selección, Empezar ↔ "
        "Reintentar) se funde en vez de saltar, sin apilar fundidos")
def p160():
    app = _qt_app()
    from PySide6.QtCore import QRect, QRectF
    from PySide6.QtWidgets import QLabel, QWidget
    from rawflow import anim, muro
    caja = [QRect(100, 100, 600, 300)]
    host = QWidget()
    host.resize(900, 600)
    m = muro.Muro(host, content=lambda: caja[0])
    m._glass_check()
    assert m._gl_to == QRectF(caja[0]) and m._dirty
    m._glass_step(0.016, instant=False)            # el primero: ya en su sitio
    assert m._gl == QRectF(caja[0])
    caja[0] = QRect(100, 80, 600, 360)             # el contenido crece (llegó «2 eventos»)
    m._dirty = False
    m._glass_check()                               # (lo llama cada pintado: el muro se repinta aunque esté quieto)
    assert m._dirty, "el muro quieto debía repintarse con el cristal nuevo"
    altos = []
    for _ in range(40):
        m._glass_step(0.016, instant=False)
        altos.append(m._gl.height())
    assert 300 < altos[0] < 360, altos[:3]
    assert all(b >= a for a, b in zip(altos, altos[1:])) and altos[-1] == 360, altos
    assert max(b - a for a, b in zip([300] + altos, altos)) < 30, altos[:5]
    assert m._glass_step(0.016, instant=True) is False and m._gl == QRectF(caja[0])
    # fundido de escena
    QLabel("antes", host).move(200, 200)
    host.show()
    _girar(app, 0.1)
    anim.crossfade(host, QRect(50, 50, 700, 400))
    f1 = host._rf_xfade
    assert f1.isVisible() and f1.op == 1.0 and f1.geometry() == QRect(50, 50, 700, 400)
    anim.crossfade(host)                           # otro cambio enseguida: no se apila otro fundido
    assert host._rf_xfade is f1
    _girar(app, 0.6)
    try:
        quedo = f1.isVisible()
    except RuntimeError:                           # (ya se borró: bien)
        quedo = False
    assert not quedo, "el fundido debía acabar e irse"
    host.close()


@prueba("(14-dic-2026) Avisos apilados: cuando se va el de abajo, los demás bajan deslizándose (antes, de golpe)")
def p161():
    app = _qt_app()
    from PySide6.QtWidgets import QWidget
    from rawflow import ux
    host = QWidget()
    host.resize(1000, 700)
    host.show()
    a = ux.toast(host, "Primero", "info", 60000)
    _girar(app, 0.05)
    b = ux.toast(host, "Segundo", "ok", 60000)
    _girar(app, 0.6)
    yb, ya = b.y(), a.y()
    a.close_now()
    pos, ts = [], []
    _girar(app, 0.9, lambda: (pos.append(b.y()), ts.append(time.monotonic())))
    assert pos[-1] == ya, (pos[-1], ya)            # acabó en el sitio del que se fue
    pasos = [abs(q - p) for p, q in zip([yb] + pos, pos)]
    # (15-dic-2026, mejora 911) con el equipo cargado una muestra puede llegar 70 ms tarde y el aviso avanza lo de esos
    # 70 ms (pasada completa del 14-dic: 23 px): eso no es un salto de la animación. Solo cuenta un salto de más de
    # 16 px si llegó a su hora (≤ 25 ms desde la muestra anterior)
    dts = [0.0] + [q - p for p, q in zip(ts, ts[1:])]
    saltos = [(x, round(dt * 1000)) for x, dt in zip(pasos, dts) if x > 16 and dt <= 0.025]
    assert not saltos and sum(1 for x in pasos if x) >= 4, (pasos, saltos)
    host.close()


@prueba("(14-dic-2026, «sigue puliendo») Menú ⚙: una sección se pliega y despliega con su alto y el menú la SIGUE "
        "fotograma a fotograma (antes el contenido se iba de golpe y el menú cambiaba ~300 px en un fotograma; luego, "
        "con la curva del fundido, aún daba tirones de 53-61 px); acaba en el alto justo")
def p162():
    app = _qt_app()
    from rawflow import app as ra
    w = ra.MainWindow()
    w.btn_auto.blockSignals(True)
    w.btn_auto.setChecked(False)
    w.btn_auto.blockSignals(False)
    w._log = lambda m: None
    try:
        w.setGeometry(0, 0, 1600, 1000)
        w.show()
        _girar(app, 0.3)
        w._open_menu()
        _girar(app, 0.6)
        head, body = w.menu_sections["pasos"]
        if not head.isChecked():
            head.click()
            _girar(app, 0.8)
        alto0 = w.menu.height()
        for paso in ("plegar", "desplegar"):
            head.click()
            if paso == "plegar":
                assert body.isVisible() and ra.anim.leaving(body), "debía irse encogiéndose, no de golpe"
            # la animación se lleva a mano, fotograma a fotograma de 60 Hz (16 ms): con el reloj, en la batería
            # entera (decenas de ventanas de otras pruebas) un fotograma tardaba 30-100 ms y no se veía casi nada
            a = body._rf_height
            assert a is not None, f"{paso}: sin animación de alto"
            a.pause()
            hs = [w.menu.height()]
            for t in range(16, a.duration(), 16):
                a.setCurrentTime(t)
                hs.append(w.menu.height())
            a.resume()
            _girar(app, 0.5)
            hs.append(w.menu.height())
            saltos = [abs(b - x) for x, b in zip(hs, hs[1:])]
            assert len(set(hs)) >= 10, f"{paso}: no se vio moverse ({hs})"
            assert max(saltos) <= 45, f"{paso}: tirón de {max(saltos)} px en un fotograma ({hs})"
            if paso == "plegar":
                assert not body.isVisible() and hs[-1] < alto0 - 100, (body.isVisible(), hs[-1], alto0)
            else:
                assert body.isVisible() and abs(hs[-1] - alto0) <= 2, (hs[-1], alto0)
                assert body.minimumHeight() == 0 and body.maximumHeight() >= 16777215, \
                    "la sección debía recuperar sus límites"
        w.menu.hide()
    finally:
        w.shutdown()
        w.close()
        w.deleteLater()
        app.processEvents()


@prueba("(14-dic-2026, «sigue puliendo») La tira de fotos finales (168 px) entra creciendo desde 0 y se va "
        "encogiéndose con sus fotos puestas (antes aparecía y se iba de golpe y todo el lobby saltaba)")
def p163():
    app = _qt_app()
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget
    from rawflow.ux_dialogos import ResultStrip
    carpeta = td.fresh("p163")
    for i in range(1, 6):
        im = QImage(300, 200, QImage.Format.Format_RGB32)
        im.fill(QColor(40 * i, 90, 120))
        im.save(str(carpeta / f"{i}.jpg"))
    win = QWidget()
    lay = QVBoxLayout(win)
    lay.setSpacing(0)
    lay.addStretch(1)
    tira = ResultStrip()
    abajo = QLabel("Empezar")
    lay.addWidget(tira, 0, Qt.AlignmentFlag.AlignHCenter)
    lay.addWidget(abajo)
    lay.addStretch(1)
    win.resize(1200, 700)
    win.show()
    _girar(app, 0.2)
    hs, ys = [], [abajo.y()]
    tira.set_folder(carpeta)
    _girar(app, 0.7, lambda: (hs.append(tira.height()), ys.append(abajo.y())))
    assert tira.isVisible() and hs[-1] == 168, hs[-3:]
    assert hs[0] < 60 and len(set(hs)) >= 6, f"no creció desde 0: {hs[:6]}"
    assert max(abs(b - a) for a, b in zip(ys, ys[1:])) <= 30, f"lo de debajo saltó: {ys}"
    assert tira.minimumHeight() == tira.maximumHeight() == 168
    _girar(app, 0.4)
    n_fotos = len(tira.imgs)
    hs = []
    tira.set_folder(None)
    assert tira.isVisible(), "debía irse encogiéndose, no de golpe"
    _girar(app, 0.6, lambda: hs.append(tira.height()))
    assert not tira.isVisible() and len(set(hs)) >= 6, (tira.isVisible(), hs[:6])
    assert len(tira.imgs) == n_fotos, "se va con sus fotos puestas (no en blanco)"
    assert tira.minimumHeight() == tira.maximumHeight() == 168
    win.close()


def _evento_retocado(n: int):
    """Evento con n RAW, sus DNG con Imagen, sus JPEG de Imagen y las finales ya numeradas (1…n)."""
    ev = td._evento_tandas(n)
    t0 = time.time() - 7200
    for i, q in enumerate(sorted((ev / core.RAW_SUBFOLDER).glob("*.ARW"))):
        os.utime(q, (t0 + i * 60, t0 + i * 60))
    dngs, fin = ev / core.OUTPUT_SUBFOLDER, ev / core.FINAL_SUBFOLDER
    for i in range(n):
        td.write(dngs / f"DSC{1000 + i}-DxO_DeepPRIME XD3.dng", DNG_IMAGEN)
        td.write(core.event_of_dngs(dngs) / core.IMAGEN_SUBFOLDER / f"DSC{1000 + i}.jpg",
                 jpeg_xmp(f"DSC{1000 + i}.ARW", True))
        td.write(fin / f"{i + 1}.jpg", jpeg_xmp(f"DSC{1000 + i}.ARW", True, extra=b"RETOCADA"))
    return ev, fin


@prueba("(14-dic-2026, «previene errores o reintentos, verifica cada paso») Una foto final que Retouch4me dejó cortada "
        "a medias (se cerró escribiéndola): al acabar el paso se abre cada JPEG por el final, la cortada se borra y se "
        "rehace SOLO esa, al momento y con su número, sin gastar un reintento del evento; antes pasaba así a Luminar, "
        "a la presentación y a las fotos finales")
def p164():
    ev, fin = _evento_retocado(6)
    entera = (fin / "4.jpg").read_bytes()
    (fin / "4.jpg").write_bytes(entera[:-120])             # sin su marca de fin
    assert core.jpeg_cut(fin / "4.jpg") and not core.jpeg_cut(fin / "3.jpg")
    with td._Falsos() as f:
        p = td._correr(ev, core.STEP_RET)
    assert "failed_step" not in p.summary, p.summary
    assert [c[0] for c in f.ret_calls] == [1], f.ret_calls  # solo la cortada
    assert finales(ev) == list(range(1, 7)) and core.source_stem(fin / "4.jpg") == "dsc1003"
    assert not any(core.jpeg_cut(q) for q in fin.glob("*.jpg"))
    assert core.STEP_RET in p.retried and p.summary["enteras"][core.STEP_RET] == 6, p.summary.get("enteras")
    st, txt = p.summary["checks"][core.STEP_RET]
    assert st == "ok" and "enteras" in txt, (st, txt)


@prueba("(14-dic-2026) Si Retouch4me vuelve a dejar la foto cortada, el evento SE PARA en Retouch4me con qué foto y "
        "qué hacer (ninguna cortada se entrega); y un JPEG de la cámara raro (no empieza como JPEG, o con datos detrás "
        "de su final) ni se juzga ni se borra")
def p165():
    from rawflow import retouch_engine as re_
    ev, fin = _evento_retocado(4)
    (fin / "2.jpg").unlink()
    with td._Falsos() as f:
        orig = re_.retouch

        def corta(src, dest, *a, **k):
            antes = set(Path(dest).glob("*.jpg"))
            n = orig(src, dest, *a, **k)
            for q in set(Path(dest).glob("*.jpg")) - antes:    # lo recién retocado sale cortado
                q.write_bytes(q.read_bytes()[:-120])
            return n
        f._set(re_, "retouch", corta)
        from rawflow.pipeline import Pipeline
        p = Pipeline(ev, [], DXO, "CINEMA", [], core.STEP_RET, off=(core.STEP_SEL,))
        fin_ = []
        p.finished_all.connect(lambda e, err: fin_.append(err))
        p._run_steps()
    msg = fin_[-1] if fin_ else ""
    assert p.summary.get("failed_step") == core.STEP_RET, p.summary
    assert "cortadas a medias" in msg and "Reintentar" in msg, msg
    assert not any(core.jpeg_cut(q) for q in fin.glob("*.jpg")), "una cortada se quedó en las finales"
    assert [c[0] for c in f.ret_calls] == [1, 1], f.ret_calls      # una vez al momento, no más
    # lo que no es de un programa del evento no se juzga
    d = td.fresh("p165_jpeg_raros")
    (d / "raro.jpg").write_bytes(b"RIFF" + b"x" * 5000)
    (d / "relleno.jpg").write_bytes(b"\xff\xd8" + b"a" * 9000 + b"\xff\xd9" + b"\x00" * 3000)
    (d / "vacio.jpg").write_bytes(b"")
    assert not core.jpeg_cut(d / "raro.jpg") and not core.jpeg_cut(d / "relleno.jpg")
    assert core.jpeg_cut(d / "vacio.jpg") and not core.jpeg_cut(d / "no_existe.jpg")


@prueba("(14-dic-2026) Luminar: con todas ya en la carpeta, espera a que cada JPEG esté ENTERO (antes bastaban 3 s sin "
        "crecer: una que aún escribía, a 100 % y a un disco lento, pasaba cortada); si alguna sigue cortada, lo dice")
def p166():
    import threading
    from rawflow import luminar_win
    d = td.fresh("p166_luminar")
    fotos = []
    for k in range(1, 4):
        q = d / f"{k}.jpg"
        q.write_bytes(b"\xff\xd8" + bytes([k]) * 4000 + (b"\xff\xd9" if k != 3 else b""))
        fotos.append(q)
    threading.Timer(0.8, lambda: (d / "3.jpg").write_bytes(b"\xff\xd8" + b"\x03" * 4000 + b"\xff\xd9")).start()
    log = []
    t0 = time.time()
    assert luminar_win._whole(fotos, log.append, most=5) == []
    assert 0.7 < time.time() - t0 < 3, time.time() - t0
    (d / "2.jpg").write_bytes(b"\xff\xd8" + b"\x02" * 4000)          # esta no acaba nunca
    t0 = time.time()
    assert luminar_win._whole(fotos, log.append, most=1.2) == [d / "2.jpg"]
    assert time.time() - t0 < 2.5 and "siguen cortadas: 2.jpg" in log[-1], log


def _mp4(mdat: int = 5000, grande: bool = False, moov: bool = True) -> bytes:
    """MP4 mínimo: ftyp + mdat (de 64 bits si `grande`) + moov (al final, como lo deja CineSlide)."""
    import struct
    ftyp = struct.pack(">I4s", 20, b"ftyp") + b"isom" + struct.pack(">I", 512) + b"isom"
    datos = b"\x00" * mdat
    md = (struct.pack(">I4sQ", 1, b"mdat", 16 + mdat) if grande else struct.pack(">I4s", 8 + mdat, b"mdat")) + datos
    mv = struct.pack(">I4s", 108, b"moov") + b"\x00" * 100
    return ftyp + md + (mv if moov else b"")


@prueba("(14-dic-2026, «sigue puliendo», verificar cada paso) La presentación: un video que CineSlide dejó cortado a "
        "medias (o vacío) no se entrega ni cuenta como «ya estaba hecha»; el paso lo rehace y el panel dice «video "
        "cortado» (antes, «videos al día» con solo ver el archivo). Un video entero, con caja de 64 bits o no, sí vale")
def p167():
    from rawflow import pipeline as pl
    d = td.fresh("p167_mp4")
    casos = {"entero.mp4": (_mp4(), False), "grande.mp4": (_mp4(grande=True), False),
             "cortado.mp4": (_mp4()[:-300], True), "sin_moov.mp4": (_mp4(moov=False), True),
             "vacio.mp4": (b"", True), "falso.mp4": (b"MP4", False)}        # (lo que no es MP4 no se juzga)
    for nombre, (datos, cortado) in casos.items():
        (d / nombre).write_bytes(datos)
        assert core.mp4_cut(d / nombre) == cortado, nombre
    assert not core.mp4_cut(d / "no_existe.mp4")
    # la presentación al día solo con los dos videos enteros
    ev = td.fresh("p167_ev")
    fin, out = ev / pl.LUM_DIR, ev / pl.PRES_DIR
    td.write(fin / "1.jpg", b"\xff\xd8" + b"a" * 2000 + b"\xff\xd9")
    time.sleep(0.05)
    for k in ("horizontal", "vertical"):
        td.write(out / f"Presentación {k}.mp4", _mp4())
    assert pl.presentation_current(out, fin)
    (out / "Presentación vertical.mp4").write_bytes(_mp4()[:-300])
    assert not pl.presentation_current(out, fin), "un video cortado no es una presentación al día"
    p = pl.Pipeline(ev, [], DXO, "CINEMA", [], 0, off=(core.STEP_SEL,))
    p._mini_busy = lambda: False
    p._verify_step(core.STEP_PRES, "done")
    st, txt = p.summary["checks"][core.STEP_PRES]
    assert st == "warn" and "cortado" in txt and "vertical" in txt, (st, txt)


@prueba("(14-dic-2026, «sigue mejorando las animaciones») La tira de fotos finales: al crecer y al encogerse, las fotos "
        "no se aplastan (se dibujan con su alto de siempre y la tira las destapa) y no hay «división por cero» en "
        "cada fotograma; las pequeñas entran una tras otra (escalonadas) y los fundidos van con el reloj")
def pa1():
    app = _qt_app()
    import io
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget
    from rawflow.ux_dialogos import ResultStrip
    carpeta = td.fresh("pa1")
    for i in range(1, 8):
        im = QImage(300, 200, QImage.Format.Format_RGB32)
        im.fill(QColor(30 * i, 90, 120))
        im.save(str(carpeta / f"{i}.jpg"))
    win = QWidget()
    lay = QVBoxLayout(win)
    lay.addStretch(1)
    tira = ResultStrip()
    lay.addWidget(tira, 0, Qt.AlignmentFlag.AlignHCenter)
    lay.addWidget(QLabel("Empezar"))
    lay.addStretch(1)
    win.resize(1200, 700)
    win.show()
    _girar(app, 0.2)
    err, old = io.StringIO(), sys.stderr
    sys.stderr = err
    altos_grande = []
    try:
        tira.set_folder(carpeta)
        _girar(app, 0.8, lambda: altos_grande.append(tira._layout()[0].height()))
        ent = sorted(tira._t_in.values())
        assert len(ent) >= 5, ent
        assert all(b - a >= ResultStrip.STAGGER_S - 1e-6 for a, b in zip(ent, ent[1:])), "no entran escalonadas"
        _girar(app, 0.6)
        assert all(f == 1.0 for f in tira.fade.values()), tira.fade
        # fundido de la grande con el reloj: a mitad de tiempo, a mitad de camino (no según las vueltas)
        tira._swap(2)
        t0 = time.monotonic()
        while time.monotonic() - t0 < ResultStrip.SWAP_S * 0.5:
            app.processEvents()
            time.sleep(0.003)
        tira._tick()
        assert 0.3 < tira.k < 0.75, tira.k
        tira.set_folder(None)
        _girar(app, 0.6, lambda: (altos_grande.append(tira._layout()[0].height()), tira.repaint()))
    finally:
        sys.stderr = old
    assert set(altos_grande) == {150.0}, f"las fotos cambiaban de alto con la tira: {sorted(set(altos_grande))[:5]}"
    assert "ZeroDivisionError" not in err.getvalue() and "Traceback" not in err.getvalue(), err.getvalue()[-600:]
    assert not tira.isVisible()
    win.close()


@prueba("(14-dic-2026, «microanimaciones») Interruptor: el paso del ratón se funde (antes el color saltaba) y, "
        "pulsado, la palanca se estira; al soltar vuelve; se dibuja sin fallos en todos los estados")
def pa2():
    app = _qt_app()
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QEnterEvent
    from PySide6.QtWidgets import QWidget, QVBoxLayout
    from rawflow.widgets import SwitchButton
    win = QWidget()
    b = SwitchButton("Luminar", win)
    QVBoxLayout(win).addWidget(b)
    win.resize(300, 80)
    win.show()
    _girar(app, 0.1)
    vals = []
    app.sendEvent(b, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
    _girar(app, 0.3, lambda: vals.append(b._h))
    assert vals[-1] == 1.0 and any(0.05 < v < 0.95 for v in vals), vals[:8]
    b.pressed.emit()
    _girar(app, 0.2)
    assert b._p == 1.0, b._p
    b.grab()
    b.released.emit()
    b.setChecked(True)
    _girar(app, 0.4)
    assert b._p == 0.0 and b._k == 1.0, (b._p, b._k)
    b.pressed.emit()
    _girar(app, 0.2)
    b.grab()
    b.released.emit()
    from PySide6.QtCore import QEvent
    app.sendEvent(b, QEvent(QEvent.Type.Leave))
    _girar(app, 0.4)
    assert b._h == 0.0, b._h
    win.close()


@prueba("(14-dic-2026, «microanimaciones») Barra de progreso: si vuelve a empezar (paso nuevo) se vacía ya, no "
        "se desliza HACIA ATRÁS como si se deshiciera; al llegar al 100 % la cruza un destello que se apaga")
def pa3():
    app = _qt_app()
    from rawflow.widgets import SlimProgress
    b = SlimProgress()
    b.resize(400, 8)
    b.show()
    b.setValue(0.7)
    _girar(app, 0.5)
    assert abs(b._value - 0.7) < 1e-6, b._value
    b.setValue(0.1)
    assert abs(b._value - 0.1) < 1e-6, f"se deslizó hacia atrás: {b._value}"
    fl = []
    b.setValue(1.0)
    _girar(app, 1.4, lambda: fl.append(getattr(b, "_flash", 0.0)))
    assert any(0.1 < f < 0.9 for f in fl), fl[::6]
    assert fl[-1] == 0.0 and abs(b._value - 1.0) < 1e-6, (fl[-1], b._value)
    b.setValue(0.4)
    _girar(app, 0.1)
    b.setValue(1.0, animate=False)                 # sin animar (de golpe): sin destello
    _girar(app, 0.5)
    assert getattr(b, "_flash", 0.0) == 0.0
    b.grab()
    b.close()


@prueba("(14-dic-2026, «microanimaciones») Avisos: una línea fina enseña lo que les queda; con el ratón encima se "
        "quedan quietos (no se van mientras los lees) y al salir siguen, al menos 1,2 s")
def pa4():
    app = _qt_app()
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QEnterEvent
    from PySide6.QtWidgets import QWidget
    from rawflow import ux
    host = QWidget()
    host.resize(1000, 700)
    host.show()
    t = ux.toast(host, "Copiando a la memoria", "info", 1500)
    _girar(app, 0.4)
    r0 = t.remaining()
    assert 0.55 < r0 < 0.9, r0
    t.grab()
    app.sendEvent(t, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
    r1 = t.remaining()
    _girar(app, 1.6)
    assert not getattr(t, "_closing", False), "se fue con el ratón encima"
    assert abs(t.remaining() - r1) < 1e-6, (t.remaining(), r1)
    app.sendEvent(t, QEvent(QEvent.Type.Leave))
    _girar(app, 0.9)
    assert not getattr(t, "_closing", False), "al salir debía quedarle al menos 1,2 s"
    _girar(app, 0.8)
    assert getattr(t, "_closing", False), "no se fue sola al salir el ratón"
    # (17-dic-2026, fallos.log del 16-dic) con el ratón YA encima al aparecer, show() manda Enter/Leave al momento:
    # antes «'Toast' object has no attribute 'timer'» / «'_paused'»; ahora el aviso sale y se va solo igual
    orig_show = ux.Toast.show

    def show_con_raton(self):
        orig_show(self)
        app.sendEvent(self, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
        app.sendEvent(self, QEvent(QEvent.Type.Leave))
    ux.Toast.show = show_con_raton
    errores, hook = [], sys.excepthook
    sys.excepthook = lambda *a: errores.append(a[1])          # (un fallo dentro de enterEvent no sube: se imprime)
    try:
        t2 = ux.toast(host, "Con el ratón encima", "info", 300)
    finally:
        ux.Toast.show, sys.excepthook = orig_show, hook
    assert not errores, errores
    assert t2.timer.isActive() or getattr(t2, "_closing", False), "sin temporizador: no se iría nunca"
    _girar(app, 1.6)
    assert getattr(t2, "_closing", False), "con el ratón encima al aparecer no se fue sola"
    host.close()


@prueba("(14-dic-2026, «microanimaciones») Botón con onda: con el teclado (Espacio, Intro) la onda sale del centro "
        "(antes solo con el ratón); repetida al mantener la tecla, no")
def pa5():
    app = _qt_app()
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QVariantAnimation
    from rawflow.widgets import RippleButton
    b = RippleButton("Empezar")
    b.resize(200, 48)
    b.show()
    _girar(app, 0.05)
    app.sendEvent(b, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier))
    assert b._a.state() == QVariantAnimation.State.Running
    assert (b._pos.x(), b._pos.y()) == (100.0, 24.0), b._pos
    b.grab()
    _girar(app, 0.6)
    app.sendEvent(b, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier, "", True))
    assert b._a.state() != QVariantAnimation.State.Running, "con la tecla mantenida no se repite"
    b.close()


@prueba("(14-dic-2026, «sigue puliendo») Pasos de la secuencia: el ratón encima se funde; el brillo del paso en "
        "marcha entra y, al acabar, se apaga girando (antes aparecía y se iba de golpe) y luego deja de repintarse; "
        "el número que pasa a «✓» se funde")
def pa6():
    app = _qt_app()
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QEnterEvent
    from PySide6.QtWidgets import QHBoxLayout, QWidget
    from rawflow import app as ra
    win = QWidget()
    pill = ra.StepPill(3, "Imagen AI", "→ Imagen AI")
    pill.setProperty("n", 3)
    QHBoxLayout(win).addWidget(pill)
    win.resize(260, 80)
    win.show()
    _girar(app, 0.1)
    hs = []
    app.sendEvent(pill, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
    _girar(app, 0.3, lambda: hs.append(pill._h))
    assert hs[-1] == 1.0 and any(0.05 < h < 0.95 for h in hs), hs[:8]
    app.sendEvent(pill, QEvent(QEvent.Type.Leave))
    _girar(app, 0.4)
    assert pill._h == 0.0
    gs = []
    pill.set("run")
    assert pill._sweep.isActive()
    _girar(app, 0.6, lambda: gs.append(pill._g))
    assert gs[-1] == 1.0 and any(0.05 < g < 0.95 for g in gs), gs[:8]
    pill.grab()
    gs = []
    pill.set("done")
    assert pill._sweep.isActive(), "el brillo debía apagarse girando, no cortarse"
    _girar(app, 0.8, lambda: gs.append(pill._g))
    assert gs[-1] == 0.0 and any(0.05 < g < 0.95 for g in gs), gs[:8]
    assert not pill._sweep.isActive(), "quieto, no debe seguir repintándose"
    assert pill.num.text() == "✓"
    pill.grab()
    pill.set("run")
    win.hide()                                     # oculta: ni gira ni se queda a medias
    assert not pill._sweep.isActive() and pill._g == 1.0
    win.show()
    _girar(app, 0.05)
    assert pill._sweep.isActive()
    win.close()


@prueba("(14-dic-2026, «sigue puliendo») Color del texto con fundido (`anim.tint`): las filas de tiempos pasan de "
        "gris a lima y a verde sin saltar; acaba en el color justo; sin verse la ventana, se pone ya")
def pa7():
    app = _qt_app()
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QLabel
    from rawflow import anim
    from rawflow import theme as T
    lbl = QLabel("12 min")
    anim.tint(lbl, T.MUTED)                        # (oculta: ya)
    assert lbl._rf_tint.rgba() == QColor(T.MUTED).rgba()
    lbl.show()
    vistos = []
    anim.tint(lbl, T.ACCENT)
    _girar(app, 0.5, lambda: vistos.append(lbl._rf_tint.name()))
    assert lbl._rf_tint.rgba() == QColor(T.ACCENT).rgba(), lbl._rf_tint.name()
    assert len(set(vistos)) >= 4, f"saltó de golpe: {sorted(set(vistos))}"
    assert QColor(T.ACCENT).name()[1:].upper() in lbl.styleSheet().upper()
    anim.tint(lbl, T.OK, extra="font-weight:600;")
    anim.tint(lbl, T.DANGER)                       # cambio a mitad: sigue desde donde iba, acaba en el último
    _girar(app, 0.5)
    assert lbl._rf_tint.rgba() == QColor(T.DANGER).rgba()
    lbl.close()


@prueba("(14-dic-2026, «quita los números en las carpetas que me entregas») El evento: «Original», «Fotos finales», "
        "«Presentación de fotos», sin número. Uno de antes («1 Original», «2 Fotos finales», «3 Presentación de "
        "fotos») se reconoce al arrastrarlo, se leen sus RAW y al seguirlo se renombra solo (las mismas fotos, nada "
        "copiado ni borrado), con la marca de JPEGmini al día (si no, volvería a aligerar las ya aligeradas)")
def pa8():
    from rawflow import pipeline as pl
    assert (core.RAW_SUBFOLDER, core.LUMINAR_SUBFOLDER, core.PRES_SUBFOLDER) == (
        "Original", "Fotos finales", "Presentación de fotos")
    assert all(not s.split("/")[0][0].isdigit() for s in (core.OUTPUT_SUBFOLDER, core.IMAGEN_SUBFOLDER,
                                                           core.FINAL_SUBFOLDER, core.JPEG_SIN_SUBFOLDER))
    ev = td.fresh("pa8") / "Boda - 5 dic 2026"
    viejas = {"1 Original/Fotos buenas/A.ARW": b"R" * 40, "1 Original/Fotos malas/B.ARW": b"R" * 40,
              "1 Original/DNGs/A-DxO_DeepPRIME XD3.dng": b"D" * 40, "1 Original/Retouch4me/1.jpg": b"J",
              "2 Fotos finales/1.jpg": b"F", "3 Presentación de fotos/Presentación horizontal.mp4": b"V",
              "1 Original/.rawflow_jpegmini_2 Fotos finales.json": b"{}"}
    for k, v in viejas.items():
        td.write(ev / k, v)
    ino = {k: os.stat(ev / k).st_ino for k in viejas}
    assert pl.event_root(ev) == ev and pl.event_root(ev / "2 Fotos finales") == ev       # se reconoce
    assert sorted(q.name for q in pl.event_raws(ev)) == ["A.ARW", "B.ARW"]               # sin el DNG
    hecho = core.migrate_event_layout(ev)
    assert sorted(x.name for x in ev.iterdir()) == ["Fotos finales", "Original", "Presentación de fotos"], hecho
    nuevo = {k: k.replace("1 Original", "Original").replace("2 Fotos finales", "Fotos finales")
             .replace("3 Presentación de fotos", "Presentación de fotos") for k in viejas}
    nuevo["1 Original/.rawflow_jpegmini_2 Fotos finales.json"] = "Original/.rawflow_jpegmini_Fotos finales.json"
    assert all(os.stat(ev / nuevo[k]).st_ino == ino[k] for k in viejas), "no son los mismos archivos"
    assert core.migrate_event_layout(ev) == []                                          # otra vez: nada
    assert core.is_event_dir("Original") and core.is_event_dir("Fotos finales") and core.is_event_dir("1 Original")
    assert not core.is_event_dir("Originales") and not core.is_event_dir("Fotos finales de Ana")


@prueba("(14-dic-2026, «saca los DNGs de la carpeta y déjalos dentro de Original renombrados: Boda - 5 dic 2026 -1, "
        "-2, -3…») Al acabar, cada DNG va suelto en «Original» con el número de SU foto final (lo dicen sus "
        "metadatos), con su .xmp; el que no tiene final, detrás; nada se pisa ni se copia; las tandas (enlaces) y "
        "«DNGs» se van; y el evento sigue contando como terminado (esos DNG no son fotos por procesar)")
def pa9():
    from rawflow import pipeline as pl
    from rawflow.ux_dialogos import find_pair
    ev = td.fresh("pa9") / "Boda - 5 dic 2026"
    dngs = ev / core.OUTPUT_SUBFOLDER
    nombre = lambda s: f"{s}-DxO_DeepPRIME XD3.dng"
    for s in ("DSC1000", "DSC1001", "DSC1002", "DSC1003"):
        td.write(dngs / nombre(s), td._mini_dng())
    td.write(dngs / "DSC1001-DxO_DeepPRIME XD3.xmp", b"<x:xmpmeta>imagen</x:xmpmeta>")
    td.write(dngs / core.APARTADAS, b"{}")
    tanda = dngs / "Tanda 1"
    tanda.mkdir()
    os.link(dngs / nombre("DSC1000"), tanda / nombre("DSC1000"))        # enlace: el mismo archivo
    fin = pl.deliver_dir(ev)
    # las finales en el orden en que se tomaron, que NO es el de los nombres: 1 ← DSC1002, 2 ← DSC1000, 3 ← DSC1001
    for n, s in ((1, "DSC1002"), (2, "DSC1000"), (3, "DSC1001")):
        td.write(fin / f"{n}.jpg", jpeg_xmp(f"{s}.ARW", True))
    ino = {s: os.stat(dngs / nombre(s)).st_ino for s in ("DSC1000", "DSC1001", "DSC1002", "DSC1003")}
    assert pl.event_cleaned(ev), "el evento de la prueba debía contar como terminado"
    n, avisos = core.rename_dngs(ev, fin)
    raw = ev / core.RAW_SUBFOLDER
    esperado = {"DSC1002": 1, "DSC1000": 2, "DSC1001": 3, "DSC1003": 4}                  # DSC1003, sin final: detrás
    assert n == 4 and not avisos, (n, avisos)
    for s, k in esperado.items():
        q = raw / f"Boda - 5 dic 2026 -{k}.dng"
        assert q.is_file() and os.stat(q).st_ino == ino[s], (s, k)                      # el mismo archivo, renombrado
    assert (raw / "Boda - 5 dic 2026 -3.xmp").read_bytes().endswith(b"imagen</x:xmpmeta>")   # su .xmp, con él
    assert not dngs.exists(), list(dngs.rglob("*")) if dngs.exists() else ""           # «DNGs» y su tanda, fuera
    assert [q.name for q in core.named_dngs(ev)][:2] == ["Boda - 5 dic 2026 -1.dng", "Boda - 5 dic 2026 -2.dng"]
    assert core.good_raws(ev) == [] and pl.event_raws(ev) == []                         # no son fotos por procesar
    assert pl.event_cleaned(ev) and pl.resume_step(ev) is None                         # sigue terminado: nada que rehacer
    par = find_pair(ev, fin)
    assert par is not None and par[0].stem.rsplit(" -", 1)[1] == par[1].stem, par      # «-k.dng» ↔ «k.jpg»
    assert core.rename_dngs(ev, fin) == (0, [])                                         # otra vez: nada
    # un evento terminado ANTES (sus DNG aún en «DNGs»): al volver a abrirlo no se rehace nada, pero se ordenan
    import types
    ev3 = td.fresh("pa9c") / "Boda - 6 dic 2026"
    td.write(ev3 / core.OUTPUT_SUBFOLDER / nombre("Z1"), td._mini_dng())
    td.write(pl.deliver_dir(ev3) / "1.jpg", jpeg_xmp("Z1.ARW", True))
    dicho, nada = [], (lambda *a, **k: None)                            # noqa: E731
    falso = types.SimpleNamespace(start_at=0, ev_dir=ev3, files=[], off=(), summary={}, _warn=dicho.append,
                                  step=types.SimpleNamespace(emit=nada), finished_all=types.SimpleNamespace(emit=nada),
                                  detail=types.SimpleNamespace(emit=dicho.append))
    falso._rename_dngs = lambda: pl.Pipeline._rename_dngs(falso)
    for k in ("_move", "_dxo", "_select", "_imagen", "_retouch", "_luminar", "_present", "_jpegmini"):
        setattr(falso, k, lambda k=k: (_ for _ in ()).throw(AssertionError(f"no debía rehacer {k}")))
    pl.Pipeline._run_steps(falso)
    assert [q.name for q in core.named_dngs(ev3)] == ["Boda - 6 dic 2026 -1.dng"], dicho
    assert falso.summary.get("dng_renombrados") == 1 and not (ev3 / core.OUTPUT_SUBFOLDER).exists(), dicho
    # un nombre ya ocupado no se pisa: ese DNG se queda donde estaba
    ev2 = td.fresh("pa9b") / "XV años - 6 dic 2026"
    td.write(ev2 / core.OUTPUT_SUBFOLDER / nombre("A1"), td._mini_dng())
    td.write(ev2 / core.RAW_SUBFOLDER / "XV años - 6 dic 2026 -1.dng", b"OTRO")
    n, avisos = core.rename_dngs(ev2, None)
    assert n == 0 or (ev2 / core.RAW_SUBFOLDER / "XV años - 6 dic 2026 -2.dng").is_file(), (n, avisos)
    assert (ev2 / core.RAW_SUBFOLDER / "XV años - 6 dic 2026 -1.dng").read_bytes() == b"OTRO"
    # el aviso es el de un nombre que ya existía o el DNG fue al siguiente número libre: nunca se pierde nada
    assert len(list((ev2 / core.RAW_SUBFOLDER).rglob("*.dng"))) == 2


@prueba("(14-dic-2026, «verifica que estás escogiendo en DxO DeepPRIME XD3 comprimido para que pesen menos los "
        "DNGs») El preajuste se deja SIEMPRE en DeepPRIME XD3 y DNG comprimido (aunque alguien lo cambie en PureRAW), "
        "y al acabar DxO se comprueba en los DNG mismos: si no son XD3 o la imagen no va en JPEG XL, avisa")
def pa10():
    import json
    import struct

    def dng(comp, sub=True):                 # IFD0 = vista previa (JPEG); la imagen principal en una SubIFD
        ent = lambda tag, typ, val: struct.pack("<HHI", tag, typ, 1) + (            # noqa: E731
            struct.pack("<HH", val, 0) if typ == 3 else struct.pack("<I", val))
        sub_off = 8 + 2 + 12 * 3 + 4
        ifd0 = struct.pack("<H", 3) + ent(254, 4, 1) + ent(259, 3, 7) + ent(330, 4, sub_off) + struct.pack("<I", 0)
        ifd1 = struct.pack("<H", 2) + ent(254, 4, 0) + ent(259, 3, comp) + struct.pack("<I", 0)
        return b"II" + struct.pack("<HI", 42, 8) + ifd0 + ifd1 + bytes(2000)
    d = td.fresh("pa10")
    xl = td.write(d / "A-DxO_DeepPRIME XD3.dng", dng(core.DNG_JPEG_XL))
    sin = td.write(d / "B-DxO_DeepPRIME XD3.dng", dng(7))
    otro = td.write(d / "C-DxO_DeepPRIME 3.dng", dng(core.DNG_JPEG_XL))
    assert core.dng_compression(xl) == core.DNG_JPEG_XL and core.dng_compression(sin) == 7   # la principal, no la vista
    assert core.dng_compression(td.write(d / "mini.dng", td._mini_dng())) is None
    assert core.dng_quality([xl])[0] == []
    assert any("JPEG XL" in m for m in core.dng_quality([xl, sin])[0])
    assert any("XD3" in m for m in core.dng_quality([xl, otro])[0])
    # el preajuste: con otro método y sin comprimir, RawFlow lo deja en XD3 comprimido (en un archivo de prueba)
    presets = d / "ProcessingPresets.json"
    presets.write_text(json.dumps([{"name": "Otro", "ProcessingTypedValue": 3},
                                   {"name": "CINEMA", "ProcessingTypedValue": 3, "DngCompressionTypeSavedValue": 0,
                                    "LuminanceValue": 45}]), encoding="utf-8")
    real = core.pureraw_presets_file
    try:
        core.pureraw_presets_file = lambda app_path="": presets
        assert core.ensure_preset_first("", "CINEMA", destination=d / "DNGs") == "CINEMA"
    finally:
        core.pureraw_presets_file = real
    c = json.loads(presets.read_text(encoding="utf-8"))[0]
    assert c["name"] == "CINEMA" and c["ProcessingTypedValue"] == core.DXO_XD3 == 5, c
    assert c["DngCompressionTypeSavedValue"] == core.DNG_COMPRESSION == 1 and c["DngOutputFormat"] is True, c
    assert c["LuminanceValue"] == 45                                    # lo demás del preajuste, como estaba


@prueba("(14-dic-2026, «hay botones que tiemblan… el botón de Empezar… y pule más los datos reales») El brillo de "
        "Empezar respira sin cambiar de radio (con el escalado de Windows el texto saltaba 1 px); el saltito del "
        "icono de Boda/XV va dentro de un hueco fijo (el texto no se corre); el barrido de programas no se rompe con un "
        "proceso que se cierra a medias (KeyError: 'exe' del evento real); y el «quedan» no baila con cada foto")
def pa11():
    import types
    from PySide6.QtWidgets import QPushButton, QWidget, QVBoxLayout
    from rawflow import anim, timing as tm
    from rawflow import pipeline as pl
    from rawflow.widgets import RippleButton, set_button_icon
    app = _qt_app()
    host = QWidget()
    lay = QVBoxLayout(host)
    go = RippleButton("Empezar", objectName="primary")
    kind = QPushButton("  Boda", objectName="kindPill")
    lay.addWidget(go)
    lay.addWidget(kind)
    host.show()
    g = anim.Glow(go)
    g.b.window().isActiveWindow = lambda: True
    radios, alfas = set(), set()
    for _ in range(25):
        g._last = 0
        g._tick()
        radios.add(g.eff.blurRadius())
        alfas.add(g.eff.color().alpha())
    assert radios == {anim.Glow.RADIUS}, radios                   # el radio no cambia: el botón no se mueve
    assert len(alfas) > 5, alfas                                   # respira la intensidad
    g.b.window().isActiveWindow = lambda: False
    for _ in range(30):
        g._last = 0
        g._tick()
    assert g.eff.color().alpha() == 0 and g.eff.blurRadius() == anim.Glow.RADIUS
    # el icono crece dentro de su hueco: el botón pide siempre el mismo tamaño y el icono sí cambia
    set_button_icon(kind, "ph.heart", "#DDDDDD", 16, box=21)
    if getattr(kind, "_rf_icon", None):                            # (sin qtawesome no hay icono: nada que mirar)
        antes, caja = kind.sizeHint(), kind.iconSize()
        iconos, tams = set(), set()
        anim.bounce_icon(kind, 16, 21, ms=200)
        fin = time.monotonic() + 0.4
        while time.monotonic() < fin:
            app.processEvents()
            iconos.add(kind.icon().cacheKey())
            tams.add((kind.sizeHint().width(), kind.iconSize().width()))
        assert tams == {(antes.width(), caja.width())}, (tams, antes, caja)
        assert len(iconos) > 2, "el icono no dio el saltito"
    host.close()
    host.deleteLater()
    # el barrido con un proceso que llega sin «exe» (se cerró mientras se listaban): sigue, no revienta
    import psutil
    real = psutil.process_iter
    raro = types.SimpleNamespace(pid=999999, info={"pid": 999999, "name": "fantasma.exe"})
    try:
        psutil.process_iter = lambda attrs=None, **k: iter(list(real(attrs)) + [raro])
        assert pl.background_sweep(filtro=lambda p: False) == []
    finally:
        psutil.process_iter = real
    # el «quedan»: con DxO a rachas (2 s, 4 s, 2 s, 4 s…) baja parejo; sin contar el arranque (≈30 s)
    p, c = tm.Pace(30), tm.Countdown()
    p.add(0, 0.0)                                                  # arranca DxO: no se mide
    t, crudo, visto = 30.0, [], []
    for n in range(1, 201):
        t += 2.0 if n % 2 else 4.0
        p.add(n, t)
        if p.per() is not None:
            crudo.append(p.per() * (200 - n))
            visto.append(int(c.update(crudo[-1], t)))
    assert abs(p.per() - 3.0) < 0.05, p.per()                      # el ritmo de verdad, sin el arranque
    sube = lambda xs: sum(1 for a, b in zip(xs, xs[1:]) if b > a + 1)   # noqa: E731
    assert sube(visto) <= sube(crudo) // 3, (sube(visto), sube(crudo))
    assert abs(visto[100] - (200 - 102) * 3.0) < 15, visto[100]   # y acierta (98 fotos × 3 s)


@prueba("(14-dic-2026, «sigue puliendo las animaciones») En la pantalla de proceso, el renglón de detalle ya no sube y "
        "baja entero cada vez que DxO cuenta una foto («102 / 249 DNG» → «103 / 249 DNG»): las cifras se funden en su "
        "sitio; cuando cambia el MENSAJE sí entra subiendo. Y los números van con cifras de igual ancho (no bailan)")
def pa12():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import types
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtGui import QFont, QImage, QRegion
    from PySide6.QtWidgets import QWidget
    _qt_app()
    from rawflow import runscreen
    from rawflow.pipeline import STEPS
    assert runscreen._shape("102 / 249 DNG  ·  quedan 6:25") == runscreen._shape("103 / 249 DNG  ·  quedan 6:22")
    assert runscreen._shape("102 / 249 DNG") != runscreen._shape("Bridge: 3 de 249 JPEG")
    reloj = [9000.0]
    orig = runscreen.time
    runscreen.time = types.SimpleNamespace(monotonic=lambda: reloj[0], perf_counter=time.perf_counter,
                                           strftime=time.strftime, time=time.time)
    W, H = 960, 540
    rs = runscreen.RunScreen(STEPS)
    try:
        rs.open("Boda Ana y Luis", "249 fotos", 1)
        rs.timer.stop()
        rs.setGeometry(QRect(0, 0, W, H))
        rs.set_step(1, "run")
        img = QImage(W, H, QImage.Format.Format_RGB32)
        y, h = rs._detail_y(H)
        L = rs._lay(W, H)

        def alto(texto, dt):
            """Centro vertical de la tinta del renglón de detalle, `dt` s después de cambiarlo a `texto`."""
            rs.set_detail(texto)
            reloj[0] += dt
            img.fill(0)
            rs.render(img, QPoint(0, 0), QRegion(QRect(0, 0, W, H)), QWidget.RenderFlag(0))
            sy = n = 0
            for yy in range(int(y) - 14, int(y + h) + 14):
                for xx in range(int(L["gx"]), int(L["gx"]) + 260):
                    if img.pixelColor(xx, yy).lightness() > 70:
                        sy, n = sy + yy, n + 1
            return sy / n if n else None
        rs.set_detail("101 / 249 DNG  ·  2.6 s por foto  ·  quedan 6:30")
        reloj[0] += 2.0
        quieto = alto("102 / 249 DNG  ·  2.6 s por foto  ·  quedan 6:25", 1.0)
        reloj[0] += 2.0
        medio = alto("103 / 249 DNG  ·  2.6 s por foto  ·  quedan 6:22", 0.12)       # a mitad del cambio
        assert quieto is not None and medio is not None and abs(medio - quieto) < 1.0, (quieto, medio)
        reloj[0] += 2.0
        otro = alto("Bridge: 3 de 249 JPEG", 0.12)                                       # otro mensaje: entra subiendo
        assert otro is not None and abs(otro - quieto) >= 1.0, (quieto, otro)
        f = rs._f(15, tnum=True)
        assert f.featureValue(QFont.Tag("tnum")) == 1 if hasattr(f, "featureValue") else True
    finally:
        runscreen.time = orig
        rs.timer.stop()
        rs.deleteLater()


def _jpg_con_hora(fecha: str) -> bytes:
    """Un JPEG pequeño con la hora de la toma (DateTimeOriginal) en su EXIF."""
    import struct
    import cv2
    import numpy as np
    ok, enc = cv2.imencode(".jpg", np.full((64, 64, 3), 128, np.uint8))
    f = fecha.encode() + b"\x00"
    tiff = (b"II*\x00" + struct.pack("<I", 8)
            + struct.pack("<H", 1) + struct.pack("<HHII", 0x8769, 4, 1, 26) + struct.pack("<I", 0)
            + struct.pack("<H", 1) + struct.pack("<HHII", 0x9003, 2, len(f), 44) + struct.pack("<I", 0) + f)
    app1 = b"\xff\xe1" + struct.pack(">H", 2 + 6 + len(tiff)) + b"Exif\x00\x00" + tiff
    data = enc.tobytes()
    return data[:2] + app1 + data[2:]


@prueba("(14-dic-2026, «de 1000 fotos solo me descartas 5 o 10… tienes que ver fotos repetidas») Repetidas: la "
        "misma toma a 16 s ya no se «rescata» como momento único; ráfaga a 0,3 s y 0,08 se junta; a 3 s y 0,065 con "
        "OTRA gente en el sitio (fila de saludos) no; las fotos se ordenan por la hora de la cámara, no del archivo")
def pa13():
    import numpy as np
    from rawflow import seleccion as sel, seleccion_win as win
    rng = np.random.default_rng(11)
    base = rng.normal(size=768)

    def fila(n, t, v, caras=()):
        return {"foto": f"G{n}.jpg", "t": t, "ev": 0.0, "motor": "win", "ori": "h", "clip_emb": _huella(v),
                "caras": [dict(c) for c in caras], "nit": 100.0}
    # 1) la misma decoración a 16 s (0,035): una sobra y NO vuelve por «momento único»
    a = [fila(1, 0, base), fila(2, 16, _cerca(base, 0.035, 1)), fila(3, 200, rng.normal(size=768))]
    d = sel.decide(a)
    assert list(d) == ["G2.jpg"] and d["G2.jpg"].startswith("repetida"), d
    # 2) ráfaga: 0,3 s a 0,08 → repetida (antes, a ≤ 10 s, solo hasta 0,06)
    b = [fila(1, 0, base), fila(2, 0.3, _cerca(base, 0.08, 1))]
    assert sel.repeat_groups(b, sel.DUP_DIST_WIN) == [[0, 1]]
    # 3) a 3 s y 0,065: con la misma pareja en el mismo sitio, repetida; con otra gente (saludos), no
    p1 = [{"x": 0.2, "y": 0.3, "w": 0.08, "h": 0.1}, {"x": 0.6, "y": 0.3, "w": 0.08, "h": 0.1}]
    p2 = [{"x": 0.45, "y": 0.5, "w": 0.05, "h": 0.07}, {"x": 0.85, "y": 0.2, "w": 0.06, "h": 0.08}]
    misma = [fila(1, 0, base, p1), fila(2, 3, _cerca(base, 0.065, 1), p1)]
    otra = [fila(1, 0, base, p1), fila(2, 3, _cerca(base, 0.065, 1), p2)]
    assert sel.repeat_groups(misma, sel.DUP_DIST_WIN) == [[0, 1]]
    assert sel.repeat_groups(otra, sel.DUP_DIST_WIN) == []
    # …y a 0,03 se junta siempre (como antes, sin mirar a nadie)
    assert sel.repeat_groups([fila(1, 0, base, p1), fila(2, 3, _cerca(base, 0.03, 1), p2)], sel.DUP_DIST_WIN) == [[0, 1]]
    # 4) orden de la toma: la hora de la cámara manda sobre la fecha del archivo
    tmp = td.fresh("pa13")
    for n, h in (("A1.jpg", "2026:12:14 10:00:05"), ("A2.jpg", "2026:12:14 10:00:01"), ("A3.jpg", "2026:12:14 10:00:09")):
        (tmp / n).write_bytes(_jpg_con_hora(h))
    assert win.shot_time(str(tmp / "A2.jpg")) < win.shot_time(str(tmp / "A1.jpg")) < win.shot_time(str(tmp / "A3.jpg"))
    assert win.shot_time(str(tmp / "no.jpg")) is None


@prueba("(14-dic-2026) Selección: una repetida no se salva por «se le ve la cara» si en la otra toma sale la misma "
        "gente (solo se movió) o se la reconoce por su huella; sí si en la otra falta alguien. Y una «cara» dudosa "
        "en una foto nítida (los anillos entre hojas) no la aparta como movida")
def pa14():
    from rawflow import seleccion as sel
    novia = {"x": 0.40, "y": 0.30, "w": 0.10, "h": 0.14, "calidad": 0.7, "px": 400}
    movida = dict(novia, x=0.58, y=0.36)                       # la misma persona, otro sitio: no se empareja
    x = {"foto": "a.jpg", "caras": [novia]}
    assert sel.better_in(x, {"foto": "b.jpg", "caras": [movida]}) == ""                       # sale igual
    otro = {"x": 0.1, "y": 0.1, "w": 0.02, "h": 0.03, "calidad": 0.5, "px": 60}            # alguien lejos al fondo
    dos = {"foto": "c.jpg", "caras": [novia, dict(novia, x=0.7)]}
    assert sel.better_in(dos, {"foto": "d.jpg", "caras": [dict(novia, x=0.2, y=0.6)]}) == "se le ve la cara"
    # con huella: la reconoce aunque en la otra salga menos gente
    v = [0.1 * k for k in range(1, 9)]
    dos_id = {"foto": "e.jpg", "caras": [dict(novia, id=v), dict(novia, x=0.7, id=[-a for a in v])]}
    y_id = {"foto": "f.jpg", "caras": [dict(novia, x=0.05, y=0.6, id=list(v)), otro]}
    assert sel._seen_by_id(dos_id["caras"][0], y_id["caras"]) and not sel._seen_by_id(dos_id["caras"][1], y_id["caras"])
    # cara falsa: dudosa (0,65, sin malla) en una foto con algo muy nítido → no «ninguna cara está nítida»
    falsa = {"x": 0.6, "y": 0.07, "w": 0.05, "h": 0.08, "px": 297, "nit": 2.7, "nitn": 0.019, "conf": 0.651,
             "malla": 0.004, "calidad": 0.18, "ojoI": 0.3, "ojoD": 0.3}
    anillos = {"foto": "g.jpg", "caras": [falsa], "nitz": 1.07, "lum": 110, "quemado": 1}
    assert "ninguna cara" not in sel._defect(anillos), sel._defect(anillos)
    assert "ninguna cara" in sel._defect(dict(anillos, nitz=0.2))                    # todo movido: sí
    assert "ninguna cara" in sel._defect(dict(anillos, caras=[dict(falsa, conf=0.9, malla=0.9)]))   # cara de verdad


@prueba("(14-dic-2026, «sigue mejorando las animaciones y la interfaz») Ventana «Fotos malas»: al recuperar, la lista "
        "NO se rehace (las demás conservan su miniatura y no se vuelven a leer), los contadores se ponen al día, cada "
        "repetida dice cuál se queda, las miniaturas aparecen con un fundido y las columnas llenan el ancho")
def pa15():
    import cv2
    import numpy as np
    app = _qt_app()
    from rawflow import descartar, malas_dialog as md, seleccion as sel
    base = td.fresh("pa15")
    for k in range(5):
        cv2.imwrite(str(base / f"F{k}.jpg"), np.full((200, 300, 3), 40 * k, np.uint8))
    datos = base / "_datos"
    datos.mkdir()
    orig = sel._data_dir
    sel._data_dir = lambda: datos
    try:
        sel.apply(base, {"F1.jpg": "repetida: se queda F0 (la mejor de las dos: casi idénticas)",
                         "F2.jpg": "repetida: se quedan F0 y F3 (las 2 mejores de las 3: una de respaldo)",
                         "F4.jpg": "toma negra (tapa puesta, sin flash o disparo sin querer)"}, descartar.DIR_NAME)
        assert md._kept_of("repetida: se queda F0 (la mejor de las dos: casi idénticas)") == "queda F0"
        assert md._kept_of("repetida: se quedan F0 y F3 (las 2 mejores de las 3: una de respaldo)") == "quedan F0 y F3"
        d = md.MalasDialog(None, folder=base)
        d.resize(1100, 700)
        d.show()
        t0 = time.monotonic()
        while d.worker.isRunning() and time.monotonic() - t0 < 20:
            app.processEvents()
            time.sleep(0.02)
        app.processEvents()
        assert d.grid.count() == 3 and all(d.items[n].data(md.R_PIX) is not None for n in d.items), d.items
        assert d.fade.isActive() or all(it.data(md.R_T) is None for it in d.items.values())
        cols = (d.grid.viewport().width() - 2) // d.grid.gridSize().width()
        assert d.grid.gridSize().width() >= md.CELL_W and cols >= 1
        vw = d.grid.viewport().width() - md.GRID_MARGIN
        assert vw - cols * d.grid.gridSize().width() < cols, "sobra hueco a la derecha"
        xs = {d.grid.visualItemRect(d.grid.item(i)).x() for i in range(d.grid.count())}
        assert len(xs) == min(cols, d.grid.count()), (xs, cols)            # Qt mete de verdad todas las columnas
        worker = d.worker
        pix = d.items["F4.jpg"].data(md.R_PIX).cacheKey()
        d.items["F1.jpg"].setSelected(True)
        assert d.back.text() == "Recuperar 1"
        d._restore()
        app.processEvents()
        assert (base / "F1.jpg").exists() and d.grid.count() == 2 and "F1.jpg" not in d.items
        assert d.worker is worker, "se volvió a leer todo"
        assert d.items["F4.jpg"].data(md.R_PIX).cacheKey() == pix, "perdió su miniatura"
        assert d.intro.text().startswith("2 fotos"), d.intro.text()
        d.grab()                                                  # se pinta sin errores (tarjetas, marca, etiquetas)
        d.done(0)
    finally:
        sel._data_dir = orig


@prueba("(14-dic-2026, «activa el reemplazo de Imagen AI… que la IA local nivele las exposiciones») El modelo de "
        "«Editar con RawFlow» conoce la Sony FX30 (su temperatura; el matiz, del general, que lo acierta mejor) y lleva "
        "la exposición +0,07 de las bodas de diciembre; las demás cámaras siguen igual")
def pa16():
    from rawflow import balance, nivelar
    m = nivelar._model()
    wb = m["wb"]
    fx = wb["cameras"].get("sony ilme-fx30")
    assert fx and fx["tint"] == "general" and fx["profile"] == "Adobe Standard" and len(fx["mean"]) == 45, fx
    assert abs(m["targets"]["Exposure2012"].get("ajuste_dic", 0) - 0.07) < 1e-9
    tags = {"model": "ILME-FX30", "make": "SONY", "neutral": [0.45, 1.0, 0.62], "ab": [1.0, 1.0, 1.0],
            "cm1": [0.8664, -0.4056, 0.0403, -0.4565, 1.2378, 0.2453, -0.0301, 0.0889, 0.7157],
            "cm2": [0.7374, -0.2389, -0.0551, -0.5435, 1.3162, 0.2519, -0.1006, 0.1795, 0.6552], "ill1": 17, "ill2": 21}
    f = list(fx["mean"])                                     # una foto «media» de la FX30
    p = balance.predict(f, tags, wb)
    nueva = balance.predict(f, dict(tags, model="OTRA"), wb)  # la misma, como cámara que no aprendió
    assert p["Tint"] == nueva["Tint"], (p, nueva)             # matiz del general
    assert p["Temperature"] != nueva["Temperature"] and 2000 <= p["Temperature"] <= 50000, (p, nueva)
    assert p["CameraProfile"] == "Adobe Standard"
    sony = dict(tags, model="ILCE-7M3")                       # una cámara de antes: su matiz sigue siendo el suyo
    solo = balance.predict(f, sony, {"cameras": wb["cameras"]})
    assert balance.predict(f, sony, wb)["Tint"] == solo["Tint"]


@prueba("(14-dic-2026, prueba A/B de «Editar con RawFlow»: Bridge se colgó con «se ha producido un error y debe "
        "cerrarse») Su ventana de error se reconoce: Bridge se cierra a la fuerza y el paso lo abre otra vez al momento "
        "(antes se reintentaba el menú en vano y el reintento del paso lo cerraba «por las buenas», que no lo cierra); "
        "con sus ventanas normales no se toca nada")
def pa17():
    from rawflow import imagen_win as iw
    from rawflow.imagen_ui import UIError
    orig = (iw.ws.windows, iw.force_close, iw.diag)
    wins, cerrados = [], []
    try:
        iw.ws.windows = lambda title_part="", exe="": [w for w in wins if not exe or w["exe"] == exe]
        iw.force_close = lambda exe, wait=15: cerrados.append(exe) or True
        iw.diag = lambda s, label, boxes=None: None
        wins[:] = [{"title": "DNGs - Adobe Bridge", "exe": iw.BRIDGE_EXE},
                   {"title": "Progreso de la exportación", "exe": iw.BRIDGE_EXE}]
        assert not iw.bridge_crashed()
        iw._bridge_alive(None)                                    # sin error: sigue, nada cerrado
        assert cerrados == []
        for t in ("Informe de errores de “Bridge”", "Adobe Bridge Error Report", "Bridge Crash Report"):
            wins[:] = [{"title": t, "exe": iw.BRIDGE_EXE}, {"title": "DNGs - Adobe Bridge", "exe": iw.BRIDGE_EXE}]
            assert iw.bridge_crashed(), t
            cerrados.clear()
            try:
                iw._bridge_alive(None)
                raise AssertionError("no paró")
            except UIError as e:
                assert "se colgó" in str(e) and cerrados == [iw.BRIDGE_EXE], (e, cerrados)
        wins[:] = [{"title": "Informe de errores", "exe": "OtroPrograma.exe"}]   # el de OTRO programa: no es Bridge
        assert not iw.bridge_crashed()
    finally:
        iw.ws.windows, iw.force_close, iw.diag = orig
    # y el reintento del paso de Imagen cierra Bridge a la fuerza si la X no basta
    src = Path(sys.modules["rawflow.pipeline"].__file__).read_text(encoding="utf-8") if "rawflow.pipeline" in sys.modules \
        else (Path(__file__).resolve().parents[1] / "rawflow" / "pipeline.py").read_text(encoding="utf-8")
    assert "imagen_win.force_close(imagen_win.BRIDGE_EXE)" in src


@prueba("(14-dic-2026, «sigue puliendo») «Editar con RawFlow» mide las vistas previas con numpy y en 4 hilos (≈79 → ≈10 ms "
        "por foto): las medidas son las mismas que en Python puro (ruido, piel, quemadas, negras, tamaños impares) y dan "
        "los mismos ajustes; sin numpy (Mac) se usa la versión de siempre; el orden y el «parar» se respetan")
def pa18():
    import builtins
    import random
    from rawflow import nivelar
    rnd = random.Random(5)
    casos = []
    for w, h in ((256, 171), (171, 256), (97, 33), (16, 16)):
        casos.append((w, h, bytes(rnd.randrange(256) if i % 4 != 3 else 255 for i in range(w * h * 4))))
    piel = bytes([120, 150, 205, 255]) * (200 * 120)                          # BGRA de un tono de piel
    casos.append((200, 120, piel))
    casos.append((64, 64, bytes([255, 255, 255, 255]) * 4096))                # quemada entera
    casos.append((64, 64, bytes([0, 0, 0, 255]) * 4096))                      # negra entera
    m = nivelar._model()
    for w, h, raw in casos:
        a, b = nivelar._measure(w, h, raw), nivelar._measure_np(w, h, raw)
        assert len(a) == len(b) == 45, (w, h)
        assert all(abs(x - y) <= 1e-9 * max(1.0, abs(x)) for x, y in zip(a, b)), (w, h, [(x, y) for x, y in zip(a, b) if x != y][:3])
        assert nivelar.predict(a, m) == nivelar.predict(b, m), (w, h)
    # sin numpy (como en el Mac): features usa la versión en Python puro
    d = td.fresh("pa18")
    import cv2
    import numpy as np
    img = np.full((300, 450, 3), (110, 140, 190), np.uint8)
    cv2.rectangle(img, (150, 80), (300, 220), (60, 60, 60), -1)
    cv2.imwrite(str(d / "a.jpg"), img)
    con = nivelar.features(d / "a.jpg")
    real_import = builtins.__import__

    def sin_numpy(name, *a, **k):
        if name == "numpy" or name.startswith("numpy."):
            raise ImportError("sin numpy")
        return real_import(name, *a, **k)
    builtins.__import__ = sin_numpy
    try:
        sin = nivelar.features(d / "a.jpg")
    finally:
        builtins.__import__ = real_import
    assert con is not None and sin is not None and all(abs(x - y) <= 1e-9 * max(1.0, abs(x)) for x, y in zip(con, sin))
    # en hilos: el orden de las fotos se respeta y «parar» deja solo las hechas
    for k in range(6):
        cv2.imwrite(str(d / f"f{k}.jpg"), np.full((120, 180, 3), 30 + 35 * k, np.uint8))
    fotos = [d / f"f{k}.jpg" for k in range(6)]
    orden, prog = [], []
    orig = nivelar._write_retry
    nivelar._write_retry = lambda q, xmp, tries=5, wait=1.0: orden.append((q.name, xmp))
    try:
        n = nivelar.edit_files(fotos, lambda s: None, prog.append)
        assert n == 6 and [q for q, _ in orden] == [f"f{k}.jpg" for k in range(6)] and prog[-1] == 1.0, (n, orden)
        solas = [nivelar.build_xmp(dict(nivelar.predict(nivelar.features(q), m), Exposure2012=nivelar.predict(
            nivelar.features(q), m)["Exposure2012"]), m) for q in fotos]       # (un JPG no trae color de cámara)
        assert [x for _, x in orden] == solas, "cada foto lleva lo que le toca calculada sola"
        orden.clear()
        n = nivelar.edit_files(fotos, lambda s: None, should_stop=lambda: len(orden) >= 2)
        assert n == 2 and len(orden) == 2, (n, orden)
    finally:
        nivelar._write_retry = orig


@prueba("(15-dic-2026, mejora 562) «Fotos malas» con el teclado: Espacio elige o quita la foto actual, R recupera las "
        "elegidas, Intro la abre grande (y ya no pulsa «Seguir con el evento» por sorpresa); con Ctrl no se toca nada")
def pa19():
    import cv2
    import numpy as np
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    app = _qt_app()
    from rawflow import descartar, malas_dialog as md, seleccion as sel
    base = td.fresh("pa19")
    for k in range(3):
        cv2.imwrite(str(base / f"G{k}.jpg"), np.full((200, 300, 3), 50 * k, np.uint8))
    datos = base / "_datos"
    datos.mkdir()
    orig = sel._data_dir
    sel._data_dir = lambda: datos
    try:
        sel.apply(base, {f"G{k}.jpg": "toma negra (tapa puesta, sin flash o disparo sin querer)" for k in range(3)},
                  descartar.DIR_NAME)
        d = md.MalasDialog(None, folder=base)
        d.show()
        app.processEvents()
        grandes, hechos = [], []
        d._big = lambda it: grandes.append(it.data(md.R_NAME))
        d.done = lambda r: hechos.append(r)

        def tecla(k, mods=Qt.KeyboardModifier.NoModifier):
            QApplication = type(app)
            QApplication.sendEvent(d.grid, QKeyEvent(QEvent.Type.KeyPress, k, mods))
            app.processEvents()
        it = d.grid.item(0)
        d.grid.setCurrentItem(it)
        d.grid.clearSelection()
        tecla(Qt.Key.Key_Space)
        assert it.isSelected() and d.back.text() == "Recuperar 1", d.back.text()
        tecla(Qt.Key.Key_Space)
        assert not it.isSelected()
        tecla(Qt.Key.Key_Return)
        assert grandes == [it.data(md.R_NAME)] and hechos == [], (grandes, hechos)
        tecla(Qt.Key.Key_R)                                    # nada elegido: no pasa nada
        assert d.grid.count() == 3
        tecla(Qt.Key.Key_R, Qt.KeyboardModifier.ControlModifier)
        assert d.grid.count() == 3
        name = it.data(md.R_NAME)
        tecla(Qt.Key.Key_Space)
        tecla(Qt.Key.Key_R)
        assert d.grid.count() == 2 and name not in d.items and (base / name).exists(), d.items
        assert "Espacio elige" in d.hint.text()
        QDialog_done = type(d).__mro__[1].done
        QDialog_done(d, 0)
    finally:
        sel._data_dir = orig


@prueba("(15-dic-2026, mejora 478) Las novedades que se enseñan al actualizar están al día: la versión actual trae las "
        "suyas (se dejaron de llenar en la 4.86 y la pregunta «¿Actualizar?» salía sin novedades) y cada una es corta")
def pa20():
    import rawflow
    from rawflow import ux
    v = rawflow.__version__
    assert ux.news_for(v), f"faltan las novedades de la {v} en ux.NOVEDADES"
    for ver, items in ux.NOVEDADES.items():
        assert items and all(isinstance(t, str) and 10 <= len(t) <= 130 for t in items), (ver, items)
    assert ux.news_for("0.0") == []


@prueba("(15-dic-2026, mejora 13) «Editar con RawFlow» dice en el registro qué cámaras del evento no tiene aprendidas "
        "(van con el modelo general); con todas aprendidas no dice nada")
def pa21():
    from rawflow import nivelar
    assert nivelar.camera_note({"sony ilce-7m3": 300, "sony ilme-fx30": 20}) == ""
    t = nivelar.camera_note({"canon canon eos r6": 120, "sony ilce-7m3": 5})
    assert "Canon Canon Eos R6 (120 fotos)" in t and "aún no aprendida:" in t and "Ilce" not in t, t
    t2 = nivelar.camera_note({"canon canon eos r6": 1, "fujifilm x-t5": 3})
    assert t2.index("Fujifilm") < t2.index("Canon") and "aprendidas" in t2 and "(1 foto)" in t2, t2
    assert nivelar.camera_note({}) == "" and nivelar.camera_note({"": 4}) == ""


@prueba("(15-dic-2026, mejora 86) Modo «sombra»: con Imagen editando, RawFlow calcula lo que habría puesto en cada DNG "
        "(sin tocarlo) y lo guarda junto a lo de Imagen en «sombra/<evento>.jsonl»; salta las que no traen Imagen o "
        "las niveló RawFlow, una foto que falla no para nada, y el paso de Imagen lo llama tras el candado")
def pa22():
    import json
    import struct
    from rawflow import nivelar, balance
    d = td.fresh("pa22")

    def dng(name, xmp: bytes):
        ifd = struct.pack("<H", 1) + struct.pack("<HHII", 700, 1, len(xmp), 8 + 2 + 12 + 4) + struct.pack("<I", 0)
        (d / name).write_bytes(b"II*\x00" + struct.pack("<I", 8) + ifd + xmp + b"\x00" * 100)
        return d / name
    img = b'<x:xmpmeta><rdf:Description crs:Exposure2012="+0.40" crs:Highlights2012="-12" crs:Whites2012="8" ' \
          b'crs:Temperature="5400" crs:Tint="+6"/></x:xmpmeta>'
    a = dng("A.dng", img)
    b = dng("B.dng", img.replace(b"+0.40", b"-0.20"))
    rf = dng("RF.dng", img.replace(b"<rdf:Description", b'<rdf:Description ' + nivelar.MARK.encode() + b'="1"'))
    sin = dng("SIN.dng", b'<x:xmpmeta><rdf:Description crs:Version="17.0"/></x:xmpmeta>')
    raro = dng("RARO.dng", img)
    assert nivelar.imagen_values(a) == {"Exposure2012": 0.4, "Highlights2012": -12.0, "Whites2012": 8.0,
                                        "Temperature": 5400.0, "Tint": 6.0}, nivelar.imagen_values(a)
    assert nivelar.imagen_values(rf) is None and nivelar.imagen_values(sin) is None
    of, ot, op = nivelar.features, balance.dng_tags, balance.predict
    f0 = list(nivelar._model()["mean"])

    def feats(q):
        if Path(q).name == "RARO.dng":
            raise ValueError("vista previa rara")
        return f0
    nivelar.features = feats
    balance.dng_tags = lambda q: {"make": "Sony", "model": "ILCE-7M3"}
    balance.predict = lambda f, tags, wb: {"Temperature": 5500.0, "Tint": 4.0}
    try:
        res = nivelar.shadow([a, b, rf, sin, raro], "Boda de prueba", d / "sombra")
    finally:
        nivelar.features, balance.dng_tags, balance.predict = of, ot, op
    rows = [json.loads(x) for x in (d / "sombra" / "Boda de prueba.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["foto"] for r in rows] == ["A.dng", "B.dng"] and res["n"] == 2, (rows, res)
    p = nivelar.predict(f0)["Exposure2012"]
    assert abs(res["exp"] - (abs(p - 0.4) + abs(p + 0.2)) / 2) < 0.002 and res["temp"] == 100, res
    assert rows[0]["cam"] == "sony ilce-7m3" and rows[0]["y"]["Exposure2012"] == 0.4 and len(rows[0]["f"]) == 45
    assert a.read_bytes().count(b"+0.40") == 1 and nivelar.MARK.encode() not in a.read_bytes()   # no se tocó
    t = nivelar.shadow_text(res)
    assert t.startswith("Modo sombra: en 2 fotos") and " pasos de Imagen (color: 100 K)" in t and "," in t, t
    assert nivelar.shadow([sin, rf], "Vacío", d / "sombra") is None and not (d / "sombra" / "Vacío.jsonl").exists()
    src = (Path(__file__).resolve().parent.parent / "rawflow" / "pipeline.py").read_text(encoding="utf-8")
    i = src.index("self._finish_imagen(dngs)                             # archivar y cerrar")
    assert "self._shadow(dngs)" in src[i:i + 700], "el paso de Imagen no llama al modo sombra"


@prueba("(15-dic-2026, mejoras 611-612) Un programa del paso que se cae con su ventana de error («dejó de funcionar» "
        "de Windows o su «informe de errores») se reconoce por su número de proceso; los demás programas y las "
        "ventanas normales no se tocan; en las pruebas el vigía no arranca; y Luminar colgado se cierra a la fuerza")
def pa23():
    from rawflow import pipeline as pl
    procs = [(10, "Luminar Neo.exe"), (11, "Luminar Neo.exe"), (20, "PureRAW5.exe"), (30, "chrome.exe"),
             (40, "Adobe Bridge.exe")]
    wer = [r"C:\Windows\system32\WerFault.exe -u -p 11 -s 2284", r"WerFault.exe -u -p 30 -s 99", ""]
    wins = [(10, "Luminar Neo"), (40, "Informe de errores de \u201cBridge\u201d"), (30, "Chrome dejó de funcionar")]
    lum = pl.crashed_programs(procs, wer, wins, pl.CRASH_WATCH[pl.STEP_LUM])
    assert lum == [(11, "Luminar Neo.exe", "aviso de Windows: dejó de funcionar")], lum
    img = pl.crashed_programs(procs, wer, wins, pl.CRASH_WATCH[pl.STEP_IMG])
    assert [(p, n) for p, n, _ in img] == [(40, "Adobe Bridge.exe")] and "Informe de errores" in img[0][2], img
    assert pl.crashed_programs(procs, wer, wins, pl.CRASH_WATCH[pl.STEP_DXO]) == []      # chrome no es de DxO
    assert pl.crashed_programs(procs, [r"WerFault.exe -u -p 10 -s 1"], [(10, "Luminar Neo dejó de funcionar")],
                               ("luminar neo",)) == [(10, "Luminar Neo.exe", "aviso de Windows: dejó de funcionar")]
    assert all(k in pl.CRASH_WATCH for k in (pl.STEP_DXO, pl.STEP_IMG, pl.STEP_RET, pl.STEP_LUM, pl.STEP_MINI))
    p = pl.Pipeline.__new__(pl.Pipeline)
    p._stop = False
    p._watch_step = pl.STEP_LUM
    p._crash_watch_start()                                            # RAWFLOW_SIN_APPS=1: no arranca
    assert getattr(p, "_crash_thread", None) is None
    src = (Path(__file__).resolve().parent.parent / "rawflow" / "pipeline.py").read_text(encoding="utf-8")
    i = src.index("# Luminar: cerrarlo para reintentar limpio")
    assert "imagen_win.force_close(luminar_win.EXE)" in src[i:i + 500]


@prueba("(15-dic-2026, mejora 561) «Fotos malas»: con el ratón quieto sobre una repetida aparece al lado la foto que se "
        "quedó (sin abrir nada); en una que no es repetida no sale nada; al salir de la lista o hacer clic se va")
def pa24():
    import cv2
    import numpy as np
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    app = _qt_app()
    from rawflow import descartar, malas_dialog as md, seleccion as sel
    base = td.fresh("pa24")
    for k in range(3):
        cv2.imwrite(str(base / f"H{k}.jpg"), np.full((200, 300, 3), 60 * k, np.uint8))
    datos = base / "_datos"
    datos.mkdir()
    orig = sel._data_dir
    sel._data_dir = lambda: datos
    try:
        sel.apply(base, {"H1.jpg": "repetida: se queda H0 (la mejor de las dos: casi idénticas)",
                         "H2.jpg": "toma negra (tapa puesta, sin flash o disparo sin querer)"}, descartar.DIR_NAME)
        d = md.MalasDialog(None, folder=base)
        d.resize(1100, 700)
        d.show()
        app.processEvents()
        vp = d.grid.viewport()

        def mover(name):
            c = QPointF(d.grid.visualItemRect(d.items[name]).center())
            app.sendEvent(vp, QMouseEvent(QEvent.Type.MouseMove, c, vp.mapToGlobal(c), Qt.MouseButton.NoButton,
                                          Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
            _girar(app, md.PEEK_MS / 1000 + 0.25)
        mover("H1.jpg")
        assert d.peek.isVisible() and d.peek.title.text() == "Se quedó · H0", d.peek.title.text()
        assert d.peek.pic.pixmap() is not None and not d.peek.pic.pixmap().isNull()
        r = d.grid.visualItemRect(d.items["H1.jpg"])
        g = vp.mapToGlobal(r.topLeft())
        assert d.peek.x() >= g.x() + r.width() or d.peek.x() + d.peek.width() <= g.x(), "tapa su tarjeta"
        mover("H2.jpg")
        assert not d.peek.isVisible()
        mover("H1.jpg")
        assert d.peek.isVisible()
        app.sendEvent(vp, QEvent(QEvent.Type.Leave))
        assert not d.peek.isVisible()
        type(d).__mro__[1].done(d, 0)
    finally:
        sel._data_dir = orig


@prueba("(15-dic-2026, la 5.11 colgada 6 h en GitHub) `processEvents()` de las pruebas vuelve aunque siempre haya "
        "otro fotograma pendiente (temporizadores a 0 ms que tardan más que su intervalo), y cada prueba tiene su tope")
def pa25():
    from PySide6.QtCore import QTimer
    app = _qt_app()
    n = [0]

    def lento():
        n[0] += 1
        time.sleep(0.002)
    ts = [QTimer(interval=0, timeout=lento) for _ in range(30)]
    for t in ts:
        t.start()
    try:
        t0 = time.monotonic()
        _girar(app, 0.3)
        assert time.monotonic() - t0 < 2.0, time.monotonic() - t0
        assert n[0] > 30, n[0]
    finally:
        for t in ts:
            t.stop()
    assert 60 <= PRUEBA_MAX_S <= 1800


@prueba("(15-dic-2026, «de cada ráfaga debe quedar una sola, la mejor… de 1000 fotos debes descartar 400, no 5 o 10») "
        "Repetidas: de 4 casi iguales queda UNA (sin respaldo); en ráfaga (≤ 2 s) se juntan hasta 0,30 en Windows, "
        "a 3 s o en el Mac no; «mejor cara» por poco no salva una repetida, los ojos abiertos de alguien sí; la que se "
        "queda nunca es una claramente movida")
def pa26():
    from rawflow import seleccion as S

    def toma(n, t, dists=(), caras=None, **k):
        r = _foto(n, t, dists[0] if dists else None, caras=caras if caras is not None else [_cara()], motor="win", **k)
        if dists:
            r["dists"] = list(dists)
        return r
    # 1) 4 tomas casi iguales en 1 s: se queda una (antes, 2: «una de respaldo»)
    g = [toma("R0.NEF", 0.0), toma("R1.NEF", 0.3, [0.12]), toma("R2.NEF", 0.6, [0.13, 0.14]),
         toma("R3.NEF", 0.9, [0.12, 0.15, 0.14])]
    d = S.decide(g)
    assert len(d) == 3 and all(v.startswith("repetida: se queda ") and "de las 4" in v for v in d.values()), d
    assert "respaldo" not in " ".join(d.values()), d
    # 2) ráfaga a 0,27: en Windows, a ≤ 2 s y con la hora en centésimas, la misma toma; a 3 s no; a 0,31 no; sin
    #    centésimas (Sony: el segundo redondeado) no; si entra alguien más en la foto no; con medidas del Mac, no
    assert S.repeat_groups([toma("B0.NEF", 10.13), toma("B1.NEF", 10.63, [0.27])], S.DUP_DIST_WIN) == [[0, 1]]
    assert S.repeat_groups([toma("B0.NEF", 10.13), toma("B1.NEF", 13.13, [0.27])], S.DUP_DIST_WIN) == []
    assert S.repeat_groups([toma("B0.NEF", 10.13), toma("B1.NEF", 10.63, [0.31])], S.DUP_DIST_WIN) == []
    assert S.repeat_groups([toma("B0.NEF", 10.0), toma("B1.NEF", 11.0, [0.27])], S.DUP_DIST_WIN) == []
    otro = [_cara(), _cara(x=0.7)]
    assert S.repeat_groups([toma("B0.NEF", 10.13), toma("B1.NEF", 10.63, [0.27], caras=otro)], S.DUP_DIST_WIN) == []
    mac = [_foto("M0.NEF", 10.13, caras=[_cara()]), _foto("M1.NEF", 10.63, 0.27, caras=[_cara()])]
    assert S.repeat_groups(mac, S.dup_limit(mac)) == []
    # 3) «mejor cara» de una cara pequeña del fondo ya no deja dos; de una persona principal, o alguien con los ojos
    #    abiertos (a medio cerrar en la mejor), sí
    def con(q, ojos=(0.3, 0.3), x=0.4, w=0.1, h=0.15):
        c = _cara(x=x, ojos=ojos, w=w, h=h)
        c.update(calidad=q, px=300 if w >= 0.1 else 120)
        return c
    a = [toma("Q0.NEF", 0.0, caras=[con(0.90), con(0.30, x=0.7, w=0.05, h=0.07)]),
         toma("Q1.NEF", 0.5, [0.12], caras=[con(0.70), con(0.60, x=0.7, w=0.05, h=0.07)])]   # la del fondo, +0,30
    assert list(S.decide(a)) == ["Q1.NEF"], S.decide(a)
    p = [toma("P0.NEF", 0.0, caras=[con(0.80), con(0.50, x=0.6)]),
         toma("P1.NEF", 0.5, [0.12], caras=[con(0.60), con(0.80, x=0.6)])]          # cada novio, mejor en una
    assert S.decide(p) == {}, S.decide(p)
    b = [toma("E0.NEF", 0.0, caras=[con(0.80), con(0.80, ojos=(0.13, 0.13), x=0.6)]),     # a medio cerrar
         toma("E1.NEF", 0.5, [0.12], caras=[con(0.40, ojos=(0.13, 0.13)), con(0.80, x=0.6)])]
    assert S.decide(b) == {}, "cada una tiene a alguien con los ojos abiertos que en la otra no: las dos"
    # 4) la mejor nunca es la claramente movida, aunque sonría más (antes se quedaba: la nota de la cara pesaba más)
    m = [toma("S0.NEF", 0.0, caras=[dict(con(0.80), nit=100.0, sonrisa=1.0, mirada=0.0)]),
         toma("S1.NEF", 0.4, [0.10], caras=[dict(con(0.70), sonrisa=0.0, mirada=0.0)])]
    assert list(S.decide(m)) == ["S0.NEF"], S.decide(m)


@prueba("(15-dic-2026, «agrega más IAs locales… repetidas que de verdad lo sean») Repetidas con DINOv2 (la foto "
        "entera): si las dos tomas tienen su huella decide ella, no CLIP: otra pose que CLIP ve a 0,04 ya no se junta "
        "y la misma toma a 0,02 sí; sin huella de DINOv2, como antes. La IA local lo instala (88 MB) y clip_win le "
        "manda la foto entera a 224 × 336")
def pa27():
    import tempfile
    import numpy as np
    from rawflow import clip_win, ia_mac, seleccion as sel
    rng = np.random.default_rng(27)
    cb, db = rng.normal(size=768), rng.normal(size=384)

    def fila(n, t, c, d=None, ori="h"):
        r = {"foto": f"D{n}.jpg", "t": t, "ev": 0.0, "motor": "win", "ori": ori, "clip_emb": _huella(c),
             "dists": [0.5, 0.5, 0.5, 0.5]}
        if d is not None:
            r["dino_emb"] = _huella(d)
        return r
    # 1) CLIP las junta (0,04 a 3 s) pero DINOv2 ve otra pose (0,08): no son la misma; sin DINOv2, CLIP las junta
    otra = [fila(1, 0, cb, db), fila(2, 3, _cerca(cb, 0.04, 1), _cerca(db, 0.08, 1))]
    assert sel.repeat_groups(otra, sel.DUP_DIST_WIN) == [], sel.repeat_groups(otra, sel.DUP_DIST_WIN)
    sin = [{k: v for k, v in r.items() if k != "dino_emb" and not k.startswith("_")} for r in otra]
    assert sel.repeat_groups(sin, sel.DUP_DIST_WIN) == [[0, 1]]
    # 2) la misma toma (DINOv2 0,02) aunque CLIP la vea lejos (0,12): se junta, y se queda una
    misma = [fila(1, 0, cb, db), fila(2, 1.5, _cerca(cb, 0.12, 1), _cerca(db, 0.02, 1))]
    assert sel.repeat_groups(misma, sel.DUP_DIST_WIN) == [[0, 1]]
    assert len(sel.decide([dict(r) for r in misma])) == 1
    # 3) en vertical, a 40 s o con una sola huella: no / como antes
    assert sel.repeat_groups([fila(1, 0, cb, db), fila(2, 1, cb, _cerca(db, 0.01, 1), ori="v")], 0.2) == []
    assert sel.repeat_groups([fila(1, 0, cb, db), fila(2, 40, cb, _cerca(db, 0.01, 1))], 0.2) == []
    una = [fila(1, 0, cb, db), fila(2, 3, _cerca(cb, 0.04, 1))]                      # a la 2 le falta DINOv2: CLIP
    assert sel.repeat_groups(una, sel.DUP_DIST_WIN) == [[0, 1]]
    assert sel.DINO_DUP < sel.DINO_DUP_ALL <= 0.06
    # 4) la foto entera para DINOv2 y lo que viaja a clip_run.py (bit 4 = la sigue; bit 8 = vertical)
    h = clip_win.crop_dino(np.zeros((400, 600, 3), np.uint8))
    v = clip_win.crop_dino(np.zeros((600, 400, 3), np.uint8))
    assert h.shape == (224, 336, 3) and v.shape == (336, 224, 3)
    c = clip_win.Clip.__new__(clip_win.Clip)
    c.ok, c.q = True, __import__("queue").Queue()
    foto = np.zeros((224, 224, 3), np.uint8)
    c.add(5, (foto, None, None, v))
    b = c.q.get_nowait()
    assert b[4 + 224 * 224 * 3] == 4 | 8 and len(b) == 4 + 224 * 224 * 3 + 1 + 224 * 336 * 3
    c.add(6, (foto, None, None))                                                     # sin DINOv2: como antes
    assert len(c.q.get_nowait()) == 4 + 224 * 224 * 3 + 1
    # lo analizado antes de DINOv2 (sin su huella) se mide otra vez si ahora está; sin DINOv2, vale
    from rawflow import seleccion_win as W
    viejo_c = {"o": {"foto": "a.jpg"}, "clip": {"borrosa": 0.1}, "gemma": None}
    hay_dino = clip_win._DINO
    try:
        clip_win._DINO = True
        assert not W._cache_ok(viejo_c, True, None) and W._cache_ok(dict(viejo_c, clip={"dino": "QUJD"}), True, None)
        assert W._cache_ok(viejo_c, None, None)                                    # sin CLIP en marcha: vale
        clip_win._DINO = False
        assert W._cache_ok(viejo_c, True, None)
    finally:
        clip_win._DINO = hay_dino
    # 4b) el motor de Windows, al medir una foto, prepara la foto entera para DINOv2 (en vertical, 336 de alto)
    if sys.platform == "win32":
        import cv2
        from rawflow import seleccion_win as W
        jpg = Path(tempfile.mkdtemp()) / "vertical.jpg"
        img = np.full((900, 600, 3), 90, np.uint8)
        cv2.rectangle(img, (150, 200), (450, 700), (200, 120, 60), -1)
        cv2.imwrite(str(jpg), img)
        hay = clip_win._DINO
        try:
            e = W.Engine()
            e.clip = True
            clip_win._DINO = True
            o = e.measure_file(str(jpg))[0]
            assert len(o["_clip"]) == 4 and o["_clip"][3].shape == (336, 224, 3), o.get("_clip")
            clip_win._DINO = False
            assert e.measure_file(str(jpg))[0]["_clip"][3] is None
        finally:
            clip_win._DINO = hay
    # 5) la IA local lo descarga (y solo pide config + pesos: DINOv2 no trae tokenizer)
    assert ("facebook/dinov2-small", 0.09, ["*.json", "model.safetensors"]) in ia_mac.MODELOS
    d = Path(tempfile.mkdtemp())
    viejo = os.environ.get("LOCALAPPDATA")
    os.environ["LOCALAPPDATA"] = str(d)
    try:
        assert clip_win._dino() is None and any("DINOv2" in f for f in clip_win.faltan())
        s = Path(clip_win.hub_propio()) / clip_win.REPO_DINO / "snapshots" / "abc"
        s.mkdir(parents=True)
        for f in clip_win.ARCHIVOS_DINO:
            (s / f).write_text("x")
        assert clip_win._dino() == str(s) and not any("DINOv2" in f for f in clip_win.faltan())
        if sys.platform == "win32":
            assert ia_mac.status()["dino"] and ia_mac.size_gb(False) > 0      # (sin el motor: falta el Python)
    finally:
        if viejo is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = viejo


@prueba("(15-dic-2026, «no pierdas ningún momento importante») Una cabeza de primer plano cortada por el borde, sin malla y desenfocada, ya no aparta como «movida» una foto nítida (el cambio de anillos de «14 NOV REU»); en medio de la foto, con malla o sin nada nítido, sí cuenta")
def pa28():
    """(15-dic-2026, el usuario: «no pierdas ningún momento importante») Una cabeza de primer plano cortada por el
    borde, sin malla y desenfocada, no aparta como «movida» una foto nítida (el cambio de anillos de «14 NOV REU»)."""
    from rawflow import seleccion as sel

    def foto(x, w=0.2, malla=0.0, nitz=1.9):
        cara = {"x": x, "y": 0.3, "w": w, "h": 0.3, "px": 1100, "nitn": 0.02, "conf": 0.79, "malla": malla}
        return {"foto": "A.jpg", "nitz": nitz, "caras": [cara]}

    r = foto(0.8)                                          # toca el borde derecho (0,8 + 0,2)
    assert sel._edge_ghost(r, r["caras"][0]) and sel._main_faces(r) == [] and sel._defect(r) == "", sel._defect(r)
    for r in (foto(0.4), foto(0.75), foto(0.8, malla=0.9), foto(0.8, nitz=0.5)):   # en medio, con malla o sin nada nítido
        assert not sel._edge_ghost(r, r["caras"][0]), r
        assert sel._defect(r).startswith("movida o desenfocada"), (r, sel._defect(r))
    r = foto(0.01, w=0.1)                                  # borde izquierdo
    assert sel._edge_ghost(r, r["caras"][0])
    r = foto(0.4)                                          # pie de la foto
    r["caras"][0]["y"] = 0.7
    assert sel._edge_ghost(r, r["caras"][0])
    r = foto(0.8)                                          # sin «nitz» (Mac): no se toca
    del r["nitz"]
    assert not sel._edge_ghost(r, r["caras"][0])
    # la persona de verdad, más pequeña y nítida, pasa a ser la cara principal
    r = foto(0.8)
    r["caras"].append({"x": 0.4, "y": 0.4, "w": 0.06, "h": 0.09, "px": 330, "nitn": 0.6, "conf": 0.92, "malla": 1.0})
    assert [f["px"] for f in sel._main_faces(r)] == [330] and sel._defect(r) == ""


@prueba("(15-dic-2026, el usuario: «que pueda escoger varias con clicks») «Fotos malas»: cada clic elige o quita esa "
        "foto sin soltar las demás, Mayús+clic elige el tramo, «Todas»/«Ninguna», Esc suelta lo elegido sin cerrar, "
        "«Repetidas (n)» suma ese grupo a lo elegido (y lo quita si ya estaba) y un clic en el hueco no suelta nada")
def pa29():
    import cv2
    import numpy as np
    from PySide6.QtCore import QEvent, QPoint, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtTest import QTest
    app = _qt_app()
    from rawflow import descartar, malas_dialog as md, seleccion as sel
    base = td.fresh("pa29")
    for k in range(6):
        cv2.imwrite(str(base / f"K{k}.jpg"), np.full((200, 300, 3), 30 * k, np.uint8))
    datos = base / "_datos"
    datos.mkdir()
    orig = sel._data_dir
    sel._data_dir = lambda: datos
    try:
        why = {f"K{k}.jpg": "toma negra (tapa puesta, sin flash o disparo sin querer)" for k in (1, 2, 3)}
        why.update({f"K{k}.jpg": "repetida: se queda K0 (la mejor de las dos: casi idénticas)" for k in (4, 5)})
        sel.apply(base, why, descartar.DIR_NAME)
        d = md.MalasDialog(None, folder=base)
        d.resize(1100, 700)
        d.show()
        app.processEvents()
        vp = d.grid.viewport()
        filas = [d.grid.item(i).data(md.R_NAME) for i in range(d.grid.count())]

        def clic(name, mods=Qt.KeyboardModifier.NoModifier):
            QTest.mouseClick(vp, Qt.MouseButton.LeftButton, mods, d.grid.visualItemRect(d.items[name]).center())
            app.processEvents()

        def elegidas():
            return sorted(it.data(md.R_NAME) for it in d.grid.selectedItems())
        clic(filas[0])
        clic(filas[2])
        assert elegidas() == sorted([filas[0], filas[2]]) and d.back.text() == "Recuperar 2", (elegidas(), d.back.text())
        clic(filas[0])                                            # otra vez: se quita solo esa
        assert elegidas() == [filas[2]], elegidas()
        clic(filas[1])                                            # la última tocada: el inicio del tramo
        clic(filas[3], Qt.KeyboardModifier.ShiftModifier)          # Mayús+clic: de la 1 a la 3
        assert elegidas() == sorted(filas[1:4]), elegidas()
        hueco = QPoint(vp.width() - 3, vp.height() - 3)
        assert d.grid.itemAt(hueco) is None
        QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, hueco)
        assert len(elegidas()) == 3, "un clic en el hueco soltó lo elegido"
        d.done = lambda r: hechos.append(r)
        hechos = []
        app.sendEvent(d.grid, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
        assert elegidas() == [] and hechos == [] and not d.none_btn.isEnabled(), (elegidas(), hechos)
        d.all_btn.click()
        assert len(elegidas()) == 5 and not d.all_btn.isEnabled() and d.back.text() == "Recuperar 5"
        d.none_btn.click()
        assert elegidas() == []
        clic(filas[0])
        neg = [n for n in filas if why[n].startswith("toma negra")]
        rep = [n for n in filas if why[n].startswith("repetida")]
        d._pick_kind("repetida")                                   # suma las repetidas a la ya elegida
        assert elegidas() == sorted(set([filas[0]] + rep)), elegidas()
        d._pick_kind("repetida")                                   # ya estaban todas: las quita
        assert elegidas() == [filas[0]], elegidas()
        assert "Clic: elige o quita" in d.hint.text() and "Esc" in d.hint.text() and d.hint.isVisible()
        QTest.mouseMove(vp, d.grid.visualItemRect(d.items[neg[-1]]).center())
        d.grab()                                                   # se pinta (marca vacía al pasar el ratón)
        type(d).__mro__[1].done(d, 0)
    finally:
        sel._data_dir = orig


@prueba("(15-dic-2026, «XV años - 5 dic 2026» parado con «Bridge no muestra los DNG» y los 699 DNG en pantalla) Las "
        "miniaturas de Bridge se reconocen por el nombre de la toma: con tomas «_MG_» de Canon el OCR leía «MG 0755-0x» "
        "(la «D» de «DxO» como 0) y no casaba ninguna; los botones y textos de Bridge siguen sin contar",
        solo_win="Bridge de Windows")
def pa30():
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    stems = [f"_MG_{n:04d}-DxO_DeepPRIME XD3" for n in range(750, 830)] + ["IMG_5635-DxO_DeepPRIME XD3"]
    s = SimpleNamespace(inside=lambda b, r: True)
    leido = ["MG 0755-0x", "MG 0773-0x", "MG 0811-0x0", "MG 078-9-0x", "MG og10-Dx", "_De_XD3dng", "O DAD", "Azulejos",
             "Solo miniaturas", "DNGs", "Exportar", "Escritorio", "RIME", "XD3_dng", "MG nma-ny", "699 elementos"]
    hit = [b["t"] for b in iw._thumbs(s, [{"t": t} for t in leido], stems)]
    assert hit == ["MG 0755-0x", "MG 0773-0x", "MG 0811-0x0", "MG 078-9-0x"], hit
    assert iw._shot_key("_MG_0755-DxO_DeepPRIME XD3") == "mgo755"
    assert [b["t"] for b in iw._thumbs(s, [{"t": "IMG_5635-DxO_De"}, {"t": "IMG 5699"}], stems)] == ["IMG_5635-DxO_De"]
    assert not iw._thumbs(s, [{"t": "MG 0999-Dx"}], stems)                         # otra toma que no está: no


@prueba("(15-dic-2026, «no pierdas ningún momento importante») Gemma ve borrosa la foto de la pista (las estelas del "
        "flash con obturación lenta) pero la cara está congelada: si SigLIP2 la ve nítida a tamaño real y es una cara de "
        "verdad algo nítida, se queda; la cara movida, la «cara» sin malla (una mano, el pelo) o sin SigLIP2, como antes")
def pa31():
    from rawflow import seleccion as S
    cara = lambda nitn, malla=1.0: {"x": 0.4, "y": 0.3, "w": 0.1, "h": 0.13, "px": 160, "nitn": nitn, "conf": 0.9,  # noqa: E731
                                    "malla": malla, "lum": 90.0, "ojoD": 0.3, "ojoI": 0.3}
    base = {"lum": 80.0, "negro": 1.0, "quemado": 0.0, "desv": 55.0, "nit": 120.0, "nitz": 0.3, "clip_borrosa": 0.02,
            "gemma_borrosa": 1.0}
    filas = {  # números de «XV años - 5 dic 2026»
        "_MG_1384.CR3": ({**base, "clip_cara": 0.14, "caras": [cara(0.27), cara(0.1)]}, False),   # la quinceañera riendo
        "_MG_1320.CR3": ({**base, "clip_cara": 0.10, "caras": [cara(0.56)]}, False),             # el niño
        "_MG_1110.CR3": ({**base, "clip_cara": 0.20, "caras": [cara(0.15)]}, True),              # movida (nitn baja)
        "_MG_1088.CR3": ({**base, "clip_cara": 0.58, "caras": [cara(0.07)]}, True),              # movida
        "_MG_1268.CR3": ({**base, "clip_cara": 0.73, "caras": [cara(0.36)]}, True),              # SigLIP2 la ve movida
        "_MG_1306.CR3": ({**base, "clip_cara": 0.11, "caras": [cara(0.25, malla=0.0)]}, True),   # el pelo, no una cara
        "SIN_SIGLIP.CR3": ({**base, "caras": [cara(0.3)]}, True),                                 # como antes
    }
    for n, (r, mala) in filas.items():
        r["foto"], r["personas"] = n, len(r["caras"])
        why = S._zone_blur(r)
        assert ("Gemma" in why) == mala, (n, why)
    assert S._face_sharp_at_100(filas["_MG_1384.CR3"][0]) and not S._face_sharp_at_100({"caras": []})


@prueba("(15-dic-2026, «pule más la interfaz») La vista grande de «Fotos malas»: ← → pasa a la de al lado sin cerrar "
        "(«2 de 5»), un clic o Z la pone al 100 % y otro la deja entera, R o Intro la recupera y sigue con la siguiente; "
        "al recuperar la última se cierra")
def pa32():
    import cv2
    import numpy as np
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    app = _qt_app()
    from rawflow import descartar, malas_dialog as md, seleccion as sel
    base = td.fresh("pa32")
    for k in range(6):
        cv2.imwrite(str(base / f"K{k}.jpg"), np.full((1200, 1800, 3), 30 * k, np.uint8))
    datos = base / "_datos"
    datos.mkdir()
    orig = sel._data_dir
    sel._data_dir = lambda: datos
    try:
        why = {f"K{k}.jpg": "repetida: se queda K0 (la mejor de las dos: casi idénticas)" for k in range(1, 6)}
        sel.apply(base, why, descartar.DIR_NAME)
        d = md.MalasDialog(None, folder=base)
        d.resize(1100, 700)
        d.show()
        app.processEvents()
        filas = [d.grid.item(i).data(md.R_NAME) for i in range(d.grid.count())]
        b = md._Big(d, filas[0])
        tecla = lambda k: b.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, k, Qt.KeyboardModifier.NoModifier))  # noqa: E731
        assert b.count.text() == "1 de 5" and not b.prev_btn.isEnabled() and b.next_btn.isEnabled(), b.count.text()
        assert b.titles[1] == "Se quedó · K0" and b.imgs[1] is not None and "←" in b.hint.text()
        tecla(Qt.Key.Key_Right)
        assert b.name == filas[1] and b.count.text() == "2 de 5" and d.grid.currentItem().data(md.R_NAME) == filas[1]
        tecla(Qt.Key.Key_Left)
        assert b.name == filas[0]
        b._click(0.9, 0.9)                                             # al 100 %, abajo a la derecha
        pic = b.cols[0][1]
        assert b.zoom and "al 100 %" in b.cols[0][0].text() and pic.pixmap().width() <= pic.width()
        b._click(0.5, 0.5)                                             # otra vez: entera
        assert b.zoom is None and "al 100 %" not in b.cols[0][0].text()
        tecla(Qt.Key.Key_Z)
        assert b.zoom == (0.5, 0.5)                                   # sin caras: el centro
        tecla(Qt.Key.Key_R)                                            # recupera la 1.ª y pasa a la siguiente
        assert (base / filas[0]).exists() and b.name == filas[1] and d.grid.count() == 4 and d.restored == 1
        assert b.zoom is None and b.count.text() == "1 de 4"
        tecla(Qt.Key.Key_End)                                          # (otras teclas: nada)
        for _ in range(3):
            tecla(Qt.Key.Key_Return)
        assert d.grid.count() == 1 and b.name == filas[4], (d.grid.count(), b.name)
        tecla(Qt.Key.Key_Return)                                       # la última: se cierra
        assert d.grid.count() == 0 and b.result() == 1 and all((base / n).exists() for n in filas)
        b.grab()
        type(d).__mro__[1].done(d, 0)
    finally:
        sel._data_dir = orig


def _cr3_falso(path, orient: int, fecha: str = "2026:12:05 21:25:36", subseg: str = "35"):
    """Un CR3 mínimo como los de Canon: «ftyp crx», la caja CMT1 (TIFF con el giro), la CMT2 (TIFF con el EXIF) y una
    vista previa JPEG apaisada (300×200, la mitad izquierda blanca) sin girar, como la guarda la cámara."""
    import struct
    import cv2
    import numpy as np

    def tiff(entries):                     # entries: (tag, tipo, cuenta, bytes del valor)
        n = len(entries)
        datos_off = 8 + 2 + 12 * n + 4
        cuerpo, extra = b"", b""
        for tag, typ, cnt, val in entries:
            if len(val) <= 4:
                cuerpo += struct.pack("<HHI", tag, typ, cnt) + val.ljust(4, b"\0")
            else:
                cuerpo += struct.pack("<HHII", tag, typ, cnt, datos_off + len(extra))
                extra += val
        return b"II*\0" + struct.pack("<I", 8) + struct.pack("<H", n) + cuerpo + b"\0\0\0\0" + extra

    def caja(tipo, datos):
        return struct.pack(">I", 8 + len(datos)) + tipo + datos
    cmt1 = tiff([(0x0112, 3, 1, struct.pack("<H", orient))])
    cmt2 = tiff([(0x9003, 2, 20, fecha.encode() + b"\0"), (0x9291, 2, 3, subseg.encode() + b"\0"),
                 (0x829A, 5, 1, struct.pack("<II", 1, 60)), (0x829D, 5, 1, struct.pack("<II", 28, 10)),
                 (0x8827, 3, 1, struct.pack("<H", 1600))])
    img = np.zeros((200, 300, 3), np.uint8)
    img[:, :150] = 255
    jpg = cv2.imencode(".jpg", img)[1].tobytes()
    datos = caja(b"ftyp", b"crx \0\0\0\1crx isom") + caja(b"moov", caja(b"uuid", b"\0" * 16 + caja(b"CMT1", cmt1)
                                                                       + caja(b"CMT2", cmt2))) + caja(b"mdat", jpg)
    Path(path).write_bytes(datos)


@prueba("(15-dic-2026, «XV años - 5 dic 2026» con dos Canon de CR3) Del CR3 se lee el giro (las verticales se analizaban "
        "tumbadas: el detector no veía las caras de lado; 87 de las 184 apartadas), la hora de la toma con centésimas y "
        "la exposición, como de los demás RAW; «Fotos malas» también las enseña derechas")
def pa33():
    import math
    import time as _t
    from rawflow import core, seleccion_win as W
    base = td.fresh("pa33")
    _cr3_falso(base / "IMG_5782.CR3", 8)
    _cr3_falso(base / "IMG_5783.CR3", 1, subseg="80")
    im, info = W.read_raw(str(base / "IMG_5782.CR3"))
    assert im.shape[:2] == (300, 200), im.shape                       # 8: girada a la izquierda, ya vertical
    assert im[295, 100].mean() > 200 and im[5, 100].mean() < 50, (im[5, 100], im[295, 100])   # la izquierda, abajo
    esperado = _t.mktime(_t.strptime("2026:12:05 21:25:36", "%Y:%m:%d %H:%M:%S"))
    assert abs(info["t"] - (esperado + 0.35)) < 1e-6, info
    assert abs(info["ev"] - (math.log2(2.8 * 2.8 * 60) - math.log2(16))) < 1e-6, info
    assert W.read_raw(str(base / "IMG_5783.CR3"))[0].shape[:2] == (200, 300)
    assert abs(W.shot_time(str(base / "IMG_5783.CR3")) - (esperado + 0.8)) < 1e-6
    p = base / "IMG_5782.CR3"
    st = p.stat()
    assert abs(core.shot_time(core.RawFile(str(p), st.st_size, st.st_mtime, str(base))) - (esperado + 0.35)) < 1e-6
    t = W._tiff(open(p, "rb").read())
    assert t["orient"] == 8 and t["jpegs"] == [] and t["exif"]["iso"] == 1600
    assert W._cr3(b"\0\0\0\x18ftypisom" + b"\0" * 64) is None and W._tiff(b"no es nada" * 4) is None
    try:
        from rawflow import malas_dialog as md
    except ImportError:
        return
    _qt_app()
    q = md.preview_image(p, 400)
    assert q is not None and (q.width(), q.height()) == (200, 300), (q.width(), q.height())


@prueba("(15-dic-2026) Una foto que la cámara marcó vertical sin serlo (en la pista, apuntando hacia abajo: 19 «_MG_» "
        "de «XV años») se analiza sin girar si así salen más caras seguras; las verticales de verdad, giradas; empate: "
        "lo que dijo la cámara")
def pa34():
    from types import SimpleNamespace
    import cv2
    from rawflow import seleccion_win as W
    base = td.fresh("pa34")
    for n, o in (("SEIS.CR3", 6), ("OCHO.CR3", 8), ("UNO.CR3", 1)):
        _cr3_falso(base / n, o)

    def motor(caras_si):                       # caras_si(img) → lista de confianzas que «ve» el detector
        return SimpleNamespace(cv2=cv2, detect=lambda im: [(0, 0, 9, 9, (0, 0), (0, 0), c) for c in caras_si(im)])
    apaisada = motor(lambda im: [0.95, 0.9] if im.shape[1] > im.shape[0] else [0.7])
    vertical = motor(lambda im: [0.95] if im.shape[0] > im.shape[1] else [0.85, 0.6])
    empate = motor(lambda im: [0.9])
    for n, m, sin_girar in (("SEIS.CR3", apaisada, True), ("OCHO.CR3", apaisada, True), ("OCHO.CR3", vertical, False),
                            ("SEIS.CR3", empate, False), ("UNO.CR3", apaisada, False)):
        big, _ = W.read_raw(str(base / n))
        assert W.Engine._lying(m, str(base / n), big) is sin_girar, (n, sin_girar)
    roto = SimpleNamespace(cv2=cv2, detect=lambda im: 1 / 0)
    assert W.Engine._lying(roto, str(base / "SEIS.CR3"), W.read_raw(str(base / "SEIS.CR3"))[0]) is False
    assert W._orient(base / "SEIS.CR3") == 6 and W._orient(base / "nada.CR3") == 1



class _HerramientasImagen:
    """El paso «Herramientas de IA» de Imagen (27.10) con las posiciones de la captura del usuario (15-dic-2026):
    filas de la lista cada 52 px, su círculo de marcar en x≈607, «Vista previa» en x=653, etiquetas arriba con «×»."""
    ROWS = (("Recortar", 211), ("Enderezar", 262), ("Máscara de sujeto", 311), ("Suavizar la piel", 366),
            ("Blanquear los dientes", 419), ("Máscara de fondo", 470), ("Eliminación de objetos", 522),
            ("Reducción de ruido", 574))

    def __init__(self, marcadas, sin_x=()):
        self.on = list(marcadas)                 # en el orden en que se marcaron (así salen las etiquetas)
        self.sin_x = set(sin_x)                  # etiquetas cuya «×» no lee el OCR
        self.clicks, self.log_lines = [], []
        self.log = self.log_lines.append

    def should_stop(self):
        return False

    def _chips(self):
        out = []
        for i, t in enumerate(self.on):
            x, y = 493 + 120 * (i % 4), 89 + 28 * (i // 4)
            out.append({"t": t if t in self.sin_x else t + " X", "x": x, "y": y, "w": 110, "h": 10})
        return out

    def ocr(self, scale=1, region=None):
        b = [{"t": f"Herramientas seleccionadas ({len(self.on)}/10)", "x": 271, "y": 101, "w": 204, "h": 12},
             {"t": "Recomendadas para Bodas", "x": 316, "y": 171, "w": 158, "h": 12},
             {"t": "Vista previa", "x": 653, "y": 170, "w": 68, "h": 12},
             {"t": "Recomendadas", "x": 94, "y": 139, "w": 89, "h": 10},
             {"t": "crear proyecto", "x": 902, "y": 626, "w": 86, "h": 12}]
        b += [{"t": t, "x": 305, "y": y, "w": 9 * len(t), "h": 10} for t, y in self.ROWS]
        return b + self._chips()

    ocr_tiles = ocr

    def click(self, x, y, n=1, restore=True):
        self.clicks.append((round(x), round(y)))
        for c in self._chips():                   # la «×» de una etiqueta (sus últimos ~12 px)
            if c["x"] + c["w"] - 12 <= x <= c["x"] + c["w"] and c["y"] - 2 <= y <= c["y"] + c["h"] + 2:
                self.on.remove(c["t"][:-2])
                return
        if 597 <= x <= 618:                        # el círculo de una fila
            for t, ry in self.ROWS:
                if ry - 6 <= y <= ry + 16:
                    (self.on.remove if t in self.on else self.on.append)(t)
                    return

    def click_box(self, b, after=0.8, restore=True):
        self.click(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)


@prueba("(15-dic-2026) Paso 4: antes de «crear proyecto» RawFlow deja marcadas Recortar, Enderezar, Máscara de sujeto, "
        "Blanquear los dientes y Máscara de fondo, y quita «Suavizar la piel» (hasta la 5.22 se creaban sin ninguna); "
        "si no lee bien las etiquetas no toca nada y avisa")
def pa35():
    import json as _json
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    quiero = ["Recortar", "Enderezar", "Máscara de sujeto", "Blanquear los dientes", "Máscara de fondo"]
    viejo = (iw.time, iw.diag)
    iw.time = SimpleNamespace(sleep=lambda _s: None, time=time.time)
    avisos = []
    iw.diag = lambda _s, label, _b=None: avisos.append(label)
    try:
        for ya in ([], quiero[:2] + ["Suavizar la piel"], quiero + ["Suavizar la piel"], quiero,
                   ["Suavizar la piel", "Reducción de ruido"]):
            s = _HerramientasImagen(ya)
            assert iw._set_tools(s) is True, ya
            assert set(s.on) == set(quiero) | ({"Reducción de ruido"} & set(ya)), (ya, s.on)
            assert "Imagen: herramientas" in s.log_lines[-1]
            assert (not s.clicks) == (sorted(ya) == sorted(quiero)), (ya, s.clicks)   # bien → no se toca nada
        # la «×» de una etiqueta no se lee: el contador dice 6 y solo hay 5 «×» → no se pulsa nada, se avisa
        s = _HerramientasImagen(quiero + ["Suavizar la piel"], sin_x={"Enderezar"})
        assert iw._set_tools(s, tries=3) is False and not s.clicks and avisos == ["imagen-herramientas"]
        assert "⚠" in s.log_lines[-1] and "el proyecto se crea con las que hay" in s.log_lines[-1]
    finally:
        iw.time, iw.diag = viejo
    # lo que leyó el OCR de Windows (×2) en la captura real del usuario: las 6 etiquetas, el contador y las filas
    bx = _json.loads(_HERRAMIENTAS_OCR)
    chosen, rows, icon_x, n, n_x = iw._tool_layout(bx)
    assert sorted(chosen) == sorted(iw.TOOL_NAMES) and n == 6 and n_x == 6, (sorted(chosen), n, n_x)
    assert 600 <= icon_x <= 614 and set(rows) == set(iw.TOOL_NAMES), (icon_x, sorted(rows))
    piel = chosen["piel"]                          # su «×» está en x≈843 (la captura)
    assert 836 <= piel["x"] + piel["w"] - 0.6 * piel["h"] <= 846



@prueba("(16-dic-2026) Imagen: el nombre del proyecto con letras de más detrás («… n14CON LA M»: alguien tecleaba en "
        "otra ventana mientras RawFlow escribía) no vale y se vuelve a escribir; el cursor o un «n?» mal leído sí valen",
        solo_win="Imagen de Windows")
def pa36():
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    P = "PRUEBA RawFlow 5 fotos n14"
    assert iw._name_extra("PRUEBA RawFlow 5 fotos n14CON LA M", P)
    assert iw._name_extra("PRUEBA RawF10w 5 fotos ni4CON LA M", P)          # (como lo leyó el OCR de verdad)
    for t in ("PRUEBA RawFlow 5 fotos n14", "PRUEBA RawFlow 5 fotos n14|", "PRUEBA RawF10w 5 fotos ni?", "2 DNGs 0517"):
        assert not iw._name_extra(t, P), t
    assert not iw._name_extra("25 nov 2026 r-,21", "25 nov 2026 n2")
    caja = lambda t, x, y, w=120, h=15: {"t": t, "x": x, "y": y, "w": w, "h": h}
    rot, pantalla, hecho = caja("Nombra tu proyecto", 1146, 611, 144), {"dentro": P + "CON LA M"}, []
    s = SimpleNamespace(rect=(920, 250, 1600, 940), should_stop=lambda: False, log=lambda m: None,
                        keys=lambda c: hecho.append(c), click=lambda x, y: None, click_box=lambda b, after=0: None,
                        type=lambda t: (hecho.append(t), pantalla.__setitem__("dentro", t))[0])
    s.find = lambda text, exact=False, boxes=None, region=None: iw.Screen.find(s, text, exact, boxes, region)
    s.ocr = lambda scale=1: [rot, caja(pantalla["dentro"], 1175, 646)]
    assert not iw._name_written(s, rot, P)
    espera = iw.NAME_STAY
    try:
        iw.NAME_STAY = 0.0
        iw._name_still_there(s, rot, P)
    finally:
        iw.NAME_STAY = espera
    assert hecho == ["ctrl+a", P] and iw._name_written(s, rot, P), hecho


@prueba("(16-dic-2026) Imagen: el OCR lee «XV años» como «W años» («w años -13 dic 202d», evento parado en el paso 4): "
        "el nombre vale en la casilla y en la lista; un nombre distinto o con letras de más sigue sin valer",
        solo_win="Imagen de Windows")
def pa41():
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    P = "XV años - 13 dic 2026"
    assert iw._ocr_key("W años - 13 dic 2026") == iw._ocr_key(P)
    assert iw._ocr_key("W años - 5 dic 2026") != iw._ocr_key(P)
    assert not iw._name_extra("w años -13 dic 202d", P)
    assert iw._name_extra("w años -13 dic 2026CON LA M", P)
    caja = lambda t, x, y, w=120, h=15: {"t": t, "x": x, "y": y, "w": w, "h": h}
    rot = caja("Nombra tu proyecto", -1419, 919, 144)
    leido = {"t": "w años -13 dic 202d"}
    s = SimpleNamespace(rect=(-1931, 450, 11, 1552), should_stop=lambda: False, log=lambda m: None)
    s.find = lambda text, exact=False, boxes=None, region=None: iw.Screen.find(s, text, exact, boxes, region)
    s.ocr = lambda scale=1: [rot, caja(leido["t"], -1407, 944)]
    assert iw._name_written(s, rot, P)                                  # como lo leyó el OCR de verdad
    for t in ("2 DNGs 0517", "W años - 5 dic 2026", "XV años - 13 dic", "w años -13 dic 2026 n2x9"):
        leido["t"] = t
        assert not iw._name_written(s, rot, P), t
    leido["t"] = "25 nov 2026"                                          # «n2» sigue haciendo falta detrás
    assert not iw._name_written(s, rot, "25 nov 2026 n2")


@prueba("(16-dic-2026) Imagen abierta SIN maximizar (1280 × 750): su asistente no cabe y «Siguiente» queda cortado; "
        "si no se lee ni «Siguiente» ni «Atrás», la ventana se maximiza una vez y se pulsa «Siguiente»",
        solo_win="Imagen de Windows")
def pa42():
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    caja = lambda t, x, y, w=80, h=15: {"t": t, "x": x, "y": y, "w": w, "h": h}
    estado = {"max": False, "act": [], "clic": []}
    pequena = [caja("Nombra tu proyecto", 180, 300, 140), caja("Elige un tipo de fotografía", 180, 400, 200)]
    grande = pequena + [caja("ATRÁS", 1290, 860), caja("Siguiente", 1370, 860)]
    s = SimpleNamespace(should_stop=lambda: False, log=lambda m: None,
                        inside=lambda b, reg: b["x"] >= 1000 * reg[0] and b["y"] >= 600 * reg[1] if estado["max"]
                        else b["x"] >= 512 * reg[0] and b["y"] >= 375 * reg[1],
                        main_window=lambda: {"hwnd": 7, "min": False, "rect": (-1600, 626, 1280, 750)},
                        click_box=lambda b, after=0: estado["clic"].append(b["t"]), click=lambda x, y: None)
    s.ocr = lambda scale=1: grande if estado["max"] else pequena
    s.ocr_tiles = lambda n: s.ocr()
    orig_u, orig_a, orig_d = iw.ws.user32, iw.ws.activate, iw.diag
    iw.ws.user32 = SimpleNamespace(IsZoomed=lambda h: estado["max"])
    iw.ws.activate = lambda hwnd, maximize=True, primary=False: (estado["act"].append(hwnd),
                                                                  estado.__setitem__("max", maximize))[0] is None
    iw.diag = lambda *a, **k: None
    try:
        iw._tap_next(s, timeout=5)
        assert estado["act"] == [7] and estado["clic"] == ["Siguiente"], estado
        estado.update(act=[], clic=[])                                  # ya maximizada y sin botón: no insiste
        s.ocr = lambda scale=1: pequena
        try:
            iw._tap_next(s, timeout=1)
            raise AssertionError("debía fallar")
        except iw.UIError:
            pass
        assert estado["act"] == [], estado
    finally:
        iw.ws.user32, iw.ws.activate, iw.diag = orig_u, orig_a, orig_d


@prueba("(16-dic-2026) Modo tranquilo: una app del evento que aparece MAXIMIZADA en el otro monitor llega al de trabajo "
        "ocupándolo entero y sin activarla (antes quedaba restaurada, 1280 × 750, y el «Siguiente» de Imagen no "
        "cabía); una de la persona se sigue moviendo como antes", solo_win="ventanas de Windows")
def pa43():
    from types import SimpleNamespace
    from rawflow import winscreen as ws
    izq = (-1920, 461, 1920, 1080)
    hecho = []
    fn = lambda nombre, ret=None: (lambda *a: (hecho.append((nombre,) + a), ret)[1])
    falso = SimpleNamespace(IsZoomed=fn("zoom", True), ShowWindow=fn("show"), SetWindowPos=fn("pos"))
    orig = ws.user32, ws.windows_rect, ws.work_area
    ws.user32, ws.windows_rect = falso, lambda h: (300, 200, 1280, 750)
    ws.work_area = lambda m: (-1920, 461, 1920, 1040)
    try:
        ws._move_into(5, (0, 0, 3440, 1400), None, izq, rezoom=False, fill=True)
        pos = [h for h in hecho if h[0] == "pos"]
        assert pos and pos[-1][3:7] == (-1920, 461, 1920, 1040), hecho
        assert ("show", 5, 3) not in hecho and ("show", 5, 9) not in hecho, hecho        # ni maximizar ni activar
        hecho.clear()
        ws._move_into(5, (0, 0, 3440, 1400), None, izq, rezoom=False)                    # sin fill: como antes
        assert [h for h in hecho if h[0] == "pos"][-1][3:7] == (-1600, 626, 1280, 750), hecho
    finally:
        ws.user32, ws.windows_rect, ws.work_area = orig


@prueba("(16-dic-2026, «maximiza las pestañas para que tengas más control») Imagen/Bridge delante pero SIN maximizar: "
        "antes de actuar se maximiza la ventana principal; maximizada, minimizada, con un diálogo suyo delante o "
        "simulada (no es una ventana de verdad) no se toca", solo_win="ventanas de Windows")
def pa44():
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    est = {"zoom": False, "real": True, "act": []}
    princ = {"hwnd": 11, "rect": (-1600, 626, 1280, 750), "min": False, "title": "Imagen AI", "exe": "ImagenAI.exe"}
    dialogo = dict(princ, hwnd=12, rect=(-1400, 700, 800, 500))
    lista = [princ]
    orig = iw.ws.user32, iw.ws.activate, iw.ws.windows
    iw.ws.user32 = SimpleNamespace(IsWindow=lambda h: est["real"], IsZoomed=lambda h: est["zoom"])
    iw.ws.activate = lambda hwnd, maximize=True, primary=False: est["act"].append((hwnd, maximize)) or True
    iw.ws.windows = lambda exe=None: list(lista)
    try:
        s = iw.Screen(lambda m: None)
        s._maximized()
        assert est["act"] == [(11, True)], est
        for cambio in ({"zoom": True}, {"real": False}):
            est.update({"zoom": False, "real": True, "act": [], **cambio})
            s._maximized()
            assert est["act"] == [], (cambio, est)
        est.update(zoom=False, real=True, act=[])
        lista[:] = [dialogo, princ]                                         # su diálogo delante
        s._maximized()
        assert est["act"] == [], est
        lista[:] = [dict(princ, min=True)]
        s._maximized()
        assert est["act"] == [], est
    finally:
        iw.ws.user32, iw.ws.activate, iw.ws.windows = orig


@prueba("(17-dic-2026, «Más precisión» → «Sí, sigue con el nivelado») Nivelado con DINOv2: con la IA local cada foto "
        "lleva lo del modelo de DINOv2 (sus 52 medidas de la vista previa y su huella); si DINOv2 no contesta, el "
        "nivelado de siempre y se dice; una foto sin vista previa va igual con la exposición tal cual")
def pa45():
    import cv2
    import numpy as np
    from rawflow import nivelar
    d = td.fresh("pa45")
    for k in range(5):
        img = np.full((120, 180, 3), 30 + 40 * k, np.uint8)
        cv2.circle(img, (90, 60), 20 + 5 * k, (60, 120, 200), -1)
        cv2.imwrite(str(d / f"f{k}.jpg"), img)
    (d / "rota.jpg").write_bytes(b"no es una foto")
    fotos = [d / f"f{k}.jpg" for k in range(5)] + [d / "rota.jpg"]
    m, md = nivelar._model(), nivelar._model_dino()
    assert md and len(md["mean"]) == 45 + 52 + 384 and set(md["targets"]) == set(nivelar.VARIABLE)
    a = nivelar._rgb(fotos[2])
    p = nivelar.pix_features(a)
    assert a.shape == (120, 180, 3) and len(p) == 52 and p[-2] == 0.0          # horizontal
    assert abs(sum(p[:24]) - 1.0) < 1e-9                                         # el histograma suma 1
    huellas = {}

    def falsa(rgbs, should_stop=lambda: False):
        e = np.zeros((len(rgbs), 384))
        e[:, 0] = [r.mean() / 255 for r in rgbs]
        e[:, 1] = 1.0
        e /= np.linalg.norm(e, axis=1, keepdims=True)
        huellas["n"] = huellas.get("n", 0) + len(rgbs)
        return e
    orig = nivelar._dino_paths, nivelar.dino_prints, nivelar._write_retry
    escritos, logs = [], []
    nivelar._write_retry = lambda q, xmp, tries=5, wait=1.0: escritos.append((q.name, xmp))
    try:
        nivelar._dino_paths = lambda: ("py", "dino", "script")
        nivelar.dino_prints = falsa
        assert nivelar.edit_files(fotos, logs.append) == 6
        assert huellas["n"] == 5, huellas                                        # la rota no se manda
        assert any("Con DINOv2: 5 de 6" in s for s in logs), logs
        for q, x in escritos[:5]:
            r = nivelar._rgb(d / q)
            v = nivelar.predict_dino(nivelar.features(d / q), nivelar.pix_features(r), falsa([r])[0], md, m)
            assert x == nivelar.build_xmp(v, m), q
        assert escritos[5][0] == "rota.jpg" and b'Exposure2012="0.00"' in escritos[5][1], escritos[5][1][:300]
        # DINOv2 no contesta: el nivelado de siempre, dicho una vez
        escritos.clear()
        logs.clear()
        nivelar.dino_prints = lambda rgbs, should_stop=None: None
        assert nivelar.edit_files(fotos, logs.append) == 6
        assert sum("DINOv2 no contestó" in s for s in logs) == 1, logs
        for q, x in escritos[:5]:
            assert x == nivelar.build_xmp(nivelar.predict(nivelar.features(d / q), m), m), q
        # sin IA local: ni se intenta
        escritos.clear()
        logs.clear()
        nivelar._dino_paths = lambda: None
        nivelar.dino_prints = lambda *a, **k: (_ for _ in ()).throw(AssertionError("no debía llamarse"))
        assert nivelar.edit_files(fotos, logs.append) == 6 and not any("DINOv2" in s for s in logs), logs
    finally:
        nivelar._dino_paths, nivelar.dino_prints, nivelar._write_retry = orig
    os.environ["RAWFLOW_NIVELAR_DINO"] = "0"
    assert nivelar._dino_paths() is None


@prueba("(17-dic-2026, «previene errores en cada paso»; evento «XV años - 13 dic 2026») «Revisa en Adobe» abre «Origen "
        "de las fotos» en vez de la descarga: se cierra y el paso se reintenta con Imagen reiniciada al momento (antes "
        "3 reaperturas y 2 descargas fallidas: 3 min perdidos)", solo_win="Imagen de Windows")
def pa46():
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    lista = [iw_caja for iw_caja in ({"t": "Siguiente paso", "x": 3126, "y": 160, "w": 110, "h": 20},
                                     {"t": "XV años - 13 dic 2026", "x": 228, "y": 222, "w": 200, "h": 20},
                                     {"t": "• Lista para revisión", "x": 1378, "y": 221, "w": 140, "h": 20},
                                     {"t": "Revisa en Adobe", "x": 3182, "y": 222, "w": 106, "h": 20})]
    guardado = (iw._close_uploads, iw._find_row, iw.diag, iw._open_projects, iw._prog)
    pasos = []
    g = SimpleNamespace(rect=(0, 0, 3440, 1440), log=pasos.append, should_stop=lambda: False,
                        click_box=lambda b, after=0: pasos.append("clic " + b["t"]),
                        wait=lambda *t, **k: {"t": "Origen de las fotos", "x": 900, "y": 250, "w": 200, "h": 20},
                        esc=lambda: pasos.append("esc"))
    g.inside = lambda b, r: iw.Screen.inside(g, b, r)
    try:
        iw._close_uploads = lambda s_: None
        iw._find_row = lambda s_, project, tries=4: (lista[1], lista)
        iw.diag = lambda s_, label, boxes=None: pasos.append("diag " + label)
        iw._open_projects = lambda s_: pasos.append("reabrir lista")
        iw._prog = lambda f: None
        d = td.fresh("pa46")
        (d / "a.dng").write_bytes(b"x")
        try:
            iw._download_edits(g, d, "XV años - 13 dic 2026")
            raise AssertionError("debía parar para reiniciar Imagen")
        except iw.UIError as e:
            assert iw.ORIGIN_ERR in str(e) and not str(e).startswith("No encuentro"), e      # no es fatal: se reintenta
        assert pasos == ["clic Revisa en Adobe", "diag origen-de-las-fotos", "esc"], pasos      # ni reabre la lista
    finally:
        iw._close_uploads, iw._find_row, iw.diag, iw._open_projects, iw._prog = guardado


@prueba("(17-dic-2026, «actualiza las librerías y todo lo nuevo y Python el más nuevo») La IA local con el motor de "
        "antes (Python 3.14, PyTorch 2.11) se ve «vieja» y «Actualizar» la rehace al lado: solo cambia la vieja si la "
        "nueva quedó bien; si falla a medias o la vieja está en uso, la de antes sigue intacta")
def pa47():
    from unittest import mock
    from rawflow import ia_mac
    d = td.fresh("pa47")
    llamadas = []
    fallar = {"pip": False, "en_uso": False}

    def py_de(carpeta):
        return d / carpeta / "Scripts" / "python.exe"

    def falso_run(args, log, should_stop, env=None, timeout=3600.0):
        llamadas.append(args)
        if args[1] == "venv":
            dest = Path(args[-1])
            py_de(dest.name).parent.mkdir(parents=True, exist_ok=True)
            py_de(dest.name).write_text("py")
            # como uv 0.13: la carpeta de verdad «cpython-3.15.3-…» y «home» en el enlace «cpython-3.15-…» (en el PC
            # de RawFlow es un junction; aquí, otra carpeta): ninguna de las dos se puede borrar
            (d / "pythons" / "cpython-3.15.3-windows-x86_64-none").mkdir(parents=True, exist_ok=True)
            (d / "pythons" / "cpython-3.15-windows-x86_64-none").mkdir(parents=True, exist_ok=True)
            (dest / "pyvenv.cfg").write_text(f"home = {d / 'pythons' / 'cpython-3.15-windows-x86_64-none'}\n")
            return ""
        if args[1] == "pip" and fallar["pip"] and "transformers==5.27.1" in args:
            raise RuntimeError("uv pip falló (1): sin internet")
        return "3.15.3 2.16.0+cu132 5.27.1 True" if args[1] == "-c" else ""

    def viejo_motor():
        shutil.rmtree(d, ignore_errors=True)
        py_de("python").parent.mkdir(parents=True)
        py_de("python").write_text("py viejo")
        (d / "python" / ".listo").write_text("2026-12-11 20:00", encoding="utf-8")
        (d / "pythons" / "cpython-3.14.0-windows-x86_64-none").mkdir(parents=True)
        (d / "uv.exe").write_text("uv 0.9.5")

    orig_replace = os.replace

    def falso_replace(a, b):
        if fallar["en_uso"] and Path(a).name == "python":
            raise PermissionError(13, "Acceso denegado")
        return orig_replace(a, b)

    with mock.patch.object(ia_mac, "WIN", True), mock.patch.object(ia_mac, "base", lambda: d), \
            mock.patch.object(ia_mac, "_run", falso_run), mock.patch.object(ia_mac, "_model_ok", lambda r: True), \
            mock.patch.object(ia_mac, "_get_uv", lambda log, st: d / f"uv-{ia_mac.UV_VER_WIN}.exe"), \
            mock.patch.object(ia_mac, "requisitos", lambda g=False: ""), mock.patch.object(ia_mac.os, "replace",
                                                                                        falso_replace):
        viejo_motor()
        assert ia_mac.python() and ia_mac.viejo() and ia_mac.size_gb(False) >= ia_mac.PYTHON_GB_WIN
        assert "Actualizar" in ia_mac.describe()
        # 1) a medias (falla transformers): la de antes, intacta; nada de «python-nuevo»
        fallar["pip"] = True
        try:
            ia_mac.install(False, lambda m: None)
            raise AssertionError("debía fallar")
        except RuntimeError as e:
            assert "sin internet" in str(e), e
        assert py_de("python").read_text() == "py viejo" and ia_mac.viejo() and not (d / "python-nuevo").exists()
        # 2) la vieja en uso (una selección corriendo): no se cambia nada y se dice qué hacer
        fallar["pip"], fallar["en_uso"] = False, True
        try:
            ia_mac.install(False, lambda m: None)
            raise AssertionError("debía fallar")
        except RuntimeError as e:
            assert "en uso" in str(e) and "Actualizar" in str(e), e
        assert py_de("python").read_text() == "py viejo" and ia_mac.viejo() and not (d / "python-nuevo").exists()
        # 3) bien: Python 3.15 con PyTorch 2.16 (cu132) y transformers 5.27.1, en «python-nuevo» y luego cambiada
        fallar["en_uso"] = False
        llamadas.clear()
        logs = []
        ia_mac.install(False, logs.append)
        venv = next(a for a in llamadas if a[1] == "venv")
        assert venv[venv.index("--python") + 1] == "3.15" and venv[-1].endswith("python-nuevo"), venv
        torch = next(a for a in llamadas if ia_mac.TORCH_WIN in a)
        assert torch[-1].endswith("/cu132") and str(py_de("python-nuevo")) in torch, torch
        assert any("transformers==5.27.1" in a for a in llamadas)
        assert py_de("python").read_text() == "py" and not ia_mac.viejo() and ia_mac.size_gb(False) == 0
        assert not (d / "python-nuevo").exists() and not (d / "python-viejo").exists()
        assert sorted(p.name for p in (d / "pythons").iterdir()) == ["cpython-3.15-windows-x86_64-none",
                                                                     "cpython-3.15.3-windows-x86_64-none"]
        assert not (d / "uv.exe").exists() and any("motor actualizado" in m for m in logs), logs
        assert "Actualizar" not in ia_mac.describe()
        # 4) ya al día: no se reinstala nada
        llamadas.clear()
        ia_mac.install(False, lambda m: None)
        assert not llamadas, llamadas


@prueba("(17-dic-2026, «etiquetas en las fotos») Al terminar, cada foto final lleva en su XMP el momento (si la IA "
        "está segura), vertical u horizontal y el tipo de evento: en su sitio, con el MISMO tamaño y fecha (JPEGmini no "
        "la ve cambiada), sin duplicar al repetir y sin borrar las palabras clave de otros")
def pa48():
    import json as _json
    import struct as _st
    from unittest import mock
    import numpy as np
    import cv2
    from rawflow import core, etiquetas as et, jpegmini_win as jm
    d = td.fresh("pa48")
    ev = d / "XV años - 13 dic 2026"
    fin = ev / "Fotos finales"
    fin.mkdir(parents=True)
    (ev / core.RAW_SUBFOLDER).mkdir()

    def jpeg(nombre, ancho, alto, xmp=None):
        b = cv2.imencode(".jpg", np.full((alto, ancho, 3), 128, np.uint8))[1].tobytes()
        if xmp is not None:
            c = et.XMP_ID + xmp.encode("utf-8")
            b = b[:2] + b"\xff\xe1" + _st.pack(">H", len(c) + 2) + c + b[2:]
        (fin / nombre).write_bytes(b)
        os.utime(fin / nombre, (1_790_000_000, 1_790_000_000))
        return fin / nombre

    cab = ("<?xpacket begin='﻿' id='W5M0MpCehiHzreSzNTczkc9d'?>\n<x:xmpmeta xmlns:x='adobe:ns:meta/'>\n"
           "<rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'>\n"
           " <rdf:Description rdf:about='' xmlns:crs='http://ns.adobe.com/camera-raw-settings/1.0/' "
           "xmlns:xmpMM='http://ns.adobe.com/xap/1.0/mm/'>\n  <xmpMM:PreservedFileName>IMG_0007.CR2</xmpMM:PreservedFileName>\n"
           "  <crs:Exposure2012>+0.30</crs:Exposure2012>\n </rdf:Description>\n{extra}</rdf:RDF>\n</x:xmpmeta>\n")
    relleno = (" " * 99 + "\n") * 20 + "<?xpacket end='w'?>"
    a = jpeg("1.jpg", 300, 200, cab.format(extra="") + relleno)                  # como las de JPEGmini (ExifTool)
    b = jpeg("2.jpg", 200, 300, cab.format(extra=" <rdf:Description rdf:about='' xmlns:dc='http://purl.org/dc/elements/"
                                       "1.1/'>\n  <dc:subject><rdf:Bag><rdf:li>Ana y Luis</rdf:li></rdf:Bag></dc:subject>\n"
                                       " </rdf:Description>\n") + relleno)       # con palabras clave de otro
    c = jpeg("3.jpg", 300, 200, cab.format(extra="") + "<?xpacket end='w'?>")   # sin relleno: tiene que crecer
    e = jpeg("4.jpg", 300, 200)                                                   # sin XMP
    (fin / "5.jpg").write_bytes(b"no es una foto")
    jm._mark_path(fin).write_text(_json.dumps({p.name: [p.stat().st_size, 0] for p in (a, b, c, e)}), encoding="utf-8")
    antes = {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in (a, b, c, e)}
    nombres = ["Ceremonia", "Baile", "Retratos"]
    probs = [[0.1, 0.8, 0.1], [0.4, 0.3, 0.3], [0.05, 0.05, 0.9], [0.9, 0.05, 0.05], None]
    logs = []
    mock.patch.dict(os.environ, {"RAWFLOW_ETIQUETAS": "1"}).start()          # (las demás pruebas las apagan)
    try:
        _pa48_dentro(et, core, jm, cv2, np, mock, fin, ev, a, b, c, e, antes, nombres, probs, logs)
    finally:
        mock.patch.stopall()


def _pa48_dentro(et, core, jm, cv2, np, mock, fin, ev, a, b, c, e, antes, nombres, probs, logs):
    with mock.patch.object(et, "momentos", lambda fotos, should_stop=None: (nombres, probs)):
        cuenta = et.tag_folder(fin, ev.name, logs.append)
        assert et.read_tags(a) == {"Evento": "XV años", "Momento": "Baile", "Orientación": "Horizontal"}, et.read_tags(a)
        assert et.read_tags(b) == {"Evento": "XV años", "Orientación": "Vertical"}          # 0,4: sin momento (dudoso)
        assert et.read_tags(c)["Momento"] == "Retratos" and et.read_tags(e)["Momento"] == "Ceremonia"
        assert (a.stat().st_size, a.stat().st_mtime_ns) == antes["1.jpg"] and (b.stat().st_size, b.stat().st_mtime_ns) == antes["2.jpg"]
        assert c.stat().st_size > antes["3.jpg"][0] and c.stat().st_mtime_ns == antes["3.jpg"][1]
        assert not jm.pending(fin) or {p.name for p in jm.pending(fin)} == {"5.jpg"}, jm.pending(fin)   # nada «cambiado»
        xb = b.read_bytes()
        assert b"<rdf:li>Ana y Luis</rdf:li>" in xb and xb.count(b"<dc:subject>") == 1, xb       # la suya se queda
        assert core.source_stem(a) == "img_0007" and b"+0.30" in a.read_bytes()                  # lo de Imagen, intacto
        assert cv2.imdecode(np.fromfile(str(a), np.uint8), 1) is not None and cv2.imdecode(np.fromfile(str(e), np.uint8), 1) is not None
        assert cuenta.get("XV años") == 4 and any("1 no se pudieron" in m for m in logs), (cuenta, logs)
        # otra vez, con otro momento: se cambia el de RawFlow, sin duplicar, y la de otro sigue
        probs[0], probs[1] = [0.9, 0.05, 0.05], [0.05, 0.05, 0.9]
        et.tag_folder(fin, ev.name, logs.append)
        assert et.read_tags(a)["Momento"] == "Ceremonia" and a.read_bytes().count(b"RawFlow|Momento") == 1
        assert a.stat().st_size == antes["1.jpg"][0]
        xb = b.read_bytes()
        assert b"<rdf:li>Retratos</rdf:li>" in xb and b"<rdf:li>Ana y Luis</rdf:li>" in xb and xb.count(b"<rdf:li>XV a") == 1
    # sin la IA local: orientación y evento, sin momento
    with mock.patch.object(et, "momentos", lambda fotos, should_stop=None: None):
        logs.clear()
        et.tag_folder(fin, ev.name, logs.append)
        assert et.read_tags(e) == {"Evento": "XV años", "Orientación": "Horizontal"} and any("sin la IA" in m for m in logs)
    assert et.evento_tag("Boda - 12 dic 2026") == "Boda" and et.evento_tag("Bautizo 3 dic") is None
    # tipo de evento: solo avisa si las fotos no cuadran con el nombre (el XV del 13-dic dio 24 % «de novios»)
    xv = [3.0] * 12 + [-1.0] * 38
    boda = [3.0] * 28 + [0.5] * 22
    assert "¿Es un XV años?" in et.tipo_aviso("Boda", xv) and not et.tipo_aviso("XV años", xv)
    assert "¿Es una boda?" in et.tipo_aviso("XV años", boda) and not et.tipo_aviso("Boda", boda)
    assert not et.tipo_aviso("Boda", xv[:30]) and not et.tipo_aviso(None, xv) and not et.tipo_aviso("Boda", None)
    # en orden de hora (17-dic-2026): una foto dudosa entre las de un bloque toma su momento; un detalle claro se queda;
    # sin hora, como estaba; otra cámara no se mezcla
    from rawflow import seleccion_win as sw
    nom = ["Baile", "Ceremonia", "Detalles"]
    fs = [Path(f"f{i}.jpg") for i in range(9)]
    info = {f"f{i}.jpg": (1000.0 + 60 * i, "A 1") for i in range(7)}
    info["f7.jpg"] = (1180.0, "B 2")
    info["f8.jpg"] = (None, "")
    pr = [[0.8, 0.1, 0.1]] * 3 + [[0.3, 0.6, 0.1]] + [[0.1, 0.2, 0.7]] + [[0.8, 0.1, 0.1]] * 2 + [[0.1, 0.8, 0.1], [0.2, 0.7, 0.1]]
    with mock.patch.object(sw, "shot_info", lambda f: info[Path(f).name]):
        o = et.en_orden(fs, pr, nom)
    assert max(range(3), key=lambda x: o[3][x]) == 0 and o[3][0] >= et.MOMENTO_MIN, o[3]     # Ceremonia suelta → Baile
    assert o[4] == pr[4] and o[7] == pr[7] and o[8] == pr[8], (o[4], o[7], o[8])
    assert et.en_orden(fs[:2], [None, [0.5, 0.5, 0.0]], nom) == [None, [0.5, 0.5, 0.0]]


@prueba("(16-dic-2026) Bridge con una exportación de OTRO trabajo en cola («1 trabajo, 437 archivos»): si avanza se "
        "espera a que acabe; si se queda atascada se cierra Bridge a la fuerza y se avisa (antes la del evento quedaba "
        "detrás: 1 JPEG de 5)", solo_win="Bridge de Windows")
def pa37():
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    assert iw._bridge_queue([{"t": "I trabajo, 437 archivos"}]) == 437
    assert iw._bridge_queue([{"t": "2 trabajos, 1.204 archivos"}]) == 1204
    assert iw._bridge_queue([{"t": "Ajuste preestablecido"}]) is None
    viejo = (iw.time, iw.diag, iw.force_close, iw._running)
    reloj = [0.0]
    iw.time = SimpleNamespace(sleep=lambda d: reloj.__setitem__(0, reloj[0] + d), time=lambda: reloj[0])
    cerrado, avisos = [], []
    iw.diag = lambda _s, label, _b=None: avisos.append(label)
    iw.force_close = lambda exe, wait=15: cerrado.append(exe) or True
    iw._running = lambda exe: True
    try:
        def bridge(colas):
            it = iter(colas)
            logs = []
            s = SimpleNamespace(should_stop=lambda: False, log=logs.append, main_window=lambda: {"hwnd": 1})
            s.ocr = lambda scale=1: [{"t": f"1 trabajo, {n} archivos"}] if (n := next(it, None)) else []
            s.ocr_tiles = lambda sc=3: s.ocr()
            return s, logs
        s, logs = bridge([437, 300, 120, None])               # avanza y acaba: se espera, no se cierra nada
        iw._bridge_free_queue(s)
        assert not cerrado and not avisos and "terminó" in logs[-1], logs
        s, logs = bridge([437] * 100)                          # atascada: a los 3 min, se cierra y se avisa
        iw._bridge_free_queue(s)
        assert cerrado == [iw.BRIDGE_EXE] and avisos == ["bridge-cola-de-otro-trabajo"], (cerrado, avisos)
        assert "⚠" in logs[-1] and "atascada" in logs[-1] and 180 <= reloj[0] <= 300, (logs, reloj)
        cerrado.clear()
        s, logs = bridge([None])                               # sin cola: nada
        iw._bridge_free_queue(s)
        assert not cerrado and not logs
    finally:
        iw.time, iw.diag, iw.force_close, iw._running = viejo


@prueba("(16-dic-2026) Imagen: se comprueba el perfil en «Flujo de trabajo» (la línea de «Cambiar perfil», no la "
        "lista de detrás, que también dice CLEAN & CRISP); si es otro se avisa con ⚠ y el evento sigue",
        solo_win="Imagen de Windows")
def pa38():
    import json as _json
    from types import SimpleNamespace
    from rawflow import imagen_win as iw
    bx = _json.loads(_FLUJO_OCR)                       # (OCR ×2 de la prueba grabada del 16-dic)
    assert iw._profile_seen(bx, "CLEAN & CRISP") == "ok"
    otro = [dict(b, t="MOODY BRIDES") if b["t"] == "CLEAN & CRISP" else b for b in bx]
    otro.append({"t": "CLEAN & CRISP", "x": 300, "y": 470, "w": 92, "h": 10})     # la lista, a la izquierda
    assert iw._profile_seen(otro, "CLEAN & CRISP").startswith("MOODY BRIDES"), iw._profile_seen(otro, "CLEAN & CRISP")
    assert iw._profile_seen([b for b in bx if "cambiar" not in b["t"].lower()], "CLEAN & CRISP") == ""
    viejo = iw.diag
    avisos, logs = [], []
    iw.diag = lambda _s, label, _b=None: avisos.append(label)
    try:
        s = SimpleNamespace(log=logs.append, ocr=lambda scale=1: otro, ocr_tiles=lambda sc=3: otro)
        assert iw._check_profile(s) is False and avisos == ["imagen-otro-perfil"]
        assert "⚠" in logs[-1] and "MOODY BRIDES" in logs[-1] and iw.PROFILE in logs[-1], logs
        s = SimpleNamespace(log=logs.append, ocr=lambda scale=1: bx, ocr_tiles=lambda sc=3: bx)
        assert iw._check_profile(s) is True and logs[-1] == "Imagen: perfil CLEAN & CRISP."
    finally:
        iw.diag = viejo


_FLUJO_OCR = '''[
 {"t": "Edición con IA", "x": 534, "y": 392, "w": 96, "h": 12},
 {"t": "Edita todas las 5 fotos", "x": 534, "y": 412, "w": 127, "h": 10},
 {"t": "Boda - 5 dic 2026 n3", "x": 182, "y": 448, "w": 122, "h": 10},
 {"t": "CLEAN & CRISP", "x": 533, "y": 466, "w": 92, "h": 10},
 {"t": "Actualizar", "x": 1197, "y": 466, "w": 60, "h": 10},
 {"t": "Cambiar perfil v", "x": 1302, "y": 466, "w": 100, "h": 12},
 {"t": "RAW", "x": 636, "y": 468, "w": 23, "h": 8}, {"t": "color", "x": 674, "y": 468, "w": 26, "h": 8},
 {"t": "Talento", "x": 714, "y": 468, "w": 35, "h": 8}]'''


@prueba("(16-dic-2026) EN VIVO y video de antes de un fallo (envivo.py): el video .mp4 se guarda con lo grabado, como "
        "mucho uno por minuto y solo los 6 más nuevos; «EN VIVO» solo con una captura reciente y una app del evento. "
        "Avisos: «captura del fallo» no cuenta y el mismo ⚠ (con otros números) no se repite en una hora")
def pa39():
    import cv2
    import numpy as np
    from rawflow import envivo, problemas
    base = td.fresh("pa39")
    im = np.zeros((540, 960, 3), np.uint8)
    im[:, :480] = (40, 200, 90)
    jpg = cv2.imencode(".jpg", im)[1].tobytes()
    t0 = time.time()
    frames = [(t0 + 2 * i, jpg) for i in range(8)]
    envivo._STATE["last_clip"] = 0.0
    out = envivo.save_clip(base / "fallo-1", frames)
    assert out and out.suffix == ".mp4" and out.stat().st_size > 1000, out
    cap = cv2.VideoCapture(str(out))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    ok, f0 = cap.read()
    cap.release()
    assert n == 8 and ok and f0.shape[:2] == (540, 960) and f0[270, 200, 1] > 150, (n, ok)
    with envivo._LOCK:
        envivo._FRAMES.clear()
        envivo._FRAMES.extend(frames)
    assert envivo.save_clip(base / "fallo-2") is None              # menos de un minuto después: no
    envivo._STATE["last_clip"] = 0.0
    for i in range(8):                                             # se quedan los 6 más nuevos
        envivo._STATE["last_clip"] = 0.0
        envivo.save_clip(base / f"fallo-{i + 3}", frames)
    assert len(list(base.glob("*.mp4"))) == envivo.CLIPS_KEEP
    envivo._STATE.update(live=(time.time(), jpg), app="Imagen AI")
    assert envivo.live()[2] == "Imagen AI"
    envivo._STATE.update(app="")
    assert envivo.live() is None                                   # sin app del evento en el monitor: la foto
    envivo._STATE.update(live=(time.time() - 60, jpg), app="Bridge")
    assert envivo.live() is None                                   # vieja: tampoco
    envivo.stop()
    # avisos
    log = base / "problemas.log"
    r = problemas.Recorder(log)
    r.feed("=== EVENTO C:\\x\\Boda  (10 fotos, desde el paso 1)")
    r.feed("[paso 5 Retouch4me] run")
    for gb in ("7.3", "2.0", "1.7"):
        r.feed(f"⚠ DaVinci Resolve está usando la tarjeta gráfica (quedan {gb} GB libres): Retouch4me irá lento.")
    r.feed("(captura del fallo: 20261215-203520-bridge-no-muestra-dng.png en «diagnostico»)")
    r.feed("Se trabó (Bridge no muestra los DNG.). Reparando… intento 2 de 4")
    lines = problemas.read_lines(log)
    assert len(lines) == 3 and problemas.count(lines) == 2, lines



@prueba("(16-dic-2026, «Boda - 12 dic 2026») marca «evento en marcha» para que el Tráiler no cierre DxO: se escribe con "
        "el pid de RawFlow, vale mientras ese pid vive, solo la quita quien la puso; el registro dice si DxO lo cerró "
        "el Tráiler al abrirse; la revisión de discos lee la salida de PowerShell en OEM (la Ñ ya no la rompe)")
def pa40():
    import json
    import os
    from unittest import mock
    from rawflow import core as c
    p = c.event_mark_path()
    p.unlink(missing_ok=True)
    assert c.event_running() is None
    c.event_mark(td.TMP / "Boda - 12 dic 2026")
    d = json.loads(p.read_text(encoding="utf-8"))
    assert d["pid"] == os.getpid() and d["evento"] == "Boda - 12 dic 2026", d
    assert "PureRAWv6.exe" in d["no_cerrar"] and "Retouch4me*" in d["no_cerrar"], d
    assert c.event_running()["evento"] == "Boda - 12 dic 2026"
    d["pid"] = 4_000_000_000                                   # otro (muerto): no cuenta y no se borra
    p.write_text(json.dumps(d), encoding="utf-8")
    assert c.event_running() is None
    c.event_unmark()
    assert p.exists()
    c.event_mark(td.TMP / "Boda - 12 dic 2026")
    c.event_unmark()
    assert not p.exists() and c.event_running() is None

    class P:
        def __init__(self, name, age):
            self.info = {"name": name, "create_time": time.time() - age}
    with mock.patch.object(c, "SYSTEM", "Windows"), \
            mock.patch("psutil.process_iter", lambda *_a, **_k: [P("TrailerAutomatico.exe", 3), P("x.exe", 1)]):
        assert c.trailer_just_opened()
    with mock.patch.object(c, "SYSTEM", "Windows"), \
            mock.patch("psutil.process_iter", lambda *_a, **_k: [P("TrailerAutomatico.exe", 600)]):
        assert not c.trailer_just_opened()
    with mock.patch.object(c, "SYSTEM", "Darwin"):
        assert not c.trailer_just_opened()

    seen = {}

    def fake_run(cmd, **kw):
        seen.update(kw)
        raw = "E|DISEÑO|Warning\r\nC||Healthy\r\n".encode("cp850")
        return mock.Mock(stdout=raw.decode(kw.get("encoding") or "utf-8", kw.get("errors") or "strict"))
    with mock.patch.object(c, "SYSTEM", "Windows"), mock.patch("subprocess.run", fake_run):
        got = c.failing_drives()
    assert [(x, h) for x, _, h in got] == [("E", "Warning")], got        # antes: UnicodeDecodeError → []
    assert seen.get("errors") == "replace", seen

_HERRAMIENTAS_OCR = r'''[
 {"t": "Herramientas de IA", "x": 868, "y": 30, "w": 114, "h": 10}, {"t": "x", "x": 1004, "y": 28, "w": 10, "h": 10},
 {"t": "Recortar X", "x": 493, "y": 89, "w": 52, "h": 8}, {"t": "Enderezar X", "x": 564, "y": 89, "w": 60, "h": 8},
 {"t": "Máscara de sujeto X", "x": 644, "y": 89, "w": 100, "h": 10},
 {"t": "Suavizar la piel X", "x": 762, "y": 89, "w": 86, "h": 10},
 {"t": "Blanquear los dientes X", "x": 866, "y": 89, "w": 116, "h": 10},
 {"t": "Herramientas de IA", "x": 70, "y": 98, "w": 110, "h": 10},
 {"t": "Herramientas seleccionadas (6/10)", "x": 271, "y": 101, "w": 204, "h": 12},
 {"t": "Borrar todo", "x": 613, "y": 116, "w": 66, "h": 10},
 {"t": "Máscara de fondo X", "x": 493, "y": 117, "w": 100, "h": 8},
 {"t": "Recomendadas", "x": 94, "y": 139, "w": 89, "h": 10}, {"t": "Vista previa", "x": 653, "y": 170, "w": 68, "h": 12},
 {"t": "Recomendadas para Bodas", "x": 316, "y": 171, "w": 158, "h": 12},
 {"t": "Composición", "x": 94, "y": 178, "w": 75, "h": 12}, {"t": "Recortar", "x": 305, "y": 211, "w": 50, "h": 10},
 {"t": "Enderezar", "x": 305, "y": 262, "w": 59, "h": 10},
 {"t": "Máscara de sujeto@ê:::—", "x": 305, "y": 311, "w": 182, "h": 19},
 {"t": "Suavizar la piel", "x": 305, "y": 366, "w": 87, "h": 12},
 {"t": "Blanquear los dientes", "x": 305, "y": 419, "w": 125, "h": 12},
 {"t": "Máscara de fondo", "x": 305, "y": 470, "w": 105, "h": 10},
 {"t": "Eliminación de objetos", "x": 305, "y": 522, "w": 130, "h": 13},
 {"t": "Reducción de ruido", "x": 305, "y": 574, "w": 112, "h": 10},
 {"t": "ATRÁS", "x": 813, "y": 624, "w": 40, "h": 12}, {"t": "crear proyecto", "x": 902, "y": 626, "w": 86, "h": 12}]'''


@prueba("(18-dic-2026, «toda la nivelación debe coincidir para que todas las fotos mantengan la exposición igual») "
        "Igualado: dos fotos casi iguales y seguidas con 1 paso de luz de diferencia quedan a 0,35; otra escena, otra "
        "hora o sin hora no se tocan; sin DINOv2, solo las seguidas con luz parecida; con piel en las dos se compara "
        "la piel (la 652 y la 657 de «6 diciembre» ya no salen con la cara apagada) salvo si no cuadra con la foto "
        "(madera o luces de colores, 001-002 y 799-800); nunca más de 0,5 pasos por foto ni fuera de los límites del "
        "modelo; RAWFLOW_IGUALAR=0 lo apaga")
def pa49():
    import numpy as np
    from rawflow import nivelar, seleccion_win
    m = nivelar._model()
    horas = {}
    orig = seleccion_win.shot_time
    seleccion_win.shot_time = lambda q: horas.get(Path(q).name)
    e1 = np.zeros(384); e1[0] = 1.0
    e2 = np.zeros(384); e2[1] = 1.0

    def foto(n, luz, exp, t, emb):
        horas[n] = t
        f = [0.0] * 45
        f[1] = luz
        return (Path(n), {"Exposure2012": exp, "Temperature": 5500.0}, f, emb)
    try:
        # 1) casi iguales, 5 s: 0 y 1 paso de luz → 0,325 y 0,675 (mitad + 15 % de escena)
        c = [foto("a.dng", -3.0, 0.5, 100.0, e1), foto("b.dng", -2.0, 0.5, 105.0, e1)]
        mov = nivelar.igualar(c, m)
        a, b = (x[1]["Exposure2012"] for x in c)
        assert abs(a - 0.83) < 0.011 and abs(b - 0.17) < 0.011, (a, b)
        assert abs(((-2.0 + b) - (-3.0 + a)) - 0.35) < 0.02 and len(mov) == 2, (a, b, mov)
        assert c[0][1]["Temperature"] == 5500.0                      # solo la exposición
        # 2) otra escena (DINOv2 distinto), 3) a 10 min, 4) sin hora: nada
        for otra in ((e2, 105.0), (e1, 700.0), (e1, None)):
            c = [foto("a.dng", -3.0, 0.5, 100.0, e1), foto("b.dng", -2.0, 0.5, otra[1], otra[0])]
            assert nivelar.igualar(c, m) == [] and [x[1]["Exposure2012"] for x in c] == [0.5, 0.5], otra
        # 5) sin DINOv2: seguidas y con luz parecida (≤ 0,5 pasos) se acercan a la mitad; con 1 paso de luz, no
        c = [foto("a.dng", -3.0, 0.5, 100.0, None), foto("b.dng", -2.7, 0.0, 104.0, None)]
        nivelar.igualar(c, m)
        assert abs(c[0][1]["Exposure2012"] - 0.45) < 0.011 and abs(c[1][1]["Exposure2012"] - 0.05) < 0.011, c
        c = [foto("a.dng", -3.0, 0.5, 100.0, None), foto("b.dng", -2.0, 0.5, 104.0, None)]
        assert nivelar.igualar(c, m) == []
        # 5b) con piel en las dos: se compara la piel (misma piel, aunque la foto tenga 1 paso más de luz: nada);
        #     con piel en una sola: la luz de toda la foto
        c = [foto("a.dng", -3.0, 0.5, 100.0, e1), foto("b.dng", -2.0, 0.5, 105.0, e1)]
        for x in c:
            x[2][38], x[2][42] = 0.10, 0.5
        assert nivelar.igualar(c, m) == [] and [x[1]["Exposure2012"] for x in c] == [0.5, 0.5], c
        c[1][2][42] = 0.5 * 2 ** (1 / 2.2)                       # la piel de b, 1 paso más clara → se acercan
        nivelar.igualar(c, m)
        assert abs(c[0][1]["Exposure2012"] - 0.83) < 0.011 and abs(c[1][1]["Exposure2012"] - 0.17) < 0.011, c
        c = [foto("a.dng", -3.0, 0.5, 100.0, e1), foto("b.dng", -2.0, 0.5, 105.0, e1)]
        c[0][2][38], c[0][2][42] = 0.10, 0.9                     # piel solo en a: toda la foto, como en 1)
        nivelar.igualar(c, m)
        assert abs(c[0][1]["Exposure2012"] - 0.83) < 0.011, c
        # 5c) «piel» que no cuadra con la foto (madera naranja, luces de colores: 3 pasos de piel con la misma luz de
        #     foto): se usa la foto → nada; 5d) tope: 3 pasos de luz entre dos casi iguales → cada una se mueve 0,5
        c = [foto("a.dng", -3.0, 0.5, 100.0, e1), foto("b.dng", -3.0, 0.5, 105.0, e1)]
        c[0][2][38], c[0][2][42] = 0.10, 0.2
        c[1][2][38], c[1][2][42] = 0.10, 0.2 * 2 ** (3 / 2.2)
        assert nivelar.igualar(c, m) == [] and [x[1]["Exposure2012"] for x in c] == [0.5, 0.5], c
        c = [foto("a.dng", -4.0, 0.5, 100.0, e1), foto("b.dng", -1.0, 0.5, 105.0, e1)]
        nivelar.igualar(c, m)
        assert [x[1]["Exposure2012"] for x in c] == [1.0, 0.0], c
        # 6) los límites del modelo
        hi = m["targets"]["Exposure2012"]["hi"]
        c = [foto("a.dng", -9.0, hi, 100.0, e1), foto("b.dng", -2.0, hi, 101.0, e1)]
        nivelar.igualar(c, m)
        assert c[0][1]["Exposure2012"] == round(hi, 2), c[0][1]
        # 7) apagado
        os.environ["RAWFLOW_IGUALAR"] = "0"
        c = [foto("a.dng", -3.0, 0.5, 100.0, e1), foto("b.dng", -2.0, 0.5, 105.0, e1)]
        assert nivelar.igualar(c, m) == [] and c[0][1]["Exposure2012"] == 0.5
    finally:
        seleccion_win.shot_time = orig
        os.environ.pop("RAWFLOW_IGUALAR", None)


@prueba("(18-dic-2026, «dime aquí cuántas fotos puedo editar en Imagen AI y si tengo plan activo o plan de prueba») "
        "El botón de Imagen dice el plan que anotó la app de Imagen al preparar su última descarga: «prueba: 0 de "
        "2.000 fotos» (en rojo: Imagen no deja descargar), «prueba: 150 de 2.000», «plan de pago»; también de un "
        "registro .gz o del formato «trialPhotosLeft»; sin registro, «con su app» como antes",
        solo_win="la app de Imagen de Windows y su registro")
def pa50():
    import gzip
    from unittest import mock
    from PySide6.QtWidgets import QApplication
    from rawflow import imagen_win as I
    d = td.fresh("pa50") / "imagenai" / "logs"
    d.mkdir(parents=True)
    cola = ',"processType":"renderer","session_id":"x","user_id":"1"}'

    def linea(t, ev, cuerpo):
        return f'[{t}.000Z] info: {ev} {{"0":{{"projectId":"1",{cuerpo}}}{cola}\n'
    prueba0 = '"images":1044,"cost":null,"trial":{"photos_for_trial":2000,"photos_left_before_export":0,' \
              '"photos_left_after_export":0,"exceeds_trial":true}'
    pago = '"images":322,"cost":null,"trial":null'
    I._plan_cache.clear()
    assert I.plan() is None                                               # en pruebas: nunca el registro real
    with mock.patch.dict(os.environ, {"APPDATA": str(d.parent.parent)}), mock.patch.object(I, "no_apps", lambda: False):
        I._plan_cache.clear()
        assert I.plan() is None and I.plan_text(None)[0] == ""
        (d / "renderer.2026-12-17.log").write_text(linea("2026-12-17T06:48:08", "export_price_estimate", pago)
                                                   + "[2026-12-17T07:00:00.000Z] info: otra cosa {}\n", "utf-8")
        p = I.plan()
        assert p["prueba"] is False and I.plan_text(p)[0] == "plan de pago" and not I.plan_text(p)[2], p
        (d / "renderer.2026-12-18.log").write_text(
            linea("2026-12-18T18:31:19", "export_price_estimate", prueba0)
            + linea("2026-12-18T18:31:25", "unified_download_blocked_by_trial",
                    '"method":"XMP","deliverable":1044,"trial":{"photos_for_trial":2000,"photos_left_before_export":0}')
            + "[2026-12-18T18:40:00.000Z] info: editor_render_slow {}\n", "utf-8")
        p = I.plan()
        corto, larga, mal = I.plan_text(p)
        assert p["prueba"] and p["quedan"] == 0 and p["total"] == 2000, p
        assert corto == "prueba: 0 de 2.000 fotos" and mal and "PRUEBA, quedan 0 de 2.000" in larga, (corto, larga)
        assert "Editar con RawFlow" in larga and p["cuando"].utcoffset() is not None
        # el más nuevo sin nada del plan y el de antes en .gz con «trialPhotosLeft»: vale el .gz
        (d / "renderer.2026-12-18.log").unlink()
        (d / "renderer.2026-12-17.log").unlink()
        (d / "renderer.2026-12-19.log").write_text("[2026-12-19T10:00:00.000Z] info: nada {}\n", "utf-8")
        (d / "renderer.2026-12-16.log.gz").write_bytes(gzip.compress(linea(
            "2026-12-16T02:00:00", "bypass_download_requested",
            '"flow":"FOLDER","uploaded":5,"billable":5,"trialPhotosLeft":150').encode()))
        p = I.plan()
        assert p["prueba"] and p["quedan"] == 150 and p["total"] is None, p
        assert I.plan_text(p)[0] == "prueba: 150 fotos" and not I.plan_text(p)[2]
        # el botón
        app = QApplication.instance() or QApplication([])
        from rawflow import app as ra
        falso = {"prueba": True, "quedan": 0, "total": 2000, "cuando": p["cuando"]}
        with mock.patch.object(I, "available", lambda: True), \
                mock.patch.object(I, "bridge_path", lambda: Path("C:/Bridge.exe")), \
                mock.patch.object(I, "plan", lambda: falso), mock.patch.object(ra, "editor", lambda: "imagen"):
            w = ra.MainWindow()
            w._imagen_key = lambda: ""
            w._imagen_button()
            assert w.btn_imagen.text() == "Imagen AI · prueba: 0 de 2.000 fotos", w.btn_imagen.text()
            assert w.btn_imagen.property("tone") == "bad" and "PRUEBA" in w.btn_imagen.toolTip()
            falso.update(prueba=False, quedan=None, total=None)
            w._imagen_button()
            assert w.btn_imagen.text() == "Imagen AI · plan de pago" and w.btn_imagen.property("tone") == ""
            with mock.patch.object(I, "plan", lambda: None):
                w._imagen_button()
                assert w.btn_imagen.text() == "Imagen AI · con su app", w.btn_imagen.text()
            w.shutdown()
            w.close()
            w.deleteLater()
            app.processEvents()
        I._plan_cache.clear()


@prueba("(18-dic-2026, «sigue puliendo y prevenir errores») Prueba de Imagen agotada: el registro de Imagen dice que "
        "bloqueó la descarga (o que el precio se pasa de la prueba) y el paso 4 para AL MOMENTO con el motivo, sin "
        "reintentos; antes de empezar, si lo último que dijo Imagen es que no alcanza, se avisa y se ofrece «Editar "
        "con RawFlow» (o seguir con Imagen, o no empezar); con plan de pago o fotos de sobra, nada",
        solo_win="la app de Imagen de Windows y su registro")
def pa51():
    from types import SimpleNamespace
    from unittest import mock
    from PySide6.QtWidgets import QApplication
    from rawflow import imagen_win as I, pipeline as pl
    d = td.fresh("pa51")
    log = d / "renderer.2026-12-18.log"
    log.write_text("[2026-12-18T18:30:00.000Z] info: app_open {}\n", "utf-8")
    with mock.patch.object(I, "LOGS", d):
        mark = I._log_mark()
        assert I.trial_block(mark) is None
        with open(log, "a", encoding="utf-8") as h:
            h.write('[2026-12-18T18:31:19.657Z] info: export_price_estimate {"0":{"projectId":"1","images":322,'
                    '"cost":null,"trial":null}}\n')
        assert I.trial_block(mark) is None                                # de pago: el precio no se pasa
        with open(log, "a", encoding="utf-8") as h:
            h.write('[2026-12-18T18:31:20.000Z] info: export_price_estimate {"0":{"projectId":"271577","images":1044,'
                    '"cost":null,"trial":{"photos_for_trial":2000,"photos_left_before_export":0,'
                    '"photos_left_after_export":0,"exceeds_trial":true}}}\n')
        msg = I.trial_block(mark)
        assert msg and msg.startswith(I.TRIAL_ERR) and "quedan 0 de 2.000 fotos de prueba" in msg, msg
        assert "1.044" in msg and "Editar con RawFlow" in msg, msg
        mark2 = I._log_mark()
        with open(log, "a", encoding="utf-8") as h:
            h.write('[2026-12-18T18:31:25.922Z] warn: unified_download_blocked_by_trial {"0":{"method":"XMP",'
                    '"deliverable":5,"trial":{"photos_for_trial":2000,"photos_left_before_export":3}}}\n')
        assert "quedan 3 de 2.000" in I.trial_block(mark2) and "tiene 5" in I.trial_block(mark2)
    # el evento: «Imagen no deja descargar…» para sin reintentar ni apartar fotos
    p = SimpleNamespace(_stop=False, RETRIES={4: 4}, retried=set(), detail=SimpleNamespace(emit=lambda *a: None),
                        _reset_app=lambda i: (_ for _ in ()).throw(AssertionError("no debe reintentar")),
                        _salvage=lambda i, e: (_ for _ in ()).throw(AssertionError("no debe apartar")))
    llamadas = []

    def paso():
        llamadas.append(1)
        raise RuntimeError(msg + ".")
    try:
        pl.Pipeline._with_retries(p, 4, paso)
        raise AssertionError("debía parar el evento")
    except RuntimeError as e:
        assert str(e).startswith(I.TRIAL_ERR)
    assert len(llamadas) == 1
    # antes de empezar
    app = QApplication.instance() or QApplication([])
    from rawflow import app as ra
    import datetime
    cuando = datetime.datetime(2026, 12, 18, 12, 31).astimezone()
    plan = {"prueba": True, "quedan": 0, "total": 2000, "cuando": cuando}
    elegido, vistos = ["no"], []

    def falso_choose(*a, **k):
        vistos.append(a[2])
        return elegido[0]
    w = ra.MainWindow()
    w._imagen_key = lambda: ""
    cambios = []
    w._menu_editor = lambda on: cambios.append(on)
    with mock.patch.object(I, "plan", lambda: plan), mock.patch.object(ra, "editor", lambda: "imagen"), \
            mock.patch("rawflow.ux_dialogos.choose", falso_choose), mock.patch.object(ra.core, "SYSTEM", "Windows"):
        steps_off = set(w.steps_off)
        w.steps_off.discard(ra.STEP_IMG)
        try:
            assert w._imagen_trial_ok(1044) is False and "quedan 0 de 2.000" in vistos[-1] and "1.044" in vistos[-1]
            elegido[0] = "yes"
            assert w._imagen_trial_ok(1044) is True and cambios == [True]                 # → Editar con RawFlow
            elegido[0] = "extra"
            assert w._imagen_trial_ok(1044) is True and cambios == [True]                 # sigue con Imagen
            n = len(vistos)
            plan.update(quedan=1500)
            assert w._imagen_trial_ok(1044) is True and len(vistos) == n                  # alcanza: ni se pregunta
            plan.update(prueba=False, quedan=None)
            assert w._imagen_trial_ok(1044) is True and len(vistos) == n                  # de pago: nada
            plan.update(prueba=True, quedan=0)
            w.steps_off.add(ra.STEP_IMG)
            assert w._imagen_trial_ok(1044) is True and len(vistos) == n                  # paso de Imagen apagado
        finally:
            w.steps_off.clear()
            w.steps_off.update(steps_off)
    w.shutdown()
    w.close()
    w.deleteLater()
    app.processEvents()


if __name__ == "__main__":
    sys.exit(main())
