import logging
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger("job_hunter.services.apply_html_parser")

_ONCLICK_URL_RE = re.compile(
    r"(?:window\.open|location\.href\s*=|location\.assign)\s*\(\s*['\"](https?://[^'\"]+|//[^'\"]+)['\"]",
    re.IGNORECASE,
)

_META_REFRESH_URL_RE = re.compile(r"url\s*=\s*['\"]?([^'\";\s>]+)", re.IGNORECASE)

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
    except (ValueError, TypeError, AssertionError) as exc:
        # Return whatever was parsed before the error.
        logger.debug("HTML parsing stopped early: %s (%s)", type(exc).__name__, exc)
    return parser.page


# Public aliases
LinkRecord = _LinkRecord
ParsedPage = _ParsedPage
PageParser = _PageParser
parse_html = _parse_html
