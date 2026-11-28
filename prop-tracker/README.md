# MNQ 25k Fleet Tracker: December 2026

A local dashboard and tracker for the 7-account MNQ fleet: 5× Tradeify Select Daily 25k and 2× MFFU Rapid EOD 25k.
It runs on Flask with SQLite and has CSV and Excel exports. Everything runs on your own machine with no outside services. Chart.js is bundled in `static/vendor/`.

## Run it locally

You need Python 3.10 or newer.

```bash
cd prop-tracker
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Then open **http://127.0.0.1:5000**.

On later runs, start it with `./run.sh` on macOS/Linux or `run.bat` on Windows. Set `PORT=5055` to use a different port.
Your data is saved in `data/tracker.db`. Delete that file to reset everything to the default $300/day plan.

Run the tests with `pytest`. The Excel formula check needs LibreOffice and is skipped if it isn't installed.

## Project layout

```
prop-tracker/
├── app.py                 Flask routes (JSON API + exports)
├── tracker/
│   ├── config.py          Default parameters, Dec 2026 calendar, checklist items, seed costs/connections
│   ├── engine.py          Calculation engine; every number comes from here
│   ├── simulator.py       Monte Carlo win-rate scenarios (uses the same engine)
│   ├── service.py         Builds the full app state
│   ├── db.py              SQLite persistence
│   └── exporters.py       CSV (values) and XLSX (live formulas)
├── templates/index.html   Single-page UI
├── static/                app.js, style.css, vendor/chart.umd.js
├── tests/                 Engine, API and Excel-formula checks
└── data/                  tracker.db (created on first run, git-ignored)
```

## Tabs

| Tab | What it does |
|---|---|
| **Dashboard** | KPI cards (gross P&L, locked buffer capital, net payouts by firm, 35.5% tax reserve, true after-tax take-home), with a toggle between **month-end projection** and **realized to date**. Four charts and the win-rate scenario simulator. |
| **Daily Tracker** | All 22 sessions (Dec 25 skipped). Type into **Actual Net / Acct** and every column recalculates immediately. A blank cell uses the planned value. You can also edit planned values and notes. |
| **Costs & Copier** | Cost ledger (add, edit, delete), the $2,000 → $1,000 / $1,000 funding flow, the remaining prop reserve, and the Tradesyncer Pro 4-connection copy-group diagram showing Apex PA isolated from the 25k group. |
| **Rulebook** | Daily rule checklist (the holiday-window item appears only on Dec 24 and Dec 31), a month adherence grid, the bracket/ATM dollar reference, the 2–4 MNQ sizing table, and the session rules. |
| **Settings** | Every parameter. The app and the Excel export both read from these values. |

## How the math works (`tracker/engine.py`)

All 7 accounts are copier-mirrored, so they all get the same per-account net.

1. **Eval:** cumulative profit builds until it reaches **$1,500**. That day shows `EVAL PASSED`.
2. **Sim Funded** starts at the next session, and cumulative phase profit **resets to 0**. The first **5 funded sessions** (`buffer_days`) are the buffer phase: status `Building Buffer`, no withdrawals. After the 5th buffer day, once funded profit is at least **$1,200**, it shows `LOCKED ($25,100)` and never goes back.
3. **Payouts** are calculated per firm, only on green funded days after the buffer phase. Withdrawable = funded profit − $1,100 buffer − amount already withdrawn. If that's at least the firm's minimum (Tradeify $250, MFFU $500), the full amount is requested.
   Net payout = gross × 90% × number of accounts.
4. **Tax reserve** = 35.5% of net payouts. **True take-home** = net payouts − tax − costs.

With the default $300/day plan this gives your numbers exactly:

| Milestone | Date | Amount |
|---|---|---|
| Eval passed (5 days) | Dec 7 | $1,500 per account |
| Buffer built and locked (5 days) | Dec 14 | $1,500 per account |
| First Tradeify payout | Dec 15 | $3,150 net (5 × $700 × 90%) |
| Each later Tradeify green day | | $1,350 net |
| First MFFU payout | Dec 15 | $1,260 net (2 × $700 × 90%) |
| Each later MFFU payout (every 2 green days) | | $1,080 net |
| Month total | | $24,660 net · $8,754.30 tax reserve · $15,303.70 true take-home after $602 in costs |

Losses work as you'd expect. A red eval day pushes back the pass date. A red funded day blocks payouts until the balance is back above buffer plus the firm's minimum. Any day below −$200 is flagged `BREACH`.

## Exports

- **CSV** (`⬇ CSV`) is the computed daily table as plain values, with a totals row.
- **Excel** (`⬇ Excel`) is a workbook with the sheets *Settings, Summary, Daily, Costs, Checklist, Copier*. Every calculated cell is a **live formula** that reads named cells on the Settings sheet (`S_eval_target`, `S_tax_rate`, …).
  Change an *Actual Net/Acct* cell (yellow) or any setting in Excel and the whole workbook recalculates. A test recalculates the workbook in LibreOffice and checks it matches the engine.

## Placeholders to set yourself (marked ⚠ in the app)

- **Consistency limit %** defaults to 40%. Set it to your firm's current eval consistency rule.
- **Commission RT / contract** defaults to $1.50. Set it to your actual MNQ round-turn commission so the bracket net values are right.
- Firm rules change often. Check the buffer, minimum withdrawals and split against Tradeify's and MFFU's current terms before you rely on the numbers.

The **Apex PA** accounts appear only as the funding source and as copy group A. They are never included in the 25k fleet's P&L or payout formulas.
