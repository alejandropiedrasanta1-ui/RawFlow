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
import shutil
import sqlite3
import sys
import uuid
from pathlib import Path
from typing import Callable, List, Optional, Tuple

NAME = "CINEMA"
Log = Callable[[str], None]


def base_dir() -> Optional[Path]:
    """La carpeta con las copias de fábrica (dentro del programa instalado o junto al código)."""
    roots = [RAIZ / "preajustes_base"]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.insert(0, Path(meipass) / "rawflow" / "preajustes_base")
    return next((d for d in roots if d.is_dir()), None)


def backup_dir() -> Path:
    """(21-dic-2026) Copia de TUS preajustes, guardada por RawFlow antes de desinstalar un programa (no se borra con él):
    al reinstalarlo se pone esta antes que la de fábrica."""
    if os.environ.get("RAWFLOW_SIN_APPS") == "1":
        from rawflow import core
        return core.TEST_DIR / "preajustes_respaldo"
    return Path(os.environ.get("APPDATA") or Path.home()) / "RawFlow" / "preajustes_respaldo"


def _base(name: str) -> Optional[Path]:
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
def ensure_dxo(app_path: str = "", name: str = NAME) -> Tuple[bool, str]:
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
        backup = path.with_name("ProcessingPresets.backup-antes-de-RawFlow.json")
        if not backup.exists():
            shutil.copy2(path, backup)
        data.insert(0, new)
        tmp = path.with_suffix(".rawflow.tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except (OSError, ValueError) as e:
        return False, f"no pude crear el preajuste «{name}» de PureRAW ({e})"
    return True, "creado"


# ------------------------------------------------------------------ Retouch4me Arams
def ensure_arams(name: str = NAME) -> Tuple[bool, str]:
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
def ensure_luminar(name: str = NAME) -> Tuple[bool, str]:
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
def check(dxo_path: str = "") -> Tuple[List[str], List[str]]:
    """Comprueba los tres (solo los programas instalados) y crea lo que falte.
    Devuelve (creados, problemas): frases listas para el registro."""
    made: List[str] = []
    bad: List[str] = []
    if sys.platform != "win32" or os.environ.get("RAWFLOW_SIN_APPS") == "1":
        return made, bad
    from rawflow import core, luminar_win as lw, retouch_engine as r
    jobs = []
    if dxo_path and core.is_pureraw(dxo_path):
        jobs.append(("DxO PureRAW", lambda: ensure_dxo(dxo_path)))
    if r.BIN.exists():
        jobs.append(("Retouch4me Arams", ensure_arams))
    if lw.app_path():
        jobs.append(("Luminar Neo", ensure_luminar))
    for prog, fn in jobs:
        try:
            ok, why = fn()
        except Exception as e:  # noqa: BLE001  (una comprobación nunca tumba el arranque)
            ok, why = False, f"{type(e).__name__}: {e}"
        if ok and why:
            made.append(f"{prog}: faltaba el preajuste «{NAME}» y lo he creado" + (why[6:] if why != "creado" else ""))
        elif not ok:
            bad.append(f"{prog}: {why}")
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


def status(key: str) -> Tuple[str, str]:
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


def backup(key: str) -> Tuple[bool, str]:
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


def ensure(key: str) -> Tuple[bool, str]:
    """Pone el preajuste si falta (desde la copia del usuario o la de fábrica)."""
    if key == "dxo":
        from rawflow import programas
        return ensure_dxo(programas.dxo())
    if key == "arams":
        return ensure_arams()
    if key == "luminar":
        return ensure_luminar()
    return True, ""
