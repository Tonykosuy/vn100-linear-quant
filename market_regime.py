"""
VN100 & VN-Index Market Regime, Early Crash Warning (8 Institutional Theories),
Early Rally / Breakout Detection (7 Theories), and 5-Year Historical Calibration.

Zero heavy dependencies: uses strictly Python stdlib + NumPy + SciPy.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime
import json
import math
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
import urllib.parse
import urllib.request

import numpy as np

VN_TZ = datetime.timezone(datetime.timedelta(hours=7))

SSI_CHART_URL = "https://iboard-api.ssi.com.vn/statistics/charts/history"
ENTRADE_INDEX_URL = "https://services.entrade.com.vn/chart-api/v2/ohlcs/index"

SSI_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
    "Origin": "https://iboard.ssi.com.vn",
    "Referer": "https://iboard.ssi.com.vn/",
}

STD_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, */*",
}

HIGH_BETA_LEADERS = {"SSI", "VND", "VCI", "HCM", "VIX", "DIG", "NVL", "DXG", "PDR"}

GLOBAL_MACRO_TICKERS: List[Tuple[str, str, str]] = [
    ("^VIX", "CBOE VIX", "Chỉ số Sợ hãi"),
    ("^GSPC", "S&P 500", "Chứng khoán Mỹ"),
    ("DX-Y.NYB", "DXY", "Chỉ số USD"),
    ("^TNX", "US 10Y", "Lợi suất TP Mỹ 10Y"),
    ("GC=F", "Gold", "Vàng Thế giới"),
    ("BZ=F", "Brent", "Dầu Brent"),
]


def _sf(v: Any, default: float = 0.0) -> float:
    try:
        if v is None or isinstance(v, bool):
            return default
        f = float(v)
        return f if math.isfinite(f) else default
    except Exception:
        return default


def _ema(arr: np.ndarray, span: int) -> np.ndarray:
    n = len(arr)
    if n == 0:
        return arr.copy()
    out = np.empty(n, dtype=float)
    alpha = 2.0 / (max(1, span) + 1.0)
    out[0] = float(arr[0])
    for i in range(1, n):
        out[i] = alpha * float(arr[i]) + (1.0 - alpha) * out[i - 1]
    return out


def _sma(arr: np.ndarray, window: int) -> np.ndarray:
    n = len(arr)
    out = np.empty(n, dtype=float)
    w = max(1, int(window))
    csum = np.cumsum(np.insert(arr.astype(float), 0, 0.0))
    for i in range(n):
        lo = max(0, i - w + 1)
        out[i] = (csum[i + 1] - csum[lo]) / (i - lo + 1)
    return out


def _rsi(closes: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(closes)
    if n < 2:
        return np.full(n, 50.0)
    diff = np.diff(closes, prepend=closes[0])
    gain = np.where(diff > 0, diff, 0.0)
    loss = np.where(diff < 0, -diff, 0.0)
    avg_g = _ema(gain, period)
    avg_l = np.maximum(_ema(loss, period), 1e-9)
    return 100.0 - 100.0 / (1.0 + avg_g / avg_l)


def _level_from_score(score: float) -> str:
    if score >= 75.0:
        return "CRITICAL"
    if score >= 55.0:
        return "HIGH"
    if score >= 35.0:
        return "MEDIUM"
    return "LOW"


def _parse_ohlcv(payload: Dict[str, Any], is_ssi: bool) -> List[Dict[str, Any]]:
    d = payload.get("data", {}) if is_ssi else payload
    if not isinstance(d, dict):
        return []
    t_arr = d.get("t") or []
    o_arr = d.get("o") or []
    h_arr = d.get("h") or []
    l_arr = d.get("l") or []
    c_arr = d.get("c") or []
    v_arr = d.get("v") or []
    n = min(len(t_arr), len(o_arr), len(h_arr), len(l_arr), len(c_arr))
    seen = set()
    bars: List[Dict[str, Any]] = []
    for i in range(n):
        ts = int(t_arr[i])
        if ts in seen:
            continue
        c_val = _sf(c_arr[i], 0.0)
        if c_val <= 0:
            continue
        seen.add(ts)
        o_val = _sf(o_arr[i], c_val) or c_val
        h_val = max(_sf(h_arr[i], max(o_val, c_val)), o_val, c_val)
        l_val = min(_sf(l_arr[i], min(o_val, c_val)) or min(o_val, c_val), o_val, c_val)
        v_val = _sf(v_arr[i], 0.0) if i < len(v_arr) else 0.0
        dt = datetime.datetime.fromtimestamp(ts, VN_TZ)
        bars.append({
            "t": ts,
            "date": dt.strftime("%Y-%m-%d"),
            "o": round(o_val, 4),
            "h": round(h_val, 4),
            "l": round(l_val, 4),
            "c": round(c_val, 4),
            "v": v_val,
        })
    bars.sort(key=lambda b: b["t"])
    return bars


# ---------------------------------------------------------------------------
# 1. MARKET DATA FETCHERS (VN-INDEX + GLOBAL MACRO)
# ---------------------------------------------------------------------------
def fetch_index_candles(symbol: str = "VNINDEX", years: int = 5) -> Dict[str, Any]:
    """Fetch daily OHLCV candles for VNINDEX / VN30 via SSI primary & Entrade fallback."""
    sym = str(symbol or "VNINDEX").upper().strip()
    now_ts = int(time.time()) + 3600
    from_ts = now_ts - max(1, int(years)) * 365 * 86400

    ssi_q = urllib.parse.urlencode({"resolution": "1D", "symbol": sym, "from": from_ts, "to": now_ts})
    ssi_url = f"{SSI_CHART_URL}?{ssi_q}"
    ent_q = urllib.parse.urlencode({"from": from_ts, "to": now_ts, "symbol": sym, "resolution": "1D"})
    ent_url = f"{ENTRADE_INDEX_URL}?{ent_q}"

    candles: List[Dict[str, Any]] = []
    source = ""
    err = ""

    for label, url, hdrs, is_ssi in (
        ("SSI iBoard Index API", ssi_url, SSI_HEADERS, True),
        ("DNSE / Entrade Index API", ent_url, STD_HEADERS, False),
    ):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=9.0) as resp:
                payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
            parsed = _parse_ohlcv(payload, is_ssi=is_ssi)
            if len(parsed) >= 30:
                candles = parsed
                source = label
                break
        except Exception as exc:
            err = str(exc)[:120]

    return {
        "ok": len(candles) > 0,
        "symbol": sym,
        "source": source or "Unavailable",
        "count": len(candles),
        "candles": candles,
        "error": "" if candles else (err or "Empty index candles"),
    }


def _fetch_one_yahoo_macro(sym: str, code: str, label_vi: str) -> Dict[str, Any]:
    u = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?range=3mo&interval=1d"
    try:
        req = urllib.request.Request(u, headers=STD_HEADERS)
        with urllib.request.urlopen(req, timeout=7.0) as resp:
            raw = json.loads(resp.read().decode("utf-8", errors="ignore"))
        res = (raw.get("chart") or {}).get("result") or []
        if not res:
            raise ValueError("Empty Yahoo chart")
        r0 = res[0]
        meta = r0.get("meta") or {}
        closes_raw = ((r0.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
        closes = [float(x) for x in closes_raw if x is not None and math.isfinite(float(x)) and float(x) > 0]
        price = _sf(meta.get("regularMarketPrice"), closes[-1] if closes else 0.0)
        if closes and abs(price - closes[-1]) / max(1e-6, closes[-1]) > 0.0005:
            closes.append(price)
        prev = closes[-2] if len(closes) >= 2 else _sf(meta.get("chartPreviousClose"), price)
        c5 = closes[-6] if len(closes) >= 6 else prev
        c20 = closes[-21] if len(closes) >= 21 else closes[0] if closes else price
        ma50 = float(np.mean(closes[-50:])) if closes else price

        chg_1d = round(((price / prev) - 1.0) * 100.0, 2) if prev > 0 else 0.0
        chg_5d = round(((price / c5) - 1.0) * 100.0, 2) if c5 > 0 else 0.0
        chg_20d = round(((price / c20) - 1.0) * 100.0, 2) if c20 > 0 else 0.0
        return {
            "ok": True,
            "symbol": sym,
            "code": code,
            "label_vi": label_vi,
            "price": round(price, 2),
            "prev_close": round(prev, 2),
            "change_1d_pct": chg_1d,
            "change_5d_pct": chg_5d,
            "change_20d_pct": chg_20d,
            "above_ma50": bool(price >= ma50),
        }
    except Exception as exc:
        return {
            "ok": False,
            "symbol": sym,
            "code": code,
            "label_vi": label_vi,
            "price": None,
            "change_1d_pct": 0.0,
            "change_5d_pct": 0.0,
            "change_20d_pct": 0.0,
            "above_ma50": None,
            "error": str(exc)[:80],
        }


def fetch_global_macro_snapshot() -> Dict[str, Any]:
    """Concurrently fetch global macro stress gauges (VIX, S&P500, DXY, US10Y, Gold, Brent)."""
    items: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=len(GLOBAL_MACRO_TICKERS)) as ex:
        futs = {
            ex.submit(_fetch_one_yahoo_macro, sym, code, lbl): code
            for sym, code, lbl in GLOBAL_MACRO_TICKERS
        }
        for fut in as_completed(futs):
            code = futs[fut]
            try:
                items[code] = fut.result()
            except Exception as exc:
                items[code] = {"ok": False, "code": code, "error": str(exc)[:80]}

    ordered = [items[code] for _, code, _ in GLOBAL_MACRO_TICKERS if code in items]
    return {
        "fetched_at": datetime.datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S"),
        "by_code": items,
        "assets": ordered,
        "ok_count": sum(1 for x in ordered if x.get("ok")),
    }


# ---------------------------------------------------------------------------
# 2. CROSS-SECTIONAL VN100 MATRIX BUILDER
# ---------------------------------------------------------------------------
def build_vn100_return_matrix(
    vn100_candles_map: Dict[str, List[Dict[str, Any]]],
    max_days: int = 250,
) -> Dict[str, Any]:
    """Align VN100 daily closes & volumes into (T, N) price/return matrices."""
    if not vn100_candles_map:
        return {"ok": False, "dates": [], "symbols": [], "prices": np.zeros((0, 0)), "returns": np.zeros((0, 0))}

    date_counts: Dict[str, int] = {}
    sym_maps: Dict[str, Dict[str, Tuple[float, float]]] = {}
    for sym, bars in vn100_candles_map.items():
        if len(bars) < 30:
            continue
        m: Dict[str, Tuple[float, float]] = {}
        for b in bars:
            d = str(b.get("date") or "")
            c = _sf(b.get("c"), 0.0)
            v = _sf(b.get("v"), 0.0)
            if d and c > 0:
                m[d] = (c, v)
                date_counts[d] = date_counts.get(d, 0) + 1
        if m:
            sym_maps[sym] = m

    if not sym_maps or not date_counts:
        return {"ok": False, "dates": [], "symbols": [], "prices": np.zeros((0, 0)), "returns": np.zeros((0, 0))}

    min_cov = max(5, int(round(0.45 * len(sym_maps))))
    dates = sorted(d for d, cnt in date_counts.items() if cnt >= min_cov)[-max_days:]
    if len(dates) < 25:
        dates = sorted(date_counts.keys())[-max_days:]

    T = len(dates)
    kept_syms: List[str] = []
    cols_p: List[np.ndarray] = []
    cols_v: List[np.ndarray] = []

    for sym in sorted(sym_maps.keys()):
        m = sym_maps[sym]
        valid = sum(1 for d in dates if d in m)
        if valid < int(0.80 * T):
            continue
        p_col = np.full(T, np.nan, dtype=float)
        v_col = np.zeros(T, dtype=float)
        for idx, d in enumerate(dates):
            if d in m:
                p_col[idx], v_col[idx] = m[d]
        # Forward-fill then backward-fill leading gaps
        last_v = np.nan
        for idx in range(T):
            if math.isfinite(p_col[idx]):
                last_v = p_col[idx]
            elif math.isfinite(last_v):
                p_col[idx] = last_v
        first_valid = next((x for x in p_col if math.isfinite(x)), None)
        if first_valid is None:
            continue
        for idx in range(T):
            if not math.isfinite(p_col[idx]):
                p_col[idx] = first_valid
            else:
                break
        kept_syms.append(sym)
        cols_p.append(p_col)
        cols_v.append(v_col)

    if len(kept_syms) < 5 or T < 25:
        return {"ok": False, "dates": dates, "symbols": kept_syms, "prices": np.zeros((0, 0)), "returns": np.zeros((0, 0))}

    P = np.column_stack(cols_p)
    V = np.column_stack(cols_v)
    R = np.log(np.maximum(P[1:], 1e-6) / np.maximum(P[:-1], 1e-6))
    return {
        "ok": True,
        "dates": dates,
        "symbols": kept_syms,
        "prices": P,
        "volumes": V,
        "returns": R,
    }


# ---------------------------------------------------------------------------
# 3. 8 QUANTITATIVE MARKET CRASH EARLY-WARNING SIGNALS
# ---------------------------------------------------------------------------
def _compute_distribution_days(closes: np.ndarray, vols: np.ndarray, lookback: int = 25) -> Tuple[int, int, float]:
    """William O'Neil Distribution & Stalling Days over trailing 25 sessions."""
    n = len(closes)
    if n < 10:
        return 0, 0, 15.0
    start = max(1, n - lookback)
    dist_days = 0
    stall_days = 0
    high_20 = float(np.max(closes[max(0, n - 20):]))

    for i in range(start, n):
        ret = (closes[i] / max(1e-6, closes[i - 1])) - 1.0
        vol_up = vols[i] > vols[i - 1]
        # Expire old distribution day if index rallied >= +5% above that close afterward
        max_after = float(np.max(closes[i + 1:])) if i + 1 < n else closes[i]
        expired = max_after >= closes[i] * 1.05
        if expired:
            continue
        if ret <= -0.002 and vol_up:
            dist_days += 1
        elif 0.0 <= ret < 0.0025 and vols[i] >= vols[i - 1] * 1.15 and closes[i] >= high_20 * 0.96:
            stall_days += 1

    eff = dist_days + 0.5 * stall_days
    if eff >= 6.0:
        score = 96.0
    elif eff >= 5.0:
        score = 86.0
    elif eff >= 4.0:
        score = 72.0
    elif eff >= 3.0:
        score = 52.0
    elif eff >= 2.0:
        score = 32.0
    else:
        score = 12.0 + eff * 10.0
    return dist_days, stall_days, round(min(100.0, score), 1)


def compute_crash_early_warning(
    vni_candles: List[Dict[str, Any]],
    board_stocks: List[Dict[str, Any]],
    matrix_data: Dict[str, Any],
    global_macro: Dict[str, Any],
) -> Dict[str, Any]:
    """Evaluate 8 institutional quantitative early crash-warning signals."""
    vni_c = np.array([_sf(b.get("c"), 0.0) for b in vni_candles if _sf(b.get("c"), 0.0) > 0], dtype=float)
    vni_h = np.array([_sf(b.get("h"), _sf(b.get("c"), 0.0)) for b in vni_candles if _sf(b.get("c"), 0.0) > 0], dtype=float)
    vni_l = np.array([_sf(b.get("l"), _sf(b.get("c"), 0.0)) for b in vni_candles if _sf(b.get("c"), 0.0) > 0], dtype=float)
    vni_v = np.array([max(1.0, _sf(b.get("v"), 1.0)) for b in vni_candles if _sf(b.get("c"), 0.0) > 0], dtype=float)

    n_vni = len(vni_c)
    if n_vni < 25:
        return {
            "crash_risk_score": 35.0,
            "regime_code": "CAUTION",
            "regime_label_vi": "THIẾU DỮ LIỆU VN-INDEX — THẬN TRỌNG",
            "equity_guidance_vi": "Giữ tỷ trọng cổ phiếu cân bằng 50–60% cho đến khi đủ dữ liệu.",
            "signals": [],
            "high_alert_count": 0,
            "vni_close": round(float(vni_c[-1]), 2) if n_vni else 0.0,
        }

    vni_ret = np.diff(np.log(np.maximum(vni_c, 1e-6)), prepend=0.0)
    vni_sma50 = _sma(vni_c, 50)
    vni_sma200 = _sma(vni_c, min(200, n_vni))
    vni_ema20 = _ema(vni_c, 20)
    vni_rsi14 = _rsi(vni_c, 14)

    signals: List[Dict[str, Any]] = []

    # C1 (15%): O'Neil Distribution Days
    dist_cnt, stall_cnt, s_c1 = _compute_distribution_days(vni_c, vni_v, lookback=25)
    signals.append({
        "id": "C1",
        "name": "Phiên Phân Phối Tổ Chức",
        "theory": "William O'Neil Distribution Days (25 phiên)",
        "score_0_100": s_c1,
        "weight_pct": 15,
        "level": _level_from_score(s_c1),
        "metric": f"{dist_cnt} phân phối + {stall_cnt} stalling / 25 phiên",
        "explanation": (
            "Cảnh báo tổ chức xả hàng ẩn dưới thanh khoản lớn (>=4 phiên rất nguy hiểm)."
            if dist_cnt >= 4 else
            "Lượng phiên phân phối trong 25 ngày vẫn ở ngưỡng kiểm soát."
        ),
    })

    # C2 (15%): Market Breadth Deterioration & Hindenburg Omen Proxy
    pct_above_50 = 50.0
    pct_above_200 = 50.0
    peak_above_50_20d = 50.0
    mcclellan = 0.0
    hindenburg = False
    divergence = False
    if matrix_data.get("ok") and matrix_data["prices"].shape[0] >= 55:
        P = matrix_data["prices"]
        T, N = P.shape
        sma50_mat = np.column_stack([_sma(P[:, j], 50) for j in range(N)])
        sma200_mat = np.column_stack([_sma(P[:, j], min(200, T)) for j in range(N)])
        above50_series = np.mean(P >= sma50_mat, axis=1) * 100.0
        pct_above_50 = float(above50_series[-1])
        pct_above_200 = float(np.mean(P[-1] >= sma200_mat[-1]) * 100.0)
        peak_above_50_20d = float(np.max(above50_series[-20:]))

        daily_ret = (P[1:] / np.maximum(P[:-1], 1e-6)) - 1.0
        net_ad_pct = (np.sum(daily_ret > 0.001, axis=1) - np.sum(daily_ret < -0.001, axis=1)) / max(1, N) * 100.0
        mcc_series = _ema(net_ad_pct, 19) - _ema(net_ad_pct, 39)
        mcclellan = float(mcc_series[-1]) if len(mcc_series) else 0.0

        # Hindenburg Omen Proxy on VN100: both >=4% at 1Y high and >=4% at 1Y low while VNI > SMA50 & McClellan < 0
        look_w = min(250, T)
        hi_w = np.max(P[-look_w:], axis=0)
        lo_w = np.min(P[-look_w:], axis=0)
        pct_nh = float(np.mean(P[-1] >= hi_w * 0.992) * 100.0)
        pct_nl = float(np.mean(P[-1] <= lo_w * 1.008) * 100.0)
        hindenburg = bool(pct_nh >= 4.0 and pct_nl >= 4.0 and vni_c[-1] >= vni_sma50[-1] and mcclellan < 0)

        vni_hi60 = float(np.max(vni_c[-min(60, n_vni):]))
        divergence = bool((vni_c[-1] >= vni_hi60 * 0.96) and ((peak_above_50_20d - pct_above_50) >= 12.0 or pct_above_50 < 45.0))

        s_c2 = 15.0
        if pct_above_50 < 25.0:
            s_c2 = 88.0
        elif pct_above_50 < 38.0:
            s_c2 = 70.0
        elif pct_above_50 < 50.0:
            s_c2 = 48.0
        if divergence:
            s_c2 = max(s_c2, 68.0) + 10.0
        if hindenburg:
            s_c2 += 14.0
        if mcclellan < -8.0:
            s_c2 += 10.0
        s_c2 = round(min(100.0, s_c2), 1)
    else:
        s_c2 = 35.0

    signals.append({
        "id": "C2",
        "name": "Phân Kỳ Độ Rộng & Hindenburg",
        "theory": "Market Breadth Divergence + McClellan + Hindenburg Omen",
        "score_0_100": s_c2,
        "weight_pct": 15,
        "level": _level_from_score(s_c2),
        "metric": f">{'MA50'}: {pct_above_50:.0f}% (Đỉnh 20D: {peak_above_50_20d:.0f}%), McClellan {mcclellan:+.1f}",
        "explanation": (
            ("Cảnh báo Hindenburg Omen + " if hindenburg else "")
            + ("Phân kỳ âm độ rộng VN100 dù VN-Index còn giữ vùng cao." if divergence else
               ("Độ rộng VN100 suy yếu mạnh (<38% trên MA50)." if pct_above_50 < 38.0 else "Độ rộng nội tại VN100 tương đối đồng thuận."))
        ),
    })

    # C3 (13%): Kritzman Absorption Ratio (PCA Systemic Coupling)
    ar_now = 0.55
    delta_ar_z = 0.0
    s_c3 = 30.0
    if matrix_data.get("ok") and matrix_data["returns"].shape[0] >= 80 and matrix_data["returns"].shape[1] >= 15:
        R = matrix_data["returns"]
        T_r, N_r = R.shape
        win_ar = min(60, T_r - 15)
        k_eig = max(3, int(round(0.20 * N_r)))
        ar_hist: List[float] = []
        # Step every 2 days for sub-millisecond speed, plus exact last 15 days
        sample_idx = sorted(set(list(range(win_ar, T_r + 1, 2)) + list(range(max(win_ar, T_r - 15), T_r + 1))))
        for end_i in sample_idx:
            sub = R[end_i - win_ar: end_i]
            stds = np.std(sub, axis=0)
            valid_cols = stds > 1e-8
            if int(np.sum(valid_cols)) < max(8, k_eig + 1):
                continue
            corr = np.corrcoef(sub[:, valid_cols], rowvar=False)
            corr = np.nan_to_num(corr, nan=0.0, posinf=0.0, neginf=0.0)
            eigvals = np.linalg.eigvalsh(corr)
            eigvals = np.maximum(eigvals, 0.0)
            tot = float(np.sum(eigvals))
            if tot > 1e-9:
                k_eff = min(k_eig, len(eigvals))
                ar_hist.append(float(np.sum(eigvals[-k_eff:]) / tot))
        if len(ar_hist) >= 12:
            ar_arr = np.array(ar_hist, dtype=float)
            ar_now = float(ar_arr[-1])
            ar_recent = float(np.mean(ar_arr[-min(8, len(ar_arr)):]))
            base_mu = float(np.mean(ar_arr))
            base_sd = max(1e-4, float(np.std(ar_arr)))
            delta_ar_z = (ar_recent - base_mu) / base_sd
            s_c3 = 20.0 + max(0.0, (ar_now - 0.55) * 140.0) + max(0.0, delta_ar_z * 22.0)
            s_c3 = round(max(10.0, min(100.0, s_c3)), 1)

    signals.append({
        "id": "C3",
        "name": "Chỉ Số Hấp Thụ Hệ Thống (PCA)",
        "theory": "Kritzman Absorption Ratio & ΔAR Shift",
        "score_0_100": s_c3,
        "weight_pct": 13,
        "level": _level_from_score(s_c3),
        "metric": f"AR={ar_now * 100:.1f}% | ΔAR Z={delta_ar_z:+.2f}σ",
        "explanation": (
            "Các mã VN100 đang biến động đồng pha cực cao (rủi ro dây chuyền lan rộng)."
            if delta_ar_z >= 1.0 or ar_now >= 0.72 else
            "Mức độ liên kết rủi ro giữa các nhóm ngành đang ở trạng thái bình thường."
        ),
    })

    # C4 (13%): Kritzman-Li Turbulence Index (Mahalanobis Distance with Shrinkage)
    turb_pct = 50.0
    turb_val = 1.0
    s_c4 = 25.0
    if matrix_data.get("ok") and matrix_data["returns"].shape[0] >= 100 and matrix_data["returns"].shape[1] >= 10:
        R = matrix_data["returns"]
        # Select up to 28 most active non-flat stocks
        vols_std = np.std(R[-100:], axis=0)
        top_cols = np.argsort(vols_std)[-min(28, R.shape[1]):]
        R_sub = R[-140:, top_cols] if R.shape[0] >= 140 else R[:, top_cols]
        base_r = R_sub[:-5]
        mu = np.mean(base_r, axis=0)
        cov = np.cov(base_r, rowvar=False)
        diag_cov = np.diag(np.diag(cov))
        cov_shrunk = 0.85 * cov + 0.15 * diag_cov + np.eye(cov.shape[0]) * 1e-6
        try:
            inv_cov = np.linalg.inv(cov_shrunk)
            diff = R_sub - mu
            n_col = float(R_sub.shape[1])
            d_series = np.einsum("ij,jk,ik->i", diff, inv_cov, diff) / max(1.0, n_col)
            turb_val = float(np.mean(d_series[-3:]))
            turb_pct = float(np.mean(d_series <= turb_val) * 100.0)
            if turb_pct >= 93.0:
                s_c4 = 92.0
            elif turb_pct >= 84.0:
                s_c4 = 74.0
            elif turb_pct >= 70.0:
                s_c4 = 52.0
            else:
                s_c4 = round(max(12.0, turb_pct * 0.55), 1)
        except Exception:
            s_c4 = 25.0

    signals.append({
        "id": "C4",
        "name": "Chỉ Số Hỗn Loạn Mahalanobis",
        "theory": "Kritzman-Li Financial Turbulence Index",
        "score_0_100": round(s_c4, 1),
        "weight_pct": 13,
        "level": _level_from_score(s_c4),
        "metric": f"Turbulence={turb_val:.2f} (Bách phân vị {turb_pct:.0f}%)",
        "explanation": (
            "Phát hiện nhiễu loạn cấu trúc tương quan bất thường giữa các cổ phiếu trụ."
            if turb_pct >= 82.0 else
            "Cấu trúc biến động chéo VN100 vận hành trong biên độ ổn định."
        ),
    })

    # C5 (12%): Sornette LPPLS Bubble Fragility & Super-Exponential Proxy
    lppls_win = min(110, n_vni)
    t_idx = np.linspace(0.0, 1.0, lppls_win)
    log_p = np.log(np.maximum(vni_c[-lppls_win:], 1e-6))
    c2, c1, _ = np.polyfit(t_idx, log_p, 2)
    stretch_ma200 = ((vni_c[-1] / max(1e-6, vni_sma200[-1])) - 1.0) * 100.0
    rsi_now = float(vni_rsi14[-1])
    rsi_div = False
    if n_vni >= 30:
        p_recent = float(np.max(vni_c[-8:]))
        p_prior = float(np.max(vni_c[-30:-8]))
        r_recent = float(np.max(vni_rsi14[-8:]))
        r_prior = float(np.max(vni_rsi14[-30:-8]))
        rsi_div = bool(p_recent >= p_prior * 0.992 and r_recent <= r_prior - 6.0 and r_prior >= 62.0)

    s_c5 = 18.0
    if c2 > 0.05 and c1 > 0.0:
        s_c5 += min(32.0, float(c2) * 140.0)
    if stretch_ma200 >= 10.0:
        s_c5 += min(28.0, (stretch_ma200 - 10.0) * 2.2)
    if rsi_div:
        s_c5 += 22.0
    if rsi_now >= 75.0:
        s_c5 += 10.0
    s_c5 = round(min(100.0, s_c5), 1)

    signals.append({
        "id": "C5",
        "name": "Bong Bóng LPPLS & Phân Kỳ RSI",
        "theory": "Sornette LPPLS Super-Exponential Bubble Singularity",
        "score_0_100": s_c5,
        "weight_pct": 12,
        "level": _level_from_score(s_c5),
        "metric": f"Độ cong c₂={c2:+.3f} | Lệch MA200={stretch_ma200:+.1f}% | RSI={rsi_now:.1f}",
        "explanation": (
            "Đà tăng dốc siêu hàm mũ / phân kỳ RSI cảnh báo vùng bong bóng dễ đảo chiều."
            if s_c5 >= 55.0 else
            "Không có dấu hiệu bong bóng tăng nóng quá mức trên VN-Index."
        ),
    })

    # C6 (10%): Volatility Explosion, Left-Tail Skewness & Amihud Illiquidity
    vol_10 = float(np.std(vni_ret[-10:])) * math.sqrt(252.0) * 100.0
    vol_60 = max(1e-4, float(np.std(vni_ret[-min(60, n_vni):])) * math.sqrt(252.0) * 100.0)
    vol_ratio = vol_10 / vol_60
    r20 = vni_ret[-20:]
    r20_std = max(1e-6, float(np.std(r20)))
    skew20 = float(np.mean(((r20 - np.mean(r20)) / r20_std) ** 3))
    amihud_series = np.abs(vni_ret[-min(60, n_vni):]) / np.maximum(vni_v[-min(60, n_vni):], 1.0)
    amihud_ratio = float(np.mean(amihud_series[-5:]) / max(1e-12, float(np.median(amihud_series))))

    s_c6 = 15.0
    if vol_ratio > 1.15:
        s_c6 += min(38.0, (vol_ratio - 1.15) * 45.0)
    if skew20 < -0.4:
        s_c6 += min(25.0, abs(skew20 + 0.4) * 24.0)
    if amihud_ratio > 1.35:
        s_c6 += min(22.0, (amihud_ratio - 1.35) * 20.0)
    if vni_c[-1] < vni_sma50[-1]:
        s_c6 += 10.0
    s_c6 = round(min(100.0, s_c6), 1)

    signals.append({
        "id": "C6",
        "name": "Bùng Nổ Biến Động & Hụt Cầu",
        "theory": "Volatility Clustering + Tail Skewness + Amihud Illiquidity",
        "score_0_100": s_c6,
        "weight_pct": 10,
        "level": _level_from_score(s_c6),
        "metric": f"Vol10/60={vol_ratio:.2f}x | Skew={skew20:+.2f} | Amihud={amihud_ratio:.2f}x",
        "explanation": (
            "Biến động ngắn hạn nở rộng kèm lệch đuôi âm & thanh khoản hấp thụ kém."
            if s_c6 >= 55.0 else
            "Biến động VN-Index và thanh khoản hấp thụ vẫn bình ổn."
        ),
    })

    # C7 (12%): Vietnam Microstructure Stress (Floor Hits, Foreign Flow, High-Beta Leaders)
    floor_hits = sum(1 for s in board_stocks if _sf(s.get("change_pct"), 0.0) <= -6.4)
    heavy_drops = sum(1 for s in board_stocks if _sf(s.get("change_pct"), 0.0) <= -4.5)
    foreign_net_bil = sum(
        (_sf(s.get("foreign_buy_vol"), 0.0) - _sf(s.get("foreign_sell_vol"), 0.0)) * _sf(s.get("price_vnd"), 0.0)
        for s in board_stocks
    ) / 1e9
    hb_changes = [_sf(s.get("change_pct"), 0.0) for s in board_stocks if s.get("symbol") in HIGH_BETA_LEADERS]
    hb_avg = float(np.mean(hb_changes)) if hb_changes else 0.0

    s_c7 = 16.0
    s_c7 += min(40.0, floor_hits * 9.0 + max(0, heavy_drops - floor_hits) * 4.5)
    if foreign_net_bil <= -350.0:
        s_c7 += min(28.0, abs(foreign_net_bil + 200.0) / 35.0)
    elif foreign_net_bil <= -150.0:
        s_c7 += 12.0
    if hb_avg <= -2.0:
        s_c7 += min(22.0, abs(hb_avg + 1.5) * 7.0)
    s_c7 = round(max(8.0, min(100.0, s_c7)), 1)

    signals.append({
        "id": "C7",
        "name": "Áp Lực Sàn, Khối Ngoại & Nhóm Dẫn Dắt",
        "theory": "VN100 Floor Cascade + Foreign Net Flow + High-Beta Bellwethers",
        "score_0_100": s_c7,
        "weight_pct": 12,
        "level": _level_from_score(s_c7),
        "metric": f"Giảm sàn: {floor_hits} | Ngoại: {foreign_net_bil:+.0f} tỷ | CK/BĐS: {hb_avg:+.2f}%",
        "explanation": (
            "Áp lực bán tháo lan tỏa từ nhóm Chứng khoán/BĐS hoặc khối ngoại bán ròng mạnh."
            if s_c7 >= 55.0 else
            "Chưa thấy hiện tượng giải chấp sàn hàng loạt hay rút vốn ngoại đột biến."
        ),
    })

    # C8 (10%): Global Macro Contagion
    gm_map = global_macro.get("by_code") or {}
    vix = _sf((gm_map.get("CBOE VIX") or {}).get("price"), 18.0)
    vix_5d = _sf((gm_map.get("CBOE VIX") or {}).get("change_5d_pct"), 0.0)
    spx = gm_map.get("S&P 500") or {}
    spx_5d = _sf(spx.get("change_5d_pct"), 0.0)
    spx_below_50 = spx.get("above_ma50") is False
    dxy_5d = _sf((gm_map.get("DXY") or {}).get("change_5d_pct"), 0.0)
    tnx_5d = _sf((gm_map.get("US 10Y") or {}).get("change_5d_pct"), 0.0)

    s_c8 = 15.0
    if vix >= 30.0:
        s_c8 += 42.0
    elif vix >= 24.0:
        s_c8 += 26.0
    elif vix >= 20.0:
        s_c8 += 14.0
    if vix_5d >= 18.0:
        s_c8 += 18.0
    if spx_below_50:
        s_c8 += 14.0
    if spx_5d <= -3.0:
        s_c8 += 16.0
    if dxy_5d >= 1.5:
        s_c8 += 12.0
    if tnx_5d >= 4.0:
        s_c8 += 8.0
    s_c8 = round(min(100.0, s_c8), 1)

    signals.append({
        "id": "C8",
        "name": "Lây Lan Vĩ Mô Toàn Cầu",
        "theory": "Global Risk-Off Contagion (VIX, S&P 500, DXY, US10Y)",
        "score_0_100": s_c8,
        "weight_pct": 10,
        "level": _level_from_score(s_c8),
        "metric": f"VIX={vix:.1f} ({vix_5d:+.1f}% 5D) | S&P500 5D={spx_5d:+.1f}% | DXY 5D={dxy_5d:+.1f}%",
        "explanation": (
            "Tâm lý phòng thủ toàn cầu dâng cao (VIX/DXY tăng hoặc chứng khoán Mỹ suy yếu)."
            if s_c8 >= 55.0 else
            "Bối cảnh vĩ mô quốc tế chưa phát đi tín hiệu sốc hệ thống."
        ),
    })

    weighted_sum = sum(s["score_0_100"] * (s["weight_pct"] / 100.0) for s in signals)
    high_alert_cnt = sum(1 for s in signals if s["level"] in ("HIGH", "CRITICAL"))
    synergy_bonus = 8.0 if high_alert_cnt >= 3 else 0.0
    crash_score = round(min(100.0, weighted_sum + synergy_bonus), 1)

    if crash_score >= 73.0:
        r_code = "RED_ALERT"
        r_label = "BÁO ĐỘNG ĐỎ — NGUY CƠ SẬP MẠNH"
        guidance = "Phòng thủ tối đa: giữ tiền mặt >= 75%, cắt toàn bộ margin, KHÔNG bắt dao rơi."
    elif crash_score >= 55.0:
        r_code = "HIGH_RISK"
        r_label = "RỦI RO CAO — ƯU TIÊN PHÒNG THỦ"
        guidance = "Hạ tỷ trọng cổ phiếu về 30–50%, siết chặt Stop-Loss, tránh mua đuổi."
    elif crash_score >= 35.0:
        r_code = "CAUTION"
        r_label = "THẬN TRỌNG — THEO DÕI CHẶT"
        guidance = "Giữ tỷ trọng cổ phiếu 50–65%, chỉ giải ngân thăm dò tại hỗ trợ mạnh Q1."
    else:
        r_code = "SAFE"
        r_label = "AN TOÀN — XU HƯỚNG ỔN ĐỊNH"
        guidance = "Môi trường thuận lợi: tỷ trọng cổ phiếu 70–85%, ưu tiên mã VCP / Breakout."

    vni_chg_1d = round(((vni_c[-1] / max(1e-6, vni_c[-2])) - 1.0) * 100.0, 2) if n_vni >= 2 else 0.0
    return {
        "crash_risk_score": crash_score,
        "regime_code": r_code,
        "regime_label_vi": r_label,
        "equity_guidance_vi": guidance,
        "high_alert_count": high_alert_cnt,
        "synergy_bonus_applied": synergy_bonus > 0,
        "signals": signals,
        "vni_close": round(float(vni_c[-1]), 2),
        "vni_change_1d_pct": vni_chg_1d,
        "vni_above_sma50": bool(vni_c[-1] >= vni_sma50[-1]),
        "vni_above_sma200": bool(vni_c[-1] >= vni_sma200[-1]),
        "vni_above_ema20": bool(vni_c[-1] >= vni_ema20[-1]),
        "pct_vn100_above_ma50": round(pct_above_50, 1),
        "pct_vn100_above_ma200": round(pct_above_200, 1),
        "foreign_net_bil": round(foreign_net_bil, 1),
        "floor_hits": floor_hits,
    }


# ---------------------------------------------------------------------------
# 4. MARKET-LEVEL EARLY RALLY / BOTTOM REVERSAL DETECTOR
# ---------------------------------------------------------------------------
def compute_market_rally_signals(
    vni_candles: List[Dict[str, Any]],
    board_stocks: List[Dict[str, Any]],
    matrix_data: Dict[str, Any],
) -> Dict[str, Any]:
    """Detect macro bull-turn & early recovery signals (FTD, Zweig ZBT, Capitulation, Smart Flow)."""
    vni_c = np.array([_sf(b.get("c"), 0.0) for b in vni_candles if _sf(b.get("c"), 0.0) > 0], dtype=float)
    vni_h = np.array([_sf(b.get("h"), _sf(b.get("c"), 0.0)) for b in vni_candles if _sf(b.get("c"), 0.0) > 0], dtype=float)
    vni_l = np.array([_sf(b.get("l"), _sf(b.get("c"), 0.0)) for b in vni_candles if _sf(b.get("c"), 0.0) > 0], dtype=float)
    vni_v = np.array([max(1.0, _sf(b.get("v"), 1.0)) for b in vni_candles if _sf(b.get("c"), 0.0) > 0], dtype=float)
    n = len(vni_c)
    if n < 25:
        return {"rally_opportunity_score": 40.0, "rally_label_vi": "CHƯA ĐỦ DỮ LIỆU", "active_triggers": [], "signals": []}

    signals: List[Dict[str, Any]] = []
    active_triggers: List[str] = []

    # R1: William O'Neil Follow-Through Day (FTD)
    win25 = min(25, n)
    low_rel_idx = int(np.argmin(vni_l[-win25:]))
    low_abs_idx = n - win25 + low_rel_idx
    days_since_low = (n - 1) - low_abs_idx
    ftd_confirmed = False
    ftd_date = ""
    if 3 <= days_since_low <= 11:
        # Check if any bar on day 4..10 after low closed >= +1.4% on higher vol than prev bar
        for j in range(low_abs_idx + 3, min(n, low_abs_idx + 11)):
            ret_j = (vni_c[j] / max(1e-6, vni_c[j - 1])) - 1.0
            if ret_j >= 0.014 and vni_v[j] > vni_v[j - 1] and vni_c[j] > vni_c[low_abs_idx]:
                ftd_confirmed = True
                ftd_date = str(vni_candles[j].get("date") or "")
                break
    s_r1 = 92.0 if ftd_confirmed else (58.0 if 1 <= days_since_low <= 3 and vni_c[-1] > vni_c[low_abs_idx] else 22.0)
    if ftd_confirmed:
        active_triggers.append("FTD_CONFIRMED")
    signals.append({
        "id": "R1",
        "name": "Ngày Bùng Nổ Theo Đà (FTD)",
        "theory": "William O'Neil Follow-Through Day",
        "score_0_100": s_r1,
        "active": ftd_confirmed,
        "metric": f"Xác nhận ngày {ftd_date}" if ftd_confirmed else f"Ngày thứ {days_since_low} từ đáy 25 phiên",
    })

    # R2: Martin Zweig Breadth Thrust (ZBT)
    zbt_confirmed = False
    zbt_developing = False
    adv_ema_now = 0.50
    if matrix_data.get("ok") and matrix_data["prices"].shape[0] >= 30:
        P = matrix_data["prices"]
        d_ret = (P[1:] / np.maximum(P[:-1], 1e-6)) - 1.0
        adv = np.sum(d_ret > 0.0, axis=1).astype(float)
        dec = np.sum(d_ret < 0.0, axis=1).astype(float)
        ratio = adv / np.maximum(1.0, adv + dec)
        ema10_ratio = _ema(ratio, 10)
        adv_ema_now = float(ema10_ratio[-1])
        recent12 = ema10_ratio[-min(12, len(ema10_ratio)):]
        min_r = float(np.min(recent12))
        if min_r < 0.40 and adv_ema_now >= 0.615:
            zbt_confirmed = True
            active_triggers.append("ZBT_CONFIRMED")
        elif min_r < 0.40 and adv_ema_now >= 0.54:
            zbt_developing = True
            active_triggers.append("ZBT_DEVELOPING")

    s_r2 = 96.0 if zbt_confirmed else (74.0 if zbt_developing else round(max(15.0, min(70.0, adv_ema_now * 100.0)), 1))
    signals.append({
        "id": "R2",
        "name": "Xung Lực Độ Rộng Zweig (ZBT)",
        "theory": "Martin Zweig Breadth Thrust (<40% → >61.5%)",
        "score_0_100": s_r2,
        "active": zbt_confirmed or zbt_developing,
        "metric": f"EMA10 Độ rộng = {adv_ema_now * 100:.1f}%" + (" (ZBT NỔ!)" if zbt_confirmed else (" (Đang phát triển)" if zbt_developing else "")),
    })

    # R3: Capitulation Washout & Reversal
    washout_rev = False
    min_above50_5d = 50.0
    if matrix_data.get("ok") and matrix_data["prices"].shape[0] >= 55:
        P = matrix_data["prices"]
        N = P.shape[1]
        sma50_mat = np.column_stack([_sma(P[:, j], 50) for j in range(N)])
        ab50 = np.mean(P >= sma50_mat, axis=1) * 100.0
        min_above50_5d = float(np.min(ab50[-5:]))
        span = max(1e-6, vni_h[-1] - vni_l[-1])
        clv = (vni_c[-1] - vni_l[-1]) / span
        vol_ma20 = float(np.mean(vni_v[-20:]))
        rel_vol = vni_v[-1] / max(1.0, vol_ma20)
        if min_above50_5d <= 22.0 and ab50[-1] > min_above50_5d and clv >= 0.65 and rel_vol >= 1.15:
            washout_rev = True
            active_triggers.append("CAPITULATION_REVERSAL")
    s_r3 = 90.0 if washout_rev else (60.0 if min_above50_5d <= 25.0 else 25.0)
    signals.append({
        "id": "R3",
        "name": "Rũ Bỏ Tạo Đáy & Hấp Thụ Cầu",
        "theory": "Breadth Capitulation Washout (<22% > MA50) + Reversal",
        "score_0_100": s_r3,
        "active": washout_rev,
        "metric": f"Đáy 5D >MA50: {min_above50_5d:.1f}%",
    })

    # R4: Foreign Reversal & Vol Cooling
    foreign_net_bil = sum(
        (_sf(s.get("foreign_buy_vol"), 0.0) - _sf(s.get("foreign_sell_vol"), 0.0)) * _sf(s.get("price_vnd"), 0.0)
        for s in board_stocks
    ) / 1e9
    vni_ret = np.diff(np.log(np.maximum(vni_c, 1e-6)), prepend=0.0)
    vol10 = float(np.std(vni_ret[-10:]))
    vol60 = max(1e-6, float(np.std(vni_ret[-min(60, n):])))
    vol_cool = vol10 / vol60
    vni_ema20 = _ema(vni_c, 20)[-1]
    smart_flow = (foreign_net_bil >= 200.0) or (vol_cool < 0.85 and vni_c[-1] >= vni_ema20)
    if smart_flow:
        active_triggers.append("SMART_FLOW_COOL_VOL")
    s_r4 = 80.0 if smart_flow else (55.0 if foreign_net_bil >= 50.0 else 28.0)
    signals.append({
        "id": "R4",
        "name": "Dòng Tiền Ngoại & Nén Biến Động",
        "theory": "Foreign Net Accumulation + Vol Contraction",
        "score_0_100": s_r4,
        "active": smart_flow,
        "metric": f"Ngoại: {foreign_net_bil:+.0f} tỷ | Vol10/60={vol_cool:.2f}x",
    })

    rally_score = round(0.32 * s_r1 + 0.30 * s_r2 + 0.20 * s_r3 + 0.18 * s_r4, 1)
    if active_triggers and (ftd_confirmed or zbt_confirmed or washout_rev):
        rally_score = max(rally_score, 74.0)

    if rally_score >= 70.0:
        r_lbl = "TÍN HIỆU SÓNG TĂNG SỚM MẠNH — ƯU TIÊN GIẢI NGÂN MÃ DẪN DẮT"
    elif rally_score >= 52.0:
        r_lbl = "ĐANG TÍCH LŨY NỀN / CHỜ BÙNG NỔ XÁC NHẬN"
    else:
        r_lbl = "CHƯA CÓ XUNG LỰC TĂNG ĐỘT BIẾN TOÀN THỊ TRƯỜNG"

    return {
        "rally_opportunity_score": rally_score,
        "rally_label_vi": r_lbl,
        "active_triggers": active_triggers,
        "signals": signals,
    }


# ---------------------------------------------------------------------------
# 5. STOCK-LEVEL EARLY SURPRISE GROWTH / BREAKOUT SCANNER (6 THEORIES)
# ---------------------------------------------------------------------------
def score_stock_breakout_signals(
    symbol: str,
    candles: List[Dict[str, Any]],
    quote: Optional[Dict[str, Any]] = None,
    vni_close_map: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """
    Detect 6 early institutional breakout / accumulation setups on an individual VN100 stock:
      1. VCP (Minervini Volatility Contraction Pattern)
      2. TTM Squeeze (Bollinger inside Keltner + Rising Momentum)
      3. Pocket Pivot (Morales-Kacher stealth accumulation inside base)
      4. Wyckoff Spring (Shakeout below 20D support + immediate high-volume reclaim)
      5. Mansfield Relative Strength (RS vs VN-Index hitting 60D high before price breakout)
      6. Foreign + Institutional Volume Accumulation (Live SSI Foreign + CMF/RelVol)
    """
    n = len(candles)
    if n < 60:
        return {
            "breakout_score": 0.0,
            "patterns": [],
            "pattern_labels_vi": [],
            "pivot_price": round(_sf(candles[-1]["c"], 0.0), 1) if candles else 0.0,
            "dist_to_pivot_pct": 0.0,
            "summary_vi": "Chưa đủ dữ liệu nến (>=60 phiên) để quét Breakout.",
        }

    closes = np.array([_sf(b["c"], 0.0) for b in candles], dtype=float)
    highs = np.array([_sf(b["h"], _sf(b["c"], 0.0)) for b in candles], dtype=float)
    lows = np.array([_sf(b["l"], _sf(b["c"], 0.0)) for b in candles], dtype=float)
    vols = np.array([max(1.0, _sf(b.get("v"), 1.0)) for b in candles], dtype=float)
    c_now = float(closes[-1])

    ema10 = _ema(closes, 10)
    ema20 = _ema(closes, 20)
    sma20 = _sma(closes, 20)
    sma50 = _sma(closes, 50)
    sma150 = _sma(closes, min(150, n))

    prev_c = np.roll(closes, 1)
    prev_c[0] = closes[0]
    tr = np.maximum(highs - lows, np.maximum(np.abs(highs - prev_c), np.abs(lows - prev_c)))
    atr14 = _ema(tr, 14)
    atr20 = _ema(tr, 20)

    patterns: List[str] = []
    labels_vi: List[str] = []
    score = 0.0

    # 1. VCP (Minervini Volatility Contraction Pattern)
    hi60 = float(np.max(highs[-60:]))
    r20 = (float(np.max(highs[-20:])) - float(np.min(lows[-20:]))) / max(1e-6, c_now) * 100.0
    r10 = (float(np.max(highs[-10:])) - float(np.min(lows[-10:]))) / max(1e-6, c_now) * 100.0
    r5 = (float(np.max(highs[-5:])) - float(np.min(lows[-5:]))) / max(1e-6, c_now) * 100.0
    v5_avg = float(np.mean(vols[-5:]))
    v50_avg = max(1.0, float(np.mean(vols[-50:])))
    stage2 = (c_now >= sma50[-1] * 0.99) and (sma50[-1] >= sma150[-1] * 0.985)
    if stage2 and (r20 > r10 > r5) and r5 <= 8.0 and (v5_avg < 0.85 * v50_avg) and (c_now >= hi60 * 0.93):
        patterns.append("VCP")
        labels_vi.append(f"VCP Nén Siết (Biên 5D {r5:.1f}%, Vol cạn)")
        score += 24.0

    # 2. TTM Volatility Squeeze (BB inside KC + positive rising momentum)
    std20 = np.array([float(np.std(closes[max(0, i - 19): i + 1])) for i in range(n)], dtype=float)
    bb_up = sma20 + 2.0 * std20
    bb_lo = sma20 - 2.0 * std20
    kc_up = ema20 + 1.5 * atr20
    kc_lo = ema20 - 1.5 * atr20
    squeeze_mask = (bb_up < kc_up) & (bb_lo > kc_lo)
    # Momentum proxy: C - average(donchian_20_mid, sma20)
    don_mid = np.array([
        0.5 * (float(np.max(highs[max(0, i - 19): i + 1])) + float(np.min(lows[max(0, i - 19): i + 1])))
        for i in range(n)
    ], dtype=float)
    sq_mom = closes - 0.5 * (don_mid + sma20)
    recent_sq = bool(np.any(squeeze_mask[-4:]))
    if recent_sq and sq_mom[-1] > sq_mom[-2] and sq_mom[-1] > -0.01 * c_now:
        patterns.append("TTM_SQUEEZE")
        labels_vi.append("TTM Squeeze Bật Sóng (BB lồng trong KC)")
        score += 22.0

    # 3. Pocket Pivot (last 2 sessions up-day volume > max down-day volume over prior 10 sessions)
    pocket_hit = False
    for idx in (n - 1, n - 2):
        if idx < 12:
            continue
        if closes[idx] > closes[idx - 1]:
            win_lo = max(1, idx - 10)
            down_vols = [vols[j] for j in range(win_lo, idx) if closes[j] < closes[j - 1]]
            max_down_v = max(down_vols) if down_vols else 0.0
            near_ma = (
                (0.98 * ema10[idx] <= closes[idx] <= 1.07 * ema10[idx])
                or (0.98 * ema20[idx] <= closes[idx] <= 1.07 * ema20[idx])
                or (0.98 * sma50[idx] <= closes[idx] <= 1.07 * sma50[idx])
            )
            if vols[idx] > max_down_v and max_down_v > 0 and near_ma and closes[idx] <= ema20[idx] * 1.12:
                pocket_hit = True
                break
    if pocket_hit:
        patterns.append("POCKET_PIVOT")
        labels_vi.append("Pocket Pivot (Dòng tiền lớn gom sớm trong nền)")
        score += 22.0

    # 4. Wyckoff Spring (shakeout below prior 20D low in last 3 bars, then high-vol close back above)
    spring_hit = False
    if n >= 26:
        sup_floor = float(np.min(lows[-23:-3]))
        vol_ma20 = float(np.mean(vols[-23:-3]))
        for idx in range(n - 3, n):
            span = max(1e-6, highs[idx] - lows[idx])
            clv = (closes[idx] - lows[idx]) / span
            if lows[idx] < sup_floor * 0.996 and closes[-1] > sup_floor and clv >= 0.55 and vols[idx] >= 1.15 * vol_ma20:
                spring_hit = True
                break
    if spring_hit:
        patterns.append("WYCKOFF_SPRING")
        labels_vi.append("Wyckoff Spring (Rũ bỏ thủng đáy rồi rút chân Vol lớn)")
        score += 20.0

    # 5. Mansfield Relative Strength vs VN-Index 60D New High
    rs_hit = False
    if vni_close_map:
        rs_vals: List[float] = []
        for b in candles[-min(90, n):]:
            vc = vni_close_map.get(str(b.get("date") or ""))
            if vc and vc > 0:
                rs_vals.append(_sf(b["c"]) / vc)
        if len(rs_vals) >= 40:
            rs_arr = np.array(rs_vals, dtype=float)
            rs_hi = float(np.max(rs_arr[:-1]))
            if rs_arr[-1] >= rs_hi * 0.998 and c_now >= hi60 * 0.94:
                rs_hit = True
    if rs_hit:
        patterns.append("RS_NEW_HIGH")
        labels_vi.append("RS Dẫn Dắt Vượt Đỉnh 60D Trước Thị Trường")
        score += 18.0

    # 6. Foreign & Institutional Volume Accumulation
    cmf_mult = ((closes - lows) - (highs - closes)) / np.maximum(highs - lows, 1e-6)
    cmf20 = float(np.sum(cmf_mult[-20:] * vols[-20:]) / max(1.0, np.sum(vols[-20:])))
    rel_vol = float(vols[-1] / max(1.0, float(np.mean(vols[-21:-1]))))
    clv_now = (c_now - lows[-1]) / max(1e-6, highs[-1] - lows[-1])
    f_net_bil = 0.0
    if quote:
        f_net_bil = (_sf(quote.get("foreign_buy_vol"), 0.0) - _sf(quote.get("foreign_sell_vol"), 0.0)) * _sf(quote.get("price_vnd"), 0.0) / 1e9
    if (f_net_bil >= 5.0 and cmf20 > 0.04) or (rel_vol >= 1.5 and c_now > closes[-2] and clv_now >= 0.65 and cmf20 > 0.05):
        patterns.append("FOREIGN_ACCUM")
        if f_net_bil >= 5.0:
            labels_vi.append(f"Tổ Chức/Ngoại Gom Mạnh ({f_net_bil:+.1f} tỷ, CMF {cmf20:+.2f})")
        else:
            labels_vi.append(f"Bùng Nổ Vol Hấp Thụ ({rel_vol:.1f}x, CMF {cmf20:+.2f})")
        score += 18.0

    # Constructive trend bonus
    if c_now > ema20[-1] > sma50[-1]:
        score += 10.0
    elif c_now > ema20[-1]:
        score += 5.0

    pivot_price = round(float(np.max(highs[-20:])), 1)
    dist_pivot = round(((pivot_price - c_now) / max(0.1, c_now)) * 100.0, 2)
    final_score = round(min(100.0, score), 1)
    summary_vi = " + ".join(labels_vi[:3]) if labels_vi else "Chưa hình thành mẫu hình bùng nổ sớm rõ rệt."

    return {
        "symbol": symbol,
        "breakout_score": final_score,
        "patterns": patterns,
        "pattern_labels_vi": labels_vi,
        "pivot_price": pivot_price,
        "dist_to_pivot_pct": dist_pivot,
        "cmf20": round(cmf20, 3),
        "rel_vol": round(rel_vol, 2),
        "foreign_net_bil": round(f_net_bil, 2),
        "summary_vi": summary_vi,
    }


# ---------------------------------------------------------------------------
# 6. 5-YEAR VN-INDEX HISTORICAL CALIBRATION (NO LOOKAHEAD)
# ---------------------------------------------------------------------------
def backtest_vnindex_crash_and_rally_laws(vni_candles: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Causal 5-year empirical audit on VN-Index:
      1. Identify all major drawdowns >= 10% (min 15-bar separation) and test whether our
         causal Crash Sub-Score (Distribution Days + Vol Explosion + LPPLS + Amihud + MA50)
         flashed warning (>= 55) early.
      2. Count all causal O'Neil Follow-Through Days (FTD) and compute 20D/60D forward winrate & returns.
    """
    n = len(vni_candles)
    if n < 120:
        return {"ok": False, "bars_tested": n, "error": "Cần >= 120 phiên VN-Index để kiểm chứng."}

    dates = [str(b.get("date") or "") for b in vni_candles]
    c = np.array([_sf(b["c"]) for b in vni_candles], dtype=float)
    l = np.array([_sf(b["l"], _sf(b["c"])) for b in vni_candles], dtype=float)
    v = np.array([max(1.0, _sf(b.get("v"), 1.0)) for b in vni_candles], dtype=float)
    ret = np.diff(np.log(np.maximum(c, 1e-6)), prepend=0.0)
    sma50 = _sma(c, 50)
    sma200 = _sma(c, 200)

    # Precompute causal daily crash sub-score
    crash_sub = np.zeros(n, dtype=float)
    for t in range(65, n):
        _, _, sc_dist = _compute_distribution_days(c[: t + 1], v[: t + 1], lookback=25)
        vol10 = float(np.std(ret[t - 9: t + 1]))
        vol60 = max(1e-6, float(np.std(ret[t - 59: t + 1])))
        vol_ratio = vol10 / vol60
        sc_vol = min(100.0, 20.0 + max(0.0, (vol_ratio - 1.1) * 55.0) + (20.0 if c[t] < sma50[t] else 0.0))

        stretch = ((c[t] / max(1e-6, sma200[t])) - 1.0) * 100.0
        sc_lppls = min(100.0, 20.0 + max(0.0, (stretch - 8.0) * 3.0))

        am_win = np.abs(ret[t - 59: t + 1]) / np.maximum(v[t - 59: t + 1], 1.0)
        am_r = float(np.mean(am_win[-5:]) / max(1e-12, float(np.median(am_win))))
        sc_ami = min(100.0, 20.0 + max(0.0, (am_r - 1.2) * 30.0))

        crash_sub[t] = 0.42 * sc_dist + 0.28 * sc_vol + 0.16 * sc_lppls + 0.14 * sc_ami

    # Detect distinct drawdowns >= 10%
    drawdowns: List[Dict[str, Any]] = []
    i = 65
    while i < n - 10:
        peak_val = c[i]
        peak_idx = i
        # Walk forward until price drops >= 10% from running peak or hits new high
        j = i + 1
        found = False
        while j < n:
            if c[j] > peak_val:
                peak_val = c[j]
                peak_idx = j
            dd = (c[j] / peak_val) - 1.0
            if dd <= -0.10:
                # Find trough before >= +10% recovery off trough
                trough_idx = j
                trough_val = c[j]
                k = j + 1
                while k < n:
                    if c[k] < trough_val:
                        trough_val = c[k]
                        trough_idx = k
                    if c[k] >= trough_val * 1.10 or c[k] >= peak_val * 0.98:
                        break
                    k += 1
                drop_pct = round(((trough_val / peak_val) - 1.0) * 100.0, 2)
                # Early detection window: 15 days before peak up to 35% of drawdown duration
                dur = max(4, trough_idx - peak_idx)
                early_end = min(trough_idx, peak_idx + max(3, int(round(0.35 * dur))))
                win_start = max(65, peak_idx - 15)
                hits = [idx for idx in range(win_start, early_end + 1) if crash_sub[idx] >= 55.0]
                detected = len(hits) > 0
                lead_days = (trough_idx - hits[0]) if detected else 0
                drawdowns.append({
                    "peak_date": dates[peak_idx],
                    "trough_date": dates[trough_idx],
                    "drop_pct": drop_pct,
                    "detected_early": detected,
                    "first_warn_date": dates[hits[0]] if detected else "",
                    "lead_days_before_trough": int(lead_days),
                })
                i = max(trough_idx + 15, j + 15)
                found = True
                break
            j += 1
        if not found:
            break

    det_cnt = sum(1 for d in drawdowns if d["detected_early"])
    det_rate = round((det_cnt / len(drawdowns)) * 100.0, 1) if drawdowns else 0.0
    avg_lead = round(float(np.mean([d["lead_days_before_trough"] for d in drawdowns if d["detected_early"]])), 1) if det_cnt else 0.0

    # Causal Follow-Through Days (FTD) backtest
    ftd_20d: List[float] = []
    ftd_60d: List[float] = []
    last_ftd = -20
    for t in range(30, n - 21):
        if t - last_ftd < 15:
            continue
        win25_lo = int(np.argmin(l[t - 25: t + 1])) + (t - 25)
        dsl = t - win25_lo
        if 3 <= dsl <= 10:
            r_t = (c[t] / max(1e-6, c[t - 1])) - 1.0
            if r_t >= 0.014 and v[t] > v[t - 1] and c[t] > c[win25_lo]:
                last_ftd = t
                ftd_20d.append(((c[t + 20] / c[t]) - 1.0) * 100.0)
                if t + 60 < n:
                    ftd_60d.append(((c[t + 60] / c[t]) - 1.0) * 100.0)

    return {
        "ok": True,
        "bars_tested": n,
        "start_date": dates[0],
        "end_date": dates[-1],
        "drawdowns_ge_10pct": len(drawdowns),
        "detected_early_count": det_cnt,
        "early_detection_rate_pct": det_rate,
        "avg_lead_days_before_trough": avg_lead,
        "sample_drawdowns": drawdowns[-6:],
        "ftd_count": len(ftd_20d),
        "ftd_winrate_20d_pct": round(float(np.mean(np.array(ftd_20d) > 0.0) * 100.0), 1) if ftd_20d else 0.0,
        "ftd_avg_ret_20d_pct": round(float(np.mean(ftd_20d)), 2) if ftd_20d else 0.0,
        "ftd_winrate_60d_pct": round(float(np.mean(np.array(ftd_60d) > 0.0) * 100.0), 1) if ftd_60d else 0.0,
        "ftd_avg_ret_60d_pct": round(float(np.mean(ftd_60d)), 2) if ftd_60d else 0.0,
    }


def analyze_market_regime(
    vni_candles: Optional[List[Dict[str, Any]]] = None,
    board_stocks: Optional[List[Dict[str, Any]]] = None,
    vn100_candles_map: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    global_macro: Optional[Dict[str, Any]] = None,
    matrix_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Full master market-regime report combining Crash Warning, Rally Signals, Global Macro & 5Y Audit."""
    if vni_candles is None:
        vni_res = fetch_index_candles("VNINDEX", years=5)
        vni_candles = vni_res.get("candles") or []
    if global_macro is None:
        global_macro = fetch_global_macro_snapshot()
    if matrix_data is None:
        matrix_data = build_vn100_return_matrix(vn100_candles_map or {})
    board_stocks = board_stocks or []

    crash = compute_crash_early_warning(
        vni_candles=vni_candles,
        board_stocks=board_stocks,
        matrix_data=matrix_data,
        global_macro=global_macro,
    )
    rally = compute_market_rally_signals(
        vni_candles=vni_candles,
        board_stocks=board_stocks,
        matrix_data=matrix_data,
    )
    backtest_5y = backtest_vnindex_crash_and_rally_laws(vni_candles)

    return {
        "generated_at": datetime.datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S"),
        **crash,
        "rally_opportunity_score": rally["rally_opportunity_score"],
        "rally_label_vi": rally["rally_label_vi"],
        "rally_active_triggers": rally["active_triggers"],
        "rally_signals": rally["signals"],
        "global_macro": global_macro,
        "backtest_5y": backtest_5y,
    }
