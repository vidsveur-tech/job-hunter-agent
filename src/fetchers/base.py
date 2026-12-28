import abc
import asyncio
import html
import logging
import random
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, List, Optional, Sequence

import httpx
from bs4 import BeautifulSoup

from src.config import settings
from src.models.config_models import SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers")

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36"
)
DEFAULT_TIMEOUT = 20.0
MAX_RETRY_AFTER = 10.0
DEFAULT_TITLE_KEYWORDS: tuple[str, ...] = ("qa", "quality assurance", "test", "automation")
DEFAULT_SUMMARY_FALLBACK = "Смотрите подробное описание по ссылке."
REMOTE_MARKERS: tuple[str, ...] = (
    "remote",
    "home based",
    "home-based",
    "anywhere",
    "distributed",
    "telecommute",
    "virtual",
    "work from home",
    "wfh",
    "удален",
    "удалён",
)
NON_REMOTE_MARKERS: tuple[str, ...] = (
    "hybrid",
    "on-site",
    "onsite",
    "in-office",
    "office-based",
    "office based",
)
RETRYABLE_EXCEPTIONS = (
    httpx.TimeoutException,
    httpx.ConnectError,
    httpx.RemoteProtocolError,
)


def _parse_retry_after(header_value: Optional[str]) -> Optional[float]:
    """Парсит числовой Retry-After в секундах (с ограничением MAX_RETRY_AFTER)."""
    if not header_value:
        return None
    try:
        seconds = float(header_value.strip())
    except (ValueError, TypeError):
        return None
    if seconds < 0:
        return None
    return min(seconds, MAX_RETRY_AFTER)


def clean_html(raw_html: Optional[str]) -> str:
    """Очищает HTML-теги, спецсимволы и форматирует чистый читаемый текст."""
    if not raw_html:
        return ""
    unescaped = html.unescape(raw_html)
    soup = BeautifulSoup(unescaped, "html.parser")
    text = soup.get_text(separator="\n", strip=True)
    # Заменяем множественные пробелы и переносы
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return "\n".join(lines)


def build_description_summary(
    text: str,
    max_lines: int = 3,
    min_len: int = 30,
    fallback: str = DEFAULT_SUMMARY_FALLBACK,
) -> List[str]:
    """Извлекает до max_lines содержательных строк (длиннее min_len) из текста описания."""
    lines = [line.strip() for line in (text or "").splitlines() if len(line.strip()) > min_len]
    if lines:
        return lines[:max_lines]
    return [fallback] if fallback else []


def matches_title_keywords(title: str, keywords: Optional[Sequence[str]] = None) -> bool:
    """Проверяет совпадение заголовка хотя бы с одним ключевым словом по границам слова."""
    if not title:
        return False
    title_lower = title.lower()
    effective_keywords = keywords or DEFAULT_TITLE_KEYWORDS
    return any(re.search(rf"\b{re.escape(kw.lower())}\b", title_lower) for kw in effective_keywords)


def is_excluded_region(location: str, excluded_regions: Optional[Sequence[str]]) -> bool:
    """Возвращает True, если локация попадает в список исключённых регионов."""
    if not location or not excluded_regions:
        return False
    loc_lower = location.lower()
    return any(re.search(rf"\b{re.escape(reg.lower())}\b", loc_lower) for reg in excluded_regions)


def detect_remote(
    location: str,
    title: str = "",
    workplace_type: str = "",
    description: str = "",
    is_remote_flag: Optional[bool] = None,
) -> bool:
    """Определяет, является ли вакансия удалённой по локации, заголовку, типу и описанию."""
    loc_lower = (location or "").lower()
    title_lower = (title or "").lower()
    wt_lower = (workplace_type or "").strip().lower()
    desc_lower = (description or "").lower()

    has_non_remote = (
        wt_lower in ("onsite", "on-site", "hybrid", "none")
        or any(m in loc_lower for m in NON_REMOTE_MARKERS)
        or any(m in title_lower for m in NON_REMOTE_MARKERS)
        or ("this is an office-based role" in desc_lower)
    )
    if has_non_remote:
        return False

    return (
        bool(is_remote_flag)
        or wt_lower in ("remote", "fully")
        or any(m in loc_lower for m in REMOTE_MARKERS)
        or any(m in title_lower for m in REMOTE_MARKERS)
        or any(m in desc_lower for m in REMOTE_MARKERS)
    )


def _to_positive_float(val: Any) -> Optional[float]:
    if val is None or val == "" or isinstance(val, bool):
        return None
    try:
        num = float(val)
        return num if num > 0 else None
    except (ValueError, TypeError):
        return None


def build_salary_info(
    min_val: Any = None,
    max_val: Any = None,
    currency: Optional[str] = "USD",
    raw: Optional[str] = None,
    gross: Optional[bool] = None,
) -> SalaryInfo:
    """Собирает SalaryInfo из числовых границ и/или текстовой строки."""
    from_amt = _to_positive_float(min_val)
    to_amt = _to_positive_float(max_val)
    if from_amt is None and to_amt is None:
        return SalaryInfo(raw=raw or "Не указана", gross=gross)
    info = SalaryInfo(
        from_amount=from_amt,
        to_amount=to_amt,
        currency=str(currency) if currency else None,
        gross=gross,
    )
    info.raw = raw or info.display()
    return info


def _epoch_to_utc_iso(ts: float) -> Optional[str]:
    try:
        seconds = ts / 1000.0 if abs(ts) > 1e11 else ts
        return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat()
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def normalize_published_at(value: object) -> Optional[str]:
    """Нормализует дату публикации (ISO, epoch s/ms, RFC 2822) в UTC ISO-8601 строку."""
    if value is None or isinstance(value, bool):
        return None

    if isinstance(value, datetime):
        dt = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
        return dt.isoformat()

    if isinstance(value, (int, float)):
        return _epoch_to_utc_iso(float(value))

    raw = str(value).strip()
    if not raw:
        return None

    # Строковый epoch timestamp (секунды или миллисекунды)
    if re.fullmatch(r"-?\d+(?:\.\d+)?", raw):
        converted = _epoch_to_utc_iso(float(raw))
        if converted:
            return converted

    # ISO-8601 (включая trailing Z, ' UTC' и смещение +HHMM без двоеточия для Python 3.10)
    iso_candidate = raw
    if iso_candidate.endswith(" UTC"):
        iso_candidate = iso_candidate[:-4] + "+00:00"
    elif iso_candidate.endswith("Z"):
        iso_candidate = iso_candidate[:-1] + "+00:00"
    else:
        iso_candidate = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", iso_candidate)
    try:
        dt = datetime.fromisoformat(iso_candidate)
        dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
        return dt.isoformat()
    except ValueError:
        pass

    # RFC 2822 (RSS pubDate и т.п.)
    try:
        dt = parsedate_to_datetime(raw)
        dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
        return dt.isoformat()
    except (ValueError, TypeError, OverflowError):
        return raw


class BaseJobFetcher(abc.ABC):
    is_full_board: bool = False

    def __init__(self, name: str, is_free: bool = True):
        self.name = name
        self.is_free = is_free
        self.timeout = getattr(settings, "http_timeout", DEFAULT_TIMEOUT) or DEFAULT_TIMEOUT
        self.headers = {
            "User-Agent": getattr(settings, "user_agent", None) or DEFAULT_USER_AGENT,
            "Accept": "application/json",
        }

    @property
    def is_configured(self) -> bool:
        """По умолчанию открытые бесплатные API всегда сконфигурированы."""
        return True

    def get_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            headers=self.headers,
            timeout=self.timeout,
            follow_redirects=True,
        )

    async def request_with_retry(
        self,
        client: httpx.AsyncClient,
        method: str,
        url: str,
        *,
        max_retries: int = 2,
        **kwargs: Any,
    ) -> httpx.Response:
        """Выполняет HTTP-запрос с exponential backoff + jitter на 429/5xx и сетевых сбоях."""
        retries = max(0, max_retries)
        attempt = 0
        while True:
            try:
                response = await client.request(method, url, **kwargs)
            except RETRYABLE_EXCEPTIONS as exc:
                if attempt >= retries:
                    raise
                delay = min(0.5 * (2**attempt) + random.uniform(0.0, 0.25), MAX_RETRY_AFTER)
                logger.debug(
                    "[%s] Transient %s on %s (attempt %d/%d), retrying in %.2fs",
                    self.name,
                    type(exc).__name__,
                    method,
                    attempt + 1,
                    retries + 1,
                    delay,
                )
                await asyncio.sleep(delay)
                attempt += 1
                continue

            if response.status_code == 429 or 500 <= response.status_code < 600:
                if attempt >= retries:
                    return response
                retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                delay = (
                    retry_after
                    if retry_after is not None
                    else min(0.5 * (2**attempt) + random.uniform(0.0, 0.25), MAX_RETRY_AFTER)
                )
                logger.debug(
                    "[%s] HTTP %d on %s (attempt %d/%d), retrying in %.2fs",
                    self.name,
                    response.status_code,
                    method,
                    attempt + 1,
                    retries + 1,
                    delay,
                )
                await asyncio.sleep(delay)
                attempt += 1
                continue

            return response

    async def request_json(
        self,
        client: httpx.AsyncClient,
        method: str,
        url: str,
        *,
        max_retries: int = 2,
        **kwargs: Any,
    ) -> Any:
        response = await self.request_with_retry(client, method, url, max_retries=max_retries, **kwargs)
        response.raise_for_status()
        return response.json()

    async def request_text(
        self,
        client: httpx.AsyncClient,
        method: str,
        url: str,
        *,
        max_retries: int = 2,
        **kwargs: Any,
    ) -> str:
        response = await self.request_with_retry(client, method, url, max_retries=max_retries, **kwargs)
        response.raise_for_status()
        return response.text

    @abc.abstractmethod
    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        """Асинхронно получает список вакансий от источника и преобразует в JobPosting."""
        pass
