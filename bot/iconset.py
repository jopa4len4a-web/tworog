"""Рисует набор графитовых иконок 100x100 для кастом-эмодзи (Pillow, без внешних файлов)."""
import io
import math

from PIL import Image, ImageDraw

S = 400                      # рисуем крупно, потом уменьшаем (сглаживание)
GLYPH = (228, 232, 237)
DARK = (34, 36, 40)


def _plate() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / S
        c = tuple(int(a + (b - a) * t) for a, b in zip((74, 79, 87), (28, 30, 34)))
        gd.line([(0, y), (S, y)], fill=c + (255,))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([8, 8, S - 8, S - 8], radius=96, fill=255)
    img.paste(grad, (0, 0), mask)
    d.rounded_rectangle([8, 8, S - 8, S - 8], radius=96, outline=(122, 128, 138, 255), width=6)
    d.arc([30, 22, S - 30, 200], 200, 340, fill=(255, 255, 255, 60), width=5)   # блик сверху
    return img


def _line(d, pts, w):
    d.line(pts, fill=GLYPH, width=w, joint="curve")
    for x, y in (pts[0], pts[-1]):
        d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=GLYPH)


def _scale(pts, k, cx=200, cy=200):
    return [(cx + (x - cx) * k, cy + (y - cy) * k) for x, y in pts]


def i_check(d): _line(d, [(110, 210), (175, 275), (295, 130)], 38)
def i_cross(d): _line(d, [(125, 125), (275, 275)], 36); _line(d, [(275, 125), (125, 275)], 36)


def i_star(d):
    pts = []
    for k in range(10):
        r = 112 if k % 2 == 0 else 48
        a = -math.pi / 2 + k * math.pi / 5
        pts.append((200 + r * math.cos(a), 208 + r * math.sin(a)))
    d.polygon(pts, fill=GLYPH)


def i_coin(d):
    d.ellipse([95, 95, 305, 305], outline=GLYPH, width=20)
    d.ellipse([160, 160, 240, 240], fill=GLYPH)


def i_ton(d):
    d.polygon([(105, 125), (295, 125), (200, 295)], fill=GLYPH)
    d.line([(200, 125), (200, 295)], fill=DARK, width=14)
    d.line([(105, 125), (295, 125)], fill=GLYPH, width=14)


def i_usdt(d):
    # Classic dollar sign: clear S curve crossed by two parallel vertical strokes.
    _line(d, [(270, 130), (240, 105), (195, 100), (150, 118), (130, 150),
              (140, 180), (185, 198), (230, 214), (265, 242), (255, 275),
              (215, 300), (170, 298), (130, 270)], 19)
    _line(d, [(185, 58), (185, 342)], 12)
    _line(d, [(215, 58), (215, 342)], 12)


def i_list(d):
    d.rounded_rectangle([118, 92, 282, 308], radius=22, outline=GLYPH, width=16)
    d.rounded_rectangle([160, 76, 240, 112], radius=12, fill=GLYPH)
    for y in (165, 215, 265):
        d.ellipse([145, y - 8, 161, y + 8], fill=GLYPH)
        d.line([(180, y), (255, y)], fill=GLYPH, width=14)


def i_card(d):
    d.rounded_rectangle([85, 125, 315, 275], radius=24, fill=GLYPH)
    d.rectangle([85, 160, 315, 190], fill=DARK)
    d.rounded_rectangle([110, 225, 175, 245], radius=8, fill=DARK)


def i_shield(d):
    d.polygon([(200, 84), (305, 122), (298, 220), (200, 316), (102, 220), (95, 122)], fill=GLYPH)
    d.line([(150, 195), (190, 235), (255, 160)], fill=DARK, width=26, joint="curve")


def i_crown(d):
    d.polygon([(98, 262), (98, 145), (155, 205), (200, 115), (245, 205), (302, 145), (302, 262)], fill=GLYPH)
    d.rounded_rectangle([98, 282, 302, 308], radius=10, fill=GLYPH)


def i_clock(d):
    d.ellipse([95, 95, 305, 305], outline=GLYPH, width=20)
    _line(d, [(200, 200), (200, 138)], 18)
    _line(d, [(200, 200), (248, 228)], 18)


def i_chart(d):
    _line(d, [(100, 275), (160, 205), (212, 240), (290, 140)], 26)
    d.polygon([(310, 112), (312, 182), (242, 120)], fill=GLYPH)


def i_user(d):
    d.ellipse([150, 90, 250, 190], fill=GLYPH)
    d.pieslice([105, 210, 295, 400], 180, 360, fill=GLYPH)


def i_fire(d):
    flame = [(200, 78), (262, 170), (288, 238), (258, 298), (200, 320), (142, 298), (112, 238), (150, 170)]
    d.polygon(flame, fill=GLYPH)
    d.polygon(_scale([(200, 190), (240, 245), (225, 290), (200, 300), (175, 290), (160, 245)], 1.0), fill=DARK)


def i_trophy(d):
    d.polygon([(125, 100), (275, 100), (265, 190), (200, 238), (135, 190)], fill=GLYPH)
    d.arc([75, 105, 150, 180], 90, 270, fill=GLYPH, width=14)
    d.arc([250, 105, 325, 180], 270, 90, fill=GLYPH, width=14)
    d.rectangle([185, 238, 215, 285], fill=GLYPH)
    d.rounded_rectangle([140, 285, 260, 312], radius=10, fill=GLYPH)


def i_medal(d):
    d.polygon([(135, 82), (185, 82), (225, 185), (175, 185)], fill=(160, 166, 175))
    d.polygon([(265, 82), (215, 82), (175, 185), (225, 185)], fill=GLYPH)
    d.ellipse([125, 160, 275, 310], fill=GLYPH)
    d.ellipse([155, 190, 245, 280], outline=DARK, width=12)


def i_photo(d):
    d.rounded_rectangle([90, 140, 310, 292], radius=26, fill=GLYPH)
    d.rounded_rectangle([150, 112, 250, 145], radius=10, fill=GLYPH)
    d.ellipse([155, 168, 245, 258], fill=DARK)
    d.ellipse([178, 191, 222, 235], fill=GLYPH)


def i_hourglass(d):
    d.polygon([(135, 100), (265, 100), (200, 200)], fill=GLYPH)
    d.polygon([(135, 300), (265, 300), (200, 200)], fill=GLYPH)
    d.rounded_rectangle([112, 78, 288, 100], radius=8, fill=GLYPH)
    d.rounded_rectangle([112, 300, 288, 322], radius=8, fill=GLYPH)


def i_calc(d):
    d.rounded_rectangle([120, 85, 280, 315], radius=24, outline=GLYPH, width=16)
    d.rounded_rectangle([148, 113, 252, 152], radius=8, fill=GLYPH)
    for r in range(3):
        for c in range(3):
            x, y = 158 + c * 42, 190 + r * 40
            d.ellipse([x - 11, y - 11, x + 11, y + 11], fill=GLYPH)


def i_bolt(d):
    d.polygon([(235, 82), (132, 218), (195, 218), (168, 322), (272, 180), (210, 180)], fill=GLYPH)


DRAWERS = {
    "coin": i_coin, "ton": i_ton, "usdt": i_usdt, "star": i_star, "list": i_list, "card": i_card, "shield": i_shield,
    "crown": i_crown, "clock": i_clock, "check": i_check, "cross": i_cross, "chart": i_chart,
    "medal": i_medal, "user": i_user, "fire": i_fire, "trophy": i_trophy, "photo": i_photo,
    "hourglass": i_hourglass, "calc": i_calc, "bolt": i_bolt,
}


def render(name: str, px: int = 100) -> bytes:
    img = _plate()
    glyph = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    DRAWERS[name](ImageDraw.Draw(glyph))
    img.alpha_composite(glyph)
    out = io.BytesIO()
    img.resize((px, px), Image.LANCZOS).save(out, "PNG", optimize=True)
    return out.getvalue()


def render_all() -> dict[str, bytes]:
    return {k: render(k) for k in DRAWERS}
