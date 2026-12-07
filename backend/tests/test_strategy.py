"""Rules that must not break: when a signal is valid, how the AI's verdict becomes a trade plan, the hard limits.

Run from the backend folder:  python -m unittest discover tests
"""
import datetime as dt
import os
import tempfile
import time
import unittest

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="trendaq-test-")
os.environ.setdefault("APP_SECRET", "")

from app import db  # noqa: E402
from app.analysis import engine, horizon, news, signals, smc  # noqa: E402

class SignalsTest(unittest.TestCase):
    K = "TEST:M15:5"

    def setUp(self):
        db.execute("DELETE FROM signals")

    def levels(self, entry=100.0, pending=True):
        return {"entry": entry, "sl": entry - 2, "tp": entry + 5, "is_limit": pending,
                "limit_type": "BUY LIMIT" if pending else None, "lot": 0.01}

    def candle(self, low, high, offset=60):
        return [int(time.time()) + offset, low, high, low, high, 1]  # [t, o, h, l, c, v]

    def test_pending_fills_then_hits_target(self):
        signals.record(self.K, "TEST", "buy", self.levels(), "reason. more", 1.0, gen=1)
        self.assertEqual(signals.latest(self.K)["status"], "waiting")
        signals.validate(self.K, [self.candle(101, 103)])  # never came down to 100
        self.assertEqual(signals.latest(self.K)["status"], "waiting")
        signals.validate(self.K, [self.candle(99.5, 102)])
        self.assertEqual(signals.latest(self.K)["status"], "running")
        signals.validate(self.K, [self.candle(99.5, 102), self.candle(101, 106, offset=120)])
        s = signals.latest(self.K)
        self.assertEqual((s["status"], s["valid"]), ("tp_hit", False))

    def test_same_ai_answer_is_logged_once(self):
        signals.record(self.K, "TEST", "buy", self.levels(pending=False), "r", 1.0, gen=7)
        signals.record(self.K, "TEST", "buy", self.levels(entry=110, pending=False), "r", 1.0, gen=7)
        self.assertEqual(len(db.query("SELECT id FROM signals")), 1)

    def test_small_move_keeps_the_pending_price(self):
        signals.record(self.K, "TEST", "buy", self.levels(100.0), "r", 1.0, gen=1)
        shown = signals.record(self.K, "TEST", "buy", self.levels(100.3), "r", 1.0, gen=2)
        self.assertEqual(shown["entry"], 100.0)
        self.assertEqual(len(db.query("SELECT id FROM signals")), 1)

    def test_other_side_replaces_the_signal(self):
        signals.record(self.K, "TEST", "buy", self.levels(), "r", 1.0, gen=1)
        signals.record(self.K, "TEST", "sell", {**self.levels(), "limit_type": "SELL LIMIT"}, "r", 1.0, gen=2)
        rows = db.query("SELECT side, status FROM signals ORDER BY id")
        self.assertEqual([(r["side"], r["status"]) for r in rows], [("buy", "replaced"), ("sell", "waiting")])


class VerdictTest(unittest.TestCase):
    INFO = {"digits": 2, "ppu_lot": 100.0}

    def ov(self, setups=None):
        cfg = {"tf": "M15", "target_usd": 5, "target_pips": 50, "pip_size": 0.1, "tp_dist": 5.0, "lot": 0.01}
        ctx = {"supports": [4000.0], "resistances": [4012.0],
               "buy": {"zone": [3999, 4001], "quality": "good"}, "sell": {"zone": [4011, 4013], "quality": "bad"}}
        return {"price": 4005.0, "atr": 2.0, "config": cfg, "context": ctx, "strategy": {"setup": None, "setups": setups or {}}}

    def decide(self, verdict, setups=None):
        return engine._decide(self.ov(setups), {"verdict": verdict}, self.INFO)

    def test_market_trade_uses_price_target_and_ai_stop(self):
        v = self.decide({"action": "BUY", "status": "TRADE", "sl": 4001.5})
        lv = v["levels"]
        self.assertEqual((v["action"], v["status"], lv["entry"], lv["tp"], lv["sl"], lv["sl_source"]),
                         ("BUY", "TRADE", 4005.0, 4010.0, 4001.5, "ai"))

    def test_stop_on_the_wrong_side_falls_back_to_structure(self):
        lv = self.decide({"action": "BUY", "status": "TRADE", "sl": 4009, "tp": 4015.0})["levels"]
        self.assertEqual(lv["sl_source"], "strategy")
        self.assertLess(lv["sl"], lv["entry"])

    def test_pending_uses_the_ai_entry(self):
        setups = {"sell": {"state": "waiting_retrace", "entry": 4011.0, "sl": 4014.0}}
        lv = self.decide({"action": "SELL", "status": "PENDING", "entry": 4011.0, "sl": 4014.0}, setups)["levels"]
        self.assertEqual((lv["is_limit"], lv["limit_type"], lv["entry"], lv["tp"]), (True, "SELL LIMIT", 4011.0, 4006.0))

    def test_no_limit_order_without_a_setup_of_that_side(self):
        verdict = {"action": "SELL", "status": "PENDING", "entry": 4011.0, "sl": 4014.0}
        for setups in (None, {"buy": {"state": "in_zone", "entry": 4004.0, "sl": 4001.0}},
                       {"sell": {"state": "trap_watch", "entry": 4011.0, "sl": 4014.0}}):
            v = self.decide(verdict, setups)
            self.assertEqual((v["action"], v["levels"], v["blocked"]["kind"]), ("WAIT", None, "setup"), setups)

    def test_a_sell_uses_the_sell_setup_even_when_the_buy_one_scores_higher(self):
        setups = {"buy": {"state": "in_zone", "entry": 4004.0, "sl": 4001.0},
                  "sell": {"state": "in_zone", "entry": 4005.0, "sl": 4008.0}}
        ov = self.ov(setups)
        ov["strategy"]["setup"] = {"side": "buy", **setups["buy"]}
        lv = engine._decide(ov, {"verdict": {"action": "SELL", "status": "TRADE"}}, self.INFO)["levels"]
        self.assertEqual(lv["sl"], 4008.0)
        self.assertEqual(engine._sl_options(ov)["sell"]["setup_sweep"], 4008.0)

    def test_trap_watch_and_wait_give_no_order(self):
        for status in ("TRAP_WATCH", "WAIT"):
            v = self.decide({"action": "BUY", "status": status, "trigger": 4003})
            self.assertEqual((v["action"], v["status"], v["levels"]), ("WAIT", status, None))

    def test_without_news_soon_the_trade_stands(self):
        v = self.decide({"action": "SELL", "status": "TRADE", "sl": 4008.5, "reason": "CPI is coming"})
        self.assertEqual((v["action"], v["status"], v["blocked"]), ("SELL", "TRADE", None))

    def cal(self, minutes, impact="High"):
        now = 1_800_000_000
        return now, {"upcoming": [{"title": "CPI", "currency": "USD", "impact": impact, "time": now + minutes * 60}]}

    def test_high_impact_news_inside_30_minutes_blocks_a_new_trade(self):
        now, cal = self.cal(20)
        v = engine._decide(self.ov(), {"verdict": {"action": "BUY", "status": "TRADE", "sl": 4001.5}, "calendar": cal},
                           self.INFO, now=now)
        self.assertEqual((v["action"], v["levels"], v["blocked"]["kind"], v["blocked"]["action"]), ("WAIT", None, "news", "BUY"))

    def test_news_later_or_medium_impact_does_not_block(self):
        for minutes, impact in ((45, "High"), (10, "Medium"), (-5, "High")):
            now, cal = self.cal(minutes, impact)
            v = engine._decide(self.ov(), {"verdict": {"action": "BUY", "status": "TRADE", "sl": 4001.5}, "calendar": cal},
                               self.INFO, now=now)
            self.assertEqual(v["action"], "BUY", (minutes, impact))

    def test_risk_bigger_than_reward_is_not_a_trade(self):
        v = self.decide({"action": "BUY", "status": "TRADE", "sl": 3998.0})  # risk 7, target 5
        self.assertEqual((v["action"], v["blocked"]["kind"]), ("WAIT", "rr"))


    def test_ai_take_profit_at_liquidity(self):
        lv = self.decide({"action": "BUY", "status": "TRADE", "sl": 4001.5, "tp": 4020.0})["levels"]
        self.assertEqual((lv["tp"], lv["tp_source"], lv["tp_note"]), (4020.0, "ai", None))

    def test_ai_take_profit_on_the_wrong_side_uses_the_target(self):
        lv = self.decide({"action": "BUY", "status": "TRADE", "sl": 4001.5, "tp": 4000.0})["levels"]
        self.assertEqual((lv["tp"], lv["tp_source"]), (4010.0, "target"))
        self.assertIsNotNone(lv["tp_note"])


class StaleTest(unittest.TestCase):
    OV = {"bar_time": 100, "price": 4005.0, "atr": 2.0, "config": {"tf": "M5"}}

    def res(self, **basis):
        return {"generated_at": 1000, "calendar": {"upcoming": [{"title": "CPI", "time": 5000}]},
                "basis": {"bar_time": 100, "price": 4005.0, "atr": 2.0, **basis}}

    def test_same_market_reuses_the_answer(self):
        self.assertIsNone(engine._stale(self.res(), self.OV, now=2000))

    def test_new_candle_news_or_move_makes_it_stale(self):
        self.assertIn("candle", engine._stale(self.res(bar_time=99), self.OV, now=2000))
        self.assertIn("News", engine._stale(self.res(), self.OV, now=6000))
        self.assertIn("Price", engine._stale(self.res(price=4004.0), self.OV, now=2000))


class HorizonTest(unittest.TestCase):
    def test_ladder_starts_at_the_entry_timeframe(self):
        self.assertEqual(horizon.ladder("M5"), ["M5", "M15", "H1", "H4", "D1", "W1"])
        self.assertEqual(horizon.ladder("H4"), ["H4", "D1", "W1"])

    def test_target_is_measured_in_each_timeframes_atr(self):
        bars = [[i, 100 + (i % 7), 102 + (i % 7), 99 + (i % 7), 101 + (i % 7), 1] for i in range(60)]
        f = horizon.tf_facts(bars, "H1", 101.0, pip=0.1, tp_dist=5.0)
        self.assertAlmostEqual(f["target_x_atr"], round(5.0 / smc.atr(bars), 2))
        self.assertEqual(f["atr_pips"], round(smc.atr(bars) / 0.1, 1))


class LastLegTest(unittest.TestCase):
    def test_news_spike_up_and_half_back(self):
        # 20 flat candles at 100, spike to 150, then back to 125
        c = [[i, 100, 101, 99, 100, 0] for i in range(20)]
        c += [[20 + i, 100 + 5 * i, 105 + 5 * i, 99 + 5 * i, 105 + 5 * i, 0] for i in range(10)]
        c += [[30 + i, 150 - 2.5 * i, 150 - 2.5 * i, 147.5 - 2.5 * i, 147.5 - 2.5 * i, 0] for i in range(10)]
        leg = horizon.last_leg(c, price=125.0, pip=1.0, a=5.0, digits=1)
        self.assertEqual(leg["direction"], "up")
        self.assertEqual((leg["from"], leg["to"]), (99, 150))
        self.assertAlmostEqual(leg["retraced_pct"], 49.0, delta=1)
        self.assertEqual(leg["eq"], 124.5)


class WorkerTimingTest(unittest.TestCase):
    def test_round_starts_just_after_the_candle_close(self):
        from app.analysis import worker
        step = worker.INTERVAL_SECONDS
        for now in (1_000_000 * step + 40, 1_000_000 * step + step - 1, 1_000_000 * step + 1):
            nxt = now + worker.next_round_in(now)
            self.assertEqual(nxt % step, worker.CLOSE_DELAY_SECONDS)
            self.assertLessEqual(nxt - now, step + worker.CLOSE_DELAY_SECONDS)


class SessionTimeTest(unittest.TestCase):
    @staticmethod
    def utc(*a):
        return dt.datetime(*a, tzinfo=dt.timezone.utc).timestamp()

    def test_new_york_open_moves_with_summer_time(self):
        winter = smc.session_opens(self.utc(2026, 11, 16, 12))
        summer = smc.session_opens(self.utc(2026, 7, 15, 12))
        self.assertEqual(winter["new_york"], self.utc(2026, 11, 16, 14, 30))
        self.assertEqual(summer["new_york"], self.utc(2026, 7, 15, 13, 30))
        self.assertEqual(summer["london"], self.utc(2026, 7, 15, 7))

    def test_killzone_follows_new_york_time(self):
        self.assertEqual(smc.killzone(int(self.utc(2026, 11, 16, 14, 45)), 0), "New York")
        self.assertIsNone(smc.killzone(int(self.utc(2026, 11, 16, 11, 30)), 0))
        self.assertEqual(smc.killzone(int(self.utc(2026, 7, 15, 11, 30)), 0), "New York")


class NewsTimeTest(unittest.TestCase):
    NOW = dt.datetime(2026, 11, 14, 13, 0, tzinfo=dt.timezone.utc)

    def test_headline_age_from_google_and_gdelt(self):
        self.assertEqual(news.age("Sat, 14 Nov 2026 10:00:00 GMT", self.NOW), "3h 00m ago")
        self.assertEqual(news.age("20261114T124500Z", self.NOW), "15m ago")
        self.assertEqual(news.age("not a date", self.NOW), "")


if __name__ == "__main__":
    unittest.main()


class AIPrefsTest(unittest.TestCase):
    def setUp(self):
        db.execute("DELETE FROM user_settings")
        row = db.get_user_by_username("prefs_test")
        self.uid = row["id"] if row else db.create_user("prefs_test", "x")

    def test_no_own_key_means_no_ai(self):
        from app.analysis import ai
        self.assertFalse(ai.configured(self.uid))  # no server key any more
        db.set_settings(self.uid, {"ai_key": "sk-or-plain-test"})
        self.assertTrue(ai.configured(self.uid))
        self.assertEqual(ai._key(self.uid), "sk-or-plain-test")

    def test_users_choice_of_model_and_mode(self):
        from app.analysis import ai
        db.set_settings(self.uid, {"ai_key": "sk-or-plain-test", "ai_mode": "paid", "ai_model": "qwen/qwen3.8-flash"})
        p = ai._prefs(self.uid)
        self.assertEqual((p["mode"], p["model"]), ("paid", "qwen/qwen3.8-flash"))

    def test_auto_analysis_is_each_users_own(self):
        from app.analysis import worker as w
        db.set_settings(self.uid, {"ai_auto": True, "watchlist": ["xauusd", "XAUUSD", "btcusd"]})
        self.assertIn(self.uid, w.auto_users())
        self.assertEqual(w.watchlist(self.uid), ["XAUUSD", "BTCUSD"])
        db.set_settings(self.uid, {"ai_auto": False})
        self.assertNotIn(self.uid, w.auto_users())


class LimitPlanTest(unittest.TestCase):
    INFO = {"digits": 2, "ppu_lot": 100.0}

    def ov(self):
        return {"price": 4005.0, "atr": 2.0, "config": {"tp_dist": 5.0, "lot": 0.01}}

    def res(self, side, entry, sl, tp, score):
        pillars = {k: {"score": score} for k in engine.PILLAR_WEIGHT}
        return {"pillars": pillars, "limit_plan": {"side": side, "entry": entry, "sl": sl, "tp": tp, "reason": "x"}}

    def test_sell_limit_kept_when_most_points_are_bearish(self):
        lp = engine._limit_plan(self.ov(), self.res("SELL", 4010.0, 4013.0, 4000.0, -2), self.INFO)
        self.assertEqual((lp["limit_type"], lp["entry"], lp["rr"]), ("SELL LIMIT", 4010.0, 3.33))

    def test_buy_limit_dropped_when_most_points_are_bearish(self):
        self.assertIsNone(engine._limit_plan(self.ov(), self.res("BUY", 4000.0, 3997.0, 4010.0, -2), self.INFO))

    def test_limit_on_the_wrong_side_of_price_or_weak_rr_is_dropped(self):
        self.assertIsNone(engine._limit_plan(self.ov(), self.res("SELL", 4000.0, 4003.0, 3990.0, -2), self.INFO))
        self.assertIsNone(engine._limit_plan(self.ov(), self.res("SELL", 4010.0, 4014.0, 4006.0, -2), self.INFO))
