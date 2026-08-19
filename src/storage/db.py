import json
import sqlite3
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from datetime import datetime

from src.models.job import JobPosting, JobStatus, SalaryInfo
from src.services.scorer import classify_region


class JobDatabase:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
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
                    custom_notes TEXT DEFAULT '',
                    region_category TEXT DEFAULT 'global',
                    region_label TEXT DEFAULT '🌐 Global Remote'
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_jobs_source ON jobs(source)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_jobs_match_score ON jobs(match_score)")

            # Автоматическая миграция новых колонок для существующих БД
            try:
                cursor.execute("ALTER TABLE jobs ADD COLUMN region_category TEXT DEFAULT 'global'")
            except sqlite3.OperationalError:
                pass

            try:
                cursor.execute("ALTER TABLE jobs ADD COLUMN region_label TEXT DEFAULT '🌐 Global Remote'")
            except sqlite3.OperationalError:
                pass

            conn.commit()

    def _row_to_job(self, row: sqlite3.Row) -> JobPosting:
        keys = row.keys()
        loc = row["location"] or ""
        default_cat, default_label = classify_region(loc)

        reg_cat = row["region_category"] if "region_category" in keys and row["region_category"] else default_cat
        reg_label = row["region_label"] if "region_label" in keys and row["region_label"] else default_label

        return JobPosting(
            id=row["id"],
            external_id=row["external_id"],
            source=row["source"],
            title=row["title"],
            company=row["company"],
            location=loc,
            is_remote=bool(row["is_remote"]),
            direct_url=row["direct_url"],
            salary=SalaryInfo(
                raw=row["salary_raw"],
                from_amount=row["salary_from"],
                to_amount=row["salary_to"],
                currency=row["salary_currency"],
            ),
            match_score=row["match_score"],
            matched_skills=json.loads(row["matched_skills"] or "[]"),
            missing_skills=json.loads(row["missing_skills"] or "[]"),
            description_summary=json.loads(row["description_summary"] or "[]"),
            description_full=row["description_full"] or "",
            published_at=row["published_at"],
            updated_at=row["updated_at"],
            first_seen_at=row["first_seen_at"],
            status=JobStatus(row["status"] or "new"),
            custom_notes=row["custom_notes"] or "",
            region_category=reg_cat,
            region_label=reg_label,
        )

    def get_job(self, job_id: str) -> Optional[JobPosting]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM jobs WHERE id = ?", (job_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_job(row)
            return None

    def get_all_jobs(self, order_by_score: bool = True) -> List[JobPosting]:
        order = "ORDER BY match_score DESC, published_at DESC" if order_by_score else "ORDER BY published_at DESC"
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(f"SELECT * FROM jobs {order}")
            return [self._row_to_job(r) for r in cursor.fetchall()]

    def get_jobs_by_status(self, status: JobStatus) -> List[JobPosting]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM jobs WHERE status = ? ORDER BY match_score DESC", (status.value,))
            return [self._row_to_job(r) for r in cursor.fetchall()]

    def save_or_update_job(self, job: JobPosting) -> Tuple[JobPosting, bool, bool]:
        """
        Сохраняет вакансию в БД или обновляет существующую.
        Возвращает: (job, is_new, is_updated)
        """
        existing = self.get_job(job.id)
        now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

        if not existing:
            # Новая вакансия
            job.status_flag = "[🔥 NEW]"
            job.first_seen_at = now_str
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO jobs (
                        id, external_id, source, title, company, location, is_remote,
                        direct_url, salary_raw, salary_from, salary_to, salary_currency,
                        match_score, matched_skills, missing_skills, description_summary,
                        description_full, published_at, updated_at, first_seen_at,
                        status, custom_notes, region_category, region_label
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    job.id, job.external_id, job.source, job.title, job.company, job.location,
                    1 if job.is_remote else 0, job.direct_url, job.salary.raw,
                    job.salary.from_amount, job.salary.to_amount, job.salary.currency,
                    job.match_score, json.dumps(job.matched_skills, ensure_ascii=False),
                    json.dumps(job.missing_skills, ensure_ascii=False),
                    json.dumps(job.description_summary, ensure_ascii=False),
                    job.description_full, job.published_at, job.updated_at, job.first_seen_at,
                    job.status.value, job.custom_notes, job.region_category, job.region_label
                ))
                conn.commit()
            return job, True, False
        else:
            # Сохраняем пользовательский статус и заметки
            job.status = existing.status
            job.custom_notes = existing.custom_notes or job.custom_notes
            job.first_seen_at = existing.first_seen_at

            # Проверяем, обновилась ли вакансия
            is_updated = False
            if job.updated_at and existing.updated_at and job.updated_at > existing.updated_at:
                is_updated = True
                job.status_flag = "[🔄 REPOSTED / UPDATED]"
            else:
                job.status_flag = ""

            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE jobs SET
                        title = ?, company = ?, location = ?, is_remote = ?, direct_url = ?,
                        salary_raw = ?, salary_from = ?, salary_to = ?, salary_currency = ?,
                        match_score = ?, matched_skills = ?, missing_skills = ?,
                        description_summary = ?, description_full = ?,
                        published_at = ?, updated_at = ?, region_category = ?, region_label = ?
                    WHERE id = ?
                """, (
                    job.title, job.company, job.location, 1 if job.is_remote else 0, job.direct_url,
                    job.salary.raw, job.salary.from_amount, job.salary.to_amount, job.salary.currency,
                    job.match_score, json.dumps(job.matched_skills, ensure_ascii=False),
                    json.dumps(job.missing_skills, ensure_ascii=False),
                    json.dumps(job.description_summary, ensure_ascii=False),
                    job.description_full, job.published_at, job.updated_at,
                    job.region_category, job.region_label, job.id
                ))
                conn.commit()
            return job, False, is_updated

    def update_status_and_notes(self, job_id: str, status: JobStatus, custom_notes: Optional[str] = None):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if custom_notes is not None:
                cursor.execute("UPDATE jobs SET status = ?, custom_notes = ? WHERE id = ?", (status.value, custom_notes, job_id))
            else:
                cursor.execute("UPDATE jobs SET status = ? WHERE id = ?", (status.value, job_id))
            conn.commit()

    def delete_job(self, job_id: str) -> bool:
        """Удаляет вакансию по ID из базы данных."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
            conn.commit()
            return cursor.rowcount > 0

    def purge_blacklisted_jobs(self, scorer) -> int:
        """
        Проверяет все существующие вакансии в БД через скорер и удаляет те,
        которые заблокированы черным списком компаний, стоп-словами или исключенными регионами/таймзонами.
        Возвращает количество удаленных вакансий.
        """
        all_jobs = self.get_all_jobs(order_by_score=False)
        deleted_count = 0
        for job in all_jobs:
            is_blocked, _ = scorer.is_blacklisted(job)
            if is_blocked:
                self.delete_job(job.id)
                deleted_count += 1
        return deleted_count

    def rescore_all_jobs(self, scorer) -> int:
        """
        Пересчитывает Match Score, навыки и регионы для всех вакансий в БД.
        """
        all_jobs = self.get_all_jobs(order_by_score=False)
        updated_count = 0
        for job in all_jobs:
            scored_job = scorer.score_job(job)
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE jobs SET
                        match_score = ?,
                        matched_skills = ?,
                        missing_skills = ?,
                        region_category = ?,
                        region_label = ?
                    WHERE id = ?
                """, (
                    scored_job.match_score,
                    json.dumps(scored_job.matched_skills, ensure_ascii=False),
                    json.dumps(scored_job.missing_skills, ensure_ascii=False),
                    scored_job.region_category,
                    scored_job.region_label,
                    scored_job.id
                ))
                conn.commit()
                updated_count += 1
        return updated_count

    def get_stats(self) -> Dict[str, int]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT status, COUNT(*) as cnt FROM jobs GROUP BY status")
            counts = {row["status"]: row["cnt"] for row in cursor.fetchall()}
            cursor.execute("SELECT COUNT(*) FROM jobs")
            total = cursor.fetchone()[0]
            counts["total"] = total
            return counts

