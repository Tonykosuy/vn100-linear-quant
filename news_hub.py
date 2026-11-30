"""
Ultra-Fast 220+ Channel Vietnamese Economic, Corporate & Stock Market News Hub
with Continuous 5-Second Staggered Background Scanner.

Aggregates 4 live channel tiers (> 220 channels total):
  - Tier 1 (30 channels): Direct fast Vietnamese financial/economic RSS feeds
    (Vietstock, CafeF, VnExpress, CafeBiz, Tuổi Trẻ, Thanh Niên, Dân Trí,
    Người Lao Động, VietnamNet, Tiền Phong).
  - Tier 2 (35 channels): Curated Vietnamese Macro, Policy, Commodity, Banking,
    Enterprise & Sector Google News VN feeds scoped to trusted VN media.
  - Tier 3 (100+ channels): Dedicated per-ticker Corporate Filings & Events
    across the entire VN100 universe via Simplize API.
  - Tier 4 (60 channels): Dedicated per-ticker Breaking Google News VN streams
    for the 60 highest-liquidity VN100 bluechips.

Runs a daemon background ring-buffer scanner pulsing every 5 seconds to keep
items, breaking alerts, and channel health telemetry continuously updated.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime
import email.utils
import hashlib
import html
import json
import re
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

VN_TZ = datetime.timezone(datetime.timedelta(hours=7))

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, application/xml, text/xml, */*",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}

SCAN_INTERVAL_SEC = 5.0
RING_BUFFER_MAX = 900

# ---------------------------------------------------------------------------
# TIER 1: 30 Verified Direct Vietnamese Financial & Economic RSS Feeds
# ---------------------------------------------------------------------------
TIER1_DIRECT_RSS: List[Dict[str, Any]] = [
    {"id": "vs_stock", "name": "Vietstock Cổ phiếu", "category": "chung_khoan", "tier": 1, "kind": "rss", "url": "https://vietstock.vn/830/chung-khoan/co-phieu.rss"},
    {"id": "vs_biz", "name": "Vietstock Doanh nghiệp", "category": "doanh_nghiep", "tier": 1, "kind": "rss", "url": "https://vietstock.vn/737/doanh-nghiep/hoat-dong-kinh-doanh.rss"},
    {"id": "vs_macro", "name": "Vietstock Vĩ mô", "category": "vi_mo", "tier": 1, "kind": "rss", "url": "https://vietstock.vn/761/kinh-te/vi-mo.rss"},
    {"id": "vs_invest", "name": "Vietstock Kinh tế Đầu tư", "category": "vi_mo", "tier": 1, "kind": "rss", "url": "https://vietstock.vn/736/kinh-te/kinh-te-dau-tu.rss"},
    {"id": "vs_bank", "name": "Vietstock Ngân hàng", "category": "ngan_hang", "tier": 1, "kind": "rss", "url": "https://vietstock.vn/757/tai-chinh/ngan-hang.rss"},
    {"id": "vs_expert", "name": "Vietstock Nhận định", "category": "nhan_dinh", "tier": 1, "kind": "rss", "url": "https://vietstock.vn/145/chung-khoan/y-kien-chuyen-gia.rss"},
    {"id": "vs_policy", "name": "Vietstock Chính sách CK", "category": "chung_khoan", "tier": 1, "kind": "rss", "url": "https://vietstock.vn/143/chung-khoan/chinh-sach.rss"},
    {"id": "vs_deriv", "name": "Vietstock Phái sinh", "category": "chung_khoan", "tier": 1, "kind": "rss", "url": "https://vietstock.vn/785/chung-khoan/phai-sinh.rss"},
    {"id": "vs_global", "name": "Vietstock Tài chính QT", "category": "vi_mo", "tier": 1, "kind": "rss", "url": "https://vietstock.vn/772/the-gioi/tai-chinh-quoc-te.rss"},
    {"id": "vs_comm", "name": "Vietstock Hàng hóa", "category": "vi_mo", "tier": 1, "kind": "rss", "url": "https://vietstock.vn/742/hang-hoa/vang-va-kim-loai-quy.rss"},
    {"id": "vs_bds", "name": "Vietstock Bất động sản", "category": "bat_dong_san", "tier": 1, "kind": "rss", "url": "https://vietstock.vn/763/bat-dong-san/thi-truong-nha-dat.rss"},
    {"id": "vs_insider", "name": "Vietstock GD Nội bộ", "category": "co_tuc_noi_bo", "tier": 1, "kind": "rss", "url": "https://vietstock.vn/739/chung-khoan/giao-dich-noi-bo.rss"},
    {"id": "vs_div", "name": "Vietstock Cổ tức", "category": "co_tuc_noi_bo", "tier": 1, "kind": "rss", "url": "https://vietstock.vn/738/doanh-nghiep/co-tuc.rss"},
    {"id": "cf_stock", "name": "CafeF Chứng khoán", "category": "chung_khoan", "tier": 1, "kind": "rss", "url": "https://cafef.vn/thi-truong-chung-khoan.rss"},
    {"id": "cf_biz", "name": "CafeF Doanh nghiệp", "category": "doanh_nghiep", "tier": 1, "kind": "rss", "url": "https://cafef.vn/doanh-nghiep.rss"},
    {"id": "cf_bank", "name": "CafeF Tài chính NH", "category": "ngan_hang", "tier": 1, "kind": "rss", "url": "https://cafef.vn/tai-chinh-ngan-hang.rss"},
    {"id": "cf_macro", "name": "CafeF Vĩ mô Đầu tư", "category": "vi_mo", "tier": 1, "kind": "rss", "url": "https://cafef.vn/vi-mo-dau-tu.rss"},
    {"id": "cf_bds", "name": "CafeF Bất động sản", "category": "bat_dong_san", "tier": 1, "kind": "rss", "url": "https://cafef.vn/bat-dong-san.rss"},
    {"id": "cf_market", "name": "CafeF Thị trường", "category": "chung_khoan", "tier": 1, "kind": "rss", "url": "https://cafef.vn/thi-truong.rss"},
    {"id": "cf_digital", "name": "CafeF Kinh tế số", "category": "doanh_nghiep", "tier": 1, "kind": "rss", "url": "https://cafef.vn/kinh-te-so.rss"},
    {"id": "vne_biz", "name": "VnExpress Kinh doanh", "category": "doanh_nghiep", "tier": 1, "kind": "rss", "url": "https://vnexpress.net/rss/kinh-doanh.rss"},
    {"id": "vne_bds", "name": "VnExpress Bất động sản", "category": "bat_dong_san", "tier": 1, "kind": "rss", "url": "https://vnexpress.net/rss/bat-dong-san.rss"},
    {"id": "cb_biz", "name": "CafeBiz Kinh doanh", "category": "doanh_nghiep", "tier": 1, "kind": "rss", "url": "https://cafebiz.vn/rss/cau-chuyen-kinh-doanh.rss"},
    {"id": "tt_biz", "name": "Tuổi Trẻ Kinh doanh", "category": "vi_mo", "tier": 1, "kind": "rss", "url": "https://tuoitre.vn/rss/kinh-doanh.rss"},
    {"id": "tn_eco", "name": "Thanh Niên Kinh tế", "category": "vi_mo", "tier": 1, "kind": "rss", "url": "https://thanhnien.vn/rss/kinh-te.rss"},
    {"id": "dt_biz", "name": "Dân Trí Kinh doanh", "category": "doanh_nghiep", "tier": 1, "kind": "rss", "url": "https://dantri.com.vn/rss/kinh-doanh.rss"},
    {"id": "nld_eco", "name": "Người Lao Động Kinh tế", "category": "vi_mo", "tier": 1, "kind": "rss", "url": "https://nld.com.vn/rss/kinh-te.rss"},
    {"id": "vnn_biz", "name": "VietnamNet Kinh doanh", "category": "vi_mo", "tier": 1, "kind": "rss", "url": "https://vietnamnet.vn/rss/kinh-doanh.rss"},
    {"id": "vnn_bds", "name": "VietnamNet Bất động sản", "category": "bat_dong_san", "tier": 1, "kind": "rss", "url": "https://vietnamnet.vn/rss/bat-dong-san.rss"},
    {"id": "tp_eco", "name": "Tiền Phong Kinh tế", "category": "vi_mo", "tier": 1, "kind": "rss", "url": "https://tienphong.vn/rss/kinh-te-3.rss"},
]

# Backward-compatible subset reference
VN_RSS_SOURCES: List[Dict[str, Any]] = TIER1_DIRECT_RSS

# ---------------------------------------------------------------------------
# TIER 5: Verified Domestic Headline & International Finance/World RSS Feeds
# ---------------------------------------------------------------------------
TIER5_INTL_AND_HEADLINE_RSS: List[Dict[str, Any]] = [
    {"id": "vne_thoisu", "name": "VnExpress Thời sự", "category": "thoi_su_vn", "tier": 5, "kind": "rss", "lang": "vi", "url": "https://vnexpress.net/rss/thoi-su.rss"},
    {"id": "vne_world", "name": "VnExpress Thế giới", "category": "quoc_te", "tier": 5, "kind": "rss", "lang": "vi", "url": "https://vnexpress.net/rss/the-gioi.rss"},
    {"id": "tt_world", "name": "Tuổi Trẻ Thế giới", "category": "quoc_te", "tier": 5, "kind": "rss", "lang": "vi", "url": "https://tuoitre.vn/rss/the-gioi.rss"},
    {"id": "dt_world", "name": "Dân Trí Thế giới", "category": "quoc_te", "tier": 5, "kind": "rss", "lang": "vi", "url": "https://dantri.com.vn/rss/the-gioi.rss"},
    {"id": "bbc_biz", "name": "BBC Business", "category": "quoc_te", "tier": 5, "kind": "rss", "lang": "en", "url": "https://feeds.bbci.co.uk/news/business/rss.xml"},
    {"id": "bbc_world", "name": "BBC World", "category": "quoc_te", "tier": 5, "kind": "rss", "lang": "en", "url": "https://feeds.bbci.co.uk/news/world/rss.xml"},
    {"id": "guard_biz", "name": "The Guardian Business", "category": "quoc_te", "tier": 5, "kind": "rss", "lang": "en", "url": "https://www.theguardian.com/uk/business/rss"},
    {"id": "wsj_mkt", "name": "WSJ Markets", "category": "quoc_te", "tier": 5, "kind": "rss", "lang": "en", "url": "https://feeds.content.dowjones.io/public/rss/RSSMarketsMain"},
    {"id": "mw_top", "name": "MarketWatch", "category": "quoc_te", "tier": 5, "kind": "rss", "lang": "en", "url": "https://feeds.content.dowjones.io/public/rss/mw_topstories"},
    {"id": "ft_home", "name": "Financial Times", "category": "quoc_te", "tier": 5, "kind": "rss", "lang": "en", "url": "https://www.ft.com/rss/home"},
    {"id": "cnbc_mkt", "name": "CNBC Markets", "category": "quoc_te", "tier": 5, "kind": "rss", "lang": "en", "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258"},
]


def _gn_url(query: str) -> str:
    return (
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(query)
        + "&hl=vi&gl=VN&ceid=VN:vi"
    )


_TRUSTED_VN_SITES = (
    "(site:cafef.vn OR site:vietstock.vn OR site:vneconomy.vn OR "
    "site:tinnhanhchungkhoan.vn OR site:baodautu.vn OR site:vnexpress.net OR "
    "site:thoibaotaichinhvietnam.vn OR site:baochinhphu.vn)"
)

# ---------------------------------------------------------------------------
# TIER 2: 35 Vietnamese Macro, Policy, Commodity & Sector Channels (Google News VN)
# ---------------------------------------------------------------------------
_TIER2_TOPICS: List[Tuple[str, str, str, str]] = [
    ("t2_vnindex", "Kênh VN-Index & HOSE", "chung_khoan", f"(VN-Index OR HOSE OR HNX OR UPCOM) {_TRUSTED_VN_SITES} when:2d"),
    ("t2_vn30", "Kênh Rổ VN30 & Bluechip", "chung_khoan", f"(VN30 OR VN100 OR bluechip) {_TRUSTED_VN_SITES} when:3d"),
    ("t2_nhnn_rate", "NHNN & Lãi Suất", "vi_mo", f"(\"Ngân hàng Nhà nước\" OR \"lãi suất\" OR \"hút ròng\" OR OMO) {_TRUSTED_VN_SITES} when:3d"),
    ("t2_fx_usd", "Tỷ Giá USD/VND & Dự Trữ", "vi_mo", f"(\"tỷ giá\" OR \"USD/VND\" OR \"dự trữ ngoại hối\") {_TRUSTED_VN_SITES} when:3d"),
    ("t2_gold_comm", "Giá Vàng & Hàng Hóa", "vi_mo", f"(\"giá vàng\" OR SJC OR \"dầu thô\" OR Brent) {_TRUSTED_VN_SITES} when:3d"),
    ("t2_fdi_export", "FDI & Xuất Nhập Khẩu", "vi_mo", f"(FDI OR \"xuất khẩu\" OR \"nhập khẩu\" OR \"cán cân thương mại\") {_TRUSTED_VN_SITES} when:4d"),
    ("t2_pub_inv", "Đầu Tư Công & Hạ Tầng", "vi_mo", f"(\"đầu tư công\" OR \"cao tốc\" OR \"sân bay Long Thành\") {_TRUSTED_VN_SITES} when:4d"),
    ("t2_gdp_cpi", "GDP, CPI & Lạm Phát", "vi_mo", f"(GDP OR CPI OR \"lạm phát\" OR \"chỉ số giá\") {_TRUSTED_VN_SITES} when:4d"),
    ("t2_bctc_profit", "BCTC & Lợi Nhuận Quý", "doanh_nghiep", f"(\"báo cáo tài chính\" OR \"lãi ròng\" OR \"lợi nhuận quý\") {_TRUSTED_VN_SITES} when:3d"),
    ("t2_dividend", "Cổ Tức & Chia Thưởng", "co_tuc_noi_bo", f"(\"chia cổ tức\" OR \"cổ tức tiền mặt\" OR \"ngày giao dịch không hưởng quyền\") {_TRUSTED_VN_SITES} when:4d"),
    ("t2_insider", "Giao Dịch Nội Bộ & Cổ Đông Lớn", "co_tuc_noi_bo", f"(\"giao dịch nội bộ\" OR \"cổ đông lớn\" OR \"đăng ký mua\" OR \"chủ tịch mua\") {_TRUSTED_VN_SITES} when:4d"),
    ("t2_issuance", "Phát Hành Thêm & ESOP", "co_tuc_noi_bo", f"(\"phát hành thêm\" OR ESOP OR \"chào bán cổ phiếu\" OR \"tăng vốn\") {_TRUSTED_VN_SITES} when:5d"),
    ("t2_foreign_etf", "Khối Ngoại & Dòng Vốn ETF", "chung_khoan", f"(\"khối ngoại\" OR ETF OR Fubon OR VanEck OR \"mua ròng\") {_TRUSTED_VN_SITES} when:3d"),
    ("t2_upgrade", "Nâng Hạng Thị Trường FTSE/MSCI", "chung_khoan", f"(\"nâng hạng\" OR FTSE OR MSCI OR KRX OR \"pre-funding\") {_TRUSTED_VN_SITES} when:5d"),
    ("t2_bonds", "Trái Phiếu Doanh Nghiệp", "ngan_hang", f"(\"trái phiếu doanh nghiệp\" OR \"mua lại trái phiếu\" OR \"trái phiếu ngân hàng\") {_TRUSTED_VN_SITES} when:5d"),
    ("t2_margin", "Margin & Thanh Khoản Thị Trường", "chung_khoan", f"(margin OR \"dư nợ margin\" OR \"thanh khoản\" OR \"khớp lệnh\") {_TRUSTED_VN_SITES} when:3d"),
    ("t2_prop", "Tự Doanh CTCK", "chung_khoan", f"(\"tự doanh\" OR \"công ty chứng khoán\") {_TRUSTED_VN_SITES} when:3d"),
    ("t2_sec_bank", "Ngành Ngân Hàng & Tín Dụng", "ngan_hang", f"(\"tăng trưởng tín dụng\" OR \"nợ xấu\" OR \"lợi nhuận ngân hàng\") {_TRUSTED_VN_SITES} when:3d"),
    ("t2_sec_broker", "Ngành Chứng Khoán", "chung_khoan", f"(\"cổ phiếu chứng khoán\" OR \"thị phần môi giới\" OR SSI OR VND OR VCI) {_TRUSTED_VN_SITES} when:4d"),
    ("t2_sec_steel", "Ngành Thép & VLXD", "doanh_nghiep", f"(\"giá thép\" OR HRC OR \"tôn mạ\" OR HPG OR HSG OR NKG) {_TRUSTED_VN_SITES} when:4d"),
    ("t2_sec_bds", "Bất Động Sản Dân Cư", "bat_dong_san", f"(\"luật đất đai\" OR \"dự án bất động sản\" OR \"gỡ vướng pháp lý\") {_TRUSTED_VN_SITES} when:4d"),
    ("t2_sec_indpark", "Bất Động Sản Khu Công Nghiệp", "bat_dong_san", f"(\"khu công nghiệp\" OR KBC OR SZC OR IDC OR BCM) {_TRUSTED_VN_SITES} when:5d"),
    ("t2_sec_retail", "Bán Lẻ & Tiêu Dùng", "doanh_nghiep", f"(\"bán lẻ\" OR \"sức mua\" OR MWG OR PNJ OR FRT OR VNM OR MSN) {_TRUSTED_VN_SITES} when:4d"),
    ("t2_sec_tech", "Công Nghệ, Bán Dẫn & AI", "doanh_nghiep", f"(\"bán dẫn\" OR AI OR NVIDIA OR \"chuyển đổi số\" OR FPT OR CTR) {_TRUSTED_VN_SITES} when:5d"),
    ("t2_sec_oilgas", "Dầu Khí & Lọc Hóa Dầu", "doanh_nghiep", f"(\"Lô B Ô Môn\" OR \"dầu khí\" OR PVN OR PVD OR PVS OR BSR OR GAS) {_TRUSTED_VN_SITES} when:5d"),
    ("t2_sec_power", "Điện, Năng Lượng & QHĐ VIII", "doanh_nghiep", f"(\"Quy hoạch điện VIII\" OR EVN OR \"điện mặt trời\" OR \"điện gió\" OR POW OR PC1) {_TRUSTED_VN_SITES} when:5d"),
    ("t2_sec_agri", "Thủy Sản, Gạo & Nông Nghiệp", "doanh_nghiep", f"(\"cá tra\" OR \"tôm\" OR \"xuất khẩu gạo\" OR VHC OR ANV OR DBC) {_TRUSTED_VN_SITES} when:5d"),
    ("t2_sec_chem", "Hóa Chất, Phân Bón & Cao Su", "doanh_nghiep", f"(\"phân bón\" OR \"hóa chất\" OR \"cao su\" OR DGC OR DPM OR DCM OR GVR) {_TRUSTED_VN_SITES} when:5d"),
    ("t2_sec_port", "Cảng Biển & Logistics", "doanh_nghiep", f"(\"cảng biển\" OR \"giá cước vận tải biển\" OR GMD OR HAH OR VSC OR PVT) {_TRUSTED_VN_SITES} when:5d"),
    ("t2_sec_air", "Hàng Không & Du Lịch", "doanh_nghiep", f"(\"hàng không\" OR \"du lịch\" OR VJC OR HVN OR ACV) {_TRUSTED_VN_SITES} when:5d"),
    ("t2_ma", "M&A & Thâu Tóm Doanh Nghiệp", "doanh_nghiep", f"(M&A OR \"mua lại\" OR \"thoái vốn\" OR SCIC) {_TRUSTED_VN_SITES} when:5d"),
    ("t2_tax_law", "Chính Sách Thuế & Nghị Định Mới", "vi_mo", f"(\"giảm thuế VAT\" OR \"Chính phủ\" OR \"Quốc hội\" OR \"nghị định\") {_TRUSTED_VN_SITES} when:4d"),
    ("t2_fed_us", "FED & Chứng Khoán Mỹ", "vi_mo", f"(FED OR FOMC OR \"Dow Jones\" OR \"lãi suất Mỹ\") {_TRUSTED_VN_SITES} when:3d"),
    ("t2_china_asia", "Kinh Tế Trung Quốc & Châu Á", "vi_mo", f"(\"Trung Quốc\" OR PBOC OR \"kích thích kinh tế\") {_TRUSTED_VN_SITES} when:4d"),
    ("t2_risk_alert", "Cảnh Báo Vi Phạm & Kiểm Soát CK", "doanh_nghiep", f"(\"xử phạt\" OR \"hủy niêm yết\" OR \"diện kiểm soát\" OR \"vi phạm công bố\") {_TRUSTED_VN_SITES} when:5d"),
]

TIER2_MACRO_CHANNELS: List[Dict[str, Any]] = [
    {"id": cid, "name": cname, "category": cat, "tier": 2, "kind": "rss", "url": _gn_url(q)}
    for cid, cname, cat, q in _TIER2_TOPICS
]

# Built-in VN100 symbol aliases -> Ticker (expanded dynamically when SSI VN100 board loads)
TICKER_ALIASES: Dict[str, List[str]] = {
    "FPT": ["fpt corp", "ctcp fpt", "fpt software", "trương gia bình"],
    "VCB": ["vietcombank", "ngoại thương"],
    "BID": ["bidv"],
    "CTG": ["vietinbank", "công thương"],
    "TCB": ["techcombank", "kỹ thương"],
    "MBB": ["mbbank", "mb bank", "ngân hàng quân đội"],
    "VPB": ["vpbank", "việt nam thịnh vượng"],
    "ACB": ["á châu", "acb"],
    "STB": ["sacombank"],
    "HDB": ["hdbank"],
    "TPB": ["tpbank", "tiên phong"],
    "VIB": ["quốc tế vib"],
    "SHB": ["sài gòn hà nội"],
    "LPB": ["lpbank", "lộc phát"],
    "MSB": ["hàng hải msb"],
    "OCB": ["phương đông ocb"],
    "EIB": ["eximbank"],
    "HPG": ["hòa phát", "hoa phat", "trần đình long"],
    "HSG": ["tập đoàn hoa sen", "tôn hoa sen"],
    "NKG": ["thép nam kim"],
    "MWG": ["thế giới di động", "bách hóa xanh", "điện máy xanh"],
    "PNJ": ["vàng bạc đá quý phú nhuận"],
    "VNM": ["vinamilk", "sữa việt nam"],
    "MSN": ["masan", "winmart"],
    "SAB": ["sabeco", "bia sài gòn"],
    "VHM": ["vinhomes"],
    "VIC": ["vingroup", "vinfast"],
    "VRE": ["vincom retail"],
    "SSI": ["chứng khoán ssi"],
    "VND": ["vndirect"],
    "VCI": ["vietcap", "bản việt"],
    "HCM": ["chứng khoán hsc"],
    "VIX": ["chứng khoán vix"],
    "GAS": ["pv gas", "khí việt nam"],
    "PLX": ["petrolimex"],
    "BSR": ["lọc hóa dầu bình sơn"],
    "PVD": ["pv drilling"],
    "PVS": ["ptsc"],
    "POW": ["pv power", "điện lực dầu khí"],
    "REE": ["cơ điện lạnh ree"],
    "GMD": ["gemadept"],
    "KBC": ["kinh bắc", "đô thị kinh bắc"],
    "NVL": ["novaland"],
    "DXG": ["đất xanh"],
    "PDR": ["phát đạt"],
    "KDH": ["khang điền"],
    "NLG": ["nam long"],
    "FRT": ["fpt retail", "long châu"],
    "DGW": ["digiworld"],
    "DGC": ["hóa chất đức giang"],
    "DPM": ["đạm phú mỹ"],
    "DCM": ["đạm cà mau"],
    "GVR": ["cao su việt nam"],
    "VJC": ["vietjet"],
    "HVN": ["vietnam airlines"],
    "VTP": ["viettel post"],
    "CTR": ["viettel construction", "công trình viettel"],
    "PC1": ["tập đoàn pc1"],
}

DEFAULT_VN100_SET: Set[str] = set(TICKER_ALIASES.keys()) | {
    "BCM", "BVH", "GEX", "VGC", "BWE", "TDM", "VHC", "ANV", "IDI", "CMG", "ELC",
    "KDC", "SBT", "QNS", "DBC", "BAF", "HAG", "HAX", "VEA", "SZC", "IDC", "IJC",
    "SCG", "DIG", "CEO", "HDG", "BCG", "ASM", "CTS", "FTS", "BSI", "AGR", "ORS",
    "NAB", "SSB", "HT1", "BMP", "NTP", "PTB", "VCS", "TCH", "AGG", "CRE",
    "TLG", "PAN", "TMP", "NT2", "PPC", "GEG", "VCG", "HHV", "LCG", "FCN", "CTD",
    "HBC", "DPG", "KSB", "CII", "VSC", "HAH", "PVT", "VIP", "VOS", "SGP", "PHR",
    "DPR", "CSV", "LHG", "NTL", "DXS", "SCR", "HQC", "VND", "SHS", "MBS", "BVS",
}

TOP60_BLUECHIPS: List[str] = [
    "FPT", "VCB", "BID", "CTG", "TCB", "MBB", "VPB", "ACB", "STB", "HDB",
    "TPB", "VIB", "SHB", "LPB", "MSB", "OCB", "EIB", "HPG", "HSG", "NKG",
    "MWG", "PNJ", "VNM", "MSN", "SAB", "VHM", "VIC", "VRE", "SSI", "VND",
    "VCI", "HCM", "VIX", "GAS", "PLX", "BSR", "PVD", "PVS", "POW", "REE",
    "GMD", "KBC", "NVL", "DXG", "PDR", "KDH", "NLG", "FRT", "DGW", "DGC",
    "DPM", "DCM", "GVR", "VJC", "HVN", "VTP", "CTR", "PC1", "BCM", "BVH",
]

AMBIGUOUS_TICKERS: Set[str] = {
    "HCM", "VIP", "DIG", "PAN", "CRE", "GAS", "CEO", "MSB", "AGR", "VND",
    "AAA", "BMI", "ABS", "API", "BCG", "HAH", "TMP", "CTR", "SCR",
}


def _build_initial_channel_catalog() -> List[Dict[str, Any]]:
    channels: List[Dict[str, Any]] = []
    channels.extend(TIER1_DIRECT_RSS)
    channels.extend(TIER2_MACRO_CHANNELS)
    # Tier 3: Per-ticker corporate filings via Simplize across full VN100 universe (105+ channels)
    for sym in sorted(DEFAULT_VN100_SET):
        channels.append({
            "id": f"sim_{sym}",
            "name": f"Simplize Doanh nghiệp {sym}",
            "category": "doanh_nghiep",
            "tier": 3,
            "kind": "simplize",
            "symbol": sym,
            "url": f"https://api.simplize.vn/api/company/news-event/list-news?ticker={sym}&size=10&page=0",
        })
    # Tier 4: Per-ticker Google News VN breaking news for Top 60 liquid bluechips
    for sym in TOP60_BLUECHIPS:
        q = f"(\"cổ phiếu {sym}\" OR \"mã {sym}\" OR \"{sym}:\") {_TRUSTED_VN_SITES} when:5d"
        channels.append({
            "id": f"gn_tk_{sym}",
            "name": f"Tin Riêng Cổ Phiếu {sym}",
            "category": "chung_khoan",
            "tier": 4,
            "kind": "rss",
            "symbol": sym,
            "url": _gn_url(q),
        })
    return channels


VN_NEWS_CHANNELS: List[Dict[str, Any]] = _build_initial_channel_catalog()

POSITIVE_SIGNALS: List[Tuple[str, int, str]] = [
    ("tăng trưởng", 14, "Lợi nhuận / BCTC"),
    ("lãi ròng", 16, "Lợi nhuận / BCTC"),
    ("lợi nhuận kỷ lục", 24, "Lợi nhuận / BCTC"),
    ("vượt kế hoạch", 22, "Lợi nhuận / BCTC"),
    ("chia cổ tức", 18, "Cổ tức"),
    ("cổ tức tiền mặt", 22, "Cổ tức"),
    ("trúng thầu", 20, "M&A / Trúng thầu"),
    ("ký hợp đồng", 15, "M&A / Trúng thầu"),
    ("mở rộng", 10, "Mở rộng KD"),
    ("mua ròng", 16, "Khối ngoại"),
    ("nâng hạng", 18, "Vĩ mô / Nâng hạng"),
    ("hạ lãi suất", 18, "Vĩ mô / Lãi suất"),
    ("giảm lãi suất", 16, "Vĩ mô / Lãi suất"),
    ("khởi sắc", 12, "Xu hướng tích cực"),
    ("bứt phá", 16, "Động lượng giá"),
    ("vượt đỉnh", 18, "Động lượng giá"),
    ("khuyến nghị mua", 22, "Phân tích CTCK"),
    ("khả quan", 14, "Phân tích CTCK"),
    ("tích cực", 10, "Xu hướng tích cực"),
    ("hồi phục", 12, "Xu hướng tích cực"),
    ("giải ngân", 14, "Dòng tiền / Đầu tư công"),
    ("đầu tư công", 12, "Dòng tiền / Đầu tư công"),
    ("mua vào", 15, "Giao dịch nội bộ"),
    ("fdi tăng", 14, "Vĩ mô FDI"),
    ("rate cut", 18, "Fed / Lãi suất QT"),
    ("rally", 14, "Thị trường QT"),
    ("surge", 14, "Thị trường QT"),
    ("soar", 14, "Thị trường QT"),
    ("stimulus", 15, "Kích thích KT"),
    ("beats expectations", 16, "KQKD Tích cực"),
]

NEGATIVE_SIGNALS: List[Tuple[str, int, str]] = [
    ("lỗ ròng", -24, "Cảnh báo / Rủi ro"),
    ("thua lỗ", -22, "Cảnh báo / Rủi ro"),
    ("sụt giảm", -16, "Cảnh báo / Rủi ro"),
    ("lao dốc", -18, "Cảnh báo / Rủi ro"),
    ("bán tháo", -20, "Áp lực bán"),
    ("bán mạnh", -16, "Áp lực bán"),
    ("bán ròng", -15, "Khối ngoại"),
    ("từ nhiệm", -16, "Nhân sự / Quản trị"),
    ("rút lui", -14, "Nhân sự / Quản trị"),
    ("xử phạt", -18, "Pháp lý / Thanh tra"),
    ("vi phạm", -16, "Pháp lý / Thanh tra"),
    ("khởi tố", -28, "Pháp lý / Thanh tra"),
    ("bắt tạm giam", -28, "Pháp lý / Thanh tra"),
    ("hủy niêm yết", -26, "Cảnh báo / Rủi ro"),
    ("kiểm soát", -14, "Cảnh báo / Rủi ro"),
    ("cảnh báo", -14, "Cảnh báo / Rủi ro"),
    ("chậm công bố", -12, "Pháp lý / Thanh tra"),
    ("nợ xấu", -16, "Rủi ro tín dụng"),
    ("vỡ nợ", -26, "Rủi ro tín dụng"),
    ("tăng lãi suất", -16, "Vĩ mô / Lãi suất"),
    ("lạm phát tăng", -14, "Vĩ mô / Lãi suất"),
    ("tỷ giá tăng", -12, "Tỷ giá USD/VND"),
    ("áp lực bán", -14, "Áp lực bán"),
    ("điều chỉnh mạnh", -14, "Áp lực bán"),
    ("thận trọng", -8, "Tâm lý thị trường"),
    ("bán ra", -12, "Giao dịch nội bộ"),
    ("sell-off", -18, "Thị trường QT"),
    ("selloff", -18, "Thị trường QT"),
    ("plunge", -18, "Thị trường QT"),
    ("tumble", -16, "Thị trường QT"),
    ("slump", -16, "Thị trường QT"),
    ("recession", -18, "Vĩ mô QT"),
    ("rate hike", -16, "Fed / Lãi suất QT"),
    ("tariff", -14, "Thuế quan / Thương mại"),
]

_CACHE_LOCK = threading.Lock()
_STORE_LOCK = threading.Lock()
_NEWS_CACHE: Dict[str, Any] = {"fetched_at_ts": 0.0, "payload": None}
_TICKER_NEWS_CACHE: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}
_VN100_DYNAMIC: Dict[str, str] = {}

_LIVE_STORE: Dict[str, Any] = {
    "items_by_norm": {},       # norm_title -> item dict
    "channel_stats": {},       # channel_id -> stats dict
    "scan_ticks": 0,
    "last_tick_at": "",
    "last_tick_ts": 0.0,
    "last_tick_ms": 0.0,
    "new_items_last_tick": 0,
    "last_batch_channels": [],
    "priority_symbols": set(),
    "cursors": {"t1": 0, "t2": 0, "t34": 0},
    "scanner_started": False,
}
_SCANNER_THREAD: Optional[threading.Thread] = None


def set_vn100_universe(stocks: Iterable[Dict[str, Any]]) -> None:
    """Register live VN100 symbol -> Vietnamese company name mapping and expand Simplize channels."""
    new_syms: List[str] = []
    with _CACHE_LOCK:
        existing_ids = {c["id"] for c in VN_NEWS_CHANNELS}
        for s in stocks:
            sym = str(s.get("symbol") or "").upper().strip()
            comp = str(s.get("company_vi") or s.get("companyNameVi") or "").lower().strip()
            if sym and 2 <= len(sym) <= 5:
                _VN100_DYNAMIC[sym] = comp
                cid = f"sim_{sym}"
                if cid not in existing_ids:
                    existing_ids.add(cid)
                    new_syms.append(sym)
                    VN_NEWS_CHANNELS.append({
                        "id": cid,
                        "name": f"Simplize Doanh nghiệp {sym}",
                        "category": "doanh_nghiep",
                        "tier": 3,
                        "kind": "simplize",
                        "symbol": sym,
                        "url": f"https://api.simplize.vn/api/company/news-event/list-news?ticker={sym}&size=10&page=0",
                    })


def set_priority_symbols(symbols: Iterable[str]) -> None:
    """Prioritize selected / portfolio tickers inside the 5-second scanner rotation."""
    clean = {str(s or "").upper().strip() for s in symbols if s}
    with _STORE_LOCK:
        _LIVE_STORE["priority_symbols"].update(clean)


def _clean_html(raw: Any) -> str:
    txt = str(raw or "")
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = html.unescape(txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _parse_pub_dt(raw_date: str) -> Tuple[float, str, float]:
    now = datetime.datetime.now(VN_TZ)
    dt: Optional[datetime.datetime] = None
    if raw_date:
        try:
            dt = email.utils.parsedate_to_datetime(raw_date.strip())
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=VN_TZ)
            else:
                dt = dt.astimezone(VN_TZ)
        except Exception:
            dt = None
        if dt is None:
            for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                try:
                    dt = datetime.datetime.strptime(raw_date.strip()[:19], fmt).replace(tzinfo=VN_TZ)
                    break
                except Exception:
                    continue
    if dt is None:
        dt = now
    ts = dt.timestamp()
    age_hours = max(0.0, (now.timestamp() - ts) / 3600.0)
    return ts, dt.strftime("%Y-%m-%d %H:%M"), round(age_hours, 2)


def extract_tickers_from_text(title: str, summary: str = "") -> List[str]:
    """Detect VN100 stock tickers accurately from Vietnamese financial headlines."""
    universe = DEFAULT_VN100_SET | set(_VN100_DYNAMIC.keys())
    found: List[str] = []
    seen: Set[str] = set()
    full_text = f"{title} {summary[:280]}"
    full_low = full_text.lower()

    for m in re.finditer(r"(?<![A-Z0-9])([A-Z]{3})(?![A-Z0-9])", full_text):
        tk = m.group(1)
        if tk not in universe or tk in seen:
            continue
        if tk in AMBIGUOUS_TICKERS:
            ctx_ok = bool(
                re.search(rf"(?:\({tk}\)|{tk}:|cổ phiếu\s+{tk}|mã\s+{tk}|nhà\s+{tk})", full_text)
            )
            if not ctx_ok:
                continue
        seen.add(tk)
        found.append(tk)

    for tk, aliases in TICKER_ALIASES.items():
        if tk in seen:
            continue
        for al in aliases:
            if len(al) >= 5 and al in full_low:
                seen.add(tk)
                found.append(tk)
                break

    for tk, comp_low in _VN100_DYNAMIC.items():
        if tk in seen or not comp_low:
            continue
        core = re.sub(r"^(?:công ty cổ phần|ngân hàng tmcp|tập đoàn|tổng công ty)\s+", "", comp_low).strip()
        if len(core) >= 8 and core in full_low:
            seen.add(tk)
            found.append(tk)

    return found[:8]


def score_article_sentiment(
    title: str,
    summary: str = "",
    age_hours: float = 24.0,
    tickers: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Compute sentiment score [-100, +100], catalysts & urgency tier."""
    title_low = title.lower()
    body_low = f"{title_low} {summary.lower()}"
    score = 0
    catalysts: List[str] = []
    cat_seen: Set[str] = set()

    for phrase, delta, tag in POSITIVE_SIGNALS:
        if phrase in body_low:
            mult = 1.35 if phrase in title_low else 1.0
            score += int(round(delta * mult))
            if tag not in cat_seen:
                cat_seen.add(tag)
                catalysts.append(tag)

    for phrase, delta, tag in NEGATIVE_SIGNALS:
        if phrase in body_low:
            mult = 1.35 if phrase in title_low else 1.0
            score += int(round(delta * mult))
            if tag not in cat_seen:
                cat_seen.add(tag)
                catalysts.append(tag)

    score = max(-100, min(100, score))
    if score >= 14:
        s_label = "Tích cực"
    elif score <= -14:
        s_label = "Tiêu cực"
    else:
        s_label = "Trung lập"

    has_tickers = bool(tickers)
    if age_hours <= 3.0 and (abs(score) >= 24 or has_tickers):
        urgency = "BREAKING"
    elif age_hours <= 12.0 and (abs(score) >= 16 or has_tickers):
        urgency = "HIGH"
    else:
        urgency = "NORMAL"

    return {
        "sentiment_score": score,
        "sentiment_label": s_label,
        "catalysts": catalysts[:4] or ["Tin thị trường"],
        "urgency": urgency,
    }


def _is_valid_image_url(url: Any) -> str:
    raw = html.unescape(str(url or "").strip())
    if not raw or not (raw.startswith("http://") or raw.startswith("https://")):
        return ""
    low = raw.lower()
    bad_tokens = ("1x1", "pixel", "spacer", "blank.gif", "logo.svg", ".svg", "favicon", "tracker", "doubleclick", "scorecardresearch")
    if any(tok in low for tok in bad_tokens):
        return ""
    return raw


def _extract_rss_image(item_el: ET.Element, raw_desc_html: str) -> str:
    """Extract clean article thumbnail URL from RSS <enclosure>, <media:*>, or raw <img> HTML."""
    enc = item_el.find("enclosure")
    if enc is not None:
        e_url = _is_valid_image_url(enc.attrib.get("url"))
        e_type = (enc.attrib.get("type") or "").lower()
        if e_url and (not e_type or e_type.startswith("image/") or any(ext in e_url.lower() for ext in (".jpg", ".jpeg", ".png", ".webp"))):
            return e_url

    for el in item_el.iter():
        tag_low = str(el.tag or "").lower()
        if tag_low.endswith("thumbnail") or tag_low.endswith("content") or tag_low.endswith("image"):
            m_url = _is_valid_image_url(el.attrib.get("url") or el.text)
            if m_url:
                return m_url

    if raw_desc_html:
        for pat in (
            r'<img[^>]+(?:src|data-src)\s*=\s*["\']([^"\']+)["\']',
            r'<img[^>]+(?:src|data-src)\s*=\s*([^\s>]+)',
        ):
            m = re.search(pat, raw_desc_html, flags=re.IGNORECASE)
            if m:
                c_url = _is_valid_image_url(m.group(1))
                if c_url:
                    return c_url
    return ""


def _fetch_one_rss(src: Dict[str, Any], timeout: float = 3.2) -> Tuple[str, List[Dict[str, Any]], float, str]:
    t0 = time.perf_counter()
    url = src["url"]
    hint_sym = str(src.get("symbol") or "").upper().strip()
    out: List[Dict[str, Any]] = []
    err = ""
    try:
        req = urllib.request.Request(url, headers=HTTP_HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().lstrip()
        root = ET.fromstring(raw)
        items = root.findall(".//item")[:28]
        for it in items:
            title = _clean_html(it.findtext("title"))
            link = _clean_html(it.findtext("link"))
            raw_desc = it.findtext("description") or ""
            image_url = _extract_rss_image(it, raw_desc)
            desc = _clean_html(raw_desc)
            pub_raw = _clean_html(it.findtext("pubDate"))
            if not title or not link:
                continue
            ts, pub_str, age_h = _parse_pub_dt(pub_raw)
            tickers = extract_tickers_from_text(title, desc)
            if hint_sym and hint_sym not in tickers and (
                hint_sym in title.upper() or any(al in title.lower() for al in TICKER_ALIASES.get(hint_sym, []))
            ):
                tickers = [hint_sym] + tickers
            sent = score_article_sentiment(title, desc, age_h, tickers)
            uid = hashlib.sha1(f"{title.lower()}|{link}".encode("utf-8", errors="ignore")).hexdigest()[:14]
            out.append({
                "id": uid,
                "title": title,
                "summary": desc[:260] + ("..." if len(desc) > 260 else ""),
                "url": link,
                "image_url": image_url,
                "source": src["name"],
                "source_id": src["id"],
                "tier": src.get("tier", 1),
                "category": src["category"],
                "lang": src.get("lang", "vi"),
                "published_ts": ts,
                "published_at": pub_str,
                "age_hours": age_h,
                "tickers": tickers,
                **sent,
            })
    except Exception as exc:
        err = str(exc)[:100]
    ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return src["id"], out, ms, err


def fetch_ticker_simplize_news(symbol: str, force_refresh: bool = False) -> List[Dict[str, Any]]:
    """Fetch official corporate filings & news for a specific VN100 ticker via Simplize API."""
    sym = str(symbol or "").upper().strip()
    if not sym:
        return []
    now = time.time()
    if not force_refresh and sym in _TICKER_NEWS_CACHE:
        ts_c, cached_items = _TICKER_NEWS_CACHE[sym]
        if (now - ts_c) < 90.0:
            return cached_items

    out: List[Dict[str, Any]] = []
    try:
        u = f"https://api.simplize.vn/api/company/news-event/list-news?ticker={urllib.parse.quote(sym)}&size=12&page=0"
        req = urllib.request.Request(u, headers=HTTP_HEADERS)
        with urllib.request.urlopen(req, timeout=3.5) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
        for it in payload.get("data") or []:
            title = _clean_html(it.get("title") or "")
            if not title:
                continue
            desc = _clean_html(it.get("description") or "")
            slug = str(it.get("slug") or "").strip()
            link = f"https://simplize.vn/tin-tuc/{slug}" if slug else f"https://simplize.vn/co-phieu/{sym}"
            cdate = str(it.get("createdDate") or "")
            ts, pub_str, age_h = _parse_pub_dt(cdate)
            tickers = sorted(set([sym] + [str(t).upper() for t in (it.get("tickers") or []) if t]))[:8]
            sent = score_article_sentiment(title, desc, age_h, tickers)
            img_u = _is_valid_image_url(it.get("imageUrl") or it.get("thumbnail") or it.get("image"))
            out.append({
                "id": str(it.get("id") or hashlib.sha1(title.encode()).hexdigest()[:14]),
                "title": title,
                "summary": desc[:260] + ("..." if len(desc) > 260 else ""),
                "url": link,
                "image_url": img_u,
                "source": f"Simplize ({sym})",
                "source_id": f"sim_{sym}",
                "tier": 3,
                "category": "doanh_nghiep",
                "lang": "vi",
                "published_ts": ts,
                "published_at": cdate or pub_str,
                "age_hours": age_h,
                "tickers": tickers,
                **sent,
            })
    except Exception:
        pass
    _TICKER_NEWS_CACHE[sym] = (now, out)
    return out


def _fetch_one_channel(ch: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]], float, str]:
    kind = ch.get("kind", "rss")
    if kind == "simplize":
        t0 = time.perf_counter()
        sym = str(ch.get("symbol") or "").upper()
        try:
            rows = fetch_ticker_simplize_news(sym, force_refresh=True)
            err = "" if rows is not None else "Empty"
        except Exception as exc:
            rows = []
            err = str(exc)[:80]
        ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return ch, rows, ms, err
    _, rows, ms, err = _fetch_one_rss(ch, timeout=3.2)
    return ch, rows, ms, err


def _merge_batch_into_store(batch_channels: List[Dict[str, Any]], max_workers: int = 16) -> Dict[str, Any]:
    """Scan `batch_channels` in parallel and merge results into `_LIVE_STORE`."""
    t0 = time.perf_counter()
    results: List[Tuple[Dict[str, Any], List[Dict[str, Any]], float, str]] = []
    with ThreadPoolExecutor(max_workers=min(max_workers, max(1, len(batch_channels)))) as ex:
        futs = [ex.submit(_fetch_one_channel, ch) for ch in batch_channels]
        for fut in as_completed(futs):
            try:
                results.append(fut.result())
            except Exception:
                pass

    now_str = datetime.datetime.now(VN_TZ).strftime("%H:%M:%S")
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    new_count = 0

    with _STORE_LOCK:
        store_items = _LIVE_STORE["items_by_norm"]
        ch_stats = _LIVE_STORE["channel_stats"]

        for ch, rows, ms, err in results:
            cid = ch["id"]
            ok_flag = len(rows) > 0 and not err
            prev = ch_stats.get(cid)
            # Track channel health; mark True if it ever returned articles cleanly
            ch_stats[cid] = {
                "id": cid,
                "name": ch["name"],
                "category": ch["category"],
                "tier": int(ch.get("tier", 1)),
                "symbol": ch.get("symbol", ""),
                "last_scanned_at": now_str,
                "count": len(rows),
                "latency_ms": ms,
                "ok": ok_flag or (bool(prev and prev.get("ok")) and not err),
                "error": err,
            }
            for it in rows:
                norm_t = re.sub(r"[^a-z0-9\u00c0-\u1ef9]", "", (it.get("title") or "").lower())[:72]
                if not norm_t:
                    continue
                if norm_t not in store_items:
                    new_count += 1
                    store_items[norm_t] = it
                else:
                    # Keep fresher published_ts & merge discovered tickers + thumbnail
                    old = store_items[norm_t]
                    merged_tk = list(dict.fromkeys((old.get("tickers") or []) + (it.get("tickers") or [])))[:8]
                    old["tickers"] = merged_tk
                    if not old.get("image_url") and it.get("image_url"):
                        old["image_url"] = it["image_url"]
                    if it.get("published_ts", 0) > old.get("published_ts", 0):
                        old["published_ts"] = it["published_ts"]
                        old["published_at"] = it["published_at"]

        # Trim ring buffer to RING_BUFFER_MAX newest articles
        if len(store_items) > RING_BUFFER_MAX:
            sorted_pairs = sorted(
                store_items.items(),
                key=lambda kv: float(kv[1].get("published_ts") or 0.0),
                reverse=True,
            )[:RING_BUFFER_MAX]
            _LIVE_STORE["items_by_norm"] = dict(sorted_pairs)

        _LIVE_STORE["scan_ticks"] = int(_LIVE_STORE["scan_ticks"]) + 1
        _LIVE_STORE["last_tick_at"] = datetime.datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S")
        _LIVE_STORE["last_tick_ts"] = time.time()
        _LIVE_STORE["last_tick_ms"] = elapsed_ms
        _LIVE_STORE["new_items_last_tick"] = new_count
        _LIVE_STORE["last_batch_channels"] = [ch["name"] for ch in batch_channels[:12]]

    return {
        "batch_size": len(batch_channels),
        "new_items": new_count,
        "elapsed_ms": elapsed_ms,
    }


def _select_next_staggered_batch() -> List[Dict[str, Any]]:
    """Pick 16 staggered channels across all 4 tiers every 5 seconds."""
    with _CACHE_LOCK:
        channels = list(VN_NEWS_CHANNELS)
    t1 = [c for c in channels if c.get("tier") == 1]
    t2 = [c for c in channels if c.get("tier") == 2]
    t34 = [c for c in channels if c.get("tier") in (3, 4)]

    with _STORE_LOCK:
        cur = _LIVE_STORE["cursors"]
        prio_syms = set(_LIVE_STORE["priority_symbols"])

        # 8 rotating Tier 1 direct RSS
        b1 = [t1[(cur["t1"] + i) % len(t1)] for i in range(min(8, len(t1)))]
        cur["t1"] = (cur["t1"] + 8) % max(1, len(t1))

        # 3 rotating Tier 2 Macro/Policy
        b2 = [t2[(cur["t2"] + i) % len(t2)] for i in range(min(3, len(t2)))]
        cur["t2"] = (cur["t2"] + 3) % max(1, len(t2))

        # 5 Tier 3/4 ticker channels (preferring 1 priority symbol + 4 rotating)
        b34: List[Dict[str, Any]] = []
        if prio_syms:
            prio_list = [c for c in t34 if c.get("symbol") in prio_syms]
            if prio_list:
                b34.append(prio_list[cur["t34"] % len(prio_list)])
        while len(b34) < 5 and t34:
            cand = t34[cur["t34"] % len(t34)]
            cur["t34"] = (cur["t34"] + 1) % len(t34)
            if cand not in b34:
                b34.append(cand)

    return b1 + b2 + b34


def _scanner_loop() -> None:
    """Continuous daemon scanning 220+ channels in staggered 5-second batches."""
    # Initial fast burst: all 30 Tier-1 feeds + first 6 Tier-2 Macro feeds
    try:
        with _CACHE_LOCK:
            channels = list(VN_NEWS_CHANNELS)
        init_batch = [c for c in channels if c.get("tier") == 1] + [c for c in channels if c.get("tier") == 2][:6]
        _merge_batch_into_store(init_batch, max_workers=16)
    except Exception:
        pass

    while True:
        t0 = time.perf_counter()
        try:
            batch = _select_next_staggered_batch()
            _merge_batch_into_store(batch, max_workers=16)
        except Exception:
            pass
        elapsed = time.perf_counter() - t0
        time.sleep(max(0.5, SCAN_INTERVAL_SEC - elapsed))


def start_continuous_5s_scanner(priority_symbols: Optional[Iterable[str]] = None) -> None:
    """Idempotently start the 5-second background news scanner daemon."""
    global _SCANNER_THREAD
    if priority_symbols:
        set_priority_symbols(priority_symbols)
    with _STORE_LOCK:
        if _LIVE_STORE["scanner_started"] and _SCANNER_THREAD and _SCANNER_THREAD.is_alive():
            return
        _LIVE_STORE["scanner_started"] = True
        _SCANNER_THREAD = threading.Thread(target=_scanner_loop, name="vn100-news-5s-scanner", daemon=True)
        _SCANNER_THREAD.start()


def get_live_news_snapshot(
    portfolio_symbols: Optional[Iterable[str]] = None,
    limit: int = 380,
) -> Dict[str, Any]:
    """Return immediate live snapshot from the 220+ channel 5-second ring-buffer."""
    pf_set = {str(s).upper().strip() for s in (portfolio_symbols or []) if s}
    if pf_set:
        set_priority_symbols(pf_set)

    with _CACHE_LOCK:
        total_channels = len(VN_NEWS_CHANNELS)
        tier_counts = {
            "tier1_direct_rss": sum(1 for c in VN_NEWS_CHANNELS if c.get("tier") == 1),
            "tier2_macro_policy": sum(1 for c in VN_NEWS_CHANNELS if c.get("tier") == 2),
            "tier3_vn100_simplize": sum(1 for c in VN_NEWS_CHANNELS if c.get("tier") == 3),
            "tier4_bluechip_streams": sum(1 for c in VN_NEWS_CHANNELS if c.get("tier") == 4),
        }

    with _STORE_LOCK:
        raw_list = [dict(it) for it in _LIVE_STORE["items_by_norm"].values()]
        stats_list = [dict(s) for s in _LIVE_STORE["channel_stats"].values()]
        scan_ticks = int(_LIVE_STORE["scan_ticks"])
        last_tick_at = str(_LIVE_STORE["last_tick_at"] or "")
        last_tick_ms = float(_LIVE_STORE["last_tick_ms"] or 0.0)
        new_last = int(_LIVE_STORE["new_items_last_tick"] or 0)
        last_batch = list(_LIVE_STORE["last_batch_channels"])

    raw_list.sort(key=lambda x: float(x.get("published_ts") or 0.0), reverse=True)
    for it in raw_list:
        it["in_portfolio"] = any(tk in pf_set for tk in (it.get("tickers") or []))

    by_category: Dict[str, int] = {}
    ticker_counts: Dict[str, int] = {}
    breaking_count = 0
    pos_scores: List[int] = []
    for it in raw_list:
        cat = str(it.get("category") or "khac")
        by_category[cat] = by_category.get(cat, 0) + 1
        if it.get("urgency") == "BREAKING":
            breaking_count += 1
        pos_scores.append(int(it.get("sentiment_score") or 0))
        for tk in it.get("tickers") or []:
            ticker_counts[tk] = ticker_counts.get(tk, 0) + 1

    macro_sent = round(sum(pos_scores[:90]) / max(1, len(pos_scores[:90])), 1)
    top_tickers = sorted(ticker_counts.items(), key=lambda kv: kv[1], reverse=True)[:18]
    channels_ok = sum(1 for s in stats_list if s.get("ok"))

    return {
        "ok": True,
        "fetched_at": last_tick_at or datetime.datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S"),
        "last_tick_at": last_tick_at,
        "elapsed_ms": last_tick_ms,
        "scan_interval_sec": int(SCAN_INTERVAL_SEC),
        "scan_ticks": scan_ticks,
        "new_items_last_tick": new_last,
        "last_batch_channels": last_batch,
        "from_cache": False,
        "channels_total": total_channels,
        "channels_scanned_count": len(stats_list),
        "channels_ok_count": channels_ok,
        "sources_total": total_channels,
        "sources_ok": channels_ok,
        "tier_breakdown": tier_counts,
        "sources_stats": sorted(stats_list, key=lambda s: (not s.get("ok"), -int(s.get("count") or 0)))[:45],
        "total": len(raw_list),
        "breaking_count": breaking_count,
        "by_category": by_category,
        "top_tickers": [{"symbol": k, "count": v} for k, v in top_tickers],
        "macro_sentiment_score": macro_sent,
        "items": raw_list[:limit],
    }


def fetch_all_vn_news(
    force_refresh: bool = False,
    portfolio_symbols: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """
    Aggregate & return live news from the 220+ Vietnamese channel network.
    Ensures the 5-second background scanner is active, and runs an immediate
    Tier-1 + priority batch refresh if empty or `force_refresh=True`.
    """
    start_continuous_5s_scanner(priority_symbols=portfolio_symbols)
    pf_set = {str(s).upper().strip() for s in (portfolio_symbols or []) if s}

    with _STORE_LOCK:
        cur_ticks = int(_LIVE_STORE["scan_ticks"])
        cur_len = len(_LIVE_STORE["items_by_norm"])

    if force_refresh or cur_ticks == 0 or cur_len == 0:
        with _CACHE_LOCK:
            channels = list(VN_NEWS_CHANNELS)
        urgent_batch = [c for c in channels if c.get("tier") == 1][:24]
        urgent_batch += [c for c in channels if c.get("tier") == 2][:6]
        if pf_set:
            urgent_batch += [c for c in channels if c.get("symbol") in pf_set][:8]
        _merge_batch_into_store(urgent_batch, max_workers=16)

    return get_live_news_snapshot(portfolio_symbols=portfolio_symbols, limit=380)


def get_ticker_news_context(symbol: str, force_refresh: bool = False) -> Dict[str, Any]:
    """
    Return fused news intelligence (0-100 score, sentiment, catalysts, recent articles)
    specifically for a VN100 ticker from Simplize + 220+ VN news channels.
    """
    sym = str(symbol or "").upper().strip()
    if sym:
        set_priority_symbols([sym])
    simplize_list = fetch_ticker_simplize_news(sym, force_refresh=force_refresh)
    all_vn = fetch_all_vn_news(force_refresh=force_refresh, portfolio_symbols=[sym])

    rss_matches = [
        it for it in (all_vn.get("items") or [])
        if sym in (it.get("tickers") or [])
    ]

    merged: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for it in simplize_list + rss_matches:
        norm_t = re.sub(r"[^a-z0-9\u00c0-\u1ef9]", "", (it.get("title") or "").lower())[:64]
        if norm_t and norm_t not in seen:
            seen.add(norm_t)
            merged.append(it)

    merged.sort(key=lambda x: x.get("published_ts", 0.0), reverse=True)

    scores = [float(x.get("sentiment_score") or 0.0) for x in merged[:12]]
    macro_s = float(all_vn.get("macro_sentiment_score") or 0.0)
    if scores:
        avg_sent = 0.80 * (sum(scores) / len(scores)) + 0.20 * macro_s
    else:
        avg_sent = 0.50 * macro_s

    news_score = round(max(10.0, min(95.0, 50.0 + avg_sent * 0.75)), 1)
    catalysts: List[str] = []
    for it in merged[:8]:
        for c in it.get("catalysts") or []:
            if c not in catalysts and c != "Tin thị trường":
                catalysts.append(c)

    return {
        "symbol": sym,
        "news_score_0_100": news_score,
        "sentiment_avg": round(avg_sent, 1),
        "macro_sentiment_score": round(macro_s, 1),
        "positive_count": sum(1 for x in merged if (x.get("sentiment_score") or 0) >= 14),
        "negative_count": sum(1 for x in merged if (x.get("sentiment_score") or 0) <= -14),
        "article_count": len(merged),
        "channels_total": all_vn.get("channels_total", len(VN_NEWS_CHANNELS)),
        "catalysts": catalysts[:6] or ["Tin thị trường chung"],
        "articles": merged[:15],
        "fetched_at": all_vn.get("fetched_at") or "",
    }


def _fetch_og_image_for_url(url: str, timeout: float = 3.5) -> str:
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": HTTP_HEADERS["User-Agent"],
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if ctype and "html" not in ctype and "xml" not in ctype:
                return ""
            chunk = resp.read(52428).decode("utf-8", errors="ignore")
        for pat in (
            r'<meta[^>]+(?:property|name)\s*=\s*["\'](?:og:image(?::secure_url)?|twitter:image(?::src)?)["\'][^>]+content\s*=\s*["\']([^"\']+)["\']',
            r'<meta[^>]+content\s*=\s*["\']([^"\']+)["\'][^>]+(?:property|name)\s*=\s*["\'](?:og:image(?::secure_url)?|twitter:image(?::src)?)["\']',
        ):
            m = re.search(pat, chunk, flags=re.IGNORECASE)
            if m:
                clean = _is_valid_image_url(m.group(1))
                if clean:
                    return clean
    except Exception:
        pass
    return ""


def enrich_article_images(
    articles: List[Dict[str, Any]],
    max_fetch: int = 18,
    timeout: float = 3.5,
) -> None:
    """Concurrently fill missing `image_url` fields via og:image / twitter:image meta tags."""
    targets: List[Dict[str, Any]] = []
    seen_urls: Set[str] = set()
    for art in articles:
        if not isinstance(art, dict) or art.get("image_url"):
            continue
        u = str(art.get("url") or "").strip()
        if not u.startswith("http") or u in seen_urls:
            continue
        seen_urls.add(u)
        targets.append(art)
        if len(targets) >= max_fetch:
            break

    if not targets:
        return

    with ThreadPoolExecutor(max_workers=min(10, len(targets))) as ex:
        futs = {ex.submit(_fetch_og_image_for_url, str(art["url"]), timeout): art for art in targets}
        for fut in as_completed(futs):
            art = futs[fut]
            try:
                img = fut.result()
                if img:
                    art["image_url"] = img
            except Exception:
                pass


def fetch_morning_newspaper_bundle(
    portfolio_symbols: Iterable[str] = (),
    highlight_symbols: Optional[Iterable[str]] = None,
    max_age_hours: float = 36.0,
    include_intl: bool = True,
) -> Dict[str, Any]:
    """
    One-shot serverless news aggregator (zero background threads) for:
      - Portfolio holdings news (Tier 1 + Simplize filings)
      - VN100 corporate & market highlights
      - Domestic VN macro & general news (including VnExpress Thời sự)
      - International & global market headlines (VI world + EN global finance)
    Automatically enriches missing thumbnails via og:image for visual morning emails.
    """
    t0 = time.perf_counter()
    pf_list = [str(s).upper().strip() for s in portfolio_symbols if str(s or "").strip()]
    pf_set = set(pf_list)
    hl_list = [
        str(s).upper().strip()
        for s in (highlight_symbols or ())
        if str(s or "").strip() and str(s).upper().strip() not in pf_set
    ][:8]

    rss_channels: List[Dict[str, Any]] = list(TIER1_DIRECT_RSS)
    if include_intl:
        rss_channels.extend(TIER5_INTL_AND_HEADLINE_RSS)
    simplize_syms = list(dict.fromkeys(pf_list + hl_list))

    all_raw: List[Dict[str, Any]] = []
    sources_ok = 0
    total_sources = len(rss_channels) + len(simplize_syms)

    with ThreadPoolExecutor(max_workers=20) as ex:
        rss_futs = [ex.submit(_fetch_one_rss, ch, 4.0) for ch in rss_channels]
        sim_futs = [ex.submit(fetch_ticker_simplize_news, sym, True) for sym in simplize_syms]
        for fut in as_completed(rss_futs):
            try:
                _, rows, _, err = fut.result()
                if rows and not err:
                    sources_ok += 1
                all_raw.extend(rows)
            except Exception:
                pass
        for fut in as_completed(sim_futs):
            try:
                rows = fut.result()
                if rows:
                    sources_ok += 1
                all_raw.extend(rows)
            except Exception:
                pass

    by_norm: Dict[str, Dict[str, Any]] = {}
    for it in all_raw:
        norm_t = re.sub(r"[^a-z0-9\u00c0-\u1ef9]", "", (it.get("title") or "").lower())[:72]
        if not norm_t:
            continue
        if norm_t not in by_norm:
            by_norm[norm_t] = dict(it)
        else:
            old = by_norm[norm_t]
            old["tickers"] = list(dict.fromkeys((old.get("tickers") or []) + (it.get("tickers") or [])))[:8]
            if not old.get("image_url") and it.get("image_url"):
                old["image_url"] = it["image_url"]
            if float(it.get("published_ts") or 0.0) > float(old.get("published_ts") or 0.0):
                old["published_ts"] = it["published_ts"]
                old["published_at"] = it["published_at"]
                old["age_hours"] = it["age_hours"]

    items = list(by_norm.values())
    for it in items:
        it["in_portfolio"] = any(tk in pf_set for tk in (it.get("tickers") or []))

    items.sort(key=lambda x: (float(x.get("published_ts") or 0.0), 1 if x.get("image_url") else 0), reverse=True)

    # 1. Portfolio news (allow up to 72h so held positions show context even on Monday morning)
    portfolio_news = [
        it for it in items
        if it["in_portfolio"] and float(it.get("age_hours") or 999.0) <= max(72.0, max_age_hours)
    ][:12]
    used_ids: Set[str] = {str(it.get("id")) for it in portfolio_news}

    # 2. VN100 corporate news
    vn100_candidates = [
        it for it in items
        if str(it.get("id")) not in used_ids
        and it.get("category") != "quoc_te"
        and bool(it.get("tickers"))
        and float(it.get("age_hours") or 999.0) <= max_age_hours
    ]
    vn100_candidates.sort(
        key=lambda x: (
            1 if x.get("age_hours", 99.0) <= 24.0 else 0,
            1 if x.get("image_url") else 0,
            abs(int(x.get("sentiment_score") or 0)),
            float(x.get("published_ts") or 0.0),
        ),
        reverse=True,
    )
    vn100_corporate_news = vn100_candidates[:10]
    used_ids.update(str(it.get("id")) for it in vn100_corporate_news)

    # 3. Domestic VN macro & headline news
    macro_candidates = [
        it for it in items
        if str(it.get("id")) not in used_ids
        and it.get("category") != "quoc_te"
        and float(it.get("age_hours") or 999.0) <= max_age_hours
    ]
    macro_candidates.sort(
        key=lambda x: (
            1 if x.get("age_hours", 99.0) <= 24.0 else 0,
            1 if x.get("category") in ("thoi_su_vn", "vi_mo", "ngan_hang", "chung_khoan") else 0,
            1 if x.get("image_url") else 0,
            float(x.get("published_ts") or 0.0),
        ),
        reverse=True,
    )
    vn_macro_news = macro_candidates[:8]
    used_ids.update(str(it.get("id")) for it in vn_macro_news)

    # 4. International & global financial news (balanced VI world + EN global markets)
    intl_all = [
        it for it in items
        if str(it.get("id")) not in used_ids
        and it.get("category") == "quoc_te"
        and float(it.get("age_hours") or 999.0) <= max(48.0, max_age_hours)
    ]
    intl_vi = [it for it in intl_all if it.get("lang") == "vi"]
    intl_en = [it for it in intl_all if it.get("lang") == "en"]
    intl_vi.sort(key=lambda x: (1 if x.get("image_url") else 0, float(x.get("published_ts") or 0.0)), reverse=True)
    intl_en.sort(key=lambda x: (1 if x.get("image_url") else 0, float(x.get("published_ts") or 0.0)), reverse=True)

    international_news: List[Dict[str, Any]] = []
    take_vi = intl_vi[:4]
    take_en = intl_en[:4]
    international_news.extend(take_vi)
    international_news.extend(take_en)
    if len(international_news) < 8:
        rem = [it for it in intl_vi[4:] + intl_en[4:] if it not in international_news]
        international_news.extend(rem[: 8 - len(international_news)])
    international_news.sort(key=lambda x: float(x.get("published_ts") or 0.0), reverse=True)

    # 5. Breaking alerts across all scanned articles
    breaking_alerts = [
        it for it in items
        if float(it.get("age_hours") or 999.0) <= 6.0
        and (
            it["in_portfolio"]
            or abs(int(it.get("sentiment_score") or 0)) >= 24
            or it.get("urgency") == "BREAKING"
        )
    ][:10]

    # Enrich thumbnails for selected articles that lack RSS image_url
    curated_refs: List[Dict[str, Any]] = []
    seen_obj_ids: Set[int] = set()
    for grp in (portfolio_news, vn100_corporate_news, vn_macro_news, international_news, breaking_alerts):
        for art in grp:
            if id(art) not in seen_obj_ids:
                seen_obj_ids.add(id(art))
                curated_refs.append(art)
    enrich_article_images(curated_refs, max_fetch=18, timeout=3.5)

    dom_scores = [int(it.get("sentiment_score") or 0) for it in items if it.get("category") != "quoc_te"][:90]
    macro_sent = round(sum(dom_scores) / max(1, len(dom_scores)), 1)

    return {
        "ok": True,
        "fetched_at": datetime.datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S"),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "sources_total": total_sources,
        "sources_ok": sources_ok,
        "total_scanned": len(items),
        "macro_sentiment_score": macro_sent,
        "portfolio_news": portfolio_news,
        "vn100_corporate_news": vn100_corporate_news,
        "vn_macro_news": vn_macro_news,
        "international_news": international_news,
        "breaking_alerts": breaking_alerts,
    }


if __name__ == "__main__":
    print("Total channels registered:", len(VN_NEWS_CHANNELS))
    res = fetch_all_vn_news(force_refresh=True, portfolio_symbols=["FPT", "HPG", "VCB"])
    print(json.dumps({k: v for k, v in res.items() if k not in ("items", "sources_stats")}, ensure_ascii=False, indent=2))
    print("sample_items:", json.dumps(res["items"][:3], ensure_ascii=False, indent=2))
