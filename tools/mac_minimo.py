"""¿Alguna pieza de la app pide un macOS más nuevo que el que la app dice aceptar? (31-dic-2026: OpenCV 5.1 está hecho para macOS 15, y rfui salía
para el 26, el del Mac de GitHub que lo compila: en uno con el 14 o el 15 no arrancaba). Lee la cabecera de cada binario.
mac_minimo.py <RawFlow.app> <14.4> → 1 si alguna lo pide, y cuáles."""
import re
import struct
import sys
from pathlib import Path


def pide(datos: bytes) -> tuple[int, int] | None:
    """El macOS mínimo de un binario Mach-O de 64 bits (universal: el mayor de los suyos); None si no lo es o no lo dice."""
    if len(datos) < 32:
        return None
    if datos[:4] == b"\xca\xfe\xba\xbe":                       # universal: varios dentro
        n = struct.unpack(">I", datos[4:8])[0]
        if n > 8:                                              # (un .class de Java empieza igual)
            return None
        trozos = [struct.unpack(">5I", datos[8 + 20 * i:28 + 20 * i]) for i in range(n)]
        return max((v for _t, _s, de, largo, _a in trozos if (v := pide(datos[de:de + largo]))), default=None)
    if datos[:4] != b"\xcf\xfa\xed\xfe":
        return None
    en, sale = 32, None
    for _ in range(struct.unpack("<I", datos[16:20])[0]):
        if en + 16 > len(datos):
            break
        cual, largo = struct.unpack("<2I", datos[en:en + 8])
        v = struct.unpack("<I", datos[en + 12:en + 16])[0] if cual == 0x32 else struct.unpack("<I", datos[en + 8:en + 12])[0] if cual == 0x24 else 0
        if v:
            sale = max(sale or (0, 0), (v >> 16, v >> 8 & 0xFF))
        en += max(8, largo)
    return sale


# Las uniones de PySide6 con Python llevan apuntado el macOS 26 en que las compila Qt, pero son librerías (macOS solo se lo exige a los programas) y su
# paquete dice valer desde el 14. Que cargan en uno más viejo lo prueba el trabajo «Un Mac más antiguo» de probar-mac.yml.
MAL_APUNTADAS = re.compile(r"/(PySide6|shiboken6)/[^/]+\.abi3[^/]*\.(so|dylib)$")


def mira(app: Path, tope: tuple[int, int]) -> list[tuple[str, tuple[int, int]]]:
    out = []
    for f in sorted(app.rglob("*")):
        if f.is_file() and not f.is_symlink():
            v = pide(f.read_bytes())
            if v and v > tope and not MAL_APUNTADAS.search(f.as_posix()):
                out.append((str(f.relative_to(app)), v))
    return out


if __name__ == "__main__":
    tope = tuple(int(q) for q in (sys.argv[2] + ".0").split(".")[:2])
    malas = mira(Path(sys.argv[1]), tope)
    for f, v in malas:
        print(f"pide macOS {v[0]}.{v[1]}: {f}")
    print(f"macOS mínimo {tope[0]}.{tope[1]}: " + (f"{len(malas)} piezas piden más" if malas else "todas las piezas valen"))
    sys.exit(bool(malas))
