"""What reaches draw_trades: levels, purple line, reach, points and the trades file.

Run from the project root:  python -m unittest discover tests
Deals and ticks are synthetic: no MT5 connection or account data needed.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import mt5_to_tradingview as engine  # noqa: E402
from test_exit_line import CONFIG as BASE_CONFIG, USER_TZ, server_msc, utc_s  # noqa: E402

CONFIG = {**engine.CONFIG_DEFAULTS, **BASE_CONFIG, "symbol_mt5": "XAUUSD"}
E = 4000.00


def record(side="Long", close=230, sl=100, tp=700, cached=None, entry="11:00:07", exit_="11:05:00", pid=77):
    """One trade; sl/tp/close in points from the entry, None = the deal has no such level."""
    d = 1 if side == "Long" else -1
    types = (engine.mt5.DEAL_TYPE_BUY, engine.mt5.DEAL_TYPE_SELL)
    price = lambda pts: round(E + d * pts / 100, 2)  # noqa: E731
    deal_in = SimpleNamespace(
        time_msc=server_msc(entry), price=E, type=types[0] if d == 1 else types[1], ticket=1,
        sl=0.0 if sl is None else price(-sl), tp=0.0 if tp is None else price(tp),
    )
    deal_out = SimpleNamespace(
        time_msc=server_msc(exit_), price=price(close), type=types[1] if d == 1 else types[0],
        ticket=2, sl=0.0, tp=0.0,
    )
    raw = {"position_id": pid, "entry": deal_in, "exit": deal_out, "profit_net": 12.34}
    with mock.patch.object(engine.mt5, "history_orders_get", return_value=None):
        r = engine.build_trade_records([raw], USER_TZ, CONFIG, {pid: cached} if cached else {})[0]
    r["idx"], r["reach_points"] = 1, 0
    return r


def exported(r):
    return engine.build_import([r], CONFIG, "a1b2c3d4")["trades"][0]


def ticks(*rows):
    """(server hh:mm:ss, ms, bid, ask)"""
    return np.array([(server_msc(t, ms), bid, ask) for t, ms, bid, ask in rows],
                    dtype=[("time_msc", "i8"), ("bid", "f8"), ("ask", "f8")])


class Levels(unittest.TestCase):
    def test_real_levels_are_kept(self):
        t = exported(record())
        self.assertEqual(t["stop"], {"price": 3999.0, "points": 100, "estimated": False})
        self.assertEqual(t["target"], {"price": 4007.0, "points": 700, "estimated": False})

    def test_original_stop_wins_over_the_trailed_one(self):
        t = exported(record(sl=-50, cached={"first_sl": 3998.8, "last_tp": 4006.0}))
        self.assertEqual((t["stop"]["points"], t["stop"]["estimated"]), (120, False))
        self.assertEqual((t["target"]["points"], t["target"]["estimated"]), (600, False))

    def test_missing_stop_is_150_points_never_the_exit(self):
        for side, price in (("Long", 3998.5), ("Short", 4001.5)):
            t = exported(record(side, close=-60, sl=None))
            self.assertEqual(t["stop"], {"price": price, "points": 150, "estimated": True})
            self.assertIsNotNone(t["exit_line"])

    def test_missing_target_is_400_points_even_on_a_big_win(self):
        for side, price in (("Long", 4004.0), ("Short", 3996.0)):
            t = exported(record(side, close=950, tp=None))
            self.assertEqual(t["target"], {"price": price, "points": 400, "estimated": True})
            self.assertIsNotNone(t["exit_line"])

    def test_stop_on_the_wrong_side_is_estimated(self):
        self.assertTrue(exported(record(sl=-20))["stop"]["estimated"])

    def test_defaults_are_configurable(self):
        with mock.patch.dict(CONFIG, default_sl_points=200, default_tp_points=300):
            t = exported(record(sl=None, tp=None))
        self.assertEqual((t["stop"]["points"], t["target"]["points"]), (200, 300))


class ExitLine(unittest.TestCase):
    def test_only_when_the_close_is_neither_level(self):
        for name, side, close, expected in (
            ("full stop", "Long", -100, False), ("full stop", "Short", -100, False),
            ("full target", "Long", 700, False), ("full target", "Short", 700, False),
            ("within tolerance", "Long", -104, False), ("slipped stop", "Long", -120, True),
            ("early win", "Long", 300, True), ("early loss", "Short", -80, True),
            ("break even", "Long", 0, True), ("trailing", "Short", 230, True),
        ):
            with self.subTest(name, side=side):
                self.assertEqual(exported(record(side, close))["exit_line"] is not None, expected)

    def test_uses_the_real_exit_on_a_short_trade(self):
        t = exported(record(entry="11:48:44", exit_="11:48:46"))
        self.assertEqual(t["exit_line"], {"from": utc_s("11:48:00"), "to": utc_s("11:50:00"), "price": 4002.3})
        self.assertEqual(t["exit"]["time"], utc_s("11:48:46"))
        self.assertEqual(t["visual_exit_time"], utc_s("11:48:44") + 120)


class ClosePoints(unittest.TestCase):
    def test_signed_whole_points(self):
        for side in ("Long", "Short"):
            for close in (230, -100, 0):
                self.assertEqual(exported(record(side, close))["close_points"], close)

    def test_break_even_is_never_minus_zero(self):
        self.assertNotIn("-0", json.dumps(exported(record("Short", 0))["close_points"]))


class Reach(unittest.TestCase):
    AROUND = [("10:59:59", 0, 3999.9, 4000.0), ("11:05:01", 0, 4009.0, 4009.1)]

    def reach(self, rows, is_long=True, entry=server_msc("11:00:07"), exit_=server_msc("11:05:00")):
        return engine._reach_from_ticks(ticks(*sorted(rows)), entry, exit_, E, is_long, CONFIG)

    def test_long_uses_the_highest_bid(self):
        self.assertEqual(self.reach([*self.AROUND, ("11:02:00", 0, 4004.8, 4004.95)]), 480)

    def test_short_uses_the_lowest_ask(self):
        self.assertEqual(self.reach([*self.AROUND, ("11:02:00", 0, 3997.1, 3997.2)], is_long=False), 280)

    def test_ignores_what_happens_one_millisecond_outside(self):
        entry, exit_ = server_msc("11:00:07", 500), server_msc("11:05:00", 250)
        rows = [*self.AROUND, ("11:00:07", 499, 4008, 4008.1), ("11:02:00", 0, 4001, 4001.1), ("11:05:00", 251, 4008, 4008.1)]
        self.assertEqual(self.reach(rows, entry=entry, exit_=exit_), 100)
        rows += [("11:05:00", 250, 4003, 4003.1)]
        self.assertEqual(self.reach(rows, entry=entry, exit_=exit_), 300)

    def test_never_favorable_is_zero(self):
        self.assertEqual(self.reach([*self.AROUND, ("11:02:00", 0, 3998, 3998.1)]), 0)

    def test_quiet_two_second_trade_is_zero_not_unknown(self):
        self.assertEqual(self.reach(self.AROUND, exit_=server_msc("11:00:09")), 0)

    def test_unknown_without_ticks_on_both_sides(self):
        inside = ("11:02:00", 0, 4004.8, 4004.95)
        self.assertIsNone(self.reach([inside]))
        self.assertIsNone(self.reach([self.AROUND[0], inside]))
        self.assertIsNone(self.reach([inside, self.AROUND[1]]))
        self.assertIsNone(engine._reach_from_ticks(None, 1, 2, E, True, CONFIG))

    def test_unknown_with_a_hole_in_the_middle_but_not_over_the_daily_break(self):
        rows = [("10:59:59", 0, 3999.9, 4000.0), ("11:40:01", 0, 4001, 4001.1)]
        self.assertIsNone(self.reach(rows, exit_=server_msc("11:40:00")))
        # 18:59:59 Buenos Aires is the end of the server's day, when the market closes for an hour.
        at = lambda minutes: server_msc("18:55:00") + minutes * 60_000  # noqa: E731
        over = np.array([(at(m), bid, bid + 0.1) for m, bid in ((0, 3999.9), (3, 4001), (66, 4002), (70, 4001))], dtype=ticks().dtype)
        self.assertEqual(engine._reach_from_ticks(over, at(1), at(69), E, True, CONFIG), 200)

    def test_retries_while_mt5_is_downloading(self):
        good = ticks(*sorted([*self.AROUND, ("11:02:00", 0, 4004.8, 4004.95)]))
        r = record()
        with mock.patch.object(engine.mt5, "copy_ticks_range", side_effect=[None, good]) as copy, \
                mock.patch.object(engine._time, "sleep"), mock.patch.object(engine, "log"):
            engine.attach_reach([r], CONFIG)
        self.assertEqual((r["reach_points"], copy.call_count), (480, 2))

    def test_close_beyond_the_reach_is_logged_not_corrected(self):
        r = record(close=230)
        with mock.patch.object(engine.mt5, "copy_ticks_range", return_value=ticks(*self.AROUND)), \
                mock.patch.object(engine, "log") as log:
            engine.attach_reach([r], CONFIG)
        self.assertEqual((r["reach_points"], exported(r)["close_points"]), (0, 230))
        self.assertTrue(any("beyond its reach" in c.args[1] for c in log.call_args_list))


class Generate(unittest.TestCase):
    ACCOUNT = SimpleNamespace(login=12345678, server="Demo-Server", balance=9876.54, name="Jane Trader")

    def generate(self, config=CONFIG, account=ACCOUNT, **kw):
        folder = Path(self.tmp.name)
        with mock.patch.object(engine.mt5, "account_info", return_value=account), \
                mock.patch.object(engine.mt5, "copy_ticks_range", return_value=ticks(*Reach.AROUND)), \
                mock.patch.object(engine, "IMPORTS_DIR", folder), mock.patch.object(engine, "log"):
            return engine.generate_prompt([record()], config, **kw), list(folder.iterdir())

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_native_prompt_points_at_the_file_and_has_no_prices(self):
        prompt, files = self.generate()
        self.assertEqual([f.name for f in files], [f"trades_{files[0].stem.split('_')[1]}_2026-11-19_2026-11-19.json"])
        self.assertIn(files[0].resolve().as_posix(), prompt)
        self.assertIn("draw_trades", prompt)
        self.assertNotIn("4000", prompt)
        self.assertLess(len(prompt), 1000)

    def test_file_has_nothing_private(self):
        _, files = self.generate()
        text = files[0].read_text(encoding="utf-8")
        for private in ("12345678", "Demo-Server", "9876", "Jane", "12.34"):
            self.assertNotIn(private, text)
        self.assertEqual(json.loads(text)["schema_version"], 1)

    def test_same_range_replaces_the_file(self):
        self.generate()
        self.assertEqual(len(self.generate()[1]), 1)

    def test_lines_mode_keeps_the_old_prompt(self):
        prompt, files = self.generate({**CONFIG, "draw_mode": "lines"})
        self.assertEqual(files, [])
        self.assertIn("mcp__tradingview-mcp__draw_shape", prompt)
        self.assertIn('"precio_entrada": 4000.0', prompt)

    def test_refuses_an_unknown_mode_or_another_account(self):
        with self.assertRaises(ValueError):
            self.generate({**CONFIG, "draw_mode": "boxes"})
        with self.assertRaises(RuntimeError):
            self.generate(expected_account="00000000")
        with self.assertRaises(RuntimeError):
            self.generate(account=None)

    def test_annotation_style_comes_from_the_config(self):
        data = engine.build_import([record()], {**CONFIG, "annotation": {"font_size": 14}}, "a1b2c3d4")
        self.assertEqual(data["style"]["annotation"], {**engine.ANNOTATION_DEFAULTS, "font_size": 14})
        self.assertEqual(data["style"]["exit_line"], {"color": "#9C27B0", "width": 2})


if __name__ == "__main__":
    unittest.main()
