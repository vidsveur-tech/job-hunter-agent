import logging
import re
from typing import Any, Dict, List, Optional

from src.fetchers.base import BaseJobFetcher, clean_html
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

        try:
            async with self.get_client() as client:
                response = await client.get(self.API_URL, params={"content": "true"})
                if response.status_code != 200:
                    logger.warning(f"[{self.name}] Ошибка API {response.status_code}: {response.text[:150]}")
                    return []

                data = response.json()
                raw_jobs = data.get("jobs", [])
                if not isinstance(raw_jobs, list):
                    return []

                for item in raw_jobs:
                    job = self._parse_item(item, search_profile)
                    if job:
                        jobs.append(job)

        except Exception as e:
            logger.error(f"[{self.name}] Ошибка при сборе вакансий Miro: {e}", exc_info=True)

        logger.info(f"[{self.name}] Собрано вакансий: {len(jobs)}")
        return jobs

    def _parse_item(self, item: Dict[str, Any], search_profile: SearchProfile) -> Optional[JobPosting]:
        title = (item.get("title") or "").strip()
        if not title:
            return None

        title_lower = title.lower()
        keywords = search_profile.keywords.mandatory_any or ["qa", "quality assurance", "test", "automation"]
        if not any(re.search(rf"\b{re.escape(kw.lower())}\b", title_lower) for kw in keywords):
            return None

        loc_obj = item.get("location") or {}
        location_str = (loc_obj.get("name") or "").strip() if isinstance(loc_obj, dict) else str(loc_obj).strip()
        is_remote = bool(
            re.search(r"\b(?:remote|anywhere|distributed|work from home)\b", f"{title} {location_str}", re.I)
        )
        if search_profile.work_format.remote_only and not is_remote:
            return None

        if search_profile.excluded_regions and location_str:
            loc_lower = location_str.lower()
            if any(re.search(rf"\b{re.escape(reg.lower())}\b", loc_lower) for reg in search_profile.excluded_regions):
                return None

        external_id = str(item.get("id", ""))
        direct_url = item.get("absolute_url") or f"https://job-boards.greenhouse.io/{self.BOARD_SLUG}/jobs/{external_id}"
        cleaned_desc = clean_html(item.get("content") or "")
        desc_lines = [l for l in cleaned_desc.split("\n") if len(l) > 30]
        summary = desc_lines[:3] if desc_lines else [f"Локация: {location_str or 'Не указана'}"]
        updated_at = item.get("updated_at")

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
