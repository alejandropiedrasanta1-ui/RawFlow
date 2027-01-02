"""El paso de Luminar en Windows sin el ratón ni el teclado de la persona: cada control, por su nombre interno (sistema/uia.py), y lo hecho, comprobado.

(31-dic-2026, evento de prueba) Luminar le tuvo el teclado 41 s para 2 fotos: abrir Preajustes, copiar, elegir todas, pegar y exportar iban con ratón de
verdad y leyendo la pantalla. Probado con Luminar 1.29.3 a la vista, sin mandar ni una tecla ni un clic: obedece todo menos el propio preajuste, que
quiere un clic de verdad (su interruptor se marca, pero no aplica nada). Ese es el único que queda, y luego se mira que haya quedado aplicado.

De paso, el menú Exportar dice con palabras cuántas fotos hay elegidas: ya no depende de que se lea «1111» en la pantalla (evento del 11-dic).
Cada función: True si quedó hecho; False, y entonces luminar_win sigue como siempre. RAWFLOW_SIN_MANOS=0 las apaga.
"""
from __future__ import annotations

import os
import re
import time

from rawflow.sistema import uia

EXE = "Luminar Neo.exe"
AJUSTES = ("main_menu_image_item", "main_menu_image_adjustments_item")
COPIAR, PEGAR = "main_menu_image_copy_adjustments_item", "main_menu_image_paste_adjustments_item"
JPEG_100 = "publish_menu_quick_export_jpeg_100_item"
VK_ESC, VK_A = (0x1B, 0x01), (0x41, 0x1E)                      # (tecla, su código físico)


def puede() -> bool:
    return uia.OK and os.environ.get("RAWFLOW_SIN_MANOS") != "0" and os.environ.get("RAWFLOW_SIN_APPS") != "1"      # (en las pruebas, el Luminar de verdad ni se toca)


def _seguro(f):
    """Lo que falle por el camino (Luminar cerrado, otra versión…) es un «no»: ya habrá quien lo haga como siempre. Cancelar sí sube."""
    import functools

    @functools.wraps(f)
    def g(*a, **k):
        from rawflow.imagen_win import UIError
        if not puede():
            return False
        try:
            if f(*a, **k):
                return True
            _cierra_menus()
            return False
        except UIError:
            raise
        except Exception:  # noqa: BLE001
            _cierra_menus()
            return False
    return g


def _ventanas() -> tuple[int, list[int]]:
    """(la principal, las de sus menús abiertos)."""
    from rawflow import winscreen as ws
    hs = [(r[2] * r[3], h) for h in uia.ventanas_de(EXE) if (r := ws.windows_rect(h))]
    if not hs:
        raise LookupError("Luminar no está abierto")
    grande = max(hs)[1]
    return grande, [h for a, h in hs if h != grande and a < 600 * 900]


def _cierra_menus() -> None:
    """Los botones que los abren son interruptores: se apagan. (1-ene-2027, evento real: con Esc, el de Exportar se quedó abierto encima de las fotos.) Y a lo que
    siga abierto, Esc (solo a los menús: en la ventana cerraría la foto)."""
    try:
        for i in ("TopbarShareBtn", "topbar_menu_toggle"):
            b = uia.con_id(EXE, i)
            if b is not None and b.marcado and b.marca(False):
                time.sleep(.15)
        for _ in range(4):
            menus = _ventanas()[1]
            if not menus:
                return
            for h in menus:
                uia.tecla_a(h, *VK_ESC)
            uia.espera(lambda: not _ventanas()[1], .35, .05)
    except Exception:  # noqa: BLE001
        pass


def despliega(*ids: str):
    """Con el menú de Luminar abierto, baja por él hasta la última opción y la devuelve (None si no sale). (1-ene-2027) Si al desplegar una no sale la siguiente, se
    le pide otra vez a ella: antes, por una orden perdida se cerraba todo y se empezaba de cero."""
    for i, siguiente in zip(ids, ids[1:]):
        for vez in range(3):
            c = uia.espera(lambda i=i: uia.con_id(EXE, i), 4.0 if not vez else 1.0)
            if c is None:
                return None
            if c.despliega() and uia.espera(lambda s=siguiente: uia.con_id(EXE, s), 1.5 + vez) is not None:
                break
    return uia.espera(lambda: uia.con_id(EXE, ids[-1]), 1.0)


def menu(*ids: str) -> bool:
    """(1-ene-2027, un Luminar de mentira caprichoso) Un menú que se cierra solo o un control que por un momento no sale no es para pasar al ratón: otra vez."""
    from rawflow import luminar_win as lw
    for k in range(4):
        if lw._menu_directo(*ids):
            return True
        if not puede():
            return False
        _cierra_menus()
        time.sleep(.3 + .5 * k)
    return False


def _vivo_en_ajustes(ident: str) -> bool:
    """¿Se puede pulsar ahora esa opción de Imagen → Ajustes? (abre el menú, mira y lo cierra)"""
    logo = uia.espera(lambda: uia.con_id(EXE, "topbar_menu_toggle"), 2.0)
    if logo is None or not logo.marca(True):
        return False
    try:
        c = despliega(*AJUSTES, ident)
        return c is not None and c.vivo
    finally:
        _cierra_menus()


def _abre_el_de_exportar():
    """Abre el menú Exportar → su «JPEG 100 %», o None. (Cerrado con Esc, el botón se queda marcado: entonces la primera vez lo desmarca y la segunda abre.)"""
    for _ in range(4):
        b = uia.espera(lambda: uia.con_id(EXE, "TopbarShareBtn"), 2.0)
        if b is None or not b.pulsa():
            continue
        c = uia.espera(lambda: uia.con_id(EXE, JPEG_100), 2.5)
        if c is not None:
            return c
    return None


def cuantas() -> tuple[int, bool]:
    """(cuántas fotos hay elegidas, si ya se puede exportar), de la cabecera del menú Exportar: «1,111 fotos seleccionadas»."""
    c = _abre_el_de_exportar()
    if c is None:
        return 0, False
    try:
        return _cabecera(), c.vivo
    finally:
        _cierra_menus()


@_seguro
def ocupado() -> bool:
    """¿Sigue pegando? Mientras lo hace, «JPEG 100 %» sale gris (se sabe sin leer «Pegando ajustes…» en la pantalla)."""
    k, vivo = cuantas()
    return k > 0 and not vivo


def _cabecera() -> int:
    for h in _ventanas()[1]:
        r = uia.de_ventana(h)
        for c in r.todos() if r is not None else ():
            if c.tipo == "opcion" and not c.ident and (m := re.match(r"\D{0,3}(\d[\d.,\s\u00a0\u202f]*)", c.nombre)):
                return int(re.sub(r"\D", "", m.group(1)))
    return 0


@_seguro
def elige_todas(n: int) -> bool:
    """La cuadrícula, y Ctrl+A solo para Luminar. True si el menú Exportar dice que están las `n`."""
    if not menu("main_menu_view_item", "main_menu_view_catalog_item"):
        return False
    for vez in range(5):
        g = uia.espera(lambda: uia.con_id(EXE, "GalleryControl"), 8.0)
        if g is None:                                          # (1-ene-2027) pedida y sin salir: la orden se perdió, otra vez (antes, al ratón)
            if not menu("main_menu_view_item", "main_menu_view_catalog_item"):
                return False
            continue
        g.enfoca()
        time.sleep(.25)
        uia.tecla_a(_ventanas()[0], *VK_A, ctrl=True)
        time.sleep(.6 + min(vez, 2))
        if cuantas()[0] >= n:
            return True
    return False


def _azulejo(nombre: str):
    """El preajuste `nombre` en el panel, por su rótulo (sin mayúsculas ni tildes que valgan)."""
    from rawflow import luminar_win as lw
    r = uia.de_ventana(_ventanas()[0])
    suyo, van = None, 0                                        # (1-ene-2027) cada rótulo es del azulejo que lo lleva: mirando «los cuatro siguientes» se pulsaba el de antes
    for c in r.todos() if r is not None else ():
        if c.ident.endswith("_tmplt"):
            suyo, van = c, 0
        elif suyo is not None and (van := van + 1) < 4 and c.tipo == "texto" and lw._is_item(c.nombre, nombre):
            return suyo
    return None


def _foto_quieta(s, mas: float = 6.0) -> float:
    """Hasta que la foto abierta se ve y deja de cambiar: antes de eso, el clic en el preajuste no hace nada (1-ene-2027, evento real: más de un clic y 23 s, en vez
    de 6). Solo mira la pantalla, sin tocar nada; y si no se aclara, como mucho `mas` s: luego se comprueba igual. Devuelve los segundos esperados."""
    from rawflow import winscreen as ws
    t0 = time.monotonic()
    try:
        x, y, w, h = ws.windows_rect(_ventanas()[0])
        zona = (int(x + w * .06), int(y + h * .12), int(w * .68), int(h * .7))          # la foto, sin el panel de la derecha ni la tira de abajo
        while (van := time.monotonic() - t0) < mas and not s.should_stop():
            ws.wait_stable(zona, min_s=.5, max_s=max(.5, mas - van), settle=.6, should_stop=s.should_stop)
            if len(set(memoryview(ws.capture(zona)[4])[::997])) > 12:                 # un fondo liso, sin foto todavía, también está quieto
                break
            time.sleep(.3)
    except Exception:  # noqa: BLE001  (sin poder mirar, el clic de siempre)
        pass
    return time.monotonic() - t0


@_seguro
def preajuste(s, nombre: str) -> bool:
    """La foto elegida, abierta, y el preajuste puesto. El clic en él es el único de verdad de todo el paso (y se espera a una pausa de la persona).
    (1-ene-2027) Con la foto aún cargando, ese clic no hace nada: se espera a que se vea entera, se mira si quedó puesto y, si no, otro. Cuatro clics sueltos son
    menos que hacerlo todo con ratón."""
    def para():
        if s.should_stop():
            from rawflow.imagen_win import UIError
            raise UIError("Cancelado.")
    t0 = time.time()
    for vez in range(4):
        para()
        if not menu("main_menu_view_item", "main_menu_view_presets_item"):
            return False
        t = None
        for _ in range(3):
            t = uia.espera(lambda: _azulejo(nombre) or uia.con_id(EXE, "my_presets_btn"), 10.0, .3)
            if t is None or t.ident != "my_presets_btn":
                break
            t.pulsa()
            t = uia.espera(lambda: _azulejo(nombre), 5.0, .3)
            if t is not None:
                break
        if t is None:
            continue
        _foto_quieta(s)
        t = _azulejo(nombre) or t                              # (mientras tanto el panel se pudo mover)
        x, y, w, h = t.rect
        if w < 20 or h < 10:
            return False
        s.click(x + w * .55, y + h / 2)
        for _ in range(5):                                     # aplicado de verdad: entonces sus ajustes se pueden copiar
            time.sleep(1.0)
            para()
            if _vivo_en_ajustes(COPIAR):
                s.log(f"Luminar: «{nombre}» puesto en {time.time() - t0:.0f} s, con {vez + 1} clic{'s' * bool(vez)}.")
                return True
    return False


@_seguro
def copia_y_pega(n: int) -> bool:
    """Los ajustes de la foto abierta, a todas."""
    for _ in range(3):
        if not menu(*AJUSTES, COPIAR):
            return False
        if _vivo_en_ajustes(PEGAR):                            # (si se perdió la orden de copiar, no hay nada que pegar)
            break
    return elige_todas(n) and pega()


@_seguro
def pega() -> bool:
    return menu(*AJUSTES, PEGAR)


def _selector() -> bool:
    """¿Está ya el selector de carpeta al que exportar?"""
    from rawflow import winscreen as ws
    return bool(ws.file_dialogs(EXE, ("carpeta", "folder", "examinar", "abrir")))


@_seguro
def exporta(s, n: int) -> bool:
    """Exportar → JPEG al 100 %, con las `n` elegidas: queda abierto el selector de carpeta. (Tras pegar a cientos, el menú sale gris un rato.)"""
    t0 = time.time()
    if cuantas()[0] < n and not elige_todas(n):
        return False
    while time.time() - t0 < max(25, n * .15):
        if s.should_stop():
            from rawflow.imagen_win import UIError
            raise UIError("Cancelado.")
        if _selector():
            return True
        c = _abre_el_de_exportar() and uia.espera(lambda: (q := uia.con_id(EXE, JPEG_100)) is not None and q.vivo and q, 6.0, .3)
        if c and _cabecera() >= n and c.pulsa() and uia.espera(_selector, 12.0, .2):      # (1-ene-2027) pedido y sin selector: la orden se perdió, otra vez
            return True
        if _selector():
            return True
        _cierra_menus()
        time.sleep(1.0)
    return False
