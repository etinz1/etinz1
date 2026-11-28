"""SQLite persistence (stdlib sqlite3). Database file: data/tracker.db"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager

from .config import (CHECKLIST_ITEMS, DEFAULT_ACCOUNTS, DEFAULT_CONNECTIONS, DEFAULT_EXPENSES,
                     DEFAULT_PAYOUTS, DEFAULT_SETTINGS, trading_days)

DB_PATH = os.environ.get(
    "TRACKER_DB", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "tracker.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS days (
    date TEXT PRIMARY KEY, planned REAL, planned_override REAL, actual REAL, notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL, firm TEXT, program TEXT,
    group_name TEXT, size REAL, start_phase TEXT DEFAULT 'eval', drawdown_type TEXT DEFAULT 'EOD trailing',
    max_drawdown REAL DEFAULT 0, lock_offset REAL DEFAULT 100, eval_target REAL DEFAULT 0,
    buffer_required REAL DEFAULT 0, buffer_days INTEGER DEFAULT 0, min_withdrawal REAL DEFAULT 0,
    split REAL DEFAULT 0.9, daily_loss_limit REAL DEFAULT 0, opening_balance REAL, opening_hwm REAL, opening_date TEXT,
    funded_start_date TEXT, copier_conn INTEGER, purchase_date TEXT, status TEXT DEFAULT 'active',
    sort INTEGER DEFAULT 0, notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, account_id INTEGER NOT NULL,
    net_pnl REAL NOT NULL, commissions REAL DEFAULT 0, contracts INTEGER, trades INTEGER,
    wins INTEGER, losses INTEGER, peak_pnl REAL, low_pnl REAL, instrument TEXT DEFAULT 'MNQ',
    session TEXT, setup TEXT DEFAULT '', mistakes TEXT DEFAULT '', followed_plan INTEGER,
    notes TEXT DEFAULT '', batch_id TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS ix_entries_date ON entries(date);
CREATE TABLE IF NOT EXISTS payouts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, account_id INTEGER NOT NULL,
    gross REAL NOT NULL, net REAL NOT NULL, status TEXT DEFAULT 'requested', paid_date TEXT,
    method TEXT DEFAULT '', notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, category TEXT, vendor TEXT DEFAULT '',
    description TEXT, group_name TEXT DEFAULT 'Shared', account_id INTEGER,
    qty REAL NOT NULL DEFAULT 1, unit_cost REAL NOT NULL DEFAULT 0, status TEXT DEFAULT 'paid',
    deductible INTEGER DEFAULT 1, notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS tax_payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, tax_year INTEGER, period INTEGER,
    jurisdiction TEXT, amount REAL, notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS connections (
    slot INTEGER PRIMARY KEY, label TEXT, accounts INTEGER, copy_group TEXT, role TEXT);
CREATE TABLE IF NOT EXISTS checklist (
    date TEXT, item TEXT, checked INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (date, item));
"""

ACCOUNT_FIELDS = {
    "name": str, "firm": str, "program": str, "group_name": str, "size": float, "start_phase": str,
    "drawdown_type": str, "max_drawdown": float, "lock_offset": float, "eval_target": float,
    "buffer_required": float, "buffer_days": int, "min_withdrawal": float, "split": float,
    "daily_loss_limit": float, "opening_balance": float, "opening_hwm": float, "opening_date": str,
    "funded_start_date": str,
    "copier_conn": int, "purchase_date": str, "status": str, "sort": int, "notes": str,
}
ENTRY_FIELDS = {
    "date": str, "account_id": int, "net_pnl": float, "commissions": float, "contracts": int,
    "trades": int, "wins": int, "losses": int, "peak_pnl": float, "low_pnl": float, "instrument": str,
    "session": str, "setup": str, "mistakes": str, "followed_plan": int, "notes": str, "batch_id": str,
}
PAYOUT_FIELDS = {"date": str, "account_id": int, "gross": float, "net": float, "status": str,
                 "paid_date": str, "method": str, "notes": str}
EXPENSE_FIELDS = {"date": str, "category": str, "vendor": str, "description": str, "group_name": str,
                  "account_id": int, "qty": float, "unit_cost": float, "status": str, "deductible": int,
                  "notes": str}
TAXPAY_FIELDS = {"date": str, "tax_year": int, "period": int, "jurisdiction": str, "amount": float,
                 "notes": str}


def _clean(fields: dict, spec: dict) -> dict:
    out = {}
    for k, v in fields.items():
        if k not in spec:
            continue
        if v in ("", None):
            out[k] = None if spec[k] is not str else ""
            continue
        if spec[k] is int and isinstance(v, bool):
            v = int(v)
        out[k] = spec[k](float(v)) if spec[k] is int else spec[k](v)
    return out


@contextmanager
def conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    try:
        yield c
        c.commit()
    finally:
        c.close()


def _columns(c, table):
    return {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}


def init_db() -> None:
    with conn() as c:
        c.executescript(SCHEMA)
        # --- migrations from the first version -----------------------------
        if "opening_date" not in _columns(c, "accounts"):
            c.execute("ALTER TABLE accounts ADD COLUMN opening_date TEXT")
        if "planned_override" not in _columns(c, "days"):
            c.execute("ALTER TABLE days ADD COLUMN planned_override REAL")
        for k, v in DEFAULT_SETTINGS.items():
            c.execute("INSERT OR IGNORE INTO settings VALUES (?, ?)", (k, json.dumps(v)))
        for d in trading_days():
            c.execute("INSERT OR IGNORE INTO days (date) VALUES (?)", (d.isoformat(),))
        if not c.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
            for i, a in enumerate(DEFAULT_ACCOUNTS):
                a = {**a, "sort": i}
                cols = ", ".join(a)
                c.execute(f"INSERT INTO accounts ({cols}) VALUES ({', '.join('?' * len(a))})", tuple(a.values()))
        ids = {r["name"]: r["id"] for r in c.execute("SELECT id, name FROM accounts")}
        if not c.execute("SELECT 1 FROM expenses LIMIT 1").fetchone():
            old = c.execute("SELECT name FROM sqlite_master WHERE name='costs'").fetchone()
            if old and c.execute("SELECT 1 FROM costs LIMIT 1").fetchone():
                c.execute("""INSERT INTO expenses (date, category, description, qty, unit_cost, status)
                             SELECT date, category, description, qty, unit_cost, 'paid' FROM costs""")
            else:
                for (d, cat, vendor, desc, grp, acct, qty, unit, status, ded) in DEFAULT_EXPENSES:
                    c.execute("""INSERT INTO expenses (date, category, vendor, description, group_name,
                                 account_id, qty, unit_cost, status, deductible) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                              (d, cat, vendor, desc, grp, ids.get(acct), qty, unit, status, ded))
        if not c.execute("SELECT 1 FROM payouts LIMIT 1").fetchone():
            for (d, acct, gross, net, status, notes) in DEFAULT_PAYOUTS:
                c.execute("INSERT INTO payouts (date, account_id, gross, net, status, paid_date, notes) "
                          "VALUES (?,?,?,?,?,?,?)", (d, ids[acct], gross, net, status, d, notes))
        if not c.execute("SELECT 1 FROM connections LIMIT 1").fetchone():
            c.executemany("INSERT INTO connections VALUES (?,?,?,?,?)", DEFAULT_CONNECTIONS)
        else:  # rename the old generic Apex labels
            c.execute("UPDATE connections SET label='Apex PA 50k' WHERE label='Apex PA #1'")
            c.execute("UPDATE connections SET label='Apex PA 25k (pending activation)' WHERE label='Apex PA #2'")


# ---------------- settings ----------------
def get_settings() -> dict:
    with conn() as c:
        s = {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT * FROM settings")}
    return {**DEFAULT_SETTINGS, **{k: v for k, v in s.items() if k in DEFAULT_SETTINGS}}


def update_settings(values: dict) -> None:
    with conn() as c:
        for k, v in values.items():
            if k not in DEFAULT_SETTINGS:
                continue
            v = int(float(v)) if isinstance(DEFAULT_SETTINGS[k], int) else float(v)
            c.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (k, json.dumps(v)))


# ---------------- plan days ----------------
def get_days() -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT date, planned_override, notes FROM days ORDER BY date")]


def update_day(date: str, fields: dict) -> None:
    with conn() as c:
        if "planned_override" in fields:
            v = fields["planned_override"]
            c.execute("UPDATE days SET planned_override = ? WHERE date = ?",
                      (None if v in (None, "") else float(v), date))
        if "notes" in fields:
            c.execute("UPDATE days SET notes = ? WHERE date = ?", (fields["notes"] or "", date))


def clear_overrides() -> None:
    with conn() as c:
        c.execute("UPDATE days SET planned_override = NULL")


# ---------------- generic CRUD ----------------
def _insert(table: str, spec: dict, fields: dict) -> int:
    f = _clean(fields, spec)
    with conn() as c:
        cur = c.execute(f"INSERT INTO {table} ({', '.join(f)}) VALUES ({', '.join('?' * len(f))})",
                        tuple(f.values()))
        return cur.lastrowid


def _update(table: str, spec: dict, rid: int, fields: dict, key: str = "id") -> None:
    f = _clean(fields, spec)
    if not f:
        return
    with conn() as c:
        c.execute(f"UPDATE {table} SET {', '.join(k + ' = ?' for k in f)} WHERE {key} = ?",
                  (*f.values(), rid))


def _delete(table: str, rid: int) -> None:
    with conn() as c:
        c.execute(f"DELETE FROM {table} WHERE id = ?", (rid,))


def _all(sql: str, args=()) -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute(sql, args)]


# accounts
def get_accounts() -> list[dict]:
    return _all("SELECT * FROM accounts ORDER BY sort, id")


def add_account(f: dict) -> int:
    if not f.get("name"):
        raise ValueError("account name is required")
    return _insert("accounts", ACCOUNT_FIELDS, f)


def update_account(aid: int, f: dict) -> None:
    _update("accounts", ACCOUNT_FIELDS, aid, f)


def delete_account(aid: int) -> None:
    with conn() as c:
        if c.execute("SELECT 1 FROM entries WHERE account_id=? UNION SELECT 1 FROM payouts WHERE account_id=?",
                     (aid, aid)).fetchone():
            raise ValueError("account has journal entries or payouts; set its status to 'closed' instead")
        c.execute("DELETE FROM accounts WHERE id = ?", (aid,))


# journal entries
def get_entries() -> list[dict]:
    return _all("SELECT * FROM entries ORDER BY date, account_id, id")


def add_entry(f: dict) -> int:
    if f.get("net_pnl") in (None, "") or not f.get("date") or not f.get("account_id"):
        raise ValueError("date, account and net P&L are required")
    return _insert("entries", ENTRY_FIELDS, f)


def add_entries_bulk(date: str, account_ids: list[int], common: dict, replace: bool = True) -> int:
    if not date or common.get("net_pnl") in (None, ""):
        raise ValueError("date and net P&L are required")
    with conn() as c:
        if replace and account_ids:
            c.execute(f"DELETE FROM entries WHERE date = ? AND account_id IN ({','.join('?' * len(account_ids))})",
                      (date, *account_ids))
    for aid in account_ids:
        _insert("entries", ENTRY_FIELDS, {**common, "date": date, "account_id": aid})
    return len(account_ids)


def update_entry(eid: int, f: dict) -> None:
    _update("entries", ENTRY_FIELDS, eid, f)


def delete_entry(eid: int) -> None:
    _delete("entries", eid)


def entries_on(date: str, account_ids: list[int]) -> int:
    if not account_ids:
        return 0
    with conn() as c:
        return c.execute(f"SELECT COUNT(*) FROM entries WHERE date = ? AND account_id IN "
                         f"({','.join('?' * len(account_ids))})", (date, *account_ids)).fetchone()[0]


# payouts
def get_payouts() -> list[dict]:
    return _all("SELECT * FROM payouts ORDER BY date, id")


def add_payout(f: dict) -> int:
    if not f.get("date") or not f.get("account_id") or f.get("gross") in (None, ""):
        raise ValueError("date, account and gross amount are required")
    if f.get("net") in (None, ""):
        with conn() as c:
            split = c.execute("SELECT split FROM accounts WHERE id = ?", (f["account_id"],)).fetchone()
        f = {**f, "net": float(f["gross"]) * (split["split"] if split else 1.0)}
    return _insert("payouts", PAYOUT_FIELDS, f)


def update_payout(pid: int, f: dict) -> None:
    _update("payouts", PAYOUT_FIELDS, pid, f)


def delete_payout(pid: int) -> None:
    _delete("payouts", pid)


# expenses
def get_expenses() -> list[dict]:
    rows = _all("SELECT * FROM expenses ORDER BY date, id")
    for r in rows:
        r["total"] = (r["qty"] or 0) * (r["unit_cost"] or 0)
    return rows


def add_expense(f: dict) -> int:
    return _insert("expenses", EXPENSE_FIELDS, {"qty": 1, "status": "paid", "deductible": 1, **f})


def update_expense(xid: int, f: dict) -> None:
    _update("expenses", EXPENSE_FIELDS, xid, f)


def delete_expense(xid: int) -> None:
    _delete("expenses", xid)


# tax payments
def get_tax_payments() -> list[dict]:
    return _all("SELECT * FROM tax_payments ORDER BY date, id")


def add_tax_payment(f: dict) -> int:
    return _insert("tax_payments", TAXPAY_FIELDS, f)


def delete_tax_payment(tid: int) -> None:
    _delete("tax_payments", tid)


# connections
def get_connections() -> list[dict]:
    return _all("SELECT * FROM connections ORDER BY slot")


def update_connection(slot: int, f: dict) -> None:
    _update("connections", {"label": str, "accounts": int, "copy_group": str, "role": str}, slot, f, key="slot")


# checklist
def get_checklist() -> dict:
    out: dict = {}
    for r in _all("SELECT * FROM checklist"):
        out.setdefault(r["date"], {})[r["item"]] = bool(r["checked"])
    return out


def set_check(date: str, item: str, checked: bool) -> None:
    if item not in dict(CHECKLIST_ITEMS):
        raise ValueError("unknown checklist item")
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO checklist VALUES (?, ?, ?)", (date, item, int(bool(checked))))
