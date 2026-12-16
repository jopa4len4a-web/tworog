from html import escape

from aiogram import Bot, F, Router
from ..vector import answer_text, edit_text
from aiogram.filters import Command, CommandObject, Filter
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from ..config import cfg
from .. import emojigen
from ..db import DB
from ..emoji import e
from ..texts import handle, name_of, stats_text
from ..utils import money, period_since, fmt
from ..commands import install_owner_menu, install_private_menu

router = Router()


class IsOwner(Filter):
    async def __call__(self, event, db: DB) -> bool:
        user = getattr(event, "from_user", None)
        return bool(user and await db.is_owner(user.id))


router.message.filter(IsOwner())
router.callback_query.filter(IsOwner())

# Pending text input is intentionally per-owner. The actual settings are persisted in SQLite.
PENDING_INPUT: dict[int, tuple[str, int | None]] = {}


def panel_kb():
    kb = InlineKeyboardBuilder()
    kb.button(text="📊 Статистика", callback_data="adm:stats")
    kb.button(text="🧾 Последние ордера", callback_data="adm:last")
    kb.button(text="⚙️ Рабочий чат", callback_data="adm:chat")
    kb.button(text="🏅 Настройка рангов", callback_data="adm:ranks")
    kb.button(text="👑 Владельцы", callback_data="adm:owners")
    kb.button(text="⌘ Команды владельца", callback_data="adm:commands")
    kb.button(text="🛡 Модерация в группе", callback_data="adm:moderation")
    kb.adjust(2, 2, 2, 1)
    return kb.as_markup()


def back_kb(target="adm:home"):
    kb = InlineKeyboardBuilder()
    kb.button(text="‹ Назад", callback_data=target)
    return kb.as_markup()


def panel_text(counts, chat_id):
    chat_label = str(chat_id) if chat_id else "не выбран"
    return (f"{e('shield')} <b>TWOROG · Админка</b>\n"
            f"Пользователей: <b>{counts['users']}</b> · "
            f"активных позиций: <b>{counts['open_offers']}</b>\n"
            f"Рабочий чат: <code>{escape(chat_label)}</code>\n\n"
            "<b>Владелец</b>\n"
            "<code>/admin</code> — эта панель\n"
            "<code>/cancel номер</code> — отменить ордер\n"
            "<code>/setrank @user Название</code> — назначить ранг; <code>clear</code> — сбросить\n"
            "<code>/genemoji [версия]</code> — создать векторный набор эмодзи\n\n"
            "Настройки сохраняются в базе и переживают перезапуск бота.")


async def show_home(target, db: DB, bot=None):
    counts = await db.counts()
    chat_id = await db.get_setting("chat_id", "0")
    selected = None if not chat_id or chat_id == "0" else int(chat_id)
    body = panel_text(counts, selected)
    if isinstance(target, CallbackQuery):
        updated = await edit_text(
            target.bot, target.message.chat.id, target.message.message_id,
            body, reply_markup=panel_kb()
        )
        if updated is None:
            await answer_text(target.message, body, reply_markup=panel_kb())
        await target.answer()
    else:
        await answer_text(target, body, reply_markup=panel_kb())


@router.message(Command("admin"), F.chat.type == "private")
async def admin(m: Message, db: DB):
    await show_home(m, db)


@router.callback_query(F.data == "adm:home")
async def adm_home(cb: CallbackQuery, db: DB):
    await show_home(cb, db)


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
    t = f"{e('list')} <b>Последние ордера</b>\n\n"
    t += "\n".join(
        f"<b>#{r['id']}</b> {escape(str(r['bname'] or r['buyer_id']))} ← "
        f"{escape(str(r['sname'] or r['seller_id']))} · "
        f"<b>{money(r['amount'])}</b>"
        for r in rows
    ) or "<i>пусто</i>"
    updated = await edit_text(
        cb.bot, cb.message.chat.id, cb.message.message_id, t,
        reply_markup=back_kb()
    )
    if updated is None:
        await answer_text(cb.message, t, reply_markup=back_kb())
    await cb.answer()


@router.callback_query(F.data == "adm:chat")
async def adm_chat(cb: CallbackQuery, db: DB):
    current = await db.get_setting("chat_id", "0")
    body = ("⚙️ <b>Рабочий чат</b>\n\n"
            f"Сейчас: <code>{escape(current)}</code>\n"
            "Нажми кнопку и отправь ID группы или супергруппы, например <code>-1001234567890</code>. "
            "Бот проверит, что чат доступен.")
    kb = InlineKeyboardBuilder()
    kb.button(text="Изменить ID чата", callback_data="adm:chat:set")
    kb.button(text="‹ Назад", callback_data="adm:home")
    kb.adjust(1)
    updated = await edit_text(cb.bot, cb.message.chat.id, cb.message.message_id, body, reply_markup=kb.as_markup())
    if updated is None:
        await answer_text(cb.message, body, reply_markup=kb.as_markup())
    await cb.answer()


@router.callback_query(F.data == "adm:chat:set")
async def adm_chat_set(cb: CallbackQuery):
    PENDING_INPUT[cb.from_user.id] = ("chat_id", None)
    await answer_text(cb.message, "Отправь числовой ID рабочего чата. Например: <code>-1001234567890</code>.")
    await cb.answer()


@router.callback_query(F.data == "adm:ranks")
async def adm_ranks(cb: CallbackQuery, db: DB):
    ranks = await db.get_ranks()
    kb = InlineKeyboardBuilder()
    lines = [f"{e('trophy')} <b>Ранги и пороги</b>", ""]
    for i, (name, kind, threshold) in enumerate(ranks):
        metric = "за один ордер" if kind == "order" else "за общий оборот"
        lines.append(f"<b>{i + 1}. {escape(name)}</b> — {fmt(threshold)} USDT ({metric})")
        kb.button(text=f"{i + 1}. Название", callback_data=f"adm:rankname:{i}")
        kb.button(text=f"{i + 1}. Сумма", callback_data=f"adm:rankvalue:{i}")
    kb.button(text="‹ Назад", callback_data="adm:home")
    kb.adjust(*([2] * len(ranks)), 1)
    body = "\n".join(lines) + "\n\nДля первого ранга порог означает размер одного ордера, для остальных — накопленный оборот."
    updated = await edit_text(cb.bot, cb.message.chat.id, cb.message.message_id, body, reply_markup=kb.as_markup())
    if updated is None:
        await answer_text(cb.message, body, reply_markup=kb.as_markup())
    await cb.answer()


@router.callback_query(F.data.startswith("adm:rankname:"))
async def adm_rank_name(cb: CallbackQuery):
    idx = int(cb.data.rsplit(":", 1)[1])
    PENDING_INPUT[cb.from_user.id] = ("rank_name", idx)
    await answer_text(cb.message, "Отправь новое название ранга одним сообщением.")
    await cb.answer()


@router.callback_query(F.data.startswith("adm:rankvalue:"))
async def adm_rank_value(cb: CallbackQuery):
    idx = int(cb.data.rsplit(":", 1)[1])
    PENDING_INPUT[cb.from_user.id] = ("rank_value", idx)
    await answer_text(cb.message, "Отправь новый порог в USDT. Можно с точкой или запятой.")
    await cb.answer()


@router.callback_query(F.data == "adm:owners")
async def adm_owners(cb: CallbackQuery, db: DB):
    owners = await db.list_owners()
    kb = InlineKeyboardBuilder()
    lines = [f"{e('shield')} <b>Владельцы бота</b>", ""]
    for owner in owners:
        label = ("@" + owner["username"]) if owner["username"] else (owner["name"] or str(owner["user_id"]))
        lines.append(f"• {escape(label)} · <code>{owner['user_id']}</code>")
        if owner["user_id"] not in cfg.admin_ids:
            kb.button(text=f"Убрать {label[:24]}", callback_data=f"adm:ownerremove:{owner['user_id']}")
    kb.button(text="＋ Добавить владельца", callback_data="adm:owneradd")
    kb.button(text="‹ Назад", callback_data="adm:home")
    kb.adjust(*([1] * (len(owners) + 2)))
    body = "\n".join(lines) + "\n\nПрава привязаны к Telegram ID, а не к @username."
    updated = await edit_text(cb.bot, cb.message.chat.id, cb.message.message_id, body, reply_markup=kb.as_markup())
    if updated is None:
        await answer_text(cb.message, body, reply_markup=kb.as_markup())
    await cb.answer()


@router.callback_query(F.data == "adm:owneradd")
async def adm_owner_add(cb: CallbackQuery):
    PENDING_INPUT[cb.from_user.id] = ("owner_add", None)
    await answer_text(cb.message, "Отправь @username пользователя. Он должен хотя бы раз открыть бота (/start) или написать в рабочем чате.")
    await cb.answer()


@router.callback_query(F.data.startswith("adm:ownerremove:"))
async def adm_owner_remove(cb: CallbackQuery, db: DB):
    uid = int(cb.data.rsplit(":", 1)[1])
    owners = await db.list_owners()
    if len(owners) <= 1:
        await cb.answer("Нельзя удалить последнего владельца.", show_alert=True)
        return
    if not await db.remove_owner(uid):
        await cb.answer("Этот владелец закреплён через ADMIN_IDS или уже удалён.", show_alert=True)
        return
    await install_private_menu(cb.bot, uid)
    await cb.answer("Владелец удалён.")
    await adm_owners_refresh(cb, db)


async def adm_owners_refresh(cb: CallbackQuery, db: DB):
    owners = await db.list_owners()
    kb = InlineKeyboardBuilder()
    lines = [f"{e('shield')} <b>Владельцы бота</b>", ""]
    for owner in owners:
        label = ("@" + owner["username"]) if owner["username"] else (owner["name"] or str(owner["user_id"]))
        lines.append(f"• {escape(label)} · <code>{owner['user_id']}</code>")
        if owner["user_id"] not in cfg.admin_ids:
            kb.button(text=f"Убрать {label[:24]}", callback_data=f"adm:ownerremove:{owner['user_id']}")
    kb.button(text="＋ Добавить владельца", callback_data="adm:owneradd")
    kb.button(text="‹ Назад", callback_data="adm:home")
    kb.adjust(*([1] * (len(owners) + 2)))
    body = "\n".join(lines) + "\n\nПрава привязаны к Telegram ID, а не к @username."
    await edit_text(cb.bot, cb.message.chat.id, cb.message.message_id, body, reply_markup=kb.as_markup())


@router.callback_query(F.data == "adm:commands")
async def adm_commands(cb: CallbackQuery):
    body = (f"{e('list')} <b>Команды владельца</b>\n\n"
            "<code>/admin</code> — открыть эту панель\n"
            "<code>/cancel 1030</code> — отменить ордер по ID\n"
            "<code>/setrank @user Власть</code> — назначить ранг\n"
            "<code>/setrank @user clear</code> — вернуть автоматический ранг\n"
            "<code>/genemoji</code> — создать/подключить набор эмодзи\n"
            "<code>/genemoji 2</code> — выпустить новую версию набора\n\n"
            "Ордеры закрываются ответом селлера на сообщение покупателя.")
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


@router.message(F.chat.type == "private", F.text)
async def pending_text(m: Message, db: DB, bot: Bot):
    pending = PENDING_INPUT.get(m.from_user.id)
    if not pending:
        return
    action, idx = pending
    value = (m.text or "").strip()
    if action == "chat_id":
        try:
            chat_id = int(value)
            chat = await bot.get_chat(chat_id)
            if chat.type not in ("group", "supergroup"):
                return await answer_text(m, "Это не группа или супергруппа. Пришли корректный ID.")
        except Exception:
            return await answer_text(m, "Не удалось получить чат. Проверь ID и добавь бота в группу.")
        await db.set_setting("chat_id", chat_id)
        PENDING_INPUT.pop(m.from_user.id, None)
        return await show_home(m, db)
    if action in ("rank_name", "rank_value"):
        ranks = await db.get_ranks()
        if idx is None or idx < 0 or idx >= len(ranks):
            PENDING_INPUT.pop(m.from_user.id, None)
            return await answer_text(m, "Не нашёл этот ранг. Открой настройки заново.")
        name, kind, threshold = ranks[idx]
        if action == "rank_name":
            if not value or len(value) > 40:
                return await answer_text(m, "Название должно быть от 1 до 40 символов.")
            ranks[idx] = (value, kind, threshold)
        else:
            try:
                new_threshold = float(value.replace(",", "."))
                if not 0 < new_threshold <= 1_000_000_000:
                    raise ValueError
            except ValueError:
                return await answer_text(m, "Нужна положительная сумма в USDT, например <code>250</code>.")
            ranks[idx] = (name, kind, new_threshold)
        await db.set_ranks(ranks)
        PENDING_INPUT.pop(m.from_user.id, None)
        await answer_text(m, f"{e('check')} Настройка ранга сохранена.")
        return await adm_ranks_from_message(m, db)
    if action == "owner_add":
        if not value.startswith("@") or len(value) < 4:
            return await answer_text(m, "Пришли @username в формате <code>@username</code>.")
        user = await db.find_user(value)
        if not user:
            return await answer_text(
                m,
                "Не могу получить Telegram ID только по нику: Telegram не раскрывает ID произвольных пользователей. "
                "Пусть этот человек сначала нажмёт /start у бота или напишет в рабочем чате, затем повтори @username."
            )
        await db.add_owner(user["user_id"], user["username"], m.from_user.id)
        await install_owner_menu(bot, user["user_id"])
        PENDING_INPUT.pop(m.from_user.id, None)
        await answer_text(m, f"{e('check')} Владелец добавлен: {name_of(user)} · <code>{user['user_id']}</code>")
        return await adm_owners_from_message(m, db)


async def adm_ranks_from_message(m: Message, db: DB):
    ranks = await db.get_ranks()
    kb = InlineKeyboardBuilder()
    lines = [f"{e('trophy')} <b>Ранги и пороги</b>", ""]
    for i, (name, kind, threshold) in enumerate(ranks):
        metric = "за один ордер" if kind == "order" else "за общий оборот"
        lines.append(f"<b>{i + 1}. {escape(name)}</b> — {fmt(threshold)} USDT ({metric})")
        kb.button(text=f"{i + 1}. Название", callback_data=f"adm:rankname:{i}")
        kb.button(text=f"{i + 1}. Сумма", callback_data=f"adm:rankvalue:{i}")
    kb.button(text="‹ Назад", callback_data="adm:home")
    kb.adjust(*([2] * len(ranks)), 1)
    await answer_text(m, "\n".join(lines) + "\n\nПервый ранг — за один ордер, остальные — за общий оборот.", reply_markup=kb.as_markup())


async def adm_owners_from_message(m: Message, db: DB):
    owners = await db.list_owners()
    kb = InlineKeyboardBuilder()
    lines = [f"{e('shield')} <b>Владельцы бота</b>", ""]
    for owner in owners:
        label = ("@" + owner["username"]) if owner["username"] else (owner["name"] or str(owner["user_id"]))
        lines.append(f"• {escape(label)} · <code>{owner['user_id']}</code>")
        if owner["user_id"] not in cfg.admin_ids:
            kb.button(text=f"Убрать {label[:24]}", callback_data=f"adm:ownerremove:{owner['user_id']}")
    kb.button(text="＋ Добавить владельца", callback_data="adm:owneradd")
    kb.button(text="‹ Назад", callback_data="adm:home")
    kb.adjust(*([1] * (len(owners) + 2)))
    await answer_text(m, "\n".join(lines) + "\n\nПрава привязаны к Telegram ID, а не к @username.", reply_markup=kb.as_markup())
