import os
import re
import logging
from datetime import datetime
from typing import List, Optional
import httpx
from bs4 import BeautifulSoup

from src.fetchers.base import BaseJobFetcher, clean_html
from src.models.config_models import SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers.hh")


def parse_hh_salary(salary_text: str) -> SalaryInfo:
    if not salary_text or salary_text.strip().lower() in ("не указана", ""):
        return SalaryInfo(raw="Не указана")

    clean_text = salary_text.replace("\xa0", "").replace(" ", "").replace(" ", "")
    currency = "RUB"
    if "₽" in salary_text or "руб" in salary_text.lower():
        currency = "RUB"
    elif "$" in salary_text or "usd" in salary_text.lower():
        currency = "USD"
    elif "€" in salary_text or "eur" in salary_text.lower():
        currency = "EUR"
    elif "₸" in salary_text or "kzt" in salary_text.lower():
        currency = "KZT"

    from_amt = None
    to_amt = None
    m_from_to = re.search(r"от(\d+)до(\d+)", clean_text)
    if m_from_to:
        from_amt = float(m_from_to.group(1))
        to_amt = float(m_from_to.group(2))
    else:
        m_from = re.search(r"от(\d+)", clean_text)
        if m_from:
            from_amt = float(m_from.group(1))
        m_to = re.search(r"до(\d+)", clean_text)
        if m_to:
            to_amt = float(m_to.group(1))

    return SalaryInfo(
        raw=salary_text.strip(),
        from_amount=from_amt,
        to_amount=to_amt,
        currency=currency,
    )


class HeadHunterFetcher(BaseJobFetcher):
    BASE_API_URL = "https://api.hh.ru/vacancies"
    BASE_WEB_URL = "https://hh.ru/search/vacancy"

    def __init__(self):
        super().__init__(name="HeadHunter (hh.ru)", is_free=True)
        self.access_token = os.getenv("HH_ACCESS_TOKEN", "").strip()
        self.web_headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        jobs: List[JobPosting] = []

        # 1. Если настроен токен API, опрашиваем официальный REST API
        if self.access_token:
            jobs = await self._fetch_via_api(search_profile)
            if jobs:
                logger.info(f"[{self.name}] Собрано через API: {len(jobs)}")
                return jobs

        # 2. Если токена нет или API вернул 403, опрашиваем web-поиск hh.ru
        jobs = await self._fetch_via_web(search_profile)
        logger.info(f"[{self.name}] Найдено вакансий (web): {len(jobs)}")
        return jobs

    async def _fetch_via_api(self, search_profile: SearchProfile) -> List[JobPosting]:
        jobs: List[JobPosting] = []
        keywords = search_profile.keywords.mandatory_any or ["QA", "Тестировщик", "AQA"]
        search_query = " OR ".join(f'"{kw}"' if " " in kw else kw for kw in keywords)

        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            "Accept": "application/json",
            "Authorization": f"Bearer {self.access_token}",
        }

        params = {
            "text": search_query,
            "per_page": 50,
            "page": 0,
        }
        if search_profile.work_format.remote_only:
            params["schedule"] = "remote"

        try:
            async with httpx.AsyncClient(headers=headers, timeout=self.timeout, follow_redirects=True) as client:
                response = await client.get(self.BASE_API_URL, params=params)
                if response.status_code == 200:
                    data = response.json()
                    for item in data.get("items", []):
                        job = self._parse_api_item(item)
                        if job:
                            jobs.append(job)
                else:
                    logger.warning(f"[{self.name}] API вернул {response.status_code}, переключаемся на web...")
        except Exception as e:
            logger.warning(f"[{self.name}] Ошибка API: {e}, переключаемся на web...")

        return jobs

    async def _fetch_via_web(self, search_profile: SearchProfile) -> List[JobPosting]:
        jobs: List[JobPosting] = []
        keywords = search_profile.keywords.mandatory_any or ["QA", "Тестировщик", "AQA"]
        search_query = " OR ".join(keywords)

        params = {
            "text": search_query,
            "items_on_page": 50,
            "page": 0,
        }
        if search_profile.work_format.remote_only:
            params["schedule"] = "remote"

        try:
            async with httpx.AsyncClient(headers=self.web_headers, timeout=self.timeout, follow_redirects=True) as client:
                # Опрашиваем первые 2 страницы
                for page in range(0, 2):
                    params["page"] = page
                    response = await client.get(self.BASE_WEB_URL, params=params)
                    if response.status_code != 200:
                        logger.warning(f"[{self.name}] Ошибка web-поиска (page {page}) {response.status_code}")
                        break

                    soup = BeautifulSoup(response.text, "html.parser")
                    links = soup.find_all("a", {"data-qa": "serp-item__title"})
                    if not links:
                        break

                    for idx, link in enumerate(links):
                        title = link.get_text(strip=True)
                        title_lower = title.lower()

                        # Строгая проверка ключевых слов QA в заголовке
                        if not any(re.search(rf"\b{re.escape(kw.lower())}\b", title_lower) for kw in keywords):
                            continue

                        raw_href = link.get("href", "")
                        clean_href = raw_href.split("?")[0]
                        m = re.search(r"/vacancy/(\d+)", clean_href)
                        vac_id = m.group(1) if m else f"hh_{page}_{idx}"

                        # Поднимаемся до карточки вакансии для извлечения деталей
                        parent = link
                        for _ in range(6):
                            if parent.parent:
                                parent = parent.parent
                                if parent.find("span", {"data-qa": "vacancy-serp__vacancy-compensation"}) or parent.find("a", {"data-qa": "vacancy-serp__vacancy-employer"}):
                                    break

                        employer_el = parent.find("a", {"data-qa": "vacancy-serp__vacancy-employer"}) or parent.find("span", {"data-qa": "vacancy-serp__vacancy-employer"})
                        employer = employer_el.get_text(strip=True) if employer_el else "Не указана"

                        salary_el = parent.find("span", {"data-qa": "vacancy-serp__vacancy-compensation"})
                        salary_text = salary_el.get_text(strip=True) if salary_el else "Не указана"
                        salary_info = parse_hh_salary(salary_text)

                        addr_el = parent.find("span", {"data-qa": "vacancy-serp__vacancy-address"}) or parent.find("div", {"data-qa": "vacancy-serp__vacancy-address"})
                        address = addr_el.get_text(strip=True) if addr_el else "СНГ / Remote"

                        req_el = parent.find("div", {"data-qa": "vacancy-serp__vacancy_snippet_requirement"})
                        req = clean_html(req_el.get_text(strip=True)) if req_el else ""

                        resp_el = parent.find("div", {"data-qa": "vacancy-serp__vacancy_snippet_responsibility"})
                        responsibility = clean_html(resp_el.get_text(strip=True)) if resp_el else ""

                        summary = []
                        if req:
                            summary.append(f"Требования: {req}")
                        if responsibility:
                            summary.append(f"Обязанности: {responsibility}")

                        direct_url = clean_href if clean_href.startswith("http") else f"https://hh.ru{clean_href}"

                        job = JobPosting(
                            external_id=str(vac_id),
                            source="HeadHunter",
                            title=title,
                            company=employer,
                            location=address,
                            is_remote=True,
                            direct_url=direct_url,
                            salary=salary_info,
                            description_summary=summary,
                            description_full=f"{req}\n\n{responsibility}",
                            published_at=datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
                            updated_at=datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
                        )
                        jobs.append(job)

        except Exception as e:
            logger.error(f"[{self.name}] Исключение при web-парсинге: {e}", exc_info=True)

        return jobs

    def _parse_api_item(self, item: dict) -> Optional[JobPosting]:
        try:
            job_id = str(item.get("id"))
            title = item.get("name", "")
            employer = item.get("employer", {})
            company = employer.get("name", "Не указана") if employer else "Не указана"
            direct_url = item.get("alternate_url", f"https://hh.ru/vacancy/{job_id}")

            area = item.get("area", {})
            location_name = area.get("name", "СНГ / Remote") if area else "Remote"
            schedule = item.get("schedule", {})
            is_remote = schedule.get("id") == "remote" or "remote" in location_name.lower() or "удален" in location_name.lower()

            sal_data = item.get("salary")
            salary_info = SalaryInfo()
            if sal_data:
                salary_info.from_amount = sal_data.get("from")
                salary_info.to_amount = sal_data.get("to")
                salary_info.currency = sal_data.get("currency")
                salary_info.gross = sal_data.get("gross")
                salary_info.raw = salary_info.display()

            snippet = item.get("snippet", {})
            req = clean_html(snippet.get("requirement", ""))
            resp = clean_html(snippet.get("responsibility", ""))

            summary = []
            if req:
                summary.append(f"Требования: {req}")
            if resp:
                summary.append(f"Обязанности: {resp}")

            published_at = item.get("published_at")

            return JobPosting(
                external_id=job_id,
                source="HeadHunter",
                title=title,
                company=company,
                location=location_name,
                is_remote=is_remote,
                direct_url=direct_url,
                salary=salary_info,
                description_summary=summary,
                description_full=f"{req}\n\n{resp}",
                published_at=published_at,
                updated_at=published_at,
            )
        except Exception as e:
            logger.warning(f"[{self.name}] Ошибка разбора API вакансии: {e}")
            return None

    _parse_item = _parse_api_item

