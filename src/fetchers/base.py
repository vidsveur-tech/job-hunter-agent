import abc
import html
import logging
from typing import List, Optional
import httpx
from bs4 import BeautifulSoup

from src.models.config_models import SearchProfile
from src.models.job import JobPosting
from src.config import settings

logger = logging.getLogger("job_hunter.fetchers")


def clean_html(raw_html: Optional[str]) -> str:
    """Очищает HTML-теги, спецсимволы и форматирует чистый читаемый текст."""
    if not raw_html:
        return ""
    unescaped = html.unescape(raw_html)
    soup = BeautifulSoup(unescaped, "html.parser")
    text = soup.get_text(separator="\n", strip=True)
    # Заменяем множественные пробелы и переносы
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return "\n".join(lines)


class BaseJobFetcher(abc.ABC):
    def __init__(self, name: str, is_free: bool = True):
        self.name = name
        self.is_free = is_free
        self.timeout = settings.http_timeout
        self.headers = {
            "User-Agent": settings.user_agent,
            "Accept": "application/json",
        }

    @property
    def is_configured(self) -> bool:
        """По умолчанию открытые бесплатные API всегда сконфигурированы."""
        return True

    def get_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            headers=self.headers,
            timeout=self.timeout,
            follow_redirects=True,
        )

    @abc.abstractmethod
    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        """Асинхронно получает список вакансий от источника и преобразует в JobPosting."""
        pass
