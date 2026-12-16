"""TWOROG message chrome: карточка и текст — ОДНО сообщение (карточка + подпись).

Визуал карточки живёт в flat.py; здесь — только отправка/редактирование.
Подпись к фото ограничена 1024 символами: если текст длиннее, он режется по границе строки/слова
(теги остаются сбалансированными), а продолжение уходит ответом на это же сообщение.
"""
import asyncio
import html
import re
from collections import OrderedDict
from html.parser import HTMLParser

from . import flat
from .pictures import choose_template, render_picture_card

CAPTION_LIMIT = 1024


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
        return _display_text(explicit_title) or "TWARAGA", text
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


def render_heading(title: str, eyebrow: str | None = None) -> bytes:
    """Карточка только с заголовком (тип подбирается по заголовку)."""
    shown = _display_text(title) or "TWARAGA"
    return flat.render_card(choose_template(shown), shown)


# Совместимость: раньше рендерила и тело; теперь тело всегда остаётся подписью.
def render_card(title: str, body: str = "", eyebrow: str | None = None) -> bytes:
    return render_heading(title, eyebrow)


# ---------- подпись к карточке ----------
_TAG = re.compile(r"<(/?)(?:b|strong|i|em|u|ins|s|strike|del|code|pre|a|blockquote|tg-spoiler|tg-emoji|span)\b[^>]*>", re.I)


def _units(value: str) -> int:
    return len(value.encode("utf-16-le")) // 2


def _balanced(value: str) -> bool:
    depth = 0
    for m in _TAG.finditer(value):
        depth += -1 if m.group(1) else 1
        if depth < 0:
            return False
    return depth == 0


def split_caption(body: str, limit: int = CAPTION_LIMIT) -> tuple[str, str]:
    """-> (подпись ≤ limit, остаток). Режет по строке, затем по пробелу, не ломая HTML-теги."""
    body = (body or "").strip()
    if _units(body) <= limit:
        return body, ""
    for sep in ("\n", " "):
        for m in reversed(list(re.finditer(re.escape(sep), body))):
            head = body[:m.start()].rstrip()
            if head and _units(head) <= limit and _balanced(head):
                return head, body[m.start():].lstrip()
    return body, ""        # безопасно не режется — отправка упадёт в запасной вариант (чистый текст)


_HEADER_MESSAGES: OrderedDict[tuple[int, int], int] = OrderedDict()
_HEADER_LIMIT = 512


def _remember_header(chat_id: int, body_message_id: int, header_message_id: int):
    key = (chat_id, body_message_id)
    _HEADER_MESSAGES[key] = header_message_id
    _HEADER_MESSAGES.move_to_end(key)
    while len(_HEADER_MESSAGES) > _HEADER_LIMIT:
        _HEADER_MESSAGES.popitem(last=False)


async def _send_photo_card(bot, chat_id: int, png: bytes, body: str, reply_markup=None,
                           reply_to_message_id: int | None = None):
    """Фото-карточка с подписью в одном сообщении (+ продолжение ответом, если текст длинный)."""
    from aiogram.types import BufferedInputFile

    head, rest = split_caption(body)
    header = await bot.send_photo(
        chat_id, BufferedInputFile(png, "tworog-card.png"),
        caption=head or None, parse_mode="HTML" if head else None,
        reply_markup=None if rest else reply_markup,
        reply_to_message_id=reply_to_message_id
    )
    if not rest:
        _remember_header(chat_id, header.message_id, header.message_id)
        return header
    message = await bot.send_message(
        chat_id, rest, parse_mode="HTML", reply_markup=reply_markup,
        reply_to_message_id=header.message_id
    )
    _remember_header(chat_id, message.message_id, header.message_id)
    return message


async def _send_split(bot, chat_id: int, text: str, reply_markup=None,
                      reply_to_message_id: int | None = None, title: str | None = None):
    heading, body = _split_heading(text, title)
    if not heading:
        return await bot.send_message(
            chat_id, text, reply_markup=reply_markup,
            reply_to_message_id=reply_to_message_id
        )
    try:
        template = choose_template(heading, body)
        png = await asyncio.to_thread(render_picture_card, template, heading, body)
        if png is None:
            png = await asyncio.to_thread(render_heading, heading)
        return await _send_photo_card(bot, chat_id, png, body, reply_markup, reply_to_message_id)
    except Exception:
        return await bot.send_message(
            chat_id, text, reply_markup=reply_markup,
            reply_to_message_id=reply_to_message_id
        )


async def answer_photo(message, png: bytes, body: str, reply_markup=None):
    """Отправить готовую карточку (например, профиль) вместе с подписью — одним сообщением."""
    return await _send_photo_card(
        message.bot, message.chat.id, png, body, reply_markup,
        reply_to_message_id=message.message_id
    )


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
        body_text = body if heading else text
        png = await asyncio.to_thread(
            render_picture_card, choose_template(title, body_text), title, body_text
        )
        if png is None:
            png = await asyncio.to_thread(render_heading, title)
        head, rest = split_caption(body_text)

        def media():
            return InputMediaPhoto(
                media=BufferedInputFile(png, "tworog-card.png"),
                caption=head or None, parse_mode="HTML" if head else None
            )

        if header_id == message_id:                       # карточка и текст — одно сообщение
            if not rest:
                return await bot.edit_message_media(
                    chat_id=chat_id, message_id=header_id, media=media(),
                    reply_markup=reply_markup
                )
            await bot.edit_message_media(
                chat_id=chat_id, message_id=header_id, media=media(), reply_markup=None
            )
            new_body = await bot.send_message(
                chat_id, rest, parse_mode="HTML", reply_markup=reply_markup,
                reply_to_message_id=header_id
            )
            _HEADER_MESSAGES.pop((chat_id, message_id), None)
            _remember_header(chat_id, new_body.message_id, header_id)
            return new_body

        if not rest:                                      # продолжение больше не нужно
            result = await bot.edit_message_media(
                chat_id=chat_id, message_id=header_id, media=media(),
                reply_markup=reply_markup
            )
            try:
                await bot.delete_message(chat_id, message_id)
            except Exception:
                pass
            _HEADER_MESSAGES.pop((chat_id, message_id), None)
            _remember_header(chat_id, header_id, header_id)
            return result
        try:
            await bot.edit_message_media(
                chat_id=chat_id, message_id=header_id, media=media()
            )
        except Exception:
            pass
        return await bot.edit_message_text(
            chat_id=chat_id, message_id=message_id, text=rest, parse_mode="HTML",
            reply_markup=reply_markup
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
            caption_full = legacy_body if legacy_title else text
            png = await asyncio.to_thread(render_heading, legacy_title or "ОБНОВЛЕНИЕ")
            head, rest = split_caption(caption_full)
            media = InputMediaPhoto(
                media=BufferedInputFile(png, "tworog-card.png"),
                caption=head or None, parse_mode="HTML" if head else None
            )
            if rest:
                await bot.edit_message_media(
                    chat_id=chat_id, message_id=message_id, media=media
                )
                new_body = await bot.send_message(
                    chat_id, rest, parse_mode="HTML", reply_markup=reply_markup,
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
