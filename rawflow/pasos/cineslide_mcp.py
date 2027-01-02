"""RawFlow ↔ CineSlide por MCP (1-dic-2026, el usuario: «créate un API o un MCP y conéctalo con RawFlow para que RawFlow te
entienda»).

Desde la 9.89 CineSlide trae su propio servidor MCP («CineSlide.py --mcp»: JSON-RPC por líneas en stdin/stdout). RawFlow ya no
entra en las funciones internas de CineSlide (cineslide_run.py se rompía si CineSlide cambiaba por dentro): le PIDE el video con
la herramienta cineslide_crear_video y mira cómo va con cineslide_trabajo. Así CineSlide hace exactamente lo de su botón CREAR
VIDEO (detecta boda o XV, sus textos y su música, nombres y fecha de la intro) y además deja la carpeta del ÁLBUM con las mejores
fotos de los protagonistas.

Con un CineSlide anterior a la 9.89 (sin servidor MCP) RawFlow sigue usando cineslide_run.py: pedirle --mcp a uno viejo abriría
su ventana. La versión se lee de la línea VERSION_MOTOR (también está en el CineSlide protegido).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from collections.abc import Callable

MIN_VERSION = (9, 89)
COLGADO_S = 300            # sin ningún avance en 5 min → se corta (como el vigilante de cineslide_run.py)
CIERRE_S = 5.0             # al cerrar la conexión, lo que se le espera a CineSlide antes de cerrarlo RawFlow
_NT = {0xC0000005: "acceso a memoria no válido", 0xC0000409: "desbordamiento de búfer", 0xC0000374: "memoria dañada",
       0xC00000FD: "desbordamiento de pila", 0x40010004: "cerrado por otro programa"}


def exit_text(code: int) -> str:
    """Código de salida de un proceso, legible: Windows «0xC0000005, acceso a memoria no válido»; Mac la señal
    («señal SIGSEGV»); si no, «código N»."""
    if code < 0:
        import signal
        try:
            return f"señal {signal.Signals(-code).name}"
        except ValueError:
            return f"señal {-code}"
    if code > 0xFFFF:
        c = code & 0xFFFFFFFF
        return f"0x{c:08X}" + (f", {_NT[c]}" if c in _NT else "")
    return f"código {code}"


def version(cs_dir: Path | None) -> tuple | None:
    """(9, 89) del CineSlide instalado; None si no se puede leer."""
    try:
        f = Path(cs_dir) / "CineSlide.py"
        with open(f, encoding="utf-8", errors="replace") as fh:
            for i, linea in enumerate(fh):
                m = re.match(r'^VERSION_MOTOR\s*=\s*"(\d+)\.(\d+)"', linea)
                if m:
                    return int(m.group(1)), int(m.group(2))
                if i > 4000:
                    break
    except OSError:
        pass
    return None


def soporta_mcp(cs_dir: Path | None) -> bool:
    v = version(cs_dir)
    return bool(v) and v >= MIN_VERSION


class ClienteMCP:
    """Cliente MCP por stdio, el mínimo que hace falta: initialize, tools/list y tools/call."""

    def __init__(self, py: Path, cs_dir: Path, cwd: Path | None = None, env: dict | None = None):
        self.p = subprocess.Popen([str(py), str(Path(cs_dir) / "CineSlide.py"), "--mcp"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=str(cwd) if cwd else None,
                                  env=dict(env or os.environ, PYTHONIOENCODING="utf-8"),
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.matado = False                # True si no se cerró solo en CIERRE_S y lo cerró RawFlow
        self._n = 0
        self._resp: dict = {}
        self._cv = threading.Condition()
        self._fin = False
        threading.Thread(target=self._leer, daemon=True, name="cineslide-mcp").start()

    @property
    def pid(self) -> int:
        return self.p.pid

    def _leer(self):
        for linea in self.p.stdout:
            try:
                m = json.loads(linea.decode("utf-8", "replace"))
            except ValueError:
                continue
            if isinstance(m, dict) and m.get("id") is not None:
                with self._cv:
                    self._resp[m["id"]] = m
                    self._cv.notify_all()
        with self._cv:
            self._fin = True
            self._cv.notify_all()

    def pedir(self, metodo: str, params: dict | None = None, timeout: float = 60.0,
              parar: Callable[[], bool] | None = None) -> dict:
        """parar(): se mira cada medio segundo mientras se espera (un álbum largo se puede cancelar)."""
        with self._cv:
            self._n += 1
            i = self._n
        m = {"jsonrpc": "2.0", "id": i, "method": metodo}
        if params is not None:
            m["params"] = params
        try:
            self.p.stdin.write((json.dumps(m) + "\n").encode("utf-8"))
            self.p.stdin.flush()
        except OSError as exc:
            raise RuntimeError("CineSlide (MCP) se cerró: %s" % exc)
        fin = time.monotonic() + timeout
        with self._cv:
            while i not in self._resp:
                if self._fin:
                    raise RuntimeError("CineSlide (MCP) se cerró sin responder.")
                resto = fin - time.monotonic()
                if resto <= 0:
                    raise TimeoutError("CineSlide (MCP) no respondió a %s en %.0f s." % (metodo, timeout))
                if parar is not None and parar():
                    raise RuntimeError("Cancelado.")
                self._cv.wait(min(resto, 0.5))
            r = self._resp.pop(i)
        if "error" in r:
            raise RuntimeError("CineSlide (MCP): %s" % r["error"].get("message"))
        return r.get("result") or {}

    def notificar(self, metodo: str):
        try:
            self.p.stdin.write((json.dumps({"jsonrpc": "2.0", "method": metodo}) + "\n").encode("utf-8"))
            self.p.stdin.flush()
        except OSError:
            pass

    def iniciar(self, timeout: float = 60.0) -> dict:
        """initialize + tools/list: {nombre de la herramienta: sus parámetros (inputSchema.properties)}."""
        self.pedir("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                  "clientInfo": {"name": "RawFlow", "version": "1"}}, timeout)
        self.notificar("notifications/initialized")
        return dict((h["name"], set(((h.get("inputSchema") or {}).get("properties") or {}).keys()))
                    for h in self.pedir("tools/list", {}, timeout).get("tools", []))

    def llamar(self, herramienta: str, args: dict, timeout: float = 120.0,
               parar: Callable[[], bool] | None = None) -> dict:
        r = self.pedir("tools/call", {"name": herramienta, "arguments": args}, timeout, parar)
        txt = "".join(c.get("text", "") for c in r.get("content", []) if c.get("type") == "text")
        try:
            datos = json.loads(txt) if txt else {}
        except ValueError:
            datos = {"texto": txt}
        if r.get("isError"):
            raise RuntimeError(str(datos.get("error") or txt or "error de CineSlide"))
        return datos

    def cerrar(self) -> int | None:
        """Cierra la conexión (así termina un servidor MCP) y devuelve cómo acabó CineSlide (0 = bien)."""
        try:
            self.p.stdin.close()
        except OSError:
            pass
        try:
            self.p.wait(CIERRE_S)
        except subprocess.TimeoutExpired:
            self.matado = True
            self.p.kill()
            try:
                self.p.wait(5)
            except subprocess.TimeoutExpired:
                pass
        return self.p.returncode


class Sesion:
    """(1-dic-2026) UNA conexión con CineSlide (un solo arranque, sin ventana) para todo lo que RawFlow le pida en el paso:
    el video y, aparte, el álbum. RawFlow decide qué se hace y DÓNDE queda cada cosa (sus carpetas numeradas).

        with Sesion(py, cs_dir, cs_data, parar, matar) as s:
            s.video(fotos, tmp, "Presentación", "4", 3.0, avance)
            s.album(fotos, carpeta_album, 20)
    """

    def __init__(self, py: Path, cs_dir: Path, cs_data: Path | None, parar: Callable[[], bool],
                 matar: Callable[[int], None] | None = None):
        self.parar, self.matar = parar, matar
        self.codigo: int | None = None                 # cómo acabó CineSlide al cerrar la sesión (0 = bien)
        self.c = ClienteMCP(py, cs_dir, cs_data)
        try:
            self.herramientas = self.c.iniciar()
        except Exception:
            self.c.cerrar()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self.c.p.poll() is None and self.matar is not None and self.parar():
            self.matar(self.c.pid)                        # cancelado: CineSlide y lo que lanzó (el codificador de video)
        self.codigo = self.c.cerrar()
        return False

    def video(self, fotos: Path, salida: Path, nombre: str, tema: str, segundos: float,
              al_avanzar: Callable[[float, str], None], evento: dict | None = None) -> dict:
        """Los dos videos (horizontal y vertical), SIN álbum (ese lo pide RawFlow aparte, donde él diga). → resultado.
        (7-dic-2026) `evento` = lo que RawFlow ya sabe del evento (tipo_evento.datos_evento): {"ocasion": "Boda" | "XV años" | "",
        "fecha": "AAAA-MM-DD" | ""}. La ocasión que sabe RawFlow manda (CineSlide no la vuelve a adivinar por los colores) y,
        con CineSlide 10.2+, la intro lleva arriba los nombres o «Nuestra Boda» / «Mis XV Años» y abajo esa fecha. Con un CineSlide anterior
        no se pide la intro: tomaba como nombres las carpetas de RawFlow («Presentacion»).
        (7-dic-2026, probado con el CineSlide de verdad) Siempre se manda `nombres_intro`: sin darlo, CineSlide saca los nombres
        de las carpetas («XV años - 26 nov 2026/2 Fotos finales» dentro de «ev_xv» → «Ev»). (Pedido: «sí, con nombres») van los
        de `evento["nombres"]`, que solo salen si el evento sigue el formato de RawFlow («Boda - 14 nov 2026 Ana y Luis» →
        «Ana & Luis»; «14 NOV ZONA 11 BODA» → ninguno); si no hay, "" = «Nuestra Boda» / «Mis XV Años»."""
        if "cineslide_crear_video" not in self.herramientas:
            raise RuntimeError("este CineSlide no tiene la herramienta cineslide_crear_video")
        c, parar = self.c, self.parar
        evento = evento or {}
        args = {"carpeta": str(fotos), "carpeta_salida": str(salida), "nombre": nombre, "tema": str(tema),
                "segundos_por_foto": segundos, "formato": "los dos", "ocasion": evento.get("ocasion") or "auto", "album": False}
        params = self.herramientas.get("cineslide_crear_video", set())
        if "fecha" in params and "nombres_intro" in params:          # CineSlide 10.2+: entiende la fecha y los nombres
            args["intro"] = True
            args["nombres_intro"] = evento.get("nombres") or ""      # '' = «Nuestra Boda» / «Mis XV Años», no las carpetas
            if evento.get("fecha"):
                args["fecha"] = evento["fecha"]
        t = c.llamar("cineslide_crear_video", args, 120, parar)
        trabajo = t["id"]
        ult, visto = (None, None), time.monotonic()
        while True:
            if parar():
                try:
                    c.llamar("cineslide_cancelar", {"id": trabajo}, 15)
                except Exception:  # noqa: BLE001
                    pass
                raise RuntimeError("Cancelado.")
            try:                                       # (1-ene-2027) «Parar» se mira también mientras contesta, y una respuesta lenta (el PC a tope
                t = c.llamar("cineslide_trabajo", {"id": trabajo}, 60, parar)                  # codificando) no tira el video: se le pregunta otra vez
            except TimeoutError:
                if time.monotonic() - visto > COLGADO_S:
                    raise RuntimeError("CineSlide no contestó en %d min." % max(1, COLGADO_S // 60)) from None
                continue
            except RuntimeError:
                if parar():                            # (cancelado a media respuesta: que CineSlide también lo sepa)
                    continue
                raise
            if t.get("estado") == "terminado":
                return t.get("resultado") or {}
            if t.get("estado") in ("error", "cancelado"):
                raise RuntimeError(t.get("error") or t["estado"])
            ahora = (t.get("progreso"), t.get("texto"))
            if ahora != ult:
                ult, visto = ahora, time.monotonic()
                al_avanzar(float(t.get("progreso") or 0.0) / 100.0, str(t.get("texto") or ""))
            elif time.monotonic() - visto > COLGADO_S:
                raise RuntimeError("CineSlide no avanzó en %d min." % (COLGADO_S // 60))
            time.sleep(1.0)

    def puede_album(self) -> bool:
        return "cineslide_album" in self.herramientas

    def album(self, fotos: Path, carpeta: Path, cantidad: int = 20) -> dict:
        """Las `cantidad` mejores fotos de los protagonistas en la carpeta EXACTA `carpeta` (la que decide RawFlow). Con
        CineSlide 9.89 (sin 'carpeta_album') se le pide junto a ella y se pasa a su sitio. → {"carpeta", "fotos", ...}"""
        carpeta = Path(carpeta)
        args = {"carpeta": str(fotos), "cantidad": int(cantidad), "ocasion": "auto"}
        exacta = "carpeta_album" in self.herramientas.get("cineslide_album", set())
        if exacta:
            args["carpeta_album"] = str(carpeta)
        else:
            args.update(destino=str(carpeta.parent), nombre=carpeta.name)
        r = self.c.llamar("cineslide_album", args, 1800, self.parar)
        hecha = Path(r.get("carpeta") or "") if r.get("carpeta") else None
        if hecha and not exacta and hecha.is_dir() and hecha != carpeta:
            if carpeta.exists():
                import shutil
                shutil.rmtree(carpeta, ignore_errors=True)
            hecha.replace(carpeta)
            r["carpeta"] = str(carpeta)
        return r
