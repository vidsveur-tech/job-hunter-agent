from datetime import datetime
import logging
import re
from typing import List, Optional

from src.fetchers.base import BaseJobFetcher, clean_html
from src.models.config_models import SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers.arbeitnow")


class ArbeitnowFetcher(BaseJobFetcher):
    BASE_URL = "https://www.arbeitnow.com/api/job-board-api"

    def __init__(self):
        super().__init__(name="Arbeitnow (arbeitnow.com)", is_free=True)

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        jobs: List[JobPosting] = []

        try:
            async with self.get_client() as client:
                # Читаем первые 2 страницы вакансий
                for page in range(1, 3):
                    response = await client.get(self.BASE_URL, params={"page": page})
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

        except Exception as e:
            logger.error(f"[{self.name}] Исключение при запросе: {e}", exc_info=True)

        logger.info(f"[{self.name}] Найдено вакансий: {len(jobs)}")
        return jobs

    def _parse_item(self, item: dict, search_profile: SearchProfile) -> Optional[JobPosting]:
        try:
            title = item.get("title", "")
            title_lower = title.lower()

            # Базовая релевантность ключевым словам QA
            keywords = search_profile.keywords.mandatory_any or ["qa", "quality assurance", "test", "automation"]
            if not any(re.search(rf"\b{re.escape(kw.lower())}\b", title_lower) for kw in keywords):
                return None

            is_remote = bool(item.get("remote", False))
            if search_profile.work_format.remote_only and not is_remote:
                return None

            slug = item.get("slug") or item.get("id") or title
            company = item.get("company_name", "Не указана")
            direct_url = item.get("url", f"https://www.arbeitnow.com/view/{slug}")
            raw_loc = item.get("location") or ""
            location = f"{raw_loc} (Remote)" if (is_remote and raw_loc and "remote" not in raw_loc.lower()) else (raw_loc or ("Europe / Remote" if is_remote else "Не указана"))

            raw_desc = item.get("description", "")
            cleaned_desc = clean_html(raw_desc)

            # Формируем выжимку
            desc_lines = [l for l in cleaned_desc.split("\n") if len(l) > 30]
            summary = desc_lines[:3] if desc_lines else ["Смотрите подробное описание по ссылке."]

            created_timestamp = item.get("created_at")
            published_at = None
            if created_timestamp:
                try:
                    published_at = datetime.fromtimestamp(created_timestamp).isoformat()
                except Exception:
                    published_at = None

            return JobPosting(
                external_id=str(slug),
                source="Arbeitnow",
                title=title,
                company=company,
                location=location,
                is_remote=is_remote,
                direct_url=direct_url,
                salary=SalaryInfo(raw="Не указана"),
                description_summary=summary,
                description_full=cleaned_desc,
                published_at=published_at,
                updated_at=published_at,
            )
        except Exception as e:
            logger.warning(f"[{self.name}] Ошибка разбора вакансии: {e}")
            return None
