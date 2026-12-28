from typing import Any, Dict

from src.fetchers.fantastic_jobs_base import FantasticJobsBaseFetcher


class LinkedInRapidAPIFetcher(FantasticJobsBaseFetcher):
    """
    Коннектор к LinkedIn Job Search API (RapidAPI, Fantastic.Jobs).
    Использует тот же RAPIDAPI_KEY, что и JSearch / Active Jobs DB.
    Флаг exclude_ats_duplicate=true отсекает дубли с Active Jobs DB.
    """

    BASE_URL = "https://linkedin-job-search-api.p.rapidapi.com/active-jb"
    RAPIDAPI_HOST = "linkedin-job-search-api.p.rapidapi.com"
    EXTRA_PARAMS = {"exclude_ats_duplicate": "true"}

    def __init__(self):
        super().__init__(name="LinkedIn Jobs (RapidAPI)")

    def _extract_job_id(self, item: Dict[str, Any]) -> str:
        return str(item.get("linkedin_id") or item.get("id") or "").strip()

    def _build_source(self, item: Dict[str, Any]) -> str:
        return "LinkedIn (RapidAPI)"
