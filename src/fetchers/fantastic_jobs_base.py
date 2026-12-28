import logging
from typing import Any, Dict, List, Optional

from src.config import settings
from src.fetchers.base import (
    BaseJobFetcher,
    build_description_summary,
    build_salary_info,
    clean_html,
    normalize_published_at,
)
from src.models.config_models import SearchProfile
from src.models.job import JobPosting

logger = logging.getLogger("job_hunter.fetchers.fantastic_jobs")


class FantasticJobsBaseFetcher(BaseJobFetcher):
    """
    Общий базовый коннектор для RapidAPI Fantastic.Jobs
    (Active Jobs DB и LinkedIn Job Search API).
    """

    BASE_URL: str = ""
    RAPIDAPI_HOST: str = ""
    DEFAULT_TITLE_QUERY = 'QA OR "Quality Assurance" OR SDET OR "Test Automation" OR AQA'
    EXTRA_PARAMS: Dict[str, str] = {}

    def __init__(self, name: str):
        super().__init__(name=name, is_free=False)
        self.api_key = settings.rapidapi_key

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _build_params(self) -> Dict[str, str]:
        params = {
            "time_frame": "24h",
            "limit": "100",
            "description_format": "text",
            "ai_work_arrangement": "Remote OK,Remote Solely",
            "organization_agency": "exclude",
            "title": self.DEFAULT_TITLE_QUERY,
            "location_advanced": "!'United States'",
        }
        if self.EXTRA_PARAMS:
            params.update(self.EXTRA_PARAMS)
        return params

    def _extract_job_id(self, item: Dict[str, Any]) -> str:
        return str(item.get("id", "")).strip()

    def _build_source(self, item: Dict[str, Any]) -> str:
        return self.name

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        if not self.is_configured:
            logger.info(f"[{self.name}] Пропущен: не указан RAPIDAPI_KEY в .env")
            return []

        headers = {
            "x-rapidapi-key": self.api_key or "",
            "x-rapidapi-host": self.RAPIDAPI_HOST,
            "accept": "application/json",
        }

        jobs: List[JobPosting] = []
        async with self.get_client() as client:
            response = await self.request_with_retry(
                client,
                "GET",
                self.BASE_URL,
                headers=headers,
                params=self._build_params(),
                timeout=30.0,
            )
            if response.status_code != 200:
                logger.warning(
                    f"[{self.name}] Ошибка API {response.status_code}: {response.text[:200]}"
                )
                return []

            data = response.json()
            results = data if isinstance(data, list) else data.get("data", [])
            for item in results:
                if not isinstance(item, dict):
                    continue
                job = self._parse_item(item)
                if job:
                    jobs.append(job)

        logger.info(f"[{self.name}] Найдено вакансий: {len(jobs)}")
        return jobs

    def _parse_item(self, item: Dict[str, Any]) -> Optional[JobPosting]:
        try:
            job_id = self._extract_job_id(item)
            title = (item.get("title") or "").strip()
            direct_url = (item.get("url") or "").strip()
            if not job_id or not title or not direct_url:
                return None

            company = (item.get("organization") or "Не указана").strip()

            locations = item.get("locations_normalized") or item.get("locations") or []
            if isinstance(locations, list):
                location = ", ".join(str(x) for x in locations if x) or "Remote"
            else:
                location = str(locations) or "Remote"

            arrangement = str(item.get("ai_work_arrangement") or "").lower()
            is_remote = ("remote" in arrangement) or (
                str(item.get("location_type") or "").upper() == "TELECOMMUTE"
            )

            sal_min = item.get("ai_salary_min_value")
            sal_max = item.get("ai_salary_max_value")
            sal_val = item.get("ai_salary_value")
            sal_cur = item.get("ai_salary_currency") or "USD"
            if sal_min is None and sal_max is None and sal_val is not None:
                sal_min = sal_val
            salary_info = build_salary_info(sal_min, sal_max, currency=str(sal_cur))

            cleaned_desc = clean_html(item.get("description_text") or "")
            summary = build_description_summary(cleaned_desc)
            published_at = normalize_published_at(item.get("date_posted") or item.get("date_created"))

            return JobPosting(
                external_id=job_id,
                source=self._build_source(item),
                title=clean_html(title),
                company=company,
                location=location,
                is_remote=is_remote,
                direct_url=direct_url,
                salary=salary_info,
                description_summary=summary,
                description_full=cleaned_desc,
                published_at=published_at,
                updated_at=published_at,
            )
        except Exception as e:
            logger.debug(f"[{self.name}] Ошибка разбора вакансии: {e}")
            return None
