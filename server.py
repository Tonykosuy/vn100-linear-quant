"""
Backend HTTP Server for VN100 Linear Quant & Grouped Quartile Analyzer.
Serves static frontend assets and live REST APIs on port 8085.
"""

from __future__ import annotations

import json
import mimetypes
import os
import traceback
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import quant_engine

PORT = int(os.environ.get("VN100_PORT", "8085"))
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


class QuantRequestHandler(BaseHTTPRequestHandler):
    server_version = "VN100QuantServer/1.0"

    def log_message(self, format: str, *args) -> None:
        # Concise request logging
        print(f"[{self.log_date_time_string()}] {self.address_string()} - {format % args}")

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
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
            self._send_json({"ok": True, "service": "VN100 Linear Quant Analyzer"})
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
                    self._send_json(
                        {"ok": False, "error": f"Không tìm thấy mã {symbol} trong VN100"},
                        status=404,
                    )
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
                )
                self._send_json({"ok": True, **result})
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            except Exception as exc:
                traceback.print_exc()
                self._send_json({"ok": False, "error": str(exc)}, status=502)
            return

        self._serve_static(path)


def run_server() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), QuantRequestHandler)
    print(f"VN100 Linear Quant & Grouped Quartile Server running at http://127.0.0.1:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server()
