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
