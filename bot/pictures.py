"""Raster template renderer for TWOROG Telegram cards.

PNG files live in the repository-level pictures/ directory. Text is rendered at runtime;
the source artwork remains untouched. Missing templates gracefully fall back to vector.py's
legacy heading renderer while the owner is uploading the image set.
"""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from . import fonts

ROOT = Path(__file__).resolve().parent.parent
PICTURES = ROOT / "pictures"

TEMPLATES = {
    "header": "header.png",
    "profile": "profile_card.png",
    "order": "order_card.png",
    "empty": "empty_state.png",
    "success": "success_card.png",
    "error": "error_card.png",
    "rank_up": "rank_up_card.png",
    "loading": "loading_card.png",
    "achievements": "achievements.png",
    "notification": "notification_card.png",
    "gift": "gift_card.png",
    "giveaway": "giveaway_card.png",
    "stats": "stats_card.png",
}


class _TextOnly(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str):
        self.parts.append(data)

    def handle_starttag(self, tag: str, attrs):
        if tag in {"br", "p", "li", "blockquote"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str):
        if tag in {"p", "li", "blockquote"}:
            self.parts.append("\n")


def plain_text(value: str) -> str:
    parser = _TextOnly()
    parser.feed(value or "")
    text = html.unescape("".join(parser.parts))
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]+", " ", text)
    lines = [" ".join(line.split()) for line in text.replace("\r", "").split("\n")]
    return "\n".join(line for line in lines if line).strip()


def choose_template(title: str, body: str = "") -> str:
    value = f"{title} {body}".casefold()
    rules = (
        (("розыгрыш", "победител", "участник розыгрыша"), "giveaway"),
        (("подарок", "gift"), "gift"),
        (("достижен", "награда", "ачив"), "achievements"),
        (("повышение ранга", "новый ранг", "ранг повышен"), "rank_up"),
        (("ошибка", "не удалось", "отклон", "не найден", "ошибоч"), "error"),
        (("успеш", "сделка завершена", "закрыто ордеров", "начислено"), "success"),
        (("статистика", "топ покупателей", "топ селлеров", "оборот чата"), "stats"),
        (("уведомлен", "оповещен"), "notification"),
        (("загрузка", "подождите"), "loading"),
        (("пока пусто", "нет открытых", "список пуст"), "empty"),
        (("ордер", "хав:", "позици", "активные хавы"), "order"),
    )
    for needles, name in rules:
        if any(needle in value for needle in needles):
            return name
    return "header"


def template_exists(name: str) -> bool:
    filename = TEMPLATES.get(name)
    return bool(filename and (PICTURES / filename).is_file())


def _fit_image(source: Image.Image, size: tuple[int, int]) -> Image.Image:
    source = source.convert("RGB")
    target_w, target_h = size
    scale = max(target_w / source.width, target_h / source.height)
    resized = source.resize(
        (round(source.width * scale), round(source.height * scale)),
        Image.Resampling.LANCZOS,
    )
    left = (resized.width - target_w) // 2
    top = (resized.height - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h)).convert("RGBA")


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    result: list[str] = []
    for paragraph in text.splitlines():
        words = paragraph.split()
        if not words:
            result.append("")
            continue
        line = words[0]
        for word in words[1:]:
            candidate = f"{line} {word}"
            if draw.textbbox((0, 0), candidate, font=font)[2] <= max_width:
                line = candidate
            else:
                result.append(line)
                line = word
        result.append(line)
    return result


def _draw_centered(draw, xy, text, font, fill, stroke_width=0):
    draw.text(
        xy, text, font=font, fill=fill, anchor="mm",
        stroke_width=stroke_width, stroke_fill=(0, 0, 0, 235),
    )


def render_picture_card(template: str, title: str, body: str = "") -> bytes | None:
    """Render a real uploaded PNG background with live text. None means use fallback."""
    filename = TEMPLATES.get(template)
    path = PICTURES / filename if filename else None
    if not path or not path.is_file():
        return None

    size = (1080, 560) if template == "header" else (1080, 1350)
    try:
        with Image.open(path) as source:
            image = _fit_image(source, size)
    except (OSError, ValueError):
        return None

    draw = ImageDraw.Draw(image)
    heading = plain_text(title) or "TWOROG"
    copy = plain_text(body)
    title_font = fonts.load(48 if template != "header" else 58, bold=True)
    body_font = fonts.load(29 if template != "header" else 25, bold=False)
    small_font = fonts.load(18, bold=True)

    if template == "header":
        title_y = 275
        max_width = 900
        body_start = 350
    else:
        # The supplied vertical artworks deliberately leave the center/lower center open.
        title_y = 650
        max_width = 860
        body_start = 730

    title_lines = _wrap(draw, heading, title_font, max_width)[:2]
    title_height = 62 if template == "header" else 58
    if len(title_lines) == 2:
        title_y -= 28
    for line in title_lines:
        _draw_centered(
            draw, (size[0] // 2, title_y), line, title_font,
            (247, 248, 251, 255), stroke_width=2,
        )
        title_y += title_height

    # Telegram's native caption remains the source of truth for message text.
    # Keep the raster artwork clean and avoid duplicating the caption on the image.

    import io
    output = io.BytesIO()
    image.convert("RGB").save(output, "PNG", optimize=True)
    return output.getvalue()



def render_profile_template(*, user_id, name, username, rank, orders, turnover, best, days,
                            frame_days, avatar, next_name, progress, currency, fmt) -> bytes | None:
    """Compose live profile data into the clean, text-free 4:5 profile artwork."""
    path = PICTURES / TEMPLATES["profile"]
    if not path.is_file():
        return None

    import io
    try:
        with Image.open(path) as source:
            image = _fit_image(source, (1080, 1350))
    except (OSError, ValueError):
        return None

    draw = ImageDraw.Draw(image)

    # Typography: strong display name, restrained secondary line, compact data.
    display_font = fonts.load(43, bold=True)
    username_font = fonts.load(27, bold=False)
    rank_font = fonts.load(42, bold=True)
    metric_font = fonts.load(35, bold=True)
    progress_font = fonts.load(24, bold=False)
    initials_font = fonts.load(88, bold=True)

    def fit_font(text: str, preferred: int, minimum: int, max_width: int, bold: bool):
        size = preferred
        font = fonts.load(size, bold=bold)
        while draw.textbbox((0, 0), text, font=font)[2] > max_width and size > minimum:
            size -= 2
            font = fonts.load(size, bold=bold)
        return font

    def centered_at(x: int, y: int, text: str, font, fill=(242, 244, 248, 255),
                    max_width=900):
        text = str(text)
        while draw.textbbox((0, 0), text, font=font)[2] > max_width and len(text) > 5:
            text = text[:-2].rstrip() + "…"
        draw.text((x, y), text, font=font, fill=fill, anchor="mm",
                  stroke_width=1, stroke_fill=(0, 0, 0, 220))

    # Avatar belongs inside the left circular frame, not over the right-side name plate.
    avatar_size = 292
    avatar_left, avatar_top = 101, 190
    try:
        if avatar:
            with Image.open(io.BytesIO(avatar)) as source:
                source = source.convert("RGB")
                side = min(source.size)
                source = source.crop(((source.width-side)//2, (source.height-side)//2,
                                      (source.width+side)//2, (source.height+side)//2))
                avatar_image = source.resize(
                    (avatar_size, avatar_size), Image.Resampling.LANCZOS
                ).convert("RGBA")
        else:
            avatar_image = Image.new("RGBA", (avatar_size, avatar_size), (15, 16, 18, 255))
            initials = "".join(part[0] for part in (name or "U").split()[:2]).upper()
            ImageDraw.Draw(avatar_image).text(
                (avatar_size//2, avatar_size//2), initials, font=initials_font,
                fill=(224, 228, 235, 255), anchor="mm"
            )
        mask = Image.new("L", (avatar_size, avatar_size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, avatar_size-1, avatar_size-1), fill=255)
        avatar_image.putalpha(mask)
        image.alpha_composite(avatar_image, (avatar_left, avatar_top))
        draw = ImageDraw.Draw(image)
    except (OSError, ValueError):
        pass

    # Name and username sit in the wide empty panel to the right of the avatar.
    display = name or "Участник"
    username_line = "@" + username.lstrip("@") if username else f"ID {user_id}"
    centered_at(704, 285, display,
                fit_font(display, 43, 27, 585, True), max_width=585)
    centered_at(704, 350, username_line,
                fit_font(username_line, 27, 20, 570, False),
                (180, 187, 199, 255), max_width=570)

    # Rank is centered inside the long angular plate.
    centered_at(540, 670, rank or "Без ранга",
                fit_font(rank or "Без ранга", 42, 28, 790, True),
                (239, 242, 247, 255), max_width=790)

    # Only values are drawn in the three empty metal frames.
    metric_values = (
        (202, str(orders)),
        (540, f"{fmt(turnover)} {currency}"),
        (878, f"{fmt(best)} {currency}"),
    )
    for x, value in metric_values:
        font = fit_font(value, 35, 23, 260, True)
        centered_at(x, 836, value, font, (245, 247, 250, 255), max_width=260)

    # Progress is a slim fill inside the long lower frame, with its label beneath.
    ratio = max(0.0, min(1.0, float(progress))) if next_name else 1.0
    left, right, bar_y = 140, 940, 1040
    draw.line((left, bar_y, right, bar_y), fill=(73, 78, 88, 220), width=10)
    if ratio > 0:
        draw.line((left, bar_y, left + int((right-left)*ratio), bar_y),
                  fill=(204, 211, 222, 255), width=10)
    progress_label = (
        f"{round(ratio*100)}%  ·  До следующего ранга: {next_name}"
        if next_name else "100%  ·  Максимальный ранг"
    )
    centered_at(540, 1100, progress_label,
                fit_font(progress_label, 24, 18, 850, False),
                (220, 225, 233, 255), max_width=850)

    # The seven printed circles are activity markers; illuminate only earned days.
    active_days = max(0, min(7, int(days)))
    dot_centers = (375, 430, 485, 540, 595, 650, 705)
    for index, x in enumerate(dot_centers):
        if index < active_days:
            draw.ellipse((x-9, 1150-9, x+9, 1150+9), fill=(205, 212, 223, 255))

    output = io.BytesIO()
    image.convert("RGB").save(output, "PNG", optimize=True)
    return output.getvalue()
