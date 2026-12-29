import asyncio
import logging
import os
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from src.config import (
    load_cover_letter_guidelines,
    load_resume_variant,
    load_search_profile,
    load_user_resume,
    settings,
)
from src.fetchers import (
    ActiveJobsDBFetcher,
    AdzunaFetcher,
    ArbeitnowFetcher,
    AshbyFetcher,
    EPAMFetcher,
    GreenhouseFetcher,
    HeadHunterFetcher,
    HimalayasFetcher,
    JetBrainsFetcher,
    JobicyFetcher,
    JoobleFetcher,
    JSearchFetcher,
    LeverFetcher,
    LinkedInRapidAPIFetcher,
    MiroFetcher,
    RecruiteeFetcher,
    RemoteOKFetcher,
    TeamtailorFetcher,
    WorkableFetcher,
)
from src.models.job import JobPosting, JobStatus
from src.services.cover_letter import CoverLetterService
from src.services.link_checker import (
    ACTIVE_CHECK_STATUSES,
    apply_closed_results,
    check_active_jobs_links,
)
from src.services.official_link_finder import (
    OfficialLinkResult,
    find_official_links_for_jobs,
)
from src.services.reporter import JobReporter
from src.services.scorer import JobScorer
from src.services.tracker import JobTrackerService
from src.storage.db import JobDatabase

_SECRET_ENV_NAMES = (
    "JOOBLE_API_KEY",
    "ADZUNA_APP_ID",
    "ADZUNA_APP_KEY",
    "RAPIDAPI_KEY",
    "HH_ACCESS_TOKEN",
)
_QUERY_SECRET_RE = re.compile(r"(?i)(app_id|app_key)=([^&\s'\"`]+)")
_JOOBLE_PATH_KEY_RE = re.compile(r"(https?://jooble\.org/api/)([^/\s'\"?]+)", re.IGNORECASE)


class SecretRedactingFilter(logging.Filter):
    """Редактирует API-ключи и чувствительные query/path параметры из логов и traceback."""

    def __init__(self, extra_secrets: Optional[List[str]] = None):
        super().__init__()
        self._extra_secrets = [s for s in (extra_secrets or []) if s]

    def _collect_secrets(self) -> List[str]:
        secrets = list(self._extra_secrets)
        for env_name in _SECRET_ENV_NAMES:
            val = (os.getenv(env_name) or "").strip()
            if val:
                secrets.append(val)
        for attr in ("jooble_api_key", "adzuna_app_id", "adzuna_app_key", "rapidapi_key"):
            val = (getattr(settings, attr, None) or "").strip()
            if val:
                secrets.append(val)
        # Сортируем от длинных к коротким, чтобы избежать частичной подстановки
        return sorted(set(secrets), key=len, reverse=True)

    def redact(self, text: str) -> str:
        if not text:
            return text
        sanitized = _QUERY_SECRET_RE.sub(r"\1=***", text)
        sanitized = _JOOBLE_PATH_KEY_RE.sub(r"\1***", sanitized)
        for secret in self._collect_secrets():
            if secret in sanitized:
                sanitized = sanitized.replace(secret, "***")
        return sanitized

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            formatted_msg = record.getMessage()
            redacted_msg = self.redact(formatted_msg)
            if redacted_msg != formatted_msg:
                record.msg = redacted_msg
                record.args = None

            if record.exc_info and not record.exc_text:
                formatter = logging.Formatter()
                record.exc_text = formatter.formatException(record.exc_info)
                record.exc_info = None

            if record.exc_text:
                record.exc_text = self.redact(record.exc_text)
        except Exception:
            pass
        return True


def _configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    redacting_filter = SecretRedactingFilter()
    root_logger = logging.getLogger()
    if not any(isinstance(f, SecretRedactingFilter) for f in root_logger.filters):
        root_logger.addFilter(redacting_filter)
    for handler in root_logger.handlers:
        if not any(isinstance(f, SecretRedactingFilter) for f in handler.filters):
            handler.addFilter(redacting_filter)


_configure_logging()
logger = logging.getLogger("job_hunter")

app = typer.Typer(help="🎯 Job Hunter Agent — автоматизированный поиск и трекинг QA / Automation вакансий.")
console = Console()


async def _fetch_all_jobs(profile) -> Tuple[List[JobPosting], List[Tuple[str, Optional[int], Optional[str]]]]:
    fetchers = [
        HeadHunterFetcher(),
        EPAMFetcher(),
        MiroFetcher(),
        JetBrainsFetcher(),
        LeverFetcher(),
        GreenhouseFetcher(),
        AshbyFetcher(),
        TeamtailorFetcher(),
        WorkableFetcher(),
        RecruiteeFetcher(),
        JobicyFetcher(),
        HimalayasFetcher(),
        RemoteOKFetcher(),
        ArbeitnowFetcher(),
        AdzunaFetcher(),
        JSearchFetcher(),
        ActiveJobsDBFetcher(),
        LinkedInRapidAPIFetcher(),
        JoobleFetcher(),
    ]

    tasks = []
    active_fetchers = []
    source_stats: List[Tuple[str, Optional[int], Optional[str]]] = []
    for f in fetchers:
        if f.is_configured:
            tasks.append(f.fetch(profile))
            active_fetchers.append(f.name)
        else:
            logger.info(f"Источник {f.name} пропущен (не настроены API ключи в .env)")
            source_stats.append((f.name, None, "пропущен (нет ключа в .env)"))

    console.print(f"[cyan]🚀 Запуск опроса {len(tasks)} активных источников:[/cyan] {', '.join(active_fetchers)}")
    results = await asyncio.gather(*tasks, return_exceptions=True)

    all_jobs: List[JobPosting] = []
    for name, res in zip(active_fetchers, results, strict=True):
        if isinstance(res, list):
            all_jobs.extend(res)
            source_stats.append((name, len(res), None))
        elif isinstance(res, Exception):
            err_text = f"{type(res).__name__}: {res}"
            logger.error(f"Ошибка при сборе вакансий ({name}): {err_text}")
            source_stats.append((name, 0, err_text))

    return all_jobs, source_stats


FILTER_CODE_LABELS_RU: Dict[str, str] = {
    "blacklist": "Компания в чёрном списке",
    "mandatory_keyword": "Нет ключевых слов роли в названии",
    "stop_word_title": "Стоп-слово в названии",
    "stop_word_desc": "Стоп-фраза в описании",
    "geo": "Исключённый регион",
    "timezone": "Часовой пояс / Америка (UTC-)",
    "format": "Формат работы (офис / гибрид)",
    "excluded_url": "Ссылка на исключённый регион",
    "migration_stack": "Непрофильный переходный стек",
    "grade": "Грейд Junior / Intern",
    "language": "Неподходящий язык автоматизации",
    "salary": "Зарплата ниже порога",
    "stale": "Устаревшая вакансия",
    "low_or_zero_score": "Низкий или нулевой Match Score",
}


def _print_source_summary(source_stats: List[Tuple[str, Optional[int], Optional[str]]]) -> None:
    """Выводит сводку по каждому источнику: статус и количество сырых вакансий."""
    table = Table(title="📡 Сводка по источникам")
    table.add_column("Источник", style="cyan")
    table.add_column("Статус")
    table.add_column("Сырых вакансий", justify="right", style="bold white")

    for name, count, err in source_stats:
        if count is None:
            table.add_row(name, f"[dim]{err or 'пропущен'}[/dim]", "—")
        elif err:
            table.add_row(name, f"[red]ошибка: {err[:60]}[/red]", "0")
        elif count == 0:
            table.add_row(name, "[yellow]0 вакансий[/yellow]", "0")
        else:
            table.add_row(name, "[green]ok[/green]", str(count))
    console.print(table)


def _print_filter_summary(reason_counts: Counter) -> None:
    """Выводит сводку причин отсева вакансий."""
    if not reason_counts:
        return
    table = Table(title="🧹 Причины отсева вакансий")
    table.add_column("Причина", style="yellow")
    table.add_column("Кол-во", justify="right", style="bold white")
    for code, cnt in reason_counts.most_common():
        table.add_row(FILTER_CODE_LABELS_RU.get(code, code), str(cnt))
    console.print(table)


def _print_official_links_summary(results: List[OfficialLinkResult]) -> None:
    """Выводит сводку по поиску официальных ссылок работодателя/ATS."""
    status_counts = Counter(r.status for r in results)
    method_counts = Counter(r.method for r in results if r.method and r.method != "none")
    closed_candidates = sum(1 for r in results if r.is_closed_candidate)

    table = Table(title="🏢 Итоги поиска официальных ссылок")
    table.add_column("Статус", style="cyan")
    table.add_column("Кол-во", justify="right", style="bold white")
    table.add_row("is_direct (прямая ATS/сайт)", str(status_counts.get("is_direct", 0)))
    table.add_row("verified (найдена и проверена)", str(status_counts.get("verified", 0)))
    table.add_row("not_found (не найдена — отклик через источник)", str(status_counts.get("not_found", 0)))
    table.add_row("unchecked (не проверялась)", str(status_counts.get("unchecked", 0)))
    console.print(table)

    if method_counts:
        methods_str = ", ".join(f"{m}: {c}" for m, c in method_counts.most_common())
        console.print(f"[dim]Методы: {methods_str}[/dim]")
    if closed_candidates:
        console.print(
            f"[yellow]⚠️ Закрытых кандидатов на офф. сайте: {closed_candidates} "
            f"(вакансии НЕ удалены и НЕ архивированы)[/yellow]"
        )


def _print_delta_jobs(section_title: str, jobs: List[JobPosting]) -> None:
    """Выводит компактный список новых или обновлённых вакансий для быстрого обзора в чате."""
    if not jobs:
        return
    console.print(f"\n[bold]{section_title} ({len(jobs)}):[/bold]")
    for idx, job in enumerate(jobs, start=1):
        score = f"{job.match_score:.0f}%" if job.match_score is not None else "—"
        location = job.location or "Remote"
        console.print(
            f"  {idx}. [{score}] {job.title} — {job.company} ({location})\n"
            f"     ID: {job.id} | URL: {job.direct_url}"
        )


def _refresh_reports(
    db: JobDatabase,
    tracker: Optional[JobTrackerService] = None,
    reporter: Optional[JobReporter] = None,
    *,
    new_jobs: Optional[List[JobPosting]] = None,
    updated_jobs: Optional[List[JobPosting]] = None,
    include_html: bool = True,
    include_md: bool = True,
) -> Dict[str, Any]:
    """Создает бэкап трекера и атомарно перегенерирует трекеры и дайджесты из БД."""
    tracker = tracker or JobTrackerService(db, settings.project_root)
    reporter = reporter or JobReporter()

    all_stored_jobs = db.get_all_jobs(order_by_score=True)
    stats = db.get_stats()

    active_jobs = [j for j in all_stored_jobs if j.status not in (JobStatus.REJECTED, JobStatus.ARCHIVED)]
    archived_jobs = [j for j in all_stored_jobs if j.status in (JobStatus.REJECTED, JobStatus.ARCHIVED)]
    active_stats = {k: v for k, v in stats.items() if k not in ("rejected", "archived")}
    active_stats["total"] = len(active_jobs)

    # Всегда делаем резервную копию перед перезаписью job_tracker.md
    tracker.backup_tracker_file()

    tracker_path = reporter.generate_tracker_md(
        active_jobs,
        active_stats,
        filename="job_tracker.md",
        title="QA / Automation Job Tracker (Актуальные вакансии)",
        is_active_only=True,
    )
    archive_path: Optional[Path] = None
    if archived_jobs:
        archive_path = reporter.generate_tracker_md(
            archived_jobs,
            stats,
            filename="data/job_tracker_archive.md",
            title="QA / Automation Job Tracker (Архив и отказы)",
            is_active_only=False,
        )

    if new_jobs is None:
        active_new = active_jobs
        active_updated: List[JobPosting] = []
        md_new_jobs = active_jobs
    else:
        stored_by_id = {j.id: j for j in all_stored_jobs}
        seen_new: set[str] = set()
        active_new = []
        for j in new_jobs:
            if j.id in seen_new:
                continue
            stored = stored_by_id.get(j.id, j)
            if stored.status not in (JobStatus.REJECTED, JobStatus.ARCHIVED):
                seen_new.add(j.id)
                active_new.append(stored)

        seen_updated: set[str] = set()
        active_updated = []
        for j in (updated_jobs or []):
            if j.id in seen_updated or j.id in seen_new:
                continue
            stored = stored_by_id.get(j.id, j)
            if stored.status not in (JobStatus.REJECTED, JobStatus.ARCHIVED):
                seen_updated.add(j.id)
                active_updated.append(stored)
        md_new_jobs = active_new if active_new else active_jobs

    digest_html_path: Optional[Path] = None
    if include_html:
        digest_html_path = reporter.generate_daily_digest_html(
            active_jobs,
            active_new,
            active_updated,
            len(active_jobs),
            stats=active_stats,
        )

    digest_md_path: Optional[Path] = None
    if include_md:
        digest_md_path = reporter.generate_daily_digest_md(
            md_new_jobs,
            active_updated,
            len(active_jobs),
        )

    return {
        "all_jobs": all_stored_jobs,
        "active_jobs": active_jobs,
        "archived_jobs": archived_jobs,
        "active_new": active_new,
        "active_updated": active_updated,
        "stats": stats,
        "active_stats": active_stats,
        "tracker_path": tracker_path,
        "archive_path": archive_path,
        "digest_html_path": digest_html_path,
        "digest_md_path": digest_md_path,
    }


@app.command(name="run")
def run_job_hunt(
    config_file: Optional[Path] = typer.Option(None, "--config", "-c", help="Путь к YAML-профилю поиска"),
    html_only: bool = typer.Option(False, "--html", help="Генерировать только HTML отчет"),
    skip_link_check: bool = typer.Option(False, "--skip-link-check", help="Пропустить проверку закрытых ссылок активных вакансий"),
):
    """
    Выполняет полный цикл: сбор с открытых и настроенных API, скоринг, обновление базы, сохранение job_tracker.md и генерацию дайджеста.
    """
    console.print(Panel.fit("[bold green]🎯 Job Hunter Agent — Запуск полного цикла[/bold green]"))

    # 1. Загрузка конфигурации
    profile = load_search_profile(config_file)
    db = JobDatabase(settings.db_path)
    db.backup_database(keep=5)  # Не чаще 1 раза в день, хранит последние 5 копий в data/backup/
    scorer = JobScorer(profile)
    tracker = JobTrackerService(db, settings.project_root)
    reporter = JobReporter()

    # 2. Сбор вакансий
    raw_jobs, source_stats = asyncio.run(_fetch_all_jobs(profile))
    _print_source_summary(source_stats)
    console.print(f"[green]✓ Собрано сырых вакансий:[/green] {len(raw_jobs)}")

    # 3. Скоринг и фильтрация
    scored_jobs: List[JobPosting] = []
    filtered_out = 0
    reason_counts: Counter = Counter()
    for j in raw_jobs:
        filter_result = scorer.check_filter(j)
        if filter_result.blocked:
            filtered_out += 1
            reason_counts[filter_result.code] += 1
            continue
        scored = scorer.score_job(j, skip_filter=True)
        if scored.match_score > 0:
            scored_jobs.append(scored)
        else:
            filtered_out += 1
            reason_counts["low_or_zero_score"] += 1

    console.print(f"[green]✓ Прошли скоринг и фильтры:[/green] {len(scored_jobs)} (отфильтровано: {filtered_out})")
    _print_filter_summary(reason_counts)

    # 4. Сохранение в БД
    new_jobs, updated_jobs = tracker.process_and_store_jobs(scored_jobs)

    # 4.5 Проверка ссылок активных вакансий и авто-архивация закрытых на источнике
    if not skip_link_check:
        pre_check_jobs = db.get_all_jobs(order_by_score=True)
        link_targets = [j for j in pre_check_jobs if j.status in ACTIVE_CHECK_STATUSES]
        if link_targets:
            console.print(f"[cyan]🔎 Проверка {len(link_targets)} активных ссылок на закрытость...[/cyan]")
            link_results = asyncio.run(check_active_jobs_links(link_targets))
            archived_count, closed_results = apply_closed_results(db, link_results)
            unknown_count = sum(1 for r in link_results if r.state == "unknown")
            console.print(
                f"[green]✓ Проверка ссылок:[/green] закрыто и отправлено в архив: {archived_count}, "
                f"пропущено (403/5xx/сеть): {unknown_count}"
            )
            for r in closed_results:
                console.print(f"  [dim]🚫 [{r.reason}] {r.job.title} — {r.job.company}[/dim]")

    # 4.6 Обязательный поиск официальных ссылок работодателя/ATS
    pre_official_jobs = db.get_all_jobs(order_by_score=True)
    official_targets = [j for j in pre_official_jobs if j.status in ACTIVE_CHECK_STATUSES]
    if official_targets:
        console.print(f"[cyan]🏢 Поиск официальных ссылок для {len(official_targets)} активных вакансий...[/cyan]")
        official_results = asyncio.run(find_official_links_for_jobs(official_targets))
        for res in official_results:
            db.update_official_link(res.job_id, res.official_url, res.status)
        _print_official_links_summary(official_results)

    # 5-6. Бекап трекера и генерация отчетов
    report = _refresh_reports(
        db,
        tracker=tracker,
        reporter=reporter,
        new_jobs=new_jobs,
        updated_jobs=updated_jobs,
        include_html=True,
        include_md=not html_only,
    )
    stats = report["stats"]
    active_jobs = report["active_jobs"]
    archived_jobs = report["archived_jobs"]
    active_new = report["active_new"]
    active_updated = report["active_updated"]
    tracker_path = report["tracker_path"]
    digest_html_path = report["digest_html_path"]
    digest_md_path = report["digest_md_path"]

    total_all_rows = db.get_stats(min_score=0).get("total", stats.get("total", 0))
    # Вывод результатов в консоль
    table = Table(title="📊 Итоги обработки вакансий")
    table.add_column("Метрика", style="cyan")
    table.add_column("Значение", style="bold white")
    table.add_row("Всего найдено за прогон", str(len(scored_jobs)))
    table.add_row("🔥 Новых добавлено", f"[green]{len(active_new)}[/green]")
    table.add_row("🔄 Обновленных", f"[yellow]{len(active_updated)}[/yellow]")
    table.add_row("Всего в базе (с архивом)", str(total_all_rows))
    table.add_row("✨ Активных в трекере", f"[bold green]{len(active_jobs)}[/bold green]")
    table.add_row("🚫 В архиве (скрыто)", str(len(archived_jobs)))
    console.print(table)

    _print_delta_jobs("🔥 Новые вакансии", active_new)
    _print_delta_jobs("🔄 Обновлённые вакансии", active_updated)
    if not active_new and not active_updated:
        console.print("\n[dim]Новых и обновлённых вакансий за прогон не найдено.[/dim]")

    console.print("\n[bold green]✓ Готово![/bold green]")
    console.print(f"📄 Активный трекер вакансий: [cyan]{tracker_path}[/cyan]")
    console.print(f"🌐 HTML-дайджест: [cyan]digest.html[/cyan] (и {digest_html_path})")
    if digest_md_path:
        console.print(f"📝 MD-дайджест: [cyan]digest.md[/cyan] (и {digest_md_path})")


@app.command(name="digest")
def generate_digest_command(
    config_file: Optional[Path] = typer.Option(None, "--config", "-c", help="Путь к YAML-профилю поиска"),
    format: str = typer.Option("html", "--format", "-f", help="Формат: html, md или all"),
):
    """Пересчитывает Match Score и регионы вакансий, перегенерирует HTML дайджест и оба трекера из базы данных."""
    profile = load_search_profile(config_file)
    db = JobDatabase(settings.db_path)
    scorer = JobScorer(profile)
    tracker = JobTrackerService(db, settings.project_root)
    reporter = JobReporter()

    # Сначала синхронизируем ручные заметки и статус из job_tracker.md в базу
    tracker.sync_existing_tracker_to_db()

    rescored_count = db.rescore_all_jobs(scorer)
    console.print(f"[green]✓ Пересчитан скоринг и регионы для вакансий в базе:[/green] {rescored_count}")

    report = _refresh_reports(
        db,
        tracker=tracker,
        reporter=reporter,
        include_html=format in ["html", "all"],
        include_md=format in ["md", "all"],
    )
    active_jobs = report["active_jobs"]
    archived_jobs = report["archived_jobs"]

    if report["digest_md_path"]:
        console.print(f"[green]✓ MD-дайджест сгенерирован:[/green] digest.md (и {report['digest_md_path']})")

    if report["digest_html_path"]:
        console.print(f"[green]✓ HTML-дайджест сгенерирован:[/green] digest.html (и {report['digest_html_path']})")

    console.print(f"[green]✓ Активный трекер обновлен:[/green] {report['tracker_path']} ({len(active_jobs)} вакансий)")
    if archived_jobs:
        console.print(f"[cyan]✓ Архивный трекер обновлен:[/cyan] data/job_tracker_archive.md ({len(archived_jobs)} вакансий)")



@app.command(name="cover-letter")
def generate_cover_letter_command(
    job_id: str = typer.Argument(..., help="ID вакансии (16-значный хэш из трекера)"),
    ai_prompt: bool = typer.Option(False, "--ai-prompt", "-p", help="Вывести промпт для IDE ИИ-ассистента"),
):
    """Генерирует готовое сопроводительное письмо (Cover Letter) для указанной вакансии."""
    db = JobDatabase(settings.db_path)
    job = db.get_job(job_id)
    if not job:
        console.print(f"[red]❌ Вакансия с ID '{job_id}' не найдена в базе данных.[/red]")
        raise typer.Exit(code=1)

    resume_text = load_user_resume()
    service = CoverLetterService(resume_text)

    if ai_prompt:
        lang = service.detect_language(job)
        variant = service.select_resume_variant(job)
        variant_text, variant_path = load_resume_variant(variant, lang)
        guidelines = load_cover_letter_guidelines()
        prompt = service.generate_ai_prompt(
            job,
            guidelines=guidelines,
            resume_text=variant_text,
            resume_label=str(variant_path.relative_to(settings.project_root))
            if variant_path.is_relative_to(settings.project_root)
            else str(variant_path),
        )
        console.print(Panel(prompt, title=f"🤖 ИИ-Промпт для {job.title} at {job.company}"))
    else:
        letter = service.generate_cover_letter(job)
        console.print(Panel(letter, title=f"✍️ Cover Letter для {job.title} at {job.company}"))


@app.command(name="update")
def update_job_status_command(
    query: str = typer.Argument(..., help="ID вакансии или часть названия компании/должности"),
    status: str = typer.Option(..., "--status", "-s", help="Статус: applied, postponed, bookmarked, rejected, archived, interview, offer, new"),
    notes: Optional[str] = typer.Option(None, "--notes", "-n", help="Заметка (например: '21.10 Отправила резюме')"),
    applied_url: Optional[str] = typer.Option(None, "--url", "-u", help="Ссылка на форму/отклик"),
    no_refresh: bool = typer.Option(False, "--no-refresh", help="Не перегенерировать HTML/MD"),
):
    """Быстро обновляет статус и заметки по вакансии и мгновенно пересобирает активный трекер и digest.html."""
    db = JobDatabase(settings.db_path)

    # 1. Поиск вакансии
    jobs = db.find_jobs_by_query(query)
    if not jobs:
        console.print(f"[red]❌ Вакансия по запросу '{query}' не найдена в базе.[/red]")
        raise typer.Exit(code=1)

    target_job = None
    for j in jobs:
        if j.id == query.strip():
            target_job = j
            break
    if not target_job:
        target_job = jobs[0]
        if len(jobs) > 1:
            console.print(f"[yellow]⚠️ Найдено {len(jobs)} совпадений, выбрана: {target_job.title} — {target_job.company} (ID: {target_job.id})[/yellow]")

    # 2. Определение статуса
    try:
        new_status = JobStatus(status.lower())
    except ValueError:
        new_status = JobStatus.infer_status(status, notes or "", applied_url or "")

    today_prefix = datetime.now().strftime("%d.%m")
    final_notes = notes
    if new_status == JobStatus.APPLIED and final_notes and not any(ch.isdigit() for ch in final_notes[:6]):
        final_notes = f"{today_prefix} {final_notes}"
    elif new_status == JobStatus.APPLIED and not final_notes:
        final_notes = f"{today_prefix} Отправлен отклик"

    db.update_status_and_notes(
        target_job.id,
        new_status,
        custom_notes=final_notes,
        applied_url=applied_url,
    )
    console.print(f"[green]✓ Вакансия обновлена:[/green] {new_status.icon} {target_job.title} — {target_job.company} (Статус: [bold white]{new_status.label_ru}[/bold white])")
    if final_notes:
        console.print(f"  📝 Заметка: {final_notes}")
    if applied_url:
        console.print(f"  🔗 Ссылка: {applied_url}")

    # 3. Перегенерация отчетов
    if not no_refresh:
        _refresh_reports(db, include_html=True, include_md=False)
        console.print("[cyan]✓ digest.html и job_tracker.md синхронизированы[/cyan]")


@app.command(name="check-links")
def check_links_command(
    dry_run: bool = typer.Option(False, "--dry-run", help="Только проверить и показать отчёт, не менять статусы в БД"),
    concurrency: int = typer.Option(8, "--concurrency", "-j", help="Максимум одновременных HTTP-запросов"),
):
    """Проверяет ссылки активных вакансий (new/bookmarked/postponed) и архивирует закрытые на источнике."""
    db = JobDatabase(settings.db_path)
    all_jobs = db.get_all_jobs(order_by_score=True)
    targets = [j for j in all_jobs if j.status in ACTIVE_CHECK_STATUSES]

    if not targets:
        console.print("[yellow]Активных вакансий для проверки нет.[/yellow]")
        return

    console.print(f"[cyan]🔎 Проверка {len(targets)} активных ссылок (dry_run={dry_run})...[/cyan]")
    results = asyncio.run(check_active_jobs_links(targets, concurrency=concurrency))

    alive = [r for r in results if r.state == "alive"]
    closed = [r for r in results if r.state == "closed"]
    unknown = [r for r in results if r.state == "unknown"]

    table = Table(title="🔗 Итоги проверки ссылок")
    table.add_column("Статус", style="cyan")
    table.add_column("Кол-во", justify="right", style="bold white")
    table.add_row("✅ Открыты (HTTP 200)", str(len(alive)))
    table.add_row("🚫 Закрыты на источнике", str(len(closed)))
    table.add_row("⚠️ Не удалось проверить (403/5xx/сеть)", str(len(unknown)))
    console.print(table)

    if closed:
        console.print("\n[bold red]Закрытые вакансии:[/bold red]")
        for r in closed:
            console.print(f"  - [{r.reason}] {r.job.title} — {r.job.company} ({r.job.id})\n    {r.job.direct_url}")

    if closed and not dry_run:
        archived_count, _ = apply_closed_results(db, results)
        console.print(f"\n[green]✓ Переведено в archived:[/green] {archived_count}")
        console.print("[dim]Чтобы обновить job_tracker.md и digest.html, выполни: .venv/bin/python main.py digest[/dim]")
    elif closed and dry_run:
        console.print("\n[yellow]Dry-run: статусы в БД не изменены.[/yellow]")


@app.command(name="find-official-links")
def find_official_links_command(
    force: bool = typer.Option(False, "--force", help="Перепроверить даже вакансии со статусом is_direct/verified"),
    no_web_search: bool = typer.Option(False, "--no-web-search", help="Отключить fallback-поиск через DuckDuckGo"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Только показать результаты, не писать в БД и не обновлять отчеты"),
    concurrency: int = typer.Option(5, "--concurrency", "-j", help="Максимум одновременных запросов"),
):
    """Ищет прямые официальные ссылки работодателей/ATS для активных вакансий (new/bookmarked/postponed)."""
    db = JobDatabase(settings.db_path)
    all_jobs = db.get_all_jobs(order_by_score=True)
    targets = [j for j in all_jobs if j.status in ACTIVE_CHECK_STATUSES]

    if not targets:
        console.print("[yellow]Активных вакансий для поиска официальных ссылок нет.[/yellow]")
        return

    console.print(
        f"[cyan]🏢 Поиск официальных ссылок для {len(targets)} активных вакансий "
        f"(force={force}, web_search={not no_web_search}, dry_run={dry_run}, concurrency={concurrency})...[/cyan]"
    )
    results = asyncio.run(
        find_official_links_for_jobs(
            targets,
            concurrency=concurrency,
            enable_web_search=not no_web_search,
            force=force,
        )
    )
    _print_official_links_summary(results)

    if dry_run:
        console.print("\n[yellow]Dry-run: база данных и отчеты не изменены.[/yellow]")
        return

    for res in results:
        db.update_official_link(res.job_id, res.official_url, res.status)

    _refresh_reports(db, include_html=True, include_md=True)
    console.print("\n[green]✓ Результаты сохранены в БД; job_tracker.md, digest.html и digest.md обновлены.[/green]")


@app.command(name="stats")
def show_stats_command():
    """Отображает сводную статистику по вакансиям и статусам."""
    db = JobDatabase(settings.db_path)
    stats = db.get_stats()

    table = Table(title="📈 Статистика Job Tracker")
    table.add_column("Статус", style="cyan")
    table.add_column("Количество", style="bold white")

    for status in JobStatus:
        table.add_row(f"{status.icon} {status.label_ru}", str(stats.get(status.value, 0)))
    table.add_row("---", "---")
    table.add_row("🎯 Всего отслеживается", str(stats.get("total", 0)))

    console.print(table)


if __name__ == "__main__":
    app()
