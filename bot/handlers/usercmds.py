"""Команды пользователей — русскими словами и без «/»: я, профиль, статус, топ, стата, помощь."""
import asyncio
from ..vector import edit_text, send_card, send_text
import io
import re

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from ..card import make_card
from ..config import cfg
from ..db import DB
from ..texts import (PERIODS, help_text, profile_caption, stats_text, status_text, top_text)
from ..utils import period_since, rank_for
from .group import AllowedChat, reg

router = Router()
router.message.filter(AllowedChat())
router.callback_query.filter(AllowedChat())

P_PROFILE = r"(?i)^\s*\+?\s*(?:я|профиль|мой профиль)(?:\s+(@\w{3,}|\d{5,}))?\s*[.!]?\s*$"
P_STATUS = r"(?i)^\s*(?:статус|мой статус)\s*$"
P_TOP = r"(?i)^\s*(?:топ|рейтинг)\s*$"
P_STATS = r"(?i)^\s*(?:стата|статистика)\s*$"
P_HELP = r"(?i)^\s*(?:помощь|команды|хелп)\s*$"


async def avatar_of(bot: Bot, uid: int) -> bytes | None:
    try:
        ph = await bot.get_user_profile_photos(uid, limit=1)
        if not ph.total_count:
            return None
        f = await bot.get_file(ph.photos[0][-1].file_id)
        buf = io.BytesIO()
        await bot.download_file(f.file_path, buf)
        return buf.getvalue()
    except Exception:
        return None


async def _target_row(m: Message, db: DB):
    """Чей профиль: ответом на сообщение, по @нику / id, либо свой."""
    if (m.text or "").lstrip().startswith("/"):
        parts = m.text.split(maxsplit=1)
        arg = parts[1].split(maxsplit=1)[0] if len(parts) > 1 else None
    else:
        match = re.match(P_PROFILE, m.text or "")
        arg = match.group(1) if match else None
    if arg:
        return await db.find_user(arg)
    u = m.reply_to_message.from_user if m.reply_to_message and m.reply_to_message.from_user else m.from_user
    if u.is_bot:
        return None
    await reg(db, u)
    return await db.get_user(u.id)


@router.message(Command(commands=["profile", "me"]))
@router.message(F.text.regexp(P_PROFILE), ~F.from_user.is_bot)
async def cmd_profile(m: Message, bot: Bot, db: DB):
    row = await _target_row(m, db)
    if not row:
        return await send_text(m, "Не нашёл такого пользователя — он ещё не писал в чате.")
    st = await db.user_stats(row["user_id"])
    rank = rank_for(st["b_max"], st["b_sum"], row["rank_override"])
    caption = profile_caption(row, st, rank)
    try:
        png = await asyncio.to_thread(
            make_card, user_id=row["user_id"], name=row["name"] or row["username"] or str(row["user_id"]),
            username=row["username"], rank=rank[0], orders=st["b_orders"], turnover=st["b_sum"],
            best=st["b_max"], days=st["days"], avatar=await avatar_of(bot, row["user_id"]),
            next_name=rank[1], progress=rank[2])
    except Exception:                                   # нет шрифта/Pillow — отвечаем хотя бы текстом
        return await send_text(m, caption)
    await m.reply_photo(BufferedInputFile(png, "profile.png"), caption=caption)


@router.message(Command("status"))
@router.message(F.text.regexp(P_STATUS), ~F.from_user.is_bot)
async def cmd_status(m: Message, db: DB):
    await reg(db, m.from_user)
    row = await db.get_user(m.from_user.id)
    st = await db.user_stats(m.from_user.id)
    await send_text(m, status_text(st, rank_for(st["b_max"], st["b_sum"], row["rank_override"])))


@router.message(Command("stats"))
@router.message(F.text.regexp(P_STATS))
async def cmd_stats(m: Message, db: DB):
    blocks = [(title, await db.chat_stats(m.chat.id, period_since(key))) for key, title in PERIODS[:3]]
    blocks.append(("Всё время", await db.chat_stats(m.chat.id, 0)))
    open_n = len(await db.open_offers(m.chat.id))
    await send_text(m, stats_text(blocks, open_n))


def period_kb(active: str, role: str):
    kb = InlineKeyboardBuilder()
    for key, title in PERIODS:
        kb.button(text=("• " if key == active else "") + title, callback_data=f"top:{role}:{key}")
    other = "seller" if role == "buyer" else "buyer"
    kb.button(text="⚡ Селлеры" if role == "buyer" else "💵 Покупатели", callback_data=f"top:{other}:{active}")
    kb.adjust(4, 1)
    return kb.as_markup()


@router.message(Command("top"))
@router.message(F.text.regexp(P_TOP))
async def cmd_top(m: Message, db: DB):
    rows = await db.top(m.chat.id, period_since("week"), "buyer")
    await send_text(m, top_text(rows, "week", "buyer"), reply_markup=period_kb("week", "buyer"))


@router.callback_query(F.data.startswith("top:"))
async def cb_top(cb: CallbackQuery, db: DB):
    _, role, period = cb.data.split(":")
    rows = await db.top(cb.message.chat.id, period_since(period), role)
    try:
        body = top_text(rows, period, role)
        markup = period_kb(period, role)
        updated = await edit_text(
            cb.bot, cb.message.chat.id, cb.message.message_id,
            body, reply_markup=markup
        )
        if updated is None:
            await send_text(cb.message, body, reply_markup=markup)
    except Exception:
        await cb.answer("Не удалось обновить рейтинг", show_alert=True)
        return
    await cb.answer()


@router.message(Command(commands=["help", "commands"]))
@router.message(F.text.regexp(P_HELP))
async def cmd_help(m: Message):
    await send_text(m, help_text(cfg.offer_ttl_min))
