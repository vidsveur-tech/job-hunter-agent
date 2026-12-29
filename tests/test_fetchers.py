from src.fetchers.ashby import AshbyFetcher
from src.fetchers.epam import EPAMFetcher
from src.fetchers.greenhouse import GreenhouseFetcher
from src.fetchers.hh import HeadHunterFetcher
from src.fetchers.jetbrains import JetBrainsFetcher
from src.fetchers.lever import LeverFetcher
from src.fetchers.miro import MiroFetcher
from src.fetchers.recruitee import RecruiteeFetcher
from src.fetchers.teamtailor import TeamtailorFetcher
from src.fetchers.workable import WorkableFetcher
from src.models.config_models import ATSBoardConfig, SearchProfile


def test_fetcher_configurations():
    hh = HeadHunterFetcher()
    assert hh.is_configured is True
    assert hh.is_free is True

    epam = EPAMFetcher()
    assert epam.is_configured is True
    assert epam.is_free is True

    miro = MiroFetcher()
    assert miro.is_configured is True
    assert miro.is_free is True

    jetbrains = JetBrainsFetcher()
    assert jetbrains.is_configured is True
    assert jetbrains.is_free is True

    lever = LeverFetcher()
    assert lever.is_configured is True
    assert lever.is_free is True

    greenhouse = GreenhouseFetcher()
    assert greenhouse.is_configured is True
    assert greenhouse.is_free is True

    ashby = AshbyFetcher()
    assert ashby.is_configured is True
    assert ashby.is_free is True

    teamtailor = TeamtailorFetcher()
    assert teamtailor.is_configured is True
    assert teamtailor.is_free is True

    workable = WorkableFetcher()
    assert workable.is_configured is True
    assert workable.is_free is True

    recruitee = RecruiteeFetcher()
    assert recruitee.is_configured is True
    assert recruitee.is_free is True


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
    assert job.description_full is not None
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
    assert job.description_full is not None
    assert "IntelliJ IDEA" in job.description_full


def test_lever_parser():
    fetcher = LeverFetcher()
    profile = SearchProfile()
    raw_item = {
        "id": "lever-12345",
        "text": "Senior QA Automation Engineer",
        "hostedUrl": "https://jobs.lever.co/examplecorp/lever-12345",
        "applyUrl": "https://jobs.lever.co/examplecorp/lever-12345/apply",
        "categories": {
            "location": "Remote",
            "department": "Engineering",
            "team": "Quality Assurance",
        },
        "workplaceType": "remote",
        "descriptionPlain": "We are seeking a Senior QA Automation Engineer with Python & Playwright experience.",
        "createdAt": 1700000000000,
    }

    job = fetcher._parse_item(raw_item, "examplecorp", profile)
    assert job is not None
    assert job.external_id == "lever-12345"
    assert job.title == "Senior QA Automation Engineer"
    assert job.company == "Examplecorp"
    assert job.direct_url == "https://jobs.lever.co/examplecorp/lever-12345/apply"
    assert job.is_remote is True
    assert job.description_full is not None
    assert "Playwright" in job.description_full
    assert fetcher._extract_slug(ATSBoardConfig(slug="spotify")) == "spotify"
    assert fetcher._extract_slug({"slug": "acme"}) == "acme"
    assert fetcher._extract_slug(" plain ") == "plain"


def test_miro_parser():
    fetcher = MiroFetcher()
    profile = SearchProfile()
    raw_item = {
        "id": 8690732002,
        "title": "Senior QA Automation Engineer",
        "absolute_url": "https://job-boards.greenhouse.io/realtimeboardglobal/jobs/8690732002",
        "location": {"name": "Remote, EMEA"},
        "content": "<p>Build automated end-to-end tests with Playwright.</p>",
        "updated_at": "2026-12-01T10:00:00Z",
    }

    job = fetcher._parse_item(raw_item, profile)
    assert job is not None
    assert job.external_id == "8690732002"
    assert job.company == "Miro"
    assert job.is_remote is True
    assert job.description_full is not None
    assert "Playwright" in job.description_full

    onsite_item = dict(raw_item, location={"name": "Amsterdam"})
    assert fetcher._parse_item(onsite_item, profile) is None


def test_greenhouse_parser():
    fetcher = GreenhouseFetcher()
    profile = SearchProfile()
    raw_item = {
        "id": 998877,
        "title": "Lead QA Engineer",
        "absolute_url": "https://boards.greenhouse.io/bybit/jobs/998877",
        "location": {"name": "Remote, EMEA"},
        "content": "<p>Looking for a Lead QA Engineer with Python and API testing skills.</p>",
        "updated_at": "2026-10-20T12:00:00Z",
    }

    note = "Прямой контакт HR: Daniella Kim"
    job = fetcher._parse_item(raw_item, "bybit", profile, notes=note)
    assert job is not None
    assert job.external_id == "998877"
    assert job.title == "Lead QA Engineer"
    assert job.company == "Bybit"
    assert job.domain == "crypto"
    assert job.direct_url == "https://boards.greenhouse.io/bybit/jobs/998877"
    assert job.is_remote is True
    assert job.description_full is not None
    assert "API testing skills" in job.description_full
    assert job.custom_notes == note


def test_ashby_parser():
    fetcher = AshbyFetcher()
    profile = SearchProfile()
    raw_item = {
        "id": "ashby-abc-123",
        "title": "Software Test Engineer (Automation)",
        "jobUrl": "https://jobs.ashbyhq.com/polymarket/ashby-abc-123",
        "location": "Global Remote",
        "isRemote": True,
        "isListed": True,
        "compensation": {
            "compensationTierSummary": "$150K – $200K",
            "summaryComponents": [
                {
                    "compensationType": "Salary",
                    "interval": "1 YEAR",
                    "currencyCode": "USD",
                    "minValue": 150000,
                    "maxValue": 200000,
                }
            ],
        },
        "descriptionPlain": "Join our test automation team building modern web apps.",
        "publishedAt": "2026-10-18T08:00:00Z",
    }

    job = fetcher._parse_item(raw_item, "polymarket", profile)
    assert job is not None
    assert job.external_id == "ashby-abc-123"
    assert job.title == "Software Test Engineer (Automation)"
    assert job.company == "Polymarket"
    assert job.domain == "crypto"
    assert job.direct_url == "https://jobs.ashbyhq.com/polymarket/ashby-abc-123"
    assert job.is_remote is True
    assert job.salary.from_amount == 150000
    assert job.salary.to_amount == 200000
    assert job.salary.currency == "USD"
    assert job.description_full is not None
    assert "automation team" in job.description_full

    # Проверка фильтрации скрытых вакансий (isListed == False)
    unlisted_item = dict(raw_item, isListed=False)
    assert fetcher._parse_item(unlisted_item, "polymarket", profile) is None


def test_teamtailor_parser():
    fetcher = TeamtailorFetcher()
    profile = SearchProfile()
    sample_rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:tt="https://teamtailor.com/locations">
      <channel>
        <title>Mira</title>
        <item>
          <title>Senior QA Automation Engineer</title>
          <description><![CDATA[<p>We need Python and Playwright automation expertise.</p>]]></description>
          <pubDate>Thu, 17 Dec 2026 21:46:52 +0100</pubDate>
          <link>https://miracare.na.teamtailor.com/jobs/12345-senior-qa-automation-engineer</link>
          <remoteStatus>fully</remoteStatus>
          <guid>tt-guid-123</guid>
          <tt:locations>
            <tt:location>
              <tt:city>Warsaw</tt:city>
              <tt:country>Poland</tt:country>
            </tt:location>
          </tt:locations>
          <tt:department>Engineering</tt:department>
        </item>
        <item>
          <title>Marketing Manager</title>
          <description><![CDATA[<p>Non-QA role.</p>]]></description>
          <link>https://miracare.na.teamtailor.com/jobs/99999-marketing</link>
          <remoteStatus>fully</remoteStatus>
          <guid>tt-guid-999</guid>
        </item>
      </channel>
    </rss>
    """

    note = "Прямой контакт рекрутера: Mariia Sergeeva"
    jobs = fetcher.parse_rss(
        sample_rss,
        "miracare.na.teamtailor.com",
        profile,
        company_override="Mira",
        notes=note,
    )
    assert len(jobs) == 1
    job = jobs[0]
    assert job.external_id == "tt-guid-123"
    assert job.title == "Senior QA Automation Engineer"
    assert job.company == "Mira"
    assert job.is_remote is True
    assert "Warsaw, Poland" in job.location
    assert job.direct_url == "https://miracare.na.teamtailor.com/jobs/12345-senior-qa-automation-engineer"
    assert job.description_full is not None
    assert "Playwright" in job.description_full
    assert "Engineering" in job.description_full
    assert job.custom_notes == note
    assert fetcher._build_rss_url("https://miracare.na.teamtailor.com/jobs") == "https://miracare.na.teamtailor.com/jobs.rss"


def test_workable_parser():
    fetcher = WorkableFetcher()
    profile = SearchProfile()
    raw_item = {
        "title": "Senior SDET (Software Development Engineer in Test) - Asian Timezones",
        "remote": True,
        "workplace": "remote",
        "locations": [
            {"city": "Taipei", "country": "Taiwan"},
            {"city": "Hong Kong", "country": "Hong Kong"},
            {"city": "", "country": "Singapore"},
        ],
        "description": "<p>Build Python and Playwright automation frameworks from scratch.</p>",
        "requirements": "<p>5+ years in QA/test automation engineering.</p>",
        "published": "2026-02-12T00:00:00.000Z",
    }

    note = "Таймзона UTC+8 (Азия) — отслеживать к переезду в Таиланд"
    job = fetcher._parse_item(
        raw_item,
        "hermeneutic",
        profile,
        company_override="hermeneutic Investments",
        domain="crypto",
        notes=note,
        shortcode_override="F9A3CB9BFD",
    )
    assert job is not None
    assert job.external_id == "F9A3CB9BFD"
    assert job.source == "Workable (hermeneutic)"
    assert job.company == "hermeneutic Investments"
    assert job.is_remote is True
    assert "Singapore" in job.location
    assert job.direct_url == "https://apply.workable.com/hermeneutic/j/F9A3CB9BFD/"
    assert job.description_full is not None
    assert "Playwright" in job.description_full
    assert job.custom_notes == note

    # Non-remote filtered out when remote_only=True
    onsite_item = dict(raw_item, remote=False, workplace="onsite")
    assert fetcher._parse_item(onsite_item, "hermeneutic", profile, shortcode_override="ABC") is None


def test_recruitee_parser():
    fetcher = RecruiteeFetcher()
    profile = SearchProfile(excluded_regions=["United States"])
    raw_item = {
        "id": 2822000,
        "slug": "qa-automation-engineer-quantitative-sports",
        "title": "QA Automation Engineer - Quantitative Sports",
        "remote": True,
        "location": "Remote job",
        "country": "United Kingdom",
        "careers_url": "https://hardrockdigital.recruitee.com/o/qa-automation-engineer-quantitative-sports",
        "description": "<p>Build automated testing suites for UI, functional, and API layers.</p>",
        "requirements": "<p>5-8 years of experience as an SDET. SQL or Python is a plus.</p>",
        "published_at": "2026-11-10 09:52:18 UTC",
    }

    job = fetcher._parse_item(
        raw_item,
        "hardrockdigital",
        profile,
        company_override="Hard Rock Digital",
        domain="igaming",
    )
    assert job is not None
    assert job.external_id == "2822000"
    assert job.source == "Recruitee (hardrockdigital)"
    assert job.company == "Hard Rock Digital"
    assert job.is_remote is True
    assert job.location == "United Kingdom (Remote)"
    assert job.direct_url == "https://hardrockdigital.recruitee.com/o/qa-automation-engineer-quantitative-sports"
    assert job.domain == "igaming"
    assert job.description_full is not None
    assert "Python" in job.description_full

    us_item = dict(raw_item, id=2861174, country="United States")
    assert fetcher._parse_item(us_item, "hardrockdigital", profile) is None

    onsite_item = dict(raw_item, remote=False, location="Hollywood, FL", country="United States")
    assert fetcher._parse_item(onsite_item, "hardrockdigital", profile) is None


def test_jsearch_fetcher_requests_both_scheduled_countries(monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    from src.fetchers.jsearch import JSearchFetcher

    monkeypatch.setattr("src.fetchers.jsearch.settings.rapidapi_key", "test-key")
    fetcher = JSearchFetcher()

    seen_countries = []

    async def fake_request(client, method, url, **kwargs):
        seen_countries.append(kwargs["params"]["country"])
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"data": []}
        return resp

    monkeypatch.setattr(fetcher, "request_with_retry", AsyncMock(side_effect=fake_request))
    asyncio.run(fetcher.fetch(SearchProfile()))
    assert len(seen_countries) == 2
    assert len(set(seen_countries)) == 2
