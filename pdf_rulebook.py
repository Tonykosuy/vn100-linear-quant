"""
Executive Multi-Page Vietnamese PDF Rulebook Generator for VN100 Quant Pro v5.

Uses Pillow + Windows TrueType Unicode fonts (Segoe UI / Arial / Consolas) so all
Vietnamese diacritics, tables, 6x6 heatmaps, funnel cascade bars, and 1-decimal
order ladders render sharply onto 4 A4 pages (zero external PDF dependencies).
"""

from __future__ import annotations

import datetime
import io
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

VN_TZ = datetime.timezone(datetime.timedelta(hours=7))
BASE_DIR = Path(os.path.dirname(os.path.abspath(__file__)))
REPORTS_DIR = BASE_DIR / "data" / "reports"

PAGE_W = 1240
PAGE_H = 1754
MARGIN = 52

C_BG = "#ffffff"
C_ALT = "#f8fafc"
C_NAVY = "#0f172a"
C_SLATE = "#334155"
C_MUTED = "#64748b"
C_BORDER = "#cbd5e1"
C_BORDER_LT = "#e2e8f0"
C_SKY = "#0284c7"
C_SKY_BG = "#e0f2fe"
C_EMERALD = "#059669"
C_EMERALD_BG = "#ecfdf5"
C_AMBER = "#d97706"
C_AMBER_BG = "#fffbeb"
C_CRIMSON = "#dc2626"
C_CRIMSON_BG = "#fef2f2"
C_PURPLE = "#7c3aed"


def _find_font(candidates: List[str]) -> Optional[str]:
    win_fonts = Path("C:/Windows/Fonts")
    for name in candidates:
        p = win_fonts / name
        if p.is_file():
            return str(p)
    return None


FONT_REG_PATH = _find_font(["segoeui.ttf", "arial.ttf", "tahoma.ttf", "calibri.ttf"])
FONT_BOLD_PATH = _find_font(["segoeuib.ttf", "arialbd.ttf", "tahomabd.ttf", "calibrib.ttf"])
FONT_MONO_PATH = _find_font(["consolab.ttf", "consola.ttf", "arialbd.ttf"])


def _font(size: int, kind: str = "reg") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = FONT_REG_PATH
    if kind == "bold":
        path = FONT_BOLD_PATH or FONT_REG_PATH
    elif kind == "mono":
        path = FONT_MONO_PATH or FONT_BOLD_PATH or FONT_REG_PATH
    if path:
        try:
            return ImageFont.truetype(path, size=size)
        except Exception:
            pass
    return ImageFont.load_default()


F_H1 = _font(32, "bold")
F_H2 = _font(21, "bold")
F_H3 = _font(16, "bold")
F_BODY = _font(14, "reg")
F_BODY_B = _font(14, "bold")
F_SM = _font(12, "reg")
F_SM_B = _font(12, "bold")
F_MONO = _font(14, "mono")
F_MONO_LG = _font(22, "mono")
F_MONO_SM = _font(12, "mono")


def _wrap_lines(draw: ImageDraw.ImageDraw, text: str, font: Any, max_w: int) -> List[str]:
    words = str(text or "").split()
    lines: List[str] = []
    cur = ""
    for w in words:
        cand = (cur + " " + w).strip() if cur else w
        if draw.textlength(cand, font=font) <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]


def _draw_header(draw: ImageDraw.ImageDraw, symbol: str, page_no: int, total_pages: int, subtitle: str) -> int:
    draw.rectangle([0, 0, PAGE_W, 118], fill=C_NAVY)
    draw.rectangle([0, 118, PAGE_W, 124], fill=C_SKY)
    draw.text((MARGIN, 24), f"VN100 QUANT PRO • BÁO CÁO QUY TẮC TỰ TRAIN — {symbol}", font=F_H1, fill="#ffffff")
    draw.text((MARGIN, 74), subtitle, font=F_BODY, fill="#cbd5e1")
    pg_txt = f"Trang {page_no}/{total_pages}"
    tw = draw.textlength(pg_txt, font=F_SM_B)
    draw.text((PAGE_W - MARGIN - tw, 76), pg_txt, font=F_SM_B, fill="#38bdf8")
    return 146


def _draw_footer(draw: ImageDraw.ImageDraw, symbol: str, generated_at: str) -> None:
    y = PAGE_H - 44
    draw.line([MARGIN, y - 10, PAGE_W - MARGIN, y - 10], fill=C_BORDER_LT, width=1)
    draw.text((MARGIN, y), f"VN100 Quant Pro v5 • Mã {symbol} • Tạo lúc {generated_at}", font=F_SM, fill=C_MUTED)
    note = "Tài liệu phân tích định lượng dựa trên dữ liệu lịch sử & không cấu thành cam kết lợi nhuận."
    nw = draw.textlength(note, font=F_SM)
    draw.text((PAGE_W - MARGIN - nw, y), note, font=F_SM, fill=C_MUTED)


def _draw_section_title(draw: ImageDraw.ImageDraw, y: int, title: str) -> int:
    draw.rectangle([MARGIN, y + 3, MARGIN + 6, y + 25], fill=C_SKY)
    draw.text((MARGIN + 15, y), title, font=F_H2, fill=C_NAVY)
    return y + 36


def _draw_kpi_box(draw: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int, label: str, val: str, sub: str, accent: str = C_SKY) -> None:
    draw.rounded_rectangle([x, y, x + w, y + h], radius=10, fill=C_ALT, outline=C_BORDER, width=1)
    draw.rectangle([x + 1, y + 1, x + w - 1, y + 6], fill=accent)
    draw.text((x + 12, y + 14), label, font=F_SM_B, fill=C_MUTED)
    draw.text((x + 12, y + 34), val, font=F_MONO_LG, fill=accent)
    sub_lines = _wrap_lines(draw, sub, F_SM, w - 24)
    draw.text((x + 12, y + 64), sub_lines[0], font=F_SM, fill=C_SLATE)


def _draw_table(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    col_widths: List[int],
    headers: List[str],
    rows: List[List[Tuple[str, str]]],
    row_h: int = 34,
) -> int:
    tot_w = sum(col_widths)
    # Header
    draw.rectangle([x, y, x + tot_w, y + row_h], fill=C_NAVY)
    cx = x
    for w, htxt in zip(col_widths, headers):
        draw.text((cx + 8, y + 9), htxt, font=F_SM_B, fill="#ffffff")
        cx += w
    y += row_h

    for r_idx, row in enumerate(rows):
        bg = "#ffffff" if r_idx % 2 == 0 else C_ALT
        draw.rectangle([x, y, x + tot_w, y + row_h], fill=bg, outline=C_BORDER_LT, width=1)
        cx = x
        for col_i, (w, cell) in enumerate(zip(col_widths, row)):
            txt, col_hex = cell
            # Trim safely to fit cell
            t_str = str(txt)
            while len(t_str) > 3 and draw.textlength(t_str, font=F_SM) > w - 14:
                t_str = t_str[:-4] + "..."
            f_use = F_MONO_SM if (col_i > 0 and all(ch in "0123456789.%+-x/K,: " for ch in t_str)) else F_SM
            draw.text((cx + 8, y + 9), t_str, font=f_use, fill=col_hex or C_NAVY)
            cx += w
        y += row_h
    return y + 12


def generate_stock_rulebook_pdf(
    analysis_payload: Dict[str, Any],
    mega_result: Dict[str, Any],
) -> bytes:
    """
    Build a crisp 4-page Vietnamese PDF Rulebook for the analyzed VN100 ticker
    and return raw PDF bytes (`%PDF-...`).
    """
    sym = str(analysis_payload.get("symbol") or mega_result.get("symbol") or "VN100").upper().strip()
    quote = analysis_payload.get("quote") or {}
    comp = str(quote.get("company_vi") or quote.get("company_name") or f"Công ty niêm yết {sym}")
    tl = analysis_payload.get("trade_ladder") or {}
    fund = analysis_payload.get("fundamentals") or {}
    inf = analysis_payload.get("indicator_funnel") or {}
    mm = mega_result.get("mega_model") or {}
    rb = mega_result.get("rulebook") or {}
    inter = mega_result.get("inter_stage") or {}
    stages = mega_result.get("stages_audit") or []
    gen_at = datetime.datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S")

    cur_p = float(quote.get("price") or tl.get("current_price") or 0.0)
    chg_p = float(quote.get("change_pct") or 0.0)
    comp_score = float(tl.get("composite_score") or 50.0)
    tot_trials = int(mega_result.get("total_trials") or 0)
    bars_tot = int(mega_result.get("total_history_bars") or 0)
    hist_span = f"{mega_result.get('history_start', '')} → {mega_result.get('history_end', '')}"
    oos_sum = mm.get("oos_summary") or {}

    pages: List[Image.Image] = []

    # =========================================================================
    # PAGE 1: EXECUTIVE SUMMARY, KPIs, 1-DECIMAL ORDER LADDERS & FUNDAMENTALS
    # =========================================================================
    im1 = Image.new("RGB", (PAGE_W, PAGE_H), C_BG)
    d1 = ImageDraw.Draw(im1)
    y = _draw_header(
        d1, sym, 1, 4,
        f"{comp} • Dữ liệu toàn lịch sử {hist_span} ({bars_tot:,} phiên • {tot_trials:,} phép thử)",
    )

    # KPI 3x2 grid
    kw = (PAGE_W - 2 * MARGIN - 24) // 3
    kh = 92
    ref_v = quote.get("ref_price", quote.get("ref", "--"))
    _draw_kpi_box(d1, MARGIN, y, kw, kh, "GIÁ LIVE & BIẾN ĐỘNG", f"{cur_p:.2f}K ({chg_p:+.2f}%)",
                  f"Sàn/TC/Trần: {quote.get('floor','--')} / {ref_v} / {quote.get('ceiling','--')}",
                  C_EMERALD if chg_p >= 0 else C_CRIMSON)
    _draw_kpi_box(d1, MARGIN + kw + 12, y, kw, kh, "ĐIỂM TỔNG HỢP 7 TRỤ CỘT", f"{comp_score:.1f}/100",
                  str(tl.get("verdict_label") or "Đang theo dõi"), C_SKY)
    _draw_kpi_box(d1, MARGIN + 2 * (kw + 12), y, kw, kh, "TỔNG PHÉP THỬ KHOA HỌC", f"{tot_trials:,}",
                  f"{bars_tot:,} phiên từ ngày niêm yết (6 tầng)", C_PURPLE)
    y += kh + 12

    tp = mm.get("target_prices") or {}
    _draw_kpi_box(d1, MARGIN, y, kw, kh, "MEGA MODEL (OOS WINRATE)", f"{oos_sum.get('winrate_pct', 54.0)}%",
                  f"PF {oos_sum.get('profit_factor', 1.2)} • Sharpe {oos_sum.get('sharpe', 0.5)} • {mm.get('oos_samples', 0)} phiên OOS",
                  C_EMERALD)
    _draw_kpi_box(d1, MARGIN + kw + 12, y, kw, kh, "DỰ BÁO MEGA +10D",
                  f"{mm.get('prob_up_10d_pct', 52)}% Tăng ({mm.get('expected_return_10d_pct', 0):+.2f}%)",
                  f"Mục tiêu: {tp.get('10d', '--')}K (P25–P75: {tp.get('p25_10d','--')}–{tp.get('p75_10d','--')}K)",
                  C_SKY)
    _draw_kpi_box(d1, MARGIN + 2 * (kw + 12), y, kw, kh, "CƠ BẢN DOANH NGHIỆP",
                  f"Điểm {fund.get('fundamental_score', 55)}/100 • ROE {fund.get('roe_pct', '--')}%",
                  f"P/E {fund.get('pe','--')}x • P/B {fund.get('pb','--')}x • Định giá: {fund.get('fair_value_k','--')}K",
                  C_AMBER)
    y += kh + 22

    # Executive Summary Banner
    y = _draw_section_title(d1, y, "Tóm Tắt Kết Luận Huấn Luyện Mega Model Toàn Lịch Sử")
    sum_lines = _wrap_lines(d1, rb.get("executive_summary", ""), F_BODY, PAGE_W - 2 * MARGIN - 28)
    box_h = max(68, len(sum_lines) * 22 + 22)
    d1.rounded_rectangle([MARGIN, y, PAGE_W - MARGIN, y + box_h], radius=10, fill=C_SKY_BG, outline="#7dd3fc", width=1)
    for li, line in enumerate(sum_lines):
        d1.text((MARGIN + 14, y + 12 + li * 22), line, font=F_BODY, fill=C_NAVY)
    y += box_h + 24

    # Buy & Sell Pyramiding Order Ladders
    y = _draw_section_title(d1, y, "Chiến Thuật Nhồi Lệnh Mua & Chốt Lời (Làm Tròn 1 Chữ Số)")
    buy_rows: List[List[Tuple[str, str]]] = []
    for b in (tl.get("buy_ladder") or [])[:4]:
        buy_rows.append([
            (str(b.get("label", "")), C_EMERALD),
            (f"{b.get('price', '--')}K", C_EMERALD),
            (f"{b.get('alloc_pct', 25)}%", C_NAVY),
            (f"{b.get('distance_pct', 0)}%", C_SLATE),
            (f"{b.get('win_prob_pct', 55)}%", C_SKY),
            (str(b.get("reason", "")), C_MUTED),
        ])
    y = _draw_table(
        d1, MARGIN, y, [120, 85, 75, 85, 85, PAGE_W - 2 * MARGIN - 450],
        ["Nhịp Mua", "Giá (1 số)", "Tỷ trọng", "Chiết khấu", "Win ~%", "Cơ sở định lượng"],
        buy_rows,
    )

    sell_rows: List[List[Tuple[str, str]]] = []
    for s in (tl.get("sell_ladder") or [])[:4]:
        sell_rows.append([
            (str(s.get("label", "")), C_AMBER),
            (f"{s.get('price', '--')}K", C_AMBER),
            (f"{s.get('alloc_pct', 25)}%", C_NAVY),
            (f"+{s.get('upside_pct', 0)}%", C_EMERALD),
            (f"{s.get('hit_prob_pct', 50)}%", C_SKY),
            (str(s.get("reason", "")), C_MUTED),
        ])
    y = _draw_table(
        d1, MARGIN, y, [120, 85, 75, 85, 85, PAGE_W - 2 * MARGIN - 450],
        ["Nhịp Bán", "Giá (1 số)", "Chốt %", "Kỳ vọng", "XS Chạm", "Mục tiêu kháng cự"],
        sell_rows,
    )

    # Visual 2D Order Ladder Chart inside Page 1 bottom
    y = _draw_section_title(d1, y + 4, "Biểu Đồ Phân Bổ Nhồi Lệnh & Khoảng Giá Kỳ Vọng")
    chart_h = 260
    d1.rounded_rectangle([MARGIN, y, PAGE_W - MARGIN, y + chart_h], radius=10, fill=C_ALT, outline=C_BORDER, width=1)
    all_lv = (
        [{"lbl": f"M{b['level_no']}", "p": float(b["price"]), "alloc": float(b["alloc_pct"]), "col": C_EMERALD} for b in (tl.get("buy_ladder") or [])]
        + [{"lbl": "LIVE", "p": cur_p, "alloc": 100.0, "col": C_SKY}]
        + [{"lbl": f"B{s['level_no']}", "p": float(s["price"]), "alloc": float(s["alloc_pct"]), "col": C_AMBER} for s in (tl.get("sell_ladder") or [])]
    )
    all_lv.sort(key=lambda r: r["p"])
    bar_x0 = MARGIN + 22
    bar_max_w = PAGE_W - 2 * MARGIN - 310
    row_step = max(22, (chart_h - 30) // max(1, len(all_lv)))
    max_alloc = max([float(x.get("alloc", 25)) for x in all_lv if x.get("lbl") != "LIVE"] + [40.0])
    for i, item in enumerate(all_lv):
        ry = y + 16 + i * row_step
        d1.text((bar_x0, ry + 2), f"{item['lbl']:<5} {item['p']:.1f}K", font=F_MONO_SM, fill=item["col"])
        bx_start = bar_x0 + 135
        if item["lbl"] == "LIVE":
            mid_y = ry + (row_step - 4) // 2
            for dx in range(0, bar_max_w, 12):
                d1.line([bx_start + dx, mid_y, min(bx_start + bar_max_w, bx_start + dx + 7), mid_y], fill=C_SKY, width=3)
            d1.text((bx_start + bar_max_w + 14, ry + 2), "Giá Live hiện tại", font=F_SM_B, fill=C_SKY)
        else:
            bw = int(max(24, (item["alloc"] / max_alloc) * bar_max_w))
            d1.rounded_rectangle([bx_start, ry + 2, bx_start + bw, ry + row_step - 5], radius=4, fill=item["col"])
            d1.text((bx_start + bw + 14, ry + 2), f"Tỷ trọng {item['alloc']:.0f}%", font=F_SM_B, fill=C_SLATE)

    _draw_footer(d1, sym, gen_at)
    pages.append(im1)

    # =========================================================================
    # PAGE 2: 6-STAGE AUDIT (>= 10,000 TRIALS / STAGE) + FUNNEL CASCADE + TOP INDICATORS
    # =========================================================================
    # PAGE 2: 6-STAGE AUDIT ACROSS ALL 8 TIMEFRAMES (1D->1Y) + CASCADE + INDICATORS
    # =========================================================================
    im2 = Image.new("RGB", (PAGE_W, PAGE_H), C_BG)
    d2 = ImageDraw.Draw(im2)
    h_trained_cnt = len(mega_result.get("horizons_trained") or ["1D", "3D", "1W", "2W", "1M", "3M", "6M", "1Y"])
    y = _draw_header(
        d2, sym, 2, 4,
        f"Kiểm Chứng 6 Tầng Trên Tất Cả {h_trained_cnt} Khung Thời Gian (1D → 1Y) • Tổng {tot_trials:,} Phép Thử",
    )

    y = _draw_section_title(d2, y, "Bảng Kiểm Định Phễu 6 Tầng Trên Toàn Bộ Dữ Liệu Lịch Sử (8 Khung)")
    st_rows: List[List[Tuple[str, str]]] = []
    for st in stages:
        p_flag = bool(st.get("passed"))
        avg_oos = st.get("avg_oos_winrate_pct", st.get("oos_winrate_pct", 50))
        st_rows.append([
            (str(st.get("short_name", "")), C_NAVY),
            (f"{int(st.get('trials_count', 0)):,}", C_PURPLE),
            (f"{st.get('avg_is_winrate_pct', st.get('is_winrate_pct', 50))}%", C_SLATE),
            (f"{avg_oos}%", C_EMERALD if float(avg_oos) >= 54 else C_NAVY),
            (f"{st.get('avg_profit_factor', st.get('profit_factor', 1.0))}", C_SKY),
            (f"Trội {st.get('best_horizon', '2W')}", C_SLATE),
            (str(st.get("best_variant_name", "")), C_MUTED),
            ("ĐẠT" if p_flag else "CHỜ", C_EMERALD if p_flag else C_AMBER),
        ])
    y = _draw_table(
        d2, MARGIN, y, [140, 110, 72, 78, 56, 78, PAGE_W - 2 * MARGIN - 602, 68],
        ["Tầng Lọc", "Phép Thử", "IS TB", "OOS TB", "PF TB", "Khung", "Biến Thể Vô Địch", "Live"],
        st_rows,
        row_h=34,
    )

    # 6-Stage x 8-Horizon OOS Winrate Breakdown Table
    y = _draw_section_title(d2, y + 4, "OOS Winrate (%) Chi Tiết Của 6 Tầng Theo Từng Khung Thời Gian (1D → 1Y)")
    h_keys8 = ["1D", "3D", "1W", "2W", "1M", "3M", "6M", "1Y"]
    bh_rows: List[List[Tuple[str, str]]] = []
    for st in stages:
        bh = st.get("by_horizon") or {}
        row_c: List[Tuple[str, str]] = [(str(st.get("short_name", "")), C_NAVY)]
        for hk in h_keys8:
            wr_h = float((bh.get(hk) or {}).get("oos_winrate_pct", 50.0))
            col_h = C_EMERALD if wr_h >= 56 else (C_SKY if wr_h >= 52 else C_CRIMSON)
            row_c.append((f"{wr_h:.1f}%", col_h))
        bh_rows.append(row_c)
    col_w_8 = (PAGE_W - 2 * MARGIN - 156) // 8
    y = _draw_table(
        d2, MARGIN, y, [156] + [col_w_8] * 8,
        ["Tầng Lọc"] + h_keys8,
        bh_rows,
        row_h=30,
    )

    # Cascade Funnel Progression Visualization
    y = _draw_section_title(d2, y + 4, "Hiệu Ứng Hội Tụ Tầng: Xác Suất Thắng Tích Lũy Khi Nối Tiếp Các Tầng")
    casc = inter.get("cascade_progression") or []
    casc_h = 216
    d2.rounded_rectangle([MARGIN, y, PAGE_W - MARGIN, y + casc_h], radius=10, fill=C_ALT, outline=C_BORDER, width=1)
    for idx, c in enumerate(casc[:6]):
        cy = y + 14 + idx * 32
        wr_c = float(c.get("winrate_pct", 52.0))
        fill_col = C_EMERALD if wr_c >= 58 else (C_SKY if wr_c >= 53 else C_AMBER)
        d2.text((MARGIN + 18, cy + 3), str(c.get("label", "")), font=F_SM_B, fill=C_NAVY)
        bx0 = MARGIN + 165
        max_bw = 620
        bw = int(max(40, min(max_bw, ((wr_c - 30.0) / 55.0) * max_bw)))
        d2.rounded_rectangle([bx0, cy + 2, bx0 + bw, cy + 22], radius=6, fill=fill_col)
        stat_txt = f"Win {wr_c:.1f}%  |  TB {c.get('avg_return_10d_pct', 0):+.2f}%  |  PF {c.get('profit_factor', 1.0)}  |  {int(c.get('samples', 0)):,} mẫu"
        d2.text((bx0 + bw + 14, cy + 3), stat_txt, font=F_SM_B, fill=C_SLATE)
    y += casc_h + 18

    # Top Historical Technical Indicators Backtest (top 8 fit comfortably above footer)
    y = _draw_section_title(d2, y, "Top 8 Chỉ Báo & Mô Hình Hiệu Quả Cao Nhất Trong Lịch Sử")
    inds = (inf.get("indicators_backtest") or [])[:8]
    ind_rows: List[List[Tuple[str, str]]] = []
    for ind in inds:
        sig_n = int(ind.get("current_signal_num", 0))
        ind_rows.append([
            (str(ind.get("name", "")), C_NAVY),
            (str(ind.get("current_value_str", "")), C_SLATE),
            (str(ind.get("current_signal_label", "")), C_EMERALD if sig_n > 0 else (C_CRIMSON if sig_n < 0 else C_MUTED)),
            (f"{ind.get('winrate_pct', 50)}%", C_EMERALD if float(ind.get("winrate_pct", 50)) >= 55 else C_NAVY),
            (f"{ind.get('avg_return_pct', 0):+.2f}%", C_SKY),
            (f"{ind.get('profit_factor', 1.0)}", C_PURPLE),
        ])
    _draw_table(
        d2, MARGIN, y, [245, 290, 120, 95, 100, PAGE_W - 2 * MARGIN - 850],
        ["Chỉ Báo / Mô Hình", "Giá Trị Hiện Tại", "Tín Hiệu", "Winrate", "Kỳ Vọng %", "Profit Factor"],
        ind_rows,
        row_h=30,
    )

    _draw_footer(d2, sym, gen_at)
    pages.append(im2)

    # =========================================================================
    # PAGE 3: 6x6 INTER-STAGE SYNERGY MATRIX + MEGA ARCHITECTURES + FEATURE GAIN
    # =========================================================================
    im3 = Image.new("RGB", (PAGE_W, PAGE_H), C_BG)
    d3 = ImageDraw.Draw(im3)
    y = _draw_header(
        d3, sym, 3, 4,
        f"Mối Liên Hệ Giữa Các Tầng (6×6 Synergy) & Huấn Luyện Đa Kiến Trúc Mega Model",
    )

    y = _draw_section_title(d3, y, "Ma Trận Winrate Đồng Thuận 6×6 & Hệ Số Cộng Hưởng (Synergy Lift)")
    jmat = inter.get("joint_winrate_matrix") or [[52.0] * 6 for _ in range(6)]
    lmat = inter.get("synergy_lift_matrix") or [[0.0] * 6 for _ in range(6)]
    st_short = ["T1 Định giá", "T2 Xu hướng", "T3 Động lượng", "T4 Biến động", "T5 Dòng tiền", "T6 Tâm lý"]

    # Draw 6x6 Heatmap Matrix cleanly on left, Feature Importance Bars on right
    cell_s = 74
    mx0 = MARGIN + 105
    my0 = y + 32
    for j in range(6):
        d3.text((mx0 + j * cell_s + 14, y + 6), f"Tầng {j+1}", font=F_SM_B, fill=C_NAVY)
    for i in range(6):
        d3.text((MARGIN, my0 + i * cell_s + 26), st_short[i], font=F_SM_B, fill=C_NAVY)
        for j in range(6):
            cx = mx0 + j * cell_s
            cy = my0 + i * cell_s
            jwr = float(jmat[i][j])
            lift = float(lmat[i][j])
            if i == j:
                bg = "#e2e8f0"
                fg = C_NAVY
            elif lift >= 2.5 or jwr >= 60.0:
                bg = "#a7f3d0"
                fg = "#065f46"
            elif lift >= 0.5:
                bg = "#bae6fd"
                fg = "#075985"
            elif lift <= -1.5:
                bg = "#fecaca"
                fg = "#991b1b"
            else:
                bg = C_ALT
                fg = C_SLATE
            d3.rectangle([cx + 2, cy + 2, cx + cell_s - 2, cy + cell_s - 2], fill=bg, outline=C_BORDER, width=1)
            d3.text((cx + 12, cy + 16), f"{jwr:.1f}%", font=F_MONO_SM, fill=fg)
            lift_s = "Đơn lẻ" if i == j else f"{lift:+.1f}%"
            d3.text((cx + 14, cy + 40), lift_s, font=F_SM, fill=fg)

    # Right column next to Heatmap: Feature Importances learned by Ridge + GBDT-80
    fx0 = mx0 + 6 * cell_s + 28
    fw_area = PAGE_W - MARGIN - fx0
    d3.text((fx0, y + 4), "Top Yếu Tố Quyết Định (Ridge + GBDT-80)", font=F_H3, fill=C_NAVY)
    f_imps = (mm.get("feature_importances") or [])[:9]
    max_imp = max([float(f.get("importance_pct", 1.0)) for f in f_imps] + [5.0])
    for fi, fobj in enumerate(f_imps):
        fy = my0 + fi * 48
        imp = float(fobj.get("importance_pct", 0.0))
        d3.text((fx0, fy), f"{fi+1}. {fobj.get('feature','')} ({fobj.get('ridge_sign','+')})", font=F_SM_B, fill=C_NAVY)
        bw = int(max(12, (imp / max_imp) * (fw_area - 100)))
        d3.rounded_rectangle([fx0, fy + 20, fx0 + bw, fy + 36], radius=4, fill=C_SKY if fobj.get("ridge_sign") == "+" else C_AMBER)
        d3.text((fx0 + bw + 8, fy + 19), f"{imp:.1f}%", font=F_MONO_SM, fill=C_SLATE)

    y = my0 + 6 * cell_s + 28

    # 8-Timeframe Mega Model Forecasts + 4-Architecture Leaderboard
    mm_by_h = mm.get("by_horizon") or {}
    if mm_by_h:
        y = _draw_section_title(d3, y, "Dự Báo Mega Model Đa Khung Thời Gian (Tất Cả 8 Khung 1D → 1Y)")
        h_rows_p3: List[List[Tuple[str, str]]] = []
        for hk in ["1D", "3D", "1W", "2W", "1M", "3M", "6M", "1Y"]:
            hv = mm_by_h.get(hk)
            if not hv:
                continue
            ret_v = float(hv.get("expected_return_pct", 0.0))
            h_rows_p3.append([
                (f"{hk} ({hv.get('bars')}P)", C_NAVY),
                (f"{hv.get('prob_up_pct', 50)}%", C_SKY),
                (f"{hv.get('target_price', '--')}K ({ret_v:+.2f}%)", C_EMERALD if ret_v >= 0 else C_CRIMSON),
                (f"{hv.get('p25_price','--')}–{hv.get('p75_price','--')}K", C_MUTED),
                (f"{hv.get('oos_winrate_pct', 50)}%", C_EMERALD if float(hv.get("oos_winrate_pct", 50)) >= 53 else C_NAVY),
                (f"{hv.get('gbdt_winrate_pct','--')}% / {hv.get('ridge_winrate_pct','--')}%", C_SLATE),
                (f"{hv.get('oos_profit_factor', 1.0)}", C_PURPLE),
            ])
        y = _draw_table(
            d3, MARGIN, y, [110, 95, 195, 165, 120, 210, PAGE_W - 2 * MARGIN - 895],
            ["Khung", "XS Tăng", "Mục Tiêu Mega", "P25–P75", "OOS Win", "GBDT / Ridge", "OOS PF"],
            h_rows_p3,
            row_h=27,
        )

    y = _draw_section_title(d3, y, "Hiệu Năng 4 Kiến Trúc Mega Model (Out-of-Sample Nghiêm Ngặt)")
    arch_rows: List[List[Tuple[str, str]]] = []
    for ar in mm.get("architecture_leaderboard") or []:
        arch_rows.append([
            (str(ar.get("name", "")), C_NAVY),
            (f"{ar.get('dir_acc_pct', 50)}%", C_SKY),
            (f"{ar.get('winrate_pct', 50)}%", C_EMERALD),
            (f"{ar.get('profit_factor', 1.0)}", C_PURPLE),
            (f"{ar.get('sharpe', 0.0)}", C_SLATE),
            (f"{ar.get('weight_pct', 100)}%", C_NAVY),
        ])
    y = _draw_table(
        d3, MARGIN, y, [380, 140, 140, 140, 140, PAGE_W - 2 * MARGIN - 940],
        ["Kiến Trúc Tự Train", "Đúng Hướng %", "OOS Winrate", "Profit Factor", "Sharpe OOS", "Trọng Số"],
        arch_rows,
        row_h=28,
    )

    # Walk-Forward 5 Expanding Folds
    y = _draw_section_title(d3, y + 2, "Kiểm Chứng Walk-Forward 5 Chu Kỳ Mở Rộng (Zero Leakage)")
    wf_rows: List[List[Tuple[str, str]]] = []
    for wf in mm.get("walk_forward_folds") or []:
        wf_rows.append([
            (f"Chu kỳ #{wf.get('fold')}", C_NAVY),
            (str(wf.get("test_period", "")), C_SLATE),
            (f"{wf.get('train_bars', 0):,} phiên", C_MUTED),
            (f"{wf.get('test_bars', 0):,} phiên", C_MUTED),
            (f"{wf.get('oos_winrate_pct', 50)}%", C_EMERALD if float(wf.get("oos_winrate_pct", 50)) >= 53 else C_NAVY),
            (f"{wf.get('oos_profit_factor', 1.0)}", C_SKY),
        ])
    if wf_rows:
        y = _draw_table(
            d3, MARGIN, y, [110, 320, 150, 150, 200, PAGE_W - 2 * MARGIN - 930],
            ["Fold", "Giai Đoạn Kiểm Chứng OOS", "Số Phiên Train", "Số Phiên Test", "OOS Winrate", "OOS PF"],
            wf_rows,
            row_h=27,
        )

    # Inter-stage Laws
    y = _draw_section_title(d3, y + 2, "Quy Luật Liên Kết Giữa Các Tầng (Synergy & Lead-Lag)")
    for law in (rb.get("inter_stage_laws") or [])[:3]:
        bg = C_EMERALD_BG if law.get("active_now") else C_ALT
        d3.rounded_rectangle([MARGIN, y, PAGE_W - MARGIN, y + 32], radius=7, fill=bg, outline=C_BORDER_LT, width=1)
        tag = "[ĐANG KÍCH HOẠT] " if law.get("active_now") else ""
        d3.text((MARGIN + 12, y + 8), tag + str(law.get("description", "")), font=F_SM_B if law.get("active_now") else F_SM, fill=C_NAVY)
        y += 37

    _draw_footer(d3, sym, gen_at)
    pages.append(im3)

    # =========================================================================
    # PAGE 4: DISTILLED ACTIONABLE PLAYBOOK & CHECKLIST
    # =========================================================================
    im4 = Image.new("RGB", (PAGE_W, PAGE_H), C_BG)
    d4 = ImageDraw.Draw(im4)
    y = _draw_header(
        d4, sym, 4, 4,
        f"Sổ Tay Quy Tắc Thực Chiến Đã Rút Trích Sau {tot_trials:,} Phép Thử — Mã {sym}",
    )

    y = _draw_section_title(d4, y, "A. Top Quy Tắc MUA Hiệu Quả Nhất Trên Dữ Liệu Ngoài Mẫu (OOS)")
    buy_rule_rows: List[List[Tuple[str, str]]] = []
    for r in rb.get("buy_rules") or []:
        buy_rule_rows.append([
            (f"Tầng {r.get('stage')}", C_SKY),
            (str(r.get("rule", "")), C_NAVY),
            (str(r.get("horizon", "")), C_SLATE),
            (f"{r.get('samples', 0)}", C_MUTED),
            (f"{r.get('winrate_pct', 50)}%", C_EMERALD),
            (f"{r.get('avg_return_pct', 0):+.2f}%", C_EMERALD),
            (f"{r.get('profit_factor', 1.0)}", C_PURPLE),
            ("ĐANG KHỚP" if r.get("active_now") else "Chờ", C_EMERALD if r.get("active_now") else C_MUTED),
        ])
    y = _draw_table(
        d4, MARGIN, y, [75, 430, 68, 70, 88, 95, 70, PAGE_W - 2 * MARGIN - 896],
        ["Tầng", "Điều Kiện Vào Lệnh Mua", "Khung", "Mẫu", "OOS Win", "Lãi TB", "PF", "Hiện Tại"],
        buy_rule_rows,
        row_h=38,
    )

    y = _draw_section_title(d4, y + 8, "B. Top Quy Tắc BÁN / CHỐT LỜI & PHÒNG TRÁNH BẪY")
    sell_rule_rows: List[List[Tuple[str, str]]] = []
    for r in rb.get("sell_risk_rules") or []:
        sell_rule_rows.append([
            (f"Tầng {r.get('stage')}", C_CRIMSON),
            (str(r.get("rule", "")), C_NAVY),
            (str(r.get("horizon", "")), C_SLATE),
            (f"{r.get('samples', 0)}", C_MUTED),
            (f"{r.get('winrate_pct', 50)}%", C_CRIMSON),
            (f"{r.get('avg_return_pct', 0):+.2f}%", C_AMBER),
            (f"{r.get('profit_factor', 1.0)}", C_PURPLE),
            ("CẢNH BÁO" if r.get("active_now") else "An toàn", C_CRIMSON if r.get("active_now") else C_EMERALD),
        ])
    y = _draw_table(
        d4, MARGIN, y, [75, 430, 68, 70, 88, 95, 70, PAGE_W - 2 * MARGIN - 896],
        ["Tầng", "Điều Kiện Cảnh Báo / Chốt Bán", "Khung", "Mẫu", "Độ Chính Xác", "Biên Độ", "PF", "Hiện Tại"],
        sell_rule_rows,
        row_h=38,
    )

    y = _draw_section_title(d4, y + 12, f"C. Bộ Nguyên Tắc Thực Chiến 5 Điểm Dành Riêng Cho Mã {sym}")
    for line in rb.get("golden_checklist") or []:
        wrapped = _wrap_lines(d4, line, F_BODY, PAGE_W - 2 * MARGIN - 34)
        bh = max(46, len(wrapped) * 22 + 20)
        d4.rounded_rectangle([MARGIN, y, PAGE_W - MARGIN, y + bh], radius=9, fill=C_EMERALD_BG, outline="#a7f3d0", width=1)
        for li, wl in enumerate(wrapped):
            d4.text((MARGIN + 16, y + 10 + li * 22), wl, font=F_BODY_B if li == 0 else F_BODY, fill="#065f46")
        y += bh + 12

    _draw_footer(d4, sym, gen_at)
    pages.append(im4)

    buf = io.BytesIO()
    pages[0].save(
        buf,
        format="PDF",
        resolution=150.0,
        save_all=True,
        append_images=pages[1:],
    )
    pdf_bytes = buf.getvalue()

    try:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        (REPORTS_DIR / f"{sym}_Rulebook.pdf").write_bytes(pdf_bytes)
    except Exception:
        pass

    return pdf_bytes
