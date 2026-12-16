"""TWARAGA · плоские «стикерные» карточки с компактной шириной (чёрные и светлые, серебро + чёрный контур).

На картинке только визуал: бренд, метка раздела, крупный заголовок и иллюстрация.
Подзаголовок и команды остаются обычным текстом под карточкой в Telegram.
Только Pillow. Иллюстрации рисуются на отдельном слое (можно наклонять) и кладутся на фон.
"""
from __future__ import annotations

import io
import math
import re
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import fonts
from .plate import _grad, _mix, _paint, _solid

W, H = 1500, 560          # итоговый размер карточки (≈ 2.7 : 1, как на референсе)
ART_W, DX = 1800, 220     # иллюстрации рисуются на широком холсте и сдвигаются влево
SS = 2
BRAND = "TWARAGA"
INK = (12, 12, 14)
SIL = ((0, (255, 255, 255)), (0.55, (214, 215, 221)), (1, (138, 140, 150)))
SIL2 = ((0, (252, 252, 254)), (0.5, (188, 190, 198)), (1, (118, 120, 130)))
PAPER = ((0, (255, 255, 255)), (1, (226, 227, 232)))

# имя -> (тема, иллюстрация, метка)
TEMPLATES = {
    "header":       ("dark",  "mascot",   "USDT + TON"),
    "commands":     ("light", "keys",     "СПРАВКА"),
    "new_offer":    ("dark",  "watch",    "ПОКУПАТЕЛЬ"),
    "close":        ("dark",  "receipt",  "СЕЛЛЕР"),
    "rank":         ("dark",  "shield",   "/status"),
    "top":          ("light", "podium",   "/top"),
    "stats":        ("dark",  "chart",    "/stats"),
    "offers":       ("dark",  "slabs",    "СЕЛЛЕР"),
    "calc":         ("light", "calc",     "/calc"),
    "moderation":   ("dark",  "lock",     "АДМИНИСТРАТОР"),
    "rules":        ("dark",  "clip",     "ОРДЕРНАЯ"),
    "success":      ("dark",  "check",    "ГОТОВО"),
    "error":        ("dark",  "warn",     "ОШИБКА"),
    "empty":        ("light", "empty",    "ПУСТО"),
    "rank_up":      ("dark",  "shield",   "РАНГ"),
    "loading":      ("dark",  "watch",    "ПОДОЖДИТЕ"),
    "achievements": ("dark",  "star",     "НАГРАДЫ"),
    "notification": ("dark",  "bell",     "УВЕДОМЛЕНИЕ"),
    "gift":         ("light", "gift",     "ПОДАРОК"),
    "giveaway":     ("dark",  "crown",    "РОЗЫГРЫШ"),
    "order":        ("dark",  "receipt",  "ОРДЕР"),
}


# ───────────────────────── слой ─────────────────────────
def _dilate(m: Image.Image, px: float) -> Image.Image:
    bb = m.getbbox()
    if not bb:
        return m
    pad = int(px * 3) + 4
    box = (max(0, bb[0] - pad), max(0, bb[1] - pad), min(m.width, bb[2] + pad), min(m.height, bb[3] + pad))
    sub = m.crop(box).filter(ImageFilter.GaussianBlur(px)).point(lambda v: 255 if v > 40 else 0)
    sub = sub.filter(ImageFilter.GaussianBlur(0.7))
    out = Image.new("L", m.size, 0)
    out.paste(sub, box[:2])
    return out


class Cv:
    def __init__(self, w=W):
        self.im = Image.new("RGBA", (w * SS, H * SS), (0, 0, 0, 0))

    def s(self, v):
        return int(round(v * SS))

    def P(self, pts):
        return [(self.s(x), self.s(y)) for x, y in pts]

    def blank(self):
        return Image.new("L", self.im.size, 0)

    # маски
    def mp(self, pts):
        m = self.blank()
        ImageDraw.Draw(m).polygon(self.P(pts), fill=255)
        return m

    def mr(self, x1, y1, x2, y2, r):
        m = self.blank()
        ImageDraw.Draw(m).rounded_rectangle((self.s(x1), self.s(y1), self.s(x2), self.s(y2)), radius=self.s(r), fill=255)
        return m

    def me(self, cx, cy, rx, ry=None):
        ry = rx if ry is None else ry
        m = self.blank()
        ImageDraw.Draw(m).ellipse((self.s(cx - rx), self.s(cy - ry), self.s(cx + rx), self.s(cy + ry)), fill=255)
        return m

    @staticmethod
    def union(*ms):
        out = ms[0]
        for m in ms[1:]:
            out = ImageChops.lighter(out, m)
        return out

    # заливка
    def fill(self, m, paint):
        if isinstance(paint[0], (int, float)):
            _solid(self.im, m, paint)
        else:
            _paint(self.im, m, paint, 0)

    def sticker(self, m, paint, ow=5, oc=INK):
        _solid(self.im, _dilate(m, self.s(ow)), oc)
        self.fill(m, paint)

    def line(self, pts, w, color, caps=True, alpha=255):
        lay = self.blank()
        d = ImageDraw.Draw(lay)
        pp = self.P(pts)
        d.line(pp, fill=255, width=self.s(w), joint="curve")
        if caps:
            r = self.s(w) / 2
            for x, y in (pp[0], pp[-1]):
                d.ellipse((x - r, y - r, x + r, y + r), fill=255)
        _solid(self.im, lay, color, alpha)

    def text(self, x, y, txt, size, weight, color, anchor="m", spacing=0.0):
        f = fonts.load(self.s(size), bold=weight >= 600, weight=weight)
        m = self.blank()
        d = ImageDraw.Draw(m)
        if spacing:
            wtot = sum(d.textlength(c, font=f) for c in txt) + self.s(spacing) * (len(txt) - 1)
            X = self.s(x) - (wtot / 2 if anchor == "m" else 0)
            for c in txt:
                d.text((X, self.s(y)), c, font=f, fill=255, anchor="ls")
                X += d.textlength(c, font=f) + self.s(spacing)
        else:
            d.text((self.s(x), self.s(y)), txt, font=f, fill=255, anchor={"m": "ms", "l": "ls", "r": "rs"}[anchor])
        _solid(self.im, m, color)

    def width(self, txt, size, weight, spacing=0.0):
        f = fonts.load(self.s(size), bold=weight >= 600, weight=weight)
        d = ImageDraw.Draw(self.blank().crop((0, 0, 4, 4)))
        return (d.textlength(txt, font=f) + self.s(spacing) * max(0, len(txt) - 1)) / SS

    def sparkle(self, x, y, r, color):
        k = .2
        pts = [(x, y - r), (x + r * k, y - r * k), (x + r, y), (x + r * k, y + r * k),
               (x, y + r), (x - r * k, y + r * k), (x - r, y), (x - r * k, y - r * k)]
        self.fill(self.mp(pts), color)


def _smooth(pts, n=3):
    for _ in range(n):
        out = []
        for i in range(len(pts)):
            a, b = pts[i], pts[(i + 1) % len(pts)]
            out += [(a[0] * .75 + b[0] * .25, a[1] * .75 + b[1] * .25), (a[0] * .25 + b[0] * .75, a[1] * .25 + b[1] * .75)]
        pts = out
    return pts


def _shield(cx, cy, w, h):
    base = [(-1, -.78), (-.4, -.98), (0, -1), (.4, -.98), (1, -.78), (1, .1), (.55, .62), (0, 1), (-.55, .62), (-1, .1)]
    pts = _smooth(base, 3)
    return [(cx + x * w / 2, cy + y * h / 2) for x, y in pts]


def _layer(art_fn, rot=0.0, center=None):
    c = Cv(ART_W)
    art_fn(c)
    im = c.im
    if rot:
        cx, cy = center
        im = im.rotate(rot, center=(cx * SS, cy * SS), resample=Image.Resampling.BICUBIC)
    return im


# ───────────────────────── иллюстрации ─────────────────────────
def _coin(c, cx, cy, r):
    c.sticker(c.me(cx, cy, r), SIL, 5)
    c.fill(c.me(cx, cy, r * .78), ((0, (200, 201, 208)), (1, (250, 250, 252))))
    c.text(cx, cy + r * .36, "₽", r * 1.05, 800, INK)


def _mascot(c, cx, cy, k, wink=True, tongue=True):
    R = 150 * k
    # голова-облако
    parts = [c.me(cx, cy + R * .24, R * 1.0, R * .9)]
    for i in range(14):
        a = i / 14 * 2 * math.pi
        parts.append(c.me(cx + math.cos(a) * R * .9, cy + R * .24 + math.sin(a) * R * .8, R * .3))
    head = c.union(*parts)
    c.sticker(head, ((0, (255, 255, 255)), (1, (222, 222, 228))), 5 * k + 2)
    # шапка: купол, манжета, помпон
    dome = c.me(cx, cy - R * .42, R * .9, R * .62)
    c.sticker(dome, ((0, (96, 96, 102)), (1, (52, 52, 58))), 5 * k + 2)
    cuff = c.mr(cx - R * .98, cy - R * .5, cx + R * .98, cy - R * .12, R * .14)
    c.sticker(cuff, ((0, (118, 118, 124)), (1, (68, 68, 74))), 5 * k + 2)
    for i in range(-6, 7):
        x = cx + i * R * .14
        c.line([(x, cy - R * .47), (x, cy - R * .15)], 2.4 * k + .6, (34, 34, 38), caps=False, alpha=150)
    for i in range(-3, 4):
        x = cx + i * R * .26
        c.line([(x * .98 + cx * .02, cy - R * .62), (cx + i * R * .22, cy - R * .52)], 2.4 * k + .6, (40, 40, 44), alpha=120)
    c.sticker(c.me(cx, cy - R * 1.05, R * .22), ((0, (255, 255, 255)), (1, (214, 214, 220))), 4 * k + 2)
    patch = c.mr(cx - R * .3, cy - R * .47, cx + R * .3, cy - R * .15, R * .08)
    c.sticker(patch, (250, 250, 252), 3 * k + 1.5)
    c.text(cx, cy - R * .2, "W", R * .3, 800, INK)
    # лицо
    ey = cy + R * .36
    c.fill(c.me(cx - R * .34, ey, R * .1, R * .13), INK)
    c.fill(c.me(cx - R * .31, ey - R * .05, R * .035), (255, 255, 255))
    if wink:
        c.line([(cx + R * .24, ey + R * .02), (cx + R * .34, ey - R * .06), (cx + R * .44, ey + R * .02)], 5 * k + 1, INK)
    else:
        c.fill(c.me(cx + R * .34, ey, R * .1, R * .13), INK)
        c.fill(c.me(cx + R * .37, ey - R * .05, R * .035), (255, 255, 255))
    c.fill(c.me(cx - R * .56, ey + R * .22, R * .12, R * .08), (206, 206, 212))
    c.fill(c.me(cx + R * .56, ey + R * .22, R * .12, R * .08), (206, 206, 212))
    c.line([(cx - R * .14, ey + R * .24), (cx - R * .04, ey + R * .31), (cx + R * .08, ey + R * .31), (cx + R * .18, ey + R * .24)],
           5 * k + 1, INK)
    if tongue:
        c.sticker(c.mr(cx + R * .02, ey + R * .3, cx + R * .2, ey + R * .5, R * .07), (216, 216, 222), 3 * k + 1.5)


def _art_mascot(c):
    _mascot(c, 1380, 280, 1.25)
    _coin(c, 1170, 412, 62)


def _art_keys(c):
    def key(cx, cy, glyph, rot):
        def draw(cc):
            cc.sticker(cc.mr(cx - 78, cy - 70, cx + 78, cy + 86, 28), (150, 150, 158), 6)
            cc.sticker(cc.mr(cx - 78, cy - 78, cx + 78, cy + 62, 28), ((0, (255, 255, 255)), (1, (232, 232, 238))), 6)
            cc.text(cx, cy + 30, glyph, 96, 800, INK)
        return _layer(draw, rot, (cx, cy))
    for im in (key(1190, 230, "|", -9), key(1500, 180, "+", 8), key(1380, 400, "?", -6)):
        c.im.alpha_composite(im)


def _art_watch(c):
    cx, cy, R = 1380, 300, 178
    c.sticker(c.mr(cx - 34, cy - R - 46, cx + 34, cy - R + 8, 14), SIL, 5)
    c.sticker(c.me(cx, cy, R), SIL2, 6)
    c.fill(c.me(cx, cy, R - 30), INK)
    for i in range(12):
        a = math.radians(i * 30)
        r1, r2 = R - 44, R - (64 if i % 3 == 0 else 56)
        c.line([(cx + math.cos(a) * r1, cy + math.sin(a) * r1), (cx + math.cos(a) * r2, cy + math.sin(a) * r2)],
               9 if i % 3 == 0 else 5, (255, 255, 255))
    c.line([(cx, cy), (cx, cy - R * .52)], 12, (255, 255, 255))
    c.line([(cx, cy), (cx + R * .46, cy + R * .3)], 12, (255, 255, 255))
    c.fill(c.me(cx, cy, 14), (255, 255, 255))
    c.sticker(c.mr(cx - 62, cy + R - 20, cx + 62, cy + R + 36, 28), (250, 250, 252), 4)
    c.line([(cx - 28, cy + R + 8), (cx + 28, cy + R + 8)], 7, INK)


def _art_receipt(c):
    cx, cy = 1390, 290

    def draw(cc):
        x1, x2, y1, y2 = cx - 130, cx + 130, cy - 215, cy + 205
        pts = [(x1, y1 + 14), (x1 + 14, y1), (x2 - 14, y1), (x2, y1 + 14), (x2, y2)]
        n = 9
        for i in range(n):
            xa = x2 - (x2 - x1) * i / n
            xb = x2 - (x2 - x1) * (i + .5) / n
            pts += [(xb, y2 - 20), (xa - (x2 - x1) / n, y2)]
        pts += [(x1, y2)]
        cc.sticker(cc.mp(pts), PAPER, 6)
        cc.text(cx, y1 + 70, "USDT", 52, 800, INK)
        cc.line([(x1 + 40, y1 + 112), (x2 - 40, y1 + 112)], 6, (170, 170, 178))
        cc.line([(x1 + 40, y1 + 140), (cx + 20, y1 + 140)], 6, (200, 200, 206))
        cc.fill(cc.me(cx, cy + 90, 62), INK)
        cc.line([(cx - 28, cy + 92), (cx - 8, cy + 114), (cx + 32, cy + 68)], 12, (255, 255, 255))
    c.im.alpha_composite(_layer(draw, 6, (cx, cy)))


def _art_shield(c):
    cx, cy = 1380, 290
    c.sticker(c.mp(_shield(cx, cy, 360, 440)), SIL2, 6)
    c.fill(c.mp(_shield(cx, cy + 4, 296, 372)), INK)
    for dy in (-30, 40):
        c.line([(cx - 82, cy + dy + 26), (cx, cy + dy - 38), (cx + 82, cy + dy + 26)], 20, (255, 255, 255))


def _art_podium(c):
    cx = 1380
    for x, top, num in ((cx - 190, 330, "2"), (cx, 270, "1"), (cx + 190, 370, "3")):
        c.fill(c.mr(x - 82, top, x + 82, 500, 6), INK)
        c.text(x, top + 88, num, 84, 800, (255, 255, 255))
    _mascot(c, cx, 190, .42, True, True)
    c.sparkle(cx - 250, 170, 24, INK)
    c.sparkle(cx + 230, 150, 18, INK)


def _art_chart(c):
    base = 470
    for i, h in enumerate((80, 140, 110, 210, 160, 270, 310)):
        x = 1170 + i * 66
        c.sticker(c.mr(x, base - h, x + 48, base, 12), SIL, 5)
    c.line([(1140, 360), (1280, 276), (1350, 320), (1560, 160)], 12, (255, 255, 255))
    c.line([(1484, 152), (1566, 152), (1566, 234)], 12, (255, 255, 255))


def _art_slabs(c):
    cx, cy = 1370, 290

    def draw(cc):
        for i, dy in enumerate((-130, 0, 130)):
            x = cx - 190 + (i % 2) * 30
            y = cy + dy
            cc.sticker(cc.mr(x, y - 44, x + 380, y + 44, 22), SIL, 5)
            cc.fill(cc.me(x + 44, y, 14), INK)
            cc.line([(x + 78, y - 8), (x + 190, y - 8)], 8, (96, 96, 104))
            cc.line([(x + 78, y + 14), (x + 150, y + 14)], 6, (150, 150, 158))
            cc.text(x + 336, y + 14, "₽", 40, 800, INK)
    c.im.alpha_composite(_layer(draw, 7, (cx, cy)))


def _art_calc(c):
    cx, cy = 1380, 290

    def draw(cc):
        cc.sticker(cc.mr(cx - 150, cy - 215, cx + 150, cy + 215, 40), ((0, (62, 62, 68)), (1, (24, 24, 28))), 7)
        cc.sticker(cc.mr(cx - 118, cy - 182, cx + 118, cy - 98, 14), SIL2, 4)
        cc.text(cx + 100, cy - 118, "100", 52, 800, INK, "r")
        keys = ("÷", "×", "−", "+", "=", "%", "7", "8", "9")
        for r in range(3):
            for k in range(3):
                x = cx - 118 + k * 82
                y = cy - 66 + r * 88
                cc.sticker(cc.mr(x, y, x + 72, y + 72, 16), (252, 252, 254), 3)
                cc.text(x + 36, y + 50, keys[r * 3 + k], 40, 800, INK)
    c.im.alpha_composite(_layer(draw, 7, (cx, cy)))


def _padlock(c, cx, cy, s, color=(255, 255, 255), hole=INK):
    c.line([(cx - .5 * s, cy - .1 * s), (cx - .5 * s, cy - .5 * s), (cx - .28 * s, cy - .78 * s), (cx + .28 * s, cy - .78 * s),
            (cx + .5 * s, cy - .5 * s), (cx + .5 * s, cy - .1 * s)], .2 * s, color)
    c.fill(c.mr(cx - .72 * s, cy - .1 * s, cx + .72 * s, cy + .86 * s, .16 * s), color)
    c.fill(c.me(cx, cy + .3 * s, .13 * s), hole)
    c.fill(c.mr(cx - .06 * s, cy + .3 * s, cx + .06 * s, cy + .56 * s, .03 * s), hole)


def _art_lock(c):
    cx, cy = 1380, 290
    c.sticker(c.mp(_shield(cx, cy, 360, 440)), SIL2, 6)
    c.fill(c.mp(_shield(cx, cy + 4, 296, 372)), INK)
    _padlock(c, cx, cy + 18, 96)


def _art_clip(c):
    cx, cy = 1390, 290

    def draw(cc):
        cc.sticker(cc.mr(cx - 160, cy - 215, cx + 160, cy + 215, 34), SIL2, 6)
        cc.sticker(cc.mr(cx - 126, cy - 172, cx + 126, cy + 178, 14), PAPER, 4)
        cc.sticker(cc.mr(cx - 62, cy - 248, cx + 62, cy - 176, 22), ((0, (74, 74, 80)), (1, (30, 30, 34))), 6)
        for i in range(3):
            y = cy - 96 + i * 100
            cc.line([(cx - 92, y), (cx - 72, y + 20), (cx - 40, y - 24)], 10, INK)
            cc.line([(cx - 10, y + 2), (cx + 96, y - 6)], 10, INK)
    c.im.alpha_composite(_layer(draw, 6, (cx, cy)))


def _art_check(c):
    cx, cy = 1380, 290
    c.sticker(c.me(cx, cy, 190), SIL2, 6)
    c.fill(c.me(cx, cy, 150), INK)
    c.line([(cx - 74, cy + 6), (cx - 22, cy + 60), (cx + 82, cy - 56)], 28, (255, 255, 255))


def _art_warn(c):
    cx, cy = 1380, 300
    tri = _smooth([(cx, cy - 230), (cx + 250, cy + 190), (cx - 250, cy + 190)], 3)
    c.sticker(c.mp(tri), SIL2, 6)
    tri2 = _smooth([(cx, cy - 150), (cx + 182, cy + 150), (cx - 182, cy + 150)], 3)
    c.fill(c.mp(tri2), INK)
    c.line([(cx, cy - 50), (cx, cy + 50)], 26, (255, 255, 255))
    c.fill(c.me(cx, cy + 102, 16), (255, 255, 255))


def _art_empty(c):
    cx, cy = 1380, 290
    c.sticker(c.me(cx, cy, 190), SIL, 6)
    c.fill(c.me(cx, cy, 138), (236, 236, 241))
    slash = c.mp([(cx - 150, cy + 100), (cx - 100, cy + 150), (cx + 150, cy - 100), (cx + 100, cy - 150)])
    c.fill(ImageChops.multiply(slash, c.me(cx, cy, 138)), INK)


def _art_star(c):
    cx, cy = 1380, 290
    pts = []
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        r = 210 if i % 2 == 0 else 96
        pts.append((cx + math.cos(a) * r, cy + 10 + math.sin(a) * r))
    c.sticker(c.mp(_smooth(pts, 1)), SIL2, 6)
    c.sparkle(cx + 230, cy - 150, 30, (255, 255, 255))


def _art_bell(c):
    cx, cy = 1380, 290
    pts = [(cx + 120 * math.cos(math.pi * k / 24), cy - 30 - 150 * math.sin(math.pi * k / 24)) for k in range(25)]
    pts += [(cx - 138, cy + 90), (cx - 190, cy + 140), (cx + 190, cy + 140), (cx + 138, cy + 90)]
    c.sticker(c.mp(pts), SIL2, 6)
    c.sticker(c.me(cx, cy + 190, 36), SIL, 5)
    c.sticker(c.me(cx, cy - 196, 18), SIL, 4)


def _art_gift(c):
    cx, cy = 1380, 310
    c.sticker(c.mr(cx - 150, cy - 20, cx + 150, cy + 190, 14), SIL2, 6)
    c.sticker(c.mr(cx - 176, cy - 90, cx + 176, cy - 14, 14), SIL, 6)
    c.fill(c.mr(cx - 22, cy - 90, cx + 22, cy + 190, 0), INK)
    for s in (-1, 1):
        c.sticker(c.me(cx + s * 70, cy - 142, 62, 44), (240, 240, 244), 5)
    c.fill(c.me(cx, cy - 124, 26), INK)


def _art_crown(c):
    cx, cy = 1380, 300
    pts = [(cx - 190, cy + 110), (cx - 205, cy - 120), (cx - 100, cy - 20), (cx, cy - 170), (cx + 100, cy - 20),
           (cx + 205, cy - 120), (cx + 190, cy + 110)]
    c.sticker(c.mp(_smooth(pts, 1)), SIL2, 6)
    c.sticker(c.mr(cx - 200, cy + 100, cx + 200, cy + 160, 16), SIL, 6)
    for x, y in ((cx - 205, cy - 125), (cx, cy - 175), (cx + 205, cy - 125)):
        c.sticker(c.me(x, y, 22), (250, 250, 252), 4)


ARTS = {"mascot": _art_mascot, "keys": _art_keys, "watch": _art_watch, "receipt": _art_receipt, "shield": _art_shield,
        "podium": _art_podium, "chart": _art_chart, "slabs": _art_slabs, "calc": _art_calc, "lock": _art_lock,
        "clip": _art_clip, "check": _art_check, "warn": _art_warn, "empty": _art_empty, "star": _art_star,
        "bell": _art_bell, "gift": _art_gift, "crown": _art_crown}


# ───────────────────────── фон и текст ─────────────────────────
@lru_cache(maxsize=4)
def _bg(theme: str) -> Image.Image:
    if theme == "light":
        im = _grad(W, H, ((0, (236, 236, 241)), (1, (226, 226, 232)))).copy()
        return im.convert("RGBA")
    v = _grad(W, H, ((0, (50, 50, 54)), (1, (9, 9, 11))))
    h = _grad(H, W, ((0, (46, 46, 50)), (1, (14, 14, 17)))).transpose(Image.Transpose.ROTATE_90)
    im = ImageChops.blend(v, h, .5).convert("RGBA")
    glow = Image.new("RGBA", (W, H), (255, 255, 255, 0))
    g = Image.new("L", (W, H), 0)
    ImageDraw.Draw(g).ellipse((700, -60, 1500, 620), fill=40)
    glow.putalpha(g.filter(ImageFilter.GaussianBlur(120)))
    im.alpha_composite(glow)
    return im


def _brand(c: Cv, x, y, tag, dark):
    col = (255, 255, 255) if dark else INK
    sub = (170, 170, 178) if dark else (96, 96, 104)
    c.fill(c.mp([(x, y - 28), (x + 44, y - 28), (x + 39, y - 17), (x + 28, y - 17), (x + 21, y + 6), (x + 6, y + 6),
                 (x + 13, y - 17), (x + 2, y - 17)]), col)
    c.fill(c.mp([(x + 40, y - 6), (x + 52, y - 6), (x + 47, y + 6), (x + 35, y + 6)]), col)
    c.text(x + 66, y + 6, BRAND, 30, 800, col, "l")
    wb = c.width(BRAND, 30, 800)
    c.text(x + 66 + wb + 18, y + 6, "/  " + tag, 28, 500, sub, "l")


_PREFIX = re.compile(r"^\s*(?:TWOROG|TWARAGA)\s*[·•|:—–-]\s*", re.I)
ART_MAXW = {"mascot": 760, "chart": 780}


def _fit_title(c: Cv, title: str, maxw: int):
    words, size = title.split(), 138
    one = size
    while one > 104 and c.width(title, one, 800) > maxw:
        one -= 4
    if c.width(title, one, 800) <= maxw:
        return [title], one
    size = 112
    while True:
        lines, cur = [], ""
        for wd in words:
            cand = f"{cur} {wd}".strip()
            if cur and c.width(cand, size, 800) > maxw:
                lines.append(cur)
                cur = wd
            else:
                cur = cand
        lines.append(cur)
        if len(lines) > 2:
            lines = [lines[0], " ".join(lines[1:])]
        if all(c.width(l, size, 800) <= maxw for l in lines) or size <= 44:
            return lines, size
        size -= 4


def _finish(img: Image.Image, text_cv: Cv, art_cv: Cv | None) -> bytes:
    # Keep the original background and uniformly scale the complete foreground.
    # This adds balanced margins without distorting typography or illustrations.
    foreground = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if art_cv is not None:
        part = art_cv.im.crop((DX * SS, 0, (DX + W) * SS, H * SS)).resize((W, H), Image.Resampling.LANCZOS)
        foreground.alpha_composite(part)
    foreground.alpha_composite(text_cv.im.resize((W, H), Image.Resampling.LANCZOS))

    scale = 1400 / W
    fitted_size = (1400, round(H * scale))
    fitted = foreground.resize(fitted_size, Image.Resampling.LANCZOS)
    x = (W - fitted.width) // 2
    y = (H - fitted.height) // 2
    img.alpha_composite(fitted, (x, y))

    out = io.BytesIO()
    img.convert("RGB").save(out, "PNG", compress_level=6)
    return out.getvalue()


def render_card(template: str, title: str, eyebrow: str | None = None) -> bytes:
    theme, art, tag = TEMPLATES.get(template, TEMPLATES["header"])
    dark = theme == "dark"
    img = _bg(theme).copy()
    c = Cv()
    _brand(c, 84, 104, eyebrow or tag, dark)
    col = (255, 255, 255) if dark else INK
    title = _PREFIX.sub("", (title or BRAND).strip()) or BRAND
    lines, size = _fit_title(c, title, ART_MAXW.get(art, 800))
    total = len(lines) * size * 1.08
    y = 330 - total / 2 + size * .84 + 24
    for ln in lines:
        c.text(84, y, ln, size, 800, col, "l")
        y += size * 1.08
    a = Cv(ART_W)
    ARTS.get(art, _art_mascot)(a)
    sc = (255, 255, 255) if dark else INK
    if art != "podium":
        a.sparkle(1060, 118, 22, sc)
        a.sparkle(1680, 440, 20, sc)
    return _finish(img, c, a)


def render_profile(*, name, **_ignored) -> bytes:
    """Приветственная карточка профиля: талисман + «Привет, имя!». Данные профиля идут подписью под ней."""
    img = _bg("dark").copy()
    c = Cv()
    _mascot(c, 262, 292, 1.18, wink=False, tongue=False)
    c.line([(556, 96), (556, 464)], 3, (255, 255, 255), caps=False, alpha=46)
    _brand(c, 612, 104, "УЧАСТНИК", True)
    first = (name or "").split("|", 1)[0].strip().split(" ")[0].strip() or "друг"
    first = first[:18]
    lines, size = _fit_title(c, f"Привет, {first}!", 820)
    if len(lines) == 1:
        size = min(size, 112)
        while c.width(lines[0], size, 800) > 820 and size > 44:
            size -= 4
    total = len(lines) * size * 1.08
    y = 330 - total / 2 + size * .84 + 24
    for ln in lines:
        c.text(612, y, ln, size, 800, (255, 255, 255), "l")
        y += size * 1.08
    c.sparkle(500, 120, 24, (255, 255, 255))
    c.sparkle(1410, 450, 22, (255, 255, 255))
    return _finish(img, c, None)
