import asyncio
import logging
import re
from typing import Any, Dict, List, Optional, Tuple, Union

from src.fetchers.base import BaseJobFetcher, clean_html
from src.models.config_models import ATSBoardConfig, SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers.greenhouse")

TARGET_GREENHOUSE_BOARDS: Dict[str, Tuple[str, str]] = {
    "bybit": ("Bybit", "crypto"),
    "okx": ("OKX", "crypto"),
    "coinbase": ("Coinbase", "crypto"),
    "ripple": ("Ripple", "crypto"),
    "fireblocks": ("Fireblocks", "crypto"),
    "ondofinance": ("Ondo Finance", "crypto"),
    "geniussports": ("Genius Sports", "igaming"),
    "betsson": ("Betsson Group", "igaming"),
    "binance": ("Binance", "crypto"),
    "bitpanda": ("Bitpanda", "crypto"),
    "consensys": ("Consensys", "crypto"),
    "easygo": ("Easygo (Stake.com)", "crypto_igaming"),
    "kaizengaming": ("Kaizen Gaming", "igaming"),
    "fanduel": ("FanDuel", "igaming"),
    "fanaticsfbg": ("Fanatics Betting", "igaming"),
}


class GreenhouseFetcher(BaseJobFetcher):
    """
    Прямой коннектор к Greenhouse Job Board API:
    GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true
    """

    BASE_URL = "https://boards-api.greenhouse.io/v1/boards"

    def __init__(self, boards: Optional[List[Union[str, ATSBoardConfig, Dict[str, Any]]]] = None):
        super().__init__(name="Greenhouse ATS API", is_free=True)
        self.boards = boards

    @staticmethod
    def _normalize_board(entry: Union[str, ATSBoardConfig, Dict[str, Any]]) -> ATSBoardConfig:
        if isinstance(entry, ATSBoardConfig):
            board = entry
        elif isinstance(entry, dict):
            board = ATSBoardConfig(**entry)
        else:
            slug = str(entry).strip()
            board = ATSBoardConfig(slug=slug)

        meta = TARGET_GREENHOUSE_BOARDS.get(board.slug.lower())
        if meta:
            if not board.name:
                board.name = meta[0]
            if not board.domain:
                board.domain = meta[1]
        return board

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        raw_boards = self.boards if self.boards is not None else search_profile.ats.greenhouse
        if not raw_boards:
            logger.info(f"[{self.name}] Список board tokens пуст.")
            return []

        board_configs = [self._normalize_board(b) for b in raw_boards]

        async with self.get_client() as client:
            tasks = [self._fetch_board(client, b, search_profile) for b in board_configs]
            results = await asyncio.gather(*tasks, return_exceptions=True)

        jobs: List[JobPosting] = []
        for b, res in zip(board_configs, results):
            if isinstance(res, list):
                jobs.extend(res)
            elif isinstance(res, Exception):
                logger.warning(f"[{self.name}] Ошибка получения вакансий для board '{b.slug}': {res}")

        logger.info(f"[{self.name}] Собрано вакансий ({len(board_configs)} досок): {len(jobs)}")
        return jobs

    async def _fetch_board(self, client, board: Union[str, ATSBoardConfig], search_profile: SearchProfile) -> List[JobPosting]:
        board_cfg = self._normalize_board(board)
        token = board_cfg.slug
        url = f"{self.BASE_URL}/{token}/jobs?content=true"
        response = await client.get(url)
        if response.status_code != 200:
            logger.warning(f"[{self.name}] HTTP {response.status_code} для board '{token}'")
            return []

        data = response.json()
        raw_jobs = data.get("jobs", [])
        if not isinstance(raw_jobs, list):
            return []

        postings: List[JobPosting] = []
        for item in raw_jobs:
            job = self._parse_item(
                item,
                token,
                search_profile,
                domain=board_cfg.domain,
                company_override=board_cfg.name,
                notes=board_cfg.notes,
            )
            if job:
                postings.append(job)

        return postings

    def _parse_item(
        self,
        item: Dict[str, Any],
        token: str,
        search_profile: SearchProfile,
        domain: Optional[str] = None,
        company_override: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> Optional[JobPosting]:
        try:
            title = item.get("title", "").strip()
            if not title:
                return None

            title_lower = title.lower()
            keywords = search_profile.keywords.mandatory_any or ["qa", "quality assurance", "test", "automation"]
            if not any(re.search(rf"\b{re.escape(kw.lower())}\b", title_lower) for kw in keywords):
                return None

            loc_obj = item.get("location") or {}
            loc_name = (loc_obj.get("name") or "") if isinstance(loc_obj, dict) else str(loc_obj or "")
            loc_lower = loc_name.lower()

            # Контент вакансии
            raw_content = item.get("content") or ""
            desc_plain = clean_html(raw_content)
            desc_lower = desc_plain.lower()

            remote_markers = ["remote", "home based", "home-based", "anywhere", "distributed", "telecommute", "virtual", "work from home", "wfh"]
            non_remote_markers = ["hybrid", "on-site", "onsite", "in-office", "office-based", "office based"]
            has_non_remote = (
                any(m in loc_lower for m in non_remote_markers)
                or any(m in title_lower for m in non_remote_markers)
                or "this is an office-based role" in desc_lower
            )
            is_remote = (
                (
                    any(m in loc_lower for m in remote_markers)
                    or any(m in title_lower for m in remote_markers)
                    or any(m in desc_lower for m in remote_markers)
                )
                and not has_non_remote
            )
            if not loc_name:
                loc_name = "Remote" if is_remote else "Не указана"

            if search_profile.work_format.remote_only and not is_remote:
                return None

            if search_profile.excluded_regions:
                if any(re.search(rf"\b{re.escape(reg.lower())}\b", loc_lower) for reg in search_profile.excluded_regions):
                    return None

            job_id = str(item.get("id", ""))
            direct_url = item.get("absolute_url") or f"https://boards.greenhouse.io/{token}/jobs/{job_id}"

            meta = TARGET_GREENHOUSE_BOARDS.get(token.lower())
            resolved_domain = domain or (meta[1] if meta else None)
            company_name = (
                item.get("company_name")
                or company_override
                or (meta[0] if meta else None)
                or token.replace("-", " ").replace("_", " ").title()
            )

            desc_lines = [l for l in desc_plain.split("\n") if len(l) > 30]
            summary = desc_lines[:3] if desc_lines else ["Смотрите подробное описание по ссылке."]

            updated_at = item.get("updated_at")
            first_published = item.get("first_published")
            published_at = first_published or updated_at

            return JobPosting(
                external_id=job_id,
                source=f"Greenhouse ({token})",
                title=title,
                company=company_name,
                location=loc_name,
                is_remote=is_remote,
                direct_url=direct_url,
                salary=SalaryInfo(raw="Не указана"),
                description_summary=summary,
                description_full=desc_plain,
                published_at=published_at,
                updated_at=updated_at,
                domain=resolved_domain,
                custom_notes=notes or "",
            )
        except Exception as e:
            logger.warning(f"[{self.name}] Ошибка разбора вакансии ({token}): {e}")
            return None
