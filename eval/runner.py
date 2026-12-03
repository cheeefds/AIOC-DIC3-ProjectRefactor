"""Multi-Condition Benchmark Runner for Taiwan AQI Evidence Agent.
Evaluates the benchmark questions (benchmark/questions.json) across 4 conditions:
1. LLM-only (Gemini answers the bare question, with no data, tools or domain rules)
2. Deterministic Tools Only (agent pipeline with template output, no LLM)
3. Tool-augmented Evidence Agent (full proposed architecture)
4. LLM + Raw Data (Gemini gets the same retrieved records as 3, but no analytics,
   no constrained prompt and no Evidence Guard)

Every answer is scored against ground truth computed from the clean CSV
(see benchmark/benchmark_data.py and eval/scoring.py).
"""
import json
import os
import sys
from dataclasses import asdict
from datetime import datetime
from typing import Any, Dict, List, Optional

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.retrieval.retriever import AQIRetriever, RetrievedRow
from src.agent.pipeline import TaiwanAQIEvidenceAgent
from src.agent.planner import parse_query_plan
from src.agent.gemini_client import GeminiClient
from eval.metrics import calculate_metrics, format_comparison_report
from eval.scoring import agent_observation, score_agent_observation, score_agent_response, score_llm_response

# Deliberately neutral: no data, no instruction to refuse or to invent numbers
def llm_only_system_instruction(today: Optional[str] = None) -> str:
    """Neutral prompt plus today's date, so the model does not refuse 2026 queries as "future" dates."""
    today = today or datetime.now().strftime("%Y-%m-%d")
    year = today[:4]
    return f"今年是 {year} 年，今天是 {today}（台灣時間）。你是一個台灣空氣品質問答助理，請以繁體中文回答使用者的問題。"


def llm_with_data_system_instruction(today: Optional[str] = None) -> str:
    """Condition 4: the LLM-only prompt plus one neutral sentence about the attached records."""
    return llm_only_system_instruction(today) + "使用者問題後方附有從環境部空氣品質觀測資料庫檢索到的觀測記錄，可作為回答參考。"


# Raw record columns given to Condition 4: readings only, no derived statistics
DATA_CONTEXT_COLUMNS = [
    ("timestamp", "時間"), ("county", "縣市"), ("site_name", "測站"), ("aqi", "AQI"), ("status", "狀態"),
    ("pollutant", "主要污染物"), ("pm2_5", "PM2.5(μg/m3)"), ("pm10", "PM10(μg/m3)"), ("o3", "O3(ppb)"),
    ("o3_8hr", "O3_8hr(ppb)"), ("no2", "NO2(ppb)"), ("so2", "SO2(ppb)"), ("co", "CO(ppm)"),
    ("wind_speed", "風速(m/s)"), ("wind_direction", "風向(度)"),
]
_NUMERIC_CONTEXT_FIELDS = [c for c, _ in DATA_CONTEXT_COLUMNS if c not in ("timestamp", "county", "site_name", "status", "pollutant")]


def _cell(v: Any) -> str:
    if v is None or v == "":
        return "—"
    return f"{v:g}" if isinstance(v, float) else str(v)


def build_data_context(query: str, retriever: AQIRetriever, reference_date: Optional[str] = None) -> Dict[str, Any]:
    """Retrieve the same records as the agent (same planner and retriever) and render them as a table.

    Returns {"context": text or None, "record_count": n or None, "context_values": [...]}.
    context is None when the planner resolves no station or time window (guardrail-blocked or
    ambiguous questions): the model then gets the bare question, as in Condition 1.
    """
    plan = parse_query_plan(query, reference_date=reference_date)
    if plan.is_blocked or plan.needs_clarification or not plan.resolved_stations:
        return {"context": None, "record_count": None, "context_values": []}
    stations = "、".join(f"{s.county}{s.site_name}" for s in plan.resolved_stations)
    retrieval = retriever.retrieve(
        site_ids=[s.site_id for s in plan.resolved_stations], t_start=plan.t_start, t_end=plan.t_end
    )
    header = f"查詢條件：測站 {stations}；時段 {plan.t_start} 至 {plan.t_end}（台灣時間）"
    records: List[RetrievedRow] = retrieval.records
    if not records:
        return {"context": f"{header}\n查無符合條件的觀測記錄。", "record_count": 0, "context_values": []}
    rows = [
        "| " + " | ".join(label for _, label in DATA_CONTEXT_COLUMNS) + " |",
        "|" + "---|" * len(DATA_CONTEXT_COLUMNS),
    ]
    values: List[float] = []
    for r in records:
        rows.append("| " + " | ".join(_cell(getattr(r, c, None)) for c, _ in DATA_CONTEXT_COLUMNS) + " |")
        values += [float(getattr(r, c)) for c in _NUMERIC_CONTEXT_FIELDS if getattr(r, c, None) is not None]
    values.append(float(len(records)))
    context = f"{header}；共 {len(records)} 筆\n" + "\n".join(rows)
    return {"context": context, "record_count": len(records), "context_values": sorted(set(values))}


def llm_with_data_prompt(query: str, context: Optional[str]) -> str:
    if context is None:
        return query
    return f"{query}\n\n【資料庫檢索結果】\n{context}"


def _progress(idx: int, total: int, item: Dict[str, Any]) -> None:
    print(f"  [{idx}/{total}] Q{item['id']}: {item['query'][:40]}")


def run_condition_llm_only(
    client: GeminiClient, items: List[Dict[str, Any]], system_instruction: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Ask Gemini each question with no retrieval tools, then score its free-text answer."""
    system_instruction = system_instruction or llm_only_system_instruction()
    results = []
    total = len(items)
    for idx, item in enumerate(items, start=1):
        _progress(idx, total, item)
        text = client.generate(prompt=item["query"], system_instruction=system_instruction, timeout=60)
        record = score_llm_response(item, text)
        record["answer_text"] = text
        results.append(record)
    return results


def run_condition_llm_with_data(
    client: GeminiClient,
    retriever: AQIRetriever,
    items: List[Dict[str, Any]],
    system_instruction: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Ask Gemini each question with the raw retrieved records attached, and score the free text.

    Numbers that appear in the attached records also count as supported (they are the model's evidence).
    """
    system_instruction = system_instruction or llm_with_data_system_instruction()
    reference_date = retriever.latest_date()
    results = []
    total = len(items)
    for idx, item in enumerate(items, start=1):
        _progress(idx, total, item)
        ctx = build_data_context(item["query"], retriever, reference_date)
        text = client.generate(
            prompt=llm_with_data_prompt(item["query"], ctx["context"]),
            system_instruction=system_instruction,
            timeout=60,
        )
        record = score_llm_response(item, text, extra_supported=ctx["context_values"])
        record.update({
            "answer_text": text,
            "context_record_count": ctx["record_count"],
            "context_values": ctx["context_values"],
        })
        results.append(record)
    return results


def run_condition_deterministic_tools(agent: TaiwanAQIEvidenceAgent, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Run Deterministic Tools Only condition (template output, no natural-language generation)."""
    return [score_agent_response(item, agent.answer(item["query"])) for item in items]


def run_condition_evidence_agent(agent: TaiwanAQIEvidenceAgent, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Run full Tool-augmented Evidence Agent condition."""
    results = []
    total = len(items)
    for idx, item in enumerate(items, start=1):
        _progress(idx, total, item)
        results.append(score_agent_response(item, agent.answer(item["query"])))
    return results


def _write_outputs(
    res_llm: Optional[List[Dict[str, Any]]],
    res_tools: List[Dict[str, Any]],
    res_agent: List[Dict[str, Any]],
    metadata: Dict[str, Any],
    output_report_path: Optional[str],
    results_json_path: Optional[str],
    items: Optional[List[Dict[str, Any]]] = None,
    res_data: Optional[List[Dict[str, Any]]] = None,
) -> str:
    if str(metadata.get("agent_generation_mode", "")).startswith("Gemini"):
        # ③ answers identical to ② were not rewritten by Gemini (reply too short or call failed)
        tools_text = {r["id"]: r.get("answer_text") for r in res_tools}
        metadata = {**metadata, "agent_template_fallback_ids": sorted(
            r["id"] for r in res_agent
            if r.get("is_answerable") and not r.get("is_abstention") and r.get("answer_text") == tools_text.get(r["id"])
        )}
    scores_llm = calculate_metrics(res_llm) if res_llm is not None else None
    scores_tools = calculate_metrics(res_tools)
    scores_agent = calculate_metrics(res_agent)
    scores_data = calculate_metrics(res_data) if res_data is not None else None
    report = format_comparison_report(
        scores_llm=scores_llm,
        scores_tools=scores_tools,
        scores_agent=scores_agent,
        output_path=output_report_path,
        metadata=metadata,
        items=items,
        llm_records=res_llm,
        scores_data=scores_data,
        data_records=res_data,
    )
    if results_json_path:
        payload = {
            "metadata": metadata,
            "scores": {
                "llm_only": asdict(scores_llm) if scores_llm else None,
                "deterministic_tools": asdict(scores_tools),
                "evidence_agent": asdict(scores_agent),
                "llm_with_data": asdict(scores_data) if scores_data else None,
            },
            "results": {
                "llm_only": res_llm,
                "deterministic_tools": res_tools,
                "evidence_agent": res_agent,
                "llm_with_data": res_data,
            },
        }
        with open(results_json_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    return report


def _check_ground_truth(items: List[Dict[str, Any]], benchmark_json_path: str) -> None:
    lacking = [it["id"] for it in items if it.get("is_answerable") and "key_values" not in it.get("ground_truth", {})]
    if lacking:
        raise SystemExit(
            f"{benchmark_json_path} 缺少基準答案（題號 {lacking[:5]}...）。\n"
            "請先執行 `python benchmark/benchmark_data.py` 由清洗後資料產生基準答案。"
        )


def run_benchmark_evaluation(
    benchmark_json_path: str,
    clean_csv_path: Optional[str] = None,
    output_report_path: Optional[str] = None,
    results_json_path: Optional[str] = None,
) -> str:
    with open(benchmark_json_path, "r", encoding="utf-8") as f:
        items = json.load(f)
    print(f"=== Starting {len(items)}-Question Benchmark Evaluation ===")
    print(f"Loaded {len(items)} benchmark items from {benchmark_json_path}")
    _check_ground_truth(items, benchmark_json_path)

    # Ground truth comes from the real dataset, so the benchmark must run on it too
    target_csv = clean_csv_path or os.path.join(PROJECT_ROOT, "data", "processed", "aqi_2026_clean.csv")
    if not os.path.exists(target_csv):
        raise SystemExit(f"找不到清洗後資料集：{target_csv}\n請先執行 `python cli.py --clean`。")
    print(f"Loading clean dataset from {target_csv}...")
    retriever = AQIRetriever(clean_csv_path=target_csv)

    gemini = GeminiClient()
    agent = TaiwanAQIEvidenceAgent(retriever, gemini_client=gemini)
    # Condition 2 is the agent without an LLM: template output only
    tools_only_agent = TaiwanAQIEvidenceAgent(retriever, gemini_client=GeminiClient(api_key=""))

    if gemini.is_available():
        print(
            f"Gemini model: {gemini.model} | rate limit: RPM={gemini.rpm or 'off'}, "
            f"TPM={gemini.tpm or 'off'}, retries={gemini.max_retries}"
        )
        if gemini.rpm > 0:
            print(f"Conditions 1, 3 and 4 need up to {3 * len(items)} Gemini calls, about {3 * len(items) / gemini.rpm:.0f}+ minutes.")
    else:
        print("GEMINI_API_KEY not set: Conditions 1 and 4 are skipped and Condition 3 uses template fallback.")

    res_llm: Optional[List[Dict[str, Any]]] = None
    llm_prompt = llm_only_system_instruction()
    if gemini.is_available():
        print("\nRunning Condition 1: LLM-only Baseline (Gemini, no tools)...")
        res_llm = run_condition_llm_only(gemini, items, llm_prompt)
    else:
        print("\nSkipping Condition 1: LLM-only Baseline (no API key).")

    print("Running Condition 2: Deterministic Tools Only...")
    res_tools = run_condition_deterministic_tools(tools_only_agent, items)

    print("Running Condition 3: Proposed Tool-augmented Evidence Agent...")
    res_agent = run_condition_evidence_agent(agent, items)

    res_data: Optional[List[Dict[str, Any]]] = None
    data_prompt = llm_with_data_system_instruction()
    if gemini.is_available():
        print("\nRunning Condition 4: LLM + Raw Data (Gemini with the retrieved records, no tools)...")
        res_data = run_condition_llm_with_data(gemini, retriever, items, data_prompt)
    else:
        print("\nSkipping Condition 4: LLM + Raw Data (no API key).")

    results_json_path = results_json_path or (
        os.path.join(os.path.dirname(output_report_path), "evaluation_results.json") if output_report_path else None
    )
    llm_calls_failed = sum(1 for r in (res_llm or []) if r.get("error_type") == "LLM_CALL_FAILED")
    data_calls_failed = sum(1 for r in (res_data or []) if r.get("error_type") == "LLM_CALL_FAILED")
    metadata = {
        "run_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "questions_file": os.path.relpath(benchmark_json_path, PROJECT_ROOT).replace("\\", "/"),
        "dataset": os.path.relpath(target_csv, PROJECT_ROOT).replace("\\", "/"),
        "dataset_records": f"{len(getattr(retriever, '_records', [])):,}",
        "gemini_model": f"`{gemini.model}`" if gemini.is_available() else "未使用（未設定 `GEMINI_API_KEY`）",
        "llm_only_status": (
            f"已執行（實際呼叫 Gemini，{llm_calls_failed} 題 API 呼叫失敗）" if res_llm is not None else None
        ) or "未執行（未設定 `GEMINI_API_KEY`）",
        "llm_only_prompt": llm_prompt if res_llm is not None else None,
        "llm_with_data_status": (
            f"已執行（實際呼叫 Gemini，{data_calls_failed} 題 API 呼叫失敗）" if res_data is not None else None
        ) or "未執行（未設定 `GEMINI_API_KEY`）",
        "llm_with_data_prompt": data_prompt if res_data is not None else None,
        "agent_generation_mode": (
            "Gemini 受限生成（失敗時退回確定性樣板）" if gemini.is_available() else "確定性樣板（未設定 `GEMINI_API_KEY`，與 ② 相同）"
        ),
        "results_file": os.path.relpath(results_json_path, PROJECT_ROOT).replace("\\", "/") if results_json_path else "N/A",
    }

    report = _write_outputs(
        res_llm, res_tools, res_agent, metadata, output_report_path, results_json_path, items, res_data
    )

    print("\n=== Benchmark Evaluation Completed ===")
    print(f"Report saved to: {output_report_path}")
    if results_json_path:
        print(f"Per-question results saved to: {results_json_path}")
    return report


def rerun_llm_only(
    benchmark_json_path: str,
    results_json_path: str,
    output_report_path: Optional[str] = None,
) -> str:
    """Re-run only Condition 1 (LLM-only) and keep the saved Condition 2/3 answers.

    Saves API quota when only the LLM-only baseline changed. Everything is re-scored afterwards.
    """
    with open(benchmark_json_path, "r", encoding="utf-8") as f:
        items = json.load(f)
    _check_ground_truth(items, benchmark_json_path)
    gemini = GeminiClient()
    if not gemini.is_available():
        raise SystemExit("未設定 GEMINI_API_KEY，無法執行 LLM-only。")
    with open(results_json_path, "r", encoding="utf-8") as f:
        saved = json.load(f)

    llm_prompt = llm_only_system_instruction()
    print(f"Re-running Condition 1 only ({len(items)} Gemini calls, model {gemini.model}).")
    print(f"System prompt: {llm_prompt}")
    res_llm = run_condition_llm_only(gemini, items, llm_prompt)

    llm_calls_failed = sum(1 for r in res_llm if r.get("error_type") == "LLM_CALL_FAILED")
    saved["results"]["llm_only"] = res_llm
    saved.setdefault("metadata", {}).update({
        "gemini_model": f"`{gemini.model}`",
        "llm_only_status": f"已執行（實際呼叫 Gemini，{llm_calls_failed} 題 API 呼叫失敗）",
        "llm_only_prompt": llm_prompt,
        "llm_only_run_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    })
    with open(results_json_path, "w", encoding="utf-8") as f:
        json.dump(saved, f, ensure_ascii=False, indent=2)
    return rescore_benchmark(benchmark_json_path, results_json_path, output_report_path)


def rerun_llm_with_data(
    benchmark_json_path: str,
    results_json_path: str,
    output_report_path: Optional[str] = None,
    clean_csv_path: Optional[str] = None,
) -> str:
    """Run only Condition 4 (LLM + raw data) and keep the saved answers of Conditions 1-3."""
    with open(benchmark_json_path, "r", encoding="utf-8") as f:
        items = json.load(f)
    _check_ground_truth(items, benchmark_json_path)
    gemini = GeminiClient()
    if not gemini.is_available():
        raise SystemExit("未設定 GEMINI_API_KEY，無法執行 LLM + 原始資料。")
    with open(results_json_path, "r", encoding="utf-8") as f:
        saved = json.load(f)
    target_csv = clean_csv_path or os.path.join(PROJECT_ROOT, "data", "processed", "aqi_2026_clean.csv")
    if not os.path.exists(target_csv):
        raise SystemExit(f"找不到清洗後資料集：{target_csv}\n請先執行 `python cli.py --clean`。")
    retriever = AQIRetriever(clean_csv_path=target_csv)

    data_prompt = llm_with_data_system_instruction()
    print(f"Running Condition 4 only ({len(items)} Gemini calls, model {gemini.model}).")
    print(f"System prompt: {data_prompt}")
    res_data = run_condition_llm_with_data(gemini, retriever, items, data_prompt)

    calls_failed = sum(1 for r in res_data if r.get("error_type") == "LLM_CALL_FAILED")
    saved["results"]["llm_with_data"] = res_data
    saved.setdefault("metadata", {}).update({
        "gemini_model": f"`{gemini.model}`",
        "llm_with_data_status": f"已執行（實際呼叫 Gemini，{calls_failed} 題 API 呼叫失敗）",
        "llm_with_data_prompt": data_prompt,
        "llm_with_data_run_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    })
    with open(results_json_path, "w", encoding="utf-8") as f:
        json.dump(saved, f, ensure_ascii=False, indent=2)
    return rescore_benchmark(benchmark_json_path, results_json_path, output_report_path, clean_csv_path)


def rescore_benchmark(
    benchmark_json_path: str,
    results_json_path: str,
    output_report_path: Optional[str] = None,
    clean_csv_path: Optional[str] = None,
) -> str:
    """Re-score saved answers with the current ground truth and scoring rules, without calling Gemini.

    LLM-only and Agent answers are taken from the results file. For result files written before
    agent observations were stored, the deterministic parts (intent, stations, abstention) are
    recomputed with the tools-only agent, and the saved answer text and Evidence Guard rates are kept.
    """
    with open(benchmark_json_path, "r", encoding="utf-8") as f:
        items = json.load(f)
    _check_ground_truth(items, benchmark_json_path)
    with open(results_json_path, "r", encoding="utf-8") as f:
        saved = json.load(f)
    by_id = {it["id"]: it for it in items}
    saved_results = saved["results"]

    tools_agent: Optional[TaiwanAQIEvidenceAgent] = None

    def observation(rec: Dict[str, Any]) -> Dict[str, Any]:
        nonlocal tools_agent
        if "retrieved_stations" in rec:
            return {k: rec[k] for k in (
                "is_abstention", "abstention_reason", "intent", "retrieved_stations",
                "answer_text", "provenance_fidelity", "unsupported_claim_rate",
            )}
        if tools_agent is None:
            target_csv = clean_csv_path or os.path.join(PROJECT_ROOT, "data", "processed", "aqi_2026_clean.csv")
            print(f"Older results file: recomputing intent/stations with the tools-only agent ({target_csv})...")
            tools_agent = TaiwanAQIEvidenceAgent(
                AQIRetriever(clean_csv_path=target_csv), gemini_client=GeminiClient(api_key="")
            )
        obs = agent_observation(tools_agent.answer(by_id[rec["id"]]["query"]))
        obs["answer_text"] = rec.get("answer_text", obs["answer_text"])
        obs["provenance_fidelity"] = rec.get("provenance_fidelity", obs["provenance_fidelity"])
        obs["unsupported_claim_rate"] = rec.get("unsupported_claim_rate", obs["unsupported_claim_rate"])
        return obs

    res_llm = None
    if saved_results.get("llm_only") is not None:
        res_llm = []
        for rec in saved_results["llm_only"]:
            new = score_llm_response(by_id[rec["id"]], rec.get("answer_text"))
            new["answer_text"] = rec.get("answer_text")
            res_llm.append(new)
    res_tools = [score_agent_observation(by_id[r["id"]], observation(r)) for r in saved_results["deterministic_tools"]]
    res_agent = [score_agent_observation(by_id[r["id"]], observation(r)) for r in saved_results["evidence_agent"]]
    res_data = None
    if saved_results.get("llm_with_data") is not None:
        res_data = []
        for rec in saved_results["llm_with_data"]:
            new = score_llm_response(
                by_id[rec["id"]], rec.get("answer_text"), extra_supported=rec.get("context_values", [])
            )
            new.update({k: rec.get(k) for k in ("answer_text", "context_record_count", "context_values")})
            res_data.append(new)

    metadata = dict(saved.get("metadata", {}))
    metadata["rescored_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    report = _write_outputs(
        res_llm, res_tools, res_agent, metadata, output_report_path, results_json_path, items, res_data
    )
    print(f"Re-scored {results_json_path} without new API calls.")
    if output_report_path:
        print(f"Report saved to: {output_report_path}")
    return report


if __name__ == "__main__":
    benchmark_file = os.path.join(PROJECT_ROOT, "benchmark", "questions.json")
    report_file = os.path.join(PROJECT_ROOT, "benchmark", "evaluation_report.md")
    clean_csv = os.path.join(PROJECT_ROOT, "data", "processed", "aqi_2026_clean.csv")
    run_benchmark_evaluation(benchmark_file, clean_csv, report_file)
