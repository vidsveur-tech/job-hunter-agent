from src.models.job import JobPosting
from src.services.cover_letter import PORTFOLIO_URL, CoverLetterService


def _make_job(
    *,
    title: str,
    company: str = "TestCorp",
    description_full: str = "",
    description_summary: list[str] | None = None,
    matched_skills: list[str] | None = None,
    direct_url: str = "https://example.com/jobs/42",
    official_url: str | None = None,
) -> JobPosting:
    return JobPosting(
        external_id="42",
        source="HeadHunter",
        title=title,
        company=company,
        location="Remote",
        direct_url=direct_url,
        official_url=official_url,
        matched_skills=matched_skills if matched_skills is not None else ["Python", "Playwright", "Pytest"],
        description_summary=description_summary or [],
        description_full=description_full,
    )


def test_detect_language_russian_and_english() -> None:
    service = CoverLetterService()

    ru_job = _make_job(
        title="Старший инженер по автоматизации тестирования",
        description_full=(
            "Мы ищем опытного специалиста по автоматизации тестирования на Python и Playwright "
            "для развития инфраструктуры качества и CI/CD пайплайнов."
        ),
    )
    en_job = _make_job(
        title="Senior QA Automation Engineer",
        description_full="Build resilient E2E and API test automation frameworks in Python and Playwright.",
    )
    short_ru_title_en_desc = _make_job(
        title="QA инженер",
        description_full="Full English job description with Python, Pytest, Docker and CI/CD requirements.",
    )

    assert service.detect_language(ru_job) == "ru"
    assert service.detect_language(en_job) == "en"
    assert service.detect_language(short_ru_title_en_desc) == "en"


def test_select_resume_variant_priority() -> None:
    service = CoverLetterService()

    # Mobile + Automation -> priority to mobile
    mobile_job = _make_job(
        title="QA Automation Engineer",
        description_full="Testing iOS and Android apps with Playwright and Appium automation.",
    )
    assert service.select_resume_variant(mobile_job) == "mobile"

    # Mandatory automation -> aqa
    aqa_job = _make_job(
        title="Senior QA Engineer",
        description_full="Responsibilities: build test automation with Python and Pytest.",
    )
    assert service.select_resume_variant(aqa_job) == "aqa"

    # Automation only in nice-to-have -> web_back
    manual_job = _make_job(
        title="QA Engineer",
        description_full=(
            "Manual testing of web applications and REST APIs. "
            "Nice to have: experience with Playwright or test automation."
        ),
    )
    assert service.select_resume_variant(manual_job) == "web_back"


def test_detect_experience_label() -> None:
    service = CoverLetterService()

    assert service.detect_experience_label(
        _make_job(title="QA", description_full="We require 2+ years of QA experience.")
    ) == "4+"
    assert service.detect_experience_label(
        _make_job(title="QA", description_full="Experience: 3-4 years in software testing.")
    ) == "4+"
    assert service.detect_experience_label(
        _make_job(title="QA", description_full="Experience: 3-5 years in software testing.")
    ) == "6+"
    assert service.detect_experience_label(
        _make_job(title="QA", description_full="Minimum 5+ years of QA experience.")
    ) == "6+"
    assert service.detect_experience_label(
        _make_job(title="QA", description_full="No years mentioned here.")
    ) == "6+"


def test_generate_cover_letter_russian_and_english_rules() -> None:
    service = CoverLetterService()
    ru_job = _make_job(
        title="QA Automation Engineer (Python)",
        company="Яндекс",
        description_full=(
            "Требуется инженер по автоматизации тестирования веб-сервисов и REST API. "
            "Опыт работы от 3 лет. Необходим Python, Pytest, Playwright, GitLab CI и Docker."
        ),
        matched_skills=["Python", "Playwright", "Pytest", "REST API", "Docker", "GitLab CI", "SQL"],
    )

    ru_letter = service.generate_cover_letter(ru_job)
    assert ru_letter.startswith("Здравствуйте, команда Яндекс!")
    assert "в Яндекс." not in ru_letter
    assert "Светлана Видулина" in ru_letter
    assert PORTFOLIO_URL in ru_letter
    assert "Буду рада обсудить" in ru_letter
    assert "Буду рад " not in ru_letter
    assert "давайте поговорим" not in ru_letter.lower()
    assert "4+ года" in ru_letter
    assert "AI в автоматизации" in ru_letter

    en_job = _make_job(
        title="Staff SDET",
        company="AcmeCloud",
        description_full="We are looking for a Staff SDET with 5+ years of experience to scale Playwright.",
        matched_skills=[],
    )
    en_letter = service.generate_cover_letter(en_job)
    assert en_letter.startswith("Dear AcmeCloud Hiring Team,")
    assert "at AcmeCloud." not in en_letter
    assert "Best regards,\nSvetlana Vidulina" in en_letter
    assert PORTFOLIO_URL in en_letter
    assert "I would be glad to discuss" in en_letter
    assert "express my strong interest" not in en_letter.lower()
    assert "6+ years" in en_letter
    assert "AI in QA automation" in en_letter


def test_generate_ai_prompt_full_context_guidelines_and_official_url() -> None:
    long_resume = "R" * 1500
    long_desc = "Д" * 1000
    service = CoverLetterService(user_resume_text=long_resume)

    ru_job = _make_job(
        title="Автоматизатор тестирования",
        company="ФинтехБанк",
        description_full=long_desc,
        matched_skills=["Python", "Pytest"],
        direct_url="https://aggregator.example/job/1",
        official_url="https://fintechbank.example/careers/1",
    )
    ru_prompt = service.generate_ai_prompt(
        ru_job,
        guidelines="LIMIT: 1200 chars",
        resume_label="cv/current/ru/Svetlana_Vidulina_AQA_RU.html",
    )
    assert "на русском языке" in ru_prompt
    assert "ФинтехБанк" in ru_prompt
    assert long_desc in ru_prompt
    assert long_resume in ru_prompt
    assert "LIMIT: 1200 chars" in ru_prompt
    assert "https://fintechbank.example/careers/1" in ru_prompt
    assert "aggregator.example" not in ru_prompt
    assert "cv/current/ru/Svetlana_Vidulina_AQA_RU.html" in ru_prompt

    default_service = CoverLetterService()
    en_job = _make_job(
        title="QA Lead",
        company="GlobalCorp",
        description_full="",
        description_summary=["Own QA strategy", "Lead automation team"],
        matched_skills=["Playwright"],
    )
    en_prompt = default_service.generate_ai_prompt(en_job)
    assert "на английском языке" in en_prompt
    assert "Own QA strategy Lead automation team" in en_prompt
    assert "Senior QA Automation Engineer (Python, Playwright, Pytest, API, CI/CD, SQL, Docker)" in en_prompt
