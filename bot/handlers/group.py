"""Ордера в группе: приём «хав», закрытие селлером, отмена, калькулятор."""
import json
from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Filter
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from ..access import is_seller
from ..config import cfg
from ..db import DB
from ..emoji import e
from ..texts import offer_text, order_closed_text
from ..utils import fmt, norm_positions, parse_calc, parse_close, parse_offer, rank_for, range_text


class AllowedChat(Filter):
    """Только группы из CHAT_IDS (пусто — любые группы)."""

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


# ---------- отмена позиции ----------
@router.callback_query(F.data.startswith("oc:"))
async def cb_cancel(cb: CallbackQuery, db: DB):
    offer = await db.offer_by_id(int(cb.data.split(":")[1]))
    if not offer:
        return await cb.answer()
    if cb.from_user.id != offer["buyer_id"] and cb.from_user.id not in cfg.admin_ids:
        return await cb.answer("Это не твоя позиция", show_alert=True)
    if await db.set_offer_status(offer["id"], "cancelled"):
        pos = norm_positions(json.loads(offer["positions"]))
        await cb.message.edit_text(offer_text(pos, cfg.offer_ttl_min, "cancelled"))
    await cb.answer()


# ---------- список активных «хавов» для селлеров ----------
@router.message(F.text.regexp(r"(?i)^\\s*/?(?:балансы|балики)\\s*$"), ~F.from_user.is_bot)
async def seller_balances(m: Message, bot: Bot, db: DB):
    """Команда показывает открытые заявки селлерам; денежных балансов у проекта нет."""
    if not m.from_user or not await is_seller(bot, m.chat.id, m.from_user.id):
        return
    rows = await db.open_offers(m.chat.id)
    if not rows:
        return await m.reply(f"{e('list')} <b>Активные хавы</b>\\n\\n<i>Сейчас открытых позиций нет.</i>")

    now = int(__import__("time").time())
    lines = []
    for row in rows:
        buyer = (f"@{escape(row['username'])}" if row["username"]
                 else escape(row["name"] or str(row["buyer_id"])))
        left = max(0, (int(row["expires_at"]) - now + 59) // 60)
        positions = norm_positions(json.loads(row["positions"]))
        details = []
        for lo, hi, comment in positions:
            item = f"<b>{range_text(lo, hi)}</b>"
            if comment:
                item += f" · {escape(comment)}"
            details.append(item)
        lines.append(
            f"<b>#{row['id']}</b> · {buyer}\\n"
            f"{chr(10).join(details)}\\n"
            f"{e('clock')} {left} мин · ответьте <code>+сумма</code> на исходный хав"
        )
    body = f"\\n\\n{e('chat')} ".join(lines)
    await m.reply(f"{e('list')} <b>Активные хавы · {len(rows)}</b>\\n\\n{body}")


# ---------- закрытие ордера: ответ «+25.1» или «+7200/88» ----------
@router.message(F.reply_to_message, F.text.regexp(r"^\s*\+\s*(?:\d|$)"))
async def on_close(m: Message, bot: Bot, db: DB):
    ok, amount = parse_close(m.text)
    if not ok or not m.from_user or m.from_user.is_bot:
        return
    offer = await db.offer_by_msg(m.chat.id, m.reply_to_message.message_id)
    if not offer:
        return
    if offer["status"] != "open":
        return await m.reply(f"{e('hourglass')} Эта позиция уже не активна.")
    if not await is_seller(bot, m.chat.id, m.from_user.id):
        return await m.reply(f"{e('ban')} Ордера закрывают селлеры (админы чата).")
    if m.from_user.id == offer["buyer_id"]:
        return await m.reply(f"{e('cross')} Свою позицию закрыть нельзя.")
    if amount is None:
        return await m.reply(f"{e('usdt')} Укажи сумму: <code>+25.1</code> (USDT) "
                             f"или <code>+7200/88</code> (₽ / курс).")
    if not 0 < amount <= 1_000_000:
        return
    await reg(db, m.from_user)
    seller = await db.get_user(m.from_user.id)
    buyer = await db.get_user(offer["buyer_id"])
    order_id = await db.close_order(offer, m.from_user.id, amount)
    if order_id is None:
        return
    await db.touch_day(offer["buyer_id"])
    await db.touch_day(m.from_user.id)

    positions = norm_positions(json.loads(offer["positions"]))
    if offer["bot_msg_id"]:
        try:
            await bot.edit_message_text(offer_text(positions, cfg.offer_ttl_min, "closed", order_id),
                                        chat_id=m.chat.id, message_id=offer["bot_msg_id"])
        except Exception:
            pass
    st = await db.user_stats(offer["buyer_id"])
    rank = rank_for(st["b_max"], st["b_sum"], buyer["rank_override"])
    me = await bot.get_me()
    kb = InlineKeyboardBuilder()
    kb.button(text="📸 Отправить proof", url=f"https://t.me/{me.username}?start=proof_{order_id}")
    await m.reply(order_closed_text(buyer=buyer, seller=seller, amount=amount, st=st, rank=rank,
                                    ref=f"{m.chat.id}:{order_id}"), reply_markup=kb.as_markup())


# ---------- калькулятор + приём «хав» ----------
@router.message(F.text, ~F.from_user.is_bot)
async def on_text(m: Message, bot: Bot, db: DB):
    if not m.from_user:
        return
    res = parse_calc(m.text)
    if res is not None:
        return await m.reply(f"{e('calc')} <code>{escape(m.text.strip())}</code> = <b>{fmt(res, 4)}</b>")
    positions = parse_offer(m.text)
    if not positions:
        return
    await reg(db, m.from_user)
    for old in await db.supersede_offers(m.chat.id, m.from_user.id):      # без дублей
        if old["bot_msg_id"]:
            try:
                await bot.edit_message_text(
                    offer_text(norm_positions(json.loads(old["positions"])), cfg.offer_ttl_min, "cancelled"),
                    chat_id=m.chat.id, message_id=old["bot_msg_id"], reply_markup=None)
            except Exception:
                pass
    oid = await db.create_offer(m.chat.id, m.from_user.id, m.message_id, positions, cfg.offer_ttl_min)
    await db.touch_day(m.from_user.id)
    kb = InlineKeyboardBuilder()
    kb.button(text="🚫 Отменить", callback_data=f"oc:{oid}")
    sent = await m.reply(offer_text(positions, cfg.offer_ttl_min), reply_markup=kb.as_markup())
    await db.set_offer_bot_msg(oid, sent.message_id)
