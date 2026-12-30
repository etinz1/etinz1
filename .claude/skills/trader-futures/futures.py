#!/usr/bin/env python3
"""MNQ (Micro E-mini Nasdaq-100) day-trading planner. Standard library only.
It never places an order and never talks to a broker.

    python3 futures.py signal                    # opening-range breakout, long or short, plus key levels
    python3 futures.py plan                      # stop, target, dollars, PASS or BLOCK (from the signal)
    python3 futures.py plan --side short --entry 28100 --stop 28140 --target 28050
    python3 futures.py open --side long --entry 28100.25 --stop 28060 --target 28140.5
    python3 futures.py close --price 28140.5     # log the exit; --contracts N for part of it
    python3 futures.py status --price 28120      # the day so far: OK, STOP or FLATTEN NOW
    python3 futures.py carry --pnl -200          # P&L made today that is not in this log
    python3 futures.py undo                      # take back the last logged entry
    python3 futures.py history                   # the default rule over the last ~58 days

1 point = $2 a contract, 1 tick = 0.25 = $0.50. Limits are in config.json next
to this file. The log is trader/state/futures.json in the current folder. A
trading day runs 6 PM to 5 PM New York time, as at the CME.

Bars and the New York clock come from ../trader-entry/entry.py (Yahoo's free
MNQ=F chart: unofficial, can lag).

Exit codes: signal 0 = a fresh trigger; plan 0 = PASS; status 0 = OK; else 1.
"""

import argparse
import datetime as dt
import importlib.util
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "trader_entry", os.path.join(HERE, "..", "trader-entry", "entry.py"))
E = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(E)

SYMBOL, YAHOO = "MNQ", "MNQ=F"
POINT_USD, TICK = 2.0, 0.25
STEP = 300                      # 5-minute bars
LAG_WARN = 600                  # seconds the feed may trail before a warning
STATE = os.path.join("trader", "state", "futures.json")


class FuturesError(Exception):
    pass


def money(x):
    return "%s$%s" % ("-" if x < 0 else "", format(abs(x), ",.2f"))


def on_tick(p):
    return abs(p / TICK - round(p / TICK)) < 1e-6


def tick_down(p):
    return math.floor(p / TICK + 1e-9) * TICK


def tick_up(p):
    return math.ceil(p / TICK - 1e-9) * TICK


def sign(side):
    return 1 if side == "long" else -1


# ------------------------------------------------------------ config and log

def load_config(path):
    try:
        with open(path, encoding="utf-8") as fh:
            c = json.load(fh)
    except (OSError, ValueError) as e:
        raise FuturesError("could not read %s: %s" % (path, e))

    def num(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)

    if not isinstance(c, dict):
        raise FuturesError("%s must hold a JSON object" % path)
    if type(c.get("contracts")) is not int or c["contracts"] < 1:
        raise FuturesError("config: contracts must be a whole number of 1 or more")
    for k in ("daily_profit_target_usd", "daily_loss_limit_usd"):
        if not num(c.get(k)) or c[k] <= 0:
            raise FuturesError("config: %s must be a number above 0" % k)
    for k in ("min_reward_risk", "fee_per_side_usd"):
        if not num(c.get(k)) or c[k] < 0:
            raise FuturesError("config: %s must be 0 or more" % k)
    m = c.get("max_loss_per_trade_usd")
    if m is not None and (not num(m) or m <= 0):
        raise FuturesError("config: max_loss_per_trade_usd must be null or above 0")
    m = c.get("target_per_trade_usd")
    if m is not None and (not num(m) or m <= 0):
        raise FuturesError("config: target_per_trade_usd must be null or above 0")
    m = c.get("max_stop_points")
    if m is not None and (not num(m) or m < TICK or not on_tick(m)):
        raise FuturesError("config: max_stop_points must be null or a multiple of 0.25")
    if type(c.get("or_minutes")) is not int or c["or_minutes"] < 5 or c["or_minutes"] % 5:
        raise FuturesError("config: or_minutes must be a multiple of 5")
    for k in ("no_entries_after", "flat_by"):
        E.parse_hhmm(c.get(k), k)
    return c


def trade_date(et):
    """The CME trading day: from 6 PM New York it is already the next one."""
    return (et + dt.timedelta(hours=6)).date().isoformat()


def load_state(path):
    if not os.path.exists(path):
        return {"events": []}
    try:
        with open(path, encoding="utf-8") as fh:
            s = json.load(fh)
        s["events"][0:0]
        return s
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise FuturesError("could not read the trade log %s (%s). Fix or move it; "
                           "limits cannot be checked without it" % (path, e))


def save_state(path, s):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(s, fh, indent=2)
    os.replace(tmp, path)


def book(state, day, fee):
    """Replay the log -> (net P&L booked on `day`, open position or None)."""
    pnl, pos = 0.0, None
    for ev in state["events"]:
        today = ev["day"] == day
        if ev["type"] == "carry":
            pnl += ev["pnl"] if today else 0
        elif ev["type"] == "open":
            pos = dict(ev)
            pnl -= fee * ev["contracts"] if today else 0
        elif ev["type"] == "close":
            got = (ev["price"] - pos["entry"]) * sign(pos["side"]) * POINT_USD * ev["contracts"]
            pnl += got - fee * ev["contracts"] if today else 0
            pos["contracts"] -= ev["contracts"]
            if not pos["contracts"]:
                pos = None
    return round(pnl, 2), pos


# ------------------------------------------------------------ bars and signal

def by_day(bars):
    """Regular-hours bars (9:30 to the stock close) per date, plus all bars in
    New York time. Off-grid live ticks are dropped."""
    allb, days = [], {}
    for b in bars:
        if b["t"] % STEP:
            continue
        b = dict(b, et=E.to_eastern(E.utc_of(b["t"])))
        allb.append(b)
        s = E.session(b["et"].date())
        if s and s[0] <= b["et"].time() < s[1]:
            days.setdefault(b["et"].date(), []).append(b)
    return allb, days


def cutoffs(day, cfg):
    close = dt.datetime.combine(day, E.session(day)[1])
    return [E.early_cutoff(day, E.parse_hhmm(cfg[k], k), close) for k in ("no_entries_after", "flat_by")]


def opening_range(bars, day, minutes):
    """(high, low) of the opening range, or None unless every bar is there."""
    start = dt.datetime.combine(day, E.OPEN)
    rng = [b for b in bars if b["et"] < start + dt.timedelta(minutes=minutes)]
    if len(rng) != minutes * 60 // STEP:
        return None
    return max(b["h"] for b in rng), min(b["l"] for b in rng)


def first_break(bars, day, hi, lo, minutes, last_entry):
    """First bar after the range that CLOSES outside it and closes by the cutoff."""
    start = dt.datetime.combine(day, E.OPEN) + dt.timedelta(minutes=minutes)
    for b in bars:
        closes = b["et"] + dt.timedelta(seconds=STEP)
        if b["et"] < start or closes > last_entry:
            continue
        if b["c"] > hi or b["c"] < lo:
            return {"side": "long" if b["c"] > hi else "short", "price": b["c"], "at": closes}
    return None


def signal(chart, now_utc, cfg):
    et = E.to_eastern(now_utc)
    day = et.date()
    out = {"status": "closed", "et": et, "warn": []}
    if not E.session(day):
        out["why"] = E.trading_day(day)[1]
        return out
    done = [b for b in chart["bars"] if b["t"] + STEP <= E.ts_of(now_utc)]
    allb, days = by_day(done)
    prior = [d for d in days if d < day]
    if prior:
        p = days[max(prior)]
        out["prior"] = (max(prior), max(b["h"] for b in p), min(b["l"] for b in p), p[-1]["c"])
    open_dt = dt.datetime.combine(day, E.OPEN)
    night = [b for b in allb if open_dt - dt.timedelta(hours=15.5) <= b["et"] < open_dt]
    if night:
        out["overnight"] = (max(b["h"] for b in night), min(b["l"] for b in night))
    if allb:
        out["last"] = (allb[-1]["c"], allb[-1]["et"] + dt.timedelta(seconds=STEP))
        lag = E.ts_of(now_utc) - allb[-1]["t"] - STEP
        if lag > LAG_WARN:
            out["stale"] = True
            out["warn"].append("the newest bar is %d minutes old: use your own platform's price" % (lag // 60))
    last_entry, flat = cutoffs(day, cfg)
    ready = open_dt + dt.timedelta(minutes=cfg["or_minutes"])
    if et < ready:
        out.update(status="waiting", why="the opening range is set at %s ET" % E.short(ready))
        return out
    today = days.get(day, [])
    rng = opening_range(today, day, cfg["or_minutes"])
    if not rng:
        out.update(status="no-data", why="opening-range bars are missing from the feed")
        return out
    out["range"] = rng
    trig = first_break(today, day, rng[0], rng[1], cfg["or_minutes"], last_entry)
    if trig:
        out["trigger"] = trig
        fresh = (et - trig["at"]).total_seconds() < STEP and et <= last_entry
        out.update(status="triggered" if fresh else "late")
    elif et >= last_entry:
        out.update(status="expired", why="no 5-minute close outside the range by %s ET" % E.short(last_entry))
    else:
        out.update(status="waiting", why="no 5-minute close outside the range yet")
    return out


def print_signal(s):
    print("%s  %s ET  opening-range breakout, 5-minute closes (Yahoo, free, can lag)"
          % (SYMBOL, s["et"].strftime("%a %Y-%m-%d %H:%M")))
    if s.get("prior"):
        print("Prior day %s (9:30 to close): high %.2f, low %.2f, last %.2f" % s["prior"])
    if s.get("overnight"):
        print("Overnight since 6 PM: high %.2f, low %.2f" % s["overnight"])
    if s.get("range"):
        h, l = s["range"]
        print("Opening range: high %.2f, low %.2f, %.2f points wide" % (h, l, h - l))
    if s.get("last"):
        print("Last closed bar: %.2f at %s ET" % (s["last"][0], E.short(s["last"][1])))
    t = s.get("trigger")
    if s["status"] == "triggered":
        print("TRIGGERED %s: closed at %.2f, %s ET" % (t["side"].upper(), t["price"], E.short(t["at"])))
    elif s["status"] == "late":
        print("LATE: %s triggered at %s ET at %.2f. Do not chase it as if it were new."
              % (t["side"], E.short(t["at"]), t["price"]))
    else:
        print("%s: %s" % (s["status"].upper(), s["why"]))
    for w in s["warn"]:
        print("WARNING: " + w)


# ------------------------------------------------------------ plan and check

def default_stop(side, entry, rng, cap):
    """The range midpoint, or `cap` points from the entry when that is nearer.
    cap None = always the midpoint."""
    mid = (rng[0] + rng[1]) / 2
    if side == "long":
        return tick_down(mid if cap is None else max(mid, entry - cap))
    return tick_up(mid if cap is None else min(mid, entry + cap))


def default_target(side, entry, stop, n, usd):
    """The price that makes `usd` on n contracts, or 1R when usd is None."""
    if usd is None:
        return 2 * entry - stop
    return entry + sign(side) * tick_up(usd / (POINT_USD * n))


def check(side, entry, stop, target, n, cfg, pnl, pos, et):
    """(reasons to block, numbers). Pure."""
    k, fee = sign(side), cfg["fee_per_side_usd"]
    risk_pts, gain_pts = (entry - stop) * k, (target - entry) * k
    per = risk_pts * POINT_USD + 2 * fee
    loss, gain = per * n, (gain_pts * POINT_USD - 2 * fee) * n
    room, goal = cfg["daily_loss_limit_usd"] + pnl, cfg["daily_profit_target_usd"] - pnl
    trade_cap = cfg["max_loss_per_trade_usd"] or math.inf      # before fees; the daily limit is after
    why = []
    for name, p in (("entry", entry), ("stop", stop), ("target", target)):
        if not on_tick(p):
            why.append("%s %s is not on a 0.25 tick" % (name, p))
    if goal <= 0:
        why.append("daily profit target reached (%s): done for the day" % money(pnl))
    if room <= 0:
        why.append("daily loss limit reached (%s): done for the day" % money(pnl))
    if pos:
        why.append("a %s position is still open in the log" % pos["side"])
    if n < 1 or n > cfg["contracts"]:
        why.append("%d contracts: your maximum is %d" % (n, cfg["contracts"]))
    if risk_pts <= 0:
        why.append("the stop is on the wrong side of the entry")
    if gain_pts <= 0:
        why.append("the target is on the wrong side of the entry")
    fit = 0
    if risk_pts > 0:
        raw = risk_pts * POINT_USD
        fit = max(0, int(min(cfg["contracts"], room / per + 1e-9, trade_cap / raw + 1e-9)))
        fits = "%d contract%s would fit" % (fit, "" if fit == 1 else "s") if fit else "not even 1 contract fits"
        if raw * n > trade_cap + 1e-9:
            why.append("loss at the stop %s is over your %s limit per trade (%s)" % (money(raw * n), money(trade_cap), fits))
        if room > 0 and loss > room + 1e-9:
            why.append("loss at the stop %s is over the %s left for today (%s)" % (money(loss), money(room), fits))
        if gain_pts > 0 and gain_pts / risk_pts < cfg["min_reward_risk"] - 1e-9:
            why.append("reward to risk %.2f is under %.2f" % (gain_pts / risk_pts, cfg["min_reward_risk"]))
    if not E.session(et.date()):
        why.append("no regular session today (%s)" % E.trading_day(et.date())[1])
    else:
        ready = dt.datetime.combine(et.date(), E.OPEN) + dt.timedelta(minutes=cfg["or_minutes"])
        last_entry, _ = cutoffs(et.date(), cfg)
        if not ready <= et <= last_entry:
            why.append("outside your entry window, %s to %s ET" % (E.short(ready), E.short(last_entry)))
    return why, {"risk_pts": risk_pts, "gain_pts": gain_pts, "loss": loss, "gain": gain,
                 "room": room, "goal": goal, "fit": fit}


def cmd_plan(a, cfg, now, state):
    et = E.to_eastern(now)
    side, entry, stop = a.side, a.entry, a.stop
    if not (side and entry and stop):
        s = signal(get_chart(a, now), now, cfg)
        print_signal(s)
        print()
        if not s.get("range"):
            raise FuturesError("no opening range yet: give --side, --entry and --stop")
        if not side:
            if s["status"] != "triggered":
                raise FuturesError("no fresh trigger to plan from: give --side and --entry")
            side = s["trigger"]["side"]
        if entry is None:
            if s["status"] != "triggered" or side != s["trigger"]["side"] or s.get("stale"):
                raise FuturesError("no fresh %s trigger: give --entry" % side)
            entry = s["trigger"]["price"]
        if stop is None:
            stop = default_stop(side, entry, s["range"], cfg["max_stop_points"])
    n = a.contracts if a.contracts is not None else cfg["contracts"]
    if n < 1:
        raise FuturesError("--contracts must be 1 or more")
    target = a.target if a.target is not None else default_target(side, entry, stop, n, cfg["target_per_trade_usd"])
    pnl, pos = book(state, trade_date(et), cfg["fee_per_side_usd"])
    why, x = check(side, entry, stop, target, n, cfg, pnl, pos, et)
    print("PLAN  %s %d %s, entry %.2f" % ("BUY" if side == "long" else "SELL SHORT", n, SYMBOL, entry))
    print("  stop    %.2f  %.2f points  %s at the stop (can fill worse)" % (stop, x["risk_pts"], money(-x["loss"])))
    print("  target  %.2f  %.2f points  %s" % (target, x["gain_pts"], money(x["gain"])))
    print("  today   %s booked, %s left before the loss limit, %s to the profit target"
          % (money(pnl), money(max(0, x["room"])), money(max(0, x["goal"]))))
    if not cfg["fee_per_side_usd"]:
        print("  note    fees are not included: set fee_per_side_usd in config.json")
    if why:
        for w in why:
            print("BLOCK: " + w)
        return 1
    left = x["room"] - x["loss"]
    print("PASS: inside your limits. A full stop would leave %s for the day." % money(left))
    return 0


# ------------------------------------------------------------ the day

def day_status(pnl, pos, price, cfg, et):
    """(level, lines, total). FLATTEN when a limit or the clock says get out."""
    fee, opened = cfg["fee_per_side_usd"], 0.0
    if pos and price is not None:
        opened = ((price - pos["entry"]) * sign(pos["side"]) * POINT_USD - fee) * pos["contracts"]
    total = round(pnl + opened, 2)
    hit = []
    if total <= -cfg["daily_loss_limit_usd"]:
        hit.append("daily loss limit %s reached" % money(cfg["daily_loss_limit_usd"]))
    if total >= cfg["daily_profit_target_usd"]:
        hit.append("daily profit target %s reached" % money(cfg["daily_profit_target_usd"]))
    if pos and (not E.session(et.date()) or et >= cutoffs(et.date(), cfg)[1]
                or pos["day"] != trade_date(et)):
        hit.append("past your flat-by time with a position open")
    return ("FLATTEN NOW" if pos else "STOP") if hit else "OK", hit, total


def cmd_status(a, cfg, now, state):
    et = E.to_eastern(now)
    day = trade_date(et)
    pnl, pos = book(state, day, cfg["fee_per_side_usd"])
    price = a.price
    if pos and price is None:
        s = signal(get_chart(a, now), now, cfg)
        if s.get("last") and not s.get("stale"):
            price = s["last"][0]
            print("Price %.2f from Yahoo, %s ET bar. It can lag; pass --price from your platform."
                  % (price, E.short(s["last"][1])))
        else:
            raise FuturesError("no current price from the feed and a position is open: pass --price")
    level, hit, total = day_status(pnl, pos, price, cfg, et)
    n = sum(1 for e in state["events"] if e["day"] == day and e["type"] == "open")
    print("Trading day %s, %d entr%s logged (%s)" % (day, n, "y" if n == 1 else "ies", os.path.abspath(a.state)))
    print("Booked %s" % money(pnl))
    if pos:
        print("Open: %s %d %s from %.2f, now %.2f, day total %s"
              % (pos["side"], pos["contracts"], SYMBOL, pos["entry"], price, money(total)))
    print("%s%s" % (level, ": " + "; ".join(hit) if hit else
                    ": %s left before the loss limit, %s to the profit target" % (
                        money(cfg["daily_loss_limit_usd"] + total), money(cfg["daily_profit_target_usd"] - total))))
    return 0 if level == "OK" else 1


def cmd_open(a, cfg, now, state):
    et = E.to_eastern(now)
    pnl, pos = book(state, trade_date(et), cfg["fee_per_side_usd"])
    if pos:
        raise FuturesError("a %s position is already open in the log: close it first" % pos["side"])
    n = a.contracts if a.contracts is not None else cfg["contracts"]
    if n < 1:
        raise FuturesError("--contracts must be 1 or more")
    why, x = check(a.side, a.entry, a.stop, a.target, n, cfg, pnl, None, et)
    state["events"].append({"type": "open", "day": trade_date(et), "at": et.isoformat(" "), "side": a.side,
                            "entry": a.entry, "stop": a.stop, "target": a.target, "contracts": n})
    save_state(a.state, state)
    print("Logged: %s %d %s at %.2f, stop %.2f (%s), target %.2f (%s)"
          % (a.side, n, SYMBOL, a.entry, a.stop, money(-x["loss"]), a.target, money(x["gain"])))
    for w in why:
        print("WARNING, this trade breaks your rules: " + w)
    return 0


def cmd_close(a, cfg, now, state):
    et = E.to_eastern(now)
    day, fee = trade_date(et), cfg["fee_per_side_usd"]
    _, pos = book(state, day, fee)
    if not pos:
        raise FuturesError("no open position in the log")
    n = a.contracts if a.contracts is not None else pos["contracts"]
    if not 1 <= n <= pos["contracts"]:
        raise FuturesError("the log holds %d contracts" % pos["contracts"])
    state["events"].append({"type": "close", "day": day, "at": et.isoformat(" "), "price": a.price, "contracts": n})
    save_state(a.state, state)
    pts = (a.price - pos["entry"]) * sign(pos["side"])
    print("Closed %d %s at %.2f: %+.2f points, %s before fees" % (n, SYMBOL, a.price, pts, money(pts * POINT_USD * n)))
    a.price = a.price if n < pos["contracts"] else None
    cmd_status(a, cfg, now, state)
    return 0


def cmd_carry(a, cfg, now, state):
    et = E.to_eastern(now)
    state["events"].append({"type": "carry", "day": trade_date(et), "at": et.isoformat(" "), "pnl": a.pnl})
    save_state(a.state, state)
    print("Added %s to today." % money(a.pnl))
    return 0


def cmd_undo(a, cfg, now, state):
    if not state["events"]:
        raise FuturesError("the log is empty")
    ev = state["events"].pop()
    save_state(a.state, state)
    print("Took back: %s" % json.dumps(ev))
    return 0


# ------------------------------------------------------------ history

def replay_day(bars, day, cfg):
    """The default rule on one past session: first break either way, stop from
    default_stop, target from default_target, flat at flat_by. One trade. A bar that
    touches both stop and target counts as the stop."""
    rng = opening_range(bars, day, cfg["or_minutes"])
    if not rng:
        return None
    last_entry, flat = cutoffs(day, cfg)
    t = first_break(bars, day, rng[0], rng[1], cfg["or_minutes"], last_entry)
    if not t:
        return {"day": day, "result": "no trigger", "usd": 0.0}
    side, entry, n = t["side"], t["price"], cfg["contracts"]
    k, stop = sign(side), default_stop(side, entry, rng, cfg["max_stop_points"])
    fee = cfg["fee_per_side_usd"]
    target = default_target(side, entry, stop, n, cfg["target_per_trade_usd"])
    raw = abs(entry - stop) * POINT_USD * n
    risk = raw + 2 * fee * n
    if risk > cfg["daily_loss_limit_usd"] or raw > (cfg["max_loss_per_trade_usd"] or math.inf):
        return {"day": day, "result": "blocked", "usd": 0.0, "side": side, "risk": risk}
    res, px = "time", entry
    for b in bars:
        if b["et"] < t["at"] or b["et"] >= flat:
            continue
        px = b["c"]
        if (b["l"] <= stop) if k > 0 else (b["h"] >= stop):
            res, px = "stop", (min if k > 0 else max)(stop, b["o"])      # a gap fills worse
            break
        if (b["h"] >= target) if k > 0 else (b["l"] <= target):
            res, px = "target", target
            break
    return {"day": day, "result": res, "side": side, "risk": risk,
            "usd": round(((px - entry) * k * POINT_USD - 2 * fee) * n, 2)}


def cmd_history(a, cfg, now, state):
    cfg = dict(cfg)
    if a.contracts:
        cfg["contracts"] = a.contracts
    if a.stop_points is not None:
        cfg["max_stop_points"] = a.stop_points or None
    _, days = by_day(get_chart(a, now, "60d")["bars"])
    today = E.to_eastern(now).date()
    rows = [r for r in (replay_day(days[d], d, cfg) for d in sorted(days) if d < today) if r]
    if a.show:
        for r in rows:
            print("%s  %-10s %-5s %s" % (r["day"], r["result"], r.get("side", ""), money(r["usd"])))
    took = [r for r in rows if r["result"] in ("stop", "target", "time")]
    count = {k: sum(r["result"] == k for r in rows) for k in ("target", "stop", "time", "blocked", "no trigger")}
    total = sum(r["usd"] for r in took)
    peak = eq = dd = 0.0
    for r in took:
        eq += r["usd"]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    print("%s, %d past sessions, %d contract%s, stop at the range midpoint%s, one trade a day"
          % (SYMBOL, len(rows), cfg["contracts"], "" if cfg["contracts"] == 1 else "s",
             " or %g points" % cfg["max_stop_points"] if cfg["max_stop_points"] else ""))
    print("Took %d: %d target, %d stop, %d closed at the flat-by time. %d blocked (stop over your limit), %d no trigger."
          % (len(took), count["target"], count["stop"], count["time"], count["blocked"], count["no trigger"]))
    if took:
        print("Up days %d of %d. Total %s, average %s a trade, worst drop from a peak %s."
              % (sum(r["usd"] > 0 for r in took), len(took), money(total), money(total / len(took)), money(-dd)))
    print("%s, no slippage. A small sample of the past, not a prediction."
          % ("After fees" if cfg["fee_per_side_usd"] else "Before fees"))
    return 0


def get_chart(a, now, rng="5d"):
    if a.offline:
        return E.parse_chart(E.read_text(a.offline), YAHOO)
    age = (E.utc_now() - now).days
    if rng == "5d" and age > 3:
        rng = "60d"
    return E.parse_chart(E.yahoo_get("/v8/finance/chart/%s?range=%s&interval=5m" % (YAHOO, rng)), YAHOO)


def price(text):
    v = float(text)
    if not math.isfinite(v) or v <= 0:
        raise argparse.ArgumentTypeError("a price above 0")
    return v


def finite(text):
    v = float(text)
    if not math.isfinite(v):
        raise argparse.ArgumentTypeError("a number")
    return v


def main(argv=None):
    base = argparse.ArgumentParser(add_help=False)
    base.add_argument("--config", default=os.path.join(HERE, "config.json"))
    base.add_argument("--state", default=STATE)
    base.add_argument("--now", help='New York time, "2026-12-29 10:15"')
    base.add_argument("--offline", help="a saved Yahoo chart JSON")
    p = argparse.ArgumentParser(description="MNQ day-trading planner. Never places an order.")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name):
        return sub.add_parser(name, parents=[base])

    add("signal")
    for name, need in (("plan", False), ("open", True)):
        q = add(name)
        q.add_argument("--side", choices=("long", "short"), required=need)
        for f in ("--entry", "--stop", "--target"):
            q.add_argument(f, type=price, required=need)
        q.add_argument("--contracts", type=int)
    q = add("close")
    q.add_argument("--price", type=price, required=True)
    q.add_argument("--contracts", type=int)
    add("status").add_argument("--price", type=price)
    add("carry").add_argument("--pnl", type=finite, required=True)
    add("undo")
    q = add("history")
    q.add_argument("--show", action="store_true", help="one line per day")
    q.add_argument("--contracts", type=int, help="try another size")
    q.add_argument("--stop-points", type=finite, help="try another stop cap; 0 = always the midpoint")
    a = p.parse_args(argv)
    try:
        cfg, now, state = load_config(a.config), E.parse_now(a.now), load_state(a.state)
        if a.cmd == "signal":
            s = signal(get_chart(a, now), now, cfg)
            print_signal(s)
            return 0 if s["status"] == "triggered" and not s.get("stale") else 1
        return {"plan": cmd_plan, "open": cmd_open, "close": cmd_close, "status": cmd_status,
                "carry": cmd_carry, "undo": cmd_undo, "history": cmd_history}[a.cmd](a, cfg, now, state)
    except (FuturesError, E.EntryError, OSError) as e:
        print("futures.py: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
