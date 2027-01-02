"""Bridge exporta con UNA orden de su menú, sin abrir el diálogo «Exportar» (31-dic-2026; el usuario: «ya no quiero que use mi mouse y teclado»).

Lo último de Bridge que necesitaba el ratón era ese diálogo: carpeta, formato, calidad 12 y «Exportar», leídos en pantalla. Bridge guarda esos mismos
ajustes en «preajustes de exportación» (un XML cada uno, en %APPDATA%/Adobe/Bridge 20xx/ExportPreset) y los pone en su menú «Archivo › Exportar a»: RawFlow
deja el suyo, «RawFlow», y lo pide por el menú (ws.menu_command), que ya obedecía sin ratón.

Medido con el Bridge de verdad en un escritorio oculto (.claude/arnes/bridge/bridge_preajuste.py): 2 fotos en 5,6 s desde que se piden, sin diálogo.
Bridge solo lee los preajustes AL ABRIRSE: por eso el de RawFlow es fijo y no lleva la carpeta del evento. Guarda en una subcarpeta (SUB) al lado de cada DNG
y recoge() pasa cada JPEG acabado a la carpeta del evento (mismo disco: un cambio de nombre). Si Bridge ya estaba abierto y no lo tiene, el diálogo de siempre."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

NOMBRE = "RawFlow"
SUB = "RawFlow JPEG de Bridge"
QUIETO_S = 1.0            # un JPEG se mueve cuando lleva este rato sin cambiar…
SIN_DATOS_S = 6.0         # …o este, si no lleva metadatos: Bridge escribe primero la foto y se los pone un instante después

# Los ajustes del diálogo tal como los guarda Bridge: JPEG, calidad 12, tamaño entero, con todos sus metadatos y en una subcarpeta junto al original.
_DATOS = (("bridgeVersion", "%s"), ("name", NOMBRE), ("icon", "S_Preset_16_N"), ("isDefaultPreset", "0"), ("uri", ""), ("conversionQuality", "12"),
          ("destinationPath", ""), ("conflictSavingOptions", "0"), ("saveToSubfolder", "1"), ("subfolderName", SUB), ("exportToFolderOption", "0"),
          ("constrainToFitOption", "0"), ("resizeOption", "0"), ("resizeOptionType", "0"), ("resizeMetric", "0"), ("resolutionMetric", "0"), ("defaultImage", "0"),
          ("resizeWidth", "1920.00"), ("resizeHeight", "1080.00"), ("enlargeSelected", "1"), ("resolution", "300"), ("scalingOption", "1"),
          ("constraintToFitDimension", "1920.00"), ("scalingPercentage", "100"), ("scalingAlgorithm", "2"), ("includeOriginalMetadata", "1"),
          ("includeOriginalMetadataValue", "0"), ("noLocationInfo", "0"), ("metadataTemplateSelected", "0"), ("metadataTemplateName", ""),
          ("metadataTemplateOperation", "0"), ("additionalKeywordsEntered", ""), ("exportToFormatOption", "0"), ("jpegExtension", "0"), ("pngBitDepth", "1"),
          ("pngColorSpace", "0"), ("pngSaveTransparency", "1"), ("tiffCompression", "0"), ("tiffColorSpace", "0"), ("tiffBitDepth", "1"),
          ("tiffSaveTransparency", "0"), ("dngJpegPreview", "1"), ("dngEmbedOriginal", "0"), ("dngDeleteOriginal", "0"), ("credentialsEnabled", "0"),
          ("credentialsAccounts", "0"), ("credentialsProducer", "0"), ("credentialsEditsActivity", "0"), ("credentialsStorageMethod", "0"))


def xml(version: str = "17.0") -> bytes:
    lineas = "".join(f'\t<data key="{k}" value="{v % version if "%s" in v else v}"/>\r\n' for k, v in _DATOS)
    return f'<?xml version="1.0" encoding="utf-8"?>\r\n<preset>\r\n{lineas}</preset>\r\n'.encode()


def _anio(exe: Path) -> int | None:
    m = re.search(r"Bridge (20\d\d)", str(exe))
    return int(m.group(1)) if m else None


def carpeta(exe: Path) -> Path | None:
    """Donde guarda sus preajustes de exportación el Bridge de `exe`. None si aún no la ha hecho (la crea él la primera vez que se abre, con los suyos)."""
    anio, base = _anio(exe), os.environ.get("APPDATA")
    d = Path(base) / "Adobe" / f"Bridge {anio}" / "ExportPreset" if anio and base else None
    return d if d is not None and d.is_dir() else None


def prepara(exe: Path) -> bool:
    """Deja el preajuste «RawFlow» en su sitio. Se llama ANTES de abrir Bridge, que solo los lee al arrancar. True si está."""
    try:
        d = carpeta(exe)
        if d is None:
            return False
        quiero, p = xml(f"{(_anio(exe) or 2027) - 2010}.0"), d / f"{NOMBRE}.xml"
        if not p.is_file() or p.read_bytes() != quiero:
            t = p.with_suffix(".tmp")
            t.write_bytes(quiero)
            os.replace(t, p)
        return True
    except OSError:
        return False


def limpia(dng_dir: Path) -> None:
    """Fuera los restos de otra exportación: si queda un JPEG con ese nombre, Bridge le pone un número al nuevo; y la subcarpeta, a la vista, entraría en
    «Seleccionar todo»."""
    d = dng_dir / SUB
    if not d.is_dir():
        return
    for p in d.iterdir():
        try:
            if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".tmp"):
                p.unlink()
        except OSError:
            pass
    try:
        d.rmdir()                                         # (solo si quedó vacía)
    except OSError:
        pass


def con_datos(p: Path) -> bool:
    """¿Lleva ya el JPEG los metadatos de la foto (su bloque XMP, de lo primero del archivo)?"""
    with open(p, "rb") as f:
        return b"http://ns.adobe.com/xap/1.0/" in f.read(1 << 16)


def recoge(dng_dir: Path, out_dir: Path, acabado, ahora: float | None = None) -> list[str]:
    """Pasa a `out_dir` los JPEG que Bridge ya terminó en la subcarpeta (`acabado(p)`: ¿está entero?). Uno abierto o a medias se queda para la próxima vuelta.
    → los nombres movidos."""
    d, hechos = dng_dir / SUB, []
    if not d.is_dir():
        return hechos
    ahora = time.time() if ahora is None else ahora
    for p in sorted(d.glob("*.jpg")):
        try:
            quieto = ahora - p.stat().st_mtime
            if quieto < QUIETO_S or not acabado(p) or (quieto < SIN_DATOS_S and not con_datos(p)):
                continue
            os.replace(p, out_dir / p.name)
            hechos.append(p.name)
        except OSError:                                   # (Bridge lo tiene abierto todavía)
            continue
    return hechos
