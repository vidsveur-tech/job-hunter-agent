import logging
import re
import xml.etree.ElementTree as ET
from typing import List, Optional

import httpx

from src.fetchers.ats_base import ATSBoardEntry, BaseATSFetcher
from src.fetchers.base import (
    build_description_summary,
    clean_html,
    detect_remote,
    is_excluded_region,
    matches_title_keywords,
    normalize_published_at,
)
from src.models.config_models import ATSBoardConfig, SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers.teamtailor")

TT_NS = {"tt": "https://teamtailor.com/locations"}


class TeamtailorFetcher(BaseATSFetcher):
    """
    Прямой коннектор к публичному RSS-фиду Teamtailor:
    GET https://{host}/jobs.rss
    """

    ats_profile_attr = "teamtailor"

    def __init__(self, boards: Optional[List[ATSBoardEntry]] = None):
        super().__init__(name="Teamtailor ATS RSS", boards=boards, is_free=True)
        self.boards = boards
        self.headers["Accept"] = "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8"

    @staticmethod
    def _build_rss_url(slug: str) -> str:
        raw = slug.strip().rstrip("/")
        if raw.startswith(("http://", "https://")):
            if raw.endswith("/jobs.rss"):
                return raw
            if raw.endswith("/jobs"):
                return f"{raw}.rss"
            return f"{raw}/jobs.rss"
        if "." in raw:
            return f"https://{raw}/jobs.rss"
        return f"https://{raw}.teamtailor.com/jobs.rss"

    @staticmethod
    def _extract_location(item: ET.Element, is_remote: bool) -> str:
        parts: List[str] = []
        for loc in item.findall("tt:locations/tt:location", TT_NS):
            city = (loc.findtext("tt:city", "", TT_NS) or "").strip()
            country = (loc.findtext("tt:country", "", TT_NS) or "").strip()
            name = (loc.findtext("tt:name", "", TT_NS) or "").strip()
            label = ", ".join(p for p in [city, country] if p) or name
            if label and label not in parts:
                parts.append(label)
        if parts:
            loc_str = "; ".join(parts)
            return f"Remote ({loc_str})" if is_remote and "remote" not in loc_str.lower() else loc_str
        return "Remote" if is_remote else "Не указана"

    @staticmethod
    def _extract_external_id(item: ET.Element, link: str) -> str:
        guid = (item.findtext("guid") or "").strip()
        if guid:
            return guid
        match = re.search(r"/jobs/(\d+)", link)
        return match.group(1) if match else link

    async def _fetch_board(
        self,
        client: httpx.AsyncClient,
        board: ATSBoardConfig,
        search_profile: SearchProfile,
    ) -> List[JobPosting]:
        url = self._build_rss_url(board.slug)
        response = await self.request_with_retry(client, "GET", url)
        if response.status_code != 200:
            logger.warning(f"[{self.name}] HTTP {response.status_code} для '{board.slug}' ({url})")
            return []

        return self.parse_rss(
            response.text,
            board.slug,
            search_profile,
            domain=board.domain,
            company_override=board.name,
            notes=board.notes,
        )

    def parse_rss(
        self,
        xml_text: str,
        slug: str,
        search_profile: SearchProfile,
        domain: Optional[str] = None,
        company_override: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> List[JobPosting]:
        root = ET.fromstring(xml_text)
        channel_title = (root.findtext("./channel/title") or "").strip()
        company_name = company_override or channel_title or slug.split(".")[0].replace("-", " ").title()

        postings: List[JobPosting] = []
        for item in root.findall("./channel/item"):
            job = self._parse_item(
                item,
                slug=slug,
                company_name=company_name,
                search_profile=search_profile,
                domain=domain,
                notes=notes,
            )
            if job:
                postings.append(job)
        return postings

    def _parse_item(
        self,
        item: ET.Element,
        slug: str,
        company_name: str,
        search_profile: SearchProfile,
        domain: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> Optional[JobPosting]:
        try:
            title = (item.findtext("title") or "").strip()
            if not matches_title_keywords(title, search_profile.keywords.mandatory_any):
                return None

            link = (item.findtext("link") or "").strip()
            desc_plain = clean_html(item.findtext("description") or "")
            remote_status = (item.findtext("remoteStatus") or "").strip()

            is_remote = detect_remote(
                "",
                title=title,
                workplace_type=remote_status,
                description=desc_plain,
            )

            if search_profile.work_format.remote_only and not is_remote:
                return None

            loc_name = self._extract_location(item, is_remote)
            if is_excluded_region(loc_name, search_profile.excluded_regions):
                return None

            department = (item.findtext("tt:department", "", TT_NS) or "").strip()
            if department and department.lower() not in desc_plain.lower():
                desc_plain = f"Department: {department}\n{desc_plain}" if desc_plain else f"Department: {department}"

            published_at = normalize_published_at(item.findtext("pubDate"))
            external_id = self._extract_external_id(item, link)
            source_slug = slug.replace("https://", "").replace("http://", "").split("/")[0]

            return JobPosting(
                external_id=external_id,
                source=f"Teamtailor ({source_slug})",
                title=title,
                company=company_name,
                location=loc_name,
                is_remote=is_remote,
                direct_url=link,
                salary=SalaryInfo(raw="Не указана"),
                description_summary=build_description_summary(desc_plain),
                description_full=desc_plain,
                published_at=published_at,
                updated_at=published_at,
                domain=domain,
                custom_notes=notes or "",
            )
        except Exception as e:
            logger.debug(f"[{self.name}] Ошибка разбора вакансии ({slug}): {e}")
            return None
