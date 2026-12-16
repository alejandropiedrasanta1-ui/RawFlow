"""Ayudante de la Selección IA en el Mac (ver rawflow/ia_mac.py). Corre con el Python de la IA local:

    python ia_mac_run.py <carpeta que contiene el paquete rawflow>

Entrada (stdin): una línea JSON por foto, según Vision la va midiendo: {"i", "path", "caras": [{x, y, w, h, px}]}
(caras de Vision: 0-1 y la «y» desde ABAJO).
Salida (stdout), una línea JSON por mensaje:
  {"t": "m", "i", "nitz", "nitn": [una por cara, en su orden]}   la nitidez medida como en Windows (seleccion_win)
  {"t": "clip", "i", "borrosa", "suelo"[, "cara"][, "ojos"]}     al final, lo de CLIP y los SigLIP2 (clip_run.py)
  {"t": "g", "n"} / {"t": "gemma", "i", "p": [A…G]}              lo de Gemma (gemma_run.py)
  {"t": "log", "m"}                                              para el registro de RawFlow
  {"t": "fin"}
La foto se lee, se mide y se recorta con el MISMO código que en Windows (read_raw, face_sharpness, zone_sharpness,
clip_win.crop/crop_cara, gemma_win.prep): así valen los umbrales calibrados allí. No escribe nada en las fotos.
"""
import json
import os
import sys
import threading


def main():
    sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    os.environ.setdefault("RAWFLOW_CLIP_PYTHON", sys.executable)      # CLIP y Gemma, con este mismo Python
    os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
    lock = threading.Lock()
    out = sys.stdout

    def say(d):
        with lock:
            out.write(json.dumps(d) + "\n")
            out.flush()

    def log(m):
        say({"t": "log", "m": m})

    import cv2
    from rawflow import clip_win, gemma_win
    from rawflow import seleccion_win as sw
    clip = gemma = None
    try:
        clip = clip_win.Clip.start(log)
    except Exception as e:  # noqa: BLE001
        log(f"Selección IA: CLIP no arrancó en el Mac ({type(e).__name__})")
    try:
        gemma = gemma_win.Gemma.start(log, clip)
    except Exception as e:  # noqa: BLE001
        log(f"Selección IA: Gemma no arrancó en el Mac ({type(e).__name__})")
    ojos = clip is not None and clip_win.ojos_disponible()
    for line in sys.stdin:
        try:
            d = json.loads(line)
            i = int(d["i"])
        except (ValueError, KeyError, TypeError):
            continue
        try:
            big, _ = sw.read_raw(d["path"])
            if big is None:
                say({"t": "m", "i": i, "error": "sin vista previa"})
                continue
            H, W = big.shape[:2]
            caras, nitn = [], []
            for f in d.get("caras") or []:
                x, w, h = f["x"] * W, f["w"] * W, f["h"] * H
                y = (1.0 - f["y"] - f["h"]) * H                         # Vision: desde abajo → desde arriba
                x0, y0, x1, y1 = max(0, int(x)), max(0, int(y)), min(W, int(x + w)), min(H, int(y + h))
                n = sw.face_sharpness(big[y0:y1, x0:x1]) if x1 - x0 >= 12 and y1 - y0 >= 12 else -1.0
                nitn.append(n)
                caras.append({"x": f["x"], "y": 1.0 - f["y"] - f["h"], "w": f["w"], "h": f["h"],
                              "px": f.get("px") or int(w), "nitn": n})
            say({"t": "m", "i": i, "nitz": sw.zone_sharpness(big), "nitn": nitn})
            if clip is None and gemma is None:
                continue
            k = sw.PREVIEW / max(H, W)                                  # como seleccion_win.measure_file
            img = cv2.resize(big, (max(1, int(W * k)), max(1, int(H * k))), interpolation=cv2.INTER_AREA) \
                if k < 1 else big
            if clip is not None:
                clip.add(i, (clip_win.crop(img), clip_win.crop_cara(big, caras),
                             clip_win.crop_cara(big, caras, clip_win.LADO_L) if ojos else None,
                             clip_win.crop_dino(img) if clip_win.dino_disponible() else None))
            if gemma is not None:
                gemma.add(i, gemma_win.prep(img))
        except Exception as e:  # noqa: BLE001  (una foto que no se puede leer no para las demás)
            say({"t": "m", "i": i, "error": type(e).__name__})
    if clip is not None:
        for i, r in clip.finish().items():
            say(dict(r, t="clip", i=i))
        if gemma is not None:
            gemma.clip_cerrado()
    if gemma is not None:
        for i, r in gemma.finish(lambda n: say({"t": "g", "n": n})).items():
            say(dict(r, t="gemma", i=i))
    say({"t": "fin"})


if __name__ == "__main__":
    main()
