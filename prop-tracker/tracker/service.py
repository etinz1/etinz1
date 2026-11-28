"""Assembles the full app state from the DB + engine."""
from __future__ import annotations

from datetime import date

from . import db
from .config import CHECKLIST_ITEMS, HOLIDAY_ADJACENT, HOLIDAY_ONLY_ITEMS
from .engine import compute, kpis, rows_to_dicts


def applicable_items(day: str) -> list[str]:
    hol = date.fromisoformat(day) in HOLIDAY_ADJACENT
    return [k for k, _ in CHECKLIST_ITEMS if hol or k not in HOLIDAY_ONLY_ITEMS]


def execution_reference(s: dict) -> dict:
    ppt = s["mnq_point_value"] * s["contracts"]
    comm = s["commission_rt_per_contract"] * s["contracts"]
    return {
        "dollars_per_point": ppt,
        "tick_value": s["mnq_point_value"] / 4,
        "commission_rt": comm,
        "stop_gross": -s["stop_pts"] * ppt,
        "stop_net": -s["stop_pts"] * ppt - comm,
        "be_trigger_unrealized": s["breakeven_trigger_pts"] * ppt,
        "be_lock_net": s["breakeven_offset_pts"] * ppt - comm,
        "tp_gross": s["take_profit_pts"] * ppt,
        "tp_net": s["take_profit_pts"] * ppt - comm,
        "rr": s["take_profit_pts"] / s["stop_pts"] if s["stop_pts"] else 0,
        "pts_for_net_target": (s["planned_net_per_acct"] + comm) / ppt if ppt else 0,
        "sizing_table": [
            {"contracts": n,
             "per_point": s["mnq_point_value"] * n,
             "stop": -s["stop_pts"] * s["mnq_point_value"] * n - s["commission_rt_per_contract"] * n,
             "tp": s["take_profit_pts"] * s["mnq_point_value"] * n - s["commission_rt_per_contract"] * n,
             "pts_for_target": (s["planned_net_per_acct"] + s["commission_rt_per_contract"] * n)
             / (s["mnq_point_value"] * n)}
            for n in range(int(s["contracts_min"]), int(s["contracts_max"]) + 1)
        ],
    }


def full_state() -> dict:
    s = db.get_settings()
    days = db.get_days()
    costs = db.get_costs()
    total_costs = sum(c["total"] for c in costs)
    rows = compute(days, s)
    checklist = db.get_checklist()
    row_dicts = rows_to_dicts(rows)
    notes = {d["date"]: d.get("notes") or "" for d in days}
    for r in row_dicts:
        appl = applicable_items(r["date"])
        done = sum(1 for k in appl if checklist.get(r["date"], {}).get(k))
        r["rules_done"], r["rules_total"] = done, len(appl)
        r["notes"] = notes.get(r["date"], "")
    n = s["tdy_accounts"] + s["mffu_accounts"]
    return {
        "settings": s,
        "rows": row_dicts,
        "kpis": kpis(rows, s, total_costs),
        "costs": costs,
        "cost_summary": {
            "total": total_costs,
            "prop_allocation": s["prop_allocation"],
            "reserve_remaining": s["prop_allocation"] - total_costs,
            "apex_payout_source": s["apex_payout_source"],
            "personal_take_home": s["personal_take_home"],
        },
        "connections": db.get_connections(),
        "checklist_items": [{"key": k, "label": lbl, "holiday_only": k in HOLIDAY_ONLY_ITEMS}
                            for k, lbl in CHECKLIST_ITEMS],
        "checklist": checklist,
        "execution": execution_reference(s),
        "fleet": {"accounts": n, "daily_target": s["planned_net_per_acct"] * n,
                  "daily_max_loss": s["daily_max_loss"] * n},
    }
