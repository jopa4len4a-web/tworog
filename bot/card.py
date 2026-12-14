"""Профильная карточка Twaraga в фирменном графитовом стиле."""
import io
import math

from PIL import Image, ImageDraw, ImageFont

from .config import CURRENCY, FRAME_DAYS
from .utils import fmt


def _font(size: int, bold: bool = False):
    try:
        from .fonts import load
        return load(size)
    except Exception:
        paths = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
        for path in paths:
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
        return ImageFont.load_default()


def _fit(text: str, font, draw, width: int) -> str:
    text = text or "Участник"
    while text and draw.textbbox((0, 0), text, font=font)[2] > width:
        text = text[:-2] + "…" if len(text) > 2 else text[:-1]
    return text


def make_card(*, user_id: int, name: str, username: str | None, rank: str, orders: int, turnover: float,
              best: float, days: int, avatar: bytes | None, next_name: str | None = None,
              progress: float = 0.0) -> bytes:
    W, H = 1200, 660
    im = Image.new("RGB", (W, H), "#25282e")
    px = im.load()
    top, bottom = (75, 80, 88), (27, 29, 33)
    phase = (user_id % 628) / 100
    for y in range(H):
        t = y / (H - 1)
        base = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        for x in range(W):
            glow = max(0, 1 - math.sqrt(((x - 210) / 620) ** 2 + ((y - 40) / 500) ** 2))
            wave = 2 * math.sin(x / 95 + phase) * (1 - t)
            px[x, y] = tuple(max(0, min(255, int(base[i] + glow * (17 + i * 2) + wave)))
                             for i in range(3))

    d = ImageDraw.Draw(im)
    d.rounded_rectangle((25, 25, 1175, 635), radius=38,
                        fill=(36, 39, 45), outline=(122, 128, 138), width=3)
    d.rounded_rectangle((33, 33, 1167, 627), radius=32,
                        outline=(15, 17, 20), width=2)
    d.line((70, 28, 1130, 28), fill=(154, 160, 170), width=2)

    # Avatar in the same raised graphite plate as the project's custom icons.
    d.ellipse((82, 164, 422, 504), fill=(24, 26, 30), outline=(122, 128, 138), width=7)
    d.ellipse((94, 176, 410, 492), outline=(72, 78, 88), width=3)
    if avatar:
        try:
            source = Image.open(io.BytesIO(avatar)).convert("RGB")
            side = min(source.size)
            left = (source.width - side) // 2
            upper = (source.height - side) // 2
            source = source.crop((left, upper, left + side, upper + side)).resize((296, 296), Image.Resampling.LANCZOS)
            mask = Image.new("L", (296, 296), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, 295, 295), fill=255)
            im.paste(source, (104, 186), mask)
            d = ImageDraw.Draw(im)
        except Exception:
            avatar = None
    if not avatar:
        initial_font = _font(142, True)
        initial = (name or "?")[:1].upper()
        d.text((252, 326), initial, font=initial_font, fill=(228, 232, 237), anchor="mm")

    framed = days >= FRAME_DAYS
    if framed:
        d.ellipse((75, 157, 429, 511), outline=(228, 232, 237), width=8)
        d.ellipse((67, 149, 437, 519), outline=(126, 133, 144), width=2)
        d.ellipse((365, 444, 429, 508), fill=(228, 232, 237), outline=(28, 30, 34), width=5)
        d.line((382, 475, 394, 487, 414, 463), fill=(35, 38, 43), width=7)

    tiny = _font(18, True)
    name_font = _font(58, True)
    user_font = _font(27)
    rank_font = _font(23, True)
    value_font = _font(36, True)
    label_font = _font(15, True)
    foot_font = _font(18)

    d.text((485, 76), "TWARAGA  /  PROFILE", font=tiny, fill=(173, 180, 190))
    safe_name = _fit(name or "Участник", name_font, d, 640)
    d.text((482, 137), safe_name, font=name_font, fill=(240, 242, 245))
    if username:
        d.text((487, 205), "@" + username, font=user_font, fill=(170, 178, 190))

    rank_text = _fit(rank, rank_font, d, 500)
    d.rounded_rectangle((485, 250, 485 + max(190, d.textbbox((0, 0), rank_text, font=rank_font)[2] + 46), 302),
                        radius=20, fill=(73, 78, 87), outline=(158, 165, 175), width=2)
    d.text((508, 263), rank_text, font=rank_font, fill=(238, 241, 245))

    d.line((485, 340, 1120, 340), fill=(91, 98, 108), width=2)
    metrics = [
        ("ОРДЕРОВ", str(orders)),
        (f"ОБОРОТ · {CURRENCY}", fmt(turnover)),
        ("ЛУЧШИЙ ОРДЕР", fmt(best)),
    ]
    starts = [490, 710, 930]
    for i, (label, value) in enumerate(metrics):
        x = starts[i]
        d.text((x, 384), value, font=value_font, fill=(239, 242, 246))
        d.text((x, 433), label, font=label_font, fill=(157, 165, 176))
        if i:
            d.line((x - 22, 375, x - 22, 460), fill=(75, 82, 92), width=2)

    nxt = next_name or "Максимальный статус"
    progress = max(0.0, min(1.0, float(progress))) if next_name else 1.0
    d.text((485, 510), ("До " if next_name else "") + nxt, font=foot_font, fill=(204, 210, 218))
    d.text((1120, 510), f"{round(progress * 100)}%", font=foot_font,
           fill=(239, 242, 246), anchor="ra")
    d.rounded_rectangle((485, 548, 1120, 562), radius=7, fill=(18, 20, 24), outline=(94, 101, 111), width=1)
    d.rounded_rectangle((485, 548, 485 + int(635 * progress), 562), radius=7, fill=(194, 200, 209))
    foot = "Рамка активности открыта" if framed else f"До рамки активности: {min(days, FRAME_DAYS)}/{FRAME_DAYS} дней"
    d.text((485, 590), foot, font=foot_font, fill=(157, 165, 176))

    out = io.BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue()
