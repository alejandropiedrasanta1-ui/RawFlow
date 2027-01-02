"""Los preajustes «CINEMA» que RawFlow necesita en cada programa: se comprueba que estén y, si falta alguno, se crea.

(20-dic-2026, «verifica que los perfiles siempre estén y si no están los creas») Hasta hoy, si faltaba el preajuste
de DxO, de Retouch4me Arams o de Luminar (programa recién instalado, PC formateado, otro usuario de Windows), el
evento se paraba con «créalo con ese nombre y pulsa Reintentar». Ahora RawFlow lleva dentro una copia de los tres
(carpeta «preajustes_base», sacada del equipo del usuario) y la pone él:

  · DxO PureRAW ....... una entrada «CINEMA» en ProcessingPresets.json
  · Retouch4me Arams .. una fila «CINEMA» en la tabla Presets de su base de datos
  · Luminar Neo ....... una carpeta .lnp en Mis preajustes

Nunca se pisa uno que ya existe (el del usuario manda, aunque sea distinto al de fábrica). El perfil de Imagen AI
vive en la cuenta, en la nube: ese lo elige o lo añade imagen_win al crear el proyecto.
"""
from __future__ import annotations
from rawflow import RAIZ

import json
import os
import re
import shutil
import sqlite3
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from collections.abc import Callable

NAME = "CINEMA"
Log = Callable[[str], None]


def base_dir() -> Path | None:
    """La carpeta con las copias de fábrica (dentro del programa instalado o junto al código)."""
    roots = [RAIZ / "preajustes_base"]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.insert(0, Path(meipass) / "rawflow" / "preajustes_base")
    return next((d for d in roots if d.is_dir()), None)


def backup_dir() -> Path:
    """(21-dic-2026) Copia de TUS preajustes, guardada por RawFlow antes de desinstalar un programa (no se borra con él):
    al reinstalarlo se pone esta antes que la de fábrica."""
    from rawflow import carpeta
    return carpeta.datos() / "preajustes_respaldo"


def _base(name: str) -> Path | None:
    for d in (backup_dir(), base_dir()):
        p = d / name if d else None
        if p and p.exists():
            return p
    return None


def _running(exe: str) -> bool:
    if sys.platform != "win32":
        return False
    try:
        from rawflow import winscreen as ws
        return bool(ws.windows(exe=exe))
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ DxO PureRAW
def _save_dxo(path: Path, data: list) -> None:
    """Escribe la lista de preajustes de PureRAW de una vez (nunca a medias), con copia de la primera que hubo."""
    from rawflow import core
    core.keep_original(path, "dxo_antes_de_RawFlow.json")
    tmp = path.with_suffix(".rawflow.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def ensure_dxo(app_path: str = "", name: str = NAME) -> tuple[bool, str]:
    """(True, "" | "creado") si el preajuste está (o se acaba de crear); (False, motivo) si no se pudo."""
    from rawflow import core
    path = core.pureraw_presets_file(app_path)
    if not path:
        return False, "no encuentro los preajustes de PureRAW (ábrelo una vez)"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return False, f"no pude leer los preajustes de PureRAW ({e})"
    if not isinstance(data, list):
        return False, "los preajustes de PureRAW tienen un formato que no conozco"
    if any(str(x.get("name", "")).strip().lower() == name.lower() for x in data if isinstance(x, dict)):
        return True, ""
    src = _base(f"dxo_{name}.json")
    if not src:
        return False, f"falta el preajuste «{name}» en PureRAW y RawFlow no trae copia"
    try:
        new = json.loads(src.read_text(encoding="utf-8"))
        new["name"] = name
        new["id"] = max([int(x.get("id", 0)) for x in data if isinstance(x, dict)
                         and str(x.get("id", "")).lstrip("-").isdigit()] + [0]) + 1
        data.insert(0, new)
        _save_dxo(path, data)
    except (OSError, ValueError) as e:
        return False, f"no pude crear el preajuste «{name}» de PureRAW ({e})"
    return True, "creado"


# ------------------------------------------------------------------ Retouch4me Arams
def ensure_arams(name: str = NAME) -> tuple[bool, str]:
    from rawflow import retouch_engine as r
    db = r.DB
    if not db.exists():
        return False, "no encuentro la base de datos de Arams (ábrelo una vez)"
    src = _base(f"arams_{name}.json")
    try:
        con = sqlite3.connect(str(db), timeout=8)
        try:
            if con.execute("SELECT 1 FROM Presets WHERE path = ?", (name,)).fetchone():
                return True, ""
            if not src:
                return False, f"falta el preajuste «{name}» en Arams y RawFlow no trae copia"
            v = con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'Metadata'").fetchone() and \
                con.execute("SELECT max(version) FROM Metadata").fetchone()
            if v and int(v[0] or 0) >= 29:                 # (28-dic-2026) Arams 1.11 los guarda de otra manera (retouch_engine.como_antes)
                src = _base(f"arams_{name}_1.11.json") or src
            value = json.loads(src.read_text(encoding="utf-8"))
            value["name"] = name
            with con:
                con.execute("INSERT INTO Presets (path, value) VALUES (?, ?)",
                            (name, json.dumps(value, ensure_ascii=False)))
        finally:
            con.close()
    except (sqlite3.Error, OSError, ValueError) as e:
        return False, f"no pude crear el preajuste «{name}» de Arams ({e})"
    return True, "creado"


# ------------------------------------------------------------------ Luminar Neo
def ensure_luminar(name: str = NAME) -> tuple[bool, str]:
    from rawflow import luminar_win as lw
    if lw.find_preset():
        return True, ""
    if not (lw.DATA / "Data").is_dir() and not lw.DATA.is_dir():
        return False, "no encuentro la carpeta de Luminar Neo (ábrelo una vez)"
    src = _base("luminar") and _base("luminar") / f"{name}.lnp"
    if not src or not (src / "template.lmps").exists():
        return False, f"falta el preajuste «{name}» en Luminar y RawFlow no trae copia"
    try:
        tpl = json.loads((src / "template.lmps").read_text(encoding="utf-8"))
        uid = str(tpl.get("uuid") or uuid.uuid4())
        users = lw.DATA / "Data" / "Presets" / "Users"
        dst = users / f"{uid}.lnp"
        if dst.exists():                              # (esa carpeta está pero con otro nombre dentro: otra nueva)
            uid = str(uuid.uuid4())
            tpl["uuid"] = uid
            dst = users / f"{uid}.lnp"
        tmp = users / f".rawflow-{uid}.tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        for f in src.iterdir():
            if f.name != "template.lmps" and f.is_file():
                shutil.copy2(f, tmp / f.name)
        tpl["name"] = name
        (tmp / "template.lmps").write_text(json.dumps(tpl, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, dst)
    except (OSError, ValueError) as e:
        return False, f"no pude crear el preajuste «{name}» de Luminar ({e})"
    if not lw.find_preset():
        return False, f"copié el preajuste «{name}» a Luminar pero no aparece en Mis preajustes"
    return True, "creado (si Luminar está abierto, ciérralo: lo ve al abrirse)" if _running(lw.EXE) else "creado"


# ------------------------------------------------------------------ todos
def check(dxo_path: str = "") -> tuple[list[str], list[str]]:
    """Comprueba los tres (solo los programas instalados) y crea lo que falte.
    Devuelve (creados, problemas): frases listas para el registro."""
    made: list[str] = []
    bad: list[str] = []
    if sys.platform != "win32" or os.environ.get("RAWFLOW_SIN_APPS") == "1":
        return made, bad
    from rawflow import core, luminar_win as lw, programas, retouch_engine as r
    jobs, deep = [], []
    if dxo_path and core.is_pureraw(dxo_path):
        jobs.append(("DxO PureRAW", lambda: ensure_dxo(dxo_path)))
    if r.BIN.exists():
        jobs.append(("Retouch4me Arams", ensure_arams))
        deep.append(("Retouch4me Arams", "arams"))
    if lw.app_path():
        jobs.append(("Luminar Neo", ensure_luminar))
        deep.append(("Luminar Neo", "luminar"))
    if programas.bridge():
        deep.append(("Adobe Bridge", "bridge"))
    for prog, fn in jobs:
        try:
            ok, why = fn()
        except Exception as e:  # noqa: BLE001  (una comprobación nunca tumba el arranque)
            ok, why = False, f"{type(e).__name__}: {e}"
        if ok and why:
            made.append(f"{prog}: faltaba el preajuste «{NAME}» y lo he creado" + (why[6:] if why != "creado" else ""))
        elif not ok:
            bad.append(f"{prog}: {why}")
    # (23-dic-2026) …y por dentro, como el «Chequeo»: un módulo que falta o un preajuste vacío se sabe al abrir RawFlow, no
    # a medio evento. Solo los que no se tocan nunca: la salida de DxO y cómo guarda JPEGmini los pone cada evento en su
    # paso, y al abrir RawFlow no se cambian ajustes de otro programa por si los estás usando a mano.
    for prog, key in deep:
        if any(x.startswith(prog + ":") for x in bad):
            continue
        got = examine(key)
        made += [f"{prog}: {t}" for k, t in got.lines if k == "puesto"]
        bad += [f"{prog}: {t}" for k, t in got.lines if k == "mal"]
    return made, bad


# ------------------------------------------------------------------ por programa (pestaña Programas, 21-dic-2026)
# («verifica que todos los programas tengan su perfil de ajuste, Luminar, Arams e Imagen AI, porque cuando se instalen
# ya no tendrán esos preajustes») Antes de desinstalar se guarda una copia del preajuste del usuario; al volver a
# instalar se pone (o, sin copia, el de fábrica). El de Imagen es un perfil de su cuenta (nube): no se guarda aquí.
IMAGEN_NOTE = ("Perfil «CLEAN & CRISP»: vive en tu cuenta de Imagen (en la nube), no en el equipo. Vuelve solo al "
               "iniciar sesión con la misma cuenta; si una cuenta nueva no lo tiene, RawFlow lo añade de la Biblioteca "
               "de perfiles al crear el proyecto.")


def _dxo_file():
    from rawflow import core, programas
    return core.pureraw_presets_file(programas.dxo())


def status(key: str) -> tuple[str, str]:
    """(«ok» | «falta» | «sin_datos» | «nube» | «", texto) del preajuste que RawFlow usa en ese programa. Solo mira."""
    try:
        if key == "dxo":
            f = _dxo_file()
            if not f:
                return "sin_datos", "PureRAW aún no tiene preajustes (se crean al abrirlo una vez)"
            data = json.loads(f.read_text(encoding="utf-8"))
            ok = any(str(x.get("name", "")).strip().lower() == NAME.lower() for x in data if isinstance(x, dict))
        elif key == "arams":
            from rawflow import retouch_engine as r
            if not r.DB.exists():
                return "sin_datos", "Arams aún no tiene su base de datos (se crea al abrirlo una vez)"
            con = sqlite3.connect(f"file:{r.DB}?mode=ro", uri=True)
            try:
                ok = con.execute("SELECT 1 FROM Presets WHERE path = ?", (NAME,)).fetchone() is not None
            finally:
                con.close()
        elif key == "luminar":
            from rawflow import luminar_win as lw
            if not lw.DATA.is_dir():
                return "sin_datos", "Luminar aún no tiene su carpeta de datos (se crea al abrirlo una vez)"
            ok = bool(lw.find_preset())
        elif key == "imagen":
            return "nube", IMAGEN_NOTE
        else:
            return "", ""
    except (OSError, ValueError, sqlite3.Error) as e:
        return "sin_datos", f"no pude leer sus preajustes ({e})"
    saved = " · con copia tuya guardada" if has_backup(key) else ""
    return ("ok", f"«{NAME}» está{saved}") if ok else ("falta", f"falta «{NAME}»" + (
        " · se pone desde tu copia" if has_backup(key) else " · se pone la de fábrica"))


def has_backup(key: str) -> bool:
    d = backup_dir()
    return {"dxo": (d / f"dxo_{NAME}.json").exists(), "arams": (d / f"arams_{NAME}.json").exists(),
            "luminar": (d / "luminar" / f"{NAME}.lnp" / "template.lmps").exists()}.get(key, False)


def backup(key: str) -> tuple[bool, str]:
    """Guarda una copia del preajuste del usuario (antes de desinstalar). (True, "") si no hay nada que guardar."""
    d = backup_dir()
    try:
        if key == "dxo":
            f = _dxo_file()
            if not f:
                return True, ""
            cur = next((x for x in json.loads(f.read_text(encoding="utf-8")) if isinstance(x, dict)
                        and str(x.get("name", "")).strip().lower() == NAME.lower()), None)
            if cur is None:
                return True, ""
            cur = dict(cur)
            cur.pop("id", None)
            fab = base_dir() and (base_dir() / f"dxo_{NAME}.json")     # la carpeta de destino la pone cada evento
            if fab and fab.exists():
                f0 = json.loads(fab.read_text(encoding="utf-8"))
                for k in [k for k in cur if "destination" in k.lower() or "subfolder" in k.lower()]:
                    if k in f0:
                        cur[k] = f0[k]
            d.mkdir(parents=True, exist_ok=True)
            (d / f"dxo_{NAME}.json").write_text(json.dumps(cur, indent=2, ensure_ascii=False), encoding="utf-8")
        elif key == "arams":
            from rawflow import retouch_engine as r
            if not r.DB.exists():
                return True, ""
            con = sqlite3.connect(f"file:{r.DB}?mode=ro", uri=True)
            try:
                row = con.execute("SELECT value FROM Presets WHERE path = ?", (NAME,)).fetchone()
            finally:
                con.close()
            if not row:
                return True, ""
            d.mkdir(parents=True, exist_ok=True)
            (d / f"arams_{NAME}.json").write_text(row[0], encoding="utf-8")
        elif key == "luminar":
            from rawflow import luminar_win as lw
            users = lw.DATA / "Data" / "Presets" / "Users"
            src = None
            for lnp in users.glob("*.lnp"):
                try:
                    if str(json.loads((lnp / "template.lmps").read_text(encoding="utf-8")).get("name", "")
                           ).strip().lower() == NAME.lower():
                        src = lnp
                        break
                except (OSError, ValueError):
                    continue
            if src is None:
                return True, ""
            dst = d / "luminar" / f"{NAME}.lnp"
            shutil.rmtree(dst, ignore_errors=True)
            shutil.copytree(src, dst)
        else:
            return True, ""
    except (OSError, ValueError, sqlite3.Error) as e:
        return False, f"no pude guardar una copia del preajuste «{NAME}» ({e})"
    return True, "guardado"


# ------------------------------------------------------------------ «Chequeo» a fondo (23-dic-2026)
# («mejora el chequeo de los programas para revisar que los perfiles estén instalados correctamente») Hasta aquí bastaba con
# que hubiera un preajuste con el nombre «CINEMA». Ahora se abre y se mira lo que lleva dentro, y también lo que el paso
# necesita alrededor: los módulos de Retouch4me, Camera Raw para Bridge, cómo guarda JPEGmini, la versión de CineSlide y
# las herramientas de Imagen. Lo que RawFlow sabe arreglar solo, lo arregla.
Line = tuple[str, str]        # («ok» | «puesto» | «info» | «aviso» | «mal», lo que se miró)

DXO_NAMES = {"LuminanceValue": "luminancia", "ChrominanceValue": "crominancia", "LowFreqValue": "manchas de color",
             "DeadPixelsValue": "píxeles muertos", "MazeValue": "laberintos", "LensSoftnessActivatedValue": "nitidez del objetivo",
             "LensDistortionActivatedValue": "distorsión", "VignettingSavedValue": "viñeteo", "AutoCropValue": "recorte",
             "ChromaticAberrationSavedValue": "aberración cromática", "DustRemovalActivatedValue": "quitar polvo",
             "DustRemovalSelectivityValue": "sensibilidad al polvo", "SmartLightingSavedValue": "Smart Lighting",
             "SmartLightingIntensitySavedValue": "intensidad de Smart Lighting"}
LUMINAR_NAMES = {"AIEnhanceAdjustmentLayer30": "Mejora IA", "ProContrastAdjustmentLayer": "Supercontraste"}


@dataclass
class Chequeo:
    """Cómo está un programa: qué («listo» · «puesto» · «aviso» · «abrir» · «mal» · «imagen» hay que abrir su app), la frase
    corta de su fila y, línea a línea, todo lo que se miró."""
    kind: str
    text: str
    lines: list[Line] = field(default_factory=list)


def _verdict(text: str, lines: list[Line]) -> Chequeo:
    """El peor de sus renglones manda; si algo falla, la frase corta es la de lo que falla."""
    kinds = [k for k, _ in lines]
    for bad in ("mal", "aviso"):
        if bad in kinds:
            return Chequeo(bad, next(t for k, t in lines if k == bad), lines)
    return Chequeo("puesto" if "puesto" in kinds else "listo", text, lines)


def _changes(diff: list[str]) -> Line:
    """Comparado con la copia (la tuya guardada o la que trae RawFlow). Cambiarlo es cosa tuya: se dice, no se toca."""
    if not diff:
        return "info", "Igual que la copia que guarda RawFlow"
    return "info", "Con tus cambios: " + " · ".join(diff[:4]) + (f" · y {len(diff) - 4} más" if len(diff) > 4 else "")


def _short(v) -> str:
    if isinstance(v, bool):
        return "sí" if v else "no"
    try:
        return f"{float(v):g}"
    except (TypeError, ValueError):
        return str(v)[:20]


def _same(a, b) -> bool:
    try:
        return a == b or abs(float(a) - float(b)) < 1e-6
    except (TypeError, ValueError):
        return False


def _is_open(key: str) -> bool:
    from rawflow import programas_admin as pa
    return any(_running(x) for x in pa.BY_KEY[key].procs)


def _look_dxo() -> Chequeo:
    from rawflow import core
    f = _dxo_file()
    data = json.loads(f.read_text(encoding="utf-8"))
    mine = [x for x in data if isinstance(x, dict) and str(x.get("name", "")).strip().lower() == NAME.lower()]
    cur, lines = mine[0], []
    off = [k for k, v in core.DXO_MUST.items() if (k in cur or v) and cur.get(k) != v]
    if off and _is_open("dxo"):                       # (abierto, PureRAW volvería a escribir lo suyo al cerrarse)
        lines.append(("aviso", f"«{NAME}» no está en DeepPRIME XD3 con DNG comprimido: cierra PureRAW y repite el «Chequeo»"))
    elif off:
        cur.update({k: core.DXO_MUST[k] for k in off})
        _save_dxo(f, data)
        lines.append(("puesto", f"«{NAME}» tenía otra salida: puesto DeepPRIME XD3, solo DNG comprimido"))
    else:
        lines.append(("ok", f"«{NAME}» · DeepPRIME XD3 · solo DNG, comprimido"))
    if len(mine) > 1:
        lines.append(("aviso", f"Hay {len(mine)} preajustes «{NAME}»: RawFlow usa el primero; borra los que sobren"))
    src = _base(f"dxo_{NAME}.json")
    if src:
        ref = json.loads(src.read_text(encoding="utf-8"))
        lines.append(_changes([f"{n} {_short(ref[k])} → {_short(cur.get(k))}" for k, n in DXO_NAMES.items()
                               if k in ref and not _same(ref[k], cur.get(k))]))
    return _verdict(f"«{NAME}» · DeepPRIME XD3, DNG comprimido", lines)


def _look_arams() -> Chequeo:
    from rawflow import retouch_engine as r
    preset, lines = r.read_preset(NAME), []
    try:
        chain = r.plan(NAME)
        what = " · ".join(f"{x['id']} {round(x['User Params'].get('Alpha1', 0) * 100)}" for x in chain)
        lines.append(("ok", f"«{NAME}» · {len(chain)} retoques, cada uno con su módulo: {what}"))
        short = f"«{NAME}» · {len(chain)} retoques con su módulo"
    except r.EngineUnavailable as e:
        why, short = str(e), ""
        got = re.search(r"no está instalado el plugin «(.+?)»", why)
        if got:
            lines.append(("mal", f"Falta el módulo «{got.group(1)}» de Retouch4me: instálalo desde tu cuenta"))
        elif "ningún retoque activo" in why:
            lines.append(("mal", f"«{NAME}» no tiene ningún retoque encendido: las fotos saldrían igual"))
        else:                                          # (se puede, pero con Arams en pantalla: más lento)
            lines.append(("aviso", f"RawFlow tendrá que manejar la ventana de Arams (más lento): {why}"))
    src = _base(f"arams_{NAME}.json")
    if src:
        on = lambda d: {x.get("id"): (x.get("params") or {}).get("Alpha1", 100) for x in d.get("preset") or []      # noqa: E731
                        if x.get("selected")}
        ref, cur = on(json.loads(src.read_text(encoding="utf-8"))), on(r.como_antes(preset))
        lines.append(_changes([f"{k} {_short(ref[k]) if k in ref else 'apagado'} → {_short(cur[k]) if k in cur else 'apagado'}"
                               for k in sorted({*ref, *cur}) if k not in ref or k not in cur or not _same(ref[k], cur[k])]))
    return _verdict(short, lines)


def luminar_tools(tpl: dict) -> dict[str, list[float]]:
    """{ajuste: [valores que cambian algo]} de un preajuste de Luminar: con su capa encendida y algo movido de su sitio."""
    out: dict[str, list[float]] = {}
    lit = lambda d: str(d.get("enabled", "true")).lower() == "true"      # noqa: E731
    for layer in tpl.get("layers_array") or []:
        for e in (layer.get("edits_array") or []) if lit(layer) else []:
            moved = [p.get("value") for fx in e.get("effects_array") or [] for p in fx.get("params_array") or []
                     if not _same(p.get("value"), p.get("default"))]
            if lit(e) and moved:
                out[str(e.get("tool_name") or "?")] = moved
    return out


def _look_luminar() -> Chequeo:
    from rawflow import luminar_win as lw
    name = lw.find_preset() or NAME
    mine = []
    for f in sorted((lw.DATA / "Data" / "Presets" / "Users").glob("*.lnp/template.lmps")):
        try:
            tpl = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(tpl, dict) and str(tpl.get("name", "")).strip().lower() == name.lower():
            mine.append(tpl)
    lines: list[Line] = []
    tools = luminar_tools(mine[0]) if mine else {}
    named = [LUMINAR_NAMES.get(k, "") for k in tools]
    what = " · ".join(named) if named and all(named) else f"{len(tools)} ajuste{'s' if len(tools) != 1 else ''}"
    if tools:
        lines.append(("ok", f"«{name}» en Mis preajustes · {what}"))
    else:
        lines.append(("mal", f"«{name}» está vacío: no cambiaría las fotos. Bórralo en Luminar y repite el «Chequeo»"))
    if len(mine) > 1:
        lines.append(("aviso", f"Hay {len(mine)} preajustes «{name}» en Luminar: borra el que sobre (podría pulsarse el otro)"))
    src = _base("luminar") and _base("luminar") / f"{NAME}.lnp" / "template.lmps"
    if src and src.exists() and name == NAME and tools:
        ref = luminar_tools(json.loads(src.read_text(encoding="utf-8")))
        same = set(ref) == set(tools) and all(len(ref[k]) == len(tools[k]) and all(map(_same, ref[k], tools[k])) for k in ref)
        lines.append(_changes([] if same else ["otros ajustes u otras intensidades"]))
    return _verdict(f"«{name}» · {what}", lines)


def camera_raw() -> Path | None:
    """El complemento con el que Bridge revela un DNG (lo pone Creative Cloud junto con Bridge)."""
    for env in ("CommonProgramW6432", "CommonProgramFiles"):
        p = Path(os.environ.get(env) or "?") / "Adobe" / "Plug-Ins" / "CC" / "File Formats" / "Camera Raw.8bi"
        if p.exists():
            return p
    return None


def _look_bridge() -> Chequeo:
    from rawflow.actualizaciones import file_version
    acr = camera_raw()
    if not acr:
        return _verdict("", [("mal", "Falta Camera Raw: sin él, Bridge no pone las ediciones de Imagen. Instálalo en Creative Cloud")])
    ver = ".".join((file_version(str(acr)) or "").split(".")[:3])
    text = f"Camera Raw {ver}".strip()
    return _verdict(text, [("ok", f"{text}: pone las ediciones de Imagen al exportar"),
                           ("info", "El formato y la calidad del JPEG los elige RawFlow en cada evento")])


def _look_jpegmini() -> Chequeo:
    from rawflow import jpegmini_win as jm
    if not (jm._appdata() / "presets.json").exists():
        return Chequeo("abrir", OPEN_ONCE, [("aviso", OPEN_ONCE)])
    good = "«Reemplazar originales» · tamaño completo · sin preguntar"
    why, lines = jm.setup_problem(), []
    if why and jm.fix_setup():
        why = jm.setup_problem()
        if not why:
            lines.append(("puesto", f"Dejaba copias en otra carpeta: puesto {good}"))
    if why:
        lines.append(("mal", why.replace(" y pulsa Reintentar", "")))
    return _verdict("«Reemplazar originales», sin preguntar", lines or [("ok", good)])


def _look_cineslide() -> Chequeo:
    from rawflow import cineslide_mcp as cm, programas
    d = programas.cineslide_dir()
    v = cm.version(d)
    ver = ".".join(map(str, v)) if v else "?"
    if not cm.soporta_mcp(d):
        need = ".".join(map(str, cm.MIN_VERSION))
        return _verdict("", [("aviso", f"CineSlide {ver}: con la {need} o más, RawFlow lo usa sin abrir su ventana")])
    return _verdict(f"CineSlide {ver}, sin abrir su ventana", [("ok", f"CineSlide {ver}: hace los videos sin abrir su ventana")])


def _look_imagen() -> Chequeo:
    from rawflow import imagen_win as iw
    day, want = iw.profile_seen(), iw.expected_profile()
    if not day:
        text = f"El perfil «{want}» vive en tu cuenta: hay que abrir Imagen para verlo"
        return Chequeo("imagen", text, [("aviso", text)])
    n, now, noted = len(iw.TOOLS_ON), iw.tools_now(), iw.tools_noted()
    have = now if now is not None else noted.get("estan")
    lines: list[Line] = [("ok", f"Perfil «{want}» en tu cuenta")]
    lost = [k for k in iw.TOOLS_ON if have is not None and k not in have]
    extra = [k for k in iw.TOOLS_OFF if have is not None and k in have]
    names = " · ".join(iw.TOOL_NAMES[k] for k in iw.TOOLS_ON)
    if have is None:
        lines.append(("info", f"{n} herramientas que RawFlow activa al crear cada evento: {names}"))
    elif lost or extra:                                # (se dice y ya: el evento siguiente las deja como deben)
        lines.append(("aviso", "Imagen tiene " + " y ".join(x for x in (
            f"apagada{'s' if len(lost) > 1 else ''} {iw.tools_names(lost)}" if lost else "",
            f"encendida {iw.tools_names(extra)}" if extra else "") if x) + ": RawFlow lo corrige en el próximo evento"))
    else:
        lines += [("ok", f"{n} herramientas activadas: {names}"),
                  ("ok", f"{iw.tools_names(iw.TOOLS_OFF)}, apagada: de la piel se encarga Retouch4me")]
    seen, photos = noted.get("vistas"), noted.get("fotos")
    if isinstance(seen, dict) and isinstance(photos, int) and photos > 0:
        lines.append(("info", f"Último evento, visto en sus {photos:,} fotos: "
                      + " · ".join(f"{iw.TOOL_NAMES[k]} {int(seen.get(k) or 0):,}" for k in iw.TOOLS_ON)))
    p = iw.plan()
    if p and p.get("prueba") and isinstance(p.get("quedan"), int):
        left = p["quedan"]
        if left <= 0:
            lines.append(("mal", "La prueba de Imagen se acabó: activa un plan, o usa «Editar con RawFlow» (⚙ › General)"))
        elif isinstance(photos, int) and left < photos:
            lines.append(("aviso", f"Prueba de Imagen: te quedan {left:,} fotos y tu último evento tuvo {photos:,}"))
        else:
            lines.append(("info", f"Prueba de Imagen: te quedan {left:,} fotos"))
    elif p and p.get("prueba") is False:
        lines.append(("ok", "Plan de Imagen: de pago"))
    return _verdict(f"«{want}» listo · {iw.tools_text()}", lines)


OPEN_ONCE = "Aún no tiene sus datos: ábrelo una vez, ciérralo y pulsa otra vez «Chequeo»"
_LOOK = {"dxo": _look_dxo, "imagen": _look_imagen, "bridge": _look_bridge, "arams": _look_arams, "luminar": _look_luminar,
         "cineslide": _look_cineslide, "jpegmini": _look_jpegmini}


def examine(key: str) -> Chequeo:
    """(22-dic-2026, «crea un botón que diga Chequeo y revise que todos los programas tengan su perfil hecho») Un programa
    entero: si le falta su preajuste, lo pone; y luego mira que lo que lleva dentro y lo que necesita estén bien."""
    put: list[Line] = []
    if key in ("dxo", "arams", "luminar"):
        if status(key)[0] != "ok":
            try:
                ok, why = ensure(key)
            except Exception as e:  # noqa: BLE001
                ok, why = False, f"{type(e).__name__}: {e}"
            if not ok:
                if "ábrelo una vez" in why:
                    return Chequeo("abrir", OPEN_ONCE, [("aviso", OPEN_ONCE)])
                why = why[:1].upper() + why[1:]
                return Chequeo("mal", why, [("mal", why)])
            put = [("puesto", f"Faltaba el preajuste «{NAME}»: ya está puesto" + (why[6:] if why.startswith("creado") else ""))]
    if key not in _LOOK:
        return Chequeo("listo", "Instalado", [("ok", "Instalado")])
    try:
        got = _LOOK[key]()
    except Exception as e:  # noqa: BLE001           (un archivo que no se deja leer no tumba el resto del «Chequeo»)
        text = f"No pude leer sus ajustes ({type(e).__name__}: {e})"
        got = Chequeo("aviso", text, [("aviso", text)])
    if put:
        got.lines[:0] = put
        if got.kind in ("listo", "puesto"):
            got.kind, got.text = "puesto", put[0][1]
    return got


def review(key: str) -> tuple[str, str]:
    """(qué, frase corta) de `examine`."""
    got = examine(key)
    return got.kind, got.text


def ensure(key: str) -> tuple[bool, str]:
    """Pone el preajuste si falta (desde la copia del usuario o la de fábrica)."""
    if key == "dxo":
        from rawflow import programas
        return ensure_dxo(programas.dxo())
    if key == "arams":
        return ensure_arams()
    if key == "luminar":
        return ensure_luminar()
    return True, ""
