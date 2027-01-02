"""Cuentas guardadas de los programas (correo y contraseña) para que RawFlow inicie sesión por ti.

(21-dic-2026, el usuario: «cuando se instale el programa, que salga un pop-up: coloque su correo y su contraseña, y con
esos datos inicias sesión para que arranque el programa… o que ya tengas mi sesión guardada… todo corre de manera
local, nunca va a salir a la nube»)

Dónde se guardan: en «cuentas.dat», en la carpeta de datos de RawFlow, cifrado entero con tu usuario de Windows (DPAPI, lo
mismo que usa la bóveda de Windows y que ya protegía la clave de Imagen): copiado a otro equipo, o leído por otro usuario, no
se puede abrir. (24-dic-2026, el usuario: «sin excepción que no salga nada de esa carpeta») Hasta la 5.44 iban en la bóveda
(Administrador de credenciales, «RawFlow/<programa>»): traer() las pasa y las quita de allí. Nunca van al registro ni a los
informes, nunca salen del equipo. Solo las lee RawFlow, en el momento de escribirlas en la pantalla de inicio de sesión del
programa. En las pruebas se guardan en memoria.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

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


# ------------------------------------------------------------------ el archivo cifrado de la carpeta de RawFlow
def _archivo() -> Path | None:
    """cuentas.dat, o None si esta RawFlow aún es de las de antes (la bóveda de Windows) o es la del Mac (allí no se guardan cuentas)."""
    from rawflow import carpeta
    return carpeta.datos() / "cuentas.dat" if carpeta.WIN and carpeta.nueva() else None


def _todas(f: Path) -> dict[str, list[str]]:
    from rawflow.pasos.imagen import _dpapi
    if not f.exists():
        return {}
    d = json.loads(_dpapi(f.read_bytes(), False).decode("utf-8"))
    return {str(k): [str(v[0]), str(v[1])] for k, v in d.items()}


def _escribe(f: Path, d: dict[str, list[str]]) -> None:
    from rawflow.pasos.imagen import _dpapi
    if not d:
        f.unlink(missing_ok=True)
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_bytes(_dpapi(json.dumps(d, ensure_ascii=False).encode("utf-8"), True))
    os.replace(tmp, f)


def _cambia(f: Path, key: str, cuenta: list[str] | None) -> bool:
    """Pone o quita una cuenta del archivo. Uno que no se puede descifrar (de otro equipo) se aparta: no se pisa."""
    try:
        try:
            d = _todas(f)
        except (OSError, ValueError, KeyError, IndexError):
            os.replace(f, f.with_suffix(".ilegible"))
            d = {}
        habia = d.pop(key, None) is not None
        if cuenta:
            d[key] = cuenta
        _escribe(f, d)
        return bool(cuenta) or habia
    except Exception as e:  # noqa: BLE001
        _fail("guardar" if cuenta else "borrar", e)
        return False


def donde() -> str:
    """Dónde queda guardada, para decirlo en la ventana."""
    return "la bóveda de Windows" if _archivo() is None else "la carpeta de RawFlow"


def traer() -> None:
    """Las cuentas que una RawFlow de antes dejó en la bóveda de Windows, al archivo; de allí se quitan cuando ya se leen aquí."""
    f = _archivo()
    if f is None or _testing():
        return
    for key in NAMES:
        got = _read_vault(key, True)
        if not got or not got[0] or not got[1]:
            continue
        if key not in _todas(f):
            _cambia(f, key, list(got))
        if key in _todas(f):
            _delete_vault(key)


def save(key: str, email: str, password: str) -> bool:
    """Guarda (o cambia) la cuenta de ese programa. Nunca lanza: False si no se pudo."""
    email, password = (email or "").strip(), password or ""
    if not email or not password:
        return False
    if _testing():
        _FAKE[key] = (email, password)
        return True
    f = _archivo()
    if f is not None:
        return _cambia(f, key, [email, password])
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
    """(correo, contraseña o "") guardados, o None. (21-dic-2026) Nunca lanza: una cuenta dañada es como no tenerla (antes
    rompía la pestaña Programas y el paso de Imagen)."""
    if _testing():
        got = _FAKE.get(key)
        return (got[0], got[1] if with_password else "") if got else None
    f = _archivo()
    if f is None:
        return _read_vault(key, with_password)
    try:
        got = _todas(f).get(key)
        return (got[0], got[1] if with_password else "") if got else None
    except Exception as e:  # noqa: BLE001
        _fail("leer", e)
        return None


def _read_vault(key: str, with_password: bool) -> tuple[str, str] | None:
    """Lo mismo, de la bóveda de Windows (hasta la 5.44)."""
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
    f = _archivo()
    return _delete_vault(key) if f is None else _cambia(f, key, None)


def _delete_vault(key: str) -> bool:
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
