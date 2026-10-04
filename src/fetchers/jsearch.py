import logging
from typing import List, Optional

from src.fetchers.base import BaseJobFetcher, clean_html
from src.models.config_models import SearchProfile
from src.models.job import JobPosting, SalaryInfo
from src.config import settings

logger = logging.getLogger("job_hunter.fetchers.jsearch")


class JSearchFetcher(BaseJobFetcher):
    """
    Коннектор к RapidAPI JSearch (агрегатор SEEK, JobStreet, LinkedIn, Indeed по Австралии, Азии и миру).
    Активируется при наличии RAPIDAPI_KEY в .env файле.
    """
    BASE_URL = "https://jsearch.p.rapidapi.com/search-v2"

    def __init__(self):
        super().__init__(name="JSearch (RapidAPI)", is_free=False)
        self.api_key = settings.rapidapi_key

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        if not self.is_configured:
            logger.info(f"[{self.name}] Пропущен: не указан RAPIDAPI_KEY в .env")
            return []

        jobs: List[JobPosting] = []
        headers = {
            "x-rapidapi-key": self.api_key,
            "x-rapidapi-host": "jsearch.p.rapidapi.com",
            "accept": "application/json",
        }

        # Естественные широкие запросы под Google Jobs / LinkedIn / Indeed
        queries = [
            "QA Automation engineer in Europe",
            "QA Automation in Singapore",
            "Software Test Engineer in Europe",
            "QA Automation jobs in Europe",
            "QA Engineer remote Asia",
            "QA Automation in Australia",
        ]

        async with self.get_client() as client:
            for query in queries:
                try:
                    params = {
                        "query": query,
                        "num_pages": "2",  # 20 результатов на запрос вместо 10
                    }
                    response = await client.get(self.BASE_URL, headers=headers, params=params, timeout=30.0)
                    if response.status_code != 200:
                        logger.warning(f"[{self.name}] Ошибка API ({query}) {response.status_code}: {response.text[:150]}")
                        continue

                    data = response.json()
                    raw_data = data.get("data", [])
                    # search-v2 возвращает dict со списком jobs: {"jobs": [...], "cursor": "..."}
                    if isinstance(raw_data, dict):
                        results = raw_data.get("jobs", [])
                    elif isinstance(raw_data, list):
                        results = raw_data
                    else:
                        results = []

                    for item in results:
                        job = self._parse_item(item)
                        if job:
                            jobs.append(job)

                except Exception as e:
                    logger.warning(f"[{self.name}] Ошибка при запросе '{query}': {e}")

        logger.info(f"[{self.name}] Найдено вакансий: {len(jobs)}")
        return jobs

    def _parse_item(self, item: dict) -> Optional[JobPosting]:
        try:
            job_id = str(item.get("job_id", ""))
            title = item.get("job_title", "")
            company = item.get("employer_name", "Не указана")
            direct_url = item.get("job_apply_link") or item.get("job_google_link", "")
            
            city = item.get("job_city")
            country = item.get("job_country")
            location = f"{city + ', ' if city else ''}{country or 'Remote'}"
            is_remote = bool(item.get("job_is_remote", True))

            sal_min = item.get("job_min_salary")
            sal_max = item.get("job_max_salary")
            currency = item.get("job_salary_currency", "USD")
            salary_info = SalaryInfo()
            if sal_min or sal_max:
                salary_info.from_amount = float(sal_min) if sal_min else None
                salary_info.to_amount = float(sal_max) if sal_max else None
                salary_info.currency = currency
                salary_info.raw = salary_info.display()

            raw_desc = item.get("job_description", "")
            cleaned_desc = clean_html(raw_desc)
            desc_lines = [l for l in cleaned_desc.split("\n") if len(l) > 30]
            summary = desc_lines[:3] if desc_lines else ["Смотрите подробное описание по ссылке."]

            return JobPosting(
                external_id=job_id,
                source="JSearch (SEEK/LinkedIn/Indeed)",
                title=clean_html(title),
                company=company,
                location=location,
                is_remote=is_remote,
                direct_url=direct_url,
                salary=salary_info,
                description_summary=summary,
                description_full=cleaned_desc,
                published_at=item.get("job_posted_at_datetime_utc"),
                updated_at=item.get("job_posted_at_datetime_utc"),
            )
        except Exception as e:
            logger.warning(f"[{self.name}] Ошибка разбора вакансии: {e}")
            return None
