import logging
from typing import List, Optional

import httpx

from src.config import settings
from src.fetchers.base import (
    BaseJobFetcher,
    build_salary_info,
    clean_html,
    detect_remote,
    normalize_published_at,
)
from src.models.config_models import SearchProfile
from src.models.job import JobPosting

logger = logging.getLogger("job_hunter.fetchers.jooble")


class JoobleFetcher(BaseJobFetcher):
    """
    Коннектор к Jooble API (бесплатный ключ на https://jooble.org/api/about).
    Активируется при наличии JOOBLE_API_KEY в .env.
    """

    BASE_URL = "https://jooble.org/api"
    DEFAULT_QUERIES = [
        ("QA", "Europe"),
        ("QA Engineer", "Europe"),
        ("SDET", "Europe"),
        ("Software Tester", "Europe"),
        ("QA Engineer", "United Kingdom"),
        ("QA Engineer", "Germany"),
        ("QA Engineer", "Spain"),
        ("QA Engineer", "Poland"),
        ("QA Engineer", "Singapore"),
        ("QA Engineer", "Australia"),
    ]

    def __init__(self):
        super().__init__(name="Jooble API", is_free=True)
        self.api_key = (settings.jooble_api_key or "").strip()

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        if not self.is_configured:
            logger.info(f"[{self.name}] Пропущен: не указан JOOBLE_API_KEY в .env")
            return []

        url = f"{self.BASE_URL}/{self.api_key}"
        jobs: List[JobPosting] = []
        seen_ids = set()

        try:
            async with self.get_client() as client:
                for keywords, location in self.DEFAULT_QUERIES:
                    payload = {
                        "keywords": keywords,
                        "location": location,
                        "page": "1",
                    }
                    response = await self.request_with_retry(
                        client,
                        "POST",
                        url,
                        json=payload,
                        headers={"Content-Type": "application/json"},
                        timeout=20.0,
                    )
                    if response.status_code != 200:
                        safe_body = response.text[:150].replace(self.api_key, "***") if self.api_key else response.text[:150]
                        logger.warning(
                            f"[{self.name}] Ошибка API ({keywords}, {location}) "
                            f"{response.status_code}: {safe_body}"
                        )
                        continue

                    data = response.json()
                    for item in data.get("jobs", []):
                        job = self._parse_item(item)
                        if job and job.external_id not in seen_ids:
                            seen_ids.add(job.external_id)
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

    def _parse_item(self, item: dict) -> Optional[JobPosting]:
        try:
            job_id = str(item.get("id", "")).strip()
            title = (item.get("title") or "").strip()
            direct_url = (item.get("link") or "").strip()
            if not job_id or not title or not direct_url:
                return None

            company = (item.get("company") or "Не указана").strip()
            location = (item.get("location") or "Remote").strip()
            snippet = clean_html(item.get("snippet") or "")
            raw_salary = (item.get("salary") or "").strip()
            salary_info = build_salary_info(raw=raw_salary or "Не указана")
            is_remote = detect_remote(location, title=title, description=snippet)

            summary = [snippet[:250]] if snippet else ["Смотрите подробное описание по ссылке."]
            updated = normalize_published_at(item.get("updated"))

            return JobPosting(
                external_id=job_id,
                source="Jooble",
                title=clean_html(title),
                company=company,
                location=location,
                is_remote=is_remote,
                direct_url=direct_url,
                salary=salary_info,
                description_summary=summary,
                description_full=snippet,
                published_at=updated,
                updated_at=updated,
            )
        except Exception as e:
            logger.debug(f"[{self.name}] Ошибка разбора вакансии: {e}")
            return None
