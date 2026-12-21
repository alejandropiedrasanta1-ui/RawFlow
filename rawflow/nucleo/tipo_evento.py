"""¿Boda o XV años? (30-nov-2026, el usuario: «debe detectar si es boda o XV años en menos de 1 segundo para el
nombre de la carpeta: como lo conecto al USB automáticamente, no me da tiempo de seleccionarlo»).

Cómo: en cuanto aparece la memoria se leen las vistas previas JPEG que traen los RAW (a 1/8 de tamaño, varias a la
vez) de unas cuantas fotos al azar, se buscan las caras grandes (YuNet, el mismo modelo de la Selección IA) y se mira
la ropa justo debajo de cada cara. La señal es el VESTIDO BLANCO: en una boda la novia sale en la mayoría de las
fotos con gente; en unos XV casi nunca hay alguien de blanco (el vestido de la quinceañera es de color).

Medido con los eventos de verdad (30-nov-2026), fotos con caras en las que alguien va de blanco:
    boda 14 nov (CR2) 0,79-0,95 · boda 30 nov (ARW, novio de azul, mucha foto de noche) 0,27-0,47 · XV Palmeto (CR2) 0,06-0,13
→ corte en 0,20. Límite: una quinceañera con vestido BLANCO saldría «Boda» (se puede cambiar con un clic).
Si hay muy pocas caras para fiarse, no se decide nada (el nombre queda como estaba)."""
from __future__ import annotations

import mmap
import random
import time
from concurrent.futures.thread import ThreadPoolExecutor    # (3.15: el de «concurrent.futures» llega perezoso)
from pathlib import Path
from typing import List, Optional

WHITE_RATIO = 0.25       # fotos con caras en las que alguien va de blanco: ≥ esto → Boda
XV_RATIO = 0.15          # ≤ esto → XV años; en medio, dudoso: no se decide (mejor sin tipo que con el equivocado)
MIN_FACES = 6            # con menos fotos con caras no se decide
SAMPLE = 40              # fotos que se miran como mucho…
BUDGET = 2.5             # …y nunca más de 2,5 s (la cuenta atrás de «Empieza solo» dura 3 s). Con ARW sobra (≈0,6 s);
                         # con CR2 cada vista previa pesa ~2 MB y en 0,9 s solo daba para 3-7 fotos: no decidía.
RAW_EXT = {".cr2", ".cr3", ".nef", ".arw", ".dng", ".raf", ".orf", ".rw2", ".pef", ".srw", ".nrw"}

_DET = []


def _detector():
    if not _DET:
        import cv2
        import numpy as np
        from rawflow.seleccion_win import YUNET, _models_dir
        # en memoria (como la Selección IA): con la ruta, OpenCV no abre carpetas con acentos o eñes en Windows
        model = np.frombuffer((_models_dir() / YUNET).read_bytes(), dtype=np.uint8)
        _DET.append(cv2.FaceDetectorYN.create("onnx", model, np.empty(0, np.uint8), (320, 320), 0.7, 0.3, 5000))
    return _DET[0]


def warm() -> None:
    """Carga el modelo de caras de antemano (al abrir RawFlow), para que al conectar la memoria no se pierda tiempo."""
    try:
        _detector()
    except Exception:  # noqa: BLE001
        pass


def _preview(p: Path):
    """La vista previa incrustada, decodificada a tamaño reducido (rápido: el JPEG se escala al decodificar)."""
    import cv2
    import numpy as np
    from rawflow import seleccion_win as sw
    try:
        if p.suffix.lower() in (".jpg", ".jpeg"):
            im = cv2.imread(str(p), cv2.IMREAD_REDUCED_COLOR_4)
            orient = 1
        else:
            with open(p, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as m:
                t = sw._tiff(m)
                c = [(o, ln) for o, ln in (t["jpegs"] if t else [])
                     if 0 < o < len(m) - 4 and bytes(m[o:o + 2]) == b"\xff\xd8"]
                if not c:
                    c = sw._scan_jpegs(m)
                if not c:
                    return None
                orient = t["orient"] if t else 1
                c.sort(key=lambda x: x[1])
                o, ln = ([x for x in c if x[1] > 60_000] or c)[0]
                buf = np.frombuffer(bytes(m[o:o + min(ln, len(m) - o)]), np.uint8)
            flag = (cv2.IMREAD_REDUCED_COLOR_8 if ln > 900_000 else
                    cv2.IMREAD_REDUCED_COLOR_4 if ln > 250_000 else cv2.IMREAD_COLOR)
            im = cv2.imdecode(buf, flag)
        if im is None:
            return None
        if orient in (6, 8):
            im = cv2.rotate(im, cv2.ROTATE_90_CLOCKWISE if orient == 6 else cv2.ROTATE_90_COUNTERCLOCKWISE)
        k = 640 / max(im.shape[:2])
        return cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else im
    except Exception:  # noqa: BLE001
        return None


def _white_under(im, f) -> bool:
    """¿Va de blanco la persona de esta cara? (la ropa justo debajo de la cara: ≥ 30 % de píxeles claros y sin color)"""
    import cv2
    x, y, w, h = (float(v) for v in f[:4])
    H, W = im.shape[:2]
    x0, x1 = int(max(0, x - .4 * w)), int(min(W, x + 1.4 * w))
    y0, y1 = int(min(H, y + 1.35 * h)), int(min(H, y + 3.2 * h))
    if y1 - y0 < 6 or x1 - x0 < 6:
        return False
    hsv = cv2.cvtColor(im[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    s, v = hsv[..., 1], hsv[..., 2]
    return float(((v > 165) & (s < 45)).mean()) > 0.30


def detect(files: List[Path], seed: Optional[int] = None, budget: float = BUDGET) -> dict:
    """{"kind": "Boda" | "XV años" | "", "ratio", "faces", "photos", "secs"} mirando fotos al azar de `files`."""
    t0 = time.monotonic()
    raws = [Path(p) for p in files if Path(p).suffix.lower() in RAW_EXT] or [Path(p) for p in files]
    out = {"kind": "", "ratio": 0.0, "faces": 0, "photos": 0, "secs": 0.0}
    if not raws:
        return out
    pick = random.Random(seed).sample(raws, min(SAMPLE, len(raws)))
    try:
        det = _detector()
    except Exception:  # noqa: BLE001  (sin OpenCV o sin el modelo: no se decide)
        return out
    white = 0
    ex = ThreadPoolExecutor(8)
    try:
        futs = [ex.submit(_preview, p) for p in pick]
        for fu in futs:
            left = budget - (time.monotonic() - t0)
            if left <= 0.05:
                break
            try:
                im = fu.result(timeout=left)
            except Exception:  # noqa: BLE001  (tiempo agotado o foto ilegible)
                continue
            if im is None:
                continue
            out["photos"] += 1
            H, W = im.shape[:2]
            det.setInputSize((W, H))
            _, fs = det.detect(im)
            if fs is None:
                continue
            fs = [f for f in fs if f[2] >= 0.045 * max(W, H)]          # caras grandes: las de los protagonistas
            if not fs:
                continue
            big = max(f[2] for f in fs)
            main = [f for f in fs if f[2] >= 0.6 * big][:3]
            out["faces"] += 1
            white += any(_white_under(im, f) for f in main)
    finally:
        ex.shutdown(wait=False, cancel_futures=True)      # no esperar a las lecturas que sigan en marcha
    out["secs"] = round(time.monotonic() - t0, 2)
    if out["faces"] >= MIN_FACES:
        out["ratio"] = round(white / out["faces"], 2)
        out["kind"] = ("Boda" if out["ratio"] >= WHITE_RATIO else
                       "XV años" if out["ratio"] <= XV_RATIO else "")
    return out


# (7-dic-2026, el usuario: «que detecte también si RawFlow ya sabe si es boda o XV años y la fecha del evento: RawFlow me
# permite colocar la fecha de una vez»). El nombre del evento ya lo dice todo: «Boda - 14 nov 2026 Ana y Luis» (el tipo lo puso
# la detección de arriba o un clic en Boda / XV años, y la fecha el usuario). Se lee de ahí y se le pasa a CineSlide, que así no
# vuelve a adivinar la ocasión y pone la fecha bajo los nombres de la intro (o bajo «Nuestra Boda» / «Mis XV Años»).
KINDS = ("Boda", "XV años")
_MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")   # los de core.date_name


def datos_evento(nombre: str) -> dict:
    """{"ocasion": "Boda" | "XV años" | "", "fecha": "AAAA-MM-DD" | "", "nombres": "Ana & Luis" | ""} del nombre de la carpeta
    del evento, como lo escribe
    RawFlow: «Boda - 14 nov 2026 Ana y Luis», «XV años - 8 nov 2026», «14 nov 2026 - Evento 2» (sin tipo = «Otro»)."""
    import datetime as dt
    import re
    import unicodedata
    t = unicodedata.normalize("NFC", str(nombre or "")).strip()
    oc = ""
    for k in KINDS:                                  # como app._split_kind: el tipo va DELANTE del nombre
        if t.lower() == k.lower() or any(t.lower().startswith((k + sep).lower()) for sep in (" - ", " -", " ")):
            oc = k
            break
    fecha = ""
    for m in re.finditer(r"(?<!\d)(\d{1,2})\s+(" + "|".join(_MESES) + r")[a-z]*\.?\s+(\d{4})(?!\d)", t.lower()):
        try:
            fecha = dt.date(int(m.group(3)), _MESES.index(m.group(2)) + 1, int(m.group(1))).isoformat()
            break
        except ValueError:
            continue
    return {"ocasion": oc, "fecha": fecha, "nombres": _nombres(t, oc, fecha)}


# (7-dic-2026, el usuario: «sí, con nombres») palabras que van en el nombre de un evento y NO son personas
_NO_NOMBRES = set("""hotel salon zona finca jardin hacienda quinta club casa capilla iglesia parroquia catedral templo restaurante
playa terraza villa rancho lago monte colonia ciudad centro norte sur este oeste santo santa san fiesta ceremonia civil religiosa
recepcion evento eventos fotos foto sesion preboda postboda boda bodas xv anos quince quinceanera cumple cumpleanos bautizo
video album parte segunda primera dia noche tarde manana cobertura completa completo extra pruebas prueba nuevo nueva final
finales original copia respaldo zona del los las con para""".split())


def _nombres(t: str, oc: str, fecha: str) -> str:
    """Los nombres para la intro, SOLO si el evento sigue el formato de RawFlow: tipo - fecha nombres («Boda - 14 nov 2026 Ana y
    Luis» → «Ana & Luis», «XV años - 8 nov 2026 Valeria Sofía» → «Valeria Sofía»). Boda: dos personas unidas por «y», «&» o «e»
    (cada una de 1 o 2 palabras); XV: 1 o 2 palabras. Si hay algo más (lugar, números, otras palabras) → "" y la intro dice
    «Nuestra Boda» / «Mis XV Años»: mejor sin nombres que con uno equivocado («14 NOV ZONA 11 BODA» no da «Zona»)."""
    import re
    import unicodedata
    if not oc or not fecha:
        return ""
    m = re.match(r"\s*" + re.escape(oc) + r"\s*-?\s*(\d{1,2})\s+(" + "|".join(_MESES) + r")[a-z]*\.?\s+(\d{4})(?!\d)(.*)$", t,
                 re.IGNORECASE)
    if not m:
        return ""                                          # la fecha no va justo después del tipo: no es el formato de RawFlow
    resto = re.sub(r"\s*-\s*evento\s+\d+\s*$", "", m.group(4), flags=re.IGNORECASE)   # «… - Evento 2» (varios eventos)
    resto = re.sub(r"\s+\d+\s*$", "", resto).strip(" -,.")                             # «… 2» (carpeta repetida)
    if not resto:
        return ""
    partes = [p.split() for p in re.split(r"\s+(?:y|e|and)\s+|\s*&\s*", resto, flags=re.IGNORECASE)]

    def nombre(w):
        n = unicodedata.normalize("NFKD", w).encode("ascii", "ignore").decode().lower()
        return w.isalpha() and 3 <= len(w) <= 14 and n not in _NO_NOMBRES

    if not all(partes) or not all(nombre(w) for p in partes for w in p) or any(len(p) > 2 for p in partes):
        return ""
    bonito = [" ".join(w[:1].upper() + w[1:].lower() for w in p) for p in partes]
    if oc == "Boda":
        return " & ".join(bonito) if len(bonito) == 2 else ""
    return bonito[0] if len(bonito) == 1 else ""
