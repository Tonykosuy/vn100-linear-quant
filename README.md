# VN100 Linear Quant & Grouped Quartile Analyzer

Hệ thống phân tích định lượng cổ phiếu rổ **VN100** kết hợp hồi quy tuyến tính OLS (`y = a*x + b`) và phân vị dữ liệu ghép nhóm (Grouped Data Quartiles: Q1, Q2/Median, Q3, IQR) cùng bảng điều khiển web trực quan.

## Kiến trúc dự án

- `quant_engine.py` — Kết nối dữ liệu thị trường thực tế từ SSI iBoard & DNSE/Entrade, tính toán hồi quy tuyến tính OLS và phân vị ghép nhóm trên các khung thời gian (`1W`, `1M`, `3M`, `6M`, `1Y`).
- `server.py` — Backend HTTP server (mặc định port `8085`, tùy chỉnh qua biến môi trường `VN100_PORT`) phục vụ giao diện web và các API:
  - `GET /api/health`
  - `GET /api/vn100`
  - `GET /api/quote?symbol=FPT`
  - `GET /api/analyze?symbol=FPT&timeframe=1M&resolution=AUTO&num_groups=5&price_field=close`
- `static/` — Giao diện frontend (`index.html`, `styles.css`, `app.js`).
- `test_quant_engine.py` — Bộ unit test kiểm chứng độ chính xác toán học so với `numpy.polyfit` và kết nối API thực tế.

## Cách chạy

1. **Khởi động server & mở giao diện web:**
   ```bash
   python server.py
   ```
   Truy cập `http://127.0.0.1:8085`.

2. **Chạy kiểm thử (Tests):**
   ```bash
   python test_quant_engine.py
   ```
