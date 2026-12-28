import asyncio
import logging
from dataclasses import dataclass
from typing import List, Optional

import httpx

from src.models.job import JobPosting
from src.services import aggregator_apply_parser
from src.services.ats_board_prober import (
    ATS_FETCHERS,
    COMPANY_STOP_WORDS,
    MAX_SLUG_CANDIDATES,
    TITLE_STOP_WORDS,
    BoardCache,
    BoardPostings,
    generate_company_slugs,
    search_ats_by_slugs,
)
from src.services.ats_board_prober import find_best_posting as _find_best_posting
from src.services.ats_board_prober import normalize_title_tokens as _normalize_title_tokens
from src.services.ats_board_prober import title_match_score as _title_match_score
from src.services.ddg_search import (
    DDG_BLOCK_MARKERS,
    DDG_HTML_URL,
    MAX_SEARCH_CANDIDATES,
    web_search_fallback,
)
from src.services.ddg_search import extract_ddg_result_urls as _extract_ddg_result_urls
from src.services.link_checker import check_job_link
from src.services.url_classifier import (
    DIRECT_EXACT_HOSTS,
    DIRECT_HOST_SUFFIXES,
    NON_OFFICIAL_HOST_SUFFIXES,
    is_direct_official_url,
)
from src.services.url_classifier import extract_url_host as _normalize_host
from src.services.url_classifier import is_non_official_url as _is_non_official_url

logger = logging.getLogger("job_hunter.services.official_link_finder")

__all__ = [
    "ATS_FETCHERS",
    "BoardCache",
    "BoardPostings",
    "COMPANY_STOP_WORDS",
    "DDG_BLOCK_MARKERS",
    "DDG_HTML_URL",
    "DIRECT_EXACT_HOSTS",
    "DIRECT_HOST_SUFFIXES",
    "MAX_SEARCH_CANDIDATES",
    "MAX_SLUG_CANDIDATES",
    "NON_OFFICIAL_HOST_SUFFIXES",
    "OfficialLinkResult",
    "TITLE_STOP_WORDS",
    "find_official_link",
    "find_official_links_for_jobs",
    "generate_company_slugs",
    "is_direct_official_url",
    "_extract_ddg_result_urls",
    "_find_best_posting",
    "_is_non_official_url",
    "_normalize_host",
    "_normalize_title_tokens",
    "_title_match_score",
]


@dataclass
class OfficialLinkResult:
    job_id: str
    official_url: Optional[str]
    status: str  # "verified" | "is_direct" | "not_found" | "unchecked"
    method: str  # "whitelist" | "aggregator_parse" | "ats_slug" | "web_search" | "none"
    is_closed_candidate: bool = False
    error: Optional[str] = None


async def _verify_candidate_url(
    client: httpx.AsyncClient,
    job: JobPosting,
    candidate_url: str,
) -> str:
    """Verifies candidate URL using link_checker.check_job_link.

    Returns "alive", "closed", or "unknown". Never modifies or deletes `job`.
    """
    probe_job = job.model_copy(update={"direct_url": candidate_url})
    result = await check_job_link(client, probe_job)
    return result.state


async def _try_aggregator_parse(
    client: httpx.AsyncClient,
    job: JobPosting,
    source_url: str,
) -> Optional[str]:
    if not source_url:
        return None
    try:
        return await aggregator_apply_parser.fetch_and_extract_apply_url(client, source_url, job.source)
    except Exception as exc:
        logger.debug("Aggregator parse failed for %s: %s", source_url, exc)
        return None


async def find_official_link(
    client: httpx.AsyncClient,
    job: JobPosting,
    *,
    board_cache: Optional[BoardCache] = None,
    enable_web_search: bool = True,
) -> OfficialLinkResult:
    """Runs the official employer link discovery cascade for a single job.

    Cascade:
      1. Direct ATS/employer domain whitelist (0 requests)
      2. Aggregator page parsing (via aggregator_apply_parser)
      3. ATS slug guessing (Greenhouse, Lever, Ashby, Workable) with board cache
      4. Web search fallback (DuckDuckGo HTML, graceful on block/error)
      5. Candidate verification via link_checker.check_job_link

    Never deletes or archives the job on failure or closed candidate URLs.
    """
    cache: BoardCache = board_cache if board_cache is not None else {}
    source_url = (getattr(job, "source_url", "") or job.direct_url or "").strip()
    saw_closed = False

    try:
        # 1. Whitelist check (0 network requests)
        for url in (source_url, (job.direct_url or "").strip()):
            if url and is_direct_official_url(url):
                return OfficialLinkResult(
                    job_id=job.id,
                    official_url=url,
                    status="is_direct",
                    method="whitelist",
                )

        # 2. Aggregator page parsing
        agg_candidate = await _try_aggregator_parse(client, job, source_url)
        if agg_candidate:
            state = await _verify_candidate_url(client, job, agg_candidate)
            if state == "alive":
                return OfficialLinkResult(
                    job_id=job.id,
                    official_url=agg_candidate,
                    status="verified",
                    method="aggregator_parse",
                )
            if state == "closed":
                saw_closed = True

        # 3. ATS slug guessing by company name
        ats_url, ats_closed = await search_ats_by_slugs(client, job, cache, _verify_candidate_url)
        saw_closed = saw_closed or ats_closed
        if ats_url:
            return OfficialLinkResult(
                job_id=job.id,
                official_url=ats_url,
                status="verified",
                method="ats_slug",
                is_closed_candidate=saw_closed,
            )

        # 4. Web search fallback
        if enable_web_search:
            search_url, search_closed = await web_search_fallback(client, job, _verify_candidate_url)
            saw_closed = saw_closed or search_closed
            if search_url:
                return OfficialLinkResult(
                    job_id=job.id,
                    official_url=search_url,
                    status="verified",
                    method="web_search",
                    is_closed_candidate=saw_closed,
                )

        return OfficialLinkResult(
            job_id=job.id,
            official_url=None,
            status="not_found",
            method="none",
            is_closed_candidate=saw_closed,
        )
    except Exception as exc:
        logger.warning("Unexpected error finding official link for job %s: %s", job.id, exc)
        return OfficialLinkResult(
            job_id=job.id,
            official_url=None,
            status="not_found",
            method="none",
            is_closed_candidate=saw_closed,
            error=str(exc),
        )


async def find_official_links_for_jobs(
    jobs: List[JobPosting],
    *,
    concurrency: int = 5,
    timeout: float = 10.0,
    enable_web_search: bool = True,
    force: bool = False,
) -> List[OfficialLinkResult]:
    """Discovers official employer URLs for a list of jobs with concurrency control and caching.

    Jobs that already have official_url_status in ("is_direct", "verified") are skipped
    unless force=True. Never drops or deletes jobs from the returned list.
    """
    if not jobs:
        return []

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9,ru;q=0.8",
    }
    sem = asyncio.Semaphore(max(1, concurrency))
    board_cache: BoardCache = {}

    async def _bounded(client: httpx.AsyncClient, job: JobPosting) -> OfficialLinkResult:
        existing_status = getattr(job, "official_url_status", "unchecked")
        existing_url = getattr(job, "official_url", None)
        if not force and existing_status in ("is_direct", "verified"):
            return OfficialLinkResult(
                job_id=job.id,
                official_url=existing_url,
                status=existing_status,
                method="none",
            )
        async with sem:
            return await find_official_link(
                client,
                job,
                board_cache=board_cache,
                enable_web_search=enable_web_search,
            )

    async with httpx.AsyncClient(headers=headers, timeout=timeout, follow_redirects=True) as client:
        return await asyncio.gather(*(_bounded(client, j) for j in jobs))
