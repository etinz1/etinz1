"""December plan engine: pins the plan numbers."""
import pytest

from tracker.config import DEFAULT_SETTINGS, trading_days
from tracker.engine import compute, kpis

S = dict(DEFAULT_SETTINGS)


def plan(actuals=None, overrides=None):
    days = [{"date": d.isoformat(), "planned_override": None, "actual": None} for d in trading_days()]
    for dt, v in (actuals or {}).items():
        next(d for d in days if d["date"] == dt)["actual"] = v
    for dt, v in (overrides or {}).items():
        next(d for d in days if d["date"] == dt)["planned_override"] = v
    return days


def by_date(rows):
    return {r.date: r for r in rows}


def test_calendar_has_22_sessions_without_christmas():
    days = trading_days()
    assert len(days) == 22 and "2026-12-25" not in {d.isoformat() for d in days}


def test_plan_5_eval_days_then_5_buffer_days():
    r = by_date(compute(plan(), S))
    assert r["2026-12-07"].status == "EVAL PASSED" and r["2026-12-07"].phase_cum == 1500
    assert r["2026-12-08"].phase == "Funded" and r["2026-12-08"].phase_cum == 300
    assert r["2026-12-11"].status == "Building Buffer" and r["2026-12-11"].funded_day == 4
    assert r["2026-12-14"].status == "LOCKED ($25,100)" and r["2026-12-14"].funded_day == 5
    assert all(r[d].total_net == 0 for d in ("2026-12-08", "2026-12-11", "2026-12-14"))


def test_plan_payouts():
    r = by_date(compute(plan(), S))
    assert r["2026-12-15"].tdy_net == pytest.approx(3150) and r["2026-12-15"].mffu_net == pytest.approx(1260)
    assert r["2026-12-16"].tdy_net == pytest.approx(1350) and r["2026-12-16"].mffu_net == 0
    assert r["2026-12-17"].mffu_net == pytest.approx(1080)


def test_plan_month_totals():
    k = kpis(compute(plan(), S), S, 602.0)["projected"]
    assert k["total_net"] == pytest.approx(24660)
    assert k["true_take_home"] == pytest.approx(24660 * 0.645 - 602)


def test_funded_phase_plan_can_be_higher():
    r = by_date(compute(plan(), {**S, "planned_net_funded": 400.0}))
    assert r["2026-12-14"].planned == 300          # still buffer phase
    assert r["2026-12-15"].planned == 400          # after the buffer: no consistency rule
    assert r["2026-12-15"].tdy_gross_per_acct == 800


def test_override_and_actual_take_priority():
    r = by_date(compute(plan(actuals={"2026-12-02": -250.0}, overrides={"2026-12-03": 0.0}), S))
    assert r["2026-12-02"].loss_breach and r["2026-12-03"].effective == 0
    assert r["2026-12-07"].status == "In Eval"


def test_buffer_days_4_restores_original_timeline():
    r = by_date(compute(plan(), {**S, "buffer_days": 4}))
    assert r["2026-12-11"].status == "LOCKED ($25,100)" and r["2026-12-14"].tdy_net == pytest.approx(1800)
