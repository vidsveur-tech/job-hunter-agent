import asyncio
import logging
import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional, Union

from src.fetchers.base import BaseJobFetcher, clean_html
from src.models.config_models import ATSBoardConfig, SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers.teamtailor")

TT_NS = {"tt": "https://teamtailor.com/locations"}


class TeamtailorFetcher(BaseJobFetcher):
    """
    Прямой коннектор к публичному RSS-фиду Teamtailor:
    GET https://{host}/jobs.rss
    """

    def __init__(self, boards: Optional[List[Union[str, ATSBoardConfig, Dict[str, Any]]]] = None):
        super().__init__(name="Teamtailor ATS RSS", is_free=True)
        self.boards = boards
        self.headers["Accept"] = "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8"

    @staticmethod
    def _normalize_board(entry: Union[str, ATSBoardConfig, Dict[str, Any]]) -> ATSBoardConfig:
        if isinstance(entry, ATSBoardConfig):
            return entry
        if isinstance(entry, dict):
            return ATSBoardConfig(**entry)
        return ATSBoardConfig(slug=str(entry).strip())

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

    @staticmethod
    def _parse_pub_date(raw_date: Optional[str]) -> Optional[str]:
        if not raw_date:
            return None
        try:
            return parsedate_to_datetime(raw_date.strip()).isoformat()
        except Exception:
            return raw_date.strip()

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        raw_boards = self.boards if self.boards is not None else search_profile.ats.teamtailor
        if not raw_boards:
            logger.info(f"[{self.name}] Список Teamtailor досок пуст.")
            return []

        board_configs = [self._normalize_board(b) for b in raw_boards]

        async with self.get_client() as client:
            tasks = [self._fetch_board(client, b, search_profile) for b in board_configs]
            results = await asyncio.gather(*tasks, return_exceptions=True)

        jobs: List[JobPosting] = []
        for b, res in zip(board_configs, results):
            if isinstance(res, list):
                jobs.extend(res)
            elif isinstance(res, Exception):
                logger.warning(f"[{self.name}] Ошибка получения вакансий для '{b.slug}': {res}")

        logger.info(f"[{self.name}] Собрано вакансий ({len(board_configs)} досок): {len(jobs)}")
        return jobs

    async def _fetch_board(self, client, board: ATSBoardConfig, search_profile: SearchProfile) -> List[JobPosting]:
        url = self._build_rss_url(board.slug)
        response = await client.get(url)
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
            if not title:
                return None

            title_lower = title.lower()
            keywords = search_profile.keywords.mandatory_any or ["qa", "quality assurance", "test", "automation"]
            if not any(re.search(rf"\b{re.escape(kw.lower())}\b", title_lower) for kw in keywords):
                return None

            link = (item.findtext("link") or "").strip()
            raw_desc = item.findtext("description") or ""
            desc_plain = clean_html(raw_desc)
            desc_lower = desc_plain.lower()

            remote_status = (item.findtext("remoteStatus") or "").strip().lower()
            if remote_status in ("fully", "remote"):
                is_remote = True
            elif remote_status in ("none", "onsite", "on-site", "hybrid"):
                is_remote = False
            else:
                remote_markers = ["remote", "anywhere", "distributed", "work from home", "wfh"]
                non_remote_markers = ["hybrid", "on-site", "onsite", "in-office", "office-based"]
                is_remote = (
                    (any(m in title_lower for m in remote_markers) or any(m in desc_lower for m in remote_markers))
                    and not any(m in title_lower for m in non_remote_markers)
                )

            if search_profile.work_format.remote_only and not is_remote:
                return None

            loc_name = self._extract_location(item, is_remote)
            loc_lower = loc_name.lower()
            if search_profile.excluded_regions:
                if any(re.search(rf"\b{re.escape(reg.lower())}\b", loc_lower) for reg in search_profile.excluded_regions):
                    return None

            department = (item.findtext("tt:department", "", TT_NS) or "").strip()
            if department and department.lower() not in desc_lower:
                desc_plain = f"Department: {department}\n{desc_plain}" if desc_plain else f"Department: {department}"

            desc_lines = [line for line in desc_plain.split("\n") if len(line) > 30]
            summary = desc_lines[:3] if desc_lines else ["Смотрите подробное описание по ссылке."]

            published_at = self._parse_pub_date(item.findtext("pubDate"))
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
                description_summary=summary,
                description_full=desc_plain,
                published_at=published_at,
                updated_at=published_at,
                domain=domain,
                custom_notes=notes or "",
            )
        except Exception as e:
            logger.warning(f"[{self.name}] Ошибка разбора вакансии ({slug}): {e}")
            return None
