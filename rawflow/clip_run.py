"""Ayudante de la Selección IA en Windows: CLIP ViT-L/14 (openai, MIT) en la GPU, con el Python de la IA local de
RawFlow (PyTorch + transformers; rawflow/ia_mac.py) y sus modelos. Hasta el 11-dic-2026 usaba el Python y el CLIP de
CineCaptions / Tráiler automático; ya no. Lo arranca rawflow/clip_win.py.

    python clip_run.py --modelo <carpeta de CLIP L/14> [--siglip <SigLIP2 base 224>] [--siglip_l <SigLIP2 large 384>]
                       [--dino <DINOv2 small>]
(15-dic-2026) Con bit 4 en el byte de marcas, detrás viene además la foto ENTERA a 224 × 336 (bit 8: vertical, 336 de
alto) y la salida trae «dino»: la huella de DINOv2 (384 float16 en base64) para las repetidas (seleccion.DINO_DUP).

Entrada (stdin, binario): por foto, 4 bytes (número, little-endian) + 224×224×3 bytes RGB (el recorte central que
prepara RawFlow) + 1 byte (bit 1 = sigue la cara a 224; bit 2 = sigue la cara a 384) + [224×224×3 bytes RGB: la cara
más nítida a tamaño real] + [384×384×3 bytes RGB: la misma cara, para SigLIP2 large].
Salida (stdout): «LISTO» al cargar y luego una línea JSON por foto: {"i", "borrosa", "suelo", "techo", "emb"[, "cara"]
[, "ojos"]} («techo»: la frase de la pared o el techo; «emb»: la huella de CLIP de la foto, 768 números float16 en
base64, para las repetidas: ver rawflow/seleccion.py, CLIP_DUP)
(probabilidades 0-1 de las frases de abajo; «ojos» es una diferencia de notas, ver OJOS_*). Termina cuando RawFlow
cierra la entrada. No lee ni escribe fotos.

(7-dic-2026, el usuario: «se puede mejorar el análisis?» y «sí» a descargar SigLIP2 large, 3,5 GB) «ojos»: SigLIP2
large 384 (google/siglip2-large-patch16-384, Apache 2.0) con frases sobre los OJOS en la misma cara a tamaño real.
Con 184 fotos dudosas de 3 eventos revisadas a mano (tests/datos/seleccion/borrosas_revisadas.tsv): las frases de
ojos separan mucho mejor que las de cara (AUC de los 3 eventos juntos 0,94 frente a 0,81) y el modelo large mejor que
el base en las más dudosas (validando con cada foto fuera, junto con lo de antes: 34 de 48 borrosas frente a 26 con
el base y 22 sin «ojos»). Calibrando solo con «30 nov» y la boda de zona 11, en «26 nov» (quince años de noche, ISO
alto) aparta 12 de 22 borrosas (antes 1) sin ninguna nítida. Probado y peor: el large con las frases de cara (22/48),
frases de «grano de noche» (AUC 0,60), medir la nitidez de la cara a 96-256 px (el ruido cuenta como detalle).

(7-dic-2026, el usuario: «define exactamente el modelo que me conviene») «cara»: SigLIP2 base (google, Apache 2.0, el
que trae CineCaptions) mirando la cara MÁS NÍTIDA a tamaño real: ¿borrosa? Se probaron con 102 fotos dudosas de «30 nov
2026» revisadas a mano (24 borrosas, 78 nítidas): CLIP L/14 en la foto (AUC 0,911), SigLIP2 en la cara (0,888), los dos
juntos (0,941: 16 de 24 borrosas con 2 errores, validando con cada foto fuera), CLIP en la cara (0,610), SigLIP2 en la
foto (0,520), Gemma 4 E4B (0,769) y E2B (0,798). Ganan CLIP en la foto + SigLIP2 en la cara (rawflow/seleccion.py).
"""
import argparse
import base64
import json
import struct
import sys

LADO = 224
TAM = LADO * LADO * 3
LOTE = 16
# (3-dic-2026) Medido con las 917 fotos de «30 nov 2026»: las probabilidades dependen de TODAS estas frases juntas
# (se reparten entre ellas): no cambiar ni quitar ninguna sin volver a calibrar los umbrales de rawflow/seleccion.py.
FRASES = [
    "a photo of an event with people", "a well composed photo of people at a party",
    "a detail photo of decorations, rings, flowers or a dress",
    "a photo where someone's back or shoulder blocks the camera",
    "a blurry out-of-focus object right in front of the lens blocking the view",
    "a photo of the floor or the ground", "an accidental photo of a wall or the ceiling", "a completely black photo",
    "an overexposed white photo", "a blurry photo with motion blur", "a photo of people seen from behind",
    "a photo with heads cut off by the frame",
]
BORROSA, SUELO, TECHO = 4, 5, 6
# (23-dic-2026) ¿Un beso o un abrazo? Suma de las tres primeras frente a todas (seleccion.CLOSE_COUPLE; no cambiar sin medir)
MOMENTOS = [
    "a bride and groom kissing on the lips", "a couple kissing", "a couple hugging tightly",
    "a couple smiling and looking at each other", "a couple standing side by side posing", "putting a wedding ring on a finger",
    "cutting a wedding cake", "feeding cake to each other", "a toast with glasses, people drinking", "a couple dancing",
    "a group photo of people posing", "a bride walking down the aisle", "a person putting on makeup", "a bride getting dressed",
    "a priest at the altar", "throwing the bouquet", "sparklers at night", "a person crying",
]
JUNTOS = 3
# (7-dic-2026) SigLIP2 en la cara: las 6 frases juntas, igual que en la calibración (no cambiar sin recalibrar)
CARA_NITIDA = ["a sharp photo of a face", "a crisp, in-focus portrait photo", "a detailed close-up of a face, in focus"]
CARA_BORROSA = ["a blurry photo of a face", "an out-of-focus portrait photo", "a motion-blurred photo of a person"]
# (7-dic-2026) SigLIP2 large en la misma cara a 384: ¿los ojos nítidos o borrosos? (no cambiar sin recalibrar)
LADO_L = 384
TAM_L = LADO_L * LADO_L * 3
# (15-dic-2026) DINOv2 small (facebook/dinov2-small, Apache 2.0) con la foto ENTERA a 224 × 336 (bit 4; bit 8 =
# vertical): la huella de «la misma toma», la MEDIA de los parches (no el CLS), normalizada (ImageNet). Medido en
# «14 NOV REU» con las 42 repetidas que apartó el fotógrafo: separa su pareja de las tomas seguidas que se quedaron
# con AUC 0,980 (CLIP L/14 0,928, MobileNet 0,945; el CLS de DINOv2 0,925; DINOv2 base 0,977, cuatro veces más grande).
DINO_TAM = 224 * 336 * 3
DINO_MEDIA, DINO_DESV = [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]
OJOS_NITIDOS = ["a photo where the eyes are in sharp focus", "crisp eyelashes and sharp eyes"]
OJOS_BORROSOS = ["a photo where the eyes are blurry", "out of focus, soft eyes"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelo", required=True)
    ap.add_argument("--siglip", default="")
    ap.add_argument("--siglip_l", default="")
    ap.add_argument("--dino", default="")
    ap.add_argument("--cpu", action="store_true")
    a = ap.parse_args()
    import os
    os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
    import numpy as np
    import torch
    from transformers import CLIPModel, CLIPTokenizer
    mps = getattr(torch.backends, "mps", None)
    disp = ("cpu" if a.cpu else "cuda" if torch.cuda.is_available()      # (5.01) «mps»: la GPU del Mac (ia_mac.py)
            else "mps" if mps is not None and mps.is_available() else "cpu")
    tipo = torch.float16 if disp in ("cuda", "mps") else torch.float32
    m = CLIPModel.from_pretrained(a.modelo, dtype=tipo).to(disp).eval()
    tok = CLIPTokenizer.from_pretrained(a.modelo)
    media = torch.tensor([0.48145466, 0.4578275, 0.40821073], device=disp).view(1, 3, 1, 1)
    desv = torch.tensor([0.26862954, 0.26130258, 0.27577711], device=disp).view(1, 3, 1, 1)

    def norm(x):
        x = getattr(x, "pooler_output", x).float()
        return x / x.norm(dim=-1, keepdim=True)

    with torch.no_grad():
        t = tok(FRASES, padding=True, return_tensors="pt").to(disp)
        txt = norm(m.get_text_features(**t))
        t = tok(MOMENTOS, padding=True, return_tensors="pt").to(disp)
        txtm = norm(m.get_text_features(**t))
    sg = None
    if a.siglip:
        try:
            from transformers import AutoModel, AutoTokenizer
            sg = AutoModel.from_pretrained(a.siglip, dtype=tipo).to(disp).eval()
            stok = AutoTokenizer.from_pretrained(a.siglip)
            with torch.no_grad():
                t = stok(CARA_NITIDA + CARA_BORROSA, padding="max_length", max_length=64, return_tensors="pt").to(disp)
                stxt = norm(sg.get_text_features(**t))
        except Exception:  # noqa: BLE001  (sin SigLIP: solo CLIP, como antes)
            sg = None
    sl = None
    if a.siglip_l:
        try:
            from transformers import AutoModel, AutoTokenizer
            sl = AutoModel.from_pretrained(a.siglip_l, dtype=tipo).to(disp).eval()
            ltok = AutoTokenizer.from_pretrained(a.siglip_l)
            with torch.no_grad():
                t = ltok(OJOS_NITIDOS + OJOS_BORROSOS, padding="max_length", max_length=64, return_tensors="pt").to(disp)
                ltxt = norm(sl.get_text_features(**t))
        except Exception:  # noqa: BLE001  (sin el large: sin «ojos», como antes)
            sl = None
    dn = None
    if a.dino:
        try:
            from transformers import AutoModel
            dn = AutoModel.from_pretrained(a.dino, dtype=tipo).to(disp).eval()
            dmedia = torch.tensor(DINO_MEDIA, device=disp).view(1, 3, 1, 1)
            ddesv = torch.tensor(DINO_DESV, device=disp).view(1, 3, 1, 1)
        except Exception:  # noqa: BLE001  (sin DINOv2: las repetidas con CLIP, como antes)
            dn = None
    if disp == "cuda":
        torch.cuda.empty_cache()
    out = sys.stdout
    out.write("LISTO %s\n" % disp)
    out.flush()
    ent = sys.stdin.buffer

    def lote(ids, imgs, caras, ojos, enteras):
        with torch.no_grad():
            x = torch.from_numpy(np.stack(imgs)).to(disp).permute(0, 3, 1, 2).float() / 255
            e = norm(m.get_image_features(pixel_values=((x - media) / desv).to(tipo)))
            p = (100 * e @ txt.T).softmax(dim=-1).cpu()
            pm = (100 * e @ txtm.T).softmax(dim=-1)[:, :JUNTOS].sum(dim=-1).cpu()
            hue = [base64.b64encode(v.astype(np.float16).tobytes()).decode("ascii") for v in e.cpu().numpy()]
            pc = {}
            hay = [k for k, c in enumerate(caras) if c is not None]
            if sg is not None and hay:                   # SigLIP2: la cara a tamaño real, (x - 0,5) / 0,5
                x = torch.from_numpy(np.stack([caras[k] for k in hay])).to(disp).permute(0, 3, 1, 2).float() / 255
                e = norm(sg.get_image_features(pixel_values=((x - 0.5) / 0.5).to(tipo)))
                sc = 100 * e @ stxt.T
                n = len(CARA_NITIDA)
                v = torch.sigmoid(sc[:, n:].mean(dim=1) - sc[:, :n].mean(dim=1)).cpu()
                pc = {k: round(float(q), 4) for k, q in zip(hay, v)}
            po = {}
            hay = [k for k, c in enumerate(ojos) if c is not None]
            if sl is not None and hay:                   # SigLIP2 large: los ojos (nota «borrosos» − «nítidos»)
                x = torch.from_numpy(np.stack([ojos[k] for k in hay])).to(disp).permute(0, 3, 1, 2).float() / 255
                e = norm(sl.get_image_features(pixel_values=((x - 0.5) / 0.5).to(tipo)))
                sc = 100 * e @ ltxt.T
                n = len(OJOS_NITIDOS)
                v = (sc[:, n:].mean(dim=1) - sc[:, :n].mean(dim=1)).cpu()
                po = {k: round(float(q), 3) for k, q in zip(hay, v)}
            pd = {}
            if dn is not None:                           # DINOv2: horizontales y verticales por separado (otro tamaño)
                for vert in (False, True):
                    hay = [k for k, c in enumerate(enteras) if c is not None and (c.shape[0] > c.shape[1]) == vert]
                    if not hay:
                        continue
                    x = torch.from_numpy(np.stack([enteras[k] for k in hay])).to(disp).permute(0, 3, 1, 2).float() / 255
                    h = dn(pixel_values=((x - dmedia) / ddesv).to(tipo)).last_hidden_state[:, 1:].mean(dim=1)
                    h = norm(h).cpu().numpy()
                    for k, v in zip(hay, h):
                        pd[k] = base64.b64encode(v.astype(np.float16).tobytes()).decode("ascii")
        if disp == "cuda":                              # (7-dic-2026) lo de los cálculos se devuelve: con todo
            torch.cuda.empty_cache()                     # reservado el proceso llegaba a 7,2 GB y Gemma no cabía
        for k, (i, v) in enumerate(zip(ids, p)):
            d = {"i": i, "borrosa": round(float(v[BORROSA]), 4), "suelo": round(float(v[SUELO]), 4),
                 "techo": round(float(v[TECHO]), 4), "emb": hue[k], "beso": round(float(pm[k]), 4)}
            if k in pc:
                d["cara"] = pc[k]
            if k in po:
                d["ojos"] = po[k]
            if k in pd:
                d["dino"] = pd[k]
            out.write(json.dumps(d) + "\n")
        out.flush()

    ids, imgs, caras, ojos, enteras = [], [], [], [], []
    while True:
        cab = ent.read(4)
        if len(cab) < 4:
            break
        datos = ent.read(TAM + 1)
        if len(datos) < TAM + 1:
            break
        cara = ojo = None
        if datos[TAM] & 1:                               # bit 1: detrás viene la cara a 224
            dc = ent.read(TAM)
            if len(dc) < TAM:
                break
            cara = np.frombuffer(dc, np.uint8).reshape(LADO, LADO, 3)
        if datos[TAM] & 2:                               # bit 2: y la misma cara a 384 (SigLIP2 large)
            dc = ent.read(TAM_L)
            if len(dc) < TAM_L:
                break
            ojo = np.frombuffer(dc, np.uint8).reshape(LADO_L, LADO_L, 3)
        entera = None
        if datos[TAM] & 4:                               # bit 4: y la foto entera para DINOv2 (bit 8: vertical)
            dc = ent.read(DINO_TAM)
            if len(dc) < DINO_TAM:
                break
            entera = np.frombuffer(dc, np.uint8).reshape((336, 224, 3) if datos[TAM] & 8 else (224, 336, 3))
        ids.append(struct.unpack("<I", cab)[0])
        imgs.append(np.frombuffer(datos[:TAM], np.uint8).reshape(LADO, LADO, 3))
        caras.append(cara)
        ojos.append(ojo)
        enteras.append(entera)
        if len(ids) >= LOTE:
            lote(ids, imgs, caras, ojos, enteras)
            ids, imgs, caras, ojos, enteras = [], [], [], [], []
    if ids:
        lote(ids, imgs, caras, ojos, enteras)


if __name__ == "__main__":
    main()
