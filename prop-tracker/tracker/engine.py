"""Fleet calculation engine — the single source of truth for every number.

The Excel export re-implements exactly these rules as live formulas, and
tests/test_engine.py checks the two agree.

Model (all 7 accounts are copier-mirrored, so each gets the same per-account net):

* Phase "Eval": cumulative profit accumulates until it reaches `eval_target`.
  That day's status is "EVAL PASSED"; the next session starts the funded phase
  and cumulative phase profit resets to 0.
* Phase "Funded": the first `buffer_days` funded sessions are the buffer-building
  window (status "Building Buffer", no withdrawals). Once that window is done
  AND cumulative funded profit >= `lock_threshold`, status is permanently
  "LOCKED ($floor)".
* Payouts (per firm): on a green funded day after the buffer window, withdrawable = funded profit
  - buffer - already withdrawn.  If withdrawable >= the firm's minimum, the whole
  amount is requested. Net payout = gross x split x number of accounts.
* Tax reserve = tax_rate x total net payout.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import date

from .config import HOLIDAY_ADJACENT

FIRMS = (("tdy", "Tradeify"), ("mffu", "MFFU"))


@dataclass
class DayRow:
    day_num: int
    date: str
    weekday: str
    holiday_adjacent: bool
    planned: float
    planned_override: float | None
    actual: float | None
    effective: float
    is_actual: bool
    fleet_pnl: float
    phase: str
    phase_cum: float
    funded_day: int
    remaining: float
    locked: bool
    status: str
    loss_breach: bool
    tdy_gross_per_acct: float
    tdy_withdrawn_per_acct: float
    tdy_net: float
    mffu_gross_per_acct: float
    mffu_withdrawn_per_acct: float
    mffu_net: float
    total_net: float
    tax_reserve: float
    after_tax: float
    cum_net: float
    cum_after_tax: float


def fleet_size(s: dict) -> int:
    return int(s["tdy_accounts"]) + int(s["mffu_accounts"])


def lock_label(s: dict) -> str:
    return f"LOCKED (${s['lock_floor']:,.0f})"


def compute(days: list[dict], s: dict) -> list[DayRow]:
    """days: [{date, planned_override: float|None, actual: float|None}] in order.

    Planned value = per-day override if set, else the phase default
    (planned_net_eval / planned_net_buffer / planned_net_funded).
    """
    n_accts = fleet_size(s)
    rows: list[DayRow] = []
    phase, cum, locked = "Eval", 0.0, False
    funded_day = 0
    buffer_days = int(s["buffer_days"])
    withdrawn = {"tdy": 0.0, "mffu": 0.0}
    cum_net = cum_after_tax = 0.0

    for i, d in enumerate(days):
        # Phase transition happens at the start of the session after the eval pass.
        if phase == "Eval" and rows and rows[-1].phase == "Eval" and rows[-1].phase_cum >= s["eval_target"]:
            phase, cum = "Funded", 0.0

        if phase == "Funded":
            funded_day += 1
        override = d.get("planned_override")
        if override is not None:
            planned = float(override)
        elif phase == "Eval":
            planned = float(s["planned_net_eval"])
        elif funded_day <= buffer_days:
            planned = float(s["planned_net_buffer"])
        else:
            planned = float(s["planned_net_funded"])
        actual = d.get("actual")
        eff = float(actual) if actual is not None else planned
        cum += eff

        if phase == "Eval":
            status = "EVAL PASSED" if cum >= s["eval_target"] else "In Eval"
            remaining = max(0.0, s["eval_target"] - cum)
        else:
            if not locked and funded_day >= buffer_days and cum >= s["lock_threshold"]:
                locked = True
            status = lock_label(s) if locked else "Building Buffer"
            remaining = max(0.0, s["buffer_required"] - cum)

        payout = {}
        for key, _ in FIRMS:
            gross = 0.0
            if phase == "Funded" and funded_day > buffer_days and eff > 0:
                avail = cum - s["buffer_required"] - withdrawn[key]
                if avail >= s[f"{key}_min_withdrawal"]:
                    gross = avail
            withdrawn[key] += gross
            net = gross * s[f"{key}_split"] * int(s[f"{key}_accounts"])
            payout[key] = (gross, withdrawn[key], net)

        total = payout["tdy"][2] + payout["mffu"][2]
        tax = total * s["tax_rate"]
        cum_net += total
        cum_after_tax += total - tax
        dt = date.fromisoformat(d["date"])
        rows.append(DayRow(
            day_num=i + 1, date=d["date"], weekday=dt.strftime("%a"),
            holiday_adjacent=dt in HOLIDAY_ADJACENT,
            planned=planned, planned_override=override, actual=actual, effective=eff,
            is_actual=actual is not None, fleet_pnl=eff * n_accts,
            phase=phase, phase_cum=cum, funded_day=funded_day, remaining=remaining, locked=locked,
            status=status, loss_breach=eff < -s["daily_max_loss"],
            tdy_gross_per_acct=payout["tdy"][0], tdy_withdrawn_per_acct=payout["tdy"][1],
            tdy_net=payout["tdy"][2],
            mffu_gross_per_acct=payout["mffu"][0], mffu_withdrawn_per_acct=payout["mffu"][1],
            mffu_net=payout["mffu"][2],
            total_net=total, tax_reserve=tax, after_tax=total - tax,
            cum_net=cum_net, cum_after_tax=cum_after_tax,
        ))
    return rows


def kpis(rows: list[DayRow], s: dict, total_costs: float) -> dict:
    """Month-end projection (actuals + plan for remaining days) and realized-to-date."""
    n = fleet_size(s)

    def summarize(rs: list[DayRow]) -> dict:
        tdy = sum(r.tdy_net for r in rs)
        mffu = sum(r.mffu_net for r in rs)
        net = tdy + mffu
        tax = net * s["tax_rate"]
        last = rs[-1] if rs else None
        retained = 0.0
        if last and last.phase == "Funded":
            for key, _ in FIRMS:
                per = last.phase_cum - getattr(last, f"{key}_withdrawn_per_acct")
                retained += max(0.0, per) * int(s[f"{key}_accounts"])
        eval_rows = [r for r in rs if r.phase == "Eval"]
        eval_profit = sum(r.effective for r in eval_rows)
        best_eval_day = max((r.effective for r in eval_rows), default=0.0)
        return {
            "gross_fleet_pnl": sum(r.fleet_pnl for r in rs),
            "eval_phase_fleet_pnl": sum(r.fleet_pnl for r in eval_rows),
            "funded_phase_fleet_pnl": sum(r.fleet_pnl for r in rs if r.phase == "Funded"),
            "locked_buffer_capital": retained,
            "tdy_net": tdy, "mffu_net": mffu, "total_net": net,
            "tax_reserve": tax, "after_tax": net - tax,
            "true_take_home": net - tax - total_costs,
            "payout_days": sum(1 for r in rs if r.total_net > 0),
            "green_days": sum(1 for r in rs if r.effective > 0),
            "red_days": sum(1 for r in rs if r.effective < 0),
            "loss_breaches": sum(1 for r in rs if r.loss_breach),
            "status": last.status if last else "-",
            "eval_passed_on": next((r.date for r in rs if r.status == "EVAL PASSED"), None),
            "locked_on": next((r.date for r in rs if r.locked), None),
            "consistency_pct": (best_eval_day / eval_profit * 100) if eval_profit > 0 else 0.0,
            "days": len(rs),
        }

    realized = [r for r in rows if r.is_actual]
    # realized-to-date = rows up to and including the last day with an actual entered
    last_actual = max((r.day_num for r in realized), default=0)
    proj = summarize(rows)
    proj["costs"] = total_costs
    proj["fleet_size"] = n
    proj["roi_pct"] = (proj["true_take_home"] / total_costs * 100) if total_costs else 0.0
    return {
        "projected": proj,
        "realized": summarize(rows[:last_actual]) | {"costs": total_costs},
        "last_actual_day": last_actual,
    }


def rows_to_dicts(rows: list[DayRow]) -> list[dict]:
    return [asdict(r) for r in rows]
