"""Order history and persistent user preferences (SQLite)."""

import json
import os
import re
import sqlite3

DB_PATH = os.path.join(os.path.dirname(__file__), "store.db")
DEFAULT_USER_ID = "default"


def _connect() -> sqlite3.Connection:
    return sqlite3.connect(DB_PATH)


def ensure_memory_schema() -> None:
    """Create user_preferences table if missing (safe for existing databases)."""
    conn = _connect()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_preferences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL DEFAULT 'default',
            preference_type TEXT NOT NULL,
            preference_value TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE(user_id, preference_type)
        )
    """)
    conn.commit()
    conn.close()


def get_order_history(limit: int = 50) -> list[dict]:
    conn = _connect()
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT id, product_id, product_name, price, ordered_at
        FROM orders
        ORDER BY ordered_at DESC, id DESC
        LIMIT ?
        """,
        (limit,),
    )
    rows = cursor.fetchall()
    conn.close()
    return [
        {
            "order_id": row[0],
            "product_id": row[1],
            "product_name": row[2],
            "price": row[3],
            "ordered_at": row[4],
        }
        for row in rows
    ]


def get_user_preferences(user_id: str = DEFAULT_USER_ID) -> dict[str, str]:
    ensure_memory_schema()
    conn = _connect()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT preference_type, preference_value FROM user_preferences WHERE user_id = ?",
        (user_id,),
    )
    rows = cursor.fetchall()
    conn.close()
    return {row[0]: row[1] for row in rows}


def set_user_preference(
    preference_type: str,
    preference_value: str,
    user_id: str = DEFAULT_USER_ID,
) -> None:
    ensure_memory_schema()
    conn = _connect()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO user_preferences (user_id, preference_type, preference_value, updated_at)
        VALUES (?, ?, ?, datetime('now'))
        ON CONFLICT(user_id, preference_type) DO UPDATE SET
            preference_value = excluded.preference_value,
            updated_at = excluded.updated_at
        """,
        (user_id, preference_type, preference_value),
    )
    conn.commit()
    conn.close()


def format_preferences_for_prompt(prefs: dict[str, str]) -> str:
    if not prefs:
        return ""
    lines = ["Saved user preferences (apply automatically unless the user overrides for this request):"]
    for key, value in prefs.items():
        lines.append(f"- {key}: {value}")
    return "\n".join(lines)


def parse_preferences_for_search(prefs: dict[str, str]) -> dict:
    """Map stored preferences to search_products-style filters."""
    out: dict = {}
    if prefs.get("prefer_organic", "").lower() in ("true", "1", "yes"):
        out["is_organic"] = True
    if prefs.get("max_price"):
        try:
            out["max_price"] = float(prefs["max_price"])
        except ValueError:
            pass
    return out


def preferences_summary_json(user_id: str = DEFAULT_USER_ID) -> str:
    return json.dumps(get_user_preferences(user_id))


_ORGANIC_TRUE = re.compile(
    r"\b(organic only|only organic|always organic|prefer organic|organic products only)\b",
    re.IGNORECASE,
)
_ORGANIC_FALSE = re.compile(
    r"\b(no organic|not organic|avoid organic|non[- ]organic only)\b",
    re.IGNORECASE,
)
_MAX_PRICE = re.compile(
    r"(?:under|below|less than|max(?:imum)?|never over|nothing over|cap(?:ped)? at|up to)\s*\$?\s*(\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_OVER_PRICE = re.compile(
    r"(?:over|above|more than|at least)\s*\$?\s*(\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)


def apply_preferences_from_message(message: str, user_id: str = DEFAULT_USER_ID) -> list[str]:
    """
    Parse natural-language preference statements and persist them.
    Returns human-readable labels for what was saved (empty if nothing detected).
    """
    text = (message or "").strip()
    if not text:
        return []

    saved: list[str] = []

    if _ORGANIC_TRUE.search(text):
        set_user_preference("prefer_organic", "true", user_id=user_id)
        saved.append("organic products only")
    elif _ORGANIC_FALSE.search(text):
        set_user_preference("prefer_organic", "false", user_id=user_id)
        saved.append("non-organic preference")

    max_match = _MAX_PRICE.search(text)
    if max_match:
        amount = max_match.group(1)
        set_user_preference("max_price", amount, user_id=user_id)
        saved.append(f"maximum price ${amount}")

    over_match = _OVER_PRICE.search(text)
    if over_match and not max_match:
        amount = over_match.group(1)
        set_user_preference("min_price", amount, user_id=user_id)
        saved.append(f"minimum price ${amount}")

    return saved


def format_saved_preferences_confirmation(saved_labels: list[str]) -> str:
    if not saved_labels:
        return ""
    joined = "; ".join(saved_labels)
    return f"I've saved your preferences: {joined}. I'll apply these automatically when you search."


def preference_update_context(saved_labels: list[str]) -> str:
    if not saved_labels:
        return ""
    joined = "; ".join(saved_labels)
    return (
        f"[Preference update — already saved to database: {joined}. "
        "Confirm briefly to the user. Do NOT call get_order_history. "
        "Do NOT list products unless the user asks to shop.]"
    )
