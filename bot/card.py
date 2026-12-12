"""Карточка профиля (PNG). Чистая векторная графика: графит, плавные линии, стекло, без пикселей.
Рисуем в 2× и уменьшаем — все края сглажены."""
import io
import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import fonts
from .config import CURRENCY, FRAME_DAYS
from .utils import fmt

W, H, SS = 1200, 660, 2
SILVER = (226, 230, 236)
STEEL = (96, 103, 115)
WHITE = (244, 246, 249)
MUTED = (150, 157, 168)


def _s(v):
    return int(round(v * SS))


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(len(a)))


def _text_w(d, txt, f, spacing=0.0):
    return d.textlength(txt, font=f) + spacing * max(0, len(txt) - 1)


def _text(d, xy, txt, f, fill, spacing=0.0, anchor="l"):
    x, y = xy
    if anchor == "r":
        x -= _text_w(d, txt, f, spacing)
    if not spacing:
        d.text((x, y), txt, font=f, fill=fill)
        return
    for ch in txt:
        d.text((x, y), ch, font=f, fill=fill)
        x += d.textlength(ch, font=f) + spacing


def _fit(d, txt, size, maxw):
    f = fonts.load(_s(size))
    while _text_w(d, txt, f) > _s(maxw) and size > 30:
        size -= 2
        f = fonts.load(_s(size))
    if _text_w(d, txt, f) > _s(maxw):
        while txt and _text_w(d, txt + "…", f) > _s(maxw):
            txt = txt[:-1]
        txt += "…"
    return txt, f


def _blend(img, fn):
    """Полупрозрачные элементы: рисуем на слое и смешиваем (ImageDraw на RGBA не смешивает альфу)."""
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    fn(ImageDraw.Draw(layer))
    img.alpha_composite(layer)


def _background(seed: int) -> Image.Image:
    img = Image.new("RGBA", (_s(W), _s(H)))
    d = ImageDraw.Draw(img)
    for y in range(_s(H)):
        d.line([(0, y), (_s(W), y)], fill=_lerp((12, 13, 16), (31, 33, 38), y / _s(H)) + (255,))
    # мягкий свет за аватаром и в правом верхнем углу
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    g.ellipse([_s(-20), _s(110), _s(520), _s(560)], fill=(255, 255, 255, 34))
    g.ellipse([_s(780), _s(-160), _s(1300), _s(260)], fill=(150, 165, 190, 26))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(_s(70))))
    # плавные линии-волны (справа, к левому краю растворяются)
    waves = Image.new("RGBA", img.size, (0, 0, 0, 0))
    wd = ImageDraw.Draw(waves)
    ph = (seed % 628) / 100.0
    n = 26
    for i in range(n):
        t = i / (n - 1)
        near = max(0.0, 1 - abs(t - 0.5) * 2)
        col = _lerp(STEEL, SILVER, near ** 2) + (int(60 + 150 * near ** 1.4),)
        pts = []
        for x in range(0, W + 6, 6):
            y = (H * 0.50 + (t - 0.5) * 250 * (0.55 + 0.45 * math.sin(x / 340 + ph))
                 + 46 * math.sin(x / 190 + ph + t * 2.2) + 22 * math.sin(x / 85 - ph + t * 4))
            pts.append((_s(x), _s(y)))
        wd.line(pts, fill=col, width=_s(1.6 if near > 0.7 else 1.1), joint="curve")
    fade = Image.linear_gradient("L").rotate(90).resize(img.size)
    fade = Image.eval(fade, lambda v: max(0, min(255, int((v - 40) * 1.4))))      # слева 0 -> справа 255
    a = ImageChops.multiply(waves.getchannel("A"), fade)
    waves.putalpha(a)
    img.alpha_composite(waves.filter(ImageFilter.GaussianBlur(_s(3))))
    img.alpha_composite(waves)
    return img


def _ring(img, cx, cy, r, width, framed):
    """Кольцо вокруг аватара: серебряный градиент (с рамкой) или тонкое тёмное."""
    d = ImageDraw.Draw(img)
    if not framed:
        d.ellipse([cx - r - width, cy - r - width, cx + r + width, cy + r + width],
                  outline=(78, 84, 95, 255), width=_s(3))
        return
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([cx - r - width, cy - r - width, cx + r + width, cy + r + width],
                                 outline=SILVER + (200,), width=width)
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(_s(14))))
    steps = 360
    for k in range(steps):
        a0 = k * 360 / steps - 90
        t = (math.sin(math.radians(a0 + 90 - 40)) + 1) / 2
        col = _lerp((120, 128, 142), (252, 253, 255), t) + (255,)
        d.arc([cx - r - width, cy - r - width, cx + r + width, cy + r + width], a0, a0 + 360 / steps + 0.6,
              fill=col, width=width)


def make_card(*, user_id: int, name: str, username: str | None, rank: str, orders: int, turnover: float,
              best: float, days: int, avatar: bytes | None, next_name: str | None = None,
              progress: float = 0.0) -> bytes:
    framed = days >= FRAME_DAYS
    img = _background(user_id)
    d = ImageDraw.Draw(img)

    # стеклянная панель
    panel = Image.new("RGBA", img.size, (0, 0, 0, 0))
    pd = ImageDraw.Draw(panel)
    box = [_s(34), _s(34), _s(W - 34), _s(H - 34)]
    pd.rounded_rectangle(box, radius=_s(44), fill=(255, 255, 255, 9), outline=(255, 255, 255, 44), width=_s(2))
    pd.rounded_rectangle([_s(36), _s(36), _s(W - 36), _s(H - 36)], radius=_s(42), outline=(0, 0, 0, 60), width=_s(1))
    img.alpha_composite(panel)

    # аватар
    size = 290
    cx, cy = _s(52 + 40 + size / 2 + 20), _s(H / 2)
    r = _s(size / 2)
    if avatar:
        av = Image.open(io.BytesIO(avatar)).convert("RGBA")
        m = min(av.size)
        av = av.crop(((av.width - m) // 2, (av.height - m) // 2, (av.width + m) // 2, (av.height + m) // 2))
        av = av.resize((r * 2, r * 2), Image.LANCZOS)
    else:
        av = Image.new("RGBA", (r * 2, r * 2), (40, 43, 50, 255))
        ad = ImageDraw.Draw(av)
        ff = fonts.load(_s(150))
        ad.text((r, r), (name[:1] or "?").upper(), font=ff, fill=(214, 219, 227, 255), anchor="mm")
    mask = Image.new("L", av.size, 0)
    ImageDraw.Draw(mask).ellipse([0, 0, av.width - 1, av.height - 1], fill=255)
    _ring(img, cx, cy, r, _s(11 if framed else 3), framed)
    img.paste(av, (cx - r, cy - r), mask)
    if framed:                                   # значок «рамка открыта»
        bx, by, br = cx + int(r * 0.72), cy + int(r * 0.72), _s(27)
        d.ellipse([bx - br, by - br, bx + br, by + br], fill=SILVER + (255,), outline=(20, 22, 26, 255), width=_s(4))
        d.line([(bx - _s(11), by + _s(1)), (bx - _s(3), by + _s(9)), (bx + _s(12), by - _s(9))],
               fill=(24, 26, 30, 255), width=_s(5), joint="curve")

    # правая часть
    x0 = 468
    lab = fonts.load(_s(22))
    _text(d, (_s(x0), _s(88)), "ПРОФИЛЬ", lab, MUTED, spacing=_s(7))
    txt, f = _fit(d, name, 68, W - x0 - 80)
    _text(d, (_s(x0), _s(122)), txt, f, WHITE)
    if username:
        _text(d, (_s(x0), _s(206)), "@" + username, fonts.load(_s(30)), (170, 178, 190))

    # статус-«таблетка»
    pf = fonts.load(_s(27))
    pw = int(_text_w(d, rank, pf)) + _s(44)
    py = _s(264)
    pill = Image.new("RGBA", (pw, _s(54)), (0, 0, 0, 0))
    pg = ImageDraw.Draw(pill)
    for y in range(_s(54)):
        pg.line([(0, y), (pw, y)], fill=_lerp((244, 246, 249), (176, 183, 194), y / _s(54)) + (255,))
    pm = Image.new("L", pill.size, 0)
    ImageDraw.Draw(pm).rounded_rectangle([0, 0, pw - 1, _s(54) - 1], radius=_s(27), fill=255)
    img.paste(pill, (_s(x0), py), pm)
    d.text((_s(x0) + _s(22), py + _s(27)), rank, font=pf, fill=(22, 24, 28), anchor="lm")

    # три показателя
    stats = [("ОРДЕРОВ", str(orders)), (f"ОБОРОТ, {CURRENCY}", fmt(turnover)), ("ЛУЧШИЙ ОРДЕР", fmt(best))]
    colw = (W - 34 - 60 - x0) / 3
    big, cap = fonts.load(_s(50)), fonts.load(_s(17))
    for i, (c, v) in enumerate(stats):
        sx = x0 + i * colw
        if i:
            _blend(img, lambda g, sx=sx: g.line([(_s(sx - 18), _s(352)), (_s(sx - 18), _s(430))],
                                                fill=(255, 255, 255, 40), width=_s(2)))
        _text(d, (_s(sx), _s(346)), v, big, WHITE)
        _text(d, (_s(sx), _s(410)), c, cap, MUTED, spacing=_s(2.2))

    # прогресс до следующего статуса
    by0, bx1 = 505, W - 34 - 60
    label = f"До {next_name}" if next_name else "Максимальный статус"
    _text(d, (_s(x0), _s(466)), label, fonts.load(_s(23)), (186, 192, 202))
    pct = f"{int(progress * 100)}%" if next_name else "100%"
    _text(d, (_s(bx1), _s(466)), pct, fonts.load(_s(23)), WHITE, anchor="r")
    _blend(img, lambda g: g.rounded_rectangle([_s(x0), _s(by0), _s(bx1), _s(by0 + 14)], radius=_s(7),
                                              fill=(255, 255, 255, 30)))
    fillw = _s((bx1 - x0) * (progress if next_name else 1.0))
    if fillw > _s(14):
        bar_img = Image.new("RGBA", (fillw, _s(14)), (0, 0, 0, 0))
        bd = ImageDraw.Draw(bar_img)
        for x in range(fillw):
            bd.line([(x, 0), (x, _s(14))], fill=_lerp((120, 128, 142), (250, 251, 253), x / fillw) + (255,))
        bm = Image.new("L", bar_img.size, 0)
        ImageDraw.Draw(bm).rounded_rectangle([0, 0, fillw - 1, _s(14) - 1], radius=_s(7), fill=255)
        img.paste(bar_img, (_s(x0), _s(by0)), bm)

    foot = "Рамка активности открыта" if framed else f"До рамки: {min(days, FRAME_DAYS)}/{FRAME_DAYS} активных дней"
    _text(d, (_s(x0), _s(548)), foot, fonts.load(_s(21)), MUTED)

    out = io.BytesIO()
    img.convert("RGB").resize((W, H), Image.LANCZOS).save(out, "PNG", optimize=True)
    return out.getvalue()
