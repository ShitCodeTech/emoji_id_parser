from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime

import aiosqlite


@dataclass(slots=True)
class UserRow:
    user_id: int
    first_name: str
    username: str | None
    last_pack_link: str | None
    emoji_count: int
    last_seen: str


@dataclass(slots=True)
class EmojiEventRow:
    id: int
    user_id: int
    first_name: str
    username: str | None
    emoji_id: str
    emoji_symbol: str | None
    pack_link: str | None
    created_at: str


class Database:
    def __init__(self, path: str) -> None:
        self.path = path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        self._conn = await aiosqlite.connect(self.path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL;")
        await self._conn.execute("PRAGMA foreign_keys=ON;")
        await self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                first_name TEXT NOT NULL,
                username TEXT,
                last_pack_link TEXT,
                last_seen TEXT NOT NULL
            )
            """
        )
        await self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS emoji_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                emoji_id TEXT NOT NULL,
                emoji_symbol TEXT,
                pack_link TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
            )
            """
        )
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not connected")
        return self._conn

    async def save_event(
        self,
        *,
        user_id: int,
        first_name: str,
        username: str | None,
        emoji_id: str,
        emoji_symbol: str | None,
        pack_link: str | None,
    ) -> None:
        now = datetime.utcnow().isoformat(timespec="seconds")
        await self.conn.execute(
            """
            INSERT INTO users(user_id, first_name, username, last_pack_link, last_seen)
            VALUES(?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                first_name=excluded.first_name,
                username=excluded.username,
                last_pack_link=COALESCE(excluded.last_pack_link, users.last_pack_link),
                last_seen=excluded.last_seen
            """,
            (user_id, first_name, username, pack_link, now),
        )
        await self.conn.execute(
            """
            INSERT INTO emoji_events(user_id, emoji_id, emoji_symbol, pack_link, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, emoji_id, emoji_symbol, pack_link, now),
        )
        await self.conn.commit()

    async def get_users(self, *, limit: int, offset: int) -> list[UserRow]:
        cursor = await self.conn.execute(
            """
            SELECT
                u.user_id,
                u.first_name,
                u.username,
                u.last_pack_link,
                u.last_seen,
                COUNT(e.id) AS emoji_count
            FROM users u
            LEFT JOIN emoji_events e ON e.user_id = u.user_id
            GROUP BY u.user_id
            ORDER BY u.last_seen DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        )
        rows = await cursor.fetchall()
        await cursor.close()
        return [
            UserRow(
                user_id=row["user_id"],
                first_name=row["first_name"],
                username=row["username"],
                last_pack_link=row["last_pack_link"],
                emoji_count=row["emoji_count"],
                last_seen=row["last_seen"],
            )
            for row in rows
        ]

    async def get_events(self, *, limit: int, offset: int) -> list[EmojiEventRow]:
        cursor = await self.conn.execute(
            """
            SELECT
                e.id,
                e.user_id,
                u.first_name,
                u.username,
                e.emoji_id,
                e.emoji_symbol,
                e.pack_link,
                e.created_at
            FROM emoji_events e
            JOIN users u ON u.user_id = e.user_id
            ORDER BY e.id DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        )
        rows = await cursor.fetchall()
        await cursor.close()
        return [
            EmojiEventRow(
                id=row["id"],
                user_id=row["user_id"],
                first_name=row["first_name"],
                username=row["username"],
                emoji_id=row["emoji_id"],
                emoji_symbol=row["emoji_symbol"],
                pack_link=row["pack_link"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    async def users_count(self) -> int:
        cursor = await self.conn.execute("SELECT COUNT(*) FROM users")
        row = await cursor.fetchone()
        await cursor.close()
        return int(row[0]) if row else 0

    async def events_count(self) -> int:
        cursor = await self.conn.execute("SELECT COUNT(*) FROM emoji_events")
        row = await cursor.fetchone()
        await cursor.close()
        return int(row[0]) if row else 0
