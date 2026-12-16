"""Ордера в группе: приём «хав», закрытие селлером, отмена, калькулятор."""
import json
from ..vector import edit_card, send_card, send_text
import time
from html import escape

from aiogram import BaseMiddleware, Bot, F, Router
from aiogram.filters import Command, CommandObject, Filter
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from ..access import is_seller
from ..config import cfg
from ..db import DB
from ..emoji import e
from ..texts import offer_text, order_closed_text
from ..utils import fmt, norm_positions, paginate_text_blocks, parse_calc, parse_close, parse_offer, rank_for, range_text


class AllowedChat(Filter):
    """Только выбранный в админке чат; до настройки — CHAT_IDS или любые группы."""

    async def __call__(self, ev, db: DB) -> bool:
        chat = ev.chat if isinstance(ev, Message) else (ev.message.chat if ev.message else None)
        if chat is None or chat.type not in ("group", "supergroup"):
            return False
        selected = await db.get_setting("chat_id", "0")
        if selected and selected != "0":
            try:
                return chat.id == int(selected)
            except ValueError:
                return False
        return not cfg.chat_ids or chat.id in cfg.chat_ids


class RegisterUserMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        user = getattr(event, "from_user", None)
        db = data.get("db")
        if user and db and not user.is_bot:
            await db.upsert_user(user.id, user.username, user.full_name)
        return await handler(event, data)


router = Router()
router.message.outer_middleware(RegisterUserMiddleware())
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
    if cb.from_user.id != offer["buyer_id"] and not await db.is_owner(cb.from_user.id):
        return await cb.answer("Это не твоя позиция", show_alert=True)
    if await db.set_offer_status(offer["id"], "cancelled"):
        pos = norm_positions(json.loads(offer["positions"]))
        updated = await edit_card(
            cb.bot, cb.message.chat.id, cb.message.message_id,
            offer_text(pos, cfg.offer_ttl_min, "cancelled"), reply_markup=None
        )
        if updated is None:
            await send_card(cb.message, offer_text(pos, cfg.offer_ttl_min, "cancelled"))
    await cb.answer()


# ---------- закрытие ордера ответом «+сумма» на сообщение покупателя ----------
@router.message(F.reply_to_message, F.text.regexp(r"^\s*\+\s*(?:\d|$)"))
async def on_close(m: Message, bot: Bot, db: DB):
    ok, amount = parse_close(m.text)
    if not ok or not m.from_user or m.from_user.is_bot:
        return
    if not await is_seller(bot, m.chat.id, m.from_user.id, db):
        return await send_text(m, f"{e('ban')} Ордера закрывают селлеры (админы чата).")
    if amount is None:
        return await send_text(m, f"{e('usdt')} Укажи сумму: <code>+25.1</code> (USDT) "
                             f"или <code>+7200/88</code> (₽ / курс).")
    if not 0 < amount <= 1_000_000:
        return

    replied = m.reply_to_message
    linked_offer = await db.offer_by_msg(m.chat.id, replied.message_id)
    buyer_id = linked_offer["buyer_id"] if linked_offer else (
        replied.from_user.id if replied.from_user and not replied.from_user.is_bot else None)
    if not buyer_id:
        return await send_text(m, f"{e('cross')} Ответь на сообщение покупателя, чтобы указать получателя ордера.")
    if buyer_id == m.from_user.id:
        return await send_text(m, f"{e('cross')} Нельзя закрыть ордер на самого себя.")

    await reg(db, m.from_user)
    if replied.from_user and not replied.from_user.is_bot:
        await reg(db, replied.from_user)
    elif not await db.get_user(buyer_id):
        return await send_text(m, f"{e('cross')} Не нашёл покупателя в базе. Пусть он сначала напишет в чате.")

    seller = await db.get_user(m.from_user.id)
    buyer = await db.get_user(buyer_id)
    # Если ответили именно на карточку «хава», закрываем только её.
    # Не превращаем неудачное атомарное закрытие в ручной ордер: иначе два
    # селлера одновременно смогут создать два ордера на одну позицию.
    if linked_offer:
        if linked_offer["status"] != "open":
            return await send_text(m, f"{e('cross')} Эта позиция уже закрыта, отменена или истекла.\n"
                                      "Для нового ордера ответь на другое сообщение покупателя.")
        order_id = await db.close_order(linked_offer, m.from_user.id, amount)
        if order_id is None:
            return await send_text(m, f"{e('cross')} Позиция уже занята другим селлером или время её действия истекло.")
    else:
        # Ручной ордер разрешён ответом на любое обычное сообщение покупателя,
        # но одно исходное сообщение нельзя закрыть дважды разными селлерами.
        order_id = await db.create_manual_order(
            m.chat.id, buyer_id, m.from_user.id, amount,
            reply_msg_id=replied.message_id
        )
        if order_id is None:
            return await send_text(m, f"{e('cross')} На это сообщение уже создан ордер.")

    await db.touch_day(buyer_id)
    await db.touch_day(m.from_user.id)
    if linked_offer and linked_offer["status"] == "open" and linked_offer["bot_msg_id"]:
        try:
            positions = norm_positions(json.loads(linked_offer["positions"]))
            await edit_card(
                bot, m.chat.id, linked_offer["bot_msg_id"],
                offer_text(positions, cfg.offer_ttl_min, "closed", order_id), reply_markup=None
            )
        except Exception:
            pass

    st = await db.user_stats(buyer_id)
    ranks = await db.get_ranks()
    rank = rank_for(st["b_max"], st["b_sum"], buyer["rank_override"], ranks)
    await send_card(
        m,
        order_closed_text(
            buyer=buyer, seller=seller, amount=amount, st=st, rank=rank,
            first_order_threshold=ranks[0][2]
        ),
    )


# ---------- балансы: активные хавы для селлеров ----------
@router.message(Command(commands=["offers", "balances"]))
@router.message(F.text.regexp(r"(?i)^\s*/?(?:балансы|балики)\s*$"))
async def cmd_balances(m: Message, bot: Bot, db: DB):
    if not m.from_user or not await is_seller(bot, m.chat.id, m.from_user.id, db):
        return
    offers = await db.open_offers(m.chat.id)
    if not offers:
        return await send_text(m, "Сейчас открытых позиций нет.")
    now = int(time.time())
    blocks = []
    for offer in offers:
        positions = norm_positions(json.loads(offer["positions"]))
        username = ("@" + offer["username"]) if offer["username"] else (offer["name"] or str(offer["buyer_id"]))
        username = str(username)[:64]
        left = max(0, offer["expires_at"] - now)
        mins, secs = divmod(left, 60)
        lines = [f"<b>{escape(username)}</b> · <code>#{offer['id']}</code>"]
        for lo, hi, comment in positions:
            amount = range_text(lo, hi)
            # Хавы указываются и отображаются в рублях.
            lines.append(f"  • <b>{amount}</b>" + (f" · {escape(comment)}" if comment else ""))
        lines.append(f"<i>Осталось {mins}:{secs:02d}</i>")
        blocks.append("\n".join(lines))

    # Делим список по лимиту строк и реальной длине Telegram-сообщения.
    pages = paginate_text_blocks(blocks, max_units=3500, max_lines=48)

    for page_no, page in enumerate(pages, 1):
        heading = f"<b>Активные хавы</b> · {len(offers)} поз."
        if len(pages) > 1:
            heading += f" · {page_no}/{len(pages)}"
        body = heading + "\n\n" + "\n\n".join(page)
        if page_no == len(pages):
            body += "\n\nЧтобы закрыть ордер, ответь <code>+сумма</code> на любое сообщение покупателя."
        await send_text(m, body)



@router.message(Command("calc"))
async def cmd_calc(m: Message, command: CommandObject):
    expression = (command.args or "").strip()
    result = parse_calc(expression)
    if result is None:
        return await send_text(m, "Формат: <code>/calc 7200/88</code> или <code>/calc 25×4</code>.")
    await send_text(m, f"{e('calc')} <b>Калькулятор</b>\n<code>{escape(expression)}</code> = <b>{fmt(result, 4)}</b>")


# ---------- калькулятор + приём «хав» ----------
@router.message(F.text, ~F.from_user.is_bot)
async def on_text(m: Message, bot: Bot, db: DB):
    if not m.from_user:
        return
    res = parse_calc(m.text)
    if res is not None:
        return await send_text(m, f"{e('calc')} <code>{escape(m.text.strip())}</code> = <b>{fmt(res, 4)}</b>")
    positions = parse_offer(m.text)
    if not positions:
        return
    await reg(db, m.from_user)
    # Замена старых позиций и создание новой выполняются одной транзакцией.
    oid, superseded = await db.create_offer_replacing(
        m.chat.id, m.from_user.id, m.message_id, positions, cfg.offer_ttl_min
    )
    for previous in superseded:
        if not previous["bot_msg_id"]:
            continue
        try:
            old_positions = norm_positions(json.loads(previous["positions"]))
            await edit_card(
                bot, m.chat.id, previous["bot_msg_id"],
                offer_text(old_positions, cfg.offer_ttl_min, "replaced"), reply_markup=None
            )
        except Exception:
            pass
    await db.touch_day(m.from_user.id)
    kb = InlineKeyboardBuilder()
    kb.button(text="🚫 Отменить", callback_data=f"oc:{oid}")
    sent = await send_card(m, offer_text(positions, cfg.offer_ttl_min), reply_markup=kb.as_markup())
    saved = await db.set_offer_bot_msg(oid, sent.message_id)
    if not saved:
        # Другой новый «хав» успел заменить эту позицию, пока Telegram отправлял карточку.
        await edit_card(
            bot, m.chat.id, sent.message_id,
            offer_text(positions, cfg.offer_ttl_min, "replaced"), reply_markup=None
        )
