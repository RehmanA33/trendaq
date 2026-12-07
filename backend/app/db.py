import sqlite3
import threading
import time
from typing import Any

import orjson

from .config import DATA_DIR

_conn = sqlite3.connect(DATA_DIR / "trendaq.db", check_same_thread=False, isolation_level=None)
_conn.row_factory = sqlite3.Row
_lock = threading.Lock()

with _lock:
    _conn.executescript(
        """
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=NORMAL;
        PRAGMA foreign_keys=ON;

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            created INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires INTEGER NOT NULL,
            created INTEGER NOT NULL
        );

        -- Exness accounts: login = Exness account id, server = gateway host,
        -- password_enc = encrypted JSON {api_key, secret}
        CREATE TABLE IF NOT EXISTS accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            login INTEGER NOT NULL,
            server TEXT NOT NULL,
            password_enc TEXT NOT NULL,
            label TEXT,
            slot TEXT NOT NULL,
            created INTEGER NOT NULL,
            UNIQUE(user_id, login, server)
        );

        CREATE TABLE IF NOT EXISTS user_settings (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            PRIMARY KEY (user_id, key)
        );

        -- short AI summaries so the next analysis knows what it said before
        CREATE TABLE IF NOT EXISTS ai_memory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL,
            tf TEXT NOT NULL,
            ts INTEGER NOT NULL,
            action TEXT,
            status TEXT,
            entry REAL,
            sl REAL,
            summary TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ai_memory_sym ON ai_memory(symbol, tf, ts);

        -- BUY / SELL signals given today (analysis/signals.py); the UI shows the latest one
        CREATE TABLE IF NOT EXISTS signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            skey TEXT NOT NULL,
            symbol TEXT NOT NULL,
            day TEXT NOT NULL,
            ts INTEGER NOT NULL,
            gen INTEGER NOT NULL,   -- generated_at of the AI answer that gave it
            side TEXT NOT NULL,
            kind TEXT NOT NULL,
            levels TEXT NOT NULL,
            reason TEXT,
            status TEXT NOT NULL,
            filled_ts INTEGER,
            closed_ts INTEGER
        );
        CREATE INDEX IF NOT EXISTS signals_key ON signals(skey, day, ts);
        """
    )


def query(sql: str, args: tuple = ()) -> list[dict]:
    with _lock:
        return [dict(r) for r in _conn.execute(sql, args).fetchall()]


def one(sql: str, args: tuple = ()) -> dict | None:
    rows = query(sql, args)
    return rows[0] if rows else None


def execute(sql: str, args: tuple = ()) -> int:
    with _lock:
        cur = _conn.execute(sql, args)
        return cur.lastrowid


def get_user_by_username(username: str) -> dict | None:
    return one("SELECT * FROM users WHERE username = ?", (username.strip(),))


def get_user_by_id(user_id: int) -> dict | None:
    return one("SELECT id, username, created FROM users WHERE id = ?", (user_id,))


def create_user(username: str, password_hash: str) -> int:
    return execute(
        "INSERT INTO users(username, password_hash, created) VALUES(?, ?, ?)",
        (username.strip(), password_hash, now()),
    )


DEFAULT_SETTINGS: dict[str, Any] = {
    "watchlist": ["XAUUSD", "BTCUSD", "EURUSD", "XAGUSD", "USOIL", "US30"],
    "analysis_tf": "M5",
    "target_usd": 5.0,  # take-profit the user wants, in account money at 0.01 lot
    # AI per user: own Groq / OpenRouter key (encrypted; no key = no AI), free / paid, chosen model (empty = best
    # free model picked automatically), whether a busy free model falls back to the next one, and the user's own
    # auto analysis of their watchlist (on their key).
    "ai_key": "",
    "ai_mode": "free",
    "ai_model": "",
    "ai_fallback": True,
    "ai_auto": False,
}


def get_settings(user_id: int | None = None) -> dict[str, Any]:
    out = dict(DEFAULT_SETTINGS)
    if user_id is None:
        return out
    for r in query("SELECT key, value FROM user_settings WHERE user_id = ?", (user_id,)):
        if r["key"] not in DEFAULT_SETTINGS:  # retired settings are ignored
            continue
        try:
            out[r["key"]] = orjson.loads(r["value"])
        except Exception:
            pass
    return out


def set_settings(user_id: int, values: dict[str, Any]) -> None:
    for k, v in values.items():
        if k in DEFAULT_SETTINGS:
            execute(
                """
                INSERT INTO user_settings(user_id, key, value)
                VALUES(?, ?, ?)
                ON CONFLICT(user_id, key) DO UPDATE SET value=excluded.value
                """,
                (user_id, k, orjson.dumps(v).decode()),
            )


def now() -> int:
    return int(time.time())
