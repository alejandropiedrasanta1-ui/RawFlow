"""Selección IA en Windows: lo mismo que «rfui cull» / «rfui caras» del Mac (ver tools/rfui.swift), pero con OpenCV.

En el Mac cada foto la mide la IA de Apple (Vision). En Windows no existe, así que este módulo saca las MISMAS medidas
con modelos pequeños que van dentro de RawFlow (rawflow/modelos, sin internet):
  · caras: YuNet (OpenCV Zoo, licencia MIT), sobre la vista previa de 1600 px;
  · ojos y giro de la cabeza: la malla facial de 478 puntos de MediaPipe (Google, Apache 2.0), sobre la cara recortada
    de la vista previa GRANDE del RAW; el ojo se mide igual que en el Mac (alto/ancho a lo largo del ojo);
  · parecido entre tomas: huella de MobileNetV3 (MediaPipe Image Embedder, Apache 2.0);
  · luz, negro, quemado y nitidez: las mismas cuentas que rfui (regionStats).
Lo que Vision da y aquí no hay (nota estética y etiquetas de escena) simplemente no se rellena: las reglas que lo usan
(toma «fallida») no se aplican en Windows; las repetidas, los ojos cerrados y las tomas negras o blancas, sí. La toma
«al piso / al monte» se mide aquí por la textura de toda la foto (ground_stats).
(3-dic-2026) Si en el equipo está el CLIP L/14 (desde el 11-dic-2026, solo el de la IA local de RawFlow; antes, el de
Tráiler automático / CineCaptions), además se le pregunta a cada foto si está borrosa o es una foto al suelo
(«clip_borrosa», «clip_suelo»: ver rawflow/clip_win.py), en la GPU y a la par.

Las medidas se devuelven EN LA ESCALA DE VISION (parecido, ojos), con las equivalencias medidas en eventos reales
(ver _to_vision y EYE_*): así rawflow/seleccion.py decide con las mismas reglas y los mismos umbrales en Mac y Windows.
Nada de aquí escribe en las fotos: solo las lee.
"""
from __future__ import annotations

import math
import mmap
import os
import struct
import threading
import time
import zipfile
from pathlib import Path
from collections.abc import Callable

MODELS = Path(__file__).resolve().parent / "modelos"
YUNET = "face_detection_yunet_2023mar.onnx"
TASK = "face_landmarker.task"                  # zip de Google: dentro va face_landmarks_detector.tflite
MESH = "face_landmarks_detector.tflite"
EMBED = "mobilenet_v3_large.tflite"
BLEND = "face_blendshapes.tflite"              # (va dentro del mismo .task) expresión: sonrisa, boca abierta…
# 146 puntos de la malla que espera el modelo de expresiones (MediaPipe, kLandmarksSubsetIdxs)
BLEND_IDX = (0, 1, 4, 5, 6, 7, 8, 10, 13, 14, 17, 21, 33, 37, 39, 40, 46, 52, 53, 54, 55, 58, 61, 63, 65, 66, 67, 70, 78,
             80, 81, 82, 84, 87, 88, 91, 93, 95, 103, 105, 107, 109, 127, 132, 133, 136, 144, 145, 146, 148, 149, 150,
             152, 153, 154, 155, 157, 158, 159, 160, 161, 162, 163, 168, 172, 173, 176, 178, 181, 185, 191, 195, 197,
             234, 246, 249, 251, 263, 267, 269, 270, 276, 282, 283, 284, 285, 288, 291, 293, 295, 296, 297, 300, 308,
             310, 311, 312, 314, 317, 318, 321, 323, 324, 332, 334, 336, 338, 356, 361, 362, 365, 373, 374, 375, 377,
             378, 379, 380, 381, 382, 384, 385, 386, 387, 388, 389, 390, 397, 398, 400, 402, 405, 409, 415, 454, 466,
             468, 469, 470, 471, 472, 473, 474, 475, 476, 477)
ID_MIN_PX = 80           # cara de al menos 80 px en la vista de 1600 para sacar su huella (quién es)
ID_SMALL_PX = 36         # (23-dic-2026) …y las de grupo (36-80 px, de frente y seguras), aparte («idc»): solo para no dar por
#                          repetidas dos fotos con OTRA gente (seleccion._otra_gente). La misma persona da 0,91 de coseno (de
#                          45 a 80 px) y otra distinta 0,19 (p99 0,47): medido con 4.596 caras de la boda del 12-dic
XCAM_WIN = 3.0           # s: dos cámaras, tomas del mismo instante (tras corregir la diferencia de reloj)
XCAM_SEARCH = 300.0      # s: para medir la diferencia de reloj entre cámaras

PREVIEW = 1600           # lado mayor de la imagen donde se buscan las caras (como la vista previa de rfui)
BACK = 4                 # parecido con las 4 tomas anteriores (como CULL_BACK en rfui)
DET_SCORE = 0.6          # confianza mínima de una cara
RESCUE_SCORE = 0.35     # …al volver a buscarla en su sitio (zona pequeña, ampliada)

# ojo: índices del contorno de los párpados en la malla (ojo derecho e izquierdo de la persona)
EYE_R = (33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246)
EYE_L = (263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466)


def _models_dir() -> Path:
    import sys
    base = getattr(sys, "_MEIPASS", None)
    if base and (Path(base) / "rawflow" / "modelos").is_dir():
        return Path(base) / "rawflow" / "modelos"
    return MODELS


def available(quick: bool = False) -> tuple[bool, str]:
    """¿Se puede analizar en este equipo? (OpenCV instalado y los modelos en su sitio). «quick»: sin cargar OpenCV,
    solo si está (al abrir RawFlow: cargarlo en la ventana tardaba 0,15 s, más en frío; se carga de verdad aparte)."""
    try:
        if quick:
            from importlib.util import find_spec
            if find_spec("cv2") is None or find_spec("numpy") is None:
                raise ImportError("cv2")
        else:
            import cv2 as _c  # noqa: F401
            import numpy as _n  # noqa: F401
            del _c, _n
    except Exception as e:  # noqa: BLE001
        return False, f"falta OpenCV ({type(e).__name__})"
    d = _models_dir()
    miss = [n for n in (YUNET, TASK, EMBED) if not (d / n).is_file()]
    if miss:
        return False, "faltan los modelos: " + ", ".join(miss)
    return True, ""


# ------------------------------------------------------------------------------------------- vista previa del RAW
_TYPES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}


def _tiff(m, exif_root: bool = False) -> dict | None:
    """Lee la estructura TIFF de un RAW (NEF, ARW, CR2, DNG, PEF…): dónde están sus JPEG incrustados, cómo está girada
    la foto y los datos de la toma (hora con centésimas, apertura, velocidad, ISO). None si no es un TIFF.
    (15-dic-2026) Un CR3 de Canon no es un TIFF, pero lleva esos datos en TIFF dentro: ver _cr3. exif_root: el primer
    bloque YA es el del EXIF (el «CMT2» de un CR3)."""
    if len(m) < 16:
        return None
    bo = {b"II": "<", b"MM": ">"}.get(bytes(m[0:2]))
    if not bo:
        return _cr3(m)
    out = {"jpegs": [], "orient": 1, "exif": {}}
    seen = set()

    def val(typ, count, raw4, as_list=False):
        size = _TYPES.get(typ, 1) * count
        if size <= 4:
            data = raw4[:size]
        else:
            off = struct.unpack(bo + "I", raw4)[0]
            if off + size > len(m):
                return None
            data = bytes(m[off:off + size])
        if typ == 2:
            return data.split(b"\0")[0].decode("ascii", "replace")
        fmt = {1: "B", 3: "H", 4: "I", 9: "i", 13: "I"}.get(typ)
        if typ in (5, 10):
            v = struct.unpack(bo + ("II" if typ == 5 else "ii") * count, data)
            r = [v[i] / v[i + 1] if v[i + 1] else 0.0 for i in range(0, len(v), 2)]
        elif fmt:
            r = list(struct.unpack(bo + fmt * count, data))
        else:
            return None
        return r if as_list else (r[0] if r else None)

    def ifd(off, depth=0, exif=False):
        if not off or off in seen or off + 2 > len(m) or depth > 4 or len(seen) > 40:
            return
        seen.add(off)
        n = struct.unpack(bo + "H", m[off:off + 2])[0]
        if n > 512 or off + 2 + 12 * n + 4 > len(m):
            return
        tags = {}
        for i in range(n):
            e = bytes(m[off + 2 + 12 * i: off + 14 + 12 * i])
            tag, typ, count = struct.unpack(bo + "HHI", e[:8])
            tags[tag] = (typ, count, e[8:12])
        get = lambda t, lst=False: val(*tags[t], as_list=lst) if t in tags else None  # noqa: E731
        if exif:
            ex = out["exif"]
            for t, k in ((0x9003, "fecha"), (0x9291, "subseg"), (0x829A, "vel"), (0x829D, "f"), (0x8827, "iso"),
                         (0xA431, "serie")):
                v = get(t)
                if v is not None and k not in ex:
                    ex[k] = v
            return
        if depth == 0 and 0x0112 in tags and len(seen) == 1:
            out["orient"] = int(get(0x0112) or 1)
        if depth == 0 and 0x0110 in tags and "modelo" not in out["exif"]:   # (17-dic-2026) cámara: etiquetas.py
            out["exif"]["modelo"] = get(0x0110)
        j_off, j_len = get(0x0201), get(0x0202)
        if j_off and j_len:
            out["jpegs"].append((int(j_off), int(j_len)))
        if get(0x0103) in (6, 7) and 0x0111 in tags and 0x0117 in tags:      # tira comprimida en JPEG (CR2, DNG)
            so, sl = get(0x0111, True), get(0x0117, True)
            if so and sl and len(so) == 1:
                out["jpegs"].append((int(so[0]), int(sl[0])))
        if 0x8769 in tags:
            ifd(int(get(0x8769) or 0), depth + 1, exif=True)
        for sub in (get(0x014A, True) or []):
            ifd(int(sub), depth + 1)
        nxt = struct.unpack(bo + "I", m[off + 2 + 12 * n: off + 6 + 12 * n])[0]
        ifd(nxt, depth)

    try:
        ifd(struct.unpack(bo + "I", m[4:8])[0], exif=exif_root)
    except (struct.error, ValueError, IndexError):
        pass
    return out


def _cr3(m) -> dict | None:
    """(15-dic-2026, «XV años - 5 dic 2026», Canon con CR3) Un CR3 es una caja ISO (como un MP4), no un TIFF: antes no se
    leía nada de su cabecera. Las fotos VERTICALES se analizaban tumbadas (87 de las 184 apartadas de ese evento: el
    detector de caras no ve una cara de lado, y salían «sin caras» o «nada nítido») y ninguna traía la hora de la toma
    (ni la exposición). Esos datos van en TIFF dentro de dos cajas del principio: «CMT1» (el giro) y «CMT2» (el EXIF:
    hora con centésimas, apertura, velocidad, ISO). Los JPEG incrustados se buscan aparte (_scan_jpegs).
    None si no es un CR3."""
    if len(m) < 64 or bytes(m[4:8]) != b"ftyp" or bytes(m[8:12]) != b"crx ":
        return None
    head = bytes(m[:min(len(m), 1 << 18)])
    out: dict = {"jpegs": [], "orient": 1, "exif": {}}
    for tag in (b"CMT1", b"CMT2"):
        i = head.find(tag)
        if i < 4:
            continue
        size = struct.unpack(">I", head[i - 4:i])[0]
        t = _tiff(head[i + 4:i - 4 + size], exif_root=tag == b"CMT2") if 16 < size <= len(head) - i + 4 else None
        if t and tag == b"CMT1":
            out["orient"] = t["orient"]
        elif t:
            out["exif"] = t["exif"]
    return out


# (7-dic-2026) Quien quiera ver cada foto mientras se analiza (la animación del Modo selección): hook(ruta, imagen BGR
# de ≤ PREVIEW px, caras). Se llama desde los hilos del análisis: que sea rápido y no toque la ventana.
ON_IMAGE: list[Callable | None] = [None]


def _jpeg_exif(m) -> dict | None:
    """(7-dic-2026) Un JPEG (Modo selección con «Fotos finales»): su EXIF va en el bloque APP1 «Exif», que lleva
    dentro una estructura TIFF. Se lee con _tiff (hora de la toma, orientación, exposición); sin JPEG incrustados: la
    imagen es el propio archivo. None si no es un JPEG o no trae EXIF."""
    if bytes(m[0:2]) != b"\xff\xd8":
        return None
    pos = 2
    while pos + 4 <= min(len(m), 1 << 20):
        if m[pos] != 0xFF:
            return None
        marker = m[pos + 1]
        if marker in (0xD9, 0xDA):                        # fin o comienzo de la imagen: ya no hay más cabeceras
            return None
        seg = struct.unpack(">H", bytes(m[pos + 2:pos + 4]))[0]
        if marker == 0xE1 and bytes(m[pos + 4:pos + 10]) == b"Exif\0\0":
            t = _tiff(bytes(m[pos + 10:pos + 2 + seg]))
            if t:
                t["jpegs"] = []
            return t
        pos += 2 + seg
    return None


def _scan_jpegs(m, limit: int = 6) -> list[tuple[int, int]]:
    """Sin estructura TIFF que valga (CR3, RAF, RW2…): los JPEG incrustados se buscan por su cabecera."""
    out, pos = [], 0
    while len(out) < limit:
        i = m.find(b"\xff\xd8\xff", pos)
        if i < 0:
            break
        if m[i + 3] in (0xDB, 0xE0, 0xE1, 0xC4, 0xEE, 0xE2):
            out.append((i, len(m) - i))
        pos = i + 3
    return out


def shot_info(path) -> tuple[float | None, str]:
    """(17-dic-2026) (hora de la toma, cámara «modelo serie») de un RAW o JPG; (None, "") si no se sabe."""
    try:
        with open(path, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as m:
            t = _jpeg_exif(m) if bytes(m[0:2]) == b"\xff\xd8" else _tiff(m)
            ex = (t or {}).get("exif") or {}
            return _exif_time(ex), f"{ex.get('modelo') or ''} {ex.get('serie') or ''}".strip()
    except (OSError, ValueError, KeyError, TypeError):
        return None, ""


def _exif_time(ex: dict) -> float | None:
    try:
        t = time.mktime(time.strptime(str(ex["fecha"])[:19], "%Y:%m:%d %H:%M:%S"))
    except (KeyError, ValueError, OverflowError):
        return None
    ss = str(ex.get("subseg", "")).strip()
    if ss.isdigit():
        t += float("0." + ss)
    return t


GIRO_CONF = 0.8          # (15-dic-2026) cara segura para decidir si una foto marcada vertical lo es (ver Engine._lying)


def _orient(path) -> int:
    """El giro que apuntó la cámara (EXIF 1-8; 1 si no se sabe)."""
    try:
        with open(path, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as m:
            t = _jpeg_exif(m) if bytes(m[0:2]) == b"\xff\xd8" else _tiff(m)
            return int(t["orient"]) if t else 1
    except (OSError, ValueError, TypeError):
        return 1


def shot_time(path) -> float | None:
    """(14-dic-2026) Hora de la toma (con centésimas) leída solo de la cabecera del RAW o del JPG; None si no la trae.
    Para ordenar las fotos: la fecha del ARCHIVO no sirve cuando se copiaron con otro programa (en «BODA 27» todas
    tenían las 04:18 y el orden salía revuelto: 50 saltos atrás de 427, y las repetidas no quedaban seguidas)."""
    try:
        with open(path, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as m:
            if bytes(m[0:15]) == b"FUJIFILMCCD-RAW" and len(m) > 92:     # RAF: la hora va en el EXIF de su JPEG (dónde está, en el byte 84)
                off = struct.unpack(">I", bytes(m[84:88]))[0]
                t = _jpeg_exif(m[off:off + (1 << 18)])
            else:
                t = _jpeg_exif(m) if bytes(m[0:2]) == b"\xff\xd8" else _tiff(m)
            return _exif_time(t["exif"]) if t else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def read_raw(path) -> tuple[object | None, dict]:
    """(vista previa GRANDE del RAW como imagen BGR ya derecha, {"t": hora de la toma, "ev": exposición a ISO 100}).
    La imagen es None si el archivo no trae ninguna vista previa que se pueda leer."""
    import cv2
    import numpy as np
    info: dict = {}
    best = None
    try:
        with open(path, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as m:
            jpg = bytes(m[0:2]) == b"\xff\xd8"           # (7-dic-2026) un JPEG: la imagen es el archivo entero
            t = _jpeg_exif(m) if jpg else _tiff(m)
            cands = [(0, len(m))] if jpg else (list(t["jpegs"]) if t else [])
            if t:
                tt = _exif_time(t["exif"])
                if tt is not None:
                    info["t"] = tt
                n, sh, iso = (float(t["exif"].get(k) or 0) for k in ("f", "vel", "iso"))
                if n > 0 and sh > 0 and iso > 0:
                    info["ev"] = math.log2(n * n / sh) - math.log2(iso / 100)
            cands = [(o, ln) for o, ln in cands if 0 < o < len(m) - 4 and bytes(m[o:o + 2]) == b"\xff\xd8"]
            if not cands:
                cands = _scan_jpegs(m)
            for o, ln in sorted(cands, key=lambda c: -c[1])[:3]:         # el más grande primero
                buf = np.frombuffer(m, dtype=np.uint8, count=min(ln, len(m) - o), offset=o)
                img = cv2.imdecode(buf, cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
                del buf
                if img is not None and (best is None or img.shape[1] * img.shape[0] > best.shape[1] * best.shape[0]):
                    best = img
                if best is not None and max(best.shape[:2]) >= PREVIEW:
                    break
            orient = t["orient"] if t else 1
    except (OSError, ValueError):
        return None, info
    if best is None or min(best.shape[:2]) < 64:
        return None, info
    rot = {3: cv2.ROTATE_180, 6: cv2.ROTATE_90_CLOCKWISE, 8: cv2.ROTATE_90_COUNTERCLOCKWISE}.get(orient)
    if rot is not None:
        best = cv2.rotate(best, rot)
    return best, info


# ------------------------------------------------------------------------------------------- medidas (como rfui)
def _resized(img, w: int):
    import cv2
    h = max(1, int(img.shape[0] * w / img.shape[1]))
    return cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA if w < img.shape[1] else cv2.INTER_LINEAR)


def _preview(big):
    """La foto a PREVIEW px de lado largo: donde se buscan las caras y se mide casi todo."""
    import cv2
    H, W = big.shape[:2]
    k = PREVIEW / max(H, W)
    return cv2.resize(big, (max(1, int(W * k)), max(1, int(H * k))), interpolation=cv2.INTER_AREA) if k < 1 else big


def _gray(img):
    import cv2
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img


def _gray_resized(img, w: int):
    return _gray(_resized(img, w))


def region_stats(gray) -> dict[str, float]:
    """Luz media, % negro, % quemado, desviación y nitidez (varianza del laplaciano): las cuentas de regionStats."""
    import numpy as np
    g = gray.astype(np.float32)
    if g.shape[0] < 5 or g.shape[1] < 5:
        return {"lum": -1.0, "nit": -1.0}
    c = g[1:-1, 1:-1]
    lap = 4 * c - g[1:-1, :-2] - g[1:-1, 2:] - g[:-2, 1:-1] - g[2:, 1:-1]
    return {"lum": float(c.mean()), "negro": float((c < 12).mean() * 100), "quemado": float((c > 250).mean() * 100),
            "desv": float(c.std()), "nit": float(lap.var())}


def burn_channels(img, w: int = 768, small=None) -> dict[str, float]:
    """(20-dic-2026, MEJORAS-400 nº 302) Lo quemado por canales: «quemado3» = % de la foto con los TRES colores al
    tope (blanco sin detalle: no se recupera) y «quemado1» = % con alguno al tope pero no los tres (un cielo o un
    vestido con color: se recupera al revelar). Medido en la vista previa a `w` px de ancho (como lo demás); `small`: esa
    misma, si ya está hecha."""
    if img is None or img.ndim != 3 or img.shape[2] < 3:
        return {}
    if small is None:
        small = _resized(img, w)
    top = small[:, :, :3] > 250
    n3 = top.all(axis=2)
    n1 = top.any(axis=2) & ~n3
    return {"quemado3": round(float(n3.mean() * 100), 2), "quemado1": round(float(n1.mean() * 100), 2)}


def eye_sharpness(big, eyes, face_w: float) -> float:
    """(20-dic-2026, MEJORAS-400 nº 341) Nitidez de los OJOS (la del ojo más nítido): un cuadrado de 0,3 del ancho de la
    cara alrededor de cada ojo, con la misma cuenta que face_sharpness (no depende del tamaño ni del contraste). En un
    retrato con poca profundidad de campo la cara entera puede salir «blanda» con los ojos nítidos, y al revés. -1 si
    los ojos caen fuera o son muy pequeños (caras lejanas, nº 374)."""
    H, W = big.shape[:2]
    half = 0.15 * float(face_w)
    if half < 6:
        return -1.0
    best = -1.0
    for ex, ey in eyes:
        x0, y0, x1, y1 = int(ex - half), int(ey - half), int(ex + half), int(ey + half)
        if x0 < 0 or y0 < 0 or x1 > W or y1 > H:
            continue
        best = max(best, face_sharpness(big[y0:y1, x0:x1]))
    return round(best, 4) if best >= 0 else -1.0


def face_sharpness(crop) -> float:
    """Nitidez de una cara que no depende de su tamaño ni de su contraste: la cara llevada a 64×64 en gris, varianza
    del laplaciano entre la varianza de la imagen. (La «nit» de siempre sube con caras grandes o contrastadas: en
    «25 nov 2026» una niña nítida daba 0,030 de la mediana y un novio borroso 0,090.) Ver BLUR_NORM en seleccion.py."""
    import cv2
    import numpy as np
    if crop is None or crop.shape[0] < 12 or crop.shape[1] < 12:
        return -1.0
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    g = cv2.resize(g, (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32)
    return round(float(cv2.Laplacian(g, cv2.CV_32F).var() / (g.var() + 1.0)), 4)


def zone_sharpness(img) -> float:
    """30-nov-2026 (el usuario: «ninguna toma borrosa o desenfocada debe pasar»): nitidez de la zona MÁS nítida de la
    foto. Una foto buena tiene algo enfocado (una cara, el anillo, una flor); una desenfocada o movida, nada en ninguna
    parte. Vista previa con el lado largo a 1600 px, rejilla 8×6; en cada casilla con algo de contraste (varianza ≥ 150)
    varianza del laplaciano / varianza de la casilla; se devuelve la mayor. Medido en «30 nov 2026» (boda de noche):
    las 23 borrosas sin caras que se habían aprobado (baile y salida con luces desenfocadas, pared inflable) ≤ 0,034;
    las buenas sin caras (anillos, mesas, detalles) ≥ 0,11. Ver ZONE_BLUR en seleccion.py (solo fotos SIN caras: con
    texto muy contrastado, una camiseta nítida daba 0,012, y ahí manda la nitidez de la cara)."""
    import cv2
    import numpy as np
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    H, W = g.shape[:2]
    k = 1600.0 / max(H, W)
    if k < 1:
        g = cv2.resize(g, (max(1, int(W * k)), max(1, int(H * k))), interpolation=cv2.INTER_AREA)
    g = g.astype(np.float32)
    H, W = g.shape[:2]
    nx, ny = (8, 6) if W >= H else (6, 8)
    lap = cv2.Laplacian(g, cv2.CV_32F)
    best = 0.0
    for i in range(ny):
        for j in range(nx):
            sl = (slice(i * H // ny, (i + 1) * H // ny), slice(j * W // nx, (j + 1) * W // nx))
            tv = float(g[sl].var())
            if tv < 150:                              # casilla lisa (cielo, pared, negro): no dice nada
                continue
            best = max(best, float(lap[sl].var()) / tv)
    return round(best, 4)


def ground_stats(img) -> dict[str, float]:
    """Para la toma «al piso / al monte» (en Windows no hay etiquetas de escena): «igual» = parte de la rejilla 4×4
    cuyo color medio (Lab) está a < 12 del de la mediana (1 = toda la foto la misma superficie); «verde» = parte de
    píxeles de hierba (tono verde con color). Ver GROUND_* en seleccion.py."""
    import cv2
    import numpy as np
    h, w = img.shape[:2]
    if img.ndim != 3 or h < 8 or w < 8:
        return {}
    s = 192 / max(h, w)
    sm = cv2.resize(img, (max(4, int(w * s)), max(4, int(h * s))), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(sm, cv2.COLOR_BGR2LAB).astype(np.float32)
    hsv = cv2.cvtColor(sm, cv2.COLOR_BGR2HSV)
    H, W = lab.shape[:2]
    blocks = np.array([lab[i * H // 4:(i + 1) * H // 4, j * W // 4:(j + 1) * W // 4].reshape(-1, 3).mean(0)
                       for i in range(4) for j in range(4)])
    dist = np.linalg.norm(blocks - np.median(blocks, 0), axis=1)
    green = (hsv[..., 0] >= 28) & (hsv[..., 0] <= 90) & (hsv[..., 1] > 50)
    return {"igual": round(float((dist < 12).mean()), 3), "verde": round(float(green.mean()), 3)}


def _eye_ratio(pts) -> float:
    """Alto/ancho del ojo medido A LO LARGO DEL OJO (de comisura a comisura), como eyeRatio en rfui."""
    import numpy as np
    p = np.asarray(pts, dtype=np.float64)
    if len(p) < 4:
        return -1.0
    d = ((p[:, None, :] - p[None, :, :]) ** 2).sum(-1)
    a, b = np.unravel_index(int(d.argmax()), d.shape)
    ang = math.atan2(p[b, 1] - p[a, 1], p[b, 0] - p[a, 0])
    c, s = math.cos(-ang), math.sin(-ang)
    xs, ys = p[:, 0] * c - p[:, 1] * s, p[:, 0] * s + p[:, 1] * c
    wd, ht = xs.max() - xs.min(), ys.max() - ys.min()
    return float(ht / wd) if wd > 0 else -1.0


# Equivalencias con Vision, medidas en eventos reales (ver tests/datos/seleccion/LEEME.md, «Windows»):
#   · ojo: la malla de MediaPipe da el párpado algo más abierto que Vision; EYE_GAIN/EYE_BIAS lo llevan a su escala
#     (abiertos ≈0,27; cerrados <0,12);
#   · parecido: distancia entre huellas de MobileNetV3 → distancia de la huella de Vision (repetidas ≤0,16).
EYE_GAIN, EYE_BIAS = 1.0, 0.0
# (medida aquí, distancia equivalente de Vision), a trozos. Dos medidas, y manda la que diga «más distintas»:
#   · contenido: distancia entre huellas de MobileNetV3;
#   · composición: 1 − correlación de las dos tomas en pequeño (48×32), probando pequeños movimientos de cámara.
EMB_KNOTS = ((0.0, 0.0), (0.26, 0.10), (0.37, 0.16), (0.46, 0.22), (0.68, 0.33), (1.10, 0.50), (1.42, 1.05))
STR_KNOTS = ((0.0, 0.0), (0.05, 0.16), (0.10, 0.22), (0.25, 0.33), (1.0, 1.05))


def _interp(ks, d: float) -> float:
    if d <= ks[0][0]:
        return ks[0][1]
    for (x0, y0), (x1, y1) in zip(ks, ks[1:]):
        if d <= x1:
            return y0 + (y1 - y0) * (d - x0) / max(x1 - x0, 1e-9)
    return ks[-1][1]


def _to_vision(emb: float, st: float) -> float:
    return max(_interp(EMB_KNOTS, emb), _interp(STR_KNOTS, st))


def _struct_dist(a, b, s: int = 3) -> float:
    """1 − la mejor correlación entre dos tomas en pequeño, moviendo una hasta ±s píxeles (≈ ±6 % del encuadre)."""
    import numpy as np
    best = -1.0
    h, w = a.shape
    for dy in range(-s, s + 1):
        for dx in range(-s, s + 1):
            xa = a[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)]
            xb = b[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
            xa, xb = xa - xa.mean(), xb - xb.mean()
            den = float(np.sqrt((xa * xa).sum() * (xb * xb).sum()))
            if den > 0:
                best = max(best, float((xa * xb).sum()) / den)
    return 1.0 - best


_TFLITE, _tflite_listo = threading.Lock(), [False]


def _lee_tflite(cv2, datos):
    """(24-dic-2026) OpenCV apunta, la primera vez, qué operaciones sabe leer de un .tflite, y lo hace sin candado: con varios hilos a la
    vez, uno podía ver la lista a medias y tumbar la Selección («Unsupported operator type PRELU»; 1 de 136 arranques, con el PC
    cargado). La primera lectura va sola; las demás, a la vez."""
    if _tflite_listo[0]:
        return cv2.dnn.readNetFromTFLite(datos)
    with _TFLITE:
        red = cv2.dnn.readNetFromTFLite(datos)
        _tflite_listo[0] = True
        return red


class Engine:
    """Los tres modelos cargados una vez. No es seguro usar un mismo Engine desde dos hilos a la vez."""

    def __init__(self):
        import cv2
        try:                                           # (OpenCV avisa por consola de cosas que aquí no importan)
            cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        except Exception:  # noqa: BLE001
            pass
        d = _models_dir()
        self.cv2 = cv2
        import numpy as np
        self.np = np
        # Los modelos se leen con Python y se pasan a OpenCV EN MEMORIA: dándole la ruta, OpenCV no abre carpetas con
        # acentos o eñes en Windows (un usuario «José» se quedaría sin Selección IA).
        buf = lambda name: np.frombuffer((d / name).read_bytes(), dtype=np.uint8)  # noqa: E731
        self.det = cv2.FaceDetectorYN.create("onnx", buf(YUNET), np.empty(0, np.uint8), (320, 320), DET_SCORE, 0.3, 5000)
        with zipfile.ZipFile(d / TASK) as z:                     # el .tflite va dentro del .task de Google
            mesh = z.read(MESH)
        self.mesh = _lee_tflite(cv2, np.frombuffer(mesh, dtype=np.uint8))
        self.mesh_out = self.mesh.getUnconnectedOutLayersNames()
        self.emb = _lee_tflite(cv2, buf(EMBED))
        self.bs = self.rec = None                       # expresión y quién es: si fallan, se mide lo de antes
        try:
            with zipfile.ZipFile(d / TASK) as z:
                self.bs = _lee_tflite(cv2, np.frombuffer(z.read(BLEND), dtype=np.uint8))
        except Exception:  # noqa: BLE001
            self.bs = None
        try:
            if (d / FACE_ID).exists():
                self.rec = cv2.FaceRecognizerSF.create("onnx", buf(FACE_ID), np.empty(0, np.uint8))
        except Exception:  # noqa: BLE001
            self.rec = None
        self.clip = False                               # True: measure_file prepara el recorte para CLIP («_clip»)
        self.gemma = False                              # (7-dic-2026) True: y la foto para Gemma («_gemma»)

    # ---- caras
    def detect(self, img, score: float = DET_SCORE, raw: list | None = None):
        """Caras de una imagen BGR: [(x, y, w, h, ojo_d, ojo_i, confianza)] en píxeles de esa imagen. `raw`: lista donde
        dejar la fila de YuNet de cada una (con sus 5 puntos: para la huella de la cara)."""
        h, w = img.shape[:2]
        self.det.setInputSize((w, h))
        self.det.setScoreThreshold(score)
        _, faces = self.det.detect(img)
        out = []
        for f in (faces if faces is not None else []):
            x, y, fw, fh = (float(v) for v in f[:4])
            if fw < 8 or fh < 8:
                continue
            out.append((x, y, fw, fh, (float(f[4]), float(f[5])), (float(f[6]), float(f[7])), float(f[14])))
            if raw is not None:
                raw.append(f)
        return out

    def face_id(self, img, row) -> list | None:
        """Huella de la cara (SFace, 128 números, normalizada): para saber si es la MISMA persona en otra foto."""
        if self.rec is None:
            return None
        try:
            v = self.rec.feature(self.rec.alignCrop(img, row)).ravel().astype(self.np.float64)
        except Exception:  # noqa: BLE001
            return None
        n = float(self.np.linalg.norm(v))
        return [round(float(x) / n, 4) for x in v] if n > 0 else None

    def expression(self, pts, d: dict) -> None:
        """29-nov-2026 (para elegir la mejor de unas repetidas): «sonrisa» y «boca» (abierta, hablando) de 0 a 1 con el
        modelo de expresiones de MediaPipe; «mirada»: cuánto se aparta el iris del centro del ojo (0 = a cámara), solo
        de frente. Medido en «26 nov 2026»: sonriendo 0,8-0,95, serios 0,0-0,1; hablando, boca 0,3-0,7."""
        np = self.np
        if self.bs is not None:
            try:
                self.bs.setInput(pts[list(BLEND_IDX), :2].reshape(1, 146, 2).astype(np.float32))
                v = self.bs.forward().ravel()
                d["sonrisa"] = round(float(v[44] + v[45]) / 2, 3)
                d["boca"] = round(float(v[25]), 3)
                # 7-dic-2026 (idea de Tráiler automático): «parpadeo» de cada ojo (eyeBlink, 0 abierto → 1 cerrado) y
                # «entorna» (eyeSquint, ojos achinados al reír): el modelo los separa, la altura del ojo no
                d["parpI"], d["parpD"] = round(float(v[9]), 3), round(float(v[10]), 3)
                d["entorna"] = round(float(v[19] + v[20]) / 2, 3)
            except Exception:  # noqa: BLE001
                pass
        if abs(float(d.get("yaw", 0.0))) < 0.35:
            def g(ir, a, b):
                pa, pb, pi = pts[a, :2], pts[b, :2], pts[ir, :2]
                return float(np.dot(pi - pa, pb - pa) / (np.dot(pb - pa, pb - pa) + 1e-9))
            m = (g(468, 33, 133) + g(473, 362, 263)) / 2
            if -0.2 < m < 1.2:
                d["mirada"] = round(abs(m - 0.5), 3)

    def measure(self, big, box, eyes=None) -> dict:
        """Ojos, giro, nitidez y luz de UNA cara, medidos en la imagen grande. box = (x, y, w, h) en píxeles de `big`."""
        cv2, np = self.cv2, self.np
        H, W = big.shape[:2]
        x, y, w, h = box
        d: dict = {"px": int(round(w))}
        x0, y0, x1, y1 = max(0, int(x)), max(0, int(y)), min(W, int(x + w)), min(H, int(y + h))
        if x1 - x0 >= 12 and y1 - y0 >= 12:
            st = region_stats(_gray_resized(big[y0:y1, x0:x1], min(256, x1 - x0)))
            d["lum"], d["nit"] = st["lum"], st["nit"]
            d["nitn"] = face_sharpness(big[y0:y1, x0:x1])
            if eyes:                                  # (20-dic-2026, nº 341) la nitidez EN LOS OJOS, no en toda la cara
                e = eye_sharpness(big, eyes, w)
                if e >= 0:
                    d["nitojos"] = e
        else:
            d["lum"], d["nit"] = -1.0, -1.0
        # recorte cuadrado con margen, enderezado por la línea de los ojos, a 256 px (lo que espera la malla)
        roll = math.atan2(eyes[1][1] - eyes[0][1], eyes[1][0] - eyes[0][0]) if eyes else 0.0
        cx, cy = x + w / 2, y + h / 2
        side = 1.5 * max(w, h)
        M = cv2.getRotationMatrix2D((cx, cy), math.degrees(roll), 256.0 / side)
        M[0, 2] += 128 - cx
        M[1, 2] += 128 - cy
        crop = cv2.warpAffine(big, M, (256, 256), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        blob = cv2.dnn.blobFromImage(crop, 1 / 255.0, (256, 256), swapRB=True)
        self.mesh.setInput(blob)
        outs = self.mesh.forward(self.mesh_out)
        pts = None
        presence = 0.0
        for o in outs:
            if o.size == 1434:
                pts = o.reshape(478, 3).astype(np.float64)
            elif o.size == 1 and o.ndim == 4:
                presence = 1.0 / (1.0 + math.exp(-float(o.ravel()[0])))
        d["roll"] = roll
        if pts is None:
            d["ojoI"] = d["ojoD"] = -1.0
            return d
        d["malla"] = round(presence, 3)
        d["ojoD"] = max(0.0, EYE_GAIN * _eye_ratio(pts[list(EYE_R), :2]) + EYE_BIAS)
        d["ojoI"] = max(0.0, EYE_GAIN * _eye_ratio(pts[list(EYE_L), :2]) + EYE_BIAS)
        # giro (rad): de mejilla a mejilla (yaw) y de frente a barbilla (pitch, + = mirando abajo), en 3D
        lc, rc, top, chin = pts[234], pts[454], pts[10], pts[152]
        d["yaw"] = math.atan2(rc[2] - lc[2], rc[0] - lc[0])
        d["pitch"] = math.atan2(chin[2] - top[2], chin[1] - top[1])
        self.expression(pts, d)
        return d

    # ---- huella de la foto (parecido)
    def signature(self, img):
        """(huella de contenido, la toma en pequeño) de una foto: con eso se compara con las anteriores."""
        cv2, np = self.cv2, self.np
        k = 640.0 / max(img.shape[:2])
        small = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else img
        blob = cv2.dnn.blobFromImage(small, 1 / 255.0, (224, 224), swapRB=True)     # (0-1: medido, separa mucho mejor)
        self.emb.setInput(blob)
        v = self.emb.forward().ravel().astype(np.float64)
        n = float(np.linalg.norm(v))
        g = cv2.cvtColor(cv2.resize(small, (48, 32), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        g = cv2.GaussianBlur(g.astype(np.float32), (0, 0), 1.0)
        return (v / n if n > 0 else v), g

    def distance(self, a, b) -> tuple[float, float]:
        """(contenido, composición) entre dos fotos, en crudo."""
        return distance(a, b)

    # ---- una foto entera (lo que hace «rfui cull» por línea)
    def analyze_file(self, path, prev: list, raw_metrics: bool = False) -> dict:
        o, cur = self.measure_file(path)
        link(o, cur, prev, raw_metrics)
        return o

    def _lying(self, path, big, caras=None) -> bool:
        """(15-dic-2026, «XV años - 5 dic 2026») ¿La cámara la marcó vertical sin serlo? En la pista, apuntando hacia
        abajo o inclinada, el sensor de giro se equivoca: 19 fotos «_MG_» marcadas «giro 6» eran apaisadas y, giradas,
        se encontraban 40 caras en vez de 61. Se cuentan las caras SEGURAS (≥ GIRO_CONF) girada y sin girar: sin girar
        gana en 16 de esas 19 y en 0 de las 68 verticales de verdad («giro 8» de la otra cámara). Empate: la cámara.
        `caras`: las de «big», que measure_file ya buscó (24-dic-2026: antes se buscaban aquí otra vez)."""
        o = _orient(path)
        if o not in (6, 8):
            return False
        cv2 = self.cv2
        try:
            alt = cv2.rotate(big, cv2.ROTATE_90_COUNTERCLOCKWISE if o == 6 else cv2.ROTATE_90_CLOCKWISE)
            caras = self.detect(_preview(big)) if caras is None else caras
            return (sum(d[6] for d in self.detect(_preview(alt)) if d[6] >= GIRO_CONF)
                    > sum(d[6] for d in caras if d[6] >= GIRO_CONF))
        except Exception:  # noqa: BLE001  (si algo falla, como dice la cámara)
            return False

    def measure_file(self, path):
        """Todo lo de UNA foto que no depende de las demás: (fila, huella o None). Se puede hacer en paralelo (un
        Engine por hilo); el parecido con las anteriores lo añade link(), en el orden de la toma."""
        cv2 = self.cv2
        o: dict = {"foto": Path(path).name}
        big, info = read_raw(path)
        if big is None:
            o["error"] = "sin vista previa"
            return o, None
        o.update(info)
        raw: list = []
        img = _preview(big)
        halladas = self.detect(img, raw=raw)
        if big.shape[0] > big.shape[1] and self._lying(path, big, halladas):
            o["sin_girar"] = True                         # (ver _lying: la cámara la marcó vertical y no lo es)
            big = cv2.rotate(big, cv2.ROTATE_90_COUNTERCLOCKWISE if _orient(path) == 6 else cv2.ROTATE_90_CLOCKWISE)
            raw = []
            img = _preview(big)
            halladas = self.detect(img, raw=raw)
        H, W = big.shape[:2]
        o["ori"] = "v" if H > W else "h"                    # (11-dic-2026) vertical u horizontal: ver seleccion.CLIP_DUP
        small = _resized(img, 768)
        g = region_stats(_gray(small))
        for key in ("lum", "negro", "quemado", "desv", "nit"):
            o[key] = g.get(key, -1.0)
        o.update(burn_channels(img, small=small))          # (20-dic-2026, nº 302) quemado sin detalle / recuperable
        o.update(ground_stats(img))
        o["nitz"] = zone_sharpness(big)                     # la zona más nítida (para las fotos sin caras)
        sx, sy = W / img.shape[1], H / img.shape[0]
        caras = []
        # (Probado el 24-nov-2026: buscar también con la foto girada 90° cuando no sale ninguna cara encuentra a alguien
        # tumbado, pero de 6 «caras» aceptadas en 3 eventos 5 eran flores, andamios o manos: no se usa.)
        for (x, y, w, h, er, el, sc), row in zip(halladas, raw):
            box = (x * sx, y * sy, w * sx, h * sy)
            d = self.measure(big, box, ((er[0] * sx, er[1] * sy), (el[0] * sx, el[1] * sy)))
            d.update({"x": box[0] / W, "y": box[1] / H, "w": box[2] / W, "h": box[3] / H, "conf": round(sc, 3)})
            d["calidad"] = _quality(d)
            if w >= ID_MIN_PX:                               # quién es (para los protagonistas del evento)
                fid = self.face_id(img, row)
                if fid is not None:
                    d["id"] = fid
            elif w >= ID_SMALL_PX and sc >= 0.88 and d.get("malla", 1) >= 0.9 and abs(d.get("yaw", 0)) <= 0.6:
                fid = self.face_id(img, row)
                if fid is not None:
                    d["idc"] = fid
            caras.append(d)
        o["caras"] = caras
        o["personas"] = len(caras)
        hook = ON_IMAGE[0]
        if hook is not None:                            # (7-dic-2026) Modo selección: la foto y sus caras, para la animación
            try:
                hook(path, img, caras)
            except Exception:  # noqa: BLE001  (la animación nunca para el análisis)
                pass
        if self.clip:                                   # (3-dic-2026) se manda a CLIP y se quita en analyze()
            try:
                from . import clip_win
                o["_clip"] = (clip_win.crop(img), clip_win.crop_cara(big, caras),   # (7-dic-2026) + la cara, SigLIP2
                              clip_win.crop_cara(big, caras, clip_win.LADO_L) if clip_win.ojos_disponible() else None,
                              clip_win.crop_dino(img) if clip_win.dino_disponible() else None)   # (15-dic) DINOv2
            except Exception:  # noqa: BLE001
                pass
        if self.gemma:                                  # (7-dic-2026) la foto entera, a su tamaño, para Gemma
            try:
                from . import gemma_win
                o["_gemma"] = gemma_win.prep(img)
            except Exception:  # noqa: BLE001
                pass
        return o, self.signature(img)


def distance(a, b) -> tuple[float, float]:
    """(contenido, composición) entre dos huellas, en crudo."""
    import numpy as np
    return float(np.linalg.norm(a[0] - b[0])), _struct_dist(a[1], b[1])


def link(o: dict, cur, prev: list, raw_metrics: bool = False) -> None:
    """Parecido de la foto con las BACK anteriores (en el orden de la toma); `prev` guarda sus huellas."""
    if cur is not None:
        ds, crudo = [], []
        for p in reversed(prev):
            if p is None:
                ds.append(-1)
                crudo.append(None)
            else:
                e, s = distance(cur, p)
                ds.append(round(_to_vision(e, s), 4))
                crudo.append([round(e, 4), round(s, 4)])
        if ds and ds[0] >= 0:
            o["dist_prev"] = ds[0]
        if ds:
            o["dists"] = ds
        if raw_metrics and crudo:
            o["crudo"] = crudo                       # (contenido, composición) sin convertir, para calibrar
    prev.append(cur)
    del prev[:-BACK]


def _quality(f: dict) -> float:
    """Nota de la cara (0-1), en lugar de la «calidad de captura» de Vision: una cara bien vista, de frente, nítida y
    con los ojos abiertos saca ≈0,6; girada, tapada, movida o con los ojos cerrados, menos. Solo sirve para comparar
    a la MISMA persona entre dos tomas casi iguales (como en el Mac)."""
    conf = float(f.get("conf", 0.0))
    q = 0.75 * max(0.0, min(1.0, (conf - 0.5) / 0.45))
    q *= 1.0 - 0.6 * min(1.0, abs(float(f.get("yaw", 0.0))) / 1.0)
    q *= 1.0 - 0.4 * min(1.0, max(0.0, abs(float(f.get("pitch", 0.0))) - 0.2) / 0.6)
    eyes = [e for e in (f.get("ojoI", -1), f.get("ojoD", -1)) if e >= 0]
    if eyes:
        q *= 0.7 + 0.3 * min(1.0, min(eyes) / 0.18)
    return round(max(0.0, min(1.0, q)), 4)


# ------------------------------------------------------------------- (4.65) medir mientras el paso 1 copia la memoria
class _Relevo:
    """(24-dic-2026) CLIP (o Gemma) ya contestó lo de la copia y soltó la tarjeta (Prefetch.no_more). Se usa como si siguiera
    ahí: si en el paso 3 sale una foto que no se miró entonces, arranca OTRO solo para ella y al final se juntan."""

    def __init__(self, hecho, otra_vez: Callable):
        self.hecho, self.otra_vez = hecho, otra_vez
        self.otro = None
        self.probado = False

    def _los(self) -> list:
        return [x for x in (self.hecho, self.otro) if x is not None]

    def add(self, i: int, dato) -> None:
        if not self.probado:
            self.probado = True
            try:
                self.otro = self.otra_vez()
            except Exception:  # noqa: BLE001  (nunca para la selección)
                self.otro = None
        if self.otro is not None:
            self.otro.add(i, dato)

    def hechas(self) -> int:
        return sum(x.hechas() for x in self._los())

    def clip_cerrado(self) -> None:
        for x in self._los():
            x.clip_cerrado()

    def finish(self, *a) -> dict[int, dict]:
        res: dict[int, dict] = {}
        for x in self._los():
            res.update(x.finish(*a))
        return res

    def cancel(self) -> None:
        for x in self._los():
            x.cancel()


class Prefetch:
    """5-dic-2026 (4.65, mejora 12): mientras el paso 1 copia la memoria (lo que manda es la tarjeta, ≈40 MB/s), cada
    foto que llega a «1 Original» se mide ya (measure_file: lo de UNA foto, que no depende de las demás). El paso 2
    solo junta lo medido en el orden de la toma (link, cámaras, CLIP) y mide lo que falte. Una foto que cambió desde
    que se midió (otro tamaño u otra fecha) se vuelve a medir. Pocos hilos: la copia y su comprobación van primero."""

    def __init__(self, n_workers: int = 2):
        import threading
        from concurrent.futures.thread import ThreadPoolExecutor
        self.local = threading.local()
        self.lock = threading.Lock()
        self.jobs: dict[str, tuple] = {}            # ruta en minúsculas → (clave, futuro)
        self.pool = ThreadPoolExecutor(max_workers=max(1, n_workers), thread_name_prefix="seleccion-al-copiar")
        self.closed = False
        # (5-dic-2026) CLIP también se carga ya, con la primera foto que llega: con todo medido, el paso 2 aún tardaba
        # 15,6 s de 16 en CARGAR CLIP (60 fotos reales; mirar una foto son 3,7 ms). Cada recorte va con un número
        # propio (CLIP_BASE + n) y el paso 2 lo traduce a su orden de toma; luego hereda el CLIP ya cargado.
        self.clip = None
        self.gemma = None                            # (7-dic-2026) Gemma también, igual que CLIP
        self._clip_tried = False
        self._clip_n = 0
        self.entregado = False                       # (24-dic-2026) el paso 3 ya se los llevó: lo que falte lo manda él

    CLIP_BASE = 1_000_000                            # (los números de las fotos medidas al copiar empiezan aquí)

    def _clip_add(self, row: dict) -> None:
        rgb, gim = row.get("_clip"), row.get("_gemma")
        if rgb is None and gim is None:
            return
        with self.lock:
            # (24-dic-2026) Con el paso 3 ya empezado (DxO apagado: va justo tras la copia), a las que aún se medían se les
            # quitaba la foto para Gemma, como si no hubiera Gemma en el equipo: no las miraba nunca, y sin avisar
            if self.entregado:
                return
            if not self._clip_tried and not self.closed:
                self._clip_tried = True
                try:
                    from . import clip_win
                    self.clip = clip_win.Clip.start()
                except Exception:  # noqa: BLE001
                    self.clip = None
                try:
                    from . import gemma_win
                    self.gemma = gemma_win.Gemma.start(clip=self.clip)   # (carga cuando CLIP ya cargó)
                except Exception:  # noqa: BLE001
                    self.gemma = None
            c, g = self.clip, self.gemma
            if getattr(c, "cerrado", False) or getattr(g, "cerrado", False):
                return                               # (ya no admiten fotos: el paso 3 mandará esta con su número)
            if g is None:                            # sin Gemma aquí: la foto para ella no se guarda
                row.pop("_gemma", None)
                gim = None
            if c is None and g is None:
                return
            cid = self.CLIP_BASE + self._clip_n
            self._clip_n += 1
        # lo que no se mandó se queda en la fila: el paso 2 lo manda con su número de toma
        if c is not None and rgb is not None:
            c.add(cid, rgb)
            row.pop("_clip", None)
        if g is not None and gim is not None:
            g.add(cid, gim)                          # (queda en su cola: no espera)
            row.pop("_gemma", None)
        row["_clip_id"] = cid

    def no_more(self) -> None:
        """(24-dic-2026) Terminó la copia y ya no llegan más fotos: en cuanto estén todas medidas, CLIP contesta lo suyo y
        suelta la tarjeta, entra Gemma si no cabía a su lado, y al acabar la suelta también. Antes los dos seguían
        cargados todo el paso de DxO, sin nada que hacer (con Gemma, unos 12 GB de los 16 de la tarjeta)."""
        import threading
        threading.Thread(target=self._soltar, daemon=True, name="seleccion-suelta").start()

    def _soltar(self) -> None:
        with self.lock:
            futs = [fut for _, fut in self.jobs.values()]
        for f in futs:
            try:
                f.result()
            except BaseException:  # noqa: BLE001  (una foto que falló, o close())
                pass
        with self.lock:                              # (si el paso 3 ya los tiene, son suyos: él los cierra)
            c, g = (None, None) if self.closed else (self.clip, self.gemma)
            for x in (c, g):
                if x is not None:
                    x.no_more()
        if c is not None:
            c.wait_closed(CLIP_CLOSE_S)
        if g is not None:
            g.clip_cerrado(ultimo=False)

    def handoff_clip(self):
        """El CLIP ya cargado pasa al paso 2 (y deja de ser de la Prefetch: close() ya no lo cierra)."""
        with self.lock:
            c, self.clip = self.clip, None
            self._clip_tried = self.entregado = True
        return c

    def handoff_gemma(self):
        """(7-dic-2026) Igual con Gemma (llamar después de handoff_clip)."""
        with self.lock:
            g, self.gemma = self.gemma, None
            self._clip_tried = self.entregado = True
        return g

    @staticmethod
    def _key(path: str):
        st = os.stat(path)
        return (st.st_size, st.st_mtime_ns)

    def _one(self, path: str):
        if self.closed:
            return None
        eng = getattr(self.local, "eng", None)
        if eng is None:
            eng = self.local.eng = Engine()
            eng.clip = _clip_ready()
            eng.gemma = _gemma_ready()
        res = eng.measure_file(path)
        try:
            if res is not None and isinstance(res[0], dict):
                self._clip_add(res[0])
        except Exception:  # noqa: BLE001  (sin CLIP adelantado: el paso 2 lo hace como siempre)
            pass
        return res

    def add(self, path) -> None:
        path = str(path)
        if self.closed or Path(path).suffix.lower() not in _raw_exts():
            return
        try:
            key = self._key(path)
        except OSError:
            return
        with self.lock:
            self.jobs[path.lower()] = (key, self.pool.submit(self._one, path))

    def take(self, path: str):
        """(fila, huella) medidos antes, o None (no se midió, falló o la foto cambió): entonces se mide como siempre."""
        with self.lock:
            job = self.jobs.pop(str(path).lower(), None)
        if job is None:
            return None
        key, fut = job
        try:
            res = fut.result()
            if res is None or self._key(path) != key:
                return None
            return dict(res[0]), res[1]
        except Exception:  # noqa: BLE001
            return None

    def count(self) -> int:
        with self.lock:
            return len(self.jobs)

    def close(self) -> None:
        self.closed = True
        try:
            self.pool.shutdown(wait=True, cancel_futures=True)
        except Exception:  # noqa: BLE001
            pass
        with self.lock:
            self.jobs.clear()
            c, self.clip = self.clip, None
            g, self.gemma = self.gemma, None
        for x in (c, g):                             # no llegó al paso 2 (Selección apagada, evento parado…)
            if x is not None:
                x.cancel()


_PREFETCH: list[Prefetch | None] = [None]
CLIP_CLOSE_S = 600.0             # s como mucho para que CLIP acabe con lo de la copia (cargarlo en frío y ≈20 ms por foto)


# ------------------------------------------------------------------ (4.75) recordar lo ya analizado
class Cache:
    """7-dic-2026 (el usuario: «aplica todo», mejora 3: si vuelves a pasar la misma carpeta, que no la analice otra
    vez). Lo medido de cada foto (su fila sin lo que depende de las vecinas, su huella y lo que dijeron CLIP y Gemma)
    se guarda en seleccion_cache.sqlite, en la carpeta de datos (carpeta.py). La clave es la FOTO, no la carpeta: nombre, tamaño
    y fecha del archivo (moverla a «Descartadas» y devolverla no cambia ninguno de los tres; editarla, sí). Cada versión
    de RawFlow empieza de cero (puede medir distinto) y lo de más de 90 días se borra. RAWFLOW_CACHE=0: sin caché.
    Nada de esto escribe en las carpetas de fotos. Si algo falla, se analiza como siempre."""
    DIAS = 90

    def __init__(self, ruta: str):
        import sqlite3
        import threading
        from . import __version__
        self.ver = f"{__version__}/3"                  # (23-dic-2026: las caras pequeñas traen su huella y la foto, «clip_beso»)
        self.lock = threading.Lock()
        self.db = sqlite3.connect(ruta, timeout=5, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS fotos (k TEXT PRIMARY KEY, ver TEXT, t REAL, dato BLOB)")
        self.db.execute("DELETE FROM fotos WHERE ver != ? OR t < ?", (self.ver, time.time() - self.DIAS * 86400))
        self.db.commit()

    @classmethod
    def open(cls) -> Cache | None:
        if os.environ.get("RAWFLOW_CACHE") == "0":
            return None
        try:
            d = os.environ.get("RAWFLOW_CACHE_DIR")         # (otra carpeta: para las pruebas)
            if not d and os.environ.get("RAWFLOW_SIN_APPS") == "1":
                # (20-dic-2026, auditoría) las pruebas escribían en la caché de VERDAD (la de la RawFlow instalada) y,
                # si el código tenía otra versión que la instalada, la vaciaban al abrirla (DELETE … ver != …): ahora
                # usan su carpeta temporal, como registro.log, el diagnóstico y las memorias
                from . import core
                d = str(core.TEST_DIR)
            if not d:
                from . import carpeta
                d = str(carpeta.grande("seleccion_cache.sqlite").parent)
            os.makedirs(d, exist_ok=True)
            return cls(os.path.join(d, "seleccion_cache.sqlite"))
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def key(path: str) -> str:
        st = os.stat(path)
        return f"{Path(path).name.lower()}|{st.st_size}|{st.st_mtime_ns}"

    def load(self, paths: list[str]) -> dict[str, dict]:
        """{ruta: {"o", "cur", "clip", "gemma"}} de las fotos ya analizadas con esta versión."""
        import pickle
        out: dict[str, dict] = {}
        with self.lock:
            for p in paths:
                try:
                    r = self.db.execute("SELECT dato FROM fotos WHERE k = ? AND ver = ?",
                                        (self.key(p), self.ver)).fetchone()
                    if r is not None:
                        out[p] = pickle.loads(r[0])
                except Exception:  # noqa: BLE001
                    continue
        return out

    def save(self, items: list[tuple]) -> None:
        """items: (ruta, fila, huella, clip, gemma)."""
        import pickle
        filas = []
        for p, o, cur, c, g in items:
            try:
                filas.append((self.key(p), self.ver, time.time(),
                              pickle.dumps({"o": o, "cur": cur, "clip": c, "gemma": g}, protocol=4)))
            except Exception:  # noqa: BLE001
                continue
        with self.lock:
            self.db.executemany("INSERT OR REPLACE INTO fotos VALUES (?, ?, ?, ?)", filas)
            self.db.commit()

    def close(self) -> None:
        try:
            self.db.close()
        except Exception:  # noqa: BLE001
            pass


def _cache_ok(c: dict | None, clip, gemma) -> bool:
    """¿Sirve lo guardado? Si ahora hay CLIP o Gemma y entonces no contestaron, la foto se vuelve a analizar."""
    if clip is not None and isinstance(c, dict) and isinstance(c.get("clip"), dict) and not c["clip"].get("dino"):
        from . import clip_win                       # (15-dic-2026) guardada antes de DINOv2: sin su huella, otra vez
        if clip_win.dino_disponible():
            return False
    return bool(c) and isinstance(c.get("o"), dict) and (clip is None or c.get("clip") is not None) \
        and (gemma is None or c.get("gemma") is not None)


def _set_clip(row: dict, d: dict) -> None:
    row["clip_borrosa"], row["clip_suelo"] = d.get("borrosa"), d.get("suelo")
    if d.get("techo") is not None:                   # (11-dic-2026) «una foto sin querer a la pared o al techo»
        row["clip_techo"] = d["techo"]
    if d.get("emb"):                                 # (11-dic-2026) la huella de CLIP: las repetidas
        row["clip_emb"] = d["emb"]
    if d.get("cara") is not None:                    # (7-dic-2026) SigLIP2 en la cara más nítida
        row["clip_cara"] = d["cara"]
    if d.get("ojos") is not None:                    # (7-dic-2026) SigLIP2 large: ¿los ojos borrosos?
        row["clip_ojos"] = d["ojos"]
    if d.get("dino"):                                # (15-dic-2026) la huella de DINOv2: las repetidas (DINO_DUP)
        row["dino_emb"] = d["dino"]
    if d.get("beso") is not None:                    # (23-dic-2026) ¿un beso o un abrazo? (seleccion.CLOSE_COUPLE)
        row["clip_beso"] = d["beso"]


CLIP_REDO_MIN = 0.02    # si CLIP dejó sin mirar más del 2 % de las fotos (o 3+), se le mandan otra vez


def _clip_redo(rows: list[dict], paths: list[str], log: Callable[[str], None], to_cache: dict | None = None,
               should_stop: Callable[[], bool] = lambda: False) -> int:
    """(11-dic-2026, el usuario: «la Selección IA deja pasar tomas del suelo y repetidas») En «Boda - 6 dic 2026»
    (memoria copiada: CLIP arranca al copiar y espera a que DxO acabe) ninguna foto apartada traía lo de CLIP, y en
    «Boda - 5 dic» solo 15 de 95; en «6 PEPI» (carpeta arrastrada) todas. Sin CLIP no saltan «toma al piso», la huella
    de las repetidas ni varias de las borrosas: un paje asomando arriba de una foto al suelo pasó. Ahora, las que no
    tienen respuesta de CLIP se le mandan a un CLIP NUEVO (≈20 s para cargarlo + 4 ms por foto). Devuelve cuántas."""
    falta = [i for i, r in enumerate(rows) if not r.get("error") and r.get("clip_suelo") is None and i < len(paths)]
    if len(falta) < max(3, CLIP_REDO_MIN * len(rows)) or not _clip_ready() or should_stop():
        return 0
    import cv2
    from . import clip_win
    log(f"Selección IA: CLIP no miró {len(falta):,} fotos; se las mando otra vez")
    c = clip_win.Clip.start(log)
    if c is None:
        return 0
    ojos = clip_win.ojos_disponible()
    for i in falta:
        if should_stop():
            c.cancel()
            return 0
        try:
            big, _info = read_raw(paths[i])
            if big is None:
                continue
            H, W = big.shape[:2]
            k = PREVIEW / max(H, W)
            img = cv2.resize(big, (max(1, int(W * k)), max(1, int(H * k))),
                             interpolation=cv2.INTER_AREA) if k < 1 else big
            caras = rows[i].get("caras") or []
            c.add(i, (clip_win.crop(img), clip_win.crop_cara(big, caras),
                      clip_win.crop_cara(big, caras, clip_win.LADO_L) if ojos else None,
                      clip_win.crop_dino(img) if clip_win.dino_disponible() else None))
        except Exception:  # noqa: BLE001
            continue
    n = 0
    for i, d in c.finish().items():
        if 0 <= i < len(rows) and not rows[i].get("error"):
            _set_clip(rows[i], d)
            n += 1
            if to_cache is not None and i in to_cache:
                to_cache[i]["clip"] = d
    return n


def _set_gemma(row: dict, d: dict) -> bool:
    p = d.get("p")
    if isinstance(p, list) and len(p) == 7:
        row["gemma"] = p                             # [A buena, B borrosa, C ojos, D accidental, E luz, F encuadre, G momento]
        row["gemma_borrosa"] = p[1]
        return True
    return False


def prefetch_start(n_workers: int = 2) -> Prefetch:
    prefetch_stop()
    _PREFETCH[0] = Prefetch(n_workers)
    return _PREFETCH[0]


def prefetch_stop() -> None:
    p, _PREFETCH[0] = _PREFETCH[0], None
    if p is not None:
        p.close()


def _raw_exts():
    from . import core
    return core.RAW_EXTENSIONS


def _clip_ready() -> bool:
    """¿Hay CLIP (el de la IA local) en este equipo? Si no, la foto no guarda el recorte que solo usa CLIP."""
    try:
        from . import clip_win
        return bool(clip_win.available())
    except Exception:  # noqa: BLE001
        return False


def _gemma_ready() -> bool:
    """(7-dic-2026) ¿Hay Gemma 4 E4B (de la IA local) en este equipo? Si no, la foto no guarda la imagen para ella."""
    try:
        from . import gemma_win
        return bool(gemma_win.available())
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------------------------------- lo que usa seleccion.py
def analyze(paths: list[str], log: Callable[[str], None] = lambda m: None,
            should_stop: Callable[[], bool] = lambda: False,
            progress: Callable[[float], None] = lambda f: None, raw_metrics: bool = False) -> list[dict]:
    """Una fila por foto (en el orden dado: el de la toma), con las mismas claves que «rfui cull»."""
    rows: list[dict] = []
    if not paths:
        return rows
    try:                                             # (11-dic-2026) decir qué IA falta, no seguir callado
        from . import clip_win
        f = clip_win.faltan()
        if f:
            log("⚠ Selección IA: falta " + ", ".join(f) + " en este equipo: la IA ve menos")
    except Exception:  # noqa: BLE001
        pass
    import threading
    from concurrent.futures.thread import ThreadPoolExecutor   # (3.15: el de «concurrent.futures» llega perezoso)
    local = threading.local()
    engines: list[Engine] = []
    lock = threading.Lock()
    pre = _PREFETCH[0]
    reused = [0]
    cache = Cache.open()                             # (4.75) lo ya analizado antes no se vuelve a mirar
    hits: dict[str, dict] = {}
    if cache is not None:
        try:
            hits = {p: c for p, c in cache.load(paths).items()
                    if _cache_ok(c, True if _clip_ready() else None, True if _gemma_ready() else None)}
        except Exception:  # noqa: BLE001
            hits = {}
    todo = len(hits) < len(paths)                    # todas ya analizadas: ni CLIP ni Gemma hacen falta
    clip = None
    try:                                             # (3-dic-2026) CLIP de la IA local, si está: a la par
        clip = pre.handoff_clip() if pre is not None else None    # (4.65) el que ya se cargó mientras se copiaba
        if clip is not None:
            clip.log = log
            if getattr(clip, "cerrado", False):      # (24-dic-2026) acabó con lo de la copia y ya soltó la tarjeta
                from . import clip_win
                clip = _Relevo(clip, lambda: clip_win.Clip.start(log))
        elif todo:
            from . import clip_win
            clip = clip_win.Clip.start(log)
    except Exception:  # noqa: BLE001
        clip = None
    gemma = None
    try:                                             # (7-dic-2026) Gemma 4: la otra IA que mira cada foto entera
        gemma = pre.handoff_gemma() if pre is not None else None
        if gemma is not None:
            gemma.log = log
            if getattr(gemma, "cerrado", False):
                from . import gemma_win
                gemma = _Relevo(gemma, lambda: gemma_win.Gemma.start(log, getattr(clip, "otro", None)))
        elif todo:
            from . import gemma_win
            gemma = gemma_win.Gemma.start(log, clip)
    except Exception:  # noqa: BLE001
        gemma = None
    clip_ids: dict[int, int] = {}                    # fila → número con que la Prefetch se la mandó a CLIP (y Gemma)
    total = len(paths)
    from_cache: dict[int, dict] = {}                 # fila → lo guardado (CLIP y Gemma de entonces)
    to_cache: dict[int, dict] = {}                   # fila → lo que se guarda al final (sin lo de las vecinas)
    n_gemma = max(1, total - len(hits))              # las que Gemma mira de verdad (las demás ya las miró)
    if gemma is not None:                            # la barra: mitad medir, mitad lo que ya contestó Gemma
        _progress = progress

        def progress(f: float) -> None:
            _progress(0.5 * f + 0.5 * min(1.0, gemma.hechas() / n_gemma))

    def one(p):                                      # en un hilo: su propio Engine (no se comparten)
        if should_stop():
            return {"foto": Path(p).name, "error": "Cancelado."}, None
        if pre is not None:                          # (4.65) ya medida mientras se copiaba la memoria
            got = pre.take(p)
            if got is not None:
                reused[0] += 1
                return got
        c = hits.get(p)
        if c is not None:                            # (4.75) ya analizada antes: lo guardado
            import copy
            o = copy.deepcopy(c["o"])
            o["_cache"] = c
            hook = ON_IMAGE[0]
            if hook is not None:                     # la animación del Modo selección también la enseña
                try:
                    big, _info = read_raw(p)
                    if big is not None:
                        import cv2
                        H, W = big.shape[:2]
                        kk = PREVIEW / max(H, W)
                        img = cv2.resize(big, (max(1, int(W * kk)), max(1, int(H * kk))),
                                         interpolation=cv2.INTER_AREA) if kk < 1 else big
                        hook(p, img, o.get("caras") or [])
                except Exception:  # noqa: BLE001
                    pass
            return o, c.get("cur")
        eng_ = getattr(local, "eng", None)
        if eng_ is None:
            eng_ = local.eng = Engine()
            eng_.clip = clip is not None
            eng_.gemma = gemma is not None
            with lock:
                engines.append(eng_)
        try:
            return eng_.measure_file(p)
        except Exception as e:  # noqa: BLE001  (una foto rara no para el análisis de las demás)
            return {"foto": Path(p).name, "error": f"{type(e).__name__}: {e}"[:120]}, None

    prev: list = []
    sigs: list = []                                  # huella de cada foto (para comparar entre cámaras al final)
    t0 = time.monotonic()
    n_workers = workers(len(paths))
    pool = ThreadPoolExecutor(max_workers=n_workers, thread_name_prefix="seleccion") if n_workers > 1 else None
    try:
        # en orden y con pocas fotos por delante (cada vista previa grande ocupa ≈60 MB en memoria)
        it = iter(paths)
        pend = []
        if pool:
            for p in it:
                pend.append(pool.submit(one, p))
                if len(pend) >= 2 * n_workers:
                    break
        k = 0
        while True:
            if pool:
                if not pend:
                    break
                o, cur = pend.pop(0).result()
                nxt = next(it, None)
                if nxt is not None:
                    pend.append(pool.submit(one, nxt))
            else:
                p = next(it, None)
                if p is None:
                    break
                o, cur = one(p)
            if should_stop():
                raise RuntimeError("Cancelado.")
            rgb = o.pop("_clip", None)
            gim = o.pop("_gemma", None)
            cid = o.pop("_clip_id", None)
            got = o.pop("_cache", None)
            if got is not None:
                from_cache[k] = got
            elif not o.get("error") and cache is not None:
                import copy
                to_cache[k] = {"p": paths[k], "o": copy.deepcopy(o), "cur": cur, "clip": None, "gemma": None}
            if cid is not None:
                clip_ids[k] = cid                    # ya va camino de CLIP (y Gemma) desde la copia
            if clip is not None and rgb is not None:
                clip.add(k, rgb)
            if gemma is not None and gim is not None:
                gemma.add(k, gim)                    # (queda en su cola: no espera)
            k += 1
            link(o, cur, prev, raw_metrics)
            rows.append(o)
            sigs.append(cur)
            _after_one(k, len(paths), t0, log, progress)
    except BaseException:
        for x in (clip, gemma):
            if x is not None:
                x.cancel()
        raise
    finally:
        if pool:
            for f in pend:
                f.cancel()
            pool.shutdown(wait=True)
    if clip is not None:
        try:
            res = clip.finish()
            for k_, cid in clip_ids.items():
                if cid in res:
                    res[k_] = res[cid]
            for i, d in res.items():
                if 0 <= i < len(rows) and not rows[i].get("error"):
                    _set_clip(rows[i], d)
                    if i in to_cache:
                        to_cache[i]["clip"] = d
        except Exception:  # noqa: BLE001  (nunca para la selección)
            pass
    if gemma is not None:
        gemma.clip_cerrado()                         # si no cabía al lado de CLIP, entra ahora
        try:
            if should_stop():
                gemma.cancel()
                raise RuntimeError("Cancelado.")

            def avance(n: int) -> None:
                if should_stop():
                    gemma.cancel()
                progress(1.0)
                if n and n < n_gemma and n % 50 < 8:
                    log(f"Selección IA: Gemma revisó {n} de {n_gemma} fotos")
            res = gemma.finish(avance)
            for k_, cid in clip_ids.items():
                if cid in res:
                    res[k_] = res[cid]
            for i, d in res.items():
                if 0 <= i < len(rows) and not rows[i].get("error") and _set_gemma(rows[i], d) and i in to_cache:
                    to_cache[i]["gemma"] = d
        except RuntimeError:
            raise
        except Exception:  # noqa: BLE001  (nunca para la selección)
            pass
        if should_stop():
            raise RuntimeError("Cancelado.")
    if reused[0]:
        log(f"Selección IA: {reused[0]:,} de {len(paths):,} fotos ya medidas mientras se copiaba la memoria")
    for i, c in from_cache.items():                  # (4.75) lo que dijeron CLIP y Gemma la otra vez
        try:
            if c.get("clip"):
                _set_clip(rows[i], c["clip"])
            if c.get("gemma"):
                _set_gemma(rows[i], c["gemma"])
        except Exception:  # noqa: BLE001
            pass
    if from_cache:
        log(f"Selección IA: {len(from_cache):,} de {len(paths):,} fotos ya analizadas antes (no se miran otra vez)")
    try:
        _clip_redo(rows, paths, log, to_cache, should_stop)
    except Exception:  # noqa: BLE001  (nunca para la selección)
        pass
    if cache is not None:
        try:
            cache.save([(t["p"], t["o"], t["cur"], t["clip"], t["gemma"]) for t in to_cache.values()])
        except Exception:  # noqa: BLE001
            pass
        cache.close()
    if rows and all(r.get("error") for r in rows):
        raise RuntimeError("ninguna foto trae una vista previa que se pueda leer")
    try:
        n = cross_camera(rows, sigs)
        if n:
            log(f"Selección IA: {n} tomas casi iguales entre las dos cámaras")
    except Exception:  # noqa: BLE001  (nunca para la selección)
        pass
    for r in rows:                                   # (6-dic-2026) las repetidas se miden con su propio límite
        r["motor"] = "win"                           # (seleccion.DUP_DIST_WIN)
    return rows


def _cam(name: str) -> str:
    from .seleccion import _camera
    return _camera(Path(name).stem)


def cross_camera(rows: list[dict], sigs: list) -> int:
    """29-nov-2026 (segundo fotógrafo): con DOS cámaras o más, cada foto se compara también con las de la otra cámara
    del mismo instante. Los relojes de las cámaras no suelen ir a la par: primero se mide su diferencia con las tomas
    más parecidas de un lado y otro (mediana; si no hay bastantes, se supone 0). Deja en cada fila «xcam»:
    [[foto de la otra cámara, parecido], …] (en la escala de Vision), solo las parecidas (≤ 0,33)."""
    from .seleccion import BURST_DIST
    import statistics
    cams: dict[str, list[int]] = {}
    for i, r in enumerate(rows):
        if not r.get("error") and "t" in r and i < len(sigs) and sigs[i] is not None:
            cams.setdefault(_cam(r["foto"]), []).append(i)
    if len(cams) < 2:
        return 0
    names = sorted(cams, key=lambda c: -len(cams[c]))
    dist = lambda i, j: _to_vision(*distance(sigs[i], sigs[j]))       # noqa: E731
    pairs = 0
    for a_i, ca in enumerate(names):
        for cb in names[a_i + 1:]:
            A, B = cams[ca], cams[cb]
            tb = sorted(B, key=lambda j: float(rows[j]["t"]))
            # 1) diferencia de reloj: la toma de B más parecida a cada toma de A (muestra de hasta 60)
            off = []
            step = max(1, len(A) // 60)
            for i in A[::step]:
                ta = float(rows[i]["t"])
                near = [j for j in tb if abs(float(rows[j]["t"]) - ta) <= XCAM_SEARCH]
                if not near:
                    continue
                d, j = min((dist(i, j), j) for j in near)
                if d <= 0.25:
                    off.append(float(rows[j]["t"]) - ta)
            delta = statistics.median(off) if len(off) >= 5 else 0.0
            if len(off) >= 5 and statistics.median([abs(x - delta) for x in off]) > 5:
                delta = 0.0                                  # no hay una diferencia clara: se supone la misma hora
            # 2) cada toma de A con las de B del mismo instante
            for i in A:
                ta = float(rows[i]["t"]) + delta
                for j in tb:
                    tj = float(rows[j]["t"])
                    if tj < ta - XCAM_WIN:
                        continue
                    if tj > ta + XCAM_WIN:
                        break
                    d = dist(i, j)
                    if d <= BURST_DIST:
                        rows[i].setdefault("xcam", []).append([rows[j]["foto"], round(d, 4)])
                        rows[j].setdefault("xcam", []).append([rows[i]["foto"], round(d, 4)])
                        pairs += 1
    return pairs


def workers(n_fotos: int) -> int:
    """Cuántas fotos se miden a la vez: la mitad de los núcleos, como mucho 4 (OpenCV ya usa varios por foto y cada
    vista previa grande ocupa memoria). RAWFLOW_IA_HILOS lo fija (1 = de una en una, como antes)."""
    import os
    try:
        n = int(os.environ.get("RAWFLOW_IA_HILOS", "0"))
    except ValueError:
        n = 0
    if n <= 0:
        n = max(1, min(4, (os.cpu_count() or 2) // 2))
    return max(1, min(n, n_fotos))


def _after_one(k: int, total: int, t0: float, log, progress) -> None:
    progress(k / total)
    if k % 25 == 0 or k == total:
        el = time.monotonic() - t0
        log(f"Selección IA: {k} de {total} fotos analizadas"
            + (f"  ·  quedan {int((total - k) * el / k)} s" if k < total else ""))


# ------------------------------------------------------------------------- ¿la misma gente? (uno o dos eventos)
FACE_ID = "face_recognition_sface_2021dec_int8.onnx"
PEOPLE_N = 80            # fotos repartidas a lo largo de cada tramo
PEOPLE_K = 40            # se comparan sus 40 caras más grandes (los protagonistas, no el fondo)
PEOPLE_MIN_W = 80        # px de la cara en la vista de 1600: más pequeñas no se reconocen bien
PEOPLE_MATCH = 0.5       # coseno SFace: «es la misma persona» (estricto: con 0,363 los invitados del fondo se parecían)
PEOPLE_MIN_FACES = 8     # con menos caras claras a un lado, no se opina
_PEOPLE_CACHE: dict[tuple, float | None] = {}


def _group_key(files) -> tuple:
    return (len(files), str(files[0].path), str(files[-1].path)) if files else (0, "", "")


def people_cached(before, after) -> float | None:
    """Lo ya medido por people_overlap (o None): para la ventana, que nunca debe esperar."""
    return _PEOPLE_CACHE.get((_group_key(before), _group_key(after)))


def people_overlap(before, after, should_stop: Callable[[], bool] = lambda: False) -> float | None:
    """Qué parte de las caras principales de un tramo son personas del otro (0..1), o None si no hay caras claras
    suficientes o no se puede medir. Medido (24-nov-2026) en 5 eventos reales: el MISMO evento 28-71 %; eventos
    DISTINTOS 0 % en los 12 pares (BODA 14 NOV: el día de la boda frente al día siguiente 2 %; las dos tandas del
    día siguiente entre sí 60 %)."""
    import numpy as np
    k = (_group_key(before), _group_key(after))
    if k in _PEOPLE_CACHE:
        return _PEOPLE_CACHE[k]
    ok, _ = available()
    d = _models_dir()
    if not ok or not (d / FACE_ID).exists():
        return None
    import threading
    from concurrent.futures.thread import ThreadPoolExecutor   # (3.15: el de «concurrent.futures» llega perezoso)
    local = threading.local()

    def faces(path):
        if should_stop():
            return []
        if getattr(local, "e", None) is None:
            import cv2
            local.e = Engine()
            buf = np.frombuffer((d / FACE_ID).read_bytes(), dtype=np.uint8)        # en memoria (rutas con acentos)
            local.r = cv2.FaceRecognizerSF.create("onnx", buf, np.empty(0, np.uint8))
        e, rec = local.e, local.r
        try:
            big, _ = read_raw(path)
        except Exception:  # noqa: BLE001
            return []
        if big is None:
            return []
        H, W = big.shape[:2]
        s = PREVIEW / max(H, W)
        img = e.cv2.resize(big, (max(1, int(W * s)), max(1, int(H * s))), interpolation=e.cv2.INTER_AREA) if s < 1 else big
        e.det.setInputSize((img.shape[1], img.shape[0]))
        e.det.setScoreThreshold(0.9)
        _, fs = e.det.detect(img)
        out = []
        for f in (fs if fs is not None else []):
            if f[2] >= PEOPLE_MIN_W:
                v = rec.feature(rec.alignCrop(img, f)).ravel().astype(np.float32)
                out.append((float(f[2]), v / (float(np.linalg.norm(v)) + 1e-9)))
        return out

    def side(files):
        n = min(PEOPLE_N, len(files))
        pick = [files[int(i * (len(files) - 1) / max(1, n - 1))] for i in range(n)]
        with ThreadPoolExecutor(max_workers=workers(n), thread_name_prefix="personas") as ex:
            got = [x for lst in ex.map(lambda f: faces(str(f.path)), pick) for x in lst]
        got.sort(key=lambda x: -x[0])
        return np.array([v for _, v in got[:PEOPLE_K]])

    a, b = side(before), side(after)
    if should_stop():
        return None
    if len(a) < PEOPLE_MIN_FACES or len(b) < PEOPLE_MIN_FACES:
        res = None
    else:
        sim = b @ a.T
        res = round(float(((sim.max(axis=1) >= PEOPLE_MATCH).mean() + (sim.max(axis=0) >= PEOPLE_MATCH).mean()) / 2), 3)
    _PEOPLE_CACHE[k] = res
    return res


def rescue(rows: list[dict], req: dict[int, list[list]], path_of: Callable[[str], Path]) -> int:
    """Vuelve a buscar las caras que no se vieron en una toma, cada una en su sitio (zona pequeña y ampliada: ahí sí
    se ven), y las añade; las que no aparecen quedan como «ocultas». Como «rfui caras». Devuelve cuántas encontró."""
    if not req:
        return 0
    import cv2
    eng = Engine()
    n = 0
    for i, boxes in sorted(req.items()):
        big, _ = read_raw(path_of(rows[i]["foto"]))
        if big is None:
            continue
        H, W = big.shape[:2]
        have = rows[i].setdefault("caras", [])
        for b in boxes:
            bx, by, bw, bh = b[0] * W, b[1] * H, b[2] * W, b[3] * H
            x0, y0 = max(0, int(bx - 0.6 * bw)), max(0, int(by - 0.6 * bh))
            x1, y1 = min(W, int(bx + 1.6 * bw)), min(H, int(by + 1.6 * bh))
            if x1 - x0 < 24 or y1 - y0 < 24:
                rows[i].setdefault("ocultas", []).append(b)
                continue
            roi = big[y0:y1, x0:x1]
            k = min(4.0, max(1.0, 480.0 / max(roi.shape[:2])))                 # ampliada: la cara, a buen tamaño
            if k > 1.05:
                roi = cv2.resize(roi, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
            else:
                k = 1.0
            best, bd = None, 1e9
            for (x, y, w, h, er, el, sc) in eng.detect(roi, RESCUE_SCORE):
                fx, fy, fw, fh = x0 + x / k, y0 + y / k, w / k, h / k
                d = math.hypot(fx + fw / 2 - (bx + bw / 2), fy + fh / 2 - (by + bh / 2))
                if d <= 0.6 * bw and 0.5 < fw / max(bw, 1e-6) < 2 and d < bd:
                    bd = d
                    best = ((fx, fy, fw, fh), ((x0 + er[0] / k, y0 + er[1] / k), (x0 + el[0] / k, y0 + el[1] / k)), sc)
            if best is None:
                rows[i].setdefault("ocultas", []).append(b)
                continue
            box, eyes, sc = best
            f = eng.measure(big, box, eyes)
            f.update({"x": box[0] / W, "y": box[1] / H, "w": box[2] / W, "h": box[3] / H, "conf": round(sc, 3),
                      "rescatada": True})
            f["calidad"] = _quality(f)
            cx, cy = f["x"] + f["w"] / 2, f["y"] + f["h"] / 2
            if any(abs(cx - (g["x"] + g["w"] / 2)) < 0.5 * g["w"] and abs(cy - (g["y"] + g["h"] / 2)) < 0.5 * g["h"]
                   for g in have):
                continue                                                        # ya estaba (la zona la vuelve a ver)
            have.append(f)
            n += 1
    return n
