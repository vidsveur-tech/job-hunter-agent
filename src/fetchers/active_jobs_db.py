import logging
from typing import List, Optional

from src.config import settings
from src.fetchers.base import BaseJobFetcher, clean_html
from src.models.config_models import SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers.active_jobs_db")


class ActiveJobsDBFetcher(BaseJobFetcher):
    """
    Коннектор к Active Jobs DB (RapidAPI, Fantastic.Jobs).
    Опрашивает прямые ATS-сайты работодателей (40+ систем: Greenhouse, Lever, Ashby, Workday, Comeet и др.).
    Активируется при наличии RAPIDAPI_KEY в .env (нужна подписка на active-jobs-db на RapidAPI).
    """

    BASE_URL = "https://active-jobs-db.p.rapidapi.com/active-ats"
    DEFAULT_TITLE_QUERY = 'QA OR "Quality Assurance" OR SDET OR "Test Automation" OR AQA'

    def __init__(self):
        super().__init__(name="Active Jobs DB (RapidAPI)", is_free=False)
        self.api_key = settings.rapidapi_key

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        if not self.is_configured:
            logger.info(f"[{self.name}] Пропущен: не указан RAPIDAPI_KEY в .env")
            return []

        headers = {
            "x-rapidapi-key": self.api_key,
            "x-rapidapi-host": "active-jobs-db.p.rapidapi.com",
            "accept": "application/json",
        }
        # Один запрос за прогон для экономии квоты RapidAPI:
        # только за последние 24 часа, только Remote, без рекрутинговых агентств.
        params = {
            "time_frame": "24h",
            "limit": "100",
            "description_format": "text",
            "ai_work_arrangement": "Remote OK,Remote Solely",
            "organization_agency": "exclude",
            "title": self.DEFAULT_TITLE_QUERY,
            "location_advanced": "!'United States'",
        }

        jobs: List[JobPosting] = []
        try:
            async with self.get_client() as client:
                response = await client.get(
                    self.BASE_URL,
                    headers=headers,
                    params=params,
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

        except Exception as e:
            logger.error(f"[{self.name}] Исключение при запросе: {e}", exc_info=True)

        logger.info(f"[{self.name}] Найдено вакансий: {len(jobs)}")
        return jobs

    def _parse_item(self, item: dict) -> Optional[JobPosting]:
        try:
            job_id = str(item.get("id", "")).strip()
            title = (item.get("title") or "").strip()
            direct_url = (item.get("url") or "").strip()
            if not job_id or not title or not direct_url:
                return None

            company = (item.get("organization") or "Не указана").strip()
            ats_source = (item.get("source") or "ATS").strip()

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
            salary_info = SalaryInfo()
            if sal_min is not None or sal_max is not None:
                salary_info.from_amount = float(sal_min) if sal_min is not None else None
                salary_info.to_amount = float(sal_max) if sal_max is not None else None
                salary_info.currency = str(sal_cur)
                salary_info.raw = salary_info.display()
            elif sal_val is not None:
                salary_info.from_amount = float(sal_val)
                salary_info.currency = str(sal_cur)
                salary_info.raw = salary_info.display()

            raw_desc = item.get("description_text") or ""
            cleaned_desc = clean_html(raw_desc)
            desc_lines = [line for line in cleaned_desc.split("\n") if len(line.strip()) > 30]
            summary = desc_lines[:3] if desc_lines else ["Смотрите подробное описание по ссылке."]

            published_at = item.get("date_posted") or item.get("date_created")

            return JobPosting(
                external_id=job_id,
                source=f"ActiveJobsDB ({ats_source})",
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
            logger.warning(f"[{self.name}] Ошибка разбора вакансии: {e}")
            return None
