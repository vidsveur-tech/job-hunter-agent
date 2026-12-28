import asyncio
import json
from typing import Dict, List
from urllib.parse import quote

import httpx
import pytest

from src.models.job import JobPosting, JobStatus
from src.services import official_link_finder as olf
from src.services.official_link_finder import (
    OfficialLinkResult,
    find_official_link,
    find_official_links_for_jobs,
    generate_company_slugs,
    is_direct_official_url,
)


def _make_job(
    *,
    external_id: str = "1",
    source: str = "Jobicy",
    title: str = "Senior QA Engineer",
    company: str = "Acme Corp",
    direct_url: str = "https://jobicy.com/jobs/123-senior-qa-engineer",
    status: JobStatus = JobStatus.NEW,
    **extra,
) -> JobPosting:
    return JobPosting(
        external_id=external_id,
        source=source,
        title=title,
        company=company,
        direct_url=direct_url,
        status=status,
        **extra,
    )


def _mock_client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_is_direct_official_url():
    assert is_direct_official_url("https://boards.greenhouse.io/acme/jobs/123")
    assert is_direct_official_url("https://job-boards.greenhouse.io/acme/jobs/123")
    assert is_direct_official_url("https://jobs.lever.co/acme/abc")
    assert is_direct_official_url("https://jobs.ashbyhq.com/acme/def")
    assert is_direct_official_url("https://acme.teamtailor.com/jobs/1")
    assert is_direct_official_url("https://apply.workable.com/acme/j/1234/")
    assert is_direct_official_url("https://acme.recruitee.com/o/qa-engineer")
    assert is_direct_official_url("https://careers.epam.com/vacancy/123")
    assert is_direct_official_url("https://www.jetbrains.com/careers/jobs/1/")

    assert not is_direct_official_url("https://jobicy.com/jobs/1")
    assert not is_direct_official_url("https://himalayas.app/companies/acme/jobs/qa")
    assert not is_direct_official_url("https://remoteok.com/remote-jobs/123")
    assert not is_direct_official_url("https://arbeitnow.com/view/qa-123")
    assert not is_direct_official_url("https://hh.ru/vacancy/123")
    assert not is_direct_official_url("")
    assert not is_direct_official_url("ftp://boards.greenhouse.io/acme/jobs/1")


def test_generate_company_slugs():
    slugs = generate_company_slugs("Acme Corp")
    assert "acmecorp" in slugs
    assert "acme-corp" in slugs
    assert "acme" in slugs

    alias_slugs = generate_company_slugs("Easygo (Stake.com)")
    assert "easygo" in alias_slugs

    assert generate_company_slugs("Bybit") == ["bybit"]
    assert generate_company_slugs("") == []
    assert generate_company_slugs("   ") == []


def test_whitelist_makes_zero_requests():
    calls: List[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(500)

    job = _make_job(
        source="Greenhouse",
        direct_url="https://boards.greenhouse.io/acme/jobs/42",
    )

    async def _run():
        async with _mock_client(handler) as client:
            return await find_official_link(client, job)

    res = asyncio.run(_run())
    assert res == OfficialLinkResult(
        job_id=job.id,
        official_url="https://boards.greenhouse.io/acme/jobs/42",
        status="is_direct",
        method="whitelist",
    )
    assert calls == []


def test_aggregator_parse_alive_verifies(monkeypatch):
    target_url = "https://boards.greenhouse.io/acme/jobs/99"
    requested_urls: List[str] = []

    async def fake_extract(client, page_url, source=""):
        return target_url

    import src.services.aggregator_apply_parser as agg_mod

    monkeypatch.setattr(agg_mod, "fetch_and_extract_apply_url", fake_extract)

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        if str(request.url) == target_url:
            return httpx.Response(200, text="<html><h1>Senior QA Engineer</h1><p>Apply now</p></html>")
        return httpx.Response(404)

    job = _make_job()

    async def _run():
        async with _mock_client(handler) as client:
            return await find_official_link(client, job, enable_web_search=False)

    res = asyncio.run(_run())
    assert res.status == "verified"
    assert res.method == "aggregator_parse"
    assert res.official_url == target_url
    assert res.is_closed_candidate is False
    assert target_url in requested_urls


def test_aggregator_parse_closed_does_not_delete_or_archive_job(monkeypatch):
    closed_url = "https://careers.acme.example/jobs/old-qa"

    async def fake_extract(client, page_url, source=""):
        return closed_url

    import src.services.aggregator_apply_parser as agg_mod

    monkeypatch.setattr(agg_mod, "fetch_and_extract_apply_url", fake_extract)

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == closed_url:
            return httpx.Response(200, text="<p>This position has been filled.</p>")
        return httpx.Response(404)

    job = _make_job(status=JobStatus.NEW)

    async def _run():
        async with _mock_client(handler) as client:
            return await find_official_link(client, job, enable_web_search=False)

    res = asyncio.run(_run())
    assert res.status == "not_found"
    assert res.official_url is None
    assert res.is_closed_candidate is True
    assert job.status == JobStatus.NEW


@pytest.mark.parametrize(
    "ats_url,payload,expected_url",
    [
        (
            "https://boards-api.greenhouse.io/v1/boards/acmecorp/jobs",
            {"jobs": [{"title": "Senior QA Engineer", "absolute_url": "https://boards.greenhouse.io/acmecorp/jobs/1"}]},
            "https://boards.greenhouse.io/acmecorp/jobs/1",
        ),
        (
            "https://api.lever.co/v0/postings/acmecorp?mode=json",
            [{"text": "Senior QA Engineer (Remote)", "hostedUrl": "https://jobs.lever.co/acmecorp/abc-123"}],
            "https://jobs.lever.co/acmecorp/abc-123",
        ),
        (
            "https://api.ashbyhq.com/posting-api/job-board/acmecorp",
            {"jobs": [{"title": "Senior QA Engineer", "jobUrl": "https://jobs.ashbyhq.com/acmecorp/xyz"}]},
            "https://jobs.ashbyhq.com/acmecorp/xyz",
        ),
        (
            "https://apply.workable.com/api/v3/accounts/acmecorp/jobs",
            {"results": [{"title": "Senior QA Engineer", "shortcode": "ABC123"}]},
            "https://apply.workable.com/acmecorp/j/ABC123/",
        ),
    ],
)
def test_ats_slug_guessing_all_providers(monkeypatch, ats_url, payload, expected_url):
    async def fake_extract(client, page_url, source=""):
        return None

    import src.services.aggregator_apply_parser as agg_mod

    monkeypatch.setattr(agg_mod, "fetch_and_extract_apply_url", fake_extract)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == ats_url:
            return httpx.Response(200, text=json.dumps(payload), headers={"content-type": "application/json"})
        if url == expected_url:
            return httpx.Response(200, text="<html><h1>Senior QA Engineer</h1></html>")
        return httpx.Response(404)

    job = _make_job(company="Acme Corp", title="Senior QA Engineer")

    async def _run():
        async with _mock_client(handler) as client:
            return await find_official_link(client, job, enable_web_search=False)

    res = asyncio.run(_run())
    assert res.status == "verified"
    assert res.method == "ats_slug"
    assert res.official_url == expected_url


def test_ats_board_cache_avoids_duplicate_requests(monkeypatch):
    async def fake_extract(client, page_url, source=""):
        return None

    import src.services.aggregator_apply_parser as agg_mod

    monkeypatch.setattr(agg_mod, "fetch_and_extract_apply_url", fake_extract)

    gh_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal gh_calls
        url = str(request.url)
        if url == "https://boards-api.greenhouse.io/v1/boards/acmecorp/jobs":
            gh_calls += 1
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        {"title": "Senior QA Engineer", "absolute_url": "https://boards.greenhouse.io/acmecorp/jobs/1"},
                        {"title": "QA Automation Engineer", "absolute_url": "https://boards.greenhouse.io/acmecorp/jobs/2"},
                    ]
                },
            )
        if url.startswith("https://boards.greenhouse.io/acmecorp/jobs/"):
            return httpx.Response(200, text="<html><h1>Open Role</h1></html>")
        return httpx.Response(404)

    job1 = _make_job(external_id="1", company="Acme Corp", title="Senior QA Engineer")
    job2 = _make_job(external_id="2", company="Acme Corp", title="QA Automation Engineer")
    cache: Dict = {}

    async def _run():
        async with _mock_client(handler) as client:
            r1 = await find_official_link(client, job1, board_cache=cache, enable_web_search=False)
            r2 = await find_official_link(client, job2, board_cache=cache, enable_web_search=False)
            return r1, r2

    r1, r2 = asyncio.run(_run())
    assert r1.official_url == "https://boards.greenhouse.io/acmecorp/jobs/1"
    assert r2.official_url == "https://boards.greenhouse.io/acmecorp/jobs/2"
    assert gh_calls == 1


def test_web_search_fallback_finds_and_verifies(monkeypatch):
    async def fake_extract(client, page_url, source=""):
        return None

    import src.services.aggregator_apply_parser as agg_mod

    monkeypatch.setattr(agg_mod, "fetch_and_extract_apply_url", fake_extract)

    official = "https://careers.acme.example/jobs/senior-qa"
    ddg_html = f"""
    <html><body>
      <a class="result__a" href="//duckduckgo.com/l/?uddg={quote('https://linkedin.com/jobs/123', safe='')}">LinkedIn</a>
      <a class="result__a" href="//duckduckgo.com/l/?uddg={quote('https://jobicy.com/jobs/123', safe='')}">Jobicy</a>
      <a class="result__a" href="//duckduckgo.com/l/?uddg={quote(official, safe='')}">Acme Careers</a>
    </body></html>
    """

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith(olf.DDG_HTML_URL):
            return httpx.Response(200, text=ddg_html)
        if url == official:
            return httpx.Response(200, text="<html><h1>Senior QA Engineer</h1></html>")
        return httpx.Response(404)

    job = _make_job(company="Acme Corp", title="Senior QA Engineer")

    async def _run():
        async with _mock_client(handler) as client:
            return await find_official_link(client, job, enable_web_search=True)

    res = asyncio.run(_run())
    assert res.status == "verified"
    assert res.method == "web_search"
    assert res.official_url == official


def test_web_search_fallback_graceful_on_captcha(monkeypatch):
    async def fake_extract(client, page_url, source=""):
        return None

    import src.services.aggregator_apply_parser as agg_mod

    monkeypatch.setattr(agg_mod, "fetch_and_extract_apply_url", fake_extract)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith(olf.DDG_HTML_URL):
            return httpx.Response(200, text="<html><body>anomaly-modal: please verify you are human</body></html>")
        return httpx.Response(404)

    job = _make_job(company="Acme Corp", title="Senior QA Engineer")

    async def _run():
        async with _mock_client(handler) as client:
            return await find_official_link(client, job, enable_web_search=True)

    res = asyncio.run(_run())
    assert res.status == "not_found"
    assert res.official_url is None
    assert res.method == "none"
    assert res.error is None


def test_batch_skips_already_verified_unless_force(monkeypatch):
    called_ids: List[str] = []

    async def fake_find(client, job, *, board_cache=None, enable_web_search=True):
        called_ids.append(job.id)
        return OfficialLinkResult(
            job_id=job.id,
            official_url="https://boards.greenhouse.io/acme/jobs/1",
            status="verified",
            method="ats_slug",
        )

    monkeypatch.setattr(olf, "find_official_link", fake_find)

    j_direct = _make_job(
        external_id="1",
        title="QA 1",
        direct_url="https://boards.greenhouse.io/acme/jobs/10",
    )
    j_unchecked = _make_job(
        external_id="2",
        title="QA 2",
        direct_url="https://jobicy.com/jobs/20",
    )
    # Attach official_url fields safely whether schema worker has landed or not
    if hasattr(j_direct, "official_url_status"):
        j_direct = j_direct.model_copy(
            update={"official_url": j_direct.direct_url, "official_url_status": "is_direct"}
        )
    else:
        object.__setattr__(j_direct, "official_url", j_direct.direct_url)
        object.__setattr__(j_direct, "official_url_status", "is_direct")

    res_default = asyncio.run(
        find_official_links_for_jobs([j_direct, j_unchecked], enable_web_search=False, force=False)
    )
    assert len(res_default) == 2
    assert called_ids == [j_unchecked.id]
    assert res_default[0].status == "is_direct"
    assert res_default[1].status == "verified"

    called_ids.clear()
    res_force = asyncio.run(
        find_official_links_for_jobs([j_direct, j_unchecked], enable_web_search=False, force=True)
    )
    assert len(res_force) == 2
    assert called_ids == [j_direct.id, j_unchecked.id]
