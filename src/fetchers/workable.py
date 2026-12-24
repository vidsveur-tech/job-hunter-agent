import asyncio
import logging
import re
from typing import Any, Dict, List, Optional, Union

from src.fetchers.base import BaseJobFetcher, clean_html
from src.models.config_models import ATSBoardConfig, SearchProfile
from src.models.job import JobPosting

logger = logging.getLogger("job_hunter.fetchers.workable")


class WorkableFetcher(BaseJobFetcher):
    """
    Прямой коннектор к Workable Public Job Board API:
    - Список вакансий: POST https://apply.workable.com/api/v3/accounts/{slug}/jobs
    - Детали вакансии: GET  https://apply.workable.com/api/v2/accounts/{slug}/jobs/{shortcode}
    """

    BASE_URL = "https://apply.workable.com/api"
    MAX_PAGES = 10

    def __init__(self, companies: Optional[List[Union[str, ATSBoardConfig, Dict[str, Any]]]] = None):
        super().__init__(name="Workable ATS API", is_free=True)
        self.companies = companies

    @staticmethod
    def _normalize_board(entry: Union[str, ATSBoardConfig, Dict[str, Any]]) -> ATSBoardConfig:
        if isinstance(entry, ATSBoardConfig):
            return entry
        if isinstance(entry, dict):
            return ATSBoardConfig(**entry)
        return ATSBoardConfig(slug=str(entry).strip())

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        raw_companies = self.companies if self.companies is not None else search_profile.ats.workable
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

    async def _fetch_company(
        self,
        client,
        board: ATSBoardConfig,
        search_profile: SearchProfile,
    ) -> List[JobPosting]:
        slug = board.slug
        list_url = f"{self.BASE_URL}/v3/accounts/{slug}/jobs"
        keywords = search_profile.keywords.mandatory_any or ["qa", "quality assurance", "test", "automation"]

        matched_summaries: List[Dict[str, Any]] = []
        token: Optional[str] = None
        seen_codes = set()

        for _ in range(self.MAX_PAGES):
            payload: Dict[str, Any] = {
                "query": "",
                "location": [],
                "department": [],
                "worktype": [],
                "remote": [],
            }
            if token:
                payload["token"] = token

            response = await client.post(
                list_url,
                json=payload,
                headers={"Accept": "application/json", "Content-Type": "application/json"},
            )
            if response.status_code != 200:
                logger.warning(f"[{self.name}] HTTP {response.status_code} для компании '{slug}'")
                break

            data = response.json()
            results = data.get("results", [])
            if not isinstance(results, list) or not results:
                break

            for item in results:
                shortcode = str(item.get("shortcode") or "").strip()
                if not shortcode or shortcode in seen_codes:
                    continue
                seen_codes.add(shortcode)

                title = str(item.get("title") or "").strip()
                if not title:
                    continue
                if any(re.search(rf"\b{re.escape(kw.lower())}\b", title.lower()) for kw in keywords):
                    matched_summaries.append(item)

            token = data.get("nextPage")
            if not token:
                break

        postings: List[JobPosting] = []
        for summary in matched_summaries:
            shortcode = str(summary.get("shortcode") or "").strip()
            detail_url = f"{self.BASE_URL}/v2/accounts/{slug}/jobs/{shortcode}"
            detail_item = summary
            try:
                detail_resp = await client.get(detail_url, headers={"Accept": "application/json"})
                if detail_resp.status_code == 200:
                    detail_item = detail_resp.json()
            except Exception as e:
                logger.debug(f"[{self.name}] Не удалось загрузить детали {slug}/{shortcode}: {e}")

            job = self._parse_item(
                detail_item,
                slug,
                search_profile,
                company_override=board.name,
                domain=board.domain,
                notes=board.notes,
                shortcode_override=shortcode,
            )
            if job:
                postings.append(job)

        return postings

    @staticmethod
    def _format_locations(item: Dict[str, Any]) -> str:
        locations = item.get("locations")
        parts: List[str] = []
        if isinstance(locations, list) and locations:
            for loc in locations:
                if not isinstance(loc, dict):
                    continue
                country = str(loc.get("country") or "").strip()
                city = str(loc.get("city") or "").strip()
                label = f"{city}, {country}".strip(", ") if city else country
                if label and label not in parts:
                    parts.append(label)
        if not parts:
            loc = item.get("location")
            if isinstance(loc, dict):
                country = str(loc.get("country") or "").strip()
                city = str(loc.get("city") or "").strip()
                label = f"{city}, {country}".strip(", ") if city else country
                if label:
                    parts.append(label)
        return ", ".join(parts)

    def _parse_item(
        self,
        item: Dict[str, Any],
        slug: str,
        search_profile: SearchProfile,
        company_override: Optional[str] = None,
        domain: Optional[str] = None,
        notes: Optional[str] = None,
        shortcode_override: Optional[str] = None,
    ) -> Optional[JobPosting]:
        try:
            title = str(item.get("title") or "").strip()
            if not title:
                return None

            title_lower = title.lower()
            keywords = search_profile.keywords.mandatory_any or ["qa", "quality assurance", "test", "automation"]
            if not any(re.search(rf"\b{re.escape(kw.lower())}\b", title_lower) for kw in keywords):
                return None

            workplace = str(item.get("workplace") or "").lower()
            is_remote = bool(item.get("remote")) or workplace == "remote"
            if search_profile.work_format.remote_only and not is_remote:
                return None

            loc_str = self._format_locations(item) or ("Remote" if is_remote else "Не указана")
            if search_profile.excluded_regions:
                loc_lower = loc_str.lower()
                if any(re.search(rf"\b{re.escape(reg.lower())}\b", loc_lower) for reg in search_profile.excluded_regions):
                    return None

            desc_html_parts = [
                str(item.get("description") or ""),
                str(item.get("requirements") or ""),
                str(item.get("benefits") or ""),
            ]
            cleaned_desc = clean_html("\n".join(p for p in desc_html_parts if p))
            desc_lines = [l for l in cleaned_desc.split("\n") if len(l) > 30]
            summary = desc_lines[:3] if desc_lines else ["Смотрите подробное описание по ссылке."]

            shortcode = str(shortcode_override or item.get("shortcode") or item.get("id") or title).strip()
            direct_url = f"https://apply.workable.com/{slug}/j/{shortcode}/"
            company_name = company_override or slug.replace("-", " ").replace("_", " ").title()
            published_at = item.get("published") or item.get("published_on")

            return JobPosting(
                external_id=shortcode,
                source=f"Workable ({slug})",
                title=title,
                company=company_name,
                location=loc_str,
                is_remote=is_remote,
                direct_url=direct_url,
                description_summary=summary,
                description_full=cleaned_desc,
                published_at=published_at,
                updated_at=published_at,
                domain=domain,
                custom_notes=notes,
            )
        except Exception as e:
            logger.warning(f"[{self.name}] Ошибка разбора вакансии ({slug}): {e}")
            return None
