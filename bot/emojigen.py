"""Самогенерация премиум-эмодзи: SVG-иконки -> custom_emoji-пак от имени бота -> emoji_ids.json."""
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import BufferedInputFile, InputSticker

from . import emoji, iconset, svgicons

log = logging.getLogger(__name__)
SET_VERSION = 1          # увеличь, чтобы пересоздать набор с новым дизайном


def _norm(ch: str) -> str:
    return ch.replace("\ufe0f", "")


def _icons() -> dict[str, bytes]:
    icons = svgicons.render_all()                       # основной путь: SVG -> PNG
    if icons:
        return icons
    log.warning("cairosvg не найден — рисую иконки через Pillow (pip install cairosvg для SVG-версии)")
    return {k: v for k, v in iconset.render_all().items() if k in emoji.FALLBACK}


async def _ids_from_set(bot: Bot, name: str) -> dict[str, str]:
    st = await bot.get_sticker_set(name)
    rev = {_norm(v): k for k, v in emoji.FALLBACK.items()}
    ids = {}
    for s in st.stickers:
        key = rev.get(_norm(s.emoji or ""))
        if key and s.custom_emoji_id:
            ids[key] = s.custom_emoji_id
    return ids


def set_name(username: str, version: int = SET_VERSION) -> str:
    return f"tw_svg{version}_by_{username}"


async def generate(bot: Bot, owner_id: int, version: int = SET_VERSION) -> tuple[str, int]:
    """Создаёт (или подхватывает существующий) набор. owner_id — человек, нажавший /start у бота."""
    me = await bot.get_me()
    name = set_name(me.username, version)
    try:
        ids = await _ids_from_set(bot, name)
    except TelegramBadRequest:
        icons = _icons()
        if not icons:
            raise RuntimeError("не удалось нарисовать иконки")
        stickers = [InputSticker(sticker=BufferedInputFile(png, f"{k}.png"), format="static",
                                 emoji_list=[emoji.FALLBACK[k]]) for k, png in icons.items()]
        await bot.create_new_sticker_set(user_id=owner_id, name=name, title="TW Graphite",
                                         stickers=stickers, sticker_type="custom_emoji")
        ids = await _ids_from_set(bot, name)
    emoji.save({"_set": name, **ids})
    log.info("custom emoji ready: %s (%d)", name, len(ids))
    return name, len(ids)


async def ensure(bot: Bot, owner_id: int):
    """При старте: набор нужной версии уже подключён — ничего не делаем, иначе создаём."""
    me = await bot.get_me()
    cur = emoji.load()
    if cur.get("_set") == set_name(me.username) and len(cur) > 1:
        return
    await generate(bot, owner_id)
