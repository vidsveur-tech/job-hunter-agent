import asyncio
import logging
import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

import httpx

from src.models.job import JobPosting, JobStatus

logger = logging.getLogger("job_hunter.services.link_checker")

ACTIVE_CHECK_STATUSES = (JobStatus.NEW, JobStatus.BOOKMARKED, JobStatus.POSTPONED)

CLOSED_MARKERS = [
    # RU (hh.ru и др.)
    (r"вакансия\s+в\s+архиве", "вакансия в архиве"),
    (r"вакансия\s+закрыта", "вакансия закрыта"),
    (r"при[её]м\s+откликов\s+заверш[её]н", "приём откликов завершён"),
    (r"эта\s+вакансия\s+больше\s+не\s+доступна", "вакансия недоступна"),
    # EN (ATS / борды)
    (r"no\s+longer\s+accepting\s+applications", "no longer accepting applications"),
    (r"this\s+job\s+is\s+no\s+longer\s+available", "job is no longer available"),
    (r"position\s+has\s+been\s+filled", "position has been filled"),
    (r"job\s+(?:has\s+expired|posting\s+has\s+closed)", "job expired/closed"),
    (r"this\s+position\s+is\s+closed", "position is closed"),
    (r"we\s+are\s+no\s+longer\s+hiring\s+for\s+this\s+role", "no longer hiring for this role"),
    (r"job\s+you\s+are\s+looking\s+for\s+is\s+no\s+longer\s+open", "job is no longer open"),
]

CLOSED_RE = [(re.compile(pat, re.IGNORECASE), label) for pat, label in CLOSED_MARKERS]


@dataclass
class LinkCheckResult:
    job: JobPosting
    state: str  # "alive" | "closed" | "unknown"
    reason: str = ""
    status_code: Optional[int] = None


def detect_closed_marker(html_text: str) -> Optional[str]:
    """Ищет явные маркеры закрытой/архивной вакансии в тексте страницы."""
    if not html_text:
        return None
    # Схлопываем HTML-теги в пробелы, чтобы фразы внутри тегов тоже ловились.
    plain = re.sub(r"<[^>]+>", " ", html_text)
    plain = re.sub(r"\s+", " ", plain)
    for pattern, label in CLOSED_RE:
        if pattern.search(plain):
            return label
    return None


async def check_job_link(
    client: httpx.AsyncClient,
    job: JobPosting,
) -> LinkCheckResult:
    url = (job.direct_url or "").strip()
    if not url or not url.startswith(("http://", "https://")):
        return LinkCheckResult(job=job, state="unknown", reason="пустой или некорректный URL")

    try:
        resp = await client.get(url)
    except Exception as exc:
        logger.debug("Link check error for %s: %s (%s)", url, type(exc).__name__, exc)
        return LinkCheckResult(job=job, state="unknown", reason=f"ошибка сети: {type(exc).__name__}")

    if resp.status_code in (404, 410):
        return LinkCheckResult(
            job=job,
            state="closed",
            reason=f"HTTP {resp.status_code}",
            status_code=resp.status_code,
        )

    # 403 / 429 / 5xx часто означают антибот или временный сбой — не архивируем ложно.
    if resp.status_code >= 400:
        return LinkCheckResult(
            job=job,
            state="unknown",
            reason=f"HTTP {resp.status_code} (пропуск)",
            status_code=resp.status_code,
        )

    marker = detect_closed_marker(resp.text[:250_000])
    if marker:
        return LinkCheckResult(
            job=job,
            state="closed",
            reason=marker,
            status_code=resp.status_code,
        )

    return LinkCheckResult(job=job, state="alive", reason="HTTP 200", status_code=resp.status_code)


async def check_active_jobs_links(
    jobs: List[JobPosting],
    concurrency: int = 8,
    timeout: float = 12.0,
) -> List[LinkCheckResult]:
    """Проверяет список активных вакансий (new, bookmarked, postponed) на закрытость."""
    targets = [j for j in jobs if j.status in ACTIVE_CHECK_STATUSES]
    if not targets:
        return []

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    sem = asyncio.Semaphore(concurrency)

    async def _bounded(client: httpx.AsyncClient, job: JobPosting) -> LinkCheckResult:
        async with sem:
            return await check_job_link(client, job)

    async with httpx.AsyncClient(headers=headers, timeout=timeout, follow_redirects=True) as client:
        return await asyncio.gather(*(_bounded(client, j) for j in targets))


def apply_closed_results(db, results: List[LinkCheckResult]) -> Tuple[int, List[LinkCheckResult]]:
    """Переводит закрытые на источнике вакансии в ARCHIVED с сохранением существующих заметок."""
    closed = [r for r in results if r.state == "closed"]
    for res in closed:
        existing_notes = (res.job.custom_notes or "").strip()
        auto_note = f"Закрыта на источнике ({res.reason})"
        if auto_note.lower() in existing_notes.lower():
            new_notes = existing_notes
        elif existing_notes:
            new_notes = f"{existing_notes} | {auto_note}"
        else:
            new_notes = auto_note
        db.update_status_and_notes(res.job.id, JobStatus.ARCHIVED, custom_notes=new_notes)
    return len(closed), closed
