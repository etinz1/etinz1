"""Default parameters for the December 2026 MNQ 25k fleet.

Every number here is editable from the Settings tab; these are only the seed
values written to the database on first run.
"""
from datetime import date, timedelta

YEAR, MONTH = 2026, 12
MARKET_HOLIDAYS = {date(2026, 12, 25)}          # Christmas (Friday)
HOLIDAY_ADJACENT = {date(2026, 12, 24), date(2026, 12, 31)}  # 9:30-11:00 ET focus


def trading_days(year: int = YEAR, month: int = MONTH) -> list[date]:
    """Weekdays in the month, excluding exchange holidays."""
    d = date(year, month, 1)
    out = []
    while d.month == month:
        if d.weekday() < 5 and d not in MARKET_HOLIDAYS:
            out.append(d)
        d += timedelta(days=1)
    return out


DEFAULT_SETTINGS = {
    # --- Daily plan -------------------------------------------------------
    "planned_net_per_acct": 300.0,       # default planned net / account / session
    "daily_max_loss": 200.0,             # hard lockout per account
    "gross_target_low": 305.0,
    "gross_target_high": 310.0,
    # --- Phase rules (shared by all 7 accounts) --------------------------
    "eval_target": 1500.0,               # eval profit target per account
    "consistency_limit_pct": 40.0,       # max single day as % of eval profit; SET TO YOUR FIRM'S RULE
    "buffer_days": 5,                    # funded sessions spent building buffer before any payout
    "buffer_required": 1100.0,           # funded buffer that must stay in the account
    "lock_threshold": 1200.0,            # funded profit that locks the trailing floor
    "lock_floor": 25100.0,               # locked drawdown floor
    "starting_balance": 25000.0,
    # --- Firms ------------------------------------------------------------
    "tdy_accounts": 5,
    "tdy_min_withdrawal": 250.0,
    "tdy_split": 0.90,
    "mffu_accounts": 2,
    "mffu_min_withdrawal": 500.0,
    "mffu_split": 0.90,
    # --- Tax --------------------------------------------------------------
    "tax_rate": 0.355,                   # 1099 reserve (federal + Oklahoma + SE)
    # --- MNQ execution reference ----------------------------------------
    "mnq_point_value": 2.0,
    "contracts": 3,
    "contracts_min": 2,
    "contracts_max": 4,
    "commission_rt_per_contract": 1.50,  # round-turn per MNQ contract; SET TO YOUR ACTUAL RATE
    "stop_pts": 16.5,
    "breakeven_trigger_pts": 25.0,
    "breakeven_offset_pts": 1.0,
    "take_profit_pts": 51.0,
    # --- Capital / funding context ---------------------------------------
    "apex_payout_source": 2000.0,
    "personal_take_home": 1000.0,
    "prop_allocation": 1000.0,
    "apex_pa_daily_pace": 600.0,         # context only, never mixed into 25k math
}

DEFAULT_COSTS = [
    # (date, category, description, qty, unit_cost)
    ("2026-11-27", "Evaluation", "Tradeify Select Daily 25k (5 accounts, $0 activation)", 1, 329.00),
    ("2026-11-27", "Evaluation", "MFFU Rapid EOD 25k ($87 each, $0 activation)", 2, 87.00),
    ("2026-12-01", "Copier", "Tradesyncer Pro - 4 connections (Dec 2026)", 1, 99.00),
]

DEFAULT_CONNECTIONS = [
    # (slot, label, accounts, copy_group, role)
    (1, "Apex PA #1", 1, "A - Apex PA (isolated)", "Leader"),
    (2, "Apex PA #2", 1, "A - Apex PA (isolated)", "Follower"),
    (3, "Tradeify Select Daily 5x", 5, "B - 25k MNQ fleet", "Leader (acct 1) + 4 followers"),
    (4, "MFFU Rapid EOD 2x", 2, "B - 25k MNQ fleet", "Followers"),
]

CHECKLIST_ITEMS = [
    ("mnq_only", "MNQ only, 2-4 contracts (3 = sweet spot)"),
    ("bracket", "ATM loaded: -16.5 pt stop / +25 pt BE (+1 offset) / +51 pt TP"),
    ("copier", "Copier groups verified: Apex PA isolated from 25k group"),
    ("session", "Traded only in plan window (NY AM 9:30-11:30 ET, London, or 5 PM CT open)"),
    ("target_stop", "Stopped for the day at +$300 net / account"),
    ("loss_lockout", "Respected -$200 hard lockout per account"),
    ("two_losses", "Max 2 consecutive losses, then done"),
    ("flat", "Flat before 4:10 PM ET"),
    ("holiday_window", "Holiday-adjacent day: 9:30-11:00 ET focus only"),
    ("logged", "Logged actual net in tracker"),
]
HOLIDAY_ONLY_ITEMS = {"holiday_window"}
