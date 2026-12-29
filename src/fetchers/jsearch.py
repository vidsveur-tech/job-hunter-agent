import datetime
import logging
from typing import List, Optional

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
            "x-rapidapi-key": self.api_key or "",
            "x-rapidapi-host": "jsearch.p.rapidapi.com",
            "accept": "application/json",
        }

        WEEKDAY_SCHEDULE = {
            0: ("QA Engineer", ["de", "at"]),   # Пн: Германия, Австрия
            1: ("QA Engineer", ["nl", "cz"]),   # Вт: Нидерланды, Чехия
            2: ("QA Engineer", ["pl", "hu"]),   # Ср: Польша, Венгрия
            3: ("QA Engineer", ["es", "it"]),   # Чт: Испания, Италия
            4: ("QA Engineer", ["pt", "ro"]),   # Пт: Португалия, Румыния
            5: ("QA Engineer", ["gb", "sg"]),   # Сб: Великобритания, Сингапур
            6: ("QA Engineer", ["au", "nz"]),   # Вс: Австралия, Новая Зеландия
        }
        term, countries = WEEKDAY_SCHEDULE.get(datetime.datetime.now().weekday(), ("QA Engineer", ["de", "at"]))

        async with self.get_client() as client:
            for country in countries:
                params = {
                    "query": term,
                    "country": country,
                    "num_pages": "1",
                    "date_posted": "week",
                    "work_from_home": "true",
                    "employment_types": "FULLTIME,CONTRACTOR",
                }
                response = await self.request_with_retry(
                    client,
                    "GET",
                    self.BASE_URL,
                    headers=headers,
                    params=params,
                    timeout=30.0,
                )
                if response.status_code != 200:
                    logger.warning(f"[{self.name}] Ошибка API ({term}, {country}) {response.status_code}: {response.text[:150]}")
                    continue

                data = response.json()
                raw_data = data.get("data", [])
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

            salary_info = build_salary_info(
                item.get("job_min_salary"),
                item.get("job_max_salary"),
                currency=item.get("job_salary_currency", "USD"),
            )
            cleaned_desc = clean_html(item.get("job_description", ""))
            published_at = normalize_published_at(item.get("job_posted_at_datetime_utc"))

            return JobPosting(
                external_id=job_id,
                source="JSearch (SEEK/LinkedIn/Indeed)",
                title=clean_html(title),
                company=company,
                location=location,
                is_remote=is_remote,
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
