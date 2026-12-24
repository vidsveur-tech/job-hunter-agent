import logging
import re
from typing import List, Optional

from src.fetchers.base import BaseJobFetcher, clean_html
from src.models.config_models import SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers.jobicy")


class JobicyFetcher(BaseJobFetcher):
    BASE_URL = "https://jobicy.com/api/v2/remote-jobs"

    def __init__(self):
        super().__init__(name="Jobicy (jobicy.com)", is_free=True)

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        jobs: List[JobPosting] = []
        seen_ids = set()

        try:
            async with self.get_client() as client:
                # Запрашиваем вакансии по релевантным тегам
                for tag in ["qa", "testing", "dev", "engineering", "automation"]:
                    params = {"count": 50, "tag": tag}
                    response = await client.get(self.BASE_URL, params=params)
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

        except Exception as e:
            logger.error(f"[{self.name}] Исключение при запросе: {e}", exc_info=True)

        logger.info(f"[{self.name}] Найдено вакансий: {len(jobs)}")
        return jobs

    def _parse_item(self, item: dict, search_profile: SearchProfile) -> Optional[JobPosting]:
        try:
            title = item.get("jobTitle", "")
            title_lower = title.lower()

            keywords = search_profile.keywords.mandatory_any or ["qa", "quality assurance", "test", "automation"]
            if not any(re.search(rf"\b{re.escape(kw.lower())}\b", title_lower) for kw in keywords):
                return None

            job_id = str(item.get("id", ""))
            company = item.get("companyName", "Не указана")
            direct_url = item.get("url", f"https://jobicy.com/jobs/{job_id}")
            location = item.get("jobGeo", "Worldwide Remote") or "Worldwide Remote"

            raw_desc = item.get("jobDescription", "")
            cleaned_desc = clean_html(raw_desc)

            # Проверяем исключенные регионы
            if search_profile.excluded_regions:
                if any(re.search(rf"\b{re.escape(reg.lower())}\b", location.lower()) for reg in search_profile.excluded_regions):
                    return None

            sal_min = item.get("annualSalaryMin")
            sal_max = item.get("annualSalaryMax")
            currency = item.get("salaryCurrency", "USD")
            salary_info = SalaryInfo()
            if sal_min or sal_max:
                salary_info.from_amount = float(sal_min) if sal_min else None
                salary_info.to_amount = float(sal_max) if sal_max else None
                salary_info.currency = currency
                salary_info.raw = salary_info.display()

            desc_lines = [l for l in cleaned_desc.split("\n") if len(l) > 30]
            summary = desc_lines[:3] if desc_lines else ["Смотрите подробное описание по ссылке."]

            published_at = item.get("pubDate")

            return JobPosting(
                external_id=job_id,
                source="Jobicy",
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
