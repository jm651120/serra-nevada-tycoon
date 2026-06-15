"""Game save/load persistence (Phase 7).

Snapshots the full engine state (NumPy ECS arrays, RNG state, economy, owned
zones) as JSON into a SQLite table. Stored in the same DB file as the weather
gold tables; `ingest --reset` only clears the weather_* tables, so saves survive.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from pipeline.config import DEFAULT_DB
from pipeline.db import connect

_SCHEMA = """
CREATE TABLE IF NOT EXISTS game_saves (
    name     TEXT PRIMARY KEY,
    saved_at TEXT NOT NULL,
    payload  TEXT NOT NULL
);
"""


def init_saves_schema(conn) -> None:
    conn.executescript(_SCHEMA)
    conn.commit()


def save_game(name: str, payload: dict, db_path=DEFAULT_DB) -> str:
    conn = connect(db_path)
    try:
        init_saves_schema(conn)
        saved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        conn.execute(
            """INSERT INTO game_saves (name, saved_at, payload) VALUES (?, ?, ?)
               ON CONFLICT(name) DO UPDATE SET saved_at = excluded.saved_at, payload = excluded.payload""",
            (name, saved_at, json.dumps(payload)),
        )
        conn.commit()
        return saved_at
    finally:
        conn.close()


def load_game(name: str, db_path=DEFAULT_DB) -> dict | None:
    conn = connect(db_path)
    try:
        init_saves_schema(conn)
        row = conn.execute("SELECT payload FROM game_saves WHERE name = ?", (name,)).fetchone()
        return json.loads(row["payload"]) if row else None
    finally:
        conn.close()


def list_saves(db_path=DEFAULT_DB) -> list[dict]:
    conn = connect(db_path)
    try:
        init_saves_schema(conn)
        rows = conn.execute("SELECT name, saved_at FROM game_saves ORDER BY saved_at DESC").fetchall()
        return [{"name": r["name"], "saved_at": r["saved_at"]} for r in rows]
    finally:
        conn.close()
