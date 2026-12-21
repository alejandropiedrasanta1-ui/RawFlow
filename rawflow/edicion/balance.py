"""Balance de blancos de Camera Raw a partir del DNG (8-dic-2026, para «Edita RawFlow», ver nivelar.py).

Camera Raw guarda el balance como Kelvin + matiz, pero lo que de verdad aplica es un «neutro» de la cámara (cuánto
rojo, verde y azul da una cosa blanca). Aquí están las cuentas del DNG SDK de Adobe para pasar de uno a otro con las
matrices de color de cada DNG (ColorMatrix1/2, AnalogBalance, AsShotNeutral). Comprobado con Bridge: el «Como se tomó»
calculado aquí, escrito a mano como Kelvin + matiz, da la MISMA foto (Canon y Sony, 8-dic-2026).

Imagen corrige el neutro de la cámara foto a foto; RawFlow aprende esa corrección (en log2 del rojo y del azul,
respecto al «Como se tomó») por modelo de cámara, y la vuelve a pasar a Kelvin + matiz con estas mismas cuentas."""
from __future__ import annotations

import math
import os
import struct
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Robertson (mired, u, v, pendiente), como en dng_temperature.cpp
_T = [(0, 0.18006, 0.26352, -0.24341), (10, 0.18066, 0.26589, -0.25479), (20, 0.18133, 0.26846, -0.26876),
      (30, 0.18208, 0.27119, -0.28539), (40, 0.18293, 0.27407, -0.30470), (50, 0.18388, 0.27709, -0.32675),
      (60, 0.18494, 0.28021, -0.35156), (70, 0.18611, 0.28342, -0.37915), (80, 0.18740, 0.28668, -0.40955),
      (90, 0.18880, 0.28997, -0.44278), (100, 0.19032, 0.29326, -0.47888), (125, 0.19462, 0.30141, -0.58204),
      (150, 0.19962, 0.30921, -0.70471), (175, 0.20525, 0.31647, -0.84901), (200, 0.21142, 0.32312, -1.0182),
      (225, 0.21807, 0.32909, -1.2168), (250, 0.22511, 0.33439, -1.4512), (275, 0.23247, 0.33904, -1.7298),
      (300, 0.24010, 0.34308, -2.0637), (325, 0.24702, 0.34655, -2.4681), (350, 0.25591, 0.34951, -2.9641),
      (375, 0.26400, 0.35200, -3.5814), (400, 0.27218, 0.35407, -4.3633), (425, 0.28039, 0.35577, -5.3762),
      (450, 0.28863, 0.35714, -6.7262), (475, 0.29685, 0.35823, -8.5955), (500, 0.30505, 0.35907, -11.324),
      (525, 0.31320, 0.35968, -15.628), (550, 0.32129, 0.36011, -23.325), (575, 0.32931, 0.36038, -40.770),
      (600, 0.33724, 0.36051, -116.45)]
_TINT = -3000.0
# temperatura de cada iluminante de calibración del DNG (etiquetas 50778/50779)
_ILL = {17: 2850.0, 21: 6500.0, 20: 5500.0, 22: 7500.0, 23: 5000.0, 1: 5500.0, 2: 4150.0, 3: 2850.0, 10: 6500.0,
        11: 7500.0, 9: 5500.0, 12: 6400.0, 13: 5000.0, 14: 4200.0, 15: 3450.0, 18: 4874.0, 19: 6774.0, 24: 3200.0}


def xy_to_temp(x: float, y: float) -> Tuple[float, float]:
    u = 2 * x / (1.5 - x + 6 * y)
    v = 3 * y / (1.5 - x + 6 * y)
    ldt = ldu = ldv = 0.0
    for i in range(1, 31):
        du, dv = 1.0, _T[i][3]
        n = math.hypot(du, dv)
        du, dv = du / n, dv / n
        uu, vv = u - _T[i][1], v - _T[i][2]
        dt = -uu * dv + vv * du
        if dt <= 0 or i == 30:
            dt = -min(dt, 0.0)
            f = 0.0 if i == 1 else dt / (ldt + dt)
            temp = 1e6 / (_T[i - 1][0] * f + _T[i][0] * (1 - f))
            uu = u - (_T[i - 1][1] * f + _T[i][1] * (1 - f))
            vv = v - (_T[i - 1][2] * f + _T[i][2] * (1 - f))
            du, dv = du * (1 - f) + ldu * f, dv * (1 - f) + ldv * f
            n = math.hypot(du, dv)
            return temp, (uu * du / n + vv * dv / n) * _TINT
        ldt, ldu, ldv = dt, du, dv
    return 5000.0, 0.0


def temp_to_xy(temp: float, tint: float) -> Tuple[float, float]:
    r = 1e6 / temp
    off = tint / _TINT
    for i in range(30):
        if r < _T[i + 1][0] or i == 29:
            f = (_T[i + 1][0] - r) / (_T[i + 1][0] - _T[i][0])
            u = _T[i][1] * f + _T[i + 1][1] * (1 - f)
            v = _T[i][2] * f + _T[i + 1][2] * (1 - f)
            a1, b1 = 1.0, _T[i][3]
            n = math.hypot(a1, b1)
            a1, b1 = a1 / n, b1 / n
            a2, b2 = 1.0, _T[i + 1][3]
            n = math.hypot(a2, b2)
            a2, b2 = a2 / n, b2 / n
            a3, b3 = a1 * f + a2 * (1 - f), b1 * f + b2 * (1 - f)
            n = math.hypot(a3, b3)
            u += a3 / n * off
            v += b3 / n * off
            return 1.5 * u / (u - 4 * v + 2), v / (u - 4 * v + 2)
    return 0.3457, 0.3585


def _inv3(m: List[float]) -> List[float]:
    a, b, c, d, e, f, g, h, i = m
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    return [(e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det,
            (f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det,
            (d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det]


def _matrix(tags: dict, x: float, y: float) -> List[float]:
    """XYZ → cámara para el blanco xy: ColorMatrix1/2 mezcladas según la temperatura, por AnalogBalance."""
    cm1, cm2 = tags["cm1"], tags.get("cm2")
    t1 = _ILL.get(tags.get("ill1") or 21, 6500.0)
    t2 = _ILL.get(tags.get("ill2") or 21, 6500.0) if cm2 else None
    if cm2 and t2 and abs(t1 - t2) > 1:
        t, _ = xy_to_temp(x, y)
        g = min(1.0, max(0.0, (1 / t - 1 / t2) / (1 / t1 - 1 / t2)))
        m = [g * a + (1 - g) * b for a, b in zip(cm1, cm2)]
    else:
        m = list(cm1)
    ab = tags.get("ab")
    if ab:
        m = [m[i] * ab[i // 3] for i in range(9)]
    return m


def neutral_to_temp(neutral: List[float], tags: dict) -> Tuple[float, float]:
    """Neutro de la cámara → (Kelvin, matiz) de Camera Raw."""
    x, y = 0.3457, 0.3585
    for k in range(30):
        inv = _inv3(_matrix(tags, x, y))
        X = [sum(inv[3 * r + c] * neutral[c] for c in range(3)) for r in range(3)]
        s = X[0] + X[1] + X[2]
        nx, ny = X[0] / s, X[1] / s
        if abs(nx - x) + abs(ny - y) < 1e-7:
            x, y = nx, ny
            break
        x, y = ((x + nx) / 2, (y + ny) / 2) if k == 29 else (nx, ny)
    return xy_to_temp(x, y)


def temp_to_neutral(temp: float, tint: float, tags: dict) -> List[float]:
    """(Kelvin, matiz) de Camera Raw → neutro de la cámara (verde = 1)."""
    x, y = temp_to_xy(temp, tint)
    m = _matrix(tags, x, y)
    X = [x / y, 1.0, (1 - x - y) / y]
    n = [sum(m[3 * r + c] * X[c] for c in range(3)) for r in range(3)]
    return [n[0] / n[1], 1.0, n[2] / n[1]]


def dng_tags(path) -> Optional[dict]:
    """Del primer IFD del DNG: cámara, AsShotNeutral, matrices de color, iluminantes y AnalogBalance."""
    try:
        with open(path, "rb") as f:
            h = f.read(8)
            if h[:2] not in (b"II", b"MM"):
                return None
            e = "<" if h[:2] == b"II" else ">"
            f.seek(struct.unpack(e + "I", h[4:8])[0])
            n = struct.unpack(e + "H", f.read(2))[0]
            if not 0 < n < 1000:
                return None
            ents = {}
            for _ in range(n):
                tag, typ, cnt, val = struct.unpack(e + "HHI4s", f.read(12))
                ents[tag] = (typ, cnt, val)

            def get(tag):
                if tag not in ents:
                    return None
                typ, cnt, val = ents[tag]
                size = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 10: 8}.get(typ, 0) * cnt
                if not size or size > 4096:
                    return None
                if size <= 4:
                    data = val[:size]
                else:
                    f.seek(struct.unpack(e + "I", val)[0])
                    data = f.read(size)
                if typ in (5, 10):
                    v = struct.unpack(e + ("I" if typ == 5 else "i") * (2 * cnt), data)
                    return [v[2 * i] / v[2 * i + 1] if v[2 * i + 1] else 0.0 for i in range(cnt)]
                if typ == 3:
                    return list(struct.unpack(e + "H" * cnt, data))
                if typ == 2:
                    return data.rstrip(b"\0").decode("latin1", "replace").strip()
                return None
            t = {"model": get(272) or "", "make": get(271) or "", "neutral": get(50728), "cm1": get(50721),
                 "cm2": get(50722), "ab": get(50727), "unique": get(50708) or ""}
            i1, i2 = get(50778), get(50779)
            t["ill1"] = i1[0] if i1 else None
            t["ill2"] = i2[0] if i2 else None
    except (OSError, struct.error, ValueError):
        return None
    ok = (t["neutral"] and len(t["neutral"]) == 3 and all(v > 0 for v in t["neutral"]) and t["cm1"]
          and len(t["cm1"]) == 9 and (not t["cm2"] or len(t["cm2"]) == 9))
    return t if ok else None


def camera_key(tags: dict) -> str:
    return f"{tags.get('make', '')} {tags.get('model', '')}".strip().lower()


_ADOBE_STD = (Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData") / "Adobe" / "CameraRaw" / "CameraProfiles" / "Adobe Standard",
              Path("/Library/Application Support/Adobe/CameraRaw/CameraProfiles/Adobe Standard"))


def adobe_profile(tags: Optional[dict]) -> str:
    """El perfil que pondría Imagen con una cámara que RawFlow no aprendió (8-dic-2026, prueba de 20 casos: la Canon
    T7 tratada como nueva salía verde, −8 a −13, con «Adobe Standard»). Imagen usa «Adobe Standard v2» cuando Adobe lo
    tiene para esa cámara: la T7 (Canon EOS 1500D) lo tiene y lo usó; la T7i (800D), la Nikon Z 6II, la D7500 y la Sony
    A7 III no, y usó «Adobe Standard». Se mira en los perfiles que instala Camera Raw/Bridge (Windows y Mac)."""
    name = (tags or {}).get("unique") or ""
    if name and not any(c in name for c in '\\/:*?"<>|'):
        for d in _ADOBE_STD:
            try:
                if (d / f"{name} Adobe Standard v2.dcp").is_file():
                    return "Adobe Standard v2"
            except OSError:
                pass
    return "Adobe Standard"


def _z(f: List[float], m: dict) -> List[float]:
    return [(v - mu) / (sd or 1.0) for v, mu, sd in zip(f, m["mean"], m["scale"])]


def _lin(c: dict, z: List[float]) -> float:
    v = c["b"] + sum(a * x for a, x in zip(c["coef"], z))
    return min(c["hi"], max(c["lo"], v))


def _from_shot(tags: dict, d_r: float, d_b: float) -> Tuple[float, float]:
    """Kelvin + matiz del neutro de la cámara corregido (log2 del rojo y del azul)."""
    n = tags["neutral"]
    return neutral_to_temp([n[0] / n[1] * 2 ** d_r, 1.0, n[2] / n[1] * 2 ** d_b], tags)


def predict(f: List[float], tags: Optional[dict], model: Optional[dict]) -> Dict[str, object]:
    """Temperatura y matiz que pondría Imagen en esta foto (8-dic-2026; «Sigue puliendo», 8 eventos y 5 cámaras).

    Tres modelos y una mezcla, medida dejando fuera cada vez el evento (o la cámara) que se prueba:
      · el de su cámara: corrige el neutro de la cámara («Como se tomó») según el color de la vista previa;
      · el general: la temperatura y el matiz de Imagen, directos (Imagen deja todo cerca de 5.100-6.200 K);
      · el relativo: la corrección del neutro aprendida de TODAS las cámaras (sin el desvío propio de cada una).
    Cámara conocida: temperatura = ½ la suya + ¼ general + ¼ relativo (con el desvío de esa cámara), matiz el suyo:
    error en eventos que no vio 9,3 → 7,7 mired. Cámara nueva: ½ general + ½ relativo, matiz del general: 10,4 mired
    (solo el general: 19,7; solo el relativo: 14,1; «Como se tomó»: 17,2; la Nikon D7500 con el general, 31).
    Va con el perfil de cámara que usó Imagen: la temperatura/matiz de Camera Raw dependen del perfil (prueba de 20
    fotos: la Canon T7 con «Adobe Standard» en vez del «Adobe Standard v2» de Imagen salía verde con los mismos números).
    Sin el color de la cámara (etiquetas del DNG) o sin modelo: {} («Como se tomó»)."""
    if not model or not tags or not tags.get("neutral"):
        return {}
    cam = model.get("cameras", {}).get(camera_key(tags))
    g = model.get("general")
    mix: List[Tuple[float, float]] = []                 # (peso, log de la temperatura)
    tint = None
    zg = _z(f, g) if g else None
    rel = g.get("rel") if g else None
    if cam:
        zc = _z(f, cam)
        t_k, tint = _from_shot(tags, _lin(cam["dR"], zc), _lin(cam["dB"], zc))
        mix.append((0.5 if g else 1.0, math.log(max(t_k, 1.0))))
        if cam.get("tint") == "general" and g:          # (14-dic-2026) la Sony FX30: su modelo acierta la temperatura
            tint = None                                 # (208 → 140 K) pero no el matiz (2,2 → 3,0): el del general
    if g:
        mix.append((0.25 if cam else (0.5 if rel else 1.0), _lin(g["logT"], zg)))
        if tint is None:
            tint = _lin(g["tint"], zg)
    if rel:
        off = cam.get("off", [0.0, 0.0]) if cam else [0.0, 0.0]
        t_r, _ = _from_shot(tags, _lin(rel["dR"], zg) + off[0], _lin(rel["dB"], zg) + off[1])
        mix.append((0.25 if cam else 0.5, math.log(max(t_r, 1.0))))
    if not mix or tint is None:
        return {}
    w = sum(p for p, _ in mix)
    temp = math.exp(sum(p * v for p, v in mix) / w)
    out: Dict[str, object] = {"Temperature": float(round(min(50000.0, max(2000.0, temp)))),
                              "Tint": float(round(min(150.0, max(-150.0, tint))))}
    if cam and cam.get("profile"):
        out["CameraProfile"] = cam["profile"]
    elif not cam:
        out["CameraProfile"] = adobe_profile(tags)
    return out
