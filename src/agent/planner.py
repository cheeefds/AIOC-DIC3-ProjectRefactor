"""Task Planner and Intent Parser for Taiwan AQI Queries.
Parses natural-language user queries into structured execution plans.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from src.retrieval.station_resolver import (
    clean_location_query,
    find_county_mentions,
    resolve_station,
    station_name_forms,
    suggest_similar_stations,
)
from src.retrieval.stations import TAIWAN_AQI_STATIONS, StationMetadata
from src.domain.guardrails import check_guardrails

@dataclass
class QueryPlan:
    query: str
    intent: str  # "trend", "comparison", "interpretation", "blocked_medical", "blocked_causal", "unsupported", "clarification_needed"
    pollutant: str  # "pm2_5", "aqi", "o3", "pm10", "so2", "co", "no2"
    location_strings: List[str]
    resolved_stations: List[StationMetadata]
    candidate_stations: List[StationMetadata]
    t_start: Optional[str]
    t_end: Optional[str]
    needs_clarification: bool
    is_blocked: bool
    policy_response: Optional[str]
    baseline_requested: bool
    notes: List[str] = field(default_factory=list)
    # Set when the time window came from a relative word such as 今天/昨天/前天
    relative_day: Optional[str] = None
    # The date that 今天 stood for when relative_day was resolved (YYYY-MM-DD)
    reference_date: Optional[str] = None
    # Example rephrasing shown when the query names no date (see _date_clarification_hint)
    time_hint: Optional[str] = None
    # A word such as 每天/每一天 asking for a cross-day statistic, which is not supported
    recurring_word: Optional[str] = None

def extract_pollutant(text: str) -> str:
    """Identify target pollutant from query text, defaulting to aqi or pm2_5."""
    t = text.lower()
    if "pm2.5" in t or "pm25" in t or "細懸浮" in t or "微粒" in t:
        return "pm2_5"
    if "pm10" in t or "懸浮微粒" in t:
        return "pm10"
    if "臭氧" in t or "o3" in t:
        return "o3"
    if "二氧化硫" in t or "so2" in t:
        return "so2"
    if "一氧化碳" in t or "co" in t:
        return "co"
    if "二氧化氮" in t or "no2" in t:
        return "no2"
    if "aqi" in t or "空氣品質指標" in t or "空品" in t:
        return "aqi"
    return "pm2_5"  # default pollutant

TAIWAN_TZ = timezone(timedelta(hours=8))

# Relative day words and how many days before 今天 they mean (checked in this order)
_RELATIVE_DAYS: Tuple[Tuple[str, int], ...] = (
    ("前天", 2), ("昨天", 1), ("昨日", 1), ("今天", 0), ("今日", 0),
)
# Part-of-day words narrow a relative day to a sub-window
_DAY_PARTS: Tuple[Tuple[Tuple[str, ...], str, str], ...] = (
    (("上午", "早上"), "06:00", "12:00"),
    (("下午",), "12:00", "18:00"),
    (("晚上", "夜間"), "18:00", "23:00"),
)


def taiwan_today() -> str:
    return datetime.now(TAIWAN_TZ).strftime("%Y-%m-%d")


def find_relative_day(text: str) -> Optional[Tuple[str, int]]:
    """Return (word, days_back) for the first relative day word in the text, e.g. ("昨天", 1)."""
    for word, days_back in _RELATIVE_DAYS:
        if word in text:
            return word, days_back
    return None


def _relative_time_window(text: str, reference_date: str) -> Optional[Tuple[str, str]]:
    rel = find_relative_day(text)
    if rel is None:
        return None
    day = (datetime.strptime(reference_date, "%Y-%m-%d") - timedelta(days=rel[1])).strftime("%Y-%m-%d")
    for words, start, end in _DAY_PARTS:
        if any(w in text for w in words):
            return f"{day} {start}", f"{day} {end}"
    return f"{day} 00:00", f"{day} 23:59"


def extract_time_window(text: str, reference_date: Optional[str] = None) -> Tuple[Optional[str], Optional[str]]:
    """Extract explicit date/time intervals from query text.

    Relative words (今天/昨天/前天, optionally with 上午/下午/晚上) count back from
    `reference_date` (YYYY-MM-DD), which defaults to today's date in Taiwan.
    """
    # Look for dates like 2026-03-01, 2026/03/01, optionally followed by HH:MM
    # Example: 2026-03-01 08:00 至 2026-03-01 12:00, or 2026-10-25 10:00 到 14:00
    date_matches = re.findall(r"(\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:\s+\d{1,2}:\d{2})?)", text)
    if len(date_matches) >= 2:
        t_start, t_end = date_matches[0], date_matches[1]
        if ":" not in t_start:
            t_start = f"{t_start} 00:00"
        if ":" not in t_end:
            t_end = f"{t_end} 23:59"
        return t_start, t_end
    elif len(date_matches) == 1:
        single = date_matches[0]
        if ":" in single:
            # Handle same-day end time without repeated date, e.g. "2026-10-25 10:00 到 14:00"
            same_day_end = re.search(
                rf"{re.escape(single)}\s*(?:到|至|~|～|-|—)\s*(\d{{1,2}}:\d{{2}})",
                text
            )
            if same_day_end:
                date_part = single.split()[0]
                return single, f"{date_part} {same_day_end.group(1)}"
            return single, single
        else:
            time_matches = re.findall(r"(?<!\d)(\d{1,2}:\d{2})(?!\d)", text)
            if len(time_matches) >= 2:
                return f"{single} {time_matches[0]}", f"{single} {time_matches[1]}"
            if len(time_matches) == 1:
                return f"{single} {time_matches[0]}", f"{single} {time_matches[0]}"
            return f"{single} 00:00", f"{single} 23:59"

    relative = _relative_time_window(text, reference_date or taiwan_today())
    if relative:
        return relative

    return None, None

def _is_county_prefix(name: str, text: str, other_names: List[str]) -> bool:
    """True if every mention of `name` directly precedes another station name.

    Some station names are also county/city names (桃園, 南投, 屏東...). In "桃園中壢站" or
    "南投埔里站" the first name is only the county qualifier of the station that follows it.
    """
    norm_text = text.replace("台", "臺")
    norm_name = name.replace("台", "臺")
    norm_others = [o.replace("台", "臺") for o in other_names if o != name]
    positions = [m.start() for m in re.finditer(re.escape(norm_name), norm_text)]
    if not positions or not norm_others:
        return False
    for pos in positions:
        rest = norm_text[pos + len(norm_name):]
        if rest.startswith(("縣", "市")):
            rest = rest[1:]
        if not any(rest.startswith(o) for o in norm_others):
            return False
    return True


def extract_locations(text: str) -> List[str]:
    """Extract potential station names and place names from text.

    Known names come first (a closed set: station names, the short form of names such as
    宜蘭（三星）, then county names). The 站-suffix pattern runs only when none is found; its
    fragment's start is a guess, so it is used to detect an unknown place, not to name it.
    """
    norm_text = text.replace("台", "臺")
    # Check known stations, remembering which form of the name the text used
    surface: Dict[str, str] = {}
    for st in TAIWAN_AQI_STATIONS.values():
        for form in station_name_forms(st):
            if form in norm_text:
                surface.setdefault(st.site_name, form)
                break
    forms = list(surface.values())
    # Drop county qualifiers such as 南投 in "南投埔里站" or 宜蘭 in "宜蘭三星站"
    found: List[str] = [name for name, form in surface.items() if not _is_county_prefix(form, text, forms)]

    # Check for comparison markers e.g. "A vs B", "A 和 B", "A 與 B"
    vs_match = re.search(r"([\u4e00-\u9fa5]{2,6})\s*(?:vs|和|與|跟|比較)\s*([\u4e00-\u9fa5]{2,6})", text, re.IGNORECASE)
    if vs_match:
        loc1, loc2 = vs_match.group(1), vs_match.group(2)
        loc1_clean = clean_location_query(loc1)
        loc2_clean = clean_location_query(loc2)
        if loc1_clean and loc1_clean not in found:
            found.append(loc1_clean)
        if loc2_clean and loc2_clean not in found:
            found.append(loc2_clean)

    # A county with no station named, e.g. "臺中市今天空品如何": the resolver lists its stations
    if not found:
        found.extend(find_county_mentions(text))

    # If still not found, search for patterns ending with 站 or 測站
    if not found:
        generic_matches = re.findall(r"([\u4e00-\u9fa5]{2,5}(?:測站|站))", text)
        for gm in generic_matches:
            c = clean_location_query(gm)
            if c and c not in found:
                found.append(c)

    return found

_RECURRING_WORDS = ("每天", "每日", "天天", "每一天")


def _date_clarification_hint(text: str, resolved: List[StationMetadata], reference_date: str) -> str:
    """Suggest a dated rephrasing that keeps the station and clock times the user typed."""
    station = f"{resolved[0].site_name}站" if resolved else "西屯站"
    times = [f"{int(h):02d}:{m}" for h, m in re.findall(r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)", text)]
    if len(times) >= 2:
        window = f"{reference_date} {times[0]} 至 {times[1]}"
    elif len(times) == 1:
        window = f"{reference_date} {times[0]}"
    else:
        window = f"{reference_date} 08:00 至 14:00"
    return f"請提供查詢日期或時段，例如：「{station} {window}」，或使用「今天／昨天下午」等說法（目前「今天」對應 {reference_date}）。"


def parse_query_plan(query_text: str, reference_date: Optional[str] = None) -> QueryPlan:
    """Parse query text and build QueryPlan.

    `reference_date` (YYYY-MM-DD) is the date that 今天 stands for; the agent passes the
    dataset's latest observation date. Defaults to today's date in Taiwan.
    """
    # 1. Guardrail checks
    gr = check_guardrails(query_text)
    if gr.is_blocked:
        intent = "blocked_medical" if gr.guardrail_type == "MEDICAL_DIAGNOSIS" else "blocked_causal"
        return QueryPlan(
            query=query_text,
            intent=intent,
            pollutant="aqi",
            location_strings=[],
            resolved_stations=[],
            candidate_stations=[],
            t_start=None,
            t_end=None,
            needs_clarification=False,
            is_blocked=True,
            policy_response=gr.policy_response,
            baseline_requested=False,
            notes=[f"Blocked by guardrail: {gr.guardrail_type}"]
        )

    pollutant = extract_pollutant(query_text)
    reference_date = reference_date or taiwan_today()
    t_start, t_end = extract_time_window(query_text, reference_date)
    rel = find_relative_day(query_text)
    has_explicit_date = re.search(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}", query_text) is not None
    relative_day = rel[0] if rel and not has_explicit_date else None
    loc_strings = extract_locations(query_text)

    resolved: List[StationMetadata] = []
    candidates: List[StationMetadata] = []
    needs_clarification = False
    notes: List[str] = []

    unknown_fragments: List[str] = []
    for loc in loc_strings:
        res = resolve_station(loc)
        if res.is_resolved and res.station:
            if res.station not in resolved:
                resolved.append(res.station)
        elif res.status == "UNKNOWN_LOCATION":
            # The fragment's start is a regex guess ("請查詢未知神秘" -> "詢未知神秘"): never echo it
            needs_clarification = True
            unknown_fragments.append(loc)
        else:
            needs_clarification = True
            candidates.extend(res.candidates)
            notes.append(res.message)

    if unknown_fragments or not loc_strings:
        needs_clarification = True
        notes.append("問題中有地點無法對應到任何測站" if resolved else "問題中沒有可識別的台灣空氣品質測站")
        similar: List[StationMetadata] = []
        for frag in unknown_fragments:
            for st in suggest_similar_stations(frag):
                if st not in similar and st not in resolved:
                    similar.append(st)
        if similar:
            notes.append("名稱相近的測站：" + "、".join(f"{s.county}{s.site_name}" for s in similar[:5]))

    # Determine intent
    is_comparison = len(resolved) >= 2 or any(k in query_text for k in ["比較", "誰比較", "排序", "排名", "vs", "較差", "較高"])
    is_trend = any(k in query_text for k in [
        "趨勢", "變化", "上升", "下降", "增加", "減少", "走向", "演變",
        "走勢", "平穩", "增減", "升降", "起伏", "波動",
        # Peak / low within a range needs every hour, which only the trend analysis reads
        "最高", "最低", "峰值", "高峰", "哪個小時", "幾點",
    ])
    # A trend needs a time range; a single time point is an interpretation query
    if is_trend and t_start is not None and t_start == t_end:
        is_trend = False
    baseline_req = "基準" in query_text or "持續性" in query_text or "persistence" in query_text.lower()

    if is_comparison:
        intent = "comparison"
    elif is_trend:
        intent = "trend"
    else:
        intent = "interpretation"

    # 每天/每一天 is warned about whenever it appears, with or without a date
    recurring_word = next((w for w in _RECURRING_WORDS if w in query_text), None)
    if recurring_word and t_start is not None:
        notes.append(f"目前不支援「{recurring_word}」這類跨日固定時段的統計，僅分析指定時段 {t_start} 至 {t_end}")

    # Without a date the retriever would return the station's whole history; ask instead
    time_hint = None
    if t_start is None:
        if recurring_word:
            notes.append(f"目前不支援「{recurring_word}」這類跨日固定時段的統計，請改問單一日期的時段")
        else:
            notes.append("未指定查詢日期，無法確定查詢時段")
        time_hint = _date_clarification_hint(query_text, resolved, reference_date)

    return QueryPlan(
        query=query_text,
        intent=intent,
        pollutant=pollutant,
        location_strings=loc_strings,
        resolved_stations=resolved,
        candidate_stations=candidates,
        t_start=t_start,
        t_end=t_end,
        needs_clarification=(needs_clarification and len(resolved) == 0) or t_start is None,
        is_blocked=False,
        policy_response=None,
        baseline_requested=baseline_req,
        notes=notes,
        relative_day=relative_day,
        reference_date=reference_date if relative_day else None,
        time_hint=time_hint,
        recurring_word=recurring_word,
    )
