from __future__ import annotations

import json
import sqlite3


def audit(conn: sqlite3.Connection, action: str, entity: str, entity_id: str | int | None = None,
          user_id: int | None = None, detail: dict | None = None) -> None:
    conn.execute(
        "INSERT INTO audit_log(user_id, action, entity, entity_id, detail_json) VALUES (?,?,?,?,?)",
        (user_id, action, entity, None if entity_id is None else str(entity_id),
         json.dumps(detail, default=str) if detail else None))


def get_or_create_user(conn: sqlite3.Connection, username: str) -> int:
    """Atomic: two simultaneous first requests for the same new user must not collide."""
    conn.execute("INSERT OR IGNORE INTO app_user(username, display_name) VALUES (?, ?)", (username, username))
    return int(conn.execute("SELECT id FROM app_user WHERE username = ?", (username,)).fetchone()["id"])
