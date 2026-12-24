import asyncio
import logging
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Union

from src.fetchers.base import BaseJobFetcher, clean_html
from src.models.config_models import ATSBoardConfig, SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers.lever")


class LeverFetcher(BaseJobFetcher):
    """
    Прямой коннектор к Lever Postings API:
    GET https://api.lever.co/v0/postings/{company_slug}?mode=json
    """

    BASE_URL = "https://api.lever.co/v0/postings"

    def __init__(self, companies: Optional[List[Union[str, ATSBoardConfig, Dict[str, Any]]]] = None):
        super().__init__(name="Lever ATS API", is_free=True)
        self.companies = companies

    @staticmethod
    def _extract_slug(entry: Union[str, ATSBoardConfig, Dict[str, Any]]) -> str:
        if isinstance(entry, ATSBoardConfig):
            return entry.slug.strip()
        if isinstance(entry, dict):
            return str(entry.get("slug", "")).strip()
        return str(entry).strip()

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        raw_entries = self.companies if self.companies is not None else search_profile.ats.lever
        slugs = [s for s in (self._extract_slug(e) for e in raw_entries) if s]
        if not slugs:
            logger.info(f"[{self.name}] Список company slugs пуст.")
            return []

        async with self.get_client() as client:
            tasks = [self._fetch_company(client, slug, search_profile) for slug in slugs]
            results = await asyncio.gather(*tasks, return_exceptions=True)

        jobs: List[JobPosting] = []
        for slug, res in zip(slugs, results):
            if isinstance(res, list):
                jobs.extend(res)
            elif isinstance(res, Exception):
                logger.warning(f"[{self.name}] Ошибка получения вакансий для {slug}: {res}")

        logger.info(f"[{self.name}] Собрано вакансий ({len(slugs)} компаний): {len(jobs)}")
        return jobs

    async def _fetch_company(self, client, slug: str, search_profile: SearchProfile) -> List[JobPosting]:
        url = f"{self.BASE_URL}/{slug}?mode=json"
        response = await client.get(url)
        if response.status_code != 200:
            logger.warning(f"[{self.name}] HTTP {response.status_code} для компании '{slug}'")
            return []

        data = response.json()
        if not isinstance(data, list):
            return []

        postings: List[JobPosting] = []
        for item in data:
            job = self._parse_item(item, slug, search_profile)
            if job:
                postings.append(job)

        return postings

    def _parse_item(self, item: Dict[str, Any], slug: str, search_profile: SearchProfile) -> Optional[JobPosting]:
        try:
            title = item.get("text", "").strip()
            if not title:
                return None

            title_lower = title.lower()
            keywords = search_profile.keywords.mandatory_any or ["qa", "quality assurance", "test", "automation"]
            if not any(re.search(rf"\b{re.escape(kw.lower())}\b", title_lower) for kw in keywords):
                return None

            categories = item.get("categories") or {}
            workplace_type = str(item.get("workplaceType", "")).lower()
            loc_cat = str(categories.get("location", ""))
            all_locs = categories.get("allLocations") or []
            raw_location = (loc_cat or ", ".join(all_locs) or item.get("country", "") or "").strip()

            remote_markers = ["remote", "home based", "home-based", "anywhere", "distributed", "telecommute", "virtual"]
            non_remote_markers = ["hybrid", "on-site", "onsite", "in-office"]
            has_non_remote = (
                workplace_type in ("onsite", "on-site", "hybrid")
                or any(m in raw_location.lower() for m in non_remote_markers)
                or any(m in title_lower for m in non_remote_markers)
            )
            is_remote = (
                (
                    workplace_type == "remote"
                    or any(m in raw_location.lower() for m in remote_markers)
                    or any(m in title_lower for m in remote_markers)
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
            direct_url = item.get("applyUrl") or item.get("hostedUrl") or ""
            if not direct_url:
                direct_url = f"https://jobs.lever.co/{slug}/{job_id}"

            company_name = slug.replace("-", " ").replace("_", " ").title()

            # Описание
            desc_plain = item.get("descriptionPlain") or ""
            if not desc_plain:
                desc_html = item.get("description") or ""
                desc_plain = clean_html(desc_html)

            additional = clean_html(item.get("additional") or "")
            if additional:
                desc_plain = f"{desc_plain}\n\n{additional}"

            desc_lines = [l for l in desc_plain.split("\n") if len(l) > 30]
            summary = desc_lines[:3] if desc_lines else ["Смотрите подробное описание по ссылке."]

            # Дата публикации
            created_at_val = item.get("createdAt")
            published_at = None
            if isinstance(created_at_val, (int, float)):
                try:
                    published_at = datetime.utcfromtimestamp(created_at_val / 1000.0).isoformat()
                except Exception:
                    published_at = None
            elif isinstance(created_at_val, str):
                published_at = created_at_val

            return JobPosting(
                external_id=job_id,
                source=f"Lever ({slug})",
                title=title,
                company=company_name,
                location=location_str,
                is_remote=is_remote,
                direct_url=direct_url,
                salary=SalaryInfo(raw="Не указана"),
                description_summary=summary,
                description_full=desc_plain,
                published_at=published_at,
                updated_at=published_at,
            )
        except Exception as e:
            logger.warning(f"[{self.name}] Ошибка разбора вакансии ({slug}): {e}")
            return None
