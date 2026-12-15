from aiogram import Bot, F, Router
from ..vector import answer_text
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from ..config import cfg
from ..db import DB
from ..emoji import e
from ..texts import handle, help_text, name_of
from ..utils import money

router = Router()
router.message.filter(F.chat.type == "private")
pending: dict[int, int] = {}   # user_id -> order_id (после /start proof_<id>)


def _order_id(ref: str) -> int | None:
    ref = ref.strip().split(":")[-1]
    return int(ref) if ref.isdigit() else None


@router.message(CommandStart())
async def start(m: Message, command: CommandObject):
    arg = command.args or ""
    if arg.startswith("proof_") and (oid := _order_id(arg[6:])):
        pending[m.from_user.id] = oid
        return await answer_text(
            m,
            f"{e('photo')} <b>Подтверждение ордера #{oid}</b>\n\n"
            "Пришли фотографию одним сообщением.\n"
            "<i>Убедись, что на снимке видны детали завершённой сделки.</i>"
        )
    await answer_text(m, f"{e('shield')} <b>Привет!</b> Я веду ордера в чате: принимаю позиции, "
                   "считаю обороты, статусы и рейтинг.\n\nДобавь меня в группу и напиши <code>/help</code>.")


@router.message(Command("help"))
async def private_help(m: Message):
    await answer_text(m, help_text(cfg.offer_ttl_min))


@router.message(F.photo)
async def proof(m: Message, bot: Bot, db: DB):
    # Proof принимается только после перехода по персональной ссылке.
    oid = pending.get(m.from_user.id)
    if not oid:
        return await answer_text(
            m,
            "Чтобы прикрепить подтверждение, открой персональную кнопку "
            "<b>«Отправить подтверждение»</b> в карточке закрытого ордера."
        )
    order = await db.get_order(oid)
    if not order or order["status"] != "ok":
        return await answer_text(m, f"{e('cross')} Ордер не найден.")
    if order["seller_id"] != m.from_user.id:
        return await answer_text(m, f"{e('cross')} Proof может отправить только селлер этого ордера.")
    if order["verified"]:
        return await answer_text(m, f"{e('check')} Этот ордер уже подтверждён.")
    if order["proof_file_id"]:
        return await answer_text(m, f"{e('clock')} Proof по ордеру <b>#{oid}</b> уже отправлен и ожидает проверки.")
    file_id = m.photo[-1].file_id
    proof_token = await db.set_proof(oid, file_id)
    if not proof_token:
        return await answer_text(m, f"{e('clock')} Proof уже принят к проверке или ордер закрыт. Проверь статус заявки.")
    buyer, seller = await db.get_user(order["buyer_id"]), await db.get_user(order["seller_id"])
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"pf:ok:{oid}:{proof_token}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"pf:no:{oid}:{proof_token}")]])
    cap_admin = (
        f"{e('shield')} <b>TWOROG  /  ПРОВЕРКА СДЕЛКИ</b>\n"
        f"<b>Ордер #{oid}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"{e('user')} Покупатель: <b>{name_of(buyer)}</b>\n"
        f"{e('bolt')} Селлер: <b>{handle(seller)}</b>\n"
        f"{e('coin')} Сумма: <b>{money(order['amount'])}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "<i>Проверьте подтверждение и выберите решение ниже.</i>"
    )
    targets = [cfg.proof_chat_id] if cfg.proof_chat_id else list(cfg.admin_ids)
    delivered = False
    for target in targets:
        try:
            await bot.send_photo(target, file_id, caption=cap_admin, reply_markup=kb)
            delivered = True
        except Exception:
            continue

    # Если отдельный чат проверки недоступен, пробуем личку администраторов.
    if not delivered and cfg.proof_chat_id:
        for target in cfg.admin_ids:
            try:
                await bot.send_photo(target, file_id, caption=cap_admin, reply_markup=kb)
                delivered = True
            except Exception:
                continue

    if not delivered:
        # Снимаем «ожидает проверки», чтобы селлер мог повторить отправку после восстановления связи.
        await db.set_verified(oid, proof_token, False)
        return await answer_text(m, f"{e('cross')} Не получилось передать proof на проверку. "
                                    "Попробуй отправить фото ещё раз позже.")

    pending.pop(m.from_user.id, None)
    await answer_text(m, f"{e('check')} Proof отправлен на проверку. Спасибо!")


@router.message(F.text, F.from_user.id.in_(cfg.admin_ids), F.entities)
async def emoji_ids(m: Message):
    """Админ присылает премиум-эмодзи → бот отвечает их id."""
    ids = [en.custom_emoji_id for en in m.entities if en.type == "custom_emoji"]
    if ids:
        await answer_text(m, "<b>ID эмодзи:</b>\n" + "\n".join(f"<code>{i}</code>" for i in ids))
