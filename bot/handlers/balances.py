import time

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from ..balances import balances_text, seller_balances
from ..config import cfg
from ..db import DB
from ..emoji import e
from ..texts import PERIODS
from ..utils import period_since
from .group import AllowedChat

router = Router()
router.message.filter(AllowedChat())
router.callback_query.filter(AllowedChat())

_cache: dict[int, tuple[float, list]] = {}


async def sellers_of(bot: Bot, chat_id: int) -> list[tuple[int, str, str | None]]:
    """Селлеры = все админы чата (кэш на минуту)."""
    c = _cache.get(chat_id)
    if c and time.time() - c[0] < 60:
        return c[1]
    admins = await bot.get_chat_administrators(chat_id)
    lst = [(a.user.id, a.user.full_name, a.user.username) for a in admins if not a.user.is_bot]
    _cache[chat_id] = (time.time(), lst)
    return lst


def kb(active: str):
    b = InlineKeyboardBuilder()
    for key, title in PERIODS:
        b.button(text=("• " if key == active else "") + title, callback_data=f"bal:{key}")
    b.adjust(4)
    return b.as_markup()


async def build(bot: Bot, db: DB, chat_id: int, period: str) -> str:
    sellers = await sellers_of(bot, chat_id)
    data = await seller_balances(db, chat_id, [s[0] for s in sellers], period_since(period))
    return balances_text(sellers, data, period)


@router.message(Command("balances", "balance", "bal", "балансы", "баланс"))
@router.message(F.text.lower().in_({"балансы", "баланс"}))
async def cmd_balances(m: Message, bot: Bot, db: DB):
    sellers = await sellers_of(bot, m.chat.id)
    uid = m.from_user.id if m.from_user else 0
    if uid not in {s[0] for s in sellers} and uid not in cfg.admin_ids:
        return await m.reply(f"{e('cross')} Балансы доступны только селлерам (админам чата).")
    await m.reply(await build(bot, db, m.chat.id, "week"), reply_markup=kb("week"))


@router.callback_query(F.data.startswith("bal:"))
async def cb_balances(cb: CallbackQuery, bot: Bot, db: DB):
    sellers = await sellers_of(bot, cb.message.chat.id)
    if cb.from_user.id not in {s[0] for s in sellers} and cb.from_user.id not in cfg.admin_ids:
        return await cb.answer("Только для селлеров", show_alert=True)
    period = cb.data.split(":")[1]
    try:
        await cb.message.edit_text(await build(bot, db, cb.message.chat.id, period), reply_markup=kb(period))
    except Exception:
        pass
    await cb.answer()
