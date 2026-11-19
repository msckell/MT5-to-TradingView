"""Where the purple exit line lands in time.

The line must start on the candle the trade really closed in and end
exit_line_duration_candles later, even on trades shorter than a minute (whose
black/red/green lines are stretched to entry + 120 s so they stay visible).

Run from the project root:  python -m unittest discover tests
Deals are synthetic: no MT5 connection or account data needed.
"""

from __future__ import annotations

import calendar
import json
import sys
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import mt5_to_tradingview as engine  # noqa: E402

CONFIG = {
    "symbol_tradingview": "ICMARKETS:XAUUSD",
    "timeframe": "1",
    "default_sl_points": 200,
    "default_tp_points": 400,
    "tp_as_close_threshold_points": 200,
    "point_size": 0.01,
    "min_diff_for_exit_line": 0.05,
    "colors": {"sl_zone": "#9598A1", "tp_zone": "#009688", "exit_line": "#9C27B0"},
    "exit_line_duration_candles": 2,
    "server_offset_override": None,
}
USER_TZ = engine.pytz.timezone("America/Argentina/Buenos_Aires")

# 2026-11-19: New York is off DST, so the ICMarkets server clock is UTC+2 and
# Buenos Aires (UTC-3) is 5 h behind it.
SERVER_MINUS_LOCAL_H = 5


def utc_s(hms: str) -> int:
    """Real Unix seconds of 2026-11-19 <hms> Buenos Aires time."""
    h, m, s = (int(x) for x in hms.split(":"))
    return calendar.timegm(datetime(2026, 11, 19, h + 3, m, s).timetuple())


def server_msc(hms: str, ms: int = 0) -> int:
    """deal.time_msc as MT5 returns it: server local time encoded as if it were UTC."""
    h, m, s = (int(x) for x in hms.split(":"))
    dt = datetime(2026, 11, 19, h + SERVER_MINUS_LOCAL_H, m, s)
    return calendar.timegm(dt.timetuple()) * 1000 + ms


def short_trade(entry_hms: str, exit_hms: str, exit_price: float, exit_ms: int = 0) -> dict:
    entry = SimpleNamespace(
        time_msc=server_msc(entry_hms), price=4000.00, type=engine.mt5.DEAL_TYPE_SELL,
        sl=4002.00, tp=3996.00, ticket=1,
    )
    exit_d = SimpleNamespace(
        time_msc=server_msc(exit_hms, exit_ms), price=exit_price, type=engine.mt5.DEAL_TYPE_BUY,
        sl=0.0, tp=0.0, ticket=2,
    )
    return {"position_id": 1, "entry": entry, "exit": exit_d, "profit_net": 1.0}


def build(entry_hms: str, exit_hms: str, exit_price: float = 3998.50, exit_ms: int = 0) -> dict:
    records = engine.build_trade_records(
        [short_trade(entry_hms, exit_hms, exit_price, exit_ms)], USER_TZ, CONFIG, {}
    )
    return records[0]


class ExitLineTime(unittest.TestCase):
    def test_two_second_scalp_starts_on_the_exit_candle(self):
        r = build("11:48:44", "11:48:46")
        self.assertTrue(r["exit_line"])
        self.assertEqual(r["exit_line_from_s_utc"], utc_s("11:48:00"))
        self.assertEqual(r["exit_line_to_s_utc"], utc_s("11:50:00"))
        # The black/red/green lines keep their 2-minute minimum.
        self.assertEqual(r["visual_exit_s_utc"], utc_s("11:48:44") + 120)

    def test_trade_longer_than_a_minute(self):
        r = build("11:52:29", "11:54:00", exit_ms=32)
        self.assertEqual(r["exit_line_from_s_utc"], utc_s("11:54:00"))
        self.assertEqual(r["exit_line_to_s_utc"], utc_s("11:56:00"))
        self.assertEqual(r["visual_exit_s_utc"], utc_s("11:54:00"))

    def test_exit_at_second_59_stays_on_its_own_candle(self):
        r = build("11:08:00", "11:09:59")
        self.assertEqual(r["exit_line_from_s_utc"], utc_s("11:09:00"))
        self.assertEqual(r["exit_line_to_s_utc"], utc_s("11:11:00"))

    def test_close_at_take_profit_has_no_exit_line(self):
        r = build("11:33:00", "11:33:20", exit_price=3996.00)
        self.assertFalse(r["exit_line"])
        self.assertIsNone(r["exit_line_from_s_utc"])
        self.assertIsNone(r["exit_line_to_s_utc"])

    def test_prompt_sends_the_exit_line_times(self):
        r = build("11:48:44", "11:48:46")
        r["idx"] = 1
        prompt = engine.build_prompt([r], CONFIG)
        data = json.loads(prompt.split("DATA:\n", 1)[1].split("\n\nWHEN DONE", 1)[0])
        t = data["trades"][0]
        self.assertEqual(t["exit_line_desde_s_utc"], utc_s("11:48:00"))
        self.assertEqual(t["exit_line_hasta_s_utc"], utc_s("11:50:00"))
        self.assertEqual(t["ts_salida_s_utc"], utc_s("11:48:44") + 120)
        self.assertIn("time: exit_line_desde_s_utc", prompt)
        self.assertIn("time: exit_line_hasta_s_utc", prompt)


if __name__ == "__main__":
    unittest.main()
