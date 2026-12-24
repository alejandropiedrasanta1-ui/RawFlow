"""Lo que la app de Imagen AI guarda en este equipo: qué herramientas de IA tiene marcadas para cada tipo de foto. SOLO LEE.

(23-dic-2026, «verifica que Imagen tenga su perfil con sus 5 herramientas activadas») Las herramientas no van en el perfil
ni en la cuenta: Imagen las guarda en su Local Storage, una lista por tipo de foto («WEDDING», «EVENTS»…), y las estrena en
cada proyecto nuevo. Ese almacén es una base LevelDB (la de Chromium): tablas .ldb, con bloques comprimidos con Snappy, y un
diario .log con lo último. Aquí se lee lo justo para sacar una clave, sin librerías y sin abrir Imagen. Nunca se escribe:
la app puede estar abierta con esos mismos archivos."""
from __future__ import annotations

import json
import os
import struct
import sys
from pathlib import Path
from collections.abc import Iterator

MAX_FILE = 64 * 1024 * 1024          # un archivo mayor no es de esta app (o está roto): no se lee entero
Entry = tuple[int, int, bytes, bytes]                    # (orden de escritura, 1 = puesto / 0 = borrado, clave, valor)


def folder() -> Path:
    if sys.platform == "darwin":
        base = Path.home() / "Library/Application Support/imagenai"
    else:
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") / "imagenai"
    return base / "Local Storage" / "leveldb"


# ------------------------------------------------------------------ LevelDB, lo justo
def _varint(b: bytes, i: int) -> tuple[int, int]:
    r = s = 0
    while True:
        c = b[i]
        i += 1
        r |= (c & 0x7F) << s
        if c < 0x80:
            return r, i
        s += 7


def unsnappy(b: bytes) -> bytes:
    n, i = _varint(b, 0)
    out = bytearray()
    while i < len(b):
        t = b[i]
        i += 1
        kind = t & 3
        if kind == 0:                                    # letras tal cual
            ln = t >> 2
            if ln >= 60:
                e = ln - 59
                ln = int.from_bytes(b[i:i + e], "little")
                i += e
            out += b[i:i + ln + 1]
            i += ln + 1
            continue
        if kind == 1:                                    # copia de algo que ya salió
            ln, off = ((t >> 2) & 7) + 4, ((t >> 5) << 8) | b[i]
            i += 1
        else:
            size = 2 if kind == 2 else 4
            ln, off = (t >> 2) + 1, int.from_bytes(b[i:i + size], "little")
            i += size
        if not 0 < off <= len(out):
            raise ValueError("bloque Snappy roto")
        for _ in range(ln):                              # (byte a byte: la copia puede pisarse a sí misma)
            out.append(out[-off])
    if len(out) != n:
        raise ValueError("bloque Snappy incompleto")
    return bytes(out)


def _entries(blk: bytes) -> Iterator[tuple[bytes, bytes]]:
    end = len(blk) - 4 - 4 * struct.unpack_from("<I", blk, len(blk) - 4)[0]
    i, key = 0, b""
    while i < end:
        shared, i = _varint(blk, i)
        rest, i = _varint(blk, i)
        size, i = _varint(blk, i)
        key = key[:shared] + blk[i:i + rest]
        i += rest
        yield key, blk[i:i + size]
        i += size


def _table(b: bytes, want: bytes) -> Iterator[Entry]:
    """Las entradas de `want` en una tabla .ldb (solo se descomprimen los bloques donde puede estar)."""
    def block(off: int, size: int) -> bytes:
        return unsnappy(b[off:off + size]) if b[off + size] == 1 else b[off:off + size]
    foot = b[-48:]
    i = 0
    for _ in range(2):                                   # (el índice de índices: no hace falta)
        _x, i = _varint(foot, i)
    off, i = _varint(foot, i)
    size, i = _varint(foot, i)
    for last, where in _entries(block(off, size)):
        if last[:-8] < want:                             # todo ese bloque va antes
            continue
        o, j = _varint(where, 0)
        z, j = _varint(where, j)
        for k, v in _entries(block(o, z)):
            if k[:-8] == want:
                tag = struct.unpack("<Q", k[-8:])[0]
                yield tag >> 8, tag & 255, want, v
        if last[:-8] > want:
            return


def _journal(b: bytes, want: bytes) -> Iterator[Entry]:
    """Las de `want` en el diario .log (lo último que escribió la app, aún sin pasar a una tabla)."""
    i, buf = 0, b""
    while i + 7 <= len(b):
        left = 32768 - i % 32768
        size, kind = struct.unpack_from("<HB", b, i + 4)
        if left < 7 or (kind == 0 and size == 0):        # relleno: al bloque siguiente
            i += left
            continue
        part = b[i + 7:i + 7 + size]
        i += 7 + size
        buf = part if kind in (1, 2) else buf + part     # 1 entero · 2 empieza · 3 sigue · 4 acaba
        if kind not in (1, 4):
            continue
        seq, count = struct.unpack_from("<QI", buf, 0)
        j = 12
        for n in range(count):
            op = buf[j]
            z, j = _varint(buf, j + 1)
            k = buf[j:j + z]
            j += z
            v = b""
            if op == 1:
                z, j = _varint(buf, j)
                v = buf[j:j + z]
                j += z
            if k == want:
                yield seq + n, op, k, v


def value(key: str, where: Path | None = None) -> str | None:
    """Lo que Imagen tiene guardado ahora en `key` (lo último que escribió). None si no está o no se pudo leer."""
    want = b"_file://\x00\x01" + key.encode("latin-1", "replace")
    best: Entry | None = None
    try:
        files = sorted(p for p in (where or folder()).iterdir() if p.suffix in (".ldb", ".sst", ".log"))
    except OSError:
        return None
    for p in files:
        try:
            if not 0 < p.stat().st_size <= MAX_FILE:
                continue
            for e in (_journal if p.suffix == ".log" else _table)(p.read_bytes(), want):
                if best is None or e[0] > best[0]:
                    best = e
        except (OSError, ValueError, IndexError, struct.error):
            continue                                     # (a medio escribir: vale lo de los demás)
    if best is None or best[1] != 1 or not best[3]:
        return None
    v = best[3]                                          # el primer byte dice cómo va el texto: 0 = UTF-16, 1 = Latin-1
    return v[1:].decode("utf-16-le" if v[0] == 0 else "latin-1", "replace")


# ------------------------------------------------------------------ las herramientas
def tools(uid: str, api_type: str = "WEDDING", where: Path | None = None) -> dict[str, bool] | None:
    """{«crop»: True, «smooth_skin»: False…}: las que tiene marcadas esa cuenta para ese tipo de foto (con ellas nace el
    proyecto siguiente). None si no consta: cuenta sin estrenar en este equipo, o Imagen lo guarda de otra manera."""
    if not uid:
        return None
    try:
        got = json.loads(value(f"userConfig_user-{uid}", where) or "{}")
        opts = (got.get("advancedOptions") or {}).get(api_type)
        used = ((got.get("photographyTypesMetadata") or {}).get(api_type) or {}).get("isFirstUse")
    except (ValueError, AttributeError):
        return None
    if not isinstance(opts, dict) or used is True:       # (ese tipo aún no se ha usado: lo que hay es de fábrica)
        return None
    return {str(k): v is True for k, v in opts.items()}
