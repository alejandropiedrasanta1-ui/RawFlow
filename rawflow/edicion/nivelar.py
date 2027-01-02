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
from rawflow import RAIZ

import math
import mmap
import os
import struct
import sys
from pathlib import Path
from collections.abc import Callable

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
def _preview_bytes(path: Path) -> bytes | None:
    """La vista previa JPEG más grande que lleva dentro el DNG (o el JPEG entero)."""
    from rawflow import core
    from rawflow import seleccion_win as sw
    try:
        with open(path, "rb", opener=core.sin_estorbar) as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as m:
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


def features(path) -> list[float] | None:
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
    try:                                     # (14-dic-2026) con numpy (Windows): las mismas cuentas, ~10 veces más rápido
        return _measure_np(w, h, raw)
    except ImportError:                      # (el Mac va sin numpy: en Python puro, como siempre)
        pass
    return _measure(w, h, raw)


def _measure(w: int, h: int, raw: bytes) -> list[float]:
    """Las medidas de `features` sobre los píxeles BGRA, en Python puro (≈70 ms por foto)."""
    wx = [math.exp(-((x - w / 2) / (w * 0.3)) ** 2) for x in range(w)]
    wy = [math.exp(-((y - h / 2) / (h * 0.3)) ** 2) for y in range(h)]
    px2 = [math.exp(-((x - w / 2) / (w / 3)) ** 2) for x in range(w)]          # piel: centro algo más arriba
    py2 = [math.exp(-((y - h * 0.45) / (h / 3)) ** 2) for y in range(h)]
    py_r, py_g, py_b = _PY
    cr_r, cr_g, cr_b = _PCR
    cb_r, cb_g, cb_b = _PCB
    cr_lo, cr_hi, cb_lo, cb_hi = SKIN
    skin: list[float] = []
    s_y8 = sk_w = sk_wy = sk_cr = sk_cb = 0.0
    lgs: list[float] = []
    hist = [0] * 16
    s_lg = s_y = cw = cws = 0.0
    hi = lo = 0
    log2 = math.log2
    ys: list[float] = []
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
    color: list[float] = []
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


_NP_TABLES: list = []


def _measure_np(w: int, h: int, raw: bytes) -> list[float]:
    """(14-dic-2026, «sigue puliendo») `_measure` con numpy: toda la vista previa de una vez en vez de píxel a píxel.
    Mismas tablas, mismos umbrales y mismo orden de cada suma por píxel: las medidas coinciden con las de Python puro
    (comprobado en 1.776 fotos de 5 bodas: los ajustes que salen, iguales). ≈79 → ≈10 ms por foto."""
    import numpy as np
    if not _NP_TABLES:
        _NP_TABLES.extend(np.array(t, np.float64) for t in (*_PY, *_PCR, *_PCB, _YR, _YG, _YB, _LIN))
    py_r, py_g, py_b, cr_r, cr_g, cr_b, cb_r, cb_g, cb_b, yr, yg, yb, lin = _NP_TABLES
    a = np.frombuffer(raw, np.uint8, w * h * 4).reshape(h, w, 4)
    b8, g8, r8 = a[..., 0], a[..., 1], a[..., 2]
    xs, ys_ = np.arange(w, dtype=np.float64), np.arange(h, dtype=np.float64)
    wx = np.exp(-((xs - w / 2) / (w * 0.3)) ** 2)
    wy = np.exp(-((ys_ - h / 2) / (h * 0.3)) ** 2)
    px2 = np.exp(-((xs - w / 2) / (w / 3)) ** 2)
    py2 = np.exp(-((ys_ - h * 0.45) / (h / 3)) ** 2)
    cr_lo, cr_hi, cb_lo, cb_hi = SKIN
    y8 = py_r[r8] + py_g[g8] + py_b[b8]
    cr = cr_r[r8] + cr_g[g8] + cr_b[b8]
    cb = cb_r[r8] + cb_g[g8] + cb_b[b8]
    sm = (y8 > 30) & (y8 < 250) & (cr > cr_lo) & (cr < cr_hi) & (cb > cb_lo) & (cb < cb_hi)
    sw_ = (py2[:, None] * px2[None, :])[sm]
    skin = y8[sm]
    yy = yr[r8] + yg[g8] + yb[b8]
    lg = np.log2(yy + 1e-4)
    n = w * h
    lgs = np.sort(lg, axis=None)

    def pct(q):
        pos = (n - 1) * q / 100
        i = int(pos)
        f = pos - i
        return float(lgs[i]) if i + 1 >= n else float(lgs[i] * (1 - f) + lgs[i + 1] * f)
    ww = wx[None, :] * wy[:, None]
    k = np.minimum(((np.minimum(np.maximum(lg, -10.0), 0.0) + 10.0) * 1.6).astype(np.int64), 15)
    hist = np.bincount(k.ravel(), minlength=16)
    mx8 = np.maximum(np.maximum(r8, g8), b8)
    mn8 = np.minimum(np.minimum(r8, g8), b8)
    bright = ([float(lg.sum()) / n, math.log2(float(yy.sum()) / n + 1e-9), float((lg * ww).sum()) / float(ww.sum())]
              + [pct(q) for q in (1, 5, 25, 50, 75, 95, 99, 99.9)] + [float(c) / n for c in hist]
              + [int((mx8 >= 250).sum()) / n, int((mn8 <= 5).sum()) / n])
    t25, t75, t90 = (2 ** pct(q) - 1e-4 for q in (25, 75, 90))
    r, g, b = lin[r8], lin[g8], lin[b8]
    burnt = mx8 >= 250
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    masks = (None, (yy >= t25) & (yy <= t75), (yy >= t90) & ~burnt, (mx > 0.02) & ((mx - mn) < 0.25 * mx) & ~burnt)
    groups = []
    for m in masks:
        if m is None:
            groups.append([float(r.sum()), float(g.sum()), float(b.sum()), n])
        else:
            groups.append([float(r[m].sum()), float(g[m].sum()), float(b[m].sum()), int(m.sum())])
    color: list[float] = []
    for s in groups:
        if s[3] < 20 or s[1] <= 0:
            s = groups[0]
        color += [math.log2(max(s[0], 1e-6) / max(s[1], 1e-6)), math.log2(max(s[2], 1e-6) / max(s[1], 1e-6))]
    ns = int(skin.size)
    if ns > 20:
        sk_sorted = np.sort(skin)
        sk_w = float(sw_.sum())
        sk = [ns / n, float(skin.sum()) / ns / 255, float(sk_sorted[ns // 2]) / 255,
              float(sk_sorted[min(ns - 1, int(0.9 * (ns - 1) + 0.5))]) / 255,
              float((sw_ * skin).sum()) / max(sk_w, 1e-6) / 255, (float(cr[sm].sum()) / ns - 155) / 10,
              (float(cb[sm].sum()) / ns - 107.5) / 10]
    else:
        g_ = float(y8.sum()) / n / 255
        sk = [ns / n, g_, g_, g_, g_, 0.0, 0.0]
    return bright + color + [groups[3][3] / n] + sk


# ------------------------------------------------------------------------------------------------ cálculo
def _model() -> dict | None:
    try:
        from rawflow import nivelar_modelo
        return nivelar_modelo.MODEL
    except ImportError:
        return None


def predict(f: list[float], model: dict | None = None) -> dict[str, float]:
    """Ajustes de esa foto: {"Exposure2012": 0.42, "Highlights2012": -9, "Whites2012": 19}."""
    m = model or _model()
    out: dict[str, float] = {}
    if not m:
        return out
    z = [(v - mu) / (sd or 1.0) for v, mu, sd in zip(f[:len(m["mean"])], m["mean"], m["scale"])]
    for k, t in m["targets"].items():
        v = t["b"] + sum(c * x for c, x in zip(t["coef"], z))
        v = min(t["hi"], max(t["lo"], v))
        out[k] = round(v, 2) if t.get("dec") else float(round(v))
    return out


# ------------------------------------------------------------------------------------------------ con DINOv2
# (17-dic-2026, «Más precisión» → «Sí, sigue con el nivelado») Con la IA local de RawFlow (DINOv2 small, el mismo que
# usa la Selección para las repetidas) el nivelado mira también QUÉ hay en la foto: 52 medidas más de la vista previa y
# la huella de DINOv2. Dejando fuera cada uno de 7 eventos: exposición 0,167 → 0,143 pasos, altas luces 3,0 → 2,4,
# blancos 1,95 → 1,68. Sin la IA local (o si DINOv2 no contesta) va el modelo de siempre (nivelar_modelo.py).
DINO_LOTE = 300                              # fotos por tanda (la tanda viaja a la IA local en un archivo temporal)
DINO_SCRIPT = "nivelar_dino_run.py"


def _model_dino() -> dict | None:
    try:
        from rawflow import nivelar_modelo_dino
        return nivelar_modelo_dino.MODEL
    except ImportError:
        return None


def _rgb(path):
    """La vista previa de 256 px en RGB (numpy, alto × ancho × 3), o None."""
    import numpy as np
    data = _preview_bytes(Path(path))
    px = _pixels(data) if data else None
    if px is None or px[0] < 16 or px[1] < 16:
        return None
    w, h, raw = px
    return np.frombuffer(raw, np.uint8, w * h * 4).reshape(h, w, 4)[..., 2::-1].copy()


_PIX_LIN: list = []


def pix_features(rgb) -> list[float]:
    """52 medidas más de la vista previa RGB: histograma del brillo en 24 tramos (log2 de la luminancia lineal, de −12
    a 0), su media en una rejilla 4 × 4, 6 percentiles del centro, lo quemado / casi quemado / negro / el centro muy
    claro, si es vertical y la saturación media. (Las mismas cuentas con las que se aprendió nivelar_modelo_dino.py.)"""
    import numpy as np
    if not _PIX_LIN:
        lin = ((np.arange(256) / 255 + 0.055) / 1.055) ** 2.4
        lin[:11] = np.arange(11) / 255 / 12.92
        _PIX_LIN.append(lin)
    a = rgb
    Y = _PIX_LIN[0][a] @ np.array([0.2126, 0.7152, 0.0722])
    lg = np.log2(Y + 1e-4)
    h, w = Y.shape
    hist = np.histogram(np.clip(lg, -12, 0), bins=24, range=(-12, 0))[0] / Y.size
    grid = [lg[gy * h // 4:(gy + 1) * h // 4, gx * w // 4:(gx + 1) * w // 4].mean() for gy in range(4) for gx in range(4)]
    cen = lg[h // 4:3 * h // 4, w // 4:3 * w // 4]
    cp = list(np.percentile(cen, [5, 25, 50, 75, 95, 99]))
    mx = a.max(axis=2)
    clip = [(mx >= 250).mean(), (mx >= 240).mean(), (a.min(axis=2) <= 3).mean(), (cen > np.log2(0.9)).mean()]
    sat = ((a.max(2).astype(float) - a.min(2)) / (a.max(2) + 1.0)).mean()
    return [float(v) for v in list(hist) + grid + cp + clip + [1.0 if h > w else 0.0, sat]]


# (21-dic-2026) Por qué no se usó DINOv2 (para el registro): «raro» si debería estar y no se pudo preparar
DINO_WHY: dict[str, str] = {"tipo": "", "motivo": ""}


def _dino_why(tipo: str, motivo: str) -> None:
    DINO_WHY["tipo"], DINO_WHY["motivo"] = tipo, " ".join(str(motivo).split())[:180]


def _dino_paths():
    """(python de la IA local, carpeta de DINOv2, script) o None si falta algo (RAWFLOW_NIVELAR_DINO=0 lo apaga)."""
    _dino_why("", "")
    if os.environ.get("RAWFLOW_NIVELAR_DINO") == "0" or not _model_dino():
        _dino_why("sin", "apagada o sin su modelo")
        return None
    try:
        import numpy  # noqa: F401
        import cv2  # noqa: F401
        from rawflow import clip_win
        py, dino = clip_win._python(), clip_win._dino()
        script = RAIZ / DINO_SCRIPT
        if not script.is_file() and sys.platform == "darwin":
            from rawflow import ia_mac
            script = ia_mac.script(DINO_SCRIPT)
    except Exception as e:  # noqa: BLE001
        _dino_why("raro", f"{type(e).__name__}: {e}")
        return None
    if not py or not dino:
        _dino_why("sin", "la IA local no está instalada" if not py else "falta DINOv2 en la IA local")
    elif not script or not Path(script).is_file():
        _dino_why("raro", f"falta {DINO_SCRIPT}")
    else:
        return (py, dino, script)
    return None


def dino_prints(rgbs, should_stop: Callable[[], bool] = lambda: False):
    """Huellas DINOv2 (N × 384) de las vistas previas RGB, con la IA local; None si no se pudo (sin IA local, se cayó,
    tardó demasiado o se canceló)."""
    import subprocess
    import shutil
    import tempfile
    import time
    import numpy as np
    import cv2
    paths = _dino_paths()
    if not paths or not len(rgbs):
        return None
    py, dino, script = paths
    hs, vs, ih, iv = [], [], [], []
    for i, a in enumerate(rgbs):
        vert = a.shape[0] > a.shape[1]
        im = cv2.resize(a, (224, 336) if vert else (336, 224), interpolation=cv2.INTER_CUBIC)
        (vs if vert else hs).append(im)
        (iv if vert else ih).append(i)
    tmp = Path(tempfile.mkdtemp(prefix="rawflow-nivelar-"))
    errf = None
    try:
        ent, sal = tmp / "fotos.npz", tmp / "huellas.npy"
        errf = open(tmp / "error.txt", "wb")       # (21-dic-2026) su error, para el registro (antes se tiraba)
        np.savez(ent, h=np.array(hs, np.uint8).reshape(-1, 224, 336, 3), v=np.array(vs, np.uint8).reshape(-1, 336, 224, 3),
                 ih=np.array(ih, np.int64), iv=np.array(iv, np.int64))
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
        from rawflow import carpeta
        env = dict(carpeta.entorno(), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", PYTHONIOENCODING="utf-8")
        p = subprocess.Popen([py, "-u", str(script), "--dino", dino, "--entrada", str(ent), "--salida", str(sal)]
                             + (["--cpu"] if os.environ.get("RAWFLOW_IA_CPU") == "1" else []),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=errf, env=env,
                             creationflags=flags)
        lim = 300 + 0.5 * len(rgbs)
        fin = time.monotonic() + lim
        while p.poll() is None:
            if should_stop() or time.monotonic() > fin:
                if not should_stop():
                    _dino_why("fallo", f"se pasó de {lim:.0f} s")
                p.kill()
                try:                                # (que suelte sus archivos antes de borrar la carpeta temporal)
                    p.wait(10)
                except Exception:  # noqa: BLE001
                    pass
                return None
            time.sleep(0.2)
        if p.returncode != 0 or not sal.is_file():
            errf.close()
            from rawflow.etiquetas import _err_tail
            _dino_why("fallo", _err_tail(tmp / "error.txt") or f"salió con el código {p.returncode}")
            return None
        e = np.load(sal).astype(np.float64)
        if e.shape != (len(rgbs), 384) or not np.isfinite(e).all():
            _dino_why("fallo", f"huellas raras ({e.shape})")
            return None
        e /= np.maximum(np.linalg.norm(e, axis=1, keepdims=True), 1e-12)
        return e.astype(np.float16).astype(np.float64)          # (como se aprendió: la huella en float16)
    except Exception as e:  # noqa: BLE001
        _dino_why("fallo", f"{type(e).__name__}: {e}")
        return None
    finally:
        if errf is not None:
            errf.close()
        shutil.rmtree(tmp, ignore_errors=True)


def predict_dino(f: list[float], pix: list[float], emb, md: dict | None = None,
                 model: dict | None = None) -> dict[str, float]:
    """Lo de `predict`, con el modelo de DINOv2: las 45 medidas, las 52 de `pix_features` y la huella."""
    import numpy as np
    md, m = md or _model_dino(), model or _model()
    x = np.concatenate([np.asarray(f[:45], float), np.asarray(pix, float), np.asarray(emb, float)])
    z = (x - np.asarray(md["mean"])) / np.where(np.asarray(md["scale"]) == 0, 1.0, md["scale"])
    out: dict[str, float] = {}
    for k, t in md["targets"].items():
        lim = m["targets"][k]
        v = min(lim["hi"], max(lim["lo"], t["b"] + float(np.dot(t["coef"], z))))
        out[k] = round(v, 2) if lim.get("dec") else float(round(v))
    return out


# ------------------------------------------------------------------------------------------------ XMP
def _fmt(v: float, dec: bool) -> str:
    return f"{v:.2f}" if dec else str(int(round(v)))         # (como los escribe Imagen: «0.22», «-15»)


def build_xmp(values: dict[str, float], model: dict | None = None) -> bytes:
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
    from rawflow import core
    blocks = core._xmp_blocks(Path(path))
    return bool(blocks) and any(MARK.encode() in b for b in blocks)


# ------------------------------------------------------------------------------------------------ igualado
# (18-dic-2026, el usuario: «toda la nivelación debe coincidir para que todas las fotos mantengan la exposición igual»)
# Imagen nivela cada foto SOLA: en fotos casi iguales de la misma escena (DINOv2 ≥ 0,92, ≤ 15 s) deja de media 0,18
# pasos de diferencia de luz entre ellas, y hasta 2 pasos (en «6 diciembre», la 709 con flash y la 710 sin él, o
# 697-698 frente a 699). RawFlow, aprendido de Imagen, igual. Igualado: cada foto se acerca a sus vecinas (la mediana
# de las diferencias de luz tras nivelar): a la mitad del camino con las casi iguales, y un 15 % con las de su escena
# (DINOv2 ≥ 0,80, ≤ 2 min). La luz que se compara: la de la PIEL si las dos fotos tienen piel (≥ 3 % de la foto; Imagen
# expone para las personas) y su diferencia no se aleja más de 1 paso de la de toda la foto; si no, la de toda la foto.
# Con toda la foto siempre, la 652 y la 657 (mucho vestido blanco) salían con la cara apagada; con la piel sin ese
# acuerdo, la madera naranja de la 001-002 y las luces de colores de la 799-800 contaban como piel y las movían ~1 paso
# al revés. Y nunca más de 0,5 pasos por foto. 5 eventos, 2.449 fotos (diferencia media de luz entre fotos, en pasos):
#                         casi iguales: foto · piel     misma escena: foto · piel     frente a Imagen   movidas > 0,6
#   Imagen                        0,180 · 0,193                 0,324 · 0,324               —
#   RawFlow sin igualar           0,180 · 0,192                 0,308 · 0,326             0,103
#   igualado (toda la foto)       0,068 · 0,210                 0,243 · 0,325             0,117
#   igualado (piel siempre)       0,157 · 0,076                 0,287 · 0,258             0,114            0,2 %
#   igualado (piel con acuerdo, tope 0,5)  0,142 · 0,104        0,275 · 0,280             0,113            0 %
# Sin DINOv2: las de ≤ 15 s cuya luz sin nivelar se parece (≤ 0,5 pasos), a la mitad.
IGUALAR = (0.5, 15.0, 0.92, 0.15, 120.0, 0.80)        # casi iguales (peso, s, DINOv2) · escena (peso, s, DINOv2)
IGUALAR_SIN_DINO = (0.5, 15.0, 0.5)                    # peso, segundos, diferencia de luz sin nivelar (pasos)
IGUALAR_PIEL = 0.03                                    # parte de la foto con piel para comparar la piel
IGUALAR_ACUERDO = 1.0                                  # la piel vale si su diferencia y la de la foto no se alejan más
IGUALAR_TOPE = 0.5                                     # lo más que el igualado mueve una foto (pasos)


def _luz_piel(f) -> float | None:
    """Luz de la piel (log2, lineal aprox.: brillo de la piel hacia el centro ^2,2), o None si hay poca piel."""
    if len(f) < 43 or f[38] < IGUALAR_PIEL or f[42] <= 0:
        return None
    return 2.2 * math.log2(max(f[42], 1e-3))


def igualar(calc, model: dict | None = None) -> list[float]:
    """Iguala la exposición de las fotos de una tanda, [(foto, ajustes, medidas, huella DINOv2 o None)]: cambia
    «Exposure2012» de cada una (en su sitio) hacia la de sus vecinas de escena. Devuelve cuánto se movió cada una que
    cambió. Una foto sin medidas o sin hora de la toma se queda como estaba. RAWFLOW_IGUALAR=0 lo apaga."""
    import statistics
    if os.environ.get("RAWFLOW_IGUALAR", "1") == "0" or len(calc) < 2:
        return []
    from rawflow.seleccion_win import shot_time
    t = (model or {}).get("targets", {}).get("Exposure2012", {})
    lo, hi = t.get("lo", -5.0), t.get("hi", 5.0)
    it = []           # (índice en calc, hora, luz tras nivelar, luz de la piel tras nivelar o None, luz sin nivelar, huella)
    for k, (q, v, f, emb) in enumerate(calc):
        if f is None or "Exposure2012" not in v:
            continue
        try:
            ts = shot_time(q)
        except Exception:  # noqa: BLE001
            ts = None
        if ts is None:
            continue
        e = float(v["Exposure2012"])
        p = _luz_piel(f)
        it.append((k, ts, f[1] + e, None if p is None else p + e, f[1], emb))
    if len(it) < 2:
        return []
    sims = None
    if all(x[5] is not None for x in it):
        import numpy as np
        e = np.array([x[5] for x in it], np.float64)
        e /= np.maximum(np.linalg.norm(e, axis=1, keepdims=True), 1e-9)
        sims = e @ e.T
    a1, t1, c1, a2, t2, c2 = IGUALAR
    b1, s1, dl = IGUALAR_SIN_DINO

    def dif(i, j):                                      # cuánta más luz tiene j que i: piel con piel; si no, la foto
        dg = it[j][2] - it[i][2]
        if it[i][3] is not None and it[j][3] is not None:
            dp = it[j][3] - it[i][3]
            if abs(dp - dg) <= IGUALAR_ACUERDO:         # (si no, esa «piel» es madera o luces de colores)
                return dp
        return dg
    nuevas = []
    for i, (k, ts, _, _, l0, _) in enumerate(it):
        if sims is not None:
            cerca = [dif(i, j) for j, x in enumerate(it) if abs(x[1] - ts) <= t1 and sims[i][j] >= c1]
            escena = [dif(i, j) for j, x in enumerate(it) if abs(x[1] - ts) <= t2 and sims[i][j] >= c2]
            off = a1 * statistics.median(cerca)
            if len(escena) > 1:
                off += a2 * statistics.median(escena)
        else:
            cerca = [dif(i, j) for j, x in enumerate(it) if abs(x[1] - ts) <= s1 and abs(x[4] - l0) <= dl]
            off = b1 * statistics.median(cerca)
        nuevas.append((k, max(-IGUALAR_TOPE, min(IGUALAR_TOPE, off))))
    movidas = []
    for k, off in nuevas:                               # (todas con las luces de antes: el orden no importa)
        v = calc[k][1]
        e0 = float(v["Exposure2012"])
        e1 = round(min(hi, max(lo, e0 + off)), 2)
        if e1 != e0:
            v["Exposure2012"] = e1
            movidas.append(abs(e1 - e0))
    return movidas


def edit_files(paths, log: Callable[[str], None] = print, progress: Callable[[float], None] = lambda f: None,
               should_stop: Callable[[], bool] = lambda: False, cams: dict[str, int] | None = None) -> int:
    """Pone sus ajustes en cada DNG de `paths`. Devuelve cuántos editó. Una foto sin vista previa que medir lleva
    igual el perfil (con exposición 0): así sigue como las demás y no se queda fuera."""
    model = _model()
    if not model:
        raise RuntimeError("Falta el modelo para editar sin Imagen (rawflow/nivelar_modelo.py).")
    from rawflow import balance                             # (8-dic-2026) y el balance de blancos que pondría Imagen
    from concurrent.futures import ThreadPoolExecutor
    todo = [Path(q) for q in paths]
    done = 0

    def measure(q: Path):
        """(medidas, etiquetas de color, error) de una foto. (8-dic-2026, «haz más pruebas para prevenir errores») una
        vista previa rara no para el evento: esa foto va sin medir."""
        try:
            f = features(q)
        except Exception as e:  # noqa: BLE001
            return None, None, e
        try:
            return f, (balance.dng_tags(q) if f is not None else None), None
        except Exception as e:  # noqa: BLE001
            return f, e, None

    # (14-dic-2026, «sigue puliendo») leer y medir las vistas previas, en 4 hilos (Qt suelta el GIL al leer el JPEG y
    # numpy al contar): de ≈38 a ≈10 ms por foto, mismas medidas. Escribir en los DNG, de una en una y en orden.
    ex = ThreadPoolExecutor(max_workers=max(1, min(4, os.cpu_count() or 1)), thread_name_prefix="nivelar")
    # (17-dic-2026) con la IA local: por tandas de DINO_LOTE, medir, pedir sus huellas DINOv2 y escribir
    usa_dino = [_dino_paths() is not None]
    if not usa_dino[0] and DINO_WHY["tipo"] == "raro" and todo:   # (21-dic-2026) instalada pero no se pudo preparar
        log(f"   ⚠ Nivelado: no pude preparar DINOv2 ({DINO_WHY['motivo']}): sigo con el nivelado de siempre.")
    md = _model_dino() if usa_dino[0] else None
    con_dino = [0]
    if usa_dino[0] and todo:
        log("   Nivelando con la IA local (DINOv2): mira también qué hay en cada foto.")

    def rgb_of(q):
        try:
            return _rgb(q) if q is not None else None
        except Exception:  # noqa: BLE001
            return None

    def measured():
        """Tandas de DINO_LOTE fotos: [(foto, (medidas, color, error), (medidas de píxeles, huella) o None)]. (18-dic-2026)
        también sin DINOv2 por tandas: el igualado compara cada foto con sus vecinas de la misma tanda."""
        for s in range(0, len(todo), DINO_LOTE):
            lote = todo[s:s + DINO_LOTE]
            res = list(ex.map(measure, lote))
            extra: dict = {}
            if usa_dino[0] and not should_stop():
                rgbs = list(ex.map(rgb_of, [q if r[0] is not None else None for q, r in zip(lote, res)]))
                ok = [i for i, a in enumerate(rgbs) if a is not None]
                embs = dino_prints([rgbs[i] for i in ok], should_stop) if ok else None
                if ok and embs is None and not should_stop():
                    usa_dino[0] = False
                    why = f": {DINO_WHY['motivo']}" if DINO_WHY["motivo"] else ""
                    log(f"   (DINOv2 no contestó{why}; sigo con el nivelado de siempre)")
                for j, i in enumerate(ok if embs is not None else []):
                    try:
                        extra[i] = (pix_features(rgbs[i]), embs[j])
                    except Exception:  # noqa: BLE001
                        pass
            yield [(q, r, extra.get(i)) for i, (q, r) in enumerate(zip(lote, res))]

    def ajustes(q: Path, f, tags, err, extra) -> dict[str, float]:
        """Los ajustes de una foto, calculada sola."""
        if err is not None:
            log(f"   {q.name}: no pude medir su vista previa ({type(err).__name__}): va con la exposición tal cual.")
        if f is None:
            if err is None and q.exists():
                log(f"   {q.name}: sin vista previa que medir: lleva el perfil con la exposición tal cual.")
            return {"Exposure2012": 0.0}
        v = None
        if extra is not None:
            try:
                v = predict_dino(f, extra[0], extra[1], md, model)
                con_dino[0] += 1
            except Exception:  # noqa: BLE001
                v = None
        if v is None:
            v = predict(f, model)
        try:
            if isinstance(tags, Exception):
                raise tags
            if cams is not None and tags:              # (15-dic-2026, mejora 13) qué cámaras trae el evento
                k = balance.camera_key(tags)
                cams[k] = cams.get(k, 0) + 1
            v.update(balance.predict(f, tags, model.get("wb")))
        except Exception as e:  # noqa: BLE001         # sin poder leer su color: el balance de la cámara
            log(f"   {q.name}: no pude leer su color ({type(e).__name__}): balance de la cámara.")
        return v

    movidas: list[float] = []                          # cuánto movió el igualado cada exposición que tocó
    try:
        for lote in measured():
            calc = []
            for q, (f, tags, err), extra in lote:
                if should_stop():
                    break
                calc.append((q, ajustes(q, f, tags, err, extra), f, extra[1] if extra is not None else None))
            try:                                       # (18-dic-2026) la misma exposición en la misma escena
                movidas += igualar(calc, model)
            except Exception as e:  # noqa: BLE001     # si algo falla, cada foto con lo suyo: el evento sigue
                log(f"   (no pude igualar la exposición entre fotos: {type(e).__name__}; cada una con la suya)")
            for q, v, _, _ in calc:
                if should_stop():
                    break
                _write_retry(q, build_xmp(v, model))
                done += 1
                progress(done / len(todo))
            if should_stop():
                break
    finally:
        ex.shutdown(wait=True, cancel_futures=True)
    if md is not None and done:
        log(f"   Con DINOv2: {con_dino[0]:,} de {done:,} fotos"
            + (" (las demás, con el nivelado de siempre)." if con_dino[0] < done else "."))
    if movidas:
        log(f"   Exposición igualada entre fotos de la misma escena: {len(movidas):,} fotos retocadas "
            f"(±{sum(movidas) / len(movidas):.2f} pasos de media).")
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


def camera_note(cams: dict[str, int], model: dict | None = None) -> str:
    """(15-dic-2026, mejora 13) «Canon R6 (120 fotos): aún no aprendida…» para el registro, o "" si todas lo están. Una
    cámara aprendida acierta el color de Imagen bastante mejor (la FX30: 208 → 140 K al aprenderla)."""
    m = model or _model() or {}
    known = set((m.get("wb") or {}).get("cameras", {}))
    nuevas = [(k, n) for k, n in sorted(cams.items(), key=lambda t: -t[1]) if k and k not in known]
    if not nuevas:
        return ""
    lista = ", ".join(f"{k.title()} ({n:,} foto{'s' if n != 1 else ''})" for k, n in nuevas)
    return (f"Color: {lista} aún no aprendida{'s' if len(nuevas) > 1 else ''}: va con el modelo general. Con un evento "
            "de esa cámara editado por Imagen AI se puede aprender.")


def edit_dir(dng_dir, log: Callable[[str], None] = print, progress: Callable[[float], None] = lambda f: None,
             should_stop: Callable[[], bool] = lambda: False) -> int:
    """Lo mismo con todos los DNG de una carpeta que aún no traen ediciones (de Imagen o de RawFlow)."""
    from rawflow import core
    return edit_files(core.without_imagen(q for q in sorted(Path(dng_dir).glob("*")) if q.suffix.lower() == ".dng"),
                      log, progress, should_stop)


# ------------------------------------------------------------------ modo «sombra» (15-dic-2026, mejora 86)
SHADOW_KEYS = ("Exposure2012", "Highlights2012", "Whites2012", "Temperature", "Tint")


def imagen_values(path) -> dict[str, float] | None:
    """Los ajustes que puso Imagen AI en ese DNG (su XMP, etiqueta 700), o None si no los tiene o los puso RawFlow."""
    import re
    from rawflow import core
    blocks = core._xmp_blocks(Path(path))
    if not blocks:
        return None
    x = b"".join(blocks)
    if MARK.encode() in x:
        return None
    d = dict(re.findall(rb'crs:(\w+)="([^"]*)"', x))
    try:
        out = {k: float(d[k.encode()]) for k in SHADOW_KEYS if k.encode() in d}
    except ValueError:
        return None
    return out if "Exposure2012" in out else None


def shadow(paths, event: str, out_dir: Path, should_stop: Callable[[], bool] = lambda: False) -> dict | None:
    """(15-dic-2026, mejora 86, «modo sombra») Con Imagen editando el evento, RawFlow calcula a la vez lo que habría
    puesto él en cada foto (sin tocar nada) y lo guarda junto a lo de Imagen en «<out_dir>/<evento>.jsonl»: así cada
    evento con Imagen deja datos para seguir aprendiendo y se sabe cuánto se acerca RawFlow. Solo lee los DNG.
    Devuelve {"n", "exp" (diferencia media en pasos), "temp" (en K)} o None si no hubo ninguna foto de Imagen."""
    import json
    import time
    from concurrent.futures import ThreadPoolExecutor
    from rawflow import balance
    model = _model()
    if not model:
        return None
    todo = [Path(q) for q in paths]

    def one(q: Path):
        if should_stop():
            return None
        try:
            y = imagen_values(q)
            if y is None:
                return None
            f = features(q)
            if f is None:
                return None
            v = predict(f, model)
            tags = balance.dng_tags(q)
            cam = ""
            if tags:
                cam = balance.camera_key(tags)
                v.update(balance.predict(f, tags, model.get("wb")))
            return {"ev": event, "foto": q.name, "cam": cam, "f": f, "y": y,
                    "p": {k: round(float(v[k]), 3) for k in SHADOW_KEYS if isinstance(v.get(k), (int, float))}}
        except Exception:  # noqa: BLE001              # una foto rara no estropea las demás
            return None

    with ThreadPoolExecutor(max_workers=max(1, min(4, os.cpu_count() or 1)), thread_name_prefix="sombra") as ex:
        rows = [r for r in ex.map(one, todo) if r is not None]
    if not rows:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in " -_." else "_" for c in event).strip() or "evento"
    tmp = out_dir / f"{safe}.jsonl.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        meta = {"version_modelo": VERSION, "fecha": time.strftime("%Y-%m-%d %H:%M")}
        for r in rows:
            fh.write(json.dumps({**r, **meta}, ensure_ascii=False) + "\n")
    tmp.replace(out_dir / f"{safe}.jsonl")
    exp = [abs(r["p"]["Exposure2012"] - r["y"]["Exposure2012"]) for r in rows if "Exposure2012" in r["p"]]
    tem = [abs(r["p"]["Temperature"] - r["y"]["Temperature"]) for r in rows
           if "Temperature" in r["p"] and "Temperature" in r["y"]]
    return {"n": len(rows), "exp": sum(exp) / len(exp) if exp else None, "temp": sum(tem) / len(tem) if tem else None}


def shadow_text(res: dict) -> str:
    """«Modo sombra: en 512 fotos, RawFlow habría quedado a 0,14 pasos de Imagen (color: 180 K)…»."""
    t = f"Modo sombra: en {res['n']:,} fotos, RawFlow habría quedado"
    if res.get("exp") is not None:
        t += f" a {res['exp']:.2f} pasos de Imagen"
    if res.get("temp") is not None:
        t += f" (color: {res['temp']:.0f} K)"
    return t + ". Guardado para seguir aprendiendo."
