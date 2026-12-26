"""Mediciones del Mac para la pantalla de proceso: CPU, GPU, memoria, red (MB/s de subida) y qué programas están
trabajando y cuánto usan. Un hilo las toma cada 2 s (la GPU cada 4 s y la batería cada 20 s) y las deja en live.
Gasta muy poco (~20 ms por vuelta) para no quitarle nada al proceso."""
from __future__ import annotations

import re
import subprocess
import threading
import time

from rawflow import core, live

# (etiqueta en pantalla, palabras del nombre o la ruta del proceso). Incluye sus procesos auxiliares (Helper…).
PROGRAMS = (
    ("DxO PureRAW", ("pureraw",)),
    ("Imagen AI", ("imagenai", "imagen ai")),
    ("Adobe Bridge", ("adobe bridge", "bridge.app")),
    ("Retouch4me", ("retouch4me",)),
    ("CineSlide", ("application support/cineslide", "\\cineslide\\")),      # Mac · Windows (Program Files\CineSlide)
    ("Luminar Neo", ("luminar",)),             # (30-nov-2026) paso 6: no salía en «Usan el equipo» mientras trabajaba
    ("DaVinci Resolve", ("resolve.exe", "\\davinci resolve\\", "/davinci resolve")),   # tarjeta gráfica: frena a
    #                                            Retouch4me hasta ×4; que se vea si está gastando mientras hay evento
    ("RawFlow", ("rawflow",)),
    ("Spotlight", ("mdworker", "mds_stores")),
)


_NO_NVIDIA = [False]          # sin nvidia-smi en este equipo: no volver a intentarlo cada 4 s


def gpu_info() -> dict[str, object]:
    """Tarjeta gráfica: {"gpu": uso 0-100, "vram_used": GB, "vram_total": GB, "gpu_temp": °C}. En el Mac solo el uso
    (la memoria es la del sistema); en Windows, de nvidia-smi (la tarjeta más ocupada si hay varias). {} si no se
    puede leer."""
    if core.SYSTEM == "Darwin":
        g = gpu_percent()
        return {} if g is None else {"gpu": g}
    if core.SYSTEM != "Windows" or _NO_NVIDIA[0]:
        return {}
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
                            "--format=csv,noheader,nounits"], capture_output=True, timeout=5, **core.TEXT,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        _NO_NVIDIA[0] = True
        return {}
    except subprocess.SubprocessError:
        return {}
    best: dict[str, object] = {}
    for line in r.stdout.splitlines() if r.returncode == 0 else ():
        try:
            use, used, total, temp = [float(x) for x in line.split(",")[:4]]
        except ValueError:                             # «[N/A]» en algún dato: esa tarjeta no se cuenta
            continue
        if not best or use > best["gpu"]:
            best = {"gpu": int(use), "vram_used": used / 1024, "vram_total": total / 1024, "gpu_temp": int(temp)}
    return best


def gpu_percent() -> int | None:
    """Uso de la tarjeta gráfica (0-100) que publica macOS; None si no se puede leer."""
    if core.SYSTEM != "Darwin":
        return None
    try:
        out = subprocess.run(["ioreg", "-r", "-d", "1", "-w", "0", "-c", "IOAccelerator"],
                             capture_output=True, text=True, timeout=3).stdout
    except Exception:  # noqa: BLE001
        return None
    m = re.search(r'"Device Utilization %"=(\d+)', out)
    return int(m.group(1)) if m else None


class Sampler(threading.Thread):
    def __init__(self, every: float = 2.0):
        super().__init__(daemon=True)
        self.every = every
        self._stop = threading.Event()
        self._procs: dict[int, object] = {}        # pid → psutil.Process (para medir su CPU entre vueltas)
        self._label: dict[int, str | None] = {}

    def stop(self):
        self._stop.set()

    def _label_of(self, p) -> str | None:
        pid = p.pid
        if pid in self._label:
            return self._label[pid]
        lab = None
        try:
            name = (p.info.get("name") or "").lower()
            text = name
            if not any(w in name for _, ws in PROGRAMS for w in ws):
                try:
                    text += " " + (p.exe() or "").lower()
                except Exception:  # noqa: BLE001
                    pass
            for label, words in PROGRAMS:
                if any(w in text for w in words):
                    lab = label
                    break
        except Exception:  # noqa: BLE001
            pass
        self._label[pid] = lab
        return lab

    def run(self):
        try:
            import psutil
        except Exception:  # noqa: BLE001
            return
        psutil.cpu_percent(None)
        net0 = psutil.net_io_counters()
        t_net = time.monotonic()
        gpu, t_gpu, power, t_pow = {}, 0.0, (True, None, None), 0.0
        while not self._stop.wait(self.every):
            try:
                now = time.monotonic()
                cpu = psutil.cpu_percent(None)
                vm = psutil.virtual_memory()
                net = psutil.net_io_counters()
                dt = max(0.1, now - t_net)
                up = (net.bytes_sent - net0.bytes_sent) / dt / 1e6
                down = (net.bytes_recv - net0.bytes_recv) / dt / 1e6
                net0, t_net = net, now
                if now - t_gpu >= 4:
                    gpu, t_gpu = gpu_info(), now
                if now - t_pow >= 20:
                    power, t_pow = core.power_state(), now
                per: dict[str, float] = {}
                seen = set()
                for p in psutil.process_iter(["name"]):
                    lab = self._label_of(p)
                    if not lab:
                        continue
                    seen.add(p.pid)
                    q = self._procs.get(p.pid)
                    if q is None:
                        self._procs[p.pid] = p
                        try:
                            p.cpu_percent(None)            # primera vez: solo arranca la medida
                        except Exception:  # noqa: BLE001
                            pass
                        continue
                    try:
                        per[lab] = per.get(lab, 0.0) + q.cpu_percent(None)
                    except Exception:  # noqa: BLE001
                        pass
                for pid in [k for k in self._procs if k not in seen]:
                    self._procs.pop(pid, None)
                    self._label.pop(pid, None)
                procs = sorted(((k, v) for k, v in per.items() if v >= 1.0), key=lambda kv: -kv[1])
                if self._stop.is_set():                # (26-dic-2026: parado a media lectura, la apuntaba en el evento siguiente)
                    break
                live.set_metrics({"cpu": cpu, "gpu": gpu.get("gpu"), "vram_used": gpu.get("vram_used"),
                                  "vram_total": gpu.get("vram_total"), "gpu_temp": gpu.get("gpu_temp"),
                                  "mem_used": vm.used / 1e9, "mem_total": vm.total / 1e9, "mem_pct": vm.percent,
                                  "up": max(0.0, up), "down": max(0.0, down), "procs": procs, "power": power,
                                  "ncpu": psutil.cpu_count() or 1})
            except Exception:  # noqa: BLE001
                pass
