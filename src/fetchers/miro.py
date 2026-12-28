import logging
from typing import Any, Dict, List, Optional

from src.fetchers.base import (
    BaseJobFetcher,
    build_description_summary,
    clean_html,
    detect_remote,
    is_excluded_region,
    matches_title_keywords,
    normalize_published_at,
)
from src.models.config_models import SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers.miro")


class MiroFetcher(BaseJobFetcher):
    """Сборщик вакансий Miro через публичный Greenhouse API (realtimeboardglobal)."""

    BOARD_SLUG = "realtimeboardglobal"
    API_URL = f"https://boards-api.greenhouse.io/v1/boards/{BOARD_SLUG}/jobs"

    def __init__(self):
        super().__init__(name="Miro (Greenhouse)", is_free=True)

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        jobs: List[JobPosting] = []

        async with self.get_client() as client:
            response = await self.request_with_retry(client, "GET", self.API_URL, params={"content": "true"})
            if response.status_code != 200:
                logger.warning(f"[{self.name}] Ошибка API {response.status_code}: {response.text[:150]}")
                return []

            raw_jobs = response.json().get("jobs", [])
            if not isinstance(raw_jobs, list):
                return []

            for item in raw_jobs:
                job = self._parse_item(item, search_profile)
                if job:
                    jobs.append(job)

        logger.info(f"[{self.name}] Собрано вакансий: {len(jobs)}")
        return jobs

    def _parse_item(self, item: Dict[str, Any], search_profile: SearchProfile) -> Optional[JobPosting]:
        try:
            title = (item.get("title") or "").strip()
            if not matches_title_keywords(title, search_profile.keywords.mandatory_any):
                return None

            loc_obj = item.get("location") or {}
            location_str = (loc_obj.get("name") or "").strip() if isinstance(loc_obj, dict) else str(loc_obj).strip()
            is_remote = detect_remote(location_str, title=title)
            if search_profile.work_format.remote_only and not is_remote:
                return None

            if is_excluded_region(location_str, search_profile.excluded_regions):
                return None

            external_id = str(item.get("id", ""))
            direct_url = item.get("absolute_url") or f"https://job-boards.greenhouse.io/{self.BOARD_SLUG}/jobs/{external_id}"
            cleaned_desc = clean_html(item.get("content") or "")
            summary = build_description_summary(
                cleaned_desc,
                fallback=f"Локация: {location_str or 'Не указана'}",
            )
            updated_at = normalize_published_at(item.get("updated_at"))

            return JobPosting(
                external_id=external_id,
                source="Miro",
                title=title,
                company="Miro",
                location=location_str or ("Remote" if is_remote else "Amsterdam"),
                is_remote=is_remote,
                direct_url=direct_url,
                salary=SalaryInfo(raw="По договоренности (Miro)"),
                description_summary=summary,
                description_full=cleaned_desc,
                published_at=updated_at,
                updated_at=updated_at,
            )
        except Exception as e:
            logger.debug(f"[{self.name}] Ошибка разбора вакансии: {e}")
            return None
