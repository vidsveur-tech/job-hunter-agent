import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

from src.models.geo import classify_region
from src.models.job import JobPosting, JobStatus, SalaryInfo


class JobDatabase:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        conn = self._get_connection()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self):
        with self._connection() as conn:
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
                    applied_url TEXT DEFAULT '',
                    region_category TEXT DEFAULT 'global',
                    region_label TEXT DEFAULT '🌐 Global Remote',
                    domain TEXT DEFAULT '',
                    source_url TEXT DEFAULT '',
                    official_url TEXT DEFAULT '',
                    official_url_status TEXT DEFAULT 'unchecked'
                )
            """)

            # Автоматическая миграция новых колонок для существующих БД
            migrations = [
                ("region_category", "TEXT DEFAULT 'global'"),
                ("region_label", "TEXT DEFAULT '🌐 Global Remote'"),
                ("applied_url", "TEXT DEFAULT ''"),
                ("domain", "TEXT DEFAULT ''"),
                ("source_url", "TEXT DEFAULT ''"),
                ("official_url", "TEXT DEFAULT ''"),
                ("official_url_status", "TEXT DEFAULT 'unchecked'"),
            ]
            cursor.execute("PRAGMA table_info(jobs)")
            existing_columns = {row["name"] for row in cursor.fetchall()}
            for column_name, column_def in migrations:
                if column_name not in existing_columns:
                    cursor.execute(f"ALTER TABLE jobs ADD COLUMN {column_name} {column_def}")

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_jobs_source ON jobs(source)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_jobs_match_score ON jobs(match_score)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_jobs_published_at ON jobs(published_at)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_jobs_official_url_status ON jobs(official_url_status)")

    def _row_to_job(self, row: sqlite3.Row) -> JobPosting:
        keys = row.keys()
        loc = row["location"] or ""
        default_cat, default_label = classify_region(loc)

        reg_cat = row["region_category"] if "region_category" in keys and row["region_category"] else default_cat
        reg_label = row["region_label"] if "region_label" in keys and row["region_label"] else default_label
        applied_url = row["applied_url"] if "applied_url" in keys and row["applied_url"] else ""
        domain_val = row["domain"] if "domain" in keys and row["domain"] else None
        direct_url = row["direct_url"] or ""
        source_url = (row["source_url"] if "source_url" in keys and row["source_url"] else None) or direct_url
        official_url = (row["official_url"] if "official_url" in keys and row["official_url"] else None) or None
        official_url_status = (
            row["official_url_status"] if "official_url_status" in keys and row["official_url_status"] else None
        ) or "unchecked"

        return JobPosting(
            id=row["id"],
            external_id=row["external_id"],
            source=row["source"],
            title=row["title"],
            company=row["company"],
            location=loc,
            is_remote=bool(row["is_remote"]),
            direct_url=direct_url,
            source_url=source_url,
            official_url=official_url,
            official_url_status=official_url_status,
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
            applied_url=applied_url,
            region_category=reg_cat,
            region_label=reg_label,
            domain=domain_val,
        )

    def get_job(self, job_id: str) -> Optional[JobPosting]:
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM jobs WHERE id = ?", (job_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_job(row)
            return None

    def get_all_jobs(self, order_by_score: bool = True, min_score: int = 1) -> List[JobPosting]:
        order = "ORDER BY match_score DESC, published_at DESC" if order_by_score else "ORDER BY published_at DESC"
        with self._connection() as conn:
            cursor = conn.cursor()
            if min_score > 0:
                cursor.execute(f"SELECT * FROM jobs WHERE match_score >= ? {order}", (min_score,))
            else:
                cursor.execute(f"SELECT * FROM jobs {order}")
            return [self._row_to_job(r) for r in cursor.fetchall()]

    def get_jobs_by_status(self, status: JobStatus) -> List[JobPosting]:
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM jobs WHERE status = ? ORDER BY match_score DESC", (status.value,))
            return [self._row_to_job(r) for r in cursor.fetchall()]

    def find_jobs_by_query(self, query: str) -> List[JobPosting]:
        """
        Ищет вакансии по точному ID или подстроке в названии компании/должности.
        """
        clean_q = query.strip()
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM jobs WHERE id = ?", (clean_q,))
            rows = cursor.fetchall()
            if rows:
                return [self._row_to_job(r) for r in rows]

            cursor.execute(
                "SELECT * FROM jobs WHERE company LIKE ? OR title LIKE ? ORDER BY match_score DESC",
                (f"%{clean_q}%", f"%{clean_q}%")
            )
            return [self._row_to_job(r) for r in cursor.fetchall()]

    def save_or_update_job(self, job: JobPosting) -> Tuple[JobPosting, bool, bool]:
        """
        Сохраняет вакансию в БД или обновляет существующую.
        Возвращает: (job, is_new, is_updated)
        """
        now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM jobs WHERE id = ?", (job.id,))
            row = cursor.fetchone()
            existing = self._row_to_job(row) if row else None

            if not existing:
                # Новая вакансия
                job.status_flag = "[🔥 NEW]"
                job.first_seen_at = now_str
                cursor.execute("""
                    INSERT INTO jobs (
                        id, external_id, source, title, company, location, is_remote,
                        direct_url, source_url, official_url, official_url_status,
                        salary_raw, salary_from, salary_to, salary_currency,
                        match_score, matched_skills, missing_skills, description_summary,
                        description_full, published_at, updated_at, first_seen_at,
                        status, custom_notes, applied_url, region_category, region_label, domain
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    job.id, job.external_id, job.source, job.title, job.company, job.location,
                    1 if job.is_remote else 0, job.direct_url,
                    job.source_url or job.direct_url, job.official_url or "", job.official_url_status or "unchecked",
                    job.salary.raw,
                    job.salary.from_amount, job.salary.to_amount, job.salary.currency,
                    job.match_score, json.dumps(job.matched_skills, ensure_ascii=False),
                    json.dumps(job.missing_skills, ensure_ascii=False),
                    json.dumps(job.description_summary, ensure_ascii=False),
                    job.description_full, job.published_at, job.updated_at, job.first_seen_at,
                    job.status.value, job.custom_notes, job.applied_url, job.region_category, job.region_label,
                    job.domain or ""
                ))
                return job, True, False
            else:
                # Сохраняем пользовательский статус и заметки
                job.status = existing.status
                job.custom_notes = existing.custom_notes or job.custom_notes
                job.applied_url = existing.applied_url or job.applied_url
                job.first_seen_at = existing.first_seen_at
                job.domain = job.domain or existing.domain
                job.source_url = job.source_url or existing.source_url or job.direct_url
                if (job.official_url_status or "unchecked") == "unchecked" and not job.official_url:
                    job.official_url = existing.official_url
                    job.official_url_status = existing.official_url_status

                # Проверяем, обновилась ли вакансия
                is_updated = False
                if job.updated_at and existing.updated_at and job.updated_at > existing.updated_at:
                    is_updated = True
                    job.status_flag = "[🔄 REPOSTED / UPDATED]"
                else:
                    job.status_flag = ""

                cursor.execute("""
                    UPDATE jobs SET
                        title = ?, company = ?, location = ?, is_remote = ?, direct_url = ?,
                        source_url = ?, official_url = ?, official_url_status = ?,
                        salary_raw = ?, salary_from = ?, salary_to = ?, salary_currency = ?,
                        match_score = ?, matched_skills = ?, missing_skills = ?,
                        description_summary = ?, description_full = ?,
                        published_at = ?, updated_at = ?, region_category = ?, region_label = ?, domain = ?
                    WHERE id = ?
                """, (
                    job.title, job.company, job.location, 1 if job.is_remote else 0, job.direct_url,
                    job.source_url or job.direct_url, job.official_url or "", job.official_url_status or "unchecked",
                    job.salary.raw, job.salary.from_amount, job.salary.to_amount, job.salary.currency,
                    job.match_score, json.dumps(job.matched_skills, ensure_ascii=False),
                    json.dumps(job.missing_skills, ensure_ascii=False),
                    json.dumps(job.description_summary, ensure_ascii=False),
                    job.description_full, job.published_at, job.updated_at,
                    job.region_category, job.region_label, job.domain or "", job.id
                ))
                return job, False, is_updated

    def update_official_link(self, job_id: str, official_url: Optional[str], status: str) -> None:
        """Обновляет официальную ссылку работодателя/ATS и статус её проверки."""
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE jobs SET official_url = ?, official_url_status = ? WHERE id = ?",
                (official_url or "", status, job_id),
            )

    def update_status_and_notes(self, job_id: str, status: JobStatus, custom_notes: Optional[str] = None, applied_url: Optional[str] = None):
        with self._connection() as conn:
            cursor = conn.cursor()
            updates = ["status = ?"]
            params = [status.value]
            if custom_notes is not None:
                updates.append("custom_notes = ?")
                params.append(custom_notes)
            if applied_url is not None:
                updates.append("applied_url = ?")
                params.append(applied_url)
            params.append(job_id)
            cursor.execute(f"UPDATE jobs SET {', '.join(updates)} WHERE id = ?", tuple(params))

    def delete_job(self, job_id: str) -> bool:
        """Удаляет вакансию по ID из базы данных."""
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
            return cursor.rowcount > 0

    def rescore_all_jobs(self, scorer, auto_archive_filtered: bool = True) -> int:
        """
        Пересчитывает Match Score, навыки и регионы для всех вакансий в БД.
        При auto_archive_filtered=True отсеянные (match_score == 0) вакансии
        в статусах NEW/POSTPONED автоматически переводятся в ARCHIVED.
        """
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM jobs ORDER BY published_at DESC")
            all_jobs = [self._row_to_job(r) for r in cursor.fetchall()]
            updates = []
            for job in all_jobs:
                scored_job = scorer.score_job(job)
                if (
                    auto_archive_filtered
                    and scored_job.match_score == 0
                    and scored_job.status in (JobStatus.NEW, JobStatus.POSTPONED)
                ):
                    scored_job.status = JobStatus.ARCHIVED
                updates.append((
                    scored_job.match_score,
                    json.dumps(scored_job.matched_skills, ensure_ascii=False),
                    json.dumps(scored_job.missing_skills, ensure_ascii=False),
                    scored_job.region_category,
                    scored_job.region_label,
                    scored_job.status.value,
                    scored_job.custom_notes,
                    scored_job.id,
                ))
            cursor.executemany("""
                UPDATE jobs SET
                    match_score = ?,
                    matched_skills = ?,
                    missing_skills = ?,
                    region_category = ?,
                    region_label = ?,
                    status = ?,
                    custom_notes = ?
                WHERE id = ?
            """, updates)
            return len(updates)

    def get_stats(self, min_score: int = 1) -> Dict[str, int]:
        with self._connection() as conn:
            cursor = conn.cursor()
            where_clause = "WHERE match_score >= ?" if min_score > 0 else ""
            params = (min_score,) if min_score > 0 else ()
            cursor.execute(f"SELECT status, COUNT(*) as cnt FROM jobs {where_clause} GROUP BY status", params)
            counts = {row["status"]: row["cnt"] for row in cursor.fetchall()}
            cursor.execute(f"SELECT COUNT(*) FROM jobs {where_clause}", params)
            total = cursor.fetchone()[0]
            counts["total"] = total
            return counts

    def backup_database(self, backup_dir: Optional[Path] = None, keep: int = 7) -> Optional[Path]:
        """
        Создаёт не более одного ежедневного бэкапа (jobs_YYYYMMDD.db) через SQLite Online Backup API
        и ротирует старые бэкапы, оставляя последние `keep` файлов.
        """
        if not self.db_path.exists():
            return None

        target_dir = Path(backup_dir) if backup_dir is not None else self.db_path.parent / "backup"
        target_dir.mkdir(parents=True, exist_ok=True)

        today_str = datetime.utcnow().strftime("%Y%m%d")
        backup_path = target_dir / f"jobs_{today_str}.db"

        if not backup_path.exists():
            tmp_path = target_dir / f".jobs_{today_str}.db.tmp"
            with self._connection() as src_conn:
                dst_conn = sqlite3.connect(tmp_path)
                try:
                    src_conn.backup(dst_conn)
                except Exception:
                    dst_conn.close()
                    tmp_path.unlink(missing_ok=True)
                    raise
                else:
                    dst_conn.close()
            tmp_path.replace(backup_path)

        if keep > 0:
            backups = sorted(target_dir.glob("jobs_*.db"))
            for old_backup in backups[:-keep]:
                old_backup.unlink(missing_ok=True)

        return backup_path

