from datetime import datetime, timedelta, timezone

import pytest

from src.models.config_models import (
    BlacklistConfig,
    KeywordsConfig,
    SalaryConfig,
    SearchProfile,
    SkillsConfig,
    TimezonesConfig,
    WhitelistConfig,
    WorkFormatConfig,
)
from src.models.job import JobPosting, SalaryInfo
from src.services.scorer import JobScorer


@pytest.fixture
def sample_profile():
    return SearchProfile(
        keywords=KeywordsConfig(
            mandatory_any=["QA", "AQA", "Тестировщик", "SDET", "Tester", "Test Engineer"],
            role_modifiers=["automation", "engineer", "lead", "автоматизатор"],
        ),
        work_format=WorkFormatConfig(remote_only=True),
        target_regions=["Kazakhstan", "Singapore", "Australia", "Europe", "Worldwide Remote"],
        excluded_regions=["Russia", "Россия", "РФ", "Russian Federation", "USA", "US", "United States", "Canada", "LATAM", "Brazil", "Mexico"],
        timezones=TimezonesConfig(min_utc=0, max_utc=12, ideal_min_utc=5, ideal_max_utc=12, strict_filter=True),
        skills=SkillsConfig(
            primary=["Python", "Playwright", "Pytest", "Selenium", "API", "SQL"],
            secondary=["Docker", "Kubernetes", "Allure", "k6", "Jira"],
        ),
        blacklist=BlacklistConfig(
            companies=["ScamCorp", "BadAgency"],
            stop_words_in_title=["1C", "Manual only", "Intern"],
            stop_words_in_description=["работа в офисе", "только на территории рф", "только по рф", "must reside in russia"],
        ),
    )


def test_scorer_blacklist_company(sample_profile):
    scorer = JobScorer(sample_profile)
    job = JobPosting(
        external_id="1",
        source="Test",
        title="Senior QA Automation Engineer",
        company="ScamCorp International",
        direct_url="https://example.com/1",
        description_full="Python Playwright Pytest",
    )
    is_blocked, reason = scorer.is_blacklisted(job)
    assert is_blocked is True
    assert "ScamCorp" in reason

    scored = scorer.score_job(job)
    assert scored.match_score == 0


def test_scorer_stop_words_title(sample_profile):
    scorer = JobScorer(sample_profile)
    job = JobPosting(
        external_id="2",
        source="Test",
        title="1C Тестировщик (Manual only)",
        company="GoodCompany",
        direct_url="https://example.com/2",
        description_full="Python Pytest",
    )
    is_blocked, reason = scorer.is_blacklisted(job)
    assert is_blocked is True
    assert "1C" in reason


def test_scorer_stop_words_performance_in_title(sample_profile):
    sample_profile.blacklist.stop_words_in_title.extend(["Performance*", "Performance", "Нагрузочн*"])
    scorer = JobScorer(sample_profile)

    # 1. Вакансия с Performance в названии должна блокироваться
    job_perf = JobPosting(
        external_id="perf-1",
        source="JetBrains",
        title="QA Performance Engineer (YouTrack)",
        company="JetBrains",
        location="Munich, Germany; Paphos, Cyprus",
        direct_url="https://job-boards.eu.greenhouse.io/jetbrains/jobs/4907234101",
        description_full="Python Playwright performance test automation",
    )
    is_blocked, reason = scorer.is_blacklisted(job_perf)
    assert is_blocked is True
    assert "Performance" in reason
    assert scorer.score_job(job_perf).match_score == 0

    # 2. Вакансия с «Нагрузочное тестирование» в названии должна блокироваться
    job_load = JobPosting(
        external_id="perf-2",
        source="Test",
        title="Тестировщик (нагрузочное тестирование)",
        company="Tech Co",
        location="Europe",
        direct_url="https://example.com/load",
        description_full="Python Playwright API",
    )
    is_blocked, reason = scorer.is_blacklisted(job_load)
    assert is_blocked is True
    assert "Нагрузочн*" in reason

    # 3. Вакансия с performance только в описании (но не в названии) НЕ должна блокироваться
    job_aqa = JobPosting(
        external_id="aqa-perf-desc",
        source="Test",
        title="Senior QA Automation Engineer",
        company="Tech Co",
        location="Europe",
        direct_url="https://example.com/aqa",
        description_full="We build high-performance systems and optimize test execution performance with Python and Playwright.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_aqa)
    assert is_blocked is False
    assert scorer.score_job(job_aqa).match_score > 0


def test_scorer_stop_words_linguistic_in_title(sample_profile):
    sample_profile.blacklist.stop_words_in_title.extend(["Linguistic*", "Лингвист*", "Localization*"])
    scorer = JobScorer(sample_profile)

    # 1. Вакансия с Linguistic в названии
    job_ling = JobPosting(
        external_id="ling-1",
        source="Jobicy",
        title="Norwegian Tech Linguistic Tester",
        company="Welo Global",
        location="Worldwide",
        direct_url="https://example.com/ling",
        description_full="Language testing and quality assurance.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_ling)
    assert is_blocked is True
    assert "Linguistic*" in reason
    assert scorer.score_job(job_ling).match_score == 0

    # 2. Вакансия с Лингвист в названии
    job_ru_ling = JobPosting(
        external_id="ling-2",
        source="Test",
        title="Тестировщик-лингвист (AI QA)",
        company="Global Tech",
        location="Worldwide",
        direct_url="https://example.com/ru-ling",
        description_full="Проверка качества ответов языковых моделей.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_ru_ling)
    assert is_blocked is True
    assert "Лингвист*" in reason


def test_scorer_stop_words_wildcard(sample_profile):
    sample_profile.blacklist.stop_words_in_title.append("строительн*")
    sample_profile.blacklist.stop_words_in_description.append("translation*")
    scorer = JobScorer(sample_profile)

    # 1. Вакансия со склонением в названии: "строительный"
    job_title = JobPosting(
        external_id="build-1",
        source="Test",
        title="QA Automation Engineer (строительный проект)",
        company="BuildTech",
        direct_url="https://example.com/build1",
        description_full="Python Playwright",
    )
    is_blocked, reason = scorer.is_blacklisted(job_title)
    assert is_blocked is True
    assert "строительн*" in reason

    # 2. Вакансия со словом в описании: "translations"
    job_desc = JobPosting(
        external_id="trans-2",
        source="Test",
        title="QA Automation Engineer",
        company="GoodTech",
        direct_url="https://example.com/trans2",
        description_full="We develop high-load translations platforms with Python.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_desc)
    assert is_blocked is True
    assert "translation*" in reason


def test_scorer_excluded_regions(sample_profile):
    scorer = JobScorer(sample_profile)

    # Вакансия из США
    job_usa = JobPosting(
        external_id="usa-1",
        source="Test",
        title="QA Automation Engineer",
        company="US Tech",
        location="USA",
        direct_url="https://example.com/usa",
        description_full="Python Playwright Pytest",
    )
    is_blocked, reason = scorer.is_blacklisted(job_usa)
    assert is_blocked is True
    assert "Исключенный регион" in reason
    assert scorer.score_job(job_usa).match_score == 0

    # Вакансия из Канады
    job_canada = JobPosting(
        external_id="can-1",
        source="Test",
        title="QA Automation Engineer",
        company="Maple Tech",
        location="Canada",
        direct_url="https://example.com/canada",
        description_full="Python Playwright Pytest",
    )
    is_blocked, reason = scorer.is_blacklisted(job_canada)
    assert is_blocked is True
    assert "Canada" in reason

    # Вакансия из LATAM
    job_latam = JobPosting(
        external_id="latam-1",
        source="Test",
        title="Senior SDET",
        company="Truelogic",
        location="LATAM",
        direct_url="https://example.com/latam",
        description_full="Python Playwright Pytest",
    )
    is_blocked, reason = scorer.is_blacklisted(job_latam)
    assert is_blocked is True
    assert "LATAM" in reason

    # Вакансии из России и городов РФ (должны блокироваться)
    russian_locations = [
        "Москва",
        "Москва, р-н Коптево",
        "Санкт-Петербург",
        "Калуга, улица Гагарина, 1",
        "Тула, р-н Советский",
        "Новосибирск",
        "Одинцово",
        "Зеленоград",
        "Нижний Новгород",
        "Орел",
        "Россия",
    ]
    for loc in russian_locations:
        job_ru = JobPosting(
            external_id=f"ru-{loc}",
            source="HeadHunter",
            title="QA Automation Engineer",
            company="RuTech",
            location=loc,
            direct_url="https://hh.ru/vacancy/123",
            description_full="Python Playwright Pytest API SQL",
        )
        is_blocked, reason = scorer.is_blacklisted(job_ru)
        assert is_blocked is True, f"Локация '{loc}' должна быть заблокирована"
        assert scorer.score_job(job_ru).match_score == 0


def test_scorer_keep_foreign_headhunter_jobs(sample_profile):
    """Проверяет, что вакансии HeadHunter для Казахстана, Кипра, Грузии, Беларуси и др. сохраняются."""
    scorer = JobScorer(sample_profile)

    foreign_hh_cases = [
        ("Алматы", "cis_kz"),
        ("Астана", "cis_kz"),
        ("Минск", "cis_kz"),
        ("Тбилиси", "cis_kz"),
        ("Белград", "europe"),
        ("Черногория", "europe"),
        ("Лимасол", "europe"),
    ]

    for loc, expected_cat in foreign_hh_cases:
        job_foreign = JobPosting(
            external_id=f"hh-{loc}",
            source="HeadHunter",
            title="Senior QA Automation Engineer",
            company="Global Solutions",
            location=loc,
            direct_url="https://hh.ru/vacancy/456",
            description_full="Python Playwright Pytest API SQL Docker",
        )
        is_blocked, reason = scorer.is_blacklisted(job_foreign)
        assert is_blocked is False, f"Локация '{loc}' НЕ должна блокироваться. Причина блокировки: {reason}"
        scored = scorer.score_job(job_foreign)
        assert scored.match_score > 0, f"Match score для '{loc}' должен быть > 0"
        assert scored.region_category == expected_cat


def test_scorer_stop_words_russia_residency(sample_profile):
    """Проверяет отсечение вакансий с жестким требованием нахождения на территории РФ в описании."""
    scorer = JobScorer(sample_profile)

    job_remote_ru_only = JobPosting(
        external_id="ru-desc-1",
        source="HeadHunter",
        title="QA Automation Engineer",
        company="TechCorp",
        location="Remote",
        direct_url="https://example.com/ru-desc",
        description_full="Удаленная работа. Кандидат должен находиться только на территории РФ. Стек: Python, Playwright.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_remote_ru_only)
    assert is_blocked is True
    assert "только на территории рф" in reason
    assert scorer.score_job(job_remote_ru_only).match_score == 0


def test_scorer_timezone_strict_filter(sample_profile):
    scorer = JobScorer(sample_profile)

    job_tz = JobPosting(
        external_id="tz-1",
        source="Test",
        title="QA Engineer",
        company="Global Co",
        location="Remote",
        direct_url="https://example.com/tz",
        description_full="Must work in EST timezone hours only. Python Playwright.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_tz)
    assert is_blocked is True
    assert "часовой пояс" in reason.lower()


def test_scorer_ideal_region_bonus(sample_profile):
    scorer = JobScorer(sample_profile)

    # Вакансия из Казахстана (идеальный регион)
    job_kz = JobPosting(
        external_id="kz-1",
        source="Test",
        title="Senior QA Automation Engineer",
        company="Kaspi",
        location="Казахстан / Алматы",
        direct_url="https://example.com/kz",
        description_full="Python Playwright Pytest API SQL Docker",
    )
    scored_kz = scorer.score_job(job_kz)
    assert scored_kz.match_score == 57

    # Вакансия из Европы (подходящий регион, но без идеального бонуса)
    job_eu = JobPosting(
        external_id="eu-1",
        source="Test",
        title="Senior QA Automation Engineer",
        company="EuroTech",
        location="Europe / Remote",
        direct_url="https://example.com/eu",
        description_full="Python Playwright Pytest API SQL Docker",
    )
    scored_eu = scorer.score_job(job_eu)
    # Казахстан получает +10 бонус за таймзону
    assert scored_kz.match_score > scored_eu.match_score


def test_us_state_mention_in_company_intro_not_blocked(sample_profile):
    scorer = JobScorer(sample_profile)
    job_uk = JobPosting(
        external_id="hrd-2822000",
        source="Recruitee (hardrockdigital)",
        title="QA Automation Engineer - Quantitative Sports",
        company="Hard Rock Digital",
        location="United Kingdom (Remote)",
        is_remote=True,
        direct_url="https://hardrockdigital.recruitee.com/o/qa-automation-engineer-quantitative-sports",
        description_full="Rooted in the Seminole Tribe of Florida. Build automated testing suites for UI and API layers using Python and SQL.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_uk)
    assert is_blocked is False, reason
    assert scorer.score_job(job_uk).match_score > 0

    job_fl_only = job_uk.model_copy(
        update={"description_full": "Must be located in Florida to work on this role."}
    )
    is_blocked_fl, _ = scorer.is_blacklisted(job_fl_only)
    assert is_blocked_fl is True


def test_scorer_high_match(sample_profile):
    scorer = JobScorer(sample_profile)
    job = JobPosting(
        external_id="3",
        source="Test",
        title="Lead QA Automation Engineer",
        company="AwesomeTech",
        location="Worldwide Remote",
        direct_url="https://example.com/3",
        description_full="We need an expert in Python, Playwright, Pytest, Selenium, REST API, SQL, Docker, Allure, Kubernetes.",
    )
    scored = scorer.score_job(job)
    assert scored.match_score == 60
    assert "Python" in scored.matched_skills
    assert "Playwright" in scored.matched_skills


def test_scorer_mandatory_keyword_required(sample_profile):
    scorer = JobScorer(sample_profile)

    # Вакансия без QA/AQA/Тестировщик в названии (например, Senior Data Architect или Engineering Manager)
    job_non_qa = JobPosting(
        external_id="non-qa-1",
        source="Test",
        title="Senior Data Architect",
        company="SwingDev",
        location="Worldwide Remote",
        direct_url="https://example.com/non-qa",
        description_full="We use Python, PostgreSQL, Docker, CI/CD and cooperate with QA teams.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_non_qa)
    assert is_blocked is True
    assert "обязательных ключевых слов" in reason
    assert scorer.score_job(job_non_qa).match_score == 0


def test_classify_region():
    from src.services.scorer import classify_region

    # 1. Германия / Берлин -> Европа
    cat, label = classify_region("Berlin, Germany")
    assert cat == "europe"
    assert "Европа" in label

    cat, label = classify_region("Germany")
    assert cat == "europe"

    cat, label = classify_region("Romania")
    assert cat == "europe"

    cat, label = classify_region("Белград")
    assert cat == "europe"

    # 2. Казахстан / СНГ без России
    cat, label = classify_region("Алматы")
    assert cat == "cis_kz"
    assert "Казахстан" in label

    cat, label = classify_region("Астана")
    assert cat == "cis_kz"

    cat, label = classify_region("Минск")
    assert cat == "cis_kz"

    # 3. Россия (не должна попадать в cis_kz)
    cat, label = classify_region("Москва")
    assert cat == "russia"
    assert "Россия" in label

    cat, label = classify_region("Санкт-Петербург")
    assert cat == "russia"

    cat, label = classify_region("Одинцово")
    assert cat == "russia"

    # 4. Азия
    cat, label = classify_region("Singapore")
    assert cat == "asia"
    assert "Азия" in label

    cat, label = classify_region("Hong Kong")
    assert cat == "asia"

    cat, label = classify_region("Bali, Indonesia")
    assert cat == "asia"

    # 5. Австралия
    cat, label = classify_region("Sydney, Australia")
    assert cat == "australia"
    assert "Австралия" in label

    cat, label = classify_region("Auckland, New Zealand")
    assert cat == "australia"

    # 6. Global Remote
    cat, label = classify_region("Worldwide")
    assert cat == "global"


def test_updated_profile_skills_scoring():
    profile = SearchProfile(
        keywords=KeywordsConfig(
            mandatory_any=["QA", "Quality Assurance", "Тестировщик", "Test Engineer", "AQA"],
            role_modifiers=["engineer", "automation", "lead", "senior"],
        ),
        work_format=WorkFormatConfig(remote_only=True),
        target_regions=["Kazakhstan", "Europe"],
        excluded_regions=["USA", "Canada"],
        timezones=TimezonesConfig(min_utc=0, max_utc=12),
        skills=SkillsConfig(
            primary=["Python", "Playwright", "API"],
            secondary=["Docker", "Allure", "Jira", "CI/CD", "PostgreSQL", "Pytest"],
        ),
        blacklist=BlacklistConfig(),
    )
    scorer = JobScorer(profile)

    # Вакансия со всеми primary навыками и вторичными
    job_full = JobPosting(
        external_id="full-1",
        source="Test",
        title="Senior QA Automation Engineer",
        company="TechCorp",
        location="Berlin, Germany",
        direct_url="https://example.com/full",
        description_full="Python3 Playwright REST API Pytest Docker CI/CD PostgreSQL",
    )
    scored_full = scorer.score_job(job_full)
    assert scored_full.match_score == 61
    assert scored_full.region_category == "europe"
    assert set(scored_full.missing_skills) == set()
    assert "Python" in scored_full.matched_skills
    assert "Playwright" in scored_full.matched_skills
    assert "API" in scored_full.matched_skills

    # Вакансия без Playwright
    job_no_pw = JobPosting(
        external_id="no-pw-1",
        source="Test",
        title="QA Automation Engineer",
        company="TechCorp",
        location="Алматы",
        direct_url="https://example.com/no-pw",
        description_full="Python, REST API, Pytest, Docker",
    )
    scored_no_pw = scorer.score_job(job_no_pw)
    assert scored_no_pw.region_category == "cis_kz"
    assert "Playwright" in scored_no_pw.missing_skills
    assert scored_no_pw.match_score < scored_full.match_score


def test_language_filter_disallowed_without_python(sample_profile):
    scorer = JobScorer(sample_profile)

    # 1. Вакансия только на Java
    job_java = JobPosting(
        external_id="lang-java",
        source="Test",
        title="Fullstack QA Engineer (Java)",
        company="MetaSharks",
        direct_url="https://example.com/java",
        description_full="Опыт автоматизации на Java, Selenium, TestNG, Maven.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_java)
    assert is_blocked is True
    assert "Java" in reason
    assert "без альтернативы на Python" in reason
    assert scorer.score_job(job_java).match_score == 0

    # 2. Вакансия только на C#
    job_csharp = JobPosting(
        external_id="lang-csharp",
        source="Test",
        title="Fullstack QA Engineer (Manual + Automation C#)",
        company="GetMatch",
        direct_url="https://example.com/csharp",
        description_full="Автоматизация на C# .NET, NUnit.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_csharp)
    assert is_blocked is True
    assert "C#" in reason
    assert scorer.score_job(job_csharp).match_score == 0

    # 3. Вакансия только на Kotlin
    job_kotlin = JobPosting(
        external_id="lang-kotlin",
        source="Test",
        title="Fullstack QA engineer / Инженер по тестированию (Kotlin)",
        company="CodeFormat",
        direct_url="https://example.com/kotlin",
        description_full="Стек автотестов: Kotlin, Kaspresso, Allure.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_kotlin)
    assert is_blocked is True
    assert "Kotlin" in reason
    assert scorer.score_job(job_kotlin).match_score == 0

    # 4. Вакансия только на Go
    job_go = JobPosting(
        external_id="lang-go",
        source="Test",
        title="QA Automation Engineer (Golang)",
        company="GoTech",
        direct_url="https://example.com/go",
        description_full="Стек: Go, Testify, Docker, PostgreSQL.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_go)
    assert is_blocked is True
    assert "Go" in reason
    assert scorer.score_job(job_go).match_score == 0

    # 5. Вакансия только на Kotlin
    job_kotlin = JobPosting(
        external_id="lang-kotlin",
        source="Test",
        title="QA Automation Engineer (Kotlin)",
        company="KotlinTech",
        direct_url="https://example.com/kotlin",
        description_full="Опыт автоматизации на Kotlin.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_kotlin)
    assert is_blocked is True
    assert "Kotlin" in reason
    assert "без альтернативы на Python/JS/TS" in reason
    assert scorer.score_job(job_kotlin).match_score == 0

    # 6. C# / .NET + Playwright без Python/JS/TS тоже блокируется
    job_csharp_pw = JobPosting(
        external_id="lang-csharp-pw",
        source="Test",
        title="Sr QA Engineer | Manual & Automation Testing",
        company="AlliedTech",
        direct_url="https://example.com/csharp-pw",
        description_full="Hands-on experience with C# and .NET. UI automation using Playwright or Selenium.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_csharp_pw)
    assert is_blocked is True
    assert "C#" in reason
    assert scorer.score_job(job_csharp_pw).match_score == 0


def test_language_filter_allowed_with_python_choice(sample_profile):
    scorer = JobScorer(sample_profile)

    # Вакансия с выбором: Java или Python
    job_multi = JobPosting(
        external_id="lang-multi",
        source="Test",
        title="Senior QA Automation Engineer",
        company="FlexTech",
        direct_url="https://example.com/multi",
        description_full="Опыт написания автотестов на Python или Java. Опыт с Playwright, Pytest, Docker.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_multi)
    assert is_blocked is False
    scored = scorer.score_job(job_multi)
    assert scored.match_score > 0
    assert "Python" in scored.matched_skills

    # Вакансия с выбором: JavaScript или Python
    job_js_py = JobPosting(
        external_id="lang-js-py",
        source="Test",
        title="Senior QA Automation Engineer (Python / JS)",
        company="WebTech",
        direct_url="https://example.com/js-py",
        description_full="Опыт написания автотестов на JavaScript или Python. Playwright, Pytest.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_js_py)
    assert is_blocked is False
    scored = scorer.score_job(job_js_py)
    assert scored.match_score > 0
    assert "Python" in scored.matched_skills


def test_language_filter_no_language_specified_allowed(sample_profile):
    scorer = JobScorer(sample_profile)

    # Вакансия без указания языка программирования
    job_no_lang = JobPosting(
        external_id="lang-none",
        source="Test",
        title="QA Lead",
        company="GlobalTech",
        direct_url="https://example.com/none",
        description_full="Руководство командой тестирования, построение QA процессов, тест-стратегия, Jira, Confluence.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_no_lang)
    assert is_blocked is False
    scored = scorer.score_job(job_no_lang)
    assert scored.match_score > 0


def test_salary_unspecified_allowed(sample_profile):
    scorer = JobScorer(sample_profile)

    job = JobPosting(
        external_id="sal-none",
        source="Test",
        title="QA Engineer",
        company="SomeCorp",
        salary=SalaryInfo(raw="Не указана", from_amount=None, to_amount=None),
        direct_url="https://example.com/sal-none",
        description_full="Python Playwright API",
    )
    is_blocked, reason = scorer.is_blacklisted(job)
    assert is_blocked is False
    assert scorer.score_job(job).match_score > 0


def test_salary_below_150k_rub_blocked(sample_profile):
    scorer = JobScorer(sample_profile)

    # 1. 100 000 RUB (ниже 150к)
    job_low_rub = JobPosting(
        external_id="sal-low-rub",
        source="Test",
        title="QA Engineer",
        company="LowPay",
        salary=SalaryInfo(raw="100 000 руб", from_amount=100000, to_amount=100000, currency="RUB"),
        direct_url="https://example.com/low-rub",
        description_full="Python Playwright",
    )
    is_blocked, reason = scorer.is_blacklisted(job_low_rub)
    assert is_blocked is True
    assert "150 000 руб" in reason

    # 2. 1 000 USD (92 000 RUB < 150 000)
    job_low_usd = JobPosting(
        external_id="sal-low-usd",
        source="Test",
        title="QA Engineer",
        company="LowPayUSD",
        salary=SalaryInfo(raw="1 000 USD", from_amount=1000, to_amount=1000, currency="USD"),
        direct_url="https://example.com/low-usd",
        description_full="Python Playwright",
    )
    is_blocked, reason = scorer.is_blacklisted(job_low_usd)
    assert is_blocked is True
    assert "150 000 руб" in reason

    # 3. Диапазон 80k - 120k RUB (макс 120k < 150k)
    job_low_range = JobPosting(
        external_id="sal-low-range",
        source="Test",
        title="QA Engineer",
        company="LowRange",
        salary=SalaryInfo(raw="от 80 000 до 120 000 руб", from_amount=80000, to_amount=120000, currency="RUB"),
        direct_url="https://example.com/low-range",
        description_full="Python Playwright",
    )
    is_blocked, reason = scorer.is_blacklisted(job_low_range)
    assert is_blocked is True


def test_salary_above_150k_rub_allowed(sample_profile):
    scorer = JobScorer(sample_profile)

    # 1. 200 000 RUB
    job_high_rub = JobPosting(
        external_id="sal-high-rub",
        source="Test",
        title="Senior QA Engineer",
        company="HighPay",
        salary=SalaryInfo(raw="200 000 руб", from_amount=200000, to_amount=200000, currency="RUB"),
        direct_url="https://example.com/high-rub",
        description_full="Python Playwright",
    )
    is_blocked, reason = scorer.is_blacklisted(job_high_rub)
    assert is_blocked is False

    # 2. 2 500 USD (230 000 RUB >= 150 000)
    job_high_usd = JobPosting(
        external_id="sal-high-usd",
        source="Test",
        title="Senior QA Engineer",
        company="HighPayUSD",
        salary=SalaryInfo(raw="2 500 USD", from_amount=2500, to_amount=2500, currency="USD"),
        direct_url="https://example.com/high-usd",
        description_full="Python Playwright",
    )
    is_blocked, reason = scorer.is_blacklisted(job_high_usd)
    assert is_blocked is False

    # 3. Диапазон от 120 000 до 180 000 руб (макс 180к >= 150к)
    job_range = JobPosting(
        external_id="sal-range-ok",
        source="Test",
        title="Middle/Senior QA Engineer",
        company="GoodPay",
        salary=SalaryInfo(raw="от 120 000 до 180 000 руб", from_amount=120000, to_amount=180000, currency="RUB"),
        direct_url="https://example.com/range-ok",
        description_full="Python Playwright",
    )
    is_blocked, reason = scorer.is_blacklisted(job_range)
    assert is_blocked is False


def test_grade_junior_blocked(sample_profile):
    scorer = JobScorer(sample_profile)

    # 1. Junior в названии
    job_jun = JobPosting(
        external_id="grade-jun",
        source="Test",
        title="Junior QA Engineer",
        company="AnyTech",
        direct_url="https://example.com/jun",
        description_full="Python Playwright",
    )
    is_blocked, reason = scorer.is_blacklisted(job_jun)
    assert is_blocked is True
    assert "Junior" in reason

    # 2. Стажер / Internship / Стажировка / Traineeship в названии
    for title in (
        "Стажер / Ученик QA-инженер",
        "QA Automation Internship",
        "Стажировка QA-инженер (Python)",
        "QA Engineer Traineeship",
    ):
        job_trainee = JobPosting(
            external_id=f"grade-{abs(hash(title))}",
            source="Test",
            title=title,
            company="AnyTech",
            direct_url="https://example.com/trainee",
            description_full="Python Playwright",
        )
        is_blocked, reason = scorer.is_blacklisted(job_trainee)
        assert is_blocked is True, title
        assert "Junior" in reason, title

    # 3. Junior в описании
    job_desc_jun = JobPosting(
        external_id="grade-desc-jun",
        source="Test",
        title="QA Automation Engineer",
        company="AnyTech",
        direct_url="https://example.com/desc-jun",
        description_full="Уровень: Junior. Опыт от 6 месяцев. Python Playwright.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_desc_jun)
    assert is_blocked is True
    assert "Junior" in reason


def test_grade_middle_senior_unspecified_allowed(sample_profile):
    scorer = JobScorer(sample_profile)

    # 1. Без грейда
    job_plain = JobPosting(
        external_id="grade-plain",
        source="Test",
        title="QA Engineer",
        company="AnyTech",
        direct_url="https://example.com/plain",
        description_full="Python Playwright API",
    )
    assert scorer.is_blacklisted(job_plain)[0] is False

    # 2. Middle
    job_mid = JobPosting(
        external_id="grade-mid",
        source="Test",
        title="Middle QA Engineer",
        company="AnyTech",
        direct_url="https://example.com/mid",
        description_full="Python Playwright API",
    )
    assert scorer.is_blacklisted(job_mid)[0] is False

    # 3. Senior
    job_sen = JobPosting(
        external_id="grade-sen",
        source="Test",
        title="Senior QA Engineer",
        company="AnyTech",
        direct_url="https://example.com/sen",
        description_full="Python Playwright API",
    )
    assert scorer.is_blacklisted(job_sen)[0] is False


def test_manual_vs_automation_scoring(sample_profile):
    scorer = JobScorer(sample_profile)

    # Вакансия с automation
    job_auto = JobPosting(
        external_id="auto-1",
        source="Test",
        title="QA Automation Engineer",
        company="AutoTech",
        direct_url="https://example.com/auto",
        description_full="Python Playwright API. Написание автотестов, automation framework.",
    )
    scored_auto = scorer.score_job(job_auto)
    assert "Automation" in scored_auto.matched_skills

    # Вакансия с manual (не должна получать доп. баллов за слово manual)
    job_manual = JobPosting(
        external_id="manual-1",
        source="Test",
        title="QA Manual Engineer",
        company="ManualTech",
        direct_url="https://example.com/man",
        description_full="Manual testing, ручное тестирование, составление тест-кейсов, баг-репорты.",
    )
    scored_manual = scorer.score_job(job_manual)
    assert "manual" not in [s.lower() for s in scored_manual.matched_skills]
    assert scored_auto.match_score > scored_manual.match_score


def test_ai_ml_bonus_scoring(sample_profile):
    scorer = JobScorer(sample_profile)

    # Вакансия с упоминанием AI / LLM
    job_ai = JobPosting(
        external_id="ai-1",
        source="Test",
        title="QA Engineer",
        company="AITech",
        direct_url="https://example.com/ai",
        description_full="Python Playwright API. Наш продукт использует AI, LLM и генеративные нейросети.",
    )
    scored_ai = scorer.score_job(job_ai)
    assert "AI / ИИ" in scored_ai.matched_skills

    # Аналогичная вакансия без AI
    job_no_ai = JobPosting(
        external_id="ai-2",
        source="Test",
        title="QA Engineer",
        company="RegularTech",
        direct_url="https://example.com/no-ai",
        description_full="Python Playwright API.",
    )
    scored_no_ai = scorer.score_job(job_no_ai)
    assert "AI / ИИ" not in scored_no_ai.matched_skills
    assert scored_ai.match_score == scored_no_ai.match_score + 10 + 5  # +10 AI, +5 RU


def test_automation_bonus_no_double_counting(sample_profile):
    scorer = JobScorer(sample_profile)
    base_job = JobPosting(
        external_id="auto-base",
        source="Test",
        title="QA Engineer",
        company="RegularTech",
        location="Europe / Remote",
        direct_url="https://example.com/auto-base",
        description_full="Python Playwright API.",
    )
    auto_job = base_job.model_copy(
        update={
            "external_id": "auto-only",
            "description_full": "Python Playwright API. Test automation framework.",
        }
    )
    base_scored = scorer.score_job(base_job)
    auto_scored = scorer.score_job(auto_job)
    assert "Automation" in auto_scored.matched_skills
    assert auto_scored.match_score == base_scored.match_score + 10


def test_whitelist_company_bonus_and_tag(sample_profile):
    sample_profile.whitelist = WhitelistConfig(companies=["EPAM", "Flipper Devices"])
    scorer = JobScorer(sample_profile)

    base_job = JobPosting(
        external_id="wl-base",
        source="Test",
        title="QA Engineer",
        company="RegularTech",
        location="Europe / Remote",
        direct_url="https://example.com/wl-base",
        description_full="Python Playwright API.",
    )
    wl_job = base_job.model_copy(
        update={
            "external_id": "wl-epam",
            "company": "EPAM Systems",
        }
    )
    base_scored = scorer.score_job(base_job)
    wl_scored = scorer.score_job(wl_job)

    assert "Whitelist (priority company)" not in base_scored.matched_skills
    assert "Whitelist (priority company)" in wl_scored.matched_skills
    assert wl_scored.match_score == base_scored.match_score + 5


def test_crypto_igaming_bonus_scoring(sample_profile):
    scorer = JobScorer(sample_profile)

    base_job = JobPosting(
        external_id="base-1",
        source="Test",
        title="QA Engineer",
        company="RegularTech",
        location="Europe / Remote",
        direct_url="https://example.com/base",
        description_full="Python Playwright API.",
    )
    base_score = scorer.score_job(base_job).match_score

    # 1. Бонус +5 за domain из TARGET_BOARDS
    domain_job = JobPosting(
        external_id="dom-1",
        source="Greenhouse (bybit)",
        title="QA Engineer",
        company="Bybit",
        location="Europe / Remote",
        direct_url="https://example.com/bybit",
        description_full="Python Playwright API.",
        domain="crypto",
    )
    assert scorer.score_job(domain_job).match_score == base_score + 5

    # 2. Бонус +5 за ключевые слова (web3 / blockchain / sportsbook / igaming) без domain
    kw_job = JobPosting(
        external_id="kw-1",
        source="Test",
        title="QA Engineer (Web3 & iGaming)",
        company="SomeTech",
        location="Europe / Remote",
        direct_url="https://example.com/kw",
        description_full="Python Playwright API testing for sportsbook and smart contract platform.",
    )
    assert scorer.score_job(kw_job).match_score == base_score + 5


def test_office_and_hybrid_jobs_blocked_in_remote_only(sample_profile):
    scorer = JobScorer(sample_profile)

    # 1. Вакансия с уличным адресом и пустым описанием (кейс HH Ташкент, ул. Водил, 7)
    hh_office_job = JobPosting(
        external_id="139650805",
        source="HeadHunter",
        title="QA Engineer (Web) — Middle | Manual Testing",
        company="ОООPROJECTS (GK Consulting)",
        location="Ташкент, Мирабадский район, улица Водил, 7",
        is_remote=True,
        direct_url="https://hh.ru/vacancy/139650805",
        description_full="\n\n",
    )
    is_blocked, reason = scorer.is_blacklisted(hh_office_job)
    assert is_blocked is True
    assert scorer.score_job(hh_office_job).match_score == 0

    # 2. Вакансия с '(офис)' в названии
    hh_title_office = JobPosting(
        external_id="138698179",
        source="HeadHunter",
        title="QA engineer Тестировщик (офис)",
        company="Трансимпериал Запад",
        location="Минск",
        is_remote=True,
        direct_url="https://hh.ru/vacancy/138698179",
        description_full="Python Playwright",
    )
    assert scorer.is_blacklisted(hh_title_office)[0] is True

    # 3. Вакансия с is_remote=False и 'remote desktop' в описании
    non_remote_rdp = JobPosting(
        external_id="rdp-1",
        source="JSearch",
        title="Software QA Engineer",
        company="Keysight",
        location="SG",
        is_remote=False,
        direct_url="https://example.com/rdp",
        description_full="Experience with remote desktop technologies such as VNC, RDP. Python, API.",
    )
    assert scorer.is_blacklisted(non_remote_rdp)[0] is True


def test_freshness_filter_recent_passes(sample_profile):
    sample_profile.max_age_days = 14
    scorer = JobScorer(sample_profile)
    recent_dt = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()

    job = JobPosting(
        external_id="fresh-1",
        source="Test",
        title="Senior QA Automation Engineer",
        company="FreshTech",
        location="Europe / Remote",
        direct_url="https://example.com/fresh-1",
        description_full="Python Playwright Pytest API",
        published_at=recent_dt,
    )
    is_blocked, reason = scorer.is_blacklisted(job)
    assert is_blocked is False, reason
    assert scorer.score_job(job).match_score > 0


def test_freshness_filter_stale_blocked(sample_profile):
    sample_profile.max_age_days = 14
    scorer = JobScorer(sample_profile)
    stale_dt = datetime.now(timezone.utc) - timedelta(days=20)

    # ISO-8601 с суффиксом Z
    job_iso = JobPosting(
        external_id="stale-iso",
        source="Test",
        title="Senior QA Automation Engineer",
        company="OldTech",
        location="Europe / Remote",
        direct_url="https://example.com/stale-iso",
        description_full="Python Playwright Pytest API",
        published_at=stale_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    is_blocked, reason = scorer.is_blacklisted(job_iso)
    assert is_blocked is True
    assert "устарела" in reason.lower()
    assert scorer.score_job(job_iso).match_score == 0

    # Unix epoch в миллисекундах
    job_epoch_ms = job_iso.model_copy(
        update={
            "external_id": "stale-epoch",
            "published_at": str(int(stale_dt.timestamp() * 1000)),
        }
    )
    is_blocked_ms, reason_ms = scorer.is_blacklisted(job_epoch_ms)
    assert is_blocked_ms is True
    assert "устарела" in reason_ms.lower()


@pytest.mark.parametrize("published_at", [None, "", "   ", "not-a-valid-date", "2026-99-99"])
def test_freshness_filter_missing_or_unparseable_date_safe(sample_profile, published_at):
    sample_profile.max_age_days = 14
    scorer = JobScorer(sample_profile)

    job = JobPosting(
        external_id="fresh-edge",
        source="Test",
        title="Senior QA Automation Engineer",
        company="EdgeTech",
        location="Europe / Remote",
        direct_url="https://example.com/fresh-edge",
        description_full="Python Playwright Pytest API",
        published_at=published_at,
    )
    is_blocked, reason = scorer.is_blacklisted(job)
    assert is_blocked is False, reason
    assert scorer.score_job(job).match_score > 0


def test_freshness_filter_disabled_when_max_age_none(sample_profile):
    sample_profile.max_age_days = None
    scorer = JobScorer(sample_profile)
    very_old_dt = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()

    job = JobPosting(
        external_id="fresh-disabled",
        source="Test",
        title="Senior QA Automation Engineer",
        company="TimelessTech",
        location="Europe / Remote",
        direct_url="https://example.com/fresh-disabled",
        description_full="Python Playwright Pytest API",
        published_at=very_old_dt,
    )
    is_blocked, reason = scorer.is_blacklisted(job)
    assert is_blocked is False, reason
    assert scorer.score_job(job).match_score > 0


@pytest.mark.parametrize(
    "abroad_phrase",
    [
        "Возможна удаленная работа из-за границы.",
        "Работа из любой точки мира, гибкий график.",
        "Сотрудничество возможно за пределами РФ.",
        "Принимаем кандидатов вне РФ.",
        "Full remote, work from anywhere.",
        "Remote worldwide team.",
    ],
)
def test_russia_abroad_allowed_patterns_pass(sample_profile, abroad_phrase):
    scorer = JobScorer(sample_profile)
    job = JobPosting(
        external_id="ru-abroad-ok",
        source="HeadHunter",
        title="Senior QA Automation Engineer",
        company="GlobalRuTech",
        location="Москва",
        is_remote=True,
        direct_url="https://hh.ru/vacancy/999001",
        description_full=f"{abroad_phrase} Стек: Python, Playwright, Pytest, API.",
    )
    is_blocked, reason = scorer.is_blacklisted(job)
    assert is_blocked is False, reason
    assert scorer.score_job(job).match_score > 0


def test_russia_abroad_edge_cases(sample_profile):
    scorer = JobScorer(sample_profile)

    # 1. Москва без маркера работы из-за границы -> блокируется
    job_ru_plain = JobPosting(
        external_id="ru-plain",
        source="HeadHunter",
        title="Senior QA Automation Engineer",
        company="LocalRuTech",
        location="Москва",
        is_remote=True,
        direct_url="https://hh.ru/vacancy/999002",
        description_full="Удаленная работа. Стек: Python, Playwright, Pytest.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_ru_plain)
    assert is_blocked is True
    assert "Россия" in reason

    # 2. Есть маркер "из любой точки мира", но одновременно стоп-фраза "только на территории РФ" -> блокируется
    job_ru_conflict = JobPosting(
        external_id="ru-conflict",
        source="HeadHunter",
        title="Senior QA Automation Engineer",
        company="ConflictTech",
        location="Москва",
        is_remote=True,
        direct_url="https://hh.ru/vacancy/999003",
        description_full="Работа из любой точки мира, но оформление только на территории РФ. Python, Playwright.",
    )
    is_blocked_conflict, reason_conflict = scorer.is_blacklisted(job_ru_conflict)
    assert is_blocked_conflict is True
    assert "только на территории рф" in reason_conflict

    # 3. Маркер "work from anywhere" НЕ снимает блокировку для исключенного не-РФ региона (USA)
    job_us_anywhere = JobPosting(
        external_id="us-anywhere",
        source="Test",
        title="Senior QA Automation Engineer",
        company="USTech",
        location="USA",
        is_remote=True,
        direct_url="https://example.com/us-anywhere",
        description_full="Work from anywhere in the world. Python, Playwright, Pytest.",
    )
    is_blocked_us, reason_us = scorer.is_blacklisted(job_us_anywhere)
    assert is_blocked_us is True
    assert "USA" in reason_us


def test_salary_fx_conversion_usd_and_eur(sample_profile):
    # Дефолтные курсы SalaryConfig: USD=82.0, EUR=88.0, порог min_amount_rub=150000
    scorer = JobScorer(sample_profile)

    # 1. EUR ниже порога: 1500 EUR * 88 = 132 000 RUB < 150 000 -> блок
    job_eur_low = JobPosting(
        external_id="fx-eur-low",
        source="Test",
        title="QA Automation Engineer",
        company="EuroLow",
        salary=SalaryInfo(raw="1 500 EUR", from_amount=1500, to_amount=1500, currency="EUR"),
        direct_url="https://example.com/fx-eur-low",
        description_full="Python Playwright API",
    )
    is_blocked, reason = scorer.is_blacklisted(job_eur_low)
    assert is_blocked is True
    assert "150 000 руб" in reason

    # 2. EUR выше порога: 1800 EUR * 88 = 158 400 RUB >= 150 000 -> пропуск
    job_eur_ok = job_eur_low.model_copy(
        update={
            "external_id": "fx-eur-ok",
            "salary": SalaryInfo(raw="1 800 EUR", from_amount=1800, to_amount=1800, currency="EUR"),
        }
    )
    assert scorer.is_blacklisted(job_eur_ok)[0] is False

    # 3. USD граница: 1800 USD * 82 = 147 600 RUB < 150 000 -> блок; 1900 USD * 82 = 155 800 RUB -> пропуск
    job_usd_low = job_eur_low.model_copy(
        update={
            "external_id": "fx-usd-low",
            "salary": SalaryInfo(raw="1 800 USD", from_amount=1800, to_amount=1800, currency="USD"),
        }
    )
    assert scorer.is_blacklisted(job_usd_low)[0] is True

    job_usd_ok = job_eur_low.model_copy(
        update={
            "external_id": "fx-usd-ok",
            "salary": SalaryInfo(raw="1 900 USD", from_amount=1900, to_amount=1900, currency="USD"),
        }
    )
    assert scorer.is_blacklisted(job_usd_ok)[0] is False

    # 4. Символы валют (€, $, USDT) конвертируются по курсам EUR / USD
    job_euro_sign = job_eur_low.model_copy(
        update={
            "external_id": "fx-euro-sign",
            "salary": SalaryInfo(raw="€2 000", from_amount=2000, to_amount=2000, currency="€"),
        }
    )
    assert scorer.is_blacklisted(job_euro_sign)[0] is False

    job_usdt_low = job_eur_low.model_copy(
        update={
            "external_id": "fx-usdt-low",
            "salary": SalaryInfo(raw="1 500 USDT", from_amount=1500, to_amount=1500, currency="USDT"),
        }
    )
    assert scorer.is_blacklisted(job_usdt_low)[0] is True

    # 5. Годовые вилки (> 15000 в USD/EUR) делятся на 12 месяцев
    job_usd_annual_low = job_eur_low.model_copy(
        update={
            "external_id": "fx-usd-annual-low",
            "salary": SalaryInfo(raw="18 000 USD/yr", from_amount=18000, to_amount=18000, currency="USD"),
        }
    )
    # 18000 / 12 = 1500 USD/mo * 82 = 123 000 RUB < 150 000
    assert scorer.is_blacklisted(job_usd_annual_low)[0] is True

    job_eur_annual_ok = job_eur_low.model_copy(
        update={
            "external_id": "fx-eur-annual-ok",
            "salary": SalaryInfo(raw="36 000 EUR/yr", from_amount=36000, to_amount=36000, currency="EUR"),
        }
    )
    # 36000 / 12 = 3000 EUR/mo * 88 = 264 000 RUB >= 150 000
    assert scorer.is_blacklisted(job_eur_annual_ok)[0] is False


def test_salary_fx_custom_rates(sample_profile):
    sample_profile.salary = SalaryConfig(
        min_amount_rub=150000,
        rates_to_rub={"RUB": 1.0, "USD": 100.0, "EUR": 110.0},
    )
    scorer = JobScorer(sample_profile)

    # При курсе USD=100, 1600 USD = 160 000 RUB >= 150 000 -> пропуск
    job_usd = JobPosting(
        external_id="fx-custom-usd",
        source="Test",
        title="QA Automation Engineer",
        company="CustomFxTech",
        salary=SalaryInfo(raw="1 600 USD", from_amount=1600, to_amount=1600, currency="USD"),
        direct_url="https://example.com/fx-custom-usd",
        description_full="Python Playwright API",
    )
    assert scorer.is_blacklisted(job_usd)[0] is False

    # При курсе EUR=110, 1300 EUR = 143 000 RUB < 150 000 -> блок
    job_eur = job_usd.model_copy(
        update={
            "external_id": "fx-custom-eur",
            "salary": SalaryInfo(raw="1 300 EUR", from_amount=1300, to_amount=1300, currency="EUR"),
        }
    )
    assert scorer.is_blacklisted(job_eur)[0] is True


@pytest.mark.parametrize(
    "desc",
    [
        "ISTQB Foundation Level (CTFL). This one is required.- Nice to have: ISTQB Advanced Level.",
        "ISTQB certification is mandatory for this role.",
        "Must have ISTQB Foundation certificate.",
        "Required: ISTQB CTFL and Python.",
        "Обязательно наличие сертификата ISTQB Foundation Level.",
        "Сертификат ISTQB обязателен.",
    ],
)
def test_istqb_required_penalty_and_missing_skill(sample_profile, desc):
    scorer = JobScorer(sample_profile)
    base_job = JobPosting(
        external_id="istqb-base",
        source="Test",
        title="Senior QA Automation Engineer",
        company="TestCorp",
        location="Europe / Remote",
        direct_url="https://example.com/istqb-base",
        description_full="Python, Playwright, Pytest, API.",
    )
    req_job = base_job.model_copy(
        update={
            "external_id": "istqb-req",
            "description_full": f"Python, Playwright, Pytest, API. {desc}",
        }
    )
    base_scored = scorer.score_job(base_job)
    req_scored = scorer.score_job(req_job)

    assert scorer.is_blacklisted(req_job)[0] is False
    assert "ISTQB (required)" in req_scored.missing_skills
    ru_bonus = 5 if "RU" in req_scored.matched_skills else 0
    assert req_scored.match_score == max(0, base_scored.match_score + ru_bonus - 15)


@pytest.mark.parametrize(
    "desc",
    [
        "Nice to have: ISTQB Foundation Level.",
        "ISTQB certification is a plus.",
        "ISTQB is preferred, not required.",
        "Required: Python, Playwright. Nice to have: ISTQB.",
        "Сертификат ISTQB будет плюсом.",
        "ISTQB желателен, но не обязателен.",
    ],
)
def test_istqb_optional_no_penalty(sample_profile, desc):
    scorer = JobScorer(sample_profile)
    base_job = JobPosting(
        external_id="istqb-opt-base",
        source="Test",
        title="Senior QA Automation Engineer",
        company="TestCorp",
        location="Europe / Remote",
        direct_url="https://example.com/istqb-opt-base",
        description_full="Python, Playwright, Pytest, API.",
    )
    opt_job = base_job.model_copy(
        update={
            "external_id": "istqb-opt",
            "description_full": f"Python, Playwright, Pytest, API. {desc}",
        }
    )
    base_scored = scorer.score_job(base_job)
    opt_scored = scorer.score_job(opt_job)

    assert "ISTQB (required)" not in opt_scored.missing_skills
    ru_bonus = 5 if "RU" in opt_scored.matched_skills else 0
    assert opt_scored.match_score == base_scored.match_score + ru_bonus


def test_new_primary_weights_and_bonuses(sample_profile):
    scorer = JobScorer(sample_profile)
    base_job = JobPosting(
        external_id="w-base",
        source="Test",
        title="QA Engineer",
        company="RegularTech",
        location="Europe / Remote",
        direct_url="https://example.com/w-base",
        description_full="",
    )
    base_score = scorer.score_job(base_job).match_score

    assert scorer.score_job(base_job.model_copy(update={"description_full": "Python"})).match_score == base_score + 10
    assert scorer.score_job(base_job.model_copy(update={"description_full": "Playwright"})).match_score == base_score + 10
    assert scorer.score_job(base_job.model_copy(update={"description_full": "API"})).match_score == base_score + 5
    assert scorer.score_job(base_job.model_copy(update={"description_full": "REST endpoints"})).match_score == base_score + 5
    # Конкретные протоколы/контракты перенесены в secondary и не должны срабатывать как API
    proto_only = scorer.score_job(base_job.model_copy(update={"description_full": "Swagger OpenAPI GraphQL"}))
    assert "API" not in proto_only.matched_skills
    assert proto_only.match_score == base_score
    # Обычное английское слово 'rest' не должно давать бонус за API
    rest_noise = scorer.score_job(base_job.model_copy(update={"description_full": "work with the rest of the team"}))
    assert "API" not in rest_noise.matched_skills
    assert rest_noise.match_score == base_score
    assert scorer.score_job(base_job.model_copy(update={"description_full": "Backend"})).match_score == base_score + 5
    assert scorer.score_job(base_job.model_copy(update={"description_full": "бэкэнд"})).match_score == base_score + 5
    assert scorer.score_job(base_job.model_copy(update={"description_full": "Web app testing"})).match_score == base_score + 5
    assert scorer.score_job(base_job.model_copy(update={"description_full": "frontend UI testing"})).match_score == base_score + 5
    assert scorer.score_job(base_job.model_copy(update={"description_full": "Chrome DevTools"})).match_score == base_score + 5
    # Шум вроде webhook / webinar не считается за Web
    noise_scored = scorer.score_job(base_job.model_copy(update={"description_full": "webhook webinar"}))
    assert "Web" not in noise_scored.matched_skills
    assert noise_scored.match_score == base_score

    # Mobile в заголовке снова штрафуется на -10
    mobile_job = base_job.model_copy(update={"title": "Mobile QA Engineer"})
    assert scorer.score_job(mobile_job).match_score == max(0, base_score - 10)


def test_other_lang_and_selenium_penalties(sample_profile):
    scorer = JobScorer(sample_profile)
    base_job = JobPosting(
        external_id="pen-base",
        source="Test",
        title="QA Engineer",
        company="RegularTech",
        location="Europe / Remote",
        direct_url="https://example.com/pen-base",
        description_full="Python Playwright",
    )
    base_score = scorer.score_job(base_job).match_score

    for lang in ("TypeScript", "Java", "JavaScript", "C#"):
        job = base_job.model_copy(update={"description_full": f"Python Playwright {lang}"})
        assert scorer.score_job(job).match_score == base_score - 5, lang

    sel_job = base_job.model_copy(update={"description_full": "Python Playwright Selenium"})
    assert scorer.score_job(sel_job).match_score == base_score - 5

    both_job = base_job.model_copy(update={"description_full": "Python Playwright Selenium Java"})
    assert scorer.score_job(both_job).match_score == base_score - 10


def test_worldwide_anywhere_bonus(sample_profile):
    scorer = JobScorer(sample_profile)
    base_job = JobPosting(
        external_id="any-base",
        source="Test",
        title="QA Engineer",
        company="RegularTech",
        location="Europe / Remote",
        direct_url="https://example.com/any-base",
        description_full="Python Playwright",
    )
    any_job = base_job.model_copy(
        update={"description_full": "Python Playwright. Работа из любой точки мира."}
    )
    base_scored = scorer.score_job(base_job)
    any_scored = scorer.score_job(any_job)

    assert "Worldwide / из любой точки мира" in any_scored.matched_skills
    assert any_scored.match_score == base_scored.match_score + 10 + 5  # +10 Worldwide, +5 RU

    # Маркетинговое "worldwide" в описании не должно давать бонус
    for phrase in (
        "Over 10 million active users worldwide.",
        "Join our worldwide team to build great products.",
    ):
        marketing_job = base_job.model_copy(
            update={"description_full": f"Python Playwright. {phrase}"}
        )
        marketing_scored = scorer.score_job(marketing_job)
        assert "Worldwide / из любой точки мира" not in marketing_scored.matched_skills, phrase
        assert marketing_scored.match_score == base_scored.match_score, phrase

    # Явные remote/hiring-контексты "worldwide" в описании и "Worldwide" в локации должны давать бонус
    for phrase in (
        "Offer: Remote Worldwide.",
        "Worldwide remote role.",
        "We hire worldwide.",
        "Hiring worldwide across time zones.",
        "Our engineering org is distributed worldwide.",
    ):
        remote_ww_job = base_job.model_copy(
            update={"description_full": f"Python Playwright. {phrase}"}
        )
        assert "Worldwide / из любой точки мира" in scorer.score_job(remote_ww_job).matched_skills, phrase

    loc_ww_job = base_job.model_copy(update={"location": "Worldwide"})
    assert "Worldwide / из любой точки мира" in scorer.score_job(loc_ww_job).matched_skills


def test_secondary_group_weights():
    profile = SearchProfile(
        keywords=KeywordsConfig(mandatory_any=["QA"], role_modifiers=["engineer"]),
        skills=SkillsConfig(
            primary=["Python", "Playwright", "API"],
            secondary=[
                "Pytest", "Allure", "Postman", "FastAPI", "Swagger",
                "REST", "GraphQL", "SQL", "PostgreSQL", "MySQL", "MongoDB",
                "GitHub Actions", "GitLab", "CI/CD", "Docker", "RabbitMQ", "Agile",
            ],
        ),
    )
    scorer = JobScorer(profile)
    base_job = JobPosting(
        external_id="sec-base",
        source="Test",
        title="QA Engineer",
        company="RegularTech",
        location="Europe / Remote",
        direct_url="https://example.com/sec-base",
        description_full="",
    )
    base_score = scorer.score_job(base_job).match_score

    # Одиночные навыки
    assert scorer.score_job(base_job.model_copy(update={"description_full": "Agile Scrum"})).match_score == base_score + 2
    assert scorer.score_job(base_job.model_copy(update={"description_full": "Pytest"})).match_score == base_score + 3
    assert scorer.score_job(base_job.model_copy(update={"description_full": "Allure"})).match_score == base_score + 3
    assert scorer.score_job(base_job.model_copy(update={"description_full": "Docker"})).match_score == base_score + 2
    assert scorer.score_job(base_job.model_copy(update={"description_full": "RabbitMQ"})).match_score == base_score + 1

    # Группы (каждая начисляется 1 раз, даже при нескольких совпадениях внутри)
    assert scorer.score_job(base_job.model_copy(update={"description_full": "Postman FastAPI Swagger OpenAPI"})).match_score == base_score + 3
    assert scorer.score_job(base_job.model_copy(update={"description_full": "RESTful GraphQL"})).match_score == base_score + 3
    assert scorer.score_job(base_job.model_copy(update={"description_full": "SQL PostgreSQL MySQL MongoDB"})).match_score == base_score + 3
    assert scorer.score_job(base_job.model_copy(update={"description_full": "GitHub Actions GitLab CI/CD"})).match_score == base_score + 3

    # Все сразу без потолка (2 + 2 + 1 + 3*6 = 23)
    all_desc = "Agile Pytest Allure Docker RabbitMQ Postman RESTful SQL GitLab CI/CD"
    assert scorer.score_job(base_job.model_copy(update={"description_full": all_desc})).match_score == base_score + 23


def test_russian_bonus_and_high_english_penalty(sample_profile):
    scorer = JobScorer(sample_profile)
    base_job = JobPosting(
        external_id="lang-base",
        source="Test",
        title="QA Engineer",
        company="RegularTech",
        location="Europe / Remote",
        direct_url="https://example.com/lang-base",
        description_full="Python Playwright testing web services and API.",
    )
    base_score = scorer.score_job(base_job).match_score

    # Вакансия на русском -> +5
    ru_job = base_job.model_copy(
        update={
            "title": "QA Engineer / Тестировщик",
            "description_full": "Python Playwright. Автотесты для веб-сервисов и проверка API.",
        }
    )
    ru_scored = scorer.score_job(ru_job)
    assert "RU" in ru_scored.matched_skills
    assert ru_scored.match_score == base_score + 5 + 10  # +5 RU, +10 Automation ("автотесты")

    # Английская с единичным русским словом -> без +5
    mostly_en_job = base_job.model_copy(
        update={"description_full": "Python Playwright testing web services and API in Moscow (Москва)."}
    )
    mostly_en_scored = scorer.score_job(mostly_en_job)
    assert "RU" not in mostly_en_scored.matched_skills
    assert mostly_en_scored.match_score == base_score

    # Штраф -5 за fluent / native english / C1 / C2
    for phrase in (
        "Fluent English required",
        "Native English speaker",
        "English level: native",
        "English C1 or higher",
        "Level C2 English",
        "Свободный английский",
        "Носитель английского языка",
        "Английский С1+",
    ):
        if any(ord(c) >= 1040 for c in phrase):
            # Убираем влияние бонуса RU для чистой проверки штрафа на длинном EN-тексте
            pen_job = base_job.model_copy(
                update={
                    "description_full": (
                        "Python Playwright testing web services and API, writing checks, reviewing results, "
                        f"and collaborating with the product team daily. {phrase}"
                    )
                }
            )
        else:
            pen_job = base_job.model_copy(
                update={"description_full": f"Python Playwright testing web services and API. {phrase}"}
            )
        assert scorer.score_job(pen_job).match_score == base_score - 5, phrase

    # Fluent API не должен штрафоваться
    fluent_api_job = base_job.model_copy(
        update={"description_full": "Python Playwright testing web services and fluent API builder."}
    )
    assert scorer.score_job(fluent_api_job).match_score == base_score


def test_non_en_ru_description_language_filter():
    scorer = JobScorer(SearchProfile(
        keywords=KeywordsConfig(mandatory_any=["QA"]),
        work_format=WorkFormatConfig(remote_only=True, languages=["ru", "en"]),
    ))

    # Немецкое описание с английским заголовком -> блокируется
    de_job = JobPosting(
        external_id="lang-de-1",
        source="Arbeitnow",
        title="Senior QA Automation Engineer (m/w/d)",
        company="Test GmbH",
        location="Remote",
        is_remote=True,
        direct_url="https://example.com/de",
        description_full=(
            "Wir suchen einen erfahrenen Software Test Engineer für unser Team. "
            "Du übersetzt fachliche Anforderungen in durchdachte Testfälle und arbeitest mit Python und Playwright."
        ),
    )
    res_de = scorer.check_filter(de_job)
    assert res_de.blocked is True
    assert res_de.code == "language_text"
    assert "DE" in res_de.reason

    # Нидерландское описание -> блокируется
    nl_job = de_job.model_copy(update={
        "external_id": "lang-nl-1",
        "description_full": (
            "Wij zoeken een ervaren engineer voor ons team. Je werkt aan digitale transformaties "
            "en bent verantwoordelijk voor het opzetten van geautomatiseerde tests voor onze applicaties."
        ),
    })
    res_nl = scorer.check_filter(nl_job)
    assert res_nl.blocked is True
    assert res_nl.code == "language_text"
    assert "NL" in res_nl.reason

    # Английское описание -> проходит
    en_job = de_job.model_copy(update={
        "external_id": "lang-en-1",
        "description_full": (
            "We are looking for an experienced QA Automation Engineer to join our team. "
            "You will work with Python and Playwright to build reliable automated tests for web applications."
        ),
    })
    assert scorer.check_filter(en_job).blocked is False

    # Русское описание -> проходит
    ru_job = de_job.model_copy(update={
        "external_id": "lang-ru-1",
        "description_full": (
            "Мы ищем опытного инженера по автоматизации тестирования в нашу команду. "
            "Вам предстоит писать автотесты на Python и Playwright для веб-приложений и API."
        ),
    })
    assert scorer.check_filter(ru_job).blocked is False

    # Иврит (>= 20 символов и >= 15 слов) -> блокируется
    he_job = de_job.model_copy(update={
        "external_id": "lang-he-1",
        "description_full": (
            "אנחנו מחפשים מהנדס בדיקות אוטומציה מנוסה להצטרף לצוות שלנו ולבנות "
            "בדיקות אמינות ומתקדמות עבור המערכות והשירותים שלנו בענן."
        ),
    })
    res_he = scorer.check_filter(he_job)
    assert res_he.blocked is True
    assert res_he.code == "language_text"
    assert "HE" in res_he.reason

    # Иврит с >= 20 символами, но < 15 слов -> не отсеивается (guard len(words) < 15)
    he_short_words_job = de_job.model_copy(update={
        "external_id": "lang-he-short-words",
        "description_full": "מהנדסבדיקותאוטומציהמנוסהלצוותפיתוח https://example.com/very/long/url/to/pass/length/check",
    })
    assert scorer.check_filter(he_short_words_job).blocked is False

    # Короткое описание (< 80 символов) не отсеивается
    short_job = de_job.model_copy(update={
        "external_id": "lang-short-1",
        "description_full": "Wir suchen einen QA Engineer (remote möglich).",
    })
    assert scorer.check_filter(short_job).blocked is False






