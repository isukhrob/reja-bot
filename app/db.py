"""SQLite ma'lumotlar bazasi qatlami.

Barcha vaqtlar bazada UTC epoch (soniya, int) ko'rinishida saqlanadi.
Foydalanuvchiga ko'rsatishda uning vaqt mintaqasiga o'giriladi.
"""
import json
import os
import sqlite3
import threading
import time
from typing import Any, Optional

from . import config

_lock = threading.RLock()
_conn: Optional[sqlite3.Connection] = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    tg_id           INTEGER PRIMARY KEY,
    tz              TEXT    NOT NULL,
    morning_hour    INTEGER NOT NULL DEFAULT 7,
    morning_minute  INTEGER NOT NULL DEFAULT 0,
    last_morning    TEXT    DEFAULT '',      -- oxirgi xulosa yuborilgan sana (YYYY-MM-DD)
    last_materialized TEXT  DEFAULT '',      -- takroriy ishlar oxirgi yaratilgan sana
    last_evening    TEXT    DEFAULT '',      -- kechqurungi tekshiruv oxirgi sanasi
    created_at      INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id        INTEGER NOT NULL,
    title        TEXT    NOT NULL,
    location     TEXT    DEFAULT '',
    start_ts     INTEGER NOT NULL,           -- UTC epoch
    duration_min INTEGER NOT NULL,
    status       TEXT    NOT NULL DEFAULT 'active',  -- active | done | cancelled
    origin       TEXT    DEFAULT 'manual',   -- manual | recurring
    recurrence_id INTEGER DEFAULT NULL,
    travel_min   INTEGER NOT NULL DEFAULT 0, -- joyga borish uchun ketadigan vaqt
    note         TEXT    DEFAULT '',
    created_at   INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_user_start ON events(tg_id, start_ts);

CREATE TABLE IF NOT EXISTS reminders (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id  INTEGER NOT NULL,
    tg_id     INTEGER NOT NULL,
    offset_min INTEGER NOT NULL,
    kind      TEXT    NOT NULL DEFAULT 'before',  -- before | departure
    fire_ts   INTEGER NOT NULL,
    sent      INTEGER NOT NULL DEFAULT 0,
    UNIQUE(event_id, offset_min, kind)
);
CREATE INDEX IF NOT EXISTS idx_reminders_fire ON reminders(sent, fire_ts);

CREATE TABLE IF NOT EXISTS recurrences (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id        INTEGER NOT NULL,
    title        TEXT    NOT NULL,
    location     TEXT    DEFAULT '',
    time_hhmm    TEXT    NOT NULL,           -- "09:30"
    duration_min INTEGER NOT NULL,
    rule         TEXT    NOT NULL,           -- daily | weekly
    weekdays     TEXT    DEFAULT '',         -- weekly uchun: "0,2,4" (0=dushanba)
    active       INTEGER NOT NULL DEFAULT 1,
    created_at   INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS places (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id      INTEGER NOT NULL,
    name       TEXT    NOT NULL,
    travel_min INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    UNIQUE(tg_id, name)
);

CREATE TABLE IF NOT EXISTS pending (
    tg_id      INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL,                -- ask_duration | conflict | shift
    payload    TEXT NOT NULL,                -- JSON
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS history (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id      INTEGER NOT NULL,
    role       TEXT NOT NULL,                -- user | bot
    text       TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_history_user ON history(tg_id, id);
"""


def connect() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        directory = os.path.dirname(os.path.abspath(config.DB_PATH))
        if directory:
            os.makedirs(directory, exist_ok=True)
        _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.executescript(SCHEMA)
        _migrate(_conn)
        _conn.commit()
    return _conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Eski bazalarga yangi ustunlarni qo'shadi (ma'lumot yo'qolmaydi)."""
    additions = {
        "events": [("travel_min", "INTEGER NOT NULL DEFAULT 0")],
        "users": [("last_evening", "TEXT DEFAULT ''")],
        "reminders": [("kind", "TEXT NOT NULL DEFAULT 'before'")],
    }
    for table, cols in additions.items():
        try:
            existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        except sqlite3.Error:
            continue
        for name, ddl in cols:
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


def q(sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    with _lock:
        cur = connect().execute(sql, params)
        return cur.fetchall()


def q1(sql: str, params: tuple = ()) -> Optional[sqlite3.Row]:
    rows = q(sql, params)
    return rows[0] if rows else None


def x(sql: str, params: tuple = ()) -> int:
    with _lock:
        conn = connect()
        cur = conn.execute(sql, params)
        conn.commit()
        return cur.lastrowid


# ---------------------------------------------------------------- users

def ensure_user(tg_id: int) -> sqlite3.Row:
    row = q1("SELECT * FROM users WHERE tg_id=?", (tg_id,))
    if row is None:
        x(
            "INSERT INTO users(tg_id, tz, morning_hour, morning_minute, created_at)"
            " VALUES(?,?,?,?,?)",
            (tg_id, config.DEFAULT_TZ, config.MORNING_HOUR, config.MORNING_MINUTE, int(time.time())),
        )
        row = q1("SELECT * FROM users WHERE tg_id=?", (tg_id,))
    return row


def set_user_field(tg_id: int, field: str, value: Any) -> None:
    allowed = {"tz", "morning_hour", "morning_minute", "last_morning",
               "last_materialized", "last_evening"}
    if field not in allowed:
        raise ValueError(f"noma'lum maydon: {field}")
    x(f"UPDATE users SET {field}=? WHERE tg_id=?", (value, tg_id))


def all_users() -> list[sqlite3.Row]:
    return q("SELECT * FROM users")


# --------------------------------------------------------------- events

def add_event(tg_id: int, title: str, start_ts: int, duration_min: int,
              location: str = "", origin: str = "manual",
              recurrence_id: Optional[int] = None, note: str = "",
              travel_min: int = 0) -> int:
    return x(
        "INSERT INTO events(tg_id, title, location, start_ts, duration_min, status,"
        " origin, recurrence_id, travel_min, note, created_at)"
        " VALUES(?,?,?,?,?, 'active', ?,?,?,?,?)",
        (tg_id, title, location, start_ts, duration_min, origin, recurrence_id,
         travel_min, note, int(time.time())),
    )


def get_event(event_id: int) -> Optional[sqlite3.Row]:
    return q1("SELECT * FROM events WHERE id=?", (event_id,))


def update_event(event_id: int, **fields: Any) -> None:
    allowed = {"title", "location", "start_ts", "duration_min", "status", "note",
               "travel_min"}
    sets, vals = [], []
    for k, v in fields.items():
        if k not in allowed:
            raise ValueError(f"noma'lum maydon: {k}")
        sets.append(f"{k}=?")
        vals.append(v)
    if not sets:
        return
    vals.append(event_id)
    x(f"UPDATE events SET {', '.join(sets)} WHERE id=?", tuple(vals))


def events_between(tg_id: int, start_ts: int, end_ts: int,
                   statuses: tuple = ("active",)) -> list[sqlite3.Row]:
    marks = ",".join("?" for _ in statuses)
    return q(
        f"SELECT * FROM events WHERE tg_id=? AND start_ts>=? AND start_ts<? "
        f"AND status IN ({marks}) ORDER BY start_ts",
        (tg_id, start_ts, end_ts, *statuses),
    )


def active_events_after(tg_id: int, ts: int) -> list[sqlite3.Row]:
    return q(
        "SELECT * FROM events WHERE tg_id=? AND start_ts>=? AND status='active'"
        " ORDER BY start_ts",
        (tg_id, ts),
    )


def upcoming_events(tg_id: int, limit: int = 30) -> list[sqlite3.Row]:
    return q(
        "SELECT * FROM events WHERE tg_id=? AND status='active' AND start_ts>=?"
        " ORDER BY start_ts LIMIT ?",
        (tg_id, int(time.time()) - 3600, limit),
    )


def search_events(tg_id: int, ts_from: int, ts_to: int) -> list[sqlite3.Row]:
    """Qidiruv uchun keng oyna (bekor qilinganlarni ham qaytaradi)."""
    return q(
        "SELECT * FROM events WHERE tg_id=? AND start_ts>=? AND start_ts<?"
        " ORDER BY start_ts",
        (tg_id, ts_from, ts_to),
    )


# ------------------------------------------------------------ reminders

def rebuild_reminders(event_id: int) -> None:
    """Hodisa uchun eslatmalarni qaytadan yaratadi (vaqt o'zgarganda)."""
    ev = get_event(event_id)
    x("DELETE FROM reminders WHERE event_id=?", (event_id,))
    if ev is None or ev["status"] != "active":
        return
    now = int(time.time())
    points = [(off, "before") for off in config.REMINDER_OFFSETS]
    travel = ev["travel_min"] or 0
    if travel > 0:
        # Uydan chiqish vaqti eslatmasi
        points.append((travel, "departure"))
    for off, kind in points:
        fire = ev["start_ts"] - off * 60
        # O'tib ketgan eslatmani "yuborilgan" deb belgilaymiz — eskisi kelmasin.
        sent = 1 if fire <= now else 0
        x(
            "INSERT OR REPLACE INTO reminders(event_id, tg_id, offset_min, kind, fire_ts, sent)"
            " VALUES(?,?,?,?,?,?)",
            (event_id, ev["tg_id"], off, kind, fire, sent),
        )


def due_reminders(now_ts: int) -> list[sqlite3.Row]:
    return q(
        "SELECT r.*, e.title, e.location, e.start_ts, e.duration_min, e.status,"
        " e.travel_min"
        " FROM reminders r JOIN events e ON e.id = r.event_id"
        " WHERE r.sent=0 AND r.fire_ts<=? AND e.status='active' ORDER BY r.fire_ts",
        (now_ts,),
    )


def mark_reminder_sent(rem_id: int) -> None:
    x("UPDATE reminders SET sent=1 WHERE id=?", (rem_id,))


def drop_stale_reminders(now_ts: int) -> None:
    """Bekor qilingan / bajarilgan hodisalar eslatmalarini o'chiradi."""
    x(
        "DELETE FROM reminders WHERE event_id IN"
        " (SELECT id FROM events WHERE status != 'active')"
    )
    # Juda eskirib ketganlarini ham (masalan bot o'chib turgan payt)
    x("UPDATE reminders SET sent=1 WHERE sent=0 AND fire_ts < ?", (now_ts - 1800,))


# ---------------------------------------------------------- recurrences

def add_recurrence(tg_id: int, title: str, time_hhmm: str, duration_min: int,
                   rule: str, weekdays: str = "", location: str = "") -> int:
    return x(
        "INSERT INTO recurrences(tg_id, title, location, time_hhmm, duration_min,"
        " rule, weekdays, active, created_at) VALUES(?,?,?,?,?,?,?,1,?)",
        (tg_id, title, location, time_hhmm, duration_min, rule, weekdays, int(time.time())),
    )


def active_recurrences(tg_id: int) -> list[sqlite3.Row]:
    return q("SELECT * FROM recurrences WHERE tg_id=? AND active=1 ORDER BY time_hhmm", (tg_id,))


def deactivate_recurrence(rec_id: int) -> None:
    x("UPDATE recurrences SET active=0 WHERE id=?", (rec_id,))


def recurrence_event_exists(rec_id: int, day_start: int, day_end: int) -> bool:
    row = q1(
        "SELECT id FROM events WHERE recurrence_id=? AND start_ts>=? AND start_ts<?",
        (rec_id, day_start, day_end),
    )
    return row is not None


def unfinished_today(tg_id: int, day_start: int, now_ts: int) -> list[sqlite3.Row]:
    """Bugun tugagan, lekin bajarildi/bekor deb belgilanmagan ishlar."""
    return q(
        "SELECT * FROM events WHERE tg_id=? AND status='active' AND start_ts>=?"
        " AND (start_ts + duration_min*60) <= ? ORDER BY start_ts",
        (tg_id, day_start, now_ts),
    )


# --------------------------------------------------------------- places

def set_place(tg_id: int, name: str, travel_min: int) -> None:
    x(
        "INSERT INTO places(tg_id, name, travel_min, created_at) VALUES(?,?,?,?)"
        " ON CONFLICT(tg_id, name) DO UPDATE SET travel_min=excluded.travel_min",
        (tg_id, name.strip().lower(), travel_min, int(time.time())),
    )


def all_places(tg_id: int) -> list[sqlite3.Row]:
    return q("SELECT * FROM places WHERE tg_id=? ORDER BY name", (tg_id,))


def delete_place(place_id: int) -> None:
    x("DELETE FROM places WHERE id=?", (place_id,))


# -------------------------------------------------------------- pending

def set_pending(tg_id: int, kind: str, payload: dict) -> None:
    x(
        "INSERT OR REPLACE INTO pending(tg_id, kind, payload, created_at) VALUES(?,?,?,?)",
        (tg_id, kind, json.dumps(payload, ensure_ascii=False), int(time.time())),
    )


def get_pending(tg_id: int) -> Optional[dict]:
    row = q1("SELECT * FROM pending WHERE tg_id=?", (tg_id,))
    if not row:
        return None
    return {"kind": row["kind"], "payload": json.loads(row["payload"]), "created_at": row["created_at"]}


def clear_pending(tg_id: int) -> None:
    x("DELETE FROM pending WHERE tg_id=?", (tg_id,))


# -------------------------------------------------------------- history

def add_history(tg_id: int, role: str, text: str) -> None:
    x("INSERT INTO history(tg_id, role, text, created_at) VALUES(?,?,?,?)",
      (tg_id, role, text[:2000], int(time.time())))
    # Faqat oxirgi 40 tasini saqlaymiz
    x(
        "DELETE FROM history WHERE tg_id=? AND id NOT IN"
        " (SELECT id FROM history WHERE tg_id=? ORDER BY id DESC LIMIT 40)",
        (tg_id, tg_id),
    )


def recent_history(tg_id: int, limit: int = 8) -> list[sqlite3.Row]:
    rows = q("SELECT * FROM history WHERE tg_id=? ORDER BY id DESC LIMIT ?", (tg_id, limit))
    return list(reversed(rows))
