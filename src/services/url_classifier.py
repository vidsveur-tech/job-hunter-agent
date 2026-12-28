import html as _html
import logging
import re
from typing import FrozenSet, Iterable, Optional, Tuple
from urllib.parse import parse_qs, unquote, urljoin, urlparse

logger = logging.getLogger("job_hunter.services.url_classifier")

# Known job aggregator / board domains (exact or subdomain match).
AGGREGATOR_DOMAINS: Tuple[str, ...] = (
    "jobicy.com",
    "himalayas.app",
    "remoteok.com",
    "remoteok.io",
    "arbeitnow.com",
    "hh.ru",
    "hh.kz",
    "hh.by",
    "hh.uz",
    "headhunter.ru",
    "rabota.by",
    "jooble.org",
    "linkedin.com",
    "lnkd.in",
    "indeed.com",
    "glassdoor.com",
    "glassdoor.co.uk",
    "ziprecruiter.com",
    "monster.com",
    "wellfound.com",
    "angel.co",
    "weworkremotely.com",
    "flexjobs.com",
    "eurotechjobs.com",
    "career.habr.com",
    "habr.com",
    "superjob.ru",
    "geekjob.ru",
    "djinni.co",
    "dou.ua",
    "remotive.com",
    "workingnomads.com",
    "nodesk.co",
    "justremote.co",
    "dynamitejobs.com",
    "builtin.com",
    "simplyhired.com",
    "talent.com",
    "totaljobs.com",
    "reed.co.uk",
    "stepstone.de",
    "stepstone.com",
    "xing.com",
    "seek.com.au",
    "naukri.com",
)

# Multi-TLD aggregator patterns (e.g., adzuna.co.uk, adzuna.de, jooble.de).
_AGGREGATOR_HOST_RE = re.compile(
    r"^(?:[a-z0-9-]+\.)?(?:adzuna|jooble|indeed|glassdoor|monster|stepstone)\.[a-z.]{2,}$",
    re.IGNORECASE,
)

# Social networks & messaging platforms that are never direct application URLs.
SOCIAL_DOMAINS: Tuple[str, ...] = (
    "facebook.com",
    "fb.com",
    "twitter.com",
    "x.com",
    "instagram.com",
    "youtube.com",
    "youtu.be",
    "tiktok.com",
    "reddit.com",
    "pinterest.com",
    "t.me",
    "telegram.me",
    "telegram.org",
    "discord.gg",
    "discord.com",
    "whatsapp.com",
    "wa.me",
    "vk.com",
    "ok.ru",
    "medium.com",
    "substack.com",
    "threads.net",
    "bsky.app",
    "mastodon.social",
    "snapchat.com",
    "twitch.tv",
    "github.io",
)

# Free-hosting / spam-blog platforms commonly used in fake job redirects.
SPAM_HOST_DOMAINS: Tuple[str, ...] = (
    "likesyou.org",
    "infinityfreeapp.com",
    "epizy.com",
    "rf.gd",
    "000webhostapp.com",
)

# Non-apply infrastructure / CDN / widget / store domains.
IGNORED_DOMAINS: Tuple[str, ...] = (
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "googletagmanager.com",
    "google-analytics.com",
    "doubleclick.net",
    "googlesyndication.com",
    "cloudflare.com",
    "cdn.jsdelivr.net",
    "cookiebot.com",
    "onetrust.com",
    "schema.org",
    "w3.org",
    "apple.com",
    "apps.apple.com",
    "play.google.com",
    "chrome.google.com",
    "gravatar.com",
    "stripe.com",
    "paypal.com",
    "trustpilot.com",
) + SPAM_HOST_DOMAINS

# Known direct ATS host suffixes (used to boost confidence in generic fallback).
KNOWN_ATS_DOMAINS: Tuple[str, ...] = (
    "boards.greenhouse.io",
    "job-boards.greenhouse.io",
    "greenhouse.io",
    "jobs.lever.co",
    "lever.co",
    "jobs.ashbyhq.com",
    "ashbyhq.com",
    "apply.workable.com",
    "workable.com",
    "teamtailor.com",
    "recruitee.com",
    "jobs.smartrecruiters.com",
    "smartrecruiters.com",
    "myworkdayjobs.com",
    "bamboohr.com",
    "personio.com",
    "personio.de",
    "jobs.jobvite.com",
    "jobvite.com",
    "breezy.hr",
    "pinpointhq.com",
    "rippling.com",
    "icims.com",
    "taleo.net",
    "dover.com",
    "jazzhr.com",
    "applytojob.com",
)

# Exact hostnames that represent a direct employer careers page or ATS board.
DIRECT_EXACT_HOSTS: FrozenSet[str] = frozenset({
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
DIRECT_HOST_SUFFIXES: Tuple[str, ...] = (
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

# Non-official domains excluded from web search fallback candidates.
NON_OFFICIAL_HOST_SUFFIXES: Tuple[str, ...] = (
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

# Query parameters commonly used by tracking/redirect wrappers.
REDIRECT_PARAM_NAMES: Tuple[str, ...] = (
    "url",
    "u",
    "redirect",
    "redirect_url",
    "redirect_uri",
    "dest",
    "destination",
    "target",
    "next",
    "goto",
    "to",
    "link",
    "out",
    "r",
)

# Path segments indicating login/signup/legal/share/non-apply pages.
_NON_APPLY_PATH_RE = re.compile(
    r"(?:^|/)(?:"
    r"login|log-in|signin|sign-in|signup|sign-up|register|registration|"
    r"logout|log-out|auth|oauth|sso|forgot-password|reset-password|"
    r"account|settings|billing|pricing|subscribe|newsletter|"
    r"privacy|privacy-policy|terms|terms-of-service|tos|cookies|cookie-policy|legal|gdpr|"
    r"share|sharer|intent/tweet|dialog/share|"
    r"feed|rss|atom|sitemap"
    r")(?:/|$|\?)",
    re.IGNORECASE,
)

_STATIC_EXT_RE = re.compile(
    r"\.(?:css|js|mjs|png|jpe?g|gif|svg|ico|webp|avif|woff2?|ttf|eot|mp4|webm|mp3|zip|tar|gz|xml)$",
    re.IGNORECASE,
)

_MAX_UNWRAP_DEPTH = 3


def normalize_host(host: str) -> str:
    """Normalize a bare hostname: lowercase, strip trailing dot and leading www."""
    h = (host or "").strip().lower().rstrip(".")
    if h.startswith("www."):
        h = h[4:]
    return h


def extract_url_host(url: str) -> str:
    """Extract and normalize the hostname from an http(s) URL, or return empty string."""
    if not url or not isinstance(url, str):
        return ""
    try:
        parsed = urlparse(url.strip())
    except (ValueError, TypeError) as exc:
        logger.debug("Failed to parse URL %r in extract_url_host: %s", url, exc)
        return ""
    if parsed.scheme.lower() not in ("http", "https"):
        return ""
    return normalize_host(parsed.hostname or "")


def host_matches_domain(host: str, domains: Iterable[str]) -> bool:
    """Return True if host equals or is a subdomain of any entry in domains."""
    h = normalize_host(host)
    if not h:
        return False
    for domain in domains:
        d = domain.lower().lstrip(".")
        if h == d or h.endswith("." + d):
            return True
    return False


def same_site_domain(host_a: str, host_b: str) -> bool:
    """Return True if two hosts are equal or one is a subdomain of the other."""
    a = normalize_host(host_a)
    b = normalize_host(host_b)
    if not a or not b:
        return False
    if a == b:
        return True
    return a.endswith("." + b) or b.endswith("." + a)


def is_aggregator_url(url: str) -> bool:
    """Return True if URL points to a known job aggregator or board domain."""
    host = extract_url_host(url)
    if not host:
        return False
    if host_matches_domain(host, AGGREGATOR_DOMAINS):
        return True
    return bool(_AGGREGATOR_HOST_RE.match(host))


def is_known_ats_url(url: str) -> bool:
    """Return True if URL points to a known ATS domain."""
    try:
        parsed = urlparse(url)
        return host_matches_domain(parsed.hostname or "", KNOWN_ATS_DOMAINS)
    except (ValueError, TypeError) as exc:
        logger.debug("Failed to parse URL %r in is_known_ats_url: %s", url, exc)
        return False


def is_direct_official_url(url: str) -> bool:
    """Return True if url points to a whitelisted direct ATS or employer careers domain."""
    host = extract_url_host(url)
    if not host:
        return False
    if host in DIRECT_EXACT_HOSTS:
        return True
    return host_matches_domain(host, DIRECT_HOST_SUFFIXES)


def is_non_official_url(url: str) -> bool:
    """Return True if url is invalid, a known non-official site, or a job aggregator."""
    host = extract_url_host(url)
    if not host:
        return True
    if host_matches_domain(host, NON_OFFICIAL_HOST_SUFFIXES):
        return True
    return is_aggregator_url(url)


def unwrap_redirect_url(url: str) -> str:
    """Unwrap known redirect/tracking query parameters when they contain an http(s) URL."""
    current = (url or "").strip()
    for _ in range(_MAX_UNWRAP_DEPTH):
        try:
            parsed = urlparse(current)
        except (ValueError, TypeError) as exc:
            logger.debug("Failed to parse redirect URL %r: %s", current, exc)
            break
        if parsed.scheme.lower() not in ("http", "https"):
            break
        query = parse_qs(parsed.query, keep_blank_values=False)
        found: Optional[str] = None
        for key_lower in REDIRECT_PARAM_NAMES:
            for qk, values in query.items():
                if qk.lower() != key_lower or not values:
                    continue
                candidate = unquote(values[0]).strip()
                if candidate.startswith("//"):
                    candidate = "https:" + candidate
                try:
                    cp = urlparse(candidate)
                except (ValueError, TypeError) as exc:
                    logger.debug("Failed to parse unwrapped candidate URL %r: %s", candidate, exc)
                    continue
                if cp.scheme.lower() in ("http", "https") and cp.hostname:
                    found = candidate
                    break
            if found:
                break
        if not found or found == current:
            break
        current = found
    return current


def normalize_candidate_url(raw_url: str, page_url: str) -> Optional[str]:
    """Unescape, resolve relative URLs, and unwrap redirect query params."""
    if not raw_url or not isinstance(raw_url, str):
        return None
    cleaned = _html.unescape(raw_url).strip()
    # Handle JSON-escaped slashes like https:\/\/example.com
    cleaned = cleaned.replace(r"\/", "/")
    if not cleaned or cleaned.startswith("#"):
        return None
    lower = cleaned.lower()
    if lower.startswith(("mailto:", "tel:", "javascript:", "data:", "vbscript:", "ftp:")):
        return None
    if cleaned.startswith("//"):
        cleaned = "https:" + cleaned
    elif not lower.startswith(("http://", "https://")):
        if not page_url:
            return None
        try:
            cleaned = urljoin(page_url, cleaned)
        except (ValueError, TypeError) as exc:
            logger.debug("Failed to join URL %r with %r: %s", cleaned, page_url, exc)
            return None
    cleaned = unwrap_redirect_url(cleaned)
    try:
        parsed = urlparse(cleaned)
    except (ValueError, TypeError) as exc:
        logger.debug("Failed to parse normalized URL %r: %s", cleaned, exc)
        return None
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        return None
    return cleaned


def is_valid_external_apply_url(url: str, page_url: str) -> bool:
    """Reject aggregator, same-domain, social, infrastructure, and non-apply URLs."""
    try:
        parsed = urlparse(url)
    except (ValueError, TypeError) as exc:
        logger.debug("Failed to parse external apply URL %r: %s", url, exc)
        return False
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    host = normalize_host(parsed.hostname or "")
    if not host or "." not in host:
        return False

    # Reject same domain as the page being parsed.
    if page_url:
        try:
            page_host = normalize_host(urlparse(page_url).hostname or "")
            if same_site_domain(host, page_host):
                return False
        except (ValueError, TypeError) as exc:
            logger.debug("Failed to parse page_url %r while validating %r: %s", page_url, url, exc)

    if is_aggregator_url(url):
        return False
    if host_matches_domain(host, SOCIAL_DOMAINS):
        return False
    if host_matches_domain(host, IGNORED_DOMAINS):
        return False

    path = parsed.path or ""
    if _STATIC_EXT_RE.search(path):
        return False
    return not _NON_APPLY_PATH_RE.search(path)


def clean_and_validate_apply_url(raw_url: str, page_url: str) -> Optional[str]:
    """Normalize a candidate URL and verify it is a valid external apply link."""
    normalized = normalize_candidate_url(raw_url, page_url)
    if not normalized:
        return None
    if not is_valid_external_apply_url(normalized, page_url):
        return None
    return normalized
