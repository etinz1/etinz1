"""Per-account ledger: replays journal entries + payouts to get each account's live state.

All numbers are estimates built from what you enter. The firm's dashboard is the source of truth.

Rules (each account has its own copy, editable in the Accounts tab):

* Eval accounts accumulate profit until `eval_target` is reached (and, if an eval
  consistency limit is set, the best day is <= that % of total profit). The next
  traded day starts the funded account at `size` (fresh balance, profit resets).
  `funded_start_date` can force the switch date.
* Funded / PA accounts: the first `buffer_days` funded sessions build buffer and
  no payout is eligible. Funded accounts have no consistency rule.
* Drawdown floor: trailing = min(high-water mark - max_drawdown, size + lock_offset);
  static = size - max_drawdown. The floor stops trailing ("locked") once
  HWM - max_drawdown >= size + lock_offset. Intraday-trailing accounts also trail
  on the optional intraday peak you log.
* An account is flagged BLOWN (estimate) if the close, or the logged intraday low,
  touches the floor.
* Withdrawable = balance - (size + buffer_required), once the buffer days are done.
  Eligible when that is >= min_withdrawal. Payouts (requested or paid) reduce balance.
"""
from __future__ import annotations

from collections import defaultdict


def stop_cost(s: dict) -> float:
    """$ lost on one full stop-out at the configured size, including commission."""
    n = s["contracts"]
    return s["stop_pts"] * s["mnq_point_value"] * n + s["commission_rt_per_contract"] * n


def _risk_level(stopouts: float, s: dict) -> str:
    if stopouts >= s["risk_safe_stopouts"]:
        return "SAFE"
    if stopouts >= s["risk_danger_stopouts"]:
        return "CAUTION"
    return "DANGER"


def compute_account(acct: dict, entries: list[dict], payouts: list[dict], s: dict) -> dict:
    size = float(acct["size"] or 0)
    dd = float(acct["max_drawdown"] or 0)
    lock_floor = size + float(acct.get("lock_offset") if acct.get("lock_offset") is not None else 100)
    static = (acct["drawdown_type"] or "").lower().startswith("static")
    intraday = "intraday" in (acct["drawdown_type"] or "").lower()
    eval_target = float(acct["eval_target"] or 0)
    buffer_days = int(acct["buffer_days"] or 0)
    cons_limit = float(s.get("consistency_limit_pct") or 0)

    def floor_of(h: float) -> float:
        return size - dd if static else min(h - dd, lock_floor)

    phase = "eval" if acct["start_phase"] == "eval" else "funded"
    balance = size if phase == "eval" else float(acct["opening_balance"] or size)
    hwm = max(float(acct["opening_hwm"] or balance), balance)

    od = acct.get("opening_date") or ""
    entries = [e for e in entries if e["date"] >= od]      # ledger starts at the opening date
    payouts = [p for p in payouts if p["date"] >= od]
    by_day: dict[str, dict] = {}
    for e in entries:
        d = by_day.setdefault(e["date"], {"net": 0.0, "peak": None, "low": None, "trades": 0, "comm": 0.0})
        d["net"] += e["net_pnl"] or 0
        d["comm"] += e["commissions"] or 0
        d["trades"] += e["trades"] or 0
        if e.get("peak_pnl") is not None:
            d["peak"] = e["peak_pnl"] if d["peak"] is None else max(d["peak"], e["peak_pnl"])
        if e.get("low_pnl") is not None:
            d["low"] = e["low_pnl"] if d["low"] is None else min(d["low"], e["low_pnl"])
    pay_by_day = defaultdict(list)
    for p in payouts:
        if p["status"] != "denied":
            pay_by_day[p["date"]].append(p)

    passed_on = funded_start = blown_on = None
    phase_profit = eval_profit = eval_best = 0.0
    funded_days = eval_days = 0
    withdrawn = 0.0
    loss_breaches: list[str] = []
    series = []
    lifetime_pnl = 0.0
    fsd = acct.get("funded_start_date") or None
    queued: list[dict] = []   # payouts dated while still in eval: applied once the funded account starts

    for d in sorted(set(by_day) | set(pay_by_day)):
        e = by_day.get(d)
        if phase == "eval" and passed_on and d > passed_on and (fsd is None or d >= fsd) and e:
            phase, balance, hwm, phase_profit, withdrawn, funded_start = "funded", size, size, 0.0, 0.0, d
            for q in queued:
                balance -= q["gross"]
                withdrawn += q["gross"]
            queued = []
        if e:
            floor_start = floor_of(hwm)
            if intraday and e["peak"] is not None:
                hwm = max(hwm, balance + e["peak"])
            if e["low"] is not None and balance + e["low"] <= floor_of(hwm) and not blown_on:
                blown_on = d
            balance += e["net"]
            phase_profit += e["net"]
            lifetime_pnl += e["net"]
            if not blown_on and balance <= (floor_of(hwm) if intraday else floor_start):
                blown_on = d
            hwm = max(hwm, balance)
            lim = float(acct["daily_loss_limit"] or 0)
            if lim and e["net"] < -lim:
                loss_breaches.append(d)
            if phase == "eval":
                eval_days += 1
                eval_profit = phase_profit
                eval_best = max(eval_best, e["net"])
                cons_ok = cons_limit <= 0 or eval_profit <= 0 or eval_best / eval_profit * 100 <= cons_limit
                if not passed_on and eval_target and eval_profit >= eval_target and cons_ok:
                    passed_on = d
            else:
                funded_days += 1
        for p in pay_by_day.get(d, []):
            if phase == "eval":
                queued.append(p)
                continue
            balance -= p["gross"]
            withdrawn += p["gross"]
        series.append({"date": d, "balance": round(balance, 2), "floor": round(floor_of(hwm), 2),
                       "net": round(e["net"], 2) if e else 0.0, "phase": phase})

    floor = floor_of(hwm)
    locked = (not static) and hwm - dd >= lock_floor
    cushion = balance - floor
    sc = stop_cost(s)
    stopouts = cushion / sc if sc else 0.0
    buffer_target = size + float(acct["buffer_required"] or 0)
    buffer_done_days = phase == "funded" and funded_days >= buffer_days
    withdrawable = max(0.0, balance - buffer_target) if (phase == "funded" and buffer_done_days) else 0.0
    eligible = withdrawable >= float(acct["min_withdrawal"] or 0) and withdrawable > 0
    status = acct["status"] or "active"

    if status == "pending":
        label, risk = "Pending activation", "PENDING"
    elif status == "closed":
        label, risk = "Closed", "CLOSED"
    elif status == "blown" or blown_on:
        label, risk = "BLOWN (est.)", "BLOWN"
    elif phase == "eval":
        label = "EVAL PASSED: awaiting funded" if passed_on else "In Eval"
        risk = _risk_level(stopouts, s)
    else:
        prog = (acct["program"] or "").upper()
        base = "PA" if prog.startswith("PA") else "Funded"
        if funded_days < buffer_days:
            label = f"{base} · Building buffer {funded_days}/{buffer_days}"
        elif balance < buffer_target:
            label = f"{base} · Below buffer"
        else:
            label = f"{base} · " + (f"LOCKED (${floor:,.0f})" if locked else "Buffer built")
        risk = _risk_level(stopouts, s)

    cons_pct = (eval_best / eval_profit * 100) if eval_profit > 0 else 0.0
    return {
        "id": acct["id"], "name": acct["name"], "firm": acct["firm"], "program": acct["program"],
        "group_name": acct["group_name"], "size": size, "status": status, "phase": phase,
        "label": label, "risk": risk, "balance": balance, "phase_profit": phase_profit,
        "hwm": hwm, "floor": floor, "locked": locked, "cushion": cushion, "stopouts": stopouts,
        "stop_cost": sc, "buffer_target": buffer_target, "buffer_progress": max(0.0, balance - size),
        "funded_days": funded_days, "buffer_days": buffer_days, "eval_days": eval_days,
        "eval_profit": eval_profit, "eval_target": eval_target,
        "eval_remaining": max(0.0, eval_target - eval_profit) if phase == "eval" else 0.0,
        "eval_consistency_pct": cons_pct, "passed_on": passed_on, "funded_start": funded_start,
        "blown_on": blown_on, "withdrawable": withdrawable, "eligible": eligible and risk not in ("BLOWN", "PENDING", "CLOSED"),
        "withdrawn_phase": withdrawn, "loss_breaches": loss_breaches, "lifetime_pnl": lifetime_pnl,
        "min_withdrawal": float(acct["min_withdrawal"] or 0), "split": float(acct["split"] or 0),
        "series": series,
        "needs_setup": phase == "funded" and acct["start_phase"] != "eval" and acct.get("opening_balance") is None
                       and status == "active",
    }


def compute_all(accounts: list[dict], entries: list[dict], payouts: list[dict], s: dict) -> list[dict]:
    ent = defaultdict(list)
    for e in entries:
        ent[e["account_id"]].append(e)
    pay = defaultdict(list)
    for p in payouts:
        pay[p["account_id"]].append(p)
    out = []
    for a in accounts:
        st = compute_account(a, ent[a["id"]], pay[a["id"]], s)
        acct_pays = [p for p in pay[a["id"]] if p["status"] != "denied"]  # lifetime, incl. before opening
        st["payouts_gross"] = sum(p["gross"] for p in acct_pays)
        st["payouts_net_paid"] = sum(p["net"] for p in acct_pays if p["status"] == "paid")
        st["payouts_net_pending"] = sum(p["net"] for p in acct_pays if p["status"] == "requested")
        out.append(st)
    return out
