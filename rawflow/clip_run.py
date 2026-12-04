"""Ayudante de la Selección IA en Windows: CLIP ViT-L/14 (openai, MIT) en la GPU, con el Python de CineCaptions
(motor_qwen: PyTorch + transformers), el mismo CLIP que usa Tráiler automático. Lo arranca rawflow/clip_win.py.

    python clip_run.py --modelo <carpeta de CLIP L/14>

Entrada (stdin, binario): por foto, 4 bytes (número, little-endian) + 224×224×3 bytes RGB (el recorte central que
prepara RawFlow). Salida (stdout): «LISTO» al cargar y luego una línea JSON por foto: {"i", "borrosa", "suelo"}
(probabilidades 0-1 de las frases de abajo). Termina cuando RawFlow cierra la entrada. No lee ni escribe fotos.
"""
import argparse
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
BORROSA, SUELO = 4, 5


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelo", required=True)
    ap.add_argument("--cpu", action="store_true")
    a = ap.parse_args()
    import numpy as np
    import torch
    from transformers import CLIPModel, CLIPTokenizer
    disp = "cuda" if torch.cuda.is_available() and not a.cpu else "cpu"
    tipo = torch.float16 if disp == "cuda" else torch.float32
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
    out = sys.stdout
    out.write("LISTO %s\n" % disp)
    out.flush()
    ent = sys.stdin.buffer

    def lote(ids, imgs):
        with torch.no_grad():
            x = torch.from_numpy(np.stack(imgs)).to(disp).permute(0, 3, 1, 2).float() / 255
            e = norm(m.get_image_features(pixel_values=((x - media) / desv).to(tipo)))
            p = (100 * e @ txt.T).softmax(dim=-1).cpu()
        for i, v in zip(ids, p):
            out.write(json.dumps({"i": i, "borrosa": round(float(v[BORROSA]), 4), "suelo": round(float(v[SUELO]), 4)})
                      + "\n")
        out.flush()

    ids, imgs = [], []
    while True:
        cab = ent.read(4)
        if len(cab) < 4:
            break
        datos = ent.read(TAM)
        if len(datos) < TAM:
            break
        ids.append(struct.unpack("<I", cab)[0])
        imgs.append(np.frombuffer(datos, np.uint8).reshape(LADO, LADO, 3))
        if len(ids) >= LOTE:
            lote(ids, imgs)
            ids, imgs = [], []
    if ids:
        lote(ids, imgs)


if __name__ == "__main__":
    main()
