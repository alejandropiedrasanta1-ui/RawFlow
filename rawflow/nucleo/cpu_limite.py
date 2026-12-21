"""(4.65, mejora 2) ¿La BIOS frena la CPU cuando trabaja con todos los núcleos? (límite de potencia)

En el PC de RawFlow (i7-14700F) la BIOS limita la CPU a 65 W. Medido el 5-dic-2026 con el contador de Windows:
con poca carga va a 200-240 % de su frecuencia nominal (2,1 GHz → 4,2-5,1 GHz); con los 28 hilos ocupados se queda
en 145 % (3,06 GHz) DESDE EL PRIMER SEGUNDO, sin punta inicial (el límite corto también está bajo). Sin límite, ese
procesador con todos los núcleos rondaría el 210 %. Eso no se cambia desde un programa: es una decisión de la BIOS
(PL1/PL2, «Power Limit»). RawFlow solo lo MIDE durante el evento y lo dice una vez, con los números.

Cómo: «% Processor Performance» (frecuencia real respecto a la nominal) y «% Processor Time» (carga), leídos cada 2 s
con PDH (ctypes, sin dependencias). Referencia: la frecuencia con POCA carga (2-35 %), cuando el procesador puede ir a
tope. Tramos de carga alta (≥ 90 % durante 20 s o más): su frecuencia sostenida. Si en 2 tramos o más la sostenida se
queda por debajo del 80 % de la referencia, hay límite de potencia. Solo en PCs de mesa con Windows (un portátil se
limita siempre a sí mismo); en el Mac y si algo falla: nada.
"""
from __future__ import annotations

import ctypes
import sys
import threading
from typing import List, Optional, Tuple

BUSY = 90.0            # % de carga para contar como «todos los núcleos»
LIGHT = (2.0, 35.0)    # % de carga «poca»: la CPU puede ir a su frecuencia máxima
SUSTAIN_S = 20.0       # s seguidos ocupada para contar el tramo
SKIP_S = 6.0           # s del principio de un tramo que no cuentan para la sostenida (aún arrancando)
RATIO = 0.80           # sostenida < 80 % de la referencia → limitada (medido aquí: 0,63)
MIN_SPANS = 2
MIN_LIGHT = 10
EVERY = 2.0


def _median(v: List[float]) -> float:
    s = sorted(v)
    return s[len(s) // 2]


def verdict(spans: List[Tuple[float, float]], base_mhz: float = 0, light: Optional[List[float]] = None) -> str:
    """spans: [(punta %, sostenida %)] de cada tramo largo con todos los núcleos; light: rendimiento % con poca carga.
    Devuelve el aviso o ""."""
    good = [(p, s) for p, s in spans if p > 0 and s > 0]
    if len(good) < MIN_SPANS:
        return ""
    light = [x for x in (light or []) if x > 0]
    ref = max(_median([p for p, _ in good]),
              sorted(light)[int(len(light) * 0.75)] if len(light) >= MIN_LIGHT else 0.0)
    sus = _median([s for _, s in good])
    if sus >= RATIO * ref:
        return ""
    if base_mhz:
        a, b = (f"{x * base_mhz / 100000:.1f} GHz".replace(".", ",") for x in (ref, sus))
    else:
        a, b = f"{ref:.0f} %", f"{sus:.0f} %"
    return (f"La CPU va a {a} con poca carga, pero con todos los núcleos trabajando se queda en {b} ({len(good)} "
            "tramos medidos en este evento): es el límite de potencia de la BIOS (PL1/PL2). Con un límite más alto "
            "los pasos de CPU irían más rápido, pero es una decisión tuya en la BIOS (más calor y consumo).")


def _desktop() -> bool:
    try:
        import psutil
        return psutil.sensors_battery() is None
    except Exception:  # noqa: BLE001
        return True


class Watch:
    """Mide en un hilo mientras dura el evento. `stop()` devuelve el aviso (o "")."""

    def __init__(self):
        self.spans: List[Tuple[float, float]] = []
        self.light: List[float] = []
        self._stop = threading.Event()
        self._th: Optional[threading.Thread] = None
        self.base_mhz = 0.0

    def start(self) -> "Watch":
        if sys.platform != "win32" or not _desktop():
            return self
        self._th = threading.Thread(target=self._loop, name="cpu-limite", daemon=True)
        self._th.start()
        return self

    def stop(self) -> str:
        self._stop.set()
        if self._th is not None:
            self._th.join(5)
        try:
            return verdict(self.spans, self.base_mhz, self.light)
        except Exception:  # noqa: BLE001
            return ""

    def feed(self, perf: float, util: float, state: list) -> None:
        """Una lectura. state = [s ocupada, punta, [sostenidas]] (se separa para poder probarlo sin contadores)."""
        if util >= BUSY:
            state[0] += EVERY
            if state[0] <= SKIP_S:
                state[1] = max(state[1], perf)
            else:
                state[2].append(perf)
            return
        self.close_span(state)
        if LIGHT[0] <= util <= LIGHT[1] and len(self.light) < 2000:
            self.light.append(perf)

    def close_span(self, state: list) -> None:
        if state[0] >= SUSTAIN_S and len(state[2]) >= 3:
            self.spans.append((state[1] or max(state[2]), _median(state[2])))
        state[:] = [0.0, 0.0, []]

    def _loop(self):
        try:
            q = _Pdh()
        except Exception:  # noqa: BLE001  (sin contadores: no se mide)
            return
        try:
            self.base_mhz = _base_mhz()
            state = [0.0, 0.0, []]
            q.read()
            while not self._stop.wait(EVERY):
                perf, util = q.read()
                if perf is not None and util is not None:
                    self.feed(perf, util, state)
            self.close_span(state)
        except Exception:  # noqa: BLE001
            pass
        finally:
            q.close()




def _base_mhz() -> float:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return float(winreg.QueryValueEx(k, "~MHz")[0])
    except Exception:  # noqa: BLE001
        return 0.0


class _FmtValue(ctypes.Structure):
    _fields_ = [("CStatus", ctypes.c_ulong), ("doubleValue", ctypes.c_double)]


class _Pdh:
    PERF = r"\Processor Information(_Total)\% Processor Performance"
    UTIL = r"\Processor Information(_Total)\% Processor Time"
    PDH_FMT_DOUBLE = 0x00000200

    def __init__(self):
        self.pdh = ctypes.WinDLL("pdh")
        self.q = ctypes.c_void_p()
        if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.q)):
            raise OSError("PdhOpenQuery")
        self.c = []
        for path in (self.PERF, self.UTIL):
            h = ctypes.c_void_p()
            if self.pdh.PdhAddEnglishCounterW(self.q, ctypes.c_wchar_p(path), None, ctypes.byref(h)):
                self.close()
                raise OSError("PdhAddEnglishCounter")
            self.c.append(h)

    def read(self) -> Tuple[Optional[float], Optional[float]]:
        if self.pdh.PdhCollectQueryData(self.q):
            return None, None
        out = []
        for h in self.c:
            v = _FmtValue()
            r = self.pdh.PdhGetFormattedCounterValue(h, self.PDH_FMT_DOUBLE, None, ctypes.byref(v))
            out.append(v.doubleValue if r == 0 else None)
        return out[0], out[1]

    def close(self):
        try:
            if self.q:
                self.pdh.PdhCloseQuery(self.q)
                self.q = ctypes.c_void_p()
        except Exception:  # noqa: BLE001
            pass
