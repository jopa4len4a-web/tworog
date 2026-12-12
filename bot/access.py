"""Права: селлер = тот, кому владелец выдал админку в чате (+ ADMIN_IDS из .env)."""
import time

from aiogram import Bot

from .config import cfg

_cache: dict[int, tuple[float, dict]] = {}


async def admins_of(bot: Bot, chat_id: int) -> dict:
    """{user_id: ChatMember} всех админов чата (кэш на 60 сек)."""
    c = _cache.get(chat_id)
    if c and time.time() - c[0] < 60:
        return c[1]
    members = await bot.get_chat_administrators(chat_id)
    data = {m.user.id: m for m in members if not m.user.is_bot}
    _cache[chat_id] = (time.time(), data)
    return data


async def is_seller(bot: Bot, chat_id: int, user_id: int) -> bool:
    if user_id in cfg.admin_ids:
        return True
    try:
        return user_id in await admins_of(bot, chat_id)
    except Exception:
        return False


async def can_restrict(bot: Bot, chat_id: int, user_id: int) -> bool:
    """Может банить/мутить: владелец чата, админ с правом ограничивать, либо из ADMIN_IDS."""
    if user_id in cfg.admin_ids:
        return True
    try:
        m = (await admins_of(bot, chat_id)).get(user_id)
    except Exception:
        return False
    if not m:
        return False
    return m.status == "creator" or bool(getattr(m, "can_restrict_members", False))
