"""Huellas DINOv2 small para el nivelado (17-dic-2026). Corre en el Python de la IA local de RawFlow (con PyTorch):

    python nivelar_dino_run.py --dino <carpeta de DINOv2 small> --entrada fotos.npz --salida huellas.npy

fotos.npz: "h" (N1, 224, 336, 3) y "v" (N2, 336, 224, 3) en RGB uint8 (la vista previa de 256 px llevada a ese tamaño
por nivelar.py), "ih" e "iv" con el número de cada una. Escribe (N, 384) float32: la media de los parches de la
última capa, normalizada (la misma huella con la que se aprendió nivelar_modelo_dino.py). En float32 también en la
tarjeta gráfica (sin TF32): con float16 la huella cambia un poco y el modelo se aprendió en float32."""
import argparse
import sys

import numpy as np


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dino", required=True)
    ap.add_argument("--entrada", required=True)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--cpu", action="store_true")
    a = ap.parse_args()
    import os
    os.environ["USE_HUB_KERNELS"] = "0"               # (ver clip_run.py)
    import torch
    from transformers import AutoModel
    disp = "cuda" if torch.cuda.is_available() and not a.cpu else "cpu"
    if disp == "cuda":
        torch.backends.cuda.matmul.allow_tf32 = False
        torch.backends.cudnn.allow_tf32 = False
    else:
        torch.set_num_threads(4)
    m = AutoModel.from_pretrained(a.dino).to(disp).eval()
    media = torch.tensor([0.485, 0.456, 0.406], device=disp).view(1, 3, 1, 1)
    desv = torch.tensor([0.229, 0.224, 0.225], device=disp).view(1, 3, 1, 1)
    d = np.load(a.entrada)
    n = len(d["ih"]) + len(d["iv"])
    out = np.zeros((n, 384), np.float32)
    with torch.no_grad():
        for fotos, idx in ((d["h"], d["ih"]), (d["v"], d["iv"])):
            for i in range(0, len(idx), 32):
                x = torch.from_numpy(np.ascontiguousarray(fotos[i:i + 32])).to(disp).permute(0, 3, 1, 2).float() / 255
                h = m(pixel_values=(x - media) / desv).last_hidden_state[:, 1:].mean(dim=1)
                h = h / h.norm(dim=-1, keepdim=True)
                out[idx[i:i + 32]] = h.cpu().numpy()
    np.save(a.salida, out)
    print(f"OK {n} {disp}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
