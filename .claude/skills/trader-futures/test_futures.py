"""python3 -m unittest discover -s .claude/skills/trader-futures"""
import contextlib
import datetime as dt
import io
import json
import os
import tempfile
import unittest

import futures as F

CFG = F.load_config(os.path.join(F.HERE, "config.json"))
CFG.update(contracts=4, daily_profit_target_usd=500, daily_loss_limit_usd=550,
           max_loss_per_trade_usd=None, max_stop_points=62.5,
           target_per_trade_usd=None, fee_per_side_usd=0)
DAY = dt.date(2026, 12, 29)
AT = dt.datetime(2026, 12, 29, 10, 0)


def chart(closes, wick=0, start=(9, 30)):
    """5-minute bars from 9:30 on DAY; the first three are the range 90 to 110."""
    bars, t = [], F.E.ts_of(F.E.eastern_to_utc(dt.datetime.combine(DAY, dt.time(*start))))
    for i, c in enumerate([100, 100, 100] + closes):
        w = 10 if i < 3 else wick
        bars.append({"t": t + 300 * i, "o": c, "h": c + w, "l": c - w, "c": c, "v": 1})
    return {"bars": bars}


def now(h, m):
    return F.E.eastern_to_utc(dt.datetime(2026, 12, 29, h, m))


def ck(side="long", entry=28100, stop=28050, target=28150, n=4, pnl=0, pos=None, et=AT, **kw):
    return F.check(side, entry, stop, target, n, dict(CFG, **kw), pnl, pos, et)


class Signal(unittest.TestCase):
    def test_long_short_wick_and_late(self):
        s = F.signal(chart([105, 111]), now(9, 55), CFG)
        self.assertEqual((s["status"], s["trigger"]["side"], s["trigger"]["price"]), ("triggered", "long", 111))
        s = F.signal(chart([89]), now(9, 50), CFG)
        self.assertEqual((s["status"], s["trigger"]["side"]), ("triggered", "short"))
        self.assertEqual(F.signal(chart([105], wick=20), now(9, 50), CFG)["status"], "waiting")
        self.assertEqual(F.signal(chart([111, 112, 113]), now(10, 0), CFG)["status"], "late")

    def test_unclosed_bar_does_not_count(self):
        self.assertEqual(F.signal(chart([111]), now(9, 49), CFG)["status"], "waiting")

    def test_missing_range_bar_is_no_data(self):
        c = chart([111])
        del c["bars"][1]
        self.assertEqual(F.signal(c, now(9, 50), CFG)["status"], "no-data")

    def test_stale_feed_warns(self):
        self.assertTrue(F.signal(chart([105]), now(11, 0), CFG).get("stale"))


class Check(unittest.TestCase):
    def test_dollars_are_two_a_point(self):
        why, x = ck()
        self.assertEqual((why, x["loss"], x["gain"]), ([], 400, 400))
        why, x = ck("short", 28100, 28150, 28050)
        self.assertEqual((why, x["loss"], x["gain"]), ([], 400, 400))

    def test_loss_limit_edge(self):
        self.assertEqual(ck(stop=28031.25, target=28200)[0], [])            # 68.75 points = $550
        why, x = ck(stop=28031, target=28200)
        self.assertIn("3 contracts would fit", why[0])

    def test_room_shrinks_after_a_loss(self):
        self.assertTrue(ck(pnl=-200)[0])                                    # $350 left, $400 at risk
        self.assertEqual(ck(pnl=-150)[0], [])

    def test_done_for_the_day(self):
        self.assertIn("profit target reached", ck(pnl=500)[0][0])
        self.assertIn("loss limit reached", ck(pnl=-550)[0][0])

    def test_size_side_tick_ratio_open_and_clock(self):
        self.assertIn("5 contracts", ck(n=5, stop=28090)[0][0])
        self.assertIn("wrong side", ck(stop=28110)[0][0])
        self.assertIn("tick", ck(entry=28100.1)[0][0])
        self.assertIn("reward to risk", ck(target=28120)[0][0])
        self.assertIn("still open", ck(pos={"side": "long"})[0][0])
        for et in (dt.datetime(2026, 12, 29, 9, 40), dt.datetime(2026, 12, 29, 15, 31)):
            self.assertIn("entry window", ck(et=et)[0][0])
        self.assertIn("no regular session", ck(et=dt.datetime(2027, 1, 1, 10, 0))[0][0])

    def test_fees_and_per_trade_cap(self):
        self.assertEqual(ck(fee_per_side_usd=1)[1]["loss"], 408)
        self.assertIn("2 contracts would fit", ck(max_loss_per_trade_usd=250)[0][0])
        one = dict(contracts=1, max_loss_per_trade_usd=150, fee_per_side_usd=1)
        self.assertEqual(ck(n=1, stop=28025, target=28200, **one)[0], [])       # the cap is before fees
        self.assertIn("limit per trade", ck(n=1, stop=28024.75, target=28200, **one)[0][0])
        self.assertIn("left for today", ck(n=1, stop=28025, target=28200, pnl=-450, **one)[0][0])

    def test_target_in_dollars(self):
        self.assertEqual(F.default_target("long", 28100, 28025, 1, 200), 28200)
        self.assertEqual(F.default_target("short", 28100, 28175, 1, 200), 28000)
        self.assertEqual(F.default_target("long", 28100, 28050, 4, None), 28150)


class Stop(unittest.TestCase):
    def test_nearer_of_midpoint_and_cap(self):
        self.assertEqual(F.default_stop("long", 111, (110, 90), 62.5), 100)
        self.assertEqual(F.default_stop("long", 300, (290, 90), 62.5), 237.5)
        self.assertEqual(F.default_stop("short", 80, (290, 90), 62.5), 142.5)
        self.assertEqual(F.default_stop("long", 300, (290, 90), None), 190)


class Day(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = F.main([args[0], "--state", self.state, "--config", self.cfg,
                           "--now", self.now] + list(args[1:]))
        return code, out.getvalue() + err.getvalue()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = os.path.join(self.tmp.name, "s", "f.json")
        self.cfg = os.path.join(self.tmp.name, "c.json")
        self.now = "2026-12-29 10:00"
        with open(self.cfg, "w") as fh:
            json.dump(CFG, fh)

    def go(self, side="short", stop="28150", target="28037.5"):
        return self.run_cli("open", "--side", side, "--entry", "28100", "--stop", stop, "--target", target)

    def test_win_stops_the_day_and_next_day_resets(self):
        self.go()
        code, out = self.run_cli("close", "--price", "28037.5")
        self.assertIn("STOP: daily profit target", out)
        code, out = self.run_cli("plan", "--side", "long", "--entry", "28100", "--stop", "28090")
        self.assertEqual(code, 1)
        self.now = "2026-12-29 18:30"
        self.assertEqual(self.run_cli("status")[0], 0)

    def test_open_loss_says_flatten(self):
        self.go("long", "28040", "28160")
        self.assertIn("OK", self.run_cli("status", "--price", "28031.5")[1])
        self.assertIn("FLATTEN NOW", self.run_cli("status", "--price", "28031.25")[1])

    def test_flat_by(self):
        self.go()
        self.now = "2026-12-29 15:55"
        self.assertIn("FLATTEN NOW", self.run_cli("status", "--price", "28100")[1])

    def test_partial_close_carry_undo(self):
        self.go()
        self.run_cli("close", "--price", "28090", "--contracts", "1")
        self.assertIn("Booked $20.00", self.run_cli("status", "--price", "28100")[1])
        self.run_cli("undo")
        self.assertIn("Booked $0.00", self.run_cli("status", "--price", "28100")[1])
        self.run_cli("carry", "--pnl", "-200")
        self.assertIn("Booked -$200.00", self.run_cli("status", "--price", "28100")[1])

    def test_broken_log_is_an_error_not_a_fresh_day(self):
        os.makedirs(os.path.dirname(self.state))
        with open(self.state, "w") as fh:
            fh.write("{")
        code, out = self.run_cli("plan", "--side", "long", "--entry", "28100", "--stop", "28090")
        self.assertEqual(code, 1)
        self.assertIn("could not read the trade log", out)


class History(unittest.TestCase):
    def day(self, closes, wick=0):
        return F.replay_day(F.by_day(chart(closes, wick)["bars"])[1][DAY], DAY, CFG)

    def test_target_stop_both_and_blocked(self):
        self.assertEqual(self.day([112, 125])["usd"], 96)          # risk 12 x $2 x 4
        self.assertEqual(self.day([112, 105, 100])["usd"], -96)
        self.assertEqual(self.day([88, 75])["usd"], 96)
        self.assertEqual(self.day([112, 112], wick=30)["result"], "stop")
        c = dict(CFG, max_stop_points=None)
        self.assertEqual(F.replay_day(F.by_day(chart([200])["bars"])[1][DAY], DAY, c)["result"], "blocked")
        self.assertEqual(self.day([105])["result"], "no trigger")


if __name__ == "__main__":
    unittest.main()
