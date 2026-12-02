"""Evidence Guard module.
Cross-references every numerical claim in agent response drafts against retrieved data and analytics findings.
Blocks or qualifies hallucinated and unsupported claims.
"""
import re
from dataclasses import dataclass, field
from typing import List, Optional, Set, Tuple

@dataclass
class VerifiedClaim:
    claim_text: str
    station_name: str
    site_id: int
    timestamp: str
    record_key: str
    pollutant: str
    value: float

@dataclass
class EvidenceGuardResult:
    is_fully_supported: bool
    verified_numbers_count: int
    unsupported_numbers_count: int
    provenance_fidelity: float  # Supported / Total numbers
    unsupported_values: List[float]
    sanitized_text: str
    guard_logs: List[str] = field(default_factory=list)

# Standard numbers permitted in prose (years, standard hours, weights, AQI breakpoints, tolerances)
STANDARD_ALLOWED_NUMBERS: Set[float] = {
    2026.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0, 24.0,
    0.0, 0.5, 50.0, 100.0, 150.0, 200.0, 300.0, 400.0, 500.0,
}

UNSUPPORTED_ANNOTATION = "[⚠️此數值缺乏原始觀測證據支持]"

# Patterns for non-measurement calendar/clock expressions whose digits should not be checked as pollutant values
_DATETIME_MASK_PATTERNS = (
    # ISO / slash dates with optional time: 2026-05-15, 2026-05-15 14:30, 2026/05/15T14:30:00
    re.compile(r"(?<!\d)\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[T\s]\d{1,2}:\d{2}(?::\d{2})?)?(?!\d)"),
    # Standalone clock time: 14:30 or 14:30:00
    re.compile(r"(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?!\d)"),
    # Chinese calendar dates: 2026年5月15日, 5月15日
    re.compile(r"(?<!\d)(?:\d{4}年)?\d{1,2}月\d{1,2}[日號](?!\d)"),
    # Chinese clock time: 14時, 14時30分
    re.compile(r"(?<!\d)\d{1,2}時(?:\d{1,2}分)?(?!\d)"),
)


def _mask_datetime_spans(text: str) -> str:
    """Replace date/time substrings with equal-length spaces so character offsets stay aligned."""
    chars = list(text)
    for pat in _DATETIME_MASK_PATTERNS:
        for m in pat.finditer(text):
            for idx in range(m.start(), m.end()):
                chars[idx] = " "
    return "".join(chars)


def _extract_number_spans(text: str) -> List[Tuple[float, str, int, int]]:
    """Extract numeric occurrences with their exact (start, end) character spans."""
    masked_text = _mask_datetime_spans(text)
    # Matches integers and floats, handles optional % sign
    pattern = r"(?<![A-Za-z0-9_])[-+]?\d+(?:\.\d+)?%?"
    matches = re.finditer(pattern, masked_text)
    extracted: List[Tuple[float, str, int, int]] = []

    for m in matches:
        raw_token = m.group(0)
        start_pos = m.start()
        end_pos = m.end()
        # Skip markdown bullet numbers like "1." at start of line
        if start_pos == 0 or text[start_pos - 1] == "\n":
            if end_pos < len(text) and text[end_pos] == ".":
                continue

        clean_token = raw_token.replace("%", "").strip()
        try:
            val = float(clean_token)
            extracted.append((val, raw_token, start_pos, end_pos))
        except ValueError:
            continue

    return extracted


def extract_numbers_from_text(text: str) -> List[Tuple[float, str]]:
    """Extract all numeric occurrences (integers, floats, percentages) from text."""
    return [(val, raw_token) for val, raw_token, _, _ in _extract_number_spans(text)]


def verify_response_evidence(
    text: str,
    known_numeric_values: Set[float],
    known_site_ids: Set[int],
    tolerance: float = 0.05
) -> EvidenceGuardResult:
    """Verify that every number cited in text is grounded in known deterministic data."""
    extracted = _extract_number_spans(text)

    # Combined ground truth set
    valid_numbers = set(known_numeric_values)
    valid_numbers.update(float(sid) for sid in known_site_ids)
    valid_numbers.update(STANDARD_ALLOWED_NUMBERS)

    supported_count = 0
    unsupported_values: List[float] = []
    unsupported_spans: List[Tuple[int, int, str]] = []
    guard_logs: List[str] = []

    for val, raw_str, start_pos, end_pos in extracted:
        is_matched = any(abs(val - target) <= tolerance for target in valid_numbers)

        if is_matched:
            supported_count += 1
        else:
            unsupported_values.append(val)
            unsupported_spans.append((start_pos, end_pos, raw_str))
            guard_logs.append(f"UNSUPPORTED_NUMERIC_CLAIM: 文本中出現未經驗證之數值 {val} (字串: '{raw_str}')")

    if unsupported_spans:
        parts: List[str] = []
        last_idx = 0
        for start_pos, end_pos, raw_str in unsupported_spans:
            parts.append(text[last_idx:start_pos])
            parts.append(f"{raw_str} {UNSUPPORTED_ANNOTATION}")
            last_idx = end_pos
        parts.append(text[last_idx:])
        sanitized = "".join(parts)
    else:
        sanitized = text

    total = len(extracted)
    fidelity = round(supported_count / max(total, 1), 4)
    is_fully_supported = len(unsupported_values) == 0

    return EvidenceGuardResult(
        is_fully_supported=is_fully_supported,
        verified_numbers_count=supported_count,
        unsupported_numbers_count=len(unsupported_values),
        provenance_fidelity=fidelity,
        unsupported_values=unsupported_values,
        sanitized_text=sanitized,
        guard_logs=guard_logs
    )
