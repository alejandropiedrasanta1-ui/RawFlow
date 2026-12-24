"""Cuentas guardadas de los programas (correo y contraseña) para que RawFlow inicie sesión por ti.

(21-dic-2026, el usuario: «cuando se instale el programa, que salga un pop-up: coloque su correo y su contraseña, y con
esos datos inicias sesión para que arranque el programa… o que ya tengas mi sesión guardada… todo corre de manera
local, nunca va a salir a la nube»)

Dónde se guardan: en el Administrador de credenciales de Windows (la bóveda de Windows), cifradas con tu usuario de
Windows (DPAPI) y con el nombre «RawFlow/<programa>». Nunca en un archivo de RawFlow, nunca en su registro ni en los
informes, nunca salen del equipo. Solo las lee RawFlow, en tu usuario, en el momento de escribirlas en la pantalla de
inicio de sesión del programa. En las pruebas se guardan en memoria (nunca en la bóveda de verdad).
"""
from __future__ import annotations

import os
import sys

PREFIX = "RawFlow/"
_FAKE: dict[str, tuple[str, str]] = {}           # pruebas
# (21-dic-2026, el usuario: «PARA TODOS LOS PROGRAMAS») la cuenta de los 7 se puede guardar
NAMES = {"dxo": "DxO PureRAW", "imagen": "Imagen AI", "bridge": "Adobe Bridge", "arams": "Retouch4me Arams",
         "luminar": "Luminar Neo", "cineslide": "CineSlide", "jpegmini": "JPEGmini Pro"}
# en los que RawFlow ve su pantalla de iniciar sesión y la escribe por ti (imagen_win._login y pasos/sesion.py)
AUTO = ("imagen", "luminar", "dxo", "jpegmini")
# y por qué no en los demás (se dice en la ficha y en la ventana de la cuenta)
NOTA = {"bridge": "Adobe pide la cuenta en tu navegador y suele mandar un código: eso no lo puede hacer RawFlow",
        "arams": "el motor de Retouch4me trabaja sin ventana: si su licencia pide entrar, hazlo en la app Retouch4me",
        "cineslide": "RawFlow le habla a CineSlide por dentro, sin pasar por su pantalla de entrada"}


def auto(key: str) -> bool:
    """¿RawFlow escribe esta cuenta por ti cuando el programa la pide?"""
    return key in AUTO


def _testing() -> bool:
    return os.environ.get("RAWFLOW_SIN_APPS") == "1" or sys.platform != "win32"


def _api():
    import ctypes
    from ctypes import wintypes

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
                    ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
                    ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    adv.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIAL), wintypes.DWORD]
    adv.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                              ctypes.POINTER(ctypes.POINTER(CREDENTIAL))]
    adv.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    adv.CredFree.argtypes = [ctypes.c_void_p]
    return ctypes, CREDENTIAL, adv


CRED_TYPE_GENERIC, CRED_PERSIST_LOCAL_MACHINE = 1, 2


LAST_ERROR = [""]       # (21-dic-2026) por qué falló la bóveda la última vez (nunca con datos de la cuenta)


def _fail(where: str, e) -> None:
    LAST_ERROR[0] = f"{where}: {type(e).__name__}" if not isinstance(e, str) else f"{where}: {e}"


def save(key: str, email: str, password: str) -> bool:
    """Guarda (o cambia) la cuenta de ese programa en la bóveda de Windows. Nunca lanza: False si no se pudo."""
    email, password = (email or "").strip(), password or ""
    if not email or not password:
        return False
    if _testing():
        _FAKE[key] = (email, password)
        return True
    try:
        ctypes, CREDENTIAL, adv = _api()
        blob = password.encode("utf-16-le")
        if len(blob) > 2560:                         # CRED_MAX_CREDENTIAL_BLOB_SIZE (5 × 512 bytes)
            _fail("guardar", "contraseña demasiado larga")
            return False
        buf = ctypes.create_string_buffer(blob, len(blob))
        try:
            c = CREDENTIAL()
            c.Type, c.Persist = CRED_TYPE_GENERIC, CRED_PERSIST_LOCAL_MACHINE
            c.TargetName = PREFIX + key
            c.Comment = f"RawFlow: cuenta de {NAMES.get(key, key)} (solo en este equipo)"
            c.UserName = email
            c.CredentialBlobSize = len(blob)
            c.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))
            ok = bool(adv.CredWriteW(ctypes.byref(c), 0))
            if not ok:
                _fail("guardar", f"error {ctypes.get_last_error()} de Windows")
            return ok
        finally:
            ctypes.memset(buf, 0, len(blob))         # (no dejar la contraseña en memoria más de lo necesario)
    except Exception as e:  # noqa: BLE001
        _fail("guardar", e)
        return False


def _read(key: str, with_password: bool) -> tuple[str, str] | None:
    """(correo, contraseña o "") de la bóveda, o None. (21-dic-2026) Nunca lanza: una credencial dañada o la bóveda
    sin responder es como no tener cuenta (antes rompía la pestaña Programas y el paso de Imagen)."""
    if _testing():
        got = _FAKE.get(key)
        return (got[0], got[1] if with_password else "") if got else None
    try:
        ctypes, CREDENTIAL, adv = _api()
        p = ctypes.POINTER(CREDENTIAL)()
        if not adv.CredReadW(PREFIX + key, CRED_TYPE_GENERIC, 0, ctypes.byref(p)):
            return None
        try:
            c = p.contents
            pw = ""
            if with_password:                        # (solo para escribirla en el programa, no para enseñar el correo)
                pw = ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize).decode("utf-16-le")
            return (c.UserName or ""), pw
        finally:
            adv.CredFree(p)
    except Exception as e:  # noqa: BLE001
        _fail("leer", e)
        return None


def load(key: str) -> tuple[str, str] | None:
    """(correo, contraseña) guardados, o None (también si la bóveda falla: ver LAST_ERROR)."""
    got = _read(key, True)
    return got if got and got[0] and got[1] else None


def email(key: str) -> str:
    """Solo el correo (para enseñarlo, sin descifrar la contraseña); "" si no hay cuenta guardada."""
    got = _read(key, False)
    return got[0] if got else ""


def delete(key: str) -> bool:
    if _testing():
        return _FAKE.pop(key, None) is not None
    try:
        ctypes, _, adv = _api()
        return bool(adv.CredDeleteW(PREFIX + key, CRED_TYPE_GENERIC, 0))
    except Exception as e:  # noqa: BLE001
        _fail("borrar", e)
        return False


def masked(mail: str) -> str:
    """«cinema…@gmail.com» → «ci•••••@gmail.com» (para la interfaz: nunca el correo entero a la vista)."""
    if "@" not in mail:
        return mail[:2] + "•••"
    user, dom = mail.split("@", 1)
    return (user[:2] + "•" * max(3, len(user) - 2)) + "@" + dom
