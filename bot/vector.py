"""Universal SVG message cards for every bot command and event."""
import html
import re
from html.parser import HTMLParser

import cairosvg


class _Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in ("blockquote", "br", "p"):
            self.parts.append("\n")
        elif tag in ("b", "strong"):
            self.parts.append("")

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


def _wrap(text: str, limit: int = 39) -> list[str]:
    result = []
    for paragraph in text.splitlines() or [""]:
        words = paragraph.split()
        if not words:
            result.append("")
            continue
        line = ""
        for word in words:
            while len(word) > limit:
                if line:
                    result.append(line)
                    line = ""
                result.append(word[:limit])
                word = word[limit:]
            if not word:
                continue
            if line and len(line) + len(word) + 1 > limit:
                result.append(line)
                line = word
            else:
                line = (line + " " + word).strip()
        if line:
            result.append(line)
    return result or [""]


def render_card(title: str, body: str, eyebrow: str = "TWARAGA  /  SYSTEM") -> bytes:
    if title == "Информация":
        content_lines = _plain(body).splitlines()
        title = content_lines[0] if content_lines else "Информация"
        body = "\\n".join(content_lines[1:]) if len(content_lines) > 1 else " "
    title_lines = _wrap(_plain(title), 25)[:2]
    body_lines = _wrap(_plain(body), 43)
    max_body = max(1, (3600 - 470 - len(title_lines) * 68) // 42)
    body_lines = body_lines[:max_body]
    height = max(500, 470 + len(title_lines) * 68 + len(body_lines) * 42)
    title_svg = "".join(
        f'<text x="92" y="{178 + i*68}" class="title">{html.escape(line)}</text>'
        for i, line in enumerate(title_lines)
    )
    start_y = 250 + len(title_lines) * 68
    rows = []
    for i, line in enumerate(body_lines):
        y = start_y + i * 42
        if not line:
            rows.append(f'<path d="M92 {y-15} H908" stroke="#ffffff" stroke-opacity=".08"/>')
        else:
            rows.append(f'<text x="94" y="{y}" class="body">{html.escape(line)}</text>')
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="{height}" viewBox="0 0 1000 {height}">
      <defs>
        <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#101216"/><stop offset=".55" stop-color="#20242b"/><stop offset="1" stop-color="#111318"/></linearGradient>
        <linearGradient id="edge" x1="0" y1="0" x2="1" y2="0"><stop stop-color="#8c96a5"/><stop offset=".5" stop-color="#f4f6fa"/><stop offset="1" stop-color="#68717f"/></linearGradient>
        <radialGradient id="glow"><stop stop-color="#b6c0d0" stop-opacity=".19"/><stop offset="1" stop-color="#b6c0d0" stop-opacity="0"/></radialGradient>
      </defs>
      <rect width="1000" height="{height}" fill="url(#bg)"/>
      <circle cx="930" cy="20" r="420" fill="url(#glow)"/>
      <circle cx="0" cy="{height}" r="360" fill="url(#glow)"/>
      <rect x="26" y="26" width="948" height="{height-52}" rx="38" fill="#ffffff" fill-opacity=".025" stroke="#ffffff" stroke-opacity=".16" stroke-width="2"/>
      <path d="M66 27 H934" stroke="url(#edge)" stroke-opacity=".6" stroke-width="3"/>
      <text x="92" y="100" class="eyebrow">{html.escape(eyebrow)}</text>
      {title_svg}
      <path d="M92 {start_y-38} H908" stroke="#ffffff" stroke-opacity=".16"/>
      {"".join(rows)}
      <text x="92" y="{height-72}" class="foot">TWARAGA  ·  ORDER SYSTEM</text>
      <text x="908" y="{height-72}" text-anchor="end" class="foot">VECTOR EDITION</text>
      <style>
        text {{ font-family: "PT Sans", "DejaVu Sans", Arial, sans-serif; }}
        .eyebrow {{ fill:#a6afbd; font-size:19px; font-weight:700; letter-spacing:5px; }}
        .title {{ fill:#f4f6f9; font-size:48px; font-weight:700; }}
        .body {{ fill:#d4dae3; font-size:27px; }}
        .foot {{ fill:#818b9a; font-size:15px; font-weight:700; letter-spacing:2px; }}
      </style>
    </svg>'''
    return cairosvg.svg2png(bytestring=svg.encode("utf-8"), output_width=1000, output_height=height)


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
