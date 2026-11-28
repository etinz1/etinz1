"""Pins the December 2026 plan numbers and checks the Excel formulas agree with the engine."""
import csv
import os
import shutil
import subprocess
import tempfile

import pytest

from tracker.config import DEFAULT_SETTINGS, trading_days
from tracker.engine import compute, kpis
from tracker.exporters import export_xlsx

S = dict(DEFAULT_SETTINGS)


def plan(overrides=None):
    days = [{"date": d.isoformat(), "planned": 300.0, "actual": None} for d in trading_days()]
    for date, val in (overrides or {}).items():
        next(d for d in days if d["date"] == date)["actual"] = val
    return days


def by_date(rows):
    return {r.date: r for r in rows}


def test_calendar_has_22_sessions_without_christmas():
    days = trading_days()
    assert len(days) == 22
    assert "2026-12-25" not in {d.isoformat() for d in days}
    assert days[0].isoformat() == "2026-12-01" and days[-1].isoformat() == "2026-12-31"


def test_plan_phases_and_lock():
    r = by_date(compute(plan(), S))
    assert r["2026-12-04"].status == "In Eval"
    assert r["2026-12-07"].status == "EVAL PASSED" and r["2026-12-07"].phase_cum == 1500
    assert r["2026-12-08"].phase == "Funded" and r["2026-12-08"].phase_cum == 300   # reset at day 6
    assert r["2026-12-11"].status == "Building Buffer" and r["2026-12-11"].funded_day == 4
    assert r["2026-12-14"].status == "LOCKED ($25,100)" and r["2026-12-14"].phase_cum == 1500
    assert r["2026-12-14"].funded_day == 5
    assert all(r[d].total_net == 0 for d in ("2026-12-08", "2026-12-11", "2026-12-14"))


def test_plan_payouts_match_spec():
    r = by_date(compute(plan(), S))
    # 5 eval days + 5 buffer days -> first payout on day 11 (Dec 15)
    assert r["2026-12-15"].tdy_gross_per_acct == 700 and r["2026-12-15"].tdy_net == pytest.approx(3150)
    assert r["2026-12-15"].mffu_gross_per_acct == 700 and r["2026-12-15"].mffu_net == pytest.approx(1260)
    assert r["2026-12-16"].tdy_net == pytest.approx(1350) and r["2026-12-16"].mffu_net == 0
    assert r["2026-12-17"].mffu_net == pytest.approx(1080)        # every two green days
    assert r["2026-12-15"].tax_reserve == pytest.approx((3150 + 1260) * 0.355)


def test_buffer_days_4_restores_original_timeline():
    r = by_date(compute(plan(), {**S, "buffer_days": 4}))
    assert r["2026-12-11"].status == "LOCKED ($25,100)"
    assert r["2026-12-14"].tdy_net == pytest.approx(1800)


def test_plan_month_totals():
    rows = compute(plan(), S)
    k = kpis(rows, S, 602.0)["projected"]
    assert k["tdy_net"] == pytest.approx(18000)
    assert k["mffu_net"] == pytest.approx(6660)
    assert k["total_net"] == pytest.approx(24660)
    assert k["tax_reserve"] == pytest.approx(24660 * 0.355)
    assert k["true_take_home"] == pytest.approx(24660 * 0.645 - 602)
    assert k["gross_fleet_pnl"] == pytest.approx(300 * 7 * 22)


def test_actual_loss_delays_eval_and_flags_breach():
    rows = by_date(compute(plan({"2026-12-02": -250.0}), S))
    assert rows["2026-12-02"].loss_breach
    assert rows["2026-12-07"].status == "In Eval"           # 300-250+300+300+300 = 950
    assert rows["2026-12-07"].remaining == pytest.approx(550)


def test_red_funded_day_blocks_payout_until_recovered():
    rows = by_date(compute(plan({"2026-12-15": -200.0}), S))
    assert rows["2026-12-15"].total_net == 0
    # Dec 16: cum 1300+300 = 1600 -> 500 above buffer -> Tradeify pays, MFFU pays exactly its $500 min
    assert rows["2026-12-16"].tdy_gross_per_acct == 500 and rows["2026-12-16"].mffu_gross_per_acct == 500


def _recalc_with_libreoffice(xlsx_path, outdir):
    """Convert each sheet to CSV with LibreOffice (forces formula evaluation)."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        pytest.skip("LibreOffice not installed")
    subprocess.run([soffice, "--headless", "--convert-to",
                    'csv:Text - txt - csv (StarCalc):44,34,76,1,,0,false,true,false,false,false,-1',
                    "--outdir", outdir, xlsx_path], check=True, capture_output=True, timeout=120)
    return outdir


def test_xlsx_formulas_match_engine():
    days = plan({"2026-12-02": -150.0, "2026-12-16": -200.0, "2026-12-21": 420.0})
    rows = compute(days, S)
    costs = [{"date": "2026-11-27", "category": "Evaluation", "description": "x", "qty": 1, "unit_cost": 602.0}]
    data = export_xlsx(S, days, costs, [], {}, {d["date"]: [] for d in days})
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "t.xlsx")
        with open(p, "wb") as f:
            f.write(data)
        _recalc_with_libreoffice(p, tmp)
        daily = os.path.join(tmp, "t-Daily.csv")
        if not os.path.exists(daily):
            pytest.skip("LibreOffice build lacks per-sheet CSV export")
        with open(daily, newline="") as f:
            sheet = list(csv.reader(f))
        num = lambda v: float(v.replace("$", "").replace(",", "")) if v not in ("", None) else 0.0  # noqa
        for r, line in zip(rows, sheet[1:]):
            assert line[11] == r.status, r.date
            assert num(line[8]) == pytest.approx(r.phase_cum), r.date
            assert num(line[15]) == pytest.approx(r.tdy_net), r.date
            assert num(line[18]) == pytest.approx(r.mffu_net), r.date
            assert num(line[20]) == pytest.approx(r.tax_reserve), r.date
        with open(os.path.join(tmp, "t-Summary.csv"), newline="") as f:
            summ = {row[0]: row[1] for row in csv.reader(f)}
        k = kpis(rows, S, 602.0)["projected"]
        assert num(summ["Total net payouts"]) == pytest.approx(k["total_net"])
        assert num(summ["True after-tax take-home"]) == pytest.approx(k["true_take_home"])
        assert num(summ["Locked buffer capital (left in accounts)"]) == pytest.approx(k["locked_buffer_capital"])
