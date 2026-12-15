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

    if copy:
        lines = _wrap(draw, copy, body_font, max_width)
        max_lines = 3 if template == "header" else 11
        lines = lines[:max_lines]
        line_height = 36 if template == "header" else 40
        available_bottom = size[1] - (58 if template == "header" else 105)
        if body_start + len(lines) * line_height > available_bottom:
            body_start = max(title_y + 12, available_bottom - len(lines) * line_height)
        for line in lines:
            _draw_centered(
                draw, (size[0] // 2, body_start), line, body_font,
                (218, 223, 232, 255), stroke_width=1,
            )
            body_start += line_height
        if len(plain_text(body).split()) > 85 and template != "header":
            _draw_centered(
                draw, (size[0] // 2, size[1] - 62), "ПОДРОБНОСТИ В СООБЩЕНИИ НИЖЕ",
                small_font, (170, 179, 193, 255), stroke_width=1,
            )

    import io
    output = io.BytesIO()
    image.convert("RGB").save(output, "PNG", optimize=True)
    return output.getvalue()



def render_profile_template(*, user_id, name, username, rank, orders, turnover, best, days,
                            frame_days, avatar, next_name, progress, currency, fmt) -> bytes | None:
    """Profile composition over profile_card.png; no generated UI panels."""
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
    title = fonts.load(58, bold=True)
    name_font = fonts.load(48, bold=True)
    regular = fonts.load(28, bold=False)
    label_font = fonts.load(20, bold=True)
    value_font = fonts.load(38, bold=True)
    tiny = fonts.load(18, bold=False)

    def centered(y, text, font, fill=(242, 244, 248, 255), max_width=900):
        line = str(text)
        while draw.textbbox((0, 0), line, font=font)[2] > max_width and len(line) > 4:
            line = line[:-2].rstrip() + "…"
        _draw_centered(draw, (540, y), line, font, fill, stroke_width=1)

    # Avatar is a real Telegram photo, clipped to a clean circle.
    if avatar:
        try:
            with Image.open(io.BytesIO(avatar)) as source:
                source = source.convert("RGB")
                side = min(source.size)
                source = source.crop(((source.width-side)//2, (source.height-side)//2,
                                      (source.width+side)//2, (source.height+side)//2))
                source = source.resize((248, 248), Image.Resampling.LANCZOS).convert("RGBA")
            mask = Image.new("L", (248, 248), 0)
            ImageDraw.Draw(mask).ellipse((1, 1, 247, 247), fill=255)
            source.putalpha(mask)
            image.alpha_composite(source, (416, 155))
            draw = ImageDraw.Draw(image)
            draw.ellipse((411, 150, 669, 408), outline=(207, 214, 225, 210), width=4)
        except (OSError, ValueError):
            pass

    centered(455, name or "Участник", name_font, max_width=940)
    centered(510, "@" + username if username else f"ID {user_id}", regular,
             (177, 185, 198, 255), max_width=850)
    centered(585, rank or "Без ранга", title, (235, 238, 244, 255), max_width=900)

    # Three data columns, separated only by fine rules — no filled plaques.
    columns = [
        (220, "ОРДЕРА", str(orders)),
        (540, "ОБОРОТ", f"{fmt(turnover)} {currency}"),
        (860, "ЛУЧШАЯ СДЕЛКА", f"{fmt(best)} {currency}"),
    ]
    for x, label, value in columns:
        _draw_centered(draw, (x, 720), label, label_font, (167, 177, 192, 255))
        val_font = value_font
        while draw.textbbox((0, 0), value, font=val_font)[2] > 270 and val_font.size > 24:
            val_font = fonts.load(val_font.size - 2, bold=True)
        _draw_centered(draw, (x, 780), value, val_font, (247, 248, 251, 255), stroke_width=1)
    draw.line((95, 835, 985, 835), fill=(180, 190, 205, 110), width=2)

    centered(910, "ПРОГРЕСС РАНГА", label_font, (184, 192, 205, 255))
    p = max(0.0, min(1.0, float(progress))) if next_name else 1.0
    bar_left, bar_right, bar_y = 140, 940, 955
    draw.line((bar_left, bar_y, bar_right, bar_y), fill=(104, 112, 126, 180), width=12)
    if p > 0:
        draw.line((bar_left, bar_y, bar_left + int((bar_right-bar_left)*p), bar_y),
                  fill=(222, 229, 239, 255), width=12)
    next_text = (f"До следующего ранга: {next_name}" if next_name
                 else "Максимальный ранг достигнут")
    centered(1015, f"{round(p*100)}%  ·  {next_text}", regular,
             (218, 224, 233, 255), max_width=900)

    centered(1120, f"АКТИВНОСТЬ  ·  {min(days, frame_days)} ИЗ {frame_days} ДНЕЙ",
             label_font, (183, 192, 205, 255))
    start_x, spacing = 405, 45
    for i in range(7):
        x = start_x + i * spacing
        active = i < min(7, max(0, int(days)))
        color = (232, 237, 245, 255) if active else (75, 82, 94, 210)
        draw.ellipse((x-8, 1160-8, x+8, 1160+8), fill=color)

    draw.line((100, 1230, 980, 1230), fill=(155, 165, 180, 90), width=1)
    centered(1280, f"TWOROG  /  MEMBER ID  {user_id}", tiny,
             (143, 153, 169, 255), max_width=900)

    output = io.BytesIO()
    image.convert("RGB").save(output, "PNG", optimize=True)
    return output.getvalue()
