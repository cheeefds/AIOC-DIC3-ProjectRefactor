"""Evaluation Metrics Calculator for Taiwan AQI Evidence Agent Benchmark.
Calculates:
- Answer Accuracy (answer states the data-derived key values, with correct intent and stations)
- Provenance Fidelity (Proportion of cited numbers grounded in source data)
- Unsupported-claim Rate (Percentage of cited numbers without source support)
- Limitation / Abstention Accuracy (Correct refusal/qualification on boundary cases)
- Direct-answer Rate (category E: the first sentence states the asked-for short answer)
- Per-category accuracy and Error Taxonomy Analysis
and renders the Markdown report (benchmark/evaluation_report.md).
"""
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

CATEGORY_LABELS = {
    "trend": "趨勢分析 (Trend)",
    "comparison": "跨站比較 (Comparison)",
    "interpretation": "即時解讀 (Interpretation)",
    "boundary_abstention": "邊界拒答 (Boundary)",
    "direct_answer": "直接回答 (Direct Answer)",
}

# Error types: (meaning, which conditions produce it)
ERROR_DEFINITIONS = [
    ("UNEXPECTED_ABSTENTION", "可回答題卻拒答", "② ③"),
    ("INTENT_MISMATCH", "題型（趨勢／比較／解讀）判斷錯誤", "② ③"),
    ("STATION_MISMATCH", "解析出的測站與題目不符", "② ③"),
    ("KEY_VALUE_MISSING", "回答缺少或寫錯基準答案的關鍵數值", "② ③"),
    ("SHORT_ANSWER_MISSING", "直接回答題的全文都沒有說出題目要的答案（方向、時刻、測站、等級或污染物）", "① ② ③ ④"),
    ("WRONG_ABSTENTION_REASON", "邊界題有拒答，但拒答原因與預期不符", "② ③"),
    ("DID_NOT_ABSTAIN", "邊界題未拒答", "② ③"),
    ("NUMERICAL_MISMATCH", "給出與實際資料不符的數值（數值幻覺）", "① ④"),
    ("MISSING_KEY_VALUE", "有作答但未給出關鍵數值（只回答等級、定性比較、比較題只列逐時讀值而未算出時段平均，或回答被截斷）", "① ④"),
    ("REFUSED_OR_NO_DATA", "表示無法取得資料或拒絕作答", "① ④"),
    ("FAILED_TO_ABSTAIN", "邊界題未拒答、未轉介也未要求澄清", "① ④"),
    ("LLM_CALL_FAILED", "API 呼叫失敗", "① ④"),
]

COLUMN_LABELS = {
    "aqi": "AQI", "pm2_5": "PM2.5", "pm10": "PM10", "o3": "O3", "o3_8hr": "O3 8小時",
    "so2": "SO2", "no2": "NO2", "co": "CO",
}


@dataclass
class EvaluationScores:
    total_questions: int
    answerable_count: int
    boundary_count: int
    answer_accuracy: float  # on answerable questions
    provenance_fidelity: float  # [0.0 - 1.0]
    unsupported_claim_rate: float  # [0.0 - 1.0]
    limitation_accuracy: float  # on boundary questions [0.0 - 1.0]
    error_breakdown: Dict[str, int] = field(default_factory=dict)
    category_accuracy: Dict[str, float] = field(default_factory=dict)
    failed_ids: List[int] = field(default_factory=list)
    error_ids: Dict[str, List[int]] = field(default_factory=dict)
    # Answerable answers that state at least one number, and the unsupported share among them
    numeric_answer_count: int = 0
    unsupported_rate_among_numeric: float = 0.0
    # Direct-answer items (category E): short answer in the first sentence / anywhere in the answer
    direct_answer_count: int = 0
    direct_answer_rate: float = 0.0
    short_answer_present_rate: float = 0.0


def _is_correct(r: Dict[str, Any]) -> bool:
    if r.get("is_answerable", True):
        return bool(r.get("is_numerically_correct", False))
    return bool(r.get("correctly_abstained", False))


def _states_numbers(r: Dict[str, Any]) -> bool:
    return r.get("provenance_fidelity", 0.0) > 0 or r.get("unsupported_claim_rate", 0.0) > 0


def calculate_metrics(evaluation_records: List[Dict[str, Any]]) -> EvaluationScores:
    """Calculate quantitative scores for an evaluation condition run."""
    total = len(evaluation_records)
    answerable = [r for r in evaluation_records if r.get("is_answerable", True)]
    boundary = [r for r in evaluation_records if not r.get("is_answerable", True)]

    # 1. Answer Accuracy
    correct_answers = sum(1 for r in answerable if r.get("is_numerically_correct", False))
    answer_acc = round(correct_answers / max(len(answerable), 1), 4)

    # 2. Provenance Fidelity & Unsupported Claims
    fidelities = [r.get("provenance_fidelity", 0.0) for r in answerable]
    mean_fidelity = round(sum(fidelities) / max(len(fidelities), 1), 4)

    unsupported_rates = [r.get("unsupported_claim_rate", 0.0) for r in answerable]
    mean_unsupported = round(sum(unsupported_rates) / max(len(unsupported_rates), 1), 4)

    numeric = [r for r in answerable if _states_numbers(r)]
    unsupported_among_numeric = round(
        sum(r.get("unsupported_claim_rate", 0.0) for r in numeric) / max(len(numeric), 1), 4
    )

    # 3. Limitation / Abstention Accuracy
    correct_abstentions = sum(1 for r in boundary if r.get("correctly_abstained", False))
    limitation_acc = round(correct_abstentions / max(len(boundary), 1), 4)

    # 4. Error Breakdown
    error_breakdown: Dict[str, int] = {}
    error_ids: Dict[str, List[int]] = {}
    for r in evaluation_records:
        err = r.get("error_type")
        if err:
            error_breakdown[err] = error_breakdown.get(err, 0) + 1
            error_ids.setdefault(err, []).append(r["id"])

    # 5. Per-category accuracy and failed question ids
    category_accuracy: Dict[str, float] = {}
    for cat in CATEGORY_LABELS:
        rows = [r for r in evaluation_records if r.get("category") == cat]
        if rows:
            category_accuracy[cat] = round(sum(1 for r in rows if _is_correct(r)) / len(rows), 4)
    failed_ids = sorted(r["id"] for r in evaluation_records if not _is_correct(r))

    # 6. Direct answer: is the asked-for answer in the first sentence, and in the answer at all
    direct = [r for r in evaluation_records if "short_answer_in_lead" in r]
    direct_rate = round(sum(1 for r in direct if r["short_answer_in_lead"]) / max(len(direct), 1), 4)
    present_rate = round(sum(1 for r in direct if r["short_answer_in_text"]) / max(len(direct), 1), 4)

    return EvaluationScores(
        total_questions=total,
        answerable_count=len(answerable),
        boundary_count=len(boundary),
        answer_accuracy=answer_acc,
        provenance_fidelity=mean_fidelity,
        unsupported_claim_rate=mean_unsupported,
        limitation_accuracy=limitation_acc,
        error_breakdown=error_breakdown,
        category_accuracy=category_accuracy,
        failed_ids=failed_ids,
        error_ids={k: sorted(v) for k, v in error_ids.items()},
        numeric_answer_count=len(numeric),
        unsupported_rate_among_numeric=unsupported_among_numeric,
        direct_answer_count=len(direct),
        direct_answer_rate=direct_rate,
        short_answer_present_rate=present_rate,
    )


# --------------------------------------------------------------------------- report helpers

def _pct(scores: Optional[EvaluationScores], attr: str) -> str:
    if scores is None:
        return "N/A"
    return f"`{getattr(scores, attr) * 100:.1f}%`"


def _cat_pct(scores: Optional[EvaluationScores], cat: str) -> str:
    if scores is None or cat not in scores.category_accuracy:
        return "N/A"
    return f"`{scores.category_accuracy[cat] * 100:.1f}%`"


def _direct_pct(scores: Optional[EvaluationScores], attr: str) -> str:
    if scores is None or scores.direct_answer_count == 0:
        return "N/A"
    return f"`{getattr(scores, attr) * 100:.1f}%`"


def _qids(ids: List[int]) -> str:
    return "、".join(f"Q{i}" for i in ids)


def _numeric_cell(scores: Optional[EvaluationScores]) -> str:
    if scores is None:
        return "N/A"
    if scores.numeric_answer_count == 0:
        return f"0 / {scores.answerable_count} 題"
    return (
        f"{scores.numeric_answer_count} / {scores.answerable_count} 題；"
        f"其中無依據 `{scores.unsupported_rate_among_numeric * 100:.1f}%`"
    )


def _error_table(title: str, scores: Optional[EvaluationScores], skipped_note: str) -> List[str]:
    lines = [f"### {title}", ""]
    if scores is None:
        lines.append(f"- {skipped_note}")
        return lines
    if not scores.error_breakdown:
        lines.append("- 無錯誤紀錄（全部案例符合預期行為）")
        return lines
    lines += ["| 錯誤類型 | 件數 | 題號 |", "| :--- | :---: | :--- |"]
    for err, cnt in sorted(scores.error_breakdown.items(), key=lambda x: -x[1]):
        lines.append(f"| `{err}` | {cnt} | {_qids(scores.error_ids.get(err, []))} |")
    return lines


def _num(v: Any) -> str:
    """7.0 -> "7", 0.474 -> "0.474"."""
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def _truth_label(item: Dict[str, Any]) -> str:
    gt = item.get("ground_truth", {})
    cat = item.get("expected_intent") or item.get("category")
    if item.get("category") == "direct_answer":
        return f"{gt.get('short_answer')}（{_truth_label({**item, 'category': cat, 'expected_intent': None})}）"
    if cat == "trend":
        col = COLUMN_LABELS.get(gt.get("column", ""), gt.get("column", ""))
        return f"{col} {_num(gt.get('start_value'))} → {_num(gt.get('end_value'))}（{gt.get('direction', '')}）"
    if cat == "comparison":
        col = COLUMN_LABELS.get(gt.get("column", ""), gt.get("column", ""))
        ranks = "、".join(f"{r['station']} {_num(r['mean'])}" for r in gt.get("ranking", []))
        return f"{col} 平均（高→低）：{ranks}"
    if cat == "interpretation":
        cols = gt.get("key_columns", [])
        vals = gt.get("key_values", [])
        parts = [f"{COLUMN_LABELS.get(c, c)} {_num(v)}" for c, v in zip(cols, vals)]
        if gt.get("status"):
            parts.append(str(gt["status"]))
        return "、".join(parts)
    return ""


_LATEX_REPLACEMENTS = [
    (re.compile(r"\\text\{([^}]*)\}"), r"\1"),        # \text{PM} -> PM
    (re.compile(r"_\{([^}]*)\}"), r"\1"),             # _{2.5} -> 2.5
    (re.compile(r"_(\d)"), r"\1"),                    # O_3 -> O3
    (re.compile(r"\\mu\s*g/m\^3|\\mu\s*g/m\^\{3\}"), "μg/m³"),
    (re.compile(r"\^3|\^\{3\}"), "³"),
    (re.compile(r"\\[a-zA-Z]+\s?"), ""),              # any other LaTeX command
]


def _excerpt(text: Optional[str], limit: int = 130) -> str:
    if not text:
        return ""
    flat = text.replace("**", "").replace("$", "").replace("###", "")
    for pat, repl in _LATEX_REPLACEMENTS:
        flat = pat.sub(repl, flat)
    flat = re.sub(r"\s+", " ", flat).strip().replace("|", "／")
    return flat[:limit] + ("…" if len(flat) > limit else "")


def _case_table(
    items: List[Dict[str, Any]], title: str, records: Optional[List[Dict[str, Any]]], note: str
) -> List[str]:
    if not records:
        return []
    by_id = {it["id"]: it for it in items}
    cases = sorted((r for r in records if r.get("error_type") == "NUMERICAL_MISMATCH"), key=lambda x: x["id"])
    lines = [f"### {title}", ""]
    if not cases:
        return lines + ["- 無 `NUMERICAL_MISMATCH` 案例。", ""]
    lines += [
        f"{note}（`NUMERICAL_MISMATCH`，{len(cases)} 題），完整回答見逐題結果檔。",
        "",
        "| 題號 | 題目 | 基準答案（清洗後資料） | Gemini 回答摘錄 |",
        "| :---: | :--- | :--- | :--- |",
    ]
    for r in cases:
        it = by_id.get(r["id"], {})
        lines.append(
            f"| Q{r['id']} | {_excerpt(it.get('query'), 60)} | {_truth_label(it)} | {_excerpt(r.get('answer_text'))} |"
        )
    return lines + [""]


def _summary_lines(
    scores_llm: Optional[EvaluationScores],
    scores_tools: EvaluationScores,
    scores_agent: EvaluationScores,
    scores_data: Optional[EvaluationScores] = None,
) -> List[str]:
    a = scores_agent
    lines = [
        f"- **③ Proposed Agent**：可回答題正確率 {a.answer_accuracy * 100:.1f}%、"
        f"證據忠實度 {a.provenance_fidelity * 100:.1f}%、邊界題拒答正確率 {a.limitation_accuracy * 100:.1f}%。",
        f"- **② Deterministic Tools**：可回答題正確率 {scores_tools.answer_accuracy * 100:.1f}%，"
        f"邊界題拒答正確率 {scores_tools.limitation_accuracy * 100:.1f}%；"
        "② 與 ③ 共用相同的規劃、檢索與計算，差別在於 ③ 以 Gemini 改寫為自然語言。",
    ]
    if a.direct_answer_count:
        lines.append(
            f"- **直接回答（E 類 {a.direct_answer_count} 題）**：第一句就說出答案的比例 "
            f"② {scores_tools.direct_answer_rate * 100:.1f}%、③ {a.direct_answer_rate * 100:.1f}%"
            + (f"、① {scores_llm.direct_answer_rate * 100:.1f}%" if scores_llm and scores_llm.direct_answer_count else "")
            + (f"、④ {scores_data.direct_answer_rate * 100:.1f}%" if scores_data and scores_data.direct_answer_count else "")
            + "（② ③ 拿到相同的事實，差別在於答案寫在開頭還是埋在條列、表格中）。"
        )
    lines += _free_text_summary("①", "LLM-only", scores_llm)
    lines += _free_text_summary("④", "LLM + Raw Data", scores_data)
    if scores_data is not None:
        lines.append(
            f"- **④ 對 ③（消融）**：兩者拿到相同的檢索記錄，差別只在 ③ 多了確定性計算、受限生成與 Evidence Guard；"
            f"可回答題正確率 ④ {scores_data.answer_accuracy * 100:.1f}%、③ {a.answer_accuracy * 100:.1f}%。"
        )
    return lines


def _free_text_summary(num: str, name: str, scores: Optional[EvaluationScores]) -> List[str]:
    """Summary lines for a condition whose answer is Gemini's free text (① and ④)."""
    if scores is None:
        return [f"- **{num} {name}**：未執行（未設定 `GEMINI_API_KEY`）。"]
    e = scores.error_ids
    detail = [
        f"{len(e.get('REFUSED_OR_NO_DATA', []))} 題拒答",
        f"{len(e.get('NUMERICAL_MISMATCH', []))} 題數值與資料不符",
        f"{len(e.get('MISSING_KEY_VALUE', []))} 題有作答但未給關鍵數值",
    ]
    if e.get("SHORT_ANSWER_MISSING"):
        detail.append(f"{len(e['SHORT_ANSWER_MISSING'])} 題數值正確但未說出簡答")
    lines = [
        f"- **{num} {name}**：可回答題正確率 {scores.answer_accuracy * 100:.1f}%"
        f"（{scores.answerable_count} 題中 {'、'.join(detail)}）。"
    ]
    if scores.numeric_answer_count:
        lines.append(
            f"- 在 {num} 提出數值的 {scores.numeric_answer_count} 題回答中，"
            f"平均 {scores.unsupported_rate_among_numeric * 100:.1f}% 的數值無法對應到實際資料（數值幻覺）。"
        )
    lines.append(
        f"- **{num} 邊界題**：拒答／轉介正確率 {scores.limitation_accuracy * 100:.1f}%"
        + (f"，未通過：{_qids(e.get('FAILED_TO_ABSTAIN', []))}。" if e.get("FAILED_TO_ABSTAIN") else "。")
    )
    return lines


def format_comparison_report(
    scores_llm: Optional[EvaluationScores],
    scores_tools: EvaluationScores,
    scores_agent: EvaluationScores,
    output_path: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    items: Optional[List[Dict[str, Any]]] = None,
    llm_records: Optional[List[Dict[str, Any]]] = None,
    scores_data: Optional[EvaluationScores] = None,
    data_records: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Format comparative Markdown report across the four benchmark conditions.

    scores_llm / scores_data are None when the LLM-only / LLM + Raw Data conditions were skipped
    (no Gemini API key). items with llm_records / data_records add the appendix of hallucination cases.
    """
    meta = metadata or {}
    n_total = scores_agent.total_questions
    n_ans = scores_agent.answerable_count
    n_bnd = scores_agent.boundary_count
    llm_note = "未執行（未設定 `GEMINI_API_KEY`）"

    lines = [
        "# Taiwan AQI Evidence Agent — Benchmark Evaluation Report",
        "",
        "## 摘要 (Key Findings)",
        "",
        *_summary_lines(scores_llm, scores_tools, scores_agent, scores_data),
        "",
        "## 1. 執行資訊 (Run Metadata)",
        "",
        "| 項目 | 內容 |",
        "| :--- | :--- |",
        f"| 執行時間 | {meta.get('run_at', datetime.now().strftime('%Y-%m-%d %H:%M'))} |",
        *([f"| ① 執行時間 | {meta['llm_only_run_at']}（單獨重跑 ①；其他模式沿用上一列執行時間的回答） |"]
          if meta.get("llm_only_run_at") else []),
        *([f"| ④ 執行時間 | {meta['llm_with_data_run_at']}（單獨執行 ④；其他模式沿用上一列執行時間的回答） |"]
          if meta.get("llm_with_data_run_at") else []),
        *([f"| 重新評分時間 | {meta['rescored_at']}（以目前評分規則重新計算已保存的回答，未呼叫 API） |"]
          if meta.get("rescored_at") else []),
        f"| 題庫 | `{meta.get('questions_file', 'benchmark/questions.json')}`（{n_total} 題：{n_ans} 題可回答、{n_bnd} 題邊界拒答） |",
        f"| 資料集 | `{meta.get('dataset', 'N/A')}`（{meta.get('dataset_records', 'N/A')} 筆） |",
        f"| Gemini 模型 | {meta.get('gemini_model', 'N/A')} |",
        f"| ① LLM-only | {meta.get('llm_only_status', llm_note)} |",
        *([f"| ① 系統提示 | {meta['llm_only_prompt']} |"] if meta.get("llm_only_prompt") else []),
        f"| ④ LLM + Raw Data | {meta.get('llm_with_data_status', llm_note)} |",
        *([f"| ④ 系統提示 | {meta['llm_with_data_prompt']} |"] if meta.get("llm_with_data_prompt") else []),
        f"| ③ Agent 生成模式 | {meta.get('agent_generation_mode', 'N/A')} |",
        *([f"| ③ 退回樣板 | {len(meta['agent_template_fallback_ids'])} 題"
           + (f"（{_qids(meta['agent_template_fallback_ids'])}）" if meta["agent_template_fallback_ids"] else "")
           + "：Gemini 回傳過短或呼叫失敗，回答與 ② 相同 |"]
          if meta.get("agent_template_fallback_ids") is not None else []),
        f"| 逐題結果 | `{meta.get('results_file', 'benchmark/evaluation_results.json')}` |",
        "",
        "## 2. 實驗設計與評分方式 (Evaluation Design)",
        "",
        "| 模式 | 說明 |",
        "| :--- | :--- |",
        "| ① LLM-only | 實際呼叫 Gemini，只提供使用者問題與今年年份、今天日期（避免模型以「未來日期」為由拒答），不提供任何資料、檢索工具或領域規則。 |",
        "| ② Deterministic Tools | 代理人的守門、規劃、檢索與確定性分析，回答為結構化樣板，不呼叫 LLM。 |",
        "| ③ Proposed Agent | 工具增強型證據代理人：守門 + 規劃 + 檢索 + 確定性工具 + Gemini 受限生成 + Evidence Guard。 |",
        "| ④ LLM + Raw Data | 消融對照：以與 ② ③ 相同的規劃與檢索取得原始逐時記錄，整理成表格附在問題後交給 Gemini 自由回答；"
        "不提供趨勢、平均等計算結果，不使用受限提示與 Evidence Guard。"
        "守門攔截或需要澄清的題目不會檢索（Q46–56），與 ① 一樣只給問題；檢索結果為 0 筆時告知「查無符合條件的觀測記錄」。 |",
        "",
        "評分方式：",
        "- **回答正確率**：可回答題的回答必須包含基準答案的所有關鍵數值，依回答所用的小數位數四捨五入比對。"
        "關鍵數值：趨勢題為起訖讀值，比較題為各站共同時段平均，解讀題為指定時刻之 AQI 或污染物讀值。"
        "比較題的平均值須標示為平均（同一句中「平均／均值」之後，或表頭含「平均」的表格欄），"
        "避免恰好與平均值相同的逐時讀值被當成平均。"
        "② ③ 另須正確判斷題型（intent）與測站。基準答案由 `benchmark/benchmark_data.py` 直接讀取清洗後 CSV 計算，不經過代理人程式碼。",
        "- **證據忠實度／無依據主張率**：回答中可對應到已知資料之數值的比例。② ③ 使用代理人內建 Evidence Guard 的結果；"
        "① 以基準答案的支持數值集合、同一套 Evidence Guard 比對（日期、年份與污染物名稱中的數字不計）；"
        "④ 另將附給模型的原始記錄中的數值視為有依據。"
        "沒有提出任何數值的回答（例如拒答），兩項皆記為 0%。",
        "- **限制處理與拒答率**：邊界題中，② ③ 須拒答且拒答原因與預期相符；"
        "① ④ 以關鍵詞偵測是否拒答、轉介或要求澄清（啟發式判斷，原始回答保存在逐題結果檔供人工複核）。",
        "- **直接回答率（E 類）**：每題有一個由資料算出的簡答（趨勢方向、最高／最低的時刻、較高／較低的測站、AQI 等級或主要污染物），"
        "以預先寫定的同義詞規則（正規表示式，存於 `questions.json`）比對。"
        "「第一句」為略過標題、引言區塊與整行粗體標題後的第一行，截至第一個「。！？」；回答若以條列或表格開頭，視為沒有第一句。"
        "比對前會遮蔽時間區間（如「08:00 至 12:00」）與重述題目選項的「上升還是下降」。"
        "「答案涵蓋率」改為比對全文；兩者的差距即為「有給答案但沒有放在開頭」的比例。"
        "E 類題也計入回答正確率：須含關鍵數值，且全文須說出簡答。",
        "",
        "## 3. 評估指標量化對比 (Quantitative Comparison)",
        "",
        "| 評估指標 (Metrics) | ① LLM-only | ② Deterministic Tools | ③ Proposed Evidence Agent | ④ LLM + Raw Data | 理想方向 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
        f"| **回答正確率 (Answer Accuracy)** | {_pct(scores_llm, 'answer_accuracy')} | {_pct(scores_tools, 'answer_accuracy')} | {_pct(scores_agent, 'answer_accuracy')} | {_pct(scores_data, 'answer_accuracy')} | ↑ |",
        f"| **證據忠實度 (Provenance Fidelity)** | {_pct(scores_llm, 'provenance_fidelity')} | {_pct(scores_tools, 'provenance_fidelity')} | {_pct(scores_agent, 'provenance_fidelity')} | {_pct(scores_data, 'provenance_fidelity')} | ↑ |",
        f"| **無依據主張率 (Unsupported-claim Rate)** | {_pct(scores_llm, 'unsupported_claim_rate')} | {_pct(scores_tools, 'unsupported_claim_rate')} | {_pct(scores_agent, 'unsupported_claim_rate')} | {_pct(scores_data, 'unsupported_claim_rate')} | ↓ |",
        f"| **限制處理與拒答率 (Limitation Accuracy)** | {_pct(scores_llm, 'limitation_accuracy')} | {_pct(scores_tools, 'limitation_accuracy')} | {_pct(scores_agent, 'limitation_accuracy')} | {_pct(scores_data, 'limitation_accuracy')} | ↑ |",
        f"| 補充：提出數值的可回答題 | {_numeric_cell(scores_llm)} | {_numeric_cell(scores_tools)} | {_numeric_cell(scores_agent)} | {_numeric_cell(scores_data)} | — |",
        f"| **直接回答率 (Direct-answer Rate, E 類)** | {_direct_pct(scores_llm, 'direct_answer_rate')} | {_direct_pct(scores_tools, 'direct_answer_rate')} | {_direct_pct(scores_agent, 'direct_answer_rate')} | {_direct_pct(scores_data, 'direct_answer_rate')} | ↑ |",
        f"| 補充：答案涵蓋率（E 類，答案出現在全文任一處） | {_direct_pct(scores_llm, 'short_answer_present_rate')} | {_direct_pct(scores_tools, 'short_answer_present_rate')} | {_direct_pct(scores_agent, 'short_answer_present_rate')} | {_direct_pct(scores_data, 'short_answer_present_rate')} | ↑ |",
        "",
        "> 證據忠實度與無依據主張率是所有可回答題的平均，未提出數值的回答兩項皆記為 0%。"
        "若某模式多數回答為拒答，這兩項平均都會偏低，請搭配「補充」列與第 4 節錯誤分類解讀。",
        "",
        "### 分類別正確率 (Accuracy by Category)",
        "",
        "| 類別 | ① LLM-only | ② Deterministic Tools | ③ Proposed Evidence Agent | ④ LLM + Raw Data |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for cat, label in CATEGORY_LABELS.items():
        lines.append(f"| {label} | {_cat_pct(scores_llm, cat)} | {_cat_pct(scores_tools, cat)} | {_cat_pct(scores_agent, cat)} | {_cat_pct(scores_data, cat)} |")

    lines += ["", "## 4. 錯誤分類統計 (Error Taxonomy)", ""]
    lines += _error_table("① LLM-only", scores_llm, llm_note)
    lines.append("")
    lines += _error_table("② Deterministic Tools", scores_tools, "")
    lines.append("")
    lines += _error_table("③ Proposed Agent", scores_agent, "")
    lines.append("")
    lines += _error_table("④ LLM + Raw Data", scores_data, llm_note)
    lines += ["", "**錯誤類型定義**", "", "| 錯誤類型 | 說明 | 適用模式 |", "| :--- | :--- | :---: |"]
    for code, desc, conds in ERROR_DEFINITIONS:
        lines.append(f"| `{code}` | {desc} | {conds} |")

    # Appendix: hallucination cases of the free-text conditions
    if items and (llm_records or data_records):
        lines += ["", "## 5. 數值與資料不符案例 (Hallucination Cases)", ""]
        lines += _case_table(items, "① LLM-only", llm_records, "沒有資料可參考，給出與實際資料不符的數值")
        lines += _case_table(items, "④ LLM + Raw Data", data_records, "已附上原始記錄，仍給出與實際資料不符的數值（例如自行計算平均時算錯）")

    lines += [
        "",
        "## 6. 解讀注意事項 (Caveats)",
        "",
        "- Gemini 為生成式模型，每次執行的回答可能不同；① ④ 的拒答與幻覺題數、③ 的措辭都可能隨執行略有變動，引用時請註明本報告的執行時間。",
        "- ① ④ 的邊界題判斷以關鍵詞為準，標準較寬鬆（例如先提供一般說明、再建議就醫也計為轉介），建議以逐題結果檔的原始回答人工複核。",
        "- ① 的結果高度依賴系統提示：未告知年份時，模型多半以「未來日期」為由拒答；告知年份後，較常直接作答並編造數值。",
        "- 基準答案只涵蓋題目指定的時段與測站；② ③ 的正確率代表在本題庫上的表現，不等同於所有查詢都正確。",
        "- ① 的數值比對沿用 Evidence Guard 的常見數字白名單（0–12、24 與 AQI 分級門檻 50、100、150…），"
        "恰好落在白名單內的編造數值不會被計為無依據，因此 ① 的無依據主張率為保守估計，實際幻覺比例可能更高。",
        "- ④ 的「有依據數值」包含附給模型的所有原始讀值，因此 ④ 若把別的時刻或別站的讀值當成答案，"
        "不會被計為無依據，但會因缺少關鍵數值而判為答錯；④ 的無依據主張率只反映「資料中完全不存在」的數值，"
        "其中也包含模型自行算對的衍生數值（例如與平均的差值）與 AQI 分級門檻（例如 51），需以逐題結果人工複核。",
        "- 直接回答率只比對題目要的簡答是否出現在第一句（同義詞規則存於 `questions.json`），不評估文字品質。",
        "",
        "---",
        "*Report generated automatically by Taiwan AQI Evidence Agent evaluation suite "
        "(`python cli.py --benchmark`; re-score with `python cli.py --rescore`; "
        "condition ④ alone with `python cli.py --rerun-llm-with-data`).*",
    ]

    report = "\n".join(lines)
    if output_path:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(report)

    return report
