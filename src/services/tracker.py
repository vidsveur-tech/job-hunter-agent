import logging
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

from src.models.job import JobPosting, JobStatus

if TYPE_CHECKING:
    from src.storage.db import JobDatabase

logger = logging.getLogger("job_hunter.tracker")


class JobTrackerService:
    def __init__(self, db: "JobDatabase", project_root: Path):
        self.db = db
        self.project_root = project_root
        self.tracker_file = project_root / "job_tracker.md"
        self.backup_dir = project_root / "data" / "backup"
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def backup_tracker_file(self):
        """Создает резервную копию job_tracker.md перед перезаписью."""
        if not self.tracker_file.exists():
            return

        # 1. Основной .bak файл
        bak_file = self.project_root / "job_tracker.md.bak"
        shutil.copy2(self.tracker_file, bak_file)

        # 2. Таймстемп бекап в data/backup/
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        ts_backup = self.backup_dir / f"job_tracker_{timestamp}.md"
        shutil.copy2(self.tracker_file, ts_backup)
        logger.info(f"Создан бекап трекера: {bak_file} и {ts_backup}")

    def parse_existing_tracker(self) -> Dict[str, Tuple[JobStatus, str, str]]:
        """
        Парсит существующий job_tracker.md для сохранения пользовательских статусов, заметок и ссылки на отклик.
        Возвращает словарь: {job_id: (status, notes, applied_url)}
        """
        if not self.tracker_file.exists():
            return {}

        result: Dict[str, Tuple[JobStatus, str, str]] = {}
        content = self.tracker_file.read_text(encoding="utf-8")

        id_pattern = re.compile(r"(?:`id:([a-f0-9]{16})`|ID:\s*`([a-f0-9]{16})`)")
        status_pattern = re.compile(r"(\[[\s⭐📨📅🎉❌🚫]\])")

        for line in content.splitlines():
            id_match = id_pattern.search(line)
            if not id_match:
                continue

            job_id = id_match.group(1) or id_match.group(2)
            status_match = status_pattern.search(line)
            
            status = JobStatus.NEW
            if status_match:
                status = JobStatus.from_tracker_symbol(status_match.group(1))

            notes = ""
            applied_url = ""

            if "|" in line:
                table_cells = [p.strip() for p in line.strip().split("|")]
                if table_cells and table_cells[0] == "":
                    table_cells = table_cells[1:]
                if table_cells and table_cells[-1] == "":
                    table_cells = table_cells[:-1]

                # Ищем позицию колонки с ID
                id_idx = -1
                for idx, cell in enumerate(table_cells):
                    if f"id:{job_id}" in cell or f"ID: {job_id}" in cell or job_id in cell:
                        id_idx = idx
                        break

                if id_idx != -1 and id_idx + 1 < len(table_cells):
                    remaining = table_cells[id_idx + 1:]
                    notes = remaining[0] if len(remaining) >= 1 else ""
                    applied_url = remaining[1] if len(remaining) >= 2 else ""
                elif len(table_cells) >= 8:
                    notes = table_cells[7]
                    if len(table_cells) >= 9:
                        applied_url = table_cells[8]
            elif "Заметки:" in line:
                notes = line.split("Заметки:", 1)[1].strip()

            result[job_id] = (status, notes, applied_url)

        return result

    def sync_existing_tracker_to_db(self):
        """Синхронизирует ручные правки из job_tracker.md обратно в базу SQLite."""
        existing_data = self.parse_existing_tracker()
        for job_id, (status, notes, applied_url) in existing_data.items():
            self.db.update_status_and_notes(
                job_id,
                status,
                notes if notes else None,
                applied_url if applied_url else None,
            )

    def process_and_store_jobs(self, incoming_jobs: List[JobPosting]) -> Tuple[List[JobPosting], List[JobPosting]]:
        """
        Сохраняет вакансии в базу с сохранением ручных правок.
        Возвращает (new_jobs, updated_jobs).
        """
        # Сначала считываем ручные правки из Markdown в БД
        self.sync_existing_tracker_to_db()

        new_jobs: List[JobPosting] = []
        updated_jobs: List[JobPosting] = []

        for job in incoming_jobs:
            saved_job, is_new, is_updated = self.db.save_or_update_job(job)
            if is_new:
                new_jobs.append(saved_job)
            elif is_updated:
                updated_jobs.append(saved_job)

        logger.info(f"Обработано вакансий: {len(incoming_jobs)} (Новых: {len(new_jobs)}, Обновленных: {len(updated_jobs)})")
        return new_jobs, updated_jobs
