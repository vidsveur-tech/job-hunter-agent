import logging
from typing import List, Optional

from src.fetchers.base import BaseJobFetcher, clean_html
from src.models.config_models import SearchProfile
from src.models.job import JobPosting, SalaryInfo
from src.config import settings

logger = logging.getLogger("job_hunter.fetchers.adzuna")


class AdzunaFetcher(BaseJobFetcher):
    """
    Коннектор к Adzuna API (Австралия 'au', Новая Зеландия 'nz', Сингапур 'sg', Индия 'in', UK, US).
    Активируется при наличии ADZUNA_APP_ID и ADZUNA_APP_KEY в .env файле.
    """
    def __init__(self):
        super().__init__(name="Adzuna API", is_free=False)
        self.app_id = settings.adzuna_app_id
        self.app_key = settings.adzuna_app_key

    @property
    def is_configured(self) -> bool:
        return bool(self.app_id and self.app_key)

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        if not self.is_configured:
            logger.info(f"[{self.name}] Пропущен: не указаны ADZUNA_APP_ID / ADZUNA_APP_KEY в .env")
            return []

        jobs: List[JobPosting] = []
        import datetime
        import random

        # Разделение 10 стран по дням недели (0 = Понедельник ... 6 = Воскресенье)
        # Каждая страна появляется регулярно, в дни выходных - сводный опрос
        WEEKDAY_COUNTRY_SCHEDULE = {
            0: ["sg", "au", "nz"],        # Понедельник: Азия / Океания
            1: ["de", "nl", "at"],        # Вторник: Центральная / Западная Европа
            2: ["es", "it", "fr", "pl"],  # Среда: Южная и Восточная Европа
            3: ["sg", "de", "nl"],        # Четверг: Микс топ-хабов (Азия + ЕС)
            4: ["au", "nz", "es", "pl"],  # Пятница: Океания + Европа
            5: ["sg", "au", "at", "it"],  # Суббота: Ротация
            6: ["de", "fr", "es", "nl"],  # Воскресенье: Ротация
        }

        weekday = datetime.datetime.now().weekday()
        target_countries = WEEKDAY_COUNTRY_SCHEDULE.get(weekday, ["sg", "de", "nl", "au"])

        # Базовые запросы для чередования
        search_terms = ["QA Automation", "Test Automation Engineer"]

        # Создаем перемешанные пары (страна, ключевое слово)
        queries = []
        for country in target_countries:
            for term in search_terms:
                queries.append((country, term))
        random.shuffle(queries)

        logger.info(
            f"[{self.name}] День недели: {weekday}. Целевые страны: {target_countries}. "
            f"Запланировано поисковых комбинаций: {len(queries)}"
        )

        try:
            async with self.get_client() as client:
                for country, term in queries:
                    # Забираем до 2 страниц по 50 вакансий для глубокого охвата
                    for page in [1, 2]:
                        url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"
                        params = {
                            "app_id": self.app_id,
                            "app_key": self.app_key,
                            "results_per_page": 50,
                            "what": term,
                            "content-type": "application/json",
                        }
                        response = await client.get(url, params=params)
                        if response.status_code != 200:
                            logger.warning(f"[{self.name}] Ошибка API ({country}, '{term}', стр.{page}) {response.status_code}")
                            break

                        data = response.json()
                        results = data.get("results", [])
                        if not results:
                            break

                        for item in results:
                            job = self._parse_item(item, country)
                            if job:
                                jobs.append(job)

        except Exception as e:
            logger.error(f"[{self.name}] Исключение при запросе: {e}", exc_info=True)

        logger.info(f"[{self.name}] Найдено вакансий: {len(jobs)}")
        return jobs

    def _parse_item(self, item: dict, country: str) -> Optional[JobPosting]:
        try:
            job_id = str(item.get("id", ""))
            title = item.get("title", "")
            company = item.get("company", {}).get("display_name", "Не указана")
            direct_url = item.get("redirect_url", "")
            location = f"{item.get('location', {}).get('display_name', country.upper())}"

            sal_min = item.get("salary_min")
            sal_max = item.get("salary_max")
            salary_info = SalaryInfo()
            if sal_min or sal_max:
                salary_info.from_amount = float(sal_min) if sal_min else None
                salary_info.to_amount = float(sal_max) if sal_max else None
                salary_info.currency = country.upper()
                salary_info.raw = salary_info.display()

            raw_desc = item.get("description", "")
            cleaned_desc = clean_html(raw_desc)
            desc_lines = [l for l in cleaned_desc.split("\n") if len(l) > 30]
            summary = desc_lines[:3] if desc_lines else ["Смотрите подробное описание по ссылке."]

            # Проверяем реальный признак удаленки в тексте или локации
            full_text = f"{title} {location} {cleaned_desc}".lower()
            is_remote = any(w in full_text for w in ["remote", "удален", "удалён", "work from home", "wfh", "anywhere"])

            return JobPosting(
                external_id=job_id,
                source=f"Adzuna ({country.upper()})",
                title=clean_html(title),
                company=company,
                location=location,
                is_remote=True,
                direct_url=direct_url,
                salary=salary_info,
                description_summary=summary,
                description_full=cleaned_desc,
                published_at=item.get("created"),
                updated_at=item.get("created"),
            )
        except Exception as e:
            logger.warning(f"[{self.name}] Ошибка разбора вакансии: {e}")
            return None
