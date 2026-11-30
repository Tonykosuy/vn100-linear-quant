"""
Ultra-Fast Two-Tier Full VN100 Scanner & <=5% Structural Buy-Zone Proximity Engine.

Architecture optimized for free serverless execution (< 25s total for all 100 stocks):
  - Tier 1 (~2.5s): 1 SSI VN100 live board call + 20-thread 1Y daily OHLCV fetch
    (SSI primary, Entrade fallback) + VNINDEX 5Y & global macro concurrent fetch.
  - Tier 2 (~2s): Vectorized OLS, 3M Grouped Quartiles, Support/Resistance, Auto-Trendlines,
    Early Breakout patterns (VCP, TTM Squeeze, Pocket Pivot, Wyckoff Spring, RS High),
    True Structural Buy/Sell Ladders & <= 5% Buy-Zone Proximity across ALL 100 VN100 stocks,
    plus full 8-theory Market Crash & Rally Regime scoring.
  - Tier 3 (~8-12s): Selective live Simplize Fundamentals + Corporate News enrichment
    for Portfolio holdings, top <=5% Near-Buy / In-Buy-Zone candidates, and top Breakouts.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime
import json
import math
from pathlib import Path
import time
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
import urllib.parse
import urllib.request

import numpy as np

import market_regime
import news_hub
import quant_engine
import quant_intelligence

VN_TZ = datetime.timezone(datetime.timedelta(hours=7))
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
PUBLIC_SNAPSHOT_FILE = DATA_DIR / "vn100_public_snapshot.json"


def _sf(v: Any, default: float = 0.0) -> float:
    try:
        if v is None or isinstance(v, bool):
            return default
        f = float(v)
        return f if math.isfinite(f) else default
    except Exception:
        return default


def _round1(v: float) -> float:
    return round(float(v), 1)


def _fetch_stock_1y_candles(symbol: str, from_ts: int, to_ts: int) -> Tuple[str, List[Dict[str, Any]], str]:
    """Fast 1Y daily OHLCV fetch for a single VN100 ticker (SSI primary, Entrade fallback)."""
    sym = symbol.upper().strip()
    ssi_q = urllib.parse.urlencode({"resolution": "1D", "symbol": sym, "from": from_ts, "to": to_ts})
    ssi_url = f"{quant_engine.SSI_CHART_URL}?{ssi_q}"
    try:
        req = urllib.request.Request(ssi_url, headers=quant_engine.SSI_HEADERS)
        with urllib.request.urlopen(req, timeout=7.5) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
        bars = quant_engine._parse_ohlcv_payload(payload, is_ssi=True)
        if len(bars) >= 35:
            return sym, bars, "SSI"
    except Exception:
        pass

    ent_q = urllib.parse.urlencode({"from": from_ts, "to": to_ts, "symbol": sym, "resolution": "1D"})
    ent_url = f"{quant_engine.ENTRADE_CHART_URL}?{ent_q}"
    try:
        req = urllib.request.Request(ent_url, headers=quant_engine.ENTRADE_HEADERS)
        with urllib.request.urlopen(req, timeout=7.5) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
        bars = quant_engine._parse_ohlcv_payload(payload, is_ssi=False)
        if bars:
            return sym, bars, "Entrade"
    except Exception:
        pass

    return sym, [], "Failed"


def compute_buy_zone_proximity(
    current_price: float,
    buy_ladder: List[Dict[str, Any]],
    sell_ladder: List[Dict[str, Any]],
    stop_loss_levels: List[Dict[str, Any]],
    near_buy_pct: float = 5.0,
) -> Dict[str, Any]:
    """
    Classify exact proximity of `current_price` relative to structural Buy Ladder (`Mua 1`)
    and Sell Ladder (`Bán 1`) without false triggers during extended rallies.
    """
    c = max(0.1, float(current_price or 0.0))
    core_buy = float((buy_ladder[0] if buy_ladder else {}).get("price") or c)
    deep_buy = float((buy_ladder[-1] if buy_ladder else {}).get("price") or core_buy * 0.9)
    first_sell = float((sell_ladder[0] if sell_ladder else {}).get("price") or c * 1.08)
    sl_hard = float((stop_loss_levels[-1] if stop_loss_levels else {}).get("price") or deep_buy * 0.93)

    dist_to_buy_pct = round(((c - core_buy) / max(0.1, core_buy)) * 100.0, 2)
    dist_to_sell1_pct = round(((first_sell - c) / max(0.1, c)) * 100.0, 2)

    if c <= sl_hard:
        status = "BROKEN_SL"
        status_label = f"Thủng Stop-Loss ({sl_hard:.1f}K)"
    elif c <= core_buy:
        status = "IN_BUY_ZONE"
        status_label = f"ĐANG TRONG VÙNG MUA ({core_buy:.1f}K)"
    elif 0.0 < dist_to_buy_pct <= float(near_buy_pct):
        status = "NEAR_BUY_5PCT"
        status_label = f"Cách Mốc Mua {core_buy:.1f}K chỉ +{dist_to_buy_pct:.1f}%"
    elif dist_to_sell1_pct <= 5.0 and dist_to_buy_pct > float(near_buy_pct):
        status = "NEAR_SELL_5PCT"
        status_label = f"Sát Mục Tiêu Chốt {first_sell:.1f}K ({dist_to_sell1_pct:+.1f}%)"
    else:
        status = "NEUTRAL"
        status_label = f"Cách Mốc Mua {core_buy:.1f}K ({dist_to_buy_pct:+.1f}%)"

    return {
        "core_buy_price": _round1(core_buy),
        "deep_buy_price": _round1(deep_buy),
        "first_sell_price": _round1(first_sell),
        "hard_stop_loss": _round1(sl_hard),
        "dist_to_buy_pct": dist_to_buy_pct,
        "dist_to_sell1_pct": dist_to_sell1_pct,
        "proximity_status": status,
        "proximity_label_vi": status_label,
    }


def build_structural_stock_ladders(
    symbol: str,
    candles_1y: List[Dict[str, Any]],
    quote: Dict[str, Any],
    vni_close_map: Optional[Dict[str, float]] = None,
    near_buy_pct: float = 5.0,
) -> Optional[Dict[str, Any]]:
    """
    Compute fast, self-contained structural Buy/Sell Ladders, technicals,
    Early Breakout score, and <= 5% Buy-Zone Proximity for a single VN100 stock.
    """
    if len(candles_1y) < 40:
        return None

    c_now = float(quote.get("price") or candles_1y[-1]["c"] or 0.0)
    if c_now <= 0:
        return None

    closes = np.array([_sf(b["c"]) for b in candles_1y], dtype=float)
    highs = np.array([_sf(b["h"], _sf(b["c"])) for b in candles_1y], dtype=float)
    lows = np.array([_sf(b["l"], _sf(b["c"])) for b in candles_1y], dtype=float)
    vols = np.array([max(1.0, _sf(b.get("v"), 1.0)) for b in candles_1y], dtype=float)
    n = len(closes)

    candles_3m = [
        {**b, "datetime": b.get("datetime") or b.get("date", "")}
        for b in quant_engine._filter_candles_by_days(candles_1y, 91)
    ]
    if len(candles_3m) < 35:
        candles_3m = [{**b, "datetime": b.get("datetime") or b.get("date", "")} for b in candles_1y[-min(n, 65):]]
    candles_1m = quant_engine._filter_candles_by_days(candles_1y, 30)
    if len(candles_1m) < 12:
        candles_1m = candles_1y[-min(n, 22):]

    y_3m = [float(b["c"]) for b in candles_3m]
    y_1m = [float(b["c"]) for b in candles_1m]

    grp_3m = quant_engine.compute_grouped_quartiles(y_3m, num_groups=5)
    reg_1m = quant_engine.compute_linear_regression(y_1m)
    reg_3m = quant_engine.compute_linear_regression(y_3m)
    sr = quant_engine.compute_support_resistance(candles_3m, current_price=c_now)
    trendlines = quant_intelligence.compute_auto_trendlines(candles_3m)

    # Core vectorized technicals
    ema20_arr = market_regime._ema(closes, 20)
    sma20_arr = market_regime._sma(closes, 20)
    sma50_arr = market_regime._sma(closes, 50)
    sma200_arr = market_regime._sma(closes, min(200, n))
    rsi14_arr = market_regime._rsi(closes, 14)

    ema20 = float(ema20_arr[-1])
    sma20 = float(sma20_arr[-1])
    sma50 = float(sma50_arr[-1])
    sma200 = float(sma200_arr[-1])
    rsi14 = float(rsi14_arr[-1])

    std20 = float(np.std(closes[-min(20, n):]))
    bb_low = sma20 - 2.0 * std20
    bb_up = sma20 + 2.0 * std20

    prev_c = np.roll(closes, 1)
    prev_c[0] = closes[0]
    tr = np.maximum(highs - lows, np.maximum(np.abs(highs - prev_c), np.abs(lows - prev_c)))
    atr14 = float(market_regime._ema(tr, 14)[-1])
    atr_p = max(0.2, atr14)

    macd_line = market_regime._ema(closes, 12) - market_regime._ema(closes, 26)
    macd_sig = market_regime._ema(macd_line, 9)
    macd_hist_pct = float(((macd_line[-1] - macd_sig[-1]) / max(1e-6, c_now)) * 100.0)

    tp = (highs + lows + closes) / 3.0
    tp_diff = np.diff(tp, prepend=tp[0])
    mf = tp * vols
    pos_mf = float(np.sum(np.where(tp_diff[-14:] >= 0, mf[-14:], 0.0)))
    neg_mf = float(np.sum(np.where(tp_diff[-14:] < 0, mf[-14:], 0.0)))
    mfi14 = 100.0 if neg_mf <= 1e-6 else (100.0 - 100.0 / (1.0 + pos_mf / neg_mf))

    cmf_mult = ((closes - lows) - (highs - closes)) / np.maximum(highs - lows, 1e-6)
    cmf20 = float(np.sum(cmf_mult[-20:] * vols[-20:]) / max(1.0, np.sum(vols[-20:])))
    rel_vol = float(vols[-1] / max(1.0, float(np.mean(vols[-min(21, n):-1])))) if n >= 3 else 1.0

    # Breakout & Accumulation Patterns
    breakout = market_regime.score_stock_breakout_signals(
        symbol=symbol,
        candles=candles_1y,
        quote=quote,
        vni_close_map=vni_close_map,
    )

    # Structural Value Anchors (NEVER artificially clamped up to current_price during extended spikes!)
    q1 = float(grp_3m["q1"])
    q2 = float(grp_3m["q2"])
    q3 = float(grp_3m["q3"])
    supports = [float(x["price"]) for x in (sr.get("supports") or []) if _sf(x.get("price")) > 0]
    resistances = [float(x["price"]) for x in (sr.get("resistances") or []) if _sf(x.get("price")) > 0]
    sup_tl = _sf((trendlines.get("support_short") or {}).get("current_value"), 0.0)
    sup_med = _sf((trendlines.get("support_med") or {}).get("current_value"), 0.0)
    res_tl = _sf((trendlines.get("resistance_short") or {}).get("current_value"), 0.0)

    max_20d = float(np.max(highs[-min(20, n):]))
    sma50_prev20 = float(sma50_arr[max(0, n - 21)])
    stage2_uptrend = (c_now >= sma50 * 0.99) and (sma50 >= sma200 * 0.98) and (sma50 >= sma50_prev20 * 0.99) and (reg_3m["pct_change_line"] > 4.0)

    # Pullback ceiling prevents chasing stocks sitting right at 20D/3M highs
    if stage2_uptrend:
        structural_ceiling = min(max(q2, sma50, ema20 * 1.002), max_20d * 0.948)
    else:
        structural_ceiling = min(max(q1 * 1.03, q2 * 0.995), max_20d * 0.945)

    if c_now <= q1:
        # Stock is already inside or below Q1 value zone
        structural_ceiling = max(structural_ceiling, min(q2, max(q1 * 1.01, c_now * 1.015)))

    raw_buy_anchors = [q1, sma50, bb_low, sup_tl, sup_med, *supports]
    if stage2_uptrend:
        raw_buy_anchors.append(ema20)
    valid_buy_anchors = [a for a in raw_buy_anchors if a > 0.4 and a <= structural_ceiling * 1.01]

    if valid_buy_anchors:
        buy_high = _round1(min(structural_ceiling, max(valid_buy_anchors)))
    else:
        buy_high = _round1(max(0.5, min(q1, q2 * 0.96, max_20d * 0.94)))

    s2_est = supports[1] if len(supports) >= 2 else (supports[0] * 0.96 if supports else q1 * 0.94)
    buy_low = _round1(max(0.5, min(q1 * 0.96, s2_est, buy_high - max(1.0, 2.6 * atr_p))))
    if buy_low >= buy_high - 0.5:
        buy_low = _round1(max(0.5, buy_high - max(0.8, buy_high * 0.065)))

    buy_prices = quant_intelligence._generate_laddered_prices(
        buy_low, buy_high, "buy", [a for a in raw_buy_anchors if a > 0], count=4
    )
    core_buy = buy_prices[0]

    # Sell Ladder anchored to structural resistance, Q2/Q3, upper BB, and 3M highs
    r1_est = resistances[0] if resistances else max(q2, core_buy * 1.07)
    r2_est = resistances[1] if len(resistances) >= 2 else max(q3, r1_est * 1.05)
    sell_low = _round1(max(core_buy * 1.06, min(max(q2, r1_est), core_buy * 1.12)))
    if c_now > sell_low * 0.99 and r1_est > c_now * 1.02:
        sell_low = _round1(max(sell_low, min(r1_est, c_now * 1.05)))
    sell_high = _round1(max(sell_low + max(1.4, 2.6 * atr_p), q3 * 1.03, r2_est, float(grp_3m["y_max"])))

    sell_anchors = [a for a in [q2, q3, bb_up, res_tl, *resistances] if a > 0]
    sell_prices = quant_intelligence._generate_laddered_prices(sell_low, sell_high, "sell", sell_anchors, count=4)

    buy_weights = [15, 25, 30, 30]
    buy_names = [
        ("Mua 1 — Thăm dò", "Điểm vào chuẩn sát vùng hỗ trợ / Q1"),
        ("Mua 2 — Nhồi lệnh", "Vùng cầu trung tâm Q1 / hỗ trợ mạnh"),
        ("Mua 3 — Nhồi mạnh", "Vùng chiết khấu sâu / dải dưới Bollinger"),
        ("Mua 4 — Bắt đáy cực trị", "Biên an toàn S2 / vùng quá bán cực đại"),
    ]
    buy_ladder = [
        {
            "level_no": idx + 1,
            "label": buy_names[idx][0],
            "price": p1,
            "alloc_pct": buy_weights[idx],
            "distance_pct": round((p1 / c_now - 1.0) * 100.0, 2),
            "reason": buy_names[idx][1],
        }
        for idx, p1 in enumerate(buy_prices)
    ]

    sell_weights = [20, 25, 30, 25]
    sell_names = [
        ("Bán 1 — Chốt bảo toàn", "Chạm vùng cân bằng / kháng cự gần"),
        ("Bán 2 — Chốt kháng cự chính", "Kháng cự mạnh R1 / vùng mục tiêu chính"),
        ("Bán 3 — Chốt vùng hưng phấn", "Vùng phân phối Q3 / band trên Bollinger"),
        ("Bán 4 — Chốt đỉnh sóng", "Kháng cự R2 / đỉnh 3M"),
    ]
    sell_ladder = [
        {
            "level_no": idx + 1,
            "label": sell_names[idx][0],
            "price": p1,
            "alloc_pct": sell_weights[idx],
            "upside_pct": round((p1 / c_now - 1.0) * 100.0, 2),
            "reason": sell_names[idx][1],
        }
        for idx, p1 in enumerate(sell_prices)
    ]

    sl_soft = _round1(max(0.5, buy_prices[-1] * 0.965))
    sl_hard = _round1(max(0.5, min(sl_soft - 0.5, buy_prices[-1] * 0.93)))
    stop_loss_levels = [
        {"label": "Cảnh báo hạ 50% tỷ trọng", "price": sl_soft, "pct_vs_current": round((sl_soft / c_now - 1.0) * 100.0, 2)},
        {"label": "Cắt lỗ dứt khoát (Hard SL)", "price": sl_hard, "pct_vs_current": round((sl_hard / c_now - 1.0) * 100.0, 2)},
    ]

    avg_buy = round(sum(b["price"] * b["alloc_pct"] for b in buy_ladder) / 100.0, 1)
    avg_sell = round(sum(s["price"] * s["alloc_pct"] for s in sell_ladder) / 100.0, 1)
    risk_reward = round(max(0.4, (avg_sell - avg_buy) / max(0.3, avg_buy - sl_hard)), 2)

    prox = compute_buy_zone_proximity(c_now, buy_ladder, sell_ladder, stop_loss_levels, near_buy_pct=near_buy_pct)

    # Fast Tier-2 Pillar Scoring (Technical, Value, Flow, Breakout)
    slope_3m = float(reg_3m.get("pct_change_line") or 0.0)
    r2_3m = float(reg_3m.get("r_squared") or 0.0)
    p_trend = round(max(15.0, min(94.0, 50.0 + slope_3m * (0.7 + 0.5 * r2_3m) * 1.4)), 1)

    q_span = max(0.4, q3 - q1)
    q_pos = (c_now - q1) / q_span
    p_quart = round(max(15.0, min(95.0, 84.0 - q_pos * 42.0)), 1)

    rsi_edge = 72.0 if 30.0 <= rsi14 <= 46.0 else (64.0 if 46.0 < rsi14 <= 60.0 else (40.0 if rsi14 > 72.0 else 50.0))
    macd_bonus = 8.0 if macd_hist_pct > 0 else -5.0
    p_prob = round(max(15.0, min(95.0, 0.55 * rsi_edge + 0.45 * max(45.0, breakout["breakout_score"]) + macd_bonus * 0.4)), 1)

    p_funnel = round(max(15.0, min(95.0, 48.0 + (12.0 if c_now > sma50 else -8.0) + (10.0 if c_now > sma200 else -6.0) + macd_bonus)), 1)

    f_net_bil = breakout["foreign_net_bil"]
    f_bonus = 9.0 if f_net_bil >= 5.0 else (-8.0 if f_net_bil <= -10.0 else 0.0)
    p_flow = round(max(15.0, min(95.0, 0.48 * mfi14 + 26.0 + cmf20 * 55.0 + f_bonus)), 1)

    pre_composite = round(
        (0.15 * p_trend + 0.15 * p_quart + 0.20 * p_prob + 0.18 * p_funnel + 0.12 * p_flow) / 0.80,
        1,
    )

    avg_vol_20d = float(np.mean(vols[-min(20, n):]))
    avg_val_20d_vnd = round(avg_vol_20d * c_now * 1000.0, 0)
    live_val_vnd = _sf(quote.get("total_val_vnd"), 0.0)
    effective_val_vnd = max(live_val_vnd, avg_val_20d_vnd)

    return {
        "symbol": symbol,
        "company_vi": str(quote.get("company_vi") or ""),
        "exchange": str(quote.get("exchange") or "HOSE"),
        "current_price": _round1(c_now),
        "ref_price": _round1(_sf(quote.get("ref_price"), c_now)),
        "change_pct": round(_sf(quote.get("change_pct"), 0.0), 2),
        "total_vol": _sf(quote.get("total_vol"), 0.0),
        "total_val_vnd": live_val_vnd,
        "avg_vol_20d": round(avg_vol_20d, 0),
        "avg_val_20d_vnd": avg_val_20d_vnd,
        "effective_val_vnd": effective_val_vnd,
        "foreign_net_bil": round(f_net_bil, 2),
        "q1": _round1(q1),
        "q2": _round1(q2),
        "q3": _round1(q3),
        "ema20": _round1(ema20),
        "sma50": _round1(sma50),
        "sma200": _round1(sma200),
        "rsi14": round(rsi14, 1),
        "mfi14": round(mfi14, 1),
        "cmf20": round(cmf20, 3),
        "rel_vol": round(rel_vol, 2),
        "atr14": round(atr14, 2),
        "slope_1m_pct": round(float(reg_1m.get("pct_change_line") or 0.0), 2),
        "slope_3m_pct": round(slope_3m, 2),
        "trendline_status": trendlines.get("breakout_status", ""),
        "pillar_scores": {
            "p_trend": p_trend,
            "p_quart": p_quart,
            "p_prob": p_prob,
            "p_funnel": p_funnel,
            "p_flow": p_flow,
            "p_fund": 55.0,
            "p_news": 50.0,
        },
        "composite_score": pre_composite,
        "risk_reward": risk_reward,
        "avg_buy_entry": avg_buy,
        "avg_sell_target": avg_sell,
        "buy_ladder": buy_ladder,
        "sell_ladder": sell_ladder,
        "stop_loss_levels": stop_loss_levels,
        "breakout": breakout,
        **prox,
        "fundamentals": None,
        "news_articles": [],
        "analysis_thesis": "",
    }


def _enrich_with_fundamentals_and_thesis(
    stock: Dict[str, Any],
    fund: Dict[str, Any],
    news_items: List[Dict[str, Any]],
) -> None:
    """Compute final 7-pillar composite score and crisp Vietnamese analytical thesis."""
    ps = stock["pillar_scores"]
    p_fund = round(_sf(fund.get("fundamental_score"), 55.0), 1)
    ps["p_fund"] = p_fund

    if news_items:
        avg_s = sum(_sf(x.get("sentiment_score"), 0.0) for x in news_items[:8]) / min(8, len(news_items))
        p_news = round(max(15.0, min(95.0, 50.0 + avg_s * 0.75)), 1)
    else:
        p_news = 50.0
    ps["p_news"] = p_news

    composite = round(
        0.15 * ps["p_trend"]
        + 0.15 * ps["p_quart"]
        + 0.20 * ps["p_prob"]
        + 0.18 * ps["p_funnel"]
        + 0.12 * ps["p_flow"]
        + 0.10 * p_fund
        + 0.10 * p_news,
        1,
    )
    stock["composite_score"] = composite
    stock["fundamentals"] = {
        "available": bool(fund.get("available")),
        "sector": fund.get("sector", "VN100"),
        "pe": fund.get("pe", 0.0),
        "pb": fund.get("pb", 0.0),
        "roe_pct": fund.get("roe_pct", 0.0),
        "fair_value_k": fund.get("fair_value_k", 0.0),
        "margin_of_safety_pct": fund.get("margin_of_safety_pct", 0.0),
        "valuation_label": fund.get("valuation_label", ""),
        "fundamental_score": p_fund,
    }
    stock["news_articles"] = news_items[:4]

    # Build crisp plain-Vietnamese analytical thesis
    c = stock["current_price"]
    cb = stock["core_buy_price"]
    dist = stock["dist_to_buy_pct"]
    rr = stock["risk_reward"]
    sl = stock["hard_stop_loss"]
    parts: List[str] = []

    if dist <= 0:
        parts.append(
            f"Giá {c:.1f}K đã lùi sâu vào Vùng Mua chuẩn (dưới Mua 1 {cb:.1f}K, lệch {dist:+.1f}%), "
            f"với hỗ trợ phân vị Q1={stock['q1']:.1f}K và tỷ lệ Lợi nhuận/Rủi ro R:R = 1:{rr:.2f}."
        )
    elif dist <= 5.0:
        parts.append(
            f"Giá {c:.1f}K đang áp sát ngưỡng Mua 1 {cb:.1f}K (chỉ còn cách +{dist:.1f}%), "
            f"R:R đạt 1:{rr:.2f} hướng lên Bán 1 ({stock['first_sell_price']:.1f}K) – Bán 3 ({stock['sell_ladder'][2]['price']:.1f}K)."
        )
    else:
        parts.append(
            f"Giá {c:.1f}K (cách Mua 1 {cb:.1f}K {dist:+.1f}%), xu hướng 3M {stock['slope_3m_pct']:+.1f}%."
        )

    if fund.get("available"):
        fv = _sf(fund.get("fair_value_k"), 0.0)
        mos = _sf(fund.get("margin_of_safety_pct"), 0.0)
        fv_txt = f", Định giá hợp lý ~{fv:.1f}K (MOS {mos:+.1f}%)" if fv > 0 else ""
        parts.append(
            f"Cơ bản: P/E={fund.get('pe', 0):.1f}x, P/B={fund.get('pb', 0):.2f}x, ROE={fund.get('roe_pct', 0):.1f}%{fv_txt}."
        )

    tech_bits: List[str] = [f"RSI14={stock['rsi14']:.1f}", f"CMF={stock['cmf20']:+.2f}"]
    if abs(stock["foreign_net_bil"]) >= 1.0:
        tech_bits.append(f"Khối ngoại {stock['foreign_net_bil']:+.1f} tỷ")
    if stock["breakout"]["pattern_labels_vi"]:
        tech_bits.append(stock["breakout"]["pattern_labels_vi"][0])
    parts.append("Kỹ thuật & Dòng tiền: " + " • ".join(tech_bits) + ".")
    parts.append(f"Quản trị rủi ro: chia 4 lệnh Mua {stock['buy_ladder'][0]['price']:.1f}K → {stock['buy_ladder'][-1]['price']:.1f}K, cắt lỗ dứt khoát nếu thủng {sl:.1f}K.")
    stock["analysis_thesis"] = " ".join(parts)


def save_public_vn100_snapshot(scan_result: Dict[str, Any], out_path: Path = PUBLIC_SNAPSHOT_FILE) -> Path:
    """
    Save strictly PUBLIC VN100 market ladders, breakout setups & market regime JSON
    (ZERO private portfolio holdings, cash, or emails) for Apps Script / public static hosting.
    """
    ladders_by_symbol: Dict[str, Any] = {}
    for s in scan_result.get("all_stocks") or []:
        ladders_by_symbol[s["symbol"]] = {
            "symbol": s["symbol"],
            "price": s["current_price"],
            "core_buy": s["core_buy_price"],
            "buy_ladder": [b["price"] for b in s["buy_ladder"]],
            "sell_ladder": [x["price"] for x in s["sell_ladder"]],
            "hard_sl": s["hard_stop_loss"],
            "dist_buy_pct": s["dist_to_buy_pct"],
            "status": s["proximity_status"],
            "score": s["composite_score"],
            "rr": s["risk_reward"],
            "breakout_score": s["breakout"]["breakout_score"],
            "patterns": s["breakout"]["patterns"],
        }

    public_near = sorted(
        scan_result.get("near_buy_candidates") or [],
        key=lambda x: (
            1 if x["proximity_status"] == "IN_BUY_ZONE" else 0,
            x["composite_score"],
            x["risk_reward"],
            -abs(x["dist_to_buy_pct"]),
        ),
        reverse=True,
    )

    reg = scan_result.get("market_regime") or {}
    public_payload = {
        "version": 1,
        "scanned_at": scan_result.get("scanned_at"),
        "elapsed_sec": scan_result.get("elapsed_sec"),
        "near_buy_pct": scan_result.get("near_buy_pct"),
        "total_scanned": scan_result.get("total_scanned"),
        "market_regime": {
            "crash_risk_score": reg.get("crash_risk_score"),
            "regime_code": reg.get("regime_code"),
            "regime_label_vi": reg.get("regime_label_vi"),
            "equity_guidance_vi": reg.get("equity_guidance_vi"),
            "rally_opportunity_score": reg.get("rally_opportunity_score"),
            "rally_label_vi": reg.get("rally_label_vi"),
            "rally_active_triggers": reg.get("rally_active_triggers"),
            "vni_close": reg.get("vni_close"),
            "vni_change_1d_pct": reg.get("vni_change_1d_pct"),
            "pct_vn100_above_ma50": reg.get("pct_vn100_above_ma50"),
            "foreign_net_bil": reg.get("foreign_net_bil"),
            "floor_hits": reg.get("floor_hits"),
        },
        "near_buy_top": [
            {
                "symbol": x["symbol"],
                "price": x["current_price"],
                "core_buy": x["core_buy_price"],
                "dist_buy_pct": x["dist_to_buy_pct"],
                "status": x["proximity_status"],
                "score": x["composite_score"],
                "rr": x["risk_reward"],
                "thesis": x.get("analysis_thesis", ""),
            }
            for x in public_near[:15]
        ],
        "breakout_top": [
            {
                "symbol": x["symbol"],
                "price": x["current_price"],
                "breakout_score": x["breakout"]["breakout_score"],
                "patterns": x["breakout"]["patterns"],
                "pivot_price": x["breakout"]["pivot_price"],
            }
            for x in (scan_result.get("breakout_candidates") or [])[:12]
        ],
        "ladders_by_symbol": ladders_by_symbol,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(public_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


def scan_full_vn100(
    portfolio_symbols: Iterable[str] = (),
    near_buy_pct: float = 5.0,
    deep_enrich: bool = True,
    max_near_buy_deep: int = 10,
    max_breakout_deep: int = 8,
) -> Dict[str, Any]:
    """
    Execute full 3-tier scan across ALL 100 VN100 constituents + Market Crash/Rally Regime.
    """
    t0 = time.perf_counter()
    pf_set = {str(s or "").upper().strip() for s in portfolio_symbols if str(s or "").strip()}

    # Tier 1: Board + VNINDEX 5Y + Global Macro + 100x 1Y OHLCV
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_board = pool.submit(quant_engine.fetch_vn100_board)
        f_vni = pool.submit(market_regime.fetch_index_candles, "VNINDEX", 5)
        f_macro = pool.submit(market_regime.fetch_global_macro_snapshot)
        board = f_board.result()
        vni_res = f_vni.result()
        global_macro = f_macro.result()

    board_stocks = board.get("stocks") or []
    quote_map = {s["symbol"]: s for s in board_stocks if s.get("symbol")}
    symbols = sorted(quote_map.keys())

    now_ts = int(time.time()) + 3600
    from_ts = now_ts - 400 * 86400
    candles_map: Dict[str, List[Dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=20) as pool:
        futs = [pool.submit(_fetch_stock_1y_candles, sym, from_ts, now_ts) for sym in symbols]
        for fut in as_completed(futs):
            try:
                sym, bars, _ = fut.result()
                if bars:
                    candles_map[sym] = quant_engine._merge_live_quote_into_candles(bars, quote_map.get(sym), "1D")
            except Exception:
                pass

    vni_candles = vni_res.get("candles") or []
    vni_close_map = {str(b.get("date") or ""): float(b["c"]) for b in vni_candles if b.get("date") and _sf(b.get("c")) > 0}

    # Tier 2: Matrix + Market Regime + Structural Ladders across ALL 100 VN100 stocks
    matrix_data = market_regime.build_vn100_return_matrix(candles_map, max_days=250)
    regime = market_regime.analyze_market_regime(
        vni_candles=vni_candles,
        board_stocks=board_stocks,
        vn100_candles_map=candles_map,
        global_macro=global_macro,
        matrix_data=matrix_data,
    )

    all_scanned: List[Dict[str, Any]] = []
    for sym in symbols:
        bars = candles_map.get(sym)
        if not bars:
            continue
        item = build_structural_stock_ladders(
            symbol=sym,
            candles_1y=bars,
            quote=quote_map[sym],
            vni_close_map=vni_close_map,
            near_buy_pct=near_buy_pct,
        )
        if item is not None:
            item["in_portfolio"] = sym in pf_set
            all_scanned.append(item)

    by_symbol = {s["symbol"]: s for s in all_scanned}

    # Rank Near-Buy / In-Buy-Zone quality candidates (liquid + good R:R + not broken SL)
    raw_near_buy = [
        s for s in all_scanned
        if s["proximity_status"] in ("IN_BUY_ZONE", "NEAR_BUY_5PCT")
        and (s["effective_val_vnd"] >= 5e9 or s["avg_vol_20d"] >= 50_000 or s["in_portfolio"])
        and s["risk_reward"] >= 1.15
    ]
    raw_near_buy.sort(
        key=lambda s: (
            1 if s["in_portfolio"] else 0,
            1 if s["proximity_status"] == "IN_BUY_ZONE" else 0,
            s["composite_score"],
            -abs(s["dist_to_buy_pct"]),
        ),
        reverse=True,
    )

    # Rank Early Breakout / Growth Surprise candidates
    raw_breakouts = [
        s for s in all_scanned
        if (s["breakout"]["breakout_score"] >= 38.0 or len(s["breakout"]["patterns"]) >= 2)
        and (s["effective_val_vnd"] >= 5e9 or s["avg_vol_20d"] >= 50_000 or s["in_portfolio"])
    ]
    raw_breakouts.sort(
        key=lambda s: (
            s["breakout"]["breakout_score"],
            len(s["breakout"]["patterns"]),
            s["composite_score"],
        ),
        reverse=True,
    )

    # Tier 3: Deep Fundamental + Corporate News Enrichment for selected candidates & portfolio
    if deep_enrich:
        deep_syms: List[str] = []
        seen_deep: Set[str] = set()
        for sym in list(pf_set):
            if sym in by_symbol and sym not in seen_deep:
                seen_deep.add(sym)
                deep_syms.append(sym)
        for s in raw_near_buy[:max_near_buy_deep]:
            if s["symbol"] not in seen_deep:
                seen_deep.add(s["symbol"])
                deep_syms.append(s["symbol"])
        for s in raw_breakouts[:max_breakout_deep]:
            if s["symbol"] not in seen_deep:
                seen_deep.add(s["symbol"])
                deep_syms.append(s["symbol"])

        fund_map: Dict[str, Dict[str, Any]] = {}
        news_map: Dict[str, List[Dict[str, Any]]] = {}
        if deep_syms:
            with ThreadPoolExecutor(max_workers=12) as pool:
                f_funds = {pool.submit(quant_intelligence.fetch_fundamental_analysis, sym, False): sym for sym in deep_syms}
                f_news = {pool.submit(news_hub.fetch_ticker_simplize_news, sym, False): sym for sym in deep_syms}
                for fut in as_completed(f_funds):
                    sym = f_funds[fut]
                    try:
                        fund_map[sym] = fut.result()
                    except Exception:
                        fund_map[sym] = {"available": False, "fundamental_score": 55.0}
                for fut in as_completed(f_news):
                    sym = f_news[fut]
                    try:
                        news_map[sym] = fut.result()
                    except Exception:
                        news_map[sym] = []

        for sym in deep_syms:
            _enrich_with_fundamentals_and_thesis(
                by_symbol[sym],
                fund_map.get(sym, {"available": False, "fundamental_score": 55.0}),
                news_map.get(sym, []),
            )

        # Re-sort after full 7-pillar scores update
        raw_near_buy.sort(
            key=lambda s: (
                1 if s["in_portfolio"] else 0,
                1 if s["proximity_status"] == "IN_BUY_ZONE" else 0,
                s["composite_score"],
                -abs(s["dist_to_buy_pct"]),
            ),
            reverse=True,
        )
        raw_breakouts.sort(
            key=lambda s: (
                s["breakout"]["breakout_score"],
                s["composite_score"],
            ),
            reverse=True,
        )

    broken_sl_list = [s for s in all_scanned if s["proximity_status"] == "BROKEN_SL"]
    near_sell_list = [s for s in all_scanned if s["proximity_status"] == "NEAR_SELL_5PCT"]

    elapsed = round(time.perf_counter() - t0, 2)
    return {
        "ok": True,
        "scanned_at": datetime.datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S"),
        "elapsed_sec": elapsed,
        "near_buy_pct": float(near_buy_pct),
        "total_vn100_board": len(symbols),
        "total_scanned": len(all_scanned),
        "market_regime": regime,
        "counts": {
            "in_buy_zone": sum(1 for s in all_scanned if s["proximity_status"] == "IN_BUY_ZONE"),
            "near_buy_5pct": sum(1 for s in all_scanned if s["proximity_status"] == "NEAR_BUY_5PCT"),
            "near_sell_5pct": len(near_sell_list),
            "broken_sl": len(broken_sl_list),
            "breakout_signals": len(raw_breakouts),
        },
        "near_buy_candidates": raw_near_buy,
        "breakout_candidates": raw_breakouts,
        "near_sell_candidates": near_sell_list,
        "all_stocks": all_scanned,
        "by_symbol": by_symbol,
        "board_proof": board.get("proof"),
    }


if __name__ == "__main__":
    res = scan_full_vn100(portfolio_symbols=["VIC", "VHM"], near_buy_pct=5.0, deep_enrich=True)
    print(json.dumps({
        "elapsed_sec": res["elapsed_sec"],
        "total_scanned": res["total_scanned"],
        "counts": res["counts"],
        "crash_risk_score": res["market_regime"]["crash_risk_score"],
        "regime": res["market_regime"]["regime_label_vi"],
        "rally_score": res["market_regime"]["rally_opportunity_score"],
        "top_near_buy": [(x["symbol"], x["current_price"], x["core_buy_price"], x["dist_to_buy_pct"], x["composite_score"]) for x in res["near_buy_candidates"][:8]],
        "top_breakout": [(x["symbol"], x["current_price"], x["breakout"]["breakout_score"], x["breakout"]["patterns"]) for x in res["breakout_candidates"][:6]],
    }, ensure_ascii=False, indent=2))
