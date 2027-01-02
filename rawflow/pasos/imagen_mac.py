"""Imagen AI en el Mac con la MISMA lógica que en Windows (imagen_win): qué se lee, qué se pulsa y qué se comprueba se decide allí, y aquí solo están «las manos»
del Mac (leer la pantalla, clic, teclas, el selector de carpetas, abrir y cerrar la app).

(1-ene-2027) Hasta hoy el Mac llevaba su propia copia de todo el paso (imagen_ui), escrita en noviembre para una pantalla de 1280 × 832 y la Imagen de entonces:
buscaba «Siguiente», «Revisa ediciones» y el número de fotos en coordenadas fijas (en otro Mac, o con un monitor, no estaban ahí) y no tenía nada de lo aprendido
después en Windows: salir del proyecto si Imagen se mete en él, los anuncios, el perfil y las herramientas de siempre, la prueba agotada, el clic que no entra… Y si
fallaba entre escribir el nombre y «Crear proyecto», dejaba apuntado un proyecto que no existía y el evento se quedaba sin salida."""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

from rawflow.pasos import imagen_ui as ui, imagen_win as iw

APP = Path("/Applications/ImagenAI.app")
# Los sitios que imagen_win mira («el 14 % de arriba») se midieron en una ventana de este tamaño. Lo que Imagen pinta pegado a la izquierda y arriba (barra
# lateral, pestañas, títulos de las columnas) mide siempre lo mismo: en la pantalla de un portátil ese 14 % son otros puntos.
MEDIDA = (1942, 1102)
TECLAS = {"ctrl+a": ("a", "command"), "esc": ("53", ""), "enter": ("36", ""), "tab": ("48", ""), "backspace": ("51", "")}
MIRA_CADA = 10.0                     # segundos entre una mirada y otra a dónde está la ventana de Imagen


class Manos(iw.Screen):
    """La pantalla del Mac con las órdenes de imagen_win.Screen."""
    MAC = True

    def __init__(self, log, should_stop=lambda: False):
        self.m = ui.Screen(log, should_stop)
        self.log, self.should_stop, self.exe = log, should_stop, iw.EXE
        self._last, self._visto, self._selector = ("", []), -1e9, False
        self.rect = (0.0, 29.0, 1280.0, 803.0)

    # ---- la ventana
    def _mira(self, ya: bool = False) -> None:
        if self._selector or (not ya and time.time() - self._visto < MIRA_CADA):      # (con el selector abierto, «la ventana 1» de Imagen es él: no se mide ni se estira)
            return
        self._visto = time.time()
        x, y, w, h = ui._win(ui.IMAGEN_APP)
        px, py, pw, ph = ui.pantalla()
        if w < 0.9 * pw or h < 0.8 * ph or abs(x - px) > 40 or abs(y - py) > 60:        # movida, encogida o en otro monitor: RawFlow solo ve el principal
            self.m.fill(ui.IMAGEN_APP)
            x, y, w, h = ui._win(ui.IMAGEN_APP)
        self.rect = (float(x), float(y), float(w), float(h))

    def window(self) -> dict:
        return {"rect": self.rect, "hwnd": 0, "title": ui.IMAGEN_APP, "min": False}
    main_window = window

    def front(self, force: bool = False) -> None:
        if force:
            self.m._fcheck = 0.0
        self.m.keep_front()
        self._mira(force)

    def activate(self, *_a, **_k) -> None:
        self.m.activate(ui.IMAGEN_APP)
        self._mira(True)

    def agranda(self) -> bool:
        antes = self.rect
        self.m.fill(ui.IMAGEN_APP)
        self._mira(True)
        return abs(self.rect[2] - antes[2]) > 20 or abs(self.rect[3] - antes[3]) > 20

    def lanza(self, _wait: float = 90) -> None:
        """Imagen abierta y delante, sin un menú ni un selector de carpetas a medias de un intento anterior (Esc dos veces)."""
        if not APP.exists():
            raise ui.UIError("No encuentro la app ImagenAI en Aplicaciones.")
        ui.dismiss_crash_dialogs()
        abierta = subprocess.run(["pgrep", "-x", ui.IMAGEN_APP], capture_output=True).returncode == 0
        if not abierta:
            self.log("Imagen: abriendo la app…")
        subprocess.run(["open", "-a", ui.IMAGEN_APP], check=False)
        self.activate()
        for _ in range(2 if abierta else 0):
            self.esc()
            time.sleep(0.3)

    def cierra(self) -> None:
        subprocess.run(["osascript", "-e", f'tell application "{ui.IMAGEN_APP}" to quit'], capture_output=True, timeout=20)
        t0 = time.time()
        while time.time() - t0 < 12 and subprocess.run(["pgrep", "-x", ui.IMAGEN_APP], capture_output=True).returncode == 0:
            time.sleep(0.5)
        subprocess.run(["pkill", "-x", ui.IMAGEN_APP], capture_output=True)
        time.sleep(1.5)

    # ---- los ojos
    def ocr(self, scale: int = 1, region=None) -> list[dict]:
        """(la lectura del Mac es siempre a la resolución de verdad de la pantalla: no hay nada que ampliar). Solo lo que hay en la ventana de Imagen."""
        self._mira()
        x, y, w, h = self.rect
        return [b for b in self.m.ocr() if x - 2 <= b["x"] + b["w"] / 2 <= x + w + 2 and y - 2 <= b["y"] + b["h"] / 2 <= y + h + 2]

    def ocr_tiles(self, scale: int = 3, cols: int = 3, rows: int = 2) -> list[dict]:
        return self.ocr()

    def inside(self, b: dict, region) -> bool:
        x, y, w, h = self.rect
        cx, cy = b["x"] + b["w"] / 2 - x, b["y"] + b["h"] / 2 - y
        x1 = max(region[2] * w, region[2] * MEDIDA[0]) if region[2] <= 0.1 else region[2] * w
        y1 = max(region[3] * h, region[3] * MEDIDA[1]) if region[3] <= 0.22 else region[3] * h
        return region[0] * w <= cx <= x1 and region[1] * h <= cy <= y1

    # ---- las manos
    def click(self, x: float, y: float, n: int = 1, restore: bool = True) -> None:
        self.front()
        self.m.click(x, y, n)

    def click_box(self, b: dict, after: float = 0.8, restore: bool = True) -> None:
        self.click(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)
        ui.act(f"clic «{b['t']}»  (+{after}s de espera)")
        time.sleep(after)

    def keys(self, combo: str) -> None:
        self.m.keys(*TECLAS[combo])

    def type(self, text: str, delay: float = 0.0) -> None:
        self.m.type(text)

    def esc(self) -> None:
        self.keys("esc")

    def rueda(self, x: float, y: float, pasos: int) -> None:
        self.m.run("scroll", round(x), round(y), pasos, 2)

    def elige_carpeta(self, carpeta: Path) -> None:
        """El selector de carpetas del Mac. Que Imagen reciba ESTA lo comprueba después imagen_win con su registro y con las fotos que ve, antes de subir nada. Si la
        ruta no se llegó a leer y su registro tampoco dice cuál recibió, no se sigue: sería la del evento anterior, con las mismas fotos a la vista."""
        self._selector = True
        try:
            self._elige(carpeta)
        finally:
            self._selector = False

    def _elige(self, carpeta: Path) -> None:
        marca = iw._log_mark()
        for k in range(3):                                # sin el selector delante, la ruta se escribiría en lo que hubiera
            try:
                self.wait("Elegir carpeta", timeout=6)
                break
            except ui.UIError as e:
                if "Cancelado" in str(e) or k == 2:
                    raise
                self.tap("Explorar", timeout=8, pick=-1, after=1.2)
        leida = self.m.goto_folder(carpeta)
        b = self.wait("Elegir carpeta", "Nombra tu proyecto", timeout=20)        # (si ⌘⇧G se perdió, el Intro ya eligió la que hubiera)
        if "elegir" in ui.norm(b["t"]):
            self.click_box(b, after=1)
        if leida:
            return
        t0 = time.time()
        while time.time() - t0 < 5:
            if "files.isDirectory" in iw._log_since(marca):
                return                                    # (cuál, lo mira imagen_win.otra_carpeta)
            time.sleep(0.5)
        raise ui.UIError(f"El selector de Imagen no fue a «{Path(carpeta).name}» (no leo la ruta ni Imagen la dice): no subo nada.")

    def mientras_edita(self) -> None:
        ui.prelaunch_bridge()

    def diagnostico(self, label: str, boxes=None) -> None:
        ui._diag(self.m, "".join(c if c.isalnum() else "-" for c in ui.norm(label))[:50], [dict(b, t=iw._redact(b["t"])) for b in (boxes or [])])

    def holding(self):
        import contextlib
        return contextlib.nullcontext()


def edita(log, should_stop, dng_dir: Path, project: str, photo_type: str, charge_ok: bool = True, wait_minutes: int = 90) -> bool:
    """Crea (o retoma) el proyecto de esa carpeta, espera y baja las ediciones a los DNG. True si lo hizo entero; False si retomó uno ya creado (su tiempo no es el
    de un evento normal: no se aprende)."""
    dng_dir = Path(dng_dir)
    nuevo = not (dng_dir / ".rawflow_imagen_proyecto").exists()
    if not nuevo:
        ui.prelaunch_bridge()                         # (ya se creó: Bridge, listo para cuando acabe)
    iw.edit(dng_dir.parent, dng_dir.name, log, should_stop, project=project, photo_type=photo_type, progress=ui.PROG[0],
            charge_ok=charge_ok, wait_minutes=wait_minutes, pantalla=Manos(log, should_stop))
    return nuevo


def empieza(log, should_stop, dng_dir: Path, project: str, photo_type: str) -> str:
    """Por tandas: crea el proyecto y lo deja subiendo. → su nombre."""
    s = Manos(log, should_stop)
    iw._open_projects(s)
    nombre = iw.free_name(project, [b["t"] for b in s.ocr()])
    return iw._create_project(s, Path(dng_dir), nombre, photo_type, Path(dng_dir) / ".rawflow_imagen_proyecto")


def archiva(log, should_stop, project: str) -> bool:
    """Archiva en Imagen el proyecto del evento (ya descargado y exportado) para que la lista quede limpia. Se puede recuperar desde «Archivados». Comprueba que la
    fila no se mueve antes de abrir su menú y que, después, ese proyecto (y solo ese) desapareció de la lista."""
    s = Manos(log, should_stop)
    s.activate()
    iw._close_uploads(s)
    columna = lambda boxes: {iw._ocr_key(b["t"]) for b in boxes if b["x"] < iw._columns(s, boxes)["perfil"] - 10 and b["y"] > s.rect[1] + 120}     # noqa: E731
    for _ in range(3):
        r1 = iw._row(s, project, s.ocr())
        if r1 is None:
            return False
        time.sleep(0.7)
        boxes = s.ocr()
        r2 = iw._row(s, project, boxes)
        if r2 is None or abs(r2["y"] - r1["y"]) > 3:      # la lista aún se está moviendo
            continue
        antes = columna(boxes)
        x, _y, w, _h = s.rect
        s.click(x + w - 51, r2["y"] + r2["h"] / 2)        # «⋮» al final de esa fila
        try:
            s.wait("Archivar", timeout=4)
        except ui.UIError as e:
            if "Cancelado" in str(e):
                raise
            s.esc()
            continue
        opcion = [b for b in s.ocr() if ui.norm(b["t"]).strip(" •·") == "archivar"]
        if not opcion:
            s.esc()
            continue
        s.click_box(opcion[0], after=1.5)
        quedan = [columna(s.ocr()) for _ in range(2)]     # (dos lecturas: una que se coma esa fila no es que se archivara)
        if iw._ocr_key(project) in antes and all(q and iw._ocr_key(project) not in q for q in quedan):
            log(f"Imagen: proyecto «{project}» archivado (la lista queda limpia).")
            return True
    log(f"   (no pude archivar «{project}» en Imagen)")
    return False
