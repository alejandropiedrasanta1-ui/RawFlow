"""Selección IA: aparta las tomas malas y las REPETIDAS antes de Imagen (paso 3, tras DxO), sin internet. NUNCA borra.

Cada foto se MIDE con el motor del equipo (ver engine()): en el Mac, la IA de Apple (Vision, ayudante «rfui cull»); en
Windows, OpenCV con modelos que van dentro de RawFlow (rawflow/seleccion_win.py), que da las mismas medidas en la misma
escala. Lo que se aparta lo DECIDE este módulo, con las mismas reglas y umbrales en los dos sistemas. (En Windows no
hay nota estética ni etiquetas de escena: «al piso» y la «fallida» por nota no se aplican; la «fallida» por nitidez sí.)

Es el paso 3 (desde la 4.77, 7-dic-2026, justo después de DxO; antes era el 2, tras «Mover»): analiza la vista previa
de cada RAW (≈0,07 s por foto) y, dentro de «Original», deja las malas en «Fotos malas» (con el motivo de cada una en
«motivos.txt»; su DNG de DxO, en «Fotos malas/DxO») y las buenas en «Fotos buenas». Imagen (que cobra por foto),
Bridge y Retouch4me SOLO trabajan con las buenas.
Para recuperar una: pasarla a «Fotos buenas» y «Seguir» (RawFlow la procesa y no la vuelve a apartar).

Qué se aparta (medido foto a foto con JUTIAPA y 20 nov; juzgar cada foto sola tira fotos BUENAS de boda —
detalles de vestido/anillos/ramo, noches con flash, gente mirando abajo, besos y maquillaje con los ojos cerrados):
  · REPETIDAS: la misma pose disparada otra vez (≤5 s entre tomas y parecido de Vision ≤0,16: medido, 0,18 o más ya
    es otro encuadre, gesto o momento). De cada grupo se queda la mejor: la que tiene menos gente con los ojos
    cerrados (y luego a medio cerrar), comparando a cada persona consigo misma en las otras tomas; luego la de mejor
    calidad de cara (Vision la da justo para elegir la mejor de una ráfaga), la más nítida y la más estética. Las
    demás SOLO se apartan si la que se queda es igual o mejor para TODAS las personas (better_in): si una tiene a
    alguien con los ojos más abiertos, la cara más nítida o mejor, o se le ve la cara que en la otra se tapa, se queda
    también. Un horquillado (HDR: misma toma con distinta exposición) no cuenta como repetida;
  · cada cara se mide en la vista previa GRANDE del RAW (rfui), y si Vision no ve en una toma una cara que en la de al
    lado sí, se vuelve a buscar en su sitio (rescue: «rfui caras»); si no aparece, está tapada o girada;
  · ojos cerrados / movida / mal expuesta: solo comparando con la toma de AL LADO casi igual, y en la MISMA persona
    (misma cara, mismo sitio): si en esa vecina está bien, se aparta la mala (nunca las dos);
  · la exposición se mide en las caras, no en el cuadro (las noches con flash tienen el fondo negro);
  · mirar abajo (cabeza inclinada) o de perfil no es un parpadeo;
  · tomas accidentales (negra, blanca, piso, pared, techo o cielo sin nadie ni ningún detalle; fallidas sin ninguna
    cara a las que la IA da muy mala nota, o sin ninguna cara y casi sin nitidez frente al resto del evento —esta
    también en Windows—) se apartan aunque estén solas; las caras movidas, quemadas, oscuras o con los ojos cerrados
    se apartan si en ese MOMENTO queda otra foto (si no, se queda la menos mala: ver más abajo);
  · si por comparación salieran más de 3 y del 15 % del evento, algo no cuadra: esas no se apartan;
  · RESPALDO (26-nov-2026): de 3 o más tomas casi iguales se quedan las 2 mejores (de 2, la mejor);
  · NINGÚN MOMENTO SIN FOTO (26-nov-2026): si todas las tomas de un momento (seguidas, ≤10 s) se apartaban, la menos
    mala se queda (ver keep_one_per_moment);
  · NINGUNA FOTO ÚNICA (29-nov-2026): una foto solo se aparta si queda otra CASI IGUAL (la misma escena); la única de
    su momento se queda aunque tenga un defecto (ver keep_unique). Salvo las accidentales (negra, blanca, piso…).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path
from collections.abc import Callable

from .core import BAD_SUBFOLDER as DIR_NAME, GOOD_SUBFOLDER as GOOD_NAME   # «Fotos malas» / «Fotos buenas»
from .core import replace_retry
REASONS_FILE = "motivos.txt"

BURST_GAP = 3.0          # s entre dos tomas de la misma ráfaga (hora de la cámara, con centésimas)
BURST_DIST = 0.33        # parecido (huella de Vision): misma ráfaga ≈0,18-0,25; momentos distintos ≈0,42-0,49
EYE_CLOSED = 0.12        # alto/ancho del ojo: abiertos ≈0,27; cerrados < 0,12
EYE_OPEN = 0.18
LOOK_DOWN = 0.25         # inclinación de la cabeza (rad, + = hacia abajo): mirando abajo no es un parpadeo
PROFILE = 0.6            # giro (rad): de perfil, los ojos no se miden bien
EYE_PX = 60              # ancho mínimo de la cara medida (px) para fiarse de sus ojos
Q_CLEAR = 0.20           # calidad de cara de Vision: diferencia CLARA entre dos tomas de la misma persona (ruido
                         # medido entre repetidas casi iguales: mediana 0,03, p95 0,12-0,15)
Q_CLEAR_MAIN = 0.15      # …para las caras grandes y bien medidas (≥150 px): ahí el ruido es menor
EYES_CLEAR = 1.35        # ojos «más abiertos»: 1,35 veces o más (y abiertos en una, no en la otra)
SHARP_CLEAR = 0.5        # nitidez de una cara: la mitad o menos = claramente más movida (ruido: p10 0,4-0,7)
MAX_SHARE = 0.15         # por comparación con la de al lado, más que esto = algo no cuadra: esas no se apartan

DUP_GAP = 5.0            # s entre una toma y la siguiente de la misma pose (medido: «otra más» en fotos de grupo ≤4 s)
DUP_DIST = 0.16          # parecido máximo entre TODAS las tomas de un grupo de repetidas (0,18+ = otra foto)
DUP_DIST_WIN = 0.20      # …con el motor de Windows (6-dic-2026, el usuario: «repetidas mal»). En «30 nov 2026» (Sony,
#                          917 fotos) se quedaban 29 pares seguidos a 0,163-0,20 y, mirados uno a uno, eran la MISMA
#                          foto disparada otra vez (fotos de grupo, detalles, maquillaje); de 0,21 a 0,25 ya se mezclan
#                          momentos distintos (desfiles, gestos que cambian). Con 0,20: +21 repetidas, revisadas a ojo
#                          (se queda la de los ojos abiertos, la de mejor cara o la más nítida). En el Mac (Vision) sigue
#                          0,16: allí se calibró a ojo que 0,18 ya es otra foto
DUP_BURST_WIN = 0.30     # (15-dic-2026, el usuario: «de cada ráfaga una sola… de 1000 fotos debes descartar 400, no 5
DUP_BURST_GAP = 2.0      # o 10») Windows: dos tomas a ≤ 2 s son la misma toma hasta 0,30. Miradas en «14 NOV REU» las 48
#                          parejas a 0,20-0,34 y ≤ 2 s: hasta 0,30 la misma escena en 44 (maquillaje, el cortejo entrando,
#                          anillos, bendición, fotos de grupo en el altar), a veces con otro parpadeo (se queda la de los
#                          ojos abiertos); cambia el gesto en el beso → la sonrisa (OSZ_0245/0246, ¡a 0,205!) y el encuadre
#                          en 0160/0161 (0,30). Más de 2 s entre ellas: como siempre (DUP_DIST_WIN)
DUP_STRICT = 0.10        # si con 0,16 saliera repetida más de la mitad del evento, algo no cuadra: solo las clavadas
DUP_MAX_SHARE = 0.5
DUP_EV = 0.7             # misma toma con ≥0,7 EV de diferencia = horquillado (HDR), no repetida
BACKUP_FROM = 0          # 0 = apagado. (26-nov-2026: de 3 o más casi iguales se quedaban las 2 mejores, «una de
#                          respaldo».) 15-dic-2026, el usuario: «de cada ráfaga debe quedar una sola, la mejor… de 1000
#                          fotos debes descartar 400, no 5 o 10». En «14 NOV REU» (480 DNG) el respaldo dejaba 29 tomas
#                          casi iguales de más, y de las 42 que él apartó a mano como «FOTO REPETIDA» se colaban 28
SAVE_SHARP = 0.25        # …y «más nítida» solo si en la que se queda esa persona sale movida (≤ 1/4 de nitidez, como en
#                          _worse_than): de 2 a 3 veces es el foco que salta de una persona a otra en la ráfaga (REU: 9)
SAVE_MAIN = 0.45         # (15-dic-2026) una repetida solo se salva junto a la mejor por algo de una persona PRINCIPAL
#                          (cara de al menos el 45 % del área de la más grande: ojos abiertos, se le ve, mejor cara o más
#                          nítida). En «14 NOV REU» la mitad de las que se salvaban era por una cara pequeña del fondo
#                          («mejor cara» 0,67 contra 0,27 con nitidez 3 y 2: ruido), y sin caras ya no se salva ninguna:
#                          la mejor se elige bien (best_of) y una claramente movida nunca es la que se queda
MOMENT_GAP = 10.0        # s entre dos tomas seguidas del MISMO momento (familia en la iglesia, brindis…): ningún
#                          momento se queda sin foto; si todas salen malas, se queda la menos mala
DUP_BACK = 4             # rfui da el parecido con las 4 tomas anteriores: un grupo abarca como mucho 5 seguidas
# (11-dic-2026, el usuario: «la Selección IA deja pasar tomas repetidas») La huella de CLIP ViT-L/14 de cada foto (la
# misma IA de la que salen «borrosa» y «suelo», rawflow/clip_run.py): distancia = 1 − coseno. Medido en las fotos
# FINALES de «6 PEPI» (557, ya pasadas por la Selección) y «Boda - 6 dic» (265), mirando las parejas una a una: las
# repetidas que se habían colado (el beso ×7, el pastel ×7, el traje colgado, las bengalas ×7…) dan 0,01-0,06 entre
# seguidas, y el parecido de antes las veía a 0,22-0,40 («otra foto»), por eso pasaban. Lo que no es repetida y aun así
# queda cerca: la MISMA escena en vertical y en horizontal (el fotógrafo las hace a propósito: nunca se juntan) y
# encuadres o poses distintos, ≥ 0,06 casi siempre.
# (14-dic-2026, el usuario: «de 1000 fotos solo me descartas 5 o 10… tienes que ver fotos repetidas») Medido en
# «BODA 27» (428 CR2) mirando las tomas una a una: con 0,045 / 0,06 se quedaban la pareja en el altar repetida a 13 s
# (0,049), las letras E&K a 16 s, la decoración a 12 s (0,048), ráfagas del beso y del baile a 0,3 s (0,06-0,09). Con
# los umbrales de ahora pasan más (y keep_one_per_moment ya no rescata repetidas: eran 8). Lo que pasa de
# los de antes (CLIP_DUP_SURE / CLIP_DUP_NEAR_SURE) solo cuenta si además sale la MISMA gente en el mismo sitio
# (_same_people), salvo en ráfaga: en la fila de saludos el fondo es igual y la gente cambia (0773/0774 a 0,071 y
# 2,7 s). Resultado en «BODA 27»: de 13 repetidas apartadas a 34; en «ZONA 11», de 66 a 84.
CLIP_DUP = 0.05          # seguidas a esta distancia o menos (misma orientación): la misma toma otra vez…
CLIP_DUP_NEAR = 0.07     # …o a esta si van a ≤ CLIP_NEAR_GAP s (0,074: el anillo puesto y 4 s después, otro gesto)…
CLIP_NEAR_GAP = 10.0
CLIP_DUP_BURST = 0.09    # …o a esta si van a ≤ CLIP_BURST_GAP s: la cámara en ráfaga (la misma escena disparada 3-6
CLIP_BURST_GAP = 2.0     # veces en menos de un segundo)
CLIP_DUP_SURE = 0.045    # hasta aquí (o CLIP_DUP_NEAR_SURE a ≤ CLIP_NEAR_GAP s) es la misma toma sin mirar a nadie
CLIP_DUP_NEAR_SURE = 0.06
CLIP_DUP_GAP = 30.0      # s como mucho entre dos del grupo (los detalles —traje, anillos— se repiten cada 10-25 s)
CLIP_DUP_ALL = 0.10      # y TODAS las del grupo, entre sí, a esta o menos (una serie larga que va cambiando se corta)
CLIP_DUP_BACK = 12       # con la huella se compara con cualquiera de antes: un grupo abarca hasta 13 seguidas
# (15-dic-2026, el usuario: «de 1000 fotos descarta ~400, malas, repetidas o borrosas, pero que de verdad lo sean» y
# «agrega más IAs locales para ese análisis») DINOv2 small mirando la foto ENTERA (rawflow/clip_run.py, «dino_emb»):
# si las dos tomas la tienen, decide ella y no CLIP. En «14 NOV REU» (480 DNG, 42 repetidas que apartó el fotógrafo a
# mano) separa su pareja de las tomas seguidas que se quedó con AUC 0,98 (CLIP 0,93). Mirando las parejas una a una:
# CLIP juntaba como «la misma» otra pose u otro encuadre (cortejo caminando, el altar desde otro sitio: CLIP 0,04-0,056,
# DINOv2 0,04-0,13) y DINOv2 las separa; hasta 0,035 son la misma toma (gesto o luz apenas distintos: 22 de 25 parejas
# a 0,030-0,035 en «14 NOV REU»); a 0,036-0,045 ya mitad y mitad (en «BODA 27», las letras E&K o el pastel repetidos,
# pero también otro paso del baile u otro gesto). Resultado (con CLIP): «14 NOV REU» 244 → 196 apartadas de 480;
# «BODA 27» 67 → 36 de 428, y de las que el fotógrafo SÍ entregó se apartan 18 en vez de 47.
DINO_DUP = 0.035         # seguidas (misma orientación, ≤ CLIP_DUP_GAP s) a esta distancia o menos: la misma toma…
DINO_DUP_ALL = 0.050     # …y TODAS las del grupo, entre sí, a esta o menos
# (23-dic-2026, el usuario: «Sigue mejorando la selección de ia») Con DINOv2 sola se colaba más de la mitad: de 1.359 parejas
# de la misma toma en dos bodas (2.233 fotos etiquetadas a ciegas, sin saber qué había decidido RawFlow), cazaba 541, y de las
# que cazaba 85 de cada 100 lo eran. Con las dos huellas y los segundos a la vez (regresión logística; ajustada en una boda y
# probada en la otra, y al revés: AUC 0,937 frente a 0,896) caza 866, y lo son 90 de cada 100. p = 1 / (1 + e^-(…)).
SAME_SHOT = (7.942, -4.928, -15.06, -1.361)     # constante, √DINOv2, √CLIP, ln(1 + segundos)
SAME_SHOT_P = 0.70       # con la anterior del grupo…
SAME_SHOT_ALL = 0.50     # …y con TODAS las del grupo (una serie que va cambiando se corta)
CLOSE_COUPLE = 0.50      # CLIP ve un beso o un abrazo («clip_beso»): ahí solo sobra la que es casi idéntica. En el altar, de 13
SAME_SHOT_CLOSE = 0.96   # tomas en 26 s quedaba el abrazo y se iba el beso (0,9 de parecido, a 3 s). Cuesta 6 fotos más por boda
# (23-dic-2026, el usuario: «Sigue mejorando la selección de ia») En «Boda - 12 dic 2026» (1.044 ARW, mirada foto a foto) se
# perdieron las fotos de dos familias en el altar: «repetida: se queda DSC06386», y era OTRA familia con los novios en el
# mismo sitio (el fondo y la pose son iguales: DINOv2 0,02-0,034). Ahora, además de parecerse, tiene que salir la misma gente,
# por la huella de cada cara (SFace, también las de 36-80 px de las fotos de grupo: seleccion_win.ID_SMALL_PX).
PEOPLE_SAME = 0.42       # coseno: es la misma persona (da 0,91 de mediana, 0,73 el 5 % más bajo; dos distintas, 0,19 y 0,47 el 1 %)
PEOPLE_OTHER = 0.30      # …y por debajo, en su mismo sitio hay OTRA
PEOPLE_MISS = 0.25       # con 4 personas claras o más, si falta más de una de cada cuatro ya es otro grupo: de 38 parejas así,
PEOPLE_MISS_FEW = 0.5    # 32 eran otra foto; con 2 o 3 personas, si faltan más de la mitad (27 de 35)
POSED_YAW = 0.3          # Posando (4 o más en las dos, y 8 de cada 10 de frente), basta UNA que falte y que se vea sin duda en la
FEW_YAW = 0.45           # con 1, 2 o 3 personas, de frente hasta aquí (con 0,6 ya volvían 4 repetidas más)
POSED_SURE = 0.93        # otra (YuNet ≥ 0,93): la misma familia con un tío más. De 59 parejas así, 51 eran otra foto
FAILED_AEST = -0.2       # sin ninguna cara y con nota de la IA por debajo de esto: toma fallida (medido: OSZ_0001
                         # negra -0,91, baile movido -0,50, disparo al techo -0,27; la peor buena, la banda, -0,04)
FACE_BLOWN = 245         # luz media de las caras: blancas del todo
FACE_BLACK = 15          # …negras del todo (y el cuadro también oscuro: no saltó el flash)
BLUR_REL = 0.03          # sin ninguna cara y con la nitidez por debajo del 3 % de la mediana del evento: desenfocada
BLUR_ABS = 20            # o movida del todo (y además nitidez < 20). Medido (24-nov-2026, sin nota estética en Windows):
                         # boda 14 nov las 7 fallidas ≤0,02; la buena sin caras más blanda de 5 eventos ≥0,059
SOFT_MAX_SHARE = 0.05   # las reglas «a solas» más finas (fallida, caras blancas/negras): si saltan en más del 5 %,
                         # algo no cuadra con esa cámara y no se aplican

# Toma al piso / al monte en Windows (sin etiquetas de escena): «igual» = parte de la foto (rejilla 4×4) del mismo color
# que el resto; «verde» = parte de la foto de hierba. Medido en el evento 25-nov-2026: las 8 tomas al monte que pasaron
# como buenas tenían igual 0,69-0,94 y verde ≥ 0,96; las buenas sin caras (jardín con árboles, caballos, cortejo de
# espaldas, de cerca, movida) igual ≤ 0,31.
GROUND_SAME = 0.6
GROUND_GREEN = 0.6
FLOOR_WALL = {"floor", "wall", "ceiling", "tile", "carpet", "concrete", "ground", "asphalt", "rug", "wood_processed",
              "brick", "pavement", "sidewalk", "linoleum", "textile", "fabric", "blur", "dark", "night_sky",
              "sky", "cloudy", "clouds", "overcast"}
DETAIL = {"jewelry", "ring", "flower", "bouquet", "flower_arrangement", "cake", "wedding_dress", "dress", "shoes",
          "footwear", "decoration", "food", "baked_goods", "dessert", "candle", "document", "text", "sign", "art",
          "people", "adult", "child", "baby", "wedding", "bride", "ceremony", "celebration", "animal", "dog", "cat",
          "car", "vehicle", "table", "furniture", "glass", "drink", "invitation", "card", "lights", "string_lights"}


# ------------------------------------------------------------------------------------------------- análisis
def engine(quick: bool = False) -> str:
    """Con qué se miden las fotos en este equipo: «mac» (Vision, por rfui), «win» (OpenCV, seleccion_win) o «» (no se
    puede: la Selección IA queda apagada y pasan todas las fotos). «quick»: sin cargar OpenCV (al abrir RawFlow)."""
    from . import core
    if core.SYSTEM == "Darwin":
        return "mac"
    if core.SYSTEM == "Windows":
        try:
            from . import seleccion_win
            return "win" if seleccion_win.available(quick)[0] else ""
        except Exception:  # noqa: BLE001
            return ""
    return ""


def analyze(paths: list[str], rfui: str, log: Callable[[str], None] = lambda m: None,
            should_stop: Callable[[], bool] = lambda: False,
            progress: Callable[[float], None] = lambda f: None) -> list[dict]:
    """Una fila por foto (en el orden dado: el de la toma), con lo que ve la IA del Mac (ver «rfui cull»)."""
    rows: list[dict] = []
    if not paths:
        return rows
    extra = None
    try:                                                # (5.01) la IA local del Mac (CLIP, SigLIP2, Gemma), si está
        from . import ia_mac
        extra = ia_mac.Extra.start(log)
    except Exception:  # noqa: BLE001  (nunca para la selección)
        extra = None
    if extra is not None:                               # la barra: 70 % Vision, 30 % lo que le quede a la IA local
        _progress = progress

        def progress(f: float) -> None:
            _progress(0.7 * f)
    p = subprocess.Popen([rfui, "cull"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         text=True, encoding="utf-8", errors="replace")
    try:
        p.stdin.write("\n".join(paths) + "\n")
        p.stdin.close()
        t0 = time.monotonic()
        for line in p.stdout:
            if should_stop():
                p.kill()
                raise RuntimeError("Cancelado.")
            if not line.startswith("{"):
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
            k = len(rows)
            if extra is not None and k <= len(paths):
                extra.add(k - 1, paths[k - 1], rows[-1])
            progress(k / len(paths))
            if k % 25 == 0 or k == len(paths):
                el = time.monotonic() - t0
                log(f"Selección IA: {k} de {len(paths)} fotos analizadas"
                    + (f"  ·  quedan {int((len(paths) - k) * el / k)} s" if k < len(paths) else ""))
        p.wait(30)
    except BaseException:
        if extra is not None:
            extra.cancel()
        raise
    finally:
        if p.poll() is None:
            p.kill()
    if paths and not rows:
        if extra is not None:
            extra.cancel()
        raise RuntimeError("la IA del Mac no respondió (¿ayudante rfui antiguo?)")
    if extra is not None:
        try:
            extra.finish(rows, should_stop, lambda f: _progress(0.7 + 0.3 * f))
        except Exception:  # noqa: BLE001  (nunca para la selección)
            extra.cancel()
        if should_stop():
            raise RuntimeError("Cancelado.")
    return rows


# ------------------------------------------------------------------------------------------------- decisión
def _area(f: dict) -> float:
    return float(f.get("w", 0)) * float(f.get("h", 0))


def _edge_ghost(r: dict, f: dict) -> bool:
    """¿Es una cabeza de primer plano cortada por el borde (ver FACE_EDGE), no la persona de la foto?"""
    if float(f.get("malla", 1) or 0) >= FALSE_FACE_MESH or float(r.get("nitz", -1) or -1) < FALSE_FACE_NITZ:
        return False
    x, y, w, h = (float(f.get(k, 0.5) or 0) for k in ("x", "y", "w", "h"))
    return x <= FACE_EDGE or x + w >= 1 - FACE_EDGE or y + h >= 1 - FACE_EDGE


def _main_faces(r: dict) -> list[dict]:
    fs = [f for f in r.get("caras", []) if _area(f) >= 0.0025 and not _edge_ghost(r, f)]
    if not fs:
        return []
    big = max(_area(f) for f in fs)
    return [f for f in fs if _area(f) >= 0.45 * big]


def _measurable(f: dict) -> bool:
    """¿Se pueden juzgar sus ojos? De frente, sin mirar abajo y con la cara medida a ≥60 px (en la vista grande)."""
    return (f.get("ojoI", -1) >= 0 and f.get("ojoD", -1) >= 0 and abs(f.get("yaw", 0.0)) <= PROFILE
            and f.get("pitch", 0.0) <= LOOK_DOWN and f.get("px", EYE_PX) >= EYE_PX)


def _blink(f: dict) -> bool:
    return _measurable(f) and f["ojoI"] < EYE_CLOSED and f["ojoD"] < EYE_CLOSED


def _open(f: dict) -> bool:
    return _measurable(f) and f["ojoI"] >= EYE_OPEN and f["ojoD"] >= EYE_OPEN


def _sharp(r: dict) -> float:
    fs = _main_faces(r)
    vals = [f.get("nit", -1) for f in fs if f.get("nit", -1) > 0]
    return max(vals) if vals else float(r.get("nit", 0) or 0)


def _face_lum(r: dict) -> float | None:
    vals = [f.get("lum", -1) for f in _main_faces(r) if f.get("lum", -1) >= 0]
    return sum(vals) / len(vals) if vals else None


def _labels(r: dict) -> set:
    return {str(x[0]).lower() for x in r.get("escena", []) if isinstance(x, (list, tuple)) and x}


def _accidental(r: dict) -> str:
    """Tomas que no sirven aunque estén solas, sin nadie y sin ningún detalle (siempre se apartan)."""
    caras = r.get("caras") or []
    if caras:
        # (7-dic-2026, el usuario: «aún deja tomas en el piso»: 1 (357)-(359) de «28 NOV BODA») La cámara apunta al
        # suelo y la gente solo asoma por el borde de arriba (o una baldosa pasa por cara): TODAS las caras con el
        # centro en el 10 % de arriba y CLIP ve algo de suelo. Medido: esas 3 dan suelo 0,13-1,00; en los 4 eventos con
        # CLIP, las buenas con las caras tan arriba dan ≤ 0,04 (y la pista de baile, 0,6-0,9, con caras a 0,2-0,45)
        ys = [float(c.get("y", 0)) + float(c.get("h", 0)) / 2 for c in caras]
        if max(ys) < FLOOR_TOP_Y and float(r.get("clip_suelo") or 0) >= FLOOR_TOP_CLIP:
            return "toma al piso (la gente solo asoma por el borde de arriba)"
        # (11-dic-2026, el usuario: «deja pasar tomas del suelo y techo») Lo mismo hacia arriba: la cámara apunta al
        # techo y la gente solo asoma por el borde de ABAJO, y CLIP ve pared o techo. En las 822 fotos finales de
        # «6 PEPI» y «Boda - 6 dic» (todas buenas) «techo» no pasa de 0,011
        if min(ys) > 1 - FLOOR_TOP_Y and float(r.get("clip_techo") or 0) >= FLOOR_TOP_CLIP:
            return "toma al techo (la gente solo asoma por el borde de abajo)"
        # (7-dic-2026, «dejaste pasar fotos oscuras»: 1 (133).jpg) SOLO en JPG ya terminados (Modo selección): en un RAW
        # la cara oscura se arregla al revelar (en las fiestas de noche hay decenas así y son buenas)
        if str(r.get("foto", "")).lower().endswith((".jpg", ".jpeg")):
            lum = sorted(float(c["lum"]) for c in caras if c.get("lum") is not None)
            if lum and lum[len(lum) // 2] < DARK_FACE_JPG and float(r.get("negro", 0)) > DARK_BLACK_JPG:
                return "oscura: las caras casi no se ven (foto ya terminada)"
        return ""
    if r.get("personas", 0):
        return ""
    lum, negro, quem = float(r.get("lum", 128)), float(r.get("negro", 0)), float(r.get("quemado", 0))
    if lum < 10 and negro > 90:
        return "toma negra (tapa puesta, sin flash o disparo sin querer)"
    if quem > 85:
        return "toma blanca (quemada)"
    labs = _labels(r)
    if (float(r.get("desv", 99)) < 20 and float(r.get("estetica", 1)) < 0.3 and labs & FLOOR_WALL
            and not labs & DETAIL):
        return "toma al piso, a la pared, al techo o al cielo (sin nadie ni ningún detalle)"
    same = r.get("igual")                                   # Windows: sin etiquetas, por la textura de toda la foto
    if same is not None and float(same) >= GROUND_SAME and (
            float(r.get("verde", 0)) >= GROUND_GREEN or float(r.get("desv", 99)) < 20):
        return "toma al piso, al monte o a la pared (sin nadie: toda la foto es el mismo suelo)"
    if float(r.get("clip_suelo") or 0) >= CLIP_FLOOR:      # Windows con CLIP (el de la IA local)
        return "toma al piso (sin nadie: la IA solo ve el suelo)"
    if float(r.get("clip_techo") or 0) >= CLIP_CEIL or \
            float(r.get("clip_suelo") or 0) + float(r.get("clip_techo") or 0) >= CLIP_FLOOR:
        return "toma a la pared o al techo (sin nadie: la IA solo ve eso)"
    return ""


def _soft_bad(r: dict, nit_med: float = 0.0) -> str:
    """Tomas malas a solas, por reglas más finas (con tope: ver SOFT_MAX_SHARE). nit_med: nitidez mediana del evento."""
    est = r.get("estetica")
    if not r.get("caras") and est is not None and float(est) < FAILED_AEST:
        return "toma fallida: movida o sin un sujeto claro (la IA del Mac le da muy mala nota)"
    nit = float(r.get("nit", -1) or -1)
    if not r.get("caras") and nit_med > 0 and 0 <= nit < BLUR_ABS and nit < BLUR_REL * nit_med:
        return "toma fallida: desenfocada o movida del todo, sin ninguna cara (no hay nada nítido)"
    fl = _face_lum(r)
    if fl is not None and fl >= FACE_BLOWN:
        return "caras quemadas (blancas, sin detalle)"
    if fl is not None and fl <= FACE_BLACK and float(r.get("lum", 128)) <= 25:
        return "muy oscura: no se ven las caras (¿no saltó el flash?)"
    return ""


# Defectos a solas (25-nov-2026, el usuario: «dejó tomas quemadas, con ojos cerrados o borrosas»). Calibrado mirando
# las 411 buenas del evento «24 nov 2026 - Evento 1» (recortes de cada cara): todas las que marcan estas cifras lo eran.
BURNT = 40.0             # % del cuadro blanco del todo y la imagen entera muy clara (luz media ≥ BURNT_LUM)…
BURNT_LUM = 210
BURNT_ANY = 55.0         # …o este % aunque no sea tan clara. Solo SIN caras: con la cara bien expuesta lo blanco es el
#                          cielo nublado o el mantel (XV 8 nov: retratos buenos con 35-54 % de cielo blanco)
BLUR_FACE_REL = 0.028    # la cara más nítida por debajo del 2,8 % de la mediana del evento: movida o desenfocada
#                          (caras nítidas pero de poco contraste con poca luz dan 0,031-0,043: boda 14 nov, revisadas)
BLUR_FACE_PX = 60        # (caras medidas a ≥ 60 px: más pequeñas no se juzgan)
BLUR_NORM = 0.05         # Windows: la cara más nítida con «nitn» (seleccion_win.face_sharpness) por debajo: movida o
#                          desenfocada. 26-nov-2026, el usuario: «dejaste pasar fotos borrosas». Revisadas a ojo las 447
#                          buenas con cara de «25 nov 2026»: las 18 por debajo de 0,05 eran borrosas o blandas; por
#                          encima empiezan las nítidas (0,058 en adelante)
ZONE_BLUR = 0.04         # Windows, fotos SIN caras medibles: la zona más nítida («nitz», seleccion_win.zone_sharpness)
#                          por debajo = desenfocada o movida (borrosas ≤ 0,034; buenas sin caras ≥ 0,11: «30 nov 2026»)
ZONE_MAX_SHARE = 0.15    # si saltara en más del 15 % del evento, algo no cuadra con esa cámara: no se aplica
# (3-dic-2026, el usuario: «mejora el modelo de selección, aprovecha las IAs de Cinema Tráiler») CLIP L/14 de Tráiler
# automático (rawflow/clip_win.py), solo Windows y solo si está en el equipo. Medido con las 917 fotos de «30 nov 2026»:
CLIP_BLUR = 0.85         # CLIP dice «borrosa» con ≥ 0,85 Y la zona más nítida (nitz) por debajo de CLIP_NITZ: movida o
CLIP_NITZ = 0.07         # desenfocada AUNQUE se encuentre una cara (a veces YuNet ve una cara «nítida» en una foto
#                          borrosa). De las 14 que lo cumplían, 12 ya se apartaban por movidas y las otras 2 eran los
#                          novios desenfocados (DSC04959, DSC04675); la buena más cercana: 0,80 con nitz 0,099. Solo con
#                          CLIP no basta: a 224 px no distingue el bokeh de lo movido (por eso va con nitz)
FLOOR_TOP_Y = 0.10       # (7-dic-2026) toma al piso con la gente solo arriba: centro de TODAS las caras < 10 % del alto…
FLOOR_TOP_CLIP = 0.10    # …y CLIP ve algo de suelo (ver _accidental)
DARK_FACE_JPG = 22       # (7-dic-2026) JPG terminado: luz mediana de las caras < 22 (de 255)… («28 NOV BODA»: la oscura
DARK_BLACK_JPG = 25      # 1 (133) da 18 y 35 % negro; las del salón con luz cálida, 26-37 y ≤ 21 %)
CLIP_CEIL = 0.60         # (11-dic-2026) sin nadie y CLIP ve «la pared o el techo» con ≥ 0,60 (o suelo + techo ≥ 0,95):
#                          toma sin querer. Las 822 finales buenas de «6 PEPI» y «Boda - 6 dic» dan ≤ 0,011
CLIP_FLOOR = 0.95        # sin nadie y CLIP ve «el suelo» con ≥ 0,95: toma al piso. Probado en 5 eventos (2509 fotos):
#                          las dos al suelo de verdad dan 0,959 y 0,987 (ladrillos; piso verde con un zapato); las
#                          buenas de la pista LED del XV «26 nov» llegan a 0,909 (con caras: nunca se apartan, pero el
#                          margen es por si no se les ve la cara). La nota de belleza de LAION se probó y NO sirve aquí: no separa las movidas
#                          de las buenas y entre repetidas acierta menos que lo de ahora (9 de 22)
CLIP_SOFT = 0.35         # (6-dic-2026, el usuario: «se cuelan malas»; idea de Tráiler automático: la IA de imagen
CLIP_SOFT_NITZ = 0.07    # dice «borrosa» Y una medida de nitidez lo confirma) CLIP algo seguro (≥ 0,35) + nada nítido en
CLIP_SOFT_FACE = 0.15    # la foto (nitz < 0,07) + ninguna cara nítida (nitn < 0,15). En «30 nov 2026» se quedaban 10
#                          así, todas desenfocadas o movidas mirándolas a tamaño real (los novios cortando el pastel,
#                          el photobooth, el brindis…); las buenas más parecidas (caras nítidas con poca luz) dan
#                          CLIP ≤ 0,16
CLIP_SOFT_ALLFACE = 0.07  # 7-dic-2026: CLIP ≥ 0,35 + TODAS las caras (≥60 px) por debajo de 0,07, aunque el fondo esté
#                          nítido (el foco se fue atrás). En «30 nov 2026» atrapa DSC04686 y DSC04661 (los novios,
#                          movidos, mirados a tamaño real); las buenas con CLIP ≥ 0,35 tienen la mejor cara a ≥ 0,089
CLIP_FACE_ZONE = 0.16    # 7-dic-2026 (el usuario: «define exactamente el modelo que me conviene»): en la zona dudosa
CLIP_FACE_SUM = 1.20     # (la mejor cara con nitn < 0,16), CLIP en la foto + SigLIP2 en la cara más nítida a tamaño
#                          real («clip_cara», rawflow/clip_run.py) ≥ 1,20: borrosa. Elegido entre 7 modelos/mezclas con
#                          102 fotos dudosas de «30 nov 2026» revisadas a mano (24 borrosas, 78 nítidas): atrapa 15 de 24
#                          sin apartar ninguna nítida (la nítida más alta, DSC04725, da 1,19); ver README 7-dic
CLIP_EYES_ZONE = 0.25    # 7-dic-2026 (el usuario: «se puede mejorar el análisis?»): con la mejor cara por debajo de
CLIP_EYES_NITN = 10.0    # 0,25, SigLIP2 LARGE mirando los OJOS de esa cara a tamaño real («clip_ojos», nota «borrosos»
CLIP_EYES_MIN = 3.70     # − «nítidos», rawflow/clip_run.py) − 10 × su nitidez ≥ 3,70: borrosa. Calibrado con 184 fotos
#                          dudosas de 3 eventos revisadas a mano (tests/datos/seleccion/borrosas_revisadas.tsv): la
#                          nítida más alta da 3,55 (DSC05122); aparta 8 borrosas más, todas de «26 nov» (quince años de
#                          noche, ISO alto), donde antes se colaban 21 de 22. Solo si el large está en el equipo
CLIP_EYES_OTHER = 0.35   # …salvo que OTRA cara de al menos la mitad de lado que la principal esté nítida (nitn ≥ 0,35):
#                          el tema está enfocado y lo borroso es alguien de paso («14 NOV REU» OSZ_0309: la señora del
#                          borde movida, los novios saliendo de la iglesia a 0,85; DSC01325/01333 de un XV en DNG de
#                          DxO: una dama movida y otra nítida a 0,39-0,41). Probado en 6 eventos más sin revisar antes
#                          (2.900 fotos, DNG de DxO incluidos): todas las demás que aparta están movidas, cortadas o de
#                          espaldas. Cuesta IMG_9851 (26 nov, borrosa con otra cara a 0,49): mejor una borrosa colada
GEMMA_BLUR = 0.65         # 7-dic-2026 (el usuario: «agrega otra IA local para que analice más las tomas»): Gemma 4 E4B
GEMMA_MAX_FACES = 12      # mira la foto ENTERA (rawflow/gemma_run.py) y da ≥ 0,65 a «borrosa» + hay gente (1-12 caras)
GEMMA_SHARP_FACE = 0.60   # + ninguna cara principal medida nítida (nitn ≥ 0,60): movida o desenfocada. En «28 NOV BODA/
#                           FOTOS FINALES» (596 JPG) aparta 9 que se colaban, TODAS movidas o con el foco en otra cosa
#                           mirándolas a tamaño real (la novia movida, el foco en la planta y no en la cara, el que firma).
#                           En 873 fotos ENTREGADAS de dos eventos aparta 1 (desenfocada de verdad). Con más de 12
#                           caras es la pista de baile, donde la foto movida (barrido con flash) se entrega a propósito;
#                           con una cara nítida (el velo sobre los novios) Gemma ve suave lo que es estilo. Sin caras
#                           no cuenta: los detalles (anillos, vestido) con el fondo desenfocado le parecen borrosos
GEMMA_FACE_CLIP = 0.25   # 15-dic-2026 (el usuario: «no pierdas ningún momento importante»): …salvo que la cara más
GEMMA_FACE_NITN = 0.16   # nítida sea una cara de verdad (con malla) con nitn ≥ 0,16 y SigLIP2 la vea nítida a tamaño
#                          real («clip_cara» ≤ 0,25): lo borroso que ve Gemma son las estelas de luz del baile (flash con
#                          obturación lenta: la cara congelada, el fondo barrido). «XV años - 5 dic 2026»: Gemma apartó 102
#                          de 883, la mayoría de la pista con la cara nítida (la quinceañera riendo, los niños); así vuelven
#                          19, ninguna de las 24 movidas de verdad. En las 184 dudosas revisadas a mano
#                          (borrosas_revisadas.tsv) esa condición la cumplen 24 nítidas y ninguna de las 47 borrosas.
BLUR_WHY = ("movida o desenfocada", "desenfocada o movida")
EYES_SHUT = 0.11         # los DOS ojos por debajo de esto: cerrados del todo (a medio cerrar o sonriendo, no)
DEFECT_MAX_SHARE = 0.12  # si saltan en más del 12 % del evento, algo no cuadra con esa cámara: no se aparta ninguna
GEMMA_BURST = 0.35        # 7-dic-2026 («aplica todo»: la mejor de cada ráfaga con Gemma). Entre tomas casi iguales, la
GEMMA_BEST_W = 0.3        # que Gemma ve borrosa (≥ GEMMA_BLUR) cuando otra ve nítida (< 0,35) va detrás, justo después
#                           de los ojos; y su «buena para entregar» (0-1) suma a la nota con peso 0,3 (como la nitidez)
GEMMA_BEST_CLEAR = 0.25   # si entre las tomas difiere 0,25 o más (si no, es ruido: en «14 NOV ZONA 11» cambiaba la
#                           elegida por 0,97 contra 0,94). En el Mac (sin Gemma) no cambia nada.
GEMMA_EYES = 0.65         # 7-dic-2026 («Por todo»): entre tomas casi iguales, la que Gemma ve con ojos cerrados (letra C
#                           ≥ 0,65) cuando otra la ve claramente sin (< GEMMA_BURST) va detrás: SOLO desempata, después de
#                           los ojos medidos en las caras y de la movida. Sola no aparta nada (se equivoca con el maquillaje)


def _zone_blur(r: dict) -> str:
    """30-nov-2026: sin ninguna cara que se pueda medir y sin NADA nítido en la foto (ni una zona): desenfocada o
    movida. Así caen las de los novios bailando o saliendo con las luces desenfocadas (tan borrosas que ni se les
    encuentra la cara) y la pared o el inflable de cerca. Solo Windows mide «nitz»."""
    z = r.get("nitz")
    if z is None or float(z) < 0:
        return ""
    cb = float(r.get("clip_borrosa") or 0)
    if cb >= CLIP_BLUR and float(z) < CLIP_NITZ:     # 3-dic-2026: con CLIP, aunque haya cara
        return "desenfocada o movida: la IA la ve borrosa y no hay nada nítido"
    faces = [f.get("nitn", -1) for f in _main_faces(r) if f.get("px", 0) >= BLUR_FACE_PX and f.get("nitn", -1) >= 0]
    if cb >= CLIP_SOFT and float(z) < CLIP_SOFT_NITZ and (not faces or max(faces) < CLIP_SOFT_FACE):
        return "desenfocada o movida: la IA la ve borrosa y ni la cara ni nada más está nítido"
    if cb >= CLIP_SOFT and faces and max(faces) < CLIP_SOFT_ALLFACE:    # 7-dic-2026: aunque el fondo salga nítido
        return "desenfocada o movida: la IA la ve borrosa y ninguna cara está nítida"
    cc = r.get("clip_cara")
    if cc is not None and faces and max(faces) < CLIP_FACE_ZONE and cb + float(cc) >= CLIP_FACE_SUM:
        return "desenfocada o movida: la cara más nítida se ve borrosa a tamaño real"
    co = r.get("clip_ojos")
    if co is not None and faces and max(faces) < CLIP_EYES_ZONE and float(co) - CLIP_EYES_NITN * max(faces) >= CLIP_EYES_MIN:
        lado = max(f.get("px", 0) for f in _main_faces(r))
        if not any(f.get("nitn", -1) >= CLIP_EYES_OTHER and f.get("px", 0) >= lado / 2 for f in r.get("caras", [])):
            return "desenfocada o movida: los ojos se ven borrosos a tamaño real"
    gb = r.get("gemma_borrosa")
    if gb is not None and float(gb) >= GEMMA_BLUR and 1 <= len(r.get("caras") or []) <= GEMMA_MAX_FACES \
            and not (faces and max(faces) >= GEMMA_SHARP_FACE) and not _face_sharp_at_100(r):
        return "desenfocada o movida: la IA que revisa cada foto entera (Gemma) la ve borrosa"
    if any(f.get("px", 0) >= BLUR_FACE_PX for f in _main_faces(r)):
        return ""                                          # con cara: manda la nitidez de la cara (_defect)
    if float(z) < ZONE_BLUR:
        return "desenfocada o movida: no hay nada nítido en ninguna parte de la foto"
    return ""


def _face_sharp_at_100(r: dict) -> bool:
    """(15-dic-2026) ¿La cara que SigLIP2 miró a tamaño real (la principal más nítida de ≥ 60 px, la misma que elige
    clip_win.crop_cara) es de verdad, algo nítida y SigLIP2 la ve nítida? Ver GEMMA_FACE_CLIP."""
    cc = r.get("clip_cara")
    if cc is None or float(cc) > GEMMA_FACE_CLIP:
        return False
    fs = [f for f in _main_faces({"caras": r.get("caras") or []}) if f.get("px", 0) >= BLUR_FACE_PX
          and f.get("nitn", -1) >= 0]
    if not fs:
        return False
    f = max(fs, key=lambda q: q["nitn"])
    return f["nitn"] >= GEMMA_FACE_NITN and float(f.get("malla", 1.0)) >= FALSE_FACE_MESH


def _hugging(fs: list[dict]) -> bool:
    """¿Dos caras pegadas (beso, abrazo, baile)? Ahí los ojos cerrados son a propósito."""
    for i, a in enumerate(fs):
        for b in fs[i + 1:]:
            ax, ay, bx, by = a["x"] + a["w"] / 2, a["y"] + a["h"] / 2, b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
            if abs(ax - bx) < 1.3 * max(a["w"], b["w"]) and abs(ay - by) < 1.3 * max(a["h"], b["h"]):
                return True
    return False


FALSE_FACE_CONF = 0.75   # (14-dic-2026) «cara» dudosa: el detector duda (< 0,75) y no se le puede trazar la malla
FALSE_FACE_MESH = 0.1    # (< 0,1)…
FALSE_FACE_NITZ = 0.8    # …en una foto con una zona muy nítida (nitz ≥ 0,8): no es una cara movida, no es una cara.
#                          «ZONA 11», _MG_9555: los anillos entre hojas, nítidos, apartados por «ninguna cara está
#                          nítida» por una «cara» en las hojas (0,65 y malla 0,004). Las caras movidas de verdad con la
#                          malla fallida están en fotos movidas enteras (nitz < 0,7 en los 25 casos de 6 eventos).


FACE_EDGE = 0.02         # (15-dic-2026, el usuario: «no pierdas ningún momento importante») una «cara» cortada por el
#                          borde de la foto (a ≤ 2 % del lado, o del pie), sin malla y en una foto con algo muy nítido
#                          (nitz ≥ FALSE_FACE_NITZ) es la nuca o la mejilla desenfocada de alguien en primer plano: no
#                          cuenta como cara principal. En «14 NOV REU» apartaba por «ninguna cara está nítida» 3 fotos
#                          nítidas que el fotógrafo entregó: el cambio de anillos (OSZ_0189), la entrada de la novia
#                          (0138) y la iglesia desde atrás (0215). En los 8 eventos del banco, Boda 27 y Zona 11: ningún
#                          cambio. Con 0,03 o 0,05 de borde, o nitz ≥ 0,6, empieza a soltar fotos movidas de verdad.


def _false_faces(r: dict, fs: list[dict]) -> bool:
    """¿Son dudosas TODAS las caras (ver FALSE_FACE_CONF) y la foto tiene algo muy nítido?"""
    return bool(fs) and float(r.get("nitz", -1) or -1) >= FALSE_FACE_NITZ and all(
        float(f.get("conf", 1) or 0) < FALSE_FACE_CONF and float(f.get("malla", 1) or 0) < FALSE_FACE_MESH
        for f in fs if f.get("px", 0) >= BLUR_FACE_PX)


# (23-dic-2026) En «Boda - 12 dic 2026», de las 75 que apartó por movidas, 38 estaban bien mirándolas a ciegas: juzgaba la
# nitidez en unos pies, el hombro de la novia, una flor o una bolsa (el detector las da por cara, y más grandes que las de
# verdad: se perdió una foto de grupo de 9 personas, las dos tomas), o en un invitado cortado por el borde con los novios
# nítidos en medio (la entrada de la novia). Nunca aparta más: solo devuelve las que lo eran por eso.
CREDIBLE = 0.83          # seguridad del detector: por debajo, la mitad no son caras (nucas, manos, imágenes de la iglesia)
OTHER_SHARP = 0.12       # nitidez («nitn») de otra persona de verdad: la foto no está movida
GEMMA_SHARP_SEEN = 0.30  # Gemma la ve borrosa (oscura, humo, luces de fiesta) y hay una cara así de nítida: no lo está
EDGE_PERSON = 0.12       # alguien con la cara a menos del 12 % del borde: pasaba por ahí
BOTH_FACE, BOTH_EYES = 0.80, 3.0     # Gemma y SigLIP2 (cara y ojos) la ven borrosa a la vez: lo está (dos bailes del 14-nov)
ALL_BLURRED = 0.40       # CLIP ve borrosa la foto ENTERA: entonces sí lo está (en las dos bodas, de 45 perdonadas, la única así
#                          era mala de verdad; en el banco, las tres de «30 nov»)


def _credible(f: dict) -> bool:
    c = float(f.get("conf", 1) or 0)
    return c >= CREDIBLE or (float(f.get("malla", 1) or 0) >= 0.9 and c >= 0.75)


def _not_blurred(r: dict, why: str) -> bool:
    """¿Se la da por movida mirando algo que no es la persona de la foto? (ver CREDIBLE). Solo con el motor de Windows, que
    mide cada cara («nitn») y dice lo seguro que está de ella."""
    caras = r.get("caras", [])
    main = _main_faces(r)
    if not main or "nitn" not in main[0] or "conf" not in main[0] or float(r.get("clip_borrosa") or 0) >= ALL_BLURRED:
        return False
    nitida = lambda fs: max((float(f.get("nitn", -1)) for f in fs), default=-1.0)      # noqa: E731
    # (de 40 px o más; las de una toma general —la entrada a la iglesia—, desde 32 si se ven sin duda)
    buenas = [f for f in caras if _credible(f) and f.get("px", 0) >= (32 if float(f.get("conf", 1)) >= 0.9
                                                                     and float(f.get("malla", 1)) >= 0.9 else 40)]
    if "Gemma" in why:
        if float(r.get("clip_cara") or 0) >= BOTH_FACE and float(r.get("clip_ojos") or 0) >= BOTH_EYES:
            return False                                 # SigLIP2 también la ve borrosa, en la cara y en los ojos
        return (not any(_credible(f) for f in caras) and float(r.get("nitz") or 0) >= OTHER_SHARP) \
            or nitida(buenas) >= GEMMA_SHARP_SEEN

    def grandes(fs):                                     # (la cara nítida de alguien del fondo no dice nada de la persona de la foto)
        big = max((_area(f) for f in fs), default=0.0)
        return [f for f in fs if _area(f) >= SAVE_MAIN * big]
    if not any(_credible(f) for f in main):
        return nitida(grandes(buenas)) >= OTHER_SHARP
    borde = lambda f: not EDGE_PERSON <= f["x"] + f["w"] / 2 <= 1 - EDGE_PERSON        # noqa: E731
    return all(borde(f) or not _credible(f) for f in main) and \
        nitida(grandes([f for f in buenas if not any(f is m for m in main) and not borde(f)])) >= OTHER_SHARP


FLASH_LUM = 12           # (23-dic-2026) negra con gente: el flash no llegó a cargar. Luz media < 12 (de 255) y ≥ 75 % negro, y en
FLASH_BLACK = 75         # los 5 s de alrededor otra toma con cuatro veces más luz y con caras. En la boda del 12-dic pasaban 6
FLASH_REST = 4.0         # (con caras no se miraba); si es la única de su momento se queda: el revelado aún saca algo


def _no_flash(rows: list[dict], i: int, out=()) -> bool:
    """¿Negra porque no saltó el flash? Con otra toma con luz y con caras a ≤ DUP_GAP s que no esté en `out`."""
    r = rows[i]
    lum = float(r.get("lum", 99) or 0)
    if not r.get("caras") or lum >= FLASH_LUM or float(r.get("negro", 0) or 0) < FLASH_BLACK or "t" not in r:
        return False
    for step in (-1, 1):
        j = i + step
        while 0 <= j < len(rows) and "t" in rows[j] and abs(float(rows[j]["t"]) - float(r["t"])) <= DUP_GAP:
            q = rows[j]
            if not q.get("error") and q["foto"] not in out and q.get("caras") \
                    and float(q.get("lum", 0) or 0) >= max(40.0, FLASH_REST * lum):
                return True
            j += step
    return False


def _defect(r: dict, face_med: float = 0.0) -> str:
    """Defecto claro aunque no haya otra toma igual con la que comparar (con tope: ver DEFECT_MAX_SHARE)."""
    q, lum = float(r.get("quemado", 0) or 0), float(r.get("lum", 0) or 0)
    # (20-dic-2026, MEJORAS-400 nº 302) si se midió por canales, solo cuenta lo que tiene los TRES colores al tope (sin
    # detalle); lo que tiene alguno al tope pero no los tres se recupera al revelar y no aparta la foto
    q3 = r.get("quemado3")
    q = float(q3) if q3 is not None and float(q3) >= 0 else q
    fs = _main_faces(r)
    if not fs and ((q >= BURNT and lum >= BURNT_LUM) or q >= BURNT_ANY):
        rec = float(r.get("quemado1") or 0)
        return (f"quemada: {q:.0f} % de la foto blanco del todo, sin detalle"
                + (f" (otro {rec:.0f} % solo en un color: recuperable)" if q3 is not None and rec >= 5 else ""))
    if fs and face_med > 0:
        nit = _sharp(r)
        if max(f.get("px", 0) for f in fs) >= BLUR_FACE_PX and 0 <= nit < BLUR_FACE_REL * face_med:
            # (20-dic-2026, MEJORAS-400 nº 355) el motivo con la cifra: cuánto le falta frente a lo normal del evento
            return ("movida o desenfocada: ninguna cara está nítida (la más nítida, al "
                    f"{nit / face_med * 100:.1f} % de lo normal en este evento)")
    big = [f.get("nitn", -1) for f in fs if f.get("px", 0) >= BLUR_FACE_PX]
    if big and min(big) >= 0 and max(big) < BLUR_NORM and not _false_faces(r, fs):   # (solo Windows mide «nitn»)
        return ("movida o desenfocada: ninguna cara está nítida (nitidez "     # (nº 355)
                f"{max(big):.3f}; nítida desde {BLUR_NORM:.2f})")
    shut = [f for f in fs if _measurable(f) and f["ojoI"] < EYES_SHUT and f["ojoD"] < EYES_SHUT]
    if shut and not _hugging(fs):
        # 6-dic-2026 (el usuario: «motivos confusos»): antes «no hay otra toma igual con los ojos abiertos», que se leía
        # al revés; solo se aparta si queda otra toma casi igual de ese momento (keep_unique)
        return ("ojos cerrados del todo" + (" (una persona del grupo)" if len(fs) > 1 else "")
                + ": queda otra toma casi igual de ese momento")
    return ""


def bursts(rows: list[dict]) -> list[list[int]]:
    """Grupos de tomas seguidas casi iguales (ráfagas), por hora de la cámara y parecido."""
    groups: list[list[int]] = []
    for i, r in enumerate(rows):
        if i and groups and _same_moment(rows[i - 1], r, BURST_DIST):
            groups[-1].append(i)
            continue
        groups.append([i])
    return groups


def _same_moment(a: dict, b: dict, limit: float) -> bool:
    """¿b es la toma SIGUIENTE a «a», casi igual? (hora de la cámara ≤ 3 s y parecido de Vision)"""
    dist = b.get("dist_prev")
    if dist is None:
        return False
    if "t" in a and "t" in b:
        return 0 <= b["t"] - a["t"] <= BURST_GAP and dist <= limit
    return dist <= min(limit, 0.2)


def _center(f: dict):
    return f["x"] + f["w"] / 2, f["y"] + f["h"] / 2


def _near(p: dict, other: list[dict], dx: float = 0.0, dy: float = 0.0, lo: float = 0.6, hi: float = 1.6):
    """(la cara de «other» más cerca de donde estaría p tras moverse la cámara dx, dy, con tamaño parecido; distancia)"""
    cx, cy = _center(p)
    best, bd = None, 9.0
    for g in other:
        if not lo <= _area(g) / max(_area(p), 1e-9) <= hi:
            continue
        gx, gy = _center(g)
        d = ((gx - dx - cx) ** 2 + (gy - dy - cy) ** 2) ** 0.5
        if d < bd:
            best, bd = g, d
    return best, bd


MAX_SHIFT = 0.06         # movimiento de cámara máximo entre dos repetidas (fracción del encuadre)


def _close(p: dict) -> float:
    return 0.7 * max(p["w"], 0.02)       # en una foto de grupo la vecina está a ≥1,5 caras; la gente se balancea un poco


def camera_shift(ref: list[dict], other: list[dict]):
    """Lo que se movió la cámara entre dos tomas: el desplazamiento con el que MÁS caras coinciden (si una persona se
    mueve, mandan las demás; con la mediana de dos caras mandaba justo la que se movía)."""
    if not ref or not other:
        return 0.0, 0.0
    cands = [(0.0, 0.0)]
    for p in ref:
        g, d = _near(p, other)
        if g is not None and d < MAX_SHIFT:
            cands.append((_center(g)[0] - _center(p)[0], _center(g)[1] - _center(p)[1]))

    def votes(c):
        return sum(1 for p in ref if _near(p, other, *c)[1] <= _close(p))
    best = max(cands, key=lambda c: (votes(c), -abs(c[0]) - abs(c[1])))
    # un movimiento de cámara lo tienen que confirmar AL MENOS DOS caras: con una sola, cualquier salto parece «la
    # cámara se movió» (el novio de una toma y la novia de la otra, al caminar entre bengalas)
    return best if best == (0.0, 0.0) or votes(best) >= 2 else (0.0, 0.0)


def pair_faces(ref: list[dict], other: list[dict]) -> list[dict | None]:
    """La MISMA persona en la otra toma, para cada cara de «ref» (None si no sale). Primero se corrige el pequeño
    movimiento de la cámara entre una toma y otra (camera_shift); luego cada cara tiene que caer a menos de media cara
    de donde estaba y con el mismo tamaño (o, si el tamaño cambió mucho —un bebé que se gira—, a menos de un tercio de
    cara). Un margen fijo confundía a vecinos en las fotos de grupo (la gente apretada está a menos de un 6 %)."""
    if not ref or not other:
        return [None] * len(ref)
    dx, dy = camera_shift(ref, other)
    out: list[dict | None] = []
    used = set()
    for p in ref:
        g, d = _near(p, [o for o in other if id(o) not in used], dx, dy)
        if g is None or d > _close(p):
            g, d = _near(p, [o for o in other if id(o) not in used], dx, dy, 0.3, 3.3)
            if g is not None and d > 0.35 * max(p["w"], 0.02):
                g = None
        if g is not None:
            used.add(id(g))
        out.append(g)
    for k, g in enumerate(out):                         # y MUTUA: esa cara, de vuelta, también es la más cercana a
        if g is None:                                   # esta persona (si no, quizá es otra que se movió: la novia en
            continue                                    # el sitio del novio al caminar)
        back = min(ref, key=lambda q: (_center(q)[0] + dx - _center(g)[0]) ** 2 + (_center(q)[1] + dy - _center(g)[1]) ** 2)
        if back is not ref[k]:
            out[k] = None
    return out


# --- caras que Vision no vio en una toma (en las fotos de grupo pasa: de 15 personas ve 7 en una toma y 10 en otra)
def rescue_requests(rows: list[dict]) -> dict[int, list[list]]:
    """{toma: [zonas]} donde volver a buscar una cara: en cada par de tomas que se van a comparar (repetidas y vecinas
    casi iguales), las caras de una que no salen en la otra, en el sitio donde estarían (corregido el movimiento)."""
    pairs = set()
    for g in repeat_groups(rows, dup_limit(rows)):
        pairs |= {(a, b) for a in g for b in g if a != b}
    for i in range(1, len(rows)):
        a, b = rows[i - 1], rows[i]
        if not a.get("error") and not b.get("error") and _same_moment(a, b, STRICT_DIST):
            pairs |= {(i - 1, i), (i, i - 1)}
    req: dict[int, list[list]] = {}
    for a, b in sorted(pairs):
        fx = _people(rows[a])
        if not fx:
            continue
        others = [f for f in rows[b].get("caras", []) if _area(f) >= 0.0004]
        dx, dy = camera_shift(fx, others)
        for f, g in zip(fx, pair_faces(fx, others)):
            if g is not None:
                continue
            box = [f["x"] + dx, f["y"] + dy, f["w"], f["h"]]
            lst = req.setdefault(b, [])
            if not any(abs(box[0] - o[0]) < 0.5 * f["w"] and abs(box[1] - o[1]) < 0.5 * f["h"] for o in lst):
                lst.append(box)
    return req


def rescue(rows: list[dict], req: dict[int, list[list]], path_of: Callable[[str], Path], rfui: str) -> int:
    """Vuelve a buscar esas caras con «rfui caras» (en una zona pequeña Vision sí las ve) y las añade a su toma; las
    que no aparecen quedan como «ocultas» (tapadas por un brazo, un teléfono, o giradas). Devuelve cuántas encontró."""
    if not req:
        return 0
    lines = [json.dumps({"foto": str(path_of(rows[i]["foto"])), "cajas": boxes}) for i, boxes in sorted(req.items())]
    p = subprocess.run([rfui, "caras"], input="\n".join(lines) + "\n", capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=60 + 3 * len(lines))
    got: dict[str, dict] = {}
    for line in p.stdout.splitlines():
        if line.startswith("{"):
            try:
                o = json.loads(line)
            except ValueError:
                continue
            got[o.get("foto", "")] = o
    n = 0
    for i in req:
        o = got.get(rows[i]["foto"])
        if not o or o.get("error"):
            continue
        have = rows[i].setdefault("caras", [])
        for f in o.get("caras", []):                     # sin repetir una cara que ya estaba (la zona la vuelve a ver)
            if any(abs(_center(f)[0] - _center(g)[0]) < 0.5 * g["w"] and abs(_center(f)[1] - _center(g)[1]) < 0.5 * g["h"]
                   for g in have):
                continue
            have.append(f)
            n += 1
        rows[i].setdefault("ocultas", []).extend(o.get("ocultas", []))
    return n


def _worse_than(x: dict, y: dict) -> str:
    """Motivo si «x» es claramente peor que su vecina «y» (casi igual): misma persona con los ojos cerrados en x y
    abiertos en y, o su cara mucho más movida, o mucho peor de luz. '' si no hay una diferencia clara."""
    mx = _main_faces(x)
    pairs = [(f, g) for f, g in zip(mx, pair_faces(mx, y.get("caras", []))) if g is not None]
    if not pairs:
        return ""
    if any(_blink(f) and _open(g) for f, g in pairs) and not any(_blink(g) for g in (gg for _, gg in pairs)):
        return "ojos cerrados"
    fn = [(f.get("nit", -1), g.get("nit", -1)) for f, g in pairs if f.get("nit", -1) > 0 and g.get("nit", -1) > 0]
    if fn and all(a < 0.25 * b for a, b in fn) and float(x.get("nit", 0)) < 0.6 * float(y.get("nit", 1) or 1):
        return "movida o desenfocada"
    fl = [(f.get("lum", -1), g.get("lum", -1)) for f, g in pairs if f.get("lum", -1) >= 0 and g.get("lum", -1) >= 0]
    if fl and all((a < 35 or a > 235) and 60 <= b <= 210 for a, b in fl):
        return "caras oscuras" if fl[0][0] < 35 else "caras quemadas"
    return ""


STRICT_DIST = 0.22       # para comparar dos tomas, tienen que ser CASI IGUALES (no otro momento de la ráfaga)


# --- repetidas
def _dist(rows: list[dict], i: int, j: int) -> float | None:
    """Parecido de Vision entre la toma i y una anterior j (rfui da el de las 4 anteriores). None = no se sabe."""
    k = i - j - 1
    ds = rows[i].get("dists")
    if isinstance(ds, list) and 0 <= k < len(ds) and ds[k] is not None and ds[k] >= 0:
        return float(ds[k])
    if k == 0 and rows[i].get("dist_prev") is not None:
        return float(rows[i]["dist_prev"])
    return None


def _centesimas(r: dict) -> bool:
    """¿Trae la hora de la toma en centésimas (la cámara las escribe; sin ellas el segundo va redondeado)?"""
    return abs(float(r["t"]) - round(float(r["t"]))) > 1e-6


def _twins(rows: list[dict], i: int, j: int, limit: float) -> float | None:
    """Parecido si i y j (anterior) son la misma pose repetida; None si no lo son."""
    a, b = rows[j], rows[i]
    d = _dist(rows, i, j)
    if d is None:
        return None
    if not ("t" in a and "t" in b):
        limit = min(limit, DUP_STRICT)                  # sin hora de la cámara: solo si son clavadas
    elif limit >= DUP_DIST_WIN and abs(float(b["t"]) - float(a["t"])) <= DUP_BURST_GAP and d > limit \
            and _centesimas(a) and _centesimas(b) \
            and abs(len(_people(a)) - len(_people(b))) <= max(len(_people(a)), len(_people(b))) // 4:
        # (15-dic-2026) Windows, en ráfaga: ver DUP_BURST_WIN. Solo con la hora en centésimas (sin ellas, «1 s» puede
        # ser casi 2: en «30 nov», Sony sin centésimas, DSC05152/05153 a 0,25 se miraron como otro momento). Si entra
        # alguien más en la foto ya es otra (DSC04986/4987: 1 persona y 2); en un grupo el detector ve unas caras más o
        # menos (12 y 9): eso no cuenta
        limit = max(limit, DUP_BURST_WIN)
    if d > limit:
        return None
    if "ev" in a and "ev" in b and abs(float(a["ev"]) - float(b["ev"])) >= DUP_EV:
        return None                                      # horquillado (HDR)
    return d


def _emb(r: dict):
    """La huella de CLIP de una foto (vector unitario) o None. Se decodifica una vez y se guarda en la fila."""
    e = r.get("_emb")
    if e is None and r.get("clip_emb"):
        try:
            import base64
            import numpy as np
            v = np.frombuffer(base64.b64decode(r["clip_emb"]), np.float16).astype(np.float32)
            n = float(np.linalg.norm(v))
            e = v / n if n > 0 else False
        except Exception:  # noqa: BLE001
            e = False
        r["_emb"] = e
    return e if e is not None and e is not False else None


def clip_dist(a: dict, b: dict) -> float | None:
    """1 − coseno entre las huellas de CLIP de dos fotos; None si a alguna le falta."""
    x, y = _emb(a), _emb(b)
    if x is None or y is None:
        return None
    return max(0.0, 1.0 - float(x @ y))


def _dino(r: dict):
    """(15-dic-2026) La huella de DINOv2 de una foto (vector unitario) o None. Se decodifica una vez."""
    e = r.get("_dino")
    if e is None and r.get("dino_emb"):
        try:
            import base64
            import numpy as np
            v = np.frombuffer(base64.b64decode(r["dino_emb"]), np.float16).astype(np.float32)
            n = float(np.linalg.norm(v))
            e = v / n if n > 0 else False
        except Exception:  # noqa: BLE001
            e = False
        r["_dino"] = e
    return e if e is not None and e is not False else None


def dino_dist(a: dict, b: dict) -> float | None:
    """1 − coseno entre las huellas de DINOv2 de dos fotos; None si a alguna le falta."""
    x, y = _dino(a), _dino(b)
    if x is None or y is None:
        return None
    return max(0.0, 1.0 - float(x @ y))


def same_shot(a: dict, b: dict) -> float | None:
    """(23-dic-2026) 0-1: lo seguro que es que dos tomas sean la misma disparada otra vez (ver SAME_SHOT); None si a alguna le
    falta una huella, la orientación o la hora."""
    d, c = dino_dist(a, b), clip_dist(a, b)
    if d is None or c is None or "t" not in a or "t" not in b or a.get("ori") != b.get("ori"):
        return None
    import math
    k, w_d, w_c, w_s = SAME_SHOT
    x = k + w_d * d ** 0.5 + w_c * c ** 0.5 + w_s * math.log1p(abs(float(a["t"]) - float(b["t"])))
    return 1.0 / (1.0 + math.exp(-x))


def _dino_twins(rows: list[dict], i: int, g: list[int]) -> list[float | None] | None:
    """(15-dic-2026) Como _clip_twins, con la huella de DINOv2 (ver DINO_DUP). None = a alguna le falta: se decide
    con CLIP o, sin él, como siempre. (23-dic-2026) Con las dos huellas y la hora, con todo a la vez (same_shot)."""
    r = rows[i]
    if _dino(r) is None or not r.get("ori") or any(_dino(rows[m]) is None or not rows[m].get("ori") for m in g):
        return None
    last = rows[g[-1]]
    if i - g[0] > CLIP_DUP_BACK:
        return [None]
    if "t" in r and "t" in last and abs(float(r["t"]) - float(last["t"])) > CLIP_DUP_GAP:
        return [None]
    p = same_shot(last, r)
    if p is not None:
        junto = max(float(q.get("clip_beso") or 0) for q in (r, *(rows[m] for m in g))) >= CLOSE_COUPLE
        lim, todas = (SAME_SHOT_CLOSE, SAME_SHOT_CLOSE) if junto else (SAME_SHOT_P, SAME_SHOT_ALL)
        if p < lim or ("ev" in r and "ev" in last and abs(float(r["ev"]) - float(last["ev"])) >= DUP_EV):
            return [None]                                # (o un horquillado, HDR)
        ps = [same_shot(rows[m], r) for m in g]
        return [1.0 - q if q is not None and q >= todas else None for q in ps]
    d_last = dino_dist(r, last)
    if d_last is None or d_last > DINO_DUP or last.get("ori") != r.get("ori"):
        return [None]
    if "ev" in r and "ev" in last and abs(float(r["ev"]) - float(last["ev"])) >= DUP_EV:
        return [None]                                    # horquillado (HDR)
    out: list[float | None] = []
    for m in g:
        x = rows[m]
        d = dino_dist(r, x)
        out.append(d if d is not None and d <= DINO_DUP_ALL and x.get("ori") == r.get("ori") else None)
    return out


def _clip_twins(rows: list[dict], i: int, g: list[int]) -> list[float | None] | None:
    """(11-dic-2026) ¿Va la toma i al grupo g de repetidas, según la huella de CLIP? None = sin huella o sin
    orientación en alguna (se decide como siempre); si no, la distancia con cada una del grupo (None en la que no
    cuadra: otra orientación, demasiado lejos en el tiempo o en el parecido). Ver CLIP_DUP."""
    r = rows[i]
    if _emb(r) is None or not r.get("ori"):
        return None
    if any(_emb(rows[m]) is None or not rows[m].get("ori") for m in g):
        return None
    last = rows[g[-1]]
    if i - g[0] > CLIP_DUP_BACK:
        return [None]
    gap = abs(float(r["t"]) - float(last["t"])) if "t" in r and "t" in last else None
    if gap is not None and gap > CLIP_DUP_GAP:
        return [None]
    d_last = clip_dist(r, last)
    lim = CLIP_DUP_BURST if gap is not None and gap <= CLIP_BURST_GAP else \
        CLIP_DUP_NEAR if gap is not None and gap <= CLIP_NEAR_GAP else CLIP_DUP
    if d_last is None or d_last > lim:
        return [None]
    sure = CLIP_DUP_NEAR_SURE if gap is not None and gap <= CLIP_NEAR_GAP else CLIP_DUP_SURE
    burst = gap is not None and gap <= CLIP_BURST_GAP             # en ráfaga la gente se mueve (baile): no se mira
    if d_last > sure and not burst and not _same_people(r, last):
        return [None]
    if "ev" in r and "ev" in last and abs(float(r["ev"]) - float(last["ev"])) >= DUP_EV:
        return [None]                                    # horquillado (HDR)
    out: list[float | None] = []
    for m in g:
        x = rows[m]
        d = clip_dist(r, x)
        out.append(d if d is not None and d <= CLIP_DUP_ALL and x.get("ori") == r.get("ori") else None)
    return out


def _same_people(a: dict, b: dict) -> bool:
    """(14-dic-2026) ¿Sale la misma gente en el mismo sitio? Al menos la mitad de las personas de la toma con menos
    gente están en la otra (pair_faces: misma posición y tamaño, corrigiendo el movimiento de la cámara). Sin nadie en
    ninguna de las dos (detalles, decoración): sí. Con gente en una y en la otra no: no."""
    pa, pb = _people(a), _people(b)
    if not pa and not pb:
        return True
    if not pa or not pb:
        return False
    ref, other = (pa, b) if len(pa) <= len(pb) else (pb, a)
    found = sum(g is not None for g in pair_faces(ref, [f for f in other.get("caras", []) if _area(f) >= 0.0004]))
    return 2 * found >= len(ref)


def _print(f: dict):
    """La huella de una cara (también la de las pequeñas), o None."""
    return f.get("id") or f.get("idc")


def _cos(v, w) -> float:
    return sum(a * b for a, b in zip(v, w)) / ((sum(a * a for a in v) * sum(b * b for b in w)) ** 0.5 + 1e-9)


def _clear_faces(r: dict) -> list[dict]:
    """Las caras de las que se sabe bien quién es: seguras, de frente, con huella y no muy pequeñas frente a la mayor."""
    fs = [f for f in r.get("caras", []) if _print(f) and float(f.get("conf", 1)) >= 0.88 and float(f.get("malla", 1)) >= 0.9
          and abs(f.get("yaw", 0.0)) <= PROFILE]
    big = max((_area(f) for f in fs), default=0.0)
    return [f for f in fs if _area(f) >= 0.25 * big]


def _missing(fs: list[dict], r: dict, sure: float = 0.0) -> int:
    """Cuántas de esas personas no salen en la toma r: ni su huella, ni nadie en su sitio (o en su sitio hay otra). `sure`: sin
    nadie en su sitio, solo cuentan las caras tan seguras como eso (en un grupo grande alguna se queda sin ver)."""
    otras = [_print(g) for g in r.get("caras", []) if _print(g)]
    clear = _clear_faces(r)
    n = 0
    for f, g in zip(fs, pair_faces(fs, [g for g in r.get("caras", []) if _area(g) >= 0.0004])):
        v = _print(f)
        if any(_cos(v, w) >= PEOPLE_SAME for w in otras):
            continue
        n += (float(f.get("conf", 1)) >= sure if g is None else
              any(g is c for c in clear) and _cos(v, _print(g)) < PEOPLE_OTHER)
    return n


def _other_people(a: dict, b: dict) -> bool:
    """(23-dic-2026) ¿Sale otra gente? Ver PEOPLE_SAME. Sin huellas de cara (Mac, detalles, una sola persona): no se sabe, no."""
    fa, fb = _clear_faces(a), _clear_faces(b)
    n = max(len(fa), len(fb))
    ppal = []                                            # (de 1 a 3 posando: los novios con cada invitado, una dama tras otra)
    for r, fs in ((a, fa), (b, fb)):
        big = max((_area(f) for f in r.get("caras", []) if _credible(f)), default=0.0)
        ppal.append([f for f in fs if _area(f) >= SAVE_MAIN * big])
    pa, pb = ppal
    if 1 <= len(pa) <= 3 and 1 <= len(pb) <= 3 and all(abs(f.get("yaw", 0.0)) <= FEW_YAW for f in pa + pb) \
            and _missing(pa, b) and _missing(pb, a):
        return True
    if n < 2:
        return False
    if min(len(fa), len(fb)) >= 4 and sum(abs(f.get("yaw", 0.0)) <= POSED_YAW for f in fa + fb) >= 0.8 * len(fa + fb) \
            and _missing(fa, b, POSED_SURE) + _missing(fb, a, POSED_SURE) >= 1:
        return True
    parte = max(_missing(fa, b) / max(1, len(fa)), _missing(fb, a) / max(1, len(fb)))
    return parte > (PEOPLE_MISS if n >= 4 else PEOPLE_MISS_FEW)


def dup_limit(rows: list[dict]) -> float:
    """Parecido máximo de las repetidas para estas medidas: DUP_DIST_WIN si las midió el motor de Windows."""
    ok = [r for r in rows if not r.get("error")]
    return DUP_DIST_WIN if ok and sum(r.get("motor") == "win" for r in ok) * 2 > len(ok) else DUP_DIST


def repeat_groups(rows: list[dict], limit: float = DUP_DIST, skip=()) -> list[list[int]]:
    """Grupos de la misma pose repetida: cada toma, a ≤DUP_GAP s de la anterior del grupo, y TODAS parecidas entre sí
    (no solo con la de al lado: así una ráfaga larga que va cambiando no se junta entera)."""
    groups: list[list[int]] = []
    for i, r in enumerate(rows):
        if r.get("error") or r.get("foto") in skip:
            continue
        best, bd = None, 9.0
        for g in groups[-(CLIP_DUP_BACK + 1):]:
            ds = _dino_twins(rows, i, g)                 # (15-dic-2026) con la de DINOv2, si la tienen todas
            if ds is None:
                ds = _clip_twins(rows, i, g)             # (11-dic-2026) con la huella de CLIP, si la hay
            if ds is None:                               # sin huella: como siempre
                if i - g[0] > DUP_BACK:
                    continue
                last = rows[g[-1]]
                if "t" in last and "t" in r and abs(float(r["t"]) - float(last["t"])) > DUP_GAP:
                    continue
                ds = [_twins(rows, i, m, limit) for m in g]
            if not ds or any(d is None for d in ds):
                continue
            if any(_other_people(r, rows[m]) for m in g):     # (23-dic-2026) la misma pose, con otra gente
                continue
            if max(ds) < bd:
                best, bd = g, max(ds)
        if best is not None:
            best.append(i)
        else:
            groups.append([i])
    return [g for g in groups if len(g) > 1]


def _people(r: dict) -> list[dict]:
    """Las caras de la foto que cuentan (también las pequeñas de una foto de grupo; no la gente lejos del fondo)."""
    fs = [f for f in r.get("caras", []) if _area(f) >= 0.0004]
    if not fs:
        return []
    big = max(_area(f) for f in fs)
    return [f for f in fs if _area(f) >= 0.12 * big]


def _openness(f: dict | None) -> float | None:
    """Lo abiertos que están sus ojos (el más cerrado de los dos), si se pueden juzgar."""
    return min(float(f["ojoI"]), float(f["ojoD"])) if f and _measurable(f) else None


def _more_open(f: dict | None, g: dict | None) -> bool:
    """¿Ojos claramente más abiertos en f que en g? (abiertos en f; en g cerrados o a medio cerrar, p. ej. comiendo
    pastel o riéndose; y bastante más: ≥1,35 veces)."""
    a, b = _openness(f), _openness(g)
    return a is not None and b is not None and a >= EYE_OPEN and b < EYE_OPEN and a >= EYES_CLEAR * b


def _eyes(f: dict | None) -> str:
    """'a' abiertos, 'c' cerrados, '' no se sabe (de perfil, mirando abajo o a medias)."""
    if not f or not _measurable(f):
        return ""
    if f["ojoI"] < EYE_CLOSED and f["ojoD"] < EYE_CLOSED:
        return "c"
    if f["ojoI"] >= EYE_OPEN and f["ojoD"] >= EYE_OPEN:
        return "a"
    return ""


def _better(f: dict, g: dict | None, big: float) -> str:
    """Qué tiene CLARAMENTE mejor esta persona en la cara f que en g (ella misma en otra toma); '' si nada.
    big = la cara más grande de la toma de f (para saber si es protagonista)."""
    main = _area(f) >= 0.45 * big
    if g is None:                                       # en la otra toma no se le ve la cara
        return "se le ve la cara" if main and float(f.get("calidad", 0) or 0) >= 0.35 else ""
    if _more_open(f, g):
        return "ojos abiertos"
    nf, ng = float(f.get("nit", -1)), float(g.get("nit", -1))
    if main and nf > 0 and 0 < ng < SHARP_CLEAR * nf:
        return "más nítida"
    qf, qg = f.get("calidad"), g.get("calidad")
    lim = Q_CLEAR_MAIN if main and min(f.get("px", 0), g.get("px", 0)) >= 150 else Q_CLEAR
    if qf is not None and qg is not None and float(qf) - float(qg) >= lim:
        return "mejor cara"
    return ""


def _seen_by_id(f: dict, others: list[dict]) -> bool:
    """¿Sale esta persona (por la huella de su cara, «id») entre `others`? False si no hay huellas que comparar."""
    v = f.get("id")
    if not v:
        return False
    nv = sum(a * a for a in v) ** 0.5
    for g in others:
        w = g.get("id")
        if w and sum(a * b for a, b in zip(v, w)) / (nv * sum(b * b for b in w) ** 0.5 + 1e-9) >= PROTA_MATCH:
            return True
    return False


def better_in(x: dict, y: dict, main_only: bool = False) -> str:
    """'' si la toma y es IGUAL O MEJOR que x para todas las personas de x (entonces x sobra); si no, qué tiene x mejor
    («ojos abiertos», «más nítida», «mejor cara», «se le ve la cara»). Así nunca se tira una toma que tiene algo
    bueno que la otra no tiene (p. ej. en una foto de grupo, una persona con los ojos abiertos).
    main_only: solo cuentan las personas principales (las repetidas: ver SAVE_MAIN)."""
    fx = _people(x)
    if not fx:                                          # sin caras (detalles, salón): nitidez y nota de toda la foto
        if main_only:
            return ""
        nx, ny = float(x.get("nit", 0) or 0), float(y.get("nit", 0) or 0)
        if nx > 0 and ny < SHARP_CLEAR * nx:
            return "más nítida"
        ex, ey = x.get("estetica"), y.get("estetica")
        if ex is not None and ey is not None and float(ex) - float(ey) >= Q_CLEAR:
            return "más bonita"
        return ""
    big = max(_area(f) for f in fx)
    others = [f for f in y.get("caras", []) if _area(f) >= 0.0004]
    crowd = len(_people(y)) >= len(fx)
    for f, g in zip(fx, pair_faces(fx, others)):
        # (14-dic-2026, el usuario: «tienes que ver fotos repetidas») «se le ve la cara» salvaba 35 repetidas en dos
        # bodas (la novia peinándose ×7, el velo en el altar…): la cara SÍ salía en la otra toma, solo que se movió y
        # no se pudo emparejar por su sitio. Si en la otra sale al menos la misma gente, o se la reconoce por su
        # huella, no «desapareció».
        if g is None and (crowd or _seen_by_id(f, others)):
            continue
        why = _better(f, g, big)
        if why and main_only and (_area(f) < SAVE_MAIN * big or why == "más nítida" and not (
                0 < float(g.get("nit", -1)) < SAVE_SHARP * float(f.get("nit", 0)))):
            continue                                    # (repetidas: ver SAVE_MAIN y SAVE_SHARP)
        if why:
            return why
    return ""


def _gemma_good(r: dict) -> float:
    """(7-dic-2026) Lo que Gemma da a «buena, para entregar» (0 si no la miró: en el Mac, o con Gemma apagada)."""
    p = r.get("gemma")
    return float(p[0]) if isinstance(p, list) and p else 0.0


def _gemma_blurred(rows: list[dict], g: list[int], letter: int = 1, limit: float = GEMMA_BLUR) -> dict[int, int]:
    """(7-dic-2026) En un grupo de tomas casi iguales: 1 a las que Gemma ve borrosas (≥ GEMMA_BLUR) cuando otra del
    grupo la ve claramente nítida (< GEMMA_BURST). Si las ve todas igual, no cuenta (0 a todas). Con letter=2 y
    limit=GEMMA_EYES, lo mismo con los ojos cerrados."""
    gb = {}
    for i in g:
        p = rows[i].get("gemma")
        gb[i] = float(p[letter]) if isinstance(p, list) and len(p) > letter else \
            (rows[i].get("gemma_borrosa") if letter == 1 else None)
    seen = [float(v) for v in gb.values() if v is not None]
    if not seen or min(seen) >= GEMMA_BURST:
        return dict.fromkeys(g, 0)
    return {i: int(v is not None and float(v) >= limit) for i, v in gb.items()}


def best_of(rows: list[dict], g: list[int]):
    """(tomas del grupo de mejor a peor, {toma: personas con los ojos cerrados que en otra toma los tienen abiertos}).
    La mejor: menos ojos cerrados, luego menos a medio cerrar, luego la que Gemma no ve movida (si otra del grupo
    sí sale nítida); luego mejor calidad de cara (pesan más las caras grandes: los protagonistas),
    más nítida y más estética."""
    faces = {i: _people(rows[i]) for i in g}
    ref = max(g, key=lambda i: len(faces[i]))               # la toma donde se ven más caras
    persons = faces[ref]
    seen = {i: (persons if i == ref else pair_faces(persons, faces[i])) for i in g}
    closed = dict.fromkeys(g, 0)
    half = dict.fromkeys(g, 0)                                # ojos a medio cerrar donde en otra toma están abiertos
    for k in range(len(persons)):
        states = {i: _eyes(seen[i][k]) for i in g}
        if "a" in states.values():                          # esa persona sale bien en alguna toma
            for i, st in states.items():
                closed[i] += st == "c"
        for i in g:
            half[i] += any(_more_open(seen[j][k], seen[i][k]) for j in g if j != i) and states[i] != "c"
    sharp_max = max(_sharp(rows[i]) for i in g) or 1.0
    # (15-dic-2026) claramente más movida: va ANTES que los ojos. En «14 NOV REU» se quedaba una toma 9 y 39 veces
    # más blanda que su gemela (OSZ_0113, 0172) porque en la nítida alguien parpadeaba; movida no sirve ni con los
    # ojos abiertos (y si en la nítida alguien tiene los ojos claramente mejor, se quedan las dos: better_in)
    soft = {i: int(_sharp(rows[i]) < SHARP_CLEAR * sharp_max) for i in g}
    gemma_blur = _gemma_blurred(rows, g)
    gemma_eyes = _gemma_blurred(rows, g, 2, GEMMA_EYES)
    ga = {i: _gemma_good(rows[i]) for i in g}
    if max(ga.values()) - min(ga.values()) < GEMMA_BEST_CLEAR:      # 0,97 contra 0,94 es ruido: no cuenta
        ga = dict.fromkeys(g, 0.0)

    weights = [_area(p) ** 0.5 for p in persons]

    def score(i):
        qs = [float((f or {}).get("calidad", 0) or 0) for f in seen[i]]
        q = sum(w * v for w, v in zip(weights, qs)) / sum(weights) if qs else 0.0
        ex = [_expr(f) for f in seen[i]]                     # 29-nov-2026: sonrisa, boca, mirada (Windows)
        ew = [(w, v) for w, v in zip(weights, ex) if v is not None]
        e = sum(w * v for w, v in ew) / sum(w for w, _ in ew) if ew else 0.0
        est = rows[i].get("estetica")
        est = float(est) if est is not None else float(rows[i].get("nota", 0) or 0)
        return (-soft[i], -closed[i], -half[i], -gemma_blur[i], -gemma_eyes[i],
                q + 0.4 * e + 0.3 * _sharp(rows[i]) / sharp_max + 0.2 * est + GEMMA_BEST_W * ga[i], -i)

    return sorted(g, key=score, reverse=True), closed


def _expr(f: dict | None) -> float | None:
    """Expresión de una cara para elegir entre repetidas (29-nov-2026): sonriendo suma, la boca abierta a media
    palabra (sin sonrisa) y mirar a otro lado restan. None si no se midió (Mac, o cara de perfil)."""
    if not f or ("sonrisa" not in f and "mirada" not in f):
        return None
    s = float(f.get("sonrisa", 0) or 0)
    b = float(f.get("boca", 0) or 0)
    v = s - (0.8 * max(0.0, b - 0.3) if s < 0.4 else 0.0)
    if "mirada" in f:
        v -= 0.6 * max(0.0, float(f["mirada"]) - 0.12)
    return v


def nota(rows: list[dict]) -> None:
    """29-nov-2026: «nota» de 0 a 1 de cada foto donde no hay nota estética de la IA (Windows): nitidez frente al resto
    del evento, luz de las caras, caras enteras (no cortadas por el borde), de frente, con los ojos abiertos y
    sonriendo. SOLO sirve para elegir la mejor de unas repetidas: nunca aparta una foto por sí sola."""
    nits = sorted(_sharp(r) for r in rows if not r.get("error") and _sharp(r) > 0)
    med = nits[len(nits) // 2] if nits else 0.0
    for r in rows:
        if r.get("error") or r.get("estetica") is not None:
            continue
        sh = min(1.0, _sharp(r) / (2 * med)) if med > 0 else 0.5
        fs = _main_faces(r)
        if not fs:
            r["nota"] = round(0.3 + 0.4 * sh, 3)
            continue
        big = max(fs, key=_area)
        lum = float(big.get("lum", 120) or 120)
        luz = 1.0 - min(1.0, abs(lum - 140) / 110)
        borde = min(big["x"], big["y"], 1 - big["x"] - big["w"], 1 - big["y"] - big["h"])
        entera = 1.0 if borde > 0.01 else 0.4
        ex = [v for v in (_expr(f) for f in fs) if v is not None]
        e = max(-0.5, min(1.0, sum(ex) / len(ex))) if ex else 0.3
        q = sum(float(f.get("calidad", 0) or 0) for f in fs) / len(fs)
        r["nota"] = round(0.25 * sh + 0.15 * luz + 0.1 * entera + 0.25 * q + 0.25 * (e + 0.5) / 1.5, 3)


# ---- protagonistas (29-nov-2026): la quinceañera, los novios… = las caras que más salen en el evento
PROTA_MATCH = 0.5        # coseno SFace: la misma persona (como people_overlap en seleccion_win)
PROTA_SHARE = 0.08       # sale en al menos el 8 % de las fotos con caras…
PROTA_MIN = 8            # …y en 8 fotos o más
PROTA_REL = 0.4          # y al menos en el 40 % de las fotos que la persona que más sale
PROTA_MAX = 3            # como mucho 3 protagonistas


def protagonists(rows: list[dict]) -> int:
    """Marca «prota» en las fotos donde sale un protagonista (reconocido por la huella de su cara, «id», que mide el
    motor de Windows). Devuelve cuántos protagonistas encontró. Sin huellas (Mac), nada."""
    faces = [(i, f["id"]) for i, r in enumerate(rows) if not r.get("error")
             for f in r.get("caras", []) if f.get("id")]
    if len(faces) < PROTA_MIN:
        return 0
    cent: list[list[float]] = []                        # (en Python puro: en el Mac no hay numpy)
    norms: list[float] = []
    members: list[set] = []
    for i, v in faces:
        best, bs = -1, -2.0
        for c, (cv, cn) in enumerate(zip(cent, norms)):
            s = sum(a * b for a, b in zip(cv, v)) / (cn + 1e-9)
            if s > bs:
                best, bs = c, s
        if best >= 0 and bs >= PROTA_MATCH:
            cv = cent[best] = [a + b for a, b in zip(cent[best], v)]
            norms[best] = sum(a * a for a in cv) ** 0.5
            members[best].add(i)
            continue
        cent.append(list(v))
        norms.append(sum(a * a for a in v) ** 0.5)
        members.append({i})
    with_faces = len({i for i, _ in faces})
    order = sorted(range(len(members)), key=lambda c: -len(members[c]))
    top = len(members[order[0]])
    prota = [c for c in order[:PROTA_MAX]
             if len(members[c]) >= max(PROTA_MIN, PROTA_SHARE * with_faces) and len(members[c]) >= PROTA_REL * top]
    for c in prota:
        for i in members[c]:
            rows[i]["prota"] = True
    return len(prota)


DEFECT = {"ojos cerrados": ", con ojos cerrados", "movida o desenfocada": ", movida",
          "caras oscuras": ", más oscura", "caras quemadas": ", quemada"}


def _why_best(k: dict, x: dict) -> str:
    """(6-dic-2026, el usuario: «motivos confusos») Por qué se queda k y no x, su repetida, en pocas palabras."""
    why = better_in(k, x)
    if why == "se le ve la cara":
        return "se ven mejor las caras"
    if why:
        return why
    fk = _people(k)
    if fk:
        gx = pair_faces(fk, [f for f in x.get("caras", []) if _area(f) >= 0.0004])
        ek = [e for e in (_expr(f) for f in fk) if e is not None]
        ex = [e for e in (_expr(g) for g in gx) if e is not None]
        if ek and ex and sum(ek) / len(ek) - sum(ex) / len(ex) >= 0.15:
            return "mejor gesto"
        qk = [float(f.get("calidad", 0) or 0) for f in fk]
        qx = [float((g or {}).get("calidad", 0) or 0) for g in gx]
        if qk and sum(qk) / len(qk) - sum(qx) / len(qx) >= 0.05:
            return "caras algo mejores"
    if _sharp(x) > 0 and _sharp(k) >= 1.15 * _sharp(x):
        return "algo más nítida"
    return "casi idénticas"


def _repeats(rows: list[dict], skip, limit: float = DUP_DIST, kept_better: dict | None = None) -> dict[str, str]:
    """Repetidas que sobran. De cada grupo se queda la mejor, y TAMBIÉN cualquier otra que tenga algo claramente mejor
    que todas las que se quedan (una persona con los ojos abiertos, más nítida o con mejor cara): solo sobra la toma
    que otra que se queda iguala o mejora en todo. kept_better: {foto: qué tenía mejor} de las que se salvaron así."""
    out: dict[str, str] = {}
    for g in repeat_groups(rows, limit, skip):
        ranked, closed = best_of(rows, g)
        best = ranked[0]
        kept = [best]
        backup = BACKUP_FROM and len(g) >= BACKUP_FROM
        for i in ranked[1:]:
            if backup and len(kept) < 2:                  # respaldo (apagado desde el 15-dic-2026)
                kept.append(i)
                continue
            k = next((k for k in kept if not better_in(rows[i], rows[k], not backup)), None)
            if k is None:                                 # tiene algo mejor que cada una de las que se quedan
                kept.append(i)
                if kept_better is not None:
                    kept_better[rows[i]["foto"]] = better_in(rows[i], rows[best])
                continue
            # el defecto solo se nombra si es CLARO (misma persona, ver _worse_than); si no, es la misma foto, peor nota
            extra = ", con ojos cerrados" if closed[i] > closed[k] else DEFECT.get(_worse_than(rows[i], rows[k]), "")
            if backup:                                    # se nombran las dos que se quedan
                tail = f" (las 2 mejores de las {len(g)}: una de respaldo)"
                out[rows[i]["foto"]] = (f"repetida{extra}: se quedan "
                                        + " y ".join(Path(rows[j]["foto"]).stem for j in kept[:2]) + tail)
                continue
            de = "las dos" if len(g) == 2 else f"las {len(g)}"
            tail = f" (la mejor de {de}: {_why_best(rows[k], rows[i])})" if k == best else " (igual o mejor en todo)"
            out[rows[i]["foto"]] = f"repetida{extra}: se queda {Path(rows[k]['foto']).stem}{tail}"
    return out


def decide(rows: list[dict]) -> dict[str, str]:
    """{foto: motivo} de las que se apartan. Ver la explicación del módulo."""
    ok_rows = [r for r in rows if not r.get("error")]
    n = len(ok_rows)
    nota(rows)
    protagonists(rows)
    accidental = {r["foto"]: why for r in ok_rows if (why := _accidental(r))}
    negras = [i for i, r in enumerate(rows) if not r.get("error") and r["foto"] not in accidental and _no_flash(rows, i)]
    nits = sorted(float(r["nit"]) for r in ok_rows if float(r.get("nit", 0) or 0) > 0)
    nit_med = nits[len(nits) // 2] if len(nits) >= 20 else 0.0     # con pocas fotos no hay mediana fiable
    soft = {r["foto"]: why for r in ok_rows if r["foto"] not in accidental and (why := _soft_bad(r, nit_med))}
    if len(soft) > max(3, int(SOFT_MAX_SHARE * n)):     # tantas «a solas» = algo raro con esa cámara: no
        soft = {}
    fn = sorted(_sharp(r) for r in ok_rows if _main_faces(r) and _sharp(r) > 0)
    face_med = fn[len(fn) // 2] if len(fn) >= 20 else 0.0
    defects = {r["foto"]: why for r in ok_rows
               if r["foto"] not in accidental and r["foto"] not in soft and (why := _defect(r, face_med))
               and not (why.startswith(BLUR_WHY) and _not_blurred(r, why))}
    if len(defects) > max(3, int(DEFECT_MAX_SHARE * n)):
        defects = {}
    zone = {r["foto"]: why for r in ok_rows if r["foto"] not in accidental and r["foto"] not in soft
            and r["foto"] not in defects and (why := _zone_blur(r)) and not _not_blurred(r, why)}
    if len(zone) > max(3, int(ZONE_MAX_SHARE * n)):
        zone = {}
    defects.update(zone)
    prota = {r["foto"] for r in ok_rows if r.get("prota")}  # protagonistas: nunca por un defecto a solas (solo
    soft = {k: v for k, v in soft.items() if k not in prota}        # repetidas claras o con la de al lado casi igual)
    # 30-nov-2026 (el usuario: «ninguna toma borrosa debe pasar»): una foto movida o desenfocada se aparta aunque
    # salgan los protagonistas (antes se quedaban los novios borrosos)
    defects = {k: v for k, v in defects.items() if k not in prota or v.startswith(BLUR_WHY)}
    shut = {k: v for k, v in defects.items() if v.startswith("ojos cerrados")}   # al final: si hay una toma gemela,
    defects = {k: v for k, v in defects.items() if k not in shut}                # su motivo («en A1… está bien») vale más
    lone = {**accidental, **soft, **defects}
    for i in negras:                                     # (no compiten con las repetidas)
        lone[rows[i]["foto"]] = NO_FLASH
    repes = _repeats(rows, lone, dup_limit(rows))
    if len(repes) > max(10, DUP_MAX_SHARE * n):          # más de la mitad repetida: solo las clavadas
        repes = _repeats(rows, lone, DUP_STRICT)
    taken = set(lone) | set(repes)
    comp: dict[str, str] = {}
    for i in range(1, len(rows)):
        a, b = rows[i - 1], rows[i]
        if a.get("error") or b.get("error") or not _same_moment(a, b, STRICT_DIST):
            continue
        for x, y in ((a, b), (b, a)):
            if x["foto"] in comp or y["foto"] in comp or x["foto"] in taken or y["foto"] in taken:
                continue
            why = _worse_than(x, y)
            if why and not _worse_than(y, x) and not better_in(x, y):    # y igual o mejor para todas las personas
                comp[x["foto"]] = f"{why} (en {Path(y['foto']).stem}, la toma de al lado, está bien)"
    if len(comp) > max(3, int(MAX_SHARE * n)):           # demasiadas por comparación: algo no cuadra (p. ej. una
        comp = {}                                        # cámara rara): esas no
    out = {**comp, **repes, **lone}
    out = {**{k: v for k, v in shut.items() if k not in out}, **out}
    out.update(cross_repeats(rows, out))
    for keep in keep_one_per_moment(ok_rows, out):
        out.pop(keep, None)
    for keep in keep_unique(rows, out):
        out.pop(keep, None)
    for i in negras:                                     # la negra solo se va si QUEDA la de luz, y de seguido (≤ DUP_GAP)
        if out.get(rows[i]["foto"]) == NO_FLASH and not _no_flash(rows, i, out):
            out.pop(rows[i]["foto"])
    return out


NO_FLASH = "toma negra (no saltó el flash; la de al lado sí tiene luz)"


def cross_repeats(rows: list[dict], out: dict[str, str]) -> dict[str, str]:
    """29-nov-2026 (segundo fotógrafo): dos cámaras con la MISMA toma casi igual en el mismo instante («xcam», que
    mide el motor de Windows): sobra la peor, con las mismas reglas que las repetidas (solo si la otra es igual o
    mejor para todas las personas)."""
    idx = {r["foto"]: i for i, r in enumerate(rows) if not r.get("error")}
    res: dict[str, str] = {}
    seen = set()
    for i, r in enumerate(rows):
        for name, d in r.get("xcam", []) or []:
            j = idx.get(name)
            if j is None or float(d) > DUP_DIST or (min(i, j), max(i, j)) in seen:
                continue
            seen.add((min(i, j), max(i, j)))
            a, b = rows[i]["foto"], rows[j]["foto"]
            if a in out or b in out or a in res or b in res:
                continue
            if _other_people(rows[i], rows[j]):
                continue
            ranked, closed = best_of(rows, [i, j])
            best, worst = ranked
            if not better_in(rows[worst], rows[best]):
                extra = ", con ojos cerrados" if closed[worst] > closed[best] else ""
                res[rows[worst]["foto"]] = (f"repetida{extra} (otra cámara): se queda {Path(rows[best]['foto']).stem}"
                                            " (la mejor de las dos)")
    return res


def _twin_kept(rows: list[dict], i: int, out: dict[str, str]) -> bool:
    """¿Queda (no apartada) otra toma CASI IGUAL a la i (misma escena: parecido ≤ BURST_DIST, y ≤ MOMENT_GAP s)?
    Solo se mira lo que la IA midió (las 4 tomas de antes y las 4 de después): sin medida, no hay gemela.
    (23-dic-2026) Con otra gente (_other_people) no es la misma foto: la de esa familia es la única que hay."""
    a = rows[i]
    for j in range(max(0, i - DUP_BACK), min(len(rows), i + DUP_BACK + 1)):
        if j == i or rows[j].get("error") or rows[j]["foto"] in out:
            continue
        d = _dist(rows, i, j) if j < i else _dist(rows, j, i)
        if d is None or d > BURST_DIST:
            continue
        b = rows[j]
        if "t" in a and "t" in b and abs(float(a["t"]) - float(b["t"])) > MOMENT_GAP:
            continue
        if _other_people(a, b):
            continue
        return True
    for name, d in a.get("xcam", []) or []:             # la misma escena desde la otra cámara
        if float(d) <= BURST_DIST and name not in out:
            return True
    if _dino(a) is not None and a.get("ori"):           # (15-dic-2026) o la misma toma según DINOv2
        for j in range(max(0, i - CLIP_DUP_BACK), min(len(rows), i + CLIP_DUP_BACK + 1)):
            b = rows[j]
            if j == i or b.get("error") or b["foto"] in out or b.get("ori") != a.get("ori"):
                continue
            if "t" in a and "t" in b and abs(float(a["t"]) - float(b["t"])) > CLIP_DUP_GAP:
                continue
            d = dino_dist(a, b)
            if d is not None and d <= DINO_DUP and not _other_people(a, b):
                return True
    elif _emb(a) is not None and a.get("ori"):          # (11-dic-2026) o la misma toma según la huella de CLIP
        for j in range(max(0, i - CLIP_DUP_BACK), min(len(rows), i + CLIP_DUP_BACK + 1)):
            b = rows[j]
            if j == i or b.get("error") or b["foto"] in out or b.get("ori") != a.get("ori"):
                continue
            if "t" in a and "t" in b and abs(float(a["t"]) - float(b["t"])) > CLIP_DUP_GAP:
                continue
            d = clip_dist(a, b)
            if d is not None and d <= CLIP_DUP and not _other_people(a, b):
                return True
    return False


def keep_unique(rows: list[dict], out: dict[str, str]) -> list[str]:
    """29-nov-2026, el usuario: «que ningún momento importante descarte si solo hay una foto de ese momento». Antes,
    una cara movida, oscura o con los ojos cerrados se apartaba si en los 10 s de alrededor quedaba CUALQUIER foto,
    aunque fuera de otra persona u otra pose: esa foto única se perdía. Ahora solo se aparta si queda otra toma casi
    igual (la misma escena); si no, se queda. De dos casi iguales malas sin ninguna buena, se queda la menos mala.
    Las tomas accidentales (negra, blanca, al piso, fallida sin nadie) no son un momento: esas sí se apartan."""
    idx = {r["foto"]: i for i, r in enumerate(rows) if not r.get("error")}
    cands = [idx[k] for k, why in out.items() if k in idx and not why.startswith(NOT_A_MOMENT + ("repetida",))]
    cands.sort(key=lambda i: _first_saved(rows[i], out), reverse=True)
    keep = []
    cur = dict(out)
    for i in cands:
        if not _twin_kept(rows, i, cur):
            keep.append(rows[i]["foto"])
            cur.pop(rows[i]["foto"], None)
    return keep


# Tomas que nunca se rescatan para que «un momento tenga foto»: las accidentales y, desde el 30-nov-2026 (el usuario:
# «verifica que ninguna toma borrosa o desenfocada pase»), las movidas o desenfocadas. Antes, en «30 nov 2026», de 73
# fotos con las caras movidas se quedaron 47 por ser «la única de su momento». Siguen en «Fotos malas» para recuperarlas.
NOT_A_MOMENT = ("toma negra", "toma blanca", "toma al piso", "toma fallida",
                "oscura: las caras casi") + BLUR_WHY      # (7-dic-2026) la oscura de un JPG terminado tampoco se rescata


def moments(rows: list[dict]) -> list[list[int]]:
    """Tomas seguidas del mismo momento (≤ MOMENT_GAP s entre una y la siguiente; sin hora, casi iguales)."""
    groups: list[list[int]] = []
    for i, r in enumerate(rows):
        a = rows[i - 1] if i else None
        if a is not None and groups:
            if "t" in a and "t" in r:
                same = 0 <= float(r["t"]) - float(a["t"]) <= MOMENT_GAP
            else:
                same = r.get("dist_prev") is not None and float(r["dist_prev"]) <= BURST_DIST
            if same:
                groups[-1].append(i)
                continue
        groups.append([i])
    return groups


def _least_bad(r: dict, why: str):
    """Para quedarse con una de un momento donde todas salieron mal: con caras, sin ojos cerrados, la más nítida."""
    fs = [f for f in _main_faces(r) if f.get("px", 0) >= BLUR_FACE_PX]
    nn = [f.get("nitn", -1) for f in fs if f.get("nitn", -1) >= 0]
    gb = r.get("gemma_borrosa")                         # (7-dic-2026) la que Gemma no ve borrosa, antes
    return (bool(_main_faces(r)), "ojos cerrados" not in why, not (gb is not None and float(gb) >= GEMMA_BLUR),
            max(nn) if nn else 0.0, _sharp(r))


def _first_saved(r: dict, out: dict[str, str]):
    """Cuál se salva antes cuando todas salieron mal: la que un motivo nombra («se queda K»: best_of ya comparó a cada persona con
    las otras tomas, también los ojos) y, si no, la menos mala. (23-dic-2026) De tres tomas de 11 personas quedaba la peor."""
    elegidas = {m.group(1) for w in out.values() if w.startswith("repetida") and (m := re.search(r"se queda (.+?) \(", w))}
    return (Path(r["foto"]).stem in elegidas, *_least_bad(r, out[r["foto"]]))


def keep_one_per_moment(rows: list[dict], out: dict[str, str]) -> list[str]:
    """26-nov-2026, el usuario: «nunca me dejes sin ninguna foto de algún momento… si las 4 fotos están malas, aunque sea
    déjame una». Fotos de un momento donde TODAS se apartaban: la menos mala se queda. (Las tomas accidentales —negra,
    blanca, al piso, fallida sin nadie— no son un momento.)"""
    keep = []
    for g in moments(rows):
        names = [rows[i]["foto"] for i in g]
        if any(n not in out for n in names):
            continue
        cands = [i for i in g if not out[rows[i]["foto"]].startswith(NOT_A_MOMENT + ("repetida",))]
        if cands:
            keep.append(rows[max(cands, key=lambda i: _first_saved(rows[i], out))]["foto"])
    return keep


KINDS = (("repetida", "repetida", "repetidas"), ("fallida", "fallida", "fallidas"),
         ("ojos cerrados", "con ojos cerrados", "con ojos cerrados"), ("movida", "movida", "movidas"),
         ("negra", "negra", "negras"), ("blanca", "blanca", "blancas"), ("piso", "al piso o a la pared", "al piso o a la pared"),
         ("oscur", "oscura", "oscuras"), ("quemad", "quemada", "quemadas"))


def kind(why: str) -> str:
    """Tipo de motivo (la clave de KINDS), para el resumen."""
    w = why.lower()
    return next((k for k, *_ in KINDS if k in w), "otra")


def summary(decisions: dict[str, str]) -> str:
    """«8 repetidas · 2 con ojos cerrados · 1 negra»."""
    from collections import Counter
    names = {k: (one, many) for k, one, many in KINDS}
    c = Counter(kind(w) for w in decisions.values())
    return " · ".join(f"{v} {names.get(k, ('otra', 'otras'))[v != 1]}" for k, v in c.most_common())


# ------------------------------------------------------------------------------------------------- apartar
def apply(raw_dir: Path, decisions: dict[str, str], bad_name: str = DIR_NAME) -> int:
    """Mueve las apartadas a «1 Original/Fotos malas» (mismo disco: instantáneo; nunca se borran) y apunta el
    motivo de cada una en «motivos.txt». Devuelve cuántas movió. bad_name: otra carpeta (7-dic-2026: «Descartadas»,
    al analizar una carpeta arrastrada en su sitio)."""
    if not decisions:
        return 0
    dest = Path(raw_dir) / bad_name
    dest.mkdir(exist_ok=True)
    moved = []
    try:
        for name, why in sorted(decisions.items()):
            src = Path(raw_dir) / name
            if not src.is_file():
                continue
            target = dest / name
            if target.exists():
                target = dest / f"{src.stem}_{int(time.time())}{src.suffix}"
            replace_retry(src, target)
            moved.append((target.name, why))
            had = False
            for side in (src.with_suffix(".xmp"), src.with_suffix(".XMP")):     # su .xmp, si lo tenía, la acompaña
                if side.exists():
                    replace_retry(side, dest / side.name)
                    had = True
            if not had and bad_name == DIR_NAME:            # (20-dic-2026, nº 399) el motivo, visible en Bridge/Lightroom
                write_reason_xmp(target, why)                # (en «Descartadas» —la carpeta del usuario, en su sitio— no)
    finally:                                             # (23-dic-2026) también si una no se deja mover: las ya
        if moved:                                        # apartadas se quedaban sin su motivo
            with open(dest / REASONS_FILE, "a", encoding="utf-8") as f:
                if f.tell() == 0:
                    f.write("Fotos que la Selección IA de RawFlow apartó (no se borró ninguna).\n"
                            + ("Para recuperar una: botón «Fotos malas» en RawFlow (o muévela a «Fotos buenas» y pulsa «Seguir»).\n\n"
                               if bad_name == DIR_NAME else
                               "Para recuperar una: devuélvela a la carpeta de arriba (no se vuelve a apartar).\n\n"))
                for n, why in moved:
                    f.write(f"{n}\t{why}\n")
    return len(moved)


XMP_MARK = "rawflow:Apartada"


def write_reason_xmp(photo: Path, why: str) -> bool:
    """(20-dic-2026, MEJORAS-400 nº 399) Junto a una foto RAW apartada (sin .xmp propio), un .xmp con el motivo en la
    descripción y la foto marcada como RECHAZADA (xmp:Rating -1): se ve en Bridge y en Lightroom sin abrir RawFlow.
    Nunca pisa un .xmp que ya exista; los DNG y JPEG llevan sus metadatos dentro: a esos no se les pone."""
    from xml.sax.saxutils import escape
    photo = Path(photo)
    if photo.suffix.lower() in (".dng", ".jpg", ".jpeg", ".tif", ".tiff", ".heic"):
        return False
    side = photo.with_suffix(".xmp")
    if side.exists() or photo.with_suffix(".XMP").exists():
        return False
    txt = ('<x:xmpmeta xmlns:x="adobe:ns:meta/">\n <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
           '  <rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/"'
           ' xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:rawflow="https://rawflow.app/ns/1.0/"'
           f' xmp:Rating="-1" {XMP_MARK}="1">\n'
           f'   <dc:description><rdf:Alt><rdf:li xml:lang="x-default">RawFlow: {escape(why)}</rdf:li></rdf:Alt>'
           '</dc:description>\n  </rdf:Description>\n </rdf:RDF>\n</x:xmpmeta>\n')
    try:
        side.write_text(txt, encoding="utf-8")
        return True
    except OSError:
        return False


def _ours_xmp(side: Path) -> bool:
    try:
        return XMP_MARK in side.read_text(encoding="utf-8", errors="replace")[:4000]
    except OSError:
        return False


def kept_restored(raw_dir: Path, bad_name: str = DIR_NAME) -> set:
    """Fotos que tú sacaste de «Fotos malas» (a «1 Original» o a «Fotos buenas»): no se vuelven a apartar nunca."""
    f = Path(raw_dir) / bad_name / REASONS_FILE
    if not f.exists():
        return set()
    names = {line.split("\t", 1)[0] for line in f.read_text(encoding="utf-8", errors="replace").splitlines() if "\t" in line}
    return {n for n in names if (Path(raw_dir) / n).exists() or (Path(raw_dir) / GOOD_NAME / n).exists()
            or (Path(raw_dir) / DNG_NAME / n).exists()}


def bad_photos(raw_dir: Path, bad_name: str = DIR_NAME, exts=None) -> list[tuple]:
    """[(ruta, motivo)] de las fotos que siguen en «1 Original/Fotos malas», en orden de nombre (el de la toma).
    (7-dic-2026) bad_name/exts: las de «Descartadas» del Modo selección (también JPG)."""
    from . import core
    exts = core.RAW_EXTENSIONS if exts is None else exts
    bad = Path(raw_dir) / bad_name
    if not bad.is_dir():
        return []
    why: dict[str, str] = {}
    f = bad / REASONS_FILE
    if f.exists():
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            if "\t" in line:
                n, w = line.split("\t", 1)
                why[n] = w
    fotos = sorted(q for q in bad.iterdir() if q.is_file() and q.suffix.lower() in exts
                   and not q.name.startswith("."))
    return [(q, why.get(q.name, "")) for q in fotos]


def kept_partner(raw_dir: Path, bad: Path, why: str, bad_name: str = DIR_NAME, exts=None) -> Path | None:
    """(7-dic-2026, «aplica todo», mejora 5) La buena de su momento, para verlas lado a lado: la que el motivo dice que se
    quedó («se queda FOTO 288…», «se quedan A y B»), o si no, la buena de la misma cámara tomada más cerca en el tiempo."""
    from . import core
    exts = core.RAW_EXTENSIONS if exts is None else exts
    raw_dir = Path(raw_dir)
    places = [raw_dir / GOOD_NAME, raw_dir, raw_dir / DNG_NAME] if bad_name == DIR_NAME else [raw_dir]
    good = [q for d in places if d.is_dir() for q in d.iterdir()
            if q.is_file() and q.suffix.lower() in exts and not q.name.startswith(".")]
    if not good:
        return None
    k = (why or "").find("se queda")
    if k >= 0:                                           # el nombre que dice el motivo (el más largo que encaje)
        named = [q for q in good if q.stem and q.stem in why[k:]]
        if named:
            return max(named, key=lambda q: len(q.stem))
        # (23-dic-2026) evento terminado: su DNG ya se llama «<evento> -7.dng»; de qué RAW es lo dice él mismo. Sin él, ninguna:
        # salía la de fecha más cercana, que era siempre la misma, al lado de fotos de otra escena
        de = {Path(core.raw_name_in(q)).stem: q for q in good if core.is_named_dng(q)}
        if de:
            named = [s for s in de if s and s in why[k:]]
            return de[max(named, key=len)] if named else None
    try:
        cam = _camera(bad.stem)
        same = [q for q in good if _camera(Path(core.raw_name_in(q)).stem if core.is_named_dng(q) else q.stem) == cam] or good
        hora = _hora_toma if _is_dxo(bad) else lambda q: q.stat().st_mtime     # (la fecha de un DNG es de cuando se escribió)
        t = hora(bad)
        return min(same, key=lambda q: abs(hora(q) - t))
    except OSError:
        return None


_HORAS: dict[str, float] = {}      # (se pregunta de todos por cada foto que miras en «Fotos malas»)


def _hora_toma(q: Path) -> float:
    from . import core
    k = str(q)
    if k not in _HORAS:
        _HORAS[k] = core._taken(q) or q.stat().st_mtime
    return _HORAS[k]


DNG_NAME = "DNGs"                                    # «1 Original/DNGs» (core.OUTPUT_SUBFOLDER)


def _is_dxo(p: Path) -> bool:
    """¿Es un DNG hecho por DxO? (7-dic-2026: tras borrar los originales, las malas quedan así en «Fotos malas»)"""
    return p.suffix.lower() == ".dng" and "-DxO" in p.stem


def restore(raw_dir: Path, names: list[str], bad_name: str = DIR_NAME) -> int:
    """Devuelve a «Fotos buenas» las fotos elegidas de «Fotos malas» (con su .xmp). Su línea en «motivos.txt» se queda:
    así kept_restored() sabe que tú la recuperaste y nunca se vuelve a apartar. Devuelve cuántas movió.
    (7-dic-2026) bad_name «Descartadas» (Modo selección): vuelven a la carpeta misma, no a «Fotos buenas»."""
    raw_dir = Path(raw_dir)
    bad = raw_dir / bad_name
    good = raw_dir / GOOD_NAME if bad_name == DIR_NAME else raw_dir
    good.mkdir(exist_ok=True)
    n = 0
    done = []
    for name in names:
        src = bad / name
        if not src.is_file():
            continue
        target = good / name
        if _is_dxo(src) and bad_name == DIR_NAME:        # (7-dic-2026) ya sin RAW: su DNG vuelve con los demás DNG
            (raw_dir / DNG_NAME).mkdir(exist_ok=True)
            target = raw_dir / DNG_NAME / name
        if target.exists():                              # (no debería: la misma foto en buenas y en malas)
            continue
        try:
            replace_retry(src, target, 4)
        except PermissionError:                          # (23-dic-2026) abierta en otro programa: se queda en la lista
            continue
        n += 1
        done.append(name)
        for side in (src.with_suffix(".xmp"), src.with_suffix(".XMP")):
            if side.exists():
                if _ours_xmp(side):                      # (nº 399) el que puso RawFlow con el motivo: no viaja
                    side.unlink(missing_ok=True)
                    continue
                replace_retry(side, good / side.name)
    note_corrections(raw_dir, done, bad_name)
    return n


# ------------------------------------------------------------ (4.75) aprender de lo que tú corriges
APARTADAS_FILE = "seleccion_apartadas.jsonl"         # cada foto apartada, con sus medidas (para comparar luego)
CORRECCIONES_FILE = "seleccion_correcciones.jsonl"   # las que tú devolviste: la IA se equivocó con ellas
MAX_BYTES = 20 * 1024 * 1024


IA_SEEN = "ia_seleccion.json"


def ia_missing(log: Callable[[str], None] = lambda m: None) -> list[str]:
    """(5.01) Las IAs locales (CLIP, Gemma) que ESTABAN en este equipo y ya no. El 10-dic-2026 en Windows desaparecieron
    sus modelos (la cache de Hugging Face) y la Selección siguió sin ellas, sin decir nada: ahora se avisa en cada
    selección hasta que vuelvan. Si se quitan a propósito (⚙ › IA local › Quitar, en el Mac), se olvida."""
    from . import clip_win, gemma_win
    now = {"CLIP": bool(clip_win._python() and clip_win._modelo()),
           "Gemma": bool(clip_win._python() and gemma_win._modelo())}   # (sin mirar «Análisis profundo»: eso es elegir)
    f = _data_dir() / IA_SEEN
    try:
        before = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):                       # la primera vez: lo que diga el registro (CLIP o Gemma miraron
        before = {}                                     # fotos aquí → estaban)
        try:
            with open(_data_dir() / "registro.log", "rb") as lf:
                txt = lf.read().decode("utf-8", "replace")
            before = {"CLIP": "Selección IA: CLIP (" in txt, "Gemma": "Selección IA: Gemma (" in txt}
        except OSError:
            pass
    falta =[k for k in ("CLIP", "Gemma") if before.get(k) and not now[k]]
    try:
        f.write_text(json.dumps({k: bool(before.get(k) or now[k]) for k in now}), encoding="utf-8")
    except OSError:
        pass
    if falta:
        import sys
        # (20-dic-2026, auditoría) en Windows decía «vuelven al reinstalar CineCaptions / Tráiler automático»: desde el
        # 11-dic RawFlow solo usa SU IA local (clip_win._snapshot mira solo %LOCALAPPDATA%\RawFlow\modelos)
        donde = ("hay que volver a instalarlas" if sys.platform == "darwin" else
                 "vuelven al reinstalar la IA local de RawFlow (su motor y sus modelos van en %LOCALAPPDATA%\\RawFlow; "
                 "los de CineCaptions o del Tráiler no le sirven)")
        log(f"⚠ Selección IA sin {' ni '.join(falta)}: sus modelos ya no están en este equipo (antes sí). Aparta igual, "
            f"pero se le pueden colar más fotos movidas o desenfocadas; {donde}.")
    return falta


def ia_forget() -> None:
    try:
        (_data_dir() / IA_SEEN).unlink()
    except OSError:
        pass


def _data_dir() -> Path:
    """7-dic-2026 (el usuario: «aplica todo», mejora 4: aprender de tus correcciones). Junto a registro.log; en las
    pruebas, en su carpeta temporal."""
    import sys
    from . import core
    if os.environ.get("RAWFLOW_SIN_APPS") == "1":
        d = core.TEST_DIR
    elif sys.platform == "win32":
        d = Path(os.environ.get("APPDATA") or Path.home()) / "RawFlow"
    else:
        d = Path.home() / "Library/Application Support/RawFlow"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _append(name: str, recs: list[dict]) -> None:
    if not recs:
        return
    f = _data_dir() / name
    try:
        if f.exists() and f.stat().st_size > MAX_BYTES:          # muy grande: se queda la mitad más reciente
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
            f.write_text("\n".join(lines[len(lines) // 2:]) + "\n", encoding="utf-8")
        with open(f, "a", encoding="utf-8") as fh:
            for r in recs:
                fh.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    except OSError:
        pass


def _read(name: str) -> list[dict]:
    f = _data_dir() / name
    out = []
    try:
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        pass
    return out


def remember(raw_dir: Path, rows: list[dict], decisions: dict[str, str]) -> None:
    """Apunta cada foto apartada con su motivo y sus medidas (fuera de la carpeta de fotos: junto a registro.log)."""
    by = {r.get("foto"): r for r in rows}
    t = time.strftime("%Y-%m-%d %H:%M")
    def fila(n):                                         # sin la huella de CLIP (2 KB por foto) ni lo interno («_…»)
        q = {k: v for k, v in (by.get(n) or {}).items() if not k.startswith("_") and k not in ("clip_emb", "dino_emb")}
        if q.get("caras"):                               # (23-dic-2026: ni la huella de las caras pequeñas, solo para comparar)
            q["caras"] = [{k: v for k, v in f.items() if k != "idc"} for f in q["caras"]]
        return q
    _append(APARTADAS_FILE, [{"t": t, "carpeta": str(raw_dir), "foto": n, "motivo": why, "fila": fila(n)}
                             for n, why in decisions.items()])


# 7-dic-2026 («Por todo», mejora 2): al revisar, lo que dice la IA que mira la foto entera, y primero las dudosas
GEMMA_LABELS = ("buena", "movida", "con ojos cerrados", "sin intención (piso, pared)", "oscura o quemada",
                "mal encuadrada", "mal momento")
GEMMA_DOUBT = 0.5   # apartada por un defecto, pero Gemma la ve «buena para entregar» con 0,5 o más: mírala primero. En
#                     873 fotos ENTREGADAS, 15 de las 25 apartadas por defecto salen así (en 596 de una boda, 10 de 45)


def _same_dir(a, b) -> bool:
    return os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b)))


def ai_rows(raw_dir: Path) -> dict[str, dict]:
    """{foto: medidas} de las apartadas de esa carpeta (lo último que se apuntó de cada una, ver remember())."""
    out: dict[str, dict] = {}
    for r in _read(APARTADAS_FILE):
        if r.get("foto") and _same_dir(r.get("carpeta", ""), raw_dir):
            out[r["foto"]] = r.get("fila") or {}
    return out


def ai_view(row: dict | None, why: str) -> tuple[str, float]:
    """(texto, duda) de una apartada: lo que Gemma ve en ella (en el Mac o sin Gemma: «», 0). Para ordenar, la duda:
    su «buena para entregar» si se apartó por un defecto y es ≥ GEMMA_DOUBT; 0,1 si Gemma no ve ese defecto; 0 si lo
    confirma. En las repetidas, nada: ahí ya se sabe que es buena (sobra porque otra igual se queda)."""
    p = (row or {}).get("gemma")
    if not isinstance(p, list) or len(p) < len(GEMMA_LABELS):
        return "", 0.0
    k = kind(why)
    if k == "repetida":
        return "", 0.0
    pct = lambda j: f"{float(p[j]) * 100:.0f} %"  # noqa: E731
    if float(p[0]) >= GEMMA_DOUBT:
        return f"¿Dudosa? Gemma: {pct(0)} buena", float(p[0])
    letter = {"movida": 1, "ojos cerrados": 2, "piso": 3, "oscur": 4, "quemad": 4, "negra": 4, "blanca": 4}.get(k)
    if letter is None:                                   # fallida u otra: lo que más ve
        j = max(range(len(GEMMA_LABELS)), key=lambda j: float(p[j]))
        return f"Gemma: {pct(j)} {GEMMA_LABELS[j]}", 0.0
    if float(p[letter]) >= 0.5:
        return f"Gemma: {pct(letter)} {GEMMA_LABELS[letter]}", 0.0
    return "Gemma no lo confirma", 0.1


def note_corrections(raw_dir: Path, names, bad_name: str = DIR_NAME) -> int:
    """Las que tú sacaste de lo apartado (con «Recuperar» o a mano): se apuntan, una vez cada una, con el motivo y las
    medidas que tenían. Devuelve cuántas son nuevas."""
    names = set(names)
    if not names:
        return 0
    carpeta = str(raw_dir)
    ya = {r.get("foto") for r in _read(CORRECCIONES_FILE) if r.get("carpeta") == carpeta}
    nuevas = names - ya
    if not nuevas:
        return 0
    last = {r.get("foto"): r for r in _read(APARTADAS_FILE) if r.get("carpeta") == carpeta and r.get("foto") in nuevas}
    why: dict[str, str] = {}                             # (si no hay medidas guardadas: el motivo de «motivos.txt»)
    try:
        for line in (Path(raw_dir) / bad_name / REASONS_FILE).read_text(encoding="utf-8", errors="replace").splitlines():
            if "\t" in line:
                a, b = line.split("\t", 1)
                why[a] = b
    except OSError:
        pass
    t = time.strftime("%Y-%m-%d %H:%M")
    _append(CORRECCIONES_FILE, [{"t": t, "carpeta": carpeta, "foto": n,
                                 "motivo": (last.get(n) or {}).get("motivo") or why.get(n, ""),
                                 "fila": (last.get(n) or {}).get("fila", {})} for n in sorted(nuevas)])
    return len(nuevas)


def corrections_summary() -> dict[str, int]:
    """{tipo de motivo: cuántas te ha hecho recuperar la IA}: dónde se equivoca más (para afinar sus umbrales)."""
    from collections import Counter
    return dict(Counter(kind(r.get("motivo", "")) or "otras" for r in _read(CORRECCIONES_FILE)))


def rule_report(carpeta=None) -> list[tuple[str, int, int]]:
    """(20-dic-2026, MEJORAS-400 nº 387) Por regla (tipo de motivo): [(regla, apartadas, recuperadas por ti)], de un
    evento (`carpeta`, su «1 Original») o de todos. Una foto apartada dos veces (reanálisis) cuenta una vez; una
    recuperada cuenta en la regla por la que se apartó. Ordenado por apartadas."""
    from collections import Counter
    same = (lambda r: True) if carpeta is None else (lambda r: _same_dir(r.get("carpeta", ""), carpeta))
    last: dict[tuple, str] = {}
    for r in _read(APARTADAS_FILE):
        if r.get("foto") and same(r):
            last[(os.path.normcase(str(r.get("carpeta", ""))), r["foto"])] = kind(r.get("motivo", ""))
    ap = Counter(last.values())
    rec: Counter = Counter()
    seen = set()
    for r in _read(CORRECCIONES_FILE):
        if not (r.get("foto") and same(r)):
            continue
        k = (os.path.normcase(str(r.get("carpeta", ""))), r["foto"])
        if k in seen:
            continue
        seen.add(k)
        rec[last.get(k) or kind(r.get("motivo", ""))] += 1
    rules = set(ap) | set(rec)
    return sorted(((k, ap.get(k, 0), rec.get(k, 0)) for k in rules), key=lambda t: (-t[1], -t[2], t[0]))


def rule_report_text(carpeta=None) -> str:
    """«repetida 412 apartadas, 3 recuperadas (0.7 %) · movida 120, 14 (11.7 %) · …» (nº 387)."""
    out = []
    for k, a, r in rule_report(carpeta):
        pct = f" ({r / a * 100:.1f} %)" if a else ""
        out.append(f"{k}: {a} apartada{'s' if a != 1 else ''}, {r} recuperada{'s' if r != 1 else ''}{pct}")
    return " · ".join(out)


def move_rest_to_good(raw_dir: Path) -> int:
    """Las fotos que quedan sueltas en «1 Original» (las buenas) → «1 Original/Fotos buenas» (con su .xmp, si tenían).
    Mismo disco: instantáneo. Devuelve cuántas movió. (Las que un evento terminado ya entregó, y sus DNG, se quedan donde están)"""
    from . import core
    raw_dir = Path(raw_dir)
    hechas = core.delivered(raw_dir.parent) if raw_dir.name == core.RAW_SUBFOLDER else set()
    fotos = [q for q in raw_dir.iterdir() if q.is_file() and q.suffix.lower() in core.RAW_EXTENSIONS
             and not q.name.startswith(".") and q.stem.lower() not in hechas
             and not (raw_dir.name == core.RAW_SUBFOLDER and core.is_named_dng(q))] if raw_dir.is_dir() else []
    if not fotos:
        return 0
    good = raw_dir / GOOD_NAME
    good.mkdir(exist_ok=True)
    n = 0
    for q in fotos:
        target = good / q.name
        if target.exists() and core._same_content(str(q), target):      # (23-dic-2026) la misma foto otra vez, igual byte a byte
            q.unlink()                                                 # (copiaste sus RAW de nuevo): salía dos veces
            continue
        if target.exists():
            target = good / f"{q.stem}_{int(time.time())}{q.suffix}"
        replace_retry(q, target)
        n += 1
        for side in (q.with_suffix(".xmp"), q.with_suffix(".XMP")):
            if side.exists():
                replace_retry(side, good / side.name)
    return n


def _camera(stem: str) -> str:
    """Prefijo del nombre (EDN_, OSZ_, _DSC, IMG_…): con dos cámaras en el mismo evento, cada una con sus tomas seguidas
    (las repetidas siempre son de la misma cámara)."""
    i = 0
    while i < len(stem) and not stem[i].isdigit():
        i += 1
    return stem[:i].upper()


def run(raw_dir: Path, rfui: str, done_stems: set, log: Callable[[str], None] = lambda m: None,
        should_stop: Callable[[], bool] = lambda: False,
        progress: Callable[[float], None] = lambda f: None, bad_name: str = DIR_NAME,
        only: set | None = None, exts=None) -> dict[str, str]:
    """Selección IA de las fotos de «1 Original» que aún no tienen DNG (las recuperadas a mano nunca se vuelven a
    apartar): las analiza en el orden de la toma, decide y aparta. Devuelve {foto: motivo} de las apartadas.
    rfui: el ayudante del Mac; vacío o None = el motor de Windows (seleccion_win).
    (7-dic-2026) bad_name: carpeta donde van las apartadas; only: solo estas fotos (nombres) de la carpeta;
    exts: extensiones que se miran (Modo selección: también JPG). Por defecto, los RAW."""
    from . import core
    raw_dir = Path(raw_dir)
    try:                                                 # (5.01) CLIP o Gemma desaparecidos: que se sepa
        ia_missing(log)
    except Exception:  # noqa: BLE001
        pass
    keep = kept_restored(raw_dir, bad_name)
    try:                                                 # (4.75) las que devolviste a mano: aprender de ellas
        n_new = note_corrections(raw_dir, keep, bad_name)
        if n_new:
            log(f"Selección IA: recuperaste {n_new} foto{'s' if n_new != 1 else ''} que había apartado: queda "
                "anotado para afinarla")
            rep = rule_report_text(raw_dir)              # (20-dic-2026, nº 387) qué regla se equivocó en ESTE evento
            if rep:
                log(f"   Selección IA por regla en este evento: {rep}")
    except Exception:  # noqa: BLE001
        pass
    exts = core.RAW_EXTENSIONS if exts is None else exts
    fotos = [q for q in raw_dir.iterdir() if q.is_file() and q.suffix.lower() in exts
             and not q.name.startswith(".") and q.stem.lower() not in done_stems and q.name not in keep
             and (only is None or q.name in only)]
    if not fotos:
        return {}
    win = None
    if not rfui:
        from . import seleccion_win as win
    when = {}
    for q in fotos:                                      # orden de la toma, cámara por cámara: con la hora de la cámara
        t = win.shot_time(str(q)) if win is not None else None      # (14-dic-2026; la del archivo, si no la trae)
        when[q] = t if t is not None else q.stat().st_mtime
    fotos.sort(key=lambda q: (_camera(q.stem), when[q], q.name))
    rows = (analyze([str(q) for q in fotos], rfui, log, should_stop, progress) if rfui
            else win.analyze([str(q) for q in fotos], log, should_stop, progress))
    try:                                                 # sin esto, más prudente: si no se ve a alguien, se quedan las dos
        req = rescue_requests(rows)
        if req and not should_stop():
            by_name = {q.name: q for q in fotos}
            n = (rescue(rows, req, lambda name: by_name[name], rfui) if rfui
                 else win.rescue(rows, req, lambda name: by_name[name]))
            log(f"Selección IA: {n} caras que no se vieron a la primera, encontradas en {len(req)} tomas")
    except Exception:  # noqa: BLE001
        pass
    decisions = {k: v for k, v in decide(rows).items() if k not in keep}
    if should_stop():                                    # cancelado al final del análisis: no se mueve nada
        raise RuntimeError("Cancelado.")
    apply(raw_dir, decisions, bad_name)
    try:
        remember(raw_dir, rows, decisions)
    except Exception:  # noqa: BLE001  (nunca para la selección)
        pass
    return decisions


if __name__ == "__main__":       # calibrar: python -m rawflow.seleccion analisis.jsonl [carpeta de los RAW, para rescatar caras]
    import sys
    rows = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8") if line.startswith("{")]
    if len(sys.argv) > 2:
        rq = rescue_requests(rows)
        n = rescue(rows, rq, lambda name: Path(sys.argv[2]) / name, str(Path(__file__).resolve().parent.parent / "build" / "rfui"))
        print(f"rescatadas {n} caras en {len(rq)} tomas · ocultas {sum(len(r.get('ocultas', [])) for r in rows)}")
    d = decide(rows)
    print(f"{len(d)} de {len(rows)} apartadas: {summary(d)}")
    for k, v in sorted(d.items()):
        print(f"  {k}\t{v}")
