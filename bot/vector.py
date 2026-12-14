"""SVG-first vector cards with a Pillow renderer that needs no native Cairo library."""
import asyncio
import html
import re
from pathlib import Path
from html.parser import HTMLParser
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont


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
    try:
        from .fonts import load
        return load(size)
    except Exception:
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
    """Build a dynamic, editable SVG card and rasterize it for Telegram photo messages."""
    raw = _display_text(body)
    if title == "Информация":
        lines = raw.splitlines()
        title = lines[0] if lines else "Информация"
        body = "\n".join(lines[1:]) if len(lines) > 1 else "Нет дополнительных сведений."
    else:
        body = raw
    title = _display_text(title) or "Информация"
    body = _display_text(body) or "Нет данных."
    try:
        return _svg_card(title, body, eyebrow)
    except Exception:
        return _render_pillow(title, body, eyebrow)


async def edit_card(bot, chat_id: int, message_id: int, text: str, reply_markup=None,
                   title: str = "Информация"):
    """Updates an existing vector card instead of leaving stale buttons/messages in the chat."""
    from aiogram.types import BufferedInputFile, InputMediaPhoto
    try:
        png = await asyncio.to_thread(render_card, title, text)
        media = InputMediaPhoto(media=BufferedInputFile(png, "tw_card.png"), caption=text)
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
