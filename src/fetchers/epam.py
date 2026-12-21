import logging
import re
from typing import Any, Dict, List, Optional
from src.fetchers.base import BaseJobFetcher, clean_html
from src.models.config_models import SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers.epam")


class EPAMFetcher(BaseJobFetcher):
    """Сборщик вакансий карьерного портала EPAM Systems (careers.epam.com)."""

    SEARCH_API_URL = "https://careers.epam.com/api/jobs/v2/search/careers-i18n"
    BASE_URL = "https://careers.epam.com"

    def __init__(self):
        super().__init__(name="EPAM Systems (careers.epam.com)", is_free=True)

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        jobs: List[JobPosting] = []
        seen_uids = set()
        search_queries = ["QA", "Test Automation", "Quality Assurance", "SDET"]

        try:
            async with self.get_client() as client:
                page_size = 50
                for q in search_queries:
                    params = {
                        "facets": "vacancy_type=remote",
                        "q": q,
                        "from": 0,
                        "size": page_size,
                        "sortBy": "relevance",
                        "websiteLocale": "en-us",
                        "lang": "en",
                    }

                    response = await client.get(self.SEARCH_API_URL, params=params)
                    if response.status_code != 200:
                        logger.warning(f"[{self.name}] Ошибка API (q={q}): {response.status_code}")
                        continue

                    data = response.json()
                    data_obj = data.get("data", {})
                    items = data_obj.get("jobs", [])
                    if not items:
                        continue

                    for item in items:
                        uid = item.get("uid") or item.get("_key") or item.get("unique_id")
                        if uid and uid in seen_uids:
                            continue
                        job = self._parse_item(item, search_profile)
                        if job:
                            if uid:
                                seen_uids.add(uid)
                            jobs.append(job)

        except Exception as e:
            logger.error(f"[{self.name}] Ошибка при получении вакансий EPAM: {e}", exc_info=True)

        logger.info(f"[{self.name}] Собрано вакансий: {len(jobs)}")
        return jobs

    def _parse_item(self, item: Dict[str, Any], search_profile: Optional[SearchProfile] = None) -> Optional[JobPosting]:
        try:
            uid = item.get("uid") or item.get("_key") or item.get("unique_id")
            if not uid:
                return None

            title = item.get("name", "").strip()
            if not title:
                return None

            # Проверка локаций (страны и города)
            countries = item.get("country", [])
            country_names = []
            if isinstance(countries, list):
                for c in countries:
                    if isinstance(c, dict) and c.get("name"):
                        country_names.append(c["name"])
                    elif isinstance(c, str):
                        country_names.append(c)

            cities = item.get("city", [])
            city_names = []
            if isinstance(cities, list):
                for ct in cities:
                    if isinstance(ct, dict) and ct.get("name"):
                        city_names.append(ct["name"])
                    elif isinstance(ct, str):
                        city_names.append(ct)

            location_parts = []
            if country_names:
                location_parts.append(", ".join(country_names))
            if city_names:
                location_parts.append(", ".join(city_names))

            location = " / ".join(location_parts) if location_parts else "Remote"
            is_remote = item.get("vacancy_type") == "Remote" or "remote" in location.lower()
            if is_remote and "remote" not in location.lower():
                location = f"{location} (Remote)"

            # URL вакансии
            seo = item.get("seo") or {}
            seo_url = seo.get("url", "")
            if seo_url:
                direct_url = f"{self.BASE_URL}{seo_url}" if seo_url.startswith("/") else seo_url
            else:
                direct_url = f"{self.BASE_URL}/en/jobs?search={uid}"

            # Формирование описания
            raw_desc = item.get("description", "")
            category = item.get("category") or {}
            responsibilities = category.get("responsibilities", []) or []
            requirements = category.get("requirements", []) or []
            nice_to_have = category.get("nice_to_have", []) or []

            desc_blocks = []
            if raw_desc:
                desc_blocks.append(clean_html(raw_desc))

            if responsibilities:
                desc_blocks.append("Обязанности:\n" + "\n".join(f"- {r}" for r in responsibilities if r))
            if requirements:
                desc_blocks.append("Требования:\n" + "\n".join(f"- {r}" for r in requirements if r))
            if nice_to_have:
                desc_blocks.append("Будет плюсом:\n" + "\n".join(f"- {n}" for n in nice_to_have if n))

            cleaned_desc = "\n\n".join(desc_blocks)

            # Навыки из API EPAM
            skills = item.get("skills", []) or []
            if skills and isinstance(skills, list):
                cleaned_desc += "\n\nТеги навыков: " + ", ".join(str(s) for s in skills)

            # Summary (выжимка)
            summary_lines = []
            if requirements:
                summary_lines = [f"Требование: {r}" for r in requirements[:3]]
            elif responsibilities:
                summary_lines = [f"Обязанность: {r}" for r in responsibilities[:3]]
            else:
                summary_lines = [l for l in cleaned_desc.split("\n") if len(l) > 30][:3]

            if not summary_lines:
                summary_lines = ["Смотрите подробные требования на карьерном портале EPAM."]

            created_at = item.get("created_at")
            updated_at = item.get("updated_at")

            return JobPosting(
                external_id=str(uid),
                source="EPAM Systems",
                title=title,
                company="EPAM Systems",
                location=location,
                is_remote=is_remote,
                direct_url=direct_url,
                salary=SalaryInfo(raw="По договоренности (EPAM)"),
                description_summary=summary_lines,
                description_full=cleaned_desc,
                published_at=created_at,
                updated_at=updated_at or created_at,
            )

        except Exception as e:
            logger.warning(f"[{self.name}] Ошибка разбора вакансии: {e}")
            return None
