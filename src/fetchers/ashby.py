import asyncio
import logging
import re
from typing import Any, Dict, List, Optional, Tuple, Union

from src.fetchers.base import BaseJobFetcher, clean_html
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


class AshbyFetcher(BaseJobFetcher):
    """
    Прямой коннектор к Ashby Public Job Board API:
    GET https://api.ashbyhq.com/posting-api/job-board/{company_slug}?includeCompensation=true
    """

    BASE_URL = "https://api.ashbyhq.com/posting-api/job-board"

    def __init__(self, companies: Optional[List[Union[str, ATSBoardConfig, Dict[str, Any]]]] = None):
        super().__init__(name="Ashby ATS API", is_free=True)
        self.companies = companies

    @staticmethod
    def _normalize_board(entry: Union[str, ATSBoardConfig, Dict[str, Any]]) -> ATSBoardConfig:
        if isinstance(entry, ATSBoardConfig):
            board = entry
        elif isinstance(entry, dict):
            board = ATSBoardConfig(**entry)
        else:
            slug = str(entry).strip()
            board = ATSBoardConfig(slug=slug)

        meta = TARGET_ASHBY_BOARDS.get(board.slug.lower())
        if meta:
            if not board.name:
                board.name = meta[0]
            if not board.domain:
                board.domain = meta[1]
        return board

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        raw_companies = self.companies if self.companies is not None else search_profile.ats.ashby
        if not raw_companies:
            logger.info(f"[{self.name}] Список company slugs пуст.")
            return []

        board_configs = [self._normalize_board(c) for c in raw_companies]

        async with self.get_client() as client:
            tasks = [self._fetch_company(client, b, search_profile) for b in board_configs]
            results = await asyncio.gather(*tasks, return_exceptions=True)

        jobs: List[JobPosting] = []
        for b, res in zip(board_configs, results):
            if isinstance(res, list):
                jobs.extend(res)
            elif isinstance(res, Exception):
                logger.warning(f"[{self.name}] Ошибка получения вакансий для '{b.slug}': {res}")

        logger.info(f"[{self.name}] Собрано вакансий ({len(board_configs)} компаний): {len(jobs)}")
        return jobs

    async def _fetch_company(self, client, board: Union[str, ATSBoardConfig], search_profile: SearchProfile) -> List[JobPosting]:
        board_cfg = self._normalize_board(board)
        slug = board_cfg.slug
        url = f"{self.BASE_URL}/{slug}?includeCompensation=true"
        headers = {
            "Accept": "application/json",
        }

        response = await client.get(url, headers=headers)
        if response.status_code in (401, 405):
            response = await client.post(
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
            # Ищем компонент типа Salary или берем первый с числовыми значениями
            selected = None
            for sc in summary_components:
                if isinstance(sc, dict) and (sc.get("minValue") is not None or sc.get("maxValue") is not None):
                    if str(sc.get("compensationType", "")).lower() == "salary":
                        selected = sc
                        break
                    if selected is None:
                        selected = sc

            if selected:
                min_val = selected.get("minValue")
                max_val = selected.get("maxValue")
                currency = selected.get("currencyCode")
                from_amt = float(min_val) if min_val is not None else None
                to_amt = float(max_val) if max_val is not None else None
                raw_str = tier_summary or selected.get("summary")
                if not raw_str:
                    temp = SalaryInfo(from_amount=from_amt, to_amount=to_amt, currency=currency)
                    raw_str = temp.display()
                return SalaryInfo(
                    raw=raw_str,
                    from_amount=from_amt,
                    to_amount=to_amt,
                    currency=currency,
                )

        if tier_summary:
            return SalaryInfo(raw=str(tier_summary))

        return SalaryInfo(raw="Не указана")

    def _parse_item(
        self,
        item: Dict[str, Any],
        slug: str,
        search_profile: SearchProfile,
        domain: Optional[str] = None,
        company_override: Optional[str] = None,
    ) -> Optional[JobPosting]:
        try:
            # Пропускаем скрытые (unlisted) вакансии в Ashby
            if item.get("isListed") is False:
                return None

            title = item.get("title", "").strip()
            if not title:
                return None

            title_lower = title.lower()
            keywords = search_profile.keywords.mandatory_any or ["qa", "quality assurance", "test", "automation"]
            if not any(re.search(rf"\b{re.escape(kw.lower())}\b", title_lower) for kw in keywords):
                return None

            raw_location = str(item.get("location") or "").strip()
            is_remote_flag = item.get("isRemote")
            workplace_type = str(item.get("workplaceType") or "").lower()

            # Описание
            desc_plain = item.get("descriptionPlain") or ""
            if not desc_plain:
                desc_html = item.get("descriptionHtml") or ""
                desc_plain = clean_html(desc_html)
            desc_lower = desc_plain.lower()

            remote_markers = ["remote", "home based", "home-based", "anywhere", "distributed", "telecommute", "virtual", "work from home", "wfh"]
            non_remote_markers = ["hybrid", "on-site", "onsite", "in-office"]
            has_non_remote = (
                workplace_type in ("onsite", "on-site", "hybrid")
                or any(m in raw_location.lower() for m in non_remote_markers)
                or any(m in title_lower for m in non_remote_markers)
            )
            is_remote = (
                (
                    bool(is_remote_flag)
                    or workplace_type == "remote"
                    or any(m in raw_location.lower() for m in remote_markers)
                    or any(m in title_lower for m in remote_markers)
                    or any(m in desc_lower for m in remote_markers)
                )
                and not has_non_remote
            )
            location_str = raw_location or ("Remote" if is_remote else "Не указана")

            if search_profile.work_format.remote_only and not is_remote:
                return None

            if search_profile.excluded_regions:
                loc_lower = location_str.lower()
                if any(re.search(rf"\b{re.escape(reg.lower())}\b", loc_lower) for reg in search_profile.excluded_regions):
                    return None

            job_id = str(item.get("id", ""))
            direct_url = item.get("jobUrl") or item.get("applyUrl") or f"https://jobs.ashbyhq.com/{slug}/{job_id}"

            meta = TARGET_ASHBY_BOARDS.get(slug.lower())
            resolved_domain = domain or (meta[1] if meta else None)
            company_name = (
                company_override
                or (meta[0] if meta else None)
                or slug.replace("-", " ").replace("_", " ").title()
            )

            desc_lines = [l for l in desc_plain.split("\n") if len(l) > 30]
            summary = desc_lines[:3] if desc_lines else ["Смотрите подробное описание по ссылке."]

            published_at = item.get("publishedAt") or item.get("updatedAt")
            updated_at = item.get("updatedAt") or published_at
            salary_info = self._extract_salary(item)

            return JobPosting(
                external_id=job_id,
                source=f"Ashby ({slug})",
                title=title,
                company=company_name,
                location=location_str,
                is_remote=is_remote,
                direct_url=direct_url,
                salary=salary_info,
                description_summary=summary,
                description_full=desc_plain,
                published_at=published_at,
                updated_at=updated_at,
                domain=resolved_domain,
            )
        except Exception as e:
            logger.warning(f"[{self.name}] Ошибка разбора вакансии ({slug}): {e}")
            return None
