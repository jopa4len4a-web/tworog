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
    draw_probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    eyebrow_font = _font(19, True)
    title_font = _font(46, True)
    body_font = _font(27)
    foot_font = _font(15, True)

    title_lines = _wrap(title, title_font, draw_probe, 810)[:2]
    body_lines = _wrap(body, body_font, draw_probe, 810)[:70]
    top = 132 + max(1, len(title_lines)) * 60 + 42
    height = max(500, min(3900, top + len(body_lines) * 40 + 110))

    im = Image.new("RGB", (width, height), "#11141a")
    px = im.load()
    for y in range(height):
        ty = y / max(1, height)
        for x in range(width):
            tx = x / width
            glow = max(0.0, 1.0 - (((x - 850) / 650) ** 2 + ((y - 40) / 700) ** 2) ** 0.5)
            mix = tx * .42 + ty * .28
            px[x, y] = (
                int(16 + 10 * mix + 10 * glow),
                int(19 + 12 * mix + 13 * glow),
                int(25 + 15 * mix + 17 * glow),
            )

    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((26, 26, 974, height - 26), radius=38,
                           fill=(30, 35, 44), outline=(115, 128, 148), width=2)
    draw.line((66, 28, 934, 28), fill=(190, 199, 213), width=2)
    draw.text((92, 72), eyebrow, font=eyebrow_font, fill=(166, 175, 189))

    y = 132
    for line in title_lines:
        draw.text((92, y), line, font=title_font, fill=(244, 246, 249))
        y += 60
    y += 20
    draw.line((92, y, 908, y), fill=(66, 74, 88), width=2)
    y += 34

    for line in body_lines:
        if line:
            draw.text((94, y), line, font=body_font, fill=(212, 218, 227))
        else:
            draw.line((92, y + 8, 908, y + 8), fill=(55, 62, 74), width=1)
        y += 40

    footer_y = height - 72
    draw.text((92, footer_y), "TWARAGA  ·  ORDER SYSTEM", font=foot_font, fill=(129, 139, 154))
    draw.text((908, footer_y), "VECTOR EDITION", font=foot_font, fill=(129, 139, 154), anchor="ra")
    out = BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue()

def render_card(title: str, body: str, eyebrow: str = "TWARAGA  /  SYSTEM") -> bytes:
    if title == "Информация":
        content_lines = _plain(body).splitlines()
        title = content_lines[0] if content_lines else "Информация"
        body = "\n".join(content_lines[1:]) if len(content_lines) > 1 else " "
    title = _plain(title)
    body = _plain(body)
    lines = []
    for paragraph in body.splitlines() or [""]:
        words = paragraph.split()
        line = ""
        for word in words:
            test = (line + " " + word).strip()
            if line and len(test) > 43:
                lines.append(line)
                line = word
            else:
                line = test
        lines.append(line)
    lines = lines[:70]
    height = max(500, 300 + len(lines) * 42)
    body_svg = "".join(
        f'<text x="94" y="{260 + i*42}" class="body">{html.escape(line)}</text>'
        for i, line in enumerate(lines)
    )
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="{height}" viewBox="0 0 1000 {height}">
      <defs><linearGradient id="bg" x2="1" y2="1"><stop stop-color="#101216"/><stop offset=".55" stop-color="#20242b"/><stop offset="1" stop-color="#111318"/></linearGradient>
      <linearGradient id="edge"><stop stop-color="#8c96a5"/><stop offset=".5" stop-color="#f4f6fa"/><stop offset="1" stop-color="#68717f"/></linearGradient></defs>
      <rect width="1000" height="{height}" fill="url(#bg)"/>
      <rect x="26" y="26" width="948" height="{height-52}" rx="38" fill="#202630" stroke="#ffffff" stroke-opacity=".16" stroke-width="2"/>
      <path d="M66 28 H934" stroke="url(#edge)" stroke-width="3"/>
      <text x="92" y="100" class="eyebrow">{html.escape(eyebrow)}</text>
      <text x="92" y="178" class="title">{html.escape(title[:70])}</text>
      <path d="M92 210 H908" stroke="#ffffff" stroke-opacity=".16"/>
      {body_svg}
      <text x="92" y="{height-60}" class="foot">TWARAGA  ·  ORDER SYSTEM</text>
      <style>text {{ font-family: "DejaVu Sans", sans-serif; }} .eyebrow {{fill:#a6afbd;font-size:19px;font-weight:700;letter-spacing:5px}} .title {{fill:#f4f6f9;font-size:44px;font-weight:700}} .body {{fill:#d4dae3;font-size:25px}} .foot {{fill:#818b9a;font-size:15px;font-weight:700;letter-spacing:2px}}</style>
    </svg>'''
    # Stable Pillow renderer: no cairo/resvg native libraries required on BotHost.
    return _render_pillow(title, body, eyebrow)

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
