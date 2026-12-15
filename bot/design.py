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
    """Телефонный формат 1080×560: editorial-заголовок с типографикой и микро-графикой."""
    W, H = 1080, 560
    title = title or "TWOROG"
    c = Canvas(W, H, (18, 21, 27), (7, 9, 13))
    c.glow((500, -180, 1180, 520), (91, 119, 158), 54, 110)
    c.glow((-180, 250, 520, 760), (105, 117, 139), 26, 120)
    c.slab((24, 22, 1056, 538), 42, top=(83, 92, 108), bottom=(21, 25, 33), depth=1.15)
    c.well((43, 41, 1037, 519), 30, top=(13, 16, 22), bottom=(25, 30, 39))
    # Фоновая инженерная сетка и координатные отметки.
    d = ImageDraw.Draw(c.im)
    for x in range(75, 1030, 44):
        d.line((c.s(x), c.s(58), c.s(x), c.s(502)), fill=(105, 120, 143, 17), width=c.s(1))
    for y in range(78, 510, 44):
        d.line((c.s(58), c.s(y), c.s(1022), c.s(y)), fill=(105, 120, 143, 14), width=c.s(1))
    # Крупная декоративная орбита справа.
    for box, col, width in [
        ((710, 65, 1120, 475), (129, 151, 181, 52), 2),
        ((760, 115, 1070, 425), (129, 151, 181, 34), 1),
        ((810, 165, 1020, 375), (190, 202, 219, 22), 1),
    ]:
        d.arc(c._box(box), 205, 335, fill=col, width=c.s(width))
    # Монограмма с многослойной кромкой.
    cx, cy = 190, 280
    c.glow((cx-150, cy-150, cx+150, cy+150), (177, 194, 219), 55, 38)
    c.circle_slab(cx, cy, 238, top=(177, 188, 204), bottom=(48, 57, 72), depth=1.25)
    c.circle_well(cx, cy, 204, top=(11, 14, 20), bottom=(35, 43, 55), depth=1.2)
    c.text((cx, cy-5), "TW", 76, fill=(239, 243, 249), anchor="m", shadow=(5, 7, 11))
    c.text((cx, cy+55), "PRIVATE ORDER SYSTEM", 11, fill=(145, 161, 183), anchor="m", spacing=1.7)
    # Типографическая зона.
    x0 = 360
    c.text((x0, 170), eyebrow.upper(), 17, fill=(153, 170, 193), spacing=3.0, bold=False)
    lines = _wrap(c, title, 70, 610)
    size = 70 if len(lines) == 1 else 58
    base = 278 if len(lines) == 1 else 246
    for line in lines:
        fitted, fs = c.fit(line, size, 620, min_size=38)
        c.text((x0, base), fitted, fs, fill=(246, 247, 250), shadow=(6, 8, 13))
        base += fs + 12
    c.slab((x0, 345 if len(lines) == 1 else 382, x0+150, 352 if len(lines) == 1 else 389),
           4, top=(220, 228, 239), bottom=(115, 134, 160), shadow=False, gloss=0.25)
    c.text((x0, 430), "TRUST  •  DEALS  •  REPUTATION", 15, fill=(139, 151, 169), bold=False, spacing=2.2)
    # Микро-подписи и маркеры по краям.
    c.text((68, 486), "EST.  /  TWOROG", 11, fill=(106, 119, 139), spacing=1.8, bold=False)
    c.text((1010, 486), "01 — 04", 11, fill=(106, 119, 139), anchor="r", spacing=1.5, bold=False)
    return c.png()


def render_profile(*, user_id, name, username, rank, orders, turnover, best, days, frame_days,
                   avatar, next_name, progress, currency, fmt) -> bytes:
    """Портретная карточка 4:5 для Telegram: читается на телефоне без увеличения."""
    W, H = 1080, 1350
    c = Canvas(W, H, (19, 22, 29), (7, 9, 14))
    c.glow((-180, -80, 650, 670), (105, 126, 158), 45, 115)
    c.glow((620, 480, 1280, 1120), (76, 96, 128), 28, 125)
    c.slab((24, 22, 1056, 1328), 46, top=(83, 92, 108), bottom=(19, 23, 31), depth=1.2)
    c.well((44, 42, 1036, 1308), 32, top=(13, 16, 22), bottom=(24, 29, 38))
    # Мелкая техническая сетка, точки и диагональные линии — фон не пустой, но не спорит с данными.
    d = ImageDraw.Draw(c.im)
    for x in range(68, 1020, 48):
        d.line((c.s(x), c.s(60), c.s(x), c.s(1290)), fill=(111, 128, 153, 13), width=c.s(1))
    for y in range(82, 1290, 48):
        d.line((c.s(62), c.s(y), c.s(1018), c.s(y)), fill=(111, 128, 153, 12), width=c.s(1))
    for x in range(86, 1000, 76):
        for y in (92, 1240):
            c.dot(x, y, 4.5, (116, 135, 160), (55, 67, 84))
    # Верхняя редакционная строка.
    c.text((82, 104), "TWOROG", 21, fill=(225, 231, 240), spacing=4, bold=True)
    c.text((998, 104), "MEMBER PROFILE  /  001", 13, fill=(125, 141, 164), anchor="r", spacing=1.8, bold=False)
    d.line((c.s(82), c.s(132), c.s(998), c.s(132)), fill=(118, 135, 159, 95), width=c.s(1))
    # Орбитальная графика за аватаром.
    d.arc(c._box((335, 155, 745, 565)), 195, 345, fill=(157, 177, 205, 105), width=c.s(2))
    d.arc(c._box((365, 185, 715, 535)), 18, 160, fill=(116, 137, 166, 70), width=c.s(1))
    framed = days >= frame_days
    cx, cy = 540, 365
    ring_t, ring_b = (SILVER_T, SILVER_B) if framed else ((115, 130, 151), (39, 48, 62))
    c.glow((cx-190, cy-190, cx+190, cy+190), (177, 195, 221), 55 if framed else 32, 34)
    c.circle_slab(cx, cy, 318, top=ring_t, bottom=ring_b, depth=1.2)
    c.circle_well(cx, cy, 286, top=(9, 12, 17), bottom=(31, 39, 51), depth=1.25)
    d_av = c.s(266)
    if avatar:
        try:
            src = Image.open(io.BytesIO(avatar)).convert("RGBA")
            m = min(src.size)
            src = src.crop(((src.width-m)//2, (src.height-m)//2, (src.width+m)//2, (src.height+m)//2))
            src = src.resize((d_av, d_av), Image.Resampling.LANCZOS)
        except Exception:
            src = None
    else:
        src = None
    if src is None:
        src = _vgrad(d_av, d_av, (68, 80, 99), (24, 31, 43)).convert("RGBA")
        ImageDraw.Draw(src).text((d_av//2, d_av//2), (name or "?")[:1].upper(),
                                 font=_font(c.s(150), True), fill=(235, 240, 247), anchor="mm")
    mask = Image.new("L", (d_av*2, d_av*2), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, d_av*2-1, d_av*2-1), fill=255)
    mask = mask.resize((d_av, d_av), Image.Resampling.LANCZOS)
    src.putalpha(mask)
    gl = Image.new("RGBA", (d_av, d_av), (255, 255, 255, 0))
    gl.putalpha(ImageChops.multiply(_alpha_ramp(d_av, d_av, 62, 0, 0.0, 0.48), mask))
    src.alpha_composite(gl)
    c._put(src, c.s(cx)-d_av//2, c.s(cy)-d_av//2)
    # Маленький статусный индикатор на кольце.
    c.circle_slab(cx+116, cy+116, 58, top=(224, 231, 241), bottom=(111, 128, 151), depth=0.7)
    d.ellipse((c.s(cx+101), c.s(cy+101), c.s(cx+131), c.s(cy+131)), fill=(29, 39, 52))
    d.line((c.s(cx+106), c.s(cy+116), c.s(cx+114), c.s(cy+124), c.s(cx+128), c.s(cy+107)),
           fill=(225, 233, 244), width=c.s(4), joint="curve")
    # Имя и статус — центрированная типографическая композиция.
    nm, nsize = c.fit(name or "Участник", 64, 900, min_size=38)
    c.text((540, 604), nm, nsize, fill=(247, 248, 251), anchor="m", shadow=(7, 9, 13))
    if username:
        un, _ = c.fit("@"+username, 31, 820, bold=False, min_size=22)
        c.text((540, 654), un, 31, fill=(159, 172, 192), anchor="m", bold=False)
    rt, rsize = c.fit(rank, 25, 700, min_size=18)
    pw = min(780, int(c.text_w(rt, rsize))+92)
    c.slab((540-pw/2, 692, 540+pw/2, 754), 28,
           top=(190, 201, 216), bottom=(105, 121, 143), gloss=0.34, rim=(235, 241, 248))
    c.text((540, 731), rt, rsize, fill=(20, 27, 37), anchor="m")
    # Разделитель с индексом секции.
    c.text((82, 814), "01", 18, fill=(161, 178, 202), spacing=1.5)
    c.text((126, 814), "ACTIVITY OVERVIEW", 15, fill=(133, 149, 173), spacing=2.4, bold=False)
    d.line((c.s(82), c.s(836), c.s(998), c.s(836)), fill=(104, 122, 147, 80), width=c.s(1))
    # Три одинаковые метрики — большие цифры, подписи с нормальным контрастом.
    gap, left, cellw = 16, 82, (916-32)/3
    cells = [
        ("01 / ORDERS", str(orders)),
        (f"02 / TURNOVER · {currency}", fmt(turnover)),
        ("03 / BEST DEAL", fmt(best)),
    ]
    for i, (label, value) in enumerate(cells):
        bx = left + i*(cellw+gap)
        c.slab((bx, 868, bx+cellw, 1030), 23,
               top=(55, 65, 80), bottom=(22, 29, 40), depth=0.75, gloss=0.12, rim=(92, 108, 130))
        c.text((bx+22, 908), label, 12, fill=(151, 167, 190), spacing=1.2, bold=False)
        val, vs = c.fit(value, 42, cellw-36, min_size=22)
        c.text((bx+cellw/2, 979), val, vs, fill=(244, 247, 251), anchor="m", shadow=(5, 7, 10))
    # Прогресс до следующего ранга — самостоятельный широкий блок.
    p = max(0.0, min(1.0, float(progress))) if next_name else 1.0
    c.text((82, 1092), "02", 18, fill=(161, 178, 202), spacing=1.5)
    c.text((126, 1092), "RANK PROGRESSION", 15, fill=(133, 149, 173), spacing=2.4, bold=False)
    c.text((998, 1092), f"{round(p*100)}%", 23, fill=(235, 240, 247), anchor="r")
    c.well((82, 1114, 998, 1146), 16, top=(8, 11, 16), bottom=(29, 37, 49), depth=1.2)
    fw = max(0, (916-8)*p)
    if fw >= 14:
        c.slab((86, 1118, 86+fw, 1142), 12, top=(231, 237, 246), bottom=(133, 151, 177),
               shadow=False, gloss=0.3, rim=(244, 247, 251))
    nxt = ("До " + next_name) if next_name else "Максимальный статус достигнут"
    nxt, _ = c.fit(nxt, 21, 910, bold=False, min_size=16)
    c.text((82, 1190), nxt, 21, fill=(190, 201, 216), bold=False)
    # Нижний информационный бейдж.
    foot = "Рамка активности открыта" if framed else f"Активность: {min(days, frame_days)} / {frame_days} дней до рамки"
    foot, _ = c.fit(foot, 18, 850, bold=False, min_size=15)
    c.well((82, 1220, 998, 1272), 18, depth=0.8)
    c.dot(110, 1246, 6, SILVER_T if framed else (110, 128, 153), SILVER_B if framed else (48, 60, 78))
    c.text((136, 1254), foot, 18, fill=(176, 190, 209), bold=False)
    c.text((82, 1294), "TWOROG  /  PRIVATE ORDER SYSTEM", 11, fill=(100, 116, 139), spacing=1.7, bold=False)
    c.text((998, 1294), f"ID  {user_id}", 11, fill=(100, 116, 139), anchor="r", spacing=1.2, bold=False)
    return c.png()


