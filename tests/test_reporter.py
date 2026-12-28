from pathlib import Path

import pytest

from src.models.job import JobPosting, JobStatus, OfficialUrlStatus, SalaryInfo
from src.services.reporter import JobReporter, _atomic_write_text


def _sample_jobs() -> list[JobPosting]:
    active_verified = JobPosting(
        external_id="1",
        source="RemoteOK",
        title="Senior QA Automation Engineer",
        company="EuroTech",
        location="Remote, Europe",
        is_remote=True,
        direct_url="https://remoteok.com/jobs/1",
        source_url="https://remoteok.com/jobs/1",
        official_url="https://eurotech.com/careers/qa-1",
        official_url_status=OfficialUrlStatus.VERIFIED.value,
        salary=SalaryInfo(from_amount=5000.0, to_amount=7000.0, currency="EUR"),
        match_score=92,
        matched_skills=["Python", "Playwright", "Pytest"],
        missing_skills=["Kubernetes"],
        description_summary=["Own E2E test suite", "Integrate into GitLab CI"],
        region_category="europe",
        region_label="🇪🇺 Europe",
        status=JobStatus.NEW,
        published_at="2026-08-20",
    )
    active_applied = JobPosting(
        external_id="2",
        source="Greenhouse",
        title="SDET Python",
        company="GlobalCloud",
        location="Worldwide Remote",
        is_remote=True,
        direct_url="https://boards.greenhouse.io/globalcloud/jobs/2",
        source_url="https://boards.greenhouse.io/globalcloud/jobs/2",
        official_url="https://boards.greenhouse.io/globalcloud/jobs/2",
        official_url_status=OfficialUrlStatus.IS_DIRECT.value,
        salary=SalaryInfo(raw="$120k - $140k"),
        match_score=86,
        matched_skills=["Python", "API Testing"],
        missing_skills=[],
        description_summary=["API automation"],
        region_category="global",
        region_label="🌐 Global Remote",
        status=JobStatus.APPLIED,
        custom_notes="21.08 Sent CV",
        applied_url="https://boards.greenhouse.io/globalcloud/jobs/2",
        published_at="2026-08-19",
    )
    archived_job = JobPosting(
        external_id="3",
        source="HeadHunter",
        title="QA Engineer",
        company="LegacyBank",
        location="Almaty, Kazakhstan",
        is_remote=True,
        direct_url="https://hh.ru/vacancy/3",
        source_url="https://hh.ru/vacancy/3",
        official_url=None,
        official_url_status=OfficialUrlStatus.NOT_FOUND.value,
        salary=SalaryInfo(from_amount=3000.0, currency="USD"),
        match_score=65,
        matched_skills=["Python"],
        missing_skills=["Playwright"],
        description_summary=["Manual and automation QA"],
        region_category="cis_kz",
        region_label="🇰🇿 CIS / KZ",
        status=JobStatus.ARCHIVED,
        custom_notes="Low salary",
        published_at="2026-08-18",
    )
    return [active_verified, active_applied, archived_job]


def test_render_digest_html(tmp_path: Path) -> None:
    reporter = JobReporter(output_dir=tmp_path)
    jobs = _sample_jobs()
    stats = {"total": 3, "new": 1, "applied": 1, "archived": 1}

    out_path = reporter.generate_daily_digest_html(
        all_jobs=jobs,
        new_jobs=[jobs[0]],
        updated_jobs=[jobs[1]],
        total_found=len(jobs),
        date_str="2026-08-21",
        stats=stats,
    )

    assert out_path == tmp_path / "digest.html"
    assert out_path.exists()
    content = out_path.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in content
    assert "2026-08-21" in content
    assert "Senior QA Automation Engineer" in content
    assert "EuroTech" in content
    assert "https://eurotech.com/careers/qa-1" in content
    assert "LegacyBank" in content
    assert not list(tmp_path.glob("*.tmp"))


def test_render_digest_md(tmp_path: Path) -> None:
    reporter = JobReporter(output_dir=tmp_path)
    jobs = _sample_jobs()

    out_path = reporter.generate_daily_digest_md(
        new_jobs=[jobs[0]],
        updated_jobs=[jobs[1]],
        total_found=2,
        date_str="2026-08-21",
    )

    assert out_path == tmp_path / "digest.md"
    content = out_path.read_text(encoding="utf-8")
    assert "2026-08-21" in content
    assert "## 🔥 Новые вакансии" in content
    assert "## 🔄 Обновленные вакансии" in content
    assert f"id:{jobs[0].id}" in content
    assert f"id:{jobs[1].id}" in content
    assert not list(tmp_path.glob("*.tmp"))

    empty_path = reporter.generate_daily_digest_md(
        new_jobs=[],
        updated_jobs=[],
        total_found=0,
        date_str="2026-08-22",
    )
    empty_content = empty_path.read_text(encoding="utf-8")
    assert "Новых вакансий с последнего сканирования не обнаружено." in empty_content


def test_render_job_tracker_md_with_active_archived_and_official_links(tmp_path: Path) -> None:
    reporter = JobReporter(output_dir=tmp_path)
    jobs = _sample_jobs()
    stats = {"total": 3, "new": 1, "applied": 1, "archived": 1, "rejected": 0}

    out_path = reporter.generate_tracker_md(
        jobs=jobs,
        stats=stats,
        filename="job_tracker.md",
        title="Test Tracker",
        is_active_only=False,
    )

    assert out_path == tmp_path / "job_tracker.md"
    content = out_path.read_text(encoding="utf-8")
    assert "# 🎯 Test Tracker" in content
    assert "[ ] |" in content
    assert "[📨] |" in content
    assert "[🚫] |" in content
    assert "[Откликнуться напрямую](https://eurotech.com/careers/qa-1)" in content
    assert "✅ проверена (найдена на офф. сайте)" in content
    assert "🟢 прямая (ATS/сайт)" in content
    assert "⚪ не найдена (отклик через источник)" in content
    assert "21.08 Sent CV" in content
    assert "Пропуски:** 1" in content
    assert not list(tmp_path.glob("*.tmp"))


def test_atomic_write_text_clean_and_cleans_up_on_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "nested" / "report.md"
    _atomic_write_text(target, "first version")
    assert target.read_text(encoding="utf-8") == "first version"
    assert not list(target.parent.glob("*.tmp"))

    _atomic_write_text(target, "second version")
    assert target.read_text(encoding="utf-8") == "second version"
    assert not list(target.parent.glob("*.tmp"))

    def _failing_replace(src: Path, dst: Path) -> None:
        raise OSError("simulated replace failure")

    monkeypatch.setattr("src.services.reporter.os.replace", _failing_replace)
    with pytest.raises(OSError, match="simulated replace failure"):
        _atomic_write_text(target, "should not overwrite")

    assert target.read_text(encoding="utf-8") == "second version"
    assert not list(target.parent.glob("*.tmp"))
