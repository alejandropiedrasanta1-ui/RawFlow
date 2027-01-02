"""Manejar otro programa por su accesibilidad (UI Automation de Windows, la de los lectores de pantalla): pulsar, desplegar, elegir y escribir en un
control por su NOMBRE. Sin mover el ratón, sin teclado y sin que su ventana esté delante.

(26-dic-2026, el usuario: «ya no quiero que use mi mouse y teclado, porque me afecta en el monitor derecho lo que estoy haciendo») Solo ctypes: sin
instalar nada. Cada hilo que la usa abre su COM. Nada de aquí lanza errores de COM hacia fuera: lo que no se puede leer sale vacío o None.
"""
from __future__ import annotations

import ctypes
import sys
import threading
import time
from collections.abc import Callable, Iterator
from ctypes import wintypes

OK = sys.platform == "win32"
_T = threading.local()
INVOCAR, VALOR, DESPLEGAR, ELEGIR, MARCAR, DESPLAZAR, CLASICO = 10000, 10002, 10005, 10010, 10015, 10017, 10018
TIPOS = {50000: "boton", 50002: "casilla", 50003: "lista", 50004: "texto-editable", 50005: "enlace", 50006: "imagen", 50007: "elemento", 50008: "lista-de", 50009: "menu", 50010: "barra-menu",
         50011: "opcion", 50012: "progreso", 50013: "redondo", 50018: "pestanas", 50019: "pestana", 50020: "texto", 50021: "barra", 50023: "arbol", 50024: "rama", 50025: "propio", 50026: "grupo",
         50030: "documento", 50031: "boton-partido", 50032: "ventana", 50033: "panel"}


class _GUID(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]

    def __init__(self, s: str):
        import uuid
        super().__init__()
        ctypes.memmove(ctypes.byref(self), uuid.UUID(s).bytes_le, 16)


def _llama(p, i: int, *args, tipos=()) -> int:
    """El método `i` de la interfaz COM `p`. → HRESULT (negativo: falló)."""
    v = ctypes.cast(p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0][i]
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *tipos)(v)(p, *args)


class _Com:
    """Un puntero COM que se suelta solo."""
    __slots__ = ("p",)

    def __init__(self, p):
        self.p = p

    def __bool__(self) -> bool:
        return bool(self.p)

    def __del__(self):
        p, self.p = self.p, None
        if p:
            try:
                _llama(p, 2)
            except Exception:  # noqa: BLE001
                pass

    def da(self, i: int, *args, tipos=()):
        """Un método que devuelve otra interfaz por su último parámetro. → _Com o None."""
        out = ctypes.c_void_p()
        if _llama(self.p, i, *args, ctypes.byref(out), tipos=(*tipos, ctypes.POINTER(ctypes.c_void_p))) < 0 or not out.value:
            return None
        return _Com(out.value)


def _raiz():
    """IUIAutomation de este hilo."""
    a = getattr(_T, "a", None)
    if a is None:
        ole = ctypes.WinDLL("ole32")
        ole.CoInitializeEx(None, 0)
        out = ctypes.c_void_p()
        ole.CoCreateInstance.argtypes = [ctypes.POINTER(_GUID), ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
        r = ole.CoCreateInstance(ctypes.byref(_GUID("ff48dba4-60ef-4201-aa87-54103eef594e")), None, 1, ctypes.byref(_GUID("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee")), ctypes.byref(out))
        if r < 0 or not out.value:
            raise OSError(f"UI Automation no está ({r & 0xffffffff:#x})")
        a = _T.a = _Com(out.value)
        _T.todo = a.da(21)
    return a


class Control:
    """Un control de otro programa."""

    def __init__(self, c: _Com):
        self._c = c

    def _bstr(self, i: int) -> str:
        b = ctypes.c_void_p()
        if _llama(self._c.p, i, ctypes.byref(b), tipos=(ctypes.POINTER(ctypes.c_void_p),)) < 0 or not b.value:
            return ""
        s = ctypes.wstring_at(b.value)
        o = ctypes.WinDLL("oleaut32")
        o.SysFreeString.argtypes = [ctypes.c_void_p]
        o.SysFreeString(b)
        return s

    def _int(self, i: int) -> int:
        v = ctypes.c_int()
        return v.value if _llama(self._c.p, i, ctypes.byref(v), tipos=(ctypes.POINTER(ctypes.c_int),)) >= 0 else 0

    nombre = property(lambda s: s._bstr(23))
    ident = property(lambda s: s._bstr(29))
    clase = property(lambda s: s._bstr(30))
    ayuda = property(lambda s: s._bstr(31))
    tipo = property(lambda s: TIPOS.get(s._int(21), str(s._int(21))))
    vivo = property(lambda s: bool(s._int(28)))
    escondido = property(lambda s: bool(s._int(38)))

    @property
    def rect(self) -> tuple[int, int, int, int]:
        """(x, y, ancho, alto) en la pantalla."""
        r = wintypes.RECT()
        if _llama(self._c.p, 43, ctypes.byref(r), tipos=(ctypes.POINTER(wintypes.RECT),)) < 0:
            return 0, 0, 0, 0
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def _hijos(self, alcance: int) -> list[Control]:
        _raiz()
        ls = self._c.da(6, alcance, _T.todo.p, tipos=(ctypes.c_int, ctypes.c_void_p))
        if not ls:
            return []
        n = ctypes.c_int()
        _llama(ls.p, 3, ctypes.byref(n), tipos=(ctypes.POINTER(ctypes.c_int),))
        return [Control(e) for i in range(n.value) if (e := ls.da(4, i, tipos=(ctypes.c_int,)))]

    def hijos(self) -> list[Control]:
        return self._hijos(2)

    def todos(self) -> list[Control]:
        """Él y todo lo que lleva dentro."""
        return self._hijos(7)

    def _patron(self, n: int):
        return self._c.da(16, n, tipos=(ctypes.c_int,))

    def puede(self) -> list[str]:
        return [t for n, t in ((INVOCAR, "pulsar"), (DESPLEGAR, "desplegar"), (ELEGIR, "elegir"), (MARCAR, "marcar"), (VALOR, "escribir")) if self._patron(n)]

    # ---- lo que se le puede hacer (True: Windows dice que lo hizo)
    def _hace(self, patron: int, metodo: int, *args, tipos=()) -> bool:
        p = self._patron(patron)
        return bool(p) and _llama(p.p, metodo, *args, tipos=tipos) >= 0

    def pulsa(self) -> bool:
        """Como un clic: pulsar, marcar, elegir o su acción de siempre, lo que tenga."""
        return self._hace(INVOCAR, 3) or self._hace(MARCAR, 3) or self._hace(ELEGIR, 3) or self._hace(CLASICO, 4)

    def enfoca(self) -> bool:
        """El teclado DE ESE PROGRAMA, a este control (la persona sigue con el suyo en su ventana)."""
        return _llama(self._c.p, 3) >= 0

    def despliega(self) -> bool:
        return self._hace(DESPLEGAR, 3)

    def elige(self, tambien: bool = False) -> bool:
        return self._hace(ELEGIR, 4 if tambien else 3)

    def escribe(self, texto: str) -> bool:
        o = ctypes.WinDLL("oleaut32")
        o.SysAllocString.restype, o.SysAllocString.argtypes = ctypes.c_void_p, [ctypes.c_wchar_p]
        o.SysFreeString.argtypes = [ctypes.c_void_p]
        b = o.SysAllocString(texto)
        try:
            return self._hace(VALOR, 3, b, tipos=(ctypes.c_void_p,))
        finally:
            o.SysFreeString(b)

    @property
    def marcado(self) -> bool | None:
        """Un interruptor: ¿puesto? (None: no es de los que se marcan)"""
        p = self._patron(MARCAR)
        if not p:
            return None
        v = ctypes.c_int()
        return v.value == 1 if _llama(p.p, 4, ctypes.byref(v), tipos=(ctypes.POINTER(ctypes.c_int),)) >= 0 else None

    def marca(self, si: bool = True) -> bool:
        """Lo deja puesto o quitado (sin tocarlo si ya está)."""
        return self.marcado is si or self._hace(MARCAR, 3)

    def valor(self) -> str:
        p = self._patron(VALOR)
        return Control(p)._bstr(4) if p else ""

    def __repr__(self) -> str:
        return f"<{self.tipo} «{self.nombre[:60]}» {self.ident} {self.clase} {self.rect}>"


def de_ventana(hwnd) -> Control | None:
    if not OK:
        return None
    try:
        e = _raiz().da(6, wintypes.HWND(int(hwnd)), tipos=(wintypes.HWND,))
        return Control(e) if e else None
    except OSError:
        return None


def ventanas_de(exe: str) -> list[int]:
    """Las ventanas a la vista de `exe`, también las que no tienen título (sus menús), de delante atrás."""
    if not OK:
        return []
    from rawflow import winscreen as ws
    out: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cada(h, _l):
        if ws.user32.IsWindowVisible(wintypes.HWND(h)) and ws._exe_of_hwnd(h)[1] == exe.lower():
            r = ws.windows_rect(h)
            if r and r[2] > 40 and r[3] > 40 and not _de_windows(h):
                out.append(int(h))
        return True
    ws.user32.EnumWindows(cada, 0)
    return out


def _de_windows(h) -> bool:
    """(1-ene-2027) «UAC input indicator»: dos ventanitas que Windows 11 pone dentro de cada programa. Parecían menús abiertos de Luminar, y cada vez se iban 4 s en
    querer cerrarlas."""
    from rawflow import winscreen as ws
    b = ctypes.create_unicode_buffer(64)
    ws.user32.GetClassNameW(wintypes.HWND(h), b, 64)
    return b.value.lower().startswith("uac")


def con_id(exe: str, ident: str) -> Control | None:
    """El control de `exe` con ese AutomationId, en cualquiera de sus ventanas."""
    for h in ventanas_de(exe):
        r = de_ventana(h)
        for c in r.todos() if r is not None else ():
            if c.ident == ident:
                return c
    return None


def _sirve(c: Control) -> bool:
    return c.tipo not in ("documento", "panel", "ventana") and (c.tipo == "texto-editable" or any(c._patron(p) for p in (INVOCAR, MARCAR, ELEGIR)))


def _justo_ahi(exe: str, x: float, y: float) -> Control | None:
    """Lo que Windows ve en ese punto, si es de `exe` y se puede pulsar (la pantalla de RawFlow deja pasar; otra ventana encima, no: None)."""
    from rawflow import winscreen as ws
    try:
        e = _raiz().da(7, wintypes.POINT(int(x), int(y)), tipos=(wintypes.POINT,))
        c = Control(e) if e else None
        if c is None:
            return None
        pids = {ws._exe_of_hwnd(h)[0] for h in ventanas_de(exe)}
        return c if c._int(20) in pids and _sirve(c) else None
    except Exception:  # noqa: BLE001
        return None


PEGADO = 14        # px: lo que puede faltar para llegar a un rótulo (el botón dibujado es más ancho que él, y su sitio a veces se calcula)


def en_punto(exe: str, x: float, y: float) -> Control | None:
    """Lo más pequeño que se puede pulsar (o donde se puede escribir) de `exe` en ese punto de la pantalla, aunque otra ventana lo tape. (31-dic-2026)
    Si justo ahí no hay nada, lo que tenga nombre y esté pegado: «Proyectos» de Imagen se pulsa por su sitio, y por 2 px se acababa usando el ratón."""
    c = _justo_ahi(exe, x, y)                      # (Windows lo dice en unas milésimas; recorrer una ventana de Imagen, 2 s)
    if c is not None:
        return c
    for h in ventanas_de(exe):
        r = de_ventana(h)
        if r is None:
            continue
        ls, junto = [], []
        for i, c in enumerate(r.todos()):
            a, b, w, t = c.rect
            if w <= 0 or t <= 0:
                continue
            lejos = max(a - x, x - (a + w - 1), b - y, y - (b + t - 1), 0)
            if lejos == 0 and not c.escondido:
                ls.append((w * t, -i, c))
            elif 0 < lejos <= PEGADO and t < 60:
                junto.append((lejos, i, c))
        for _area, _i, c in sorted(ls, key=lambda q: q[:2]):
            if _sirve(c):
                return c
        for _lejos, _i, c in sorted(junto, key=lambda q: q[:2]):
            if _sirve(c) and c.nombre.strip() and not c.escondido:
                return c
        if ls:
            return None                            # (la ventana de delante en ese punto manda: no se mira detrás)
    return None


def busca(raiz: Control | None, cual: Callable[[Control], bool], n: int = 1) -> list[Control]:
    out: list[Control] = []
    for c in raiz.todos() if raiz is not None else ():
        if cual(c):
            out.append(c)
            if len(out) >= n:
                break
    return out


def espera(que: Callable[[], object], s: float = 10.0, cada: float = .1):
    """Lo primero que `que` devuelva que no sea vacío, o None a los `s` segundos."""
    fin = time.monotonic() + s
    while True:
        r = que()
        if r or time.monotonic() >= fin:
            return r or None
        time.sleep(cada)


def tecla_a(hwnd: int, vk: int, fisica: int, ctrl: bool = False) -> bool:
    """Una tecla (o Ctrl y ella) SOLO para esa ventana, esté donde esté: la persona sigue escribiendo en la suya. (31-dic-2026) Ctrl se le pone un
    instante al teclado que ve ese programa: con el mensaje de Ctrl suelto, no se entera."""
    if not OK:
        return False
    u, k = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    u.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, wintypes.UINT, wintypes.UINT, ctypes.c_void_p]
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
    h = wintypes.HWND(int(hwnd))

    def manda() -> bool:
        # (1-ene-2027, evento real y 20 pruebas con Luminar) Entre enfocarlo y la tecla, RawFlow le devuelve el primer plano a la persona; Luminar cree entonces que no tiene
        # el teclado y la tecla se pierde. Este aviso (WM_SETFOCUS), pegado a ella, le dice que sí: no trae nada al frente ni le quita el teclado a nadie
        u.SendMessageTimeoutW(h, 0x0007, 0, 0, 2, 2000, None)
        baja = u.SendMessageTimeoutW(h, 0x0100, vk, 1 | fisica << 16, 2, 2000, None)
        sube = u.SendMessageTimeoutW(h, 0x0101, vk, 1 | fisica << 16 | 0xC0000000, 2, 2000, None)
        return bool(baja and sube)
    if not ctrl:
        return manda()
    u.IsGUIThread(True)                                        # (para unirse a otro, este hilo tiene que tener su cola)
    yo, suyo = k.GetCurrentThreadId(), u.GetWindowThreadProcessId(h, None)
    if not suyo or yo != suyo and not u.AttachThreadInput(yo, suyo, True):
        return False
    try:
        e = (ctypes.c_ubyte * 256)()
        u.GetKeyboardState(e)
        antes = bytes(e)
        e[0x11] = e[0xA2] = 0x80
        u.SetKeyboardState(e)
        try:
            ok = manda()
            time.sleep(.08)
        finally:
            u.SetKeyboardState((ctypes.c_ubyte * 256)(*antes))
        return ok
    finally:
        if yo != suyo:
            u.AttachThreadInput(yo, suyo, False)


def arbol(raiz: Control | None, hondo: int = 6, _n: int = 0) -> Iterator[str]:
    """Para mirar qué hay: una línea por control."""
    if raiz is None or _n > hondo:
        return
    yield "  " * _n + f"{raiz!r} {'+'.join(raiz.puede())}"
    for h in raiz.hijos():
        yield from arbol(h, hondo, _n + 1)
