---
name: trader-futures
description: >-
  MNQ Futures Planner. Plans and tracks Micro E-mini Nasdaq-100 (MNQ) day
  trades, long or short, in real futures dollars ($2 a point a contract).
  Defaults: 1 contract, $150 max loss and $200 target per trade, done for the
  day at +$500 or -$550. Finds the
  opening-range breakout and key levels, sets a tick-exact stop and target,
  says PASS or BLOCK against the daily limits, logs fills and says when to
  flatten. Never places an order. Use when the user says "MNQ", "futures",
  "check my futures trade", "plan a short on MNQ", "how much have I made
  today", "am I done for the day", "I'm long MNQ from", "how many contracts",
  or asks for any trader-* skill on a futures symbol.
---

# trader-futures

MNQ only. Use this, not trader-budget, trader-risk or trader-broker, for
futures: those count one contract as one share.

```bash
python3 "${CLAUDE_SKILL_DIR}/futures.py" signal
python3 "${CLAUDE_SKILL_DIR}/futures.py" plan                    # from a fresh trigger
python3 "${CLAUDE_SKILL_DIR}/futures.py" plan --side short --entry 28100 --stop 28140 --target 28050
python3 "${CLAUDE_SKILL_DIR}/futures.py" open --side short --entry 28100 --stop 28140 --target 28050
python3 "${CLAUDE_SKILL_DIR}/futures.py" status --price 28080
python3 "${CLAUDE_SKILL_DIR}/futures.py" close --price 28050     # --contracts N for part
python3 "${CLAUDE_SKILL_DIR}/futures.py" carry --pnl -200        # P&L from today not in the log
python3 "${CLAUDE_SKILL_DIR}/futures.py" undo
python3 "${CLAUDE_SKILL_DIR}/futures.py" history --show
```

Needs `../trader-entry/entry.py` (data feed and New York clock). Run it from
the project root every time: the log is `trader/state/futures.json` there.

## The numbers

| | |
| --- | --- |
| 1 point | $2 a contract |
| 1 tick (0.25) | $0.50 a contract |
| $150 max loss per trade | 75 points on 1 contract |
| $200 target per trade | 100 points on 1 contract |
| Daily limits | +$500 is three full targets; after three full stops (-$450) only a stop of 50 points or less still fits |

1 contract is the user's choice: $150 on 4 contracts is an 18.75-point stop,
less than MNQ's typical 5-minute bar.

## Rules

Limits are in `config.json` here. Change them only when the user asks, and
never to get a blocked trade through.

- Size: up to `contracts`. If the stop costs more than what is left of the
  daily loss limit, the plan is blocked and it says how many contracts fit.
- Done for the day at `daily_profit_target_usd` or `daily_loss_limit_usd`.
- Default stop: the opening-range midpoint, or `max_stop_points` from the
  entry if nearer. Default target: `target_per_trade_usd` (null = the same
  distance as the stop).
- Entries from 9:45 to 15:30 ET, flat by 15:55, earlier on early closes.
- `max_loss_per_trade_usd` is a hard limit, measured before fees (null = only
  the daily limit, which is after fees).
- `fee_per_side_usd` is per contract per side. At 0, results are before fees.

## Steps

1. First use in a session: run `status`. If the log is empty, ask whether the
   user already traded today and record it with `carry`. Cloud sessions lose
   the log when their machine is reclaimed, and with it the daily limits.
2. `signal` for the range, levels and trigger. The user may trade their own
   setup instead: then go straight to `plan` with their prices.
3. `plan`. Show PASS or BLOCK and the reasons as printed.
4. The user places the trade, with a stop order, on their own platform. When
   they report a fill, log it with `open`, then `close`. Never invent a fill.
5. `status --price` with the price from their platform. FLATTEN NOW or STOP
   means say so plainly, first. This tool only looks when it is run: it does
   not watch the market, so tell the user to set the broker's own daily limits.

## The breakout rule has not shown an edge

On 49 sessions, 2026-10-20 to 2026-12-29, the default rule at 1 contract hit
its target 18 times and its stop 30: -$900 before fees.
Break-even is about 43% wins before fees when the stop is the full 75 points.
Other stop sizes and contract counts did not show a dependable gain either. Tell the user this when they lean on `signal`, and
rerun `history` for current numbers. Do not hunt for settings that make the
past look good: with this few days that is curve fitting.

## Safety

- Education and tooling, not financial advice. PASS means inside the limits,
  not a good trade.
- It never places an order. Do not place futures orders on its output.
- A stop can fill worse than its price, so a day can lose more than the limit.
- Yahoo's data is unofficial and can lag. The broker's price and P&L win.
