"""
Automated verification tests for VN100 Linear Quant & Grouped Quartile Analyzer.
Checks live SSI VN100 API connectivity, OHLCV history across 1W/1M/6M/1Y,
OLS linear regression accuracy against numpy.polyfit, and grouped quartile math.
"""

import unittest
import numpy as np
import quant_engine


class TestVN100QuantEngine(unittest.TestCase):
    def test_01_live_vn100_board(self):
        board = quant_engine.fetch_vn100_board()
        self.assertEqual(board["count"], 100, "VN100 basket must return 100 stocks")
        symbols = {s["symbol"] for s in board["stocks"]}
        for expected in ("FPT", "VCB", "HPG", "ACB"):
            self.assertIn(expected, symbols)

    def test_02_linear_regression_matches_numpy_polyfit(self):
        sample_y = [48.2, 48.5, 49.1, 48.8, 49.4, 50.0, 49.7, 50.3, 50.8, 51.2]
        reg = quant_engine.compute_linear_regression(sample_y)
        x = np.arange(len(sample_y), dtype=float)
        y = np.array(sample_y, dtype=float)
        np_a, np_b = np.polyfit(x, y, 1)

        self.assertAlmostEqual(reg["a"], float(np_a), places=9)
        self.assertAlmostEqual(reg["b"], float(np_b), places=9)
        self.assertEqual(reg["n"], len(sample_y))

    def test_03_grouped_quartiles_formula_and_invariants(self):
        # Known grouped dataset with 20 values
        sample_y = [
            10, 11, 12, 13,
            14, 15, 16, 17, 18, 19,
            20, 21, 22, 23, 24, 25,
            26, 27, 28, 30,
        ]
        grp = quant_engine.compute_grouped_quartiles(sample_y, num_groups=5)
        self.assertEqual(grp["n"], 20)
        self.assertEqual(grp["k"], 5)
        total_freq = sum(g["freq"] for g in grp["groups"])
        self.assertEqual(total_freq, 20)
        self.assertEqual(grp["groups"][-1]["cum_freq"], 20)
        self.assertLessEqual(grp["y_min"], grp["q1"])
        self.assertLessEqual(grp["q1"], grp["q2"])
        self.assertLessEqual(grp["q2"], grp["q3"])
        self.assertLessEqual(grp["q3"], grp["y_max"])
        self.assertAlmostEqual(grp["iqr"], grp["q3"] - grp["q1"], places=4)

    def test_04_live_stock_analysis_all_timeframes(self):
        for tf in ("1W", "2W", "1M", "3M", "6M", "1Y"):
            res = quant_engine.analyze_stock("FPT", timeframe=tf, num_groups=5)
            self.assertEqual(res["symbol"], "FPT")
            self.assertEqual(res["timeframe"], tf)
            self.assertGreaterEqual(len(res["observations"]), 2)
            # Check numpy alignment on real market data
            y_vals = [o["y"] for o in res["observations"]]
            x_vals = np.arange(len(y_vals), dtype=float)
            np_a, np_b = np.polyfit(x_vals, np.array(y_vals, dtype=float), 1)
            self.assertAlmostEqual(res["regression"]["a"], float(np_a), places=8)
            self.assertAlmostEqual(res["regression"]["b"], float(np_b), places=8)

            grp = res["grouped_stats"]
            self.assertEqual(sum(g["freq"] for g in grp["groups"]), grp["n"])
            self.assertLessEqual(grp["y_min"], grp["q1"])
            self.assertLessEqual(grp["q1"], grp["q2"])
            self.assertLessEqual(grp["q2"], grp["q3"])
            self.assertLessEqual(grp["q3"], grp["y_max"])
            # Ultra-narrow Q2 band <= 5% of total price span
            q2_lo, q2_hi = grp["q2_narrow_band"]
            self.assertLess(q2_lo, grp["q2"])
            self.assertGreater(q2_hi, grp["q2"])
            span = max(0.05, grp["y_max"] - grp["y_min"])
            self.assertLessEqual(q2_hi - q2_lo, span * 0.05 + 1e-4)

            self.assertEqual(set(res["multi_timeframe"].keys()), {"1W", "2W", "1M", "3M", "6M", "1Y"})
            self.assertIn("quant_models", res)
            self.assertEqual(set(res["quant_models"]["multi_horizon_forecasts"]), {"1W", "2W", "1M"})
            sr = res["support_resistance"]
            self.assertGreaterEqual(len(sr["supports"]), 1)
            self.assertGreaterEqual(len(sr["resistances"]), 1)

            sci = res["scientific_signals"]
            self.assertEqual(len(sci["methods_research"]), 6)
            self.assertIn("trade_plan", sci)
            self.assertIn("signals", sci)

    def test_05_support_resistance_detection(self):
        # Synthetic W-shape / M-shape bars around current_price = 52.0
        candles = []
        pattern = [50, 52, 55, 53, 51, 49, 51, 54, 56, 53, 50, 49.5, 52, 54.5, 52.0]
        for i, c in enumerate(pattern):
            candles.append(
                {
                    "t": 1790000000 + i * 86400,
                    "date": f"2026-10-{i + 1:02d}",
                    "datetime": f"2026-10-{i + 1:02d} 09:00",
                    "o": c - 0.3,
                    "h": c + 0.6,
                    "l": c - 0.6,
                    "c": c,
                    "v": 100000 + i * 5000,
                }
            )
        sr = quant_engine.compute_support_resistance(candles, current_price=52.0)
        self.assertGreaterEqual(len(sr["supports"]), 1)
        self.assertGreaterEqual(len(sr["resistances"]), 1)
        self.assertGreater(len(sr["pivot_points"]), 0)
        for s in sr["supports"]:
            self.assertLessEqual(s["price"], 52.0 + 1e-6)
        for r in sr["resistances"]:
            self.assertGreater(r["price"], 52.0 - 1e-6)

    def test_06_scientific_signals_and_methods(self):
        # Oscillating bars testing both Q1 demand absorption (BUY_Q1) and Q3 supply rejection (SELL_Q3)
        candles = []
        # Alternating sharp swings between ~40 (Q1) and ~60 (Q3)
        raw_bars = [
            (50, 51, 49, 50, 100000),
            (52, 53, 51, 52, 110000),
            (56, 58, 55, 57, 130000),
            (59, 61, 58.5, 60, 220000),   # near Q3
            (60, 62.5, 58, 58.2, 290000), # supply rejection upper wick at Q3
            (55, 56, 52, 53, 140000),
            (48, 49, 45, 46, 150000),
            (42, 43, 39.5, 40, 240000),   # near Q1
            (39.5, 42.5, 38.5, 42.2, 310000), # demand absorption lower wick at Q1
            (45, 47, 44, 46.5, 160000),
            (51, 52, 49, 50.5, 120000),
            (58, 61, 57, 57.5, 280000),   # supply rejection at Q3
            (52, 53, 49, 50, 140000),
            (43, 44, 39, 41.8, 300000),   # demand absorption at Q1
            (48, 50, 47, 49.5, 150000),
        ]
        for i, (o, h, l, c, v) in enumerate(raw_bars):
            candles.append(
                {
                    "t": 1790000000 + i * 86400,
                    "date": f"2026-10-{i + 1:02d}",
                    "datetime": f"2026-10-{i + 1:02d} 09:00",
                    "o": float(o),
                    "h": float(h),
                    "l": float(l),
                    "c": float(c),
                    "v": float(v),
                }
            )
        y_vals = [b["c"] for b in candles]
        reg = quant_engine.compute_linear_regression(y_vals)
        grp = quant_engine.compute_grouped_quartiles(y_vals, num_groups=5)
        sr = quant_engine.compute_support_resistance(candles, current_price=y_vals[-1])
        sci = quant_engine.compute_scientific_signals(candles, y_vals, reg, grp, sr)

        self.assertGreaterEqual(len(sci["buy_signals"]), 1, "Must detect scientific BUY_Q1 signal")
        self.assertGreaterEqual(len(sci["sell_signals"]), 1, "Must detect scientific SELL_Q3 signal")
        for s in sci["buy_signals"]:
            self.assertGreaterEqual(s["score"], 60)
            self.assertEqual(s["type"], "BUY_Q1")
        for s in sci["sell_signals"]:
            self.assertGreaterEqual(s["score"], 60)
            self.assertEqual(s["type"], "SELL_Q3")
        self.assertEqual(len(sci["methods_research"]), 6)
        self.assertGreater(sci["trade_plan"]["risk_reward"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
