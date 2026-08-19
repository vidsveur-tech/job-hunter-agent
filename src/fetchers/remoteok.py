import logging
import re
from typing import List, Optional

from src.fetchers.base import BaseJobFetcher, clean_html
from src.models.config_models import SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers.remoteok")


class RemoteOKFetcher(BaseJobFetcher):
    BASE_URL = "https://remoteok.com/api"

    def __init__(self):
        super().__init__(name="RemoteOK (remoteok.com)", is_free=True)
        # RemoteOK требует реалистичный User-Agent
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json",
        }

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        jobs: List[JobPosting] = []

        try:
            async with self.get_client() as client:
                response = await client.get(self.BASE_URL)
                if response.status_code != 200:
                    logger.warning(f"[{self.name}] Ошибка API {response.status_code}: {response.text[:200]}")
                    return []

                items = response.json()
                if not isinstance(items, list):
                    return []

                for item in items:
                    if not isinstance(item, dict) or "position" not in item:
                        continue
                    job = self._parse_item(item, search_profile)
                    if job:
                        jobs.append(job)

        except Exception as e:
            logger.error(f"[{self.name}] Исключение при запросе: {e}", exc_info=True)

        logger.info(f"[{self.name}] Найдено вакансий: {len(jobs)}")
        return jobs

    def _parse_item(self, item: dict, search_profile: SearchProfile) -> Optional[JobPosting]:
        try:
            title = item.get("position", "")
            title_lower = title.lower()

            keywords = search_profile.keywords.mandatory_any or ["qa", "quality assurance", "test", "automation"]
            if not any(re.search(rf"\b{re.escape(kw.lower())}\b", title_lower) for kw in keywords):
                return None

            job_id = str(item.get("id", ""))
            company = item.get("company", "Не указана")
            direct_url = item.get("url") or f"https://remoteok.com/remote-jobs/{job_id}"
            location = item.get("location", "Worldwide Remote") or "Worldwide Remote"

            # Проверяем исключенные регионы
            if search_profile.excluded_regions:
                if any(re.search(rf"\b{re.escape(reg.lower())}\b", location.lower()) for reg in search_profile.excluded_regions):
                    return None

            raw_desc = item.get("description", "")
            cleaned_desc = clean_html(raw_desc)

            salary_min = item.get("salary_min")
            salary_max = item.get("salary_max")
            salary_info = SalaryInfo()
            if salary_min or salary_max:
                salary_info.from_amount = float(salary_min) if salary_min else None
                salary_info.to_amount = float(salary_max) if salary_max else None
                salary_info.currency = "USD"
                salary_info.raw = salary_info.display()

            desc_lines = [l for l in cleaned_desc.split("\n") if len(l) > 30]
            summary = desc_lines[:3] if desc_lines else ["Смотрите подробное описание по ссылке."]

            published_at = item.get("date")

            return JobPosting(
                external_id=job_id,
                source="RemoteOK",
                title=title,
                company=company,
                location=location,
                is_remote=True,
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
