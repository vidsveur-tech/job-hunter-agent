import html
import logging
import re
from typing import Any, Callable, Coroutine, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from src.models.job import JobPosting
from src.services.ats_board_prober import generate_company_slugs
from src.services.url_classifier import (
    extract_url_host,
    is_direct_official_url,
    is_non_official_url,
)

logger = logging.getLogger("job_hunter.services.ddg_search")

DDG_HTML_URL = "https://html.duckduckgo.com/html/"
DDG_BLOCK_MARKERS: Tuple[str, ...] = (
    "anomaly-modal",
    "recaptcha",
    "hcaptcha",
    "captcha",
    "challenge-form",
    "are you a robot",
    "verify you are human",
    "unusual traffic",
)

MAX_SEARCH_CANDIDATES = 3

VerifyUrlFn = Callable[[httpx.AsyncClient, JobPosting, str], Coroutine[Any, Any, str]]


def extract_ddg_result_urls(raw_html: str) -> List[str]:
    """Extract outbound result URLs from DuckDuckGo HTML search output."""
    if not raw_html:
        return []
    urls: List[str] = []
    for href in re.findall(r'<a[^>]+href=["\']([^"\']+)["\']', raw_html, flags=re.IGNORECASE):
        href = html.unescape(href).strip()
        if not href:
            continue
        if "duckduckgo.com/l/" in href or href.startswith("//duckduckgo.com/l/"):
            parsed = urlparse(href if href.startswith("http") else f"https:{href}")
            qs = parse_qs(parsed.query)
            target = qs.get("uddg", [None])[0]
            if target:
                candidate = unquote(target).strip()
            else:
                continue
        elif href.startswith(("http://", "https://")):
            candidate = href
        else:
            continue

        if candidate not in urls:
            urls.append(candidate)
    return urls


async def web_search_fallback(
    client: httpx.AsyncClient,
    job: JobPosting,
    verify_url: VerifyUrlFn,
) -> Tuple[Optional[str], bool]:
    """Lightweight DuckDuckGo HTML fallback search.

    Gracefully returns (None, False) on HTTP errors, timeouts, or CAPTCHA/bot blocks.
    Never attempts to bypass any challenge.
    """
    company = (job.company or "").strip()
    title = (job.title or "").strip()
    if not company or not title:
        return None, False

    query = f'"{company}" "{title}" careers OR greenhouse OR lever OR ashby OR workable'
    try:
        resp = await client.get(DDG_HTML_URL, params={"q": query})
    except Exception as exc:
        logger.debug("Web search fallback failed for '%s / %s': %s", company, title, exc)
        return None, False

    if resp.status_code != 200:
        return None, False

    body = resp.text or ""
    body_lower = body.lower()
    if any(marker in body_lower for marker in DDG_BLOCK_MARKERS):
        logger.debug("Web search fallback encountered anti-bot/CAPTCHA page; skipping.")
        return None, False

    raw_urls = extract_ddg_result_urls(body)
    if not raw_urls:
        return None, False

    slugs = generate_company_slugs(company)
    filtered = [u for u in raw_urls if not is_non_official_url(u)]

    def _rank(u: str) -> Tuple[int, int]:
        is_ats = 0 if is_direct_official_url(u) else 1
        host = extract_url_host(u)
        matches_company = 0 if any(s in host or s in u.lower() for s in slugs) else 1
        return (is_ats, matches_company)

    ranked = sorted(filtered, key=_rank)
    saw_closed = False

    for candidate in ranked[:MAX_SEARCH_CANDIDATES]:
        state = await verify_url(client, job, candidate)
        if state == "alive":
            return candidate, saw_closed
        if state == "closed":
            saw_closed = True

    return None, saw_closed
