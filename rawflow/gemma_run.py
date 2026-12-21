"""Ayudante de la Selección IA en Windows: Gemma 4 E4B (Google, Apache 2.0) mira cada foto ENTERA y dice qué le pasa,
como un fotógrafo que revisa antes de entregar. Corre en la GPU con el Python y la Gemma 4 E4B de la IA local de
RawFlow (rawflow/ia_mac.py; modelos en %LOCALAPPDATA%/RawFlow/modelos). Hasta el 11-dic-2026 usaba el Python y la
cache de Hugging Face de CineCaptions / Tráiler automático; ya no. No va dentro de RawFlow.exe. Lo arranca
rawflow/gemma_win.py.

    python gemma_run.py --modelo <carpeta de Gemma 4 E4B>

Entrada (stdin, binario): por foto, 4 bytes (número) + 2 + 2 bytes (alto, ancho; little-endian) + alto×ancho×3 bytes
RGB, YA del tamaño que pide Gemma (gemma_win.tamano: así el procesador no redimensiona y no hace falta Pillow, que la
IA local no instala).
Salida (stdout): «LISTO <dispositivo>» al cargar y luego una línea JSON por foto: {"i", "p": [A, B, C, D, E, F, G]},
la probabilidad de cada letra de PREGUNTA en la primera palabra de la respuesta. Termina cuando RawFlow cierra la
entrada. No lee ni escribe fotos.

(7-dic-2026, el usuario: «pule más el análisis más profundo, agrega otra IA local para que analice más las tomas y
mejore el análisis de descarte») Medido con las 596 JPG de «28 NOV BODA/FOTOS FINALES» (0,29 s por foto en la RTX
5070 Ti, de 8 en 8) y 873 fotos ENTREGADAS de dos eventos («14 NOV ZONA 11 BODA», «14 NOV REU»): la letra B (borrosa)
encuentra fotos movidas o con el foco en otra cosa que lo de antes dejaba pasar (la novia movida, el foco en la
planta y no en la cara…), mirándolas a tamaño real. Las demás letras se equivocan demasiado (el vestido colgado como
«pared», los ojos cerrados del maquillaje): se guardan pero no deciden nada. Con unas instrucciones más largas
(«los detalles son buenos»…) separaba PEOR: no cambiar PREGUNTA sin volver a medir (seleccion.GEMMA_*).
"""
import argparse
import json
import queue
import struct
import sys
import threading

LOTE = 8
PREGUNTA = (
    "You are a strict professional wedding photographer culling photos before delivering them to the client. "
    "Classify this photo with ONE letter:\n"
    "A = good photo, worth delivering\n"
    "B = blurry, out of focus or motion blurred (the main people are not sharp)\n"
    "C = a main person has eyes closed or is blinking\n"
    "D = accidental shot: floor, ground, ceiling, wall, or nothing intentional\n"
    "E = too dark or blown out: faces cannot be seen\n"
    "F = badly framed: heads cut off, or someone/something blocking the main subject\n"
    "G = bad moment: awkward face, mid-blink, mid-speech, eating, people not ready\n"
    "Answer with only the letter.")
LETRAS = "ABCDEFG"
PATCH, POOL, MAX_TROZOS = 16, 3, 280 * 9     # los de processor_config.json de Gemma 4 E4B
# (7-dic-2026) Medido en la RTX 5070 Ti: 9,0 GB cargada y 9,6 GB de pico con 8 fotos. Con CLIP y los dos SigLIP a la
# vez (≈3,5 GB) la tarjeta de 16 GB va justa: si no hay sitio, Gemma no arranca y la selección sigue sin ella (con
# la memoria de video llena, Windows la pasa a la RAM y el análisis de 596 fotos tardaba más de 15 minutos)
TARJETA_GB = 15.0
NECESITA_GB = 10.0
MARGEN_GB = 0.8
MAC_RAM_GB = 23.5        # (5.01, Mac) memoria total mínima: Gemma ≈10 GB más Vision, CLIP, RawFlow y macOS
CPU = [False]            # --cpu: solo para probar sin GPU


class SinMemoria(RuntimeError):
    pass


def entradas(tok, texto, imgs, np):
    """Lo que el procesador de Gemma 4 (Gemma4Processor + Gemma4ImageProcessorPil) prepara, sin Pillow: cada foto (ya de
    su tamaño, gemma_win.tamano) en trozos de 16×16 px con su posición, y el texto con un «<|image|>» por cada trozo
    de 3×3 entre <|image> e <image|>. Comprobado igual, número a número, que el procesador de transformers 5.24."""
    pv, pos, textos = [], [], []
    for im in imgs:
        h, w = im.shape[:2]
        ph, pw = h // PATCH, w // PATCH
        x = (im.astype(np.float32) / 255.0).transpose(2, 0, 1)
        x = x.reshape(3, ph, PATCH, pw, PATCH).transpose(1, 3, 2, 4, 0).reshape(ph * pw, -1)
        gx, gy = np.meshgrid(np.arange(pw), np.arange(ph), indexing="xy")
        p = np.stack([gx, gy], axis=-1).reshape(ph * pw, 2)
        falta = MAX_TROZOS - x.shape[0]
        if falta > 0:
            x = np.pad(x, ((0, falta), (0, 0)))
            p = np.pad(p, ((0, falta), (0, 0)), constant_values=-1)
        pv.append(x)
        pos.append(p)
        n = ph * pw // (POOL * POOL)
        textos.append(texto.replace(tok.image_token, tok.boi_token + tok.image_token * n + tok.eoi_token))
    e = tok(textos, return_tensors="pt", padding=True, add_special_tokens=False)
    return e, np.stack(pv), np.stack(pos)


def cargar(ruta):
    """Modelo y tokenizador. La tabla «per-layer» (2,8 GB) y el audio se quedan en la RAM, como en Tráiler automático;
    lo demás va a la GPU (≈9 GB)."""
    import os
    import torch
    from transformers import AutoModelForImageTextToText, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(ruta)
    plantilla = tok.chat_template
    jinja = os.path.join(ruta, "chat_template.jinja")
    if not plantilla and os.path.exists(jinja):
        with open(jinja, encoding="utf-8") as f:
            plantilla = f.read()
    tok.padding_side = "left"
    texto = tok.apply_chat_template([{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": PREGUNTA}]}],
                                    tokenize=False, add_generation_prompt=True, chat_template=plantilla)
    if isinstance(texto, list):
        texto = texto[0]
    if texto.count(tok.image_token) != 1:
        raise RuntimeError("la plantilla de Gemma no trae el sitio de la imagen")
    mps = getattr(torch.backends, "mps", None)
    if CPU[0]:                                   # (pruebas) sin GPU
        disp, dtype = "cpu", torch.bfloat16
    elif torch.cuda.is_available():
        disp = "cuda:0"
        libre, total = (x / 2**30 for x in torch.cuda.mem_get_info())
        if total < TARJETA_GB:                   # con CLIP a la vez no cabe (CLIP arranca a la par y no lo vería)
            raise SinMemoria("tarjeta de %.0f GB" % total)
        if libre < NECESITA_GB:                  # otra cosa ocupa la tarjeta (DaVinci renderizando…): sin Gemma
            raise SinMemoria("%.1f GB libres de video" % libre)
        dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    elif mps is not None and mps.is_available():
        # (5.01) el Mac (rawflow/ia_mac.py): la memoria es la misma para todo. Gemma pide ≈10 GB que estén LIBRES:
        # si no, macOS pasaría memoria al disco y todo iría lentísimo (lo mismo que con la tarjeta en Windows)
        disp = "mps"
        import psutil
        vm = psutil.virtual_memory()
        if vm.total / 2**30 < MAC_RAM_GB:
            raise SinMemoria("Mac de %.0f GB de memoria" % (vm.total / 2**30))
        if vm.available / 2**30 < NECESITA_GB + MARGEN_GB:
            raise SinMemoria("%.1f GB de memoria libres" % (vm.available / 2**30))
        try:
            torch.zeros(1, dtype=torch.bfloat16, device="mps")
            dtype = torch.bfloat16
        except Exception:  # noqa: BLE001  (macOS 13: sin bfloat16 en la GPU)
            dtype = torch.float16
    else:
        raise RuntimeError("sin GPU")
    m = AutoModelForImageTextToText.from_pretrained(ruta, dtype=dtype, device_map="cpu").eval()
    lm = m.model.language_model
    tabla = lm.embed_tokens_per_layer

    class EnRam(torch.nn.Module):
        def __init__(self, t):
            super().__init__()
            self.t = t

        def forward(self, ids, *a, **k):
            return self.t(ids.to("cpu"), *a, **k).to(disp)
    for nombre, hijo in list(lm.named_children()):
        if nombre != "embed_tokens_per_layer":
            hijo.to(disp)
    lm.embed_tokens_per_layer = EnRam(tabla)
    m.lm_head.to(disp)
    for nombre, hijo in list(m.model.named_children()):
        if nombre != "language_model" and "audio" not in nombre:
            hijo.to(disp)
    type(m).device = property(lambda s: torch.device(disp))
    torch.set_num_threads(2)                     # lo pesado va en la GPU (como en Tráiler automático)
    libre = torch.cuda.mem_get_info()[0] / 2**30 if disp.startswith("cuda") else MARGEN_GB
    if libre < MARGEN_GB:                        # cargada no queda sitio para trabajar: Windows pasaría la memoria
        raise SinMemoria("quedan %.1f GB libres de video" % libre)   # a la RAM y TODO iría lentísimo
    return torch, m, tok, texto, disp, dtype


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelo", required=True)
    ap.add_argument("--cpu", action="store_true")
    a = ap.parse_args()
    CPU[0] = a.cpu
    import os
    os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
    import numpy as np
    try:
        torch, m, tok, texto, disp, dtype = cargar(a.modelo)
    except SinMemoria as e:
        sys.stdout.write("AVISO no cabe en %s (%s)\n" % ("la memoria del Mac" if sys.platform == "darwin"
                                                          else "la tarjeta de video", e))
        sys.stdout.flush()
        return
    ids_letra = [tok.encode(c, add_special_tokens=False)[0] for c in LETRAS]
    if disp.startswith("cuda"):
        sys.stderr.write("memoria de video: %.1f GB al cargar\n" % (torch.cuda.memory_allocated() / 2**30))
    out = sys.stdout
    out.write("LISTO %s\n" % disp)
    out.flush()
    ent = sys.stdin.buffer
    q: "queue.Queue" = queue.Queue(maxsize=4 * LOTE)

    def leer():                                  # en otro hilo: la GPU no espera a la tubería
        try:
            while True:
                cab = ent.read(8)
                if len(cab) < 8:
                    break
                i, h, w = struct.unpack("<IHH", cab)
                datos = ent.read(h * w * 3)
                if len(datos) < h * w * 3:
                    break
                q.put((i, np.frombuffer(datos, np.uint8).reshape(h, w, 3)))
        finally:
            q.put(None)
    threading.Thread(target=leer, daemon=True).start()

    def lote(trozo):
        t, pv, pos = entradas(tok, texto, [im for _, im in trozo], np)
        e = {"input_ids": t["input_ids"].to(disp), "attention_mask": t["attention_mask"].to(disp),
             "mm_token_type_ids": (t["input_ids"] == tok.image_token_id).long().to(disp),
             "pixel_values": torch.from_numpy(pv).to(disp, dtype), "image_position_ids": torch.from_numpy(pos).to(disp)}
        with torch.inference_mode():                 # solo la palabra siguiente (con todas: +1,7 GB por lote de 8)
            p = torch.softmax(m(**e, logits_to_keep=1).logits[:, -1, :].float(), -1)[:, ids_letra].cpu()
        for (i, _), fila in zip(trozo, p):
            out.write(json.dumps({"i": i, "p": [round(float(v), 4) for v in fila]}) + "\n")
        out.flush()

    fin = False
    pico: list = []
    while not fin:
        x = q.get()
        if x is None:
            break
        trozo = [x]
        while len(trozo) < LOTE:                 # lo que ya esté esperando va en el mismo lote
            try:
                x = q.get(timeout=0.05)
            except queue.Empty:
                break
            if x is None:
                fin = True
                break
            trozo.append(x)
        try:
            lote(trozo)
            if not pico and disp.startswith("cuda"):
                pico.append(torch.cuda.max_memory_allocated() / 2**30)
                sys.stderr.write("memoria de video: %.1f GB de pico con %d fotos\n" % (pico[0], len(trozo)))
                sys.stderr.flush()
        except Exception:  # noqa: BLE001  (un lote que no entra en la memoria: de una en una)
            for t in trozo:
                try:
                    lote([t])
                except Exception:  # noqa: BLE001
                    pass


if __name__ == "__main__":
    main()
