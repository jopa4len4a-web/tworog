import json
import time

import aiosqlite

from .utils import day_str

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  user_id INTEGER PRIMARY KEY, username TEXT, name TEXT, rank_override TEXT, first_seen INTEGER);
CREATE TABLE IF NOT EXISTS offers(
  id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, buyer_id INTEGER, msg_id INTEGER,
  bot_msg_id INTEGER, positions TEXT, created_at INTEGER, expires_at INTEGER, status TEXT DEFAULT 'open');
CREATE INDEX IF NOT EXISTS ix_off_msg ON offers(chat_id, msg_id);
CREATE INDEX IF NOT EXISTS ix_off_bot ON offers(chat_id, bot_msg_id);
CREATE TABLE IF NOT EXISTS orders(
  id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, offer_id INTEGER, buyer_id INTEGER,
  seller_id INTEGER, amount REAL, closed_at INTEGER, verified INTEGER DEFAULT 0,
  proof_file_id TEXT, status TEXT DEFAULT 'ok');
CREATE INDEX IF NOT EXISTS ix_ord_buyer ON orders(buyer_id);
CREATE INDEX IF NOT EXISTS ix_ord_seller ON orders(seller_id);
CREATE INDEX IF NOT EXISTS ix_ord_time ON orders(closed_at);
CREATE TABLE IF NOT EXISTS active_days(user_id INTEGER, day TEXT, PRIMARY KEY(user_id, day));
"""


class DB:
    def __init__(self, path: str):
        self.path = path
        self.c: aiosqlite.Connection

    async def init(self):
        self.c = await aiosqlite.connect(self.path)
        self.c.row_factory = aiosqlite.Row
        await self.c.executescript(SCHEMA)
        await self.c.commit()

    async def _one(self, sql, args=()):
        cur = await self.c.execute(sql, args)
        return await cur.fetchone()

    async def _all(self, sql, args=()):
        cur = await self.c.execute(sql, args)
        return await cur.fetchall()

    # ---- users ----
    async def upsert_user(self, uid: int, username: str | None, name: str):
        await self.c.execute(
            "INSERT INTO users(user_id,username,name,first_seen) VALUES(?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, name=excluded.name",
            (uid, username, name, int(time.time())))
        await self.c.commit()

    async def get_user(self, uid: int):
        return await self._one("SELECT * FROM users WHERE user_id=?", (uid,))

    async def find_user(self, ref: str):
        ref = ref.lstrip("@")
        if ref.isdigit():
            return await self.get_user(int(ref))
        return await self._one("SELECT * FROM users WHERE lower(username)=lower(?)", (ref,))

    async def set_rank_override(self, uid: int, rank: str | None):
        await self.c.execute("UPDATE users SET rank_override=? WHERE user_id=?", (rank, uid))
        await self.c.commit()

    async def touch_day(self, uid: int):
        await self.c.execute("INSERT OR IGNORE INTO active_days VALUES(?,?)", (uid, day_str()))
        await self.c.commit()

    # ---- offers ----
    async def create_offer(self, chat_id, buyer_id, msg_id, positions, ttl_min) -> int:
        now = int(time.time())
        cur = await self.c.execute(
            "INSERT INTO offers(chat_id,buyer_id,msg_id,positions,created_at,expires_at) VALUES(?,?,?,?,?,?)",
            (chat_id, buyer_id, msg_id, json.dumps(positions), now, now + ttl_min * 60))
        await self.c.commit()
        return cur.lastrowid

    async def set_offer_bot_msg(self, offer_id: int, bot_msg_id: int):
        await self.c.execute("UPDATE offers SET bot_msg_id=? WHERE id=?", (bot_msg_id, offer_id))
        await self.c.commit()

    async def offer_by_msg(self, chat_id: int, msg_id: int):
        return await self._one(
            "SELECT * FROM offers WHERE chat_id=? AND (msg_id=? OR bot_msg_id=?) ORDER BY id DESC LIMIT 1",
            (chat_id, msg_id, msg_id))

    async def offer_by_id(self, oid: int):
        return await self._one("SELECT * FROM offers WHERE id=?", (oid,))

    async def set_offer_status(self, oid: int, status: str, only_open=True) -> bool:
        sql = "UPDATE offers SET status=? WHERE id=?" + (" AND status='open'" if only_open else "")
        cur = await self.c.execute(sql, (status, oid))
        await self.c.commit()
        return cur.rowcount > 0

    async def expire_due(self):
        now = int(time.time())
        rows = await self._all("SELECT * FROM offers WHERE status='open' AND expires_at<=?", (now,))
        if rows:
            await self.c.execute("UPDATE offers SET status='expired' WHERE status='open' AND expires_at<=?", (now,))
            await self.c.commit()
        return rows

    # ---- orders ----
    async def close_order(self, offer, seller_id: int, amount: float) -> int | None:
        if not await self.set_offer_status(offer["id"], "closed"):
            return None
        cur = await self.c.execute(
            "INSERT INTO orders(chat_id,offer_id,buyer_id,seller_id,amount,closed_at) VALUES(?,?,?,?,?,?)",
            (offer["chat_id"], offer["id"], offer["buyer_id"], seller_id, round(amount, 4), int(time.time())))
        await self.c.commit()
        return cur.lastrowid

    async def get_order(self, oid: int):
        return await self._one("SELECT * FROM orders WHERE id=?", (oid,))

    async def cancel_order(self, oid: int) -> bool:
        cur = await self.c.execute("UPDATE orders SET status='cancelled' WHERE id=? AND status='ok'", (oid,))
        await self.c.commit()
        return cur.rowcount > 0

    async def set_proof(self, oid: int, file_id: str):
        await self.c.execute("UPDATE orders SET proof_file_id=? WHERE id=?", (file_id, oid))
        await self.c.commit()

    async def set_verified(self, oid: int, ok: bool):
        await self.c.execute("UPDATE orders SET verified=? WHERE id=?", (1 if ok else 0, oid))
        await self.c.commit()

    async def last_orders(self, limit=10):
        return await self._all(
            "SELECT o.*, b.name bname, s.name sname FROM orders o "
            "LEFT JOIN users b ON b.user_id=o.buyer_id LEFT JOIN users s ON s.user_id=o.seller_id "
            "WHERE o.status='ok' ORDER BY o.id DESC LIMIT ?", (limit,))

    # ---- stats ----
    async def user_stats(self, uid: int) -> dict:
        b = await self._one("SELECT COUNT(*) c, COALESCE(SUM(amount),0) s FROM orders WHERE buyer_id=? AND status='ok'", (uid,))
        s = await self._one("SELECT COUNT(*) c, COALESCE(SUM(amount),0) s FROM orders WHERE seller_id=? AND status='ok'", (uid,))
        d = await self._one("SELECT COUNT(*) c FROM active_days WHERE user_id=?", (uid,))
        return dict(b_orders=b["c"], b_sum=b["s"], s_orders=s["c"], s_sum=s["s"], days=d["c"])

    async def chat_stats(self, chat_id: int | None, since: int) -> dict:
        sql = "SELECT COUNT(*) c, COALESCE(SUM(amount),0) s, COUNT(DISTINCT buyer_id) u FROM orders WHERE status='ok' AND closed_at>=?"
        args = [since]
        if chat_id is not None:
            sql += " AND chat_id=?"
            args.append(chat_id)
        r = await self._one(sql, args)
        return dict(orders=r["c"], turnover=r["s"], users=r["u"])

    async def top(self, chat_id: int | None, since: int, role="buyer", limit=10):
        col = "buyer_id" if role == "buyer" else "seller_id"
        sql = (f"SELECT u.user_id, u.name, u.username, COUNT(*) c, SUM(o.amount) s FROM orders o "
               f"JOIN users u ON u.user_id=o.{col} WHERE o.status='ok' AND o.closed_at>=?")
        args = [since]
        if chat_id is not None:
            sql += " AND o.chat_id=?"
            args.append(chat_id)
        sql += f" GROUP BY o.{col} ORDER BY s DESC LIMIT ?"
        args.append(limit)
        return await self._all(sql, args)

    async def counts(self) -> dict:
        u = await self._one("SELECT COUNT(*) c FROM users")
        o = await self._one("SELECT COUNT(*) c FROM offers WHERE status='open'")
        return dict(users=u["c"], open_offers=o["c"])
