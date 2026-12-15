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


def _fit_text_font(draw, text: str, preferred: int, minimum: int, max_width: int, bold: bool):
    size = preferred
    font = fonts.load(size, bold=bold)
    while draw.textbbox((0, 0), text, font=font)[2] > max_width and size > minimum:
        size -= 2
        font = fonts.load(size, bold=bold)
    return font


def _draw_title_block(draw, title: str, *, center_x: int, center_y: int,
                      max_width: int, preferred: int, minimum: int,
                      line_gap: int, fill=(247, 248, 251, 255)):
    """Fit one or two title lines to the artwork instead of clipping long headings."""
    lines = _wrap(draw, title, fonts.load(preferred, bold=True), max_width)
    if len(lines) > 2:
        # Keep the title concise on the artwork; the full text remains in Telegram.
        lines = [lines[0], " ".join(lines[1:])]
    lines = [line for line in lines if line]
    if not lines:
        return
    fitted = [
        (line, _fit_text_font(draw, line, preferred, minimum, max_width, True))
        for line in lines
    ]
    total_height = len(fitted) * line_gap
    first_y = center_y - (total_height - line_gap) // 2
    for index, (line, font) in enumerate(fitted):
        draw.text((center_x, first_y + index * line_gap), line, font=font,
                  fill=fill, anchor="mm", stroke_width=1,
                  stroke_fill=(0, 0, 0, 230))


# Every raster card uses the same typographic system, with a safe title zone
# tuned for the composition and aspect ratio of its own background.
_CARD_TITLE_LAYOUT = {
    "header":       (280, 900, 60, 34, 66),
    "order":        (630, 850, 48, 28, 58),
    "empty":        (650, 850, 50, 28, 60),
    "success":      (620, 850, 50, 28, 60),
    "error":        (620, 850, 50, 28, 60),
    "rank_up":      (610, 850, 54, 30, 64),
    "loading":      (650, 850, 48, 28, 58),
    "achievements": (620, 850, 50, 28, 60),
    "notification": (620, 850, 48, 27, 58),
    "gift":         (620, 850, 52, 29, 62),
    "giveaway":     (610, 850, 52, 29, 62),
    "stats":        (620, 850, 50, 28, 60),
}


def render_picture_card(template: str, title: str, body: str = "") -> bytes | None:
    """Render a template with consistent, adaptive PT Sans typography."""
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
    center_y, max_width, preferred, minimum, line_gap = _CARD_TITLE_LAYOUT.get(
        template, _CARD_TITLE_LAYOUT["order"]
    )
    _draw_title_block(
        draw, heading, center_x=size[0] // 2, center_y=center_y,
        max_width=max_width, preferred=preferred, minimum=minimum,
        line_gap=line_gap,
    )

    # Long copy and all rich formatting stay in Telegram's native message caption.
    import io
    output = io.BytesIO()
    image.convert("RGB").save(output, "PNG", optimize=True)
    return output.getvalue()


def render_profile_template(*, user_id, name, username, rank, orders, turnover, best, days,
                            frame_days, avatar, next_name, progress, currency, fmt) -> bytes | None:
    """Compose the dynamic profile into the supplied clean 4:5 profile artwork."""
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
    initials_font = fonts.load(88, bold=True)

    def fitted(text: str, preferred: int, minimum: int, width: int, bold: bool):
        return _fit_text_font(draw, text, preferred, minimum, width, bold)

    def centered(x: int, y: int, text: str, font, fill=(242, 244, 248, 255),
                 max_width=900):
        text = str(text)
        if draw.textbbox((0, 0), text, font=font)[2] > max_width:
            text = text.rstrip()
        draw.text((x, y), text, font=font, fill=fill, anchor="mm",
                  stroke_width=1, stroke_fill=(0, 0, 0, 225))

    # Crop the Telegram avatar into the metallic circular opening.
    avatar_size = 330
    avatar_left, avatar_top = 85, 175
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

    # Telegram full_name is split deliberately: first name above, surname below.
    name_parts = (name or "Участник").strip().split()
    first_name = name_parts[0] if name_parts else "Участник"
    surname = " ".join(name_parts[1:]) if len(name_parts) > 1 else ""
    name_x = 704
    if surname:
        centered(name_x, 260, first_name,
                 fitted(first_name, 48, 28, 560, True),
                 (247, 248, 251, 255), max_width=560)
        centered(name_x, 320, surname,
                 fitted(surname, 39, 24, 560, False),
                 (220, 225, 233, 255), max_width=560)
        username_y = 385
    else:
        centered(name_x, 285, first_name,
                 fitted(first_name, 48, 28, 560, True),
                 (247, 248, 251, 255), max_width=560)
        username_y = 365

    username_line = "@" + username.lstrip("@") if username else f"ID {user_id}"
    centered(name_x, username_y, username_line,
             fitted(username_line, 25, 19, 560, False),
             (170, 180, 194, 255), max_width=560)

    # Rank inside the long central plate.
    rank_text = rank or "Без ранга"
    centered(540, 675, rank_text,
             fitted(rank_text, 44, 27, 780, True),
             (242, 244, 248, 255), max_width=780)

    # Numeric values only: metric labels are already part of the background art.
    metric_values = (
        (202, str(orders)),
        (540, f"{fmt(turnover)} {currency}"),
        (878, f"{fmt(best)} {currency}"),
    )
    for x, value in metric_values:
        centered(x, 850, value, fitted(value, 38, 22, 255, True),
                 (247, 248, 251, 255), max_width=255)

    # Fill bar and label are vertically separated inside the long lower frame.
    ratio = max(0.0, min(1.0, float(progress))) if next_name else 1.0
    bar_left, bar_right, bar_y = 140, 940, 1000
    draw.line((bar_left, bar_y, bar_right, bar_y),
              fill=(73, 78, 88, 220), width=9)
    if ratio > 0:
        draw.line((bar_left, bar_y, bar_left + int((bar_right-bar_left)*ratio), bar_y),
                  fill=(204, 211, 222, 255), width=9)
    progress_label = (
        f"{round(ratio*100)}% · До следующего ранга: {next_name}"
        if next_name else "100% · Максимальный ранг"
    )
    centered(540, 1035, progress_label,
             fitted(progress_label, 23, 17, 850, False),
             (220, 225, 233, 255), max_width=850)

    # Illuminate only earned activity dots; the artwork provides the seven circles.
    active_days = max(0, min(7, int(days)))
    dot_centers = (375, 430, 485, 540, 595, 650, 705)
    for index, x in enumerate(dot_centers):
        if index < active_days:
            draw.ellipse((x-9, 1183-9, x+9, 1183+9), fill=(205, 212, 223, 255))

    output = io.BytesIO()
    image.convert("RGB").save(output, "PNG", optimize=True)
    return output.getvalue()
