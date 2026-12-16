"""Модерация: /ban /unban /mute /unmute /modlog — для админов чата с правом ограничивать."""
from datetime import timedelta
from ..vector import send_text
from html import escape

from aiogram import Bot, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import ChatPermissions, Message

from ..access import can_restrict
from ..db import DB
from ..emoji import e
from ..utils import fmt_minutes, parse_duration
from .group import AllowedChat, RegisterUserMiddleware

router = Router()
router.message.outer_middleware(RegisterUserMiddleware())
router.message.filter(AllowedChat())

MAX_MINUTES = 366 * 1440           # дольше — Telegram считает бессрочным
DEFAULT_MUTE = 60


def _link(uid: int, name: str) -> str:
    return f'<a href="tg://user?id={uid}">{escape(name)}</a>'


async def _resolve(m: Message, db: DB, tokens: list[str]):
    """-> (user_id, имя, оставшиеся токены) | None. Цель: ответ на сообщение, либо @ник / id первым словом."""
    if m.reply_to_message and m.reply_to_message.from_user:
        u = m.reply_to_message.from_user
        await db.upsert_user(u.id, u.username, u.full_name)
        return u.id, u.full_name, tokens
    if tokens:
        ref = tokens[0]
        if ref.isdigit():
            row = await db.get_user(int(ref))
            return int(ref), (row["name"] if row else ref), tokens[1:]
        if ref.startswith("@"):
            row = await db.find_user(ref)
            if row:
                return row["user_id"], row["name"] or ref, tokens[1:]
    return None


async def _prepare(m: Message, bot: Bot, db: DB, command: CommandObject):
    """Общая проверка: права модератора, цель, защита админов. -> (uid, name, rest) | None."""
    if not m.from_user or not await can_restrict(bot, m.chat.id, m.from_user.id, db):
        await send_text(m, f"{e('ban')} Нужны права админа с правом ограничивать участников.")
        return None
    tokens = (command.args or "").split()
    got = await _resolve(m, db, tokens)
    if not got:
        await send_text(m, "Укажи пользователя: ответом на сообщение или <code>@ник</code> / id.")
        return None
    uid, name, rest = got
    if uid == (await bot.get_me()).id:
        return None
    try:
        member = await bot.get_chat_member(m.chat.id, uid)
        if member.status in ("creator", "administrator"):
            await send_text(m, f"{e('shield')} Админов ограничивать нельзя.")
            return None
    except Exception:
        pass
    return uid, name, rest


def _split_time(rest: list[str], default: int | None):
    mins = default
    if rest:
        p = parse_duration(rest[0])
        if p:
            mins, rest = p, rest[1:]
    return mins, " ".join(rest).strip()


def _tail(mins: int | None, reason: str, who: Message) -> str:
    t = f"\nСрок: <b>{fmt_minutes(mins)}</b>" if mins else "\nСрок: <b>навсегда</b>"
    if reason:
        t += f"\nПричина: {escape(reason)}"
    return t + f"\nМодератор: {_link(who.from_user.id, who.from_user.full_name)}"


@router.message(Command("mute"))
async def cmd_mute(m: Message, bot: Bot, db: DB, command: CommandObject):
    got = await _prepare(m, bot, db, command)
    if not got:
        return
    uid, name, rest = got
    mins, reason = _split_time(rest, DEFAULT_MUTE)
    until = timedelta(minutes=mins) if mins and mins <= MAX_MINUTES else None
    try:
        await bot.restrict_chat_member(m.chat.id, uid, permissions=ChatPermissions(can_send_messages=False),
                                       until_date=until)
    except Exception as ex:
        return await send_text(m, f"{e('cross')} Не удалось: <code>{escape(str(ex))}</code>")
    await db.log_mod(m.chat.id, uid, m.from_user.id, "mute", reason, mins)
    await send_text(m, f"{e('mute')} <b>Мут</b> · {_link(uid, name)}" + _tail(mins if until else None, reason, m))


@router.message(Command("unmute"))
async def cmd_unmute(m: Message, bot: Bot, db: DB, command: CommandObject):
    got = await _prepare(m, bot, db, command)
    if not got:
        return
    uid, name, _ = got
    try:
        chat = await bot.get_chat(m.chat.id)
        perms = chat.permissions or ChatPermissions(
            can_send_messages=True, can_send_audios=True, can_send_documents=True, can_send_photos=True,
            can_send_videos=True, can_send_video_notes=True, can_send_voice_notes=True, can_send_polls=True,
            can_send_other_messages=True, can_add_web_page_previews=True)
        await bot.restrict_chat_member(m.chat.id, uid, permissions=perms)
    except Exception as ex:
        return await send_text(m, f"{e('cross')} Не удалось: <code>{escape(str(ex))}</code>")
    await db.log_mod(m.chat.id, uid, m.from_user.id, "unmute")
    await send_text(m, f"{e('check')} Мут снят · {_link(uid, name)}")


@router.message(Command("ban"))
async def cmd_ban(m: Message, bot: Bot, db: DB, command: CommandObject):
    got = await _prepare(m, bot, db, command)
    if not got:
        return
    uid, name, rest = got
    mins, reason = _split_time(rest, None)
    until = timedelta(minutes=mins) if mins and mins <= MAX_MINUTES else None
    try:
        await bot.ban_chat_member(m.chat.id, uid, until_date=until)
    except Exception as ex:
        return await send_text(m, f"{e('cross')} Не удалось: <code>{escape(str(ex))}</code>")
    await db.log_mod(m.chat.id, uid, m.from_user.id, "ban", reason, mins)
    await send_text(m, f"{e('ban')} <b>Бан</b> · {_link(uid, name)}" + _tail(mins if until else None, reason, m))


@router.message(Command("unban"))
async def cmd_unban(m: Message, bot: Bot, db: DB, command: CommandObject):
    got = await _prepare(m, bot, db, command)
    if not got:
        return
    uid, name, _ = got
    try:
        await bot.unban_chat_member(m.chat.id, uid, only_if_banned=True)
    except Exception as ex:
        return await send_text(m, f"{e('cross')} Не удалось: <code>{escape(str(ex))}</code>")
    await db.log_mod(m.chat.id, uid, m.from_user.id, "unban")
    await send_text(m, f"{e('check')} Бан снят · {_link(uid, name)}")


@router.message(Command("modlog"))
async def cmd_modlog(m: Message, bot: Bot, db: DB):
    if not m.from_user or not await can_restrict(bot, m.chat.id, m.from_user.id):
        return
    rows = await db.mod_log(m.chat.id, 10)
    t = f"{e('shield')} <b>Журнал модерации</b>\n\n"
    if not rows:
        return await send_text(m, t + "<i>пусто</i>")
    names = {"mute": "мут", "unmute": "размут", "ban": "бан", "unban": "разбан"}
    for r in rows:
        who = r["tname"] or r["tuser"] or r["target_id"]
        t += (f"<b>{names.get(r['action'], r['action'])}</b> · {escape(str(who))}"
              + (f" · {fmt_minutes(r['minutes'])}" if r["minutes"] else "")
              + (f" · {escape(r['reason'])}" if r["reason"] else "")
              + f" · {escape(r['aname'] or str(r['admin_id']))}\n")
    await send_text(m, t)
