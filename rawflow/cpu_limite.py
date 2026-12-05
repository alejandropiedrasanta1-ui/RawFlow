"""(4.65, mejora 2) ¿La CPU baja de frecuencia con carga sostenida? (límite de potencia de la BIOS)

En el PC de RawFlow (i7-14700F) la BIOS limita la CPU a 65 W: medido 4,4 GHz los primeros 8 s y 2,68 GHz después
(1-dic-2026). Eso no se puede cambiar desde un programa: es una decisión de la BIOS (PL1/PL2, «Long Duration Power
Limit»). RawFlow solo lo MIDE durante el evento y lo dice una vez en el registro, con los números.

Cómo: los contadores de Windows «% Processor Performance» (frecuencia real respecto a la nominal) y «% Processor
Time» (carga), leídos cada 2 s con PDH (ctypes, sin dependencias). Con la CPU ocupada (≥ 80 %) se guarda la
frecuencia más alta de los primeros segundos de cada tramo de carga y la de después de 20 s seguidos. Si la sostenida
se queda por debajo del 75 % de la punta en al menos 3 tramos, hay límite de potencia. En el Mac y si algo falla: nada.
"""
from __future__ import annotations

import ctypes
import sys
import threading
import time
from typing import List, Optional, Tuple

BUSY = 80.0            # % de carga para contar como «ocupada»
SUSTAIN_S = 20.0       # s seguidos ocupada para medir la frecuencia «sostenida»
PEAK_S = 6.0           # s del principio de un tramo donde se mira la punta
RATIO = 0.75           # sostenida < 75 % de la punta → limitada
MIN_SPANS = 3
EVERY = 2.0


def verdict(spans: List[Tuple[float, float]], base_mhz: float = 0) -> str:
    """spans: [(punta %, sostenida %)] de cada tramo de carga larga. Devuelve el aviso o ""."""
    good = [(p, s) for p, s in spans if p > 0 and s > 0]
    if len(good) < MIN_SPANS:
        return ""
    low = [(p, s) for p, s in good if s < RATIO * p]
    if len(low) * 2 < len(good):                      # la mayoría de los tramos
        return ""
    peak = sorted(p for p, _ in low)[len(low) // 2]
    sus = sorted(s for _, s in low)[len(low) // 2]
    if base_mhz:
        a, b = f"{peak * base_mhz / 100000:.1f} GHz", f"{sus * base_mhz / 100000:.1f} GHz"
    else:
        a, b = f"{peak:.0f} %", f"{sus:.0f} %"
    return (f"La CPU baja de {a} a {b} cuando trabaja más de unos segundos seguidos ({len(low)} de {len(good)} "
            "tramos): es el límite de potencia de la BIOS (PL1, «Long Duration Power Limit»). Con el límite más alto "
            "los pasos de CPU irían más rápido, pero es una decisión tuya en la BIOS (más calor y consumo).")


class Watch:
    """Mide en un hilo mientras dura el evento. `stop()` devuelve el aviso (o "")."""

    def __init__(self):
        self.spans: List[Tuple[float, float]] = []
        self._stop = threading.Event()
        self._th: Optional[threading.Thread] = None
        self.base_mhz = 0.0

    def start(self) -> "Watch":
        if sys.platform != "win32":
            return self
        self._th = threading.Thread(target=self._loop, name="cpu-limite", daemon=True)
        self._th.start()
        return self

    def stop(self) -> str:
        self._stop.set()
        if self._th is not None:
            self._th.join(5)
        try:
            return verdict(self.spans, self.base_mhz)
        except Exception:  # noqa: BLE001
            return ""

    def _loop(self):
        try:
            q = _Pdh()
        except Exception:  # noqa: BLE001  (sin contadores: no se mide)
            return
        try:
            self.base_mhz = _base_mhz()
            t_busy, peak, sus = 0.0, 0.0, []
            q.read()
            while not self._stop.wait(EVERY):
                perf, util = q.read()
                if perf is None or util is None:
                    continue
                if util >= BUSY:
                    t_busy += EVERY
                    if t_busy <= PEAK_S:
                        peak = max(peak, perf)
                    elif t_busy >= SUSTAIN_S:
                        sus.append(perf)
                else:
                    if peak and len(sus) >= 3:
                        self.spans.append((peak, sorted(sus)[len(sus) // 2]))
                    t_busy, peak, sus = 0.0, 0.0, []
            if peak and len(sus) >= 3:
                self.spans.append((peak, sorted(sus)[len(sus) // 2]))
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
