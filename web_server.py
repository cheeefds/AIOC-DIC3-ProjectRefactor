"""Local development web server for Taiwan AQI Evidence Agent.
Serves static frontend from public/ and exposes /api/* endpoints matching Vercel serverless routes.
"""
import argparse
import mimetypes
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

PROJECT_ROOT = os.path.abspath(os.path.dirname(__file__))
PUBLIC_DIR = os.path.join(PROJECT_ROOT, "public")
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from api._utils import read_json_body, send_json
from src.web.service import get_health_status, get_stations_catalog, run_agent_query


class LocalWebHandler(BaseHTTPRequestHandler):
    """HTTP handler dispatching /api/* JSON routes and static assets under public/."""

    def do_GET(self) -> None:
        path = urlparse(self.path).path

        if path == "/api/health":
            send_json(self, 200, get_health_status())
            return

        if path == "/api/stations":
            send_json(self, 200, get_stations_catalog())
            return

        self._serve_static(path)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/ask":
            try:
                body = read_json_body(self)
                query = str(body.get("query", "")).strip()
                if not query:
                    send_json(self, 400, {"error": "請輸入查詢問題。"})
                    return
                send_json(self, 200, run_agent_query(query))
            except Exception as exc:
                send_json(self, 500, {"error": f"伺服器處理失敗：{exc}"})
            return

        send_json(self, 404, {"error": "Not found"})

    def _serve_static(self, req_path: str) -> None:
        rel_path = "index.html" if req_path in ("", "/") else req_path.lstrip("/")
        target_path = os.path.abspath(os.path.join(PUBLIC_DIR, rel_path))
        if not target_path.startswith(os.path.abspath(PUBLIC_DIR)) or not os.path.isfile(target_path):
            self.send_error(404, "File not found")
            return

        content_type, _ = mimetypes.guess_type(target_path)
        with open(target_path, "rb") as f:
            data = f.read()

        self.send_response(200)
        self.send_header("Content-Type", f"{content_type or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main() -> None:
    parser = argparse.ArgumentParser(description="Local test web server for Taiwan AQI Evidence Agent")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    args = parser.parse_args()

    print("正在預載入 AQI 觀測資料與代理人...")
    health = get_health_status()
    print(f"資料模式: {health['mode']} ({health['total_records']} 筆), Gemini 可用: {health['gemini_available']}")

    server = ThreadingHTTPServer((args.host, args.port), LocalWebHandler)
    print(f"本地測試網頁已啟動：http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n伺服器已停止。")
        server.server_close()


if __name__ == "__main__":
    main()
