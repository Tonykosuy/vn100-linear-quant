"""
Unified Serverless CLI Orchestrator for VN100 Quant 24/7 Cloud Automation.

Modes:
  - morning         : Morning Newspaper (Portfolio news, VN100, VN Macro, International + thumbnails) + ATO Watchlist
  - intraday        : 15-min Market Crash/Rally + Portfolio Price/News + Full VN100 <=5% Buy-Zone Radar
  - eod             : End-of-Day Portfolio P&L + Buy/Sell Ladders + Full VN100 <=5% Buy Analysis + 8-Law Crash Audit
  - regime-backtest : 5-Year VN-Index Historical Calibration of Early Crash & Follow-Through Rally Laws

Safety:
  - Defaults to `--dry-run` (writes HTML preview to data/previews/ without sending emails).
  - Pass `--send` explicitly to dispatch Gmail SMTP and external webhooks.
  - Zero hardcoded secrets; reads GitHub Secrets / Env Vars or gitignored local config.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

import alerts_integrations
import email_digest
import market_regime
import news_hub
import quant_engine
import vn100_scanner

VN_TZ = datetime.timezone(datetime.timedelta(hours=7))
BASE_DIR = Path(__file__).resolve().parent
DEFAULT_OUT_DIR = BASE_DIR / "data" / "previews"


def _sf(v: Any, default: float = 0.0) -> float:
    try:
        if v is None or isinstance(v, bool):
            return default
        f = float(v)
        return f if math.isfinite(f) else default
    except Exception:
        return default


def _is_vn_trading_window(now_dt: Optional[datetime.datetime] = None) -> bool:
    dt = now_dt or datetime.datetime.now(VN_TZ)
    if dt.weekday() >= 5:
        return False
    hhmm = dt.hour * 60 + dt.minute
    return (8 * 60 + 50) <= hhmm <= (15 * 60 + 20)


def _compute_fast_portfolio_summary(
    pf_state: Dict[str, Any],
    scan_res: Dict[str, Any],
) -> Dict[str, Any]:
    """Build exact Portfolio P&L + Ladders in <1ms using `scan_full_vn100` live data."""
    cash_vnd = max(0.0, _sf(pf_state.get("cash_vnd"), 0.0))
    risk_profile = str(pf_state.get("risk_profile") or "balanced")
    by_sym = scan_res.get("by_symbol") or {}

    holdings_out: List[Dict[str, Any]] = []
    stock_mv_vnd = 0.0
    stock_cost_vnd = 0.0
    intraday_pnl_vnd = 0.0

    for raw_h in (pf_state.get("holdings") or []):
        sym = str(raw_h.get("symbol") or "").upper().strip()
        shares = max(0.0, _sf(raw_h.get("shares"), 0.0))
        avg_raw = max(0.01, _sf(raw_h.get("avg_price"), 0.0))
        avg_k = avg_raw / 1000.0 if avg_raw > 1000.0 else avg_raw
        if not sym or shares <= 0:
            continue

        sc = by_sym.get(sym) or {}
        cur_k = _sf(sc.get("current_price"), avg_k)
        ref_k = _sf(sc.get("ref_price"), cur_k)
        chg_pct = _sf(sc.get("change_pct"), ((cur_k / ref_k - 1.0) * 100.0 if ref_k > 0 else 0.0))

        mv = shares * cur_k * 1000.0
        cv = shares * avg_k * 1000.0
        pnl = mv - cv
        pnl_pct = ((cur_k / avg_k) - 1.0) * 100.0 if avg_k > 0 else 0.0
        day_pnl = shares * (cur_k - ref_k) * 1000.0

        stock_mv_vnd += mv
        stock_cost_vnd += cv
        intraday_pnl_vnd += day_pnl

        holdings_out.append({
            "symbol": sym,
            "company_name": sc.get("company_vi", ""),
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
            "buy_ladder": sc.get("buy_ladder") or [],
            "sell_ladder": sc.get("sell_ladder") or [],
            "stop_loss": sc.get("hard_stop_loss") or 0.0,
            "action_advice": sc.get("proximity_label_vi") or "Theo dõi danh mục",
        })

    total_nav = cash_vnd + stock_mv_vnd
    total_pnl = stock_mv_vnd - stock_cost_vnd
    total_pnl_pct = (total_pnl / stock_cost_vnd * 100.0) if stock_cost_vnd > 0 else 0.0
    for h in holdings_out:
        h["weight_pct"] = round((h["market_value_vnd"] / max(1.0, total_nav)) * 100.0, 1)

    cash_ratio = (cash_vnd / max(1.0, total_nav)) * 100.0
    if cash_ratio >= 35.0:
        cash_health = f"Tiền mặt dồi dào ({cash_ratio:.1f}%) — Sẵn sàng nhồi lệnh khi giá về vùng cầu"
    elif cash_ratio >= 15.0:
        cash_health = f"Tiền mặt cân bằng ({cash_ratio:.1f}%) — Đủ sức mua trung bình giá"
    elif cash_ratio > 0:
        cash_health = f"Tiền mặt mỏng ({cash_ratio:.1f}%) — Ưu tiên chốt lời bớt mã tăng nóng"
    else:
        cash_health = "0% Tiền mặt — Đang Full Cổ phiếu"

    return {
        "risk_profile": risk_profile,
        "summary": {
            "total_nav_vnd": round(total_nav, 0),
            "cash_vnd": round(cash_vnd, 0),
            "cash_ratio_pct": round(cash_ratio, 1),
            "stock_ratio_pct": round((stock_mv_vnd / max(1.0, total_nav)) * 100.0, 1),
            "deployable_cash_per_buy_vnd": round(cash_vnd * 0.25, 0),
            "cash_health_label": cash_health,
            "stock_market_value_vnd": round(stock_mv_vnd, 0),
            "stock_cost_vnd": round(stock_cost_vnd, 0),
            "total_unrealized_pnl_vnd": round(total_pnl, 0),
            "total_unrealized_pnl_pct": round(total_pnl_pct, 2),
            "total_intraday_pnl_vnd": round(intraday_pnl_vnd, 0),
            "holdings_count": len(holdings_out),
        },
        "holdings": holdings_out,
    }


def _collect_intraday_urgent_events(
    pf_res: Dict[str, Any],
    scan_res: Dict[str, Any],
    news_bundle: Dict[str, Any],
    near_buy_pct: float = 5.0,
) -> Tuple[List[Tuple[str, int, Dict[str, Any]]], List[Dict[str, Any]]]:
    """Return list of (dedup_key, ttl_sec, event_dict) and triggered buy/breakout stocks."""
    regime = scan_res.get("market_regime") or {}
    by_sym = scan_res.get("by_symbol") or {}
    gm = (regime.get("global_macro") or {}).get("by_code") or {}
    candidates: List[Tuple[str, int, Dict[str, Any]]] = []
    buy_focus_syms: List[str] = []

    # 1. Market Crash Early Warning
    crash_sc = _sf(regime.get("crash_risk_score"), 0.0)
    floor_hits = int(regime.get("floor_hits") or 0)
    vix_p = _sf((gm.get("CBOE VIX") or {}).get("price"), 0.0)
    vix_1d = _sf((gm.get("CBOE VIX") or {}).get("change_1d_pct"), 0.0)
    if crash_sc >= 65.0 or floor_hits >= 5 or vix_p >= 28.0 or vix_1d >= 15.0:
        r_code = str(regime.get("regime_code") or "HIGH_RISK")
        candidates.append((
            f"CRASH|{r_code}",
            6 * 3600,
            {
                "priority": "CRITICAL",
                "category": "CRASH_WARNING",
                "symbol": "VN-INDEX",
                "kind": "CẢNH BÁO SẬP SỚM",
                "title": f"Rủi ro Sập Thị trường dâng cao: {crash_sc:.1f}/100 ({regime.get('regime_label_vi')})",
                "detail": f"{regime.get('equity_guidance_vi')} • Sàn VN100: {floor_hits} mã • VIX: {vix_p:.1f} ({vix_1d:+.1f}%) • Ngoại: {regime.get('foreign_net_bil', 0):+.0f} tỷ",
                "url": "",
            },
        ))

    # 2. Market-Wide Rally Thrust (FTD / Zweig ZBT)
    for trig in (regime.get("rally_active_triggers") or []):
        if trig in ("FTD_CONFIRMED", "ZBT_CONFIRMED"):
            candidates.append((
                f"RALLY|{trig}",
                12 * 3600,
                {
                    "priority": "OPPORTUNITY",
                    "category": "RALLY_THRUST",
                    "symbol": "VN-INDEX",
                    "kind": "XÁC NHẬN SÓNG TĂNG",
                    "title": f"Kích hoạt Tín hiệu Tăng Sớm Toàn Thị Trường: {trig}",
                    "detail": f"Điểm Sóng Tăng: {regime.get('rally_opportunity_score', 0):.1f}/100 — {regime.get('rally_label_vi')}",
                    "url": "",
                },
            ))

    # 3. Portfolio Holdings Price Triggers (<=5% Buy, <=2% Sell, Hard SL)
    pf_syms = set()
    for h in (pf_res.get("holdings") or []):
        sym = str(h.get("symbol") or "").upper()
        pf_syms.add(sym)
        sc = by_sym.get(sym)
        if not sc:
            continue
        cur = _sf(sc.get("current_price"), 0.0)
        core_buy = _sf(sc.get("core_buy_price"), 0.0)
        dist_buy = _sf(sc.get("dist_to_buy_pct"), 99.0)
        dist_sell1 = _sf(sc.get("dist_to_sell1_pct"), 99.0)
        sl_hard = _sf(sc.get("hard_stop_loss"), 0.0)

        if cur <= sl_hard * 1.02:
            candidates.append((
                f"PF_SL|{sym}|{sl_hard:.1f}",
                6 * 3600,
                {
                    "priority": "CRITICAL",
                    "category": "PORTFOLIO_SL",
                    "symbol": sym,
                    "kind": "CHẠM NGƯỠNG CẮT LỖ",
                    "title": f"[{sym}] Giá {cur:.1f}K áp sát / thủng Stop-Loss {sl_hard:.1f}K",
                    "detail": f"Lãi/Lỗ hiện tại: {h.get('unrealized_pnl_pct', 0):+.2f}% • Cần kiểm tra kỷ luật hạ tỷ trọng ngay.",
                    "url": "",
                },
            ))
        elif dist_buy <= near_buy_pct:
            candidates.append((
                f"PF_BUY|{sym}|{core_buy:.1f}",
                6 * 3600,
                {
                    "priority": "HIGH",
                    "category": "PORTFOLIO_BUY",
                    "symbol": sym,
                    "kind": "DANH MỤC CẬN MỐC MUA",
                    "title": f"[{sym}] Giá {cur:.1f}K chạm / cách Mốc Nhồi Mua {core_buy:.1f}K ({dist_buy:+.1f}%)",
                    "detail": sc.get("analysis_thesis") or f"Thang Mua: {' → '.join(str(b['price']) for b in sc.get('buy_ladder', []))}",
                    "url": "",
                },
            ))
            buy_focus_syms.append(sym)
        elif dist_sell1 <= 2.0:
            s1 = _sf(sc.get("first_sell_price"), 0.0)
            candidates.append((
                f"PF_SELL|{sym}|{s1:.1f}",
                6 * 3600,
                {
                    "priority": "HIGH",
                    "category": "PORTFOLIO_SELL",
                    "symbol": sym,
                    "kind": "DANH MỤC CHẠM CHỐT LỜI",
                    "title": f"[{sym}] Giá {cur:.1f}K áp sát Mốc Chốt Lời 1 ({s1:.1f}K, còn {dist_sell1:+.1f}%)",
                    "detail": f"Lãi tạm tính: {h.get('unrealized_pnl_pct', 0):+.2f}% • Cân nhắc chốt 20% theo kế hoạch.",
                    "url": "",
                },
            ))

    # 4. Full VN100 <= 5% Buy-Zone Quality Candidates (non-portfolio)
    for sc in (scan_res.get("near_buy_candidates") or []):
        sym = sc["symbol"]
        if sym in pf_syms:
            continue
        if sc["composite_score"] >= 60.0 and sc["risk_reward"] >= 1.45 and sc.get("effective_val_vnd", sc.get("total_val_vnd", 0.0)) >= 10e9:
            candidates.append((
                f"VN100_BUY|{sym}|{sc['core_buy_price']:.1f}",
                12 * 3600,
                {
                    "priority": "OPPORTUNITY",
                    "category": "VN100_NEAR_BUY",
                    "symbol": sym,
                    "kind": f"VN100 CÁCH MỐC MUA {sc['dist_to_buy_pct']:+.1f}%",
                    "title": f"[{sym}] Giá {sc['current_price']:.1f}K áp sát Vùng Mua {sc['core_buy_price']:.1f}K (Điểm {sc['composite_score']:.1f}/100, R:R 1:{sc['risk_reward']:.2f})",
                    "detail": sc.get("analysis_thesis") or sc.get("proximity_label_vi", ""),
                    "url": "",
                },
            ))
            buy_focus_syms.append(sym)
            if len([c for c in candidates if c[2]["category"] == "VN100_NEAR_BUY"]) >= 5:
                break

    # 5. Early Breakout Surge Candidates
    for sc in (scan_res.get("breakout_candidates") or []):
        sym = sc["symbol"]
        brk = sc.get("breakout") or {}
        if brk.get("breakout_score", 0.0) >= 68.0 and sc["change_pct"] >= 1.8 and sc["rel_vol"] >= 1.35 and sc.get("effective_val_vnd", sc.get("total_val_vnd", 0.0)) >= 10e9:
            candidates.append((
                f"VN100_BRK|{sym}|{'-'.join(brk.get('patterns', []))}",
                12 * 3600,
                {
                    "priority": "OPPORTUNITY",
                    "category": "VN100_BREAKOUT",
                    "symbol": sym,
                    "kind": "TĂNG TRƯỞNG BẤT NGỜ SỚM",
                    "title": f"[{sym}] Tín hiệu Bùng Nổ Sớm ({brk['breakout_score']:.0f}/100): {sc['current_price']:.1f}K ({sc['change_pct']:+.2f}%, Vol {sc['rel_vol']:.1f}x)",
                    "detail": brk.get("summary_vi", ""),
                    "url": "",
                },
            ))
            if sym not in buy_focus_syms:
                buy_focus_syms.append(sym)
            if len([c for c in candidates if c[2]["category"] == "VN100_BREAKOUT"]) >= 4:
                break

    # 6. Fresh Urgent News (Portfolio or High-Impact VN100)
    all_news = (news_bundle.get("portfolio_news") or []) + (news_bundle.get("breaking_alerts") or [])
    seen_news_ids = set()
    for art in all_news:
        aid = str(art.get("id") or "")
        if not aid or aid in seen_news_ids:
            continue
        seen_news_ids.add(aid)
        if _sf(art.get("age_hours"), 99.0) > 3.5:
            continue
        sc_sent = int(art.get("sentiment_score") or 0)
        tks = art.get("tickers") or []
        in_pf = any(t in pf_syms for t in tks)
        if in_pf and (abs(sc_sent) >= 14 or art.get("urgency") == "BREAKING"):
            sym = next(t for t in tks if t in pf_syms)
            candidates.append((
                f"NEWS_PF|{aid}",
                8 * 3600,
                {
                    "priority": "BREAKING",
                    "category": "PORTFOLIO_NEWS",
                    "symbol": sym,
                    "kind": "TIN NÓNG DANH MỤC",
                    "title": art["title"],
                    "detail": f"Sentiment: {sc_sent:+d} ({art['sentiment_label']}) • Nguồn: {art['source']}",
                    "url": art.get("url", ""),
                },
            ))
        elif (not in_pf) and tks and abs(sc_sent) >= 28:
            candidates.append((
                f"NEWS_VN100|{aid}",
                8 * 3600,
                {
                    "priority": "HIGH",
                    "category": "VN100_NEWS",
                    "symbol": tks[0],
                    "kind": "TIN KHẨN VN100",
                    "title": f"[{tks[0]}] {art['title']}",
                    "detail": f"Sentiment: {sc_sent:+d} ({art['sentiment_label']}) • Nguồn: {art['source']}",
                    "url": art.get("url", ""),
                },
            ))

    triggered_stocks = [by_sym[s] for s in dict.fromkeys(buy_focus_syms) if s in by_sym]
    return candidates, triggered_stocks


def run_mode(
    mode: str,
    send: bool = False,
    force: bool = False,
    near_buy_pct: float = 5.0,
    out_dir: Path = DEFAULT_OUT_DIR,
    skip_public_snapshot: bool = False,
) -> Dict[str, Any]:
    """Execute one complete serverless cloud run for `morning`, `intraday`, `eod`, or `regime-backtest`."""
    t0 = time.perf_counter()
    mode_clean = str(mode or "").lower().strip()
    now_dt = datetime.datetime.now(VN_TZ)
    today_str = now_dt.strftime("%Y-%m-%d")
    out_dir = Path(out_dir)

    if mode_clean == "regime-backtest":
        vni_res = market_regime.fetch_index_candles("VNINDEX", years=5)
        bt = market_regime.backtest_vnindex_crash_and_rally_laws(vni_res.get("candles") or [])
        return {
            "ok": True,
            "mode": "regime-backtest",
            "elapsed_sec": round(time.perf_counter() - t0, 2),
            "vni_source": vni_res.get("source"),
            "backtest": bt,
        }

    if mode_clean == "intraday" and send and (not force) and (not _is_vn_trading_window(now_dt)):
        return {
            "ok": True,
            "mode": "intraday",
            "skipped_outside_hours": True,
            "vn_time": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "elapsed_sec": round(time.perf_counter() - t0, 2),
        }

    pf_state = alerts_integrations.load_portfolio_state_cloud()
    pf_syms = [str(h.get("symbol") or "").upper().strip() for h in (pf_state.get("holdings") or []) if h.get("symbol")]

    scan_res = vn100_scanner.scan_full_vn100(
        portfolio_symbols=pf_syms,
        near_buy_pct=near_buy_pct,
        deep_enrich=True,
    )
    if not skip_public_snapshot:
        vn100_scanner.save_public_vn100_snapshot(scan_res)

    if mode_clean == "morning":
        pf_res = _compute_fast_portfolio_summary(pf_state, scan_res)
        hl_syms = (
            [x["symbol"] for x in (scan_res.get("near_buy_candidates") or [])[:5]]
            + [x["symbol"] for x in (scan_res.get("breakout_candidates") or [])[:3]]
        )
        news_bundle = news_hub.fetch_morning_newspaper_bundle(
            portfolio_symbols=pf_syms,
            highlight_symbols=hl_syms,
            max_age_hours=36.0,
            include_intl=True,
        )
        subject, html_body, text_body = email_digest.build_morning_newspaper_email(
            news_bundle=news_bundle,
            regime=scan_res["market_regime"],
            scan_res=scan_res,
            portfolio_res=pf_res,
        )
        out_file = out_dir / "morning_digest.html"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file.write_text(html_body, encoding="utf-8")

        email_res: Dict[str, Any] = {"ok": False, "skipped": True, "dry_run": not send}
        if send:
            dkey = f"MORNING|{today_str}"
            fresh = {dkey} if force else alerts_integrations.filter_and_mark_dedup([(dkey, 18 * 3600)], dry_run=False)
            if dkey in fresh:
                email_res = alerts_integrations.send_gmail_alert_email(
                    subject, html_body, text_body, sender_name="VN100 Quant Morning Brief"
                )
            else:
                email_res = {"ok": True, "skipped_dedup": True}

        return {
            "ok": True,
            "mode": "morning",
            "elapsed_sec": round(time.perf_counter() - t0, 2),
            "preview_file": str(out_file),
            "subject": subject,
            "html_bytes": len(html_body.encode("utf-8")),
            "total_scanned_stocks": scan_res["total_scanned"],
            "near_buy_count": len(scan_res["near_buy_candidates"]),
            "news_total_scanned": news_bundle["total_scanned"],
            "email_result": email_res,
            "html_body": html_body,
        }

    if mode_clean == "eod":
        try:
            pf_res = quant_engine.analyze_portfolio(pf_state)
        except Exception:
            pf_res = _compute_fast_portfolio_summary(pf_state, scan_res)

        hl_syms = [x["symbol"] for x in (scan_res.get("near_buy_candidates") or [])[:6]]
        news_bundle = news_hub.fetch_morning_newspaper_bundle(
            portfolio_symbols=pf_syms,
            highlight_symbols=hl_syms,
            max_age_hours=24.0,
            include_intl=False,
        )
        subject, html_body, text_body = email_digest.build_eod_portfolio_report_email(
            portfolio_res=pf_res,
            scan_res=scan_res,
            regime=scan_res["market_regime"],
            news_bundle=news_bundle,
        )
        out_file = out_dir / "eod_report.html"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file.write_text(html_body, encoding="utf-8")

        email_res = {"ok": False, "skipped": True, "dry_run": not send}
        gs_res: Dict[str, Any] = {"ok": False, "skipped": True}
        if send:
            dkey = f"EOD|{today_str}"
            fresh = {dkey} if force else alerts_integrations.filter_and_mark_dedup([(dkey, 18 * 3600)], dry_run=False)
            if dkey in fresh:
                email_res = alerts_integrations.send_gmail_alert_email(
                    subject, html_body, text_body, sender_name="VN100 Quant EOD P&L"
                )
            else:
                email_res = {"ok": True, "skipped_dedup": True}
            cfg = alerts_integrations.get_public_alert_config()
            if cfg.get("gsheets_webhook_url"):
                gs_res = alerts_integrations.push_to_gsheets_webhook(
                    cfg["gsheets_webhook_url"],
                    {"portfolio": pf_res, "alerts": []},
                )

        return {
            "ok": True,
            "mode": "eod",
            "elapsed_sec": round(time.perf_counter() - t0, 2),
            "preview_file": str(out_file),
            "subject": subject,
            "html_bytes": len(html_body.encode("utf-8")),
            "total_scanned_stocks": scan_res["total_scanned"],
            "near_buy_count": len(scan_res["near_buy_candidates"]),
            "email_result": email_res,
            "gsheets_result": gs_res,
            "html_body": html_body,
        }

    if mode_clean == "intraday":
        pf_res = _compute_fast_portfolio_summary(pf_state, scan_res)
        news_bundle = news_hub.fetch_morning_newspaper_bundle(
            portfolio_symbols=pf_syms,
            max_age_hours=12.0,
            include_intl=False,
        )
        raw_cands, trig_stocks = _collect_intraday_urgent_events(
            pf_res=pf_res,
            scan_res=scan_res,
            news_bundle=news_bundle,
            near_buy_pct=near_buy_pct,
        )

        if force:
            fresh_keys = {k for k, _, _ in raw_cands}
        else:
            fresh_keys = alerts_integrations.filter_and_mark_dedup(
                [(k, ttl) for k, ttl, _ in raw_cands],
                dry_run=(not send),
            )
        fresh_events = [ev for k, _, ev in raw_cands if k in fresh_keys]

        # In dry-run preview mode, always populate sample context if quiet outside market hours
        preview_events = list(fresh_events)
        preview_stocks = list(trig_stocks)
        if (not send) and (not preview_events):
            for sc in (scan_res.get("near_buy_candidates") or [])[:3]:
                preview_events.append({
                    "priority": "OPPORTUNITY",
                    "category": "VN100_NEAR_BUY",
                    "symbol": sc["symbol"],
                    "kind": f"PREVIEW VÙNG MUA ({sc['dist_to_buy_pct']:+.1f}%)",
                    "title": f"[{sc['symbol']}] Giá {sc['current_price']:.1f}K cách Mua 1 ({sc['core_buy_price']:.1f}K) {sc['dist_to_buy_pct']:+.1f}%",
                    "detail": sc.get("analysis_thesis") or sc.get("proximity_label_vi", ""),
                    "url": "",
                })
                preview_stocks.append(sc)
            if not preview_events:
                reg = scan_res["market_regime"]
                preview_events.append({
                    "priority": "INFO",
                    "category": "STATUS",
                    "symbol": "VN-INDEX",
                    "kind": "TRẠNG THÁI RADAR",
                    "title": f"Thị trường ở trạng thái {reg.get('regime_label_vi')} ({reg.get('crash_risk_score', 0):.1f}/100)",
                    "detail": reg.get("equity_guidance_vi", ""),
                    "url": "",
                })

        subject, html_body, text_body = email_digest.build_urgent_alert_email(
            urgent_events=preview_events if not send else fresh_events,
            portfolio_res=pf_res,
            regime=scan_res["market_regime"],
            triggered_buy_stocks=preview_stocks if not send else trig_stocks,
        )
        out_file = out_dir / "urgent_alert.html"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file.write_text(html_body, encoding="utf-8")

        email_res = {"ok": False, "skipped": True, "dry_run": not send}
        ext_res: Dict[str, Any] = {"dispatched": []}
        if send and fresh_events:
            email_res = alerts_integrations.send_gmail_alert_email(
                subject, html_body, text_body, sender_name="VN100 Quant Urgent Radar"
            )
            ext_res = alerts_integrations.dispatch_external_webhooks(fresh_events)

        return {
            "ok": True,
            "mode": "intraday",
            "elapsed_sec": round(time.perf_counter() - t0, 2),
            "preview_file": str(out_file),
            "subject": subject,
            "candidates_found": len(raw_cands),
            "fresh_events_count": len(fresh_events),
            "email_result": email_res,
            "external_webhooks": ext_res.get("dispatched", []),
            "html_body": html_body,
        }

    raise ValueError(f"Unsupported mode: {mode}")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="VN100 Quant 24/7 Cloud Runner")
    parser.add_argument("--mode", required=True, choices=["morning", "intraday", "eod", "regime-backtest"])
    parser.add_argument("--send", action="store_true", help="Actually dispatch Gmail & webhooks")
    parser.add_argument("--dry-run", action="store_true", help="Force dry-run preview without sending emails")
    parser.add_argument("--force", action="store_true", help="Bypass trading-hours guard & dedup cooldown")
    parser.add_argument("--near-buy-pct", type=float, default=5.0, help="Near-buy threshold percentage (default: 5.0)")
    parser.add_argument("--out-dir", type=str, default=str(DEFAULT_OUT_DIR), help="HTML preview output directory")
    parser.add_argument("--skip-public-snapshot", action="store_true", help="Skip writing data/vn100_public_snapshot.json")
    args = parser.parse_args(argv)

    should_send = bool(args.send and not args.dry_run)
    res = run_mode(
        mode=args.mode,
        send=should_send,
        force=bool(args.force),
        near_buy_pct=float(args.near_buy_pct),
        out_dir=Path(args.out_dir),
        skip_public_snapshot=bool(args.skip_public_snapshot),
    )
    printable = {k: v for k, v in res.items() if k != "html_body"}
    print(json.dumps(printable, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
