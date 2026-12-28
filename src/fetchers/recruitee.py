import logging
from typing import Any, Dict, List, Optional

import httpx

from src.fetchers.ats_base import ATSBoardEntry, BaseATSFetcher
from src.fetchers.base import (
    build_description_summary,
    clean_html,
    is_excluded_region,
    matches_title_keywords,
    normalize_published_at,
)
from src.models.config_models import ATSBoardConfig, SearchProfile
from src.models.job import JobPosting

logger = logging.getLogger("job_hunter.fetchers.recruitee")


class RecruiteeFetcher(BaseATSFetcher):
    """
    Прямой коннектор к Recruitee Public Careers API:
    - GET https://{slug}.recruitee.com/api/offers/
    """

    ats_profile_attr = "recruitee"

    def __init__(self, companies: Optional[List[ATSBoardEntry]] = None):
        super().__init__(name="Recruitee ATS API", boards=companies, is_free=True)
        self.companies = companies

    async def _fetch_board(
        self,
        client: httpx.AsyncClient,
        board: ATSBoardConfig,
        search_profile: SearchProfile,
    ) -> List[JobPosting]:
        slug = board.slug
        url = f"https://{slug}.recruitee.com/api/offers/"
        response = await self.request_with_retry(client, "GET", url, headers={"Accept": "application/json"})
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
            return f"{place} (Remote)" if place else (loc or "Remote")

        return ", ".join(place_parts) or loc or "Не указана"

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
            if not matches_title_keywords(title, search_profile.keywords.mandatory_any):
                return None

            loc_raw = str(item.get("location") or "").lower()
            is_remote = bool(item.get("remote")) or "remote" in loc_raw
            if search_profile.work_format.remote_only and not is_remote:
                return None

            loc_str = self._format_location(item, is_remote)
            if is_excluded_region(loc_str, search_profile.excluded_regions):
                return None

            desc_html_parts = [
                str(item.get("description") or ""),
                str(item.get("requirements") or ""),
            ]
            cleaned_desc = clean_html("\n".join(p for p in desc_html_parts if p))

            external_id = str(item.get("id") or item.get("slug") or title).strip()
            direct_url = str(item.get("careers_url") or f"https://{slug}.recruitee.com/o/{item.get('slug', '')}").strip()
            company_name = company_override or self._format_company_name(slug)
            published_at = normalize_published_at(item.get("published_at") or item.get("created_at"))

            return JobPosting(
                external_id=external_id,
                source=f"Recruitee ({slug})",
                title=title,
                company=company_name,
                location=loc_str,
                is_remote=is_remote,
                direct_url=direct_url,
                description_summary=build_description_summary(cleaned_desc),
                description_full=cleaned_desc,
                published_at=published_at,
                updated_at=published_at,
                domain=domain,
                custom_notes=notes,
            )
        except Exception as e:
            logger.debug(f"[{self.name}] Ошибка разбора вакансии ({slug}): {e}")
            return None
