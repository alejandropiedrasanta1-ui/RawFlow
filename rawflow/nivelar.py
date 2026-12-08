"""Editar SIN Imagen AI (8-dic-2026, pedido: «Puedes hacer lo que hace imagen ai. De nivelar las exposiciones de las
tomas» → «Para sustituirlo»). RawFlow pone en cada DNG los ajustes de Camera Raw que pondría Imagen, y Bridge exporta
los JPEG como siempre. Sin internet, sin subir fotos y sin pagar.

Lo que hace Imagen, medido en 4.178 fotos de 8 eventos reales y 5 cámaras (Canon T7 y T7i, Sony A7 III, Nikon Z 6II
y D7500; 4 eventos editados en Bridge, con los ajustes dentro del DNG, y 4 en Lightroom, con los ajustes en el XMP del
JPEG exportado; sus máscaras locales se dejan fuera): su perfil es FIJO (contraste −8,
sombras +39, negros −6, claridad +15, intensidad +5, curva, mezclador de color…) y en cada foto solo cambia
  · la exposición (de −1 a +2 pasos), las altas luces y los blancos → NIVELA las tomas;
  · la temperatura y el matiz (balance de blancos);
  · el recorte, nunca (siempre la foto entera).
RawFlow aprende de esas ediciones: mide la vista previa del DNG (histograma, centro, luces quemadas, color y la piel)
y con eso calcula la exposición, las altas luces y los blancos (modelo lineal en `nivelar_modelo.py`). Error medio en
un evento que no vio al aprender: ≈0,17 pasos de exposición (0,14-0,20 en los 8; sin las medidas de la piel, 0,21).
El balance de blancos (8-dic-2026, «Si» a aprenderlo; «Sigue puliendo»): mezcla del modelo de su cámara, uno general
y uno relativo (ver balance.py): ≈210 K de error en eventos que no vio (antes 517 K); una cámara que no aprendió va con
general + relativo y el perfil de Adobe que usaría Imagen (el «v2» si Camera Raw lo tiene para esa cámara).

Todo en Python puro (sin numpy ni OpenCV): igual en Windows y en Mac. ≈0,1 s por foto."""
from __future__ import annotations

import math
import mmap
import os
import struct
from pathlib import Path
from typing import Callable, Dict, List, Optional

VERSION = "3"                                # 3: 45 medidas (con la piel), 8 eventos (8-dic-2026)
SIDE = 256                                   # la vista previa se mide a 256 px de lado largo
VARIABLE = ("Exposure2012", "Highlights2012", "Whites2012")      # lo que se calcula foto a foto
MARK = "rawflow:Nivelado"                    # así se sabe que los ajustes del DNG los puso RawFlow (no Imagen)

_LIN = [(v / 255 / 12.92) if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in range(256)]
_YR = [0.2126 * v for v in _LIN]
_YG = [0.7152 * v for v in _LIN]
_YB = [0.0722 * v for v in _LIN]
# piel (8-dic-2026, «Sigue puliendo»): Y, Cr y Cb de 8 bits (BT.601, como OpenCV); el 128 va en las tablas del rojo
_PY = ([0.299 * v for v in range(256)], [0.587 * v for v in range(256)], [0.114 * v for v in range(256)])
_PCR = ([0.5 * v + 128 for v in range(256)], [-0.418688 * v for v in range(256)], [-0.081312 * v for v in range(256)])
_PCB = ([-0.168736 * v + 128 for v in range(256)], [-0.331264 * v for v in range(256)], [0.5 * v for v in range(256)])
SKIN = (145.0, 165.0, 90.0, 125.0)           # Cr y Cb de la piel (elegidos midiendo; ver features)


# ------------------------------------------------------------------------------------------------ vista previa
def _preview_bytes(path: Path) -> Optional[bytes]:
    """La vista previa JPEG más grande que lleva dentro el DNG (o el JPEG entero)."""
    from . import seleccion_win as sw
    try:
        with open(path, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as m:
            if bytes(m[0:2]) == b"\xff\xd8":
                return bytes(m)
            t = sw._tiff(m)
            cands = list(t["jpegs"]) if t else []
            cands = [(o, ln) for o, ln in cands if 0 < o < len(m) - 4 and bytes(m[o:o + 2]) == b"\xff\xd8"]
            if not cands:
                cands = sw._scan_jpegs(m)
            if not cands:
                return None
            o, ln = max(cands, key=lambda c: c[1])
            return bytes(m[o:o + min(ln, len(m) - o)])
    except (OSError, ValueError):
        return None


def _pixels(data: bytes):
    """(ancho, alto, bytes BGRA) de la vista previa reducida a SIDE px de lado largo."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize
    from PySide6.QtGui import QImage, QImageReader
    ba = QByteArray(data)
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.ReadOnly)
    r = QImageReader(buf, b"jpg")
    r.setAutoTransform(False)
    sz = r.size()
    if sz.isValid() and max(sz.width(), sz.height()) > SIDE:
        k = SIDE / max(sz.width(), sz.height())
        r.setScaledSize(QSize(max(1, round(sz.width() * k)), max(1, round(sz.height() * k))))
    img = r.read()
    buf.close()
    if img.isNull():
        return None
    if max(img.width(), img.height()) != SIDE and max(img.width(), img.height()) > SIDE:
        from PySide6.QtCore import Qt
        img = img.scaled(SIDE, SIDE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    img = img.convertToFormat(QImage.Format.Format_RGB32)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    raw = bytes(img.constBits())[:bpl * h]
    if bpl != w * 4:
        raw = b"".join(raw[y * bpl:y * bpl + w * 4] for y in range(h))
    return w, h, raw


def features(path) -> Optional[List[float]]:
    """Las medidas de una foto, o None si no trae vista previa: 29 de brillo (para exposición, altas luces y
    blancos), 9 de color (8-dic-2026, para el balance de blancos: rojo/verde y azul/verde de toda la foto, de los
    medios tonos, de las luces y de lo casi gris, y cuánto casi gris hay) y 7 de la piel (8-dic-2026, «Sigue puliendo»:
    cuánta hay, su brillo medio, mediano, alto y hacia el centro, y su color). Imagen expone para las personas: con la
    piel, el error de exposición en eventos que no vio baja de 0,21 a 0,17 pasos (y en las fotos muy oscuras o muy
    claras, de 0,35 a 0,29); la máscara (Cr 145-165, Cb 90-125) es la mejor de 30 probadas."""
    data = _preview_bytes(Path(path))
    if not data:
        return None
    px = _pixels(data)
    if px is None:
        return None
    w, h, raw = px
    if w < 16 or h < 16:
        return None
    wx = [math.exp(-((x - w / 2) / (w * 0.3)) ** 2) for x in range(w)]
    wy = [math.exp(-((y - h / 2) / (h * 0.3)) ** 2) for y in range(h)]
    px2 = [math.exp(-((x - w / 2) / (w / 3)) ** 2) for x in range(w)]          # piel: centro algo más arriba
    py2 = [math.exp(-((y - h * 0.45) / (h / 3)) ** 2) for y in range(h)]
    py_r, py_g, py_b = _PY
    cr_r, cr_g, cr_b = _PCR
    cb_r, cb_g, cb_b = _PCB
    cr_lo, cr_hi, cb_lo, cb_hi = SKIN
    skin: List[float] = []
    s_y8 = sk_w = sk_wy = sk_cr = sk_cb = 0.0
    lgs: List[float] = []
    hist = [0] * 16
    s_lg = s_y = cw = cws = 0.0
    hi = lo = 0
    log2 = math.log2
    ys: List[float] = []
    i = 0
    for y in range(h):
        wyy = wy[y]
        pyy = py2[y]
        for x in range(w):
            b, g, r = raw[i], raw[i + 1], raw[i + 2]
            i += 4
            y8 = py_r[r] + py_g[g] + py_b[b]
            s_y8 += y8
            if 30 < y8 < 250:
                cr = cr_r[r] + cr_g[g] + cr_b[b]
                if cr_lo < cr < cr_hi:
                    cb = cb_r[r] + cb_g[g] + cb_b[b]
                    if cb_lo < cb < cb_hi:
                        skin.append(y8)
                        sw_ = px2[x] * pyy
                        sk_w += sw_
                        sk_wy += sw_ * y8
                        sk_cr += cr
                        sk_cb += cb
            yy = _YR[r] + _YG[g] + _YB[b]
            ys.append(yy)
            lg = log2(yy + 1e-4)
            lgs.append(lg)
            s_lg += lg
            s_y += yy
            ww = wx[x] * wyy
            cw += lg * ww
            cws += ww
            k = int((min(max(lg, -10.0), 0.0) + 10.0) * 1.6)
            hist[min(k, 15)] += 1
            mx = r if r > g else g
            mx = mx if mx > b else b
            mn = r if r < g else g
            mn = mn if mn < b else b
            hi += mx >= 250
            lo += mn <= 5
    n = len(lgs)
    lgs.sort()

    def pct(q):
        pos = (n - 1) * q / 100
        a = int(pos)
        f = pos - a
        return lgs[a] if a + 1 >= n else lgs[a] * (1 - f) + lgs[a + 1] * f
    bright = ([s_lg / n, log2(s_y / n + 1e-9), cw / cws] + [pct(q) for q in (1, 5, 25, 50, 75, 95, 99, 99.9)]
              + [c / n for c in hist] + [hi / n, lo / n])
    # color: sumas de R, G, B lineales de cada grupo de píxeles
    t25, t75, t90 = (2 ** pct(q) - 1e-4 for q in (25, 75, 90))
    groups = [[0.0, 0.0, 0.0, 0] for _ in range(4)]          # toda · medios tonos · luces (sin quemar) · casi gris
    L = _LIN
    i = 0
    for k in range(n):
        b8, g8, r8 = raw[i], raw[i + 1], raw[i + 2]
        i += 4
        r, g, b = L[r8], L[g8], L[b8]
        yy = ys[k]
        burnt = r8 >= 250 or g8 >= 250 or b8 >= 250
        mx = r if r > g else g
        mx = mx if mx > b else b
        mn = r if r < g else g
        mn = mn if mn < b else b
        for gi, inside in ((0, True), (1, t25 <= yy <= t75), (2, yy >= t90 and not burnt),
                           (3, mx > 0.02 and (mx - mn) < 0.25 * mx and not burnt)):
            if inside:
                s = groups[gi]
                s[0] += r
                s[1] += g
                s[2] += b
                s[3] += 1
    color: List[float] = []
    for s in groups:
        if s[3] < 20 or s[1] <= 0:
            s = groups[0]
        color += [log2(max(s[0], 1e-6) / max(s[1], 1e-6)), log2(max(s[2], 1e-6) / max(s[1], 1e-6))]
    ns = len(skin)
    if ns > 20:
        skin.sort()
        sk = [ns / n, sum(skin) / ns / 255, skin[ns // 2] / 255, skin[min(ns - 1, int(0.9 * (ns - 1) + 0.5))] / 255,
              sk_wy / max(sk_w, 1e-6) / 255, (sk_cr / ns - 155) / 10, (sk_cb / ns - 107.5) / 10]
    else:                                                      # sin piel: el brillo de toda la foto, color neutro
        g8 = s_y8 / n / 255
        sk = [ns / n, g8, g8, g8, g8, 0.0, 0.0]
    return bright + color + [groups[3][3] / n] + sk


# ------------------------------------------------------------------------------------------------ cálculo
def _model() -> Optional[dict]:
    try:
        from . import nivelar_modelo
        return nivelar_modelo.MODEL
    except ImportError:
        return None


def predict(f: List[float], model: Optional[dict] = None) -> Dict[str, float]:
    """Ajustes de esa foto: {"Exposure2012": 0.42, "Highlights2012": -9, "Whites2012": 19}."""
    m = model or _model()
    out: Dict[str, float] = {}
    if not m:
        return out
    z = [(v - mu) / (sd or 1.0) for v, mu, sd in zip(f[:len(m["mean"])], m["mean"], m["scale"])]
    for k, t in m["targets"].items():
        v = t["b"] + sum(c * x for c, x in zip(t["coef"], z))
        v = min(t["hi"], max(t["lo"], v))
        out[k] = round(v, 2) if t.get("dec") else float(round(v))
    return out


# ------------------------------------------------------------------------------------------------ XMP
def _fmt(v: float, dec: bool) -> str:
    return f"{v:.2f}" if dec else str(int(round(v)))         # (como los escribe Imagen: «0.22», «-15»)


def build_xmp(values: Dict[str, float], model: Optional[dict] = None) -> bytes:
    """El paquete XMP de Camera Raw: el perfil fijo aprendido de Imagen + los ajustes de esta foto."""
    m = model or _model() or {}
    attrs = dict(m.get("profile", {}))
    for k, v in values.items():
        attrs[k] = v if isinstance(v, str) else _fmt(v, k == "Exposure2012")   # (CameraProfile: texto)
    attrs["WhiteBalance"] = "Custom" if "Temperature" in values else "As Shot"   # (8-dic-2026) el de Imagen, si se sabe
    attrs["HasSettings"] = "True"
    attrs["AlreadyApplied"] = "False"
    lines = [f'   crs:{k}="{v}"' for k, v in attrs.items()]
    curves = []
    for name, pts in m.get("curves", {}).items():
        lis = "".join(f"\n      <rdf:li>{p}</rdf:li>" for p in pts)
        curves.append(f"   <crs:{name}>\n    <rdf:Seq>{lis}\n    </rdf:Seq>\n   </crs:{name}>")
    body = ("<?xpacket begin=\"﻿\" id=\"W5M0MpCehiHzreSzNTczkc9d\"?>\n"
            "<x:xmpmeta xmlns:x=\"adobe:ns:meta/\" x:xmptk=\"RawFlow\">\n"
            " <rdf:RDF xmlns:rdf=\"http://www.w3.org/1999/02/22-rdf-syntax-ns#\">\n"
            "  <rdf:Description rdf:about=\"\"\n"
            "    xmlns:xmp=\"http://ns.adobe.com/xap/1.0/\"\n"
            "    xmlns:crs=\"http://ns.adobe.com/camera-raw-settings/1.0/\"\n"
            "    xmlns:rawflow=\"https://rawflow.app/ns/1.0/\"\n"
            f"   {MARK}=\"{VERSION}\"\n"
            "   xmp:Rating=\"0\"\n" + "\n".join(lines) + ">\n" + "\n".join(curves) + "\n"
            "  </rdf:Description>\n </rdf:RDF>\n</x:xmpmeta>\n" + (" " * 99 + "\n") * 10 + "<?xpacket end=\"w\"?>")
    return body.encode("utf-8")


_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}


def write_xmp(path, xmp: bytes) -> None:
    """Pone `xmp` como XMP del DNG (etiqueta 700 del primer IFD), donde lo leen Camera Raw y Bridge. No reescribe la
    foto: el XMP nuevo va al final del archivo y solo se cambia a dónde apunta la etiqueta (o el IFD, si no la
    tenía). Si algo falla a medias, el DNG sigue como estaba."""
    p = Path(path)
    with open(p, "r+b") as f:
        head = f.read(8)
        if head[:2] not in (b"II", b"MM"):
            raise ValueError(f"{p.name}: no es un DNG/TIFF")
        e = "<" if head[:2] == b"II" else ">"
        if struct.unpack(e + "H", head[2:4])[0] != 42:
            raise ValueError(f"{p.name}: TIFF no clásico")
        ifd = struct.unpack(e + "I", head[4:8])[0]
        f.seek(ifd)
        n = struct.unpack(e + "H", f.read(2))[0]
        ents = [f.read(12) for _ in range(n)]
        nxt = f.read(4)
        f.seek(0, os.SEEK_END)
        end = f.tell()
        if end % 2:
            f.write(b"\0")
            end += 1
        f.write(xmp)                                  # 1) el XMP nuevo, al final
        if len(xmp) % 2:
            f.write(b"\0")
        f.flush()
        new = struct.pack(e + "HHII", 700, 7, len(xmp), end)
        idx = next((k for k, x in enumerate(ents) if struct.unpack(e + "H", x[:2])[0] == 700), None)
        if idx is not None:                           # 2a) la etiqueta ya estaba: apunta al nuevo
            f.seek(ifd + 2 + 12 * idx)
            f.write(new)
        else:                                         # 2b) no estaba: el IFD entero, con ella, al final
            ents.append(new)
            ents.sort(key=lambda x: struct.unpack(e + "H", x[:2])[0])
            f.seek(0, os.SEEK_END)
            pos = f.tell()
            if pos % 2:
                f.write(b"\0")
                pos += 1
            f.write(struct.pack(e + "H", len(ents)) + b"".join(ents) + nxt)
            f.flush()
            f.seek(4)
            f.write(struct.pack(e + "I", pos))
        f.flush()
        os.fsync(f.fileno())


def is_leveled(path) -> bool:
    """¿Ya le puso RawFlow sus ajustes a este DNG?"""
    from . import core
    blocks = core._xmp_blocks(Path(path))
    return bool(blocks) and any(MARK.encode() in b for b in blocks)


def edit_files(paths, log: Callable[[str], None] = print, progress: Callable[[float], None] = lambda f: None,
               should_stop: Callable[[], bool] = lambda: False) -> int:
    """Pone sus ajustes en cada DNG de `paths`. Devuelve cuántos editó. Una foto sin vista previa que medir lleva
    igual el perfil (con exposición 0): así sigue como las demás y no se queda fuera."""
    model = _model()
    if not model:
        raise RuntimeError("Falta el modelo para editar sin Imagen (rawflow/nivelar_modelo.py).")
    from . import balance                             # (8-dic-2026) y el balance de blancos que pondría Imagen
    todo = [Path(q) for q in paths]
    done = 0
    for i, q in enumerate(todo):
        if should_stop():
            break
        try:                                          # (8-dic-2026, «haz más pruebas para prevenir errores») una vista
            f = features(q)                           # previa rara no para el evento: esa foto va sin medir
        except Exception as e:  # noqa: BLE001
            log(f"   {q.name}: no pude medir su vista previa ({type(e).__name__}): va con la exposición tal cual.")
            f = None
        if f is None:
            if q.exists():
                log(f"   {q.name}: sin vista previa que medir: lleva el perfil con la exposición tal cual.")
            v = {"Exposure2012": 0.0}
        else:
            v = predict(f, model)
            try:
                v.update(balance.predict(f, balance.dng_tags(q), model.get("wb")))
            except Exception as e:  # noqa: BLE001         # sin poder leer su color: el balance de la cámara
                log(f"   {q.name}: no pude leer su color ({type(e).__name__}): balance de la cámara.")
        _write_retry(q, build_xmp(v, model))
        done += 1
        progress((i + 1) / len(todo))
    return done


def _write_retry(q: Path, xmp: bytes, tries: int = 5, wait: float = 1.0) -> None:
    """write_xmp con paciencia: en Windows un DNG puede estar abierto un momento (antivirus, Bridge, OneDrive…). Si
    sigue sin poderse, un error que dice qué foto y por qué (no un «PermissionError» suelto)."""
    import time
    for k in range(tries):
        try:
            write_xmp(q, xmp)
            return
        except PermissionError as e:
            if k == tries - 1:
                raise RuntimeError(f"No puedo escribir los ajustes en «{q.name}»: otro programa lo tiene abierto "
                                   f"o es de solo lectura ({e.strerror or e}).") from e
            time.sleep(wait)
        except FileNotFoundError as e:
            raise RuntimeError(f"«{q.name}» ya no está en la carpeta de los DNG.") from e
        except (ValueError, struct.error, OSError) as e:
            raise RuntimeError(f"«{q.name}» está dañado y no se le pueden poner los ajustes ({e}). Bórralo y pulsa "
                               "Reintentar: DxO lo vuelve a hacer.") from e


def edit_dir(dng_dir, log: Callable[[str], None] = print, progress: Callable[[float], None] = lambda f: None,
             should_stop: Callable[[], bool] = lambda: False) -> int:
    """Lo mismo con todos los DNG de una carpeta que aún no traen ediciones (de Imagen o de RawFlow)."""
    from . import core
    return edit_files(core.without_imagen(q for q in sorted(Path(dng_dir).glob("*")) if q.suffix.lower() == ".dng"),
                      log, progress, should_stop)
