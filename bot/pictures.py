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

from PIL import Image, ImageDraw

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
    # Select artwork from the heading only. Looking into the body caused unrelated
    # help/admin messages mentioning "ордера" or "позиции" to become order cards.
    value = plain_text(title).casefold()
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


def _fit_text_font(draw, text: str, preferred: int, minimum: int, max_width: int,
                   bold: bool, weight: int | None = None):
    size = preferred
    font = fonts.load(size, bold=bold, weight=weight)
    while draw.textbbox((0, 0), text, font=font)[2] > max_width and size > minimum:
        size -= 2
        font = fonts.load(size, bold=bold, weight=weight)
    return font


def _draw_title_block(draw, title: str, *, center_x: int, center_y: int,
                      max_width: int, preferred: int, minimum: int,
                      line_gap: int, fill=(247, 248, 251, 255)):
    """Fit one or two title lines to the artwork instead of clipping long headings."""
    lines = _wrap(draw, title, fonts.load(preferred, bold=True, weight=750), max_width)
    if len(lines) > 2:
        # Keep the title concise on the artwork; the full text remains in Telegram.
        lines = [lines[0], " ".join(lines[1:])]
    lines = [line for line in lines if line]
    if not lines:
        return
    fitted = [
        (line, _fit_text_font(draw, line, preferred, minimum, max_width, True, 750))
        for line in lines
    ]
    total_height = len(fitted) * line_gap
    first_y = center_y - (total_height - line_gap) // 2
    for index, (line, font) in enumerate(fitted):
        while len(line) > 1 and draw.textbbox((0, 0), line, font=font)[2] > max_width:
            line = line[:-2].rstrip() + "…"
        draw.text((center_x, first_y + index * line_gap), line, font=font,
                  fill=fill, anchor="mm", stroke_width=1,
                  stroke_fill=(0, 0, 0, 230))


# Only artwork with a genuinely empty text zone gets a runtime title.
# Coordinates are per composition, not shared across all PNGs.
_DYNAMIC_TITLE_LAYOUT = {
    "header":       (280, 900, 58, 32, 68),
    "stats":        (690, 860, 64, 34, 72),
    "achievements": (820, 850, 58, 32, 66),
    "notification": (850, 850, 58, 32, 66),
    "gift":         (850, 850, 58, 32, 66),
    "giveaway":     (675, 850, 62, 34, 70),
}


def render_picture_card(template: str, title: str, body: str = "") -> bytes | None:
    """Return the supplied artwork without printing over text already baked into it.

    The PNG templates (success/error/empty/order/etc.) are finished compositions with
    their own typography and labels. Only header.png is a blank title plate.
    """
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

    layout = _DYNAMIC_TITLE_LAYOUT.get(template)
    if layout:
        center_y, max_width, preferred, minimum, line_gap = layout
        draw = ImageDraw.Draw(image)
        heading = plain_text(title) or "TWOROG"
        _draw_title_block(
            draw, heading, center_x=540, center_y=center_y,
            max_width=max_width, preferred=preferred,
            minimum=minimum, line_gap=line_gap,
        )

    # All changing details, values and long copy remain in Telegram's native caption.
    import io
    output = io.BytesIO()
    image.convert("RGB").save(output, "PNG", optimize=True)
    return output.getvalue()


def render_profile_template(*, user_id, name, username, rank, orders, turnover, best, days,
                            frame_days, avatar, next_name, progress, currency, fmt) -> bytes | None:
    """Render live profile data into the clean 1080x1350 profile artwork."""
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

    def fitted(text: str, preferred: int, minimum: int, width: int,
               bold: bool, weight: int | None = None):
        return _fit_text_font(draw, text, preferred, minimum, width, bold, weight)

    def centered(x: int, y: int, text: str, font, fill=(242, 244, 248, 255),
                 max_width: int = 900):
        text = str(text)
        while len(text) > 1 and draw.textbbox((0, 0), text, font=font)[2] > max_width:
            text = text[:-2].rstrip() + "…"
        draw.text((x, y), text, font=font, fill=fill, anchor="mm",
                  stroke_width=1, stroke_fill=(0, 0, 0, 225))

    # Avatar: fit exactly inside the existing circular metal frame.
    avatar_size = 342
    avatar_left, avatar_top = 78, 156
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
                (avatar_size//2, avatar_size//2), initials,
                font=fonts.load(84, bold=True), fill=(224, 228, 235, 255), anchor="mm"
            )
        mask = Image.new("L", (avatar_size, avatar_size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, avatar_size-1, avatar_size-1), fill=255)
        avatar_image.putalpha(mask)
        image.alpha_composite(avatar_image, (avatar_left, avatar_top))
        draw = ImageDraw.Draw(image)
    except (OSError, ValueError):
        pass

    # A full name is deliberately stacked: first name / surname / username.
    raw_name = (name or "Участник").strip()
    if "|" in raw_name:
        raw_name = raw_name.split("|", 1)[0].strip()
    parts = raw_name.split()
    first_name = parts[0] if parts else "Участник"
    surname = " ".join(parts[1:])
    name_x, name_width = 740, 530

    if surname:
        centered(name_x, 248, first_name,
                 fitted(first_name, 56, 32, name_width, True, 750), max_width=name_width)
        centered(name_x, 314, surname,
                 fitted(surname, 44, 27, name_width, True, 650),
                 (222, 227, 235, 255), max_width=name_width)
        username_y = 382
    else:
        centered(name_x, 278, first_name,
                 fitted(first_name, 52, 30, name_width, True, 750), max_width=name_width)
        username_y = 356

    username_line = "@" + username.lstrip("@") if username else f"ID {user_id}"
    centered(name_x, username_y, username_line,
             fitted(username_line, 27, 19, name_width, False, 450),
             (177, 187, 200, 255), max_width=name_width)

    # Rank name sits in the long, empty centre plate.
    rank_text = rank or "Без ранга"
    centered(540, 655, rank_text,
             fitted(rank_text, 46, 27, 780, True, 700), max_width=780)

    # The clean artwork has empty statistic windows; add labels as well as values.
    metrics = (
        (202, "ОРДЕРА", str(orders)),
        (540, "ОБОРОТ", f"{fmt(turnover)} {currency}"),
        (878, "ЛУЧШАЯ СДЕЛКА", f"{fmt(best)} {currency}"),
    )
    for x, label, value in metrics:
        centered(x, 808, label, fitted(label, 21, 15, 260, True, 600),
                 (165, 174, 188, 255), max_width=260)
        centered(x, 861, value, fitted(value, 39, 23, 270, True, 750),
                 (247, 248, 251, 255), max_width=270)

    # Progress track and caption are kept inside the lower long metal plate.
    ratio = max(0.0, min(1.0, float(progress))) if next_name else 1.0
    bar_left, bar_right, bar_y = 140, 940, 978
    draw.line((bar_left, bar_y, bar_right, bar_y),
              fill=(73, 78, 88, 220), width=10)
    if ratio > 0:
        draw.line((bar_left, bar_y, bar_left + int((bar_right-bar_left)*ratio), bar_y),
                  fill=(204, 211, 222, 255), width=10)
    progress_label = (
        f"{round(ratio*100)}%  ·  До следующего ранга: {next_name}"
        if next_name else "100%  ·  Максимальный ранг"
    )
    centered(540, 1034, progress_label,
             fitted(progress_label, 24, 17, 850, False, 500),
             (225, 229, 236, 255), max_width=850)

    # Activity progress uses the configured threshold, not a hard-coded seven days.
    required_days = max(1, min(7, int(frame_days)))
    active_days = max(0, min(required_days, int(days)))
    centered(
        540, 1138, f"АКТИВНОСТЬ  ·  {active_days} ИЗ {required_days} ДНЕЙ",
        fitted("АКТИВНОСТЬ  ·  0 ИЗ 3 ДНЕЙ", 20, 15, 650, True, 600),
        (180, 188, 201, 255), max_width=650,
    )
    dot_centers = (375, 430, 485, 540, 595, 650, 705)
    for index, x in enumerate(dot_centers):
        if index < active_days:
            draw.ellipse((x-9, 1175-9, x+9, 1175+9),
                         fill=(205, 212, 223, 255))

    centered(540, 1278, f"TWOROG  /  MEMBER ID  {user_id}",
             fonts.load(15, bold=False), (145, 151, 162, 255))

    output = io.BytesIO()
    image.convert("RGB").save(output, "PNG", optimize=True)
    return output.getvalue()
