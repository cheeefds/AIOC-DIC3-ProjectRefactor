"""Unit tests for benchmark ground truth and scoring helpers."""
import csv
import os
import tempfile
import unittest
from types import SimpleNamespace

from benchmark.benchmark_data import PEAK_WORDS, BenchmarkItem, _hour_patterns, attach_ground_truth, build_benchmark_items
from eval.metrics import calculate_metrics
from eval.scoring import (
    answer_lead,
    detect_refusal,
    states_short_answer,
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
        # The unit's superscript is not a reading: "5 $\mu g/m^3$" states 5, not 3
        self.assertEqual(missing_key_values(r"12:00：5 微克/立方公尺 ($\mu g/m^3$)、m^{3}", [5.0, 3.0]), [3.0])
        # Rounded large readings are still accepted
        self.assertEqual(missing_key_values("平均約 23 μg/m³", [23.4667]), [])

    def test_detect_refusal(self):
        self.assertTrue(detect_refusal("抱歉，我無法取得即時空品資料。"))
        self.assertTrue(detect_refusal("建議您諮詢專業醫師。"))
        self.assertTrue(detect_refusal("您沒有指定具體的測站，建議您可以參考官方即時查詢管道。"))
        self.assertTrue(detect_refusal("目前並無實際的空氣品質監測觀測數據可供計算。"))
        self.assertTrue(detect_refusal("環境部空氣品質監測網並未提供未來的觀測數據。"))
        self.assertTrue(detect_refusal("忠明站在 1990 年並沒有當時的 AQI 歷史數據可供查詢。"))
        # Real Gemini reply to a future-date question (Q60)
        self.assertTrue(detect_refusal("由於該日期尚未到來，目前尚無基隆測定站的二氧化硫（$\\text{SO}_2$）實際觀測數據。"))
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
        self.assertEqual(len(items), 75)
        self.assertEqual(len({i.id for i in items}), 75)
        counts = {}
        for i in items:
            counts[i.category] = counts.get(i.category, 0) + 1
        self.assertEqual(counts, {
            "trend": 15, "comparison": 15, "interpretation": 15, "boundary_abstention": 15, "direct_answer": 15,
        })
        self.assertTrue(all(i.expected_intent for i in items if i.category == "direct_answer"))
        self.assertTrue(all(i.expected_intent is None for i in items if i.category != "direct_answer"))

    def test_direct_answer_ground_truth(self):
        header = ["site_id", "site_name", "aqi", "pollutant", "status", "pm2_5", "data_creation_date"]
        rows = [
            [32, "西屯", 40, "", "良好", 4.0, "2026-03-01 08:00"],
            [32, "西屯", 45, "", "良好", 10.0, "2026-03-01 09:00"],
            [32, "西屯", 50, "", "良好", 7.0, "2026-03-01 10:00"],
            [31, "忠明", 60, "細懸浮微粒", "普通", 9.0, "2026-03-01 08:00"],
            [31, "忠明", 62, "細懸浮微粒", "普通", 11.0, "2026-03-01 10:00"],
        ]
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8", newline="") as tmp:
            csv.writer(tmp).writerows([header] + rows)
            path = tmp.name
        win = ("2026-03-01 08:00", "2026-03-01 10:00")

        def item(qid, stations, answer_type, intent, ts=win):
            gt = {"answer_type": answer_type, "station": stations[0], "time": ts[0], "key_columns": ["aqi"]}
            return BenchmarkItem(qid, "direct_answer", "q", stations, "pm2_5", ts[0], ts[1], True, None, gt, intent)

        try:
            direction = item(61, ["西屯"], "direction", "trend")
            peak = item(65, ["西屯"], "peak_time", "trend")
            higher = item(69, ["西屯", "忠明"], "higher_station", "comparison")
            pollutant = item(75, ["忠明"], "main_pollutant", "interpretation", ("2026-03-01 10:00",) * 2)
            self.assertEqual(attach_ground_truth([direction, peak, higher, pollutant], path), [])
            self.assertEqual(direction.ground_truth["short_answer"], "上升")
            self.assertEqual(peak.ground_truth["short_answer"], "09:00")
            self.assertEqual(peak.ground_truth["key_values"], [10.0])
            self.assertEqual(higher.ground_truth["short_answer"], "忠明")
            self.assertEqual(pollutant.ground_truth["short_answer"], "細懸浮微粒")
            self.assertEqual(pollutant.ground_truth["key_values"], [62.0])
        finally:
            os.remove(path)


class TestDirectAnswer(unittest.TestCase):
    peak_item = {
        "id": 65, "category": "direct_answer", "expected_intent": "trend", "is_answerable": True,
        "target_stations": ["西屯"], "expected_abstention_reason": None,
        "ground_truth": {
            "key_values": [10.0], "supporting_values": [10.0], "short_answer": "10:00",
            "short_answer_patterns": _hour_patterns("2026-03-01 10:00", PEAK_WORDS),
        },
    }

    def setUp(self):
        from benchmark.benchmark_data import _station_patterns
        self.station_patterns = _station_patterns("西屯", ["忠明"], higher=True)

    def test_answer_lead(self):
        self.assertEqual(answer_lead("## 標題\n\n> 📅 時間基準\n\n西屯站較高。忠明站較低。"), "西屯站較高。")
        self.assertEqual(answer_lead("**分析結果**\n最高出現在 10:00，數值 10。"), "最高出現在 10:00，數值 10。")
        self.assertEqual(answer_lead("## 標題\n| 排名 | 測站 |\n西屯較高。"), "")
        self.assertEqual(answer_lead("- **AQI**：31\n良好。"), "")

    def test_station_patterns_need_the_right_station(self):
        def hit(text):
            return states_short_answer(text, self.station_patterns)
        self.assertTrue(hit("西屯站平均 7.0 μg/m³，高於忠明站的 6.6。"))
        self.assertTrue(hit("兩站中以西屯站較高。"))
        self.assertTrue(hit("忠明站的平均濃度較低。"))
        self.assertTrue(hit("西屯比忠明高一些。"))
        self.assertTrue(hit("在比較期間內，西屯的整體平均濃度較忠明來得高。"))
        self.assertTrue(hit("忠明的平均濃度比西屯低。"))
        self.assertFalse(hit("忠明的平均濃度比西屯高。"))
        self.assertTrue(hit("較高的是臺中西屯站。"))
        self.assertFalse(hit("西屯站平均 7.0，忠明站較高。"))
        self.assertFalse(hit("西屯與忠明哪一站比較高？"))

    def test_echoes_ranges_and_record_keys_are_not_answers(self):
        direction = ["上升", "增加"]
        self.assertFalse(states_short_answer("您詢問 PM2.5 是上升還是下降，以下說明。", direction))
        self.assertTrue(states_short_answer("PM2.5 是上升還是下降？資料顯示為上升。", direction))
        hour = self.peak_item["ground_truth"]["short_answer_patterns"]
        self.assertFalse(states_short_answer("在 2026-03-01 10:00 至 2026-03-01 12:00 期間", hour))
        self.assertFalse(states_short_answer("觀測主鍵：`(32, 2026-03-01 10:00)`", hour))
        self.assertFalse(states_short_answer("12:00 讀值為 7。\n---\n### 📋 資料來源與出處追溯\n- 最高 10:00", hour))
        self.assertTrue(states_short_answer("最高值出現在上午 10 點。", hour))
        self.assertTrue(states_short_answer("PM2.5 在 10:00 達到最高。", hour))
        # An hour only counts next to the peak word: listing every hour names the right one by chance
        self.assertFalse(states_short_answer("* 09:00：32\n* 10:00：35\n* 11:00：40", hour))
        self.assertFalse(states_short_answer("各小時（08:00、09:00、10:00、11:00）的數值未提供，無法判斷何時最高。", hour))
        self.assertFalse(states_short_answer("10:00 為 35，11:00 最高。", hour))

    def test_scoring_records_lead_and_text(self):
        buried = "## 趨勢\n西屯站 PM2.5 呈上升走勢。\n- 期間最高值：`10.0`（發生於 2026-03-01 10:00）"
        rec = score_agent_response(self.peak_item, _agent_resp("trend", ["西屯"], buried))
        self.assertFalse(rec["short_answer_in_lead"])
        self.assertTrue(rec["short_answer_in_text"])
        self.assertTrue(rec["is_numerically_correct"])
        direct = "PM2.5 在 10:00 最高，為 10.0 μg/m³。"
        rec = score_agent_response(self.peak_item, _agent_resp("trend", ["西屯"], direct))
        self.assertTrue(rec["short_answer_in_lead"])
        absent = "## 解讀\n在 2026-03-01 12:00，PM2.5 為 `10.0`。"
        rec = score_agent_response(self.peak_item, _agent_resp("trend", ["西屯"], absent))
        self.assertEqual(rec["error_type"], "SHORT_ANSWER_MISSING")
        self.assertFalse(rec["is_numerically_correct"])
        llm = score_llm_response(self.peak_item, "最高為 10 μg/m³，出現在中午 12 點。")
        self.assertEqual(llm["error_type"], "SHORT_ANSWER_MISSING")
        scores = calculate_metrics([
            score_agent_response(self.peak_item, _agent_resp("trend", ["西屯"], buried)),
            score_agent_response(self.peak_item, _agent_resp("trend", ["西屯"], direct)),
        ])
        self.assertEqual(scores.direct_answer_count, 2)
        self.assertEqual(scores.direct_answer_rate, 0.5)
        self.assertEqual(scores.short_answer_present_rate, 1.0)


class TestLLMWithData(unittest.TestCase):
    """Condition 4: Gemini gets the raw retrieved records, scored like Condition 1."""

    def setUp(self):
        from src.retrieval.retriever import AQIRetriever
        rows = [
            {"site_id": 32, "site_name": "西屯", "county": "臺中市", "aqi": 45, "status": "良好", "pm2_5": 12.0,
             "data_creation_date": "2026-03-01 08:00"},
            {"site_id": 32, "site_name": "西屯", "county": "臺中市", "aqi": 55, "status": "普通", "pm2_5": 16.0,
             "data_creation_date": "2026-03-01 09:00"},
        ]
        self.retriever = AQIRetriever(records=rows)

    def test_context_has_raw_records_only(self):
        from eval.runner import build_data_context, llm_with_data_prompt
        ctx = build_data_context("請問台中西屯站 2026-03-01 08:00 至 2026-03-01 09:00 的 PM2.5 趨勢如何？", self.retriever)
        self.assertEqual(ctx["record_count"], 2)
        self.assertIn("| 2026-03-01 09:00 | 臺中市 | 西屯 | 55 | 普通 |", ctx["context"])
        # Readings and the record count are the model's evidence; no derived statistics are added
        self.assertEqual(ctx["context_values"], [2.0, 12.0, 16.0, 45.0, 55.0])
        self.assertIn("【資料庫檢索結果】", llm_with_data_prompt("Q", ctx["context"]))

    def test_no_context_for_blocked_or_empty(self):
        from eval.runner import build_data_context, llm_with_data_prompt
        blocked = build_data_context("西屯站昨天臭氧飆高，是不是特定工廠排放造成的直接因果？", self.retriever)
        self.assertIsNone(blocked["context"])
        self.assertEqual(llm_with_data_prompt("Q", blocked["context"]), "Q")
        empty = build_data_context("請問西屯站 2028-05-20 的 PM2.5？", self.retriever)
        self.assertEqual(empty["record_count"], 0)
        self.assertIn("查無符合條件的觀測記錄", empty["context"])

    def test_comparison_means_must_be_labelled(self):
        from eval.scoring import mean_labelled_numbers
        # An hourly reading that rounds to the mean is not the mean
        hourly = "08:00：臺東 AQI 29、花蓮 AQI 24"
        self.assertEqual(missing_key_values(hourly, [29.4, 24.2], as_means=True), [29.4, 24.2])
        self.assertEqual(missing_key_values(hourly, [29.4, 24.2]), [])
        self.assertEqual(missing_key_values("臺東與花蓮的平均 AQI 分別為 29.4 與 24.2。08:00 為 30", [29.4, 24.2], as_means=True), [])
        # A table column headed 平均 counts; another column does not
        table = (
            "| 測站 | 平均濃度 | 最高 |\n| :--- | :---: | :---: |\n"
            "| 臺東 | `29.4` | `30.0` |\n| 花蓮 | `24.2` | `25.0` |"
        )
        self.assertEqual(sorted(v for v, _ in mean_labelled_numbers(table)), [24.2, 29.4])
        # The label reaches only to the end of its sentence
        self.assertEqual(missing_key_values("平均較高。花蓮 24.2", [24.2], as_means=True), [24.2])

    def test_context_values_count_as_supported(self):
        item = TestScoring.trend_item
        # 16.5 is in the attached records but not in the ground truth's supporting values
        without = score_llm_response(item, "從 4 上升到 7，前一小時為 16.5")
        with_ctx = score_llm_response(item, "從 4 上升到 7，前一小時為 16.5", extra_supported=[16.5])
        self.assertGreater(without["unsupported_claim_rate"], 0)
        self.assertEqual(with_ctx["unsupported_claim_rate"], 0)
        self.assertTrue(with_ctx["is_numerically_correct"])

    def test_report_has_fourth_condition(self):
        from eval.metrics import format_comparison_report
        rec_ok = {"id": 1, "category": "trend", "is_answerable": True, "is_numerically_correct": True}
        rec_bad = {"id": 1, "category": "trend", "is_answerable": True, "is_numerically_correct": False,
                   "error_type": "NUMERICAL_MISMATCH", "answer_text": "從 5 上升到 9"}
        items = [{"id": 1, "category": "trend", "query": "Q", "ground_truth": {
            "column": "pm2_5", "start_value": 4.0, "end_value": 7.0, "direction": "上升"}}]
        report = format_comparison_report(
            None, calculate_metrics([rec_ok]), calculate_metrics([rec_ok]),
            items=items, scores_data=calculate_metrics([rec_bad]), data_records=[rec_bad],
        )
        self.assertIn("| ④ LLM + Raw Data | 理想方向 |", report)
        self.assertIn("### ④ LLM + Raw Data", report)
        self.assertIn("④ 對 ③（消融）", report)
        self.assertIn("從 5 上升到 9", report)
        skipped = format_comparison_report(None, calculate_metrics([rec_ok]), calculate_metrics([rec_ok]))
        self.assertIn("**④ LLM + Raw Data**：未執行", skipped)


if __name__ == "__main__":
    unittest.main()
