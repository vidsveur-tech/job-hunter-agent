import logging
import re
from typing import List, Optional
from bs4 import BeautifulSoup

from src.fetchers.base import BaseJobFetcher, clean_html
from src.models.config_models import SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers.miro")


class MiroFetcher(BaseJobFetcher):
    """Сборщик вакансий карьерного портала Miro (miro.com/careers/open-positions/)."""

    BASE_URL = "https://miro.com"
    POSITIONS_URL = "https://miro.com/careers/open-positions/"

    def __init__(self):
        super().__init__(name="Miro (miro.com/careers)", is_free=True)

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        jobs: List[JobPosting] = []
        seen_ids = set()

        try:
            async with self.get_client() as client:
                # Обходим первые 5 страниц (у Miro обычно 4-5 страниц со всеми открытыми позициями компании)
                for page in range(1, 6):
                    url = f"{self.POSITIONS_URL}?page={page}"
                    response = await client.get(url)
                    if response.status_code != 200:
                        logger.warning(f"[{self.name}] Ошибка при запросе страницы {page}: {response.status_code}")
                        break

                    soup = BeautifulSoup(response.text, "html.parser")
                    # Ищем карточки вакансий
                    vacancy_links = soup.find_all("a", href=re.compile(r"/careers/vacancy/\d+/"))
                    if not vacancy_links:
                        # Если ссылок с таким паттерном нет, пробуем искать все элементы с vacancy в href
                        vacancy_links = soup.find_all("a", href=lambda h: h and "/vacancy/" in h)

                    if not vacancy_links:
                        break

                    new_on_page = 0
                    for a_tag in vacancy_links:
                        href = a_tag.get("href", "")
                        id_match = re.search(r"/vacancy/(\d+)/", href)
                        external_id = id_match.group(1) if id_match else href
                        if external_id in seen_ids:
                            continue

                        seen_ids.add(external_id)
                        new_on_page += 1

                        # Извлекаем заголовок и отдел
                        title_el = a_tag.find(["h3", "h4", "div", "span"], class_=re.compile(r"position|title", re.I)) or a_tag.find(["h3", "h4"])
                        title = title_el.get_text(strip=True) if title_el else a_tag.get_text(separator=" ", strip=True)

                        dept_el = a_tag.find(["p", "span", "div"], class_=re.compile(r"location|dept|department", re.I)) or a_tag.find("p")
                        card_meta = dept_el.get_text(" ", strip=True) if dept_el else ""
                        full_card_text = a_tag.get_text(" ", strip=True)

                        is_remote = bool(re.search(r"\b(?:remote|anywhere|distributed|work from home)\b", full_card_text, re.I))
                        if search_profile.work_format.remote_only and not is_remote:
                            continue

                        location_str = card_meta if card_meta else ("Europe / Remote" if is_remote else "Amsterdam")
                        direct_url = f"{self.BASE_URL}{href}" if href.startswith("/") else href

                        job = JobPosting(
                            external_id=str(external_id),
                            source="Miro",
                            title=title,
                            company="Miro",
                            location=location_str,
                            is_remote=is_remote,
                            direct_url=direct_url,
                            salary=SalaryInfo(raw="По договоренности (Miro)"),
                            description_summary=[
                                f"Локация / Департамент: {location_str}",
                                "Открытая позиция в компании Miro.",
                                "Подробности и подача резюме доступны по прямой ссылке.",
                            ],
                            description_full=f"Позиция: {title}\nКомпания: Miro\nДетали: {location_str}\nПодробности и отклик: {direct_url}",
                        )
                        jobs.append(job)

                    if new_on_page == 0:
                        break

        except Exception as e:
            logger.error(f"[{self.name}] Ошибка при сборе вакансий Miro: {e}", exc_info=True)

        logger.info(f"[{self.name}] Собрано вакансий: {len(jobs)}")
        return jobs
