import asyncio
import html
import logging
import re
from dataclasses import dataclass
from typing import Any, Callable, Coroutine, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from src.models.job import JobPosting
from src.services.link_checker import check_job_link

logger = logging.getLogger("job_hunter.services.official_link_finder")

# Exact hostnames that represent a direct employer careers page or ATS board.
DIRECT_EXACT_HOSTS = frozenset({
    "boards.greenhouse.io",
    "job-boards.greenhouse.io",
    "boards.eu.greenhouse.io",
    "jobs.lever.co",
    "jobs.eu.lever.co",
    "jobs.ashbyhq.com",
    "apply.workable.com",
    "careers.epam.com",
    "jetbrains.com",
    "careers.jetbrains.com",
    "careers.miro.com",
    "jobs.smartrecruiters.com",
    "jobs.jobvite.com",
})

# Domain suffixes where subdomains belong to direct ATS / employer career portals.
DIRECT_HOST_SUFFIXES = (
    "teamtailor.com",
    "recruitee.com",
    "myworkdayjobs.com",
    "bamboohr.com",
    "breezy.hr",
    "pinpointhq.com",
    "jobs.personio.de",
    "jobs.personio.com",
    "applytojob.com",
    "jetbrains.com",
)

# Noise words stripped when generating ATS slugs from company names.
COMPANY_STOP_WORDS = frozenset({
    "inc",
    "incorporated",
    "llc",
    "ltd",
    "limited",
    "corp",
    "corporation",
    "gmbh",
    "plc",
    "ag",
    "bv",
    "ab",
    "oy",
    "sa",
    "srl",
    "pty",
    "co",
    "company",
    "group",
    "holdings",
    "international",
    "the",
    "ooo",
    "llp",
    "ооо",
    "тоо",
    "ао",
    "оао",
    "зао",
    "пао",
    "ип",
    "чуп",
    "руп",
})

# Glued CIS legal entity prefixes (e.g. "ТООPaloma365" -> "Paloma365").
_GLUED_LEGAL_PREFIX_RE = re.compile(
    r"^(?:тоо|ооо|зао|пао|оао|ао|ип|чуп|руп)(?=[a-zа-яё0-9])",
    re.IGNORECASE,
)

# ATS boards (Greenhouse, Lever, Ashby, Workable) use ASCII Latin slugs only.
_ASCII_SLUG_RE = re.compile(r"^[a-z0-9-]+$")

# Filler tokens ignored during job title similarity checks.
TITLE_STOP_WORDS = frozenset({
    "the",
    "and",
    "or",
    "for",
    "with",
    "in",
    "at",
    "of",
    "to",
    "a",
    "an",
    "remote",
    "full",
    "part",
    "time",
    "fulltime",
})

# Non-official domains excluded from web search fallback candidates.
NON_OFFICIAL_HOST_SUFFIXES = (
    "linkedin.com",
    "glassdoor.com",
    "indeed.com",
    "ziprecruiter.com",
    "monster.com",
    "simplyhired.com",
    "twitter.com",
    "x.com",
    "facebook.com",
    "instagram.com",
    "youtube.com",
    "tiktok.com",
    "reddit.com",
    "medium.com",
    "github.com",
    "wikipedia.org",
    "crunchbase.com",
    "duckduckgo.com",
    "google.com",
    "jobicy.com",
    "himalayas.app",
    "remoteok.com",
    "remoteok.io",
    "arbeitnow.com",
    "hh.ru",
    "habr.com",
    "weworkremotely.com",
    "wellfound.com",
    "angel.co",
    "builtin.com",
    "levels.fyi",
    "jooble.org",
    "adzuna.com",
)

DDG_HTML_URL = "https://html.duckduckgo.com/html/"
DDG_BLOCK_MARKERS = (
    "anomaly-modal",
    "recaptcha",
    "hcaptcha",
    "captcha",
    "challenge-form",
    "are you a robot",
    "verify you are human",
    "unusual traffic",
)

MAX_SLUG_CANDIDATES = 6
MAX_SEARCH_CANDIDATES = 3

BoardPostings = Optional[List[Tuple[str, str]]]
BoardCache = Dict[Tuple[str, str], BoardPostings]


@dataclass
class OfficialLinkResult:
    job_id: str
    official_url: Optional[str]
    status: str  # "verified" | "is_direct" | "not_found" | "unchecked"
    method: str  # "whitelist" | "aggregator_parse" | "ats_slug" | "web_search" | "none"
    is_closed_candidate: bool = False
    error: Optional[str] = None


def _normalize_host(url: str) -> str:
    if not url or not isinstance(url, str):
        return ""
    try:
        parsed = urlparse(url.strip())
    except Exception:
        return ""
    if parsed.scheme.lower() not in ("http", "https"):
        return ""
    host = (parsed.hostname or "").lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def is_direct_official_url(url: str) -> bool:
    """Returns True if url points to a whitelisted direct ATS or employer careers domain."""
    host = _normalize_host(url)
    if not host:
        return False
    if host in DIRECT_EXACT_HOSTS:
        return True
    for suffix in DIRECT_HOST_SUFFIXES:
        if host == suffix or host.endswith(f".{suffix}"):
            return True
    return False


def _is_non_official_url(url: str) -> bool:
    host = _normalize_host(url)
    if not host:
        return True
    for suffix in NON_OFFICIAL_HOST_SUFFIXES:
        if host == suffix or host.endswith(f".{suffix}"):
            return True
    try:
        from src.services.aggregator_apply_parser import is_aggregator_url

        if is_aggregator_url(url):
            return True
    except ImportError:
        pass
    return False


def generate_company_slugs(company: str) -> List[str]:
    """Normalizes a company name into candidate ATS board slugs."""
    if not company or not company.strip():
        return []

    raw = company.strip().lower()
    variants = [raw]

    # Split off parenthetical aliases like "Easygo (Stake.com)"
    if "(" in raw:
        before_paren = re.sub(r"\([^)]*\)", " ", raw).strip()
        if before_paren:
            variants.append(before_paren)

    slugs: List[str] = []

    def _add(slug: str) -> None:
        cleaned = re.sub(r"-+", "-", slug).strip("-")
        if len(cleaned) >= 2 and _ASCII_SLUG_RE.match(cleaned) and cleaned not in slugs:
            slugs.append(cleaned)

    for variant in variants:
        variant = _GLUED_LEGAL_PREFIX_RE.sub("", variant).strip()
        cleaned_text = re.sub(r"[^\w\s-]", " ", variant, flags=re.UNICODE)
        tokens = [t for t in re.split(r"[\s_-]+", cleaned_text) if t]
        if not tokens:
            continue

        # Also strip glued prefix from the first token (e.g. "тооpaloma365").
        stripped_first = _GLUED_LEGAL_PREFIX_RE.sub("", tokens[0])
        if stripped_first and stripped_first != tokens[0]:
            tokens[0] = stripped_first

        # Joined and hyphenated full name (e.g. "acmecorp", "acme-corp")
        _add("".join(tokens))
        if len(tokens) > 1:
            _add("-".join(tokens))

        # Without legal/noise suffixes (e.g. "acme")
        core_tokens = [t for t in tokens if t not in COMPANY_STOP_WORDS]
        if core_tokens and core_tokens != tokens:
            _add("".join(core_tokens))
            if len(core_tokens) > 1:
                _add("-".join(core_tokens))

        # First significant word fallback for multi-word brands
        if core_tokens and len(core_tokens) > 1:
            _add(core_tokens[0])

    return slugs[:MAX_SLUG_CANDIDATES]


def _normalize_title_tokens(title: str) -> List[str]:
    cleaned = re.sub(r"[^\w\s+#]", " ", (title or "").lower(), flags=re.UNICODE)
    tokens = [t for t in cleaned.split() if t and t not in TITLE_STOP_WORDS]
    return tokens


def _title_match_score(target_title: str, candidate_title: str) -> float:
    norm_target = " ".join(re.sub(r"[^\w\s+#]", " ", (target_title or "").lower()).split())
    norm_cand = " ".join(re.sub(r"[^\w\s+#]", " ", (candidate_title or "").lower()).split())
    if not norm_target or not norm_cand:
        return 0.0
    if norm_target == norm_cand:
        return 1.0

    t_set = set(_normalize_title_tokens(target_title))
    c_set = set(_normalize_title_tokens(candidate_title))
    if not t_set or not c_set:
        return 0.0

    overlap = len(t_set & c_set)
    if len(t_set) >= 2 and overlap < 2:
        return 0.0

    containment = overlap / len(t_set)
    jaccard = overlap / len(t_set | c_set)

    if containment >= 0.8 and jaccard >= 0.55:
        return 0.7 * containment + 0.3 * jaccard
    if jaccard >= 0.6:
        return 0.7 * containment + 0.3 * jaccard
    return 0.0


def _find_best_posting(target_title: str, postings: List[Tuple[str, str]]) -> Optional[str]:
    best_url: Optional[str] = None
    best_score = 0.0
    for cand_title, cand_url in postings:
        if not cand_url:
            continue
        score = _title_match_score(target_title, cand_title)
        if score > best_score:
            best_score = score
            best_url = cand_url
    return best_url if best_score >= 0.6 else None


async def _fetch_greenhouse_board(client: httpx.AsyncClient, slug: str) -> BoardPostings:
    url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
    resp = await client.get(url)
    if resp.status_code != 200:
        return None
    data = resp.json()
    items = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return None
    return [
        (str(it.get("title", "")).strip(), str(it.get("absolute_url", "")).strip())
        for it in items
        if isinstance(it, dict) and it.get("absolute_url")
    ]


async def _fetch_lever_board(client: httpx.AsyncClient, slug: str) -> BoardPostings:
    url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
    resp = await client.get(url)
    if resp.status_code != 200:
        return None
    data = resp.json()
    if not isinstance(data, list):
        return None
    return [
        (str(it.get("text", "")).strip(), str(it.get("hostedUrl", "")).strip())
        for it in data
        if isinstance(it, dict) and it.get("hostedUrl")
    ]


async def _fetch_ashby_board(client: httpx.AsyncClient, slug: str) -> BoardPostings:
    url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
    resp = await client.get(url)
    if resp.status_code != 200:
        return None
    data = resp.json()
    items = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return None
    return [
        (str(it.get("title", "")).strip(), str(it.get("jobUrl", "")).strip())
        for it in items
        if isinstance(it, dict) and it.get("jobUrl")
    ]


async def _fetch_workable_board(client: httpx.AsyncClient, slug: str) -> BoardPostings:
    url = f"https://apply.workable.com/api/v3/accounts/{slug}/jobs"
    payload = {
        "query": "",
        "location": [],
        "department": [],
        "worktype": [],
        "remote": [],
    }
    resp = await client.post(url, json=payload)
    if resp.status_code != 200:
        return None
    data = resp.json()
    items = data.get("results") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return None
    postings: List[Tuple[str, str]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        title = str(it.get("title", "")).strip()
        job_url = str(it.get("url", "")).strip()
        if not job_url:
            shortcode = str(it.get("shortcode", "")).strip()
            if shortcode:
                job_url = f"https://apply.workable.com/{slug}/j/{shortcode}/"
        if job_url:
            postings.append((title, job_url))
    return postings


ATS_FETCHERS: Tuple[
    Tuple[str, Callable[[httpx.AsyncClient, str], Coroutine[Any, Any, BoardPostings]]], ...
] = (
    ("greenhouse", _fetch_greenhouse_board),
    ("lever", _fetch_lever_board),
    ("ashby", _fetch_ashby_board),
    ("workable", _fetch_workable_board),
)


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
        from src.services.aggregator_apply_parser import fetch_and_extract_apply_url
    except ImportError:
        logger.debug("aggregator_apply_parser module not available; skipping step 2.")
        return None

    try:
        return await fetch_and_extract_apply_url(client, source_url, job.source)
    except Exception as exc:
        logger.debug(f"Aggregator parse failed for {source_url}: {exc}")
        return None


async def _search_ats_by_slugs(
    client: httpx.AsyncClient,
    job: JobPosting,
    board_cache: BoardCache,
) -> Tuple[Optional[str], bool]:
    """Queries public ATS boards for candidate company slugs.

    Returns (verified_url, saw_closed_candidate).
    """
    slugs = generate_company_slugs(job.company)
    if not slugs:
        return None, False

    saw_closed = False
    for slug in slugs:
        for ats_name, fetcher in ATS_FETCHERS:
            cache_key = (ats_name, slug)
            if cache_key in board_cache:
                postings = board_cache[cache_key]
            else:
                try:
                    postings = await fetcher(client, slug)
                except Exception as exc:
                    logger.debug(f"ATS fetch error ({ats_name}/{slug}): {exc}")
                    postings = None
                board_cache[cache_key] = postings

            if not postings:
                continue

            matched_url = _find_best_posting(job.title, postings)
            if not matched_url:
                continue

            state = await _verify_candidate_url(client, job, matched_url)
            if state == "alive":
                return matched_url, saw_closed
            if state == "closed":
                saw_closed = True

    return None, saw_closed


def _extract_ddg_result_urls(raw_html: str) -> List[str]:
    if not raw_html:
        return []
    urls: List[str] = []
    # Match result links with class containing result__a (or any uddg= redirect links)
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


async def _web_search_fallback(
    client: httpx.AsyncClient,
    job: JobPosting,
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
        logger.debug(f"Web search fallback failed for '{company} / {title}': {exc}")
        return None, False

    if resp.status_code != 200:
        return None, False

    body = resp.text or ""
    body_lower = body.lower()
    if any(marker in body_lower for marker in DDG_BLOCK_MARKERS):
        logger.debug("Web search fallback encountered anti-bot/CAPTCHA page; skipping.")
        return None, False

    raw_urls = _extract_ddg_result_urls(body)
    if not raw_urls:
        return None, False

    slugs = generate_company_slugs(company)
    filtered = [u for u in raw_urls if not _is_non_official_url(u)]

    def _rank(u: str) -> Tuple[int, int]:
        is_ats = 0 if is_direct_official_url(u) else 1
        host = _normalize_host(u)
        matches_company = 0 if any(s in host or s in u.lower() for s in slugs) else 1
        return (is_ats, matches_company)

    ranked = sorted(filtered, key=_rank)
    saw_closed = False

    for candidate in ranked[:MAX_SEARCH_CANDIDATES]:
        state = await _verify_candidate_url(client, job, candidate)
        if state == "alive":
            return candidate, saw_closed
        if state == "closed":
            saw_closed = True

    return None, saw_closed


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
        ats_url, ats_closed = await _search_ats_by_slugs(client, job, cache)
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
            search_url, search_closed = await _web_search_fallback(client, job)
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
        logger.warning(f"Unexpected error finding official link for job {job.id}: {exc}")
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
