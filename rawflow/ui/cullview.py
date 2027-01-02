"""(7-dic-2026, pedido: «una animación que vaya viéndose las fotos que analiza y la decisión si es mala o buena, para no
tener un cuadro solo con porcentaje») La vista del Modo selección mientras trabaja.

  · Analizando: la foto que se acaba de mirar, grande, con una línea que la recorre y un recuadro en cada cara que
    encontró; las anteriores se van corriendo a la izquierda, más pequeñas. A la derecha, cuántas van de cuántas.
    Llegan más rápido de lo que se ven (≈7 por segundo): se enseña la última cada SHOW_EVERY s (sin cola).
  · Al terminar: las descartadas pasan una a una por el centro con su motivo y se van a la pila «Descartadas»; las
    buenas se cuentan en la suya. Luego queda quieta (sin gastar) con las dos pilas.

Dibujada a mano y con el reloj (como muro.py y la pantalla de proceso): 30 fps solo mientras algo se mueve, parada si
no se ve; con «Reducir movimiento», sin animación. En el Mac no llegan miniaturas (su IA va en el ayudante): se ve el
contador y la barra, y el resultado con los nombres.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from rawflow import anim
from rawflow import theme as T

FRAME_MS = 16             # (24-dic-2026: 33) pintar un cuadro son 2 ms
SHOW_EVERY = 0.45        # s entre una foto y la siguiente en grande
SLIDE = 0.35             # s que tarda en correrse la fila
SCAN = 0.70              # s de la línea que recorre la foto
HISTORY = 5              # fotos anteriores a la izquierda
PARADE_MAX = 12          # descartadas que pasan por el centro (las demás se suman a la pila de golpe)
STEP = 0.85              # s por descartada: entra, se ve con su motivo, se va a la pila
RADIUS = 12.0


def _ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


class CullView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedHeight(400)
        self.setMaximumWidth(1100)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.timer = anim.frame_timer(self, FRAME_MS, self._tick)
        self.clear()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(1100, 400)                          # (centrada en su columna: sin esto salía pegada a la izquierda y el cristal, fuera de la ventana)

    # ------------------------------------------------------------------ lo que le manda la ventana
    def clear(self) -> None:
        self.phase = ""                                  # "" · "scan" · "result"
        self.total, self.done, self.label = 0, 0, ""
        self.jpgs: dict[str, bytes] = {}                 # miniaturas de todas (para enseñar las descartadas al final)
        self.order: list[str] = []
        self.shown: list[tuple[str, QImage, list, float]] = []   # (nombre, imagen, caras, cuándo se enseñó)
        self.pending: tuple[str, bytes, list] | None = None
        self.grande: tuple[str, bytes, list] | None = None      # (1-ene-2027) la última, a buen tamaño: la de la interfaz nueva (isla_criba)
        self.last_show = 0.0
        self.why: dict[str, str] = {}
        self.parade: list[str] = []
        self.t_result = 0.0
        self.n_good = self.n_bad = 0
        self.err = ""
        self._imgs: dict[str, QImage] = {}
        if hasattr(self, "timer"):
            self.timer.stop()
        self.update()

    def start(self, total: int, label: str) -> None:
        self.clear()
        self.phase, self.total, self.label = "scan", int(total), label
        self._run()

    def add(self, name: str, jpg: bytes, faces: list) -> None:
        if self.phase != "scan":
            return
        if jpg:
            self.jpgs[name] = jpg
        self.order.append(name)
        self.done = max(self.done, len(self.order))
        self.pending = (name, jpg, list(faces))
        self._run()

    def pon_grande(self, name: str, jpg: bytes, faces: list) -> None:
        if self.phase == "scan" and jpg:
            self.grande = (name, jpg, list(faces))

    def set_progress(self, f: float) -> None:
        if self.phase == "scan" and self.total:
            self.done = max(self.done, int(round(f * self.total)))

    def finish(self, res: dict, err: str = "") -> None:
        self.phase = "result"
        self.err = err
        self.why = dict(res.get("motivos", {}))
        self.n_good, self.n_bad = int(res.get("buenas", 0)), int(res.get("descartadas", 0))
        self.done = self.total if not err else self.done
        seen = [n for n in self.order if n in self.why and n in self.jpgs]
        self.parade = [] if (err or T.reduce_motion()) else seen[:PARADE_MAX]
        self.t_result = time.monotonic()
        self._run()

    # ------------------------------------------------------------------ reloj
    def _run(self) -> None:
        if self.isVisible() and not self.timer.isActive():
            self.timer.start()
        self.update()

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        if self.phase:
            self._run()

    def hideEvent(self, e):  # noqa: N802
        self.timer.stop()
        super().hideEvent(e)

    def _moving(self, now: float) -> bool:
        if self.phase == "scan":
            return True                                  # (llegan fotos y la línea las recorre)
        if self.phase == "result":
            return now - self.t_result < self._parade_len() + (1.3 if T.NUEVA else 0.4)      # (en la nueva, el ✓ se dibuja al final)
        return False

    def _parade_len(self) -> float:
        return 0.6 + STEP * len(self.parade)

    def _tick(self) -> None:
        now = time.monotonic()
        if self.phase == "scan" and self.pending and now - self.last_show >= (0 if T.reduce_motion() else SHOW_EVERY):
            name, jpg, faces = self.pending
            self.pending = None
            img = QImage.fromData(jpg) if jpg else QImage()
            self.shown.append((name, img, faces, now))
            self.shown = self.shown[-(HISTORY + 2):]
            self.last_show = now
        if not self._moving(now):
            self.timer.stop()
        self.update()

    def _img(self, name: str) -> QImage:
        im = self._imgs.get(name)
        if im is None:
            im = QImage.fromData(self.jpgs.get(name, b"")) if name in self.jpgs else QImage()
            self._imgs[name] = im
        return im

    # ------------------------------------------------------------------ dibujo
    @staticmethod
    def _font(px: float, weight=QFont.Weight.Normal) -> QFont:
        from rawflow.widgets import font           # (24-dic-2026) la letra que RawFlow lleva dentro: pedida por su nombre, sin Inter instalada salía otra
        return font(max(8, int(px)), weight, tnum=True)

    def _card(self, p: QPainter, img: QImage, c: QPointF, h: float, opacity: float = 1.0, name: str = "",
              rot: float = 0.0, sombra: float = 0.0) -> QRectF:
        """Una foto como tarjeta (esquinas redondeadas y borde), centrada en c, de alto h. `sombra`: oscurecida, pero opaca (en un montón, a
        través de una transparente se veía la de detrás)."""
        ar = (img.width() / img.height()) if (not img.isNull() and img.height()) else 1.5
        w = h * ar
        r = QRectF(-w / 2, -h / 2, w, h)
        p.save()
        p.translate(c)
        if rot:
            p.rotate(rot)
        p.setOpacity(opacity)
        path = QPainterPath()
        path.addRoundedRect(r, RADIUS, RADIUS)
        p.fillPath(path, QColor(T.SURFACE))
        if not img.isNull():
            p.setClipPath(path)
            p.drawImage(r, img)
            p.setClipping(False)
        elif name:
            p.setPen(QColor(T.MUTED))
            p.setFont(self._font(13))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, name)
        if sombra > 0:
            velo = QColor(T.BG)
            velo.setAlphaF(min(1.0, sombra))
            p.fillPath(path, velo)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawPath(path)
        p.restore()
        return r.translated(c)

    def paintEvent(self, _):  # noqa: N802
        if not self.phase:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
                         | QPainter.RenderHint.TextAntialiasing)
        now = time.monotonic()
        if self.phase == "scan":
            self._paint_scan(p, now)
        else:
            self._paint_result(p, now)
        p.end()

    def _counter(self, p: QPainter, x: float, y: float, align_left: bool = True) -> None:
        """«123 / 596  fotos analizadas» y la barra."""
        big = f"{self.done:,}"
        p.setFont(self._font(44, QFont.Weight.Bold))
        fm = p.fontMetrics()
        bw = fm.horizontalAdvance(big)
        p.setPen(QColor(T.TEXT))
        p.drawText(QPointF(x, y), big)
        p.setFont(self._font(18, QFont.Weight.DemiBold))
        p.setPen(QColor(T.MUTED))
        p.drawText(QPointF(x + bw + 8, y), f"/ {self.total:,}")
        p.setFont(self._font(13))
        p.drawText(QPointF(x, y + 24), "fotos analizadas")
        bar = QRectF(x, y + 40, 220, 6)
        path = QPainterPath()
        path.addRoundedRect(bar, 3, 3)
        p.fillPath(path, QColor(255, 255, 255, 28))
        f = self.done / self.total if self.total else 0.0
        if f > 0:
            fill = QPainterPath()
            fill.addRoundedRect(QRectF(bar.x(), bar.y(), max(6.0, bar.width() * f), bar.height()), 3, 3)
            p.fillPath(fill, QColor(T.ACCENT))

    def _paint_scan(self, p: QPainter, now: float) -> None:
        W, H = self.width(), self.height()
        HC, medio = H - 60, W * 0.21                     # el sitio de la foto grande: alto y medio ancho, los mismos sea vertical u horizontal
        cy = H / 2 - 10
        cur = self.shown[-1] if self.shown else None
        img = cur[1] if cur else QImage()

        def forma(im: QImage) -> float:
            return (im.width() / im.height()) if (not im.isNull() and im.height()) else 1.5
        hc = min(HC, 2 * medio / forma(img))
        cx = W * 0.46
        a = _ease((now - cur[3]) / SLIDE) if cur else 1.0
        # las anteriores, más pequeñas y en fila hacia la izquierda, de la más vieja a la más nueva (la nueva tapa a la vieja). (24-dic-2026) Su sitio
        # no depende de la que esté en el centro: con una vertical tras una horizontal, la fila entera daba un salto de más de 100 px
        hs, paso = HC * 0.4, HC * 0.4 * 1.5 * 0.42
        prev = self.shown[:-1][-HISTORY:]
        for k_from_end in range(len(prev), 0, -1):
            name, im, _f, _t = prev[-k_from_end]
            pos = k_from_end - 2 + a                     # se corre un sitio a la izquierda al llegar la nueva
            arp = forma(im)
            sitio = cx - medio - 18 - hs * 0.75
            if k_from_end == 1:                          # la que acaba de salir del centro: se encoge hacia su sitio
                h0 = min(HC, 2 * medio / arp)
                x, hh, y, som = cx + (sitio - cx) * a, h0 + (hs - h0) * a, cy + (HC - hs) * 0.18 * a, 0.12 * a
            else:
                x, hh, y, som = sitio - pos * paso, hs, cy + (HC - hs) * 0.18, 0.12 + 0.17 * pos
            fuera = max(0.0, hh * arp / 2 - x) / (hh * arp)                      # (lo que asoma por el borde: se desvanece, no se corta)
            if fuera < 0.45:
                self._card(p, im, QPointF(x, y), hh, 1 - fuera / 0.45, name, sombra=min(0.8, som))
        if cur:
            s = 0.86 + 0.14 * a
            r = self._card(p, img, QPointF(cx, cy), hc * s, a, cur[0])
            t = now - cur[3]
            if not img.isNull() and t < SCAN + 0.25:     # la línea que la recorre
                y = r.top() + r.height() * _ease(t / SCAN)
                g = QLinearGradient(0, y - 34, 0, y)
                acc = QColor(T.ACCENT)
                acc.setAlpha(0)
                g.setColorAt(0, acc)
                acc.setAlpha(int(70 * a * max(0.0, 1 - max(0.0, t - SCAN) / 0.25)))     # (× a: entra con su foto, no antes)
                g.setColorAt(1, acc)
                p.save()
                clip = QPainterPath()
                clip.addRoundedRect(r, RADIUS, RADIUS)
                p.setClipPath(clip)
                p.fillRect(QRectF(r.left(), y - 34, r.width(), 34), g)
                line = QColor(T.ACCENT)
                line.setAlpha(int(230 * a * max(0.0, 1 - max(0.0, t - SCAN) / 0.25)))
                p.setPen(QPen(line, 2))
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
                p.restore()
            fa = _ease((t - 0.25) / 0.3)                 # las caras que encontró
            if fa > 0 and cur[2]:
                col = QColor(T.ACCENT)
                col.setAlpha(int(220 * fa))
                p.setPen(QPen(col, 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                for (x, y, w, h) in cur[2][:12]:
                    fr = QRectF(r.left() + x * r.width(), r.top() + y * r.height(), w * r.width(), h * r.height())
                    if fr.width() >= 6:
                        p.drawRoundedRect(fr, 4, 4)
            p.setFont(self._font(13))
            pie = QColor(T.MUTED)
            pie.setAlphaF(a * a)
            p.setPen(pie)
            p.drawText(QRectF(r.left(), r.bottom() + 8, r.width(), 20), Qt.AlignmentFlag.AlignHCenter,
                       cur[0] + (f"  ·  {len(cur[2])} cara{'s' if len(cur[2]) != 1 else ''}" if cur[2] else ""))
        # el contador, siempre en su sitio (seguía el borde de cada foto: iba y venía); aún sin ninguna (o en el Mac), en el centro
        self._counter(p, min(cx + medio + 44, W - 250) if cur else W / 2 - 110, cy - 10)

    def _pile(self, p: QPainter, c: QPointF, names: list[str], color: str, title: str, count: int,
              h: float, extra: str = "") -> None:
        rots = (-7.0, 5.0, -2.0)
        for k, name in enumerate(names[-3:]):
            self._card(p, self._img(name), QPointF(c.x() + (k - 1) * 6, c.y() - k * 3), h, 1.0, name,
                       rots[k % 3] if not T.reduce_motion() else 0.0)
        if not names:
            r = QRectF(c.x() - h * 0.75, c.y() - h / 2, h * 1.5, h)
            p.setPen(QPen(QColor(255, 255, 255, 50), 1.5, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, RADIUS, RADIUS)
        y = c.y() + h / 2 + 36
        p.setFont(self._font(34, QFont.Weight.Bold))
        p.setPen(QColor(color))
        p.drawText(QRectF(c.x() - 160, y - 30, 320, 40), Qt.AlignmentFlag.AlignHCenter, f"{count:,}")
        p.setFont(self._font(13, QFont.Weight.DemiBold))
        p.setPen(QColor(T.MUTED))
        p.drawText(QRectF(c.x() - 160, y + 12, 320, 20), Qt.AlignmentFlag.AlignHCenter, title + extra)

    def _paint_result(self, p: QPainter, now: float) -> None:
        W, H = self.width(), self.height()
        t = now - self.t_result
        hp = H * 0.34                                    # tarjetas de las pilas
        cy = H * 0.42
        left, right = QPointF(W * 0.22, cy), QPointF(W * 0.78, cy)
        n = len(self.parade)
        landed = n if t >= self._parade_len() else max(0, min(n, int((t - 0.6) / STEP + 0.3)))
        landed_names = self.parade[:landed]
        if t >= self._parade_len():
            bad_count = self.n_bad
        else:
            bad_count = landed if n else int(self.n_bad * _ease(t / 0.8))
        good_f = _ease(t / max(1.0, self._parade_len()))
        good_names = [k for k in self.order if k not in self.why and k in self.jpgs][-3:]
        self._pile(p, left, good_names, T.OK, "BUENAS", int(round(self.n_good * good_f)), hp)
        more = self.n_bad - len(self.parade) if t >= self._parade_len() and self.n_bad > len(self.parade) else 0
        self._pile(p, right, landed_names, T.DANGER, "DESCARTADAS", bad_count, hp, f"  ·  +{more:,} más" if more and self.parade else "")
        # la que está pasando por el centro
        k = int((t - 0.6) // STEP) if t >= 0.6 else -1
        if 0 <= k < n:
            u = (t - 0.6 - k * STEP) / STEP             # 0 → 1 en su turno
            name = self.parade[k]
            img = self._img(name)
            big = H * 0.5
            if u < 0.3:                                  # entra
                e = _ease(u / 0.3)
                c, h, op = QPointF(W / 2, cy + 20 * (1 - e)), big * (0.85 + 0.15 * e), e
            elif u < 0.7:                                # se ve, con su motivo
                c, h, op = QPointF(W / 2, cy), big, 1.0
            else:                                        # se va a la pila
                e = _ease((u - 0.7) / 0.3)
                c = QPointF(W / 2 + (right.x() - W / 2) * e, cy + (right.y() - cy) * e)
                h, op = big + (hp - big) * e, 1.0
            r = self._card(p, img, c, h, op, name)
            if u < 0.75:                                 # la marca roja y el motivo
                ba = min(1.0, u / 0.25) * (1.0 if u < 0.6 else max(0.0, 1 - (u - 0.6) / 0.15))
                p.save()
                p.setOpacity(ba)
                badge = QRectF(r.right() - 46, r.top() + 12, 34, 34)
                p.setBrush(QColor(T.DANGER))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(badge)
                p.setPen(QPen(QColor("#ffffff"), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                m = 11
                p.drawLine(QPointF(badge.left() + m, badge.top() + m), QPointF(badge.right() - m, badge.bottom() - m))
                p.drawLine(QPointF(badge.right() - m, badge.top() + m), QPointF(badge.left() + m, badge.bottom() - m))
                p.setFont(self._font(14, QFont.Weight.DemiBold))
                p.setPen(QColor(T.TEXT))
                why = self.why.get(name, "")
                bw = min(440.0, W * 0.36)                # entre las dos pilas, sin pisar sus números
                p.drawText(QRectF(W / 2 - bw / 2, r.bottom() + 10, bw, 66),
                           Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, name + "\n" + why[:90])
                p.restore()
        elif T.NUEVA and not self.err:                   # al final: en el centro, el ✓ que se dibuja y lo que quedó
            from rawflow.ui import isla_motion as mo
            s = t - self._parade_len() if not T.reduce_motion() else 9.0
            mo.sello(p, W / 2, cy - 14, s, min(46.0, H * .12), queda=True)
            if s > .3:
                p.setOpacity(_ease((s - .3) / .4))
                p.setFont(self._font(15, QFont.Weight.Medium))
                p.setPen(QColor(T.MUTED))
                p.drawText(QRectF(W / 2 - 200, cy + H * .15 + 8 * (1 - p.opacity()), 400, 26), Qt.AlignmentFlag.AlignHCenter,
                           f"{self.n_bad:,} en «Descartadas»" if self.n_bad else "Todas buenas")
                p.setOpacity(1.0)
        elif t >= self._parade_len() or not n:           # al final: en el centro, el resumen
            p.setFont(self._font(22, QFont.Weight.Bold))
            p.setPen(QColor(T.TEXT if not self.err else T.WARN))
            msg = ("✓ Listo" if not self.err else ("Cancelado" if self.err == "Cancelado." else "⚠ " + self.err[:60]))
            p.drawText(QRectF(W / 2 - 200, cy - 40, 400, 34), Qt.AlignmentFlag.AlignHCenter, msg)
            p.setFont(self._font(14))
            p.setPen(QColor(T.MUTED))
            sub = (f"{self.n_bad:,} en «Descartadas»" if self.n_bad else "ninguna descartada") if not self.err else ""
            p.drawText(QRectF(W / 2 - 200, cy, 400, 24), Qt.AlignmentFlag.AlignHCenter, sub)
