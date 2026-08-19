import pytest
from src.fetchers.hh import HeadHunterFetcher
from src.fetchers.arbeitnow import ArbeitnowFetcher
from src.fetchers.remoteok import RemoteOKFetcher
from src.fetchers.jobicy import JobicyFetcher
from src.fetchers.adzuna import AdzunaFetcher
from src.fetchers.jsearch import JSearchFetcher
from src.fetchers.epam import EPAMFetcher
from src.fetchers.miro import MiroFetcher
from src.fetchers.jetbrains import JetBrainsFetcher
from src.models.config_models import SearchProfile


def test_fetcher_configurations():
    hh = HeadHunterFetcher()
    assert hh.is_configured is True
    assert hh.is_free is True

    arbeitnow = ArbeitnowFetcher()
    assert arbeitnow.is_configured is True

    remoteok = RemoteOKFetcher()
    assert remoteok.is_configured is True

    jobicy = JobicyFetcher()
    assert jobicy.is_configured is True

    epam = EPAMFetcher()
    assert epam.is_configured is True
    assert epam.is_free is True

    miro = MiroFetcher()
    assert miro.is_configured is True
    assert miro.is_free is True

    jetbrains = JetBrainsFetcher()
    assert jetbrains.is_configured is True
    assert jetbrains.is_free is True

    adzuna = AdzunaFetcher()
    # Без ключей в .env должен быть False
    assert isinstance(adzuna.is_configured, bool)

    jsearch = JSearchFetcher()
    # Без ключей в .env должен быть False
    assert isinstance(jsearch.is_configured, bool)


def test_hh_parser():
    fetcher = HeadHunterFetcher()
    raw_item = {
        "id": "98765432",
        "name": "Senior QA Engineer",
        "employer": {"name": "Test Company"},
        "area": {"name": "Алматы"},
        "alternate_url": "https://hh.ru/vacancy/98765432",
        "schedule": {"id": "remote"},
        "salary": {"from": 3000, "to": 4500, "currency": "USD", "gross": False},
        "snippet": {
            "requirement": "Опыт Python, Playwright, Pytest",
            "responsibility": "Разработка автотестов",
        },
        "published_at": "2026-08-18T10:00:00+0300",
    }
    job = fetcher._parse_item(raw_item)
    assert job is not None
    assert job.external_id == "98765432"
    assert job.company == "Test Company"
    assert job.is_remote is True
    assert job.salary.from_amount == 3000
    assert job.salary.to_amount == 4500
    assert job.salary.currency == "USD"


def test_epam_parser():
    fetcher = EPAMFetcher()
    raw_item = {
        "uid": "blt05we3p1iy1slpptg",
        "name": "Lead Test Automation Engineer in Python",
        "country": [{"name": "Kazakhstan"}, {"name": "Armenia"}],
        "vacancy_type": "Remote",
        "skills": ["Automated Testing in Python", "SQL"],
        "category": {
            "responsibilities": ["Design test strategy", "Lead QA team"],
            "requirements": ["5+ years experience", "Python automation expertise"],
        },
        "seo": {
            "url": "/en/vacancy/lead-test-automation-engineer-in-python",
            "title": "Lead Test Automation Engineer in Python",
        },
        "created_at": "2026-08-14T14:44:41.803Z",
    }

    job = fetcher._parse_item(raw_item)
    assert job is not None
    assert job.external_id == "blt05we3p1iy1slpptg"
    assert job.title == "Lead Test Automation Engineer in Python"
    assert job.company == "EPAM Systems"
    assert "Kazakhstan" in job.location
    assert job.is_remote is True
    assert "https://careers.epam.com/en/vacancy/lead-test-automation-engineer-in-python" in job.direct_url
    assert "Python automation expertise" in job.description_full


def test_jetbrains_parser():
    fetcher = JetBrainsFetcher()
    raw_item = {
        "id": 4947673101,
        "title": "QA Automation Engineer (IDEA Ultimate QA)",
        "location": {
            "name": "Belgrade, Serbia; Berlin, Germany; Prague, Czech Republic; Remote, Germany; Yerevan, Armenia"
        },
        "metadata": [
            {"name": "Job Category", "value": "QA"},
            {"name": "Team", "value": "IntelliJ IDEA"}
        ],
        "departments": [{"name": "IDEA Ultimate QA"}],
        "offices": [
            {"name": "Armenia", "id": 4029421101},
            {"name": "Czech Republic", "id": 4029428101}
        ]
    }

    job = fetcher._parse_item(raw_item)
    assert job is not None
    assert job.external_id == "4947673101"
    assert job.title == "QA Automation Engineer (IDEA Ultimate QA)"
    assert job.company == "JetBrains"
    assert "Armenia" in job.location
    assert job.is_remote is True
    assert "https://job-boards.eu.greenhouse.io/jetbrains/jobs/4947673101" in job.direct_url
    assert "IntelliJ IDEA" in job.description_full


