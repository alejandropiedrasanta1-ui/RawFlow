"""Entrar con la cuenta guardada cuando un programa pide iniciar sesión.

(21-dic-2026, el usuario, con «Cuenta para iniciar sesión…» del clic derecho en ⚙ › Programas: «PARA TODOS LOS
PROGRAMAS».) Lo de Imagen (imagen_win._login) para los demás que RawFlow maneja leyendo su pantalla: Luminar, DxO
PureRAW y JPEGmini. Bridge (Adobe pide la cuenta en el navegador, con código), Retouch4me (su motor trabaja sin
ventana) y CineSlide (RawFlow le habla por dentro) guardan la cuenta pero no se puede escribir por ti: ver
cuentas.AUTO / cuentas.NOTA.

Cuidado con la contraseña, en este orden:
  1. Solo se actúa si se ven palabras de iniciar sesión Y el campo del correo (no un enlace ni un botón que lo nombre).
  2. Se escribe el correo y se MIRA que quedó en su campo; si no se ve, se borra y no se sigue.
  3. La contraseña va al campo de la contraseña (en la misma pantalla con Tab, o en la siguiente tras «Continuar»).
  4. ANTES de pulsar Enter se mira que la contraseña NO se lea en claro: si se lee, fue a parar a un campo normal; se
     borra y no se sigue.
  5. Nunca se escribe en el registro ni sale en una captura (diag no guarda video tras escribirla: _LOGIN_AT).
  6. Si el programa pide un código (por correo o SMS), se para: eso solo lo puede hacer la persona.
"""
from __future__ import annotations

import time

LOGIN_WORDS = ("iniciar sesion", "inicia sesion", "log in", "sign in", "introduce el correo", "continuar con email",
               "activa tu", "activate", "activar")
MAIL_LABELS = ("correo electronico", "direccion de correo", "correo", "email", "e-mail")
PASS_LABELS = ("contrasena", "password", "clave de licencia", "license key", "numero de serie", "serial number")
CODE_WORDS = ("codigo de verificacion", "verification code", "te enviamos un codigo", "introduce el codigo",
              "enter the code", "hemos enviado un codigo", "revisa tu correo", "check your email")

PASS_WAIT = 12        # s como mucho hasta que sale la pantalla de la contraseña (tras «Continuar» con el correo)

# resultados de entrar()
HECHO, SIN_CUENTA, SIN_CAMPO, NO_SE_VE, CODIGO, EN_CLARO = ("hecho", "sin_cuenta", "sin_campo", "no_se_ve_correo",
                                                            "pide_codigo", "en_claro")


def _norm(t: str) -> str:
    from rawflow.imagen_win import norm
    return norm(t)


def _not_field() -> tuple:
    from rawflow.imagen_win import _NOT_FIELD
    return _NOT_FIELD


def _text(boxes) -> str:
    return _norm(" ".join(b.get("t", "") for b in boxes or []))


def field(boxes, labels) -> dict | None:
    """El campo con ese rótulo (el de más arriba): no un enlace ni un botón que lo nombre («¿Olvidaste…?», «con
    Google»), ni una frase larga."""
    nf = _not_field()
    for name in labels:
        hits = [b for b in boxes or [] if name in _norm(b.get("t", "")) and len(b.get("t", "").strip()) <= 40
                and not any(k in _norm(b.get("t", "")) for k in nf)]
        if hits:
            return min(hits, key=lambda b: b.get("y", 0))
    return None


def asks(boxes) -> bool:
    """¿Esta pantalla pide iniciar sesión? (palabras de entrar Y el campo del correo a la vista)"""
    t = _text(boxes)
    return any(w in t for w in LOGIN_WORDS) and field(boxes, MAIL_LABELS) is not None


def _mark() -> None:
    try:
        from rawflow import imagen_win
        imagen_win._LOGIN_AT[0] = time.time()       # diag no guarda video ni sin tapar el correo estos minutos
    except Exception:  # noqa: BLE001
        pass


def _undo(s) -> None:
    try:
        s.keys("ctrl+a")
        s.keys("backspace")
    except Exception:  # noqa: BLE001
        pass


def entrar(s, key: str, nombre: str, boxes: list[dict] | None = None) -> str:
    """Escribe la cuenta guardada de `key` en la pantalla de iniciar sesión de `s` (imagen_win.Screen o lo mismo).
    Devuelve HECHO, SIN_CUENTA, SIN_CAMPO, NO_SE_VE, CODIGO o EN_CLARO (ver aviso())."""
    from rawflow import cuentas
    got = cuentas.load(key)
    if not got:
        return SIN_CUENTA
    mail, pw = got
    boxes = s.ocr() if boxes is None else boxes
    mf = field(boxes, MAIL_LABELS)
    if mf is None:
        return SIN_CAMPO
    s.log(f"{nombre}: pide iniciar sesión; entro con la cuenta guardada en RawFlow ({cuentas.masked(mail)}).")
    _mark()
    s.click_box(mf, after=0.4)
    s.keys("ctrl+a")
    s.type(mail)
    time.sleep(0.6)
    seen = _text(s.ocr())
    if _norm(mail) not in seen and _norm(mail) not in seen.replace(" ", ""):
        _undo(s)
        s.log(f"{nombre}: no veo el correo en su campo; no escribo la contraseña (entra a mano esta vez).")
        return NO_SE_VE
    now = s.ocr()
    if field(now, PASS_LABELS) is not None:            # correo y contraseña en la misma pantalla
        s.keys("tab")
    else:                                              # primero el correo («Continuar»), la contraseña en la siguiente
        s.keys("enter")
        pf = None
        for _ in range(PASS_WAIT):                     # (con internet lento la segunda pantalla tarda: hasta 12 s)
            time.sleep(1)
            now = s.ocr()
            if any(w in _text(now) for w in CODE_WORDS):
                s.log(f"{nombre}: pide un código que manda a tu correo o al móvil: eso lo tienes que escribir tú.")
                return CODIGO
            pf = field(now, PASS_LABELS)
            if pf is not None:
                break
        if pf is None:
            s.log(f"{nombre}: tras el correo no veo dónde va la contraseña; no la escribo (entra a mano esta vez).")
            return SIN_CAMPO
        s.click_box(pf, after=0.4)
    s.keys("ctrl+a")
    s.type(pw)
    time.sleep(0.5)
    txt = _text(s.ocr())
    if len(pw) >= 4 and (_norm(pw) in txt or _norm(pw).replace(" ", "") in txt.replace(" ", "")):
        _undo(s)                                       # se lee en claro: no era el campo de la contraseña
        s.log(f"{nombre}: la contraseña no fue a su campo (se leía); la borré y no sigo (entra a mano esta vez).")
        pw = ""
        return EN_CLARO
    s.keys("enter")
    pw = ""                                            # (no guardarla más de lo necesario)
    time.sleep(5)
    if any(w in _text(s.ocr()) for w in CODE_WORDS):
        s.log(f"{nombre}: pide un código que manda a tu correo o al móvil: eso lo tienes que escribir tú.")
        return CODIGO
    return HECHO


def aviso(r: str, nombre: str, programa: str, antes: str = "") -> str:
    """El texto para la persona cuando no se pudo entrar solo (o "" si entró)."""
    donde = f"⚙ Ajustes › Programas › {programa}"
    if r == HECHO:
        return ""
    if r == SIN_CUENTA:
        return (antes.rstrip(". ") + f". O guarda tu cuenta en {donde} y RawFlow entra solo.") if antes else \
            f"{nombre} pide iniciar sesión: entra con tu cuenta (o guárdala en {donde}) y pulsa «Reintentar»."
    if r == CODIGO:
        return (f"{nombre} pide un código de verificación (por correo o al móvil): escríbelo tú en {nombre} y pulsa "
                "«Reintentar».")
    return (f"{nombre} pide iniciar sesión y no pude entrar con la cuenta guardada (¿cambió la contraseña? cámbiala en "
            f"{donde}): entra a mano y pulsa «Reintentar».")
