import logging
import re
from datetime import datetime
from typing import List, Optional

from src.fetchers.base import BaseJobFetcher, clean_html
from src.models.config_models import SearchProfile
from src.models.job import JobPosting, SalaryInfo

logger = logging.getLogger("job_hunter.fetchers.himalayas")


class HimalayasFetcher(BaseJobFetcher):
    BASE_URL = "https://himalayas.app/jobs/api"
    SEARCH_URL = "https://himalayas.app/jobs/api/search"
    SEARCH_QUERIES = ("qa", "qa automation", "sdet", "test automation", "playwright", "software tester")
    MAX_PAGES = 3

    def __init__(self):
        super().__init__(name="Himalayas (himalayas.app)", is_free=True)

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        jobs: List[JobPosting] = []
        seen_ids = set()

        try:
            async with self.get_client() as client:
                for query in self.SEARCH_QUERIES:
                    for page in range(1, self.MAX_PAGES + 1):
                        response = await client.get(
                            self.SEARCH_URL,
                            params={"q": query, "page": page},
                        )
                        if response.status_code != 200:
                            logger.warning(
                                f"[{self.name}] Ошибка API (q={query!r}, page={page}) "
                                f"{response.status_code}: {response.text[:150]}"
                            )
                            break

                        data = response.json()
                        items = data.get("jobs", [])
                        if not isinstance(items, list) or not items:
                            break

                        for item in items:
                            item_id = item.get("guid") or item.get("slug") or item.get("title")
                            if item_id in seen_ids:
                                continue
                            seen_ids.add(item_id)

                            job = self._parse_item(item, search_profile)
                            if job:
                                jobs.append(job)

                        if len(items) < 20:
                            break

        except Exception as e:
            logger.error(f"[{self.name}] Исключение при запросе: {e}", exc_info=True)

        logger.info(f"[{self.name}] Найдено вакансий: {len(jobs)}")
        return jobs

    def _is_location_allowed(self, loc_list: List[str], search_profile: SearchProfile) -> bool:
        """Оставляет Worldwide Remote, Portugal, широкие регионы (EU/EMEA/APAC) и страны из target_regions."""
        if not loc_list:
            return True

        broad_tokens = ("worldwide", "global", "anywhere", "europe", "european union", "emea", "apac")
        allowed_countries = {"portugal"}
        for reg in search_profile.target_regions or []:
            r = reg.strip().lower()
            if not r or r in ("europe", "worldwide remote"):
                continue
            allowed_countries.add(r)
            if r == "uk":
                allowed_countries.update(("united kingdom", "great britain"))

        for loc in loc_list:
            loc_l = loc.lower()
            if any(re.search(rf"\b{re.escape(tok)}\b", loc_l) for tok in broad_tokens):
                return True
            if any(re.search(rf"\b{re.escape(c)}\b", loc_l) for c in allowed_countries):
                return True
        return False

    def _parse_item(self, item: dict, search_profile: SearchProfile) -> Optional[JobPosting]:
        try:
            title = item.get("title", "")
            title_lower = title.lower()

            keywords = search_profile.keywords.mandatory_any or ["qa", "quality assurance", "test", "automation"]
            if not any(re.search(rf"\b{re.escape(kw.lower())}\b", title_lower) for kw in keywords):
                return None

            slug = item.get("slug") or item.get("guid") or title
            company = item.get("companyName")
            if not company or str(company).strip().lower() in ("name", "none", "null"):
                company_slug = item.get("companySlug", "")
                company = company_slug.replace("-", " ").title() if company_slug else "Не указана"
            application_link = item.get("applicationLink") or item.get("applicationUrl") or item.get("guid")
            if application_link and str(application_link).startswith("http"):
                direct_url = str(application_link)
            else:
                company_slug = item.get("companySlug", "company")
                direct_url = f"https://himalayas.app/companies/{company_slug}/jobs/{slug}"
            location = item.get("locationRestrictions")
            loc_list = [str(l).strip() for l in location if str(l).strip()] if isinstance(location, list) else []
            loc_str = ", ".join(loc_list) if loc_list else "Worldwide Remote"

            if not self._is_location_allowed(loc_list, search_profile):
                return None

            raw_desc = item.get("description", "")
            cleaned_desc = clean_html(raw_desc)

            sal_min = item.get("minSalary")
            sal_max = item.get("maxSalary")
            currency = item.get("currency", "USD")
            salary_info = SalaryInfo()
            if sal_min or sal_max:
                salary_info.from_amount = float(sal_min) if sal_min else None
                salary_info.to_amount = float(sal_max) if sal_max else None
                salary_info.currency = currency
                salary_info.raw = salary_info.display()

            desc_lines = [l for l in cleaned_desc.split("\n") if len(l) > 30]
            summary = desc_lines[:3] if desc_lines else ["Смотрите подробное описание по ссылке."]

            raw_pub_date = item.get("pubDate")
            published_at = None
            if raw_pub_date:
                try:
                    if isinstance(raw_pub_date, (int, float)):
                        published_at = datetime.fromtimestamp(raw_pub_date).isoformat()
                    else:
                        published_at = str(raw_pub_date)
                except Exception:
                    published_at = str(raw_pub_date)

            return JobPosting(
                external_id=str(slug),
                source="Himalayas",
                title=title,
                company=company,
                location=loc_str,
                is_remote=True,
                direct_url=direct_url,
                salary=salary_info,
                description_summary=summary,
                description_full=cleaned_desc,
                published_at=published_at,
                updated_at=published_at,
            )
        except Exception as e:
            logger.warning(f"[{self.name}] Ошибка разбора вакансии: {e}")
            return None
