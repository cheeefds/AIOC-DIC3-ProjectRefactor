"""Google AI Studio (Gemini API) Client module.
Zero-dependency implementation using Python standard library (urllib.request).
Loads configuration from .env and provides structured generation under constrained prompt rules.
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

def load_dotenv(env_path: Optional[str] = None) -> None:
    """Lightweight .env file loader for environment variables without third-party dependencies."""
    if env_path is None:
        project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        env_path = os.path.join(project_root, ".env")
        
    if not os.path.exists(env_path):
        return

    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if "=" in stripped:
                key, val = stripped.split("=", 1)
                key = key.strip()
                val = val.strip().strip("'\"")
                # Do not overwrite if already set in environment
                if key and key not in os.environ:
                    os.environ[key] = val

# Auto-load .env upon module import
load_dotenv()

DEFAULT_RPM = 15          # requests per minute
DEFAULT_TPM = 250_000     # tokens per minute
DEFAULT_MAX_RETRIES = 3   # retries on HTTP 429 / 503
DEFAULT_MAX_RETRY_DELAY = 60  # seconds; a longer server-requested wait (e.g. daily quota) is not worth blocking on
MAX_OUTPUT_TOKENS = 2048
RETRYABLE_HTTP_CODES = (429, 503)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (ValueError, TypeError):
        return default


class RateLimiter:
    """Sliding-window limiter for requests-per-minute and tokens-per-minute quotas.

    A limit of 0 (or below) disables that dimension. Thread-safe, so a shared
    instance can throttle concurrent web requests as well as the benchmark loop.
    """

    def __init__(
        self,
        rpm: int,
        tpm: int,
        window_seconds: float = 60.0,
        time_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ):
        self.rpm = rpm
        self.tpm = tpm
        self.window = window_seconds
        self._time = time_fn
        self._sleep = sleep_fn
        self._lock = threading.Lock()
        self._entries: List[List[float]] = []  # [timestamp, tokens]

    def _prune(self, now: float) -> None:
        cutoff = now - self.window
        self._entries = [e for e in self._entries if e[0] > cutoff]

    def _wait_seconds(self, now: float, est_tokens: int) -> float:
        """Return 0 if a request may go now, otherwise how long to wait."""
        if not self._entries:
            return 0.0
        waits: List[float] = []
        if self.rpm > 0 and len(self._entries) >= self.rpm:
            # Wait until enough old requests leave the window
            idx = len(self._entries) - self.rpm
            waits.append(self._entries[idx][0] + self.window - now)
        if self.tpm > 0:
            used = sum(e[1] for e in self._entries)
            if used + est_tokens > self.tpm:
                # Wait until enough tokens leave the window
                freed = 0.0
                for ts, tokens in self._entries:
                    freed += tokens
                    if used - freed + est_tokens <= self.tpm:
                        waits.append(ts + self.window - now)
                        break
                else:
                    waits.append(self._entries[-1][0] + self.window - now)
        return max(waits) if waits else 0.0

    def acquire(self, est_tokens: int) -> List[float]:
        """Block until the request fits the quotas; return its window entry."""
        if self.rpm <= 0 and self.tpm <= 0:
            return [self._time(), float(est_tokens)]
        while True:
            with self._lock:
                now = self._time()
                self._prune(now)
                wait = self._wait_seconds(now, est_tokens)
                if wait <= 0:
                    entry = [now, float(est_tokens)]
                    self._entries.append(entry)
                    return entry
            wait += 0.05  # small margin against clock skew with the server
            print(f"[GeminiClient] Rate limit reached, waiting {wait:.1f}s...")
            self._sleep(wait)

    def record_usage(self, entry: List[float], actual_tokens: int) -> None:
        """Replace the estimated token count with the API-reported usage."""
        with self._lock:
            entry[1] = float(actual_tokens)


_LIMITERS: Dict[Tuple[str, int, int], RateLimiter] = {}
_LIMITERS_LOCK = threading.Lock()


def get_shared_limiter(model: str, rpm: int, tpm: int) -> RateLimiter:
    """Quotas are per model, so all clients of the same model share one limiter."""
    key = (model, rpm, tpm)
    with _LIMITERS_LOCK:
        if key not in _LIMITERS:
            _LIMITERS[key] = RateLimiter(rpm=rpm, tpm=tpm)
        return _LIMITERS[key]


def parse_retry_delay(error_body: str) -> Optional[float]:
    """Extract RetryInfo.retryDelay (e.g. "23s" / "1.5s") from a Gemini error response."""
    match = re.search(r'"retryDelay"\s*:\s*"([\d.]+)s"', error_body)
    if match:
        try:
            return float(match.group(1))
        except ValueError:
            return None
    return None



def extract_response_text(resp_json: Dict[str, Any]) -> Optional[str]:
    """Return the full text of the first candidate, or None if it is unusable.

    Gemini may split one answer across several parts, so all text parts are joined
    (thought parts are skipped). An answer that did not finish normally, for example
    one cut off at the token limit, is rejected so the caller can fall back.
    """
    candidates = resp_json.get("candidates") or []
    if not candidates:
        return None
    cand = candidates[0]
    finish = cand.get("finishReason")
    if finish and finish != "STOP":
        print(f"[GeminiClient] answer not finished (finishReason={finish}); using deterministic template instead")
        return None
    parts = (cand.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    return text or None

class GeminiClient:
    """Client for Google AI Studio Gemini API."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        rpm: Optional[int] = None,
        tpm: Optional[int] = None,
        max_retries: Optional[int] = None,
        rate_limiter: Optional[RateLimiter] = None,
    ):
        self.api_key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "").strip()
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-2.5-flash-lite").strip()
        try:
            self.temperature = float(temperature or os.environ.get("GEMINI_TEMPERATURE", 0.2))
        except (ValueError, TypeError):
            self.temperature = 0.2
        self.rpm = rpm if rpm is not None else _env_int("GEMINI_RPM", DEFAULT_RPM)
        self.tpm = tpm if tpm is not None else _env_int("GEMINI_TPM", DEFAULT_TPM)
        self.max_retries = max_retries if max_retries is not None else _env_int("GEMINI_MAX_RETRIES", DEFAULT_MAX_RETRIES)
        self.max_retry_delay = _env_int("GEMINI_MAX_RETRY_DELAY", DEFAULT_MAX_RETRY_DELAY)
        self.rate_limiter = rate_limiter or get_shared_limiter(self.model, self.rpm, self.tpm)

    def is_available(self) -> bool:
        """Check if an API key is configured."""
        return bool(self.api_key and len(self.api_key) > 5)

    def _build_endpoint(self) -> str:
        """Return the Google AI Studio Gemini REST endpoint."""
        return f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"

    def _build_headers(self) -> Dict[str, str]:
        """Build HTTP headers using x-goog-api-key (supports both AQ. and AIza... keys)."""
        return {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }

    def generate(
        self,
        prompt: str,
        system_instruction: Optional[str] = None,
        timeout: int = 15
    ) -> Optional[str]:
        """Send generation request to Google AI Studio Gemini REST endpoint."""
        if not self.is_available():
            return None

        endpoint = self._build_endpoint()

        payload: Dict[str, Any] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}]
                }
            ],
            "generationConfig": {
                "temperature": self.temperature,
                "maxOutputTokens": MAX_OUTPUT_TOKENS,
            }
        }

        if system_instruction:
            payload["systemInstruction"] = {
                "parts": [{"text": system_instruction}]
            }

        data_bytes = json.dumps(payload).encode("utf-8")
        # Conservative estimate (~1 token per CJK char) until the API reports real usage
        est_tokens = len(prompt) + len(system_instruction or "") + MAX_OUTPUT_TOKENS

        for attempt in range(self.max_retries + 1):
            entry = self.rate_limiter.acquire(est_tokens)
            req = urllib.request.Request(
                endpoint,
                data=data_bytes,
                headers=self._build_headers()
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    if resp.status == 200:
                        resp_json = json.loads(resp.read().decode("utf-8"))
                        total_tokens = resp_json.get("usageMetadata", {}).get("totalTokenCount")
                        if isinstance(total_tokens, int):
                            self.rate_limiter.record_usage(entry, total_tokens)
                        return extract_response_text(resp_json)
                return None
            except urllib.error.HTTPError as e:
                err_msg = e.read().decode("utf-8", errors="replace")
                if e.code in RETRYABLE_HTTP_CODES and attempt < self.max_retries:
                    delay = parse_retry_delay(err_msg) or min(5.0 * (2 ** attempt), 60.0)
                    if delay > self.max_retry_delay:
                        # Usually the per-day quota: waiting hours would hang the request, so fall back now.
                        print(
                            f"[GeminiClient HTTPError {e.code}] server asks to wait {delay:.0f}s "
                            f"(> {self.max_retry_delay}s, likely daily quota exhausted); "
                            "using deterministic template instead"
                        )
                        return None
                    print(f"[GeminiClient HTTPError {e.code}] retry {attempt + 1}/{self.max_retries} in {delay:.1f}s")
                    time.sleep(delay)
                    continue
                print(f"[GeminiClient HTTPError {e.code}]: {err_msg}")
                return None
            except Exception as e:
                print(f"[GeminiClient Exception]: {e}")
                return None
        return None
