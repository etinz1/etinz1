# Prop Trading Journal

A local trading journal and dashboard for your prop accounts. You record everything by hand: every account's daily P&L, every payout, every purchase and every estimated tax payment.
The app then shows where you stand for any **week, month, quarter or year**, how close each account is to its drawdown floor, and **what to save for taxes after every payout**. Everything recalculates as soon as you save.

> All figures are **estimates** built from what you enter. The firm's dashboard is the source of truth for balances and rules, and a tax professional for taxes.
> Nothing here connects to a broker, copier or firm. It's manual entry only.

Built with Flask and SQLite, plus CSV and Excel exports. It runs entirely on your machine. Chart.js is bundled in `static/vendor/`.

## Run it locally

You need Python 3.10 or newer.

```bash
cd prop-tracker
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Then open **http://127.0.0.1:5000**. On later runs use `./run.sh` (macOS/Linux) or `run.bat` (Windows).
Your data is saved in `data/tracker.db`. **Back up that file**, because it is your journal. Run the tests with `pytest`.

## Accounts it starts with

| Account | Firm / program | Group | Starts as |
|---|---|---|---|
| TDY-1 … TDY-5 | Tradeify Select Daily 25k | 25k Fleet | Eval ($1,500 target, $1,000 EOD trailing DD) |
| MFFU-1, MFFU-2 | MFFU Rapid EOD 25k | 25k Fleet | Eval |
| APEX-50K | Apex PA 50k | Apex PA | **Active PA.** Enter its current balance and highest balance in Accounts |
| APEX-25K | Apex PA 25k | Apex PA | **Pending.** $99 activation is a planned expense; set status to *active* once activated |

You can add, edit or close accounts any time. Each account has its own rules: drawdown type and amount, eval target, buffer, buffer days, minimum payout, split, and daily loss limit.

## Tabs

| Tab | What it's for |
|---|---|
| **Dashboard** | Pick Week / Month / Quarter / Year / All and an account group. **Trading** cards: net P&L, green/red days, day and trade win rate, profit factor, average green/red day, best/worst day, max drawdown, rule adherence. **Cash & taxes** cards: payouts received and pending, expenses, net cash, *save for taxes*, *safe to spend*, after-tax take-home. Also four charts, a sub-period breakdown table, a per-account table, live account health, and alerts (danger accounts, eligible payouts, next tax due date). |
| **Journal** | Log a day. **Copy group** mode writes the same per-account result to every ticked account; **Single account** mode logs one. Optional fields: commissions, contracts, trades and wins/losses, intraday high and low P&L, session, setup, mistakes, followed-plan flag, notes. The entries table can be filtered, edited and deleted. |
| **Accounts** | One card per account: balance, drawdown floor, **cushion**, **stop-outs it can absorb**, risk level (SAFE / CAUTION / DANGER / BLOWN), buffer progress, withdrawable amount, lifetime P&L. A balance-vs-floor chart, and an editable rules table. |
| **Payouts & Tax** | Record payouts. The form shows *save $X for taxes, $Y is safe to spend* before you save. An "eligible right now" list pre-fills the form. The payout ledger lets you mark payouts paid or denied. **Estimated taxes** by IRS/Oklahoma period, with a federal 1040-ES vs Oklahoma OW-8-ES split, recorded tax payments, and *what should be in tax savings now*. |
| **Expenses & Copier** | Every purchase, marked paid or planned and deductible or not. Funding flow, totals by category, and the Tradesyncer 4-connection copy-group diagram. |
| **Dec Plan** | The December projection for the 25k fleet (5 eval days → 5 buffer days → payouts). Separate plan values for the eval, buffer and funded phases; funded has no consistency rule, so you can plan more there. Actuals come from the journal. Includes the Monte Carlo simulator. |
| **Rulebook** | Daily rule checklist, month adherence grid, bracket and sizing reference, never-blow-an-account rules. |
| **Settings** | Plan parameters, tax rates, risk thresholds, MNQ execution reference. |

## How the account ledger works (`tracker/ledger.py`)

- **Eval:** profit accumulates until the account's eval target is met (and the eval consistency limit, if you set one). The next traded day starts the **funded account fresh at its size**. Funded accounts have **no consistency rule**.
- **Buffer first:** the first *N* funded days (default 5) build the buffer, and no payout is eligible until they're done. After that, withdrawable = balance − (size + buffer). It's eligible once that is at least the firm's minimum.
- **Drawdown floor:** trailing = min(highest balance − max DD, size + $100); it locks at size + $100. Static floors don't move. For intraday-trailing accounts (Apex), the trail also follows the intraday high you log.
- **Never blow an account:** cushion = balance − floor, and stop-outs = cushion ÷ (one full −16.5 pt stop at your size, with commission). SAFE means 6 or more stop-outs, CAUTION 3–6, DANGER below 3. Both thresholds are in Settings. If a close, or a logged intraday low, touches the floor, the account is flagged BLOWN (estimate).
- **Opening date:** for accounts that already existed (APEX-50K), the ledger starts at the opening date with the opening balance and highest balance you enter. Earlier payouts still count for taxes.

## How taxes are estimated (`tracker/periods.py`)

- **Cash basis:** a payout counts on the date you receive it.
- **Reserve rule:** save 35.5% of every net payout. This is shown on each payout and in every period.
- **Estimated liability:** 35.5% × (payouts − deductible expenses), year-to-date. Each IRS period's "est. due" is the increase over the previous period. Due dates: **Apr 15 · Jun 15 · Sep 15 · Jan 15**.
- **Oklahoma share:** the Oklahoma portion of the 35.5% (default 4.75%, ⚠ verify) goes to OW-8-ES; the rest goes to federal 1040-ES.
- The $2,000 Apex PA payout is pre-loaded as **2026 income**. ⚠ Confirm its date and amount in the payout ledger.

## Exports

- **Excel workbook:** Settings, Journal, Payouts, Expenses, TaxPayments, **Tax**, **Periods** (weekly, monthly, quarterly and yearly summaries), Accounts snapshot, Plan, Plan Summary, Checklist, Copier. Tax, Periods, Payouts and Plan use **live formulas** (SUMIFS and so on), so editing a yellow cell recalculates the workbook. A test recalculates it in LibreOffice and checks it matches the app.
- **CSV:** journal, payouts, expenses, December plan, and the current dashboard period.

## Placeholders to check (⚠)

- Each firm's drawdown amount and type, buffer, minimum payout and split (Accounts tab). The Apex values are best guesses.
- Eval consistency limit (default 40%, eval only) and your MNQ commission (default $1.50 round-turn per contract).
- Oklahoma share of the tax rate, and the APEX-50K opening balance and highest balance.
