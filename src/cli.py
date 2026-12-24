import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Optional
import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from src.config import settings, load_search_profile, load_user_resume
from src.fetchers import (
    HeadHunterFetcher,
    EPAMFetcher,
    MiroFetcher,
    JetBrainsFetcher,
    LeverFetcher,
    GreenhouseFetcher,
    AshbyFetcher,
    TeamtailorFetcher,
    WorkableFetcher,
    JobicyFetcher,
    HimalayasFetcher,
    RemoteOKFetcher,
    ArbeitnowFetcher,
)
from src.models.job import JobPosting, JobStatus
from src.services.scorer import JobScorer
from src.services.tracker import JobTrackerService
from src.services.reporter import JobReporter
from src.services.cover_letter import CoverLetterService
from src.storage.db import JobDatabase

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("job_hunter")

app = typer.Typer(help="🎯 Job Hunter Agent — автоматизированный поиск и трекинг QA / Automation вакансий.")
console = Console()


async def _fetch_all_jobs(profile) -> List[JobPosting]:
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
        JobicyFetcher(),
        HimalayasFetcher(),
        RemoteOKFetcher(),
        ArbeitnowFetcher(),
    ]

    tasks = []
    active_fetchers = []
    for f in fetchers:
        if f.is_configured:
            tasks.append(f.fetch(profile))
            active_fetchers.append(f.name)
        else:
            logger.info(f"Источник {f.name} пропущен (не настроены API ключи в .env)")

    console.print(f"[cyan]🚀 Запуск опроса {len(tasks)} активных источников:[/cyan] {', '.join(active_fetchers)}")
    results = await asyncio.gather(*tasks, return_exceptions=True)

    all_jobs: List[JobPosting] = []
    for res in results:
        if isinstance(res, list):
            all_jobs.extend(res)
        elif isinstance(res, Exception):
            logger.error(f"Ошибка при сборе вакансий: {res}")

    return all_jobs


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


@app.command(name="run")
def run_job_hunt(
    config_file: Optional[Path] = typer.Option(None, "--config", "-c", help="Путь к YAML-профилю поиска"),
    html_only: bool = typer.Option(False, "--html", help="Генерировать только HTML отчет"),
):
    """
    Выполняет полный цикл: сбор с открытых и настроенных API, скоринг, обновление базы, сохранение job_tracker.md и генерацию дайджеста.
    """
    console.print(Panel.fit("[bold green]🎯 Job Hunter Agent — Запуск полного цикла[/bold green]"))

    # 1. Загрузка конфигурации
    profile = load_search_profile(config_file)
    db = JobDatabase(settings.db_path)
    scorer = JobScorer(profile)
    tracker = JobTrackerService(db, settings.project_root)
    reporter = JobReporter()

    # 2. Сбор вакансий
    raw_jobs = asyncio.run(_fetch_all_jobs(profile))
    console.print(f"[green]✓ Собрано сырых вакансий:[/green] {len(raw_jobs)}")

    # 3. Скоринг и фильтрация
    scored_jobs: List[JobPosting] = []
    filtered_out = 0
    for j in raw_jobs:
        scored = scorer.score_job(j)
        if scored.match_score > 0:
            scored_jobs.append(scored)
        else:
            filtered_out += 1

    console.print(f"[green]✓ Прошли скоринг и фильтры:[/green] {len(scored_jobs)} (отфильтровано стоп-словами/черным списком: {filtered_out})")

    # 4. Очистка неактуальных и сохранение в БД
    purged_count = db.purge_blacklisted_jobs(scorer)
    if purged_count > 0:
        console.print(f"[yellow]🧹 Удалено из базы устаревших/исключенных вакансий (Америка/стоп-слова):[/yellow] {purged_count}")
    new_jobs, updated_jobs = tracker.process_and_store_jobs(scored_jobs)

    # 5. Получение актуального состояния всех вакансий
    all_stored_jobs = db.get_all_jobs(order_by_score=True)
    stats = db.get_stats()

    active_jobs = [j for j in all_stored_jobs if j.status not in (JobStatus.REJECTED, JobStatus.ARCHIVED)]
    archived_jobs = [j for j in all_stored_jobs if j.status in (JobStatus.REJECTED, JobStatus.ARCHIVED)]
    active_stats = {k: v for k, v in stats.items() if k not in ("rejected", "archived")}
    active_stats["total"] = len(active_jobs)

    # 6. Генерация отчетов
    tracker_path = reporter.generate_tracker_md(
        active_jobs,
        active_stats,
        filename="job_tracker.md",
        title="QA / Automation Job Tracker (Актуальные вакансии)",
        is_active_only=True,
    )
    if archived_jobs:
        reporter.generate_tracker_md(
            archived_jobs,
            stats,
            filename="data/job_tracker_archive.md",
            title="QA / Automation Job Tracker (Архив и отказы)",
            is_active_only=False,
        )

    active_new = [j for j in new_jobs if j.status not in (JobStatus.REJECTED, JobStatus.ARCHIVED)]
    active_updated = [j for j in updated_jobs if j.status not in (JobStatus.REJECTED, JobStatus.ARCHIVED)]

    digest_html_path = reporter.generate_daily_digest_html(
        active_jobs,
        active_new,
        active_updated,
        len(active_jobs),
        stats=active_stats,
    )
    digest_md_path = reporter.generate_daily_digest_md(
        active_jobs if not active_new else active_new,
        active_updated,
        len(active_jobs),
    )

    # Вывод результатов в консоль
    table = Table(title="📊 Итоги обработки вакансий")
    table.add_column("Метрика", style="cyan")
    table.add_column("Значение", style="bold white")
    table.add_row("Всего найдено за прогон", str(len(scored_jobs)))
    table.add_row("🔥 Новых добавлено", f"[green]{len(new_jobs)}[/green]")
    table.add_row("🔄 Обновленных", f"[yellow]{len(updated_jobs)}[/yellow]")
    table.add_row("Всего в базе (с архивом)", str(stats.get("total", 0)))
    table.add_row("✨ Активных в трекере", f"[bold green]{len(active_jobs)}[/bold green]")
    table.add_row("🚫 В архиве (скрыто)", str(len(archived_jobs)))
    console.print(table)

    _print_delta_jobs("🔥 Новые вакансии", active_new)
    _print_delta_jobs("🔄 Обновлённые вакансии", active_updated)
    if not active_new and not active_updated:
        console.print("\n[dim]Новых и обновлённых вакансий за прогон не найдено.[/dim]")

    console.print(f"\n[bold green]✓ Готово![/bold green]")
    console.print(f"📄 Активный трекер вакансий: [cyan]{tracker_path}[/cyan]")
    console.print(f"🌐 HTML-дайджест: [cyan]digest.html[/cyan] (и {digest_html_path})")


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

    purged_count = db.purge_blacklisted_jobs(scorer)
    if purged_count > 0:
        console.print(f"[yellow]🧹 Удалено из базы исключенных вакансий (Америка/стоп-слова):[/yellow] {purged_count}")

    rescored_count = db.rescore_all_jobs(scorer)
    console.print(f"[green]✓ Пересчитан скоринг и регионы для вакансий в базе:[/green] {rescored_count}")

    all_jobs = db.get_all_jobs(order_by_score=True)
    stats = db.get_stats()

    active_jobs = [j for j in all_jobs if j.status not in (JobStatus.REJECTED, JobStatus.ARCHIVED)]
    archived_jobs = [j for j in all_jobs if j.status in (JobStatus.REJECTED, JobStatus.ARCHIVED)]
    active_stats = {k: v for k, v in stats.items() if k not in ("rejected", "archived")}
    active_stats["total"] = len(active_jobs)

    if format in ["md", "all"]:
        md_p = reporter.generate_daily_digest_md(active_jobs, [], len(active_jobs))
        console.print(f"[green]✓ MD-дайджест сгенерирован:[/green] digest.md (и {md_p})")

    if format in ["html", "all"]:
        html_p = reporter.generate_daily_digest_html(active_jobs, active_jobs, [], len(active_jobs), stats=active_stats)
        console.print(f"[green]✓ HTML-дайджест сгенерирован:[/green] digest.html (и {html_p})")

    tracker_p = reporter.generate_tracker_md(
        active_jobs,
        active_stats,
        filename="job_tracker.md",
        title="QA / Automation Job Tracker (Актуальные вакансии)",
        is_active_only=True,
    )
    if archived_jobs:
        reporter.generate_tracker_md(
            archived_jobs,
            stats,
            filename="data/job_tracker_archive.md",
            title="QA / Automation Job Tracker (Архив и отказы)",
            is_active_only=False,
        )

    console.print(f"[green]✓ Активный трекер обновлен:[/green] {tracker_p} ({len(active_jobs)} вакансий)")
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
        prompt = service.generate_ai_prompt(job)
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
        reporter = JobReporter()
        all_jobs = db.get_all_jobs(order_by_score=True)
        stats = db.get_stats()
        active_jobs = [j for j in all_jobs if j.status not in (JobStatus.REJECTED, JobStatus.ARCHIVED)]
        archived_jobs = [j for j in all_jobs if j.status in (JobStatus.REJECTED, JobStatus.ARCHIVED)]
        active_stats = {k: v for k, v in stats.items() if k not in ("rejected", "archived")}
        active_stats["total"] = len(active_jobs)

        reporter.generate_tracker_md(
            active_jobs,
            active_stats,
            filename="job_tracker.md",
            title="QA / Automation Job Tracker (Актуальные вакансии)",
            is_active_only=True,
        )
        if archived_jobs:
            reporter.generate_tracker_md(
                archived_jobs,
                stats,
                filename="data/job_tracker_archive.md",
                title="QA / Automation Job Tracker (Архив и отказы)",
                is_active_only=False,
            )
        reporter.generate_daily_digest_html(
            active_jobs, active_jobs, [], len(active_jobs), stats=active_stats
        )
        console.print(f"[cyan]✓ digest.html и job_tracker.md синхронизированы[/cyan]")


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
