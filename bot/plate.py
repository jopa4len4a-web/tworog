"""TWOROG · процедурные карточки 1800×560 («чёрный камень + хром»).

Всё рисуется кодом, PNG из pictures/ не используются — они служат только визуальным ориентиром:
расколотый чёрный камень, угловые металлические рамки с фаской и штриховкой, хромовые цепи,
дым, блики-звёзды. Дополнительно у каждого типа карточки свой акцентный цвет и эмблема.

Только Pillow (без numpy). Тяжёлая «основа» (камень, рамки, цепи, дым) считается один раз
и кэшируется; на каждую карточку остаётся лишь эмблема и текст.
"""
from __future__ import annotations

import io
import math
import random
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import fonts

W, H = 1800, 560           # формат карточки
SS = 2                     # суперсэмплинг векторного слоя
M = 48                     # поле вокруг холста, чтобы фаска не «резалась» по краю

SILVER = ((0.0, (252, 253, 255)), (0.45, (178, 185, 197)), (1.0, (84, 90, 102)))
CHROME = ((0.0, (252, 253, 255)), (0.30, (176, 183, 196)), (0.50, (62, 66, 76)),
          (0.56, (148, 155, 168)), (1.0, (26, 28, 34)))
STEEL = ((0.0, (196, 202, 212)), (0.42, (116, 122, 134)), (1.0, (34, 37, 44)))
PLATE = ((0.0, (74, 78, 86)), (1.0, (20, 22, 26)))
DISC = ((0.0, (70, 75, 86)), (1.0, (14, 16, 20)))
INK = ((0.0, (255, 255, 255)), (1.0, (194, 202, 214)))
MUTED = (140, 150, 166)

# тип карточки -> (эмблема, акцент, подпись)
TEMPLATES = {
    "header":       ("mono",    (142, 170, 212), "ORDER DESK"),
    "success":      ("check",   (96, 216, 152),  "SUCCESS"),
    "error":        ("cross",   (240, 96, 96),   "ERROR"),
    "empty":        ("empty",   (150, 162, 180), "NOTHING HERE"),
    "rank_up":      ("chevron", (242, 198, 100), "RANK UP"),
    "loading":      ("glass",   (124, 176, 240), "PLEASE WAIT"),
    "achievements": ("star",    (242, 198, 100), "ACHIEVEMENTS"),
    "notification": ("bell",    (124, 176, 240), "NOTIFICATION"),
    "gift":         ("gift",    (228, 136, 208), "GIFT"),
    "giveaway":     ("crown",   (242, 154, 96),  "GIVEAWAY"),
    "stats":        ("bars",    (114, 198, 228), "STATISTICS"),
    "order":        ("doc",     (178, 190, 206), "ORDER"),
}


# ───────────────────────────── низкоуровневые помощники ─────────────────────────────
@lru_cache(maxsize=512)
def _grad(w: int, h: int, stops: tuple) -> Image.Image:
    strip = Image.new("RGB", (1, max(1, h)))
    px = strip.load()
    for y in range(max(1, h)):
        t = y / max(1, h - 1)
        col = stops[-1][1]
        for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
            if t <= t1:
                k = min(1.0, max(0.0, (t - t0) / max(1e-6, t1 - t0)))
                col = tuple(int(c0[i] + (c1[i] - c0[i]) * k) for i in range(3))
                break
        px[0, y] = col
    return strip.resize((max(1, w), max(1, h)), Image.Resampling.BILINEAR)


def _shift(m: Image.Image, dx: int, dy: int) -> Image.Image:
    out = Image.new("L", m.size, 0)
    out.paste(m, (dx, dy))
    return out


def _crop_box(dst, mask, pad):
    bb = mask.getbbox()
    if not bb:
        return None
    return (max(0, bb[0] - pad), max(0, bb[1] - pad),
            min(dst.width, bb[2] + pad), min(dst.height, bb[3] + pad))


def _paint(dst: Image.Image, mask: Image.Image, stops, d: int = 0, hl: int = 190, sh: int = 150,
           inset: bool = False, alpha: int = 255):
    """Залить маску вертикальным градиентом, при d>0 — с фаской (свет сверху-слева)."""
    box = _crop_box(dst, mask, d + 3)
    if not box:
        return
    m = mask.crop(box)
    w, h = m.size
    if alpha < 255:
        m = m.point(lambda v: v * alpha // 255)
    body = _grad(w, h, tuple(stops)).convert("RGBA")
    body.putalpha(m)
    if d > 0:
        lit = ImageChops.subtract(m, _shift(m, d, d)).filter(ImageFilter.GaussianBlur(d * 0.3))
        dark = ImageChops.subtract(m, _shift(m, -d, -d)).filter(ImageFilter.GaussianBlur(d * 0.3))
        if inset:
            lit, dark = dark, lit
        light = Image.new("RGBA", (w, h), (255, 255, 255, 0))
        light.putalpha(ImageChops.multiply(lit.point(lambda v: v * hl // 255), m))
        shade = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        shade.putalpha(ImageChops.multiply(dark.point(lambda v: v * sh // 255), m))
        body.alpha_composite(light)
        body.alpha_composite(shade)
    dst.alpha_composite(body, (box[0], box[1]))


def _solid(dst, mask, color, alpha=255, blur=0.0, dx=0, dy=0):
    """Залить маску цветом, при blur>0 — мягкое свечение/тень."""
    pad = int(blur * 3) + 2
    box = _crop_box(dst, mask, pad + max(abs(dx), abs(dy)))
    if not box:
        return
    m = mask.crop(box)
    if blur:
        m = m.filter(ImageFilter.GaussianBlur(blur))
    if dx or dy:
        m = _shift(m, dx, dy)
    m = m.point(lambda v: v * alpha // 255)
    layer = Image.new("RGBA", m.size, tuple(color) + (0,))
    layer.putalpha(m)
    dst.alpha_composite(layer, (box[0], box[1]))


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


# ───────────────────────────── векторный слой ─────────────────────────────
class Art:
    def __init__(self):
        self.im = Image.new("RGBA", ((W + 2 * M) * SS, (H + 2 * M) * SS), (0, 0, 0, 0))
        self._meas = ImageDraw.Draw(Image.new("L", (4, 4)))

    # координаты: 1× холста -> пиксели слоя
    def p(self, v):
        return int(round((v + M) * SS))

    def pt(self, xy):
        return (self.p(xy[0]), self.p(xy[1]))

    def s(self, v):
        return int(round(v * SS))

    def blank(self):
        return Image.new("L", self.im.size, 0)

    # ---- маски фигур
    def m_poly(self, pts):
        m = self.blank()
        ImageDraw.Draw(m).polygon([self.pt(q) for q in pts], fill=255)
        return m

    def m_line(self, pts, width, round_caps=False):
        m = self.blank()
        d = ImageDraw.Draw(m)
        pp = [self.pt(q) for q in pts]
        d.line(pp, fill=255, width=self.s(width), joint="curve")
        if round_caps:
            r = self.s(width) / 2
            for x, y in pp:
                d.ellipse((x - r, y - r, x + r, y + r), fill=255)
        return m

    def m_circle(self, cx, cy, r):
        m = self.blank()
        ImageDraw.Draw(m).ellipse((self.p(cx - r), self.p(cy - r), self.p(cx + r), self.p(cy + r)), fill=255)
        return m

    def m_ring(self, cx, cy, r, width):
        m = self.m_circle(cx, cy, r)
        return ImageChops.subtract(m, self.m_circle(cx, cy, r - width))

    def m_rrect(self, box, radius):
        m = self.blank()
        ImageDraw.Draw(m).rounded_rectangle([self.p(box[0]), self.p(box[1]), self.p(box[2]), self.p(box[3])],
                                            radius=self.s(radius), fill=255)
        return m

    def fade_x(self, mask, x0, x1, a0=255, a1=0):
        """Плавно гасит маску по горизонтали от x0 (a0) до x1 (a1)."""
        w = mask.width
        ramp = Image.new("L", (w, 1), 0)
        px = ramp.load()
        X0, X1 = self.p(x0), self.p(x1)
        for x in range(w):
            t = (x - X0) / (X1 - X0) if X1 != X0 else 0
            t = min(1.0, max(0.0, t))
            px[x, 0] = int(a0 + (a1 - a0) * t)
        return ImageChops.multiply(mask, ramp.resize(mask.size, Image.Resampling.NEAREST))

    # ---- цвет и свет
    def paint(self, mask, stops, d=3, **kw):
        _paint(self.im, mask, stops, self.s(d) if d else 0, **kw)

    def solid(self, mask, color, alpha=255, blur=0.0, dx=0, dy=0):
        _solid(self.im, mask, color, alpha, self.s(blur) if blur else 0.0, self.s(dx), self.s(dy))

    def glow(self, cx, cy, r, color, alpha=90, blur=30):
        self.solid(self.m_circle(cx, cy, r), color, alpha, blur)

    def shadow(self, mask, blur=10, dx=0, dy=8, alpha=190):
        self.solid(mask, (0, 0, 0), alpha, blur, dx, dy)

    # ---- текст
    def font(self, size, weight):
        return fonts.load(self.s(size), bold=weight >= 600, weight=weight)

    def tw(self, txt, size, weight=700, spacing=0.0):
        f = self.font(size, weight)
        if spacing:
            return sum(self._meas.textlength(c, font=f) for c in txt) / SS + spacing * max(0, len(txt) - 1)
        return self._meas.textlength(txt, font=f) / SS

    def fit(self, txt, size, maxw, weight=700, min_size=20, spacing=0.0):
        while self.tw(txt, size, weight, spacing) > maxw and size > min_size:
            size -= 2
        while len(txt) > 1 and self.tw(txt, size, weight, spacing) > maxw:
            txt = txt[:-2].rstrip() + "…"
        return txt, size

    def text(self, x, y, txt, size, weight=700, fill=INK, anchor="l", spacing=0.0, shadow=True):
        """Текст по базовой линии y. fill — цвет (r,g,b) либо кортеж стопов градиента."""
        if not txt:
            return
        f = self.font(size, weight)
        wpx = self.tw(txt, size, weight, spacing)
        if anchor == "m":
            x -= wpx / 2
        elif anchor == "r":
            x -= wpx
        m = self.blank()
        d = ImageDraw.Draw(m)
        X, Y = self.p(x), self.p(y)
        if spacing:
            for ch in txt:
                d.text((X, Y), ch, font=f, fill=255, anchor="ls")
                X += d.textlength(ch, font=f) + self.s(spacing)
        else:
            d.text((X, Y), txt, font=f, fill=255, anchor="ls")
        if shadow:
            self.solid(m, (0, 0, 0), 210, blur=max(2.0, size * 0.05), dy=max(2.0, size * 0.045))
        if isinstance(fill[0], (int, float)):                      # одиночный цвет
            self.solid(m, fill)
        else:                                                      # градиент
            _paint(self.im, m, fill, 0)

    def wrap(self, txt, size, maxw, weight=750):
        lines, cur = [], ""
        for word in txt.split():
            cand = f"{cur} {word}".strip()
            if cur and self.tw(cand, size, weight) > maxw:
                lines.append(cur)
                cur = word
            else:
                cur = cand
        if cur:
            lines.append(cur)
        if len(lines) > 2:
            lines = [lines[0], " ".join(lines[1:])]
        return lines

    # ---- готовые элементы
    def sparkle(self, x, y, r, color=(255, 255, 255)):
        self.glow(x, y, r * 0.22, color, 150, r * 0.28)
        v = self.m_poly([(x, y - r), (x + r * .055, y), (x, y + r), (x - r * .055, y)])
        h = self.m_poly([(x - r * .78, y), (x, y - r * .055), (x + r * .78, y), (x, y + r * .055)])
        self.solid(ImageChops.lighter(v, h), (255, 255, 255), 235)
        self.solid(self.m_circle(x, y, r * 0.07), (255, 255, 255), 255)

    def chain(self, p0, p1, link=112, wid=68, th=17):
        """Хромовая цепь от p0 к p1: чередуются звенья анфас и ребром."""
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        dist = math.hypot(dx, dy)
        ang = math.degrees(math.atan2(dy, dx))
        step = link * 0.74
        n = int(dist / step) + 1
        L, Wd, T = self.s(link), self.s(wid), self.s(th)
        face = Image.new("L", (L, Wd), 0)
        fd = ImageDraw.Draw(face)
        fd.rounded_rectangle((0, 0, L - 1, Wd - 1), radius=Wd // 2, fill=255)
        fd.rounded_rectangle((T, T, L - 1 - T, Wd - 1 - T), radius=max(1, Wd // 2 - T), fill=0)
        edge = Image.new("L", (int(L * 0.94), int(T * 1.55)), 0)
        ImageDraw.Draw(edge).rounded_rectangle((0, 0, edge.width - 1, edge.height - 1),
                                               radius=edge.height // 2, fill=255)
        face_r = face.rotate(-ang, expand=True, resample=Image.Resampling.BICUBIC)
        edge_r = edge.rotate(-ang, expand=True, resample=Image.Resampling.BICUBIC)
        centers = []
        for i in range(n):
            t = i * step / dist
            centers.append((p0[0] + dx * t, p0[1] + dy * t))

        def put(img, c):
            m = self.blank()
            m.paste(img, (self.p(c[0]) - img.width // 2, self.p(c[1]) - img.height // 2))
            return m

        masks_face = [put(face_r, c) for i, c in enumerate(centers) if i % 2 == 0]
        masks_edge = [put(edge_r, c) for i, c in enumerate(centers) if i % 2 == 1]
        allm = self.blank()
        for m in masks_face + masks_edge:
            allm = ImageChops.lighter(allm, m)
        self.shadow(allm, blur=14, dx=10, dy=16, alpha=200)
        for m in masks_face:
            self.paint(m, CHROME, d=3, hl=230, sh=170)
        for m in masks_edge:
            self.shadow(m, blur=5, dx=3, dy=5, alpha=210)
            self.paint(m, CHROME, d=3, hl=230, sh=170)


# ───────────────────────────── основа: камень, рамки, цепи, дым ─────────────────────────────
def _fbm(w, h, sigma, octaves):
    acc = Image.new("L", (w, h), 0)
    for k, wt in octaves:
        n = Image.effect_noise((w // k + 2, h // k + 2), sigma).resize((w, h), Image.Resampling.BICUBIC)
        acc = ImageChops.add(acc, n.point(lambda v, wt=wt: int(v * wt)))
    return acc


def _stone() -> Image.Image:
    rnd = random.Random(17)
    base = _grad(W, H, ((0.0, (17, 18, 22)), (0.5, (9, 10, 12)), (1.0, (4, 4, 6)))).copy()
    n = ImageChops.blend(_fbm(W, H, 62, ((6, 0.4), (24, 0.6))), _fbm(W, H, 62, ((40, 1.0),)), 0.5)
    n = n.point(lambda v: max(0, min(255, int((v - 128) * 2.3 + 128))))
    add = n.point(lambda v: int(v * 0.05))
    base = ImageChops.add(base, Image.merge("RGB", (add, add, add)))

    cracks = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cracks)

    def crack(x, y, ang, segs, a, depth=0):
        pts = [(x, y)]
        for _ in range(segs):
            ang += rnd.uniform(-0.5, 0.5)
            ln = rnd.uniform(14, 44)
            x, y = x + math.cos(ang) * ln, y + math.sin(ang) * ln
            pts.append((x, y))
            if depth < 2 and rnd.random() < 0.16:
                crack(x, y, ang + rnd.choice((-1, 1)) * rnd.uniform(0.5, 1.0), rnd.randint(3, 7), a * 0.8, depth + 1)
        cd.line([(px + 1.5, py + 1.5) for px, py in pts], fill=(0, 0, 0, int(a * 1.7)), width=3)
        cd.line(pts, fill=(150, 156, 168, int(a)), width=1)

    for _ in range(15):
        crack(rnd.uniform(380, 1500), rnd.uniform(40, 520), rnd.uniform(0.3, 1.2) * rnd.choice((1, 1, -1)),
              rnd.randint(8, 16), rnd.uniform(26, 58))
    cracks = cracks.filter(ImageFilter.GaussianBlur(0.55))
    out = base.convert("RGBA")
    out.alpha_composite(cracks)

    # виньетка: края темнее, центр чуть живее
    vg = Image.radial_gradient("L").resize((W, H), Image.Resampling.BICUBIC)
    vg = vg.point(lambda v: max(0, min(255, int((v - 96) * 1.25))))
    dark = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dark.putalpha(vg.point(lambda v: v * 200 // 255))
    out.alpha_composite(dark)
    return out


def _frame(a: Art, compact: bool = False):
    """Угловые металлические рамки с фаской, штриховкой и хромовыми цепями."""
    arm = 330 if compact else 380

    def T(pts, fx, fy):
        return [((W - x) if fx else x, (H - y) if fy else y) for x, y in pts]

    for fx, fy, hatch in ((0, 0, False), (1, 0, True), (0, 1, True), (1, 1, False)):
        main = T([(-14, 176), (72, 176), (146, 102), (150 + arm, 102)], fx, fy)
        hair = T([(150 + arm, 102), (150 + arm + 360, 102)], fx, fy)
        upper = T([(206, 54), (330, 54), (392, -14)], fx, fy)
        plate = T([(152, 110), (118 + arm, 110), (96 + arm, 128), (176, 128)], fx, fy)
        a.shadow(a.m_line(main, 10), blur=6, dy=7, alpha=170)
        a.paint(a.m_line(upper, 6), STEEL, d=2)
        a.paint(a.m_poly(plate), PLATE, d=2, hl=120)
        a.paint(a.m_line(main, 10), STEEL, d=3, hl=235)
        hm = a.fade_x(a.m_line(hair, 2.6), 0 if not fx else W, 150 + arm + 360 if not fx else W - 150 - arm - 360, 230, 0)
        a.solid(hm, (214, 220, 232), 210)
        a.solid(hm, (160, 176, 210), 90, blur=3)
        if hatch:
            for i in range(3):
                x = 150 + arm + 38 + i * 36
                bar = T([(x, 134), (x + 20, 134), (x + 46, 104), (x + 26, 104)], fx, fy)
                a.paint(a.m_poly(bar), STEEL, d=2, hl=200)
        # крепёж
        sx, sy = T([(86, 176)], fx, fy)[0]
        a.paint(a.m_circle(sx, sy, 7), SILVER, d=2)

    a.chain((W + 60, 150), (W - 400, -70))
    a.chain((-50, 400), (190, 640))


def _smoke() -> Image.Image:
    sm = _fbm(W, H, 80, ((48, 0.55), (20, 0.3), (9, 0.15)))
    sm = sm.point(lambda v: max(0, min(255, int((v - 120) * 2.6))))
    sm = sm.filter(ImageFilter.GaussianBlur(14))
    region = Image.new("L", (W, H), 0)
    rd = ImageDraw.Draw(region)
    rd.ellipse((-420, 230, 780, 780), fill=235)
    rd.ellipse((1100, 190, 2250, 760), fill=255)
    rd.ellipse((650, 420, 1250, 760), fill=120)
    rd.ellipse((1250, -260, 2100, 170), fill=70)
    region = region.filter(ImageFilter.GaussianBlur(120))
    alpha = ImageChops.multiply(sm, region).point(lambda v: v * 120 // 255)
    layer = Image.new("RGBA", (W, H), (196, 202, 214, 0))
    layer.putalpha(alpha)
    return layer


def _crop_art(art: Art) -> Image.Image:
    return art.im.resize((W + 2 * M, H + 2 * M), Image.Resampling.LANCZOS).crop((M, M, M + W, M + H))


@lru_cache(maxsize=2)
def _base(compact: bool = False) -> Image.Image:
    out = _stone()
    a = Art()
    _frame(a, compact)
    out.alpha_composite(_crop_art(a))
    out.alpha_composite(_smoke())
    s = Art()
    s.sparkle(34, 62, 54)
    s.sparkle(W - 506, 66, 40)
    s.sparkle(W - 40, H - 78, 34)
    out.alpha_composite(_crop_art(s))
    return out.convert("RGB")


def _compose(base: Image.Image, art: Art) -> Image.Image:
    img = base.convert("RGBA")
    img.alpha_composite(_crop_art(art))
    return img.convert("RGB")


def _to_png(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, "PNG", compress_level=6)
    return out.getvalue()


# ───────────────────────────── эмблемы ─────────────────────────────
def _icon_mask(a: Art, name: str, cx: float, cy: float, r: float) -> Image.Image:
    m = a.blank()
    d = ImageDraw.Draw(m)

    def P(u, v):
        return (a.p(cx + u * r), a.p(cy + v * r))

    def line(pts, w):
        pp = [P(*q) for q in pts]
        d.line(pp, fill=255, width=a.s(w * r), joint="curve")
        rr = a.s(w * r) / 2
        for x, y in pp:
            d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=255)

    if name == "check":
        line([(-.58, .04), (-.16, .46), (.62, -.46)], .27)
    elif name == "cross":
        line([(-.5, -.5), (.5, .5)], .27)
        line([(.5, -.5), (-.5, .5)], .27)
    elif name == "chevron":
        line([(-.62, -.02), (0, -.64), (.62, -.02)], .24)
        line([(-.62, .56), (0, -.06), (.62, .56)], .24)
    elif name == "star":
        pts = []
        for i in range(10):
            ang = -math.pi / 2 + i * math.pi / 5
            rad = .86 if i % 2 == 0 else .38
            pts.append(P(math.cos(ang) * rad, math.sin(ang) * rad + .04))
        d.polygon(pts, fill=255)
    elif name == "crown":
        d.polygon([P(-.78, .42), P(-.78, -.38), P(-.4, .0), P(0, -.62), P(.4, .0), P(.78, -.38), P(.78, .42)], fill=255)
        d.rounded_rectangle([*P(-.78, .54), *P(.78, .7)], radius=a.s(.06 * r), fill=255)
        for u, v in ((-.78, -.4), (0, -.66), (.78, -.4)):
            rr = a.s(.1 * r)
            x, y = P(u, v)
            d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=255)
    elif name == "glass":
        d.polygon([P(-.5, -.66), P(.5, -.66), P(.05, 0), P(.5, .66), P(-.5, .66), P(-.05, 0)], fill=255)
        for v in (-.74, .74):
            d.rounded_rectangle([*P(-.66, v - .07), *P(.66, v + .07)], radius=a.s(.06 * r), fill=255)
        d.polygon([P(-.26, -.5), P(.26, -.5), P(0, -.14)], fill=0)       # песок сверху
    elif name == "bell":
        pts = [P(.56 * math.cos(t), -.1 - .56 * math.sin(t)) for t in [math.pi * k / 24 for k in range(25)]]
        d.polygon(pts + [P(.64, .34), P(.82, .5), P(-.82, .5), P(-.64, .34)], fill=255)
        for u, v, rad in ((0, .7, .15), (0, -.7, .1)):
            x, y = P(u, v)
            rr = a.s(rad * r)
            d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=255)
    elif name == "gift":
        d.rounded_rectangle([*P(-.6, -.02), *P(.6, .72)], radius=a.s(.05 * r), fill=255)
        d.rounded_rectangle([*P(-.72, -.32), *P(.72, -.04)], radius=a.s(.05 * r), fill=255)
        d.rectangle([*P(-.07, -.34), *P(.07, .74)], fill=0)
        for sgn in (-1, 1):
            d.arc([*P(.0 if sgn > 0 else -.5, -.7), *P(.5 if sgn > 0 else .0, -.28)], 0, 360,
                  fill=255, width=a.s(.12 * r))
    elif name == "bars":
        for u, hgt in ((-.5, .5), (-.17, .86), (.16, .62), (.49, 1.18)):
            d.rounded_rectangle([*P(u - .12, .7 - hgt), *P(u + .12, .7)], radius=a.s(.05 * r), fill=255)
        d.rounded_rectangle([*P(-.72, .74), *P(.72, .82)], radius=a.s(.04 * r), fill=255)
    elif name == "empty":
        d.ellipse([*P(-.64, -.64), *P(.64, .64)], outline=255, width=a.s(.15 * r))
        line([(-.42, .42), (.42, -.42)], .15)
    elif name == "doc":
        d.rounded_rectangle([*P(-.5, -.7), *P(.5, .7)], radius=a.s(.08 * r), fill=255)
        for v in (-.3, 0, .3):
            d.rounded_rectangle([*P(-.28, v - .05), *P(.28, v + .05)], radius=a.s(.03 * r), fill=0)
    return m


def _medallion(a: Art, cx, cy, D, accent, icon):
    R = D / 2
    a.glow(cx, cy, R * .86, accent, 74, 46)
    ring = a.m_circle(cx, cy, R)
    a.shadow(ring, blur=16, dy=14, alpha=210)
    a.paint(ring, SILVER, d=4, hl=255, sh=190)
    well = a.m_circle(cx, cy, R - 17)
    a.paint(well, ((0, (8, 9, 12)), (1, (30, 34, 42))), d=4, inset=True, hl=120, sh=230)
    # риски по кругу
    ticks = a.blank()
    td = ImageDraw.Draw(ticks)
    for i in range(72):
        ang = math.radians(i * 5)
        r1, r2 = R - 31, R - (25 if i % 6 else 19)
        td.line((a.p(cx + math.cos(ang) * r1), a.p(cy + math.sin(ang) * r1),
                 a.p(cx + math.cos(ang) * r2), a.p(cy + math.sin(ang) * r2)), fill=255, width=a.s(1.6))
    a.solid(ticks, (172, 184, 204), 120)
    # акцентная дуга
    arc = a.blank()
    ImageDraw.Draw(arc).arc((a.p(cx - R + 24), a.p(cy - R + 24), a.p(cx + R - 24), a.p(cy + R - 24)),
                            196, 292, fill=255, width=a.s(3.2))
    a.solid(arc, accent, 120, blur=6)
    a.solid(arc, _mix(accent, (255, 255, 255), .35), 235)
    disc = a.m_circle(cx, cy, R * .62)
    a.shadow(disc, blur=8, dy=6, alpha=190)
    a.paint(disc, DISC, d=3, hl=170)
    im = _icon_mask(a, icon, cx, cy, R * .34) if icon != "mono" else None
    if im is not None:
        a.solid(im, accent, 130, blur=9)
        a.paint(im, ((0, (255, 255, 255)), (1, _mix(accent, (255, 255, 255), .45))), d=2, hl=170, sh=110)
    else:
        a.text(cx, cy + R * .105, "TW", R * .36, 800, fill=INK, anchor="m", spacing=2)


# ───────────────────────────── карточки ─────────────────────────────
def render_card(template: str, title: str, eyebrow: str | None = None) -> bytes:
    icon, accent, label = TEMPLATES.get(template, TEMPLATES["header"])
    title = (title or "TWOROG").strip()
    a = Art()
    cx, cy, D = 252, 280, 292
    a.glow(1010, 284, 330, accent, 20, 120)          # мягкий свет за заголовком
    _medallion(a, cx, cy, D, accent, icon)

    x0, maxw = 462, 1130
    a.text(x0 + 2, 166, f"TWOROG  ·  {eyebrow or label}", 21, 650, fill=_mix(accent, (255, 255, 255), .25),
           spacing=4.4, shadow=False)
    lines = a.wrap(title, 96, maxw)
    size = 96
    if len(lines) > 1:
        size = 68
        lines = a.wrap(title, size, maxw)
    fitted = [a.fit(ln, size, maxw, 780, 40) for ln in lines]
    gap = 14
    total = sum(fs for _, fs in fitted) + gap * (len(fitted) - 1)
    y = (262 if len(fitted) == 1 else 276) - total / 2
    for ln, fs in fitted:
        y += fs * 0.80
        a.text(x0, y, ln, fs, 780, fill=INK)
        y += fs * 0.20 + gap
    ry = y + 14
    a.paint(a.m_rrect((x0 + 2, ry, x0 + 190, ry + 7), 3.5),
            ((0, _mix(accent, (255, 255, 255), .55)), (1, accent)), d=1, hl=160)
    a.solid(a.m_rrect((x0 + 2, ry, x0 + 190, ry + 7), 3.5), accent, 120, blur=9)
    dm = a.m_poly([(x0 + 212, ry + 3.5), (x0 + 220, ry - 4.5), (x0 + 228, ry + 3.5), (x0 + 220, ry + 11.5)])
    a.paint(dm, SILVER, d=1)
    if len(fitted) == 1:
        a.text(x0 + 2, ry + 54, "TRUST  ·  DEALS  ·  REPUTATION", 17, 600, fill=MUTED, spacing=3.6, shadow=False)
    return _to_png(_compose(_base(False), a))


def render_profile(*, user_id, name, username, rank, orders, turnover, best, days, frame_days,
                   avatar, next_name, progress, currency, fmt) -> bytes:
    a = Art()
    accent = (190, 202, 222)
    cx, cy, D = 256, 286, 330
    a.glow(cx, cy, D * .46, (150, 176, 214), 60, 48)
    ring = a.m_circle(cx, cy, D / 2)
    a.shadow(ring, blur=16, dy=14, alpha=210)
    a.paint(ring, SILVER, d=4, hl=255, sh=190)
    a.paint(a.m_circle(cx, cy, D / 2 - 15), ((0, (6, 7, 9)), (1, (28, 31, 38))), d=4, inset=True, hl=120, sh=230)
    avd = D - 56
    src = None
    if avatar:
        try:
            src = Image.open(io.BytesIO(avatar)).convert("RGBA")
            side = min(src.size)
            src = src.crop(((src.width - side) // 2, (src.height - side) // 2,
                            (src.width + side) // 2, (src.height + side) // 2))
            src = src.resize((a.s(avd), a.s(avd)), Image.Resampling.LANCZOS)
        except Exception:
            src = None
    if src is None:
        src = _grad(a.s(avd), a.s(avd), ((0, (86, 94, 108)), (1, (20, 23, 29)))).convert("RGBA")
        init = "".join(p[0] for p in (name or "?").split()[:2]).upper() or "?"
        ImageDraw.Draw(src).text((a.s(avd) // 2, a.s(avd) // 2), init, font=fonts.load(a.s(120), bold=True),
                                 fill=(238, 241, 246), anchor="mm")
    am = Image.new("L", src.size, 0)
    ImageDraw.Draw(am).ellipse((0, 0, src.width - 1, src.height - 1), fill=255)
    src.putalpha(am)
    a.im.alpha_composite(src, (a.p(cx - avd / 2), a.p(cy - avd / 2)))
    a.solid(a.m_ring(cx, cy, avd / 2, 2.2), (255, 255, 255), 60)

    # центральная колонка
    x0, mw = 486, 520
    a.text(x0, 168, "УЧАСТНИК  TWOROG", 19, 650, fill=_mix(accent, (255, 255, 255), .2), spacing=4, shadow=False)
    raw = (name or "Участник").split("|", 1)[0].strip() or "Участник"
    nm, ns = a.fit(raw, 66, mw, 780, 34)
    a.text(x0, 246, nm, ns, 780)
    uname = ("@" + username.lstrip("@")) if username else f"ID {user_id}"
    un, us = a.fit(uname, 29, mw, 500, 20)
    a.text(x0, 292, un, us, 500, fill=(176, 186, 202), shadow=False)
    plate = a.m_rrect((x0, 322, x0 + mw, 394), 20)
    a.shadow(plate, blur=10, dy=8, alpha=190)
    a.paint(plate, ((0, (112, 119, 132)), (1, (28, 31, 38))), d=3, hl=210)
    a.paint(a.m_rrect((x0 + 5, 327, x0 + mw - 5, 389), 16), ((0, (10, 11, 14)), (1, (30, 34, 41))), d=3, inset=True)
    dm = a.m_poly([(x0 + 40, 358 - 20), (x0 + 60, 358), (x0 + 40, 358 + 20), (x0 + 20, 358)])
    a.solid(dm, accent, 120, blur=8)
    a.paint(dm, SILVER, d=2)
    rt, rs = a.fit(rank or "Без ранга", 31, mw - 110, 720, 20)
    a.text(x0 + 82, 358 + rs * .36, rt, rs, 720)

    # правая колонка: три показателя
    gx, gw, gap = 1060, 202, 16
    cells = (("ОРДЕРА", str(orders)), ("ОБОРОТ", f"{fmt(turnover)} {currency}"),
             ("ЛУЧШАЯ СДЕЛКА", f"{fmt(best)} {currency}"))
    for i, (lab, val) in enumerate(cells):
        bx = gx + i * (gw + gap)
        slab = a.m_rrect((bx, 160, bx + gw, 276), 18)
        a.shadow(slab, blur=10, dy=8, alpha=190)
        a.paint(slab, ((0, (82, 88, 100)), (1, (18, 20, 25))), d=3, hl=200)
        a.paint(a.m_rrect((bx + 4, 164, bx + gw - 4, 272), 14), ((0, (9, 10, 13)), (1, (26, 29, 35))),
                d=3, inset=True, hl=100)
        l2, ls = a.fit(lab, 15, gw - 24, 650, 11, spacing=1.2)
        a.text(bx + gw / 2, 198, l2, ls, 650, fill=(160, 170, 186), anchor="m", spacing=1.2, shadow=False)
        v2, vs = a.fit(val, 36, gw - 26, 780, 17)
        a.text(bx + gw / 2, 250, v2, vs, 780, anchor="m")

    # прогресс ранга
    p = max(0.0, min(1.0, float(progress))) if next_name else 1.0
    bx0, bx1 = gx, gx + 3 * gw + 2 * gap
    a.text(bx0, 314, "ПРОГРЕСС РАНГА", 18, 700, fill=(226, 231, 239), spacing=2.4, shadow=False)
    a.text(bx1, 314, f"{round(p * 100)}%", 24, 780, anchor="r", shadow=False)
    a.paint(a.m_rrect((bx0, 328, bx1, 352), 12), ((0, (5, 6, 8)), (1, (34, 38, 45))), d=3, inset=True, hl=110, sh=220)
    fw = (bx1 - bx0 - 8) * p
    if fw >= 14:
        bar = a.m_rrect((bx0 + 4, 332, bx0 + 4 + fw, 348), 8)
        a.solid(bar, accent, 120, blur=7)
        a.paint(bar, ((0, (250, 252, 255)), (1, _mix(accent, (110, 120, 138), .45))), d=2, hl=200)
    cap = ("До следующего ранга: " + next_name) if next_name else "Максимальный ранг достигнут"
    cap, cs = a.fit(cap, 21, bx1 - bx0, 500, 15)
    a.text(bx0, 382, cap, cs, 500, fill=(190, 198, 211), shadow=False)

    # активность
    req = max(1, min(7, int(frame_days)))
    act = max(0, min(req, int(days)))
    a.text(bx0, 424, f"АКТИВНОСТЬ  ·  {act} ИЗ {req} ДНЕЙ", 17, 650, fill=(176, 186, 202), spacing=1.6, shadow=False)
    for i in range(req):
        x = bx1 - 14 - (req - 1 - i) * 40
        on = i < act
        dot = a.m_circle(x, 418, 13)
        if on:
            a.solid(dot, accent, 130, blur=7)
        a.paint(dot, ((0, (246, 248, 252)), (1, _mix(accent, (120, 130, 146), .4))) if on
                else ((0, (78, 83, 94)), (1, (24, 26, 31))), d=2, hl=150 if on else 80)

    a.text(W / 2, 520, f"TWOROG  /  MEMBER ID  {user_id}", 15, 600, fill=(132, 142, 158), anchor="m",
           spacing=3.2, shadow=False)
    return _to_png(_compose(_base(True), a))
