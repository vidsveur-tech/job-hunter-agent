import logging
from typing import List, Optional

from src.fetchers.base import (
    DEFAULT_USER_AGENT,
    BaseJobFetcher,
    build_description_summary,
    build_salary_info,
    clean_html,
    is_excluded_region,
    matches_title_keywords,
    normalize_published_at,
)
from src.models.config_models import SearchProfile
from src.models.job import JobPosting

logger = logging.getLogger("job_hunter.fetchers.remoteok")


class RemoteOKFetcher(BaseJobFetcher):
    BASE_URL = "https://remoteok.com/api"

    def __init__(self):
        super().__init__(name="RemoteOK (remoteok.com)", is_free=True)
        self.headers = {
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept": "application/json",
        }

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        jobs: List[JobPosting] = []

        async with self.get_client() as client:
            response = await self.request_with_retry(client, "GET", self.BASE_URL)
            if response.status_code != 200:
                logger.warning(f"[{self.name}] Ошибка API {response.status_code}: {response.text[:200]}")
                return []

            items = response.json()
            if not isinstance(items, list):
                return []

            for item in items:
                if not isinstance(item, dict) or "position" not in item:
                    continue
                job = self._parse_item(item, search_profile)
                if job:
                    jobs.append(job)

        logger.info(f"[{self.name}] Найдено вакансий: {len(jobs)}")
        return jobs

    def _parse_item(self, item: dict, search_profile: SearchProfile) -> Optional[JobPosting]:
        try:
            title = item.get("position", "")
            if not matches_title_keywords(title, search_profile.keywords.mandatory_any):
                return None

            job_id = str(item.get("id", ""))
            company = item.get("company", "Не указана")
            direct_url = item.get("url") or f"https://remoteok.com/remote-jobs/{job_id}"
            location = item.get("location", "Worldwide Remote") or "Worldwide Remote"

            if is_excluded_region(location, search_profile.excluded_regions):
                return None

            cleaned_desc = clean_html(item.get("description", ""))
            salary_info = build_salary_info(item.get("salary_min"), item.get("salary_max"), currency="USD")
            published_at = normalize_published_at(item.get("date"))

            return JobPosting(
                external_id=job_id,
                source="RemoteOK",
                title=title,
                company=company,
                location=location,
                is_remote=True,
                direct_url=direct_url,
                salary=salary_info,
                description_summary=build_description_summary(cleaned_desc),
                description_full=cleaned_desc,
                published_at=published_at,
                updated_at=published_at,
            )
        except Exception as e:
            logger.debug(f"[{self.name}] Ошибка разбора вакансии: {e}")
            return None
