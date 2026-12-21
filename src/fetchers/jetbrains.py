import logging
from typing import Any, Dict, List, Optional

from src.fetchers.base import BaseJobFetcher
from src.models.config_models import SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers.jetbrains")


class JetBrainsFetcher(BaseJobFetcher):
    """Сборщик вакансий карьерного портала JetBrains (jetbrains.com/careers)."""

    DATA_FEED_URL = "https://resources.jetbrains.com/storage/greenhouse/greenhouse-data.json"
    BOARD_BASE_URL = "https://job-boards.eu.greenhouse.io/jetbrains/jobs"

    def __init__(self):
        super().__init__(name="JetBrains (jetbrains.com/careers)", is_free=True)

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        jobs: List[JobPosting] = []

        try:
            async with self.get_client() as client:
                response = await client.get(self.DATA_FEED_URL)
                if response.status_code != 200:
                    logger.warning(f"[{self.name}] Ошибка получения фида вакансий JetBrains: {response.status_code}")
                    return []

                data = response.json()
                raw_jobs = data.get("jobs", [])

                for item in raw_jobs:
                    job = self._parse_item(item, search_profile)
                    if job:
                        jobs.append(job)

        except Exception as e:
            logger.error(f"[{self.name}] Ошибка при сборе вакансий JetBrains: {e}", exc_info=True)

        logger.info(f"[{self.name}] Собрано вакансий: {len(jobs)}")
        return jobs

    def _parse_item(self, item: Dict[str, Any], search_profile: Optional[SearchProfile] = None) -> Optional[JobPosting]:
        try:
            job_id = item.get("id")
            title = item.get("title", "").strip()
            if not job_id or not title:
                return None

            # Локации и офисы
            loc_obj = item.get("location") or {}
            loc_name = (loc_obj.get("name") or "") if isinstance(loc_obj, dict) else str(loc_obj)

            offices = item.get("offices", [])
            office_names = [o.get("name") for o in offices if isinstance(o, dict) and o.get("name")]

            location = loc_name if loc_name else (", ".join(office_names) if office_names else "Не указана")
            is_remote = "remote" in location.lower() or "home" in location.lower() or "anywhere" in location.lower()

            if search_profile and search_profile.work_format.remote_only and not is_remote:
                return None

            # Метаданные (Категория, Команда)
            metadata = item.get("metadata", []) or []
            meta_dict = {}
            for m in metadata:
                if isinstance(m, dict) and m.get("name") and m.get("value"):
                    meta_dict[m["name"].lower()] = m["value"]

            job_category = meta_dict.get("job category", "")
            team = meta_dict.get("team", "JetBrains")

            # Департаменты
            departments = item.get("departments", []) or []
            dept_names = [d.get("name") for d in departments if isinstance(d, dict) and d.get("name")]
            dept_str = ", ".join(dept_names) if dept_names else "Engineering"

            direct_url = f"{self.BOARD_BASE_URL}/{job_id}"

            summary_lines = [
                f"Команда: {team}",
                f"Категория: {job_category}" if job_category else f"Департамент: {dept_str}",
                f"Локации: {location}",
            ]

            full_desc = (
                f"Позиция: {title}\n"
                f"Компания: JetBrains\n"
                f"Команда: {team}\n"
                f"Категория: {job_category}\n"
                f"Департамент: {dept_str}\n"
                f"Доступные локации: {location}\n"
                f"Прямая ссылка для отклика: {direct_url}"
            )

            return JobPosting(
                external_id=str(job_id),
                source="JetBrains",
                title=title,
                company="JetBrains",
                location=location,
                is_remote=is_remote,
                direct_url=direct_url,
                salary=SalaryInfo(raw="По договоренности (JetBrains)"),
                description_summary=summary_lines,
                description_full=full_desc,
            )

        except Exception as e:
            logger.warning(f"[{self.name}] Ошибка парсинга вакансии JetBrains: {e}")
            return None
