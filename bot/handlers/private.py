from aiogram import F, Router
from ..vector import answer_text
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from ..config import cfg
from ..emoji import e
from ..texts import help_text

router = Router()
router.message.filter(F.chat.type == "private")


@router.message(CommandStart())
async def start(m: Message, db):
    if m.from_user:
        await db.upsert_user(m.from_user.id, m.from_user.username, m.from_user.full_name)
    await answer_text(
        m,
        f"{e('shield')} <b>Привет!</b> Я веду ордера в чате: принимаю позиции, "
        "считаю обороты, статусы и рейтинг.\n\n"
        "Добавь меня в группу и напиши <code>/help</code>."
    )


@router.message(Command("help"))
async def private_help(m: Message):
    await answer_text(m, help_text(cfg.offer_ttl_min))


@router.message(F.text, F.from_user.id.in_(cfg.admin_ids), F.entities)
async def emoji_ids(m: Message):
    """Админ присылает премиум-эмодзи → бот отвечает их id."""
    ids = [en.custom_emoji_id for en in m.entities if en.type == "custom_emoji"]
    if ids:
        await answer_text(m, "<b>ID эмодзи:</b>\n" + "\n".join(f"<code>{i}</code>" for i in ids))
