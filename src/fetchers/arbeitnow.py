import logging
from typing import List, Optional

from src.fetchers.base import (
    BaseJobFetcher,
    build_description_summary,
    clean_html,
    matches_title_keywords,
    normalize_published_at,
)
from src.models.config_models import SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers.arbeitnow")


class ArbeitnowFetcher(BaseJobFetcher):
    BASE_URL = "https://www.arbeitnow.com/api/job-board-api"

    def __init__(self):
        super().__init__(name="Arbeitnow (arbeitnow.com)", is_free=True)

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        jobs: List[JobPosting] = []

        async with self.get_client() as client:
            for page in range(1, 6):
                response = await self.request_with_retry(client, "GET", self.BASE_URL, params={"page": page})
                if response.status_code != 200:
                    logger.warning(f"[{self.name}] Ошибка API (page {page}) {response.status_code}: {response.text}")
                    break

                data = response.json()
                items = data.get("data", [])
                if not items:
                    break

                for item in items:
                    job = self._parse_item(item, search_profile)
                    if job:
                        jobs.append(job)

        logger.info(f"[{self.name}] Найдено вакансий: {len(jobs)}")
        return jobs

    def _parse_item(self, item: dict, search_profile: SearchProfile) -> Optional[JobPosting]:
        try:
            title = item.get("title", "")
            if not matches_title_keywords(title, search_profile.keywords.mandatory_any):
                return None

            is_remote = bool(item.get("remote", False))
            if search_profile.work_format.remote_only and not is_remote:
                return None

            slug = item.get("slug") or item.get("id") or title
            company = item.get("company_name", "Не указана")
            direct_url = item.get("url", f"https://www.arbeitnow.com/view/{slug}")
            raw_loc = item.get("location") or ""
            location = (
                f"{raw_loc} (Remote)"
                if (is_remote and raw_loc and "remote" not in raw_loc.lower())
                else (raw_loc or ("Europe / Remote" if is_remote else "Не указана"))
            )

            cleaned_desc = clean_html(item.get("description", ""))
            published_at = normalize_published_at(item.get("created_at"))

            return JobPosting(
                external_id=str(slug),
                source="Arbeitnow",
                title=title,
                company=company,
                location=location,
                is_remote=is_remote,
                direct_url=direct_url,
                salary=SalaryInfo(raw="Не указана"),
                description_summary=build_description_summary(cleaned_desc),
                description_full=cleaned_desc,
                published_at=published_at,
                updated_at=published_at,
            )
        except Exception as e:
            logger.debug(f"[{self.name}] Ошибка разбора вакансии: {e}")
            return None
