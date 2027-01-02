"""Paso 4 en Windows sin clave API: maneja la app ImagenAI (con tu sesión ya iniciada) como lo harías tú.

Es el mismo camino que rawflow/imagen_ui.py hace en el Mac, con los mismos rótulos (la app es la misma):
  ImagenAI → Proyectos → Nuevo proyecto → Carpeta → Explorar → <evento>/2 DNGs → Elegir carpeta
  → nombre = evento · tipo Bodas → Siguiente → Siguiente (perfil) → Crear proyecto
  → esperar a que la lista diga que está lista para revisar → Revisar Ediciones → Descargar todas las ediciones
  → Descargar ediciones (esto es lo que COBRA Imagen) → las ediciones quedan dentro de los DNG.

(1-ene-2027) El Mac usa todo lo de Imagen que hay aquí, con sus propias manos: pasos/imagen_mac.py (`s.MAC`).

Los botones se encuentran leyendo la pantalla (rawflow/winscreen.py: captura + OCR de Windows), no con coordenadas
fijas: la ventana de ImagenAI no deja leerlos por accesibilidad. Nunca se toca el inicio de sesión ni nada de la
cuenta: solo se pulsan los mismos botones que pulsarías tú.

`charge_ok=False` llega hasta tener la edición lista y se para ANTES de descargar (nada se cobra): para pruebas.
"""
from __future__ import annotations

import collections
import contextlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path
from collections.abc import Callable

from rawflow import core, live
from rawflow import winscreen as ws
from rawflow.pasos import bridge_directo, imagen_directo
from rawflow.imagen_ui import SIN_ESTADO, UIError, _key, fin_de_descarga, lista_para_bajar, norm, opcion_adobe, otra_carpeta, ruta_ajena

Log = Callable[[str], None]
EXE = "ImagenAI.exe"
_ROAM = Path(os.environ.get("APPDATA") or (Path.home() / "AppData/Roaming"))
WORK = core.carpeta.datos()
LOGS = (Path.home() / "Library/Application Support" if sys.platform == "darwin" else _ROAM) / "ImagenAI" / "logs"
HIST = WORK / "imagen_proyectos.txt"
PROG = [lambda f: None]

DL_TRIES = 3          # descargas de ediciones de un mismo proyecto antes de dar el paso por fallido
DL_WAIT = 15          # segundos entre una y otra (×1, ×2…)
PROMPT_WAIT = 15      # tras «SUCCESS», segundos esperando la pregunta «¿Dónde quieres revisar?»
SETTLE_WAIT = 60      # tras «SUCCESS», segundos para que los DNG terminen de llevar las ediciones
RETAP_AFTER = 20      # segundos con el botón «Descargar ediciones» aún en pantalla antes de pulsarlo otra vez
RETAP_MAX = 3         # …como mucho estas veces
START_CHECK = 8       # (con registro de Imagen) segundos tras el clic para saber si la descarga empezó
NOSTART_GIVEUP = 25   # sin diálogo y sin descarga a estos segundos: el clic se perdió, se reabre (no ~8 min)
NOSTART_EXTRA = 3     # reaperturas por «no arrancó» que no gastan intentos (no se ha descargado ni cobrado nada)


_UP_LEFT: dict = {}                # (14-dic-2026) el «quedan» de cada subida a Imagen, suavizado


DXO_POPUP = "aviso cerrado: "      # lo que devuelve dxo_modules_dialog cuando lo que había era otro aviso


def dxo_modules_dialog(should_stop=lambda: False) -> str | None:
    """(7-dic-2026, prueba general con 5 fotos: «DxO no empezó (0 de 5)», 3 intentos y el evento parado) En Windows
    PureRAW por lotes va MINIMIZADO; con un equipo nuevo (cámara + objetivo: Canon EOS 600D + EF-S 18-55) abre dentro
    el aviso «Módulos ópticos DxO» y no procesa nada hasta que alguien elige. Como en el Mac (imagen_ui), se acepta lo
    que propone PureRAW (el equipo que ya trae marcado): Enter = «Guardar», descarga el módulo y empieza (medido: el
    DNG sale bien). Solo si el OCR ve ese aviso; si no, la ventana se vuelve a minimizar. Devuelve el equipo o None."""
    wins = [w for w in ws.windows() if w["exe"].lower().startswith(("pureraw", "dxo pureraw"))]
    if not wins:
        return None
    w = max(wins, key=lambda w: w["rect"][2] * w["rect"][3])
    hwnd = w["hwnd"]
    ws.begin_action(should_stop)
    try:
        ws.user32.ShowWindow(hwnd, 9)                          # SW_RESTORE (va minimizada)
        ws._force_foreground(hwnd)                             # delante: Imagen (abierta por adelantado) no la tapa
        time.sleep(0.8)
        r = ws.windows_rect(hwnd)
        boxes = ws.ocr(r) if r and r[2] > 50 and r[3] > 50 else []
        title = [b for b in boxes if "modulos opticos" in norm(b["t"]) or "optics modules" in norm(b["t"])]
        if not title:
            # (21-dic-2026, «para todos los programas») ¿lo que lo para es su pantalla de iniciar sesión o activar?
            # Con la cuenta guardada en ⚙ › Programas › DxO PureRAW, RawFlow entra (pasos/sesion.py). Una vez.
            from rawflow import sesion
            if sesion.asks(boxes):
                return _dxo_login(w, should_stop)
            # (20-dic-2026) ¿y si lo que lo para es su aviso de «nueva versión disponible» o las novedades? Se deja
            # para luego con su botón («Más tarde», «Omitir esta versión»…), nunca «Descargar» ni «Actualizar».
            no = _popup_no(boxes)
            if no is not None:
                ws.click(no["x"] + no["w"] / 2, no["y"] + no["h"] / 2)
                time.sleep(0.8)
                ws.user32.ShowWindow(hwnd, 7)
                return DXO_POPUP + no["t"].strip()[:40]
            ws.user32.ShowWindow(hwnd, 7)                      # SW_SHOWMINNOACTIVE: como estaba
            return None
        btn = [b for b in boxes if norm(b["t"]).strip() in ("guardar", "save") and b["y"] > title[0]["y"]]
        gear = [b["t"].strip(" •·") for b in boxes if "+" in b["t"] and b["y"] > title[0]["y"]
                and (not btn or b["y"] < btn[0]["y"])]
        if ws.foreground().get("hwnd") == hwnd:
            ws.keys("enter")                                   # el botón azul, «Guardar», es el de por defecto
        elif btn:
            b = max(btn, key=lambda x: x["y"])
            ws.click(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)
        else:
            return None
        return gear[0] if gear else "un equipo nuevo"
    finally:
        ws.end_action()


DXO_LOGIN = "sesión: "          # (lo que devuelve dxo_modules_dialog si DxO pedía iniciar sesión)
_DXO_LOGIN_AT = [0.0]


def _dxo_login(w: dict, should_stop=lambda: False) -> str:
    """DxO pide iniciar sesión: «sesión: ok» si entró con la cuenta guardada; si no, «sesión: <qué hacer>». Una vez
    cada 10 min (si no entró, no se reintenta en bucle con la misma contraseña)."""
    from rawflow import sesion
    if time.time() - _DXO_LOGIN_AT[0] < 600:
        return DXO_LOGIN + sesion.aviso("no_entro", "DxO PureRAW", "DxO PureRAW")
    _DXO_LOGIN_AT[0] = time.time()
    s = Screen(lambda m: None, should_stop, exe=w["exe"])
    r = sesion.entrar(s, "dxo", "DxO PureRAW")
    if r == sesion.HECHO:
        try:
            ws.user32.ShowWindow(w["hwnd"], 7)      # como estaba: minimizada (PureRAW por lotes trabaja así)
        except Exception:  # noqa: BLE001
            pass
    return DXO_LOGIN + ("ok" if r == sesion.HECHO else sesion.aviso(r, "DxO PureRAW", "DxO PureRAW"))


def _prog(f: float) -> None:
    try:
        PROG[0](max(0.0, min(1.0, f)))
    except Exception:  # noqa: BLE001
        pass


def _mmss(sec: float) -> str:
    from rawflow.timing import left_str              # (11-dic-2026) «45 s», «6:42» o «1 h 05 min» (no «340:07»)
    return left_str(sec)


def app_path() -> Path | None:
    from rawflow import programas
    return programas.imagen()


def no_apps() -> bool:
    """RAWFLOW_SIN_APPS=1 (lo ponen las pruebas del proyecto): RawFlow NUNCA abre ni maneja ImagenAI, Bridge ni
    Retouch4me de verdad. El 23-nov-2026 una prueba simulada creó un proyecto «p01_evento» en la cuenta real de
    Imagen porque nada se lo impedía."""
    return os.environ.get("RAWFLOW_SIN_APPS") == "1"


def available() -> bool:
    return sys.platform == "win32" and not no_apps() and app_path() is not None


# ------------------------------------------------------------------ plan de la cuenta
# (18-dic-2026, el usuario: «quiero que me digas aquí cuántas fotos puedo editar en Imagen AI y si tengo plan activo o
# plan de prueba») La app de Imagen no guarda el plan en ningún archivo (ni su base de usuario ni su Local Storage), pero
# lo anota en su registro cada vez que prepara una descarga:
#   · «export_price_estimate» / «unified_download_blocked_by_trial»: "trial":{"photos_for_trial":2000,
#     "photos_left_before_export":0,…} en prueba, "trial":null con plan de pago;
#   · «bypass_download_requested» y, desde el 31-dic-2026, «unified_download_started»: "trialPhotosLeft":null (pago) o el número que queda (prueba).
# Ese 18-dic la cuenta pasó de "trial":null (todos los eventos hasta el 17-dic) a la prueba con 0 de 2.000, y Imagen
# bloqueó la descarga de un proyecto de 1.044 fotos («unified_download_blocked_by_trial»).
_PLAN_RE = re.compile(r'^\[(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)[^\]]*\] \w+: (?:export_price_estimate|'
                      r'unified_download_blocked_by_trial|bypass_download_requested|unified_download_started) .*?'
                      r'(?:"trial":(null|\{[^}]*\})|"trialPhotosLeft":(null|\d+))', re.M)
_plan_cache: dict = {}


def _imagen_logs() -> Path | None:
    if sys.platform == "darwin":
        return LOGS
    base = os.environ.get("APPDATA")
    return Path(base) / "imagenai" / "logs" if base else None


_UID_RE = re.compile(r'"user_id":"(\d+)"')
# Cómo dice Imagen en su registro que crea un proyecto: hasta la 27.10.9, «createProjectInServerFn» con su nombre; desde la 27.10.23 (31-dic-2026), nada de eso:
# «studio.ensureProjectStore» al crearlo y «studio.getEditorViewData», con el nombre, al abrirlo (1-ene-2027, visto en los registros de este PC).
CREADO = ("createProjectInServerFn", "studio.ensureProjectStore", "writeAdvancedOptionsToStore")
_NEW_PROJECT_RE = re.compile(r'createProjectInServerFn .*?\\"name\\":\\"((?:[^"\\]|\\\\.)*?)\\"|studio\.getEditorViewData","args":\[\{"id":"[^"]*","name":"((?:[^"\\]|\\.)*)"')


def _line_uid(text: str, pos: int) -> str | None:
    """El "user_id" de la línea del registro de Imagen que pasa por `pos` (lo lleva al final), o None."""
    end = text.find("\n", pos)
    m = _UID_RE.search(text, pos, len(text) if end < 0 else end)
    return m.group(1) if m else None


def _log_texts(limit: int = 15):
    """El texto de los registros de Imagen, del más nuevo al más viejo (también los .gz)."""
    import gzip
    d = _imagen_logs()
    try:
        files = sorted((p for p in d.iterdir() if p.name.startswith("renderer.")
                        and (p.name.endswith(".log") or p.name.endswith(".log.gz"))), key=lambda p: p.name, reverse=True)
    except (OSError, AttributeError):
        return
    for p in files[:limit]:
        try:
            raw = gzip.decompress(p.read_bytes()) if p.name.endswith(".gz") else p.read_bytes()
        except (OSError, EOFError):
            continue
        yield raw.decode("utf-8", "replace")


_acc_cache: dict = {}


def account() -> str | None:
    """La cuenta de Imagen con la sesión iniciada: el "user_id" de lo último que escribió su registro. None si no se
    sabe (o en pruebas). Mientras el registro no cambie, no se vuelve a leer (tras un evento pesa 3 MB: 70 ms cada vez, y
    el «Chequeo» la pregunta varias veces)."""
    if no_apps():
        return None
    try:
        key = tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size)
                    for p in sorted(_imagen_logs().glob("renderer.*"), reverse=True)[:4])
    except (OSError, AttributeError):
        key = ()
    if key and _acc_cache.get("key") == key:
        return _acc_cache["uid"]
    uid = None
    for text in _log_texts(4):
        ids = _UID_RE.findall(text)
        if ids:
            uid = ids[-1]
            break
    _acc_cache.update(key=key, uid=uid)
    return uid


def project_account(name: str) -> str | None:
    """La cuenta de Imagen con la que se creó el proyecto `name` (la última vez que se creó uno con ese nombre), según
    su registro. None si no consta."""
    if no_apps() or not name:
        return None
    want = norm(name).strip()
    for text in _log_texts():
        hit = None
        for m in _NEW_PROJECT_RE.finditer(text):
            if norm((m.group(1) or m.group(2) or "").replace('\\\\"', '"').replace('\\"', '"')).strip() == want:
                hit = m
        if hit is not None:
            return _line_uid(text, hit.end())
    return None


def plan() -> dict | None:
    """Lo último que anotó la app de Imagen sobre la cuenta: {"prueba": bool, "quedan": fotos de prueba que quedan o
    None, "total": fotos de la prueba o None, "cuando": datetime local} o None si nunca preparó una descarga (o no hay
    registro). Solo lee sus registros, del más nuevo al más viejo (también los .gz)."""
    import datetime
    import gzip
    if no_apps():                                      # (pruebas: nunca el registro de Imagen de este PC; con él, un
        return None                                    # «Empezar» de test_duplicados abría el aviso de prueba y se colgaba)
    d = _imagen_logs()
    if d is None or not d.is_dir():
        return None
    try:
        files = sorted((p for p in d.iterdir() if p.name.startswith("renderer.")
                        and (p.name.endswith(".log") or p.name.endswith(".log.gz"))), key=lambda p: p.name, reverse=True)
        key = tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in files[:2])
    except OSError:
        return None
    if _plan_cache.get("key") == key:
        return _plan_cache.get("plan")
    found = None
    cur = None                                         # la cuenta con la sesión iniciada (ver account)
    for p in files[:15]:                               # (≈15 días de registro; los eventos se exportan casi a diario)
        try:
            raw = gzip.decompress(p.read_bytes()) if p.name.endswith(".gz") else p.read_bytes()
        except (OSError, EOFError):
            continue
        text = raw.decode("utf-8", "replace")
        if cur is None:
            ids = _UID_RE.findall(text)
            cur = ids[-1] if ids else None
        # (20-dic-2026) El usuario cerró sesión y entró con OTRA cuenta de Imagen (prueba nueva): lo último anotado era
        # «0 de 2.000» de la cuenta de antes, y el botón y el aviso «la prueba no alcanza» lo daban por bueno. Cada
        # línea del registro lleva su "user_id": solo vale lo que Imagen dijo de la cuenta que está abierta ahora.
        ms = [m for m in _PLAN_RE.finditer(text) if cur is None or _line_uid(text, m.end()) in (None, cur)]
        if not ms:
            continue
        m = ms[-1]
        cuando = datetime.datetime.fromisoformat(m.group(1)).replace(tzinfo=datetime.timezone.utc).astimezone()
        if m.group(2) is not None:                     # "trial": null o {…}
            if m.group(2) == "null":
                found = {"prueba": False, "quedan": None, "total": None, "cuando": cuando}
            else:
                try:
                    t = json.loads(m.group(2))
                except ValueError:
                    continue
                found = {"prueba": True, "quedan": t.get("photos_left_before_export"),
                         "total": t.get("photos_for_trial"), "cuando": cuando}
        else:                                          # "trialPhotosLeft": null o un número
            v = m.group(3)
            tot = re.findall(r'"photos_for_trial":(\d+)', " ".join(q.group(2) or "" for q in ms))      # (lo dijo al abrir el diálogo)
            found = {"prueba": v != "null", "quedan": None if v == "null" else int(v), "total": int(tot[-1]) if tot and v != "null" else None,
                     "cuando": cuando}
        break
    _plan_cache.update(key=key, plan=found)
    return found


def plan_text(p: dict | None) -> tuple[str, str, bool]:
    """(texto corto para el botón, frase para el aviso, ¿mal?) del plan de `plan()`."""
    if not p:
        return "", ("Plan de Imagen: aún no lo sé (Imagen lo dice al preparar una descarga; todavía no ha preparado "
                    "ninguna con esta cuenta en este equipo)."), False
    cuando = p["cuando"].strftime("%d-%m %H:%M")
    if not p["prueba"]:
        return "plan de pago", (f"Plan de Imagen: de pago, sin límite de prueba (lo dijo Imagen el {cuando}, al "
                                "preparar una descarga)."), False
    q, tot = p.get("quedan"), p.get("total")
    mil = lambda n: f"{n:,}"                          # noqa: E731  (2,000: como lo escribe Windows en Guatemala)
    de = f" de {mil(tot)}" if tot else ""
    if q is None:
        return "plan de prueba", f"Plan de Imagen: de prueba (lo dijo Imagen el {cuando}).", False
    corto = f"prueba: {mil(q)}{de} fotos"
    larga = (f"Plan de Imagen: de PRUEBA, quedan {mil(q)}{de} fotos (lo dijo Imagen el {cuando}, al preparar una "
             "descarga).")
    if q <= 0:
        larga += (" Con 0, Imagen no deja descargar las ediciones y el paso de Imagen se quedaría parado: activa un "
                  "plan en Imagen o usa «Editar con RawFlow».")
    return corto, larga, q <= 0


# ------------------------------------------------------------------ pantalla
# (7-dic-2026, prueba completa) Con el aviso de licencia de Adobe abierto («No podemos verificar el estado de tu
# suscripción», código 12015) Bridge no abre ningún menú. RawFlow lo minimizaba como «ventana que tapa» y el paso
# fallaba 4 veces con «No se abrió Exportación personalizada». Ahora se dice qué pasa y el evento espera a «Reintentar».
ADOBE_LICENSE_EXES = ("adobe_licensing_wf.exe", "adobe_licensing_helper.exe")
ADOBE_LICENSE_MSG = ("Adobe no deja usar Bridge: su aviso de licencia dice que no puede verificar la suscripción "
                     "(no llega a los servidores de Adobe). Resuélvelo en esa ventana y pulsa Reintentar")


DIRECTOS = [0]                        # cuántas veces se ha pulsado o escrito sin el ratón ni el teclado de la persona


class Screen:
    """Lo mismo que imagen_ui.Screen (leer rótulos, tocar, escribir), sobre una ventana de Windows."""
    MAC = False

    def __init__(self, log: Log, should_stop=lambda: False, exe: str = EXE):
        self.log, self.should_stop, self.exe = log, should_stop, exe
        self.rect = (0, 0, 0, 0)
        self._last = ("", [])
        self._fcheck = 0.0
        self._blind = False           # True: la última vez Windows no dejó la ventana delante (no se pulsa a ciegas)
        self._block_t = self._block_told = 0.0     # (22-dic-2026) cuándo se miró y se dijo que algo suyo la bloquea
        try:
            ws.APP_EXES.add(exe.lower())  # modo tranquilo: sus ventanas van al monitor de trabajo y no son «de la persona»
        except Exception:  # noqa: BLE001
            pass

    # ---- ventana
    def window(self) -> dict | None:
        """La ventana del programa que está más delante (su diálogo, si tiene uno abierto; si no, la principal)."""
        wins = [w for w in ws.windows(exe=self.exe) if w["rect"][2] > 300 and w["rect"][3] > 200 and not w["min"]]
        return wins[0] if wins else None

    def main_window(self) -> dict | None:
        allw = ws.windows(exe=self.exe)
        wins = [w for w in allw if w["rect"][2] > 300 and w["rect"][3] > 200]
        if not wins:
            # 25-nov-2026: Imagen MINIMIZADA mide 199×34 y no contaba como ventana: RawFlow dejaba de verla y esperaba
            # 20 min una descarga que no había empezado. Minimizada también vale (front() la devuelve a su sitio).
            wins = [w for w in allw if w["min"] and w["title"].strip()]
        return max(wins, key=lambda w: w["rect"][2] * w["rect"][3]) if wins else None

    _SYSTEM = ("explorer.exe", "rawflow.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe",
               "searchhost.exe", "searchapp.exe", "textinputhost.exe", "applicationframehost.exe", "dwm.exe")

    def _covering(self) -> list[dict]:
        """Ventanas de OTROS programas que tapan (más del 3 %) la del programa."""
        w = self.window()
        if not w:
            return []
        x, y, ww, hh = w["rect"]
        res = []
        for o in ws.windows():                                   # de delante hacia atrás
            if o["hwnd"] == w["hwnd"]:
                break
            exe = (o.get("exe") or "").lower()
            system = self._SYSTEM if not ws.QUIET[0] else tuple(e for e in self._SYSTEM if e not in (
                "explorer.exe", "applicationframehost.exe"))     # (modo tranquilo: ya no se pone delante para leer:
            if o["min"] or not exe or exe == self.exe.lower() or exe in system:   # una carpeta abierta la taparía)
                continue
            if o.get("pid") == os.getpid():                      # RawFlow misma (también desde el código, con
                continue                                         # python.exe): su pantalla y su botón «Parar» no
            if exe == "explorer.exe" and not o.get("title"):     # (el escritorio y la barra de tareas, nunca)
                continue
            ox, oy, ow, oh = o["rect"]
            ix, iy = min(x + ww, ox + ow) - max(x, ox), min(y + hh, oy + oh) - max(y, oy)
            if ix > 0 and iy > 0 and ix * iy > 0.03 * ww * hh:
                res.append(o)
        return res

    def _uncover(self) -> bool:
        """Minimiza las ventanas de OTROS programas que tapan la del programa. 25-nov-2026: una ventana «siempre
        visible» (Claude) quedaba encima de Imagen aunque Imagen estuviera delante; RawFlow leía en pantalla el texto
        de esa ventana, sus clics caían en ella y el paso 4 se paró varias veces. Solo se minimiza (nada se cierra).
        26-nov-2026: se COMPRUEBA que quedó al descubierto (antes no se miraba) y, si no, queda dicho en el registro.
        True = nada la tapa."""
        lic = [o for o in ws.windows() if self.exe.lower() == BRIDGE_EXE.lower() and (o.get("exe") or "").lower() in ADOBE_LICENSE_EXES]
        if lic:                                              # (7-dic-2026) no se minimiza: hay que contestarla
            raise UIError(f"{ADOBE_LICENSE_MSG} (ventana «{lic[0]['title'] or 'Adobe'}»).")
        try:
            if ws.QUIET[0]:                              # (9-dic-2026) primero, la del programa al monitor de trabajo
                ws.keep_on_work(self.exe)
            # y lo que esté en el OTRO monitor (el de la persona) no se toca nunca: en «Boda - 9 dic 2026» Imagen se
            # abrió en el derecho y se minimizó el Chrome de la persona
            tapan = [o for o in self._covering() if ws.on_work(o["rect"])]
            for o in tapan:
                self.log(f"   («{o['title'][:40] or o.get('exe')}» tapaba la ventana: la minimizo)")
                ws.user32.ShowWindow(o["hwnd"], 6)               # SW_MINIMIZE
                time.sleep(0.3)
            if not tapan:
                return True
            siguen = [o for o in self._covering() if ws.on_work(o["rect"])]
            for o in siguen:
                self.log(f"   ⚠ «{o['title'][:40] or o.get('exe')}» sigue tapando la ventana (no se deja minimizar)")
            return not siguen
        except Exception:  # noqa: BLE001
            return True

    def _is_front(self) -> bool:
        return (ws.foreground().get("exe") or "").lower() == self.exe.lower()

    DELANTE_S = (0.6, 1.5, 3.0)                      # lo que se espera antes de cada nuevo intento de ponerla delante

    def front(self, force: bool = False) -> None:
        """Si otra ventana se puso delante, vuelve a traer la del programa (RawFlow solo ve y toca lo de delante).
        26-nov-2026: lo que devuelve ws.activate no se miraba; si Windows no la deja delante se prueba UNA vez más y,
        si tampoco, UIError: antes se seguía y los clics caían a ciegas en la ventana de otro programa."""
        if not force and time.time() - self._fcheck < 1.5:
            return
        if self.should_stop():
            raise UIError("Cancelado.")
        # 30-nov-2026: con la pantalla bloqueada/apagada (4 a. m.) no hay ventana delante y Windows no deja traer
        # ninguna: se gastaban los 4 intentos en 30 s y el paso 4 acababa en error. Ahora se ESPERA, como al leer.
        self._wait_unlocked()
        self._wait_prompt()
        self._fcheck = time.time()
        ws.keep_on_work(self.exe)                  # modo tranquilo: sus ventanas, en el monitor de trabajo
        self._uncover()
        if self._is_front():
            self._blind = False
            self._maximized()
            return
        w = self.window() or self.main_window()
        if not w:
            return
        for k in range(len(self.DELANTE_S) + 1):          # (28-dic-2026: eran 2 seguidas, y rendirse costaba un intento entero del paso, ~20 s)
            if k:
                if k == 1:
                    self.log(f"   (Windows no deja {self.exe[:-4]} delante: lo intento otra vez)")
                self._uncover()
                time.sleep(self.DELANTE_S[k - 1])
                if self.should_stop():
                    raise UIError("Cancelado.")
                w = self.window() or self.main_window() or w
            big = w["rect"][2] > 900 or w["min"]          # minimizada: es la principal, vuelve maximizada
            ok = ws.activate(w["hwnd"], maximize=big, primary=big)
            time.sleep(0.5)
            if ok or self._is_front():
                self._blind = False
                return
        self._not_front()

    def _maximized(self) -> None:
        """(16-dic-2026, el usuario: «maximiza las pestañas para que tengas más control») Delante pero SIN maximizar
        (Imagen quedó a 1280 × 750 y su «Siguiente» no cabía): se maximiza en el monitor de trabajo, así todos sus
        botones se ven y caen siempre en el mismo sitio. Solo la ventana principal (no sus diálogos) y solo si es
        una ventana de verdad (en las pruebas las ventanas son simuladas)."""
        w = self.main_window()
        is_win, zoomed = getattr(ws.user32, "IsWindow", None), getattr(ws.user32, "IsZoomed", None)
        if not w or w["min"] or not is_win or not zoomed or not is_win(w["hwnd"]) or zoomed(w["hwnd"]):
            return
        top = self.window()
        if top and top["hwnd"] != w["hwnd"]:              # un diálogo suyo delante: no se toca la principal
            return
        self.log(f"   ({self.exe[:-4]} no estaba maximizada: la maximizo para ver todos sus botones)")
        ws.activate(w["hwnd"], maximize=True, primary=True)
        time.sleep(0.6)

    def _not_front(self) -> None:
        """No queda delante: una captura (SIN volver a leer la pantalla: diag→ocr→front se llamaba a sí mismo en
        bucle durante minutos, revisión 26-nov-2026) y UIError. La próxima vez se espera 1,5 s antes de reintentar."""
        self._blind = True
        self._fcheck = time.time()
        gfw = getattr(ws.user32, "GetForegroundWindow", None)      # (pruebas: Windows simulado sin ella)
        if gfw and os.environ.get("RAWFLOW_SIN_APPS") != "1" and not gfw():
            # 30-nov-2026: se bloqueó/apagó la pantalla justo ahora: no es «otra ventana», es esperar a que vuelvas.
            self._wait_unlocked()
            raise UIError(f"La pantalla se bloqueó mientras {self.exe[:-4]} trabajaba: ya volvió, sigo.")
        if time.time() - getattr(self, "_diag_front_t", 0.0) > 60:      # una captura por minuto, no una por intento
            self._diag_front_t = time.time()
            diag(self, "no-queda-delante", boxes=[])
        raise UIError(f"No consigo poner {self.exe[:-4]} delante (otra ventana no la deja): no pulso a ciegas.")

    def activate(self) -> None:
        self._wait_unlocked()                             # 30-nov-2026: pantalla bloqueada → esperar, no fallar
        self._wait_prompt()                               # 4-dic-2026: aviso de Windows encima → esperar
        w = self.main_window()
        if not w:
            raise UIError(f"No encuentro la ventana de {self.exe[:-4]}.")
        for k in range(2):                                # 26-nov-2026: antes no se miraba si quedó delante
            if ws.activate(w["hwnd"], maximize=True, primary=True) or self._is_front():
                time.sleep(0.8)
                return
            self._uncover()
            time.sleep(0.8)
        self._not_front()

    def _sure_front(self) -> None:
        """Antes de pulsar o escribir: si la última vez la ventana no quedó delante (el fallo se tragó en una lectura),
        se intenta otra vez y, si no, UIError (26-nov-2026: nada de clics a ciegas en otra ventana)."""
        if getattr(self, "_blind", False):
            self.front(force=True)

    def _wait_prompt(self) -> None:
        """4-dic-2026 (prueba real de 10 fotos): un aviso «Seguridad de Windows» (el firewall preguntando por otro
        programa) se queda encima de todo y cierra al instante el menú de Luminar: 3 intentos, «No encuentro
        "Archivo"» y el evento parado, dos veces. Es de seguridad (RawFlow no lo contesta): lo dice y ESPERA."""
        if os.environ.get("RAWFLOW_SIN_APPS") == "1":
            return
        prompt = ws.system_prompt()
        if not prompt:
            return
        self.log(f"   ⚠ Hay un aviso de Windows encima de todo («{prompt}», p. ej. el firewall preguntando por un "
                 f"programa): respóndelo y RawFlow sigue solo con {self.exe[:-4]}")
        t0 = told = time.time()
        while ws.system_prompt():
            if self.should_stop():
                raise UIError("Cancelado.")
            if time.time() - told > 300:
                told = time.time()
                self.log(f"   (sigo esperando a que respondas el aviso de Windows · {int((told - t0) // 60)} min)")
            time.sleep(2)
        self.log(f"   ✓ aviso de Windows respondido: sigo con {self.exe[:-4]}")
        time.sleep(1.5)                             # (que se redibujen las ventanas)

    # ---- leer
    def _wait_unlocked(self) -> None:
        """PC bloqueado (Win+L, o la pantalla de inicio de sesión): Windows no deja ver ni tocar las ventanas; no hay
        ventana delante. Se ESPERA a que se desbloquee (antes las lecturas salían en blanco y el paso se perdía tras
        sus reintentos: evento «26 nov 2026», Luminar)."""
        if (os.environ.get("RAWFLOW_SIN_APPS") == "1" or not hasattr(ws.user32, "GetForegroundWindow")
                or ws.user32.GetForegroundWindow()):
            return                                  # (pruebas: en un servidor sin escritorio nunca hay ventana delante)
        # 27-nov-2026: al cambiar de ventana Windows dice un instante «ninguna delante» y se tomaba por pantalla
        # bloqueada (evento «26 nov 2026», Luminar). Solo cuenta si sigue así 3 s seguidos.
        t0 = time.time()
        while time.time() - t0 < 3:
            time.sleep(0.25)
            if ws.user32.GetForegroundWindow():
                return
        t0 = told = time.time()
        prompt = ws.system_prompt()
        if prompt:                                  # 4-dic-2026: no es la pantalla bloqueada; es un aviso de Windows
            self.log(f"   ⚠ Hay un aviso de Windows delante («{prompt}», p. ej. el firewall preguntando por un "
                     f"programa): respóndelo y RawFlow sigue solo con {self.exe[:-4]}")
        else:
            self.log("   ⚠ Windows está bloqueado (¿Win+L?): espero a que vuelvas para seguir con "
                     f"{self.exe[:-4]}. Para dejarlo trabajando sin que se vea, usa «Apagar monitores» (abajo a la "
                     "derecha de la pantalla de RawFlow) en vez de bloquear")
        while not ws.user32.GetForegroundWindow() or (prompt and ws.system_prompt()):
            if self.should_stop():
                raise UIError("Cancelado.")
            if time.time() - told > 300:
                told = time.time()
                self.log(f"   (sigo esperando a que se desbloquee la pantalla · {int((told - t0) // 60)} min)")
            time.sleep(2)
        time.sleep(2)                               # (que se redibujen las ventanas)

    def ocr(self, scale: int = 1, region=None) -> list[dict]:
        """Texto de la ventana del programa. `region` (fracciones, como en find): (4.65) se lee SOLO ese trozo (con
        un margen), no la ventana entera: el OCR tarda según lo que lee."""
        self._wait_unlocked()
        try:
            if ws.QUIET[0]:
                # modo tranquilo: para LEER no hace falta tenerla delante (está debajo de la pantalla de proceso, que
                # no sale en la captura); no se le quita el teclado a la persona. Solo en su monitor y destapada.
                if time.time() - self._fcheck >= 1.5:
                    self._fcheck = time.time()
                    ws.keep_on_work(self.exe)
                    self._uncover()
                    w0 = self.window()
                    if w0 is None and (self.main_window() or {}).get("min"):
                        self.front(force=True)     # minimizada: hay que devolverla a su sitio
            else:
                self.front()
        except Exception:  # noqa: BLE001
            pass
        w = self.window()
        if not w:
            return []
        self.rect = w["rect"]
        rect = self.sub_rect(region) if region else w["rect"]
        if scale > 1 and max(rect[2], rect[3]) * scale > 9000:   # límite del OCR de Windows (~10.000 px)
            scale = 1
        return ws.ocr(rect, scale=scale)

    REGION_MARGIN = 0.04                            # (de la ventana) que un rótulo en el borde del trozo salga entero

    def sub_rect(self, region) -> tuple[int, int, int, int]:
        """El trozo `region` (fracciones 0..1) de la ventana, en píxeles del escritorio, con un margen."""
        x, y, ww, hh = self.rect
        m = self.REGION_MARGIN
        x0, y0 = max(0.0, region[0] - m), max(0.0, region[1] - m)
        x1, y1 = min(1.0, region[2] + m), min(1.0, region[3] + m)
        return (int(x + x0 * ww), int(y + y0 * hh), max(1, int((x1 - x0) * ww)), max(1, int((y1 - y0) * hh)))

    def ocr_tiles(self, scale: int = 3, cols: int = 3, rows: int = 2) -> list[dict]:
        """La ventana leída en trozos (con algo de solape) ampliados `scale` veces: para la letra muy pequeña (en un
        monitor de 1080p al 100 % los rótulos de Imagen miden ~9 px). Mismo formato que ocr()."""
        self.ocr(scale=1)                           # (pone self.rect y, en modo normal, la ventana delante)
        w = self.window()
        if not w:
            return []
        x, y, ww, hh = w["rect"]
        out, seen = [], set()
        tw, th = ww / cols, hh / rows
        for r in range(rows):
            for c in range(cols):
                rx, ry = int(x + max(0, c * tw - 0.06 * tw)), int(y + max(0, r * th - 0.06 * th))
                rect = (rx, ry, int(min(x + ww, x + (c + 1) * tw + 0.06 * tw) - rx),
                        int(min(y + hh, y + (r + 1) * th + 0.06 * th) - ry))
                try:
                    for b in ws.ocr(rect, scale=scale):
                        key = (norm(b["t"]).strip(), round(b["x"] / 8), round(b["y"] / 8))
                        if key not in seen:
                            seen.add(key)
                            out.append(b)
                except Exception:  # noqa: BLE001
                    continue
        return out

    def find(self, text: str, exact: bool = False, boxes=None, region=None) -> list[dict]:
        """`region` = (x0, y0, x1, y1) en fracciones de la ventana (0..1): vale para cualquier tamaño de pantalla."""
        t = norm(text)
        res = []
        for b in boxes if boxes is not None else self.ocr():
            n = norm(b["t"]).strip()
            if (n == t or n.strip("•·◉○●◦▪▫◆◇-–—>» ").strip() == t) if exact else (t in n):
                if region and not self.inside(b, region):
                    continue
                res.append(b)
        return res

    def inside(self, b: dict, region) -> bool:
        x, y, w, h = self.rect
        cx, cy = (b["x"] + b["w"] / 2 - x) / max(1, w), (b["y"] + b["h"] / 2 - y) / max(1, h)
        return region[0] <= cx <= region[2] and region[1] <= cy <= region[3]

    de_paso = None             # (31-dic-2026) mientras se espera, se le enseña cada lectura; si resuelve algo (True), se empieza a contar otra vez

    def wait(self, *texts: str, timeout: float = 30, exact: bool = False, region=None) -> dict:
        t0, k = time.time(), 0
        while time.time() - t0 < timeout:
            if self.should_stop():
                raise UIError("Cancelado.")
            # una vuelta sí y otra no, leída AMPLIADA ×2: la letra pequeña («Bodas», 12 px) y la blanca sobre rojo
            # («Explorar», «Siguiente») a veces no se leían a tamaño real y el paso 4 se paraba (24-nov-2026).
            # 26-nov-2026 (prueba de 5 fotos en el monitor de 1080p): ahí «Bodas» mide ~9 px y ni ×2 la leía; cada
            # tercera vuelta se lee POR TROZOS a ×3 (la ventana entera ampliada pierde la letra pequeña; un trozo, no).
            # (4.65) con `region`, solo ese trozo de la ventana (menos que leer = vuelta más rápida); cada cuarta
            # vuelta, la ventana entera, que es donde se busca un anuncio de Imagen que lo tape todo
            part = region if region and k % 3 != 2 and not (self.exe == EXE and k % 4 == 3) else None
            if part:                                   # (la vuelta por trozos ×3, como siempre: la letra más pequeña)
                sc = 2 if k % 3 == 1 else 1
                try:
                    boxes = self.ocr(scale=sc, region=part)
                except TypeError:                      # (un ocr sin trozos, el de las pruebas: la ventana entera)
                    boxes = self.ocr(scale=sc)
            else:
                boxes = self.ocr_tiles(3) if k % 3 == 2 else self.ocr(scale=2 if k % 3 == 1 else 1)
            k += 1
            for txt in texts:
                f = self.find(txt, exact, boxes, region)
                if f:
                    self._last = (txt, f)
                    return f[0]
            if self.de_paso is not None and self.de_paso(boxes):
                t0, k = time.time(), 0
                continue
            if k % 4 == 3:          # un anuncio de Imagen encima lo tapa todo (26-nov-2026); en Bridge, sus avisos
                try:
                    # (21-dic-2026, revisión) el nombre del programa de verdad: luminar_win también usa esta Screen
                    # (antes el registro decía «Bridge: cierro un aviso…» con los avisos de Luminar)
                    who = "Bridge" if "bridge" in self.exe.lower() else Path(self.exe).stem
                    _close_promo(self, boxes) if self.exe == EXE else _close_popup(self, boxes, who)
                except UIError:
                    raise
                except Exception:  # noqa: BLE001
                    pass
            time.sleep(0.2)
        diag(self, "no-aparece-" + texts[0], boxes if "boxes" in locals() else None)
        raise UIError(f"No apareció «{' / '.join(texts)}» en pantalla.")

    # ---- tocar
    def _ready(self) -> None:
        """Antes de pulsar o escribir. Modo tranquilo: recuerda la ventana de la persona, espera a que esté quieta,
        trae la app delante solo si no lo está y vuelve a mirar que la persona siga quieta JUSTO antes de actuar (el
        teclado se le devuelve después: ws.end_action)."""
        ws.begin_action(self.should_stop)
        if ws.QUIET[0]:
            if not self._is_front():
                self.front(force=True)
            self._unblock()
            ws.wait_user_idle(1.0, self.should_stop)
        else:
            self._sure_front()
            self._unblock()

    def _unblock(self) -> None:
        """(22-dic-2026, prueba real de 5 fotos con Luminar) ¿La ventana a la que se va a pulsar está DESHABILITADA porque
        una ventana suya sin título la bloquea? RawFlow no ve las ventanas sin título: la app parecía normal, los clics no
        hacían nada y salía «No encuentro…». Se mira antes de cada clic o tecla (microsegundos). Si es un aviso de versión
        nueva, novedades o encuesta, se cierra (ver close_modal); si es otra cosa, el registro dice cuál, con su texto.
        Con un diálogo suyo a la vista (guardar, exportar) no entra aquí: window() es ese diálogo, y está habilitado."""
        if os.environ.get("RAWFLOW_SIN_APPS") == "1" or time.time() - self._block_t < 1.0:
            return
        try:
            w = self.window()
            if not w or ws.user32.IsWindowEnabled(w["hwnd"]):
                return
            self._block_t = time.time()
            if close_modal(self) or time.time() - self._block_told < 60:
                return
            for m in ws.modal_over(w["hwnd"])[:1]:
                self._block_told = time.time()
                txt = " · ".join(b["t"].strip() for b in ws.ocr(m["rect"], scale=2) if len(b["t"].strip()) > 3)
                self.log(f"   ⚠ {self.exe[:-4]} está bloqueado por una ventana suya"
                         + (f" («{_redact(txt)[:140]}»)" if txt else "") + ": no hará caso hasta que se cierre")
        except Exception:  # noqa: BLE001  (nunca impide el clic)
            pass

    def _guard(self):
        """Modo tranquilo: mientras se escribe, la app sigue delante (si la persona pulsa en su ventana, se para)."""
        return self._is_front if ws.QUIET[0] else None

    def _act(self, fn) -> None:
        """Una acción de ratón o teclado con su antes y su después; si la persona se llevó el foco a mitad, UIError
        (se repite el intento) en vez de seguir escribiendo en su ventana. (Revisión 26-nov-2026: si front() fallaba,
        end_action no se llamaba y el teclado ya no se le devolvía nunca.)"""
        try:
            self._ready()
            fn()
        except ws.FocusLost as e:
            raise UIError(f"Se interrumpió: {e}.")
        finally:
            ws.end_action()

    def holding(self):
        """`with s.holding():` varias acciones seguidas (un menú) cuentan como UNA: el teclado no se le devuelve a la
        persona a mitad (cerraría el menú) y el cursor no vuelve a su sitio hasta el final."""
        import contextlib
        scr = self

        @contextlib.contextmanager
        def _cm():
            ws.begin_action(scr.should_stop)
            scr._hold = getattr(scr, "_hold", 0) + 1
            try:
                yield
            finally:
                scr._hold -= 1
                ws.end_action()
                if not scr._hold:
                    ws.restore_cursor()
        return _cm()

    def in_menu(self, seen: str, exact: bool = False):
        """`with s.in_menu("Exportar a"):` con un menú abierto (ya se leyó `seen` en él): cada clic mira JUSTO antes de
        pulsar que el menú sigue abierto. (24-dic-2026) Si la persona hace clic en su ventana, Windows cierra el menú, y
        el clic de RawFlow caía en lo que hubiera debajo: en Bridge, una miniatura (de 150 fotos elegidas quedaba 1)."""
        import contextlib
        scr = self

        @contextlib.contextmanager
        def _cm():
            w = scr.main_window()
            if w and ws._in_menu(w["hwnd"]):
                scr._menu = w["hwnd"]
            elif not scr.find(seen, exact):       # (se ve pero Windows no lo cuenta como menú: sin vigilar, como antes)
                raise UIError(f"El menú de {scr.exe[:-4]} se cerró antes de elegir «{seen}».")
            try:
                yield
            finally:
                scr._menu = 0
        return _cm()

    def _menu_check(self) -> dict:
        hwnd = getattr(self, "_menu", 0)
        return {"check": lambda: ws._in_menu(hwnd)} if hwnd else {}

    DIRECTAS = ("imagenai.exe", "luminar neo.exe")      # las apps que obedecen por su accesibilidad (probado con ellas en un escritorio oculto)
    OTRA_VEZ_S = 25.0
    _campo = None
    _pulsado: tuple = (-9e9, 0.0, 0.0, 0)

    def _firma(self) -> int:
        """Lo que dice ahora la app, en un número: para saber si un clic cambió algo («Siguiente» está siempre en el mismo sitio)."""
        from rawflow.sistema import uia
        out = []
        for h in uia.ventanas_de(self.exe):
            r = uia.de_ventana(h)
            out += [c.nombre for c in (r.todos() if r is not None else [])[-160:]]
        return hash(tuple(out))

    def _directo(self, x: float, y: float) -> bool:
        """(26-dic-2026, el usuario: «ya no quiero que use mi mouse y teclado») Pulsa lo que hay en ese punto pidiéndoselo a la app por su nombre: ni se
        mueve el puntero ni la app se pone delante. Qué pulsar lo sigue decidiendo lo de siempre. Si hay que repetir en el mismo sitio y nada ha
        cambiado es que no hizo caso (algunos desplegables esperan un ratón de verdad): esa vez, False y con el ratón."""
        if self.exe.lower() not in self.DIRECTAS or os.environ.get("RAWFLOW_SIN_MANOS") == "0" or not ws.QUIET[0]:
            return False
        t, x0, y0, firma0 = self._pulsado
        try:
            from rawflow.sistema import uia
            firma = self._firma()
            if time.monotonic() - t < self.OTRA_VEZ_S and abs(x - x0) < 9 and abs(y - y0) < 9 and firma == firma0:
                self._pulsado, self._campo = (-9e9, 0.0, 0.0, 0), None
                return False
            c = uia.en_punto(self.exe, x, y)
            if c is None or not c.vivo:
                return False
            if self.exe.lower() != "imagenai.exe" and not c.puede()[:1] == ["pulsar"]:      # (los de «marcar» de Luminar cambian, pero no hacen nada)
                return False
            escribir = c.tipo == "texto-editable"
            ok = c.enfoca() if escribir else c.pulsa()
            self._campo = c if ok and escribir else None
            if ok:
                self._pulsado = (time.monotonic(), x, y, firma)
                DIRECTOS[0] += 1
            return ok
        except Exception:  # noqa: BLE001  (lo que sea: con el ratón, como siempre)
            self._campo = None
            return False

    def click(self, x: float, y: float, n: int = 1, restore: bool = True) -> None:
        if n == 1 and self._directo(x, y):
            return
        restore = restore and not getattr(self, "_hold", 0)
        self._act(lambda: ws.click(x, y, n, restore=restore, **self._menu_check()))

    def click_box(self, b: dict, after: float = 0.8, restore: bool = True) -> None:
        if self._directo(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2):
            time.sleep(after)
            return
        restore = restore and not getattr(self, "_hold", 0)
        self._act(lambda: ws.click(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2, restore=restore, **self._menu_check()))
        time.sleep(after)

    def tap(self, *texts: str, timeout: float = 30, exact: bool = False, region=None, pick: int = 0,
            after: float = 0.8) -> dict:
        b = self.wait(*texts, timeout=timeout, exact=exact, region=region)
        boxes = sorted(self._last[1] or [b], key=lambda x: (x["y"], x["x"]))    # pick=-1 → el de más abajo
        b = boxes[pick]
        self.click_box(b, after)
        return b

    def keys(self, combo: str) -> None:
        if self._campo is not None and combo == "ctrl+a":         # (al escribir directo se cambia todo lo que haya)
            return
        self._campo = None
        self._act(lambda: ws.keys(combo, guard=self._guard()))

    def type(self, text: str, delay: float = 0.004) -> None:
        campo, self._campo = self._campo, None
        if campo is not None:
            try:
                from rawflow.sistema import uia
                if campo.escribe(text) and uia.espera(lambda: campo.valor() == text, 2.0, .05):      # (tarda un instante en decirlo)
                    DIRECTOS[0] += 1
                    return
            except Exception:  # noqa: BLE001
                pass
        self._act(lambda: ws.type_text(text, delay=delay, guard=self._guard()))

    def esc(self) -> None:
        if ws.QUIET[0]:                             # (un Esc con la ventana de la persona delante le cerraría algo)
            self._act(lambda: ws.keys("esc", guard=self._guard()))
        else:
            ws.keys("esc")


def _blocked_line(w) -> str:
    """(22-dic-2026) Para el diagnóstico: si la ventana está deshabilitada, quién la bloquea (también sin título)."""
    try:
        if not w or ws.user32.IsWindowEnabled(w["hwnd"]):
            return ""
        return f"BLOQUEADA (deshabilitada) por: {[(m['title'], m['rect']) for m in ws.modal_over(w['hwnd'])]}\n"
    except Exception:  # noqa: BLE001
        return ""


def diag(s: Screen, label: str, boxes=None) -> None:
    """Guarda lo que ve RawFlow cuando algo no aparece (captura + ventana de delante + textos leídos) en
    «diagnostico», en la carpeta de datos (los 40 últimos), para entender el fallo sin tener que repetirlo. El registro dice
    qué captura es (4.25: antes no lo decía y había que adivinarla por la hora)."""
    if getattr(s, "MAC", False):
        return s.diagnostico(label, boxes)
    try:
        import re as _re
        d = WORK / "diagnostico"
        d.mkdir(parents=True, exist_ok=True)
        for old in sorted(d.glob("*"))[:-78]:
            old.unlink()
        label = _re.sub(r"[^\w-]+", "-", norm(label)).strip("-")[:50] or "fallo"
        stem = d / f"{time.strftime('%Y%m%d-%H%M%S')}-{label}"
        try:
            s.log(f"   (captura del fallo: {stem.name}.png en «diagnostico»)")
        except Exception:  # noqa: BLE001
            pass
        fg = ws.foreground()
        w = s.window() or s.main_window()
        if w:
            ws.save_png(str(stem) + ".png", ws.capture(w["rect"]))
        try:                                         # (16-dic-2026) y un video de los últimos 5 min (envivo.py)
            from rawflow import envivo
            # (21-dic-2026, revisión) nunca el video de los minutos en que RawFlow escribió la cuenta guardada
            if time.time() - _LOGIN_AT[0] > 330 and envivo.save_clip(stem):
                s.log(f"   (y el video de los minutos de antes: {stem.name}.mp4)")
        except Exception:  # noqa: BLE001
            pass
        txt = [f"{round(b['x'])},{round(b['y'])} {b['t']}" for b in (boxes if boxes is not None else s.ocr())][:120]
        txt = [_redact(t) for t in txt]              # (y el correo guardado, tapado en lo leído)
        Path(str(stem) + ".txt").write_text(
            f"delante: {fg.get('title')} ({fg.get('exe')}) {fg.get('rect')}"
            f" · hwnd {fg.get('hwnd') or 0} · clase {fg.get('class') or '-'} · pid {fg.get('pid') or 0}\nventana leída: {w and w['title']} "
            f"{w and w['rect']}\nventanas del programa: {[(q['title'], q['rect'], q['min']) for q in ws.windows(exe=s.exe)]}\n"
            + _blocked_line(w) + "\n".join(txt), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ la app
def _launch(s: Screen, wait: float = 90) -> None:
    """ImagenAI abierta y delante, a pantalla completa."""
    if getattr(s, "MAC", False):
        return s.lanza(wait)
    if not s.main_window():
        p = app_path()
        if not p:
            raise UIError("No encuentro la app ImagenAI en esta PC.")
        s.log("Imagen: abriendo la app…")
        subprocess.Popen([str(p)], creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                         | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0), close_fds=True)
        t0 = time.time()
        while not s.main_window():
            if s.should_stop():
                raise UIError("Cancelado.")
            if time.time() - t0 > wait:
                raise UIError("La app ImagenAI no llegó a abrirse.")
            time.sleep(1)
        # 4.65: hasta que su ventana deja de cambiar (1,5-4 s; antes 4 fijos)
        try:
            ws.wait_stable((s.main_window() or {}).get("rect"), min_s=1.5, max_s=4.0, settle=1.0,
                           should_stop=s.should_stop)
        except Exception:  # noqa: BLE001
            time.sleep(4)
    s.activate()


def _sidebar(s: Screen, boxes) -> dict | None:
    side = [b for b in boxes if norm(b["t"]).replace(" ", "") == "proyectos" and s.inside(b, (0, 0.12, 0.06, 0.6))]
    if side:
        return side[0]
    # Imagen abre ahora en «Inicio» y el OCR de Windows a veces NO lee «Proyectos» en la barra lateral (24-nov-2026: 4
    # intentos seguidos sin leerlo; sí leía «Inicio», «Perfiles de IA», «Social Spotlight»). Su botón está siempre entre
    # «Perfiles de IA» y «Social Spotlight»: se toma ese hueco.
    reg = (0, 0.1, 0.08, 0.75)
    perf = [b for b in boxes if norm(b["t"]).strip().startswith("perfiles de") and s.inside(b, reg)]
    # 15-dic-2026 (boda de 282 fotos parada en el paso 4, 4 intentos): Imagen quitó «Social Spotlight»; la barra es
    # ahora Inicio · Perfiles de IA · Proyectos · Tienda de perfiles, y el OCR (ni ×3) no lee «Proyectos». Los botones
    # van a distancias iguales: «Proyectos» queda tan por debajo de «Perfiles» como «Perfiles» de «Inicio» (las dos
    # cosas que sí se leen). Vale también para la barra de antes (Proyectos iba igual tras Perfiles).
    ini = [b for b in boxes if norm(b["t"]).strip() == "inicio" and s.inside(b, (0, 0.04, 0.08, 0.75))]  # (va alto:
    # a ~110 px del borde, el 10 % de la ventana de 1102 px de alto)
    if perf and ini and perf[0]["y"] - ini[0]["y"] > 3 * perf[0]["h"]:
        a = perf[0]
        y = a["y"] + (a["y"] - ini[0]["y"]) + 0.4 * a["h"]
        return {"t": "Proyectos", "x": min(a["x"], ini[0]["x"]), "y": y, "w": a["w"], "h": a["h"]}
    soc = [b for b in boxes if norm(b["t"]).strip().startswith("social") and s.inside(b, reg)]
    if not soc:
        # 25-nov-2026 (evento de 585 fotos parado en el paso 4, 4 intentos): el OCR tampoco leyó «Social», solo su
        # segunda línea, «Spotlight». Vale igual: está una línea más abajo.
        soc = [dict(b, y=b["y"] - b["h"]) for b in boxes
               if norm(b["t"]).strip().startswith("spotlight") and s.inside(b, reg)]
    if not soc:                                  # la barra de dic-2026: «Tienda de perfiles» va justo bajo «Proyectos»
        soc = [b for b in boxes if norm(b["t"]).strip().startswith("tienda de") and s.inside(b, reg)]
    if perf and soc and soc[0]["y"] - perf[0]["y"] > 3 * perf[0]["h"]:
        a, c = perf[0], soc[0]
        y = (a["y"] + c["y"]) / 2 + 0.4 * a["h"]
        return {"t": "Proyectos", "x": min(a["x"], c["x"]), "y": y, "w": max(a["w"], c["w"]), "h": a["h"]}
    return None


def _tap_next(s: Screen, timeout: float = 12) -> None:
    """«Siguiente» del asistente de Nuevo proyecto. 26-nov-2026 (prueba de 5 fotos, monitor de 1080p): el botón,
    blanco sobre rojo, no se leía y «guiente» pescaba el encabezado «Seguiente paso» de la lista de detrás: el clic
    caía ahí y el asistente no avanzaba. Ahora: el botón por su texto (nunca «… paso») y, si no se lee, por su sitio,
    justo a la derecha de «Atrás» (que sí se lee), en la misma fila."""
    t0, k, grown = time.time(), 0, False
    while time.time() - t0 < timeout:
        if s.should_stop():
            raise UIError("Cancelado.")
        boxes = s.ocr_tiles(3) if k % 3 == 2 else s.ocr(scale=2 if k % 3 == 1 else 1)
        k += 1
        btn = [b for b in boxes if "guiente" in norm(b["t"]) and "paso" not in norm(b["t"])
               and s.inside(b, (0.4, 0.5, 1.0, 1.0))]
        if btn:
            b = max(btn, key=lambda b: (b["y"], b["x"]))
            if _click_red(s, b["x"] + b["w"] / 2, b["y"] + b["h"] / 2, fresh=True):   # el sitio exacto, por el color
                time.sleep(1.2)
            else:
                s.click_box(b, after=1.2)
            return
        back = [b for b in boxes if norm(b["t"]).strip() in ("atras", "back") and s.inside(b, (0.4, 0.5, 1.0, 1.0))]
        if back and k >= 2:
            a = max(back, key=lambda b: b["y"])
            if _click_red(s, a["x"] + a["w"] + 5.0 * a["h"], a["y"] + a["h"] / 2, fresh=True):
                time.sleep(1.2)
                return
            s.log("   («Siguiente» no se lee: lo pulso por su sitio, a la derecha de «Atrás»)")
            s.click(a["x"] + a["w"] + 5.0 * a["h"], a["y"] + a["h"] / 2)
            time.sleep(1.2)
            return
        if not back and k >= 2 and not grown:
            grown = True
            if _grow_window(s):
                t0 = time.time()                          # con la ventana grande, el tiempo entero otra vez
                continue
        time.sleep(0.3)
    diag(s, "sin-siguiente")
    raise UIError("No encuentro «Siguiente» en el asistente de Imagen.")


def red_button(shot, gx: float, gy: float) -> tuple[float, float] | None:
    """Centro del botón ROJO de Imagen («Siguiente», «crear proyecto»…) más cercano a (gx, gy), mirando los píxeles de
    la captura `shot` (x, y, ancho, alto, BGRA). None si no hay ninguno. (20-dic-2026, evento de prueba de 2 fotos:
    paso 4 parado 4 intentos, dos veces) Con el asistente más alto (su título en dos líneas) el OCR de Windows daba la
    fila de abajo torcida: «Siguiente» 16 px más abajo de donde está (y, releyendo solo esa franja, 15 px más arriba):
    el clic caía fuera del botón, que mide 24 px, y el asistente no avanzaba nunca. El texto dice POR DÓNDE está; el
    sitio exacto lo da el color del botón."""
    x0, y0, w, h, bgra = shot
    mv = memoryview(bgra)
    rows = []                                             # (fila, primera columna roja, última, cuántas)
    for r in range(h):
        row = mv[r * w * 4:(r + 1) * w * 4]
        cols = [c for c in range(w) if row[c * 4 + 2] > 170 and row[c * 4 + 1] < 95 and row[c * 4] < 125
                and row[c * 4 + 2] - row[c * 4 + 1] > 100]
        if len(cols) >= 30:
            rows.append((r, cols[0], cols[-1], len(cols)))
    bands, cur = [], []
    for it in rows:
        if cur and it[0] != cur[-1][0] + 1:
            bands.append(cur)
            cur = []
        cur.append(it)
    if cur:
        bands.append(cur)
    best = None
    for b in bands:
        if len(b) < 10:                                   # un botón mide ~24 px de alto: menos no lo es
            continue
        cy = y0 + (b[0][0] + b[-1][0]) / 2
        left = sorted(q[1] for q in b)[len(b) // 2]
        right = sorted(q[2] for q in b)[len(b) // 2]
        cx = x0 + (left + right) / 2
        d = abs(cx - gx) + abs(cy - gy)
        if best is None or d < best[0]:
            best = (d, cx, cy)
    return (best[1], best[2]) if best else None


def _click_red(s: Screen, gx: float, gy: float, fresh: bool = False) -> bool:
    """Pulsa el botón rojo que hay junto a (gx, gy), por su color. False si no se ve ninguno (no se pulsa nada).
    `fresh`: (20-dic-2026, MEJORAS-400 nº 201) quien llama ACABA de leer la ventana (s.rect al día): no se vuelve a
    leer entera solo para saber dónde está (una lectura de OCR menos por clic)."""
    if getattr(s, "MAC", False):                          # (el Mac sí lee el blanco sobre rojo: se pulsa el rótulo)
        return False
    try:
        if not (fresh and getattr(s, "rect", None)):
            s.ocr()                                       # (deja la ventana a la vista y s.rect al día)
        x0, y0, w, h = s.rect
        rect = (int(max(x0, gx - 0.09 * w)), int(max(y0, gy - 0.05 * h)), int(0.18 * w), int(0.10 * h))
        hit = red_button(ws.capture(rect), gx, gy)
    except UIError:
        raise
    except Exception:  # noqa: BLE001
        hit = None
    if not hit:
        return False
    s.click(hit[0], hit[1])
    return True


def _next_to(s: Screen, arrive, still, tries: int = 4, repite=None) -> dict:
    """«Siguiente» y esperar la página que viene (`arrive`). (20-dic-2026, evento de prueba de 2 fotos: «No apareció
    «Perfil IA / Selección con IA»» 4 intentos seguidos) El clic en «Siguiente» se dio y el asistente se quedó en
    «Configuración del proyecto» (Imagen aún comprobaba el nombre recién escrito y el botón no respondía); se esperaban
    30 s a una página que no iba a salir. Ahora, si a los 6 s sigue en la misma página (`still` a la vista), se pulsa
    otra vez; nunca si la página ya cambió (no se salta ningún paso)."""
    for k in range(tries):
        _tap_next(s)
        try:
            return s.wait(*arrive, timeout=6 if k < tries - 1 else 30)
        except UIError as e:
            if "Cancelado" in str(e) or k == tries - 1:
                raise
            boxes = s.ocr(scale=2)
            if not any(s.find(x, boxes=boxes) for x in still):
                return s.wait(*arrive, timeout=30)        # ya no es la página de antes: solo falta que cargue
            s.log(f"   («Siguiente» no avanzó: lo pulso otra vez, {k + 2} de {tries})")
            if repite is not None and k:                  # (1-ene-2027) ¿se perdió el clic en el tipo de foto? Sin él, Imagen no deja seguir
                repite()
    raise UIError("El asistente de Imagen no avanza con «Siguiente».")


def _grow_window(s: Screen) -> bool:
    """(16-dic-2026, «XV años - 13 dic 2026» con la 5.27, «No encuentro «Siguiente»») Imagen se abrió SIN maximizar
    (1280 × 750) y su asistente no cabía: la fila de «Atrás» y «Siguiente» quedaba cortada por debajo de la ventana.
    Si no está maximizada, se maximiza (en el monitor de trabajo) para que se vean. True si la agrandó."""
    if getattr(s, "MAC", False):
        return s.agranda()
    w = s.main_window()
    zoomed = getattr(ws.user32, "IsZoomed", None)
    if not w or w["min"] or zoomed is None or zoomed(w["hwnd"]):
        return False
    s.log("   (la ventana de Imagen no está maximizada y su «Siguiente» no cabe: la maximizo)")
    ws.activate(w["hwnd"], maximize=True, primary=True)
    time.sleep(1.0)
    return True


def _find_sidebar(s: Screen, boxes=None) -> dict | None:
    """«Proyectos» en la barra lateral; si a tamaño real no se lee, otra lectura ×2. (26-nov-2026, prueba de 5 fotos en
    el monitor izquierdo, 1920×1080 al 100 %: la letra pequeña de la barra no salía a tamaño real y el paso 4 se
    paraba con «Imagen no muestra su pantalla principal».)"""
    side = _sidebar(s, boxes if boxes is not None else s.ocr())
    if side:
        return side
    # Leer SOLO la franja de la barra, ampliada: medido en vivo (1938×1098 en el monitor de 1080p) la ventana entera
    # ×2 no leía nada de la barra; la franja ×2 lee «Perfiles de» y «Social», y ×3 ya lee «Proyectos».
    w = None if getattr(s, "MAC", False) else s.window()
    if w:
        s.rect = w["rect"]
        x, y, ww, hh = w["rect"]
        strip = (x, y + int(0.08 * hh), max(40, int(0.07 * ww)), int(0.6 * hh))
        for sc in (3, 2):
            try:
                side = _sidebar(s, ws.ocr(strip, scale=sc))
            except Exception:  # noqa: BLE001
                side = None
            if side:
                return side
    return _sidebar(s, s.ocr(scale=2))


PROMO = ("black friday", "por tiempo limitado", "oferta", "limitless", "% de descuento", "ahorra un", "suscribete",
         "mejora tu plan", "upgrade", "special offer", "limited time")
PROMO_NO = ("quiza el ano que viene", "quiza mas tarde", "ahora no", "mas tarde", "no, gracias", "no gracias",
            "maybe later", "not now", "no thanks")


# (20-dic-2026, el usuario: «soluciona errores de anuncios o pop ups que emergen o actualizaciones de programa… todos
# esos casos que impidan el paso a paso») Además de los anuncios: el aviso de «actualización disponible», las
# «novedades» tras actualizarse, un recorrido de bienvenida (cuenta nueva) o una encuesta. Se cierran SOLO con su botón
# de dejarlo para luego («Más tarde», «Omitir», «Recordármelo»…): nunca «Actualizar», «Instalar» ni «Reiniciar», que
# cerrarían el programa en mitad del evento. Vale para Imagen, Bridge, DxO y Luminar.
POPUP = ("actualizacion disponible", "nueva version", "version mas reciente", "update available", "update is available",
         "new version", "novedades de", "novedades en", "que hay de nuevo", "what's new", "whats new",
         "reiniciar para actualizar", "restart to update", "lista para instalar", "ready to install", "encuesta",
         "survey", "recomendarias", "would you recommend", "valora tu experiencia", "rate your experience",
         "haz un recorrido", "recorrido rapido", "take a tour", "quick tour")
POPUP_NO = ("recordarmelo", "recordar mas tarde", "remind me later", "en otro momento", "omitir esta version",
            "skip this version", "omitir recorrido", "saltar recorrido", "skip tour", "skip the tour")
POPUP_NO_EXACT = ("omitir", "saltar", "skip", "later", "luego", "despues", "entendido", "got it", "cerrar", "close")


def _popup_no(boxes) -> dict | None:
    """Si en lo leído hay un aviso emergente (actualización, novedades, recorrido, encuesta) Y su botón de dejarlo para
    luego: ese botón. Sin las dos cosas, None (no se toca nada)."""
    if not any(k in norm(" ".join(b["t"] for b in boxes)) for k in POPUP):
        return None
    for b in boxes:
        n = norm(b["t"]).strip(" .·•")
        if n in POPUP_NO_EXACT or any(k in n for k in PROMO_NO + POPUP_NO):
            return b
    return None


def _close_popup(s, boxes, who: str = "") -> bool:
    """Cierra un aviso emergente con su botón de dejarlo para luego (ver POPUP). True si había uno."""
    b = _popup_no(boxes)
    if b is None:
        return False
    s.log(f"{who or 'Imagen'}: cierro un aviso que tapaba la pantalla («" + b["t"].strip()[:40] + "»)")
    s.click_box(b, after=1.0)
    return True


def close_modal(s, who: str = "", es=lambda boxes: None) -> int:
    """(22-dic-2026) Cierra los avisos que tienen BLOQUEADA la ventana principal del programa desde otra ventana suya, sin
    título (winscreen.modal_over). Se pone encima sin activarla, se lee y, SOLO si es un aviso de los que se dejan para
    luego (_popup_no) o lo dice `es(boxes)`, se cierra con el mensaje de cerrar de Windows: sin ratón ni teclado, y sin
    pasar cerca de «Instalar». Otra cosa (guardar, licencia, un error) no se toca. Devuelve cuántas cerró."""
    n, who = 0, who or s.exe[:-4]
    for _ in range(3):
        try:
            w = s.main_window()
            mods = ws.modal_over(w["hwnd"]) if w else []
        except Exception:  # noqa: BLE001  (Windows simulado, o la ventana se acaba de cerrar)
            return n
        hecho = False
        for m in mods:
            if s.should_stop():
                return n
            try:
                ws.raise_quiet(m["hwnd"])
                time.sleep(0.4)
                boxes = ws.ocr(m["rect"], scale=2)
                if _popup_no(boxes) is None and es(boxes) is None:
                    continue
                s.log(f"   ({who}: cierro un aviso suyo que lo tenía bloqueado («"
                      + next((b["t"].strip() for b in boxes if len(b["t"].strip()) > 8), "aviso")[:46] + "»))")
                ws.close_window(m["hwnd"])
                n, hecho = n + 1, True
                t0 = time.time()
                while time.time() - t0 < 4 and any(x["hwnd"] == m["hwnd"] for x in ws.modal_over(w["hwnd"])):
                    time.sleep(0.2)
            except Exception as e:  # noqa: BLE001  (22-dic-2026, revisión: el aviso se cerró solo mientras se leía)
                s.log(f"   ({who}: no pude leer una ventana suya que lo bloquea: {str(e)[:80]})")
                continue
            break
        if not hecho:
            break
    return n


_FORCE_RE = re.compile(r'update-manager status change \{"0":\{"status":"(\w+)","version":"([\d.]+)",'
                       r'"is_force_update":(true|false),"is_dead_version":(true|false)')
FORCE_ERR = "Imagen pide actualizarse"


def forced_update() -> str | None:
    """Si lo último que dijo el actualizador de Imagen es que esta versión ya no vale (actualización obligatoria): el
    aviso para el evento; si no, None. Con eso Imagen no deja hacer nada y el paso gastaba sus reintentos a ciegas."""
    if no_apps():
        return None
    for text in _log_texts(2):
        ms = _FORCE_RE.findall(text)
        if not ms:
            continue
        st, v, force, dead = ms[-1]
        if st != "NO_UPDATE" and (force == "true" or dead == "true"):
            return (f"{FORCE_ERR} (versión {v}, obligatoria): ábrela, deja que se actualice y pulsa Reintentar")
        return None
    return None


def _close_promo(s: Screen, boxes) -> bool:
    """Imagen saca a veces un anuncio encima de todo («Un año de Limitless: −30 %… Black Friday», 26-nov-2026) que
    tapa la barra lateral y no se cierra con Esc. Se cierra con su botón de RECHAZAR («Quizá el año que viene», «Ahora
    no»…) o con su ✕; NUNCA se pulsa el de comprar. True si había uno. (20-dic-2026) También los avisos emergentes de
    actualización, novedades, recorrido o encuesta, con su botón de dejarlo para luego."""
    if _close_popup(s, boxes):
        return True
    text = norm(" ".join(b["t"] for b in boxes))
    if not any(k in text for k in PROMO):
        return False
    no = [b for b in boxes if any(k in norm(b["t"]) for k in PROMO_NO)]
    if no:
        s.log("Imagen: cierro un anuncio que tapaba la pantalla («" + no[0]["t"].strip()[:40] + "»)")
        s.click_box(no[0], after=1.0)
        return True
    xs = [b for b in boxes if b["t"].strip() in ("x", "X", "×", "✕") and s.inside(b, (0.3, 0.08, 1.0, 0.95))]
    if xs:
        s.log("Imagen: cierro un anuncio que tapaba la pantalla (✕)")
        s.click_box(min(xs, key=lambda b: b["y"]), after=1.0)
        return True
    return False


LOGIN_WORDS = ("iniciar sesion", "inicia sesion", "log in", "sign in")
_LOGIN_AT = [0.0]                                    # cuándo escribió RawFlow la cuenta guardada (diag no guarda video)
_NOT_FIELD = ("olvid", "forgot", "recuper", "google", "apple", "facebook", "microsoft", "registr", "crea", "sign up",
              "politica", "terminos", "?")


def _redact(text: str) -> str:
    """El correo de la cuenta guardada, tapado (para los textos que se guardan en «diagnostico»)."""
    try:
        from rawflow import cuentas
        mails = {m for m in (cuentas.email(k) for k in cuentas.NAMES) if m}   # (21-dic-2026) las de los 7
    except Exception:  # noqa: BLE001
        mails = set()
    import re as _re
    for mail in mails:
        if mail.lower() in text.lower():
            text = _re.sub(_re.escape(mail), cuentas.masked(mail), text, flags=_re.I)
    return text


def _login(s: Screen, boxes) -> bool:
    """(21-dic-2026, «con mi correo y contraseña inicias sesión para que arranque el programa») Imagen pide iniciar
    sesión y hay una cuenta guardada en ⚙ Ajustes › Programas (cifrada, rawflow/cuentas.py): se pulsa el
    campo del correo, se escribe, Tab, la contraseña y Enter. Una sola vez por pantalla; nunca se escribe en el
    registro ni sale en una captura (no se hace captura después de escribirla). → True si lo intentó."""
    from rawflow import cuentas
    got = cuentas.load("imagen")
    if not got:
        return False
    mail, pw = got
    field = None
    for name in ("correo electronico", "direccion de correo", "correo", "email", "e-mail"):
        # (21-dic-2026, revisión) el campo, no un enlace ni un botón que lo nombre («¿Olvidaste…?», «con Google»)
        hits = [b for b in boxes if name in norm(b["t"]) and len(b["t"].strip()) <= 40
                and not any(k in norm(b["t"]) for k in _NOT_FIELD)]
        if hits:
            field = min(hits, key=lambda b: b["y"])
            break
    if field is None:
        diag(s, "imagen-login-sin-correo", boxes)
        return False
    s.log(f"Imagen: pide iniciar sesión; entro con la cuenta guardada en RawFlow ({cuentas.masked(mail)}).")
    _LOGIN_AT[0] = time.time()
    s.click_box(field, after=0.4)
    s.keys("ctrl+a")
    s.type(mail)
    # (21-dic-2026, revisión) antes de la contraseña, se mira que el correo quedó escrito en un campo: si no se ve,
    # se borra lo escrito y se para (la contraseña nunca se escribe sin saber dónde va)
    time.sleep(0.6)
    seen = norm(" ".join(b["t"] for b in s.ocr()))
    if norm(mail) not in seen.replace(" ", "") and norm(mail) not in seen:
        s.keys("ctrl+a")
        s.keys("backspace")
        s.log("Imagen: no veo el correo en su campo; no escribo la contraseña (entra a mano esta vez).")
        return False
    s.keys("tab")
    s.keys("ctrl+a")
    s.type(pw)
    s.keys("enter")
    pw = ""                                         # (no guardarla más de lo necesario)
    time.sleep(5)
    return True


def _miga(s: Screen, boxes) -> dict | None:
    """(31-dic-2026, evento de prueba: 2 min perdidos y un reintento) Al crear un proyecto, Imagen a veces ENTRA en él (su página, con «Acciones»,
    «Editar proyecto» y «Exportar o descargar») en vez de quedarse en la lista. Esa página no tiene la barra lateral ni se cierra con Esc: se sale por
    su miga, «Proyectos / ‹nombre›», arriba a la izquierda. → la miga (solo el trozo que dice «Proyectos»), o None si no es esa página."""
    arriba = [b for b in boxes if s.inside(b, (0, 0, 1, 0.09))]
    if not any(norm(b["t"]).strip(" v>›").startswith(("editar proyecto", "exportar o descargar", "acciones")) for b in arriba):
        return None
    for b in arriba:
        n = norm(b["t"]).strip()
        if n.startswith("proyectos") and s.inside(b, (0.03, 0, 0.3, 0.09)):
            return dict(b, w=max(8, int(b["w"] * min(1.0, len("proyectos") / max(1, len(n))))))      # (si vino junta con el nombre, no se pulsa el nombre)
    return None


def _sal_del_proyecto(s: Screen, boxes) -> bool:
    b = _miga(s, boxes)
    if b is None:
        return False
    s.log("Imagen: abrió el proyecto por dentro; vuelvo a la lista de proyectos.")
    s.click_box(b, after=1.2)
    return True


def _clear(s: Screen, timeout: float = 90) -> list[dict]:
    """Deja Imagen en una pantalla normal (con su barra lateral): cierra con Esc / «Cancelar» lo que quedara abierto.
    Devuelve lo leído en esa pantalla (para saber si es la bienvenida de una cuenta nueva: _welcome)."""
    t0 = time.time()
    tried_login = False
    dentro = 0
    while True:
        if s.should_stop():
            raise UIError("Cancelado.")
        boxes = s.ocr()
        w = s.window()
        dialog = bool(w) and w["rect"][2] < 0.7 * (s.main_window() or w)["rect"][2]      # un selector de archivos
        modal = s.find("actualizar ajustes", boxes=boxes) or _in_wizard(boxes)
        if not modal and not dialog and _find_sidebar(s, boxes):
            # (un anuncio a la vista NO impide seguir: el de la columna derecha no tapa nada; si hay uno, se intenta
            # cerrar y se sigue. Prueba de 5 fotos, 26-nov-2026: exigir «sin anuncio» dejaba el paso esperando)
            _close_promo(s, boxes)
            return boxes
        if any(k in norm(" ".join(b["t"] for b in boxes)) for k in LOGIN_WORDS) and not _sidebar(s, boxes):
            if not tried_login and _login(s, boxes):
                tried_login = True
                t0 = time.time()
                continue
            raise UIError("ImagenAI pide iniciar sesión" + (": la cuenta guardada no entró (¿cambió la contraseña?). "
                          "Cámbiala en ⚙ Ajustes › Programas › Imagen AI, o entra a mano y vuelve a empezar."
                          if tried_login else ": ábrela y entra con tu cuenta (o guárdala en ⚙ Ajustes › Programas › "
                          "Imagen AI y RawFlow entra solo), y vuelve a empezar."))
        if time.time() - t0 > timeout:
            diag(s, "imagen-sin-proyectos", boxes)
            raise UIError(forced_update() or "Imagen no muestra su pantalla principal («Proyectos»).")
        s.front(force=True)
        # (antes que los anuncios; y por si uno tapa la miga, una de cada tres vueltas es para lo demás)
        dentro += 1
        if dentro % 3 and _sal_del_proyecto(s, boxes):
            continue
        if _close_promo(s, boxes) or _close_promo(s, s.ocr(scale=2)):
            continue
        # (20-dic-2026, prueba en vivo) La pantalla «Volver a editar» de un proyecto (abierta a mano) no tiene la
        # barra de siempre ni se cierra con Esc: se sale por su miga «Proyectos ›», arriba a la izquierda. (Lleva
        # «Herramientas seleccionadas», como el asistente: por eso va ANTES de _close_wizard, que la tomaba por él.)
        if any(norm(b["t"]).strip() == "volver a editar" and s.inside(b, (0, 0, 0.4, 0.15)) for b in boxes):
            back = [b for b in boxes if norm(b["t"]).strip(" )>›/").startswith("proyectos")
                    and s.inside(b, (0.03, 0, 0.3, 0.15))]
            if back:
                s.log("Imagen: salgo de «Volver a editar» para ir a la lista de proyectos…")
                s.click_box(back[0], after=1.2)
                _leave_wizard(s)                     # (si pregunta por los cambios sin enviar)
                continue
        if _close_wizard(s, boxes):
            continue
        s.esc()
        time.sleep(0.8)
        now = s.ocr()
        leave = [b for b in now if norm(b["t"]).strip() in ("salir ahora", "exit now")]
        if leave:                                    # «Proyecto aún no creado · Cancelar / Salir ahora»: SALIR (con
            s.click_box(leave[0], after=1.0)         # «Cancelar» el asistente se quedaba abierto y cada reintento fallaba)
            continue
        close = [b for b in now if norm(b["t"]).strip() in ("cancelar", "cerrar", "descartar cambios", "cancel", "close")]
        if close and not _sidebar(s, boxes):
            s.log("Imagen: cerrando una ventana que quedó abierta…")
            s.click_box(max(close, key=lambda b: b["y"]))
        time.sleep(0.8)


WIZARD = ("elige origen", "donde estan tus fotos", "nombra tu proyecto", "fotos seleccionadas", "herramientas seleccionadas",
          "esto es lo que te espera", "descargar todas las ediciones", "tus fotos siguen",   # y la vista previa / descarga
          "tu flujo de trabajo", "elige un tipo de fotografia", "proyecto aun no creado", "seleccion con ia",
          "donde quieres revisar")    # (20-dic-2026) la pregunta de después de descargar, si quedó abierta    # (asistente de nov-2026)


def _in_wizard(boxes) -> bool:
    """¿Hay un asistente o diálogo de Imagen abierto? (22-dic-2026, evento «Boda - 12 dic 2026» parado en el paso 4, 4
    intentos) La bienvenida de una cuenta nueva dice «Acelera tu flujo de trabajo y concéntrate en lo que amas»: se
    tomaba por el paso «Tu flujo de trabajo» del asistente y RawFlow pasaba 90 s intentando cerrar lo que no había."""
    for b in boxes:
        t = norm(b["t"])
        if any(k in t for k in WIZARD) and not ("tu flujo de trabajo" in t and ("acelera" in t or "concentra" in t)):
            return True
    return False


def _welcome(boxes) -> bool:
    """La bienvenida de Imagen («¡Bienvenido, X! · Para empezar, sigue los pasos a continuación · Añadir perfil»). Sale
    solo si la cuenta no tiene NI proyectos NI perfiles (visto en su código, 27.10.9): es nueva y le falta el perfil."""
    t = norm(" ".join(b["t"] for b in boxes))
    return (("bienvenid" in t or "welcome," in t) and any(k in t for k in (
        "para empezar", "pasos a continuacion", "anade un perfil", "anadir perfil", "to get started", "add a profile"))
        and not _in_wizard(boxes))


def _close_wizard(s: Screen, boxes=None) -> bool:
    """Si quedó abierto un diálogo de Imagen (el asistente de «Nuevo proyecto», la vista previa de «Revisar Ediciones»
    o el de descarga: Esc no los cierra), se cierra con su ✕. Nunca se pulsa «Descargar». True si había alguno."""
    boxes = boxes if boxes is not None else s.ocr()
    if not _in_wizard(boxes):
        return False
    if any("proyecto aun no creado" in norm(b["t"]) for b in boxes):     # la pregunta ya está abierta: no otra ✕
        if _leave_wizard(s, boxes):
            return True
    # (el asistente mide siempre lo mismo: en una ventana pequeña su ✕ queda más cerca de la esquina)
    donde = (0.5, 0.1 if s.rect[3] >= 1000 else 0.03, 0.85 if s.rect[2] >= 1300 else 0.95, 0.45)
    is_x = lambda b: b["t"].strip() in ("x", "X", "×", "✕") and s.inside(b, donde)                    # noqa: E731
    xs = [b for b in boxes if is_x(b)]
    # (20-dic-2026, prueba en vivo) En el paso «Flujo de trabajo» la ✕ no se leyó a tamaño real y el clic «a ojo»
    # (0,703 del ancho) caía en el rótulo «Herramientas de IA»: el asistente no se cerraba y el paso esperaba 90 s
    # para nada. Se lee otra vez ampliada y, si tampoco, la ✕ está justo a la derecha de ese rótulo.
    step = []
    if not xs:
        try:
            big = s.ocr(scale=2)
        except Exception:  # noqa: BLE001
            big = []
        xs = [b for b in big if is_x(b)]
        step = [b for b in big + list(boxes) if norm(b["t"]).replace(" ", "") in ("herramientasdeia", "herramientasia")
                and s.inside(b, (0.55, 0.1, 0.85, 0.35))]
    if xs:
        s.click_box(min(xs, key=lambda b: b["y"]), after=1.0)
    elif step:
        b = step[0]
        s.click(b["x"] + b["w"] + 2.0 * b["h"], b["y"] + b["h"] / 2)
        time.sleep(1.0)
    else:                                                  # el OCR no leyó la ✕: está en la esquina del diálogo
        x, y, w, h = s.rect
        t = [b for b in boxes if any(k in norm(b["t"]) for k in ("elige origen", "configuracion del", "tu flujo de trabajo",
                                                                 "herramientas ia")) and s.inside(b, (0.25, 0.1, 0.5, 0.3))]
        if t:
            s.click(x + 0.703 * w, t[0]["y"] + t[0]["h"] / 2)
            time.sleep(1.0)
    _leave_wizard(s)                                       # «¿Descartar el proyecto?» / «Proyecto aún no creado»
    return True


LEAVE = ("descartar", "si, descartar", "salir", "salir ahora", "discard", "exit now")


def _leave_wizard(s: Screen, boxes=None) -> bool:
    """Pulsa «Salir ahora» / «Descartar» de la pregunta que sale al cerrar el asistente. (20-dic-2026, prueba en vivo)
    A tamaño real el OCR no leía «Salir ahora» (blanco sobre rojo): la pregunta se quedaba abierta, la ✕ se volvía a
    pulsar y así 90 s. Ahora se lee también ampliada y por trozos."""
    reads = ([boxes] if boxes is not None else []) + [None, 2, "tiles"]
    for r in reads:
        try:
            bx = r if isinstance(r, list) else s.ocr() if r is None else s.ocr(scale=2) if r == 2 else s.ocr_tiles(3)
        except Exception:  # noqa: BLE001
            continue
        hit = [b for b in bx if norm(b["t"]).strip() in LEAVE]
        if hit:
            s.click_box(hit[0], after=1.0)
            return True
    return False


def _close_uploads(s: Screen) -> None:
    """El panel «Gestionar subidas» tapa la columna de botones de la lista: se cierra con su botón de contraer."""
    for _ in range(3):
        boxes = s.ocr()
        title = s.find("Gestionar subidas", boxes=boxes)
        if not title:
            return
        tb = title[0]
        # su botón de contraer está arriba a la derecha del panel. El borde derecho se saca de lo que hay DENTRO del
        # panel (debajo del título): en la fila del título, a su derecha, está «+ Nuevo proyecto», que no es del panel
        # (23-nov-2026: el clic caía en ese botón y abría «Elige origen» encima de la lista)
        inner = [b["x"] + b["w"] for b in boxes if tb["y"] + 2 * tb["h"] < b["y"] < tb["y"] + 9 * tb["h"]
                 and tb["x"] - tb["h"] < b["x"] and b["x"] + b["w"] < tb["x"] + 46 * tb["h"]]
        right = max(inner, default=tb["x"] + 41.5 * tb["h"])
        s.click(right + 0.2 * tb["h"], tb["y"] + 1.1 * tb["h"])
        time.sleep(1.0)
        _close_wizard(s)
    if s.find("Gestionar subidas"):
        s.esc()
        time.sleep(0.6)


def _lit(log: Log):
    """Pantallas encendidas mientras RawFlow maneja Imagen. (22-dic-2026, «Boda - 12 dic 2026», con «Apagar monitores»
    puesto desde las 18:27) Imagen también es Chromium, como Luminar: con las pantallas apagadas deja de dibujar. Su
    registro dice que abrió «Proyectos» a las 19:30:00 y la captura de las 19:30:44 seguía siendo, píxel a píxel, la de
    las 19:22: RawFlow leía una foto vieja y el paso 4 no podía avanzar. Al acabar Imagen se apagan otra vez."""
    if ws.MON_MODE[0]:
        log("   (enciendo las pantallas mientras trabaja Imagen: apagadas, su ventana no se actualiza; al acabar se "
            "apagan otra vez)")
    return ws.displays_on()


def _first_profile(s: Screen) -> bool:
    """Cuenta nueva (la bienvenida a la vista): se le añade el perfil de siempre ANTES de crear el proyecto. Si no se
    pudo, no pasa nada: _check_profile lo intenta otra vez dentro del proyecto y, si tampoco, dice cómo hacerlo."""
    want = expected_profile()
    tag = (account() or "?", want)
    if tag in _PROFILE_ADDED:
        return True
    s.log("Imagen: esta cuenta es nueva (aún sin perfiles ni proyectos).")
    if not _add_profile(s, want):
        return False
    _PROFILE_ADDED.add(tag)
    return True


def _open_projects(s: Screen) -> None:
    """Imagen delante, sin ventanas a medias, en la lista de proyectos (y, en una cuenta nueva, con su perfil)."""
    _launch(s)
    if _welcome(_clear(s) or []):
        _first_profile(s)
    side = _find_sidebar(s)
    for _ in range(4):                                # (31-dic-2026, al azar) Imagen puede meterse en el proyecto justo después de mirar que la lista estaba
        if side:
            break
        if not _sal_del_proyecto(s, s.ocr()):
            time.sleep(1.0)
        side = _find_sidebar(s)
    if not side:
        raise UIError("No encuentro «Proyectos» en la barra lateral de Imagen.")
    # 25-nov-2026: con otra ventana con el foco (el Administrador de tareas), el clic en «Proyectos» no entraba y
    # RawFlow esperaba 25 s una lista que no iba a salir: 4 intentos perdidos seguidos. Ahora, si a los 5 s no sale,
    # trae Imagen delante y vuelve a pulsar (hasta 4 veces) antes de darlo por fallido.
    for k in range(4):
        s.front(force=True)
        s.click_box(side, after=1.2)
        t0 = time.time()
        while time.time() - t0 < 5:
            if s.should_stop():
                raise UIError("Cancelado.")
            boxes = s.ocr(scale=2 if k % 2 else 1)
            if s.find("Archivados", boxes=boxes) or s.find("Nuevo proyecto", boxes=boxes):
                _close_uploads(s)
                _list_view(s, boxes)
                return
            if not _sal_del_proyecto(s, boxes):
                time.sleep(0.4)
        _close_promo(s, s.ocr())                     # (un anuncio que salió justo ahora taparía la lista)
        side = _find_sidebar(s) or side
    s.wait("Archivados", "Nuevo proyecto", timeout=10)
    _close_uploads(s)
    _list_view(s)


def _is_grid(s: Screen, boxes) -> bool:
    """¿La página de proyectos está en TARJETAS (cuadrícula) y no en lista? En lista se leen los títulos de columna."""
    heads = ("nombre del proyecto", "estado", "perfil")
    if any(norm(b["t"]).strip() in heads and s.inside(b, (0.03, 0.08, 0.95, 0.22)) for b in boxes):
        return False
    # («+ Nuevo proyecto», blanco sobre rojo, a veces no se lee: basta «Seleccionar» junto a las pestañas)
    return bool(s.find("Seleccionar", boxes=boxes, region=(0.6, 0.03, 1, 0.14))
                and (s.find("Archivados", boxes=boxes) or s.find("Activos", boxes=boxes)))


def _list_view(s: Screen, boxes=None) -> bool:
    """(20-dic-2026, prueba en vivo con una cuenta nueva) Una cuenta nueva abre los proyectos en TARJETAS: ahí no hay
    columnas ni botones por fila, y RawFlow esperó 15 min un proyecto que ya estaba «Lista para revisión». Se pasa a
    la vista de lista con su botón (el primero de los dos iconos entre «Seleccionar» y «+ Nuevo proyecto»; Imagen lo
    recuerda). True si quedó (o ya estaba) en lista."""
    for k in range(3):
        boxes = boxes if boxes is not None else s.ocr(scale=2 if k % 2 else 1)
        if not _is_grid(s, boxes):
            return True
        sel = s.find("Seleccionar", boxes=boxes, region=(0.6, 0.03, 1, 0.14))
        new = s.find("Nuevo proyecto", boxes=boxes, region=(0.6, 0.03, 1, 0.14))
        if k == 0:
            s.log("Imagen: los proyectos están en tarjetas; paso a la vista de lista…")
        sel = sel[0]
        right = sel["x"] + sel["w"]
        gap = 0.30 * (new[0]["x"] - right) if new and new[0]["x"] > right else 0.86 * sel["w"]
        s.click(right + gap, sel["y"] + sel["h"] / 2)
        time.sleep(1.2)
        boxes = None
    ok = not _is_grid(s, s.ocr(scale=2))
    if not ok:
        diag(s, "imagen-tarjetas")
    return ok


def warm_up(log: Log, should_stop=lambda: False) -> None:
    """27-nov-2026 (más rápido): mientras DxO hace sus últimas fotos, la app de Imagen se abre y queda en la lista de
    proyectos (anuncios y ventanas sueltas cerradas). No crea ni sube nada. El paso 4 la encuentra lista."""
    if no_apps():
        return
    with _lit(log):
        _open_projects(Screen(log, should_stop))


def _columns(s: Screen, boxes) -> dict:
    """Dónde empieza cada columna de la lista (por sus títulos): así no depende del tamaño de la ventana."""
    def col(name: str) -> float | None:
        f = [b for b in boxes if norm(b["t"]).strip() == norm(name) and s.inside(b, (0.03, 0.05, 0.95, 0.2))]
        return f[0]["x"] if f else None
    x, _y, w, _h = s.rect
    # (1-ene-2027) el título que no se lea esta vez, donde se leyó antes: lo de repuesto es de la Imagen de noviembre, y desde el 31-dic van más a la derecha
    # («Estado» al 62 % del ancho y «Fotos» al 73 %): el número de fotos salía de la columna de la fecha, o no salía
    antes = getattr(s, "_titulos", (None, {}))
    antes = antes[1] if antes[0] == tuple(s.rect) else {}
    c = {k: v for k, v in (("nombre", col("Nombre del proyecto")), ("perfil", col("Perfil")), ("estado", col("Estado")), ("fotos", col("Fotos")), ("fecha", col("Fecha"))) if v}
    try:
        s._titulos = (tuple(s.rect), dict(antes, **c))
    except AttributeError:
        pass
    return dict({"nombre": x + 0.08 * w, "perfil": x + 0.24 * w, "estado": x + 0.40 * w, "fotos": x + 0.57 * w}, **dict(antes, **c))


_OCR_SAME = str.maketrans({"l": "1", "i": "1", "|": "1", "o": "0"})


def _ocr_key(t: str) -> str:
    """_key, con las letras que el OCR de Windows confunde iguales (l/i/1, o/0). (7-dic-2026, prueba real) Leía
    «PRUEBA RawF10w 5 fotos nil» por «PRUEBA RawFlow 5 fotos n11» y el evento se paraba con «No encuentro el
    proyecto» aunque Imagen ya lo tenía «Lista para revisión». Sigue sin aceptar parecidos: «n1» no vale por «n11».
    (16-dic-2026, «XV años - 13 dic 2026») Lee «XV» como «W»: ver _xv."""
    return _xv(_key(t)).translate(_OCR_SAME)


def _xv(k: str) -> str:
    """(16-dic-2026, evento «XV años - 13 dic 2026» parado en el paso 4 con «No pude escribir el nombre del proyecto»)
    El OCR de Windows lee «XV» como «W» («w años -13 dic 202d»), en la casilla y en la lista: el nombre estaba bien
    escrito y RawFlow creía que no (4 intentos). El 9-dic, «XV años - 28 nov 2026» se paró igual con «No encuentro el
    proyecto». «xv» y «vv» cuentan como «w» en los dos lados de la comparación."""
    return k.replace("xv", "w").replace("vv", "w")


def _row(s: Screen, project: str, boxes) -> dict | None:
    """Caja del nombre EXACTO del proyecto en la lista (sin parecidos: «20 nov 2026» nunca vale por
    «20 nov 2026 #2»). Solo si Imagen recorta un nombre largo con «…», vale el principio."""
    if _miga(s, boxes) is not None:
        return None                       # (1-ene-2027) es la página del proyecto por dentro: su nombre en la miga no es una fila (en una ventana baja se tomaba por ella)
    c = _columns(s, boxes)
    want = _ocr_key(project)
    # (1-ene-2027: era 0,14; en un monitor de 1440 puntos de alto, o en uno 4K al 150 %, la primera fila —el proyecto recién creado— queda más arriba)
    cand = [b for b in boxes if c["nombre"] - 30 <= b["x"] < c["perfil"] - 10 and s.inside(b, (0, 0.09, 1, 1))]

    def match(t: str) -> bool:
        t, k = t.strip(), _ocr_key(t)
        return k == want or (t.endswith(("…", "...")) and len(k) >= 8 and want.startswith(k))
    hits = [b for b in cand if match(b["t"])]
    rows: list[list[dict]] = []                       # un nombre largo puede salir partido en dos cajas de la fila
    for b in sorted(cand, key=lambda q: (q["y"], q["x"])):
        for r in rows:
            if abs(r[0]["y"] - b["y"]) < 0.7 * b["h"]:
                r.append(b)
                break
        else:
            rows.append([b])
    for r in rows:
        if len(r) > 1:
            r.sort(key=lambda q: q["x"])
            t = " ".join(q["t"].strip() for q in r)
            if match(t):
                hits.append(dict(r[0], t=t, w=max(q["x"] + q["w"] for q in r) - r[0]["x"]))
    return min(hits, key=lambda b: b["y"]) if hits else None


def _row_parts(s: Screen, row: dict, boxes):
    """(estado, nº de fotos, cajas de botones) de la fila de un proyecto."""
    c = _columns(s, boxes)
    same = [b for b in boxes if abs((b["y"] + b["h"] / 2) - (row["y"] + row["h"] / 2)) < 1.6 * row["h"]]
    state = " ".join(b["t"] for b in sorted(same, key=lambda q: q["x"]) if c["estado"] - 20 <= b["x"] < c["fotos"] - 20)
    fix = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "|": "1", "S": "5", "B": "8", "З": "3", "з": "3", "О": "0", "Б": "6", "Ч": "4"})      # (las del Mac salen en cirílico)
    hasta = min(c["fotos"] + 0.08 * s.rect[2], c.get("fecha", 1e9) - 8)          # (1-ene-2027) la fecha va al lado: partida, su «31» pasaba por 31 fotos
    nums = [(abs(b["x"] - c["fotos"]), int(t)) for b in same
            if c["fotos"] - 30 <= b["x"] < hasta and (t := b["t"].strip().translate(fix)).isdigit()]
    count = min(nums)[1] if nums else None
    buttons = [b for b in same if b["x"] > c["fotos"] + 0.08 * s.rect[2]
               or (b["x"] > c["fotos"] + 30 and any(k in norm(b["t"]) for k in ("revisa", "ediciones")))]      # (en una pantalla estrecha va más pegado)
    return state, count, buttons


def _le_faltan(s: Screen, project: str, got: int | None, n_dng: int) -> bool:
    """¿De verdad tiene Imagen menos fotos que la carpeta? (1-ene-2027) Es lo que decide crear OTRO proyecto con todas, que se paga otra vez, y bastaba con leer
    una vez «80» por «800». Lo dice la propia Imagen o, si no se deja, otras dos lecturas distintas que den el mismo número."""
    if got is None or got >= n_dng:
        return False
    directa = imagen_directo.fila(project)
    if directa is not None and directa.fotos is not None:
        return directa.fotos < n_dng
    for lee in (lambda: s.ocr(scale=2), lambda: s.ocr_tiles(3)):
        time.sleep(0.5)
        boxes = lee()
        row = _row(s, project, boxes)
        if row is None or _row_parts(s, row, boxes)[1] != got:
            return False
    return True


def _find_row(s: Screen, project: str, tries: int = 4):
    boxes: list[dict] = []
    for k in range(tries):
        boxes = s.ocr(scale=2 if k % 2 else 1)            # (ampliada una vuelta sí y otra no: ver Screen.wait)
        r = _row(s, project, boxes)
        if r is not None:
            return r, boxes
        time.sleep(1.2)
    return None, boxes


def free_name(base: str, visible: list[str]) -> str:
    """Primer nombre libre: base, «base n2», «base n3»… (los que se ven en Imagen y los que RawFlow ya creó).
    25-nov-2026: antes «base #2», pero el OCR de Windows NO lee «#2» en Imagen («25 nov 2026 #2» → «25 nov 2026», a
    cualquier tamaño y con el cursor donde sea): el nombre quedaba bien escrito y RawFlow creía que no (paso 4 parado
    4 intentos, dos veces). «n2» lo lee siempre y no se confunde con un evento llamado «… 2»."""
    seen = {_ocr_key(t) for t in visible}             # (7-dic-2026) como lo lee el OCR
    try:
        seen |= {_ocr_key(line) for line in HIST.read_text(encoding="utf-8", errors="replace").splitlines()}
    except OSError:
        pass
    name, n = base, 1
    while _ocr_key(name) in seen:
        n += 1
        name = f"{base} n{n}"
    return name


def _forget(name: str) -> None:
    """Quita de la lista un nombre que se apuntó pero cuyo proyecto NO llegó a crearse (4-dic-2026: cada intento
    fallido gastaba un nombre y el proyecto bueno salía «… n5» sin haber «n2»…«n4» en Imagen)."""
    try:
        lines = HIST.read_text(encoding="utf-8", errors="replace").splitlines()
        HIST.write_text("".join(f"{line}\n" for line in lines if _key(line) != _key(name)), encoding="utf-8")
    except OSError:
        pass


def _remember(name: str) -> None:
    try:
        HIST.parent.mkdir(parents=True, exist_ok=True)
        with open(HIST, "a", encoding="utf-8") as f:
            f.write(name + "\n")
    except OSError:
        pass


# ------------------------------------------------------------------ crear el proyecto
PICK = ("elegir carpeta", "seleccionar carpeta", "select folder", "choose folder")


def _is_folder_label(t: str) -> bool:
    """«Carpeta:» del selector, solo o (9-dic-2026, «Boda - 9 dic 2026») PEGADO a la ruta ya escrita: el OCR lee
    «Carpeta: C:\\Users\\…\\DNGs» como UNA caja. Con el selector del intento anterior aún abierto y la ruta dentro,
    los intentos 2, 3 y 4 no encontraban «Carpeta:» y acababan en «No se abrió el selector de carpetas»."""
    t = norm(t).strip()
    return t.rstrip(":") in ("carpeta", "folder") or t.startswith(("carpeta:", "folder:"))


def _field_point(b: dict) -> tuple[float, float]:
    """Dónde pulsar el campo de la ruta: a la derecha del rótulo; si la caja trae la ruta pegada, en medio de ella."""
    if len(norm(b["t"]).strip()) > len("carpeta:"):
        return b["x"] + b["w"] * 0.6, b["y"] + b["h"] / 2
    return b["x"] + b["w"] + 6 * b["h"], b["y"] + b["h"] / 2


def _picker_parts(boxes, rect) -> tuple[list, list]:
    """(rótulos «Carpeta:», botones «Elegir/Seleccionar carpeta») en la parte de abajo de la ventana `rect`."""
    if not rect:
        return [], []
    low = rect[1] + 0.6 * rect[3]
    lab = [b for b in boxes if _is_folder_label(b["t"]) and b["y"] > low]
    btn = [b for b in boxes if norm(b["t"]).strip() in PICK and b["y"] > low]
    return lab, btn


def _app_hung(exe: str) -> bool:
    """¿Alguna ventana del programa está colgada («No responde»: Windows lo dice tras 5 s sin atender)?"""
    try:
        return any(ws.user32.IsHungAppWindow(w["hwnd"]) for w in ws.windows(exe=exe))
    except Exception:  # noqa: BLE001
        return False


_PICK_WORDS = ("carpeta", "folder", "examinar", "abrir")


def _picker_edit(s: Screen):
    """El cuadro «Carpeta:» del selector abierto del programa (control de Windows), o None si no se encuentra."""
    try:
        for d in ws.file_dialogs(s.exe, _PICK_WORDS):
            e = ws._dlg_edit(d["hwnd"])
            if e:
                return e
    except Exception:  # noqa: BLE001
        pass
    return None


def _same_path(a: str | None, b) -> bool:
    return a is not None and a.strip().rstrip("\\/").lower() == str(b).strip().rstrip("\\/").lower()


def _path_ok(s: Screen, folder: Path) -> bool:
    """(5.19) 15-dic-2026, «Boda - 12 dic 2026», 18:48: en el selector de Luminar se perdieron teclas y la ruta quedó
    «C:\\Usersc 2026\\Fotos finales.exportando» (faltaba «\\aleja\\Desktop\\Boda - 12 di»); se pulsó el botón 3 veces
    con la ruta mal. Una ruta mal escrita que SÍ existiera exportaría a otro sitio. Ahora se lee el campo antes de
    pulsar: si no está entera, se escribe otra vez despacio y, si aún falla, se pone por mensaje (solo el texto: el
    botón se pulsa como siempre). True = el campo tiene la ruta, o no se puede leer (como antes)."""
    edit = _picker_edit(s)
    if not edit:
        return True
    got = ws.dialog_text(edit)
    if got is None or _same_path(got, folder):
        return True
    s.log(f"   (la ruta no entró entera en el selector: «{got[:70]}»; la escribo otra vez, despacio)")
    s.keys("ctrl+a")
    s.type(str(folder), delay=0.04)
    time.sleep(0.5)
    if _same_path(ws.dialog_text(edit), folder):
        return True
    if ws.dialog_set_text(edit, str(folder)):
        s.log("   (la ruta, puesta directamente en el campo)")
        return True
    return False


def _pick_folder(s: Screen, folder: Path) -> None:
    """Selector de carpetas de Windows: se escribe la ruta en «Carpeta:» y se pulsa su botón («Elegir carpeta» en
    Imagen, «Seleccionar carpeta» en Bridge)."""
    if getattr(s, "MAC", False):
        return s.elige_carpeta(folder)
    picker = lambda: [w for w in ws.windows(exe=s.exe)                                  # noqa: E731
                      if any(k in w["title"].lower() for k in ("carpeta", "folder", "abrir", "examinar"))]
    t0, k, again, hung_said = time.time(), 0, False, False
    lab, btn, boxes = [], [], []
    by_msg = 0
    while time.time() - t0 < 30:
        if s.should_stop():
            raise UIError("Cancelado.")
        # (11-dic-2026) Primero, sin ratón ni OCR: la ruta y «Elegir/Seleccionar carpeta» por mensajes de Windows
        # (ws.dialog_accept). Ese día el OCR no leía el botón y el paso 4 se reintentó 3 veces con el selector delante.
        # Solo en Imagen (probado en vivo): en el «Guardar como» de Luminar el campo cambiaba pero se guardó con otro
        # nombre; Bridge y Luminar siguen con lo de siempre hasta probarlo en ellos.
        # (26-dic-2026) Luminar también: probado con él en un escritorio oculto (letra a letra, y aceptar dos veces)
        lum = s.exe.lower() == "luminar neo.exe"
        if by_msg < 2 and (lum or s.exe.lower() == EXE.lower()):
            for d in ws.file_dialogs(s.exe, ("carpeta", "folder", "examinar", "abrir")):
                by_msg += 1
                if ws.dialog_accept(d["hwnd"], str(folder), typed=lum, twice=True):
                    return
        boxes = s.ocr(scale=2 if k % 2 else 1)           # (ampliada una vuelta sí y otra no: ver Screen.wait)
        k += 1
        w = s.window()
        lab, btn = _picker_parts(boxes, w["rect"] if w else None)
        if lab and btn:
            break
        if not again and time.time() - t0 > 10 and not picker():   # el clic en «Explorar» no llegó: otra vez
            if _app_hung(s.exe):
                # A un programa colgado («No responde») el clic le llega TARDE, cuando ya hay otra cosa en ese sitio:
                # se espera sin pulsar (si no vuelve, el reintento del paso lo abre de nuevo).
                if not hung_said:
                    s.log("   (el selector de carpetas no se abrió y el programa no responde: espero, sin pulsar)")
                    hung_said = True
                time.sleep(0.4)
                continue
            # 10-dic-2026 («Boda - 5 dic 2026»): Bridge no abrió el selector, se pulsó «Explorar» otra vez y a los
            # 50 s se cerró de golpe (eligiendo algo de un desplegable). La única captura se hizo con Bridge ya
            # cerrado: ahora se guarda lo que había en pantalla ANTES del segundo clic, para ver qué se pulsó.
            diag(s, "selector-no-abre", boxes)
            ex = [b for b in boxes if "explorar" in norm(b["t"])]
            if ex:
                s.log("   (el selector de carpetas no se abrió: pulso «Explorar» otra vez)")
                s.click_box(max(ex, key=lambda q: q["y"]), after=1.5)
            again = True
        time.sleep(0.4)
    else:
        diag(s, "selector-de-carpetas", boxes)
        raise UIError("No se abrió el selector de carpetas.")
    for intento in range(3):
        b = lab[0]
        with s.holding():                                # (9-dic-2026) campo → ruta → botón sin soltar el teclado
            s.click(*_field_point(b))                    # el campo, a la derecha del rótulo
            time.sleep(0.3)
            s.keys("ctrl+a")
            s.type(str(folder))
            time.sleep(0.5)
            ok_path = _path_ok(s, folder)                # (5.19) nunca se pulsa con la ruta mal escrita
            if ok_path and intento:
                # 9-dic-2026: el clic en «Elegir carpeta» no cerró el selector (dos veces, con la ruta bien escrita).
                # Intro con la ruta escrita entra en esa carpeta (o la elige): luego el botón elige donde está.
                s.keys("enter")
                time.sleep(1.5)
            if ok_path and picker():
                s.click_box(max(btn, key=lambda q: q["y"]), after=1.2)
        t1 = time.time()
        while picker() and time.time() - t1 < 6:         # ¿se cerró el selector? (si no, la ruta no entró)
            time.sleep(0.4)
        if not picker():
            return
        s.log("   (el selector de carpetas sigue abierto: escribo la ruta otra vez" + (", con Intro)" if not intento
                                                                                      else ")"))
        boxes = s.ocr(scale=2)
        w = s.window()
        lab2, btn2 = _picker_parts(boxes, w["rect"] if w else None)
        lab, btn = lab2 or lab, btn2 or btn
    diag(s, "selector-no-acepta-ruta", boxes)
    raise UIError(f"El selector de carpetas no aceptó la ruta «{folder}».")


NAME_STAY = 3.0          # segundos que el nombre escrito debe seguir en la casilla para darlo por bueno


def _name_look(s: Screen, name_box: dict, scale: int):
    """(rótulo «Nombra tu proyecto» —el de antes si no se lee—, su alto, lo leído en la casilla justo debajo)."""
    boxes = s.ocr(scale=scale)
    lab = s.find("Nombra tu proyecto", boxes=boxes)
    nb = lab[0] if lab else name_box
    h = nb["h"]
    return nb, h, [b for b in boxes if 1.2 * h < b["y"] - nb["y"] < 3.8 * h and -2 * h < b["x"] - nb["x"] < 30 * h]


def _name_written(s: Screen, name_box: dict, project: str) -> bool:
    """¿Está `project` escrito en la casilla del nombre? El cursor parpadea pegado al final y el OCR a veces lee
    «… n2» como «… n?» o «… r-,21» (visto en vivo): con el principio exacto y ALGO detrás vale (lo escribimos
    nosotros sobre toda la casilla; la propuesta de Imagen, «2 DNGs 0517», no empieza así). Sin «n2» detrás
    («25 nov 2026» a secas) no vale."""
    full = norm(project).strip()
    base = norm(re.sub(r" n[0-9]+$", "", project)).strip()
    tight = lambda t: t.replace(" ", "")                  # noqa: E731
    # (16-dic-2026) también como lo lee el OCR: «XV años - 13 dic 2026» salía «w años -13 dic 202d» (XV → W, un
    # espacio de menos y el cursor sobre el último 6). Vale el nombre entero salvo su última letra o cifra.
    fold = _ocr_fold(project)
    for scale in (2, 1):
        for b in _name_look(s, name_box, scale)[2]:
            t = norm(b["t"]).strip()
            if _name_extra(t, project):
                return False                              # lleva algo de más: NO vale (se vuelve a escribir)
            if full[:18] in t or (base != full and t.startswith(base) and len(tight(t)) > len(tight(base))):
                return True
            if len(fold) >= 6 and _ocr_fold(t).startswith(fold[:-1]):
                return True
    return False


NAME_EXTRA_MAX = 2       # letras o cifras que puede haber de más detrás del nombre (el cursor, un «n?» mal leído)


def _name_extra(text: str, project: str) -> bool:
    """¿`text` es el nombre del proyecto CON ALGO DE MÁS detrás? 16-dic-2026 (prueba grabada de la 5.23): mientras
    RawFlow escribía, la persona tecleaba en WhatsApp y sus letras entraron en Imagen: el proyecto se creó como
    «PRUEBA RawFlow 5 fotos n14CON LA M», el nombre «valía» porque empezaba bien, y después RawFlow no lo encontraba
    en la lista. Ahora 3 o más letras o cifras de más detrás del nombre no valen."""
    f, base = _ocr_fold(text), _ocr_fold(re.sub(r" n[0-9]+$", "", project))
    tail = _ocr_fold(project)[len(base):]                 # «n14» (o nada)
    if not base or not f.startswith(base):
        return False
    return len(f) - len(base) - len(tail) > NAME_EXTRA_MAX


def _name_still_there(s: Screen, name_box: dict, project: str) -> None:
    """Justo antes de «Siguiente»: el nombre SIGUE en la casilla. 26-nov-2026 (revisión del 25-nov): Imagen puede
    recolocar el diálogo y poner su propuesta también DESPUÉS de comprobarlo (al elegir el tipo de foto, o con el
    aviso de nombre repetido); se creaba el proyecto con el nombre de Imagen y el reintento ya no lo encontraba.
    Si no está, se vuelve a escribir (y a comprobar). Sin el rótulo en pantalla no se toca nada (no se sabe dónde
    está la casilla)."""
    if not s.find("Nombra tu proyecto", boxes=s.ocr(scale=2)) and not s.find("Nombra tu proyecto"):
        s.log("   (no leo «Nombra tu proyecto» para comprobar el nombre: sigo)")
        return
    if _name_written(s, name_box, project):
        return
    s.log(f"   (Imagen cambió el nombre del proyecto: vuelvo a escribir «{project}»)")
    try:
        _type_name(s, name_box, Path("."), project)
    except UIError as e:                       # (revisión 26-nov-2026: una comprobación EXTRA no debe tumbar una
        if str(e) == "Cancelado.":             # creación de proyecto que antes salía bien; se sigue y se avisa)
            raise
        s.log(f"   ⚠ no pude confirmar el nombre «{project}» ({e}): sigo")


def _type_name(s: Screen, name_box: dict, dng_dir: Path, project: str) -> None:
    """Escribe el nombre en «Nombra tu proyecto» y COMPRUEBA que quedó escrito Y QUE SIGUE AHÍ.
    25-nov-2026 (visto en vivo, paso 4 parado cuatro veces): unos 9 s después de abrirse el diálogo, Imagen recoloca
    su contenido (la casilla subió 49 px) y CAMBIA lo escrito por el nombre que ella propone («2 DNGs 0517»). RawFlow
    escribía bien el nombre, Imagen lo pisaba, y los reintentos iban al sitio antiguo: caían fuera de la casilla y
    Ctrl+A seleccionaba toda la página. Ahora en cada vuelta se vuelve a buscar el rótulo (la casilla está justo
    debajo, tenga dentro el ejemplo, el nombre de la carpeta o lo que sea) y el nombre solo vale si aguanta."""
    written = lambda: _name_written(s, name_box, project)     # noqa: E731
    time.sleep(1.0)                                       # el diálogo termina de aparecer
    boxes = None
    for k in range(7):
        if s.should_stop():
            raise UIError("Cancelado.")
        nb, h, inside = _name_look(s, name_box, 2 if k % 2 else 1)
        if inside:
            s.click_box(min(inside, key=lambda b: b["x"]), after=0.4)      # dentro de la casilla, sobre su texto
        else:
            s.click(nb["x"] + 7 * h, nb["y"] + 2.9 * h)                    # casilla vacía o sin leer: por su sitio
            time.sleep(0.4)
        s.keys("ctrl+a")
        s.type(project)
        time.sleep(0.8)
        if written():
            time.sleep(NAME_STAY)                         # ¿lo pisa Imagen con su propuesta?
            if written():
                return
    diag(s, "imagen-nombre-proyecto", boxes)
    raise UIError("No pude escribir el nombre del proyecto en Imagen.")

# ------------------------------------------------------------------ el perfil de Imagen
PROFILE = "CLEAN & CRISP"      # 15-dic-2026: el de todos los eventos (perfil de la tienda, id 5700)


def expected_profile() -> str:
    """El perfil con el que deben salir los eventos (ajuste «imagen_perfil»; si no, CLEAN & CRISP)."""
    try:
        return str(core.user_settings().value("imagen_perfil", PROFILE)) or PROFILE
    except Exception:  # noqa: BLE001
        return PROFILE


def _profile_seen(boxes: list[dict], want: str) -> str | None:
    """En el paso «Flujo de trabajo», la línea del perfil (la de «Cambiar perfil», dentro del diálogo: detrás está la
    lista de proyectos, que también dice «CLEAN & CRISP» en su columna Perfil). «ok» si en esa línea está `want`; si
    no, lo que se lee en ella; "" si no se ve ese bloque."""
    ch = [b for b in boxes if "cambiar perfil" in norm(b["t"])]
    if not ch:
        return ""
    ch = ch[0]
    left = [b["x"] for b in boxes if norm(b["t"]).replace(" ", "").startswith("edicionconia") and b["x"] < ch["x"]]
    x0 = (max(left) - 2 * ch["h"]) if left else ch["x"] - 40 * ch["h"]
    line = sorted((b for b in boxes if abs(b["y"] - ch["y"]) < 1.5 * ch["h"] and x0 <= b["x"] < ch["x"]),
                  key=lambda b: b["x"])
    text = " ".join(b["t"] for b in line if not any(w in norm(b["t"]) for w in ("ajustar", "actualizar"))).strip()
    key = _ocr_fold(want)
    return "ok" if key and key in _ocr_fold(text) else text


def _pick_profile(s: Screen, button: str, want: str) -> bool:
    """Abre el desplegable de perfiles («Elegir perfil» / «Cambiar perfil») y pulsa `want`. True si después la línea
    del perfil dice `want`; si no está en la lista, cierra el desplegable y False."""
    key = _ocr_fold(want)
    try:
        btn = s.tap(button, timeout=8, after=1.2)
    except Exception as e:  # noqa: BLE001
        if str(e) == "Cancelado.":
            raise
        return False
    item = None
    for k in range(4):
        boxes = s.ocr(scale=2 if k % 2 == 0 else 1)
        below = [b for b in boxes if b["y"] > btn["y"] + btn["h"] and key and key in _ocr_fold(b["t"])]
        if below:
            same = [b for b in below if _ocr_fold(b["t"]) == key]
            item = min(same or below, key=lambda b: b["y"])
            break
        time.sleep(0.5)
    if item is None:
        s.esc()
        time.sleep(0.6)
        return False
    s.click_box(item, after=1.2)
    for k in range(3):
        if _profile_seen(s.ocr(scale=2) if k != 1 else s.ocr_tiles(3), want) == "ok":
            return True
        time.sleep(0.5)
    return False


_PROFILE_ADDED: set = set()       # {(cuenta de Imagen, perfil)} ya añadidos en esta sesión


def _library_card(s: Screen, boxes, want: str):
    """En la Biblioteca de perfiles: (caja del nombre, caja de su «Usar para editar») del perfil `want`, EXACTO
    («CLEAN & CRISP», nunca «CLEAN & CRISP - JPEG» ni otro que empiece igual). None si no se ve."""
    k = _ocr_fold(want)
    x0, _y0, w, h = s.rect
    plain = lambda q: not re.search(r"[-–—…]|\.\.", q["t"])        # noqa: E731  («… - JPEG», «… - J...»: otro perfil)
    for name in sorted((b for b in boxes if _ocr_fold(b["t"]) == k and plain(b) and b["x"] > x0 + 0.06 * w),
                       key=lambda b: b["y"]):
        use = [b for b in boxes if norm(b["t"]).strip().startswith("usar para")
               and 0 < b["y"] - name["y"] < 0.12 * h and -0.04 * w < b["x"] - name["x"] < 0.10 * w]
        if use:
            return name, min(use, key=lambda b: b["y"])
    return None


def _profile_uid(want: str) -> str:
    uid = account()
    return f"{uid}|{want}" if uid else ""


def profile_seen(want: str = "") -> str:
    """El día en que RawFlow vio (o puso) el perfil en la cuenta de Imagen de ahora («2026-12-22»); "" si no consta.
    Con otra cuenta no vale: cada una tiene los suyos."""
    try:
        got = json.loads(str(core.user_settings().value("imagen_perfil_visto", "") or "{}"))
        return str(got.get(_profile_uid(want or expected_profile()), "")) if isinstance(got, dict) else ""
    except Exception:  # noqa: BLE001
        return ""


def _note_profile(want: str) -> None:
    """Apunta que la cuenta de ahora tiene ese perfil (para que «Chequeo» no tenga que abrir Imagen cada vez)."""
    try:
        uid, st = _profile_uid(want), core.user_settings()
        if not uid:
            return
        got = json.loads(str(st.value("imagen_perfil_visto", "") or "{}"))
        got = got if isinstance(got, dict) else {}
        got.pop(uid, None)
        got[uid] = time.strftime("%Y-%m-%d")
        st.setValue("imagen_perfil_visto", json.dumps(dict(list(got.items())[-20:]), ensure_ascii=False))
    except Exception:  # noqa: BLE001
        pass


def ensure_profile(log: Log, should_stop=lambda: False) -> tuple[bool, str]:
    """«Chequeo» (⚙ › Programas, 22-dic-2026): abre Imagen, mira que la cuenta tenga su perfil y lo añade si falta. No
    crea proyectos ni sube ni compra nada. «Usar para editar» vale para las dos cosas: si el perfil ya estaba, Imagen no
    añade nada (visto en su código) y se sabe seguro que está. Si Imagen estaba cerrada, se cierra al acabar."""
    want = expected_profile()
    if no_apps():
        return False, "en pruebas no se abre la app de Imagen"
    if not available():
        return False, "no encuentro la app de Imagen AI"
    mine = not _running(EXE)
    s = Screen(log, should_stop)
    try:
        with _lit(log):
            _launch(s)
            new = _welcome(_clear(s) or [])
            if new:
                log("Imagen: esta cuenta es nueva (aún sin perfiles ni proyectos).")
            if not _add_profile(s, want, check=not new):
                return False, (f"no pude poner el perfil «{want}»: añádelo a mano en Imagen (Perfiles de IA → Biblioteca "
                               "de perfiles → «Usar para editar»)")
            _PROFILE_ADDED.add((account() or "?", want))
            log(f"Imagen: el perfil no trae herramientas; RawFlow marca en cada proyecto {tools_names()}.")
            return True, f"«{want}» " + ("añadido" if new else "listo") + f" · {tools_text()}"
    except UIError as e:
        return False, str(e).rstrip(".")
    finally:
        if mine:
            close_app(EXE)


def _add_profile(s: Screen, want: str, check: bool = False) -> bool:
    """Añade a la cuenta un perfil de Talento con «Usar para editar» de la Biblioteca de perfiles (lo mismo que hace el
    usuario a mano; no cuesta nada: Imagen cobra por foto exportada, no por perfil). Nunca entra en la «Tienda de
    perfiles» (esos se compran). True si lo pulsó y Imagen abrió su proyecto nuevo con ese perfil. `check`: no se sabe
    si falta (el «Chequeo»); solo cambia lo que dice el registro."""
    try:
        s.log(f"Imagen: compruebo el perfil «{want}» en la Biblioteca de perfiles…" if check else
              f"Imagen: el perfil «{want}» no está en esta cuenta; lo busco en la Biblioteca de perfiles…")
        _clear(s)
        side = _find_sidebar(s)
        x0, y0, w, h = s.rect
        boxes = s.ocr(scale=2)
        tab = [b for b in boxes if norm(b["t"]).strip().startswith("perfiles de") and b["x"] < x0 + 0.07 * w]
        if tab:
            s.click_box(tab[0], after=1.5)
        elif side:                                        # (no se lee: está justo encima de «Proyectos»)
            s.click(side["x"] + side["w"] / 2, side["y"] - 0.074 * h)
            time.sleep(1.5)
        else:
            return False
        s.tap("Biblioteca de perfiles", timeout=10, after=2.0)
        for page in range(8):
            if s.should_stop():
                raise UIError("Cancelado.")
            for sc in (2, 1):
                card = _library_card(s, s.ocr(scale=sc), want)
                if card:
                    break
            if card:
                s.click_box(card[1], after=2.0)
                opened = ("Elige origen", "Dónde están tus fotos", "Origen de las fotos", "Nuevo proyecto")
                got = s.wait(*opened, "Echa un vistazo antes", timeout=15)
                if "echa un vistazo" in norm(got["t"]):
                    # (22-dic-2026, visto en el código de Imagen 27.10.9) la primera vez que una cuenta usa un perfil puede
                    # salir «Echa un vistazo antes de editar · Continuar · Comparar estilos», y hasta que no se pulsa
                    # «Continuar» el perfil NO se añade
                    s.log("   (Imagen propone ver una muestra antes: «Continuar»)")
                    s.tap("Continuar", exact=True, timeout=8, after=2.0)
                    s.wait(*opened, timeout=15)
                s.log(f"Imagen: perfil «{want}» " + ("comprobado: está en la cuenta." if check else "añadido a la cuenta."))
                _note_profile(want)
                return True
            (s.rueda if getattr(s, "MAC", False) else ws.scroll)(x0 + 0.5 * w, y0 + 0.6 * h, -5)
            time.sleep(1.0)
        diag(s, "imagen-perfil-no-en-biblioteca")
        return False
    except UIError as e:
        if "Cancelado" in str(e):
            raise
        s.log(f"   (no pude añadir el perfil: {e})")
        return False
    finally:
        try:
            _clear(s)                                     # (el asistente que abre «Usar para editar» no se usa)
        except UIError:
            pass


def _check_profile(s: Screen) -> bool:
    """16-dic-2026 (el usuario: «¿qué perfil estás usando?»). RawFlow no elige el perfil: pulsa «Siguiente» con el que
    Imagen tenga por defecto (hasta hoy, CLEAN & CRISP en todos los eventos). Si un día Imagen cambia el de por
    defecto, los eventos saldrían con otro estilo sin que nadie lo note: se lee y, si no es el esperado, se avisa
    (⚠ en el registro y captura en «diagnostico»). El evento sigue. True si es el esperado (o no se pudo leer)."""
    want = expected_profile()
    seen = ""
    for k in range(3):
        try:
            boxes = s.ocr(scale=2) if k != 1 else s.ocr_tiles(3)
        except UIError:
            return True
        seen = _profile_seen(boxes, want)
        if seen == "ok":
            s.log(f"Imagen: perfil {want}.")
            _note_profile(want)
            return True
        if seen:
            break
        # (20-dic-2026, prueba en vivo) Una cuenta nueva no trae perfil por defecto: «Elige un Perfil IA para
        # continuar · Elegir perfil ▾» y «Siguiente» no hace nada (el paso se paraba esperando las herramientas).
        # Se elige el de siempre en su lista.
        if any("elegir perfil" in norm(b["t"]) for b in boxes):
            if _pick_profile(s, "Elegir perfil", want):
                s.log(f"Imagen: no había perfil elegido; elijo {want}.")
                _note_profile(want)
                return True
            diag(s, "imagen-sin-perfil")
            # (20-dic-2026, «verifica que los perfiles siempre estén y si no están los creas») No está en la cuenta:
            # se añade desde «Perfiles de IA › Biblioteca de perfiles» (gratis: NO la Tienda, que cobra) y el paso
            # se repite solo con el perfil ya en la lista. Una vez por evento: si no sale, se para y se dice.
            # (21-dic-2026, revisión) una vez POR CUENTA: al agotar la prueba se entra con otra y esa también lo
            # necesita (antes, una vez por sesión de RawFlow: la segunda cuenta se quedaba sin él y el paso se paraba)
            tag = (account() or "?", want)
            if tag not in _PROFILE_ADDED and _add_profile(s, want):
                _PROFILE_ADDED.add(tag)
                raise UIError(f"Imagen no tenía el perfil «{want}» en esta cuenta: lo he añadido desde la Biblioteca "
                              "de perfiles; creo el proyecto otra vez.")
            raise UIError(f"No encuentro el perfil «{want}» en la lista de Imagen: añádelo a tu cuenta (Perfiles de IA "
                          "→ Biblioteca de perfiles → «Usar para editar») y pulsa Reintentar.")
        time.sleep(0.5)
    if seen and _pick_profile(s, "Cambiar perfil", want):      # otro perfil elegido: se pone el de siempre
        s.log(f"Imagen: tenía elegido «{seen}»; lo cambio por {want}.")
        return True
    if not seen:
        s.log(f"   (no leo el perfil de Imagen para comprobar que es {want}: sigo)")
        return True
    diag(s, "imagen-otro-perfil")
    s.log(f"⚠ Imagen tiene elegido otro perfil («{seen}»), no {want}: el evento saldrá con ese estilo. "
          f"Para cambiarlo: en Imagen, «Cambiar perfil» al crear el proyecto (o elige {want} como perfil por defecto).")
    return False


# ------------------------------------------------------------------ herramientas de IA del proyecto
# 15-dic-2026 (el usuario, con una captura del paso «Herramientas de IA»: «así debería estar», y «sí, sin suavizar
# piel»). Hasta la 5.22 RawFlow pulsaba «crear proyecto» con lo que Imagen tuviera marcado: en los registros de Imagen
# TODOS los proyectos de RawFlow (XV, bodas, «6 PEPI») salieron sin ninguna herramienta. «Suavizar la piel» no: después
# va Retouch4me con Heal, Dodge Burn y Mattifier, y la piel dos veces queda de plástico.
TOOLS_ON = {"recortar": "Composición", "enderezar": "Composición", "sujeto": "Enmascaramiento",
            "dientes": "Retoque", "fondo": "Enmascaramiento"}      # clave → la sección donde está si no se ve
TOOLS_OFF = ("piel",)
TOOL_NAMES = {"recortar": "Recortar", "enderezar": "Enderezar", "sujeto": "Máscara de sujeto",
              "piel": "Suavizar la piel", "dientes": "Blanquear los dientes", "fondo": "Máscara de fondo"}
TOOL_API = {"recortar": "crop", "enderezar": "straighten", "sujeto": "subject_mask", "piel": "smooth_skin",
            "dientes": "whiten_teeth", "fondo": "background_mask"}       # (como las llama Imagen en su registro)
TOOL_SECTIONS = ("composicion", "limpieza", "retoque", "enmascaramiento")
# Pantallas de pago que Imagen abre al marcar una herramienta que el plan no incluye (textos de su código, 27.10.9)
TOOL_PAY = ("herramientas ia a tu plan", "costo por herramienta", "saca mas provecho de imagen", "planes de precios")
_PLAN_FULL_RE = re.compile(r"tu plan incluye \d+ herramientas")       # (sale en ese paso al llegar al máximo)
_TOOLS_PAID: set = set()          # {(cuenta, herramienta)} que el plan no deja: no se vuelve a pulsar en esta sesión
_TOOL_KEYS = {"recortar": ("recort",), "enderezar": ("endere",), "sujeto": ("sujeto",), "piel": ("suaviz", "lapiel"),
              "dientes": ("dientes", "blanque"), "fondo": ("fondo",)}
TOOL_ICON_PITCH = 0.88      # el círculo de marcar de cada fila: 0,88 filas a la izquierda de «Vista previa»…
TOOL_ICON_FROM_TEXT = 5.8   # …o 5,8 filas a la derecha del nombre (medido en la captura del usuario: filas cada 52 px)


def _tool_key(t: str) -> str | None:
    n = norm(t).replace(" ", "")
    for k, keys in _TOOL_KEYS.items():
        if any(x in n for x in keys):
            return k
    return None


def _chip_x(b: dict) -> bool:
    """¿La etiqueta de arriba se leyó con su «×» al final? («Recortar X», «Suavizar la piel x»)"""
    return norm(b["t"]).rstrip()[-1:] in ("x", "×")


def _tool_layout(boxes: list[dict]):
    """Del paso «Herramientas de IA» leído: (elegidas {clave: su etiqueta de arriba}, filas {clave: caja del nombre en
    la lista}, x del círculo de marcar, cuántas dice el contador o None, cuántas «×» de etiqueta se leyeron). None si
    no se ve el paso."""
    lab = [b for b in boxes if "seleccionadas" in norm(b["t"]) and "fotos" not in norm(b["t"])]
    vista = [b for b in boxes if norm(b["t"]).replace(" ", "").startswith("vistaprevia")]
    right = vista[0]["x"] - 5 if vista else 1e9
    chosen, rows = {}, {}
    if not lab:
        # (20-dic-2026, prueba en vivo con una cuenta nueva) Sin NINGUNA herramienta marcada Imagen no pinta
        # «Herramientas seleccionadas» ni etiquetas: solo la lista («Recomendadas para Bodas») con sus ⊕. Esto se
        # tomaba por «no se ve el paso» y el proyecto se creó sin ninguna herramienta. Es «0 elegidas».
        head = [b for b in boxes if norm(b["t"]).replace(" ", "").startswith("recomendadaspara")]
        if not head and vista:                     # (22-dic-2026) …o el título de la sección abierta, a su altura
            head = [b for b in boxes if norm(b["t"]).strip() in TOOL_SECTIONS and b["x"] < vista[0]["x"]
                    and abs(b["y"] - vista[0]["y"]) < 1.5 * vista[0]["h"]]
        if not head or not vista:
            return None
        lab = dict(head[0], t="", y=head[0]["y"] - 3 * head[0]["h"])      # (la lista empieza en ese título)
        chip_zone = []
        top = head[0]["y"]
    else:
        lab = lab[0]
        top = lab["y"] + 3 * lab["h"]              # las etiquetas van junto al rótulo; la lista, más abajo
        chip_zone = [b for b in boxes if lab["y"] - 4 * lab["h"] < b["y"] < top and b["x"] > lab["x"] + lab["w"] - 4]
    #             (por arriba no: la «×» de cerrar el diálogo va en la barra de pasos, encima)
    n_x = sum(1 for b in chip_zone if _chip_x(b))     # cada etiqueta lleva su «×» (también si se leyó suelta)
    for b in sorted(boxes, key=lambda q: (q["y"], q["x"])):
        k = _tool_key(b["t"])
        if k is None:
            continue
        if b in chip_zone:
            chosen.setdefault(k, b)
        elif b["y"] >= top and b["x"] + b["w"] < right:
            rows.setdefault(k, b)
    ys = sorted(b["y"] for b in rows.values())
    gaps = sorted(y1 - y0 for y0, y1 in zip(ys, ys[1:]) if y1 - y0 > 2 * lab["h"])
    pitch = gaps[len(gaps) // 2] if gaps else 4.3 * lab["h"]
    if vista:
        icon_x = vista[0]["x"] - TOOL_ICON_PITCH * pitch
    elif rows:
        icon_x = min(b["x"] for b in rows.values()) + TOOL_ICON_FROM_TEXT * pitch
    else:
        icon_x = None
    m = re.search(r"\((\d+)\s*/\s*\d+\)", lab["t"])
    return chosen, rows, icon_x, (int(m.group(1)) if m else None), n_x


def tools_names(keys=None) -> str:
    """«Recortar, Enderezar, Máscara de sujeto…» (las que RawFlow marca, o las de `keys`)."""
    return ", ".join(TOOL_NAMES[k] for k in (TOOLS_ON if keys is None else keys))


def _tools_overlay(s: Screen, boxes: list[dict]) -> str:
    """(22-dic-2026, leído en el código de Imagen 27.10.9) Lo que Imagen pone encima del paso «Herramientas de IA», sobre
    todo recién instalada. → «quitado» (se cerró un aviso: leer otra vez) · «pago» (pide pagar por esa herramienta: Esc y
    no se insiste) · «lleno» (el plan no deja más por proyecto) · "" (nada)."""
    text = norm(" ".join(b["t"] for b in boxes))
    if any(k in text for k in TOOL_PAY):
        s.esc()                                    # (nunca se pulsa nada de esa ventana)
        time.sleep(1.0)
        return "pago"
    side = lambda name: min((b for b in boxes if norm(b["t"]).strip(" @/").startswith(name)       # noqa: E731
                             and "para" not in norm(b["t"])), key=lambda b: b["x"], default=None)
    if "muestramelo" in text or "eliminar reflejos de gafas" in text:
        # globo de novedad junto a «Retoque», encima de la lista: se va solo al abrir esa sección. («Muéstramelo» no:
        # señala una herramienta que no se usa.)
        tab, rec = side("retoque"), side("recomendadas")
        if tab and rec and tab["x"] < rec["x"] + rec["w"]:
            s.click_box(tab, after=0.8)
            s.click_box(rec, after=0.8)
            return "quitado"
    ok = [b for b in boxes if norm(b["t"]).strip(" .·•") in ("entendido", "got it")]
    if ok and ("no te convence" in text or _tool_layout(boxes) is None):
        s.click_box(ok[0], after=0.8)              # «¿No te convence?» (al quitar una) y las presentaciones
        return "quitado"
    return "lleno" if _PLAN_FULL_RE.search(text) else ""


def _put_tools(s: Screen) -> bool:
    """_set_tools y, si no quedan a la primera, otra vez desde «Recomendadas» (22-dic-2026, «no pusiste las herramientas
    que usa Clean & Crisp»): antes un aviso encima o una lectura mala bastaba para crear el proyecto sin ellas."""
    if _set_tools(s, warn=False):
        return True
    s.log("   (las herramientas no quedaron a la primera: lo intento otra vez)")
    try:
        tab = [b for b in s.ocr(scale=2) if norm(b["t"]).strip(" @/") == "recomendadas"]
    except UIError as e:
        if "Cancelado" in str(e):
            raise
        tab = []
    if tab:
        s.click_box(min(tab, key=lambda b: b["x"]), after=1.0)
    return _set_tools(s)


_TOOLS_LOG_RE = re.compile(r'(?:writeAdvancedOptionsToStore[^\n]*?advancedOptions|createProjectInServerFn[^\n]*?ai_tools)'
                           r'\\*":\{([^{}\n]*)\}')


def tools_logged(text: str) -> list[str] | None:
    """Las herramientas con las que Imagen creó el último proyecto, según su registro. None si no lo dice."""
    got = _TOOLS_LOG_RE.findall(text)
    if not got:
        return None
    return [k for k, name in TOOL_API.items() if re.search(r'"' + name + r'\\*":\s*true', got[-1])]


def tools_noted() -> dict:
    """Lo que quedó del último proyecto de RawFlow en la cuenta de ahora: {"dia": "2026-12-22", "estan": [claves]} y, ya
    bajadas sus ediciones, "fotos" y "vistas" ({clave: en cuántas fotos se ve})."""
    try:
        got = json.loads(str(core.user_settings().value("imagen_herramientas", "") or "{}")).get(account() or "", {})
        return got if isinstance(got, dict) and (isinstance(got.get("estan"), list) or "vistas" in got) else {}
    except Exception:  # noqa: BLE001
        return {}


def tools_now() -> list[str] | None:
    """(23-dic-2026) Las herramientas que Imagen tiene marcadas AHORA MISMO para el tipo de foto de los eventos, según lo que
    ella guarda en este equipo (imagen_datos; no se abre la app). None si no consta: cuenta sin estrenar aquí."""
    if no_apps():
        return None
    try:
        from rawflow import imagen, imagen_datos
        kind = str(core.user_settings().value("imagen_type", "") or imagen.DEFAULT_TYPE)
        got = imagen_datos.tools(account() or "", imagen.PHOTO_TYPES.get(kind, "WEDDING"))
    except Exception:  # noqa: BLE001
        return None
    return None if got is None else [k for k, name in TOOL_API.items() if got.get(name)]


def tools_text() -> str:
    """Para «Chequeo» (corto: su línea tiene unas 50 letras). No viven en el perfil ni en la cuenta: Imagen las guarda en el
    equipo al crear cada proyecto. Primero, lo que tiene marcado ahora; si no consta, lo del último evento."""
    n, now, got = len(TOOLS_ON), tools_now(), tools_noted()
    have = now if now is not None else got.get("estan")
    if have is None:
        return f"{n} herramientas por evento"
    lost = [k for k in TOOLS_ON if k not in have]
    if lost:
        return f"{'ahora' if now is not None else 'último evento'} sin {tools_names(lost)}"
    return f"con sus {n} herramientas"


TOOLS_FEW = {"dientes": 150}          # con menos fotos que estas, que no salga en ninguna no dice nada (dientes: han de verse)
TOOLS_FEW_REST = 20


def _tools_in_photos(log: Log, dngs: list[Path]) -> dict[str, int]:
    """(23-dic-2026) Lo que de verdad cuenta: en cuántas fotos dejó Imagen cada herramienta, leído en los DNG ya bajados. Se
    dice en el registro, se guarda para el «Chequeo» y, si una que debía estar no sale en ninguna, se avisa."""
    try:
        n, got = len(dngs), core.imagen_tools_in(dngs)
    except Exception:  # noqa: BLE001              (contar no para un evento)
        return {}
    log("Imagen: herramientas vistas en las fotos: "
        + " · ".join(f"{TOOL_NAMES[k]} {got[k]:,}" for k in TOOLS_ON) + f" (de {n:,}).")
    lost = [k for k in TOOLS_ON if not got[k] and n >= TOOLS_FEW.get(k, TOOLS_FEW_REST)]
    extra = [k for k in TOOLS_OFF if got.get(k)]
    if lost:
        log(f"⚠ Imagen no aplicó {tools_names(lost)} en ninguna de las {n:,} fotos: en su app, «Editar de nuevo» deja "
            "elegir las herramientas.")
    if extra:
        log(f"⚠ Imagen aplicó también {tools_names(extra)} en {got[extra[0]]:,} fotos (de la piel ya se encarga Retouch4me).")
    try:
        uid, st = account(), core.user_settings()
        if uid:
            old = json.loads(str(st.value("imagen_herramientas", "") or "{}"))
            old = old if isinstance(old, dict) else {}
            mine = old.pop(uid, None)
            mine = mine if isinstance(mine, dict) else {}
            old[uid] = dict(mine, dia=time.strftime("%Y-%m-%d"), fotos=n, vistas={k: v for k, v in got.items() if v})
            st.setValue("imagen_herramientas", json.dumps(dict(list(old.items())[-20:]), ensure_ascii=False))
    except Exception:  # noqa: BLE001
        pass
    return got


def _confirm_tools(s: Screen, mark, wait: float = 8.0) -> bool | None:
    """Tras «Crear proyecto»: lo que Imagen apuntó en su registro, que no depende de leer la pantalla. True si lleva las que
    debe; False (y se avisa) si no; None si su registro no lo dice."""
    if no_apps():
        return None
    got, t0 = None, time.time()
    while got is None and time.time() - t0 < wait and not s.should_stop():
        got = tools_logged(_log_since(mark))
        if got is None:
            time.sleep(0.5)
    if got is None:
        return None
    try:
        uid, st = account(), core.user_settings()
        if uid:
            old = json.loads(str(st.value("imagen_herramientas", "") or "{}"))
            old = old if isinstance(old, dict) else {}
            old.pop(uid, None)
            old[uid] = {"dia": time.strftime("%Y-%m-%d"), "estan": got}
            st.setValue("imagen_herramientas", json.dumps(dict(list(old.items())[-20:]), ensure_ascii=False))
    except Exception:  # noqa: BLE001
        pass
    lost, extra = [k for k in TOOLS_ON if k not in got], [k for k in TOOLS_OFF if k in got]
    if not lost and not extra:
        s.log(f"Imagen: su registro confirma el proyecto con {tools_names()}.")
        return True
    s.log("⚠ Imagen creó el proyecto" + (f" sin {tools_names(lost)}" if lost else "")
          + (f" con {tools_names(extra)}" if extra else "") + " (lo dice su registro): en Imagen puedes cambiarlo con "
          "«Editar de nuevo».")
    return False


def _set_tools(s: Screen, tries: int = 7, warn: bool = True) -> bool:
    """Deja marcadas TOOLS_ON y quitada TOOLS_OFF antes de «crear proyecto». Quitar: la «×» de su etiqueta (o su
    círculo); poner: el círculo de su fila (si no está en la lista, su sección de la izquierda). Se comprueba leyendo
    otra vez las etiquetas. Si no se logra, se avisa y el proyecto se crea igual (el evento no se para por esto)."""
    # (20-dic-2026, «pasó un error») Imagen 27.10.9 ya no escribe el contador «(5/10)» junto a «Herramientas
    # seleccionadas»: sin él esto nunca daba por leídas las etiquetas y avisaba «no pude dejar las herramientas» con las
    # 5 bien puestas (y, de faltar una, no la habría puesto). Sin contador vale que DOS lecturas seguidas (una entera
    # y otra por trozos) den las mismas etiquetas, todas con su «×»; y cada herramienta que se marca se comprueba al
    # momento: si su etiqueta no aparece, se deshace el clic (por si estaba puesta y era el OCR el que no la leía).
    log = s.log
    boxes: list[dict] = []
    uid = account() or "?"
    prev, failed, plan_full = None, {k for k in TOOLS_ON if (uid, k) in _TOOLS_PAID}, False
    last_add = ""
    read = lambda j: s.ocr(scale=2) if j % 2 == 0 else s.ocr_tiles(3)    # noqa: E731
    for i in range(tries):
        if s.should_stop():
            raise UIError("Cancelado.")
        boxes = read(i)
        over = _tools_overlay(s, boxes)
        if over == "pago" and last_add:
            log(f"⚠ Imagen: tu plan no incluye «{TOOL_NAMES[last_add]}» y pide pagar por ella: no la pongo.")
            _TOOLS_PAID.add((uid, last_add))
            failed.add(last_add)
        if over in ("pago", "quitado"):
            prev = None
            continue
        plan_full = over == "lleno"
        lay = _tool_layout(boxes)
        if lay is None:
            prev = None
            time.sleep(1.0)
            continue
        chosen, rows, icon_x, n, n_x = lay
        sure = n is not None
        if sure:
            if n_x != n or len(chosen) > n:
                # no se leyeron todas las etiquetas: pulsar ahora podría QUITAR una que sí está
                time.sleep(0.5)
                continue
        else:
            now = (frozenset(chosen), n_x)         # (n_x puede ser mayor: etiquetas de otras herramientas)
            if n_x < len(chosen) or now != prev:
                prev = now if n_x >= len(chosen) else None
                time.sleep(0.5)
                continue
            prev = None                            # tras tocar algo, otras dos lecturas iguales
        missing = [k for k in TOOLS_ON if k not in chosen]
        add = [k for k in missing if k not in failed and not plan_full]      # (con el plan lleno, pulsar abre la de pago)
        drop = [k for k in TOOLS_OFF if k in chosen]
        if not add and not drop:
            if missing:                            # no se pudo comprobar alguna: se avisa
                break
            log("Imagen: herramientas " + ", ".join(TOOL_NAMES[k] for k in TOOLS_ON)
                + " (sin " + ", ".join(TOOL_NAMES[k] for k in TOOLS_OFF) + ").")
            return True
        for k in drop:
            b = chosen[k]
            if _chip_x(b):
                s.click(b["x"] + b["w"] - 0.6 * b["h"], b["y"] + b["h"] / 2)
            elif k in rows and icon_x is not None:
                s.click(icon_x, rows[k]["y"] + rows[k]["h"] / 2)
            time.sleep(0.6)
        moved = False
        for k in add:
            if k in rows and icon_x is not None:
                s.click(icon_x, rows[k]["y"] + rows[k]["h"] / 2)
                last_add = k
                time.sleep(0.6)
                boxes2 = read(i)
                text2 = norm(" ".join(b["t"] for b in boxes2))
                if any(x in text2 for x in TOOL_PAY) or _PLAN_FULL_RE.search(text2):
                    break                          # (22-dic-2026) el plan no deja más: lo resuelve la vuelta siguiente
                if not sure:                       # sin contador: ¿salió su etiqueta? Si no, se deja como estaba
                    lay2 = _tool_layout(boxes2)
                    if lay2 is None or k not in lay2[0]:
                        r2 = (lay2[1].get(k) if lay2 else None) or rows[k]
                        x2 = lay2[2] if lay2 and lay2[2] is not None else icon_x
                        s.click(x2, r2["y"] + r2["h"] / 2)
                        time.sleep(0.6)
                        failed.add(k)
                        break                      # (la lista pudo moverse: se vuelve a leer antes de seguir)
            elif not moved:                       # no está en esta lista: a su sección (una por vuelta)
                sec = [b for b in boxes if norm(b["t"]).strip(" @/").startswith(norm(TOOLS_ON[k]))
                       and b["x"] < (min((r["x"] for r in rows.values()), default=1e9))]
                if sec:
                    s.click_box(sec[0], after=0.8)
                    moved = True
        time.sleep(0.6)
    # (20-dic-2026, evento de prueba de 2 fotos) Avisó «no pude dejar las herramientas» con las 5 puestas y bien a la
    # vista: una lectura torcida del OCR a mitad del proceso. Antes de avisar, una última mirada a ×3 (la lectura que
    # da las cajas en su sitio): si están las cinco y no «Suavizar la piel», está bien.
    for sc in (3, 2):
        try:
            lay = _tool_layout(s.ocr(scale=sc))
        except UIError as e:
            if "Cancelado" in str(e):
                raise
            lay = None
        if lay and all(k in lay[0] for k in TOOLS_ON) and not any(k in lay[0] for k in TOOLS_OFF):
            log("Imagen: herramientas " + ", ".join(TOOL_NAMES[k] for k in TOOLS_ON)
                + " (sin " + ", ".join(TOOL_NAMES[k] for k in TOOLS_OFF) + ").")
            return True
    if not warn:
        return False
    if plan_full:
        log("⚠ Imagen: tu plan no deja poner más herramientas en un proyecto.")
    diag(s, "imagen-herramientas", boxes)
    log("⚠ Imagen: no pude dejar las herramientas de IA como deben ("
        + ", ".join(TOOL_NAMES[k] for k in TOOLS_ON) + "; sin " + ", ".join(TOOL_NAMES[k] for k in TOOLS_OFF)
        + "): el proyecto se crea con las que hay.")
    return False


CREAR_OTRA_VEZ = 8.0       # segundos con el asistente aún delante antes de volver a pulsar «Crear proyecto»


def _creado(s: Screen, mark) -> None:
    """(1-ene-2027, al azar) ¿Entró el clic en «Crear proyecto»? Si se perdía, el proyecto quedaba apuntado sin existir: «No encuentro el proyecto» en cada
    intento y el evento, sin salida. Entró si lo dice el registro de Imagen o si en dos lecturas seguidas ya no está el asistente. Se pulsa otra vez SOLO si sigue
    ahí pasado un rato (dos proyectos serían dos pagos). Si no hay manera, UIError: no existe, y quien llama quita la marca."""
    t0, k, libres, vuelta = time.time(), 0, 0, 0
    while True:
        if s.should_stop():
            raise UIError("Cancelado.")
        apuntado = _log_since(mark)
        if any(q in apuntado for q in CREADO):
            return
        boxes = s.ocr_tiles(3) if vuelta % 2 else s.ocr(scale=2)
        vuelta += 1
        if not _in_wizard(boxes) and _tool_layout(boxes) is None and not any(norm(b["t"]).strip().startswith(("crear proyecto", "atras")) for b in boxes):
            libres += 1
            if libres >= 2:
                return
        else:
            libres = 0
            crear = [b for b in boxes if norm(b["t"]).strip().startswith("crear")]
            pasado = time.time() - t0
            if (pasado > CREAR_OTRA_VEZ and k >= 3) or pasado > 4 * CREAR_OTRA_VEZ:
                diag(s, "no-crea-proyecto", boxes)
                raise UIError("Imagen no hace caso a «Crear proyecto»: no se ha creado ni subido nada.")
            if pasado > CREAR_OTRA_VEZ and crear:
                k += 1
                s.log(f"   («Crear proyecto» no entró: lo pulso otra vez, {k + 1} de 4)")
                s.click_box(max(crear, key=lambda b: b["y"]), after=1.0)
                t0 = time.time()
        time.sleep(0.4)


def _create_project(s: Screen, dng_dir: Path, project: str, photo_type: str, pfile: Path) -> str:
    log = s.log
    log(f"Imagen: creando el proyecto «{project}»…")
    for _attempt in range(3):
        # (20-dic-2026, prueba en vivo con una cuenta nueva) Sin ningún proyecto, Imagen no pinta la lista: sale
        # «Empieza con un proyecto» con el botón «+ Nuevo proyecto» en el CENTRO, no arriba a la derecha, y el paso
        # fallaba con «No apareció "Nuevo proyecto"».
        try:
            empty = bool(s.find("Empieza con un proyecto", boxes=s.ocr()))
        except UIError:
            empty = False
        s.tap("Nuevo proyecto", timeout=15, region=(0.3, 0.3, 0.7, 0.8) if empty else (0.6, 0.03, 1, 0.14))
        try:
            s.wait("Elige origen", "Dónde están tus fotos", timeout=10)
            break
        except UIError as e:
            if "Cancelado" in str(e):
                raise
            if not _close_wizard(s):                     # (1-ene-2027) uno de un intento anterior, que tapa el botón: Esc no lo cierra
                s.esc()
            time.sleep(3)
    else:
        raise UIError("No se abrió «Nuevo proyecto» en Imagen.")
    antes = _log_mark()
    for k in range(3):                                    # (1-ene-2027, al azar: si el clic en «Carpeta» se perdía, «Explorar» no salía nunca)
        s.tap("Carpeta", exact=True, timeout=20)
        try:
            s.tap("Explorar", timeout=20 if k == 2 else 7, pick=-1, after=1.5)     # el del diálogo (no «Explorar la tienda»)
            break
        except UIError as e:
            if "Cancelado" in str(e) or k == 2:
                raise
    _pick_folder(s, dng_dir)
    s.front(force=True)
    name_box = s.wait("Nombra tu proyecto", timeout=90)
    otra = otra_carpeta(_log_since(antes), dng_dir)                       # (1-ene-2027) lo que apuntó Imagen, no lo que se lee; aún no se ha subido nada
    if otra:
        diag(s, "otra-carpeta")
        s.esc()
        raise UIError(f"Imagen abrió «{otra}», que no es la carpeta de este evento: no subo nada.")
    got = [b for b in s.ocr() if norm(b["t"]).startswith("total de fotos")]
    n_dng = len(list(dng_dir.glob("*.dng")))
    m = re.search(r"(\d+)", got[0]["t"]) if got else None
    if m and int(m.group(1)) != n_dng:
        s.esc()
        raise UIError(f"Imagen ve {m.group(1)} fotos en la carpeta y hay {n_dng} DNG: no se crea el proyecto.")
    _type_name(s, name_box, dng_dir, project)
    for n in range(2, 8):                                 # si Imagen dice que el nombre ya existe: «… n2», «… n3»
        if not (s.find("ya existe") or s.find("already exists") or s.find("nombre en uso")):
            break
        project = f"{re.sub(r' (?:#|n)[0-9]+$', '', project)} n{n}"
        log(f"Imagen: ese nombre ya existe, uso «{project}».")
        s.keys("ctrl+a")
        s.type(project)
        time.sleep(0.8)
    _remember(project)
    pfile.write_text(project, encoding="utf-8")          # si se corta aquí, el reintento lo busca antes de crear otro
    try:
        s.tap(photo_type, exact=True, timeout=10)
        _name_still_there(s, name_box, project)               # Imagen pudo pisarlo después de comprobarlo
        _next_to(s, ("Perfil IA", "Selección con IA"), ("Nombra tu proyecto",), repite=lambda: s.tap(photo_type, exact=True, timeout=10))      # «Siguiente»
        _check_profile(s)                                     # (16-dic-2026) ¿el perfil de siempre?
        # Imagen 27.10 (4-dic-2026) llama a este paso «Herramientas de IA», con el título partido en dos líneas
        # («Herramientas» / «IA»): con los textos viejos el paso 4 se paraba siempre aquí. «Herramientas de IA» no
        # sirve de señal (sale en la barra de pasos desde el principio); «Recomendadas» solo está en este paso.
        # (1-ene-2027, al azar: este «Siguiente» se daba una sola vez, y si se perdía se iba el intento entero. «Cambiar/Elegir perfil» solo está en la página
        # del perfil: sin leerlo no se repite, que en la de las herramientas ese sitio es el de «Crear proyecto».)
        _next_to(s, ("Herramientas seleccionadas", "Herramientas IA", "Recomendadas"), ("Cambiar perfil", "Elegir perfil"))
        _put_tools(s)                                         # (15-dic-2026) las herramientas que quiere el usuario
        mark = _log_mark()
        # el botón a veces se lee partido («crear» · «royecto»): si no sale entero, vale «crear» (el de más abajo)
        s.tap("crear proyecto", "crear", timeout=10, pick=-1, after=2.5)
        _creado(s, mark)
    except UIError:
        # No se llegó a pulsar «Crear proyecto»: ese proyecto NO existe. Sin borrar la marca, cada reintento lo
        # buscaba en la lista, no lo encontraba y el evento se quedaba sin salida hasta borrar el archivo a mano.
        pfile.unlink(missing_ok=True)
        _forget(project)
        raise
    pfile.write_text(project, encoding="utf-8")
    _confirm_tools(s, mark)                                   # (22-dic-2026) ¿con qué herramientas se creó de verdad?
    log(f"Imagen: subiendo y editando «{project}»…")
    return project


# ------------------------------------------------------------------ esperar la edición


def _wait_ready(s: Screen, dng_dir: Path, project: str, wait_minutes: int) -> None:
    log = s.log
    dngs = list(dng_dir.glob("*.dng"))
    n_dng = len(dngs)
    total = sum(p.stat().st_size for p in dngs) or 1
    up0 = edit_t0 = None
    t0, last, lost, said = time.time(), "", 0, ""
    scale, cards, mute, dentro, ciego = 1, 0, 0, 0, 0
    while True:
        if s.should_stop():
            raise UIError("Cancelado.")
        if time.time() - t0 > wait_minutes * 60:
            raise UIError("Imagen tardó demasiado en editar. Revisa el proyecto en la app.")
        # (31-dic-2026) la fila tal como la da Imagen; y si no se deja, leyendo la pantalla, como siempre
        directa = imagen_directo.fila(project)
        if directa is not None:
            row, st, got, btn, lost, mute = None, directa.estado, directa.fotos, "", 0, 0
        else:
            _close_uploads(s)
        boxes = s.ocr(scale=scale) if directa is None else []
        # (23-dic-2026, «Boda - 12 dic 2026»: terminó de editar a las 00:33 y RawFlow siguió esperando hasta la 01:46) El
        # PRIMER proyecto de una cuenta nueva sale en TARJETAS: _open_projects miró la vista cuando aún no había ninguno.
        # En una tarjeta el estado va debajo del nombre, no en su columna, y no se leía nunca: se pasa a la lista aquí.
        if directa is None and cards < 3 and _is_grid(s, boxes):
            cards += 1
            _list_view(s, boxes)
            continue
        if directa is None:
            row = _row(s, project, boxes)
        if row is None and directa is None:
            # 9-dic-2026 (evento real, 2 veces): a tamaño normal el OCR lee «XV años» como «W años»; ampliada ×2, bien.
            # _find_row ya alternaba tamaños (por eso «retomo el proyecto» salía), pero aquí solo se leía a ×1 y el
            # proyecto «se perdía» 40 veces aunque Imagen lo tenía «Lista para revisión». Se prueba el otro tamaño y
            # se sigue con el que lo encuentra.
            other = 2 if scale == 1 else 1
            b2 = s.ocr(scale=other)
            r2 = _row(s, project, b2)
            if r2 is not None:
                scale, boxes, row = other, b2, r2
        if row is None and directa is None and dentro < 3 and (_sal_del_proyecto(s, boxes) or _sal_del_proyecto(s, b2)):
            dentro += 1
            continue
        if row is None and directa is None:
            lost += 1
            if lost == 8:                                  # ¿se salió de la lista? volver a ella
                _open_projects(s)
            if lost > 40:
                diag(s, "sin-proyecto-en-lista", boxes)
                raise UIError(f"No encuentro el proyecto «{project}» en la lista de Imagen.")
            time.sleep(1.5)
            continue
        dentro = 0
        if directa is None:
            lost = 0
            st, got, buttons = _row_parts(s, row, boxes)
            btn = norm(" ".join(b["t"] for b in buttons))
        nst = norm(st)
        # El proyecto se ve pero no dice nada (otra vista, algo encima…): se vuelve a abrir la lista al minuto, y luego
        # cada vez más espaciado. Antes se esperaba callado hasta los 90 minutos.
        mute = 0 if nst.strip() or btn.strip() else mute + 1
        if mute in (15, 60, 240):
            log("   (Imagen: el proyecto sale pero su estado no se lee: vuelvo a abrir la lista)")
            diag(s, "proyecto-sin-estado", boxes)
            _open_projects(s)
            continue
        m = re.search(r"(\d{1,3})\s*%", st)
        if "subiendo" in nst and m:
            pct = min(100, int(m.group(1))) / 100
            now = time.time()
            up0 = up0 or (now, pct)
            dt, dp = now - up0[0], pct - up0[1]
            speed = dp * total / dt if dt > 0.5 and dp > 0 else 0
            left = (1 - pct) * total / speed if speed else 0
            # (14-dic-2026, «pule los datos reales») Imagen da el % entero: entre uno y otro la velocidad calculada
            # bajaba y al saltar subía («quedan 3:11 · 3:18 · 3:13 · 3:03 · 3:09»): ahora baja parejo
            if left:
                from rawflow.timing import Countdown
                left = _UP_LEFT.setdefault(up0[0], Countdown()).update(left, now) or left
            _prog(0.02 + 0.30 * pct)
            # (23-dic-2026) la velocidad, solo cuando ya se ha medido (con pocas fotos decía «100%  ·  0.0 MB/s»)
            vel, queda = f"{speed / 1e6:.1f} MB/s  ·  " if speed else "", f"  ·  quedan {_mmss(left)}" if left else ""
            log(f"Subiendo a Imagen: {int(pct * 100)}%" + ("  ·  " + vel[:-5] if vel else "") + queda)
            live.set("subida", f"{vel}{int(pct * 100)} %{queda}")
        elif any(k in nst for k in ("edicion", "editando", "procesando")):
            if up0 and not edit_t0 and up0[1] < 0.9:      # subida vista de principio a fin: su velocidad real
                from rawflow.timing import record
                record("subida", n_dng, int((1 - up0[1]) * total), time.time() - up0[0])
            edit_t0 = edit_t0 or time.time()
            el = time.time() - edit_t0
            # (9-dic-2026) lo que tarda la nube, MEDIDO (timing «nube»: ~1,5 min + 0,18 s/foto); antes se suponían
            # 6 s/foto (233 fotos → 23 min, y fueron ~2): la barra casi no se movía y «faltan» salía de más
            from rawflow.timing import model
            f_n, spp_n, _k = model("nube")
            expect = max(30.0, f_n + spp_n * n_dng)
            _prog(0.32 + 0.43 * min(0.97, max(el / expect, (directa.avance or 0) if directa is not None else 0)))
            quedan = directa.falta_min() if directa is not None else None      # (lo dice Imagen: vale más que lo que suele tardar)
            if int(el) % 15 < 3:
                log(f"Imagen editando en la nube · {_mmss(el)}")
            live.set("subida", "")
            live.set("imagen", f"editando en la nube  ·  {_mmss(el)}" + (f"  ·  Imagen dice que falta{'n' if quedan > 1 else ''} {quedan} min" if quedan else "  ·  casi está" if "casi list" in nst else
                                                                       f"  ·  suele tardar {_mmss(expect)}" if el < expect else "  ·  tarda más de lo normal"))
        elif st != last:
            # (14-dic-2026, evento real: «Imagen: Subiendo fotos» 12 veces, unas con «S» y otras con «s») lo leído
            # cambia en cosas que no dicen nada (mayúsculas, espacios, un % que a veces se lee): solo si dice OTRA cosa
            dice = re.sub(r"\d+\s*%|[\s•.]+", "", norm(st))
            if dice != said:
                log(f"   Imagen: {st.strip(' •') or '…'}")
                said = dice
        last = st
        if any(k in nst for k in ("fallid", "error", "failed")):      # Imagen no pudo con el proyecto: no esperar
            (dng_dir / ".rawflow_imagen_proyecto").unlink(missing_ok=True)
            raise UIError(f"Imagen marcó el proyecto «{project}» como fallido: se crea otro al reintentar.")
        # (31-dic-2026) el botón «Revisa ediciones» ya no dice que acabó: está desde que empieza la subida. Solo vale el estado; y si no hay manera de leerlo, al rato
        ciego = ciego + 1 if "ediciones" in btn and not nst.strip() else 0
        if lista_para_bajar(st) or ciego >= SIN_ESTADO:
            if _le_faltan(s, project, got, n_dng):         # ANTES de descargar (que es lo que cobra)
                (dng_dir / ".rawflow_imagen_proyecto").unlink(missing_ok=True)
                raise UIError(f"Imagen solo recibió {got} de {n_dng} fotos en «{project}»: "
                              "se crea un proyecto nuevo con todas.")
            if edit_t0:                                     # nube vista de principio a fin: lo que tardó de verdad
                from rawflow.timing import record
                record("nube", n_dng, 0, time.time() - edit_t0)
            return
        time.sleep(1.5 if up0 and not edit_t0 else 3)


# ------------------------------------------------------------------ descargar las ediciones (COBRA)
def _log_file() -> Path | None:
    try:
        logs = sorted(LOGS.glob("renderer*.log"), key=lambda p: p.stat().st_mtime)
    except OSError:
        return None
    return logs[-1] if logs else None


def _log_mark():
    p = _log_file()
    try:
        return (p, p.stat().st_size) if p else (None, 0)
    except OSError:
        return (None, 0)


def _same_dir(a: str, b: str) -> bool:
    k = lambda t: unicodedata.normalize("NFC", os.path.normcase(os.path.normpath(t.replace("/", "\\"))).rstrip("\\"))      # noqa: E731  (el Mac separa los acentos)
    return k(a) == k(b)


def _log_since(mark) -> str:
    """Lo que el registro de Imagen escribió después de `mark` (también si cambió de archivo a medianoche)."""
    p0, size0 = mark
    p = _log_file()
    chunks = []
    for f, start in ((p0, size0), (p, 0)) if p0 and p and p != p0 else ((p or p0, size0 if p == p0 else 0),):
        if not f:
            continue
        try:
            with open(f, "rb") as h:
                h.seek(start)
                chunks.append(h.read().decode("utf-8", "replace"))
        except OSError:
            pass
    return "\n".join(chunks)


DL_STARTED = ("bypass_download_requested", "download_clicked", "edit_download_directory_xmp_started", "unified_download_started",
              "unified_xmp_download_started")          # (los dos últimos, desde el 31-dic-2026)


def download_started(mark) -> bool:
    """¿Imagen EMPEZÓ la descarga después de `mark`? En las descargas buenas (7 y 8-dic-2026) su registro lo apunta
    en menos de 1 s tras el clic en «Descargar ediciones»."""
    text = _log_since(mark)
    return any(k in text for k in DL_STARTED)


def download_result(mark, dng_dir: Path):
    """Cómo terminó (según el registro de Imagen) la descarga de ediciones a `dng_dir` pedida después de `mark`:
    (estado, correctas, total, código de error), p. ej. ("FAILURE", 0, 120, "DOWNLOAD_XMP_ERROR"). None = aún nada."""
    res = None
    for line in _log_since(mark).splitlines():
        fin = fin_de_descarga(line)
        if fin is not None and _same_dir(fin[0], str(dng_dir)):
            res = fin[1:]
    return res


# (18-dic-2026, «sigue puliendo y prevenir errores») Con la prueba de Imagen agotada, Imagen abre el diálogo de
# descarga, calcula el precio («export_price_estimate» con "exceeds_trial":true) y al pulsar no baja nada
# («unified_download_blocked_by_trial»; hoy, en un proyecto de 1.044 fotos con 0 de 2.000 de prueba). RawFlow lo
# tomaba por «el clic no entró»: volvía a pulsar, reabría el diálogo y reintentaba el paso 4 veces, minutos para nada.
# Ahora lo lee en el registro de Imagen y para al momento con el motivo (y sin reintentos: ver pipeline, «fatal»).
TRIAL_BLOCK = ("unified_download_blocked_by_trial", "bypass_download_blocked_by_trial")
TRIAL_CHECK = 4.0                                      # s que se espera el precio de Imagen tras abrir el diálogo
TRIAL_ERR = "Imagen no deja descargar las ediciones"


def trial_block(mark) -> str | None:
    """Si Imagen bloqueó (o va a bloquear) la descarga por la prueba agotada después de `mark`: el aviso para el
    evento; si no, None."""
    for line in reversed(_log_since(mark).splitlines()):
        if any(k in line for k in TRIAL_BLOCK) or ("export_price_estimate" in line and '"exceeds_trial":true' in line):
            q = re.search(r'"photos_left_before_export":(-?\d+)', line)
            t = re.search(r'"photos_for_trial":(\d+)', line)
            n = re.search(r'"(?:images|deliverable|billable)":(\d+)', line)
            mil = lambda v: f"{int(v):,}"                      # noqa: E731
            quedan = (f"quedan {mil(max(0, int(q.group(1))))}" + (f" de {mil(t.group(1))}" if t else "")
                      + " fotos de prueba") if q else "la prueba se agotó"
            pide = f" y este proyecto tiene {mil(n.group(1))}" if n else ""
            return (f"{TRIAL_ERR}: {quedan}{pide}. Activa un plan en la app de Imagen y pulsa Reintentar, o usa "
                    "«Editar con RawFlow» (⚙) para este evento")
    return None


ORIGIN = ("Origen de las fotos", "Elige una carpeta")       # el diálogo de «de dónde son las fotos», no el de bajar
ORIGIN_ERR = "Imagen pidió el origen de las fotos"


def _open_download_dialog(s: Screen, dng_dir: Path, project: str) -> None:
    """Lista de proyectos → «Revisar Ediciones» del proyecto → diálogo «Descargar ediciones» (comprobando que
    descarga en la carpeta de este evento)."""
    _close_uploads(s)
    row, boxes = _find_row(s, project)
    if not row:
        raise UIError(f"No encuentro el proyecto «{project}» en Imagen.")
    rev: list[dict] = []
    directa = imagen_directo.fila(project)               # (31-dic-2026) el botón de su fila, por su nombre: ni leer blanco sobre rojo ni pulsarlo «por su sitio»
    if directa is not None and directa.boton is not None and "revis" in norm(directa.boton.nombre) and lista_para_bajar(directa.estado):
        x, y, an, al = directa.boton.rect
        rev = [{"t": directa.boton.nombre, "x": x + an * 0.3, "y": y + al / 2 - 7, "w": an * 0.4, "h": 14}]
    # (20-dic-2026: en los tres eventos del día las 6 lecturas fallaron y se acabó pulsando por su sitio: 5 s perdidos
    # cada vez. Con dos basta: si la fila dice que está lista, el botón está en su columna.)
    for k in range(0 if rev else 2):          # el botón es blanco sobre rojo: a tamaño real el OCR a veces no lo lee (25-nov-2026)
        if k:
            time.sleep(0.8)
            row, boxes = _find_row(s, project, tries=2)
            if not row:
                continue
        _st, _n, buttons = _row_parts(s, row, boxes)
        rev = [b for b in buttons if "revisa" in norm(b["t"]) or "ediciones" in norm(b["t"])]   # a veces «evisar…»;
        # (dic-2026 el botón dice «Revisa en Adobe» y abre lo mismo: el diálogo de descarga)
        if rev:
            break
        # (20-dic-2026, MEJORAS-400 nº 202) si la fila ya dice que está lista, el botón está en su columna: se pulsa
        # por su sitio A LA PRIMERA (antes se esperaba 0,8 s y se releía la lista entera, que casi nunca lo leía)
        head = [b for b in boxes if norm(b["t"]).strip() in ("siguiente paso", "seguiente paso", "next step")
                and s.inside(b, (0.6, 0.08, 1, 0.2))]
        if head and lista_para_bajar(_st):
            s.log("   («Revisar Ediciones» no se lee: lo pulso por su sitio en la fila)")
            rev = [{"t": "Revisar Ediciones", "x": head[0]["x"], "y": row["y"], "w": 0.058 * s.rect[2], "h": row["h"]}]
            break
    if not rev and row:
        # 25-nov-2026: 6 lecturas seguidas sin leer el botón (blanco sobre rojo), con el proyecto «Lista para reseña»
        # y el botón en pantalla: un intento entero perdido. Si la fila dice que está lista, el botón está en su
        # columna («Siguiente paso»), a la altura de la fila: se pulsa por su sitio. Lo siguiente (el diálogo de
        # descarga) se comprueba igual, así que un clic en falso no pasa de ahí.
        st, _n, _b = _row_parts(s, row, boxes)
        head = [b for b in boxes if norm(b["t"]).strip() in ("siguiente paso", "seguiente paso", "next step")
                and s.inside(b, (0.6, 0.08, 1, 0.2))]
        if head and lista_para_bajar(st):
            s.log("   («Revisar Ediciones» no se lee: lo pulso por su sitio en la fila)")
            rev = [{"t": "Revisar Ediciones", "x": head[0]["x"], "y": row["y"], "w": 0.058 * s.rect[2], "h": row["h"]}]
    if not rev:
        diag(s, "sin-revisar-ediciones", boxes)
        raise UIError(f"El proyecto «{project}» aún no ofrece «Revisar Ediciones».")
    s.click_box(rev[0], after=1.2)
    elegida = [0]

    def menu(leido) -> bool:                              # (31-dic-2026) «Revisa ediciones ▾» puede abrir un menú: ver opcion_adobe
        if elegida[0] >= 3:
            return False
        if imagen_directo.en_adobe():
            elegida[0] += 1
            s.log("   (Imagen pregunta dónde revisar: elijo «Revisa en Adobe», la descarga de siempre)")
            time.sleep(1.0)
            return True
        op = opcion_adobe(leido, rev[0])
        if op is None:
            return False
        elegida[0] += 1
        s.log("   (Imagen pregunta dónde revisar: elijo «Revisa en Adobe», la descarga de siempre)")
        s.click_box(op, after=1.0)
        return True
    s.de_paso = menu
    try:
        _espera_descarga(s, project)
    finally:
        s.de_paso = None
    boxes = s.ocr()
    ajena = ruta_ajena(boxes, dng_dir)
    if ajena:
        s.esc()
        raise UIError(f"Imagen quiere descargar en otra carpeta ({ajena}), no en «{core.event_of_dngs(dng_dir).name}».")


def _espera_descarga(s: Screen, project: str) -> None:
    """Pulsado «Revisa ediciones»: espera al diálogo de descarga, pasando por la vista previa si sale."""
    # (20-dic-2026, evento de prueba de 2 fotos: 6 reaperturas y el paso 4 parado con la vista previa ABIERTA) El botón
    # «Descargar todas las ediciones» (blanco sobre rojo) se leía cortado («…las edicione») o no se leía: se esperaba
    # un rótulo que no iba a salir. La vista previa se reconoce también por lo suyo que sí se lee, y el botón se
    # pulsa por su color (el rojo de abajo a la derecha, junto a «Prueba otro Perfil»).
    b = s.wait("Descargar todas", "Tus fotos siguen", "Descargar ediciones", "Esto es lo que te espera",
               "Prueba otro Perfil", "No volver a mostrar", *ORIGIN, timeout=20)
    if any(norm(o) in norm(b["t"]) for o in ORIGIN):
        # (17-dic-2026, «XV años - 13 dic 2026») «Revisa en Adobe» abrió «Origen de las fotos» («¿Dónde están tus
        # fotos?», Lightroom / Carpeta) en vez de la descarga. Reabrir la lista no lo arreglaba (3 vueltas y 2
        # descargas fallidas: 3 min perdidos); con Imagen reiniciada, la descarga salió a la primera.
        diag(s, "origen-de-las-fotos")
        s.esc()
        raise UIError(f"{ORIGIN_ERR} de «{project}» en vez de la descarga: reinicio Imagen.")
    nb = norm(b["t"])
    if any(k in nb for k in ("todas", "esto es", "prueba otro", "no volver a")):
        _tap_download_all(s, b)
        try:
            s.wait("Tus fotos siguen", "Descargar ediciones", timeout=12)
        except UIError as e:
            if "Cancelado" in str(e):
                raise
            _tap_download_all(s, None)                    # el clic no entró: otra vez, releyendo
            s.wait("Tus fotos siguen", "Descargar ediciones", timeout=20)


def _tap_download_all(s: Screen, seen: dict | None) -> None:
    """En la vista previa («Esto es lo que te espera»): pulsa «Descargar todas las ediciones». Abre el diálogo de
    descarga (no descarga ni cobra todavía)."""
    boxes = s.ocr(scale=2)
    todas = [q for q in boxes if "descargar todas" in norm(q["t"])]
    otro = [q for q in boxes if "prueba otro" in norm(q["t"])]
    if todas:
        q = max(todas, key=lambda z: z["y"])
        gx, gy = q["x"] + q["w"] / 2, q["y"] + q["h"] / 2
    elif otro:                                            # el rojo está justo a su derecha, en la misma fila
        q = max(otro, key=lambda z: z["y"])
        gx, gy = q["x"] + q["w"] + 0.10 * s.rect[2], q["y"] + q["h"] / 2
    elif seen is not None and "todas" in norm(seen["t"]):
        q = seen
        gx, gy = q["x"] + q["w"] / 2, q["y"] + q["h"] / 2
    else:
        nov = [q for q in boxes if "no volver a mostrar" in norm(q["t"])]
        if not nov:
            raise UIError("No encuentro «Descargar todas las ediciones» en la vista previa de Imagen.")
        q = max(nov, key=lambda z: z["y"])
        gx, gy = q["x"] + 0.33 * s.rect[2], q["y"] + q["h"] / 2
    if not _click_red(s, gx, gy, fresh=True):             # (nº 201: acaba de leerla a ×2)
        s.click(gx, gy)
    time.sleep(1.2)


def _download_button(s: Screen, boxes) -> dict | None:
    """El BOTÓN rojo «Descargar ediciones» del diálogo de descarga (None si el diálogo no está abierto).
    25-nov-2026 (visto en vivo, descarga que nunca arrancaba): el OCR lee el botón (blanco sobre rojo) a trozos,
    «Desca» + «ar ediciones»; lo único que leía entero era el TÍTULO del diálogo, que se llama igual, y el clic iba
    al título. El botón es lo que queda ABAJO del todo, bajo «Explorar»; si ni a trozos se lee, se pulsa por su sitio
    (misma distancia bajo «Explorar» que el título tiene encima, ×1,5). (31-dic-2026, al azar) Imagen alargó ese diálogo con «Ediciones y calificaciones /
    Solo ediciones»: sin leer el botón, se pulsaba «Solo ediciones», y el sitio calculado ya no era. Primero, el botón por su nombre, sin leer nada."""
    c = imagen_directo.boton("Descargar ediciones", "Download edits")
    if c is not None:
        x, y, an, al = c.rect
        return {"t": "Descargar ediciones", "x": x + an * 0.3, "y": y + al / 2 - 7, "w": an * 0.4, "h": 14}
    ex = [b for b in boxes if norm(b["t"]).strip() == "explorar"]
    if not ex or not any("tus fotos siguen" in norm(b["t"]) for b in boxes):
        return None
    e = min(ex, key=lambda b: b["y"])
    low = [b for b in boxes if b["y"] > e["y"] + 3 * e["h"] and len(b["t"].strip()) <= 24 and e["x"] - 40 * e["h"] < b["x"] < e["x"] + e["w"] + 2 * e["h"]      # dentro del diálogo, no la lista de detrás
           and (norm(b["t"]).strip().startswith("desca") or "ediciones" in norm(b["t"])) and not any(k in norm(b["t"]) for k in ("solo", "calificac", "opciones", "reemplaz"))]
    if low:
        y = max(b["y"] for b in low)
        line = [b for b in low if abs(b["y"] - y) < 0.8 * b["h"]]
        x0, x1 = min(b["x"] for b in line), max(b["x"] + b["w"] for b in line)
        return {"t": "Descargar ediciones", "x": x0, "y": y, "w": x1 - x0, "h": line[0]["h"]}
    title = [b for b in boxes if norm(b["t"]).strip() == "descargar ediciones" and b["y"] < e["y"] - 2 * e["h"]]
    if not title:
        return None
    d = e["y"] - min(b["y"] for b in title)
    largo = any(k in norm(b["t"]) for b in boxes for k in ("opciones de descarga", "calificaciones"))      # (el de ahora, medido: 2,63; el de antes, 1,51)
    cx, cy = e["x"] + e["w"] / 2 - (0.66 if largo else 0.56) * d, e["y"] + e["h"] / 2 + (2.63 if largo else 1.51) * d
    return {"t": "Descargar ediciones", "x": cx - 2 * e["h"], "y": cy - e["h"] / 2, "w": 4 * e["h"], "h": e["h"]}


def _report_real(dngs: list[Path], since: float = 0.0, base: int = 0) -> int:
    """(9-dic-2026, evento real «XV años»: la pantalla decía «145 / 233» con 0 DNG editados) Cuántos DNG llevan YA la
    edición de Imagen, contados uno a uno (233 DNG: 0,01 s). La pantalla de proceso enseña esta cuenta, no una sacada
    del % del paso; y lo que queda, del RITMO real (`base` editados al pulsar, a la hora `since`)."""
    n = len(dngs)
    done = n - len(core.without_imagen(dngs))
    left = ""
    el = time.time() - since if since else 0.0
    if since and done > base and done < n and el > 2:
        left = f"  ·  quedan {_mmss((n - done) * el / (done - base))}"
    live.set("imagen", f"descargando las ediciones: {done} de {n} fotos{left}")
    _prog(0.78 + 0.2 * done / max(1, n))
    return done


def _await_download(s: Screen, dng_dir: Path, mark, dngs: list[Path]):
    """Espera a que Imagen termine de bajar las ediciones (su registro dice al momento si fue bien o mal). Si
    pregunta dónde revisar, se elige «Bridge (Adobe Camera Raw)»."""
    t0, t_ok, asked = time.time(), None, False
    limit = max(300, 2 * len(dngs))
    res = None
    t_tap, taps, looks = time.time(), 0, 0
    # 26-nov-2026 (revisión): «nada bajado aún» se medía como «ningún DNG lleva ediciones»; en el 2.º intento (o si
    # algunos DNG ya las traían) eso nunca era cierto y el botón no se volvía a pulsar jamás. Ahora se compara con
    # cuántos faltaban AL EMPEZAR (n0): si siguen faltando los mismos, la descarga no ha empezado.
    n0 = len(core.without_imagen(dngs))
    # 9-dic-2026 (evento real «XV años»): el clic en «Descargar ediciones» no entró y el diálogo se CERRÓ sin descargar
    # (Imagen no apuntó «download_clicked»). Como el botón ya no estaba, no se volvía a pulsar y RawFlow esperó el
    # límite entero (~8 min) para nada. Ahora el registro de Imagen dice en segundos si la descarga empezó: si no,
    # a los START_CHECK s se vuelve a pulsar (botón aún ahí) o, sin diálogo, se reabre (NO_ARRANCA → otro intento).
    knows = mark[0] is not None and Path(mark[0]).is_file()   # sin registro de Imagen: como antes (solo por el botón)
    started, gone = False, 0
    while time.time() - t0 < limit:
        if s.should_stop():
            raise UIError("Cancelado.")
        done = _report_real(dngs, t0, len(dngs) - n0)
        res = download_result(mark, dng_dir) if mark[0] else None
        if knows and res is None:                          # (18-dic-2026) pulsado, pero la prueba de Imagen se agotó
            blk = trial_block(mark)
            if blk:
                diag(s, "prueba-agotada")
                s.esc()
                raise UIError(blk + ".")
        started = started or res is not None or len(dngs) - done < n0 or (knows and download_started(mark))
        # 25-nov-2026: el clic en «Descargar ediciones» no entró (otra ventana se puso delante), el diálogo siguió
        # abierto y RawFlow esperó 20 min una descarga que no había empezado. Si a los RETAP_AFTER s el botón sigue
        # ahí y ningún DNG lleva ediciones, se vuelve a pulsar (el diálogo se cierra en cuanto la descarga empieza).
        if res is None and not started and time.time() - t_tap > (START_CHECK if knows else RETAP_AFTER):
            t_tap = time.time()
            # (una lectura a tamaño real y la siguiente ×2: contaba las PULSACIONES, y si el botón no se leía la
            # escala no cambiaba nunca — 26-nov-2026)
            btn = _download_button(s, s.ocr(scale=2 if looks % 2 else 1))
            looks += 1
            if not btn and knows and time.time() - t0 > NOSTART_GIVEUP:
                gone += 1
                if gone >= 2:                          # dos lecturas (×1 y ×2) sin diálogo ni descarga
                    diag(s, "descarga-no-arranca")
                    return ("NO_ARRANCA", "el clic en «Descargar ediciones» no entró: Imagen cerró el diálogo sin "
                                          "empezar a descargar")
            if btn and len(core.without_imagen(dngs)) >= n0:
                if taps >= RETAP_MAX:
                    # 26-nov-2026: ya pulsado RETAP_MAX veces más y el diálogo sigue ahí sin bajar nada: se para
                    # YA con un aviso claro, en vez de esperar los 5+ min del límite para nada.
                    # (no UIError: así _download_edits hace sus DL_TRIES —volver a Proyectos, esperar, reabrir el
                    # diálogo—, que es lo que lo arregla; con la excepción se saltaban. Revisión 26-nov-2026)
                    diag(s, "descarga-no-arranca")
                    return ("NO_ARRANCA", f"pulsé «Descargar ediciones» {RETAP_MAX + 1} veces y el diálogo sigue "
                                          "abierto sin bajar nada")
                taps += 1
                s.log(f"   (el botón «Descargar ediciones» sigue ahí: lo pulso otra vez, {taps} de {RETAP_MAX})")
                s.click_box(btn, after=1)
        if not asked:
            try:
                b = s.find("Bridge (Adobe Camera Raw)") or s.find("Adobe Camera Raw")
            except UIError as e:
                # 15-dic-2026 (boda de 282 fotos): Imagen ya había dicho SUCCESS (282 de 282 en los DNG) y, al mirar si
                # preguntaba dónde revisar, Windows no la dejó delante: el paso 4 acabó en error con todo descargado.
                # Descargado ya: se sigue (el CANDADO de después mira las ediciones foto a foto).
                if "Cancelado" in str(e) or not ((res and res[0].upper() == "SUCCESS") or not core.without_imagen(dngs)):
                    raise
                s.log("   (Imagen ya bajó las ediciones; no la dejo delante para mirar si pregunta: sigo)")
                return res
            if b:
                s.click_box(b[0], after=1)
                asked = True
        if res and res[0].upper() != "SUCCESS":
            return res
        if res:
            t_ok = t_ok or time.time()
            if asked or time.time() - t_ok > PROMPT_WAIT:
                return res
        elif not mark[0] and not core.without_imagen(dngs):
            return None
        time.sleep(1)
    return res


def _reinicia(s: Screen) -> None:
    """Imagen, cerrada y abierta otra vez, en la lista de proyectos."""
    if getattr(s, "MAC", False):
        s.cierra()
    else:
        close_app(EXE)
        force_close(EXE)
    if s.should_stop():
        raise UIError("Cancelado.")
    _open_projects(s)


def _download_edits(s: Screen, dng_dir: Path, project: str) -> None:
    """Baja las ediciones del proyecto a sus DNG. CANDADO: no sale de aquí sin las ediciones de Imagen en TODOS los
    DNG, comprobadas una a una."""
    log = s.log
    dngs = sorted(dng_dir.glob("*.dng"))
    falta: list[Path] = list(dngs)
    # 9-dic-2026: lo que falla ANTES de que Imagen empiece a bajar (el diálogo no sale, el botón no se lee, el clic no
    # entra) no ha descargado ni cobrado nada: se reabre al momento, hasta NOSTART_EXTRA veces, sin gastar intentos
    # ni esperar. Antes, «No encuentro el botón» paraba el paso entero y un clic perdido costaba ~8 min.
    intento, extra, reiniciada = 1, 0, False
    while True:
        nostart = ""
        t_click, base = time.time(), len(dngs) - len(core.without_imagen(dngs))
        mark0 = _log_mark()                               # (antes de abrir: el precio se anota al abrir el diálogo)
        try:
            _open_download_dialog(s, dng_dir, project)
        except UIError as e:
            if ORIGIN_ERR in str(e) and not reiniciada:
                # (28-dic-2026, evento de prueba) reabrir la lista no sirve; reiniciar Imagen, sí. Se hacía gastando un intento del paso y, si era el
                # último, el evento se paraba con las fotos YA editadas en la nube. Aquí no hay nada subiendo: el proyecto ya está listo.
                reiniciada = True
                log("⚠ Imagen pidió el origen de las fotos en vez de la descarga (le pasa a veces): la reinicio y sigo.")
                _reinicia(s)
                continue
            if "Cancelado" in str(e) or "otra carpeta" in str(e) or ORIGIN_ERR in str(e):
                raise
            nostart = f"no se abrió el diálogo de descarga ({e})"
        if not nostart and mark0[0] is not None:           # ¿prueba agotada? (Imagen lo dice ~1 s tras abrir)
            t_e = time.time()
            while time.time() - t_e < TRIAL_CHECK:
                blk = trial_block(mark0)
                if blk:
                    diag(s, "prueba-agotada")
                    s.esc()
                    raise UIError(blk + ".")
                if "export_price_estimate" in _log_since(mark0):   # precio ya calculado y sin pasarse: se sigue
                    break
                time.sleep(0.5)
        if not nostart:
            _prog(0.78)
            mark = _log_mark()
            btn, t_b, k = None, time.time(), 0
            while btn is None and time.time() - t_b < 20:                           # el botón, no el título
                btn = _download_button(s, s.ocr(scale=2 if k % 2 else 1))
                k += 1
            if btn is None:
                diag(s, "sin-boton-descargar")
                nostart = "no encuentro el botón «Descargar ediciones»"
        if not nostart:
            base = len(dngs) - len(core.without_imagen(dngs))
            t_click = time.time()
            s.click_box(btn, after=1)
            log("Imagen: descargando ediciones a los DNG…" + (f" (intento {intento} de {DL_TRIES})" if intento > 1 else ""))
            live.set("imagen", "descargando las ediciones a los DNG…")
            res = _await_download(s, dng_dir, mark, dngs)
            if res and res[0] == "NO_ARRANCA" and len(core.without_imagen(dngs)) == len(dngs):
                nostart = res[1]
        if nostart:
            if extra < NOSTART_EXTRA:
                extra += 1
                log(f"⚠ Imagen: {nostart}. No se ha descargado nada: lo reabro ya ({extra} de {NOSTART_EXTRA}).")
                _open_projects(s)
                continue
            if intento >= DL_TRIES:
                raise UIError(f"Imagen no empezó a descargar las ediciones de «{project}» ({nostart}; probé "
                              f"{DL_TRIES + NOSTART_EXTRA} veces). Mira la app de Imagen.")
            res = ("NO_ARRANCA", nostart)
        falta = core.without_imagen(dngs)
        t_w = time.time()
        while falta and (res is None or res[0].upper() == "SUCCESS") and time.time() - t_w < SETTLE_WAIT:
            if s.should_stop():
                raise UIError("Cancelado.")
            time.sleep(2)
            falta = core.without_imagen(falta)
            _report_real(dngs, t_click, base)
        if not falta:
            took = time.time() - t_click
            log(f"Imagen: ediciones en {len(dngs)} de {len(dngs)} DNG (comprobadas una a una) · bajadas en {_mmss(took)}.")
            if base == 0:                                   # descarga entera de principio a fin: lo que tardó de verdad
                from rawflow.timing import record
                record("descarga", len(dngs), 0, took)
            _tools_in_photos(log, dngs)
            return
        why = " ".join(x for x in (res or ("sin respuesta de Imagen",)) if isinstance(x, str) and x).strip()
        log(f"⚠ Imagen: la descarga de ediciones falló ({why}): {len(dngs) - len(falta)} de {len(dngs)} DNG "
            "con ediciones. No se sigue sin Imagen.")
        if intento >= DL_TRIES:
            raise UIError(f"Imagen no puso sus ediciones en {len(falta)} de {len(dngs)} fotos de «{project}» "
                          f"(probé {DL_TRIES} veces): sin Imagen no se sigue.")
        _open_projects(s)
        t_w = time.time()
        while time.time() - t_w < DL_WAIT * intento:
            if s.should_stop():
                raise UIError("Cancelado.")
            time.sleep(1)
        intento += 1


# ------------------------------------------------------------------ todo el paso
def edit(event_dir: Path, dng_subfolder: str, log: Log, should_stop=lambda: False, project: str = "",
         photo_type: str = "Bodas", progress=lambda f: None, charge_ok: bool = True, wait_minutes: int = 90,
         warm_bridge: bool = False, pantalla=None) -> str:
    """Crea (o retoma) el proyecto de Imagen de esa carpeta, espera la edición y descarga las ediciones a los DNG.
    Deja «.rawflow_imagen_ok» para no volver a pedir (ni pagar) esas ediciones. Devuelve el nombre del proyecto."""
    PROG[0] = progress
    dng_dir = Path(event_dir) / dng_subfolder
    dngs = sorted(dng_dir.glob("*.dng"))
    if not dngs:
        raise UIError(f"No hay DNG en «{dng_dir}».")
    mark, pfile = dng_dir / ".rawflow_imagen_ok", dng_dir / ".rawflow_imagen_proyecto"
    prev = pfile.read_text(encoding="utf-8").strip() if pfile.exists() else ""
    if mark.exists():
        if not core.without_imagen(dngs):
            return prev
        mark.unlink(missing_ok=True)
        log("Imagen: la marca decía «hecho» pero faltan ediciones en los DNG: se vuelven a pedir.")
    if no_apps():
        raise UIError("RAWFLOW_SIN_APPS=1: en pruebas no se maneja la app de Imagen.")
    s = pantalla or Screen(log, should_stop)              # (la del Mac: imagen_mac.Manos)
    with _lit(log) if pantalla is None else contextlib.nullcontext():
        _open_projects(s)
        row = None
        if prev:
            row, boxes = _find_row(s, prev)
            if row is None:
                # (20-dic-2026) Tras agotarse la prueba el usuario entró con OTRA cuenta de Imagen: el proyecto de este
                # evento está en la de antes y aquí no saldrá nunca («Reintentar» fallaba siempre). Si el registro de
                # Imagen dice que se creó con otra cuenta, se crea de nuevo en esta.
                was, cur = project_account(prev), account()
                if not (was and cur and was != cur):
                    # ya se creó (y se subió) ese proyecto: NUNCA se crea otro igual, que se cobraría dos veces
                    raise UIError(f"No encuentro el proyecto «{prev}» en la lista de Imagen.")
                log(f"Imagen: «{prev}» se creó con otra cuenta de Imagen; en la de ahora no está: lo creo de nuevo aquí.")
                pfile.unlink(missing_ok=True)
                _forget(prev)
                prev = ""
        if prev:
            got = _row_parts(s, row, boxes)[1]
            if _le_faltan(s, prev, got, len(dngs)):
                pfile.unlink(missing_ok=True)
                raise UIError(f"Imagen solo tiene {got} de {len(dngs)} fotos en «{prev}»: se crea un proyecto nuevo con todas.")
            project = prev
            log(f"Imagen: retomo el proyecto «{project}» (no se crea otro).")
        else:
            project = free_name(project or Path(event_dir).name, [b["t"] for b in s.ocr()])
            project = _create_project(s, dng_dir, project, photo_type, pfile)
        if warm_bridge:
            _warm_bridge(s, dngs)                        # mientras Imagen edita en la nube (~2 min sin hacer nada)
        elif pantalla is not None:
            s.mientras_edita()
        _wait_ready(s, dng_dir, project, wait_minutes)
        if not charge_ok:
            raise UIError("Imagen terminó de editar; falta descargar las ediciones (cobra).")
        _download_edits(s, dng_dir, project)
    falta = core.without_imagen(dngs)
    if falta:
        raise UIError(f"Imagen no puso sus ediciones en {len(falta)} de {len(dngs)} DNG ({falta[0].name}…).")
    mark.write_text(time.strftime("%Y-%m-%d %H:%M"), encoding="utf-8")
    return project


# ------------------------------------------------------------------ Bridge: de los DNG a JPEG
BRIDGE_EXE = "Adobe Bridge.exe"


def bridge_path() -> Path | None:
    if no_apps():
        return None
    from rawflow import programas
    return programas.bridge()


def clean_exports(out_dir: Path) -> int:
    """«DSC0001-DxO_DeepPRIME XD3.jpg» → «DSC0001.jpg». Si ya había una de un intento anterior, la nueva
    la sustituye (nunca quedan fotos repetidas). Devuelve cuántas fotos hay."""
    for p in sorted(out_dir.glob("*.jpg")):
        if "-DxO" in p.stem:
            core.replace_retry(p, out_dir / (p.stem.split("-DxO")[0] + ".jpg"))   # (abierta un instante: insiste)
    return len([p for p in out_dir.glob("*.jpg") if "-DxO" not in p.stem])


WARM_DIR = core.carpeta.temporal() / "RawFlow calentar Bridge"


def _hold_on_work(exe: str, should_stop, seconds: float = 240.0) -> None:
    """30-nov-2026 (el usuario: «me abrió Bridge en mi ventana derecha y no debe pasar nada a mi ventana derecha»):
    Windows abre la app recién lanzada donde quiere (a menudo en la pantalla principal, que es la de la persona) y
    nadie la llevaba al monitor de trabajo hasta su paso. Ahora, en segundo plano y mientras arranca, cada medio
    segundo sus ventanas vuelven al monitor de trabajo (sin quitarle el teclado a nadie)."""
    if not ws.QUIET[0] or ws.WORK[0] is None:
        return

    def loop():
        t0 = time.time()
        while time.time() - t0 < seconds and ws.QUIET[0]:
            try:
                if should_stop():
                    return
                ws.keep_on_work(exe, maximize=False)
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.5)

    threading.Thread(target=loop, daemon=True, name=f"{exe}-en-el-monitor-de-trabajo").start()


def _warm_bridge(s: Screen, dngs: list[Path]) -> None:
    """27-nov-2026 (más rápido): Bridge se abre ANTES, mientras Imagen edita en la nube, en una carpeta aparte con UNA
    copia de un DNG: arranca y calienta su motor de Camera Raw (en frío, las primeras ~11 fotos salían a 5,5 s en vez
    de 1,8). Nunca abre la carpeta de los DNG de verdad (Imagen va a escribir en ellos sus ediciones). Sin clics: si
    algo falla, no pasa nada (Bridge se abre en su momento como siempre)."""
    import shutil
    exe = bridge_path()
    if not exe or not dngs:
        return
    try:
        shutil.rmtree(WARM_DIR, ignore_errors=True)
        WARM_DIR.mkdir(parents=True, exist_ok=True)
        src = min(dngs, key=lambda p: p.stat().st_size)
        shutil.copy2(src, WARM_DIR / ("calentar" + src.suffix))
        ws.APP_EXES.add(BRIDGE_EXE.lower())      # 30-nov-2026: ya es del evento (no «de la persona») desde que se abre
        if not _running(BRIDGE_EXE):
            no_apps() or bridge_directo.prepara(exe)      # (31-dic-2026: su preajuste, antes de abrirlo: solo los lee al arrancar)
            subprocess.Popen([str(exe), str(WARM_DIR)], creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                             | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0), close_fds=True)
            s.log("   (Bridge se va abriendo mientras Imagen edita)")
        _hold_on_work(BRIDGE_EXE, s.should_stop)
    except Exception as e:  # noqa: BLE001
        s.log(f"   (no pude abrir Bridge antes: {e}; se abre después)")


BRIDGE_QUEUE_STALL = 180.0     # s sin que baje la cola de exportación de otro trabajo → atascada
BRIDGE_QUEUE_MAX = 20 * 60.0   # s como mucho esperando a que Bridge acabe lo suyo


def _bridge_queue(boxes) -> int | None:
    """«Ajuste preestablecido · 1 trabajo, 437 archivos» (panel Exportar de Bridge) → 437. None si no hay cola."""
    for b in boxes:
        m = re.search(r"trabajos?\s*,?\s*(\d[\d.]*)\s*archivos?", norm(b["t"]))
        if m:
            return int(m.group(1).replace(".", ""))
    return None


def _bridge_free_queue(s: Screen) -> None:
    """16-dic-2026 (prueba grabada de la 5.23): Bridge estaba abierto de antes con «1 trabajo, 437 archivos» de OTRA
    carpeta (D:\\TERMINADO\\4 diciembre) en su cola de exportación; no se cerró al pedírselo y la exportación del evento
    quedó DETRÁS: salió 1 JPEG de 5 y «Bridge dejó de exportar». Ahora, si Bridge tiene una cola pendiente: si avanza,
    se espera a que termine (hasta BRIDGE_QUEUE_MAX); si no baja en BRIDGE_QUEUE_STALL, está atascada: se cierra Bridge
    a la fuerza y se avisa (esa exportación de antes queda a medias)."""
    if not _running(BRIDGE_EXE) or not s.main_window():
        return
    try:
        n = _bridge_queue(s.ocr(scale=2))
        if n is None:
            n = _bridge_queue(s.ocr_tiles(3))
    except UIError:
        return
    if n is None:
        return
    s.log(f"   Bridge ya estaba exportando otro trabajo ({n:,} fotos pendientes): espero a que termine")
    t0 = t_change = time.time()
    while True:
        if s.should_stop():
            raise UIError("Cancelado.")
        time.sleep(10)
        try:
            now = _bridge_queue(s.ocr(scale=2)) if s.main_window() else None
        except UIError:
            now = None
        if now is None:
            s.log("   Bridge terminó lo que estaba exportando: sigo")
            return
        if now != n:
            n, t_change = now, time.time()
        stalled = time.time() - t_change > BRIDGE_QUEUE_STALL
        if stalled or time.time() - t0 > BRIDGE_QUEUE_MAX:
            diag(s, "bridge-cola-de-otro-trabajo")
            s.log(f"⚠ Bridge tenía una exportación de otro trabajo {'atascada' if stalled else 'que no acababa'} "
                  f"({n:,} fotos pendientes): lo cierro y sigo con el evento. Esa exportación queda a medias.")
            force_close(BRIDGE_EXE)
            return


def _open_bridge(s: Screen, dng_dir: Path) -> None:
    exe = bridge_path()
    if not exe:
        raise UIError("No encuentro Adobe Bridge en esta PC.")
    if bridge_crashed():                              # (14-dic-2026) uno colgado de antes no abriría la carpeta
        s.log("   (había un Bridge colgado, con su ventana de error: lo cierro antes de abrirlo)")
        force_close(BRIDGE_EXE)
    _bridge_free_queue(s)
    no_apps() or bridge_directo.prepara(exe)

    def launch():
        subprocess.Popen([str(exe), str(dng_dir)], creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                         | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0), close_fds=True)
    launch()
    t0 = t_launch = time.time()
    while not s.main_window():
        if s.should_stop():
            raise UIError("Cancelado.")
        if time.time() - t0 > 120:
            raise UIError("Adobe Bridge no llegó a abrirse.")
        if time.time() - t_launch > 25 and not _running(BRIDGE_EXE):   # el arranque se perdió: se lanza otra vez
            launch()
            t_launch = time.time()
        time.sleep(1)
    w = s.main_window()
    if not ws.activate(w["hwnd"], maximize=True, primary=True):    # en la pantalla principal su letra se lee bien
        s.log("   (Bridge no quedó delante al abrirse: lo vuelvo a intentar antes de pulsar nada)")
        s._blind = True                       # 26-nov-2026: el primer clic lo reintenta y, si no, para con UIError
    time.sleep(1.0)


def _close_extra(s: Screen) -> bool:
    """Cierra las ventanitas de Bridge que tapan la principal («Progreso de la exportación» se abre sola al exportar
    y se queda delante; avisos sueltos). True si cerró alguna."""
    mw = s.main_window()
    closed = False
    for w in ws.windows(exe=s.exe):
        if mw and w["hwnd"] != mw["hwnd"] and w["rect"][2] > 200 and w["rect"][3] > 100:
            ws.close_window(w["hwnd"])
            closed = True
    if closed:
        time.sleep(0.8)
    return closed


# (14-dic-2026, prueba A/B de «Editar con RawFlow»: Bridge se colgó al abrir «Exportar a» y dejó su ventana «Informe de
# errores de “Bridge” · Lo sentimos, se ha producido un error… debe cerrarse») Ese Bridge ya no hace nada: el menú se
# reintentaba 3 veces en vano y el reintento del paso lo cerraba «por las buenas», que un Bridge así no atiende.
_CRASH_TITLES = ("informe de errores", "error report", "crash report", "rapport d'erreur", "fehlerbericht")


def bridge_crashed() -> bool:
    """¿Está la ventana de «se ha producido un error y debe cerrarse» de Bridge?"""
    try:
        return any(any(t in norm(w["title"]) for t in _CRASH_TITLES) for w in ws.windows(exe=BRIDGE_EXE))
    except Exception:  # noqa: BLE001
        return False


def _bridge_alive(s: Screen) -> None:
    """Si Bridge se colgó (su ventana de error): se cierra a la fuerza y UIError, para que el paso lo abra de nuevo
    al momento (sin esperar a que se agoten los intentos de pulsar ni el vigilante de la exportación)."""
    if bridge_crashed():
        diag(s, "bridge-se-colgo")
        force_close(BRIDGE_EXE)
        raise UIError("Adobe Bridge se colgó («se ha producido un error»): lo cierro y lo abro otra vez.")


_OCR_FOLD = str.maketrans("i10", "llo")


def _ocr_fold(t: str) -> str:
    """Texto para comparar con lo que lee el OCR: sin espacios ni signos, y con las letras que confunde (l/I/1, o/0)
    iguales, y «XV» como «W» (ver _xv)."""
    return _xv(_key(t)).translate(_OCR_FOLD)


def _bridge_here(boxes, folder: str) -> list[dict]:
    """Rótulos que dicen el nombre de la carpeta que Bridge debe mostrar (barra de ruta, título de la ventana).
    9-dic-2026 (boda de 299 fotos, monitor de 1080p): el OCR leía «RawFIow faltan en Bridge» (I mayúscula por l) y la
    reexportación de la foto que faltaba fallaba 4 veces con «Bridge no muestra los DNG», con Bridge mostrándola."""
    want = _ocr_fold(folder)
    return [b for b in boxes if want and want in _ocr_fold(b["t"])]


def _bridge_en(s: Screen, folder: str) -> bool:
    """(31-dic-2026) ¿Está Bridge en esa carpeta? Lo dice el título de su ventana («DNGs - Adobe Bridge»), que Windows da sin leer la pantalla."""
    return norm((s.main_window() or {}).get("title") or "").startswith(norm(folder) + " - ")


def _shot_key(stem: str) -> str:
    """El nombre de la toma, sin lo que añade DxO y como lo compara el OCR: «_MG_0755-DxO_DeepPRIME XD3» → «mgo755»."""
    return _ocr_fold(stem.split("-")[0])


def _thumbs(s: Screen, boxes, stems: list[str]) -> list[dict]:
    """Rótulos de las miniaturas de los DNG en el panel de contenido (por el principio de su nombre).
    15-dic-2026 («XV años - 5 dic 2026», 544 tomas «_MG_» de Canon: el evento se paró con «Bridge no muestra los DNG»
    con los 699 DNG en pantalla): se comparaban los 7 primeros caracteres, que en «_MG_0755-DxO» ya llegan a la «D» de
    «DxO», y el OCR la leía «0» («MG 0755-0x»). Ahora vale el nombre de la toma entero (lo de antes del guion), con
    las letras que confunde el OCR iguales (ver _ocr_fold)."""
    ok = son_de(stems)
    return [b for b in boxes if ok(b["t"]) and s.inside(b, (0.12, 0.2, 0.9, 0.95))]


def son_de(stems: list[str]) -> Callable[[str], bool]:
    """→ función: ¿ese rótulo es el nombre de una de estas fotos? (ver _thumbs; el Mac la usa también)"""
    keys = {_key(x)[:7] for x in stems}
    shots = {k for k in (_shot_key(x) for x in stems) if len(k) >= 5}
    lens = sorted({len(k) for k in shots})

    def ok(t: str) -> bool:
        if _key(t)[:7] in keys:
            return True
        f = _ocr_fold(t)
        return any(f[:n] in shots for n in lens)
    return ok


def _bridge_export_button(s: Screen, tries: int = 4) -> dict | None:
    """El botón azul «Exportar» del diálogo de exportación de Bridge (arriba a la derecha, sobre «Cancelar»).
    25-nov-2026 (visto en vivo, evento parado con las ediciones ya bajadas): el OCR lee ese botón (blanco sobre azul)
    como «capono» o «Expottor», nunca «Exportar» exacto. Vale un parecido; y si ni eso, está justo ENCIMA de
    «Cancelar», que sí se lee: se pulsa por su sitio. Siempre a tamaño real (ampliado ×2, las cajas de este diálogo
    pequeño salen desplazadas unos 30 px)."""
    from difflib import SequenceMatcher
    like = lambda t, w: SequenceMatcher(None, norm(t).strip(), w).ratio()      # noqa: E731
    for k in range(tries):
        if k:
            time.sleep(0.5)
        reg = [b for b in s.ocr() if s.inside(b, (0.7, 0.03, 1, 0.35))]         # (0.03: el título «Exportar» no)
        hit = [b for b in reg if like(b["t"], "exportar") >= 0.7]
        if hit:
            return min(hit, key=lambda b: b["y"])
        can = [b for b in reg if like(b["t"], "cancelar") >= 0.7]
        if can:
            c = min(can, key=lambda b: b["y"])
            return {"t": "Exportar", "x": c["x"], "y": c["y"] - 3.8 * c["h"], "w": c["w"], "h": c["h"]}
        # 26-nov-2026 (prueba de 5 fotos, monitor de 1080p): ni «Exportar» ni «Cancelar» se leían (letra blanca y
        # pequeña). Se lee SOLO la columna de los botones, ampliada ×3.
        w = s.window() if hasattr(s, "window") else None
        if w and k == 1:
            x, y, ww, hh = w["rect"]
            col = (int(x + 0.7 * ww), int(y + 0.03 * hh), int(0.3 * ww), int(0.32 * hh))
            try:
                big = ws.ocr(col, scale=3)
            except Exception:  # noqa: BLE001
                big = []
            hit = [b for b in big if like(b["t"], "exportar") >= 0.7]
            if hit:
                return min(hit, key=lambda b: b["y"])
            can = [b for b in big if like(b["t"], "cancelar") >= 0.7]
            if can:
                c = min(can, key=lambda b: b["y"])
                return {"t": "Exportar", "x": c["x"], "y": c["y"] - 3.8 * c["h"], "w": c["w"], "h": c["h"]}
    # último recurso: el diálogo «Exportar» de Bridge es siempre igual (730×591 a 100 %): el botón está arriba a la
    # derecha, en el 90 % del ancho y el 12,5 % del alto. Solo si la ventana delante ES ese diálogo.
    w = s.window() if hasattr(s, "window") else None
    if w and norm(w.get("title", "")).strip() == "exportar" and w["rect"][2] < 1400:
        x, y, ww, hh = w["rect"]
        s.log("   (Bridge: el botón «Exportar» no se lee: lo pulso por su sitio, arriba a la derecha del diálogo)")
        return {"t": "Exportar", "x": x + 0.899 * ww - 20, "y": y + 0.125 * hh - 8, "w": 40, "h": 16}
    return None


MISSING_DIR = "RawFlow faltan en Bridge"     # (dentro de «2 DNGs») enlaces a los DNG que aún no tienen su JPEG

_HIDDEN = 0x2                                # FILE_ATTRIBUTE_HIDDEN


def _attrs(p: Path) -> int | None:
    if os.name != "nt":
        return None
    import ctypes
    get = ctypes.windll.kernel32.GetFileAttributesW
    get.restype = ctypes.c_uint32
    a = get(str(p))
    return None if a == 0xFFFFFFFF else a


def _set_attrs(p: Path, a: int) -> bool:
    import ctypes
    return bool(ctypes.windll.kernel32.SetFileAttributesW(str(p), ctypes.c_uint32(a)))


def _hide_markers(folder: Path) -> list[Path]:
    """Oculta (atributo «oculto» de Windows) las marcas internas «.rawflow_*» de la carpeta que Bridge va a exportar.
    10-dic-2026 («Boda - 5 dic 2026»): Ctrl+A en Bridge las seleccionaba junto a los DNG y se mandaban a exportar
    (1113 archivos para 1111 fotos; «.rawflow_imagen_ok» y «.rawflow_imagen_proyecto» fallaban). Bridge no muestra
    los ocultos. Devuelve las que se ocultaron, para mostrarlas al acabar: Python no puede reescribir un archivo
    oculto («w» da PermissionError), y el reintento de Imagen reescribe esas marcas."""
    done = []
    for p in folder.glob(".rawflow*"):
        a = _attrs(p)
        if a is None or a & _HIDDEN or not p.is_file():
            continue
        if _set_attrs(p, a | _HIDDEN):
            done.append(p)
    return done


def _show_markers(folder: Path, only: list[Path] | None = None) -> None:
    """Quita el «oculto» a las marcas «.rawflow_*» (las de `only`, o todas las de `folder`: las que dejó ocultas un
    RawFlow cerrado a la fuerza en plena exportación)."""
    for p in (only if only is not None else folder.glob(".rawflow*")):
        a = _attrs(p)
        if a is not None and a & _HIDDEN:
            _set_attrs(p, a & ~_HIDDEN)


def _jpeg_complete(p: Path) -> bool:
    """¿Termina el JPEG con su marca de fin (FF D9)? Uno cortado a medias (Bridge parado escribiéndolo) no."""
    try:
        with open(p, "rb") as f:
            f.seek(0, 2)
            n = f.tell()
            if n < 1024:
                return False
            f.seek(max(0, n - 4096))                # (revisión 26-nov-2026: con 64 bytes, un JPEG bueno con datos
            return b"\xff\xd9" in f.read()          # detrás del final —relleno, MPF— se daba por cortado y se borraba)
    except OSError:
        return False


def _missing_dngs(dng_dir: Path, out_dir: Path) -> list[Path]:
    """DNG de `dng_dir` sin su JPEG completo en `out_dir` (los JPEG cortados a medias se borran: no valen)."""
    clean_exports(out_dir) if out_dir.is_dir() else None
    want = {core.dng_base(q): q for q in dng_dir.glob("*.dng")}
    have = set()
    for p in (out_dir.glob("*.jpg") if out_dir.is_dir() else []):
        if p.stem.lower() not in want:          # JPEG sin DNG en este lote (apartada, de la cámara…): ni se mira ni
            continue                            # se borra (revisión 26-nov-2026)
        if _jpeg_complete(p):
            have.add(p.stem.lower())
        else:
            core.unlink_retry(p)
    return sorted(q for k, q in want.items() if k not in have)


def _link_missing(dng_dir: Path, missing: list[Path]) -> Path | None:
    """«2 DNGs/RawFlow faltan en Bridge» con enlaces (instantáneos, sin ocupar disco) a esos DNG y sus .xmp.
    None si el disco no deja hacer enlaces (entonces se exporta todo, como antes)."""
    import shutil
    sub = dng_dir / MISSING_DIR
    shutil.rmtree(sub, ignore_errors=True)
    try:
        sub.mkdir()
        for q in missing:
            os.link(q, sub / q.name)
            side = q.with_suffix(".xmp")
            if side.exists():
                os.link(side, sub / side.name)
        return sub
    except OSError:
        shutil.rmtree(sub, ignore_errors=True)
        return None


def _bridge_aprovecha(s: Screen, dng_dir: Path, out_dir: Path) -> None:
    """(31-dic-2026) Un intento cortado deja JPEG sin mover y, si Bridge sigue abierto, él continúa con los demás por su cuenta: se recogen mientras vayan
    saliendo (12 s sin uno nuevo: ya está). Pedirle los mismos a la vez era hacerlos dos veces."""
    d = dng_dir / bridge_directo.SUB
    if not d.is_dir():
        return
    n, antes, t0 = 0, None, time.time()
    while not s.should_stop():
        n += len(bridge_directo.recoge(dng_dir, out_dir, _jpeg_complete))
        try:
            ahora = n, sorted((p.name, p.stat().st_size) for p in d.iterdir())
        except OSError:
            ahora = n, None
        if ahora != antes:
            antes, t0 = ahora, time.time()
        if time.time() - t0 > (12 if _running(BRIDGE_EXE) else bridge_directo.QUIETO_S + 0.5):
            break
        time.sleep(0.5)
    if n:
        s.log(f"Bridge: aprovecho {n} JPEG que el intento anterior ya tenía hechos.")
    bridge_directo.limpia(dng_dir)


def bridge_export(s: Screen, dng_dir: Path, out_dir: Path, expected: int, progress=lambda f: None) -> int:
    """Bridge exporta a `out_dir` los JPEG que FALTAN de los DNG de `dng_dir`. Devuelve cuántos JPEG hay en `out_dir`.
    26-nov-2026 (revisión del 25-nov, paso 4 de ~3 h): si un intento anterior exportó solo una parte, esos JPEG se
    quedan (son buenos; los cortados a medias se borran) y Bridge exporta solo los que faltan, desde una carpeta con
    enlaces a esos DNG. Antes se exportaba todo otra vez: más tiempo y, como los JPEG ya existentes no contaban como
    nuevos, el vigilante nunca llegaba a `expected` y daba «Bridge dejó de exportar»."""
    import shutil
    out_dir.mkdir(parents=True, exist_ok=True)
    for d in (dng_dir, dng_dir / MISSING_DIR):
        _bridge_aprovecha(s, d, out_dir)
    shutil.rmtree(dng_dir / MISSING_DIR, ignore_errors=True)     # resto de un intento cortado
    dngs = sorted(dng_dir.glob("*.dng"))
    missing = _missing_dngs(dng_dir, out_dir)
    if dngs and not missing:
        s.log(f"Bridge: los {len(dngs)} JPEG ya estaban exportados en «{out_dir.name}».")
        return clean_exports(out_dir)
    if not dngs or len(missing) == len(dngs):
        return _bridge_export_dir(s, dng_dir, out_dir, expected, progress)
    sub = _link_missing(dng_dir, missing)
    if sub is None:
        s.log("   (no puedo hacer enlaces en este disco: Bridge exporta todas otra vez)")
        return _bridge_export_dir(s, dng_dir, out_dir, expected, progress)
    s.log(f"Bridge: ya había {len(dngs) - len(missing)} de {len(dngs)} JPEG (se quedan); exporto "
          + (f"los {len(missing)} que faltan." if len(missing) != 1 else "el que falta."))
    try:
        _bridge_export_dir(s, sub, out_dir, len(missing), progress)
    finally:
        close_app(BRIDGE_EXE)                # (suelta los DNG enlazados para poder borrar la carpeta)
        shutil.rmtree(sub, ignore_errors=True)
    return clean_exports(out_dir)


def _uno(t: str) -> str:
    """El «1» de Bridge se lee «I» o «l» («I elemento, I seleccionado»): con una sola foto en la carpeta no se sabía cuántas había. (31-dic-2026)"""
    return re.sub(r"(?<![\w.])[il|](?=\s+(?:elemento|item|seleccionad|selected))", "1", norm(t))


def _bridge_items(boxes) -> int | None:
    """«262 elementos, 262 seleccionados» → 262 (cuántas lista Bridge en la carpeta). None si no se lee."""
    for b in boxes:
        m = re.search(r"(\d[\d.]*)\s*(?:elementos?|items?)\b", _uno(b["t"]))
        if m:
            try:
                return int(m.group(1).replace(".", ""))
            except ValueError:
                pass
    return None


BRIDGE_LIST_WAIT = 15.0      # s que se espera a que Bridge liste todos los DNG antes de seleccionarlos


def _bridge_wait_listed(s: Screen, want: int) -> None:
    """(11-dic-2026, «Boda - 6 dic 2026») Bridge aún estaba listando la carpeta («262 elementos, 262 seleccionados»,
    «Generando…» con 266 DNG): Ctrl+A se repetía tres veces en vano (~20 s y un aviso falso). Antes de seleccionar se
    espera (hasta BRIDGE_LIST_WAIT s) a que su barra de estado cuente todos. Si no se lee, se sigue como siempre."""
    t0 = time.time()
    while time.time() - t0 < BRIDGE_LIST_WAIT:
        if s.should_stop():
            return
        n = _bridge_items(s.ocr()) or _bridge_items(s.ocr(scale=2))
        if n is None or n >= want:
            return
        time.sleep(1.0)


def _bridge_selected(boxes) -> int | None:
    """«120 elementos, 120 seleccionados - 2,81 GB» (barra de estado de Bridge) → 120. None si no se lee.
    (7-dic-2026, prueba completa) «7 elementos» a secas = NINGUNA seleccionada (antes None: se exportaba sin nada
    elegido, Bridge no abría la exportación y el paso fallaba 4 veces con «No se abrió Exportación personalizada»)."""
    solo = False
    for b in boxes:
        t = _uno(b["t"])
        m = re.search(r"(\d[\d.]*)\s*(?:seleccionad|selected)", t)
        if m:
            try:
                return int(m.group(1).replace(".", ""))
            except ValueError:
                pass
        if re.fullmatch(r"\s*\d[\d.]*\s*(?:elementos?|items?)\s*", t):
            solo = True
    return 0 if solo else None


def _bridge_unfold_format(s: Screen) -> None:
    """La sección «Formato de imagen» del diálogo de exportación, DESPLEGADA (ahí están «Formato» y la calidad).
    26-nov-2026 (revisión): Bridge recuerda qué secciones se plegaron; con esa plegada no se veía «Formato» y el
    paso se paraba a los 10 s. Solo se pulsa la flecha (a la izquierda del rótulo, como en «Opciones de guardado»)
    si NO se ve lo de dentro."""
    for _ in range(2):
        boxes = s.ocr()
        if s.find("Calidad de imagen", boxes=boxes) or s.find("Formato", exact=True, boxes=boxes):
            return
        hdr = s.find("Formato de imagen", boxes=boxes)
        if not hdr:
            return                                  # (sin el rótulo no se pulsa nada: lo de abajo dirá qué falta)
        s.log("   (Bridge: «Formato de imagen» estaba plegado: lo despliego)")
        s.click(hdr[0]["x"] - 1.8 * hdr[0]["h"], hdr[0]["y"] + hdr[0]["h"] / 2)
        time.sleep(0.7)


Q12_MARK = WORK / "bridge-calidad-12"          # (nº 203) el último evento dejó la calidad JPEG de Bridge en 12
_Q12_REAL = Q12_MARK


def _q12_off() -> bool:
    """En las pruebas (programas simulados) nunca se usa ni se toca la marca de verdad."""
    return os.environ.get("RAWFLOW_SIN_APPS") == "1" and Q12_MARK == _Q12_REAL


def _bridge_quality_fast(s: Screen):
    """(20-dic-2026, MEJORAS-400 nº 203) Bridge recuerda la calidad de la última exportación: si el evento anterior
    la dejó en 12, basta UNA lectura ×3 que diga «12» y «Máxima» (antes ×1, ×2 y a veces ×3: ~10 s). Si esa lectura no
    lo confirma, None: se lee como siempre."""
    if _q12_off() or not Q12_MARK.exists():
        return None
    bs = s.ocr(scale=3)
    qs = s.find("Calidad de imagen", boxes=bs)
    if not qs:
        return None
    q = qs[0]
    row = [b for b in bs if 0.8 * q["h"] < b["y"] - q["y"] < 3.5 * q["h"] and b["x"] > q["x"]]
    num = [b for b in row if b["t"].strip() == "12"]
    if num and any(norm(b["t"]).strip() == "maxima" for b in row):
        return num[0], True
    return None


def _remember_q12(ok: bool) -> None:
    if _q12_off():
        return
    try:
        if ok:
            Q12_MARK.parent.mkdir(parents=True, exist_ok=True)
            Q12_MARK.write_text(time.strftime("%Y-%m-%d %H:%M"), encoding="utf-8")
        else:
            Q12_MARK.unlink(missing_ok=True)
    except OSError:
        pass


def _bridge_quality(s: Screen, reads: int = 4):
    """(caja del número de calidad JPEG, ¿dice «Máxima»?), leído hasta que DOS lecturas seguidas coinciden, una a
    tamaño real y otra ×2. 26-nov-2026 (revisión): con una sola lectura, un «12» mal leído (o un «2» del «12»
    partido) bastaba para dar la calidad por buena o por mala. La posición se busca respecto a «Calidad de imagen»
    leído EN LA MISMA lectura (×2, las cajas de este diálogo salen algo desplazadas). Para pulsar se devuelve la
    caja de una lectura a tamaño real. Si nunca coinciden: (None, False) → se escribe 12 y se comprueba otra vez."""
    def one(scale: int):
        bs = s.ocr(scale=scale)
        qs = s.find("Calidad de imagen", boxes=bs)
        if not qs:
            return None, False
        q = qs[0]
        row = [b for b in bs if 0.8 * q["h"] < b["y"] - q["y"] < 3.5 * q["h"] and b["x"] > q["x"]]
        num = [b for b in row if b["t"].strip().isdigit() and 1 <= int(b["t"].strip()) <= 12]
        return (num[0] if num else None), any(norm(b["t"]).strip() == "maxima" for b in row)
    prev, box1, box = None, None, None
    seen = []
    for k in range(reads):
        num, top = one(2 if k % 2 else 1)
        box = num or box
        if not k % 2 and num:
            box1 = num
        key = (num["t"].strip() if num else None, top)
        if prev is not None and key == prev and key[0] is not None:
            return (box1 or num), top
        if k >= 1 and key in seen[:-1] and prev != key:
            # (20-dic-2026, dos eventos seguidos) ×1 y ×2 dan SIEMPRE cosas distintas (la misma imagen se lee igual
            # cada vez): repetirlas no aporta. Desempata una tercera lectura, a ×3; si coincide con una de las dos,
            # vale, y se ahorra escribir el 12 y leerlo todo otra vez (~10 s por evento).
            num3, top3 = one(3)
            key3 = (num3["t"].strip() if num3 else None, top3)
            if key3[0] is not None and key3 in (key, prev):
                return ((num if not k % 2 else box1) or num3) if key3 == key else num3, top3
            break
        seen.append(key)
        prev = key
    s.log("   (Bridge: la calidad JPEG no se lee igual dos veces seguidas: la escribo)")
    return (box1 or box), False


LOOK_AWAY_MIN = 30           # con menos fotos por exportar, lo que se gana no compensa
_AWAY_BAD = [False]          # una exportación se paró tras sacar a Bridge de la carpeta: no se vuelve a hacer


def _plain_folder(out_dir: Path) -> Path:
    """Una carpeta del evento sin fotos sueltas (solo carpetas dentro): «Original» o la del evento. Si no, una vacía."""
    for d in (out_dir.parent, out_dir.parent.parent) if out_dir.parent.name == core.RAW_SUBFOLDER else (out_dir.parent,):
        try:
            if d.is_dir() and sum(1 for p in d.iterdir() if p.is_file()) < 20:
                return d
        except OSError:
            pass
    for p in list(WARM_DIR.glob("*")) if WARM_DIR.is_dir() else []:
        p.unlink(missing_ok=True)
    WARM_DIR.mkdir(parents=True, exist_ok=True)
    return WARM_DIR


def _bridge_look_away(s: Screen, out_dir: Path) -> bool:
    """(23-dic-2026, medido en el registro del propio Bridge, 24 exportaciones) Mientras exporta, Bridge prepara además
    las vistas previas de 1.024 px de TODA la carpeta que enseña (≈0,3 s por foto), y con las dos cosas a la vez las
    primeras 30-75 fotos salían a 4,5 s en vez de 1,7: de 1 a 4 min de más por evento (682 fotos, 1:46; 1.111, 3:44).
    Con la exportación ya en marcha se le lleva a una carpeta sin fotos: deja de prepararlas y la exportación sigue (es
    una cola aparte: el 16-dic cambió de carpeta en la foto 40 de 557 y salieron todas). Sin clics; si no hace caso,
    todo sigue como antes."""
    exe = bridge_path()
    if not exe:
        return False
    try:
        folder = _plain_folder(out_dir)
        ws.begin_action(s.should_stop)       # (recuerda la ventana de la persona y espera a que no esté escribiendo)
        try:
            subprocess.Popen([str(exe), str(folder)], creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                             | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0), close_fds=True)
            time.sleep(1.5)
        finally:
            ws.end_action()
        ws.give_back_now()                   # Bridge pudo ponerse delante al cambiar de carpeta: el teclado, a la persona
        s.log("   (Bridge exporta sin preparar a la vez las vistas previas de la carpeta: más rápido)")
        return True
    except Exception as e:  # noqa: BLE001
        s.log(f"   (no pude quitar a Bridge de la carpeta de los DNG: {core.error_text(e, 120)}; exporta igual)")
        return False


def _bridge_menu(s: Screen, *path: str) -> str:
    """(24-dic-2026) Una opción del menú de Bridge pedida a Bridge, sin ratón (ver ws.menu_command): «ok», «gris» o «no».
    Va dentro de una acción para recordar la ventana de la persona: si Bridge se pone delante, el teclado se le devuelve."""
    if os.environ.get("RAWFLOW_SIN_APPS") == "1":
        return "no"
    w = s.main_window()
    if not w:
        return "no"
    with s.holding():
        got = ws.menu_command(w["hwnd"], *path)
    time.sleep(0.6)
    return got


def _bridge_select_all(s: Screen, thumbs: list[dict], want: int) -> None:
    """Selecciona todas las fotos de la carpeta y comprueba en la barra de estado que son `want`."""
    t = min(thumbs, key=lambda b: (b["y"], b["x"])) if thumbs else None
    sel, pedidas, iguales = None, 0, collections.Counter()
    for k in range(-6, 4):
        if k <= 0 or t is None:                                 # (24-dic-2026) primero, sin ratón ni teclado; y siete veces, unos 25 s (31-dic-2026:
            time.sleep(max(0, min(3, k + 6)))                   # recién abierto dice que sí y aún no elige ninguna; antes, a la cuarta, el ratón)
            if _bridge_menu(s, "Editar", "Seleccionar todo") != "ok":
                continue
            pedidas += 1
        else:
            s.click(t["x"] + t["w"] / 2, t["y"] - 3.5 * t["h"])    # la miniatura (encima de su nombre)
            time.sleep(0.6)
            if k == 1:
                s.keys("ctrl+a")                                    # todas
            else:
                # 26-nov-2026 (prueba de 5 fotos): Ctrl+A no seleccionaba nada más («7 elementos, 1 seleccionado») tres
                # veces seguidas. El menú Edición → Seleccionar todo no depende de qué panel de Bridge tenga el foco.
                try:
                    with s.holding():
                        s.tap("Editar", exact=True, timeout=6, region=(0, 0, 0.3, 0.08), after=0.8)
                        st = s.wait("Seleccionar todo", timeout=6)
                        with s.in_menu("Seleccionar todo"):
                            s.click_box(st, after=0.6)
                except UIError:
                    s.esc()
                    s.keys("ctrl+a")
        time.sleep(1.0)
        # 26-nov-2026 (revisión): se exportaba sin mirar si Ctrl+A había entrado (a veces solo quedaba elegida la
        # miniatura pulsada y Bridge exportaba UNA foto). La barra de estado dice «N elementos, M seleccionados»;
        # (puede haber carpetas: M ≥ DNG vale). Si no se lee, se sigue: el vigilante de JPEG de abajo lo pillaría.
        sel = _bridge_selected(s.ocr())
        if sel is None:
            sel = _bridge_selected(s.ocr(scale=2))            # la barra de estado es letra pequeña
        if sel is None:
            sel = _bridge_selected(s.ocr_tiles(3))            # (16-dic-2026) y por trozos ×3
        if sel is not None and sel >= want:
            return
        iguales[sel] += 1
        if sel and pedidas >= 3 and iguales[sel] >= 3:        # Bridge dice que sí y se lee siempre el mismo número, que no es: es la lectura («720» → «20»)
            s.log(f"   ⚠ Bridge parece tener {sel} de {want} fotos seleccionadas: exporto y compruebo foto a foto.")
            return
        if sel is None and pedidas >= 2:                      # (31-dic-2026) Bridge ha dicho que sí dos veces y solo falla la lectura: sin ratón. Si
            return                                            # faltara alguna, se ve foto a foto al exportar
        # 16-dic-2026 (prueba grabada de la 5.23): sin leer la barra se exportaba igual y Bridge sacó 1 de 5 («5
        # elementos, 1 seleccionado»). Sin leerla ya no se da por buena: se vuelve a «Seleccionar todo».
        s.log(f"   (Bridge: solo {sel} de {want} fotos seleccionadas: selecciono todas otra vez)" if sel is not None
              else "   (Bridge: no leo cuántas fotos hay seleccionadas: selecciono todas otra vez)")
    # (revisión 26-nov-2026: el OCR puede leer mal el número —«720» como «20»— y se paraba un paso que iba bien.
    # Se avisa y se sigue: lo que Bridge no exporte lo pilla el vigilante de JPEG y se repite SOLO eso)
    diag(s, "bridge-seleccion-incompleta")
    s.log(f"   ⚠ Bridge parece tener {sel} de {want} fotos seleccionadas: exporto y compruebo foto a foto.")


def _bridge_export_mouse(s: Screen) -> None:
    """Archivo → Exportar a → Exportación personalizada, con el ratón (si a Bridge no se le pudo pedir: _bridge_menu)."""
    ws.wait_user_idle(max_s=20.0, should_stop=s.should_stop, idle_ms=1500)     # (un clic suyo a mitad cierra el menú)
    # (modo tranquilo: el menú entero es UNA acción —el teclado no se devuelve a mitad— y el cursor se queda en
    # el menú hasta elegir; luego vuelve a donde lo tenía la persona)
    with s.holding():
        s.tap("Archivo", exact=True, timeout=10, region=(0, 0, 0.12, 0.07), after=0.8)
        ea = s.wait("Exportar a", exact=True, timeout=8)
        with s.in_menu("Exportar a", exact=True):
            s.click_box(ea, after=0.9)
            cp = [b for b in s.ocr() if "personalizada" in norm(b["t"]) and abs(b["y"] - ea["y"]) < 3 * ea["h"]
                  and b["x"] > ea["x"] + ea["w"]]
            if not cp:
                raise UIError("El menú de Bridge se cerró antes de elegir «Exportación personalizada».")
            s.click_box(cp[0], after=1.5)


def _bridge_open_export(s: Screen, thumbs: list[dict], want: int) -> None:
    """Abre «Exportación personalizada» con las fotos ya elegidas. (24-dic-2026, «Boda - 12 dic 2026»: tres intentos
    perdidos seguidos y ~1,5 min; la persona usaba su Chrome, sus clics cerraban el menú de Bridge y el clic de RawFlow
    caía en una miniatura) Ahora se le pide a Bridge sin ratón; el ratón queda de repuesto. Y en cada repetición se vuelve
    a mirar que estén TODAS elegidas: con el menú cerrado podía quedar una sola y se exportaba solo esa."""
    for k in range(4):
        try:
            # (un Bridge recién abierto a veces no despliega el menú al primer clic: se reintenta AQUÍ, sin volver a
            # abrir Bridge ni repetir todo el paso, que costaba ~1 min)
            got = "no" if k % 2 else _bridge_menu(s, "Archivo", "Exportar a", "Exportación personalizada")
            if got == "gris":
                raise UIError("Tiene «Exportar a» apagado: no hay fotos elegidas.")
            if got != "ok":
                _bridge_export_mouse(s)
            s.wait("Opciones de guardado", "Formato de imagen", timeout=10)
            return
        except UIError as e:
            if s.should_stop():
                raise
            _bridge_alive(s)                            # (colgado: reintentar el menú no sirve)
            diag(s, f"bridge-exportar-{k + 1}")
            if s.find("Opciones de guardado") or s.find("Formato de imagen"):
                return                                  # se abrió, pero tarde
            if k == 3:
                raise UIError("No se abrió «Exportación personalizada» en Bridge.") from e
            s.log(f"   (Bridge no abrió la exportación: {str(e).rstrip('.')}. Lo repito)")
            s.esc()
            s.esc()
            time.sleep(0.8)
            _bridge_select_all(s, thumbs, want)


def _bridge_export_dir(s: Screen, dng_dir: Path, out_dir: Path, expected: int, progress=lambda f: None) -> int:
    """_bridge_export_dir_ con las marcas «.rawflow_*» ocultas mientras Bridge exporta (ver _hide_markers)."""
    hidden = _hide_markers(dng_dir)
    try:
        return _bridge_export_dir_(s, dng_dir, out_dir, expected, progress)
    finally:
        _show_markers(dng_dir, hidden)


def _bridge_export_dir_(s: Screen, dng_dir: Path, out_dir: Path, expected: int, progress=lambda f: None) -> int:
    """Bridge abre la carpeta de DNG, selecciona todo y exporta JPEG (calidad 12) a `out_dir` con
    Archivo → Exportar a → Exportación personalizada. Devuelve cuántos JPEG hay en `out_dir`."""
    log = s.log
    out_dir.mkdir(parents=True, exist_ok=True)
    for p in out_dir.glob("*-DxO*.jpg"):              # restos de un intento anterior a medias
        core.unlink_retry(p)
    before = {p.name for p in out_dir.glob("*.jpg")}
    stems = [p.stem for p in dng_dir.glob("*.dng")]
    bridge_directo.limpia(dng_dir)
    _open_bridge(s, dng_dir)
    log(f"Bridge: exportando JPEG a «{out_dir.name}»…")
    t0, reopened = time.time(), 0
    while True:                                       # las miniaturas tardan unos segundos (en frío, ~25 s)
        if s.should_stop():
            raise UIError("Cancelado.")
        _bridge_alive(s)
        _close_extra(s)                               # «Progreso de la exportación» de otra vez, avisos…
        boxes = s.ocr()
        en = _bridge_en(s, dng_dir.name)
        here = en or _bridge_here(boxes, dng_dir.name)
        thumbs = _thumbs(s, boxes, stems)
        if thumbs and here:
            break
        el = time.time() - t0
        if en and (el > 20 or el > 4 and (_bridge_items(boxes) or _bridge_items(s.ocr(scale=2)) or 0) >= len(stems)):
            break                                     # (está en su carpeta, aunque los nombres no se lean: con 3 fotos pasaba. Los menús no los necesitan)
        if el > 25 * (reopened + 1) and reopened < 2:  # un Bridge que aún arrancaba ignora la carpeta pedida
            reopened += 1
            _open_bridge(s, dng_dir)
        if el > 120:
            diag(s, "bridge-no-muestra-dng")         # (captura y lo leído, para ver qué había en pantalla)
            raise UIError("Bridge no muestra los DNG.")
        time.sleep(0.5)
    _bridge_wait_listed(s, len(stems))
    _bridge_select_all(s, thumbs, len(stems))
    directo = _bridge_preajuste(s, dng_dir, thumbs, len(stems))
    if not directo:
        _bridge_dialogo(s, out_dir, thumbs, len(stems))
    t0 = last_t = time.time()
    last_n = 0
    from rawflow.timing import Countdown, Pace
    pace = Pace(40)                              # (11-dic-2026) ritmo real de las últimas 40, sin el arranque de Bridge
    cuenta = Countdown()                         # (14-dic-2026) el «quedan» baja parejo, sin bailar con cada foto
    checked = 0.0
    away, moved = expected < LOOK_AWAY_MIN or _AWAY_BAD[0], False
    while True:                                  # vigilante: sin JPEG nuevo mucho más de lo normal → reintento
        if directo:
            before.difference_update(bridge_directo.recoge(dng_dir, out_dir, _jpeg_complete))
        new = [p for p in out_dir.glob("*.jpg") if p.name not in before]
        if len(new) >= expected and core.files_settled(new, 0.5):
            break
        if s.should_stop():
            raise UIError("Cancelado.")
        if len(new) != last_n:
            last_n, last_t = len(new), time.time()
            progress(last_n / max(1, expected))
            el = last_t - t0
            pace.add(last_n, last_t)
            per = pace.per() or (el / last_n if last_n else 0)
            falta = cuenta.update(per * (expected - last_n), time.monotonic()) if pace.per() else None
            log(f"Bridge: {last_n} de {expected} JPEG" + (f"  ·  quedan {_mmss(falta)}" if last_n and falta else ""))
            if last_n:
                live.set("bridge", f"{last_n:,} de {expected:,} JPEG  ·  {per:.1f} s/foto  ·  calidad 12")
                live.set_eta(core.STEP_IMG, falta if falta is not None else per * (expected - last_n))
            if last_n and not away:              # ya está exportando: que no prepare a la vez la carpeta entera
                away = True
                moved = _bridge_look_away(s, out_dir)
        per = (last_t - t0) / last_n if last_n else 0
        if time.time() - last_t > 5 and time.time() - checked > 5:   # (sin JPEG nuevo hace rato: ¿se colgó?)
            checked = time.time()
            _bridge_alive(s)
        if time.time() - last_t > (max(120, per * 8) if last_n else 5 * 60):
            if moved:                            # (por si fue eso: el intento siguiente, sin cambiarlo de carpeta)
                _AWAY_BAD[0] = True
            raise UIError(f"Bridge dejó de exportar ({last_n} de {expected}).")
        time.sleep(0.5)
    n = clean_exports(out_dir)
    time.sleep(1.0)
    _close_extra(s)                                   # la ventana de progreso que deja abierta
    bridge_directo.limpia(dng_dir)
    log(f"✓  Bridge: {n} JPEG en «{out_dir.name}».")
    live.set("bridge", "")
    return n


def _bridge_preajuste(s: Screen, dng_dir: Path, thumbs: list[dict], want: int) -> bool:
    """(31-dic-2026) Exporta con el preajuste «RawFlow» pedido por el menú (ver bridge_directo): ni diálogo, ni ratón, ni leer la calidad en pantalla.
    True si Bridge ya está en ello. False = que siga el diálogo de siempre (Bridge abierto de antes, sin el preajuste)."""
    if os.environ.get("RAWFLOW_SIN_MANOS") == "0":
        return False
    for _ in range(2):
        got = _bridge_menu(s, "Archivo", "Exportar a", bridge_directo.NOMBRE)
        if got != "gris":
            break
        _bridge_select_all(s, thumbs, want)              # (apagado: no hay fotos elegidas)
    if got != "ok":
        return False
    t0 = time.time()
    while time.time() - t0 < 20:                         # «ok» es que se lo ha pedido: se espera a verlo empezar (0,3 s, medido)
        if (dng_dir / bridge_directo.SUB).is_dir() or any("progreso de la exportacion" in norm(w["title"]) or "export progress" in norm(w["title"])
                                                          for w in ws.windows(exe=s.exe)):
            s.log("   (Bridge exporta con el preajuste «RawFlow», JPEG de calidad 12: una orden de su menú, sin ratón ni diálogos)")
            return True
        if s.should_stop():
            raise UIError("Cancelado.")
        time.sleep(0.2)
    s.log("   (Bridge no empezó con el preajuste «RawFlow»: sigo con su diálogo)")
    return False


def _bridge_dialogo(s: Screen, out_dir: Path, thumbs: list[dict], want: int) -> None:
    """Archivo → Exportar a → Exportación personalizada: carpeta, JPEG, calidad 12 y «Exportar», leyendo la pantalla."""
    _bridge_open_export(s, thumbs, want)
    # Guardar en → Carpeta específica → Explorar → ruta
    boxes = s.ocr()
    if not s.find("Carpeta específica", boxes=boxes):
        if not s.find("Guardar en", exact=True, boxes=boxes):          # «Opciones de guardado» está plegado: abrirlo
            og = s.wait("Opciones de guardado", timeout=5)
            s.click(og["x"] - 1.8 * og["h"], og["y"] + og["h"] / 2)
            time.sleep(0.7)
        s.tap("Ubicación del archivo original", timeout=8, after=0.8)
        s.tap("Carpeta específica", timeout=6, after=0.8)
    s.tap("Explorar", exact=True, timeout=10, after=1.2)
    _pick_folder(s, out_dir)
    # plegar «Opciones de guardado» para ver la calidad y ponerla en 12
    og = s.wait("Opciones de guardado", timeout=10)
    for _ in range(3):
        if not s.find("Guardar en", exact=True):
            break
        s.click(og["x"] - 1.8 * og["h"], og["y"] + og["h"] / 2)        # la flecha, a la izquierda del rótulo
        time.sleep(0.7)
    _bridge_unfold_format(s)
    fmt = s.wait("Formato", exact=True, timeout=10)
    jpeg_below = lambda bs: [b for b in bs if norm(b["t"]).strip() == "jpeg" and 0 < b["y"] - fmt["y"] < 4 * fmt["h"]]  # noqa: E731
    # 26-nov-2026 (prueba de 5 fotos, monitor de 1080p): «JPEG» no se leía a tamaño real dentro del desplegable; se
    # abría para elegirlo, la lista (letra pequeña) tampoco se leía y se quedaba ABIERTA tapando la calidad. Ahora
    # se mira también por trozos ×3 antes de tocar nada, y si hay que abrirla se elige «JPEG» DE LA LISTA y se
    # comprueba que se cerró.
    if not (jpeg_below(s.ocr()) or jpeg_below(s.ocr_tiles(3))):
        s.click(fmt["x"] + 8 * fmt["h"], fmt["y"] + 3 * fmt["h"])          # abre el desplegable
        time.sleep(0.8)
        for _ in range(3):
            bs = s.ocr_tiles(3)
            items = [b for b in bs if norm(b["t"]).strip() == "jpeg" and b["y"] - fmt["y"] > 3.5 * fmt["h"]]
            if items:
                s.click_box(min(items, key=lambda b: b["y"]), after=0.8)   # «JPEG» de la lista
            if not [b for b in s.ocr_tiles(3) if norm(b["t"]).strip() in ("tiff", "png")]:
                break                                                       # la lista ya se cerró
        else:                                   # sigue abierta: otro clic en el desplegable la cierra (sin cambiarlo)
            s.click(fmt["x"] + 8 * fmt["h"], fmt["y"] + 3 * fmt["h"])
            time.sleep(0.8)
    s.wait("Calidad de imagen", timeout=10)
    fast = _bridge_quality_fast(s)                   # (nº 203) ya estaba en 12 el evento anterior: una lectura
    num, top = fast if fast else _bridge_quality(s)
    if fast:
        s.log("   (Bridge: calidad JPEG en 12, como el evento anterior: una lectura)")
    if not (num and num["t"].strip() == "12" and top):
        _remember_q12(False)
        if not num:
            diag(s, "bridge-sin-calidad")
            raise UIError("No encuentro la calidad JPEG en el diálogo de Bridge.")
        s.click(num["x"] + num["w"] / 2, num["y"] + num["h"] / 2)
        time.sleep(0.3)
        s.keys("ctrl+a")
        s.type("12")
        s.keys("tab")
        time.sleep(0.8)
        num, top = _bridge_quality(s)
        if not (top or (num and num["t"].strip() == "12")):
            diag(s, "bridge-calidad-no-12")
            raise UIError("No pude poner la calidad JPEG en máxima en Bridge.")
    _remember_q12(True)
    go = _bridge_export_button(s)
    if not go:
        diag(s, "bridge-sin-boton-exportar")
        raise UIError("No encuentro el botón «Exportar» del diálogo de Bridge.")
    s.click_box(go, after=0.8)
    for _ in range(2):                           # ¿sigue abierto el diálogo «Exportar»? el clic no entró: otra vez
        time.sleep(2.5)
        if not any(norm(w["title"]).strip() == "exportar" for w in ws.windows(exe=s.exe)):
            break
        go = _bridge_export_button(s) or go
        s.click_box(go, after=0.8)


def close_app(exe: str, wait: float = 10) -> None:
    """Pide a la app que se cierre (como pulsar la X); no se fuerza: si pregunta algo, se queda abierta."""
    try:
        subprocess.run(["taskkill", "/IM", exe], capture_output=True, timeout=15,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:  # noqa: BLE001
        return
    t0 = time.time()
    # Hasta que el PROCESO sale, no solo su ventana: Bridge quita la ventana en ~1 s pero tarda ~2 s en salir, y si
    # se abría otra vez en ese hueco el arranque nuevo se perdía («no llegó a abrirse» y 120 s de espera; 24-nov-2026).
    while (ws.windows(exe=exe) or _running(exe)) and time.time() - t0 < wait:
        time.sleep(0.5)


def force_close(exe: str, wait: float = 15) -> bool:
    """(10-dic-2026, «Boda - 9 dic 2026») Cierra a la fuerza un programa que NO se cerró al pedírselo: uno colgado
    («No responde») no atiende la X, y close_app lo dejaba abierto. El Luminar colgado de las 07:54 seguía vivo una
    hora después y el Luminar nuevo no llegaba a abrirse. True = ya no queda ninguno."""
    if not _running(exe):
        return True
    try:
        subprocess.run(["taskkill", "/F", "/IM", exe], capture_output=True, timeout=15,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:  # noqa: BLE001
        return False
    t0 = time.time()
    while _running(exe) and time.time() - t0 < wait:
        time.sleep(0.5)
    return not _running(exe)


def _running(exe: str) -> bool:
    """¿Hay algún proceso con ese nombre?"""
    try:
        r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe}", "/NH", "/FO", "CSV"], capture_output=True,
                           timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **core.TEXT)
        return exe.lower() in r.stdout.lower()
    except Exception:  # noqa: BLE001
        return False


REPAIR_ROUNDS = 2      # vueltas de «rehacer en el momento» los JPEG que Bridge sacó sin Imagen


def _jpgs_without_imagen(out: Path, dngs: list[Path]) -> list[Path]:
    """JPEG de `out` de ESTOS DNG que no llevan las ediciones de Imagen."""
    want = {core.dng_base(q) for q in dngs}
    return core.without_imagen(p for p in (out.glob("*.jpg") if out.is_dir() else []) if p.stem.lower() in want)


def _repair_without_imagen(s: Screen, dng_dir: Path, out: Path, dngs: list[Path], progress=lambda f: None) -> None:
    """(9-dic-2026, «XV años»: Bridge sacó IMG_1408.jpg sin las ediciones de Imagen) Antes, el paso entero se
    repetía (cerrar Bridge, error, reabrir Imagen y el proyecto, Bridge en frío): 1,5 min y un «reintento» en la
    pantalla por UNA foto. Ahora, con Bridge aún abierto, se mira cada JPEG al momento; el malo va a «diagnostico»
    (como prueba, ver core.keep_bad_jpeg) y Bridge rehace SOLO esos. Si aun así queda alguno, lo para el candado
    del pipeline (como antes)."""
    for vuelta in range(1, REPAIR_ROUNDS + 1):
        bad = _jpgs_without_imagen(out, dngs)
        if not bad:
            return
        kept = [core.keep_bad_jpeg(p, dng_dir) for p in bad]
        names = ", ".join(p.name for p in bad[:3]) + ("…" if len(bad) > 3 else "")
        s.log(f"   (Bridge sacó {len(bad)} JPEG sin las ediciones de Imagen ({names}): "
              + ("guardado en «diagnostico»; " if any(kept) else "")
              + f"lo rehago ya con Bridge abierto, vuelta {vuelta} de {REPAIR_ROUNDS})")
        bridge_export(s, dng_dir, out, len(dngs), progress=lambda f: progress(0.8 + 0.2 * f))


def run(event_dir: Path, dng_subfolder: str, log: Log, should_stop=lambda: False, photo_type: str = "Bodas",
        out_dir: Path | None = None, progress=lambda f: None, charge_ok: bool = True) -> Path:
    """Todo el paso en Windows con la app: Imagen edita y descarga las ediciones a los DNG, y Bridge exporta los
    JPEG a `out_dir`. Lo que ya estaba hecho no se repite (ni se vuelve a pagar)."""
    event_dir = Path(event_dir)
    dng_dir = event_dir / dng_subfolder
    out = Path(out_dir) if out_dir else event_dir / core.IMAGEN_SUBFOLDER
    dngs = sorted(dng_dir.glob("*.dng"))
    _show_markers(dng_dir)                       # (marcas que dejó ocultas un RawFlow cerrado en plena exportación)
    from rawflow.timing import record                   # (4.26) en Windows no se anotaban: Imagen se estimaba 1 h 13, tardó 14 min
    nbytes = sum(p.stat().st_size for p in dngs)
    fresh = not (dng_dir / ".rawflow_imagen_ok").exists() and not (dng_dir / ".rawflow_imagen_proyecto").exists()
    t0 = time.monotonic()
    edit(event_dir, dng_subfolder, log, should_stop, photo_type=photo_type,
         progress=lambda f: progress(0.8 * f), charge_ok=charge_ok, warm_bridge=True)
    if fresh:                                    # solo una pasada entera (subir + editar + descargar) dice el tiempo
        record("imagen", len(dngs), nbytes, time.monotonic() - t0)
    falta = core.without_imagen(dngs)
    if falta:                                    # CANDADO: nunca a Bridge una foto sin las ediciones de Imagen
        raise UIError(f"{len(falta)} DNG sin las ediciones de Imagen: no se exportan.")
    close_app(EXE)
    t0 = time.monotonic()
    bs = Screen(log, should_stop, BRIDGE_EXE)
    k = bridge_export(bs, dng_dir, out, len(dngs), progress=lambda f: progress(0.8 + 0.2 * f))
    if k >= len(dngs):
        record("bridge", len(dngs), nbytes, time.monotonic() - t0)
    _repair_without_imagen(bs, dng_dir, out, dngs, progress)
    close_app(BRIDGE_EXE)
    bridge_directo.limpia(dng_dir)           # (lo que siguiera haciendo por su cuenta hasta cerrarse)
    import shutil
    shutil.rmtree(WARM_DIR, ignore_errors=True)
    return out


def bridge_only(event_dir: Path, dng_subfolder: str, log: Log, should_stop=lambda: False,
                out_dir: Path | None = None, progress=lambda f: None) -> Path:
    """Imagen AI DESACTIVADO: Bridge exporta los DNG tal cual (sin Imagen) a `out_dir`."""
    event_dir = Path(event_dir)
    dng_dir = event_dir / dng_subfolder
    out = Path(out_dir) if out_dir else event_dir / core.JPEG_SIN_SUBFOLDER
    bridge_export(Screen(log, should_stop, BRIDGE_EXE), dng_dir, out, len(list(dng_dir.glob("*.dng"))), progress)
    close_app(BRIDGE_EXE)
    bridge_directo.limpia(dng_dir)
    return out
