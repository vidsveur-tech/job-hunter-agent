import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from src.models.job import JobPosting, JobStatus, OfficialUrlStatus, SalaryInfo
from src.storage.db import JobDatabase


def _make_job(
    external_id: str = "ext-1",
    title: str = "Senior QA Automation Engineer",
    company: str = "AcmeTech",
    *,
    source: str = "Greenhouse",
    location: str = "Remote, Europe",
    match_score: int = 85,
    status: JobStatus = JobStatus.NEW,
    published_at: str = "2026-08-20T10:00:00",
    updated_at: str = "2026-08-20T10:00:00",
    official_url: str | None = None,
    official_url_status: str = OfficialUrlStatus.UNCHECKED.value,
) -> JobPosting:
    return JobPosting(
        external_id=external_id,
        source=source,
        title=title,
        company=company,
        location=location,
        is_remote=True,
        direct_url=f"https://example.com/jobs/{external_id}",
        salary=SalaryInfo(raw="5000 - 7000 USD", from_amount=5000.0, to_amount=7000.0, currency="USD"),
        match_score=match_score,
        matched_skills=["Python", "Playwright"],
        missing_skills=["Kubernetes"],
        description_summary=["Build E2E tests", "Maintain CI/CD"],
        description_full="Python Playwright Pytest automation role.",
        published_at=published_at,
        updated_at=updated_at,
        status=status,
        official_url=official_url,
        official_url_status=official_url_status,
    )


def test_wal_mode_and_busy_timeout_active(tmp_path: Path) -> None:
    db = JobDatabase(tmp_path / "wal_test.db")
    with db._connection() as conn:
        journal_mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        busy_timeout = conn.execute("PRAGMA busy_timeout;").fetchone()[0]

    assert str(journal_mode).lower() == "wal"
    assert int(busy_timeout) == 5000


def test_legacy_schema_migration_adds_columns_and_indexes(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE jobs (
                id TEXT PRIMARY KEY,
                external_id TEXT,
                source TEXT,
                title TEXT,
                company TEXT,
                location TEXT,
                is_remote INTEGER,
                direct_url TEXT,
                salary_raw TEXT,
                salary_from REAL,
                salary_to REAL,
                salary_currency TEXT,
                match_score INTEGER,
                matched_skills TEXT,
                missing_skills TEXT,
                description_summary TEXT,
                description_full TEXT,
                published_at TEXT,
                updated_at TEXT,
                first_seen_at TEXT,
                status TEXT DEFAULT 'new',
                custom_notes TEXT DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            INSERT INTO jobs (
                id, external_id, source, title, company, location, is_remote,
                direct_url, match_score, matched_skills, missing_skills,
                description_summary, description_full, published_at, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "legacy0000000001",
                "old-1",
                "RemoteOK",
                "QA Engineer",
                "OldCorp",
                "Remote, Europe",
                1,
                "https://remoteok.com/l/1",
                75,
                '["Python"]',
                "[]",
                '["Legacy summary"]',
                "Legacy description",
                "2026-01-01",
                "new",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    db = JobDatabase(db_path)

    with db._connection() as verify_conn:
        columns = {row["name"] for row in verify_conn.execute("PRAGMA table_info(jobs)").fetchall()}
        indexes = {
            row["name"]
            for row in verify_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='jobs'"
            ).fetchall()
        }

    expected_migrated_columns = {
        "region_category",
        "region_label",
        "applied_url",
        "domain",
        "source_url",
        "official_url",
        "official_url_status",
    }
    assert expected_migrated_columns.issubset(columns)
    assert "idx_jobs_published_at" in indexes
    assert "idx_jobs_official_url_status" in indexes

    migrated_job = db.get_job("legacy0000000001")
    assert migrated_job is not None
    assert migrated_job.source_url == "https://remoteok.com/l/1"
    assert migrated_job.official_url is None
    assert migrated_job.official_url_status == "unchecked"


def test_save_or_update_job_preserves_user_status_and_notes(tmp_path: Path) -> None:
    db = JobDatabase(tmp_path / "jobs.db")
    job = _make_job(external_id="100", updated_at="2026-08-20T10:00:00")

    saved, is_new, is_updated = db.save_or_update_job(job)
    assert is_new is True
    assert is_updated is False
    assert saved.status_flag == "[🔥 NEW]"
    assert saved.first_seen_at is not None

    db.update_status_and_notes(
        saved.id,
        JobStatus.APPLIED,
        custom_notes="21.08 Sent CV",
        applied_url="https://careers.acmetech.com/apply/100",
    )
    db.update_official_link(saved.id, "https://careers.acmetech.com/jobs/100", OfficialUrlStatus.VERIFIED.value)

    incoming_update = _make_job(
        external_id="100",
        match_score=92,
        status=JobStatus.NEW,
        updated_at="2026-08-22T12:00:00",
    )
    updated_job, is_new_2, is_updated_2 = db.save_or_update_job(incoming_update)

    assert is_new_2 is False
    assert is_updated_2 is True
    assert updated_job.status_flag == "[🔄 REPOSTED / UPDATED]"
    assert updated_job.status == JobStatus.APPLIED
    assert updated_job.custom_notes == "21.08 Sent CV"
    assert updated_job.applied_url == "https://careers.acmetech.com/apply/100"
    assert updated_job.official_url == "https://careers.acmetech.com/jobs/100"
    assert updated_job.official_url_status == OfficialUrlStatus.VERIFIED.value
    assert updated_job.match_score == 92

    reloaded = db.get_job(saved.id)
    assert reloaded is not None
    assert reloaded.status == JobStatus.APPLIED
    assert reloaded.custom_notes == "21.08 Sent CV"
    assert reloaded.match_score == 92


def test_get_all_jobs_min_score_and_ordering(tmp_path: Path) -> None:
    db = JobDatabase(tmp_path / "jobs.db")
    low = _make_job(external_id="1", title="Zero Score", company="CoA", match_score=0, published_at="2026-08-25")
    mid = _make_job(external_id="2", title="Mid Score", company="CoB", match_score=55, published_at="2026-08-24")
    high = _make_job(external_id="3", title="High Score", company="CoC", match_score=90, published_at="2026-08-21")

    for j in (low, mid, high):
        db.save_or_update_job(j)

    default_jobs = db.get_all_jobs(min_score=1)
    assert [j.match_score for j in default_jobs] == [90, 55]

    high_only = db.get_all_jobs(min_score=70)
    assert [j.title for j in high_only] == ["High Score"]

    all_including_zero = db.get_all_jobs(min_score=0)
    assert [j.match_score for j in all_including_zero] == [90, 55, 0]

    by_date = db.get_all_jobs(order_by_score=False, min_score=0)
    assert [j.published_at for j in by_date] == ["2026-08-25", "2026-08-24", "2026-08-21"]


def test_update_official_link_and_find_jobs_by_query(tmp_path: Path) -> None:
    db = JobDatabase(tmp_path / "jobs.db")
    j1 = _make_job(external_id="1", title="Python SDET", company="AlphaBank", match_score=80)
    j2 = _make_job(external_id="2", title="Lead QA Automation", company="AlphaPay", match_score=95)
    j3 = _make_job(external_id="3", title="Frontend Dev", company="BetaCorp", match_score=40)

    for j in (j1, j2, j3):
        db.save_or_update_job(j)

    db.update_official_link(j1.id, "https://alphabank.com/careers/1", OfficialUrlStatus.VERIFIED.value)
    updated_j1 = db.get_job(j1.id)
    assert updated_j1 is not None
    assert updated_j1.official_url == "https://alphabank.com/careers/1"
    assert updated_j1.official_url_status == "verified"

    db.update_official_link(j1.id, None, OfficialUrlStatus.NOT_FOUND.value)
    cleared_j1 = db.get_job(j1.id)
    assert cleared_j1 is not None
    assert cleared_j1.official_url is None
    assert cleared_j1.official_url_status == "not_found"

    exact = db.find_jobs_by_query(j1.id)
    assert len(exact) == 1
    assert exact[0].id == j1.id

    by_company = db.find_jobs_by_query("Alpha")
    assert [j.company for j in by_company] == ["AlphaPay", "AlphaBank"]

    by_title = db.find_jobs_by_query("SDET")
    assert [j.id for j in by_title] == [j1.id]

    assert db.find_jobs_by_query("NonExistentCompany") == []


def test_update_status_and_get_stats(tmp_path: Path) -> None:
    db = JobDatabase(tmp_path / "jobs.db")
    j1 = _make_job(external_id="1", title="QA 1", company="C1", match_score=80)
    j2 = _make_job(external_id="2", title="QA 2", company="C2", match_score=70)
    j3 = _make_job(external_id="3", title="QA 3", company="C3", match_score=0)

    for j in (j1, j2, j3):
        db.save_or_update_job(j)

    db.update_status_and_notes(j1.id, JobStatus.INTERVIEW, custom_notes="Tech round", applied_url="https://c1.com/apply")
    db.update_status_and_notes(j2.id, JobStatus.ARCHIVED)

    interviews = db.get_jobs_by_status(JobStatus.INTERVIEW)
    assert [j.id for j in interviews] == [j1.id]
    assert interviews[0].custom_notes == "Tech round"
    assert interviews[0].applied_url == "https://c1.com/apply"

    stats_min1 = db.get_stats(min_score=1)
    assert stats_min1["total"] == 2
    assert stats_min1["interview"] == 1
    assert stats_min1["archived"] == 1

    stats_all = db.get_stats(min_score=0)
    assert stats_all["total"] == 3
    assert stats_all["new"] == 1


def test_rescore_all_jobs_single_transaction(tmp_path: Path) -> None:
    db = JobDatabase(tmp_path / "jobs.db")
    j1 = _make_job(external_id="1", title="QA 1", company="C1", match_score=50)
    j2 = _make_job(external_id="2", title="QA 2", company="C2", match_score=60)
    db.save_or_update_job(j1)
    db.save_or_update_job(j2)

    class _FakeScorer:
        def score_job(self, job: JobPosting) -> JobPosting:
            job.match_score = 99
            job.matched_skills = ["Python", "Pytest"]
            job.missing_skills = []
            job.region_category = "europe"
            job.region_label = "🇪🇺 Europe"
            return job

    count = db.rescore_all_jobs(_FakeScorer())
    assert count == 2

    reloaded = db.get_all_jobs(min_score=0)
    assert all(j.match_score == 99 for j in reloaded)
    assert all(j.region_category == "europe" for j in reloaded)
    assert all(j.matched_skills == ["Python", "Pytest"] for j in reloaded)

    class _FailingScorer:
        def __init__(self) -> None:
            self.calls = 0

        def score_job(self, job: JobPosting) -> JobPosting:
            self.calls += 1
            if self.calls == 2:
                raise RuntimeError("boom during rescore")
            job.match_score = 10
            return job

    with pytest.raises(RuntimeError, match="boom during rescore"):
        db.rescore_all_jobs(_FailingScorer())

    after_fail = db.get_all_jobs(min_score=0)
    assert all(j.match_score == 99 for j in after_fail)


def test_rescore_all_jobs_auto_archives_filtered(tmp_path: Path) -> None:
    db = JobDatabase(tmp_path / "jobs.db")
    j_new_zero = _make_job(external_id="n0", title="QA", company="C1", match_score=50, status=JobStatus.NEW)
    j_post_zero = _make_job(external_id="p0", title="QA", company="C2", match_score=50, status=JobStatus.POSTPONED)
    j_applied_zero = _make_job(external_id="a0", title="QA", company="C3", match_score=50, status=JobStatus.APPLIED)
    j_new_ok = _make_job(external_id="n1", title="QA", company="C4", match_score=50, status=JobStatus.NEW)
    for j in (j_new_zero, j_post_zero, j_applied_zero, j_new_ok):
        db.save_or_update_job(j)

    class _ZeroSomeScorer:
        def score_job(self, job: JobPosting) -> JobPosting:
            if job.external_id in {"n0", "p0", "a0"}:
                job.match_score = 0
                job.custom_notes = "Отфильтровано: тест"
            else:
                job.match_score = 75
            return job

    db.rescore_all_jobs(_ZeroSomeScorer())

    by_ext = {j.external_id: j for j in db.get_all_jobs(min_score=0)}
    assert by_ext["n0"].status == JobStatus.ARCHIVED
    assert by_ext["n0"].custom_notes == "Отфильтровано: тест"
    assert by_ext["p0"].status == JobStatus.ARCHIVED
    assert by_ext["a0"].status == JobStatus.APPLIED
    assert by_ext["n1"].status == JobStatus.NEW
    assert by_ext["n1"].match_score == 75


def test_backup_database_daily_dedup_and_rotation(tmp_path: Path) -> None:
    db = JobDatabase(tmp_path / "jobs.db")
    job = _make_job(external_id="backup-1", title="Backup QA", company="SafeCo", match_score=88)
    db.save_or_update_job(job)

    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    for day in ("20260101", "20260102", "20260103", "20260104"):
        (backup_dir / f"jobs_{day}.db").write_bytes(b"old-backup")

    today_str = datetime.utcnow().strftime("%Y%m%d")
    first_backup = db.backup_database(backup_dir=backup_dir, keep=3)
    assert first_backup is not None
    assert first_backup.name == f"jobs_{today_str}.db"
    assert first_backup.exists()

    remaining = sorted(p.name for p in backup_dir.glob("jobs_*.db"))
    assert len(remaining) == 3
    assert remaining[-1] == f"jobs_{today_str}.db"
    assert "jobs_20260101.db" not in remaining
    assert "jobs_20260102.db" not in remaining

    # Verify backup is a valid SQLite copy containing the saved job
    restored_db = JobDatabase(first_backup)
    assert restored_db.get_job(job.id) is not None

    # Daily dedup: second call on the same day keeps existing backup untouched
    mtime_before = first_backup.stat().st_mtime_ns
    second_backup = db.backup_database(backup_dir=backup_dir, keep=3)
    assert second_backup == first_backup
    assert first_backup.stat().st_mtime_ns == mtime_before
    assert not list(backup_dir.glob("*.tmp"))
