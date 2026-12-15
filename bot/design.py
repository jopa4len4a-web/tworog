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


@lru_cache(maxsize=96)
def _font(px: int, bold: bool = True, weight: int | None = None):
    try:
        return fonts.load(px, bold=bold, weight=weight)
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
    def font(self, size, bold=True, weight=None):
        return _font(self.s(size), bold, weight)

    def text_w(self, txt, size, bold=True, spacing=0.0, weight=None):
        d = ImageDraw.Draw(self.im)
        return d.textlength(txt, font=self.font(size, bold, weight)) / SS + spacing * max(0, len(txt) - 1)

    def text(self, xy, txt, size, fill=INK, bold=True, anchor="l", spacing=0.0, shadow=None, weight=None):
        d = ImageDraw.Draw(self.im)
        f = self.font(size, bold, weight)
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

    def fit(self, txt, size, maxw, bold=True, min_size=26, weight=None):
        while self.text_w(txt, size, bold, weight=weight) > maxw and size > min_size:
            size -= 2
        while txt and self.text_w(txt, size, bold, weight=weight) > maxw:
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
    c.text((x0, 166), eyebrow.upper(), 15, fill=(153, 170, 193),
           spacing=2.4, bold=False, weight=500)
    lines = _wrap(c, title, 70, 610)
    size = 68 if len(lines) == 1 else 56
    base = 276 if len(lines) == 1 else 244
    for line in lines:
        fitted, fs = c.fit(line, size, 620, min_size=40, weight=750)
        c.text((x0, base), fitted, fs, fill=(246, 247, 250),
               shadow=(6, 8, 13), weight=750)
        base += fs + 14
    c.slab((x0, 345 if len(lines) == 1 else 382, x0+150, 352 if len(lines) == 1 else 389),
           4, top=(220, 228, 239), bottom=(115, 134, 160), shadow=False, gloss=0.25)
    c.text((x0, 430), "TRUST  •  DEALS  •  REPUTATION", 15, fill=(139, 151, 169), bold=False, spacing=2.2)
    # Микро-подписи и маркеры по краям.
    c.text((68, 486), "EST.  /  TWOROG", 11, fill=(106, 119, 139), spacing=1.8, bold=False)
    c.text((1010, 486), "01 — 04", 11, fill=(106, 119, 139), anchor="r", spacing=1.5, bold=False)
    return c.png()


def render_profile(*, user_id, name, username, rank, orders, turnover, best, days, frame_days,
                   avatar, next_name, progress, currency, fmt) -> bytes:
    """Профиль TWOROG в вертикальном формате 1080×1350, под Telegram photo."""
    W, H = 1080, 1350
    c = Canvas(W, H, (12, 13, 16), (4, 5, 7))
    # Тёмная фактура и холодные световые пятна.
    c.glow((-150, 40, 510, 760), (126, 139, 158), 34, 120)
    c.glow((680, 360, 1220, 1120), (93, 107, 126), 22, 130)
    c.slab((18, 18, 1062, 1332), 34, top=(83, 88, 98), bottom=(18, 20, 24), depth=1.1)
    c.well((34, 34, 1046, 1316), 25, top=(8, 9, 12), bottom=(18, 20, 24))
    # Тонкие координатные линии, дымчатые волны и металлические цепные звенья.
    d = ImageDraw.Draw(c.im)
    for x in range(58, 1040, 48):
        d.line((c.s(x), c.s(52), c.s(x), c.s(1298)), fill=(150, 160, 174, 9), width=c.s(1))
    for y in range(64, 1300, 48):
        d.line((c.s(48), c.s(y), c.s(1032), c.s(y)), fill=(150, 160, 174, 8), width=c.s(1))
    c.waves((40, 42, 1040, 1310), seed=31, color=(176, 184, 197), alpha=22, n=12)
    for cx, cy, angle in ((1010, 75, 0), (72, 1265, 0)):
        for j in range(4):
            x = cx + j * 24
            y = cy + j * 10
            d.ellipse((c.s(x-28), c.s(y-11), c.s(x+28), c.s(y+11)),
                      outline=(175, 184, 198, 45), width=c.s(5))
            d.ellipse((c.s(x-22), c.s(y-7), c.s(x+22), c.s(y+7)),
                      outline=(18, 21, 26, 220), width=c.s(3))
    # Верхняя часть: аватар слева, данные участника справа.
    c.text((70, 91), "TWOROG", 22, fill=(229, 232, 238), spacing=4.2)
    c.text((1010, 91), "MEMBER PROFILE", 13, fill=(135, 145, 160), anchor="r", spacing=2.1, bold=False)
    d.line((c.s(70), c.s(118), c.s(1010), c.s(118)), fill=(155, 164, 178, 80), width=c.s(1))
    cx, cy, avd = 235, 305, 268
    c.glow((cx-155, cy-155, cx+155, cy+155), (185, 196, 211), 48, 34)
    c.circle_slab(cx, cy, 304, top=(226, 231, 239), bottom=(51, 57, 67), depth=1.2)
    c.circle_well(cx, cy, 276, top=(7, 8, 11), bottom=(31, 34, 40), depth=1.15)
    src = None
    if avatar:
        try:
            src = Image.open(io.BytesIO(avatar)).convert("RGBA")
            side = min(src.size)
            src = src.crop(((src.width-side)//2, (src.height-side)//2,
                            (src.width+side)//2, (src.height+side)//2))
            src = src.resize((c.s(avd), c.s(avd)), Image.Resampling.LANCZOS)
        except Exception:
            src = None
    if src is None:
        src = _vgrad(c.s(avd), c.s(avd), (73, 80, 91), (18, 21, 27)).convert("RGBA")
        ImageDraw.Draw(src).text((c.s(avd)//2, c.s(avd)//2), (name or "?")[:1].upper(),
                                 font=_font(c.s(142), True), fill=(235, 238, 243), anchor="mm")
    avatar_mask = Image.new("L", src.size, 0)
    ImageDraw.Draw(avatar_mask).ellipse((0, 0, src.width-1, src.height-1), fill=255)
    src.putalpha(avatar_mask)
    c._put(src, c.s(cx-avd/2), c.s(cy-avd/2))
    # Статусная точка на ободе.
    c.circle_slab(cx+94, cy+104, 48, top=(242, 245, 249), bottom=(111, 121, 137), depth=.65)
    d.ellipse((c.s(cx+82), c.s(cy+92), c.s(cx+106), c.s(cy+116)), fill=(36, 48, 42))
    # Информация справа — имена не обрезаются до нечитаемого размера.
    nm, nsz = c.fit(name or "Участник", 46, 590, min_size=30, weight=750)
    c.text((430, 270), nm, nsz, fill=(246, 247, 250),
           shadow=(4, 5, 8), weight=750)
    if username:
        un, usz = c.fit("@"+username, 27, 560, bold=False, min_size=20, weight=450)
        c.text((432, 326), un, usz, fill=(165, 173, 185),
               bold=False, weight=450)
    d.line((c.s(430), c.s(356), c.s(1000), c.s(356)), fill=(145, 154, 168, 70), width=c.s(1))
    c.text((432, 397), "УЧАСТНИК TWOROG", 13, fill=(126, 138, 155), spacing=2.0, bold=False)
    c.text((432, 439), f"ID  {user_id}", 20, fill=(216, 221, 229), spacing=.8, bold=False)
    # Ранг — отдельная металлическая плашка.
    c.slab((300, 490, 780, 578), 22, top=(112, 119, 130), bottom=(32, 36, 43),
           depth=.9, gloss=.24, rim=(189, 196, 207))
    c.circle_slab(350, 534, 66, top=(205, 211, 220), bottom=(44, 49, 58), depth=.8)
    d.polygon([(c.s(350),c.s(507)),(c.s(372),c.s(534)),(c.s(350),c.s(561)),(c.s(328),c.s(534))],
              fill=(218, 224, 232), outline=(75, 83, 95))
    rt, rsz = c.fit(rank or "Без ранга", 29, 350, min_size=22, weight=700)
    c.text((405, 546), rt, rsz, fill=(244, 246, 249), weight=700)
    # Заголовок статистики.
    d.line((c.s(70), c.s(625), c.s(260), c.s(625)), fill=(160, 169, 183, 105), width=c.s(1))
    d.line((c.s(820), c.s(625), c.s(1010), c.s(625)), fill=(160, 169, 183, 105), width=c.s(1))
    c.text((540, 633), "АКТИВНОСТЬ ПРОФИЛЯ", 22, fill=(211, 216, 224), anchor="m", spacing=2.6)
    # Три статистические ячейки с читаемыми значениями.
    gap, left, cellw = 18, 62, (956-36)/3
    cells = [
        ("ОРДЕРА", str(orders)),
        ("ОБОРОТ", fmt(turnover)),
        ("ЛУЧШАЯ СДЕЛКА", fmt(best)),
    ]
    for i, (label, value) in enumerate(cells):
        bx = left + i*(cellw+gap)
        c.slab((bx, 682, bx+cellw, 846), 20,
               top=(59, 64, 73), bottom=(17, 20, 25), depth=.85,
               gloss=.16, rim=(130, 139, 153))
        c.text((bx+cellw/2, 728), label, 14, fill=(170, 179, 192),
               anchor="m", spacing=1.0, bold=False, weight=600)
        val, vs = c.fit(value, 40, cellw-30, min_size=24, weight=750)
        c.text((bx+cellw/2, 802), val, vs, fill=(246, 247, 250),
               anchor="m", shadow=(5, 6, 9), weight=750)
    # Прогресс ранга.
    c.slab((48, 875, 1032, 1060), 24, top=(47, 51, 59), bottom=(12, 14, 18),
           depth=.9, gloss=.1, rim=(119, 128, 142))
    c.text((92, 925), "ПРОГРЕСС РАНГА", 23, fill=(232, 235, 240), spacing=1.7)
    p = max(0.0, min(1.0, float(progress))) if next_name else 1.0
    c.text((984, 927), f"{round(p*100)}%", 27, fill=(237, 240, 245), anchor="r")
    c.well((92, 950, 984, 986), 17, top=(5, 6, 9), bottom=(35, 39, 46), depth=1.0)
    fw = max(0, (892-8)*p)
    if fw >= 14:
        c.slab((96, 954, 96+fw, 982), 13, top=(239, 242, 247), bottom=(125, 136, 152),
               shadow=False, gloss=.28, rim=(248, 249, 251))
    nxt = ("До следующего ранга: " + next_name) if next_name else "Максимальный ранг достигнут"
    nxt, nsz = c.fit(nxt, 21, 880, bold=False, min_size=16)
    c.text((94, 1030), nxt, nsz, fill=(185, 193, 205), bold=False)
    # Активность за последние дни: семь ячеек, заполненные по реальным дням.
    c.slab((245, 1090, 835, 1205), 22, top=(53, 58, 67), bottom=(15, 17, 22),
           depth=.8, gloss=.12, rim=(122, 131, 145))
    required_days = max(1, min(7, int(frame_days)))
    active_days = max(0, min(required_days, int(days)))
    c.text((540, 1128), f"АКТИВНОСТЬ  ·  {active_days} ИЗ {required_days} ДНЕЙ",
           16, fill=(210, 216, 225), anchor="m", spacing=.6,
           bold=False, weight=550)
    for i in range(7):
        x = 402 + i*46
        active = i < active_days
        c.circle_slab(x, 1173, 16,
                      top=(226, 232, 240) if active else (75, 80, 89),
                      bottom=(116, 126, 141) if active else (31, 34, 40),
                      shadow=False, gloss=.15)
    # Нижняя подпись и ID.
    d.line((c.s(70), c.s(1250), c.s(1010), c.s(1250)), fill=(135, 145, 159, 65), width=c.s(1))
    c.text((72, 1290), "TWOROG  /  PRIVATE ORDER SYSTEM", 13,
           fill=(135, 145, 159), spacing=1.8, bold=False)
    c.text((1008, 1290), f"ID  {user_id}", 13, fill=(135, 145, 159),
           anchor="r", spacing=1.2, bold=False)
    return c.png(1080, 1350)

