"""TWOROG message chrome: decorative title banners, native Telegram body text.

Визуал баннера живёт в design.py (объёмный графит); здесь — только отправка/редактирование.
"""
import asyncio
import html
import re
from collections import OrderedDict
from html.parser import HTMLParser

from .design import render_heading
from .pictures import choose_template, render_picture_card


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
        body_units = len(body.encode("utf-16-le")) // 2
        template = choose_template(heading, body)
        png = await asyncio.to_thread(render_picture_card, template, heading, body)
        if png is not None:
            header = await bot.send_photo(
                chat_id, BufferedInputFile(png, "tworog-card.png"),
                caption=body if body_units <= 1024 else None,
                parse_mode="HTML" if body and body_units <= 1024 else None,
                reply_markup=reply_markup if body_units <= 1024 else None,
                reply_to_message_id=reply_to_message_id
            )
            if body_units <= 1024:
                _remember_header(chat_id, header.message_id, header.message_id)
                return header
            message = await bot.send_message(
                chat_id, body, parse_mode="HTML", reply_markup=reply_markup,
                reply_to_message_id=header.message_id
            )
            _remember_header(chat_id, message.message_id, header.message_id)
            return message

        png = await asyncio.to_thread(render_heading, heading)
        # Legacy fallback while PNG templates are still being uploaded.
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
        template = choose_template(title, body if heading else text)
        png = await asyncio.to_thread(
            render_picture_card, template, title, body if heading else text
        )
        if png is None:
            png = await asyncio.to_thread(render_heading, title)
            use_raster_template = False
        else:
            use_raster_template = True
        caption_text = (
            (body if heading else text) if header_id == message_id else None
        )
        if use_raster_template and len((body if heading else text).encode("utf-16-le")) // 2 > 900:
            from aiogram.types import BufferedInputFile, InputMediaPhoto
            await bot.edit_message_media(
                chat_id=chat_id, message_id=header_id,
                media=InputMediaPhoto(media=BufferedInputFile(png, "tworog-card.png")),
                reply_markup=None
            )
            new_body = await bot.send_message(
                chat_id, body if heading else text, reply_markup=reply_markup,
                parse_mode="HTML", reply_to_message_id=header_id
            )
            _HEADER_MESSAGES.pop((chat_id, message_id), None)
            _remember_header(chat_id, new_body.message_id, header_id)
            return new_body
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
