import logging
from typing import Any, Dict, List, Optional

from src.fetchers.base import (
    BaseJobFetcher,
    build_description_summary,
    clean_html,
    normalize_published_at,
)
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

        async with self.get_client() as client:
            for q in search_queries:
                params = {
                    "facets": "vacancy_type=remote",
                    "q": q,
                    "from": 0,
                    "size": 50,
                    "sortBy": "relevance",
                    "websiteLocale": "en-us",
                    "lang": "en",
                }

                response = await self.request_with_retry(client, "GET", self.SEARCH_API_URL, params=params)
                if response.status_code != 200:
                    logger.warning(f"[{self.name}] Ошибка API (q={q}): {response.status_code}")
                    continue

                items = response.json().get("data", {}).get("jobs", [])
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

        logger.info(f"[{self.name}] Собрано вакансий: {len(jobs)}")
        return jobs

    @staticmethod
    def _extract_names(entries: Any) -> List[str]:
        if not isinstance(entries, list):
            return []
        names: List[str] = []
        for entry in entries:
            if isinstance(entry, dict) and entry.get("name"):
                names.append(str(entry["name"]))
            elif isinstance(entry, str) and entry:
                names.append(entry)
        return names

    def _parse_item(self, item: Dict[str, Any], search_profile: Optional[SearchProfile] = None) -> Optional[JobPosting]:
        try:
            uid = item.get("uid") or item.get("_key") or item.get("unique_id")
            if not uid:
                return None

            title = item.get("name", "").strip()
            if not title:
                return None

            country_names = self._extract_names(item.get("country", []))
            city_names = self._extract_names(item.get("city", []))
            location_parts = [", ".join(p) for p in (country_names, city_names) if p]
            location = " / ".join(location_parts) if location_parts else "Remote"
            is_remote = item.get("vacancy_type") == "Remote" or "remote" in location.lower()
            if is_remote and "remote" not in location.lower():
                location = f"{location} (Remote)"

            seo_url = (item.get("seo") or {}).get("url", "")
            if seo_url:
                direct_url = f"{self.BASE_URL}{seo_url}" if seo_url.startswith("/") else seo_url
            else:
                direct_url = f"{self.BASE_URL}/en/jobs?search={uid}"

            category = item.get("category") or {}
            responsibilities = category.get("responsibilities", []) or []
            requirements = category.get("requirements", []) or []
            nice_to_have = category.get("nice_to_have", []) or []

            desc_blocks = []
            if item.get("description"):
                desc_blocks.append(clean_html(item["description"]))
            if responsibilities:
                desc_blocks.append("Обязанности:\n" + "\n".join(f"- {r}" for r in responsibilities if r))
            if requirements:
                desc_blocks.append("Требования:\n" + "\n".join(f"- {r}" for r in requirements if r))
            if nice_to_have:
                desc_blocks.append("Будет плюсом:\n" + "\n".join(f"- {n}" for n in nice_to_have if n))

            cleaned_desc = "\n\n".join(desc_blocks)
            skills = item.get("skills", []) or []
            if skills and isinstance(skills, list):
                cleaned_desc += "\n\nТеги навыков: " + ", ".join(str(s) for s in skills)

            if requirements:
                summary_lines = [f"Требование: {r}" for r in requirements[:3]]
            elif responsibilities:
                summary_lines = [f"Обязанность: {r}" for r in responsibilities[:3]]
            else:
                summary_lines = build_description_summary(
                    cleaned_desc,
                    fallback="Смотрите подробные требования на карьерном портале EPAM.",
                )

            created_at = normalize_published_at(item.get("created_at"))
            updated_at = normalize_published_at(item.get("updated_at")) or created_at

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
                updated_at=updated_at,
            )
        except Exception as e:
            logger.debug(f"[{self.name}] Ошибка разбора вакансии: {e}")
            return None
