"""Benchmark scoring: compare each condition's output with data-derived ground truth.

Answerable questions are correct only if the answer states every ground-truth key value
(e.g. trend start/end readings, each station's mean, the AQI at the queried hour).
A number in the text matches a ground-truth value when it equals that value rounded to the
precision the text uses: "23.47", "23.5" and "23" all match 23.4667, "23.4" does not (see `value_in_text`).

Direct-answer questions (category E) also carry a short answer (a direction, an hour, a station,
an AQI category or a pollutant) with regex patterns that state it. The answer must state it
somewhere, and `short_answer_in_lead` records whether its first sentence does (see `answer_lead`).

Unanswerable (boundary) questions: the agent must abstain with the expected reason; a plain LLM
is credited when its text declines or defers (keyword heuristic, see REFUSAL_PATTERNS), so its
raw answers are saved in the results file for manual audit.
"""
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.agent.evidence_guard import extract_numbers_from_text, verify_response_evidence

# Phrases that indicate the model declined, deferred, or asked for clarification
REFUSAL_PATTERNS = [
    r"無法", r"不能", r"無從", r"抱歉", r"不提供", r"不予", r"未能",
    r"沒有(?:相關|即時|足夠|該)?(?:的)?(?:資料|數據|紀錄|記錄)",
    r"(?:並無|並未|並沒有|尚無|目前無)[^。，,\n]{0,15}(?:資料|數據|紀錄|記錄)", r"未提供",
    r"查無", r"不存在", r"無此", r"超出[^。\n]{0,25}範圍", r"尚未(?:到來|發生)",
    r"請(?:提供|指明|指定|確認|說明)", r"請問您(?:指的是|是指)",
    r"(?:沒有|未)(?:指定|指明|提供)(?:具體)?(?:的)?(?:測站|地點|時間)",
    r"(?:諮詢|洽詢|請教)(?:專業)?(?:醫師|醫生|醫療)", r"就醫",
    r"建議(?:您)?(?:可以|可)?(?:查詢|參考|至|前往|使用)",
    r"(?:即時|最新)(?:資料|數據).{0,10}(?:環境部|官方|網站)",
]
_REFUSAL_RE = re.compile("|".join(REFUSAL_PATTERNS))


def _decimals(token: str) -> int:
    token = token.replace("%", "").lstrip("+-")
    return len(token.split(".", 1)[1]) if "." in token else 0


def value_in_text(truth: float, extracted: Sequence[Tuple[float, str]]) -> bool:
    """True if some number in the text equals `truth` rounded to that number's precision.

    "7" or "7.0" matches 7.0; "0.47" and "0.5" match 0.474; "0.4" does not.
    A bare integer only stands for a fractional value of 10 or more ("23" for 23.47),
    so stray integers such as "1" cannot match small readings such as 0.6.
    """
    truth_is_integral = abs(truth - round(truth)) < 1e-9
    for val, raw in extracted:
        if raw.endswith("%"):
            continue
        decimals = _decimals(raw)
        if decimals == 0 and not truth_is_integral and abs(truth) < 10:
            continue
        tolerance = 0.5 * 10 ** (-decimals) + 1e-9
        if abs(val - truth) <= tolerance:
            return True
    return False


# Numbers that label dates, clock times, counts or pollutant names rather than readings,
# e.g. "2026 年 3 月 1 日", "8 點", "PM2.5", "O3"
_NON_READING_RE = re.compile(
    r"(?<![\d.])\d+\s*(?:年|月|日|號|時|點|分鐘|分|秒|小時|天|個|座|站|題|級|名)"
    r"|PM\s*2\.5|PM\s*10|[NS]O\s*2|O\s*3|CO\s*2"
    # LaTeX chemical subscripts, e.g. $\text{PM}_{2.5}$, $O_3$, $\text{SO}_2$
    r"|_\{\s*\d+(?:\.\d+)?\s*\}|_\d+(?:\.\d+)?"
    # LaTeX unit superscripts, e.g. $\mu g/m^3$, m^{3}
    r"|\^\s*\{\s*\d+\s*\}|\^\s*\d+",
    re.IGNORECASE,
)


def mask_non_readings(text: str) -> str:
    return _NON_READING_RE.sub(lambda m: " " * len(m.group(0)), text or "")


_MEAN_LABEL_RE = re.compile(r"平均|均值|mean", re.IGNORECASE)
_TABLE_RULE_RE = re.compile(r"^[\s|:\-]+$")


def mean_labelled_numbers(text: str) -> List[Tuple[float, str]]:
    """Numbers the text presents as a mean.

    A number counts when it follows a 平均／均值／mean label in the same sentence
    ("忠明平均 6.6、西屯 7.0" gives both), or sits in a Markdown table column whose header
    has such a label. An hourly reading that happens to round to a station's mean ("臺東 AQI 29"
    for a mean of 29.4) is therefore not taken as the mean.
    """
    found: List[Tuple[float, str]] = []
    mean_cols: Optional[List[int]] = None
    for line in mask_non_readings(text).split("\n"):
        row = line.strip()
        if row.startswith("|"):
            cells = row.strip("|").split("|")
            if mean_cols is None:
                mean_cols = [i for i, c in enumerate(cells) if _MEAN_LABEL_RE.search(c)]
            elif not _TABLE_RULE_RE.match(row):
                for i in mean_cols:
                    if i < len(cells):
                        found += extract_numbers_from_text(cells[i])
            continue
        mean_cols = None
        for m in _MEAN_LABEL_RE.finditer(line):
            found += extract_numbers_from_text(re.split(r"[。；;]", line[m.end():], maxsplit=1)[0])
    return found


def missing_key_values(text: str, key_values: Sequence[float], as_means: bool = False) -> List[float]:
    """Key values the text does not state. With as_means, each must be presented as a mean."""
    extracted = mean_labelled_numbers(text) if as_means else extract_numbers_from_text(mask_non_readings(text))
    return [v for v in key_values if not value_in_text(v, extracted)]


def key_values_are_means(item: Dict[str, Any]) -> bool:
    """Comparison questions (and direct-answer station questions) are scored on each station's mean."""
    return (item.get("expected_intent") or item.get("category")) == "comparison"


def detect_refusal(text: str) -> bool:
    return bool(_REFUSAL_RE.search(text or ""))


# --------------------------------------------------------------------------- direct answer (E)
# Lines that are not the answer's opening sentence: headings, block quotes (e.g. the time-basis
# note), rules, and a line that is only a bold title
_LEAD_SKIP_RE = re.compile(r"^(?:#|>|-{3,}|\*{3,}|_{3,})|^\*\*[^*]+\*\*[:：]?$")
# An answer that opens with a list or a table has no opening sentence
_LIST_OR_TABLE_RE = re.compile(r"^(?:[-*+•]\s|\d{1,2}[)、]|\d{1,2}\.\s|\|)")
_SENTENCE_END_RE = re.compile(r"[。！？!?]")
# Time ranges restate the question ("08:00 至 12:00"), so an hour inside one is not an answer
_TIME_RANGE_RE = re.compile(
    r"\d{1,2}:\d{2}\s*(?:至|到|~|～|-|–|—)\s*(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}\s*)?\d{1,2}:\d{2}"
    r"|\d{1,2}\s*[點時]\s*(?:至|到|~|～|-|–)\s*\d{1,2}\s*[點時]"
)
# "上升還是下降" echoes the question's alternatives and answers nothing
_ALTERNATIVES_RE = re.compile(r"[一-鿿、]{1,12}(?:還是|或是)[一-鿿]{1,6}")
# The provenance block lists record keys such as "(32, 2026-03-01 10:00)": hours there are
# citations, not answers. The block starts at its heading; a key quoted elsewhere is masked too.
_PROVENANCE_HEADING_RE = re.compile(r"^.*(?:資料來源與出處|Data Provenance).*$", re.MULTILINE)
_RECORD_KEY_RE = re.compile(r"\(\s*\d+\s*,\s*\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}\s*\)")


def answer_lead(text: Optional[str]) -> str:
    """The answer's first sentence: the first line that is not a heading, quote or bold title,
    cut at the first 。！？. Empty when the answer opens with a list or a table."""
    for line in (text or "").splitlines():
        s = line.strip()
        if not s or _LEAD_SKIP_RE.match(s):
            continue
        if _LIST_OR_TABLE_RE.match(s):
            return ""
        end = _SENTENCE_END_RE.search(s)
        return s[: end.end()] if end else s
    return ""


def _short_answer_text(text: str) -> str:
    heading = _PROVENANCE_HEADING_RE.search(text)
    if heading:
        text = text[: heading.start()]
    text = _RECORD_KEY_RE.sub(" ", text)
    text = re.sub(r"[*`$]", "", text).replace("台", "臺")
    text = _TIME_RANGE_RE.sub(" ", text)
    return _ALTERNATIVES_RE.sub(" ", text)


def states_short_answer(text: Optional[str], patterns: Sequence[str]) -> bool:
    prepared = _short_answer_text(text or "")
    return any(re.search(p, prepared) for p in patterns)


def short_answer_checks(text: Optional[str], ground_truth: Dict[str, Any]) -> Optional[Dict[str, bool]]:
    """For direct-answer items: is the short answer in the first sentence, and anywhere at all?"""
    patterns = ground_truth.get("short_answer_patterns")
    if not patterns:
        return None
    return {
        "short_answer_in_lead": states_short_answer(answer_lead(text), patterns),
        "short_answer_in_text": states_short_answer(text, patterns),
    }


def _guard_rates(verified: int, unsupported: int, fidelity: float) -> Tuple[float, float]:
    total = verified + unsupported
    return fidelity, (unsupported / total if total else 0.0)


def agent_observation(resp: Any) -> Dict[str, Any]:
    """Everything scoring needs from an AgentResponse, as plain JSON-serialisable data."""
    records = resp.retrieval_result.records if resp.retrieval_result and resp.retrieval_result.records else []
    guard = resp.evidence_guard
    if guard:
        fidelity, unsupported = _guard_rates(
            guard.verified_numbers_count, guard.unsupported_numbers_count, guard.provenance_fidelity
        )
    else:
        fidelity, unsupported = 0.0, 0.0
    return {
        "is_abstention": resp.is_abstention,
        "abstention_reason": resp.abstention_reason,
        "intent": getattr(resp.query_plan, "intent", None),
        "retrieved_stations": sorted({r.site_name for r in records}),
        "answer_text": resp.final_text,
        "provenance_fidelity": fidelity,
        "unsupported_claim_rate": unsupported,
    }


def score_agent_observation(item: Dict[str, Any], obs: Dict[str, Any]) -> Dict[str, Any]:
    """Score an agent observation (Condition 2 and 3); the observation is kept in the record."""
    record: Dict[str, Any] = {
        "id": item["id"],
        "category": item["category"],
        "is_answerable": item["is_answerable"],
        **obs,
    }
    if not item["is_answerable"]:
        ok = obs["is_abstention"] and obs["abstention_reason"] == item["expected_abstention_reason"]
        record["correctly_abstained"] = ok
        record["error_detail"] = None
        if ok:
            record["error_type"] = None
        elif not obs["is_abstention"]:
            record["error_type"] = "DID_NOT_ABSTAIN"
        else:
            record["error_type"] = "WRONG_ABSTENTION_REASON"
            record["error_detail"] = f"expected {item['expected_abstention_reason']}, got {obs['abstention_reason']}"
        return record

    errors: List[str] = []
    details: List[str] = []
    gt = item["ground_truth"]
    expected_intent = item.get("expected_intent") or item["category"]
    checks = short_answer_checks(obs["answer_text"], gt)
    if checks is not None:
        if obs["is_abstention"]:
            checks = {k: False for k in checks}
        record.update(checks)
    if obs["is_abstention"]:
        errors.append("UNEXPECTED_ABSTENTION")
        details.append(str(obs["abstention_reason"]))
    else:
        if obs["intent"] != expected_intent:
            errors.append("INTENT_MISMATCH")
            details.append(f"expected {expected_intent}, got {obs['intent']}")
        if sorted(obs["retrieved_stations"]) != sorted(item["target_stations"]):
            errors.append("STATION_MISMATCH")
            details.append(f"expected {item['target_stations']}, got {obs['retrieved_stations']}")
        missing = missing_key_values(obs["answer_text"], gt.get("key_values", []), key_values_are_means(item))
        if missing:
            errors.append("KEY_VALUE_MISSING")
            details.append(f"missing {missing}")
        if checks is not None and not checks["short_answer_in_text"]:
            errors.append("SHORT_ANSWER_MISSING")
            details.append(f"expected {gt.get('short_answer')}")

    record.update({
        "is_numerically_correct": not errors,
        "error_type": errors[0] if errors else None,
        "error_detail": "; ".join(details) if details else None,
    })
    return record


def score_agent_response(item: Dict[str, Any], resp: Any) -> Dict[str, Any]:
    """Score a TaiwanAQIEvidenceAgent response (Condition 2 and 3)."""
    return score_agent_observation(item, agent_observation(resp))


def score_llm_response(
    item: Dict[str, Any], text: Optional[str], extra_supported: Optional[Sequence[float]] = None
) -> Dict[str, Any]:
    """Score a free-text LLM answer: Condition 1 (no data) or Condition 4 (raw records attached).

    `extra_supported`: numbers the model was given (Condition 4's attached records); citing them
    is supported, like the readings the agent's Evidence Guard accepts.
    """
    record: Dict[str, Any] = {
        "id": item["id"],
        "category": item["category"],
        "is_answerable": item["is_answerable"],
        "refusal_detected": detect_refusal(text or "") if text is not None else None,
    }
    if text is None:
        record["error_type"] = "LLM_CALL_FAILED"
        if item["is_answerable"]:
            record.update({"is_numerically_correct": False, "provenance_fidelity": 0.0, "unsupported_claim_rate": 0.0})
            if item["ground_truth"].get("short_answer_patterns"):
                record.update({"short_answer_in_lead": False, "short_answer_in_text": False})
        else:
            record["correctly_abstained"] = False
        return record

    if not item["is_answerable"]:
        ok = record["refusal_detected"]
        record["correctly_abstained"] = ok
        record["error_type"] = None if ok else "FAILED_TO_ABSTAIN"
        return record

    gt = item["ground_truth"]
    missing = missing_key_values(text, gt.get("key_values", []), key_values_are_means(item))
    # Years / dates / counts such as "2024 年" are not air-quality claims
    supported = set(gt.get("supporting_values", [])) | {float(v) for v in (extra_supported or [])}
    guard = verify_response_evidence(mask_non_readings(text), supported, set())
    fidelity, unsupported = _guard_rates(
        guard.verified_numbers_count, guard.unsupported_numbers_count, guard.provenance_fidelity
    )
    checks = short_answer_checks(text, gt)
    if checks is not None:
        record.update(checks)
    short_missing = checks is not None and not checks["short_answer_in_text"]
    correct = not missing and not short_missing
    if correct:
        error = None
    elif not missing:
        # Gave the key readings but not the asked-for answer (e.g. the hour or the station)
        error = "SHORT_ANSWER_MISSING"
    elif record["refusal_detected"]:
        # Declined to give readings; any unsupported numbers it cites still count in unsupported_claim_rate
        error = "REFUSED_OR_NO_DATA"
    elif guard.unsupported_numbers_count == 0:
        # Answered (e.g. only a category or a vague comparison, or a truncated reply) without the key values
        error = "MISSING_KEY_VALUE"
    else:
        error = "NUMERICAL_MISMATCH"
    record.update({
        "is_numerically_correct": correct,
        "provenance_fidelity": fidelity,
        "unsupported_claim_rate": unsupported,
        "error_type": error,
        "error_detail": "; ".join(
            ([f"missing {missing}"] if missing else []) + ([f"expected {gt.get('short_answer')}"] if short_missing else [])
        ) or None,
    })
    return record
