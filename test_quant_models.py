"""
Unit tests for quant_models.py (GARCH, EGARCH, GJR, GBM-MC, ARIMA-GARCH, LSTM,
ADF, ARCH-LM, Kupiec POF, Time-Machine, Walk-Forward). Offline tests use synthetic
GARCH-generated prices; the last test uses live SSI data (skipped if unreachable).
"""

import json
import math
import time
import unittest

import numpy as np

import quant_models as qm


def synthetic_candles(n=700, seed=7, s0=50.0, start_ts=1_600_000_000):
    """Daily OHLCV generated from a true GARCH(1,1) process (known parameters)."""
    rng = np.random.default_rng(seed)
    omega, alpha, beta = 4e-6, 0.10, 0.86
    sig2 = omega / (1 - alpha - beta)
    price = s0
    out = []
    for i in range(n):
        eps = math.sqrt(sig2) * rng.standard_normal()
        o = price * (1 + 0.2 * eps)
        c = price * math.exp(eps)
        rng_amp = abs(eps) + 0.004
        h = max(o, c) * (1 + rng_amp * 0.4)
        l = min(o, c) * (1 - rng_amp * 0.4)
        out.append({
            "t": start_ts + i * 86400,
            "date": time.strftime("%Y-%m-%d", time.gmtime(start_ts + i * 86400)),
            "datetime": "", "o": o, "h": h, "l": l, "c": c, "v": 1e6,
        })
        price = c
        sig2 = omega + alpha * eps ** 2 + beta * sig2
    return out


class TestQuantModels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.candles = synthetic_candles()
        cls.feats = qm.extract_ohlcv_features(cls.candles)
        cls.rets = cls.feats["log_returns"]

    def test_01_features(self):
        f = self.feats
        self.assertEqual(len(f["log_returns"]), len(self.candles) - 1)
        self.assertTrue(np.all(f["highs"] >= f["lows"]))
        self.assertTrue(np.all(f["hl_amplitude"] >= 0))

    def test_02_adf_price_vs_returns(self):
        adf_r = qm.run_adf_test(self.rets)
        self.assertTrue(adf_r["is_stationary"])
        # a pure random walk must NOT be stationary
        rw = np.cumsum(np.random.default_rng(1).standard_normal(800))
        self.assertFalse(qm.run_adf_test(rw)["is_stationary"])

    def test_03_arch_lm_detects_clustering(self):
        res = qm.run_arch_lm_test(self.rets, lags=5)
        self.assertTrue(res["has_arch_effect"])
        iid = np.random.default_rng(3).standard_normal(800) * 0.01
        self.assertGreater(qm.run_arch_lm_test(iid, lags=5)["p_value"], 0.01)

    def test_04_garch_recovers_persistence(self):
        g = qm.fit_garch11(self.rets)
        self.assertGreater(g["persistence"], 0.5)
        self.assertLess(g["persistence"], 0.995)
        self.assertGreater(g["next_vol"], 0)
        self.assertEqual(len(g["sigma_series"]), len(self.rets))

    def test_05_egarch_gjr(self):
        r = qm.fit_egarch_and_gjr(self.rets)
        eg, gjr = r["egarch"], r["gjr_garch"]
        self.assertGreaterEqual(eg["t_crit_95"], 1.96)
        self.assertGreater(eg["next_vol"], 0)
        self.assertGreater(gjr["next_vol"], 0)
        self.assertGreaterEqual(eg["student_t_nu"], 4.0)

    def test_06_horizon_bands_ordering(self):
        g = qm.fit_garch11(self.rets)
        e = qm.fit_egarch_and_gjr(self.rets)["egarch"]
        s0 = float(self.feats["closes"][-1])
        prev_w = 0
        for bars in (1, 5, 10, 21):
            f = qm.forecast_volatility_horizon(s0, 0.0, g, e, bars)
            self.assertLess(f["band_95_egarch"][0], f["band_68_egarch"][0])
            self.assertGreater(f["band_95_egarch"][1], f["band_68_egarch"][1])
            w = f["band_95_egarch"][1] - f["band_95_egarch"][0]
            self.assertGreater(w, prev_w)  # wider with horizon
            prev_w = w

    def test_07_gbm_monte_carlo(self):
        closes, rets = self.feats["closes"], self.rets
        res = qm.run_gbm_monte_carlo(closes, rets, float(np.std(rets)), max_horizon=21, num_paths=2000)
        cone = res["cone_series"]
        self.assertEqual(len(cone), 21)
        for pt in cone:
            self.assertLess(pt["p5"], pt["p50"])
            self.assertLess(pt["p50"], pt["p95"])
        self.assertGreater(cone[-1]["p95"] - cone[-1]["p5"], cone[0]["p95"] - cone[0]["p5"])
        for h in res["horizons"].values():
            self.assertTrue(0 <= h["prob_up_pct"] <= 100)

    def test_08_arima_garch(self):
        e = qm.fit_egarch_and_gjr(self.rets)["egarch"]
        res = qm.fit_arima_garch(self.feats["closes"], self.rets, e, 21)
        self.assertEqual(len(res["trajectory"]), 21)
        for pt in res["trajectory"]:
            self.assertLess(pt["low_95"], pt["price"])
            self.assertGreater(pt["high_95"], pt["price"])

    def test_09_lstm(self):
        e = qm.fit_egarch_and_gjr(self.rets)["egarch"]
        res = qm.fit_and_forecast_lstm(self.candles[-200:], qm.extract_ohlcv_features(self.candles[-200:]),
                                       e["next_vol"], 21, epochs=15)
        self.assertEqual(len(res["trajectory"]), 21)
        self.assertLessEqual(res["final_loss"], res["initial_loss"] * 1.05)
        for pt in res["trajectory"]:
            self.assertGreaterEqual(pt["high"], pt["low"])
            self.assertTrue(np.isfinite(pt["close"]))

    def test_10_kupiec_pof_on_true_model(self):
        r = qm.fit_egarch_and_gjr(self.rets)["egarch"]
        k = qm.run_kupiec_pof_test(self.feats["closes"], self.feats["highs"], self.feats["lows"],
                                   self.rets, r["sigma_series"], r["t_crit_95"])
        self.assertGreater(k["coverage_95_pct"], 90.0)
        self.assertGreaterEqual(k["lr_pof_stat"], 0.0)

    def test_11_time_machine_has_no_lookahead(self):
        anchor = self.candles[400]["date"]
        res = qm.run_historical_cutoff_forecast(self.candles, "3M", anchor)
        self.assertLessEqual(res["train_end_date"], anchor)
        self.assertGreater(res["future_start_date"], res["train_end_date"])
        for h in res["horizons"].values():
            self.assertTrue(h["actual"]["available"])
            self.assertGreater(h["actual"]["date"], res["train_end_date"])

    def test_12_walk_forward_matrix(self):
        wf = qm.run_walk_forward_backtest_matrix(self.candles, num_checkpoints=6)
        self.assertTrue(wf["available"])
        self.assertEqual(set(wf["timeframes"]), {"1W", "2W", "1M", "3M", "6M", "1Y"})
        for tf in wf["timeframes"].values():
            for h in tf["horizons"].values():
                self.assertTrue(0 <= h["direction_accuracy_pct"] <= 100)
                self.assertTrue(0 <= h["coverage_95_pct"] <= 100)

    def test_13_full_suite_json_serializable(self):
        res = qm.compute_quant_forecast_suite(self.candles[-65:], self.candles, "3M", None)
        txt = json.dumps(res, allow_nan=False)
        self.assertIn("multi_horizon_forecasts", txt)

    def test_14_live_data(self):
        try:
            import quant_engine
            now = int(time.time())
            c = quant_engine.fetch_ohlcv_with_proof("FPT", "1D", now - 5 * 365 * 86400, now)["candles"]
        except Exception as exc:  # network unavailable
            self.skipTest(f"Live API unavailable: {exc}")
        res = qm.compute_quant_forecast_suite(c[-65:], c, "3M", "2024-03-31")
        json.dumps(res, allow_nan=False)
        self.assertEqual(res["historical_cutoff_backtest"]["anchor_date"][:7], "2024-03")

    def test_15_indicator_funnel_and_portfolio(self):
        import indicator_funnel

        q_suite = qm.compute_quant_forecast_suite(self.candles[-65:], self.candles, "1M", None)
        closes = self.feats["closes"]
        c0 = float(closes[-1])
        reg_mock = {"a": 0.05, "b": c0 * 0.95}
        grp_mock = {"q1": c0 * 0.96, "q2": c0, "q3": c0 * 1.05, "current_zone": "Q1_Q2", "current_zone_label": "Vùng tích lũy Q1–Q2"}
        sr_mock = {"supports": [{"price": c0 * 0.95}], "resistances": [{"price": c0 * 1.06}]}
        sci_mock = {"composite_score": 0.4}

        res = indicator_funnel.compute_indicator_funnel_suite(
            active_candles=self.candles[-30:],
            all_daily_candles=self.candles,
            current_price=c0,
            regression=reg_mock,
            grouped=grp_mock,
            support_resistance=sr_mock,
            scientific_signals=sci_mock,
            quant_forecast_suite=q_suite,
        )
        txt = json.dumps(res, allow_nan=False)
        self.assertIn("indicators_backtest", txt)
        self.assertTrue(res["available"])
        self.assertEqual(len(res["group_summary"]), 6)
        self.assertEqual(len(res["indicators_backtest"]), 26)
        self.assertEqual(len(res["funnel"]["stages"]), 6)
        self.assertEqual(set(res["risk_profile_zones"]), {"safety", "balanced", "high_risk"})
        for prof in res["risk_profile_zones"].values():
            self.assertEqual(set(prof["horizons"]), {"1D", "3D", "1W", "2W", "1M", "3M"})

        def _fake_analyze(symbol="FPT", **kwargs):
            return {
                "symbol": symbol,
                "quote": {"price": c0, "ref_price": c0 * 0.99, "change_pct": 1.01, "company_name": "Demo Corp"},
                "quant_models": q_suite,
                "indicator_funnel": res,
            }

        pf = indicator_funnel.analyze_portfolio_holdings(
            {
                "cash_vnd": 100_000_000,
                "risk_profile": "safety",
                "holdings": [{"symbol": "FPT", "shares": 1000, "avg_price": c0 * 0.95}],
            },
            analyze_fn=_fake_analyze,
        )
        json.dumps(pf, allow_nan=False)
        self.assertEqual(pf["summary"]["holdings_count"], 1)
        self.assertEqual(set(pf["future_projections"]), {"1D", "3D", "1W", "2W", "1M", "3M"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
