import json
import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import urlparse

import httpx

from src.services.apply_html_parser import (
    _LinkRecord,
    _PageParser,
    _parse_html,
    _ParsedPage,
)
from src.services.url_classifier import (
    AGGREGATOR_DOMAINS,
    IGNORED_DOMAINS,
    KNOWN_ATS_DOMAINS,
    REDIRECT_PARAM_NAMES,
    SOCIAL_DOMAINS,
    SPAM_HOST_DOMAINS,
    is_aggregator_url,
)
from src.services.url_classifier import clean_and_validate_apply_url as _clean_and_validate
from src.services.url_classifier import host_matches_domain as _host_matches_domain
from src.services.url_classifier import is_known_ats_url as _is_known_ats_url
from src.services.url_classifier import is_valid_external_apply_url as _is_valid_external_apply_url
from src.services.url_classifier import normalize_candidate_url as _normalize_candidate
from src.services.url_classifier import normalize_host as _normalize_host
from src.services.url_classifier import same_site_domain as _same_site_domain
from src.services.url_classifier import unwrap_redirect_url as _unwrap_redirect_url

logger = logging.getLogger("job_hunter.services.aggregator_apply_parser")

__all__ = [
    "AGGREGATOR_DOMAINS",
    "IGNORED_DOMAINS",
    "KNOWN_ATS_DOMAINS",
    "REDIRECT_PARAM_NAMES",
    "SOCIAL_DOMAINS",
    "SPAM_HOST_DOMAINS",
    "is_aggregator_url",
    "extract_apply_url_from_html",
    "fetch_and_extract_apply_url",
    "_LinkRecord",
    "_PageParser",
    "_ParsedPage",
    "_parse_html",
    "_normalize_host",
    "_host_matches_domain",
    "_same_site_domain",
    "_is_known_ats_url",
    "_unwrap_redirect_url",
    "_normalize_candidate",
    "_is_valid_external_apply_url",
    "_clean_and_validate",
]

_APPLY_TEXT_RE = re.compile(
    r"\b(?:apply(?:\s+(?:now|here|today|online|directly|for\s+this\s+(?:job|role|position)|on\s+company\s+site|via\s+company))?|"
    r"jetzt\s+bewerben|bewerben|postuler|"
    r"откликнуться|подать\s+заявку|перейти\s+к\s+вакансии)\b",
    re.IGNORECASE,
)

_APPLY_ATTR_RE = re.compile(r"(?:^|[\s_-])(?:apply|application)(?:$|[\s_-])", re.IGNORECASE)

_NON_APPLY_ATTR_RE = re.compile(
    r"(?:share|social|tweet|facebook|twitter|linkedin|login|signin|signup|register|cookie|privacy|terms|footer|nav-logo|brand-logo)",
    re.IGNORECASE,
)

_EMBEDDED_JSON_APPLY_RE = re.compile(
    r'["\'](?:apply_url|applyUrl|applicationLink|applicationUrl|externalApplyUrl|external_url|directApplyUrl)["\']'
    r'\s*:\s*["\'](https?:\\?/\\?/[^"\']+)["\']',
    re.IGNORECASE,
)

_APPLY_JSON_KEYS: Tuple[str, ...] = (
    "apply_url",
    "applyurl",
    "applicationlink",
    "applicationurl",
    "externalapplyurl",
    "external_url",
    "directapplyurl",
)


def _iter_json_dicts(obj: Any) -> Iterable[Dict[str, Any]]:
    stack = [obj]
    seen = 0
    while stack and seen < 10_000:
        cur = stack.pop()
        seen += 1
        if isinstance(cur, dict):
            yield cur
            for v in cur.values():
                if isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(cur, list):
            for item in cur:
                if isinstance(item, (dict, list)):
                    stack.append(item)


def _extract_from_json_ld(page: _ParsedPage, page_url: str) -> List[str]:
    candidates: List[str] = []
    for block in page.json_ld_blocks:
        try:
            data = json.loads(block)
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            logger.debug("Invalid JSON-LD block on %s: %s", page_url, exc)
            continue
        for node in _iter_json_dicts(data):
            node_type = node.get("@type", "")
            types = node_type if isinstance(node_type, list) else [node_type]
            if not any(str(t).lower() == "jobposting" for t in types):
                continue
            for key in ("applyUrl", "directApplyUrl", "applicationUrl", "applicationLink", "url", "sameAs"):
                val = node.get(key)
                if isinstance(val, str):
                    valid = _clean_and_validate(val, page_url)
                    if valid:
                        candidates.append(valid)
                elif isinstance(val, list):
                    for item in val:
                        if isinstance(item, str):
                            valid = _clean_and_validate(item, page_url)
                            if valid:
                                candidates.append(valid)
    return candidates


def _extract_from_embedded_json(page: _ParsedPage, page_url: str) -> List[str]:
    candidates: List[str] = []
    for block in page.json_script_blocks:
        try:
            data = json.loads(block)
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            logger.debug("Invalid embedded JSON block on %s: %s", page_url, exc)
            continue
        for node in _iter_json_dicts(data):
            for k, v in node.items():
                if isinstance(v, str) and k.lower() in _APPLY_JSON_KEYS:
                    valid = _clean_and_validate(v, page_url)
                    if valid:
                        candidates.append(valid)

    for script in page.inline_scripts:
        for m in _EMBEDDED_JSON_APPLY_RE.finditer(script):
            valid = _clean_and_validate(m.group(1), page_url)
            if valid:
                candidates.append(valid)
    return candidates


def _pick_best(candidates: List[Tuple[int, str]]) -> Optional[str]:
    if not candidates:
        return None
    # Higher score wins; preserve earlier appearance on ties.
    best_score = -1
    best_url: Optional[str] = None
    seen: Set[str] = set()
    for score, url in candidates:
        if url in seen:
            continue
        seen.add(url)
        effective_score = score + (20 if _is_known_ats_url(url) else 0)
        if effective_score > best_score:
            best_score = effective_score
            best_url = url
    return best_url


def _score_link_record(rec: _LinkRecord, extra_class_tokens: Tuple[str, ...] = ()) -> int:
    attrs_str = rec.combined_attrs.lower()
    text_str = rec.text.lower()
    if _NON_APPLY_ATTR_RE.search(attrs_str):
        return 0
    score = 0
    if any(tok in attrs_str for tok in extra_class_tokens):
        score += 50
    if _APPLY_ATTR_RE.search(attrs_str):
        score += 35
    if _APPLY_TEXT_RE.search(text_str):
        score += 30
    if rec.tag.endswith(":data-apply-url") or rec.tag.endswith(":data-external-apply-url"):
        score += 45
    elif rec.tag.startswith("button:") or rec.tag.endswith(":data-url"):
        score += 20
    if rec.attrs.get("target", "").lower() == "_blank" and score > 0:
        score += 5
    return score


def _extract_site_specific(
    page: _ParsedPage,
    page_url: str,
    class_tokens: Tuple[str, ...],
    extra_text_re: Optional[re.Pattern[str]] = None,
    prefer_json: bool = False,
) -> Optional[str]:
    scored: List[Tuple[int, str]] = []

    if prefer_json:
        for url in _extract_from_embedded_json(page, page_url):
            scored.append((70, url))

    for rec in page.data_urls:
        valid = _clean_and_validate(rec.href, page_url)
        if not valid:
            continue
        score = _score_link_record(rec, extra_class_tokens=class_tokens)
        if extra_text_re and extra_text_re.search(rec.text):
            score += 30
        if score > 0:
            scored.append((score + 10, valid))

    for rec in page.links:
        if not rec.href:
            continue
        valid = _clean_and_validate(rec.href, page_url)
        if not valid:
            continue
        score = _score_link_record(rec, extra_class_tokens=class_tokens)
        if extra_text_re and extra_text_re.search(rec.text):
            score += 30
        if score > 0:
            scored.append((score, valid))

    if not prefer_json:
        for url in _extract_from_embedded_json(page, page_url):
            scored.append((55, url))

    return _pick_best(scored)


def _extract_jobicy(page: _ParsedPage, page_url: str) -> Optional[str]:
    return _extract_site_specific(
        page,
        page_url,
        class_tokens=("job-apply", "apply-button", "apply-btn", "btn-apply", "job_apply"),
    )


def _extract_himalayas(page: _ParsedPage, page_url: str) -> Optional[str]:
    return _extract_site_specific(
        page,
        page_url,
        class_tokens=("apply-button", "apply-btn", "btn-apply", "job-apply"),
        prefer_json=True,
    )


def _extract_remoteok(page: _ParsedPage, page_url: str) -> Optional[str]:
    return _extract_site_specific(
        page,
        page_url,
        class_tokens=("action-apply", "apply_url", "apply-button", "apply-btn"),
        prefer_json=True,
    )


def _extract_arbeitnow(page: _ParsedPage, page_url: str) -> Optional[str]:
    return _extract_site_specific(
        page,
        page_url,
        class_tokens=("apply-button", "apply-btn", "btn-apply", "job-apply", "apply-link"),
        extra_text_re=re.compile(r"\b(?:jetzt\s+bewerben|bewerben|apply\s+on\s+company)\b", re.IGNORECASE),
    )


def _extract_generic(page: _ParsedPage, page_url: str) -> Optional[str]:
    scored: List[Tuple[int, str]] = []

    # 1. Explicit data-* URLs
    for rec in page.data_urls:
        valid = _clean_and_validate(rec.href, page_url)
        if not valid:
            continue
        score = _score_link_record(rec)
        if score > 0:
            scored.append((score + 10, valid))

    # 2. Anchor tags with apply signal
    for rec in page.links:
        if not rec.href:
            continue
        valid = _clean_and_validate(rec.href, page_url)
        if not valid:
            continue
        score = _score_link_record(rec)
        if score > 0:
            scored.append((score, valid))
        elif _is_known_ats_url(valid) and not _NON_APPLY_ATTR_RE.search(rec.combined_attrs.lower()):
            # Direct link to a known ATS board even without explicit "Apply" text
            scored.append((15, valid))

    # 3. Embedded JSON apply URLs
    for url in _extract_from_embedded_json(page, page_url):
        scored.append((50, url))

    # 4. JSON-LD JobPosting
    for url in _extract_from_json_ld(page, page_url):
        scored.append((40, url))

    # 5. External <form action="..."> with apply intent
    for rec in page.forms:
        valid = _clean_and_validate(rec.href, page_url)
        if not valid:
            continue
        attrs_str = rec.combined_attrs.lower()
        if _APPLY_ATTR_RE.search(attrs_str) or _is_known_ats_url(valid):
            scored.append((30, valid))

    # 6. Meta refresh redirect
    for raw in page.meta_refresh_urls:
        valid = _clean_and_validate(raw, page_url)
        if valid:
            scored.append((25, valid))

    return _pick_best(scored)


def _detect_site(page_url: str, source: str) -> str:
    src = (source or "").strip().lower()
    host = ""
    if page_url:
        try:
            host = _normalize_host(urlparse(page_url).hostname or "")
        except (ValueError, TypeError) as exc:
            logger.debug("Failed to parse page_url %r in _detect_site: %s", page_url, exc)
            host = ""

    for name, domain in (
        ("jobicy", "jobicy.com"),
        ("himalayas", "himalayas.app"),
        ("remoteok", "remoteok.com"),
        ("remoteok", "remoteok.io"),
        ("arbeitnow", "arbeitnow.com"),
    ):
        if name in src or _host_matches_domain(host, (domain,)):
            return name
    return "generic"


_SITE_EXTRACTORS = {
    "jobicy": _extract_jobicy,
    "himalayas": _extract_himalayas,
    "remoteok": _extract_remoteok,
    "arbeitnow": _extract_arbeitnow,
}


def extract_apply_url_from_html(
    html: str,
    page_url: str,
    source: str = "",
) -> Optional[str]:
    """Extract a direct external employer/ATS apply URL from aggregator HTML.

    Never raises on malformed HTML or invalid inputs; returns ``None`` if no
    safe external apply URL is found.
    """
    if not html or not isinstance(html, str):
        return None
    try:
        page = _parse_html(html)
        site = _detect_site(page_url, source)
        extractor = _SITE_EXTRACTORS.get(site)
        if extractor is not None:
            result = extractor(page, page_url)
            if result:
                return result
        return _extract_generic(page, page_url)
    except (ValueError, TypeError, KeyError, AttributeError, json.JSONDecodeError) as exc:
        logger.debug("Failed to extract apply URL from %s: %s", page_url, exc, exc_info=True)
        return None


async def fetch_and_extract_apply_url(
    client: httpx.AsyncClient,
    page_url: str,
    source: str = "",
) -> Optional[str]:
    """Fetch an aggregator job page and extract a direct external apply URL.

    Never raises on HTTP errors (403/429/404/5xx), timeouts, or malformed HTML.
    """
    if not page_url or not isinstance(page_url, str):
        return None
    url = page_url.strip()
    if not url.startswith(("http://", "https://")):
        return None
    try:
        host = _normalize_host(urlparse(url).hostname or "")
    except (ValueError, TypeError) as exc:
        logger.debug("Failed to parse URL %r in fetch_and_extract_apply_url: %s", url, exc)
        host = ""
    if host and _host_matches_domain(host, SPAM_HOST_DOMAINS):
        logger.debug("Skipping spam/free-host page %s", url)
        return None

    try:
        resp = await client.get(url)
    except (httpx.HTTPError, OSError, ValueError) as exc:
        logger.debug("Fetch failed for %s: %s (%s)", url, type(exc).__name__, exc)
        return None

    if resp.status_code >= 400:
        logger.debug("HTTP %s for %s", resp.status_code, url)
        return None

    # If HTTP redirects landed directly on an external non-aggregator URL, use it.
    final_url = str(resp.url) if resp.url else url
    if final_url and final_url != url:
        redirected = _clean_and_validate(final_url, url)
        if redirected:
            return redirected

    try:
        body = resp.text or ""
    except (UnicodeDecodeError, LookupError, httpx.HTTPError, ValueError) as exc:
        logger.debug("Failed to decode response body for %s: %s (%s)", final_url, type(exc).__name__, exc)
        return None

    return extract_apply_url_from_html(body, final_url, source=source)
