"""SVG-first vector cards with a Pillow renderer that needs no native Cairo library."""
import asyncio
import html
import re
from pathlib import Path
from html.parser import HTMLParser
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont, ImageFilter


class _Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in ("blockquote", "br", "p"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("blockquote", "p"):
            self.parts.append("\n")


def _plain(value: str) -> str:
    parser = _Plain()
    parser.feed(value or "")
    text = html.unescape("".join(parser.parts))
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    return text.strip()


def _wrap(text: str, font, draw, max_width: int) -> list[str]:
    lines = []
    for paragraph in text.splitlines() or [""]:
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        line = ""
        for word in words:
            test = f"{line} {word}".strip()
            if line and draw.textbbox((0, 0), test, font=font)[2] > max_width:
                lines.append(line)
                line = word
            else:
                line = test
        if line:
            lines.append(line)
    return lines or [""]


def _font(size: int, bold: bool = False):
    """Load real Cyrillic fonts. Body copy uses regular weight, headers use PT Sans Bold."""
    if bold:
        try:
            from .fonts import load
            return load(size)
        except Exception:
            pass
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass
    return ImageFont.load_default()


def _gradient_panel(image: Image.Image, box, top, bottom, radius=24):
    """Paint a vertical graphite/metal gradient clipped to a rounded rectangle."""
    x1, y1, x2, y2 = map(int, box)
    width, height = max(1, x2 - x1), max(1, y2 - y1)
    strip = Image.new("RGB", (1, height))
    px = strip.load()
    for y in range(height):
        t = y / max(1, height - 1)
        px[0, y] = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
    layer = strip.resize((width, height), Image.Resampling.BILINEAR)
    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, height - 1), radius=radius, fill=255)
    image.paste(layer, (x1, y1), mask)


def _wrap_lines(text: str, font, draw, max_width: int) -> list[str]:
    """Wrap long unbroken strings too, so labels cannot escape the card."""
    result = []
    for paragraph in (text or " ").splitlines() or [" "]:
        words = paragraph.split()
        if not words:
            result.append("")
            continue
        line = ""
        for word in words:
            candidate = f"{line} {word}".strip()
            if line and draw.textlength(candidate, font=font) > max_width:
                result.append(line)
                line = word
            else:
                line = candidate
            while draw.textlength(line, font=font) > max_width and len(line) > 1:
                cut = len(line)
                while cut > 1 and draw.textlength(line[:cut], font=font) > max_width:
                    cut -= 1
                result.append(line[:cut])
                line = line[cut:]
        if line:
            result.append(line)
    return result or [""]


def _card_rows(body: str, draw, body_font, label_font, value_font):
    """Convert command output to tactile table rows while preserving every line."""
    rows = []
    section_names = (
        "создать позицию", "закрыть ордер", "профиль и статистика",
        "активные позиции", "модерация", "proof",
    )
    for original in (body or "").splitlines():
        line = original.strip()
        if not line:
            if rows and rows[-1]["kind"] != "space":
                rows.append({"kind": "space"})
            continue

        lower = line.lower()
        is_section = bool(re.match(r"^\d+[.)]\s+", line)) and any(
            key in lower for key in section_names
        )
        if is_section:
            rows.append({"kind": "section", "text": re.sub(r"^\d+[.)]\s*", "", line)})
            continue

        bullet = bool(re.match(r"^(?:[•·–—-]|\d+[.)])\s*", line))
        if bullet:
            line = re.sub(r"^(?:[•·–—-]|\d+[.)])\s*", "", line)

        # Compact two-column rows for label/value facts. Long narrative lines
        # remain full-width so they never get squeezed into a tiny column.
        pair = re.split(r":\s+", line, maxsplit=1)
        if len(pair) == 2 and 1 <= len(pair[0]) <= 26:
            label, value = pair
            if draw.textlength(label, font=label_font) <= 260:
                wrapped = _wrap_lines(value, value_font, draw, 610)
                rows.append({"kind": "pair", "label": label, "lines": wrapped})
                continue

        wrapped = _wrap_lines(line, body_font, draw, 850)
        rows.append({"kind": "text", "lines": wrapped, "bullet": bullet})
    while rows and rows[-1]["kind"] == "space":
        rows.pop()
    return rows


def _render_card_pillow(title: str, body: str, eyebrow: str) -> bytes:
    """Dimensional graphite table card. Every glyph is drawn by Pillow, not SVG fonts."""
    width = 1200
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    eyebrow_font = _font(17, True)
    title_font = _font(48, True)
    body_font = _font(27, False)
    value_font = _font(28, True)
    label_font = _font(19, True)
    section_font = _font(24, True)
    small_font = _font(15, True)

    rows = _card_rows(body, probe, body_font, label_font, value_font)
    row_gap = 10
    row_heights = []
    for row in rows:
        if row["kind"] == "space":
            row_heights.append(8)
        elif row["kind"] == "section":
            row_heights.append(66)
        elif row["kind"] == "pair":
            row_heights.append(max(72, len(row["lines"]) * 39 + 30))
        else:
            row_heights.append(max(68, len(row["lines"]) * 39 + 28))

    title_lines = _wrap_lines(title, title_font, probe, 820)[:2]
    header_height = 218 if len(title_lines) == 1 else 270
    content_height = sum(row_heights) + max(0, len(rows) - 1) * row_gap
    height = max(500, min(3800, 32 + header_height + content_height + 140))
    image = Image.new("RGB", (width, height), (18, 20, 24))

    # Ambient light and faint brushed-metal atmosphere behind the raised plate.
    backdrop = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    glow = ImageDraw.Draw(backdrop)
    glow.ellipse((-260, -360, 720, 540), fill=(154, 164, 180, 34))
    glow.ellipse((760, 80, 1450, 760), fill=(87, 101, 122, 22))
    backdrop = backdrop.filter(ImageFilter.GaussianBlur(125))
    image = Image.alpha_composite(image.convert("RGBA"), backdrop).convert("RGB")
    d = ImageDraw.Draw(image)

    # Deep card shadow, sculpted metal perimeter, inset face and top bevel.
    shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle((28, 38, 1172, height - 24), radius=48, fill=(0, 0, 0, 190))
    image = Image.alpha_composite(image.convert("RGBA"), shadow.filter(ImageFilter.GaussianBlur(20))).convert("RGB")
    _gradient_panel(image, (24, 22, 1176, height - 32), (128, 137, 150), (37, 42, 50), 46)
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((28, 26, 1172, height - 36), radius=43,
                        outline=(191, 198, 208), width=2)
    d.rounded_rectangle((36, 34, 1164, height - 44), radius=36,
                        outline=(16, 19, 24), width=3)
    _gradient_panel(image, (46, 44, 1154, height - 54), (51, 58, 68), (27, 31, 38), 34)
    d = ImageDraw.Draw(image)
    d.arc((52, 40, 1148, 230), 198, 342, fill=(230, 235, 242), width=2)
    d.line((72, 48, 1128, 48), fill=(215, 221, 230), width=2)

    # Raised emblem plate, twin highlights and engraved mark.
    _gradient_panel(image, (72, 68, 166, 162), (93, 103, 119), (26, 30, 37), 24)
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((72, 68, 166, 162), radius=24, outline=(181, 190, 202), width=2)
    d.rounded_rectangle((80, 76, 158, 154), radius=18, outline=(12, 15, 20), width=2)
    d.line((91, 91, 147, 91), fill=(137, 148, 164), width=2)
    d.rounded_rectangle((96, 103, 142, 139), radius=7, outline=(232, 236, 242), width=3)
    d.line((105, 114, 133, 114), fill=(232, 236, 242), width=2)
    d.line((105, 122, 133, 122), fill=(232, 236, 242), width=2)
    d.line((105, 130, 125, 130), fill=(232, 236, 242), width=2)

    d.text((190, 78), eyebrow.upper(), font=eyebrow_font, fill=(177, 187, 201))
    title_y = 111
    for line in title_lines:
        d.text((190, title_y), line, font=title_font, fill=(244, 246, 249),
               stroke_width=1, stroke_fill=(65, 72, 82))
        title_y += 57

    # Status capsule on the right is intentionally restrained, with a raised edge.
    badge = "ORDER DESK"
    badge_box = d.textbbox((0, 0), badge, font=small_font)
    badge_w = badge_box[2] - badge_box[0] + 34
    bx = 1128 - badge_w
    _gradient_panel(image, (bx, 78, 1128, 112), (88, 98, 112), (36, 41, 49), 16)
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((bx, 78, 1128, 112), radius=16, outline=(132, 143, 158), width=1)
    d.text((bx + 17, 87), badge, font=small_font, fill=(220, 226, 234))

    divider_y = 188 if len(title_lines) == 1 else 245
    d.line((72, divider_y, 1128, divider_y), fill=(125, 136, 151), width=2)
    d.line((72, divider_y + 3, 1128, divider_y + 3), fill=(13, 16, 20), width=2)

    # Each value sits on a separate inset metal tile with a lower shadow and a
    # narrow light-catching left edge. Text is painted last and stays legible.
    y = divider_y + 26
    content_left, content_right = 72, 1128
    for idx, (row, rh) in enumerate(zip(rows, row_heights), 1):
        if row["kind"] == "space":
            y += rh + row_gap
            continue
        if row["kind"] == "section":
            _gradient_panel(image, (content_left, y + 4, content_right, y + rh), (81, 91, 106), (35, 41, 50), 18)
            d = ImageDraw.Draw(image)
            d.rounded_rectangle((content_left, y + 4, content_right, y + rh), radius=18,
                                outline=(125, 137, 153), width=1)
            d.rounded_rectangle((content_left + 9, y + 12, content_left + 47, y + rh - 4),
                                radius=12, fill=(17, 21, 27), outline=(134, 145, 160), width=1)
            d.text((content_left + 28, y + 23), f"{idx:02d}", font=small_font,
                   fill=(221, 227, 235), anchor="mm")
            d.text((content_left + 66, y + 20), row["text"], font=section_font,
                   fill=(244, 246, 249))
        else:
            top, bottom = (62, 70, 82), (34, 39, 47)
            if idx % 2 == 0:
                top, bottom = (55, 63, 75), (30, 35, 43)
            _gradient_panel(image, (content_left, y + 5, content_right, y + rh), top, bottom, 17)
            d = ImageDraw.Draw(image)
            d.rounded_rectangle((content_left, y + 5, content_right, y + rh), radius=17,
                                outline=(98, 109, 125), width=1)
            d.line((content_left + 18, y + 9, content_right - 18, y + 9),
                   fill=(174, 184, 198), width=1)
            d.rounded_rectangle((content_left + 9, y + 17, content_left + 14, y + rh - 7),
                                radius=3, fill=(164, 175, 190))
            if row["kind"] == "pair":
                d.text((content_left + 34, y + 22), row["label"].upper(),
                       font=label_font, fill=(163, 174, 190))
                value_y = y + 19
                for line in row["lines"]:
                    d.text((content_left + 330, value_y), line, font=value_font,
                           fill=(241, 244, 248))
                    value_y += 39
            else:
                text_x = content_left + (40 if row.get("bullet") else 34)
                if row.get("bullet"):
                    d.ellipse((content_left + 22, y + 34, content_left + 29, y + 41),
                              fill=(195, 203, 214))
                text_y = y + 19
                for line in row["lines"]:
                    d.text((text_x, text_y), line, font=body_font, fill=(225, 230, 237))
                    text_y += 39
        y += rh + row_gap

    # Bottom rail, counters and small engraved signature.
    footer_y = height - 98
    d.line((72, footer_y, 1128, footer_y), fill=(93, 104, 119), width=2)
    d.line((72, footer_y + 2, 1128, footer_y + 2), fill=(13, 16, 20), width=1)
    d.text((82, footer_y + 29), "TWOROG  /  PRIVATE ORDER SYSTEM",
           font=small_font, fill=(151, 162, 178))
    d.text((1118, footer_y + 29), f"{len([r for r in rows if r['kind'] != 'space']):02d} ROWS",
           font=small_font, fill=(183, 192, 205), anchor="ra")

    output = BytesIO()
    image.save(output, "PNG", optimize=True)
    return output.getvalue()



def _render_pillow(title: str, body: str, eyebrow: str) -> bytes:
    width = 1000
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    eyebrow_font = _font(17, True)
    title_font = _font(43, True)
    body_font = _font(27)
    small_font = _font(17, True)

    title_lines = _wrap(title, title_font, probe, 760)[:2]
    body_lines = _wrap(body, body_font, probe, 810)[:72]
    title_height = max(1, len(title_lines)) * 57
    body_top = 225 + title_height
    height = max(410, min(3650, body_top + len(body_lines) * 43 + 112))

    # Build a one-pixel-wide vertical gradient and scale it; avoid millions
    # of Python per-pixel operations for every Telegram reply card.
    strip = Image.new("RGB", (1, height))
    pixels = strip.load()
    top = (74, 79, 87)
    bottom = (28, 30, 34)
    for y in range(height):
        t = y / max(1, height - 1)
        pixels[0, y] = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
    im = strip.resize((width, height), Image.Resampling.BILINEAR)

    d = ImageDraw.Draw(im)
    # Основная металлическая пластина — та же геометрия, что у иконок проекта.
    d.rounded_rectangle((24, 24, 976, height - 24), radius=34,
                        fill=(35, 38, 43), outline=(122, 128, 138), width=3)
    d.rounded_rectangle((31, 31, 969, height - 31), radius=29,
                        outline=(13, 15, 18), width=2)
    d.arc((43, 34, 957, 220), 198, 342, fill=(112, 119, 130), width=2)
    d.line((62, 34, 938, 34), fill=(147, 153, 163), width=2)

    # Рельефная эмблема слева в шапке.
    d.rounded_rectangle((62, 62, 158, 158), radius=23,
                        fill=(28, 30, 34), outline=(122, 128, 138), width=3)
    d.line((76, 77, 144, 77), fill=(91, 97, 107), width=2)
    d.rounded_rectangle((88, 91, 132, 137), radius=7,
                        outline=(228, 232, 237), width=4)
    d.line((99, 105, 122, 105), fill=(228, 232, 237), width=3)
    d.line((99, 115, 122, 115), fill=(228, 232, 237), width=3)
    d.line((99, 125, 116, 125), fill=(228, 232, 237), width=3)

    d.text((184, 75), eyebrow.upper(), font=eyebrow_font, fill=(173, 180, 190))
    y = 105
    for line in title_lines:
        d.text((184, y), line, font=title_font, fill=(239, 242, 246),
               stroke_width=0)
        y += 57

    divider_y = max(188, 105 + title_height + 24)
    d.line((62, divider_y, 938, divider_y), fill=(94, 101, 112), width=2)
    d.line((62, divider_y + 2, 938, divider_y + 2), fill=(22, 24, 28), width=1)

    y = divider_y + 34
    for index, line in enumerate(body_lines):
        if not line:
            d.line((82, y + 9, 918, y + 9), fill=(65, 70, 78), width=1)
            y += 24
            continue
        d.text((86, y), line, font=body_font, fill=(222, 226, 232))
        y += 43

    # Нижняя кромка с небольшим бликом, без декоративной подписи-шума.
    footer_y = height - 66
    d.line((62, footer_y - 19, 938, footer_y - 19), fill=(77, 83, 93), width=1)
    d.text((82, footer_y), "TWARAGA", font=small_font, fill=(153, 160, 170))
    d.text((918, footer_y), "ORDERS", font=small_font, fill=(153, 160, 170), anchor="ra")

    out = BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue()

CARD_TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "cards" / "graphite-frame.svg"


_EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\uFE0F\u200d]+"
)


def _display_text(value: str) -> str:
    """Telegram HTML/custom emoji -> clean text suitable for a compact graphic card."""
    return _EMOJI_RE.sub(" ", _plain(value)).replace("\u00a0", " ").strip()


def _svg_card(title: str, body: str, eyebrow: str) -> bytes:
    """Render the repository's editable SVG card template through resvg."""
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    title_font = _font(38, True)
    body_font = _font(23, False)
    title_lines = _wrap(title, title_font, probe, 735)[:2]
    body_lines = _wrap(body, body_font, probe, 820)[:64]
    if not body_lines:
        body_lines = ["Нет данных."]

    title_top = 132
    title_step = 46
    divider_y = max(205, title_top + len(title_lines) * title_step + 18)
    body_top = divider_y + 48
    content = []
    y = body_top
    for line in body_lines:
        if not line:
            y += 18
            continue
        bullet = bool(re.match(r"^(?:[•·–—-]|\d+[.)])\s*", line))
        clean = re.sub(r"^(?:[•·–—-]|\d+[.)])\s*", "", line) if bullet else line
        if bullet:
            content.append(f'<circle cx="94" cy="{y-8}" r="4" fill="#b7bec9"/>')
            x = 116
        else:
            x = 92
        content.append(f'<text x="{x}" y="{y}" class="body">{html.escape(clean)}</text>')
        y += 38

    height = max(440, min(3400, y + 132))
    title_svg = "".join(
        f'<text x="188" y="{title_top+i*title_step}" class="title">{html.escape(line)}</text>'
        for i, line in enumerate(title_lines)
    )
    header = (
        '<g><rect x="66" y="62" width="92" height="92" rx="24" class="icon-plate"/>'
        '<path d="M91 88 H133 V127 H91 Z M99 99 H125 M99 108 H125 M99 117 H119" '
        'fill="none" stroke="#e7ebf0" stroke-width="4" stroke-linecap="round"/>'
        '</g>'
        f'<text x="188" y="82" class="eyebrow">{html.escape(eyebrow.upper())}</text>'
        + title_svg
    )
    template = CARD_TEMPLATE.read_text("utf-8")
    svg = (template
        .replace("{{HEIGHT}}", str(height))
        .replace("{{PLATE_HEIGHT}}", str(height - 52))
        .replace("{{HEADER}}", header)
        .replace("{{DIVIDER_Y}}", str(divider_y))
        .replace("{{CONTENT}}", "".join(content))
        .replace("{{FOOTER_Y}}", str(height - 82))
        .replace("{{FOOTER_TEXT_Y}}", str(height - 46)))
    try:
        import resvg_py
        return bytes(resvg_py.svg_to_bytes(svg_string=svg, width=1000, height=height))
    except Exception:
        try:
            import cairosvg
            return cairosvg.svg2png(bytestring=svg.encode("utf-8"), output_width=1000, output_height=height)
        except Exception:
            raise RuntimeError("SVG renderer unavailable")


def render_card(title: str, body: str, eyebrow: str = "TWOROG  /  ORDER SYSTEM") -> bytes:
    """Render a graphite table card; Cyrillic text is rasterized by Pillow itself."""
    raw = _display_text(body)
    if title == "Информация":
        lines = raw.splitlines()
        title = lines[0] if lines else "Информация"
        body = "\n".join(lines[1:]) if len(lines) > 1 else "Нет дополнительных сведений."
    else:
        body = raw
    title = _display_text(title) or "Информация"
    body = _display_text(body) or "Нет данных."
    return _render_card_pillow(title, body, eyebrow)


async def edit_card(bot, chat_id: int, message_id: int, text: str, reply_markup=None,
                   title: str = "Информация"):
    """Updates an existing vector card instead of leaving stale buttons/messages in the chat."""
    from aiogram.types import BufferedInputFile, InputMediaPhoto
    try:
        png = await asyncio.to_thread(render_card, title, text)
        media = InputMediaPhoto(media=BufferedInputFile(png, "tw_card.png"), caption=None)
        return await bot.edit_message_media(
            chat_id=chat_id, message_id=message_id, media=media, reply_markup=reply_markup
        )
    except Exception:
        try:
            return await bot.edit_message_caption(
                chat_id=chat_id, message_id=message_id, caption=text, reply_markup=reply_markup
            )
        except Exception:
            try:
                return await bot.edit_message_text(
                    chat_id=chat_id, message_id=message_id, text=text, reply_markup=reply_markup
                )
            except Exception:
                try:
                    await bot.edit_message_reply_markup(
                        chat_id=chat_id, message_id=message_id, reply_markup=None
                    )
                except Exception:
                    pass
                return None


async def send_text(message, text: str, reply_markup=None):
    """Send every command/notice as a branded vector card."""
    return await send_card(message, text, reply_markup=reply_markup)


async def answer_text(message, text: str, reply_markup=None):
    """Send a branded vector card without replying to an earlier message."""
    return await answer_card(message, text, reply_markup=reply_markup)


async def send_text_to(bot, chat_id: int, text: str, reply_markup=None):
    """Send a branded vector card to another Telegram chat."""
    return await send_card_to(bot, chat_id, text, reply_markup=reply_markup)


async def edit_text(bot, chat_id: int, message_id: int, text: str, reply_markup=None):
    """Edit an existing command card in place, preserving its inline keyboard."""
    return await edit_card(bot, chat_id, message_id, text, reply_markup=reply_markup)



async def send_card_to(bot, chat_id: int, text: str, reply_markup=None, title: str = "Информация"):
    """Отправить векторную карточку в произвольный чат (например, участнику после проверки proof)."""
    from aiogram.types import BufferedInputFile
    try:
        png = await asyncio.to_thread(render_card, title, text)
        return await bot.send_photo(chat_id, BufferedInputFile(png, "tw_card.png"), reply_markup=reply_markup)
    except Exception:
        return await bot.send_message(chat_id, text, reply_markup=reply_markup)


async def send_card(message, text: str, reply_markup=None, title: str = "Информация"):
    from aiogram.types import BufferedInputFile
    try:
        png = await asyncio.to_thread(render_card, title, text)
        return await message.reply_photo(BufferedInputFile(png, "tw_card.png"), reply_markup=reply_markup)
    except Exception:
        return await message.reply(text, reply_markup=reply_markup)


async def answer_card(message, text: str, reply_markup=None, title: str = "Информация"):
    from aiogram.types import BufferedInputFile
    try:
        png = await asyncio.to_thread(render_card, title, text)
        return await message.answer_photo(BufferedInputFile(png, "tw_card.png"), reply_markup=reply_markup)
    except Exception:
        return await message.answer(text, reply_markup=reply_markup)
