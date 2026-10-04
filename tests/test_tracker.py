import pytest
from pathlib import Path
from src.models.job import JobPosting, JobStatus, SalaryInfo
from src.storage.db import JobDatabase
from src.services.tracker import JobTrackerService


@pytest.fixture
def temp_db(tmp_path):
    db_file = tmp_path / "test_jobs.db"
    return JobDatabase(db_file)


def test_db_insert_and_deduplicate(temp_db, tmp_path):
    job1 = JobPosting(
        external_id="101",
        source="HeadHunter",
        title="QA Automation Engineer",
        company="Kaspi Bank",
        direct_url="https://hh.ru/101",
        match_score=85,
        matched_skills=["Python", "Playwright"],
    )

    job_saved, is_new, is_updated = temp_db.save_or_update_job(job1)
    assert is_new is True
    assert is_updated is False
    assert job_saved.status == JobStatus.NEW

    # Повторное сохранение той же вакансии
    job_saved_2, is_new_2, is_updated_2 = temp_db.save_or_update_job(job1)
    assert is_new_2 is False
    assert is_updated_2 is False

    # Обновление вакансии более свежей датой
    job_updated = JobPosting(
        external_id="101",
        source="HeadHunter",
        title="QA Automation Engineer",
        company="Kaspi Bank",
        direct_url="https://hh.ru/101",
        match_score=90,
        published_at="2026-08-18T10:00:00",
        updated_at="2026-08-18T12:00:00",
    )
    # Сначала задаем старую дату
    job1.updated_at = "2026-08-18T08:00:00"
    temp_db.save_or_update_job(job1)

    _, is_new_3, is_updated_3 = temp_db.save_or_update_job(job_updated)
    assert is_new_3 is False
    assert is_updated_3 is True


def test_tracker_backup_and_status_sync(temp_db, tmp_path):
    tracker = JobTrackerService(temp_db, tmp_path)
    
    # Создаем фиктивный job_tracker.md
    tracker_file = tmp_path / "job_tracker.md"
    tracker_file.write_text("""
# Job Tracker
| [⭐] | **85%** | [QA Lead](url) | CoolCo | Remote | 100k | `id:abcdef0123456789` | Откликнулся через знакомого |
""", encoding="utf-8")

    active_tracker_file = tmp_path / "job_tracker_active.md"
    active_tracker_file.write_text("""
# Active Tracker
| [📨] | **90%** | [Senior QA](url) | StarCo | Remote | 150k | `id:1234567890abcdef` | 24.08 Отправила резюме | https://starco.com |
""", encoding="utf-8")

    # Проверяем парсер заметок и статусов
    data = tracker.parse_existing_tracker()
    assert "abcdef0123456789" in data
    status, notes, applied_url = data["abcdef0123456789"]
    assert status == JobStatus.BOOKMARKED
    assert "Откликнулся через знакомого" in notes

    assert "1234567890abcdef" in data
    status2, notes2, applied_url2 = data["1234567890abcdef"]
    assert status2 == JobStatus.APPLIED
    assert "24.08 Отправила резюме" in notes2
    assert applied_url2 == "https://starco.com"

    # Проверяем создание бекапов
    tracker.backup_tracker_file()
    assert (tmp_path / "job_tracker.md.bak").exists()
    assert (tmp_path / "job_tracker_active.md.bak").exists()


def test_infer_status_from_notes():
    # 1. Отправлен отклик
    assert JobStatus.infer_status("[ ]", "19.08 Отправила резюме.") == JobStatus.APPLIED
    assert JobStatus.infer_status("", "", "https://jobs.lever.co/company/123") == JobStatus.APPLIED
    
    # 2. Отказ
    assert JobStatus.infer_status("[ ]", "19.08 Отказ просто на почту сразу. Отправила резюме.") == JobStatus.REJECTED

    # 3. Намерение в будущем (не отправлено)
    assert JobStatus.infer_status("[ ]", "19.08 надо отправить резюме") == JobStatus.NEW
    assert JobStatus.infer_status("[ ]", "нужно откликнуться") == JobStatus.NEW

    # 4. Пропуск / Скрыть (подозрительно, низкая зарплата, не интересует)
    assert JobStatus.infer_status("[ ]", "19.08 Очень низкая зарплата") == JobStatus.ARCHIVED
    assert JobStatus.infer_status("[ ]", "19.08 Низкая зарплата (нижняя планка)") == JobStatus.ARCHIVED
    assert JobStatus.infer_status("[ ]", "тестировать реальные подписки. подозрительно") == JobStatus.ARCHIVED
    assert JobStatus.infer_status("[ ]", "Не интересует беттинг") == JobStatus.ARCHIVED

    # 5. Явная иконка пользователя имеет приоритет
    assert JobStatus.infer_status("[⭐]", "19.08 Отправила резюме") == JobStatus.BOOKMARKED
    assert JobStatus.infer_status("[❌]", "19.08 надо отправить резюме") == JobStatus.REJECTED
    assert JobStatus.infer_status("[📨]", "19.08 Очень низкая зарплата") == JobStatus.APPLIED
