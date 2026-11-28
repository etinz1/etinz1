"""Assembles the full app state from the DB + engines."""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from . import db
from .config import (CHECKLIST_ITEMS, EXPENSE_CATEGORIES, GROUP_APEX, GROUP_FLEET, GROUP_SHARED,
                     HOLIDAY_ADJACENT, HOLIDAY_ONLY_ITEMS, SESSIONS)
from .engine import compute, kpis, rows_to_dicts
from .ledger import compute_all, stop_cost
from .periods import build_report, tax_summary


def applicable_items(day: str) -> list[str]:
    hol = date.fromisoformat(day) in HOLIDAY_ADJACENT
    return [k for k, _ in CHECKLIST_ITEMS if hol or k not in HOLIDAY_ONLY_ITEMS]


def execution_reference(s: dict) -> dict:
    ppt = s["mnq_point_value"] * s["contracts"]
    comm = s["commission_rt_per_contract"] * s["contracts"]
    target = s["planned_net_eval"]
    return {
        "dollars_per_point": ppt, "tick_value": s["mnq_point_value"] / 4, "commission_rt": comm,
        "stop_gross": -s["stop_pts"] * ppt, "stop_net": -s["stop_pts"] * ppt - comm,
        "be_trigger_unrealized": s["breakeven_trigger_pts"] * ppt,
        "be_lock_net": s["breakeven_offset_pts"] * ppt - comm,
        "tp_gross": s["take_profit_pts"] * ppt, "tp_net": s["take_profit_pts"] * ppt - comm,
        "rr": s["take_profit_pts"] / s["stop_pts"] if s["stop_pts"] else 0,
        "sizing_table": [
            {"contracts": n, "per_point": s["mnq_point_value"] * n,
             "stop": -s["stop_pts"] * s["mnq_point_value"] * n - s["commission_rt_per_contract"] * n,
             "tp": s["take_profit_pts"] * s["mnq_point_value"] * n - s["commission_rt_per_contract"] * n,
             "pts_for_target": (target + s["commission_rt_per_contract"] * n) / (s["mnq_point_value"] * n)}
            for n in range(int(s["contracts_min"]), int(s["contracts_max"]) + 1)
        ],
    }


def plan_days_with_actuals(days: list[dict], entries: list[dict], accounts: list[dict]) -> list[dict]:
    """Plan 'actual' = average journal net per 25k-fleet account that logged that day."""
    fleet_ids = {a["id"] for a in accounts if a["group_name"] == GROUP_FLEET}
    per_day = defaultdict(lambda: defaultdict(float))
    for e in entries:
        if e["account_id"] in fleet_ids:
            per_day[e["date"]][e["account_id"]] += e["net_pnl"]
    out = []
    for d in days:
        vals = per_day.get(d["date"])
        out.append({**d, "actual": (sum(vals.values()) / len(vals)) if vals else None,
                    "actual_accounts": len(vals) if vals else 0})
    return out


def report(kind: str, anchor: str, group: str) -> dict:
    s = db.get_settings()
    return build_report(kind, date.fromisoformat(anchor), group, db.get_entries(), db.get_payouts(),
                        db.get_expenses(), db.get_accounts(), s, db.get_checklist())


def full_state(tax_year: int | None = None) -> dict:
    s = db.get_settings()
    accounts = db.get_accounts()
    acct_by_id = {a["id"]: a for a in accounts}
    entries = db.get_entries()
    payouts = db.get_payouts()
    expenses = db.get_expenses()
    tax_payments = db.get_tax_payments()
    checklist = db.get_checklist()
    rate = s["tax_rate"]

    states = compute_all(accounts, entries, payouts, s)

    for p in payouts:
        a = acct_by_id.get(p["account_id"], {})
        p["account"], p["firm"], p["group_name"] = a.get("name", "?"), a.get("firm", ""), a.get("group_name", "")
        live = p["status"] != "denied"
        p["tax_save"] = p["net"] * rate if live else 0.0
        p["safe_to_spend"] = p["net"] - p["tax_save"] if live else 0.0
    for e in entries:
        a = acct_by_id.get(e["account_id"], {})
        e["account"], e["group_name"] = a.get("name", "?"), a.get("group_name", "")
        lim = float(a.get("daily_loss_limit") or 0)
        e["loss_breach"] = bool(lim and e["net_pnl"] < -lim)
    for x in expenses:
        x["account"] = acct_by_id.get(x["account_id"], {}).get("name", "") if x["account_id"] else ""

    # December plan (projection), fed by journal actuals
    days = plan_days_with_actuals(db.get_days(), entries, accounts)
    plan_costs = sum(x["total"] for x in expenses if x["group_name"] in (GROUP_FLEET, GROUP_SHARED))
    rows = compute(days, s)
    checklist_rows = rows_to_dicts(rows)
    for r, d in zip(checklist_rows, days):
        appl = applicable_items(r["date"])
        r["rules_done"] = sum(1 for k in appl if checklist.get(r["date"], {}).get(k))
        r["rules_total"] = len(appl)
        r["notes"] = d.get("notes") or ""
        r["actual_accounts"] = d["actual_accounts"]

    years = sorted({int((p.get("paid_date") or p["date"])[:4]) for p in payouts}
                   | {int(x["date"][:4]) for x in expenses if x.get("date")}
                   | {date.today().year, 2026, 2027})
    year = tax_year or max(2026, date.today().year)
    total_exp = sum(x["total"] for x in expenses)
    n_fleet = int(s["tdy_accounts"]) + int(s["mffu_accounts"])

    return {
        "settings": s,
        "accounts": accounts,
        "account_states": states,
        "entries": entries,
        "payouts": payouts,
        "expenses": expenses,
        "tax_payments": tax_payments,
        "tax": tax_summary(year, payouts, expenses, tax_payments, s),
        "tax_years": years,
        "plan": {"rows": checklist_rows, "kpis": kpis(rows, s, plan_costs), "costs": plan_costs},
        "cost_summary": {
            "total": total_exp,
            "paid": sum(x["total"] for x in expenses if x["status"] == "paid"),
            "planned": sum(x["total"] for x in expenses if x["status"] == "planned"),
            "prop_allocation": s["prop_allocation"],
            "reserve_remaining": s["prop_allocation"] - total_exp,
            "apex_payout_source": s["apex_payout_source"],
            "personal_take_home": s["personal_take_home"],
            "apex_payout_tax": s["apex_payout_source"] * rate,
        },
        "connections": db.get_connections(),
        "checklist_items": [{"key": k, "label": lbl, "holiday_only": k in HOLIDAY_ONLY_ITEMS}
                            for k, lbl in CHECKLIST_ITEMS],
        "checklist": checklist,
        "execution": execution_reference(s),
        "stop_cost": stop_cost(s),
        "lists": {"groups": [GROUP_FLEET, GROUP_APEX], "expense_groups": [GROUP_FLEET, GROUP_APEX, GROUP_SHARED],
                  "categories": EXPENSE_CATEGORIES, "sessions": SESSIONS},
        "fleet": {"accounts": n_fleet, "daily_target": s["planned_net_eval"] * n_fleet,
                  "daily_max_loss": s["daily_max_loss"] * n_fleet},
    }
