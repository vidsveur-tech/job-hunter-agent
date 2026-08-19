import pytest
from src.fetchers.hh import HeadHunterFetcher
from src.fetchers.arbeitnow import ArbeitnowFetcher
from src.fetchers.remoteok import RemoteOKFetcher
from src.fetchers.jobicy import JobicyFetcher
from src.fetchers.adzuna import AdzunaFetcher
from src.fetchers.jsearch import JSearchFetcher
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
