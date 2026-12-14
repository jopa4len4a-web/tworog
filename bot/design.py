"""Дизайн-система TWOROG: объёмный графит. Плашки с фаской, глубиной и тенями.

Всё рисуется в 2× и сжимается — края гладкие. Блики и тени считаются на слоях без попиксельных
циклов Python (градиенты — растяжение полоски 1px, размытие — на уменьшенной копии), поэтому
карточка собирается быстро даже на слабом хостинге.
"""
import io
import math
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import fonts

SS = 2
INK = (244, 246, 249)
MUTED = (150, 158, 170)
SILVER_T, SILVER_B = (246, 248, 251), (154, 162, 174)
METAL_T, METAL_B = (104, 112, 126), (30, 33, 40)
WELL_T, WELL_B = (15, 17, 21), (30, 34, 41)


@lru_cache(maxsize=64)
def _font(px: int, bold: bool):
    try:
        return fonts.load(px, bold=bold)
    except Exception:                       # нет обычного начертания — берём жирное
        return fonts.load(px, bold=True)


def _vgrad(w, h, top, bottom):
    strip = Image.new("RGB", (1, h))
    px = strip.load()
    for y in range(h):
        t = y / max(1, h - 1)
        px[0, y] = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
    return strip.resize((w, h), Image.Resampling.BILINEAR)


def _alpha_ramp(w, h, a0, a1, y0=0.0, y1=1.0):
    """Вертикальная маска: alpha a0 на y0·h, a1 на y1·h (между — линейно)."""
    strip = Image.new("L", (1, h))
    px = strip.load()
    for y in range(h):
        t = (y / max(1, h - 1) - y0) / max(1e-6, y1 - y0)
        t = min(1.0, max(0.0, t))
        px[0, y] = int(a0 + (a1 - a0) * t)
    return strip.resize((w, h), Image.Resampling.BILINEAR)


class Canvas:
    def __init__(self, w, h, top=(18, 20, 24), bottom=(9, 10, 13)):
        self.w, self.h = w, h
        self.im = _vgrad(w * SS, h * SS, top, bottom).convert("RGBA")

    # ---------- базовые ----------
    def s(self, v):
        return int(round(v * SS))

    def _box(self, b):
        x1, y1, x2, y2 = (self.s(v) for v in b)
        return x1, y1, max(x1 + 1, x2), max(y1 + 1, y2)

    def _put(self, layer, x, y):
        """alpha_composite с обрезкой по границам холста."""
        W, H = self.im.size
        sx, sy = max(0, -x), max(0, -y)
        dx, dy = max(0, x), max(0, y)
        cw, ch = min(layer.width - sx, W - dx), min(layer.height - sy, H - dy)
        if cw > 0 and ch > 0:
            self.im.alpha_composite(layer.crop((sx, sy, sx + cw, sy + ch)), (dx, dy))

    def _rmask(self, w, h, r, inset=0):
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).rounded_rectangle((inset, inset, w - 1 - inset, h - 1 - inset),
                                            radius=max(0, r - inset), fill=255)
        return m

    # ---------- свет и тень ----------
    def glow(self, box, color, alpha, blur):
        """Мягкое пятно света (эллипс), размытие на уменьшенной копии."""
        x1, y1, x2, y2 = self._box(box)
        pad, k = self.s(blur * 3), 4
        w, h = x2 - x1 + 2 * pad, y2 - y1 + 2 * pad
        small = Image.new("L", (w // k + 1, h // k + 1), 0)
        ImageDraw.Draw(small).ellipse((pad // k, pad // k, (pad + x2 - x1) // k, (pad + y2 - y1) // k), fill=alpha)
        small = small.filter(ImageFilter.GaussianBlur(self.s(blur) / k)).resize((w, h), Image.Resampling.BILINEAR)
        layer = Image.new("RGBA", (w, h), color + (0,))
        layer.putalpha(small)
        self._put(layer, x1 - pad, y1 - pad)

    def shadow(self, box, radius, blur=18, dy=12, alpha=190, spread=0):
        x1, y1, x2, y2 = self._box(box)
        sp = self.s(spread)
        x1, y1, x2, y2 = x1 - sp, y1 - sp, x2 + sp, y2 + sp
        pad, k = self.s(blur * 2.5), 4
        w, h = x2 - x1 + 2 * pad, y2 - y1 + 2 * pad
        small = Image.new("L", (w // k + 1, h // k + 1), 0)
        ImageDraw.Draw(small).rounded_rectangle(
            (pad // k, pad // k, (pad + x2 - x1) // k, (pad + y2 - y1) // k),
            radius=max(1, (self.s(radius) + sp) // k), fill=alpha)
        small = small.filter(ImageFilter.GaussianBlur(self.s(blur) / k)).resize((w, h), Image.Resampling.BILINEAR)
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        layer.putalpha(small)
        self._put(layer, x1 - pad, y1 - pad + self.s(dy))

    def _edge(self, w, h, r, color, width, a0, a1, y0, y1):
        """Контурная подсветка/затемнение кромки, плавно исчезающая по вертикали."""
        ring = Image.new("L", (w, h), 0)
        ImageDraw.Draw(ring).rounded_rectangle((0, 0, w - 1, h - 1), radius=r, outline=255, width=width)
        ring = ImageChops.multiply(ring, _alpha_ramp(w, h, a0, a1, y0, y1))
        layer = Image.new("RGBA", (w, h), color + (0,))
        layer.putalpha(ring)
        return layer

    # ---------- плашки ----------
    def slab(self, box, radius, top=METAL_T, bottom=METAL_B, shadow=True, gloss=0.16, rim=None, depth=1.0):
        """Выпуклая металлическая плашка: тень, градиент, фаска, блик."""
        x1, y1, x2, y2 = self._box(box)
        w, h, r = x2 - x1, y2 - y1, self.s(radius)
        if shadow:
            self.shadow(box, radius, blur=14 * depth, dy=10 * depth, alpha=int(185 * min(1, depth + .2)))
        body = _vgrad(w, h, top, bottom).convert("RGBA")
        body.putalpha(self._rmask(w, h, r))
        self._put(body, x1, y1)
        lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        lay.alpha_composite(self._edge(w, h, r, (255, 255, 255), self.s(2.2), 150, 0, 0.0, 0.55))
        lay.alpha_composite(self._edge(w, h, r, (0, 0, 0), self.s(2.2), 0, 150, 0.45, 1.0))
        if gloss:
            g = Image.new("RGBA", (w, h), (255, 255, 255, 0))
            gm = ImageChops.multiply(_alpha_ramp(w, h, int(255 * gloss), 0, 0.0, 0.5), self._rmask(w, h, r, self.s(3)))
            g.putalpha(gm)
            lay.alpha_composite(g)
        edge = (rim or tuple(min(255, c + 46) for c in top)) + (255,)
        ImageDraw.Draw(lay).rounded_rectangle((0, 0, w - 1, h - 1), radius=r, outline=edge, width=max(1, self.s(1)))
        # подрезаем слой по маске плашки
        lay.putalpha(ImageChops.multiply(lay.getchannel("A"), self._rmask(w, h, r)))
        self._put(lay, x1, y1)

    def well(self, box, radius, top=WELL_T, bottom=WELL_B, depth=1.0):
        """Утопленная плашка: внутренняя тень сверху, светлая кромка снизу."""
        x1, y1, x2, y2 = self._box(box)
        w, h, r = x2 - x1, y2 - y1, self.s(radius)
        body = _vgrad(w, h, top, bottom).convert("RGBA")
        body.putalpha(self._rmask(w, h, r))
        self._put(body, x1, y1)
        lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        inner = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        inner.putalpha(ImageChops.multiply(_alpha_ramp(w, h, int(170 * depth), 0, 0.0, 0.42), self._rmask(w, h, r)))
        lay.alpha_composite(inner)
        lay.alpha_composite(self._edge(w, h, r, (0, 0, 0), self.s(3), int(190 * depth), 0, 0.0, 0.5))
        lay.alpha_composite(self._edge(w, h, r, (255, 255, 255), self.s(2), 0, 70, 0.55, 1.0))
        lay.putalpha(ImageChops.multiply(lay.getchannel("A"), self._rmask(w, h, r)))
        self._put(lay, x1, y1)

    def circle_slab(self, cx, cy, d, **kw):
        self.slab((cx - d / 2, cy - d / 2, cx + d / 2, cy + d / 2), d / 2, **kw)

    def circle_well(self, cx, cy, d, **kw):
        self.well((cx - d / 2, cy - d / 2, cx + d / 2, cy + d / 2), d / 2, **kw)

    # ---------- текст ----------
    def font(self, size, bold=True):
        return _font(self.s(size), bold)

    def text_w(self, txt, size, bold=True, spacing=0.0):
        d = ImageDraw.Draw(self.im)
        return d.textlength(txt, font=self.font(size, bold)) / SS + spacing * max(0, len(txt) - 1)

    def text(self, xy, txt, size, fill=INK, bold=True, anchor="l", spacing=0.0, shadow=None):
        d = ImageDraw.Draw(self.im)
        f = self.font(size, bold)
        x, y = xy
        wpx = d.textlength(txt, font=f) + self.s(spacing) * max(0, len(txt) - 1)
        if anchor == "m":
            x -= wpx / SS / 2
        elif anchor == "r":
            x -= wpx / SS
        X, Y = self.s(x), self.s(y)
        passes = ([(shadow, self.s(2))] if shadow else []) + [(fill, 0)]
        for col, off in passes:
            cx = X
            if spacing:
                for ch in txt:
                    d.text((cx, Y + off), ch, font=f, fill=col, anchor="ls")
                    cx += d.textlength(ch, font=f) + self.s(spacing)
            else:
                d.text((cx, Y + off), txt, font=f, fill=col, anchor="ls")

    def fit(self, txt, size, maxw, bold=True, min_size=26):
        while self.text_w(txt, size, bold) > maxw and size > min_size:
            size -= 2
        while txt and self.text_w(txt, size, bold) > maxw:
            txt = txt[:-2].rstrip() + "…" if len(txt) > 2 else ""
        return txt, size

    # ---------- декор ----------
    def waves(self, box, seed=0, color=(176, 188, 206), alpha=70, n=18):
        """Тонкие плавные линии, обрезанные плашкой и растворяющиеся влево."""
        x1, y1, x2, y2 = self._box(box)
        w, h = x2 - x1, y2 - y1
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        ph = (seed % 628) / 100.0
        for i in range(n):
            t = i / (n - 1)
            near = max(0.0, 1 - abs(t - 0.5) * 2)
            col = color + (int(alpha * (0.35 + 0.65 * near)),)
            pts = []
            for x in range(0, w + self.s(8), self.s(8)):
                u = x / w
                y = (h * 0.55 + (t - 0.5) * h * 0.55 * (0.6 + 0.4 * math.sin(u * 5 + ph))
                     + h * 0.07 * math.sin(u * 9 + ph + t * 2.2) + h * 0.035 * math.sin(u * 19 - ph + t * 4))
                pts.append((x, y))
            d.line(pts, fill=col, width=self.s(1.2), joint="curve")
        fade = Image.linear_gradient("L").rotate(90).resize((w, h))
        fade = fade.point(lambda v: max(0, min(255, int((v - 70) * 1.6))))
        layer.putalpha(ImageChops.multiply(layer.getchannel("A"), fade))
        layer.putalpha(ImageChops.multiply(layer.getchannel("A"), self._rmask(w, h, self.s(30))))
        self._put(layer, x1, y1)

    def dot(self, cx, cy, r, top, bottom):
        self.circle_slab(cx, cy, r * 2, top=top, bottom=bottom, shadow=False, gloss=0.3)

    def png(self, w=None, h=None) -> bytes:
        out = io.BytesIO()
        self.im.convert("RGB").resize((w or self.w, h or self.h), Image.Resampling.LANCZOS).save(out, "PNG", optimize=True)
        return out.getvalue()


# ============================================================ баннер-заголовок
def _wrap(c: Canvas, title: str, size: int, maxw: int):
    words, lines, line = title.split(), [], ""
    for wd in words:
        cand = f"{line} {wd}".strip()
        if line and c.text_w(cand, size) > maxw:
            lines.append(line)
            line = wd
        else:
            line = cand
    if line:
        lines.append(line)
    if len(lines) > 2:
        lines = [lines[0], " ".join(lines[1:])]
    out = []
    for ln in lines[:2]:
        while c.text_w(ln, size) > maxw and len(ln) > 3:
            ln = ln[:-2].rstrip() + "…"
        out.append(ln)
    return out


def render_heading(title: str, eyebrow: str = "TWOROG  /  ORDER DESK") -> bytes:
    """Баннер 1200×280: выпуклая плита, утопленный «экран», медальон TW, заголовок с тиснением."""
    W, H = 1200, 280
    title = title or "TWOROG"
    c = Canvas(W, H, (20, 23, 28), (9, 10, 13))
    c.glow((-200, -260, 640, 300), (150, 166, 190), 46, 80)
    c.glow((760, 40, 1420, 460), (92, 112, 146), 30, 90)

    c.slab((22, 16, 1178, 258), 46, top=(112, 121, 138), bottom=(34, 38, 47))
    c.well((46, 40, 1154, 234), 32, top=(16, 19, 24), bottom=(31, 36, 44))
    c.waves((46, 40, 1154, 234), seed=len(title) * 37, alpha=120)

    # медальон
    cx, cy = 150, 137
    c.circle_slab(cx, cy, 142, top=(150, 160, 176), bottom=(40, 45, 55))
    c.circle_well(cx, cy, 112, top=(14, 16, 20), bottom=(34, 38, 46))
    c.text((cx, cy + 4), "TW", 50, fill=(236, 240, 246), anchor="m", shadow=(6, 8, 11))
    c.text((cx, cy + 34), "ORDERS", 13, fill=(122, 134, 152), anchor="m", spacing=2)

    # заголовок: одна строка 72px, иначе две по 54px
    x0, maxw = 252, 1154 - 40 - 252
    if c.text_w(title, 72) <= maxw:
        size, lines = 72, [title]
    else:
        size = 54
        lines = _wrap(c, title, size, maxw)
    c.text((x0, 92 if len(lines) == 1 else 76), eyebrow.upper(), 17, fill=(142, 156, 176), spacing=3)
    base = 166 if len(lines) == 1 else 138
    for ln in lines:
        c.text((x0, base), ln, size, fill=INK, shadow=(8, 10, 14))
        base += size + 6
    if len(lines) == 1:                                  # акцентная рельса под однострочным заголовком
        c.slab((x0, 194, x0 + 120, 201), 4, top=(214, 222, 234), bottom=(128, 140, 158), shadow=False, gloss=0.3)
    return c.png()


# ============================================================ карточка профиля
def render_profile(*, user_id, name, username, rank, orders, turnover, best, days, frame_days,
                   avatar, next_name, progress, currency, fmt) -> bytes:
    W, H = 1200, 660
    c = Canvas(W, H, (22, 25, 30), (8, 9, 12))
    c.glow((-180, 60, 600, 620), (160, 172, 194), 40, 90)
    c.glow((700, -240, 1380, 240), (96, 118, 150), 28, 100)

    # рама-плита и утопленный «экран»
    c.slab((24, 20, 1176, 634), 52, top=(106, 114, 130), bottom=(30, 34, 42), depth=1.2)
    c.well((50, 46, 1150, 608), 36, top=(17, 20, 25), bottom=(32, 36, 44))
    c.waves((50, 46, 1150, 608), seed=user_id, alpha=105, n=22)

    # аватар: металлическое кольцо -> лунка -> фото
    framed = days >= frame_days
    cx, cy = 252, 330
    ring_t, ring_b = (SILVER_T, SILVER_B) if framed else ((92, 100, 114), (30, 34, 42))
    if framed:
        c.glow((cx - 190, cy - 190, cx + 190, cy + 190), (235, 240, 248), 70, 26)
    c.circle_slab(cx, cy, 334, top=ring_t, bottom=ring_b)
    c.circle_well(cx, cy, 300, top=(12, 14, 18), bottom=(30, 34, 41), depth=1.3)
    d_av = c.s(280)
    if avatar:
        try:
            src = Image.open(io.BytesIO(avatar)).convert("RGBA")
            m = min(src.size)
            src = src.crop(((src.width - m) // 2, (src.height - m) // 2,
                            (src.width + m) // 2, (src.height + m) // 2)).resize((d_av, d_av), Image.Resampling.LANCZOS)
        except Exception:
            src = None
    else:
        src = None
    if src is None:
        src = _vgrad(d_av, d_av, (62, 68, 80), (30, 34, 42)).convert("RGBA")
        ImageDraw.Draw(src).text((d_av // 2, d_av // 2), (name or "?")[:1].upper(), font=_font(c.s(150), True),
                                 fill=(232, 236, 242), anchor="mm")
    mask = Image.new("L", (d_av * 2, d_av * 2), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, d_av * 2 - 1, d_av * 2 - 1), fill=255)
    mask = mask.resize((d_av, d_av), Image.Resampling.LANCZOS)
    src.putalpha(mask)
    # стеклянный блик и внутренняя тень по краю фото
    gl = Image.new("RGBA", (d_av, d_av), (255, 255, 255, 0))
    gl.putalpha(ImageChops.multiply(_alpha_ramp(d_av, d_av, 70, 0, 0.0, 0.5), mask))
    src.alpha_composite(gl)
    rim = Image.new("L", (d_av, d_av), 0)
    ImageDraw.Draw(rim).ellipse((0, 0, d_av - 1, d_av - 1), outline=255, width=c.s(5))
    shade = Image.new("RGBA", (d_av, d_av), (0, 0, 0, 0))
    shade.putalpha(rim.filter(ImageFilter.GaussianBlur(c.s(4))).point(lambda v: v * 2 // 3))
    src.alpha_composite(shade)
    c._put(src, c.s(cx) - d_av // 2, c.s(cy) - d_av // 2)
    if framed:                                           # значок «рамка открыта»
        bx, by = cx + 118, cy + 118
        c.circle_slab(bx, by, 62, top=SILVER_T, bottom=SILVER_B)
        d = ImageDraw.Draw(c.im)
        d.line([(c.s(bx - 14), c.s(by + 1)), (c.s(bx - 4), c.s(by + 11)), (c.s(bx + 15), c.s(by - 11))],
               fill=(30, 33, 39), width=c.s(7), joint="curve")

    # правая колонка
    x0, x1 = 470, 1112
    c.text((x0, 92), "TWARAGA  /  ПРОФИЛЬ", 18, fill=MUTED, spacing=3.5)
    nm, nsize = c.fit(name or "Участник", 66, x1 - x0, min_size=36)
    c.text((x0, 160), nm, nsize, fill=INK, shadow=(7, 9, 12))
    if username:
        c.text((x0, 204), "@" + username, 28, fill=(168, 176, 190), bold=False)

    # статус — выпуклая серебряная плашка
    rt, rsize = c.fit(rank, 27, 460, min_size=18)
    pw = int(c.text_w(rt, rsize)) + 56
    c.slab((x0, 230, x0 + pw, 286), 28, top=SILVER_T, bottom=SILVER_B, gloss=0.4, rim=(255, 255, 255))
    c.text((x0 + 28, 266), rt, rsize, fill=(24, 27, 33))

    # три показателя — утопленные плашки
    gap, wcell = 18, (x1 - x0 - 36) / 3
    for i, (label, value) in enumerate([("ОРДЕРОВ", str(orders)), (f"ОБОРОТ · {currency}", fmt(turnover)),
                                        ("ЛУЧШИЙ ОРДЕР", fmt(best))]):
        bx = x0 + i * (wcell + gap)
        c.well((bx, 318, bx + wcell, 424), 24, depth=1.1)
        v, vs = c.fit(value, 44, wcell - 28, min_size=22)
        c.text((bx + wcell / 2, 376), v, vs, fill=INK, anchor="m", shadow=(6, 8, 11))
        c.text((bx + wcell / 2, 408), label, 13, fill=MUTED, anchor="m", spacing=2)

    # прогресс — желобок с объёмной заливкой
    p = max(0.0, min(1.0, float(progress))) if next_name else 1.0
    c.text((x0, 470), ("До " + next_name) if next_name else "Максимальный статус", 22, fill=(200, 207, 218), bold=False)
    c.text((x1, 470), f"{round(p * 100)}%", 22, fill=INK, anchor="r")
    c.well((x0, 488, x1, 514), 13, top=(10, 12, 15), bottom=(26, 30, 36), depth=1.3)
    fw = (x1 - x0 - 8) * p
    if fw >= 18:
        c.slab((x0 + 4, 492, x0 + 4 + fw, 510), 9, top=(246, 248, 251), bottom=(150, 158, 170),
               shadow=False, gloss=0.35, rim=(255, 255, 255))

    # подвал — маленькая утопленная плашка
    foot = "Рамка активности открыта" if framed else f"До рамки: {min(days, frame_days)}/{frame_days} активных дней"
    fw2 = c.text_w(foot, 18, False) + 54
    c.well((x0, 540, x0 + fw2, 580), 20, depth=0.9)
    c.dot(x0 + 24, 560, 6, SILVER_T if framed else (96, 104, 118), SILVER_B if framed else (52, 58, 68))
    c.text((x0 + 42, 566), foot, 18, fill=(176, 184, 196), bold=False)
    return c.png()
