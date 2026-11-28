"""Default parameters, account roster and seed data.

Every value here is editable in the app (Settings / Accounts / Expenses tabs);
these are only written to the database on first run. All money figures are
ESTIMATES. Verify firm rules and tax rates yourself.
"""
from datetime import date, timedelta

YEAR, MONTH = 2026, 12
MARKET_HOLIDAYS = {date(2026, 12, 25), date(2027, 1, 1)}
HOLIDAY_ADJACENT = {date(2026, 12, 24), date(2026, 12, 31)}  # 9:30-11:00 ET focus

GROUP_FLEET = "25k Fleet"
GROUP_APEX = "Apex PA"
GROUP_SHARED = "Shared"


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
    # --- December plan (projection model for the 25k fleet) ---------------
    "planned_net_eval": 300.0,           # planned net / account / day while in eval
    "planned_net_buffer": 300.0,         # ... while building the funded buffer
    "planned_net_funded": 300.0,         # ... after the buffer is built (no consistency rule when funded)
    "daily_max_loss": 200.0,             # hard lockout per account
    "gross_target_low": 305.0,
    "gross_target_high": 310.0,
    "eval_target": 1500.0,
    "consistency_limit_pct": 40.0,       # EVAL ONLY: best day as % of eval profit; SET TO YOUR FIRM'S RULE (0 = none)
    "buffer_days": 5,
    "buffer_required": 1100.0,
    "lock_threshold": 1200.0,
    "lock_floor": 25100.0,
    "starting_balance": 25000.0,
    "tdy_accounts": 5,
    "tdy_min_withdrawal": 250.0,
    "tdy_split": 0.90,
    "mffu_accounts": 2,
    "mffu_min_withdrawal": 500.0,
    "mffu_split": 0.90,
    # --- Taxes (estimates) --------------------------------------------------
    "tax_rate": 0.355,                   # total reserve on every net payout (federal + SE + Oklahoma)
    "state_tax_rate": 0.0475,            # portion of tax_rate that goes to Oklahoma (OW-8-ES); VERIFY
    # --- Risk monitor --------------------------------------------------------
    "risk_safe_stopouts": 6,             # cushion >= this many full stop-outs = SAFE
    "risk_danger_stopouts": 3,           # cushion < this many stop-outs = DANGER
    # --- MNQ execution reference ---------------------------------------------
    "mnq_point_value": 2.0,
    "contracts": 3,
    "contracts_min": 2,
    "contracts_max": 4,
    "commission_rt_per_contract": 1.50,  # round-turn per MNQ contract; SET TO YOUR ACTUAL RATE
    "stop_pts": 16.5,
    "breakeven_trigger_pts": 25.0,
    "breakeven_offset_pts": 1.0,
    "take_profit_pts": 51.0,
    # --- Capital / funding context -------------------------------------------
    "apex_payout_source": 2000.0,
    "personal_take_home": 1000.0,
    "prop_allocation": 1000.0,
    "apex_pa_daily_pace": 600.0,
}

# Account rule templates. VERIFY drawdown / buffer / min-withdrawal / split with each firm.
_TDY = dict(firm="Tradeify", program="Select Daily 25k", group_name=GROUP_FLEET, size=25000.0,
            start_phase="eval", drawdown_type="EOD trailing", max_drawdown=1000.0, eval_target=1500.0,
            buffer_required=1100.0, buffer_days=5, min_withdrawal=250.0, split=0.90,
            daily_loss_limit=200.0, copier_conn=3, purchase_date="2026-11-27", status="active")
_MFFU = dict(_TDY, firm="MFFU", program="Rapid EOD 25k", min_withdrawal=500.0, copier_conn=4)

DEFAULT_ACCOUNTS = (
    [dict(_TDY, name=f"TDY-{i}") for i in range(1, 6)]
    + [dict(_MFFU, name=f"MFFU-{i}") for i in range(1, 3)]
    + [
        dict(name="APEX-50K", firm="Apex", program="PA 50k", group_name=GROUP_APEX, size=50000.0,
             start_phase="funded", drawdown_type="intraday trailing", max_drawdown=2500.0, eval_target=0.0,
             buffer_required=2600.0, buffer_days=0, min_withdrawal=500.0, split=1.0, daily_loss_limit=0.0,
             copier_conn=1, purchase_date="", status="active", opening_date="2026-11-27",
             notes="Already activated. Enter its balance and highest balance as of the opening date."),
        dict(name="APEX-25K", firm="Apex", program="PA 25k", group_name=GROUP_APEX, size=25000.0,
             start_phase="funded", drawdown_type="intraday trailing", max_drawdown=1500.0, eval_target=0.0,
             buffer_required=1600.0, buffer_days=0, min_withdrawal=500.0, split=1.0, daily_loss_limit=0.0,
             copier_conn=2, purchase_date="", status="pending",
             notes="Not activated yet ($99 activation). Set status to active once activated."),
    ]
)

DEFAULT_EXPENSES = [
    # (date, category, vendor, description, group, account, qty, unit_cost, status, deductible)
    ("2026-11-27", "Evaluation", "Tradeify", "Select Daily 25k x5 (Black Friday, $0 activation)", GROUP_FLEET, None, 1, 329.00, "paid", 1),
    ("2026-11-27", "Evaluation", "MFFU", "Rapid EOD 25k x2 ($87 each, $0 activation)", GROUP_FLEET, None, 2, 87.00, "paid", 1),
    ("2026-12-01", "Copier", "Tradesyncer", "Tradesyncer Pro, 4 connections (Dec 2026)", GROUP_SHARED, None, 1, 99.00, "planned", 1),
    ("2026-12-01", "Activation", "Apex", "Apex PA 25k activation fee", GROUP_APEX, "APEX-25K", 1, 99.00, "planned", 1),
]

DEFAULT_PAYOUTS = [
    # (date, account, gross, net, status, notes)
    ("2026-11-26", "APEX-50K", 2000.00, 2000.00, "paid",
     "Funded the prop allocation. CONFIRM date and gross/net. Taxable 2026 income."),
]

DEFAULT_CONNECTIONS = [
    (1, "Apex PA 50k", 1, "A - Apex PA (isolated)", "Leader"),
    (2, "Apex PA 25k (pending activation)", 1, "A - Apex PA (isolated)", "Follower"),
    (3, "Tradeify Select Daily 5x", 5, "B - 25k MNQ fleet", "Leader (acct 1) + 4 followers"),
    (4, "MFFU Rapid EOD 2x", 2, "B - 25k MNQ fleet", "Followers"),
]

EXPENSE_CATEGORIES = ["Evaluation", "Activation", "Reset", "Copier", "Data/Platform", "Software",
                      "Education", "Hardware", "Internet", "Other"]
SESSIONS = ["NY AM", "London", "Globex open", "NY PM", "Other"]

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
    ("logged", "Logged every account's P&L in the journal"),
]
HOLIDAY_ONLY_ITEMS = {"holiday_window"}
