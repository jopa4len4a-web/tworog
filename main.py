import asyncio, os, re, time
from datetime import datetime, timezone
from PIL import Image, ImageDraw, ImageFont
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery, FSInputFile, ChatPermissions
from aiogram.exceptions import TelegramBadRequest
from config import BOT_TOKEN, ADMIN_IDS, DEFAULT_CHAT_ID, STATIC_DIR, ORDER_TTL_SECONDS
import database as db
from keyboards import admin_keyboard, status_keyboard

bot = Bot(BOT_TOKEN)
dp = Dispatcher()
admin_wait = {}

def is_admin(uid):
    return uid in ADMIN_IDS

def parse_amount(text):
    m = re.search(r'(?<!\w)(\d+(?:[.,]\d+)?)\s*([$₽])', text)
    if not m:
        return 0.0, "USD"
    return float(m.group(1).replace(",", ".")), ("USD" if m.group(2) == "$" else "RUB")

def parse_duration(s):
    m = re.fullmatch(r'(\d+)(m|h|d)', s.lower())
    if not m: return None
    n, unit = int(m.group(1)), m.group(2)
    return n * {"m":60,"h":3600,"d":86400}[unit]

def ensure_assets():
    os.makedirs(STATIC_DIR, exist_ok=True)
    required = ["logo.png","profile_bg.png","icon_order.png","icon_ban.png",
                "icon_mute.png","icon_settings.png","icon_stats.png",
                "status_buyer.png","status_seller.png","status_big_buyer.png"]
    if not all(os.path.exists(os.path.join(STATIC_DIR, x)) for x in required):
        import generate_images
        generate_images.make()

async def timer(order_id, chat_id, message_id, expires_at):
    await asyncio.sleep(max(0, expires_at - time.time()))
    row = await db.expire_order(order_id)
    if row:
        try:
            await bot.send_message(chat_id, "Срок истек", reply_to_message_id=message_id)
        except Exception:
            pass

async def restore_timers():
    for order in await db.pending_orders():
        asyncio.create_task(timer(order["id"], order["chat_id"], order["message_id"], order["expires_at"]))

def profile_image(user, avatar_path=None):
    ensure_assets()
    bg = Image.open(os.path.join(STATIC_DIR, "profile_bg.png")).convert("RGBA").resize((900,520))
    d = ImageDraw.Draw(bg)
    try: f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
    except: f = ImageFont.load_default()
    d.text((60,130), f"Ник: {user.get('username') or user.get('full_name') or user['id']}", fill="white", font=f)
    d.text((60,195), f"Статус: {user['status']}", fill="white", font=f)
    d.text((60,260), f"Закрыто сделок: {user['orders_closed']}", fill="white", font=f)
    d.text((60,325), f"Оборот: ${user['total_volume']:.2f}", fill="white", font=f)
    if avatar_path and os.path.exists(avatar_path):
        av = Image.open(avatar_path).convert("RGBA").resize((150,150))
        mask = Image.new("L",(150,150),0); ImageDraw.Draw(mask).ellipse((0,0,149,149),fill=255)
        bg.paste(av,(680,120),mask)
    path = os.path.join(STATIC_DIR, f"profile_{user['id']}.png")
    bg.save(path)
    return path

async def get_avatar(user_id):
    try:
        photos = await bot.get_user_profile_photos(user_id, limit=1)
        if not photos.total_count: return None
        file = await bot.get_file(photos.photos[0][-1].file_id)
        path = os.path.join(STATIC_DIR, f"avatar_{user_id}.jpg")
        await bot.download_file(file.file_path, path)
        return path
    except Exception:
        return None

@dp.message(CommandStart())
async def start(message: Message):
    await db.upsert_user(message.from_user.id, message.from_user.username, message.from_user.full_name)
    await message.answer("Творожок запущен. Для профиля: /профиль")

@dp.message(Command("профиль"))
async def profile(message: Message):
    await db.upsert_user(message.from_user.id, message.from_user.username, message.from_user.full_name)
    user = await db.get_user(message.from_user.id)
    avatar = await get_avatar(message.from_user.id)
    path = profile_image(user, avatar)
    await message.answer_photo(FSInputFile(path))

@dp.message(Command("admin"))
async def admin(message: Message):
    if not is_admin(message.from_user.id): return
    if message.chat.type != "private":
        await message.answer("Админ-панель доступна только в личных сообщениях.")
        return
    await message.answer("Панель администратора", reply_markup=admin_keyboard())

@dp.callback_query(F.data == "admin:home")
async def admin_home(c: CallbackQuery):
    if not is_admin(c.from_user.id): return await c.answer("Нет доступа", show_alert=True)
    await c.message.edit_text("Панель администратора", reply_markup=admin_keyboard())
    await c.answer()

@dp.callback_query(F.data == "admin:close")
async def admin_close(c: CallbackQuery):
    if is_admin(c.from_user.id): await c.message.delete()
    await c.answer()

@dp.callback_query(F.data == "admin:search")
async def search_start(c: CallbackQuery):
    if not is_admin(c.from_user.id): return await c.answer("Нет доступа", show_alert=True)
    admin_wait[c.from_user.id] = "search"
    await c.message.answer("Отправьте ID, username или часть имени пользователя.")
    await c.answer()

@dp.callback_query(F.data == "admin:statuses")
async def statuses(c: CallbackQuery):
    if not is_admin(c.from_user.id): return await c.answer("Нет доступа", show_alert=True)
    await c.message.edit_text("Настройка статусов:", reply_markup=status_keyboard(await db.all_statuses()))
    await c.answer()

@dp.callback_query(F.data == "status:add")
async def status_add(c: CallbackQuery):
    if not is_admin(c.from_user.id): return await c.answer("Нет доступа", show_alert=True)
    admin_wait[c.from_user.id] = "status_add"
    await c.message.answer("Отправьте одной строкой: Название | минимум закрытых сделок | описание")
    await c.answer()

@dp.callback_query(F.data.startswith("status:choose:"))
async def status_choose(c: CallbackQuery):
    if not is_admin(c.from_user.id): return await c.answer("Нет доступа", show_alert=True)
    name = c.data.split(":",2)[2]
    admin_wait[c.from_user.id] = f"setstatus:{name}"
    await c.message.answer(f"Отправьте ID пользователя, которому установить статус «{name}».")
    await c.answer()

@dp.callback_query(F.data == "admin:settings")
async def settings(c: CallbackQuery):
    if not is_admin(c.from_user.id): return await c.answer("Нет доступа", show_alert=True)
    chat_id = await db.get_setting("chat_id", str(DEFAULT_CHAT_ID))
    keywords = await db.get_setting("keywords", "хав,куплю")
    await c.message.edit_text(
        f"Текущий chat_id: {chat_id}\\nКлючевые слова: {keywords}\\n\\n"
        "Изменить: /setchat ID или /setkeywords слово1,слово2",
        reply_markup=admin_keyboard())
    await c.answer()

@dp.message(Command("setchat"))
async def setchat(message: Message):
    if not is_admin(message.from_user.id) or message.chat.type != "private": return
    try:
        await db.set_setting("chat_id", int(message.text.split(maxsplit=1)[1]))
        await message.answer("ID группы сохранён.")
    except Exception:
        await message.answer("Формат: /setchat -1001234567890")

@dp.message(Command("setkeywords"))
async def setkeywords(message: Message):
    if not is_admin(message.from_user.id) or message.chat.type != "private": return
    value = message.text.partition(" ")[2].strip()
    if not value: return await message.answer("Формат: /setkeywords хав,куплю")
    await db.set_setting("keywords", value)
    await message.answer("Ключевые слова обновлены.")

@dp.message(Command("give"))
async def give(message: Message):
    if not is_admin(message.from_user.id) or message.chat.type != "private": return
    parts = message.text.split()
    if len(parts) < 3: return await message.answer("Формат: /give @username amount")
    username = parts[1].lstrip("@")
    try: amount = float(parts[2].replace(",", "."))
    except: return await message.answer("Сумма должна быть числом.")
    users = await db.list_users(username)
    target = next((u for u in users if (u.get("username") or "").lower() == username.lower()), None)
    if not target: return await message.answer("Пользователь не найден в базе.")
    await db.update_user_field(target["id"], "balance", target["balance"] + amount)
    target = await db.get_user(target["id"])
    chat_id = int(await db.get_setting("chat_id", str(DEFAULT_CHAT_ID)) or 0)
    summary = (f"Начисление: {amount:.2f}\\nСтатус: {target['status']}\\n"
               f"Закрытых сделок: {target['orders_closed']}\\nОборот: ${target['total_volume']:.2f}\\n"
               f"Позиции: {target['orders_closed']}")
    if chat_id:
        await bot.send_message(chat_id, summary)
    await message.answer("Баланс начислен.\\n" + summary)

@dp.message(Command("mute"))
async def mute(message: Message):
    if not is_admin(message.from_user.id) or message.chat.type != "private": return
    p = message.text.split()
    if len(p) != 3: return await message.answer("Формат: /mute @username 1h")
    seconds = parse_duration(p[2])
    if not seconds: return await message.answer("Время: 15m, 1h, 1d.")
    target = next((u for u in await db.list_users(p[1].lstrip("@")) if (u.get("username") or "").lower()==p[1].lstrip("@").lower()), None)
    if not target: return await message.answer("Пользователь не найден.")
    until = time.time() + seconds
    await db.update_user_field(target["id"], "mute_until", until)
    chat_id = int(await db.get_setting("chat_id", str(DEFAULT_CHAT_ID)) or 0)
    if chat_id:
        try:
            await bot.restrict_chat_member(chat_id, target["id"], permissions=ChatPermissions(can_send_messages=False), until_date=datetime.fromtimestamp(until, timezone.utc))
        except Exception as e:
            await message.answer(f"Срок сохранён в базе, но ограничение Telegram не применилось: {e}")
            return
    await message.answer("Пользователь ограничен.")

@dp.message(Command("ban"))
async def ban(message: Message):
    if not is_admin(message.from_user.id) or message.chat.type != "private": return
    p = message.text.split(maxsplit=2)
    if len(p) < 3: return await message.answer("Формат: /ban @username причина")
    target = next((u for u in await db.list_users(p[1].lstrip("@")) if (u.get("username") or "").lower()==p[1].lstrip("@").lower()), None)
    if not target: return await message.answer("Пользователь не найден.")
    await db.update_user_field(target["id"], "is_banned", 1)
    chat_id = int(await db.get_setting("chat_id", str(DEFAULT_CHAT_ID)) or 0)
    if chat_id:
        try: await bot.ban_chat_member(chat_id, target["id"])
        except Exception as e: return await message.answer(f"В базе отмечен как заблокированный, Telegram-бан не выполнен: {e}")
    await message.answer("Пользователь заблокирован. Причина: " + p[2])

@dp.message()
async def group_handler(message: Message):
    if not message.from_user or message.from_user.is_bot: return
    # Free-text steps in the private admin panel.
    if message.chat.type == "private" and is_admin(message.from_user.id):
        state = admin_wait.get(message.from_user.id)
        if state:
            if state == "search":
                users = await db.list_users((message.text or "").strip())
                if not users:
                    await message.answer("Ничего не найдено.")
                else:
                    lines = [f"ID {u['id']} | @{u.get('username') or '-'} | {u['status']} | баланс {u['balance']:.2f}" for u in users]
                    await message.answer("\\n".join(lines))
            elif state == "status_add":
                try:
                    name, minimum, desc = [x.strip() for x in (message.text or "").split("|", 2)]
                    await db.save_status(name, int(minimum), desc)
                    await message.answer("Статус сохранён.")
                except Exception:
                    await message.answer("Формат: Название | 5 | описание")
            elif state.startswith("setstatus:"):
                name = state.split(":", 1)[1]
                try:
                    uid = int((message.text or "").strip())
                    if not await db.get_user(uid):
                        await message.answer("Пользователь не найден.")
                    else:
                        await db.update_user_field(uid, "status", name)
                        await message.answer(f"Статус пользователя {uid} изменён на {name}.")
                except Exception:
                    await message.answer("Отправьте числовой Telegram ID.")
            admin_wait.pop(message.from_user.id, None)
        return
    await db.upsert_user(message.from_user.id, message.from_user.username, message.from_user.full_name)
    user = await db.get_user(message.from_user.id)
    if user and user["is_banned"]:
        try: await message.delete()
        except: pass
        return
    mute_until = user.get("mute_until") if user else None
    if mute_until and mute_until > time.time():
        try: await message.delete()
        except: pass
        return
    if message.chat.type not in ("group","supergroup"): return

    # Ответ администратора формата +74 закрывает ровно одну активную позицию на $74.
    if message.reply_to_message and is_admin(message.from_user.id):
        m = re.fullmatch(r'\+(\d+(?:[.,]\d+)?)', (message.text or "").strip())
        if m:
            amount = float(m.group(1).replace(",", "."))
            original = message.reply_to_message.from_user
            if original:
                await db.upsert_user(original.id, original.username, original.full_name)
                ok = await db.close_latest_order(original.id, amount, "USD")
                await message.reply("Позиция закрыта на ${:.2f}.".format(amount) if ok else "У пользователя нет активной позиции.")
            return

    text = (message.text or "").lower()
    keywords = [x.strip().lower() for x in (await db.get_setting("keywords", "хав,куплю")).split(",") if x.strip()]
    if not any(re.search(r'(?<!\w)'+re.escape(k)+r'(?!\w)', text, re.I) for k in keywords):
        return
    amount, currency = parse_amount(message.text or "")
    expires = time.time() + ORDER_TTL_SECONDS
    sent = await message.reply("Принято позиций — 1")
    order_id = await db.create_order(message.from_user.id, amount, currency, message.chat.id, sent.message_id, expires)
    asyncio.create_task(timer(order_id, message.chat.id, sent.message_id, expires))

@dp.message()
async def unused_fallback(message: Message):
    pass

@dp.message()
async def admin_text_router(message: Message):
    if not is_admin(message.from_user.id) or message.chat.type != "private": return
    state = admin_wait.get(message.from_user.id)
    if not state: return
    if state == "search":
        users = await db.list_users(message.text.strip())
        if not users: return await message.answer("Ничего не найдено.")
        lines = [f"ID {u['id']} | @{u.get('username') or '-'} | {u['status']} | баланс {u['balance']:.2f}" for u in users]
        await message.answer("\\n".join(lines))
    elif state == "status_add":
        try:
            name, minimum, desc = [x.strip() for x in message.text.split("|",2)]
            await db.save_status(name, int(minimum), desc if len(desc)>0 else "")
            await message.answer("Статус сохранён.")
        except Exception:
            await message.answer("Формат: Название | 5 | описание")
    elif state.startswith("setstatus:"):
        name = state.split(":",1)[1]
        try:
            uid = int(message.text.strip())
            if not await db.get_user(uid): return await message.answer("Пользователь не найден.")
            await db.update_user_field(uid, "status", name)
            await message.answer(f"Статус пользователя {uid} изменён на {name}.")
        except Exception:
            await message.answer("Отправьте числовой Telegram ID.")
    admin_wait.pop(message.from_user.id, None)

async def main():
    if BOT_TOKEN == "PASTE_BOT_TOKEN_HERE":
        raise RuntimeError("Укажи BOT_TOKEN в config.py или переменной окружения.")
    ensure_assets()
    await db.init_db()
    await restore_timers()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
