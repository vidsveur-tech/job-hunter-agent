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


