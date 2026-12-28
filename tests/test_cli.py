import logging
import sys
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from typer.testing import CliRunner

from src.cli import SecretRedactingFilter, app
from src.config import settings
from src.fetchers.base import BaseJobFetcher
from src.models.config_models import SearchProfile
from src.models.job import JobPosting, JobStatus
from src.storage.db import JobDatabase

runner = CliRunner()


class _DummyFetcher(BaseJobFetcher):
    def __init__(self) -> None:
        super().__init__(name="DummyFetcher")

    async def fetch(self, search_profile: SearchProfile) -> list[JobPosting]:
        return []


def _make_record(msg: str, *args: Any, exc_info: Any = None) -> logging.LogRecord:
    return logging.LogRecord(
        name="job_hunter.test",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg=msg,
        args=args,
        exc_info=exc_info,
    )


def test_secret_redacting_filter_masks_env_keys_and_query_params(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOOBLE_API_KEY", "jooble-secret-12345")
    monkeypatch.setenv("ADZUNA_APP_ID", "adzuna-id-999")
    monkeypatch.setenv("ADZUNA_APP_KEY", "adzuna-key-888")

    flt = SecretRedactingFilter()

    record = _make_record(
        "Request failed: https://jooble.org/api/%s and https://api.adzuna.com/v1?app_id=%s&app_key=%s&page=1",
        "jooble-secret-12345",
        "adzuna-id-999",
        "adzuna-key-888",
    )
    assert flt.filter(record) is True
    rendered = record.getMessage()

    assert "jooble-secret-12345" not in rendered
    assert "adzuna-id-999" not in rendered
    assert "adzuna-key-888" not in rendered
    assert "https://jooble.org/api/***" in rendered
    assert "app_id=***&app_key=***&page=1" in rendered


def test_secret_redacting_filter_masks_exception_tracebacks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOOBLE_API_KEY", "super-secret-jooble-token")
    monkeypatch.setenv("ADZUNA_APP_KEY", "super-secret-adzuna-key")

    flt = SecretRedactingFilter()
    try:
        raise RuntimeError(
            "HTTP error at https://api.adzuna.com/jobs?app_id=raw123&app_key=super-secret-adzuna-key "
            "and token super-secret-jooble-token"
        )
    except RuntimeError:
        exc_info = sys.exc_info()

    record = _make_record("Unhandled fetcher failure", exc_info=exc_info)
    assert flt.filter(record) is True
    assert record.exc_text is not None
    assert "super-secret-jooble-token" not in record.exc_text
    assert "super-secret-adzuna-key" not in record.exc_text
    assert "raw123" not in record.exc_text
    assert "app_id=***&app_key=***" in record.exc_text


@pytest.mark.asyncio
async def test_request_with_retry_429_respects_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    sleep_mock = AsyncMock()
    monkeypatch.setattr("src.fetchers.base.asyncio.sleep", sleep_mock)

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "2"}, request=request)
        if calls == 2:
            return httpx.Response(429, headers={"Retry-After": "60"}, request=request)
        return httpx.Response(200, json={"ok": True}, request=request)

    fetcher = _DummyFetcher()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        response = await fetcher.request_with_retry(client, "GET", "https://example.com/api", max_retries=2)

    assert response.status_code == 200
    assert calls == 3
    assert [call.args[0] for call in sleep_mock.await_args_list] == [2.0, 10.0]


@pytest.mark.asyncio
async def test_request_with_retry_500_transient_then_200(monkeypatch: pytest.MonkeyPatch) -> None:
    sleep_mock = AsyncMock()
    monkeypatch.setattr("src.fetchers.base.asyncio.sleep", sleep_mock)

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(500, text="Internal Server Error", request=request)
        return httpx.Response(200, text="ok", request=request)

    fetcher = _DummyFetcher()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        response = await fetcher.request_with_retry(client, "GET", "https://example.com/api", max_retries=2)

    assert response.status_code == 200
    assert calls == 2
    assert sleep_mock.await_count == 1


@pytest.mark.asyncio
async def test_request_with_retry_timeout_raises_after_exhaustion(monkeypatch: pytest.MonkeyPatch) -> None:
    sleep_mock = AsyncMock()
    monkeypatch.setattr("src.fetchers.base.asyncio.sleep", sleep_mock)

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("timed out", request=request)

    fetcher = _DummyFetcher()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(httpx.TimeoutException):
            await fetcher.request_with_retry(client, "GET", "https://example.com/slow", max_retries=2)

    assert calls == 3
    assert sleep_mock.await_count == 2


def test_cli_help_smoke() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for cmd in ("run", "digest", "stats", "update", "cover-letter"):
        assert cmd in result.stdout


def test_cli_stats_update_and_digest_isolated_in_tmp_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = tmp_path / "data" / "jobs.db"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "project_root", tmp_path)

    db = JobDatabase(db_path)
    job = JobPosting(
        external_id="cli-1",
        source="Greenhouse",
        title="Senior QA Automation Engineer",
        company="IsolatedCorp",
        location="Remote, Europe",
        is_remote=True,
        direct_url="https://boards.greenhouse.io/isolatedcorp/jobs/1",
        match_score=88,
        matched_skills=["Python", "Playwright"],
        description_full="Senior QA Automation Engineer using Python and Playwright for remote European team.",
        published_at="2026-08-20",
    )
    db.save_or_update_job(job)

    # 1. stats
    stats_res = runner.invoke(app, ["stats"])
    assert stats_res.exit_code == 0
    assert "Статистика Job Tracker" in stats_res.stdout

    # 2. update
    update_res = runner.invoke(
        app,
        [
            "update",
            job.id,
            "--status",
            "applied",
            "--notes",
            "Sent resume via portal",
            "--url",
            "https://isolatedcorp.com/apply/1",
        ],
    )
    assert update_res.exit_code == 0
    reloaded = db.get_job(job.id)
    assert reloaded is not None
    assert reloaded.status == JobStatus.APPLIED
    assert "Sent resume via portal" in (reloaded.custom_notes or "")
    assert reloaded.applied_url == "https://isolatedcorp.com/apply/1"
    assert (tmp_path / "job_tracker.md").exists()
    assert (tmp_path / "digest.html").exists()

    # 3. digest --format all against a minimal tmp_path search profile
    profile_path = tmp_path / "search_profile.yaml"
    profile_path.write_text(
        """search_profile:
  target_roles:
    - "QA Automation Engineer"
  skills:
    core:
      - "Python"
      - "Playwright"
""",
        encoding="utf-8",
    )

    digest_res = runner.invoke(app, ["digest", "--config", str(profile_path), "--format", "all"])
    assert digest_res.exit_code == 0
    assert (tmp_path / "digest.html").exists()
    assert (tmp_path / "digest.md").exists()
    assert (tmp_path / "job_tracker.md").exists()
