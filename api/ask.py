"""Vercel Serverless endpoint: POST /api/ask"""
from http.server import BaseHTTPRequestHandler

from api._utils import read_json_body, send_json
from src.web.service import run_agent_query


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            body = read_json_body(self)
            query = str(body.get("query", "")).strip()
            if not query:
                send_json(self, 400, {"error": "請輸入查詢問題。"})
                return
            result = run_agent_query(query)
            send_json(self, 200, result)
        except Exception as exc:
            send_json(self, 500, {"error": f"伺服器處理失敗：{exc}"})
