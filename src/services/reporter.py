import contextlib
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import jinja2

from src.config import settings
from src.models.job import JobPosting


def _atomic_write_text(path: Path, content: str, encoding: str = "utf-8") -> None:
    """Атомарно записывает текст через временный файл в path.parent и os.replace()."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent),
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding) as tmp_file:
            tmp_file.write(content)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_path.unlink(missing_ok=True)
        raise


class JobReporter:
    def __init__(self, templates_dir: Optional[Path] = None, output_dir: Optional[Path] = None):
        self.templates_dir = templates_dir or settings.templates_dir
        self.output_dir = output_dir or settings.project_root
        self.jinja_env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(self.templates_dir)),
            autoescape=jinja2.select_autoescape(["html", "xml"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )

    def _calculate_region_counts(self, jobs: List[JobPosting]) -> Dict[str, int]:
        return {
            "russia": sum(1 for j in jobs if j.region_category == "russia"),
            "cis_kz": sum(1 for j in jobs if j.region_category == "cis_kz"),
            "europe": sum(1 for j in jobs if j.region_category == "europe"),
            "asia": sum(1 for j in jobs if j.region_category == "asia"),
            "australia": sum(1 for j in jobs if j.region_category == "australia"),
            "global": sum(1 for j in jobs if j.region_category == "global"),
            "other": sum(1 for j in jobs if j.region_category == "other"),
        }

    def generate_tracker_md(
        self,
        jobs: List[JobPosting],
        stats: Dict[str, int],
        filename: str = "job_tracker.md",
        title: str = "QA / Automation Job Tracker",
        is_active_only: bool = False,
        backup_filename: str = "job_tracker.md.bak",
    ) -> Path:
        """Генерирует и записывает Markdown-трекер вакансий."""
        template = self.jinja_env.get_template("tracker.md.j2")
        rendered = template.render(
            jobs=jobs,
            stats=stats,
            region_counts=self._calculate_region_counts(jobs),
            updated_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
            title=title,
            is_active_only=is_active_only,
            backup_filename=backup_filename,
        )

        out_path = self.output_dir / filename
        _atomic_write_text(out_path, rendered)
        return out_path

    def generate_daily_digest_md(
        self,
        new_jobs: List[JobPosting],
        updated_jobs: List[JobPosting],
        total_found: int,
        date_str: Optional[str] = None,
    ) -> Path:
        """Генерирует ежедневный Markdown-дайджест."""
        today = date_str or datetime.now().strftime("%Y-%m-%d")
        template = self.jinja_env.get_template("digest.md.j2")
        jobs_for_stats = new_jobs if new_jobs else updated_jobs
        rendered = template.render(
            new_jobs=new_jobs,
            updated_jobs=updated_jobs,
            total_found=total_found,
            region_counts=self._calculate_region_counts(jobs_for_stats),
            date_str=today,
            generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )

        out_path = self.output_dir / "digest.md"
        _atomic_write_text(out_path, rendered)
        return out_path

    def generate_daily_digest_html(
        self,
        all_jobs: List[JobPosting],
        new_jobs: List[JobPosting],
        updated_jobs: List[JobPosting],
        total_found: int,
        date_str: Optional[str] = None,
        stats: Optional[Dict[str, int]] = None,
    ) -> Path:
        """Генерирует автономный HTML-дайджест с современным UI."""
        today = date_str or datetime.now().strftime("%Y-%m-%d")
        template = self.jinja_env.get_template("digest.html.j2")
        rendered = template.render(
            all_jobs=all_jobs,
            new_jobs=new_jobs,
            updated_jobs=updated_jobs,
            total_found=total_found,
            stats=stats or {},
            region_counts=self._calculate_region_counts(all_jobs),
            date_str=today,
            generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )

        out_path = self.output_dir / "digest.html"
        _atomic_write_text(out_path, rendered)
        return out_path
