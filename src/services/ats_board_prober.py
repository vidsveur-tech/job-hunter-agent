import logging
import re
from typing import Any, Callable, Coroutine, Dict, List, Optional, Tuple

import httpx

from src.models.job import JobPosting

logger = logging.getLogger("job_hunter.services.ats_board_prober")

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

MAX_SLUG_CANDIDATES = 6

BoardPostings = Optional[List[Tuple[str, str]]]
BoardCache = Dict[Tuple[str, str], BoardPostings]
VerifyUrlFn = Callable[[httpx.AsyncClient, JobPosting, str], Coroutine[Any, Any, str]]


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


def normalize_title_tokens(title: str) -> List[str]:
    cleaned = re.sub(r"[^\w\s+#]", " ", (title or "").lower(), flags=re.UNICODE)
    return [t for t in cleaned.split() if t and t not in TITLE_STOP_WORDS]


def title_match_score(target_title: str, candidate_title: str) -> float:
    norm_target = " ".join(re.sub(r"[^\w\s+#]", " ", (target_title or "").lower()).split())
    norm_cand = " ".join(re.sub(r"[^\w\s+#]", " ", (candidate_title or "").lower()).split())
    if not norm_target or not norm_cand:
        return 0.0
    if norm_target == norm_cand:
        return 1.0

    t_set = set(normalize_title_tokens(target_title))
    c_set = set(normalize_title_tokens(candidate_title))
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


def find_best_posting(target_title: str, postings: List[Tuple[str, str]]) -> Optional[str]:
    best_url: Optional[str] = None
    best_score = 0.0
    for cand_title, cand_url in postings:
        if not cand_url:
            continue
        score = title_match_score(target_title, cand_title)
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


async def search_ats_by_slugs(
    client: httpx.AsyncClient,
    job: JobPosting,
    board_cache: BoardCache,
    verify_url: VerifyUrlFn,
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
                    logger.debug("ATS fetch error (%s/%s): %s", ats_name, slug, exc)
                    postings = None
                board_cache[cache_key] = postings

            if not postings:
                continue

            matched_url = find_best_posting(job.title, postings)
            if not matched_url:
                continue

            state = await verify_url(client, job, matched_url)
            if state == "alive":
                return matched_url, saw_closed
            if state == "closed":
                saw_closed = True

    return None, saw_closed
