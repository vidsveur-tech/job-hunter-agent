import logging
from typing import List, Optional

from src.fetchers.base import (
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

logger = logging.getLogger("job_hunter.fetchers.jobicy")


class JobicyFetcher(BaseJobFetcher):
    BASE_URL = "https://jobicy.com/api/v2/remote-jobs"

    def __init__(self):
        super().__init__(name="Jobicy (jobicy.com)", is_free=True)

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        jobs: List[JobPosting] = []
        seen_ids = set()

        async with self.get_client() as client:
            for tag in ["qa", "testing", "dev", "engineering", "automation"]:
                params = {"count": 50, "tag": tag}
                response = await self.request_with_retry(client, "GET", self.BASE_URL, params=params)
                if response.status_code != 200:
                    logger.warning(f"[{self.name}] Ошибка API ({tag}) {response.status_code}: {response.text[:150]}")
                    continue

                data = response.json()
                items = data.get("jobs", [])
                if not isinstance(items, list):
                    continue

                for item in items:
                    job_id = str(item.get("id", ""))
                    if job_id in seen_ids:
                        continue
                    seen_ids.add(job_id)

                    job = self._parse_item(item, search_profile)
                    if job:
                        jobs.append(job)

        logger.info(f"[{self.name}] Найдено вакансий: {len(jobs)}")
        return jobs

    def _parse_item(self, item: dict, search_profile: SearchProfile) -> Optional[JobPosting]:
        try:
            title = item.get("jobTitle", "")
            if not matches_title_keywords(title, search_profile.keywords.mandatory_any):
                return None

            job_id = str(item.get("id", ""))
            company = item.get("companyName", "Не указана")
            direct_url = item.get("url", f"https://jobicy.com/jobs/{job_id}")
            location = item.get("jobGeo", "Worldwide Remote") or "Worldwide Remote"

            if is_excluded_region(location, search_profile.excluded_regions):
                return None

            cleaned_desc = clean_html(item.get("jobDescription", ""))
            salary_info = build_salary_info(
                item.get("annualSalaryMin"),
                item.get("annualSalaryMax"),
                currency=item.get("salaryCurrency", "USD"),
            )
            published_at = normalize_published_at(item.get("pubDate"))

            return JobPosting(
                external_id=job_id,
                source="Jobicy",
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
