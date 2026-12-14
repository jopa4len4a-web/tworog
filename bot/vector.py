"""TWOROG message chrome: decorative title banners, native Telegram body text."""
import asyncio
import html
import re
from collections import OrderedDict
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
        if tag in ("blockquote", "br", "p", "li"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("blockquote", "p", "li"):
            self.parts.append("\n")


def _plain(value: str) -> str:
    parser = _Plain()
    parser.feed(value or "")
    return html.unescape("".join(parser.parts)).strip()


_EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\uFE0F\u200d]+"
)


def _display_text(value: str) -> str:
    return _EMOJI_RE.sub(" ", _plain(value)).replace("\u00a0", " ").strip()


def _font(size: int, bold: bool = False):
    """Use a font whose Cyrillic glyph coverage was checked at load time."""
    from .fonts import load
    return load(size, bold=bold)


def _gradient_panel(image: Image.Image, box, top, bottom, radius=24):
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


def _wrap_title(title: str, font, draw, max_width: int) -> list[str]:
    words = title.split()
    if not words:
        return ["TWOROG"]
    lines, line = [], ""
    for word in words:
        candidate = f"{line} {word}".strip()
        if line and draw.textlength(candidate, font=font) > max_width:
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    if len(lines) > 2:
        lines = [lines[0], (lines[1] + " " + " ".join(lines[2:])).strip()]
        while draw.textlength(lines[1], font=font) > max_width and len(lines[1]) > 3:
            lines[1] = lines[1][:-2].rstrip() + "…"
    return lines[:2]


def render_heading(title: str, eyebrow: str = "TWOROG  /  ORDER DESK") -> bytes:
    """Render only the heading. All explanatory copy stays native Telegram text."""
    title = _display_text(title) or "TWOROG"
    width, height = 1200, 286
    image = Image.new("RGB", (width, height), (17, 20, 25))
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((-260, -330, 710, 460), fill=(151, 165, 186, 38))
    gd.ellipse((780, 30, 1430, 540), fill=(87, 112, 145, 28))
    image = Image.alpha_composite(image.convert("RGBA"), glow.filter(ImageFilter.GaussianBlur(92))).convert("RGB")

    # Raised graphite plate with a thin machined-metal edge.
    shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((30, 34, 1170, 268), radius=40, fill=(0, 0, 0, 190))
    image = Image.alpha_composite(image.convert("RGBA"), shadow.filter(ImageFilter.GaussianBlur(15))).convert("RGB")
    _gradient_panel(image, (24, 18, 1176, 258), (126, 137, 154), (36, 42, 52), 38)
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((29, 23, 1171, 253), radius=34, outline=(187, 197, 211), width=2)
    d.rounded_rectangle((37, 31, 1163, 245), radius=28, outline=(15, 18, 23), width=3)
    _gradient_panel(image, (46, 40, 1154, 236), (48, 57, 70), (24, 29, 37), 24)

    # A single restrained accent rail gives the header a recognizable silhouette.
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((66, 64, 74, 212), radius=4, fill=(161, 184, 211))
    d.line((92, 54, 1110, 54), fill=(137, 150, 169), width=1)
    d.line((92, 222, 1110, 222), fill=(13, 17, 23), width=2)

    eyebrow_font = _font(16, True)
    title_font = _font(58 if len(title) < 27 else 50, True)
    small_font = _font(14, True)
    probe = ImageDraw.Draw(image)
    lines = _wrap_title(title, title_font, probe, 870)
    d.text((100, 72), eyebrow.upper(), font=eyebrow_font, fill=(169, 183, 201))
    title_y = 111 if len(lines) == 1 else 94
    for line in lines:
        # A restrained shadow improves contrast without turning the type into an effect.
        d.text((102, title_y + 2), line, font=title_font, fill=(10, 13, 18))
        d.text((100, title_y), line, font=title_font, fill=(246, 248, 251))
        title_y += 62

    # Small engraved index plate, intentionally not competing with the heading.
    d.rounded_rectangle((1010, 88, 1118, 190), radius=18,
                        fill=(28, 34, 43), outline=(111, 126, 147), width=2)
    d.rounded_rectangle((1018, 96, 1110, 182), radius=13,
                        outline=(13, 17, 22), width=1)
    d.text((1064, 126), "TW", font=small_font, fill=(215, 224, 235), anchor="mm")
    d.line((1037, 148, 1091, 148), fill=(102, 119, 142), width=1)
    d.text((1064, 164), "ORDERS", font=small_font, fill=(151, 166, 185), anchor="mm")

    out = BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()


def _split_heading(text: str, explicit_title: str | None = None):
    """Only promote an intentional first-line heading; never rasterize message copy."""
    if explicit_title and explicit_title != "Информация":
        return _display_text(explicit_title) or "TWOROG", text
    lines = (text or "").splitlines()
    if len(lines) < 2:
        return None, text
    first_index = next((i for i, line in enumerate(lines) if line.strip()), None)
    if first_index is None:
        return None, text
    first = lines[first_index]
    if not re.search(r"</?(?:b|strong|u)(?:\s|>)", first, re.I):
        return None, text
    title = _display_text(first)
    if not title or len(title) > 72:
        return None, text
    body = "\n".join(lines[first_index + 1:]).lstrip()
    return title, body


# Kept as a compatibility entry point: this is now deliberately a heading-only image.
def render_card(title: str, body: str = "", eyebrow: str = "TWOROG  /  ORDER DESK") -> bytes:
    return render_heading(title, eyebrow)


_HEADER_MESSAGES: OrderedDict[tuple[int, int], int] = OrderedDict()
_HEADER_LIMIT = 512


def _remember_header(chat_id: int, body_message_id: int, header_message_id: int):
    key = (chat_id, body_message_id)
    _HEADER_MESSAGES[key] = header_message_id
    _HEADER_MESSAGES.move_to_end(key)
    while len(_HEADER_MESSAGES) > _HEADER_LIMIT:
        _HEADER_MESSAGES.popitem(last=False)


async def _send_split(bot, chat_id: int, text: str, reply_markup=None,
                      reply_to_message_id: int | None = None, title: str | None = None):
    from aiogram.types import BufferedInputFile

    heading, body = _split_heading(text, title)
    if not heading:
        return await bot.send_message(
            chat_id, text, reply_markup=reply_markup,
            reply_to_message_id=reply_to_message_id
        )

    try:
        png = await asyncio.to_thread(render_heading, heading)
        body_units = len(body.encode("utf-16-le")) // 2
        # Telegram captions support up to 1024 UTF-16 units. Keep short layouts
        # in one message; only long copy gets a separate native text message.
        if body_units <= 1024:
            header = await bot.send_photo(
                chat_id, BufferedInputFile(png, "tworog-heading.png"),
                caption=body or None, parse_mode="HTML" if body else None,
                reply_markup=reply_markup,
                reply_to_message_id=reply_to_message_id
            )
            _remember_header(chat_id, header.message_id, header.message_id)
            return header
        header = await bot.send_photo(
            chat_id, BufferedInputFile(png, "tworog-heading.png"),
            reply_to_message_id=reply_to_message_id
        )
    except Exception:
        return await bot.send_message(
            chat_id, text, reply_markup=reply_markup,
            reply_to_message_id=reply_to_message_id
        )

    message = await bot.send_message(
        chat_id, body, reply_markup=reply_markup,
        reply_to_message_id=header.message_id
    )
    _remember_header(chat_id, message.message_id, header.message_id)
    return message


async def send_text(message, text: str, reply_markup=None):
    return await _send_split(
        message.bot, message.chat.id, text, reply_markup,
        reply_to_message_id=message.message_id
    )


async def answer_text(message, text: str, reply_markup=None):
    return await _send_split(
        message.bot, message.chat.id, text, reply_markup,
        reply_to_message_id=message.message_id
    )


async def send_text_to(bot, chat_id: int, text: str, reply_markup=None):
    return await _send_split(bot, chat_id, text, reply_markup)


async def edit_text(bot, chat_id: int, message_id: int, text: str, reply_markup=None):
    heading, body = _split_heading(text)
    header_id = _HEADER_MESSAGES.get((chat_id, message_id))
    if header_id:
        from aiogram.types import BufferedInputFile, InputMediaPhoto
        title = heading or "ОБНОВЛЕНИЕ"
        png = await asyncio.to_thread(render_heading, title)
        caption_text = (body if heading else text) if header_id == message_id else None
        if caption_text is not None and len(caption_text.encode("utf-16-le")) // 2 > 1024:
            await bot.edit_message_media(
                chat_id=chat_id, message_id=header_id,
                media=InputMediaPhoto(
                    media=BufferedInputFile(png, "tworog-heading.png")
                ),
                reply_markup=None
            )
            new_body = await bot.send_message(
                chat_id, body if heading else text, reply_markup=reply_markup,
                reply_to_message_id=header_id
            )
            _HEADER_MESSAGES.pop((chat_id, message_id), None)
            _remember_header(chat_id, new_body.message_id, header_id)
            return new_body
        media = InputMediaPhoto(
            media=BufferedInputFile(png, "tworog-heading.png"),
            caption=caption_text,
            parse_mode="HTML" if caption_text else None
        )
        if header_id == message_id:
            return await bot.edit_message_media(
                chat_id=chat_id, message_id=header_id, media=media,
                reply_markup=reply_markup
            )
        try:
            await bot.edit_message_media(
                chat_id=chat_id, message_id=header_id, media=media
            )
        except Exception:
            pass
        return await bot.edit_message_text(
            chat_id=chat_id, message_id=message_id,
            text=body if heading else text, reply_markup=reply_markup
        )

    try:
        return await bot.edit_message_text(
            chat_id=chat_id, message_id=message_id, text=text,
            reply_markup=reply_markup
        )
    except Exception:
        # Upgrade legacy photo cards in place instead of keeping their old rasterized copy.
        try:
            from aiogram.types import BufferedInputFile, InputMediaPhoto
            legacy_title, legacy_body = _split_heading(text)
            caption = legacy_body if legacy_title else text
            png = await asyncio.to_thread(
                render_heading, legacy_title or "ОБНОВЛЕНИЕ"
            )
            caption_fits = len(caption.encode("utf-16-le")) // 2 <= 1024
            media = InputMediaPhoto(
                media=BufferedInputFile(png, "tworog-heading.png"),
                caption=caption if caption_fits else None,
                parse_mode="HTML" if caption and caption_fits else None
            )
            if not caption_fits:
                await bot.edit_message_media(
                    chat_id=chat_id, message_id=message_id, media=media
                )
                new_body = await bot.send_message(
                    chat_id, caption, reply_markup=reply_markup,
                    reply_to_message_id=message_id
                )
                _remember_header(chat_id, new_body.message_id, message_id)
                return new_body
            return await bot.edit_message_media(
                chat_id=chat_id, message_id=message_id, media=media,
                reply_markup=reply_markup
            )
        except Exception:
            try:
                return await bot.edit_message_caption(
                    chat_id=chat_id, message_id=message_id, caption=text,
                    reply_markup=reply_markup
                )
            except Exception:
                try:
                    await bot.edit_message_reply_markup(
                        chat_id=chat_id, message_id=message_id, reply_markup=None
                    )
                except Exception:
                    pass
                return None


async def edit_card(bot, chat_id: int, message_id: int, text: str, reply_markup=None,
                    title: str = "Информация"):
    return await edit_text(bot, chat_id, message_id, text, reply_markup)


async def send_card_to(bot, chat_id: int, text: str, reply_markup=None,
                       title: str = "Информация"):
    return await _send_split(bot, chat_id, text, reply_markup, title=title)


async def send_card(message, text: str, reply_markup=None, title: str = "Информация"):
    return await _send_split(
        message.bot, message.chat.id, text, reply_markup,
        reply_to_message_id=message.message_id, title=title
    )


async def answer_card(message, text: str, reply_markup=None, title: str = "Информация"):
    return await _send_split(
        message.bot, message.chat.id, text, reply_markup,
        reply_to_message_id=message.message_id, title=title
    )
