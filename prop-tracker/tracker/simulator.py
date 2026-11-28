"""Monte Carlo scenario simulator — runs random win/loss sequences through the real engine."""
from __future__ import annotations

import random
import statistics

from .config import trading_days
from .engine import compute


def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    k = (len(v) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def simulate(settings: dict, win_rate: float, trading_day_count: int,
             avg_win: float, avg_loss: float, runs: int = 2000,
             seed: int | None = 42, total_costs: float = 0.0) -> dict:
    """win_rate in 0-1; avg_loss is a positive number (e.g. 200)."""
    all_days = trading_days()
    trading_day_count = max(1, min(trading_day_count, len(all_days)))
    dates = [d.isoformat() for d in all_days[:trading_day_count]]
    rng = random.Random(seed)
    runs = max(1, min(int(runs), 20000))
    if win_rate >= 1.0:
        runs = 1  # deterministic

    nets, after_tax, take_home = [], [], []
    passed = locked = 0
    pass_days, first_payout_days = [], []
    for _ in range(runs):
        days = [{"date": d, "planned_override": 0.0,
                 "actual": avg_win if rng.random() < win_rate else -abs(avg_loss)}
                for d in dates]
        rows = compute(days, settings)
        tot = sum(r.total_net for r in rows)
        nets.append(tot)
        after_tax.append(tot * (1 - settings["tax_rate"]))
        take_home.append(tot * (1 - settings["tax_rate"]) - total_costs)
        p = next((r.day_num for r in rows if r.status == "EVAL PASSED"), None)
        if p:
            passed += 1
            pass_days.append(p)
        if any(r.locked for r in rows):
            locked += 1
        fp = next((r.day_num for r in rows if r.total_net > 0), None)
        if fp:
            first_payout_days.append(fp)

    return {
        "runs": runs,
        "win_rate": win_rate,
        "trading_days": trading_day_count,
        "expected_day_ev": win_rate * avg_win - (1 - win_rate) * abs(avg_loss),
        "p_eval_pass": passed / runs,
        "p_buffer_lock": locked / runs,
        "p_any_payout": len(first_payout_days) / runs,
        "median_pass_day": statistics.median(pass_days) if pass_days else None,
        "median_first_payout_day": statistics.median(first_payout_days) if first_payout_days else None,
        "net_payout": {"p10": _pct(nets, .10), "median": _pct(nets, .5), "p90": _pct(nets, .90),
                       "mean": statistics.fmean(nets)},
        "after_tax": {"p10": _pct(after_tax, .10), "median": _pct(after_tax, .5),
                      "p90": _pct(after_tax, .90)},
        "take_home_after_costs": {"p10": _pct(take_home, .10), "median": _pct(take_home, .5),
                                  "p90": _pct(take_home, .90)},
    }
