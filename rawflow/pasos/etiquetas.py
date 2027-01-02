"""Etiquetas en las fotos finales (17-dic-2026, el usuario: «sigue puliendo los análisis y metadatos y clasificación,
todo más detallado» → «Etiquetas en las fotos»).

Al terminar el evento, RawFlow escribe en cada JPEG final palabras clave para buscar y filtrar en Lightroom, Bridge o
el Explorador de Windows (columna «Etiquetas»):
  · el momento: Preparativos, Detalles, Ceremonia, Retratos, Familia y grupos, Recepción, Baile, Felicitaciones,
    Brindis y pastel, Sesión exterior (CLIP L/14 en la IA local, etiquetas_run.py). Solo si está bastante seguro
    (MOMENTO_MIN): mejor sin momento que con uno equivocado;
  · Horizontal o Vertical, y el tipo de evento (Boda, XV años) si lo dice el nombre de la carpeta.
Van en XMP: dc:subject (las palabras) y lr:hierarchicalSubject («RawFlow|Momento|Baile»…, en Lightroom salen agrupadas).

Se escriben EN SU SITIO sin cambiar el tamaño del archivo ni su fecha: el bloque XMP de las finales (ExifTool, de
JPEGmini) trae relleno de espacios y las etiquetas lo ocupan. Así JPEGmini no las ve «cambiadas» (compara el tamaño,
jpegmini_win.pending) y la revisión final (fechas, marca de Imagen) sigue igual. Si no cabe, el bloque crece y se
apunta el tamaño nuevo en la marca de JPEGmini. Volver a etiquetar cambia las de RawFlow y deja las que puso otro.
Sin la IA local: orientación y evento (sin momento). Nada de esto para el evento si falla.

Probado y descartado (17-dic-2026, mismas 423 fotos, a ojo): cuántas personas. Con las caras (YuNet) 63 fotos salían
«sin personas» y casi todas tenían gente (de espaldas, de perfil, besándose, en plano abierto); con CLIP («una persona /
dos / un grupo») mezclaba parejas, grupos y personas solas. Los grupos ya salen en el momento «Familia y grupos».
"""
from __future__ import annotations
from rawflow import RAIZ as _PKG    # (la carpeta del paquete; RAIZ, abajo, es la raíz de las etiquetas)

import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from collections.abc import Callable, Sequence

MOMENTO_MIN = 0.5            # medido con «Boda - 12 dic 2026» (etiquetas_run.py): por debajo se mezclan los momentos
SCRIPT = "etiquetas_run.py"
XMP_ID = b"http://ns.adobe.com/xap/1.0/\x00"
RAIZ = "RawFlow"
NS_RF = "http://rawflow.app/etiquetas/1.0/"


# ---------------------------------------------------------------------------------------------------- qué etiquetas
def evento_tag(carpeta: str) -> str | None:
    n = (carpeta or "").strip().lower()
    if n.startswith("boda"):
        return "Boda"
    if n.startswith("xv") or n.startswith("quince"):
        return "XV años"
    return None


def tags_for(momento_p: Sequence[float] | None, momentos: Sequence[str], vertical: bool | None,
             evento: str | None) -> dict[str, str]:
    """{grupo: valor} de una foto: Evento, Momento, Orientación (los que se sepan)."""
    out: dict[str, str] = {}
    if evento:
        out["Evento"] = evento
    if momento_p:
        j = max(range(len(momento_p)), key=lambda k: momento_p[k])
        if momento_p[j] >= MOMENTO_MIN:
            out["Momento"] = momentos[j]
    if vertical is not None:
        out["Orientación"] = "Vertical" if vertical else "Horizontal"
    return out


# ---------------------------------------------------------------------------------------------------- XMP
def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("'", "&apos;").replace('"', "&quot;")


def _unesc(s: str) -> str:
    return (s.replace("&lt;", "<").replace("&gt;", ">").replace("&apos;", "'").replace("&quot;", '"')
            .replace("&amp;", "&"))


_OURS = re.compile(r"[ \t]*<rdf:Description\b[^>]*xmlns:rawflow=[^>]*>.*?</rdf:Description>[ \t]*\r?\n?", re.S)


def _bag_items(xmp: str, prop: str) -> list[str] | None:
    m = re.search(rf"<{prop}>\s*<rdf:Bag>(.*?)</rdf:Bag>\s*</{prop}>", xmp, re.S)
    if not m:
        return None
    return [_unesc(x) for x in re.findall(r"<rdf:li>(.*?)</rdf:li>", m.group(1), re.S)]


def _set_bag(xmp: str, prop: str, items: list[str]) -> str:
    li = "".join(f"<rdf:li>{_esc(v)}</rdf:li>" for v in items)
    return re.sub(rf"<{prop}>\s*<rdf:Bag>.*?</rdf:Bag>\s*</{prop}>", lambda _m: f"<{prop}><rdf:Bag>{li}</rdf:Bag></{prop}>",
                  xmp, count=1, flags=re.S)


def merge_xmp(xmp: str, tags: dict[str, str]) -> str:
    """El paquete XMP con las etiquetas de RawFlow (quita las que puso antes; las de otros se quedan)."""
    # las que puso RawFlow antes (en su bloque o sumadas a las de otro): por su «RawFlow|…» de lr:hierarchicalSubject
    nuestras_antes = {h.split("|")[-1] for blq in [xmp] + [m.group(0) for m in _OURS.finditer(xmp)]
                      for h in (_bag_items(blq, "lr:hierarchicalSubject") or []) if h.startswith(RAIZ + "|")}
    xmp = _OURS.sub("", xmp)
    hier = [f"{RAIZ}|{g}|{v}" for g, v in tags.items()]
    words = list(dict.fromkeys(tags.values()))
    viejas_h = _bag_items(xmp, "lr:hierarchicalSubject")
    viejas_s = _bag_items(xmp, "dc:subject")
    bloque_dc = bloque_lr = ""
    if viejas_s is not None:                     # ya hay palabras clave de otro (Lightroom…): se suman a las suyas
        xmp = _set_bag(xmp, "dc:subject", list(dict.fromkeys(
            [v for v in viejas_s if v not in nuestras_antes] + words)))
    else:
        bloque_dc = "<dc:subject><rdf:Bag>" + "".join(f"<rdf:li>{_esc(v)}</rdf:li>" for v in words) + "</rdf:Bag></dc:subject>"
    if viejas_h is not None:
        xmp = _set_bag(xmp, "lr:hierarchicalSubject",
                       [h for h in viejas_h if not h.startswith(RAIZ + "|")] + hier)
    else:
        bloque_lr = ("<lr:hierarchicalSubject><rdf:Bag>" + "".join(f"<rdf:li>{_esc(v)}</rdf:li>" for v in hier)
                     + "</rdf:Bag></lr:hierarchicalSubject>")
    bloque = (f"<rdf:Description rdf:about='' xmlns:rawflow='{NS_RF}' xmlns:dc='http://purl.org/dc/elements/1.1/' "
              f"xmlns:lr='http://ns.adobe.com/lightroom/1.0/'>{bloque_dc}{bloque_lr}</rdf:Description>\n")
    i = xmp.rfind("</rdf:RDF>")
    if i < 0:
        raise ValueError("XMP sin rdf:RDF")
    return xmp[:i] + bloque + xmp[i:]


def nuevo_xmp(tags: dict[str, str]) -> str:
    base = ("<?xpacket begin='﻿' id='W5M0MpCehiHzreSzNTczkc9d'?>\n<x:xmpmeta xmlns:x='adobe:ns:meta/'>\n"
            "<rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'>\n</rdf:RDF>\n</x:xmpmeta>\n")
    return merge_xmp(base, tags) + " " * 2000 + "\n<?xpacket end='w'?>"


def _fit(xmp: str, size: int) -> str | None:
    """El paquete con el relleno ajustado para que mida `size` bytes (None si no cabe)."""
    m = re.search(r"(\s*)(<\?xpacket end=['\"][wr]['\"]\?>\s*)$", xmp)
    if not m:
        return None
    cuerpo, fin = xmp[:m.start(1)], m.group(2)
    falta = size - len((cuerpo + "\n" + fin).encode("utf-8"))
    if falta < 0:
        return None
    relleno = "\n" + "".join((" " * 99 + "\n") for _ in range(falta // 100)) + " " * (falta % 100)
    out = cuerpo + relleno + fin
    return out if len(out.encode("utf-8")) == size else None


def _segments(d: bytes):
    """(inicio, marcador, largo) de los segmentos de cabecera de un JPEG, hasta el de los datos (SOS)."""
    if d[:2] != b"\xff\xd8":
        raise ValueError("no es JPEG")
    i = 2
    while i + 4 <= len(d):
        if d[i] != 0xFF:
            raise ValueError("JPEG raro")
        m = d[i + 1]
        if m == 0xFF:
            i += 1
            continue
        if 0xD0 <= m <= 0xD7 or m == 0x01:
            i += 2
            continue
        ln = struct.unpack(">H", d[i + 2:i + 4])[0]
        yield i, m, ln
        if m == 0xDA:
            return
        i += 2 + ln


TAG_THREADS = 4             # (nº 244) fotos que se etiquetan a la vez


def write_tags(path: Path, tags: dict[str, str]) -> int:
    """Escribe las etiquetas en el JPEG. Devuelve el cambio de tamaño en bytes (0: en su sitio). La fecha del
    archivo no cambia. Lanza ValueError/OSError si no se puede (el JPEG se queda como estaba)."""
    path = Path(path)
    d = path.read_bytes()
    st = path.stat()
    seg = None
    pos_ins = 2
    for i, m, ln in _segments(d):
        if m == 0xE1 and d[i + 4:i + 4 + len(XMP_ID)] == XMP_ID:
            seg = (i, ln)
            break
        if m in (0xE0, 0xE1) or 0xE2 <= m <= 0xEF:
            pos_ins = i + 2 + ln                  # el XMP nuevo va tras APP0/EXIF (antes de las tablas)
    if seg:
        i, ln = seg
        viejo = d[i + 4 + len(XMP_ID):i + 2 + ln]
        xmp = merge_xmp(viejo.decode("utf-8"), tags)
        nuevo = _fit(xmp, len(viejo))
        if nuevo is None:                         # no cabe: crece (con algo de relleno para la próxima vez)
            nuevo = _fit(xmp, len(xmp.encode("utf-8")) + 1024) or xmp
        cuerpo = XMP_ID + nuevo.encode("utf-8")
        ini, fin = i, i + 2 + ln
    else:
        cuerpo = XMP_ID + nuevo_xmp(tags).encode("utf-8")
        ini = fin = pos_ins
    if len(cuerpo) + 2 > 0xFFFF:
        raise ValueError("el XMP no cabe en un bloque del JPEG")
    out = d[:ini] + b"\xff\xe1" + struct.pack(">H", len(cuerpo) + 2) + cuerpo + d[fin:]
    tmp = path.with_name("." + path.name + ".rawflow-tmp")
    try:
        tmp.write_bytes(out)
        os.utime(tmp, ns=(st.st_atime_ns, st.st_mtime_ns))
        # (20-dic-2026, auditoría) en Windows, un antivirus o la vista previa del Explorador abren la foto un instante
        # y el cambio falla (PermissionError): se reintenta un poco. Y si no se puede, el temporal NO se queda en
        # «Fotos finales» (antes quedaba un «.N.jpg.rawflow-tmp» del tamaño de la foto en la carpeta que se entrega)
        for vez in range(4):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if vez == 3:
                    raise
                time.sleep(0.25 * (vez + 1))
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    return len(out) - len(d)


def read_tags(path: Path) -> dict[str, str]:
    """Las etiquetas de RawFlow que lleva un JPEG ({grupo: valor})."""
    d = Path(path).read_bytes()
    for i, m, ln in _segments(d):
        if m == 0xE1 and d[i + 4:i + 4 + len(XMP_ID)] == XMP_ID:
            x = d[i + 4 + len(XMP_ID):i + 2 + ln].decode("utf-8", "replace")
            out = {}
            for h in _bag_items(x, "lr:hierarchicalSubject") or []:
                p = h.split("|")
                if len(p) == 3 and p[0] == RAIZ:
                    out[p[1]] = p[2]
            return out
    return {}


def _fix_mark(folder: Path, cambios: dict[str, int]) -> None:
    """Si un JPEG creció, su tamaño nuevo en la marca de JPEGmini (si no, lo daría por «pendiente»)."""
    if not cambios:
        return
    try:
        from rawflow import jpegmini_win as jm
        mp = jm._mark_path(folder)
        mark = json.loads(mp.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return
    toco = False
    for name, delta in cambios.items():
        v = mark.get(name)
        if isinstance(v, list) and v:
            v[0] = int(v[0]) + delta
            toco = True
    if toco:
        try:
            mp.write_text(json.dumps(mark, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass


# ---------------------------------------------------------------------------------------------------- medir
def vertical(path: Path) -> bool | None:
    """¿Foto vertical? Del tamaño que dice el JPEG (SOF), sin abrir la imagen; None si no se sabe. (20-dic-2026) Con
    la orientación del EXIF: una foto guardada «tumbada» con Orientation 5-8 se VE al revés de sus píxeles. Si el
    programa que la exportó ya la giró (Orientation 1 o sin ella), sale lo mismo que antes."""
    try:
        with open(path, "rb") as fh:
            d = fh.read(256 * 1024)
        t = _sof(d)
        return (t[1] > t[0]) != (_orient(d) in (5, 6, 7, 8)) if t else None
    except (OSError, ValueError, struct.error):
        return None


def _sof(d: bytes) -> tuple[int, int] | None:
    for i, m, _ln in _segments(d):
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", d[i + 5:i + 9])
            return w, h
    return None


def medidas(path: Path) -> tuple[int, int] | None:
    """(ancho, alto) en píxeles que dice el JPEG, sin abrir la imagen; None si no se sabe."""
    try:
        with open(path, "rb") as fh:
            return _sof(fh.read(256 * 1024))
    except (OSError, ValueError, struct.error):
        return None


def _orient(d: bytes) -> int:
    """La orientación EXIF del JPEG (1 si no la trae o no se puede leer), con el mismo lector que la Selección."""
    try:
        from rawflow import seleccion_win as sw
        t = sw._jpeg_exif(d)
        return int((t or {}).get("orient") or 1)
    except Exception:  # noqa: BLE001
        return 1


# (21-dic-2026) Por qué no hubo momentos en la última llamada, para el registro: «tipo» = "sin" (la IA no está o
# está apagada: normal), "raro" (debería estar y no se pudo preparar) o "fallo" (arrancó y falló).
WHY: dict[str, str] = {"tipo": "", "motivo": ""}


def _why(tipo: str, motivo: str) -> None:
    WHY["tipo"], WHY["motivo"] = tipo, " ".join(str(motivo).split())[:180]


def _err_tail(f: Path) -> str:
    """La última línea con texto de lo que el proceso escribió al fallar (su error de Python), o ""."""
    try:
        lines = [x.strip() for x in f.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
        return lines[-1] if lines else ""
    except OSError:
        return ""


def _clip_paths():
    """(python de la IA local, carpeta de CLIP, script) o None (el motivo queda en WHY)."""
    _why("", "")
    if os.environ.get("RAWFLOW_ETIQUETAS_IA") == "0":
        _why("sin", "apagada")
        return None
    try:
        from rawflow import clip_win
        py, mod = clip_win._python(), clip_win._modelo()
        script = _PKG / SCRIPT
        if not script.is_file() and sys.platform == "darwin":
            from rawflow import ia_mac
            script = ia_mac.script(SCRIPT)
    except Exception as e:  # noqa: BLE001
        # (21-dic-2026) antes se callaba: así se escondió «"RawFlow" / "etiquetas_run.py"» tras la reorganización
        _why("raro", f"{type(e).__name__}: {e}")
        return None
    if not py:
        _why("sin", "no está instalada")
    elif not mod:
        _why("sin", "falta su modelo CLIP")
    elif not script or not Path(script).is_file():
        _why("raro", f"falta {SCRIPT}")
    else:
        return (py, mod, script)
    return None


def momentos(fotos: list[Path], should_stop: Callable[[], bool] = lambda: False):
    """(nombres de los momentos, [probabilidades por foto o None], [«pareja» por foto o None], [«lugar» por foto o None]) con la IA
    local, o None si no se pudo. «pareja»: cuánto más parece la foto de novia y novio que de quinceañera (ver etiquetas_run.py).
    «lugar»: en qué sitio del evento está (casa, iglesia, salón…; ver partes.py)."""
    paths = _clip_paths()
    if not paths or not fotos:
        return None
    py, mod, script = paths
    tmp = Path(tempfile.mkdtemp(prefix="rawflow-etiquetas-"))
    errf = None
    try:
        ent, sal = tmp / "fotos.txt", tmp / "momentos.json"
        errf = open(tmp / "error.txt", "wb")       # (21-dic-2026) su error, para el registro (antes se tiraba)
        ent.write_text("\n".join(str(p) for p in fotos) + "\n", encoding="utf-8")
        # (31-dic-2026, evento real con el Tráiler trabajando a la vez) Con prioridad baja, lo que tarda 6 s tardó 173, a 7 del límite: sin etiquetas. Es lo último del
        # evento y ya no compite con ningún paso: prioridad normal, y más margen
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        from rawflow import carpeta
        env = dict(carpeta.entorno(), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", PYTHONIOENCODING="utf-8")
        pesos = _PKG / "modelos" / "lugar_clip.json"      # (un ayudante de una versión de antes, en el Mac, no conoce «--lugar» y fallaba todo)
        fuente = Path(script).read_text(encoding="utf-8", errors="replace")
        con_lugar = pesos.is_file() and "--lugar" in fuente
        from rawflow import clip_win
        tx = clip_win.textos("textos_etiquetas.npz") if "--textos" in fuente else None    # (24-dic-2026)
        p = subprocess.Popen([py, "-u", str(script), "--modelo", mod, "--entrada", str(ent), "--salida", str(sal)]
                             + (["--lugar", str(pesos)] if con_lugar else []) + (["--textos", tx] if tx else [])
                             + (["--cpu"] if os.environ.get("RAWFLOW_IA_CPU") == "1" else []),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=errf, env=env,
                             creationflags=flags)
        lim = 420 + 0.5 * len(fotos)
        fin = time.monotonic() + lim
        while p.poll() is None:
            if should_stop() or time.monotonic() > fin:
                if not should_stop():
                    _why("fallo", f"se pasó de {lim / 60:.0f} min")
                p.kill()
                try:                                # (que suelte sus archivos antes de borrar la carpeta temporal)
                    p.wait(10)
                except Exception:  # noqa: BLE001
                    pass
                return None
            time.sleep(0.2)
        if p.returncode != 0 or not sal.is_file():
            errf.close()
            _why("fallo", _err_tail(tmp / "error.txt") or f"salió con el código {p.returncode}")
            return None
        r = json.loads(sal.read_text(encoding="utf-8"))
        if len(r.get("p", [])) != len(fotos):
            _why("fallo", f"devolvió {len(r.get('p', []))} de {len(fotos)} fotos")
            return None
        return r["momentos"], r["p"], r.get("pareja") or [None] * len(fotos), r.get("lugar") or [None] * len(fotos)
    except Exception as e:  # noqa: BLE001
        _why("fallo", f"{type(e).__name__}: {e}")
        return None
    finally:
        import shutil
        if errf is not None:
            errf.close()
        shutil.rmtree(tmp, ignore_errors=True)


PAREJA_DIF = 2.0     # una foto «es de pareja» si la frase de novios gana a la de quinceañera por más de esto
PAREJA_BODA = 0.30   # medido (17-dic-2026): XV 13-dic 24 % (322 finales); bodas 57 % y 72 % (todas), 52-53 % (120 al azar)
PAREJA_XV = 0.45     # un «XV años» con más que esto también avisa (entre el XV y las bodas medidas)
PAREJA_MIN = 40      # con menos fotos no se dice nada


def tipo_aviso(ev: str | None, pareja: Sequence[float | None] | None) -> str:
    """(17-dic-2026, «tipo de evento») ¿Las fotos finales cuadran con el tipo del nombre de la carpeta? El aviso al
    meter la memoria (tipo_evento.py: vestido blanco) dio «Boda» 10 de 10 veces con el XV del 13-dic (vestido
    marfil). Solo AVISA: con un único XV medido no se cambia nada sola. '' si cuadra o no se sabe."""
    v = [x for x in (pareja or []) if x is not None]
    if ev not in ("Boda", "XV años") or len(v) < PAREJA_MIN:
        return ""
    r = sum(x > PAREJA_DIF for x in v) / len(v)
    if ev == "Boda" and r < PAREJA_BODA:
        return (f"   ⚠ Tipo de evento: la carpeta dice «Boda», pero en las fotos casi no hay novia con novio "
                f"({r:.0%} de las fotos; en las bodas medidas, más del 50 %). ¿Es un XV años? Las etiquetas dicen «Boda».")
    if ev == "XV años" and r > PAREJA_XV:
        return (f"   ⚠ Tipo de evento: la carpeta dice «XV años», pero muchas fotos parecen de novia con novio "
                f"({r:.0%}; en el XV medido, 24 %). ¿Es una boda? Las etiquetas dicen «XV años».")
    return ""


# ------------------------------------------------------------------------------------------- en orden de hora
# (17-dic-2026, «sigue puliendo más») Los momentos van en bloques: ordenadas por la hora de la toma, una foto suelta de
# «Baile» entre 40 de «Felicitaciones» casi siempre es un abrazo. Se sigue el evento como una cadena (adelante-atrás,
# un modelo oculto de Markov): cada foto mira lo que dice la IA de ella (suavizado: ^BETA) y la probabilidad de que el
# momento cambie, mayor cuanto más tiempo pasa entre dos fotos. Por cámara (dos cámaras con la hora distinta no se
# mezclan). Medido a mano, foto por foto en orden de hora:
#   Boda 12-dic (423): bien 57 % → 86 % de todas las fotos (con etiqueta 77 % → 100 %; acierto 74 % → 86 %)
#   XV 13-dic (322, no se usó para ajustar): bien 47 % → 69 % (con etiqueta 76 % → 98 %; acierto 62 % → 71 %)
# Promediar con las vecinas (otra forma probada): 72 % y 59 %. Los ajustes casi no cambian el resultado (τ 1-10 min).
SEQ_TAU = 3.0        # minutos
SEQ_EPS = 0.05       # probabilidad de cambiar de momento entre dos fotos seguidas
SEQ_BETA = 0.5
SEQ_SUELO = 0.02
SUELTOS = ("Detalles",)   # no dependen de la hora (anillos, zapatos…): si la IA está segura (≥ MOMENTO_MIN), se quedan


def en_orden(fotos: Sequence[Path], probs: Sequence[Sequence[float] | None],
             nombres: Sequence[str] = ()) -> list[list[float] | None]:
    """Las probabilidades de cada foto, corregidas con las de antes y después (misma cámara, por hora). Las fotos sin
    hora o sin IA se quedan como estaban; también las de un momento SUELTOS si la IA está segura."""
    import numpy as np
    from rawflow import seleccion_win as sw
    out: list[list[float] | None] = [list(p) if p else None for p in probs]
    grupos: dict[str, list[tuple]] = {}
    for i, (f, p) in enumerate(zip(fotos, probs)):
        if not p:
            continue
        t, cam = sw.shot_info(f)
        if t is not None:
            grupos.setdefault(cam, []).append((t, i))
    for filas in grupos.values():
        if len(filas) < 3:
            continue
        filas.sort()
        ts = [t for t, _ in filas]
        E = np.array([probs[i] for _, i in filas], float).clip(0, None) ** SEQ_BETA + SEQ_SUELO
        E /= E.sum(1, keepdims=True)
        n, k = E.shape
        cambio = [min(0.5, SEQ_EPS + 0.05 * max(0.0, ts[j] - ts[j - 1]) / (60 * SEQ_TAU)) if j else 0.0 for j in range(n)]
        A = np.empty_like(E)
        B = np.ones_like(E)
        A[0] = E[0] / E[0].sum()
        for j in range(1, n):
            a = ((1 - cambio[j]) * A[j - 1] + cambio[j] / k) * E[j]
            A[j] = a / a.sum()
        for j in range(n - 2, -1, -1):
            b = B[j + 1] * E[j + 1]
            b = (1 - cambio[j + 1]) * b + cambio[j + 1] * b.sum() / k
            B[j] = b / b.sum()
        post = A * B
        post /= post.sum(1, keepdims=True)
        for (_, i), row in zip(filas, post):
            p = probs[i]
            mejor = max(range(len(p)), key=lambda x: p[x])
            if not (nombres and nombres[mejor] in SUELTOS and p[mejor] >= MOMENTO_MIN):
                out[i] = [round(float(x), 4) for x in row]
    return out


# ---------------------------------------------------------------------------------------------------- todo
def tag_folder(folder: Path, evento: str = "", log: Callable[[str], None] = lambda m: None,
               should_stop: Callable[[], bool] = lambda: False, solo: set | None = None,
               lugar: dict | None = None) -> dict[str, int]:
    """Etiqueta los JPEG de `folder`. Devuelve {etiqueta: cuántas} (para el registro). `solo`: escribe nada más que en esas fotos
    (nombres), aunque mire todas para saber el momento (23-dic-2026: las de un evento ya entregado no se tocan). `lugar`: aquí deja
    {nombre: en qué sitio del evento la ve la IA}, para partes.py (así cada foto se mira una sola vez)."""
    folder = Path(folder)
    fotos = sorted(p for p in folder.glob("*") if p.suffix.lower() in (".jpg", ".jpeg") and not p.name.startswith("."))
    if not fotos or os.environ.get("RAWFLOW_ETIQUETAS") == "0":
        return {}
    ev = evento_tag(evento or folder.parent.name)
    _why("", "")
    mo = momentos(fotos, should_stop)
    if mo is None and not should_stop():
        # (20-dic-2026, auditoría) decía «sin la IA local» también cuando estaba instalada y falló (sin memoria de
        # video, se pasó del tiempo…): eso despistaba al buscar por qué faltaba el momento
        # (21-dic-2026) y con el motivo: «no está instalada», «falta etiquetas_run.py», su error de Python…
        w = dict(WHY)                              # (el error de la IA, si arrancó y falló)
        if _clip_paths() is None:                  # no está, o no se pudo preparar: el motivo de ahora
            w = dict(WHY) if WHY["tipo"] in ("sin", "raro") else {"tipo": "sin", "motivo": ""}
        elif w["tipo"] != "fallo":
            w = {"tipo": "fallo", "motivo": ""}
        why = f" ({w['motivo']})" if w["motivo"] else ""
        if w["tipo"] == "sin":
            log(f"   Etiquetas: sin la IA local{why}, solo orientación y evento (sin el momento).")
        elif w["tipo"] == "raro":
            log(f"   ⚠ Etiquetas: no pude preparar la IA local{why}: solo orientación y evento (sin el momento).")
        else:
            log(f"   ⚠ Etiquetas: la IA local falló al mirar los momentos{why}: sin la IA, solo orientación y "
                "evento (sin el momento).")
    nombres, probs, *resto = mo if mo else ([], [None] * len(fotos))
    if lugar is not None and len(resto) > 1:
        lugar.update({f.name: x for f, x in zip(fotos, resto[1]) if x})
    if mo:
        try:
            probs = en_orden(fotos, probs, nombres)
        except Exception as e:  # noqa: BLE001  (sin numpy o algo raro: lo que dijo la IA de cada foto, tal cual)
            log(f"   (Etiquetas: no pude ordenar los momentos por la hora: {type(e).__name__}; van como dijo la IA)")
    aviso = tipo_aviso(ev, resto[0] if resto else None)
    if aviso:
        log(aviso)
    cuenta: dict[str, int] = {}
    cambios: dict[str, int] = {}
    fallos = 0
    trabajo = []
    for f, p in zip(fotos, probs):
        if should_stop():
            break
        t = tags_for(p, nombres, vertical(f), ev) if solo is None or f.name in solo else None
        if t:
            trabajo.append((f, t))

    def una(ft):
        if should_stop():
            return ft, None
        try:
            return ft, write_tags(*ft)
        except (OSError, ValueError, UnicodeDecodeError):
            return ft, False
    # (20-dic-2026, MEJORAS-400 nº 244) en 4 hilos: cada foto se lee y se escribe entera (13 ms por foto en este PC,
    # ≈6 s en una boda de 479); el disco y el intérprete se reparten bien entre varias a la vez
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=TAG_THREADS) as ex:
        for (f, t), delta in ex.map(una, trabajo):
            if delta is None:
                continue
            if delta is False:
                fallos += 1
                continue
            if delta:
                cambios[f.name] = delta
            for v in t.values():
                cuenta[v] = cuenta.get(v, 0) + 1
    _fix_mark(folder, cambios)
    if cuenta:
        mom = ", ".join(f"{k} {cuenta[k]}" for k in (nombres or []) if cuenta.get(k))
        log(f"   Etiquetas en {(len(fotos) if solo is None else len(trabajo)) - fallos:,} fotos finales" + (f" · momentos: {mom}" if mom else "")
            + (f" · {fallos} no se pudieron etiquetar" if fallos else ""))
    return cuenta
