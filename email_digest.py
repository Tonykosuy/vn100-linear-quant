"""
Magazine-Grade Visual HTML Email Builders for VN100 Quant 24/7 Cloud System:
  1. build_morning_newspaper_email   — Daily Morning Brief (07:25 VN) with article thumbnails,
     portfolio corner, VN100 corporate, domestic macro/news, international headlines & ATO watchlist.
  2. build_eod_portfolio_report_email — End-of-Day Portfolio P&L + 1-decimal Buy/Sell Ladders +
     Full VN100 <=5% Buy-Zone deep analyses + Early Breakout setups + 8-Theory Crash Scorecard.
  3. build_urgent_alert_email         — Intraday High-Priority Radar for Market Crash / Rally FTD-ZBT,
     Portfolio Buy/Sell/SL triggers, VN100 <=5% Buy-Zone alerts & Breaking Portfolio News.
"""

from __future__ import annotations

import datetime
import html
import math
from typing import Any, Dict, List, Optional, Tuple

VN_TZ = datetime.timezone(datetime.timedelta(hours=7))


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _sf(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or isinstance(val, bool):
            return default
        f = float(val)
        return f if math.isfinite(f) else default
    except Exception:
        return default


def _fmt_vnd(val: Any, signed: bool = False) -> str:
    n = _sf(val, 0.0)
    sign = "+" if (signed and n > 0) else ("-" if n < 0 else "")
    abs_n = abs(n)
    if abs_n >= 1_000_000_000:
        return f"{sign}{abs_n / 1_000_000_000:,.2f} tỷ đ".replace(",", ".")
    return f"{sign}{abs_n:,.0f} đ".replace(",", ".")


def _fmt_vnd_short(val: Any) -> str:
    n = _sf(val, 0.0)
    sign = "+" if n > 0 else ("-" if n < 0 else "")
    abs_n = abs(n)
    if abs_n >= 1_000_000:
        return f"{sign}{abs_n / 1_000_000:.2f}tr".replace(".", ",")
    if abs_n >= 1_000:
        return f"{sign}{abs_n / 1_000:.0f}k"
    return f"{sign}{abs_n:.0f}đ"


def _fmt_pct(val: Any, signed: bool = True) -> str:
    n = _sf(val, 0.0)
    return f"{n:+.2f}%" if signed else f"{n:.2f}%"


def _pct_color(val: Any) -> str:
    n = _sf(val, 0.0)
    if n > 0.001:
        return "#059669"
    if n < -0.001:
        return "#dc2626"
    return "#64748b"


def _score_badge_style(score: float, inverse_risk: bool = False) -> Tuple[str, str]:
    """Return (bg_color, text_color) for a 0-100 score badge."""
    if inverse_risk:
        if score >= 73:
            return "#fee2e2", "#991b1b"
        if score >= 55:
            return "#ffedd5", "#9a3412"
        if score >= 35:
            return "#fef3c7", "#92400e"
        return "#d1fae5", "#065f46"
    if score >= 68:
        return "#d1fae5", "#065f46"
    if score >= 54:
        return "#e0f2fe", "#075985"
    if score >= 40:
        return "#fef3c7", "#92400e"
    return "#fee2e2", "#991b1b"


def _wrap_email_shell(title: str, preheader: str, body_inner: str) -> str:
    return f"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{_esc(title)}</title>
</head>
<body style="margin:0;padding:0;background-color:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#0f172a;">
  <div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;">{_esc(preheader)}</div>
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:#f1f5f9;">
    <tr>
      <td align="center" style="padding:18px 10px 28px 10px;">
        <table role="presentation" width="700" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:700px;">
          {body_inner}
          <tr>
            <td style="padding:14px 8px 0 8px;text-align:center;font-size:11px;line-height:1.5;color:#64748b;">
              VN100 Quant Pro • Tự động tổng hợp dữ liệu SSI iBoard, DNSE/Entrade, Simplize &amp; Yahoo Macro.<br />
              Lưu ý: Mốc giá &amp; xác suất mang tính hỗ trợ quyết định định lượng, luôn tuân thủ kỷ luật Stop-Loss.
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


def _section_header_row(icon: str, title: str, subtitle: str = "", badge_text: str = "") -> str:
    badge_html = (
        f'<span style="display:inline-block;background:#e0f2fe;color:#0369a1;font-size:11px;font-weight:700;padding:3px 9px;border-radius:999px;">{_esc(badge_text)}</span>'
        if badge_text else ""
    )
    sub_html = f'<div style="font-size:12px;color:#64748b;margin-top:2px;">{_esc(subtitle)}</div>' if subtitle else ""
    return f"""
    <tr>
      <td style="padding:14px 18px 8px 18px;border-bottom:1px solid #e2e8f0;background:#ffffff;border-radius:12px 12px 0 0;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
          <tr>
            <td style="font-size:16px;font-weight:800;color:#0f172a;">{icon} {_esc(title)}{sub_html}</td>
            <td align="right" valign="middle">{badge_html}</td>
          </tr>
        </table>
      </td>
    </tr>"""


def _regime_banner_card(regime: Dict[str, Any]) -> str:
    crash = _sf(regime.get("crash_risk_score"), 35.0)
    rally = _sf(regime.get("rally_opportunity_score"), 40.0)
    r_code = str(regime.get("regime_code") or "CAUTION")
    r_label = str(regime.get("regime_label_vi") or "THẬN TRỌNG")
    guidance = str(regime.get("equity_guidance_vi") or "")
    rally_lbl = str(regime.get("rally_label_vi") or "")
    vni_c = _sf(regime.get("vni_close"), 0.0)
    vni_chg = _sf(regime.get("vni_change_1d_pct"), 0.0)
    ab50 = _sf(regime.get("pct_vn100_above_ma50"), 50.0)
    f_net = _sf(regime.get("foreign_net_bil"), 0.0)
    fl_hits = int(regime.get("floor_hits") or 0)

    if r_code == "RED_ALERT":
        accent, bg_tint, txt_dark = "#dc2626", "#fef2f2", "#991b1b"
    elif r_code == "HIGH_RISK":
        accent, bg_tint, txt_dark = "#ea580c", "#fff7ed", "#9a3412"
    elif r_code == "CAUTION":
        accent, bg_tint, txt_dark = "#d97706", "#fffbeb", "#92400e"
    else:
        accent, bg_tint, txt_dark = "#059669", "#ecfdf5", "#065f46"

    crash_w = max(4, min(100, int(round(crash))))
    rally_w = max(4, min(100, int(round(rally))))
    bt = regime.get("backtest_5y") or {}
    bt_txt = ""
    if bt.get("ok"):
        bt_txt = (
            f"Kiểm chứng 5 năm VN-Index ({bt.get('bars_tested', 0)} phiên): "
            f"nhận diện sớm <b>{bt.get('detected_early_count', 0)}/{bt.get('drawdowns_ge_10pct', 0)}</b> cú sập ≥10% "
            f"(<b>{bt.get('early_detection_rate_pct', 0)}%</b>, sớm TB <b>{bt.get('avg_lead_days_before_trough', 0)}</b> phiên trước đáy) • "
            f"FTD tăng sau 20 phiên: Winrate <b>{bt.get('ftd_winrate_20d_pct', 0)}%</b> ({bt.get('ftd_avg_ret_20d_pct', 0):+.2f}%)."
        )

    triggers = regime.get("rally_active_triggers") or []
    trig_badges = " ".join(
        f'<span style="display:inline-block;background:#d1fae5;color:#065f46;font-size:10px;font-weight:700;padding:2px 7px;border-radius:4px;margin-right:4px;">⚡ {_esc(t)}</span>'
        for t in triggers
    )

    return f"""
    <tr>
      <td style="padding-bottom:14px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#ffffff;border:1px solid #e2e8f0;border-left:5px solid {accent};border-radius:12px;">
          <tr>
            <td style="padding:14px 18px;background:{bg_tint};border-radius:0 12px 0 0;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>
                  <td>
                    <div style="font-size:11px;font-weight:700;letter-spacing:0.06em;color:{txt_dark};text-transform:uppercase;">CHẾ ĐỘ THỊ TRƯỜNG &amp; RADAR RỦI RO</div>
                    <div style="font-size:17px;font-weight:800;color:{txt_dark};margin-top:3px;">{_esc(r_label)}</div>
                  </td>
                  <td align="right" valign="top">
                    <span style="display:inline-block;background:#ffffff;border:1px solid {accent};color:{txt_dark};padding:5px 10px;border-radius:8px;font-size:12px;font-weight:800;">
                      VN-Index: {vni_c:,.2f} (<span style="color:{_pct_color(vni_chg)};">{vni_chg:+.2f}%</span>)
                    </span>
                  </td>
                </tr>
              </table>
              <div style="font-size:12.5px;color:#1e293b;margin-top:6px;"><strong>Khuyến nghị tỷ trọng:</strong> {_esc(guidance)}</div>
            </td>
          </tr>
          <tr>
            <td style="padding:12px 18px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>
                  <td width="48%" valign="top" style="padding-right:10px;">
                    <div style="font-size:12px;font-weight:700;color:#334155;">🛡️ Điểm Rủi Ro Sập Sớm (8 Quy Luật): <span style="color:{accent};">{crash:.1f}/100</span></div>
                    <div style="width:100%;height:8px;background:#e2e8f0;border-radius:999px;margin-top:5px;overflow:hidden;">
                      <div style="width:{crash_w}%;height:8px;background:{accent};border-radius:999px;"></div>
                    </div>
                    <div style="font-size:11px;color:#64748b;margin-top:5px;">VN100 &gt;MA50: <b>{ab50:.0f}%</b> • Sàn: <b>{fl_hits}</b> • Ngoại: <b>{f_net:+.0f} tỷ</b></div>
                  </td>
                  <td width="4%"></td>
                  <td width="48%" valign="top">
                    <div style="font-size:12px;font-weight:700;color:#334155;">🚀 Điểm Sóng Tăng Sớm (FTD / ZBT): <span style="color:#0284c7;">{rally:.1f}/100</span></div>
                    <div style="width:100%;height:8px;background:#e2e8f0;border-radius:999px;margin-top:5px;overflow:hidden;">
                      <div style="width:{rally_w}%;height:8px;background:#0284c7;border-radius:999px;"></div>
                    </div>
                    <div style="font-size:11px;color:#64748b;margin-top:5px;">{_esc(rally_lbl)} {trig_badges}</div>
                  </td>
                </tr>
              </table>
              {f'<div style="margin-top:10px;padding:8px 10px;background:#f8fafc;border-radius:8px;font-size:11.5px;color:#475569;">📈 {bt_txt}</div>' if bt_txt else ''}
            </td>
          </tr>
        </table>
      </td>
    </tr>"""


def _macro_strip_card(regime: Dict[str, Any]) -> str:
    gm = (regime.get("global_macro") or {}).get("assets") or []
    if not gm:
        return ""
    cells = []
    for a in gm[:6]:
        code = str(a.get("code") or "")
        price = a.get("price")
        chg = _sf(a.get("change_1d_pct"), 0.0)
        p_str = f"{price:,.2f}" if price is not None else "N/A"
        c_col = _pct_color(-chg if "VIX" in code or "DXY" in code else chg)
        cells.append(f"""
          <td width="16.6%" align="center" style="padding:8px 4px;border-right:1px solid #e2e8f0;">
            <div style="font-size:10.5px;font-weight:700;color:#64748b;">{_esc(code)}</div>
            <div style="font-size:13px;font-weight:800;color:#0f172a;margin-top:2px;">{p_str}</div>
            <div style="font-size:11px;font-weight:700;color:{c_col};">{chg:+.2f}%</div>
          </td>""")
    return f"""
    <tr>
      <td style="padding-bottom:14px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#ffffff;border:1px solid #e2e8f0;border-radius:10px;">
          <tr>{"".join(cells)}</tr>
        </table>
      </td>
    </tr>"""


def _article_card_html(art: Dict[str, Any], highlight_portfolio: bool = False) -> str:
    title = str(art.get("title") or "")
    url = str(art.get("url") or "#")
    summary = str(art.get("summary") or "")
    source = str(art.get("source") or "")
    pub = str(art.get("published_at") or "")
    sc = int(art.get("sentiment_score") or 0)
    s_lbl = str(art.get("sentiment_label") or "Trung lập")
    img_url = str(art.get("image_url") or "").strip()
    tickers = art.get("tickers") or []

    if sc >= 14:
        s_bg, s_fg = "#d1fae5", "#065f46"
    elif sc <= -14:
        s_bg, s_fg = "#fee2e2", "#991b1b"
    else:
        s_bg, s_fg = "#f1f5f9", "#475569"

    if img_url.startswith("http://") or img_url.startswith("https://"):
        thumb_html = (
            f'<a href="{_esc(url)}" target="_blank" style="text-decoration:none;">'
            f'<img src="{_esc(img_url)}" alt="{_esc(source)}" width="132" height="88" '
            f'style="display:block;width:132px;height:88px;object-fit:cover;border-radius:8px;border:1px solid #e2e8f0;" />'
            f'</a>'
        )
    else:
        badge_txt = tickers[0] if tickers else (source.split()[0][:10] if source else "NEWS")
        thumb_html = (
            f'<a href="{_esc(url)}" target="_blank" style="text-decoration:none;">'
            f'<div style="width:132px;height:88px;border-radius:8px;background:linear-gradient(135deg,#0f172a,#1e3a8a);'
            f'color:#f8fafc;text-align:center;line-height:88px;font-size:14px;font-weight:800;letter-spacing:0.04em;">'
            f'{_esc(badge_txt)}</div></a>'
        )

    tk_badges = "".join(
        f'<span style="display:inline-block;background:{"#fef3c7" if highlight_portfolio else "#e0f2fe"};'
        f'color:{"#92400e" if highlight_portfolio else "#0369a1"};font-size:10px;font-weight:800;'
        f'padding:2px 6px;border-radius:4px;margin-right:4px;">{_esc(tk)}</span>'
        for tk in tickers[:4]
    )
    border_left = "border-left:4px solid #0284c7;" if highlight_portfolio else ""
    summary_short = summary[:175] + ("..." if len(summary) > 175 else "")

    return f"""
    <tr>
      <td style="padding:11px 16px;border-bottom:1px solid #f1f5f9;{border_left}">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
          <tr>
            <td width="142" valign="top" style="padding-right:12px;">{thumb_html}</td>
            <td valign="top">
              <div style="margin-bottom:4px;">
                {tk_badges}
                <span style="display:inline-block;background:{s_bg};color:{s_fg};font-size:10px;font-weight:700;padding:2px 6px;border-radius:4px;">
                  {_esc(s_lbl)} ({sc:+d})
                </span>
              </div>
              <a href="{_esc(url)}" target="_blank" style="font-size:14px;font-weight:700;line-height:1.35;color:#0f172a;text-decoration:none;">
                {_esc(title)}
              </a>
              <div style="font-size:12px;line-height:1.45;color:#475569;margin-top:4px;">{_esc(summary_short)}</div>
              <div style="font-size:11px;color:#94a3b8;margin-top:4px;">{_esc(source)} • {_esc(pub)}</div>
            </td>
          </tr>
        </table>
      </td>
    </tr>"""


def _news_section_block(
    icon: str,
    title: str,
    subtitle: str,
    articles: List[Dict[str, Any]],
    empty_msg: str,
    highlight_portfolio: bool = False,
) -> str:
    if articles:
        rows = "".join(_article_card_html(a, highlight_portfolio=highlight_portfolio) for a in articles)
    else:
        rows = f'<tr><td style="padding:14px 18px;font-size:12.5px;color:#64748b;">{_esc(empty_msg)}</td></tr>'
    return f"""
    <tr>
      <td style="padding-bottom:14px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#ffffff;border:1px solid #e2e8f0;border-radius:12px;">
          {_section_header_row(icon, title, subtitle, f"{len(articles)} tin")}
          {rows}
        </table>
      </td>
    </tr>"""


def _stock_buy_analysis_card_html(stock: Dict[str, Any]) -> str:
    sym = str(stock.get("symbol") or "")
    comp = str(stock.get("company_vi") or "")
    cur = _sf(stock.get("current_price"), 0.0)
    chg = _sf(stock.get("change_pct"), 0.0)
    core_buy = _sf(stock.get("core_buy_price"), 0.0)
    dist = _sf(stock.get("dist_to_buy_pct"), 0.0)
    score = _sf(stock.get("composite_score"), 50.0)
    rr = _sf(stock.get("risk_reward"), 1.0)
    sl = _sf(stock.get("hard_stop_loss"), 0.0)
    status = str(stock.get("proximity_status") or "")

    b_lad = stock.get("buy_ladder") or []
    s_lad = stock.get("sell_ladder") or []
    b_str = " → ".join(f"{b['price']:.1f}K ({b['alloc_pct']}%)" for b in b_lad)
    s_str = " → ".join(f"{s['price']:.1f}K ({s['alloc_pct']}%)" for s in s_lad)

    if status == "IN_BUY_ZONE":
        pill_bg, pill_fg, pill_txt = "#d1fae5", "#065f46", f"ĐANG TRONG VÙNG MUA ({dist:+.1f}%)"
    elif status == "NEAR_BUY_5PCT":
        pill_bg, pill_fg, pill_txt = "#e0f2fe", "#0369a1", f"CÁCH MỐC MUA +{dist:.1f}% (≤5%)"
    else:
        pill_bg, pill_fg, pill_txt = "#fef3c7", "#92400e", f"THEO DÕI ({dist:+.1f}%)"

    fund = stock.get("fundamentals") or {}
    fund_line = ""
    if fund.get("available"):
        fv = _sf(fund.get("fair_value_k"), 0.0)
        mos = _sf(fund.get("margin_of_safety_pct"), 0.0)
        fv_part = f" • Fair Value: <b>{fv:.1f}K</b> ({mos:+.1f}%)" if fv > 0 else ""
        fund_line = (
            f"Cơ bản: P/E <b>{_sf(fund.get('pe')):.1f}x</b> • P/B <b>{_sf(fund.get('pb')):.2f}x</b> • "
            f"ROE <b>{_sf(fund.get('roe_pct')):.1f}%</b>{fv_part}"
        )
    else:
        fund_line = f"Kỹ thuật: Q1=<b>{_sf(stock.get('q1')):.1f}K</b> • Q2=<b>{_sf(stock.get('q2')):.1f}K</b> • SMA50=<b>{_sf(stock.get('sma50')):.1f}K</b> • RSI14=<b>{_sf(stock.get('rsi14')):.1f}</b>"

    brk = stock.get("breakout") or {}
    brk_tags = "".join(
        f'<span style="display:inline-block;background:#ede9fe;color:#5b21b6;font-size:10px;font-weight:700;padding:2px 6px;border-radius:4px;margin-right:4px;">🚀 {_esc(p)}</span>'
        for p in (brk.get("patterns") or [])
    )
    in_pf_badge = (
        '<span style="display:inline-block;background:#fef3c7;color:#92400e;font-size:10px;font-weight:800;padding:2px 6px;border-radius:4px;margin-left:5px;">ĐANG NẮM GIỮ</span>'
        if stock.get("in_portfolio") else ""
    )
    thesis = str(stock.get("analysis_thesis") or "")

    return f"""
    <tr>
      <td style="padding:12px 16px;border-bottom:1px solid #e2e8f0;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
          <tr>
            <td>
              <span style="font-size:16px;font-weight:800;color:#0f172a;">{_esc(sym)}</span>
              <span style="font-size:12px;color:#64748b;margin-left:6px;">{_esc(comp[:48])}</span>
              {in_pf_badge}
            </td>
            <td align="right">
              <span style="display:inline-block;background:{pill_bg};color:{pill_fg};font-size:11px;font-weight:800;padding:3px 9px;border-radius:999px;">{_esc(pill_txt)}</span>
            </td>
          </tr>
        </table>

        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-top:8px;background:#f8fafc;border-radius:8px;border:1px solid #e2e8f0;">
          <tr>
            <td width="25%" align="center" style="padding:7px 4px;border-right:1px solid #e2e8f0;">
              <div style="font-size:10px;color:#64748b;">GIÁ LIVE</div>
              <div style="font-size:14px;font-weight:800;color:#0f172a;">{cur:.1f}K <span style="font-size:11px;color:{_pct_color(chg)};">({chg:+.2f}%)</span></div>
            </td>
            <td width="25%" align="center" style="padding:7px 4px;border-right:1px solid #e2e8f0;">
              <div style="font-size:10px;color:#64748b;">MỐC MUA CHUẨN</div>
              <div style="font-size:14px;font-weight:800;color:#059669;">{core_buy:.1f}K</div>
            </td>
            <td width="25%" align="center" style="padding:7px 4px;border-right:1px solid #e2e8f0;">
              <div style="font-size:10px;color:#64748b;">ĐIỂM 7 TRỤ</div>
              <div style="font-size:14px;font-weight:800;color:#0284c7;">{score:.1f}/100</div>
            </td>
            <td width="25%" align="center" style="padding:7px 4px;">
              <div style="font-size:10px;color:#64748b;">TỶ LỆ R:R</div>
              <div style="font-size:14px;font-weight:800;color:#7c3aed;">1 : {rr:.2f}</div>
            </td>
          </tr>
        </table>

        <div style="margin-top:8px;font-size:12px;line-height:1.5;color:#334155;">
          <div><strong style="color:#047857;">🟢 Nhồi Mua (4 mốc):</strong> {_esc(b_str)}</div>
          <div><strong style="color:#c2410c;">🟠 Chốt Lời (4 mốc):</strong> {_esc(s_str)} &nbsp;|&nbsp; <strong style="color:#dc2626;">⛔ Cắt lỗ: {sl:.1f}K</strong></div>
          <div style="margin-top:3px;color:#475569;">{fund_line} {brk_tags}</div>
          {f'<div style="margin-top:5px;padding:7px 10px;background:#f0f9ff;border-left:3px solid #0284c7;border-radius:4px;font-size:12px;color:#1e293b;"><strong>Phân tích Quant:</strong> {_esc(thesis)}</div>' if thesis else ''}
        </div>
      </td>
    </tr>"""


# ---------------------------------------------------------------------------
# 1. MORNING NEWSPAPER EMAIL (BÁO SÁNG VN100)
# ---------------------------------------------------------------------------
def build_morning_newspaper_email(
    news_bundle: Dict[str, Any],
    regime: Dict[str, Any],
    scan_res: Dict[str, Any],
    portfolio_res: Dict[str, Any],
) -> Tuple[str, str, str]:
    now_dt = datetime.datetime.now(VN_TZ)
    dd_mm = now_dt.strftime("%d/%m")
    date_full = now_dt.strftime("%d/%m/%Y • %H:%M")

    crash = _sf(regime.get("crash_risk_score"), 35.0)
    near_list = scan_res.get("near_buy_candidates") or []
    brk_list = scan_res.get("breakout_candidates") or []

    holdings = portfolio_res.get("holdings") or []
    pf_syms = ", ".join(h.get("symbol", "") for h in holdings[:5]) or "Chưa có mã"
    sm = portfolio_res.get("summary") or {}

    subject = (
        f"📰 Báo Sáng VN100 ({dd_mm}) • Rủi ro Sập {crash:.0f}/100 • "
        f"{len(near_list)} mã cận Vùng Mua • DM: {pf_syms}"
    )

    masthead = f"""
    <tr>
      <td style="padding-bottom:14px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:linear-gradient(135deg,#0f172a,#1e3a8a);border-radius:14px;color:#ffffff;">
          <tr>
            <td style="padding:20px 22px;">
              <div style="font-size:11px;font-weight:700;letter-spacing:0.10em;color:#7dd3fc;text-transform:uppercase;">VN100 QUANT MORNING EDITION • {date_full}</div>
              <div style="font-size:22px;font-weight:800;margin-top:4px;">☕ Điểm Tin Sáng &amp; Chiến Lược Trước Giờ ATO</div>
              <div style="font-size:12.5px;color:#cbd5e1;margin-top:5px;">
                Tổng hợp {news_bundle.get('total_scanned', 0)} bản tin Tài chính Trong nước, Quốc tế &amp; Radar 100 mã VN100.
              </div>
            </td>
          </tr>
        </table>
      </td>
    </tr>"""

    # Quick Portfolio Corner + Portfolio News
    pf_rows = ""
    for h in holdings:
        sym = str(h.get("symbol") or "")
        cur = _sf(h.get("current_price"), 0.0)
        pnl_pct = _sf(h.get("unrealized_pnl_pct"), 0.0)
        b_l = h.get("buy_ladder") or []
        s_l = h.get("sell_ladder") or []
        b1 = _sf((b_l[0] if b_l else {}).get("price"), 0.0)
        s1 = _sf((s_l[0] if s_l else {}).get("price"), 0.0)
        pf_rows += f"""
          <span style="display:inline-block;background:#f8fafc;border:1px solid #cbd5e1;border-radius:8px;padding:6px 10px;margin:0 6px 6px 0;font-size:12px;">
            <b>{_esc(sym)}</b> {cur:.1f}K (<span style="color:{_pct_color(pnl_pct)};font-weight:700;">{pnl_pct:+.1f}%</span>)
            • Mua1: <b style="color:#059669;">{b1:.1f}K</b> • Bán1: <b style="color:#c2410c;">{s1:.1f}K</b>
          </span>"""

    pf_header_bar = f"""
    <tr>
      <td style="padding:12px 16px;background:#fffbeb;border-bottom:1px solid #fde68a;">
        <div style="font-size:12.5px;color:#78350f;margin-bottom:6px;">
          <strong>NAV Hiện Tại:</strong> {_fmt_vnd(sm.get('total_nav_vnd', 0))} &nbsp;|&nbsp;
          <strong>Tổng Lãi/Lỗ:</strong> <span style="color:{_pct_color(sm.get('total_unrealized_pnl_vnd', 0))};font-weight:800;">{_fmt_vnd(sm.get('total_unrealized_pnl_vnd', 0), True)} ({_sf(sm.get('total_unrealized_pnl_pct')):+.2f}%)</span> &nbsp;|&nbsp;
          <strong>Tiền mặt:</strong> {_fmt_vnd(sm.get('cash_vnd', 0))} ({_sf(sm.get('cash_ratio_pct')):.1f}%)
        </div>
        <div>{pf_rows or '<span style="font-size:12px;color:#64748b;">Chưa có cổ phiếu trong danh mục.</span>'}</div>
      </td>
    </tr>"""

    pf_news = news_bundle.get("portfolio_news") or []
    pf_news_rows = "".join(_article_card_html(a, highlight_portfolio=True) for a in pf_news) if pf_news else (
        '<tr><td style="padding:12px 16px;font-size:12.5px;color:#64748b;">Trong 72 giờ qua chưa có tin mới riêng cho các mã bạn đang nắm giữ.</td></tr>'
    )
    pf_block = f"""
    <tr>
      <td style="padding-bottom:14px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#ffffff;border:1px solid #fcd34d;border-radius:12px;">
          {_section_header_row("💼", "Góc Danh Mục Đầu Tư Của Bạn", f"Theo dõi riêng {pf_syms} & tin doanh nghiệp liên quan", f"{len(pf_news)} tin")}
          {pf_header_bar}
          {pf_news_rows}
        </table>
      </td>
    </tr>"""

    # Morning ATO Watchlist: Near Buy <=5% & Early Breakouts
    near_rows = ""
    for st in near_list[:6]:
        pat_note = ((st.get("breakout") or {}).get("patterns") or [f"RSI {st['rsi14']:.0f}"])[0]
        near_rows += f"""
        <tr style="border-bottom:1px solid #f1f5f9;">
          <td style="padding:8px 10px;font-weight:800;color:#0f172a;">{_esc(st['symbol'])}</td>
          <td style="padding:8px 6px;font-size:12px;">{st['current_price']:.1f}K</td>
          <td style="padding:8px 6px;font-size:12px;font-weight:700;color:#059669;">{st['core_buy_price']:.1f}K</td>
          <td style="padding:8px 6px;font-size:12px;font-weight:700;color:#0284c7;">{st['dist_to_buy_pct']:+.1f}%</td>
          <td style="padding:8px 6px;font-size:12px;font-weight:700;">{st['composite_score']:.1f}</td>
          <td style="padding:8px 6px;font-size:12px;">1:{st['risk_reward']:.1f}</td>
          <td style="padding:8px 10px;font-size:11.5px;color:#475569;">SL {st['hard_stop_loss']:.1f}K • {_esc(pat_note)}</td>
        </tr>"""
    if not near_rows:
        near_rows = '<tr><td colspan="7" style="padding:12px;font-size:12.5px;color:#64748b;">Hiện chưa có mã VN100 thanh khoản cao nào lùi về cách mốc mua ≤5%.</td></tr>'

    brk_pills = "".join(
        f'<span style="display:inline-block;background:#f5f3ff;border:1px solid #ddd6fe;color:#5b21b6;border-radius:8px;padding:6px 10px;margin:0 6px 6px 0;font-size:11.5px;">'
        f'<b>{_esc(b["symbol"])}</b> ({b["current_price"]:.1f}K • Điểm {b["breakout"]["breakout_score"]:.0f}) — {_esc(", ".join(b["breakout"]["patterns"][:2]))}'
        f'</span>'
        for b in brk_list[:5]
    )

    watchlist_block = f"""
    <tr>
      <td style="padding-bottom:14px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#ffffff;border:1px solid #e2e8f0;border-radius:12px;">
          {_section_header_row("🎯", "Radar Canh Phiên Sáng: Mã Cách Vùng Mua ≤5% &amp; Tín Hiệu Bùng Nổ Sớm", "Quét toàn bộ 100 mã VN100", f"{len(near_list)} mã ≤5%")}
          <tr>
            <td style="padding:8px 12px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border-collapse:collapse;">
                <thead>
                  <tr style="background:#f8fafc;font-size:11px;color:#64748b;text-align:left;">
                    <th style="padding:7px 10px;">Mã</th>
                    <th style="padding:7px 6px;">Giá</th>
                    <th style="padding:7px 6px;">Mua 1</th>
                    <th style="padding:7px 6px;">Cách</th>
                    <th style="padding:7px 6px;">Điểm</th>
                    <th style="padding:7px 6px;">R:R</th>
                    <th style="padding:7px 10px;">Ghi chú</th>
                  </tr>
                </thead>
                <tbody>{near_rows}</tbody>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding:8px 16px 14px 16px;">
              <div style="font-size:12px;font-weight:700;color:#5b21b6;margin-bottom:6px;">🚀 Top VN100 Nén Nền / Tích Lũy Sớm (VCP • Squeeze • Pocket Pivot • RS):</div>
              <div>{brk_pills or '<span style="font-size:12px;color:#64748b;">Chưa có mã breakout nổi bật.</span>'}</div>
            </td>
          </tr>
        </table>
      </td>
    </tr>"""

    corp_block = _news_section_block(
        "🏢",
        "Tin Doanh Nghiệp VN100 &amp; Chứng Khoán Việt Nam",
        "BCTC, cổ tức, giao dịch nội bộ &amp; cơ hội rổ VN100",
        news_bundle.get("vn100_corporate_news") or [],
        "Chưa ghi nhận tin doanh nghiệp nổi bật mới.",
    )
    macro_block = _news_section_block(
        "🇻🇳",
        "Kinh Tế Vĩ Mô &amp; Thời Sự Trong Nước",
        "Lãi suất, tỷ giá, đầu tư công &amp; tin nổi bật trong nước",
        news_bundle.get("vn_macro_news") or [],
        "Chưa có tin vĩ mô mới.",
    )
    intl_block = _news_section_block(
        "🌍",
        "Tiêu Điểm Quốc Tế &amp; Tài Chính Toàn Cầu",
        "Fed, Phố Wall, hàng hóa &amp; địa chính trị (VnExpress, BBC, WSJ, MarketWatch, Guardian)",
        news_bundle.get("international_news") or [],
        "Chưa có tin quốc tế mới.",
    )

    html_body = _wrap_email_shell(
        subject,
        f"Báo sáng VN100 {dd_mm}: Rủi ro sập {crash:.0f}/100, {len(near_list)} mã vùng mua ≤5%",
        masthead + _regime_banner_card(regime) + _macro_strip_card(regime) + pf_block + watchlist_block + corp_block + macro_block + intl_block,
    )

    text_lines = [
        f"BAO SANG VN100 ({date_full})",
        f"Che do thi truong: {regime.get('regime_label_vi')} | Rui ro sap: {crash:.1f}/100 | Song tang som: {regime.get('rally_opportunity_score', 0):.1f}/100",
        f"Khuyen nghi: {regime.get('equity_guidance_vi')}",
        f"Danh muc ({pf_syms}): NAV {_fmt_vnd(sm.get('total_nav_vnd', 0))}, Tong P&L {_fmt_vnd(sm.get('total_unrealized_pnl_vnd', 0), True)}",
        "",
        "--- TOP VN100 CACH MUC MUA <= 5% ---",
    ]
    for st in near_list[:6]:
        text_lines.append(f"• {st['symbol']}: Gia {st['current_price']:.1f}K | Mua1 {st['core_buy_price']:.1f}K ({st['dist_to_buy_pct']:+.1f}%) | Diem {st['composite_score']:.1f}")
    text_lines.append("")
    text_lines.append("--- TIN DANH MUC & VN100 ---")
    for art in (pf_news + (news_bundle.get("vn100_corporate_news") or []))[:10]:
        text_lines.append(f"• [{art.get('source')}] {art.get('title')} ({art.get('url')})")
    return subject, html_body, "\n".join(text_lines)


# ---------------------------------------------------------------------------
# 2. END-OF-DAY PORTFOLIO P&L + VN100 <=5% BUY ANALYSIS REPORT
# ---------------------------------------------------------------------------
def build_eod_portfolio_report_email(
    portfolio_res: Dict[str, Any],
    scan_res: Dict[str, Any],
    regime: Dict[str, Any],
    news_bundle: Dict[str, Any],
) -> Tuple[str, str, str]:
    now_dt = datetime.datetime.now(VN_TZ)
    dd_mm = now_dt.strftime("%d/%m")
    date_full = now_dt.strftime("%d/%m/%Y • %H:%M")

    sm = portfolio_res.get("summary") or {}
    holdings = portfolio_res.get("holdings") or []
    near_list = scan_res.get("near_buy_candidates") or []
    brk_list = scan_res.get("breakout_candidates") or []

    day_pnl = _sf(sm.get("total_intraday_pnl_vnd"), 0.0)
    tot_pnl = _sf(sm.get("total_unrealized_pnl_vnd"), 0.0)
    tot_pct = _sf(sm.get("total_unrealized_pnl_pct"), 0.0)

    subject = (
        f"📊 Kết Phiên VN100 ({dd_mm}) • Hôm nay {_fmt_vnd_short(day_pnl)} | "
        f"Tổng {tot_pct:+.2f}% • {len(near_list)} mã Vùng Mua ≤5%"
    )

    masthead = f"""
    <tr>
      <td style="padding-bottom:14px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:linear-gradient(135deg,#0f172a,#065f46);border-radius:14px;color:#ffffff;">
          <tr>
            <td style="padding:20px 22px;">
              <div style="font-size:11px;font-weight:700;letter-spacing:0.10em;color:#6ee7b7;text-transform:uppercase;">VN100 QUANT EOD REPORT • {date_full}</div>
              <div style="font-size:22px;font-weight:800;margin-top:4px;">📊 Tổng Kết Lãi/Lỗ Phiên &amp; Quét 100 Mã VN100</div>
              <div style="font-size:12.5px;color:#d1fae5;margin-top:5px;">
                Đã quét {scan_res.get('total_scanned', 0)}/100 mã VN100 trong {scan_res.get('elapsed_sec', 0):.1f}s • Sức khỏe tiền mặt: {_esc(sm.get('cash_health_label', ''))}
              </div>
            </td>
          </tr>
        </table>
      </td>
    </tr>"""

    # Portfolio P&L Hero Card
    hero_pnl = f"""
    <tr>
      <td style="padding-bottom:14px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#ffffff;border:1px solid #e2e8f0;border-radius:12px;">
          {_section_header_row("💰", "Tổng Quan Tài Sản &amp; Lãi/Lỗ Danh Mục", f"Hồ sơ rủi ro: {portfolio_res.get('risk_profile', 'balanced')}", f"{len(holdings)} mã nắm giữ")}
          <tr>
            <td style="padding:12px 16px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>
                  <td width="25%" align="center" style="padding:10px 6px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;">
                    <div style="font-size:10.5px;font-weight:700;color:#64748b;">TỔNG NAV</div>
                    <div style="font-size:15px;font-weight:800;color:#0f172a;margin-top:3px;">{_fmt_vnd(sm.get('total_nav_vnd', 0))}</div>
                    <div style="font-size:11px;color:#64748b;">CP: {_sf(sm.get('stock_ratio_pct')):.1f}%</div>
                  </td>
                  <td width="1%"></td>
                  <td width="24%" align="center" style="padding:10px 6px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;">
                    <div style="font-size:10.5px;font-weight:700;color:#64748b;">LÃI/LỖ HÔM NAY</div>
                    <div style="font-size:15px;font-weight:800;color:{_pct_color(day_pnl)};margin-top:3px;">{_fmt_vnd(day_pnl, True)}</div>
                    <div style="font-size:11px;color:#64748b;">Biến động phiên</div>
                  </td>
                  <td width="1%"></td>
                  <td width="24%" align="center" style="padding:10px 6px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;">
                    <div style="font-size:10.5px;font-weight:700;color:#64748b;">TỔNG LÃI/LỖ</div>
                    <div style="font-size:15px;font-weight:800;color:{_pct_color(tot_pnl)};margin-top:3px;">{_fmt_vnd(tot_pnl, True)}</div>
                    <div style="font-size:11px;font-weight:700;color:{_pct_color(tot_pct)};">{tot_pct:+.2f}%</div>
                  </td>
                  <td width="1%"></td>
                  <td width="24%" align="center" style="padding:10px 6px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;">
                    <div style="font-size:10.5px;font-weight:700;color:#64748b;">TIỀN MẶT</div>
                    <div style="font-size:15px;font-weight:800;color:#0284c7;margin-top:3px;">{_fmt_vnd(sm.get('cash_vnd', 0))}</div>
                    <div style="font-size:11px;color:#64748b;">{_sf(sm.get('cash_ratio_pct')):.1f}% NAV</div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
        </table>
      </td>
    </tr>"""

    # Detailed Holdings Table
    h_rows = ""
    scan_by_sym = scan_res.get("by_symbol") or {}
    for h in holdings:
        sym = str(h.get("symbol") or "")
        shares = h.get("shares") or 0
        avg_p = _sf(h.get("avg_price"), 0.0)
        cur_p = _sf(h.get("current_price"), 0.0)
        chg_1d = _sf(h.get("intraday_change_pct"), 0.0)
        day_v = _sf(h.get("intraday_pnl_vnd"), 0.0)
        pnl_v = _sf(h.get("unrealized_pnl_vnd"), 0.0)
        pnl_p = _sf(h.get("unrealized_pnl_pct"), 0.0)

        sc_item = scan_by_sym.get(sym) or {}
        b_lad = sc_item.get("buy_ladder") or h.get("buy_ladder") or []
        s_lad = sc_item.get("sell_ladder") or h.get("sell_ladder") or []
        sl_val = sc_item.get("hard_stop_loss") or h.get("stop_loss") or 0.0

        b_str = " | ".join(f"{b['price']:.1f}" for b in b_lad[:4])
        s_str = " | ".join(f"{s['price']:.1f}" for s in s_lad[:4])
        prox_note = sc_item.get("proximity_label_vi") or h.get("action_advice") or ""

        h_rows += f"""
        <tr style="border-bottom:1px solid #e2e8f0;">
          <td style="padding:10px 8px;vertical-align:top;">
            <div style="font-size:14px;font-weight:800;color:#0f172a;">{_esc(sym)}</div>
            <div style="font-size:11px;color:#64748b;">{shares:,} cp • {_sf(h.get('weight_pct')):.1f}%</div>
          </td>
          <td style="padding:10px 6px;vertical-align:top;font-size:12px;">
            <div>Đóng: <b>{cur_p:.1f}K</b> (<span style="color:{_pct_color(chg_1d)};">{chg_1d:+.2f}%</span>)</div>
            <div style="color:#64748b;">Vốn: {avg_p:.2f}K</div>
          </td>
          <td style="padding:10px 6px;vertical-align:top;font-size:12px;">
            <div style="font-weight:800;color:{_pct_color(pnl_v)};">{_fmt_vnd_short(pnl_v)} ({pnl_p:+.2f}%)</div>
            <div style="font-size:11px;color:{_pct_color(day_v)};">Phiên: {_fmt_vnd_short(day_v)}</div>
          </td>
          <td style="padding:10px 6px;vertical-align:top;font-size:11.5px;">
            <div><strong style="color:#059669;">Mua:</strong> {_esc(b_str)}</div>
            <div><strong style="color:#c2410c;">Bán:</strong> {_esc(s_str)}</div>
            <div style="color:#dc2626;"><strong>SL:</strong> {_sf(sl_val):.1f}K</div>
          </td>
          <td style="padding:10px 8px;vertical-align:top;font-size:11.5px;color:#334155;">
            {_esc(prox_note)}
          </td>
        </tr>"""

    holdings_block = f"""
    <tr>
      <td style="padding-bottom:14px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#ffffff;border:1px solid #e2e8f0;border-radius:12px;">
          {_section_header_row("💼", "Chi Tiết Danh Mục &amp; Thang Nhồi Lệnh Mua/Bán", "Mốc 1 chữ số thập phân (nghìn VNĐ)")}
          <tr>
            <td style="padding:8px 10px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border-collapse:collapse;">
                <thead>
                  <tr style="background:#f8fafc;font-size:11px;color:#64748b;text-align:left;">
                    <th style="padding:7px 8px;">Mã / KL</th>
                    <th style="padding:7px 6px;">Giá</th>
                    <th style="padding:7px 6px;">Lãi / Lỗ</th>
                    <th style="padding:7px 6px;">Mốc Nhồi &amp; SL</th>
                    <th style="padding:7px 8px;">Trạng thái / Hành động</th>
                  </tr>
                </thead>
                <tbody>{h_rows or '<tr><td colspan="5" style="padding:12px;color:#64748b;">Chưa có vị thế nắm giữ.</td></tr>'}</tbody>
              </table>
            </td>
          </tr>
        </table>
      </td>
    </tr>"""

    # Full VN100 <=5% Buy-Zone Cards
    buy_cards_html = "".join(_stock_buy_analysis_card_html(s) for s in near_list[:8])
    if not buy_cards_html:
        buy_cards_html = '<tr><td style="padding:14px 18px;font-size:12.5px;color:#64748b;">Chưa có mã VN100 thanh khoản tốt nào nằm trong khoảng ≤ 5% quanh mốc Mua 1.</td></tr>'
    buy_block = f"""
    <tr>
      <td style="padding-bottom:14px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#ffffff;border:1px solid #bae6fd;border-radius:12px;">
          {_section_header_row("🎯", "Cổ Phiếu VN100 Vào Vùng Mua / Cách Mốc Tính ≤ 5%", "Đã phân tích sâu 7 trụ cột (Định giá + Kỹ thuật + Dòng tiền + Tin tức)", f"{len(near_list)} mã")}
          {buy_cards_html}
        </table>
      </td>
    </tr>"""

    # Early Breakout Candidates
    brk_rows = ""
    for b in brk_list[:8]:
        brk = b.get("breakout") or {}
        brk_rows += f"""
        <tr style="border-bottom:1px solid #f1f5f9;">
          <td style="padding:8px 10px;font-weight:800;">{_esc(b['symbol'])}</td>
          <td style="padding:8px 6px;font-size:12px;">{b['current_price']:.1f}K (<span style="color:{_pct_color(b['change_pct'])};">{b['change_pct']:+.2f}%</span>)</td>
          <td style="padding:8px 6px;font-size:12px;font-weight:800;color:#7c3aed;">{brk.get('breakout_score', 0):.0f}/100</td>
          <td style="padding:8px 6px;font-size:12px;">Pivot {brk.get('pivot_price', 0):.1f}K ({brk.get('dist_to_pivot_pct', 0):+.1f}%)</td>
          <td style="padding:8px 10px;font-size:11.5px;color:#475569;">{_esc(brk.get('summary_vi', ''))}</td>
        </tr>"""
    brk_block = f"""
    <tr>
      <td style="padding-bottom:14px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#ffffff;border:1px solid #ddd6fe;border-radius:12px;">
          {_section_header_row("🚀", "Top VN100 Tín Hiệu Tăng Trưởng Bất Ngờ Sớm", "VCP • TTM Squeeze • Pocket Pivot • Wyckoff Spring • RS Dẫn Dắt • Khối Ngoại", f"{len(brk_list)} mã")}
          <tr>
            <td style="padding:8px 10px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border-collapse:collapse;">
                <thead>
                  <tr style="background:#faf5ff;font-size:11px;color:#5b21b6;text-align:left;">
                    <th style="padding:7px 10px;">Mã</th>
                    <th style="padding:7px 6px;">Giá</th>
                    <th style="padding:7px 6px;">Điểm</th>
                    <th style="padding:7px 6px;">Điểm Vượt</th>
                    <th style="padding:7px 10px;">Mẫu hình phát hiện</th>
                  </tr>
                </thead>
                <tbody>{brk_rows or '<tr><td colspan="5" style="padding:12px;color:#64748b;">Chưa phát hiện mẫu hình bùng nổ sớm rõ rệt.</td></tr>'}</tbody>
              </table>
            </td>
          </tr>
        </table>
      </td>
    </tr>"""

    # 8-Theory Crash Early-Warning Scorecard
    crash_rows = ""
    for sig in (regime.get("signals") or []):
        sc = _sf(sig.get("score_0_100"), 0.0)
        bg, fg = _score_badge_style(sc, inverse_risk=True)
        crash_rows += f"""
        <tr style="border-bottom:1px solid #f1f5f9;">
          <td style="padding:8px 10px;font-size:12px;"><strong>{_esc(sig['id'])}: {_esc(sig['name'])}</strong><br/><span style="font-size:10.5px;color:#64748b;">{_esc(sig['theory'])}</span></td>
          <td style="padding:8px 6px;" align="center"><span style="display:inline-block;background:{bg};color:{fg};font-size:11px;font-weight:800;padding:3px 8px;border-radius:999px;">{sc:.0f} ({_esc(sig['level'])})</span></td>
          <td style="padding:8px 10px;font-size:11.5px;color:#334155;"><b>{_esc(sig['metric'])}</b><br/><span style="color:#64748b;">{_esc(sig['explanation'])}</span></td>
        </tr>"""

    crash_block = f"""
    <tr>
      <td style="padding-bottom:14px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#ffffff;border:1px solid #e2e8f0;border-radius:12px;">
          {_section_header_row("🛡️", "Bảng Điểm 8 Quy Luật Nhận Biết Sớm Cú Sập Thị Trường", "LPPLS • Absorption Ratio • Turbulence • Distribution Days • Breadth • Vĩ mô", f"{_sf(regime.get('crash_risk_score')):.1f}/100")}
          <tr>
            <td style="padding:8px 10px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border-collapse:collapse;">
                <thead>
                  <tr style="background:#f8fafc;font-size:11px;color:#64748b;text-align:left;">
                    <th style="padding:7px 10px;">Quy luật / Lý thuyết</th>
                    <th style="padding:7px 6px;text-align:center;">Rủi ro</th>
                    <th style="padding:7px 10px;">Chỉ số &amp; Diễn giải</th>
                  </tr>
                </thead>
                <tbody>{crash_rows}</tbody>
              </table>
            </td>
          </tr>
        </table>
      </td>
    </tr>"""

    eod_news = (news_bundle.get("portfolio_news") or [])[:5] + (news_bundle.get("vn100_corporate_news") or [])[:5]
    news_block = _news_section_block(
        "📰",
        "Tin Nóng Cuối Phiên (Danh Mục &amp; VN100)",
        "Cập nhật xúc tác ảnh hưởng đến phiên kế tiếp",
        eod_news,
        "Không có tin nóng cuối phiên.",
    )

    html_body = _wrap_email_shell(
        subject,
        f"Kết phiên {dd_mm}: Lãi/lỗ hôm nay {_fmt_vnd_short(day_pnl)}, Tổng {_fmt_vnd(tot_pnl, True)}",
        masthead + _regime_banner_card(regime) + hero_pnl + holdings_block + buy_block + brk_block + crash_block + news_block,
    )

    text_lines = [
        f"KET PHIEN VN100 ({date_full})",
        f"Tong NAV: {_fmt_vnd(sm.get('total_nav_vnd', 0))} | Hom nay: {_fmt_vnd(day_pnl, True)} | Tong P&L: {_fmt_vnd(tot_pnl, True)} ({tot_pct:+.2f}%)",
        f"Che do thi truong: {regime.get('regime_label_vi')} ({regime.get('crash_risk_score', 0):.1f}/100)",
        "",
        "--- DANH MUC NAM GIU ---",
    ]
    for h in holdings:
        text_lines.append(f"• {h.get('symbol')}: {h.get('current_price')}K | P&L {_fmt_vnd(h.get('unrealized_pnl_vnd', 0), True)} ({_sf(h.get('unrealized_pnl_pct')):+.2f}%)")
    text_lines.append("")
    text_lines.append("--- VN100 VUNG MUA <= 5% ---")
    for st in near_list[:8]:
        text_lines.append(f"• {st['symbol']}: Gia {st['current_price']:.1f}K | Mua1 {st['core_buy_price']:.1f}K ({st['dist_to_buy_pct']:+.1f}%) | R:R 1:{st['risk_reward']:.2f}")
    return subject, html_body, "\n".join(text_lines)


# ---------------------------------------------------------------------------
# 3. URGENT INTRADAY RADAR EMAIL
# ---------------------------------------------------------------------------
def build_urgent_alert_email(
    urgent_events: List[Dict[str, Any]],
    portfolio_res: Dict[str, Any],
    regime: Dict[str, Any],
    triggered_buy_stocks: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[str, str, str]:
    now_dt = datetime.datetime.now(VN_TZ)
    hh_mm = now_dt.strftime("%H:%M")
    date_full = now_dt.strftime("%d/%m/%Y • %H:%M:%S")
    triggered_buy_stocks = triggered_buy_stocks or []

    sev_rank = {"CRITICAL": 0, "BREAKING": 0, "HIGH": 1, "OPPORTUNITY": 2, "INFO": 3}
    sorted_events = sorted(urgent_events, key=lambda e: sev_rank.get(str(e.get("priority") or "HIGH"), 2))

    top_title = str((sorted_events[0] if sorted_events else {}).get("title") or "Cảnh báo thị trường VN100")
    top_short = (top_title[:46] + "...") if len(top_title) > 46 else top_title
    has_critical = any(str(e.get("priority")) in ("CRITICAL", "BREAKING") or "CRASH" in str(e.get("category") or "") for e in sorted_events)
    has_opp = any(str(e.get("priority")) == "OPPORTUNITY" for e in sorted_events)

    if has_critical:
        grad = "linear-gradient(135deg,#7f1d1d,#dc2626)"
        badge_hdr = "CẢNH BÁO KHẨN CẤP • PHÒNG THỦ RỦI RO"
    elif has_opp:
        grad = "linear-gradient(135deg,#064e3b,#059669)"
        badge_hdr = "TÍN HIỆU CƠ HỘI SỚM • VÙNG MUA / BREAKOUT"
    else:
        grad = "linear-gradient(135deg,#78350f,#d97706)"
        badge_hdr = "RADAR TÍN HIỆU TRONG PHIÊN"

    subject = f"🚨 [KHẨN VN100] {top_short} ({len(sorted_events)} tín hiệu • {hh_mm})"

    masthead = f"""
    <tr>
      <td style="padding-bottom:14px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{grad};border-radius:14px;color:#ffffff;">
          <tr>
            <td style="padding:18px 22px;">
              <div style="font-size:11px;font-weight:800;letter-spacing:0.08em;color:#fef08a;text-transform:uppercase;">{badge_hdr} • {date_full}</div>
              <div style="font-size:20px;font-weight:800;margin-top:4px;">🚨 Phát Hiện {len(sorted_events)} Tín Hiệu Quan Trọng Trong Phiên</div>
              <div style="font-size:12.5px;color:#f8fafc;margin-top:4px;">{_esc(top_title)}</div>
            </td>
          </tr>
        </table>
      </td>
    </tr>"""

    ev_rows = ""
    for ev in sorted_events:
        prio = str(ev.get("priority") or "HIGH")
        if prio in ("CRITICAL", "BREAKING"):
            p_bg, p_fg = "#fee2e2", "#991b1b"
        elif prio == "OPPORTUNITY":
            p_bg, p_fg = "#d1fae5", "#065f46"
        else:
            p_bg, p_fg = "#fef3c7", "#92400e"
        sym = str(ev.get("symbol") or "VN100")
        u = str(ev.get("url") or "")
        title_html = f'<a href="{_esc(u)}" target="_blank" style="color:#0f172a;text-decoration:none;font-weight:800;">{_esc(ev.get("title"))}</a>' if u.startswith("http") else f'<strong>{_esc(ev.get("title"))}</strong>'
        ev_rows += f"""
        <tr style="border-bottom:1px solid #e2e8f0;">
          <td style="padding:10px 10px;vertical-align:top;width:110px;">
            <span style="display:inline-block;background:{p_bg};color:{p_fg};font-size:10px;font-weight:800;padding:3px 7px;border-radius:4px;">{_esc(prio)}</span>
            <div style="font-size:13px;font-weight:800;color:#0f172a;margin-top:4px;">{_esc(sym)}</div>
            <div style="font-size:10.5px;color:#64748b;">{_esc(ev.get('kind', ''))}</div>
          </td>
          <td style="padding:10px 12px;vertical-align:top;">
            <div style="font-size:13.5px;line-height:1.4;">{title_html}</div>
            <div style="font-size:12px;color:#475569;margin-top:4px;line-height:1.45;">{_esc(ev.get('detail', ''))}</div>
          </td>
        </tr>"""

    events_block = f"""
    <tr>
      <td style="padding-bottom:14px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#ffffff;border:1px solid #e2e8f0;border-radius:12px;">
          {_section_header_row("⚡", "Danh Sách Tín Hiệu Kích Hoạt Tức Thời", "Ưu tiên rủi ro danh mục, cảnh báo sập sớm &amp; cơ hội mua ≤5%", f"{len(sorted_events)} cảnh báo")}
          {ev_rows or '<tr><td style="padding:14px 18px;font-size:12.5px;color:#64748b;">Chưa có cảnh báo mới vượt ngưỡng cooldown.</td></tr>'}
        </table>
      </td>
    </tr>"""

    buy_block = ""
    if triggered_buy_stocks:
        cards = "".join(_stock_buy_analysis_card_html(s) for s in triggered_buy_stocks[:6])
        buy_block = f"""
        <tr>
          <td style="padding-bottom:14px;">
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#ffffff;border:1px solid #bae6fd;border-radius:12px;">
              {_section_header_row("🎯", "Phân Tích Chi Tiết Mã Chạm Vùng Mua ≤ 5% / Breakout", "Điểm vào lệnh, thang nhồi 4 mốc, P/E-ROE &amp; Cắt lỗ", f"{len(triggered_buy_stocks)} mã")}
              {cards}
            </table>
          </td>
        </tr>"""

    sm = portfolio_res.get("summary") or {}
    pf_mini = f"""
    <tr>
      <td style="padding-bottom:14px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#ffffff;border:1px solid #e2e8f0;border-radius:12px;">
          <tr>
            <td style="padding:12px 16px;font-size:12.5px;color:#334155;">
              <strong>Danh mục hiện tại:</strong> NAV <b>{_fmt_vnd(sm.get('total_nav_vnd', 0))}</b> &nbsp;|&nbsp;
              Hôm nay: <b style="color:{_pct_color(sm.get('total_intraday_pnl_vnd', 0))};">{_fmt_vnd(sm.get('total_intraday_pnl_vnd', 0), True)}</b> &nbsp;|&nbsp;
              Tổng: <b style="color:{_pct_color(sm.get('total_unrealized_pnl_vnd', 0))};">{_fmt_vnd(sm.get('total_unrealized_pnl_vnd', 0), True)} ({_sf(sm.get('total_unrealized_pnl_pct')):+.2f}%)</b> &nbsp;|&nbsp;
              Tiền mặt: <b>{_fmt_vnd(sm.get('cash_vnd', 0))}</b>
            </td>
          </tr>
        </table>
      </td>
    </tr>"""

    html_body = _wrap_email_shell(
        subject,
        f"Cảnh báo khẩn VN100 ({hh_mm}): {top_title}",
        masthead + events_block + buy_block + _regime_banner_card(regime) + pf_mini,
    )

    text_lines = [
        f"CANH BAO KHAN VN100 ({date_full})",
        f"Rui ro sap: {regime.get('crash_risk_score', 0):.1f}/100 ({regime.get('regime_label_vi')})",
        "",
    ]
    for ev in sorted_events:
        text_lines.append(f"[{ev.get('priority')} - {ev.get('symbol')}] {ev.get('title')}\n  {ev.get('detail')}")
    return subject, html_body, "\n".join(text_lines)
