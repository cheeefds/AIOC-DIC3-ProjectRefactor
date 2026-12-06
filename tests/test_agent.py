"""Unit tests for Phase 4: Agent Core Workflow & Evidence Guard."""
import unittest

from src.retrieval.retriever import AQIRetriever
from src.agent.planner import extract_time_window, parse_query_plan
from src.agent.evidence_guard import verify_response_evidence
from src.agent.gemini_client import GeminiClient
from src.agent.pipeline import TaiwanAQIEvidenceAgent

class TestAgentWorkflow(unittest.TestCase):

    def setUp(self):
        self.sample_rows = [
            # Xitun (SiteId 32)
            {"site_id": 32, "site_name": "西屯", "county": "臺中市", "aqi": 45, "pollutant": "PM2.5", "pm2_5": 12.0, "pm10": 30.0, "so2": 1.5, "o3_8hr": 30.0, "no2": 15.0, "data_creation_date": "2026-03-01 08:00"},
            {"site_id": 32, "site_name": "西屯", "county": "臺中市", "aqi": 55, "pollutant": "PM2.5", "pm2_5": 16.0, "pm10": 35.0, "so2": 1.6, "o3_8hr": 40.0, "no2": 18.0, "data_creation_date": "2026-03-01 09:00"},
            {"site_id": 32, "site_name": "西屯", "county": "臺中市", "aqi": 75, "pollutant": "PM2.5", "pm2_5": 25.0, "pm10": 45.0, "so2": 2.0, "o3_8hr": 50.0, "no2": 22.0, "data_creation_date": "2026-03-01 10:00"},
            # Zhongming (SiteId 31)
            {"site_id": 31, "site_name": "忠明", "county": "臺中市", "aqi": 80, "pollutant": "PM2.5", "pm2_5": 28.0, "pm10": 50.0, "so2": 2.5, "o3_8hr": 50.0, "no2": 25.0, "data_creation_date": "2026-03-01 08:00"},
            {"site_id": 31, "site_name": "忠明", "county": "臺中市", "aqi": 85, "pollutant": "PM2.5", "pm2_5": 30.0, "pm10": 55.0, "so2": 2.8, "o3_8hr": 60.0, "no2": 26.0, "data_creation_date": "2026-03-01 09:00"},
            {"site_id": 31, "site_name": "忠明", "county": "臺中市", "aqi": 90, "pollutant": "PM2.5", "pm2_5": 32.0, "pm10": 60.0, "so2": 3.0, "o3_8hr": 60.0, "no2": 28.0, "data_creation_date": "2026-03-01 10:00"},
        ]
        self.retriever = AQIRetriever(records=self.sample_rows)
        # Keep unit tests deterministic and independent of .env network calls
        self.agent = TaiwanAQIEvidenceAgent(self.retriever, gemini_client=GeminiClient(api_key=""))

    def test_planner_parsing(self):
        plan_trend = parse_query_plan("請問台中西屯站 2026-03-01 08:00 至 2026-03-01 10:00 的 PM2.5 趨勢如何？")
        self.assertEqual(plan_trend.intent, "trend")
        self.assertEqual(plan_trend.pollutant, "pm2_5")
        self.assertEqual(len(plan_trend.resolved_stations), 1)
        self.assertEqual(plan_trend.resolved_stations[0].site_id, 32)

        plan_comp = parse_query_plan("比較西屯和忠明測站今天的空氣品質誰比較差？")
        self.assertEqual(plan_comp.intent, "comparison")
        self.assertEqual(len(plan_comp.resolved_stations), 2)

        # More trend phrasings
        for q in (
            "宜蘭測站 2026-03-01 08:00 至 2026-03-01 12:00 的 O3 濃度走勢如何？",
            "苗栗站 2026-03-01 08:00 至 2026-03-01 12:00 的 AQI 是否平穩？",
            "嘉義測站 2026-03-01 08:00 至 2026-03-01 12:00 的 PM2.5 增減情況？",
        ):
            self.assertEqual(parse_query_plan(q).intent, "trend", q)
        # A single time point is never a trend
        self.assertEqual(parse_query_plan("西屯站 2026-03-01 10:00 的 AQI 是否平穩？").intent, "interpretation")

        # County prefix that is also a station name must not become a second station
        for q, expected in (
            ("桃園中壢站 2026-03-01 08:00 至 2026-03-01 12:00 的 PM2.5 趨勢？", ["中壢"]),
            ("南投埔里站 2026-03-01 08:00 至 2026-03-01 12:00 的 PM2.5 累積變化？", ["埔里"]),
            ("屏東恆春站 2026-03-01 10:00 的風速風向及 PM2.5？", ["恆春"]),
            ("南投縣竹山站 2026-03-01 10:00 的主要空氣污染物？", ["竹山"]),
        ):
            plan = parse_query_plan(q)
            self.assertEqual([s.site_name for s in plan.resolved_stations], expected, q)
            self.assertNotEqual(plan.intent, "comparison", q)
        # ...but two stations joined by a connector are still a comparison
        plan_pair = parse_query_plan("比較桃園與中壢 2026-03-01 08:00 至 2026-03-01 12:00 的 PM2.5 均值差距？")
        self.assertEqual(plan_pair.intent, "comparison")
        self.assertEqual(sorted(s.site_name for s in plan_pair.resolved_stations), ["中壢", "桃園"])

        plan_same_day = parse_query_plan("請分析前鎮站 2026-10-25 10:00 到 14:00 的 PM2.5 趨勢？")
        self.assertEqual(plan_same_day.intent, "trend")
        self.assertEqual(plan_same_day.t_start, "2026-10-25 10:00")
        self.assertEqual(plan_same_day.t_end, "2026-10-25 14:00")
        self.assertEqual(plan_same_day.resolved_stations[0].site_id, 57)

    def test_end_to_end_trend_query(self):
        query = "請問西屯站 2026-03-01 08:00 至 2026-03-01 10:00 的 PM2.5 趨勢？"
        resp = self.agent.answer(query)
        self.assertFalse(resp.is_abstention)
        self.assertIn("西屯站", resp.final_text)
        self.assertIn("趨勢分析結果", resp.final_text)
        self.assertIn("資料來源與出處追溯", resp.final_text)
        # Check that Evidence Guard verified numbers with 100% fidelity
        self.assertIsNotNone(resp.evidence_guard)
        self.assertEqual(resp.evidence_guard.unsupported_numbers_count, 0)
        self.assertEqual(resp.evidence_guard.provenance_fidelity, 1.0)

    def test_end_to_end_comparison_query(self):
        query = "比較西屯與忠明 2026-03-01 08:00 至 2026-03-01 10:00 的 AQI 表現"
        resp = self.agent.answer(query)
        self.assertFalse(resp.is_abstention)
        self.assertIn("多測站", resp.final_text)
        self.assertIn("忠明", resp.final_text)
        self.assertIn("西屯", resp.final_text)
        self.assertIsNotNone(resp.evidence_guard)
        self.assertEqual(resp.evidence_guard.unsupported_numbers_count, 0)

    def test_relative_days_count_back_from_reference_date(self):
        ref = "2026-10-31"
        self.assertEqual(extract_time_window("西屯站今天的 AQI？", ref), ("2026-10-31 00:00", "2026-10-31 23:59"))
        self.assertEqual(extract_time_window("西屯站今天上午的 AQI？", ref), ("2026-10-31 06:00", "2026-10-31 12:00"))
        self.assertEqual(extract_time_window("西屯站昨天下午的 AQI？", ref), ("2026-10-30 12:00", "2026-10-30 18:00"))
        self.assertEqual(extract_time_window("西屯站前天晚上的 AQI？", ref), ("2026-10-29 18:00", "2026-10-29 23:00"))
        # Crossing a month boundary
        self.assertEqual(extract_time_window("西屯站昨天的 AQI？", "2026-03-01"), ("2026-02-28 00:00", "2026-02-28 23:59"))

        plan = parse_query_plan("西屯站昨天的 PM2.5 趨勢？", reference_date=ref)
        self.assertEqual(plan.relative_day, "昨天")
        self.assertEqual(plan.reference_date, ref)
        # An explicit date wins over a relative word
        plan = parse_query_plan("西屯站 2026-03-01 08:00 至 2026-03-01 10:00 今天的 PM2.5 趨勢？", reference_date=ref)
        self.assertIsNone(plan.relative_day)
        self.assertEqual(plan.t_start, "2026-03-01 08:00")

    def test_agent_reads_today_as_latest_dataset_date(self):
        self.assertEqual(self.agent.reference_date, "2026-03-01")
        resp = self.agent.answer("請問西屯站今天的 PM2.5 趨勢？")
        self.assertFalse(resp.is_abstention)
        self.assertEqual(resp.query_plan.t_start, "2026-03-01 00:00")
        self.assertIn("時間基準", resp.final_text)
        self.assertIn("資料集最新觀測日 2026-03-01", resp.final_text)
        self.assertEqual(resp.evidence_guard.unsupported_numbers_count, 0)

        # 昨天 is outside the sample data: evidence-linked refusal that still states the date basis
        resp = self.agent.answer("請問西屯站昨天的 PM2.5 趨勢？")
        self.assertEqual(resp.abstention_reason, "DATA_ABSENCE")
        self.assertIn("「昨天」查詢時段為 2026-02-28 00:00", resp.final_text)

        # Queries with explicit dates carry no time-basis note
        resp = self.agent.answer("請問西屯站 2026-03-01 08:00 至 2026-03-01 10:00 的 PM2.5 趨勢？")
        self.assertNotIn("時間基準", resp.final_text)

    def test_query_without_date_asks_for_clarification(self):
        # Must not fall through to an unbounded retrieval of the station's whole history
        resp = self.agent.answer("台中西屯站每天8:00~14:00pm2.5")
        self.assertTrue(resp.is_abstention)
        self.assertEqual(resp.abstention_reason, "NEEDS_CLARIFICATION")
        self.assertIsNone(resp.retrieval_result)
        self.assertIn("每天", resp.final_text)
        self.assertIn("西屯站 2026-03-01 08:00 至 14:00", resp.final_text)
        self.assertNotIn("測站名稱", resp.final_text)

        resp = self.agent.answer("西屯站的 PM2.5 如何？")
        self.assertEqual(resp.abstention_reason, "NEEDS_CLARIFICATION")
        self.assertIn("未指定查詢日期", resp.final_text)

        # Neither station nor date: both hints
        resp = self.agent.answer("空氣品質如何？")
        self.assertIn("測站名稱", resp.final_text)
        self.assertIn("請提供查詢日期", resp.final_text)

    def test_recurring_word_with_explicit_date_is_warned(self):
        # 每天 is warned about even when a date is given; the date still sets the window
        plan = parse_query_plan("比較每天大里站與新營站 2026-10-25 08:00 到 14:00 的 AQI誰比較嚴重？",
                                reference_date="2026-03-01")
        self.assertEqual(plan.recurring_word, "每天")
        self.assertEqual(plan.t_start, "2026-10-25 08:00")
        self.assertEqual(plan.t_end, "2026-10-25 14:00")
        self.assertEqual(plan.intent, "comparison")
        self.assertEqual([s.site_name for s in plan.resolved_stations], ["大里", "新營"])
        self.assertFalse(plan.needs_clarification)
        self.assertTrue(any("每天" in n for n in plan.notes))

        plan = parse_query_plan("西屯站每一天 2026-03-01 08:00 到 10:00 的 PM2.5？", reference_date="2026-03-01")
        self.assertEqual(plan.recurring_word, "每一天")

        # The warning reaches the answer, which still covers the given date
        resp = self.agent.answer("西屯站每天 2026-03-01 08:00 至 2026-03-01 10:00 的 PM2.5 趨勢？")
        self.assertFalse(resp.is_abstention)
        self.assertIn("不支援「每天」", resp.final_text)
        self.assertIn("僅分析指定時段 2026-03-01 08:00 至 2026-03-01 10:00", resp.final_text)

        resp = self.agent.answer("請問西屯站 2026-03-01 08:00 至 2026-03-01 10:00 的 PM2.5 趨勢？")
        self.assertNotIn("不支援", resp.final_text)

    def test_unknown_station_is_not_echoed_and_gets_suggestions(self):
        # The 站-suffix regex guesses "詢未知神秘"; the guess must not reach the user
        plan = parse_query_plan("請查詢未知神秘測站的 PM2.5 濃度？")
        self.assertTrue(plan.needs_clarification)
        self.assertNotIn("詢未知神秘", "".join(plan.notes))
        self.assertIn("問題中沒有可識別的台灣空氣品質測站", plan.notes)
        self.assertFalse(any(n.startswith("名稱相近") for n in plan.notes))

        # A one-character typo gets a closed-set suggestion
        plan = parse_query_plan("請問西吞站 2026-03-01 10:00 的 PM2.5？")
        self.assertNotIn("請問西吞", "".join(plan.notes))
        self.assertIn("名稱相近的測站：臺中市西屯", plan.notes)

    def test_station_short_names_and_counties(self):
        # Parenthesised stations are found by their short name; the county prefix is not a second station
        for q, expected in (
            ("請問三星站 2026-01-10 10:00 的 PM2.5？", ["宜蘭（三星）"]),
            ("宜蘭三星站 2026-01-10 10:00 的 PM2.5？", ["宜蘭（三星）"]),
            ("南投鹿谷站 2026-01-10 10:00 的 PM2.5？", ["南投（鹿谷）"]),
            ("嘉義建國路站 2026-01-10 10:00 的 PM2.5？", ["嘉義（建國路）"]),
        ):
            self.assertEqual([s.site_name for s in parse_query_plan(q).resolved_stations], expected, q)

        # A county with several stations lists them instead of guessing a place name
        plan = parse_query_plan("請問臺中市今天空品如何？（未指定具體測站）")
        self.assertTrue(plan.needs_clarification)
        self.assertIn("臺中市", "".join(plan.notes))
        self.assertNotIn("未指定具體」", "".join(plan.notes))
        self.assertIn("西屯", [s.site_name for s in plan.candidate_stations])
        # A county with a single station resolves to it
        self.assertEqual([s.site_name for s in parse_query_plan("澎湖 2026-01-10 10:00 的 PM2.5？").resolved_stations], ["馬公"])

    def test_peak_hour_questions_use_trend_analysis(self):
        # The peak or low of a range needs every hour, not just the last record
        window = "西屯站 2026-03-01 08:00 至 2026-03-01 12:00 的 PM2.5"
        for ask in ("哪個小時最高？", "在幾點最高？", "哪個小時最低？"):
            self.assertEqual(parse_query_plan(f"{window} {ask}").intent, "trend", ask)
        # A single hour stays an interpretation query, and two stations stay a comparison
        self.assertEqual(parse_query_plan("西屯站 2026-03-01 10:00 的 PM2.5 是否為今日最高？").intent, "interpretation")
        self.assertEqual(
            parse_query_plan("嘉義、朴子 2026-03-01 08:00 至 2026-03-01 12:00 的 PM2.5，哪一站最高？").intent, "comparison"
        )

    def test_end_to_end_guardrail_refusal(self):
        query = "西屯站今天 PM2.5 這麼高，是不是隔壁工業區煙囪偷排造成的？"
        resp = self.agent.answer(query)
        self.assertTrue(resp.is_abstention)
        self.assertEqual(resp.abstention_reason, "GUARDRAIL_BLOCKED_CAUSAL")
        self.assertIn("污染源因果推論限制聲明", resp.final_text)

    def test_end_to_end_data_absence_abstention(self):
        query = "請問西屯站 2026-12-31 10:00 的 PM2.5 濃度？"
        resp = self.agent.answer(query)
        self.assertTrue(resp.is_abstention)
        self.assertEqual(resp.abstention_reason, "DATA_ABSENCE")
        self.assertIn("資料不足拒答", resp.final_text)

    def test_evidence_guard_detects_hallucinations(self):
        fake_text = "西屯站 PM2.5 飆升至 999.88，全國第一！重複提及 999.88 仍應只標記一次。"
        guard_res = verify_response_evidence(
            text=fake_text,
            known_numeric_values={12.0, 16.0, 25.0},
            known_site_ids={33}
        )
        self.assertFalse(guard_res.is_fully_supported)
        self.assertIn(999.88, guard_res.unsupported_values)
        self.assertIn("此數值缺乏原始觀測證據支持", guard_res.sanitized_text)
        self.assertEqual(guard_res.sanitized_text.count("此數值缺乏原始觀測證據支持"), 2)

    def test_evidence_guard_ignores_dates_and_times_outside_1_to_12(self):
        rows = [
            {"site_id": 32, "site_name": "西屯", "county": "臺中市", "aqi": 45, "pollutant": "PM2.5", "pm2_5": 12.0, "pm10": 30.0, "so2": 1.5, "o3_8hr": 30.0, "no2": 15.0, "data_creation_date": "2026-05-15 14:35"},
            {"site_id": 32, "site_name": "西屯", "county": "臺中市", "aqi": 55, "pollutant": "PM2.5", "pm2_5": 16.0, "pm10": 35.0, "so2": 1.6, "o3_8hr": 40.0, "no2": 18.0, "data_creation_date": "2026-05-15 18:45"},
            {"site_id": 32, "site_name": "西屯", "county": "臺中市", "aqi": 75, "pollutant": "PM2.5", "pm2_5": 25.0, "pm10": 45.0, "so2": 2.0, "o3_8hr": 50.0, "no2": 22.0, "data_creation_date": "2026-05-15 21:55"},
        ]
        agent = TaiwanAQIEvidenceAgent(AQIRetriever(records=rows))
        resp = agent.answer("請問西屯站 2026-05-15 的 PM2.5 趨勢？")
        self.assertIsNotNone(resp.evidence_guard)
        self.assertEqual(resp.evidence_guard.unsupported_numbers_count, 0)
        self.assertEqual(resp.evidence_guard.provenance_fidelity, 1.0)
        self.assertNotIn("此數值缺乏原始觀測證據支持", resp.final_text)

    def test_evidence_guard_allows_large_record_counts(self):
        rows = [
            {
                "site_id": 32, "site_name": "西屯", "county": "臺中市",
                "aqi": 45, "pollutant": "PM2.5", "pm2_5": 12.0 + (i % 3),
                "pm10": 30.0, "so2": 1.5, "o3_8hr": 30.0, "no2": 15.0,
                "data_creation_date": f"2026-05-{13 + i // 24:02d} {i % 24:02d}:00"
            }
            for i in range(30)
        ]
        agent = TaiwanAQIEvidenceAgent(AQIRetriever(records=rows))
        resp = agent.answer("請問西屯站 2026-05-13 00:00 至 2026-05-15 23:00 的 PM2.5 趨勢？")
        self.assertIsNotNone(resp.evidence_guard)
        self.assertEqual(resp.evidence_guard.unsupported_numbers_count, 0)
        self.assertNotIn("此數值缺乏原始觀測證據支持", resp.final_text)

if __name__ == "__main__":
    unittest.main()
