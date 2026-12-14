"""SVG-first vector cards with a Pillow renderer that needs no native Cairo library."""
import html
import re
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
    im = Image.new("RGB", (width, 600), "#11141a")
    px = im.load()
    for y in range(im.height):
        for x in range(width):
            t = (x / width * .48 + y / im.height * .52)
            glow = max(0, 1 - (((x - 850) / 650) ** 2 + ((y - 40) / 500) ** 2) ** .5)
            px[x, y] = (int(16 + 10*t + 10*glow), int(19 + 12*t + 13*glow), int(25 + 15*t + 17*glow))
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((26, 26, 974, 574), radius=38, fill=(255,255,255,5), outline=(115,128,148), width=2)
    draw.line((66, 28, 934, 28), fill=(190,199,213), width=2)
    eyebrow_font = _font(19, True)
    title_font = _font(48, True)
    body_font = _font(27)
    foot_font = _font(15, True)
    draw.text((92, 72), eyebrow, font=eyebrow_font, fill=(166,175,189))
    title_lines = _wrap(title, title_font, draw, 810)[:2]
    y = 132
    for line in title_lines:
        draw.text((92, y), line, font=title_font, fill=(244,246,249))
        y += 62
    draw.line((92, y + 10, 908, y + 10), fill=(66,74,88), width=2)
    body_lines = _wrap(body, body_font, draw, 810)
    body_lines = body_lines[:max(1, (500 - y) // 40)]
    y += 42
    for line in body_lines:
        if line:
            draw.text((94, y), line, font=body_font, fill=(212,218,227))
        else:
            draw.line((92, y + 8, 908, y + 8), fill=(55,62,74), width=1)
        y += 40
    draw.text((92, 536), "TWARAGA  ·  ORDER SYSTEM", font=foot_font, fill=(129,139,154))
    draw.text((730, 536), "VECTOR EDITION", font=foot_font, fill=(129,139,154))
    out = BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue()


def render_card(title: str, body: str, eyebrow: str = "TWARAGA  /  SYSTEM") -> bytes:
    if title == "Информация":
        content_lines = _plain(body).splitlines()
        title = content_lines[0] if content_lines else "Информация"
        body = "\n".join(content_lines[1:]) if len(content_lines) > 1 else " "
    # Pillow is deliberately used for Telegram transport: BotHost may not ship libcairo.
    # The layout is still authored as vector geometry and remains independent of Cairo.
    return _render_pillow(_plain(title), _plain(body), eyebrow)


async def send_card(message, text: str, reply_markup=None, title: str = "Информация"):
    from aiogram.types import BufferedInputFile
    try:
        png = render_card(title, text)
        return await message.reply_photo(BufferedInputFile(png, "tw_card.png"), reply_markup=reply_markup)
    except Exception:
        return await message.reply(text, reply_markup=reply_markup)


async def answer_card(message, text: str, reply_markup=None, title: str = "Информация"):
    from aiogram.types import BufferedInputFile
    try:
        png = render_card(title, text)
        return await message.answer_photo(BufferedInputFile(png, "tw_card.png"), reply_markup=reply_markup)
    except Exception:
        return await message.answer(text, reply_markup=reply_markup)
