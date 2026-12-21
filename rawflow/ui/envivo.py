"""Lo que pasa en el monitor de trabajo, en vivo y grabado (solo Windows). 16-dic-2026, el usuario («graba un video de
lo que haces en cada paso»; «aplica todo» a las mejoras propuestas):

  · EN VIVO: la pantalla de proceso tapa el monitor de trabajo y no se veía qué hacía RawFlow en Imagen, Bridge o
    Luminar. Cada EVERY s se captura ese monitor (sin la pantalla de RawFlow: ws.capture la oculta solo en el
    instante de la captura) y la pantalla de proceso lo enseña en pequeño, «EN VIVO · Imagen AI», en lugar de la
    última foto, mientras una de esas apps tiene su ventana ahí.
  · GRABACIÓN: se guardan los últimos KEEP_S segundos (en pequeño, en memoria). Cuando algo falla (imagen_win.diag),
    junto a la captura de «diagnostico» queda un video .mp4 de lo que pasó ANTES del fallo (antes, una sola foto del
    momento final). Como mucho uno cada CLIP_GAP s y solo los CLIPS_KEEP más nuevos.

Arranca y para con el monitor de trabajo (winscreen.set_work). Nada de esto toca el disco salvo al guardar un video.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from pathlib import Path
from typing import Deque, Optional, Tuple

EVERY = 2.0                 # s entre capturas
KEEP_S = 300.0              # lo que se guarda para el video (los últimos 5 minutos)
SIDE = 960                  # ancho de lo guardado (960×540 en un monitor 16:9)
JPEG_Q = 70
CLIP_FPS = 4                # el video va al doble de rápido que la realidad (2 s por captura → 0,25 s)
CLIP_GAP = 60.0             # s mínimos entre dos videos (varios fallos seguidos son el mismo problema)
CLIPS_KEEP = 6              # videos que se quedan en «diagnostico»
LIVE_APPS = {"imagenai.exe": "Imagen AI", "adobe bridge.exe": "Bridge", "luminar": "Luminar",
             "cineslide": "CineSlide", "jpegmini": "JPEGmini", "pureraw": "DxO", "dxo": "DxO"}

_LOCK = threading.Lock()
_FRAMES: Deque[Tuple[float, bytes]] = deque(maxlen=int(KEEP_S / EVERY) + 1)
_STATE = {"thread": None, "run": False, "live": None, "app": "", "last_clip": 0.0}


def app_on_work(rect) -> str:
    """El nombre corto de la app del evento que tiene una ventana en el monitor de trabajo («Imagen AI»…), o ""."""
    from rawflow import winscreen as ws
    if rect is None:
        return ""
    for w in ws.windows():
        exe = (w.get("exe") or "").lower()
        name = next((v for k, v in LIVE_APPS.items() if exe.startswith(k)), "")
        if not name:
            continue
        x, y, ww, hh = w["rect"]
        cx, cy = x + ww / 2, y + hh / 2
        if rect[0] <= cx < rect[0] + rect[2] and rect[1] <= cy < rect[1] + rect[3] and ww > 300 and hh > 200:
            return name
    return ""


def _grab(rect) -> Optional[bytes]:
    """El monitor de trabajo en pequeño, en JPEG (None si no se pudo o salió vacío)."""
    import cv2
    import numpy as np
    from rawflow import winscreen as ws
    # (nunca ws.capture: con «Apagar monitores» puesto, una captura vacía los enciende un instante, y esto captura cada
    # 2 s durante horas; el usuario los quiere apagados hasta su Enter. Vacía = no se guarda, y ya.)
    _x, _y, w, h, data = ws._capture_hiding_ours(rect, 1)
    if ws._blank((0, 0, w, h, data)):
        return None
    a = np.frombuffer(data, np.uint8).reshape(h, w, 4)[:, :, :3]
    if w > SIDE:
        a = cv2.resize(a, (SIDE, round(h * SIDE / w)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", a, [cv2.IMWRITE_JPEG_QUALITY, JPEG_Q])
    return buf.tobytes() if ok else None


SLOW_EVERY = 5.0            # (20-dic-2026, MEJORAS-400 nº 255 y 256) s entre capturas cuando no hace falta más
LONG_S = 600.0              # la misma app en el monitor más de 10 min: un paso largo (DxO, Luminar exportando…)


def interval(app: str, same_for: float) -> float:
    """(nº 255 y 256) Cada cuánto capturar: cada EVERY s mientras una app del evento cambia de pantalla (se ve qué
    pulsa RawFlow); cada SLOW_EVERY s si no hay ninguna en el monitor de trabajo (Retouch4me trabaja sin ventana: la
    tarjeta gráfica va al 99 % y no hay nada que ver) o si lleva más de 10 min la misma (un paso largo)."""
    if not app or same_for >= LONG_S:
        return SLOW_EVERY
    return EVERY


def _loop() -> None:
    from rawflow import winscreen as ws
    since = (None, time.time())                       # (app, desde cuándo está)
    while _STATE["run"]:
        t0 = time.time()
        rect = ws.WORK[0]
        try:
            if rect is not None:
                app = app_on_work(rect)
                jpg = _grab(rect)
                if jpg:
                    with _LOCK:
                        _FRAMES.append((t0, jpg))
                        _STATE["live"] = (t0, jpg)
                        _STATE["app"] = app
        except Exception:  # noqa: BLE001  (una captura que falla no para nada)
            pass
        cur = _STATE.get("app", "")
        if cur != since[0]:
            since = (cur, t0)
        time.sleep(max(0.2, interval(cur, t0 - since[1]) - (time.time() - t0)))


def start() -> None:
    import sys
    if sys.platform != "win32":
        return
    with _LOCK:
        _STATE["run"] = True
        th = _STATE["thread"]
        if th is not None and th.is_alive():
            return
        _FRAMES.clear()
        th = threading.Thread(target=_loop, daemon=True, name="rawflow-en-vivo")
        _STATE["thread"] = th
    th.start()


def stop() -> None:
    with _LOCK:
        _STATE["run"] = False
        _STATE["live"], _STATE["app"] = None, ""


def live(max_age: float = 3 * EVERY) -> Optional[Tuple[float, bytes, str]]:
    """(cuándo, JPEG, app) de la última captura si es reciente y una app del evento está en el monitor de trabajo."""
    with _LOCK:
        lv, app = _STATE["live"], _STATE["app"]
    if not lv or not app or time.time() - lv[0] > max_age:
        return None
    return lv[0], lv[1], app


def save_clip(stem: Path, frames=None) -> Optional[Path]:
    """Guarda `stem`.mp4 con lo grabado (los últimos KEEP_S s), con la hora en cada imagen. None si no hay nada, si
    hace menos de CLIP_GAP s del último o si falla. Deja solo los CLIPS_KEEP videos más nuevos de esa carpeta."""
    if frames is None:
        with _LOCK:
            if time.time() - _STATE["last_clip"] < CLIP_GAP:
                return None
            frames = list(_FRAMES)
    if len(frames) < 2:
        return None
    try:
        import cv2
        import numpy as np
        out = Path(str(stem) + ".mp4")
        first = cv2.imdecode(np.frombuffer(frames[0][1], np.uint8), cv2.IMREAD_COLOR)
        h, w = first.shape[:2]
        vw = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"mp4v"), CLIP_FPS, (w, h))
        if not vw.isOpened():
            return None
        try:
            for t, jpg in frames:
                im = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
                if im is None:
                    continue
                if im.shape[:2] != (h, w):
                    im = cv2.resize(im, (w, h))
                txt = time.strftime("%H:%M:%S", time.localtime(t))
                cv2.putText(im, txt, (12, h - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 4, cv2.LINE_AA)
                cv2.putText(im, txt, (12, h - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 1, cv2.LINE_AA)
                vw.write(im)
        finally:
            vw.release()
        with _LOCK:
            _STATE["last_clip"] = time.time()
        for old in sorted(out.parent.glob("*.mp4"))[:-CLIPS_KEEP]:
            old.unlink(missing_ok=True)
        return out if out.exists() and out.stat().st_size > 0 else None
    except Exception:  # noqa: BLE001
        return None
