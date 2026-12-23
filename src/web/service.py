"""Shared web service layer for both local HTTP server and Vercel serverless functions."""
import os
import threading
from typing import Any, Dict, List, Optional

from src.agent.pipeline import TaiwanAQIEvidenceAgent
from src.retrieval.retriever import AQIRetriever
from src.retrieval.stations import TAIWAN_AQI_STATIONS

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DEFAULT_CLEAN_CSV = os.path.join(PROJECT_ROOT, "data", "processed", "aqi_2026_clean.csv")

_LOCK = threading.Lock()
_AGENT_INSTANCE: Optional[TaiwanAQIEvidenceAgent] = None
_DATA_SOURCE_INFO: Dict[str, Any] = {}


def _build_fallback_records() -> List[Dict[str, Any]]:
    """Compact fallback records if full CSV is unavailable (e.g. lightweight cloud test)."""
    return [
        {"site_id": 32, "site_name": "西屯", "county": "臺中市", "aqi": 45, "pollutant": "PM2.5", "pm2_5": 12.0, "pm10": 30.0, "so2": 1.5, "o3_8hr": 0.03, "no2": 15.0, "data_creation_date": "2026-03-01 08:00"},
        {"site_id": 32, "site_name": "西屯", "county": "臺中市", "aqi": 55, "pollutant": "PM2.5", "pm2_5": 16.0, "pm10": 35.0, "so2": 1.6, "o3_8hr": 0.04, "no2": 18.0, "data_creation_date": "2026-03-01 09:00"},
        {"site_id": 32, "site_name": "西屯", "county": "臺中市", "aqi": 75, "pollutant": "PM2.5", "pm2_5": 25.0, "pm10": 45.0, "so2": 2.0, "o3_8hr": 0.05, "no2": 22.0, "data_creation_date": "2026-03-01 10:00"},
        {"site_id": 31, "site_name": "忠明", "county": "臺中市", "aqi": 80, "pollutant": "PM2.5", "pm2_5": 28.0, "pm10": 50.0, "so2": 2.5, "o3_8hr": 0.05, "no2": 25.0, "data_creation_date": "2026-03-01 08:00"},
        {"site_id": 31, "site_name": "忠明", "county": "臺中市", "aqi": 85, "pollutant": "PM2.5", "pm2_5": 30.0, "pm10": 55.0, "so2": 2.8, "o3_8hr": 0.06, "no2": 26.0, "data_creation_date": "2026-03-01 09:00"},
        {"site_id": 31, "site_name": "忠明", "county": "臺中市", "aqi": 90, "pollutant": "PM2.5", "pm2_5": 32.0, "pm10": 60.0, "so2": 3.0, "o3_8hr": 0.06, "no2": 28.0, "data_creation_date": "2026-03-01 10:00"},
    ]


def get_agent(csv_path: Optional[str] = None) -> TaiwanAQIEvidenceAgent:
    """Return cached singleton TaiwanAQIEvidenceAgent."""
    global _AGENT_INSTANCE, _DATA_SOURCE_INFO
    with _LOCK:
        if _AGENT_INSTANCE is not None:
            return _AGENT_INSTANCE

        target_csv = csv_path or os.environ.get("AQI_CSV_PATH") or DEFAULT_CLEAN_CSV
        if os.path.exists(target_csv):
            retriever = AQIRetriever(clean_csv_path=target_csv)
            mode = "full_csv"
            source_name = os.path.basename(target_csv)
        else:
            retriever = AQIRetriever(records=_build_fallback_records())
            mode = "sample_fixture"
            source_name = "sample_fixture"

        agent = TaiwanAQIEvidenceAgent(retriever)
        records = retriever._records
        timestamps = [r.timestamp for r in records if r.timestamp]
        _DATA_SOURCE_INFO = {
            "mode": mode,
            "source_name": source_name,
            "total_records": len(records),
            "min_timestamp": min(timestamps) if timestamps else None,
            "max_timestamp": max(timestamps) if timestamps else None,
            "stations_count": len(TAIWAN_AQI_STATIONS),
            "gemini_available": agent.gemini_client.is_available(),
            "gemini_model": agent.gemini_client.model,
        }
        _AGENT_INSTANCE = agent
        return _AGENT_INSTANCE


def get_health_status() -> Dict[str, Any]:
    """Return service health and dataset metadata."""
    get_agent()
    return {"ok": True, **_DATA_SOURCE_INFO}


def get_stations_catalog() -> Dict[str, Any]:
    """Return sorted MOENV station catalog for UI selectors."""
    stations = [
        {
            "site_id": st.site_id,
            "site_name": st.site_name,
            "site_eng_name": st.site_eng_name,
            "county": st.county,
            "lat": st.lat,
            "lon": st.lon,
            "site_type": st.site_type,
        }
        for st in sorted(TAIWAN_AQI_STATIONS.values(), key=lambda s: s.site_id)
    ]
    return {"stations": stations, "count": len(stations)}


def run_agent_query(query: str, max_records_preview: int = 200) -> Dict[str, Any]:
    """Execute an AQI evidence query and format JSON response payload."""
    clean_query = (query or "").strip()
    if not clean_query:
        return {"error": "請輸入查詢問題。"}

    agent = get_agent()
    resp = agent.answer(clean_query)

    records_payload: List[Dict[str, Any]] = []
    total_records = 0
    if resp.retrieval_result:
        total_records = len(resp.retrieval_result.records)
        for r in resp.retrieval_result.records[:max_records_preview]:
            records_payload.append({
                "site_id": r.site_id,
                "site_name": r.site_name,
                "county": r.county,
                "timestamp": r.timestamp,
                "aqi": r.aqi,
                "pollutant": r.pollutant,
                "pm2_5": r.pm2_5,
                "pm10": r.pm10,
                "o3": r.o3,
                "o3_8hr": r.o3_8hr,
                "so2": r.so2,
                "co": r.co,
                "no2": r.no2,
                "wind_speed": r.wind_speed,
                "wind_direction": r.wind_direction,
                "record_key": r.record_key,
                "source_file": r.source_file,
            })

    guard_payload = None
    if resp.evidence_guard:
        guard_payload = {
            "is_fully_supported": resp.evidence_guard.is_fully_supported,
            "verified_numbers_count": resp.evidence_guard.verified_numbers_count,
            "unsupported_numbers_count": resp.evidence_guard.unsupported_numbers_count,
            "provenance_fidelity": resp.evidence_guard.provenance_fidelity,
            "unsupported_values": resp.evidence_guard.unsupported_values,
        }

    return {
        "query": resp.query,
        "final_text": resp.final_text,
        "is_abstention": resp.is_abstention,
        "abstention_reason": resp.abstention_reason,
        "intent": resp.query_plan.intent,
        "pollutant": resp.query_plan.pollutant,
        "stations": [
            {
                "site_id": s.site_id,
                "site_name": s.site_name,
                "county": s.county,
            }
            for s in resp.query_plan.resolved_stations
        ],
        "t_start": resp.query_plan.t_start,
        "t_end": resp.query_plan.t_end,
        "evidence_guard": guard_payload,
        "generation": resp.generation,
        "records": records_payload,
        "total_records": total_records,
        "trace": resp.trace,
    }
