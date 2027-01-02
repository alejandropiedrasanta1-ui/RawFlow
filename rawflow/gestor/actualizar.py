"""Buscar DE VERDAD la versión nueva de un programa del evento, bajarla e instalarla (solo Windows).

(28-dic-2026, el usuario: «al buscar actualización no hace nada, y Arams tiene actualización y no la descarga ni la instala») El botón solo miraba si
el propio programa ya había bajado algo y, si no, decía «está al día» sin saberlo: ese día, Arams 1.10.6 con la 1.11.1 publicada. Ahora:
  · Imagen AI: la versión que da su página oficial de descarga;
  · Retouch4me Arams: su página pide tu cuenta, así que lo pregunta él: se abre sin ponerse delante, consulta y se cierra (lo dice su registro).
    Para bajarla se pulsa su botón «Descargar actualización» por su nombre (sistema/uia.py: sin ratón ni teclado);
(1-ene-2027, «faltan más programas que no busca actualizaciones») Y los otros cinco, cada uno donde lo publica su fabricante:
  · DxO PureRAW: el índice de sus notas de versión («What's new in DxO PureRAW 6.10»). Su servicio de consulta contesta «no hay» hasta con un nombre
    inventado: no sirve;
  · Luminar Neo: la misma ficha que lee él al buscar actualizaciones · JPEGmini: su página de descargas · CineSlide: sus versiones en GitHub;
  · Adobe Bridge: el catálogo que Creative Cloud deja en el equipo cada vez que mira (Adobe no lo publica en otro sitio que se pueda leer).
A quien no contesta se le deja en «no se sabe», nunca «al día». RawFlow pone las de SABE; los demás se actualizan solos al abrirlos (`abre`).
Nada se ejecuta sin comprobar que lo firma su fabricante. Actualizar no borra nada suyo (instalar desde cero, sí: programas_admin._install).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from rawflow import actualizaciones as A

PREGUNTA = ("dxo", "imagen", "bridge", "arams", "luminar", "cineslide", "jpegmini")     # de estos se puede saber la última versión
SABE = ("imagen", "arams", "jpegmini")           # …y estas las pone RawFlow; los demás, ellos mismos al abrirse
NUEVAS: dict[str, str] = {}                      # {programa: la versión nueva que se encontró}, hasta que se instale
ARAMS, ARAMS_EXE = "Retouch4me Arams", "Retouch4me Arams.exe"
BAJAR = ("descargar actualizacion", "download update")           # el botón de Arams (en los idiomas en que se usa aquí)
PREGUNTA_S, PULSA_S, SIN_BAJAR_S = 45.0, 60.0, 180.0             # cuánto se espera a que conteste, a su botón, y sin que baje nada
SILENCIO = {"arams": "/S /allusers --updated", "imagen": "/S --updated", "jpegmini": "/S /currentuser --updated"}
DXO_NOTAS = "https://download-center.dxo.com/Support/docs/PureRAW_v{0}/release-notes/PR{0}_release-note_win_EN.pdf"
LUMINAR_FICHA = "http://luminarneowin.skylum.com"                # (la dirección que lleva dentro; manda a la ficha de la última)
CINESLIDE_API = "https://api.github.com/repos/alejandropiedrasanta1-ui/CineSlide/releases/latest"
JPEGMINI_WEB = "https://jpegmini.com/downloads/windows"
CATALOGO_DIAS = 7                                                # lo que Creative Cloud miró hace más, ya no vale para decir «al día»


class NoSePuede(RuntimeError):
    """No se pudo, dicho con palabras para la persona."""


# ---------------------------------------------------------------------------------------------------- ¿hay una nueva?
def _imagen_ultima() -> str:
    from rawflow import programas_admin as pa
    import urllib.request
    req = urllib.request.Request(pa.INSTALL["imagen"]["direct"], headers={"User-Agent": "RawFlow", "Range": "bytes=0-0"})
    with urllib.request.urlopen(req, timeout=20) as r:           # (no se baja: solo a dónde lleva)
        m = re.search(r"-(\d+(?:\.\d+){1,3})-win", r.geturl())
    return m.group(1) if m else ""


def _lee(url: str, tope: int = 8 << 20) -> bytes:
    import urllib.request
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
        return r.read(tope)


def _mayor(versiones, cur: str) -> str:
    """La más nueva de esas que sea de la misma generación que la instalada («PureRAW 7» es otra compra, no una actualización)."""
    buenas = [v for v in versiones if A.vt(v)[:1] == A.vt(cur)[:1]]
    return max(buenas, key=A.vt, default="")


def _dxo_ultima(cur: str) -> str:
    b = _lee(DXO_NOTAS.format((A.vt(cur) or (6,))[0]))
    # (los títulos del índice van sin comprimir, en UTF-16 o en letra simple)
    titulos = [m[1].decode("utf-16", "ignore") if m[1][:2] == b"\xfe\xff" else m[1].decode("latin-1") for m in re.finditer(rb"/Title\s*\((.*?)(?<!\\)\)", b, re.S)]
    return _mayor([v for t in titulos for v in re.findall(r"PureRAW\s+(\d+(?:\.\d+)+)", t)], cur)


def _luminar_ultima(cur: str) -> str:
    return _mayor([x.decode() for x in re.findall(rb"<Version>\s*(\d+(?:\.\d+)+)\s*</Version>", _lee(LUMINAR_FICHA))], cur)


def _cineslide_ultima(cur: str) -> str:
    return str(json.loads(_lee(CINESLIDE_API)).get("tag_name") or "").lstrip("v")      # (es tuyo: la que sea)


def _jpegmini_enlaces() -> dict[str, str]:
    """{versión: dirección de su instalador de Windows}, de su página oficial de descargas."""
    web = _lee(JPEGMINI_WEB).decode("utf-8", "replace")
    return {m[1]: m[0] for m in re.finditer(r"https://assets\.jpegmini\.com/downloads/pro/win/JPEGmini(?:%20| )Pro(?:%20| )\d+-Setup-(\d+(?:\.\d+)+)-x64\.exe", web)}


def _jpegmini_ultima(cur: str) -> str:
    return _mayor(_jpegmini_enlaces(), cur)


def _bridge_ultima(cur: str) -> str:
    v, cuando = A.bridge_says()
    return v if A.vt(v) > A.vt(cur) or time.time() - cuando < CATALOGO_DIAS * 86400 else ""


def _abierto(exe: str) -> bool:
    from rawflow import imagen_win
    return imagen_win._running(exe)


def _abre_detras(exe: Path) -> None:
    """Lo abre sin quitarle el teclado a la persona ni taparle nada."""
    si = subprocess.STARTUPINFO()
    si.dwFlags, si.wShowWindow = subprocess.STARTF_USESHOWWINDOW, 7                # SW_SHOWMINNOACTIVE
    subprocess.Popen([str(exe)], startupinfo=si, close_fds=True, cwd=str(exe.parent),
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))


def _quieta(memo: dict, minimizada: bool) -> None:
    from rawflow import winscreen as ws
    try:
        ws.keep_away((ARAMS_EXE.lower()[:-4],), memo, minimize=minimizada)
    except Exception:  # noqa: BLE001           (que se vea un momento no es motivo para no actualizar)
        pass


def _cierra_arams(fuerza: bool = False) -> None:
    """`fuerza`: con la versión nueva ya bajada, al cerrarse normalmente la instalaría él, a la vez que RawFlow."""
    from rawflow import imagen_win
    if not fuerza:
        imagen_win.close_app(ARAMS_EXE, wait=8)
    imagen_win.force_close(ARAMS_EXE)


def _arams_exe() -> Path:
    from rawflow import programas
    p = programas.arams()
    if p is None:
        raise NoSePuede("No encuentro Retouch4me Arams en este equipo.")
    return p


def _arams_ultima() -> str:
    """Lo que contesta el propio Arams. Si ya lo tienes abierto, lo que preguntó al abrirse: no se te cierra."""
    if _abierto(ARAMS_EXE):
        return A.arams_says()[1]
    t0, memo = time.time(), {}
    _abre_detras(_arams_exe())
    try:
        while time.time() - t0 < PREGUNTA_S:
            _quieta(memo, True)
            v = A.arams_says(t0 - 2)[1]
            if v:
                return v
            time.sleep(0.4)
        return ""
    finally:
        _cierra_arams()


def mira(key: str, cur: str, preguntando: Callable[[str], str] | None = None) -> tuple[str, str]:
    """(«ok» | «nueva» | «nose», versión): si hay una más nueva que `cur`, preguntando fuera. Nunca lanza."""
    from rawflow import programas_admin as pa
    if key not in PREGUNTA:
        return "nose", ""
    if preguntando is None:
        if pa._testing() or not pa.WIN:
            return "nose", ""
        preguntando = lambda k: {"imagen": lambda _c: _imagen_ultima(), "arams": lambda _c: _arams_ultima(), "dxo": _dxo_ultima, "bridge": _bridge_ultima,      # noqa: E731
                                 "luminar": _luminar_ultima, "cineslide": _cineslide_ultima, "jpegmini": _jpegmini_ultima}[k](cur)
    try:
        v = preguntando(key)
    except Exception:  # noqa: BLE001           (sin internet, no se abre…: no se sabe)
        v = ""
    if not v:
        return "nose", ""
    if A.vt(v) > A.vt(cur):
        NUEVAS[key] = v
        return "nueva", v
    NUEVAS.pop(key, None)
    return "ok", v


# ---------------------------------------------------------------------------------------------------- bajarla
def _arams_bajada(cur: str) -> Path | None:
    """El instalador que Arams ya bajó, si es más nuevo que `cur` y está entero (su huella es la que él apuntó)."""
    d = Path(os.environ.get("LOCALAPPDATA", "")) / A.PENDING_DIRS[ARAMS] / "pending"
    try:
        info = json.loads((d / "update-info.json").read_text(encoding="utf-8"))
        f = d / str(info["fileName"])
        if not f.is_file() or A.vt(_version(f.name)) <= A.vt(cur):
            return None
        h = hashlib.sha512()
        with open(f, "rb") as g:
            while b := g.read(8 << 20):
                h.update(b)
        return f if base64.b64encode(h.digest()).decode() == info["sha512"] else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _version(nombre: str) -> str:
    m = re.search(r"(\d+(?:\.\d+){1,3})", nombre)
    return m.group(1) if m else ""


def _pulsa_bajar() -> bool:
    from rawflow.pasos.imagen_win import norm
    from rawflow.sistema import uia
    for h in uia.ventanas_de(ARAMS_EXE):
        for c in uia.busca(uia.de_ventana(h), lambda c: norm(c.nombre).strip() in BAJAR, 3):
            if "pulsar" in c.puede() and c.pulsa():
                return True
    return False


def _arams_trae(cur: str, log: Callable[[str], None], progress: Callable[[int, int], None]) -> Path:
    f = _arams_bajada(cur)
    if f is not None:
        log("Retouch4me Arams: ya la había bajado él.")
        return f
    d = Path(os.environ.get("LOCALAPPDATA", "")) / A.PENDING_DIRS[ARAMS] / "pending"
    memo: dict = {}
    if not _abierto(ARAMS_EXE):
        _abre_detras(_arams_exe())
    log("Retouch4me Arams: le pido que baje su versión nueva (unos 470 MB)…")
    t0 = t_mas = time.time()
    pulsado, habia = False, -1

    def bajando() -> int:
        try:
            return max((x.stat().st_size for x in d.glob("*.exe") if x.stat().st_mtime >= t0 - 1), default=0)
        except OSError:
            return 0
    while True:
        _quieta(memo, False)
        n = bajando()
        if n > habia:
            habia, t_mas = n, time.time()
            if n:
                progress(n, 0)
        if not n and not pulsado:
            try:
                pulsado = _pulsa_bajar()
            except Exception:  # noqa: BLE001
                pass
        if n and time.time() - t_mas > 2:                        # ha dejado de crecer: ¿es que ya está?
            f = _arams_bajada(cur)
            if f is not None:
                return f
        if not n and time.time() - t0 > PULSA_S or time.time() - t_mas > SIN_BAJAR_S:
            raise NoSePuede("Arams no me deja pulsar su botón. Te la dejo abierta: pulsa ahí «Descargar actualización» y, cuando acabe, pulsa otra vez "
                            "«Actualizar» aquí.")
        time.sleep(0.5)


def _trae(p, cur: str, log, progress) -> Path:
    """El instalador de la versión nueva, en la carpeta de instaladores de RawFlow."""
    from rawflow import programas_admin as pa
    if p.key == "arams":
        f = _arams_trae(cur, log, progress)
        dest = pa.download_dir()
        dest.mkdir(parents=True, exist_ok=True)
        return Path(shutil.copy2(f, dest / f.name))              # (copiada: al cerrarse Arams, la suya puede desaparecer)
    if p.key == "imagen":
        log(f"{p.name}: bajando su versión nueva de su página oficial…")
        return pa.download(pa.INSTALL[p.key]["direct"], pa.download_dir(), progress)
    if p.key == "jpegmini":
        log(f"{p.name}: bajando su versión nueva de su página oficial…")
        enlaces = _jpegmini_enlaces()
        return pa.download(enlaces[_mayor(enlaces, cur)], pa.download_dir(), progress)
    raise NoSePuede(f"{p.name} se actualiza desde el propio programa o su página: ábrelo ahí.")


def abre(key: str, exe: str = "") -> str:
    """Abre el programa que se actualiza a sí mismo (Bridge, con Creative Cloud). → lo que abrió, o "" si no se encontró."""
    from rawflow import programas_admin as pa
    if key == "bridge":
        donde = pa._expand(r"%ProgramW6432%\Adobe\Adobe Creative Cloud\ACC\Creative Cloud.exe")
    elif key == "cineslide":
        donde = pa._expand(pa._SM_ALL + r"\CineSlide.lnk") + pa._expand(pa._SM_USER + r"\CineSlide.lnk")
    else:
        donde = [Path(exe)] if exe and Path(exe).is_file() else []
    if not donde:
        return ""
    if not pa._testing() and pa.WIN:
        os.startfile(str(donde[0]))                              # (lo ha pedido la persona: se abre delante, como con doble clic)
    return str(donde[0])


# ---------------------------------------------------------------------------------------------------- ponerla
def actualiza(p, cur: str, log: Callable[[str], None] = lambda s: None, progress: Callable[[int, int], None] = lambda d, t: None,
              step: Callable[[int, int, str], None] = lambda i, n, t: None, runner=None, trae=None, verify=None, cierra=None, version=None,
              espera_s: float = 90) -> tuple[bool, str]:
    """Baja la versión nueva de `p`, comprueba quién la firma, la instala encima (sin borrar nada suyo) y mira que quedó puesta. → (bien, resumen).
    Lo demás (`runner`, `trae`, `verify`, `cierra`, `version`) lo cambian las pruebas; sin `runner`, en ellas no hace nada."""
    from rawflow import preajustes, programas_admin as pa
    real = runner is None
    if real and (pa._testing() or not pa.WIN):
        return False, "En pruebas no se instala nada de verdad."
    if version is None:
        version = lambda: (A.installed().get({"arams": ARAMS, "imagen": "Imagen AI"}.get(p.key, ""), "")      # noqa: E731
                           or next((s.version for s in pa.status_all() if s.prog.key == p.key), ""))
    step(1, 4, "Bajando la versión nueva")
    try:
        path = (trae or _trae)(p, cur, log, progress)
    except NoSePuede as e:
        return False, str(e)
    except Exception as e:  # noqa: BLE001
        return False, f"No pude bajar la versión nueva de {p.name}: {e}. Revisa la conexión y pulsa otra vez «Actualizar»."
    new = _version(path.name)
    try:
        if not new or A.vt(new) <= A.vt(cur):
            NUEVAS.pop(p.key, None)
            return True, f"{p.name} ya estaba al día ({cur})."
        step(2, 4, "Comprobando su firma digital")
        ok, who = (verify or pa.signature_ok)(p, path)
        if not ok:
            return False, f"No ejecuto «{path.name}»: {who}."
        log(f"{p.name}: {new}, firma comprobada ({who}). Instalando…")
        step(3, 4, "Instalándola. Si Windows pide permiso, di que sí")
        if cierra is not None:
            cierra(p)
        elif p.key == "arams":
            _cierra_arams(fuerza=True)
        else:
            pa._close(p, log)
        if (runner or pa._run_wait)(str(path), SILENCIO.get(p.key, "")) == -1:
            return False, f"No se actualizó {p.name}: el instalador no arrancó o Windows no dio permiso. Sigue la {cur}."
        step(4, 4, "Comprobando que quedó puesta")
        t0 = time.time()
        while A.vt(version()) < A.vt(new) and time.time() - t0 < espera_s:            # (el instalador acaba un poco después que su ventana)
            time.sleep(1 if real else 0.01)
        v = version()
        if A.vt(v) < A.vt(new):
            return False, f"El instalador de {p.name} terminó, pero sigue la {v or cur} (¿dijiste «No» al permiso de Windows?). Pulsa otra vez «Actualizar»."
    finally:
        try:                                                     # (medio giga que ya no hace falta)
            if path.parent == pa.download_dir():
                path.unlink(missing_ok=True)
        except OSError:
            pass
    NUEVAS.pop(p.key, None)
    if real:                                                     # (1-ene-2027) la puso RawFlow porque se lo pediste: que al abrirse no lo cuente como un problema
        from rawflow import carpeta
        A.changed(carpeta.datos() / "programas_versiones.json")
    msg = f"{p.name} actualizado: {cur} → {v}."
    try:
        bien, dice = preajustes.ensure(p.key) if real else (True, "")
        msg += "" if bien and not dice else f" Preajuste «{preajustes.NAME}» puesto." if bien else f" Ojo: {dice}."
    except Exception:  # noqa: BLE001
        pass
    return True, msg
