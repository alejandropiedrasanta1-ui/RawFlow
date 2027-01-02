"""Ver y tocar la pantalla en Windows (lo que en Mac hace tools/rfui): leer el texto que hay a la vista con el OCR
de Windows, hacer clic, escribir y mandar atajos.

Las apps que maneja RawFlow (ImagenAI, Adobe Bridge) no dejan leer sus botones por accesibilidad (medido el
23-nov-2026: la ventana de ImagenAI solo expone un panel vacío, incluso con --force-renderer-accessibility), así que
se leen como en el Mac: captura de pantalla + OCR, y los botones se encuentran por su rótulo, no por coordenadas.

Todo va en píxeles reales del escritorio virtual (varias pantallas, también con coordenadas negativas). Los clics y
teclas se mandan con SendInput: llevan la marca «inyectado», así que no cuentan para el «Esc ×3» que escucha
rawflow/winlock.py (el ratón y el teclado físicos ya no se bloquean).
"""
from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
from ctypes import wintypes

if sys.platform == "win32":
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND      # (sin esto, un identificador de ventana alto salía negativo)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_DPI = [False]
_ENGINE: list = []
_LOCK = threading.Lock()


def dpi_aware() -> None:
    """Píxeles reales (sin el escalado de Windows). En RawFlow ya lo pone Qt; fuera de Qt (pruebas) se pone aquí."""
    if _DPI[0]:
        return
    _DPI[0] = True
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))      # PER_MONITOR_AWARE_V2
    except Exception:  # noqa: BLE001
        pass


def virtual_rect() -> tuple[int, int, int, int]:
    """(x, y, ancho, alto) de todas las pantallas juntas."""
    g = user32.GetSystemMetrics
    return g(76), g(77), g(78), g(79)


# ------------------------------------------------------------------ captura
class _BMI(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


# ---- ventanas de RawFlow que no deben salir en SUS capturas (30-nov-2026, el usuario: «no me deja tomarle captura»
# a la pantalla de proceso). Antes quedaban fuera de TODA captura (también de las de la persona: Win+Shift+S salía
# negro). Ahora solo se ocultan durante el instante de cada captura de RawFlow (medido: el cambio vale al momento, 0 ms)
# y el resto del tiempo se pueden capturar como cualquier ventana.
_HIDDEN: set = set()
_CAPLOCK = threading.Lock()


def hide_in_captures(hwnd: int) -> None:
    """Esta ventana de RawFlow no sale en las capturas que hace RawFlow para leer las apps (sí en las de la persona)."""
    if sys.platform != "win32" or not hwnd:
        return
    _HIDDEN.add(int(hwnd))
    _affinity(int(hwnd), 0)                       # (por si estaba excluida de todas las capturas)


def _affinity(hwnd: int, value: int) -> bool:
    try:
        user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
        return bool(user32.SetWindowDisplayAffinity(hwnd, value))
    except Exception:  # noqa: BLE001
        return False


def _hide_ours(on: bool) -> None:
    user32.IsWindow.argtypes = [wintypes.HWND]
    for h in list(_HIDDEN):
        if not user32.IsWindow(h):
            _HIDDEN.discard(h)
            continue
        _affinity(h, 0x11 if on else 0)           # WDA_EXCLUDEFROMCAPTURE / WDA_NONE


# ---- «Apagar monitores» (30-nov-2026, el usuario: «que se apaguen para ahorrar luz, no un fondo negro; si quiero que
# vuelvan a prender, presiono Enter»). Se apagan de verdad (SC_MONITORPOWER). Medido ese día: con los monitores
# apagados Windows sigue dibujando y la captura sale igual; aun así, por prudencia (26-nov-2026: con la pantalla
# apagada por inactividad Luminar salió en blanco), ANTES de cada captura de RawFlow se encienden y se espera 1,5 s;
# a los 45 s sin capturas (y sin que la persona toque nada) se vuelven a apagar. Así, en DxO y Retouch4me (horas)
# quedan apagados, y en Imagen, Bridge y Luminar se encienden solo mientras RawFlow mira. ENTER (de la persona)
# los enciende y termina el modo. Mover el ratón los enciende (Windows) pero el modo sigue: a los 45 s, otra vez off.
# 9-dic-2026 (el usuario: «se vuelven a prender… deben estar apagados hasta que yo toque Enter; si sale un error,
# notifica, pero no enciende el monitor»). Se encendían antes de cada captura (Imagen/Bridge/Luminar: cientos), con
# cada clic o tecla de RawFlow (Windows despierta la pantalla con cualquier entrada) y al acabar el evento. Ahora:
# las capturas se hacen con los monitores apagados (medido el 30-nov: salen igual); si algo los despierta (un clic de
# RawFlow, mover el ratón) se apagan otra vez al momento; al terminar el evento, bien o con error, siguen apagados.
# SOLO el Enter de la persona los enciende. Única excepción: si una captura sale vacía (Windows dejó de dibujar), se
# encienden lo justo para repetirla y se apagan en seguida.
MON_MODE = [False]          # el modo está puesto
_MON_DARK = [False]         # RawFlow los quiere apagados (todo el modo, salvo el instante de una captura vacía)
_MON_OFF_T = [0]            # GetTickCount del último «apagar»
REOFF_MS = 300              # tras algo que los despierta, se apagan otra vez (como mucho ~3 veces por segundo)
WAKE_WAIT_S = 1.5


def _monitors_power_off() -> None:
    if _LIT[0]:                                           # (5.05) Luminar trabajando: se apagan cuando acabe
        return
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2)      # HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER, apagar
    _MON_DARK[0] = True
    _MON_OFF_T[0] = kernel32.GetTickCount()


def _last_input_tick() -> int:
    """GetTickCount de la última entrada (de la persona o de RawFlow)."""
    lii = _LII(ctypes.sizeof(_LII), 0)
    user32.GetLastInputInfo(ctypes.byref(lii))
    return lii.dwTime


def _woken_since_off(now: int, last_input: int) -> bool:
    """¿Hubo una entrada (que despierta los monitores) después del último «apagar», y ya pasó REOFF_MS de ese
    apagado? Cuentas en GetTickCount (vuelve a 0 a los 49 días: todo con & 0xFFFFFFFF)."""
    since_off = (now - _MON_OFF_T[0]) & 0xFFFFFFFF
    input_after_off = ((last_input - _MON_OFF_T[0]) & 0xFFFFFFFF) < 0x80000000 and last_input != _MON_OFF_T[0]
    return input_after_off and since_off >= REOFF_MS


def _monitors_wake() -> None:
    """Enciende los monitores: la orden de encender y un movimiento de ratón de 1 px (y de vuelta), que es lo que
    Windows atiende siempre (10-dic-2026); luego se espera a que se vean. (Antes, mover el cursor «al mismo sitio»:
    eso Windows no lo cuenta como entrada y a veces no encendía nada.)"""
    if not _MON_DARK[0]:
        return
    _MON_DARK[0] = False
    try:
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.PostMessageW(0xFFFF, 0x0112, 0xF170, wintypes.LPARAM(-1).value)     # SC_MONITORPOWER, encender
        _nudge_mouse()
    except Exception:  # noqa: BLE001
        pass
    time.sleep(WAKE_WAIT_S)


# ---- (20-dic-2026, el usuario: «toqué el teclado, el mouse y nunca se encendieron… al tocar cualquier tecla o
# cualquier clic, derecho o izquierdo, debe encender automáticamente la pantalla») Antes solo valía ENTER, y además
# mirado cada 30 ms: con el procesador al 100 % (Bridge exportando) el hilo llegaba tarde, la pulsación se perdía y,
# como «algo los despertó», se volvían a APAGAR al momento. Ahora los enciende (y termina el modo) CUALQUIER tecla,
# CUALQUIER botón del ratón o mover el ratón de verdad (MOVE_PX; un temblor del sensor no), y también cuenta una
# pulsación corta que cayó entre dos miradas. Lo que manda RawFlow (clics, teclas, su cursor) no cuenta.
MOVE_PX = 40                # la persona movió el ratón al menos esto
OWN_MS = 600                # lo que pasa hasta esto después de un envío de RawFlow es de RawFlow
_CUR_T = [0]                # GetTickCount de la última vez que RawFlow colocó el cursor (SetCursorPos)
_PERSON = {"base": (0, 0), "poll": 0}
_VKS = tuple(range(1, 255))


def _key_states() -> list[int]:
    return [user32.GetAsyncKeyState(vk) for vk in _VKS]       # (todas: leerlas borra su «pulsada desde la otra vez»)


def _touched(now: int, gap: int, own_age: int, states, pos, base) -> bool:
    """¿La persona tocó el teclado o el ratón? `states`: GetAsyncKeyState de cada tecla y botón; `gap`: ms desde la
    mirada anterior; `own_age`: ms desde lo último que mandó RawFlow."""
    if own_age < OWN_MS:
        return False
    if any(s & 0x8000 for s in states):                       # apretada ahora mismo
        return True
    if gap <= 2000 and any(s & 1 for s in states):            # pulsada y soltada entre dos miradas
        return True
    return abs(pos[0] - base[0]) + abs(pos[1] - base[1]) >= MOVE_PX


def _person_arm() -> None:
    """Al poner el modo: se espera a que se suelte el clic del botón «Apagar monitores» (o la tecla) y se parte de ahí."""
    end = time.time() + 2.0
    while time.time() < end and any(s & 0x8000 for s in _key_states()):
        time.sleep(0.03)
    _key_states()
    _PERSON["base"], _PERSON["poll"] = cursor_pos(), kernel32.GetTickCount()


def _person_touched() -> bool:
    now = kernel32.GetTickCount()
    gap = (now - _PERSON["poll"]) & 0xFFFFFFFF
    _PERSON["poll"] = now
    states, pos = _key_states(), cursor_pos()
    # (21-dic-2026, revisión) lo de RawFlow se mira DESPUÉS de leer teclas y cursor: un clic suyo que cayera mientras
    # se leían (unos ms, cada 30 ms, cientos por evento) contaba como de la persona y encendía los monitores
    now2 = kernel32.GetTickCount()
    own_age = min((now2 - _OURS[0]) & 0xFFFFFFFF, (now2 - _CUR_T[0]) & 0xFFFFFFFF)
    hit = _touched(now, gap, own_age, states, pos, _PERSON["base"])
    if own_age < OWN_MS:
        _PERSON["base"] = pos                                 # (el cursor lo acaba de mover RawFlow)
    return hit


# ---- (5.05) Pantallas ENCENDIDAS mientras trabaja Luminar. 10-dic-2026, medido: su interfaz es Chromium (CEF) y
# con las pantallas apagadas no dibuja nada: ventana en blanco, 0 % de CPU, la tarjeta libre, y así se queda (el
# paso 6 de «Boda - 5 dic» falló 6 veces, 22:39-23:46). Con ellas encendidas, el mismo Luminar abrió en 11 s.
# Pasaba con «Apagar monitores» y también cuando Windows las apagó solo: el evento empezó a las 23:32 tras 16 min
# sin tocar el PC (Windows las apaga a los 15), y SetThreadExecutionState(ES_DISPLAY_REQUIRED) de full_speed() impide
# que se apaguen pero NO enciende las que ya lo están. Un movimiento de ratón de 1 px (y de vuelta) sí.
_LIT = [0]                  # pasos que necesitan las pantallas encendidas ahora mismo (Luminar)


def _nudge_mouse() -> None:
    """1 px a la derecha y de vuelta (SendInput relativo): Windows enciende las pantallas; el puntero no se mueve."""
    for dx in (1, -1):
        _send(_INPUT(0, _U(mi=_MI(dx, 0, 0, 0x0001, 0, None))))     # INPUT_MOUSE, MOUSEEVENTF_MOVE
        time.sleep(0.05)


class displays_on:
    """`with displays_on():` las pantallas se encienden al entrar (si estaban apagadas, por «Apagar monitores» o por
    Windows) y no se apagan hasta salir; al salir, si «Apagar monitores» sigue puesto, se apagan otra vez."""

    def __enter__(self):
        if sys.platform == "win32":
            _LIT[0] += 1
            if os.environ.get("RAWFLOW_SIN_APPS") == "1":       # (las pruebas: ni ratón ni espera)
                return self
            try:
                _MON_DARK[0] = False
                _nudge_mouse()
                time.sleep(WAKE_WAIT_S)
            except Exception:  # noqa: BLE001
                pass
        return self

    def __exit__(self, *_exc):
        if sys.platform == "win32":
            _LIT[0] = max(0, _LIT[0] - 1)
            if not _LIT[0] and MON_MODE[0]:
                try:
                    _monitors_power_off()
                except Exception:  # noqa: BLE001
                    pass
        return False


MON_EVENTS: list = []      # (20-dic-2026, MEJORAS-400 nº 166) [(hora, «apagados»/«encendidos»)]: la ventana principal
#                            los pasa al registro (desde su hilo: el de los monitores no escribe en la interfaz)


def drain_mon_events() -> list:
    """Lo anotado desde la última vez (y se vacía)."""
    out = MON_EVENTS[:]
    del MON_EVENTS[:len(out)]
    return out


def monitors_off() -> None:
    """Pone el modo «monitores apagados» (hasta que la persona toque una tecla o un botón del ratón, o lo mueva)."""
    if sys.platform != "win32" or MON_MODE[0]:
        if MON_MODE[0]:
            _monitors_power_off()
        return
    MON_MODE[0] = True
    MON_EVENTS.append((time.strftime("%H:%M:%S"), "apagados"))     # (20-dic-2026, nº 166) para el registro
    threading.Thread(target=_mon_loop, daemon=True, name="monitores-apagados").start()
    time.sleep(0.4)                                       # (que se suelte el clic del botón: si no, los enciende)
    _monitors_power_off()


def monitors_on() -> None:
    """Fin del modo: se encienden y se quedan encendidos. Solo porque la PERSONA tocó el teclado o el ratón."""
    if not MON_MODE[0]:
        return
    MON_MODE[0] = False
    MON_EVENTS.append((time.strftime("%H:%M:%S"), "encendidos"))   # (nº 166)
    _monitors_wake()


def _mon_loop() -> None:
    try:
        _person_arm()
    except Exception:  # noqa: BLE001
        pass
    while MON_MODE[0]:
        time.sleep(0.03)                                  # cada 30 ms: una pulsación normal dura ~80-120 ms
        try:
            if _person_touched():
                monitors_on()
                return
            # un clic o una tecla de RawFlow (o un temblor del ratón): Windows los despierta. Otra vez apagados.
            if _MON_DARK[0] and _woken_since_off(kernel32.GetTickCount(), _last_input_tick()):
                _monitors_power_off()
        except Exception:  # noqa: BLE001
            pass


def _blank(shot) -> bool:
    """¿La captura salió vacía (toda del mismo color)? Solo en una grande: un trozo pequeño liso es normal."""
    _x, _y, w, h, data = shot
    if w * h < 300 * 200 or len(data) < 4:
        return False
    return data.count(data[:4]) * 4 == len(data)


def capture(rect: tuple[int, int, int, int] | None = None, scale: int = 1) -> tuple[int, int, int, int, bytes]:
    """Captura (x, y, ancho, alto) del escritorio → (x, y, ancho, alto, BGRA de arriba abajo). Con `scale` > 1 la
    imagen sale ampliada (ancho y alto × scale): la letra pequeña de algunas apps se lee mucho mejor así. Las
    ventanas de RawFlow (pantalla de proceso, «Parar»…) se ocultan solo durante la captura. Con «Apagar monitores»
    puesto, se captura con ellos apagados; solo si sale vacía se encienden un instante (ver MON_MODE)."""
    shot = _capture_hiding_ours(rect, scale)
    if MON_MODE[0] and _MON_DARK[0] and _blank(shot):
        try:
            _monitors_wake()
            shot = _capture_hiding_ours(rect, scale)
        finally:
            if MON_MODE[0]:
                _monitors_power_off()
    return shot


def _capture_hiding_ours(rect, scale: int):
    with _CAPLOCK:
        if _HIDDEN:
            _hide_ours(True)
        try:
            return _capture(rect, scale)
        finally:
            if _HIDDEN:
                _hide_ours(False)


def _capture(rect: tuple[int, int, int, int] | None = None, scale: int = 1) -> tuple[int, int, int, int, bytes]:
    dpi_aware()
    x, y, sw, sh = rect or virtual_rect()
    w, h = sw * scale, sh * scale
    for f, res, args in ((user32.GetDC, wintypes.HDC, [wintypes.HWND]),
                         (gdi32.CreateCompatibleDC, wintypes.HDC, [wintypes.HDC]),
                         (gdi32.CreateCompatibleBitmap, wintypes.HBITMAP, [wintypes.HDC, ctypes.c_int, ctypes.c_int]),
                         (gdi32.SelectObject, wintypes.HGDIOBJ, [wintypes.HDC, wintypes.HGDIOBJ])):
        f.restype, f.argtypes = res, args
    gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    gdi32.StretchBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HDC,
                                 ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    gdi32.SetStretchBltMode.argtypes = [wintypes.HDC, ctypes.c_int]
    gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                                ctypes.c_void_p, wintypes.UINT]
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    sdc = user32.GetDC(None)
    mdc = gdi32.CreateCompatibleDC(sdc)
    bmp = gdi32.CreateCompatibleBitmap(sdc, w, h)
    old = gdi32.SelectObject(mdc, bmp)
    try:
        if scale == 1:
            gdi32.BitBlt(mdc, 0, 0, w, h, sdc, x, y, 0x00CC0020 | 0x40000000)  # SRCCOPY | CAPTUREBLT
        else:
            gdi32.SetStretchBltMode(mdc, 4)                                    # HALFTONE: ampliación suavizada
            gdi32.StretchBlt(mdc, 0, 0, w, h, sdc, x, y, sw, sh, 0x00CC0020 | 0x40000000)
        bmi = _BMI(ctypes.sizeof(_BMI), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)        # alto negativo: de arriba abajo
        buf = ctypes.create_string_buffer(w * h * 4)
        gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
        return x, y, w, h, buf.raw
    finally:
        gdi32.SelectObject(mdc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mdc)
        user32.ReleaseDC(None, sdc)


def wait_stable(rect: tuple[int, int, int, int] | None, min_s: float = 1.0, max_s: float = 4.0,
                settle: float = 0.8, should_stop=None) -> float:
    """5-dic-2026 (4.65, mejora 9): en vez de esperar un tiempo FIJO a que una app «termine de dibujar», se espera a
    que esa zona de la pantalla deje de cambiar `settle` s seguidos (mínimo `min_s`, como mucho `max_s`: nunca más
    que la espera fija de antes). Con algo que se mueve sin parar (un indicador de carga), espera lo de antes.
    Devuelve los segundos esperados."""
    import zlib
    t0 = time.monotonic()
    last, since = None, t0
    while True:
        now = time.monotonic()
        el = now - t0
        if el >= max_s:
            return el
        if should_stop is not None and should_stop():
            return el
        try:
            _x, _y, _w, _h, px = capture(rect)
            sig = zlib.crc32(memoryview(px)[::61].tobytes())         # una muestra de la imagen basta
        except Exception:  # noqa: BLE001  (sin poder mirar: la espera de siempre)
            time.sleep(max(0.0, max_s - el))
            return max_s
        if sig != last:
            last, since = sig, now
        elif now - since >= settle and el >= min_s:
            return el
        time.sleep(0.2)


def save_png(path: str, shot) -> None:
    """Guarda una captura como PNG (solo para diagnóstico; sin dependencias)."""
    import struct
    import zlib
    _x, _y, w, h, bgra = shot
    rows = bytearray()
    mv = memoryview(bgra)
    for r in range(h):
        row = bytearray(mv[r * w * 4:(r + 1) * w * 4])
        row[0::4], row[2::4] = row[2::4], row[0::4]                 # BGRA → RGBA
        row[3::4] = b"\xff" * w
        rows += b"\x00" + row

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(bytes(rows), 3)) + chunk(b"IEND", b""))


# ------------------------------------------------------------------ OCR
def _engine():
    if not _ENGINE:
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine
        eng = None
        for tag in ("es-MX", "es-ES", "es"):                        # las apps están en español
            try:
                lang = Language(tag)
                if OcrEngine.is_language_supported(lang):
                    eng = OcrEngine.try_create_from_language(lang)
                    if eng:
                        break
            except Exception:  # noqa: BLE001
                continue
        eng = eng or OcrEngine.try_create_from_user_profile_languages()
        if eng is None:
            raise RuntimeError("Windows no tiene ningún idioma de OCR instalado (Configuración → Hora e idioma → Idioma).")
        _ENGINE.append(eng)
    return _ENGINE[0]


def _recognize(w: int, h: int, bgra: bytes):
    import asyncio
    from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.storage.streams import DataWriter
    dw = DataWriter()
    dw.write_bytes(bgra)
    bmp = SoftwareBitmap.create_copy_with_alpha_from_buffer(dw.detach_buffer(), BitmapPixelFormat.BGRA8, w, h,
                                                            BitmapAlphaMode.IGNORE)

    async def go():
        return await _engine().recognize_async(bmp)
    return asyncio.run(go())


TILE_W, TILE_H, TILE_OVER = 1500, 820, 140


def _crop(w: int, bgra: bytes, x: int, y: int, cw: int, ch: int) -> bytes:
    mv = memoryview(bgra)
    return b"".join(mv[(y + r) * w * 4 + x * 4:(y + r) * w * 4 + (x + cw) * 4] for r in range(ch))


def _lines(res, x0: float, y0: float) -> list[dict]:
    """Las palabras de un mismo renglón se juntan solo si están pegadas: dos botones en la misma fila
    («Cancelar» … «Guardar») salen por separado."""
    out: list[dict] = []
    for line in res.lines:
        grupo: list = []

        def cerrar():
            if grupo:
                xs = min(g[1] for g in grupo)
                ys = min(g[2] for g in grupo)
                xe = max(g[1] + g[3] for g in grupo)
                ye = max(g[2] + g[4] for g in grupo)
                out.append({"t": " ".join(g[0] for g in grupo), "x": x0 + xs, "y": y0 + ys, "w": xe - xs, "h": ye - ys})
                grupo.clear()
        for wd in line.words:
            r = wd.bounding_rect
            if grupo:
                px, _py, pw, ph = grupo[-1][1:]
                if r.x - (px + pw) > max(ph, r.height) * 1.1:       # hueco grande: es otro rótulo
                    cerrar()
            grupo.append((wd.text, r.x, r.y, r.width, r.height))
        cerrar()
    return out


def ocr(rect: tuple[int, int, int, int] | None = None, shot=None, scale: int = 1) -> list[dict]:
    """Texto a la vista → [{"t", "x", "y", "w", "h"}] en píxeles del escritorio.
    Una ventana grande se lee por trozos solapados: el OCR de Windows se deja rótulos (medido: en una ventana de
    3462×1462 no veía «Atrás» ni «Siguiente» del pie del diálogo; leyendo esa franca aparte, sí)."""
    if scale > 1 and shot is None:                     # leer ampliado y devolver las cajas en píxeles reales
        x0, y0, w, h, bgra = capture(rect, scale)
        out = ocr(shot=(0, 0, w, h, bgra))
        return [{"t": b["t"], "x": x0 + b["x"] / scale, "y": y0 + b["y"] / scale, "w": b["w"] / scale,
                 "h": b["h"] / scale} for b in out]
    with _LOCK:
        x0, y0, w, h, bgra = shot or capture(rect)
        if w <= TILE_W * 1.15 and h <= TILE_H * 1.15:
            return _lines(_recognize(w, h, bgra), x0, y0)
        nx = max(1, -(-(w - TILE_OVER) // (TILE_W - TILE_OVER)))
        ny = max(1, -(-(h - TILE_OVER) // (TILE_H - TILE_OVER)))
        tw, th = -(-(w + (nx - 1) * TILE_OVER) // nx), -(-(h + (ny - 1) * TILE_OVER) // ny)
        found: list[dict] = []
        for j in range(ny):
            for i in range(nx):
                tx = min(max(0, i * (tw - TILE_OVER)), w - tw)
                ty = min(max(0, j * (th - TILE_OVER)), h - th)
                found += _lines(_recognize(tw, th, _crop(w, bgra, tx, ty, tw, th)), x0 + tx, y0 + ty)
    # en los solapes un rótulo sale dos veces (o cortado en uno de los trozos): se queda el más largo
    found.sort(key=lambda b: -len(b["t"]))
    out: list[dict] = []
    for b in found:
        dup = False
        for o in out:
            ix = min(b["x"] + b["w"], o["x"] + o["w"]) - max(b["x"], o["x"])
            iy = min(b["y"] + b["h"], o["y"] + o["h"]) - max(b["y"], o["y"])
            if ix > 0 and iy > 0 and ix * iy > 0.5 * b["w"] * b["h"]:
                dup = True
                break
        if not dup:
            out.append(b)
    out.sort(key=lambda b: (b["y"], b["x"]))
    return out

# ------------------------------------------------------------------ ratón y teclado
class _MI(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_void_p)]


class _KI(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_void_p)]


class _U(ctypes.Union):
    _fields_ = [("mi", _MI), ("ki", _KI)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def _send(*inputs: _INPUT) -> None:
    wall_off()                                       # (con el ratón encerrado en el otro monitor, el clic caería en mal sitio)
    arr = (_INPUT * len(inputs))(*inputs)
    _OURS[0] = kernel32.GetTickCount()            # (21-dic-2026) también ANTES: SendInput suelta el GIL y otro hilo
    user32.SendInput(len(inputs), arr, ctypes.sizeof(_INPUT))   # podía mirar el ratón con el clic a medias
    _OURS[0] = kernel32.GetTickCount()            # lo último que «tocó» el equipo fue RawFlow, no la persona


# ------------------------------------------------------------------ modo tranquilo (26-nov-2026, pedido del usuario)
# «Usa el monitor del lado izquierdo… todo abajo de la pantalla de proceso… y el otro monitor libre, que pueda
# manejar el mouse sin que me lo andes cambiando». Con QUIET:
#   · WORK: el monitor de trabajo (el de la pantalla de proceso). Las apps que maneja RawFlow (y sus diálogos) se
#     llevan y se maximizan AHÍ, debajo de la pantalla de proceso (que no sale en las capturas: se leen igual).
#   · antes de cada clic se espera a que la persona no esté moviendo el ratón ni tecleando, y el cursor vuelve al
#     instante a donde estaba;
#   · el teclado se le devuelve a su ventana en cuanto RawFlow lleva un rato sin tocar nada (o en cuanto ella mueve
#     el ratón o teclea), para que lo que escriba no acabe en Luminar.
QUIET = [False]
WORK: list[tuple[int, int, int, int] | None] = [None]      # (x, y, ancho, alto) en píxeles reales
APP_EXES: set = set()                                          # .exe que maneja RawFlow (en minúsculas)
_OURS = [0]                                                    # GetTickCount de lo último que mandó RawFlow
IDLE_MS = 400                                                  # quieto al menos esto antes de un clic
GIVE_BACK_S = 3.0                                              # sin acciones de RawFlow esto → teclado a la persona
# (revisión 26-nov-2026: con 0,6-2 s y «en cuanto mueva el ratón» se cerraban los menús ENTRE dos pasos —Archivo →
# Exportar a—. Ahora solo tras 3 s sin acciones y nunca con un menú abierto; si la persona TECLEA con una app de
# RawFlow delante, winlock se traga la tecla y pide give_back_now(): eso protege de verdad.)
_FOCUS = {"user": None, "last": 0.0, "thread": None, "busy": 0, "past": []}   # past: sus últimas ventanas, la de ahora 1.ª
_FLOCK = threading.RLock()                                     # nada de devolver el teclado a mitad de una acción
if sys.platform == "win32":
    kernel32.GetTickCount.restype = wintypes.DWORD             # (era c_long: negativo tras 24,8 días encendido)
_MODS = (0x01, 0x02, 0x04, 0x10, 0x11, 0x12, 0x5B, 0x5C)       # botones del ratón · Mayús · Ctrl · Alt · Windows


def monitors() -> list[tuple[int, int, int, int]]:
    """Rectángulos (x, y, ancho, alto) de cada monitor, en píxeles reales, de izquierda a derecha."""
    dpi_aware()
    out: list[tuple[int, int, int, int]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    def each(_h, _dc, r, _l):
        out.append((r.contents.left, r.contents.top, r.contents.right - r.contents.left,
                    r.contents.bottom - r.contents.top))
        return True
    user32.EnumDisplayMonitors(None, None, each, 0)
    return sorted(out)


def set_work(rect: tuple[int, int, int, int] | None, quiet: bool = True) -> None:
    with _FLOCK:
        WORK[0] = rect
        QUIET[0] = bool(quiet and rect)
        _FOCUS["user"], _FOCUS["last"], _FOCUS["busy"], _FOCUS["past"] = None, 0.0, 0, []
        _SAVED[0] = None
        th = _AWAY.get("thread")
        if QUIET[0] and sys.platform == "win32" and not (th and th.is_alive()):
            th = threading.Thread(target=_away_loop, daemon=True, name="tus-ventanas-en-tu-monitor")
            _AWAY["thread"] = th
            th.start()
    if QUIET[0]:                                     # (9-dic-2026) y cada ventana nueva, a su monitor al aparecer
        _hook_start()
    else:
        _hook_stop()
    try:                                             # (16-dic-2026) «EN VIVO» y el video de antes de un fallo
        from rawflow import envivo
        envivo.start() if rect else envivo.stop()
    except Exception:  # noqa: BLE001
        pass


# ---- tus ventanas, en tu monitor (27-nov-2026, el usuario: «no permitas que Google u otras carpetas que use vayan al
# otro monitor mientras esté corriendo»). Windows abre las ventanas nuevas en el monitor «activo», y durante el evento
# ése es el de trabajo (ahí están las apps que maneja RawFlow): Chrome o una carpeta acababan debajo de la pantalla de
# proceso. Mientras dura el evento, la ventana de un programa de la persona que cae en el monitor de trabajo vuelve
# sola al monitor libre, del mismo tamaño (maximizada si lo estaba). Nunca mientras la arrastra con el ratón.
_AWAY = {"thread": None}
AWAY_EVERY = 0.5
EVENT_APPS = ("pureraw", "dxo", "cineslide", "adobe bridge", "imagenai", "luminar", "retouch4me", "jpegmini",
              # (9-dic-2026) y sus avisos: el de licencia de Adobe hay que contestarlo y el fallo de Bridge, verlo
              "adobe_licensing", "adobe crash processor")
NOT_YOURS = ("rawflow",) + EVENT_APPS                          # (además de APP_EXES): del evento o RawFlow misma
# 30-nov-2026: Bridge, abierto ANTES de su paso (mientras Imagen sube), aún no estaba en APP_EXES y se tomaba por
# ventana de la persona: se lo llevaba a su monitor libre. Las apps del evento, nunca suyas. (9-dic-2026: JPEGmini
# tampoco estaba: con «Mover mis ventanas» encendido se habría ido al monitor de la persona.)


def is_event_app(exe: str) -> bool:
    """¿Es de las apps que maneja RawFlow (o un aviso suyo)? `exe` en minúsculas, p. ej. «imagenai.exe»."""
    exe = (exe or "").lower()
    return bool(exe) and (exe in APP_EXES or exe.startswith(EVENT_APPS))
_SHELL_CLASSES = ("progman", "workerw", "shell_traywnd", "shell_secondarytraywnd", "notifyiconoverflowwindow",
                  "windows.ui.core.corewindow", "xamlexplorerhostislandwindow", "topleveldragwindow")
_SHELL_EXES = ("shellexperiencehost.exe", "searchhost.exe", "startmenuexperiencehost.exe", "textinputhost.exe",
               "lockapp.exe", "searchapp.exe", "shellhost.exe")


def free_monitor() -> tuple[int, int, int, int] | None:
    """El monitor que queda libre para la persona (el más grande que no es el de trabajo)."""
    r = WORK[0]
    others = [m for m in monitors() if m != r]
    return max(others, key=lambda m: m[2] * m[3]) if others else None


def _is_yours(w: dict, cls: str, exstyle: int) -> bool:
    exe = (w.get("exe") or "").lower()
    if not exe or w.get("pid") == os.getpid() or exe in APP_EXES or exe.startswith(NOT_YOURS) or exe in _SHELL_EXES:
        return False
    if cls.lower() in _SHELL_CLASSES or exstyle & 0x80:                 # WS_EX_TOOLWINDOW: barras flotantes, avisos
        return False
    return w["rect"][2] >= 150 and w["rect"][3] >= 80


def keep_users_away() -> int:
    """Lleva al monitor libre las ventanas de la persona que estén en el de trabajo. Devuelve cuántas movió."""
    r = WORK[0]
    if not QUIET[0] or r is None or _held():
        return 0
    dst = free_monitor()
    if not dst:
        return 0
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]
    n = 0
    for w in windows():
        if w["min"]:
            continue
        if not _enters(r, w["rect"]):                # (26-dic-2026) también la que se quedó a medias entre los dos
            continue
        buf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(w["hwnd"], buf, 128)
        if not _is_yours(w, buf.value, user32.GetWindowLongW(w["hwnd"], -20) or 0):
            continue
        _move_into(w["hwnd"], w["rect"], r, dst, rezoom=not _FOCUS["busy"])   # (no le quita el teclado a una app a mitad)
        n += 1
    return n


def _enters(r, rect) -> bool:
    """¿Esa ventana pisa el monitor `r`? (una maximizada en el de al lado asoma 8 píxeles de su borde: eso no cuenta)"""
    x, y, ww, hh = rect
    return min(x + ww, r[0] + r[2]) - max(x, r[0]) > 16 and min(y + hh, r[1] + r[3]) - max(y, r[1]) > 16


def _target(rect, src, dst) -> tuple[int, int, int, int]:
    """Dónde queda una ventana `rect` llevada del monitor `src` (None: se centra) al `dst`: mismo tamaño si cabe y
    el mismo sitio relativo, siempre ENTERA dentro de `dst`. La que ya estaba casi toda en `dst`, solo lo justo."""
    x, y, ww, hh = rect
    nw, nh = min(ww, dst[2] - 40), min(hh, dst[3] - 40)
    if src is not None and _inside(dst, x + ww / 2, y + hh / 2):
        return (int(min(max(x, dst[0]), dst[0] + dst[2] - nw)), int(min(max(y, dst[1]), dst[1] + dst[3] - nh)), int(nw), int(nh))
    if src is None:
        return int(dst[0] + (dst[2] - nw) // 2), int(dst[1] + (dst[3] - nh) // 2), int(nw), int(nh)
    nx = dst[0] + min(max(0, x - src[0]), dst[2] - nw)
    ny = dst[1] + min(max(0, y - src[1]), dst[3] - nh)
    return int(nx), int(ny), int(nw), int(nh)


def _move_into(hwnd, rect, src, dst, rezoom: bool, fill: bool = False, espera: bool = True) -> None:
    """Lleva la ventana al monitor `dst` sin activarla. Si estaba maximizada se restaura sin foco y, con `rezoom`,
    se vuelve a maximizar allí (eso sí la activa: solo para las de la persona). Con `fill` (las apps del evento), una
    maximizada que no se vuelve a maximizar ocupa todo el monitor (sin activarla), no su tamaño de restaurada."""
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]
    zoomed = bool(user32.IsZoomed(hwnd))
    if zoomed:
        user32.ShowWindow(hwnd, 4)                                      # SW_SHOWNOACTIVATE (restaurada, sin foco)
        rect = windows_rect(hwnd) or rect
    nx, ny, nw, nh = _target(rect, src, dst)
    if zoomed and fill and not rezoom:
        nx, ny, nw, nh = work_area(dst)
    user32.SetWindowPos(hwnd, None, nx, ny, nw, nh, 0x0004 | 0x0010 | (0 if espera or zoomed else 0x4000))    # NOZORDER | NOACTIVATE | ASYNCWINDOWPOS
    if zoomed and rezoom:
        user32.ShowWindow(hwnd, 3)                                      # SW_MAXIMIZE (en ese monitor)


def work_area(mon: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """(x, y, ancho, alto) del monitor `mon` sin su barra de tareas (lo que ocupa una ventana maximizada ahí)."""
    class _MI(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]
    try:
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        user32.MonitorFromPoint.restype = wintypes.HMONITOR
        user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MI)]
        h = user32.MonitorFromPoint(wintypes.POINT(mon[0] + mon[2] // 2, mon[1] + mon[3] // 2), 2)
        mi = _MI()
        mi.cbSize = ctypes.sizeof(_MI)
        if h and user32.GetMonitorInfoW(h, ctypes.byref(mi)):
            r = mi.rcWork
            if r.right > r.left and r.bottom > r.top:
                return r.left, r.top, r.right - r.left, r.bottom - r.top
    except Exception:  # noqa: BLE001
        pass
    return tuple(int(v) for v in mon)


def place_window(hwnd, espera: bool = True) -> str:
    """(9-dic-2026, el usuario: «solo deja en el monitor izquierdo los programas que usa RawFlow, siempre que abran
    del monitor izquierdo, así no abren en el derecho y luego lo mueves») Una ventana que ACABA de aparecer o de
    ponerse delante: si es de una app del evento y está fuera del monitor de trabajo, va a él en ese instante (sin
    activarla); si es de la persona, cae en el de trabajo y «Mover mis ventanas» está encendido, va a su monitor.
    Devuelve «app», «tuya» o ''."""
    if not QUIET[0] or WORK[0] is None or not hwnd:
        return ""
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    root = user32.GetAncestor(hwnd, 2)                                  # GA_ROOT: solo ventanas de primer nivel
    if not root or int(root) != int(hwnd) or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return ""
    pid, exe = _exe_of_hwnd(hwnd)
    rect = windows_rect(hwnd)
    if not exe or not rect or pid == os.getpid() or rect[2] < 40 or rect[3] < 40:
        return ""
    r = WORK[0]
    if is_event_app(exe):
        if on_work(rect):
            return ""
        # (16-dic-2026, «XV años - 13 dic 2026» con la 5.27: «No encuentro «Siguiente»») Imagen se abrió maximizada
        # en el otro monitor y aquí quedaba restaurada (1280 × 750): su asistente no cabía. Ocupa el monitor entero.
        _move_into(hwnd, rect, None, r, rezoom=False, fill=True, espera=espera)
        return "app"
    if not MOVE_USERS[0] or not _enters(r, rect) or _held():
        return ""
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    buf = ctypes.create_unicode_buffer(128)
    user32.GetClassNameW(hwnd, buf, 128)
    w = {"hwnd": hwnd, "pid": pid, "exe": exe, "rect": rect, "min": False}
    dst = free_monitor()
    if not dst or not _is_yours(w, buf.value, user32.GetWindowLongW(hwnd, -20) or 0):
        return ""
    _move_into(hwnd, rect, r, dst, rezoom=not _FOCUS["busy"], espera=espera)
    return "tuya"


# ---- vigilante instantáneo: Windows avisa (SetWinEventHook) en cuanto una ventana aparece o se pone delante, y se
# coloca en ese momento, antes de que la persona la vea en el monitor equivocado. El repaso de cada 0,5 s
# (_away_loop) y el de cada 4 s del evento (keep_apps_on_work) quedan de red por si se escapa algún aviso.
_HOOK = {"thread": None, "tid": 0}
_SHOW, _FRONT, _MOVED, _DRAG, _DROP, _ORDER = 0x8002, 0x0003, 0x800B, 0x000A, 0x000B, 0x8004
_WATCH_EVENTS = (_SHOW, _FRONT,             # EVENT_OBJECT_SHOW · EVENT_SYSTEM_FOREGROUND
                 _MOVED, _DRAG, _DROP,      # (26-dic-2026) EVENT_OBJECT_LOCATIONCHANGE · EVENT_SYSTEM_MOVESIZESTART · …END
                 _ORDER)                    # EVENT_OBJECT_REORDER: una que ya estaba abierta se sube sola (el arranque de Luminar)


# ---- nada delante de la pantalla de RawFlow (26-dic-2026, el usuario: «hay veces que salen las apps enfrente de RawFlow y no
# debe pasar»). Su pantalla es «siempre encima», pero los menús y el arranque de Luminar y los desplegables de Bridge TAMBIÉN lo
# son, y entre esas gana la última en salir (medido en un evento real: menús de Luminar hasta 5,6 s a la vista, su arranque tapando el
# 15 %). En cuanto asoma una, la de RawFlow y sus botones vuelven arriba sin activarse: ni el menú se cierra ni el clic se pierde
# (la pantalla deja pasar el ratón y no sale en las capturas). No se tapan los avisos que esperan a la persona.
COVER = [0]                                 # la pantalla de proceso (0: ninguna)
_FOR_YOU = ("adobe_licensing", "adobe crash processor")            # (hay que verlos y contestarlos)
_COVER_N = {"t": 0.0, "n": 0}
COVER_MAX = 400


def set_cover(hwnd) -> None:
    COVER[0] = int(hwnd or 0)


def _above_cover() -> tuple[list[int], list[int]]:
    """(ventanas de RawFlow, ventanas ajenas) que están por delante de su pantalla y encima de ella, de delante atrás."""
    cover, ours, others = COVER[0], [], []
    base = windows_rect(cover)
    if base is None:
        return ours, others
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.IsWindowVisible.argtypes = user32.IsIconic.argtypes = [wintypes.HWND]
    me = os.getpid()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(h, _l):
        if int(h) == cover:
            return False                                                # (de ahí para atrás ya no importa)
        if not user32.IsWindowVisible(h) or user32.IsIconic(h):
            return True
        r = windows_rect(h)
        if r is None or min(r[0] + r[2], base[0] + base[2]) - max(r[0], base[0]) <= 8 or min(r[1] + r[3], base[1] + base[3]) - max(r[1], base[1]) <= 8:
            return True
        pid, exe = _exe_of_hwnd(h)
        if pid == me:
            ours.append(int(h))
        elif not (user32.GetWindowLongW(h, -20) & 0x20 or exe in SYSTEM_PROMPTS or exe in _SHELL_EXES or exe.startswith(_FOR_YOU)
                  or _class_of(h) in _SHELL_CLASSES or _cloaked(h)):      # (0x20: deja pasar el ratón, como la capa de NVIDIA)
            others.append(int(h))
        return True
    user32.EnumWindows(each, 0)
    return ours, others


def _cloaked(hwnd) -> bool:
    """¿Windows la tiene escondida aunque diga que se ve? (apps de la Tienda en pausa, otro escritorio)"""
    v = wintypes.DWORD()
    try:
        ctypes.WinDLL("dwmapi").DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(v), 4)
    except Exception:  # noqa: BLE001
        return False
    return bool(v.value)


def cover_again() -> bool:
    """Si algo se ha puesto delante de la pantalla de RawFlow, ella y sus botones vuelven arriba. → ¿hizo falta?"""
    cover = COVER[0]
    if not cover or not QUIET[0] or not user32.IsWindowVisible(wintypes.HWND(cover)):
        return False
    ours, others = _above_cover()
    if not others:
        return False
    now = time.monotonic()          # (dos «siempre encima» peleándose, no sin fin; con 40 por segundo, la lista de sugerencias de Windows, que se
                                    # rehace con cada letra de una ruta, asomaba 0,3 s: medido en un evento real)
    if now - _COVER_N["t"] > 1.0:
        _COVER_N["t"], _COVER_N["n"] = now, 0
    _COVER_N["n"] += 1
    if _COVER_N["n"] > COVER_MAX:
        return False
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    for h in [cover, *reversed(ours)]:      # HWND_TOPMOST · NOSIZE NOMOVE NOACTIVATE NOOWNERZORDER ASYNCWINDOWPOS (es de otro hilo)
        user32.SetWindowPos(h, wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0200 | 0x4000)
    return True


# ---- el muro (26-dic-2026, el usuario: «me deja pasar ventanas a la izquierda y no debe pasar»). Antes una ventana suya se podía
# arrastrar al monitor de RawFlow y volvía al soltarla, y si se quedaba a medias entre los dos, ahí seguía. Ahora, mientras arrastra una
# desde su monitor, el ratón no sale de él; al soltar (o a la primera acción de RawFlow) queda libre otra vez.
_WALL = [False]


def wall_on(hwnd) -> bool:
    r = WORK[0]
    if not (QUIET[0] and MOVE_USERS[0] and r) or not hwnd:
        return False
    pid, exe = _exe_of_hwnd(hwnd)
    if not exe or pid == os.getpid() or is_event_app(exe) or exe.startswith(NOT_YOURS):
        return False
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    m = next((m for m in monitors() if m != r and _inside(m, p.x, p.y)), None)
    if m is None:                                                       # (la está sacando del de trabajo: que salga)
        return False
    q = wintypes.RECT(m[0], m[1], m[0] + m[2], m[1] + m[3])
    _WALL[0] = bool(user32.ClipCursor(ctypes.byref(q)))
    return _WALL[0]


def wall_off() -> None:
    if _WALL[0]:
        _WALL[0] = False
        user32.ClipCursor(None)


_MOVES: dict = {}                           # ventana → (desde cuándo, cuántas veces): una app que insiste en su sitio no se persigue


def _watch(event: int, hwnd) -> None:
    """Lo que hace el vigilante con cada aviso de Windows sobre una ventana."""
    if event == _DRAG:
        wall_on(hwnd)
        return
    if event == _DROP:
        wall_off()
    if event == _MOVED:                     # se movió sola («Progreso de la exportación» de Bridge saltó al monitor de la persona)
        user32.GetAncestor.argtypes, user32.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
        if int(user32.GetAncestor(hwnd, 2) or 0) != int(hwnd):
            return
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        if user32.GetWindowLongW(hwnd, -20) & 0x8:                      # «siempre encima»: las etiquetas de ayuda nacen fuera y luego se colocan
            cover_again()
        if _WALL[0]:
            return
        rect, r = windows_rect(hwnd), WORK[0]
        if rect is None or r is None or not any(_enters(m, rect) for m in monitors()):      # (fuera de todos: escondida a propósito)
            return
        now = time.monotonic()
        t, n = _MOVES.get(int(hwnd), (now, 0))
        if now - t > 3.0:
            t, n = now, 0
        if n >= 6:
            return
        if place_window(hwnd, espera=False):
            _MOVES[int(hwnd)] = (t, n + 1)
            if len(_MOVES) > 200:
                _MOVES.clear()
        return
    cover_again()                           # (primero que no se vea; luego, a su sitio)
    place_window(hwnd, espera=False)
    if event == _FRONT:
        _back_at_once(hwnd)


SOLO_S = 0.8                                # sin que RawFlow haya tocado nada en este rato, si una app se pone delante es cosa suya


def _back_at_once(hwnd) -> bool:
    """(26-dic-2026, el usuario: «ya no quiero que use mi mouse y teclado, me afecta en el monitor derecho lo que estoy haciendo») Una app del evento se
    pone delante POR SU CUENTA (Luminar al abrirse, Imagen al acabar de subir): el teclado vuelve a la ventana de la persona en ese instante; antes, a los
    3 s, y lo que escribía mientras acababa en la app. Si es RawFlow quien la está usando, no: eso lo devuelve end_action."""
    if not QUIET[0] or not is_event_app(_exe_of_hwnd(hwnd)[1]):
        return False
    with _FLOCK:
        ahora = time.monotonic()
        if _FOCUS["busy"] or ahora - (_FOCUS.get("hizo") or -99.0) < SOLO_S or not _FOCUS["user"]:
            return False
    if user_active(2000) and _inside(WORK[0], *cursor_pos()):       # la abrió ella, para mirar
        return False
    return _give_back(True)


def _hook_loop() -> None:
    proto = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG, wintypes.LONG,
                               wintypes.DWORD, wintypes.DWORD)

    def cb(_hook, event, hwnd, id_object, id_child, _thread, _t):
        if event == _ORDER:                                             # (lo cuenta el escritorio, no la ventana que se movió)
            if hwnd and int(hwnd) == desk:
                try:
                    cover_again()
                except Exception:  # noqa: BLE001
                    pass
        elif id_object == 0 and id_child == 0 and hwnd:                 # OBJID_WINDOW, la ventana misma
            try:
                _watch(event, hwnd)
            except Exception:  # noqa: BLE001
                pass
    user32.GetDesktopWindow.restype = wintypes.HWND
    desk = int(user32.GetDesktopWindow() or 0)
    proc = proto(cb)                                                    # (referencia viva mientras dure el bucle)
    user32.SetWinEventHook.restype = wintypes.HANDLE
    user32.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, proto, wintypes.DWORD,
                                       wintypes.DWORD, wintypes.DWORD]
    user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
    hooks = [user32.SetWinEventHook(e, e, None, proc, 0, 0, 0x0000 | 0x0002) for e in _WATCH_EVENTS]
    _HOOK["tid"] = kernel32.GetCurrentThreadId()                        # OUTOFCONTEXT | SKIPOWNPROCESS
    msg = wintypes.MSG()
    try:
        while QUIET[0] and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
    finally:
        for h in hooks:
            if h:
                user32.UnhookWinEvent(h)
        wall_off()
        _HOOK["tid"] = 0


def _hook_start() -> None:
    th = _HOOK.get("thread")
    if sys.platform == "win32" and not (th and th.is_alive()):
        th = threading.Thread(target=_hook_loop, daemon=True, name="ventanas-en-su-monitor-al-aparecer")
        _HOOK["thread"] = th
        th.start()


def _hook_stop() -> None:
    tid = _HOOK.get("tid")
    if tid and sys.platform == "win32":
        user32.PostThreadMessageW(tid, 0x0012, 0, 0)                    # WM_QUIT


def windows_rect(hwnd) -> tuple[int, int, int, int] | None:
    r = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return r.left, r.top, r.right - r.left, r.bottom - r.top


# 30-nov-2026 (el usuario: «que pueda usar el otro monitor… sin que pase programas a mi monitor derecho»): mover las
# ventanas de la persona es ahora un interruptor («Mover mis ventanas», en la ventana principal) y viene APAGADO:
# RawFlow no toca ninguna ventana que no sea de las apps que maneja.
MOVE_USERS = [False]


def _class_of(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(128)
    user32.GetClassNameW(wintypes.HWND(hwnd), buf, 128)
    return buf.value.lower()


def _remember(hwnd, exe: str) -> bool:
    """(22-dic-2026, revisión) Apunta `hwnd` como la ventana de la persona, y se acuerda de las 5 últimas: con una sola,
    si la cerraba y Windows ponía delante Imagen o Luminar, ya no había a quién devolverle el teclado. Las pasajeras
    (menú Inicio, buscador, Alt+Tab, selector de archivos, permisos de Windows) no se apuntan. El escritorio, sí."""
    if exe in _SHELL_EXES or exe in SYSTEM_PROMPTS or _class_of(hwnd) in _SHELL_CLASSES[2:]:
        return False
    with _FLOCK:
        _FOCUS["user"] = hwnd
        _FOCUS["past"] = [hwnd] + [h for h in _FOCUS.get("past") or [] if h != hwnd][:4]
    return True


def _person_window():
    """La ventana de la persona a la que devolver el teclado: la última que siga abierta y a la vista."""
    for h in [_FOCUS["user"]] + list(_FOCUS.get("past") or []):
        v = wintypes.HWND(h)
        if h and user32.IsWindow(v) and user32.IsWindowVisible(v) and not user32.IsIconic(v):
            return h
    h = _FOCUS["user"]                                  # todas minimizadas: la última, si sigue abierta
    return h if h and user32.IsWindow(wintypes.HWND(h)) else None


def _note_user() -> str:
    """(22-dic-2026, prueba real de 5 fotos: Imagen tuvo el teclado 188 de los 193 s del paso 4, y también mientras DxO
    y la Selección IA trabajaban) La ventana de la persona solo se apuntaba al ir a hacer un clic (begin_action); si la
    app se ponía delante SOLA al abrirse, para entonces ya no se sabía a quién devolverle el teclado. Ahora se mira cada
    0,5 s: la última ventana suya queda apuntada y, si una app del evento tiene el teclado sin que RawFlow esté haciendo
    nada con ella, empieza la cuenta de GIVE_BACK_S. No si la persona está usando ese monitor (la abrió ella para mirar).
    Devuelve «persona», «app» o ''."""
    with _FLOCK:
        if _FOCUS["busy"]:
            return ""
    fg = user32.GetForegroundWindow()
    if not fg:
        return ""
    pid, exe = _exe_of_hwnd(fg)
    if not exe or pid == os.getpid():
        return ""
    if not is_event_app(exe):
        with _FLOCK:
            if not _FOCUS["busy"]:
                _remember(fg, exe)
        return "persona"
    if user_active(2000) and _inside(WORK[0], *cursor_pos()):
        return ""
    with _FLOCK:
        if _FOCUS["user"] and not _FOCUS["last"] and not _FOCUS["busy"]:
            _FOCUS["last"] = time.monotonic()
            _start_give_back()
    return "app"


def _start_give_back() -> None:
    th = _FOCUS["thread"]
    if th is None or not th.is_alive():
        th = threading.Thread(target=_give_back_loop, daemon=True, name="teclado-a-la-persona")
        _FOCUS["thread"] = th
        th.start()


def _away_loop() -> None:
    while QUIET[0]:
        try:
            _note_user()
        except Exception:  # noqa: BLE001
            pass
        try:
            if _WALL[0] and not _held():             # (por si Windows no avisó de que la soltó)
                wall_off()
            if MOVE_USERS[0]:
                keep_users_away()
            cover_again()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(AWAY_EVERY)


def _inside(rect, x: float, y: float) -> bool:
    return rect is not None and rect[0] <= x < rect[0] + rect[2] and rect[1] <= y < rect[1] + rect[3]


class _LII(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def _held() -> bool:
    """¿La persona tiene apretado un botón del ratón (arrastrando algo) o Mayús/Ctrl/Alt/Windows?"""
    try:
        return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in _MODS)
    except Exception:  # noqa: BLE001
        return False


def user_active(ms: int = IDLE_MS) -> bool:
    """¿La persona ha movido el ratón, pulsado un botón o tecleado hace menos de `ms`? (lo que manda RawFlow no
    cuenta). También si tiene algo apretado (ver _held)."""
    try:
        lii = _LII(ctypes.sizeof(_LII), 0)
        user32.GetLastInputInfo(ctypes.byref(lii))
        now = kernel32.GetTickCount()
        # Lo último lo mandó RawFlow si ocurrió hasta 400 ms después de su último envío (Windows apunta las teclas
        # inyectadas un poco DESPUÉS de mandarlas; con 60 ms se tomaban por de la persona. Prueba en vivo, 26-nov).
        after_ours = (lii.dwTime - _OURS[0]) & 0xFFFFFFFF
        mine = after_ours <= 400
        return _held() or (not mine and ((now - lii.dwTime) & 0xFFFFFFFF) < ms)
    except Exception:  # noqa: BLE001
        return False


def wait_user_idle(max_s: float = 4.0, should_stop=None, idle_ms: int = IDLE_MS) -> None:
    """Espera a que la persona deje quieto el ratón y el teclado un momento (como mucho `max_s`). Si tiene un botón o
    Mayús/Ctrl/Alt APRETADOS se espera lo que haga falta: un clic de RawFlow a mitad de un arrastre soltaría lo que
    arrastra en la otra pantalla, y un texto con Ctrl apretado serían atajos (revisión 26-nov-2026)."""
    if not QUIET[0]:
        return
    t0 = time.monotonic()
    while True:
        if should_stop is not None and should_stop():
            raise RuntimeError("Cancelado.")
        if _held():
            time.sleep(0.05)
            continue
        if not user_active(idle_ms) or time.monotonic() - t0 >= max_s:
            return
        time.sleep(0.02)


class _PT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


def cursor_pos() -> tuple[int, int]:
    p = _PT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def _set_cursor(x: int, y: int) -> None:
    user32.SetCursorPos(int(x), int(y))
    _CUR_T[0] = kernel32.GetTickCount()           # (para «Apagar monitores»: este movimiento es de RawFlow)


def _exe_of_hwnd(hwnd) -> tuple[int, str]:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)
    name = ""
    if h:
        try:
            buf = ctypes.create_unicode_buffer(1024)
            n = wintypes.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                name = buf.value.rsplit("\\", 1)[-1].lower()
        finally:
            kernel32.CloseHandle(h)
    return pid.value, name


def _force_foreground(hwnd) -> bool:
    """SetForegroundWindow «con permiso»: se engancha un momento a la cola de entrada de la ventana de delante (así
    Windows lo deja) en vez de mandar un toque de Alt, que en la ventana de la persona abría su menú. Nunca con una
    ventana colgada (engancharse a ella podría dejar a RawFlow esperando)."""
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    fg = user32.GetForegroundWindow()
    if fg == hwnd:
        return True
    try:
        if user32.IsHungAppWindow(wintypes.HWND(hwnd)) or (fg and user32.IsHungAppWindow(wintypes.HWND(fg))):
            user32.SetForegroundWindow(hwnd)
            return user32.GetForegroundWindow() == hwnd
    except Exception:  # noqa: BLE001
        pass
    me = kernel32.GetCurrentThreadId()
    other = user32.GetWindowThreadProcessId(wintypes.HWND(fg), None) if fg else 0
    attached = bool(other and other != me and user32.AttachThreadInput(me, other, True))
    try:
        user32.BringWindowToTop(wintypes.HWND(hwnd))
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(me, other, False)
    if user32.GetForegroundWindow() == hwnd:
        return True
    # (28-dic-2026) Windows solo deja cambiar la ventana de delante a quien mandó la última entrada: una vacía (ni mueve, ni pulsa, ni escribe) lo
    # cumple. Es lo que hacen las PowerToys de Microsoft. Solo si lo de arriba no bastó.
    _send(_INPUT(type=0))
    user32.SetForegroundWindow(hwnd)
    return user32.GetForegroundWindow() == hwnd


BUSY = {"total": 0.0, "since": 0.0, "n": 0}    # (20-dic-2026, MEJORAS-400 nº 147) ratón y teclado en manos de RawFlow


def busy_take() -> tuple:
    """(nº 147) (segundos, acciones) que RawFlow tuvo el ratón y el teclado desde la última vez (y vuelve a cero). Solo
    cuenta en modo tranquilo, que es cuando se le «quitan» a la persona."""
    with _FLOCK:
        out = (BUSY["total"], BUSY["n"])
        BUSY["total"], BUSY["n"] = 0.0, 0
    return out


PAUSE_MS, PAUSE_MAX_S = 2500, 12.0             # cuánto tiene que llevar quieta, y lo más que se espera por acción
PAUSE_BUDGET_S, PAUSE_WINDOW_S = 180.0, 600.0  # …y en total: 3 min de espera cada 10 (si no para nunca, el evento tiene que acabar)
_PAUSES: list = []                             # (cuándo, cuánto se esperó)


def courtesy(should_stop=None) -> float:
    """(26-dic-2026, «me afecta en el monitor derecho lo que estoy haciendo») Antes de tomar el ratón o el teclado, RawFlow espera a que la persona haga
    una pausa de verdad (2,5 s), no los 0,4 s de antes, que caían entre dos palabras. Si no está usando el PC no se espera nada. → lo que esperó."""
    t0 = time.monotonic()
    _PAUSES[:] = [(t, s) for t, s in _PAUSES if t0 - t < PAUSE_WINDOW_S]
    queda = min(PAUSE_MAX_S, PAUSE_BUDGET_S - sum(s for _t, s in _PAUSES))
    if queda > IDLE_MS / 1000:
        wait_user_idle(max_s=queda, should_stop=should_stop, idle_ms=PAUSE_MS)
    wait_user_idle(max_s=1.0, should_stop=should_stop)
    s = time.monotonic() - t0
    if s > .05:
        _PAUSES.append((t0, s))
    return s


def begin_action(should_stop=None) -> None:
    """Antes de que RawFlow pulse o escriba: recuerda la ventana de la persona (la de delante, si no es de RawFlow
    ni de las apps que maneja) para devolverle el teclado después, y espera a que esté quieta."""
    if not QUIET[0]:
        return
    import os as _os
    with _FLOCK:                              # mientras RawFlow pulsa o escribe, el teclado NO se devuelve
        _FOCUS["busy"] += 1
        _FOCUS["last"] = time.monotonic()
        fg = user32.GetForegroundWindow()
        if fg:
            pid, exe = _exe_of_hwnd(fg)
            if exe and pid != _os.getpid() and not is_event_app(exe):
                _remember(fg, exe)
    courtesy(should_stop) if _FOCUS["busy"] == 1 else wait_user_idle(should_stop=should_stop)
    with _FLOCK:                              # (20-dic-2026, nº 147) desde aquí RawFlow tiene el ratón y el teclado
        if not BUSY["since"]:
            BUSY["since"] = time.monotonic()


def end_action() -> None:
    """Después de pulsar o escribir: el teclado vuelve a la persona cuando RawFlow lleve GIVE_BACK_S sin tocar nada
    y no haya un menú abierto (ver _give_back)."""
    if not QUIET[0]:
        return
    with _FLOCK:
        _FOCUS["last"] = _FOCUS["hizo"] = time.monotonic()
        _FOCUS["busy"] = max(0, _FOCUS["busy"] - 1)
        if not _FOCUS["busy"] and BUSY["since"]:          # (nº 147) acabó una acción: se suma lo que duró
            BUSY["total"] += time.monotonic() - BUSY["since"]
            BUSY["since"], BUSY["n"] = 0.0, BUSY["n"] + 1
        _start_give_back()


class _GTI(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hwndActive", wintypes.HWND),
                ("hwndFocus", wintypes.HWND), ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND), ("rcCaret", wintypes.RECT)]


def _in_menu(hwnd) -> bool:
    """¿La app tiene un menú abierto ahora mismo? (GUI_INMENUMODE / GUI_POPUPMENUMODE / GUI_SYSTEMMENUMODE)"""
    try:
        tid = user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), None)
        g = _GTI()
        g.cbSize = ctypes.sizeof(_GTI)
        return bool(user32.GetGUIThreadInfo(tid, ctypes.byref(g)) and g.flags & (0x4 | 0x8 | 0x10))
    except Exception:  # noqa: BLE001
        return False


# (24-dic-2026, «Boda - 12 dic 2026»: la persona hizo clic en su Chrome con el menú «Archivo» de Bridge abierto; Windows
# lo cerró y el clic de RawFlow cayó en la miniatura de debajo) Los menús de Bridge son los de Windows: se le puede pedir
# una opción por su número, como si se hubiera elegido, sin abrir el menú, sin ratón ni teclado y sin tenerlo delante.
_MENU_API: list = []


def _menu_api():
    """Otra copia de user32 con los tipos de los menús (sin tocar los de la de siempre)."""
    if not _MENU_API:
        u, hm, pos = ctypes.WinDLL("user32", use_last_error=True), wintypes.HMENU, ctypes.c_int
        for name, res, args in (("GetMenu", hm, [wintypes.HWND]), ("GetSubMenu", hm, [hm, pos]),
                                ("GetMenuItemCount", ctypes.c_int, [hm]), ("GetMenuItemID", wintypes.UINT, [hm, pos]),
                                ("GetMenuState", wintypes.UINT, [hm, wintypes.UINT, wintypes.UINT]),
                                ("GetMenuStringW", ctypes.c_int, [hm, wintypes.UINT, wintypes.LPWSTR, ctypes.c_int, wintypes.UINT]),
                                ("IsWindowEnabled", wintypes.BOOL, [wintypes.HWND]),
                                ("PostMessageW", wintypes.BOOL, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]),
                                ("SendMessageTimeoutW", ctypes.c_ssize_t, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                                                                           wintypes.LPARAM, wintypes.UINT, wintypes.UINT,
                                                                           ctypes.POINTER(ctypes.c_size_t)])):
            f = getattr(u, name)
            f.restype, f.argtypes = res, args
        _MENU_API.append(u)
    return _MENU_API[0]


def _menu_key(t: str) -> str:
    """«&Exportar a\tCtrl+E» → «exportar a» (sin la letra subrayada, el atajo, los acentos ni las mayúsculas)."""
    import unicodedata
    t = unicodedata.normalize("NFD", t.split("\t")[0].replace("&", "").strip().lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def menu_command(hwnd: int, *path: str) -> str:
    """Elige una opción del menú de Windows de `hwnd` («Archivo», «Exportar a», «Exportación personalizada») sin ratón,
    sin teclado y sin traerla delante. «ok» = pedida (la app la hace enseguida) · «gris» = está apagada (p. ej. sin fotos
    elegidas) · «no» = no se pudo: no tiene menú de Windows, esa opción no está, no responde o tiene un diálogo abierto."""
    try:
        u = _menu_api()
        menu = u.GetMenu(hwnd)
        if not menu or not path or not u.IsWindowEnabled(hwnd):
            return "no"

        def ask(msg: int, wp: int, lp: int) -> bool:           # (con tope: una app colgada no cuelga a RawFlow)
            return bool(u.SendMessageTimeoutW(hwnd, msg, wp, lp, 0x0002, 3000, ctypes.byref(ctypes.c_size_t())))
        if not ask(0x0116, menu, 0):                           # WM_INITMENU
            return "no"
        for depth, want in enumerate(path):
            names = []
            for i in range(u.GetMenuItemCount(menu)):
                buf = ctypes.create_unicode_buffer(260)
                u.GetMenuStringW(menu, i, buf, 260, 0x0400)    # MF_BYPOSITION
                names.append(_menu_key(buf.value))
            key = _menu_key(want)
            at = next((i for i, n in enumerate(names) if n == key), None)
            if at is None:                                     # («Seleccionar todo» vale para «Seleccionar todos»)
                at = next((i for i, n in enumerate(names) if n.startswith(key)), None)
            if at is None:
                return "no"
            if u.GetMenuState(menu, at, 0x0400) & 0x3:         # MF_GRAYED | MF_DISABLED
                return "gris"
            sub = u.GetSubMenu(menu, at)
            if depth < len(path) - 1:
                if not sub or not ask(0x0117, sub, at):        # WM_INITMENUPOPUP: la app pone al día qué está apagado
                    return "no"
                menu = sub
            elif sub:
                return "no"                                    # (es un submenú, no una opción)
            else:
                return "ok" if u.PostMessageW(hwnd, 0x0111, u.GetMenuItemID(menu, at) & 0xFFFF, 0) else "no"   # WM_COMMAND
    except Exception:  # noqa: BLE001  (quien llama tiene el camino del ratón)
        pass
    return "no"


def _give_back(now_: bool) -> bool:
    """Devuelve el teclado a la ventana de la persona si una app de RawFlow lo tiene. `now_`: aunque no hayan pasado
    GIVE_BACK_S (la persona tecleó con la app delante: winlock se tragó la tecla y avisó)."""
    with _FLOCK:
        if not QUIET[0] or _FOCUS["busy"]:
            return False
        last = _FOCUS["last"]
        if not _FOCUS["user"] or (not now_ and (not last or time.monotonic() - last < GIVE_BACK_S)):
            return False
        try:
            user, fg = _person_window(), user32.GetForegroundWindow()
            if not fg or fg == user or not is_event_app(_exe_of_hwnd(fg)[1]):
                _FOCUS["last"] = 0.0
                return False
            if not now_ and _in_menu(fg):            # menú abierto: RawFlow está a mitad de algo
                return False
            if not now_ and user_active(2000) and _inside(WORK[0], *cursor_pos()):
                _FOCUS["last"] = 0.0                 # (22-dic-2026, revisión) está usando ESE monitor: no se le quita
                return False                         # (cuando lo deje quieto, _note_user empieza la cuenta otra vez)
            if user:
                _FOCUS["last"] = 0.0
                return _force_foreground(user)
        except Exception:  # noqa: BLE001
            pass
        return False


def give_back_now() -> None:
    """winlock avisó «FOCO»: la persona tecleó con una app de RawFlow delante (la tecla se tragó)."""
    _give_back(True)


def _give_back_loop() -> None:
    while QUIET[0]:
        time.sleep(0.2)
        if QUIET[0]:
            _give_back(False)


def keep_on_work(exe: str, maximize: bool = True) -> int:
    """Las ventanas de `exe` que estén fuera del monitor de trabajo (un diálogo que se abrió en el otro, la app
    recién abierta) se llevan a él. Devuelve cuántas movió. Con maximize=False (30-nov-2026: Bridge abriéndose
    antes de su paso) solo se mueve, sin maximizar: maximizar la activa y le quitaría el teclado a la persona."""
    r = WORK[0]
    if not QUIET[0] or r is None:
        return 0
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]
    n = 0
    for w in windows(exe=exe):
        if w["min"]:
            continue
        x, y, ww, hh = w["rect"]
        if _inside(r, x + ww / 2, y + hh / 2):
            continue
        big = ww > 900
        if big:                                                 # una maximizada no se deja mover: se restaura
            user32.ShowWindow(w["hwnd"], 9 if maximize else 4)  # SW_RESTORE / SW_SHOWNOACTIVATE (sin activarla)
        big = big and maximize
        nw, nh = min(ww, r[2] - 40), min(hh, r[3] - 40)
        user32.SetWindowPos(w["hwnd"], None, r[0] + (r[2] - nw) // 2, r[1] + (r[3] - nh) // 2, nw, nh,
                            0x0004 | 0x0010)                    # NOZORDER | NOACTIVATE
        if big:
            user32.ShowWindow(w["hwnd"], 3)                     # SW_MAXIMIZE (en el monitor de trabajo)
        n += 1
    return n


def keep_apps_on_work(names=()) -> int:
    """(9-dic-2026, el usuario: «todos los programas que vayas usando pásalos al monitor izquierdo sin excepción, así
    no me tocan el monitor derecho») Modo tranquilo: TODAS las ventanas de las apps del evento (APP_EXES y las que
    contengan alguno de `names`: «imagenai», «adobe bridge»…) que estén fuera del monitor de trabajo se llevan a él,
    sin activarlas (no le quita el teclado a la persona). Lo llama el vigilante del evento cada pocos segundos:
    en «Boda - 9 dic 2026» Imagen se abrió en el monitor derecho y RawFlow minimizó el Chrome de la persona."""
    if not QUIET[0] or WORK[0] is None:
        return 0
    n, done = 0, set()
    for w in windows():
        exe = (w.get("exe") or "").lower()
        if not exe or exe in done or not (is_event_app(exe) or any(k in exe for k in names)):
            continue
        done.add(exe)
        n += keep_on_work(exe, maximize=False)
    return n


def on_work(rect) -> bool:
    """¿El centro de la ventana `rect` (x, y, ancho, alto) cae en el monitor de trabajo? (sin modo tranquilo: sí)"""
    if not QUIET[0] or WORK[0] is None:
        return True
    return _inside(WORK[0], rect[0] + rect[2] / 2, rect[1] + rect[3] / 2)


def _mouse(flags: int, x: int = 0, y: int = 0, data: int = 0) -> _INPUT:
    return _INPUT(0, _U(mi=_MI(x, y, data & 0xFFFFFFFF, flags, 0, None)))


# ---- el puntero de RawFlow, a escondidas (26-dic-2026, el usuario: «…y lo que está haciendo el mouse, y eso no debe pasar; todo tiene que
# estar oculto de la ventana de RawFlow»). Sus clics caen en las apps que trabajan DEBAJO de su pantalla, pero el puntero se dibuja encima de
# todo: en los menús de Luminar se le veía pasear 16 s. Mientras está en el monitor de trabajo por cuenta de RawFlow no se dibuja; vuelve en
# cuanto sale de él, si la persona toca su ratón o, como mucho, a los 20 s. (Comprobado con la captura de la tarjeta gráfica: si RawFlow se
# cierra de golpe, Windows lo devuelve solo.)
_PTR = {"thread": None, "pide": threading.Event(), "hecho": threading.Event(), "no": False}
PTR_MAX_S = 20.0


def _magnifier():
    return ctypes.WinDLL("Magnification")


def _cover_shown() -> bool:
    return bool(COVER[0]) and bool(user32.IsWindowVisible(wintypes.HWND(COVER[0])))


def _person_on_mouse() -> bool:
    """¿Lo último que entró por ratón o teclado es de la persona, y ahora mismo?"""
    lii = _LII(ctypes.sizeof(_LII), 0)
    user32.GetLastInputInfo(ctypes.byref(lii))
    return (lii.dwTime - _OURS[0]) & 0xFFFFFFFF > 400 and (kernel32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF < 120


def _ptr_loop() -> None:
    try:
        mag = _magnifier()
        if not mag.MagInitialize():
            raise OSError("MagInitialize")
    except Exception:  # noqa: BLE001  (este Windows no lo tiene: se ve, como antes)
        _PTR["no"] = True
        _PTR["hecho"].set()
        return
    pide, hecho = _PTR["pide"], _PTR["hecho"]
    try:
        while QUIET[0]:
            if not pide.wait(1.0):
                continue
            t0, fuera = time.monotonic(), 0
            pide.clear()
            mag.MagShowSystemCursor(0)
            hecho.set()
            try:
                while fuera < 2 and QUIET[0] and time.monotonic() - t0 < PTR_MAX_S and _cover_shown() and not _person_on_mouse():
                    time.sleep(0.01)
                    if pide.is_set():
                        pide.clear()
                        t0, fuera = time.monotonic(), 0
                        hecho.set()
                        continue
                    fuera = 0 if _inside(WORK[0], *cursor_pos()) else fuera + 1
            finally:
                mag.MagShowSystemCursor(1)
    except Exception:  # noqa: BLE001
        pass
    finally:
        mag.MagShowSystemCursor(1)
        mag.MagUninitialize()


def hide_pointer() -> None:
    """Antes de llevar el ratón al monitor de trabajo: que no se vea (espera, como mucho, 30 ms a que Windows lo esconda)."""
    if not QUIET[0] or _PTR["no"] or not _cover_shown():
        return
    th = _PTR["thread"]
    if th is None or not th.is_alive():
        th = _PTR["thread"] = threading.Thread(target=_ptr_loop, daemon=True, name="puntero-escondido")
        th.start()
    _PTR["hecho"].clear()
    _PTR["pide"].set()
    _PTR["hecho"].wait(0.03)


def _move_input(x: float, y: float) -> _INPUT:
    dpi_aware()
    if WORK[0] is not None and _inside(WORK[0], x, y):
        hide_pointer()
    vx, vy, vw, vh = virtual_rect()
    ax = int(round((x - vx) * 65535 / max(1, vw - 1)))
    ay = int(round((y - vy) * 65535 / max(1, vh - 1)))
    return _mouse(0x0001 | 0x8000 | 0x4000, ax, ay)                 # MOVE | ABSOLUTE | VIRTUALDESK


def move(x: float, y: float) -> None:
    _send(_move_input(x, y))


CLICK_IDLE_MS = 120          # quieto esto antes de un clic de RawFlow (el clic ya es atómico: ver click)


AVOID: list[int] = []     # ventanas de RawFlow que reciben clics (botón «Parar»): se apartan si un clic cae encima


def _out_of_the_way(x: float, y: float) -> list[int]:
    """Esconde un momento las ventanas de AVOID que tapan (x, y): el clic de RawFlow va a la app de debajo, no al
    botón «Parar» (revisión 26-nov-2026: se lo tragaba, y dos seguidos en 4 s paraban el evento)."""
    hidden = []
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    for hwnd in list(AVOID):
        try:
            r = wintypes.RECT()
            if user32.IsWindowVisible(hwnd) and user32.GetWindowRect(hwnd, ctypes.byref(r)) \
                    and r.left <= x < r.right and r.top <= y < r.bottom:
                user32.ShowWindow(hwnd, 0)                          # SW_HIDE
                hidden.append(hwnd)
        except Exception:  # noqa: BLE001
            continue
    if hidden:
        time.sleep(0.05)
    return hidden


def click(x: float, y: float, n: int = 1, right: bool = False, restore: bool = True, check=None) -> None:
    """`restore=False`: el cursor se queda (submenús que se abren al pasar por encima, como los de Luminar); quien
    llama lo devuelve al acabar con restore_cursor(). `check()`: se mira JUSTO antes de pulsar (después de esperar a la
    persona); falso → FocusLost y no se pulsa (el menú donde estaba la opción ya se cerró)."""
    # (11-dic-2026, el usuario: «que si yo estoy usando el mouse… que todo sea inmediato… usar unos microsegundos»)
    # Antes: esperar 0,4 s quieto (como mucho 4 s) → mover → 60 ms → pulsar → devolver el cursor: si la persona movía
    # el ratón en esos 60 ms, el clic caía en otro sitio y veía el cursor saltar. Ahora, en modo tranquilo, mover +
    # pulsar + soltar + devolver el cursor van en UNA llamada a SendInput, que Windows mete seguida en la cola de
    # entrada (su ratón no se puede colar en medio) y el salto dura lo que tarda en procesarla. Basta con 0,12 s
    # quieto (con un botón o Mayús/Ctrl APRETADOS se sigue esperando lo que haga falta: ver wait_user_idle).
    wait_user_idle(max_s=2.0, idle_ms=CLICK_IDLE_MS)
    if QUIET[0] and _SAVED[0] is None:
        _SAVED[0] = cursor_pos()                       # …y el cursor vuelve a donde lo tenía
    back = _SAVED[0] if (QUIET[0] and restore) else None
    hidden = _out_of_the_way(x, y)
    down, up = (0x0008, 0x0010) if right else (0x0002, 0x0004)
    try:
        if check is not None and not check():
            raise FocusLost("el menú se cerró antes de elegir la opción")
        if QUIET[0]:
            seq = [_move_input(x, y)]
            for _ in range(max(1, n)):
                seq += [_mouse(down), _mouse(up)]
            if back is not None and not _inside(WORK[0], *back):
                seq.append(_move_input(*back))           # de vuelta en la misma llamada
                _SAVED[0] = None
                back = None
            _send(*seq)
        else:
            move(x, y)
            time.sleep(0.06)
            for i in range(max(1, n)):
                _send(_mouse(down))
                time.sleep(0.03)
                _send(_mouse(up))
                if i < n - 1:
                    time.sleep(0.08)
    finally:
        if back is not None:
            restore_cursor()
        if hidden:
            time.sleep(0.15)
            for hwnd in hidden:
                user32.ShowWindow(hwnd, 4)                          # SW_SHOWNOACTIVATE: vuelve sin coger el foco


_SAVED: list[tuple[int, int] | None] = [None]     # dónde tenía la persona el cursor antes de los clics


def restore_cursor() -> None:
    """El cursor vuelve a donde lo tenía la persona (si lo tenía en otro monitor que el de trabajo)."""
    back, _SAVED[0] = _SAVED[0], None
    if back is not None and QUIET[0] and not _inside(WORK[0], *back):
        time.sleep(0.03)                               # (el clic ya entró) → el cursor, a su sitio en el otro monitor
        _set_cursor(*back)


def scroll(x: float, y: float, clicks: int) -> None:
    wait_user_idle()
    back = cursor_pos() if QUIET[0] else None
    move(x, y)
    time.sleep(0.05)
    _send(_mouse(0x0800, data=clicks * 120))
    if back is not None and not _inside(WORK[0], *back):
        time.sleep(0.03)
        _set_cursor(*back)


VK = {"enter": 0x0D, "esc": 0x1B, "tab": 0x09, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "home": 0x24,
      "end": 0x23, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "pgup": 0x21, "pgdn": 0x22,
      "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "f2": 0x71, "f4": 0x73, "f5": 0x74}
_EXT = {0x2E, 0x24, 0x23, 0x26, 0x28, 0x25, 0x27, 0x21, 0x22, 0x5B}


def _vk(k: str) -> int:
    k = k.lower()
    if k in VK:
        return VK[k]
    if len(k) == 1:
        return user32.VkKeyScanW(ord(k)) & 0xFF
    raise ValueError(f"tecla desconocida: {k}")


def _key(vk: int, up: bool = False) -> _INPUT:
    return _INPUT(1, _U(ki=_KI(vk, 0, (0x0002 if up else 0) | (0x0001 if vk in _EXT else 0), 0, None)))


class FocusLost(RuntimeError):
    """Modo tranquilo: la app dejó de estar delante a mitad de unas teclas (la persona pulsó en su ventana)."""


def _guard(guard) -> None:
    if guard is not None and not guard():
        raise FocusLost("la ventana cambió mientras RawFlow escribía")


def keys(combo: str, guard=None) -> None:
    """Atajo tipo «ctrl+a», «ctrl+shift+e», «enter», «alt+f4». `guard()`: falso → se para (no escribe en otra)."""
    _guard(guard)
    parts = [_vk(p.strip()) for p in combo.split("+") if p.strip()]
    for vk in parts:
        _send(_key(vk))
        time.sleep(0.02)
    for vk in reversed(parts):
        _send(_key(vk, True))
        time.sleep(0.02)


def type_text(text: str, delay: float = 0.004, guard=None) -> None:
    """Escribe el texto tal cual (Unicode), sin depender de la distribución del teclado. `guard()` se mira antes de
    cada letra: si deja de ser verdad (la persona pulsó en su ventana), se para en vez de escribir en la suya."""
    for k, ch in enumerate(text):
        if k % 4 == 0:
            _guard(guard)
        if ch == "\n":
            keys("enter")
            continue
        unit = ch.encode("utf-16-le")                               # 2 bytes, o 4 si va fuera del plano básico
        for i in range(0, len(unit), 2):
            code = int.from_bytes(unit[i:i + 2], "little")
            _send(_INPUT(1, _U(ki=_KI(0, code, 0x0004, 0, None))),          # KEYEVENTF_UNICODE
                  _INPUT(1, _U(ki=_KI(0, code, 0x0004 | 0x0002, 0, None))))
        time.sleep(delay)


# ------------------------------------------------------------------ ventanas
SYSTEM_PROMPTS = ("pickerhost.exe", "consent.exe", "credentialuibroker.exe")


def system_prompt() -> str:
    """El título de un aviso de Windows que espera respuesta y se queda delante de todo («Seguridad de Windows»: el
    firewall pregunta si deja entrar a un programa; el control de cuentas…), o ''.
    4-dic-2026 (prueba real de 10 fotos): uno así, abierto por otro programa desde las 00:34, cerraba al instante el
    menú de Luminar (3 intentos, «No encuentro "Archivo"», evento parado) y luego RawFlow decía «Windows está
    bloqueado (¿Win+L?)». RawFlow no lo contesta (es de seguridad): lo dice y espera a que lo contestes."""
    try:
        for w in windows():
            if (w.get("exe") or "").lower() in SYSTEM_PROMPTS:
                return w.get("title") or "aviso de Windows"
    except Exception:  # noqa: BLE001
        pass
    return ""


def windows(title_part: str = "", exe: str = "") -> list[dict]:
    """Ventanas visibles de primer nivel cuyo título contiene `title_part` y/o cuyo programa es `exe` (p. ej.
    «ImagenAI.exe»): [{"hwnd", "title", "pid", "exe", "rect": (x, y, w, h)}], la de delante primero."""
    dpi_aware()
    found: list[dict] = []
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    def exe_of(pid: int) -> str:
        h = kernel32.OpenProcess(0x1000, False, pid)                # QUERY_LIMITED_INFORMATION
        if not h:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(1024)
            n = wintypes.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                return buf.value.rsplit("\\", 1)[-1]
            return ""
        finally:
            kernel32.CloseHandle(h)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _l):
        if not user32.IsWindowVisible(hwnd):
            return True
        buf = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, buf, 512)
        title = buf.value
        if not title or (title_part and title_part.lower() not in title.lower()):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        name = exe_of(pid.value)
        if exe and name.lower() != exe.lower():
            return True
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        found.append({"hwnd": hwnd, "title": title, "pid": pid.value, "exe": name,
                      "rect": (r.left, r.top, r.right - r.left, r.bottom - r.top),
                      "min": bool(user32.IsIconic(hwnd))})
        return True
    user32.EnumWindows(each, 0)                                     # en orden Z: la de delante primero
    return found


def minimize_quiet(exe_prefixes: tuple[str, ...]) -> int:
    """Minimiza SIN activarlas (no roba el foco ni el ratón) las ventanas visibles de los programas cuyo .exe empieza
    por alguno de `exe_prefixes` (en minúsculas). Para lo que trabaja solo y no hace falta ver (DxO por lotes).
    Devuelve cuántas minimizó.
    (22-dic-2026) Si una de ellas está DELANTE (JPEGmini se pone delante al abrirse y se queda con el teclado), esa se
    minimiza con SW_MINIMIZE: Windows activa entonces la ventana siguiente —la de la persona— y el teclado vuelve a
    ella. Con SW_SHOWMINNOACTIVE seguiría «activa» aunque minimizada."""
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    fg = user32.GetForegroundWindow()
    n = 0
    for w in windows():
        if not w["min"] and w["exe"].lower().startswith(exe_prefixes):
            user32.ShowWindow(w["hwnd"], 6 if w["hwnd"] == fg else 7)   # SW_MINIMIZE / SW_SHOWMINNOACTIVE
            n += 1
    return n


def keep_away(exe_prefixes: tuple[str, ...], memo: dict, minimize: bool = True) -> bool:
    """(22-dic-2026, «sin que me toque el mouse o el teclado para el monitor derecho») Para un programa que trabaja solo
    y se empeña en ponerse delante (JPEGmini: al abrirse y otra vez al empezar, incluso minimizado). Cada vez que se
    llama: si una ventana suya tiene el teclado, se le devuelve a la última ventana que la persona tenía delante
    (`memo["user"]`, que esta función va apuntando entre llamadas). True si lo devolvió. Con `minimize`, además sus
    ventanas se minimizan sin activarlas (JPEGmini no: minimizado tarda un 30 % más).
    Medido con 5 fotos: JPEGmini tenía el teclado 2,2 s de 3,9 (todo su trabajo); así, 0,06-0,10 s."""
    if minimize:
        minimize_quiet(exe_prefixes)
    fg = user32.GetForegroundWindow()
    if not fg:
        return False
    if not _exe_of_hwnd(fg)[1].startswith(exe_prefixes):
        memo["user"] = fg                                           # la ventana de la persona (o de RawFlow): se apunta
        return False
    user = memo.get("user")
    if user and user32.IsWindow(wintypes.HWND(user)):
        return _force_foreground(user)
    return False


def restore_quiet(exe_prefixes: tuple[str, ...]) -> int:
    """Lo contrario de minimize_quiet: vuelve a mostrar, SIN activarlas, las ventanas minimizadas de esos programas
    (para leerlas: una minimizada no se puede capturar). Devuelve cuántas mostró."""
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    n = 0
    for w in windows():
        if w["min"] and w["exe"].lower().startswith(exe_prefixes):
            user32.ShowWindow(w["hwnd"], 4)                         # SW_SHOWNOACTIVATE
            n += 1
    return n


def foreground() -> dict:
    """La ventana que está delante: {"hwnd", "title", "pid", "exe"}."""
    hwnd = user32.GetForegroundWindow()
    for w in windows():
        if w["hwnd"] == hwnd:
            return w
    # (5.19) 15-dic-2026: Imagen no quedaba delante y el diagnóstico solo decía «delante: () None» (la de delante no
    # es una ventana visible normal). Ahora dice quién es: programa, clase y título; hwnd 0 = no hay ninguna delante
    # (Windows cambiando de ventana, bloqueo o un aviso de seguridad).
    out = {"hwnd": hwnd, "title": "", "pid": 0, "exe": "", "class": ""}
    if hwnd:
        try:
            out["pid"], out["exe"] = _exe_of_hwnd(hwnd)
            buf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(wintypes.HWND(hwnd), buf, 256)
            out["class"] = buf.value
            user32.GetWindowTextW(wintypes.HWND(hwnd), buf, 256)
            out["title"] = buf.value
        except Exception:  # noqa: BLE001
            pass
    return out


def dpi_scale(hwnd: int) -> float:
    """Escala de Windows de la pantalla donde está la ventana (1.0 = 100 %, 1.5 = 150 %…)."""
    try:
        user32.GetDpiForWindow.argtypes = [wintypes.HWND]
        return max(1.0, user32.GetDpiForWindow(hwnd) / 96.0)
    except Exception:  # noqa: BLE001
        return 1.0


def _la_traigo_yo() -> None:
    """(28-dic-2026, evento de prueba en C:\\RawFlow: tres reintentos de Imagen, «otra ventana no la deja») La app que se va a poner delante la trae
    RawFlow. Sin decirlo, _back_at_once creía que se había puesto sola y le devolvía el teclado a la persona en ese mismo instante: RawFlow se la
    quitaba a sí mismo y luego culpaba a la otra ventana. El teclado vuelve a la persona después, como tras cualquier acción (GIVE_BACK_S)."""
    with _FLOCK:
        _FOCUS["last"] = _FOCUS["hizo"] = time.monotonic()
        _start_give_back()


def activate(hwnd: int, maximize: bool = True, primary: bool = False) -> bool:
    """Trae la ventana delante (y la maximiza: así los botones caen siempre en el mismo sitio). Con `primary`, antes
    la pasa a la pantalla principal (donde está la pantalla de proceso de RawFlow, que no sale en las capturas)."""
    dpi_aware()
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]
    if primary:
        r = wintypes.RECT()
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        # modo tranquilo: al monitor de TRABAJO (el de la pantalla de proceso); si no, a la pantalla principal
        tx, ty, tw, th = WORK[0] if (QUIET[0] and WORK[0]) else (0, 0, user32.GetSystemMetrics(0),
                                                                user32.GetSystemMetrics(1))
        cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
        if not (tx <= cx < tx + tw and ty <= cy < ty + th):         # está en otra pantalla
            user32.ShowWindow(hwnd, 9)                              # SW_RESTORE (una maximizada no se deja mover)
            user32.SetWindowPos(hwnd, None, tx + 60, ty + 60, min(1600, tw - 120), min(900, th - 120),
                                0x0004 | 0x0010)
            time.sleep(0.3)
    user32.ShowWindow(hwnd, 3 if maximize else 9)                   # SW_MAXIMIZE / SW_RESTORE
    if user32.GetForegroundWindow() != hwnd:
        if QUIET[0]:
            _la_traigo_yo()
            _force_foreground(hwnd)                                 # sin el toque de Alt: abría el menú de la
        else:                                                       # ventana de la persona
            _send(_key(0x12), _key(0x12, True))                     # un toque de Alt: Windows deja cambiar de ventana
            user32.SetForegroundWindow(hwnd)
    time.sleep(0.4)
    return user32.GetForegroundWindow() == hwnd


def modal_over(hwnd: int) -> list[dict]:
    """(22-dic-2026) Las ventanas que tienen BLOQUEADA a `hwnd`: si está deshabilitada, las otras de su mismo programa que
    sí atienden, también las que no tienen título (windows() no las ve). [{"hwnd", "title", "pid", "exe", "rect"}], la de
    delante primero; [] si no está bloqueada. El aviso de versión nueva de Luminar es así: una ventana suelta, sin título
    y sin dueño, que se queda DETRÁS al traer Luminar delante: se ve normal, pero no hace caso a ningún clic."""
    user32.IsWindowEnabled.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    if not hwnd or user32.IsWindowEnabled(hwnd):
        return []
    pid0, exe = _exe_of_hwnd(hwnd)
    out: list[dict] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(h, _l):
        if h != hwnd and user32.IsWindowVisible(h) and user32.IsWindowEnabled(h):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(wintypes.HWND(h), ctypes.byref(pid))
            r = windows_rect(h)
            if pid.value == pid0 and r and r[2] >= 120 and r[3] >= 60:
                buf = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(wintypes.HWND(h), buf, 256)
                out.append({"hwnd": h, "title": buf.value, "pid": pid0, "exe": exe, "rect": r})
        return True
    user32.EnumWindows(each, 0)
    return out


def raise_quiet(hwnd: int) -> None:
    """Pone una ventana encima de las demás SIN activarla (no le quita el teclado a nadie): para poder leerla."""
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]
    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)       # HWND_TOP · NOSIZE NOMOVE NOACTIVATE


def close_window(hwnd: int) -> None:
    """Cierra una ventana como si se pulsara su X (no fuerza nada)."""
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW(hwnd, 0x0010, 0, 0)                         # WM_CLOSE


# ------------------------------------------------------------------ diálogos de Windows sin ratón (11-dic-2026)
# El usuario: «si no puedes usar el mouse, verifica cómo de otra forma puedes darle clic al botón». Los selectores de
# carpeta/archivo de Imagen, Bridge y Luminar son el diálogo estándar de Windows (clase #32770): su campo de texto y
# su botón Aceptar son controles de verdad. Se les escribe la ruta (WM_SETTEXT) y se pulsa Aceptar (WM_COMMAND IDOK)
# por mensaje: sin mover el cursor, sin teclado, sin OCR (el 11-dic el OCR no leía «Elegir carpeta» y el paso 4 se
# reintentó 3 veces con el selector abierto delante).
_DLG_EDITS = (0x480, 0x47C)          # «Carpeta:» (edt1) del selector de carpetas · «Nombre de archivo» (cmb13)


def _dlg_edit(hwnd):
    """El cuadro de texto de la ruta del diálogo `hwnd`, o None."""
    user32.GetDlgItem.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetDlgItem.restype = wintypes.HWND
    user32.GetDlgCtrlID.argtypes = [wintypes.HWND]
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    e = user32.GetDlgItem(hwnd, 0x480)
    if e:
        return e
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(h, _l):
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(h, buf, 64)
        if buf.value == "Edit":
            par = user32.GetParent(h)
            if user32.GetDlgCtrlID(h) == 0x3E9 or (par and user32.GetDlgCtrlID(par) == 0x47C):
                found.append(h)
                return False
        return True
    user32.EnumChildWindows(wintypes.HWND(hwnd), each, 0)
    return found[0] if found else None


def _msg(hwnd, msg: int, wp: int = 0, lp: int = 0, ms: int = 3000) -> int | None:
    """SendMessage con tiempo límite (un programa colgado no cuelga a RawFlow). None = no contestó."""
    user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                                           wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
    r = ctypes.c_size_t()
    ok = user32.SendMessageTimeoutW(hwnd, msg, wp, lp, 0x0002, ms, ctypes.byref(r))   # SMTO_ABORTIFHUNG
    return int(r.value) if ok else None


def dialog_text(edit) -> str | None:
    n = _msg(edit, 0x000E)                                          # WM_GETTEXTLENGTH
    if n is None:
        return None
    buf = ctypes.create_unicode_buffer(n + 2)
    if _msg(edit, 0x000D, len(buf), ctypes.cast(buf, ctypes.c_void_p).value) is None:   # WM_GETTEXT
        return None
    return buf.value


def dialog_set_text(edit, text: str) -> bool:
    """(5.19) Pone `text` en el cuadro `edit` por mensaje (WM_SETTEXT), sin teclado. True = se lee de vuelta igual."""
    try:
        buf = ctypes.create_unicode_buffer(str(text))
        _msg(edit, 0x000C, 0, ctypes.cast(buf, ctypes.c_void_p).value)
        got = dialog_text(edit)
        return got is not None and got.strip().lower() == str(text).strip().lower()
    except Exception:  # noqa: BLE001
        return False


def file_dialogs(exe: str, words=("carpeta", "folder", "guardar", "save", "abrir", "open", "examinar", "export")):
    """Diálogos estándar de Windows (#32770) del programa `exe` cuyo título lleva alguna de `words`."""
    out = []
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    for w in windows(exe=exe):
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(w["hwnd"], buf, 64)
        if buf.value == "#32770" and any(k in w["title"].lower() for k in words):
            out.append(w)
    return out


def _type_in(edit, text: str) -> bool:
    """Teclea `text` SOLO en el cuadro `edit` (WM_CHAR, letra a letra): sin el teclado de la persona. True = se lee de vuelta igual."""
    _msg(edit, 0x00B1, 0, -1)                                       # EM_SETSEL: todo lo que había…
    _msg(edit, 0x0102, 8, 0)                                        # …fuera
    crudo = str(text).encode("utf-16-le")
    for i in range(0, len(crudo), 2):
        _msg(edit, 0x0102, int.from_bytes(crudo[i:i + 2], "little"), 0)
    got = dialog_text(edit)
    return got is not None and got.strip().lower() == str(text).strip().lower()


def dialog_cancel(hwnd, wait_s: float = 3.0) -> bool:
    """«Cancelar» de ese diálogo, por mensaje. ¿Se cerró?"""
    try:
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.IsWindow.argtypes = [wintypes.HWND]
        user32.PostMessageW(hwnd, 0x0111, 2, 0)                                             # WM_COMMAND IDCANCEL
        t0 = time.monotonic()
        while user32.IsWindow(hwnd) and user32.IsWindowVisible(hwnd):
            if time.monotonic() - t0 > wait_s:
                return False
            time.sleep(0.05)
        return True
    except Exception:  # noqa: BLE001
        return False


def dialog_accept(hwnd, path: str, wait_s: float = 6.0, typed: bool = False, twice: bool = False) -> bool:
    """Escribe `path` en el campo de la ruta del diálogo `hwnd` y pulsa su Aceptar («Elegir carpeta», «Seleccionar
    carpeta», «Guardar»…), todo por mensajes. True = el diálogo se cerró (aceptó la ruta). False = no es un diálogo
    así, la ruta no entró o siguió abierto (entonces, lo de siempre: clic con OCR)."""
    try:
        edit = _dlg_edit(hwnd)
        if not edit:
            return False
        if typed:                       # (26-dic-2026) en «Guardar como», puesta de golpe se veía pero Windows no la daba por escrita: Luminar
            if not _type_in(edit, path):                     # guardaba con su nombre de siempre. Letra a letra, sí
                return False
        else:
            buf = ctypes.create_unicode_buffer(str(path))
            _msg(edit, 0x000C, 0, ctypes.cast(buf, ctypes.c_void_p).value)                    # WM_SETTEXT
            got = dialog_text(edit)
            if got is None or got.strip().lower() != str(path).strip().lower():
                return False
        user32.GetDlgItem.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetDlgItem.restype = wintypes.HWND
        ok = user32.GetDlgItem(hwnd, 1)                                                     # IDOK
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.PostMessageW(hwnd, 0x0111, 1, ctypes.cast(ok, ctypes.c_void_p).value or 0)   # WM_COMMAND IDOK
        user32.IsWindow.argtypes = [wintypes.HWND]
        t0 = time.monotonic()
        while user32.IsWindow(hwnd) and user32.IsWindowVisible(hwnd) and time.monotonic() - t0 < wait_s:
            time.sleep(0.05)
            if twice and time.monotonic() - t0 > 1.5:                # (al elegir carpeta, el primer Aceptar entra en ella y el segundo la elige)
                twice = False
                user32.PostMessageW(hwnd, 0x0111, 1, ctypes.cast(ok, ctypes.c_void_p).value or 0)
        return not (user32.IsWindow(hwnd) and user32.IsWindowVisible(hwnd))
    except Exception:  # noqa: BLE001
        return False
