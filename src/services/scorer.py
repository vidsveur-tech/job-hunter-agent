import re
from datetime import datetime, timezone
from typing import Dict, List, NamedTuple, Tuple

from src.models.config_models import SearchProfile
from src.models.geo import classify_region as classify_region
from src.models.job import JobPosting, JobStatus
from src.services import scorer_rules
from src.services.scorer_rules import AI_PATTERNS as AI_PATTERNS
from src.services.scorer_rules import ALLOWED_LANG_PATTERNS as ALLOWED_LANG_PATTERNS
from src.services.scorer_rules import AMERICA_TIMEZONE_PATTERNS as AMERICA_TIMEZONE_PATTERNS
from src.services.scorer_rules import AUTOMATION_PATTERNS as AUTOMATION_PATTERNS
from src.services.scorer_rules import CRYPTO_IGAMING_KEYWORDS as CRYPTO_IGAMING_KEYWORDS
from src.services.scorer_rules import DISALLOWED_LANG_PATTERNS as DISALLOWED_LANG_PATTERNS
from src.services.scorer_rules import DISALLOWED_MIGRATION_PATTERNS as DISALLOWED_MIGRATION_PATTERNS
from src.services.scorer_rules import EXCLUDED_URL_PATTERNS as EXCLUDED_URL_PATTERNS
from src.services.scorer_rules import IDEAL_REGIONS_KEYWORDS as IDEAL_REGIONS_KEYWORDS
from src.services.scorer_rules import JUNIOR_DESC_PATTERNS as JUNIOR_DESC_PATTERNS
from src.services.scorer_rules import JUNIOR_TITLE_PATTERN as JUNIOR_TITLE_PATTERN
from src.services.scorer_rules import OFFICE_LOCATION_PATTERNS as OFFICE_LOCATION_PATTERNS
from src.services.scorer_rules import RUSSIA_ABROAD_ALLOWED_PATTERNS as RUSSIA_ABROAD_ALLOWED_PATTERNS
from src.services.scorer_rules import SKILL_PATTERNS as SKILL_PATTERNS
from src.services.scorer_rules import TARGET_DOMAINS as TARGET_DOMAINS
from src.services.scorer_rules import WORK_FORMAT_RESTRICTION_PATTERNS as WORK_FORMAT_RESTRICTION_PATTERNS


class FilterResult(NamedTuple):
    blocked: bool
    code: str
    reason: str


class JobScorer:
    # Реэкспорт таблиц правил на классе для обратной совместимости
    AMERICA_TIMEZONE_PATTERNS = AMERICA_TIMEZONE_PATTERNS
    WORK_FORMAT_RESTRICTION_PATTERNS = WORK_FORMAT_RESTRICTION_PATTERNS
    OFFICE_LOCATION_PATTERNS = OFFICE_LOCATION_PATTERNS
    EXCLUDED_URL_PATTERNS = EXCLUDED_URL_PATTERNS
    RUSSIA_ABROAD_ALLOWED_PATTERNS = RUSSIA_ABROAD_ALLOWED_PATTERNS
    DISALLOWED_MIGRATION_PATTERNS = DISALLOWED_MIGRATION_PATTERNS
    IDEAL_REGIONS_KEYWORDS = IDEAL_REGIONS_KEYWORDS
    SKILL_PATTERNS: Dict[str, List[str]] = SKILL_PATTERNS
    ALLOWED_LANG_PATTERNS = ALLOWED_LANG_PATTERNS
    DISALLOWED_LANG_PATTERNS = DISALLOWED_LANG_PATTERNS
    JUNIOR_TITLE_PATTERN = JUNIOR_TITLE_PATTERN
    JUNIOR_DESC_PATTERNS = JUNIOR_DESC_PATTERNS
    AI_PATTERNS = AI_PATTERNS
    AUTOMATION_PATTERNS = AUTOMATION_PATTERNS
    TARGET_DOMAINS = TARGET_DOMAINS
    CRYPTO_IGAMING_KEYWORDS = CRYPTO_IGAMING_KEYWORDS

    def __init__(self, search_profile: SearchProfile):
        self.profile = search_profile

    def _check_disallowed_languages(self, job: JobPosting) -> Tuple[bool, str]:
        """
        Правило 1 и 2:
        - Если указан язык Java, JavaScript, C#, Go, Kotlin для автоматизации и НЕТ альтернативы Python -> исключить.
        - Если указаны разные языки (включая Python) -> оставить.
        - Если язык не указан вовсе -> оставить.
        """
        if not getattr(self.profile, "languages_filter", None) or not self.profile.languages_filter.enabled:
            return False, ""

        combined_text = f"{job.title}\n{job.description_full or ''}\n{' '.join(job.description_summary)}".lower()

        matched_disallowed: List[str] = []
        for lang_name, pat_re in scorer_rules.DISALLOWED_LANG_RES:
            if pat_re.search(combined_text):
                matched_disallowed.append(lang_name)

        if matched_disallowed:
            # Если запрещенный язык прямо указан в заголовке (например, 'QA Automation Engineer C#' или 'Senior .NET Test Automation Engineer'),
            # то в заголовке обязательно должен быть указан и разрешенный язык (Python / JS / TS)
            title_lower = job.title.lower()
            title_has_disallowed = any(pat_re.search(title_lower) for _, pat_re in scorer_rules.DISALLOWED_LANG_RES)
            if title_has_disallowed:
                title_has_allowed = any(pat_re.search(title_lower) for pat_re in scorer_rules.TITLE_ALLOWED_LANG_RES)
                if not title_has_allowed:
                    langs_str = ", ".join(matched_disallowed)
                    return True, f"Язык автоматизации: {langs_str} без альтернативы на Python/JS/TS"

            has_allowed_alternative = any(pat_re.search(combined_text) for pat_re in scorer_rules.ALLOWED_LANG_RES)
            if not has_allowed_alternative:
                langs_str = ", ".join(matched_disallowed)
                return True, f"Язык автоматизации: {langs_str} без альтернативы на Python/JS/TS"

        return False, ""

    def _check_freshness(self, job: JobPosting) -> Tuple[bool, str]:
        """Проверяет свежесть вакансии по published_at относительно profile.max_age_days."""
        max_days = self.profile.max_age_days
        if not max_days or max_days <= 0:
            return False, ""
        raw = job.published_at
        if not raw or not str(raw).strip():
            return False, ""

        s = str(raw).strip()
        dt = None
        if s.isdigit():
            ts = int(s)
            if ts > 1_000_000_000_000:
                ts = ts / 1000
            try:
                dt = datetime.fromtimestamp(ts, tz=timezone.utc)
            except (ValueError, OSError):
                return False, ""
        else:
            if s.endswith("Z"):
                s = s[:-1] + "+00:00"
            try:
                dt = datetime.fromisoformat(s)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
            except ValueError:
                return False, ""

        age_days = (datetime.now(timezone.utc) - dt).days
        if age_days > max_days:
            return True, f"Вакансия устарела ({age_days} дн. > {max_days} дн.)"
        return False, ""

    def _check_grade_level(self, job: JobPosting) -> Tuple[bool, str]:
        """
        Правило 5:
        - Если грейд не указан или указан middle/senior/lead -> подходит.
        - Если указан junior/intern/trainee/стажер -> не подходит (исключить).
        """
        if not getattr(self.profile, "grades_filter", None) or not self.profile.grades_filter.enabled:
            return False, ""

        title_lower = job.title.lower()
        if scorer_rules.JUNIOR_TITLE_RE.search(title_lower):
            return True, f"Грейд Junior / Intern в названии: '{job.title}'"

        desc_lower = (job.description_full or "").lower()
        for pat_re in scorer_rules.JUNIOR_DESC_RES:
            if pat_re.search(desc_lower):
                return True, "Грейд Junior / Intern в описании вакансии"

        return False, ""

    def _check_salary_threshold(self, job: JobPosting) -> Tuple[bool, str]:
        """
        Правило 3 и 4:
        - Без указания зарплаты -> оставить (True подходит).
        - Зарплата ниже 150 000 руб или эквивалента в USD/EUR -> исключить.
        - Если указан диапазон, где верхняя планка >= 150 000 руб -> оставить.
        """
        sal = job.salary
        if not sal or (sal.from_amount is None and sal.to_amount is None):
            return False, ""  # Правило 3: без указания зарплаты берем

        min_rub = getattr(self.profile.salary, "min_amount_rub", 150000) or 150000
        rates = getattr(self.profile.salary, "rates_to_rub", {}) or {
            "RUB": 1.0, "RUR": 1.0, "USD": 82.0, "EUR": 88.0, "KZT": 0.19, "BYN": 28.0, "GEL": 34.0, "GBP": 118.0
        }

        curr = (sal.currency or "RUB").upper().strip()
        rate = rates.get(curr)
        if rate is None:
            if curr in ("$", "USDT"):
                rate = rates.get("USD", 82.0)
            elif curr == "€":
                rate = rates.get("EUR", 88.0)
            elif curr == "₸":
                rate = rates.get("KZT", 0.19)
            elif curr == "£":
                rate = rates.get("GBP", 118.0)
            else:
                rate = 1.0

        # Нормализация годовой зарплаты для зарубежных источников
        from_amt = sal.from_amount
        to_amt = sal.to_amount

        if curr in ("USD", "EUR", "GBP"):
            if to_amt and to_amt > 15000:
                to_amt = to_amt / 12.0
            if from_amt and from_amt > 15000:
                from_amt = from_amt / 12.0

        # Если есть верхняя планка (до N): проверяем, может ли она достигать 150k
        if to_amt is not None:
            to_rub = to_amt * rate
            if to_rub < min_rub:
                return True, f"Зарплата ниже 150 000 руб (макс. ~{int(to_rub):,} руб: {sal.display()})"
        elif from_amt is not None:
            from_rub = from_amt * rate
            if from_rub < min_rub:
                return True, f"Зарплата ниже 150 000 руб (~{int(from_rub):,} руб: {sal.display()})"

        return False, ""

    def check_filter(self, job: JobPosting) -> FilterResult:
        """
        Проверяет вакансию по черному списку компаний, стоп-словам, исключенным регионам,
        таймзонам, формату работы, грейду, языкам, зарплате и свежести.
        Возвращает FilterResult(blocked, code, reason).
        """
        title_lower = job.title.lower()
        company_lower = job.company.lower()
        loc_lower = (job.location or "").lower()
        desc_lower = (job.description_full or "").lower()

        # 1. Проверка компании
        for black_comp in self.profile.blacklist.companies:
            if black_comp.lower() in company_lower:
                return FilterResult(True, "blacklist", f"Компания '{job.company}' в черном списке ({black_comp})")

        # 2. Проверка обязательных ключевых слов в названии должности (Mandatory match)
        if self.profile.keywords.mandatory_any:
            has_mandatory = any(
                re.search(rf"\b{re.escape(kw.lower())}\b", title_lower)
                for kw in self.profile.keywords.mandatory_any
            )
            if not has_mandatory:
                return FilterResult(
                    True,
                    "mandatory_keyword",
                    f"В названии нет обязательных ключевых слов ({', '.join(self.profile.keywords.mandatory_any)})",
                )

        # 3. Проверка стоп-слов в названии
        for stop_title in self.profile.blacklist.stop_words_in_title:
            escaped = re.escape(stop_title.lower()).replace(r"\*", r"\w*")
            pattern = rf"\b{escaped}\b"
            if re.search(pattern, title_lower):
                return FilterResult(True, "stop_word_title", f"Стоп-слово в названии: '{stop_title}'")

        # 4. Проверка исключенных регионов в локации, названии и описании
        reg_cat, _ = classify_region(job.location)
        excluded_lower = [r.lower() for r in self.profile.excluded_regions]
        allow_russia_abroad = any(pat_re.search(desc_lower) for pat_re in scorer_rules.RUSSIA_ABROAD_ALLOWED_RES)

        # Если локация относится к России и Россия исключена профилем (если нет маркера работы из-за границы)
        if (
            reg_cat == "russia"
            and not allow_russia_abroad
            and any(r in excluded_lower for r in ("russia", "россия", "рф", "russian federation"))
        ):
            return FilterResult(True, "geo", f"Исключенный регион: Россия / город РФ (локация: '{job.location}')")

        for ex_region in self.profile.excluded_regions:
            ex_reg_lower = ex_region.lower()
            if allow_russia_abroad and classify_region(ex_reg_lower)[0] == "russia":
                continue
            pattern = rf"\b{re.escape(ex_reg_lower)}\b"
            # 4.1 В локации или заголовке
            if re.search(pattern, loc_lower) or re.search(pattern, title_lower):
                return FilterResult(
                    True,
                    "geo",
                    f"Исключенный регион: '{ex_region}' (локация/заголовок: '{job.location} | {job.title}')",
                )
            # 4.2 В описании в связке с локализацией (based, located, reside, citizens, remote in)
            context_pattern = (
                rf"\b(?:only|based|located|reside|authorized|living|legal|citizens?|residents?|remote\s+(?:in|within))"
                rf"\s+(?:in\s+)?{re.escape(ex_reg_lower)}\b"
            )
            if re.search(context_pattern, desc_lower):
                return FilterResult(True, "geo", f"Исключенный регион по контексту описания: '{ex_region}'")

        # 5. Проверка стоп-слов в описании
        for stop_desc in self.profile.blacklist.stop_words_in_description:
            escaped = re.escape(stop_desc.lower()).replace(r"\*", r"\w*")
            pattern = rf"\b{escaped}\b"
            if re.search(pattern, desc_lower):
                return FilterResult(True, "stop_word_desc", f"Стоп-фраза в описании: '{stop_desc}'")

        # 6. Проверка строгой фильтрации таймзон и ограничений по Америке (если включена)
        if self.profile.timezones.strict_filter:
            for tz_re in scorer_rules.AMERICA_TIMEZONE_RES:
                if tz_re.search(desc_lower) or tz_re.search(title_lower):
                    return FilterResult(
                        True,
                        "timezone",
                        "Неподходящий часовой пояс / ограничение локации (Америка/UTC-)",
                    )

        # 6.1 Проверка офисного / гибридного формата при remote_only
        if self.profile.work_format.remote_only:
            if not job.is_remote:
                return FilterResult(True, "format", "Вакансия помечена источником как не удаленная (is_remote=False)")

            if scorer_rules.HYBRID_ONSITE_TITLE_RE.search(title_lower):
                return FilterResult(True, "format", f"Гибридный или офисный формат в заголовке: '{job.title}'")

            loc_has_remote_override = (
                any(pat_re.search(loc_lower) for pat_re in scorer_rules.REMOTE_CONFIRM_RES)
                or allow_russia_abroad
            )

            for loc_re in scorer_rules.OFFICE_LOCATION_RES:
                if loc_re.search(loc_lower) and not loc_has_remote_override:
                    return FilterResult(True, "format", f"Офисный адрес или гибрид в локации: '{job.location}'")

            for wf_re in scorer_rules.WORK_FORMAT_RESTRICTION_RES:
                if wf_re.search(desc_lower) or wf_re.search(title_lower) or wf_re.search(loc_lower):
                    return FilterResult(
                        True,
                        "format",
                        "Не подходит формат работы (офис / гибрид / локальная привязка к стране)",
                    )

            # Обязательное подтверждение удаленки для пустых описаний
            # (для непустых — полагаемся на is_remote от источника, т.к. remote-only борды не всегда пишут 'remote' в тексте)
            full_content = f"{title_lower} {loc_lower} {desc_lower}"
            has_remote_sign = any(pat_re.search(full_content) for pat_re in scorer_rules.REMOTE_CONFIRM_RES)
            if not desc_lower.strip() and not has_remote_sign:
                return FilterResult(
                    True,
                    "format",
                    "Пустое описание без подтверждения удаленного формата (remote / удаленка)",
                )

        # 6.2 Проверка ссылок на исключенные регионы (US, Costa Rica, LATAM)
        direct_url_lower = (job.direct_url or "").lower()
        for url_pat, url_re in scorer_rules.EXCLUDED_URL_RES:
            if url_re.search(direct_url_lower):
                return FilterResult(
                    True,
                    "excluded_url",
                    f"Ссылка ведет на исключенный регион / агрегатор США ({url_pat})",
                )

        # 6.3 Проверка миграционных/непрофильных стеков (Java-миграции, Gonkey)
        for mig_pat, mig_re in scorer_rules.DISALLOWED_MIGRATION_RES:
            if mig_re.search(desc_lower):
                return FilterResult(True, "migration_stack", f"Непрофильный переходный стек ({mig_pat})")

        # 7. Правило 5: Проверка грейда (Junior / Intern отсекаются)
        is_junior, junior_reason = self._check_grade_level(job)
        if is_junior:
            return FilterResult(True, "grade", junior_reason)

        # 8. Правило 1 и 2: Проверка языков (Java/JavaScript/C#/Go/Kotlin без Python отсекаются)
        is_bad_lang, lang_reason = self._check_disallowed_languages(job)
        if is_bad_lang:
            return FilterResult(True, "language", lang_reason)

        # 8.1 Проверка языка текста описания (только description_full; заголовки часто на EN)
        allowed_text_langs = {lang.lower().strip() for lang in (self.profile.work_format.languages or [])}
        if allowed_text_langs:
            detected_lang = scorer_rules.detect_non_en_ru_language(job.description_full or "")
            if detected_lang and detected_lang not in allowed_text_langs:
                return FilterResult(
                    True,
                    "language_text",
                    f"Описание вакансии не на EN/RU (определен язык: {detected_lang.upper()})",
                )

        # 9. Правило 3 и 4: Проверка минимальной зарплаты
        is_low_sal, sal_reason = self._check_salary_threshold(job)
        if is_low_sal:
            return FilterResult(True, "salary", sal_reason)

        # 10. Проверка свежести по published_at (без даты — не отсеивается)
        is_stale, stale_reason = self._check_freshness(job)
        if is_stale:
            return FilterResult(True, "stale", stale_reason)

        return FilterResult(False, "passed", "")

    def is_blacklisted(self, job: JobPosting) -> Tuple[bool, str]:
        """
        Обратно-совместимая обёртка над check_filter(job).
        Возвращает (is_blacklisted, reason).
        """
        result = self.check_filter(job)
        return result.blocked, result.reason

    def _match_skill(self, skill: str, text_lower: str) -> bool:
        """Проверяет наличие навыка в тексте с учетом синонимов и границ слов."""
        key = skill.lower().strip()
        # Игнорируем слово manual при расчете навыков (Правило 6)
        if key in ("manual", "ручное", "ручной"):
            return False
        compiled_patterns = scorer_rules.SKILL_RES.get(key)
        if compiled_patterns is not None:
            return any(pat_re.search(text_lower) for pat_re in compiled_patterns)
        pattern = rf"(?:\b|\_){re.escape(key)}(?:\b|\_)"
        return bool(re.search(pattern, text_lower))

    def score_job(self, job: JobPosting, *, skip_filter: bool = False) -> JobPosting:
        """
        Вычисляет Match Score (0–100%), список совпавших и недостающих навыков,
        а также определяет региональную категорию вакансии.
        Если skip_filter=True, повторная проверка check_filter пропускается.
        """
        # Классифицируем регион локации
        reg_cat, reg_label = classify_region(job.location)
        job.region_category = reg_cat
        job.region_label = reg_label

        if not skip_filter:
            is_tracked_by_user = (
                job.status in (JobStatus.APPLIED, JobStatus.INTERVIEW, JobStatus.OFFER, JobStatus.BOOKMARKED)
                or bool(job.applied_url and job.applied_url.strip())
            )
            filter_result = self.check_filter(job)
            if filter_result.blocked and not is_tracked_by_user:
                job.match_score = 0
                if not job.custom_notes:
                    job.custom_notes = f"Отфильтровано: {filter_result.reason}"
                return job

        combined_text = f"{job.title}\n{job.description_full or ''}\n{' '.join(job.description_summary)}"
        text_lower = combined_text.lower()
        title_lower = job.title.lower()
        loc_lower = (job.location or "").lower()

        # 1. Совпадение первичных навыков (фиксированные баллы: Python +10, Playwright +10, API +5)
        matched_primary: List[str] = []
        missing_primary: List[str] = []
        primary_weights = {
            "python": 10,
            "playwright": 10,
            "api": 5,
            "backend": 5,
            "web": 5,
        }
        primary_score = 0.0
        for skill in self.profile.skills.primary:
            if self._match_skill(skill, text_lower):
                matched_primary.append(skill)
                primary_score += primary_weights.get(skill.lower().strip(), 0)
            else:
                missing_primary.append(skill)

        # Отдельные бонусы за Backend (+5) и Web (+5), если их нет в profile.skills.primary
        bonus_tags: List[str] = []
        primary_lower_set = {s.lower().strip() for s in self.profile.skills.primary}
        if "backend" not in primary_lower_set and self._match_skill("backend", text_lower):
            primary_score += 5
            bonus_tags.append("Backend")
        if "web" not in primary_lower_set and self._match_skill("web", text_lower):
            primary_score += 5
            bonus_tags.append("Web")

        # 2. Совпадение вторичных навыков (Secondary skills: вес до 20 баллов)
        matched_secondary: List[str] = []
        for skill in self.profile.skills.secondary:
            if self._match_skill(skill, text_lower):
                matched_secondary.append(skill)

        # 3. Совпадение роли и модификаторов в названии (до 15 баллов)
        role_points = 0
        for kw in self.profile.keywords.mandatory_any:
            if re.search(rf"\b{re.escape(kw.lower())}\b", title_lower):
                role_points += 10
                break

        for mod in self.profile.keywords.role_modifiers:
            if re.search(rf"\b{re.escape(mod.lower())}\b", title_lower):
                role_points += 5

        role_score = min(role_points, 15)  # макс 15 баллов

        # 4. Правило 6: Бонус за Automation (дополнительные баллы: 10 баллов, без двойного учёта в secondary_score)
        scoring_rules = getattr(self.profile, "scoring_rules", None)
        automation_bonus = 0
        has_automation = any(pat_re.search(text_lower) for pat_re in scorer_rules.AUTOMATION_RES)
        if has_automation:
            automation_bonus = scoring_rules.automation_bonus if scoring_rules else 10
            if "Automation" not in matched_primary and "Automation" not in matched_secondary:
                bonus_tags.append("Automation")

        # 5. Правило 7: Бонус за AI / LLM / ИИ (дополнительные баллы: 10 баллов, без двойного учёта в secondary_score)
        ai_bonus = 0
        has_ai = any(pat_re.search(text_lower) for pat_re in scorer_rules.AI_RES)
        if has_ai:
            ai_bonus = scoring_rules.ai_ml_bonus if scoring_rules else 10
            if "AI / ИИ" not in matched_secondary:
                bonus_tags.append("AI / ИИ")

        # 6. Бонус за идеальный целевой регион / часовой пояс (UTC+5..+12, Казахстан, Азия, ANZ)
        timezone_bonus = 0
        if any(r in loc_lower for r in scorer_rules.IDEAL_REGIONS_KEYWORDS) or reg_cat in ("cis_kz", "asia", "australia"):
            timezone_bonus = 5

        # 6.1 Бонус +10 баллов за явную работу "из любой точки мира" / worldwide
        anywhere_bonus = 0
        if (
            any(pat_re.search(text_lower) for pat_re in scorer_rules.RUSSIA_ABROAD_ALLOWED_RES)
            or any(pat_re.search(loc_lower) for pat_re in scorer_rules.RUSSIA_ABROAD_ALLOWED_RES)
            or bool(re.search(r"\bworldwide\b", loc_lower))
        ):
            anywhere_bonus = 10
            bonus_tags.append("Worldwide / из любой точки мира")

        # 7. Бонус +5 баллов за Crypto / iGaming (по домену TARGET_BOARDS или ключевым словам)
        crypto_igaming_bonus = 0
        has_target_domain = bool(job.domain and job.domain.lower() in scorer_rules.TARGET_DOMAINS)
        has_crypto_igaming_kw = any(kw in text_lower for kw in scorer_rules.CRYPTO_IGAMING_KEYWORDS)
        if has_target_domain or has_crypto_igaming_kw:
            crypto_igaming_bonus = getattr(scoring_rules, "crypto_igaming_bonus", 5) if scoring_rules else 5

        # 7.1 Бонус +5 баллов за компанию из whitelist.companies + пометка в matched_skills
        whitelist_bonus = 0
        company_lower = job.company.lower()
        whitelist_companies = getattr(getattr(self.profile, "whitelist", None), "companies", []) or []
        if any(wc.lower() in company_lower for wc in whitelist_companies if wc.strip()):
            whitelist_bonus = getattr(scoring_rules, "whitelist_bonus", 5) if scoring_rules else 5
            bonus_tags.append("Whitelist (priority company)")

        # 7.2 Бонус +5 баллов за вакансию на русском языке
        russian_bonus = 5 if scorer_rules.is_russian_text(combined_text) else 0
        if russian_bonus:
            bonus_tags.append("RU")

        # 8. Штрафы (не баним жестко, но понижаем в выдаче)
        mobile_penalty = 10 if scorer_rules.MOBILE_TITLE_RE.search(title_lower) else 0
        other_lang_penalty = 5 if scorer_rules.OTHER_LANG_PENALTY_RE.search(text_lower) else 0
        selenium_penalty = 5 if scorer_rules.SELENIUM_RE.search(text_lower) else 0
        high_english_penalty = 5 if scorer_rules.HIGH_ENGLISH_PENALTY_RE.search(text_lower) else 0
        istqb_required = scorer_rules.has_required_istqb(text_lower)
        istqb_penalty = 15 if istqb_required else 0

        # 9. Расчет составляющих скора: secondary по фиксированным группам (без потолка и усреднения)
        matched_sec_lower = {s.lower().strip() for s in matched_secondary}
        secondary_score = 0.0
        # Одиночные навыки:
        if "agile" in matched_sec_lower:
            secondary_score += 2
        if "pytest" in matched_sec_lower:
            secondary_score += 3
        if "allure" in matched_sec_lower:
            secondary_score += 3
        if "docker" in matched_sec_lower:
            secondary_score += 2
        if "rabbitmq" in matched_sec_lower:
            secondary_score += 1
        # Группы (каждая начисляется 1 раз):
        if matched_sec_lower & {"postman", "fastapi", "swagger", "openapi"}:
            secondary_score += 3
        if matched_sec_lower & {"rest", "graphql"}:
            secondary_score += 3
        if matched_sec_lower & {"sql", "postgresql", "mysql", "mongodb"}:
            secondary_score += 3
        if matched_sec_lower & {"github actions", "gitlab", "gitlab ci/cd", "ci/cd"}:
            secondary_score += 3

        total_score = int(
            primary_score
            + secondary_score
            + role_score
            + automation_bonus
            + ai_bonus
            + timezone_bonus
            + anywhere_bonus
            + crypto_igaming_bonus
            + whitelist_bonus
            + russian_bonus
            - mobile_penalty
            - other_lang_penalty
            - selenium_penalty
            - high_english_penalty
            - istqb_penalty
        )
        total_score = max(0, min(100, total_score))

        if istqb_required:
            missing_primary.append("ISTQB (required)")

        job.match_score = total_score
        job.matched_skills = matched_primary + matched_secondary + bonus_tags
        job.missing_skills = missing_primary

        return job
