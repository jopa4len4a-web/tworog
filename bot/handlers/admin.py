from html import escape

from aiogram import Bot, F, Router
from ..vector import answer_text, edit_text, send_text_to
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from ..config import cfg
from .. import emojigen
from ..db import DB
from ..emoji import e
from ..texts import handle, name_of, stats_text
from ..utils import money, period_since

router = Router()
is_admin = F.from_user.id.in_(cfg.admin_ids)
router.message.filter(is_admin)
router.callback_query.filter(is_admin)


def panel_kb():
    kb = InlineKeyboardBuilder()
    kb.button(text="📊 Статистика", callback_data="adm:stats")
    kb.button(text="🧾 Последние ордера", callback_data="adm:last")
    kb.button(text="⌘ Команды владельца", callback_data="adm:commands")
    kb.button(text="🛡 Модерация в группе", callback_data="adm:moderation")
    kb.adjust(2, 2)
    return kb.as_markup()


def back_kb():
    kb = InlineKeyboardBuilder()
    kb.button(text="‹ В админку", callback_data="adm:home")
    return kb.as_markup()


def panel_text(counts):
    return (f"{e('shield')} <b>TWOROG · Админка</b>\n"
            f"Пользователей: <b>{counts['users']}</b> · "
            f"активных позиций: <b>{counts['open_offers']}</b>\n\n"
            "<b>Владелец</b>\n"
            "<code>/admin</code> — эта панель\n"
            "<code>/cancel номер</code> — отменить ордер\n"
            "<code>/setrank @user Название</code> — назначить ранг; <code>clear</code> — сбросить\n"
            "<code>/genemoji [версия]</code> — создать векторный набор эмодзи\n\n"
            "Проверка proof приходит сюда отдельной карточкой с кнопками. "
            "Команды модерации и полная справка находятся в разделах ниже.")


@router.message(Command("admin"))
async def admin(m: Message, db: DB):
    await answer_text(m, panel_text(await db.counts()), reply_markup=panel_kb())


@router.callback_query(F.data == "adm:home")
async def adm_home(cb: CallbackQuery, db: DB):
    body = panel_text(await db.counts())
    updated = await edit_text(
        cb.bot, cb.message.chat.id, cb.message.message_id,
        body, reply_markup=panel_kb()
    )
    if updated is None:
        await answer_text(cb.message, body, reply_markup=panel_kb())
    await cb.answer()


@router.callback_query(F.data == "adm:stats")
async def adm_stats(cb: CallbackQuery, db: DB):
    blocks = [(t, await db.chat_stats(None, period_since(k)))
              for k, t in [("day", "Сегодня"), ("week", "Неделя"), ("all", "Всё время")]]
    body = stats_text(blocks, (await db.counts())["open_offers"])
    updated = await edit_text(
        cb.bot, cb.message.chat.id, cb.message.message_id, body,
        reply_markup=back_kb()
    )
    if updated is None:
        await answer_text(cb.message, body, reply_markup=back_kb())
    await cb.answer()


@router.callback_query(F.data == "adm:last")
async def adm_last(cb: CallbackQuery, db: DB):
    rows = await db.last_orders(10)
    t = f"{e('list')} <b>Последние ордеры</b>\n\n"
    t += "\n".join(
        f"<b>#{r['id']}</b> {escape(str(r['bname'] or r['buyer_id']))} ← "
        f"{escape(str(r['sname'] or r['seller_id']))} · "
        f"<b>{money(r['amount'])}</b>{' ✅' if r['verified'] else ''}"
        for r in rows
    ) or "<i>пусто</i>"
    updated = await edit_text(
        cb.bot, cb.message.chat.id, cb.message.message_id, t,
        reply_markup=back_kb()
    )
    if updated is None:
        await answer_text(cb.message, t, reply_markup=back_kb())
    await cb.answer()


@router.callback_query(F.data == "adm:commands")
async def adm_commands(cb: CallbackQuery):
    body = (f"{e('list')} <b>Команды владельца</b>\n\n"
            "<code>/admin</code> — открыть эту панель\n"
            "<code>/cancel 1030</code> — отменить ордер по ID\n"
            "<code>/setrank @user Власть</code> — назначить ранг\n"
            "<code>/setrank @user clear</code> — вернуть автоматический ранг\n"
            "<code>/genemoji</code> — создать/подключить набор эмодзи\n"
            "<code>/genemoji 2</code> — выпустить новую версию набора\n\n"
            "Proof проверяется кнопками «Подтвердить» и «Отклонить» на карточке, "
            "которую бот присылает после загрузки фото селлером.")
    updated = await edit_text(cb.bot, cb.message.chat.id, cb.message.message_id,
                              body, reply_markup=back_kb())
    if updated is None:
        await answer_text(cb.message, body, reply_markup=back_kb())
    await cb.answer()


@router.callback_query(F.data == "adm:moderation")
async def adm_moderation(cb: CallbackQuery):
    body = (f"{e('shield')} <b>Модерация чата</b>\n\n"
            "Все команды запускаются в группе, нужны права администратора с правом ограничивать участников.\n\n"
            "<code>/ban @user [2д] причина</code> — бан навсегда или на срок\n"
            "<code>/unban @user</code> — снять бан\n"
            "<code>/mute @user 2ч причина</code> — запретить сообщения\n"
            "<code>/unmute @user</code> — снять мут\n"
            "<code>/modlog</code> — последние 10 действий\n\n"
            "Вместо @ника можно ответить на сообщение участника или указать его Telegram ID. "
            "Срок: <code>30м</code>, <code>2ч</code>, <code>3д</code>, <code>1н</code>. "
            "Администраторов и создателя чата бот не ограничивает.")
    updated = await edit_text(cb.bot, cb.message.chat.id, cb.message.message_id,
                              body, reply_markup=back_kb())
    if updated is None:
        await answer_text(cb.message, body, reply_markup=back_kb())
    await cb.answer()


@router.message(Command("genemoji"))
async def genemoji(m: Message, bot: Bot, command: CommandObject):
    """/genemoji — нарисовать графитовые премиум-эмодзи и подключить их (/genemoji 2 — новая версия набора)."""
    ver = int(command.args) if command.args and command.args.strip().isdigit() else 1
    await answer_text(m, "🎨 Рисую графитовый набор и создаю эмодзи-пак…")
    try:
        name, n = await emojigen.generate(bot, m.from_user.id, ver)
    except Exception as ex:
        return await answer_text(m, f"❌ Не вышло: <code>{escape(str(ex))}</code>\nУбедись, что ты нажимал /start у бота.")
    await answer_text(m, f"✅ Готово: <b>{n}</b> эмодзи подключено.\nhttps://t.me/addemoji/{name}")


@router.message(Command("cancel"))
async def cancel(m: Message, command: CommandObject, db: DB):
    if not command.args or not command.args.strip().isdigit():
        return await answer_text(m, "Формат: <code>/cancel 1030</code>")
    ok = await db.cancel_order(int(command.args))
    await answer_text(m, f"{e('check')} Ордер отменён, статистика пересчитана." if ok else f"{e('cross')} Не найден.")


@router.message(Command("setrank"))
async def setrank(m: Message, command: CommandObject, db: DB):
    parts = (command.args or "").split(maxsplit=1)
    if len(parts) != 2:
        return await answer_text(m, "Формат: <code>/setrank @user Власть</code>")
    u = await db.find_user(parts[0])
    if not u:
        return await answer_text(m, f"{e('cross')} Пользователь не найден (он должен хоть раз писать в чате).")
    await db.set_rank_override(u["user_id"], None if parts[1].lower() == "clear" else parts[1])
    await answer_text(m, f"{e('check')} Готово: {name_of(u)} → <b>{escape(parts[1])}</b>")


@router.callback_query(F.data.startswith("pf:"))
async def proof_decision(cb: CallbackQuery, bot: Bot, db: DB):
    parts = cb.data.split(":")
    if len(parts) != 4 or parts[1] not in ("ok", "no") or not parts[2].isdigit():
        return await cb.answer("Кнопка проверки устарела", show_alert=True)
    _, act, raw_oid, proof_token = parts
    oid = int(raw_oid)
    order = await db.get_order(oid)
    if not order:
        return await cb.answer("Нет такого ордера")
    ok = act == "ok"
    changed = await db.set_verified(oid, proof_token, ok)
    if not changed:
        try:
            await cb.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        return await cb.answer("Этот proof уже проверен или заменён новым", show_alert=True)
    mark = "✅ Подтверждён" if ok else "❌ Отклонён"
    await cb.message.edit_caption(caption=(cb.message.html_text or "") + f"\n\n<b>{mark}</b> · {escape(cb.from_user.full_name)}",
                                  reply_markup=None)
    for uid in {order["seller_id"], order["buyer_id"]} if ok else {order["seller_id"]}:
        try:
            await send_text_to(
                bot, uid,
                f"{e('check') if ok else e('cross')} <b>Ордер #{order['id']}</b>\n"
                f"{'Proof подтверждён.' if ok else 'Proof отклонён. Отправь фото ещё раз.'}"
            )
        except Exception:
            pass
    await cb.answer(mark)
