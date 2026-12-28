import logging
from typing import Any, Dict, List, Optional, Tuple

import httpx

from src.fetchers.ats_base import ATSBoardEntry, BaseATSFetcher
from src.fetchers.base import (
    build_description_summary,
    clean_html,
    detect_remote,
    is_excluded_region,
    matches_title_keywords,
    normalize_published_at,
)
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


class GreenhouseFetcher(BaseATSFetcher):
    """
    Прямой коннектор к Greenhouse Job Board API:
    GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true
    """

    BASE_URL = "https://boards-api.greenhouse.io/v1/boards"
    ats_profile_attr = "greenhouse"
    target_boards = TARGET_GREENHOUSE_BOARDS

    def __init__(self, boards: Optional[List[ATSBoardEntry]] = None):
        super().__init__(name="Greenhouse ATS API", boards=boards, is_free=True)
        self.boards = boards

    async def _fetch_board(
        self,
        client: httpx.AsyncClient,
        board: ATSBoardConfig,
        search_profile: SearchProfile,
    ) -> List[JobPosting]:
        board_cfg = self._normalize_board(board)
        token = board_cfg.slug
        url = f"{self.BASE_URL}/{token}/jobs?content=true"
        response = await self.request_with_retry(client, "GET", url)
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
            if not matches_title_keywords(title, search_profile.keywords.mandatory_any):
                return None

            loc_obj = item.get("location") or {}
            loc_name = (loc_obj.get("name") or "") if isinstance(loc_obj, dict) else str(loc_obj or "")

            desc_plain = clean_html(item.get("content") or "")
            is_remote = detect_remote(loc_name, title=title, description=desc_plain)
            if not loc_name:
                loc_name = "Remote" if is_remote else "Не указана"

            if search_profile.work_format.remote_only and not is_remote:
                return None
            if is_excluded_region(loc_name, search_profile.excluded_regions):
                return None

            job_id = str(item.get("id", ""))
            direct_url = item.get("absolute_url") or f"https://boards.greenhouse.io/{token}/jobs/{job_id}"

            meta = TARGET_GREENHOUSE_BOARDS.get(token.lower())
            resolved_domain = domain or (meta[1] if meta else None)
            company_name = (
                item.get("company_name")
                or company_override
                or (meta[0] if meta else None)
                or self._format_company_name(token)
            )

            updated_at = normalize_published_at(item.get("updated_at"))
            published_at = normalize_published_at(item.get("first_published")) or updated_at

            return JobPosting(
                external_id=job_id,
                source=f"Greenhouse ({token})",
                title=title,
                company=company_name,
                location=loc_name,
                is_remote=is_remote,
                direct_url=direct_url,
                salary=SalaryInfo(raw="Не указана"),
                description_summary=build_description_summary(desc_plain),
                description_full=desc_plain,
                published_at=published_at,
                updated_at=updated_at,
                domain=resolved_domain,
                custom_notes=notes or "",
            )
        except Exception as e:
            logger.debug(f"[{self.name}] Ошибка разбора вакансии ({token}): {e}")
            return None
