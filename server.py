"""
Backend HTTP Server for VN100 Quant Pro v5:
  - Live VN100 Market, Regression, Quartiles, GARCH/GBM/LSTM, 6-Stage Funnel
  - 250+ Channel VN News Hub with Continuous 5-Second Staggered Background Scanner
  - Mega 60,000+ Trial Full-Listing Backtester, Multi-Arch Self-Training & PDF Rulebook
  - Real-Time Gmail Alerts, Google Sheets Sync & Multi-Platform Webhooks
"""

from __future__ import annotations

import csv
import datetime
import io
import json
import mimetypes
import os
from pathlib import Path
import threading
import time
import traceback
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import alerts_integrations
import cloud_runner
import market_regime
import news_hub
import pdf_rulebook
import quant_engine
import quant_intelligence
import vn100_scanner

_SCAN_CACHE_LOCK = threading.Lock()
_SCAN_CACHE: dict = {"ts": 0.0, "near_pct": 5.0, "deep_enrich": False, "payload": None}
_SCAN_CACHE_TTL = 300.0


def _get_cached_vn100_scan(near_pct: float = 5.0, force: bool = False, deep_enrich: bool = True) -> dict:
    now = time.time()
    with _SCAN_CACHE_LOCK:
        cached = _SCAN_CACHE.get("payload")
        if (
            not force
            and cached is not None
            and abs(float(_SCAN_CACHE.get("near_pct") or 5.0) - float(near_pct)) < 0.05
            and (not deep_enrich or bool(_SCAN_CACHE.get("deep_enrich")))
            and (now - float(_SCAN_CACHE.get("ts") or 0.0)) < _SCAN_CACHE_TTL
        ):
            return cached
    pf_state = alerts_integrations.load_portfolio_state_cloud()
    pf_syms = [h.get("symbol", "") for h in (pf_state.get("holdings") or [])]
    res = vn100_scanner.scan_full_vn100(
        portfolio_symbols=pf_syms,
        near_buy_pct=near_pct,
        deep_enrich=deep_enrich,
    )
    with _SCAN_CACHE_LOCK:
        _SCAN_CACHE["ts"] = time.time()
        _SCAN_CACHE["near_pct"] = near_pct
        _SCAN_CACHE["deep_enrich"] = deep_enrich
        _SCAN_CACHE["payload"] = res
    return res

PORT = int(os.environ.get("VN100_PORT", "8085"))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
GS_SCRIPT_PATH = Path(BASE_DIR) / "integrations" / "google_apps_script.gs"
VN_TZ = datetime.timezone(datetime.timedelta(hours=7))


class QuantRequestHandler(BaseHTTPRequestHandler):
    server_version = "VN100QuantServer/5.0"

    def log_message(self, format: str, *args) -> None:
        print(f"[{self.log_date_time_string()}] {self.address_string()} - {format % args}")

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(min(max(0, length), 2_000_000)) if length > 0 else b"{}"
        data = json.loads(raw.decode("utf-8") or "{}")
        if not isinstance(data, dict):
            raise ValueError("Payload phải là JSON object")
        return data

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, text: str, content_type: str = "text/plain; charset=utf-8", filename: str = "") -> None:
        self._send_bytes(text.encode("utf-8"), content_type=content_type, filename=filename)

    def _send_bytes(self, body: bytes, content_type: str = "application/octet-stream", filename: str = "") -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _serve_static(self, rel_path: str) -> None:
        if rel_path in ("", "/"):
            rel_path = "/index.html"

        clean_rel = os.path.normpath(rel_path.lstrip("/"))
        if clean_rel.startswith(".."):
            self.send_error(HTTPStatus.FORBIDDEN, "Forbidden")
            return

        file_path = os.path.join(STATIC_DIR, clean_rel)
        if not os.path.isfile(file_path):
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return

        mime_type, _ = mimetypes.guess_type(file_path)
        if not mime_type:
            mime_type = "application/octet-stream"
        if mime_type.startswith("text/") or mime_type in (
            "application/javascript",
            "application/json",
        ):
            mime_type += "; charset=utf-8"

        with open(file_path, "rb") as fh:
            content = fh.read()

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/api/health":
            snap = news_hub.get_live_news_snapshot(limit=1)
            self._send_json({
                "ok": True,
                "service": "VN100 Quant Pro v5",
                "channels_total": snap.get("channels_total", len(news_hub.VN_NEWS_CHANNELS)),
                "news_scan_ticks": snap.get("scan_ticks", 0),
            })
            return

        if path == "/api/news/live":
            try:
                pf_raw = (qs.get("portfolio", [""])[0] or "").strip()
                if pf_raw:
                    pf_syms = [x.strip().upper() for x in pf_raw.split(",") if x.strip()]
                else:
                    pf_state = alerts_integrations.load_portfolio_state()
                    pf_syms = [h.get("symbol", "") for h in pf_state.get("holdings") or []]
                news_hub.start_continuous_5s_scanner(priority_symbols=pf_syms)
                self._send_json(news_hub.get_live_news_snapshot(portfolio_symbols=pf_syms))
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=502)
            return

        if path == "/api/mega-train":
            sym = (qs.get("symbol", ["FPT"])[0] or "FPT").upper().strip()
            force = (qs.get("force", ["0"])[0] or "0") in ("1", "true")
            try:
                res = quant_engine.run_mega_train(sym, force=force)
                self._send_json(res)
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=502)
            return

        if path == "/api/report/pdf":
            sym = (qs.get("symbol", ["FPT"])[0] or "FPT").upper().strip()
            try:
                an = quant_engine.analyze_stock(symbol=sym, timeframe="1Y", resolution="1D")
                mega = an.get("mega_model") or quant_engine.run_mega_train(sym, force=False)
                pdf_bytes = pdf_rulebook.generate_stock_rulebook_pdf(an, mega)
                today_s = datetime.datetime.now(VN_TZ).strftime("%Y%m%d")
                self._send_bytes(
                    pdf_bytes,
                    content_type="application/pdf",
                    filename=f"VN100_Quant_Rulebook_{sym}_{today_s}.pdf",
                )
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=500)
            return

        if path == "/api/vn100":
            try:
                data = quant_engine.fetch_vn100_board()
                self._send_json({"ok": True, **data})
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=502)
            return

        if path == "/api/quote":
            symbol = (qs.get("symbol", ["FPT"])[0] or "FPT").upper().strip()
            try:
                board = quant_engine.fetch_vn100_board()
                quote = next((s for s in board["stocks"] if s["symbol"] == symbol), None)
                if not quote:
                    self._send_json({"ok": False, "error": f"Không tìm thấy mã {symbol} trong VN100"}, status=404)
                    return
                self._send_json({"ok": True, "quote": quote, "proof": board["proof"]})
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=502)
            return

        if path == "/api/analyze":
            symbol = (qs.get("symbol", ["FPT"])[0] or "FPT").upper().strip()
            timeframe = (qs.get("timeframe", ["1M"])[0] or "1M").upper().strip()
            resolution = (qs.get("resolution", ["AUTO"])[0] or "AUTO").strip()
            price_field = (qs.get("price_field", ["close"])[0] or "close").strip()
            anchor_date = (qs.get("anchor_date", [""])[0] or "").strip() or None
            try:
                num_groups = int(qs.get("num_groups", ["5"])[0])
            except ValueError:
                num_groups = 5
            try:
                result = quant_engine.analyze_stock(
                    symbol=symbol,
                    timeframe=timeframe,
                    resolution=resolution,
                    num_groups=num_groups,
                    price_field=price_field,
                    anchor_date=anchor_date,
                )
                self._send_json({"ok": True, **result})
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=502)
            return

        if path == "/api/fulltest":
            symbol = (qs.get("symbol", ["FPT"])[0] or "FPT").upper().strip()
            try:
                self._send_json({"ok": True, **quant_engine.run_full_listing_test(symbol)})
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=502)
            return

        if path == "/api/backtest":
            symbol = (qs.get("symbol", ["FPT"])[0] or "FPT").upper().strip()
            train_tf = (qs.get("train_timeframe", ["3M"])[0] or "3M").upper().strip()
            anchor_date = (qs.get("anchor_date", ["2024-03-31"])[0] or "2024-03-31").strip()
            try:
                bt_res = quant_engine.run_time_machine_backtest(
                    symbol=symbol, train_timeframe=train_tf, anchor_date=anchor_date
                )
                self._send_json({"ok": True, **bt_res})
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=502)
            return

        if path == "/api/news":
            try:
                sym = (qs.get("symbol", [""])[0] or "").upper().strip()
                force = (qs.get("force", ["0"])[0] or "0") in ("1", "true")
                pf_raw = (qs.get("portfolio", [""])[0] or "").strip()
                if sym:
                    ctx = news_hub.get_ticker_news_context(sym, force_refresh=force)
                    self._send_json({"ok": True, **ctx})
                    return
                if pf_raw:
                    pf_syms = [x.strip().upper() for x in pf_raw.split(",") if x.strip()]
                else:
                    pf_state = alerts_integrations.load_portfolio_state()
                    pf_syms = [h.get("symbol", "") for h in pf_state.get("holdings") or []]
                res = news_hub.fetch_all_vn_news(force_refresh=force, portfolio_symbols=pf_syms)
                self._send_json(res)
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=502)
            return

        if path == "/api/fundamentals":
            symbol = (qs.get("symbol", ["FPT"])[0] or "FPT").upper().strip()
            force = (qs.get("force", ["0"])[0] or "0") in ("1", "true")
            try:
                res = quant_intelligence.fetch_fundamental_analysis(symbol, force_refresh=force)
                self._send_json({"ok": True, **res})
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=502)
            return

        if path == "/api/portfolio/state":
            self._send_json({"ok": True, "portfolio": alerts_integrations.load_portfolio_state()})
            return

        if path == "/api/portfolio/analyze":
            try:
                pf_state = alerts_integrations.load_portfolio_state()
                if "risk_profile" in qs:
                    pf_state["risk_profile"] = qs.get("risk_profile", ["balanced"])[0] or "balanced"
                res = quant_engine.analyze_portfolio(pf_state)
                self._send_json({"ok": True, **res})
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=502)
            return

        if path == "/api/alerts/config":
            self._send_json(alerts_integrations.get_public_alert_config())
            return

        if path == "/api/alerts/history":
            self._send_json({"ok": True, "alerts": alerts_integrations.load_alerts_log()})
            return

        if path == "/api/integrations/gsheets/script":
            txt = GS_SCRIPT_PATH.read_text(encoding="utf-8") if GS_SCRIPT_PATH.is_file() else "// Not found"
            self._send_json({"ok": True, "script": txt})
            return

        if path == "/api/market/regime":
            try:
                force = (qs.get("force", ["0"])[0] or "0") in ("1", "true")
                scan = _get_cached_vn100_scan(near_pct=5.0, force=force, deep_enrich=False)
                self._send_json({
                    "ok": True,
                    "scanned_at": scan.get("scanned_at"),
                    "elapsed_sec": scan.get("elapsed_sec"),
                    "counts": scan.get("counts"),
                    "regime": scan.get("market_regime"),
                })
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=502)
            return

        if path == "/api/vn100/scanner":
            try:
                force = (qs.get("force", ["0"])[0] or "0") in ("1", "true")
                try:
                    near_pct = float(qs.get("near_pct", ["5.0"])[0] or "5.0")
                except ValueError:
                    near_pct = 5.0
                scan = _get_cached_vn100_scan(near_pct=near_pct, force=force, deep_enrich=True)
                self._send_json({
                    "ok": True,
                    "scanned_at": scan.get("scanned_at"),
                    "elapsed_sec": scan.get("elapsed_sec"),
                    "near_buy_pct": scan.get("near_buy_pct"),
                    "total_scanned": scan.get("total_scanned"),
                    "counts": scan.get("counts"),
                    "market_regime": scan.get("market_regime"),
                    "near_buy_candidates": (scan.get("near_buy_candidates") or [])[:20],
                    "breakout_candidates": (scan.get("breakout_candidates") or [])[:15],
                })
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=502)
            return

        if path == "/api/email/preview":
            mode = (qs.get("mode", ["morning"])[0] or "morning").lower().strip()
            if mode not in ("morning", "eod", "intraday"):
                self._send_json({"ok": False, "error": "mode phải là morning, eod hoặc intraday"}, status=400)
                return
            try:
                res = cloud_runner.run_mode(mode=mode, send=False, force=True)
                self._send_text(res.get("html_body") or "", content_type="text/html; charset=utf-8")
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=500)
            return

        if path in ("/api/export/signals.csv", "/api/export/portfolio.csv", "/api/export/news.csv"):
            try:
                buf = io.StringIO()
                w = csv.writer(buf)
                if path == "/api/export/signals.csv":
                    sym = (qs.get("symbol", ["FPT"])[0] or "FPT").upper().strip()
                    an = quant_engine.analyze_stock(symbol=sym, timeframe="1M")
                    tl = an.get("trade_ladder") or {}
                    w.writerow(["Symbol", "Side", "Level", "Price_kVND", "Alloc_Pct", "Distance_Pct", "WinProb_Pct", "Reason"])
                    for b in tl.get("buy_ladder") or []:
                        w.writerow([sym, "BUY", b["label"], b["price"], b["alloc_pct"], b["distance_pct"], b["win_prob_pct"], b["reason"]])
                    for s in tl.get("sell_ladder") or []:
                        w.writerow([sym, "SELL", s["label"], s["price"], s["alloc_pct"], s["upside_pct"], s["hit_prob_pct"], s["reason"]])
                    self._send_text("\ufeff" + buf.getvalue(), "text/csv; charset=utf-8", f"{sym}_ladder_signals.csv")
                    return
                if path == "/api/export/portfolio.csv":
                    pf = quant_engine.analyze_portfolio(alerts_integrations.load_portfolio_state())
                    sm = pf.get("summary") or {}
                    w.writerow(["Type", "Symbol", "Shares", "AvgPrice_k", "LivePrice_k", "Value_VND", "PnL_VND", "PnL_Pct", "Buy_Ladder", "Sell_Ladder", "Advice"])
                    w.writerow(["CASH", "TIEN_MAT", 0, "-", "-", sm.get("cash_vnd", 0), 0, f"{sm.get('cash_ratio_pct', 0)}%", "-", "-", sm.get("cash_health_label", "")])
                    for h in pf.get("holdings") or []:
                        b_str = " | ".join(str(x["price"]) for x in (h.get("buy_ladder") or []))
                        s_str = " | ".join(str(x["price"]) for x in (h.get("sell_ladder") or []))
                        w.writerow(["STOCK", h["symbol"], h["shares"], h["avg_price"], h["current_price"], h["market_value_vnd"], h["unrealized_pnl_vnd"], h["unrealized_pnl_pct"], b_str, s_str, h["action_advice"]])
                    self._send_text("\ufeff" + buf.getvalue(), "text/csv; charset=utf-8", "vn100_portfolio_cash.csv")
                    return
                news_res = news_hub.fetch_all_vn_news(force_refresh=False)
                w.writerow(["PublishedAt", "Urgency", "SentimentScore", "SentimentLabel", "Tickers", "Source", "Title", "URL"])
                for it in (news_res.get("items") or [])[:120]:
                    w.writerow([it["published_at"], it["urgency"], it["sentiment_score"], it["sentiment_label"], " ".join(it.get("tickers") or []), it["source"], it["title"], it["url"]])
                self._send_text("\ufeff" + buf.getvalue(), "text/csv; charset=utf-8", "vn100_news_feed.csv")
                return
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=500)
            return

        self._serve_static(path)

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/portfolio/analyze":
            try:
                payload = self._read_json_body()
                saved = alerts_integrations.save_portfolio_state(payload)
                res = quant_engine.analyze_portfolio(saved)
                self._send_json({"ok": True, **res})
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=502)
            return

        if path == "/api/portfolio/state":
            try:
                payload = self._read_json_body()
                saved = alerts_integrations.save_portfolio_state(payload)
                self._send_json({"ok": True, "portfolio": saved})
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            return

        if path == "/api/train":
            try:
                payload = self._read_json_body()
                sym = str(payload.get("symbol") or "FPT").upper().strip()
                tf = str(payload.get("timeframe") or "1Y").upper().strip()
                res = quant_engine.retrain_stock_model(sym, timeframe=tf)
                self._send_json({"ok": True, **res})
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=502)
            return

        if path == "/api/mega-train":
            try:
                payload = self._read_json_body()
                sym = str(payload.get("symbol") or "FPT").upper().strip()
                force = bool(payload.get("force", True))
                res = quant_engine.run_mega_train(sym, force=force)
                self._send_json(res)
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=502)
            return

        if path == "/api/alerts/config":
            try:
                payload = self._read_json_body()
                res = alerts_integrations.save_alert_config(payload)
                self._send_json(res)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            return

        if path == "/api/alerts/test-email":
            try:
                payload = self._read_json_body()
                sym = str(payload.get("symbol") or "FPT").upper().strip()
                r = alerts_integrations.send_gmail_alert_email(
                    subject=f"[VN100 Quant] Test Cảnh Báo Thời Gian Thực ({sym})",
                    html_body=f"<h3>Kết nối Email Cảnh Báo VN100 Quant Pro thành công!</h3><p>Hệ thống sẽ tự động gửi thư ngay khi phát hiện tin tức mới hoặc cổ phiếu chạm mốc Nhồi lệnh Mua / Chốt lời.</p>",
                    text_body="Ket noi Email Canh Bao VN100 Quant Pro thanh cong!",
                )
                self._send_json(r, status=200 if r.get("ok") else 400)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=500)
            return

        if path == "/api/alerts/scan-now":
            try:
                payload = self._read_json_body()
                pf_payload = payload.get("portfolio") if isinstance(payload.get("portfolio"), dict) else None
                send_notif = bool(payload.get("send_notifications", True))
                res = alerts_integrations.run_alert_scan_now(
                    portfolio_payload=pf_payload, send_notifications=send_notif, force_refresh_news=True
                )
                self._send_json(res)
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=500)
            return

        if path == "/api/integrations/gsheets/sync":
            try:
                payload = self._read_json_body()
                cfg = alerts_integrations.get_public_alert_config()
                url = str(payload.get("webhook_url") or cfg.get("gsheets_webhook_url") or "").strip()
                if payload.get("webhook_url"):
                    alerts_integrations.save_alert_config({"gsheets_webhook_url": url})
                pf_state = payload.get("portfolio") if isinstance(payload.get("portfolio"), dict) else alerts_integrations.load_portfolio_state()
                pf_res = quant_engine.analyze_portfolio(pf_state)
                sym = str(payload.get("symbol") or "FPT").upper().strip()
                sig_an = quant_engine.analyze_stock(symbol=sym, timeframe="1M")
                res = alerts_integrations.push_to_gsheets_webhook(
                    url,
                    {
                        "portfolio": pf_res,
                        "signal_ladder": sig_an.get("trade_ladder"),
                        "alerts": alerts_integrations.load_alerts_log()[:10],
                    },
                )
                self._send_json(res, status=200 if res.get("ok") else 400)
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=500)
            return

        if path == "/api/integrations/webhook/test":
            try:
                res = alerts_integrations.dispatch_external_webhooks([{
                    "symbol": "FPT",
                    "kind": "TEST_WEBHOOK",
                    "priority": "HIGH",
                    "title": "Kiểm tra kết nối Webhook VN100 Quant Pro",
                    "detail": "Kết nối đồng bộ cảnh báo đa nền tảng hoạt động bình thường.",
                    "url": "http://127.0.0.1:8085/",
                }])
                self._send_json({"ok": True, **res})
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=500)
            return

        if path == "/api/email/send-digest":
            try:
                payload = self._read_json_body()
                mode = str(payload.get("mode") or "morning").lower().strip()
                if mode not in ("morning", "eod", "intraday"):
                    self._send_json({"ok": False, "error": "mode phải là morning, eod hoặc intraday"}, status=400)
                    return
                dry_run = bool(payload.get("dry_run", False))
                force = bool(payload.get("force", True))
                res = cloud_runner.run_mode(mode=mode, send=(not dry_run), force=force)
                clean = {k: v for k, v in res.items() if k != "html_body"}
                self._send_json(clean, status=200 if clean.get("ok") else 500)
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=500)
            return

        self._send_json({"ok": False, "error": f"Không hỗ trợ POST {path}"}, status=404)


def run_server() -> None:
    try:
        pf_state = alerts_integrations.load_portfolio_state()
        pf_syms = [h.get("symbol", "") for h in (pf_state.get("holdings") or [])]
    except Exception:
        pf_syms = ["FPT", "HPG", "VCB"]
    news_hub.start_continuous_5s_scanner(priority_symbols=pf_syms)
    alerts_integrations.start_background_watcher()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), QuantRequestHandler)
    print(f"VN100 Quant Pro v5 running at http://127.0.0.1:{PORT} ({len(news_hub.VN_NEWS_CHANNELS)} news channels, 5s scanner)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server()
