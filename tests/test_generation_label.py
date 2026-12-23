"""Tests for the `generation` label: who wrote the final answer text."""
import unittest

from src.retrieval.retriever import AQIRetriever
from src.agent.gemini_client import GeminiClient
from src.agent.pipeline import TaiwanAQIEvidenceAgent

ROWS = [
    {"site_id": 32, "site_name": "西屯", "county": "臺中市", "aqi": 45, "pollutant": "PM2.5", "pm2_5": 12.0, "data_creation_date": "2026-03-01 08:00"},
    {"site_id": 32, "site_name": "西屯", "county": "臺中市", "aqi": 55, "pollutant": "PM2.5", "pm2_5": 16.0, "data_creation_date": "2026-03-01 09:00"},
    {"site_id": 32, "site_name": "西屯", "county": "臺中市", "aqi": 75, "pollutant": "PM2.5", "pm2_5": 25.0, "data_creation_date": "2026-03-01 10:00"},
]
TREND_Q = "請問台中西屯站 2026-03-01 08:00 至 2026-03-01 10:00 的 PM2.5 趨勢如何？"


class FakeGemini(GeminiClient):
    """Gemini stand-in that returns a fixed reply without any network call."""

    def __init__(self, reply):
        super().__init__(api_key="fake-key")
        self._reply = reply

    def is_available(self):
        return True

    def generate(self, prompt, system_instruction=None, **kwargs):
        return self._reply


class TestGenerationLabel(unittest.TestCase):
    def agent(self, client):
        return TaiwanAQIEvidenceAgent(AQIRetriever(records=ROWS), gemini_client=client)

    def test_gemini_rewrite_is_labelled_gemini(self):
        reply = "西屯站 PM2.5 從 12.0 上升到 25.0，整體呈現上升走勢，期間沒有缺漏的觀測。"
        resp = self.agent(FakeGemini(reply)).answer(TREND_Q)
        self.assertEqual(resp.generation, "gemini")
        self.assertIn("12.0", resp.final_text)

    def test_short_gemini_reply_falls_back_to_template(self):
        resp = self.agent(FakeGemini("太短")).answer(TREND_Q)
        self.assertEqual(resp.generation, "template_fallback")
        self.assertIn("趨勢分析結果", resp.final_text)

    def test_failed_gemini_call_falls_back_to_template(self):
        resp = self.agent(FakeGemini(None)).answer(TREND_Q)
        self.assertEqual(resp.generation, "template_fallback")

    def test_without_gemini_key_uses_template(self):
        resp = self.agent(GeminiClient(api_key="")).answer(TREND_Q)
        self.assertEqual(resp.generation, "template")

    def test_abstention_has_no_generation(self):
        resp = self.agent(FakeGemini("不應被呼叫的回覆內容，長度超過三十個字元以免被當作過短回覆。")).answer(
            "西屯站 PM2.5 很高，是不是隔壁工業區煙囪偷排造成的？"
        )
        self.assertTrue(resp.is_abstention)
        self.assertIsNone(resp.generation)


if __name__ == "__main__":
    unittest.main()
