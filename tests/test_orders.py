import unittest

from bot.db import DB
from bot.utils import parse_close, parse_offer


class OfferParserTests(unittest.TestCase):
    def test_single_hav_means_up_to_amount(self):
        self.assertEqual(parse_offer("хав 4500"), [(None, 4500.0, "")])

    def test_range_and_payment_comment(self):
        self.assertEqual(parse_offer("хав 3000-3500 qr"), [(3000.0, 3500.0, "qr")])

    def test_short_thousands_range(self):
        self.assertEqual(parse_offer("хав 3-5к"), [(3000.0, 5000.0, "")])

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
        await self.db.c.close()

    async def test_offer_can_be_closed_only_once(self):
        offer_id = await self.db.create_offer(
            chat_id=-100123, buyer_id=101, msg_id=501,
            positions=[(None, 4500, "")], ttl_min=30
        )
        offer = await self.db.offer_by_id(offer_id)

        first = await self.db.close_order(offer, seller_id=202, amount=25.1)
        second = await self.db.close_order(offer, seller_id=303, amount=25.1)

        self.assertIsNotNone(first)
        self.assertIsNone(second)
        rows = await self.db._all("SELECT * FROM orders")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["seller_id"], 202)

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
