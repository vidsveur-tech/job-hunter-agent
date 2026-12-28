import logging
from typing import Any, Dict, List, Optional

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

logger = logging.getLogger("job_hunter.fetchers.lever")


class LeverFetcher(BaseATSFetcher):
    """
    Прямой коннектор к Lever Postings API:
    GET https://api.lever.co/v0/postings/{company_slug}?mode=json
    """

    BASE_URL = "https://api.lever.co/v0/postings"
    ats_profile_attr = "lever"

    def __init__(self, companies: Optional[List[ATSBoardEntry]] = None):
        super().__init__(name="Lever ATS API", boards=companies, is_free=True)
        self.companies = companies

    async def _fetch_board(
        self,
        client: httpx.AsyncClient,
        board: ATSBoardConfig,
        search_profile: SearchProfile,
    ) -> List[JobPosting]:
        slug = board.slug
        url = f"{self.BASE_URL}/{slug}?mode=json"
        response = await self.request_with_retry(client, "GET", url)
        if response.status_code != 200:
            logger.warning(f"[{self.name}] HTTP {response.status_code} для компании '{slug}'")
            return []

        data = response.json()
        if not isinstance(data, list):
            return []

        postings: List[JobPosting] = []
        for item in data:
            job = self._parse_item(item, slug, search_profile)
            if job:
                postings.append(job)

        return postings

    def _parse_item(self, item: Dict[str, Any], slug: str, search_profile: SearchProfile) -> Optional[JobPosting]:
        try:
            title = item.get("text", "").strip()
            if not matches_title_keywords(title, search_profile.keywords.mandatory_any):
                return None

            categories = item.get("categories") or {}
            workplace_type = str(item.get("workplaceType", ""))
            loc_cat = str(categories.get("location", ""))
            all_locs = categories.get("allLocations") or []
            raw_location = (loc_cat or ", ".join(all_locs) or item.get("country", "") or "").strip()

            is_remote = detect_remote(raw_location, title=title, workplace_type=workplace_type)
            location_str = raw_location or ("Remote" if is_remote else "Не указана")

            if search_profile.work_format.remote_only and not is_remote:
                return None
            if is_excluded_region(location_str, search_profile.excluded_regions):
                return None

            job_id = str(item.get("id", ""))
            direct_url = item.get("applyUrl") or item.get("hostedUrl") or f"https://jobs.lever.co/{slug}/{job_id}"

            desc_plain = item.get("descriptionPlain") or clean_html(item.get("description") or "")
            additional = clean_html(item.get("additional") or "")
            if additional:
                desc_plain = f"{desc_plain}\n\n{additional}"

            published_at = normalize_published_at(item.get("createdAt"))

            return JobPosting(
                external_id=job_id,
                source=f"Lever ({slug})",
                title=title,
                company=self._format_company_name(slug),
                location=location_str,
                is_remote=is_remote,
                direct_url=direct_url,
                salary=SalaryInfo(raw="Не указана"),
                description_summary=build_description_summary(desc_plain),
                description_full=desc_plain,
                published_at=published_at,
                updated_at=published_at,
            )
        except Exception as e:
            logger.debug(f"[{self.name}] Ошибка разбора вакансии ({slug}): {e}")
            return None
