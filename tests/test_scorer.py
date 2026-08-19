import pytest
from src.models.config_models import SearchProfile, KeywordsConfig, SkillsConfig, BlacklistConfig, WorkFormatConfig, TimezonesConfig
from src.models.job import JobPosting, SalaryInfo
from src.services.scorer import JobScorer


@pytest.fixture
def sample_profile():
    return SearchProfile(
        keywords=KeywordsConfig(
            mandatory_any=["QA", "AQA", "Тестировщик"],
            role_modifiers=["automation", "engineer", "lead", "автоматизатор"],
        ),
        work_format=WorkFormatConfig(remote_only=True),
        target_regions=["Kazakhstan", "Singapore", "Australia", "Europe", "Worldwide Remote"],
        excluded_regions=["USA", "US", "United States", "Canada", "LATAM", "Brazil", "Mexico"],
        timezones=TimezonesConfig(min_utc=0, max_utc=12, ideal_min_utc=5, ideal_max_utc=12, strict_filter=True),
        skills=SkillsConfig(
            primary=["Python", "Playwright", "Pytest", "Selenium", "API", "SQL"],
            secondary=["Docker", "Kubernetes", "Allure", "k6", "Jira"],
        ),
        blacklist=BlacklistConfig(
            companies=["ScamCorp", "BadAgency"],
            stop_words_in_title=["1C", "Manual only", "Intern"],
            stop_words_in_description=["работа в офисе"],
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


def test_scorer_stop_words_wildcard(sample_profile):
    sample_profile.blacklist.stop_words_in_title.append("беттинг*")
    sample_profile.blacklist.stop_words_in_description.append("betting*")
    scorer = JobScorer(sample_profile)

    # 1. Вакансия со склонением в названии: "беттинговый"
    job_title = JobPosting(
        external_id="bet-1",
        source="Test",
        title="QA Automation Engineer (беттинговый проект)",
        company="BetTech",
        direct_url="https://example.com/bet1",
        description_full="Python Playwright",
    )
    is_blocked, reason = scorer.is_blacklisted(job_title)
    assert is_blocked is True
    assert "беттинг*" in reason

    # 2. Вакансия со словом в описании: "bettings"
    job_desc = JobPosting(
        external_id="bet-2",
        source="Test",
        title="QA Automation Engineer",
        company="GoodTech",
        direct_url="https://example.com/bet2",
        description_full="We develop high-load betting platforms with Python.",
    )
    is_blocked, reason = scorer.is_blacklisted(job_desc)
    assert is_blocked is True
    assert "betting*" in reason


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
    assert scored_kz.match_score >= 70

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
    assert scored.match_score >= 80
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
    assert scored_full.match_score >= 85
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

    # 2. Стажер в названии
    job_trainee = JobPosting(
        external_id="grade-trainee",
        source="Test",
        title="Стажер / Ученик QA-инженер",
        company="AnyTech",
        direct_url="https://example.com/trainee",
        description_full="Python Playwright",
    )
    is_blocked, reason = scorer.is_blacklisted(job_trainee)
    assert is_blocked is True
    assert "Junior" in reason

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
    assert scored_ai.match_score > scored_no_ai.match_score


