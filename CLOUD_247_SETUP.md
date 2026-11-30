# 🚀 Hướng Dẫn Chạy VN100 Quant 24/7 Miễn Phí (Không Cần Server)

Hệ thống được thiết kế theo kiến trúc **Serverless Hybrid (GitHub Actions Public Repo + Google Apps Script)** để chạy tự động **24/7, 0đ chi phí, không cần treo máy tính hay thuê VPS**, đồng thời đảm bảo quét **100/100 mã VN100 trong ~15–25 giây**.

---

## 1. So Sánh Các Công Cụ Chạy 24/7 Miễn Phí Tối Ưu Nhất

| Nền tảng | Chi phí | Giới hạn & Độ ổn định | Phù hợp trong kiến trúc VN100 Quant |
| :--- | :--- | :--- | :--- |
| **GitHub Actions (Repo Public)** | **0đ (Không giới hạn phút)** | Chạy `ubuntu-latest` miễn phí không giới hạn phút cho Public Repo, hỗ trợ `cron` + NumPy/SciPy đầy đủ. | **Bộ não chính**: Báo sáng `07:25`, Radar 15 phút `09:00–15:45`, Báo cáo Kết phiên `15:10` & đẩy snapshot công khai lên nhánh `market-data`. |
| **Google Apps Script + Sheets** | **0đ (Google Cloud)** | Chạy trigger 5 phút/lần, tối đa 6 phút/lần & 90 phút/ngày, `MailApp` gửi thẳng Gmail không cần SMTP. | **Radar 5 phút & Sổ Danh Mục Di Động**: Đọc snapshot từ nhánh `market-data` + giá Live SSI, báo khẩn dưới 5 phút & cho bạn sửa danh mục ngay trên điện thoại. |
| **Oracle Cloud Always Free** | 0đ (cần thẻ xác minh) | 4 OCPU ARM + 24GB RAM vĩnh viễn, nhưng dễ hết slot & khó đăng ký thẻ ở VN. | Dùng nếu sau này bạn muốn host Web UI 24/7 + WebSocket. |
| **Cloudflare Workers Cron** | 0đ (3 Cron Triggers) | Giới hạn CPU 10ms/request, không chạy được NumPy/SciPy native. | Chỉ hợp làm proxy nhẹ, không đủ tính toán 100 mã Quant. |
| **Render / HF Spaces Free** | 0đ | Tự ngủ sau 15 phút không truy cập, cron hạn chế. | Không phù hợp cho cảnh báo thời gian thực. |

> **Tại sao lại nhanh? (Kiến trúc Phễu 3 Tầng trong `vn100_scanner.py`):**
> - **Tầng 1 (~2.5s):** 1 request lấy bảng giá Live 100 mã SSI + 20 luồng song song tải 1 năm nến ngày cho 100 mã + 5 năm VN-Index + vĩ mô toàn cầu Yahoo (`VIX`, `S&P500`, `DXY`, `US10Y`, `Vàng`, `Brent`).
> - **Tầng 2 (~2s):** Vector hóa bằng NumPy toàn bộ 100 mã (Hồi quy OLS, Tứ phân vị ghép nhóm Q1–Q3, Hỗ trợ/Kháng cự, Thang Mua/Bán cấu trúc 1 chữ số thập phân, 6 mẫu hình tăng sớm & 8 quy luật cảnh báo sập).
> - **Tầng 3 (~8–12s):** Chỉ gọi API Cơ bản (`P/E`, `P/B`, `ROE`, `Fair Value`) và Tin tức doanh nghiệp cho các mã trong Danh mục + Top mã cách Vùng Mua `≤ 5%` + Top Breakout. Tổng thời gian toàn dự án chỉ **~15–25 giây**!

---

## 2. Kích Hoạt 24/7 Chỉ Trong 3 Phút (GitHub Actions)

Repository của bạn là **Public** (`Tonykosuy/vn100-linear-quant`) nên GitHub Actions được **miễn phí không giới hạn phút chạy**.

### Bước 1: Đẩy code mới lên GitHub
Kiểm tra `git status` đảm bảo không có file nhạy cảm (`data/alert_config.json`, `data/portfolio_state.json` đều đã nằm trong `.gitignore`), rồi commit & push lên nhánh `main`.

### Bước 2: Thêm GitHub Secrets (tuyệt đối bảo mật)
Vào GitHub repo → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**, thêm các khóa sau:

| Tên Secret | Bắt buộc? | Giá trị mẫu / Giải thích |
| :--- | :---: | :--- |
| `GMAIL_SENDER` | ✅ | Gmail dùng để gửi thư (VD: `tenban@gmail.com`) |
| `GMAIL_APP_PASSWORD` | ✅ | Mật khẩu ứng dụng Google 16 ký tự (không phải mật khẩu đăng nhập Gmail) |
| `TARGET_EMAIL` | ✅ | Email nhận báo cáo (có thể nhập nhiều mail cách nhau bởi dấu phẩy) |
| `PORTFOLIO_JSON` | ✅* | JSON danh mục của bạn, VD:<br>`{"cash_vnd":100000000,"risk_profile":"balanced","holdings":[{"symbol":"FPT","shares":1000,"avg_price":50.0},{"symbol":"VCB","shares":1000,"avg_price":60.0}]}` |
| `GSHEETS_PORTFOLIO_URL` | Tùy chọn | URL Web App Google Apps Script (`.../exec`) nếu muốn sửa danh mục trên Google Sheets |
| `GSHEETS_TOKEN` | Tùy chọn | Mã `API_TOKEN` khớp với Script Properties trong Apps Script |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | Tùy chọn | Nếu muốn nhận thêm tin nhắn khẩn qua Telegram |

> **Lưu ý bảo mật:** Workflow chỉ đẩy file **`vn100_public_snapshot.json`** (chỉ chứa giá, mốc mua bán công khai & điểm rủi ro thị trường — **0% thông tin danh mục, tiền mặt hay email**) sang nhánh riêng `market-data`. Toàn bộ mail P&L cá nhân đi thẳng qua Gmail SMTP bảo mật và **không bao giờ** lưu thành artifact công khai.

### Bước 3: Bật Actions & Chạy thử
1. Vào tab **Actions** trên GitHub → bật workflows nếu được hỏi.
2. Bấm **VN100 Morning Brief** → **Run workflow** (chọn `dry_run: false`) để nhận ngay **Báo Sáng** đầu tiên vào Gmail!
3. Lịch chạy tự động hàng ngày (theo giờ Việt Nam UTC+7):
   - **07:25 sáng (hàng ngày):** `vn100_morning_brief.yml` — Báo Sáng trực quan có ảnh bài báo (Danh mục + VN100 + Vĩ mô VN + Quốc tế + Watchlist ATO).
   - **Mỗi 15 phút từ 09:00–15:45 (T2–T6):** `vn100_intraday_radar.yml` — Quét khẩn biến động sập/bùng nổ, mã Danh mục & mã VN100 cách vùng mua `≤ 5%`.
   - **15:10 chiều (T2–T6):** `vn100_eod_report.yml` — Tổng kết Lãi/Lỗ kết phiên + Thang nhồi lệnh + Top mã VN100 `≤ 5%` + Kiểm toán 8 quy luật sập.

---

## 3. (Tùy Chọn) Nâng Tốc Độ Radar Lên Mỗi 5 Phút Với Google Sheets + Apps Script

Nếu muốn cảnh báo trong phiên nhanh hơn nữa (**mỗi 5 phút**) và chỉnh sửa danh mục cổ phiếu ngay trên ứng dụng Google Sheets trên điện thoại:

1. Tạo một Google Sheet mới → **Tiện ích mở rộng** → **Apps Script**.
2. Dán toàn bộ nội dung file `integrations/google_apps_script.gs` vào và Lưu.
3. Chọn hàm **`setupFast5MinTriggers`** → bấm **Chạy (Run)** → Cấp quyền truy cập Google Sheets & Mail.
   - Hàm này tự tạo tab **`Portfolio_Input`** (để bạn điền Tiền mặt, Số lượng, Giá vốn) và cài trigger 5 phút chạy `watchLiveIntraday5Min()`.
4. Xem `API_TOKEN` trong phần **Nhật ký thực thi (Execution Log)** hoặc **Project Settings → Script Properties**.
5. Bấm **Triển khai (Deploy)** → **Triển khai mới (New deployment)** → **Ứng dụng web (Web app)**:
   - Execute as: **Me (Tôi)**
   - Who has access: **Anyone (Bất kỳ ai)**
6. Copy URL `.../exec` dán vào GitHub Secret `GSHEETS_PORTFOLIO_URL`, và `API_TOKEN` vào `GSHEETS_TOKEN`. Từ đây mỗi lần bạn sửa cổ phiếu trên Google Sheets, GitHub Actions tự động đồng bộ theo!

---

## 4. Bộ Quy Luật Nhận Biết Sớm Cú Sập & Bùng Nổ Trong Dự Án

### A. 8 Quy Luật Nhận Biết Sớm Cú Sập (`market_regime.py`)
1. **C1 — O'Neil Distribution Days (15%):** Đếm số phiên VN-Index giảm `≥ 0.2%` kèm thanh khoản lớn hơn phiên trước (hoặc phiên chững đà `stalling`) trong 25 phiên gần nhất. Từ 4–5 phiên trở lên là dấu hiệu tổ chức xả hàng ẩn.
2. **C2 — Phân Kỳ Độ Rộng & Hindenburg Omen Proxy (15%):** Đo `% mã VN100 nằm trên MA50 / MA200` và xung lực `McClellan Oscillator`. Nếu VN-Index sát đỉnh nhưng `% > MA50` tụt mạnh so với đỉnh 20 ngày → phân kỳ âm nguy hiểm.
3. **C3 — Kritzman Absorption Ratio (13%):** Dùng phân tích thành phần chính **PCA** trên ma trận tương quan lợi suất VN100 (60 phiên gần nhất). Khi `ΔAR` tăng vọt (`Z > +1σ`), các mã mất tính phân hóa và gắn kết chặt → rủi ro sập dây chuyền.
4. **C4 — Kritzman-Li Turbulence Index (13%):** Tính **Khoảng cách Mahalanobis** của vector lợi suất đa cổ phiếu hiện tại so với hiệp phương sai bình thường 120 phiên. Bách phân vị `> 85%` báo hiệu nhiễu loạn thanh khoản hệ thống.
5. **C5 — Sornette LPPLS Bubble Fragility (12%):** Đo độ cong tăng trưởng siêu hàm mũ (`ln(P) ~ c₂t²`), độ giãn quá mức khỏi MA200 và phân kỳ âm RSI trên VN-Index.
6. **C6 — Bùng Nổ Biến Động, Lệch Đuôi & Amihud Illiquidity (10%):** So sánh `Vol 10D / Vol 60D`, độ lệch âm phân phối lợi suất (left-tail skewness) và tỷ số thiếu thanh khoản Amihud.
7. **C7 — Vi Cấu Trúc Thị Trường Việt Nam (12%):** Đếm số mã VN100 giảm sàn (`≤ -6.4%`), dòng tiền ròng khối ngoại tính bằng tỷ VNĐ và diễn biến nhóm dẫn dắt beta cao (Chứng khoán & Bất động sản).
8. **C8 — Lây Lan Vĩ Mô Toàn Cầu (10%):** Giám sát `CBOE VIX`, `S&P 500`, `DXY`, `US 10Y Yield` theo thời gian thực qua Yahoo Finance.

> **Quy tắc hợp lưu:** Nếu có từ **3/8 quy luật** đồng thời phát mức `HIGH`/`CRITICAL`, hệ thống cộng thêm điểm phạt hợp lưu (`+8`) và cảnh báo hạ margin / giữ tiền mặt `50–75%+`.

### B. 7 Quy Luật Nhận Biết Tăng Trưởng Bất Ngờ Sớm
- **Cấp thị trường:** **Follow-Through Day (O'Neil)** (ngày thứ 4–10 hồi phục từ đáy tăng `≥ +1.4%` với thanh khoản cao hơn phiên trước), **Zweig Breadth Thrust** (EMA10 tỷ lệ mã tăng bật từ `<40%` lên `≥ 61.5%`), **Capitulation Washout Reversal**, và **Đảo chiều dòng tiền Ngoại + Nén biến động**.
- **Cấp từng mã VN100:** **VCP (Mark Minervini)**, **TTM Volatility Squeeze** (Bollinger lồng trong Keltner), **Pocket Pivot (Morales-Kacher)**, **Wyckoff Spring**, **Mansfield Relative Strength 60D New High**, và **Tổ chức / Khối ngoại gom ròng kèm CMF dương**.

---

## 5. Kiểm Tra & Xem Trước Tại Máy Cá Nhân (Local Dry-Run)

```powershell
# Kiểm tra độ chính xác lịch sử 5 năm VN-Index
py cloud_runner.py --mode regime-backtest

# Chạy thử Báo Sáng (chỉ xuất HTML xem trước, KHÔNG gửi mail)
py cloud_runner.py --mode morning --dry-run --force

# Chạy thử Báo cáo Kết Phiên EOD
py cloud_runner.py --mode eod --dry-run --force

# Chạy thử Radar Khẩn trong phiên
py cloud_runner.py --mode intraday --dry-run --force
```
File xem trước được lưu tại `data/previews/` (`morning_digest.html`, `eod_report.html`, `urgent_alert.html`) hoặc xem trực tiếp trên trình duyệt tại `http://127.0.0.1:8085/api/email/preview?mode=morning` khi bật `server.py`.
