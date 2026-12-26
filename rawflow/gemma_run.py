"""Ayudante de la Selección IA en Windows: Gemma 4 E4B (Google, Apache 2.0) mira cada foto ENTERA y dice qué le pasa,
como un fotógrafo que revisa antes de entregar. Corre en la GPU con el Python y la Gemma 4 E4B de la IA local de
RawFlow (rawflow/ia_mac.py; modelos en la carpeta de RawFlow). Hasta el 11-dic-2026 usaba el Python y la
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

(24-dic-2026, el usuario: «mejora todas las IAs y su rendimiento») Los pesos van del disco a la tarjeta sin pasar por la
RAM y mientras se cargan las librerías (Pesos), y cada lote se prepara con la tarjeta ocupada en el anterior. Las
respuestas, idénticas en 160 fotos (24 y 25-dic-2026).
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


def tarjeta(torch) -> tuple:
    """(dispositivo, tipo de número) donde cabe Gemma. SinMemoria si no cabe."""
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
    return disp, dtype


def abre_pesos(f: str) -> tuple:
    """({nombre: (tipo, forma, principio, fin)}, bytes) de un .safetensors, con el archivo mapeado en SOLO LECTURA: nada pasa a la RAM hasta que se
    toca y Windows no aparta nada por él. (25-dic-2026) safetensors lo abre «por si se escribe», y Windows le reservaba sus 15 GB mientras
    alguna tabla siguiera en el archivo, o sea, todo el rato: 31,5 GB comprometidos en vez de los 20 de antes, con DxO trabajando al lado."""
    import numpy as np
    with open(f, "rb") as h:
        n = int.from_bytes(h.read(8), "little")
        ficha = json.loads(h.read(n))
    ficha.pop("__metadata__", None)
    return ({k: (d["dtype"], tuple(d["shape"]), 8 + n + d["data_offsets"][0], 8 + n + d["data_offsets"][1]) for k, d in ficha.items()},
            np.asarray(np.memmap(f, np.uint8, "r")))


class Pesos(threading.Thread):
    """Lee los pesos en otro hilo, directos a la tarjeta. La tabla «per-layer» (5,3 GB: cada foto usa unas pocas filas) y
    el audio (no se usa) se quedan en el archivo: Windows solo trae a la RAM lo que se toque."""

    TIPOS = {"BF16": ("<u2", "bfloat16"), "F16": ("<f2", "float16"), "F32": ("<f4", "float32"), "I64": ("<i8", "int64"), "I32": ("<i4", "int32"),
             "U8": ("u1", "uint8"), "BOOL": ("?", "bool")}

    def __init__(self, ruta, disp):
        super().__init__(daemon=True)
        self.ruta, self.disp, self.sd, self.error = ruta, disp, {}, None
        self.start()

    def run(self):
        import os
        import warnings
        try:
            import torch
            warnings.filterwarnings("ignore", message="The given NumPy array is not writ")     # (nadie escribe en ellos)
            ficha, m = abre_pesos(os.path.join(self.ruta, "model.safetensors"))
            for k, (tipo, forma, a, b) in sorted(ficha.items(), key=lambda x: x[1][2]):         # (en el orden del archivo: el disco, del tirón)
                np_t, t = self.TIPOS[tipo]
                x = torch.from_numpy(m[a:b].view(np_t)).view(getattr(torch, t)).reshape(forma)
                self.sd[k] = x if "embed_tokens_per_layer" in k or "audio" in k else x.to(self.disp)
        except Exception as e:  # noqa: BLE001  (lo decide montar())
            self.error, self.sd = e, {}


def montar(ruta, dtype, pesos):
    """El modelo con los pesos ya leídos, o None si algo no cuadra (otra versión con otros nombres): se carga como siempre."""
    import torch
    m = None
    try:
        from accelerate import init_empty_weights
        from transformers import AutoConfig, AutoModelForImageTextToText
        with init_empty_weights(include_buffers=False):          # (los buffers no vienen en el archivo: se calculan)
            m = AutoModelForImageTextToText.from_config(AutoConfig.from_pretrained(ruta), dtype=dtype)
    except Exception:  # noqa: BLE001
        pass
    pesos.join()
    if isinstance(pesos.error, torch.OutOfMemoryError):
        raise SinMemoria("se llenó al cargar")
    sd, pesos.sd = pesos.sd, {}
    try:
        if m is None or not sd or any(v.is_floating_point() and v.dtype != dtype for v in sd.values()):
            return None
        faltan = set(m.load_state_dict(sd, strict=False, assign=True).missing_keys)
        m.tie_weights()                                          # (lm_head es la misma tabla que embed_tokens)
        if (faltan - {"lm_head.weight"} or m.lm_head.weight is not m.model.language_model.embed_tokens.weight
                or any(x.is_meta for x in m.parameters())):
            return None
        return m.eval()
    except Exception:  # noqa: BLE001
        return None


def cargar(ruta):
    """Modelo y tokenizador. La tabla «per-layer» y el audio se quedan fuera de la GPU, como en Tráiler automático; lo
    demás va a la GPU (≈9 GB)."""
    import os
    import torch
    disp, dtype = tarjeta(torch)
    # (los pesos vienen en bfloat16: con otro tipo, o sin tarjeta NVIDIA, como siempre)
    pesos = Pesos(ruta, disp) if disp.startswith("cuda") and dtype == torch.bfloat16 else None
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
    m = montar(ruta, dtype, pesos) if pesos is not None else None
    if m is None:
        if pesos is not None:
            torch.cuda.empty_cache()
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
    os.environ["USE_HUB_KERNELS"] = "0"               # (ver clip_run.py)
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
    q: queue.Queue = queue.Queue(maxsize=4 * LOTE)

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

    def lote(trozo, listas=None):
        t, pv, pos = listas or entradas(tok, texto, [im for _, im in trozo], np)
        e = {"input_ids": t["input_ids"].to(disp), "attention_mask": t["attention_mask"].to(disp),
             "mm_token_type_ids": (t["input_ids"] == tok.image_token_id).long().to(disp),
             "pixel_values": torch.from_numpy(pv).to(disp, dtype), "image_position_ids": torch.from_numpy(pos).to(disp)}
        with torch.inference_mode():                 # solo la palabra siguiente (con todas: +1,7 GB por lote de 8)
            p = torch.softmax(m(**e, logits_to_keep=1).logits[:, -1, :].float(), -1)[:, ids_letra].cpu()
        for (i, _), fila in zip(trozo, p):
            out.write(json.dumps({"i": i, "p": [round(float(v), 4) for v in fila]}) + "\n")
        out.flush()

    listos: queue.Queue = queue.Queue(maxsize=2)

    def preparar():                              # en otro hilo: el lote siguiente se prepara mientras la GPU trabaja
        fin = False
        try:
            while not fin:
                x = q.get()
                if x is None:
                    break
                trozo = [x]
                while len(trozo) < LOTE:         # lo que ya esté esperando va en el mismo lote
                    try:
                        x = q.get(timeout=0.05)
                    except queue.Empty:
                        break
                    if x is None:
                        fin = True
                        break
                    trozo.append(x)
                try:
                    listas = entradas(tok, texto, [im for _, im in trozo], np)
                except Exception:  # noqa: BLE001  (una foto rara: lote() lo intenta otra vez y, si no, de una en una)
                    listas = None
                listos.put((trozo, listas))
        finally:
            listos.put(None)
    threading.Thread(target=preparar, daemon=True).start()
    pico: list = []
    while (x := listos.get()) is not None:
        trozo, listas = x
        try:
            lote(trozo, listas)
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
