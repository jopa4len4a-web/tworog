import aiosqlite
from datetime import datetime, timezone
from config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT,
    full_name TEXT,
    status TEXT NOT NULL DEFAULT 'Buyer',
    balance REAL NOT NULL DEFAULT 0,
    orders_closed INTEGER NOT NULL DEFAULT 0,
    total_volume REAL NOT NULL DEFAULT 0,
    is_banned INTEGER NOT NULL DEFAULT 0,
    ban_until REAL,
    mute_until REAL
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    amount REAL NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'USD',
    status TEXT NOT NULL DEFAULT 'pending',
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    chat_id INTEGER,
    message_id INTEGER,
    FOREIGN KEY(user_id) REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS statuses (
    name TEXT PRIMARY KEY,
    min_orders INTEGER NOT NULL DEFAULT 0,
    description TEXT NOT NULL DEFAULT ''
);
"""

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(SCHEMA)
        defaults = {
            "chat_id": "0",
            "keywords": "хав,куплю",
            "welcome_text": "Добро пожаловать в Творожок."
        }
        for k, v in defaults.items():
            await db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
        for name, minimum, desc in [
            ("Buyer", 0, "Покупатель"),
            ("Seller", 0, "Продавец"),
            ("Big buyer", 10, "Крупный покупатель")
        ]:
            await db.execute(
                "INSERT OR IGNORE INTO statuses(name,min_orders,description) VALUES(?,?,?)",
                (name, minimum, desc)
            )
        await db.commit()

async def execute(query, params=()):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(query, params)
        await db.commit()
        return cur

async def get_user(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM users WHERE id=?", (user_id,))
        row = await cur.fetchone()
        return dict(row) if row else None

async def upsert_user(user_id, username=None, full_name=None):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO users(id,username,full_name) VALUES(?,?,?)
            ON CONFLICT(id) DO UPDATE SET username=excluded.username, full_name=excluded.full_name
        """, (user_id, username, full_name))
        await db.commit()

async def get_setting(key, default=""):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT value FROM settings WHERE key=?", (key,))
        row = await cur.fetchone()
        return row[0] if row else default

async def set_setting(key, value):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO settings(key,value) VALUES(?,?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
        """, (key, str(value)))
        await db.commit()

async def create_order(user_id, amount, currency, chat_id, message_id, expires_at):
    now = datetime.now(timezone.utc).timestamp()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
            INSERT INTO orders(user_id,amount,currency,status,created_at,expires_at,chat_id,message_id)
            VALUES(?,?,?,'pending',?,?,?,?)
        """, (user_id, amount, currency, now, expires_at, chat_id, message_id))
        await db.commit()
        return cur.lastrowid

async def close_latest_order(user_id, amount, currency="USD"):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("""
            SELECT id FROM orders WHERE user_id=? AND status='pending'
            ORDER BY created_at DESC LIMIT 1
        """, (user_id,))
        row = await cur.fetchone()
        if not row:
            return False
        await db.execute("""
            UPDATE orders SET status='closed', amount=?, currency=? WHERE id=?
        """, (amount, currency, row["id"]))
        await db.execute("""
            UPDATE users SET orders_closed=orders_closed+1,
                total_volume=total_volume+? WHERE id=?
        """, (amount, user_id))
        await db.commit()
        return True

async def expire_order(order_id):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM orders WHERE id=?", (order_id,))
        row = await cur.fetchone()
        if not row or row["status"] != "pending":
            return None
        await db.execute("UPDATE orders SET status='expired' WHERE id=?", (order_id,))
        await db.commit()
        return dict(row)

async def pending_orders():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM orders WHERE status='pending'")
        return [dict(x) for x in await cur.fetchall()]

async def list_users(query):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        q = f"%{query}%"
        cur = await db.execute("""
            SELECT * FROM users
            WHERE CAST(id AS TEXT) LIKE ? OR username LIKE ? OR full_name LIKE ?
            ORDER BY id DESC LIMIT 30
        """, (q, q, q))
        return [dict(x) for x in await cur.fetchall()]

async def update_user_field(user_id, field, value):
    allowed = {"status", "balance", "is_banned", "ban_until", "mute_until"}
    if field not in allowed:
        raise ValueError("Недопустимое поле")
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"UPDATE users SET {field}=? WHERE id=?", (value, user_id))
        await db.commit()

async def all_statuses():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM statuses ORDER BY min_orders,name")
        return [dict(x) for x in await cur.fetchall()]

async def save_status(name, min_orders, description=""):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO statuses(name,min_orders,description) VALUES(?,?,?)
            ON CONFLICT(name) DO UPDATE SET min_orders=excluded.min_orders,
            description=excluded.description
        """, (name, min_orders, description))
        await db.commit()
