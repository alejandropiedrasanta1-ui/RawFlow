"""Actualizaciones de RawFlow desde GitHub.

RawFlow mira la última versión publicada en https://github.com/<REPO>/releases y, si es más nueva que la instalada,
ofrece actualizar: descarga el instalador de su sistema (Windows: «…Windows-Instalador.exe»; Mac: «…Mac.zip», que
lleva «Instalar RawFlow.app»), comprueba que llegó entero y lo abre. El instalador cierra RawFlow, lo reemplaza y lo
vuelve a abrir; los ajustes y los eventos no se tocan.

Solo se pregunta a GitHub por la última versión (una petición pública, sin cuenta ni datos del equipo). Nunca se
actualiza con un evento en marcha. `RAWFLOW_SIN_ACTUALIZAR=1` lo desactiva.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from collections.abc import Callable

REPO = "alejandropiedrasanta1-ui/RawFlow"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
API_LIST = f"https://api.github.com/repos/{REPO}/releases?per_page=30"   # (5.00) las últimas, para el Mac (26-dic-2026: eran 15, y las 15 últimas fueron todas de Windows)
PAGINAS = 4                                              # (31-dic-2026: 100 de una vez son 440 KB, y GitHub a ratos no las daba; de 30 en 30, hasta que salga una)
INSISTE = (0.8, 2.5)                                     # s de espera entre intentos
HOSTS = ("https://github.com/", "https://objects.githubusercontent.com/", "https://release-assets.githubusercontent.com/")


class UpdateError(Exception):
    pass


def enabled() -> bool:
    return os.environ.get("RAWFLOW_SIN_ACTUALIZAR") != "1" and os.environ.get("RAWFLOW_SIN_APPS") != "1"


def version_tuple(v: str) -> tuple[int, ...]:
    """«v4.19», «4.19.1» → (4, 19) / (4, 19, 1). Lo que no sea número se ignora."""
    return tuple(int(x) for x in re.findall(r"\d+", v.split("-")[0])[:4])


def newer(remote: str, local: str) -> bool:
    a, b = version_tuple(remote), version_tuple(local)
    n = max(len(a), len(b))
    return bool(a) and a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def _asset_for_this_system(assets: list) -> dict | None:
    for a in assets:
        name = str(a.get("name", "")).lower()
        if sys.platform == "win32" and name.endswith(".exe") and "windows" in name:
            return a
        if sys.platform == "darwin" and name.endswith(".zip") and "mac" in name:
            return a
    return None


NO_NET = [False]        # (21-dic-2026) la última consulta no llegó a GitHub (para decirlo al buscar a mano)


def _get_json(url: str, timeout: float):
    """(31-dic-2026, visto en un Mac de GitHub y en el PC del usuario a la vez) GitHub falla a ratos un segundo, y RawFlow se quedaba sin saber que había una
    versión nueva hasta el otro día: se insiste. Lo que no cambia por insistir (no existe, demasiadas preguntas), no."""
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "RawFlow"})
    for espera in (*INSISTE, None):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, ValueError) as e:
            if espera is None or 400 <= (getattr(e, "code", 0) or 0) < 500:
                break
            time.sleep(espera)
    NO_NET[0] = True
    return None


def _offer(rel, current: str) -> dict | None:
    """Lo que se ofrece de una versión publicada: si es más nueva que `current` y trae instalador para este sistema."""
    if not isinstance(rel, dict):
        return None
    tag = str(rel.get("tag_name", ""))
    if rel.get("draft") or rel.get("prerelease") or not newer(tag, current):
        return None
    a = _asset_for_this_system(rel.get("assets") or [])
    if not a:
        return None
    url = str(a.get("browser_download_url", ""))
    if not url.startswith("https://github.com/" + REPO + "/"):
        return None
    digest = str(a.get("digest") or "")
    return {"version": ".".join(str(x) for x in version_tuple(tag)), "name": Path(str(a.get("name"))).name, "url": url,
            "size": int(a.get("size") or 0), "sha256": digest.split(":", 1)[1] if digest.startswith("sha256:") else "",
            "notes": str(rel.get("body") or "").strip()}


def check(current: str, timeout: float = 8.0, manual: bool = False) -> dict | None:
    """La versión publicada más nueva que `current` que trae instalador para este sistema:
    {"version", "name", "url", "size", "sha256", "notes"}. None si no hay nada nuevo (o no hay red).
    (5.00, 10-dic-2026, «en Mac no recibe actualizaciones») Antes solo se miraba la ÚLTIMA: la 4.97 y la 4.98 salieron
    sin Mac (GitHub no tenía un Mac libre) y el Mac no veía ni la 4.96, que sí traía su .zip. Ahora, si la última no
    trae el instalador de este sistema, se busca entre las últimas 100 la más nueva que sí lo traiga.
    (21-dic-2026) manual=True (Soporte › «Buscar ahora»): busca aunque la búsqueda automática esté apagada en
    ⚙ › General; NO_NET dice luego si no se pudo llegar a GitHub."""
    NO_NET[0] = False
    if not enabled() and not (manual and os.environ.get("RAWFLOW_SIN_APPS") != "1"):
        return None
    latest = _get_json(API, timeout)
    if not isinstance(latest, dict):
        return None
    got = _offer(latest, current)
    if got or not newer(str(latest.get("tag_name", "")), current):
        return got
    for n in range(1, PAGINAS + 1):
        rels = _get_json(API_LIST + (f"&page={n}" if n > 1 else ""), timeout)
        if not isinstance(rels, list) or not rels:
            return None
        rels = sorted((r for r in rels if isinstance(r, dict)), key=lambda r: version_tuple(str(r.get("tag_name", ""))), reverse=True)
        o = next((o for o in (_offer(r, current) for r in rels) if o), None)
        if o or not all(newer(str(r.get("tag_name", "")), current) for r in rels):       # (aquí ya salen más viejas que la puesta: las siguientes también lo son)
            return o
    return None


def download(info: dict, progress: Callable[[float], None] = lambda f: None,
             should_stop: Callable[[], bool] = lambda: False) -> Path:
    """Baja el instalador a una carpeta temporal y comprueba tamaño y huella (SHA-256) contra lo que dice GitHub."""
    folder = Path(tempfile.gettempdir()) / "RawFlow-actualizacion"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.iterdir():
        try:
            if old.is_file():
                old.unlink()
        except OSError:
            pass
    dest = folder / info["name"]
    tmp = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(info["url"], headers={"User-Agent": "RawFlow"})
    h = hashlib.sha256()
    got = 0
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
            if not str(r.geturl()).startswith(HOSTS):
                raise UpdateError("La descarga no viene de GitHub: no se instala.")
            while True:
                if should_stop():
                    raise UpdateError("Cancelado.")
                chunk = r.read(1 << 18)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                got += len(chunk)
                if info.get("size"):
                    progress(min(1.0, got / info["size"]))
    except (urllib.error.URLError, OSError) as e:
        tmp.unlink(missing_ok=True)
        raise UpdateError(f"No se pudo descargar la actualización ({e}).")
    except UpdateError:
        tmp.unlink(missing_ok=True)
        raise
    if info.get("size") and got != info["size"]:
        tmp.unlink(missing_ok=True)
        raise UpdateError("La actualización llegó incompleta. Inténtalo otra vez.")
    if info.get("sha256") and h.hexdigest().lower() != info["sha256"].lower():
        tmp.unlink(missing_ok=True)
        raise UpdateError("La actualización no coincide con la publicada (huella distinta): no se instala.")
    os.replace(tmp, dest)
    return dest


def install(path: Path) -> None:
    """Abre el instalador descargado. Quien llama debe cerrar RawFlow justo después: el instalador lo reemplaza y lo
    vuelve a abrir."""
    path = Path(path)
    if sys.platform == "win32":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        from rawflow import carpeta
        aqui = carpeta.raiz()                     # (24-dic-2026) donde está ESTA RawFlow, aunque movieras la carpeta a mano
        subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"]
                         + ([f"/DIR={aqui}"] if aqui else []), creationflags=flags,
                         close_fds=True)
        return
    if sys.platform == "darwin":
        out = path.parent / "instalador"
        subprocess.run(["rm", "-rf", str(out)], check=False)
        r = subprocess.run(["/usr/bin/ditto", "-x", "-k", str(path), str(out)], capture_output=True, text=True)
        apps = sorted(out.glob("*.app"))
        if r.returncode != 0 or not apps:
            raise UpdateError("No se pudo abrir el instalador descargado.")
        # (28-dic-2026) a la que ya está en su carpeta la cambia ahí mismo, sin preguntar; una de antes, en Aplicaciones, pasa por la ventana (¿dónde?)
        from rawflow import carpeta
        aqui = carpeta.raiz()
        subprocess.Popen(["/usr/bin/open", "-n", str(apps[0])] + (["--args", "--actualizar", str(aqui / carpeta.APP)] if aqui else []))
        return
    raise UpdateError("Las actualizaciones automáticas son para Windows y Mac.")
