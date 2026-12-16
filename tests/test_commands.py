import unittest

from aiogram.types import (
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeChat,
)

from bot.handlers import admin as admin_handlers, group as group_handlers, moderation as moderation_handlers, usercmds as user_handlers

from bot.commands import (
    GROUP_COMMANDS,
    MODERATION_COMMANDS,
    OWNER_COMMANDS,
    PRIVATE_COMMANDS,
    install_command_menus,
)
from bot.texts import help_text, order_closed_text
from bot.utils import parse_offer


class CommandCatalogTests(unittest.TestCase):
    def test_group_catalog_covers_every_public_and_moderation_command(self):
        names = {name for name, _ in GROUP_COMMANDS + MODERATION_COMMANDS}
        self.assertEqual(
            names,
            {
                "help", "commands", "hav", "profile", "me", "status", "top", "stats",
                "offers", "balances", "calc", "ban", "unban", "mute", "unmute", "modlog",
            },
        )

    def test_private_and_owner_catalogs_include_all_private_controls(self):
        self.assertEqual(
            {name for name, _ in PRIVATE_COMMANDS},
            {"start", "help"},
        )
        self.assertEqual(
            {name for name, _ in OWNER_COMMANDS},
            {"admin", "cancel", "setrank", "genemoji"},
        )

    def test_help_mentions_group_commands_without_proof_flow(self):
        body = help_text(60)
        for command in (
            "/hav", "/profile", "/status", "/top", "/stats", "/offers",
            "/calc", "/ban", "/unban", "/mute", "/unmute", "/modlog",
        ):
            with self.subTest(command=command):
                self.assertIn(command, body)
        self.assertNotIn("подтверждение сделки", body.lower())
        self.assertNotIn("proof", body.lower())

    def test_order_closure_message_has_no_photo_confirmation_step(self):
        body = order_closed_text(
            buyer={"name": "Buyer", "username": "buyer", "user_id": 1},
            seller={"name": "Seller", "username": "seller", "user_id": 2},
            amount=25.0,
            st={"b_orders": 1, "b_sum": 25.0},
            rank=("Buyer", "Big buyer", 0.5, 25.0, "sum"),
        )
        self.assertNotIn("подтверждение", body.lower())
        self.assertNotIn("фото", body.lower())
        self.assertIn("Закрыто ордеров", body)
        self.assertIn("<b>Buyer</b>: <code>+25$</code>", body)

    def test_slash_hav_uses_the_same_parser_as_localized_hav(self):
        self.assertEqual(
            parse_offer("/hav 3000-3500 qr"),
            [(3000.0, 3500.0, "qr")],
        )


class CommandMenuInstallTests(unittest.IsolatedAsyncioTestCase):
    async def test_group_private_and_owner_scopes_are_registered(self):
        class FakeBot:
            def __init__(self):
                self.calls = []

            async def set_my_commands(self, commands, scope=None):
                self.calls.append((commands, scope))

        bot = FakeBot()
        await install_command_menus(bot, [111, 111, 222])

        self.assertEqual(len(bot.calls), 4)
        self.assertIsInstance(bot.calls[0][1], BotCommandScopeAllGroupChats)
        self.assertIsInstance(bot.calls[1][1], BotCommandScopeAllPrivateChats)
        self.assertIsInstance(bot.calls[2][1], BotCommandScopeChat)
        self.assertIsInstance(bot.calls[3][1], BotCommandScopeChat)

        group_names = {item.command for item in bot.calls[0][0]}
        self.assertEqual(
            group_names,
            {name for name, _ in GROUP_COMMANDS + MODERATION_COMMANDS},
        )
        owner_names = {item.command for item in bot.calls[2][0]}
        self.assertEqual(
            owner_names,
            {name for name, _ in PRIVATE_COMMANDS + OWNER_COMMANDS},
        )


if __name__ == "__main__":
    unittest.main()
