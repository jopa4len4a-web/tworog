import asyncio
import json
import logging
import os

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from . import emojigen, fonts
from .commands import install_command_menus
from .vector import edit_card
from .config import cfg
from .db import DB
from .handlers import admin, group, moderation, private, usercmds
from .texts import offer_text
from .utils import norm_positions


async def expire_loop(bot: Bot, db: DB):
    while True:
        try:
            for o in await db.expire_due():
                if o["bot_msg_id"]:
                    try:
                        await edit_card(
                            bot, o["chat_id"], o["bot_msg_id"],
                            offer_text(norm_positions(json.loads(o["positions"])), cfg.offer_ttl_min, "expired"),
                            reply_markup=None
                        )
                    except Exception:
                        pass
        except Exception:
            logging.exception("expire_loop")
        await asyncio.sleep(20)


async def main():
    logging.basicConfig(level=logging.INFO)
    if not cfg.token:
        raise SystemExit("Задай BOT_TOKEN в .env")
    os.makedirs(os.path.dirname(cfg.db_path) or ".", exist_ok=True)
    db = DB(cfg.db_path)
    await db.init()
    bot = Bot(cfg.token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    try:
        owner_rows = await db.list_owners()
        await install_command_menus(bot, [row["user_id"] for row in owner_rows])
    except Exception:
        logging.exception("Не удалось обновить меню команд Telegram")
    dp = Dispatcher()
    dp["db"] = db
    dp.include_routers(admin.router, private.router, moderation.router, usercmds.router, group.router)
    task = None
    try:
        await asyncio.to_thread(fonts.ensure)      # шрифт для карточки: найти или скачать
        if cfg.admin_ids and os.getenv("AUTO_EMOJI", "1") == "1":
            try:   # бот сам рисует SVG-эмодзи и подключает набор (если ещё не подключён)
                await emojigen.ensure(bot, cfg.admin_ids[0])
            except Exception as ex:
                logging.warning("auto emoji skipped: %s (нажми /start у бота и сделай /genemoji)", ex)
        task = asyncio.create_task(expire_loop(bot, db))
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await bot.session.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
