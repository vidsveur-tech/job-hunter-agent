import asyncio
import logging
import re
import warnings

import pytest

from src.config import load_search_profile
from src.fetchers import (
    ArbeitnowFetcher,
    AshbyFetcher,
    EPAMFetcher,
    GreenhouseFetcher,
    HeadHunterFetcher,
    HimalayasFetcher,
    JetBrainsFetcher,
    JobicyFetcher,
    LeverFetcher,
    MiroFetcher,
    RecruiteeFetcher,
    RemoteOKFetcher,
    TeamtailorFetcher,
)

# Только 13 бесплатных источников (без квот RapidAPI / Adzuna / Jooble).
# WorkableFetcher временно исключён 2026-12-29: apply.workable.com возвращает
# HTTP 429 с Retry-After ~9 часов (32130с) при повторных запросах с одного IP.
FREE_FETCHERS = [
    pytest.param(HeadHunterFetcher, id="hh"),
    pytest.param(EPAMFetcher, id="epam"),
    pytest.param(MiroFetcher, id="miro"),
    pytest.param(JetBrainsFetcher, id="jetbrains"),
    pytest.param(LeverFetcher, id="lever"),
    pytest.param(GreenhouseFetcher, id="greenhouse"),
    pytest.param(AshbyFetcher, id="ashby"),
    pytest.param(TeamtailorFetcher, id="teamtailor"),
    pytest.param(RecruiteeFetcher, id="recruitee"),
    pytest.param(JobicyFetcher, id="jobicy"),
    pytest.param(HimalayasFetcher, id="himalayas"),
    pytest.param(RemoteOKFetcher, id="remoteok"),
    pytest.param(ArbeitnowFetcher, id="arbeitnow"),
]

# Ловим HTTP 4xx / 5xx из warning/error-логов фетчеров (т.к. многие возвращают [] при ошибке)
HTTP_ERROR_PATTERN = re.compile(r"(?:Ошибка API|HTTP)\D*([45]\d{2})|\b([45]\d{2})\b", re.IGNORECASE)


@pytest.mark.live
@pytest.mark.parametrize("fetcher_cls", FREE_FETCHERS)
def test_free_source_health(fetcher_cls, caplog):
    profile = load_search_profile()
    fetcher = fetcher_cls()

    with caplog.at_level(logging.WARNING, logger="job_hunter.fetchers"):
        jobs = asyncio.run(fetcher.fetch(profile))

    http_errors = [
        rec.getMessage()
        for rec in caplog.records
        if rec.levelno >= logging.WARNING and HTTP_ERROR_PATTERN.search(rec.getMessage())
    ]

    assert not http_errors, (
        f"[{fetcher.name}] обнаружены ошибки 4xx/5xx: {http_errors[:3]}"
    )
    if len(jobs) == 0:
        warnings.warn(
            f"[{fetcher.name}] HTTP OK, но 0 QA-вакансий на текущий момент",
            stacklevel=1,
        )
