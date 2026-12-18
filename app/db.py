"""SQLite storage, schema initialization and settings helpers."""

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

from app.config import ensure_data_dir, get_db_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    id TEXT PRIMARY KEY,
    mode TEXT NOT NULL,
    white_name TEXT NOT NULL DEFAULT 'White',
    black_name TEXT NOT NULL DEFAULT 'Black',
    white_id TEXT,
    black_id TEXT,
    local_side TEXT,
    bot_color TEXT,
    bot_level INTEGER DEFAULT 1,
    start_fen TEXT NOT NULL,
    moves_uci TEXT NOT NULL DEFAULT '[]',
    moves_san TEXT NOT NULL DEFAULT '[]',
    clock_history TEXT NOT NULL DEFAULT '[]',
    pgn TEXT NOT NULL DEFAULT '',
    result TEXT,
    result_reason TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    time_control TEXT NOT NULL DEFAULT '{}',
    white_ms INTEGER,
    black_ms INTEGER,
    increment_ms INTEGER NOT NULL DEFAULT 0,
    last_move_at REAL,
    opening_id TEXT,
    opening_name TEXT,
    opening_eco TEXT,
    accuracy_white REAL,
    accuracy_black REAL,
    review TEXT,
    meta TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_games_created_at ON games(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_games_mode ON games(mode);

CREATE TABLE IF NOT EXISTS engine_cache (
    cache_key TEXT PRIMARY KEY,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS coach_cache (
    cache_key TEXT PRIMARY KEY,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS puzzle_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    rating REAL NOT NULL DEFAULT 1000,
    streak INTEGER NOT NULL DEFAULT 0,
    best_streak INTEGER NOT NULL DEFAULT 0,
    solved_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS puzzles_progress (
    puzzle_id TEXT PRIMARY KEY,
    solved INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    hints INTEGER NOT NULL DEFAULT 0,
    best_ms INTEGER,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS lessons_progress (
    lesson_id TEXT PRIMARY KEY,
    step INTEGER NOT NULL DEFAULT 0,
    completed INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS openings_progress (
    opening_id TEXT PRIMARY KEY,
    completed INTEGER NOT NULL DEFAULT 0,
    best_score INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS endgame_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    endgame_id TEXT NOT NULL,
    outcome TEXT NOT NULL,
    moves INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

DEFAULT_SETTINGS: dict[str, Any] = {
    "nickname": "Player",
    "language": "ru",
    "board_theme": "green",
    "sound": True,
    "coordinates": True,
    "legal_moves": True,
    "auto_promote": False,
    "animation_ms": 180,
    "engine_depth": 12,
    "engine_movetime_ms": 300,
    "stockfish_path": "",
    "show_live_eval": True,
    "deepseek_api_key": "",
    "commentary_enabled": True,
    "commentary_voice": True,
    "show_best_move_arrow": True,
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    ensure_data_dir()
    path = get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_db() -> None:
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        conn.execute(
            "INSERT OR IGNORE INTO puzzle_state (id, rating, streak, best_streak, solved_count, updated_at) "
            "VALUES (1, 1000, 0, 0, 0, ?)",
            (now_iso(),),
        )
        conn.commit()
    finally:
        conn.close()


def loads(value: str | None, default: Any) -> Any:
    if value is None or value == "":
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def get_setting(key: str, default: Any = None) -> Any:
    conn = connect()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        if row is None:
            return DEFAULT_SETTINGS.get(key, default)
        return loads(row["value"], DEFAULT_SETTINGS.get(key, default))
    finally:
        conn.close()


def get_settings() -> dict[str, Any]:
    result = dict(DEFAULT_SETTINGS)
    conn = connect()
    try:
        for row in conn.execute("SELECT key, value FROM settings"):
            result[row["key"]] = loads(row["value"], DEFAULT_SETTINGS.get(row["key"]))
    finally:
        conn.close()
    return result


def public_settings(settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """Settings safe to expose over HTTP: the API key itself is never returned."""
    result = dict(settings if settings is not None else get_settings())
    key = str(result.pop("deepseek_api_key", "") or "")
    result["deepseek_api_key_set"] = bool(key)
    return result


def update_settings(values: dict[str, Any]) -> dict[str, Any]:
    allowed = set(DEFAULT_SETTINGS)
    conn = connect()
    try:
        for key, value in values.items():
            if key in allowed:
                conn.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, dumps(value)),
                )
        conn.commit()
    finally:
        conn.close()
    return get_settings()


def reset_progress() -> None:
    conn = connect()
    try:
        conn.execute("DELETE FROM puzzles_progress")
        conn.execute("DELETE FROM lessons_progress")
        conn.execute("DELETE FROM openings_progress")
        conn.execute("DELETE FROM endgame_results")
        conn.execute(
            "UPDATE puzzle_state SET rating = 1000, streak = 0, best_streak = 0, solved_count = 0, updated_at = ? WHERE id = 1",
            (now_iso(),),
        )
        conn.commit()
    finally:
        conn.close()
