import html as _html
import json
import logging
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import httpx

logger = logging.getLogger("job_hunter.services.aggregator_apply_parser")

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

_ONCLICK_URL_RE = re.compile(
    r"(?:window\.open|location\.href\s*=|location\.assign)\s*\(\s*['\"](https?://[^'\"]+|//[^'\"]+)['\"]",
    re.IGNORECASE,
)

_META_REFRESH_URL_RE = re.compile(r"url\s*=\s*['\"]?([^'\";\s>]+)", re.IGNORECASE)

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

_MAX_UNWRAP_DEPTH = 3


def _normalize_host(host: str) -> str:
    h = (host or "").strip().lower().rstrip(".")
    if h.startswith("www."):
        h = h[4:]
    return h


def _host_matches_domain(host: str, domains: Iterable[str]) -> bool:
    h = _normalize_host(host)
    if not h:
        return False
    for domain in domains:
        d = domain.lower().lstrip(".")
        if h == d or h.endswith("." + d):
            return True
    return False


def _same_site_domain(host_a: str, host_b: str) -> bool:
    a = _normalize_host(host_a)
    b = _normalize_host(host_b)
    if not a or not b:
        return False
    if a == b:
        return True
    return a.endswith("." + b) or b.endswith("." + a)


def is_aggregator_url(url: str) -> bool:
    """Return True if URL points to a known job aggregator or board domain."""
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urlparse(url.strip())
    except Exception:
        return False
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    host = _normalize_host(parsed.hostname or "")
    if not host:
        return False
    if _host_matches_domain(host, AGGREGATOR_DOMAINS):
        return True
    if _AGGREGATOR_HOST_RE.match(host):
        return True
    return False


def _is_known_ats_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        return _host_matches_domain(parsed.hostname or "", KNOWN_ATS_DOMAINS)
    except Exception:
        return False


def _unwrap_redirect_url(url: str) -> str:
    """Unwrap known redirect/tracking query parameters when they contain an http(s) URL."""
    current = (url or "").strip()
    for _ in range(_MAX_UNWRAP_DEPTH):
        try:
            parsed = urlparse(current)
        except Exception:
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
                except Exception:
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


def _normalize_candidate(raw_url: str, page_url: str) -> Optional[str]:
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
        except Exception:
            return None
    cleaned = _unwrap_redirect_url(cleaned)
    try:
        parsed = urlparse(cleaned)
    except Exception:
        return None
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        return None
    return cleaned


def _is_valid_external_apply_url(url: str, page_url: str) -> bool:
    """Reject aggregator, same-domain, social, infrastructure, and non-apply URLs."""
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    host = _normalize_host(parsed.hostname or "")
    if not host or "." not in host:
        return False

    # Reject same domain as the page being parsed.
    if page_url:
        try:
            page_host = _normalize_host(urlparse(page_url).hostname or "")
            if _same_site_domain(host, page_host):
                return False
        except Exception:
            pass

    if is_aggregator_url(url):
        return False
    if _host_matches_domain(host, SOCIAL_DOMAINS):
        return False
    if _host_matches_domain(host, IGNORED_DOMAINS):
        return False

    path = parsed.path or ""
    if _STATIC_EXT_RE.search(path):
        return False
    if _NON_APPLY_PATH_RE.search(path):
        return False

    return True


def _clean_and_validate(raw_url: str, page_url: str) -> Optional[str]:
    normalized = _normalize_candidate(raw_url, page_url)
    if not normalized:
        return None
    if not _is_valid_external_apply_url(normalized, page_url):
        return None
    return normalized


@dataclass
class _LinkRecord:
    href: str
    attrs: Dict[str, str]
    text: str = ""
    tag: str = "a"

    @property
    def combined_attrs(self) -> str:
        return " ".join(
            [
                self.attrs.get("class", ""),
                self.attrs.get("id", ""),
                self.attrs.get("data-testid", ""),
                self.attrs.get("aria-label", ""),
                self.attrs.get("title", ""),
                self.attrs.get("rel", ""),
            ]
        )


@dataclass
class _ParsedPage:
    links: List[_LinkRecord] = field(default_factory=list)
    data_urls: List[_LinkRecord] = field(default_factory=list)
    forms: List[_LinkRecord] = field(default_factory=list)
    json_ld_blocks: List[str] = field(default_factory=list)
    json_script_blocks: List[str] = field(default_factory=list)
    inline_scripts: List[str] = field(default_factory=list)
    meta_refresh_urls: List[str] = field(default_factory=list)


_DATA_URL_ATTRS: Tuple[str, ...] = (
    "data-apply-url",
    "data-external-apply-url",
    "data-external-url",
    "data-apply",
    "data-url",
    "data-href",
    "data-target-url",
    "data-link",
)


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.page = _ParsedPage()
        self._active_link: Optional[_LinkRecord] = None
        self._active_text_parts: List[str] = []
        self._active_script_kind: Optional[str] = None
        self._active_script_parts: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        attr_map: Dict[str, str] = {}
        for k, v in attrs:
            if k:
                attr_map[k.lower()] = v or ""

        if t == "a":
            href = attr_map.get("href", "")
            rec = _LinkRecord(href=href, attrs=attr_map, tag="a")
            self._active_link = rec
            self._active_text_parts = []
            # Also capture explicit data-*-url attributes on <a>
            for dk in _DATA_URL_ATTRS:
                dv = attr_map.get(dk, "")
                if dv:
                    self.page.data_urls.append(_LinkRecord(href=dv, attrs=attr_map, tag=f"a:{dk}"))
            onclick = attr_map.get("onclick", "")
            if onclick:
                for m in _ONCLICK_URL_RE.finditer(onclick):
                    self.page.data_urls.append(_LinkRecord(href=m.group(1), attrs=attr_map, tag="a:onclick"))
            return

        if t == "button" or attr_map.get("role", "").lower() == "button":
            for dk in _DATA_URL_ATTRS:
                dv = attr_map.get(dk, "")
                if dv:
                    self.page.data_urls.append(_LinkRecord(href=dv, attrs=attr_map, tag=f"{t}:{dk}"))
            onclick = attr_map.get("onclick", "")
            if onclick:
                for m in _ONCLICK_URL_RE.finditer(onclick):
                    self.page.data_urls.append(_LinkRecord(href=m.group(1), attrs=attr_map, tag=f"{t}:onclick"))
            if self._active_link is None:
                rec = _LinkRecord(href="", attrs=attr_map, tag=t)
                self._active_link = rec
                self._active_text_parts = []
            return

        if t == "form":
            action = attr_map.get("action", "")
            if action:
                self.page.forms.append(_LinkRecord(href=action, attrs=attr_map, tag="form"))
            return

        if t == "meta":
            http_equiv = attr_map.get("http-equiv", "").lower()
            if http_equiv == "refresh":
                content = attr_map.get("content", "")
                m = _META_REFRESH_URL_RE.search(content)
                if m:
                    self.page.meta_refresh_urls.append(m.group(1))
            return

        if t == "script":
            stype = attr_map.get("type", "").lower().strip()
            sid = attr_map.get("id", "").lower().strip()
            if stype == "application/ld+json":
                self._active_script_kind = "ld"
            elif stype == "application/json" or sid == "__next_data__":
                self._active_script_kind = "json"
            else:
                self._active_script_kind = "inline"
            self._active_script_parts = []
            return

        # Any other element carrying explicit apply data attributes
        for dk in ("data-apply-url", "data-external-apply-url", "data-external-url"):
            dv = attr_map.get(dk, "")
            if dv:
                self.page.data_urls.append(_LinkRecord(href=dv, attrs=attr_map, tag=f"{t}:{dk}"))

    def handle_data(self, data: str) -> None:
        if self._active_link is not None and data:
            self._active_text_parts.append(data)
        if self._active_script_kind is not None and data:
            self._active_script_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if self._active_link is not None and t == self._active_link.tag:
            text = re.sub(r"\s+", " ", "".join(self._active_text_parts)).strip()
            self._active_link.text = text
            if self._active_link.tag == "a":
                self.page.links.append(self._active_link)
            else:
                # Attach collected button text to any matching data_urls from this element
                if text:
                    for rec in reversed(self.page.data_urls):
                        if rec.attrs is self._active_link.attrs and not rec.text:
                            rec.text = text
                        elif rec.attrs is not self._active_link.attrs:
                            break
            self._active_link = None
            self._active_text_parts = []
            return

        if self._active_script_kind is not None and t == "script":
            content = "".join(self._active_script_parts).strip()
            if content:
                if self._active_script_kind == "ld":
                    self.page.json_ld_blocks.append(content)
                elif self._active_script_kind == "json":
                    self.page.json_script_blocks.append(content)
                else:
                    self.page.inline_scripts.append(content)
            self._active_script_kind = None
            self._active_script_parts = []

    def error(self, message: str) -> None:  # pragma: no cover - defensive
        pass


def _parse_html(html_text: str) -> _ParsedPage:
    parser = _PageParser()
    try:
        parser.feed(html_text)
        parser.close()
    except Exception:
        # Return whatever was parsed before the error.
        pass
    return parser.page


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
        except Exception:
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
        except Exception:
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
        except Exception:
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
    except Exception:
        logger.debug("Failed to extract apply URL from %s", page_url, exc_info=True)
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
    except Exception:
        host = ""
    if host and _host_matches_domain(host, SPAM_HOST_DOMAINS):
        logger.debug("Skipping spam/free-host page %s", url)
        return None

    try:
        resp = await client.get(url)
    except Exception as exc:
        logger.debug("Fetch failed for %s: %s", url, type(exc).__name__)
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
    except Exception:
        return None

    return extract_apply_url_from_html(body, final_url, source=source)
