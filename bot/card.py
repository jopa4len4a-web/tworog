"""Карточка профиля (PNG): графитовый градиент, стальные волны, серые пиксельные брызги."""
import io
import math
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .config import CURRENCY
from .utils import fmt

W, H = 1200, 660
SILVER = (214, 219, 226)
STEEL = (72, 78, 88)
FONT_PATHS = [
    "assets/fonts/Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]


def font(size: int):
    for p in FONT_PATHS:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _background(seed: int) -> Image.Image:
    img = Image.new("RGBA", (W, H))
    px = ImageDraw.Draw(img)
    for y in range(H):
        px.line([(0, y), (W, y)], fill=_lerp((13, 14, 16), (34, 36, 41), y / H) + (255,))
    rnd = random.Random(seed)
    ph = rnd.random() * 6
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    n = 24
    for i in range(n):
        near = 1 - abs(i - n * 0.55) / (n * 0.55)
        col = _lerp(STEEL, SILVER, max(0, near) ** 3)
        alpha = int(80 + 160 * max(0, near) ** 2)
        pts = []
        for x in range(0, W + 8, 8):
            y = (H * 0.30 + i * 15 + 80 * math.sin(x / 210 + i * 0.16 + ph)
                 + 35 * math.sin(x / 95 - i * 0.11))
            pts.append((x, y))
        d.line(pts, fill=col + (alpha,), width=3 if near > 0.8 else 2)
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(7)))
    img.alpha_composite(layer)
    return img


def _splash(img: Image.Image, corner: str, seed: int):
    rnd = random.Random(seed + (1 if corner == "tl" else 2))
    d = ImageDraw.Draw(img)
    s = 14
    for gx in range(24):
        for gy in range(16):
            dist = math.hypot(gx / 24, gy / 16)
            if rnd.random() < max(0, 1 - dist * 1.15) ** 1.6:
                x, y = (gx * s, gy * s) if corner == "tl" else (W - (gx + 1) * s, H - (gy + 1) * s)
                col = _lerp((70, 75, 84), (200, 205, 212), rnd.random())
                d.rectangle([x, y, x + s - 2, y + s - 2], fill=col + (255,))


def _fit(draw, text, f, maxw):
    if draw.textlength(text, font=f) <= maxw:
        return text
    while text and draw.textlength(text + "…", font=f) > maxw:
        text = text[:-1]
    return text + "…"


def make_card(*, user_id: int, name: str, username: str | None, rank: str, orders: int,
              turnover: float, framed: bool, avatar: bytes | None) -> bytes:
    img = _background(user_id)
    _splash(img, "tl", user_id)
    _splash(img, "br", user_id)

    size, ax, ay = 300, 90, (H - 300) // 2
    if avatar:
        av = Image.open(io.BytesIO(avatar)).convert("RGBA")
        m = min(av.size)
        av = av.crop(((av.width - m) // 2, (av.height - m) // 2, (av.width + m) // 2, (av.height + m) // 2))
        av = av.resize((size, size), Image.LANCZOS)
    else:
        av = Image.new("RGBA", (size, size), (44, 47, 53, 255))
        ImageDraw.Draw(av).text((size // 2, size // 2), (name[:1] or "?").upper(), font=font(150),
                                fill=(226, 229, 234, 255), anchor="mm")
    mask = Image.new("L", (size * 3, size * 3), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size * 3 - 1, size * 3 - 1], fill=255)
    mask = mask.resize((size, size), Image.LANCZOS)
    if framed:
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse([ax - 22, ay - 22, ax + size + 22, ay + size + 22], fill=SILVER + (170,))
        img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(18)))
        ring, rw = SILVER, 16
    else:
        ring, rw = (68, 72, 80), 6
    d = ImageDraw.Draw(img)
    d.ellipse([ax - rw, ay - rw, ax + size + rw, ay + size + rw], fill=ring + (255,))
    img.paste(av, (ax, ay), mask)

    x0 = 470
    d.text((x0, 150), "ПРОФИЛЬ", font=font(108), fill=(240, 242, 245))
    d.text((x0, 290), _fit(d, name, font(48), W - x0 - 60), font=font(48), fill=(240, 242, 245))
    if username:
        d.text((x0, 352), "@" + username, font=font(32), fill=(150, 157, 168))
    f = font(30)
    tw = d.textlength(rank, font=f)
    d.rounded_rectangle([x0, 406, x0 + tw + 44, 460], radius=27, fill=SILVER + (255,))
    d.text((x0 + 22, 433), rank, font=f, fill=(24, 26, 30), anchor="lm")
    d.text((x0, 492), f"Ордеров: {orders}", font=font(36), fill=(240, 242, 245))
    d.text((x0, 540), f"Оборот: {fmt(turnover)} {CURRENCY}", font=font(36), fill=(240, 242, 245))

    out = io.BytesIO()
    img.convert("RGB").save(out, "PNG", optimize=True)
    return out.getvalue()
