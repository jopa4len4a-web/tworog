"""Единый каталог команд: Telegram command menus, справка и админская панель."""
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeChat,
)


GROUP_COMMANDS = [
    ("help", "Полная справка по командам"),
    ("commands", "Альтернативная команда справки"),
    ("hav", "Разместить новую позицию"),
    ("profile", "Профиль участника"),
    ("me", "Открыть свой профиль"),
    ("status", "Текущий ранг и прогресс"),
    ("top", "Рейтинг покупателей и селлеров"),
    ("stats", "Статистика ордерного чата"),
    ("offers", "Активные хавы для селлеров"),
    ("balances", "Список активных хавов"),
    ("calc", "Калькулятор суммы и курса"),
]

MODERATION_COMMANDS = [
    ("ban", "Заблокировать участника"),
    ("unban", "Снять блокировку"),
    ("mute", "Ограничить сообщения"),
    ("unmute", "Снять ограничение сообщений"),
    ("modlog", "Последние действия модерации"),
]

PRIVATE_COMMANDS = [
    ("start", "Открыть бота"),
    ("help", "Справка и инструкции"),
]

OWNER_COMMANDS = [
    ("admin", "Панель владельца и статистика"),
    ("cancel", "Отменить ордер по номеру"),
    ("setrank", "Назначить или сбросить ранг"),
    ("genemoji", "Создать набор векторных эмодзи"),
]


def _commands(items):
    return [BotCommand(command=name, description=description) for name, description in items]


async def install_command_menus(bot, admin_ids: list[int] | None = None):
    """Устанавливает отдельные меню для группы, лички и владельцев бота."""
    await bot.set_my_commands(
        _commands(GROUP_COMMANDS + MODERATION_COMMANDS),
        scope=BotCommandScopeAllGroupChats(),
    )
    await bot.set_my_commands(
        _commands(PRIVATE_COMMANDS),
        scope=BotCommandScopeAllPrivateChats(),
    )
    for user_id in dict.fromkeys(admin_ids or []):
        await bot.set_my_commands(
            _commands(PRIVATE_COMMANDS + OWNER_COMMANDS),
            scope=BotCommandScopeChat(chat_id=user_id),
        )


async def install_owner_menu(bot, user_id: int):
    await bot.set_my_commands(
        _commands(PRIVATE_COMMANDS + OWNER_COMMANDS),
        scope=BotCommandScopeChat(chat_id=user_id),
    )


async def install_private_menu(bot, user_id: int):
    await bot.set_my_commands(
        _commands(PRIVATE_COMMANDS),
        scope=BotCommandScopeChat(chat_id=user_id),
    )
