from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

def admin_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Поиск пользователей", callback_data="admin:search")],
        [InlineKeyboardButton(text="Статусы", callback_data="admin:statuses")],
        [InlineKeyboardButton(text="Настройки", callback_data="admin:settings")],
        [InlineKeyboardButton(text="Закрыть", callback_data="admin:close")]
    ])

def status_keyboard(statuses):
    rows = [[InlineKeyboardButton(
        text=f"{s['name']} — от {s['min_orders']} сделок",
        callback_data=f"status:choose:{s['name']}"
    )] for s in statuses]
    rows.append([InlineKeyboardButton(text="Добавить / изменить статус", callback_data="status:add")])
    rows.append([InlineKeyboardButton(text="Назад", callback_data="admin:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
