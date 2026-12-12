import io
import json
from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Command, Filter
from aiogram.types import BufferedInputFile, CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from ..card import make_card
from ..config import FRAME_DAYS, cfg
from ..db import DB
from ..emoji import e
from ..texts import (PERIODS, offer_text, order_closed_text, profile_caption, stats_text, top_text, name_of)
from ..utils import fmt, parse_calc, parse_close, parse_offer, period_since, rank_for


class AllowedChat(Filter):
    async def __call__(self, ev) -> bool:
        chat = ev.chat if isinstance(ev, Message) else (ev.message.chat if ev.message else None)
        if chat is None or chat.type not in ("group", "supergroup"):
            return False
        return not cfg.chat_ids or chat.id in cfg.chat_ids


router = Router()
router.message.filter(AllowedChat())
router.callback_query.filter(AllowedChat())


async def reg(db: DB, u):
    await db.upsert_user(u.id, u.username, u.full_name)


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


# ---------- /profile ----------
@router.message(Command("profile", "me", "p"))
async def cmd_profile(m: Message, bot: Bot, db: DB):
    target = m.reply_to_message.from_user if m.reply_to_message else m.from_user
    if target.is_bot:
        return
    await reg(db, target)
    row = await db.get_user(target.id)
    st = await db.user_stats(target.id)
    rank_name, *_ = rank_for(st["b_orders"], st["b_sum"], row["rank_override"])
    png = make_card(user_id=target.id, name=target.full_name, username=target.username, rank=rank_name,
                    orders=st["b_orders"], turnover=st["b_sum"], framed=st["days"] >= FRAME_DAYS,
                    avatar=await avatar_of(bot, target.id))
    await m.reply_photo(BufferedInputFile(png, "profile.png"), caption=profile_caption(row, st))


# ---------- /stats, /top ----------
def period_kb(active: str, role: str):
    kb = InlineKeyboardBuilder()
    for key, title in PERIODS:
        kb.button(text=("• " if key == active else "") + title, callback_data=f"top:{role}:{key}")
    other = "seller" if role == "buyer" else "buyer"
    kb.button(text="⚡ Селлеры" if role == "buyer" else "💎 Покупатели", callback_data=f"top:{other}:{active}")
    kb.adjust(4, 1)
    return kb.as_markup()


@router.message(Command("stats"))
async def cmd_stats(m: Message, db: DB):
    blocks = []
    for key, title in PERIODS[:3]:
        blocks.append((title, await db.chat_stats(m.chat.id, period_since(key))))
    blocks.append(("Всё время", await db.chat_stats(m.chat.id, 0)))
    c = await db.counts()
    await m.reply(stats_text(blocks, c["open_offers"]))


@router.message(Command("top"))
async def cmd_top(m: Message, db: DB):
    rows = await db.top(m.chat.id, period_since("week"), "buyer")
    await m.reply(top_text(rows, "week", "buyer"), reply_markup=period_kb("week", "buyer"))


@router.callback_query(F.data.startswith("top:"))
async def cb_top(cb: CallbackQuery, db: DB):
    _, role, period = cb.data.split(":")
    rows = await db.top(cb.message.chat.id, period_since(period), role)
    try:
        await cb.message.edit_text(top_text(rows, period, role), reply_markup=period_kb(period, role))
    except Exception:
        pass
    await cb.answer()


@router.message(Command("help"))
async def cmd_help(m: Message):
    await m.reply(
        f"{e('card')} <b>Как это работает</b>\n"
        "<blockquote>Покупатель: <code>хав 10 ton рокетом</code> — бот примет позицию на "
        f"{cfg.offer_ttl_min} мин.\nСеллер отвечает на сообщение: <code>+10</code> — ордер закрыт.</blockquote>\n"
        "/profile — карточка профиля · /top — рейтинг · /stats — статистика чата · /balances — балансы селлеров\n"
        "<code>25/1.5</code> — калькулятор")


# ---------- отмена позиции ----------
@router.callback_query(F.data.startswith("oc:"))
async def cb_cancel(cb: CallbackQuery, db: DB):
    offer = await db.offer_by_id(int(cb.data.split(":")[1]))
    if not offer:
        return await cb.answer()
    if cb.from_user.id != offer["buyer_id"] and cb.from_user.id not in cfg.admin_ids:
        return await cb.answer("Это не твоя позиция", show_alert=True)
    if await db.set_offer_status(offer["id"], "cancelled"):
        await cb.message.edit_text(offer_text(json.loads(offer["positions"]), cfg.offer_ttl_min, "cancelled"))
    await cb.answer()


# ---------- закрытие ордера: ответ «+сумма» ----------
@router.message(F.reply_to_message, F.text.regexp(r"^\s*\+"))
async def on_close(m: Message, bot: Bot, db: DB):
    ok, amount = parse_close(m.text)
    if not ok or m.from_user.is_bot:
        return
    offer = await db.offer_by_msg(m.chat.id, m.reply_to_message.message_id)
    if not offer:
        return
    if offer["status"] != "open":
        return await m.reply(f"{e('hourglass')} Эта позиция уже не активна.")
    if m.from_user.id == offer["buyer_id"]:
        return await m.reply(f"{e('cross')} Свою позицию закрыть нельзя.")
    positions = json.loads(offer["positions"])
    if amount is None:
        amount = sum(p[0] for p in positions)
    if amount <= 0 or amount > 1_000_000:
        return
    await reg(db, m.from_user)
    seller = await db.get_user(m.from_user.id)
    buyer = await db.get_user(offer["buyer_id"])
    order_id = await db.close_order(offer, m.from_user.id, amount)
    if order_id is None:
        return
    await db.touch_day(offer["buyer_id"])
    await db.touch_day(m.from_user.id)

    if offer["bot_msg_id"]:
        try:
            await bot.edit_message_text(offer_text(positions, cfg.offer_ttl_min, "closed", order_id),
                                        chat_id=m.chat.id, message_id=offer["bot_msg_id"])
        except Exception:
            pass
    st = await db.user_stats(offer["buyer_id"])
    rank_name, nxt, prog, left = rank_for(st["b_orders"], st["b_sum"], buyer["rank_override"])
    ref = f"{m.chat.id}:{order_id}"
    kb = InlineKeyboardBuilder()
    me = await bot.get_me()
    kb.button(text="📸 Отправить proof", url=f"https://t.me/{me.username}?start=proof_{order_id}")
    await m.reply(order_closed_text(buyer=buyer, seller=seller, amount=amount, st=st, rank_name=rank_name,
                                    nxt=nxt, left=left, prog=prog, ref=ref), reply_markup=kb.as_markup())


# ---------- калькулятор + приём позиций ----------
@router.message(F.text, ~F.from_user.is_bot)
async def on_text(m: Message, db: DB):
    res = parse_calc(m.text)
    if res is not None:
        return await m.reply(f"{e('calc')} <code>{escape(m.text.strip())}</code> = <b>{fmt(res, 4)}</b>")
    positions = parse_offer(m.text)
    if not positions:
        return
    await reg(db, m.from_user)
    oid = await db.create_offer(m.chat.id, m.from_user.id, m.message_id, positions, cfg.offer_ttl_min)
    await db.touch_day(m.from_user.id)
    kb = InlineKeyboardBuilder()
    kb.button(text="🚫 Отменить", callback_data=f"oc:{oid}")
    sent = await m.reply(offer_text(positions, cfg.offer_ttl_min), reply_markup=kb.as_markup())
    await db.set_offer_bot_msg(oid, sent.message_id)
