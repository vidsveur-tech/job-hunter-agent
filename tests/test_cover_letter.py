from src.models.job import JobPosting
from src.services.cover_letter import CoverLetterService


def _make_job(
    *,
    title: str,
    company: str = "TestCorp",
    description_full: str = "",
    description_summary: list[str] | None = None,
    matched_skills: list[str] | None = None,
    direct_url: str = "https://example.com/jobs/42",
) -> JobPosting:
    return JobPosting(
        external_id="42",
        source="HeadHunter",
        title=title,
        company=company,
        location="Remote",
        direct_url=direct_url,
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


def test_generate_cover_letter_russian() -> None:
    service = CoverLetterService()
    ru_job = _make_job(
        title="QA Automation Engineer (Python)",
        company="Яндекс",
        description_full=(
            "Требуется инженер по автоматизации тестирования веб-сервисов и REST API. "
            "Необходим опыт с Python, Pytest, Playwright, GitLab CI и Docker."
        ),
        matched_skills=["Python", "Playwright", "Pytest", "REST API", "Docker", "GitLab CI", "SQL"],
        direct_url="https://hh.ru/vacancy/999",
    )

    letter = service.generate_cover_letter(ru_job)
    assert "Здравствуйте!" in letter
    assert "**QA Automation Engineer (Python)**" in letter
    assert "**Яндекс**" in letter
    assert "Python, Playwright, Pytest, REST API, Docker, GitLab CI" in letter
    assert "SQL" not in letter.split("Автоматизация:")[1].splitlines()[0]
    assert "https://hh.ru/vacancy/999" in letter


def test_generate_cover_letter_english_and_default_skills_fallback() -> None:
    service = CoverLetterService()
    en_job = _make_job(
        title="Staff SDET",
        company="AcmeCloud",
        description_full="We are looking for a Staff SDET to scale our Playwright and Python test infrastructure.",
        matched_skills=[],
        direct_url="https://acmecloud.com/careers/sdet",
    )

    letter = service.generate_cover_letter(en_job)
    assert "Dear Hiring Team at AcmeCloud," in letter
    assert "**Staff SDET**" in letter
    assert "Python, Playwright, Pytest, API testing, CI/CD" in letter
    assert "https://acmecloud.com/careers/sdet" in letter


def test_generate_ai_prompt_ru_and_en_with_truncation_and_fallbacks() -> None:
    long_resume = "R" * 1500
    service = CoverLetterService(user_resume_text=long_resume)

    ru_job = _make_job(
        title="Автоматизатор тестирования",
        company="ФинтехБанк",
        description_full="Д" * 1000,
        matched_skills=["Python", "Pytest"],
    )
    ru_prompt = service.generate_ai_prompt(ru_job)
    assert "на русском языке" in ru_prompt
    assert "ФинтехБанк" in ru_prompt
    assert "Д" * 800 in ru_prompt
    assert "Д" * 801 not in ru_prompt
    assert "R" * 1200 in ru_prompt
    assert "R" * 1201 not in ru_prompt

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
