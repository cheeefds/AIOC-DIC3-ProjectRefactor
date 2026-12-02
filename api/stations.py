"""Vercel Serverless endpoint: GET /api/stations"""
from http.server import BaseHTTPRequestHandler

from api._utils import send_json
from src.web.service import get_stations_catalog


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            send_json(self, 200, get_stations_catalog())
        except Exception as exc:
            send_json(self, 500, {"error": str(exc)})
