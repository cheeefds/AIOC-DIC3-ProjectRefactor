"""Unit tests for Google AI Studio GeminiClient and .env loading."""
import os
import tempfile
import unittest

from src.agent.gemini_client import GeminiClient, RateLimiter, load_dotenv, parse_retry_delay


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class TestRateLimiter(unittest.TestCase):

    def test_rpm_blocks_until_window_frees(self):
        clock = FakeClock()
        limiter = RateLimiter(rpm=15, tpm=0, time_fn=clock.time, sleep_fn=clock.sleep)
        for _ in range(15):
            limiter.acquire(100)
        self.assertEqual(clock.sleeps, [])
        limiter.acquire(100)  # 16th request must wait for the first to expire
        self.assertEqual(len(clock.sleeps), 1)
        self.assertGreaterEqual(clock.now, 60.0)

    def test_tpm_blocks_and_uses_actual_usage(self):
        clock = FakeClock()
        limiter = RateLimiter(rpm=0, tpm=1000, time_fn=clock.time, sleep_fn=clock.sleep)
        entry = limiter.acquire(900)
        limiter.record_usage(entry, 300)  # real usage lower than estimate
        limiter.acquire(600)              # 300 + 600 <= 1000, no wait
        self.assertEqual(clock.sleeps, [])
        limiter.acquire(500)              # 900 + 500 > 1000, must wait
        self.assertEqual(len(clock.sleeps), 1)

    def test_disabled_limits_never_wait(self):
        clock = FakeClock()
        limiter = RateLimiter(rpm=0, tpm=0, time_fn=clock.time, sleep_fn=clock.sleep)
        for _ in range(100):
            limiter.acquire(10_000)
        self.assertEqual(clock.sleeps, [])

    def test_parse_retry_delay(self):
        body = '{"error": {"code": 429, "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "23s"}]}}'
        self.assertEqual(parse_retry_delay(body), 23.0)
        self.assertIsNone(parse_retry_delay('{"error": {"code": 429}}'))


class TestGeminiClient(unittest.TestCase):

    def test_load_dotenv_custom(self):
        with tempfile.NamedTemporaryFile("w+", delete=False, encoding="utf-8") as tmp:
            tmp.write("# Test comment\n")
            tmp.write("TEST_ENV_KEY_AQI=my_secret_token_123\n")
            tmp.write("TEST_MODEL_NAME=gemini-2.5-flash-lite\n")
            tmp_path = tmp.name

        try:
            load_dotenv(tmp_path)
            self.assertEqual(os.environ.get("TEST_ENV_KEY_AQI"), "my_secret_token_123")
            self.assertEqual(os.environ.get("TEST_MODEL_NAME"), "gemini-2.5-flash-lite")
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_gemini_client_availability(self):
        # Without key
        client_empty = GeminiClient(api_key="")
        self.assertFalse(client_empty.is_available())
        self.assertIsNone(client_empty.generate("Test prompt"))

        # With mock AI Studio key
        client_mock = GeminiClient(api_key="AIzaSyDummyKeyForTestingOnly", model="gemini-2.5-flash-lite")
        self.assertTrue(client_mock.is_available())
        self.assertEqual(client_mock.model, "gemini-2.5-flash-lite")
        self.assertEqual(
            client_mock._build_endpoint(),
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite:generateContent",
        )
        self.assertEqual(client_mock._build_headers()["x-goog-api-key"], "AIzaSyDummyKeyForTestingOnly")

        # With mock AQ. Google AI Studio key (sent via x-goog-api-key header, not query param)
        client_aq = GeminiClient(api_key="AQ.DummyKeyForTesting", model="gemini-2.5-flash-lite")
        self.assertTrue(client_aq.is_available())
        self.assertEqual(
            client_aq._build_endpoint(),
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite:generateContent",
        )
        self.assertEqual(client_aq._build_headers()["x-goog-api-key"], "AQ.DummyKeyForTesting")

    def test_long_retry_delay_falls_back_without_sleeping(self):
        import io
        import urllib.error
        from unittest import mock

        body = b'{"error": {"code": 429, "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "71992s"}]}}'
        err = urllib.error.HTTPError("url", 429, "Too Many Requests", {}, io.BytesIO(body))
        limiter = RateLimiter(rpm=0, tpm=0)
        client = GeminiClient(api_key="AIzaDummyKeyForTesting", rate_limiter=limiter)
        with mock.patch("urllib.request.urlopen", side_effect=err) as urlopen,              mock.patch("src.agent.gemini_client.time.sleep") as sleep:
            self.assertIsNone(client.generate("hi"))
        self.assertEqual(urlopen.call_count, 1)
        sleep.assert_not_called()

if __name__ == "__main__":
    unittest.main()


class TestExtractResponseText(unittest.TestCase):
    def test_joins_all_text_parts(self):
        from src.agent.gemini_client import extract_response_text
        resp = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "前半段，"}, {"text": "後半段。"}]}}]}
        self.assertEqual(extract_response_text(resp), "前半段，後半段。")

    def test_skips_thought_parts(self):
        from src.agent.gemini_client import extract_response_text
        resp = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "思考", "thought": True}, {"text": "答案"}]}}]}
        self.assertEqual(extract_response_text(resp), "答案")

    def test_rejects_unfinished_answer(self):
        from src.agent.gemini_client import extract_response_text
        resp = {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "被截斷的回答"}]}}]}
        self.assertIsNone(extract_response_text(resp))

    def test_no_candidates(self):
        from src.agent.gemini_client import extract_response_text
        self.assertIsNone(extract_response_text({}))
