from __future__ import annotations

import os
from typing import Any, Optional, Sequence

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    guild_id INTEGER NOT NULL,
    key      TEXT    NOT NULL,
    value    TEXT,
    PRIMARY KEY (guild_id, key)
);

CREATE TABLE IF NOT EXISTS sensitive_roles (
    guild_id INTEGER NOT NULL,
    role_id  INTEGER NOT NULL,
    PRIMARY KEY (guild_id, role_id)
);

CREATE TABLE IF NOT EXISTS levels (
    guild_id INTEGER NOT NULL,
    user_id  INTEGER NOT NULL,
    xp       INTEGER NOT NULL DEFAULT 0,
    messages INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_levels_xp ON levels (guild_id, xp DESC);

CREATE TABLE IF NOT EXISTS level_roles (
    guild_id INTEGER NOT NULL,
    level    INTEGER NOT NULL,
    role_id  INTEGER NOT NULL,
    PRIMARY KEY (guild_id, level)
);

CREATE TABLE IF NOT EXISTS tickets (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id   INTEGER NOT NULL,
    channel_id INTEGER,
    user_id    INTEGER NOT NULL,
    category   TEXT,
    status     TEXT NOT NULL DEFAULT 'open',
    claimed_by INTEGER,
    created_at REAL NOT NULL,
    closed_at  REAL
);
CREATE INDEX IF NOT EXISTS idx_tickets_channel ON tickets (channel_id);

CREATE TABLE IF NOT EXISTS applications (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    answers     TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending',
    message_id  INTEGER,
    reviewer_id INTEGER,
    reason      TEXT,
    created_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_apps_message ON applications (message_id);

CREATE TABLE IF NOT EXISTS giveaways (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id      INTEGER NOT NULL,
    channel_id    INTEGER NOT NULL,
    message_id    INTEGER NOT NULL DEFAULT 0,
    host_id       INTEGER NOT NULL,
    prize         TEXT NOT NULL,
    winners       INTEGER NOT NULL DEFAULT 1,
    end_time      INTEGER NOT NULL,
    ended         INTEGER NOT NULL DEFAULT 0,
    required_role INTEGER,
    winner_ids    TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_giveaways_message ON giveaways (message_id);

CREATE TABLE IF NOT EXISTS giveaway_entries (
    giveaway_id INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    PRIMARY KEY (giveaway_id, user_id)
);

CREATE TABLE IF NOT EXISTS warnings (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id   INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    mod_id     INTEGER NOT NULL,
    reason     TEXT,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_warnings_user ON warnings (guild_id, user_id);

CREATE TABLE IF NOT EXISTS economy (
    guild_id   INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    balance    INTEGER NOT NULL DEFAULT 0,
    last_daily REAL NOT NULL DEFAULT 0,
    last_work  REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS invite_joins (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id        INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    inviter_id      INTEGER,
    code            TEXT,
    source          TEXT NOT NULL DEFAULT 'invite',
    joined_at       REAL NOT NULL,
    account_created REAL NOT NULL,
    left_at         REAL,
    fake            INTEGER NOT NULL DEFAULT 0,
    fake_reason     TEXT
);
CREATE INDEX IF NOT EXISTS idx_invj_user ON invite_joins (guild_id, user_id);
CREATE INDEX IF NOT EXISTS idx_invj_inviter ON invite_joins (guild_id, inviter_id);

CREATE TABLE IF NOT EXISTS x_wallet (
    guild_id INTEGER NOT NULL,
    user_id  INTEGER NOT NULL,
    balance  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_xwallet_bal ON x_wallet (guild_id, balance DESC);

CREATE TABLE IF NOT EXISTS x_inventory (
    guild_id INTEGER NOT NULL,
    user_id  INTEGER NOT NULL,
    item     TEXT    NOT NULL,
    qty      INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, item)
);

CREATE TABLE IF NOT EXISTS x_products (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    name        TEXT NOT NULL,
    description TEXT,
    price       INTEGER NOT NULL,
    stock       INTEGER NOT NULL DEFAULT -1,
    active      INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_xprod_guild ON x_products (guild_id, active);

CREATE TABLE IF NOT EXISTS x_orders (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id     INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    product_id   INTEGER NOT NULL,
    product_name TEXT NOT NULL,
    price        INTEGER NOT NULL,
    status       TEXT NOT NULL DEFAULT 'pending',
    message_id   INTEGER,
    created_at   REAL NOT NULL,
    handled_by   INTEGER
);
"""


class Database:
    """غلاف بسيط حوالين SQLite (aiosqlite) مع كاش للإعدادات."""

    def __init__(self, path: str):
        self.path = path
        self.conn: Optional[aiosqlite.Connection] = None
        self._settings: dict[tuple[int, str], Optional[str]] = {}
        self._sensitive_roles: dict[int, set[int]] = {}

    # ------------------------------------------------------------------ core
    async def connect(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.conn = await aiosqlite.connect(self.path)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.execute("PRAGMA journal_mode=WAL")
        await self.conn.execute("PRAGMA foreign_keys=ON")
        await self.conn.executescript(SCHEMA)
        await self._migrate()
        await self.conn.commit()

    async def _migrate(self) -> None:
        """يضيف أعمدة جديدة لجدول التذاكر لو القاعدة قديمة."""
        assert self.conn is not None
        async with self.conn.execute("PRAGMA table_info(tickets)") as cur:
            existing = {row["name"] for row in await cur.fetchall()}
        for column, ddl in (
            ("subject", "TEXT"),
            ("close_reason", "TEXT"),
            ("closed_by", "INTEGER"),
            ("panel_message_id", "INTEGER"),
        ):
            if column not in existing:
                await self.conn.execute(f"ALTER TABLE tickets ADD COLUMN {column} {ddl}")

    async def close(self) -> None:
        if self.conn is not None:
            await self.conn.close()
            self.conn = None

    async def execute(self, query: str, params: Sequence[Any] = ()) -> int:
        """ينفذ استعلام ويرجع عدد الصفوف المتأثرة."""
        assert self.conn is not None
        async with self.conn.execute(query, params) as cur:
            rowcount = cur.rowcount
        await self.conn.commit()
        return rowcount

    async def insert(self, query: str, params: Sequence[Any] = ()) -> int:
        """ينفذ INSERT ويرجع ال id الجديد."""
        assert self.conn is not None
        async with self.conn.execute(query, params) as cur:
            last_id = cur.lastrowid
        await self.conn.commit()
        return int(last_id or 0)

    async def fetchone(self, query: str, params: Sequence[Any] = ()) -> Optional[aiosqlite.Row]:
        assert self.conn is not None
        async with self.conn.execute(query, params) as cur:
            return await cur.fetchone()

    async def fetchall(self, query: str, params: Sequence[Any] = ()) -> list[aiosqlite.Row]:
        assert self.conn is not None
        async with self.conn.execute(query, params) as cur:
            return list(await cur.fetchall())

    # -------------------------------------------------------------- settings
    async def get_setting(self, guild_id: int, key: str, default: Optional[str] = None) -> Optional[str]:
        k = (guild_id, key)
        if k not in self._settings:
            row = await self.fetchone(
                "SELECT value FROM settings WHERE guild_id=? AND key=?", (guild_id, key)
            )
            self._settings[k] = row["value"] if row else None
        value = self._settings[k]
        return value if value is not None else default

    async def get_int(self, guild_id: int, key: str) -> Optional[int]:
        value = await self.get_setting(guild_id, key)
        try:
            return int(value) if value is not None else None
        except ValueError:
            return None

    async def set_setting(self, guild_id: int, key: str, value: Any) -> None:
        if value is None:
            await self.execute("DELETE FROM settings WHERE guild_id=? AND key=?", (guild_id, key))
            self._settings[(guild_id, key)] = None
            return
        value = str(value)
        await self.execute(
            "INSERT INTO settings(guild_id, key, value) VALUES(?,?,?) "
            "ON CONFLICT(guild_id, key) DO UPDATE SET value=excluded.value",
            (guild_id, key, value),
        )
        self._settings[(guild_id, key)] = value

    # ------------------------------------------------------- sensitive roles
    async def get_sensitive_roles(self, guild_id: int) -> set[int]:
        if guild_id not in self._sensitive_roles:
            rows = await self.fetchall("SELECT role_id FROM sensitive_roles WHERE guild_id=?", (guild_id,))
            self._sensitive_roles[guild_id] = {int(r["role_id"]) for r in rows}
        return set(self._sensitive_roles[guild_id])

    async def add_sensitive_role(self, guild_id: int, role_id: int) -> bool:
        n = await self.execute(
            "INSERT OR IGNORE INTO sensitive_roles(guild_id, role_id) VALUES(?,?)", (guild_id, role_id)
        )
        self._sensitive_roles.pop(guild_id, None)
        return n > 0

    async def remove_sensitive_role(self, guild_id: int, role_id: int) -> bool:
        n = await self.execute(
            "DELETE FROM sensitive_roles WHERE guild_id=? AND role_id=?", (guild_id, role_id)
        )
        self._sensitive_roles.pop(guild_id, None)
        return n > 0

    async def clear_sensitive_roles(self, guild_id: int) -> int:
        n = await self.execute("DELETE FROM sensitive_roles WHERE guild_id=?", (guild_id,))
        self._sensitive_roles[guild_id] = set()
        return n

    # --------------------------------------------------------------- economy
    async def get_balance(self, guild_id: int, user_id: int) -> int:
        row = await self.fetchone(
            "SELECT balance FROM economy WHERE guild_id=? AND user_id=?", (guild_id, user_id)
        )
        return int(row["balance"]) if row else 0

    async def add_balance(self, guild_id: int, user_id: int, amount: int) -> int:
        """يضيف رصيد (قيمة موجبة أو صفر) ويرجع الرصيد الجديد."""
        await self.execute(
            "INSERT INTO economy(guild_id, user_id, balance) VALUES(?,?,?) "
            "ON CONFLICT(guild_id, user_id) DO UPDATE SET balance=balance+excluded.balance",
            (guild_id, user_id, max(0, amount)),
        )
        return await self.get_balance(guild_id, user_id)

    async def try_spend(self, guild_id: int, user_id: int, amount: int) -> bool:
        """يخصم المبلغ لو الرصيد يكفي (عملية ذرّية)."""
        rows = await self.execute(
            "UPDATE economy SET balance=balance-? WHERE guild_id=? AND user_id=? AND balance>=?",
            (amount, guild_id, user_id, amount),
        )
        return rows > 0


    # ------------------------------------------------------------ عملة X
    async def get_x(self, guild_id: int, user_id: int) -> int:
        row = await self.fetchone(
            "SELECT balance FROM x_wallet WHERE guild_id=? AND user_id=?", (guild_id, user_id)
        )
        return int(row["balance"]) if row else 0

    async def add_x(self, guild_id: int, user_id: int, amount: int) -> int:
        """يضيف X (قيمة موجبة أو صفر) ويرجع الرصيد الجديد."""
        await self.execute(
            "INSERT INTO x_wallet(guild_id, user_id, balance) VALUES(?,?,?) "
            "ON CONFLICT(guild_id, user_id) DO UPDATE SET balance=balance+excluded.balance",
            (guild_id, user_id, max(0, amount)),
        )
        return await self.get_x(guild_id, user_id)

    async def try_spend_x(self, guild_id: int, user_id: int, amount: int) -> bool:
        rows = await self.execute(
            "UPDATE x_wallet SET balance=balance-? WHERE guild_id=? AND user_id=? AND balance>=?",
            (amount, guild_id, user_id, amount),
        )
        return rows > 0

    async def add_item(self, guild_id: int, user_id: int, item: str, qty: int = 1) -> None:
        await self.execute(
            "INSERT INTO x_inventory(guild_id, user_id, item, qty) VALUES(?,?,?,?) "
            "ON CONFLICT(guild_id, user_id, item) DO UPDATE SET qty=qty+excluded.qty",
            (guild_id, user_id, item, qty),
        )

    async def use_item(self, guild_id: int, user_id: int, item: str) -> bool:
        """يستهلك قطعة واحدة (عملية ذرّية). يرجع False لو مفيش."""
        rows = await self.execute(
            "UPDATE x_inventory SET qty=qty-1 WHERE guild_id=? AND user_id=? AND item=? AND qty>=1",
            (guild_id, user_id, item),
        )
        return rows > 0

    async def get_inventory(self, guild_id: int, user_id: int) -> dict[str, int]:
        rows = await self.fetchall(
            "SELECT item, qty FROM x_inventory WHERE guild_id=? AND user_id=? AND qty>0",
            (guild_id, user_id),
        )
        return {r["item"]: int(r["qty"]) for r in rows}

    async def take_product_stock(self, guild_id: int, product_id: int) -> bool:
        """يخصم قطعة من مخزون المنتج (stock=-1 يعني غير محدود)."""
        rows = await self.execute(
            "UPDATE x_products SET stock=CASE WHEN stock=-1 THEN -1 ELSE stock-1 END "
            "WHERE id=? AND guild_id=? AND active=1 AND (stock=-1 OR stock>0)",
            (product_id, guild_id),
        )
        return rows > 0

    # ---------------------------------------------------------------- levels
    async def add_xp(self, guild_id: int, user_id: int, amount: int) -> int:
        """يضيف XP ويرجع إجمالي ال XP الجديد."""
        await self.execute(
            "INSERT INTO levels(guild_id, user_id, xp, messages) VALUES(?,?,?,1) "
            "ON CONFLICT(guild_id, user_id) DO UPDATE SET xp=xp+excluded.xp, messages=messages+1",
            (guild_id, user_id, amount),
        )
        row = await self.fetchone(
            "SELECT xp FROM levels WHERE guild_id=? AND user_id=?", (guild_id, user_id)
        )
        return int(row["xp"]) if row else amount