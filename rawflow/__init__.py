"""RawFlow: importa RAW de memorias y los manda a DxO.

Estructura (21-dic-2026, el usuario: «ordena mejor las carpetas y estructurar»):

    rawflow/            el motor: core, la Selección IA (seleccion, seleccion_win, clip_win, gemma_win, ia_mac) y lo
                        que corre como proceso aparte (*_run.py, winlock, cineslide_run, r4m_worker.js), más sus
                        recursos (fondo, fonts, modelos, preajustes_base, RawFlow.ico). Se queda plano porque la IA
                        local del Mac lleva una copia aparte de estos .py (build_mac.sh, «ia_py/rawflow»).
    rawflow/nucleo/     la secuencia de un evento (pipeline), tiempos, en vivo, problemas, informe, actualizaciones
    rawflow/pasos/      cada programa del evento: Imagen AI y Bridge, Retouch4me, Luminar, JPEGmini, CineSlide, etiquetas
    rawflow/edicion/    «Editar con RawFlow»: nivelado, balance de blancos y sus modelos
    rawflow/gestor/     ⚙ › Programas: detectar, instalar, desinstalar desde la raíz, preajustes y cuentas
                        (gestor, no «programas»: ese nombre es el del módulo programas.py)
    rawflow/ui/         ventana principal, pantalla de proceso, tema, widgets, ventanas y animaciones
    rawflow/sistema/    Windows: pantalla (OCR, ventanas, monitores) y optimización del equipo
    rawflow/mac/        solo Mac: permisos, abrir sola, máquina virtual, diálogo de la IA local

Los nombres de siempre siguen valiendo: «from rawflow import pipeline» o «rawflow.app» dan el mismo módulo que
«rawflow.nucleo.pipeline» o «rawflow.ui.app» (la tabla NOMBRES de abajo). Así no se rompen las pruebas, los scripts,
la compilación del Mac ni lo que otras sesiones escriban con los nombres de antes.
"""
import importlib
import importlib.abc
import importlib.util
import sys
from pathlib import Path

__version__ = "5.50"

RAIZ = Path(__file__).resolve().parent          # la carpeta del paquete (en la app compilada, _MEIPASS/rawflow)

_GRUPOS = {
    "nucleo": ("pipeline", "timing", "live", "metrics", "informe", "problemas", "update", "descartar", "tipo_evento",
               "opciones", "cpu_limite", "cola", "comprobar", "fecha"),
    "pasos": ("imagen", "imagen_ui", "imagen_win", "imagen_mac", "imagen_datos", "arams_ui", "retouch_engine", "luminar_mac",
              "luminar_win", "luminar_directo", "bridge_directo", "imagen_directo", "sesion", "jpegmini_win", "cineslide_mcp", "etiquetas", "partes"),
    "edicion": ("nivelar", "nivelar_modelo", "nivelar_modelo_dino", "balance"),
    "gestor": ("programas", "programas_admin", "programas_ui", "preajustes", "cuentas", "actualizaciones", "actualizar"),
    "ui": ("app", "anim", "runscreen", "theme", "ux", "ux_dialogos", "widgets", "stepicons", "titlebar", "muro",
           "cullview", "malas_dialog", "overlays", "envivo", "imagen_dialog", "colapanel", "iconos", "piezas", "dibujos",
           "isla_piezas", "isla", "isla_proceso", "isla_motion", "isla_cierres", "isla_criba", "videos", "a_salvo"),
    "sistema": ("winscreen", "winopt", "inputlock", "huella"),
    "mac": ("autostart", "permissions", "permissions_dialog", "vm", "vm_auto", "vm_dialog", "vm_programas", "instalador", "instalador_ventana",
            "ia_mac_dialog", "pieza"),
}
NOMBRES = {m: f"{grupo}.{m}" for grupo, mods in _GRUPOS.items() for m in mods}   # «app» → «ui.app»


class _NombreDeSiempre(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """«rawflow.app» → el mismo objeto que «rawflow.ui.app» (un solo módulo, dos nombres)."""

    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith("rawflow.") and fullname.count(".") == 1 and fullname[8:] in NOMBRES:
            return importlib.util.spec_from_loader(fullname, self)
        return None

    def create_module(self, spec):
        real = importlib.import_module("rawflow." + NOMBRES[spec.name[8:]])
        sys.modules[spec.name] = real
        return real

    def exec_module(self, module):
        pass                                     # (ya se ejecutó con su nombre de verdad)

    # (21-dic-2026) «python -m rawflow.winopt»: runpy pide el código al cargador; se da el del archivo de verdad
    def _real(self, fullname):
        return importlib.util.find_spec("rawflow." + NOMBRES[fullname[8:]])

    def get_code(self, fullname):
        s = self._real(fullname)
        return s.loader.get_code(s.name)

    def get_source(self, fullname):
        s = self._real(fullname)
        return s.loader.get_source(s.name)

    def is_package(self, fullname):
        return False


if not any(isinstance(f, _NombreDeSiempre) for f in sys.meta_path):
    sys.meta_path.insert(0, _NombreDeSiempre())
