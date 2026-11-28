"""Per-account ledger, period reports and tax estimates."""
from datetime import date

import pytest

from tracker.config import DEFAULT_ACCOUNTS, DEFAULT_SETTINGS
from tracker.ledger import compute_account, stop_cost
from tracker.periods import build_report, period_range, tax_summary

S = dict(DEFAULT_SETTINGS)
TDY = {**DEFAULT_ACCOUNTS[0], "id": 1, "opening_balance": None, "opening_hwm": None, "lock_offset": 100}
APEX = {**DEFAULT_ACCOUNTS[7], "id": 8, "opening_balance": None, "opening_hwm": None, "lock_offset": 100}
DAYS = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09",
        "2026-12-10", "2026-12-11", "2026-12-14", "2026-12-15", "2026-12-16"]


def ents(vals, aid=1):
    return [{"date": d, "account_id": aid, "net_pnl": v, "commissions": 0, "trades": 2, "wins": 1, "losses": 1}
            for d, v in zip(DAYS, vals)]


def test_eval_pass_then_fresh_funded_account_and_lock():
    st = compute_account(TDY, ents([300] * 10), [], S)
    assert st["passed_on"] == "2026-12-07" and st["phase"] == "funded"
    assert st["balance"] == 26500 and st["funded_days"] == 5
    assert st["floor"] == 25100 and st["locked"]
    assert st["withdrawable"] == 400 and st["eligible"]
    assert st["label"].startswith("Funded · LOCKED")


def test_buffer_days_block_payout_eligibility():
    st = compute_account(TDY, ents([300] * 9), [], S)       # 4 funded days only
    assert st["funded_days"] == 4 and not st["eligible"] and "Building buffer 4/5" in st["label"]


def test_payout_reduces_balance_and_eligibility():
    pays = [{"date": "2026-12-15", "account_id": 1, "gross": 700, "net": 630, "status": "paid"}]
    st = compute_account(TDY, ents([300] * 11), pays, S)
    assert st["balance"] == 26800 - 700 and st["withdrawable"] == 0


def test_drawdown_risk_and_blown_detection():
    st = compute_account(TDY, ents([-200, -200, -200]), [], S)
    assert st["cushion"] == 400 and st["risk"] == "CAUTION"            # 3.9 stop-outs
    st = compute_account(TDY, ents([-200, -200, -200, -200]), [], S)
    assert st["cushion"] == 200 and st["risk"] == "DANGER"
    st = compute_account(TDY, ents([-200, -200, -200, -200, -200]), [], S)
    assert st["risk"] == "BLOWN" and st["blown_on"] == "2026-12-07"


def test_intraday_low_touching_floor_is_flagged():
    e = ents([100])
    e[0]["low_pnl"] = -1000
    assert compute_account(TDY, e, [], S)["risk"] == "BLOWN"


def test_eval_consistency_delays_pass():
    st = compute_account(TDY, ents([900, 300, 300]), [], {**S, "consistency_limit_pct": 40})
    assert st["passed_on"] is None                     # 900/1500 = 60% > 40%
    st = compute_account(TDY, ents([900, 300, 300, 300]), [], {**S, "consistency_limit_pct": 40})
    assert st["eval_consistency_pct"] == pytest.approx(900 / 1800 * 100) and st["passed_on"] is None


def test_apex_opening_date_ignores_earlier_payout():
    pays = [{"date": "2026-11-26", "account_id": 8, "gross": 2000, "net": 2000, "status": "paid"}]
    st = compute_account({**APEX, "opening_balance": 53000.0, "opening_hwm": 53500.0}, [], pays, S)
    assert st["balance"] == 53000 and st["floor"] == 50100 and st["locked"]
    assert st["withdrawable"] == 400 and not st["eligible"]          # < $500 min


def test_stop_cost():
    assert stop_cost(S) == pytest.approx(16.5 * 2 * 3 + 1.5 * 3)


def test_period_ranges():
    assert period_range("week", date(2026, 12, 3))[:2] == (date(2026, 11, 30), date(2026, 12, 6))
    assert period_range("quarter", date(2026, 11, 28))[2] == "Q4 2026"


def test_report_and_tax():
    accounts = [TDY]
    e = ents([300, -200, 300])
    pays = [{"date": "2026-12-15", "paid_date": "2026-12-16", "account_id": 1, "gross": 1000, "net": 900,
             "status": "paid"}]
    exps = [{"date": "2026-11-27", "category": "Evaluation", "total": 329.0, "status": "paid", "deductible": 1,
             "group_name": "25k Fleet", "account_id": None}]
    rep = build_report("month", date(2026, 12, 10), "all", e, pays, exps, accounts, S, {})
    st = rep["stats"]
    assert st["net_pnl"] == 400 and st["green_days"] == 2 and st["red_days"] == 1
    assert st["payouts_net"] == 900 and st["tax_reserve"] == pytest.approx(900 * 0.355)
    assert st["max_drawdown"] == -200 and len(rep["breakdown"]) == 5
    tax = tax_summary(2026, pays, exps, [{"tax_year": 2026, "period": 4, "jurisdiction": "Federal", "amount": 100}], S)
    p4 = tax["periods"][3]
    assert p4["income"] == 900 and p4["deductible"] == 329
    assert p4["est_due"] == pytest.approx((900 - 329) * 0.355)
    assert p4["est_due_oklahoma"] == pytest.approx((900 - 329) * 0.0475)
    assert p4["remaining"] == pytest.approx((900 - 329) * 0.355 - 100)
    assert tax["reserve_balance_should_be"] == pytest.approx(900 * 0.355 - 100)


def test_misdated_payout_before_funding_is_carried_into_funded_balance():
    pays = [{"date": "2026-11-28", "account_id": 1, "gross": 400, "net": 360, "status": "paid"}]
    st = compute_account(TDY, ents([300] * 10), pays, S)
    assert st["balance"] == 26100 and st["withdrawable"] == 0
