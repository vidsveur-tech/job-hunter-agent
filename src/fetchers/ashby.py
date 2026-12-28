import logging
from typing import Any, Dict, List, Optional, Tuple

import httpx

from src.fetchers.ats_base import ATSBoardEntry, BaseATSFetcher
from src.fetchers.base import (
    build_description_summary,
    build_salary_info,
    clean_html,
    detect_remote,
    is_excluded_region,
    matches_title_keywords,
    normalize_published_at,
)
from src.models.config_models import ATSBoardConfig, SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers.ashby")

TARGET_ASHBY_BOARDS: Dict[str, Tuple[str, str]] = {
    "block-labs": ("Block Labs", "crypto_igaming"),
    "polymarket": ("Polymarket", "crypto"),
    "bitvavo": ("Bitvavo", "crypto"),
    "magiceden": ("Magic Eden", "crypto_igaming"),
    "kraken.com": ("Kraken", "crypto"),
    "phantom": ("Phantom", "crypto"),
    "playson": ("Playson", "igaming"),
    "ledger": ("Ledger", "crypto"),
    "safe": ("Safe", "crypto"),
    "alchemy": ("Alchemy", "crypto"),
    "skymavis": ("Sky Mavis", "crypto_igaming"),
}


class AshbyFetcher(BaseATSFetcher):
    """
    Прямой коннектор к Ashby Public Job Board API:
    GET https://api.ashbyhq.com/posting-api/job-board/{company_slug}?includeCompensation=true
    """

    BASE_URL = "https://api.ashbyhq.com/posting-api/job-board"
    ats_profile_attr = "ashby"
    target_boards = TARGET_ASHBY_BOARDS

    def __init__(self, companies: Optional[List[ATSBoardEntry]] = None):
        super().__init__(name="Ashby ATS API", boards=companies, is_free=True)
        self.companies = companies

    async def _fetch_board(
        self,
        client: httpx.AsyncClient,
        board: ATSBoardConfig,
        search_profile: SearchProfile,
    ) -> List[JobPosting]:
        board_cfg = self._normalize_board(board)
        slug = board_cfg.slug
        url = f"{self.BASE_URL}/{slug}?includeCompensation=true"

        response = await self.request_with_retry(client, "GET", url, headers={"Accept": "application/json"})
        if response.status_code in (401, 405):
            response = await self.request_with_retry(
                client,
                "POST",
                f"{self.BASE_URL}/{slug}",
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                json={"includeCompensation": True},
            )

        if response.status_code != 200:
            logger.warning(f"[{self.name}] HTTP {response.status_code} для компании '{slug}'")
            return []

        data = response.json()
        raw_jobs = data.get("jobs", [])
        if not isinstance(raw_jobs, list):
            return []

        postings: List[JobPosting] = []
        for item in raw_jobs:
            job = self._parse_item(
                item,
                slug,
                search_profile,
                domain=board_cfg.domain,
                company_override=board_cfg.name,
            )
            if job:
                postings.append(job)

        return postings

    @staticmethod
    def _extract_salary(item: Dict[str, Any]) -> SalaryInfo:
        comp = item.get("compensation")
        if not isinstance(comp, dict):
            return SalaryInfo(raw="Не указана")

        summary_components = comp.get("summaryComponents")
        tier_summary = comp.get("compensationTierSummary") or comp.get("scrapeableCompensationSalarySummary")

        if isinstance(summary_components, list) and summary_components:
            selected = None
            for sc in summary_components:
                if isinstance(sc, dict) and (sc.get("minValue") is not None or sc.get("maxValue") is not None):
                    if str(sc.get("compensationType", "")).lower() == "salary":
                        selected = sc
                        break
                    if selected is None:
                        selected = sc

            if selected:
                return build_salary_info(
                    selected.get("minValue"),
                    selected.get("maxValue"),
                    currency=selected.get("currencyCode"),
                    raw=tier_summary or selected.get("summary"),
                )

        return build_salary_info(raw=str(tier_summary) if tier_summary else None)

    def _parse_item(
        self,
        item: Dict[str, Any],
        slug: str,
        search_profile: SearchProfile,
        domain: Optional[str] = None,
        company_override: Optional[str] = None,
    ) -> Optional[JobPosting]:
        try:
            if item.get("isListed") is False:
                return None

            title = item.get("title", "").strip()
            if not matches_title_keywords(title, search_profile.keywords.mandatory_any):
                return None

            raw_location = str(item.get("location") or "").strip()
            desc_plain = item.get("descriptionPlain") or clean_html(item.get("descriptionHtml") or "")
            is_remote = detect_remote(
                raw_location,
                title=title,
                workplace_type=str(item.get("workplaceType") or ""),
                description=desc_plain,
                is_remote_flag=bool(item.get("isRemote")),
            )
            location_str = raw_location or ("Remote" if is_remote else "Не указана")

            if search_profile.work_format.remote_only and not is_remote:
                return None
            if is_excluded_region(location_str, search_profile.excluded_regions):
                return None

            job_id = str(item.get("id", ""))
            direct_url = item.get("jobUrl") or item.get("applyUrl") or f"https://jobs.ashbyhq.com/{slug}/{job_id}"

            meta = TARGET_ASHBY_BOARDS.get(slug.lower())
            resolved_domain = domain or (meta[1] if meta else None)
            company_name = company_override or (meta[0] if meta else None) or self._format_company_name(slug)

            published_at = normalize_published_at(item.get("publishedAt") or item.get("updatedAt"))
            updated_at = normalize_published_at(item.get("updatedAt")) or published_at

            return JobPosting(
                external_id=job_id,
                source=f"Ashby ({slug})",
                title=title,
                company=company_name,
                location=location_str,
                is_remote=is_remote,
                direct_url=direct_url,
                salary=self._extract_salary(item),
                description_summary=build_description_summary(desc_plain),
                description_full=desc_plain,
                published_at=published_at,
                updated_at=updated_at,
                domain=resolved_domain,
            )
        except Exception as e:
            logger.debug(f"[{self.name}] Ошибка разбора вакансии ({slug}): {e}")
            return None
