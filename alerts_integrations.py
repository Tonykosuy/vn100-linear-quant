"""
Real-Time Multi-Channel Alert Watcher, Gmail SMTP Dispatcher & Google Sheets / Webhook Sync.

Monitors:
  1. Breaking Vietnamese news affecting Portfolio holdings or high-potential VN100 stocks
  2. Live SSI prices touching any holding's 1-decimal Buy Ladder (Nhồi lệnh), Sell Ladder, or Stop-Loss

Supports:
  - Gmail SMTP low-latency alerts (can reuse local Job Hub Gmail App Password server-side safely)
  - Google Sheets Apps Script Web App bi-directional sync
  - Telegram Bot, Discord Webhook, and generic n8n / Make / Zapier Webhooks
"""

from __future__ import annotations

import datetime
from email.message import EmailMessage
import hashlib
import json
import os
from pathlib import Path
import smtplib
import threading
import time
from typing import Any, Dict, List, Optional, Set, Tuple
import urllib.parse
import urllib.request

import news_hub

VN_TZ = datetime.timezone(datetime.timedelta(hours=7))
ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
ALERT_CONFIG_FILE = DATA_DIR / "alert_config.json"
ALERTS_LOG_FILE = DATA_DIR / "alerts_log.json"
PORTFOLIO_STATE_FILE = DATA_DIR / "portfolio_state.json"
CLOUD_DEDUP_FILE = DATA_DIR / "cloud_dedup_state.json"

JOB_HUB_ENV_PATH = ROOT_DIR.parent / "semi-auto-job-hub" / ".env.local"

_LOCK = threading.Lock()
_WATCHER_THREAD: Optional[threading.Thread] = None
_LAST_SCAN_SUMMARY: Dict[str, Any] = {}

DEFAULT_PORTFOLIO: Dict[str, Any] = {
    "cash_vnd": 150_000_000,
    "risk_profile": "balanced",
    "holdings": [
        {"symbol": "FPT", "shares": 1200, "avg_price": 46.5},
        {"symbol": "VCB", "shares": 1500, "avg_price": 57.0},
        {"symbol": "HPG", "shares": 3000, "avg_price": 25.8},
    ],
}

DEFAULT_ALERT_CONFIG: Dict[str, Any] = {
    "enabled": False,
    "poll_interval_sec": 90,
    "target_email": "",
    "sender_email": "",
    "app_password": "",
    "smtp_host": "smtp.gmail.com",
    "smtp_port": 587,
    "min_news_sentiment_abs": 22,
    "alert_on_portfolio_news": True,
    "alert_on_portfolio_tranche": True,
    "alert_on_vn100_opportunity": True,
    "gsheets_webhook_url": "",
    "gsheets_portfolio_url": "",
    "gsheets_token": "",
    "telegram_bot_token": "",
    "telegram_chat_id": "",
    "discord_webhook_url": "",
    "generic_webhook_url": "",
}


def _now_str() -> str:
    return datetime.datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S")


def _mask_secret(s: str) -> str:
    raw = str(s or "").strip()
    if not raw:
        return ""
    if len(raw) <= 4:
        return "****"
    return raw[:2] + "••••••" + raw[-2:]


def read_job_hub_gmail_credentials() -> Dict[str, str]:
    """Safely read existing active Gmail + App Password from sibling semi-auto-job-hub .env.local if present."""
    if not JOB_HUB_ENV_PATH.is_file():
        return {}
    try:
        data = json.loads(JOB_HUB_ENV_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            if isinstance(data.get("accounts"), list) and data["accounts"]:
                active_id = data.get("active_account_id")
                acc = next((a for a in data["accounts"] if a.get("id") == active_id), data["accounts"][0])
                if acc.get("email") and acc.get("app_password"):
                    return {"sender_email": str(acc["email"]), "app_password": str(acc["app_password"])}
            if data.get("sender_email") and data.get("app_password"):
                return {"sender_email": str(data["sender_email"]), "app_password": str(data["app_password"])}
    except Exception:
        pass
    return {}


def load_portfolio_state() -> Dict[str, Any]:
    with _LOCK:
        if PORTFOLIO_STATE_FILE.is_file():
            try:
                raw = json.loads(PORTFOLIO_STATE_FILE.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and "holdings" in raw:
                    return raw
            except Exception:
                pass
    return dict(DEFAULT_PORTFOLIO)


def _normalize_portfolio_dict(raw: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "cash_vnd": max(0.0, float(raw.get("cash_vnd") or 0.0)),
        "risk_profile": str(raw.get("risk_profile") or "balanced"),
        "holdings": [
            {
                "symbol": str(h.get("symbol") or "").upper().strip(),
                "shares": float(h.get("shares") or 0),
                "avg_price": float(h.get("avg_price") or 0),
            }
            for h in (raw.get("holdings") or [])
            if str(h.get("symbol") or "").strip() and float(h.get("shares") or 0) > 0
        ],
        "updated_at": str(raw.get("updated_at") or _now_str()),
    }


def load_portfolio_state_cloud() -> Dict[str, Any]:
    """
    Load portfolio in serverless/cloud priority order:
      1. Google Sheets Web App GET (?action=portfolio&token=...) if configured
      2. Environment variable PORTFOLIO_JSON (GitHub Actions Secret)
      3. Local data/portfolio_state.json
      4. DEFAULT_PORTFOLIO fallback
    """
    with _LOCK:
        cfg = _load_alert_config_unlocked()
    gs_url = str(os.environ.get("GSHEETS_PORTFOLIO_URL") or cfg.get("gsheets_portfolio_url") or "").strip()
    gs_tok = str(os.environ.get("GSHEETS_TOKEN") or cfg.get("gsheets_token") or "").strip()
    if gs_url.startswith("http"):
        try:
            sep = "&" if "?" in gs_url else "?"
            params = {"action": "portfolio"}
            if gs_tok:
                params["token"] = gs_tok
            req_url = f"{gs_url}{sep}{urllib.parse.urlencode(params)}"
            req = urllib.request.Request(req_url, headers={"User-Agent": "VN100QuantCloud/1.0"})
            with urllib.request.urlopen(req, timeout=8.0) as resp:
                raw = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if isinstance(raw, dict) and isinstance(raw.get("holdings"), list):
                return _normalize_portfolio_dict(raw)
        except Exception:
            pass

    env_pf = str(os.environ.get("PORTFOLIO_JSON") or "").strip()
    if env_pf:
        try:
            raw = json.loads(env_pf)
            if isinstance(raw, dict) and isinstance(raw.get("holdings"), list):
                return _normalize_portfolio_dict(raw)
        except Exception:
            pass

    return load_portfolio_state()


def filter_and_mark_dedup(
    keys_with_ttl: List[Tuple[str, int]],
    dry_run: bool = False,
    dedup_file: Path = CLOUD_DEDUP_FILE,
) -> Set[str]:
    """
    Check raw alert keys against a SHA-256 hashed persistent cooldown store.
    Stores ONLY sha256(key)[:20] -> expiry_epoch (safe for GitHub Actions cache).
    Returns the subset of raw keys that are fresh (not inside cooldown).
    """
    now = time.time()
    store: Dict[str, float] = {}
    with _LOCK:
        if dedup_file.is_file():
            try:
                loaded = json.loads(dedup_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    store = {
                        str(k): float(v)
                        for k, v in loaded.items()
                        if isinstance(v, (int, float)) and float(v) > now
                    }
            except Exception:
                store = {}

        fresh: Set[str] = set()
        for raw_key, ttl_sec in keys_with_ttl:
            if not raw_key:
                continue
            h = hashlib.sha256(raw_key.encode("utf-8", errors="ignore")).hexdigest()[:20]
            exp = store.get(h, 0.0)
            if exp <= now:
                fresh.add(raw_key)
                if not dry_run:
                    store[h] = now + max(60, int(ttl_sec))

        if not dry_run:
            dedup_file.parent.mkdir(parents=True, exist_ok=True)
            # Cap file size cleanly
            if len(store) > 1200:
                top = sorted(store.items(), key=lambda kv: kv[1], reverse=True)[:1000]
                store = dict(top)
            dedup_file.write_text(json.dumps(store, indent=2), encoding="utf-8")
    return fresh


def save_portfolio_state(payload: Dict[str, Any]) -> Dict[str, Any]:
    clean = {
        "cash_vnd": max(0.0, float(payload.get("cash_vnd") or 0.0)),
        "risk_profile": str(payload.get("risk_profile") or "balanced"),
        "holdings": [
            {
                "symbol": str(h.get("symbol") or "").upper().strip(),
                "shares": float(h.get("shares") or 0),
                "avg_price": float(h.get("avg_price") or 0),
            }
            for h in (payload.get("holdings") or [])
            if str(h.get("symbol") or "").strip() and float(h.get("shares") or 0) > 0
        ],
        "updated_at": _now_str(),
    }
    with _LOCK:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        PORTFOLIO_STATE_FILE.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    return clean


def _load_alert_config_unlocked() -> Dict[str, Any]:
    cfg = dict(DEFAULT_ALERT_CONFIG)
    if ALERT_CONFIG_FILE.is_file():
        try:
            raw = json.loads(ALERT_CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                cfg.update(raw)
        except Exception:
            pass
    if not cfg.get("app_password"):
        jh = read_job_hub_gmail_credentials()
        if jh.get("app_password"):
            cfg["sender_email"] = jh["sender_email"]
            cfg["app_password"] = jh["app_password"]

    # Cloud / GitHub Actions environment variable overrides (take precedence when set)
    env_map = {
        "GMAIL_SENDER": ("sender_email", False),
        "GMAIL_APP_PASSWORD": ("app_password", True),
        "TARGET_EMAIL": ("target_email", False),
        "GSHEETS_WEBHOOK_URL": ("gsheets_webhook_url", False),
        "GSHEETS_PORTFOLIO_URL": ("gsheets_portfolio_url", False),
        "GSHEETS_TOKEN": ("gsheets_token", False),
        "TELEGRAM_BOT_TOKEN": ("telegram_bot_token", False),
        "TELEGRAM_CHAT_ID": ("telegram_chat_id", False),
        "DISCORD_WEBHOOK_URL": ("discord_webhook_url", False),
        "GENERIC_WEBHOOK_URL": ("generic_webhook_url", False),
    }
    for env_k, (cfg_k, strip_spaces) in env_map.items():
        val = str(os.environ.get(env_k) or "").strip()
        if val:
            cfg[cfg_k] = val.replace(" ", "") if strip_spaces else val
    return cfg


def get_public_alert_config() -> Dict[str, Any]:
    with _LOCK:
        cfg = _load_alert_config_unlocked()
    return {
        "ok": True,
        "enabled": bool(cfg.get("enabled")),
        "poll_interval_sec": int(cfg.get("poll_interval_sec") or 90),
        "target_email": str(cfg.get("target_email") or ""),
        "sender_email": str(cfg.get("sender_email") or ""),
        "has_app_password": bool(cfg.get("app_password")),
        "masked_password": _mask_secret(cfg.get("app_password") or ""),
        "has_job_hub_credentials": bool(read_job_hub_gmail_credentials().get("app_password")),
        "min_news_sentiment_abs": int(cfg.get("min_news_sentiment_abs") or 22),
        "alert_on_portfolio_news": bool(cfg.get("alert_on_portfolio_news", True)),
        "alert_on_portfolio_tranche": bool(cfg.get("alert_on_portfolio_tranche", True)),
        "alert_on_vn100_opportunity": bool(cfg.get("alert_on_vn100_opportunity", True)),
        "gsheets_webhook_url": str(cfg.get("gsheets_webhook_url") or ""),
        "telegram_bot_token_masked": _mask_secret(cfg.get("telegram_bot_token") or ""),
        "has_telegram": bool(cfg.get("telegram_bot_token") and cfg.get("telegram_chat_id")),
        "telegram_chat_id": str(cfg.get("telegram_chat_id") or ""),
        "discord_webhook_url": str(cfg.get("discord_webhook_url") or ""),
        "generic_webhook_url": str(cfg.get("generic_webhook_url") or ""),
        "last_scan": _LAST_SCAN_SUMMARY,
    }


def save_alert_config(patch: Dict[str, Any]) -> Dict[str, Any]:
    with _LOCK:
        cfg = _load_alert_config_unlocked()
        if patch.get("import_from_job_hub"):
            jh = read_job_hub_gmail_credentials()
            if jh.get("app_password"):
                cfg["sender_email"] = jh["sender_email"]
                cfg["app_password"] = jh["app_password"]
        for key in (
            "enabled", "alert_on_portfolio_news", "alert_on_portfolio_tranche", "alert_on_vn100_opportunity"
        ):
            if key in patch:
                cfg[key] = bool(patch[key])
        if "poll_interval_sec" in patch:
            cfg["poll_interval_sec"] = max(30, min(3600, int(patch["poll_interval_sec"] or 90)))
        if "min_news_sentiment_abs" in patch:
            cfg["min_news_sentiment_abs"] = max(5, min(90, int(patch["min_news_sentiment_abs"] or 22)))
        for s_key in (
            "target_email", "sender_email", "gsheets_webhook_url",
            "telegram_chat_id", "discord_webhook_url", "generic_webhook_url"
        ):
            if s_key in patch and patch[s_key] is not None:
                cfg[s_key] = str(patch[s_key]).strip()
        if patch.get("app_password"):
            cfg["app_password"] = str(patch["app_password"]).replace(" ", "").strip()
        if patch.get("telegram_bot_token"):
            cfg["telegram_bot_token"] = str(patch["telegram_bot_token"]).strip()

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ALERT_CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return get_public_alert_config()


def load_alerts_log() -> List[Dict[str, Any]]:
    with _LOCK:
        if ALERTS_LOG_FILE.is_file():
            try:
                raw = json.loads(ALERTS_LOG_FILE.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    return raw
            except Exception:
                pass
    return []


def _append_alerts_log(new_items: List[Dict[str, Any]]) -> None:
    if not new_items:
        return
    with _LOCK:
        existing = []
        if ALERTS_LOG_FILE.is_file():
            try:
                existing = json.loads(ALERTS_LOG_FILE.read_text(encoding="utf-8")) or []
            except Exception:
                existing = []
        merged = (new_items + existing)[:120]
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ALERTS_LOG_FILE.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")


def send_gmail_alert_email(
    subject: str,
    html_body: str,
    text_body: str,
    sender_name: str = "VN100 Quant Radar",
) -> Dict[str, Any]:
    """Dispatch real-time SMTP email via Gmail App Password (supports comma-separated targets)."""
    with _LOCK:
        cfg = _load_alert_config_unlocked()
    sender = str(cfg.get("sender_email") or "").strip()
    pwd = str(cfg.get("app_password") or "").replace(" ", "").strip()
    raw_target = str(cfg.get("target_email") or sender).strip()
    targets = [x.strip() for x in raw_target.split(",") if x.strip()]
    if not sender or not pwd or not targets:
        return {"ok": False, "error": "Chưa có Gmail hoặc App Password (bấm 'Dùng Gmail từ Job Hub local' hoặc nhập App Password)."}

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"{sender_name} <{sender}>"
    msg["To"] = ", ".join(targets)
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    try:
        with smtplib.SMTP(str(cfg.get("smtp_host") or "smtp.gmail.com"), int(cfg.get("smtp_port") or 587), timeout=20) as srv:
            srv.ehlo()
            srv.starttls()
            srv.ehlo()
            srv.login(sender, pwd)
            srv.send_message(msg, to_addrs=targets)
        return {"ok": True, "to": ", ".join(targets), "from": sender, "sent_at": _now_str()}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def push_to_gsheets_webhook(webhook_url: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Push JSON payload (Portfolio, Signals, Alerts) to user's Google Apps Script Web App."""
    url = str(webhook_url or "").strip()
    if not url or not url.startswith("http"):
        return {"ok": False, "error": "Chưa cấu hình Google Sheets Web App URL hợp lệ."}
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "VN100QuantPro/4.0"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            txt = resp.read().decode("utf-8", errors="ignore")
        return {"ok": True, "status": resp.status, "response": txt[:300]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def dispatch_external_webhooks(alerts: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Forward alerts to Google Sheets, Telegram, Discord, or generic n8n/Make Webhook if configured."""
    if not alerts:
        return {"dispatched": []}
    with _LOCK:
        cfg = _load_alert_config_unlocked()

    dispatched: List[str] = []
    summary_text = "\n".join(
        f"• [{al.get('symbol') or 'VN100'}] {al.get('title')} — {al.get('detail')}"
        for al in alerts[:8]
    )

    if cfg.get("gsheets_webhook_url"):
        r = push_to_gsheets_webhook(cfg["gsheets_webhook_url"], {"alerts": alerts})
        if r.get("ok"):
            dispatched.append("google_sheets")

    if cfg.get("telegram_bot_token") and cfg.get("telegram_chat_id"):
        try:
            tg_url = f"https://api.telegram.org/bot{cfg['telegram_bot_token']}/sendMessage"
            req = urllib.request.Request(
                tg_url,
                data=json.dumps({"chat_id": cfg["telegram_chat_id"], "text": f"🚨 VN100 Quant Alert:\n{summary_text}"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=6.0).read()
            dispatched.append("telegram")
        except Exception:
            pass

    if cfg.get("discord_webhook_url"):
        try:
            req = urllib.request.Request(
                cfg["discord_webhook_url"],
                data=json.dumps({"content": f"**🚨 VN100 Quant Alert ({_now_str()})**\n{summary_text[:1800]}"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=6.0).read()
            dispatched.append("discord")
        except Exception:
            pass

    if cfg.get("generic_webhook_url"):
        try:
            req = urllib.request.Request(
                cfg["generic_webhook_url"],
                data=json.dumps({"triggered_at": _now_str(), "alerts": alerts}, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=6.0).read()
            dispatched.append("webhook")
        except Exception:
            pass

    return {"dispatched": dispatched}


def run_alert_scan_now(
    portfolio_payload: Optional[Dict[str, Any]] = None,
    send_notifications: bool = True,
    force_refresh_news: bool = True,
) -> Dict[str, Any]:
    """
    Scan live VN100 prices + live Vietnamese news immediately to surface:
      - Portfolio news alerts
      - Portfolio buy-ladder / sell-ladder / stop-loss triggers
      - High-impact VN100 catalyst opportunities
    Deduplicates against alerts already fired in last 4 hours.
    """
    global _LAST_SCAN_SUMMARY
    import quant_engine

    pf_input = portfolio_payload or load_portfolio_state()
    pf_symbols = {str(h.get("symbol") or "").upper().strip() for h in (pf_input.get("holdings") or []) if h.get("symbol")}
    with _LOCK:
        cfg = _load_alert_config_unlocked()
    min_abs = int(cfg.get("min_news_sentiment_abs") or 22)

    news_res = news_hub.fetch_all_vn_news(force_refresh=force_refresh_news, portfolio_symbols=pf_symbols)
    pf_analysis = quant_engine.analyze_portfolio(pf_input) if pf_symbols else {"holdings": []}

    existing_log = load_alerts_log()
    recent_cutoff = time.time() - 4 * 3600
    recent_keys: Set[str] = {
        str(x.get("dedup_key") or "")
        for x in existing_log
        if float(x.get("ts") or 0) > recent_cutoff
    }

    candidates: List[Dict[str, Any]] = []
    now_ts = time.time()
    now_s = _now_str()

    # 1. Portfolio price tranche alerts
    if cfg.get("alert_on_portfolio_tranche", True):
        for h in pf_analysis.get("holdings") or []:
            sym = h["symbol"]
            cur = float(h.get("current_price") or 0.0)
            if cur <= 0:
                continue
            b_list = h.get("buy_ladder") or []
            s_list = h.get("sell_ladder") or []
            for b in b_list:
                bp = float(b.get("price") or 0.0)
                if cur <= bp * 1.005:
                    dkey = f"BUY|{sym}|{bp}"
                    candidates.append({
                        "dedup_key": dkey,
                        "ts": now_ts,
                        "triggered_at": now_s,
                        "priority": "HIGH",
                        "symbol": sym,
                        "kind": f"CHẠM MỐC {b.get('label', 'MUA')}",
                        "title": f"{sym} chạm vùng Nhồi lệnh Mua {bp}K (Live: {cur:.1f}K)",
                        "detail": f"Phân bổ gợi ý {b.get('alloc_pct', 25)}% tiền mặt • Kỳ vọng 1M: {h.get('expected_return_1m_pct', 0):+.1f}% • Winrate: {h.get('winrate_pct', 55)}%",
                        "url": "http://127.0.0.1:8085/",
                        "in_portfolio": True,
                    })
                    break
            for s in s_list:
                sp = float(s.get("price") or 0.0)
                if cur >= sp * 0.995:
                    dkey = f"SELL|{sym}|{sp}"
                    candidates.append({
                        "dedup_key": dkey,
                        "ts": now_ts,
                        "triggered_at": now_s,
                        "priority": "HIGH",
                        "symbol": sym,
                        "kind": f"CHẠM MỐC {s.get('label', 'BÁN')}",
                        "title": f"{sym} chạm mục tiêu Chốt lời {sp}K (Live: {cur:.1f}K)",
                        "detail": f"Khuyến nghị chốt {s.get('alloc_pct', 25)}% khối lượng • Lãi tạm tính: {h.get('unrealized_pnl_pct', 0):+.2f}%",
                        "url": "http://127.0.0.1:8085/",
                        "in_portfolio": True,
                    })
                    break

    # 2. Live News Alerts (Portfolio + VN100 Opportunities)
    for it in news_res.get("items") or []:
        tks = it.get("tickers") or []
        if not tks:
            continue
        sc = int(it.get("sentiment_score") or 0)
        in_pf = any(t in pf_symbols for t in tks)
        if in_pf and cfg.get("alert_on_portfolio_news", True) and (abs(sc) >= min_abs or it.get("urgency") == "BREAKING"):
            sym = next(t for t in tks if t in pf_symbols)
            candidates.append({
                "dedup_key": f"NEWS|{it['id']}",
                "ts": now_ts,
                "triggered_at": now_s,
                "priority": "BREAKING" if it.get("urgency") == "BREAKING" else "HIGH",
                "symbol": sym,
                "kind": "TIN NÓNG DANH MỤC" if sc >= 0 else "CẢNH BÁO RỦI RO DANH MỤC",
                "title": it["title"],
                "detail": f"Sentiment: {sc:+d} ({it['sentiment_label']}) • Xúc tác: {', '.join(it.get('catalysts') or [])} • Nguồn: {it['source']}",
                "url": it["url"],
                "in_portfolio": True,
            })
        elif (not in_pf) and cfg.get("alert_on_vn100_opportunity", True) and it.get("age_hours", 99) <= 6.0 and sc >= max(min_abs + 8, 28):
            sym = tks[0]
            candidates.append({
                "dedup_key": f"OPP|{it['id']}",
                "ts": now_ts,
                "triggered_at": now_s,
                "priority": "OPPORTUNITY",
                "symbol": sym,
                "kind": "CƠ HỘI VN100 MỚI",
                "title": f"[{sym}] {it['title']}",
                "detail": f"Tin tích cực mạnh ({sc:+d}) • {', '.join(it.get('catalysts') or [])} • Nguồn: {it['source']}",
                "url": it["url"],
                "in_portfolio": False,
            })

    fresh_alerts = [c for c in candidates if c["dedup_key"] not in recent_keys][:12]
    email_res: Dict[str, Any] = {"ok": False, "skipped": True}
    ext_res: Dict[str, Any] = {"dispatched": []}

    if fresh_alerts:
        _append_alerts_log(fresh_alerts)
        if send_notifications:
            if cfg.get("app_password"):
                rows_html = "".join(
                    f"""
                    <tr>
                      <td style="padding:8px;border-bottom:1px solid #e2e8f0;"><b>{al['symbol']}</b><br><small>{al['kind']}</small></td>
                      <td style="padding:8px;border-bottom:1px solid #e2e8f0;"><a href="{al['url']}"><b>{al['title']}</b></a><br><span style="color:#475569;font-size:12px;">{al['detail']}</span></td>
                    </tr>
                    """
                    for al in fresh_alerts
                )
                html_body = f"""
                <div style="font-family:Segoe UI,Arial,sans-serif;max-width:680px;margin:0 auto;color:#0f172a;">
                  <h2 style="margin:0 0 6px;color:#0284c7;">VN100 Quant Radar — Cảnh báo Tức Thời</h2>
                  <p style="margin:0 0 12px;font-size:13px;color:#475569;">Phát hiện {len(fresh_alerts)} tín hiệu mới lúc {now_s} (ưu tiên mã trong Danh mục đầu tư).</p>
                  <table style="width:100%;border-collapse:collapse;border:1px solid #e2e8f0;">
                    <thead><tr style="background:#f1f5f9;"><th style="text-align:left;padding:8px;">Mã / Loại</th><th style="text-align:left;padding:8px;">Nội dung &amp; Hành động</th></tr></thead>
                    <tbody>{rows_html}</tbody>
                  </table>
                </div>
                """
                txt_body = "\n\n".join(f"[{al['symbol']} - {al['kind']}] {al['title']}\n{al['detail']}\n{al['url']}" for al in fresh_alerts)
                email_res = send_gmail_alert_email(
                    subject=f"[VN100 Quant] {len(fresh_alerts)} cảnh báo mới ({', '.join(sorted({a['symbol'] for a in fresh_alerts}))})",
                    html_body=html_body,
                    text_body=txt_body,
                )
            ext_res = dispatch_external_webhooks(fresh_alerts)

    _LAST_SCAN_SUMMARY = {
        "scanned_at": now_s,
        "news_checked": news_res.get("total", 0),
        "candidates_found": len(candidates),
        "fresh_alerts_sent": len(fresh_alerts),
        "email_result": email_res,
        "external_webhooks": ext_res.get("dispatched", []),
    }
    return {
        "ok": True,
        **_LAST_SCAN_SUMMARY,
        "fresh_alerts": fresh_alerts,
    }


def _watcher_loop() -> None:
    time.sleep(10)
    while True:
        try:
            with _LOCK:
                cfg = _load_alert_config_unlocked()
            enabled = bool(cfg.get("enabled"))
            interval = max(45, int(cfg.get("poll_interval_sec") or 90))
            if enabled:
                run_alert_scan_now(send_notifications=True, force_refresh_news=True)
        except Exception:
            interval = 90
        time.sleep(interval)


def start_background_watcher() -> None:
    global _WATCHER_THREAD
    if _WATCHER_THREAD is None or not _WATCHER_THREAD.is_alive():
        _WATCHER_THREAD = threading.Thread(target=_watcher_loop, name="VN100AlertWatcher", daemon=True)
        _WATCHER_THREAD.start()
