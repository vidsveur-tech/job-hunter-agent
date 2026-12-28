import datetime
import logging
import random
from typing import List, Optional

import httpx

from src.config import settings
from src.fetchers.base import (
    BaseJobFetcher,
    build_description_summary,
    build_salary_info,
    clean_html,
    detect_remote,
    normalize_published_at,
)
from src.models.config_models import SearchProfile
from src.models.job import JobPosting

logger = logging.getLogger("job_hunter.fetchers.adzuna")


class AdzunaFetcher(BaseJobFetcher):
    """
    Коннектор к Adzuna API (Австралия 'au', Новая Зеландия 'nz', Сингапур 'sg', Индия 'in', UK, US).
    Активируется при наличии ADZUNA_APP_ID и ADZUNA_APP_KEY в .env файле.
    """

    def __init__(self):
        super().__init__(name="Adzuna API", is_free=False)
        self.app_id = settings.adzuna_app_id
        self.app_key = settings.adzuna_app_key

    @property
    def is_configured(self) -> bool:
        return bool(self.app_id and self.app_key)

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        if not self.is_configured:
            logger.info(f"[{self.name}] Пропущен: не указаны ADZUNA_APP_ID / ADZUNA_APP_KEY в .env")
            return []

        jobs: List[JobPosting] = []

        WEEKDAY_COUNTRY_SCHEDULE = {
            0: ["sg", "au", "nz"],        # Понедельник: Азия / Океания
            1: ["de", "nl", "at"],        # Вторник: Центральная / Западная Европа
            2: ["es", "it", "fr", "pl"],  # Среда: Южная и Восточная Европа
            3: ["sg", "de", "nl"],        # Четверг: Микс топ-хабов (Азия + ЕС)
            4: ["au", "nz", "es", "pl"],  # Пятница: Океания + Европа
            5: ["sg", "au", "at", "it"],  # Суббота: Ротация
            6: ["de", "fr", "es", "nl"],  # Воскресенье: Ротация
        }

        weekday = datetime.datetime.now().weekday()
        target_countries = WEEKDAY_COUNTRY_SCHEDULE.get(weekday, ["sg", "de", "nl", "au"])
        search_terms = ["QA Engineer", "QA Automation"]

        queries = [(country, term) for country in target_countries for term in search_terms]
        random.shuffle(queries)

        logger.info(
            f"[{self.name}] День недели: {weekday}. Целевые страны: {target_countries}. "
            f"Запланировано поисковых комбинаций: {len(queries)}"
        )

        try:
            async with self.get_client() as client:
                for country, term in queries:
                    for page in [1, 2]:
                        url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"
                        params = {
                            "app_id": self.app_id,
                            "app_key": self.app_key,
                            "results_per_page": 50,
                            "what": term,
                            "content-type": "application/json",
                        }
                        response = await self.request_with_retry(client, "GET", url, params=params)
                        if response.status_code != 200:
                            logger.warning(f"[{self.name}] Ошибка API ({country}, '{term}', стр.{page}) {response.status_code}")
                            break

                        data = response.json()
                        results = data.get("results", [])
                        if not results:
                            break

                        for item in results:
                            job = self._parse_item(item, country)
                            if job:
                                jobs.append(job)

        except httpx.HTTPStatusError as e:
            msg = f"[{self.name}] Ошибка HTTP {e.response.status_code} ({type(e).__name__})"
            logger.error(msg)
            raise httpx.HTTPError(msg) from None
        except httpx.HTTPError as e:
            msg = f"[{self.name}] Сетевая ошибка ({type(e).__name__})"
            logger.error(msg)
            raise httpx.HTTPError(msg) from None

        logger.info(f"[{self.name}] Найдено вакансий: {len(jobs)}")
        return jobs

    def _parse_item(self, item: dict, country: str) -> Optional[JobPosting]:
        try:
            job_id = str(item.get("id", ""))
            title = item.get("title", "")
            company = item.get("company", {}).get("display_name", "Не указана")
            direct_url = item.get("redirect_url", "")
            location = f"{item.get('location', {}).get('display_name', country.upper())}"

            salary_info = build_salary_info(
                item.get("salary_min"),
                item.get("salary_max"),
                currency=country.upper(),
            )
            cleaned_desc = clean_html(item.get("description", ""))
            is_remote = detect_remote(location, title=title, description=cleaned_desc)
            published_at = normalize_published_at(item.get("created"))

            return JobPosting(
                external_id=job_id,
                source=f"Adzuna ({country.upper()})",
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
