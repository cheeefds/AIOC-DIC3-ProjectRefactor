"""Vercel Serverless endpoint: GET /api/health"""
from http.server import BaseHTTPRequestHandler

from api._utils import send_json
from src.web.service import get_health_status


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            send_json(self, 200, get_health_status())
        except Exception as exc:
            send_json(self, 500, {"ok": False, "error": str(exc)})
