"""
VN100 Quant Intelligence Module:
  1. Live Fundamental Analysis (P/E, P/B, ROE, ROA, Growth, Dividend, Fair Value)
  2. Automatic Short & Medium Pivot Trendlines
  3. Indicator Correlation Discovery Matrix, Synergies & Historical Rule Mining
  4. Chronological Self-Training Meta-Model (Ridge Return + L2 Logistic Probability + Quantiles)
  5. 7-Pillar Fusion & 1-Decimal Pyramiding Buy/Sell Order Ladders (Nhoi Lenh Mua / Chot Loi)
"""

from __future__ import annotations

import datetime
import json
import math
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import urllib.parse
import urllib.request

import numpy as np

import news_hub

VN_TZ = datetime.timezone(datetime.timedelta(hours=7))
DATA_DIR = Path(__file__).resolve().parent / "data"
TRAINED_MODELS_FILE = DATA_DIR / "trained_models.json"

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, */*",
}

_FUND_LOCK = threading.Lock()
_FUND_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_FUND_TTL = 1800.0  # 30 minutes

_TRAIN_LOCK = threading.Lock()


def _sf(v: Any, default: float = 0.0) -> float:
    try:
        if v is None or isinstance(v, bool):
            return default
        f = float(v)
        return f if math.isfinite(f) else default
    except Exception:
        return default


def _round1(price: float) -> float:
    """Round price cleanly to 1 decimal place (e.g. 31.0, 31.8, 32.0, 32.6)."""
    return round(float(price), 1)


# ---------------------------------------------------------------------------
# 1. LIVE FUNDAMENTAL ANALYSIS (SIMPLIZE API)
# ---------------------------------------------------------------------------
def fetch_fundamental_analysis(symbol: str, force_refresh: bool = False) -> Dict[str, Any]:
    """Fetch live fundamental metrics & intrinsic valuation estimate for a VN100 symbol."""
    sym = str(symbol or "").upper().strip()
    now = time.time()
    if not force_refresh:
        with _FUND_LOCK:
            cached = _FUND_CACHE.get(sym)
            if cached and (now - cached[0]) < _FUND_TTL:
                return cached[1]

    raw: Dict[str, Any] = {}
    ok = False
    err = ""
    try:
        url = f"https://api.simplize.vn/api/company/summary/{urllib.parse.quote(sym)}"
        req = urllib.request.Request(url, headers=HTTP_HEADERS)
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
        if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
            raw = payload["data"]
            ok = True
    except Exception as exc:
        err = str(exc)[:100]

    pe = _sf(raw.get("peRatio"), 0.0)
    pb = _sf(raw.get("pbRatio"), 0.0)
    ev_ebitda = _sf(raw.get("evEbitdaRatio"), 0.0)
    roe = _sf(raw.get("roe"), 0.0)
    roa = _sf(raw.get("roa"), 0.0)
    eps = _sf(raw.get("epsRatio"), 0.0)
    bvps = _sf(raw.get("bookValue"), 0.0)
    mcap_bil = round(_sf(raw.get("marketCap"), 0.0) / 1e9, 1)
    div_yield = _sf(raw.get("dividendYieldCurrent"), 0.0)
    beta = _sf(raw.get("beta5y"), 1.0)
    rev_5y = _sf(raw.get("revenue5yGrowth"), 0.0)
    ni_5y = _sf(raw.get("netIncome5yGrowth"), 0.0)
    rev_ltm = _sf(raw.get("revenueLtmGrowth"), 0.0)
    ni_ltm = _sf(raw.get("netIncomeLtmGrowth"), 0.0)
    rev_qoq = _sf(raw.get("revenueGrowthQoq"), 0.0)
    ni_qoq = _sf(raw.get("netIncomeGrowthQoq"), 0.0)

    val_pt = _sf(raw.get("valuationPoint"), 3.0)
    gro_pt = _sf(raw.get("growthPoint"), 3.0)
    hlth_pt = _sf(raw.get("financialHealthPoint"), 3.0)
    div_pt = _sf(raw.get("dividendPoint"), 3.0)
    perf_pt = _sf(raw.get("passPerformancePoint"), 3.0)

    # Calibrate 0-100 Fundamental Score
    if ok:
        pt_avg = (val_pt + gro_pt + hlth_pt + div_pt + perf_pt) / 5.0  # 1..5
        base = 35.0 + (pt_avg - 1.0) * 13.0  # 35..87
        if roe >= 18.0:
            base += 6.0
        elif roe >= 12.0:
            base += 2.5
        elif 0 < roe < 7.0:
            base -= 5.0
        if 0 < pe <= 12.0:
            base += 5.0
        elif pe > 25.0:
            base -= 5.0
        if ni_ltm > 10.0:
            base += 4.0
        elif ni_ltm < -15.0:
            base -= 5.0
        fund_score = round(max(20.0, min(95.0, base)), 1)
    else:
        fund_score = 52.0

    # Intrinsic Fair Value estimate in thousand VND (blended P/E target + ROE-justified P/B)
    price_k = _sf(raw.get("priceClose"), 0.0) / 1000.0
    sector = str(raw.get("bcEconomicSectorName") or "")
    is_bank = "ngân hàng" in sector.lower() or "tài chính" in sector.lower()
    target_pe = 10.5 if is_bank else 14.5
    if roe >= 20.0:
        target_pe += 2.0
    fair_pe_k = (eps * target_pe) / 1000.0 if eps > 0 else 0.0
    justified_pb = max(0.9, min(3.2, roe / 10.5)) if roe > 0 else 1.4
    fair_pb_k = (bvps * justified_pb) / 1000.0 if bvps > 0 else 0.0

    cands = [x for x in (fair_pe_k, fair_pb_k) if x > 0]
    fair_value_k = round(sum(cands) / len(cands), 1) if cands else 0.0
    mos_pct = round(((fair_value_k / price_k) - 1.0) * 100.0, 1) if (fair_value_k > 0 and price_k > 0) else 0.0

    if not ok:
        val_label = "Chưa có dữ liệu cơ bản"
    elif mos_pct >= 15.0 or (0 < pe <= 11.0 and roe >= 14.0):
        val_label = "Định giá hấp dẫn / Chiết khấu"
    elif mos_pct <= -15.0 or pe >= 24.0:
        val_label = "Định giá tương đối cao"
    else:
        val_label = "Định giá hợp lý"

    res = {
        "available": ok,
        "error": err,
        "symbol": sym,
        "name_vi": str(raw.get("nameVi") or sym),
        "sector": sector or "VN100",
        "industry": str(raw.get("industryActivity") or ""),
        "fundamental_score": fund_score,
        "valuation_label": val_label,
        "fair_value_k": fair_value_k,
        "margin_of_safety_pct": mos_pct,
        "pe": round(pe, 2),
        "pb": round(pb, 2),
        "ev_ebitda": round(ev_ebitda, 2),
        "roe_pct": round(roe, 2),
        "roa_pct": round(roa, 2),
        "eps_vnd": round(eps, 0),
        "bvps_vnd": round(bvps, 0),
        "market_cap_bil": mcap_bil,
        "dividend_yield_pct": round(div_yield, 2),
        "beta_5y": round(beta, 2),
        "revenue_5y_growth_pct": round(rev_5y, 2),
        "net_income_5y_growth_pct": round(ni_5y, 2),
        "revenue_ltm_growth_pct": round(rev_ltm, 2),
        "net_income_ltm_growth_pct": round(ni_ltm, 2),
        "revenue_qoq_pct": round(rev_qoq, 2),
        "net_income_qoq_pct": round(ni_qoq, 2),
        "ratings_5": {
            "valuation": int(val_pt),
            "growth": int(gro_pt),
            "health": int(hlth_pt),
            "dividend": int(div_pt),
            "performance": int(perf_pt),
        },
        "source": "Simplize Live Fundamental API",
    }

    with _FUND_LOCK:
        _FUND_CACHE[sym] = (now, res)
    return res


# ---------------------------------------------------------------------------
# 2. AUTOMATIC SUPPORT & RESISTANCE TRENDLINES
# ---------------------------------------------------------------------------
def _fit_pivot_line(
    candles: List[Dict[str, Any]],
    window_bars: int,
    kind: str,
) -> Optional[Dict[str, Any]]:
    n = len(candles)
    if n < 12:
        return None
    start = max(0, n - window_bars)
    sub = candles[start:]
    m = len(sub)
    vals = np.array([float(b["h"] if kind == "resistance" else b["l"]) for b in sub], dtype=float)
    pivots: List[Tuple[int, float]] = []
    radius = 2 if m < 45 else 3
    for i in range(radius, m - radius):
        win = vals[i - radius: i + radius + 1]
        if kind == "resistance" and vals[i] >= np.max(win):
            pivots.append((start + i, float(vals[i])))
        elif kind == "support" and vals[i] <= np.min(win):
            pivots.append((start + i, float(vals[i])))

    if len(pivots) < 2:
        # Fallback to two half-window extremes
        half = m // 2
        if half < 2:
            return None
        idx1 = int(np.argmax(vals[:half]) if kind == "resistance" else np.argmin(vals[:half]))
        idx2 = half + int(np.argmax(vals[half:]) if kind == "resistance" else np.argmin(vals[half:]))
        pivots = [(start + idx1, float(vals[idx1])), (start + idx2, float(vals[idx2]))]

    xs = np.array([p[0] for p in pivots], dtype=float)
    ys = np.array([p[1] for p in pivots], dtype=float)
    if np.ptp(xs) <= 0:
        return None
    slope, intercept = np.polyfit(xs, ys, 1)

    # Shift upper line upward to envelop pivots or lower line downward cleanly
    residuals = ys - (slope * xs + intercept)
    if kind == "resistance":
        intercept += float(np.percentile(residuals, 85)) * 0.4
    else:
        intercept += float(np.percentile(residuals, 15)) * 0.4

    x0 = start
    x1 = n - 1
    y0 = float(slope * x0 + intercept)
    y1 = float(slope * x1 + intercept)
    return {
        "kind": kind,
        "window_bars": m,
        "slope": round(float(slope), 5),
        "intercept": round(float(intercept), 4),
        "current_value": _round1(y1),
        "pivot_count": len(pivots),
        "points": [
            {"x": x0, "date": candles[x0].get("date", ""), "y": round(y0, 2)},
            {"x": x1, "date": candles[x1].get("date", ""), "y": round(y1, 2)},
        ],
    }


def compute_auto_trendlines(active_candles: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute both support & resistance automatic trendlines on the active chart."""
    n = len(active_candles)
    sup_short = _fit_pivot_line(active_candles, min(n, 45), "support")
    res_short = _fit_pivot_line(active_candles, min(n, 45), "resistance")
    sup_med = _fit_pivot_line(active_candles, n, "support") if n >= 55 else sup_short
    res_med = _fit_pivot_line(active_candles, n, "resistance") if n >= 55 else res_short

    last_close = float(active_candles[-1]["c"]) if active_candles else 0.0
    breakout_status = "Đi trong kênh xu hướng"
    if res_short and last_close > res_short["current_value"] * 1.005:
        breakout_status = f"Breakout vượt Trendline kháng cự ({res_short['current_value']})"
    elif sup_short and last_close < sup_short["current_value"] * 0.995:
        breakout_status = f"Thủng Trendline hỗ trợ ({sup_short['current_value']}) — thận trọng"
    elif sup_short and last_close <= sup_short["current_value"] * 1.02:
        breakout_status = f"Chạm sát Trendline hỗ trợ ({sup_short['current_value']}) — vùng canh mua"

    return {
        "support_short": sup_short,
        "resistance_short": res_short,
        "support_med": sup_med,
        "resistance_med": res_med,
        "breakout_status": breakout_status,
    }


# ---------------------------------------------------------------------------
# 3. VECTORIZED FEATURES + CORRELATION DISCOVERY + RULE MINING
# ---------------------------------------------------------------------------
def _ema_arr(arr: np.ndarray, period: int) -> np.ndarray:
    out = np.empty_like(arr, dtype=float)
    alpha = 2.0 / (period + 1.0)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def _build_feature_matrix(
    closes: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    vols: np.ndarray,
) -> Tuple[List[str], np.ndarray]:
    """Build 10 continuous quantitative indicator series aligned across all bars."""
    n = len(closes)
    safe_c = np.maximum(closes, 1e-6)
    safe_v = np.maximum(vols, 1.0)

    # 1. RSI 14
    diff = np.diff(safe_c, prepend=safe_c[0])
    gain = np.where(diff > 0, diff, 0.0)
    loss = np.where(diff < 0, -diff, 0.0)
    avg_g = _ema_arr(gain, 14)
    avg_l = np.maximum(_ema_arr(loss, 14), 1e-8)
    rsi14 = 100.0 - 100.0 / (1.0 + avg_g / avg_l)

    # 2. Normalized MACD Histogram (%)
    macd = _ema_arr(safe_c, 12) - _ema_arr(safe_c, 26)
    sig = _ema_arr(macd, 9)
    macd_hist_pct = ((macd - sig) / safe_c) * 100.0

    # 3. Distance to EMA20 (%)
    ema20 = _ema_arr(safe_c, 20)
    ema20_dist = ((safe_c / np.maximum(ema20, 1e-6)) - 1.0) * 100.0

    # 4. Bollinger %B (20)
    sma20 = np.array([np.mean(safe_c[max(0, i - 19): i + 1]) for i in range(n)], dtype=float)
    std20 = np.array([np.std(safe_c[max(0, i - 19): i + 1]) for i in range(n)], dtype=float)
    bb_up = sma20 + 2.0 * std20
    bb_low = sma20 - 2.0 * std20
    bb_span = bb_up - bb_low
    bb_pctb = np.where(bb_span > 1e-8, (safe_c - bb_low) / np.maximum(bb_span, 1e-8), 0.5) * 100.0

    # 5. MFI 14
    tp = (highs + lows + safe_c) / 3.0
    mf = tp * safe_v
    pos_mf = np.where(np.diff(tp, prepend=tp[0]) >= 0, mf, 0.0)
    neg_mf = np.where(np.diff(tp, prepend=tp[0]) < 0, mf, 0.0)
    mfi14 = np.full(n, 50.0)
    for i in range(14, n):
        pm = np.sum(pos_mf[i - 13: i + 1])
        nm = np.sum(neg_mf[i - 13: i + 1])
        mfi14[i] = 100.0 if nm <= 1e-8 else (100.0 - 100.0 / (1.0 + pm / nm))

    # 6. OBV Slope 10D
    obv = np.zeros(n, dtype=float)
    for i in range(1, n):
        obv[i] = obv[i - 1] + (safe_v[i] if safe_c[i] > safe_c[i - 1] else (-safe_v[i] if safe_c[i] < safe_c[i - 1] else 0.0))
    obv_ema = _ema_arr(obv, 20)
    vol_mean = np.maximum(np.array([np.mean(safe_v[max(0, i - 19): i + 1]) for i in range(n)]), 1.0)
    obv_flow = (obv - obv_ema) / (vol_mean * 5.0)

    # 7. Trend Persistence (EMA10 vs EMA50 %)
    ema10 = _ema_arr(safe_c, 10)
    ema50 = _ema_arr(safe_c, 50)
    trend_gap = ((ema10 / np.maximum(ema50, 1e-6)) - 1.0) * 100.0

    # 8. ATR % (14)
    prev_c = np.roll(safe_c, 1)
    prev_c[0] = safe_c[0]
    tr = np.maximum(highs - lows, np.maximum(np.abs(highs - prev_c), np.abs(lows - prev_c)))
    atr14 = _ema_arr(tr, 14)
    atr_pct = (atr14 / safe_c) * 100.0

    # 9. Relative Volume Ratio
    rel_vol = safe_v / vol_mean

    # 10. PSY 12 (%)
    up_bar = (np.diff(safe_c, prepend=safe_c[0]) > 0).astype(float)
    psy12 = np.array([np.mean(up_bar[max(0, i - 11): i + 1]) * 100.0 for i in range(n)], dtype=float)

    labels = [
        "RSI (14)",
        "MACD Hist (%)",
        "Lệch EMA20 (%)",
        "Bollinger %B",
        "MFI Dòng tiền",
        "OBV Flow",
        "Trend EMA10/50",
        "Biến động ATR%",
        "Volume Ratio",
        "Tâm lý PSY12",
    ]
    mat = np.column_stack([
        rsi14, macd_hist_pct, ema20_dist, bb_pctb, mfi14,
        obv_flow, trend_gap, atr_pct, rel_vol, psy12,
    ])
    return labels, mat


def discover_indicator_relationships(
    labels: List[str],
    feat_mat: np.ndarray,
    closes: np.ndarray,
) -> Dict[str, Any]:
    """Compute 10x10 correlation matrix, forward IC, synergistic pairs & historical rules."""
    n = len(closes)
    if n < 80:
        return {"available": False, "labels": labels, "matrix": [], "synergies": [], "redundant": [], "discovered_rules": []}

    # Exclude warmup bars
    start = min(55, n // 4)
    X = feat_mat[start:-10]
    fwd5 = np.log(closes[start + 5: n - 5] / np.maximum(closes[start: n - 10], 1e-6)) * 100.0
    fwd10 = np.log(closes[start + 10: n] / np.maximum(closes[start: n - 10], 1e-6)) * 100.0

    if len(X) < 30:
        return {"available": False, "labels": labels, "matrix": [], "synergies": [], "redundant": [], "discovered_rules": []}

    # 10x10 Pearson Correlation Matrix (safe against zero-variance columns)
    k = len(labels)
    corr_mat = np.eye(k, dtype=float)
    stds = np.std(X, axis=0)
    for i in range(k):
        for j in range(i + 1, k):
            if stds[i] > 1e-9 and stds[j] > 1e-9:
                c_ij = float(np.corrcoef(X[:, i], X[:, j])[0, 1])
                c_ij = c_ij if math.isfinite(c_ij) else 0.0
                corr_mat[i, j] = c_ij
                corr_mat[j, i] = c_ij
    matrix_list = [[round(float(corr_mat[i, j]), 2) for j in range(k)] for i in range(k)]

    # Information Coefficient with future returns
    ic_rows = []
    for i, lbl in enumerate(labels):
        col = X[:, i]
        c5 = float(np.corrcoef(col, fwd5)[0, 1]) if np.std(col) > 1e-8 and np.std(fwd5) > 1e-8 else 0.0
        c10 = float(np.corrcoef(col, fwd10)[0, 1]) if np.std(col) > 1e-8 and np.std(fwd10) > 1e-8 else 0.0
        ic_rows.append({
            "indicator": lbl,
            "ic_5d": round(c5 if math.isfinite(c5) else 0.0, 3),
            "ic_10d": round(c10 if math.isfinite(c10) else 0.0, 3),
            "abs_ic": round(abs(c10 if math.isfinite(c10) else 0.0), 3),
        })
    ic_rows_sorted = sorted(ic_rows, key=lambda r: r["abs_ic"], reverse=True)

    # Identify Redundant (|corr| > 0.72) & Synergistic orthogonal pairs
    redundant = []
    synergies = []
    for i in range(k):
        for j in range(i + 1, k):
            r_ij = float(corr_mat[i, j])
            if abs(r_ij) >= 0.72:
                redundant.append({
                    "pair": f"{labels[i]} ↔ {labels[j]}",
                    "corr": round(r_ij, 2),
                    "note": "Trùng thông tin cao — nên chỉ chọn 1 đại diện để tránh nhiễu",
                })
            elif abs(r_ij) <= 0.42:
                comb_ic = abs(ic_rows[i]["ic_10d"]) + abs(ic_rows[j]["ic_10d"])
                if comb_ic >= 0.10:
                    synergies.append({
                        "pair": f"{labels[i]} + {labels[j]}",
                        "corr": round(r_ij, 2),
                        "joint_ic": round(comb_ic, 3),
                        "note": "Độ độc lập cao, bổ trợ góc nhìn tốt khi kết hợp",
                    })

    redundant.sort(key=lambda x: abs(x["corr"]), reverse=True)
    synergies.sort(key=lambda x: x["joint_ic"], reverse=True)

    # Rule Mining across full history
    rsi = X[:, 0]
    macd_h = X[:, 1]
    ema_d = X[:, 2]
    bb = X[:, 3]
    mfi = X[:, 4]
    obv_f = X[:, 5]
    tr_gap = X[:, 6]
    vol_r = X[:, 8]
    psy = X[:, 9]

    cur = feat_mat[-1]
    rule_defs = [
        ("RSI < 38 + BB %B < 25% + OBV Flow > 0", (rsi < 38) & (bb < 25) & (obv_f > 0), (cur[0] < 38) and (cur[3] < 25) and (cur[5] > 0), "MUA"),
        ("RSI quá bán (<35) + MFI < 35 + PSY < 35%", (rsi < 35) & (mfi < 35) & (psy < 35), (cur[0] < 35) and (cur[4] < 35) and (cur[9] < 35), "MUA"),
        ("Trend EMA10>EMA50 + MACD Hist > 0 + Vol > 1.2x", (tr_gap > 0) & (macd_h > 0) & (vol_r > 1.2), (cur[6] > 0) and (cur[1] > 0) and (cur[8] > 1.2), "MUA"),
        ("Kéo ngược về EMA20 (|lệch|<1.5%) + Trend tăng", (np.abs(ema_d) < 1.5) & (tr_gap > 1.0) & (rsi > 45), (abs(cur[2]) < 1.5) and (cur[6] > 1.0) and (cur[0] > 45), "MUA"),
        ("MFI dòng tiền mạnh (>62) + Giá dưới EMA20", (mfi > 62) & (ema_d < 0), (cur[4] > 62) and (cur[2] < 0), "MUA"),
        ("Quá mua RSI > 68 + BB %B > 88% + PSY > 68%", (rsi > 68) & (bb > 88) & (psy > 68), (cur[0] > 68) and (cur[3] > 88) and (cur[9] > 68), "BÁN"),
        ("Kéo giãn quá xa EMA20 (>+7%) + Vol đột biến", (ema_d > 7.0) & (vol_r > 1.4), (cur[2] > 7.0) and (cur[8] > 1.4), "BÁN"),
        ("Gãy dưới EMA20 + OBV suy yếu + MACD âm", (ema_d < -1.0) & (obv_f < -0.2) & (macd_h < 0), (cur[2] < -1.0) and (cur[5] < -0.2) and (cur[1] < 0), "BÁN"),
    ]

    rules_out = []
    for r_name, mask, active_now, side in rule_defs:
        cnt = int(np.sum(mask))
        if cnt < 5:
            continue
        r5 = fwd5[mask]
        r10 = fwd10[mask]
        if side == "MUA":
            wr5 = float(np.mean(r5 > 0) * 100.0)
            wr10 = float(np.mean(r10 > 0) * 100.0)
        else:
            wr5 = float(np.mean(r5 < 0) * 100.0)
            wr10 = float(np.mean(r10 < 0) * 100.0)
        rules_out.append({
            "rule": r_name,
            "side": side,
            "samples": cnt,
            "winrate_5d_pct": round(wr5, 1),
            "winrate_10d_pct": round(wr10, 1),
            "avg_return_5d_pct": round(float(np.mean(r5)), 2),
            "avg_return_10d_pct": round(float(np.mean(r10)), 2),
            "active_now": bool(active_now),
        })

    rules_out.sort(key=lambda x: (not x["active_now"], -x["winrate_10d_pct"], -x["samples"]))

    return {
        "available": True,
        "labels": labels,
        "matrix": matrix_list,
        "ic_ranking": ic_rows_sorted,
        "synergies": synergies[:6],
        "redundant": redundant[:6],
        "discovered_rules": rules_out,
    }


# ---------------------------------------------------------------------------
# 4. SELF-TRAINING CHRONOLOGICAL RIDGE + LOGISTIC + CONDITIONAL QUANTILES
# ---------------------------------------------------------------------------
def train_self_learning_meta_model(
    symbol: str,
    labels: List[str],
    feat_mat: np.ndarray,
    closes: np.ndarray,
    force_retrain: bool = False,
) -> Dict[str, Any]:
    """
    Train stock-specific L2 Ridge regression & L2 Logistic probability classifier on 70% earliest bars,
    evaluate strictly out-of-sample on recent 30% bars (zero look-ahead), then refit on 100% history
    for current live +5D and +10D forecasts and empirical quantiles.
    """
    n = len(closes)
    if n < 120:
        return {"available": False, "reason": "Cần >= 120 phiên lịch sử để tự train mô hình."}

    start = 55
    X_all = feat_mat[start:-10]
    y10_ret = ((closes[start + 10: n] / np.maximum(closes[start: n - 10], 1e-6)) - 1.0) * 100.0
    y5_ret = ((closes[start + 5: n - 5] / np.maximum(closes[start: n - 10], 1e-6)) - 1.0) * 100.0
    m = len(X_all)
    if m < 50:
        return {"available": False, "reason": "Không đủ mẫu huấn luyện."}

    split = max(30, int(m * 0.70))
    X_tr, X_te = X_all[:split], X_all[split:]
    y10_tr, y10_te = y10_ret[:split], y10_ret[split:]
    y5_tr = y5_ret[:split]

    # Standardize using ONLY training mean/std during validation check
    mu = np.mean(X_tr, axis=0)
    sd = np.maximum(np.std(X_tr, axis=0), 1e-6)
    X_tr_s = (X_tr - mu) / sd
    X_te_s = (X_te - mu) / sd

    lam = 18.0
    X_tr_b = np.column_stack([np.ones(len(X_tr_s)), X_tr_s])
    X_te_b = np.column_stack([np.ones(len(X_te_s)), X_te_s])
    reg_eye = np.eye(X_tr_b.shape[1]) * lam
    reg_eye[0, 0] = 0.0

    # Validation Ridge fit
    w_val = np.linalg.solve(X_tr_b.T @ X_tr_b + reg_eye, X_tr_b.T @ y10_tr)
    pred_te = X_te_b @ w_val
    oos_dir_acc = float(np.mean((pred_te > 0) == (y10_te > 0)) * 100.0) if len(y10_te) else 52.0
    oos_mae = float(np.mean(np.abs(pred_te - y10_te))) if len(y10_te) else 3.5

    # Validation L2 Logistic classifier
    y_bin_tr = (y10_tr > 0).astype(float)
    w_log = np.zeros(X_tr_b.shape[1], dtype=float)
    lr = 0.08
    for _ in range(180):
        z = np.clip(X_tr_b @ w_log, -20.0, 20.0)
        p = 1.0 / (1.0 + np.exp(-z))
        grad = (X_tr_b.T @ (p - y_bin_tr)) / len(y_bin_tr) + 0.05 * np.r_[0.0, w_log[1:]]
        w_log -= lr * grad
    p_te = 1.0 / (1.0 + np.exp(-np.clip(X_te_b @ w_log, -20.0, 20.0)))
    oos_log_acc = float(np.mean((p_te >= 0.5) == (y10_te > 0)) * 100.0) if len(y10_te) else 52.0

    # Refit on 100% history for live forecast
    mu_full = np.mean(X_all, axis=0)
    sd_full = np.maximum(np.std(X_all, axis=0), 1e-6)
    X_full_s = (X_all - mu_full) / sd_full
    X_full_b = np.column_stack([np.ones(len(X_full_s)), X_full_s])
    w10_full = np.linalg.solve(X_full_b.T @ X_full_b + reg_eye, X_full_b.T @ y10_ret)
    w5_full = np.linalg.solve(X_full_b.T @ X_full_b + reg_eye, X_full_b.T @ y5_ret)

    y_bin_full = (y10_ret > 0).astype(float)
    w_log_full = np.zeros(X_full_b.shape[1], dtype=float)
    for _ in range(200):
        z = np.clip(X_full_b @ w_log_full, -20.0, 20.0)
        p = 1.0 / (1.0 + np.exp(-z))
        grad = (X_full_b.T @ (p - y_bin_full)) / len(y_bin_full) + 0.05 * np.r_[0.0, w_log_full[1:]]
        w_log_full -= lr * grad

    cur_s = (feat_mat[-1] - mu_full) / sd_full
    cur_b = np.r_[1.0, cur_s]
    exp_ret_5d = float(np.clip(cur_b @ w5_full, -12.0, 15.0))
    exp_ret_10d = float(np.clip(cur_b @ w10_full, -18.0, 22.0))
    prob_up_10d = float(np.clip(100.0 / (1.0 + math.exp(-float(np.clip(cur_b @ w_log_full, -15.0, 15.0)))), 12.0, 88.0))

    # Empirical residual quantiles around expected price at +10D and +21D
    cur_p = float(closes[-1])
    res10 = y10_ret - (X_full_b @ w10_full)
    q10_r, q25_r, q50_r, q75_r, q90_r = np.percentile(res10, [10, 25, 50, 75, 90])

    # Feature weights ranking
    feat_weights = []
    for idx, lbl in enumerate(labels):
        w_val_i = float(w10_full[idx + 1])
        feat_weights.append({
            "feature": lbl,
            "weight": round(w_val_i, 3),
            "abs_weight": round(abs(w_val_i), 3),
            "direction": "Thuận chiều (+)" if w_val_i >= 0 else "Nghịch chiều (Mean-Rev -)",
            "current_z": round(float(cur_s[idx]), 2),
        })
    feat_weights.sort(key=lambda x: x["abs_weight"], reverse=True)

    trained_at = datetime.datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S")
    out = {
        "available": True,
        "symbol": symbol,
        "trained_at": trained_at,
        "force_retrained": bool(force_retrain),
        "train_samples": int(split),
        "oos_samples": int(len(X_te)),
        "oos_direction_acc_pct": round(max(oos_dir_acc, oos_log_acc), 1),
        "oos_ridge_acc_pct": round(oos_dir_acc, 1),
        "oos_logistic_acc_pct": round(oos_log_acc, 1),
        "oos_mae_pct": round(oos_mae, 2),
        "expected_return_5d_pct": round(exp_ret_5d, 2),
        "expected_return_10d_pct": round(exp_ret_10d, 2),
        "prob_up_10d_pct": round(prob_up_10d, 1),
        "prob_down_10d_pct": round(100.0 - prob_up_10d, 1),
        "quantiles_10d": {
            "p10": _round1(cur_p * (1.0 + (exp_ret_10d + q10_r) / 100.0)),
            "p25": _round1(cur_p * (1.0 + (exp_ret_10d + q25_r) / 100.0)),
            "p50": _round1(cur_p * (1.0 + (exp_ret_10d + q50_r) / 100.0)),
            "p75": _round1(cur_p * (1.0 + (exp_ret_10d + q75_r) / 100.0)),
            "p90": _round1(cur_p * (1.0 + (exp_ret_10d + q90_r) / 100.0)),
        },
        "feature_weights": feat_weights[:8],
    }

    # Persist lightweight summary to disk
    with _TRAIN_LOCK:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            store: Dict[str, Any] = {}
            if TRAINED_MODELS_FILE.is_file():
                store = json.loads(TRAINED_MODELS_FILE.read_text(encoding="utf-8"))
            store[symbol] = {
                "trained_at": trained_at,
                "oos_direction_acc_pct": out["oos_direction_acc_pct"],
                "expected_return_10d_pct": out["expected_return_10d_pct"],
                "prob_up_10d_pct": out["prob_up_10d_pct"],
                "top_features": [f["feature"] for f in feat_weights[:3]],
            }
            TRAINED_MODELS_FILE.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    return out


# ---------------------------------------------------------------------------
# 5. 7-PILLAR FUSION & 1-DECIMAL PYRAMIDING BUY/SELL ORDER LADDERS
# ---------------------------------------------------------------------------
def _generate_laddered_prices(
    low_p: float,
    high_p: float,
    side: str,
    anchors: List[float],
    count: int = 4,
) -> List[float]:
    """
    Generate `count` strictly ordered characteristic price levels rounded to 1 decimal place
    (e.g. [31.0, 31.8, 32.2, 32.9]), magnetized toward real structural S/R, Q1-Q3, Trendline
    and Quantile levels within [low_p, high_p].
    """
    lo = max(0.5, min(low_p, high_p - 0.4))
    hi = max(lo + 0.5, high_p)
    min_gap = 0.2 if lo >= 15.0 else 0.1

    raw_grid = np.linspace(lo, hi, count)
    picked: List[float] = []
    used_anchors = set()

    for idx, base_p in enumerate(raw_grid):
        best = float(base_p)
        span = (hi - lo) / max(1, count - 1)
        # Snap toward nearest unconsumed structural anchor if close enough
        best_dist = span * 0.42
        best_anc = None
        for a in anchors:
            a_r = _round1(a)
            if lo - 0.15 <= a_r <= hi + 0.15 and a_r not in used_anchors:
                d = abs(a_r - base_p)
                if d < best_dist:
                    best_dist = d
                    best = a_r
                    best_anc = a_r
        if best_anc is not None:
            used_anchors.add(best_anc)
        p_1 = _round1(max(0.5, best))
        # Ensure strictly increasing separation
        if picked and p_1 <= picked[-1] + min_gap - 1e-6:
            p_1 = _round1(picked[-1] + min_gap)
        picked.append(p_1)

    if side == "buy":
        # Buy ladder ordered highest (first entry) -> lowest (deepest fill)
        picked = sorted(picked, reverse=True)
    else:
        # Sell ladder ordered lowest (first TP) -> highest (stretch TP)
        picked = sorted(picked)
    return picked


def build_final_trade_ladder(
    *,
    symbol: str,
    current_price: float,
    quote: Dict[str, Any],
    regression: Dict[str, Any],
    grouped: Dict[str, Any],
    support_resistance: Dict[str, Any],
    quant_models_suite: Dict[str, Any],
    indicator_funnel_suite: Dict[str, Any],
    fundamentals: Dict[str, Any],
    trendlines: Dict[str, Any],
    trained_model: Dict[str, Any],
    news_ctx: Dict[str, Any],
    corr_discovery: Dict[str, Any],
    cash_budget_vnd: float = 150_000_000.0,
) -> Dict[str, Any]:
    """
    Synthesize all 7 Quant/Fundamental/News pillars into final verdict and explicit
    1-decimal pyramiding Buy & Sell tranches ("Chiến thuật nhồi lệnh mua / chốt lời").
    """
    c = max(0.5, float(current_price or 10.0))

    # Pillar 1: Regression & Auto-Trendlines
    slope_pct = float(regression.get("pct_change_line") or 0.0)
    r2 = float(regression.get("r_squared") or 0.0)
    p_trend = 50.0 + max(-32.0, min(35.0, slope_pct * (0.8 + 0.7 * r2) * 2.2))
    if trendlines.get("breakout_status", "").startswith("Breakout"):
        p_trend += 10.0
    elif "Thủng" in trendlines.get("breakout_status", ""):
        p_trend -= 10.0
    p_trend = round(max(12.0, min(95.0, p_trend)), 1)

    # Pillar 2: Grouped Quartiles & S/R Value Zone (cheap near Q1/Support = higher buy edge)
    q1 = _sf(grouped.get("q1"), c * 0.96)
    q2 = _sf(grouped.get("q2"), c)
    q3 = _sf(grouped.get("q3"), c * 1.05)
    span_q = max(0.5, q3 - q1)
    q_pos = (c - q1) / span_q  # 0 at Q1 (cheap), 1 at Q3 (expensive)
    p_quart = round(max(15.0, min(95.0, 84.0 - q_pos * 44.0)), 1)

    # Pillar 3: Self-Trained Probabilities + GARCH/GBM/LSTM Ensemble
    prob_self = _sf(trained_model.get("prob_up_10d_pct"), 52.0)
    ext_1w = ((quant_models_suite.get("extended_forecasts") or {}).get("1W") or {}).get("ensemble") or {}
    prob_ens = _sf(ext_1w.get("prob_up_pct"), 52.0)
    p_prob = round(max(12.0, min(95.0, 0.58 * prob_self + 0.42 * prob_ens)), 1)

    # Pillar 4: Sequential 6-Stage Funnel & Historical Rules
    funnel = indicator_funnel_suite.get("funnel") or {}
    p_funnel = round(_sf(funnel.get("overall_funnel_score_pct"), 52.0), 1)
    active_buy_rules = sum(1 for r in (corr_discovery.get("discovered_rules") or []) if r.get("active_now") and r.get("side") == "MUA")
    active_sell_rules = sum(1 for r in (corr_discovery.get("discovered_rules") or []) if r.get("active_now") and r.get("side") == "BÁN")
    p_funnel = round(max(10.0, min(95.0, p_funnel + active_buy_rules * 4.5 - active_sell_rules * 4.5)), 1)

    # Pillar 5: Money Flow & Foreign Investors
    snap = indicator_funnel_suite.get("snapshot") or {}
    mfi = _sf(snap.get("mfi14"), 50.0)
    cmf = _sf(snap.get("cmf20"), 0.0)
    f_buy = _sf(quote.get("foreign_buy_vol"), 0.0)
    f_sell = _sf(quote.get("foreign_sell_vol"), 0.0)
    f_net_bonus = 6.0 if f_buy > f_sell * 1.15 else (-6.0 if f_sell > f_buy * 1.15 else 0.0)
    p_flow = round(max(12.0, min(95.0, 0.5 * mfi + 25.0 + cmf * 60.0 + f_net_bonus + (6.0 if snap.get("obv_bull") else -4.0))), 1)

    # Pillar 6: Fundamentals
    p_fund = round(_sf(fundamentals.get("fundamental_score"), 55.0), 1)

    # Pillar 7: News & Catalysts
    p_news = round(_sf(news_ctx.get("news_score_0_100"), 50.0), 1)

    pillars = [
        {"key": "regression_trend", "label": "Xu hướng OLS & Trendline", "score": p_trend, "weight_pct": 15},
        {"key": "quartiles_sr", "label": "Phân vị Q1–Q3 & S/R", "score": p_quart, "weight_pct": 15},
        {"key": "self_trained_prob", "label": "Mô hình Tự Train & Xác suất", "score": p_prob, "weight_pct": 20},
        {"key": "funnel_indicators", "label": "Phễu 6 Tầng & Quy luật Chỉ báo", "score": p_funnel, "weight_pct": 18},
        {"key": "money_flow_vol", "label": "Dòng tiền & Khối lượng", "score": p_flow, "weight_pct": 12},
        {"key": "fundamental", "label": "Cơ bản (P/E, P/B, ROE, TT)", "score": p_fund, "weight_pct": 10},
        {"key": "news_catalyst", "label": "Tin tức & Xúc tác VN", "score": p_news, "weight_pct": 10},
    ]
    composite = round(sum(p["score"] * (p["weight_pct"] / 100.0) for p in pillars), 1)

    if composite >= 68.0 and q_pos <= 0.65:
        verdict_code, verdict_label = "STRONG_BUY", "MUA NHỒI LỆNH CHỦ ĐỘNG"
    elif composite >= 57.0:
        verdict_code, verdict_label = "ACCUMULATE", "CANH RẢI LỆNH MUA TÍCH LŨY"
    elif composite >= 44.0:
        verdict_code, verdict_label = "HOLD_LADDER", "NẮM GIỮ / GIAO DỊCH THEO MỐC"
    elif composite >= 33.0:
        verdict_code, verdict_label = "TRIM_SELL", "CANH BÁN TỈA DẦN Ở KHÁNG CỰ"
    else:
        verdict_code, verdict_label = "DEFENSIVE_SELL", "ƯU TIÊN CHỐT LỜI / PHÒNG THỦ"

    # Extract balanced & safety buy/sell bounds
    rz_bal = ((indicator_funnel_suite.get("risk_profile_zones") or {}).get("balanced") or {}).get("horizons") or {}
    rz_saf = ((indicator_funnel_suite.get("risk_profile_zones") or {}).get("safety") or {}).get("horizons") or {}
    bz_1w = (rz_bal.get("1W") or {}).get("buy_zone") or [c * 0.94, c * 0.99]
    bz_1m = (rz_saf.get("1M") or {}).get("buy_zone") or [c * 0.89, c * 0.96]
    sz_1w = (rz_bal.get("1W") or {}).get("sell_zone") or [c * 1.03, c * 1.08]
    sz_1m = (rz_bal.get("1M") or {}).get("sell_zone") or [c * 1.07, c * 1.15]

    supports = [float(x["price"]) for x in (support_resistance.get("supports") or []) if x.get("price")]
    resistances = [float(x["price"]) for x in (support_resistance.get("resistances") or []) if x.get("price")]
    q10d = trained_model.get("quantiles_10d") or {}

    # Anchors & bounds rounded cleanly to 1 decimal place
    buy_high = _round1(min(c * 0.998, max(float(bz_1w[1]), c * 0.978)))
    buy_low = _round1(max(0.5, min(float(bz_1m[0]), buy_high - max(1.2, c * 0.075))))
    # Also incorporate floor/ceiling bounds if reasonable, or swing depth
    buy_anchors = [
        *supports,
        q1,
        _sf(snap.get("ema20")),
        _sf(snap.get("bb_low")),
        _sf((trendlines.get("support_short") or {}).get("current_value")),
        _sf(q10d.get("p25")),
        _sf(q10d.get("p10")),
    ]
    buy_anchors = [a for a in buy_anchors if a > 0]
    buy_prices = _generate_laddered_prices(buy_low, buy_high, "buy", buy_anchors, count=4)

    # Pull Sell Ladder upward toward Resistance, Q3, Quantile P75/P90, Fair Value
    sell_low = _round1(max(c * 1.018, buy_prices[0] + max(0.8, c * 0.03), float(sz_1w[0])))
    sell_high = _round1(max(sell_low + max(1.6, c * 0.085), float(sz_1m[1]), q3 * 1.03))
    sell_anchors = [
        *resistances,
        q2,
        q3,
        _sf(snap.get("bb_up")),
        _sf((trendlines.get("resistance_short") or {}).get("current_value")),
        _sf(q10d.get("p75")),
        _sf(q10d.get("p90")),
        _sf(fundamentals.get("fair_value_k")),
    ]
    sell_anchors = [a for a in sell_anchors if a > 0]
    sell_prices = _generate_laddered_prices(sell_low, sell_high, "sell", sell_anchors, count=4)

    buy_weights = [15, 25, 30, 30]
    buy_names = [
        ("Mua 1 — Thăm dò", "Gần hỗ trợ ngắn / EMA20 — chia nhỏ vốn dò đáy"),
        ("Mua 2 — Nhồi lệnh", "Vùng cầu trung tâm / Q1–Hỗ trợ 1 — tối ưu giá vốn"),
        ("Mua 3 — Nhồi mạnh", "Sát vùng quá bán & đáy phân vị P25 — xác suất bật cao"),
        ("Mua 4 — Bắt đáy cực trị", "Vùng chiết khấu sâu S2 / P10 — phòng thủ biên an toàn"),
    ]
    tranche_budget_vnd = max(0.0, float(cash_budget_vnd)) * 0.25
    buy_ladder = []
    for idx, p1 in enumerate(buy_prices):
        alloc = buy_weights[idx]
        lbl, rsn = buy_names[idx]
        vnd_amt = round(tranche_budget_vnd * (alloc / 100.0), 0)
        est_shares = int((vnd_amt / (p1 * 1000.0)) // 100 * 100) if p1 > 0 else 0
        dist_pct = round((p1 / c - 1.0) * 100.0, 2)
        win_est = round(min(89.0, 56.0 + idx * 5.5 + (composite - 50.0) * 0.25), 1)
        buy_ladder.append({
            "level_no": idx + 1,
            "label": lbl,
            "price": p1,
            "alloc_pct": alloc,
            "est_cash_vnd": vnd_amt,
            "est_shares": est_shares,
            "distance_pct": dist_pct,
            "win_prob_pct": win_est,
            "reason": rsn,
        })

    sell_weights = [20, 25, 30, 25]
    sell_names = [
        ("Bán 1 — Chốt bảo toàn", "Chạm vùng cân bằng / kháng cự gần — thu hồi 1 phần vốn"),
        ("Bán 2 — Chốt kháng cự chính", "Kháng cự mạnh R1 / Quantile P75 — khóa lợi nhuận chính"),
        ("Bán 3 — Chốt vùng hưng phấn", "Vùng phân vị Q3 / Band trên Bollinger — chốt phần lớn"),
        ("Bán 4 — Chốt đỉnh phân vị", "Vùng kháng cự R2 / P90 — tối đa hóa lợi nhuận sóng"),
    ]
    sell_ladder = []
    for idx, p1 in enumerate(sell_prices):
        alloc = sell_weights[idx]
        lbl, rsn = sell_names[idx]
        upside = round((p1 / c - 1.0) * 100.0, 2)
        hit_est = round(max(22.0, min(86.0, 74.0 - idx * 12.0 + (p_prob - 50.0) * 0.35)), 1)
        sell_ladder.append({
            "level_no": idx + 1,
            "label": lbl,
            "price": p1,
            "alloc_pct": alloc,
            "upside_pct": upside,
            "hit_prob_pct": hit_est,
            "reason": rsn,
        })

    sl_soft = _round1(max(0.5, buy_prices[-1] * 0.965))
    sl_hard = _round1(max(0.5, min(sl_soft - 0.5, buy_prices[-1] * 0.93)))
    avg_buy = round(sum(b["price"] * b["alloc_pct"] for b in buy_ladder) / 100.0, 1)
    avg_sell = round(sum(s["price"] * s["alloc_pct"] for s in sell_ladder) / 100.0, 1)
    exp_rr = round(max(0.5, (avg_sell - avg_buy) / max(0.3, avg_buy - sl_hard)), 2)

    return {
        "symbol": symbol,
        "current_price": _round1(c),
        "composite_score": composite,
        "verdict_code": verdict_code,
        "verdict_label": verdict_label,
        "pillars": pillars,
        "buy_zone_range": [_round1(buy_prices[-1]), _round1(buy_prices[0])],
        "sell_zone_range": [_round1(sell_prices[0]), _round1(sell_prices[-1])],
        "avg_buy_entry": avg_buy,
        "avg_sell_target": avg_sell,
        "risk_reward_ratio": exp_rr,
        "buy_ladder": buy_ladder,
        "sell_ladder": sell_ladder,
        "stop_loss_levels": [
            {"label": "Cảnh báo hạ 50% tỷ trọng", "price": sl_soft, "pct_vs_current": round((sl_soft / c - 1.0) * 100.0, 2)},
            {"label": "Cắt lỗ dứt khoát (Hard SL)", "price": sl_hard, "pct_vs_current": round((sl_hard / c - 1.0) * 100.0, 2)},
        ],
    }


def run_full_intelligence_suite(
    *,
    symbol: str,
    active_candles: List[Dict[str, Any]],
    all_daily_candles: List[Dict[str, Any]],
    current_price: float,
    quote: Dict[str, Any],
    regression: Dict[str, Any],
    grouped: Dict[str, Any],
    support_resistance: Dict[str, Any],
    quant_models_suite: Dict[str, Any],
    indicator_funnel_suite: Dict[str, Any],
    fundamentals: Dict[str, Any],
    news_ctx: Dict[str, Any],
    force_retrain: bool = False,
) -> Dict[str, Any]:
    """Master orchestrator for trendlines, correlation mining, self-training & 1-decimal ladders."""
    work = all_daily_candles if len(all_daily_candles) >= 80 else active_candles
    closes = np.array([float(b["c"]) for b in work], dtype=float)
    highs = np.array([float(b["h"]) for b in work], dtype=float)
    lows = np.array([float(b["l"]) for b in work], dtype=float)
    vols = np.array([float(b.get("v") or 0.0) for b in work], dtype=float)

    labels, feat_mat = _build_feature_matrix(closes, highs, lows, vols)
    trendlines = compute_auto_trendlines(active_candles)
    corr_discovery = discover_indicator_relationships(labels, feat_mat, closes)
    trained_model = train_self_learning_meta_model(symbol, labels, feat_mat, closes, force_retrain=force_retrain)
    trade_ladder = build_final_trade_ladder(
        symbol=symbol,
        current_price=current_price,
        quote=quote,
        regression=regression,
        grouped=grouped,
        support_resistance=support_resistance,
        quant_models_suite=quant_models_suite,
        indicator_funnel_suite=indicator_funnel_suite,
        fundamentals=fundamentals,
        trendlines=trendlines,
        trained_model=trained_model,
        news_ctx=news_ctx,
        corr_discovery=corr_discovery,
    )

    return {
        "fundamentals": fundamentals,
        "trendlines": trendlines,
        "news_context": news_ctx,
        "intelligence": {
            "correlation_discovery": corr_discovery,
            "self_trained_model": trained_model,
        },
        "trade_ladder": trade_ladder,
    }
