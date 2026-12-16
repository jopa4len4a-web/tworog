import asyncio
import sqlite3
from io import BytesIO
from pathlib import Path

from PIL import Image
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from bot.access import _cache, _locks, admins_of, invalidate_admin_cache, is_seller
from bot.card import make_card
from bot import flat
from bot.pictures import TEMPLATES, choose_template, render_picture_card
from bot.db import DB
from bot.vector import (edit_card, edit_text, render_card, render_heading, send_text, split_caption,
                        _HEADER_MESSAGES)
from bot.fonts import ensure as ensure_font, has_cyrillic
from bot import fonts, svgicons
from bot.utils import paginate_text_blocks, parse_close, parse_offer, rank_for
from scripts.backup_db import create_backup
from scripts.backup_loop import backup_once


class AdminCacheTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        invalidate_admin_cache()
        _cache.clear()
        _locks.clear()

    async def asyncTearDown(self):
        invalidate_admin_cache()
        _cache.clear()
        _locks.clear()

    async def test_removed_admin_loses_seller_access_after_short_ttl(self):
        member = SimpleNamespace(
            user=SimpleNamespace(id=202, is_bot=False),
            status="administrator",
            can_restrict_members=True,
        )

        class FakeBot:
            admins = [member]
            calls = 0

            async def get_chat_administrators(self, chat_id):
                self.calls += 1
                return self.admins

        bot = FakeBot()
        clock = [100.0]
        with patch("bot.access.time.time", side_effect=lambda: clock[0]):
            self.assertTrue(await is_seller(bot, -100123, 202))
            self.assertEqual(bot.calls, 1)

            # Removal is immediately reflected after cache expiry, not a full minute later.
            bot.admins = []
            clock[0] = 100.0 + 16.0
            self.assertFalse(await is_seller(bot, -100123, 202))
            self.assertEqual(bot.calls, 2)

    async def test_parallel_cache_misses_share_one_telegram_lookup(self):
        member = SimpleNamespace(
            user=SimpleNamespace(id=202, is_bot=False),
            status="administrator",
            can_restrict_members=True,
        )

        class FakeBot:
            calls = 0

            async def get_chat_administrators(self, chat_id):
                self.calls += 1
                await asyncio.sleep(0)
                return [member]

        bot = FakeBot()
        with patch("bot.access.time.time", return_value=100.0):
            results = await asyncio.gather(
                *(admins_of(bot, -100123) for _ in range(12))
            )

        self.assertEqual(bot.calls, 1)
        self.assertTrue(all(202 in result for result in results))


class ScheduledBackupTests(unittest.TestCase):
    def test_worker_skips_database_until_it_exists(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / "not-created.db"
            self.assertIsNone(backup_once(missing, keep=14))

            conn = sqlite3.connect(missing)
            conn.execute("CREATE TABLE sample(value TEXT)")
            conn.execute("INSERT INTO sample(value) VALUES('ready')")
            conn.commit()
            conn.close()

            backup = backup_once(missing, keep=14)
            self.assertIsNotNone(backup)
            self.assertTrue(backup.is_file())


class BackupTests(unittest.TestCase):
    def test_backup_is_verified_and_retention_is_applied(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "bot.db"
            conn = sqlite3.connect(source)
            conn.execute("CREATE TABLE sample(value TEXT NOT NULL)")
            conn.execute("INSERT INTO sample(value) VALUES('first')")
            conn.commit()
            conn.close()

            first = create_backup(source, keep=2)
            self.assertTrue(first.is_file())

            conn = sqlite3.connect(source)
            conn.execute("INSERT INTO sample(value) VALUES('second')")
            conn.commit()
            conn.close()

            second = create_backup(source, keep=1)
            self.assertTrue(second.is_file())
            self.assertFalse(first.exists())

            conn = sqlite3.connect(second)
            values = [row[0] for row in conn.execute("SELECT value FROM sample ORDER BY rowid")]
            conn.close()
            self.assertEqual(values, ["first", "second"])

class EditableCardTests(unittest.IsolatedAsyncioTestCase):
    async def test_command_sends_heading_art_and_native_telegram_caption(self):
        class FakeBot:
            def __init__(self):
                self.calls = []

            async def send_photo(self, chat_id, photo, **kwargs):
                self.calls.append(("photo", chat_id, photo, kwargs))
                return SimpleNamespace(message_id=901)

            async def send_message(self, chat_id, text, **kwargs):
                self.calls.append(("text", chat_id, text, kwargs))
                return SimpleNamespace(message_id=902)

        bot = FakeBot()
        message = SimpleNamespace(
            bot=bot, chat=SimpleNamespace(id=-100123), message_id=800
        )
        markup = object()
        result = await send_text(message, "<b>Статистика</b>\nОборот: <b>1 250 USDT</b>", markup)

        self.assertEqual(result.message_id, 901)
        self.assertEqual(len(bot.calls), 1)
        call = bot.calls[0]
        self.assertEqual(call[0], "photo")
        self.assertEqual(call[1], -100123)
        self.assertEqual(call[3]["reply_to_message_id"], 800)
        self.assertEqual(call[3]["caption"], "Оборот: <b>1 250 USDT</b>")
        self.assertIs(call[3]["reply_markup"], markup)
        self.assertEqual(_HEADER_MESSAGES[(-100123, 901)], 901)

    async def test_long_body_keeps_the_card_attached_and_continues_in_a_reply(self):
        class FakeBot:
            def __init__(self):
                self.calls = []

            async def send_photo(self, chat_id, photo, **kwargs):
                self.calls.append(("photo", kwargs))
                return SimpleNamespace(message_id=910)

            async def send_message(self, chat_id, text, **kwargs):
                self.calls.append(("text", text, kwargs))
                return SimpleNamespace(message_id=911)

        bot = FakeBot()
        long_body = "Строка обычного текста " * 60
        markup = object()
        result = await send_text(
            SimpleNamespace(bot=bot, chat=SimpleNamespace(id=-100123), message_id=801),
            "<b>Справка</b>\n" + long_body, markup
        )
        self.assertEqual(result.message_id, 911)
        self.assertEqual([item[0] for item in bot.calls], ["photo", "text"])
        caption = bot.calls[0][1]["caption"]
        self.assertTrue(caption)
        self.assertLessEqual(len(caption.encode("utf-16-le")) // 2, 1024)
        self.assertIsNone(bot.calls[0][1]["reply_markup"])
        self.assertEqual((caption + " " + bot.calls[1][1]).split(), long_body.split())
        self.assertEqual(bot.calls[1][2]["reply_to_message_id"], 910)
        self.assertIs(bot.calls[1][2]["reply_markup"], markup)
        self.assertEqual(_HEADER_MESSAGES[(-100123, 911)], 910)

    def test_caption_split_never_breaks_html_tags(self):
        block = "<blockquote>" + "слово " * 120 + "</blockquote>\n"
        head, rest = split_caption(block * 4)
        self.assertLessEqual(len(head.encode("utf-16-le")) // 2, 1024)
        self.assertEqual(head.count("<blockquote>"), head.count("</blockquote>"))
        self.assertEqual(rest.count("<blockquote>"), rest.count("</blockquote>"))
        self.assertEqual(split_caption("коротко"), ("коротко", ""))

    async def test_edit_updates_photo_heading_and_its_native_caption(self):
        class FakeBot:
            def __init__(self):
                self.calls = []

            async def edit_message_media(self, **kwargs):
                self.calls.append(("media", kwargs))
                return "heading-and-caption-updated"

        bot = FakeBot()
        _HEADER_MESSAGES[(-100123, 903)] = 903
        markup = object()
        result = await edit_text(
            bot, -100123, 903, "<b>Топ селлеров · Неделя</b>\nПока пусто",
            reply_markup=markup
        )
        self.assertEqual(result, "heading-and-caption-updated")
        self.assertEqual(len(bot.calls), 1)
        media = bot.calls[0][1]["media"]
        self.assertEqual(media.caption, "Пока пусто")
        self.assertIs(bot.calls[0][1]["reply_markup"], markup)
        _HEADER_MESSAGES.pop((-100123, 903), None)

    async def test_edit_folds_short_text_back_into_the_card_caption(self):
        class FakeBot:
            def __init__(self):
                self.calls = []

            async def edit_message_media(self, **kwargs):
                self.calls.append(("media", kwargs))
                return "heading-updated"

            async def delete_message(self, chat_id, message_id):
                self.calls.append(("delete", message_id))

        bot = FakeBot()
        _HEADER_MESSAGES[(-100123, 904)] = 905
        markup = object()
        result = await edit_text(
            bot, -100123, 904, "<b>Справка</b>\nКороткий текст", reply_markup=markup
        )
        self.assertEqual(result, "heading-updated")
        self.assertEqual([call[0] for call in bot.calls], ["media", "delete"])
        self.assertEqual(bot.calls[0][1]["message_id"], 905)
        self.assertEqual(bot.calls[0][1]["media"].caption, "Короткий текст")
        self.assertIs(bot.calls[0][1]["reply_markup"], markup)
        self.assertEqual(_HEADER_MESSAGES[(-100123, 905)], 905)
        _HEADER_MESSAGES.pop((-100123, 905), None)

    async def test_edit_updates_card_caption_and_long_continuation(self):
        class FakeBot:
            def __init__(self):
                self.calls = []

            async def edit_message_media(self, **kwargs):
                self.calls.append(("media", kwargs))
                return "heading-updated"

            async def edit_message_text(self, **kwargs):
                self.calls.append(("text", kwargs))
                return "body-updated"

        bot = FakeBot()
        _HEADER_MESSAGES[(-100123, 906)] = 907
        markup = object()
        long_body = "Строка обычного текста " * 60
        result = await edit_text(
            bot, -100123, 906, "<b>Справка</b>\n" + long_body, reply_markup=markup
        )
        self.assertEqual(result, "body-updated")
        self.assertEqual([call[0] for call in bot.calls], ["media", "text"])
        self.assertEqual(bot.calls[0][1]["message_id"], 907)
        self.assertTrue(bot.calls[0][1]["media"].caption)
        self.assertEqual(bot.calls[1][1]["message_id"], 906)
        self.assertIs(bot.calls[1][1]["reply_markup"], markup)
        _HEADER_MESSAGES.pop((-100123, 906), None)

    async def test_edit_old_photo_card_is_upgraded_to_heading_and_native_caption(self):
        class FakeBot:
            async def edit_message_text(self, **kwargs):
                raise RuntimeError("not a text message")

            async def edit_message_media(self, **kwargs):
                self.call = kwargs
                return "updated-media"

        bot = FakeBot()
        result = await edit_card(
            bot, -100123, 777, "<b>Новый рейтинг</b>\nТекст остаётся сообщением"
        )
        self.assertEqual(result, "updated-media")
        self.assertEqual(bot.call["message_id"], 777)
        self.assertEqual(bot.call["media"].caption, "Текст остаётся сообщением")

    async def test_edit_removes_stale_buttons_if_old_message_cannot_be_edited(self):
        class FakeBot:
            def __init__(self):
                self.calls = []

            async def edit_message_text(self, **kwargs):
                self.calls.append("text")
                raise RuntimeError("not a text message")

            async def edit_message_caption(self, **kwargs):
                self.calls.append("caption")
                raise RuntimeError("not a caption")

            async def edit_message_reply_markup(self, **kwargs):
                self.calls.append("markup")
                return None

        bot = FakeBot()
        result = await edit_card(bot, -100123, 778, "Closed")
        self.assertIsNone(result)
        self.assertEqual(bot.calls, ["text", "caption", "markup"])


class SvgIconTests(unittest.TestCase):
    def test_complete_premium_icon_set_renders_to_png(self):
        icons = svgicons.render_all(px=100)
        self.assertEqual(set(icons), set(svgicons.GLYPHS))
        for name, raw in icons.items():
            with self.subTest(icon=name):
                image = Image.open(BytesIO(raw))
                self.assertEqual(image.format, "PNG")
                self.assertEqual(image.size, (100, 100))


class CardRenderTests(unittest.TestCase):
    def test_heading_is_a_valid_png_in_the_shared_card_format(self):
        first = render_card("Статистика", "Оборот: 123 USDT")
        second = render_card("Статистика", "Оборот: 987 USDT")
        other_title = render_heading("Топ покупателей")
        image = Image.open(BytesIO(first))
        self.assertEqual(image.format, "PNG")
        self.assertEqual(image.size, (flat.W, flat.H))
        self.assertEqual(first, second)
        self.assertNotEqual(first, other_title)

    def test_regular_and_bold_fonts_have_cyrillic_glyphs(self):
        for bold in (False, True):
            with self.subTest(bold=bold):
                path = ensure_font(bold=bold)
                self.assertIsNotNone(path)
                self.assertTrue(has_cyrillic(path))

    def test_manrope_weight_scale_loads_all_editorial_weights(self):
        for weight in (400, 500, 600, 700, 750, 800):
            with self.subTest(weight=weight):
                font = fonts.load(28, weight=weight)
                self.assertIsNotNone(font)
                self.assertGreater(font.getlength("TWOROG ЖЯ"), 0)

    def test_semibold_uses_bold_static_fallback(self):
        bold_path = ensure_font(bold=True)
        with patch("bot.fonts.ensure", return_value=bold_path) as ensure_mock:
            font = fonts.load(28, bold=False, weight=600)
        ensure_mock.assert_called_once_with(True)
        self.assertGreater(font.getlength("TWOROG ЖЯ"), 0)

    def test_profile_card_is_a_welcome_card_in_the_same_format(self):
        raw = make_card(
            user_id=987654321,
            name="Очень длинное имя участника TWOROG",
            username="long_username_for_layout_check",
            rank="Проверенный постоянный покупатель",
            orders=128,
            turnover=123456.789,
            best=9876.543,
            days=3,
            avatar=None,
            next_name="Следующий высокий ранг",
            progress=0.875,
        )
        image = Image.open(BytesIO(raw))
        self.assertEqual(image.format, "PNG")
        self.assertEqual(image.size, (flat.W, flat.H))
        other = make_card(
            user_id=101, name="Аня", username="anya", rank="Buyer", orders=4,
            turnover=120.5, best=50, days=2, avatar=None, next_name="Big buyer", progress=0.4
        )
        self.assertNotEqual(raw, other)

    def test_every_template_renders_a_card_with_its_own_title(self):
        seen = set()
        for template in TEMPLATES:
            with self.subTest(template=template):
                rendered = render_picture_card(template, "TWOROG · Тестовая карточка", "")
                self.assertIsNotNone(rendered)
                self.assertEqual(Image.open(BytesIO(rendered)).size, (flat.W, flat.H))
                seen.add(rendered)
                self.assertNotEqual(rendered, render_picture_card(template, "Другой заголовок", ""))
        self.assertGreater(len(seen), len(TEMPLATES) // 2)

    def test_long_titles_still_fit_the_card(self):
        rendered = render_picture_card(
            "header", "Очень длинный заголовок карточки для проверки переноса и ужатия", ""
        )
        self.assertEqual(Image.open(BytesIO(rendered)).size, (flat.W, flat.H))

    def test_template_routing_uses_heading_not_words_in_message_body(self):
        self.assertEqual(
            choose_template("TWOROG · Команды ордерного чата", "Создать позицию"),
            "commands",
        )
        self.assertEqual(choose_template("Хав: 4500", "Способ оплаты: любой"), "header")
        self.assertEqual(choose_template("Сделка успешно завершена"), "success")
        self.assertEqual(choose_template("Ошибка"), "error")
        self.assertEqual(choose_template("Топ покупателей · Неделя"), "top")
        self.assertEqual(choose_template("Статистика"), "stats")
        self.assertEqual(choose_template("ВАШ СТАТУС: Buyer"), "rank")


class OfferParserTests(unittest.TestCase):
    def test_single_hav_means_up_to_amount(self):
        self.assertEqual(parse_offer("хав 4500"), [(None, 4500.0, "")])

    def test_range_and_payment_comment(self):
        self.assertEqual(parse_offer("хав 3000-3500 qr"), [(3000.0, 3500.0, "qr")])

    def test_short_thousands_range(self):
        self.assertEqual(parse_offer("хав 3-5к"), [(3000.0, 5000.0, "")])

    def test_payment_comment_is_bounded(self):
        parsed = parse_offer("хав 3000 " + "комментарий " * 30)
        self.assertEqual(len(parsed), 1)
        self.assertLessEqual(len(parsed[0][2]), 80)

    def test_text_pagination_uses_utf16_units_and_preserves_blocks(self):
        blocks = ["🙂" * 400 for _ in range(4)]
        pages = paginate_text_blocks(blocks, max_units=1000, max_lines=48)
        flattened = [block for page in pages for block in page]
        self.assertEqual(flattened, blocks)
        for page in pages:
            units = sum(len(block.encode("utf-16-le")) // 2 + 2 for block in page)
            self.assertLessEqual(units, 1000)

    def test_text_pagination_rejects_a_single_oversized_block(self):
        with self.assertRaises(ValueError):
            paginate_text_blocks(["🙂" * 600], max_units=1000)

    def test_close_amount_and_ruble_rate(self):
        self.assertEqual(parse_close("+25.1"), (True, 25.1))
        ok, amount = parse_close("+7200/88")
        self.assertTrue(ok)
        self.assertAlmostEqual(amount, 7200 / 88)

    def test_empty_close_is_recognized_but_has_no_amount(self):
        self.assertEqual(parse_close("+"), (True, None))


class OrderDatabaseTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = DB(":memory:")
        await self.db.init()

    async def asyncTearDown(self):
        await self.db.close()

    async def test_offer_can_be_closed_only_once(self):
        offer_id = await self.db.create_offer(
            chat_id=-100123, buyer_id=101, msg_id=501,
            positions=[(None, 4500, "")], ttl_min=30
        )
        offer = await self.db.offer_by_id(offer_id)

        first, second = await asyncio.gather(
            self.db.close_order(offer, seller_id=202, amount=25.1),
            self.db.close_order(offer, seller_id=303, amount=25.1),
        )

        self.assertEqual(sum(order_id is not None for order_id in (first, second)), 1)
        rows = await self.db._all("SELECT * FROM orders")
        self.assertEqual(len(rows), 1)
        self.assertIn(rows[0]["seller_id"], (202, 303))

    async def test_concurrent_new_havs_leave_only_one_active_position(self):
        results = await asyncio.gather(
            self.db.create_offer_replacing(
                -100123, 101, 620, [(None, 4500, "")], 30
            ),
            self.db.create_offer_replacing(
                -100123, 101, 621, [(None, 3500, "")], 30
            ),
        )
        active = await self.db.open_offers(-100123)
        all_offers = await self.db._all("SELECT * FROM offers WHERE chat_id=? AND buyer_id=?", (-100123, 101))

        self.assertEqual(len(results), 2)
        self.assertEqual(len(active), 1)
        self.assertEqual(len(all_offers), 2)
        self.assertEqual(sum(row["status"] == "cancelled" for row in all_offers), 1)

    async def test_new_hav_does_not_mark_expired_offer_as_replaced(self):
        expired_id = await self.db.create_offer(
            chat_id=-100123, buyer_id=101, msg_id=630,
            positions=[(None, 4500, "")], ttl_min=30
        )
        await self.db.c.execute(
            "UPDATE offers SET expires_at=0 WHERE id=?", (expired_id,)
        )
        await self.db.c.commit()

        new_id, replaced = await self.db.create_offer_replacing(
            -100123, 101, 631, [(None, 3500, "")], 30
        )

        self.assertEqual(replaced, [])
        self.assertEqual((await self.db.offer_by_id(expired_id))["status"], "expired")
        self.assertEqual((await self.db.offer_by_id(new_id))["status"], "open")

    async def test_new_hav_supersedes_only_same_buyers_active_havs(self):
        old_id = await self.db.create_offer(
            chat_id=-100123, buyer_id=101, msg_id=610,
            positions=[(None, 4500, "")], ttl_min=30
        )
        other_buyer_id = await self.db.create_offer(
            chat_id=-100123, buyer_id=102, msg_id=611,
            positions=[(None, 3500, "")], ttl_min=30
        )
        other_chat_id = await self.db.create_offer(
            chat_id=-100999, buyer_id=101, msg_id=612,
            positions=[(None, 2500, "")], ttl_min=30
        )

        replaced = await self.db.supersede_offers(-100123, 101)
        active = await self.db.open_offers(-100123)

        self.assertEqual([row["id"] for row in replaced], [old_id])
        self.assertEqual([row["id"] for row in active], [other_buyer_id])
        self.assertEqual((await self.db.offer_by_id(other_chat_id))["status"], "open")

    async def test_balances_query_returns_only_active_havs(self):
        active_id = await self.db.create_offer(
            chat_id=-100123, buyer_id=101, msg_id=601,
            positions=[(None, 4500, "")], ttl_min=30
        )
        expired_id = await self.db.create_offer(
            chat_id=-100123, buyer_id=102, msg_id=602,
            positions=[(None, 3500, "")], ttl_min=30
        )
        await self.db.c.execute("UPDATE offers SET expires_at=0 WHERE id=?", (expired_id,))
        await self.db.c.commit()

        offers = await self.db.open_offers(-100123)

        self.assertEqual([row["id"] for row in offers], [active_id])

    async def test_expired_offer_cannot_be_closed(self):
        offer_id = await self.db.create_offer(
            chat_id=-100123, buyer_id=101, msg_id=502,
            positions=[(None, 4500, "")], ttl_min=30
        )
        await self.db.c.execute("UPDATE offers SET expires_at=0 WHERE id=?", (offer_id,))
        await self.db.c.commit()
        offer = await self.db.offer_by_id(offer_id)

        self.assertIsNone(await self.db.close_order(offer, seller_id=202, amount=25.1))

    async def test_manual_order_can_only_close_a_message_once(self):
        first, second = await asyncio.gather(
            self.db.create_manual_order(
                chat_id=-100123, buyer_id=101, seller_id=202, amount=25.1,
                reply_msg_id=7001
            ),
            self.db.create_manual_order(
                chat_id=-100123, buyer_id=101, seller_id=303, amount=25.1,
                reply_msg_id=7001
            ),
        )

        self.assertEqual(sum(order_id is not None for order_id in (first, second)), 1)
        rows = await self.db._all("SELECT * FROM orders WHERE reply_msg_id=?", (7001,))
        self.assertEqual(len(rows), 1)
        winning_id = rows[0]["id"]
        self.assertTrue(await self.db.cancel_order(winning_id))
        retried = await self.db.create_manual_order(
            chat_id=-100123, buyer_id=101, seller_id=303, amount=25.1,
            reply_msg_id=7001
        )
        self.assertIsNotNone(retried)

    async def test_existing_database_gets_new_columns_without_data_loss(self):
        with tempfile.TemporaryDirectory() as folder:
            path = folder + "/bot.db"
            original = DB(path)
            await original.init()
            order_id = await original.create_manual_order(
                chat_id=-100123, buyer_id=101, seller_id=202, amount=25.1
            )
            await original.close()

            raw = sqlite3.connect(path)
            raw.execute("DROP INDEX IF EXISTS uq_orders_manual_reply")
            raw.execute("ALTER TABLE orders DROP COLUMN reply_msg_id")
            raw.commit()
            raw.close()

            upgraded = DB(path)
            await upgraded.init()
            columns = {row["name"] for row in await upgraded._all("PRAGMA table_info(orders)")}
            order = await upgraded.get_order(order_id)
            indexes = await upgraded._all(
                "SELECT name FROM sqlite_master WHERE type='index' AND name='uq_orders_manual_reply'"
            )
            self.assertIn("reply_msg_id", columns)
            self.assertIsNotNone(order)
            self.assertEqual(order["buyer_id"], 101)
            self.assertTrue(indexes)
            await upgraded.close()

    async def test_legacy_manual_order_index_is_migrated(self):
        with tempfile.TemporaryDirectory() as folder:
            path = folder + "/legacy.db"
            original = DB(path)
            await original.init()
            await original.close()

            raw = sqlite3.connect(path)
            raw.execute("DROP INDEX IF EXISTS uq_orders_manual_reply")
            raw.execute(
                "CREATE UNIQUE INDEX uq_orders_manual_reply "
                "ON orders(chat_id, reply_msg_id) WHERE reply_msg_id IS NOT NULL"
            )
            raw.commit()
            raw.close()

            upgraded = DB(path)
            await upgraded.init()
            index = await upgraded._one(
                "SELECT sql FROM sqlite_master WHERE type='index' AND name='uq_orders_manual_reply'"
            )
            self.assertIn("status='ok'", index["sql"].lower())
            await upgraded.close()

    async def test_chat_and_rank_settings_persist_in_database(self):
        await self.db.set_setting("chat_id", -100123456789)
        self.assertEqual(await self.db.get_setting("chat_id"), "-100123456789")

        ranks = await self.db.get_ranks()
        ranks[0] = ("Новичок", "order", 75)
        ranks[1] = ("Постоянный", "turn", 300)
        await self.db.set_ranks(ranks)
        saved = await self.db.get_ranks()
        self.assertEqual(saved[0], ("Новичок", "order", 75.0))
        self.assertEqual(saved[1], ("Постоянный", "turn", 300.0))

    async def test_owner_is_stored_by_id_and_can_be_removed(self):
        await self.db.upsert_user(777, "stable_name", "Test Owner")
        self.assertTrue(await self.db.add_owner(777, "stable_name", 111))
        self.assertTrue(await self.db.is_owner(777))
        await self.db.upsert_user(777, "new_username", "Test Owner")
        owners = await self.db.list_owners()
        owner = next(row for row in owners if row["user_id"] == 777)
        self.assertEqual(owner["username"], "new_username")
        self.assertTrue(await self.db.remove_owner(777))
        self.assertFalse(await self.db.is_owner(777))

    async def test_custom_rank_thresholds_are_used(self):
        ranks = [("Starter", "order", 75), ("Regular", "turn", 300)]
        self.assertEqual(rank_for(74, 0, ranks=ranks)[0], "Участник")
        self.assertEqual(rank_for(75, 0, ranks=ranks)[0], "Starter")
        self.assertEqual(rank_for(75, 300, ranks=ranks)[0], "Regular")

    async def test_manual_order_does_not_require_an_active_offer(self):
        order_id = await self.db.create_manual_order(
            chat_id=-100123, buyer_id=101, seller_id=202, amount=25.1
        )
        order = await self.db.get_order(order_id)

        self.assertEqual(order["buyer_id"], 101)
        self.assertEqual(order["seller_id"], 202)
        self.assertAlmostEqual(order["amount"], 25.1)


if __name__ == "__main__":
    unittest.main()
