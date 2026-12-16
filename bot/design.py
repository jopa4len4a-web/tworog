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


def _grain(c: Canvas, strength: float = 0.035, seed: int = 23):
    """Deterministic fine photographic grain, generated small to keep rendering cheap."""
    import random
    width, height = max(1, c.w // 3), max(1, c.h // 3)
    rng = random.Random(seed)
    small = Image.new("L", (width, height))
    small.putdata([rng.randrange(256) for _ in range(width * height)])
    noise = small.resize(c.im.size, Image.Resampling.BILINEAR).convert("RGB")
    base = c.im.convert("RGB")
    c.im = Image.blend(base, noise, strength).convert("RGBA")


def _metal_text(c: Canvas, center_x: float, baseline_y: float, value: str,
                size: int, weight: int = 800, max_width: float | None = None):
    """Raised brushed-chrome lettering: extrusion, bevel edge and a cool silver face."""
    value = str(value or "")
    if not value:
        return
    if max_width:
        value, size = c.fit(value, size, max_width, min_size=max(22, int(size * .56)), weight=weight)
    font = c.font(size, True, weight)
    probe = ImageDraw.Draw(c.im)
    bbox = probe.textbbox((0, 0), value, font=font, anchor="ls")
    pad = c.s(9)
    w = max(1, bbox[2] - bbox[0] + pad * 2)
    h = max(1, bbox[3] - bbox[1] + pad * 2)
    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    md.text((pad - bbox[0], pad - bbox[1]), value, font=font, fill=255, anchor="ls")
    x = c.s(center_x) - w // 2
    y = c.s(baseline_y) + bbox[1] - pad
    # Dark extrusion gives the letters a real machined edge instead of a flat bold fill.
    extruded = Image.new("L", (w, h), 0)
    extruded.paste(mask, (0, c.s(5)))
    shadow = Image.new("RGBA", (w, h), (4, 6, 10, 0))
    shadow.putalpha(extruded.point(lambda p: int(p * .78)))
    c._put(shadow, x + c.s(1), y + c.s(2))
    face = _vgrad(w, h, (255, 255, 255), (112, 124, 143)).convert("RGBA")
    face.putalpha(mask)
    # A narrow upper highlight and darker lower bevel create a polished metal read.
    highlight = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    hi_alpha = ImageChops.multiply(mask, _alpha_ramp(w, h, 125, 0, 0.0, .42))
    highlight.putalpha(hi_alpha)
    face.alpha_composite(highlight)
    edge = Image.new("RGBA", (w, h), (29, 36, 47, 0))
    edge_alpha = ImageChops.multiply(mask, _alpha_ramp(w, h, 0, 72, .58, 1.0))
    edge.putalpha(edge_alpha)
    face.alpha_composite(edge)
    c._put(face, x, y)


def _frame_details(c: Canvas, inset: int = 48):
    """Sparse engraved corner marks and an inset hairline."""
    d = ImageDraw.Draw(c.im)
    x1, y1, x2, y2 = inset, inset, c.w - inset, c.h - inset
    col = (169, 181, 199, 52)
    for x, y, sx, sy in ((x1, y1, 1, 1), (x2, y1, -1, 1),
                         (x1, y2, 1, -1), (x2, y2, -1, -1)):
        d.line((c.s(x), c.s(y), c.s(x + sx * 34), c.s(y)), fill=col, width=c.s(2))
        d.line((c.s(x), c.s(y), c.s(x), c.s(y + sy * 34)), fill=col, width=c.s(2))
    d.rounded_rectangle(c._box((inset, inset, c.w-inset, c.h-inset)),
                        radius=c.s(24), outline=(151, 163, 181, 28), width=c.s(1))


def _orbit(c: Canvas, cx: int, cy: int, radius: int):
    """C4D-inspired concentric machined rings with restrained specular accents."""
    d = ImageDraw.Draw(c.im)
    for r, color, width in (
        (radius, (196, 207, 222, 125), 3),
        (radius-9, (53, 63, 78, 230), 4),
        (radius-15, (133, 147, 167, 75), 1),
        (radius-26, (124, 139, 160, 38), 1),
    ):
        d.ellipse((c.s(cx-r), c.s(cy-r), c.s(cx+r), c.s(cy+r)),
                  outline=color, width=c.s(width))
    d.arc(c._box((cx-radius-8, cy-radius-8, cx+radius+8, cy+radius+8)),
          205, 320, fill=(244, 247, 252, 185), width=c.s(3))
    d.arc(c._box((cx-radius-8, cy-radius-8, cx+radius+8, cy+radius+8)),
          25, 145, fill=(82, 96, 117, 150), width=c.s(2))
    for angle in range(0, 360, 15):
        a = math.radians(angle)
        r0, r1 = radius-20, radius-12
        d.line((c.s(cx+math.cos(a)*r0), c.s(cy+math.sin(a)*r0),
                c.s(cx+math.cos(a)*r1), c.s(cy+math.sin(a)*r1)),
               fill=(181, 193, 211, 74), width=c.s(1))


def render_heading(title: str, eyebrow: str = "TWOROG  /  ORDER DESK") -> bytes:
    """Premium 1080×560 title plate: cinematic graphite, machined chrome and display type."""
    W, H = 1080, 560
    title = title or "TWOROG"
    c = Canvas(W, H, (17, 19, 24), (4, 6, 10))
    c.glow((-180, -120, 520, 520), (104, 119, 145), 42, 155)
    c.glow((520, 40, 1180, 660), (68, 84, 111), 28, 150)
    c.slab((18, 18, 1062, 542), 38, top=(100, 108, 122), bottom=(17, 20, 27), depth=1.15)
    c.well((34, 34, 1046, 526), 27, top=(8, 10, 14), bottom=(17, 21, 29))
    _grain(c, .045, 31)
    _frame_details(c, 52)
    d = ImageDraw.Draw(c.im)

    # Left-side dimensional TW medallion, built as stacked metal rings.
    mx, my = 245, 280
    c.glow((mx-190, my-190, mx+190, my+190), (167, 185, 211), 58, 52)
    _orbit(c, mx, my, 151)
    c.circle_slab(mx, my, 242, top=(225, 231, 240), bottom=(48, 57, 72), depth=1.3)
    c.circle_well(mx, my, 214, top=(7, 9, 14), bottom=(30, 38, 51), depth=1.15)
    _metal_text(c, mx, my+24, "TW", 94, 800, 190)
    d.arc(c._box((mx-98, my-98, mx+98, my+98)), 205, 335,
          fill=(212, 222, 237, 135), width=c.s(2))
    c.text((mx, 443), "PRIVATE / VERIFIED", 11, fill=(135, 151, 175),
           anchor="m", spacing=2.0, bold=False, weight=600)

    # Right editorial block: large chrome title, compact kicker and disciplined footer.
    xmid = 690
    c.text((xmid, 166), eyebrow.upper(), 13, fill=(153, 169, 192),
           anchor="m", spacing=2.3, bold=False, weight=600)
    lines = _wrap(c, title, 78, 650)
    if len(lines) == 1:
        _metal_text(c, xmid, 300, lines[0], 76, 800, 650)
        divider_y = 348
    else:
        _metal_text(c, xmid, 270, lines[0], 60, 800, 650)
        _metal_text(c, xmid, 340, lines[1], 60, 800, 650)
        divider_y = 378
    c.slab((xmid-74, divider_y, xmid+74, divider_y+5), 3,
           top=(242, 246, 252), bottom=(113, 132, 158), shadow=False, gloss=.35)
    c.text((xmid, 433), "TRUST  /  DEALS  /  REPUTATION", 13,
           fill=(166, 177, 193), anchor="m", bold=False, spacing=1.8, weight=500)
    c.text((xmid, 476), "TWOROG   •   PRIVATE ORDER SYSTEM", 10,
           fill=(101, 114, 134), anchor="m", bold=False, spacing=1.7, weight=500)
    return c.png(1080, 560)


def render_profile(*, user_id, name, username, rank, orders, turnover, best, days, frame_days,
                   avatar, next_name, progress, currency, fmt) -> bytes:
    """Premium 1080×1350 profile poster with chrome typography and a restrained 3D material system."""
    W, H = 1080, 1350
    c = Canvas(W, H, (12, 14, 18), (3, 4, 7))
    c.glow((-170, 60, 620, 780), (107, 121, 146), 36, 155)
    c.glow((490, 570, 1240, 1330), (73, 88, 113), 24, 170)
    c.slab((16, 16, 1064, 1334), 38, top=(100, 108, 122), bottom=(15, 18, 24), depth=1.2)
    c.well((33, 33, 1047, 1317), 27, top=(7, 9, 13), bottom=(15, 18, 24))
    _grain(c, .04, 47)
    _frame_details(c, 48)
    d = ImageDraw.Draw(c.im)

    # Large, quiet brand signature; not a generic header bar.
    _metal_text(c, 540, 91, "TWOROG", 34, 800, 500)
    c.text((540, 119), "PRIVATE ORDER SYSTEM   /   MEMBER CARD", 10,
           fill=(126, 140, 160), anchor="m", spacing=2.0, bold=False, weight=600)
    d.line((c.s(260), c.s(145), c.s(820), c.s(145)),
           fill=(168, 181, 199, 65), width=c.s(1))

    # Portrait stage with machined rings, orbit ticks and a soft studio key light.
    cx, cy, avd = 540, 300, 174
    c.glow((cx-155, cy-155, cx+155, cy+155), (187, 201, 222), 54, 46)
    _orbit(c, cx, cy, 128)
    c.circle_slab(cx, cy, 224, top=(234, 238, 245), bottom=(42, 51, 66), depth=1.3)
    c.circle_well(cx, cy, 202, top=(6, 8, 12), bottom=(28, 35, 46), depth=1.1)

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
        src = _vgrad(c.s(avd), c.s(avd), (74, 83, 98), (13, 17, 24)).convert("RGBA")
        ImageDraw.Draw(src).text((c.s(avd)//2, c.s(avd)//2), (name or "?")[:1].upper(),
                                 font=_font(c.s(92), True, 800), fill=(238, 242, 248), anchor="mm")
    avatar_mask = Image.new("L", src.size, 0)
    ImageDraw.Draw(avatar_mask).ellipse((0, 0, src.width-1, src.height-1), fill=255)
    src.putalpha(avatar_mask)
    c._put(src, c.s(cx-avd/2), c.s(cy-avd/2))

    # Online marker is a small enamel detail integrated into the portrait rim.
    c.circle_slab(cx+77, cy+78, 34, top=(242, 246, 250), bottom=(103, 116, 135), depth=.75)
    d.ellipse((c.s(cx+69), c.s(cy+70), c.s(cx+85), c.s(cy+86)),
              fill=(108, 170, 132), outline=(28, 47, 38), width=c.s(2))

    nm, nsz = c.fit(name or "Участник", 62, 900, min_size=34, weight=800)
    _metal_text(c, 540, 520, nm, nsz, 800, 900)
    if username:
        un, usz = c.fit("@"+username, 24, 780, bold=False, min_size=18, weight=500)
        c.text((540, 557), un, usz, fill=(172, 182, 198),
               anchor="m", bold=False, weight=500)
    c.text((540, 586), f"ID  /  {user_id}", 13, fill=(116, 130, 151),
           anchor="m", spacing=1.5, bold=False, weight=500)

    # Rank plate: one bespoke metallic tag, not a row of generic UI chips.
    c.slab((350, 610, 730, 674), 17, top=(129, 139, 155), bottom=(27, 33, 43),
           depth=.95, gloss=.28, rim=(198, 207, 220))
    d.line((c.s(380), c.s(642), c.s(430), c.s(642)),
           fill=(234, 239, 246, 120), width=c.s(2))
    rt, rsz = c.fit(rank or "Без ранга", 24, 250, min_size=19, weight=750)
    c.text((555, 651), rt, rsz, fill=(246, 248, 251), anchor="m", weight=750)
    d.line((c.s(650), c.s(642), c.s(700), c.s(642)),
           fill=(234, 239, 246, 120), width=c.s(2))

    # One wide glass-metal statistics panel with three columns and large numeric display.
    c.text((540, 728), "01  /  PROFILE STATISTICS", 12, fill=(155, 169, 190),
           anchor="m", spacing=2.0, bold=False, weight=600)
    c.slab((58, 758, 1022, 948), 24, top=(72, 79, 91), bottom=(13, 16, 22),
           depth=1.0, gloss=.12, rim=(139, 151, 169))
    c.well((72, 772, 1008, 934), 17, top=(9, 12, 17), bottom=(20, 25, 33), depth=.65)
    gap, left, cellw = 16, 88, (904-32)/3
    cells = [
        ("ОРДЕРА", str(orders)),
        ("ОБОРОТ", fmt(turnover)),
        ("ЛУЧШАЯ СДЕЛКА", fmt(best)),
    ]
    for i, (label, value) in enumerate(cells):
        bx = left + i*(cellw+gap)
        if i:
            d.line((c.s(bx-8), c.s(797), c.s(bx-8), c.s(908)),
                   fill=(145, 159, 180, 45), width=c.s(1))
        c.text((bx+cellw/2, 824), label, 12, fill=(150, 163, 182),
               anchor="m", spacing=1.3, bold=False, weight=600)
        val, vs = c.fit(value, 48, cellw-22, min_size=24, weight=800)
        _metal_text(c, bx+cellw/2, 894, val, vs, 800, cellw-22)

    # Progress is presented as a single instrument panel, with a machined fill track.
    c.text((540, 1002), "02  /  RANK PROGRESS", 12, fill=(155, 169, 190),
           anchor="m", spacing=2.0, bold=False, weight=600)
    c.slab((94, 1028, 986, 1160), 22, top=(64, 71, 83), bottom=(12, 15, 21),
           depth=.9, gloss=.1, rim=(126, 139, 157))
    c.text((540, 1065), "ПРОГРЕСС РАНГА", 17, fill=(231, 236, 244),
           anchor="m", spacing=1.5, weight=750)
    p = max(0.0, min(1.0, float(progress or 0.0))) if next_name else 1.0
    c.text((540, 1096), f"{round(p*100)}%", 21, fill=(246, 248, 251),
           anchor="m", weight=800)
    c.well((170, 1110, 910, 1136), 13, top=(4, 6, 9), bottom=(34, 40, 49), depth=1.0)
    fw = max(0, (740-8)*p)
    if fw >= 12:
        c.slab((174, 1114, 174+fw, 1132), 9, top=(250, 252, 255),
               bottom=(128, 143, 165), shadow=False, gloss=.35, rim=(255, 255, 255))
    nxt = ("ДО СЛЕДУЮЩЕГО РАНГА  /  " + str(next_name)) if next_name else "МАКСИМАЛЬНЫЙ РАНГ ДОСТИГНУТ"
    nxt, nsz = c.fit(nxt, 13, 780, bold=False, min_size=11, weight=500)
    c.text((540, 1150), nxt, nsz, fill=(164, 176, 193),
           anchor="m", bold=False, spacing=.5, weight=500)

    # Activity is a clean seven-day dial, separated from the financial figures.
    c.text((540, 1205), "03  /  ACTIVITY", 12, fill=(155, 169, 190),
           anchor="m", spacing=2.0, bold=False, weight=600)
    required_days = max(1, min(7, int(frame_days or 7)))
    active_days = max(0, min(required_days, int(days or 0)))
    c.text((540, 1244), f"{active_days}  /  {required_days} DAYS ACTIVE", 15,
           fill=(225, 231, 240), anchor="m", spacing=1.0, weight=650)
    start_x = 540 - (required_days-1)*34
    for i in range(required_days):
        x = start_x + i*68
        active = i < active_days
        c.circle_slab(x, 1273, 17,
                      top=(240, 244, 250) if active else (72, 81, 96),
                      bottom=(122, 137, 158) if active else (25, 31, 40),
                      shadow=False, gloss=.24)
    d.line((c.s(220), c.s(1305), c.s(860), c.s(1305)),
           fill=(135, 148, 168, 55), width=c.s(1))
    c.text((540, 1321), "TWOROG  /  TRUST • DEALS • REPUTATION", 10,
           fill=(111, 125, 146), anchor="m", spacing=1.4, bold=False, weight=500)
    return c.png(1080, 1350)
