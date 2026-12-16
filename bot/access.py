"""Права: селлер = админ чата или id из ADMIN_IDS."""
import asyncio
import time

from aiogram import Bot

from .config import cfg

CACHE_TTL_SECONDS = 15
MAX_CACHED_CHATS = 512

_cache: dict[int, tuple[float, dict]] = {}
_locks: dict[int, asyncio.Lock] = {}


async def admins_of(bot: Bot, chat_id: int) -> dict:
    """Получить админов чата; кэш короткий, ограниченный и обновляется одним запросом."""
    now = time.time()
    cached = _cache.get(chat_id)
    if cached and now - cached[0] < CACHE_TTL_SECONDS:
        return cached[1]

    lock = _locks.setdefault(chat_id, asyncio.Lock())
    async with lock:
        # Пока ждали блокировку, другой handler мог уже обновить кэш.
        now = time.time()
        cached = _cache.get(chat_id)
        if cached and now - cached[0] < CACHE_TTL_SECONDS:
            return cached[1]

        members = await bot.get_chat_administrators(chat_id)
        data = {m.user.id: m for m in members if not m.user.is_bot}

        # Очищаем просроченные записи до ограничения размера.
        for key, (stamp, _) in list(_cache.items()):
            if now - stamp >= CACHE_TTL_SECONDS:
                _cache.pop(key, None)

        if len(_cache) >= MAX_CACHED_CHATS and chat_id not in _cache:
            oldest = min(_cache, key=lambda key: _cache[key][0])
            _cache.pop(oldest, None)

        _cache[chat_id] = (now, data)

        # Убираем неиспользуемые lock-объекты от уже вытесненных чатов.
        for key, old_lock in list(_locks.items()):
            if key != chat_id and key not in _cache and not old_lock.locked():
                _locks.pop(key, None)

        return data


def invalidate_admin_cache(chat_id: int | None = None) -> None:
    """Явная инвалидация после изменения состава администраторов чата."""
    if chat_id is None:
        _cache.clear()
        for key, lock in list(_locks.items()):
            if not lock.locked():
                _locks.pop(key, None)
        return

    _cache.pop(chat_id, None)
    lock = _locks.get(chat_id)
    if lock is not None and not lock.locked():
        _locks.pop(chat_id, None)


async def is_seller(bot: Bot, chat_id: int, user_id: int, db=None) -> bool:
    if user_id in cfg.admin_ids or (db is not None and await db.is_owner(user_id)):
        return True
    try:
        return user_id in await admins_of(bot, chat_id)
    except Exception:
        # При ошибке Telegram доступ закрыт, а не выдаётся по старому кэшу.
        return False


async def can_restrict(bot: Bot, chat_id: int, user_id: int, db=None) -> bool:
    """Может банить/мутить: владелец чата, админ с правом ограничивать, либо ADMIN_IDS."""
    if user_id in cfg.admin_ids or (db is not None and await db.is_owner(user_id)):
        return True
    try:
        member = (await admins_of(bot, chat_id)).get(user_id)
    except Exception:
        return False
    if not member:
        return False
    return member.status == "creator" or bool(getattr(member, "can_restrict_members", False))
