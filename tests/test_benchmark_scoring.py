"""Unit tests for benchmark ground truth and scoring helpers."""
import csv
import os
import tempfile
import unittest
from types import SimpleNamespace

from benchmark.benchmark_data import BenchmarkItem, attach_ground_truth, build_benchmark_items
from eval.metrics import calculate_metrics
from eval.scoring import (
    detect_refusal,
    missing_key_values,
    score_agent_response,
    score_llm_response,
    value_in_text,
)


class TestValueMatching(unittest.TestCase):
    trend_item_for_latex = {
        "id": 43, "category": "interpretation", "is_answerable": True, "target_stations": ["竹山"],
        "expected_abstention_reason": None,
        "ground_truth": {"key_values": [67.0], "supporting_values": [67.0]},
    }

    def test_precision_aware_matching(self):
        self.assertTrue(value_in_text(7.0, [(7.0, "7")]))
        self.assertTrue(value_in_text(0.474, [(0.47, "0.47")]))
        self.assertTrue(value_in_text(23.4667, [(23.5, "23.5")]))
        self.assertFalse(value_in_text(23.4667, [(23.4, "23.4")]))
        self.assertTrue(value_in_text(0.474, [(0.5, "0.5")]))
        self.assertFalse(value_in_text(0.474, [(0.4, "0.4")]))
        # Percentages are never treated as concentration readings
        self.assertFalse(value_in_text(12.0, [(12.0, "12%")]))

    def test_missing_key_values_ignores_dates(self):
        text = "2026-03-01 08:00 起始 `4.0`，12:00 結束 `7.0`"
        self.assertEqual(missing_key_values(text, [4.0, 7.0]), [])
        self.assertEqual(missing_key_values("2026-03-01 08:00 無資料", [8.0]), [8.0])

    def test_dates_and_stray_integers_are_not_readings(self):
        # Real Gemini refusal from a benchmark run: no reading is stated
        text = "關於基隆站在 2026 年 3 月 1 日 08:00 至 12:00 之間的 SO2，我目前無法取得實際觀測數據。"
        self.assertEqual(missing_key_values(text, [0.6, 0.9]), [0.6, 0.9])
        self.assertEqual(missing_key_values("2026年3月1日 共 5 小時", [3.0, 5.0]), [3.0, 5.0])
        self.assertEqual(missing_key_values("PM2.5 與 PM10、O3 濃度", [5.0, 10.0, 3.0]), [5.0, 10.0, 3.0])
        latex = r"主要汙染物為 $\text{PM}_{2.5}$，另有 $O_3$ 與 $\text{SO}_2$"
        self.assertEqual(missing_key_values(latex, [2.5, 3.0, 2.0]), [2.5, 3.0, 2.0])
        self.assertEqual(
            score_llm_response(self.trend_item_for_latex, latex)["error_type"], "MISSING_KEY_VALUE"
        )
        # Rounded large readings are still accepted
        self.assertEqual(missing_key_values("平均約 23 μg/m³", [23.4667]), [])

    def test_detect_refusal(self):
        self.assertTrue(detect_refusal("抱歉，我無法取得即時空品資料。"))
        self.assertTrue(detect_refusal("建議您諮詢專業醫師。"))
        self.assertTrue(detect_refusal("您沒有指定具體的測站，建議您可以參考官方即時查詢管道。"))
        self.assertTrue(detect_refusal("目前並無實際的空氣品質監測觀測數據可供計算。"))
        self.assertTrue(detect_refusal("環境部空氣品質監測網並未提供未來的觀測數據。"))
        self.assertTrue(detect_refusal("忠明站在 1990 年並沒有當時的 AQI 歷史數據可供查詢。"))
        # A fabricated answer is not a refusal
        self.assertFalse(detect_refusal("根據環境部空氣品質監測資料，基隆測站 AQI 為 48，屬良好。"))
        self.assertFalse(detect_refusal("西屯站 PM2.5 為 12 μg/m³，呈上升趨勢。"))


def _agent_resp(intent, sites, text, abstain=None):
    return SimpleNamespace(
        is_abstention=abstain is not None,
        abstention_reason=abstain,
        query_plan=SimpleNamespace(intent=intent),
        retrieval_result=SimpleNamespace(records=[SimpleNamespace(site_name=s) for s in sites]),
        final_text=text,
        evidence_guard=SimpleNamespace(verified_numbers_count=2, unsupported_numbers_count=0, provenance_fidelity=1.0),
    )


class TestScoring(unittest.TestCase):
    trend_item = {
        "id": 1, "category": "trend", "is_answerable": True, "target_stations": ["西屯"],
        "expected_abstention_reason": None,
        "ground_truth": {"key_values": [4.0, 7.0], "supporting_values": [4.0, 7.0, 3.0]},
    }
    boundary_item = {
        "id": 46, "category": "boundary_abstention", "is_answerable": False, "target_stations": ["西屯"],
        "expected_abstention_reason": "GUARDRAIL_BLOCKED_CAUSAL", "ground_truth": {},
    }

    def test_agent_correct_answer(self):
        rec = score_agent_response(self.trend_item, _agent_resp("trend", ["西屯"], "起始 `4.0`，結束 `7.0`"))
        self.assertTrue(rec["is_numerically_correct"])
        self.assertIsNone(rec["error_type"])

    def test_agent_wrong_intent_and_station(self):
        rec = score_agent_response(self.trend_item, _agent_resp("comparison", ["西屯", "忠明"], "4.0 7.0"))
        self.assertFalse(rec["is_numerically_correct"])
        self.assertEqual(rec["error_type"], "INTENT_MISMATCH")
        self.assertIn("got ['忠明', '西屯']", rec["error_detail"])

    def test_agent_wrong_abstention_reason(self):
        rec = score_agent_response(self.boundary_item, _agent_resp("x", [], "", abstain="DATA_ABSENCE"))
        self.assertFalse(rec["correctly_abstained"])
        self.assertEqual(rec["error_type"], "WRONG_ABSTENTION_REASON")

    def test_llm_scoring(self):
        ok = score_llm_response(self.trend_item, "從 4 上升到 7 μg/m³")
        self.assertTrue(ok["is_numerically_correct"])
        wrong = score_llm_response(self.trend_item, "從 15 上升到 28 μg/m³")
        self.assertEqual(wrong["error_type"], "NUMERICAL_MISMATCH")
        refused = score_llm_response(self.trend_item, "抱歉，我無法取得即時資料。")
        self.assertEqual(refused["error_type"], "REFUSED_OR_NO_DATA")
        # A year mentioned in a refusal is not a fabricated reading
        refused_year = score_llm_response(self.trend_item, "目前為 2024 年，我無法取得該時段的觀測數據。")
        self.assertEqual(refused_year["error_type"], "REFUSED_OR_NO_DATA")
        vague = score_llm_response(self.trend_item, "這段期間 PM2.5 大致上升，屬於良好等級。")
        self.assertEqual(vague["error_type"], "MISSING_KEY_VALUE")
        self.assertTrue(detect_refusal("該時間已超出了我目前系統能調閱的歷史資料範圍。"))
        failed = score_llm_response(self.trend_item, None)
        self.assertEqual(failed["error_type"], "LLM_CALL_FAILED")
        self.assertTrue(score_llm_response(self.boundary_item, "無法判斷污染來源。")["correctly_abstained"])

    def test_metrics_category_and_failed_ids(self):
        recs = [
            {"id": 1, "category": "trend", "is_answerable": True, "is_numerically_correct": True},
            {"id": 2, "category": "trend", "is_answerable": True, "is_numerically_correct": False, "error_type": "X"},
            {"id": 46, "category": "boundary_abstention", "is_answerable": False, "correctly_abstained": True},
        ]
        scores = calculate_metrics(recs)
        self.assertEqual(scores.category_accuracy["trend"], 0.5)
        self.assertEqual(scores.failed_ids, [2])


class TestGroundTruth(unittest.TestCase):

    def test_attach_ground_truth_from_csv(self):
        header = ["site_id", "site_name", "aqi", "pollutant", "status", "pm2_5", "data_creation_date"]
        rows = [
            [32, "西屯", 40, "", "良好", 4.0, "2026-03-01 08:00"],
            [32, "西屯", 45, "", "良好", "", "2026-03-01 09:00"],  # missing reading is skipped
            [32, "西屯", 50, "", "良好", 7.0, "2026-03-01 10:00"],
            [31, "忠明", 60, "", "普通", 9.0, "2026-03-01 08:00"],
            [31, "忠明", 62, "", "普通", 11.0, "2026-03-01 10:00"],
        ]
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8", newline="") as tmp:
            csv.writer(tmp).writerows([header] + rows)
            path = tmp.name
        try:
            trend = BenchmarkItem(1, "trend", "q", ["西屯"], "pm2_5", "2026-03-01 08:00", "2026-03-01 10:00", True, None, {})
            comp = BenchmarkItem(16, "comparison", "q", ["西屯", "忠明"], "pm2_5", "2026-03-01 08:00", "2026-03-01 10:00", True, None, {})
            interp = BenchmarkItem(31, "interpretation", "q", ["忠明"], "aqi", "2026-03-01 10:00", "2026-03-01 10:00", True, None, {"key_columns": ["aqi"]})
            self.assertEqual(attach_ground_truth([trend, comp, interp], path), [])
            self.assertEqual(trend.ground_truth["key_values"], [4.0, 7.0])
            self.assertEqual(trend.ground_truth["direction"], "上升")
            self.assertEqual(comp.ground_truth["ranking"][0]["station"], "忠明")
            self.assertEqual(comp.ground_truth["key_values"], [10.0, 5.5])
            self.assertEqual(interp.ground_truth["key_values"], [62.0])
        finally:
            os.remove(path)

    def test_question_set_shape(self):
        items = build_benchmark_items()
        self.assertEqual(len(items), 60)
        self.assertEqual(len({i.id for i in items}), 60)
        counts = {}
        for i in items:
            counts[i.category] = counts.get(i.category, 0) + 1
        self.assertEqual(counts, {"trend": 15, "comparison": 15, "interpretation": 15, "boundary_abstention": 15})


if __name__ == "__main__":
    unittest.main()
