"""Ayudante de las etiquetas de las fotos finales (17-dic-2026, el usuario: «sigue puliendo los análisis y metadatos y
clasificación, todo más detallado» → «Etiquetas en las fotos»). Corre con el Python de la IA local (rawflow/ia_mac.py)
y CLIP L/14: dice en qué momento del evento está cada foto. Lo arranca rawflow/etiquetas.py.

    python etiquetas_run.py --modelo <carpeta de CLIP L/14> --entrada <lista.txt> --salida <salida.json> [--lugar <pesos.json>]
                            [--textos <archivo.npz>] [--cpu]

Entrada: un .txt (UTF-8) con una ruta de JPEG por línea. Salida: JSON {"momentos": [...], "p": [[…], …]} con la
probabilidad de cada momento por foto (en el orden de la lista; null si no se pudo leer). Lee las fotos, no las cambia.
Con --lugar (modelos/lugar_clip.json, ver partes.py), además "lugar": la probabilidad de cada sitio del evento por foto.
Con --textos guarda ahí las huellas de las frases, que son siempre las mismas (ver clip_run.py).

(24-dic-2026) Las fotos se abren HILOS a la vez, con un par de lotes por delante de la tarjeta: antes, de una en una, la
tarjeta se pasaba casi todo el rato esperando a que se abriera el JPEG.

Cada momento son varias frases; su nota es la media de las suyas (CLIP, ×100) y luego softmax entre momentos. La foto
va ENTERA (rellena a cuadrado con gris, sin recortar): en las finales lo importante puede estar en un borde.
Medido el 17-dic-2026 con las 423 finales de «Boda - 12 dic 2026», revisadas a ojo en hojas de contacto: con 0,5 o más
(el 76 % de las fotos) acierta casi siempre; por debajo se mezclan baile, felicitaciones y retratos. Sin «Felicitaciones»
los abrazos salían como «Baile» (122 de 183). No cambiar las frases sin volver a mirarlo (etiquetas.MOMENTO_MIN).
"""
import argparse
import json
import sys

MOMENTOS = {
    "Preparativos": ["a bride getting her makeup done", "a woman having her hair styled before a wedding",
                     "a groom getting dressed, tying his tie", "a girl in a bathrobe getting ready in a hotel room",
                     "a dress hanging by the window before the wedding"],
    "Detalles": ["a close-up photo of wedding rings", "a close-up of a bouquet of flowers",
                 "a close-up of decorations on a table", "a close-up photo of shoes and jewelry",
                 "a detail photo of a wedding invitation", "a photo of a decorated cake", "a close-up of a hand with a ring"],
    "Ceremonia": ["a wedding ceremony inside a church", "a bride and groom at the altar in front of a priest",
                  "guests sitting in church pews during a mass", "a priest giving a blessing at a religious ceremony",
                  "a couple exchanging rings at the altar", "a girl kneeling at the altar in a church"],
    "Retratos": ["a portrait of a bride in her white dress", "a romantic portrait of a bride and groom",
                 "a portrait of a quinceañera in a ball gown", "a posed portrait of a young woman in an elegant dress",
                 "a couple kissing in a romantic portrait"],
    "Familia y grupos": ["a posed group photo of a family", "a large group of people posing together for a photo",
                         "a group of friends posing and smiling at a party", "family members posing with the bride"],
    "Recepción": ["guests sitting at decorated tables in a reception hall", "an empty decorated banquet hall",
                  "people eating dinner at a party", "a decorated venue with lights and centerpieces"],
    "Baile": ["people dancing on a dance floor at a party", "a couple's first dance", "a girl dancing a waltz with her father",
              "a crowd dancing under colorful party lights", "a choreographed dance performance at a party"],
    "Felicitaciones": ["guests hugging and congratulating the bride", "a woman in a ball gown hugging a guest",
                       "an emotional embrace between family members at a party", "people greeting and hugging the couple"],
    "Brindis y pastel": ["people raising glasses for a toast", "a couple cutting the wedding cake",
                         "a girl cutting a big birthday cake"],
    "Sesión exterior": ["a couple posing outdoors in a garden", "a portrait session outdoors with trees and nature",
                        "a bride walking outside in a street", "an outdoor photo session at sunset"],
}
# (17-dic-2026) ¿Boda o XV años? En cada foto, la frase de «novia con novio» que más encaja menos la de «quinceañera»
# que más encaja («pareja» en la salida). Medido con 120 finales al azar de 5 eventos: fotos con más de 2 de diferencia
# en el XV del 13-dic (vestido marfil, el aviso de la memoria lo dio por «Boda» 10 de 10 veces) 21 %; en 4 bodas 52-72 %.
# Solo hay UN XV medido: etiquetas.py solo AVISA, no cambia el nombre del evento.
PAREJA = ["a bride and groom posing together as a couple", "a bride and groom kissing",
          "a man and a woman in wedding clothes holding hands", "a groom in a suit hugging his bride", "a just married couple"]
QUINCE = ["a teenage girl in a ball gown posing alone", "a young girl wearing a tiara", "a birthday cake with candles",
          "a teenage girl with her friends at her party", "a girl in a princess dress with her parents"]
LADO = 224
LOTE = 32
HILOS = 8            # fotos que se abren a la vez (como mucho, los núcleos del equipo)


def preparar(ruta, np, cv2):
    """La foto entera a 224 × 224 (relleno gris), RGB; None si no se puede leer."""
    try:
        im = cv2.imdecode(np.fromfile(ruta, np.uint8), cv2.IMREAD_REDUCED_COLOR_4)   # (fromfile: rutas con acentos)
    except (OSError, ValueError, cv2.error):
        return None
    if im is None:
        return None
    h, w = im.shape[:2]
    k = LADO / max(h, w)
    im = cv2.resize(im, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA)
    c = np.full((LADO, LADO, 3), 127, np.uint8)
    y, x = (LADO - im.shape[0]) // 2, (LADO - im.shape[1]) // 2
    c[y:y + im.shape[0], x:x + im.shape[1]] = im
    return cv2.cvtColor(c, cv2.COLOR_BGR2RGB)


def lotes(rutas, np, cv2):
    """[(número, foto preparada o None)] de LOTE en LOTE y en orden, abriendo HILOS fotos a la vez, hasta dos lotes por delante."""
    from collections import deque
    from concurrent.futures import ThreadPoolExecutor
    import os
    with ThreadPoolExecutor(max(1, min(HILOS, os.cpu_count() or 1))) as ex:
        cola = deque()
        for i0 in range(0, len(rutas), LOTE):
            cola.append([(i, ex.submit(preparar, r, np, cv2)) for i, r in enumerate(rutas[i0:i0 + LOTE], i0)])
            if len(cola) > 2:
                yield [(i, f.result()) for i, f in cola.popleft()]
        while cola:
            yield [(i, f.result()) for i, f in cola.popleft()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelo", required=True)
    ap.add_argument("--entrada", required=True)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--lugar", default="")
    ap.add_argument("--textos", default="")
    ap.add_argument("--cpu", action="store_true")
    a = ap.parse_args()
    import os
    os.environ["USE_HUB_KERNELS"] = "0"               # (ver clip_run.py)
    import numpy as np
    import cv2
    import torch
    import transformers
    from transformers import CLIPModel, CLIPTokenizer, CLIPVisionModelWithProjection
    from clip_run import clave_textos, guardar_textos, leer_textos, solo_vision       # (el de al lado: siempre van juntos)
    mps = getattr(torch.backends, "mps", None)
    disp = ("cpu" if a.cpu else "cuda" if torch.cuda.is_available()
            else "mps" if mps is not None and mps.is_available() else "cpu")
    tipo = torch.float16 if disp in ("cuda", "mps") else torch.float32
    media = torch.tensor([0.48145466, 0.4578275, 0.40821073], device=disp).view(1, 3, 1, 1)
    desv = torch.tensor([0.26862954, 0.26130258, 0.27577711], device=disp).view(1, 3, 1, 1)
    nombres = list(MOMENTOS)
    frases = [f for k in nombres for f in MOMENTOS[k]]
    de = [i for i, k in enumerate(nombres) for _ in MOMENTOS[k]]

    def norm(x):
        x = getattr(x, "pooler_output", x).float()
        return x / x.norm(dim=-1, keepdim=True)

    clave = clave_textos((a.modelo,), disp, [torch.__version__, transformers.__version__], frases, PAREJA + QUINCE)
    hechas = leer_textos(a.textos, clave, {"momentos": len(frases), "pareja": len(PAREJA + QUINCE)}, np) if a.textos else {}
    m = solo_vision(CLIPVisionModelWithProjection, a.modelo, tipo, disp) if len(hechas) == 2 else None
    if m is not None:
        txt, txt_pq = (torch.from_numpy(hechas[k]).to(disp) for k in ("momentos", "pareja"))

        def mira(x):
            return m(pixel_values=x).image_embeds
    else:
        m = CLIPModel.from_pretrained(a.modelo, dtype=tipo).to(disp).eval()
        tok = CLIPTokenizer.from_pretrained(a.modelo)
        with torch.no_grad():
            t = tok(frases, padding=True, return_tensors="pt").to(disp)
            txt = norm(m.get_text_features(**t))
            t = tok(PAREJA + QUINCE, padding=True, return_tensors="pt").to(disp)
            txt_pq = norm(m.get_text_features(**t))
        if a.textos:
            guardar_textos(a.textos, clave, {"momentos": txt.cpu().numpy(), "pareja": txt_pq.cpu().numpy()}, np)

        def mira(x):
            return m.get_image_features(pixel_values=x)
    n_p = len(PAREJA)
    grupo = torch.zeros(len(nombres), len(frases), device=disp)
    for j, i in enumerate(de):
        grupo[i, j] = 1.0
    grupo /= grupo.sum(dim=1, keepdim=True)                      # media de las frases de cada momento
    pesos = None
    if a.lugar:
        try:
            d = json.load(open(a.lugar, encoding="utf-8"))
            pesos = (torch.tensor(d["w"], dtype=torch.float32, device=disp), torch.tensor(d["b"], dtype=torch.float32, device=disp))
        except (OSError, ValueError, KeyError):
            pesos = None                                          # (sin los pesos: las etiquetas salen igual)
    rutas = [ln.rstrip("\r\n") for ln in open(a.entrada, encoding="utf-8") if ln.strip()]
    lugar = [None] * len(rutas)
    out = [None] * len(rutas)
    pareja = [None] * len(rutas)
    for trozo in lotes(rutas, np, cv2):
        trozo = [(i, im) for i, im in trozo if im is not None]
        if not trozo:
            continue
        x = torch.from_numpy(np.stack([im for _, im in trozo])).to(disp).permute(0, 3, 1, 2).float() / 255
        with torch.no_grad():
            e = norm(mira(((x - media) / desv).to(tipo)))
            p = ((100 * e @ txt.T) @ grupo.T).softmax(dim=-1).cpu().numpy()
            s = (100 * e @ txt_pq.T).cpu().numpy()
            if pesos is not None:
                q = (e @ pesos[0].T + pesos[1]).softmax(dim=-1).cpu().numpy()
                for (i, _), fila in zip(trozo, q):
                    lugar[i] = [round(float(v), 4) for v in fila]
        for (i, _), fila, sp in zip(trozo, p, s):
            out[i] = [round(float(v), 4) for v in fila]
            pareja[i] = round(float(sp[:n_p].max() - sp[n_p:].max()), 3)
    with open(a.salida, "w", encoding="utf-8") as f:
        json.dump({"momentos": nombres, "p": out, "pareja": pareja, "lugar": lugar if pesos is not None else None}, f, ensure_ascii=False)
    sys.stdout.write("OK %d %s\n" % (sum(v is not None for v in out), disp))


if __name__ == "__main__":
    main()
