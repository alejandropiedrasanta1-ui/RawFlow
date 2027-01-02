"""La secuencia completa de RawFlow, siempre igual y en orden:

  1  Memoria → <evento>/Original            (mueve los RAW: copia, verifica y borra de la memoria)
  2  DxO PureRAW (CINEMA) → <evento>/DNGs
  3  Imagen AI → <evento>/DNGs/Imagen AI    (respaldo de lo que entrega Imagen)
  4  Retouch4me Arams (CINEMA) → <evento>/1 Original/Retouch4me (de «1 Original/Imagen AI»)

Corre en un hilo; si un paso falla, se puede reanudar desde ese paso con la misma carpeta.

Nunca dos trabajos de GPU a la vez (medido: DxO + Retouch4me juntos → Retouch4me 5× más lento y DxO 1,7×). Cada
paso cierra su programa al terminar (DxO; Imagen y Bridge; Arams si hizo falta su ventana): no quedan ventanas.

Eventos grandes (core.tanda_size): mientras DxO trabaja, cada tanda de fotos ya listas sube a Imagen (red, no GPU)
en su propio proyecto («Tanda N <evento>», carpeta «2 DNGs/Tanda N» con enlaces a los DNG). Al terminar DxO solo
queda descargar las ediciones, devolverlo todo a «2 DNGs» y exportar con Bridge de una vez; luego Retouch4me solo.
Las carpetas finales quedan igual que sin tandas.
"""
from __future__ import annotations
from rawflow import RAIZ

import os
import re
import time
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from rawflow import core, live
from rawflow.timing import Countdown, Pace, left_str


class LaneFailed(RuntimeError):
    """Falló el carril de fondo (DxO del resto o Imagen/Bridge de la tanda 2): se reintenta desde ESE paso."""

    def __init__(self, msg: str, step: int):
        super().__init__(msg)
        self.step = step

class SetupMissing(RuntimeError):
    """El programa está instalado pero le falta algo que RawFlow no puede arreglar solo (el preajuste, un plugin…):
    reintentar no sirve y omitir el paso daría un «FIN OK» sin ese paso. El evento se para con el aviso."""


# Motivos de available()/usable() por los que el paso SÍ se omite: el programa no está en este equipo o son pruebas.
# Cualquier otro motivo (falta el preajuste, plugins de máscara…) para el evento con SetupMissing.
NOT_HERE = ("solo en", "desactivado en pruebas", "no encuentro Retouch4me", "no encuentro Luminar",
            "falta r4m_worker")


def _real_apps() -> bool:
    """¿Con los programas de verdad? (las pruebas los simulan: ahí un paso sin su programa se sigue omitiendo)"""
    return os.environ.get("RAWFLOW_SIN_APPS") != "1"


def not_installed(why: str) -> bool:
    return str(why).startswith(NOT_HERE)


DXO_EXES = ("pureraw", "dxo pureraw")   # .exe de DxO PureRAW (en minúsculas): sus ventanas van minimizadas

RAW_DIR = core.RAW_SUBFOLDER          # "1 Original"
DNG_DIR = core.OUTPUT_SUBFOLDER       # «1 Original/DNGs» (4.38-4.58: «2 DNGs»)
IMAGEN_DIR = core.IMAGEN_SUBFOLDER    # «1 Original/Imagen AI» (4.15-4.37: «3 Imagen AI»)
JPEG_SIN_DIR = core.JPEG_SIN_SUBFOLDER  # «1 Original/JPEG sin Imagen», si Imagen está DESACTIVADO (doble clic en su paso)
from rawflow.core import STEP_DXO, STEP_FINAL, STEP_IMG, STEP_LUM, STEP_MINI, STEP_MOVE, STEP_PRES, STEP_RET, STEP_SEL  # noqa: E402
TOGGLEABLE = (STEP_DXO, STEP_SEL, STEP_IMG, STEP_RET, STEP_LUM, STEP_PRES, STEP_MINI)   # con doble clic (Mover, siempre)
AFTER_DXO = (STEP_IMG, STEP_RET, STEP_LUM, STEP_PRES, STEP_MINI)   # (7-dic-2026) sin DNG no hay nada que hacer en estos


def effective_off(off=()) -> set:
    """(7-dic-2026, pedido: «que DxO se pueda desactivar») Pasos apagados de verdad: con DxO apagado no hay DNG, así
    que Imagen, Retouch4me, Luminar, CineSlide y JPEGmini tampoco se hacen (sus interruptores se guardan como estaban)."""
    off = {int(i) for i in off}
    return off | set(AFTER_DXO) if STEP_DXO in off else off
FINAL_DIR = core.FINAL_SUBFOLDER      # «1 Original/Retouch4me» (con Luminar desactivado: «2 Fotos finales»)
LUM_DIR = core.LUMINAR_SUBFOLDER      # «2 Fotos finales» (luego JPEGmini las aligera en su sitio)
PRES_DIR = core.PRES_SUBFOLDER        # «3 Presentación de fotos»
PRES_THEME = "4"                      # Tema 4 · Montón de fotos
PRES_SECONDS = 3.0                    # segundos por foto (pedido 26-nov-2026; igual que cineslide_run.py)
ALBUM_DIR = core.ALBUM_SUBFOLDER      # (1-dic → 4-dic-2026) el álbum ya NO se pide (pedido: solo 3 carpetas)
ALBUM_FOTOS = 20                      # cuántas (pedido del usuario)

STEPS = [                              # (paso, la carpeta donde deja lo suyo), en el orden de STEP_*
    ("Mover", "→ Original"),
    ("DxO", "→ DNGs"),                       # (7-dic-2026) antes de la Selección IA: revela todas
    ("Selección IA", "→ Fotos buenas"),
    ("Imagen AI", "→ Imagen AI"),
    ("Retouch4me", "→ Retouch4me"),        # (4.38: dentro de «1 Original»)
    ("Luminar", "→ Fotos finales"),
    ("CineSlide", "→ Presentación"),                # (4-dic-2026: sin álbum)
    ("JPEGmini", "→ Fotos finales ligeras"),         # 4-dic-2026: las mismas fotos, reemplazadas, pesando menos
]


def deliver_dir(ev: Path, off=()) -> Path:
    """Las fotos que se entregan y con las que se hace la presentación: las de Luminar si ese paso está activo y ya
    exportó; si no, las de Retouch4me."""
    lum = Path(ev) / LUM_DIR
    if luminar_on(off) and lum.is_dir() and any(lum.glob("*.jp*g")):
        return lum
    return retouch_dir(ev, off)


def result_count(ev: Path, off=()):
    """(cuántas, «fotos finales» o «fotos buenas») de un evento terminado. (21-dic-2026) Sin DxO el evento acaba en
    la Selección IA y no hay JPEG finales: decía «Listo: 0 fotos finales» con 10 fotos buenas."""
    if STEP_DXO in set(off):
        try:                                   # (los RAW buenos; si se arrastraron DNG de DxO, esas DNG)
            n = len(core.good_raws(Path(ev))) or len(core.processed_stems(folders(Path(ev), True, off)[1]))
            return n, "fotos buenas"
        except OSError:
            return 0, "fotos buenas"
    try:
        return len(list(deliver_dir(Path(ev), off).glob("*.jp*g"))), "fotos finales"
    except OSError:
        return 0, "fotos finales"


def luminar_on(off=()) -> bool:
    """¿Este evento pasa por Luminar? (no desactivado en ⚙ › Pasos de este evento). En el Mac ese paso no existe:
    Retouch4me deja las suyas directamente en «2 Fotos finales», como con Luminar desactivado. (4-dic-2026: antes
    quedaban en «1 Original/Retouch4me» y en el Mac no había «2 Fotos finales»: lo que se entrega, escondido)."""
    # 5-dic-2026: «en Mac está instalado Luminar Neo y no lo detecta». Ahora el Mac también lo usa si lo tiene
    # (luminar_mac); sin Luminar, Retouch4me sigue entregando directo en «2 Fotos finales».
    if STEP_LUM in set(off):
        return False
    if core.SYSTEM == "Darwin":
        from rawflow import imagen_win, luminar_mac
        return not imagen_win.no_apps() and luminar_mac.app_path() is not None
    return True


def luminar_mod():
    """El Luminar de este sistema (mismas funciones: available, run, PRESET…)."""
    if core.SYSTEM == "Darwin":
        from rawflow import luminar_mac as m
    else:
        from rawflow import luminar_win as m
    return m


def imagen_type() -> str:
    """El tipo de foto de Imagen elegido en «Configurar Imagen» («Bodas» si no se eligió). (4-dic-2026) El mismo en
    el Mac: allí siempre iba «Bodas», aunque se eligiera otro."""
    from rawflow import imagen
    return str(core.user_settings().value("imagen_type", imagen.DEFAULT_TYPE))


def editor() -> str:
    """Quién edita en el paso de Imagen: «imagen» (Imagen AI, como siempre) o «rawflow» (8-dic-2026: sin Imagen,
    RawFlow pone en cada DNG los ajustes que pondría Imagen y Bridge exporta; ver nivelar.py). Se elige en
    ⚙ › Ajustes («Editar con RawFlow en vez de Imagen AI») o en «Configurar Imagen» › «Editar con»: el mismo ajuste."""
    return "rawflow" if str(core.user_settings().value("editor", "imagen")) == "rawflow" else "imagen"


def retouch_dir(ev: Path, off=()) -> Path:
    """Donde deja Retouch4me sus fotos: «1 Original/Retouch4me» si luego va Luminar; si no, directamente «2 Fotos
    finales» (pedido 27-nov-2026). Si Luminar se desactivó con el retoque ya hecho en «1 Original/Retouch4me» (y
    «2 Fotos finales» vacía), se usa esa: nunca se repiten horas de Retouch4me por eso."""
    ev = Path(ev)
    inner = ev / FINAL_DIR
    if luminar_on(off):
        return inner
    top = ev / LUM_DIR
    has = lambda d: d.is_dir() and any(q for q in d.glob("*.jp*g") if not q.name.startswith("."))   # noqa: E731
    return inner if has(inner) and not has(top) else top


def pres_name(v: Path, n: int) -> str:
    """Nombre del video en «3 Presentación de fotos»: «Presentación horizontal.mp4» / «Presentación vertical.mp4»."""
    s = v.stem.lower()                    # CineSlide añade la fecha: «Presentación_horizontal 2026-11-26 08.00»
    for k in ("horizontal", "vertical"):
        if k in s:
            return f"Presentación {k}.mp4"
    return "Presentación.mp4" if n == 1 else v.name


def presentation_current(out: Path, final: Path) -> bool:
    """¿Hay video y es posterior a TODAS las fotos finales? (si se rehízo alguna foto, el video se rehace)"""
    vids = list(out.glob("*.mp4")) if out.is_dir() else []
    names = {v.name.lower() for v in vids}
    if not {"presentación horizontal.mp4", "presentación vertical.mp4"} <= names:   # faltan los dos formatos
        return False
    if any(core.mp4_cut(v) for v in vids):        # (14-dic-2026) uno cortado a medias no vale: se rehace
        return False
    newest = max((p.stat().st_mtime for p in final.glob("*.jp*g")), default=0.0) if final.is_dir() else 0.0
    return min(v.stat().st_mtime for v in vids) >= newest - 60


def event_root(path: Path) -> Path | None:
    """Si una carpeta arrastrada es un evento de RawFlow (o una de sus carpetas), el evento; si no, None."""
    path = Path(path)
    # (14-dic-2026) también los de antes, con número («1 Original»): al seguir o revisar se renombran solos
    raws = (RAW_DIR,) + tuple(old for old, new in core.NUMBERED_DIRS if new == RAW_DIR)
    if any((path / r).is_dir() for r in raws):
        return path
    if core.is_event_dir(path.name) and (any((path.parent / r).is_dir() for r in raws)
                                         or (path.parent / DNG_DIR).is_dir()):
        return path.parent
    return None


def event_raws(ev: Path) -> list[Path]:
    """(11-dic-2026, «Proyecto nuevo») Las fotos originales de un evento (o de una carpeta que lo parece): los RAW de
    «1 Original», sueltos o ya en «Fotos buenas»/«Fotos malas»; nunca los DNG de DxO (su carpeta «DNGs») ni la basura
    de macOS («._…», «.DS_Store»)."""
    raw = Path(ev) / RAW_DIR
    dng = (Path(ev) / DNG_DIR).resolve()
    if not raw.is_dir():                   # (14-dic-2026) evento de antes, aún con «1 Original»: se lee igual
        for old, new in core.NUMBERED_DIRS:
            if new == RAW_DIR and (Path(ev) / old).is_dir():
                raw = Path(ev) / old
                dng = (raw / Path(DNG_DIR).name).resolve()
    out: list[Path] = []
    if not raw.is_dir():
        return out
    for q in sorted(raw.rglob("*")):
        try:
            if (not q.is_file() or q.name.startswith(".") or q.suffix.lower() not in core.RAW_EXTENSIONS
                    or "-DxO" in q.stem or dng in q.resolve().parents
                    or (q.parent == raw and core.is_named_dng(q))):   # (14-dic-2026) DNG de DxO ya renombrados
                continue
        except OSError:
            continue
        out.append(q)
    return out


def event_cleaned(ev: Path, off=()) -> bool:
    """(7-dic-2026) ¿Evento terminado y ya limpio? Al acabar bien se borran los RAW y los JPEG de paso (Imagen AI,
    Retouch4me…) y en «Original» quedan solo los DNG: sin esas carpetas, lo que falta no se puede medir como antes
    (se rehacía Bridge y Retouch4me). Mientras un evento trabaja, sus RAW siguen ahí hasta el final: sin RAW por hacer, con
    DNG y con fotos entregadas solo puede ser uno ya terminado. (23-dic-2026) Una mala que recuperas después deja su DNG en
    «DNGs», sin entregar (core.DONE_MARK): aún hay trabajo."""
    ev = Path(ev)
    raw = ev / RAW_DIR
    if not raw.is_dir() or (ev / IMAGEN_DIR).is_dir() or (ev / JPEG_SIN_DIR).is_dir():
        return False
    if core.good_raws(ev):                             # (las de «Fotos malas» están apartadas: no son trabajo)
        return False
    if core.delivered_finals(ev) and not core.all_delivered(ev):
        return False
    # (14-dic-2026) los DNG van sueltos en «Original» con el nombre del evento («… -7.dng»): también es terminado
    if not core.processed_stems(ev / DNG_DIR) and not core.named_dngs(ev):
        return False
    fin = deliver_dir(ev, off)
    return fin.is_dir() and any(not q.name.startswith(".") for q in fin.glob("*.jp*g"))


def resume_step(ev: Path, off=()):
    """(paso por el que seguir, qué falta) de un evento. Si está todo: (Imagen, ""): ese paso revisa foto a foto que
    todo lleve Imagen, y Retouch4me y CineSlide rehacen solo lo que no esté al día (como se arregló JUTIAPA).
    None = la carpeta no tiene fotos en «1 Original»."""
    off = set(off)
    core.migrate_event_layout(ev)                      # evento de antes de 4.15: carpetas 1-5
    core.adopt_dxo_dngs(ev)                            # (26-dic-2026) empezado con DNG ya hechos: antes de darlos por entregados
    core.adopt_delivered(ev, deliver_dir(ev, off))     # (23-dic-2026) uno terminado antes, con sus RAW devueltos a mano
    if core.delivered_finals(ev) and not new_finals(ev / FINAL_DIR, core.delivered_finals(ev)):      # (24-dic-2026: entregó en «Original/
        core.bring_finals(ev, deliver_dir(ev, off))                                                  # Retouch4me»: a «Fotos finales»)
    if core.move_job_left(ev) is not None:             # (23-dic-2026) se cortó copiando: primero, las que faltan
        return STEP_MOVE, "copiar fotos de la memoria"
    if core.all_delivered(ev):                         # (23-dic-2026) entregado, pero se cortó (la luz) antes de quitar los
        core.finish_event(ev, deliver_dir(ev, off))    # JPEG de paso y los RAW: se acaba ahora; si no, se retocaba todo
        core.clean_original(ev, deliver_dir(ev, off))  # otra vez
    core.separate_twins(ev)                            # (23-dic-2026) añadidos a uno terminado: los de otra cámara con el mismo
    movidos = core.only_new(ev, deliver_dir(ev, off))  # número, aparte; y lo ya entregado, fuera de las carpetas de trabajo
    if core.renamed_finals(ev):                        # (con el nombre de su parte: el que se quedó a medias, y la lista al día)
        from rawflow import partes
        partes.completar(ev, deliver_dir(ev, off), bool(movidos))
    core.park_bad_dngs(ev)                             # (7-dic-2026) cada DNG de DxO en su sitio (malas / recuperadas)
    raw, dngs, img, final = folders(ev, STEP_IMG not in off, off)
    goods = core.good_raws(ev)
    done = core.processed_stems(dngs)
    limpio = event_cleaned(ev, off)
    if limpio:                                         # (23-dic-2026) se cortó, o le diste a «Parar», justo antes de ponerles nombre
        from rawflow import partes
        falta = partes.pendiente(ev)
        if falta is not None and core._last_final(deliver_dir(ev, off)) <= falta:      # (ya lo tienen todas: las acabó `completar`)
            partes.pendiente(ev, quita=True)
        elif falta is not None:
            return STEP_MINI, "el nombre de las fotos finales (Maquillaje, Iglesia, Recepción)"
    if not goods and not done or limpio:               # (sin RAW por hacer ni DNG: vacía, o ya entregada; o, 7-dic-2026, terminada y limpia)
        return None
    sueltas = [q for q in goods if q.parent == raw]    # aún sin separar en buenas y malas
    from rawflow import seleccion
    separar = bool(sueltas) and STEP_SEL not in off and bool(seleccion.engine())
    if STEP_DXO in off:                                # (7-dic-2026) DxO apagado: el evento acaba en la Selección
        return STEP_DXO, ("separar las fotos buenas y malas" if separar else "")
    aparte = set(core.apartadas(ev))
    want = {q.stem.lower() for q in goods} - aparte
    if not want <= done:                               # (7-dic-2026) DxO va primero: revela todas, buenas y malas
        return STEP_DXO, "DNG"
    if separar:
        return STEP_SEL, "separar las fotos buenas y malas"
    n_dng = len([q for q in dngs.glob("*.dng") if core.dng_base(q) not in aparte])
    if len(core.jpg_stems(img)) < n_dng:
        return STEP_IMG, "JPEG"
    antes = core.delivered_finals(ev)                  # (23-dic-2026) las que ya entregó no cuentan: las de ahora van detrás
    n_fin = len(new_finals(final, antes))
    if n_fin < len(core.jpg_stems(img)):
        return STEP_RET, "fotos finales"
    if luminar_on(off):
        lum = ev / LUM_DIR
        n_lum = len(new_finals(lum, antes))
        if luminar_mod().available()[0] and n_lum < n_fin:
            return STEP_LUM, "las fotos de Luminar"
    if STEP_PRES not in off and not presentation_current(ev / PRES_DIR, deliver_dir(ev, off)):
        return STEP_PRES, "la presentación"
    if STEP_MINI not in off:
        from rawflow import jpegmini_win
        if jpegmini_win.available()[0] and jpegmini_win.pending(deliver_dir(ev, off)):
            return STEP_MINI, "JPEGmini (fotos más ligeras)"
    return STEP_IMG, ""


def new_finals(folder: Path, antes: int = 0) -> list[Path]:
    """Las fotos finales de esa carpeta que son de ESTE pase: sin las `antes` primeras (1.jpg … N.jpg), que un evento ya terminado
    entregó y no se tocan (core.delivered_finals), ni lo que tú hayas puesto ahí después (tu portada, las finales con el nombre
    del cliente): en un segundo pase solo cuentan los números nuevos y las que se llaman como un JPEG de paso."""
    if not folder.is_dir():
        return []
    out = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg") and not p.name.startswith(".")
           and not (core.final_number(p) or antes + 1) <= antes]
    if antes and any(core.final_number(p) is None for p in out):
        ev = folder.parent.parent if folder.parent.name == RAW_DIR else folder.parent
        paso = core.jpg_stems(ev / IMAGEN_DIR) | core.jpg_stems(ev / JPEG_SIN_DIR)
        out = [p for p in out if core.final_number(p) is not None or p.stem.lower() in paso]
    return out


def folders(event: Path, imagen: bool = True, off=()):
    dngs = event / DNG_DIR
    return event / RAW_DIR, dngs, event / (IMAGEN_DIR if imagen else JPEG_SIN_DIR), retouch_dir(event, off)


_SM_FLAG = core.carpeta.datos() / "stage_manager_on"


def stage_manager(on: bool):
    """Apaga (on=False) el Stage Manager mientras RawFlow trabaja, recordando que estaba encendido."""
    import subprocess
    if core.SYSTEM != "Darwin" or on:
        return
    r = subprocess.run(["defaults", "read", "com.apple.WindowManager", "GloballyEnabled"],
                       capture_output=True, text=True).stdout.strip()
    if r == "1":
        _SM_FLAG.parent.mkdir(parents=True, exist_ok=True)
        _SM_FLAG.write_text("1")
        subprocess.run(["defaults", "write", "com.apple.WindowManager", "GloballyEnabled", "-bool", "false"])
        time.sleep(1.0)


# Nunca se cierran: RawFlow, el Finder y lo que es parte de macOS.
# Al empezar un evento se cierra TODO lo demás, sin excepción (pedido del usuario): solo sigue RawFlow y lo que es
# parte de macOS. Las ventanas del Finder también se cierran.
CARD_WAIT = 90.0         # s que el paso 1 espera a que vuelva una memoria que se soltó mientras copiaba


def event_gone_text(ev_dir) -> str:
    """La carpeta del evento no se ve: su disco se desconectó, o la moviste."""
    ev = Path(ev_dir)
    if not core.disk_there(ev):
        return (f"El disco del evento ya no está ({core.disk_name(ev)}).\nConéctalo otra vez y pulsa «Reintentar»: sigue "
                "donde se quedó.")
    return (f"La carpeta «{ev.name}» ya no está en su sitio.\nSi la moviste o le cambiaste el nombre, arrástrala aquí: sigue "
            "donde se quedó.")


def move_missing_text(n: int, total: int = 0, why: str = "", carpeta: str = "") -> str:
    """(23-dic-2026) El paso 1 no puede seguir: faltan fotos y su memoria (o su carpeta) no está."""
    faltan = f"{'falta' if n == 1 else 'faltan'} {n:,}" + (f" de {total:,} fotos" if total else " foto" if n == 1 else " fotos")
    if carpeta:
        return (f"Ya no está la carpeta «{carpeta}»: {faltan}.\nDevuélvela a su sitio y pulsa «Reintentar»: copia solo las que "
                "faltan. (Si la borraste tú, «Reintentar» te deja seguir sin ellas.)")
    return ((f"{why}: {faltan}." if why else f"{faltan[0].upper()}{faltan[1:]} por copiar: su memoria no está puesta.")
            + "\nPonla y pulsa «Reintentar»: copia solo las que faltan.")


NOTA_1 = ".rawflow_paso1.json"       # en la carpeta del evento, hasta que acaba bien


def note1(ev_dir, avisos=None, sin_copiar=(0, 0)) -> dict:
    """(23-dic-2026) Lo que avisó el paso 1 («2 fotos no se pudieron leer de la memoria») se dice al FINAL; si otro paso fallaba
    antes y pulsabas «Reintentar», ya no lo decía nadie: ni la tarjeta, ni el resumen de la cola. Con `avisos`, lo guarda (vacío:
    lo olvida); sin ellos, lo lee."""
    import json
    f = Path(ev_dir) / NOTA_1
    try:
        if avisos is None:
            d = json.loads(f.read_text(encoding="utf-8"))
            return {"avisos": [str(a) for a in d["avisos"]], "sin_copiar": (int(d["sin_copiar"][0]), int(d["sin_copiar"][1]))}
        if avisos:
            f.write_text(json.dumps({"avisos": list(avisos), "sin_copiar": list(sin_copiar)}, ensure_ascii=False), encoding="utf-8")
        else:
            f.unlink(missing_ok=True)
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        pass
    return {}


def disk_full_text(raw: Path, ok: int, left: int) -> str:
    """(21-dic-2026) El aviso de disco lleno en el paso 1: dónde, cuántas ya están, que las demás siguen en la memoria
    y qué hacer."""
    import shutil
    drive = Path(raw).anchor or str(raw)
    try:
        free = f" (libre: {core.human_size(shutil.disk_usage(raw if Path(raw).exists() else drive).free)})"
    except OSError:
        free = ""
    return (f"El disco {drive} se llenó durante la copia{free}: hay {ok:,} fotos en «{RAW_DIR}» y las otras "
            f"{left:,} siguen en la memoria (no se borró ninguna de ellas, y la memoria no se expulsa).\n"
            "Libera espacio en ese disco (por ejemplo, pasa a otro disco eventos ya entregados) y pulsa «Reintentar»: "
            "sigue donde se quedó.")


def _mac_name(x: str) -> str:
    """«Spotify.exe » → «spotify»: para comparar con los nombres de las apps del Mac."""
    x = str(x).strip()
    return (x[:-4] if x.lower().endswith(".exe") else x).strip().lower()


_KEEP = {"RawFlow", "Finder", "Dock", "SystemUIServer", "Control Center", "Centro de control",
         "Notification Center", "Centro de notificaciones", "loginwindow", "WindowManager", "Python", "python3"}


def quit_other_apps(log=lambda s: None, wait: float = 12.0):
    """Cierra (como ⌘Q, sin forzar) todas las apps abiertas para que RawFlow trabaje sin interrupciones.
    Si una app pide guardar cambios o se niega a cerrar, NO se fuerza (no se pierde nada): se oculta.
    RAWFLOW_NO_CERRAR="App1,App2" añade apps que no se cierran."""
    import os
    import subprocess
    from concurrent.futures.thread import ThreadPoolExecutor   # directo: en Python 3.15 el otro es perezoso y falla
    if core.SYSTEM == "Windows":
        try:
            from rawflow import winscreen
            quiet = winscreen.QUIET[0]
        except Exception:  # noqa: BLE001
            quiet = False
        # 11-dic-2026, el usuario: «cierra procesos de Windows cuando empieces que solo quiten rendimiento; deja Google,
        # Claude y Tráiler Cinema». Antes, con el modo tranquilo, no se cerraba nada (26-nov: se había cerrado DaVinci
        # Resolve dos veces). Ahora se cierra también con él, pero: Chrome, Claude, Tráiler y su DaVinci Resolve se
        # quedan (_KEEP_WIN, _KEEP_BG_WORDS) y lo que pregunta «¿guardar?» NO se fuerza (no se pierde trabajo).
        if os.environ.get("RAWFLOW_SIN_APPS") != "1":   # pruebas: en Windows nunca se cierra nada de verdad (en el Mac
            quit_other_apps_windows(log, wait, gentle=quiet)   # las pruebas simulan osascript y sí lo recorren)
        return
    if core.SYSTEM != "Darwin":
        return
    keep = _KEEP |{x.strip() for x in os.environ.get("RAWFLOW_NO_CERRAR", "").split(",") if x.strip()}
    try:                                                 # ventanas del Finder: fuera también
        subprocess.run(["osascript", "-e", 'tell application "Finder" to close every window'],
                       capture_output=True, timeout=10)
    except subprocess.TimeoutExpired:
        pass
    out = subprocess.run(["osascript", "-e", 'tell application "System Events" to get name of every process '
                          'whose background only is false'], capture_output=True, text=True, timeout=20).stdout
    keep_l = {_mac_name(k) for k in keep}                # (21-dic-2026) «spotify» o «Spotify.exe» también dejan «Spotify»
    names = [n.strip() for n in out.strip().split(",") if n.strip() and n.strip().lower() not in keep_l]
    if not names:
        kill_orphan_helpers()
        return
    log(f"Cerrando {len(names)} {'app' if len(names) == 1 else 'apps'}: {', '.join(names)}")

    try:
        from rawflow import vm_programas as _vp
        if "UTM" in names and _vp.BUSY:                # RawFlow está instalando una máquina virtual: UTM sigue a la vista
            names.remove("UTM")
            log("UTM sigue abierto: RawFlow está instalando una máquina virtual.")
    except Exception:  # noqa: BLE001
        pass

    def q(n):
        if n == "UTM":
            stop_vms(log)                              # Windows se apaga bien (a la vez que se cierra lo demás)
        subprocess.run(["osascript", "-e", f'with timeout of 8 seconds\n tell application "{n}" to quit\nend timeout'],
                       capture_output=True, timeout=12)

    with ThreadPoolExecutor(8) as ex:
        list(ex.map(q, names))
    t0 = time.time()
    left = names
    while left and time.time() - t0 < wait:
        left = [n for n in left if subprocess.run(["pgrep", "-x", n], capture_output=True).returncode == 0]
        time.sleep(0.5)
    for n in left:                                   # pidió guardar o no quiso cerrarse: solo ocultarla
        subprocess.run(["osascript", "-e", f'tell application "System Events" to set visible of process "{n}" '
                        'to false'], capture_output=True, timeout=10)
    if left:
        log(f"No se cerraron (se ocultan, sin perder nada): {', '.join(left)}")
    kill_orphan_helpers()                            # y los ayudantes que quedaron huérfanos de otra vez


# Windows: lo que es parte de Windows (escritorio, barra de tareas, menú Inicio, búsqueda, teclado en pantalla…) no
# se cierra nunca; tampoco RawFlow ni el programa desde el que se abrió (si RawFlow se abre desde una terminal,
# cerrarla lo cerraría a él). Todo lo demás con ventana, sí (pedido del usuario: «que quede camino libre»).
_KEEP_WIN = {"explorer.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe", "searchhost.exe",
             "searchapp.exe", "textinputhost.exe", "lockapp.exe", "applicationframehost.exe", "systemsettings.exe",
             "rawflow.exe", "securityhealthsystray.exe", "ctfmon.exe", "dwm.exe", "taskmgr.exe",
             # 25-nov-2026, pedido del usuario: poder usar el navegador (en la otra pantalla) mientras el evento
             # trabaja; antes se cerraba al empezar. Si una ventana suya tapa la app que RawFlow maneja, se minimiza
             # (imagen_win.Screen._uncover), no se cierra.
             "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe"}
# En segundo plano se cierra TODO lo que no es de Windows (Adobe, telemetrías de programas, actualizadores, Claude,
# servidores locales…), salvo lo que cuida el equipo: el control de ventiladores y bombas (sin él, con la tarjeta al
# 100 % durante horas, el equipo podría calentarse) y el antivirus.
_KEEP_BG_WORDS = ("fancontrol", "fan control", "speedfan", "argus", "icue", "nzxt", "liquidctl", "aquasuite",
                  "defender", "securityhealth", "antivirus", "avast", "avg", "eset", "kaspersky", "norton", "mcafee",
                  "bitdefender", "malwarebytes", "sophos", "trend micro",
                  "claude",          # 25-nov-2026, pedido del usuario: Claude abierto para vigilar y arreglar el evento
                  # 11-dic-2026, pedido del usuario: «deja Google, Claude y Tráiler Cinema». Tráiler arma los tráilers
                  # en DaVinci Resolve: Resolve y sus ayudantes (Blackmagic) también se quedan.
                  "trailerautomatico", "trailer automatico", "tráiler", "davinci", "resolve", "blackmagic",
                  "cineslide",       # (es de RawFlow: su paso 7 la usa)
                  # (14-dic-2026, evento real «Boda - 6 dic 2026 2») la capa del controlador de NVIDIA: ventana
                  # invisible a pantalla completa que no se cierra con su X; RawFlow esperaba 12 s para nada y luego
                  # decía «siguen abiertas (preguntaban algo)». No es un programa tuyo ni gasta: se queda.
                  "nvidia overlay")


# Lo del escritorio de Windows (no son «programas tuyos» que protejan a sus hijos en background_sweep)
_SHELL_WIN = {"explorer.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe", "searchhost.exe",
              "searchapp.exe", "textinputhost.exe", "lockapp.exe", "applicationframehost.exe", "systemsettings.exe",
              "securityhealthsystray.exe", "ctfmon.exe", "dwm.exe", "taskmgr.exe"}


def windows_apps_to_close(keep_extra=()) -> dict:
    """{pid: (programa, [ventanas])} de las apps con ventana que se cerrarían (sin cerrar nada)."""
    from rawflow import winscreen as ws
    keep = _KEEP_WIN | {x.lower() for x in keep_extra}
    mine = _own_tree()                               # RawFlow y quien lo abrió (terminal, Claude Code…)
    apps: dict = {}
    for w in ws.windows():
        exe = (w.get("exe") or "").lower()
        if not exe or exe in keep or w["pid"] in mine or any(k in exe for k in _KEEP_BG_WORDS):
            continue                                 # (ventiladores y antivirus, aunque tengan ventana: nunca)
        if _under_claude(w["pid"]):
            # 4-dic-2026: una herramienta CON VENTANA que abrió Claude (p. ej. una captura de CineSlide de otra
            # sesión) se cerraba a la fuerza al empezar; las de segundo plano ya se respetaban (background_sweep)
            continue
        x, y, ww, hh = w["rect"]
        if ww < 50 or hh < 30:                       # ventanitas ocultas de servicio
            continue
        apps.setdefault(w["pid"], (w["exe"], []))[1].append(w["hwnd"])
    return apps


def _under_claude(pid: int) -> bool:
    """¿Lo abrió Claude (o algo que se queda, como el antivirus)? Sube hasta 25 padres."""
    try:
        import psutil
        p = psutil.Process(pid)
        for _ in range(25):
            p = p.parent()
            if p is None:
                return False
            low = ((p.name() or "") + " " + (p.exe() or "")).lower()
            if "claude" in low:
                return True
    except Exception:  # noqa: BLE001
        return False
    return False


def _claude_env(p) -> bool:
    """¿Es una tarea que lanzó Claude Code, aunque ya no cuelgue de él? (22-dic-2026, prueba real de 5 fotos: al empezar
    se cerraron `bash`, `gh`, `pwsh` y `python` de otras sesiones de Claude. Una tarea en segundo plano pierde a su
    padre cuando este acaba y `under_kept` ya no la reconoce, pero sigue llevando la marca CLAUDECODE en su entorno.)"""
    try:
        return bool(p.environ().get("CLAUDECODE"))
    except Exception:  # noqa: BLE001  (de otro usuario, protegido o ya cerrado)
        return False


# (22-dic-2026) Las herramientas de Git (bash, grep, tail, timeout, git…) se pasan el entorno entre ellas a su manera: desde
# fuera no se les ve la marca CLAUDECODE, y al empezar la boda de las 18:24 se cerraron cuatro de otra sesión de Claude.
_GIT_TOOL = re.compile(r"\\(?:git|portablegit|msys64|cygwin64)\\(?:usr\\bin|bin|cmd|mingw64\\bin|mingw64\\libexec\\git-core)"
                       r"\\[^\\]+\.exe$", re.IGNORECASE)


def _git_tool(exe: str) -> bool:
    """¿Es una herramienta de línea de órdenes de Git? No gastan nada (unos MB) y suelen estar a mitad de algo (un commit,
    una copia, una prueba larga): el barrido de segundo plano no las cierra, las lance quien las lance."""
    return bool(_GIT_TOOL.search((exe or "").replace("/", "\\")))


def _kill_tree(p) -> None:
    """Termina un proceso y todos sus subprocesos (si en 5 s no salen, a la fuerza)."""
    import psutil
    try:
        tree = p.children(recursive=True) + [p]
    except psutil.Error:
        return
    for q in tree:
        try:
            q.terminate()
        except psutil.Error:
            pass
    try:
        _, alive = psutil.wait_procs(tree, timeout=5)
    except psutil.Error:                  # uno no deja mirarse (acceso denegado): forzar a todos
        alive = tree
    for q in alive:
        try:
            q.kill()
        except psutil.Error:
            pass


CLOSE_GRACE = 6.0      # (4.81, mejora 54) segundos de aviso en pantalla antes de cerrar los programas de la persona


def apps_to_close_names() -> list:
    """Los programas que quit_other_apps cerraría ahora, sin cerrar nada. [] con el modo tranquilo, en las pruebas o si
    no se puede saber (entonces se cierra como siempre, sin aviso)."""
    import os
    import subprocess
    if os.environ.get("RAWFLOW_SIN_APPS") == "1":
        return []
    extra = [x.strip() for x in os.environ.get("RAWFLOW_NO_CERRAR", "").split(",") if x.strip()]
    try:
        if core.SYSTEM == "Windows":
            apps = windows_apps_to_close([x if x.lower().endswith(".exe") else x + ".exe" for x in extra])
            return sorted({exe[:-4] if exe.lower().endswith(".exe") else exe for exe, _ in apps.values()},
                          key=str.lower)
        if core.SYSTEM == "Darwin":
            keep = {k.lower() for k in _KEEP} | {_mac_name(x) for x in extra}   # (21-dic-2026) sin «.exe» ni mayúsculas
            out = subprocess.run(["osascript", "-e", 'tell application "System Events" to get name of every process '
                                  'whose background only is false'], capture_output=True, text=True, timeout=20).stdout
            return [n.strip() for n in out.strip().split(",") if n.strip() and n.strip().lower() not in keep]
    except Exception:  # noqa: BLE001
        return []
    return []


def quit_other_apps_windows(log=lambda s: None, wait: float = 12.0, keep_extra=None, gentle: bool = False) -> dict:
    """Windows: cierra TODAS las apps con ventana (primero como su X, para que las que pueden guarden solas) y luego
    termina, con sus subprocesos, las que se quedan en segundo plano o en la bandeja (Claude, Chrome, Steam…) y las
    que siguen abiertas preguntando algo («¿guardar?»): esas se FUERZAN y lo que no estuviera guardado se pierde
    (decisión del usuario, 24-nov-2026: «que cierre todo sin excepciones»). Después, todo lo de segundo plano
    (background_sweep). Devuelve {"cerradas": [...], "forzadas": [...], "fondo": [...]}.
    gentle (modo tranquilo, 11-dic-2026): la que sigue con su ventana abierta preguntando algo NO se fuerza: se queda
    abierta (va en "abiertas"), porque la persona trabaja en el otro monitor y perdería lo no guardado."""
    import os
    import psutil
    from rawflow import winscreen as ws
    if keep_extra is None:
        keep_extra = [x.strip() for x in os.environ.get("RAWFLOW_NO_CERRAR", "").split(",") if x.strip()]
        keep_extra = [x if x.lower().endswith(".exe") else x + ".exe" for x in keep_extra]
    apps = windows_apps_to_close(keep_extra)
    skipped_exes: set = set()
    if gentle:                                       # (20-dic-2026, nº 249) las que nunca se cierran con su X: sin esperar
        every = dict(apps)
        apps, saltadas = skip_stuck(apps)
        skipped_exes = {v[0] for pid, v in every.items() if pid not in apps}
        if saltadas:
            log(f"No espero a {', '.join(saltadas)}: en los últimos eventos nunca se cerró con su X (se queda abierta)")
    if not apps:                                     # ninguna con ventana: igualmente, todo lo de segundo plano
        # (21-dic-2026, revisión) las saltadas también se protegen del barrido: antes «se quedaba abierta» y el
        # barrido la terminaba a la fuerza (y lo no guardado se perdía)
        if gentle and skipped_exes:
            note_stuck(skipped_exes, set())
        return {"cerradas": [], "forzadas": [], "fondo": background_sweep(log, keep_extra,
                                                                          protected=_pids_of(skipped_exes)),
                "abiertas": sorted(skipped_exes)}
    names = sorted({exe[:-4] if exe.lower().endswith(".exe") else exe for exe, _ in apps.values()}, key=str.lower)
    log(f"Cerrando {len(names)} {'app' if len(names) == 1 else 'apps'} para que RawFlow tenga el equipo libre: "
        f"{', '.join(names)}")
    procs = {}
    for pid in apps:
        try:
            procs[pid] = psutil.Process(pid)
        except psutil.Error:
            pass
    for pid, (_, hwnds) in apps.items():
        for h in hwnds:
            ws.close_window(h)
    t0 = time.time()
    while time.time() - t0 < wait:                   # esperar a que salgan o escondan su ventana
        vivas = {w["pid"] for w in ws.windows()}
        if not any(p.is_running() and pid in vivas for pid, p in procs.items()):
            break
        time.sleep(0.5)
    vivas = {w["pid"] for w in ws.windows()}
    forzadas, cerradas, abiertas = set(), set(), set()
    for pid, p in procs.items():
        exe = apps[pid][0]
        try:
            if not p.is_running():
                cerradas.add(exe)
                continue
            if gentle and pid in vivas:                         # preguntaba algo: se queda, sin perder nada
                abiertas.add(exe)
                continue
            (forzadas if pid in vivas else cerradas).add(exe)   # con ventana todavía = preguntaba algo
            _kill_tree(p)
        except psutil.Error:
            cerradas.add(exe)
    if forzadas:
        log(f"Cerradas a la fuerza (preguntaban algo, p. ej. si guardar; lo no guardado se pierde): "
            f"{', '.join(sorted(forzadas))}")
    if abiertas:
        log(f"Siguen abiertas (no se cerraron con su X; en modo tranquilo no se fuerzan, por si tenían algo sin "
            f"guardar): {', '.join(sorted(abiertas))}")
    if gentle:
        note_stuck(abiertas | skipped_exes, cerradas | forzadas)     # (nº 249) se recuerda para el próximo evento
    fondo = background_sweep(log, keep_extra, protected=_pids_of(abiertas | skipped_exes))
    return {"cerradas": sorted(cerradas - forzadas), "forzadas": sorted(forzadas), "fondo": fondo,
            "abiertas": sorted(abiertas | skipped_exes)}


STUCK_FILE = "no_se_cierran.json"
DXO_DIALOG_RESETS = 3     # (21-dic-2026) veces seguidas que un aviso cerrado de DxO reinicia su vigilante
STUCK_AFTER = 2           # (nº 249) veces seguidas sin cerrarse con su X antes de dejar de esperarla
STUCK_RETRY = 5           # (21-dic-2026) y cada 5 eventos se le da otra oportunidad


def _stuck_path() -> Path:
    return core.carpeta.datos() / STUCK_FILE


def _stuck() -> dict:
    try:
        import json
        d = json.loads(_stuck_path().read_text(encoding="utf-8"))
        return {str(k).lower(): int(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def note_stuck(abiertas, cerradas) -> None:
    """(20-dic-2026, MEJORAS-400 nº 249) Cuántas veces SEGUIDAS cada app no se cerró con su X en modo tranquilo
    (RtkUWP, la consola de audio de Realtek: 12 s de espera en cada evento del 20-dic y siempre «siguen abiertas»).
    Si un día sí se cierra, vuelve a cero."""
    import json
    d = _stuck()
    for exe in abiertas:
        d[exe.lower()] = d.get(exe.lower(), 0) + 1
    for exe in cerradas:
        d.pop(exe.lower(), None)
    try:
        p = _stuck_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(d), encoding="utf-8")
    except OSError:
        pass


def skip_stuck(apps: dict):
    """(nº 249) Quita de `apps` ({pid: (exe, ventanas)}) las que ya no se cerraron STUCK_AFTER veces seguidas: no se
    espera por ellas (se quedan abiertas, como en modo tranquilo). → (apps, nombres saltados)."""
    d = _stuck()
    keep, skipped = {}, set()
    for pid, v in apps.items():
        n = d.get(v[0].lower(), 0)
        # (21-dic-2026, revisión) una de cada STUCK_RETRY se vuelve a esperar: si ya se cierra con su X, vuelve a
        # cero (antes, saltada para siempre: nunca más se comprobaba)
        if n >= STUCK_AFTER and (n - STUCK_AFTER) % STUCK_RETRY != STUCK_RETRY - 1:
            skipped.add(v[0][:-4] if v[0].lower().endswith(".exe") else v[0])
        else:
            keep[pid] = v
    return keep, sorted(skipped)


def _pids_of(exes) -> set:
    """PIDs (y subprocesos) de los programas `exes` que se dejaron abiertos: el barrido de fondo no los toca."""
    if not exes:
        return set()
    import psutil
    low = {e.lower() for e in exes}
    out = set()
    for p in psutil.process_iter(["pid", "name"]):
        try:
            if (p.info.get("name") or "").lower() in low:
                out.add(p.pid)
                out |= {c.pid for c in p.children(recursive=True)}
        except psutil.Error:
            continue
    return out


def _own_tree() -> set:
    """PIDs de RawFlow, de los procesos que lo abrieron (terminal, Claude Code…) y de los que RawFlow lanzó."""
    import psutil
    out = set()
    try:
        me = psutil.Process()
        out |= {c.pid for c in me.children(recursive=True)}
        p = me
        while p is not None:
            out.add(p.pid)
            p = p.parent()
    except psutil.Error:
        pass
    return out


def background_sweep(log=lambda s: None, keep_extra=(), protected=(), filtro=None) -> list[str]:
    """Termina (con sus subprocesos) todo lo que sigue corriendo en segundo plano de este usuario y NO es de Windows:
    Adobe (Creative Cloud, CoreSync, IPCBroker…), telemetrías y actualizadores de programas, Claude, Ollama, docks…
    Nunca: lo que está en la carpeta de Windows, `protected`, `_KEEP_WIN`, los ventiladores/antivirus
    (`_KEEP_BG_WORDS`) ni `keep_extra`. `filtro(proc)` (pruebas) limita a qué procesos se aplica.
    Devuelve los nombres que cerró."""
    import os
    import psutil
    sysroot = (os.environ.get("SystemRoot") or r"C:\Windows").lower().rstrip("\\") + "\\"
    keep = _KEEP_WIN | {x.lower() for x in keep_extra}
    protected = set(protected) | _own_tree()
    try:
        me = psutil.Process().username()
    except psutil.Error:
        return []
    procs = list(psutil.process_iter(["pid", "ppid", "name", "exe", "username"]))
    info = {p.pid: p.info for p in procs}

    def kept(i) -> bool:
        low = ((i.get("name") or "") + " " + (i.get("exe") or "")).lower()
        return (i.get("name") or "").lower() in keep or any(w in low for w in _KEEP_BG_WORDS)

    def under_kept(pid) -> bool:
        """¿Cuelga de algo que se queda (Claude)? Sus herramientas (node, pwsh, python, uv…) también se quedan:
        25-nov-2026, el barrido las cerraba y Claude se quedaba sin poder vigilar el evento."""
        seen = set()
        i = info.get(pid)
        while i and i.get("ppid") and i["ppid"] not in seen and len(seen) < 25:
            seen.add(i["ppid"])
            i = info.get(i["ppid"])
            # (11-dic-2026) el Explorador y lo demás del escritorio de Windows (_KEEP_WIN sin navegadores) NO cuentan
            # como «padre que se queda»: casi todo lo abre el Explorador y así el barrido no cerraba nada tuyo (Blip,
            # UGREEN NAS, Pic-Time… seguían). Solo protege colgar de Claude, Tráiler, un navegador o keep_extra.
            if i and kept(i) and (i.get("name") or "").lower() not in _SHELL_WIN:
                return True
        return False
    targets = []
    for p in procs:
        try:
            # (14-dic-2026, fallos.log del evento real «Boda - 6 dic 2026 2»: KeyError: 'exe') un proceso que se cierra
            # mientras se listan llega sin esos datos: se salta (antes rompía el barrido entero y no cerraba nada)
            exe = p.info.get("exe") or ""
            if (p.info.get("username") != me or not exe or exe.lower().startswith(sysroot) or p.pid in protected
                    or kept(p.info) or under_kept(p.pid)):
                continue
            if filtro is not None and not filtro(p):
                continue
            if _git_tool(exe) or _claude_env(p):
                continue
            targets.append(p)
        except psutil.Error:
            continue
    if not targets:
        return []
    ram = 0
    for p in targets:
        try:
            ram += p.memory_info().rss
            p.terminate()
        except psutil.Error:
            pass
    def wait(procs, timeout):
        """Como psutil.wait_procs, pero un proceso que no deja mirarse («ASUS DriverHub»: acceso denegado) cuenta
        como vivo en vez de cortar el barrido entero (24-nov-2026: la excepción mataba el hilo de cierre)."""
        t_end = time.monotonic() + timeout
        alive = list(procs)
        while alive and time.monotonic() < t_end:
            still = []
            for p in alive:
                try:
                    if p.is_running() and p.status() != psutil.STATUS_ZOMBIE:
                        still.append(p)
                except psutil.NoSuchProcess:
                    pass
                except psutil.Error:
                    still.append(p)
            alive = still
            if alive:
                time.sleep(0.2)
        return alive
    alive = wait(targets, 4)
    for p in alive:
        try:
            p.kill()
        except psutil.Error:
            pass
    alive = wait(alive, 2)
    names = sorted({(p.info.get("name") or "?") for p in targets if p not in alive}, key=str.lower)
    if names:
        log(f"Cerrados {len(targets) - len(alive)} procesos en segundo plano (≈{ram / 2**30:.1f} GB de RAM): "
            + ", ".join(n[:-4] if n.lower().endswith(".exe") else n for n in names))
    if alive:
        log("No se pudieron cerrar (protegidos por Windows o como administrador): "
            + ", ".join(sorted({p.info.get('name') or '?' for p in alive})))
    return names


LAUNCH_CLOSE = ("UTM","ImagenAI", "Retouch4me Arams", "PureRAWv6", "DxO PureRAW 6", "CineSlide")


def close_on_launch(log=lambda s: None, running=None, quit_=None, stop=None) -> list:
    """Al ABRIR RawFlow, todo empieza cerrado: UTM (con Windows apagado BIEN antes) y los programas del proceso
    (DxO, Imagen, Bridge, Retouch4me, CineSlide) que quedaran abiertos de antes se cierran, y sus ayudantes huérfanos.
    UTM solo se queda si RawFlow está instalando una máquina virtual. Tus demás apps no se tocan al abrir: se cierran
    al pulsar Empezar. RAWFLOW_NO_CERRAR="UTM,…" las respeta (pruebas). Devuelve lo que pidió cerrar."""
    import os
    import subprocess
    if core.SYSTEM != "Darwin":
        return []
    keep = {x.strip() for x in os.environ.get("RAWFLOW_NO_CERRAR", "").split(",") if x.strip()}
    running = running or (lambda n: subprocess.run(["pgrep", "-x", n], capture_output=True).returncode == 0)
    quit_ = quit_ or (lambda names: quit_apps(names, wait=12))
    stop = stop or stop_vms
    names = [n for n in list(LAUNCH_CLOSE) + _bridge_names() if n not in keep and running(n)]
    try:
        from rawflow import vm_programas as _vp
        if "UTM" in names and _vp.BUSY:
            names.remove("UTM")
    except Exception:  # noqa: BLE001
        pass
    if names:
        log(f"Al abrir RawFlow se cierra lo que quedó abierto: {', '.join(names)}")
        if "UTM" in names:
            stop(log)                                 # Windows se apaga bien antes de cerrar UTM
        quit_(names)
    try:
        kill_orphan_helpers()
    except Exception:  # noqa: BLE001
        pass
    return names


VM_STOP_WAIT = 20.0      # s que se espera a que Windows se apague bien antes de apagarlo del todo


def stop_vms(log=lambda s: None, wait: float = 0.0) -> bool:
    """Antes de cerrar UTM: las máquinas virtuales encendidas (Windows usa 4 núcleos y 8 GB) se apagan BIEN, como con
    el botón de encendido; la que a los `wait` s siga encendida se apaga del todo (UTM la cortaría igual al cerrarse).
    Si RawFlow está instalando una máquina virtual (vm_programas.BUSY), no se toca nada y devuelve False."""
    import subprocess
    try:
        from rawflow import vm_programas as vp
    except Exception:  # noqa: BLE001
        return True
    if vp.BUSY:
        log("UTM sigue abierto: RawFlow está instalando una máquina virtual.")
        return False
    try:
        on = [u for u, st, _ in vp.utm_rows() if st == "started"]
    except Exception:  # noqa: BLE001
        return True
    if not on:
        return True
    wait = wait or VM_STOP_WAIT
    log(core.segun(len(on), "Apagando {n} [máquina virtual|máquinas virtuales] para dejar el Mac entero a RawFlow…"))
    for u in on:
        subprocess.Popen([vp.UTMCTL, "stop", u, "--request"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = time.time()
    while time.time() - t0 < wait:
        time.sleep(1)
        try:
            on = [u for u, st, _ in vp.utm_rows() if st == "started" and u in on]
        except Exception:  # noqa: BLE001
            break
        if not on:
            return True
    for u in on:                                     # no se apagó a tiempo: del todo
        subprocess.run([vp.UTMCTL, "stop", u], capture_output=True, timeout=30)
    return True


_HELPER_APPS = ("com.dxo-labs.PureRAWv6.standalone", "ImagenAI", "com.adobe.bridge", "com.retouch4me.arams")


def _pureraw_started(since: float) -> bool:
    """(7-dic-2026) ¿PureRAW (Windows) escribió «Start processing» en su registro después de `since` (time.time())?
    Sus líneas empiezan con la hora en segundos («1796693421.994 [2360] INFO … Start processing:»). Si no se puede
    leer, se da por empezado (no se mira la pantalla a ciegas)."""
    import re as _re
    f = Path(os.environ.get("LOCALAPPDATA", "")) / "DxO_Labs" / "DxO PureRAW 6" / "Logs" / "PureRAWv6.txt"
    try:
        with open(f, "rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 400_000))
            text = fh.read().decode("utf-8", "replace")
    except OSError:
        return True
    for m in _re.finditer(r"^(\d{9,11}\.\d+) \[\d+\] \w+ \S+ <> - CAuxiliaryOptimizationOperator::\S+: Start processing",
                          text, _re.M):
        if float(m.group(1)) >= since:
            return True
    return False


DXO_IDLE_AFTER = 90.0        # s sin el primer DNG antes de mirar si DxO está parado
DXO_OPEN_MAX = 150.0         # s que se espera a que PureRAW aparezca abierto la primera vez (macOS lo revisa)
DXO_IDLE_WINDOW = 45.0       # s seguidos sin procesador ni disco = parado


# (15-dic-2026, mejora 611) Programas que se caen con su ventana de error. Un programa caído con el aviso de Windows
# («… dejó de funcionar», el WerFault) o con su propio «informe de errores» sigue vivo y congelado hasta que alguien
# cierra el aviso: el paso esperaba a que venciera su tiempo sin avance (minutos) antes de reintentar. Ahora el vigía
# del evento lo ve en segundos, cierra el aviso y el programa, y el reintento lo abre limpio. Solo los del paso activo.
CRASH_WATCH = {STEP_DXO: ("pureraw",), STEP_IMG: ("imagenai", "bridge"), STEP_RET: ("retouch4me",),
               STEP_LUM: ("luminar neo",), STEP_MINI: ("jpegmini",)}
CRASH_TITLES = ("informe de errores", "error report", "crash report", "rapport d'erreur", "fehlerbericht",
                "dejó de funcionar", "dejo de funcionar", "has stopped working", "ha dejado de funcionar")
CRASH_EVERY = 8.0                                  # s entre vistazos


def crashed_programs(procs, wer_cmdlines, wins, keys) -> list[tuple]:
    """Los programas del paso que se cayeron: [(pid, nombre, por qué)]. `procs` = [(pid, nombre)], `wer_cmdlines` =
    líneas de comando de los WerFault.exe (el aviso de Windows lleva «-p <pid>» del caído), `wins` = [(pid, título)]
    de las ventanas visibles. Función pura (se prueba sin programas)."""
    import re
    mine = {pid: name for pid, name in procs if any(k in (name or "").lower() for k in keys)}
    out, seen = [], set()
    for cl in wer_cmdlines:
        m = re.search(r"(?:^|\s)-p\s+(\d+)", cl or "")
        if m and int(m.group(1)) in mine and int(m.group(1)) not in seen:
            pid = int(m.group(1))
            seen.add(pid)
            out.append((pid, mine[pid], "aviso de Windows: dejó de funcionar"))
    for pid, title in wins:
        t = (title or "").lower()
        if pid in mine and pid not in seen and any(k in t for k in CRASH_TITLES):
            seen.add(pid)
            out.append((pid, mine[pid], f"su ventana «{title.strip()[:60]}»"))
    return out


def _crash_scan(keys) -> list[tuple]:
    """Vistazo de verdad (Windows): procesos, avisos de WerFault y ventanas visibles."""
    import psutil
    procs, wer = [], []
    for p in psutil.process_iter(["pid", "name"]):
        n = (p.info.get("name") or "")
        if n.lower() == "werfault.exe":
            try:
                wer.append(" ".join(p.cmdline()))
            except Exception:  # noqa: BLE001
                pass
        else:
            procs.append((p.info["pid"], n))
    wins = []
    if any(any(k in (n or "").lower() for k in keys) for _, n in procs):
        try:
            from rawflow import winscreen as ws
            wins = [(w["pid"], w["title"]) for w in ws.windows()]
        except Exception:  # noqa: BLE001
            wins = []
    return crashed_programs(procs, wer, wins, keys)


def _crash_kill(pid: int, wer_too: bool = True) -> None:
    """Cierra el programa caído y su aviso de Windows."""
    import psutil
    if wer_too:
        for p in psutil.process_iter(["name"]):
            try:
                if (p.info.get("name") or "").lower() == "werfault.exe" and f"-p {pid}" in " ".join(p.cmdline()):
                    p.kill()
            except Exception:  # noqa: BLE001
                pass
    try:
        psutil.Process(pid).kill()
    except Exception:  # noqa: BLE001
        pass


def _dxo_usage() -> float | None:
    """Trabajo hecho por DxO hasta ahora: segundos de procesador + MB leídos/escritos (None: no se puede medir)."""
    try:
        import psutil
    except Exception:  # noqa: BLE001
        return None
    tot, found = 0.0, False
    for p in psutil.process_iter(["name"]):
        if not any(k in (p.info.get("name") or "").lower() for k in DXO_EXES):
            continue
        try:
            c = p.cpu_times()
            io = p.io_counters()
            tot += c.user + c.system + (io.read_bytes + io.write_bytes + getattr(io, "other_bytes", 0)) / 1e6
            found = True
        except Exception:  # noqa: BLE001
            pass
    return tot if found else None


def _dxo_idle(clk: dict, now: float, usage=None) -> bool:
    """¿DxO lleva DXO_IDLE_WINDOW s sin hacer nada (menos de 2 entre segundos de procesador y MB de disco)? Guarda muestras en `clk`."""
    samples = clk.setdefault("usage", [])
    if usage is None and samples and now - samples[-1][0] < 3:      # mirar los procesos cada 3 s basta
        return clk.get("idle", False)
    u = _dxo_usage() if usage is None else usage
    if u is None:
        return False
    samples.append((now, u))
    while len(samples) > 2 and now - samples[1][0] >= DXO_IDLE_WINDOW:
        samples.pop(0)
    t_old, u_old = samples[0]
    clk["idle"] = now - t_old >= DXO_IDLE_WINDOW and u - u_old < 2.0
    return clk["idle"]


PREP_LUMINAR_EARLY = False    # (10-dic-2026) abrir Luminar mientras Retouch4me acaba lo colgaba: ver _maybe_prep_luminar
BOOST_EXES = ("pureraw", "imagenai", "adobe bridge", "luminar neo", "retouch4me", "cineslide", "jpegmini")
BOOST_EVERY = 4.0
BOOST_CLASS = 0x80          # HIGH_PRIORITY_CLASS de Windows (antes ABOVE_NORMAL, 0x8000)


def boost_apps(end, every: float = BOOST_EVERY) -> set:
    """Windows, mientras dura el evento: DxO, Imagen, Bridge, Retouch4me, Luminar, CineSlide y JPEGmini con prioridad
    ALTA (11-dic-2026; antes «por encima de lo normal»). La persona sigue usando el equipo (Chrome, DaVinci…) y, a la par, Windows repartía el
    procesador a medias: Bridge exportando (todo procesador) iba más lento en cuanto había otra cosa abierta. Con
    esto los programas del evento van primero; lo de la persona sigue fluido (el ratón, el teclado y las ventanas
    tienen su propio empuje en Windows). Al acabar, los que sigan abiertos vuelven a «normal»."""
    try:
        import psutil
    except Exception:  # noqa: BLE001
        return set()
    seen = {}
    while True:
        try:
            for p in psutil.process_iter(["pid", "name"]):
                n = (p.info.get("name") or "").lower()
                if p.info["pid"] in seen or not any(k in n for k in BOOST_EXES):
                    continue
                try:
                    # (11-dic-2026, el usuario: «prioridad alta los procesos que están en marcha») ALTA, ya no «por
                    # encima de lo normal» (también sube a los que dejó así un RawFlow anterior)
                    if p.nice() in (psutil.NORMAL_PRIORITY_CLASS, psutil.ABOVE_NORMAL_PRIORITY_CLASS):
                        p.nice(BOOST_CLASS)
                        seen[p.info["pid"]] = p
                    else:
                        seen[p.info["pid"]] = None        # ya iba con otra prioridad: no se toca
                except Exception:  # noqa: BLE001
                    seen[p.info["pid"]] = None
        except Exception:  # noqa: BLE001
            pass
        try:                                              # (9-dic-2026) y todas al monitor izquierdo, sin excepción
            from rawflow import winscreen
            winscreen.keep_apps_on_work(BOOST_EXES)
        except Exception:  # noqa: BLE001
            pass
        if end.wait(every):
            break
    for p in seen.values():
        if p is not None:
            try:
                if p.is_running() and p.nice() == BOOST_CLASS:
                    p.nice(psutil.NORMAL_PRIORITY_CLASS)
            except Exception:  # noqa: BLE001
                pass
    return set(seen)


def full_speed():
    """Todo al 100 % mientras dura el evento: el Mac no se duerme ni baja el ritmo, y macOS no frena
    (App Nap) a DxO, Imagen, Bridge y Retouch4me aunque estén tapados por la pantalla de RawFlow."""
    import os
    import subprocess
    if core.SYSTEM == "Windows":
        # 26-nov-2026 (evento «26 nov 2026», 211 fotos): la pantalla se apagó sola a los 15 min sin tocar nada; con el
        # monitor apagado Windows ya no dibuja las ventanas y Luminar salía EN BLANCO en las capturas: el paso 6 se
        # perdió. Mientras dura el evento, ni la pantalla se apaga ni el equipo se suspende (lo de siempre vuelve
        # al acabar). Va en el hilo del evento: se quita en ese mismo hilo (terminate()).
        import ctypes

        class _Awake:
            def __init__(self):
                ok = ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001 | 0x00000002)
                self.ok = bool(ok)
                import threading
                self._end = threading.Event()
                threading.Thread(target=boost_apps, args=(self._end,), daemon=True).start()

            def terminate(self):
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)      # ES_CONTINUOUS: como estaba
                self._end.set()
        try:
            return _Awake()
        except Exception:  # noqa: BLE001
            return None
    if core.SYSTEM != "Darwin":
        return
    for b in _HELPER_APPS:
        subprocess.run(["defaults", "write", b, "NSAppSleepDisabled", "-bool", "YES"], capture_output=True)
    # sin reposo del sistema, la pantalla ni el disco, mientras RawFlow siga abierta
    return subprocess.Popen(["caffeinate", "-dimsu", "-w", str(os.getpid())])


def prelaunch(*apps: str):
    """Abre apps en segundo plano (sin ponerlas delante) para que ya estén listas cuando toque su paso."""
    import subprocess
    if core.SYSTEM != "Darwin":
        return
    for a in apps:
        subprocess.Popen(["open", "-g", "-a", a], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _bridge_and_arams():
    apps = sorted(str(p) for p in Path("/Applications").glob("Adobe Bridge*/Adobe Bridge*.app"))[-1:] or [""]
    if Path("/Applications/Retouch4me Arams.app").exists():
        apps.append("/Applications/Retouch4me Arams.app")
    return apps


def _bridge_names() -> list:
    return [Path(p).stem for p in Path("/Applications").glob("Adobe Bridge*/Adobe Bridge*.app")]


def quit_apps(names, wait: float = 10.0):
    """Cierra esas apps como ⌘Q (sin forzar: si una pide algo, se queda abierta y se cierra al final)."""
    import subprocess
    if core.SYSTEM != "Darwin":
        return
    for n in names:
        try:
            subprocess.run(["osascript", "-e", f'if application "{n}" is running then tell application "{n}" to quit'],
                           capture_output=True, timeout=wait)
        except subprocess.TimeoutExpired:
            pass


_ORPHAN_BUNDLES = ("/Applications/ImagenAI.app/", "/Applications/Retouch4me Arams.app/")


def kill_orphan_helpers() -> int:
    """Procesos de ayuda de Imagen y Retouch4me (imagent, crashpad, motores…) que quedaron huérfanos al cerrarse su
    app (sobre todo si hubo que forzarla): con la app ya cerrada no hacen nada y se quedaban abiertos días.
    Solo los huérfanos (padre = launchd) y nunca el ejecutable principal de la app. Devuelve cuántos cerró."""
    import signal
    import subprocess
    if core.SYSTEM != "Darwin":
        return 0
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid=,command="], capture_output=True, text=True,
                             timeout=10).stdout
    except Exception:  # noqa: BLE001
        return 0
    rows = [ln.split(None, 2) for ln in out.splitlines() if len(ln.split(None, 2)) == 3]
    n = 0
    for bundle in _ORPHAN_BUNDLES:
        if any(cmd.startswith(bundle + "Contents/MacOS/") for _, _, cmd in rows):
            continue                            # la app sigue abierta: sus ayudantes son suyos
        for pid, ppid, cmd in rows:
            if ppid == "1" and cmd.startswith(bundle):
                try:
                    os.kill(int(pid), signal.SIGTERM)
                    n += 1
                except (OSError, ValueError):
                    pass
    return n


def _engine_ok() -> bool:
    """¿El paso 4 puede ir por el motor directo de Retouch4me (sin la ventana de Arams)?"""
    if core.SYSTEM not in ("Darwin", "Windows"):
        return False
    try:
        from rawflow import retouch_engine
        return retouch_engine.usable()[0]
    except Exception:  # noqa: BLE001
        return False


def _running(*names) -> bool:
    import subprocess
    if core.SYSTEM == "Windows":                     # tasklist: «PureRAW» → PureRAW*.exe
        try:
            out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, **core.TEXT,
                                 timeout=15, creationflags=0x08000000).stdout.lower()
        except Exception:  # noqa: BLE001
            return True                              # sin poder mirar: no cortar el paso por error
        return any(n.lower().split()[0] in out for n in names)
    if core.SYSTEM != "Darwin":
        return True
    if any(subprocess.run(["pgrep", "-x", n], capture_output=True).returncode == 0 for n in names):
        return True
    # (5.03, el Mac del 10-dic-2026: «DxO se cerró (0 de 760)» tres veces) si PureRAW cambia el nombre de su programa
    # al actualizarse, por el nombre exacto no se ve aunque esté trabajando: se mira también por su ruta (…PureRAW….app)
    if any("pureraw" in n.lower() for n in names):
        try:
            return subprocess.run(["pgrep", "-if", r"PureRAW[^/]*\.app/Contents/MacOS/"], capture_output=True,
                                  timeout=10).returncode == 0
        except Exception:  # noqa: BLE001
            return True
    return False


def _dxo_closed_why(since: float) -> str:
    """(5.03) Por qué se cerró DxO, si macOS lo sabe (un informe de cierre de PureRAW posterior a `since`, time.time())."""
    if core.SYSTEM != "Darwin":
        return ""
    try:
        from rawflow import informe
        base = Path.home() / "Library/Logs/DiagnosticReports"
        for p in sorted([*base.glob("*PureRAW*"), *base.glob("DxO*")], key=lambda q: q.stat().st_mtime, reverse=True):
            if p.stat().st_mtime >= since:
                i = informe._ips(p)
                return f"macOS dice que se cayó: {i.get('motivo', '?')[:160]}" if i else ""
            break
    except Exception:  # noqa: BLE001
        pass
    return ""


RAM_MIN_GB = 8.0          # (nº 276) DeepPRIME XD3 con menos memoria libre que esto pagina a disco


def ram_warning(free_bytes: int = None) -> str:
    """(20-dic-2026, MEJORAS-400 nº 276) «⚠» si quedan menos de RAM_MIN_GB libres antes de DxO (DaVinci, Chrome con
    muchas pestañas, otra app pesada): el paso sigue, pero conviene cerrar algo. "" si hay de sobra o no se sabe."""
    if free_bytes is None:
        try:
            import psutil
            free_bytes = psutil.virtual_memory().available
        except Exception:  # noqa: BLE001
            return ""
    gb = free_bytes / 1024 ** 3
    if gb >= RAM_MIN_GB:
        return ""
    return (f"⚠ Solo quedan {gb:.1f} GB de memoria libre antes de DxO (conviene {RAM_MIN_GB:.0f} o más): cierra lo que "
            "no uses para que no vaya lento.")


def _device_of(path):
    """El disco (volumen) donde está `path` o, si aún no existe, la carpeta más cercana que sí. None si no se sabe."""
    p = Path(path)
    try:
        while not p.exists() and p.parent != p:
            p = p.parent
        return os.stat(p).st_dev
    except OSError:
        return None


def _bytes(paths) -> int:
    """Lo que pesan esos archivos (los que ya no estén cuentan 0)."""
    n = 0
    for p in paths:
        try:
            n += os.path.getsize(p)
        except OSError:
            pass
    return n


def restore_stage_manager():
    """Vuelve a encender el Stage Manager si RawFlow lo apagó (también tras un cierre inesperado)."""
    import subprocess
    if core.SYSTEM == "Darwin" and _SM_FLAG.exists():
        subprocess.run(["defaults", "write", "com.apple.WindowManager", "GloballyEnabled", "-bool", "true"])
        _SM_FLAG.unlink(missing_ok=True)


def _rename(src: Path, dst: Path, tries: int = 6):
    """Renombrar aguantando un bloqueo pasajero de Windows (el antivirus o las miniaturas del Explorador tienen el
    archivo recién escrito abierto un instante): unos reintentos cortos antes de darlo por fallido."""
    for k in range(tries):
        try:
            src.rename(dst)
            return
        except PermissionError:
            if k == tries - 1 or core.SYSTEM != "Windows":
                raise
            time.sleep(0.4)


class Pipeline(QThread):
    step = Signal(int, str)            # índice, "run" | "done" | "skip" | "error"
    status = Signal(str)
    detail = Signal(str)
    progress = Signal(float)           # 0..1 del paso actual; <0 = indeterminado
    finished_all = Signal(str, str)    # carpeta del evento, error ("" si todo bien)
    ejected = Signal(str)              # JSON [{name, disk}] de las memorias soltadas (para el aviso hasta sacarlas)
    check = Signal(int, str, str, str)  # paso (5 = revisión final), "ok" | "warn" | "off", lo comprobado, corto
    review = Signal(str)               # 29-nov-2026: carpeta del evento → ventana «Fotos malas» para revisar lo apartado
    closing_soon = Signal(str)         # (4.81, mejora 54) «Chrome, Word»: se cierran en CLOSE_GRACE s (salvo «No cerrar»)

    def __init__(self, event: Path, files: list[core.RawFile], dxo_path: str, preset: str,
                 eject: list[str], start: int = 0, parent=None, off=(), copy_roots=()):
        super().__init__(parent)
        self.ev_dir, self.files, self.dxo_path, self.preset = event, files, dxo_path, preset
        self.eject, self.start_at = eject, start
        self.copy_roots = set(copy_roots)   # carpetas arrastradas de OTRO disco: se copian (el original se queda)
        self.off = effective_off(int(i) for i in off if int(i) in TOGGLEABLE)   # pasos desactivados (doble clic)
        self._stop = False
        self.summary: dict = {}
        self.retried: set = set()
        self.no_learn: set = set()      # pasos cuyo tiempo no es «normal» (por tandas): no se aprenden
        self.work: dict = {}            # paso → (fotos, bytes) que hizo DE VERDAD esta vez (al reanudar, solo lo que
        #                                 faltaba): con eso se aprende su tiempo, no con el total del evento
        self._quitter = None            # hilo que cierra las demás apps al empezar (lo arranca run())
        self.keep_apps = False          # (4.81) «No cerrar» del aviso: esta vez no se cierra ningún programa
        self._archiver = None           # (compatibilidad) archivado en segundo plano
        self._preps = {}                # «abrir antes» (27-nov-2026): nombre → [hilo, resultado, error]
        self._to_archive: list[str] = []        # proyectos de Imagen ya descargados, para archivar
        import threading
        self.review_done = threading.Event()    # la ventana de revisión de «Fotos malas» se cerró (o siguió sola)
        self.review_ui = False                  # True = hay una ventana conectada a «review» (la app)

    def stop(self):
        self._stop = True

    def _join_archiver(self, timeout: float = 90.0):
        """Espera a que termine de archivar el proyecto en Imagen (usa la pantalla): antes de usar la pantalla
        para otra cosa, de cerrar las apps o de limpiar las marcas del evento."""
        t = self._archiver
        if t is not None and t.is_alive():
            t.join(timeout)
        self._archiver = None

    def _quit_others(self):
        """(4.81, mejora 54) Antes de cerrar los programas de la persona: CLOSE_GRACE s de aviso en la pantalla de
        proceso, con «No cerrar» (keep_apps). Mientras, el paso 1 ya va copiando la memoria."""
        names = apps_to_close_names()
        if names:
            self.closing_soon.emit(", ".join(names))
            t0 = time.monotonic()
            while time.monotonic() - t0 < CLOSE_GRACE and not self.keep_apps and not self._stop:
                time.sleep(0.2)
            if self.keep_apps:
                self.detail.emit(f"Tus programas siguen abiertos ({', '.join(names)}): pediste no cerrarlos.")
                return
            if self._stop:
                return
        quit_other_apps(self.detail.emit)

    def stopped(self) -> bool:
        return self._stop

    # ---- abrir antes (27-nov-2026, «más rápido»): mientras un paso termina, se ABRE y PREPARA el programa del
    # siguiente (Imagen, Luminar) sin tocar ninguna foto. El orden de los pasos no cambia: el siguiente paso espera a
    # que la preparación acabe (nunca dos hilos manejando la misma app) y, si falló, lo hace todo como siempre.
    def _prep(self, name: str, fn) -> None:
        """Arranca `fn()` en segundo plano una sola vez por evento."""
        if name in self._preps or self._stop:
            return
        import threading
        box = [None, None, None]

        def go():
            try:
                box[1] = fn()
            except Exception as e:  # noqa: BLE001
                box[2] = e
        box[0] = threading.Thread(target=go, daemon=True, name=f"abrir-antes-{name}")
        self._preps[name] = box
        box[0].start()

    def _prep_result(self, name: str, timeout: float = 240):
        """Espera a que acabe la preparación `name` y devuelve su resultado (None si no hubo o falló)."""
        box = self._preps.pop(name, None)
        if not box:
            return None
        t0 = time.monotonic()
        while box[0].is_alive() and time.monotonic() - t0 < timeout:
            box[0].join(0.5)
            if self._stop:
                break
        if box[0].is_alive() or box[2] is not None:
            if box[2] is not None and str(box[2]) != "Cancelado.":
                self.detail.emit(f"   (preparar {name} antes no salió: {core.error_text(box[2], 90)}; "
                                 "se hace en su paso)")
            return None
        return box[1]

    def _drop_preps(self) -> None:
        """Evento acabado o parado con preparaciones sin usar: Luminar se cierra (no se queda abierto de más)."""
        names = list(self._preps)
        for name in names:
            self._prep_result(name, timeout=60)
        if "luminar" in names:
            try:
                from rawflow import imagen_win, luminar_win
                if not imagen_win.no_apps():
                    imagen_win.close_app(luminar_win.EXE, wait=20)
            except Exception:  # noqa: BLE001
                pass

    def _maybe_prep_imagen(self, done: int, total: int) -> None:
        """DxO con ≤ 15 fotos por hacer: la app de Imagen se abre y se deja en su lista de proyectos (sin crear ni
        subir nada: el proyecto se crea en el paso 4, con TODOS los DNG ya hechos)."""
        if "imagen-hecho" in self.__dict__ or total - done > 15 or STEP_IMG in self.off or editor() == "rawflow":
            return
        self.__dict__["imagen-hecho"] = True
        if core.SYSTEM != "Windows" or not _real_apps():
            return
        from rawflow import imagen, imagen_win
        if imagen.get_api_key() or not imagen_win.available() or not imagen_win.bridge_path():
            return
        self._prep("imagen", lambda: imagen_win.warm_up(self.detail.emit, self.stopped))

    def _maybe_prep_luminar(self, frac: float, total: int) -> None:
        """Retouch4me (motor sin ventana) con ≤ 12 fotos por hacer: Luminar se abre con su catálogo nuevo.
        10-dic-2026: APAGADO en Windows. Las 2 veces que Luminar se colgó con la ventana en blanco («XV años» 18:18 y
        «Boda - 9 dic 2026» 07:40) fue el abierto así, con Retouch4me aún usando la tarjeta gráfica; el abierto en su
        paso, ya sin Retouch4me, abrió en 13 s. Ganaba ~30 s; costó el evento parado dos veces."""
        if PREP_LUMINAR_EARLY is False:
            return
        if "luminar" in self._preps or "luminar-hecho" in self.__dict__ or frac < 0 or total <= 0:
            return
        if (1 - frac) * total > 12 or STEP_LUM in self.off or core.SYSTEM != "Windows" or not _real_apps():
            return
        from rawflow import luminar_win
        if not luminar_win.available()[0]:
            return
        self.__dict__["luminar-hecho"] = True
        self._prep("luminar", lambda: luminar_win.prepare(self.ev_dir, self.detail.emit, self.stopped))

    # ------------------------------------------------------------------
    def run(self):
        awake = full_speed()
        import threading
        # cerrar TODAS las demás apps, siempre: al empezar y al reintentar desde cualquier paso (Retouch4me y CineSlide
        # también necesitan el Mac entero); mientras, el paso 1 ya va copiando la memoria
        self._quitter = threading.Thread(target=self._quit_others, daemon=True)
        self._quitter.start()
        stage_manager(False)            # con el Stage Manager, macOS esconde y recoloca las apps que RawFlow maneja
        try:
            from rawflow import cpu_limite    # (4.65, mejora 2) ¿la BIOS frena la CPU con carga sostenida?
            self._cpu_watch = cpu_limite.Watch().start()
        except Exception:  # noqa: BLE001
            self._cpu_watch = None
        core.event_mark(self.ev_dir)    # (5.25) «evento en marcha»: que otros programas no cierren DxO, Retouch4me…
        try:
            self._run_steps()
        finally:
            core.event_unmark()
            self._cpu_note()
            self._drop_preps()
            restore_stage_manager()
            if core.SYSTEM == "Darwin":
                from rawflow.imagen_ui import restore_clipboard
                restore_clipboard()
            if awake:
                awake.terminate()

    def _cpu_note(self):
        """(4.65) Para la medida de la CPU y, si la BIOS la frena, lo dice una vez (registro y resumen)."""
        w, self._cpu_watch = getattr(self, "_cpu_watch", None), None
        if w is None:
            return
        try:
            hint = w.stop()
        except Exception:  # noqa: BLE001
            hint = ""
        if hint:
            self.detail.emit(hint)
            self.summary["cpu_limite"] = hint

    def _run_steps(self):
        i = self.start_at
        try:
            import shutil as _sh
            for d in Path(self.ev_dir).glob(".presentacion-fotos-*"):      # (de un corte a mitad del video: sus enlaces no dejaban
                _sh.rmtree(d, ignore_errors=True)                         # trabajar a JPEGmini)
            movidas = core.migrate_event_layout(self.ev_dir)       # evento de antes de 4.15: carpetas 1-5
            if movidas:
                self.detail.emit("Carpetas en el orden de los pasos: " + ", ".join(movidas))
            if core.adopt_dxo_dngs(self.ev_dir):                   # (26-dic-2026) se paró con DNG ya hechos en «Original»
                self.detail.emit(f"DNG que ya venían revelados por DxO: pasan a «{DNG_DIR}».")
            core.adopt_delivered(self.ev_dir, deliver_dir(self.ev_dir, getattr(self, "off", ())))
            self._had = core.delivered_finals(self.ev_dir)      # (las que ya entregó antes de este pase)
            if self._had and not new_finals(self.ev_dir / FINAL_DIR, self._had):      # (las entregó en «Original/Retouch4me»: a su sitio)
                core.bring_finals(self.ev_dir, deliver_dir(self.ev_dir, getattr(self, "off", ())))
            if not getattr(self, "files", None) and core.all_delivered(self.ev_dir):      # (se cortó antes de limpiar)
                core.finish_event(self.ev_dir, deliver_dir(self.ev_dir, getattr(self, "off", ())))
                core.clean_original(self.ev_dir, deliver_dir(self.ev_dir, getattr(self, "off", ())))
            core.separate_twins(self.ev_dir)
            n = core.only_new(self.ev_dir, deliver_dir(self.ev_dir, getattr(self, "off", ())))
            self._had = core.delivered_finals(self.ev_dir)      # (y las que pusiste tú con número, «683.jpg»: no cambian de nombre)
            if n:                               # (un evento terminado antes: sus DNG, sueltos y con el número de su foto)
                self.summary["dng_renombrados"] = n
                self.detail.emit(f"«{RAW_DIR}»: {n:,} DNG que seguían en «{DNG_DIR}», ya sueltos y con el número de su foto final")
            import os
            stop_after = int(os.environ.get("RAWFLOW_PARAR_TRAS", "0") or 0)   # solo para pruebas
            steps = (self._move, self._dxo, self._select, self._imagen, self._retouch, self._luminar, self._present,
                     self._jpegmini)
            if not getattr(self, "files", None) and event_cleaned(self.ev_dir, getattr(self, "off", ())):
                # (7-dic-2026) ya terminado y limpio (solo DNG en «1 Original»): no se rehace nada
                for k in range(len(steps)):
                    self.step.emit(k, "done")
                self.detail.emit("Este evento ya terminó: en «Original» quedan solo los DNG y las fotos finales "
                                 "están entregadas. No hay nada que rehacer.")
                self._rename_dngs()             # (14-dic-2026) uno terminado antes: sus DNG también, sueltos y renombrados
                Pipeline._name_finals(self, solo_acabar=True)      # (se cortó antes, o a mitad, de nombrar las finales)
                live.reset()
                self.finished_all.emit(str(self.ev_dir), "")
                return
            off = getattr(self, "off", ())
            siguen = core.delivered_left(self.ev_dir, deliver_dir(self.ev_dir, off), luminar_on(off)) if i <= STEP_LUM else []
            if siguen:                          # (24-dic-2026) antes seguía, y Luminar volvía a editar lo entregado
                raise RuntimeError(core.segun(len(siguen), "{n} foto[s] ya entregada[s] [sigue|siguen] en ") + f"«{FINAL_DIR}» (" +
                                   ", ".join(siguen[:3]) + ("…" if len(siguen) > 3 else "") + "). Para no editarlas otra vez, cierra las "
                                   "que tengas abiertas en otro programa y pulsa Reintentar.")
            if self.start_at > STEP_MOVE:       # (23-dic-2026) lo que avisó su paso 1, también tras un reintento
                nota = note1(self.ev_dir)
                if nota:
                    self.summary["avisos"] = nota["avisos"] + self.summary.get("avisos", [])
                    if any(nota["sin_copiar"]):
                        self.summary["sin_copiar"] = nota["sin_copiar"]
            for k in range(self.start_at):
                self.step.emit(k, "done")
                self._verify_step(k, "done")       # lo de antes también se comprueba (y se ve)
            rewound = set()                     # pasos a los que ya se volvió una vez en este evento
            i = self.start_at
            while i < len(steps):
                if stop_after and i >= stop_after:
                    raise RuntimeError(f"Prueba: detenido tras el paso {stop_after}.")
                if self._stop:
                    raise RuntimeError("Cancelado.")
                if i >= 1 and self._quitter is not None:   # el cierre de apps tiene que haber acabado
                    self._quitter.join(20 + CLOSE_GRACE)
                    self._quitter = None
                live.clear("mover", "dxo", "imagen", "bridge", "ret", "lum", "pres", "mini")   # la subida sigue entre pasos
                if i >= STEP_DXO and i != STEP_SEL and STEP_DXO in getattr(self, "off", ()):   # (7-dic-2026) DxO apagado: sin DNG, ni él ni los de después (la Selección sí)
                    self.step.emit(i, "off")
                    self._emit_check(i, "off", "desactivado (sin DxO no hay DNG)", "desactivado")
                    i += 1
                    continue
                self.step.emit(i, "run")
                self.progress.emit(0.0)
                self._watch_step = i                 # (15-dic-2026, mejora 611) el vigía de caídas mira este paso
                Pipeline._crash_watch_start(self)   # (así también con los pipelines simulados de las pruebas)
                try:
                    state = self._with_retries(i, steps[i])
                    state = self._mend_cut(i, steps[i], state)   # (14-dic-2026) ninguna foto cortada al paso siguiente
                except LaneFailed as e:          # faltan fotos de un paso anterior: volver a él SOLO, sin parar
                    j = getattr(e, "step", i)
                    if j >= i or j in rewound or self._stop:
                        raise
                    rewound.add(j)
                    self.detail.emit(f"{e} Vuelvo al paso {j + 1} solo para esas y sigo…")
                    for k in range(j, i + 1):
                        self.step.emit(k, "wait")
                    i = j
                    continue
                self.step.emit(i, state)
                self._verify_step(i, state)
                i += 1
            live.reset()
            self._watch_step = None             # el vigía de caídas termina
            self._join_archiver()
            if STEP_DXO not in getattr(self, "off", ()):   # (7-dic-2026) sin DxO el evento acaba en la Selección: nada que revisar
                self._audit_imagen()            # nada se entrega sin Imagen: si falta, vuelve al paso 3
                self._final_check()
                self._tag_finals()              # (17-dic-2026) momento, orientación y evento en cada final (XMP)
                self._finish_original()         # (7-dic-2026) todo salió bien: quedan solo los DNG de DxO
            self._close_apps()
            self._clean_traces()
            self._rename_dngs()                 # (14-dic-2026, pedido) los DNG, sueltos en «Original» y renombrados
            Pipeline._name_finals(self)         # (23-dic-2026, pedido) las finales: Maquillaje, Iglesia, Recepción
            restore_stage_manager()
            Pipeline._cpu_note(self)
            note1(self.ev_dir, [])              # (ya se dice al acabar)
            self.finished_all.emit(str(self.ev_dir), "")
        except Exception as e:  # noqa: BLE001
            live.reset()
            self._watch_step = None
            try:                                # (4.65) JPEGmini a la vez: con «Parar» se corta solo; se le espera
                self._mini_alongside_wait(timeout=40)
            except Exception:  # noqa: BLE001
                pass
            try:                                # (4.65) y la Selección IA que medía al copiar
                Pipeline._select_prefetch_stop()
            except Exception:  # noqa: BLE001
                pass
            try:                                # (4.65) y el motor de Retouch4me que se calentaba
                from rawflow import retouch_engine
                retouch_engine.warm_stop()
                if getattr(self, "_ahead", None) is not None:      # (23-dic-2026) y el que adelantaba fotos
                    self._ahead.stop()
            except Exception:  # noqa: BLE001
                pass
            try:                                # aunque se pare (error o Esc ×3): nada abierto (Imagen se abre
                self._close_apps()              # antes de tiempo durante DxO y se quedaba abierta)
            except Exception:  # noqa: BLE001
                pass
            restore_stage_manager()
            # (30-nov-2026) Si falla lo de DESPUÉS del último paso (la revisión final, cerrar las apps, limpiar), `i` ya
            # vale 7 y no hay paso 8: la ventana fallaba al pintarlo y al escribir «Se detuvo en…», y la pantalla de
            # proceso se quedaba puesta para siempre. Ese fallo es del último paso que trabajó.
            last = len(STEPS) - 1
            self.step.emit(min(i, last), "error")
            self.summary["failed_step"] = max(0, min(int(getattr(e, "step", i)), last))   # p. ej. faltan fotos de DxO
            self.finished_all.emit(str(self.ev_dir), core.error_text(e))     # (vacío querría decir «✓ Listo»)

    def _crash_watch_start(self) -> None:
        """(15-dic-2026, mejora 611) Un hilo por evento: cada CRASH_EVERY s mira si el programa del paso activo se cayó
        con su ventana de error; si es así, la cierra con el programa y lo apunta. Nunca en las pruebas."""
        if getattr(self, "_crash_thread", None) is not None or core.SYSTEM != "Windows" or not _real_apps():
            return
        import threading

        def loop():
            done = set()
            while not self._stop and getattr(self, "_watch_step", None) is not None:
                keys = CRASH_WATCH.get(self._watch_step)
                if keys:
                    try:
                        for pid, name, why in _crash_scan(keys):
                            if pid in done:
                                continue
                            done.add(pid)
                            self.detail.emit(f"   {name[:-4] if name.lower().endswith('.exe') else name} se cayó "
                                             f"({why}): lo cierro para que el reintento lo abra limpio.")
                            _crash_kill(pid)
                    except Exception:  # noqa: BLE001
                        pass
                time.sleep(CRASH_EVERY)
        self._crash_thread = threading.Thread(target=loop, name="vigia-caidas", daemon=True)
        self._crash_thread.start()

    # ---- reparación automática
    # (23-dic-2026) la Selección IA también: decía «se reintenta y, si no, se para» y no estaba aquí, así que un tropiezo
    # pasajero (una foto abierta en otro programa, la IA que se cierra) paraba el evento entero en el paso 3
    RETRIES = {STEP_DXO: 3, STEP_SEL: 2, STEP_IMG: 4, STEP_RET: 4, STEP_LUM: 3, STEP_PRES: 3, STEP_MINI: 2}

    def _f(self):
        """Carpetas de ESTE evento (los JPEG del paso 3 van a «JPEG sin Imagen» si Imagen está desactivado)."""
        off = getattr(self, "off", ())
        return folders(self.ev_dir, STEP_IMG not in off, off)

    @staticmethod
    def retry_line(i: int, k: int, tries: int, secs: float, cause: str) -> str:
        """(20-dic-2026, MEJORAS-400 nº 151) Cada reintento, en el registro con un formato FIJO (se puede contar y
        sumar con una búsqueda): «↻ REINTENTO | paso 5 Retouch4me | intento 1 de 4 | 312 s | causa: …»."""
        name = STEPS[i][0] if 0 <= i < len(STEPS) else f"paso {i + 1}"
        cause = " ".join(str(cause).split())[:160] or "sin causa"
        return f"↻ REINTENTO | paso {i + 1} {name} | intento {k} de {tries} | {secs:.0f} s | causa: {cause}"

    def _with_retries(self, i: int, fn):
        tries = self.RETRIES.get(i, 1)
        for k in range(1, tries + 1):
            t_try = time.monotonic()
            try:
                return fn() or "done"
            except Exception as e:  # noqa: BLE001
                if self._stop or str(e) == "Cancelado." or isinstance(e, (LaneFailed, SetupMissing)):
                    raise
                msg = str(e)
                fatal = msg.startswith(("No encuentro", "RawFlow necesita permiso", "PureRAW no admite", "Adobe no deja usar",
                                          "Luminar pide", "Imagen no deja descargar",    # (18-dic: prueba agotada)
                                          "Imagen pide actualizarse"))                   # (20-dic: obligatoria)
                if fatal and msg.startswith("No encuentro") and not msg.startswith((
                        "No encuentro la app", "No encuentro Adobe Bridge", "No encuentro DxO", "No encuentro Retouch4me",
                        "No encuentro el perfil", "No encuentro el proyecto")):
                    # «No encuentro …» casi siempre es que no se leyó UNA vez un rótulo (1-ene-2027: en el Mac también; allí aún paraba el evento entero a la
                    # primera, sin reintentar: un menú de Luminar o un botón de Bridge leído mal bastaba): no falta ninguna
                    # app): eso se arregla reintentando. 25-nov-2026 (revisión): todos los de Luminar paraban el evento
                    # entero en el paso 6 sin reintentar ni apartar nada. Solo es fatal si falta un programa, el perfil
                    # o el proyecto de Imagen (reintentar no lo crea y podría cerrar Imagen mientras sube).
                    fatal = False
                if fatal:
                    raise                                  # falta una app o un permiso: reintentar no sirve
                if k == tries:                             # último intento: apartar lo que no sale y SEGUIR
                    state = self._salvage(i, e)
                    if state:
                        return state
                    raise
                self.retried.add(i)
                secs = time.monotonic() - t_try                # (nº 151) lo que costó el intento fallido
                why = core.error_text(e, 160)                  # (23-dic-2026: nunca vacío)
                summ = getattr(self, "summary", None)
                (summ if isinstance(summ, dict) else {}).setdefault("reintentos", []).append(
                    {"paso": i, "intento": k, "segundos": round(secs, 1), "causa": why})
                self.detail.emit(Pipeline.retry_line(i, k, tries, secs, why))
                self.detail.emit(f"Se trabó ({why[:80].rstrip('. ')}). Reparando… intento {k + 1} de {tries}")
                self._reset_app(i)

    def _out_jpegs(self, i: int) -> list[Path]:
        """Los JPEG que deja el paso `i` (Imagen/Bridge, Retouch4me o Luminar). De Imagen, solo los que vienen de un DNG
        del evento: un JPEG de la cámara que esté ahí ni se mira ni se toca."""
        _, dngs, img, final = self._f()
        if i == STEP_IMG:
            want = {core.dng_base(q).lower() for q in dngs.glob("*.dng")} if dngs.is_dir() else set()
            return [p for p in img.glob("*.jp*g") if p.stem.lower() in want] if img.is_dir() else []
        folder = final if i == STEP_RET else self.ev_dir / LUM_DIR if i == STEP_LUM else None
        if folder is None or not folder.is_dir():
            return []
        return new_finals(folder, core.delivered_finals(self.ev_dir))    # (una ya entregada no se podría rehacer: ni se mira)

    def _mend_cut(self, i: int, fn, state: str) -> str:
        """(14-dic-2026, «previene errores o reintentos, verifica cada paso») Al acabar Imagen, Retouch4me o Luminar se
        abre cada JPEG que dejó por el final: uno cortado a medias (el programa se cerró o se paró escribiéndolo) no
        pasa al paso siguiente. Antes seguía: llegaba a las fotos finales y a la presentación, o hacía tropezar a
        JPEGmini. Se borra y el paso se repite UNA vez, al momento (rehace solo las que faltan); si vuelve a salir
        cortada, el evento se para en ese paso (ningún paso se da por hecho si no está bien)."""
        if state != "done" or i not in (STEP_IMG, STEP_RET, STEP_LUM):
            return state
        files = self._out_jpegs(i)
        cut = [p for p in files if core.jpeg_cut(p)]
        self.summary.setdefault("enteras", {})[i] = len(files) - len(cut)
        if not cut:
            return state
        names = ", ".join(p.name for p in cut[:5]) + ("…" if len(cut) > 5 else "")
        self.detail.emit(core.segun(len(cut), "⚠ {n} foto[s] [salió|salieron] cortada[s] a medias") + f" ({names}): "
                         + core.segun(len(cut), "[la borro y la|las borro y las] rehago…"))
        for p in cut:
            core.unlink_retry(p)
        self.retried.add(i)
        state = self._with_retries(i, fn)
        files = self._out_jpegs(i)
        again = [p for p in files if core.jpeg_cut(p)]
        self.summary["enteras"][i] = len(files) - len(again)
        if again:
            for p in again:                     # tampoco se quedan: «Reintentar» las rehace y ninguna rota se entrega
                core.unlink_retry(p)
            raise RuntimeError(core.segun(len(again), "{n} foto[s] [sigue|siguen] saliendo cortada[s] a medias ")
                               + f"({', '.join(p.name for p in again[:5])}). «Reintentar» desde este paso "
                               + core.segun(len(again), "[la|las] rehace."))
        self.detail.emit(core.segun(len(cut), "   ✓ rehecha[s]: {n} foto[s], ahora entera[s]"))
        return state

    def _warn(self, text: str):
        """Algo no salió perfecto pero el evento sigue: se avisa en pantalla, en el registro y al final."""
        self.summary.setdefault("avisos", []).append(text)
        self.detail.emit("⚠ " + text)

    def _salvage(self, i: int, err: Exception):
        """El paso falló en todos sus intentos. En vez de parar el evento entero: lo que sí se hizo sigue adelante,
        lo que no se pudo se aparta (queda dicho al final) y el evento termina. None = no hay nada que salvar."""
        import shutil
        raw, dngs, img, final = self._f()
        why = core.error_text(err, 100)
        # todas las del evento: sueltas en «1 Original» o ya en «Fotos buenas» (contando solo las sueltas, tras la
        # Selección IA salía 0 y nunca se apartaba nada: una sola foto que fallara paraba el evento entero)
        n_all = len(core.good_raws(self.ev_dir))

        def few(k: int) -> bool:
            """¿Son fotos sueltas? (si fallan muchas es que algo no funciona: mejor parar y reintentar ese paso).
            Como mucho 5 o el 10 % del evento, y SIEMPRE menos de la mitad (en un evento de 4 fotos, si fallan las 4
            no se entregan 4 sin retocar: se para)."""
            return 0 < k <= max(5, round(0.1 * n_all)) and 2 * k < max(n_all, 1)
        try:
            if i == STEP_DXO and self.dxo_path:                # DxO: RAW que no revela (p. ej. archivo dañado)
                pend = core.pending_raws(self.ev_dir, exts=core.dxo_extensions(self.dxo_path))
                ya = core.delivered_finals(self.ev_dir) and len(pend) <= 5      # (añadidas a un evento ya entregado: son pocas)
                if not ya and (not few(len(pend)) or not core.processed_stems(dngs)):
                    return None                                # no salió NINGÚN DNG: DxO no funciona → parar
                names = [Path(p).name for p in pend]
                core.apartar(self.ev_dir, [Path(p).stem for p in pend], "DxO no pudo revelarla")
                self._warn(core.segun(len(pend), "{n} foto[s] que DxO no pudo revelar se [queda|quedan] en ")
                           + f"«{RAW_DIR}» ({', '.join(names[:5])}): el resto sigue.")
                return "done"
            # 26-nov-2026, REGLA del usuario: «no debe saltarse los pasos». Desde aquí NINGÚN paso se da por hecho
            # si falló: el evento se para en él (Reintentar desde ese paso). Solo DxO aparta (arriba) los RAW que no
            # puede revelar —archivo dañado: reintentar no lo arregla—; esas fotos no siguen en ningún paso.
            if i in (STEP_IMG, STEP_RET, STEP_LUM, STEP_PRES, STEP_MINI):
                return None
            if i == STEP_IMG:                                  # Imagen/Bridge: DNG que no se exporta
                if self._tanda_dirs(dngs) or not core.jpg_stems(img):
                    return None                                # Imagen no editó / tandas a medias: reintentar
                pend = self._pending_dngs(dngs, img)
                if not few(len(pend)):
                    return None
                core.apartar(self.ev_dir, [core.dng_base(q) for q in pend], "Imagen/Bridge no la exportó")
                self._warn(core.segun(len(pend), "{n} foto[s] que Bridge no pudo exportar se [queda|quedan] como DNG en ")
                           + f"«{DNG_DIR}» ({', '.join(q.name for q in pend[:3])}): el resto sigue.")
                return "done"
            if i == STEP_RET:                                  # Retouch4me: se entrega sin retocar
                src = sorted(p for p in img.glob("*.jp*g") if not p.name.startswith("."))
                if not src:
                    return None
                final.mkdir(parents=True, exist_ok=True)
                hechas = {p.stem.lower() for p in final.glob("*.jp*g")}
                falta = [p for p in src if p.stem.lower() not in hechas]
                if falta and not few(len(falta)):
                    return None                                # Retouch4me no va con casi ninguna: parar aquí
                if not falta and all(core.final_number(p) is not None for p in final.glob("*.jp*g")):
                    return None
                for p in falta:
                    shutil.copy2(p, final / p.name)
                self._number_finals(final)
                if falta:
                    self._warn(core.segun(len(falta), "{n} foto[s] [va|van] sin retocar, tal como [salió|salieron] de Imagen ")
                               + f"({', '.join(p.stem for p in falta[:5])}): Retouch4me falló con "
                               + core.segun(len(falta), "[ella|ellas]") + f" ({why}).")
                self.summary["final"] = len(src)
                return "done"
            if i == STEP_LUM:                                  # Luminar: las finales de Retouch4me siguen valiendo
                self._warn(f"Luminar no pudo aplicar su preajuste ({why}). Las fotos finales de Retouch4me están "
                           f"completas en «{FINAL_DIR}»; se puede rehacer con «Reintentar desde el paso {STEP_LUM + 1}».")
                self.summary["sin_luminar"] = True
                return "done"
            if i == STEP_PRES:                                 # CineSlide: las fotos ya están; la presentación no
                self._warn(f"La presentación no se pudo crear ({why}). Las fotos finales están completas; "
                           f"se puede rehacer con «Reintentar desde el paso {STEP_PRES + 1}».")
                self.summary["sin_presentacion"] = True
                return "done"
        except Exception as e2:  # noqa: BLE001
            self.detail.emit(f"(no pude apartar lo que falló: {e2})")
        return None

    def _reset_app(self, i: int):
        """Cierra la app que se trabó para empezar el paso limpio."""
        import subprocess
        if i == STEP_IMG:
            Pipeline._ahead_quit(self)
        if core.SYSTEM == "Windows":
            if i == STEP_DXO:                        # DxO en Windows: cerrar PureRAW para reintentar
                try:
                    subprocess.run(["taskkill", "/F", "/IM", "PureRAW*"], capture_output=True, timeout=30,
                                   creationflags=0x08000000)
                except (OSError, subprocess.SubprocessError):
                    pass
                time.sleep(2)
            elif i == STEP_IMG:                      # Imagen/Bridge en Windows: cerrarlos para reintentar limpio (un
                try:                                 # Bridge que sigue exportando tenía abiertos los JPEG a rehacer)
                    from rawflow import imagen_win
                    if not imagen_win.no_apps():     # (en pruebas no se toca ninguna app de verdad)
                        imagen_win.close_app(imagen_win.BRIDGE_EXE)
                        imagen_win.force_close(imagen_win.BRIDGE_EXE)   # (14-dic-2026) colgado, la X no lo cierra
                        imagen_win.close_app(imagen_win.EXE)
                except Exception:  # noqa: BLE001
                    pass
            elif i == STEP_MINI:                     # JPEGmini: cerrarlo (y sus procesos) para reintentar limpio
                try:
                    from rawflow import imagen_win, jpegmini_win
                    if not imagen_win.no_apps():
                        jpegmini_win.close()
                except Exception:  # noqa: BLE001
                    pass
            elif i == STEP_LUM:                      # Luminar: cerrarlo para reintentar limpio
                try:
                    from rawflow import imagen_win, luminar_win
                    if not imagen_win.no_apps():
                        imagen_win.close_app(luminar_win.EXE, wait=20)
                        imagen_win.force_close(luminar_win.EXE)   # (15-dic-2026, mejora 612) colgado: la X no basta
                except Exception:  # noqa: BLE001
                    pass
            return
        if core.SYSTEM != "Darwin":
            return
        if i == STEP_LUM:                                  # Luminar en el Mac: cerrarlo para reintentar limpio
            try:
                from rawflow import imagen_win, luminar_mac
                if not imagen_win.no_apps():
                    luminar_mac.close(wait=20)
            except Exception:  # noqa: BLE001
                pass
            return
        apps = {STEP_DXO: ["PureRAWv6", "DxO PureRAW 6"], STEP_IMG: ["ImagenAI"] + [Path(p).stem for p in Path("/Applications").glob("Adobe Bridge*/Adobe Bridge*.app")],
                STEP_RET: ["Retouch4me Arams"], STEP_PRES: []}.get(i, [])
        for n in apps:                                     # (1-ene-2027) sin esperar: una colgada, o que pregunta algo, no contesta, y a los 20 s esto
            subprocess.Popen(["osascript", "-e", f'if application "{n}" is running then tell application "{n}" to quit'],       # daba un error en vez de cerrarla
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(20):
            if not any(subprocess.run(["pgrep", "-x", n], capture_output=True).returncode == 0 for n in apps):
                break
            time.sleep(0.5)
        for n in apps:
            subprocess.run(["pkill", "-x", n], capture_output=True)
        time.sleep(2)
        for n in ("Problem Reporter", "ReportCrash"):       # «se cerró inesperadamente» tapa la app al reintentar
            subprocess.run(["pkill", "-x", n], capture_output=True)

    # ---- 6 Luminar
    def _luminar(self):
        """Luminar Neo (Windows y, desde 4.62, el Mac): catálogo nuevo del evento, «CINEMA AJUSTE» a todas las fotos finales y exportación
        JPEG al 100 % → <evento>/3 Fotos finales (mismos nombres: 1.jpg, 2.jpg…). Ver luminar_win."""
        if STEP_LUM in self.off:
            self.detail.emit("Luminar desactivado: las fotos finales son las de Retouch4me.")
            return "off"
        _, _, _, final = self._f()
        src = sorted(p for p in final.glob("*.jp*g") if not p.name.startswith(".")) if final.is_dir() else []
        if not src:
            self.detail.emit("No hay fotos finales para Luminar: paso omitido.")
            return "skip"
        luminar_win = luminar_mod()                       # (en el Mac, luminar_mac: mismas funciones)
        ok, why = luminar_win.available()
        if not ok:
            if not not_installed(why):
                raise SetupMissing(f"Luminar: {why}. Créalo con ese nombre (o desactiva Luminar en ⚙ › Pasos "
                                   "de este evento) y pulsa Reintentar.")
            if _real_apps() and not why.startswith("solo en"):
                raise SetupMissing(f"Luminar: {why}. Instálalo, o desactiva Luminar en ⚙ › Pasos de este evento, y "
                                   "pulsa Reintentar (ningún paso se salta).")
            self.detail.emit(f"Luminar no disponible en este equipo ({why}): paso omitido.")
            return "skip"
        out = self.ev_dir / LUM_DIR
        hechas = {p.stem.lower() for p in out.glob("*.jp*g")} if out.is_dir() else set()
        if src and all(p.stem.lower() in hechas for p in src) and min(
                (q.stat().st_mtime for q in out.glob("*.jp*g")), default=0) >= max(p.stat().st_mtime for p in src) - 60:
            self.detail.emit("Las fotos de Luminar ya estaban hechas.")
            return "done"
        self.work[STEP_LUM] = (len(src), _bytes(src))
        self.progress.emit(-1)
        self.status.emit(f"Luminar aplicando «{luminar_win.PRESET}» a {len(src):,} fotos…")
        prepared = self._prep_result("luminar")          # (abierto mientras Retouch4me acababa)
        n = luminar_win.run(self.ev_dir, final, out, self.detail.emit, should_stop=self.stopped,
                            progress=self.progress.emit, prepared=prepared)
        if n < len(src):
            raise RuntimeError(f"Luminar exportó {n} de {len(src)} fotos.")
        # 4-dic-2026: Luminar copia la nota de JPEGmini de su origen; las suyas son nuevas → sin nota (ver strip_mark)
        from rawflow import jpegmini_win
        # (23-dic-2026: solo a las de ahora; sin la nota, JPEGmini volvía a comprimir, con pérdida, todas las ya entregadas)
        sin = sum(jpegmini_win.strip_mark(q) for q in new_finals(out, core.delivered_finals(self.ev_dir)))
        if sin:
            self.detail.emit(f"   (quité la nota «ya optimizada» de JPEGmini que Luminar copió en {sin} fotos)")
        self.summary["luminar"] = n
        return "done"

    # ---- 7
    def _present(self):
        """CineSlide (tema 4) con las fotos finales (las de Luminar si ese paso está activo) →
        <evento>/3 Presentación de fotos/Presentación horizontal.mp4 y vertical. (4-dic-2026: sin álbum, pedido)."""
        if STEP_PRES in self.off:
            self.detail.emit("CineSlide desactivado: este evento va sin presentación.")
            return "off"
        final = deliver_dir(self.ev_dir, self.off)
        out = self.ev_dir / PRES_DIR
        from rawflow import programas                       # Mac: ~/Library/Application Support/CineSlide;
        py = programas.cineslide_python()             # Windows: C:\Program Files (x86)\CineSlide (su propio Python)
        if not py:
            if _real_apps():
                raise SetupMissing("Falta CineSlide para la presentación. Instálalo, o desactiva CineSlide con doble "
                                   "clic en su paso, y pulsa Reintentar (ningún paso se salta).")
            self.detail.emit("CineSlide no está instalado: paso omitido.")
            return "skip"
        cs_dir, cs_data = programas.cineslide_dir(), programas.cineslide_data()
        from rawflow import cineslide_mcp
        core.migrate_event_layout(self.ev_dir)         # eventos de antes: «4 Presentación de fotos» → «3 …»
        mcp = cineslide_mcp.soporta_mcp(cs_dir)
        pres_ok = presentation_current(out, final)
        if pres_ok:
            self.detail.emit("La presentación ya estaba hecha.")
            return "done"
        if not pres_ok and out.is_dir() and any(out.glob("*.mp4")):
            antes = core.delivered_finals(self.ev_dir)
            hay = (len([q for q in final.glob("*.jp*g") if not q.name.startswith(".")]) - len(new_finals(final, antes))) if final.is_dir() else 0
            if hay * 2 < antes:                         # (23-dic-2026) te llevaste las entregadas a otro disco: los videos de toda la
                self._warn(f"En «{final.name}» solo hay {hay:,} de las {antes:,} fotos que entregó este evento: dejo los videos como "   # boda
                           "están, con las de antes.")                                                          # quedaban en 1 foto
                return "done"
            self.detail.emit("Las fotos finales cambiaron después del video: rehago la presentación.")
        if not any(final.glob("*.jp*g")):
            if core.SYSTEM != "Darwin":             # Windows: sin Imagen ni Retouch4me no hay fotos finales; no es un fallo
                self.detail.emit("Sin fotos finales en este equipo (Imagen AI y Retouch4me se omitieron): sin presentación.")
                self.summary["sin_presentacion"] = True
                return "skip"
            raise RuntimeError("No hay fotos finales para la presentación.")
        fotos = [q for q in final.glob("*.jp*g") if not q.name.startswith(".")]
        self.work[STEP_PRES] = (len(fotos), _bytes(fotos))   # (22-dic-2026) su ritmo se aprende con las que usa (las
        #                                                      finales), no con todos los RAW del evento
        tmp = self.ev_dir / (".presentacion-" + str(int(time.time())))
        cs_data.mkdir(parents=True, exist_ok=True)
        import shutil
        made = []
        src = self._mini_alongside(final)               # (4.65) JPEGmini a la vez, con CineSlide sobre una copia
        if src == final:
            src = self._in_order(final)
        ok = False
        try:
            if mcp:
                # 1-dic-2026: CineSlide 9.89+ por su servidor MCP, sin ventana; RawFlow decide dónde queda: los dos videos
                # en «3 Presentación de fotos». (4-dic-2026, pedido: solo 3 carpetas en el evento → ya no se pide el álbum)
                made = self._present_mcp(py, cs_dir, cs_data, src, tmp, video=True, album=None)
            else:
                self.status.emit("CineSlide creando la presentación (tema 4 · Montón de fotos)…")
                made = self._present_script(py, cs_dir, cs_data, src, tmp)
            ok = True
        finally:
            if src != final:
                shutil.rmtree(src, ignore_errors=True)  # la copia solo la leía CineSlide
            if not ok:                                  # CineSlide falló o se paró: JPEGmini acaba lo suyo antes de
                self._mini_alongside_wait()             # reintentar (así el reintento va solo, como siempre)
        rotos = [v.name for v in made if core.mp4_cut(v)]
        if rotos:                                       # (14-dic-2026) un video a medias no se entrega: el paso se
            shutil.rmtree(tmp, ignore_errors=True)      # repite (los de antes, si había, siguen en su sitio)
            raise RuntimeError(f"CineSlide dejó el video a medias ({', '.join(rotos)}).")
        if made:
            out.mkdir(parents=True, exist_ok=True)
            for old in out.glob("*.mp4"):             # los videos de antes (de otras fotos finales) sobran
                old.unlink(missing_ok=True)
            for v in made:
                v.replace(out / pres_name(v, len(made)))
            self.detail.emit(f"✓ Presentación en «{PRES_DIR}»")
        shutil.rmtree(tmp, ignore_errors=True)
        self.summary["presentation"] = str(out)

    def _present_mcp(self, py, cs_dir, cs_data, final, tmp, video=True, album=None):
        """(1-dic-2026) Le pide a CineSlide por MCP (una sola sesión, sin ventana) lo que falte: los dos videos (→ en `tmp`) y/o
        el álbum en la carpeta EXACTA `album` («5 Álbum de fotos»). → videos hechos."""
        from rawflow import cineslide_mcp
        import shutil
        t_pres, last = time.monotonic(), [""]

        def avance(f, txt):
            self.progress.emit(f)
            el = time.monotonic() - t_pres
            if f >= 0.04 and el > 5:                      # lo que falta según el avance real de CineSlide
                live.set_eta(STEP_PRES, el / f - el)
            if txt and txt != last[0]:
                self.detail.emit(f"CineSlide: {txt}")
                live.set("pres", txt)
                last[0] = txt

        def matar(pid):
            try:
                import psutil
                _kill_tree(psutil.Process(pid))
            except Exception:  # noqa: BLE001
                pass
        made = []
        alb_tmp = Path(album).with_name("." + Path(album).name + "-" + str(int(time.time()))) if album else None
        try:
            with cineslide_mcp.Sesion(py, cs_dir, cs_data, lambda: self._stop, matar) as s:
                if video:
                    self.status.emit("CineSlide creando la presentación (tema 4 · Montón de fotos)…")
                    from rawflow import tipo_evento               # (7-dic-2026) boda o XV y la fecha: las que ya sabe RawFlow
                    ev_datos = tipo_evento.datos_evento(self.ev_dir.name)
                    de_las_fotos = False
                    if not ev_datos["fecha"]:              # (31-dic-2026) el nombre no la lleva: la de las fotos (si no, salía la de hoy)
                        from rawflow.nucleo import fecha
                        try:
                            dia = fecha.de_carpeta(self.ev_dir)
                        except Exception:  # noqa: BLE001  (sin ella se hace igual)
                            dia = None
                        if dia is not None:
                            ev_datos["fecha"], de_las_fotos = dia.isoformat(), True
                    if ev_datos["ocasion"] or ev_datos["fecha"]:
                        self.detail.emit("CineSlide: " + " · ".join(x for x in (
                            ev_datos["ocasion"], ev_datos.get("nombres"), ev_datos["fecha"] and "fecha " + ev_datos["fecha"])
                            if x) + (" (la fecha, de las fotos)" if de_las_fotos else " (del nombre del evento)"))
                    r = s.video(final, tmp, "Presentación", PRES_THEME, PRES_SECONDS, avance, ev_datos)
                    made = [Path(v) for v in r.get("videos") or [] if Path(v).is_file()]
                    if not made:
                        raise RuntimeError("CineSlide no pudo crear el video.")
                if album and s.puede_album():
                    self.status.emit(f"CineSlide eligiendo las {ALBUM_FOTOS} mejores fotos para el álbum…")
                    self.detail.emit("CineSlide: eligiendo las fotos del álbum (la pareja o la quinceañera)")
                    live.set("pres", "Álbum de fotos")
                    try:
                        ra = s.album(final, alb_tmp, ALBUM_FOTOS)   # se arma aparte y se pone en su sitio ya terminado
                    except Exception as e:  # noqa: BLE001
                        if self._stop:
                            raise
                        ra = {}                                     # el álbum es aparte: los videos se entregan igual
                        self.detail.emit(f"⚠ Álbum: no se pudo armar ({e}); «Reintentar» desde CineSlide lo vuelve a pedir.")
                    if alb_tmp.is_dir() and any(alb_tmp.glob("*.jp*g")):
                        shutil.rmtree(album, ignore_errors=True)
                        alb_tmp.replace(album)
                        n = sum(1 for _ in Path(album).glob("*.jp*g"))
                        self.detail.emit(f"✓ Álbum: {n} fotos en «{Path(album).name}»" + (
                            f" (solo {n} claras de los protagonistas)" if n < ALBUM_FOTOS else ""))
                    elif ra:                                        # ninguna clara: el evento sigue (no es un fallo)
                        self.detail.emit("Álbum: no encontré fotos claras de los protagonistas solos.")
                    shutil.rmtree(alb_tmp, ignore_errors=True)
                    if ra.get("segundos") is not None:
                        self.detail.emit(f"    álbum en {ra['segundos']} s")
            if s.codigo and not self._stop:    # (4-dic-2026: dos veces hoy CineSlide se cayó al cerrarse y no se decía)
                causa = (f"no se cerró solo en {cineslide_mcp.CIERRE_S:.0f} s y lo cerró RawFlow" if s.c.matado else
                         f"se cerró con un fallo al terminar ({cineslide_mcp.exit_text(s.codigo)})")
                self.detail.emit(f"    ⚠ CineSlide {causa}: lo que entregó ya estaba hecho y se comprueba igual. Si se "
                                 "repite, mándalo en el informe para soporte.")
        except Exception:
            shutil.rmtree(tmp, ignore_errors=True)
            if alb_tmp:
                shutil.rmtree(alb_tmp, ignore_errors=True)
            if self._stop:
                raise RuntimeError("Cancelado.")
            raise
        return made

    def _present_script(self, py, cs_dir, cs_data, final, tmp):
        """CineSlide anterior a la 9.89 (sin MCP): cineslide_run.py con el Python de CineSlide, como hasta ahora. → videos."""
        import subprocess               # (5-dic-2026: faltaba; con un CineSlide antiguo fallaba con NameError)
        import sys
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        script = next((p for p in (base / "rawflow/cineslide_run.py", RAIZ / "cineslide_run.py")
                       if p.exists()), None)
        if not script:
            raise RuntimeError("Falta cineslide_run.py dentro de RawFlow.")
        cs_data.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, CINESLIDE_DIR=str(cs_dir), PYTHONIOENCODING="utf-8")
        p = subprocess.Popen([str(py), str(script), str(final), str(tmp), "Presentación", PRES_THEME],
                             cwd=str(cs_data), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace", bufsize=1, env=env,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        made, last = [], ""
        t_pres = time.monotonic()
        import shutil
        import threading
        seen = [time.monotonic()]

        def kill_all():                               # CineSlide y lo que lanzó (el codificador de video)
            try:
                import psutil
                _kill_tree(psutil.Process(p.pid))
            except Exception:  # noqa: BLE001
                try:
                    p.kill()
                except OSError:
                    pass

        def watchdog():                               # colgado sin avanzar 5 min → se corta y se reintenta
            while p.poll() is None:
                # 25-nov-2026 (revisión): «Parar» solo se veía cuando CineSlide escribía una línea; callado (al
                # codificar) «Parando…» podía tardar hasta 5 min. Ahora se mira cada 2 s.
                if self._stop or time.monotonic() - seen[0] > 300:
                    kill_all()
                    return
                time.sleep(2)
        threading.Thread(target=watchdog, daemon=True).start()
        for line in p.stdout:
            seen[0] = time.monotonic()
            if self._stop:
                kill_all()
                shutil.rmtree(tmp, ignore_errors=True)
                raise RuntimeError("Cancelado.")
            line = line.strip()
            if line.startswith("PROG "):
                parts = line.split(" ", 2)
                try:
                    f = float(parts[1])
                    self.progress.emit(f)
                    el = time.monotonic() - t_pres
                    if f >= 0.04 and el > 5:                  # lo que falta según el avance real de CineSlide
                        live.set_eta(STEP_PRES, el / f - el)
                except ValueError:
                    pass
                txt = parts[2] if len(parts) > 2 else ""
                if txt and txt != last:
                    self.detail.emit(f"CineSlide: {txt}")
                    live.set("pres", txt)
                    last = txt
            elif line.startswith("OK "):
                made.append(Path(line[3:]))
            elif line:
                last_err = line
        rc = p.wait()
        if self._stop:
            shutil.rmtree(tmp, ignore_errors=True)
            raise RuntimeError("Cancelado.")
        if rc != 0 or not made:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)
            raise RuntimeError("CineSlide no pudo crear el video" + (f": {e}" if (e := locals().get("last_err")) else "."))
        return made

    # ---- (4.65) JPEGmini a la vez que CineSlide
    MINI_ALONGSIDE_MIN = 40          # fotos: con menos, JPEGmini tarda segundos y la copia para CineSlide no compensa

    def _mini_alongside(self, final: Path) -> Path:
        """5-dic-2026 (4.65, mejora 6): JPEGmini (procesador) trabaja mientras CineSlide (tarjeta gráfica) hace los
        videos, en vez de esperarlo. Los dos usarían las MISMAS fotos (JPEGmini las reemplaza en su sitio mientras
        CineSlide las lee), así que CineSlide lee una COPIA en una carpeta oculta del evento que se borra al acabar.
        Copia de verdad: con enlaces duros JPEGmini no toca la foto (medido: «FILE_HARD_LINK», 0 de 3 optimizadas).
        Las fechas de las fotos se conservan (copy2; JPEGmini también las devuelve): la presentación queda «al día».
        Devuelve la carpeta que tiene que leer CineSlide (la de siempre si no se hace a la vez).
        RAWFLOW_MINI_A_LA_VEZ=0 lo apaga (uno detrás de otro, como hasta la 4.64)."""
        import shutil
        import threading
        self._mini_bg = None
        if os.environ.get("RAWFLOW_MINI_A_LA_VEZ", "1") == "0" or STEP_MINI in self.off or self._stop:
            return final
        from rawflow import jpegmini_win
        snap = None
        try:
            if not jpegmini_win.available()[0]:
                return final
            todo = jpegmini_win.pending(final)
            if len(todo) < self.MINI_ALONGSIDE_MIN or jpegmini_win.setup_problem():
                return final
            fotos = [p for p in final.iterdir() if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg")
                     and not p.name.startswith(".")]
            need = sum(p.stat().st_size for p in fotos)
            if shutil.disk_usage(self.ev_dir).free < 2 * need + 5e9:
                self.detail.emit("JPEGmini irá después de CineSlide: no hay espacio libre para trabajar a la vez.")
                return final
            for old in self.ev_dir.glob(".presentacion-fotos-*"):     # de un evento cortado de golpe
                shutil.rmtree(old, ignore_errors=True)
            self._mini_note_in(final)
            snap = self.ev_dir / f".presentacion-fotos-{int(time.time())}"
            snap.mkdir()
            t0 = time.monotonic()
            self.status.emit(f"Preparando {len(fotos):,} fotos para CineSlide y JPEGmini a la vez…")
            from rawflow import partes
            orden = partes.en_orden(final)              # (con el nombre de su parte: numeradas por la hora, ver _in_order)
            for p in fotos:
                if self._stop:
                    raise RuntimeError("Cancelado.")
                shutil.copy2(p, snap / (f"{orden.index(p) + 1}{p.suffix.lower()}" if orden else p.name))
            self.detail.emit(f"CineSlide y JPEGmini a la vez: copia para CineSlide en {time.monotonic() - t0:.0f} s "
                             f"({need / 1e9:,.1f} GB)")
        except RuntimeError:
            if snap is not None:
                shutil.rmtree(snap, ignore_errors=True)
            raise
        except Exception as e:  # noqa: BLE001
            if snap is not None:
                shutil.rmtree(snap, ignore_errors=True)
            self.detail.emit(f"(JPEGmini irá después de CineSlide: {core.error_text(e, 80)})")
            return final
        res = {"r": None, "e": None, "t0": time.monotonic(), "t1": None}

        def work():
            try:
                res["r"] = jpegmini_win.run(final, self.detail.emit, should_stop=self.stopped,
                                            live_set=lambda t: live.set("mini", t))
            except Exception as e:  # noqa: BLE001
                res["e"] = e
            finally:
                res["t1"] = time.monotonic()
                try:
                    jpegmini_win.close()
                except Exception:  # noqa: BLE001
                    pass
        th = threading.Thread(target=work, daemon=True, name="jpegmini-a-la-vez")
        self._mini_bg = (th, res, len(todo), _bytes(todo))
        th.start()
        return snap

    def _mini_alongside_wait(self, timeout: float = None):
        """Espera a JPEGmini (si va a la vez). → (resultado, error, fotos, bytes, segundos) o None si no iba."""
        bg = getattr(self, "_mini_bg", None)
        if not bg:
            return None
        th, res, n, nb = bg
        if th.is_alive():
            self.status.emit("JPEGmini terminando de aligerar las fotos finales…")
            th.join(timeout)
            if th.is_alive():                      # (solo con timeout: al parar el evento)
                return None
        self._mini_bg = None
        return res["r"], res["e"], n, nb, (res["t1"] or time.monotonic()) - res["t0"]

    def _mini_first_in(self, final: Path, r: dict) -> dict:
        """(11-dic-2026, «Boda - 5 dic»: «8.43 GB → 8.41 GB (−0 %)») Si un intento de JPEGmini deja alguna sin hacer, el
        reintento solo ve las ya aligeradas y el resumen decía −0 %. Lo de antes del PRIMER intento se recuerda (por
        carpeta) y es lo que cuenta: «25 GB → 8,4 GB». Devuelve `r` con bytes_in corregido."""
        first = getattr(self, "_mini_in0", None)
        if first and first[0] == str(final) and first[1] > r.get("bytes_in", 0):
            r = dict(r, bytes_in=first[1])
        return r

    def _mini_note_in(self, final: Path) -> None:
        """Lo que pesan las fotos finales antes del primer intento de JPEGmini de este evento (ver _mini_first_in)."""
        first = getattr(self, "_mini_in0", None)
        if first and first[0] == str(final):
            return
        fotos = [p for p in final.iterdir() if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg")
                 and not p.name.startswith(".")] if final.is_dir() else []
        self._mini_in0 = (str(final), _bytes(fotos))

    def _mini_busy(self) -> bool:
        bg = getattr(self, "_mini_bg", None)
        return bool(bg and bg[0].is_alive())

    # ---- candado de Imagen (JUTIAPA, 22-nov-2026: 120 fotos llegaron a Retouch4me y a las finales sin Imagen)
    # ---- 8
    def _jpegmini(self):
        """(4-dic-2026) JPEGmini Pro 5: las fotos finales que se entregan (las de Luminar, o las de Retouch4me con
        Luminar desactivado) pesan menos, reemplazadas en su misma carpeta. Ver jpegmini_win."""
        done_bg = self._mini_alongside_wait()          # (4.65) ya trabajaba a la vez que CineSlide
        if done_bg is not None:
            r, err, n, nb, secs = done_bg
            self._verify_step(STEP_PRES, "done")       # con las fechas de las fotos ya devueltas: la presentación, al día
            self.no_learn.add(STEP_MINI)               # este paso solo esperó el final: su tiempo no es el de JPEGmini
            if err is not None:
                raise err                              # se reintenta como siempre (solo las que falten)
            if r is None:                              # (23-dic-2026) su hilo murió sin decir por qué: no está hecho
                raise RuntimeError("JPEGmini se cortó mientras trabajaba a la vez que CineSlide.")
            if r.get("n"):
                from rawflow.timing import record
                record("mini", r["n"], r.get("bytes_in", 0), r.get("seconds", secs))   # lo que tardó JPEGmini (a la vez)
                r = self._mini_first_in(deliver_dir(self.ev_dir, self.off), r)
                self.summary["jpegmini"] = r
                bi, bo = r["bytes_in"], r["bytes_out"]
                if bi:
                    self.detail.emit(f"✓ JPEGmini (a la vez que CineSlide): {r['n']:,} fotos · {bi / 1e9:,.2f} GB → "
                                     f"{bo / 1e9:,.2f} GB (−{100 * (1 - bo / bi):.0f} %) en {int(r['seconds'])} s")
            self.work[STEP_MINI] = (n, nb)
            return "done"
        if STEP_MINI in self.off:
            self.detail.emit("JPEGmini desactivado: las fotos finales quedan a tamaño completo.")
            return "off"
        from rawflow import jpegmini_win
        ok, why = jpegmini_win.available()
        if not ok:
            if _real_apps() and why == "no encuentro JPEGmini Pro 5":
                raise SetupMissing("Falta JPEGmini Pro 5. Instálalo, o desactiva JPEGmini en ⚙ › Pasos de este evento, "
                                   "y pulsa Reintentar (ningún paso se salta).")
            self.detail.emit(f"JPEGmini no disponible en este equipo ({why}): paso omitido.")
            return "skip"
        final = deliver_dir(self.ev_dir, self.off)
        todo = jpegmini_win.pending(final) if final.is_dir() else []
        if not todo:
            if final.is_dir() and any(final.glob("*.jp*g")):
                self.detail.emit("Las fotos finales ya pasaron por JPEGmini.")
                return "done"
            self.detail.emit("No hay fotos finales para JPEGmini: paso omitido.")
            return "skip"
        why = jpegmini_win.setup_problem()
        if why:
            fixed = jpegmini_win.fix_setup()           # (5.03) «Copias» elegido y «Reemplazar originales» existe
            if fixed:
                self.detail.emit(f"JPEGmini tenía elegido dejar copias: elijo «{fixed}» (como lo necesita RawFlow).")
                why = jpegmini_win.setup_problem()
        if why:
            raise SetupMissing(f"JPEGmini: {why}.")
        self.work[STEP_MINI] = (len(todo), _bytes(todo))
        self.progress.emit(-1)
        self.status.emit(f"JPEGmini aligerando {len(todo):,} fotos finales…")
        self._mini_note_in(final)
        try:
            r = jpegmini_win.run(final, self.detail.emit, progress=self.progress.emit, should_stop=self.stopped,
                                 live_set=lambda t: live.set("mini", t))
        finally:
            jpegmini_win.close()                       # terminado (o cortado): JPEGmini no se queda abierto
        r = self._mini_first_in(final, r)
        self.summary["jpegmini"] = r
        bi, bo = r["bytes_in"], r["bytes_out"]
        if bi:
            self.detail.emit(f"✓ JPEGmini: {r['n']:,} fotos · {bi / 1e9:,.2f} GB → {bo / 1e9:,.2f} GB "
                             f"(−{100 * (1 - bo / bi):.0f} %) en {int(r['seconds'])} s")
        return "done"

    @staticmethod
    def _imagen_app() -> bool:
        """¿Imagen va por su app (sin clave API)? Entonces las ediciones viajan DENTRO de los DNG y valen los candados
        foto a foto. Mac: app + OCR (imagen_ui). Windows: lo mismo con imagen_win."""
        from rawflow import imagen
        if editor() == "rawflow":                     # (8-dic-2026) edita RawFlow: sus ajustes van DENTRO de los DNG
            return True                               # y llevan su marca (core.NIVEL_MARK): los mismos candados
        if core.SYSTEM == "Windows":
            from rawflow import imagen_win
            return imagen_win.available() and not imagen.get_api_key()
        return core.SYSTEM == "Darwin" and Path("/Applications/ImagenAI.app").exists() and not imagen.get_api_key()

    @staticmethod
    def _drop_jpgs_without_imagen(img: Path) -> list[str]:
        """Un JPEG de «Imagen AI» sin las ediciones de Imagen no vale (se exportó sin ellas): se borra para que el
        paso 3 lo rehaga con Imagen. Devuelve sus nombres."""
        if not img.is_dir():
            return []
        bad = core.without_imagen(p for p in img.iterdir() if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg")
                                  and not p.name.startswith("."))
        for p in bad:
            core.keep_bad_jpeg(p)                     # (9-dic-2026) a «diagnostico» como prueba, no a la basura
        return sorted(p.name for p in bad)

    @staticmethod
    def _final_ok(f: Path, srcs: dict, all_src_ok: bool) -> bool:
        """¿Esta foto final viene de un JPEG con Imagen y está al día? Lleva la marca de Imagen y su JPEG no se
        rehízo después; si Retouch4me no le dejó los metadatos: su JPEG lleva Imagen y ella es más nueva."""
        stem = f.stem.lower() if not f.stem.isdigit() else core.source_stem(f)
        s = srcs.get(stem) if stem else None
        if core.has_imagen_edits(f):                        # lleva Imagen: vale, salvo que su JPEG se rehiciera después
            return s is None or s.stat().st_mtime <= f.stat().st_mtime + 60
        if s is not None:                                   # sin la marca: solo si se hizo DE ese JPEG con Imagen
            return core.has_imagen_edits(s) and f.stat().st_mtime >= s.stat().st_mtime - 1
        return not stem and all_src_ok                      # sin metadatos: vale si TODOS los JPEG llevan Imagen

    def _drop_finals_to_redo(self, final: Path, img: Path) -> int:
        """Fotos finales que se rehacen: sin Imagen o de un JPEG que se rehízo después. Si ya estaban numeradas
        (1.jpg, 2.jpg…), todas vuelven antes a llamarse como su foto (lo dicen sus metadatos) para que Retouch4me
        haga SOLO esas; al acabar se numeran otra vez igual que antes (mismo orden: fecha del RAW)."""
        if not final.is_dir():
            return 0
        antes = core.delivered_finals(self.ev_dir)
        fotos = new_finals(final, antes)
        srcs = {p.stem.lower(): p for p in img.glob("*.jp*g") if not p.name.startswith(".")}
        all_src_ok = not core.without_imagen(srcs.values())
        malas = [p for p in fotos if not self._final_ok(p, srcs, all_src_ok)]
        if not malas:
            return 0
        moved = self._unnumber_finals(final, srcs, antes)
        malas_set = {moved.get(p, p) for p in malas}
        for p in malas_set:
            if antes and p in malas and core.final_number(p) is None:       # (con su nombre desde antes: puede ser tuya)
                q = p.with_name(f"{p.stem} (antes){p.suffix}")
                if not q.exists():
                    _rename(p, q)
                    continue
            p.unlink(missing_ok=True)
        self._warn(core.segun(len(malas_set), "{n} [foto final estaba|fotos finales estaban] sin las ediciones de ")
                   + f"{self._quien()} (o de un JPEG que se rehízo): "
                   + core.segun(len(malas_set), "se [rehace y conserva|rehacen y conservan] su número."))
        return len(malas_set)

    @staticmethod
    def _unnumber_finals(final: Path, srcs: dict, antes: int = 0) -> dict:
        """Las finales numeradas (1.jpg, 2.jpg…) vuelven a llamarse como su foto (lo dicen sus metadatos), para hacer
        solo las que faltan; al acabar se numeran igual que antes. Las `antes` primeras ya se entregaron: no se tocan.
        Devuelve {antes: ahora}."""
        nombre = {}
        for p in new_finals(final, antes):
            if core.final_number(p) is not None:
                st = core.source_stem(p)
                if not st or st not in srcs:
                    raise RuntimeError(f"No sé de qué foto es la final «{p.name}»: no puedo rehacer solo las que "
                                       "faltan.")
                nombre[p] = srcs[st].stem + p.suffix.lower()
        tmp, moved = [], {}
        for p, n in nombre.items():                         # en dos pasos para no pisar nombres
            t = p.with_name(f".rf-desnumerar-{p.name}")
            p.rename(t)
            tmp.append((p, t, n))
        for p, t, n in tmp:
            dst = final / n
            if dst.exists():
                dst.unlink()                                # (no debería: dos finales de la misma foto)
            t.rename(dst)
            moved[p] = dst
        return moved

    def _bridge_only(self, rf: bool = False):
        """Imagen AI DESACTIVADO (doble clic en su paso): Bridge exporta los DNG tal cual, sin pedir nada a Imagen,
        a «1 Original/JPEG sin Imagen» (nunca a «Imagen AI»: así nadie confunde unas fotos con otras).
        `rf` (8-dic-2026): edita RawFlow (ver _rawflow_edit): los DNG ya llevan sus ajustes y van a «Imagen AI»."""
        _, dngs, img, _ = self._f()
        what, key, ret = (("RawFlow · Bridge exportando {n} JPEG…", "imagen", "done") if rf else
                          ("Imagen AI desactivado · Bridge exportando {n} JPEG sin Imagen…", "sin_imagen", "off"))
        if core.SYSTEM != "Darwin":                       # Windows: Bridge con imagen_win (mismo recorrido, por menú)
            from rawflow import imagen_win
            if core.SYSTEM != "Windows" or not imagen_win.bridge_path():
                if rf and _real_apps() and core.SYSTEM == "Windows":
                    raise SetupMissing("Editar con RawFlow: falta Adobe Bridge para exportar los JPEG. Instálalo y "
                                       "pulsa Reintentar.")
                self.detail.emit("Falta Adobe Bridge para exportar los JPEG: paso omitido.")
                return "off"
            pend = self._pending_dngs(dngs, img)
            if not pend:
                self.detail.emit("Los JPEG ya estaban exportados.")
                return ret
            self.progress.emit(-1)
            self.status.emit(what.format(n=f"{len(pend):,}"))
            Pipeline._ahead_start(self)                       # (23-dic-2026) Retouch4me, con las que vayan saliendo
            imagen_win.bridge_only(self.ev_dir, DNG_DIR, self.detail.emit, self.stopped, img, self.progress.emit)
            left = self._pending_dngs(dngs, img)
            if left:
                raise RuntimeError(core.segun(len(left), "Bridge no exportó {n} foto[s]") + f" ({', '.join(q.name for q in left[:3])}).")
            self.summary[key] = len(core.jpg_stems(img))
            return ret
        for t in self._tanda_dirs(dngs):                  # tandas de un intento con Imagen: sus DNG vuelven
            self._merge_tanda(t)
        pend = self._pending_dngs(dngs, img)
        if not pend:
            self.detail.emit("Los JPEG ya estaban exportados.")
            quit_apps(["ImagenAI"] + _bridge_names())
            return ret
        from rawflow import imagen_ui
        self.progress.emit(-1)
        quit_apps(["ImagenAI"])
        self.status.emit(what.format(n=f"{len(pend):,}"))
        if len(pend) == len(list(dngs.glob("*.dng"))):
            imagen_ui.bridge_only(self.ev_dir, DNG_DIR, self.detail.emit, self.stopped, img, self.progress.emit)
        else:                                             # solo las que faltan
            t = self._new_tanda(dngs, pend)
            imagen_ui.bridge_only(self.ev_dir, f"{DNG_DIR}/{t.name}", self.detail.emit, self.stopped, img,
                                  self.progress.emit)
            self._merge_tanda(t)
        quit_apps(_bridge_names())
        left = self._pending_dngs(dngs, img)
        if left:
            raise RuntimeError(core.segun(len(left), "Bridge no exportó {n} foto[s]") + f" ({', '.join(q.name for q in left[:3])}).")
        self.summary[key] = len(core.jpg_stems(img))
        return ret

    def _shadow(self, dngs: Path) -> None:
        """(15-dic-2026, mejora 86) «Modo sombra»: Imagen ya editó; RawFlow mide qué habría puesto él en cada DNG y lo
        guarda junto a lo de Imagen (datos para aprender). Solo lee; si algo falla, el paso sigue igual."""
        try:
            from rawflow import nivelar, seleccion
            res = nivelar.shadow(sorted(dngs.glob("*.dng")), self.ev_dir.name, seleccion._data_dir() / "sombra",
                                 self.stopped)
            if res:
                self.detail.emit("   " + nivelar.shadow_text(res))
        except Exception as e:  # noqa: BLE001
            self.detail.emit(f"   (modo sombra: no se pudo medir: {type(e).__name__})")

    def _rawflow_edit(self):
        """(8-dic-2026) «Editar con RawFlow» en vez de Imagen: RawFlow pone en cada DNG los ajustes de Camera Raw que
        pondría Imagen (su perfil fijo, y la exposición, las altas luces y los blancos de cada foto: NIVELA las tomas;
        ver nivelar.py) y Bridge exporta los JPEG a «1 Original/Imagen AI», como siempre. Sin internet ni Imagen.
        Un DNG que ya trae ediciones (de Imagen o de RawFlow) se queda como está."""
        from rawflow import nivelar
        _, dngs, img, _ = self._f()
        for t in self._tanda_dirs(dngs):                  # tandas de un intento con Imagen: sus DNG vuelven
            self._merge_tanda(t)
        if self.dxo_path:
            falta = core.pending_raws(self.ev_dir, exts=core.dxo_extensions(self.dxo_path))
            if falta:                                     # DxO quedó a medias: no se edita sin esas fotos
                raise LaneFailed(f"Faltan {len(falta)} fotos por pasar por DxO.", STEP_DXO)
        todo = core.without_imagen(q for q in sorted(dngs.glob("*")) if q.suffix.lower() == ".dng")
        if todo:
            self.status.emit(f"RawFlow nivelando la exposición de {len(todo):,} fotos…")
            self.progress.emit(0.0)
            t0 = time.monotonic()
            cams: dict = {}
            n = nivelar.edit_files(todo, self.detail.emit, self.progress.emit, self.stopped, cams)
            if self.stopped():
                raise RuntimeError("Cancelado.")
            self.detail.emit(f"RawFlow: {n:,} fotos niveladas en {time.monotonic() - t0:.0f} s.")
            nota = nivelar.camera_note(cams)
            if nota:
                self.detail.emit("   " + nota)
        malos = self._drop_jpgs_without_imagen(img)       # JPEG exportados ANTES de los ajustes: se rehacen
        if malos:
            self.detail.emit(f"   {len(malos)} JPEG eran de antes de los ajustes: se exportan otra vez.")
        r = self._bridge_only(rf=True)
        if r != "done":
            return r
        malos = self._drop_jpgs_without_imagen(img)       # CANDADO: lo exportado lleva los ajustes, foto a foto
        if malos:
            raise RuntimeError(f"Bridge dejó {len(malos)} JPEG sin los ajustes de RawFlow ({', '.join(malos[:3])}): "
                               "se rehacen.")
        return "done"

    def _finals_without_retouch(self):
        """Retouch4me DESACTIVADO (doble clic en su paso): las fotos finales son los JPEG del paso 3 tal cual, copiados
        y numerados en «1 Original/Retouch4me» (las que ya estuvieran retocadas de antes se quedan)."""
        import shutil
        _, dngs, img, final = self._f()
        con_imagen = self._imagen_app() and STEP_IMG not in self.off
        if con_imagen:                                    # Imagen activado: el candado es el mismo
            malos = self._drop_jpgs_without_imagen(img)
            if malos:
                raise LaneFailed(core.segun(len(malos), "{n} foto[s] no [lleva|llevan] las ediciones de ") + f"{self._quien()} "
                                 f"({', '.join(malos[:3])}): no se entregan sin editar.", STEP_IMG)
        falta = self._pending_dngs(dngs, img)
        if falta:
            raise LaneFailed(f"Faltan {len(falta)} fotos por pasar por el paso de Imagen.", STEP_IMG)
        src = sorted(p for p in img.glob("*.jp*g") if not p.name.startswith(".")) if img.is_dir() else []
        if not src:
            raise RuntimeError("No hay JPEG del paso 3 para hacer las fotos finales.")
        if con_imagen:
            self._drop_finals_to_redo(final, img)
        final.mkdir(parents=True, exist_ok=True)
        antes = core.delivered_finals(self.ev_dir)
        fotos = new_finals(final, antes)
        if len(fotos) >= len(src):
            self._number_finals(final)
            self.detail.emit("Retouch4me desactivado: las fotos finales ya estaban.")
            return "off"
        if any(core.final_number(p) is not None for p in fotos):
            self._unnumber_finals(final, {p.stem.lower(): p for p in src}, antes)
        hechas = {p.stem.lower() for p in final.glob("*.jp*g")}
        nuevas = [p for p in src if p.stem.lower() not in hechas]
        quit_apps(["Retouch4me Arams"])
        self.status.emit(f"Retouch4me desactivado · {len(nuevas):,} fotos finales sin retocar…")
        for k, p in enumerate(nuevas, 1):
            shutil.copy2(p, final / p.name)
            self.progress.emit(k / len(nuevas))
        self._number_finals(final)
        self.summary["final"] = len(src)
        self.summary["sin_retocar"] = len(nuevas)
        self.detail.emit(f"Retouch4me desactivado: {len(nuevas):,} fotos finales tal como salieron del paso 3.")
        return "off"

    def _emit_check(self, i: int, state: str, text: str, short: str = ""):
        live.check(i, state, text)
        self.summary.setdefault("checks", {})[i] = (state, text)
        self.check.emit(i, state, text, short or text)

    def _verify_step(self, i: int, state: str):
        """Comprobación INDEPENDIENTE de lo que dejó cada paso en su carpeta (no de lo que dice el programa): se ve en
        el panel COMPROBADO de la pantalla de proceso y en las pastillas de la ventana («✓ 597 con Imagen»)."""
        try:
            raw, dngs, img, final = self._f()
            aparte = set(core.apartadas(self.ev_dir))
            goods = core.good_raws(self.ev_dir)
            if not goods:                               # (7-dic-2026) originales ya borrados: cuentan sus DNG
                goods = sorted(core.processed_stems(dngs))
            bad_dir = raw / core.BAD_SUBFOLDER
            n_bad = len([q for q in bad_dir.iterdir() if q.suffix.lower() in core.RAW_EXTENSIONS]) if bad_dir.is_dir() else 0
            n_dng = len([q for q in dngs.glob("*.dng") if core.dng_base(q) not in aparte]) if dngs.is_dir() else 0
            jpgs = [q for q in img.glob("*.jp*g") if not q.name.startswith(".")] if img.is_dir() else []
            fin = [q for q in final.glob("*.jp*g") if not q.name.startswith(".")] if final.is_dir() else []
            if i == STEP_MOVE:
                n, ya = len(goods) + n_bad, core.delivered_finals(self.ev_dir)
                res = ("ok", f"{n:,} fotos en «{RAW_DIR}» · copiadas y verificadas", f"{n:,} fotos")
                if ya:                                  # (23-dic-2026) segundo pase: decía «362 copiadas y verificadas» por 150
                    n = len(core.pending_dngs(self.ev_dir)) or len(core.good_raws(self.ev_dir))
                    res = ("ok", core.segun(n, "{n} foto[s] recuperada[s] o nueva[s] · [va|van]") + f" detrás de las {ya:,} ya entregadas",
                           core.segun(n, "{n} foto[s]"))
            elif i == STEP_SEL:
                if STEP_SEL in self.off:
                    res = ("off", f"desactivada · pasan las {len(goods):,}", "pasan todas")
                elif state == "skip":
                    res = ("off", "omitida en este equipo", "omitida")
                elif state == "off":                    # este equipo no puede analizar las fotos: no «✓ N buenas»
                    res = ("off", f"no disponible aquí · pasan las {len(goods):,}", "no disponible")
                else:
                    # (22-dic-2026) con 0 malas no se manda a mirar una carpeta que no existe
                    res = ("ok", f"{len(goods):,} buenas · {n_bad:,} malas (en «{RAW_DIR}/{core.BAD_SUBFOLDER}», "
                                 "con su motivo)" if n_bad else f"las {len(goods):,} son buenas · ninguna apartada",
                           f"{len(goods):,} buenas · {n_bad:,} malas")
            elif i == STEP_DXO:
                n, want = len(core.processed_stems(dngs)), max(0, len(goods) - len(aparte))
                # (14-dic-2026) y que sean los pedidos: DeepPRIME XD3, comprimidos en JPEG XL (los que menos pesan)
                todos = [q for q in dngs.glob("*.dng") if not q.name.startswith(".")] if dngs.is_dir() else []
                malas, mb = core.dng_quality(todos or core.named_dngs(self.ev_dir))
                que = (" · " + " · ".join(malas)) if malas else (f" · DeepPRIME XD3 comprimidos, {mb:.0f} MB de media"
                                                                  if mb >= 1 else "")
                res = ("ok" if n >= want and not malas else "warn",
                       f"{n:,} de {want:,} DNG completos" + (core.segun(len(aparte), " · {n} apartada[s]") if aparte else "") + que,
                       f"{n:,} DNG" if n >= want and not malas else
                       f"{n:,} de {want:,} DNG" if n < want else f"{n:,} DNG sin XD3 comprimido")
            elif i == STEP_IMG:
                if STEP_IMG in self.off:
                    res = ("off", f"desactivado · {len(jpgs):,} JPEG sin Imagen", "sin Imagen")
                elif state == "skip" and not jpgs:
                    res = ("off", "omitido en este equipo", "omitido")
                elif self._imagen_app():
                    sin = len(core.without_imagen(jpgs))
                    ok = not sin and len(jpgs) >= n_dng
                    q = self._quien()
                    res = ("ok" if ok else "warn", f"{len(jpgs) - sin:,} de {n_dng:,} con {q} · comprobadas una a una",
                           f"{len(jpgs) - sin:,} con {q}" if ok else f"{len(jpgs) - sin:,} de {n_dng:,} con {q}")
                else:
                    res = ("ok" if len(jpgs) >= n_dng else "warn", f"{len(jpgs):,} de {n_dng:,} JPEG de Imagen",
                           f"{len(jpgs):,} JPEG")
            elif i == STEP_RET:
                if STEP_RET in self.off:
                    res = ("off", f"desactivado · {len(fin):,} fotos sin retocar", "sin retocar")
                elif state == "skip" and not fin:
                    res = ("off", "omitido en este equipo", "omitido")
                else:
                    ok = len(fin) >= len(jpgs)
                    nn = [k for q in fin if (k := core.final_number(q)) is not None]
                    res = ("ok" if ok else "warn", f"{len(fin):,} retocadas · numeradas del {min(nn, default=1):,} al "
                           f"{max(nn, default=len(fin)):,}",
                           f"{len(fin):,} retocadas")
            elif i == STEP_LUM:
                lum = self.ev_dir / LUM_DIR
                n_lum = len(new_finals(lum, core.delivered_finals(self.ev_dir)))
                if STEP_LUM in self.off:
                    res = ("off", "desactivado · se entregan las de Retouch4me", "sin Luminar")
                elif not luminar_on(self.off):         # (4-dic-2026) el Mac: decía «4 de 4 con Luminar» sin Luminar
                    res = ("off", "Luminar Neo no está en este Mac · las de Retouch4me ya son las finales", "sin Luminar")
                elif state == "skip" and not n_lum:
                    res = ("off", "omitido en este equipo", "omitido")
                else:
                    ok = n_lum >= len(fin)
                    res = ("ok" if ok else "warn", f"{n_lum:,} de {len(fin):,} con Luminar en «{LUM_DIR}»",
                           f"{n_lum:,} con Luminar" if ok else f"{n_lum:,} de {len(fin):,}")
            elif i == STEP_PRES:
                if self._mini_busy():                  # (4.65) JPEGmini aún reemplaza fotos (con fecha nueva hasta
                    return                             # acabar): se comprueba al terminar JPEGmini, en el paso 8
                out = self.ev_dir / PRES_DIR
                vids = sorted(out.glob("*.mp4")) if out.is_dir() else []
                final = deliver_dir(self.ev_dir, self.off)
                if STEP_PRES in self.off:
                    res = ("off", "desactivado · sin presentación", "sin video")
                elif vids and presentation_current(out, final):
                    mb = sum(v.stat().st_size for v in vids) / 1e6
                    n_f = len([q for q in final.glob("*.jp*g") if not q.name.startswith(".")]) if final.is_dir() else 0
                    res = ("ok", f"horizontal y vertical · {mb:,.0f} MB · con las {n_f:,} finales · 3 s por foto",
                           "videos al día")
                elif state == "skip" and not fin:
                    res = ("off", "omitido en este equipo", "omitido")
                elif any(core.mp4_cut(v) for v in vids):   # (14-dic-2026) uno cortado a medias
                    rotos = ", ".join(v.name for v in vids if core.mp4_cut(v))
                    res = ("warn", f"video cortado a medias ({rotos}): «Reintentar» desde CineSlide lo rehace",
                           "video cortado")
                elif vids:                             # (4-dic-2026) hay videos, pero de ANTES de las fotos finales
                    res = ("warn", "la presentación es de antes de las fotos finales: «Reintentar» desde CineSlide la "
                                   "rehace", "video viejo")
                else:
                    res = ("warn", "sin presentación: «Reintentar» desde CineSlide", "sin video")
            elif i == STEP_MINI:
                final = deliver_dir(self.ev_dir, self.off)
                st = self.summary.get("jpegmini") or {}
                if STEP_MINI in self.off:
                    res = ("off", "desactivado · las fotos finales quedan a tamaño completo", "sin JPEGmini")
                elif state == "skip":                  # (4-dic) sin fotos finales no es «de este equipo»
                    hay = final.is_dir() and any(final.glob("*.jp*g"))
                    res = ("off", "omitido en este equipo" if hay else "sin fotos finales que aligerar", "omitido")
                else:
                    from rawflow import jpegmini_win
                    falta = len(jpegmini_win.pending(final))
                    n_f = len([q for q in final.glob("*.jp*g") if not q.name.startswith(".")]) if final.is_dir() else 0
                    if st.get("bytes_in"):
                        bi, bo = st["bytes_in"], st["bytes_out"]
                        txt = (f"{n_f:,} fotos · {bi / 1e9:,.2f} GB → {bo / 1e9:,.2f} GB (−{100 * (1 - bo / bi):.0f} %) · "
                               "mismas fotos, en su sitio")
                        short = f"−{100 * (1 - bo / bi):.0f} % de peso"
                    else:
                        txt, short = f"{n_f:,} fotos ya optimizadas", f"{n_f:,} optimizadas"
                    res = ("ok", txt, short) if not falta else ("warn", f"faltan {falta} por JPEGmini", f"faltan {falta}")
                    raro = core.finals_issues(final)      # (20-dic-2026, nº 158 y 159) fecha y perfil de color
                    if raro and res[0] == "ok":
                        res = ("warn", f"{txt} · ⚠ {raro}", short)
            else:
                return
            if res[0] == "ok" and (self.summary.get("enteras") or {}).get(i):   # (14-dic-2026) abiertas por el final
                res = (res[0], res[1] + " · enteras (ninguna cortada)", res[2])
            self._emit_check(i, *res)
        except Exception as e:  # noqa: BLE001
            # (21-dic-2026) antes se callaba: el panel COMPROBADO se quedaba sin ese paso y no se sabía por qué
            try:
                self.detail.emit(f"   (no pude comprobar el paso {i + 1}: {type(e).__name__}: "
                                 f"{str(e).splitlines()[0][:90] if str(e) else ''})")
            except Exception:  # noqa: BLE001
                pass

    @staticmethod
    def _quien() -> str:
        """Quién edita en el paso 4, para los textos: «RawFlow» o «Imagen» (8-dic-2026: con «Editar con RawFlow» la
        comprobación decía «21 de 21 con Imagen»)."""
        return "RawFlow" if editor() == "rawflow" else "Imagen"

    def _final_check(self):
        """Revisión final (después del candado): cuántas fotos finales y todas con Imagen."""
        _, _, _, final = self._f()
        ret, entrega = self.ev_dir / FINAL_DIR, deliver_dir(self.ev_dir, self.off)
        if ret.is_dir() and entrega.is_dir() and ret.resolve() != entrega.resolve():
            # (23-dic-2026) si Luminar se apagó a mitad, las retocadas se quedaban ahí: se daban por entregadas y se borraban
            faltan = sorted((p.name for p in new_finals(ret, core.delivered_finals(self.ev_dir)) if not (entrega / p.name).is_file()),
                            key=lambda n: (len(n), n))
            if faltan:
                raise LaneFailed(core.segun(len(faltan), "{n} foto[s] retocada[s] no [llegó|llegaron] a ")
                                 + f"«{entrega.name}» ({', '.join(faltan[:5])}): «Reintentar» la{'s' if len(faltan) > 1 else ''} pone.",
                                 STEP_RET)
        n = len([q for q in final.glob("*.jp*g") if not q.name.startswith(".")]) if final.is_dir() else 0
        if self._imagen_app() and STEP_IMG not in self.off:
            quien = self._quien()
            self._emit_check(STEP_FINAL, "ok", f"{n:,} de {n:,} fotos finales vienen de {quien}", f"{n:,} con {quien}")
        else:
            self._emit_check(STEP_FINAL, "ok", f"{n:,} fotos finales", f"{n:,} finales")

    def _audit_imagen(self):
        """Última comprobación antes de dar el evento por terminado: TODAS las fotos finales vienen de Imagen.
        Si alguna no, el evento no se entrega así: vuelve al paso 3 («Reintentar» las rehace)."""
        if not self._imagen_app() or STEP_IMG in self.off:   # Imagen desactivado a propósito: no se exige
            return
        _, _, img, final = self._f()
        if not final.is_dir():
            return
        srcs = {p.stem.lower(): p for p in img.glob("*.jp*g") if not p.name.startswith(".")}
        all_src_ok = not core.without_imagen(srcs.values())
        malas = [p for p in new_finals(final, core.delivered_finals(self.ev_dir)) if not self._final_ok(p, srcs, all_src_ok)]
        if malas:
            raise LaneFailed(core.segun(len(malas), "{n} [foto final|fotos finales] sin las ediciones de ") + f"{self._quien()} "
                             f"({', '.join(p.name for p in malas[:5])}): el evento no se entrega así. "
                             f"«Reintentar» las rehace con {self._quien()}.", STEP_IMG)

    # ---- al terminar
    def _finish_original(self):
        """(7-dic-2026, pedido: en «Original», solo las fotos de DxO) Con el evento entregado y revisado, cada RAW cuyo DNG está
        completo se borra para siempre (los de la memoria ya los quitó Mover), y los JPEG de paso también. (23-dic-2026: «los RAW
        sí elimínalos, lo que no debes son los DNG») Un DNG nunca: los de las apartadas quedan en «Fotos malas», con su motivo.
        Lo que DxO no reveló se queda. Si algo falla, avisa y no para el evento."""
        if not self.dxo_path or STEP_DXO in getattr(self, "off", ()):
            return
        final = core.bring_finals(self.ev_dir, deliver_dir(self.ev_dir, getattr(self, "off", ())))
        from rawflow import partes
        partes.apunta(self.ev_dir, getattr(self, "_had", 0))      # (si se corta desde aquí, antes de ponerles nombre, al reabrirlo se hace)
        try:
            n, freed, kept = core.finish_event(self.ev_dir, final)
        except Exception as e:  # noqa: BLE001
            self._warn(f"No pude borrar los RAW originales ({core.error_text(e, 80)}): siguen en «{RAW_DIR}».")
            return
        malas = len(core.bad_dngs(self.ev_dir))
        if n:
            self.summary["originales_borrados"] = n
            self.detail.emit(f"RAW originales borrados: {n:,} ({core.human_size(freed)} liberados) · quedan sus DNG de DxO"
                             + (core.segun(malas, " ({n} apartada[s], en ") + f"«{core.BAD_SUBFOLDER}»)" if malas else ""))
        if kept:
            self.summary["originales_quedan"] = kept
            self.detail.emit(f"{len(kept)} RAW sin DNG de DxO se quedan en «{RAW_DIR}» ({', '.join(kept[:3])}"
                             f"{'…' if len(kept) > 3 else ''})")
        try:                                    # (7-dic-2026, pedido) fuera los JPEG de paso
            k, size = core.clean_original(self.ev_dir, final)
        except Exception as e:  # noqa: BLE001
            self._warn(f"No pude limpiar «{RAW_DIR}» ({core.error_text(e, 80)}).")
            return
        abiertas = [d.name for d in (self.ev_dir / IMAGEN_DIR, self.ev_dir / JPEG_SIN_DIR, self.ev_dir / FINAL_DIR)
                    if d.is_dir() and d.resolve() != Path(final).resolve()
                    and not (d == self.ev_dir / FINAL_DIR and core.kept_retouched(self.ev_dir, final))]      # (esa no se quita a propósito)
        if abiertas:                            # (23-dic-2026) un visor con una foto abierta: se decía «quedan solo los DNG»
            self._warn(f"No pude quitar «{'», «'.join(abiertas)}» de «{RAW_DIR}»: algo de dentro está abierto en otro programa. "
                       "Las fotos finales están bien; ciérralo y bórrala tú.")
        if k:
            self.summary["limpieza_original"] = k
            self.detail.emit(f"«{RAW_DIR}»: fuera los JPEG de paso, de Bridge y Retouch4me ({k:,} archivos, "
                             f"{core.human_size(size)}) · quedan solo los DNG")

    def _tag_finals(self):
        """(17-dic-2026, «etiquetas en las fotos») Palabras clave en cada foto final: el momento (IA local), si es
        vertical u horizontal y el tipo de evento (ver etiquetas.py). En su sitio: mismo tamaño y fecha. Si falla,
        avisa y no para nada: las fotos están bien, solo sin etiquetas."""
        self._lugar = {}                       # (lo que la IA ve en cada foto, para _name_finals)
        if os.environ.get("RAWFLOW_ETIQUETAS") == "0":
            return
        try:
            from rawflow import etiquetas
            final = deliver_dir(self.ev_dir, getattr(self, "off", ()))
            antes = core.delivered_finals(self.ev_dir)             # (23-dic-2026) las ya entregadas llevan las suyas
            c = etiquetas.tag_folder(final, self.ev_dir.name, self.detail.emit,
                                     lambda: bool(getattr(self, "_stop", False)),
                                     solo={q.name for q in new_finals(final, antes)} if antes else None, lugar=self._lugar)
            if c:
                self.summary["etiquetas"] = c
        except Exception as e:  # noqa: BLE001
            self._warn(f"No pude poner las etiquetas en las fotos finales ({core.error_text(e, 80)}): "
                       "las fotos están bien, solo sin etiquetas.")

    def _name_finals(self, solo_acabar: bool = False):
        """(23-dic-2026, pedido: «renombra las fotos finales por 3 categorías: maquillaje, iglesia, recepción» · «Sí, siempre») Lo último del
        evento: hasta aquí todo va por número. Ver partes.py. Si falla, avisa: las fotos están bien, solo que numeradas."""
        off = getattr(self, "off", ())
        if STEP_DXO in off:
            return
        try:
            from rawflow import etiquetas, partes
            final, falta = deliver_dir(self.ev_dir, off), partes.pendiente(self.ev_dir)
            if solo_acabar and falta is None:
                partes.completar(self.ev_dir, final, bool(self.summary.get("dng_renombrados")))
                return
            if core._last_final(final) > core.delivered_finals(self.ev_dir):      # (no se pudo cerrar: al reabrirlo se sigue, y por número)
                return
            lugar, antes = dict(getattr(self, "_lugar", None) or {}), getattr(self, "_had", 0) if falta is None else falta
            if not antes and partes.toca(self.ev_dir.name):
                fotos = [q for q in final.glob("*.jp*g") if not q.name.startswith(".")]
                sin = sorted(q for q in fotos if q.name not in lugar)
                if len(fotos) >= partes.MINIMO and len(sin) > len(fotos) / 5:      # (sin etiquetas, o las de un pase que se cortó antes de
                    mo = etiquetas.momentos(sin, lambda: bool(getattr(self, "_stop", False)))      # nombrarlas: se miran solo para esto)
                    if getattr(self, "_stop", False) and not mo:      # («Parar» justo aquí: se nombran al reabrirlo)
                        self._warn("Las fotos finales siguen numeradas: lo paraste antes de ponerles su nombre (Maquillaje, Iglesia, Recepción). "
                                   "Para ponérselo, arrastra la carpeta del evento y pulsa «Seguir».")
                        return
                    if not mo and etiquetas.WHY.get("tipo") == "fallo":      # (la IA falló hoy: se quedaban numeradas para siempre)
                        partes.apunta(self.ev_dir, antes)
                        self._warn(f"Las fotos finales siguen numeradas: la IA local falló ({etiquetas.WHY.get('motivo', '')[:80]}). Para ponerles "
                                   "su nombre (Maquillaje, Iglesia, Recepción), arrastra la carpeta del evento y pulsa «Seguir».")
                        return
                    lugar.update({f.name: x for f, x in zip(sin, mo[3]) if x} if mo and len(mo) > 3 else {})
            cuenta = partes.al_terminar(self.ev_dir, final, lugar, antes, self.detail.emit)
            partes.pendiente(self.ev_dir, quita=True)
            if cuenta:
                self.summary["partes"] = cuenta
        except Exception as e:  # noqa: BLE001
            self._warn(f"No pude poner a las fotos finales el nombre de su parte ({core.error_text(e, 80)}): siguen numeradas.")

    def _in_order(self, final: Path) -> Path:
        """(23-dic-2026) CineSlide pone las fotos por su nombre: con «Iglesia 001.jpg» y «Maquillaje 001.jpg» el video empezaría en la
        iglesia. Una carpeta de paso con las mismas fotos (enlaces, o copias) numeradas por la hora; la de siempre si van numeradas."""
        import shutil
        from rawflow import partes
        orden = partes.en_orden(final)
        if not orden:
            return final
        d = self.ev_dir / f".presentacion-fotos-{int(time.time())}"
        d.mkdir()
        for i, q in enumerate(orden, 1):
            try:
                os.link(q, d / f"{i}{q.suffix.lower()}")
            except OSError:                                  # (un disco sin enlaces: exFAT, de red)
                shutil.copy2(q, d / f"{i}{q.suffix.lower()}")
        return d

    def _rename_dngs(self):
        """(14-dic-2026, pedido: «saca los DNGs de la carpeta y déjalos dentro de Original renombrados así: Boda - 5 dic
        2026 -1, -2, -3…») Solo con el evento entregado, revisado y limpio (sin JPEG de paso): cada DNG con el número de su
        foto final. Si algo falla, avisa y no para el evento."""
        off = getattr(self, "off", ())
        ya = core.delivered(self.ev_dir)       # (23-dic-2026, revisión) con un RAW que DxO no reveló, los demás se quedaban en «DNGs»
        if STEP_DXO in off or not (ya or event_cleaned(self.ev_dir, off)):
            return
        try:
            n, avisos = core.rename_dngs(self.ev_dir, deliver_dir(self.ev_dir, off), ya or None)
        except Exception as e:  # noqa: BLE001
            self._warn(f"No pude renombrar los DNG ({core.error_text(e, 80)}): siguen en «{DNG_DIR}».")
            return
        if n:
            self.summary["dng_renombrados"] = n
            self.detail.emit(f"«{RAW_DIR}»: {n:,} DNG sueltos con el nombre del evento («{self.ev_dir.name} -1.dng»…, "
                             "el número de su foto final)")
        for a in avisos[:3]:
            self.detail.emit(a)

    def _clean_traces(self):
        """Evento terminado bien: no deja rastro de trabajo (marcas internas, carpetas temporales, copias
        de Retouch4me), para que el siguiente evento empiece limpio."""
        import shutil
        dngs = self.ev_dir / DNG_DIR
        aparte = core.apartadas(self.ev_dir)                # quedan dichas en el resumen final, no en la carpeta
        if aparte:
            self.summary["apartadas"] = aparte
        for name in (".rawflow_imagen_ok", ".rawflow_imagen_proyecto", ".rawflow_tandas", core.APARTADAS):
            (dngs / name).unlink(missing_ok=True)
        for p in self.ev_dir.glob(".presentacion-*"):
            shutil.rmtree(p, ignore_errors=True)
        for t in self._tanda_dirs(dngs):                # tandas ya devueltas a «2 DNGs» (vacías)
            try:
                t.rmdir()
            except OSError:
                pass
        for d in (IMAGEN_DIR, JPEG_SIN_DIR):            # (23-dic-2026) lo de las fotos adelantadas, si quedó algo
            shutil.rmtree(self.ev_dir / d / ".rawflow_adelanto", ignore_errors=True)
        for p in list(self.ev_dir.rglob("*.part")) + list(self.ev_dir.rglob(".rf-*")):
            p.unlink(missing_ok=True)
        shutil.rmtree(core.carpeta.datos() / "retouch", ignore_errors=True)
        try:
            for d in dict.fromkeys(core._batch_dirs()):
                for p in d.glob("DxO-BatchFile-RawFlow-*") if d.exists() else []:
                    p.unlink()
        except Exception:  # noqa: BLE001
            pass

    def _close_apps(self):
        """Cierra las apps que usó el proceso (DxO, Imagen, Bridge, Retouch4me)."""
        if core.SYSTEM != "Darwin":
            return
        import subprocess
        self.detail.emit("Cerrando DxO, Imagen, Bridge y Retouch4me…")
        names = ["ImagenAI", "Retouch4me Arams"]
        names += [Path(p).stem for p in Path("/Applications").glob("Adobe Bridge*/Adobe Bridge*.app")]
        names += [Path(self.dxo_path).stem] if self.dxo_path else []
        names += [Path(p).stem for pat in ("DxO PureRAW*.app", "*/DxO PureRAW*.app")
                  for p in Path("/Applications").glob(pat)]
        names = list(dict.fromkeys(names))      # sin repetidos, en orden
        for n in names:
            try:
                subprocess.run(["osascript", "-e",
                                f'if application "{n}" is running then tell application "{n}" to quit'],
                               capture_output=True, timeout=20)
            except subprocess.TimeoutExpired:
                pass
        for _ in range(30):                     # esperar a que cierren solas (hasta 15 s)
            if not any(subprocess.run(["pgrep", "-x", n], capture_output=True).returncode == 0 for n in names):
                break
            time.sleep(0.5)
        else:
            for n in names:                     # la que siga colgada, se fuerza
                subprocess.run(["pkill", "-x", n], capture_output=True)
            time.sleep(1)
        kill_orphan_helpers()

    # ---- 1
    def _move(self):
        antes = len(self.summary.get("avisos", []))
        state = self._move_inner()
        note1(self.ev_dir, self.summary.get("avisos", [])[antes:], self.summary.get("sin_copiar") or (0, 0))
        return state

    def _move_inner(self):
        raw, *_ = self._f()
        if not self.files and self.start_at == STEP_MOVE:    # (23-dic-2026) la lista de su carpeta dice que faltan y
            job = core.move_job_left(self.ev_dir)            # nadie decidió seguir sin ellas: medio evento, nunca
            if job is not None:
                raise RuntimeError(move_missing_text(len(job[0]) + len(job[1])))
        if not self.files and getattr(self, "premoved", False) and any(raw.glob("*")):
            # (4.65) la memoria traía varios eventos y las fotos de este ya se copiaron mientras iba el anterior
            n = len(core.good_raws(self.ev_dir))
            self.summary["moved"] = n
            self.no_learn.add(STEP_MOVE)               # (no tardó nada: no es el tiempo de copiar)
            core.move_job_done(self.ev_dir)
            self._ya_reveladas({q.name for q in raw.glob("*.dng")})
            self._eject_now(f"{n:,} fotos ya en «{RAW_DIR}» (copiadas mientras se procesaba el evento anterior)")
            return "done"
        if not self.files:
            if any(raw.glob("*")):
                if self.start_at == STEP_MOVE:    # se retoma un evento que se paró MOVIENDO, ya sin la memoria delante
                    n = len(core.good_raws(self.ev_dir))
                    self._warn(f"El paso 1 se había quedado a medias: el evento sigue con las {n:,} fotos que ya "
                               f"estaban en «{RAW_DIR}». Si quedaron fotos en la memoria, no están incluidas.")
                return "skip"
            raise RuntimeError("No hay fotos RAW para mover.")
        t0 = time.monotonic()
        self.status.emit(f"Moviendo {len(self.files):,} fotos a «{RAW_DIR}»…")
        antes = core.move_job_left(self.ev_dir)              # de un intento anterior: las que ya no se esperan
        aqui = {(os.path.basename(f.path).lower(), f.size) for f in self.files}
        sin = [f for f in antes[1] if (os.path.basename(f.path).lower(), f.size) not in aqui] if antes else []
        if sin:
            self._warn(f"{'1 foto se quedó' if len(sin) == 1 else f'{len(sin):,} fotos se quedaron'} en una memoria que no "
                       "estaba puesta: el evento sigue sin ellas.")
        # (23-dic-2026) cómo está cada una AHORA: su memoria pudo volver con otra letra, o la borraste, la moviste o le
        # pusiste estrellas después de que RawFlow la leyera
        vols, roots = {f.vol for f in self.files if f.vol}, set(getattr(self, "copy_roots", ()))
        hay, perdidas, self.eject, self.copy_roots = (core.photos_left(self.ev_dir, self.files, self.eject, roots)
                                                      or ([], [], list(self.eject), roots))
        self.files = hay + perdidas
        eject, roots = list(self.eject), set(self.copy_roots)
        total = sum(f.size for f in hay) or 1
        core.move_job_save(self.ev_dir, self.files, eject, roots)       # (si se corta aquí, su carpeta sabe cuáles faltan)

        def prog(done: int, name: str):
            el = max(0.5, time.monotonic() - t0)
            speed = done / el
            eta = int((total - done) / speed) if speed else 0
            self.progress.emit(done / total)
            # (14-dic-2026) con la copia rápida (1,6 GB/s) salía «quedan 0 s» en cada foto: sin eso, solo si dice algo
            self.detail.emit(f"{name}  ·  {core.human_size(speed)}/s" + (f"  ·  quedan {left_str(eta)}" if eta >= 1 else ""))
            live.set("mover", f"{core.human_size(speed)}/s  ·  {core.human_size(done)} de {core.human_size(total)}")
            live.set_eta(STEP_MOVE, eta)

        # Para aprender la velocidad REAL de copia solo cuenta lo que viene de OTRO disco (la memoria, o una carpeta
        # arrastrada de otro disco). Lo que ya está en el disco del evento solo cambia de carpeta (11 GB en 8 s): anotado
        # como «copia» inflaba la velocidad y las tarjetas se estimaban un 20 % más rápidas de lo que son (30-nov-2026).
        dev, lejos_de = _device_of(raw), {}

        def lejos(f) -> bool:
            if f.drive not in lejos_de:
                lejos_de[f.drive] = f.drive in self.copy_roots or dev is None or _device_of(f.path) != dev
            return lejos_de[f.drive]
        slow = [f for f in hay if lejos(f)]
        self.work[STEP_MOVE] = (len(slow), sum(f.size for f in slow))

        pre = self._select_while_copying(len(slow))     # (4.65) la Selección IA mide mientras se copia
        de_otra = set()                                 # memorias que no son del evento, con sus mismas fotos

        def pasada(fotos, base=0):
            """Las de la memoria se mueven; las de una carpeta de OTRO disco se copian (el original se queda)."""
            st = core.CopyStats()
            for move in (True, False):
                grupo = [f for f in fotos if (f.drive not in self.copy_roots) == move]
                if not grupo or self._stop:
                    continue
                if st.disk_full or st.dest_gone:        # (ni se empiezan: siguen en su carpeta)
                    st.failed += len(grupo)
                    continue
                de_otra.update(f.drive for f in grupo if f.vol and f.vol not in vols)
                s = core.move_files_parallel(grupo, raw, lambda d, name, b=base: prog(b + d, name), self.stopped, move=move,
                                             on_file=pre.add if pre is not None else None)
                base += sum(f.size for f in grupo)
                s.copied, s.skipped, s.failed = s.copied + st.copied, s.skipped + st.skipped, s.failed + st.failed
                s.errors, s.kept, s.dest_gone = st.errors + s.errors, st.kept + s.kept, st.dest_gone or s.dest_gone
                st = s
            return st
        st = pasada(hay)
        # Las que no se leyeron, en otras pasadas mientras vayan saliendo. (23-dic-2026) Era UNA sola: si el lector se
        # soltaba dos veces, el evento seguía con las que dio tiempo a copiar y la memoria se expulsaba como terminada
        mal, fuera, faltaban, mirar = [], [], len(self.files) + 1, bool(st.failed or perdidas)
        while mirar and not self._stop and not st.disk_full and not st.dest_gone:
            left, perdidas, fuera = self._card_back(eject, roots, vols)
            ya = core.EventPhotos(self.ev_dir)
            mal = [f for f in left if not ya(f)]
            n = len(mal) + len(perdidas)
            if self._stop or fuera or not mal or n >= faltaban:
                break
            faltaban = n
            self.detail.emit(f"{len(mal):,} fotos no se leyeron bien: lo intento otra vez…" if len(mal) > 1 else
                             "1 foto no se leyó bien: lo intento otra vez…")
            time.sleep(2)
            s = pasada(left, max(0, total - sum(f.size for f in left)))
            s.copied, s.skipped = s.copied + st.copied, s.skipped + st.skipped
            st, mal, mirar = s, [], bool(s.failed)
        # (las copiadas que aún estaban en la memoria se cuentan otra vez al repetir la pasada: las hechas, por resta)
        faltan = len(perdidas) + (st.failed if st.disk_full else len(mal))
        hechas = st.copied + st.skipped if self._stop else len(self.files) - faltan
        self.summary["moved"] = hechas
        if self._stop:
            raise RuntimeError("Cancelado.")
        if st.disk_full:
            # (21-dic-2026) se llenó el disco a mitad: antes decía «no se pudieron leer de la memoria», seguía el
            # evento sin ellas (con el disco lleno, DxO fallaba después) y expulsaba la memoria. Ahora se para AQUÍ,
            # sin expulsarla, para liberar espacio y «Reintentar» (las ya copiadas se saltan)
            raise RuntimeError(disk_full_text(raw, hechas, faltan))
        if st.dest_gone:                          # (23-dic-2026) «El lector no deja leer 1,044 fotos», y era el disco
            raise RuntimeError(event_gone_text(self.ev_dir) + " De la memoria no se borró nada sin copiar.")
        if fuera:                                 # (23-dic-2026) seguía el evento con las que dio tiempo a copiar
            if all(core.card_there(f) for f in fuera):
                raise RuntimeError(move_missing_text(len(fuera), len(self.files), carpeta=Path(fuera[0].path).parent.name))
            raise RuntimeError(move_missing_text(len(fuera), len(self.files), "La memoria se desconectó mientras se copiaba"))
        if len(mal) > max(5, len(self.files) // 50):     # (23-dic-2026) tantas no son fotos malas: es el lector
            raise RuntimeError(f"El lector no deja leer {len(mal):,} de {len(self.files):,} fotos.\nPon la memoria en otro "
                               "lector o en otro puerto USB y pulsa «Reintentar»: copia solo las que faltan. (Para seguir "
                               "sin ellas, sácala antes de «Reintentar».)")
        if core.too_many_gone(len(perdidas), len(self.files)) and core.good_raws(self.ev_dir):
            raise RuntimeError(f"{len(perdidas):,} de las {len(self.files):,} fotos ya no están en su memoria: ¿las borraste o "
                               "las moviste?\nPulsa «Reintentar»: pregunta si seguir sin ellas.")
        if (mal or perdidas) and not core.good_raws(self.ev_dir):     # (23-dic-2026) antes, contando solo las de este
            raise RuntimeError(f"{len(mal)} fotos no se pudieron copiar:\n" + "\n".join(st.errors[:8]) if mal else       # intento
                               f"Ya no está en su memoria ninguna de las {len(perdidas):,} fotos: ¿las borraste o las moviste?")
        if mal or perdidas or sin:                # (para el resumen de la cola: ese evento no salió entero)
            self.summary["sin_copiar"] = (len(mal), len(perdidas) + len(sin))
        if mal:
            una = len(mal) == 1
            self._warn(f"{'1 foto no se pudo' if una else f'{len(mal)} fotos no se pudieron'} leer de la memoria y "
                       f"{'sigue' if una else 'siguen'} en ella ({', '.join(os.path.basename(f.path) for f in mal[:5])}): "
                       f"el resto del evento sigue sin {'ella' if una else 'ellas'}.")
        if perdidas:
            una = len(perdidas) == 1
            nombres = ", ".join(os.path.basename(f.path) for f in perdidas[:5]) + ("…" if len(perdidas) > 5 else "")
            self._warn(f"{'1 foto ya no estaba' if una else f'{len(perdidas):,} fotos ya no estaban'} en su memoria (¿"
                       f"{'la' if una else 'las'} borraste después de ponerla?): el evento sigue sin "
                       f"{'ella' if una else 'ellas'} ({nombres}).")
        if de_otra:
            self._warn("La memoria se soltó y las fotos que faltaban se copiaron de otra que tiene las mismas ("
                       + ", ".join(sorted(de_otra)) + "): esa no se ha tocado.")
        if st.kept:                               # copiadas, pero la memoria no deja borrar (seguro puesto, protegidas…)
            una = len(st.kept) == 1
            fuera_ya = not any(core.card_there(f) or not f.vol for f in st.kept)      # …o la sacaste antes de tiempo
            self._warn(f"{'1 foto se copió' if una else f'{len(st.kept):,} fotos se copiaron'} bien pero "
                       f"{'sigue' if una else 'siguen'} también en {'su' if fuera_ya else 'la'} memoria ("
                       + ("la sacaste antes de que terminara de borrarlas"[:-1 if una else None] if fuera_ya else
                          f"no deja {'borrarla' if una else 'borrarlas'}: ¿tiene el seguro puesto o "
                          f"{'está protegida' if una else 'están protegidas'}?")
                       + f"). {'Bórrala' if una else 'Bórralas'} tú antes de reutilizarla.")
        hint = ("" if STEP_MOVE in self.no_learn else        # (se esperó a la memoria: ese tiempo no es del lector)
                core.slow_reader_hint(self.work[STEP_MOVE][1], total, time.monotonic() - t0))
        if hint:                                  # (4.65, mejora 8) el lector es lo que frena el paso 1
            self.detail.emit(hint)
            self.summary["lector"] = hint
        core.move_job_done(self.ev_dir)
        self._ya_reveladas({os.path.basename(f.path) for f in self.files})
        if pre is not None:                       # (24-dic-2026) ya están todas: la IA acaba con ellas y suelta la tarjeta
            pre.no_more()
        self._eject_now(f"{hechas:,} fotos en «{RAW_DIR}»", {f.path for f in mal})

    def _ya_reveladas(self, nombres) -> None:
        """(26-dic-2026) Los DNG que ya hizo DxO (los de otro evento, para retocarlos otra vez): a «DNGs», que es donde los busca Imagen."""
        n = core.adopt_dxo_dngs(self.ev_dir, nombres)
        if n:
            con = n - len(core.without_imagen((self.ev_dir / DNG_DIR).glob("*.dng")))
            self.detail.emit(core.segun(n, "{n} foto[s] ya venía[|n] revelada[s] por DxO") + f": en «{DNG_DIR}», sin repetirla{'s' if n > 1 else ''}"
                             + (f" · {con:,} ya con las ediciones de Imagen" if con > 0 else "") + ".")

    def _card_back(self, eject, roots, vols):
        """(23-dic-2026) Las que no se leyeron: (las que se ven, para otra pasada; las que no; de estas, las de una memoria
        que no está puesta o de una carpeta que ya no existe). Si la memoria se soltó (el lector, el cable), espera un
        momento a que vuelva, con la letra que sea; si no vuelve y otra tiene las mismas fotos, valen las de esa."""
        t0, antes = time.monotonic(), None
        while True:
            left, lost, nuevo_eject, nuevas = (core.photos_left(self.ev_dir, self.files, eject, roots)
                                               or ([], [], eject, roots))
            fuera = core.card_missing(left, lost)
            sin = [f for f in fuera if not core.card_there(f)] + [f for f in left if f.vol and f.vol not in vols]
            espera = CARD_WAIT - (time.monotonic() - t0)
            if sin and espera > 0 and not self._stop:
                n, antes = len(sin), None
                self.no_learn.add(STEP_MOVE)
                self.detail.emit(f"⚠ La memoria se desconectó: {'falta 1 foto' if n == 1 else f'faltan {n:,} fotos'}. "
                                 f"Vuelve a ponerla y sigo solo ({espera:.0f} s)…")
                time.sleep(1)
                continue
            # «ya no está» vale si se ve igual dos veces: si la memoria volvía justo mientras se miraba, las de las
            # carpetas ya miradas pasaban por borradas
            ahora = sorted(f.path for f in lost)
            if lost and ahora != antes and not self._stop and espera > -15:
                antes = ahora
                time.sleep(1)
                continue
            self.eject, self.copy_roots = list(nuevo_eject), set(nuevas)
            return left, lost, fuera

    def _eject_now(self, msg: str = "", dichas=()):
        """Suelta las memorias de este evento en cuanto sus fotos ya están en el disco (y lo dice). (23-dic-2026) La que aún
        tiene fotos sin copiar, no: pudiste seguir disparando con ella después de ponerla en la cola, o es otra tarjeta en
        ese lector; y «ya puedes sacarla» suena a que está todo. `dichas`: las que ya se dijo que no se pudieron leer."""
        out, bad, items, ya = [], [], [], core.EventPhotos(self.ev_dir)
        for mp in core.own_cards(self.eject, self.files):     # soltar la memoria en cuanto se sacaron las fotos
            malas: list = []
            quedan = [f.path for f in core.scan_drive(mp, skip_events=True, unread=malas) if not ya(f)]
            if quedan or malas:
                name, n = Path(mp).name or str(mp).rstrip("\\/"), sum(q not in dichas for q in quedan)
                if n:
                    self._warn(core.segun(n, "En %s queda[|n] {n} foto[s] que no está[|n] en este evento: no la expulso. "
                                             "Cópiala[s] antes de borrar la memoria." % name))
                msg += f" · {name} no se expulsa: " + (core.segun(len(quedan), "queda[|n] {n} foto[s] sin copiar") if quedan else
                                                       "no se deja leer entera")
                continue
            self.detail.emit(f"Expulsando {Path(mp).name}…")
            if core.SYSTEM == "Darwin":           # desmontar sin expulsar: así se ve cuándo la retiras
                disk = core.release_drive(mp)
                ok = disk is not None
            else:
                dev = core.win_device_id(mp) if core.SYSTEM == "Windows" else ""
                disk, ok = "", core.eject_drive(mp)
                if ok and dev:                    # el aviso se queda hasta que la quitas de verdad: mientras el
                    present, _problem = core.win_devnode(dev)     # dispositivo siga en la lista (26-nov-2026: antes
                    # solo con el problema 47; si no, el aviso se iba a los 9 s)
                    disk = ("win:" + dev) if present else "wait:"
                elif ok and core.SYSTEM == "Windows":
                    disk = "wait:"                # no se sabe cuál es: el aviso se queda hasta que lo cierres tú
            (out if ok else bad).append(Path(mp).name)
            if ok:
                items.append({"name": Path(mp).name, "disk": disk or ""})
        if out:
            msg += f" · {', '.join(out)} expulsada{'s' if len(out) > 1 else ''}: ya puedes sacarla"
        if bad:
            msg += f" · no pude expulsar {', '.join(bad)} (expúlsala a mano)"
        self.detail.emit(msg)
        if items:
            import json
            self.ejected.emit(json.dumps(items, ensure_ascii=False))

    def _select_while_copying(self, n_slow: int):
        """(4.65, mejora 12) Windows: con 30 fotos o más que llegan de una memoria (o de otro disco), la Selección IA
        mide cada una en cuanto queda copiada; el paso 2 solo junta lo medido. 2 hilos: la copia va primero.
        Mac: su IA va en el ayudante rfui de una vez (sin esto). RAWFLOW_IA_AL_COPIAR=0 lo apaga."""
        if (core.SYSTEM != "Windows" or STEP_SEL in self.off or n_slow < 30
                or os.environ.get("RAWFLOW_IA_AL_COPIAR", "1") == "0"):
            return None
        try:
            from rawflow import seleccion
            if seleccion.engine() != "win":
                return None
            from rawflow import seleccion_win
            return seleccion_win.prefetch_start(2)
        except Exception:  # noqa: BLE001  (sin esto, el paso 2 mide todo como siempre)
            return None

    @staticmethod
    def _select_prefetch_stop():
        try:
            import sys
            mod = sys.modules.get("rawflow.seleccion_win")
            if mod is not None:
                mod.prefetch_stop()
        except Exception:  # noqa: BLE001
            pass

    # ---- 2
    def _select(self):
        try:
            state = self._select_inner()
            self._sel_antes = self._sel_dec = None  # (23-dic-2026) hecha: si el evento vuelve a este paso, de cero
            return state
        finally:
            self._select_prefetch_stop()            # (4.65) lo medido al copiar ya se usó (o ya no sirve)

    def _select_inner(self):
        """3 · Selección IA (Mac: IA de Apple; Windows: OpenCV, ver seleccion.engine): dentro de «1 Original», las tomas
        malas (y las repetidas) a «Fotos malas», con su motivo, y las buenas a «Fotos buenas». (7-dic-2026) Va después
        de DxO: el DNG de cada mala pasa a «Fotos malas/DxO»; Imagen, Bridge y Retouch4me SOLO trabajan con las buenas. Si la IA falla, NO para el evento: pasan todas."""
        from rawflow import seleccion
        raw, dngs, *_ = self._f()
        good = raw / core.GOOD_SUBFOLDER
        hechas = core.delivered(self.ev_dir)           # (23-dic-2026) las que un evento terminado ya entregó: ni se miran
        top = sorted(q for q in raw.iterdir() if q.is_file() and q.suffix.lower() in core.RAW_EXTENSIONS
                     and not q.name.startswith(".") and q.stem.lower() not in hechas
                     and not core.is_named_dng(q)) if raw.is_dir() else []
        motor = seleccion.engine()                     # «mac», «win» o «» (este equipo no puede analizar)
        off = STEP_SEL in self.off or not motor
        # (23-dic-2026) segundo intento: lo que el primero ya apartó cuenta, y lo que ya decidió no se decide otra vez
        antes, dec = getattr(self, "_sel_antes", None), getattr(self, "_sel_dec", None)
        if antes is None:
            self._sel_antes = {q.name for q, _ in seleccion.bad_photos(raw)}
        if not top and dec is None:
            core.park_bad_dngs(self.ev_dir)            # (las recuperadas a mano: su DNG vuelve con las buenas)
            if good.is_dir():
                self.detail.emit("Las fotos ya estaban separadas en buenas y malas.")
            return "off" if off else ("done" if good.is_dir() or core.processed_stems(dngs) else "skip")
        if off:                                        # desactivada: no se analiza; si ya había separación, a buenas
            if good.is_dir():
                seleccion.move_rest_to_good(raw)
                core.park_bad_dngs(self.ev_dir)
            self.detail.emit("Selección IA desactivada: pasan todas las fotos.")
            return "off"
        if dec is None:
            dec = self._select_decide(raw, motor, top, antes is None)
            if antes is not None:
                dec = {**{q.name: why for q, why in seleccion.bad_photos(raw) if q.name not in antes}, **dec}
            self._sel_dec = dec
        n_good = seleccion.move_rest_to_good(raw)          # las que quedan (las buenas) → «Fotos buenas»
        if antes is not None:
            n_good = len(core.good_raws(self.ev_dir))
        dec = self._review_bad(raw, dec)
        core.park_bad_dngs(self.ev_dir)                    # (7-dic-2026) el DNG de cada mala, aparte: Imagen no lo ve
        self.summary["descartadas"] = self.summary.get("descartadas", 0) + len(dec)
        self.summary.setdefault("malas", {}).update(dec)            # {foto: motivo}, para el resumen final
        self.detail.emit(f"Selección IA: {n_good:,} buenas · {len(dec):,} malas"
                         + (f" ({seleccion.summary(dec)}) en «{RAW_DIR}/{core.BAD_SUBFOLDER}», con su motivo; "
                            "se pueden recuperar" if dec else ""))
        return "done"

    def _select_decide(self, raw: Path, motor: str, top, first: bool = True) -> dict[str, str]:
        """Mira las fotos sueltas de «Original» y aparta las malas: {foto: motivo}. `first`: no es un reintento."""
        from rawflow import seleccion
        # (7-dic-2026) DxO ya va antes: las sueltas tienen DNG y se miran igual. (23-dic-2026) Menos las ya entregadas
        done: set = core.delivered(self.ev_dir) | {q.stem.lower() for q in core.named_dngs(self.ev_dir)}
        dec = {}
        try:
            rf = None                                  # Windows: sin ayudante (seleccion_win, dentro de RawFlow)
            if motor == "mac":
                from rawflow.imagen_ui import _rfui
                rf = _rfui()
            n_new = len([q for q in top if q.stem.lower() not in done])
            self.status.emit(f"Selección IA: separando {n_new:,} fotos en buenas y malas…")
            self.progress.emit(0.0)
            live.set("ia", f"analizando {n_new:,} fotos" + (" con la IA del Mac" if motor == "mac" else ""))
            t_sel = time.monotonic()
            dec = seleccion.run(raw, rf, done, self.detail.emit, self.stopped, self.progress.emit)
            if n_new and first and not self._stop:     # lo que tardó de verdad en mirarlas (sin la pausa de revisión):
                from rawflow.timing import record             # así su estimación sale de este equipo, no de un número fijo
                record("sel", n_new, 0, time.monotonic() - t_sel)
        except Exception as e:  # noqa: BLE001
            if self._stop or str(e) == "Cancelado.":
                raise RuntimeError("Cancelado.")
            if _real_apps():                          # (regla: ningún paso se salta) → se reintenta y, si no, se para
                why = core.error_text(e, 160)
                raise RuntimeError(f"Selección IA no pudo analizar las fotos ({why}).") from e
            self.detail.emit(f"(Selección IA no pudo analizar: {core.error_text(e, 80)}; pasan todas)")
        finally:
            live.set("ia", "")
        return dec

    REVIEW_MAX = 3600                  # s: tope de la pausa de revisión (la ventana ya sigue sola a los 2 min sin tocarla)

    def _review_bad(self, raw: Path, dec: dict[str, str]) -> dict[str, str]:
        """29-nov-2026 (pedido): antes de DxO, la ventana «Fotos malas» se abre sola para que veas lo apartado y
        recuperes lo que valga (una a una o por motivo). Si no la tocas en 2 min, sigue sola (ver la ventana). Las
        recuperadas pasan a «Fotos buenas» y entran en DxO como las demás; nunca se vuelven a apartar."""
        from rawflow import seleccion
        if not dec or not self.review_ui or self._stop:
            return dec
        self.review_done.clear()
        self.status.emit(f"{len(dec):,} apartada{'s' if len(dec) != 1 else ''} · revísalas en «Fotos malas» "
                         "(sigue sola en 2 min)")      # (22-dic-2026: con «Selección IA: » delante salía cortado)
        self.review.emit(str(self.ev_dir))
        t0 = time.monotonic()
        while not self.review_done.wait(0.5):
            if self._stop:
                raise RuntimeError("Cancelado.")
            if time.monotonic() - t0 > self.REVIEW_MAX:
                break
        quedan = {p.name for p, _ in seleccion.bad_photos(raw)}
        from rawflow.timing import record                     # la pausa real: cuenta en el tiempo estimado del paso 2
        # (23-dic-2026) con las que SIGUEN apartadas: de ahí sale cuántas quedan en tus eventos (timing.kept_history), y
        # las que recuperaste también se retocan
        record("revision", sum(k in quedan for k in dec), 0, time.monotonic() - t0)
        back = [k for k in dec if k not in quedan]
        if back:
            self.detail.emit(core.segun(len(back), "Fotos malas: {n} recuperada[s] por ti → «Fotos buenas» ([sigue|siguen] "
                                                   "con Imagen)"))
        return {k: v for k, v in dec.items() if k in quedan}

    # ---- 3
    def _dxo(self):
        _, dngs, *_ = self._f()
        if not self.dxo_path or not core.is_pureraw(self.dxo_path):
            raise RuntimeError("No encuentro DxO PureRAW (necesario para crear los DNG).")
        preset = core.ensure_preset_first(self.dxo_path, self.preset, destination=dngs)
        ok_ext = core.dxo_extensions(self.dxo_path)
        # (también los de «Fotos buenas»: tras la Selección IA ya no quedan sueltos en «1 Original»)
        other = sorted(p.name for p in core.good_raws(self.ev_dir) if p.suffix.lower() not in ok_ext)
        if other:
            exts = ", ".join(sorted({Path(n).suffix.upper() for n in other}))
            self.summary["dxo_unsupported"] = other
            self.detail.emit(f"{len(other)} RAW ({exts}) no son compatibles con PureRAW: se quedan en «Original».")
        low = ram_warning()                           # (20-dic-2026, nº 276) poca memoria libre: DxO irá lento
        if low:
            self.detail.emit(low)
        core.kill_pureraw_batches()       # un lote anterior de RawFlow vivo haría que PureRAW ignore el nuevo (y
        #                                   seguiría escribiendo DNG mientras aquí se mira cuáles faltan)
        n_rec = core.collect_dxo_dngs(self.ev_dir)    # Windows: DNG que PureRAW dejó junto a los RAW → «2 DNGs»
        if n_rec:
            self.detail.emit(f"{n_rec} DNG que DxO dejó junto a los originales: pasan a «{DNG_DIR}».")
        n_cut = core.remove_partial_dxo_dngs(self.ev_dir)   # Windows: DNG a medias junto a su RAW (DxO se cortó)
        broken = core.remove_broken_dngs(dngs)        # DNG cortados de un intento anterior: se rehacen
        if n_cut:
            self.detail.emit(f"{n_cut} DNG a medias que DxO dejó junto a los originales: se vuelven a hacer.")
        if broken:
            self.detail.emit(f"{len(broken)} DNG cortados de un intento anterior: se vuelven a hacer.")
        raws = core.pending_raws(self.ev_dir, exts=ok_ext)
        if not raws and other and not core.processed_stems(dngs) and not core.delivered_finals(self.ev_dir):
            raise RuntimeError(f"PureRAW no admite estos RAW ({exts}). Quedan en «Original».")
        if not raws:
            self.detail.emit("Los DNG ya estaban hechos.")
            return "done"
        stems = {Path(r).stem.lower() for r in raws}
        self.work[STEP_DXO] = (len(stems), _bytes(raws))   # al reanudar, DxO solo hace las que faltan
        tsize = self._tanda_plan(dngs, raws)          # evento grande: Imagen sube por tandas mientras DxO trabaja
        self.status.emit(f"DxO procesando {len(stems):,} fotos con {preset}…")
        core.BATCH_ALT[0] = STEP_DXO in getattr(self, "retried", ())
        batch = core.start_pureraw_batch(self.dxo_path, raws)
        if not tsize:                     # (por tandas, Imagen se abre al crear el primer proyecto)
            extra = [] if (_engine_ok() or STEP_RET in self.off) else _bridge_and_arams()[1:]
            prelaunch(*([] if STEP_IMG in self.off or editor() == "rawflow" else ["ImagenAI"]), *extra)
        self._dxo_clock = {}
        try:
            if tsize:
                self._dxo_with_uploads(dngs, stems, tsize)
            else:
                self._wait_dxo(dngs, stems, len(stems), self.stopped, emit=True)
        finally:
            self._dxo_clock = {}
            self._quit_dxo(batch)         # DxO terminado (o cortado): se cierra por completo, sin ventanas
        core.collect_dxo_dngs(self.ev_dir)
        broken = core.remove_broken_dngs(dngs)          # comprobación final: ningún DNG a medias
        if broken:
            raise RuntimeError(f"{len(broken)} DNG salieron cortados ({', '.join(broken[:3])}): se repiten.")
        self.summary["dngs"] = len(stems)

    def _quit_dxo(self, batch):
        """Cierra PureRAW del todo: el lote de RawFlow (y su ventanita «¡Listo!») y la app si quedó abierta."""
        core.close_pureraw_helper(batch)
        core.kill_pureraw_batches()
        names = list(dict.fromkeys(([Path(self.dxo_path).stem] if self.dxo_path else []) + ["DxO PureRAW 6"]))
        quit_apps(names, wait=8)

    def _wait_dxo(self, dngs: Path, stems: set, want: int, stop, emit: bool = True) -> set:
        """Espera a que DxO tenga `want` DNG completos de `stems`. Si DxO no avanza, mira si está parado en su aviso
        «Módulos ópticos DxO» (equipo nuevo) y lo acepta. Vigilante: DxO cerrado, o sin un DNG nuevo mucho más de lo
        normal → RuntimeError (se reintenta solo con los que faltan)."""
        clk = self.__dict__.setdefault("_dxo_clock", {})     # el ritmo se mide en todo el lote (no por espera)
        t0 = clk.setdefault("t0", time.monotonic())
        clk.setdefault("wall", time.time() - 5)              # (para leer el registro de PureRAW desde el lote)
        changed = time.monotonic()
        last, total = -1, len(stems)
        dlg_t = hide_t = 0.0
        dlg_resets = 0                                   # (21-dic-2026) avisos cerrados seguidos sin que DxO avance
        while True:
            if stop():
                raise RuntimeError("Cancelado.")
            if core.SYSTEM == "Windows" and time.monotonic() - hide_t > 0.4:
                hide_t = time.monotonic()                    # en silencio (26-nov-2026): DxO trabaja por lotes y en
                try:                                         # Windows nunca se mira su ventana: minimizada, sin foco
                    from rawflow import winscreen
                    winscreen.minimize_quiet(DXO_EXES)
                except Exception:  # noqa: BLE001
                    pass
            core.collect_dxo_dngs(self.ev_dir)               # Windows: PureRAW los deja junto al RAW
            done_set = stems & core.processed_stems(dngs)
            done = len(done_set)
            now = time.monotonic()
            self._maybe_prep_imagen(done, total)
            if done != last:
                last, changed = done, now
                dlg_resets = 0
                if emit and clk.get("shown") != done:        # al empezar otra espera no se repite la misma línea
                    clk["shown"] = done
                    eta = ""
                    pace = clk.setdefault("pace", Pace(30))
                    pace.add(done, now)
                    per = pace.per()
                    if done and per is None:
                        # (11-dic-2026) la 1.ª foto lleva el arranque de DxO (31 s): sin ritmo todavía (antes
                        # «31.1 s por foto · quedan 340:07» para un paso que tardó 30 min)
                        eta = "  ·  calculando el ritmo…"
                    elif done and per is not None:
                        # (ritmo de las últimas 30 fotos: sigue los cambios de velocidad, sin el arranque)
                        # (14-dic-2026) el «quedan» baja parejo (timing.Countdown): antes bailaba con cada foto
                        r = int(clk.setdefault("left", Countdown()).update(per * (total - done), now))
                        eta = f"  ·  {per:.1f} s por foto" + (f"  ·  quedan {left_str(r)}" if r else "")
                        live.set("dxo", f"{done:,} de {total:,} DNG  ·  {per:.1f} s/foto  ·  DeepPRIME XD3")
                        live.set_eta(STEP_DXO, r)
                    self.detail.emit(f"{done:,} / {total:,} DNG{eta}")
                    self.progress.emit(min(1.0, done / max(1, total)))
            if done >= want and core.files_settled(
                    [q for q in dngs.glob("*.dng") if core.dng_base(q) in done_set], 0.5):
                return done_set
            if now - changed > 12 and now - dlg_t > 6:      # ¿parado en un aviso de PureRAW?
                dlg_t = now
                gear = self._dxo_dialog(stop)
                if gear and gear.startswith("sesión: "):              # (21-dic-2026) pedía iniciar sesión
                    if gear[8:] != "ok":
                        raise RuntimeError(gear[8:])
                    self.detail.emit("DxO pedía iniciar sesión: entré con tu cuenta guardada y sigue…")
                    dlg_resets += 1
                    if dlg_resets <= DXO_DIALOG_RESETS:
                        changed = now
                elif gear and gear.startswith("aviso cerrado: "):     # (20-dic-2026) actualización, novedades…
                    self.detail.emit(f"DxO tenía un aviso delante: lo dejé para luego («{gear[15:]}») y sigue…")
                    # (21-dic-2026, revisión) solo las 3 primeras veces sin avanzar: si el «aviso» no se va (o no era
                    # un aviso), el vigilante sigue contando y salta «DxO dejó de avanzar» en vez de esperar sin fin
                    dlg_resets += 1
                    if dlg_resets <= DXO_DIALOG_RESETS:
                        changed = now
                elif gear:
                    self.detail.emit(f"DxO pidió el módulo óptico de «{gear}»: lo descarga y sigue…")
                    changed = now                            # la descarga lleva su tiempo: el vigilante empieza de nuevo
            per = (changed - t0) / done if done else 0
            if not done and now - changed > DXO_IDLE_AFTER and _dxo_idle(clk, now):
                # 26-nov-2026 (211 fotos): DxO se quedó 5 min quieto sin empezar y luego, reintentado, fue normal
                # (lo normal: el primer DNG a los 16-28 s). Si a los 90 s no hay ninguno Y DxO no hace nada (ni
                # procesador ni disco en 45 s), se reintenta ya; si está cargando o bajando algo, se espera como antes.
                raise RuntimeError(f"DxO no empezó (0 de {total}) y está parado: lo reinicio.")
            if now - changed > (max(180, per * 6) if done else 5 * 60):
                if not done:
                    raise RuntimeError(f"DxO no empezó (0 de {total}): mira si DxO PureRAW pide algo en su ventana.")
                raise RuntimeError(f"DxO dejó de avanzar ({done} de {total}): reintento con los que faltan.")
            alive = now - t0 > 25 and _running("PureRAWv6", "DxO PureRAW 6")
            if alive:
                clk["seen"] = True
            # (5.03, Mac 10-dic-2026: tres intentos de ~26 s, «DxO se cerró (0 de 760)») tras una actualización de
            # macOS o de DxO, la primera apertura tarda (macOS revisa la app) y PureRAW aún no existe a los 25 s: no
            # está «cerrado», está abriéndose. Si nunca se le vio abierto, se espera hasta DXO_OPEN_MAX.
            if now - t0 > 25 and not alive and not clk.get("seen") and now - t0 < DXO_OPEN_MAX:
                if not clk.get("slow_open"):
                    clk["slow_open"] = True
                    self.detail.emit("   DxO tarda en abrirse (macOS lo revisa tras una actualización): espero…")
                time.sleep(0.5)
                continue
            if now - t0 > 25 and not alive:
                if not clk.get("seen"):
                    raise RuntimeError(f"DxO PureRAW no llegó a abrirse en {int(DXO_OPEN_MAX)} s (0 de {total}): "
                                       "ábrelo una vez a mano por si pide algo y pulsa Reintentar.")
                why = _dxo_closed_why(clk.get("wall", 0.0))
                if why:                                      # (5.03) lo que dijo macOS, al registro (y al reporte)
                    self.detail.emit(f"   DxO PureRAW: {why}")
                if core.trailer_just_opened():               # (5.25) 16-dic 02:37: lo cerró el Tráiler al abrirse
                    self.detail.emit("   DxO PureRAW: lo cerró el Tráiler automático, que se acaba de abrir (al "
                                     "abrirse cierra DxO «para ir más rápido»). Sigo con las que faltan.")
                raise RuntimeError(f"DxO se cerró ({done} de {total} hechos): reintento con los que faltan.")
            time.sleep(0.5)

    def _dxo_dialog(self, stop):
        """Acepta el aviso «Módulos ópticos DxO» si está en pantalla (ver imagen_ui/imagen_win.dxo_modules_dialog)."""
        if core.SYSTEM == "Windows":                       # (7-dic-2026) antes solo en el Mac: en Windows el evento
            try:                                           # se paraba con 0 DNG y el aviso escondido (minimizado)
                from rawflow.imagen_win import dxo_modules_dialog as dlg_win, no_apps
                if no_apps() or _pureraw_started(self.__dict__.get("_dxo_clock", {}).get("wall", 0.0)):
                    return None                            # ya procesa: no se trae su ventana delante
                return dlg_win(stop)
            except Exception:  # noqa: BLE001
                return None
        if core.SYSTEM != "Darwin":
            return None
        try:
            from rawflow.imagen_ui import dxo_modules_dialog
            return dxo_modules_dialog(lambda m: None, stop)
        except Exception:  # noqa: BLE001
            return None

    # ---- por tandas: Imagen sube mientras DxO trabaja (nunca dos trabajos de GPU a la vez)
    def _tanda_plan(self, dngs: Path, raws: list[str]) -> int:
        """Fotos por tanda si este evento sube a Imagen por tandas mientras DxO trabaja; 0 = todo seguido. Solo en un
        evento nuevo (sin DNG, sin JPEG de Imagen, sin tandas a medias), en Mac con Imagen por su app."""
        from rawflow import imagen
        img = self.ev_dir / IMAGEN_DIR
        if STEP_IMG in self.off or editor() == "rawflow":    # Imagen desactivado (o edita RawFlow): nada que subir
            return 0
        if STEP_SEL not in self.off:                   # (7-dic-2026) la Selección IA va DESPUÉS de DxO: mientras DxO
            return 0                                   # trabaja aún no se sabe cuáles son las buenas (no se suben malas)
        if core.SYSTEM != "Darwin" or not Path("/Applications/ImagenAI.app").exists() or imagen.get_api_key():
            return 0
        if core.processed_stems(dngs) or core.jpg_stems(img) or self._tanda_dirs(dngs):
            return 0
        if any((dngs / m).exists() for m in (".rawflow_imagen_ok", ".rawflow_imagen_proyecto")):
            return 0
        return core.tanda_size(len(raws))

    def _dxo_with_uploads(self, dngs: Path, stems: set, tsize: int):
        """DxO procesa todo; cada vez que tiene `tsize` fotos nuevas listas, van a una «Tanda N» y su proyecto de
        Imagen empieza a SUBIR (red, no GPU) mientras DxO sigue. Cuando DxO termina, la última tanda."""
        assigned: set = set()
        total = len(stems)
        self.no_learn |= {STEP_DXO, STEP_IMG}         # tiempos de DxO e Imagen distintos de un evento seguido
        while True:
            want = min(total, len(assigned) + tsize)
            done = self._wait_dxo(dngs, stems, want, self.stopped, emit=True)
            last = len(done) >= total
            new = done - assigned
            if new and (len(new) >= tsize or last):
                files = sorted((q for q in dngs.glob("*.dng") if core.dng_base(q) in new),
                               key=lambda q: q.stat().st_mtime)
                if not last:
                    files = files[:tsize]             # tandas parejas; lo demás va en la siguiente
                t = self._new_tanda(dngs, files)
                assigned |= {core.dng_base(q) for q in files}
                self.summary["tandas"] = self.summary.get("tandas", 0) + 1
                self._start_upload(t, len(assigned), total)
            if last:
                return

    def _start_upload(self, t: Path, ready: int, total: int):
        """Crea el proyecto de Imagen de la tanda y lo deja subiendo; si algo falla, esa tanda se hace en el paso 3."""
        if os.environ.get("RAWFLOW_PRUEBA_SIN_IMAGEN") == "1":         # solo pruebas: no gastar en Imagen
            (t / ".rawflow_imagen_ok").write_text("prueba", encoding="utf-8")
            return
        from rawflow import imagen_ui
        try:
            name = imagen_ui.start_project(self.ev_dir, f"{DNG_DIR}/{t.name}", self.detail.emit, self.stopped,
                                           project=f"{t.name} {self.ev_dir.name}", photo_type=imagen_type())
            self.detail.emit(f"Imagen: «{name}» sube mientras DxO sigue ({ready} de {total} DNG listos).")
        except Exception as e:  # noqa: BLE001
            if self._stop or str(e) == "Cancelado.":
                raise RuntimeError("Cancelado.")
            self.detail.emit(f"   (Imagen: la {t.name.lower()} se sube al terminar DxO: {core.error_text(e, 70)})")

    @staticmethod
    def _tanda_dirs(dngs: Path) -> list[Path]:
        if not dngs.is_dir():
            return []
        return sorted((d for d in dngs.iterdir() if d.is_dir() and d.name.startswith(core.TANDA_PREFIX)),
                      key=lambda d: int(d.name[len(core.TANDA_PREFIX):]) if d.name[len(core.TANDA_PREFIX):].isdigit()
                      else 999)

    @staticmethod
    def _pending_dngs(dngs: Path, img: Path | None = None) -> list[Path]:
        """DNG de «1 Original/DNGs» que aún no tienen su JPEG de Imagen/Bridge en «Imagen AI» (sin las apartadas)."""
        ev = core.event_of_dngs(dngs)
        have = core.jpg_stems(img if img is not None else ev / IMAGEN_DIR)
        skip = core.apartadas(ev)
        return sorted(q for q in dngs.glob("*.dng") if core.dng_base(q) not in have and core.dng_base(q) not in skip)

    @staticmethod
    def _new_tanda(dngs: Path, files: list[Path]) -> Path:
        """«1 Original/DNGs/Tanda N» con enlaces a esos DNG (instantáneo, no ocupa disco). Imagen trabaja ahí.
        N nunca se repite en el evento (ni en los reintentos): cada tanda es un proyecto distinto en Imagen."""
        import shutil
        cnt = dngs / ".rawflow_tandas"
        try:
            i = int(cnt.read_text(encoding="utf-8").strip() or 0) + 1
        except (OSError, ValueError):
            i = 1
        while (dngs / f"{core.TANDA_PREFIX}{i}").exists():
            i += 1
        cnt.write_text(str(i), encoding="utf-8")
        t = dngs / f"{core.TANDA_PREFIX}{i}"
        t.mkdir()
        for f in files:
            try:
                os.link(f, t / f.name)
            except OSError:
                shutil.copy2(f, t / f.name)
        return t

    @staticmethod
    def _merge_tanda(t: Path):
        """Devuelve a «2 DNGs» los DNG de la tanda YA editados por Imagen (y cualquier .xmp que dejara) y borra la
        carpeta de la tanda. Si Imagen editó el archivo en su sitio, el enlace ya es el mismo archivo."""
        dngs = t.parent
        for p in sorted(t.iterdir()):
            if p.is_dir():
                continue
            if p.name.startswith("."):                       # marcas de RawFlow, .DS_Store…
                p.unlink(missing_ok=True)
                continue
            os.replace(p, dngs / p.name)
            if p.exists():                                   # era el mismo archivo (enlace): rename no hace nada
                p.unlink()
        try:
            t.rmdir()
        except OSError:
            pass

    def _edit_tanda(self, t: Path):
        """Imagen de una tanda: retoma su proyecto (o lo crea), espera la edición y la descarga. Sin Bridge."""
        from rawflow import imagen_ui
        if os.environ.get("RAWFLOW_PRUEBA_SIN_IMAGEN") == "1":
            (t / ".rawflow_imagen_ok").write_text("prueba", encoding="utf-8")
        imagen_ui.edit_only(self.ev_dir, f"{DNG_DIR}/{t.name}", self.detail.emit, self.stopped,
                            project=f"{t.name} {self.ev_dir.name}", photo_type=imagen_type(),
                            progress=self.progress.emit)
        pf = t / ".rawflow_imagen_proyecto"
        if pf.exists():
            name = pf.read_text(encoding="utf-8").strip()
            if name and name not in self._to_archive:
                self._to_archive.append(name)

    _BRIDGE_N = re.compile(r"Bridge: [\d.,]+ de ([\d.,]+) JPEG")
    # (22-dic-2026, boda real: «Imagen AI editando 682 fotos…» mientras ni siquiera podía entrar en Imagen; y en «XV años -
    # 19 dic», los 6 min que tardó en subir) lo que dice su detalle → el estado grande. {n}: «682 fotos» o «las fotos»
    _IMG_PHASES = (("Imagen: abriendo la app", "Abriendo Imagen AI…"),
                   ("Imagen: pide iniciar sesión", "Entrando en Imagen AI con tu cuenta…"),
                   ("Imagen: compruebo el perfil", "Imagen AI: comprobando tu perfil…"),
                   ("Imagen: el perfil «", "Imagen AI: poniendo tu perfil…"),
                   ("Imagen: retomo el proyecto", "Imagen AI: sigo con el proyecto que ya tenía {n}…"),
                   ("Imagen: creando el proyecto", "Imagen AI: creando el proyecto con {n}…"),
                   ("Imagen: subiendo y editando", "Subiendo {n} a Imagen AI…"),
                   ("Subiendo a Imagen:", "Subiendo {n} a Imagen AI…"),
                   ("Imagen editando en la nube", "Imagen AI editando {n} en la nube…"),
                   ("Imagen: descargando ediciones", "Imagen AI descargando las ediciones…"))

    def _imagen_begin(self, n: int) -> None:
        """Empieza un intento del paso 4 con `n` fotos: el estado parte de cero («Preparando…») y sigue al detalle."""
        self._img_total, self._img_said = n, None
        self.status.emit("Preparando Imagen AI…")

    def _imagen_detail(self, t: str):
        """El detalle del paso 4 y, con él, EN QUÉ va de verdad. (20-dic-2026, el usuario: «ya empezó a exportar de
        Bridge y todavía decía que estaba en Imagen… eso no son datos reales») El paso son dos programas y el estado se
        quedaba en «Imagen AI editando 479 fotos…» los 11 min que exporta Bridge. Ahora el estado sigue a lo que pasa:
        descargando las ediciones, y luego Bridge exportando (con cuántos JPEG en cuanto los cuenta)."""
        self.detail.emit(t)
        s = (t or "").strip()
        total = getattr(self, "_img_total", 0) or 0
        new = next((txt.format(n=f"{total:,} foto{'s' if total != 1 else ''}" if total else "las fotos")
                    for ini, txt in Pipeline._IMG_PHASES if s.startswith(ini)), None)
        if s.startswith("Bridge: exportando JPEG"):
            new = "Bridge exportando los JPEG…"
        elif s.startswith("Bridge: "):
            m = self._BRIDGE_N.match(s)
            if m:
                new = f"Bridge exportando {m.group(1)} JPEG…"
        if new and new != getattr(self, "_img_said", None):               # (una vez por fase, no en cada foto)
            self._img_said = new
            self.status.emit(new)

    def _finish_imagen(self, dngs: Path):
        """Imagen y Bridge terminaron: archivar sus proyectos en Imagen (la lista queda limpia) y CERRAR los dos."""
        from rawflow import imagen_ui
        pf = dngs / ".rawflow_imagen_proyecto"
        if pf.exists():
            name = pf.read_text(encoding="utf-8").strip()
            if name and name not in self._to_archive:
                self._to_archive.append(name)
        for name in list(self._to_archive):
            if self._stop:
                break
            try:
                if imagen_ui.archive_project(imagen_ui.Screen(self.detail.emit, self.stopped), name):
                    self._to_archive.remove(name)
                    if pf.exists() and pf.read_text(encoding="utf-8").strip() == name:
                        pf.unlink(missing_ok=True)
            except Exception as e:  # noqa: BLE001
                self.detail.emit(f"   (no pude archivar «{name}» en Imagen: {e})")
        quit_apps(["ImagenAI"] + _bridge_names())

    def _ahead_start(self) -> None:
        """(23-dic-2026) Mientras Bridge exporta, un motor de Retouch4me va retocando las fotos que ya salieron (ver
        retouch_engine.Ahead). Solo en Windows y con el evento aún sin ninguna retocada. Apagado de fábrica hasta medirlo
        con Bridge en un evento real: ⚙ › General lo enciende (RAWFLOW_ADELANTO=1)."""
        old = getattr(self, "_ahead", None)
        if old is not None and old.alive():           # (un reintento, y aún no había empezado a trabajar: sigue el mismo)
            return
        self._ahead = None
        if (core.SYSTEM != "Windows" or STEP_RET in self.off or not _real_apps()
                or os.environ.get("RAWFLOW_ADELANTO") != "1"):
            return
        try:
            from rawflow import retouch_engine
            _, dngs, img, final = self._f()
            if (not (final.is_dir() and any(final.glob("*.jp*g"))) and retouch_engine.ahead_allowed(img)
                    and retouch_engine.usable()[0]):
                self._ahead = retouch_engine.Ahead(img, final, len(list(dngs.glob("*.dng"))), self.detail.emit,
                                                   self.stopped).start()
        except Exception as e:  # noqa: BLE001  (es un adelanto: si no se puede, Retouch4me las hace en su paso)
            self.detail.emit(f"   (Retouch4me no pudo adelantar fotos: {core.error_text(e, 100)})")

    def _ahead_quit(self) -> None:
        """(23-dic-2026, revisión independiente) Bridge falló con Retouch4me adelantando fotos: por si era él quien
        estorbaba, el intento siguiente (y «Reintentar») va solo. Con él, los 4 intentos caían igual y el evento se
        paraba en Imagen; antes del adelanto el segundo salía."""
        a = getattr(self, "_ahead", None)
        if a is not None:                              # (aunque no hubiera arrancado: con Bridge cerrado para reintentar, la
            a.quit()                                   # tarjeta queda libre y se la quedaba el motor antes que él)
            self._ahead = None
            if a.worked:
                self.detail.emit("   (Retouch4me deja de adelantar fotos: Bridge va solo en el intento siguiente)")

    # ---- 4
    def _imagen(self):
        if core.delivered_finals(self.ev_dir) and not core.pending_dngs(self.ev_dir):
            self.detail.emit("Ninguna foto nueva que editar: las que había ya están entregadas.")
            return "done"
        if STEP_IMG in self.off:
            return self._bridge_only()
        if editor() == "rawflow":                         # (8-dic-2026) sin Imagen: edita RawFlow
            return self._rawflow_edit()
        _, dngs, img, _ = self._f()
        a = getattr(self, "_ahead", None)
        if STEP_RET not in self.off and _real_apps() and not (a is not None and a.alive()):
            # (4.65) Retouch4me prepara su motor mientras Imagen va por la nube (la tarjeta gráfica está libre); solo si
            # Imagen trabaja y su motor no está ya adelantando fotos (un reintento de Bridge)
            try:
                if self._pending_dngs(dngs, img):
                    from rawflow import retouch_engine
                    retouch_engine.warm_up(self.detail.emit)
            except Exception as e:  # noqa: BLE001  (21-dic-2026: que quede dicho; Retouch4me arrancará en su paso)
                self.detail.emit(f"   (Retouch4me no se pudo preparar mientras Imagen trabaja: {type(e).__name__}; "
                                 "arrancará en su paso)")
        from rawflow import imagen, imagen_ui
        if core.SYSTEM != "Darwin" and not imagen.get_api_key():
            from rawflow import imagen_win                        # Windows sin clave API: la app ImagenAI + Bridge
            if core.SYSTEM != "Windows" or not imagen_win.available() or not imagen_win.bridge_path():
                if _real_apps() and core.SYSTEM == "Windows":
                    raise SetupMissing("Imagen AI: falta la app ImagenAI con Adobe Bridge (o una clave API, botón "
                                       "«Imagen AI»). Instálala, o desactiva Imagen en ⚙ › Pasos de este evento, y pulsa "
                                       "Reintentar (ningún paso se salta).")
                self.detail.emit("Imagen AI: falta la app ImagenAI con Adobe Bridge, o una clave API (botón «Imagen AI»): "
                                 "paso omitido.")
                return "skip"
            hechos = [p for p in dngs.glob("*") if p.suffix.lower() == ".dng"]
            if hechos and not self._pending_dngs(dngs, img) and not core.without_imagen(hechos):
                self.detail.emit("Imagen ya estaba hecho.")
                return "done"
            self.progress.emit(-1)
            Pipeline._imagen_begin(self, len(hechos))
            tipo = imagen_type()
            self._prep_result("imagen", timeout=150)       # (se abrió mientras DxO acababa: que termine antes)
            Pipeline._ahead_start(self)                    # (23-dic-2026) Retouch4me, con las que Bridge vaya sacando
            imagen_win.run(self.ev_dir, DNG_DIR, self._imagen_detail, should_stop=self.stopped, photo_type=tipo,
                           out_dir=img, progress=self.progress.emit,
                           charge_ok=os.environ.get("RAWFLOW_PRUEBA_SIN_COBRO") != "1")   # solo pruebas: no descargar
            malos = self._drop_jpgs_without_imagen(img)       # CANDADO: lo exportado lleva Imagen, foto a foto
            if malos:
                raise RuntimeError(f"Bridge dejó {len(malos)} JPEG sin las ediciones de Imagen "
                                   f"({', '.join(malos[:3])}): se rehacen.")
            self.summary["imagen"] = len(core.jpg_stems(img))
            left = self._pending_dngs(dngs, img)
            if left:
                raise RuntimeError(core.segun(len(left), "Bridge no exportó {n} foto[s]") + f" ({', '.join(q.name for q in left[:3])}).")
            return "done"
        n_dng = len([p for p in dngs.glob("*") if p.suffix.lower() == ".dng"])
        mac_ui = core.SYSTEM == "Darwin" and not imagen.get_api_key() and Path("/Applications/ImagenAI.app").exists()
        if not mac_ui:                                       # Windows / clave API: como siempre
            if img.is_dir() and len(list(img.glob("*.jp*g"))) >= n_dng > 0:
                self.detail.emit("Imagen ya estaba hecho.")
                return "done"
            self.progress.emit(-1)
            self.status.emit(f"Imagen AI editando {n_dng:,} fotos…" if n_dng else "Imagen AI editando…")
            if imagen.get_api_key():
                st = core.user_settings()                 # perfil y tipo elegidos en «Configurar Imagen»
                imagen.edit_event(self.ev_dir, DNG_DIR, self.detail.emit, self.progress.emit,
                                  profile_name=str(st.value("imagen_profile", imagen.DEFAULT_PROFILE)),
                                  photo_type=imagen_type(),
                                  should_stop=self.stopped, out_dir=img)
            else:
                raise RuntimeError("No encuentro la app ImagenAI ni una clave API de Imagen.")
            self.summary["imagen"] = len(list(img.glob("*.jp*g")))
            return "done"
        if self.dxo_path:
            falta = core.pending_raws(self.ev_dir, exts=core.dxo_extensions(self.dxo_path))
            if falta:                                         # DxO quedó a medias: Imagen no puede ir sin esas fotos
                raise LaneFailed(f"Faltan {len(falta)} fotos por pasar por DxO.", STEP_DXO)
        malos = self._drop_jpgs_without_imagen(img)       # CANDADO: exportados sin Imagen → se rehacen
        if malos:
            self._warn(f"{len(malos)} JPEG estaban sin las ediciones de Imagen ({', '.join(malos[:3])}"
                       f"{'…' if len(malos) > 3 else ''}): se rehacen con Imagen.")
        sin_ed = set(core.without_imagen(dngs.glob("*.dng")))
        if sin_ed:                                        # la marca «Imagen ya editó» no vale si falta alguna
            (dngs / ".rawflow_imagen_ok").unlink(missing_ok=True)
        tandas, pend = self._tanda_dirs(dngs), self._pending_dngs(dngs, img)
        if not tandas and not pend and n_dng > 0:
            self.detail.emit("Imagen ya estaba hecho.")
            quit_apps(["ImagenAI"] + _bridge_names())
            return "done"
        self.progress.emit(-1)
        some_done = bool(core.jpg_stems(img))
        if tandas or (pend and some_done):
            in_tandas = {core.dng_base(q) for t in tandas for q in t.glob("*.dng")}
            loose = [q for q in pend if core.dng_base(q) not in in_tandas]
            if loose:                                         # lo que falta y no está en ninguna tanda: una más
                hechos = [q for q in loose if q not in sin_ed]    # ya con Imagen (comprobado): solo Bridge
                for grupo in (hechos, [q for q in loose if q in sin_ed]):
                    if not grupo:
                        continue
                    t = self._new_tanda(dngs, grupo)
                    if grupo is hechos:
                        (t / ".rawflow_imagen_ok").write_text("ok", encoding="utf-8")
                    tandas = tandas + [t]
            for t in tandas:                                  # ediciones de cada tanda (ya subidas mientras DxO)
                self.status.emit(f"Imagen AI: ediciones de la {t.name.lower()}…")
                self._edit_tanda(t)
            self.status.emit("Bridge exportando los JPEG…")
            if some_done:                                     # reintento: Bridge solo con lo que falta
                for t in tandas:
                    imagen_ui.run(self.ev_dir, f"{DNG_DIR}/{t.name}", self.detail.emit, should_stop=self.stopped,
                                  photo_type=imagen_type(), out_dir=img, progress=self.progress.emit, archive=False)
                    self._merge_tanda(t)
            else:                                             # evento nuevo por tandas: TODO a «2 DNGs» y UN Bridge
                for t in tandas:
                    self._merge_tanda(t)
                sin = core.without_imagen(dngs.glob("*.dng"))
                if sin:                                       # nunca a Bridge sin Imagen: esas, a su propia tanda
                    t = self._new_tanda(dngs, sin)
                    raise RuntimeError(f"{len(sin)} DNG sin las ediciones de Imagen: se piden en la {t.name.lower()}.")
                (dngs / ".rawflow_imagen_ok").write_text(time.strftime("%Y-%m-%d %H:%M"), encoding="utf-8")
                imagen_ui.run(self.ev_dir, DNG_DIR, self.detail.emit, should_stop=self.stopped, out_dir=img,
                              photo_type=imagen_type(), progress=self.progress.emit, archive=False)
        else:
            Pipeline._imagen_begin(self, n_dng)
            imagen_ui.run(self.ev_dir, DNG_DIR, self._imagen_detail, should_stop=self.stopped, out_dir=img,
                          photo_type=imagen_type(), progress=self.progress.emit, archive=False)
        self._finish_imagen(dngs)                             # archivar y cerrar Imagen y Bridge
        malos = self._drop_jpgs_without_imagen(img)           # CANDADO: lo exportado lleva Imagen, foto a foto
        if malos:
            raise RuntimeError(f"Bridge dejó {len(malos)} JPEG sin las ediciones de Imagen ({', '.join(malos[:3])}): "
                               "se rehacen.")
        self.summary["imagen"] = len(core.jpg_stems(img))
        self._shadow(dngs)                                    # (15-dic-2026, mejora 86) RawFlow a la sombra de Imagen
        left = self._pending_dngs(dngs, img)                  # ¿Bridge se dejó alguna? → reintento solo con esas
        if left:
            raise RuntimeError(core.segun(len(left), "Bridge no exportó {n} foto[s]") + f" ({', '.join(q.name for q in left[:3])}).")

    # ---- 5
    def _retouch(self):
        _, dngs, img, final = self._f()
        ahead, self._ahead = getattr(self, "_ahead", None), None
        if ahead is not None and ahead.alive():       # (23-dic-2026) el que adelantaba acaba la foto que tiene y cierra
            self.status.emit("Retouch4me acabando la foto que adelantaba…")
            ahead.finish()
        from rawflow import arams_ui
        no_mac = core.SYSTEM != "Darwin"
        if no_mac and STEP_RET not in self.off:   # Windows: solo por el motor directo (sin la ventana de Arams)
            from rawflow import retouch_engine as _re
            ok_w, why_w = _re.usable() if core.SYSTEM == "Windows" else (False, "solo en Mac y Windows")
            for _ in range(4):                    # la base de datos de Arams puede estar ocupada un momento (Arams
                if ok_w or not str(why_w).startswith("no pude leer"):   # guardando): eso no es que falte algo
                    break
                time.sleep(3)
                ok_w, why_w = _re.usable()
            if not ok_w:
                if not not_installed(why_w):
                    raise SetupMissing(f"Retouch4me: {why_w}. Arréglalo en Arams (o desactiva Retouch4me con doble "
                                       "clic en su paso) y pulsa Reintentar.")
                if _real_apps() and core.SYSTEM == "Windows":
                    raise SetupMissing(f"Retouch4me: {why_w}. Instálalo, o desactiva Retouch4me en ⚙ › Pasos de "
                                       "este evento, y pulsa Reintentar (ningún paso se salta).")
                self.detail.emit(f"Retouch4me automático no disponible en este equipo ({why_w}): paso omitido.")
                return "skip"
            if not core.jpg_stems(img):           # Imagen se omitió (sin clave API): no hay nada que retocar
                self.detail.emit("No hay JPEG de Imagen AI que retocar (ese paso se omitió): paso omitido.")
                return "skip"
        if STEP_RET in self.off:
            return self._finals_without_retouch()
        if not no_mac and not arams_ui.APP_PATH.exists():
            raise RuntimeError("No encuentro Retouch4me Arams.")
        if self._imagen_app() and STEP_IMG not in self.off:   # CANDADO: Retouch4me JAMÁS con una foto sin Imagen
            malos = self._drop_jpgs_without_imagen(img)
            if malos:
                raise LaneFailed(core.segun(len(malos), "{n} foto[s] no [lleva|llevan] las ediciones de ")
                                 + f"{self._quien()} ({', '.join(malos[:3])}"
                                 f"{'…' if len(malos) > 3 else ''}): no se retocan sin editar.", STEP_IMG)
        falta = self._pending_dngs(dngs, img)
        if falta:                                 # DNG sin su JPEG de Imagen/Bridge: eso no lo arregla Retouch4me
            raise LaneFailed(f"Faltan {len(falta)} fotos por pasar por Imagen/Bridge.", STEP_IMG)
        src = sorted(img.glob("*.jp*g"))
        if self._imagen_app() and STEP_IMG not in self.off:
            self._drop_finals_to_redo(final, img)             # finales sin Imagen / de un JPEG ya rehecho
        antes = core.delivered_finals(self.ev_dir)            # (23-dic-2026) 1.jpg … N.jpg ya entregadas: ni cuentan ni se tocan
        if src and len(new_finals(final, antes)) >= len(src):
            self._number_finals(final)
            self.detail.emit("Las fotos finales ya estaban retocadas.")
            return "done"
        if any(core.final_number(p) is not None for p in new_finals(final, antes)):
            try:                                      # ya numeradas y falta alguna: que se llamen como su foto,
                self._unnumber_finals(final, {p.stem.lower(): p for p in src}, antes)   # así SOLO se hace la que falta
            except RuntimeError:
                # No se sabe de qué foto es cada final numerada: se rehacen TODAS. Las numeradas de antes se quitan:
                # si se quedaran, al numerar otra vez se juntarían con las nuevas y cada foto saldría DOS veces.
                viejas = [p for p in new_finals(final, antes) if core.final_number(p) is not None]
                for p in viejas:
                    p.unlink(missing_ok=True)
                self.detail.emit(f"No se sabe de qué foto es cada una de las {len(viejas)} finales numeradas: "
                                 "se rehacen todas (sin duplicar ninguna).")
        try:                                      # (23-dic-2026) las que se adelantaron mientras Bridge exportaba
            from rawflow import retouch_engine
            retouch_engine.hand_over(img, final, self.detail.emit)
        except Exception as e:  # noqa: BLE001
            self.detail.emit(f"   (no pude usar las fotos adelantadas: {core.error_text(e, 100)}; se hacen ahora)")
        hechas = {p.stem.lower() for p in final.glob("*.jp*g")} if final.is_dir() else set()
        todo = [p for p in src if p.stem.lower() not in hechas]
        self.work[STEP_RET] = (len(todo), _bytes(todo))   # el motor se salta las que ya estaban retocadas
        self.progress.emit(-1)
        # nada más abierto: Retouch4me tiene la GPU (y la memoria) para él solo
        quit_apps(["ImagenAI", "Retouch4me Arams"] + _bridge_names(), wait=8)
        from rawflow import retouch_engine
        ok, why = retouch_engine.usable()
        n = None
        if ok:                                    # motor directo: mismo resultado que Arams, sin ventana ni clics
            self.status.emit(f"Retouch4me retocando {len(src):,} fotos con CINEMA…")
            try:
                def prog(f, _n=len(todo)):
                    self.progress.emit(f)
                    self._maybe_prep_luminar(f, _n)      # últimas fotos: Luminar se va abriendo
                n = retouch_engine.retouch(img, final, self.detail.emit, should_stop=self.stopped,
                                           progress=prog, expected_total=len(src))
            except retouch_engine.EngineUnavailable as e:
                why = str(e)
        if n is None and no_mac:                  # en Windows no hay camino con la ventana de Arams
            raise RuntimeError(f"Retouch4me no pudo retocar con su motor ({why}).")
        if n is None:                             # algo que el motor directo no cubre: Arams con su ventana
            self.detail.emit(f"Retouch4me con la ventana de Arams ({why}).")
            self.status.emit(f"Retouch4me retocando {len(src):,} fotos con CINEMA (≈1 min por foto)…")
            try:
                n = arams_ui.retouch(img, self.ev_dir.name, self.detail.emit, should_stop=self.stopped, dest=final,
                                     progress=self.progress.emit)
            finally:
                quit_apps(["Retouch4me Arams"])   # sin ventanas abiertas al terminar el paso
        self.summary["final"] = n
        self._number_finals(final)

    def _number_finals(self, final: Path):
        """Renombra las fotos finales 1.jpg, 2.jpg, 3.jpg… en el orden en que se tomaron
        (fecha del RAW original; si no se encuentra, por nombre). (23-dic-2026) En un evento que ya terminó, detrás de las
        entregadas: con 682, la siguiente es 683.jpg."""
        import re
        antes = core.delivered_finals(self.ev_dir)
        for p in final.glob(".rf-*.jp*g"):             # (23-dic-2026) se cortó numerando: esas ya se hicieron otra vez con su nombre;
            if re.fullmatch(r"\.rf-\d+\.jpe?g", p.name.lower()):      # aquí, en Windows, el paso se paraba siempre («ya existe»)
                core.unlink_retry(p)
        fotos = new_finals(final, antes)
        if not fotos or all(core.final_number(p) is not None for p in fotos):
            return
        cuando = {}
        for r in core.good_raws(self.ev_dir):          # sueltos en «1 Original» o en «Fotos buenas»
            try:
                cuando[r.stem.lower()] = r.stat().st_mtime
            except OSError:
                pass
        nat = lambda t: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", t.lower())]  # noqa: E731
        fotos.sort(key=lambda p: (cuando.get(p.stem.lower(), float("inf")), nat(p.stem)))
        tmp, hechos = [], []
        try:
            for i, p in enumerate(fotos, 1):          # en dos pasos para no pisar nombres que ya fueran números
                t = p.with_name(f".rf-{i}{p.suffix.lower()}")
                _rename(p, t)
                hechos.append((p, t))
                tmp.append(t)
        except OSError:                               # una no se deja renombrar: todas vuelven a su nombre (si no,
            for p, t in reversed(hechos):             # quedaban ocultas como «.rf-N» y se retocaban otra vez)
                try:
                    t.rename(p)
                except OSError:
                    pass
            raise
        for i, t in enumerate(tmp, antes + 1):
            _rename(t, final / f"{i}{t.suffix}")
        core.note_numbers(self.ev_dir, {core.dng_base(p): i for i, p in enumerate(fotos, antes + 1)})     # (para nombrar sus DNG)
        self.detail.emit(f"Fotos finales numeradas del {antes + 1} al {antes + len(tmp)}."
                         + (f" (Las {antes:,} ya entregadas siguen igual.)" if antes else ""))
