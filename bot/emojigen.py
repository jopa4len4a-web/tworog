"""Самогенерация премиум-эмодзи: рисуем графитовый набор и создаём custom_emoji-пак от имени бота."""
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import BufferedInputFile, InputSticker

from . import emoji
from .iconset import render_all

log = logging.getLogger(__name__)


def _norm(ch: str) -> str:
    return ch.replace("\ufe0f", "")


async def _ids_from_set(bot: Bot, name: str) -> dict[str, str]:
    st = await bot.get_sticker_set(name)
    rev = {_norm(v): k for k, v in emoji.FALLBACK.items()}
    ids = {}
    for s in st.stickers:
        key = rev.get(_norm(s.emoji or ""))
        if key and s.custom_emoji_id:
            ids[key] = s.custom_emoji_id
    return ids


async def generate(bot: Bot, owner_id: int, version: int = 1) -> tuple[str, int]:
    """Создаёт (или подхватывает уже созданный) набор. owner_id — человек, который уже нажал /start у бота."""
    me = await bot.get_me()
    name = f"tw_graphite{'' if version == 1 else version}_by_{me.username}"
    try:
        ids = await _ids_from_set(bot, name)           # набор уже есть — просто подтягиваем id
    except TelegramBadRequest:
        icons = render_all()
        stickers = [InputSticker(sticker=BufferedInputFile(png, f"{k}.png"), format="static",
                                 emoji_list=[emoji.FALLBACK[k]]) for k, png in icons.items()]
        await bot.create_new_sticker_set(user_id=owner_id, name=name, title="TW Graphite",
                                         stickers=stickers, sticker_type="custom_emoji")
        ids = await _ids_from_set(bot, name)
    emoji.save(ids)
    log.info("custom emoji ready: %s (%d)", name, len(ids))
    return name, len(ids)
