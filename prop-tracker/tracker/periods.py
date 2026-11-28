"""Period reporting (week / month / quarter / year / all) and tax estimates.

Account P&L (sim / funded balances) and CASH (payouts received, expenses paid) are
kept separate: only cash is taxable income or a deductible expense.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

KINDS = ("week", "month", "quarter", "year", "all")


# ---------------- period math ----------------
def _month_end(d: date) -> date:
    nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return nxt - timedelta(days=1)


def period_range(kind: str, anchor: date, data_start: date | None = None,
                 data_end: date | None = None) -> tuple[date, date, str]:
    if kind == "week":
        start = anchor - timedelta(days=anchor.weekday())
        end = start + timedelta(days=6)
        return start, end, f"Week of {start:%b} {start.day}, {start.year}"
    if kind == "month":
        start = anchor.replace(day=1)
        return start, _month_end(start), f"{start:%B %Y}"
    if kind == "quarter":
        q = (anchor.month - 1) // 3
        start = date(anchor.year, q * 3 + 1, 1)
        return start, _month_end(date(anchor.year, q * 3 + 3, 1)), f"Q{q + 1} {anchor.year}"
    if kind == "year":
        return date(anchor.year, 1, 1), date(anchor.year, 12, 31), str(anchor.year)
    start = data_start or anchor
    end = data_end or anchor
    return start, max(start, end), "All time"


def shift(kind: str, anchor: date, n: int) -> date:
    if kind == "week":
        return anchor + timedelta(weeks=n)
    if kind in ("month", "quarter"):
        months = n * (3 if kind == "quarter" else 1)
        m = anchor.month - 1 + months
        y = anchor.year + m // 12
        return date(y, m % 12 + 1, 1)
    if kind == "year":
        return date(anchor.year + n, 1, 1)
    return anchor


def sub_periods(kind: str, start: date, end: date) -> list[tuple[date, date, str]]:
    out = []
    if kind == "week":
        d = start
        while d <= end:
            out.append((d, d, f"{d:%a} {d:%b} {d.day}"))
            d += timedelta(days=1)
    elif kind == "month":
        d = start - timedelta(days=start.weekday())
        while d <= end:
            s, e = max(d, start), min(d + timedelta(days=6), end)
            out.append((s, e, f"Wk of {d:%b} {d.day}"))
            d += timedelta(days=7)
    else:  # quarter / year / all -> months
        d = start.replace(day=1)
        while d <= end:
            out.append((max(d, start), min(_month_end(d), end), f"{d:%b %Y}"))
            d = _month_end(d) + timedelta(days=1)
    return out


def tax_periods(year: int) -> list[dict]:
    """IRS / Oklahoma estimated-tax periods (not calendar quarters)."""
    return [
        {"period": 1, "label": "Period 1 (Jan 1-Mar 31)", "start": date(year, 1, 1), "end": date(year, 3, 31),
         "due": date(year, 4, 15)},
        {"period": 2, "label": "Period 2 (Apr 1-May 31)", "start": date(year, 4, 1), "end": date(year, 5, 31),
         "due": date(year, 6, 15)},
        {"period": 3, "label": "Period 3 (Jun 1-Aug 31)", "start": date(year, 6, 1), "end": date(year, 8, 31),
         "due": date(year, 9, 15)},
        {"period": 4, "label": "Period 4 (Sep 1-Dec 31)", "start": date(year, 9, 1), "end": date(year, 12, 31),
         "due": date(year + 1, 1, 15)},
    ]


# ---------------- stats ----------------
def _in(d: str, start: date, end: date) -> bool:
    return start.isoformat() <= d <= end.isoformat()


def payout_cash_date(p: dict) -> str:
    return p.get("paid_date") or p["date"]


def period_stats(start: date, end: date, entries: list[dict], payouts: list[dict],
                 expenses: list[dict], accounts_by_id: dict, s: dict, checklist: dict | None = None,
                 group: str = "all") -> dict:
    def in_group(aid):
        return group == "all" or (accounts_by_id.get(aid) or {}).get("group_name") == group

    ents = [e for e in entries if _in(e["date"], start, end) and in_group(e["account_id"])]
    pays = [p for p in payouts if p["status"] != "denied" and in_group(p["account_id"])]
    paid = [p for p in pays if p["status"] == "paid" and _in(payout_cash_date(p), start, end)]
    pending = [p for p in pays if p["status"] == "requested" and _in(p["date"], start, end)]

    def exp_in_group(x):
        if group == "all":
            return True
        if x.get("account_id"):
            return in_group(x["account_id"])
        return x.get("group_name") == group

    exps = [x for x in expenses if x.get("date") and _in(x["date"], start, end) and exp_in_group(x)]
    exp_paid = [x for x in exps if x["status"] == "paid"]
    exp_planned = [x for x in exps if x["status"] == "planned"]

    # --- trading (account-level P&L) ---
    by_day = defaultdict(float)
    for e in ents:
        by_day[e["date"]] += e["net_pnl"]
    days_sorted = sorted(by_day)
    daily = [by_day[d] for d in days_sorted]
    green = [v for v in daily if v > 0]
    red = [v for v in daily if v < 0]
    acct_days = [e["net_pnl"] for e in ents]
    acct_green = [v for v in acct_days if v > 0]
    acct_red = [v for v in acct_days if v < 0]
    cum = peak = maxdd = 0.0
    equity = []
    for d in days_sorted:
        cum += by_day[d]
        peak = max(peak, cum)
        maxdd = min(maxdd, cum - peak)
        equity.append({"date": d, "net": round(by_day[d], 2), "cum": round(cum, 2)})
    streak = worst_streak = 0
    for v in daily:
        streak = streak + 1 if v < 0 else 0
        worst_streak = max(worst_streak, streak)
    trades = sum(e["trades"] or 0 for e in ents)
    wins = sum(e["wins"] or 0 for e in ents)
    losses = sum(e["losses"] or 0 for e in ents)
    breaches = 0
    for e in ents:
        lim = float((accounts_by_id.get(e["account_id"]) or {}).get("daily_loss_limit") or 0)
        if lim and e["net_pnl"] < -lim:
            breaches += 1
    followed = [e["followed_plan"] for e in ents if e.get("followed_plan") is not None]

    adherence = None
    if checklist is not None:
        vals = []
        for d, items in checklist.items():
            if _in(d, start, end) and items:
                vals.append(sum(1 for v in items.values() if v) / max(1, len(items)))
        adherence = sum(vals) / len(vals) if vals else None

    by_account = defaultdict(lambda: {"net": 0.0, "days": 0, "green": 0, "red": 0, "commissions": 0.0,
                                      "payouts_net": 0.0, "payouts_gross": 0.0})
    for e in ents:
        b = by_account[e["account_id"]]
        b["net"] += e["net_pnl"]
        b["days"] += 1
        b["green"] += e["net_pnl"] > 0
        b["red"] += e["net_pnl"] < 0
        b["commissions"] += e["commissions"] or 0
    for p in paid:
        by_account[p["account_id"]]["payouts_net"] += p["net"]
        by_account[p["account_id"]]["payouts_gross"] += p["gross"]

    by_firm = defaultdict(float)
    for p in paid:
        by_firm[(accounts_by_id.get(p["account_id"]) or {}).get("firm", "?")] += p["net"]
    by_cat = defaultdict(float)
    for x in exp_paid:
        by_cat[x["category"] or "Other"] += x["total"]

    # --- cash & tax ---
    rate = s["tax_rate"]
    payouts_net = sum(p["net"] for p in paid)
    expenses_paid = sum(x["total"] for x in exp_paid)
    deductible = sum(x["total"] for x in exp_paid if x.get("deductible"))
    reserve = payouts_net * rate
    est_tax_profit = max(0.0, payouts_net - deductible) * rate

    return {
        "start": start.isoformat(), "end": end.isoformat(),
        # trading
        "net_pnl": sum(daily), "commissions": sum(e["commissions"] or 0 for e in ents),
        "gross_pnl": sum(daily) + sum(e["commissions"] or 0 for e in ents),
        "trading_days": len(days_sorted), "green_days": len(green), "red_days": len(red),
        "day_win_rate": len(green) / len(daily) if daily else None,
        "account_days": len(acct_days), "account_green": len(acct_green), "account_red": len(acct_red),
        "avg_green_day": sum(green) / len(green) if green else 0.0,
        "avg_red_day": sum(red) / len(red) if red else 0.0,
        "best_day": max(daily) if daily else 0.0, "worst_day": min(daily) if daily else 0.0,
        "profit_factor": (sum(acct_green) / -sum(acct_red)) if acct_red else None,
        "max_drawdown": maxdd, "worst_red_streak": worst_streak,
        "trades": trades, "wins": wins, "losses": losses,
        "trade_win_rate": wins / (wins + losses) if (wins + losses) else None,
        "loss_breaches": breaches,
        "followed_plan_rate": (sum(followed) / len(followed)) if followed else None,
        "rule_adherence": adherence,
        "equity": equity,
        "by_account": {str(k): v for k, v in by_account.items()},
        # cash
        "payouts_net": payouts_net, "payouts_gross": sum(p["gross"] for p in paid),
        "payouts_count": len(paid),
        "payouts_pending_net": sum(p["net"] for p in pending), "payouts_pending_count": len(pending),
        "payouts_by_firm": dict(by_firm),
        "expenses_paid": expenses_paid, "expenses_planned": sum(x["total"] for x in exp_planned),
        "expenses_deductible": deductible, "expenses_by_category": dict(by_cat),
        "net_cash": payouts_net - expenses_paid,
        "tax_reserve": reserve, "est_tax_on_profit": est_tax_profit,
        "safe_to_spend": payouts_net - reserve,
        "after_tax_take_home": payouts_net - reserve - expenses_paid,
    }


def build_report(kind: str, anchor: date, group: str, entries, payouts, expenses, accounts, s,
                 checklist) -> dict:
    accounts_by_id = {a["id"]: a for a in accounts}
    dates = [e["date"] for e in entries] + [payout_cash_date(p) for p in payouts] + \
            [x["date"] for x in expenses if x.get("date")]
    dmin = date.fromisoformat(min(dates)) if dates else anchor
    dmax = date.fromisoformat(max(dates)) if dates else anchor
    start, end, label = period_range(kind, anchor, dmin, dmax)
    stats = period_stats(start, end, entries, payouts, expenses, accounts_by_id, s, checklist, group)
    breakdown = []
    for (ss, ee, lab) in sub_periods(kind, start, end):
        st = period_stats(ss, ee, entries, payouts, expenses, accounts_by_id, s, None, group)
        st.pop("equity"), st.pop("by_account")
        breakdown.append({"label": lab, **st})
    return {
        "kind": kind, "anchor": anchor.isoformat(), "group": group, "label": label,
        "start": start.isoformat(), "end": end.isoformat(),
        "prev": shift(kind, anchor, -1).isoformat(), "next": shift(kind, anchor, 1).isoformat(),
        "stats": stats, "breakdown": breakdown,
    }


def tax_summary(year: int, payouts, expenses, tax_payments, s) -> dict:
    """Year-to-date, cumulative estimate per IRS period. Cash basis (payout received date)."""
    rate, state_rate = s["tax_rate"], min(s["state_tax_rate"], s["tax_rate"])
    rows = []
    ytd_inc = ytd_ded = ytd_liab_prev = 0.0
    for tp in tax_periods(year):
        st, en = tp["start"], tp["end"]
        inc = sum(p["net"] for p in payouts if p["status"] == "paid" and _in(payout_cash_date(p), st, en))
        ded = sum(x["total"] for x in expenses
                  if x["status"] == "paid" and x.get("deductible") and x.get("date") and _in(x["date"], st, en))
        ytd_inc += inc
        ytd_ded += ded
        ytd_liab = max(0.0, ytd_inc - ytd_ded) * rate
        due = ytd_liab - ytd_liab_prev
        ytd_liab_prev = ytd_liab
        paid_fed = sum(t["amount"] for t in tax_payments
                       if t["tax_year"] == year and t["period"] == tp["period"] and t["jurisdiction"] == "Federal")
        paid_ok = sum(t["amount"] for t in tax_payments
                      if t["tax_year"] == year and t["period"] == tp["period"] and t["jurisdiction"] == "Oklahoma")
        share_ok = state_rate / rate if rate else 0
        rows.append({
            "period": tp["period"], "label": tp["label"], "start": st.isoformat(), "end": en.isoformat(),
            "due_date": tp["due"].isoformat(), "income": inc, "deductible": ded, "net_income": inc - ded,
            "reserve_rule": inc * rate, "est_due": due, "est_due_federal": due * (1 - share_ok),
            "est_due_oklahoma": due * share_ok, "paid_federal": paid_fed, "paid_oklahoma": paid_ok,
            "remaining": due - paid_fed - paid_ok,
        })
    total_paid = sum(t["amount"] for t in tax_payments if t["tax_year"] == year)
    reserve_rule = ytd_inc * rate
    return {
        "year": year, "periods": rows, "income": ytd_inc, "deductible": ytd_ded,
        "net_income": ytd_inc - ytd_ded, "reserve_rule": reserve_rule,
        "est_liability": max(0.0, ytd_inc - ytd_ded) * rate, "paid": total_paid,
        "reserve_balance_should_be": reserve_rule - total_paid,
        "cushion_over_estimate": reserve_rule - max(0.0, ytd_inc - ytd_ded) * rate,
    }
