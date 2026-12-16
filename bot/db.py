import asyncio
import json
import time

import aiosqlite

from .utils import RANKS, day_str
from .config import cfg

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  user_id INTEGER PRIMARY KEY, username TEXT, name TEXT, rank_override TEXT, first_seen INTEGER);
CREATE TABLE IF NOT EXISTS offers(
  id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, buyer_id INTEGER, msg_id INTEGER,
  bot_msg_id INTEGER, positions TEXT, created_at INTEGER, expires_at INTEGER, status TEXT DEFAULT 'open');
CREATE INDEX IF NOT EXISTS ix_off_msg ON offers(chat_id, msg_id);
CREATE INDEX IF NOT EXISTS ix_off_bot ON offers(chat_id, bot_msg_id);
CREATE INDEX IF NOT EXISTS ix_off_chat_status_expiry ON offers(chat_id, status, expires_at, id);
CREATE TABLE IF NOT EXISTS orders(
  id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, offer_id INTEGER, buyer_id INTEGER,
  seller_id INTEGER, amount REAL, closed_at INTEGER, reply_msg_id INTEGER, status TEXT DEFAULT 'ok');
CREATE INDEX IF NOT EXISTS ix_ord_buyer ON orders(buyer_id);
CREATE INDEX IF NOT EXISTS ix_ord_seller ON orders(seller_id);
CREATE INDEX IF NOT EXISTS ix_ord_time ON orders(closed_at);
CREATE INDEX IF NOT EXISTS ix_ord_status_time ON orders(status, closed_at);
CREATE TABLE IF NOT EXISTS active_days(user_id INTEGER, day TEXT, PRIMARY KEY(user_id, day));
CREATE TABLE IF NOT EXISTS mod_actions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, target_id INTEGER, admin_id INTEGER,
  action TEXT, reason TEXT, minutes INTEGER, ts INTEGER);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS owners(
  user_id INTEGER PRIMARY KEY, username TEXT, added_by INTEGER, created_at INTEGER NOT NULL);
"""


class DB:
    def __init__(self, path: str):
        self.path = path
        self.c: aiosqlite.Connection
        # aiosqlite shares one connection between handlers; serialize complete
        # read/write sections so one handler cannot commit another's transaction.
        self._lock = asyncio.Lock()

    async def init(self):
        self.c = await aiosqlite.connect(self.path, timeout=10)
        self.c.row_factory = aiosqlite.Row
        await self.c.execute("PRAGMA busy_timeout=10000")
        await self.c.execute("PRAGMA foreign_keys=ON")
        # WAL даёт читателям работать, пока идёт запись; для :memory: SQLite
        # автоматически оставляет режим MEMORY, что удобно для тестов.
        await self.c.execute("PRAGMA journal_mode=WAL")
        await self.c.executescript(SCHEMA)
        await self.c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('chat_id','0')")
        default_ranks = [{"name": n, "kind": k, "threshold": v} for n, k, v in RANKS]
        await self.c.execute(
            "INSERT OR IGNORE INTO settings(key,value) VALUES('rank_config',?)",
            (json.dumps(default_ranks, ensure_ascii=False),)
        )
        for owner_id in cfg.admin_ids:
            await self.c.execute(
                "INSERT OR IGNORE INTO owners(user_id,username,added_by,created_at) VALUES(?,?,?,?)",
                (owner_id, None, owner_id, int(time.time()))
            )
        # Add the reply reference to existing databases without dropping user data.
        columns = {row["name"] for row in await self._all("PRAGMA table_info(orders)")}
        if "reply_msg_id" not in columns:
            await self.c.execute("ALTER TABLE orders ADD COLUMN reply_msg_id INTEGER")
        # Обновляем старую версию индекса, не блокируя повтор после отменённого ордера.
        index = await self._one(
            "SELECT sql FROM sqlite_master WHERE type='index' AND name='uq_orders_manual_reply'")
        if index and "status='ok'" not in (index["sql"] or "").lower():
            await self.c.execute("DROP INDEX uq_orders_manual_reply")
        # Один действующий ручной ордер на конкретное сообщение.
        await self.c.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_orders_manual_reply "
            "ON orders(chat_id, reply_msg_id) WHERE reply_msg_id IS NOT NULL AND status='ok'")
        await self.c.commit()

    async def close(self):
        """Закрывает соединение, не оставляя SQLite-файл занятым после остановки."""
        if getattr(self, "c", None) is not None:
            async with self._lock:
                await self.c.close()

    async def _one_raw(self, sql, args=()):
        cur = await self.c.execute(sql, args)
        return await cur.fetchone()

    async def _all_raw(self, sql, args=()):
        cur = await self.c.execute(sql, args)
        return await cur.fetchall()

    async def _one(self, sql, args=()):
        async with self._lock:
            return await self._one_raw(sql, args)

    async def _all(self, sql, args=()):
        async with self._lock:
            return await self._all_raw(sql, args)

    # ---- users ----
    async def upsert_user(self, uid: int, username: str | None, name: str):
        async with self._lock:
            await self.c.execute(
                "INSERT INTO users(user_id,username,name,first_seen) VALUES(?,?,?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, name=excluded.name",
                (uid, username, name, int(time.time())))
            await self.c.execute(
                "UPDATE owners SET username=? WHERE user_id=?",
                (username, uid)
            )
            await self.c.commit()

    async def get_setting(self, key: str, default: str = ""):
        row = await self._one("SELECT value FROM settings WHERE key=?", (key,))
        return row["value"] if row else default

    async def set_setting(self, key: str, value):
        async with self._lock:
            await self.c.execute(
                "INSERT INTO settings(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value))
            )
            await self.c.commit()

    async def get_ranks(self):
        raw = await self.get_setting("rank_config", "")
        try:
            items = json.loads(raw)
            ranks = [(str(x["name"]), str(x["kind"]), float(x["threshold"])) for x in items]
            if ranks and all(kind in ("order", "turn") and threshold > 0 for _, kind, threshold in ranks):
                return ranks
        except (ValueError, TypeError, KeyError):
            pass
        return list(RANKS)

    async def set_ranks(self, ranks):
        payload = [{"name": name, "kind": kind, "threshold": float(threshold)}
                   for name, kind, threshold in ranks]
        await self.set_setting("rank_config", json.dumps(payload, ensure_ascii=False))

    async def is_owner(self, user_id: int) -> bool:
        row = await self._one("SELECT 1 FROM owners WHERE user_id=?", (user_id,))
        return row is not None or user_id in cfg.admin_ids

    async def add_owner(self, user_id: int, username: str | None, added_by: int):
        async with self._lock:
            await self.c.execute(
                "INSERT OR IGNORE INTO owners(user_id,username,added_by,created_at) VALUES(?,?,?,?)",
                (user_id, username, added_by, int(time.time()))
            )
            await self.c.commit()
            return self.c.total_changes > 0

    async def remove_owner(self, user_id: int):
        if user_id in cfg.admin_ids:
            return False
        async with self._lock:
            cur = await self.c.execute("DELETE FROM owners WHERE user_id=?", (user_id,))
            await self.c.commit()
            return cur.rowcount > 0

    async def list_owners(self):
        return await self._all(
            "SELECT o.user_id, COALESCE(u.username,o.username) username, u.name "
            "FROM owners o LEFT JOIN users u ON u.user_id=o.user_id ORDER BY o.created_at,o.user_id"
        )

    async def get_user(self, uid: int):
        return await self._one("SELECT * FROM users WHERE user_id=?", (uid,))

    async def find_user(self, ref: str):
        ref = ref.lstrip("@")
        if ref.isdigit():
            return await self.get_user(int(ref))
        return await self._one("SELECT * FROM users WHERE lower(username)=lower(?)", (ref,))

    async def set_rank_override(self, uid: int, rank: str | None):
        async with self._lock:
            await self.c.execute("UPDATE users SET rank_override=? WHERE user_id=?", (rank, uid))
            await self.c.commit()

    async def touch_day(self, uid: int):
        async with self._lock:
            await self.c.execute("INSERT OR IGNORE INTO active_days VALUES(?,?)", (uid, day_str()))
            await self.c.commit()

    # ---- offers ----
    async def create_offer(self, chat_id, buyer_id, msg_id, positions, ttl_min) -> int:
        now = int(time.time())
        async with self._lock:
            cur = await self.c.execute(
                "INSERT INTO offers(chat_id,buyer_id,msg_id,positions,created_at,expires_at) VALUES(?,?,?,?,?,?)",
                (chat_id, buyer_id, msg_id, json.dumps(positions), now, now + ttl_min * 60))
            await self.c.commit()
            return cur.lastrowid

    async def create_offer_replacing(self, chat_id, buyer_id, msg_id, positions, ttl_min):
        """Atomically replace a buyer's active havs and create the new offer."""
        now = int(time.time())
        async with self._lock:
            try:
                await self.c.execute("BEGIN IMMEDIATE")
                # Сначала отделяем истёкшие позиции от действительно активных:
                # они не должны показываться как «заменённые» новым объявлением.
                await self.c.execute(
                    "UPDATE offers SET status='expired' "
                    "WHERE chat_id=? AND buyer_id=? AND status='open' AND expires_at<=?",
                    (chat_id, buyer_id, now))
                old = await self._all_raw(
                    "SELECT * FROM offers WHERE chat_id=? AND buyer_id=? "
                    "AND status='open' AND expires_at>?",
                    (chat_id, buyer_id, now))
                if old:
                    await self.c.execute(
                        "UPDATE offers SET status='cancelled' "
                        "WHERE chat_id=? AND buyer_id=? AND status='open' AND expires_at>?",
                        (chat_id, buyer_id, now))
                cur = await self.c.execute(
                    "INSERT INTO offers(chat_id,buyer_id,msg_id,positions,created_at,expires_at) "
                    "VALUES(?,?,?,?,?,?)",
                    (chat_id, buyer_id, msg_id, json.dumps(positions), now, now + ttl_min * 60))
                await self.c.commit()
                return cur.lastrowid, old
            except Exception:
                await self.c.rollback()
                raise

    async def set_offer_bot_msg(self, offer_id: int, bot_msg_id: int) -> bool:
        async with self._lock:
            cur = await self.c.execute(
                "UPDATE offers SET bot_msg_id=? WHERE id=? AND status='open'",
                (bot_msg_id, offer_id))
            await self.c.commit()
            return cur.rowcount == 1

    async def offer_by_msg(self, chat_id: int, msg_id: int):
        return await self._one(
            "SELECT * FROM offers WHERE chat_id=? AND (msg_id=? OR bot_msg_id=?) ORDER BY id DESC LIMIT 1",
            (chat_id, msg_id, msg_id))

    async def offer_by_id(self, oid: int):
        return await self._one("SELECT * FROM offers WHERE id=?", (oid,))

    async def set_offer_status(self, oid: int, status: str, only_open=True) -> bool:
        sql = "UPDATE offers SET status=? WHERE id=?" + (" AND status='open'" if only_open else "")
        async with self._lock:
            cur = await self.c.execute(sql, (status, oid))
            await self.c.commit()
            return cur.rowcount > 0

    async def supersede_offers(self, chat_id: int, buyer_id: int):
        """Новый «хав» покупателя отменяет его прежние активные — нет дублей."""
        async with self._lock:
            rows = await self._all_raw(
                "SELECT * FROM offers WHERE chat_id=? AND buyer_id=? AND status='open'",
                (chat_id, buyer_id))
            if rows:
                await self.c.execute(
                    "UPDATE offers SET status='cancelled' WHERE chat_id=? AND buyer_id=? AND status='open'",
                    (chat_id, buyer_id))
                await self.c.commit()
            return rows

    async def expire_due(self):
        now = int(time.time())
        async with self._lock:
            rows = await self._all_raw(
                "SELECT * FROM offers WHERE status='open' AND expires_at<=?", (now,))
            if rows:
                await self.c.execute(
                    "UPDATE offers SET status='expired' WHERE status='open' AND expires_at<=?", (now,))
                await self.c.commit()
            return rows

    # ---- orders ----
    async def close_order(self, offer, seller_id: int, amount: float) -> int | None:
        """Атомарно закрывает только ещё активную и не истёкшую позицию."""
        now = int(time.time())
        async with self._lock:
            try:
                await self.c.execute("BEGIN IMMEDIATE")
                cur = await self.c.execute(
                    "UPDATE offers SET status='closed' "
                    "WHERE id=? AND status='open' AND expires_at>?",
                    (offer["id"], now))
                if cur.rowcount != 1:
                    await self.c.rollback()
                    return None
                cur = await self.c.execute(
                    "INSERT INTO orders(chat_id,offer_id,buyer_id,seller_id,amount,closed_at) "
                    "VALUES(?,?,?,?,?,?)",
                    (offer["chat_id"], offer["id"], offer["buyer_id"], seller_id,
                     round(float(amount), 4), now))
                order_id = cur.lastrowid
                await self.c.commit()
                return order_id
            except Exception:
                await self.c.rollback()
                raise

    async def create_manual_order(
        self, chat_id: int, buyer_id: int, seller_id: int, amount: float,
        reply_msg_id: int | None = None
    ) -> int | None:
        """Создаёт один ручной ордер на исходное сообщение покупателя."""
        now = int(time.time())
        async with self._lock:
            try:
                await self.c.execute("BEGIN IMMEDIATE")
                cur = await self.c.execute(
                    "INSERT INTO orders(chat_id,offer_id,buyer_id,seller_id,amount,closed_at,reply_msg_id) "
                    "VALUES(?,NULL,?,?,?,?,?)",
                    (chat_id, buyer_id, seller_id, round(float(amount), 4), now, reply_msg_id))
                oid = cur.lastrowid
                await self.c.commit()
                return oid
            except aiosqlite.IntegrityError:
                await self.c.rollback()
                if reply_msg_id is not None:
                    return None
                raise
            except Exception:
                await self.c.rollback()
                raise

    async def get_order(self, oid: int):
        return await self._one("SELECT * FROM orders WHERE id=?", (oid,))

    async def cancel_order(self, oid: int) -> bool:
        async with self._lock:
            cur = await self.c.execute(
                "UPDATE orders SET status='cancelled' WHERE id=? AND status='ok'", (oid,))
            await self.c.commit()
            return cur.rowcount > 0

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
        m = await self._one("SELECT COALESCE(MAX(amount),0) m FROM orders WHERE buyer_id=? AND status='ok'", (uid,))
        return dict(b_orders=b["c"], b_sum=b["s"], b_max=m["m"], s_orders=s["c"], s_sum=s["s"], days=d["c"])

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

    async def open_offers(self, chat_id: int):
        """Активные «хав» в чате."""
        return await self._all(
            "SELECT o.*, u.name, u.username FROM offers o LEFT JOIN users u ON u.user_id=o.buyer_id "
            "WHERE o.chat_id=? AND o.status='open' AND o.expires_at>? ORDER BY o.id",
            (chat_id, int(time.time())))

    # ---- модерация ----
    async def log_mod(self, chat_id, target_id, admin_id, action, reason=None, minutes=None):
        async with self._lock:
            await self.c.execute(
                "INSERT INTO mod_actions(chat_id,target_id,admin_id,action,reason,minutes,ts) VALUES(?,?,?,?,?,?,?)",
                (chat_id, target_id, admin_id, action, reason, minutes, int(time.time())))
            await self.c.commit()

    async def mod_log(self, chat_id: int, limit=10):
        return await self._all(
            "SELECT m.*, t.name tname, t.username tuser, a.name aname FROM mod_actions m "
            "LEFT JOIN users t ON t.user_id=m.target_id LEFT JOIN users a ON a.user_id=m.admin_id "
            "WHERE m.chat_id=? ORDER BY m.id DESC LIMIT ?", (chat_id, limit))

    async def counts(self) -> dict:
        u = await self._one("SELECT COUNT(*) c FROM users")
        o = await self._one("SELECT COUNT(*) c FROM offers WHERE status='open'")
        return dict(users=u["c"], open_offers=o["c"])
