"""
VN100 Linear Quant & Grouped Quartile Analyzer Engine.

Fetches real-time live market data and historical OHLCV data from official Vietnamese
stock market APIs (SSI iBoard & DNSE/Entrade), computes OLS linear regression models
(y = a*x + b) across 1W / 1M / 6M / 1Y timeframes, and computes Grouped Data Quartiles
(Q1, Q2/Median, Q3, class intervals, quartile zones, and grouped/exact means).
"""

from __future__ import annotations

import datetime
import json
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple

import indicator_funnel
import mega_quant_trainer
import news_hub
import quant_intelligence
import quant_models

_ANALYSIS_CACHE_LOCK = threading.Lock()
_ANALYSIS_CACHE: Dict[Tuple[str, str, str, int, str, Optional[str]], Tuple[float, Dict[str, Any]]] = {}
_ANALYSIS_CACHE_TTL = 45.0

_FULL_LISTING_LOCK = threading.Lock()
_FULL_LISTING_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_FULL_LISTING_TTL = 6 * 3600.0

SSI_VN100_URL = "https://iboard-query.ssi.com.vn/stock/group/VN100"
SSI_CHART_URL = "https://iboard-api.ssi.com.vn/statistics/charts/history"
ENTRADE_CHART_URL = "https://services.entrade.com.vn/chart-api/v2/ohlcs/stock"

SSI_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
    "Origin": "https://iboard.ssi.com.vn",
    "Referer": "https://iboard.ssi.com.vn/",
}

ENTRADE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
}

VN_TZ = datetime.timezone(datetime.timedelta(hours=7))

TIMEFRAME_CONFIG: Dict[str, Dict[str, Any]] = {
    "1W": {"label": "1 Tuần", "days": 7, "auto_res": "1D", "fetch_days": 14},
    "2W": {"label": "2 Tuần", "days": 14, "auto_res": "1D", "fetch_days": 24},
    "1M": {"label": "1 Tháng", "days": 30, "auto_res": "1D", "fetch_days": 45},
    "3M": {"label": "3 Tháng", "days": 91, "auto_res": "1D", "fetch_days": 105},
    "6M": {"label": "6 Tháng", "days": 182, "auto_res": "1D", "fetch_days": 200},
    "1Y": {"label": "1 Năm", "days": 365, "auto_res": "1D", "fetch_days": 385},
}


def _http_get_json(
    url: str, headers: Dict[str, str], timeout: float = 10.0, retries: int = 2
) -> Dict[str, Any]:
    """Perform an HTTP GET request with retry on transient TLS/timeout errors."""
    last_error = ""
    last_status = 0
    t0 = time.perf_counter()
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_bytes = resp.read()
                latency_ms = round((time.perf_counter() - t0) * 1000, 1)
                payload = json.loads(raw_bytes.decode("utf-8"))
                return {
                    "ok": True,
                    "status": resp.status,
                    "latency_ms": latency_ms,
                    "url": url,
                    "data": payload,
                    "fetched_at": datetime.datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S"),
                }
        except urllib.error.HTTPError as exc:
            last_status = exc.code
            last_error = f"HTTP {exc.code}: {exc.reason}"
            if exc.code < 500 or attempt == retries:
                break
        except Exception as exc:
            last_status = 0
            last_error = str(exc)
            if attempt == retries:
                break
        time.sleep(0.25 * (attempt + 1))

    latency_ms = round((time.perf_counter() - t0) * 1000, 1)
    return {
        "ok": False,
        "status": last_status,
        "latency_ms": latency_ms,
        "url": url,
        "error": last_error,
        "fetched_at": datetime.datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S"),
    }


def _to_thousand_vnd(raw_price: Optional[float]) -> Optional[float]:
    """Convert raw VND price (e.g. 49650) from SSI board into thousand VND (49.65)."""
    if raw_price is None or raw_price <= 0:
        return None
    return round(float(raw_price) / 1000.0, 4)


def _normalize_quote_item(item: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize a single VN100 item from SSI iBoard /stock/group/VN100."""
    ref_raw = float(item.get("refPrice") or 0)
    matched_raw = float(item.get("matchedPrice") or 0)
    prior_raw = float(item.get("priorClosePrice") or ref_raw or 0)
    effective_raw = matched_raw if matched_raw > 0 else ref_raw

    # During ATO/ATC or pre-open, priceChange may be 0 or missing if matchedPrice == 0
    price_change_raw = float(item.get("priceChange") or 0)
    price_change_pct = float(item.get("priceChangePercent") or 0)
    if matched_raw > 0 and ref_raw > 0 and price_change_raw == 0 and matched_raw != ref_raw:
        price_change_raw = matched_raw - ref_raw
        price_change_pct = round((price_change_raw / ref_raw) * 100.0, 2)

    ceiling_raw = float(item.get("ceiling") or 0)
    floor_raw = float(item.get("floor") or 0)

    def _bid_ask_level(prefix: str, idx: int) -> Dict[str, Any]:
        p = float(item.get(f"{prefix}{idx}{'Bid' if prefix == 'best' else ''}") or 0)
        v = float(item.get(f"{prefix}{idx}{'BidVol' if prefix == 'best' else ''}") or 0)
        return {"price": _to_thousand_vnd(p), "price_vnd": p, "vol": v}

    bids = []
    asks = []
    for idx in (1, 2, 3):
        bp = float(item.get(f"best{idx}Bid") or 0)
        bv = float(item.get(f"best{idx}BidVol") or 0)
        ap = float(item.get(f"best{idx}Offer") or 0)
        av = float(item.get(f"best{idx}OfferVol") or 0)
        bids.append({"level": idx, "price": _to_thousand_vnd(bp), "price_vnd": bp, "vol": bv})
        asks.append({"level": idx, "price": _to_thousand_vnd(ap), "price_vnd": ap, "vol": av})

    # Determine exchange timestamp if available
    ts_ms = item.get("expectedLastUpdate") or item.get("sessionStart")
    last_update_str = ""
    if ts_ms and isinstance(ts_ms, (int, float)) and ts_ms > 1_000_000_000_000:
        last_update_str = datetime.datetime.fromtimestamp(ts_ms / 1000.0, VN_TZ).strftime(
            "%Y-%m-%d %H:%M:%S"
        )

    return {
        "symbol": str(item.get("stockSymbol", "")).upper(),
        "isin": item.get("isin", ""),
        "exchange": str(item.get("exchange", "hose")).upper(),
        "company_vi": item.get("companyNameVi", ""),
        "company_en": item.get("companyNameEn", ""),
        "trading_date": str(item.get("tradingDate", "")),
        "session": item.get("exchangeSession") or item.get("session") or "",
        "last_update": last_update_str,
        "price": _to_thousand_vnd(effective_raw) or 0.0,
        "price_vnd": effective_raw,
        "matched_price": _to_thousand_vnd(matched_raw),
        "matched_price_vnd": matched_raw,
        "matched_vol": float(item.get("matchedVolume") or 0),
        "ref_price": _to_thousand_vnd(ref_raw) or 0.0,
        "ref_price_vnd": ref_raw,
        "prior_close": _to_thousand_vnd(prior_raw) or 0.0,
        "ceiling": _to_thousand_vnd(ceiling_raw) or 0.0,
        "floor": _to_thousand_vnd(floor_raw) or 0.0,
        "open": _to_thousand_vnd(float(item.get("openPrice") or 0)),
        "high": _to_thousand_vnd(float(item.get("highest") or 0)),
        "low": _to_thousand_vnd(float(item.get("lowest") or 0)),
        "avg_price": _to_thousand_vnd(float(item.get("avgPrice") or 0)),
        "change": round(price_change_raw / 1000.0, 4),
        "change_vnd": price_change_raw,
        "change_pct": round(price_change_pct, 2),
        "total_vol": float(item.get("nmTotalTradedQty") or item.get("stockVol") or 0),
        "total_val_vnd": float(item.get("nmTotalTradedValue") or 0),
        "foreign_buy_vol": float(item.get("buyForeignQtty") or 0),
        "foreign_sell_vol": float(item.get("sellForeignQtty") or 0),
        "foreign_room": float(item.get("remainForeignQtty") or 0),
        "bids": bids,
        "asks": asks,
    }


def fetch_vn100_board() -> Dict[str, Any]:
    """Fetch live real-time VN100 constituent list & board prices from SSI iBoard."""
    resp = _http_get_json(SSI_VN100_URL, SSI_HEADERS, timeout=10.0)
    if not resp["ok"]:
        raise RuntimeError(f"Không thể kết nối API VN100 của SSI: {resp.get('error')}")

    raw_payload = resp["data"]
    raw_items = raw_payload.get("data") or []
    if not raw_items:
        raise RuntimeError("API SSI VN100 trả về danh sách rỗng.")

    stocks = [_normalize_quote_item(it) for it in raw_items if it.get("stockSymbol")]
    stocks.sort(key=lambda s: s["symbol"])
    news_hub.set_vn100_universe(stocks)

    return {
        "count": len(stocks),
        "stocks": stocks,
        "proof": {
            "source": "SSI iBoard Official API",
            "url": resp["url"],
            "status": resp["status"],
            "latency_ms": resp["latency_ms"],
            "fetched_at": resp["fetched_at"],
            "api_code": raw_payload.get("code"),
            "api_message": raw_payload.get("message"),
        },
    }


def _parse_ohlcv_payload(payload: Dict[str, Any], is_ssi: bool) -> List[Dict[str, Any]]:
    """Convert TradingView-style parallel arrays {t, o, h, l, c, v} into sorted candle dicts."""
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
    candles: List[Dict[str, Any]] = []
    seen_ts = set()
    for i in range(n):
        ts = int(t_arr[i])
        if ts in seen_ts:
            continue
        c_val = float(c_arr[i])
        if c_val <= 0:
            continue
        seen_ts.add(ts)
        o_val = float(o_arr[i]) if o_arr[i] is not None else c_val
        h_val = float(h_arr[i]) if h_arr[i] is not None else max(o_val, c_val)
        l_val = float(l_arr[i]) if l_arr[i] is not None else min(o_val, c_val)
        v_val = float(v_arr[i]) if i < len(v_arr) and v_arr[i] is not None else 0.0
        dt = datetime.datetime.fromtimestamp(ts, VN_TZ)
        candles.append(
            {
                "t": ts,
                "date": dt.strftime("%Y-%m-%d"),
                "datetime": dt.strftime("%Y-%m-%d %H:%M"),
                "o": round(o_val, 4),
                "h": round(h_val, 4),
                "l": round(l_val, 4),
                "c": round(c_val, 4),
                "v": v_val,
            }
        )
    candles.sort(key=lambda bar: bar["t"])
    return candles


def _map_entrade_resolution(res: str) -> str:
    if res == "60":
        return "1H"
    return res


def fetch_ohlcv_with_proof(
    symbol: str,
    resolution: str,
    from_ts: int,
    to_ts: int,
) -> Dict[str, Any]:
    """
    Fetch OHLCV candles from SSI iBoard (primary) and DNSE/Entrade (cross-check / fallback).
    Never invents data; raises RuntimeError if neither live source returns bars.
    """
    symbol = symbol.upper().strip()
    ssi_params = urllib.parse.urlencode(
        {"resolution": resolution, "symbol": symbol, "from": from_ts, "to": to_ts}
    )
    ssi_url = f"{SSI_CHART_URL}?{ssi_params}"

    ent_res = _map_entrade_resolution(resolution)
    ent_params = urllib.parse.urlencode(
        {"from": from_ts, "to": to_ts, "symbol": symbol, "resolution": ent_res}
    )
    ent_url = f"{ENTRADE_CHART_URL}?{ent_params}"

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_ssi = pool.submit(_http_get_json, ssi_url, SSI_HEADERS, 10.0)
        f_ent = pool.submit(_http_get_json, ent_url, ENTRADE_HEADERS, 8.0)
        ssi_resp = f_ssi.result()
        ent_resp = f_ent.result()

    ssi_candles = _parse_ohlcv_payload(ssi_resp["data"], is_ssi=True) if ssi_resp["ok"] else []
    ent_candles = _parse_ohlcv_payload(ent_resp["data"], is_ssi=False) if ent_resp["ok"] else []

    primary_source = "SSI iBoard Chart API"
    candles = ssi_candles
    if not candles and ent_candles:
        primary_source = "DNSE / Entrade Chart API (Fallback)"
        candles = ent_candles

    if not candles:
        raise RuntimeError(
            f"Không có dữ liệu lịch sử thực từ SSI ({ssi_resp.get('error', '0 bars')}) "
            f"hoặc Entrade ({ent_resp.get('error', '0 bars')}) cho mã {symbol}."
        )

    # Cross-check discrepancy between SSI & Entrade on overlapping dates
    cross_check: Dict[str, Any] = {
        "available": bool(ssi_candles and ent_candles),
        "ssi_count": len(ssi_candles),
        "entrade_count": len(ent_candles),
        "ssi_last_close": ssi_candles[-1]["c"] if ssi_candles else None,
        "ssi_last_time": ssi_candles[-1]["datetime"] if ssi_candles else None,
        "entrade_last_close": ent_candles[-1]["c"] if ent_candles else None,
        "entrade_last_time": ent_candles[-1]["datetime"] if ent_candles else None,
        "diff": None,
        "note": "",
    }
    if ssi_candles and ent_candles:
        # Compare latest overlapping date
        ent_by_date = {b["date"]: b for b in ent_candles}
        matched_diffs = []
        for b in reversed(ssi_candles):
            eb = ent_by_date.get(b["date"])
            if eb is not None:
                matched_diffs.append((b["date"], b["c"], eb["c"], round(b["c"] - eb["c"], 4)))
                break
        if matched_diffs:
            dt_str, s_c, e_c, diff = matched_diffs[0]
            cross_check["overlap_date"] = dt_str
            cross_check["ssi_overlap_close"] = s_c
            cross_check["entrade_overlap_close"] = e_c
            cross_check["diff"] = diff
            cross_check["note"] = (
                f"Khớp hoàn toàn ngày {dt_str}: SSI={s_c:.2f} vs Entrade={e_c:.2f}"
                if abs(diff) < 0.05
                else f"Đối chiếu ngày {dt_str}: SSI={s_c:.2f} vs Entrade={e_c:.2f} (chênh {diff:+.2f})"
            )
    elif ssi_candles and not ent_candles:
        cross_check["note"] = "SSI iBoard trả dữ liệu đầy đủ; Entrade không có dữ liệu cho khung/mã này."

    return {
        "primary_source": primary_source,
        "candles": candles,
        "ssi_proof": {
            "url": ssi_url,
            "ok": ssi_resp["ok"],
            "status": ssi_resp["status"],
            "latency_ms": ssi_resp["latency_ms"],
            "bars": len(ssi_candles),
            "fetched_at": ssi_resp["fetched_at"],
            "error": ssi_resp.get("error"),
        },
        "entrade_proof": {
            "url": ent_url,
            "ok": ent_resp["ok"],
            "status": ent_resp["status"],
            "latency_ms": ent_resp["latency_ms"],
            "bars": len(ent_candles),
            "fetched_at": ent_resp["fetched_at"],
            "error": ent_resp.get("error"),
        },
        "cross_check": cross_check,
    }


def _merge_live_quote_into_candles(
    candles: List[Dict[str, Any]],
    live_quote: Optional[Dict[str, Any]],
    resolution: str,
) -> List[Dict[str, Any]]:
    """
    Ensure the latest daily candle reflects real-time matched price during live trading,
    or append today's live candle if SSI daily history hasn't rolled the bar yet.
    """
    if not live_quote or resolution != "1D":
        return candles

    price = live_quote.get("price") or 0.0
    if price <= 0:
        return candles

    trading_date_raw = str(live_quote.get("trading_date") or "")
    if len(trading_date_raw) == 8 and trading_date_raw.isdigit():
        today_str = f"{trading_date_raw[:4]}-{trading_date_raw[4:6]}-{trading_date_raw[6:8]}"
    else:
        today_str = datetime.datetime.now(VN_TZ).strftime("%Y-%m-%d")

    out = [dict(c) for c in candles]
    o_live = live_quote.get("open") or price
    h_live = live_quote.get("high") or price
    l_live = live_quote.get("low") or price
    v_live = live_quote.get("total_vol") or 0.0

    if out and out[-1]["date"] == today_str:
        last = out[-1]
        last["c"] = round(price, 4)
        if o_live > 0:
            last["o"] = round(o_live, 4)
        last["h"] = round(max(last["h"], h_live, price), 4)
        last["l"] = round(min(last["l"], l_live, price), 4) if l_live > 0 else min(last["l"], price)
        if v_live > 0:
            last["v"] = v_live
        last["datetime"] = live_quote.get("last_update") or f"{today_str} LIVE"
        last["is_live"] = True
    elif not out or today_str > out[-1]["date"]:
        # Only append if the exchange actually traded today (open/matched/vol > 0)
        if (live_quote.get("matched_price") or 0) > 0 or v_live > 0:
            dt_now = datetime.datetime.strptime(today_str + " 09:00", "%Y-%m-%d %H:%M").replace(
                tzinfo=VN_TZ
            )
            out.append(
                {
                    "t": int(dt_now.timestamp()),
                    "date": today_str,
                    "datetime": live_quote.get("last_update") or f"{today_str} LIVE",
                    "o": round(o_live, 4),
                    "h": round(max(h_live, price), 4),
                    "l": round(min(l_live, price) if l_live > 0 else price, 4),
                    "c": round(price, 4),
                    "v": v_live,
                    "is_live": True,
                }
            )
    return out


def extract_y_series(candles: List[Dict[str, Any]], price_field: str = "close") -> List[float]:
    """Extract the dependent variable y (price series) from OHLCV candles."""
    series: List[float] = []
    for bar in candles:
        if price_field == "typical":
            val = (bar["h"] + bar["l"] + bar["c"]) / 3.0
        elif price_field == "hl2":
            val = (bar["h"] + bar["l"]) / 2.0
        elif price_field == "ohlc4":
            val = (bar["o"] + bar["h"] + bar["l"] + bar["c"]) / 4.0
        else:
            val = bar["c"]
        series.append(round(val, 4))
    return series


def compute_linear_regression(y_values: List[float]) -> Dict[str, Any]:
    """
    Compute exact Ordinary Least Squares (OLS) linear regression:
        y_hat = a * x + b
    where x = 0, 1, ..., n - 1 is the discrete time index.
    Returns all intermediate sums, equation strings, goodness-of-fit, and trend line points.
    """
    n = len(y_values)
    if n == 0:
        raise ValueError("Không có dữ liệu để tính phương trình tuyến tính.")

    x_values = list(range(n))
    sum_x = float(sum(x_values))
    sum_y = float(sum(y_values))
    sum_xy = float(sum(x * y for x, y in zip(x_values, y_values)))
    sum_x2 = float(sum(x * x for x in x_values))
    sum_y2 = float(sum(y * y for y in y_values))

    x_bar = sum_x / n
    y_bar = sum_y / n

    s_xx = sum_x2 - (sum_x * sum_x) / n
    s_xy = sum_xy - (sum_x * sum_y) / n
    s_yy = sum_y2 - (sum_y * sum_y) / n

    if n == 1 or abs(s_xx) < 1e-12:
        a = 0.0
        b = y_bar
    else:
        a = s_xy / s_xx
        b = y_bar - a * x_bar

    y_hat = [a * x + b for x in x_values]
    residuals = [y - yh for y, yh in zip(y_values, y_hat)]
    ss_res = sum(r * r for r in residuals)

    if abs(s_yy) < 1e-12:
        r2 = 1.0 if ss_res < 1e-12 else 0.0
        corr_r = 0.0
    else:
        r2 = max(0.0, min(1.0, 1.0 - (ss_res / s_yy)))
        denom = math.sqrt(max(0.0, s_xx * s_yy))
        corr_r = (s_xy / denom) if denom > 1e-12 else 0.0

    std_error = math.sqrt(ss_res / max(1, n - 2)) if n > 2 else 0.0

    sign = "+" if b >= 0 else "-"
    equation_str = f"y = {a:.6f}x {sign} {abs(b):.4f}"
    equation_short = f"y = {a:+.4f}x {sign} {abs(b):.2f}"

    start_hat = b
    end_hat = a * (n - 1) + b
    next_hat = a * n + b
    pct_change_line = ((end_hat - start_hat) / start_hat * 100.0) if start_hat > 0 else 0.0

    last_y = y_values[-1]
    last_residual = last_y - end_hat
    last_residual_pct = (last_residual / end_hat * 100.0) if end_hat > 0 else 0.0

    if a > 0.005:
        trend_label = "Tăng (Uptrend)"
        trend_code = "UP"
    elif a < -0.005:
        trend_label = "Giảm (Downtrend)"
        trend_code = "DOWN"
    else:
        trend_label = "Đi ngang (Sideway)"
        trend_code = "FLAT"

    return {
        "n": n,
        "a": a,
        "b": b,
        "equation": equation_str,
        "equation_short": equation_short,
        "x_bar": x_bar,
        "y_bar": y_bar,
        "sum_x": sum_x,
        "sum_y": sum_y,
        "sum_xy": sum_xy,
        "sum_x2": sum_x2,
        "s_xx": s_xx,
        "s_xy": s_xy,
        "s_yy": s_yy,
        "r_squared": r2,
        "pearson_r": corr_r,
        "std_error": std_error,
        "start_hat": start_hat,
        "end_hat": end_hat,
        "next_hat": next_hat,
        "pct_change_line": pct_change_line,
        "last_actual": last_y,
        "last_residual": last_residual,
        "last_residual_pct": last_residual_pct,
        "trend_label": trend_label,
        "trend_code": trend_code,
        "y_hat": [round(val, 4) for val in y_hat],
        "upper_band": [round(val + std_error, 4) for val in y_hat],
        "lower_band": [round(val - std_error, 4) for val in y_hat],
        "residuals": [round(val, 4) for val in residuals],
    }


def compute_grouped_quartiles(
    y_values: List[float],
    num_groups: Optional[int] = 5,
) -> Dict[str, Any]:
    """
    Compute Grouped Data Statistics (Mẫu số liệu ghép nhóm):
      - Divide price range [y_min, y_max] into k equal-width groups [u_j, u_{j+1})
      - Frequency n_j, relative frequency f_j, cumulative frequency cf_j, midpoint c_j
      - Grouped Mean: x_bar_grouped = sum(n_j * c_j) / n
      - Exact Mean: y_bar_exact = sum(y_i) / n
      - Quartiles Q1, Q2 (Median M_e), Q3 using grouped data formula:
            Q_r = u_m + ((r*n/4 - cf_{m-1}) / n_m) * (u_{m+1} - u_m)
      - Quartile group intervals [u_m, u_{m+1}) AND price-space quartile zones.
    """
    n = len(y_values)
    if n == 0:
        raise ValueError("Không có dữ liệu để tính mẫu số liệu ghép nhóm.")

    y_min = min(y_values)
    y_max = max(y_values)
    exact_mean = sum(y_values) / n

    # Exact ungrouped median & quartiles for reference comparison
    sorted_y = sorted(y_values)

    def _ungrouped_percentile(p: float) -> float:
        if n == 1:
            return sorted_y[0]
        pos = p * (n - 1)
        lo = int(math.floor(pos))
        hi = int(math.ceil(pos))
        frac = pos - lo
        return sorted_y[lo] * (1.0 - frac) + sorted_y[hi] * frac

    exact_q1 = _ungrouped_percentile(0.25)
    exact_q2 = _ungrouped_percentile(0.50)
    exact_q3 = _ungrouped_percentile(0.75)

    # Number of groups k
    if num_groups is None or num_groups <= 0:
        k = max(4, min(10, math.ceil(1.0 + 3.322 * math.log10(max(2, n)))))
    else:
        k = max(3, min(15, int(num_groups)))

    price_span = y_max - y_min
    if price_span < 1e-9:
        # Degenerate flat series: create symmetric small window around constant value
        half_pad = max(0.05, y_min * 0.01)
        u0 = y_min - half_pad
        h = (2.0 * half_pad) / k
    else:
        u0 = y_min
        h = price_span / k

    groups: List[Dict[str, Any]] = []
    cum_freq = 0
    for j in range(k):
        lower = u0 + j * h
        upper = u0 + (j + 1) * h
        midpoint = (lower + upper) / 2.0
        if j < k - 1:
            freq = sum(1 for val in y_values if lower <= val < upper)
        else:
            # Last group includes upper bound [u_k, u_{k+1}]
            freq = sum(1 for val in y_values if lower <= val <= upper + 1e-9)
        cum_freq += freq
        rel_freq = (freq / n) * 100.0
        groups.append(
            {
                "index": j + 1,
                "lower": round(lower, 4),
                "upper": round(upper, 4),
                "label": f"[{lower:.2f}; {upper:.2f}{']' if j == k - 1 else ')'}",
                "midpoint": round(midpoint, 4),
                "freq": freq,
                "rel_freq_pct": round(rel_freq, 2),
                "cum_freq": cum_freq,
                "prev_cum_freq": cum_freq - freq,
                "quartile_tags": [],
            }
        )

    # Grouped Mean
    grouped_mean = sum(g["freq"] * g["midpoint"] for g in groups) / n

    # Variance & Standard Deviation (Grouped)
    grouped_var = sum(g["freq"] * ((g["midpoint"] - grouped_mean) ** 2) for g in groups) / n
    grouped_std = math.sqrt(max(0.0, grouped_var))

    # Grouped Quartiles Q1, Q2 (Median), Q3
    quartile_details: Dict[str, Dict[str, Any]] = {}
    for r, key, title in (
        (1, "Q1", "Tứ phân vị thứ nhất (Q1 - 25%)"),
        (2, "Q2", "Tứ phân vị thứ hai / Trung vị (Q2 = Me - 50%)"),
        (3, "Q3", "Tứ phân vị thứ ba (Q3 - 75%)"),
    ):
        position = (r * n) / 4.0
        target_group = groups[-1]
        for g in groups:
            if g["cum_freq"] >= position - 1e-9:
                target_group = g
                break

        target_group["quartile_tags"].append(key)
        u_m = target_group["lower"]
        u_m1 = target_group["upper"]
        cf_prev = target_group["prev_cum_freq"]
        n_m = target_group["freq"]
        width = u_m1 - u_m

        if n_m > 0:
            q_val = u_m + ((position - cf_prev) / n_m) * width
            formula_step = (
                f"{u_m:.2f} + (({position:.2f} - {cf_prev}) / {n_m}) × {width:.2f} = {q_val:.4f}"
            )
        else:
            q_val = target_group["midpoint"]
            formula_step = f"Nhóm có tần số 0, lấy đại diện = {q_val:.4f}"

        quartile_details[key] = {
            "key": key,
            "title": title,
            "value": round(q_val, 4),
            "position": round(position, 2),
            "group_index": target_group["index"],
            "group_interval": [target_group["lower"], target_group["upper"]],
            "group_label": target_group["label"],
            "cf_prev": cf_prev,
            "n_m": n_m,
            "width": round(width, 4),
            "formula_step": formula_step,
        }

    q1 = quartile_details["Q1"]["value"]
    q2 = quartile_details["Q2"]["value"]
    q3 = quartile_details["Q3"]["value"]
    iqr = round(q3 - q1, 4)

    # Ultra-narrow Q2 equilibrium band around Median Q2 (<= 3% of total price span)
    eff_span = max(0.02, price_span)
    base_delta_q2 = 0.015 * eff_span
    min_gap = min(max(0.0, q2 - q1), max(0.0, q3 - q2))
    if min_gap > 0.01:
        delta_q2 = max(0.001, min(base_delta_q2, 0.25 * min_gap))
    else:
        delta_q2 = max(0.001, base_delta_q2)
    q2_low = round(q2 - delta_q2, 4)
    q2_high = round(q2 + delta_q2, 4)
    q2_half_width = round(delta_q2, 4)

    # Strategic Quantile Zones: Q1 (Buy Accumulation), Ultra-Narrow Q2 (Equilibrium), Q3 (Sell Distribution)
    zones = [
        {
            "id": "Z1",
            "name": "Khoảng Q1 (Vùng Giá Thấp / Mua)",
            "short_name": "Vùng Q1 (Tích lũy Mua)",
            "min": round(y_min, 4),
            "max": q1,
            "width": round(q1 - y_min, 4),
            "count": sum(1 for v in y_values if v <= q1),
            "color": "rgba(16, 185, 129, 0.16)",
            "border_color": "#10b981",
        },
        {
            "id": "Z2",
            "name": "Khoảng Q2 Siêu Hẹp (Cân bằng ±1.5%)",
            "short_name": "Dải Q2 Siêu Hẹp (Me)",
            "min": q2_low,
            "max": q2_high,
            "width": round(q2_high - q2_low, 4),
            "count": sum(1 for v in y_values if q2_low <= v <= q2_high),
            "color": "rgba(245, 158, 11, 0.28)",
            "border_color": "#f59e0b",
        },
        {
            "id": "Z3",
            "name": "Khoảng Q3 (Vùng Giá Cao / Bán)",
            "short_name": "Vùng Q3 (Phân phối Bán)",
            "min": q3,
            "max": round(y_max, 4),
            "width": round(y_max - q3, 4),
            "count": sum(1 for v in y_values if v >= q3),
            "color": "rgba(244, 63, 94, 0.16)",
            "border_color": "#f43f5e",
        },
    ]

    latest_y = y_values[-1]
    if latest_y <= q1:
        current_zone = zones[0]["name"]
        current_zone_short = "Trong Khoảng Q1 (Vùng Mua)"
    elif q2_low <= latest_y <= q2_high:
        current_zone = zones[1]["name"]
        current_zone_short = "Trong Khoảng Q2 Siêu Hẹp (Cân bằng)"
    elif latest_y < q2_low:
        current_zone = "Vùng chuyển tiếp Q1 → Q2 (Dưới Trung vị)"
        current_zone_short = "Dưới Trung vị (Q1 → Q2)"
    elif latest_y < q3:
        current_zone = "Vùng chuyển tiếp Q2 → Q3 (Trên Trung vị)"
        current_zone_short = "Trên Trung vị (Q2 → Q3)"
    else:
        current_zone = zones[2]["name"]
        current_zone_short = "Trong Khoảng Q3 (Vùng Bán)"

    return {
        "n": n,
        "k": k,
        "y_min": round(y_min, 4),
        "y_max": round(y_max, 4),
        "range": round(y_max - y_min, 4),
        "class_width": round(h, 4),
        "groups": groups,
        "grouped_mean": round(grouped_mean, 4),
        "exact_mean": round(exact_mean, 4),
        "grouped_std": round(grouped_std, 4),
        "q1": q1,
        "q2": q2,
        "median": q2,
        "q3": q3,
        "q2_narrow_band": [q2_low, q2_high],
        "q2_half_width": q2_half_width,
        "iqr": iqr,
        "exact_q1": round(exact_q1, 4),
        "exact_q2": round(exact_q2, 4),
        "exact_q3": round(exact_q3, 4),
        "quartile_details": quartile_details,
        "zones": zones,
        "current_price": latest_y,
        "current_zone": current_zone,
        "current_zone_short": current_zone_short,
    }


def _filter_candles_by_days(candles: List[Dict[str, Any]], days: int) -> List[Dict[str, Any]]:
    """Slice candles falling within the trailing `days` calendar days from latest candle/now."""
    if not candles:
        return []
    anchor_ts = max(int(time.time()), candles[-1]["t"])
    cutoff_ts = anchor_ts - days * 86400
    filtered = [c for c in candles if c["t"] >= cutoff_ts]
    # Guarantee at least 2 points if available for regression stability
    if len(filtered) < 2 and len(candles) >= 2:
        return candles[-min(len(candles), max(5, days)):]
    return filtered


def compute_support_resistance(
    candles: List[Dict[str, Any]],
    current_price: float,
) -> Dict[str, Any]:
    """
    Auto-detect Support (S1..S3) and Resistance (R1..R3) price zones & Swing High/Low pivots:
      1. Identify Swing Highs / Swing Lows using adaptive window radius w based on bar count n.
      2. Add period extrema (highest high, lowest low) and Volume Point of Control (VPOC).
      3. Cluster nearby candidate levels within tolerance delta = max(0.05, (H_max - L_min) * 0.015).
      4. Count bar touches and score each cluster's strength (1..100).
      5. Partition clusters around current_price into Supports (<= price) and Resistances (> price).
    """
    n = len(candles)
    if n == 0:
        return {
            "window": 1,
            "tolerance": 0.05,
            "current_price": current_price,
            "supports": [],
            "resistances": [],
            "pivot_points": [],
            "classic_pivots": {},
        }

    highs = [c["h"] for c in candles]
    lows = [c["l"] for c in candles]
    closes = [c["c"] for c in candles]
    vols = [c["v"] for c in candles]

    h_max = max(highs)
    l_min = min(lows)
    span = max(0.05, h_max - l_min)
    tolerance = max(0.05, span * 0.015)

    # Adaptive pivot window radius w
    if n <= 12:
        w = 1
    elif n <= 40:
        w = 2
    elif n <= 140:
        w = 3
    else:
        w = 5

    pivot_points: List[Dict[str, Any]] = []
    candidates: List[Dict[str, Any]] = []

    for i in range(n):
        lo_idx = max(0, i - w)
        hi_idx = min(n - 1, i + w)
        window_h = highs[lo_idx : hi_idx + 1]
        window_l = lows[lo_idx : hi_idx + 1]

        if highs[i] >= max(window_h) - 1e-9:
            pivot_points.append(
                {
                    "x": i,
                    "date": candles[i]["date"],
                    "datetime": candles[i]["datetime"],
                    "price": round(highs[i], 4),
                    "kind": "HIGH",
                }
            )
            candidates.append({"price": highs[i], "weight": 2.0, "kind": "HIGH"})

        if lows[i] <= min(window_l) + 1e-9:
            pivot_points.append(
                {
                    "x": i,
                    "date": candles[i]["date"],
                    "datetime": candles[i]["datetime"],
                    "price": round(lows[i], 4),
                    "kind": "LOW",
                }
            )
            candidates.append({"price": lows[i], "weight": 2.0, "kind": "LOW"})

    # Ensure period highest high, lowest low, and VPOC are represented
    candidates.append({"price": h_max, "weight": 2.5, "kind": "HIGH"})
    candidates.append({"price": l_min, "weight": 2.5, "kind": "LOW"})
    if vols and max(vols) > 0:
        vpoc_idx = max(range(n), key=lambda idx: vols[idx])
        candidates.append({"price": closes[vpoc_idx], "weight": 1.5, "kind": "VPOC"})

    # Cluster nearby candidate prices
    candidates.sort(key=lambda c: c["price"])
    clusters: List[List[Dict[str, Any]]] = []
    for cand in candidates:
        if not clusters:
            clusters.append([cand])
            continue
        cluster_mean = sum(x["price"] for x in clusters[-1]) / len(clusters[-1])
        if abs(cand["price"] - cluster_mean) <= tolerance:
            clusters[-1].append(cand)
        else:
            clusters.append([cand])

    max_vol = max(vols) if vols and max(vols) > 0 else 1.0
    levels: List[Dict[str, Any]] = []
    half_tol = tolerance * 0.55

    for cl in clusters:
        total_w = sum(item["weight"] for item in cl)
        center = sum(item["price"] * item["weight"] for item in cl) / total_w
        zone_low = min(item["price"] for item in cl)
        zone_high = max(item["price"] for item in cl)
        if zone_high - zone_low < tolerance * 0.35:
            zone_low = center - tolerance * 0.25
            zone_high = center + tolerance * 0.25

        # Count touches across all bars (bar wick or body enters [center - half_tol, center + half_tol])
        touches = 0
        touch_vol = 0.0
        last_touch_date = candles[0]["date"]
        for c in candles:
            band_lo = min(zone_low, center - half_tol)
            band_hi = max(zone_high, center + half_tol)
            if c["l"] <= band_hi and c["h"] >= band_lo:
                touches += 1
                touch_vol += c["v"]
                last_touch_date = c["date"]

        pivot_count = len(cl)
        avg_vol_ratio = (touch_vol / max(1, touches)) / max_vol
        raw_score = min(100, int(round(pivot_count * 16 + touches * 8 + avg_vol_ratio * 22)))
        strength_score = max(15, raw_score)
        if strength_score >= 75:
            strength_label = "Rất mạnh"
        elif strength_score >= 50:
            strength_label = "Mạnh"
        else:
            strength_label = "Trung bình"

        dist_pct = ((center - current_price) / current_price * 100.0) if current_price > 0 else 0.0
        levels.append(
            {
                "price": round(center, 4),
                "zone_low": round(zone_low, 4),
                "zone_high": round(zone_high, 4),
                "touches": touches,
                "pivot_hits": pivot_count,
                "last_touch_date": last_touch_date,
                "strength_score": strength_score,
                "strength_label": strength_label,
                "distance_abs": round(center - current_price, 4),
                "distance_pct": round(dist_pct, 2),
            }
        )

    # Classic Floor Pivot Points from last completed/active bar
    ref_bar = candles[-2] if n >= 2 else candles[-1]
    pp = (ref_bar["h"] + ref_bar["l"] + ref_bar["c"]) / 3.0
    classic_pivots = {
        "PP": round(pp, 4),
        "R1": round(2.0 * pp - ref_bar["l"], 4),
        "R2": round(pp + (ref_bar["h"] - ref_bar["l"]), 4),
        "S1": round(2.0 * pp - ref_bar["h"], 4),
        "S2": round(pp - (ref_bar["h"] - ref_bar["l"]), 4),
    }

    supports_raw = [lv for lv in levels if lv["price"] <= current_price + 1e-9]
    resistances_raw = [lv for lv in levels if lv["price"] > current_price + 1e-9]

    # Sort nearest to current_price first
    supports_raw.sort(key=lambda lv: lv["price"], reverse=True)
    resistances_raw.sort(key=lambda lv: lv["price"])

    # Ensure meaningful separation and fallback if one side has fewer than 2 levels
    def _ensure_min_levels(
        chosen: List[Dict[str, Any]], fallback_prices: List[float], is_support: bool
    ) -> List[Dict[str, Any]]:
        filtered: List[Dict[str, Any]] = []
        for lv in chosen:
            if not filtered or abs(lv["price"] - filtered[-1]["price"]) >= tolerance * 0.5:
                filtered.append(lv)
        for fp in fallback_prices:
            if len(filtered) >= 2:
                break
            if is_support and fp > current_price + 1e-9:
                continue
            if not is_support and fp <= current_price + 1e-9:
                continue
            if any(abs(fp - x["price"]) < tolerance * 0.4 for x in filtered):
                continue
            dist_pct = ((fp - current_price) / current_price * 100.0) if current_price > 0 else 0.0
            filtered.append(
                {
                    "price": round(fp, 4),
                    "zone_low": round(fp - tolerance * 0.25, 4),
                    "zone_high": round(fp + tolerance * 0.25, 4),
                    "touches": 1,
                    "pivot_hits": 1,
                    "last_touch_date": candles[-1]["date"],
                    "strength_score": 40,
                    "strength_label": "Pivot chuẩn",
                    "distance_abs": round(fp - current_price, 4),
                    "distance_pct": round(dist_pct, 2),
                }
            )
        if is_support:
            filtered.sort(key=lambda lv: lv["price"], reverse=True)
        else:
            filtered.sort(key=lambda lv: lv["price"])
        return filtered[:3]

    supports = _ensure_min_levels(
        supports_raw, [l_min, classic_pivots["S1"], classic_pivots["S2"]], is_support=True
    )
    resistances = _ensure_min_levels(
        resistances_raw, [h_max, classic_pivots["R1"], classic_pivots["R2"]], is_support=False
    )

    for idx, lv in enumerate(supports, start=1):
        lv["code"] = f"S{idx}"
        lv["type"] = "SUPPORT"
        lv["name"] = f"Hỗ trợ S{idx}"

    for idx, lv in enumerate(resistances, start=1):
        lv["code"] = f"R{idx}"
        lv["type"] = "RESISTANCE"
        lv["name"] = f"Kháng cự R{idx}"

    return {
        "window": w,
        "tolerance": round(tolerance, 4),
        "current_price": round(current_price, 4),
        "period_high": round(h_max, 4),
        "period_low": round(l_min, 4),
        "supports": supports,
        "resistances": resistances,
        "pivot_points": pivot_points,
        "classic_pivots": classic_pivots,
    }


def compute_scientific_signals(
    candles: List[Dict[str, Any]],
    y_values: List[float],
    regression: Dict[str, Any],
    grouped: Dict[str, Any],
    sr: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Scientific & Statistical Confluence Engine for BUY_Q1 and SELL_Q3 Signals:
      1. Linear Regression Residual Z-Score (Ornstein-Uhlenbeck Mean Reversion + Half-Life)
      2. Wilder Momentum RSI (Oversold / Overbought & Divergence)
      3. Candlestick Microstructure CLV (Demand Absorption at Q1 / Supply Rejection at Q3)
      4. Volume Anomaly Z-Score (Volume Price Analysis - VPA)
      5. Support/Resistance Pivot Confluence + ATR(14) Volatility Sizing & VaR 95%
      6. Empirical Bayesian Conditional Probabilities & Half-Kelly Capital Sizing
    """
    n = len(candles)
    q1 = grouped["q1"]
    q2 = grouped["q2"]
    q3 = grouped["q3"]
    iqr = max(0.01, grouped["iqr"])
    q2_band = grouped["q2_narrow_band"]
    std_err = max(0.01, regression["std_error"])
    y_hat = regression["y_hat"]
    residuals = regression["residuals"]

    # 1. Compute Wilder RSI series
    rsi_period = min(14, max(3, n // 2)) if n >= 6 else max(2, n - 1)
    rsi_vals: List[float] = [50.0] * n
    if n >= 3:
        gains = [0.0] * n
        losses = [0.0] * n
        for i in range(1, n):
            diff = candles[i]["c"] - candles[i - 1]["c"]
            gains[i] = max(0.0, diff)
            losses[i] = max(0.0, -diff)

        init_len = min(rsi_period, n - 1)
        avg_g = sum(gains[1 : init_len + 1]) / init_len
        avg_l = sum(losses[1 : init_len + 1]) / init_len
        for i in range(1, init_len + 1):
            g_sub = sum(gains[1 : i + 1]) / i
            l_sub = sum(losses[1 : i + 1]) / i
            if l_sub < 1e-12:
                rsi_vals[i] = 100.0 if g_sub > 0 else 50.0
            else:
                rs = g_sub / l_sub
                rsi_vals[i] = 100.0 - (100.0 / (1.0 + rs))
        for i in range(init_len + 1, n):
            avg_g = (avg_g * (rsi_period - 1) + gains[i]) / rsi_period
            avg_l = (avg_l * (rsi_period - 1) + losses[i]) / rsi_period
            if avg_l < 1e-12:
                rsi_vals[i] = 100.0 if avg_g > 0 else 50.0
            else:
                rs = avg_g / avg_l
                rsi_vals[i] = 100.0 - (100.0 / (1.0 + rs))

    # 2. Compute True Range, ATR, CLV, Volume Z-Score, Regression Z-Score, and Returns
    tr_vals: List[float] = []
    clv_vals: List[float] = []
    z_reg_vals: List[float] = []
    z_vol_vals: List[float] = []
    daily_returns: List[float] = []

    vols = [c["v"] for c in candles]
    for i in range(n):
        c_bar = candles[i]
        if i == 0:
            tr = c_bar["h"] - c_bar["l"]
        else:
            prev_c = candles[i - 1]["c"]
            tr = max(
                c_bar["h"] - c_bar["l"],
                abs(c_bar["h"] - prev_c),
                abs(c_bar["l"] - prev_c),
            )
            if prev_c > 0:
                daily_returns.append((c_bar["c"] - prev_c) / prev_c * 100.0)
        tr_vals.append(tr)

        hl_span = c_bar["h"] - c_bar["l"]
        clv = ((c_bar["c"] - c_bar["l"]) / hl_span) if hl_span > 1e-9 else 0.5
        clv_vals.append(clv)

        z_r = (y_values[i] - y_hat[i]) / std_err
        z_reg_vals.append(z_r)

        win_start = max(0, i - 19)
        v_win = vols[win_start : i + 1]
        v_mean = sum(v_win) / len(v_win)
        v_var = sum((vv - v_mean) ** 2 for vv in v_win) / len(v_win)
        v_std = math.sqrt(v_var)
        z_v = ((c_bar["v"] - v_mean) / v_std) if v_std > 1e-9 else 0.0
        z_vol_vals.append(z_v)

    atr_window = min(14, max(1, n))
    atr_val = sum(tr_vals[-atr_window:]) / atr_window
    atr_val = max(0.02, atr_val)

    # Historical VaR 95% (5th percentile daily return)
    if daily_returns:
        sorted_ret = sorted(daily_returns)
        var_idx = max(0, min(len(sorted_ret) - 1, int(math.floor(0.05 * len(sorted_ret)))))
        var_95_pct = sorted_ret[var_idx]
    else:
        var_95_pct = 0.0

    # Residual Lag-1 Autocorrelation & Ornstein-Uhlenbeck Half-Life
    rho_1 = 0.0
    half_life_days: Optional[float] = None
    if n >= 6:
        r_prev = residuals[:-1]
        r_next = residuals[1:]
        m_prev = sum(r_prev) / len(r_prev)
        m_next = sum(r_next) / len(r_next)
        num = sum((a - m_prev) * (b - m_next) for a, b in zip(r_prev, r_next))
        den = math.sqrt(
            sum((a - m_prev) ** 2 for a in r_prev) * sum((b - m_next) ** 2 for b in r_next)
        )
        if den > 1e-12:
            rho_1 = max(-0.99, min(0.99, num / den))
            if 0.02 < abs(rho_1) < 0.98:
                half_life_days = round(-math.log(2.0) / math.log(abs(rho_1)), 2)

    # Empirical Bayesian Conditional Win Rates in Q1 and Q3
    horizon = min(5, max(2, n // 4)) if n >= 4 else 1
    q1_cases = [i for i in range(n - 1) if y_values[i] <= q1 + 0.02 * iqr]
    q1_wins = [
        1
        for i in q1_cases
        if max(candles[k]["c"] for k in range(i + 1, min(n, i + horizon + 1))) > candles[i]["c"]
    ]
    bayes_p_buy_q1 = round((len(q1_wins) / len(q1_cases) * 100.0), 1) if q1_cases else 50.0

    q3_cases = [i for i in range(n - 1) if y_values[i] >= q3 - 0.02 * iqr]
    q3_wins = [
        1
        for i in q3_cases
        if min(candles[k]["c"] for k in range(i + 1, min(n, i + horizon + 1))) < candles[i]["c"]
    ]
    bayes_p_sell_q3 = round((len(q3_wins) / len(q3_cases) * 100.0), 1) if q3_cases else 50.0

    # 3. Scientific Multi-Factor Scoring for BUY_Q1 & SELL_Q3
    supports = sr.get("supports") or []
    resistances = sr.get("resistances") or []
    sr_tol = max(0.05, sr.get("tolerance") or 0.1)

    raw_buy: List[Dict[str, Any]] = []
    raw_sell: List[Dict[str, Any]] = []

    for i in range(n):
        c_bar = candles[i]
        y_val = y_values[i]
        z_r = z_reg_vals[i]
        rsi = rsi_vals[i]
        clv = clv_vals[i]
        z_v = z_vol_vals[i]
        prev_rsi = rsi_vals[i - 1] if i > 0 else rsi
        prev_low = candles[i - 1]["l"] if i > 0 else c_bar["l"]
        prev_high = candles[i - 1]["h"] if i > 0 else c_bar["h"]

        # --- BUY AT Q1 CANDIDATE ---
        if y_val <= q1 + 0.05 * iqr or c_bar["l"] <= q1:
            score = 0
            reasons: List[str] = []
            # F1: Quartile Q1 & Support confluence (max 30)
            if y_val <= q1:
                score += 25
                reasons.append(f"Giá y={y_val:.2f} ≤ Q1({q1:.2f})")
            else:
                score += 18
                reasons.append(f"Chạm biên dưới Q1({q1:.2f})")
            if any(abs(c_bar["l"] - s["price"]) <= sr_tol * 1.5 for s in supports):
                score += 5
                reasons.append("Trùng vùng Hỗ trợ Pivot")

            # F2: Linear Regression Z-score undervaluation (max 25)
            if z_r <= -1.0:
                score += 25
                reasons.append(f"Z_reg={z_r:.2f}σ (quá lệch dưới ŷ)")
            elif z_r <= -0.3:
                score += 18
                reasons.append(f"Z_reg={z_r:.2f}σ (chiết khấu dưới ŷ)")
            elif y_val <= y_hat[i]:
                score += 10
                reasons.append("Dưới đường tuyến tính ŷ")

            # F3: RSI Oversold / Momentum turn (max 20)
            if rsi <= 35.0:
                score += 20
                reasons.append(f"RSI={rsi:.1f} (Quá bán)")
            elif rsi <= 45.0:
                score += 14
                reasons.append(f"RSI={rsi:.1f} (Vùng thấp)")
            elif rsi > prev_rsi and i > 0:
                score += 10
                reasons.append(f"RSI đảo chiều tăng ({prev_rsi:.1f}→{rsi:.1f})")

            # F4: Microstructure Demand Absorption & VPA (max 25)
            body_bull = c_bar["c"] >= c_bar["o"]
            lower_wick = min(c_bar["o"], c_bar["c"]) - c_bar["l"]
            hl = max(0.01, c_bar["h"] - c_bar["l"])
            if clv >= 0.55 or body_bull:
                score += 15
                reasons.append(f"Hấp thụ cầu CLV={clv:.2f}")
            if lower_wick / hl >= 0.35 or z_v >= 0.8:
                score += 10
                reasons.append(
                    f"Rút chân dưới / KL Z={z_v:+.2f}σ" if z_v >= 0.8 else "Nến rút chân cầu"
                )

            confirm_buy = clv >= 0.45 or body_bull or (i > 0 and c_bar["l"] <= prev_low)
            if score >= 60 and confirm_buy:
                fwd_idx3 = min(n - 1, i + 3)
                fwd_idx5 = min(n - 1, i + 5)
                fwd_max3 = max(candles[k]["c"] for k in range(i + 1, fwd_idx3 + 1)) if i < n - 1 else c_bar["c"]
                fwd_ret5 = ((candles[fwd_idx5]["c"] - c_bar["c"]) / c_bar["c"] * 100.0) if (i < n - 1 and c_bar["c"] > 0) else 0.0
                fwd_peak3 = ((fwd_max3 - c_bar["c"]) / c_bar["c"] * 100.0) if (i < n - 1 and c_bar["c"] > 0) else 0.0
                raw_buy.append(
                    {
                        "type": "BUY_Q1",
                        "label": "MUA Q1",
                        "x": i,
                        "date": c_bar["date"],
                        "datetime": c_bar["datetime"],
                        "price": round(c_bar["c"], 4),
                        "low": round(c_bar["l"], 4),
                        "high": round(c_bar["h"], 4),
                        "score": min(100, score),
                        "z_reg": round(z_r, 2),
                        "rsi": round(rsi, 1),
                        "clv": round(clv, 2),
                        "z_vol": round(z_v, 2),
                        "fwd_3d_pct": round(fwd_peak3, 2),
                        "fwd_5d_pct": round(fwd_ret5, 2),
                        "is_evaluated": i < n - 1,
                        "reasons": reasons,
                    }
                )

        # --- SELL AT Q3 CANDIDATE ---
        if y_val >= q3 - 0.05 * iqr or c_bar["h"] >= q3:
            score = 0
            reasons = []
            # F1: Quartile Q3 & Resistance confluence (max 30)
            if y_val >= q3:
                score += 25
                reasons.append(f"Giá y={y_val:.2f} ≥ Q3({q3:.2f})")
            else:
                score += 18
                reasons.append(f"Chạm biên trên Q3({q3:.2f})")
            if any(abs(c_bar["h"] - r_lv["price"]) <= sr_tol * 1.5 for r_lv in resistances):
                score += 5
                reasons.append("Trùng vùng Kháng cự Pivot")

            # F2: Linear Regression Z-score overvaluation (max 25)
            if z_r >= 1.0:
                score += 25
                reasons.append(f"Z_reg=+{z_r:.2f}σ (vượt quá xa ŷ)")
            elif z_r >= 0.3:
                score += 18
                reasons.append(f"Z_reg=+{z_r:.2f}σ (cao hơn ŷ)")
            elif y_val >= y_hat[i]:
                score += 10
                reasons.append("Trên đường tuyến tính ŷ")

            # F3: RSI Overbought / Momentum fade (max 20)
            if rsi >= 65.0:
                score += 20
                reasons.append(f"RSI={rsi:.1f} (Quá mua)")
            elif rsi >= 55.0:
                score += 14
                reasons.append(f"RSI={rsi:.1f} (Vùng cao)")
            elif rsi < prev_rsi and i > 0:
                score += 10
                reasons.append(f"RSI suy yếu ({prev_rsi:.1f}→{rsi:.1f})")

            # F4: Microstructure Supply Rejection & VPA (max 25)
            body_bear = c_bar["c"] <= c_bar["o"]
            upper_wick = c_bar["h"] - max(c_bar["o"], c_bar["c"])
            hl = max(0.01, c_bar["h"] - c_bar["l"])
            if clv <= 0.45 or body_bear:
                score += 15
                reasons.append(f"Áp lực cung CLV={clv:.2f}")
            if upper_wick / hl >= 0.35 or z_v >= 0.8:
                score += 10
                reasons.append(
                    f"Cụm cung / KL Z={z_v:+.2f}σ" if z_v >= 0.8 else "Râu nến từ chối đỉnh"
                )

            confirm_sell = clv <= 0.55 or body_bear or (i > 0 and c_bar["h"] >= prev_high)
            if score >= 60 and confirm_sell:
                fwd_idx3 = min(n - 1, i + 3)
                fwd_idx5 = min(n - 1, i + 5)
                fwd_min3 = min(candles[k]["c"] for k in range(i + 1, fwd_idx3 + 1)) if i < n - 1 else c_bar["c"]
                fwd_ret5 = ((candles[fwd_idx5]["c"] - c_bar["c"]) / c_bar["c"] * 100.0) if (i < n - 1 and c_bar["c"] > 0) else 0.0
                fwd_drop3 = ((fwd_min3 - c_bar["c"]) / c_bar["c"] * 100.0) if (i < n - 1 and c_bar["c"] > 0) else 0.0
                raw_sell.append(
                    {
                        "type": "SELL_Q3",
                        "label": "BÁN Q3",
                        "x": i,
                        "date": c_bar["date"],
                        "datetime": c_bar["datetime"],
                        "price": round(c_bar["c"], 4),
                        "low": round(c_bar["l"], 4),
                        "high": round(c_bar["h"], 4),
                        "score": min(100, score),
                        "z_reg": round(z_r, 2),
                        "rsi": round(rsi, 1),
                        "clv": round(clv, 2),
                        "z_vol": round(z_v, 2),
                        "fwd_3d_pct": round(fwd_drop3, 2),
                        "fwd_5d_pct": round(fwd_ret5, 2),
                        "is_evaluated": i < n - 1,
                        "reasons": reasons,
                    }
                )

    # Cluster Non-Maximum Suppression to keep cleanest peak/trough signals
    cluster_gap = max(2, n // 18)

    def _nms(items: List[Dict[str, Any]], is_buy: bool) -> List[Dict[str, Any]]:
        if not items:
            return []
        kept: List[Dict[str, Any]] = []
        for item in items:
            if not kept or (item["x"] - kept[-1]["x"]) > cluster_gap:
                kept.append(item)
            else:
                prev = kept[-1]
                better = (
                    (item["score"], -item["price"]) > (prev["score"], -prev["price"])
                    if is_buy
                    else (item["score"], item["price"]) > (prev["score"], prev["price"])
                )
                if better:
                    kept[-1] = item
        return kept

    buy_signals = _nms(raw_buy, is_buy=True)
    sell_signals = _nms(raw_sell, is_buy=False)
    all_signals = sorted(buy_signals + sell_signals, key=lambda s: s["x"])

    # Backtest Win Rates for triggered signals
    eval_buys = [s for s in buy_signals if s["is_evaluated"]]
    buy_win_count = sum(1 for s in eval_buys if s["fwd_3d_pct"] > 0 or s["fwd_5d_pct"] > 0)
    buy_win_rate = round((buy_win_count / len(eval_buys) * 100.0), 1) if eval_buys else bayes_p_buy_q1

    eval_sells = [s for s in sell_signals if s["is_evaluated"]]
    sell_win_count = sum(1 for s in eval_sells if s["fwd_3d_pct"] < 0 or s["fwd_5d_pct"] < 0)
    sell_win_rate = round((sell_win_count / len(eval_sells) * 100.0), 1) if eval_sells else bayes_p_sell_q3

    # Current Bar Scientific Trade Plan
    cur_price = y_values[-1]
    cur_z_reg = z_reg_vals[-1]
    cur_rsi = rsi_vals[-1]
    cur_clv = clv_vals[-1]
    cur_z_vol = z_vol_vals[-1]

    optimal_buy = round(min(q1, max(grouped["y_min"], y_hat[-1] - 0.5 * std_err)), 2)
    stop_loss = round(max(0.1, min(grouped["y_min"], q1) - 1.5 * atr_val), 2)
    risk_unit = max(0.1, optimal_buy - stop_loss)
    reward_unit = max(0.1, q3 - optimal_buy)
    risk_reward = round(reward_unit / risk_unit, 2)

    p_win = max(0.35, min(0.85, buy_win_rate / 100.0))
    full_kelly = p_win - ((1.0 - p_win) / max(0.5, risk_reward))
    half_kelly_pct = round(max(0.0, min(35.0, full_kelly * 0.5 * 100.0)), 1)

    if cur_price <= q1 and cur_z_reg <= -0.2:
        current_stance = "VÙNG TÍCH LŨY MUA Q1 (Lệch thấp khoa học)"
        stance_code = "BUY_ZONE"
    elif cur_price >= q3 and cur_z_reg >= 0.2:
        current_stance = "VÙNG PHÂN PHỐI BÁN Q3 (Lệch cao quá mức)"
        stance_code = "SELL_ZONE"
    elif q2_band[0] <= cur_price <= q2_band[1]:
        current_stance = "TRONG KHOẢNG Q2 SIÊU HẸP (Cân bằng Trung vị — Quan sát)"
        stance_code = "NEUTRAL_Q2"
    elif cur_price < q2_band[0]:
        current_stance = "DƯỚI TRUNG VỊ Q2 (Chờ hồi về Q1 hoặc vượt Q2)"
        stance_code = "HOLD_LOW"
    else:
        current_stance = "TRÊN TRUNG VỊ Q2 (Hướng lên vùng chốt lời Q3)"
        stance_code = "HOLD_HIGH"

    # 6 Scientific & Probabilistic Methods Research Summary
    methods_research = [
        {
            "id": "M1",
            "title": "1. Hồi quy Tuyến tính & Z-Score Phần dư (OLS + Ornstein-Uhlenbeck)",
            "formula": "Z_reg = (y - ŷ) / s_e ;  τ₁/₂ = -ln(2) / ln|ρ₁|",
            "metric_text": (
                f"Z_reg hiện tại = {cur_z_reg:+.2f}σ (s_e = {std_err:.2f}), "
                f"Tự tương quan ρ₁ = {rho_1:+.2f}"
                + (f", Chu kỳ hồi quy τ₁/₂ ≈ {half_life_days} phiên" if half_life_days else "")
            ),
            "rule": "Mua khi Z_reg ≤ -1.0σ trong vùng Q1; Bán khi Z_reg ≥ +1.0σ trong vùng Q3.",
        },
        {
            "id": "M2",
            "title": "2. Phân vị Ghép nhóm & Dải Cân bằng Siêu Hẹp Q2",
            "formula": "Q_r = u_m + ((r·n/4 - cf₋₁)/n_m)·h ;  Q2 ∈ [Me - δ, Me + δ]",
            "metric_text": (
                f"Q1 = {q1:.2f} (Mua), Dải Q2 siêu hẹp = [{q2_band[0]:.2f}; {q2_band[1]:.2f}] "
                f"(rộng {q2_band[1] - q2_band[0]:.2f}), Q3 = {q3:.2f} (Bán)"
            ),
            "rule": "Khoảng Q2 chỉ rộng ±1.5% biên độ đóng vai trò tâm hút giá; Mua ở vùng 25% thấp Q1, chốt ở Q2 & Q3.",
        },
        {
            "id": "M3",
            "title": "3. Động lượng Wilder RSI & Xác nhận Đảo chiều",
            "formula": f"RSI({rsi_period}) = 100 - 100 / (1 + AvgGain / AvgLoss)",
            "metric_text": f"RSI({rsi_period}) hiện tại = {cur_rsi:.1f} (Quá bán < 35 | Quá mua > 65)",
            "rule": "Chỉ bắt đáy Q1 khi RSI quá bán/bắt đầu ngóc lên; chỉ bán Q3 khi RSI quá mua hoặc suy yếu.",
        },
        {
            "id": "M4",
            "title": "4. Vi cấu trúc Nến CLV & Dòng tiền Khối lượng VPA (Z_vol)",
            "formula": "CLV = (C - L) / (H - L) ;  Z_vol = (V - μ_20) / σ_20",
            "metric_text": f"Phiên hiện tại: CLV = {cur_clv:.2f}, Z-Score Khối lượng = {cur_z_vol:+.2f}σ",
            "rule": "CLV ≥ 0.55 tại Q1 xác nhận lực cầu hấp thụ (rút chân); CLV ≤ 0.45 tại Q3 xác nhận lực cung bán ra.",
        },
        {
            "id": "M5",
            "title": "5. Xác suất Có điều kiện Bayes & Kiểm chứng Thực nghiệm",
            "formula": "P(Tăng | y ∈ Q1) & P(Giảm | y ∈ Q3) qua khung dữ liệu thực",
            "metric_text": (
                f"P(Tăng sau {horizon} phiên | Q1) = {bayes_p_buy_q1:.1f}% • "
                f"P(Điều chỉnh | Q3) = {bayes_p_sell_q3:.1f}% • Winrate tín hiệu Q1: {buy_win_rate:.1f}%"
            ),
            "rule": "Dùng xác suất thực nghiệm của chính mã cổ phiếu để loại bỏ cảm tính khi chọn điểm vào/ra.",
        },
        {
            "id": "M6",
            "title": "6. Quản trị Rủi ro ATR(14), VaR 95% & Công thức Kelly (Half-Kelly)",
            "formula": "SL = Q1 - 1.5·ATR ;  f* = 0.5 · [p - (1-p)/R:R]",
            "metric_text": (
                f"ATR({atr_window}) = {atr_val:.2f}, VaR 95% ngày = {var_95_pct:.2f}%, "
                f"R/R (Q1→Q3) = 1:{risk_reward:.2f}, Half-Kelly = {half_kelly_pct:.1f}% NAV"
            ),
            "rule": "Đặt cắt lỗ dưới 1.5×ATR tránh quét nhiễu và phân bổ vốn theo công thức Half-Kelly tối ưu tăng trưởng.",
        },
    ]

    return {
        "buy_signals": buy_signals,
        "sell_signals": sell_signals,
        "signals": all_signals,
        "stats": {
            "buy_count": len(buy_signals),
            "sell_count": len(sell_signals),
            "buy_win_rate_pct": buy_win_rate,
            "sell_win_rate_pct": sell_win_rate,
            "bayes_p_buy_q1": bayes_p_buy_q1,
            "bayes_p_sell_q3": bayes_p_sell_q3,
            "horizon_bars": horizon,
            "cur_z_reg": round(cur_z_reg, 2),
            "cur_rsi": round(cur_rsi, 1),
            "cur_clv": round(cur_clv, 2),
            "cur_z_vol": round(cur_z_vol, 2),
            "atr": round(atr_val, 3),
            "var_95_pct": round(var_95_pct, 2),
            "residual_autocorr": round(rho_1, 3),
            "half_life_days": half_life_days,
        },
        "trade_plan": {
            "stance": current_stance,
            "stance_code": stance_code,
            "buy_zone": [grouped["y_min"], q1],
            "optimal_buy": optimal_buy,
            "stop_loss": stop_loss,
            "target_q2_narrow": q2_band,
            "target_q3_zone": [q3, grouped["y_max"]],
            "risk_reward": risk_reward,
            "half_kelly_pct": half_kelly_pct,
        },
        "methods_research": methods_research,
    }


def fetch_full_listing_candles(symbol: str, force_refresh: bool = False) -> Dict[str, Any]:
    """Fetch ALL daily historical bars from the ticker's listing day (cached 6h)."""
    sym = symbol.upper().strip()
    now = time.time()
    if not force_refresh:
        with _FULL_LISTING_LOCK:
            cached = _FULL_LISTING_CACHE.get(sym)
            if cached and (now - cached[0]) < _FULL_LISTING_TTL:
                return cached[1]
    now_ts = int(now) + 3600
    hist = fetch_ohlcv_with_proof(sym, "1D", 946684800, now_ts)
    with _FULL_LISTING_LOCK:
        _FULL_LISTING_CACHE[sym] = (now, hist)
    return hist


def analyze_stock(
    symbol: str,
    timeframe: str = "1M",
    resolution: str = "AUTO",
    num_groups: int = 5,
    price_field: str = "close",
    anchor_date: Optional[str] = None,
    force_retrain: bool = False,
) -> Dict[str, Any]:
    """
    Full live quant analysis for a VN100 symbol:
      1. Live quote & orderbook from SSI VN100 board
      2. Real historical OHLCV (up to 5Y) + multi-timeframe linear regression (1W, 2W, 1M, 3M, 6M, 1Y)
      3. Active timeframe detailed linear equation y = ax + b + grouped quartile statistics (Q1, Q2, Q3, Median, Mean)
      4. Advanced Quantitative Forecasting & Econometric Suite:
         GARCH(1,1), EGARCH(1,1) Student-t, GJR-GARCH(1,1), GBM Monte Carlo, ARIMA-GARCH, LSTM,
         ADF Stationarity Test, ARCH-LM Test, Kupiec POF Backtest, Walk-Forward Matrix, and
         Historical Time-Machine Cutoff Verification (e.g. Q1 2024 -> April 2024+ 1W, 2W, 1M).
      5. Full API proof & cross-check metadata.
    """
    symbol = symbol.upper().strip()
    tf = timeframe.upper().strip()
    if tf not in TIMEFRAME_CONFIG:
        tf = "1M"

    res = resolution.strip()
    if res.upper() == "AUTO" or res not in ("1D", "60", "15", "1"):
        res = TIMEFRAME_CONFIG[tf]["auto_res"]

    cache_key = (symbol, tf, res, int(num_groups), price_field, anchor_date)
    now_epoch = time.time()
    if not force_retrain:
        with _ANALYSIS_CACHE_LOCK:
            cached = _ANALYSIS_CACHE.get(cache_key)
            if cached and (now_epoch - cached[0]) < _ANALYSIS_CACHE_TTL:
                return cached[1]

    # Step 1: Fetch VN100 live board, 5-year daily candles, live Fundamentals & VN News concurrently
    now_ts = int(time.time()) + 3600
    five_years_sec = 5 * 365 * 86400
    if res == "1D":
        from_ts = now_ts - five_years_sec
    elif res == "60":
        from_ts = now_ts - max(14, TIMEFRAME_CONFIG[tf]["fetch_days"]) * 86400
    elif res == "15":
        from_ts = now_ts - min(30, max(10, TIMEFRAME_CONFIG[tf]["fetch_days"])) * 86400
    else:
        from_ts = now_ts - 7 * 86400

    with ThreadPoolExecutor(max_workers=6) as pool:
        f_board = pool.submit(fetch_vn100_board)
        f_hist = pool.submit(fetch_ohlcv_with_proof, symbol, res, from_ts, now_ts)
        f_daily_all = (
            None
            if res == "1D"
            else pool.submit(fetch_ohlcv_with_proof, symbol, "1D", now_ts - five_years_sec, now_ts)
        )
        f_full = pool.submit(fetch_full_listing_candles, symbol)
        f_fund = pool.submit(quant_intelligence.fetch_fundamental_analysis, symbol, force_retrain)
        f_news = pool.submit(news_hub.get_ticker_news_context, symbol, force_retrain)

        board_data = f_board.result()
        hist_data = f_hist.result()
        daily_all_data = f_daily_all.result() if f_daily_all is not None else hist_data
        try:
            full_list_data = f_full.result(timeout=8.0)
        except Exception:
            full_list_data = daily_all_data
        try:
            fundamentals_data = f_fund.result(timeout=6.0)
        except Exception:
            fundamentals_data = {"available": False, "symbol": symbol, "fundamental_score": 52.0}
        try:
            news_ctx_data = f_news.result(timeout=6.0)
        except Exception:
            news_ctx_data = {"symbol": symbol, "news_score_0_100": 50.0, "sentiment_avg": 0.0, "articles": [], "catalysts": []}

    news_hub.set_priority_symbols([symbol])
    quote = next((s for s in board_data["stocks"] if s["symbol"] == symbol), None)
    if quote is None:
        # Fallback if user somehow passed another valid HOSE/VN100 symbol not found in list
        raise ValueError(f"Mã {symbol} không nằm trong rổ VN100 hiện tại.")

    # Merge real-time quote into daily bars
    all_daily_candles = _merge_live_quote_into_candles(daily_all_data["candles"], quote, "1D")
    full_listing_candles = _merge_live_quote_into_candles(
        full_list_data.get("candles") or daily_all_data["candles"], quote, "1D"
    )
    active_all_candles = (
        all_daily_candles if res == "1D" else hist_data["candles"]
    )

    # Filter active timeframe candles
    tf_days = TIMEFRAME_CONFIG[tf]["days"]
    active_candles = _filter_candles_by_days(active_all_candles, tf_days)
    for idx, bar in enumerate(active_candles):
        bar["x"] = idx

    y_series = extract_y_series(active_candles, price_field=price_field)
    regression = compute_linear_regression(y_series)
    grouped = compute_grouped_quartiles(y_series, num_groups=num_groups)
    current_ref_price = quote["price"] if (quote and quote.get("price")) else y_series[-1]
    support_resistance = compute_support_resistance(active_candles, current_price=current_ref_price)
    scientific_signals = compute_scientific_signals(
        active_candles, y_series, regression, grouped, support_resistance
    )

    # Compute Advanced Quantitative Forecasting & Econometric Backtest Suite
    quant_forecast_suite = quant_models.compute_quant_forecast_suite(
        active_candles=active_candles,
        all_daily_candles=all_daily_candles,
        timeframe=tf,
        anchor_date=anchor_date,
    )

    # Compute 20-Indicator Full-History Backtest, 6-Stage Funnel & Risk-Profile Buy/Sell Zones
    indicator_funnel_suite = indicator_funnel.compute_indicator_funnel_suite(
        active_candles=active_candles,
        all_daily_candles=all_daily_candles,
        current_price=current_ref_price,
        regression=regression,
        grouped=grouped,
        support_resistance=support_resistance,
        scientific_signals=scientific_signals,
        quant_forecast_suite=quant_forecast_suite,
    )

    # Compute Self-Training Meta-Model, Correlations, Auto-Trendlines & 1-Decimal Order Ladders
    intel_suite = quant_intelligence.run_full_intelligence_suite(
        symbol=symbol,
        active_candles=active_candles,
        all_daily_candles=all_daily_candles,
        current_price=current_ref_price,
        quote=quote,
        regression=regression,
        grouped=grouped,
        support_resistance=support_resistance,
        quant_models_suite=quant_forecast_suite,
        indicator_funnel_suite=indicator_funnel_suite,
        fundamentals=fundamentals_data,
        news_ctx=news_ctx_data,
        force_retrain=force_retrain,
    )

    # Guarantee non-empty finite Future Forecast Cone trajectory
    cone = quant_forecast_suite.get("forecast_cone_63d")
    if not isinstance(cone, list) or len(cone) == 0:
        ext1m = ((quant_forecast_suite.get("extended_forecasts") or {}).get("1M") or {}).get("ensemble") or {}
        exp_c = float(ext1m.get("expected_close") or current_ref_price)
        b68 = ext1m.get("band_68") or [current_ref_price * 0.96, current_ref_price * 1.04]
        b95 = ext1m.get("band_95") or [current_ref_price * 0.92, current_ref_price * 1.08]
        cone = []
        for s_day in range(1, 22):
            frac = s_day / 21.0
            sq = math.sqrt(frac)
            mid = current_ref_price + (exp_c - current_ref_price) * frac
            cone.append({
                "step": s_day,
                "ensemble": round(mid, 3),
                "gbm": round(mid, 3),
                "arima": round(mid, 3),
                "lstm": round(mid, 3),
                "ols": round(mid, 3),
                "low_68": round(mid - (mid - float(b68[0])) * sq, 3),
                "high_68": round(mid + (float(b68[1]) - mid) * sq, 3),
                "low_95": round(mid - (mid - float(b95[0])) * sq, 3),
                "high_95": round(mid + (float(b95[1]) - mid) * sq, 3),
            })
        quant_forecast_suite["forecast_cone_63d"] = cone

    # Compute chart-aligned technical & sentiment series + mega full-listing self-trained model
    eco_vols = (quant_forecast_suite.get("econometric_pipeline") or {}).get("step3_volatility_models") or {}
    eg_ann_vol = (eco_vols.get("egarch11") or {}).get("next_vol_annual_pct")
    chart_indicators = indicator_funnel.build_chart_indicator_arrays(
        all_daily_candles=all_daily_candles,
        active_candles=active_candles,
        resolution=res,
        egarch_vol_annual_pct=eg_ann_vol,
    )
    mega_model_res = mega_quant_trainer.train_mega_model(
        symbol=symbol,
        full_candles=full_listing_candles,
        trade_ladder=intel_suite["trade_ladder"],
        force_retrain=force_retrain,
    )

    # Compute summary Linear Equations for all 6 timeframes (1W, 2W, 1M, 3M, 6M, 1Y)
    multi_timeframe: Dict[str, Any] = {}
    for tf_key, cfg in TIMEFRAME_CONFIG.items():
        sub_candles = _filter_candles_by_days(all_daily_candles, cfg["days"])
        sub_y = extract_y_series(sub_candles, price_field=price_field)
        sub_reg = compute_linear_regression(sub_y)
        sub_grp = compute_grouped_quartiles(sub_y, num_groups=num_groups)

        # Map each daily bar onto the active chart index range if active resolution is 1D
        line_overlay: List[Dict[str, Any]] = []
        if res == "1D" and sub_candles:
            date_to_x = {b["date"]: b["x"] for b in active_candles}
            for i_sub, sb in enumerate(sub_candles):
                if sb["date"] in date_to_x:
                    line_overlay.append(
                        {"x": date_to_x[sb["date"]], "y_hat": sub_reg["y_hat"][i_sub]}
                    )

        multi_timeframe[tf_key] = {
            "timeframe": tf_key,
            "label": cfg["label"],
            "days": cfg["days"],
            "n": sub_reg["n"],
            "start_date": sub_candles[0]["date"] if sub_candles else "",
            "end_date": sub_candles[-1]["date"] if sub_candles else "",
            "a": sub_reg["a"],
            "b": sub_reg["b"],
            "equation": sub_reg["equation"],
            "equation_short": sub_reg["equation_short"],
            "r_squared": sub_reg["r_squared"],
            "pearson_r": sub_reg["pearson_r"],
            "trend_label": sub_reg["trend_label"],
            "trend_code": sub_reg["trend_code"],
            "pct_change_line": sub_reg["pct_change_line"],
            "next_hat": sub_reg["next_hat"],
            "q1": sub_grp["q1"],
            "q2": sub_grp["q2"],
            "q3": sub_grp["q3"],
            "grouped_mean": sub_grp["grouped_mean"],
            "exact_mean": sub_grp["exact_mean"],
            "line_overlay": line_overlay,
        }

    # Build enriched observations list (x_i, t_i, y_i, y_hat_i, residual_i)
    observations = []
    for i, bar in enumerate(active_candles):
        observations.append(
            {
                "x": i,
                "date": bar["date"],
                "datetime": bar["datetime"],
                "o": bar["o"],
                "h": bar["h"],
                "l": bar["l"],
                "c": bar["c"],
                "y": y_series[i],
                "v": bar["v"],
                "y_hat": regression["y_hat"][i],
                "residual": regression["residuals"][i],
                "is_live": bool(bar.get("is_live", False)),
            }
        )

    result = {
        "symbol": symbol,
        "timeframe": tf,
        "timeframe_label": TIMEFRAME_CONFIG[tf]["label"],
        "resolution": res,
        "price_field": price_field,
        "num_groups": grouped["k"],
        "generated_at": datetime.datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S"),
        "quote": quote,
        "observations": observations,
        "regression": regression,
        "grouped_stats": grouped,
        "support_resistance": support_resistance,
        "scientific_signals": scientific_signals,
        "quant_models": quant_forecast_suite,
        "indicator_funnel": indicator_funnel_suite,
        "chart_indicators": chart_indicators,
        "mega_model": mega_model_res,
        "fundamentals": intel_suite["fundamentals"],
        "trendlines": intel_suite["trendlines"],
        "news_context": intel_suite["news_context"],
        "intelligence": intel_suite["intelligence"],
        "trade_ladder": intel_suite["trade_ladder"],
        "multi_timeframe": multi_timeframe,
        "proof": {
            "board_api": board_data["proof"],
            "primary_history_source": hist_data["primary_source"],
            "ssi_history": hist_data["ssi_proof"],
            "entrade_history": hist_data["entrade_proof"],
            "cross_check": hist_data["cross_check"],
        },
    }
    with _ANALYSIS_CACHE_LOCK:
        _ANALYSIS_CACHE[cache_key] = (time.time(), result)
    return result


def retrain_stock_model(symbol: str, timeframe: str = "1Y") -> Dict[str, Any]:
    """Invalidate cache for `symbol` and force fresh chronological self-training."""
    sym = symbol.upper().strip()
    with _ANALYSIS_CACHE_LOCK:
        for k in [ck for ck in _ANALYSIS_CACHE if ck[0] == sym]:
            _ANALYSIS_CACHE.pop(k, None)
    return analyze_stock(symbol=sym, timeframe=timeframe, resolution="1D", force_retrain=True)


def run_mega_train(symbol: str, force: bool = True) -> Dict[str, Any]:
    """Force-run 60,000+ trial 6-stage Mega Model training across entire listing history."""
    sym = symbol.upper().strip()
    board = fetch_vn100_board()
    quote = next((s for s in board["stocks"] if s["symbol"] == sym), None)
    hist = fetch_full_listing_candles(sym, force_refresh=False)
    full_candles = _merge_live_quote_into_candles(hist["candles"], quote, "1D") if quote else hist["candles"]
    res = mega_quant_trainer.train_mega_model(symbol=sym, full_candles=full_candles, force_retrain=force)
    with _ANALYSIS_CACHE_LOCK:
        for k in [ck for ck in _ANALYSIS_CACHE if ck[0] == sym]:
            _ANALYSIS_CACHE.pop(k, None)
    return res


def analyze_portfolio(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Compute real-time portfolio P&L, funnel validation and future NAV projections."""
    return indicator_funnel.analyze_portfolio_holdings(
        payload=payload,
        analyze_fn=analyze_stock,
        board_fn=fetch_vn100_board,
    )


def run_full_listing_test(symbol: str) -> Dict[str, Any]:
    """Test every forecasting model on the symbol's ENTIRE listed history (from first trading day)."""
    symbol = symbol.upper().strip()
    hist = fetch_full_listing_candles(symbol)
    candles = hist["candles"]
    t0 = time.perf_counter()
    res = quant_models.run_full_listing_test(candles)
    res["symbol"] = symbol
    res["history_source"] = hist["primary_source"]
    res["compute_seconds"] = round(time.perf_counter() - t0, 1)
    return res


def run_time_machine_backtest(
    symbol: str,
    train_timeframe: str = "3M",
    anchor_date: str = "2024-03-31",
) -> Dict[str, Any]:
    """
    Run Historical Cutoff / Time-Machine Forecast & Backtest across the ticker's FULL listing history.
    """
    symbol = symbol.upper().strip()
    hist_data = fetch_full_listing_candles(symbol)
    candles = hist_data["candles"]
    res = quant_models.run_historical_cutoff_forecast(
        all_daily_candles=candles,
        train_timeframe=train_timeframe,
        anchor_date=anchor_date,
    )
    return {
        "symbol": symbol,
        "history_source": hist_data["primary_source"],
        "total_daily_bars": len(candles),
        "backtest": res,
    }
