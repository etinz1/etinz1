"""SQLite persistence (stdlib sqlite3). Database file: data/tracker.db"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager

from .config import (CHECKLIST_ITEMS, DEFAULT_CONNECTIONS, DEFAULT_COSTS,
                     DEFAULT_SETTINGS, trading_days)

DB_PATH = os.environ.get(
    "TRACKER_DB", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "tracker.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS days (
    date TEXT PRIMARY KEY, planned REAL NOT NULL, actual REAL, notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS costs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, category TEXT, description TEXT,
    qty REAL NOT NULL DEFAULT 1, unit_cost REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS connections (
    slot INTEGER PRIMARY KEY, label TEXT, accounts INTEGER, copy_group TEXT, role TEXT);
CREATE TABLE IF NOT EXISTS checklist (
    date TEXT, item TEXT, checked INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (date, item));
"""


@contextmanager
def conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init_db() -> None:
    with conn() as c:
        c.executescript(SCHEMA)
        for k, v in DEFAULT_SETTINGS.items():
            c.execute("INSERT OR IGNORE INTO settings VALUES (?, ?)", (k, json.dumps(v)))
        planned = DEFAULT_SETTINGS["planned_net_per_acct"]
        for d in trading_days():
            c.execute("INSERT OR IGNORE INTO days (date, planned) VALUES (?, ?)", (d.isoformat(), planned))
        if not c.execute("SELECT 1 FROM costs LIMIT 1").fetchone():
            c.executemany("INSERT INTO costs (date, category, description, qty, unit_cost) VALUES (?,?,?,?,?)",
                          DEFAULT_COSTS)
        if not c.execute("SELECT 1 FROM connections LIMIT 1").fetchone():
            c.executemany("INSERT INTO connections VALUES (?,?,?,?,?)", DEFAULT_CONNECTIONS)


def get_settings() -> dict:
    with conn() as c:
        s = {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT * FROM settings")}
    return {**DEFAULT_SETTINGS, **s}


def update_settings(values: dict) -> None:
    with conn() as c:
        for k, v in values.items():
            if k not in DEFAULT_SETTINGS:
                continue
            default = DEFAULT_SETTINGS[k]
            v = int(v) if isinstance(default, int) else float(v)
            c.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (k, json.dumps(v)))


def get_days() -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM days ORDER BY date")]


def update_day(date: str, fields: dict) -> None:
    sets, vals = [], []
    for k in ("planned", "actual", "notes"):
        if k in fields:
            v = fields[k]
            if k in ("planned", "actual"):
                v = None if v in (None, "") else float(v)
                if k == "planned" and v is None:
                    v = 0.0
            sets.append(f"{k} = ?")
            vals.append(v)
    if not sets:
        return
    with conn() as c:
        c.execute(f"UPDATE days SET {', '.join(sets)} WHERE date = ?", (*vals, date))


def set_all_planned(value: float) -> None:
    with conn() as c:
        c.execute("UPDATE days SET planned = ?", (float(value),))


def clear_actuals() -> None:
    with conn() as c:
        c.execute("UPDATE days SET actual = NULL")


def get_costs() -> list[dict]:
    with conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM costs ORDER BY date, id")]
    for r in rows:
        r["total"] = r["qty"] * r["unit_cost"]
    return rows


def add_cost(f: dict) -> None:
    with conn() as c:
        c.execute("INSERT INTO costs (date, category, description, qty, unit_cost) VALUES (?,?,?,?,?)",
                  (f.get("date", ""), f.get("category", "Other"), f.get("description", ""),
                   float(f.get("qty", 1) or 1), float(f.get("unit_cost", 0) or 0)))


def update_cost(cid: int, f: dict) -> None:
    allowed = {"date", "category", "description", "qty", "unit_cost"}
    items = [(k, v) for k, v in f.items() if k in allowed]
    if not items:
        return
    with conn() as c:
        c.execute(f"UPDATE costs SET {', '.join(k + ' = ?' for k, _ in items)} WHERE id = ?",
                  (*[float(v) if k in ("qty", "unit_cost") else v for k, v in items], cid))


def delete_cost(cid: int) -> None:
    with conn() as c:
        c.execute("DELETE FROM costs WHERE id = ?", (cid,))


def get_connections() -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM connections ORDER BY slot")]


def update_connection(slot: int, f: dict) -> None:
    allowed = {"label", "accounts", "copy_group", "role"}
    items = [(k, v) for k, v in f.items() if k in allowed]
    if not items:
        return
    with conn() as c:
        c.execute(f"UPDATE connections SET {', '.join(k + ' = ?' for k, _ in items)} WHERE slot = ?",
                  (*[int(v) if k == "accounts" else v for k, v in items], slot))


def get_checklist() -> dict:
    with conn() as c:
        out: dict = {}
        for r in c.execute("SELECT * FROM checklist"):
            out.setdefault(r["date"], {})[r["item"]] = bool(r["checked"])
    return out


def set_check(date: str, item: str, checked: bool) -> None:
    if item not in dict(CHECKLIST_ITEMS):
        raise ValueError("unknown checklist item")
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO checklist VALUES (?, ?, ?)", (date, item, int(bool(checked))))
