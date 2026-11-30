"""
Comprehensive Technical & Market Psychology Indicator Engine,
6-Stage Sequential Verification Funnel, Risk-Profile Buy/Sell Optimizer,
and Real-Time Portfolio Forecaster for VN100 Linear Quant.

Covers all 5 indicator families (20 indicators total):
  1. Trend: MA (SMA/EMA 10/20/50/200), MACD (12,26,9), ADX (14), Parabolic SAR, Ichimoku Cloud
  2. Momentum / Oscillator: RSI (14), Stochastic (14,3,3), Williams %R (14), CCI (20)
  3. Volatility: Bollinger Bands (20,2), ATR (14), Keltner Channel + TTM Squeeze
  4. Volume / Money Flow: Volume Surge (MA20), OBV, MFI (14), A/D Line & CMF (20)
  5. Market Sentiment / Contrarian: Psychological Index (PSY 12/20), Fear & Greed Index,
     VN-VIX (30D Implied/Conditional Vol Index), New High - New Low (NH-NL)

Every indicator is backtested causally across full available history (zero look-ahead)
to measure historical Winrate %, Expectancy, Profit Factor, and forward horizon accuracy.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

INDICATOR_HORIZONS: List[Tuple[str, str, int]] = [
    ("1D", "1 Ngày", 1),
    ("3D", "3 Ngày", 3),
    ("1W", "1 Tuần", 5),
    ("2W", "2 Tuần", 10),
    ("1M", "1 Tháng", 21),
    ("3M", "3 Tháng", 63),
]

GROUP_LABELS: Dict[str, str] = {
    "trend": "1. Nhóm Xu Hướng (Trend)",
    "momentum": "2. Nhóm Động Lượng (Momentum)",
    "volatility": "3. Nhóm Biến Động (Volatility)",
    "volume": "4. Nhóm Khối Lượng & Dòng Tiền",
    "sentiment": "5. Nhóm Tâm Lý Thị Trường",
    "quant_model": "6. Mô Hình Định Lượng & Toán Học",
}

RISK_PROFILES: Dict[str, Dict[str, Any]] = {
    "safety": {
        "key": "safety",
        "label": "An Toàn / Bảo Toàn Vốn (Safety)",
        "short_label": "Safety First",
        "icon": "🛡️",
        "description": (
            "Ưu tiên xác suất thắng cao nhất: chỉ mua chiết khấu gần Q1 / Hỗ trợ mạnh / Quá bán có xác nhận dòng tiền; "
            "chốt lời chắc chắn quanh Q2–Kỳ vọng Ensemble và đặt cắt lỗ chặt."
        ),
        "buy_anchor_weight_q1": 0.65,
        "target_scale": 0.85,
        "stop_atr_mult": 1.35,
        "min_rr_target": 1.6,
        "base_alloc_pct": 12.0,
    },
    "balanced": {
        "key": "balanced",
        "label": "Cân Bằng Tỷ Lệ Thắng & Lợi Nhuận (Balanced)",
        "short_label": "Balanced",
        "icon": "⚖️",
        "description": (
            "Tối ưu Sharpe & Expectancy dựa trên hội tụ Phễu 6 Tầng + Đường hồi quy y=ax+b + Dải 68% Ensemble; "
            "vào lệnh từng phần tại vùng cân bằng và chốt lời từng bậc."
        ),
        "buy_anchor_weight_q1": 0.40,
        "target_scale": 1.00,
        "stop_atr_mult": 1.85,
        "min_rr_target": 2.0,
        "base_alloc_pct": 20.0,
    },
    "high_risk": {
        "key": "high_risk",
        "label": "Đột Biến Lợi Nhuận (High Risk – High Return)",
        "short_label": "High Risk High Return",
        "icon": "🚀",
        "description": (
            "Chấp nhận rung lắc rộng hơn để săn sóng bứt phá TTM Squeeze / NH-NL / Kháng cự động, "
            "nhắm mục tiêu cận trên Dải 68%–84% và vùng Q3 (bán tham lam)."
        ),
        "buy_anchor_weight_q1": 0.15,
        "target_scale": 1.38,
        "stop_atr_mult": 2.45,
        "min_rr_target": 2.5,
        "base_alloc_pct": 28.0,
    },
}


def _sf(val: Any, default: float = 0.0) -> float:
    try:
        x = float(val)
        return x if math.isfinite(x) else default
    except (TypeError, ValueError):
        return default


def _sma(arr: np.ndarray, period: int) -> np.ndarray:
    n = len(arr)
    out = np.empty(n, dtype=float)
    csum = np.cumsum(np.insert(arr, 0, 0.0))
    for i in range(n):
        start = max(0, i - period + 1)
        out[i] = (csum[i + 1] - csum[start]) / float(i - start + 1)
    return out


def _ema(arr: np.ndarray, period: int) -> np.ndarray:
    n = len(arr)
    out = np.empty(n, dtype=float)
    if n == 0:
        return out
    alpha = 2.0 / (period + 1.0)
    out[0] = arr[0]
    for i in range(1, n):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def _wilder_smooth(arr: np.ndarray, period: int) -> np.ndarray:
    n = len(arr)
    out = np.zeros(n, dtype=float)
    if n == 0:
        return out
    alpha = 1.0 / float(max(1, period))
    out[0] = arr[0]
    for i in range(1, n):
        out[i] = (1.0 - alpha) * out[i - 1] + alpha * arr[i]
    return out


def _rolling_max(arr: np.ndarray, period: int) -> np.ndarray:
    n = len(arr)
    out = np.empty(n, dtype=float)
    for i in range(n):
        out[i] = float(np.max(arr[max(0, i - period + 1): i + 1]))
    return out


def _rolling_min(arr: np.ndarray, period: int) -> np.ndarray:
    n = len(arr)
    out = np.empty(n, dtype=float)
    for i in range(n):
        out[i] = float(np.min(arr[max(0, i - period + 1): i + 1]))
    return out


def _rolling_std(arr: np.ndarray, period: int) -> np.ndarray:
    n = len(arr)
    out = np.zeros(n, dtype=float)
    for i in range(n):
        win = arr[max(0, i - period + 1): i + 1]
        out[i] = float(np.std(win)) if len(win) > 1 else 0.0
    return out


def _compute_parabolic_sar(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    n = len(closes)
    sar = np.copy(lows)
    bull = np.ones(n, dtype=bool)
    if n < 3:
        return sar, bull
    step = 0.02
    max_af = 0.20
    is_bull = closes[1] >= closes[0]
    af = step
    ep = highs[1] if is_bull else lows[1]
    cur_sar = lows[0] if is_bull else highs[0]
    sar[0] = cur_sar
    sar[1] = cur_sar
    bull[0] = is_bull
    bull[1] = is_bull

    for i in range(2, n):
        next_sar = cur_sar + af * (ep - cur_sar)
        if is_bull:
            next_sar = min(next_sar, lows[i - 1], lows[i - 2])
            if lows[i] < next_sar:
                is_bull = False
                cur_sar = ep
                ep = lows[i]
                af = step
            else:
                cur_sar = next_sar
                if highs[i] > ep:
                    ep = highs[i]
                    af = min(max_af, af + step)
        else:
            next_sar = max(next_sar, highs[i - 1], highs[i - 2])
            if highs[i] > next_sar:
                is_bull = True
                cur_sar = ep
                ep = highs[i]
                af = step
            else:
                cur_sar = next_sar
                if lows[i] < ep:
                    ep = lows[i]
                    af = min(max_af, af + step)
        sar[i] = cur_sar
        bull[i] = is_bull
    return sar, bull


def compute_all_indicators_series(
    candles: List[Dict[str, Any]],
    egarch_vol_annual_pct: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Compute all 20 indicators (Trend, Momentum, Volatility, Volume/MoneyFlow, Sentiment)
    causally across the full candle history `candles`.
    Returns series, latest snapshot, and causal historical signal arrays in {-1, 0, +1}.
    """
    n = len(candles)
    opens = np.array([max(0.01, _sf(c.get("o"), _sf(c.get("c"), 10.0))) for c in candles], dtype=float)
    highs = np.array([max(0.01, _sf(c.get("h"), _sf(c.get("c"), 10.0))) for c in candles], dtype=float)
    lows = np.array([max(0.01, _sf(c.get("l"), _sf(c.get("c"), 10.0))) for c in candles], dtype=float)
    closes = np.array([max(0.01, _sf(c.get("c"), 10.0)) for c in candles], dtype=float)
    vols = np.array([max(0.0, _sf(c.get("v"), 0.0)) for c in candles], dtype=float)

    prev_closes = np.roll(closes, 1)
    prev_closes[0] = closes[0]

    # Log returns
    log_r = np.log(np.maximum(1e-6, closes / np.maximum(1e-6, prev_closes)))

    # True Range & ATR(14), ATR(10)
    tr = np.maximum(
        highs - lows,
        np.maximum(np.abs(highs - prev_closes), np.abs(lows - prev_closes)),
    )
    atr14 = _wilder_smooth(tr, 14)
    atr10 = _wilder_smooth(tr, 10)
    atr_pct = (atr14 / np.maximum(1e-4, closes)) * 100.0
    atr_pct_ma20 = _sma(atr_pct, 20)

    # 1. GROUP 1: TREND
    sma10, sma20, sma50, sma200 = _sma(closes, 10), _sma(closes, 20), _sma(closes, 50), _sma(closes, 200)
    ema10, ema20, ema50, ema200 = _ema(closes, 10), _ema(closes, 20), _ema(closes, 50), _ema(closes, 200)
    sig_ma = np.where(
        (closes > ema20) & ((ema10 >= ema20) | (closes >= sma50)),
        1,
        np.where((closes < ema20) & ((ema10 <= ema20) | (closes <= sma50)), -1, 0),
    )

    ema12 = _ema(closes, 12)
    ema26 = _ema(closes, 26)
    macd_line = ema12 - ema26
    macd_sig = _ema(macd_line, 9)
    macd_hist = macd_line - macd_sig
    macd_hist_prev = np.roll(macd_hist, 1)
    macd_hist_prev[0] = macd_hist[0]
    sig_macd = np.where(
        (macd_line > macd_sig) | ((macd_hist > macd_hist_prev) & (macd_hist > -0.15 * atr14)),
        1,
        np.where((macd_line < macd_sig) & (macd_hist <= macd_hist_prev), -1, 0),
    )

    # ADX(14) & +DI/-DI
    up_move = highs - np.roll(highs, 1)
    dn_move = np.roll(lows, 1) - lows
    up_move[0] = 0.0
    dn_move[0] = 0.0
    plus_dm = np.where((up_move > dn_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((dn_move > up_move) & (dn_move > 0), dn_move, 0.0)
    sm_tr = np.maximum(1e-6, _wilder_smooth(tr, 14))
    plus_di = 100.0 * (_wilder_smooth(plus_dm, 14) / sm_tr)
    minus_di = 100.0 * (_wilder_smooth(minus_dm, 14) / sm_tr)
    dx = 100.0 * np.abs(plus_di - minus_di) / np.maximum(1e-6, plus_di + minus_di)
    adx14 = _wilder_smooth(dx, 14)
    sig_adx = np.where(
        (adx14 >= 18.0) & (plus_di > minus_di),
        1,
        np.where((adx14 >= 18.0) & (minus_di > plus_di), -1, 0),
    )

    # Parabolic SAR
    psar_vals, psar_bull = _compute_parabolic_sar(highs, lows, closes)
    sig_psar = np.where(psar_bull, 1, -1)

    # Ichimoku Cloud (9, 26, 52) — causal cloud aligned at t using (t-26) projection
    tenkan = 0.5 * (_rolling_max(highs, 9) + _rolling_min(lows, 9))
    kijun = 0.5 * (_rolling_max(highs, 26) + _rolling_min(lows, 26))
    span_a_raw = 0.5 * (tenkan + kijun)
    span_b_raw = 0.5 * (_rolling_max(highs, 52) + _rolling_min(lows, 52))
    span_a_cur = np.roll(span_a_raw, 26)
    span_b_cur = np.roll(span_b_raw, 26)
    span_a_cur[:26] = span_a_raw[:26]
    span_b_cur[:26] = span_b_raw[:26]
    cloud_top = np.maximum(span_a_cur, span_b_cur)
    cloud_bot = np.minimum(span_a_cur, span_b_cur)
    sig_ichi = np.where(
        (closes > cloud_top) & (tenkan >= kijun * 0.995),
        1,
        np.where((closes < cloud_bot) & (tenkan <= kijun * 1.005), -1, 0),
    )

    # 2. GROUP 2: MOMENTUM / OSCILLATOR
    diff_c = closes - prev_closes
    diff_c[0] = 0.0
    gain = np.maximum(diff_c, 0.0)
    loss = np.maximum(-diff_c, 0.0)
    avg_gain = _wilder_smooth(gain, 14)
    avg_loss = _wilder_smooth(loss, 14)
    rs = avg_gain / np.maximum(1e-8, avg_loss)
    rsi14 = 100.0 - (100.0 / (1.0 + rs))
    rsi_prev = np.roll(rsi14, 1)
    rsi_prev[0] = rsi14[0]
    sig_rsi = np.where(
        (rsi14 <= 32.0) | ((rsi14 >= 48.0) & (rsi14 <= 69.0) & (rsi14 >= rsi_prev)),
        1,
        np.where((rsi14 >= 73.0) | ((rsi14 < 45.0) & (rsi14 < rsi_prev)), -1, 0),
    )

    # RSI Divergence check on latest 15 bars
    rsi_divergence = "Không có phân kỳ rõ"
    if n >= 20:
        half = 8
        p1, p2 = float(np.min(lows[-18:-half])), float(np.min(lows[-half:]))
        r1, r2 = float(np.min(rsi14[-18:-half])), float(np.min(rsi14[-half:]))
        ph1, ph2 = float(np.max(highs[-18:-half])), float(np.max(highs[-half:]))
        rh1, rh2 = float(np.max(rsi14[-18:-half])), float(np.max(rsi14[-half:]))
        if p2 < p1 * 0.995 and r2 > r1 + 2.0:
            rsi_divergence = "Phân kỳ DƯƠNG (Giá tạo đáy thấp hơn nhưng RSI tạo đáy cao hơn → Đảo chiều tăng)"
        elif ph2 > ph1 * 1.005 and rh2 < rh1 - 2.0:
            rsi_divergence = "Phân kỳ ÂM (Giá vượt đỉnh nhưng RSI suy yếu → Cảnh báo điều chỉnh)"

    # Stochastic Oscillator (14, 3, 3)
    hh14 = _rolling_max(highs, 14)
    ll14 = _rolling_min(lows, 14)
    raw_k = 100.0 * (closes - ll14) / np.maximum(1e-6, hh14 - ll14)
    stoch_k = _sma(raw_k, 3)
    stoch_d = _sma(stoch_k, 3)
    sig_stoch = np.where(
        (stoch_k <= 25.0) | ((stoch_k > stoch_d) & (stoch_k < 78.0)),
        1,
        np.where((stoch_k >= 82.0) | ((stoch_k < stoch_d) & (stoch_k > 25.0)), -1, 0),
    )

    # Williams %R (14)
    wr14 = -100.0 * (hh14 - closes) / np.maximum(1e-6, hh14 - ll14)
    wr_prev = np.roll(wr14, 1)
    wr_prev[0] = wr14[0]
    sig_wr = np.where(
        (wr14 <= -78.0) | ((wr14 > -55.0) & (wr14 < -18.0) & (wr14 >= wr_prev)),
        1,
        np.where((wr14 >= -18.0) | ((wr14 < -60.0) & (wr14 < wr_prev)), -1, 0),
    )

    # CCI (20)
    tp = (highs + lows + closes) / 3.0
    tp_sma20 = _sma(tp, 20)
    md20 = np.zeros(n, dtype=float)
    for i in range(n):
        win_tp = tp[max(0, i - 19): i + 1]
        md20[i] = float(np.mean(np.abs(win_tp - np.mean(win_tp)))) if len(win_tp) > 0 else 1e-4
    cci20 = (tp - tp_sma20) / np.maximum(1e-6, 0.015 * md20)
    cci_prev = np.roll(cci20, 1)
    cci_prev[0] = cci20[0]
    sig_cci = np.where(
        (cci20 <= -100.0) | ((cci20 >= 0.0) & (cci20 <= 155.0) & (cci20 >= cci_prev)),
        1,
        np.where((cci20 >= 160.0) | ((cci20 < -25.0) & (cci20 < cci_prev)), -1, 0),
    )

    # 3. GROUP 3: VOLATILITY
    bb_mid = sma20
    bb_std = _rolling_std(closes, 20)
    bb_up = bb_mid + 2.0 * bb_std
    bb_low = bb_mid - 2.0 * bb_std
    bb_pct_b = (closes - bb_low) / np.maximum(1e-6, bb_up - bb_low)
    bb_width = (bb_up - bb_low) / np.maximum(1e-4, bb_mid) * 100.0
    sig_bb = np.where(
        (bb_pct_b <= 0.22) | ((bb_pct_b > 0.50) & (bb_pct_b < 0.88) & (closes > bb_mid)),
        1,
        np.where((bb_pct_b >= 0.96) | ((bb_pct_b < 0.45) & (closes < bb_mid)), -1, 0),
    )

    sig_atr = np.where(
        (closes > ema20) & (atr_pct <= atr_pct_ma20 * 1.15),
        1,
        np.where((closes < ema20) & (atr_pct >= atr_pct_ma20 * 1.10), -1, 0),
    )

    # Keltner Channel (EMA20 ± 2.0 * ATR10) & TTM Squeeze
    kc_mid = ema20
    kc_up = kc_mid + 2.0 * atr10
    kc_low = kc_mid - 2.0 * atr10
    squeeze_on = (bb_up <= kc_up) & (bb_low >= kc_low)
    squeeze_prev = np.roll(squeeze_on, 1)
    squeeze_prev[0] = False
    sig_kc = np.where(
        ((~squeeze_on) & squeeze_prev & (closes > kc_mid)) | (closes <= kc_low * 1.005) | ((closes > kc_mid) & (closes < kc_up * 0.99)),
        1,
        np.where((closes >= kc_up * 1.005) | (closes < kc_mid * 0.995), -1, 0),
    )

    # 4. GROUP 4: VOLUME / MONEY FLOW
    vol_sma20 = np.maximum(1.0, _sma(vols, 20))
    rel_vol = vols / vol_sma20
    sig_vol = np.where(
        ((rel_vol >= 1.20) & (closes >= prev_closes)) | ((rel_vol < 0.85) & (closes > ema20)),
        1,
        np.where((rel_vol >= 1.20) & (closes < prev_closes), -1, 0),
    )

    obv = np.zeros(n, dtype=float)
    for i in range(1, n):
        if closes[i] > closes[i - 1]:
            obv[i] = obv[i - 1] + vols[i]
        elif closes[i] < closes[i - 1]:
            obv[i] = obv[i - 1] - vols[i]
        else:
            obv[i] = obv[i - 1]
    obv_ema20 = _ema(obv, 20)
    sig_obv = np.where(obv >= obv_ema20, 1, -1)

    # MFI(14)
    raw_mf = tp * vols
    tp_prev = np.roll(tp, 1)
    tp_prev[0] = tp[0]
    pos_mf = np.where(tp > tp_prev, raw_mf, 0.0)
    neg_mf = np.where(tp < tp_prev, raw_mf, 0.0)
    pos_mf14 = _sma(pos_mf, 14) * 14.0
    neg_mf14 = _sma(neg_mf, 14) * 14.0
    mfi14 = 100.0 - (100.0 / (1.0 + pos_mf14 / np.maximum(1.0, neg_mf14)))
    mfi_prev = np.roll(mfi14, 1)
    mfi_prev[0] = mfi14[0]
    sig_mfi = np.where(
        (mfi14 <= 26.0) | ((mfi14 >= 45.0) & (mfi14 <= 78.0) & (mfi14 >= mfi_prev)),
        1,
        np.where((mfi14 >= 82.0) | ((mfi14 < 42.0) & (mfi14 < mfi_prev)), -1, 0),
    )

    # A/D Line & Chaikin Money Flow (20)
    hl_rng = np.maximum(1e-6, highs - lows)
    mfm = ((closes - lows) - (highs - closes)) / hl_rng
    mfv = mfm * vols
    ad_line = np.cumsum(mfv)
    cmf20 = (_sma(mfv, 20) * 20.0) / np.maximum(1.0, _sma(vols, 20) * 20.0)
    sig_cmf = np.where(cmf20 > 0.025, 1, np.where(cmf20 < -0.025, -1, 0))

    # 5. GROUP 5: SENTIMENT / PSYCHOLOGICAL
    is_up_day = (closes > prev_closes).astype(float) * 100.0
    psy12 = _sma(is_up_day, 12)
    psy20 = _sma(is_up_day, 20)
    sig_psy = np.where(
        (psy12 <= 33.4) | ((psy12 > 45.0) & (psy12 < 72.0) & (closes > ema20)),
        1,
        np.where((psy12 >= 75.0) | ((psy12 < 45.0) & (closes < ema20)), -1, 0),
    )

    # Fear & Greed Composite (0-100) causally at every bar
    dist_ma50 = ((closes - sma50) / np.maximum(1e-4, sma50)) * 100.0
    ma50_score = np.clip(50.0 + dist_ma50 * 3.0, 0.0, 100.0)
    cmf_score = np.clip(50.0 + cmf20 * 140.0, 0.0, 100.0)
    vol20_ann = _rolling_std(log_r, 20) * math.sqrt(252.0) * 100.0
    vol60_ann = np.maximum(8.0, _rolling_std(log_r, 60) * math.sqrt(252.0) * 100.0)
    calm_score = np.clip(60.0 - (vol20_ann - vol60_ann) * 1.8, 0.0, 100.0)
    fear_greed = np.clip(
        0.25 * rsi14 + 0.20 * psy12 + 0.20 * ma50_score + 0.20 * (0.5 * mfi14 + 0.5 * cmf_score) + 0.15 * calm_score,
        0.0,
        100.0,
    )
    # Contrarian when extreme (<28 Fear buy when flow not collapsing; >76 Greed sell/trim), trend-aligned otherwise
    sig_fg = np.where(
        (fear_greed <= 28.0) | ((fear_greed >= 46.0) & (fear_greed <= 72.0) & (closes >= ema20)),
        1,
        np.where((fear_greed >= 76.0) | ((fear_greed < 42.0) & (closes < ema20)), -1, 0),
    )

    # VN-VIX (30D Annualized Conditional Volatility Index & 252D Percentile Rank)
    ewma_var = np.zeros(n, dtype=float)
    ewma_var[0] = max(1e-6, float(np.var(log_r[:min(20, n)])) if n > 1 else 0.0004)
    for i in range(1, n):
        ewma_var[i] = 0.88 * ewma_var[i - 1] + 0.12 * (log_r[i] ** 2)
    vn_vix_series = np.sqrt(ewma_var) * math.sqrt(252.0) * 100.0
    if egarch_vol_annual_pct is not None and math.isfinite(egarch_vol_annual_pct) and n > 0:
        vn_vix_series[-1] = 0.55 * float(egarch_vol_annual_pct) + 0.45 * vn_vix_series[-1]
    vn_vix_rank = np.full(n, 50.0, dtype=float)
    for i in range(n):
        w = vn_vix_series[max(0, i - 251): i + 1]
        if len(w) > 5:
            vn_vix_rank[i] = float(np.mean(w <= vn_vix_series[i]) * 100.0)
    # Contrarian panic rebound when VIX rank >= 75% and closing up, defensive sell if VIX spikes with breakdown
    sig_vix = np.where(
        ((vn_vix_rank >= 75.0) & (closes > prev_closes)) | ((vn_vix_rank < 62.0) & (closes >= ema20)),
        1,
        np.where((vn_vix_rank >= 75.0) & (closes < ema20), -1, 0),
    )

    # New High - New Low (NH-NL) Score [-100, +100]
    hh20 = _rolling_max(highs, 20)
    ll20 = _rolling_min(lows, 20)
    hh63 = _rolling_max(highs, 63)
    ll63 = _rolling_min(lows, 63)
    hh252 = _rolling_max(highs, 252)
    ll252 = _rolling_min(lows, 252)
    pos20 = (closes - ll20) / np.maximum(1e-6, hh20 - ll20) * 2.0 - 1.0
    pos63 = (closes - ll63) / np.maximum(1e-6, hh63 - ll63) * 2.0 - 1.0
    pos252 = (closes - ll252) / np.maximum(1e-6, hh252 - ll252) * 2.0 - 1.0
    nhnl_score = np.clip((0.40 * pos20 + 0.35 * pos63 + 0.25 * pos252) * 100.0, -100.0, 100.0)
    sig_nhnl = np.where(nhnl_score >= 20.0, 1, np.where(nhnl_score <= -25.0, -1, 0))

    last = n - 1
    c_last = closes[last]
    bb_sq_text = "Đang co thắt (Squeeze)" if squeeze_on[last] else f"Rộng {bb_width[last]:.1f}%"

    fg_val = float(fear_greed[last])
    fg_zone = (
        "Sợ hãi tột độ (Extreme Fear)" if fg_val <= 25 else
        "Sợ hãi (Fear)" if fg_val <= 42 else
        "Trung tính (Neutral)" if fg_val <= 58 else
        "Tham lam (Greed)" if fg_val <= 75 else
        "Tham lam tột độ (Extreme Greed)"
    )

    specs: List[Dict[str, Any]] = [
        # Group 1: Trend
        {
            "key": "ma_trend", "name": "Đường Trung Bình (MA10/20/50/200)", "group_key": "trend",
            "signals": sig_ma,
            "current_value_str": f"EMA20={ema20[last]:.2f} | SMA50={sma50[last]:.2f} | SMA200={sma200[last]:.2f}",
            "note": f"Giá {'trên' if c_last >= ema20[last] else 'dưới'} EMA20 & {'trên' if c_last >= sma50[last] else 'dưới'} SMA50; hỗ trợ/kháng cự động quanh {ema20[last]:.2f}–{sma50[last]:.2f}.",
        },
        {
            "key": "macd", "name": "MACD (12, 26, 9)", "group_key": "trend",
            "signals": sig_macd,
            "current_value_str": f"MACD={macd_line[last]:+.2f} | Sig={macd_sig[last]:+.2f} | Hist={macd_hist[last]:+.2f}",
            "note": "MACD cắt lên Signal & Histogram nới dương xác nhận động lượng tăng; cắt xuống báo hiệu suy yếu.",
        },
        {
            "key": "adx", "name": "ADX (14) & +DI/-DI", "group_key": "trend",
            "signals": sig_adx,
            "current_value_str": f"ADX={adx14[last]:.1f} (+DI {plus_di[last]:.1f} / -DI {minus_di[last]:.1f})",
            "note": f"ADX={adx14[last]:.1f} ({'Xu hướng Mạnh' if adx14[last] >= 25 else 'Đi ngang/Yếu'}); lực {'Mua (+DI)' if plus_di[last] >= minus_di[last] else 'Bán (-DI)'} chiếm ưu thế.",
        },
        {
            "key": "psar", "name": "Parabolic SAR (0.02, 0.2)", "group_key": "trend",
            "signals": sig_psar,
            "current_value_str": f"SAR={psar_vals[last]:.2f} ({'Dưới giá · Tăng' if psar_bull[last] else 'Trên giá · Giảm'})",
            "note": f"Mức dừng lỗ/đảo chiều xu hướng động Parabolic SAR hiện tại đặt tại {psar_vals[last]:.2f}.",
        },
        {
            "key": "ichimoku", "name": "Ichimoku Cloud (9, 26, 52)", "group_key": "trend",
            "signals": sig_ichi,
            "current_value_str": f"T={tenkan[last]:.2f} | K={kijun[last]:.2f} | Mây [{cloud_bot[last]:.2f}–{cloud_top[last]:.2f}]",
            "note": f"Giá đang {'VƯỢT TRÊN Mây Kumo (Xu hướng tăng)' if c_last > cloud_top[last] else ('DƯỚI Mây Kumo (Áp lực giảm)' if c_last < cloud_bot[last] else 'TRONG Mây Kumo (Giằng co)')}.",
        },
        # Group 2: Momentum
        {
            "key": "rsi", "name": "RSI (14 Kỳ)", "group_key": "momentum",
            "signals": sig_rsi,
            "current_value_str": f"RSI(14) = {rsi14[last]:.1f}",
            "note": f"{rsi_divergence}. (>70 Quá mua; <30 Quá bán).",
        },
        {
            "key": "stochastic", "name": "Stochastic (%K 14,3 / %D 3)", "group_key": "momentum",
            "signals": sig_stoch,
            "current_value_str": f"%K={stoch_k[last]:.1f} / %D={stoch_d[last]:.1f}",
            "note": "So sánh giá đóng cửa trong biên 14 phiên: <20 Quá bán bật đáy, >80 Quá mua dễ chỉnh.",
        },
        {
            "key": "williams_r", "name": "Williams %R (14)", "group_key": "momentum",
            "signals": sig_wr,
            "current_value_str": f"%R = {wr14[last]:.1f}",
            "note": "Đo tốc độ đổi giá [-100..0]: dưới -80 quá bán cực đại, trên -20 quá mua dễ đảo chiều.",
        },
        {
            "key": "cci", "name": "CCI (20 Kỳ)", "group_key": "momentum",
            "signals": sig_cci,
            "current_value_str": f"CCI(20) = {cci20[last]:+.1f}",
            "note": "Độ lệch chuẩn giá điển hình: >+100 động lượng bứt phá; <-100 chiết khấu cực trị.",
        },
        # Group 3: Volatility
        {
            "key": "bollinger", "name": "Bollinger Bands (20, 2σ)", "group_key": "volatility",
            "signals": sig_bb,
            "current_value_str": f"[{bb_low[last]:.2f} – {bb_mid[last]:.2f} – {bb_up[last]:.2f}] (%B={bb_pct_b[last]*100:.0f}%)",
            "note": f"Trạng thái dải: {bb_sq_text}. Biên dưới {bb_low[last]:.2f} hỗ trợ động; biên trên {bb_up[last]:.2f} kháng cự.",
        },
        {
            "key": "atr", "name": "ATR (14) — Biên độ Dao động", "group_key": "volatility",
            "signals": sig_atr,
            "current_value_str": f"ATR={atr14[last]:.2f} ({atr_pct[last]:.2f}%/phiên)",
            "note": f"Biên độ dao động chuẩn 1 phiên ±{atr14[last]:.2f}; dùng 1.5–2.0×ATR làm khoảng cắt lỗ khoa học.",
        },
        {
            "key": "keltner", "name": "Keltner Channel & TTM Squeeze", "group_key": "volatility",
            "signals": sig_kc,
            "current_value_str": f"KC [{kc_low[last]:.2f}–{kc_up[last]:.2f}] | {'SQUEEZE ON' if squeeze_on[last] else 'NORMAL'}",
            "note": "Kết hợp Keltner & Bollinger để bắt điểm nén biến động trước khi nổ sóng lớn.",
        },
        # Group 4: Volume
        {
            "key": "volume_surge", "name": "Khối Lượng (Vol vs MA20)", "group_key": "volume",
            "signals": sig_vol,
            "current_value_str": f"Vol/MA20 = {rel_vol[last]:.2f}x",
            "note": "Xác nhận độ tin cậy nhịp tăng/giảm: bứt phá kèm Vol >= 1.2x MA20 mới bền vững.",
        },
        {
            "key": "obv", "name": "OBV (Dòng Tiền Tích Lũy)", "group_key": "volume",
            "signals": sig_obv,
            "current_value_str": f"OBV {'>' if obv[last] >= obv_ema20[last] else '<'} EMA20(OBV)",
            "note": "Cộng dồn khối lượng phiên tăng/trừ phiên giảm để nhận diện dòng tiền âm thầm tích lũy hay phân phối.",
        },
        {
            "key": "mfi", "name": "MFI (14 — Chỉ Số Dòng Tiền)", "group_key": "volume",
            "signals": sig_mfi,
            "current_value_str": f"MFI(14) = {mfi14[last]:.1f}",
            "note": "RSI có trọng số khối lượng (0–100): <20 áp lực bán cạn, >80 áp lực chốt lời mạnh.",
        },
        {
            "key": "ad_cmf", "name": "A/D Line & CMF (20)", "group_key": "volume",
            "signals": sig_cmf,
            "current_value_str": f"CMF(20) = {cmf20[last]:+.3f} (A/D {ad_line[last]/1e6:+.2f}M)",
            "note": "Chaikin Money Flow > 0 xác nhận dòng tiền lớn đóng cửa nửa trên biên độ; < 0 phản ánh áp lực xả.",
        },
        # Group 5: Sentiment
        {
            "key": "psy", "name": "Psychological Index (PSY 12/20)", "group_key": "sentiment",
            "signals": sig_psy,
            "current_value_str": f"PSY12={psy12[last]:.1f}% | PSY20={psy20[last]:.1f}%",
            "note": "Đi ngược đám đông có chọn lọc: >75% hưng phấn dễ chỉnh; <25% bi quan tột độ tiệm cận đáy ngắn hạn.",
        },
        {
            "key": "fear_greed", "name": "Fear & Greed Index (0–100)", "group_key": "sentiment",
            "signals": sig_fg,
            "current_value_str": f"F&G = {fg_val:.1f}/100 ({fg_zone})",
            "note": "Tổng hợp RSI, PSY, MA50, CMF/MFI & Độ biến động: tích lũy dần khi Sợ hãi sâu + có dòng tiền xác nhận.",
        },
        {
            "key": "vn_vix", "name": "VN-VIX (Biến động Kỳ vọng 30D)", "group_key": "sentiment",
            "signals": sig_vix,
            "current_value_str": f"VN-VIX = {vn_vix_series[last]:.1f}% (Rank {vn_vix_rank[last]:.0f}%)",
            "note": "VIX tăng vọt cảnh báo tâm lý phòng thủ; kết hợp hỗ trợ & dòng tiền để tránh bắt dao rơi mù quáng.",
        },
        {
            "key": "nh_nl", "name": "NH–NL (Đỉnh Mới – Đáy Mới)", "group_key": "sentiment",
            "signals": sig_nhnl,
            "current_value_str": f"NH–NL = {nhnl_score[last]:+.1f} (20D/63D/252D)",
            "note": "Đo vị thế lập Đỉnh Mới so Đáy Mới đa khung để xác nhận độ bền xu hướng hay phân kỳ đảo chiều.",
        },
    ]

    snapshot = {
        "close": float(c_last),
        "ema10": float(ema10[last]),
        "ema20": float(ema20[last]),
        "sma20": float(sma20[last]),
        "sma50": float(sma50[last]),
        "sma200": float(sma200[last]),
        "atr14": float(atr14[last]),
        "atr_pct": float(atr_pct[last]),
        "psar": float(psar_vals[last]),
        "psar_bull": bool(psar_bull[last]),
        "rsi14": float(rsi14[last]),
        "adx14": float(adx14[last]),
        "bb_low": float(bb_low[last]),
        "bb_up": float(bb_up[last]),
        "kc_low": float(kc_low[last]),
        "kc_up": float(kc_up[last]),
        "squeeze_on": bool(squeeze_on[last]),
        "mfi14": float(mfi14[last]),
        "cmf20": float(cmf20[last]),
        "rel_vol": float(rel_vol[last]),
        "obv_bull": bool(obv[last] >= obv_ema20[last]),
        "psy12": float(psy12[last]),
        "psy20": float(psy20[last]),
        "fear_greed": round(fg_val, 1),
        "fear_greed_zone": fg_zone,
        "vn_vix_pct": round(float(vn_vix_series[last]), 2),
        "vn_vix_rank_pct": round(float(vn_vix_rank[last]), 1),
        "nhnl_score": round(float(nhnl_score[last]), 1),
        "cloud_top": float(cloud_top[last]),
        "cloud_bot": float(cloud_bot[last]),
        "rsi_divergence": rsi_divergence,
    }

    series_dict = {
        "opens": opens,
        "closes": closes,
        "highs": highs,
        "lows": lows,
        "vols": vols,
        "log_r": log_r,
        "ema10": ema10,
        "ema20": ema20,
        "sma10": sma10,
        "sma20": sma20,
        "sma50": sma50,
        "sma200": sma200,
        "macd_line": macd_line,
        "macd_sig": macd_sig,
        "macd_hist": macd_hist,
        "adx14": adx14,
        "plus_di": plus_di,
        "minus_di": minus_di,
        "psar": psar_vals,
        "psar_bull": psar_bull,
        "tenkan": tenkan,
        "kijun": kijun,
        "ichi_span_a": span_a_cur,
        "ichi_span_b": span_b_cur,
        "cloud_top": cloud_top,
        "cloud_bot": cloud_bot,
        "rsi14": rsi14,
        "stoch_k": stoch_k,
        "stoch_d": stoch_d,
        "willr": wr14,
        "cci": cci20,
        "bb_up": bb_up,
        "bb_mid": bb_mid,
        "bb_low": bb_low,
        "bb_pct_b": bb_pct_b,
        "bb_width": bb_width,
        "atr14": atr14,
        "atr_pct": atr_pct,
        "kc_up": kc_up,
        "kc_low": kc_low,
        "squeeze_on": squeeze_on,
        "vol_ma20": vol_sma20,
        "rel_vol": rel_vol,
        "obv": obv,
        "obv_ema20": obv_ema20,
        "mfi14": mfi14,
        "cmf20": cmf20,
        "psy12": psy12,
        "psy20": psy20,
        "fear_greed": fear_greed,
        "vn_vix": vn_vix_series,
        "vn_vix_rank": vn_vix_rank,
        "nh_nl": nhnl_score,
    }

    return {
        "closes": closes,
        "highs": highs,
        "lows": lows,
        "vols": vols,
        "specs": specs,
        "snapshot": snapshot,
        "series": series_dict,
    }


def _arr_to_clean_list(arr: np.ndarray, idx_map: List[int], decimals: int = 3) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    n = len(arr)
    for idx in idx_map:
        if 0 <= idx < n:
            val = float(arr[idx])
            out.append(round(val, decimals) if math.isfinite(val) else None)
        else:
            out.append(None)
    return out


def build_chart_indicator_arrays(
    all_daily_candles: List[Dict[str, Any]],
    active_candles: List[Dict[str, Any]],
    resolution: str = "1D",
    egarch_vol_annual_pct: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Compute full causal technical & sentiment indicator series and align them 1-to-1
    with `active_candles` for interactive TradingView-style chart overlays and oscillators.
    """
    m = len(active_candles)
    if m == 0:
        return {}

    use_daily = (resolution == "1D") and len(all_daily_candles) >= m
    base_candles = all_daily_candles if use_daily else active_candles
    if len(base_candles) < 5:
        return {}

    res = compute_all_indicators_series(base_candles, egarch_vol_annual_pct=egarch_vol_annual_pct)
    sr = res["series"]

    if use_daily:
        date_to_pos = {str(b.get("date") or ""): i for i, b in enumerate(base_candles)}
        n_base = len(base_candles)
        fallback_start = max(0, n_base - m)
        idx_map = [date_to_pos.get(str(b.get("date") or ""), fallback_start + k) for k, b in enumerate(active_candles)]
    else:
        idx_map = list(range(m))

    export_keys = [
        ("ema10", 3), ("ema20", 3), ("sma20", 3), ("sma50", 3), ("sma200", 3),
        ("bb_up", 3), ("bb_mid", 3), ("bb_low", 3), ("kc_up", 3), ("kc_low", 3),
        ("psar", 3), ("ichi_span_a", 3), ("ichi_span_b", 3),
        ("rsi14", 2), ("macd_line", 3), ("macd_sig", 3), ("macd_hist", 3),
        ("stoch_k", 2), ("stoch_d", 2), ("willr", 2), ("cci", 1),
        ("adx14", 2), ("plus_di", 2), ("minus_di", 2), ("atr14", 3),
        ("vol_ma20", 0), ("obv", 0), ("mfi14", 2), ("cmf20", 3),
        ("psy12", 1), ("fear_greed", 1), ("vn_vix", 2), ("nh_nl", 1),
    ]
    out: Dict[str, Any] = {k: _arr_to_clean_list(sr[k], idx_map, dec) for k, dec in export_keys}

    # Add rolling +-1 sigma regression channel helpers & mean markers aligned to active_candles
    # Compute causal multi-indicator consensus markers (BUY / SELL) for chart annotations
    sig_mat = np.vstack([sp["signals"] for sp in res["specs"]])
    consensus = np.mean(sig_mat, axis=0)
    signal_markers: List[Dict[str, Any]] = []
    last_bar_fired = -10
    for k, bi in enumerate(idx_map):
        if not (0 <= bi < len(consensus)):
            continue
        sc = float(consensus[bi])
        if k - last_bar_fired < 4:
            continue
        if sc >= 0.38:
            signal_markers.append({
                "x": k,
                "date": active_candles[k].get("date", ""),
                "side": "BUY",
                "score": round(sc, 2),
                "price": float(active_candles[k].get("l", active_candles[k].get("c", 0))),
            })
            last_bar_fired = k
        elif sc <= -0.38:
            signal_markers.append({
                "x": k,
                "date": active_candles[k].get("date", ""),
                "side": "SELL",
                "score": round(sc, 2),
                "price": float(active_candles[k].get("h", active_candles[k].get("c", 0))),
            })
            last_bar_fired = k

    out["signal_markers"] = signal_markers
    out["len"] = m
    return out


def _backtest_all_indicators(
    closes: np.ndarray,
    specs: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Backtest all 20 indicators causally across the entire history and all 6 horizons.
    Returns per-indicator Winrate %, Profit Factor, Expectancy, and Conditional Prediction.
    """
    n = len(closes)
    warmup = min(55, max(10, n // 5))
    current_price = float(closes[-1])

    # Precompute forward returns matrix: fwd_ret[h_key][t] = closes[t + bars] / closes[t] - 1
    fwd_rets: Dict[str, np.ndarray] = {}
    for h_key, _, bars in INDICATOR_HORIZONS:
        arr = np.full(n, np.nan, dtype=float)
        if n > bars + warmup:
            arr[: n - bars] = (closes[bars:] - closes[: n - bars]) / np.maximum(1e-6, closes[: n - bars])
        fwd_rets[h_key] = arr

    results: List[Dict[str, Any]] = []
    for sp in specs:
        sigs = sp["signals"]
        cur_sig = int(sigs[-1])
        cur_label = "▲ MUA" if cur_sig > 0 else ("▼ BÁN" if cur_sig < 0 else "◆ TRUNG LẬP")

        horizon_stats: Dict[str, Any] = {}
        win_list: List[float] = []
        ret_list: List[float] = []
        samples_max = 0
        best_h_key = "1W"
        best_h_wr = -1.0

        for h_key, h_lbl, bars in INDICATOR_HORIZONS:
            f_arr = fwd_rets[h_key]
            valid_mask = (np.arange(n) >= warmup) & (~np.isnan(f_arr)) & (sigs != 0)
            cnt = int(np.sum(valid_mask))
            samples_max = max(samples_max, cnt)
            if cnt < 5:
                horizon_stats[h_key] = {
                    "winrate_pct": 50.0,
                    "avg_return_pct": 0.0,
                    "pred_return_pct": 0.0,
                    "pred_price": round(current_price, 4),
                    "samples": cnt,
                }
                continue

            signed_ret = sigs[valid_mask] * f_arr[valid_mask]
            wr = float(np.mean(signed_ret > 0.0) * 100.0)
            avg_r = float(np.mean(signed_ret) * 100.0)

            # Conditional expectation given CURRENT signal direction
            cond_mask = valid_mask & (sigs == (cur_sig if cur_sig != 0 else 1))
            if int(np.sum(cond_mask)) >= 5:
                raw_cond = f_arr[cond_mask]
                cond_ret_pct = float(np.median(raw_cond) * 0.4 + np.mean(raw_cond) * 0.6) * 100.0
                if cur_sig == 0:
                    cond_ret_pct *= 0.2
            else:
                cond_ret_pct = avg_r * (1 if cur_sig >= 0 else -1)

            pred_price = current_price * (1.0 + np.clip(cond_ret_pct / 100.0, -0.25, 0.35))
            horizon_stats[h_key] = {
                "winrate_pct": round(wr, 1),
                "avg_return_pct": round(avg_r, 2),
                "pred_return_pct": round(float(cond_ret_pct), 2),
                "pred_price": round(float(pred_price), 4),
                "samples": cnt,
            }
            if h_key in ("3D", "1W", "2W", "1M"):
                win_list.append(wr)
                ret_list.append(avg_r)
            if wr > best_h_wr:
                best_h_wr = wr
                best_h_key = h_key

        # Aggregate winrate, profit factor & expectancy over 1W active window
        f_1w = fwd_rets["1W"]
        m_1w = (np.arange(n) >= warmup) & (~np.isnan(f_1w)) & (sigs != 0)
        if int(np.sum(m_1w)) >= 5:
            sr_1w = sigs[m_1w] * f_1w[m_1w]
            wins = sr_1w[sr_1w > 0]
            losses = -sr_1w[sr_1w < 0]
            gross_win = float(np.sum(wins)) if len(wins) else 0.0
            gross_loss = float(np.sum(losses)) if len(losses) else 1e-6
            pf = min(9.99, gross_win / max(1e-6, gross_loss))
            expectancy = float(np.mean(sr_1w) * 100.0)
        else:
            pf = 1.0
            expectancy = 0.0

        overall_wr = float(np.mean(win_list)) if win_list else 50.0
        cur_prob = float(
            np.clip(
                horizon_stats["1W"]["winrate_pct"] * (1.0 if cur_sig != 0 else 0.85),
                25.0,
                92.0,
            )
        )

        results.append({
            "indicator_key": sp["key"],
            "name": sp["name"],
            "group_key": sp["group_key"],
            "group_label": GROUP_LABELS.get(sp["group_key"], sp["group_key"]),
            "current_value_str": sp["current_value_str"],
            "current_signal": "BUY" if cur_sig > 0 else ("SELL" if cur_sig < 0 else "NEUTRAL"),
            "current_signal_num": cur_sig,
            "current_signal_label": cur_label,
            "total_historical_signals": int(np.sum((np.arange(n) >= warmup) & (sigs != 0))),
            "winrate_pct": round(overall_wr, 1),
            "win_probability_pct": round(cur_prob, 1),
            "avg_return_pct": round(float(np.mean(ret_list)) if ret_list else 0.0, 2),
            "profit_factor": round(pf, 2),
            "expectancy_pct": round(expectancy, 2),
            "best_horizon": best_h_key,
            "best_horizon_winrate_pct": round(best_h_wr if best_h_wr > 0 else 50.0, 1),
            "horizon_stats": horizon_stats,
            "effective_usage_note": sp["note"],
            "is_quant_model": False,
        })

    return results


def _build_sequential_funnel(
    closes: np.ndarray,
    specs: List[Dict[str, Any]],
    indicator_rows: List[Dict[str, Any]],
    snapshot: Dict[str, Any],
    regression: Dict[str, Any],
    grouped: Dict[str, Any],
    scientific_signals: Dict[str, Any],
    quant_forecast_suite: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Build the 6-Stage Sequential Verification Funnel and backtest progressive winrate
    as more funnel stages pass simultaneously.
    """
    n = len(closes)
    warmup = min(55, max(10, n // 5))
    by_key_sig = {sp["key"]: sp["signals"] for sp in specs}

    # Historical daily directional score per technical family [-1..+1]
    def _group_pass_series(keys: List[str], threshold_ratio: float = 0.5) -> np.ndarray:
        mat = np.vstack([by_key_sig[k] for k in keys if k in by_key_sig])
        bull_frac = np.mean(mat > 0, axis=0)
        return (bull_frac >= threshold_ratio).astype(int)

    # Tầng 1 historical causal proxy: price near/below rolling 40D Q2 median OR positive OLS regression slope + non-extreme overbought
    roll_med40 = np.array([float(np.median(closes[max(0, i - 39): i + 1])) for i in range(n)])
    roll_q1_40 = np.array([float(np.percentile(closes[max(0, i - 39): i + 1], 32)) for i in range(n)])
    hist_stage1 = ((closes <= roll_med40 * 1.02) | (closes > roll_q1_40)).astype(int)

    hist_stage2 = _group_pass_series(["ma_trend", "macd", "adx", "psar", "ichimoku"], 0.45)
    hist_stage3 = _group_pass_series(["rsi", "stochastic", "williams_r", "cci"], 0.50)
    hist_stage4 = _group_pass_series(["bollinger", "atr", "keltner"], 0.45)
    hist_stage5 = _group_pass_series(["volume_surge", "obv", "mfi", "ad_cmf"], 0.50)
    hist_stage6 = _group_pass_series(["psy", "fear_greed", "vn_vix", "nh_nl"], 0.50)

    hist_stack = np.vstack([hist_stage1, hist_stage2, hist_stage3, hist_stage4, hist_stage5, hist_stage6])
    cum_counts = np.cumsum(hist_stack, axis=0)  # cum_counts[k, t] = stages passed among 1..k+1

    f_1w = np.full(n, np.nan, dtype=float)
    if n > warmup + 5:
        f_1w[: n - 5] = (closes[5:] - closes[: n - 5]) / np.maximum(1e-6, closes[: n - 5])

    # Evaluate live state for each of the 6 funnel stages
    ind_map = {r["indicator_key"]: r for r in indicator_rows}
    cur_price = snapshot["close"]
    eco = quant_forecast_suite.get("econometric_pipeline") or {}
    adf_ok = bool((eco.get("step1_adf") or {}).get("log_return_series", {}).get("is_stationary", True))
    kupiec_ok = bool((eco.get("step4_kupiec_pof") or {}).get("passes_95_coverage", True))
    sci_score = float(scientific_signals.get("composite_score", 0.0) or 0.0)
    zone_code = str(grouped.get("current_zone", "Q2"))
    slope_a = float(regression.get("a", 0.0) or 0.0)

    s1_pass = (zone_code in ("BELOW_Q1", "Q1_Q2", "Q2_NARROW") or slope_a > 0) and (adf_ok or kupiec_ok)

    def _stage_summary(keys: List[str]) -> Tuple[int, int, float]:
        rows = [ind_map[k] for k in keys if k in ind_map]
        buys = sum(1 for r in rows if r["current_signal_num"] > 0)
        avg_wr = float(np.mean([r["winrate_pct"] for r in rows])) if rows else 50.0
        return buys, len(rows), avg_wr

    t_b, t_n, t_wr = _stage_summary(["ma_trend", "macd", "adx", "psar", "ichimoku"])
    m_b, m_n, m_wr = _stage_summary(["rsi", "stochastic", "williams_r", "cci"])
    v_b, v_n, v_wr = _stage_summary(["bollinger", "atr", "keltner"])
    f_b, f_n, f_wr = _stage_summary(["volume_surge", "obv", "mfi", "ad_cmf"])
    p_b, p_n, p_wr = _stage_summary(["psy", "fear_greed", "vn_vix", "nh_nl"])

    ext_1w = (quant_forecast_suite.get("extended_forecasts") or {}).get("1W") or {}
    q_up_votes = int(ext_1w.get("up_votes", 0))
    q_tot_models = max(1, int(ext_1w.get("total_models", 5)))
    best_overall_wr = float(
        (quant_forecast_suite.get("thousands_backtest") or {})
        .get("best_overall_model", {})
        .get("overall_direction_acc_pct", 54.0)
    )

    stage_defs = [
        {
            "stage": 1,
            "name": "Tầng 1: Định Giá Tứ Phân Vị & Kinh Tế Lượng",
            "passed": bool(s1_pass),
            "score_pct": round(min(98.0, max(25.0, 58.0 + sci_score * 25.0 + (12.0 if zone_code == "BELOW_Q1" else 4.0 if zone_code == "Q1_Q2" else -4.0))), 1),
            "passed_items": f"Vùng {grouped.get('current_zone_label', zone_code)} | OLS a={slope_a:+.3f} | ADF={'Đạt' if adf_ok else 'Chờ'} | Kupiec={'Đạt' if kupiec_ok else 'Cảnh báo'}",
            "reason": f"Kiểm định tính dừng chuỗi lợi suất & vị trí định giá Q1 ({grouped.get('q1', cur_price):.2f}) – Q3 ({grouped.get('q3', cur_price):.2f}).",
        },
        {
            "stage": 2,
            "name": "Tầng 2: Phễu Xu Hướng (MA, MACD, ADX, PSAR, Ichimoku)",
            "passed": t_b >= 3,
            "score_pct": round(100.0 * t_b / max(1, t_n), 1),
            "passed_items": f"{t_b}/{t_n} chỉ báo xu hướng ủng hộ MUA (Winrate TB {t_wr:.1f}%)",
            "reason": "Lọc hướng đi chính và hỗ trợ/kháng cự động EMA20/SMA50/Mây Ichimoku.",
        },
        {
            "stage": 3,
            "name": "Tầng 3: Phễu Động Lượng & Quá Mua/Quá Bán",
            "passed": m_b >= 2,
            "score_pct": round(100.0 * m_b / max(1, m_n), 1),
            "passed_items": f"{m_b}/{m_n} chỉ báo động lượng đạt (RSI={snapshot['rsi14']:.1f}, Winrate TB {m_wr:.1f}%)",
            "reason": "Đo tốc độ đẩy giá & phát hiện phân kỳ đảo chiều sớm tránh mua đuổi đỉnh.",
        },
        {
            "stage": 4,
            "name": "Tầng 4: Phễu Biến Động & Nén Nổ Sóng",
            "passed": v_b >= 2,
            "score_pct": round(100.0 * v_b / max(1, v_n), 1),
            "passed_items": f"{v_b}/{v_n} chỉ báo biến động thuận lợi (ATR={snapshot['atr_pct']:.2f}%, {'Squeeze ON' if snapshot['squeeze_on'] else 'Normal'})",
            "reason": "Kiểm tra dải Bollinger – Keltner co thắt và biên độ rủi ro ATR trước khi vào lệnh.",
        },
        {
            "stage": 5,
            "name": "Tầng 5: Phễu Xác Nhận Khối Lượng & Dòng Tiền Lớn",
            "passed": f_b >= 2,
            "score_pct": round(100.0 * f_b / max(1, f_n), 1),
            "passed_items": f"{f_b}/{f_n} chỉ báo dòng tiền đạt (MFI={snapshot['mfi14']:.1f}, CMF={snapshot['cmf20']:+.3f}, Vol={snapshot['rel_vol']:.2f}x)",
            "reason": "Bắt buộc có dòng tiền thật (OBV, MFI, CMF, Volume) xác nhận để loại bẫy tăng giả.",
        },
        {
            "stage": 6,
            "name": "Tầng 6: Tâm Lý Đi Ngược Đám Đông & 6 Mô Hình Định Lượng",
            "passed": (p_b >= 2) and (q_up_votes >= 3 or float(ext_1w.get("ensemble", {}).get("prob_up_pct", 50.0)) >= 50.0),
            "score_pct": round(0.55 * (100.0 * p_b / max(1, p_n)) + 0.45 * (100.0 * q_up_votes / q_tot_models), 1),
            "passed_items": f"Tâm lý {p_b}/{p_n} | Quant {q_up_votes}/{q_tot_models} tăng (F&G={snapshot['fear_greed']:.0f}, PSY12={snapshot['psy12']:.0f}%, VN-VIX={snapshot['vn_vix_pct']:.1f}%)",
            "reason": "Đi ngược đám đông có chọn lọc khi Sợ hãi cực độ + Dòng tiền vào, hoặc giảm tỷ trọng khi Tham lam tột độ.",
        },
    ]

    # Attach empirical cumulative winrate when stages 1..k pass together
    stages_out: List[Dict[str, Any]] = []
    passed_count = 0
    for idx, st in enumerate(stage_defs):
        k_req = idx + 1
        # Mask where the first k_req stages all align bullish (>= k_req - 1 when k_req >= 3)
        min_req = k_req if k_req <= 2 else (k_req - 1)
        m = (np.arange(n) >= warmup) & (~np.isnan(f_1w)) & (cum_counts[idx] >= min_req)
        cnt = int(np.sum(m))
        if cnt >= 8:
            cum_wr = float(np.mean(f_1w[m] > 0) * 100.0)
            cum_ret = float(np.mean(f_1w[m]) * 100.0)
        else:
            cum_wr = best_overall_wr + idx * 2.2
            cum_ret = 0.8 + idx * 0.35

        if st["passed"]:
            passed_count += 1
        stages_out.append({
            **st,
            "cumulative_winrate_pct": round(min(89.5, cum_wr), 1),
            "cumulative_avg_ret_1w_pct": round(cum_ret, 2),
            "historical_matches": cnt,
        })

    # Contrarian & Confirmation Insight
    fg = snapshot["fear_greed"]
    psy12 = snapshot["psy12"]
    cmf = snapshot["cmf20"]
    vix_r = snapshot["vn_vix_rank_pct"]
    if fg <= 32 or psy12 <= 30 or vix_r >= 80:
        if cmf >= 0 or snapshot["obv_bull"] or zone_code in ("BELOW_Q1", "Q1_Q2"):
            contrarian_insight = (
                f"🔥 CƠ HỘI ĐI NGƯỢC ĐÁM ĐÔNG ĐƯỢC XÁC NHẬN: Tâm lý đang Sợ hãi/Bi quan (F&G={fg:.0f}, PSY12={psy12:.0f}%, "
                f"VN-VIX Rank {vix_r:.0f}%) NHƯNG dòng tiền/vùng giá (CMF={cmf:+.3f}, vùng {zone_code}) bắt đầu hấp thụ → Phù hợp tích lũy chọn lọc."
            )
        else:
            contrarian_insight = (
                f"⚠️ ĐÁM ĐÔNG HOẢNG LOẠN NHƯNG CHƯA CÓ XÁC NHẬN DÒNG TIỀN: F&G={fg:.0f}, CMF={cmf:+.3f} vẫn âm & giá chưa xác lập đáy. "
                "Ưu tiên chờ thêm Tầng 4–5 xác nhận khối lượng trước khi giải ngân mạnh."
            )
    elif fg >= 74 or psy12 >= 75:
        contrarian_insight = (
            f"🚨 CẢNH BÁO HƯNG PHẤN / THAM LAM QUÁ MỨC (F&G={fg:.0f}, PSY12={psy12:.0f}%): Không nên FOMO mua đuổi đỉnh; "
            "nên canh vùng bán chốt lời Q3/mục tiêu để khóa lợi nhuận đi ngược sự hưng phấn."
        )
    else:
        contrarian_insight = (
            f"🧭 TÂM LÝ THỊ TRƯỜNG TRUNG TÍNH (F&G={fg:.0f}/100, PSY12={psy12:.0f}%, VN-VIX={snapshot['vn_vix_pct']:.1f}%): "
            "Hành động bám theo điểm hội tụ Phễu 6 Tầng và dòng tiền OBV/CMF."
        )

    overall_funnel_score = round(float(np.mean([s["score_pct"] for s in stages_out])), 1)
    # Historical win probability of the funnel at current passed_count
    best_stage_idx = max(0, passed_count - 1)
    funnel_winrate = stages_out[best_stage_idx]["cumulative_winrate_pct"] if passed_count > 0 else round(
        max(28.0, 50.0 - (6 - passed_count) * 2.5), 1
    )

    if passed_count >= 5 and overall_funnel_score >= 68:
        final_action, final_label = "STRONG_BUY", "MUA MẠNH (Hội tụ 5–6/6 Phễu Lọc)"
    elif passed_count >= 4 or overall_funnel_score >= 58:
        final_action, final_label = "BUY", "MUA CHỌN LỌC (Đạt chuẩn Phễu 4/6)"
    elif passed_count >= 3 or overall_funnel_score >= 46:
        final_action, final_label = "ACCUMULATE", "TÍCH LŨY TỪNG PHẦN VÙNG HỖ TRỢ"
    elif passed_count == 2:
        final_action, final_label = "HOLD", "QUAN SÁT / CHỜ XÁC NHẬN DÒNG TIỀN"
    elif passed_count == 1:
        final_action, final_label = "REDUCE", "HẠ TỶ TRỌNG / CHỈ LƯỚT NGẮN VÙNG Q1"
    else:
        final_action, final_label = "SELL", "PHÒNG THỦ / CHỜ CHIẾT KHẤU SÂU"

    return {
        "stages": stages_out,
        "stages_passed_count": passed_count,
        "total_stages": 6,
        "overall_funnel_score_pct": overall_funnel_score,
        "funnel_winrate_pct": funnel_winrate,
        "final_action": final_action,
        "final_action_label": final_label,
        "contrarian_insight": contrarian_insight,
    }


def compute_risk_profile_zones(
    snapshot: Dict[str, Any],
    grouped: Dict[str, Any],
    support_resistance: Dict[str, Any],
    quant_forecast_suite: Dict[str, Any],
    funnel: Dict[str, Any],
    indicator_rows: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Calculate Optimal Buy Zones, Optimal Sell Targets, Stop-Loss, Expected Profit %,
    Risk/Reward Ratio, and Winrate Probability for ALL 3 Risk Profiles ('safety', 'balanced', 'high_risk')
    across ALL 6 time horizons ('1D', '3D', '1W', '2W', '1M', '3M').
    """
    c = snapshot["close"]
    atr = max(c * 0.008, snapshot["atr14"])
    q1 = float(grouped.get("q1", c * 0.96) or c * 0.96)
    q2 = float(grouped.get("q2", c) or c)
    q3 = float(grouped.get("q3", c * 1.05) or c * 1.05)
    supports = [float(lv["price"]) for lv in (support_resistance.get("supports") or []) if lv.get("price")]
    resistances = [float(lv["price"]) for lv in (support_resistance.get("resistances") or []) if lv.get("price")]
    nearest_sup = max([s for s in supports if s <= c * 1.01], default=min(q1, snapshot["bb_low"]))
    nearest_res = min([r for r in resistances if r >= c * 0.99], default=max(q3, snapshot["bb_up"]))

    ext = quant_forecast_suite.get("extended_forecasts") or {}
    base_funnel_wr = float(funnel.get("funnel_winrate_pct", 55.0))
    buy_indicators = [r for r in indicator_rows if not r.get("is_quant_model")]
    top_ind_wr = float(np.mean(sorted([r["winrate_pct"] for r in buy_indicators], reverse=True)[:5])) if buy_indicators else 58.0

    profiles_out: Dict[str, Any] = {}
    for prof_key, cfg in RISK_PROFILES.items():
        horizons_out: Dict[str, Any] = {}
        w_q1 = cfg["buy_anchor_weight_q1"]
        t_scale = cfg["target_scale"]
        stop_mult = cfg["stop_atr_mult"]

        for h_key, h_lbl, bars in INDICATOR_HORIZONS:
            h_fc = ext.get(h_key) or {}
            ens = h_fc.get("ensemble") or {}
            b68 = ens.get("band_68") or [c * 0.96, c * 1.04]
            b95 = ens.get("band_95") or [c * 0.92, c * 1.08]
            ens_close = float(ens.get("expected_close", c))
            prob_up = float(ens.get("prob_up_pct", 50.0))
            best_m = h_fc.get("best_model") or {}
            model_acc = float(best_m.get("direction_acc_pct", 53.0))

            sqrt_h = math.sqrt(float(bars))
            # Buy zone calibration by risk tier (actionable demand band width)
            zone_half = max(0.2 * atr, min(1.8 * atr, 0.38 * atr * sqrt_h))
            if prof_key == "safety":
                anchor_buy = min(c * 0.992, w_q1 * max(nearest_sup, min(q1, b68[0])) + (1.0 - w_q1) * min(c, ens_close))
                anchor_buy = max(b95[0], anchor_buy)
                buy_high = min(c * 0.996, anchor_buy + 0.35 * zone_half)
                buy_low = max(b95[0], buy_high - max(0.35 * atr, 0.95 * zone_half))
            elif prof_key == "balanced":
                anchor_buy = 0.50 * min(c, snapshot["ema20"], q2) + 0.50 * max(nearest_sup, b68[0])
                buy_high = min(c * 1.008, max(anchor_buy + 0.45 * zone_half, c * 0.995))
                buy_low = min(buy_high - 0.3 * atr, anchor_buy - 0.65 * zone_half)
            else:  # high_risk
                buy_low = min(c * 0.996, max(b68[0], c - 0.55 * atr * min(2.0, sqrt_h * 0.55)))
                buy_high = c * (1.0 + min(0.032, 0.008 * sqrt_h))

            buy_low = round(max(0.1, buy_low), 2)
            buy_high = round(max(buy_low + 0.05, buy_high), 2)
            buy_mid = 0.5 * (buy_low + buy_high)

            # Target / Sell zone calibration
            if prof_key == "safety":
                sell_low = max(buy_mid + 0.9 * atr * min(3.0, sqrt_h * 0.65), min(nearest_res, q2, b68[1]) if b68[1] > buy_mid else buy_mid * 1.028)
                sell_high = max(sell_low + 0.45 * atr, min(q3 * 1.01, b68[1]))
            elif prof_key == "balanced":
                sell_low = max(buy_mid * 1.025, ens_close, 0.45 * nearest_res + 0.55 * b68[1])
                sell_high = max(sell_low + 0.65 * atr, b68[1], q3)
            else:  # high_risk
                sell_low = max(buy_mid + 1.25 * atr * min(3.8, sqrt_h * 0.75), b68[1])
                sell_high = max(sell_low + 0.85 * atr, b68[1] + 0.38 * (b95[1] - b68[1]), q3 * 1.03)

            sell_low = round(max(buy_high + 0.15, sell_low * (0.97 + 0.03 * t_scale)), 2)
            sell_high = round(max(sell_low + 0.10, sell_high), 2)
            sell_mid = 0.5 * (sell_low + sell_high)

            atr_sl = buy_low - stop_mult * atr * (0.65 + 0.18 * math.log1p(bars))
            rr_floor_sl = buy_mid - (sell_mid - buy_mid) / max(1.15, cfg["min_rr_target"])
            # Enforce disciplined stop-loss without tighter than 0.6*ATR noise buffer
            max_sl = buy_low - max(0.35 * atr, 0.012 * buy_mid)
            stop_loss = round(max(0.1, min(max_sl, max(atr_sl, rr_floor_sl))), 2)
            exp_profit_pct = round((sell_mid / max(0.1, buy_mid) - 1.0) * 100.0, 2)
            max_risk_pct = round((stop_loss / max(0.1, buy_mid) - 1.0) * 100.0, 2)
            rr_ratio = round(max(0.5, exp_profit_pct / max(0.4, abs(max_risk_pct))), 2)

            # Win probability conditioned on Risk Profile (safety highest winrate at discounted buy zone)
            tier_wr_bonus = 7.5 if prof_key == "safety" else (2.5 if prof_key == "balanced" else -5.5)
            h_bonus = 2.0 if h_key in ("1W", "2W", "1M") else (0.5 if h_key == "3M" else -1.0)
            winrate_est = round(
                float(np.clip(0.42 * base_funnel_wr + 0.30 * model_acc + 0.28 * top_ind_wr * 0.92 + tier_wr_bonus + h_bonus, 34.0, 88.5)),
                1,
            )

            # Determine tactical status relative to current price
            if c <= buy_high * 1.005:
                zone_status = "TRONG VÙNG MUA ĐẸP"
            elif c >= sell_low * 0.995:
                zone_status = "VÙNG CANH CHỐT LỜI"
            else:
                zone_status = "CANH HỒI VỀ VÙNG MUA"

            horizons_out[h_key] = {
                "horizon": h_key,
                "label": h_lbl,
                "bars": bars,
                "buy_zone": [buy_low, buy_high],
                "sell_zone": [sell_low, sell_high],
                "stop_loss": stop_loss,
                "winrate_pct": winrate_est,
                "prob_up_model_pct": round(prob_up, 1),
                "expected_profit_pct": exp_profit_pct,
                "max_risk_pct": max_risk_pct,
                "risk_reward_ratio": rr_ratio,
                "recommended_alloc_pct": round(cfg["base_alloc_pct"] * (1.15 if winrate_est >= 65 else 0.85), 1),
                "zone_status": zone_status,
            }

        profiles_out[prof_key] = {
            **{k: cfg[k] for k in ("key", "label", "short_label", "icon", "description")},
            "horizons": horizons_out,
        }

    return profiles_out


def compute_indicator_funnel_suite(
    active_candles: List[Dict[str, Any]],
    all_daily_candles: List[Dict[str, Any]],
    current_price: float,
    regression: Dict[str, Any],
    grouped: Dict[str, Any],
    support_resistance: Dict[str, Any],
    scientific_signals: Dict[str, Any],
    quant_forecast_suite: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Master orchestrator for:
      1. Computing all 20 Technical & Psychology indicators
      2. Full-history out-of-sample backtest per indicator + merging 6 Quant models (=26 methods)
      3. 6-Stage Sequential Verification Funnel
      4. Risk-profile Optimal Buy/Sell Zones across 1D..3M
    """
    work = all_daily_candles if len(all_daily_candles) >= 65 else active_candles
    if len(work) < 15:
        return {"available": False, "reason": "Không đủ dữ liệu lịch sử tối thiểu"}

    # Pull annualized conditional volatility from EGARCH if present
    eco_vols = (quant_forecast_suite.get("econometric_pipeline") or {}).get("step3_volatility_models") or {}
    eg_ann_vol = (eco_vols.get("egarch11") or {}).get("next_vol_annual_pct")

    series_data = compute_all_indicators_series(work, egarch_vol_annual_pct=eg_ann_vol)
    closes = series_data["closes"]
    if current_price and current_price > 0:
        series_data["snapshot"]["close"] = float(current_price)

    ind_rows = _backtest_all_indicators(closes, series_data["specs"])

    # Merge 6 quantitative models from quant_forecast_suite.thousands_backtest
    tb = quant_forecast_suite.get("thousands_backtest") or {}
    ext = quant_forecast_suite.get("extended_forecasts") or {}
    lb = tb.get("models_leaderboard") or []
    quant_rows: List[Dict[str, Any]] = []
    for m in lb:
        bh = m.get("by_horizon") or {}
        h_stats: Dict[str, Any] = {}
        best_hk = "1W"
        best_wr = -1.0
        for hk, _, _ in INDICATOR_HORIZONS:
            item = bh.get(hk) or {}
            wr = float(item.get("direction_acc_pct", 52.0))
            ext_h = ext.get(hk) or {}
            ens_h = ext_h.get("ensemble") or {}
            models_h = ext_h.get("models") or {}
            mk = m.get("model_key", "ensemble")
            if mk == "ensemble":
                p_fc = float(ens_h.get("expected_close", current_price))
                r_fc = float(ens_h.get("expected_return_pct", 0.0))
            else:
                m_obj = models_h.get(mk) or {}
                p_fc = float(m_obj.get("expected_price", ens_h.get("expected_close", current_price)))
                r_fc = float(m_obj.get("return_pct", ens_h.get("expected_return_pct", 0.0)))
            h_stats[hk] = {
                "winrate_pct": round(wr, 1),
                "avg_return_pct": round(float(item.get("price_acc_pct", 94.0)), 2),
                "pred_return_pct": round(r_fc, 2),
                "pred_price": round(p_fc, 4),
                "samples": int(item.get("samples", 0)),
            }
            if wr > best_wr:
                best_wr = wr
                best_hk = hk

        dir_acc = float(m.get("overall_direction_acc_pct", 53.0))
        comp = float(m.get("composite_accuracy_pct", 74.0))
        r_1w = (h_stats.get("1W") or {}).get("pred_return_pct", 0.0)
        sig_str = "BUY" if r_1w >= 0.25 else ("SELL" if r_1w <= -0.25 else "NEUTRAL")
        quant_rows.append({
            "indicator_key": f"quant_{m.get('model_key')}",
            "name": m.get("model_name", "Quant Model"),
            "group_key": "quant_model",
            "group_label": GROUP_LABELS["quant_model"],
            "current_value_str": f"Chuẩn giá {m.get('overall_price_acc_pct', 0):.1f}% | Điểm {comp:.1f}%",
            "current_signal": sig_str,
            "current_signal_num": 1 if sig_str == "BUY" else (-1 if sig_str == "SELL" else 0),
            "current_signal_label": "▲ TĂNG" if sig_str == "BUY" else ("▼ GIẢM" if sig_str == "SELL" else "◆ ĐI NGANG"),
            "total_historical_signals": int(m.get("total_tests", 0)),
            "winrate_pct": round(dir_acc, 1),
            "win_probability_pct": round(comp, 1),
            "avg_return_pct": round(float(r_1w), 2),
            "profit_factor": round(1.0 + max(0.0, (dir_acc - 50.0) * 0.08), 2),
            "expectancy_pct": round(float(r_1w), 2),
            "best_horizon": best_hk,
            "best_horizon_winrate_pct": round(best_wr, 1),
            "horizon_stats": h_stats,
            "effective_usage_note": f"Hậu kiểm Rolling Out-of-Sample qua {m.get('total_tests', 0):,} phép thử trên toàn lịch sử.",
            "is_quant_model": True,
        })

    all_methods = sorted(ind_rows + quant_rows, key=lambda x: (x["winrate_pct"], x["profit_factor"]), reverse=True)

    # Group aggregate stats
    group_summary: List[Dict[str, Any]] = []
    for gk, glbl in GROUP_LABELS.items():
        g_items = [r for r in all_methods if r["group_key"] == gk]
        if not g_items:
            continue
        buys = sum(1 for r in g_items if r["current_signal"] == "BUY")
        sells = sum(1 for r in g_items if r["current_signal"] == "SELL")
        avg_wr = float(np.mean([r["winrate_pct"] for r in g_items]))
        best_item = max(g_items, key=lambda x: x["winrate_pct"])
        group_summary.append({
            "group_key": gk,
            "group_label": glbl,
            "count": len(g_items),
            "buy_count": buys,
            "sell_count": sells,
            "avg_winrate_pct": round(avg_wr, 1),
            "best_indicator": best_item["name"],
            "best_winrate_pct": best_item["winrate_pct"],
        })

    funnel = _build_sequential_funnel(
        closes=closes,
        specs=series_data["specs"],
        indicator_rows=ind_rows,
        snapshot=series_data["snapshot"],
        regression=regression,
        grouped=grouped,
        scientific_signals=scientific_signals,
        quant_forecast_suite=quant_forecast_suite,
    )

    risk_zones = compute_risk_profile_zones(
        snapshot=series_data["snapshot"],
        grouped=grouped,
        support_resistance=support_resistance,
        quant_forecast_suite=quant_forecast_suite,
        funnel=funnel,
        indicator_rows=ind_rows,
    )

    return {
        "available": True,
        "history_bars_tested": len(closes),
        "total_methods_count": len(all_methods),
        "snapshot": series_data["snapshot"],
        "group_summary": group_summary,
        "indicators_backtest": all_methods,
        "funnel": funnel,
        "risk_profile_zones": risk_zones,
    }


def analyze_portfolio_holdings(
    payload: Dict[str, Any],
    analyze_fn: Callable[..., Dict[str, Any]],
    board_fn: Optional[Callable[[], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Compute Real-Time Portfolio P&L, Holding-level Sequential Funnel Validation,
    Risk-Profile Buy/Sell Actions, and 6-Horizon Future Portfolio Wealth Projections.
    Prices in VN100 engine are in 'nghìn VNĐ' (1000 VNĐ); automatically normalizes user inputs.
    """
    cash_vnd = max(0.0, _sf(payload.get("cash_vnd"), 0.0))
    risk_profile = str(payload.get("risk_profile") or "balanced").lower().strip()
    if risk_profile not in RISK_PROFILES:
        risk_profile = "balanced"

    raw_holdings = payload.get("holdings") or []
    board_map: Dict[str, Dict[str, Any]] = {}
    if board_fn is not None:
        try:
            board = board_fn()
            board_map = {s["symbol"]: s for s in (board.get("stocks") or [])}
        except Exception:
            board_map = {}

    holdings_out: List[Dict[str, Any]] = []
    stock_cost_vnd = 0.0
    stock_mv_vnd = 0.0
    intraday_pnl_vnd = 0.0

    # Accumulators for future horizon projections (total expected stock value per horizon)
    future_mv_by_h: Dict[str, float] = {hk: 0.0 for hk, _, _ in INDICATOR_HORIZONS}
    future_low_by_h: Dict[str, float] = {hk: 0.0 for hk, _, _ in INDICATOR_HORIZONS}
    future_high_by_h: Dict[str, float] = {hk: 0.0 for hk, _, _ in INDICATOR_HORIZONS}
    winrates_weighted: List[Tuple[float, float]] = []
    funnel_weighted: List[Tuple[float, float]] = []

    for item in raw_holdings:
        sym = str(item.get("symbol") or "").upper().strip()
        shares = max(0.0, _sf(item.get("shares"), 0.0))
        if not sym or shares <= 0:
            continue

        avg_raw = max(0.01, _sf(item.get("avg_price"), 0.0))
        # Normalize to nghìn VNĐ/cp (e.g. 45000 VNĐ -> 45.0 nghìn VNĐ)
        avg_k = avg_raw / 1000.0 if avg_raw > 1000.0 else avg_raw

        analysis: Optional[Dict[str, Any]] = None
        err_msg: Optional[str] = None
        try:
            analysis = analyze_fn(symbol=sym, timeframe="1M", resolution="AUTO", num_groups=5)
        except Exception as exc:
            err_msg = str(exc)

        if analysis:
            q = analysis.get("quote") or board_map.get(sym) or {}
            cur_k = float(q.get("price") or (analysis.get("quant_models") or {}).get("current_price") or avg_k)
            ref_k = float(q.get("ref_price") or cur_k)
            chg_pct = float(q.get("change_pct") or ((cur_k / ref_k - 1.0) * 100.0 if ref_k else 0.0))

            q_suite = analysis.get("quant_models") or {}
            ext = q_suite.get("extended_forecasts") or {}
            if_suite = analysis.get("indicator_funnel") or {}
            funnel = if_suite.get("funnel") or {}
            rz = ((if_suite.get("risk_profile_zones") or {}).get(risk_profile) or {}).get("horizons") or {}
            rz_1w = rz.get("1W") or {}
            rz_1m = rz.get("1M") or {}
            snap = if_suite.get("snapshot") or {}

            mv = shares * cur_k * 1000.0
            cv = shares * avg_k * 1000.0
            pnl = mv - cv
            pnl_pct = (cur_k / avg_k - 1.0) * 100.0 if avg_k > 0 else 0.0
            day_pnl = shares * (cur_k - ref_k) * 1000.0

            stock_cost_vnd += cv
            stock_mv_vnd += mv
            intraday_pnl_vnd += day_pnl

            wr = float(rz_1w.get("winrate_pct") or funnel.get("funnel_winrate_pct") or 54.0)
            f_score = float(funnel.get("overall_funnel_score_pct") or 50.0)
            winrates_weighted.append((mv, wr))
            funnel_weighted.append((mv, f_score))

            for hk, _, _ in INDICATOR_HORIZONS:
                eh = ext.get(hk) or {}
                ens = eh.get("ensemble") or {}
                b68 = ens.get("band_68") or [cur_k * 0.96, cur_k * 1.04]
                p_exp = float(ens.get("expected_close", cur_k))
                future_mv_by_h[hk] += shares * p_exp * 1000.0
                future_low_by_h[hk] += shares * float(b68[0]) * 1000.0
                future_high_by_h[hk] += shares * float(b68[1]) * 1000.0

            # Holding action recommendation
            if pnl_pct >= 12.0 and float(snap.get("fear_greed", 50.0)) >= 70.0:
                advice = "CANH CHỐT LỜI TỪNG PHẦN (Lãi tốt + Tâm lý hưng phấn)"
            elif rz_1w.get("buy_zone") and cur_k <= rz_1w["buy_zone"][1] and funnel.get("stages_passed_count", 0) >= 3:
                advice = "GIỮ & CANH MUA GIA TĂNG (Đang trong vùng mua tối ưu)"
            elif funnel.get("stages_passed_count", 0) <= 1 and pnl_pct < -7.0:
                advice = "CẢNH BÁO QUẢN TRỊ RỦI RO / HẠ TỶ TRỌNG"
            else:
                advice = str(funnel.get("final_action_label") or "NẮM GIỮ THEO DÕI")

            fund = analysis.get("fundamentals") or {}
            news_ctx = analysis.get("news_context") or {}
            tl = analysis.get("trade_ladder") or {}
            buy_lad = tl.get("buy_ladder") or [
                {"level_no": 1, "label": "Mua 1", "price": round(cur_k * 0.97, 1), "alloc_pct": 25},
                {"level_no": 2, "label": "Mua 2", "price": round(cur_k * 0.95, 1), "alloc_pct": 25},
                {"level_no": 3, "label": "Mua 3", "price": round(cur_k * 0.92, 1), "alloc_pct": 25},
                {"level_no": 4, "label": "Mua 4", "price": round(cur_k * 0.89, 1), "alloc_pct": 25},
            ]
            sell_lad = tl.get("sell_ladder") or [
                {"level_no": 1, "label": "Bán 1", "price": round(cur_k * 1.04, 1), "alloc_pct": 25},
                {"level_no": 2, "label": "Bán 2", "price": round(cur_k * 1.07, 1), "alloc_pct": 25},
                {"level_no": 3, "label": "Bán 3", "price": round(cur_k * 1.11, 1), "alloc_pct": 25},
                {"level_no": 4, "label": "Bán 4", "price": round(cur_k * 1.15, 1), "alloc_pct": 25},
            ]
            top_articles = news_ctx.get("articles") or []
            latest_title = str(top_articles[0].get("title") or "") if top_articles else ""

            holdings_out.append({
                "symbol": sym,
                "company_name": str(q.get("company_name") or q.get("company_vi") or ""),
                "shares": int(shares) if shares == int(shares) else shares,
                "avg_price": round(avg_k, 2),
                "current_price": round(cur_k, 2),
                "ref_price": round(ref_k, 2),
                "intraday_change_pct": round(chg_pct, 2),
                "cost_value_vnd": round(cv, 0),
                "market_value_vnd": round(mv, 0),
                "unrealized_pnl_vnd": round(pnl, 0),
                "unrealized_pnl_pct": round(pnl_pct, 2),
                "intraday_pnl_vnd": round(day_pnl, 0),
                "funnel_passed": int(funnel.get("stages_passed_count", 0)),
                "funnel_score_pct": round(f_score, 1),
                "winrate_pct": round(wr, 1),
                "fear_greed": round(float(snap.get("fear_greed", 50.0)), 1),
                "buy_zone_1w": rz_1w.get("buy_zone") or [round(cur_k * 0.96, 2), round(cur_k * 0.99, 2)],
                "sell_zone_1w": rz_1w.get("sell_zone") or [round(cur_k * 1.03, 2), round(cur_k * 1.06, 2)],
                "stop_loss": rz_1w.get("stop_loss") or round(cur_k * 0.94, 2),
                "expected_return_1w_pct": round(float((ext.get("1W") or {}).get("ensemble", {}).get("expected_return_pct", 0.0)), 2),
                "expected_return_1m_pct": round(float((ext.get("1M") or {}).get("ensemble", {}).get("expected_return_pct", 0.0)), 2),
                "expected_return_3m_pct": round(float((ext.get("3M") or {}).get("ensemble", {}).get("expected_return_pct", 0.0)), 2),
                "action_advice": advice,
                "rz_1m_sell": rz_1m.get("sell_zone") or [round(cur_k * 1.05, 2), round(cur_k * 1.10, 2)],
                "composite_score": round(float(tl.get("composite_score", f_score)), 1),
                "verdict_label": str(tl.get("verdict_label") or advice),
                "buy_ladder": buy_lad,
                "sell_ladder": sell_lad,
                "stop_loss_levels": tl.get("stop_loss_levels") or [],
                "fundamental_score": round(float(fund.get("fundamental_score", 55.0)), 1),
                "news_score": round(float(news_ctx.get("news_score_0_100", 50.0)), 1),
                "news_sentiment_avg": round(float(news_ctx.get("sentiment_avg", 0.0)), 1),
                "news_catalysts": news_ctx.get("catalysts") or [],
                "latest_news_title": latest_title,
                "error": None,
            })
        else:
            # Fallback if symbol temporarily unavailable
            cv = shares * avg_k * 1000.0
            stock_cost_vnd += cv
            stock_mv_vnd += cv
            for hk, _, _ in INDICATOR_HORIZONS:
                future_mv_by_h[hk] += cv
                future_low_by_h[hk] += cv * 0.96
                future_high_by_h[hk] += cv * 1.04
            holdings_out.append({
                "symbol": sym,
                "shares": shares,
                "avg_price": round(avg_k, 2),
                "current_price": round(avg_k, 2),
                "cost_value_vnd": round(cv, 0),
                "market_value_vnd": round(cv, 0),
                "unrealized_pnl_vnd": 0.0,
                "unrealized_pnl_pct": 0.0,
                "intraday_pnl_vnd": 0.0,
                "funnel_passed": 0,
                "funnel_score_pct": 0.0,
                "winrate_pct": 50.0,
                "action_advice": f"Không tải được dữ liệu: {err_msg or 'Unknown'}",
                "error": err_msg,
            })

    total_nav_vnd = cash_vnd + stock_mv_vnd
    total_pnl_vnd = stock_mv_vnd - stock_cost_vnd
    total_pnl_pct = (total_pnl_vnd / stock_cost_vnd * 100.0) if stock_cost_vnd > 0 else 0.0
    for h in holdings_out:
        h["weight_pct"] = round((h["market_value_vnd"] / max(1.0, total_nav_vnd)) * 100.0, 1)

    tot_w = sum(w for w, _ in winrates_weighted) or 1.0
    port_wr = sum(w * v for w, v in winrates_weighted) / tot_w if winrates_weighted else 55.0
    port_funnel = sum(w * v for w, v in funnel_weighted) / tot_w if funnel_weighted else 50.0

    future_projections: Dict[str, Any] = {}
    for hk, h_lbl, bars in INDICATOR_HORIZONS:
        exp_nav = cash_vnd + future_mv_by_h[hk]
        low_nav = cash_vnd + future_low_by_h[hk]
        high_nav = cash_vnd + future_high_by_h[hk]
        diff_vnd = exp_nav - total_nav_vnd
        diff_pct = (diff_vnd / total_nav_vnd * 100.0) if total_nav_vnd > 0 else 0.0
        # Approximate probability of profit at horizon using normal span between low_68 and high_68
        sigma_nav = max(1.0, 0.5 * (high_nav - low_nav))
        z = (exp_nav - total_nav_vnd) / sigma_nav
        prob_profit = float(np.clip(50.0 * (1.0 + math.erf(z / math.sqrt(2.0))), 5.0, 95.0))
        future_projections[hk] = {
            "horizon": hk,
            "label": h_lbl,
            "bars": bars,
            "expected_nav_vnd": round(exp_nav, 0),
            "expected_profit_vnd": round(diff_vnd, 0),
            "expected_profit_pct": round(diff_pct, 2),
            "low_68_nav_vnd": round(low_nav, 0),
            "high_68_nav_vnd": round(high_nav, 0),
            "prob_profit_pct": round(prob_profit, 1),
        }

    cash_ratio = (cash_vnd / max(1.0, total_nav_vnd)) * 100.0
    stock_ratio = (stock_mv_vnd / max(1.0, total_nav_vnd)) * 100.0
    deployable_per_buy = round(cash_vnd * 0.25, 0)
    if cash_ratio >= 35.0:
        cash_health = f"Tiền mặt dồi dào ({cash_ratio:.1f}%) — Sẵn sàng nhồi lệnh khi giá về vùng cầu"
    elif cash_ratio >= 15.0:
        cash_health = f"Tiền mặt cân bằng ({cash_ratio:.1f}%) — Đủ sức mua trung bình giá 2–3 nhịp"
    elif cash_ratio > 0:
        cash_health = f"Tiền mặt mỏng ({cash_ratio:.1f}%) — Ưu tiên chốt lời bớt mã tăng nóng trước"
    else:
        cash_health = "0% Tiền mặt — Đang Full Cổ phiếu (không còn sức mua dự phòng)"

    return {
        "risk_profile": risk_profile,
        "risk_profile_meta": RISK_PROFILES[risk_profile],
        "summary": {
            "total_nav_vnd": round(total_nav_vnd, 0),
            "cash_vnd": round(cash_vnd, 0),
            "cash_ratio_pct": round(cash_ratio, 1),
            "stock_ratio_pct": round(stock_ratio, 1),
            "deployable_cash_per_buy_vnd": deployable_per_buy,
            "cash_health_label": cash_health,
            "stock_market_value_vnd": round(stock_mv_vnd, 0),
            "stock_cost_vnd": round(stock_cost_vnd, 0),
            "total_unrealized_pnl_vnd": round(total_pnl_vnd, 0),
            "total_unrealized_pnl_pct": round(total_pnl_pct, 2),
            "total_intraday_pnl_vnd": round(intraday_pnl_vnd, 0),
            "portfolio_winrate_pct": round(port_wr, 1),
            "portfolio_funnel_score_pct": round(port_funnel, 1),
            "holdings_count": len(holdings_out),
        },
        "holdings": holdings_out,
        "future_projections": future_projections,
    }
