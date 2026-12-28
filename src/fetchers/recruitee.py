import asyncio
import logging
import re
from typing import Any, Dict, List, Optional, Union

from src.fetchers.base import BaseJobFetcher, clean_html
from src.models.config_models import ATSBoardConfig, SearchProfile
from src.models.job import JobPosting

logger = logging.getLogger("job_hunter.fetchers.recruitee")


class RecruiteeFetcher(BaseJobFetcher):
    """
    Прямой коннектор к Recruitee Public Careers API:
    - GET https://{slug}.recruitee.com/api/offers/
    """

    def __init__(self, companies: Optional[List[Union[str, ATSBoardConfig, Dict[str, Any]]]] = None):
        super().__init__(name="Recruitee ATS API", is_free=True)
        self.companies = companies

    @staticmethod
    def _normalize_board(entry: Union[str, ATSBoardConfig, Dict[str, Any]]) -> ATSBoardConfig:
        if isinstance(entry, ATSBoardConfig):
            return entry
        if isinstance(entry, dict):
            return ATSBoardConfig(**entry)
        return ATSBoardConfig(slug=str(entry).strip())

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        raw_companies = self.companies if self.companies is not None else search_profile.ats.recruitee
        if not raw_companies:
            logger.info(f"[{self.name}] Список company slugs пуст.")
            return []

        board_configs = [self._normalize_board(c) for c in raw_companies]

        async with self.get_client() as client:
            tasks = [self._fetch_company(client, b, search_profile) for b in board_configs]
            results = await asyncio.gather(*tasks, return_exceptions=True)

        jobs: List[JobPosting] = []
        for b, res in zip(board_configs, results):
            if isinstance(res, list):
                jobs.extend(res)
            elif isinstance(res, Exception):
                logger.warning(f"[{self.name}] Ошибка получения вакансий для '{b.slug}': {res}")

        logger.info(f"[{self.name}] Собрано вакансий ({len(board_configs)} компаний): {len(jobs)}")
        return jobs

    async def _fetch_company(
        self,
        client,
        board: ATSBoardConfig,
        search_profile: SearchProfile,
    ) -> List[JobPosting]:
        slug = board.slug
        url = f"https://{slug}.recruitee.com/api/offers/"
        response = await client.get(url, headers={"Accept": "application/json"})
        if response.status_code != 200:
            logger.warning(f"[{self.name}] HTTP {response.status_code} для компании '{slug}'")
            return []

        data = response.json()
        offers = data.get("offers", [])
        if not isinstance(offers, list):
            return []

        postings: List[JobPosting] = []
        for item in offers:
            job = self._parse_item(
                item,
                slug,
                search_profile,
                company_override=board.name,
                domain=board.domain,
                notes=board.notes,
            )
            if job:
                postings.append(job)

        return postings

    @staticmethod
    def _format_location(item: Dict[str, Any], is_remote: bool) -> str:
        loc = str(item.get("location") or "").strip()
        country = str(item.get("country") or "").strip()
        city = str(item.get("city") or "").strip()

        if loc and loc.lower() not in ("remote", "remote job"):
            return loc

        place_parts = []
        if city:
            place_parts.append(city)
        if country and country.lower() != city.lower():
            place_parts.append(country)

        if is_remote:
            place = ", ".join(place_parts)
            if place:
                return f"{place} (Remote)"
            return loc or "Remote"

        joined = ", ".join(place_parts)
        return joined or loc or "Не указана"

    def _parse_item(
        self,
        item: Dict[str, Any],
        slug: str,
        search_profile: SearchProfile,
        company_override: Optional[str] = None,
        domain: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> Optional[JobPosting]:
        try:
            title = str(item.get("title") or "").strip()
            if not title:
                return None

            title_lower = title.lower()
            keywords = search_profile.keywords.mandatory_any or ["qa", "quality assurance", "test", "automation"]
            if not any(re.search(rf"\b{re.escape(kw.lower())}\b", title_lower) for kw in keywords):
                return None

            loc_raw = str(item.get("location") or "").lower()
            is_remote = bool(item.get("remote")) or "remote" in loc_raw
            if search_profile.work_format.remote_only and not is_remote:
                return None

            loc_str = self._format_location(item, is_remote)
            if search_profile.excluded_regions:
                loc_lower = loc_str.lower()
                if any(re.search(rf"\b{re.escape(reg.lower())}\b", loc_lower) for reg in search_profile.excluded_regions):
                    return None

            desc_html_parts = [
                str(item.get("description") or ""),
                str(item.get("requirements") or ""),
            ]
            cleaned_desc = clean_html("\n".join(p for p in desc_html_parts if p))
            desc_lines = [line for line in cleaned_desc.split("\n") if len(line) > 30]
            summary = desc_lines[:3] if desc_lines else ["Смотрите подробное описание по ссылке."]

            external_id = str(item.get("id") or item.get("slug") or title).strip()
            direct_url = str(item.get("careers_url") or f"https://{slug}.recruitee.com/o/{item.get('slug', '')}").strip()
            company_name = company_override or slug.replace("-", " ").replace("_", " ").title()
            published_at = item.get("published_at") or item.get("created_at")

            return JobPosting(
                external_id=external_id,
                source=f"Recruitee ({slug})",
                title=title,
                company=company_name,
                location=loc_str,
                is_remote=is_remote,
                direct_url=direct_url,
                description_summary=summary,
                description_full=cleaned_desc,
                published_at=published_at,
                updated_at=published_at,
                domain=domain,
                custom_notes=notes,
            )
        except Exception as e:
            logger.warning(f"[{self.name}] Ошибка разбора вакансии ({slug}): {e}")
            return None
