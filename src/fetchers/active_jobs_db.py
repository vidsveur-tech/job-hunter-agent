from typing import Any, Dict

from src.fetchers.fantastic_jobs_base import FantasticJobsBaseFetcher


class ActiveJobsDBFetcher(FantasticJobsBaseFetcher):
    """
    Коннектор к Active Jobs DB (RapidAPI, Fantastic.Jobs).
    Опрашивает прямые ATS-сайты работодателей (40+ систем: Greenhouse, Lever, Ashby, Workday, Comeet и др.).
    Активируется при наличии RAPIDAPI_KEY в .env (нужна подписка на active-jobs-db на RapidAPI).
    """

    BASE_URL = "https://active-jobs-db.p.rapidapi.com/active-ats"
    RAPIDAPI_HOST = "active-jobs-db.p.rapidapi.com"

    def __init__(self):
        super().__init__(name="Active Jobs DB (RapidAPI)")

    def _build_source(self, item: Dict[str, Any]) -> str:
        ats_source = (item.get("source") or "ATS").strip()
        return f"ActiveJobsDB ({ats_source})"
