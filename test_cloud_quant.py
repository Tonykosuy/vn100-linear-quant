"""
Comprehensive Unit & Live Integration Tests for VN100 Quant 24/7 Cloud Modules:
  - market_regime (8 crash theories, rally signals, 6 stock breakout patterns)
  - vn100_scanner (structural <=5% buy-zone proximity, non-chasing guard, live 100-stock scan)
  - news_hub (RSS thumbnail extraction & pixel filtering)
  - email_digest (Morning Newspaper, EOD Report, Urgent Alert HTML integrity & zero secret leaks)
  - alerts_integrations (SHA-256 hashed dedup cooldown store)
"""

from __future__ import annotations

import datetime
import json
import math
from pathlib import Path
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET

import numpy as np

import alerts_integrations
import email_digest
import market_regime
import news_hub
import vn100_scanner


def _make_candles(closes, highs=None, lows=None, vols=None, start_date="2025-01-01"):
    base_dt = datetime.datetime.strptime(start_date, "%Y-%m-%d")
    out = []
    for i, c in enumerate(closes):
        dt = base_dt + datetime.timedelta(days=i)
        c_f = float(c)
        h_f = float(highs[i]) if highs is not None else round(c_f * 1.012, 3)
        l_f = float(lows[i]) if lows is not None else round(c_f * 0.988, 3)
        v_f = float(vols[i]) if vols is not None else 1_000_000.0
        out.append({
            "t": int(dt.timestamp()),
            "date": dt.strftime("%Y-%m-%d"),
            "datetime": dt.strftime("%Y-%m-%d 14:45"),
            "o": round(c_f * 0.998, 3),
            "h": max(h_f, c_f),
            "l": min(l_f, c_f),
            "c": c_f,
            "v": v_f,
        })
    return out


class TestCloudQuant(unittest.TestCase):
    def test_01_crash_vs_bull_regime(self):
        rng = np.random.default_rng(42)
        n = 250

        # --- CRASH FIXTURE ---
        # Steep bubble run-up followed by 6 heavy-volume distribution days
        t = np.linspace(0, 1, n - 10)
        up_curve = 1100.0 * np.exp(0.28 * t * t + 0.12 * t)
        dist_tail = [up_curve[-1]]
        for step_drop in (-0.012, -0.015, 0.002, -0.019, -0.014, -0.022, -0.011, -0.018, -0.015, -0.021):
            dist_tail.append(dist_tail[-1] * (1.0 + step_drop))
        vni_crash_c = np.concatenate([up_curve, np.array(dist_tail[1:])])
        vni_crash_v = np.full(n, 500_000_000.0)
        for k in range(n - 10, n):
            vni_crash_v[k] = vni_crash_v[k - 1] * 1.18
        vni_crash_candles = _make_candles(vni_crash_c, vols=vni_crash_v)

        # 25 stocks tightly coupled and collapsing synchronously at the end
        common_shock = np.concatenate([rng.normal(0.001, 0.008, n - 10), np.full(10, -0.032)])
        cmap_crash = {}
        board_crash = []
        for idx in range(25):
            sym = f"STK{idx:02d}"
            rets = 0.8 * common_shock + rng.normal(0.0, 0.003, n)
            px = 40.0 * np.exp(np.cumsum(rets))
            cmap_crash[sym] = _make_candles(px)
            chg = -6.7 if idx < 6 else (-3.5 if idx < 15 else -1.5)
            board_crash.append({
                "symbol": sym if idx > 0 else "SSI",
                "change_pct": chg,
                "foreign_buy_vol": 100_000,
                "foreign_sell_vol": 1_200_000,
                "price_vnd": 35_000,
            })

        macro_crash = {
            "by_code": {
                "CBOE VIX": {"price": 33.0, "change_5d_pct": 28.0},
                "S&P 500": {"price": 5200.0, "change_5d_pct": -4.5, "above_ma50": False},
                "DXY": {"price": 106.5, "change_5d_pct": 2.1},
                "US 10Y": {"price": 4.9, "change_5d_pct": 5.0},
            }
        }
        mat_crash = market_regime.build_vn100_return_matrix(cmap_crash)
        res_crash = market_regime.compute_crash_early_warning(vni_crash_candles, board_crash, mat_crash, macro_crash)
        self.assertGreaterEqual(res_crash["crash_risk_score"], 68.0)
        self.assertIn(res_crash["regime_code"], ("HIGH_RISK", "RED_ALERT"))

        # --- HEALTHY BULL FIXTURE ---
        vni_bull_c = 1200.0 * np.exp(np.linspace(0, 0.14, n) + rng.normal(0, 0.002, n).cumsum() * 0.1)
        vni_bull_v = np.full(n, 600_000_000.0)
        vni_bull_candles = _make_candles(vni_bull_c, vols=vni_bull_v)
        cmap_bull = {}
        board_bull = []
        for idx in range(25):
            sym = f"BUL{idx:02d}"
            px = 30.0 * np.exp(np.linspace(0, 0.16, n) + rng.normal(0.0005, 0.011, n).cumsum() * 0.25)
            cmap_bull[sym] = _make_candles(px)
            board_bull.append({
                "symbol": sym,
                "change_pct": 1.1,
                "foreign_buy_vol": 500_000,
                "foreign_sell_vol": 300_000,
                "price_vnd": 35_000,
            })
        macro_bull = {
            "by_code": {
                "CBOE VIX": {"price": 14.2, "change_5d_pct": -4.0},
                "S&P 500": {"price": 5900.0, "change_5d_pct": 1.8, "above_ma50": True},
                "DXY": {"price": 101.2, "change_5d_pct": -0.5},
                "US 10Y": {"price": 4.1, "change_5d_pct": -1.0},
            }
        }
        mat_bull = market_regime.build_vn100_return_matrix(cmap_bull)
        res_bull = market_regime.compute_crash_early_warning(vni_bull_candles, board_bull, mat_bull, macro_bull)
        self.assertLess(res_bull["crash_risk_score"], 38.0)
        self.assertEqual(res_bull["regime_code"], "SAFE")

    def test_02_stock_breakout_patterns(self):
        # 1. VCP fixture: long Stage 2 uptrend + progressive tightening + dry volume
        n = 160
        base = np.linspace(30.0, 50.0, n - 20)
        # 20D range ~8%, 10D range ~4.5%, 5D range ~2.0%
        tail_c = np.array([
            49.0, 51.0, 48.0, 50.5, 48.5, 50.8, 49.0, 50.6, 49.3, 50.7,
            49.6, 50.6, 49.8, 50.7, 50.0, 50.5, 50.2, 50.6, 50.3, 50.7,
        ])
        tail_h = tail_c * np.array([
            1.04, 1.03, 1.02, 1.03, 1.02, 1.02, 1.01, 1.015, 1.01, 1.01,
            1.012, 1.01, 1.008, 1.008, 1.007, 1.006, 1.005, 1.005, 1.004, 1.005,
        ])
        tail_l = tail_c * np.array([
            0.96, 0.97, 0.965, 0.97, 0.975, 0.98, 0.982, 0.985, 0.988, 0.988,
            0.988, 0.99, 0.99, 0.992, 0.993, 0.994, 0.995, 0.995, 0.996, 0.996,
        ])
        vols = np.concatenate([np.full(n - 20, 1_500_000.0), np.full(15, 900_000.0), np.full(5, 450_000.0)])
        vcp_candles = _make_candles(
            np.concatenate([base, tail_c]),
            highs=np.concatenate([base * 1.015, tail_h]),
            lows=np.concatenate([base * 0.985, tail_l]),
            vols=vols,
        )
        vni_map = {c["date"]: 1200.0 for c in vcp_candles}
        vcp_res = market_regime.score_stock_breakout_signals("VCP1", vcp_candles, None, vni_map)
        self.assertIn("VCP", vcp_res["patterns"])

        # 2. TTM Squeeze + Pocket Pivot + RS New High
        c_sq = np.concatenate([np.full(80, 40.0), np.full(20, 40.1)])
        c_sq[-1] = 41.2
        h_sq = c_sq * 1.003
        l_sq = c_sq * 0.997
        v_sq = np.full(100, 500_000.0)
        # Create one down-day inside prior 10 bars with vol 800k, and last up-day with 1.4M
        c_sq[-6] = 39.8
        v_sq[-6] = 800_000.0
        v_sq[-1] = 1_400_000.0
        sq_candles = _make_candles(c_sq, highs=h_sq, lows=l_sq, vols=v_sq)
        vni_flat = {c["date"]: 1200.0 for c in sq_candles}
        sq_res = market_regime.score_stock_breakout_signals("SQZ1", sq_candles, None, vni_flat)
        self.assertIn("TTM_SQUEEZE", sq_res["patterns"])
        self.assertIn("POCKET_PIVOT", sq_res["patterns"])
        self.assertIn("RS_NEW_HIGH", sq_res["patterns"])

        # 3. Wyckoff Spring: pierce below 20D low (38.0) on bar -2 then reclaim strongly with volume
        c_wy = np.full(70, 40.0)
        l_wy = np.full(70, 38.5)
        h_wy = np.full(70, 41.0)
        v_wy = np.full(70, 600_000.0)
        l_wy[-2] = 37.2
        c_wy[-2] = 39.6
        h_wy[-2] = 40.0
        v_wy[-2] = 1_500_000.0
        c_wy[-1] = 40.5
        wy_candles = _make_candles(c_wy, highs=h_wy, lows=l_wy, vols=v_wy)
        wy_res = market_regime.score_stock_breakout_signals("WYK1", wy_candles)
        self.assertIn("WYCKOFF_SPRING", wy_res["patterns"])

    def test_03_structural_buy_proximity_no_false_chase(self):
        b_lad = [{"price": 40.0}, {"price": 38.5}, {"price": 37.0}, {"price": 35.5}]
        s_lad = [{"price": 45.0}, {"price": 47.0}, {"price": 49.0}, {"price": 51.0}]
        sl_lv = [{"price": 34.2}, {"price": 33.0}]

        self.assertEqual(vn100_scanner.compute_buy_zone_proximity(32.5, b_lad, s_lad, sl_lv)["proximity_status"], "BROKEN_SL")
        self.assertEqual(vn100_scanner.compute_buy_zone_proximity(39.2, b_lad, s_lad, sl_lv)["proximity_status"], "IN_BUY_ZONE")
        p_near = vn100_scanner.compute_buy_zone_proximity(41.8, b_lad, s_lad, sl_lv, near_buy_pct=5.0)
        self.assertEqual(p_near["proximity_status"], "NEAR_BUY_5PCT")
        self.assertEqual(p_near["dist_to_buy_pct"], 4.5)
        self.assertEqual(vn100_scanner.compute_buy_zone_proximity(44.2, b_lad, s_lad, sl_lv)["proximity_status"], "NEAR_SELL_5PCT")

        # Parabolic spike stock: 80 days flat at 40K, then 12 days spiking to 54K (+35%)
        px = np.concatenate([np.full(140, 40.0), np.linspace(40.5, 54.0, 12)])
        candles = _make_candles(px)
        quote = {"symbol": "PAR1", "price": 54.0, "ref_price": 53.0, "change_pct": 1.89, "total_vol": 2_000_000, "total_val_vnd": 100e9}
        res = vn100_scanner.build_structural_stock_ladders("PAR1", candles, quote, near_buy_pct=5.0)
        self.assertIsNotNone(res)
        self.assertGreater(res["dist_to_buy_pct"], 5.0)
        self.assertNotIn(res["proximity_status"], ("IN_BUY_ZONE", "NEAR_BUY_5PCT"))

        # Pre-market zero live volume fallback must still preserve 20D historical liquidity
        quote_zero = {"symbol": "PRE1", "price": 40.0, "ref_price": 40.0, "change_pct": 0.0, "total_vol": 0.0, "total_val_vnd": 0.0}
        res_zero = vn100_scanner.build_structural_stock_ladders("PRE1", _make_candles(np.full(100, 40.0)), quote_zero, near_buy_pct=5.0)
        self.assertIsNotNone(res_zero)
        self.assertGreater(res_zero["avg_vol_20d"], 100_000.0)
        self.assertGreater(res_zero["effective_val_vnd"], 5e9)

    def test_04_rss_image_extraction(self):
        it_enc = ET.fromstring('<item><title>A</title><enclosure url="https://cdn.vn/a.jpg" type="image/jpeg"/></item>')
        self.assertEqual(news_hub._extract_rss_image(it_enc, ""), "https://cdn.vn/a.jpg")

        it_media = ET.fromstring('<item xmlns:media="http://search.yahoo.com/mrss/"><title>B</title><media:thumbnail url="https://cdn.vn/b.webp"/></item>')
        self.assertEqual(news_hub._extract_rss_image(it_media, ""), "https://cdn.vn/b.webp")

        it_desc = ET.fromstring('<item><title>C</title></item>')
        self.assertEqual(news_hub._extract_rss_image(it_desc, '<a href="x"><img src="https://cdn.vn/c.png"></a>'), "https://cdn.vn/c.png")

        # Reject tracking pixel / svg
        self.assertEqual(news_hub._extract_rss_image(it_desc, '<img src="https://cdn.vn/1x1.gif">'), "")
        self.assertEqual(news_hub._extract_rss_image(it_desc, '<img src="https://cdn.vn/logo.svg">'), "")

    def test_05_email_templates_and_no_secret_leak(self):
        sample_stock = {
            "symbol": "FPT",
            "company_vi": "CTCP FPT",
            "current_price": 48.5,
            "change_pct": -0.6,
            "core_buy_price": 47.2,
            "dist_to_buy_pct": 2.75,
            "first_sell_price": 52.0,
            "hard_stop_loss": 42.5,
            "composite_score": 71.4,
            "risk_reward": 1.95,
            "proximity_status": "NEAR_BUY_5PCT",
            "proximity_label_vi": "Cách Mốc Mua 47.2K chỉ +2.8%",
            "q1": 46.8,
            "q2": 49.0,
            "q3": 52.5,
            "sma50": 47.5,
            "rsi14": 41.2,
            "buy_ladder": [{"price": 47.2, "alloc_pct": 15}, {"price": 46.2, "alloc_pct": 25}, {"price": 45.0, "alloc_pct": 30}, {"price": 44.0, "alloc_pct": 30}],
            "sell_ladder": [{"price": 52.0, "alloc_pct": 20}, {"price": 54.0, "alloc_pct": 25}, {"price": 56.0, "alloc_pct": 30}, {"price": 58.0, "alloc_pct": 25}],
            "fundamentals": {"available": True, "pe": 14.2, "pb": 2.9, "roe_pct": 24.5, "fair_value_k": 55.0, "margin_of_safety_pct": 13.4},
            "breakout": {"breakout_score": 68.0, "patterns": [], "pivot_price": 50.0, "dist_to_pivot_pct": 3.1, "summary_vi": "Đang nén nền"},
            "in_portfolio": True,
            "analysis_thesis": "Cách mốc mua 2.8% ngay vùng hỗ trợ Q1.",
        }
        regime = {
            "crash_risk_score": 28.0,
            "regime_code": "SAFE",
            "regime_label_vi": "AN TOÀN — XU HƯỚNG ỔN ĐỊNH",
            "equity_guidance_vi": "Tỷ trọng 75% cổ phiếu.",
            "rally_opportunity_score": 62.0,
            "rally_label_vi": "Đang tích lũy nền",
            "rally_active_triggers": ["SMART_FLOW_COOL_VOL"],
            "vni_close": 1650.2,
            "vni_change_1d_pct": 0.45,
            "pct_vn100_above_ma50": 64.0,
            "foreign_net_bil": 120.0,
            "floor_hits": 0,
            "signals": [{"id": "C1", "name": "Phân phối", "theory": "O'Neil", "score_0_100": 20.0, "level": "LOW", "metric": "1 ngày", "explanation": "Ổn"}],
            "global_macro": {"assets": [{"code": "CBOE VIX", "price": 17.5, "change_1d_pct": -2.1}]},
            "backtest_5y": {"ok": True, "bars_tested": 1200, "detected_early_count": 4, "drawdowns_ge_10pct": 5, "early_detection_rate_pct": 80.0, "avg_lead_days_before_trough": 18.0, "ftd_winrate_20d_pct": 68.0, "ftd_avg_ret_20d_pct": 3.4},
        }
        news_bundle = {
            "total_scanned": 50,
            "portfolio_news": [{"id": "n1", "title": "FPT ký hợp đồng AI", "url": "https://vnexpress.net/a", "image_url": "https://cdn.vn/fpt.jpg", "summary": "Chi tiết...", "source": "VnExpress", "published_at": "2026-11-30 07:00", "sentiment_score": 24, "sentiment_label": "Tích cực", "tickers": ["FPT"]}],
            "vn100_corporate_news": [],
            "vn_macro_news": [],
            "international_news": [],
            "breaking_alerts": [],
        }
        scan_res = {
            "total_scanned": 100,
            "elapsed_sec": 12.3,
            "near_buy_candidates": [sample_stock],
            "breakout_candidates": [sample_stock],
            "by_symbol": {"FPT": sample_stock},
        }
        pf_res = {
            "risk_profile": "balanced",
            "summary": {"total_nav_vnd": 200_000_000, "cash_vnd": 50_000_000, "cash_ratio_pct": 25.0, "stock_ratio_pct": 75.0, "total_intraday_pnl_vnd": 1_500_000, "total_unrealized_pnl_vnd": 8_000_000, "total_unrealized_pnl_pct": 5.6, "cash_health_label": "Cân bằng"},
            "holdings": [{"symbol": "FPT", "shares": 1000, "avg_price": 46.5, "current_price": 48.5, "intraday_change_pct": 0.5, "intraday_pnl_vnd": 500_000, "unrealized_pnl_vnd": 2_000_000, "unrealized_pnl_pct": 4.3, "weight_pct": 24.2, "buy_ladder": sample_stock["buy_ladder"], "sell_ladder": sample_stock["sell_ladder"], "stop_loss": 42.5, "action_advice": "Giữ"}],
        }

        for subj, html_b, txt_b in (
            email_digest.build_morning_newspaper_email(news_bundle, regime, scan_res, pf_res),
            email_digest.build_eod_portfolio_report_email(pf_res, scan_res, regime, news_bundle),
            email_digest.build_urgent_alert_email([{"priority": "HIGH", "category": "VN100_NEAR_BUY", "symbol": "FPT", "kind": "MUA", "title": "FPT sát vùng mua", "detail": "OK", "url": ""}], pf_res, regime, [sample_stock]),
        ):
            self.assertTrue(len(subj) > 10)
            self.assertIn("FPT", html_b)
            self.assertIn("47.2K", html_b)
            self.assertNotIn("app_password", html_b.lower())
            self.assertTrue(len(txt_b) > 20)

    def test_06_hashed_dedup_store(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "dedup.json"
            k = "PF_BUY|SECRET_SYM_XYZ|42.5"
            fresh1 = alerts_integrations.filter_and_mark_dedup([(k, 3600)], dry_run=False, dedup_file=f)
            self.assertIn(k, fresh1)
            raw_txt = f.read_text(encoding="utf-8")
            self.assertNotIn("SECRET_SYM_XYZ", raw_txt)

            fresh2 = alerts_integrations.filter_and_mark_dedup([(k, 3600)], dry_run=False, dedup_file=f)
            self.assertNotIn(k, fresh2)

            # Force expiry in past
            data = json.loads(raw_txt)
            expired_data = {hk: time.time() - 10.0 for hk in data}
            f.write_text(json.dumps(expired_data), encoding="utf-8")
            fresh3 = alerts_integrations.filter_and_mark_dedup([(k, 3600)], dry_run=False, dedup_file=f)
            self.assertIn(k, fresh3)

    def test_07_live_full_vn100_scan(self):
        res = vn100_scanner.scan_full_vn100(portfolio_symbols=["VIC", "VHM"], near_buy_pct=5.0, deep_enrich=True)
        self.assertTrue(res["ok"])
        self.assertGreaterEqual(res["total_scanned"], 95)
        self.assertLess(res["elapsed_sec"], 45.0)
        reg = res["market_regime"]
        self.assertTrue(0.0 <= float(reg["crash_risk_score"]) <= 100.0)
        self.assertTrue(0.0 <= float(reg["rally_opportunity_score"]) <= 100.0)
        self.assertEqual(len(reg["signals"]), 8)
        self.assertTrue(len(res["near_buy_candidates"]) >= 3 or len(res["breakout_candidates"]) >= 1)

        with tempfile.TemporaryDirectory() as td:
            snap_path = Path(td) / "vn100_public_snapshot.json"
            vn100_scanner.save_public_vn100_snapshot(res, out_path=snap_path)
            raw = snap_path.read_text(encoding="utf-8")
            self.assertNotIn("@gmail.com", raw.lower())
            self.assertNotIn("app_password", raw.lower())
            self.assertNotIn("cash_vnd", raw.lower())
            parsed = json.loads(raw)
            self.assertGreaterEqual(len(parsed["ladders_by_symbol"]), 95)


if __name__ == "__main__":
    unittest.main(verbosity=2)
