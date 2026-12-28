import asyncio

import httpx

from src.models.job import JobPosting, JobStatus
from src.services.link_checker import check_job_link, detect_closed_marker


def _make_job(url: str = "https://example.com/job/1", status: JobStatus = JobStatus.NEW) -> JobPosting:
    return JobPosting(
        external_id="1",
        source="Test",
        title="QA Engineer",
        company="Acme",
        direct_url=url,
        status=status,
    )


def _mock_client(status_code: int, text: str = "") -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, text=text)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_detect_closed_marker_ru_and_en():
    assert detect_closed_marker("<div>Вакансия в архиве</div>") == "вакансия в архиве"
    assert detect_closed_marker("<p>This position has been filled.</p>") == "position has been filled"
    assert detect_closed_marker("<p>We are hiring a QA Engineer!</p>") is None


def test_check_job_link_404_is_closed():
    job = _make_job()

    async def _run():
        async with _mock_client(404) as client:
            return await check_job_link(client, job)

    res = asyncio.run(_run())
    assert res.state == "closed"
    assert "404" in res.reason


def test_check_job_link_410_is_closed():
    job = _make_job()

    async def _run():
        async with _mock_client(410) as client:
            return await check_job_link(client, job)

    res = asyncio.run(_run())
    assert res.state == "closed"


def test_check_job_link_200_with_archive_banner_is_closed():
    job = _make_job("https://hh.ru/vacancy/123")

    async def _run():
        async with _mock_client(200, "<html><h1>Вакансия</h1><span>Вакансия в архиве</span></html>") as client:
            return await check_job_link(client, job)

    res = asyncio.run(_run())
    assert res.state == "closed"
    assert res.reason == "вакансия в архиве"


def test_check_job_link_403_and_502_are_unknown():
    job = _make_job()

    async def _run(code):
        async with _mock_client(code) as client:
            return await check_job_link(client, job)

    assert asyncio.run(_run(403)).state == "unknown"
    assert asyncio.run(_run(502)).state == "unknown"


def test_check_job_link_200_open_is_alive():
    job = _make_job()

    async def _run():
        async with _mock_client(200, "<html><h1>QA Engineer</h1><p>Apply now</p></html>") as client:
            return await check_job_link(client, job)

    res = asyncio.run(_run())
    assert res.state == "alive"
