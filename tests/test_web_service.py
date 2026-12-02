"""Unit tests for web service layer and API payload formatting."""
import unittest

from src.agent.gemini_client import GeminiClient
from src.agent.pipeline import TaiwanAQIEvidenceAgent
from src.retrieval.retriever import AQIRetriever
from src.web import service


class TestWebService(unittest.TestCase):

    def setUp(self):
        self._orig_agent = service._AGENT_INSTANCE
        self._orig_info = dict(service._DATA_SOURCE_INFO)
        retriever = AQIRetriever(records=service._build_fallback_records())
        service._AGENT_INSTANCE = TaiwanAQIEvidenceAgent(
            retriever, gemini_client=GeminiClient(api_key="")
        )
        service._DATA_SOURCE_INFO = {
            "mode": "sample_fixture",
            "source_name": "sample_fixture",
            "total_records": len(retriever._records),
            "min_timestamp": "2026-03-01 08:00",
            "max_timestamp": "2026-03-01 10:00",
            "stations_count": 88,
            "gemini_available": False,
            "gemini_model": "gemini-2.5-flash-lite",
        }

    def tearDown(self):
        service._AGENT_INSTANCE = self._orig_agent
        service._DATA_SOURCE_INFO = self._orig_info

    def test_health_and_stations(self):
        health = service.get_health_status()
        self.assertTrue(health["ok"])
        self.assertEqual(health["total_records"], 6)

        catalog = service.get_stations_catalog()
        self.assertGreater(catalog["count"], 50)
        self.assertTrue(any(s["site_name"] == "前鎮" for s in catalog["stations"]))

    def test_run_agent_query_trend(self):
        res = service.run_agent_query("請問西屯站 2026-03-01 08:00 至 2026-03-01 10:00 的 PM2.5 趨勢？")
        self.assertEqual(res["intent"], "trend")
        self.assertFalse(res["is_abstention"])
        self.assertEqual(res["total_records"], 3)
        self.assertEqual(res["evidence_guard"]["unsupported_numbers_count"], 0)
        self.assertIn("西屯", res["final_text"])

    def test_run_agent_query_empty(self):
        res = service.run_agent_query("   ")
        self.assertIn("error", res)


if __name__ == "__main__":
    unittest.main()
