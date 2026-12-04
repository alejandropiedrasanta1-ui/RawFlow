"""Genera los gráficos de Windows a partir del icono vectorial de RawFlow (rawflow/widgets.py):

    rawflow/RawFlow.ico          icono con todos los tamaños (16…256), nítido en Escritorio, barra y Explorador
    build/windows/wizard.bmp     imagen lateral del instalador
    build/windows/wizard_s.bmp   imagen pequeña (esquina) del instalador

Uso:  python tools/hacer_icono.py
"""
import struct
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter  # noqa: E402

TAMANOS = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)


def _png(img: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


def _dib(img: QImage) -> bytes:
    """Entrada BMP de un .ico: cabecera de 40 bytes, BGRA de abajo arriba y máscara AND (vacía: manda el alfa)."""
    n = img.width()
    img = img.convertToFormat(QImage.Format.Format_ARGB32)
    filas = [bytes(img.constScanLine(y))[: n * 4] for y in range(n - 1, -1, -1)]
    mascara = bytes(((n + 31) // 32) * 4) * n
    cab = struct.pack("<IiiHHIIiiII", 40, n, n * 2, 1, 32, 0, n * n * 4 + len(mascara), 0, 0, 0, 0)
    return cab + b"".join(filas) + mascara


def hacer_ico(destino: Path, icon_pixmap) -> None:
    datos = []
    for n in TAMANOS:
        img = icon_pixmap(n).toImage()
        datos.append(_png(img) if n >= 256 else _dib(img))      # 256 en PNG (como hace Windows); el resto, BMP
    out = struct.pack("<HHH", 0, 1, len(TAMANOS))
    pos = 6 + 16 * len(TAMANOS)
    for n, d in zip(TAMANOS, datos):
        out += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(d), pos)
        pos += len(d)
    destino.write_bytes(out + b"".join(datos))


def hacer_bmp(destino: Path, ancho: int, alto: int, lado: int, fondo: str, icon_pixmap) -> None:
    img = QImage(ancho, alto, QImage.Format.Format_RGB32)
    img.fill(QColor(fondo))
    p = QPainter(img)
    p.drawPixmap((ancho - lado) // 2, (alto - lado) // 2, icon_pixmap(lado))
    p.end()
    img.save(str(destino), "BMP")


PASOS = ("Mover", "Selección IA", "DxO PureRAW", "Imagen AI", "Retouch4me", "Luminar", "CineSlide", "JPEGmini")


def _fuentes():
    """Inter (la de RawFlow) para que el instalador se vea como la app."""
    from PySide6.QtGui import QFontDatabase
    for f in sorted((RAIZ / "rawflow" / "fonts").glob("*.[ot]tf")):
        QFontDatabase.addApplicationFont(str(f))


def hacer_lateral(destino: Path, ancho: int, alto: int, version: str, icon_pixmap) -> None:
    """(4-dic-2026) Imagen lateral del asistente, con el aspecto de RawFlow: fondo oscuro con un brillo lima suave,
    el icono, «RAWFLOW», la versión y los 8 pasos. Se dibuja a 2× (pantallas HiDPI); Inno la reduce si hace falta."""
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QFont, QPen, QRadialGradient
    from rawflow import theme as T
    s = ancho / 164.0                                   # 164 px es el ancho lógico de la imagen en Inno
    img = QImage(ancho, alto, QImage.Format.Format_RGB32)
    img.fill(QColor(T.BG))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    g = QRadialGradient(QPointF(ancho * 0.5, alto * 0.30), ancho * 0.95)
    brillo = QColor(T.ACCENT)
    brillo.setAlpha(46)
    g.setColorAt(0.0, brillo)
    g.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.fillRect(img.rect(), g)
    lado = int(58 * s)
    p.drawPixmap(int((ancho - lado) / 2), int(30 * s), icon_pixmap(lado))

    def texto(y, t, px, peso, color, esp=0.0):
        f = QFont("Inter")
        f.setPixelSize(int(px * s))
        f.setWeight(peso)
        if esp:
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, esp * s)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(QRectF(0, y * s, ancho, px * 1.6 * s), Qt.AlignmentFlag.AlignHCenter, t)

    texto(98, "RAWFLOW", 16, QFont.Weight.Bold, T.TEXT, 2.6)
    texto(120, f"versión {version}", 9, QFont.Weight.DemiBold, T.MUTED)
    p.setPen(QPen(QColor(T.BORDER), max(1, int(s))))
    p.drawLine(int(32 * s), int(146 * s), int(ancho - 32 * s), int(146 * s))
    y = 158
    for i, nombre in enumerate(PASOS, 1):
        f = QFont("Inter")
        f.setPixelSize(int(9.5 * s))
        f.setWeight(QFont.Weight.Bold)
        p.setFont(f)
        p.setPen(QColor(T.ACCENT))
        p.drawText(QRectF(34 * s, y * s, 16 * s, 14 * s), Qt.AlignmentFlag.AlignLeft, str(i))
        f.setWeight(QFont.Weight.Medium)
        p.setFont(f)
        p.setPen(QColor(T.TEXT))
        p.drawText(QRectF(50 * s, y * s, ancho, 14 * s), Qt.AlignmentFlag.AlignLeft, nombre)
        y += 15
    texto(alto / s - 24, "De la memoria a la entrega", 8, QFont.Weight.Medium, T.FAINT)
    p.end()
    img.save(str(destino), "BMP")


def main() -> int:
    app = QGuiApplication.instance() or QGuiApplication(["icono", "-platform", "offscreen"])  # noqa: F841
    from rawflow import __version__
    from rawflow import theme as T
    from rawflow.widgets import icon_pixmap
    _fuentes()
    hacer_ico(RAIZ / "rawflow" / "RawFlow.ico", icon_pixmap)
    out = RAIZ / "build" / "windows"
    out.mkdir(parents=True, exist_ok=True)
    hacer_lateral(out / "wizard.bmp", 328, 628, __version__, icon_pixmap)   # 2× (pantallas HiDPI)
    hacer_bmp(out / "wizard_s.bmp", 110, 110, 92, "#2B2B2B", icon_pixmap)   # esquina: el gris del modo oscuro de Inno
    print("Icono:", RAIZ / "rawflow" / "RawFlow.ico", "·", len(TAMANOS), "tamaños")
    return 0


if __name__ == "__main__":
    sys.exit(main())
