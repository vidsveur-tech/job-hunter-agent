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
    ArbeitnowFetcher,
    RemoteOKFetcher,
    JobicyFetcher,
    HimalayasFetcher,
    AdzunaFetcher,
    JSearchFetcher,
    EPAMFetcher,
    MiroFetcher,
    JetBrainsFetcher,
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
        ArbeitnowFetcher(),
        RemoteOKFetcher(),
        JobicyFetcher(),
        HimalayasFetcher(),
        AdzunaFetcher(),
        JSearchFetcher(),
        EPAMFetcher(),
        MiroFetcher(),
        JetBrainsFetcher(),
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

    # 4. Резервное копирование, очистка неактуальных и сохранение в БД
    tracker.backup_tracker_file()
    purged_count = db.purge_blacklisted_jobs(scorer)
    if purged_count > 0:
        console.print(f"[yellow]🧹 Удалено из базы устаревших/исключенных вакансий (Америка/стоп-слова):[/yellow] {purged_count}")
    new_jobs, updated_jobs = tracker.process_and_store_jobs(scored_jobs)

    # 5. Получение актуального состояния всех вакансий
    all_stored_jobs = db.get_all_jobs(order_by_score=True)
    stats = db.get_stats()

    active_jobs = [j for j in all_stored_jobs if j.status not in (JobStatus.REJECTED, JobStatus.ARCHIVED)]
    active_stats = {k: v for k, v in stats.items() if k not in ("rejected", "archived")}
    active_stats["total"] = len(active_jobs)

    # 6. Генерация отчетов
    tracker_path = reporter.generate_tracker_md(all_stored_jobs, stats, filename="job_tracker.md")
    active_tracker_path = reporter.generate_tracker_md(
        active_jobs,
        active_stats,
        filename="job_tracker_active.md",
        title="QA / Automation Active Job Tracker (Актуальные)",
        is_active_only=True,
        backup_filename="job_tracker_active.md.bak",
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
    table.add_row("Всего в полной базе", str(stats.get("total", 0)))
    table.add_row("✨ Активных (без отказов/пропусков)", f"[bold green]{len(active_jobs)}[/bold green]")
    console.print(table)

    console.print(f"\n[bold green]✓ Готово![/bold green]")
    console.print(f"📄 Полный трекер (все вакансии): [cyan]{tracker_path}[/cyan]")
    console.print(f"🎯 Активный трекер (актуальные): [cyan]{active_tracker_path}[/cyan]")
    console.print(f"🌐 HTML-дайджест (на основе активных): [cyan]{digest_html_path}[/cyan]")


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
    tracker.backup_tracker_file()

    purged_count = db.purge_blacklisted_jobs(scorer)
    if purged_count > 0:
        console.print(f"[yellow]🧹 Удалено из базы исключенных вакансий (Америка/стоп-слова):[/yellow] {purged_count}")

    rescored_count = db.rescore_all_jobs(scorer)
    console.print(f"[green]✓ Пересчитан скоринг и регионы для вакансий в базе:[/green] {rescored_count}")

    all_jobs = db.get_all_jobs(order_by_score=True)
    stats = db.get_stats()

    active_jobs = [j for j in all_jobs if j.status not in (JobStatus.REJECTED, JobStatus.ARCHIVED)]
    active_stats = {k: v for k, v in stats.items() if k not in ("rejected", "archived")}
    active_stats["total"] = len(active_jobs)

    if format in ["md", "all"]:
        md_p = reporter.generate_daily_digest_md(active_jobs, [], len(active_jobs))
        console.print(f"[green]✓ MD-дайджест сгенерирован:[/green] {md_p}")

    if format in ["html", "all"]:
        html_p = reporter.generate_daily_digest_html(active_jobs, active_jobs, [], len(active_jobs), stats=active_stats)
        console.print(f"[green]✓ HTML-дайджест сгенерирован (на основе активных):[/green] {html_p}")

    tracker_p = reporter.generate_tracker_md(all_jobs, stats, filename="job_tracker.md")
    active_tracker_p = reporter.generate_tracker_md(
        active_jobs,
        active_stats,
        filename="job_tracker_active.md",
        title="QA / Automation Active Job Tracker (Актуальные)",
        is_active_only=True,
        backup_filename="job_tracker_active.md.bak",
    )
    console.print(f"[green]✓ Полный трекер обновлен:[/green] {tracker_p}")
    console.print(f"[green]✓ Активный трекер обновлен:[/green] {active_tracker_p}")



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
