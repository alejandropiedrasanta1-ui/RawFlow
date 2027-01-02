"""Dónde están los programas que usa RawFlow, en Mac y en Windows.

En un Windows (o un Mac) con los programas ya instalados, RawFlow los encuentra solo: busca en las carpetas donde los
dejan sus instaladores (Archivos de programa, Archivos de programa (x86), AppData\\Local\\Programs y Aplicaciones).
"""
from __future__ import annotations

import glob
import os
from pathlib import Path

from rawflow import core

WIN = core.SYSTEM == "Windows"
MAC = core.SYSTEM == "Darwin"


def _program_dirs() -> list[str]:
    """Carpetas de programas de Windows (sin repetir): 64 bits, 32 bits y las de usuario."""
    out: list[str] = []
    for k in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
        v = os.environ.get(k, "")
        if v and v not in out:
            out.append(v)
    local = os.environ.get("LOCALAPPDATA", "")
    if local:
        out.append(os.path.join(local, "Programs"))
    return out


def _first(patterns: list[str]) -> Path | None:
    for pat in patterns:
        for p in sorted(glob.glob(pat), reverse=True):        # la versión más nueva primero
            low = os.path.basename(p).lower()
            if "unins" in low or "uninstall" in low or "helper" in low or "update" in low:
                continue
            if os.path.exists(p):
                return Path(p)
    return None


def dxo() -> str:
    apps = [a for a in core.find_dxo_apps() if core.is_pureraw(a)]
    return apps[0] if apps else ""


def imagen() -> Path | None:
    if MAC:
        p = Path("/Applications/ImagenAI.app")
        return p if p.exists() else None
    if WIN:
        pats = []
        for d in _program_dirs():
            pats += [os.path.join(d, "*magen*", "ImagenAI.exe"), os.path.join(d, "*magen*", "Imagen*.exe")]
        return _first(pats)
    return None


def bridge() -> Path | None:
    if MAC:
        hits = sorted(Path("/Applications").glob("Adobe Bridge*/Adobe Bridge*.app"), reverse=True)
        return hits[0] if hits else None
    if WIN:
        pats = []
        for d in _program_dirs():
            pats += [os.path.join(d, "Adobe", "Adobe Bridge*", "Adobe Bridge.exe"),
                     os.path.join(d, "Adobe", "Adobe Bridge*", "Bridge.exe")]
        return _first(pats)
    return None


def arams() -> Path | None:
    if MAC:
        p = Path("/Applications/Retouch4me Arams.app")
        return p if p.exists() else None
    if WIN:
        pats = []
        for d in _program_dirs():
            pats += [os.path.join(d, "Retouch4me Arams", "Retouch4me Arams.exe"),
                     os.path.join(d, "*arams*", "Retouch4me Arams.exe"),
                     os.path.join(d, "Retouch4me*", "*Arams*.exe")]
        return _first(pats)
    return None


def _donde_dice_windows(nombre: str) -> list[Path]:
    """Las carpetas donde Windows dice que está ese programa (su ficha en «Aplicaciones»): para los que dejan elegir dónde se instalan."""
    import winreg
    out: list[Path] = []
    for raiz in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for vista in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(raiz, r"Software\Microsoft\Windows\CurrentVersion\Uninstall" + "\\" + nombre, 0, winreg.KEY_READ | vista) as k:
                    p = Path(str(winreg.QueryValueEx(k, "InstallLocation")[0]).strip('" '))
            except OSError:
                continue
            if p.is_absolute() and p not in out:
                out.append(p)
    return out


def cineslide_dir() -> Path | None:
    """Carpeta del programa CineSlide (la que tiene su propio Python). (28-dic-2026) Desde la 11 se instala donde se elija (C:\\CineSlide): solo
    se miraba en Archivos de programa, y RawFlow decía «Falta: CineSlide» con él instalado."""
    if MAC:
        d = Path.home() / "Library/Application Support/CineSlide"
        return d if (d / "python/bin/python3").exists() else None
    if WIN:
        for d in _donde_dice_windows("CineSlide"):
            if (d / "python" / "python.exe").exists():
                return d
        for k in ("ProgramFiles(x86)", "ProgramFiles", "ProgramW6432"):
            v = os.environ.get(k, "")
            if v and (Path(v) / "CineSlide" / "python" / "python.exe").exists():
                return Path(v) / "CineSlide"
    return None


def cineslide_python() -> Path | None:
    d = cineslide_dir()
    if not d:
        return None
    p = d / ("python/bin/python3" if MAC else "python/python.exe")
    return p if p.exists() else None


def cineslide_data() -> Path | None:
    d = cineslide_dir()
    return (d / "datos") if d else None


def found() -> dict:
    """{nombre: ruta o ""} de todos los programas."""
    return {"DxO PureRAW": dxo(), "Imagen AI": str(imagen() or ""), "Adobe Bridge": str(bridge() or ""),
            "Retouch4me Arams": str(arams() or ""), "CineSlide": str(cineslide_dir() or "")}


def missing(api_key: bool = False) -> list[str]:
    """Programas que faltan (Imagen no hace falta con clave de API; Bridge solo hace falta si se usa la app de Imagen)."""
    f = found()
    out = [n for n in ("DxO PureRAW", "Retouch4me Arams", "CineSlide") if not f[n]]
    if not f["Imagen AI"] and not api_key:
        out.insert(1, "Imagen AI")
    if f["Imagen AI"] and not api_key and not f["Adobe Bridge"]:
        out.append("Adobe Bridge")
    return out
